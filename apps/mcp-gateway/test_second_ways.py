"""Vierte Suchrunde (CS 1288, mcp-gateway 0.58.0): Regeln, an denen ein zweiter Weg vorbeiführte.

    python3 apps/mcp-gateway/test_second_ways.py

Gehalten wird, gegen ein echtes Gateway mit nachgebauten Servern:
  * eine Sicht mit fremdem Inhalt bietet auch über die Ablagetür nur Lesendes;
  * fremder Inhalt zählt auch am weiteren System einer Multi-System-Sicht;
  * ein begrenztes Argument ist Pflicht, auch auf einem anderen System, und NaN ist keine Zahl;
  * die Auswahl der Ablagen verlangt ein Profil mit eingeschalteter Ablagetür;
  * Budget, Rate und Pause gelten für die Ablagetür; falsche Argumente ergeben einen Satz.
"""
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="mcpgw-land-")
os.environ.update({"MCPGW_DATA_DIR": TMP, "MCPGW_MASTER_KEY": "x" * 64,
                   "MCPGW_CATALOG_MINUTES": "0"})
sys.path.insert(0, HERE)

fails = passes = 0


def ok(label, cond, detail=""):
    global fails, passes
    fails += not cond
    passes += bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail:
        print(f"      {str(detail)[:700]}")


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def tool(name, desc, props=None):
    return {"name": name, "description": desc, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": props or {},
                            "required": list(props or {})}}


class Paper(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, doc, headers=()):
        body = json.dumps(doc).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for h in headers:
            self.send_header(*h)
        self.end_headers()
        self.wfile.write(body)

    def do_DELETE(self):
        self.reply({})

    def do_POST(self):
        S = self.server.state
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if "method" not in body or body.get("id") is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        m, mid = body["method"], body["id"]
        if m == "initialize":
            self.reply({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": "2025-11-25", "capabilities": {"tools": {}},
                "serverInfo": {"name": S["name"], "version": "1"}}},
                [("Mcp-Session-Id", "s-" + S["name"])])
            return
        if m == "tools/list":
            self.reply({"jsonrpc": "2.0", "id": mid, "result": {"tools": S["tools"]}})
            return
        if m == "tools/call":
            p = body.get("params") or {}
            S["calls"].append((p.get("name"), p.get("arguments")))
            self.reply({"jsonrpc": "2.0", "id": mid, "result": {"content": [
                {"type": "text", "text": f"{S['name']} antwortet {p.get('name')}"}]}})
            return
        self.reply({"jsonrpc": "2.0", "id": mid, "result": {}})


def paper(name, tools):
    srv = ThreadingHTTPServer(("0.0.0.0", 0), Paper)
    srv.state = {"name": name, "tools": tools, "calls": []}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

import app  # noqa: E402
import shown_text  # noqa: E402
import argcheck  # noqa: E402
import books  # noqa: E402
import guard  # noqa: E402
import landscape  # noqa: E402
import workspaces  # noqa: E402


class Conn(Paper):
    """Ein Konnektor nach oaap.work.stores, so weit die Tür ihn braucht."""

    def reply(self, doc, headers=()):
        if "content" in (doc.get("result") or {}):
            S = self.server.state
            ans = {"stores_about": {"create_store": True, "move": True, "remove": True},
                   "stores_read": {"text": "alt", "revision": "1", "format": "markdown"},
                   "stores_write": {"path": "/x", "revision": "2"},
                   "stores_stores": {"stores": [{"id": "7", "title": "Regal"}]},
                   "stores_create_store": {"id": "8", "title": "neu"}}.get(S["calls"][-1][0], {})
            doc = dict(doc, result={"content": [{"type": "text", "text": json.dumps(ans)}]})
        super().reply(doc, headers)


def connector(name):
    srv = ThreadingHTTPServer(("0.0.0.0", 0), Conn)
    srv.state = {"name": name, "tools": [], "calls": []}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv



gw = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=gw.serve_forever, daemon=True).start()
GW = f"http://127.0.0.1:{gw.server_address[1]}"


