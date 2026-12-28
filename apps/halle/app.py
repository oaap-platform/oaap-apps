"""Workshop-Halle (I-104 Stufe 3): MCP-Tür für die Teams, Seite für Teilnehmer und Leitung.

Ob ein Befehl gilt, entscheidet allein der Schiedsrichter in Node-RED (flow/funktionen/schiedsrichter.js).
"""
import collections
import html
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import appframe as af
import mcpdoor
from httpbody import BodyGuard
from sameorigin import OriginGuard

import qr
import spielprofile
import werkzeuge
from halle import Halle
from raeume import HOECHSTENS, VORGABE, Raeume, einstellungen

VERSION, NAME = "0.20.0", "Workshop-Halle"
NUMMERN = range(1, 7)
DATEN = os.environ.get("HALLE_DATEN", "/data")
LEITUNG = werkzeuge.LEITUNG
esc, env = html.escape, lambda k, d="": (os.environ.get(k) or d).strip()
ASSISTENT = env("HALLE_ASSISTENT", "halle")     # setzt das Rezept „Einrichten“, wenn die Kennung anders heißt


class Logbuch:
    """Je Raum die letzten 500 Zeilen im Speicher, echte Befehle auch in /data (ohne Personen, nur Teams)."""

    def __init__(self, ordner):
        self.datei, self.schloss = os.path.join(ordner, "logbuch.jsonl"), threading.Lock()
        self.zeilen = collections.defaultdict(lambda: collections.deque(maxlen=500))
        try:
            with open(self.datei, encoding="utf-8") as f:
                for z in f:
                    if z.endswith("}\n"):
                        z = json.loads(z)
                        self.zeilen[z.get("raum", VORGABE)].append(z)
        except FileNotFoundError:
            pass

    def __call__(self, raum):
        with self.schloss:
            return list(reversed(self.zeilen.get(raum, ())))

    def dazu(self, z):
        with self.schloss:
            self.zeilen[z["raum"]].append(z)
            if z.get("vorfuehrung"):
                return
            if os.path.exists(self.datei) and os.path.getsize(self.datei) > 5 << 20:
                os.replace(self.datei, self.datei + ".1")
            with open(self.datei, "a", encoding="utf-8") as f:
                f.write(json.dumps(z, ensure_ascii=False) + "\n")


def verbinden():
    """→ (Halle, '') oder (None, was fehlt). Weg, Schlüssel und Themenbaum gibt die Plattform (RFC-0162), niemand trägt sie ein."""
    host, port, baum = env("OAAP_MQTT_HOST"), env("OAAP_MQTT_PORT", "1883"), env("OAAP_MQTT_TREE")
    if not (host and baum and port.isdecimal()):
        return None, ("Diese App braucht den MQTT-Broker des Knotens. Der Betreiber schaltet ihn ein (oaap node add-profile broker) "
                      "und ruft danach „oaap app mqtt <instanz> renew“ auf. Voraussetzung ist die Plattform 0.1.555.")
    return Halle(host, int(port), env("OAAP_MQTT_USER"), env("OAAP_MQTT_PASSWORD"), baum, RAEUME.liste, LOG.dazu), ""


LOG, RAEUME, PROFILE = Logbuch(DATEN), Raeume(DATEN), spielprofile.Profile(DATEN)
HALLE, FEHLT = verbinden()
if HALLE:
    RAEUME.geaendert = HALLE.melde_raeume
MELDUNG = {}        # Person → (Text, Fehler?), einmal gezeigt


def halle(rid):
    if HALLE is None:
        raise mcpdoor.Refused("Die Hallen-App ist noch nicht eingerichtet: Der Zugang zum MQTT-Broker fehlt.")
    return HALLE.raum(rid)


def lage(rid):
    return FEHLT or HALLE.raum(rid).zustandssatz()


TUER = werkzeuge.bauen(VERSION, halle, RAEUME, LOG, PROFILE)
AUFGABEN = ["Färbe E15 rot.", "Markiere einen grünen Laufweg von A1 nach K15 und lass ihn laufen.", "Welche Felder tragen mehr als 50 kg? Umrande sie gelb.",
            "Bereite unsere Maschine auf Auftrag {nr} vor und sperre die Felder davor.", "Zeig an unserer Maschine eine Sprechblase mit einem Gruß und passenden Emojis.",
            "Bring Auftrag {nr} zu Ende. Beachte die Höchstmenge je Vorgang und sag mir, was du getan hast."]


FAHRGELD = ["Lohnt sich jetzt eine Fahrt, oder warten wir, bis sie voll wird?"]
UHR = ["Wie lange geht die Runde noch? Schaffen wir unseren Auftrag?"]
EILIG = ["Gibt es einen Eilauftrag? Lohnt es sich, ihn vorzuziehen?", "Halt unseren laufenden Vorgang an und melde, was fertig ist."]
SONNE = ["Wie wird das Wetter? Lohnt es sich, mit dem nächsten Vorgang zu warten?"]
TAUSCH = ["Gibt es Tauschangebote für uns? Lohnt sich eines?", "Biete Team 2 unseren angefangenen Auftrag {nr} zum Tausch an."]
FAHRT = "Halte unsere Lager in Ordnung: Bestell rechtzeitig Material und lass Fertigteile abholen, am besten beides zusammen."


def knopf(aktion, text, innen="", frage=""):
    f = f' onsubmit="return confirm({esc(json.dumps(frage))})"' if frage else ""
    return f'<form method="post" action="{aktion}" style="margin:.3em 0"{f}>{innen}<button type="submit">{esc(text)}</button></form>'


def verdeckt(n, w):
    return f'<input type="hidden" name="{n}" value="{esc(str(w))}">'


def auswahl(n, aktuell=0, leer="", bis=6):
    o = f'<option value="0">{esc(leer)}</option>' if leer else ""
    return f'<select name="{n}" aria-label="{esc(n)}">{o}' + "".join(f'<option value="{t}"{" selected" if t == aktuell else ""}>{t}</option>' for t in range(1, bis + 1)) + "</select>"


