#!/usr/bin/env python3
"""lib/safeyaml: liest wie yaml.safe_load, nur ohne die Bombe (CS 1369).

Prüft auch, dass jede Kopie der Quelle gleicht und dass keine App und kein
Dienst der Plattform daneben noch `yaml.safe_load` benutzt.
Aufruf: python3 lib/test_safeyaml.py
"""
import glob
import io
import os
import re
import sys
import time

import yaml

LIB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(LIB)
REF = os.path.join(os.path.dirname(ROOT), "oaap-reference", "platform")
sys.path.insert(0, LIB)
import safeyaml  # noqa: E402

fails = 0


def ok(name, cond, info=""):
    global fails
    fails += not cond
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"  {str(info)[:300]}"))


def refused(text):
    t0 = time.monotonic()
    try:
        safeyaml.load(text)
        return False, "gelesen"
    except yaml.YAMLError as e:
        return time.monotonic() - t0 < 1, e
    except Exception as e:  # noqa: BLE001
        return False, repr(e)


def bomb(line, n=30, w=8):
    out = ["a0: &a0 " + ("{x: 1}" if "<<" in line else "[x]")]
    for i in range(1, n + 1):
        out.append(f"a{i}: &a{i} " + line % ", ".join([f"*a{i - 1}"] * w))
    return "\n".join(out) + f"\napp: {{id: probe, name: *a{n}}}\n"


for name, text in {
        "Verweise in Listen": bomb("[%s]"), "Verweise über <<": bomb("{<<: [%s]}"),
        "ein langer Text, oft gezeigt": "a: &a " + "x" * 50000 + "\nb: [" + ", ".join(["*a"] * 200) + "]\n",
        "Verweis auf sich selbst": "a: &a [*a]\n", "tausend Ebenen": "[" * 1000 + "]" * 1000,
        "hunderttausend Ebenen": "[" * 100000, "Striche statt Klammern": "- " * 20000 + "x",
        "Verweise ineinander": bomb("[%s]", 600, 1), "Zahl mit 9000 Ziffern": "a: " + "9" * 9000,
        "99. Monat": "a: 2026-99-01\n", "Python-Objekt": "a: !!python/object/apply:os.system [x]\n",
        "zwei Dokumente": "a: 1\n---\nb: 2\n", "kaputt": "a: [1\nb: 2\n"}.items():
    good, why = refused(text)
    ok(f"abgelehnt: {name}", good, why)

for name, text in {
        "leer": "", "Umlaute und Datum": "name: Grün\nwann: 2026-12-28\nn: [1, 2.5, yes, null]\n",
        "ein Anker, zweimal benutzt": "x: &x {a: 1, b: [1, 2]}\ny: *x\nz: {<<: *x, b: 3}\n"}.items():
    ok(f"wie safe_load: {name}", safeyaml.load(text) == yaml.safe_load(text), safeyaml.load(text))
ok("auch aus Bytes und Dateien", safeyaml.load(b"a: 1") == safeyaml.load(io.StringIO("a: 1")) == {"a": 1})

files = sorted(glob.glob(os.path.join(ROOT, "apps", "*", "oaap-app.yaml")))
diff = []
for f in files:
    raw = open(f, encoding="utf-8").read()
    if safeyaml.load(raw) != yaml.safe_load(raw):
        diff.append(f)
ok(f"alle {len(files)} Manifeste lesen sich wie bisher", files and not diff, diff)

src = open(os.path.join(LIB, "safeyaml", "__init__.py"), encoding="utf-8").read().replace("\r\n", "\n")
copies = glob.glob(os.path.join(ROOT, "apps", "*", "safeyaml", "__init__.py"))
if os.path.isdir(REF):
    copies.append(os.path.join(REF, "services", "safeyaml.py"))
bad = [c for c in copies if not os.path.exists(c)
       or open(c, encoding="utf-8").read().replace("\r\n", "\n") != src]
ok(f"{len(copies)} Kopien gleich der Quelle", copies and not bad, bad)
left = []
for base in [os.path.join(ROOT, "apps")] + ([REF] if os.path.isdir(REF) else []):
    for f in glob.glob(os.path.join(base, "**", "*.py"), recursive=True):
        if os.path.basename(f).startswith("test_") or "safeyaml" in f:
            continue
        for i, z in enumerate(open(f, encoding="utf-8", errors="replace"), 1):
            if re.search(r"\byaml\.(safe_load|load|full_load|unsafe_load)\b", z):
                left.append(f"{os.path.relpath(f, os.path.dirname(ROOT))}:{i}")
ok("niemand liest daneben mit yaml.safe_load", not left, left)
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
