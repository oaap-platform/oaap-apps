"""Der kleine Zwilling-Client (CS 1374): eine Kennung aus einem Formular wird Teil
einer Adresse. Mit „/“ und „?“ darin landete ein Schreibzugriff in der Gruppe einer
anderen App. Fünf Apps tragen dieselbe Datei.

    py -3 lib/test_twinclient.py
"""
import http.server
import importlib.util
import os
import sys
import threading

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps")
APPS = ["partnerverwaltung", "mitarbeiterverwaltung", "projekt", "raci", "vorgaenge"]
UID = "11111111-1111-1111-1111-111111111111"
got, fails = [], 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(("OK    " if cond else "FEHLER") + f" {label}" + (f"  -- {detail}" if not cond else ""))


class Twin(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        got.append(self.path)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    do_PUT = do_GET

    def log_message(self, *_a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Twin)
threading.Thread(target=srv.serve_forever, daemon=True).start()
texts = set()
for app in APPS:
    path = os.path.join(ROOT, app, "twin.py")
    with open(path, encoding="utf-8") as f:
        texts.add(f.read())
    spec = importlib.util.spec_from_file_location("twin_" + app, path)
    twin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(twin)
    twin.TWIN_URL, twin.PLATFORM_KEY = f"http://127.0.0.1:{srv.server_port}/twin", "x"
    got.clear()
    for bad in (f"urn:oaap:obj:{UID}/groups/raci.assignments?", UID + "?at=x", UID + "/../x", UID + "\n", "", None, "x"):
        try:
            twin.write_group(bad, "crm.core", activities=[{"key": "Task"}])
            ok(f"{app}: write_group nimmt {bad!r} nicht an", False)
        except twin.TwinError as e:
            if e.status != 404:
                ok(f"{app}: sagt 404", False, e.status)
        if twin.get_object(bad) is not None:
            ok(f"{app}: get_object findet {bad!r} nicht", False)
    ok(f"{app}: keine präparierte Kennung verlässt die App", got == [], got)
    twin.write_group(f"urn:oaap:obj:{UID}", "crm.core", activities=[{"key": "Task"}])
    twin.get_object(UID)
    ok(f"{app}: eine richtige geht unverändert hinaus",
       got == [f"/twin/objects/urn:oaap:obj:{UID}/groups/crm.core", f"/twin/objects/{UID}"], got)
ok("alle fünf Kopien sind gleich", len(texts) == 1)
sys.exit(1 if fails else 0)
