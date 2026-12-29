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
from urllib.parse import parse_qs, quote, unquote, urlparse

import appframe as af
import mcpdoor
from httpbody import BodyGuard
from sameorigin import OriginGuard

import bon
import chargen
import chargenpass
import ereignisse
import qr
import rueckruf
import spielprofile
import strategie
import training
import werkzeuge
import zwilling
from halle import Halle
from raeume import HOECHSTENS, VORGABE, Raeume, einstellungen

VERSION, NAME = "0.33.0", "Workshop-Halle"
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


def basis():
    """Die öffentliche Adresse dieser App, von der Plattform; '' ohne Namen."""
    a = env("OAAP_INSTANCE_NAMES").split(",")[0].strip()
    return a if re.fullmatch(r"https?://[A-Za-z0-9.\-:\[\]]{1,200}", a) else ""


def striche(matrix):
    """Der Code als Pfad aus waagerechten Strichen, kurz genug für die Anzeige."""
    return "".join(f"M{m.start()} {y}h{len(m[0])}" for y, r in enumerate(matrix) for m in re.finditer("1+", "".join(map(str, r))))


def charge_da(w):
    """Eine Charge aus der Halle: in die Akte, dann bestätigen. Ohne Bestätigung schickt die Halle sie wieder."""
    raum, kennung = w["raum"], w.get("id")
    if raum not in RAEUME.alle() or not isinstance(kennung, str) or len(kennung) > 80:
        return
    marke = None
    try:
        code = CHARGEN.nimm(raum, w, zwilling.befehle if BOTE.an and RAEUME.alle()[raum].get("zwilling") and rueckruf.hinaus(w) else None)
        if not rueckruf.hinaus(w):
            code = None         # nicht einzeln geführt: kein Code an der Maschine, kein Ereignis, nichts im Zwilling
        if code:
            BOTE.weck.set()
            AUSGANG.nimm({"raum": raum, "id": "charge-" + code, "art": "charge", "nummer": CHARGEN.per_code(code)[1]["nummer"], **{k: w[k] for k in ("team", "auftrag", "menge")}})
        if code and basis() and abs(time.time() - w["zeit"] / 1000) < 30:
            m = qr.encode(f"{basis()}/charge?c={code}")
            marke = {"maschine": w["team"], "nummer": CHARGEN.per_code(code)[1]["nummer"], "seite": len(m), "pfad": striche(m)}
    except ValueError as e:         # wird auch beim nächsten Mal nicht besser
        print(f"Charge ohne gültige Angabe verworfen: {str(e)[:40]}", file=sys.stderr, flush=True)
    HALLE.quittiere(raum, [kennung], marke)


def rueckruf_da(w):
    """Die Frist ist um. In einem eigenen Faden: Abrechnen wartet auf eine Antwort der Halle, und die liest dieser Faden hier."""
    threading.Thread(target=RUECKRUFE.rechne_ab, args=(w["raum"], w.get("nr")), daemon=True).start()


def verbinden():
    """→ (Halle, '') oder (None, was fehlt). Weg, Schlüssel und Themenbaum gibt die Plattform (RFC-0162), niemand trägt sie ein."""
    host, port, baum = env("OAAP_MQTT_HOST"), env("OAAP_MQTT_PORT", "1883"), env("OAAP_MQTT_TREE")
    if not (host and baum and port.isdecimal()):
        return None, ("Diese App braucht den MQTT-Broker des Knotens. Der Betreiber schaltet ihn ein (oaap node add-profile broker) "
                      "und ruft danach „oaap app mqtt <instanz> renew“ auf. Voraussetzung ist die Plattform 0.1.555.")
    return Halle(host, int(port), env("OAAP_MQTT_USER"), env("OAAP_MQTT_PASSWORD"), baum, RAEUME.liste, LOG.dazu, AUSGANG.nimm, charge_da, rueckruf_da), ""


LOG, RAEUME, PROFILE = Logbuch(DATEN), Raeume(DATEN), spielprofile.Profile(DATEN)
CHARGEN = chargen.Chargen(DATEN)
BOTE = zwilling.Bote(CHARGEN, env("OAAP_TWIN_URL"), env("OAAP_PLATFORM_KEY"))
AUSGANG = ereignisse.Ausgang(env("OAAP_EVENTS_URL"), env("OAAP_EVENTS_KEY"))
RUECKRUFE = rueckruf.Rueckrufe(CHARGEN, RAEUME, lambda rid: halle(rid), AUSGANG.nimm, lambda: BOTE.weck.set())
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


TUER = werkzeuge.bauen(VERSION, halle, RAEUME, LOG, PROFILE, CHARGEN, basis, RUECKRUFE)
AUFGABEN = ["Färbe E15 rot.", "Markiere einen grünen Laufweg von A1 nach K15 und lass ihn laufen.", "Welche Felder tragen mehr als 50 kg? Umrande sie gelb.",
            "Bereite unsere Maschine auf Auftrag {nr} vor und färbe die Felder davor gelb.", "Sperre die Fläche H8 bis J10, damit die Fahrzeuge außen herum fahren.", "Zeig an unserer Maschine eine Sprechblase mit einem Gruß und passenden Emojis.",
            "Bring Auftrag {nr} zu Ende. Beachte die Höchstmenge je Vorgang und sag mir, was du getan hast."]


FAHRGELD = ["Lohnt sich jetzt eine Fahrt, oder warten wir, bis sie voll wird?"]
UHR = ["Wie lange geht die Runde noch? Schaffen wir unseren Auftrag?"]
RUECKRUF = ["Ab jetzt führen wir Chargen je Meldung.", "Welche unserer Chargen betrifft der Rückruf? Sperr genau die."]
REGELN = ["Welche Regeln gibt es? Schalte für uns „Nachschub“ ein.", "Was empfiehlt die Halle gerade?"]
EILIG = ["Gibt es einen Eilauftrag? Lohnt es sich, ihn vorzuziehen?", "Halt unseren laufenden Vorgang an und melde, was fertig ist."]
BON = ["Analysiere unseren letzten Auftrag. Wo hätten wir sparen können?"]
TRAINING = ["Vergleiche unsere Versuche mit dieser Liste. Was hat den Unterschied gemacht?"]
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


REITER = [("lage", "Lage"), ("spiel", "Spiel"), ("eingreifen", "Eingreifen"), ("auftraege", "Aufträge"), ("chargen", "Chargen"), ("teams", "Teams"), ("raum", "Raum")]


def ort(rid, reiter=""):
    """Die Adresse eines Reiters im Raum; Unbekanntes führt zur Lage."""
    if reiter == "chargen":       # dieselbe Seite wie für die Teams
        return f"chargen?raum={rid}"
    return f"leitung?raum={rid}" + (f"&reiter={reiter}" if reiter in dict(REITER[1:]) else "")


def zeige(wer, titel, inhalt, leitung, aktiv, skript="", rid=None, im_raum=""):
    """im_raum: die Raumkennung, dann stehen oben die Reiter des Raums statt der App."""
    reiter = [(ort(im_raum, k), t) for k, t in REITER] if im_raum else [("./", "Mein Team"), ("leitung", "Räume"), ("profile", "Profile")] if leitung else None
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
    b = rueckrufkarte(rid, t) if t else ""
    b += af.card("Mein Team", wo + chat + knopf("beitreten", "Team wechseln" if t else "Beitreten", feld))
    offen = next((x["nummer"] for x in stand(rid, "auftraege", []) if x["status"] == "offen" and x.get("fuer") in (None, t)), 1000)
    b += af.card("Das können Sie im Chat sagen", "<ul>" + "".join(f"<li>{esc(a.format(nr=offen))}</li>" for a in AUFGABEN + ([FAHRT] if stand(rid, "fahrzeuge", {}).get("grad", 0) > 1 else []) + (TAUSCH if stand(rid, "halle", {}).get("tausch") else []) + (SONNE if stand(rid, "halle", {}).get("sonne") else []) + (UHR if (stand(rid, "halle", {}).get("uhr") or {}).get("an") else []) + (EILIG if stand(rid, "halle", {}).get("vorzug") else []) + (REGELN if stand(rid, "halle", {}).get("regeln") else []) + (RUECKRUF if stand(rid, "halle", {}).get("rueckruf") else []) + (TRAINING if t and stand(rid, "halle", {}).get("liste") else []) + (BON if werkzeuge.nach_gewinn(stand(rid, "halle", {})) else []) + (FAHRGELD if stand(rid, "fahrzeuge", {}).get("preise") else [])) + "</ul>")
    if t and (stand(rid, "halle", {}).get("chargen") or CHARGEN.spiele(rid)):
        b += fuehrkarte(rid, t) + af.card("Chargen", f'<p>Jede Rückmeldung ist eine Charge mit Chargenpass. <a href="chargen?raum={rid}&amp;team={t}">Chargen Ihres Teams ansehen</a></p>')
    if rid:
        b += (abrechnungskarte(rid, t) + versuchskarte(rid, t) + strategiekarte(rid, t) if t else "") + af.card("Rangliste", rangtabelle(rid, r["teams"], t))
    return zeige(who, NAME, b, leitung, "./", rid=rid, skript=(CHATSKRIPT if t else "") + (RUFSKRIPT if t and stand(rid, "halle", {}).get("rueckruf") else "") + (SIMSKRIPT if t and stand(rid, "halle", {}).get("training") else ""))


def rufstand(rid):
    """Woran die Seite eines Teams merkt, dass sich etwas geändert hat."""
    ruf = (stand(rid, "rueckruf", None) or {}).get("ruf") if stand(rid, "halle", {}).get("rueckruf") else None
    return {"was": f"{ruf['nr']}-{'fertig' if ruf['ergebnis'] else 'ende' if ruf['ende'] else 'läuft'}" if ruf else "", "sekunden": rueckruf.rest(ruf), "steht": bool(ruf and ruf["steht"] is not None)}


