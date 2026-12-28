#!/usr/bin/env python3
"""Ein Server, der nicht aufhört (CS 1360): endlose Seiten, endlose Antworten, tröpfelnde Kopfzeilen.

Run: python3 apps/mcp-gateway/test_upstream.py
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import upstream as U  # noqa: E402

U.forbidden_ip = lambda ip: False           # der nachgebaute Server steht auf dieser Maschine
FAILED, PASSED, MODE, SEEN = [], [0], [""], {}


def check(label, cond, detail=""):
    if cond:
        PASSED[0] += 1
        print(f"  PASS  {label}")
    else:
        FAILED.append(label)
        print(f"  FAIL  {label}  {detail}")


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def out(self, doc):
        raw = doc if isinstance(doc, bytes) else json.dumps(doc).encode()
        self.send_response(200)
        for k, v in (("Content-Type", "application/json"), ("Mcp-Session-Id", "s"), ("Content-Length", len(raw))):
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(raw)

    def forever(self, piece, pause=0.0):
        try:
            while True:
                self.wfile.write(piece)
                SEEN["sent"] = SEEN.get("sent", 0) + len(piece)
                time.sleep(pause)
        except OSError:
            self.close_connection = True
            SEEN["cut"] = True

    def do_POST(self):
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        mode, way = MODE[0], msg["method"]
        if "id" not in msg:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif way == "initialize":
            if mode == "fehlertext":
                self.out({"jsonrpc": "2.0", "id": msg["id"], "error": "nein"})
            elif mode == "tief":
                self.out(b"[" * 200000)
            elif mode == "tropfen":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nX-A: ")
                self.forever(b"a", 0.1)
            elif mode == "weiter":
                self.forever(b"HTTP/1.1 100 Continue\r\n\r\n", 0.05)
            else:
                self.out({"jsonrpc": "2.0", "id": msg["id"], "result": {
                    "protocolVersion": U.NEWEST, "capabilities": {"tools": {}}, "serverInfo": {}}})
        else:
            SEEN["pages"] = n = SEEN.get("pages", 0) + 1
            result = {"tools": [{"name": f"t{n}", "inputSchema": {}}]}
            if mode == "endlos":
                result = {"tools": [], "nextCursor": f"{n}"}
            elif mode == "voll":
                result = {"tools": [], "nextCursor": f"{n}", "pad": "x" * 60000}
            elif mode == "drei" and n < 3:
                result["nextCursor"] = f"{n}"
            elif mode == "form":
                result = ["keine", "Liste"]
            self.out({"jsonrpc": "2.0", "id": msg["id"], "result": result})

    def do_DELETE(self):
        SEEN["delete"] = True
        self.send_response(200)
        self.send_header("Connection", "close")
        self.end_headers()
        if MODE[0] == "abmelden":
            self.forever(b"x" * 65536)


SRV = ThreadingHTTPServer(("127.0.0.1", 0), Server)
SRV.daemon_threads = True
threading.Thread(target=SRV.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{SRV.server_port}/mcp"


def read(mode, within, **kw):
    """(Ergebnis, Sekunden); None als Ergebnis: lief nach `within` Sekunden noch."""
    MODE[0] = mode
    SEEN.clear()
    got = []

    def run():
        try:
            got.append(U.list_catalog({}, URL, **kw)[0])
        except Exception as exc:  # noqa: BLE001
            got.append(exc)
    t0 = time.monotonic()
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(within)
    return (got[0] if got else None), time.monotonic() - t0


r, _ = read("drei", 20)
check("drei Seiten werden wie bisher gelesen", isinstance(r, dict) and [t["name"] for t in r["tool"]] == ["t1", "t2", "t3"], r)
r, _ = read("endlos", 20)
check("endlose leere Seiten enden mit einem Satz", isinstance(r, U.UpstreamError) and "Seiten" in str(r), r)
check("und nach der Höchstzahl an Seiten", SEEN["pages"] == U.MAX_PAGES, SEEN)
was, U.CATALOG_SECONDS, pages, U.MAX_PAGES = U.CATALOG_SECONDS, 1, U.MAX_PAGES, 10 ** 9
r, s = read("endlos", 20)
check("ein ganzer Katalog hat eine Zeitgrenze", isinstance(r, U.UpstreamError) and r.kind == "timeout" and s < 5, (r, s))
U.CATALOG_SECONDS = was
r, _ = read("voll", 20, max_bytes=100000)
check("und eine Grenze für die Menge", isinstance(r, U.TooLarge), r)
U.MAX_PAGES = pages
r, _ = read("fehlertext", 20)
check("ein Fehler als bloßer Text ist ein Fehler des Servers", isinstance(r, U.UpstreamError) and "nein" in str(r), r)
r, _ = read("tief", 20)
check("tief verschachteltes JSON ebenso", isinstance(r, U.UpstreamError), r)
r, _ = read("form", 20)
check("ein Ergebnis in falscher Form ist leer", isinstance(r, dict) and r["tool"] == [], r)
for mode, word in (("tropfen", "tröpfelnde Kopfzeile"), ("weiter", "endloses „100 Continue“")):
    r, s = read(mode, 20, timeout=1)
    check(f"{word}: nach der Frist getrennt", isinstance(r, U.UpstreamError) and r.kind == "timeout" and s < 6, (r, s))
r, s = read("abmelden", 20)
time.sleep(0.5)
check("die Antwort auf das Abmelden wird nicht gelesen", isinstance(r, dict) and SEEN.get("delete") and SEEN.get("cut")
      and SEEN.get("sent", 0) < 20 << 20 and s < 5, (r, s, SEEN))

print(f"\n{PASSED[0]} passed, {len(FAILED)} failed")
sys.exit(1 if FAILED else 0)
