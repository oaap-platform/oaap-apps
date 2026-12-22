"""Aussehen und Auffindbarkeit der öffentlichen Seiten (RFC-0156 §7, §8.1).

Logo, eine Akzentfarbe, „Für Suchmaschinen freigeben“ und was zuletzt von der
Webseite des Mandanten gelesen wurde: Name, Farben und die ADRESSEN ihrer Seiten,
nie deren Text (D8). Alles in /data/appearance.json; ist die Datei unlesbar, gilt
die Voreinstellung, also auch: nicht für Suchmaschinen.

Gelesen wird nur über eine zugeordnete Destination, an der Lesetür des
Webbaukastens (`/info`, `/logo` hinter dem Pfad `/_seite/v1`).
"""
import copy
import datetime
import json
import os
import re
import threading
import urllib.error
import urllib.request

import finding
import source_list as sl
import sources as src

Refused = src.Refused
MAX_LOGO = 512 * 1024
MAX_INFO = 256 * 1024
MAX_PAGES = 60
LOGO_TYPES = ("image/png", "image/jpeg", "image/webp")     # nie SVG: es liegt auf jeder Seite
EMPTY = {"accent": "", "search": False, "logo": "", "site": None, "ai": "yes", "verify_google": "", "verify_bing": ""}
DEFAULT_ACCENT = "#2b5f8a"
LIGHT_BG, DARK_BG = "#fbfbfa", "#161615"


# --- Farbe ------------------------------------------------------------------