def fuehrkarte(rid, t):
    p = stand(rid, "rueckruf", None) if stand(rid, "halle", {}).get("rueckruf") else None
    if not p:
        return ""
    jetzt, preis = stand(rid, f"maschine/{t}", {}).get("fuehrung", "keine"), {"keine": "kostet nichts", "auftrag": f"{p['preise']['auftrag']} € je Auftrag", "meldung": f"{p['preise']['meldung']} € je Meldung"}
    sieht = {"keine": "Im Rückruf wissen Sie nur, ob Ihr Team das Material verarbeitet hat, und können nur alles zusammen sperren.", "auftrag": "Im Rückruf sehen Sie, welche Aufträge betroffen sind, und sperren ganze Aufträge.", "meldung": "Im Rückruf sehen Sie genau die betroffenen Chargen."}
    return af.card("Chargenführung", f"<p>Ihr Team führt Chargen <b>{rueckruf.NAME[jetzt]}</b>. Ruft ein Lieferant Material zurück, haben Sie zwei Minuten zum Sperren. Je genauer Sie Chargen führen, desto weniger müssen Sie sperren.</p>"
                   + knopf("fuehrung", "Übernehmen", "".join(f'<p><label><input type="radio" name="wie" value="{k}"{" checked" if k == jetzt else ""}> <b>{esc(n)}</b>, {preis[k]}</label><br><small>{sieht[k]}</small></p>' for n, k in rueckruf.FUEHREN.items()))
                   + "<p><small>Gilt ab der nächsten Meldung. Für schon Gemeldetes lässt sich nichts nachholen.</small></p>")


def abrechnung(l, eigenes=0):
    return af.table(af_th("Team", "Betroffen", "Richtig gesperrt", "Umsonst gesperrt", "Verpasst", "Kosten"), [
        f'<tr><td>{x["team"]}{" " + af.badge("Ihr Team", "info") if x["team"] == eigenes else ""}</td>' + "".join(f"<td>{x[k]} Stück</td>" for k in ("betroffen", "gesperrt", "umsonst", "verpasst")) + f'<td>{euro(x["euro"])}</td></tr>' for x in l])


def rueckrufkarte(rid, t):
    """Für ein Team: der laufende Rückruf mit dem, was es sperren kann, oder das Ergebnis des letzten."""
    ruf = (stand(rid, "rueckruf", None) or {}).get("ruf") if stand(rid, "halle", {}).get("rueckruf") else None
    if not ruf:
        return ""
    satz = f'<p>Lieferant <b>{esc(ruf["lieferant"])}</b> ruft Material <b>{esc(ruf["nummer"])}</b> ({esc(ruf["material"])}) zurück.</p>'
    if ruf["ergebnis"]:
        return af.card("Letzter Rückruf", satz + abrechnung(ruf["ergebnis"], t) + "<p><small>Gesperrtes verliert seinen Umsatz. Betroffenes, das niemand gesperrt hat, kostet das Dreifache: Es war schon beim Kunden.</small></p>")
    if ruf["ende"]:
        return af.card("Rückruf", satz + "<p>Die Frist ist zu Ende, die Halle rechnet ab.</p>")
    l = RUECKRUFE.zeilen(rid, t, ruf)
    zeilen = [f'<tr><td><label><input type="checkbox" name="einheit" value="{esc(x["einheit"])}"> {esc(x["einheit"])}</label></td><td>{esc(x["was"])}</td><td>{x["stueck"]}</td><td>{euro(x["umsatz_euro"])}</td><td>{af.badge(x["betroffen"], "" if x["betroffen"] == "nicht betroffen" else "err")}</td><td>{af.badge(dict(ja="gesperrt", nein="frei").get(x["gesperrt"], x["gesperrt"]), "ok" if x["gesperrt"] == "nein" else "warn")}</td></tr>' for x in l]
    s = rueckruf.rest(ruf)
    return af.card("Rückruf", satz + f'<p>Noch <b id="rufuhr">{s // 60}:{s % 60:02d}</b> Minuten zum Sperren.</p><form method="post" action="sperren">' + af.table(af_th("Einheit", "Teil", "Stück", "Umsatz", "Rückruf", "Status"), zeilen, "Ihr Team hat noch nichts gemeldet, zu sperren gibt es nichts.")
                   + ('<p><button type="submit" name="frei" value="0">Ausgewählte sperren</button> <button type="submit" name="frei" value="1">Wieder freigeben</button></p>' if l else "")
                   + "</form><p><small>Gesperrtes verliert seinen Umsatz. Betroffenes, das am Ende nicht gesperrt ist, kostet das Dreifache.</small></p>")


euro = bon.euro


def bonblock(d):
    """Ein Bon als HTML, mit denselben Zeilen wie im Chat."""
    if not d:
        return "<p>Noch keine Kosten.</p>"
    kopf = ", ".join(str(d[k]) for k in ("im_tausch_uebernommen", "davon_fuer_laufende_auftraege") if d.get(k))
    b = f"<p>{esc(kopf)}</p>" if kopf else ""
    b += af.table(af_th("Position", "Betrag", "Anteil der Kosten"), [f'<tr><td>{esc(z["position"])}</td><td>{esc(z["betrag"])}</td><td>{esc(z["anteil_der_kosten"])}</td></tr>' for z in d["bon"]])
    if l := d.get("einsparungen"):
        return b + "<h3>Hier ging Geld oder Zeit verloren</h3>" + af.table(af_th("Wo", "Wie viel", "Was hilft"), [f'<tr><td>{esc(z["wo"])}</td><td>{esc(z["betrag"])}</td><td>{esc(z["wie"])}</td></tr>' for z in l])
    return b + f'<p>{esc(d["ergebnis"])}</p>'


def abrechnungskarte(rid, t):
    """Mein Team: die Runde als Bon, darunter je Auftrag einer zum Aufklappen, der neueste zuerst."""
    p = stand(rid, "halle", {})
    z = next((x for x in stand(rid, "rangliste", []) if x["team"] == t), None) if werkzeuge.nach_gewinn(p) else None
    if not z or not (d := bon.team(z, None, bool(p.get("regeln")))):
        return ""
    l = sorted((x for x in stand(rid, "auftraege", []) if x["maschine"] == t), key=lambda x: -x.get("fertig_um", 1e15))
    return af.card("Abrechnung", bonblock(d) + "".join(f'<details><summary>Auftrag {x["nummer"]}, {esc(x["material"])}, {"fertig" if x["status"] == "erledigt" else "noch nicht fertig"}</summary>{bonblock(bon.auftrag(x, bool(p.get("regeln"))))}</details>' for x in l))


KOPF = {"versuch": "Versuch", "team": "Team", "gespielt_von": "Gespielt von", "stand": "Stand", "gewinn": "Gewinn", "stueck": "Stück", "auftraege": "Fertige Aufträge", "dauer": "Dauer", "ruesten": "Rüsten", "strom": "Strom", "maschine_wartete": "Maschine wartete", "regeln": "Regeln", "nachfragen": "Nachfragen"}


def versuchskarte(rid, t=0):
    """Training: jeder Versuch mit derselben Liste eine Zeile; ohne t alle Teams, für die Leitung."""
    if not (d := training.vergleich(stand(rid, "versuche", None), t)):
        return ""
    l = d["versuche"]
    spalten = [k for k in KOPF if any(k in z for z in l)]
    return af.card(f'Training mit Liste {d["liste"]}', af.table(af_th(*(KOPF[k] for k in spalten)), ["<tr>" + "".join(f"<td>{esc(str(z.get(k, '–')))}</td>" for k in spalten) + "</tr>" for z in l])
                   + (f'<p>Bester Versuch: <b>{d["bester_versuch"]}</b></p>' if d.get("bester_versuch") else "") + (f'<p>{esc(d["achtung"])}</p>' if d.get("achtung") else "")
                   + "<p><small>Dieselbe Liste heißt: dieselben Aufträge, dasselbe Wetter, dieselben Störungen. Stand beim Öffnen dieser Seite.</small></p>")


SIMKOPF = {"karte": "Karte", "gewinn": "Gewinn", "menge": "Menge", "im_mittel": "Im Mittel", "von": "Schlechteste Liste", "bis": "Beste Liste", "auftraege": "Fertige Aufträge", "ruesten": "Rüsten", "strom": "Strom", "maschine_wartete": "Maschine wartete"}


def simulationsblock(d):
    """Das Ergebnis einer Simulation, für das Team und für die Leitung."""
    worauf = f'Liste {d["liste"]}' if d.get("liste") else f'{d.get("listen", 0)} zufällige Listen'
    if d["stand"] != "fertig":
        return f'<p id="simuliert">{af.badge("Simulation", "warn")} {esc(worauf)}: {esc(d["stand"])}. {esc(d.get("grund", ""))}</p>'
    l = [{"karte": f'Karte „{z["karte"]}“', **{k: v for k, v in z.items() if k != "karte"}} for z in d["karten"]]
    if e := d.get("euer_versuch"):
        l.append({"karte": f'{"Mit Computer gespielt" if e.get("gespielt_von") else "Team selbst"}, Versuch {e["versuch"]}', **{k: v for k, v in e.items() if k not in ("versuch", "regeln", "gespielt_von")}})
    spalten = [k for k in SIMKOPF if any(k in z for z in l)]
    return (f'<p>{af.badge("Simulation", "info")} {esc(worauf)}</p>' + af.table(af_th(*(SIMKOPF[k] for k in spalten)), ["<tr>" + "".join(f"<td>{esc(str(z.get(k, '–')))}</td>" for k in spalten) + "</tr>" for z in l])
            + (f'<p><b>{esc(d["vergleich"])}</b></p>' if d.get("vergleich") else "") + f'<p><small>{esc(d["hinweis"])}</small></p>')


