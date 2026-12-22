"""Die Quellenliste von help (RFC-0156 §2, §3): was es gibt und wer es sieht.

Drei Quellen sind fest: die Plattform-Doku (`oaap-docs`), die Doku der Apps
(`apps`) und eigene Notizen (`local`). Dazu bis zu 20 Git-Repositories und bis
zu 10 geschriebene Quellen (§5: REST oder ZIP). Die
Liste steht in /data/sources.json und wird auf der Verwaltungsseite gepflegt.

Eine feste Quelle steht erst in der Datei, wenn jemand sie dort gespeichert
hat; bis dahin folgt sie der Konfiguration der Instanz (HELP_PUBLIC,
HELP_OAAP_DOCS). Ist die Datei unlesbar, ist KEINE Quelle öffentlich: ein
Schaden an der Datei macht den Leserkreis nie größer.
"""
import copy
import json
import os
import re
import threading
from urllib.parse import urlparse

import sources as src
from index import OPERATOR_ROLES

PLATFORM, APPS, NOTES = "oaap-docs", "apps", "local"
FIXED = (PLATFORM, APPS, NOTES)
# Hilfsprodukte, die den festen Quellen gehören (library.OAAP_PRODUCTS).
FIXED_PRODUCTS = ("oaap", "oaap-cli", "notizen")
RESERVED = FIXED + ("platform", "notes", "neu", "neu-geschrieben")
KIND_OF = {PLATFORM: "platform", APPS: "apps", NOTES: "notes"}
TITLES = {PLATFORM: "OAAP-Plattform-Doku", APPS: "Doku der installierten Apps", NOTES: "Eigene Notizen"}
PRIORITIES = {PLATFORM: 50, APPS: 70, NOTES: 90}
REACHES = ("signed-in", "public")
# Rollen, die ein Administrator als Voreinstellung ankreuzen kann. `public`
# fehlt mit Absicht: dafür gibt es Reichweite und Rollenfilter.
AUDIENCE = ("user", "keyuser", "support", "admin", "tenant_admin", "server_admin")
OWN = ("git", "written")             # was ein Administrator anlegt und entfernt
MAX_GIT = 20
MAX_WRITTEN = 10
MAX_LINKS = 8
# Unter der Plattform-Doku (50): eine neue Quelle überdeckt nie von selbst.
GIT_PRIORITY = 40
ID = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
# Der Name eines Abos im Portal (identity: API_LABEL_RE).
WRITER = re.compile(r"^[a-z0-9][a-z0-9-]{1,30}$")
PRODUCT = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
DEST = re.compile(r"^OAAP_DESTINATION_([A-Z0-9_]+)_URL$")
PATH = re.compile(r"^/[A-Za-z0-9._~/@+%-]{1,300}$")
LANG = re.compile(r"^([a-z]{2}(-[A-Z]{2})?)?$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

Refused = src.Refused


def destinations(env):
    """{name: Adresse} der zugeordneten Destinationen für Git-Quellen."""
    out = {}
    for k, v in sorted(env.items()):
        m = DEST.match(k)
        if m and m.group(1) != "DOCS_ORIGIN" and (v or "").strip():
            out[m.group(1).lower().replace("_", "-")] = v.strip()
    return out


def web_address(url):
    """Eine https-Adresse ohne Leerzeichen, Steuerzeichen und Anmeldedaten."""
    if not isinstance(url, str) or len(url) > 500 or re.search(r"[\s\x00-\x1f\x7f\"'<>\\]", url):
        return False
    try:
        u = urlparse(url)
        return u.scheme == "https" and bool(u.hostname) and "@" not in u.netloc
    except ValueError:
        return False


def _int(v, lo, hi, what):
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        n = None
    if n is None or not lo <= n <= hi:
        raise Refused(f"{what}: eine Zahl von {lo} bis {hi}.")
    return n


def _flag(v, what):
    if not isinstance(v, bool):
        raise Refused(f"{what}: true oder false.")
    return v


def check(entry):
    """Der geprüfte Eintrag, nur mit bekannten Feldern -- oder Refused."""
    if not isinstance(entry, dict):
        raise Refused("Eine Quelle ist ein Objekt.")
    sid = entry.get("id")
    fixed = sid in FIXED
    if not fixed and (not isinstance(sid, str) or not ID.match(sid) or sid in RESERVED):
        raise Refused("Kennung: 2 bis 31 Zeichen, Kleinbuchstaben, Ziffern, Bindestrich, "
                      "beginnt mit einem Buchstaben; oaap-docs, apps und local sind vergeben.")
    if entry.get("reach") not in REACHES:
        raise Refused("Reichweite: signed-in oder public.")
    kind = KIND_OF.get(sid) or entry.get("kind") or "git"
    if not fixed and kind not in OWN:
        raise Refused("Art der Quelle: git oder written.")
    out = {"id": sid, "kind": kind,
           "title": TITLES.get(sid) or str(entry.get("title") or "").strip()[:60],
           "enabled": _flag(entry.get("enabled"), "enabled"), "reach": entry["reach"],
           "role_filter": _flag(entry.get("role_filter"), "role_filter"),
           "priority": _int(entry.get("priority"), 1, 100, "Priorität")}
    if fixed:
        return out
    if not out["title"]:
        raise Refused("Der Name der Quelle fehlt.")
    d, g = entry.get("defaults") or {}, entry.get("git") or {}
    if not isinstance(d, dict) or not isinstance(g, dict):
        raise Refused("defaults und git sind Objekte.")
    product = str(d.get("product") or sid).strip()
    if not PRODUCT.match(product) or product in FIXED_PRODUCTS:
        raise Refused("Hilfsprodukt: Kleinbuchstaben, Ziffern, Bindestrich; "
                      "oaap, oaap-cli und notizen sind vergeben.")
    lang = str(d.get("lang") or "").strip()
    if not LANG.match(lang):
        raise Refused("Sprache: zum Beispiel de oder en.")
    aud = d.get("audience") or []
    if not isinstance(aud, list) or any(a not in AUDIENCE for a in aud):
        raise Refused("Leserkreis: nur " + ", ".join(AUDIENCE) + ".")
    out["defaults"] = {"product": product, "lang": lang, "audience": [a for a in AUDIENCE if a in aud]}
    out["writer"] = str(entry.get("writer") or "").strip()
    if out["writer"] and not WRITER.match(out["writer"]):
        raise Refused("Abo: der Name, den es im Portal hat (Kleinbuchstaben, Ziffern, Bindestrich).")
    if kind == "written":
        return out
    dest = str(g.get("destination") or "").strip()
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,62}$", dest):
        raise Refused("Die Destination fehlt.")
    path = str(g.get("archive_path") or "").strip()
    if not PATH.match(path) or ".." in path.split("/") or "//" in path or "%2e" in path.lower():
        raise Refused("Pfad des Archivs: beginnt mit /, zum Beispiel /archive/main.tar.gz.")
    folder = str(g.get("folder") or "").strip().strip("/")
    if folder and (len(folder) > 200 or "\\" in folder
                   or any(p in ("", ".", "..") for p in folder.split("/"))):
        raise Refused("Ordner: ein Pfad im Repository wie docs/, ohne '..'.")
    web = str(g.get("web_template") or "").strip()
    if web and (web.count("{path}") != 1 or not web_address(web.replace("{path}", "x"))
                or web.index("{path}") < len("https://") + 1
                or "/" not in web[len("https://"):web.index("{path}")]):
        raise Refused("Vorlage für Links zum Original: eine https-Adresse mit {path} im Pfad.")
    out["git"] = {"destination": dest, "archive_path": path, "folder": folder + "/" if folder else "",
                  "every_hours": _int(g.get("every_hours", 6), 1, 168, "Abstand der Abrufe in Stunden"),
                  "web_template": web}
    return out