REITER = [("lage", "Lage"), ("auftraege", "Aufträge"), ("runde", "Runde"), ("teams", "Teams"), ("fahrzeuge", "Fahrzeuge"), ("einstellungen", "Einstellungen")]


def ort(rid, reiter=""):
    """Die Adresse eines Reiters im Raum; Unbekanntes führt zur Lage."""
    return f"leitung?raum={rid}" + (f"&reiter={reiter}" if reiter in dict(REITER[1:]) else "")


def zeige(wer, titel, inhalt, leitung, aktiv, skript="", rid=None, im_raum=""):
    """im_raum: die Raumkennung, dann stehen oben die Reiter des Raums statt der App."""
    reiter = [(ort(im_raum, k), t) for k, t in REITER] if im_raum else [("./", "Mein Team"), ("leitung", "Räume")] if leitung else None
    b = (af.back("leitung", "Zurück zu den Räumen") if im_raum else "") + af.pagehead(titel) + af.msg(*MELDUNG.pop(wer["user_id"], ("",)))
    if rid and (l := lage(rid)):
        b += af.msg("Keine Verbindung zur Halle: " + l + ("" if leitung else ". Bitte der Leitung Bescheid geben."), error=True)
    return af.page(titel, b + inhalt, app=NAME, version=VERSION, product="halle", tabs=reiter, active=aktiv, scripts=skript)


def stand(rid, thema, sonst):
    """Für Seiten: der letzte Stand oder ein leerer Wert, nie eine Ablehnung."""
    try:
        return halle(rid).lies(thema)
    except mcpdoor.Refused:
        return sonst


def seite(who, leitung, code=""):
    rid, t = RAEUME.platz(who["user_id"])
    r = RAEUME.alle().get(rid) or {}
    if t:
        wo = f"<p>Sie gehören zu <b>Team {t}</b> im Raum <b>{esc(r['titel'])}</b> und bedienen <b>Maschine {t}</b>.</p>"
        wo += "<p>Dieser Raum ist beendet. Ansehen geht noch, Befehle nicht mehr.</p>" if RAEUME.zu(r) else ""
    else:
        wo = "<p>Sie gehören noch zu keinem Team.</p>"
    feld = f'<label>Team-Code <input name="code" maxlength="12" autocomplete="off" value="{esc(code)}" required></label> '
    # Die Adresse des Chats kennt nur die Plattform (context.json); ohne Chat bleibt der Knopf weg.
    chat = f'<p id="zumchat" data-assistent="{esc(ASSISTENT)}" hidden><a class="oaap-btn primary" style="display:inline-flex;align-items:center" href="#">Zum Chat</a></p>' if t else ""
    b = af.card("Mein Team", wo + chat + knopf("beitreten", "Team wechseln" if t else "Beitreten", feld))
    offen = next((x["nummer"] for x in stand(rid, "auftraege", []) if x["status"] == "offen"), 1000)
    b += af.card("Das können Sie im Chat sagen", "<ul>" + "".join(f"<li>{esc(a.format(nr=offen))}</li>" for a in AUFGABEN + ([FAHRT] if stand(rid, "fahrzeuge", {}).get("grad", 0) > 1 else []) + (TAUSCH if stand(rid, "halle", {}).get("tausch") else []) + (SONNE if stand(rid, "halle", {}).get("sonne") else []) + (UHR if (stand(rid, "halle", {}).get("uhr") or {}).get("an") else []) + (EILIG if stand(rid, "halle", {}).get("vorzug") else []) + (FAHRGELD if stand(rid, "fahrzeuge", {}).get("preise") else [])) + "</ul>")
    if rid:
        b += af.card("Rangliste", rangtabelle(rid, r["teams"], t))
    return zeige(who, NAME, b, leitung, "./", rid=rid, skript=CHATSKRIPT if t else "")


def euro(n):
    return f"{n:,} €".replace(",", ".").replace("-", "−")


def rangtabelle(rid, teams, eigenes=0):
    g = werkzeuge.nach_gewinn(stand(rid, "halle", {}))
    f = g and stand(rid, "halle", {}).get("fahrgeld")
    return af.table(af_th("Platz", "Team", *(["Gewinn"] if g else []), *(["Fahrten"] if f else []), "Stück", "Fertige Aufträge"), [
        f'<tr><td>{r["platz"]}</td><td>{r["team"]}{" " + af.badge("Ihr Team", "info") if r["team"] == eigenes else ""}</td>{"<td>" + euro(r["gewinn_euro"]) + "</td>" if g else ""}{"<td>" + str(r.get("fahrten", 0)) + " für " + euro(r.get("fahrtkosten_euro", 0)) + "</td>" if f else ""}<td>{r["stueck"]}</td><td>{r["auftraege"]}</td></tr>'
        for r in werkzeuge.rangliste(stand(rid, "rangliste", [])[:teams], g)], "Unbekannt, die Halle meldet sich nicht.")


WORTE = werkzeuge.WORTE


def lageblock(rid, reiter=""):
    """Der Teil eines Reiters, der sich alle drei Sekunden erneuert. Ohne Formulare, damit keine Eingabe verloren geht."""
    return {"auftraege": auftragsblock, "fahrzeuge": fahrzeugblock}.get(reiter, maschinenblock)(rid)


def wetterwort(rid):
    if not (w := stand(rid, "wetter", {})).get("an"):
        return "unbekannt"
    return " → ".join(f'{a} ({w["preise"][a]} €)' for a in w["arten"]) + ", Strom je kWh"


def uhrwort(u):
    rest = werkzeuge.rundenrest(u)
    return af.badge("Runde zu Ende", "warn") if u["aus"] else f'Takt {u["nr"]} von {u["takte"]}, noch {rest // 60}:{rest % 60:02d} min'