def wahlfeld(name, werte, jetzt):
    return f'<select name="{name}">' + "".join(f'<option value="{esc(str(v))}"{" selected" if v == jetzt else ""}>{esc(t)}</option>' for t, v in werte) + "</select>"


def strategiekarte(rid, t):
    """Mein Team, nur im Training: Strategiekarten anlegen und durchrechnen lassen."""
    z = stand(rid, "strategien", None)
    if not z or not stand(rid, "halle", {}).get("training"):
        return ""
    l, j = strategie.eigene(z, t)
    v = strategie.vorschlag(stand(rid, "versuche", None), t)
    b = "<p>Eine Strategiekarte sagt, wie Ihre Maschine arbeiten soll. Ein Computerspieler, keine KI, spielt sie in wenigen Sekunden durch, mit denselben Regeln wie Sie.</p>"
    b += af.table(af_th("Karte", "Auftrag zuerst", "Regeln", "Wartet auf Strom", "Reaktion", ""), [
        "<tr>" + "".join(f"<td>{esc(w[k])}</td>" for k in ("name", "auftrag_zuerst", "regeln", "wartet_auf_strom", "reaktion")) + f'<td>{knopf("strategie_weg", "Löschen", verdeckt("name", k["name"]))}</td></tr>' for k in l for w in [strategie.karte(k)]], "Noch keine Strategiekarte.")
    b += "<h3>Karte anlegen oder ändern</h3>" + (f'<p>Voreingestellt nach Ihrem letzten Versuch: Regeln {esc(", ".join(v["regeln"]) or "keine")}, Reaktion im Mittel {v["sekunden"]} Sekunden.</p>' if v else "")
    b += knopf("strategie", "Karte speichern", '<p><label>Name <input name="name" maxlength="24" autocomplete="off" required></label></p>'
               + f'<p><label>Welcher Auftrag zuerst? {wahlfeld("wahl", strategie.WAHL.items(), "reihe")}</label></p>'
               + "<p>Regeln: " + " ".join(f'<label><input type="checkbox" name="{r}" value="1"{" checked" if n in v.get("regeln", ()) else ""}> {esc(n)}</label>' for n, r in strategie.REGELN.items()) + "</p>"
               + f'<p><label>Auf billigeren Strom warten? {wahlfeld("warten", strategie.WARTEN.items(), "nie")}</label></p>'
               + f'<p><label>Reaktion {wahlfeld("denkt", strategie.REAKTION.items(), strategie.REAKTION[v["reaktion"]] if v else 8)}</label></p>')
    if l:
        u = stand(rid, "versuche", None) or {}
        fertig = list(dict.fromkeys(x["liste"] for x in reversed(u.get("alle") or []) if x["ende"] == "fertig" and (x["liste"] != u.get("liste") or not u.get("jetzt")) and any(y["team"] == t for y in x["teams"])))
        namen = [(k["name"], k["name"]) for k in l]
        b += "<h3>Durchrechnen</h3>" + knopf("durchrechnen", "Strategie durchrechnen", f'<p><label>Karte {wahlfeld("eins", namen, "")}</label> <label>im Vergleich mit {wahlfeld("zwei", [("keiner", ""), *namen], "")}</label></p>'
                    + f'<p><label>Worauf? {wahlfeld("liste", [("zehn zufällige Listen", 0), *((f"Liste {n}, die Sie gespielt haben", n) for n in fertig)], 0)}</label></p>')
        b += "<p><small>Die Liste, die gerade gespielt wird, geht erst nach dem Versuch. Sonst wäre die Simulation der Lösungszettel.</small></p>"
    return af.card("Strategie", b + (simulationsblock(d) if (d := strategie.ergebnis(j)) else ""))


def simulationen(rid, teams):
    """Leitung: die letzte Simulation jedes Teams."""
    z = stand(rid, "strategien", None)
    l = [(t, d) for t in range(1, teams + 1) if (d := strategie.ergebnis(strategie.eigene(z, t)[1]))]
    return af.card("Simulationen der Teams", "".join(f"<h3>Team {t}</h3>" + simulationsblock(d) for t, d in l)) if l else ""


def computerkarte(rid, r, p, k):
    """Leitung, nur im Training: Computerspieler an freie Maschinen setzen."""
    if "computer" not in p or not p.get("training"):
        return ""
    je, frei, teams = collections.Counter(v["team"] for v in RAEUME.personen(rid).values()), strategie.freie(RAEUME, rid), r["teams"]
    try:
        sitzt, eigene = strategie.sitzen(halle(rid)), strategie.karten_der_teams(halle(rid), teams)
    except mcpdoor.Refused:
        return ""
    b = "<p>Ein Computerspieler ist ein Programm mit einer Strategiekarte, keine KI. Er spielt mit denselben Regeln wie die Teams. Tritt ein Mensch dem Team bei, übernimmt er die Maschine, wie sie ist.</p>"
    b += af.table(af_th("Maschine", "Personen", "Computer", ""), [
        f'<tr><td>{n}</td><td>{je[n]}</td><td>{esc(sitzt[f"Team {n}"]) if f"Team {n}" in sitzt else "–"}</td><td>{k("computer_weg", "Wegnehmen", verdeckt("team", n)) if f"Team {n}" in sitzt else ""}</td></tr>' for n in range(1, teams + 1)])
    if frei:
        karten = [(strategie.GEMISCHT, strategie.GEMISCHT), *((n, n) for n in strategie.FERTIG), *((f'Team {t}: {x["name"]}', wert) for wert, (t, x) in eigene.items())]
        b += k("computer", "Computer spielen lassen", f'<p><label>Maschine {wahlfeld("team", [("alle freien", 0), *((str(n), n) for n in frei)], 0)}</label> <label>Karte {wahlfeld("karte", karten, strategie.GEMISCHT)}</label></p>')
        b += "<p><small>Einsteiger: der Reihe nach, 15 Sekunden Reaktion, keine Regeln. Solide: höchster Umsatz, 8 Sekunden, mit Regeln. Fuchs: höchster Gewinn je Minute, 3 Sekunden, mit Regeln. Gemischt: reihum.</small></p>"
    else:
        b += "<p>Keine Maschine ist frei, zu jedem Team gehört noch jemand. Sind das Personen vom letzten Mal: oben unter „Teilnehmer“ „kein Team“ wählen oder „Alle Zuordnungen lösen“.</p>"
    z = p.get("computerzaehlt", True)
    return af.card("Computerspieler", b + f'<p>In der Rangliste zählen sie {"mit" if z else "nicht mit"}, erkennbar sind sie immer.</p>' + k("computer_zaehlt", "Nicht mitzählen" if z else "Mitzählen", verdeckt("an", int(not z))))


def rangtabelle(rid, teams, eigenes=0):
    g = werkzeuge.nach_gewinn(stand(rid, "halle", {}))
    f = g and stand(rid, "halle", {}).get("fahrgeld")
    return af.table(af_th("Platz", "Team", *(["Gewinn"] if g else []), *(["Fahrten"] if f else []), "Stück", "Fertige Aufträge"), [
        f'<tr><td>{r["platz"]}</td><td>{r["team"]}{" " + af.badge("Ihr Team", "info") if r["team"] == eigenes else ""}{" " + af.badge("Computer") if r.get("gespielt_von") else ""}</td>{"<td>" + euro(r["gewinn_euro"]) + "</td>" if g else ""}{"<td>" + str(r.get("fahrten", 0)) + " für " + euro(r.get("fahrtkosten_euro", 0)) + "</td>" if f else ""}<td>{r["stueck"]}</td><td>{r["auftraege"]}</td></tr>'
        for r in werkzeuge.rangliste(stand(rid, "rangliste", [])[:teams], g, stand(rid, "halle", {}).get("computerzaehlt", True))], "Unbekannt, die Halle meldet sich nicht.")


WORTE = werkzeuge.WORTE


def lageblock(rid, reiter=""):
    """Der Teil eines Reiters, der sich alle drei Sekunden erneuert. Ohne Formulare, damit keine Eingabe verloren geht."""
    return auftragsblock(rid) if reiter == "auftraege" else maschinenblock(rid) + fahrzeugblock(rid)


def wetterwort(rid):
    if not (w := stand(rid, "wetter", {})).get("an"):
        return "unbekannt"
    return " → ".join(f'{a} ({w["preise"][a]} €)' for a in w["arten"]) + ", Strom je kWh"


def uhrwort(u):
    rest = werkzeuge.rundenrest(u)
    return af.badge("Runde zu Ende", "warn") if u["aus"] else f'Takt {u["nr"]} von {u["takte"]}, noch {rest // 60}:{rest % 60:02d} min'


def vorfuehrwort(p):
    d = p.get("demo") or {"minuten": 5, "rest": 300}
    return af.badge("zu Ende", "ok") if d.get("fertig") else af.badge("läuft", "warn") + f' {d["minuten"]} Minuten, noch {d["rest"] // 60}:{d["rest"] % 60:02d}'


