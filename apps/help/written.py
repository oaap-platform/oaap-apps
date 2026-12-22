"""Geschriebene Quellen (RFC-0156 §5): die Ablage und ihre letzten zehn Stände.

    /data/written/<quelle>/states.json     die Stände: je einer Pfad → Prüfsumme
    /data/written/<quelle>/blobs/<sha256>  die Inhalte, jeder nur einmal

Ein Stand wird nie geändert, nur abgelöst; der letzte antwortet. Erst liegen die
Inhalte da, dann tritt states.json an die Stelle der alten: ein Abbruch
mittendrin lässt den alten Stand unversehrt. Ein Paket wird ganz angenommen
oder ganz abgelehnt.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import threading
import unicodedata
import zipfile
import zlib

import sources as src

Refused = src.Refused
MAX_STATES = 10
MAX_BYTES = 50 * 1024 * 1024            # ein Stand, ausgepackt
MAX_KEPT = 200 * 1024 * 1024            # alle Stände einer Quelle zusammen
MAX_FILES = 5000
MAX_DIRECTORY = 5 * 1024 * 1024         # das Inhaltsverzeichnis eines ZIP
# Einzelne Seiten desselben Schreibers innerhalb dieser Zeit sind EIN Stand: sonst
# verdrängte eine Pipeline mit fünfzig Seiten alle älteren.
SAME_RUN = 600
IMAGE_ENDINGS = (".png", ".jpg", ".jpeg", ".webp", ".svg")
IGNORED = {".DS_Store", "Thumbs.db", "desktop.ini"} | src.SKIP_FILES
SEGMENT = re.compile(r"^[\w][\w .,()+-]*$")


class Conflict(Exception):
    """If-Match / If-None-Match passt nicht (412)."""


class Missing(Exception):
    """Diese Seite gibt es nicht (404)."""


def _utc():
    return datetime.datetime.now(datetime.timezone.utc)


def page_path(path):
    """Der geprüfte Pfad einer Seite oder eines Bildes."""
    p = unicodedata.normalize("NFC", path or "")
    segs = p.split("/")
    if not p or len(p) > 200 or len(segs) > 10 or any(
            not SEGMENT.match(s) or s != s.strip() or s.endswith(".") for s in segs):
        raise Refused(f"Pfad {path[:80]!r}: Ordner und Name aus Buchstaben, Ziffern, Leerzeichen und "
                      "_ - . , ( ) +, höchstens 200 Zeichen, ohne '..'.")
    if segs[-1] in IGNORED:
        raise Refused(f"{segs[-1]} ist keine Hilfeseite.")
    if p != "help.yaml" and not p.endswith(".md") and not p.lower().endswith(IMAGE_ENDINGS):
        raise Refused(f"{p}: nur Markdown (.md), Bilder (.png, .jpg, .jpeg, .webp, .svg) und help.yaml.")
    return p


def content(path, raw):
    """Prüft den Inhalt: Text ist UTF-8, ein Bild ist eines (nicht nur dem Namen nach)."""
    if path.lower().endswith(IMAGE_ENDINGS):
        if len(raw) > src.MAX_IMAGE:
            raise Refused(f"{path}: ein Bild darf höchstens {src.MAX_IMAGE // (1024 * 1024)} MB groß sein.")
        if not src.image_type(raw):
            raise Refused(f"{path}: das ist kein PNG, JPEG, WebP oder SVG.")
        return raw
    if len(raw) > src.MAX_DOC:
        raise Refused(f"{path}: eine Seite darf höchstens {src.MAX_DOC // (1024 * 1024)} MB groß sein.")
    try:
        if "\x00" in raw.decode("utf-8"):
            raise Refused(f"{path}: enthält Nullzeichen.")
    except UnicodeDecodeError:
        raise Refused(f"{path}: kein UTF-8.")
    return raw


def read_zip(file, strip=False):
    """({Pfad: Bytes}, übergangene Namen) eines Pakets -- oder Refused.

    Die Größe zählt beim Auspacken; dem Verzeichnis des ZIP wird nichts geglaubt.
    `strip`: den obersten Ordner weglassen, wenn alles in genau einem liegt."""
    file.seek(0, 2)
    size = file.tell()
    file.seek(max(0, size - 65557))
    tail = file.read()
    i = tail.rfind(b"PK\x05\x06")
    if i < 0 or len(tail) - i < 22:
        raise Refused("Das ist keine ZIP-Datei.")
    count, directory = struct.unpack("<HI", tail[i + 10:i + 16])
    if count > MAX_FILES + 1000 or directory > MAX_DIRECTORY:
        raise Refused(f"Mehr als {MAX_FILES} Einträge im Paket.")
    out, ignored, total = {}, [], 0
    try:
        with zipfile.ZipFile(file) as z:
            infos = [x for x in z.infolist() if not x.filename.endswith("/")]
            if len(infos) > MAX_FILES:
                raise Refused(f"Mehr als {MAX_FILES} Einträge im Paket.")
            for x in z.infolist():
                n = x.orig_filename if hasattr(x, "orig_filename") else x.filename
                if n.startswith("/") or "\\" in n or "\x00" in n or re.match(r"^[A-Za-z]:", n) \
                        or ".." in n.split("/"):
                    raise Refused(f"Unerlaubter Pfad im Paket: {n[:80]!r}.")
                mode = x.external_attr >> 16
                if mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise Refused(f"Link oder Gerät statt Datei: {n[:80]!r}.")
                if x.flag_bits & 0x1:
                    raise Refused(f"Verschlüsselter Eintrag: {n[:80]!r}.")
            junk = lambda n: n.startswith("__MACOSX/") or n.rsplit("/", 1)[-1] in IGNORED  # noqa: E731
            tops = {x.filename.split("/", 1)[0] for x in infos if not junk(x.filename)}
            cut = len(next(iter(tops))) + 1 if strip and len(tops) == 1 and all(
                "/" in x.filename for x in infos if not junk(x.filename)) else 0
            for x in infos:
                if junk(x.filename):
                    ignored.append(x.filename)
                    continue
                path = page_path(x.filename[cut:])
                if path in out:
                    raise Refused(f"{path} kommt zweimal vor.")
                limit = src.MAX_IMAGE if path.lower().endswith(IMAGE_ENDINGS) else src.MAX_DOC
                with z.open(x) as f:
                    raw = f.read(limit + 1)
                total += len(raw)
                if total > MAX_BYTES:
                    raise Refused(f"Ausgepackt größer als {MAX_BYTES // (1024 * 1024)} MB.")
                out[path] = content(path, raw)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, NotImplementedError, RuntimeError,
            ValueError, struct.error) as e:
        raise Refused(f"Das Paket lässt sich nicht lesen ({type(e).__name__}).")
    if not any(p.endswith(".md") for p in out):
        raise Refused("Das Paket enthält keine einzige Markdown-Seite (.md).")
    return out, ignored


class Store:
    """Die Ablage EINER geschriebenen Quelle."""
    locks, guard = {}, threading.Lock()

    def __init__(self, data_dir, sid):
        self.sid = sid
        self.dir = os.path.join(data_dir, "written", sid)
        self.file = os.path.join(self.dir, "states.json")
        with Store.guard:
            self.lock = Store.locks.setdefault(self.dir, threading.RLock())

    # --- lesen
    def states(self):
        """Die Stände, ältester zuerst: {n, at, by, what, pages: {Pfad: [sha, Größe]}}."""
        try:
            with open(self.file, encoding="utf-8") as f:
                return json.load(f)["states"]
        except FileNotFoundError:
            return []

    def current(self):
        s = self.states()
        return s[-1] if s else {"n": 0, "at": "", "by": "", "what": "", "pages": {}}

    def _blob(self, sha):
        return os.path.join(self.dir, "blobs", sha)

    def _read(self, sha):
        with open(self._blob(sha), "rb") as f:
            return f.read()

    def files(self, wanted=None, state=None):
        """{Pfad: Bytes} des Stands, optional nur die genannten."""
        with self.lock:              # sonst räumt ein Schreiber den Inhalt gerade weg
            pages = (state or self.current())["pages"]
            return {p: self._read(v[0]) for p, v in pages.items() if wanted is None or p in wanted}

    def page(self, path):
        """(Bytes, Prüfsumme) einer Seite."""
        with self.lock:
            v = self.current()["pages"].get(unicodedata.normalize("NFC", path))
            if not v:
                raise Missing()
            return self._read(v[0]), v[0]

    # --- schreiben
    def _put_state(self, pages, new, by, what, merge=False):
        """Hängt einen Stand an. `new`: {sha: Bytes}, was dazu noch nicht liegt."""
        if len(pages) > MAX_FILES:
            raise Refused(f"Mehr als {MAX_FILES} Seiten und Bilder in dieser Quelle.")
        if sum(v[1] for v in pages.values()) > MAX_BYTES:
            raise Refused(f"Diese Quelle wäre größer als {MAX_BYTES // (1024 * 1024)} MB.")
        states = self.states()
        os.makedirs(os.path.join(self.dir, "blobs"), exist_ok=True)
        for sha, raw in new.items():
            if not os.path.exists(self._blob(sha)):
                with open(self._blob(sha) + ".new", "wb") as f:
                    f.write(raw)
                os.replace(self._blob(sha) + ".new", self._blob(sha))
        last = states[-1] if states else None
        rec = {"n": (last["n"] if last else 0) + 1, "at": _utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
               "by": by, "what": what, "pages": pages}
        if merge and last and last["what"] == what and last["by"] == by and self._fresh(last):
            rec.update(since=last.get("since") or last["at"])
            states[-1] = rec
        else:
            states.append(rec)
        states = states[-MAX_STATES:]
        while len(states) > 1 and self._size(states) > MAX_KEPT:
            states.pop(0)
        tmp = self.file + ".new"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            json.dump({"v": 1, "states": states}, f, ensure_ascii=False)
        os.replace(tmp, self.file)
        keep = {v[0] for s in states for v in s["pages"].values()}
        for name in os.listdir(os.path.join(self.dir, "blobs")):
            if name not in keep:
                os.remove(self._blob(name))
        return rec

    @staticmethod
    def _size(states):
        return sum({v[0]: v[1] for s in states for v in s["pages"].values()}.values())

    @staticmethod
    def _fresh(state):
        start = datetime.datetime.strptime(state.get("since") or state["at"], "%Y-%m-%dT%H:%M:%SZ")
        return 0 <= (_utc().replace(tzinfo=None) - start).total_seconds() < SAME_RUN

    @staticmethod
    def _guard(old, match, none_match):
        """If-Match: genau diese Fassung (oder * = irgendeine). If-None-Match: * = nur anlegen."""
        tags = lambda h: [t.strip().removeprefix("W/").strip('"') for t in h.split(",")]  # noqa: E731
        if match is not None and not (old and ("*" in tags(match) or old[0] in tags(match))):
            raise Conflict()
        if none_match is not None and old and ("*" in tags(none_match) or old[0] in tags(none_match)):
            raise Conflict()

    def put(self, path, raw, by, match=None, none_match=None):
        """(neu?, Prüfsumme, Stand). Derselbe Inhalt noch einmal macht keinen Stand."""
        path = page_path(path)
        content(path, raw)
        sha = src.sha256(raw)
        with self.lock:
            cur = self.current()
            old = cur["pages"].get(path)
            self._guard(old, match, none_match)
            if old and old[0] == sha:
                return False, sha, cur["n"]
            pages = dict(cur["pages"])
            pages[path] = [sha, len(raw)]
            return not old, sha, self._put_state(pages, {sha: raw}, by, "Seiten", merge=True)["n"]

    def delete(self, path, by, match=None):
        path = unicodedata.normalize("NFC", path)
        with self.lock:
            cur = self.current()
            old = cur["pages"].get(path)
            if not old:
                raise Missing()
            self._guard(old, match, None)
            pages = {p: v for p, v in cur["pages"].items() if p != path}
            return self._put_state(pages, {}, by, "Seiten", merge=True)["n"]

    def diff(self, pages):
        """Was sich gegenüber dem jetzigen Stand ändert; `pages`: {Pfad: [sha, Größe]}."""
        cur = self.current()["pages"]
        return {"added": sorted(set(pages) - set(cur)), "removed": sorted(set(cur) - set(pages)),
                "changed": sorted(p for p in pages if p in cur and pages[p][0] != cur[p][0]),
                "unchanged": sum(1 for p in pages if p in cur and pages[p][0] == cur[p][0])}

    @staticmethod
    def listing(files):
        return {p: [src.sha256(raw), len(raw)] for p, raw in files.items()}

    def replace(self, files, by, what="Paket", base=None):
        """Ersetzt die ganze Quelle. `base`: der Stand, den der Mensch in der
        Vorschau sah; hat inzwischen jemand geschrieben, gilt sie nicht mehr."""
        pages = self.listing(files)
        with self.lock:
            cur = self.current()
            if base is not None and cur["n"] != base:
                raise Conflict()
            d = self.diff(pages)
            if not (d["added"] or d["changed"] or d["removed"]):
                return d, cur["n"]
            return d, self._put_state(pages, {pages[p][0]: raw for p, raw in files.items()}, by, what)["n"]

    def restore(self, n, by, base):
        """Ein alter Stand als NEUER: das Zurück lässt sich selbst zurücknehmen."""
        with self.lock:
            old = next((s for s in self.states() if s["n"] == n), None)
            if not old:
                raise Refused("Diesen Stand gibt es nicht mehr.")
            if self.current()["n"] != base:
                raise Conflict()
            return self._put_state(dict(old["pages"]), {}, by, f"Zurück zu Stand {n}")["n"]

    # --- Vorschau eines Uploads
    @property
    def pending(self):
        return os.path.join(self.dir, "vorschau.zip")

    def keep_pending(self, path):
        """Legt das geprüfte Paket bis zur Bestätigung hin -> seine Prüfsumme."""
        os.makedirs(self.dir, exist_ok=True)
        shutil.copyfile(path, self.pending)
        return digest_of(self.pending)

    def drop_pending(self):
        try:
            os.remove(self.pending)
        except FileNotFoundError:
            pass

    def forget(self):
        """Löscht die Ablage mit allen Ständen. Endgültig."""
        with self.lock:
            shutil.rmtree(self.dir, ignore_errors=True)


def digest_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stored(data_dir):
    """Die Kennungen aller Ablagen, auch der entfernter Quellen."""
    root = os.path.join(data_dir, "written")
    return sorted(d for d in (os.listdir(root) if os.path.isdir(root) else [])
                  if os.path.exists(os.path.join(root, d, "states.json")))
