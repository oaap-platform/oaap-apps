"""Prozesse als Inhalt (RFC-0161 Stufe 3): die Einrichtungstür gegen einen echten Server im Test.

    python3 apps/vorgaenge/test_inhalte.py
"""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = tempfile.mkdtemp(prefix="vorgaenge-inhalte-")
os.environ["VORGAENGE_DATA_DIR"] = DATA
os.environ["OAAP_SETUP_KEY"] = "probe-schluessel"

import app  # noqa: E402
import prozess  # noqa: E402
import store  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:600]}")


HEADER = ('<?xml version="1.0" encoding="UTF-8"?>\n'
          '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
          'xmlns:oaap="urn:oaap:bpmn:1" id="d" targetNamespace="urn:x">\n')

# Angebot: erfassen -> Regel (Betrag) -> prüfen (Rolle aus der Bahn) -> Leitung
# (freigeben | zurück an erfassen) -> Ende
MODEL = HEADER + """
<bpmn:process id="Angebot_Pruefung" name="Angebotsprüfung">
 <bpmn:extensionElements>
  <oaap:field name="kunde" type="text" max="120" label="Kunde" description="wer anfragt"/>
  <oaap:field name="betrag" type="number" label="Betrag (EUR)"/>
  <oaap:field name="einheit" type="unit" label="Einheit"/>
  <oaap:field name="freigabe" type="choice" choices="ja nein" label="Freigabe"/>
  <oaap:field name="dringend" type="yesno" label="dringend"/>
  <oaap:field name="begruendung" type="text" max="2000" label="Begründung"/>
 </bpmn:extensionElements>
 <bpmn:laneSet id="ls">
  <bpmn:lane id="l_v" oaap:role="sales"><bpmn:flowNodeRef>erfassen</bpmn:flowNodeRef></bpmn:lane>
  <bpmn:lane id="l_p" oaap:role="offer-review"><bpmn:flowNodeRef>pruefen</bpmn:flowNodeRef></bpmn:lane>
 </bpmn:laneSet>
 <bpmn:startEvent id="start" name="Anfrage"/>
 <bpmn:userTask id="erfassen" name="Angebot erfassen" oaap:writes="kunde betrag einheit dringend"
   oaap:requires="kunde betrag" oaap:prompt="Kunde und Betrag eintragen." oaap:deadline="P1D"/>
 <bpmn:exclusiveGateway id="gw_betrag" name="Prüfung nötig?" oaap:rule="betrag &gt; 5000 or dringend = &quot;X&quot;"/>
 <bpmn:userTask id="pruefen" name="Angebot prüfen" oaap:writes="freigabe begruendung" oaap:requires="freigabe"/>
 <bpmn:boundaryEvent id="frist" name="2 Tage" attachedToRef="pruefen" cancelActivity="false">
  <bpmn:timerEventDefinition><bpmn:timeDuration>P2D</bpmn:timeDuration></bpmn:timerEventDefinition>
 </bpmn:boundaryEvent>
 <bpmn:userTask id="erinnern" name="Leitung erinnern" oaap:role="lead"/>
 <bpmn:endEvent id="ende_erinnert" name="erinnert"/>
 <bpmn:exclusiveGateway id="gw_leitung" name="Freigeben?" oaap:question="Angebot so freigeben?"/>
 <bpmn:endEvent id="ende" name="Angebot fertig"/>
 <bpmn:sequenceFlow id="f1" sourceRef="start" targetRef="erfassen"/>
 <bpmn:sequenceFlow id="f2" sourceRef="erfassen" targetRef="gw_betrag"/>
 <bpmn:sequenceFlow id="f_ja" sourceRef="gw_betrag" targetRef="pruefen" oaap:option="ja"/>
 <bpmn:sequenceFlow id="f_nein" sourceRef="gw_betrag" targetRef="ende" oaap:option="nein"/>
 <bpmn:sequenceFlow id="f3" sourceRef="pruefen" targetRef="gw_leitung"/>
 <bpmn:sequenceFlow id="f_frei" sourceRef="gw_leitung" targetRef="ende" oaap:option="freigeben"/>
 <bpmn:sequenceFlow id="f_zur" sourceRef="gw_leitung" targetRef="erfassen" oaap:option="zurück an den Vertrieb"/>
 <bpmn:sequenceFlow id="f_e1" sourceRef="frist" targetRef="erinnern"/>
 <bpmn:sequenceFlow id="f_e2" sourceRef="erinnern" targetRef="ende_erinnert"/>
</bpmn:process>
</bpmn:definitions>
"""



