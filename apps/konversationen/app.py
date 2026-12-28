"""OAAP Konversationen 0.3 -- Mail in Vorgänge (RFC-0153 Stufen 1–3, RFC-0076 reduziert).

Eine Instanz je Mandant und Postfach. Sie holt Mails aus dem Postfach, das der
Mandant als zwei Destinationen bindet (`imap`, `smtp`), und macht aus jeder
neuen Mail eine Konversation und einen Vorgang im Eingang „Posteingang“ der
App Vorgänge (Tür /platform/cases/submit). Antworten des Absenders kommen in
dieselbe Konversation und als Eintrag in denselben Vorgang. Was hinausgeht,
ist in Stufe 1 immer ein Entwurf, den ein Mensch hier sendet (RFC-0153 D5);
nur die Eingangsbestätigung kann automatisch gehen, wenn sie eingeschaltet ist.

Seit 0.2.0 (Stufe 2) wird jede neue Konversation einsortiert: erst feste Regeln,
dann ein Agent (Modell hinter der Destination ki), nur aus der Liste der
Kategorien; unter der Schwelle entscheidet ein Mensch. Jede Entscheidung ist ein
Eintrag im Vorgang, ein Mensch kann umsortieren.

Seit 0.3.0 (Stufe 3) bekommt jede Kategorie mit einem Bereich dort einen Kind-Vorgang.
Fragt der Bereich zurück oder ist er fertig, entsteht ein Entwurf an den Absender, seit
0.4.0 mit dem Text des Bereichs im Wortlaut; ein Mensch sendet ihn. Nur diese App spricht mit dem Absender.

Seit 0.5.0 (Stufe 4): Zwischenstand, wenn die Zusage abläuft; auf Wunsch geht der Entwurf
der App ohne einen Menschen hinaus, mit Stichprobe und Stopp nach einer Beanstandung;
Übersicht, wer dran ist; Löschen auf dem Mailserver erst nach einer Sicherung.

Seit 0.6.0: nicht nur die Administration. Wer den Vorgang einer Konversation in der App
Vorgänge sehen oder bearbeiten darf, darf es auch hier; gefragt wird je Anfrage dort.

Gebaut wie jede Referenz-App: kein eigener Login, ein HTTP-Port, Daten nur
unter /data, Logs nach stdout, nur Standardbibliothek.
"""
import html
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import json  # noqa: E402

import appframe as af  # noqa: E402
import mailbox  # noqa: E402
import sorting  # noqa: E402
import store as store_mod  # noqa: E402
import watch  # noqa: E402
import worker as worker_mod  # noqa: E402

VERSION = "0.6.4"
CONV_ACT = re.compile(r"/k/([0-9a-f]{12})/(entwurf|sortieren|rueckfrage|pruefen)")
APP = "Konversationen"
esc = html.escape
BODY_LIMIT = 64 * 1024

STYLE = """
.k-msg{border:1px solid var(--oaap-border,#ddd);border-radius:8px;padding:.6rem .8rem;margin:.6rem 0}
.k-msg.out{background:var(--oaap-surface-2,#f5f7fb)}
.k-msg header{display:flex;gap:.6rem;flex-wrap:wrap;font-size:.9rem;color:var(--oaap-muted,#666)}
.k-msg pre{white-space:pre-wrap;word-break:break-word;font:inherit;margin:.4rem 0 0}
.k-draft textarea{width:100%;min-height:12rem;font:inherit}
.k-actions{display:flex;gap:.6rem;margin-top:.5rem}
.k-filter{display:flex;flex-wrap:wrap;gap:.3rem .5rem;margin:.6rem 0}
.k-filter a{border:1px solid var(--oaap-border,#ddd);border-radius:999px;padding:.15rem .7rem;text-decoration:none}
.k-filter a[aria-current]{font-weight:600;background:var(--oaap-surface-2,#f5f7fb)}
.k-review{border-top:1px solid var(--oaap-border,#ddd);margin-top:.6rem;padding-top:.5rem}
.k-review textarea{width:100%;min-height:3rem;font:inherit;margin-top:.4rem}
.k-cats{display:flex;flex-wrap:wrap;gap:.4rem 1rem;margin:.4rem 0}
.k-res,.k-q{white-space:pre-wrap;word-break:break-word}
.k-q{font:inherit;margin:.2rem 0}
.k-log textarea{width:100%;min-height:4rem;font:inherit}
.k-log{font-size:.9rem;margin:.3rem 0 0;padding-left:1.1rem}
"""


def env(name, default=""):
    return (os.environ.get(name) or default).strip()


def config_from_env():
    user = env("IMAP_USER")
    addrs = [a for a in env("KONV_ADDRESSES", user).replace(";", ",").split(",") if a.strip()]
    return worker_mod.Config(
        addresses=addrs, from_addr=env("KONV_FROM", env("SMTP_USER", user)),
        from_name=env("KONV_FROM_NAME"), queue=env("KONV_QUEUE", "posteingang"),
        ack=env("KONV_ACK", "off").lower() in ("on", "ja", "yes", "1", "true"),
        after=env("KONV_AFTER", "move"), app_url=env("KONV_URL"),
        idle_seconds=int(env("KONV_IDLE_SECONDS", "300") or 300),
        interval=int(env("KONV_INTERVAL", "60") or 60),
        answer=env("KONV_ANSWER", "entwurf").lower(), review=whole("KONV_REVIEW", 20),
        promise_days=whole("KONV_PROMISE_DAYS", 3),
        categories=env("KONV_CATEGORIES"), rules=env("KONV_RULES"), threshold=threshold_from_env(),
        follow_seconds=max(10, int(env("KONV_FOLLOW_SECONDS", "30") or 30)))