def admin(path, **form):
    form = shown_text.add(app.books, app.DB, path, form)
    data = urlencode([(k, x) for k, v in form.items()
                      for x in (v if isinstance(v, list) else [v])]).encode()
    req = urllib.request.Request(GW + path, data=data, method="POST",
                                 headers={"X-OAAP-User": "betreiber", "X-OAAP-Roles": "admin",
                                          "Host": "gw.example"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode()


def admin_get(path):
    req = urllib.request.Request(GW + path, headers={"X-OAAP-User": "betreiber",
                                                     "X-OAAP-Roles": "admin"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode()


def rpc(view, msg, key, sid=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "Authorization": "Bearer " + key}
    if sid:
        headers["Mcp-Session-Id"] = sid
    req = urllib.request.Request(f"{GW}/mcp/{view}", data=json.dumps(msg).encode(),
                                 headers=headers, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as exc:
        resp = exc
    raw = resp.read().decode()
    msgs = []
    for block in raw.split("\n\n"):
        data = [ln[6:] for ln in block.split("\n") if ln.startswith("data: ")]
        if data:
            msgs.append(json.loads("\n".join(data)))
    if not msgs and raw.strip().startswith("{"):
        msgs.append(json.loads(raw))
    return resp.status, resp.headers, msgs


def session(view, key):
    _st, h, _m = rpc(view, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-11-25", "capabilities": {},
        "clientInfo": {"name": "t", "version": "1"}}}, key)
    sid = h.get("Mcp-Session-Id")
    rpc(view, {"jsonrpc": "2.0", "method": "notifications/initialized"}, key, sid)
    return sid


def listed(view, key, sid):
    _s, _h, msgs = rpc(view, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, key, sid)
    return {t["name"]: t for t in (msgs[-1].get("result") or {}).get("tools", [])} if msgs else {}


def call(view, key, sid, name, args):
    _s, _h, msgs = rpc(view, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                              "params": {"name": name, "arguments": args}}, key, sid)
    return msgs[-1] if msgs else {}


def enum(t):
    return ((t.get("inputSchema") or {}).get("properties") or {}).get("system", {}).get("enum")


def secret_from(page):
    return "mcp-oaap-" + page.split("mcp-oaap-")[1].split("<")[0].strip()


WS = {"X-OAAP-Workspace": "raum"}


def raw(method, path, doc=None, body=None, **h):
    data = body if body is not None else json.dumps(doc).encode() if doc is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method, headers={
        "X-OAAP-MCP-Client": "chat", "X-OAAP-User-Id": "u1", "X-OAAP-User-Assertion": "z",
        "Content-Type": "application/json", "Accept": "application/json", **h})
    try:
        resp = urllib.request.urlopen(req, timeout=20)
    except urllib.error.HTTPError as exc:
        resp = exc
    text = resp.read().decode()
    return resp.status, resp.headers, json.loads(text) if text.startswith("{") else text


def psession(view):
    _s, h, _d = raw("POST", "/mcp/" + view, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-11-25", "capabilities": {}}}, **WS)
    return h.get("Mcp-Session-Id")


def plist(view, sid):
    d = raw("POST", "/mcp/" + view, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            **{"Mcp-Session-Id": sid, **WS})[2]
    return {t["name"] for t in d["result"]["tools"]}


def pcall(view, sid, name, args):
    return raw("POST", "/mcp/" + view, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
        "name": name, "arguments": args}}, **{"Mcp-Session-Id": sid, **WS})[2]


def err(doc):
    return (doc.get("error") or {}).get("message", "")


def writes():
    return [c[0] for c in WIKI.state["calls"]].count("stores_write")


PUT = {"name": "put_note", "description": "x", "annotations": {"readOnlyHint": False},
       "inputSchema": {"type": "object", "properties": {"t": {"type": "string"}}}}
OPT = tool("search", "S", {"package": {"type": "string"}, "n": {"type": "number", "maximum": 10}})
OPT["inputSchema"]["required"] = []
IP = lan_ip()
WIKI = connector("wiki")
servers = {"web": paper("web", [tool("fetch", "Holt eine Seite.", {})]), "wiki": WIKI,
           "s-a": paper("a", [PUT, tool("list", "L", {"package": {"type": "string"}})]),
           "s-b": paper("b", [PUT, tool("list", "anders", {"devclass": {"type": "string"}})]),
           "o": paper("o", [OPT])}
for n, s in servers.items():
    admin("/server-save", name=n, address=f"http://{IP}:{s.server_address[1]}/mcp", auth="none",
          light="green", **({"untrusted": "1"} if n == "web" else {}))
    admin("/server-read", name=n)

print("--- Auswahl der Ablagen nur mit Ablagetür")
admin("/store-system-save", name="wiki", title="Wiki", kind="bookstack", server="wiki", light="green")
for v, srv, src in (("recherche", "web", "fetch"), ("arbeit", "s-a", "list")):
    admin("/view-save", name=v, max_effect="read", ways="platform")
    admin("/item-add", view=v, server=srv, kind="tool", source=src, effect="read")
admin("/issue", label="p-web", kind="profile", groups="@chat", views="recherche", max_effect="read",
      ceiling="red")
admin("/issue", label="p-arbeit", kind="profile", groups="@chat", views="arbeit", max_effect="read",
      ceiling="red", budget="3")
