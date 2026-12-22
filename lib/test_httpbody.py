#!/usr/bin/env python3
"""Zwei Anfragen, eine Verbindung: bekommt die zweite ihre eigene Antwort?

Teil 1 prüft den Wächter `lib/httpbody` an einem kleinen Handler, Teil 2 JEDE
App, die HTTP/1.1 spricht: sie wird in einem eigenen Prozess mit leerem
Datenordner geladen, und jede Probe schickt eine Anfrage mit Rumpf und danach
`/healthz` über dieselbe Verbindung. Eine neue App mit HTTP/1.1 ist von
selbst dabei, weil die Liste aus den Quellen kommt.

Aufruf: python3 lib/test_httpbody.py [app …]
"""
import concurrent.futures
import glob
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LIB = os.path.dirname(os.path.abspath(__file__))
APPS = os.path.join(os.path.dirname(LIB), "apps")
sys.path.insert(0, LIB)

RUNNER = """
import sys
sys.path.insert(0, ".")
from http.server import ThreadingHTTPServer
import app
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
print("PORT", srv.server_address[1], flush=True)
srv.serve_forever()
"""

ID = "X-OAAP-User: probe\r\nX-OAAP-User-Id: 00000000-0000-4000-8000-000000000001\r\nX-OAAP-Roles: user\r\n"
JSON = "Content-Type: application/json\r\n"
FORM = "Content-Type: application/x-www-form-urlencoded\r\n"


class Conn:
    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=20)
        self.f = self.sock.makefile("rb")

    def send(self, method, path, headers="", body=b"", length=True):
        head = f"{method} {path} HTTP/1.1\r\nHost: probe\r\n{headers}"
        if length:
            head += f"Content-Length: {len(body)}\r\n"
        self.sock.sendall(head.encode() + b"\r\n" + body)

    def answer(self, method="GET"):
        """(status, schließt, rumpf); status 0, wenn die Verbindung zu ist."""
        try:
            line = self.f.readline()
        except OSError:
            line = b""
        if not line:
            return 0, True, b""
        if not line.startswith(b"HTTP/1."):
            return -1, True, line
        head = {}
        while True:
            raw = self.f.readline()
            if raw in (b"\r\n", b""):
                break
            k, _, v = raw.decode("latin-1").partition(":")
            head[k.lower()] = v.strip()
        body = b"" if method == "HEAD" else self.f.read(int(head.get("content-length") or 0))
        closing = head.get("connection", "").lower() == "close" or line.startswith(b"HTTP/1.0")
        return int(line.split()[1]), closing, body

    def close(self):
        self.f.close()
        self.sock.close()


def second(port, method, path, headers, body, length=True):
    """Eine Probe. '' = gut, sonst was falsch war."""
    c = Conn(port)
    try:
        c.send(method, path, headers, body, length)
        status, closing, _ = c.answer(method)
        if status < 100:
            return f"erste Antwort fehlt ({status})"
        if closing:
            # Angekündigt zu: dann darf auch nichts mehr kommen.
            rest = c.answer()
            return "" if rest[0] == 0 else f"Antwort {rest[0]} nach „Connection: close“"
        c.send("GET", "/healthz")
        status, _, got = c.answer()
        # 503 meldet eine App ohne Tunnel o. ä.; es zählt, dass es /healthz ist
        if status not in (200, 503) or not got.lstrip().startswith(b"{"):
            return f"zweite Antwort {status}: {got[:60]!r}"
        return ""
    finally:
        c.close()


def probes():
    small = b"null"
    # Ein Rumpf, der selbst wie eine Anfrage aussieht: er darf nie eine werden.
    inner = b"GET /healthz-aus-dem-rumpf HTTP/1.1\r\nHost: probe\r\n\r\n"
    big = b"a=" + b"b" * 300_000
    out = []
    for name, body in (("klein", small), ("Anfrage im Rumpf", inner), ("300 KB", big)):
        out += [(f"GET /healthz, {name}", "GET", "/healthz", "", body),
                (f"GET /mcp, {name}", "GET", "/mcp", ID, body),
                (f"POST /gibt-es-nicht, {name}", "POST", "/gibt-es-nicht", ID + FORM, body),
                (f"POST /gibt-es-nicht ohne Person, {name}", "POST", "/gibt-es-nicht", FORM, body),
                (f"POST /mcp, {name}", "POST", "/mcp", ID + JSON, body),
                (f"DELETE /mcp/x, {name}", "DELETE", "/mcp/x", ID, body)]
    out.append(("POST /mcp/_workspaces/x/delete", "POST", "/mcp/_workspaces/x/delete", ID + JSON, small))
    chunk = b"%x\r\n%s\r\n0\r\n\r\n" % (len(inner), inner)
    out.append(("chunked", "POST", "/gibt-es-nicht", ID + "Transfer-Encoding: chunked\r\n", chunk, False))
    out.append(("Content-Length keine Zahl", "POST", "/gibt-es-nicht", ID + "Content-Length: 1_0\r\n",
                b"0123456789", False))
    return out


