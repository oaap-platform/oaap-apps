"""Der Baustein „Hilfeartikel“ (RFC-0156 §8.2): Artikel der App Hilfe auf der Seite.

Gefragt wird nur die ÖFFENTLICHE Tür einer zugeordneten Hilfe (`/public/api/v1`,
innerhalb des Mandanten `app:<instanz>`): ein interner Text kann so nicht auf die
Seite geraten. Geholt wird bei der Auswahl und beim Veröffentlichen; der Text samt
Bildern steht danach als `doc` im Baustein, und die Seite braucht die Hilfe nicht.

  nicht erreichbar  → der zuletzt geholte Text bleibt (gelb)
  gibt es nicht (mehr) öffentlich → rot, und das Veröffentlichen fragt: weglassen
                      oder abbrechen. Nie noch einmal aus der Kopie.
"""
import copy
import hashlib
import json
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode

from . import model, office

TIMEOUT = 8
MAX_JSON = 2 * 1024 * 1024
MAX_TEXT = 200_000            # Zeichen je Artikel
MAX_IMAGES = 30
MAX_IMAGE = 4 * 1024 * 1024
MAX_LIST = 100
WEB = re.compile(r"^https?://[^\s\"'<>\\]+$", re.I)


class Gone(Exception):
    """Die Hilfe antwortet, und den Artikel gibt es ohne Anmeldung nicht (mehr)."""


class Down(Exception):
    """Die Hilfe antwortet nicht, oder nicht wie eine Hilfe."""