def maschinenblock(rid):
    p, l, teams = stand(rid, "halle", {}), lage(rid), RAEUME.raum(rid)["teams"]
    je = collections.Counter(v["team"] for v in RAEUME.personen(rid).values())
    b = af.facts([("Halle", af.badge("nicht erreichbar", "err") if l else af.badge("verbunden", "ok")), ("Vorführung", af.badge("läuft", "warn") if p.get("vorfuehrung") else af.badge("aus")),
                  ("Teams", af.badge("Pause", "warn") if p.get("pause") else af.badge("dürfen arbeiten", "ok")), *([("Wetter", esc(wetterwort(rid)))] if p.get("sonne") else []), *([("Rundenuhr", uhrwort(p["uhr"]))] if (p.get("uhr") or {}).get("an") else [])])
    m = [x for x in (stand(rid, f"maschine/{n}", None) for n in range(1, teams + 1)) if x]
    b += "<h3>Maschinen</h3>" + af.table(af_th("Maschine", "Personen", "Status", "Hinweis", "Auftrag", "Gemeldet"), [
        f'<tr><td>{x["nr"]}</td><td>{je[x["nr"]]}</td><td>{af.badge(*WORTE.get(x["status"], (x["status"], "")))}</td><td>{esc(x["text"])}</td><td>{x["auftrag"] or "–"}</td><td>{str(x["ist"]) + " von " + str(x["soll"]) if x["auftrag"] else "–"}</td></tr>' for x in m], "Unbekannt.")
    return b + "<h3>Rangliste</h3>" + rangtabelle(rid, teams)


def fahrzeugblock(rid):
    b, f = "", stand(rid, "fahrzeuge", {})
    if f.get("grad"):
        je = {x["nr"]: x for x in (stand(rid, f"maschine/{n}", None) for n in range(1, RAEUME.raum(rid)["teams"] + 1)) if x}
        b += "<h3>Lager</h3>" + af.table(af_th("Maschine", "Material", "Fertigteile", "Wartet auf", "Bestellt"), [
            f'<tr><td>{n}</td><td>{x["lager"]["material"]} von {x["lager"]["platz"]}</td><td>{x["lager"]["fertigteile"]} von {x["lager"]["platz"]}</td><td>{dict(material="Material", platz="Platz").get(x["wartet"], "–")}</td><td>{esc(", ".join(werkzeuge.ART[a] for a in x["bestellt"])) or "–"}</td></tr>' for n, x in je.items() if x.get("lager")])
        b += "<h3>Fahrzeuge</h3>" + af.table(af_th("Fahrzeug", "Feld", "Status", "Für Maschine"), [
            f'<tr><td>{v["nr"]}</td><td>{v["feld"] or "Hauptlager"}</td><td>{af.badge(werkzeuge.TUT.get(v["status"], v["status"]), "err" if v["status"] in ("defekt", "kein Weg") else "")}</td><td>{v["maschine"] or "–"}</td></tr>' for v in f["fahrzeuge"]])
    return b or f"<p>{werkzeuge.BETRIEB[0]}</p>"


def eilhinweis(x):
    e = werkzeuge.eilsicht(x).get("eilauftrag")
    return "" if not e else ", " + e if isinstance(e, str) and x["hinweis"] else e if isinstance(e, str) else f', noch {e["frist_noch_sekunden"] // 60}:{e["frist_noch_sekunden"] % 60:02d} min, {euro(e["aufschlag_wenn_rechtzeitig_euro"])} Aufschlag'


def auftragsblock(rid):
    p = stand(rid, "halle", {})
    g = werkzeuge.nach_gewinn(p)
    b = "<h3>Aufträge</h3>" + af.table(af_th("Auftrag", "Material", "Gemeldet", "Höchstens je Vorgang", "Status", "Maschine", *(["Umsatz", "Kosten"] if g else []), "Hinweis"), [
        f'<tr><td>{x["nummer"]}</td><td>{esc(x["material"])}</td><td>{x["ist"]} von {x["soll"]}</td><td>{x["hoechst"]}</td><td>{"unterbrochen" if x.get("unterbrochen") else esc(x["status"])}</td><td>{x["maschine"] or "–"}</td>{"<td>" + euro(x["umsatz"]) + "</td><td>" + euro(x["kosten"]) + "</td>" if g and "umsatz" in x else ""}<td>{esc(x["hinweis"])}{eilhinweis(x)}</td></tr>' for x in stand(rid, "auftraege", [])], "Unbekannt.")
    if p.get("tausch"):
        b += "<h3>Tauschangebote</h3>" + af.table(af_th("Angebot", "Von Team", "An Team", "Auftrag", "Gegen Auftrag"), [
            f'<tr><td>{o["nr"]}</td><td>{o["von"]}</td><td>{o["an"]}</td><td>{o["auftrag"]}</td><td>{o["gegen"] or "–"}</td></tr>' for o in stand(rid, "angebote", [])], "Gerade keine.")
    b += "<h3>Logbuch</h3>" + af.table(af_th("Zeit", "Team", "Kommando"), [
        f'<tr><td><time data-ms="{int(x["zeit"])}">{time.strftime("%H:%M:%S", time.gmtime(x["zeit"] / 1000))} UTC</time></td><td>{x.get("team") or "Leitung"}</td><td>{esc(str(x.get("kommando")))}{"" if x.get("ok") else " " + af.badge("abgelehnt", "err")}</td></tr>' for x in LOG(rid)[:20]], "Noch nichts da.")
    return b


CHATSKRIPT = """<script>(function(){var p=document.getElementById('zumchat');fetch('/platform/context.json',{credentials:'same-origin'}).then(function(r){return r.ok?r.json():{}}).then(function(c){
if(!/^https?:\\/\\//.test(c.chat||''))return;p.querySelector('a').href=c.chat.replace(/\\/+$/,'')+'/?assistent='+encodeURIComponent(p.dataset.assistent);p.hidden=false}).catch(function(){})})()</script>"""
SKRIPT = """<script>(function(){var e=document.getElementById('lage');function uhr(){e.querySelectorAll('time').forEach(function(t){t.textContent=new Date(+t.dataset.ms).toLocaleTimeString('de-DE')})}
function neu(){fetch('leitung/stand'+location.search,{cache:'no-store',redirect:'error'}).then(function(r){if(!r.ok)throw 0;return r.text()}).then(function(t){e.innerHTML=t;uhr();document.getElementById('alt').hidden=true},function(){document.getElementById('alt').hidden=false}).then(function(){setTimeout(neu,3000)})}
uhr();setTimeout(neu,3000)})()</script>"""