def check_app(name):
    folder = os.path.join(APPS, *name.split("/"))
    with open(os.path.join(folder, "app.py"), encoding="utf-8") as f:
        source = f.read()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
        for key in set(re.findall(r'"([A-Z_]*(?:DATA_DIR|TMP_DIR))"', source)) | {"DATA_DIR"}:
            env[key] = tmp
        p = subprocess.Popen([sys.executable, "-c", RUNNER], cwd=folder, env=env, text=True,
                             encoding="utf-8", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            seen = []
            for line in p.stdout:
                if line.startswith("PORT "):
                    break
                seen.append(line)
            else:
                return [("startet", "".join(seen)[-600:])]
            log = []
            reader = threading.Thread(target=lambda: log.extend(p.stdout), daemon=True)
            reader.start()
            port = int(line.split()[1])
            out = []
            for what, *args in probes():
                try:
                    out.append((what, second(port, *args)))
                except (OSError, ValueError) as e:
                    out.append((what, f"{type(e).__name__}: {e}"))
            p.kill()
            reader.join(5)
            hit = [x for x in log if "healthz-aus-dem-rumpf" in x]
            out.append(("kein Rumpf wurde als Anfrage bearbeitet", hit[0].strip() if hit else ""))
            return out
        finally:
            p.kill()
            p.wait()


# ------------------------------------------------------------ der Wächter allein
def check_guard():
    from httpbody import DRAIN_MAX, BodyGuard
    ran = []

    class H(BodyGuard, BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def reply(self, body):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            ran.append(self.path)
            self.reply(b"{}")

        def do_POST(self):
            ran.append(self.path)
            want = self.path.strip("/")
            data = self.rfile.readline() if want == "zeile" else \
                self.rfile.read() if want == "alles" else \
                self.rfile.read(int(want)) if want.isdigit() else b""
            self.reply(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    out = []

    def ok(what, good, got=""):
        out.append((what, "" if good else f"falsch: {got!r}"))

    def two(path, body, headers="", length=True):
        c = Conn(port)
        c.send("POST", path, headers, body, length)
        a = c.answer()
        b = None
        if not a[1]:
            c.send("GET", "/healthz")
            b = c.answer()
        c.close()
        return a, b

    a, b = two("/4", b"abcdef")
    ok("teilweise gelesen, Verbindung bleibt", a == (200, False, b"abcd") and b and b[0] == 200, (a, b))
    a, b = two("/999", b"abc")
    ok("mehr verlangt als da ist: Ende statt Warten", a[2] == b"abc" and b and b[0] == 200, (a, b))
    a, b = two("/alles", b"abc\ndef")
    ok("read() ohne Länge endet am Rumpf", a[2] == b"abc\ndef" and b and b[0] == 200, (a, b))
    a, b = two("/zeile", b"ohne Zeilenende")
    ok("readline() endet am Rumpf", a[2] == b"ohne Zeilenende" and b and b[0] == 200, (a, b))
    a, b = two("/x", b"z" * DRAIN_MAX)
    ok("Rest genau an der Grenze: bleibt offen", not a[1] and b and b[0] == 200, (a, b))
    a, b = two("/x", b"z" * (DRAIN_MAX + 1))
    ok("Rest über der Grenze: angekündigt geschlossen", a[0] == 200 and a[1], a)
    a, b = two("/x", b"abcd", "Content-Length: 2\r\nContent-Length: 4\r\n", False)
    ok("zwei verschiedene Längen: geschlossen", a[0] == 200 and a[1], a)
    a, b = two("/x", b"0\r\n\r\n", "Content-Length: 5\r\nTransfer-Encoding: chunked\r\n", False)
    ok("Länge und chunked zugleich: geschlossen", a[0] == 200 and a[1], a)

    del ran[:]
    inner = b"GET /aus-dem-rumpf HTTP/1.1\r\nHost: x\r\n\r\n"
    for body, head, length in ((inner, "", True), (b"z" * DRAIN_MAX + inner, "", True),
                               (b"%x\r\n%s\r\n0\r\n\r\n" % (len(inner), inner),
                                "Transfer-Encoding: chunked\r\n", False)):
        two("/x", body, head, length)
    ok("kein Rumpf wurde als Anfrage bearbeitet", "/aus-dem-rumpf" not in ran, ran)

    c = Conn(port)                      # zwei Anfragen in einem Stück, die erste mit Rumpf
    c.sock.sendall(b"POST /x HTTP/1.1\r\nHost: x\r\nContent-Length: 4\r\n\r\nnull"
                   b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
    a, b = c.answer(), c.answer()
    c.close()
    ok("zusammen geschickt: beide beantwortet", a[0] == 200 and b[0] == 200, (a, b))
    srv.shutdown()
    return out


def main(argv):
    names = argv or sorted(
        os.path.relpath(os.path.dirname(p), APPS).replace(os.sep, "/")
        for p in glob.glob(os.path.join(APPS, "**", "app.py"), recursive=True)
        if re.search(r"^\s*protocol_version\s*=\s*['\"]HTTP/1\.1", open(p, encoding="utf-8").read(), re.M))
    if not argv and "studio/starter" not in names:
        names.append("studio/starter")      # die Vorlage, auch wenn sie je Antwort schließt
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        jobs = {n: pool.submit(check_app, n) for n in names}
        jobs = {"Wächter": pool.submit(check_guard), **jobs}
        for name, job in jobs.items():
            results = job.result()
            wrong = [(w, e) for w, e in results if e]
            bad += len(wrong)
            print(f"{'FEHL' if wrong else 'ok  '}  {name}: {len(results) - len(wrong)}/{len(results)}")
            for what, err in wrong:
                print(f"        {what}: {err}")
    return 1 if bad else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
