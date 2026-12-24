"""Asset-Typ oaap-content: ein Inhaltspaket (RFC-0161 Stufe 3, oaap.apps.runtime 2.55.2).

Ein ZIP mit `oaap-content.json` und `content/<name>.json`: Flows, Prozesse, Vorlagen, die
keine App mitbringt. Geprüft wird die Form. Was in einem Inhalt steht, beurteilt der Knoten
beim Hochladen und die App, die ihn annimmt; eine unbekannte Art ist kein Grund zur Ablehnung.
"""
import functools
import json
import re
import zipfile
import zlib

import secretguard
import zipinfo

FILE = "oaap-content.json"
PACKAGE = "oaap.content-package/1"
CONTENT = "oaap.content/1"
MAX_BYTES = 4 * 1024 * 1024
MAX_CONTENT = 1024 * 1024
MAX_CONTENTS = 20
ALLOWED = (FILE, "README.md", "LICENSE")
MEMBER = re.compile(r"^content/[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.json$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$")
CONTENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
TYPE_RE = re.compile(r"^[a-z][a-z0-9-]{1,60}$")
VERSION_RE = re.compile(r"^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(-[0-9A-Za-z.]{1,20})?$")


class ContentError(Exception):
    pass


def _json(z, info, limit):
    with z.open(info) as f:
        data = f.read(limit + 1)
    name = secretguard._safe_name(info.filename)
    if len(data) > limit:
        raise ContentError(f"{name} ist größer als {limit // 1024} KB.")
    try:
        doc = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ContentError(f"{name} ist kein JSON in UTF-8.")
    if not isinstance(doc, dict):
        raise ContentError(f"{name} ist kein JSON-Objekt.")
    return doc


def read(path):
    """-> {"id", "version", "title", "summary", "contents": [{"type", "id", "version", "title", "summary"}]};
    ContentError bei einer falschen Form, secretguard.Leak bei einem Geheimnis."""
    with open(path, "rb") as f:
        if len(f.read(MAX_BYTES + 1)) > MAX_BYTES:
            raise ContentError(f"Ein Inhaltspaket darf höchstens {MAX_BYTES // (1024 * 1024)} MB groß sein.")
    try:
        with zipfile.ZipFile(path) as z:
            return _read(z)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError, zlib.error):
        raise ContentError("Das ZIP-Archiv ist nicht lesbar.")


def _read(z):
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_CONTENTS + len(ALLOWED):
        raise ContentError(f"Ein Inhaltspaket hat höchstens {MAX_CONTENTS} Inhalte.")
    if zipinfo._unsafe(infos) or any(i.flag_bits & 1 for i in infos):
        raise ContentError("Das Archiv enthält verschlüsselte Dateien, Verknüpfungen oder Pfade nach außen.")
    names = [i.filename for i in infos]
    top = names[0].split("/", 1)[0] + "/" if names else ""
    root = top if FILE not in names and all(n.startswith(top) for n in names) else ""
    parts = {}
    for i in infos:
        n = i.filename[len(root):]
        if n in parts or not (n in ALLOWED or MEMBER.match(n)):
            raise ContentError(f"„{secretguard._safe_name(n)}“ gehört nicht in ein Inhaltspaket (oder steht zweimal darin): "
                               f"{FILE}, content/<name>.json, README.md, LICENSE.")
        parts[n] = i
    if FILE not in parts:
        raise ContentError(f"Im Archiv fehlt {FILE}.")
    head = _json(z, parts[FILE], 64 * 1024)
    if head.get("package") != PACKAGE:
        raise ContentError(f"Das Feld „package“ muss „{PACKAGE}“ sein.")
    if not ID_RE.match(str(head.get("id") or "")):
        raise ContentError("„id“ fehlt oder ist keine gültige Kennung (Kleinbuchstaben, Ziffern, Bindestrich, 3-30 Zeichen).")
    if not VERSION_RE.match(str(head.get("version") or "")):
        raise ContentError("„version“ fehlt oder ist keine Version wie 1.2.0.")
    title, summary = head.get("title"), head.get("summary", "")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 or not isinstance(summary, str) or len(summary) > 400:
        raise ContentError("„title“ hat 1 bis 120 Zeichen, „summary“ höchstens 400.")
    secretguard.scan_value(head, "Paket")
    out, seen = [], set()
    for n in sorted(x for x in parts if x.startswith("content/")):
        doc = _json(z, parts[n], MAX_CONTENT)
        # gelesen, nicht nur als Rohtext: eine Schreibweise mit \u verbirgt nichts
        secretguard.scan_value(doc, f"Paketdatei „{n}“")
        if doc.get("content") != CONTENT or not TYPE_RE.match(str(doc.get("type") or "")) \
                or not CONTENT_ID.match(str(doc.get("id") or "")) or not VERSION_RE.match(str(doc.get("version") or "")) \
                or not isinstance(doc.get("title"), str) or not doc["title"].strip():
            raise ContentError(f"{n} ist kein Inhalt ({CONTENT} mit type, id, version, title).")
        if doc["id"] in seen:
            raise ContentError(f"Die Kennung {doc['id']} steht zweimal im Paket.")
        seen.add(doc["id"])
        out.append({"type": doc["type"], "id": doc["id"], "version": doc["version"], "title": doc["title"].strip()[:120],
                    "summary": str(doc.get("summary") or "")[:400]})
    if not out:
        raise ContentError("Das Paket enthält keinen Inhalt (content/<name>.json).")
    return {"id": head["id"], "version": head["version"], "title": title.strip(), "summary": summary.strip(), "contents": out}


@functools.lru_cache(maxsize=256)
def contents(path):
    """Die Inhalte eines abgelegten Pakets für die Seite; der Pfad trägt die Prüfsumme."""
    try:
        return tuple(read(path)["contents"])
    except (ContentError, secretguard.Leak, OSError):
        return ()
