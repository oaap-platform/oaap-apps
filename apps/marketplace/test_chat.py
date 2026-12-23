#!/usr/bin/env python3
"""Marktplatz 0.9: die Frage im Chat -- Suche, Karten, Bild, Ansicht (RFC-0158 §9.1).

Aufruf: python3 test_chat.py
"""
import base64
import json
import os
import re
import sys
import tempfile
import threading
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["OAAP_INSTANCE_NAMES"] = "https://schau.kunde.example,https://zweit.kunde.example"
os.environ["OAAP_UI_SANDBOX_ORIGINS"] = "https://schau--ui.kunde.example"
os.environ.pop("MARKET_PUBLIC_URL", None)
import app as mk                                              # noqa: E402
import db                                                     # noqa: E402
import entries                                                # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:900]}")


srv = mk.make_server(tempfile.mkdtemp(prefix="market-c-"), 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
M = mk.M


def rpc(method, params=None, user="anna"):
    h = {"Content-Type": "application/json", "Host": "gateway.intern"}
    if user:
        h.update({"X-OAAP-User": user, "X-OAAP-Roles": "admin,user" if user == "joerg" else "user"})
    body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/mcp", body, h), timeout=20) as r:
        return json.loads(r.read())


def tool(name, user="anna", **args):
    r = rpc("tools/call", {"name": name, "arguments": args}, user)["result"]
    c = r["content"][0]
    if c["type"] != "text" or r["isError"]:
        return r["isError"], c if c["type"] != "text" else c["text"]
    return False, json.loads(c["text"])


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 500


def put(aid, title, summary, cats, image=None, visible=True, **doc):
    entries.create(M, aid, "ideen", dict({"categories": cats, "texts": {"de": {"title": title, "summary": summary}}}, **doc), "ki")
    if image:
        path = os.path.join(mk.B.tmp_dir(), aid)
        with open(path, "wb") as f:
            f.write(image)
        sha, size = mk.B.put_file(path)
        entries.add_blob(M, aid, sha, "image", "image/png", size, "b.png", "ki")
        entries.attach(M, aid, sha, "image", {"de": "Bild"}, "ki")
    entries.publish(M, aid, None, {}, "ki", True, gate=False)
    if not visible:
        M._x([("UPDATE asset SET visibility=? WHERE id=?", (json.dumps({"mode": "principals", "principals": []}), aid))])


M.showroom_facets("t")
M.set_setting("html_preview", "on", "t")
entries.add_vendor(M, "ideen", {"de": {"title": "Werkstatt"}, "en": {"title": "Workshop"}}, "t")
put("ideen-tagebuch", "Bautagebuch", "Den Bericht auf der Baustelle diktieren.", ["branche-bau", "abteilung-projekte", "reifegrad-erprobt"], PNG)
put("ideen-tiefbau", "Kolonnen verteilen", "Geräte je Woche.", ["branche-bau", "abteilung-produktion"])
put("ideen-cockpit", "Cockpit", "Kosten laufender Projekte.", ["branche-uebergreifend", "abteilung-projekte"], PNG + b"x" * entries.MAX_CHAT_IMAGE)
put("ideen-geheim", "Mondflug im Bau", "Raumfahrt und Projekte.", ["branche-pharma"], PNG + b"geheim", visible=False)

print("=== Suchen ===")
e, r = tool("marketplace_search", q="Gibt es Ideen rund um Bau und Projekte?")
ok("Beides zuerst, dann eines von beiden", [(x["id"], x["match"]) for x in r["assets"]][0] == ("ideen-tagebuch", "all")
   and {x["id"]: x["match"] for x in r["assets"][1:]} == {"ideen-tiefbau": "some", "ideen-cockpit": "some"}, r)
a = r["assets"][0]
ok("Ein Treffer trägt Merkmale mit Namen, Urheber und die Adresse der Instanz, nicht die des Gateways",
   a["merkmale"] == {"Branche": ["Bau"], "Abteilung": ["Projekte"], "Reifegrad": ["erprobt"]} and a["publisher"] == "Werkstatt"
   and a["url"] == "https://schau.kunde.example/my/assets/ideen-tagebuch", a)
ok("Die Antwort nennt die Merkmale mit Zahlen, ohne Verborgenes", r["merkmale"]["Branche"] == {"Bau": 2, "übergreifend": 1}, r["merkmale"])
ok("Keine Bilder, keine Dateinamen für das Modell", not re.search(r"image|[0-9a-f]{64}", json.dumps(r)))
e, r = tool("marketplace_search", q="Raumfahrt")
ok("Nichts Sichtbares: leer, und das Wort steht da", r["count"] == 0 and r["not_found"] == ["raumfahrt"] and "sag das" in r["hinweis"], r)
e, r = tool("marketplace_search", q="Raumfahrt Baustelle")
ok("Ob Verborgenes passt, verrät die Antwort nicht", [x["id"] for x in r["assets"]] == ["ideen-tagebuch"] and r["not_found"] == ["raumfahrt"], r)
ok("Der Betreiber sieht es", "ideen-geheim" in {x["id"] for x in tool("marketplace_search", "joerg", q="Raumfahrt")[1]["assets"]})
for w, want in (("Projekten", "ideen-cockpit"), ("Baustellen", "ideen-tagebuch"), ("Geräten", "ideen-tiefbau")):
    ok(f"Endung zählt nicht: {w}", want in {x["id"] for x in tool("marketplace_search", q=w)[1]["assets"]})
ok("Kurze Wörter bleiben ganz", [db.stem(w) for w in ("bau", "daten", "sap", "projekten", "fotos", "handwerker")]
   == ["bau", "daten", "sap", "projekt", "foto", "handwerk"])

print("\n=== Merkmale ===")


def ids(**k):
    return {x["id"] for x in tool("marketplace_search", **k)[1]["assets"]}


ok("Nach Namen, auch klein und englisch", ids(merkmale=["bau"]) == ids(merkmale=["Construction"]) == ids(merkmale=["branche-bau"])
   == {"ideen-tagebuch", "ideen-tiefbau"})
ok("Zwei Merkmale gelten zusammen, zwei Werte eines sind Alternativen",
   ids(merkmale=["Bau", "Projekte"]) == {"ideen-tagebuch"} and len(ids(merkmale=["Bau", "übergreifend"])) == 3)
ok("Mit Merkmal davor, und als Text mit Komma", ids(merkmale=["Branche: Bau"]) == ids(merkmale="Bau") and ids(merkmale="Bau, Projekte") == {"ideen-tagebuch"})
ok("Das ältere kategorie gilt weiter", ids(kategorie="branche-bau") == {"ideen-tagebuch", "ideen-tiefbau"})
e, r = tool("marketplace_search", merkmale=["Weltall"])
ok("Einen unbekannten Wert sagt die Antwort", r["unknown"] == ["Weltall"] and "nicht gefiltert" in r["hinweis"] and r["count"] == 3, r)
M.set_category("branche-service", db.DEFAULT_LANDSCAPE, {"en": {"title": "Service"}, "de": {"title": "Service"}}, by="t", facet="branche")
e, r = tool("marketplace_search", merkmale=["Service"])
ok("Ein mehrdeutiger Wert auch, mit Kennungen", "branche-service" in r["ambiguous"][0] and "abteilung-service" in r["ambiguous"][0], r)
ok("Mit Merkmal davor ist er eindeutig", "ambiguous" not in tool("marketplace_search", merkmale=["Abteilung: Service"])[1])

e, r = tool("marketplace_search", q="Baustelle", merkmale=["Pharma"])
ok("Ein dazu geratenes Merkmal macht nicht blind: Treffer ohne es, gekennzeichnet", [x["id"] for x in r["assets"]] == ["ideen-tagebuch"]
   and r["without_merkmale"] is True and "Mit Pharma gibt es dazu nichts" in r["hinweis"], r)
e, r = tool("marketplace_search", q="Mondflug", merkmale=["Pharma"])
ok("Auch so verrät die Antwort nichts Verborgenes", r["count"] == 0 and "without_merkmale" not in r and r["not_found"] == ["mondflug"], r)
e, r = tool("marketplace_search", q="Baustelle", merkmale=["Bau"])
ok("Passt das Merkmal, gilt es", r["count"] == 1 and "without_merkmale" not in r, r)
e, r = tool("marketplace_search", merkmale=["Pharma"])
ok("Ohne Suchworte bleibt die Einschränkung streng", r["count"] == 0 and "without_merkmale" not in r, r)

e, r = tool("marketplace_search", q="Projekte", merkmale=["erprobt"])
ok("Was ein Merkmal ausschließt, steht dabei; die Einschränkung gilt trotzdem", [x["id"] for x in r["assets"]] == ["ideen-tagebuch"]
   and [x["id"] for x in r["excluded_by_merkmale"]] == ["ideen-cockpit"] and "nicht verlangt" in r["hinweis"], r)

print("\n=== Zeigen ===")
tl = {t["name"]: t for t in rpc("tools/list")["result"]["tools"]}
ok("Karten haben eine Ansicht, das Bild ist nur für Ansichten", tl["marketplace_show"]["_meta"] == {"ui": {"resourceUri": "ui://marketplace/cards"}}
   and tl["marketplace_picture"]["_meta"]["ui"]["visibility"] == ["app"] and "_meta" not in tl["marketplace_search"], tl)
ok("Alles nur lesend", all(t["annotations"]["readOnlyHint"] for t in tl.values()))
e, r = tool("marketplace_show", ids=["ideen-tagebuch", "ideen-cockpit", "ideen-geheim", "gibtesnicht"])
ok("Gezeigt wird, was die Person sehen darf; Verborgenes sieht aus wie Fehlendes",
   [x["id"] for x in r["shown"]] == ["ideen-tagebuch", "ideen-cockpit"] and r["unknown"] == ["ideen-geheim", "gibtesnicht"], r)
ok("Ein zu großes Bild wird nicht versprochen", [x["picture"] for x in r["shown"]] == [True, False], r)
ok("Nur Verborgenes: abgelehnt", tool("marketplace_show", ids=["ideen-geheim"])[0] and tool("marketplace_show", ids=[])[0])
ok("Mehr als sechs: der Rest steht dabei", tool("marketplace_show", ids=["ideen-tiefbau"] + [f"x{i}" for i in range(9)])[1]["left_out"] == ["x5", "x6", "x7", "x8"])
e, c = tool("marketplace_picture", id="ideen-tagebuch")
ok("Das Bild kommt als Bild", not e and c["type"] == "image" and c["mimeType"] == "image/png" and base64.b64decode(c["data"]) == PNG, c)
ok("Verborgen, zu groß, ohne Bild, unbekannt: dieselbe Absage",
   {tool("marketplace_picture", id=i) for i in ("ideen-geheim", "ideen-cockpit", "ideen-tiefbau", "nix", "")} == {(True, "Dazu gibt es kein Bild für dich.")})
big = base64.b64encode(b"x" * entries.MAX_CHAT_IMAGE)
ok("Das größte erlaubte Bild passt durch das Gateway (1 MB je Antwort)", len(big) + 1000 < 1 << 20)
ok("Die Prüfung sagt es beim Einstellen", any("ohne Bild" in h for h in entries.hints(M, entries.entry(M, "ideen-cockpit")["draft_doc"], "ideen-cockpit"))
   and not any("ohne Bild" in h for h in entries.hints(M, entries.entry(M, "ideen-tagebuch")["draft_doc"], "ideen-tagebuch")))

print("\n=== Ansicht ===")
ok("Die Tür nennt die Fähigkeit", "resources" in rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]["capabilities"])
ok("Liste und Vorlagen", [x["uri"] for x in rpc("resources/list")["result"]["resources"]] == ["ui://marketplace/cards"]
   and rpc("resources/templates/list")["result"] == {"resourceTemplates": []})