def _rgb(c):
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def _lum(rgb):
    v = [x / 255 for x in rgb]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast(a, b):
    hi, lo = sorted((_lum(_rgb(a)), _lum(_rgb(b))), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def fit(color, background):
    """Die Farbe, so weit abgedunkelt oder aufgehellt, dass Text in ihr auf
    diesem Hintergrund lesbar ist (4,5 : 1)."""
    to = 0 if _lum(_rgb(background)) > 0.5 else 255
    base = _rgb(color)
    for step in range(0, 21):
        c = "#%02x%02x%02x" % tuple(round(x + (to - x) * step / 20) for x in base)
        if contrast(c, background) >= 4.5:
            return c
    return c


def css(accent):
    if not accent:
        return ""
    return (f":root{{--acc:{fit(accent, LIGHT_BG)}}}"
            f"@media (prefers-color-scheme:dark){{:root{{--acc:{fit(accent, DARK_BG)}}}}}")


# --- die Lesetür der Webseite -------------------------------------------------

def _get(base, path, limit, timeout=10):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    req = urllib.request.Request(base.rstrip("/") + path, headers={"User-Agent": "oaap-help"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise Refused("Die Webseite hat noch nichts veröffentlicht, oder hinter dieser Destination liegt keine Lesetür "
                      "des Webbaukastens (ab 0.13.0)." if e.code == 404 else
                      f"Die Webseite antwortet nicht wie erwartet (HTTP {e.code}).")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise Refused(f"Die Webseite ist nicht erreichbar ({getattr(e, 'reason', e)}).")
    if len(data) > limit:
        raise Refused("Die Webseite schickt mehr, als die Lesetür haben darf.")
    return data


def read_site(base):
    """Was die Lesetür sagt, geprüft: {name, url, primary, logo, test, pages}."""
    try:
        d = json.loads(_get(base, "/info", MAX_INFO).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        d = None
    if not isinstance(d, dict) or d.get("v") != 1 or not isinstance(d.get("pages"), list):
        raise Refused("Hinter dieser Destination liegt keine Lesetür des Webbaukastens.")
    url = str(d.get("url") or "").rstrip("/")
    if not sl.web_address(url):
        raise Refused("Die Webseite kennt ihre eigene https-Adresse nicht; ohne sie gibt es keine Links.")
    pages = []
    for x in d["pages"][:MAX_PAGES]:
        t, u = (str(x.get(k) or "").strip() for k in ("title", "url")) if isinstance(x, dict) else ("", "")
        # Nur Seiten dieser Webseite: die Tür gibt Adressen weiter, keine fremden.
        if t and sl.web_address(u) and u.startswith(url + "/"):
            pages.append({"title": t[:60], "url": u, "legal": x.get("legal") is True})
    color = str(d.get("primary") or "")
    return {"name": str(d.get("name") or "")[:60], "url": url, "pages": pages, "logo": d.get("logo") is True,
            "test": d.get("test") is True, "primary": color if sl.COLOR.match(color) else ""}


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Appearance:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "appearance.json")
        self.logo_path = os.path.join(data_dir, "logo.bin")
        self.lock = threading.RLock()
        self._now = dict(EMPTY)
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get("v") == 1:
                site = d.get("site")
                self._now = {"accent": d.get("accent") if sl.COLOR.match(str(d.get("accent"))) else "",
                             "search": d.get("search") is True,
                             "logo": d.get("logo") if d.get("logo") in LOGO_TYPES else "",
                             "site": site if isinstance(site, dict) and isinstance(site.get("pages"), list)
                             and isinstance(site.get("url"), str) else None,
                             "ai": d.get("ai") if d.get("ai") in dict(finding.AI) else "yes",
                             **{k: d[k] if finding.VERIFY.fullmatch(str(d.get(k) or "")) else "" for k, _n in finding.METAS}}
        except (OSError, ValueError):
            pass

    def get(self):
        with self.lock:
            return copy.deepcopy(self._now)

    def save(self, **change):
        with self.lock:
            new = dict(self._now, **change)
            if new["accent"] and not sl.COLOR.match(new["accent"]):
                raise Refused("Akzentfarbe: sechs Stellen wie #2b5f8a.")
            tmp = self.path + ".new"
            with open(tmp, "w", encoding="utf-8", newline="") as f:
                json.dump(dict(new, v=1), f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            self._now = new

    # --- Logo
    def set_logo(self, raw):
        if len(raw) > MAX_LOGO:
            raise Refused(f"Das Logo ist größer als {MAX_LOGO // 1024} KB.")
        kind = src.image_type(raw)
        if kind not in LOGO_TYPES:
            raise Refused("Logo: nur PNG, JPEG oder WebP.")
        with self.lock:
            with open(self.logo_path + ".new", "wb") as f:
                f.write(raw)
            os.replace(self.logo_path + ".new", self.logo_path)
            self.save(logo=kind)

    def drop_logo(self):
        self.save(logo="")

    def logo(self):
        """(Typ, Bytes) oder None."""
        kind = self.get()["logo"]
        try:
            with open(self.logo_path, "rb") as f:
                return (kind, f.read()) if kind else None
        except OSError:
            return None

    # --- die Webseite
    def look_at_site(self, name, env):
        """Liest die Lesetür hinter der Destination `name` (ohne etwas zu ändern)."""
        base = sl.destinations(env).get(name)
        if not base:
            raise Refused("Diese Destination ist der Hilfe nicht zugeordnet.")
        return dict(read_site(base), destination=name, at=now(), error="")

    def recheck(self, env):
        """Fragt die gemerkte Webseite noch einmal, damit tote Links auffallen."""
        site = self.get()["site"]
        if not site:
            return
        try:
            site = self.look_at_site(site["destination"], env)
        except Refused as e:
            site.update(error=str(e), checked=now())
        with self.lock:
            if (self._now["site"] or {}).get("destination") == site["destination"]:
                self.save(site=site)

    def recheck_due(self, env, hours=1):
        """Aus der Abrufschleife: höchstens einmal je Stunde."""
        site = self.get()["site"]
        if site and max(site.get("at") or "", site.get("checked") or "") < (
                datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ"):
            self.recheck(env)

    def take(self, site, env, with_logo, with_color):
        if with_logo and site["logo"]:
            self.set_logo(_get(sl.destinations(env).get(site["destination"], ""), "/logo", MAX_LOGO))
        self.save(site=site, **({"accent": site["primary"]} if with_color and site["primary"] else {}))

    def dead(self, links):
        """Die Ziele der Fußzeile, die die Webseite nicht mehr nennt (§8.1)."""
        site = self.get()["site"]
        if not site or site.get("error"):
            return set()
        have = {x["url"] for x in site["pages"]}
        return {x["target"] for x in links if x["target"].startswith(site["url"] + "/") and x["target"] not in have}


def merge(links, site, picked):
    """Die Fußzeile mit den gewählten Seiten der Webseite. Ein Link, der schon da
    ist, behält seinen Platz; einer dieser Webseite, der nicht mehr gewählt ist,
    fällt weg; alles andere bleibt, wie es ist."""
    want = [x for x in site["pages"] if x["url"] in picked]
    out, used = [], set()
    for link in links:
        if not link["target"].startswith(site["url"] + "/"):
            out.append(link)
            continue
        hit = next((x for x in want if x["url"] == link["target"] and x["url"] not in used), None) or next(
            (x for x in want if x["title"].lower() == link["label"].lower() and x["url"] not in used), None)
        if hit:
            used.add(hit["url"])
            # gleiche Adresse: der Text, den jemand hier gewählt hat, bleibt
            out.append(link if hit["url"] == link["target"] else {"label": hit["title"], "target": hit["url"]})
    return out + [{"label": x["title"], "target": x["url"]} for x in want if x["url"] not in used]
