"""Der Formularleser der Apps mit Datei-Upload: er endet immer (CS 1357).

Bis dahin drehte sich die Suche nach der Trennmarke und nach dem Ende der
Kopfzeilen ewig, sobald der Puffer voll war: EIN fehlerhafter Upload über
64 KB kostete die App einen Prozessorkern bis zum Neustart. Geprüft wird
jede Kopie in einem eigenen Faden mit Frist.

Aufruf: python3 lib/test_multipart.py
"""
import importlib.util
import io
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = ("marketplace", "help", "studio", "package-catalog")
BAD = []


def ok(cond, what):
    print(("ok     " if cond else "FEHLER ") + what)
    if not cond:
        BAD.append(what)


def text(app):
    with open(os.path.join(ROOT, "apps", app, "multipart.py"), encoding="utf-8") as f:
        return f.read()


def load(app):
    spec = importlib.util.spec_from_file_location("mp_" + app.replace("-", "_"),
                                                  os.path.join(ROOT, "apps", app, "multipart.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Drip(io.BytesIO):
    """Ein Strom, der höchstens `step` Bytes je Lesen gibt."""
    step = 7

    def read(self, n=-1):
        return super().read(min(n, self.step) if n and n > 0 else n)


def parse(m, body, tmp, limit=10 ** 7, stream=io.BytesIO, length=None, **kw):
    """-> ('ok', fields, files) | ('nein', Satz) | ('hängt',)"""
    out = []

    def run():
        try:
            out.append(("ok",) + m.parse(stream(body), "multipart/form-data; boundary=B",
                                          len(body) if length is None else length, limit, tmp, **kw))
        except m.MultipartError as e:
            out.append(("nein", str(e)))
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(10)
    return out[0] if out else ("hängt",)


def part(name, data, filename=None, head=b""):
    fn = f'; filename="{filename}"'.encode() if filename else b""
    return (b'--B\r\nContent-Disposition: form-data; name="' + name.encode() + b'"' + fn + b"\r\n"
            + head + b"\r\n" + data + b"\r\n")


END = b"--B--\r\n"
ok(len({text(a) for a in APPS}) == 1, "alle vier Apps tragen dieselbe Kopie")
for a in APPS:
    ok("multipart" in text(a) and "multipart.py" in open(os.path.join(ROOT, "apps", a, "Dockerfile"),
                                                          encoding="utf-8").read(), f"{a}: im Abbild")

for app in APPS:
    m = load(app)
    with tempfile.TemporaryDirectory() as tmp:
        big = os.urandom(200_000).replace(b"\r", b"x")

        # was nie enden wollte
        for what, body in (("keine Trennmarke, 200 KB", b"x" * 200_000),
                           ("fast eine Trennmarke, 200 KB", b"--A" * 70_000),
                           ("Kopfzeilen ohne Ende, 200 KB", b"--B\r\nX: " + b"x" * 200_000),
                           ("Kopfzeilen ohne Ende, 5 KB", b"--B\r\nX: " + b"x" * 5_000),
                           ("zu lange Kopfzeilen", part("a", b"1", head=b"X: " + b"y" * 20_000 + b"\r\n") + END),
                           ("mitten im Dateiteil zu Ende", part("f", big, "a.bin")[:-2]),
                           ("zu viele Teile", part("a", b"1") * 1001 + END),
                           ("zu viele Dateien", part("f", b"1", "a") * 1001 + END)):
            r = parse(m, body, tmp)
            ok(r[0] == "nein", f"{app}: {what} -> abgelehnt ({r[-1] if r[0] == 'nein' else r[0]})")
            ok(not os.listdir(tmp), f"{app}: {what} -> keine Datei bleibt liegen")
        r = parse(m, b"--B\r\nX: 1", tmp, length=10 ** 6)
        ok(r[0] == "nein", f"{app}: weniger Bytes als angekündigt -> abgelehnt")

        # was weiter gehen muss, auch wenn die Bytes tröpfeln
        body = b"Vorspann\r\n" + part("title", "Größe".encode()) + part("f", big, "C:\\x/a.bin") + END
        long_pre = b"v" * 150_000 + b"\r\n" + part("a", b"1") + END
        for how in (io.BytesIO, Drip):
            r = parse(m, body, tmp, stream=how)
            good = r[0] == "ok" and r[1] == {"title": "Größe"} and r[2]["f"]["bytes"] == len(big)
            ok(good, f"{app}: Feld und Datei gelesen ({how.__name__})")
            if good:
                with open(r[2]["f"]["path"], "rb") as f:
                    ok(f.read() == big, f"{app}: Datei unverändert ({how.__name__})")
                m.cleanup(r[2])
            ok(parse(m, long_pre, tmp, stream=how)[:2] == ("ok", {"a": "1"}),
               f"{app}: langer Vorspann ({how.__name__})")
        r = parse(m, part("a", b"1", head=b"X: " + b"y" * 9_000 + b"\r\n") + END, tmp)
        ok(r[0] == "ok" and r[1] == {"a": "1"}, f"{app}: Kopfzeilen mit 9 KB gehen")
        ok(parse(m, part("a", b"") + END, tmp)[:2] == ("ok", {"a": ""}), f"{app}: leeres Feld")

        # derselbe Name zweimal
        two = part("f", b"eins", "1") + part("f", b"zwei", "2") + END
        r = parse(m, two, tmp)
        ok(r[0] == "ok" and r[2]["f"]["filename"] == "2" and len(os.listdir(tmp)) == 1,
           f"{app}: zweimal derselbe Dateiname, nur die letzte Datei bleibt")
        m.cleanup(r[2])
        r = parse(m, two, tmp, repeat=True)
        ok(r[0] == "ok" and [x["filename"] for x in r[2]["f"]] == ["1", "2"], f"{app}: repeat gibt beide")
        m.cleanup(r[2])
        ok(not os.listdir(tmp), f"{app}: aufgeräumt")

print("ALLES GRÜN" if not BAD else f"{len(BAD)} FEHLER")
sys.stdout.flush()
os._exit(1 if BAD else 0)
