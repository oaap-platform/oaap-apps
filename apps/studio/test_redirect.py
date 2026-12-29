"""Kein Schlüssel folgt einer Umleitung (0.9.3, CS 1302).

    python3 apps/studio/test_redirect.py
"""
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deployer  # noqa: E402
import fleet  # noqa: E402

SEEN, fails = [], 0


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        SEEN.append((self.server.tag, self.headers.get("Authorization")))
        self.send_response(302 if self.server.tag == "um" else 200)
        if self.server.tag == "um":
            self.send_header("Location", f"http://localhost:{away.server_port}/")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")
    do_POST = do_GET


def srv(tag):
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.tag = tag
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}" + ("" if cond else f"\n      {detail}"))


away, um = srv("fremd"), srv("um")
URL = f"http://127.0.0.1:{um.server_port}/deploy/app-test"
good, st, data = deployer.status(URL, "GEHEIM")
ok("Nachsehen: 302 ist eine Absage", not good and st == 302, (st, data))
good, st, data = deployer.announce(URL, "GEHEIM", "m", "0" * 64, 1)
ok("Anmelden: 302 ist eine Absage", not good and st == 302, (st, data))
ok("... und der Satz sagt, was zu tun ist", "endgültige Adresse" in deployer.explain(302, {}))
doc, why = fleet._fetch(URL, "FLOTTE")
ok("Flotten-Auskunft: Absage mit Grund", doc is None and "leitet um" in why, why)
ok("beim fremden Server kam nichts an", {t for t, _ in SEEN} == {"um"} and len(SEEN) == 3, SEEN)
print("alles grün" if not fails else f"{fails} rot")
sys.exit(1 if fails else 0)
