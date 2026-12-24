"""Die Seiten der Tafeln (RFC-0159): Liste, Tafel, Karte, Einrichten, Strom. Bildschirme: anzeige.py.

Ein Mixin für den Handler in app.py. Die Rechte-Funktionen kommen von dort (`R`): die Tafel
hat keinen eigenen Maßstab, wer einen Vorgang lesen oder ändern darf. Eine Tafel sieht, wer
ihren Bereich liest; was darauf liegt, sieht jede Person nur, soweit sie den Vorgang lesen darf.
"""
import html
import json
import os
import time
from types import SimpleNamespace
from urllib.parse import quote, unquote

import appframe as af
import tafel as T
from store import ENDED, STATUS_LABEL, Refused, _epoch

esc = html.escape
HERE = os.path.dirname(os.path.abspath(__file__))
R = SimpleNamespace()              # app.py trägt ein: page, can_see, can_read_internal, can_lead, ...
JS, CSS = "application/javascript; charset=utf-8", "text/css; charset=utf-8"
STATIC = {"/static/karte.js": JS, "/static/tafel.js": JS, "/static/tafel.css": CSS}
CHAT_CARDS = 40                    # je Spalte in einer Antwort an ein Modell
HERZ = 20                          # §7.5: Lebenszeichen, Sekunden
STROM_SEK = 300                    # §7.6: danach endet ein Strom planmäßig
ASSETS = ('<link rel=stylesheet href="/static/tafel.css"><script src="/static/karte.js" defer></script>'
          '<script src="/static/tafel.js" defer></script>')


def board_visible(who, b):
    return who.manager or who.may("read", b["queue"])


def visible_boards(who, store):
    return [b for b in store.boards.all() if board_visible(who, b)]


def works(who, c):
    return who.may("triage", c["queue"]) or R.is_assignee(who, c)


def card_to_change(who, c, b):
    """Der Vorgang als Karte dieser Tafel, wenn die Person ihn ändern darf. Seite und Chat fragen hier."""
    if not c or c.get("board") != b["id"] or not R.can_see(who, c):
        raise Refused("Diese Karte liegt nicht mehr auf der Tafel.")
    if not works(who, c):
        raise Refused("Diese Karte ändern die Zuständigen des Bereichs und wer zugewiesen ist.")
    return c


def options(pairs, cur):
    return "".join(f"<option value='{esc(k)}'{' selected' if k == cur else ''}>{esc(v)}</option>" for k, v in pairs)


def card_doc(who, c, b, names):
    """Was die Seite von einer Karte bekommt. Ein ausgeblendetes Feld geht gar nicht erst hinaus."""
    show = {k for k, v in b["settings"]["fields"].items() if v != "hidden"}
    d = {"nr": c["number"], "titel": c["title"], "phase": c["phase"], "status": c["status"],
         "status_text": STATUS_LABEL.get(c["status"], c["status"]), "fertig": c["status"] in ENDED,
         "darf": works(who, c) and c["status"] not in ENDED, "prozess": bool(c["tech"].get("process")),
         "schliessen": who.may("close", c["queue"]), "ablehnen": who.may("triage", c["queue"])}
    if b["settings"]["display"]["on"] and not c["screened"] and c["status"] not in ENDED:
        d["ungesichtet"] = True
    if "age" in show:
        d["seit"] = _epoch(c["phase_since"])
    for k in ("category", "priority", "due", "asset", "unit"):
        if k in show and c.get(k):
            d[k] = c[k]
    if "round" in show and c["round"] > 1:
        d["round"] = c["round"]
    if R.can_read_internal(who, c):      # wer zuständig ist, sieht auch im Vorgang nur, wer ihn bearbeitet
        if "responsible" in show and (c["responsible"] or c["assignee"]):
            d["responsible"] = names.get(c["responsible"] or c["assignee"], "?")
        if "resubmit" in show and c.get("resubmit"):
            d["resubmit"] = c["resubmit"]
    return d