def maschinenblock(rid):
    p, l, teams = stand(rid, "halle", {}), lage(rid), RAEUME.raum(rid)["teams"]
    je = collections.Counter(v["team"] for v in RAEUME.personen(rid).values())
    b = af.facts([("Halle", af.badge("nicht erreichbar", "err") if l else af.badge("verbunden", "ok")), *([("Vorführung", vorfuehrwort(p))] if p.get("vorfuehrung") else []),
                  ("Teams", af.badge("Pause", "warn") if p.get("pause") else af.badge("dürfen arbeiten", "ok")), *([("Wetter", esc(wetterwort(rid)))] if p.get("sonne") else []), *([("Rundenuhr", uhrwort(p["uhr"]))] if (p.get("uhr") or {}).get("an") else [])])
    m = [x for x in (stand(rid, f"maschine/{n}", None) for n in range(1, teams + 1)) if x]
    b += "<h3>Maschinen</h3>" + af.table(af_th("Maschine", "Personen", "Status", "Hinweis", "Auftrag", "Gemeldet"), [
        f'<tr><td>{x["nr"]}</td><td>{af.badge("Computer") if x.get("computer") else je[x["nr"]]}</td><td>{af.badge(*WORTE.get(x["status"], (x["status"], "")))}</td><td>{esc(x["text"])}</td><td>{x["auftrag"] or "–"}</td><td>{str(x["ist"]) + " von " + str(x["soll"]) if x["auftrag"] else "–"}</td></tr>' for x in m], "Unbekannt.")
    z = stand(rid, "zaehler", {})
    b += "<h3>Rangliste</h3>" + rangtabelle(rid, teams)
    if p.get("rueckruf"):
        je = {x["team"]: x for x in stand(rid, "rangliste", [])}
        b += "<h3>Chargenführung</h3>" + af.table(af_th("Team", "Führt Chargen", "Dafür bezahlt", "Durch Rückrufe verloren"), [
            f'<tr><td>{x["nr"]}</td><td>{rueckruf.NAME.get(x.get("fuehrung"), "–")}</td><td>{euro(je.get(x["nr"], {}).get("fuehrungskosten", 0))}</td><td>{euro(je.get(x["nr"], {}).get("rueckrufkosten", 0))}</td></tr>' for x in m])
    return b + ("<h3>Nachfragen und Regeln</h3>" + af.table(af_th("Team", "Nachfragen", "Von Regeln ausgeführt", "Eingeschaltet"), [
        f'<tr><td>{x["nr"]}</td><td>{z["nachfragen"][x["nr"] - 1]}</td><td>{z["regeln"][x["nr"] - 1]}</td><td>{esc(", ".join(x.get("regeln") or [])) or "–"}</td></tr>' for x in m])
        + "<p>Nachfragen sind lesende Aufrufe aus dem Chat in dieser Runde. Sie kosten nichts und zählen nicht für die Rangliste.</p>" if z else "")


def fahrzeugblock(rid):
    b, f = "", stand(rid, "fahrzeuge", {})
    if f.get("grad"):
        je = {x["nr"]: x for x in (stand(rid, f"maschine/{n}", None) for n in range(1, RAEUME.raum(rid)["teams"] + 1)) if x}
        b += f"<h3>Lager</h3><p>{werkzeuge.BETRIEB[f['grad']]}</p>" + af.table(af_th("Maschine", "Material", "Fertigteile", "Wartet auf", "Bestellt"), [
            f'<tr><td>{n}</td><td>{x["lager"]["material"]} von {x["lager"]["platz"]}</td><td>{x["lager"]["fertigteile"]} von {x["lager"]["platz"]}</td><td>{dict(material="Material", platz="Platz").get(x["wartet"], "–")}</td><td>{esc(", ".join(werkzeuge.ART[a] for a in x["bestellt"])) or "–"}</td></tr>' for n, x in je.items() if x.get("lager")])
        b += "<h3>Fahrzeuge</h3>" + af.table(af_th("Fahrzeug", "Feld", "Status", "Für Maschine"), [
            f'<tr><td>{v["nr"]}</td><td>{v["feld"] or "Hauptlager"}</td><td>{af.badge(werkzeuge.TUT.get(v["status"], v["status"]), "err" if v["status"] in ("defekt", "kein Weg") else "")}</td><td>{v["maschine"] or "–"}</td></tr>' for v in f["fahrzeuge"]])
    return b or f"<p>{werkzeuge.BETRIEB[0]}</p>"


def eilhinweis(x):
    if k := werkzeuge.kundensicht(x).get("kunde_wartet"):
        return f', noch {euro(k["bonus_jetzt_euro"])} Bonus'
    e = werkzeuge.eilsicht(x).get("eilauftrag")
    return "" if not e else ", " + e if isinstance(e, str) and x["hinweis"] else e if isinstance(e, str) else f', noch {e["frist_noch_sekunden"] // 60}:{e["frist_noch_sekunden"] % 60:02d} min, {euro(e["aufschlag_wenn_rechtzeitig_euro"])} Aufschlag'


def auftragsblock(rid):
    p = stand(rid, "halle", {})
    g = werkzeuge.nach_gewinn(p)
    b = "<h3>Aufträge</h3>" + af.table(af_th("Auftrag", "Material", "Gemeldet", "Höchstens je Vorgang", "Status", "Maschine", *(["Umsatz", "Kosten"] if g else []), "Hinweis"), [
        f'<tr><td>{x["nummer"]}</td><td>{esc(x["material"])}</td><td>{x["ist"]} von {x["soll"]}</td><td>{x["hoechst"]}</td><td>{"unterbrochen" if x.get("unterbrochen") else esc(x["status"])}</td><td>{x["maschine"] or "–"}</td>{"<td>" + euro(x["umsatz"]) + "</td><td>" + euro(x["kosten"]) + "</td>" if g and "umsatz" in x else ""}<td>{esc(x["hinweis"])}{eilhinweis(x)}{"für Team " + str(x["fuer"]) if x.get("fuer") else ""}</td></tr>' for x in stand(rid, "auftraege", [])], "Unbekannt.")
    if p.get("tausch"):
        b += "<h3>Tauschangebote</h3>" + af.table(af_th("Angebot", "Von Team", "An Team", "Auftrag", "Gegen Auftrag"), [
            f'<tr><td>{o["nr"]}</td><td>{o["von"]}</td><td>{o["an"]}</td><td>{o["auftrag"]}</td><td>{o["gegen"] or "–"}</td></tr>' for o in stand(rid, "angebote", [])], "Gerade keine.")
    b += "<h3>Logbuch</h3>" + af.table(af_th("Zeit", "Team", "Kommando"), [
        f'<tr><td><time data-ms="{int(x["zeit"])}">{time.strftime("%H:%M:%S", time.gmtime(x["zeit"] / 1000))} UTC</time></td><td>{x.get("team") or "Leitung"}{" " + af.badge("Computer") if x.get("computer") else ""}</td><td>{esc(str(x.get("kommando")))}{"" if x.get("ok") else " " + af.badge("abgelehnt", "err")}</td></tr>' for x in LOG(rid)[:20]], "Noch nichts da.")
    return b


# Ein Rückruf kommt ohne Zutun: Die Seite fragt nach und lädt neu, wenn einer beginnt oder endet.
RUFSKRIPT = """<script>(function(){var alt=null,s=0,steht=false,u=document.getElementById('rufuhr');setInterval(function(){if(u&&s>0&&!steht){s--;u.textContent=Math.floor(s/60)+':'+('0'+s%60).slice(-2)}},1000);
function frag(){fetch('rueckruf/stand',{cache:'no-store',redirect:'error'}).then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(d){if(alt!==null&&d.was!==alt)return location.reload();alt=d.was;s=d.sekunden;steht=d.steht},function(){}).then(function(){setTimeout(frag,3000)})}
frag()})()</script>"""
SIMSKRIPT = """<script>(function(){var e=document.getElementById('simuliert');if(!e)return;setInterval(function(){fetch('strategie/stand',{cache:'no-store',redirect:'error'}).then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(d){if(d.fertig)location.reload();else if(d.text)e.textContent=d.text},function(){})},2000)})()</script>"""
CHATSKRIPT = """<script>(function(){var p=document.getElementById('zumchat');fetch('/platform/context.json',{credentials:'same-origin'}).then(function(r){return r.ok?r.json():{}}).then(function(c){
if(!/^https?:\\/\\//.test(c.chat||''))return;p.querySelector('a').href=c.chat.replace(/\\/+$/,'')+'/?assistent='+encodeURIComponent(p.dataset.assistent);p.hidden=false}).catch(function(){})})()</script>"""
SKRIPT = """<script>(function(){var e=document.getElementById('lage');function uhr(){e.querySelectorAll('time').forEach(function(t){t.textContent=new Date(+t.dataset.ms).toLocaleTimeString('de-DE')})}
function neu(){fetch('leitung/stand'+location.search,{cache:'no-store',redirect:'error'}).then(function(r){if(!r.ok)throw 0;return r.text()}).then(function(t){e.innerHTML=t;uhr();document.getElementById('alt').hidden=true},function(){document.getElementById('alt').hidden=false}).then(function(){setTimeout(neu,3000)})}
uhr();setTimeout(neu,3000)})()</script>"""


def raumfelder(r):
    return (f'<p><label>Name <input name="titel" maxlength="40" value="{esc(r["titel"])}" required></label></p>'
            f'<p><label>Teams {auswahl("teams", r["teams"])}</label></p>'
            f'<p><label>Letzter Tag <input name="bis" type="date" value="{esc(r["bis"])}"></label> Danach kann man nur noch ansehen. Leer: ohne Ende.</p>'
            + (f'<p><label><input type="checkbox" name="zwilling" value="1"{" checked" if r.get("zwilling") else ""}> Chargen in den Zwilling</label> Ab dann kommt jede neue Charge dieses Raums auch in den digitalen Zwilling '
               'des Mandanten. Dort bleibt sie, auch wenn die Halle das Spiel abräumt; löschen kann nur die Verwaltung, einzeln.</p>' if BOTE.an else verdeckt("zwilling", int(bool(r.get("zwilling"))))))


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
    b += af.card("Neuen Raum öffnen", knopf("raum_oeffnen", "Raum öffnen", raumfelder({"titel": "Elbfabrik " + str(len(alle) + 1), "teams": 6, "bis": ""}) + verdeckt("start", 8))
                 if len(alle) < HOECHSTENS else f"<p>Es gibt schon {HOECHSTENS} Räume. Zuerst einen löschen.</p>")
    b += af.card("Codes an den Maschinen", "<p>Mit einem Etikett an jeder Maschine weiß der Assistent <b>An der Maschine</b>, wovor jemand steht. Er bedient nur diese Maschine "
                 "und nur, wenn sie dem eigenen Team gehört. Die Karten gelten in jedem Raum.</p>"
                 '<p><a href="maschinenkarten.json" download="maschinenkarten.json">Kartendatei herunterladen</a>, dann im Chat unter „Assistenten“, ⋯, „Kontextkarten“ mit „Datei einlesen …“ einspielen '
                 "und die Etiketten drucken. Vorher richtet die Verwaltung den Assistenten ein.</p>")
    return zeige(who, "Räume", b, True, "leitung")


