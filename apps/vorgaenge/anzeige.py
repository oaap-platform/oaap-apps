"""Tafeln auf einem Bildschirm ohne Anmeldung (RFC-0159 §14.6, Stufe 2b).

Ein gekoppelter Bildschirm ist kein Mensch. Die Plattform weist ihn mit `X-OAAP-Terminal:
display:<Schlüssel>` aus, und er erreicht in dieser App genau die Wege unter /anzeige/<Tafel>.
Das Gateway hält ihn dort schon fest; diese App prüft es noch einmal selbst.

Was hinausgeht, steht in display_card(): eine feste Liste. Ein neues Feld am Vorgang kommt
nur auf den Bildschirm, wenn es jemand dort einträgt.
"""
import hashlib
import html
import json
import os
import re
import time
from urllib.parse import quote, unquote

import appframe as af
import tafel as T
from store import ENDED, Refused, _epoch
from tafel_web import CSS, HERE, HERZ, JS, R, board_visible, options, visible_boards

esc = html.escape
STATIC = {"karte.js": JS, "anzeige.js": JS, "tafel.css": CSS, "anzeige.css": CSS}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "form-action 'self'; base-uri 'none'; frame-ancestors 'self'")
AUS = ("<!doctype html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width'>"
       "<meta http-equiv=refresh content=60><title>Bildschirm</title><h1>Hier ist gerade nichts zu sehen</h1>"
       "<p>Diese Tafel gibt es nicht, oder ihr Bildschirm ist ausgeschaltet. Die Seite versucht es jede Minute neu.</p></html>")


def supported():
    """Setzt die Plattform die Kopfzeile, und entfernt sie die eines Fremden?"""
    return "x-oaap-terminal" in {h.strip().lower() for h in os.environ.get("OAAP_IDENTITY_HEADERS", "").split(",")}


def display_card(c, b, names):
    """Eine Karte für den Bildschirm. Nummer nur, wenn sie auf der Karte steht; Name nur, wenn erlaubt."""
    f = b["settings"]["fields"]

    def shows(k):
        return f[k] != "hidden"
    d = {"k": hashlib.sha256(("anzeige:" + c["id"]).encode()).hexdigest()[:16],
         "titel": c["title"], "phase": c["phase"], "fertig": c["status"] in ENDED}
    if c["public_text"]:
        d["text"] = c["public_text"]
    if shows("age"):
        d["seit"] = _epoch(c["phase_since"])
    for k in ("category", "priority", "due", "asset", "unit"):
        if shows(k) and c[k]:
            d[k] = c[k]
    if shows("round") and c["round"] > 1:
        d["round"] = c["round"]
    if f["number"] == "card":
        d["nr"] = c["number"]
    if b["settings"]["display"]["names"] and shows("responsible") and (c["responsible"] or c["assignee"]):
        d["responsible"] = names.get(c["responsible"] or c["assignee"], "")
    return d


def display_config(b, preview):
    s = b["settings"]
    d = s["display"]
    fields = {k: v for k, v in s["fields"].items() if v != "hidden" and k != "resubmit"
              and (k != "responsible" or d["names"]) and (k != "number" or v == "card")}
    return {"id": b["id"], "v": R.version, "titel": b["title"], "unit": b["unit"], "herz": HERZ,
            "phasen": [list(x) for x in T.PHASES], "felder": fields,
            "namen": {k: v for k, v in T.FIELDS if k in fields}, "warn": s["warn"], "kategorien": s["categories"],
            "design": d["design"], "layout": d["layout"], "vorschlag": d["suggest"], "vorschau": preview, "an": d["on"]}


