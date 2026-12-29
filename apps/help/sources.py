"""Die Quellen von help (RFC-0078 §3, Stufe 1: `archive` und `local`).

`archive`: ein tar.gz eines Repository-Stands, geholt über die Destination
`docs-origin` -- die Adresse steht in der Destination, nicht hier (§7).
GitHub (codeload) und Forgejo liefern beide eines; der erste Ordner im
Archiv (`oaap-docs-main/`) wird abgeschnitten, gleich wie er heißt.

`local`: Markdown-Dateien, die ein admin auf der Seite ablegt
(/data/local); höhere Priorität, damit ein Betreiber einen Plattformtext
auf seinem Knoten berichtigen kann (§3).

Ein Archiv wird ganz angenommen oder ganz abgelehnt (§3.1): ein Pfad mit
`..`, ein absoluter Pfad, ein Link, zu groß, zu viele Dateien, abgeschnitten
-- dann bleibt der alte Index, und der Fehler steht am Abruf.
"""
import gzip
import hashlib
import io
import os
import re
import tarfile
import zlib
import urllib.error
import urllib.request

MAX_BYTES = 50 * 1024 * 1024
MAX_FILES = 5000
MAX_DOC = 2 * 1024 * 1024
# RFC-0156 §4: ausgepackt je Archiv (gezählt beim Lesen), und alle Archive zusammen.
MAX_UNPACKED = 500 * 1024 * 1024
MAX_HEADERS = 16 * 1024 * 1024     # alle Köpfe eines Archivs zusammen; tarfile hält sie im Speicher
MAX_ALL = 200 * 1024 * 1024
MAX_IMAGE = 5 * 1024 * 1024
MAX_IMAGES = 100 * 1024 * 1024
SKIP_FILES = {"AGENTS.md", "CLAUDE.md"}
LOCAL_NAME = re.compile(r"^[a-z0-9][a-z0-9/_.-]{0,150}\.md$")


class Refused(Exception):
    """Das Archiv wird nicht angenommen; der Text sagt warum."""


def destination_url(env=os.environ):
    return (env.get("OAAP_DESTINATION_DOCS_ORIGIN_URL") or "").strip()


def fetch(base, path, max_bytes=MAX_BYTES, timeout=60, missing=None):
    """Die Bytes des Archivs, nur über die Destination. Eine Weiterleitung
    wird NICHT verfolgt: sie führte an der Destination vorbei, und ein
    geschlossener Abfluss (RFC-0068) ließe sie ohnehin nicht durch."""
    if not base:
        raise Refused(missing or "Keine Destination docs-origin zugeordnet (Portal: Seite der Instanz, "
                      "Reiter Netz & Adressen, Destinationen, „Zuordnen“; Kommandozeile: "
                      "oaap destination bind <instanz> <destination> --as docs-origin).")
    url = base.rstrip("/") + "/" + path.lstrip("/")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "oaap-help"})
    try:
        with opener.open(req, timeout=timeout) as r:
            buf = io.BytesIO()
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                buf.write(chunk)
                if buf.tell() > max_bytes:
                    raise Refused(f"Archiv größer als {max_bytes // (1024 * 1024)} MB.")
            return buf.getvalue()
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise Refused(f"Das Ziel leitet weiter ({e.code} → {e.headers.get('Location', '?')}); "
                          "die Destination muss direkt auf das Archiv zeigen.")
        raise Refused(f"Abruf scheiterte: HTTP {e.code}.")
    except (urllib.error.URLError, OSError) as e:
        raise Refused(f"Abruf scheiterte: {getattr(e, 'reason', e)}.")


class _Stream:
    """Das ausgepackte Archiv. Beim Aufzählen liest tarfile nur Köpfe, und einen langen Namen oder PAX-Kopf in einem
    Stück, so groß er sich nennt. Darum steht hier VOR dem Lesen, wie viel noch erlaubt ist (CS 1408)."""

    def __init__(self, raw):
        self.raw, self.left = raw, MAX_HEADERS
        self.seek, self.tell = raw.seek, raw.tell

    def read(self, n=-1):
        if self.left is not None:
            if n < 0 or n > self.left:
                raise Refused("Die Köpfe im Archiv sind zu groß.")
            self.left -= n
        return self.raw.read(n)


def _members(data, max_files, max_unpacked):
    """(tar, Einträge). Zählt beim Lesen und hört an der Grenze auf: ein kleines
    Archiv, das sich riesig auspackt, kostet nicht erst alles."""
    try:
        stream = _Stream(gzip.GzipFile(fileobj=io.BytesIO(data)))
        tf = tarfile.open(fileobj=stream, mode="r:")
        members, total = [], 0
        for m in tf:
            if m.size < 0:
                raise Refused("Ein Eintrag im Archiv nennt eine negative Größe.")
            members.append(m)
            total += m.size
            if len(members) > max_files:
                raise Refused(f"Mehr als {max_files} Einträge im Archiv.")
            if total > max_unpacked:
                raise Refused(f"Ausgepackt größer als {max_unpacked // (1024 * 1024)} MB.")
        stream.left = None              # ab hier werden Inhalte gelesen, jeder mit eigener Grenze
    except (tarfile.TarError, EOFError, OSError, ValueError, zlib.error, RecursionError) as e:
        raise Refused(f"Kein lesbares tar.gz ({type(e).__name__}: {e}).")
    return tf, members


