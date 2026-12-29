#!/usr/bin/env python3
"""Mit Modell, im gebauten Image:  docker run --rm --network none -v <Ordner mit *.webm und soll.json>:/ton -v $PWD/test_echt.py:/srv/test_echt.py <image> python3 test_echt.py
soll.json: {"name": "was gesagt wird"}; die Aufnahmen heißen <name>-*.webm. Leeres Soll: Es darf nichts erkannt werden."""
import glob
import io
import json
import os
import re
import threading
import time

from engine import Bad, Engine

e = Engine("/srv/model")
t = time.time()
e.load()
print(f"geladen in {time.time() - t:.1f} s")
want = json.load(open("/ton/soll.json", encoding="utf-8"))
words = lambda s: re.sub(r"[^\w ]", "", s.lower()).split()       # noqa: E731
right = n = 0
bad = []
for p in sorted(glob.glob("/ton/*.webm")):
    name = os.path.basename(p).split("-")[0]
    text, sound, work = e.hear(open(p, "rb").read(), "de", 20)
    n += 1
    right += words(text) == words(want[name])
    if not want[name] and text:
        bad.append(f"erfunden: {text}")
    if words(text) != words(want[name]):
        print(f"  {os.path.basename(p)}: {want[name]!r} → {text!r}")
print(f"{right} von {n} Wort für Wort")
if right < n * 0.6:
    bad.append("zu viele Fehler")
for what, data in (("Unsinn", b"kein Ton" * 50), ("leer", b""), ("abgeschnitten", open(sorted(glob.glob("/ton/*.webm"))[0], "rb").read()[:60])):
    try:
        e.hear(data, "de", 20)
        bad.append("angenommen: " + what)
    except Bad as x:
        print(f"  abgelehnt ({what}): {x}")
import av  # noqa: E402
box = io.BytesIO()
with av.open(box, "w", format="webm") as out:       # 30 Minuten Stille in einer kleinen Datei
    s = out.add_stream("libopus", rate=48000, bit_rate=6000)
    f = av.AudioFrame(format="s16", layout="mono", samples=960)
    f.sample_rate = 48000
    f.planes[0].update(bytes(1920))
    for i in range(90000):
        f.pts = i * 960
        for pkt in s.encode(f):
            out.mux(pkt)
t = time.time()
try:
    e.hear(box.getvalue(), "de", 20)
    bad.append("30 Minuten angenommen")
except Bad as x:
    print(f"  30 Minuten in {len(box.getvalue()) >> 10} KB: {x} nach {time.time() - t:.2f} s")
got = []
few = sorted(glob.glob("/ton/*klar.webm"))[:4]
ts = [threading.Thread(target=lambda p=p: got.append(e.hear(open(p, "rb").read(), "de", 20)[0])) for p in few]
[x.start() for x in ts]
[x.join() for x in ts]
if len(got) != len(few) or e.waiting:
    bad.append("gleichzeitig ging nicht")
print("alles richtig" if not bad else "FEHLER: " + "; ".join(bad))
raise SystemExit(bool(bad))