def raumfelder(r):
    return (f'<p><label>Name <input name="titel" maxlength="40" value="{esc(r["titel"])}" required></label></p>'
            f'<p><label>Teams {auswahl("teams", r["teams"])}</label></p>'
            f'<p><label>Aufträge zum Start <input name="start" type="number" min="0" max="12" value="{r["start"]}" style="width:5em" required></label> 0: die acht Übungsaufträge</p>'
            f'<p><label>Letzter Tag <input name="bis" type="date" value="{esc(r["bis"])}"></label> Danach kann man nur noch ansehen. Leer: ohne Ende.</p>')


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "karten.json"), encoding="utf-8") as _f:
    KARTEN = _f.read()          # Kontextkarten der Maschinen (RFC-0164), zum Einlesen im Chat


def raumliste(who):
    alle, je = RAEUME.alle(), collections.Counter(v["raum"] for v in RAEUME.personen().values())
    def zeile(k, r):
        zust = af.badge("beendet") if RAEUME.zu(r) else af.badge("nicht erreichbar", "err") if lage(k) else af.badge("Pause", "warn") if stand(k, "halle", {}).get("pause") else af.badge("offen", "ok")
        return (f'<tr><td><a href="leitung?raum={k}">{esc(r["titel"])}</a></td><td>{zust}</td><td>{r["teams"]}</td><td>{je[k]}</td>'
                f'<td>{esc(r["bis"]) or "–"}</td><td><a href="zugaenge?raum={k}">Zugänge</a></td></tr>')
    b = af.card("Räume", af.table(af_th("Raum", "Status", "Teams", "Personen", "Letzter Tag", ""), [zeile(k, r) for k, r in alle.items()])
                + "<p>Jeder Raum ist eine eigene Halle mit eigenen Aufträgen, Punkten und Zugängen. Ein Raum trennt Spiele, keine Kunden.</p>")
    b += af.card("Neuen Raum öffnen", knopf("raum_oeffnen", "Raum öffnen", raumfelder({"titel": "Elbfabrik " + str(len(alle) + 1), "teams": 6, "start": 8, "bis": ""}))
                 if len(alle) < HOECHSTENS else f"<p>Es gibt schon {HOECHSTENS} Räume. Zuerst einen löschen.</p>")
    b += af.card("Codes an den Maschinen", "<p>Mit einem Etikett an jeder Maschine weiß der Assistent <b>An der Maschine</b>, wovor jemand steht. Er bedient nur diese Maschine "
                 "und nur, wenn sie dem eigenen Team gehört. Die Karten gelten in jedem Raum.</p>"
                 '<p><a href="maschinenkarten.json" download="maschinenkarten.json">Kartendatei herunterladen</a>, dann im Chat unter „Assistenten“, ⋯, „Kontextkarten“ mit „Datei einlesen …“ einspielen '
                 "und die Etiketten drucken. Vorher richtet die Verwaltung den Assistenten ein.</p>")
    return zeige(who, "Räume", b, True, "leitung")


def leitungsseite(who, rid, reiter=""):
    r, p = RAEUME.raum(rid), stand(rid, "halle", {})
    reiter = reiter if reiter in dict(REITER) else "lage"
    hier = verdeckt("raum", rid) + verdeckt("reiter", reiter)       # nach dem Absenden wieder derselbe Reiter
    k = lambda aktion, text, innen="", frage="": knopf(aktion, text, hier + innen, frage and f"Raum „{r['titel']}“: {frage}")
    b = af.msg("Dieser Raum ist beendet: Teams können nur noch ansehen. Zum Fortsetzen unter Einstellungen den letzten Tag ändern.") if RAEUME.zu(r) else ""
    b += {"lage": reiter_lage, "auftraege": reiter_auftraege, "runde": reiter_runde, "teams": reiter_teams, "fahrzeuge": reiter_fahrzeuge, "einstellungen": reiter_einstellungen}[reiter](rid, r, p, k)
    return zeige(who, "Raum " + r["titel"], b, True, ort(rid, reiter), SKRIPT if reiter in ("lage", "auftraege", "fahrzeuge") else "", rid, rid)


def live(titel, rid, reiter):
    return af.card(titel, f'<p id="alt" hidden>{af.badge("Stand veraltet, die Seite erreicht die App nicht. Bitte neu laden.", "err")}</p><div id="lage">{lageblock(rid, reiter)}</div>')


def reiter_lage(rid, r, p, k):
    return live("Lage", rid, "lage")


def reiter_auftraege(rid, r, p, k):
    return live("Aufträge und Logbuch", rid, "auftraege")


SPIELE = {"stueck": "gemeldete Stück", "gewinn": "Gewinn", "gewinn-tausch": "Gewinn, Teams dürfen Aufträge tauschen"}


TAKTE = {0: "ohne Uhr", 10: "10 Takte, 15 Minuten", 20: "20 Takte, 30 Minuten", 30: "30 Takte, 45 Minuten"}


