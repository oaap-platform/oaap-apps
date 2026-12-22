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

Gebaut wie jede Referenz-App: kein eigener Login, ein HTTP-Port, Daten nur
unter /data, Logs nach stdout, nur Standardbibliothek.
"""
import html
import os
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
import worker as worker_mod  # noqa: E402

VERSION = "0.4.0"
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
        categories=env("KONV_CATEGORIES"), rules=env("KONV_RULES"), threshold=threshold_from_env(),
        follow_seconds=max(10, int(env("KONV_FOLLOW_SECONDS", "30") or 30)))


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
                                         style=STYLE, tabs=[("./", "Konversationen"), ("postfach", "Postfach")],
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

    def allowed(self, who):
        # Stufe 1: die Administration des Mandanten (Route admin). Die Leute des
        # Bereichs „Posteingang“ kommen mit Stufe 2 über /authz/effective.
        return bool(who) and bool({"admin", "tenant_admin"} & who["roles"])

    # -------------------------------------------------------------- GET
    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        if p == "/healthz":
            return self.send(200, "ok", "text/plain")
        who = self.who()
        if not who:
            return self.page("Nicht angemeldet", "<p>Bitte über die Plattform anmelden.</p>", 401)
        if not self.allowed(who):
            return self.page("Kein Zugang", af.empty("Diese Seite ist für die Administration des Mandanten."), 403)
        q = parse_qs(u.query)
        if p == "/":
            return self.home(q)
        if p == "/postfach":
            return self.mailbox_page()
        if p.startswith("/k/"):
            return self.conv_page(p[3:].strip("/"), q)
        return self.page("Nicht gefunden", af.empty("Diese Seite gibt es nicht. <a href='./'>Zur Übersicht</a>"), 404)

    def home(self, q):
        rows = self.store.conversations()
        if not rows:
            body = af.pagehead("Konversationen") + af.empty(
                "Noch keine Mail. Neue Mails an das Postfach erscheinen hier und als Vorgang im Posteingang.")
            return self.page("Konversationen", body)
        trs = []
        for c in rows:
            state, tone = self.stand(c)
            badge = af.badge(state, tone)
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
                   f"sortiert; {st['umsortiert']}-mal von Hand (um)sortiert.</p>")
        body = af.pagehead("Konversationen") + summary + af.table(head, "".join(trs))
        return self.page("Konversationen", body)

    def stand(self, c):
        """Wer ist dran? (§10)"""
        kids = [k for k in self.store.children(c["id"]) if not k["dropped"]]
        done = sum(1 for k in kids if k["ended"])
        if c["done"]:
            return "abgeschlossen", "ok"
        if c["has_draft"]:
            return "Entwurf liegt", "warn"
        if self.store.questions(c["id"], "offen"):
            return "Rückfrage aus einem Bereich", "warn"
        if self.store.questions(c["id"], "gesendet"):
            return "wartet auf den Absender", ""
        if kids and done < len(kids):
            return f"in den Bereichen ({done} von {len(kids)} fertig)", ""
        return ("wartet auf Antwort", "warn") if c["last_dir"] == "in" else ("beantwortet", "")

    def mailbox_page(self):
        cfg = self.worker.cfg
        s = self.store
        err = s.get_state("last_error") or s.get_state("follow_error")
        facts = af.facts([
            ("Postfach", esc(self.worker.imap.user or "— (Destination imap nicht gebunden)")),
            ("Gesammelte Adressen", esc(", ".join(cfg.addresses) or "—")),
            ("Absender der Antworten", esc(cfg.from_addr or "—")),
            ("Eingang der Vorgänge", esc(cfg.queue)),
            ("Nach dem Abholen", {"move": "ins Archiv verschieben", "seen": "als gelesen markieren",
                                   "keep": "liegen lassen"}[cfg.after]),
            ("Eingangsbestätigung", "automatisch" if cfg.ack else "aus"),
            ("Was hinausgeht", "jede Antwort ist ein Entwurf, den ein Mensch sendet"),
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
        body = af.pagehead("Postfach") + (af.msg(f"Letzter Fehler: {err}", error=True) if err else "") + af.card(
            "Einstellungen", facts + "<p class=muted>Ändern mit <code>oaap app config set</code> "
            "(KONV_ADDRESSES, KONV_QUEUE, KONV_ACK, KONV_AFTER, KONV_FROM_NAME, KONV_URL).</p>") + sort_card
        return self.page("Postfach", body, active="postfach")

    def conv_page(self, cid, q, notice="", error=""):
        c = self.store.conversation(cid)
        if not c:
            return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
        msgs = self.store.messages(cid)
        parts = []
        for m in msgs:
            kind = {"ack": "Eingangsbestätigung (automatisch)", "answer": f"Antwort von {m['by_name']}",
                    "question": f"Rückfrage von {m['by_name']}"}.get(
                m["kind"], "") if m["direction"] == "out" else ""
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
                f"<div class=muted>{esc(m['subject'])}</div><pre>{esc(m['text'] or '(kein Text)')}</pre>{atts}</article>")
        d = self.store.draft(cid)
        greet = c["partner_name"] or ""
        text = d["text"] if d else f"Guten Tag{' ' + greet if greet else ''},\n\n\n\nFreundliche Grüße\n"
        subj = esc(worker_mod.mail.reply_subject(c["subject"], c["number"]))
        saved = (f"<div class=muted>Entwurf {'aus den Texten der Bereiche' if d['source'] == 'app' else 'geschrieben vom Agenten (vor 0.4.0)' if d['source'] == 'agent' else 'gespeichert von ' + esc(d['by_name'])}"
                 f", {fmt_time(d['at'])}</div>" if d else "")
        kids, open_qs = self.store.children(cid), self.store.questions(cid, "offen")
        asks = bool(d) and d["kind"] == "frage"
        if d and d["source"] == "app":
            saved += "<p class=muted>Die Texte der Bereiche stehen hier im Wortlaut. Vor dem Senden lesen und glätten.</p>"
        if d and d["source"] == "agent":
            saved += ("<p class=muted>Ein Modell hat diesen Entwurf formuliert, er kann falsche Sätze enthalten. "
                      "Besser „Entwurf neu erstellen“ wählen.</p>")
        if c["draft_hint"]:
            saved += af.msg(c["draft_hint"], error=True)
        if c["draft_due"]:
            saved += "<p class=muted>Der Entwurf wird gerade erstellt; Seite gleich neu laden.</p>"
        hidden = f"<input type=hidden name=kind value='{'frage' if asks else 'antwort'}'>" + "".join(
            f"<input type=hidden name=q value={q['id']}>" for q in open_qs if asks)
        may_close = c["number"] and not c["done"] and not asks and not self.worker.open_children(cid)
        redraft = ("<button name=do value=redraft>Entwurf neu erstellen</button>"
                   if open_qs or self.worker.results(cid) else "")
        draft = (
            "<form class=k-draft method=post action='" + esc(cid) + "/entwurf'>"
            f"<div class=muted>An: <strong>{esc(c['partner'])}</strong> · Betreff: {subj}</div>"
            f"{hidden}<textarea name=text aria-label='Antwort'>{esc(text)}</textarea>{saved}"
            "<div class=k-actions><button name=do value=save>Entwurf speichern</button>"
            + redraft
            + (f"<button name=do value=send{'' if may_close else ' class=primary'}>"
               f"{'Rückfrage senden' if asks else 'Senden'}</button>")
            + ("<button name=do value=sendclose class=primary>Senden und Vorgang schließen</button>" if may_close else "")
            + "</div>"
            "<p class=muted>Gesendet wird genau dieser Text, an diese Adresse, im selben Faden; "
            "eine Kopie kommt in den Ordner Gesendet und ein Eintrag in den Vorgang.</p></form>")
        info = af.facts([("Vorgang", esc(c["number"] or "— noch nicht angelegt")),
                         ("Eingang", esc(c["queue"] or "—")),
                         ("Absender", esc(c["partner"]))])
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
            + f"<form method=post action='{esc(cid)}/sortieren'><div class=k-cats>{boxes}</div>"
              "<button>Umsortieren</button> <span class=muted>wird ein Eintrag im Vorgang</span></form>"))
        kid_card = self.children_card(c, kids)
        body = (af.back("../", "Zu den Konversationen") + af.pagehead(c["subject"] or "(ohne Betreff)")
                + (af.msg(notice) if notice else "") + (af.msg(error, error=True) if error else "") + warn
                + af.card("Vorgang", info) + sort_card + kid_card + "".join(parts)
                + af.card("Rückfrage an den Absender" if asks else "Antwort", draft))
        return self.page(c["subject"] or "Konversation", body)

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
            if q["state"] in ("offen", "gesendet"):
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
        if not self.allowed(who):
            return self.send(403, "")
        if not self.same_origin():
            return self.page("Abgelehnt", "<p>Dieses Formular kam nicht von dieser Seite.</p>", 403)
        form = parse_qs(raw.decode("utf-8", "replace"))
        if p.startswith("/k/") and p.endswith("/sortieren"):
            cid = p[3:-len("/sortieren")].strip("/")
            if not self.store.conversation(cid):
                return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
            try:
                cats = self.worker.resort(cid, form.get("cat") or [], who["name"])
            except ValueError as e:
                return self.conv_page(cid, {}, error=str(e))
            return self.conv_page(cid, {}, notice="Einsortiert: " + ", ".join(cats) + ".")
        if p.startswith("/k/") and p.endswith("/rueckfrage"):
            cid = p[3:-len("/rueckfrage")].strip("/")
            if not self.store.conversation(cid):
                return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
            q = (form.get("q") or [""])[0]
            try:
                self.worker.answer_question(cid, int(q) if q.isdigit() else 0,
                                            (form.get("text") or [""])[0].replace("\r\n", "\n")[:5000], who["name"])
            except ValueError as e:
                return self.conv_page(cid, {}, error=str(e))
            return self.conv_page(cid, {}, notice="An den Bereich gegeben.")
        if p.startswith("/k/") and p.endswith("/entwurf"):
            cid = p[3:-len("/entwurf")].strip("/")
            if not self.store.conversation(cid):
                return self.page("Nicht gefunden", af.empty("Diese Konversation gibt es nicht."), 404)
            text = (form.get("text") or [""])[0].replace("\r\n", "\n")[:20000]
            do = (form.get("do") or [""])[0]
            if do == "redraft":
                try:
                    self.worker.redraft(cid)
                except ValueError as e:
                    return self.conv_page(cid, {}, error=str(e))
                return self.conv_page(cid, {}, notice="Der Entwurf wird neu aus den Texten der Bereiche erstellt.")
            kind = "frage" if (form.get("kind") or [""])[0] == "frage" else "antwort"
            self.store.save_draft(cid, text, who["name"], kind=kind)
            if do not in ("send", "sendclose"):
                return self.conv_page(cid, {}, notice="Entwurf gespeichert.")
            try:
                mid, copy, hint = self.worker.send_draft(
                    cid, who["name"], question_ids={int(x) for x in form.get("q") or [] if x.isdigit()},
                    close=do == "sendclose")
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
