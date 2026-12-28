"""Der Baustein „Hilfeartikel“ und die Lesetür (webbau 0.13.0, RFC-0156 Stufe 3).
Aufruf: py -3 test_hilfeartikel.py

Die öffentliche Tür der Hilfe ist eine Attrappe in der Form von help 0.14.0. Sie kann
einen Artikel ändern, zurückziehen und ausfallen. Geprüft: Markdown ohne fremdes HTML,
Auswahl, Einfrieren samt Bildern, die Ampel, die Frage beim Veröffentlichen, dass ein
zurückgezogener Artikel nie aus einer Kopie wiederkommt, und die Lesetür.
"""
import http.client
import json
import os
import re
import struct
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TMP = tempfile.mkdtemp(prefix="webbau-hilfe-")

FAILS, COUNT = [], [0]


def check(name, cond, detail=""):
    COUNT[0] += 1
    print("PASS" if cond else "FAIL", name, "" if cond else str(detail)[:600])
    if not cond:
        FAILS.append(name)


def png(w, h, extra=b""):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x02\0\0\0" + extra


SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
H = "https://hilfe.example/public"
ARTICLE = {"id": "netz", "source": "buch", "title": "Netz & Kabel", "path": "docs/netz.md", "lang": "de",
           "link": H + "/doc/buch/netz", "markdown": "# Netz & Kabel\n\nErster <b>Satz</b>. ![Plan](b/plan.png) ![Skizze](b/s.svg)\n\n"
           "## Kabel legen\n\nSiehe [Strom](strom.md#teil) und [Anker](#kabel-legen).\n", "media": {"b/plan.png": "buch/docs/b/plan.png",
                                                                                                    "b/s.svg": "buch/docs/b/s.svg"}}
FAKE = {"docs": {"buch:netz": ARTICLE}, "code": 0, "calls": [], "public": True}