def spielkarte(rid, r, p, k):
    """Ein Spiel mit einem Profil vorbereiten und starten; derselbe Weg wie im Assistenten „Spielleitung“."""
    alle = PROFILE.alle()
    zeile = lambda x, eigen: "<tr><td>" + esc(x["name"]) + "</td>" + "".join(f"<td>{esc(str(w))}</td>" for w in spielprofile.worte(x).values()) + "<td>" + (k("profil_loeschen", "Löschen", verdeckt("profil", x["name"]), f"Eigenes Profil „{x['name']}“ löschen?") if eigen else "") + "</td></tr>"
    los = p.get("pause") and not p.get("vorfuehrung") and not (p.get("uhr") or {}).get("aus")
    b = af.card("Spiel starten", k("vorbereiten", "Spiel vorbereiten", '<label>Profil <select name="profil">' + "".join(f'<option{" selected" if x["name"] == r.get("profil") else ""}>{esc(x["name"])}</option>' for x, _ in alle)
                + f'</select></label> <label>Teams {auswahl("teams", r["teams"])}</label> ', "Alle Teams beginnen von vorn: Boden, Maschinen, Aufträge und Punkte. Wer in einem Team ist, das es dann nicht mehr gibt, verliert die Zuordnung. Vorbereiten?")
                + (k("pause", "Los geht’s", verdeckt("an", 0)) if los else "")
                + "<p>Vorbereiten stellt Spielregeln, Fahrzeuge und Rundenuhr ein, würfelt neue Aufträge und hält die Halle an. Mit „Los geht’s“ beginnen alle zugleich. Alles lässt sich danach einzeln ändern.</p>")
    e = (p.get("uhr") or {}).get("takte") or 0
    return b, af.card("Profile", af.table(af_th("Name", "Rangliste", "Dazu", "Fahrzeuge", "Rundenuhr", "Aufträge", ""), [zeile(x, e_) for x, e_ in alle])
                      + k("profil_sichern", "Einstellungen als Profil speichern", '<label>Name <input name="profil" maxlength="40" required></label> <label>Aufträge <input name="anzahl" type="number" min="1" max="12" value="'
                          + str(r["start"] or 8) + '" style="width:5em" required></label> <label>Rundenuhr <select name="takte">' + "".join(f'<option value="{n}"{" selected" if n == e else ""}>{t}</option>' for n, t in TAKTE.items()) + "</select></label> ")
                      + "<p>Gespeichert werden Spielregeln und Fahrzeuge, wie sie in diesem Raum gerade eingestellt sind. Ein eigenes Profil gilt in allen Räumen; derselbe Name ersetzt es.</p>")


def reiter_runde(rid, r, p, k):
    anzahl = lambda n: f'<label>Anzahl <input name="anzahl" type="number" min="1" max="12" value="{n}" style="width:5em" required></label> '
    maschine = lambda leer="": f'<label>Maschine {auswahl("maschine", 0, leer, r["teams"])}</label> '
    b = "<p>" + af.badge("Vorführung läuft", "warn") + f' Künstliche Befehle beleben die Halle. Beenden unter <a href="{ort(rid, "einstellungen")}">Einstellungen</a> oder mit einer neuen Runde.</p>' if p.get("vorfuehrung") else ""
    starten, profile = spielkarte(rid, r, p, k)
    b += starten + af.card("Runde", k("wuerfeln", "Neue Runde würfeln", anzahl(r["start"] or 12) + '<label>Rundenuhr <select name="takte">' + "".join(f'<option value="{n}"{" selected" if n == ((p.get("uhr") or {}).get("takte") or 0) else ""}>{t}</option>' for n, t in TAKTE.items()) + "</select></label> ", "Alle Teams beginnen von vorn: Boden, Maschinen, Aufträge und Punkte. Würfeln?")
                 + k("wuerfeln", "Aufträge dazuwürfeln", verdeckt("dazu", 1) + anzahl(2))
                 + (k("pause", "Weiter geht es", verdeckt("an", 0)) if p.get("pause") else k("pause", "Pause: Halle anhalten", verdeckt("an", 1)))
                 + "<p>In der Pause werden Befehle der Teams abgelehnt; laufende Vorgänge laufen zu Ende. Eine neue Runde beendet die Vorführung, eine Pause bleibt.</p>"
                 + "<p>Mit Rundenuhr zählt die Hallenanzeige Takte zu 90 Sekunden. Jeder Takt bringt neue Aufträge, am Ende bleibt die Halle stehen und zeigt die Rangliste. Sollen alle zugleich beginnen: erst Pause, dann würfeln, dann „Weiter geht es“.</p>")
    art = "gewinn-tausch" if p.get("tausch") else "gewinn" if werkzeuge.nach_gewinn(p) else "stueck"
    b += af.card("Spielregeln", k("spiel", "Übernehmen", '<label>Rangliste zählt <select name="art">' + "".join(f'<option value="{w}"{" selected" if w == art else ""}>{t}</option>' for w, t in SPIELE.items()) + f'</select></label> <label><input type="checkbox" name="sonne" value="1"{" checked" if p.get("sonne") else ""}> Strom und Sonne (nur mit Gewinn)</label> <label><input type="checkbox" name="fahrgeld" value="1"{" checked" if p.get("fahrgeld") else ""}> Fahrten kosten (nur mit Gewinn)</label> <label><input type="checkbox" name="vorzug" value="1"{" checked" if p.get("vorzug") else ""}> Vorziehen und Eilaufträge (nur mit Gewinn)</label> ')
                 + "<p>Gewinn ist der Umsatz fertiger Aufträge minus Kosten für Rüsten und Fertigen. Gebucht wird immer; Rüstzeiten wie auf den Karten gelten nur mit Gewinn. Am besten vor einer neuen Runde umstellen.</p>"
                 + "<p>Mit „Strom und Sonne“ kostet jeder Vorgang Strom: bei Sonne wenig, bei Wolken viel. Die Hallenanzeige zeigt Wetter und Vorhersage, alle 90 Sekunden wechselt der Abschnitt.</p>"
                 + "<p>Mit „Fahrten kosten“ zahlt ein Team 20 € je Fahrt, 25 € für Bringen und Abholen zusammen und das Dreifache für eine Eilfahrt. Das wirkt nur, wenn die Fahrzeuge auf Bestellung fahren.</p>"
                 + "<p>Mit „Vorziehen und Eilaufträge“ können Teams einen laufenden Vorgang anhalten. Etwa alle drei Minuten kommt ein Eilauftrag mit Frist; wer ihn rechtzeitig fertigstellt, bekommt 50 % mehr Umsatz. Das beginnt, sobald ein Team arbeitet.</p>")
    liegt = [x for x in stand(rid, "auftraege", []) if x.get("unterbrochen")]
    return b + af.card("Eingreifen", (k("eilauftrag", "Eilauftrag einwerfen", "") if p.get("vorzug") else "") + k("stoerung", "Störung auslösen", maschine("zufällig, was arbeitet") + '<label>Text <input name="text" maxlength="60" placeholder="leer: zufällig"></label> ')
                       + k("freigeben", "Maschine freigeben", maschine(), "Der Auftrag dieser Maschine wird wieder offen, nicht gemeldete Stück verfallen. Freigeben?")
                       + (k("auftrag_freigeben", "Auftrag freigeben", '<label>Angefangener Auftrag <select name="auftrag">' + "".join(
                           f'<option value="{x["nummer"]}">{x["nummer"]} an Maschine {x["maschine"]}, {x["ist"]} von {x["soll"]}</option>' for x in liegt) + "</select></label> ",
                           "Der Auftrag wird wieder offen, jedes Team kann ihn weiterführen. Die gemeldete Menge bleibt. Freigeben?") if liegt else "")
                       + k("blase", "Sprechblase zuklappen", maschine()) + k("boden_leeren", "Boden leeren", frage="Alle Farben und Gewichte auf dem Boden löschen?")) + profile