def leitungsseite(who, rid, reiter=""):
    r, p = RAEUME.raum(rid), stand(rid, "halle", {})
    reiter = reiter if reiter in dict(REITER) and reiter != "chargen" else "lage"
    hier = verdeckt("raum", rid) + verdeckt("reiter", reiter)       # nach dem Absenden wieder derselbe Reiter
    k = lambda aktion, text, innen="", frage="": knopf(aktion, text, hier + innen, frage and f"Raum „{r['titel']}“: {frage}")
    b = af.msg("Dieser Raum ist beendet: Teams können nur noch ansehen. Zum Fortsetzen unter „Raum“ den letzten Tag ändern.") if RAEUME.zu(r) else ""
    b += {"lage": reiter_lage, "spiel": reiter_spiel, "eingreifen": reiter_eingreifen, "auftraege": reiter_auftraege, "teams": reiter_teams, "raum": reiter_raum}[reiter](rid, r, p, k)
    return zeige(who, "Raum " + r["titel"], b, True, ort(rid, reiter), SKRIPT if reiter in ("lage", "auftraege") else "", rid, rid)


def live(titel, rid, reiter):
    return af.card(titel, f'<p id="alt" hidden>{af.badge("Stand veraltet, die Seite erreicht die App nicht. Bitte neu laden.", "err")}</p><div id="lage">{lageblock(rid, reiter)}</div>')


def reiter_lage(rid, r, p, k):
    return live("Lage", rid, "lage")


def reiter_auftraege(rid, r, p, k):
    return live("Aufträge und Logbuch", rid, "auftraege")


TAKTE = {0: "ohne Uhr", 10: "10 Takte, 15 Minuten", 20: "20 Takte, 30 Minuten", 30: "30 Takte, 45 Minuten"}
GRADE = {"0-0": "keine", "1-0": "vier, fahren von selbst", "2-0": "vier, auf Bestellung", "3-3": "drei, auf Bestellung, mit Ausfällen", "3-2": "zwei, auf Bestellung, mit Ausfällen"}
ERKLAERT = {"tausch": "Teams dürfen angefangene Aufträge untereinander tauschen.", "sonne": "Jeder Vorgang kostet Strom, bei Sonne wenig, bei Wolken viel.",
            "fahrgeld": "20 € je Fahrt, 25 € für Bringen und Abholen zusammen, Eilfahrt dreifach. Wirkt nur mit Fahrzeugen auf Bestellung.",
            "vorzug": "Teams dürfen Vorgänge anhalten; Eilaufträge mit Frist bringen 50 % mehr Umsatz.",
            "regeln": "Jedes Team darf Melden, Nachbestellen und Abholen der Halle überlassen.", "weitermachen": "Die Halle startet auch den nächsten Vorgang desselben Auftrags.",
            "chargen": "Jede Rückmeldung bekommt eine Nummer und einen Chargenpass: woraus sie besteht, wie sie lief, was sie verbraucht hat. Kostet nichts und ändert nichts an der Wertung.",
            "rueckruf": "Jedes Team wählt, wie genau es Chargen führt, und bezahlt dafür. Unter „Eingreifen“ lösen Sie einen Rückruf aus: Die Teams haben zwei Minuten, Betroffenes zu sperren. Braucht „Chargen“ und Gewinn.",
            "training": "Jedes Team bekommt dieselben Aufträge, für seine Maschine vorgemerkt, dazu dasselbe Wetter und dieselben Störungen. Mit der Nummer der Liste lässt sich die Runde wiederholen. Geht nicht mit Tauschen, Eilaufträgen, Rückruf und Fahrzeugen."}


def liste(n, werte, aktuell):
    return f'<select name="{n}">' + "".join(f'<option value="{esc(str(w))}"{" selected" if str(w) == str(aktuell) else ""}>{esc(x)}</option>' for w, x in werte.items()) + "</select>"


def maske(p, im_profil):
    """Alle Einstellungen eines Spiels, einmal für die Profile und einmal für einen Raum. Was hier fehlt, fehlt an beiden Stellen."""
    haken = lambda k, titel: f'<p><label><input type="checkbox" name="{k}" value="1"{" checked" if p.get(k) else ""}> <b>{esc(titel)}</b></label><br><small>{ERKLAERT[k]}</small></p>'
    gruppe = lambda titel, innen: f'<fieldset style="margin:0 0 1em;min-width:0;border:1px solid #d5d9e2;border-radius:6px"><legend><b>{titel}</b></legend>{innen}</fieldset>'
    grad = f'3-{p["fahrzeuge"]}' if p["grad"] == 3 else f'{p["grad"]}-0'
    return (gruppe("Wertung", f'<p><label>Rangliste zählt {liste("spiel", {"stueck": "gemeldete Stück", "gewinn": "Gewinn"}, p["spiel"])}</label><br><small>Gewinn ist der Umsatz fertiger Aufträge minus Kosten für Rüsten und Fertigen.</small></p>')
            + gruppe("Zusätzlich, nur mit Gewinn", "".join(haken(k, x) for k, x in spielprofile.SCHALTER.items()))
            + gruppe("Die Halle denkt mit", "".join(haken(k, x) for k, x in spielprofile.REGELN.items()))
            + gruppe("Rückverfolgung", "".join(haken(k, x) for k, x in spielprofile.HERKUNFT.items()))
            + gruppe("Training", "".join(haken(k, x) for k, x in spielprofile.TRAINING.items()))
            + gruppe("Fahrzeuge und Wege", f'<p><label>Fahrzeuge {liste("grad", GRADE, grad)}</label> <label>Tempo {liste("tempo", {2: "normal", 3: "schnell"}, p["tempo"])}</label></p>'
                     f'<p><label>Gefahrenzonen <input name="zonen" maxlength="100" value="{esc(p.get("zonen", ""))}" placeholder="zum Beispiel H8:K12"></label><br><small>Fahrzeuge fahren außen herum. Leer: keine.</small></p>')
            + gruppe("Runde", f'<p><label>Aufträge <input name="auftraege" type="number" min="1" max="12" value="{p["auftraege"]}" style="width:5em" required></label> <label>Rundenuhr {liste("takte", TAKTE, p["takte"])}</label>'
                     + (f' <label>Teams {liste("teams", {0: "wie im Raum", **{n: str(n) for n in range(1, 7)}}, p.get("teams", 0))}</label>' if im_profil else "") + "</p>"
                     "<p><small>Mit Uhr bringt jeder Takt neue Aufträge, nach dem letzten steht die Halle und zeigt die Rangliste. Im Training zählen die Aufträge je Team, höchstens sechs.</small></p>"))


def profilseite(who, vorlage="", neu=False):
    """Übergreifend: Profile gelten in allen Räumen."""
    alle = PROFILE.alle()
    def zeile(x, eigen):
        w, adr = spielprofile.worte(x), "profile?vorlage=" + quote(x["name"], safe="")
        return ("<tr>" + "".join(f"<td>{esc(str(z))}</td>" for z in (x["name"], w["rangliste"], w["dazu"], w["fahrzeuge"], w["rundenuhr"], w["auftraege"], w.get("teams", "wie im Raum"), w.get("gefahrenzonen", "–")))
                + f'<td><a href="{esc(adr)}">{"Bearbeiten" if eigen else "Als Vorlage"}</a>' + (knopf("profil_loeschen", "Löschen", verdeckt("profil", x["name"]), f"Eigenes Profil „{x['name']}“ löschen?") if eigen else "") + "</td></tr>")
    b = af.card("Profile", "<p>Ein Profil fasst alle Einstellungen eines Spiels zusammen und gilt in allen Räumen. Gestartet wird es in einem Raum unter „Spiel“. Die acht mitgelieferten bleiben, wie sie sind; als Vorlage dienen sie jedem eigenen.</p>"
                + af.table(af_th("Name", "Rangliste", "Dazu", "Fahrzeuge", "Rundenuhr", "Aufträge", "Teams", "Gefahrenzonen", ""), [zeile(x, y) for x, y in alle])
                + ("" if vorlage or neu else '<p><a class="oaap-btn primary" style="display:inline-flex;align-items:center" href="profile?neu=1">Neues Profil</a></p>'))
    if vorlage or neu:
        p, eigen = next(((x, y) for x, y in alle if x["name"].casefold() == spielprofile.glatt(vorlage).casefold()), (alle[0][0], False))
        titel = f"Profil „{p['name']}“ bearbeiten" if eigen else f"Neues Profil nach „{p['name']}“" if vorlage else "Neues Profil"
        b = af.card(titel, f'<form method="post" action="profil_sichern"><p><label>Name <input name="profil" maxlength="40" value="{esc(p["name"]) if eigen else ""}" required></label><br><small>Ein eigenes Profil mit demselben Namen wird ersetzt.</small></p>'
                    + maske(p, True) + '<button type="submit">Profil speichern</button> <a href="profile">Abbrechen</a></form>') + b
    return zeige(who, "Profile", b, True, "profile")