app.STORE = S = store.Store(os.path.join(DATA, "t.db"))
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}/oaap/setup"
KEY = {"Authorization": "Bearer probe-schluessel", "X-OAAP-Setup-Actor": "lena"}


def call(q="", doc=None, headers=KEY, raw=None):
    data = raw if raw is not None else None if doc is None else json.dumps(doc).encode()
    r = urllib.request.Request(BASE + ("?" + urllib.parse.urlencode(q) if q else ""), data=data, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=20) as f:
            return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


VORLAGE = MODEL.replace('name="Angebotsprüfung"', 'name="${TITEL}"').replace("betrag &gt; 5000", "betrag &gt; ${GRENZE}")
assert VORLAGE.count("${") == 2


def item(version="1.0.0", body=VORLAGE, use="angebot@eigen", **kw):
    return dict({"kind": "content", "type": "case-process", "id": use, "version": version, "title": "Angebot",
                 "params": {"TITEL": "Prüfung", "GRENZE": "5000"}, "body": body}, **kw)


def put(*items, dry=False):
    st, d = call(doc={"v": 1, "dry": dry, "items": list(items)})
    return d["results"][0] if st == 200 else (st, d)


def drop(use="angebot@eigen", dry=False):
    return call(doc={"v": 1, "dry": dry, "remove": [{"kind": "content", "id": use}]})[1]["results"][0]


print("=== die Tür ===")
ok("KÖDER ohne Schlüssel 403, auch als tenant_admin", call(headers={"X-OAAP-User-Id": "u", "X-OAAP-Roles": "user,tenant_admin,admin"})[0] == 403
   and call(doc={"v": 1, "items": [item()]}, headers={"Authorization": "Bearer falsch"})[0] == 403 and not S.processes())
ok("die Arten", call()[1].get("kinds") == ["content", "content-export"])
ok("kein JSON, falsche Hülle: 400", call(raw=b"{")[0] == 400 and call(doc={"v": 2, "items": []})[0] == 400
   and call(doc={"v": 1, "items": ["x"]})[0] == 400)

print("=== einrichten ===")
r = put(item(), dry=True)
ok("Vorschau: sagt, was der Prozess tut, und tut nichts", r["result"] == "would_make" and "Rollen: sales, offer-review, lead" in r["note"]
   and "„Prüfung“" in r["note"] and not S.processes(), r)
r = put(item())
p = S.process("angebot")
ok("eingerichtet: Version 1 mit den Werten", r["result"] == "made" and p["version"] == 1 and p["name"] == "Prüfung"
   and p["model"]["steps"]["gw_betrag"]["rule"].startswith("betrag > 5000") and p["published_by_name"] == "Einrichtung (lena)", (r, p and p["name"]))
ok("noch einmal: vorhanden", put(item())["result"] == "present" and S.processes()[0]["versions"] == 1)
ok("Zustand und Liste", call({"kind": "content", "id": "angebot@eigen"})[1]["state"] == "present"
   and [x["id"] for x in call({"kind": "content"})[1]["items"]] == ["angebot@eigen"])
boese = '"/><bpmn:userTask id="x" name="<b>&'
r = put(item(use="koeder@eigen", params={"TITEL": boese, "GRENZE": "1"}))
ok("KÖDER ein Wert bleibt Text und wird kein Element", r["result"] == "made" and S.process("koeder")["name"] == boese
   and len(S.process("koeder")["model"]["steps"]) == 9, r)
ok("… und lässt sich zurücknehmen", drop("koeder@eigen")["result"] == "removed" and S.process("koeder") is None)

print("=== neuer Stand ===")
c = S.create(kind="internal", title="Anfrage", body="x", reporter="u1", reporter_name="U1", queue="eingang", process="angebot")
neu = item("1.1.0", VORLAGE.replace("Kunde und Betrag eintragen.", "Bitte Kunde und Betrag eintragen."))
r = put(neu, dry=True)
ok("Vorschau: veraltet", r["result"] == "outdated" and "1.0.0" in r["note"] and S.process("angebot")["version"] == 1, r)
ok("wird Version 2, der laufende Vorgang bleibt auf 1", put(neu)["result"] == "made" and S.process("angebot")["version"] == 2
   and json.loads(S.db.execute("SELECT tech FROM cases WHERE number=?", (c["number"],)).fetchone()[0])["process"]["version"] == 1)