class FakeHelp(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        FAKE["calls"].append(self.path)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if FAKE["code"] or not FAKE["public"]:
            return self.reply(FAKE["code"] or 404, b"nein", "text/html")
        if not u.path.startswith("/public/api/v1/"):
            return self.reply(404, b"nein", "text/html")
        p = unquote(u.path[len("/public/api/v1"):])
        docs = FAKE["docs"]
        if p == "/status":
            return self.json({"version": "0.14.0", "documents": len(docs), "public_path": True})
        if p == "/products":
            return self.json({"products": [{"product": "buch", "title": "Handbuch", "documents": len(docs)}]})
        if p == "/search":
            return self.json({"hits": [{"id": d["id"], "source": d["source"], "title": d["title"], "section": "Kabel legen",
                                        "anchor": "kabel-legen"} for d in docs.values() if q["q"].lower() in d["markdown"].lower()]})
        if p == "/topics":
            out = [{"id": d["id"], "title": d["title"], "link": d["link"]} for d in docs.values()] if q.get("product") == "buch" else []
            return self.json({"buch": out} if out else {})
        if p.startswith("/docs/"):
            d = docs.get(p[len("/docs/"):])
            if d and q.get("section"):
                if q["section"] != "kabel-legen" or "## Kabel legen" not in d["markdown"]:
                    return self.reply(404, b'{"error":"not found"}')
                d = dict(d, section="Kabel legen", media={}, markdown="## Kabel legen\n\n" + d["markdown"].split("## Kabel legen\n\n")[1])
            return self.json(dict(d, sections=[{"anchor": "kabel-legen", "heading": "Kabel legen"}])) if d else self.reply(
                404, b'{"error":"not found"}')
        if p == "/media/buch/docs/b/plan.png":
            return self.reply(200, png(640, 360), "image/png")
        if p == "/media/buch/docs/b/s.svg":
            return self.reply(200, SVG, "image/svg+xml")
        return self.reply(404, b"")

    def json(self, d):
        self.reply(200, json.dumps(d).encode())

    def reply(self, code, data, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


help_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeHelp)
threading.Thread(target=help_srv.serve_forever, daemon=True).start()
os.environ["WEBBAU_DATA_DIR"] = TMP
os.environ["WEBBAU_SITE_URL"] = "https://firma.example"
os.environ["OAAP_DESTINATION_HILFE_URL"] = f"http://127.0.0.1:{help_srv.server_port}/public/api/v1"
os.environ["OAAP_DESTINATION_ANDERES_URL"] = f"http://127.0.0.1:{help_srv.server_port}/ganz/woanders"

from webbau import helpdoc, markdown, model, outlet, render  # noqa: E402
import app  # noqa: E402

srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ADMIN = {"X-OAAP-Roles": "tenant_admin", "X-OAAP-User": "chefin"}


def call(method, path, body=None, headers=ADMIN):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
    h = dict(headers)
    if body is not None:
        body = json.dumps(body)
        h.update({"Content-Type": "application/json", "X-Webbau": "1"})
    c.request(method, path, body, h)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data


def op(**o):
    return call("POST", "/edit/api/op", dict({"page": ""}, **o))


def fresh():
    """Die Merkzeit der Ampel überspringen."""
    app.HELP._seen.clear()
    app.HELP._down.clear()
    app.HELP._helps["at"] = 0


def lights():
    fresh()
    return [c for c in call("GET", "/edit/api/site")[1]["checks"][""] if "Hilfeartikel" in c[1]]


def live(path="/"):
    b = call("GET", path, headers={})[1]
    return b.decode("utf-8") if isinstance(b, bytes) else json.dumps(b)


def block(bid):
    return model.block_of(app.load_site()["pages"][0], bid)


print("=== Markdown: nichts Fremdes wird Element ===")
W = markdown.Writer(prefix="x-", shift=1, images={"b.png": {"src": "a" * 16 + ".png", "w": 3, "h": 2}}, base=H, source="s", path="d/a.md")
EVIL = """<script>alert(1)</script> <img src=x onerror=alert(1)>
[a](javascript:alert(1)) [b](JaVaScRiPt:alert(1)) [c](data:text/html,x) [d](//boese.example) [e](https://ok.example/"onclick=1)
![x" onerror="alert(1)](b.png) ![fremd](https://boese.example/p.png) `<script>` **<i>fett</i>**

## <script>Kopf</script>

> <iframe src=x>

| <u>a</u> | b |
|---|---|
| [x](vbscript:1) | c |

- <object>
  - [tief](javascript:1)

```html
<script>alert(2)</script>
```
"""
h = W.blocks(EVIL)
tags = set(re.findall(r"<([a-z0-9]+)", h))
check("nur bekannte Elemente", tags <= {"p", "h3", "code", "pre", "strong", "em", "img", "blockquote", "table", "thead", "tbody", "tr",
                                        "th", "td", "ul", "ol", "li", "div", "a"}, tags)
check("die Ausgabe einer Redaktion nähme es an (kein Skript)", outlet.script_free(h.encode()) == "", outlet.script_free(h.encode()))
check("kein Link mit fremdem Schema", not re.search(r'href="(?!https://)', h), re.findall('href="[^"]*"', h))
check("genau ein Bild, aus der eigenen Ablage", re.findall(r'src="([^"]*)"', h) == ["/img/" + "a" * 16 + ".png"], h)
check("Alt-Text bricht nicht aus", 'alt="x&quot; onerror=&quot;alert(1)"' in h)
check("Link auf andere Hilfeseite", f'<a href="{H}/p/s/d/x%20y.md#teil"' in W.inline("[t](x%20y.md#teil)"), W.inline("[t](x%20y.md#teil)"))
check("Link aus der Hilfe hinaus bleibt Text", W.inline("[t](../../x.md)") == "t")
check("Anker mit Vorsatz", W.inline("[t](#kabel)") == '<a href="#x-kabel">t</a>' and 'id="x-kabel"' in W.blocks("## Kabel"))
n = W.blocks("1. eins\n2. zwei\n   - innen\n   - noch\n3. drei\n\nText")
check("verschachtelte Liste", n == "<ol><li>eins</li><li>zwei<ul><li>innen</li><li>noch</li></ul></li><li>drei</li></ol>\n<p>Text</p>", n)
check("Liste mit Fortsetzung und Leerzeile", W.blocks("- a\n  weiter\n\n- b") == "<ul><li>a weiter</li><li>b</li></ul>", W.blocks("- a\n  weiter\n\n- b"))
deep = "".join("  " * i + "- x\n" for i in range(60)) + ">" * 200 + " y"
check("tiefe Schachtelung bringt nichts zum Absturz", "<li>" in W.blocks(deep))
check("offener Codeblock endet am Ende", W.blocks("```\n<b>").endswith("&lt;b&gt;</code></pre>"))
check("Titel wird abgetrennt, nur der erste", markdown.strip_title("\n# A\n\n## B\nx") == "## B\nx" and markdown.strip_title("Text\n# A") == "Text\n# A")

print("\n=== Bildmaße ===")
jpg = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + struct.pack(">HH", 20, 30) + b"\0" * 12
check("PNG, JPEG, WebP", helpdoc.dims(png(7, 9)) == (7, 9) and helpdoc.dims(jpg) == (30, 20)
      and helpdoc.dims(b"RIFF\0\0\0\0WEBPVP8X" + b"\0" * 8 + b"\x09\0\0\x04\0\0") == (10, 5))
check("Schrott: keine Maße", helpdoc.dims(b"\xff\xd8\xff\xe0") == (0, 0) and helpdoc.dims(b"\x89PNG\r\n\x1a\nxx") == (0, 0))

print("\n=== Auswahl im Editor ===")
site = model.empty_site("Firma")
site["pages"][0]["blocks"] = [dict(model.new_block("text"), title="Willkommen", text="Hallo")]
app.save_site(site)
c, j = call("GET", "/edit/api/help")
check("nur die Destination, hinter der eine Hilfe antwortet", [x["name"] for x in j["helps"]] == ["HILFE"] and j["bound"] == 2, j)
check("Themen", j["products"][0]["title"] == "Handbuch" and j["hits"] == [])
check("Suche", call("GET", "/edit/api/help?q=satz")[1]["hits"][0]["ref"] == "buch:netz")
check("Thema ohne Suche listet", len(call("GET", "/edit/api/help?product=buch")[1]["hits"]) == 1)
check("Abschnitte", call("GET", "/edit/api/help/doc?help=HILFE&ref=buch:netz")[1]["sections"] == [{"anchor": "kabel-legen", "heading": "Kabel legen"}])
check("nur für die Administration", call("GET", "/edit/api/help", headers={"X-OAAP-Roles": "user"})[0] == 403)
c, j = op(op="add_block", type="help")
B1 = j["new_block"]
check("neuer Baustein: rot, bis etwas gewählt ist", lights()[0][0] == "err")
SRC = {"help": "HILFE", "mode": "article", "ref": "buch:netz", "section": "", "title": "Netz & Kabel"}
for bad in ({"help": "hilfe\"", "mode": "article", "ref": "buch:netz"}, {"help": "HILFE", "mode": "x", "ref": "buch:netz"},
            {"help": "HILFE", "mode": "article", "ref": "../x"}, "text", {"help": "HILFE", "mode": "list", "product": "A B"}):
    check(f"abgelehnt: {bad}", op(op="set_field", block=B1, path="source", value=bad)[0] == 400)
check("unbekannter Artikel wird nicht gewählt", op(op="set_field", block=B1, path="source", value=dict(SRC, ref="buch:geheim"))[0] == 400
      and block(B1)["source"] is None)
check("doc lässt sich nicht von Hand setzen", op(op="set_field", block=B1, path="doc", value={"markdown": "x"})[0] == 400)
c, j = op(op="set_field", block=B1, path="source", value=SRC)
d = block(B1)["doc"]
check("Auswahl holt Text und Bild", c == 200 and d["title"] == "Netz & Kabel" and list(d["images"]) == ["b/plan.png"]
      and d["images"]["b/plan.png"]["w"] == 640 and d["skipped"] == 1, d)
prev = call("GET", "/edit/preview/")[1].decode()
check("Vorschau zeigt ihn mit Bild aus der Ablage", "Kabel legen" in prev and "/edit/media/" + d["images"]["b/plan.png"]["src"] in prev)
ls = lights()
check("Ampel: aktuell, und das SVG ist genannt", [x[0] for x in ls] == ["ok", "warn"] and "nicht übernommen" in ls[1][1], ls)

print("\n=== veröffentlichen ===")
c, j = call("POST", "/edit/api/publish", {})
b = live()
check("Artikel steht auf der Seite", c == 200 and "Netz &amp; Kabel</h2>" in b and "Kabel legen</h3>" in b, b[-1500:])
check("fremdes HTML ist Text", "&lt;b&gt;Satz&lt;/b&gt;" in b)
check("Bild ist mitkopiert", f'/img/{d["images"]["b/plan.png"]["src"]}' in b
      and call("GET", "/img/" + d["images"]["b/plan.png"]["src"], headers={})[1] == png(640, 360))
check("kein SVG auf der Seite", "[Bild: Skizze]" in b and not [n for n in os.listdir(os.path.join(TMP, "public", "img")) if n.endswith("svg")])
check("Links in die öffentliche Hilfe und im Baustein", f'{H}/p/buch/docs/strom.md#teil' in b and f'href="#{B1}-kabel-legen"' in b
      and f'id="{B1}-kabel-legen"' in b)
check("ohne Skript", outlet.script_free(b.encode()) == "")
FAKE["code"] = 503
check("die Seite steht, wenn die Hilfe nicht antwortet", "Kabel legen" in live())
ls = lights()
check("Ampel gelb: nicht erreichbar", ls[0][0] == "warn" and "bleibt der zuletzt geholte Text" in ls[0][1] and len(ls[0]) == 2, ls)
c, j = call("POST", "/edit/api/publish", {})
check("veröffentlichen geht, Text bleibt", c == 200 and "Kabel legen" in live())
FAKE["code"] = 0

print("\n=== doppelte Texte (0.13.1) ===")
twice = lambda: [x for x in lights() if "zwei Adressen" in x[1]]          # noqa: E731
check("Hilfe nicht freigegeben: kein Hinweis", not twice())
ARTICLE["findable"] = True
check("Hilfe freigegeben: Hinweis, der nichts blockiert", len(twice()) == 1 and twice()[0][0] == "warn" and len(twice()[0]) == 2)
call("POST", "/edit/api/op", {"op": "set_visibility", "search": False})
check("eigene Seite nicht für Suchmaschinen: kein Hinweis", app.load_site()["visibility"]["search"] is False and not twice())
call("POST", "/edit/api/op", {"op": "set_visibility", "search": True})
op(op="set_field", block=B1, path="source", value=dict(SRC, section="kabel-legen"))
check("nur ein Abschnitt: kein Hinweis", not twice())
op(op="set_field", block=B1, path="source", value=SRC)
del ARTICLE["findable"]
call("POST", "/edit/api/publish", {})

print("\n=== geändert ===")
ARTICLE["markdown"] += "\nNeuer Absatz.\n"
ls = lights()
check("Ampel gelb: geändert, und der Knopf wird frei", ls[0][0] == "warn" and "seit der Veröffentlichung geändert" in ls[0][1]
      and ls[0][2] == "publish", ls)
check("von selbst ändert sich nichts", "Neuer Absatz" not in live())
call("POST", "/edit/api/publish", {})
check("nach dem Veröffentlichen steht der neue Text da", "Neuer Absatz" in live() and lights()[0][0] == "ok")

print("\n=== zurückgezogen ===")
del FAKE["docs"]["buch:netz"]
ls = lights()
check("Ampel rot", ls[0][0] == "err" and "nicht mehr öffentlich" in ls[0][1] and ls[0][2] == "publish", ls)
c, j = call("POST", "/edit/api/publish", {})
check("Veröffentlichen fragt, statt zu handeln", c == 409 and [a["id"] for a in j["ask"]] == [B1] and "Neuer Absatz" in live(), j)
c, j = call("POST", "/edit/api/publish", {"leave_out": ["anderer"]})
check("die Zustimmung gilt nur für genau diesen Baustein", c == 409)
c, j = call("POST", "/edit/api/publish", {"leave_out": [B1]})
check("weggelassen", c == 200 and "Neuer Absatz" not in live() and "Willkommen" in live() and block(B1)["source"], c)
ls = lights()
check("Baustein bleibt im Entwurf, rot, ohne den Knopf frei zu halten", ls[0][0] == "err" and len(ls[0]) == 2, ls)
vs = call("GET", "/edit/api/versions")[1]["versions"]
with_text = next(v["id"] for v in vs if "Neuer Absatz" in open(os.path.join(TMP, "history", v["id"] + ".json"), encoding="utf-8").read())
call("POST", "/edit/api/restore", {"id": with_text})
FAKE["code"] = 503
fresh()
check("frühere Fassung geholt, Hilfe schweigt: trotzdem nicht aus der Kopie", "Neuer Absatz" in block(B1)["doc"]["markdown"]
      and call("POST", "/edit/api/publish", {})[0] == 409 and "Neuer Absatz" not in live())
app.HELP.__init__(TMP, app.store_help_image)
check("auch nach einem Neustart", call("POST", "/edit/api/publish", {})[0] == 409)
FAKE["code"], FAKE["public"] = 0, False
fresh()
check("öffentlicher Pfad ganz aus: rot", lights()[0][0] == "err")
FAKE["public"], FAKE["docs"]["buch:netz"] = True, ARTICLE
fresh()
check("wieder öffentlich: erscheint wieder", call("POST", "/edit/api/publish", {})[0] == 200 and "Neuer Absatz" in live())

print("\n=== Abschnitt und Liste ===")
B2 = op(op="add_block", type="help")[1]["new_block"]
op(op="set_field", block=B2, path="source", value=dict(SRC, section="kabel-legen", title="Kabel legen"))
B3 = op(op="add_block", type="help")[1]["new_block"]
op(op="set_field", block=B3, path="source", value={"help": "HILFE", "mode": "list", "product": "buch", "title": "Handbuch"})
op(op="set_field", block=B3, path="title", value="Alles zum Nachlesen")
check("alle drei veröffentlicht", call("POST", "/edit/api/publish", {})[0] == 200)
b = live()
check("Abschnitt mit eigener Überschrift, ohne den Rest", "Kabel legen</h2>" in b and b.count("Erster ") == 1)
check("Liste mit Links in die Hilfe", "Alles zum Nachlesen</h2>" in b and f'<li><a href="{H}/doc/buch/netz" rel="noopener">Netz &amp; Kabel</a></li>' in b)
ids = re.findall(r' id="([^"]+)"', b)
check("keine doppelten Anker", len(ids) == len(set(ids)), ids)
kept = ARTICLE["markdown"]
ARTICLE["markdown"] = kept.replace("## Kabel legen", "## Leitungen")
fresh()
c, j = call("POST", "/edit/api/publish", {})
check("verschwundener Abschnitt fragt", c == 409 and [a["title"] for a in j["ask"]] == ["Kabel legen"], j)
ARTICLE["markdown"] = kept
fresh()
FAKE["calls"].clear()
for _ in range(20):
    op(op="set_field", block=B3, path="title", value="Alles zum Nachlesen")
check("Tippen fragt die Hilfe nicht jedes Mal", len(FAKE["calls"]) <= 3, len(FAKE["calls"]))
only = model.empty_site("X")
only["pages"][0]["blocks"] = [dict(model.new_block("help"), source=SRC, doc=block(B1)["doc"])]
h = render.render_page(only, only["pages"][0], render.Ctx())
check("als erster Baustein ist er die Hauptüberschrift", h.count("<h1") == 1 and "Kabel legen</h2>" in h)

print("\n=== Assistent im Chat ===")
MCP = {"X-OAAP-Roles": "tenant_admin,user", "X-OAAP-User": "chefin", "Content-Type": "application/json"}


def tool(name):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
    c.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": name, "arguments": {}}}), MCP)
    r = c.getresponse().read().decode("utf-8")
    c.close()
    return json.dumps(json.loads(r), ensure_ascii=False)


call("POST", "/edit/api/publish", {})
check("nichts zu tun", "Nichts zu tun" in tool("webbau_publish"))
ARTICLE["markdown"] += "\nAus dem Chat.\n"
check("geänderter Artikel lässt sich veröffentlichen", "Veröffentlicht." in tool("webbau_publish") and "Aus dem Chat" in live())
del FAKE["docs"]["buch:netz"]
check("Übernehmen auf Produktiv erkennt ihn in der fertigen Fassung", app.HELP.withdrawn(app.load_published())
      == ["Netz & Kabel", "Kabel legen", "Alles zum Nachlesen"], app.HELP.withdrawn(app.load_published()))
r = tool("webbau_publish")
check("zurückgezogen: der Assistent entscheidet das nicht", "Im Editor beim" in r and "Aus dem Chat" in live(), r)
FAKE["docs"]["buch:netz"] = ARTICLE
fresh()

print("\n=== mit Redaktion: Ausgaben als echte Prozesse ===")
import socket  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
PROCS = []


def http_(port, method, path, body=None, headers=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(),
                               dict(headers or {}, **({"Content-Type": "application/json", "X-Webbau": "1"} if body is not None else {})),
                               method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as x:
            return x.status, x.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def start(name, mode, extra=None):
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("OAAP_DESTINATION")}
    env.update(WEBBAU_DATA_DIR=os.path.join(TMP, name), WEBBAU_MODE=mode, PORT=str(port),
               WEBBAU_SITE_URL=f"https://{name}.example", **(extra or {}))
    PROCS.append(subprocess.Popen([sys.executable, os.path.join(HERE, "app.py")], cwd=HERE, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    for _ in range(80):
        try:
            http_(port, "GET", "/")
            return port
        except OSError:
            time.sleep(.1)
    raise SystemExit("startet nicht: " + name)


def gate(target):
    """Wie das Tor der Plattform: setzt den Abo-Benutzer."""
    class G(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do(self):
            n = int(self.headers.get("Content-Length") or 0)
            h_ = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "x-oaap-user")}
            c = http.client.HTTPConnection("127.0.0.1", target, timeout=30)
            c.request(self.command, self.path, self.rfile.read(n) if n else None, dict(h_, **{"X-OAAP-User": "api:ausgabe.redaktion"}))
            r = c.getresponse()
            d = r.read()
            self.send_response(r.status)
            self.send_header("Content-Length", str(len(d)))
            self.end_headers()
            self.wfile.write(d)
        do_GET = do_POST = do_PUT = do_DELETE = do
    g = ThreadingHTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=g.serve_forever, daemon=True).start()
    return g.server_port


try:
    t_port, p_port = start("probe", "outlet"), start("echt", "outlet")
    r_port = start("buero", "office", {"OAAP_DESTINATION_TEST_URL": f"http://127.0.0.1:{gate(t_port)}",
                                       "OAAP_DESTINATION_ECHT_URL": f"http://127.0.0.1:{gate(p_port)}",
                                       "OAAP_DESTINATION_HILFE_URL": os.environ["OAAP_DESTINATION_HILFE_URL"]})
    ed = lambda path, body: http_(r_port, "POST", "/edit/api/" + path, body, ADMIN)      # noqa: E731
    tv = json.loads(http_(r_port, "GET", "/edit/api/targets", headers=ADMIN)[1])
    check("die Hilfe steht nicht unter den Zielen", [x["name"] for x in tv["available"]] == ["ECHT", "TEST"], tv)
    check("Ziele gesetzt", ed("targets", {"test": "TEST", "production": "ECHT"})[0] == 200)
    ob = json.loads(ed("op", {"op": "add_block", "page": "", "type": "help"})[1])["new_block"]
    ed("op", {"op": "set_field", "page": "", "block": ob, "path": "source", "value": SRC})
    st, b = ed("publish", {})
    seen = http_(t_port, "GET", "/")[1].decode()
    img = re.findall(r'src="(/img/[0-9a-f]+\.png)"', seen)
    check("die Ausgabe nimmt die fertige Seite samt Bild", st == 200 and "Kabel legen" in seen and img
          and http_(t_port, "GET", img[0])[0] == 200, (st, b[:300], img))
    check("Übernehmen auf Produktiv", ed("promote", {})[0] == 200 and "Kabel legen" in http_(p_port, "GET", "/")[1].decode())
    del FAKE["docs"]["buch:netz"]
    st, b = ed("promote", {})
    check("zurückgezogen: Übernehmen verweigert mit Satz", st == 400 and "nicht mehr öffentlich" in json.loads(b)["error"], b[:300])
    st, b = ed("publish", {})
    check("Veröffentlichen fragt auch in der Redaktion", st == 409 and json.loads(b)["ask"][0]["id"] == ob)
    check("ohne den Baustein auf Test und Produktiv", ed("publish", {"leave_out": [ob]})[0] == 200 and ed("promote", {})[0] == 200
          and "Kabel legen" not in http_(p_port, "GET", "/")[1].decode())
    f = json.loads(http_(t_port, "GET", "/_seite/v1/info")[1])
    check("Lesetür: Test-Ausgabe sagt, dass sie eine ist", f["test"] is True, f)
    check("Lesetür: Produktiv, mit eigener Adresse", json.loads(http_(p_port, "GET", "/_seite/v1/info")[1])["test"] is False
          and f["url"] == "https://probe.example")
finally:
    for pr in PROCS:
        pr.terminate()
FAKE["docs"]["buch:netz"] = ARTICLE

print("\n=== Lesetür ===")
op(op="set_design", site_name="Firma <b>", footer="nicht verraten")
f = json.loads(live("/_seite/v1/info"))
check("nennt die veröffentlichte Fassung, nicht den Entwurf", f["name"] == "Firma", f)
check("nur Name, Farben, Logo und Seiten", set(f) == {"v", "name", "url", "primary", "accent", "logo", "test", "pages"})
check("Seiten aus Menü und Fußzeile mit ganzer Adresse", {"title": "Impressum", "url": "https://firma.example/impressum/", "legal": True}
      in f["pages"] and f["pages"][0]["url"] == "https://firma.example/")
s = app.load_site()
s["pages"].append({"slug": "geheim", "title": "Geheim", "description": "", "in_menu": False, "blocks": []})
app.save_site(s)
call("POST", "/edit/api/publish", {})
check("eine Seite außerhalb von Menü und Fußzeile fehlt", "eheim" not in live("/_seite/v1/info"))
check("ohne Logo 404", call("GET", "/_seite/v1/logo", headers={})[0] == 404 and call("GET", "/_seite/v1/site.json", headers={})[0] == 404)
app.MODE = "office"
check("eine Redaktion hat keine Lesetür", call("GET", "/_seite/v1/info", headers={})[0] == 404)
check("die Hilfe steht nicht zur Wahl als Ausgabe", [x["name"] for x in app.targets_view()["available"]] == ["ANDERES"])
app.MODE = "single"
with open(os.path.join(HERE, "oaap-app.yaml"), encoding="utf-8") as fh:
    man = fh.read()
check("Manifest: calls und Version", "calls: /_seite/v1" in man and f"version: {app.VERSION}" in man)

t0 = time.monotonic()
markdown.Writer().blocks("# " + " " * 20000 + "x" + " " * 20000 + "y")
check("Überschrift mit vielen Leerzeichen hält nichts an (CS 1360)", time.monotonic() - t0 < 5, time.monotonic() - t0)
check("Rauten am Ende fallen weg wie bisher", [markdown.heading(x) for x in ("## b ##", "# c # d #  ", "#x")]
      == [(2, "b"), (1, "c # d"), None])

print(f"\n{COUNT[0] - len(FAILS)}/{COUNT[0]} PASS")
sys.exit(1 if FAILS else 0)