def _inside(name, folder):
    """Der Pfad ohne den ersten Ordner des Archivs und ohne `folder`; None, wenn
    die Datei nicht darunter liegt."""
    parts = name.split("/", 1)
    if len(parts) < 2 or not parts[1].startswith(folder):
        return None
    return parts[1][len(folder):] or None


def read_archive(data, max_files=MAX_FILES, folder="", max_unpacked=MAX_UNPACKED):
    """[(Pfad, Text)] der Markdown-Dateien, ohne den ersten Ordner (und ohne
    `folder`, wenn eine Quelle nur einen Teil des Repositorys nimmt). Jede
    Unregelmäßigkeit lehnt das GANZE Archiv ab."""
    tf, members = _members(data, max_files, max_unpacked)
    out = []
    for m in members:
        name = m.name
        if name.startswith("/") or "\\" in name or ".." in name.split("/"):
            raise Refused(f"Unerlaubter Pfad im Archiv: {name!r}.")
        if m.issym() or m.islnk() or m.isdev() or m.isfifo():
            if name.endswith(".md"):
                raise Refused(f"Link oder Gerät statt Datei: {name!r}.")
            continue
        if not m.isfile() or not name.endswith(".md"):
            continue
        # Arbeitsanweisungen für Agenten im Repository sind keine Hilfe.
        if name.rsplit("/", 1)[-1] in SKIP_FILES:
            continue
        rel = _inside(name, folder)
        if not rel:
            continue
        if m.size > MAX_DOC:
            raise Refused(f"Dokument größer als {MAX_DOC // (1024 * 1024)} MB: {name!r}.")
        try:
            raw = tf.extractfile(m).read()
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            raise Refused(f"Archiv abgeschnitten oder beschädigt bei {name!r} ({e}).")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise Refused(f"Kein UTF-8: {name!r}.")
        out.append((rel, text))
    if not out:
        raise Refused("Das Archiv enthält kein einziges Markdown-Dokument"
                      + (f" im Ordner {folder}" if folder else "") + ".")
    return out


def read_files(data, wanted, folder="", max_size=MAX_IMAGE):
    """{Pfad: Bytes} einzelner Dateien des Archivs (Bilder, help.yaml). Was fehlt,
    ein Link ist oder zu groß, fehlt in der Antwort."""
    if not wanted:
        return {}
    tf, members = _members(data, MAX_FILES, MAX_UNPACKED)
    out, total = {}, 0
    for m in members:
        rel = _inside(m.name, folder)
        if rel in wanted and rel not in out and m.isfile() and m.size <= max_size:
            total += m.size
            if total > MAX_IMAGES:
                break
            try:
                out[rel] = tf.extractfile(m).read()
            except (tarfile.TarError, EOFError, OSError, zlib.error):
                continue
    return out


def read_below(root, wanted, max_size=MAX_IMAGE):
    """Dasselbe aus einem Ordner: kein Link auf dem Weg, nichts außerhalb."""
    out, total, base = {}, 0, os.path.realpath(root)
    for rel in sorted(wanted):
        p = os.path.join(base, *rel.split("/"))
        if os.path.realpath(p) != p or not os.path.isfile(p) or os.path.getsize(p) > max_size:
            continue
        total += os.path.getsize(p)
        if total > MAX_IMAGES:
            break
        with open(p, "rb") as f:
            out[rel] = f.read()
    return out


def image_type(raw):
    """Der Bildtyp aus dem INHALT (RFC-0156 §6), nie aus der Endung; '' = kein Bild."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    try:
        text = raw[:65536].decode("utf-8-sig", "strict" if len(raw) <= 65536 else "ignore")
    except UnicodeDecodeError:
        return ""
    text = re.sub(r"^\s*(<\?xml[^>]*\?>|<!--.*?-->|<!DOCTYPE\s+svg[^>\[]*>|\s+)*", "", text, flags=re.S | re.I)
    return "image/svg+xml" if re.match(r"<svg[\s>]", text) else ""


# --- geholte Stände der Git-Quellen -----------------------------------------

def git_archive(data_dir, sid):
    return os.path.join(data_dir, "git", sid + ".tar.gz")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --- local ----------------------------------------------------------------

def local_dir(data_dir):
    return os.path.join(data_dir, "local")


def read_local(data_dir):
    root = local_dir(data_dir)
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith("."))
        for f in sorted(files):
            if not f.endswith(".md"):
                continue
            p = os.path.join(d, f)
            if os.path.islink(p):
                continue
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            with open(p, encoding="utf-8", errors="replace") as fh:
                out.append((rel, fh.read()))
    return out


def save_local(data_dir, name, text):
    """Legt eine lokale Datei ab; der Name ist ein Pfad aus a-z0-9/_.-."""
    name = (name or "").strip().lower()
    if not name.endswith(".md"):
        name += ".md"
    if not LOCAL_NAME.match(name) or ".." in name.split("/") or "//" in name:
        raise Refused("Dateiname: a-z, 0-9, / _ . -, endet auf .md.")
    if len(text.encode("utf-8")) > MAX_DOC:
        raise Refused("Dokument zu groß.")
    p = os.path.join(local_dir(data_dir), *name.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace("\r\n", "\n"))
    return name


def delete_local(data_dir, name):
    name = (name or "").strip().lower()
    if not LOCAL_NAME.match(name) or ".." in name.split("/"):
        raise Refused("Unbekannte Datei.")
    p = os.path.join(local_dir(data_dir), *name.split("/"))
    if not os.path.isfile(p):
        raise Refused("Unbekannte Datei.")
    os.remove(p)