def check_link(link):
    """Ein Link der Fußzeile: https-Adresse oder `quelle:id` in dieser Hilfe."""
    label = str((link or {}).get("label") or "").strip()[:60]
    target = str((link or {}).get("target") or "").strip()
    if not label or not target:
        raise Refused("Jeder Link der Fußzeile braucht Text und Ziel.")
    if not web_address(target) and not re.match(r"^[a-z][a-z0-9-]{1,30}:[^\s:\"'<>\\]{1,300}$", target):
        raise Refused(f"Ziel von „{label}“: eine https-Adresse oder ein Dokument dieser Hilfe "
                      "als quelle:id.")
    if re.match(r"^(https?|javascript|data|file|ftp|mailto|tel):", target, re.I) and not web_address(target):
        raise Refused(f"Ziel von „{label}“: nur https-Adressen.")
    return {"label": label, "target": target}


class SourceList:
    """Die Liste im Speicher und in der Datei; ein Prozess, eine Sperre."""

    def __init__(self, data_dir, env):
        self.path = os.path.join(data_dir, "sources.json")
        self._env = env          # eine Funktion: die Umgebung der Instanz
        self.lock = threading.RLock()
        self.error = ""
        self._saved, self._links = {}, []
        self._load()

    @property
    def env(self):
        return self._env()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                doc = json.load(f)
            if not isinstance(doc, dict) or doc.get("v") != 1:
                raise ValueError("unbekannte Form")
            saved = [check(e) for e in doc.get("sources") or []]
            links = [check_link(x) for x in doc.get("footer") or []]
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, AttributeError, Refused) as e:
            self.error = f"sources.json ist nicht lesbar ({e}); keine Quelle ist öffentlich"
            return
        self._saved = {e["id"]: e for e in saved}
        self._links = links[:MAX_LINKS]

    def _fixed(self, sid):
        """Die feste Quelle, solange niemand sie gespeichert hat (§3 „Moving“)."""
        on = lambda k, d: (self.env.get(k) or d).strip().lower()  # noqa: E731
        platform = sid == PLATFORM
        public = platform and not self.error and on("HELP_PUBLIC", "off") == "on"
        return {"id": sid, "kind": KIND_OF[sid], "title": TITLES[sid],
                "enabled": not platform or on("HELP_OAAP_DOCS", "on") != "off",
                "reach": "public" if public else "signed-in", "role_filter": not public,
                "priority": PRIORITIES[sid]}

    def all(self):
        """Jede Quelle: die festen zuerst, dann die eigenen nach Namen."""
        with self.lock:
            own = sorted((e for e in self._saved.values() if e["kind"] in OWN),
                         key=lambda e: (e["title"].lower(), e["id"]))
            return copy.deepcopy([self._saved.get(s) or self._fixed(s) for s in FIXED] + own)

    def get(self, sid):
        return next((e for e in self.all() if e["id"] == sid), None)

    def is_saved(self, sid):
        with self.lock:
            return sid in self._saved

    def links(self):
        with self.lock:
            return copy.deepcopy(self._links)

    def with_entry(self, entry, new=False):
        """(geprüfter Eintrag, die ganze Liste, wie sie damit wäre)."""
        entry = check(entry)
        old = self.get(entry["id"])
        exists = old is not None
        rest = [e for e in self.all() if e["id"] != entry["id"]]
        if new and exists:
            raise Refused(f"Die Kennung {entry['id']} gibt es schon.")
        if not new and not exists:
            raise Refused("Diese Quelle gibt es nicht.")
        if old and old["kind"] != entry["kind"]:
            raise Refused("Die Art einer Quelle lässt sich nicht ändern.")
        if entry["kind"] in OWN:
            own = [e for e in rest if e["kind"] in OWN]
            most = {"git": MAX_GIT, "written": MAX_WRITTEN}[entry["kind"]]
            if sum(1 for e in own if e["kind"] == entry["kind"]) >= most:
                raise Refused(f"Höchstens {most} " + ("Git-Quellen." if entry["kind"] == "git" else
                                                      "geschriebene Quellen."))
            taken = next((e for e in own if entry["writer"] and e["writer"] == entry["writer"]), None)
            if taken:            # ein Schlüssel, eine Quelle (D5)
                raise Refused(f"Das Abo {entry['writer']} schreibt schon in „{taken['title']}“. "
                              "Ein Abo gehört zu genau einer Quelle.")
            if any(e["defaults"]["product"] == entry["defaults"]["product"] for e in own):
                raise Refused(f"Das Hilfsprodukt {entry['defaults']['product']} gehört schon einer "
                              "anderen Quelle.")
        return entry, rest + [entry]

    def _write(self, saved, links):
        if self.error and os.path.exists(self.path):
            os.replace(self.path, self.path + ".unlesbar")
        tmp = self.path + ".new"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            json.dump({"v": 1, "sources": list(saved.values()), "footer": links}, f,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
        self._saved, self._links = saved, links

    def _frozen(self):
        """Nach einem Schaden schreibt das erste Speichern die sichere Fassung fest:
        sonst wäre mit dem Fehler auch der Schutz weg."""
        return {e["id"]: e for e in self.all()} if self.error else dict(self._saved)

    def _commit(self, saved, links):
        self._write(saved, links)
        self.error = ""

    def save(self, entry, new=False):
        with self.lock:
            entry, _all = self.with_entry(entry, new)
            saved = self._frozen()
            saved[entry["id"]] = entry
            self._commit(saved, self._links)
            return entry

    def remove(self, sid):
        with self.lock:
            e = self.get(sid)
            if not e or e["kind"] not in OWN:
                raise Refused("Diese Quelle gibt es nicht." if not e else
                              "Eine feste Quelle lässt sich nur ausschalten.")
            saved = self._frozen()
            saved.pop(sid, None)
            self._commit(saved, self._links)

    def save_links(self, links):
        links = [check_link(x) for x in links]
        if len(links) > MAX_LINKS:
            raise Refused(f"Höchstens {MAX_LINKS} Links.")
        with self.lock:
            self._commit(self._frozen(), links)


def default_audience(entry):
    return list((entry.get("defaults") or {}).get("audience") or OPERATOR_ROLES)


# --- help.yaml im Repository ------------------------------------------------

def help_yaml(text, kinds):
    """(Angaben, Hinweis) aus `help.yaml`: title, color, lang, entry, audience,
    readers, kinds EINES Eintrags von `docs:` (RFC-0094 §2), als kleine
    YAML-Teilmenge. Reichweite, Rollenfilter, Priorität und Hilfsprodukt
    stehen nie im Inhalt; wer sie hier schreibt, bewirkt nichts."""
    def scalar(v):
        v = v.strip()
        if v[:1] in "\"'" and v[:1] and len(v) > 1 and v[-1] == v[0]:
            return v[1:-1]
        return v.split(" #", 1)[0].strip() if v[:1] not in "\"'#" else ("" if v[:1] == "#" else v)

    out, items, in_kinds, seen, col = {"kinds": {}}, 0, False, False, None
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent, body = len(line) - len(line.lstrip()), line.strip()
        if indent == 0 and not body.startswith("- "):
            seen = body == "docs:"
            continue
        if not seen:
            continue
        if body.startswith("- "):
            items += 1
            if items > 1:
                return {"kinds": {}}, "help.yaml hat mehr als einen Eintrag unter docs: und zählt nicht"
            body, indent, in_kinds = body[2:].strip(), indent + 2, False
            col = indent
        if ":" not in body or col is None:
            continue
        key, val = body.split(":", 1) if not body[:1] in "\"'" else (body.rsplit(":", 1))
        key = scalar(key)
        if in_kinds and indent > col:
            if scalar(val) in kinds:
                out["kinds"][key] = scalar(val)
            continue
        in_kinds = False
        if indent != col:
            continue
        if key == "kinds":
            in_kinds = True
        elif key in ("title", "color", "lang", "entry"):
            out[key] = scalar(val)[:200]
        elif key in ("audience", "readers"):
            v = val.split(" #", 1)[0].strip()
            if v.startswith("[") and v.endswith("]"):
                out[key] = [scalar(x) for x in v[1:-1].split(",") if x.strip()]
    if not items:
        return {"kinds": {}}, "help.yaml hat keinen Eintrag unter docs: und zählt nicht"
    if not COLOR.match(out.get("color", "")):
        out.pop("color", None)
    if not LANG.match(out.get("lang", "")):
        out.pop("lang", None)
    return out, ""
