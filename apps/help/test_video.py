#!/usr/bin/env python3
"""Videos nach Klick (RFC-0156 §6.1).

    python3 test_video.py [Port zum Ansehen]
"""
import os
import re
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import render  # noqa: E402
import written  # noqa: E402
from library import Library  # noqa: E402

fails = 0
ID = "VmIV7EXRXWY"


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:700]}")


def shown(target, alt="Titel"):
    return render.VIDEO_MARK in render.to_html(f"![{alt}]({target})", "a.md")


for u in (f"https://www.youtube.com/watch?v={ID}", f"https://youtube.com/watch?v={ID}&t=10s", f"https://youtu.be/{ID}?si=abc",
          f"https://m.youtube.com/watch?list=PL1&v={ID}", f"https://www.youtube.com/embed/{ID}", "https://youtu.be/-0xiCo92CUY"):
    ok("Video: " + u, shown(u))
for u in (f"http://www.youtube.com/watch?v={ID}", f"https://www.youtube.com.boese.example/watch?v={ID}", f"https://boese.example/youtu.be/{ID}",
          f"https://www.youtube.com@boese.example/watch?v={ID}", "https://youtu.be/zukurz", f"https://youtu.be/{ID}zulang", "bild.png",
          "https://boese.example/v.mp4", "javascript:alert(1)"):
    ok("kein Video: " + u, not shown(u))
h = render.to_html(f'![A" onclick="x <b>&amp;](https://youtu.be/{ID})', "a.md")
ok("Titel wird escaped", render.VIDEO_MARK in h and 'onclick="' not in h and "<b>" not in h, h)
ok("vor dem Klick lädt nichts Fremdes", "<iframe" not in h and "<img" not in h and " src=" not in h, h)
h = render.to_html(f"Siehe ![Titel](https://youtu.be/{ID}) hier.", "a.md")
ok("mitten im Satz: nur ein Link", render.VIDEO_MARK not in h and ">Video: Titel</a>" in h, h)
h = render.to_html('```\n![x](https://youtu.be/%s)\n```\n\n<figure class="video"><button data-yt="x">' % ID, "a.md")
ok("Codeblock und rohes HTML: kein Video", render.VIDEO_MARK not in h, h)
t = time.time()
render.to_html("![x](https://www.youtube.com/watch?" + "a&" * 40000 + ")", "a.md")
ok("lange Adresse rechnet kurz", time.time() - t < 1, time.time() - t)

DATA = tempfile.mkdtemp(prefix="help-video-")
lib = Library(DATA, {"HELP_PUBLIC": "on", "HELP_OAAP_DOCS": "off", "HELP_SEED_FILE": os.path.join(DATA, "nein")})
lib.save_source({"id": "buch", "kind": "written", "title": "Buch", "enabled": True, "reach": "public", "role_filter": False, "priority": 40,
                 "defaults": {"product": "buch", "lang": "de", "audience": []}}, True)
written.Store(DATA, "buch").replace({"mit.md": f"# Mit Video\n\nText davor.\n\n![Einführung in die datengetriebene Fertigung](https://youtu.be/{ID})\n\nText danach.\n".encode(),
                                     "ohne.md": b"# Ohne Video\n\nText\n"}, "test")
lib.rebuild()
app.LIB = lib
srv = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 0), app.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def get(path):
    q = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}{path}", headers={} if path.startswith("/public") else {"X-OAAP-Roles": "user"})
    with urllib.request.urlopen(q, timeout=10) as r:
        return r.read().decode(), r.headers


for base in ("", "/public"):
    b, hd = get(base + "/doc/buch/mit")
    ok(f"{base or 'angemeldet'}: Seite mit Video", render.VIDEO_MARK in b and f'src="{base}/video.js"' in b and "Text danach" in b, b[-900:])
    csp = hd.get_all("Content-Security-Policy")
    ok(f"{base or 'angemeldet'}: genau eine Regel, nur YouTube ohne Cookies", len(csp) == 1 and csp[0] == app.CSP + "; frame-src https://www.youtube-nocookie.com", csp)
    b, hd = get(base + "/doc/buch/ohne")
    ok(f"{base or 'angemeldet'}: Seite ohne Video bleibt streng", hd["Content-Security-Policy"] == app.CSP and "video.js" not in b)
    b, hd = get(base + "/video.js")
    ok(f"{base or 'angemeldet'}: Skript kommt vom eigenen Ursprung", hd["Content-Type"].startswith("text/javascript") and "youtube-nocookie.com/embed/" in b)
ok("jede Adresse im Skript führt zu YouTube ohne Cookies", set(re.findall(r"https://[a-z.-]+", app.VIDEO_JS)) == {"https://www.youtube-nocookie.com"})
print(f"\n{'ALLE PRUEFUNGEN BESTANDEN' if not fails else str(fails) + ' FEHLGESCHLAGEN'}")
if len(sys.argv) > 1:
    threading.Event().wait()
sys.exit(1 if fails else 0)