ok("zurücknehmen: Version 1 gilt wieder", drop(dry=True)["result"] == "would_remove" and drop()["result"] == "removed"
   and S.process("angebot")["version"] == 1)
r = drop()
ok("KÖDER ein Vorgang benutzt die Version: sie bleibt", r["result"] == "conflict" and "1 Vorgang" in r["note"] and S.process("angebot"), r)

print("=== von Hand ===")
hand = MODEL.replace('name="Angebotsprüfung"', 'name="Unsere Prüfung"').encode()
S.publish_process("angebot", hand, "u-admin", "Lena")
r = put(neu)
ok("KÖDER eine Version eines Menschen: anhalten", r["result"] == "conflict" and "Lena" in r["note"] and S.process("angebot")["version"] == 2, r)
ok("… keep lässt sie, remove rührt sie nicht an", put(dict(neu, changed="keep"))["result"] == "present" and drop()["result"] == "conflict")
r = put(dict(neu, changed="beside"))
ok("… beside legt daneben", r["result"] == "made" and r["id"] == "angebot@eigen+neu" and S.process("angebot-neu")
   and S.process("angebot")["name"] == "Unsere Prüfung", r)
ok("… und geht einzeln wieder weg", drop("angebot@eigen+neu")["result"] == "removed" and S.process("angebot-neu") is None)
S.publish_process("fremd", hand, "u-admin", "Lena")
ok("KÖDER gleiche Kennung, nicht von hier", put(item(use="fremd@eigen"))["result"] == "conflict" and S.process("fremd")["version"] == 1)

print("=== Ablehnungen ===")
START = '<bpmn:startEvent id="start" name="Anfrage"/>'
uhr = VORLAGE.replace(START, '<bpmn:startEvent id="start" name="Anfrage"><bpmn:timerEventDefinition><bpmn:timeCycle>R/PT24H'
                             '</bpmn:timeCycle></bpmn:timerEventDefinition></bpmn:startEvent>')
r = put(item(use="uhr@eigen", body=uhr), dry=True)
ok("ein Start nach Zeitplan steht in der Vorschau", r["result"] == "would_make" and "nach Zeitplan" in r["note"], r)
put(item(use="uhr@eigen", body=uhr))
ok("… der Start ist geplant und geht mit", S.process_start("uhr") and drop("uhr@eigen")["result"] == "removed" and S.process_start("uhr") is None)
for name, it in (("fehlender Wert", item(use="x@eigen", params={"TITEL": "a"})), ("kein BPMN", item(use="x@eigen", body="<a/>")),
                 ("Entität", item(use="x@eigen", body='<!DOCTYPE a [<!ENTITY b "c">]>' + VORLAGE)),
                 ("andere Art", item(use="x@eigen", type="nodered-flow")), ("Kennung mit Ziffer vorn", item(use="1x@eigen")),
                 ("Pfad", item(use="../x@eigen")), ("Rumpf als Objekt", item(use="x@eigen", body={"a": 1})),
                 ("unbekanntes Feld", item(use="x@eigen", force=True))):
    r = put(it)
    ok(f"KÖDER {name}", isinstance(r, dict) and r["result"] == "refused" and r["note"], r)
ok("danach nichts Neues", {p["key"] for p in S.processes()} == {"angebot", "fremd"}, S.processes())

print("=== als Vorlage speichern ===")
st, d = call({"kind": "content-export"})
ok("die Prozesse als Stücke", {(x["id"], x["type"]) for x in d["items"]} == {("angebot", "case-process"), ("fremd", "case-process")}, d)
st, d = call({"kind": "content-export", "id": "fremd"})
ok("ein Prozess als Inhalt, derselbe nach dem Einrichten", d["piece"]["body"] and put(
    item(use="kopie@eigen", body=d["piece"]["body"], params={}))["result"] == "made"
   and S.process("kopie")["model"]["steps"] == S.process("fremd")["model"]["steps"], d)
ok("unbekannt: ein Satz statt eines Stücks", "piece" not in call({"kind": "content-export", "id": "gibtsnicht"})[1])

srv.shutdown()
print("alle grün" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