def reiter_spiel(rid, r, p, k):
    """Oben das Übliche mit einem Profil, darunter die Vorführung, ganz unten zugeklappt das Einzelne."""
    f, u, demo = stand(rid, "fahrzeuge", {}), p.get("uhr") or {}, p.get("vorfuehrung")
    if not p or not f:
        return af.card("Spiel", "<p>Der Stand der Halle ist unbekannt. Sobald sie sich wieder meldet, geht es hier weiter.</p>")
    takte = u.get("takte") or 0
    auftraege = r.get("auftraege") or 8
    jetzt = spielprofile.aus_stand("", p, f, takte, auftraege)
    w, wahl = spielprofile.worte(jetzt), {x["name"]: x["name"] for x, _ in PROFILE.alle()}
    los = p.get("pause") and not demo and not u.get("aus")
    zustand = vorfuehrwort(p) if demo else af.badge("Runde zu Ende", "info") if u.get("aus") else af.badge("Pause", "warn") if p.get("pause") else af.badge("läuft", "ok")
    b = af.card("Jetzt", af.facts([("Spiel", zustand), ("Zuletzt vorbereitet mit", esc(r.get("profil") or "keinem Profil")), ("Rangliste", w["rangliste"]), ("Dazu", esc(w["dazu"])), ("Fahrzeuge", w["fahrzeuge"]), ("Gefahrenzonen", esc(w.get("gefahrenzonen", "keine"))), ("Rundenuhr", w["rundenuhr"]), *([("Training", f'Liste {p["liste"]}')] if p.get("liste") else [])])
                + (k("vorfuehrung", "Vorführung beenden und Halle leeren", verdeckt("an", 0)) if demo else k("pause", "Los geht’s", verdeckt("an", 0)) if los else "" if u.get("aus") else k("pause", "Pause: Halle anhalten", verdeckt("an", 1))))
    b += af.card("Neues Spiel", k("vorbereiten", "Spiel vorbereiten", f'<label>Profil {liste("profil", wahl, r.get("profil"))}</label> <label>Teams {liste("teams", {0: "wie im Profil", **{n: str(n) for n in range(1, 7)}}, 0)}</label> <label>Liste, nur im Training <input name="liste" type="number" min="1" max="9999" placeholder="neu" style="width:6em"></label> ',
                                 "Alle Teams beginnen von vorn: Boden, Maschinen, Aufträge und Punkte. Wer in einem Team ist, das es dann nicht mehr gibt, verliert die Zuordnung. Vorbereiten?")
                 + "<p>Danach steht die Halle auf Pause. Mit „Los geht’s“ beginnen alle zugleich. Nennt das Profil keine Teams, bleibt es bei "
                 + f'{r["teams"]}.</p>' + (k("wuerfeln", f'Liste {p["liste"]} noch einmal', verdeckt("anzahl", auftraege) + verdeckt("takte", takte) + verdeckt("liste", p["liste"]), "Alle Teams beginnen von vorn, mit denselben Aufträgen, demselben Wetter und denselben Störungen. Beginnen?") if p.get("liste") else "")
                 + k("wuerfeln", "Neue Runde mit neuer Liste" if p.get("liste") else "Neue Runde mit denselben Einstellungen", verdeckt("anzahl", auftraege) + verdeckt("takte", takte), "Alle Teams beginnen von vorn: Boden, Maschinen, Aufträge und Punkte. Würfeln?")
                 + '<p><a href="profile">Profile ansehen und anlegen</a></p>')
    b += af.card("Vorführung", k("vorfuehrung", "Vorführung starten", verdeckt("an", 1) + f'<label>Dauer {liste("minuten", {2: "2 Minuten", 5: "5 Minuten", 15: "15 Minuten"}, (p.get("demo") or {}).get("minuten", 2))}</label> '
                                 f'<label>Zeigt {liste("profil", {"": "was gerade eingestellt ist", **wahl}, "Volle Fabrik")}</label> <label><input type="checkbox" name="schleife" value="1"> danach von vorn</label> ',
                                 "Künstliche Befehle bedienen dann alle Maschinen. Boden, Aufträge und Punkte beginnen von vorn. Starten?")
                 + "<p>Für Videos, Präsentationen und die leere Halle: Künstliche Teams spielen eine ganze Runde. Am Ende sind alle Aufträge fertig und die Rangliste steht groß im Bild. „Danach von vorn“ zeigt sie 20 Sekunden und beginnt neu.</p>")
    einzeln = (f'<form method="post" action="einstellen">{verdeckt("raum", rid)}{verdeckt("reiter", "spiel")}' + maske(jetzt, False)
               + '<p><button type="submit">Jetzt übernehmen</button> <button type="submit" name="neu" value="1" onclick="return confirm(&quot;Alle Teams beginnen von vorn. Übernehmen und neu würfeln?&quot;)">Übernehmen und neue Runde</button></p>'
               "<p><small>„Jetzt übernehmen“ lässt Aufträge und Punkte stehen. Aufträge und Rundenuhr gelten erst mit einer neuen Runde. Ändern sich die Fahrzeuge, beginnen Lager und Bestellungen von vorn.</small></p>"
               f'<p><label>Als Profil speichern <input name="profil" maxlength="40" placeholder="Name"></label> <button type="submit" formaction="profil_sichern">Speichern</button></p></form>')
    return b + af.card("Nur in diesem Raum ändern", f"<details><summary>Einzelne Einstellungen</summary>{einzeln}</details>")


def reiter_eingreifen(rid, r, p, k):
    """Was die Leitung während des Spiels tut. Einstellungen stehen unter „Spiel“."""
    maschine = lambda leer="": f'<label>Maschine {auswahl("maschine", 0, leer, r["teams"])}</label> '
    f = stand(rid, "fahrzeuge", {})
    liegt = [x for x in stand(rid, "auftraege", []) if x.get("unterbrochen")]
    b = af.card("Maschinen", k("stoerung", "Störung auslösen", maschine("zufällig, was arbeitet") + '<label>Text <input name="text" maxlength="60" placeholder="leer: zufällig"></label> ')
                + k("freigeben", "Maschine freigeben", maschine(), "Der Auftrag dieser Maschine wird wieder offen, nicht gemeldete Stück verfallen. Freigeben?") + k("blase", "Sprechblase zuklappen", maschine()))
    b += af.card("Aufträge", (k("eilauftrag", "Eilauftrag einwerfen", "") if p.get("vorzug") else "<p>Eilaufträge gibt es nur mit „Vorziehen und Eilaufträge“.</p>")
                 + k("wuerfeln", "Aufträge dazuwürfeln", verdeckt("dazu", 1) + '<label>Anzahl <input name="anzahl" type="number" min="1" max="12" value="2" style="width:5em" required></label> ')
                 + (k("auftrag_freigeben", "Auftrag freigeben", '<label>Angefangener Auftrag <select name="auftrag">' + "".join(
                     f'<option value="{x["nummer"]}">{x["nummer"]} an Maschine {x["maschine"]}, {x["ist"]} von {x["soll"]}</option>' for x in liegt) + "</select></label> ",
                     "Der Auftrag wird wieder offen, jedes Team kann ihn weiterführen. Die gemeldete Menge bleibt. Freigeben?") if liegt else ""))
    if f.get("grad"):
        nrn, aus = {v["nr"]: str(v["nr"]) for v in f["fahrzeuge"]}, {v["nr"]: str(v["nr"]) for v in f["fahrzeuge"] if v["status"] == "defekt"}
        b += af.card("Fahrzeuge", k("fahrzeug", "Außer Betrieb setzen", verdeckt("an", 0) + "<label>Fahrzeug " + liste("nr", {0: "irgendeines, das fährt", **nrn}, 0) + "</label> ")
                     + (k("fahrzeug", "Wieder in Betrieb nehmen", verdeckt("an", 1) + "<label>Fahrzeug " + liste("nr", aus, 0) + "</label> ") if aus else ""))
    gesperrt = "; ".join(f'{x["bereich"]} von Team {x["team"]}' for x in f.get("sperren", []))
    b += rueckrufeingriff(rid, p, k)
    return b + af.card("Boden und Wege", f'<p>Gefahrenzonen: {esc(spielprofile.zonen(f)) or "keine"}. Von Teams gesperrt: {esc(gesperrt) or "nichts"}. Fahrzeuge fahren außen herum.</p>'
                       + "".join(k("zone", x, verdeckt("an", an) + '<label>Bereich <input name="bereich" maxlength="100" placeholder="zum Beispiel H8:K12" required></label> ') for an, x in ((1, "Zone sperren"), (0, "Zone aufheben")))
                       + (k("zone", "Alle Zonen aufheben", verdeckt("an", 0) + verdeckt("bereich", "A1:T20")) if f.get("zonen") or f.get("sperren") else "")
                       + k("boden_leeren", "Boden leeren", frage="Alle Farben, Gewichte und Sperrflächen der Teams auf dem Boden löschen?"))


