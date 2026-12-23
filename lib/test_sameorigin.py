#!/usr/bin/env python3
"""Nimmt eine App ein Formular an, das eine fremde Seite abschickt?

Jede App, die den Wächter `lib/sameorigin` trägt, läuft in einem eigenen
Prozess mit leerem Datenordner. Ein gefälschtes Formular muss 403 mit dem
Satz des Wächters geben, dasselbe von der eigenen Seite oder einem Skript nicht.

Aufruf: python3 lib/test_sameorigin.py [app …]
"""
import concurrent.futures
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

LIB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(LIB)
sys.path[:0] = [ROOT, LIB]
import importlib  # noqa: E402

import sameorigin  # noqa: E402
from test_httpbody import RUNNER  # noqa: E402

APPS = importlib.import_module("check-shared").SHARED["sameorigin"]
ID = {"X-OAAP-User": "probe", "X-OAAP-User-Id": "00000000-0000-4000-8000-000000000001",
      "X-OAAP-Roles": "admin,keyuser,user", "Host": "app.knoten.example"}
OWN = {"Origin": "https://app.knoten.example", "Sec-Fetch-Site": "same-origin"}
SIBLING = {"Origin": "https://andere.knoten.example", "Sec-Fetch-Site": "same-site"}


def post(port, path, headers, method="POST"):
    """True, wenn der Wächter abgelehnt hat."""
    rq = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=b"x=1", method=method,
                                headers={**ID, **headers})
    try:
        with urllib.request.urlopen(rq, timeout=20) as r:
            return False if r.status else False
    except urllib.error.HTTPError as e:
        return e.code == 403 and sameorigin.TEXT.encode() in e.read()


def probe(app):
    data = tempfile.mkdtemp(prefix=f"sameorigin-{app}-")
    env = {**os.environ, "PYTHONUTF8": "1", "DATA_DIR": data}
    for k in ("CHAT_DATA_DIR", "STORE_EDITOR_DATA", "WEBBAU_DATA", "WEBBAU_DATA_DIR", "WEGWEISER_DATA_DIR",
              "AIGW_DATA_DIR", "FLEETVIEW_DATA", "MCPGW_DATA_DIR"):
        env[k] = data
    p = subprocess.Popen([sys.executable, "-c", RUNNER], cwd=os.path.join(ROOT, "apps", app), env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    out = []
    try:
        port = 0
        for line in p.stdout:
            if line.startswith("PORT"):
                port = int(line.split()[1])
                break
        if not port:
            return app, [("startet", False)]
        w = "/gibt-es-nicht"
        out = [("fremde Unteradresse: nein", post(port, w, SIBLING)),
               ("auch PUT und DELETE", post(port, w, SIBLING, "PUT") and post(port, w, SIBLING, "DELETE")),
               ("Origin null: nein", post(port, w, {"Origin": "null"})),
               ("eigene Seite: ja", not post(port, w, OWN)),
               ("Skript: ja", not post(port, w, {})),
               ("Bearer-Schlüssel: ja", not post(port, w, {**SIBLING, "Authorization": "Bearer k"}))]
        if app == "ai-gateway":
            out.append(("/v1 bedient fremde Seiten mit eigenem Schlüssel",
                        not post(port, "/v1/chat/completions", SIBLING) and post(port, "/v1x", SIBLING)))
        if app == "mcp-gateway":
            out.append(("/mcp bedient Clients im Browser", not post(port, "/mcp/x", SIBLING)))
            out.append(("Verwaltung und eigene Zugänge nicht", post(port, "/issue", SIBLING)
                        and post(port, "/me/credential", SIBLING)))
        return app, out
    finally:
        p.kill()


if __name__ == "__main__":
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(5) as ex:
        for app, rows in ex.map(probe, sys.argv[1:] or APPS):
            for label, good in rows:
                bad += not good
                print(f"{'PASS' if good else 'FAIL'}  {app}: {label}")
    print("ALLES GUT" if not bad else f"{bad} FEHLER")
    sys.exit(1 if bad else 0)