def whole(name, default):
    """Eine ganze Zahl aus der Konfiguration; Unlesbares wird die Vorgabe."""
    v = env(name)
    return int(v) if v.isdigit() else default


def threshold_from_env():
    try:
        return max(0.0, min(1.0, float(env("KONV_THRESHOLD", "0.7").replace(",", "."))))
    except ValueError:
        return 0.7


def agent_from_env():
    try:
        extra = json.loads(env("KONV_MODEL_EXTRA") or "{}")
        extra = extra if isinstance(extra, dict) else {}
    except ValueError:
        extra = {}
    return sorting.Agent(env("OAAP_DESTINATION_KI_URL"), model=env("KONV_MODEL", "standard"),
                         light=env("KONV_LIGHT", "green"), extra=extra)


# Wer ist dran? (§10): Schlüssel für den Filter, Wort, Ton
STANDS = {"neu": ("neu", ""), "sortieren": ("ein Mensch sortiert ein", "warn"),
          "bereiche": ("in den Bereichen", ""), "rueckfrage": ("Rückfrage aus einem Bereich", "warn"),
          "absender": ("wartet auf den Absender", ""), "entwurf": ("Entwurf liegt", "warn"),
          "offen": ("wartet auf Antwort", "warn"), "beantwortet": ("beantwortet", ""), "ohne": ("keine Antwort nötig", ""),
          "meldung": ("automatische Mail auf unsere Antwort", "warn"),
          "fertig": ("abgeschlossen", "ok")}
SORT_LABEL = {"regel": ("einsortiert (Regel)", "ok"), "agent": ("einsortiert (Agent)", "ok"),
              "wartet": ("ein Mensch entscheidet", "warn"), "mensch": ("von Hand sortiert", "ok"),
              "": ("noch nicht sortiert", "")}


def fmt_time(ts):
    try:
        return time.strftime("%d.%m.%Y %H:%M", time.localtime(float(ts)))
    except (TypeError, ValueError):
        return "—"