v = rpc("resources/read", {"uri": "ui://marketplace/cards"})["result"]["contents"][0]
ok("Eine andere Adresse gibt es nicht", rpc("resources/read", {"uri": "ui://x"})["error"]["code"] == -32002)
ok("Art des Inhalts", v["mimeType"] == "text/html;profile=mcp-app")
ok("Die Ansicht setzt Texte nur als Text ein und nennt keine fremde Adresse",
   not re.search(r"innerHTML|outerHTML|insertAdjacent|document\.write|https?://|<link|<iframe|eval\(", v["text"]))

print("\n=== Lange Antworten ===")
for i in range(60):
    put(f"ideen-viel-{i:02}", f"Vielzahl {i}", "Ein Satz, der etwas länger ist, damit viele Einträge nicht in eine Antwort passen. " * 2, ["branche-handel"])
raw = rpc("tools/call", {"name": "marketplace_search", "arguments": {"q": "vielzahl"}})["result"]["content"][0]["text"]
r = json.loads(raw)
ok("Die Antwort bleibt unter dem Schnitt des Chats und nennt die Gesamtzahl",
   len(raw) < 12000 and r["count"] == 60 and 0 < r["shown"] < 60 and f"{60 - r['shown']} weitere" in r["hinweis"], len(raw))
ok("Vorlage im Chat: /ideen", "marketplace_show" in rpc("prompts/get", {"name": "ideen", "arguments": {"thema": "Bau"}})["result"]["messages"][0]["content"]["text"])

print("\n" + ("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLER"))
sys.exit(1 if fails else 0)
