#!/usr/bin/env python3
"""Welche Dateien als Aufnahme gelten (0.1.1). Braucht `av` und `numpy`, kein Modell und kein Netz:
docker run --rm --network none -v $PWD:/t:ro <image> python3 /t/test_formate.py"""
import io
import os
import sys
import tempfile
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import av
except ImportError:
    print("SKIP  av fehlt")
    raise SystemExit(2)
import engine  # noqa: E402

bad = 0


def ok(what, right, seen=""):
    global bad
    bad += not right
    print(("  PASS  " if right else "  FAIL  ") + what, "" if right else repr(seen)[:300])


def made(form, codec, **options):
    box = io.BytesIO()
    with av.open(box, "w", format=form, **options) as out:
        s = out.add_stream(codec, rate=48000)
        for i in range(50):
            f = av.AudioFrame(format="s16", layout="mono", samples=960)
            f.sample_rate, f.pts = 48000, i * 960
            f.planes[0].update(bytes(1920))
            for p in s.encode(f):
                out.mux(p)
        for p in s.encode(None):
            out.mux(p)
    return box.getvalue()


def read(data):
    """-> (Werte oder None, Sekunden, Satz)"""
    t = time.monotonic()
    try:
        return len(engine.decode(data, 20)), time.monotonic() - t, ""
    except engine.Bad as e:
        return None, time.monotonic() - t, str(e)


b = io.BytesIO()
with wave.open(b, "wb") as x:
    x.setnchannels(1), x.setsampwidth(2), x.setframerate(16000), x.writeframes(bytes(32000))
WAV = b.getvalue()
for name, data in (("WebM (Chrome, Firefox)", made("webm", "libopus")), ("Ogg (Firefox)", made("ogg", "libopus")),
                   ("MP4 (Safari)", made("mp4", "aac")),
                   ("MP4 in Stücken", made("mp4", "aac", options={"movflags": "frag_keyframe+empty_moov"})), ("WAV", WAV)):
    n, took, why = read(data)
    ok("gelesen: " + name, n and 14000 < n < 19000, (n, why))
os.chdir(tempfile.mkdtemp())
with open("geheim.wav", "wb") as f:
    f.write(WAV)
SDP = b"v=0\no=- 0 0 IN IP4 127.0.0.1\ns=x\nc=IN IP4 127.0.0.1\nt=0 0\nm=audio 5004 RTP/AVP 0\n"
for name, data in (("Verweis auf eine Datei des Containers", b"ffconcat version 1.0\nfile geheim.wav\n"),
                   ("Beschreibung einer Netzverbindung", SDP),
                   ("Abspielliste", b"#EXTM3U\n#EXTINF:1.0,\ngeheim.wav\n#EXT-X-ENDLIST\n"),
                   ("Netzverbindung mit WebM-Anfang", b"\x1aE\xdf\xa3" + SDP), ("... mit Ogg-Anfang", b"OggS" + SDP),
                   ("... mit WAV-Anfang", b"RIFF\0\0\0\0WAVE" + SDP), ("... mit MP4-Anfang", b"\0\0\0\x08ftyp" + SDP),
                   ("Unsinn", b"kein Ton" * 50), ("leer", b"")):
    n, took, why = read(data)
    ok(f"abgelehnt, und gleich: {name}", n is None and took < 2, (n, round(took, 1), why))
if hasattr(engine, "SLOW"):
    engine.SLOW = -1
    n, took, why = read(made("webm", "libopus"))
    ok("Lesen hat eine Zeitgrenze", n is None and "schnell" in why, (n, why))
else:
    ok("Lesen hat eine Zeitgrenze", False)
print("in Ordnung" if not bad else f"{bad} Fehler")
raise SystemExit(bool(bad))