class Handler(BaseHTTPRequestHandler):
    server_version = "konversationen"

    def log_message(self, fmt, *a):
        sys.stdout.write(f"{self.command} {urlparse(self.path).path}\n")

    # -------------------------------------------------------------- Helfer
    @property
    def store(self):
        return self.server.store

    @property
    def worker(self):
        return self.server.worker

    def send(self, status, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def page(self, title, body, status=200, active="./"):
        return self.send(status, af.page(title, body, app=APP, version=VERSION, product="konversationen",
                                         style=STYLE, tabs=[("./", "Konversationen")] + (
                                             [("auswertung", "Auswertung")] if self.sees_figures() else []) + (
                                             [("nachpruefung", "Nachprüfung")] if self.admin or self.acc else []) + (
                                             [("postfach", "Postfach")] if self.admin else []),
                                         active=active))

    def redirect(self, where):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def who(self):
        uid = self.headers.get("X-OAAP-User-Id", "").strip()
        if not uid:
            return None
        roles = {r.strip() for r in self.headers.get("X-OAAP-Roles", "").split(",") if r.strip()}
        name = (unquote(self.headers.get("X-OAAP-Display-Name", "")).strip()
                or self.headers.get("X-OAAP-User", "").strip() or uid)
        return {"uid": uid, "name": name, "roles": roles}

    def same_origin(self):
        origin = self.headers.get("Origin", "")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
        return bool(origin) and urlparse(origin).netloc == host

    # Je Anfrage gesetzt (enter): Administration, sonst {Vorgang: Tätigkeiten} aus Vorgänge
    admin, acc = False, {}

    def enter(self, who, number=None):
        """Wer ist das hier? Fehlerseite, oder None: darf herein. `number`: es geht nur um
        diesen Vorgang ('' = die Konversation hat keinen, dann nur die Administration)."""
        self.admin, self.acc = bool({"admin", "tenant_admin"} & who["roles"]), {}
        if self.admin:
            return None
        if number != "":
            st, r = self.worker.cases.access(who["uid"], number or "")
            if st != 200 or not isinstance(r.get("access"), dict):
                print(f"Zugang nicht zu klären: Vorgänge antwortet {st}", flush=True)
                return "Gerade nicht möglich", ("Die App Vorgänge antwortet nicht oder ist älter als 0.37.0. Ohne sie "
                                                "ist nicht zu klären, was Sie hier sehen dürfen."), 503
            self.acc = {n: set(a) for n, a in r["access"].items()}
        if number is None and not self.acc:
            return "Kein Zugang", ("Hier arbeiten die Zuständigen des Posteingangs. Wer zuständig ist, steht in der App "
                                   "Vorgänge unter „Bereiche“."), 403
        return None

    def may(self, c, activity="read"):
        """read, work (Entwurf, Senden, Rückfrage, Nachprüfung), triage (umsortieren), close."""
        return self.admin or activity in self.acc.get(c.get("number") or "", ())

    def sees_figures(self):
        """Zahlen über das ganze Postfach: wer hier als Zuständige arbeitet."""
        return self.admin or any("triage" in a for a in self.acc.values())

    # -------------------------------------------------------------- GET
    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        if p == "/healthz":
            return self.send(200, "ok", "text/plain")
        who = self.who()
        if not who:
            return self.page("Nicht angemeldet", "<p>Bitte über die Plattform anmelden.</p>", 401)
        cid = p[3:].strip("/") if p.startswith("/k/") else ""
        conv = self.store.conversation(cid) if cid else None
        no = self.enter(who, ((conv or {}).get("number") or "") if cid else None)
        if no:
            return self.page(no[0], af.empty(no[1]), no[2])
        if p == "/postfach" and not self.admin or p == "/auswertung" and not self.sees_figures():
            return self.page("Kein Zugang", af.empty("Diese Seite ist für die Administration des Mandanten."
                             if p == "/postfach" else "Diese Seite ist für die Zuständigen des Posteingangs."), 403)
        q = parse_qs(u.query)
        if p == "/":
            return self.home(q)
        if p == "/postfach":
            return self.mailbox_page()
        if p == "/auswertung":
            return self.figures_page()
        if p == "/nachpruefung":
            return self.review_page()
        if p.startswith("/k/"):
            return self.conv_page(cid, q)
        return self.page("Nicht gefunden", af.empty("Diese Seite gibt es nicht. <a href='./'>Zur Übersicht</a>"), 404)

    def home(self, q):
        rows = [c for c in self.store.conversations() if self.may(c)]
        if not rows:
            body = af.pagehead("Konversationen") + af.empty(
                "Noch keine Mail. Neue Mails an das Postfach erscheinen hier und als Vorgang im Posteingang.")
            return self.page("Konversationen", body)
        want = (q.get("stand") or [""])[0]
        trs, count, now = [], {}, time.time()
        for c in rows:
            key, state, tone = self.stand(c)
            due = self.worker.overdue_at(c)
            late = bool(due and due < now)
            count[key] = count.get(key, 0) + 1
            count["ueberfaellig"] = count.get("ueberfaellig", 0) + late
            if want and want != key and not (want == "ueberfaellig" and late):
                continue
            badge = af.badge(state, tone) + (" " + af.badge("Zusage überschritten", "error") if late else "")
            err = af.badge("Vorgang fehlt", "error") if not c["number"] else ""
            lab, tone = SORT_LABEL.get(c.get("sort_state") or "", SORT_LABEL[""])
            cat = f"{esc(c.get('category') or '—')}<br>{af.badge(lab, tone)}"
            trs.append(f"<tr><td><a href='k/{esc(c['id'])}'>{esc(c['subject'] or '(ohne Betreff)')}</a></td>"
                       f"<td>{esc(c['partner_name'] or c['partner'])}</td><td>{esc(c['number'] or '—')} {err}</td><td>{cat}</td>"
                       f"<td>{c['n']}</td><td>{badge}</td><td>{fmt_time(c['updated'])}</td></tr>")
        head = "<tr><th>Betreff</th><th>Absender</th><th>Vorgang</th><th>Kategorie</th><th>Mails</th><th>Stand</th><th>Zuletzt</th></tr>"
        st = self.store.sort_stats()
        summary = (f"<p class=muted>Einsortiert: {st['regel']} durch Regel, {st['agent']} durch den Agenten, "
                   f"{st['mensch']} von Hand; {st['wartet']} warten auf einen Menschen, {st['']} noch nicht "
                   f"sortiert; {st['umsortiert']}-mal von Hand (um)sortiert.</p>") if self.sees_figures() else ""
        links = [("", f"Alle ({len(rows)})")] + [(k, f"{w} ({count[k]})") for k, (w, _) in STANDS.items() if count.get(k)]
        if count["ueberfaellig"]:
            links.append(("ueberfaellig", f"Zusage überschritten ({count['ueberfaellig']})"))
        nav = "<nav class=k-filter aria-label='Nach Stand filtern'>" + "".join(
            f"<a href='./{'?stand=' + k if k else ''}'{' aria-current=true' if k == want else ''}>{esc(w)}</a>"
            for k, w in links) + "</nav>"
        body = (af.pagehead("Konversationen") + self.paused_note() + nav + summary
                + (af.table(head, "".join(trs)) if trs else af.empty("Nichts mit diesem Stand.")))
        return self.page("Konversationen", body)

    def paused_note(self):
        p = self.store.get_state("auto_paused")
        if p and self.worker.cfg.auto and not self.admin:   # der Grund kann aus einem fremden Vorgang sein
            return af.msg("Das automatische Senden ist angehalten; die Administration schaltet es wieder ein.", error=True)
        return af.msg(f"Das automatische Senden ist angehalten: {p}. Wieder einschalten unter „Postfach“.",
                      error=True) if p and self.worker.cfg.auto else ""

    def figures_page(self):
        """§10 je Postfach."""
        f = watch.figures(self.store.conversations(), self.store.select_messages(), self.store.sortings(), time.time())
        by, total = f["by"], max(1, sum(f["by"].values()))
        share = lambda n, of=total: f"{n} ({round(100 * n / of)} %)" if of else "—"  # noqa: E731
        facts = af.facts([
            ("Konversationen", str(f["conversations"])),
            ("Einsortiert durch Regel", share(by["regel"])), ("durch den Agenten", share(by["agent"])),
            ("von Hand", share(by["mensch"])), ("wartet auf einen Menschen", share(by["wartet"])),
            ("Agent, danach von Hand geändert", share(f["moved_agent"], f["sorted_by_agent"]) + " seiner Entscheidungen"),
            ("Zeit bis zur ersten Antwort", f"in der Mitte {watch.span(f['median'])}, längstens {watch.span(f['longest'])} "
                                            f"({f['answered']} beantwortet)"),
            ("Zugesagte Antwort", f"{self.worker.cfg.promise_days} Werktage (Montag bis Freitag, ohne Feiertage)"
             if self.worker.cfg.promise_days else "keine"),
        ])
        rows = "".join(f"<tr><td>{d.strftime('%d.%m.%Y')}</td><td>{i}</td><td>{o}</td></tr>" for d, (i, o) in f["per_day"])
        return self.page("Auswertung", af.pagehead("Auswertung") + af.card("Dieses Postfach", facts) + af.card(
            "Mails je Tag, letzte 14 Tage", af.table("<tr><th>Tag</th><th>eingegangen</th><th>gesendet</th></tr>", rows)),
            active="auswertung")

    def review_page(self):
        """§6: was ohne einen Menschen hinausging, und die Stichprobe daraus."""
        ms = self.store.select_messages("auto=1")[::-1][:200]
        word = {"offen": ("bitte prüfen", "warn"), "ok": ("in Ordnung", "ok"), "beanstandet": ("beanstandet", "error"),
                "": ("nicht in der Stichprobe", "")}
        rows = ""
        for m in sorted(ms, key=lambda m: m["review"] != "offen"):
            c = self.store.conversation(m["conv_id"])
            if not self.may(c):
                continue
            rows += (f"<tr><td><a href='k/{esc(c['id'])}'>{esc(c['subject'])}</a></td><td>{esc(worker_mod.KINDS.get(m['kind'], ''))}</td>"
                     f"<td>{esc(c['partner'])}</td><td>{fmt_time(m['at'])}</td><td>{af.badge(*word[m['review']])}</td>"
                     f"<td>{esc(m['review_text'] or '—')}</td></tr>")
        cfg = self.worker.cfg
        body = (af.pagehead("Nachprüfung") + self.paused_note()
                + (f"<p class=muted>Die ersten {self.worker.REVIEW_ALWAYS} automatischen Mails prüft immer ein Mensch nach, "
                   f"danach {cfg.review} von 100. Eine Beanstandung hält das automatische Senden an.</p>" if cfg.auto else
                   "<p class=muted>Automatisches Senden ist aus: jede Antwort sendet ein Mensch.</p>")
                + (af.table("<tr><th>Betreff</th><th>Art</th><th>An</th><th>Gesendet</th><th>Stand</th><th>Anmerkung</th></tr>", rows)
                   if rows else af.empty("Noch nichts automatisch gesendet.")))
        return self.page("Nachprüfung", body, active="nachpruefung")

    def stand(self, c):
        """Wer ist dran? (§10): (Schlüssel, Wort, Ton)."""
        key, more = self.stand_key(c)
        return key, STANDS[key][0] + more, STANDS[key][1]

    def stand_key(self, c):
        kids = [k for k in self.store.children(c["id"]) if not k["dropped"]]
        done = sum(1 for k in kids if k["ended"])
        if c["done"]:
            return "fertig", ""
        if c["has_draft"]:
            return "entwurf", " (Zwischenstand)" if self.store.draft(c["id"])["kind"] == "zwischenstand" else ""
        if self.store.questions(c["id"], "offen"):
            return "rueckfrage", ""
        if self.store.questions(c["id"], "gesendet"):
            return "absender", ""
        if kids and done < len(kids):
            return "bereiche", f" ({done} von {len(kids)} fertig)"
        msgs = self.store.messages(c["id"])
        chosen = self.worker.cfg.chosen(c)
        if watch.owed_since(msgs) and (not chosen or any(k["answer"] for k in chosen)):
            return {"": "neu", "wartet": "sortieren"}.get(c["sort_state"], "offen"), ""
        # Unzustellbar oder abwesend: die Antwort kam vielleicht nicht an, das soll jemand sehen
        ours = any(m["kind"] in worker_mod.KINDS for m in msgs if m["direction"] == "out")
        if ours and msgs[-1]["direction"] == "in" and msgs[-1]["automatic"]:
            return "meldung", ""
        return ("beantwortet" if ours else "ohne"), ""

    def server_card(self):
        """Was auf dem Mailserver liegt: Füllstand und Löschen nach einer Sicherung."""
        s, cfg = self.store, self.worker.cfg
        used, warn = "der Server nennt keinen", ""
        if s.get_state("quota"):
            a, b = (int(x) for x in s.get_state("quota").split())
            pct = round(100 * a / b) if b else 0
            used = f"{a / 1024:.0f} von {b / 1024:.0f} MB ({pct} %)"
            if pct >= 80:
                warn += af.msg(f"Das Postfach ist zu {pct} % voll.", error=True)
        facts = [("Füllstand", used)]
        if cfg.after == "delete":
            until = watch.covered_until(s.dir)
            ms = s.select_messages("server<>''")
            n = {k: sum(m["server"] == k for m in ms) for k in ("warten", "geloescht", "fehlt", "bleibt")}
            why = sorted({m["server_hint"] for m in ms if m["server"] == "bleibt"})
            facts += [("Diese App ist gesichert bis", fmt_time(until) if until else "noch nie"),
                      ("Warten auf eine Sicherung", str(n["warten"])),
                      ("Auf dem Server gelöscht", str(n["geloescht"])
                       + (f", {n['fehlt']} waren dort schon weg" if n["fehlt"] else ""))]
            if why:
                facts.append(("Bleiben liegen", esc(f"{n['bleibt']}: " + "; ".join(why))))
            if not until:
                warn += af.msg("Die Plattform hat noch keine Sicherung mit dieser App gemeldet. Bis dahin wird nichts "
                               "gelöscht, und das Postfach füllt sich. Der Betreiber sieht den Stand mit oaap backup "
                               "status; Test-Instanzen lässt die Knotensicherung meist aus.", error=True)
        return af.card("Auf dem Mailserver", warn + af.facts(facts))

    def aside_note(self):
        """Mails, an denen die App scheiterte. Sie liegen noch im Postfach."""
        rows = json.loads(self.store.get_state("aside", "[]") or "[]")
        if not rows:
            return ""
        trs = "".join(f"<tr><td>{fmt_time(r['at'])}</td><td>{esc(r['from'] or '—')}</td>"
                      f"<td>{esc(r['subject'] or '—')}</td><td>{esc(r['why'])}</td></tr>" for r in reversed(rows))
        return af.card("Nicht verarbeitete Mails", "<p>Diese Mails konnte die App nicht lesen. Sie liegen noch im "
                       "Posteingang des Mailservers; bitte dort ansehen. Gezeigt werden die letzten 20.</p>"
                       + af.table("<tr><th>Zeit</th><th>Absender</th><th>Betreff</th><th>Grund</th></tr>", trs))

    def mailbox_page(self, notice=""):
        cfg = self.worker.cfg
        s = self.store
        err = s.get_state("last_error") or s.get_state("follow_error")
        facts = af.facts([
            ("Postfach", esc(self.worker.imap.user or "— (Destination imap nicht gebunden)")),
            ("Gesammelte Adressen", esc(", ".join(cfg.addresses) or "—")),
            ("Absender der Antworten", esc(cfg.from_addr or "—")),
            ("Eingang der Vorgänge", esc(cfg.queue)),
            ("Nach dem Abholen", {"move": "ins Archiv verschieben", "seen": "als gelesen markieren",
                                   "delete": "ins Archiv verschieben, nach einer Sicherung löschen",
                                   "keep": "liegen lassen"}[cfg.after]),
            ("Eingangsbestätigung", "automatisch" if cfg.ack else "aus"),
            ("Was hinausgeht", f"Entwürfe der App automatisch, höchstens eine Mail je Vorgang und Tag; {cfg.review} % "
             "prüft ein Mensch nach" if cfg.auto else "jede Antwort ist ein Entwurf, den ein Mensch sendet"),
            ("Wer hier arbeitet", "die Administration, und wer den Vorgang in der App Vorgänge sehen oder bearbeiten "
             "darf (dort unter „Bereiche“)"),
            ("Zugesagte Antwort", f"{cfg.promise_days} Werktage, danach ein Zwischenstand" if cfg.promise_days else "keine"),
            ("Zuletzt abgeholt", fmt_time(s.get_state("last_fetch")) if s.get_state("last_fetch") else "noch nie"),
            ("Neue Mails meldet der Server", "sofort (IDLE)" if s.get_state("idle") == "1" else
             f"— Abruf alle {cfg.interval} s"),
            ("Tür zu den Vorgängen", "verbunden" if self.worker.cases.configured() else "fehlt (cases.submit)"),
            ("Agent zum Einsortieren", (f"Modell {esc(self.worker.agent.model)}, Ampel {esc(self.worker.agent.light or '—')}"
                                        if self.worker.agent and self.worker.agent.configured()
                                        else "keiner (Destination ki nicht gebunden): alles wartet auf einen Menschen")),
            ("Schwelle", f"{cfg.threshold:.2f} — darunter entscheidet ein Mensch"),
        ])
        cats = "".join(
            f"<tr><td>{esc(c['name'])}</td><td>{esc(c['queue'] or '— bleibt im Posteingang')}</td>"
            f"<td>{esc(c['description'])}</td><td>{esc('; '.join(c['examples']))}</td>"
            f"<td>{esc(', '.join(c['fields']) or '—')}</td></tr>" for c in cfg.categories)
        rule_names = {"from_domain": "Absenderdomain", "from": "Absender", "to": "Empfänger",
                      "automatic": "automatische Mail"}
        rules = "".join(f"<tr><td>{rule_names[r['key']]}</td><td>{esc(r['value'] or 'ja')}</td>"
                        f"<td>{esc(r['category'])}</td></tr>" for r in cfg.rules)
        sort_card = af.card("Einsortieren", (af.msg(cfg.hint, error=True) if cfg.hint else "")
                            + af.table("<tr><th>Kategorie</th><th>Bereich</th><th>Beschreibung</th><th>Beispiele</th><th>Angaben für den Bereich</th></tr>", cats)
                            + "<h3>Regeln vor dem Agenten</h3>"
                            + (af.table("<tr><th>Wenn</th><th>gleich</th><th>dann</th></tr>", rules) if rules
                               else "<p class=muted>Keine Regeln.</p>")
                            + "<p class=muted>Ändern mit <code>oaap app config set</code> (KONV_CATEGORIES, "
                              "KONV_RULES, KONV_THRESHOLD, KONV_MODEL, KONV_LIGHT).</p>")
        resume = ("<form method=post action='postfach'><button name=do value=resume>Automatisches Senden wieder "
                  "einschalten</button></form>" if s.get_state("auto_paused") and cfg.auto else "")
        body = af.pagehead("Postfach") + (af.msg(notice) if notice else "") + (
            af.msg(f"Letzter Fehler: {err}", error=True) if err else "") + self.aside_note() + self.paused_note() + resume + af.card(
            "Einstellungen", facts + "<p class=muted>Ändern mit <code>oaap app config set</code> "
            "(KONV_ADDRESSES, KONV_QUEUE, KONV_ACK, KONV_AFTER, KONV_FROM_NAME, KONV_URL, KONV_ANSWER, KONV_REVIEW, KONV_PROMISE_DAYS).</p>"
            ) + self.server_card() + sort_card
        return self.page("Postfach", body, active="postfach")

    def conv_page(self, cid, q, notice="", error=""):
        c = self.store.conversation(cid)
        if not c or not self.may(c):      # nicht zuständig: dieselbe Antwort wie unbekannt
            return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
        msgs = self.store.messages(cid)
        parts = []
        for m in msgs:
            kind = ""
            if m["direction"] == "out":
                kind = ("Eingangsbestätigung (automatisch)" if m["kind"] == "ack" else
                        worker_mod.KINDS.get(m["kind"], "Antwort") + (" (automatisch)" if m["auto"] else f" von {m['by_name']}"))
            frm = (f"{esc(m['from_name'])} &lt;{esc(m['from_addr'])}&gt;" if m["from_name"] else esc(m["from_addr"]))
            atts = ""
            if m["attachments"]:
                atts = "<div class=muted>Anhänge (nicht geöffnet): " + esc(", ".join(
                    f"{a['name']} ({a['type']}, {a['size']} B)" for a in m["attachments"])) + "</div>"
            auto = f" · {af.badge('automatisch: ' + m['automatic'])}" if m["automatic"] else ""
            parts.append(
                f"<article class='k-msg {'out' if m['direction'] == 'out' else 'in'}'><header>"
                f"<strong>{'→ ' + esc(kind) if kind else frm}</strong>"
                f"<span>{esc(m['date'] or fmt_time(m['at']))}</span>{auto}</header>"
                f"<div class=muted>{esc(m['subject'])}</div><pre>{esc(m['text'] or '(kein Text)')}</pre>{atts}"
                f"{self.review_form(c, m)}</article>")
        d = self.store.draft(cid)
        greet = c["partner_name"] or ""
        text = d["text"] if d else f"Guten Tag{' ' + greet if greet else ''},\n\n\n\nFreundliche Grüße\n"
        subj = esc(worker_mod.mail.reply_subject(c["subject"], c["number"]))
        saved = (f"<div class=muted>Entwurf {'aus den Texten der Bereiche' if d['source'] == 'app' else 'geschrieben vom Agenten (vor 0.4.0)' if d['source'] == 'agent' else 'gespeichert von ' + esc(d['by_name'])}"
                 f", {fmt_time(d['at'])}</div>" if d else "")
        kids, open_qs = self.store.children(cid), self.store.questions(cid, "offen")
        asks = bool(d) and d["kind"] == "frage"
        interim = bool(d) and d["kind"] == "zwischenstand"
        if interim:
            saved += "<p class=muted>Die zugesagte Zeit ist um, und die Bereiche sind noch nicht fertig.</p>"
        elif d and d["source"] == "app":
            saved += "<p class=muted>Die Texte der Bereiche stehen hier im Wortlaut. Vor dem Senden lesen und glätten.</p>"
        if d and d["source"] == "agent":
            saved += ("<p class=muted>Ein Modell hat diesen Entwurf formuliert, er kann falsche Sätze enthalten. "
                      "Besser „Entwurf neu erstellen“ wählen.</p>")
        if c["draft_hint"]:
            saved += af.msg(c["draft_hint"], error=True)
        if c["draft_due"]:
            saved += "<p class=muted>Der Entwurf wird gerade erstellt; Seite gleich neu laden.</p>"
        hidden = f"<input type=hidden name=kind value='{d['kind'] if d else 'antwort'}'>" + "".join(
            f"<input type=hidden name=q value={q['id']}>" for q in open_qs if asks)
        may_close = self.may(c, "close") and c["number"] and not c["done"] and not asks and not self.worker.open_children(cid)
        redraft = ("<button name=do value=redraft>Entwurf neu erstellen</button>"
                   if open_qs or self.worker.results(cid) else "")
        draft = (
            "<form class=k-draft method=post action='" + esc(cid) + "/entwurf'>"
            f"<input type=hidden name=seen value={(self.worker.last_sent(cid) or {'id': 0})['id']}>"
            f"<div class=muted>An: <strong>{esc(c['partner'])}</strong> · Betreff: {subj}</div>"
            f"{hidden}<textarea name=text aria-label='Antwort'>{esc(text)}</textarea>{saved}"
            "<div class=k-actions><button name=do value=save>Entwurf speichern</button>"
            + redraft
            + (f"<button name=do value=send{'' if may_close else ' class=primary'}>"
               f"{'Rückfrage senden' if asks else 'Zwischenstand senden' if interim else 'Senden'}</button>")
            + ("<button name=do value=sendclose class=primary>Senden und Vorgang schließen</button>" if may_close else "")
            + "</div>"
            "<p class=muted>Gesendet wird genau dieser Text, an diese Adresse, im selben Faden; "
            "eine Kopie kommt in den Ordner Gesendet und ein Eintrag in den Vorgang.</p></form>")
        if not self.may(c, "work"):
            draft = ("<p class=muted>Sie können diese Konversation lesen. Antworten kann, wer den Vorgang bearbeitet.</p>"
                     + (f"<p class=muted>Es liegt ein Entwurf:</p><pre>{esc(text)}</pre>" if d else ""))
        due = self.worker.overdue_at(c, msgs)
        info = af.facts([("Vorgang", esc(c["number"] or "— noch nicht angelegt")),
                         ("Eingang", esc(c["queue"] or "—")),
                         ("Absender", esc(c["partner"]))]
                        + ([("Antwort zugesagt bis", fmt_time(due) + (
                            " " + af.badge("überschritten", "error") if due < time.time() else ""))] if due else []))
        warn = af.msg(c["case_error"], error=True) if c["case_error"] else ""
        lab, tone = SORT_LABEL.get(c.get("sort_state") or "", SORT_LABEL[""])
        current = set(x.strip() for x in (c.get("category") or "").split(",") if x.strip())
        boxes = "".join(f"<label><input type=checkbox name=cat value='{esc(k['name'])}'"
                        f"{' checked' if k['name'] in current else ''}> {esc(k['name'])}</label>"
                        for k in self.worker.cfg.categories)
        log = []
        for srt in self.store.sortings(cid):
            by = {"regel": f"Regel ({srt['rule']})", "agent": f"Agent ({srt['model'] or '—'}, "
                  f"Konfidenz {srt['confidence']:.2f})", "person": f"von Hand: {srt['by_name']}"}.get(srt["by"], srt["by"])
            extra = f" — {srt['reason']}" if srt["reason"] and srt["by"] == "agent" else ""
            hint = f" ({srt['hint']})" if srt["hint"] else ""
            log.append(f"<li>{fmt_time(srt['at'])} · {esc(by)}: <strong>{esc(', '.join(srt['categories']))}</strong>"
                       f"{esc(extra)}{esc(hint)}</li>")
        sort_card = af.card("Einsortieren", (
            f"<div>Kategorie: <strong>{esc(c.get('category') or '—')}</strong> {af.badge(lab, tone)}</div>"
            + (f"<ol class=k-log>{''.join(log)}</ol>" if log else "")
            + (f"<form method=post action='{esc(cid)}/sortieren'><div class=k-cats>{boxes}</div>"
               "<button>Umsortieren</button> <span class=muted>wird ein Eintrag im Vorgang</span></form>"
               if self.may(c, "triage") else "")))
        kid_card = self.children_card(c, kids)
        body = (af.back("../", "Zu den Konversationen") + af.pagehead(c["subject"] or "(ohne Betreff)")
                + (af.msg(notice) if notice else "") + (af.msg(error, error=True) if error else "") + warn
                + af.card("Vorgang", info) + sort_card + kid_card + "".join(parts)
                + af.card("Rückfrage an den Absender" if asks else "Zwischenstand" if interim else "Antwort", draft))
        return self.page(c["subject"] or "Konversation", body)

    def review_form(self, c, m):
        if m["review"] == "offen" and not self.may(c, "work"):
            return "<div class=muted>Automatisch gesendet, wartet auf eine Nachprüfung.</div>"
        if m["review"] == "offen":
            return (f"<form class=k-review method=post action='{esc(c['id'])}/pruefen'><input type=hidden name=m value={m['id']}>"
                    "<strong>Automatisch gesendet, bitte nachprüfen.</strong>"
                    "<textarea name=text aria-label='Anmerkung' placeholder='Was war falsch? (nur bei einer Beanstandung nötig)'></textarea>"
                    "<div class=k-actions><button name=do value=ok class=primary>In Ordnung</button>"
                    "<button name=do value=bad>Beanstanden</button></div></form>")
        if m["review"]:
            word = "in Ordnung" if m["review"] == "ok" else "beanstandet"
            return (f"<div class=muted>Nachgeprüft von {esc(m['review_by'])}: {word}"
                    + (f" — {esc(m['review_text'])}" if m["review_text"] else "") + "</div>")
        return ""

    def children_card(self, c, kids):
        """Was die Bereiche tun: Kind-Vorgänge, ihre Rückfragen, ihre Ergebnisse."""
        if not kids:
            return ""
        rows = ""
        for k in kids:
            state = ("umsortiert, zählt nicht mehr" if k["dropped"] else k["status_label"] or "noch nicht angelegt")
            tone = "ok" if k["ended"] else "error" if k["error"] else "warn" if k["status"] == "waiting_reporter" else ""
            rows += (f"<tr><td>{esc(k['category'])}</td><td>{esc(k['queue'])}</td><td>{esc(k['number'] or '—')}</td>"
                     f"<td>{af.badge(state, tone)}</td><td class=k-res>{esc(k['result'] or k['error'] or '—')}</td></tr>")
        label = {"offen": ("offen", "warn"), "gesendet": ("beim Absender", ""), "weiter": ("Antwort unterwegs", ""),
                 "beantwortet": ("beantwortet", "ok"), "erledigt": ("nicht mehr nötig", "")}
        qs = ""
        for q in self.store.questions(c["id"]):
            word, tone = label[q["state"]]
            form = ""
            if q["state"] in ("offen", "gesendet") and self.may(c, "work"):
                form = (f"<details><summary>Selbst beantworten</summary><form method=post action='{esc(c['id'])}/rueckfrage'>"
                        f"<input type=hidden name=q value={q['id']}>"
                        "<textarea name=text aria-label='Antwort an den Bereich' required></textarea>"
                        "<div class=k-actions><button>An den Bereich geben</button></div></form></details>")
            qs += (f"<li>{esc(q['child'])} {af.badge(word, tone)}<pre class=k-q>{esc(q['text'])}</pre>{form}</li>")
        return af.card("In den Bereichen", af.table(
            "<tr><th>Kategorie</th><th>Bereich</th><th>Vorgang</th><th>Stand</th><th>Ergebnis</th></tr>", rows)
            + (f"<h3>Rückfragen</h3><ul class=k-log>{qs}</ul>" if qs else "")
            + "<p class=muted>Die Bereiche schreiben nie selbst an den Absender.</p>")

    # -------------------------------------------------------------- POST
    def do_POST(self):
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        if n > BODY_LIMIT:
            return self.send(413, "")
        raw = self.rfile.read(n) if n else b""
        who = self.who()
        if not who:
            return self.send(401, "")
        # Einmal zerlegt, und unten gilt nur dieses Ergebnis: prüfte die eine Stelle
        # „/k//<id>/entwurf“ und läse die andere sie doch, entfiele das Recht (CS 1293).
        hit = CONV_ACT.fullmatch(p)
        if p.startswith("/k/") and not hit:
            return self.send(404, "")
        cid, act = hit.groups() if hit else ("", "")
        conv = self.store.conversation(cid) if cid else None
        no = self.enter(who, ((conv or {}).get("number") or "") if cid else None)
        if no:
            return self.page(no[0], af.empty(no[1]), no[2])
        if not self.same_origin():
            return self.page("Abgelehnt", "<p>Dieses Formular kam nicht von dieser Seite.</p>", 403)
        form = parse_qs(raw.decode("utf-8", "replace"))
        if cid:
            if not conv or not self.may(conv):
                return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
            closes = act == "entwurf" and (form.get("do") or [""])[0] == "sendclose"
            if not self.may(conv, "triage" if act == "sortieren" else "work") or closes and not self.may(conv, "close"):
                return self.page("Kein Zugang", af.empty("Das kann nur, wer diesen Vorgang bearbeitet."), 403)
        if p == "/postfach":
            if not self.admin:
                return self.send(403, "")
            if (form.get("do") or [""])[0] != "resume":
                return self.send(400, "")
            self.store.set_state("auto_paused", "")
            print(f"Automatisches Senden wieder eingeschaltet von {who['name']}", flush=True)
            return self.mailbox_page(notice="Das automatische Senden ist wieder eingeschaltet.")
        if act == "pruefen":
            mid = (form.get("m") or [""])[0]
            good = (form.get("do") or [""])[0] == "ok"
            if not mid.isdigit() or not any(
                    m["id"] == int(mid) for m in self.store.messages(cid)):
                return self.page("Nicht gefunden", af.empty("Diese Mail gibt es nicht."), 404)
            try:
                self.worker.judge(int(mid), good, (form.get("text") or [""])[0].replace("\r\n", "\n")[:2000], who["name"])
            except ValueError as e:
                return self.conv_page(cid, {}, error=str(e))
            return self.conv_page(cid, {}, notice="Nachgeprüft: in Ordnung." if good else
                                  "Beanstandet. Das automatische Senden ist angehalten.")
        if act == "sortieren":
            try:
                cats = self.worker.resort(cid, form.get("cat") or [], who["name"])
            except ValueError as e:
                return self.conv_page(cid, {}, error=str(e))
            return self.conv_page(cid, {}, notice="Einsortiert: " + ", ".join(cats) + ".")
        if act == "rueckfrage":
            q = (form.get("q") or [""])[0]
            try:
                self.worker.answer_question(cid, int(q) if q.isdigit() else 0,
                                            (form.get("text") or [""])[0].replace("\r\n", "\n")[:5000], who["name"])
            except ValueError as e:
                return self.conv_page(cid, {}, error=str(e))
            return self.conv_page(cid, {}, notice="An den Bereich gegeben.")
        if act == "entwurf":
            text = (form.get("text") or [""])[0].replace("\r\n", "\n")[:20000]
            do = (form.get("do") or [""])[0]
            if do == "redraft":
                try:
                    self.worker.redraft(cid)
                except ValueError as e:
                    return self.conv_page(cid, {}, error=str(e))
                return self.conv_page(cid, {}, notice="Der Entwurf wird neu aus den Texten der Bereiche erstellt.")
            kind = (form.get("kind") or [""])[0]
            kind = kind if kind in worker_mod.DRAFT_KINDS else "antwort"
            if do not in ("send", "sendclose"):
                self.store.save_draft(cid, text, who["name"], kind=kind)
                return self.conv_page(cid, {}, notice="Entwurf gespeichert.")
            try:
                mid, copy, hint = self.worker.send_text(
                    cid, text, kind, (form.get("seen") or [""])[0], who["name"], question_ids={int(x) for x in form.get("q") or [] if x.isdigit()},
                    close=do == "sendclose")
            except worker_mod.AlreadySent as e:
                return self.conv_page(cid, {}, notice=str(e))
            except ValueError as e:
                return self.conv_page(cid, {}, error=f"Nicht gesendet: {e}")
            except Exception as e:  # noqa: BLE001
                print(f"Senden fehlgeschlagen: {type(e).__name__}", flush=True)
                return self.conv_page(cid, {}, error=f"Nicht gesendet: {type(e).__name__}. "
                                                     "Der Entwurf bleibt liegen.")
            return self.conv_page(cid, {}, error=hint, notice="Gesendet." + (
                " Der Vorgang ist geschlossen." if do == "sendclose" and not hint else "") + (
                "" if copy else " Keine Kopie unter Gesendet (Ordner nicht gefunden)."))
        return self.send(404, "")


def main():
    data = env("KONV_DATA_DIR", "/data")
    st = store_mod.Store(data)
    imap = mailbox.Imap(env("IMAP_HOST"), env("IMAP_PORT", "993"), env("IMAP_USER"), env("IMAP_PASSWORD"))
    smtp = mailbox.Smtp(env("SMTP_HOST"), env("SMTP_PORT", "465"), env("SMTP_USER"), env("SMTP_PASSWORD"))
    cases = mailbox.Cases(env("OAAP_CASES_URL"), env("OAAP_CASES_KEY"))
    w = worker_mod.Worker(st, imap, smtp, cases, config_from_env(), agent_from_env())
    srv = ThreadingHTTPServer(("0.0.0.0", int(env("PORT", "8000"))), Handler)
    srv.store, srv.worker = st, w
    print(f"Konversationen {VERSION}: Postfach {'ja' if imap.configured() else 'nein'}, "
          f"Senden {'ja' if smtp.configured() else 'nein'}, Vorgänge {'ja' if cases.configured() else 'nein'}, "
          f"Modell {'ja' if w.agent.configured() else 'nein'}",
          flush=True)
    if imap.configured():
        threading.Thread(target=w.run, daemon=True, name="abholer").start()
        threading.Thread(target=w.run_follow, daemon=True, name="bereiche").start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