def rueckrufeingriff(rid, p, k):
    if not p.get("rueckruf"):
        return af.card("Rückruf", "<p>Rückrufe gibt es nur mit „Chargenführung und Rückruf“.</p>")
    ruf = (stand(rid, "rueckruf", None) or {}).get("ruf")
    b = ""
    if ruf:
        s = rueckruf.rest(ruf)
        b = af.facts([("Material", f'{esc(ruf["nummer"])}, {esc(ruf["material"])} von {esc(ruf["lieferant"])}'), ("Stand", af.badge("abgerechnet", "ok") if ruf["ergebnis"] else af.badge("Frist zu Ende, wird abgerechnet", "warn") if ruf["ende"] else af.badge("läuft", "warn") + f" noch {s // 60}:{s % 60:02d} min")])
        b += abrechnung(ruf["ergebnis"]) if ruf["ergebnis"] else ""
    if not ruf or ruf["ergebnis"]:
        l = RUECKRUFE.kandidaten(rid)
        wahl = {"": "zufällig", **{x["nummer"]: f"{x['nummer']}, {x['material']}, bei Team {', '.join(map(str, x['teams']))}" for x in l}}
        b += (k("rueckruf_ausloesen", "Rückruf auslösen", f'<label>Material {liste("los", wahl, "")}</label> ', "Alle Teams haben dann zwei Minuten, betroffene Stück zu sperren. Auslösen?")
              if l else "<p>Noch steckt keine Materialcharge in gemeldeten Stück von zwei Teams. Nach den nächsten Meldungen diese Seite neu laden.</p>")
        b += "<p>Was noch in den Lagern liegt, tauscht die Halle kostenlos aus. Betroffen ist nur, was schon gemeldet ist.</p>"
    return af.card("Rückruf", b)


def teambons(rid, teams):
    """Für die Nachbesprechung: alle Teams nebeneinander zum Aufklappen."""
    p = stand(rid, "halle", {})
    l = [(z["team"], bon.team(z, None, bool(p.get("regeln")))) for z in stand(rid, "rangliste", [])[:teams]] if werkzeuge.nach_gewinn(p) else []
    return af.card("Abrechnungen", "<p>Stand beim Öffnen dieser Seite.</p>" + "".join(f"<details><summary>Team {t}: {d['bon'][-1]['betrag']}</summary>{bonblock(d)}</details>" for t, d in l if d)) if any(d for _, d in l) else ""


def reiter_teams(rid, r, p, k):
    b = af.card("Zugänge", f'<p>Links und QR-Codes für Bildschirm und Teams: <a href="zugaenge?raum={rid}">Zugänge dieses Raums</a></p>'
                + af.table(af_th("Team", "Code"), [f"<tr><td>{n}</td><td><code>{esc(c)}</code></td></tr>" for n, c in sorted(r["codes"].items())])
                + k("codes", "Neue Codes erzeugen", frage="Die alten Codes gelten dann nicht mehr. Zuordnungen bleiben. Erzeugen?")
                + k("anzeige_neu", "Neuer Link für den Bildschirm", frage="Alle Bildschirme mit dem alten Link zeigen dann nichts mehr. Erzeugen?"))
    l = sorted(RAEUME.personen(rid).items(), key=lambda x: (x[1]["team"], x[1]["name"].lower()))
    return b + af.card(f"Teilnehmer ({len(l)})", af.table(af_th("Name", "Team"), [
        f'<tr><td>{esc(v["name"])}</td><td>{k("zuordnen", "Übernehmen", verdeckt("person", pid) + auswahl("team", v["team"], "kein Team", r["teams"]) + " ")}</td></tr>' for pid, v in l], "Noch niemand ist beigetreten.")
                       + (k("alle_loesen", "Alle Zuordnungen lösen", frage="Niemand gehört dann mehr zu einem Team. Wer mitspielt, tritt mit dem Team-Code neu bei. Lösen?") if l else "")) + computerkarte(rid, r, p, k) + versuchskarte(rid) + simulationen(rid, r["teams"]) + teambons(rid, r["teams"])