class NeedsDecision(model.OpError):
    """Veröffentlichen fragt: diese Bausteine weglassen oder abbrechen (§8.2)."""

    def __init__(self, asks):
        self.asks = asks
        names = ", ".join(f"„{a['title']}“ (Seite {a['page']})" for a in asks)
        super().__init__("Nicht veröffentlicht: " + names + (" ist" if len(asks) == 1 else " sind")
                         + " in der Hilfe nicht mehr öffentlich. Im Editor beim Veröffentlichen entscheiden, ob die "
                           "Seite ohne diesen Baustein erscheint, oder einen anderen Artikel wählen.")


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def dims(data):
    """(Breite, Höhe) aus PNG, JPEG oder WebP; (0, 0), wenn sie sich nicht lesen lassen."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:3] == b"\xff\xd8\xff":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    return 0, 0
                kind = data[i + 1]
                if kind == 0xFF:
                    i += 1
                    continue
                if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            if data[12:16] == b"VP8X":
                return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
            if data[12:16] == b"VP8L":
                b = int.from_bytes(data[21:25], "little")
                return (b & 0x3FFF) + 1, (b >> 14 & 0x3FFF) + 1
            if data[12:16] == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
    except (struct.error, IndexError):
        pass
    return 0, 0


def blocks_of(site):
    return [(p, b) for p in site.get("pages") or [] for b in p["blocks"] if b.get("type") == "help"]


def key_of(source):
    return "|".join((source["help"], source["mode"], source.get("ref") or source.get("product") or "", source.get("section") or ""))


def name_of(b):
    s = b.get("source") or {}
    return b.get("title") or (b.get("doc") or {}).get("title") or s.get("title") or s.get("ref") or s.get("product") or "?"


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:24]


class Help:
    def __init__(self, data_dir, keep_image, env=None):
        """keep_image(bytes) legt ein Bild ab und nennt {src, w, h} -- oder None (kein Bild)."""
        self.path = os.path.join(data_dir, "help-gone.json")
        self.keep_image, self.env = keep_image, env
        self.lock = threading.RLock()
        self._seen, self._down, self._helps = {}, {}, {"at": 0, "v": {}}
        try:
            with open(self.path, encoding="utf-8") as f:
                g = json.load(f)
            self.gone = {str(k): str(v) for k, v in g.items()}
        except (OSError, ValueError, AttributeError):
            self.gone = {}

    # ------------------------------------------------------------- fragen
    def _get(self, name, path, limit=MAX_JSON):
        base = office.destinations(self.env).get(name)
        if not base:
            raise Down(f"Die Destination „{office.label(name)}“ ist dieser Instanz nicht zugeordnet.")
        req = urllib.request.Request(base.rstrip("/") + path, headers={"User-Agent": "oaap-webbau"})
        try:
            with urllib.request.build_opener(_Stay).open(req, timeout=TIMEOUT) as r:
                data = r.read(limit + 1)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (404, 410):
                raise Gone()
            raise Down("Die Hilfe ist nicht erreichbar." if e.code in (502, 503, 504) else
                       f"Die Hilfe antwortet nicht wie erwartet (HTTP {e.code}).")
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Down(f"Die Hilfe ist nicht erreichbar ({type(e).__name__}).")
        if len(data) > limit:
            raise Down("Die Antwort der Hilfe ist zu groß.")
        return data

    def _json(self, name, path):
        try:
            d = json.loads(self._get(name, path))
        except ValueError:
            d = None
        if not isinstance(d, dict):
            raise Down("Hinter dieser Destination antwortet keine Hilfe.")
        return d

    def helps(self, max_age=120):
        """[Name] der zugeordneten Destinationen, hinter denen eine öffentliche Hilfe antwortet."""
        names = sorted(office.destinations(self.env))
        with self.lock:
            c = self._helps
            if time.time() - c["at"] < max_age and set(c["v"]) == set(names):
                return [n for n in names if c["v"][n]]

        def one(n):
            try:
                d = self._json(n, "/status")
                return isinstance(d.get("documents"), int) and "public_path" in d
            except (Gone, Down):
                return False
        with ThreadPoolExecutor(max_workers=6) as pool:
            v = dict(zip(names, pool.map(one, names)))
        with self.lock:
            self._helps = {"at": time.time(), "v": v}
        return [n for n in names if v[n]]

    # -------------------------------------------------------- ein Artikel
    def _ask(self, source):
        """Der jetzige Inhalt ohne Bilder: (doc, {Ziel: Pfad der Bilder}). Gone, Down."""
        name = source["help"]
        if source["mode"] == "list":
            tree = self._json(name, "/topics?" + urlencode({"product": source["product"]}))
            items = [{"title": str(d.get("title") or "")[:200], "link": str(d.get("link") or "")}
                     for sid, docs in sorted(tree.items()) if isinstance(docs, list) for d in docs if isinstance(d, dict)]
            items = sorted((x for x in items if x["title"]), key=lambda x: x["title"].lower())[:MAX_LIST]
            if not items:
                raise Gone()
            for x in items:
                x["link"] = x["link"] if WEB.match(x["link"]) else ""
            return {"kind": "list", "title": source.get("title") or source["product"], "items": items,
                    "sha": digest(items)}, {}
        q = "?" + urlencode({"section": source["section"]}) if source.get("section") else ""
        d = self._json(name, "/docs/" + quote(source["ref"], safe=":/") + q)
        text = d.get("markdown")
        if not isinstance(text, str) or not isinstance(d.get("title"), str):
            raise Down("Hinter dieser Destination antwortet keine Hilfe.")
        if len(text) > MAX_TEXT:
            raise Down(f"Der Artikel ist länger als {MAX_TEXT // 1000} 000 Zeichen – bitte einen Abschnitt wählen.")
        media = d.get("media") if isinstance(d.get("media"), dict) else {}
        media = {str(k): str(v) for k, v in media.items()}
        title = str(d.get("section") or d["title"])[:200]
        link = str(d.get("link") or "")
        base = link.split("/doc/", 1)[0] if WEB.match(link) and "/doc/" in link else ""
        lang = str(d.get("lang") or "")
        return {"kind": "article", "title": title, "markdown": text, "source": str(d.get("source") or ""),
                "path": str(d.get("path") or ""), "base": base,
                "findable": d.get("findable") is True,      # steht dort für Suchmaschinen frei
                "lang": lang if re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", lang) else "",
                "sha": digest(title, text, media)}, media

    def _current(self, source, max_age):
        """Wie _ask, kurz gemerkt. Eine Hilfe, die gerade schwieg, wird nicht für
        jeden Baustein neu gefragt."""
        key, now = key_of(source), time.time()
        with self.lock:
            hit = self._seen.get(key)
            down = self._down.get(source["help"])
        if hit and now - hit[0] < max_age:
            if isinstance(hit[1], Exception):
                raise hit[1]
            return hit[1]
        if down and now - down[0] < max(max_age, 5):
            raise down[1]
        try:
            v = self._ask(source)
            self._mark(key, False)
        except Gone as e:
            v = e
            self._mark(key, True)
        except Down as e:
            with self.lock:
                self._down[source["help"]] = (time.time(), e)
            raise
        with self.lock:
            self._down.pop(source["help"], None)
            if len(self._seen) > 500:
                self._seen.clear()
            self._seen[key] = (time.time(), v)
        if isinstance(v, Exception):
            raise v
        return v

    def _mark(self, key, gone):
        """Merkt sich, was zurückgezogen wurde: ist die Hilfe danach nicht erreichbar,
        darf die alte Kopie (etwa aus einer früheren Fassung) nicht wieder erscheinen."""
        with self.lock:
            if gone == (key in self.gone):
                return
            if gone:
                self.gone[key] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            else:
                self.gone.pop(key)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.gone, f, ensure_ascii=False)
            os.replace(tmp, self.path)

    def fetch(self, source, max_age=0):
        """Der Artikel samt Bildern, wie er in den Baustein kommt. Gone, Down."""
        found, media = self._current(source, max_age)
        doc = dict(found, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        if doc["kind"] == "article":
            images = {}
            for target, ref in list(media.items())[:MAX_IMAGES]:
                try:
                    img = self.keep_image(self._get(source["help"], "/media/" + ref, MAX_IMAGE))
                except Gone:
                    img = None
                if img:
                    images[target] = img
            doc.update(images=images, skipped=len(media) - len(images))
        return doc

    # ------------------------------------------------------------ Zustand
    def state(self, b, max_age=60):
        """(Zustand, Satz): none, ok, changed, down, gone."""
        source = b.get("source")
        if not source:
            return "none", ""
        try:
            now, _media = self._current(source, max_age)
        except Gone:
            return "gone", ""
        except Down as e:
            return ("gone", "") if key_of(source) in self.gone else ("down", str(e))
        old = b.get("doc") or {}
        return ("ok" if old.get("sha") == now["sha"] else "changed"), ""

    def states(self, site, max_age=60):
        return {b["id"]: self.state(b, max_age) for _p, b in blocks_of(site)}

    def doubled(self, site, max_age=60):
        """Bausteine mit einem ganzen Artikel, den Suchmaschinen auch in der Hilfe finden."""
        out = set()
        for _p, b in blocks_of(site):
            s = b.get("source") or {}
            if s.get("mode") != "article" or s.get("section") or not b.get("doc"):
                continue
            try:
                found = self._current(s, max_age)[0]
            except (Gone, Down):
                continue
            if found.get("findable"):
                out.add(b["id"])
        return out

    def fill(self, b):
        """Nach der Auswahl im Editor: gleich holen."""
        if not b.get("source"):
            b["doc"] = None
            return
        try:
            b["doc"] = self.fetch(b["source"])
        except Gone:
            raise model.OpError("Diesen Artikel gibt es in der Hilfe nicht ohne Anmeldung.")
        except Down as e:
            raise model.OpError(str(e))

    def freeze(self, site, leave_out=()):
        """Beim Veröffentlichen: jeden Artikel neu holen. Gibt eine Kopie zurück oder
        fragt (NeedsDecision). `leave_out` gilt nur für Bausteine, die wirklich fehlen."""
        s, asks = copy.deepcopy(site), []
        for p, b in blocks_of(s):
            if not b.get("source"):
                b["doc"] = None
                continue
            try:
                b["doc"] = self.fetch(b["source"])
                continue
            except Down:
                if key_of(b["source"]) not in self.gone:
                    continue                  # der zuletzt geholte Text bleibt
            except Gone:
                pass
            if b["id"] not in leave_out and b.get("doc"):
                asks.append({"id": b["id"], "page": p["title"], "title": name_of(b)})
            b["doc"] = None
        if asks:
            raise NeedsDecision(asks)
        return s

    def withdrawn(self, site):
        """Namen der Artikel dieser Fassung, die es öffentlich nicht mehr gibt (Übernehmen
        auf Produktiv schickt eine fertige Fassung und holt nichts neu)."""
        return [name_of(b) for _p, b in blocks_of(site) if b.get("doc") and self.state(b, 0)[0] == "gone"]

    # ------------------------------------------------------- für den Editor
    def pick(self, name, q="", product=""):
        """Was die Auswahl zeigt: {helps, products, hits}."""
        helps = self.helps()
        out = {"helps": [{"name": n, "label": office.label(n)} for n in helps], "products": [], "hits": [], "help": "",
               "bound": len(office.destinations(self.env))}
        name = name if name in helps else (helps[0] if helps else "")
        if not name:
            return out
        out["help"] = name
        try:
            out["products"] = [{"product": str(x.get("product")), "title": str(x.get("title") or x.get("product")),
                                "documents": x.get("documents")}
                               for x in self._json(name, "/products").get("products") or []]
            if q.strip():
                args = {"q": q.strip()[:200], "limit": "20"}
                if product:
                    args["product"] = product
                for h in self._json(name, "/search?" + urlencode(args)).get("hits") or []:
                    out["hits"].append({"ref": f"{h['source']}:{h['id']}", "title": str(h.get("title") or h["id"]),
                                        "section": str(h.get("section") or ""), "anchor": str(h.get("anchor") or "")})
            elif product:
                for sid, docs in self._json(name, "/topics?" + urlencode({"product": product})).items():
                    out["hits"] += [{"ref": f"{sid}:{d['id']}", "title": str(d.get("title") or d["id"]), "section": "",
                                     "anchor": ""} for d in docs]
                out["hits"].sort(key=lambda x: x["title"].lower())
        except (Down, KeyError, TypeError, AttributeError) as e:
            raise model.OpError(str(e) if isinstance(e, Down) else "Hinter dieser Destination antwortet keine Hilfe.")
        except Gone:
            raise model.OpError("Die Hilfe hat den öffentlichen Pfad nicht (mehr) an.")
        return out

    def outline(self, name, ref):
        """Titel und Abschnitte eines Artikels, für die Wahl eines Abschnitts."""
        try:
            d = self._json(name, "/docs/" + quote(str(ref), safe=":/"))
        except Gone:
            raise model.OpError("Diesen Artikel gibt es in der Hilfe nicht ohne Anmeldung.")
        except Down as e:
            raise model.OpError(str(e))
        return {"title": str(d.get("title") or ref), "sections": [
            {"anchor": str(x.get("anchor")), "heading": str(x.get("heading"))}
            for x in d.get("sections") or [] if isinstance(x, dict) and x.get("anchor")]}
