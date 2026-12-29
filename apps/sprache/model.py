#!/usr/bin/env python3
"""Holt das Sprachmodell beim Bau, in fester Fassung und mit Prüfsumme. Zur Laufzeit lädt die App nichts nach."""
import hashlib
import os
import sys
import urllib.request

BASE = "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/"
# Große Dateien nennt die Quelle mit SHA-256, kleine mit der Kennung von git (SHA-1 über Länge und Inhalt).
FILES = {"model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
         "config.json": "e5047537059bd8f182d9ca64c470201585015187",
         "tokenizer.json": "7818adb6de9fa3064d3ff81226fdd675be1f6344",
         "vocabulary.txt": "c9074644d9d1205686f16d411564729461324b75"}


def fetch(folder):
    os.makedirs(folder, exist_ok=True)
    for name, want in FILES.items():
        path = os.path.join(folder, name)
        with urllib.request.urlopen(BASE + name, timeout=60) as r, open(path, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        size = os.path.getsize(path)
        h = hashlib.sha256() if len(want) == 64 else hashlib.sha1(f"blob {size}\0".encode())
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
        if h.hexdigest() != want:
            sys.exit(f"{name}: Prüfsumme stimmt nicht. Nichts wird eingebaut.")
        print(f"{name}: {size} Bytes, geprüft", flush=True)


if __name__ == "__main__":
    fetch(sys.argv[1])