class DisplayPages:
    # ------------------------------------------------------------ der Bildschirm
    def is_display(self):
        return self.headers.get("X-OAAP-Terminal", "").strip().lower().startswith("display:")

    def display_board(self, p):
        """(Tafel, Rest des Weges) -- nur, wenn ihr Bildschirm an ist und die Kopfzeile von der Plattform kommt."""
        if not p.startswith("/anzeige/") or not supported():
            return None, ""
        bid, _, rest = unquote(p[len("/anzeige/"):]).partition("/")
        b = self.store.boards.get(bid)
        return (b if b and b["settings"]["display"]["on"] else None), rest

    def display_get(self, p, q):
        b, rest = self.display_board(p)
        if b:
            uid = self.headers.get("X-OAAP-Terminal", "").strip()[:80]
            return self.display_serve(b, rest, q, uid, None)
        if p.startswith("/anzeige/") and p.count("/") == 2:
            # sonst stünde nach dem Einschalten der Tafel bis zum nächsten Neustart eine tote Seite
            return self.send(404, AUS)
        return self.json(404, {"fehler": "Nicht gefunden."})

    def display_post(self, p):
        b, rest = self.display_board(p)
        if not b or rest != "vorschlag" or not b["settings"]["display"]["suggest"]:
            return self.json(404, {"fehler": "Nicht gefunden."})
        if not self.same_origin():
            return self.json(403, {"fehler": "Nicht von dieser Seite."})
        try:
            f = self.form()
            self.store.boards.suggest(b, self.headers.get("X-OAAP-Terminal", "").strip()[len("display:"):][:64],
                                      unquote(self.headers.get("X-OAAP-Display-Name", "")).strip()[:80],
                                      f.get("title"), f.get("text"), (f.get("category") or "").strip())
        except T.Full as e:
            return self.json(429, {"fehler": str(e)})
        except (Refused, UnicodeDecodeError) as e:
            return self.json(400, {"fehler": str(e) if isinstance(e, Refused) else "Das lässt sich nicht lesen."})
        return self.json(200, {"ok": True})

    # ------------------------------------------------------------ dieselbe Adresse, angemeldet: die Vorschau
    def display_preview(self, who, p, q):
        bid, _, rest = unquote(p[len("/anzeige/"):]).partition("/")
        b = self.store.boards.get(bid)
        if not b or not board_visible(who, b):
            return self.send(404, R.page("Nicht gefunden", af.empty("Diese Tafel gibt es nicht, oder sie gehört zu "
                                                                   "keinem deiner Bereiche. <a href='/tafeln'>Zu den Tafeln</a>")))
        return self.display_serve(b, rest, q, who.id, who)

    def display_serve(self, b, rest, q, uid, who):
        if not rest:
            return self.display_page(b, who)
        if rest == "karten":
            return self.json(200, self.display_doc(b, who))
        if rest == "strom":
            return self.board_stream(uid, b, self.headers.get("Last-Event-ID") or (q.get("ab") or [""])[0], kurz=True)
        if rest.startswith("static/") and rest[len("static/"):] in STATIC:
            name = rest[len("static/"):]
            with open(os.path.join(HERE, "static", name), "rb") as fh:
                return self.send(200, fh.read(), STATIC[name])
        return self.json(404, {"fehler": "Nicht gefunden."})

    def display_doc(self, b, who):
        """Die Karten. Eine angemeldete Person bekommt in der Vorschau nur, was sie auch auf der
        Tafel lesen darf; den Rest nennt eine Zahl."""
        stand = f"{self.store.boards.hub.start}-{self.store.boards.stamp()}"
        rows = [c for c in self.store.boards.cards(b["id"]) if c["screened"] and c["status"] != "rejected"]
        names = {p["uid"]: p["name"] for p in self.store.people()} if b["settings"]["display"]["names"] else {}
        seen = [c for c in rows if who is None or R.can_see(who, c)]
        doc = {"stand": stand, "v": R.version, "zeit": time.time(), "cfg": display_config(b, who is not None),
               "karten": [display_card(c, b, names) for c in seen], "offen": self.store.boards.unscreened(b["id"])}
        if who is not None:
            doc["verdeckt"] = len(rows) - len(seen)
        return doc

    def display_page(self, b, who):
        cfg = display_config(b, who is not None)
        base = f"/anzeige/{quote(b['id'])}"
        bar = ""
        if who is not None:
            bar = ("<p id=a-vorschau>Vorschau: So sieht der Bildschirm in der Halle diese Tafel. "
                   + ("" if cfg["an"] else "<b>Der Bildschirm ist noch ausgeschaltet.</b> ")
                   + f"<span id=t-verdeckt></span> <a href='/tafel/{quote(b['id'])}'>Zur Tafel</a></p>")
        body = (f"<!doctype html><html lang=de><head><meta charset=utf-8>"
                f"<meta name=viewport content='width=device-width,initial-scale=1'><title>{esc(b['title'])}</title>"
                f"<link rel=icon href='data:,'><link rel=stylesheet href='{base}/static/anzeige.css'>"
                f"<link rel=stylesheet href='{base}/static/tafel.css'>"
                f"<script src='{base}/static/karte.js' defer></script><script src='{base}/static/anzeige.js' defer></script></head>"
                f"<body class=oaap-app>{bar}<main id=anzeige data-cfg='{esc(json.dumps(cfg, ensure_ascii=False))}'>"
                f"<div class=t-kopf><h1 id=a-titel>{esc(b['title'])}</h1><span class=muted id=a-ort>{esc(b['unit'])}</span>"
                "<span id=t-lage role=status>verbinde …</span><span class=t-platz></span><span id=a-offen></span>"
                "<button type=button class=primary id=a-neu hidden>Vorschlag machen</button><span id=a-uhr></span></div>"
                "<div id=t-spalten></div><noscript>Diese Seite braucht JavaScript.</noscript></main></body></html>")
        return self.send(200, body, headers={"Content-Security-Policy": CSP, "Referrer-Policy": "no-referrer"})

    # ------------------------------------------------------------ Auswahl nach dem Scannen
    def display_choose(self, who, code):
        """`choose` im Manifest: die Person kommt vom QR-Code und wählt, welche Tafel der Bildschirm zeigt."""
        code = re.sub(r"[^A-Za-z0-9-]", "", code)[:40]
        portal = os.environ.get("OAAP_PORTAL_URL", "").rstrip("/")
        if not supported() or not portal:
            body = af.msg("Bildschirme ohne Anmeldung brauchen eine neuere Plattform (ab 0.1.554).", error=True)
        elif not who.manager:
            body = af.msg("Einen Bildschirm koppelt der Mandanten-Administrator. Bitte gib ihm Bescheid.", error=True)
        else:
            tiles = "".join(
                f"<a class=tile href='{esc(portal)}/bildschirm?pfad={quote('/anzeige/' + b['id'], safe='')}"
                f"&amp;titel={quote(b['title'], safe='')}&amp;c={code}'><span class=t>{esc(b['title'])}</span>"
                f"<span class=d>{esc(b['unit'])}</span></a>"
                for b in visible_boards(who, self.store) if b["settings"]["display"]["on"])
            body = ("<p>Welche Tafel soll der Bildschirm zeigen? Danach tippst du die drei Ziffern ab, die er anzeigt.</p>"
                    + (f"<div class=tiles>{tiles}</div>" if tiles else af.empty(
                        "Bei keiner Tafel ist der Bildschirm eingeschaltet. <a href='/tafeln'>Tafel öffnen</a>, "
                        "dann Einrichten, Abschnitt „Bildschirm“."))
                    + "<p class=muted>Fehlt eine Tafel? Ihr Bildschirm ist noch aus.</p>")
        return self.send(200, R.page("Bildschirm koppeln", body, "boards", back=af.back("/tafeln", "Zu den Tafeln")))

    # ------------------------------------------------------------ Einrichten
    def display_setup(self, who, b):
        d = b["settings"]["display"]
        rows = [c for c in self.store.boards.cards(b["id"]) if c["status"] != "rejected"]
        n, offen = sum(1 for c in rows if c["screened"]), self.store.boards.unscreened(b["id"])

        def ja(name, label, on):
            return (f"<div><label for=d_{name}>{label}</label><select id=d_{name} name=d_{name}>"
                    f"{options((('0', 'nein'), ('1', 'ja')), '1' if on else '0')}</select></div>")
        head = "<h2 id=bildschirm>Bildschirm</h2>"
        if not supported():
            return (head + "<p class=muted>Ein Bildschirm ohne Anmeldung braucht eine neuere Plattform (ab 0.1.554). "
                    "Die Einstellungen bleiben, wie sie sind.</p>"
                    + "".join(f"<input type=hidden name=d_{k} value='{esc(v if isinstance(v, str) else str(int(v)))}'>"
                              for k, v in d.items()))
        karten = "1 Karte" if n == 1 else f"{n} Karten"
        return (head + "<p>Ein Bildschirm in der Halle zeigt diese Tafel ohne Anmeldung, in einer gekürzten Form. "
                f"{'Zurzeit zeigt er' if d['on'] else 'Eingeschaltet zeigt er'} <b>{karten}</b> mit Titel"
                + (f" und {offen} noch nicht gesichtete nur als Zahl" if offen else "") + ". Jeder im Raum kann das lesen.</p>"
                "<div class=inline-felder>" + ja("on", "Bildschirm eingeschaltet", d["on"])
                + f"<div><label for=d_l>Ansicht dort</label><select id=d_l name=d_layout>{options(T.LAYOUTS, d['layout'])}</select></div>"
                f"<div><label for=d_d>Kartengröße dort</label><select id=d_d name=d_design>{options(T.DESIGNS, d['design'])}</select></div>"
                + ja("names", "Namen der Verantwortlichen zeigen", d["names"])
                + ja("suggest", "Vorschläge ohne Namen annehmen", d["suggest"]) + "</div>"
                "<p class=muted>Ausschalten wirkt sofort auf allen Bildschirmen. Einen neuen Bildschirm koppeln: dort im Browser "
                f"<code>{esc(self.headers.get('X-Forwarded-Host') or self.headers.get('Host', ''))}/auth/terminal</code> öffnen "
                "und den Code mit dem Handy scannen.</p>")

    def display_titles(self, who, b):
        """Neben dem Schalter: genau die Titel, die in der Halle zu lesen sind."""
        if not supported():
            return ""
        rows = [c for c in self.store.boards.cards(b["id"]) if c["screened"] and c["status"] != "rejected"]
        seen = [c for c in rows if R.can_see(who, c)]
        items = "".join(f"<li>{esc(c['title'])}</li>" for c in seen[:10])
        mehr = len(rows) - min(len(seen), 10)
        return ("<h2>Auf dem Bildschirm zu lesen</h2>"
                + (f"<ul class=t-titelliste>{items}</ul>" if items else "<p class=muted>Noch keine Karte.</p>")
                + (f"<p class=muted>und {mehr} weitere</p>" if mehr else "")
                + f"<p><a href='/anzeige/{quote(b['id'])}'>Vorschau des Bildschirms</a></p>")