# ---------------------------------------------------------------- im Chat (§10): board_read, card_move
def one_board(store, who, wanted=""):
    """(Tafel, None) -- ohne Angabe die einzige Tafel der Person; bei mehreren oder keiner (None, Liste)."""
    boards, wanted = visible_boards(who, store), (wanted or "").strip()
    if wanted:
        low = wanted.lower()
        hit = [b for b in boards if b["id"] == wanted] or [b for b in boards if b["title"].lower() == low]
        if not hit:
            raise Refused("Diese Tafel gibt es nicht, oder sie gehört zu keinem deiner Bereiche. Ohne board "
                          "kommt die Liste deiner Tafeln.")
    else:
        hit = boards
    if len(hit) != 1:
        return None, {"boards": [{"id": b["id"], "title": b["title"], "unit": b["unit"]} for b in hit],
                      "note": "Mehrere Tafeln: mit einer Kennung als board noch einmal aufrufen." if hit
                      else "Keine Tafel für die Bereiche dieser Person."}
    return hit[0], None


def card_facts(d, b, today):
    """Eine Karte (card_doc) für ein Modell, mit dem, was es nicht selbst rechnen soll."""
    k = {"number": d["nr"], "title": d["titel"], "status": d["status_text"], "may_move": d["darf"] and not d["prozess"]}
    if d["fertig"]:
        k["finished"] = True
    if d["prozess"]:
        k["in_process"] = True
    if d.get("ungesichtet"):
        k["not_screened"] = True
    if "seit" in d:
        k["days_in_column"] = max(0, int(time.time() // 86400 - d["seit"] // 86400))
        limit = b["settings"]["warn"][d["phase"]]
        if limit and k["days_in_column"] >= limit and not d["fertig"]:
            k["too_long"] = True
    if d.get("due") and d["due"] < today and not d["fertig"]:
        k["overdue"] = True
    k.update({x: d[x] for x in ("category", "due", "resubmit", "responsible", "asset", "unit", "round") if d.get(x)})
    if d.get("priority"):
        k["priority"] = dict(T.PRIORITIES).get(d["priority"], d["priority"])
    return k


def chat_board(store, who, wanted="", column=""):
    """Eine Tafel als Text für ein Modell: dieselben Karten und Felder wie auf der Seite."""
    b, liste = one_board(store, who, wanted)
    if not b:
        return liste
    if column and column not in T.PHASE_LABEL:
        raise Refused("Diese Spalte gibt es nicht: " + ", ".join(T.PHASE_LABEL) + ".")
    doc = BoardPages.board_doc(SimpleNamespace(store=store), who, b)
    today = time.strftime("%Y-%m-%d", time.gmtime())          # die Seite rechnet in der Zeit des Browsers
    cols = {k: [] for k, _ in T.PHASES}
    for d in doc["karten"]:
        cols[d["phase"]].append(card_facts(d, b, today))
    # Zahlen immer für alle Spalten: das Modell soll nicht selbst zählen
    out = {"board": {"id": b["id"], "title": b["title"], "unit": b["unit"]}, "url": f"/tafel/{quote(b['id'])}",
           "columns": []}
    for key, name in T.PHASES:
        offen = [k for k in cols[key] if not k.get("finished")]
        col = {"column": key, "name": name, "open": len(offen), "overdue": sum(1 for k in offen if k.get("overdue")),
               "too_long": sum(1 for k in offen if k.get("too_long"))}
        if column in ("", key):
            col["cards"] = cols[key][:CHAT_CARDS]
            if len(cols[key]) > CHAT_CARDS:
                col["not_listed"] = len(cols[key]) - CHAT_CARDS
        out["columns"].append(col)
    if doc["verdeckt"]:
        out["hidden_cards"] = doc["verdeckt"]
    return out


def chat_card(store, who, c, title):
    """Die Tafel der Karte, wenn die Person sie im Chat ändern darf. Der Titel steht auf der Bestätigungskarte, und
    die füllt das Modell: stimmt er nicht, hat die Person etwas anderes bestätigt, und es passiert nichts."""
    b = store.boards.get(c["board"]) if c and c.get("board") else None
    if not b or not board_visible(who, b):
        raise Refused("Dieser Vorgang liegt auf keiner Tafel, die du siehst.")
    card_to_change(who, c, b)
    if " ".join((title or "").split()) != " ".join(c["title"].split()):
        raise Refused(f"Titel und Nummer passen nicht zusammen. {c['number']} heißt „{c['title']}“.")
    return b


def chat_move(store, who, c, title, seen, to, reason):
    """Eine Karte verschieben. Auch die Spalte steht auf der Bestätigungskarte und muss stimmen."""
    b = chat_card(store, who, c, title)
    if seen not in T.PHASE_LABEL:
        raise Refused("from fehlt: die Spalte, in der die Karte jetzt liegt (board_read).")
    # screened=False: Verschieben im Chat gibt nichts für die Halle frei. Den Text für den Bildschirm
    # hat die Person hier nicht gelesen; freigeben geht auf der Tafel.
    store.boards.move(c, to, who.id, who.name, reason, seen=seen, screened=False)
    c = store.get(c["number"])
    out = {"number": c["number"], "title": c["title"], "moved": True, "column": c["phase"],
           "column_name": T.PHASE_LABEL[c["phase"]], "status": STATUS_LABEL.get(c["status"], c["status"])}
    if c["round"] > 1:
        out["round"] = c["round"]
    if b["settings"]["display"]["on"] and not c["screened"]:
        out["note"] = ("Der Bildschirm in der Halle zählt diese Karte nur. Den Titel gibt dort jemand aus dem Bereich "
                       "auf der Tafel frei („Auf die Tafel“).")
    return out


class BoardPages:
    # ------------------------------------------------------------ Verteiler
    def board_get(self, who, p, q):
        if p in STATIC:
            with open(os.path.join(HERE, p.lstrip("/")), "rb") as fh:
                return self.send(200, fh.read(), STATIC[p])
        if p == "/tafeln":
            return self.boards_page(who)
        if p == "/tafeln/bildschirm":
            return self.display_choose(who, (q.get("c") or [""])[0])
        bid, _, rest = unquote(p[len("/tafel/"):]).partition("/")
        b = self.store.boards.get(bid)
        if not b or not board_visible(who, b):
            if rest in ("karten", "strom") or rest.startswith("karte/"):
                return self.json(404, {"fehler": "Diese Tafel gibt es nicht."})
            return self.send(404, R.page("Nicht gefunden", af.empty("Diese Tafel gibt es nicht, oder sie gehört zu "
                                                                   "keinem deiner Bereiche. <a href='/tafeln'>Zu den Tafeln</a>")))
        if not rest:
            return self.board_page(who, b)
        if rest == "karten":
            nrs = [x for x in (q.get("nr") or [""])[0].split(",") if x]
            return self.json(200, self.board_doc(who, b, nrs or None))
        if rest.startswith("karte/"):
            return self.card_details(who, b, rest[len("karte/"):])
        if rest == "strom":
            return self.board_stream(who.id, b, self.headers.get("Last-Event-ID") or (q.get("ab") or [""])[0])
        if rest == "einrichten" and who.manager:
            return self.board_setup(who, b, (q.get("m") or [""])[0])
        return self.send(404, R.page("Nicht gefunden", af.empty("Diese Seite gibt es nicht. <a href='/tafeln'>Zu den Tafeln</a>")))

    def board_post(self, who, p, f):
        if p == "/tafeln":
            if not who.manager:
                raise Refused("Tafeln legt der Mandanten-Administrator an.")
            bid = self.store.boards.add(f.get("title"), f.get("queue", ""), f.get("unit"), who.id)
            return self.redirect(f"/tafel/{quote(bid)}/einrichten")
        bid, _, action = unquote(p[len("/tafel/"):]).partition("/")
        b = self.store.boards.get(bid)
        if not b or not board_visible(who, b):
            return self.json(404, {"fehler": "Diese Tafel gibt es nicht."})
        if action in ("einrichten", "loeschen"):
            if not who.manager:
                raise Refused("Tafeln richtet der Mandanten-Administrator ein.")
            if action == "loeschen":
                self.store.boards.remove(bid)
                return self.redirect("/tafeln")
            self.store.boards.save(bid, f.get("title"), f.get("unit"), settings_from(f))
            return self.redirect(f"/tafel/{quote(bid)}/einrichten?m=1")
        try:
            return self.json(200, {"nr": self.card_act(who, b, action, f)})
        except Refused as e:
            return self.json(400, {"fehler": str(e)})

    # ------------------------------------------------------------ Aktionen an Karten
    def card_act(self, who, b, action, f):
        boards = self.store.boards
        if action == "neu":
            phase = f.get("phase", "suggestion")
            if not who.may("triage" if phase != "suggestion" else "comment", b["queue"]):
                raise Refused("Neue Karten legen die Zuständigen des Bereichs an.")
            return boards.create(b, phase, f.get("title"), f.get("body", ""),
                                 {k: f[k] for k in ("priority", "category", "due", "asset", "public_text") if k in f},
                                 who.id, who.name, {"app": "vorgaenge", "user_id": who.id, "via": "board"},
                                 screened=who.may("triage", b["queue"]))
        c = card_to_change(who, self.store.get(f.get("number", "")), b)
        if action == "schieben":
            boards.move(c, f.get("to", ""), who.id, who.name, f.get("reason", ""), seen=f.get("from"),
                        screened=who.may("triage", c["queue"]))
        elif action == "fertig":
            if not who.may("close", c["queue"]):
                raise Refused("Fertig melden die Zuständigen des Bereichs.")
            boards.done(c, who.id, who.name)
        elif action == "ablehnen":
            if c["phase"] != "suggestion":
                raise Refused("Ablehnen geht nur bei Vorschlägen.")
            self.case_act(who, c, "status", {"status": "rejected", "text": f.get("reason", "")})
        elif action == "freigeben":
            if not who.may("triage", c["queue"]):
                raise Refused("Auf den Bildschirm geben die Zuständigen des Bereichs eine Karte.")
            if f.get("title", "") != c["title"] or f.get("text", "") != c["public_text"]:
                raise Refused("Die Karte wurde inzwischen geändert. Bitte noch einmal lesen.")
            boards.screen(c, who.id, who.name)
        elif action == "abnehmen":
            if not who.may("triage", c["queue"]):
                raise Refused("Abnehmen dürfen die Zuständigen des Bereichs.")
            boards.take_off(c, who.id, who.name)
        elif action == "karte":
            boards.set_card(c, b, {k: f[k] for k in ("title", "public_text", "priority", "category", "due", "asset") if k in f},
                            who.id, who.name, screens=who.may("triage", c["queue"]))
            # dieselben Aktionen und Rechte wie auf der Seite des Vorgangs
            if "responsible" in f and f["responsible"] != c["responsible"]:
                self.case_act(who, c, "rolle", {"role": "responsible", "uid": f["responsible"]})
            if "resubmit" in f and f["resubmit"] != c["resubmit"]:
                self.case_act(who, self.store.get(c["number"]), "wiedervorlage", {"date": f["resubmit"], "text": c["resubmit_note"]})
        else:
            raise Refused("Diese Aktion gibt es nicht.")
        return c["number"]

    def put_on_board(self, who, c, f):
        """Aus dem Vorgang heraus: /v/<nr>/tafel."""
        if not who.may("triage", c["queue"]):
            raise Refused("Auf eine Tafel legen ihn die Zuständigen des Bereichs.")
        if f.get("board") == "":
            return self.store.boards.take_off(c, who.id, who.name)
        b = self.store.boards.get(f.get("board", ""))
        if not b or not who.may("triage", b["queue"]):
            raise Refused("Diese Tafel gibt es nicht, oder du bearbeitest ihren Bereich nicht.")
        self.store.boards.put(c, b, f.get("phase", "plan"), who.id, who.name, title=f.get("title"))

    def board_form(self, who, c, base):
        """Der Kasten „Tafel“ auf der Seite des Vorgangs."""
        out, cur = "", self.store.boards.get(c["board"]) if c.get("board") else None
        if cur and board_visible(who, cur):
            out = (f"<p>Auf der Tafel <a href='/tafel/{quote(cur['id'])}'>{esc(cur['title'])}</a>, Spalte "
                   f"<b>{esc(T.PHASE_LABEL.get(c['phase'], ''))}</b>.</p>")
        if who.may("triage", c["queue"]) and c["status"] not in ENDED:
            ziele = [b for b in self.store.boards.all() if b["id"] != c.get("board") and who.may("triage", b["queue"])]
            to = [(b["id"], b["title"]) for b in ziele]
            if to:
                # §14.6: der Titel steht dann in der Halle -- vorher sagen und ändern lassen
                halle = ", ".join(b["title"] for b in ziele if b["settings"]["display"]["on"])
                titel = (f"<div style='flex:1 1 100%'><label for=tt>Titel des Vorgangs</label><input type=text id=tt name=title required "
                         f"maxlength=200 value='{esc(c['title'])}'><p class=muted>Der Titel ist auf dem Bildschirm in der Halle "
                         f"zu lesen: {esc(halle)}. Bitte keine Namen.</p></div>") if halle else ""
                out += (f"<form method=post action='{base}/tafel' class=inline><div><label for=tb>Auf eine Tafel legen</label>"
                        f"<select id=tb name=board>{options(to, '')}</select></div><div><label for=tp>Spalte</label>"
                        f"<select id=tp name=phase>{options(T.PHASES, 'plan')}</select></div>{titel}<button>Auflegen</button></form>")
            if cur:
                out += (f"<form method=post action='{base}/tafel' class=inline><input type=hidden name=board value=''>"
                        "<button>Von der Tafel nehmen</button></form>")
        return f"<h2>Tafel</h2>{out}" if out else ""

    # ------------------------------------------------------------ Daten der Tafel
    def board_doc(self, who, b, numbers=None):
        stand = f"{self.store.boards.hub.start}-{self.store.boards.stamp()}"     # VOR dem Lesen: lieber einmal zu viel laden
        rows = self.store.boards.cards(b["id"], numbers)
        names = {p["uid"]: p["name"] for p in self.store.people()}
        seen = [c for c in rows if R.can_see(who, c)]
        doc = {"stand": stand, "v": R.version, "zeit": time.time(), "karten": [card_doc(who, c, b, names) for c in seen]}
        if numbers is None:
            doc["verdeckt"] = len(rows) - len(seen)
            doc["runde"] = (self.store.boards.meeting(b["id"]) or {"id": 0})["id"]
        return doc

    def card_details(self, who, b, number):
        c = self.store.get(number)
        if not c or c.get("board") != b["id"] or not R.can_see(who, c):
            return self.json(404, {"fehler": "Diese Karte liegt nicht mehr auf der Tafel."})
        names = {p["uid"]: p["name"] for p in self.store.people()}
        d = card_doc(who, c, b, names)
        d.update(body=c["body"][:4000], url=f"/v/{quote(c['number'])}", public_text=c["public_text"])
        if d["darf"]:
            d["werte"] = {k: c[k] for k in ("title", "public_text", "priority", "category", "due", "asset")}
            if R.can_set_roles(who, c):
                d["werte"]["responsible"] = c["responsible"]
                works_here = {m["uid"] for m in self.store.members(c["queue"])} | {c["responsible"]} - {""}
                d["personen"] = sorted(({"id": u, "name": n} for u, n in names.items()
                                        if u in works_here), key=lambda x: x["name"].lower())
            if R.can_lead(who, c):
                d["werte"]["resubmit"] = c["resubmit"]
        d["verlauf"] = [phase_line(e) for e in R.visible_entries(who, c) if e["type"] == "phase"][-6:]
        return self.json(200, d)

    def board_stream(self, uid, b, stand, kurz=False):
        """§7.2: nur Zähler und Nummern, für einen Bildschirm (`kurz`) nicht einmal die Nummern.
        Das Gateway fragt die Anmeldung beim ÖFFNEN; deshalb endet jeder Strom nach fünf
        Minuten, und Inhalte gehen nie darüber."""
        hub, boards = self.store.boards.hub, self.store.boards
        if not hub.enter(uid):
            return self.send(503, json.dumps({"fehler": "zu viele offene Tafeln"}), "application/json; charset=utf-8",
                             headers={"Retry-After": "15"})
        try:
            self.close_connection = True
            self.connection.settimeout(60)       # ein eingeschlafener Betrachter hält keinen Thread
            self.send_response(200)
            for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("Connection", "close")):
                self.send_header(k, v)
            self.end_headers()
            if self.command == "HEAD":
                return None
            seen, ende, herz = hub.parse(stand), time.monotonic() + STROM_SEK, 0.0
            while True:
                nrs, hi = boards.changes(b["id"], seen)
                seen = hi
                now = time.monotonic()
                if kurz and (nrs or nrs is None):
                    self._event(hub, hi, "neu", {})
                elif nrs is None:
                    self._event(hub, hi, "alles", {})
                elif nrs:
                    self._event(hub, hi, "karten", {"nr": nrs})
                elif now >= ende:
                    return self._event(hub, hi, "ende", {})
                elif now >= herz:
                    self._event(hub, hi, "herz", {"v": R.version})     # andere Version: die Seite lädt sich neu
                else:
                    hub.wait(seen, min(herz, ende) - now)
                    continue
                herz = time.monotonic() + HERZ
        except OSError:
            return None
        finally:
            hub.leave(uid)

    def _event(self, hub, nr, art, data):
        self.wfile.write(f"id: {hub.start}-{nr}\nevent: {art}\ndata: {json.dumps(data)}\n\n".encode())
        self.wfile.flush()

    # ------------------------------------------------------------ Seiten
    def boards_page(self, who):
        qt = {q["id"]: q["title"] for q in self.store.queues()}
        tiles = "".join(
            f"<a class=tile href='/tafel/{quote(b['id'])}'><span class=t>{esc(b['title'])}</span>"
            f"<span class=d>{esc(' · '.join(x for x in (b['unit'], 'Bereich ' + qt.get(b['queue'], b['queue']), 'mit Bildschirm' if b['settings']['display']['on'] else '') if x))}</span></a>"
            for b in visible_boards(who, self.store))
        body = ("<p>Eine Tafel zeigt Vorgänge eines Teams oder Ortes in den Spalten Vorschläge, Plan, Do, Check und Act. "
                "Änderungen erscheinen bei allen sofort. Auf eine Tafel kommt nur, was jemand darauf legt.</p>"
                + (f"<div class=tiles>{tiles}</div>" if tiles else af.empty(
                    "Noch keine Tafel." if who.manager else "Keine Tafel für deine Bereiche.")))
        if who.manager:
            body += ("<h2>Tafel anlegen</h2><form method=post action=/tafeln class=inline>"
                     "<div><label for=t>Titel</label><input type=text id=t name=title maxlength=80 required></div>"
                     "<div><label for=u>Team oder Ort (Text)</label><input type=text id=u name=unit maxlength=80></div>"
                     f"<div><label for=q>Bereich, dessen Zuständige daran arbeiten</label><select id=q name=queue>{options(qt.items(), '')}"
                     "</select></div><button class=primary>Anlegen</button></form>"
                     "<p class=muted>Neue Karten werden Vorgänge in diesem Bereich. Einen Bereich und seine Zuständigen "
                     "legst du auf der Seite <a href=/bereiche>Bereiche</a> an.</p>")
        return self.send(200, R.page("Tafeln", body, "boards"))

    def board_page(self, who, b):
        cfg = config(b, neu=("triage" if who.may("triage", b["queue"]) else "comment" if who.may("comment", b["queue"]) else ""))
        setup = f"<a class=oaap-btn href='/tafel/{quote(b['id'])}/einrichten'>Einrichten</a>" if who.manager else ""
        body = (ASSETS + f"<div id=tafel data-cfg='{esc(json.dumps(cfg, ensure_ascii=False))}'><div class=t-kopf>"
                f"<h1>{esc(b['title'])}</h1>" + (f"<span class=muted>{esc(b['unit'])}</span>" if b["unit"] else "")
                + "<span id=t-lage role=status>verbinde …</span><span class=t-platz></span>"
                "<label class=t-ansicht>Ansicht <select id=t-layout>" + options(T.LAYOUTS, b["settings"]["layout"]) + "</select></label>"
                + ("<button type=button class=primary id=t-neu>Neue Karte</button>" if cfg["neu"] else "")
                + f"<button type=button id=t-voll>Vollbild</button>{setup}</div><div id=t-spalten></div>"
                f"<p id=t-verdeckt class=muted></p>{R.meeting_section(self.store, who, b)}<noscript>Die Tafel braucht JavaScript. Die Vorgänge stehen auch in der "
                "<a href='/'>Übersicht</a>.</noscript></div>")
        return self.send(200, R.page(b["title"], body, "boards", h1=False, obj=f"Tafel:{b['id']}", obj_title=b["title"]))

    def board_setup(self, who, b, saved):
        s = b["settings"]
        rows = "".join(f"<tr><td>{esc(lbl)}</td><td><select name='f_{k}'>{options(T.PLACES, s['fields'][k])}</select></td></tr>"
                       for k, lbl in T.FIELDS)
        cats = s["categories"] + [{"name": "", "color": "neutral", "symbol": ""}] * min(3, T.CATEGORIES_MAX - len(s["categories"]))
        crow = "".join(f"<tr><td><input type=text name='c_name_{i}' value='{esc(c['name'])}' maxlength=40 aria-label='Name'></td>"
                       f"<td><select name='c_color_{i}' aria-label='Farbe'>{options(T.COLORS, c['color'])}</select></td>"
                       f"<td><input type=text name='c_symbol_{i}' value='{esc(c['symbol'])}' maxlength=2 size=3 aria-label='Zeichen'></td></tr>"
                       for i, c in enumerate(cats))
        warn = "".join(f"<div><label for=w_{k}>{esc(lbl)}</label><input type=number id=w_{k} name=w_{k} min=0 max=365 "
                       f"value={s['warn'][k]}></div>" for k, lbl in T.PHASES)
        body = (ASSETS + (af.msg("Gespeichert. Offene Tafeln haben es schon übernommen.") if saved else "")
                + "<div class=t-einrichten><form method=post id=t-form>"
                f"<div class=inline-felder><div><label for=t>Titel</label><input type=text id=t name=title maxlength=80 required value='{esc(b['title'])}'></div>"
                f"<div><label for=u>Team oder Ort (Text)</label><input type=text id=u name=unit maxlength=80 value='{esc(b['unit'])}'></div>"
                f"<div><label for=l>Ansicht</label><select id=l name=layout>{options(T.LAYOUTS, s['layout'])}</select></div>"
                f"<div><label for=d>Kartengröße</label><select id=d name=design>{options(T.DESIGNS, s['design'])}</select></div></div>"
                f"<h2>Was eine Karte zeigt</h2><table class=oaap-table><tbody>{rows}</tbody></table>"
                "<h2>Kategorien</h2><table class=oaap-table><thead><tr><th>Name</th><th>Farbe</th><th>Zeichen</th></tr></thead>"
                f"<tbody>{crow}</tbody></table><p class=muted>Leere Zeilen zählen nicht. Eine gelöschte Kategorie bleibt auf "
                "Karten stehen, die sie schon haben.</p>"
                f"<h2>Hervorheben nach so vielen Tagen in der Spalte</h2><div class=inline-felder>{warn}</div><p class=muted>0 = nie</p>"
                + self.display_setup(who, b)
                + "<p><button class=primary>Speichern</button></p></form>"
                f"<aside><h2>Vorschau</h2><div id=t-vorschau data-cfg='{esc(json.dumps(config(b), ensure_ascii=False))}'></div>{self.display_titles(who, b)}</aside></div>"
                f"<h2>Tafel löschen</h2><form method=post action='/tafel/{quote(b['id'])}/loeschen'><button>Löschen</button> "
                "<span class=muted>Geht nur ohne offene Karten. Die Vorgänge bleiben.</span></form>")
        return self.send(200, R.page(f"Tafel „{b['title']}“ einrichten", body, "boards",
                                     back=af.back(f"/tafel/{quote(b['id'])}", "Zur Tafel")))


def config(b, neu=""):
    s = b["settings"]
    return {"id": b["id"], "v": R.version, "bildschirm": s["display"]["on"], "neu": neu, "herz": HERZ, "phasen": [list(x) for x in T.PHASES], "felder": s["fields"],
            "namen": dict(T.FIELDS), "warn": s["warn"], "kategorien": s["categories"], "design": s["design"],
            "layout": s["layout"], "prioritaeten": [list(x) for x in T.PRIORITIES]}


def settings_from(f):
    return {"display": {"layout": f.get("d_layout"), "design": f.get("d_design"),
                        **{k: f.get(f"d_{k}") == "1" for k in ("on", "names", "suggest")}},
            "layout": f.get("layout"), "design": f.get("design"), "fields": {k: f.get(f"f_{k}") for k, _ in T.FIELDS},
            "warn": {k: f.get(f"w_{k}") for k, _ in T.PHASES},
            "categories": [{"name": f.get(f"c_name_{i}"), "color": f.get(f"c_color_{i}"), "symbol": f.get(f"c_symbol_{i}")}
                           for i in range(T.CATEGORIES_MAX)]}


def phase_line(e):
    d = e["data"]
    return {"at": e["at"], "wer": e["actor_name"], "von": T.PHASE_LABEL.get(d.get("from"), ""),
            "nach": T.PHASE_LABEL.get(d.get("to"), ""), "grund": e["text"]}


def entry_head(e):
    """Der Kopf eines Eintrags im Verlauf des Vorgangs -- '' = kein Eintrag der Tafel."""
    d = e["data"]
    if e["type"] == "phase":
        r = f", Runde {d['round']}" if (d.get("round") or 1) > 1 else ""
        return f"Tafel: {esc(T.PHASE_LABEL.get(d.get('from'), ''))} → {esc(T.PHASE_LABEL.get(d.get('to'), ''))}{r}"
    if e["type"] == "board":
        if d.get("event") == "screened":
            return "gesichtet, auch auf dem Bildschirm zu lesen"
        return ("auf die Tafel gelegt, Spalte " + esc(T.PHASE_LABEL.get(d.get("phase"), "")) if d.get("event") == "put"
                else "von der Tafel genommen")
    if e["type"] == "card":
        lab, pr = dict(T.FIELDS, title="Titel", public_text="Text für den Bildschirm"), dict(T.PRIORITIES)
        return "Karte geändert: " + esc("; ".join(
            f"{lab.get(k, k)} {pr.get(a, a) or '–'} → {pr.get(z, z) or '–'}" for k, (a, z) in (d.get("changes") or {}).items()))
    return ""