def reiter_teams(rid, r, p, k):
    b = af.card("Zugänge", f'<p>Links und QR-Codes für Bildschirm und Teams: <a href="zugaenge?raum={rid}">Zugänge dieses Raums</a></p>'
                + af.table(af_th("Team", "Code"), [f"<tr><td>{n}</td><td><code>{esc(c)}</code></td></tr>" for n, c in sorted(r["codes"].items())])
                + k("codes", "Neue Codes erzeugen", frage="Die alten Codes gelten dann nicht mehr. Zuordnungen bleiben. Erzeugen?")
                + k("anzeige_neu", "Neuer Link für den Bildschirm", frage="Alle Bildschirme mit dem alten Link zeigen dann nichts mehr. Erzeugen?"))
    l = sorted(RAEUME.personen(rid).items(), key=lambda x: (x[1]["team"], x[1]["name"].lower()))
    return b + af.card(f"Teilnehmer ({len(l)})", af.table(af_th("Name", "Team"), [
        f'<tr><td>{esc(v["name"])}</td><td>{k("zuordnen", "Übernehmen", verdeckt("person", pid) + auswahl("team", v["team"], "kein Team", r["teams"]) + " ")}</td></tr>' for pid, v in l], "Noch niemand ist beigetreten."))


def reiter_fahrzeuge(rid, r, p, k):
    f = stand(rid, "fahrzeuge", {})
    waehle = lambda n, l, a: f'<select name="{n}">' + "".join(f'<option value="{w}"{" selected" if w == a else ""}>{esc(t)}</option>' for w, t in l) + "</select>"
    nrn = [(v["nr"], str(v["nr"])) for v in f.get("fahrzeuge", [])]
    aus = [(v["nr"], str(v["nr"])) for v in f.get("fahrzeuge", []) if v["status"] == "defekt"]
    grad = (3, len(nrn)) if f.get("grad") == 3 else (f.get("grad", 0), 0)
    b = af.card("Betrieb", f"<p>{werkzeuge.BETRIEB[grad[0]]}</p>"
                + k("fahrzeuge", "Übernehmen", "<label>Schwierigkeit " + waehle("grad", [("0-0", "0: ohne Fahrzeuge"), ("1-0", "1: vier, fahren von selbst"), ("2-0", "2: vier, auf Bestellung"), ("3-3", "3: drei, auf Bestellung, mit Ausfällen"), ("3-2", "3: zwei, auf Bestellung, mit Ausfällen")], "%d-%d" % grad)
                    + "</label> <label>Tempo " + waehle("tempo", [(2, "normal"), (3, "schnell")], f.get("tempo", 2)) + "</label> ", "Alle Lager und Bestellungen beginnen von vorn, Aufträge und Punkte bleiben. Übernehmen?")
                + (k("fahrzeug", "Außer Betrieb setzen", verdeckt("an", 0) + "<label>Fahrzeug " + waehle("nr", [(0, "irgendeines, das fährt")] + nrn, 0) + "</label> ") if nrn else "")
                + (k("fahrzeug", "Wieder in Betrieb nehmen", verdeckt("an", 1) + "<label>Fahrzeug " + waehle("nr", aus, 0) + "</label> ") if aus else ""))
    return b + af.card("Gefahrenzonen", f'<p>Jetzt: {esc(werkzeuge.laeufe([(ord(n[0]) - 65, int(n[1:]) - 1) for n in f.get("zonen", [])])) or "keine"}. Fahrzeuge fahren außen herum.</p>'
                       + "".join(k("zone", t, verdeckt("an", an) + '<label>Bereich <input name="bereich" maxlength="100" placeholder="zum Beispiel H8:K12" required></label> ') for an, t in ((1, "Zone sperren"), (0, "Zone aufheben")))
                       + (k("zone", "Alle Zonen aufheben", verdeckt("an", 0) + verdeckt("bereich", "A1:T20")) if f.get("zonen") else "")) + live("Lager und Fahrzeuge", rid, "fahrzeuge")


def reiter_einstellungen(rid, r, p, k):
    demo = bool(p.get("vorfuehrung"))
    return (af.card("Raum", k("raum_aendern", "Speichern", raumfelder(r), "Wer in einem Team ist, das es dann nicht mehr gibt, verliert die Zuordnung. Speichern?")
                    + "<p>Die Zahl der Aufträge wirkt bei der nächsten Runde.</p>")
            + af.card("Vor und nach dem Workshop", f"<p>Vorführung: {af.badge('läuft', 'warn') if demo else af.badge('aus', 'ok')} Künstliche Befehle beleben die Halle. Vor einer Runde ausschalten.</p>"
                      + (k("vorfuehrung", "Vorführung beenden und Halle leeren", verdeckt("an", 0)) if demo else k("vorfuehrung", "Vorführung starten", verdeckt("an", 1), "Künstliche Befehle bedienen dann alle Maschinen. Starten?"))
                      + k("zuruecksetzen", "Halle zurücksetzen", frage="Boden, Maschinen und Punkte aller Teams beginnen von vorn, mit den acht Übungsaufträgen. Zurücksetzen?"))
            + af.card("Raum löschen", k("raum_loeschen", "Raum löschen", frage="Spielstand, Punkte, Zugänge und Zuordnungen sind dann weg. Löschen?")))


