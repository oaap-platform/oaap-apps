"""PDF → Text, als eigener Prozess (RFC-0116 §12.3): Bytes auf stdin, ein JSON auf stdout.

Die Datei ist fremd. Darum liest sie ein Prozess mit Grenzen für Speicher, Rechenzeit und
Dateien; stirbt er daran, merkt es fetch.read_pdf an der fehlenden Antwort. Nichts über den
Inhalt geht nach stderr.
"""
import io
import json
import logging
import sys
import time

MEMORY = 512 * 1024 * 1024
CPU_SECONDS = 20
PAGE_SECONDS = 12              # danach reicht, was bis hier gelesen ist
MAX_CHARS = 2_000_000


def limits():
    try:
        import resource
    except ImportError:         # Windows: nur für die Tests, dort bleibt die Frist des Aufrufers
        return
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def read(data):
    try:
        import pypdf
    except ImportError:
        return {"error": "missing"}
    logging.disable(logging.CRITICAL)
    if b"%PDF-" not in data[:1024]:
        return {"error": "broken"}
    until = time.monotonic() + PAGE_SECONDS
    out, chars, done = [], 0, 0
    try:
        pdf = pypdf.PdfReader(io.BytesIO(data))
        # Viele PDF sind mit leerem Kennwort nur gegen Ändern geschützt; die darf jeder lesen.
        if pdf.is_encrypted and not pdf.decrypt(""):
            return {"error": "password"}
        pages = len(pdf.pages)
        title = str((pdf.metadata or {}).get("/Title") or "").strip()
    except MemoryError:
        return {"error": "limit"}
    except pypdf.errors.DependencyError:       # AES braucht eine weitere Bibliothek
        return {"error": "password"}
    except Exception:           # noqa: BLE001 -- fremde Datei, jede Art von kaputt
        return {"error": "broken"}
    for n in range(pages):
        if time.monotonic() > until or chars > MAX_CHARS:
            break
        try:
            text = (pdf.pages[n].extract_text() or "").strip()
        except MemoryError:
            break
        except Exception:       # noqa: BLE001 -- eine kaputte Seite nimmt die anderen nicht mit
            text = ""
        done = n + 1
        if text:
            out.append(f"[Seite {done}]\n{text}")
            chars += len(text)
    if not out:
        return {"error": "empty" if done == pages else "limit"}
    return {"text": "\n\n".join(out)[:MAX_CHARS], "title": title, "pages": pages, "read": done}


if __name__ == "__main__":
    limits()
    answer = read(sys.stdin.buffer.read())
    # ASCII-JSON: ein einzelner Ersatzcode aus einer kaputten Schrift bricht die Ausgabe nicht
    sys.stdout.write(json.dumps(answer))