def reiter_raum(rid, r, p, k):
    return (af.card("Raum", k("raum_aendern", "Speichern", raumfelder(r), "Wer in einem Team ist, das es dann nicht mehr gibt, verliert die Zuordnung. Speichern?"))
            + af.card("Halle zurücksetzen", "<p>Beginnt mit den acht Übungsaufträgen von vorn. Die Einstellungen des Spiels bleiben.</p>"
                      + k("zuruecksetzen", "Halle zurücksetzen", frage="Boden, Maschinen und Punkte aller Teams beginnen von vorn. Zurücksetzen?"))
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


def chargenweg(p, q, who, leitung, kopf):
    """→ (Status, Seite). Der Pass ist für alle Angemeldeten, das Interne und die Listen nur für den Raum und die Leitung."""
    fort = 404, "Diese Charge gibt es nicht oder nicht mehr. Die Halle hebt die letzten Spiele auf."
    mein, team = RAEUME.platz(who["user_id"]) if who["user_id"] else (None, 0)
    mein = mein if team else None       # bei nur einem Raum hat auch ein Fremder einen Platz, aber kein Team
    adresse = lambda c: f"{basis() or ursprung(kopf)}/charge?c={c['code']}"
    if p == "/charge" or p == "/etiketten" and "c" in q:
        art, x = CHARGEN.per_code(q.get("c", "")[:20]) or ("", None)
        if not x or p == "/etiketten" and art != "charge":
            return fort
        darf = leitung or mein == x["raum"]
        eigenes, einheiten = team if mein == x["raum"] else 0, None
        if art == "charge" and not rueckruf.sieht(x, eigenes, leitung):
            return 403, "In einem Spiel mit Rückruf zeigt die Halle jedem Team nur die Chargen, die es selbst führt."
        if art == "los" and rueckruf.geheim(x) and not leitung:
            einheiten = RUECKRUFE.eigene(x["raum"], eigenes, x) if eigenes else []
            if not einheiten:
                return 403, "In einem Spiel mit Rückruf zeigt die Halle jedem Team nur die Chargen, die es selbst führt."
        if p == "/etiketten":
            return 200, chargenpass.bogen([x], adresse)
        intern = darf and q.get("sicht") == "intern"
        titel, b = chargenpass.passseite(CHARGEN, x, intern, darf, adresse(x), RAEUME.alle()[x["raum"]]["titel"] if x["raum"] in RAEUME.alle() else "", "/".join(env("OAAP_PORTAL_URL").split("/")[:3]) if leitung else "") if art == "charge" else chargenpass.losseite(CHARGEN, x, intern, darf, einheiten)
        zurueck = af.back(f"chargen?raum={x['raum']}", "Zu den Chargen") if darf else ""
        return 200, zeige(who, titel, zurueck + b, leitung, "")
    rid = q.get("raum") or mein
    if rid not in RAEUME.alle():
        return 404, "Diesen Raum gibt es nicht."
    if not leitung and rid != mein:
        return 403, "Das sehen nur die Teams dieses Raums und die Leitung."
    r = RAEUME.raum(rid)
    nur = int(q["team"]) if re.fullmatch("[1-6]", q.get("team", "")) else 0
    spiel = q.get("spiel") if re.fullmatch(r"[0-9]{8,9}", q.get("spiel", "")) else None
    blick = None if leitung else team
    if p == "/etiketten":
        return 200, chargenpass.bogen(CHARGEN.liste(rid, spiel, nur, hoechstens=24, blick=blick), adresse)
    b = chargenpass.listenseite(CHARGEN, rid, spiel, nur, r["teams"], stand(rid, "halle", {}).get("chargen"), blick, () if leitung or spiel and spiel != next((x["nummer"] for x in CHARGEN.spiele(rid)), None) else RUECKRUFE.auftraege(rid, team))
    return 200, zeige(who, "Raum " + r["titel"], b, True, ort(rid, "chargen"), rid=rid, im_raum=rid) if leitung else zeige(who, "Chargen", af.back("./", "Mein Team") + b, False, "", rid=rid)


def af_th(*k):
    return "".join(f"<th>{esc(x)}</th>" for x in k)


def profilziel(w):
    """Nach einer Ablehnung dorthin zurück, wo die Maske stand."""
    return ort(w["raum"], "spiel") if w.get("raum") in RAEUME.alle() else "profile"


def handeln(pfad, w, who, leitung):
    """→ (Satz für die Seite, wohin). Lehnt mit Refused ab."""
    zahl = lambda k: int(w.get(k)) if re.fullmatch(r"\d", w.get(k, "")) else -1
    ganz = lambda k: int(w.get(k)) if re.fullmatch(r"[0-9]{1,4}", w.get(k, "")) else -1
    if pfad == "/beitreten":
        rid, t = RAEUME.beitreten(who["user_id"], unquote(who["display_name"]) or who["user"], w.get("code", ""))
        return f"Willkommen in Team {t}, Raum {RAEUME.raum(rid)['titel']}." + (" Der Computer hat Ihnen die Maschine übergeben." if strategie.uebernimm(halle(rid), t) else ""), "./"
    if pfad in ("/fuehrung", "/sperren", "/strategie", "/strategie_weg", "/durchrechnen"):       # als eigenes Team, auch wenn die Person zugleich leitet
        rid, t = RAEUME.platz(who["user_id"])
        if not t:
            raise mcpdoor.Refused("Sie gehören noch zu keinem Team.")
        if RAEUME.zu(RAEUME.raum(rid)):
            raise mcpdoor.Refused("Dieser Raum ist beendet. Ansehen geht noch, Befehle nicht mehr.")
        befehl = lambda aktion, werte: halle(rid).befehl(f"maschine/{t}", t, aktion, werte)
        if pfad == "/fuehrung":
            return befehl("fuehren", {"wie": w.get("wie", "")})["ergebnis"] + ".", "./"
        if pfad == "/strategie":
            return befehl("strategie", {"name": w.get("name", "").strip(), "wahl": w.get("wahl"), "warten": w.get("warten"), "denkt": ganz("denkt"), "regeln": [r for r in strategie.REGELN.values() if w.get(r) == "1"]})["ergebnis"] + ".", "./"
        if pfad == "/strategie_weg":
            return befehl("strategie_weg", {"name": w.get("name", "")})["ergebnis"] + ".", "./"
        if pfad == "/durchrechnen":
            return befehl("durchrechnen", {"namen": [w.get("eins", ""), *([w["zwei"]] if w.get("zwei") else [])], "liste": ganz("liste")})["ergebnis"] + ".", "./"
        x = RUECKRUFE.sperre(rid, t, w.get("einheit", "").split("\n"), w.get("frei") == "1", befehl)
        return (f"Wieder frei: {', '.join(x['wieder_frei'])}." if "wieder_frei" in x else f"Gesperrt: {', '.join(x['gesperrt'])}."), "./"
    if not leitung:
        raise PermissionError
    if pfad == "/raum_oeffnen":
        e = einstellungen(w)
        return f"Raum „{e['titel']}“ geöffnet.", "leitung?raum=" + RAEUME.oeffnen(e)
    if pfad == "/profil_sichern":
        alt = PROFILE.sichere(spielprofile.aus_formular(w))
        return f"Profil „{spielprofile.glatt(w['profil'])}“ " + ("ersetzt." if alt else "gespeichert."), profilziel(w)
    if pfad == "/profil_loeschen":
        PROFILE.loesche(w.get("profil", ""))
        return "Profil gelöscht.", "profile"
    rid = w.get("raum", "")
    r, hier = RAEUME.raum(rid), ort(rid, w.get("reiter", ""))
    if pfad == "/vorbereiten":
        x = spielprofile.vorbereiten(halle, RAEUME, PROFILE, rid, w.get("profil", ""), zahl("teams"), loesen=True, liste=int(w["liste"]) if re.fullmatch(r"[0-9]{1,5}", w.get("liste", "")) else 0)
        return f"Spiel „{x['profil']}“ für {x['teams']} {'Team' if x['teams'] == 1 else 'Teams'} ist vorbereitet, die Halle steht auf Pause. Weiter mit „Los geht’s“." + (f" Training mit Liste {x['liste']}, Versuch {x['versuch']}." if x.get("liste") else "") + (f" Ohne Team: {x['ohne_team']}." if x.get("ohne_team") else ""), hier
    if pfad == "/einstellen":
        e = spielprofile.aus_formular(w)
        h = halle(rid)
        if h.lies("halle").get("vorfuehrung"):
            raise mcpdoor.Refused("Die Vorführung läuft. Zuerst beenden.")
        spielprofile.einstellen(h, e, ganz=False)
        RAEUME.merke_auftraege(rid, e["auftraege"])
        if w.get("neu") != "1":
            return "Übernommen. Aufträge und Punkte bleiben.", hier
        return "Übernommen. " + h.befehl("leitung", 0, "wuerfeln", {"anzahl": e["auftraege"], "takte": e["takte"]})["ergebnis"] + ".", hier
    if pfad == "/vorfuehrung" and w.get("an") == "1":
        h, name = halle(rid), w.get("profil", "")
        if name:
            spielprofile.einstellen(h, PROFILE.finde(name))
        return h.befehl("leitung", 0, "vorfuehrung", {"an": True, "minuten": int(w.get("minuten", "5")) if w.get("minuten", "5") in ("2", "5", "15") else 0, "schleife": w.get("schleife") == "1"})["ergebnis"] + ".", hier
    if pfad == "/raum_aendern":
        RAEUME.aendern(rid, einstellungen({"start": str(r["start"]), **w}))
        return "Einstellungen gespeichert.", hier
    if pfad == "/raum_loeschen":
        titel = RAEUME.loeschen(rid)
        CHARGEN.raum_weg(rid)
        return f"Raum „{titel}“ gelöscht.", "leitung"
    if pfad == "/rueckruf_ausloesen":
        x = RUECKRUFE.loese_aus(rid, w.get("los", "")[:40])
        return f"Rückruf läuft: {x['lieferant']} ruft {x['material']} {x['rueckruf']} zurück.", hier
    if pfad == "/aufdecken":
        if RUECKRUFE.laeuft(rid):
            raise mcpdoor.Refused("Gerade läuft ein Rückruf. Erst nach der Abrechnung aufdecken.")
        return ("Aufgedeckt. Alle Teams sehen jetzt alle Chargen dieses Spiels." if CHARGEN.decke_auf(rid, w.get("spiel", "")) else "Da gibt es nichts aufzudecken."), hier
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
        if zahl("team"):
            strategie.uebernimm(halle(rid), zahl("team"))
        return f"{p['name']}: " + (f"Team {zahl('team')}" if zahl("team") else "kein Team"), hier
    if pfad == "/alle_loesen":
        n = RAEUME.loese_alle(rid)
        return f"{n} {'Zuordnung' if n == 1 else 'Zuordnungen'} gelöst.", hier
    if pfad == "/computer":
        x = strategie.besetze(halle(rid), RAEUME, rid, zahl("team"), w.get("karte", "")[:40])
        return "Computer spielen mit: " + ", ".join(f"{t} „{n}“" for t, n in x.items()) + ".", hier
    if pfad == "/blase":
        return halle(rid).befehl(f"maschine/{zahl('maschine')}", 0, "sagen", {"text": ""})["ergebnis"], hier
    aktion, werte = {"/computer_weg": ("computer_weg", {"team": zahl("team")}), "/computer_zaehlt": ("computer_zaehlt", {"an": w.get("an") == "1"}), "/vorfuehrung": ("vorfuehrung", {"an": False}), "/zuruecksetzen": ("zuruecksetzen", {}),
                     "/stoerung": ("stoerung", {"maschine": zahl("maschine"), "text": w.get("text", "")[:60]}), "/pause": ("pause", {"an": w.get("an") == "1"}),
                     "/wuerfeln": ("wuerfeln", {"anzahl": int(w["anzahl"]) if re.fullmatch(r"\d{1,2}", w.get("anzahl", "")) else 0, "dazu": w.get("dazu") == "1", "takte": int(w["takte"]) if re.fullmatch(r"\d{1,2}", w.get("takte", "")) else 0, **({"liste": int(w["liste"])} if re.fullmatch(r"[0-9]{1,5}", w.get("liste", "")) else {})}),
                     "/freigeben": ("freigeben", {"maschine": zahl("maschine")}), "/auftrag_freigeben": ("auftrag_freigeben", {"auftrag": int(w["auftrag"]) if re.fullmatch(r"[0-9]{1,6}", w.get("auftrag", "")) else 0}), "/boden_leeren": ("boden_leeren", {}), "/eilauftrag": ("eilauftrag", {}),
                     "/fahrzeug": ("fahrzeug", {"nr": zahl("nr"), "an": w.get("an") == "1"}), "/zone": ("zone", {"bereich": w.get("bereich", "")[:100], "an": w.get("an") == "1"})}[pfad]
    return halle(rid).befehl("leitung", 0, aktion, werte)["ergebnis"], hier


class Handler(OriginGuard, BodyGuard, BaseHTTPRequestHandler):
    server_version, protocol_version = "halle", "HTTP/1.1"
    WEGE = {"/alle_loesen", "/computer", "/computer_weg", "/computer_zaehlt", "/strategie", "/strategie_weg", "/durchrechnen", "/fuehrung", "/sperren", "/rueckruf_ausloesen", "/aufdecken", "/vorbereiten", "/einstellen", "/profil_sichern", "/profil_loeschen", "/eilauftrag", "/fahrzeug", "/zone", "/raum_oeffnen", "/raum_aendern", "/raum_loeschen", "/anzeige_neu", "/beitreten", "/codes", "/zuordnen", "/blase", "/vorfuehrung", "/zuruecksetzen", "/stoerung", "/pause", "/wuerfeln", "/freigeben", "/auftrag_freigeben", "/boden_leeren"}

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
        if p not in ("/", "/leitung", "/leitung/stand", "/profile", "/zugaenge", "/maschinenkarten.json", "/charge", "/chargen", "/etiketten", "/rueckruf/stand", "/strategie/stand"):
            return self.antworte(404, "Nicht gefunden.", "text/plain")
        who = mcpdoor.identity(self.headers)
        leitung = bool(LEITUNG & set(who["roles"]))
        if p == "/":
            return self.antworte(200, seite(who, leitung, q.get("code", "")[:12]))
        if p == "/rueckruf/stand":
            rid, t = RAEUME.platz(who["user_id"]) if who["user_id"] else (None, 0)
            return self.antworte(200, json.dumps(rufstand(rid) if t else {}), "application/json") if t else self.antworte(403, "Nur für Teams.", "text/plain")
        if p == "/strategie/stand":
            rid, t = RAEUME.platz(who["user_id"]) if who["user_id"] else (None, 0)
            d = strategie.ergebnis(strategie.eigene(stand(rid, "strategien", None), t)[1]) if t else None
            return self.antworte(200, json.dumps({"fertig": not d or d["stand"] in ("fertig", "abgebrochen"), "text": f"Simulation {d['stand']}." if d else ""}, ensure_ascii=False), "application/json") if t else self.antworte(403, "Nur für Teams.", "text/plain")
        if p in ("/charge", "/chargen", "/etiketten"):
            code, seite_ = chargenweg(p, q, who, leitung, self.headers)
            return self.antworte(code, seite_, "text/html" if code == 200 else "text/plain")
        if not leitung:
            return self.antworte(403, "Das darf nur die Leitung.", "text/plain")
        if p == "/profile":
            return self.antworte(200, profilseite(who, q.get("vorlage", "")[:80], q.get("neu") == "1"))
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
        w = {k: "\n".join(v[:60]) if k == "einheit" else v[0] for k, v in parse_qs(self.rfile.read(int(n)).decode("utf-8", "replace"), keep_blank_values=True).items()}
        ziel = "./" if p in ("/beitreten", "/fuehrung", "/sperren", "/strategie", "/strategie_weg", "/durchrechnen") else profilziel(w) if p.startswith("/profil_") else ort(w["raum"], w.get("reiter", "")) if w.get("raum") in RAEUME.alle() else "leitung"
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