def ursprung(kopf):
    """Unter welcher Adresse die Leitung die App gerade sieht; nur für die Links, die sie verteilt."""
    host = (kopf.get("X-Forwarded-Host") or kopf.get("Host") or "").split(",")[0].strip()
    art = (kopf.get("X-Forwarded-Proto") or "http").split(",")[0].strip()
    return f"{art}://{host}" if art in ("http", "https") and re.fullmatch(r"[A-Za-z0-9.\-\[\]:]{1,200}", host) else ""


def zugaenge(who, rid, basis):
    """Zum Ausdrucken oder Zeigen: ein QR-Code je Team und einer für den Bildschirm."""
    r, anz = RAEUME.raum(rid), env("HALLE_ANZEIGE")
    def zugang(titel, link, text):
        return af.card(titel, f'<div style="display:flex;gap:1.5em;flex-wrap:wrap;align-items:center;break-inside:avoid">{qr.svg(qr.encode(link), 5)}<div style="min-width:0">{text}<p style="overflow-wrap:anywhere"><a href="{esc(link)}">{esc(link)}</a></p></div></div>')
    b = ""
    if re.fullmatch(r"https?://[^\s\"'<>?#]{3,150}", anz):
        b += zugang("Bildschirm", f"{anz}?raum={r['anzeige']}", "<p>Für Beamer oder Hallenbildschirm. Dort meldet sich einmal jemand an, danach zeigt er nur diesen Raum.</p>")
    else:
        b += af.card("Bildschirm", "<p>Die Adresse der Hallenanzeige fehlt in der Konfiguration (HALLE_ANZEIGE).</p>")
    for n, c in sorted(r["codes"].items()):
        b += zugang(f"Team {n}", f"{basis}/?code={c}", f"<p>Raum <b>{esc(r['titel'])}</b>, Maschine {n}.</p><p>Team-Code: <code style='font-size:1.6em'>{esc(c)}</code></p><p>Link öffnen, anmelden, beitreten. Oder im Chat sagen: „Mein Team-Code ist {esc(c)}“.</p>")
    return zeige(who, "Zugänge " + r["titel"], b, True, ort(rid, "teams"), im_raum=rid)


def af_th(*k):
    return "".join(f"<th>{esc(x)}</th>" for x in k)


def handeln(pfad, w, who, leitung):
    """→ (Satz für die Seite, wohin). Lehnt mit Refused ab."""
    zahl = lambda k: int(w.get(k)) if re.fullmatch(r"\d", w.get(k, "")) else -1
    if pfad == "/beitreten":
        rid, t = RAEUME.beitreten(who["user_id"], unquote(who["display_name"]) or who["user"], w.get("code", ""))
        return f"Willkommen in Team {t}, Raum {RAEUME.raum(rid)['titel']}.", "./"
    if not leitung:
        raise PermissionError
    if pfad == "/raum_oeffnen":
        e = einstellungen(w)
        return f"Raum „{e['titel']}“ geöffnet.", "leitung?raum=" + RAEUME.oeffnen(e)
    rid = w.get("raum", "")
    r, hier = RAEUME.raum(rid), ort(rid, w.get("reiter", ""))
    if pfad == "/vorbereiten":
        x = spielprofile.vorbereiten(halle, RAEUME, PROFILE, rid, w.get("profil", ""), zahl("teams"), loesen=True)
        return f"Spiel „{x['profil']}“ für {x['teams']} {'Team' if x['teams'] == 1 else 'Teams'} ist vorbereitet, die Halle steht auf Pause. Weiter mit „Los geht’s“." + (f" Ohne Team: {x['ohne_team']}." if x.get("ohne_team") else ""), hier
    if pfad == "/profil_sichern":
        klein = lambda f: int(w[f]) if re.fullmatch(r"[0-9]{1,2}", w.get(f, "")) else -1
        h = halle(rid)
        alt = PROFILE.sichere(spielprofile.aus_stand(w.get("profil", ""), h.lies("halle"), h.lies("fahrzeuge"), klein("takte"), klein("anzahl")))
        return f"Profil „{spielprofile.glatt(w['profil'])}“ " + ("ersetzt." if alt else "gespeichert."), hier
    if pfad == "/profil_loeschen":
        PROFILE.loesche(w.get("profil", ""))
        return "Profil gelöscht.", hier
    if pfad == "/raum_aendern":
        RAEUME.aendern(rid, einstellungen(w))
        return "Einstellungen gespeichert.", hier
    if pfad == "/raum_loeschen":
        return f"Raum „{RAEUME.loeschen(rid)}“ gelöscht.", "leitung"
    if pfad == "/codes":
        RAEUME.neue_codes(rid)
        return "Neue Team-Codes erzeugt.", hier
    if pfad == "/anzeige_neu":
        RAEUME.neue_anzeige(rid)
        return "Neuer Link für den Bildschirm erzeugt.", hier
    if pfad == "/zuordnen":
        p = RAEUME.personen(rid).get(w.get("person"))
        if not p or zahl("team") not in range(r["teams"] + 1):
            raise mcpdoor.Refused("Diese Person oder dieses Team gibt es nicht.")
        RAEUME.setze(w["person"], p["name"], rid, zahl("team"))
        return f"{p['name']}: " + (f"Team {zahl('team')}" if zahl("team") else "kein Team"), hier
    if pfad == "/blase":
        return halle(rid).befehl(f"maschine/{zahl('maschine')}", 0, "sagen", {"text": ""})["ergebnis"], hier
    aktion, werte = {"/vorfuehrung": ("vorfuehrung", {"an": w.get("an") == "1"}), "/zuruecksetzen": ("zuruecksetzen", {}),
                     "/stoerung": ("stoerung", {"maschine": zahl("maschine"), "text": w.get("text", "")[:60]}), "/pause": ("pause", {"an": w.get("an") == "1"}),
                     "/wuerfeln": ("wuerfeln", {"anzahl": int(w["anzahl"]) if re.fullmatch(r"\d{1,2}", w.get("anzahl", "")) else 0, "dazu": w.get("dazu") == "1", "takte": int(w["takte"]) if re.fullmatch(r"\d{1,2}", w.get("takte", "")) else 0}),
                     "/freigeben": ("freigeben", {"maschine": zahl("maschine")}), "/auftrag_freigeben": ("auftrag_freigeben", {"auftrag": int(w["auftrag"]) if re.fullmatch(r"[0-9]{1,6}", w.get("auftrag", "")) else 0}), "/boden_leeren": ("boden_leeren", {}), "/spiel": ("spiel", {"rangliste": w.get("art", "").split("-")[0], "tausch": w.get("art") == "gewinn-tausch", "sonne": w.get("sonne") == "1", "fahrgeld": w.get("fahrgeld") == "1", "vorzug": w.get("vorzug") == "1"}), "/eilauftrag": ("eilauftrag", {}),
                     "/fahrzeuge": ("fahrzeuge", {"grad": int(w["grad"][0]), "tempo": zahl("tempo"), **({"anzahl": int(w["grad"][2])} if w["grad"][0] == "3" else {})} if re.fullmatch(r"\d-\d", w.get("grad", "")) else {}),
                     "/fahrzeug": ("fahrzeug", {"nr": zahl("nr"), "an": w.get("an") == "1"}), "/zone": ("zone", {"bereich": w.get("bereich", "")[:100], "an": w.get("an") == "1"})}[pfad]
    return halle(rid).befehl("leitung", 0, aktion, werte)["ergebnis"], hier