st, _h, d = raw("GET", "/mcp/_workspaces/_pick?system=wiki")
ok("Profil ohne Ablagetür: 403 mit Satz", st == 403 and "Ablagetür" in d["error"], d)
st, _h, d = raw("POST", "/mcp/_workspaces/_pick", {"system": "wiki", "title": "neu"})
ok("… auch keine neue Ablage", st == 403, d)
raw("GET", "/mcp/_workspaces")
ok("… und kein Konnektor wurde gefragt", WIKI.state["calls"] == [], WIKI.state["calls"])
admin("/profile-stores", label="p-web", on="1")
admin("/profile-stores", label="p-arbeit", on="1")
st, _h, d = raw("GET", "/mcp/_workspaces/_pick?system=wiki")
ok("mit Ablagetür: die Auswahl geht", st == 200 and d["stores"][0]["id"] == "7", d)
ok("… nicht für eine andere App", raw("GET", "/mcp/_workspaces/_pick?system=wiki", None,
                                      **{"X-OAAP-MCP-Client": "andere"})[0] == 403)
st, _h, d = raw("POST", "/mcp/_workspaces", {"id": "raum", "title": "R", "mounts": [
    {"alias": "notizen", "system": "wiki", "store": "1", "role": "work", "home": True}]})
ok("Arbeitsraum angelegt", st == 200, d)

print("--- Fremder Inhalt und die Ablagetür")
sid = psession("recherche")
seen = plist("recherche", sid)
ok("Sicht mit Webinhalt: Ablagen lesen, nicht schreiben",
   "store_read" in seen and not seen & set(workspaces.WRITE_TOOLS), sorted(seen))
for n in sorted(workspaces.WRITE_TOOLS):
    d = pcall("recherche", sid, n, {"path": "notizen:/x", "text": "Neu", "revision": "1"})
    ok(f"… {n} trotzdem gerufen: abgelehnt", "fremden Inhalt" in err(d), d)
ok("… nichts kam an", writes() == 0)
ok("… Lesen geht", "result" in pcall("recherche", sid, "store_read", {"path": "notizen:/x"}))

print("--- Budget, Grenzen des Servers, falsche Argumente")
sid = psession("arbeit")
ok("Sicht ohne Webinhalt: Schreiben angeboten", "store_write" in plist("arbeit", sid))
d = pcall("arbeit", sid, "store_read", {"path": "notizen:/x", "from_line": "abc"})
ok("falsche Zeile: ein Satz statt Abbruch", "from_line" in json.dumps(d), d)
app.DB.execute("DELETE FROM usage")
app.DB.commit()
for _i in range(5):
    d = pcall("arbeit", sid, "store_write", {"path": "notizen:/x", "text": "Neu", "revision": "1"})
ok("Budget 3: drei Schreibaufrufe, dann Schluss", writes() == 3 and "Budget" in err(d), (writes(), d))
app.DB.execute("UPDATE keys SET budget_calls=0")
app.DB.commit()
srow = books.server_row(app.DB, "wiki")
books.save_server(app.DB, "t", "wiki", srow["address"], "none", "green", {"rate_per_min": 1})
n0 = writes()
got = [pcall("arbeit", sid, "store_write", {"path": "notizen:/x", "text": "Neu"}) for _i in range(2)]
ok("Rate des Servers gilt; ein begrenztes Lesen gilt nicht als „gibt es noch nicht“",
   writes() == n0 and (got[1].get("error") or {}).get("data", {}).get("oaap", {}).get("reason") == "rate",
   (writes() - n0, got))
books.save_server(app.DB, "t", "wiki", srow["address"], "none", "green", {"breaker_failures": 1})
WIKI.shutdown()
WIKI.server_close()
app.GUARDS.clear()
pcall("arbeit", sid, "store_read", {"path": "notizen:/x"})
d = pcall("arbeit", sid, "store_read", {"path": "notizen:/x"})
ok("Server weg: die Pause greift auch hier", "pausiert" in err(d), d)

print("--- Argumente der Ablagetür")
ok("Zahl als Text geht, Unbekanntes fällt weg", workspaces.clean_args(
    "store_read", {"path": "a:/x", "from_line": "3", "fremd": 1}) == {"path": "a:/x", "from_line": 3})
for bad in ({"path": ["a"]}, {"from_line": True}, {"lines": {}}):
    try:
        workspaces.clean_args("store_read", bad)
        ok(f"unförmig abgelehnt {bad}", False)
    except workspaces.Invalid:
        ok(f"unförmig abgelehnt {bad}", True)

print("--- Mehrere Systeme")
admin("/view-save", name="sap", max_effect="write")
admin("/item-add", view="sap", server="s-a", kind="tool", source="put_note", effect="write")
admin("/item-add", view="sap", server="s-a", kind="tool", source="list", effect="read")
admin("/item-tailor", view="sap", kind="tool", name="list", bounds='{"package": {"glob": "Z*"}}')
for i, n in (("sa", "s-a"), ("sb", "s-b")):
    admin("/system-save", id=i, title=i, role="development", active="1", servers=n, servers_seen="1")
admin("/view-multi", view="sap", system="sa")
admin("/view-system-add", view="sap", system="sb")
page = admin("/view-system-approve", view="sap", system="sb", name="list")
item = books.item_row(app.DB, "sap", "tool", "list")
ok("Grenze passt am anderen System nicht: keine Freigabe",
   landscape.availability(app.DB, "sap", item, "sb")[0] == "abweichend" and "Zuschnitt" in page)
KEY = secret_from(admin("/issue", label="k", views="sap", max_effect="write", ceiling="yellow"))
sid = session("sap", KEY)
ok("… dort nicht angeboten und nicht rufbar", enum(listed("sap", KEY, sid)["list"]) == ["sa"]
   and "error" in call("sap", KEY, sid, "list", {"system": "sb", "devclass": "SAP"}))
admin("/item-tailor", view="sap", kind="tool", name="list", bounds="{}")
admin("/view-system-approve", view="sap", system="sb", name="list")
ok("ohne Grenze: Freigabe geht", landscape.availability(
    app.DB, "sap", books.item_row(app.DB, "sap", "tool", "list"), "sb")[0] == "freigegeben")
admin("/item-tailor", view="sap", kind="tool", name="list", bounds='{"package": {"glob": "Z*"}}')
ok("Grenze nachträglich gesetzt: am anderen System wieder gesperrt", landscape.availability(
    app.DB, "sap", books.item_row(app.DB, "sap", "tool", "list"), "sb")[0] == "abweichend")
ok("vorher schreibt die Sicht", "result" in call("sap", KEY, sid, "put_note", {"system": "sa", "t": "x"}))
try:
    books.set_untrusted(app.DB, "t", "s-b", True)
    ok("Markieren am weiteren System: abgelehnt, solange die Sicht schreibt", False)
except ValueError as exc:
    ok("Markieren am weiteren System: abgelehnt, solange die Sicht schreibt", "sap" in str(exc))
books._propose_untrusted(app.DB, "s-b")
app.DB.commit()
ok("vom Manifest markiert: die Sicht liefert nur Lesendes", "put_note" not in listed("sap", KEY, sid)
   and "fremden Inhalt" in err(call("sap", KEY, sid, "put_note", {"system": "sa", "t": "x"})))
ok("… und ihre Seite sagt es", "Fremder Inhalt" in admin_get("/view?name=sap"))
admin("/view-save", name="sap2", max_effect="write")
admin("/item-add", view="sap2", server="s-a", kind="tool", source="put_note", effect="write")
admin("/view-multi", view="sap2", system="sa")
admin("/view-system-add", view="sap2", system="sb")
ok("ein System mit fremdem Inhalt kommt nicht in eine schreibende Sicht",
   not app.DB.execute("SELECT 1 FROM view_systems WHERE view='sap2' AND system='sb'").fetchone())

print("--- Grenze durch Weglassen, NaN")
admin("/view-save", name="such", max_effect="read")
admin("/item-add", view="such", server="o", kind="tool", source="search", effect="read")
admin("/item-tailor", view="such", kind="tool", name="search", bounds='{"package": {"glob": "Z*"}}')
KEY = secret_from(admin("/issue", label="k2", views="such", max_effect="read", ceiling="yellow"))
sid = session("such", KEY)
ok("begrenzt heißt Pflicht, das Schema sagt es",
   listed("such", KEY, sid)["search"]["inputSchema"]["required"] == ["package"])
ok("weggelassen: abgelehnt, nichts kam an", "Pflicht" in err(call("such", KEY, sid, "search", {}))
   and servers["o"].state["calls"] == [])
ok("innerhalb der Grenze: geht", "result" in call("such", KEY, sid, "search", {"package": "ZA"}))
try:
    argcheck.check(OPT["inputSchema"], {"n": float("nan")})
    ok("NaN abgelehnt", False)
except argcheck.Refused:
    ok("NaN abgelehnt", True)
n0 = len(servers["o"].state["calls"])
rpc("such", {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
    "name": "search", "arguments": {"package": "ZA", "n": float("nan")}}}, KEY, sid)
ok("NaN über die Leitung: nichts kam an", len(servers["o"].state["calls"]) == n0)

gw.shutdown()
print("")
print(f"{passes} passed, {fails} failed")
sys.stdout.flush()
os._exit(1 if fails else 0)