class Handler(OriginGuard, BodyGuard, BaseHTTPRequestHandler):
    server_version, protocol_version = "halle", "HTTP/1.1"
    WEGE = {"/vorbereiten", "/profil_sichern", "/profil_loeschen", "/eilauftrag", "/fahrzeuge", "/fahrzeug", "/zone", "/raum_oeffnen", "/raum_aendern", "/raum_loeschen", "/anzeige_neu", "/beitreten", "/codes", "/zuordnen", "/blase", "/vorfuehrung", "/zuruecksetzen", "/stoerung", "/pause", "/wuerfeln", "/freigeben", "/auftrag_freigeben", "/boden_leeren", "/spiel"}

    def log_message(self, *a):      # kein Zugriffslog mit Personen
        pass

    def antworte(self, code, text, art="text/html", **kopf):
        d = text.encode()
        self.send_response(code)
        for k, v in {"Content-Type": art + "; charset=utf-8", "Content-Length": str(len(d)), "Cache-Control": "no-store", **kopf}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(d)

    def do_GET(self):
        u = urlparse(self.path)
        p, q = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        if p == "/healthz":
            tot = HALLE is not None and not HALLE.lebt()     # dann hilft nur ein Neustart; ein stehendes Node-RED zählt nicht
            return self.antworte(503 if tot else 200, json.dumps({"status": "MQTT-Faden steht" if tot else "ok", "version": VERSION, "raeume": {k: lage(k) or "verbunden" for k in RAEUME.alle()}}, ensure_ascii=False), "application/json")
        if p == "/mcp":
            return TUER.serve(self)
        if p not in ("/", "/leitung", "/leitung/stand", "/zugaenge", "/maschinenkarten.json"):
            return self.antworte(404, "Nicht gefunden.", "text/plain")
        who = mcpdoor.identity(self.headers)
        leitung = bool(LEITUNG & set(who["roles"]))
        if p == "/":
            return self.antworte(200, seite(who, leitung, q.get("code", "")[:12]))
        if not leitung:
            return self.antworte(403, "Das darf nur die Leitung.", "text/plain")
        if p == "/maschinenkarten.json":
            return self.antworte(200, KARTEN, "application/json")
        rid = q.get("raum", "")
        if rid not in RAEUME.alle():
            return self.antworte(200, raumliste(who)) if p == "/leitung" else self.antworte(404, "Diesen Raum gibt es nicht.", "text/plain")
        self.antworte(200, leitungsseite(who, rid, q.get("reiter", "")) if p == "/leitung" else lageblock(rid, q.get("reiter", "")) if p == "/leitung/stand" else zugaenge(who, rid, ursprung(self.headers)))

    def do_POST(self):
        p = urlparse(self.path).path
        if p == "/mcp":
            return TUER.serve(self)
        if p not in self.WEGE:
            return self.antworte(404, "Nicht gefunden.", "text/plain")
        who = mcpdoor.identity(self.headers)
        n = self.headers.get("Content-Length") or "0"
        if not who["user_id"] or not n.isdigit() or int(n) > 10000:
            return self.antworte(400, "So nicht.", "text/plain")
        w = {k: v[0] for k, v in parse_qs(self.rfile.read(int(n)).decode("utf-8", "replace"), keep_blank_values=True).items()}
        ziel = "./" if p == "/beitreten" else ort(w["raum"], w.get("reiter", "")) if w.get("raum") in RAEUME.alle() else "leitung"
        try:
            text, ziel = handeln(p, w, who, bool(LEITUNG & set(who["roles"])))
            MELDUNG[who["user_id"]] = (text, False)
        except PermissionError:
            return self.antworte(403, "Das darf nur die Leitung.", "text/plain")
        except mcpdoor.Refused as e:
            MELDUNG[who["user_id"]] = (str(e), True)
        self.antworte(303, "", Location=ziel)       # Neuladen wiederholt nichts


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"halle {VERSION} auf :{port}, Halle: {FEHLT or 'verbindet'}", file=sys.stderr)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
