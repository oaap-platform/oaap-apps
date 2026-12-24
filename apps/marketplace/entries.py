"""Einträge und Urheber (RFC-0077 §16): was eine KI pflegt.

Ein **Eintrag** ist ein Asset vom Typ `entry`. Er gehört einem Urheber, hat
einen Entwurf und veröffentlichte Fassungen. Eine Fassung ist ein Release:
unveränderlich, mit Version, und sie hält Texte, Bilder und Dateien ZUSAMMEN
fest (`release.doc`). Das Schaufenster liest weiter die Spalten des Assets;
`Market.materialise` füllt sie aus der höchsten geltenden Fassung.

Regeln, die hier und nur hier gelten:

- Ein Benutzer gehört zu höchstens einem Urheber und pflegt nur dessen Einträge -- dazu die eigenen,
  wenn der Betreiber Ideen von Angemeldeten annimmt (RFC-0158 §8.1, people.py).
- Eine Kennung beginnt mit der Kennung des Urhebers (`bdt-…`).
- Ein Entwurf ist nirgends öffentlich, auch seine Bilder nicht.
- Ob eine Fassung sofort gilt oder auf die Freigabe des Betreibers wartet,
  steht am Urheber (`may_publish`), nicht in der Anfrage.
- Auch mit diesem Recht wartet eine Fassung mit Befunden (`problems`, §17).
- Zu lang oder zu viel wird abgelehnt, nie still gekürzt.
"""
import json
import re
import time
from urllib.parse import unquote

import access
import db
import formats
import people
import render

ENTRY_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
VENDOR_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,18}[a-z0-9]$")
SHA = re.compile(r"^[0-9a-f]{64}$")
MAX_IMAGES, MAX_FILES, MAX_BLOBS, MAX_TAGS, MAX_LINKS = 20, 10, 100, 20, 10
CAPTION_MAX = 200
MAX_CHAT_IMAGE = 700_000        # Bytes; das MCP-Gateway lässt je Antwort 1 MB durch, Base64 wächst um ein Drittel
DOC = {"texts": {}, "landscapes": [], "categories": [], "tags": [], "links": [], "license": "",
       "icon": "", "images": [], "files": [], "contacts": [], "references": []}
VENDOR_FIELDS = ("texts", "links", "logo")


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def full(doc):
    return dict(json.loads(json.dumps(DOC)), **(doc or {}))


# ------------------------------------------------------------------ Urheber ---
def vendor_row(r):
    r["texts_map"] = db._loads(r.get("texts"), {})
    r["links_list"] = db._loads(r.get("links"), [])
    r["pending_map"] = db._loads(r.get("pending"), {})
    return r


def vendors(M):
    return [vendor_row(r) for r in M._q("SELECT * FROM vendor ORDER BY id")]


def vendor(M, vid):
    r = M._q("SELECT * FROM vendor WHERE id=?", (vid,))
    return vendor_row(r[0]) if r else None


def vendor_name(M, vid, lang="en"):
    v = vendor(M, vid) if vid else None
    return (db.resolve(v["texts_map"], lang).get("title") or vid) if v else ""


def members(M, vid):
    return M._q("SELECT * FROM vendor_member WHERE vendor=? ORDER BY principal", (vid,))


def vendors_of(M, p):
    """Für wen jemand pflegt: der Urheber, für den er arbeitet, und die Person selbst."""
    if p["anon"]:
        return []
    r = M._q("SELECT vendor FROM vendor_member WHERE principal=?", (p["user"],))
    me = people.own(M, p["user"])
    return [vendor(M, x) for x in [r[0]["vendor"] for _ in r[:1]] + [me["id"] for _ in [me] if me]]


def vendor_of(M, p):
    """Der Urheber, für den diese Person oder Maschine arbeitet, sonst sie selbst, sonst None."""
    return next(iter(vendors_of(M, p)), None)


def may_publish(M, p, v):
    """Gilt eine neue Fassung sofort? Bei Personen entscheidet der Schalter, nicht der Urheber."""
    return access.is_admin(p) or (people.mode(M) == "on" if v and v["person"] else bool(v and v["may_publish"]))


def add_vendor(M, vid, texts, by):
    if not VENDOR_ID.match(vid or ""):
        raise db.Refused(400, "Kennung des Urhebers: 2 bis 20 Kleinbuchstaben, Ziffern, Bindestriche.")
    if vendor(M, vid):
        raise db.Refused(409, f"Den Urheber „{vid}“ gibt es schon.")
    for o in vendors(M):
        if vid.startswith(o["id"] + "-") or o["id"].startswith(vid + "-"):
            raise db.Refused(409, f"„{vid}“ und „{o['id']}“ überschneiden sich: Einträge beginnen mit der "
                                  "Kennung des Urhebers, und die muss eindeutig sein.")
    tx = clean_texts({}, texts)
    if not db.resolve(tx, "en").get("title"):
        raise db.Refused(400, "Ein Urheber braucht einen Namen (title) in mindestens einer Sprache.")
    M._x([("INSERT INTO vendor(id, texts, created_at, created_by) VALUES (?,?,?,?)",
           (vid, json.dumps(tx, ensure_ascii=False), time.time(), by))])
    M.event("vendor", vid, principal=by)


def set_vendor_rights(M, vid, may_publish, may_categorize, by, need_image=False, quota_mb=None):
    quota = str(quota_mb if quota_mb not in (None, "") else vendor(M, vid)["quota_mb"]).strip()
    if not quota.isdigit() or not 1 <= int(quota) <= 1024 * 1024:
        raise db.Refused(400, "Speicher: eine Zahl in MB, mindestens 1.")
    M._x([("UPDATE vendor SET may_publish=?, may_categorize=?, need_image=?, quota_mb=? WHERE id=?",
           (int(bool(may_publish)), int(bool(may_categorize)), int(bool(need_image)), int(quota), vid))])
    M.event("vendor-rights", vid, principal=by, detail=f"publish={bool(may_publish)} "
            f"categorize={bool(may_categorize)} need_image={bool(need_image)} quota={quota} MB")


def used_bytes(M, vid):
    """Was die hochgeladenen Dateien dieses Urhebers belegen (gleicher Inhalt zählt einmal)."""
    return M._q("SELECT coalesce(sum(size), 0) AS n FROM (SELECT DISTINCT b.sha256, b.size FROM entry_blob b "
                "JOIN asset a ON a.id=b.asset WHERE a.vendor=?)", (vid,))[0]["n"]


def add_member(M, vid, name, by):
    name = (name or "").strip()
    if vendor(M, vid)["person"]:
        raise db.Refused(409, "Das ist eine Person; ihre Ideen pflegt nur sie selbst.")
    if not name:
        raise db.Refused(400, "Bitte einen Benutzer nennen.")
    old = M._q("SELECT vendor FROM vendor_member WHERE principal=?", (name,))
    if old and old[0]["vendor"] != vid:
        raise db.Refused(409, f"„{name}“ pflegt schon „{old[0]['vendor']}“. Ein Benutzer gehört zu genau "
                              "einem Urheber.")
    M._x([("INSERT OR IGNORE INTO vendor_member(principal, vendor, added_at, added_by) VALUES (?,?,?,?)",
           (name, vid, time.time(), by))])
    M.event("vendor-member", vid, principal=by, detail=name)


def remove_member(M, vid, name, by):
    M._x([("DELETE FROM vendor_member WHERE principal=? AND vendor=?", (name, vid))])
    M.event("vendor-member-remove", vid, principal=by, detail=name)


def delete_vendor(M, vid, by):
    if any(a.get("vendor") == vid for a in M.assets()):
        raise db.Refused(409, "Diesem Urheber gehören noch Assets.")
    M._x([("DELETE FROM vendor_member WHERE vendor=?", (vid,)), ("DELETE FROM vendor WHERE id=?", (vid,))])
    M.event("vendor-remove", vid, principal=by)


def profile(v):
    """Das Profil, wie es nach der Freigabe aussähe (Grundlage der nächsten Änderung)."""
    return dict({"texts": v["texts_map"], "links": v["links_list"], "logo": v.get("logo") or ""},
                **v["pending_map"])


def logos(M, vid):
    """Die Logos eines Urhebers, das geltende und das wartende: Danach räumt auf, wer sie ersetzt."""
    v = vendor(M, vid) or {}
    return {x for x in (v.get("logo"), (v.get("pending_map") or {}).get("logo")) if x}


def save_profile(M, vid, patch, by, direct):
    """Profil ändern. direct=False: wartet auf den Betreiber. -> True, wenn es schon gilt."""
    v = vendor(M, vid)
    if v["person"]:
        raise db.Refused(409, "Dieser Urheber ist eine Person. Er heißt wie ihr Anzeigename im Portal.")
    bad = [k for k in patch if k not in VENDOR_FIELDS]
    if bad:
        raise db.Refused(400, f"„{bad[0]}“ ist kein Feld des Profils (erlaubt: texts, links, logo).")
    new = profile(v)
    if "texts" in patch:
        new["texts"] = clean_texts(new["texts"], patch["texts"])
        if not db.resolve(new["texts"], "en").get("title"):
            raise db.Refused(400, "Ein Urheber braucht einen Namen (title) in mindestens einer Sprache.")
    if "links" in patch:
        new["links"] = clean_links(M, patch["links"])
    if "logo" in patch:
        new["logo"] = patch["logo"]
    if direct:
        apply_profile(M, vid, new, by)
        return True
    now = {"texts": v["texts_map"], "links": v["links_list"], "logo": v.get("logo") or ""}
    pend = "" if same(new, now) else json.dumps(new, ensure_ascii=False)
    M._x([("UPDATE vendor SET pending=? WHERE id=?", (pend, vid))])
    M.event("vendor-profile-pending", vid, principal=by)
    return not pend


def apply_profile(M, vid, new, by):
    M._x([("UPDATE vendor SET texts=?, links=?, logo=?, pending='' WHERE id=?",
           (json.dumps(new["texts"], ensure_ascii=False), json.dumps(new["links"], ensure_ascii=False),
            new["logo"], vid))])
    M.event("vendor-profile", vid, principal=by)
    for a in M.assets():
        if a.get("vendor") == vid:
            M._reindex(a)


def decide_profile(M, vid, accept, by):
    v = vendor(M, vid)
    if not v or not v["pending_map"]:
        raise db.Refused(404, "Es wartet keine Änderung des Profils.")
    if accept:
        apply_profile(M, vid, v["pending_map"], by)
    else:
        M._x([("UPDATE vendor SET pending='' WHERE id=?", (vid,))])
        M.event("vendor-profile-reject", vid, principal=by)


# ------------------------------------------------------------------- Prüfen ---
def clean_texts(cur, new):
    if not isinstance(new, dict):
        raise db.Refused(400, "texts ist ein Objekt {sprache: {title, summary, description}}.")
    cur, new = dict(cur or {}), dict(new)
    for lang in [k for k, v in new.items() if v is None]:
        cur.pop(lang, None)
        new.pop(lang)
    for lang, f in new.items():
        for k, v in (f.items() if isinstance(f, dict) else ()):
            if v is not None and not isinstance(v, str):
                raise db.Refused(400, f"texts.{lang}.{k} ist ein Text.")
            if k in db.TEXT_MAX and len(v or "") > db.TEXT_MAX[k]:
                raise db.Refused(400, f"texts.{lang}.{k} hat {len(v)} Zeichen, höchstens {db.TEXT_MAX[k]}.")
    return db.merge_texts(cur, new)


def clean_links(M, v):
    if isinstance(v, list) and len(v) > MAX_LINKS:
        raise db.Refused(400, f"Höchstens {MAX_LINKS} Links.")
    if isinstance(v, list) and any(not isinstance(x, dict) for x in v):
        raise db.Refused(400, "links ist eine Liste von {label, url}.")
    return M.clean_value("links", v)


def _caption(v, where):
    if v in (None, ""):
        return {}
    if not isinstance(v, dict):
        raise db.Refused(400, f"{where} ist ein Objekt {{sprache: text}}.")
    out = {}
    for lang, t in v.items():
        if not db.LANG_RE.match(str(lang)):
            raise db.Refused(400, f"{where}: „{lang}“ ist kein Sprachkürzel wie en oder de.")
        t = str(t or "").strip()
        if len(t) > CAPTION_MAX:
            raise db.Refused(400, f"{where}.{lang} hat {len(t)} Zeichen, höchstens {CAPTION_MAX}.")
        if t:
            out[lang] = t
    return out


def blobs_of(M, aid):
    return {r["sha256"]: r for r in M._q("SELECT * FROM entry_blob WHERE asset=? ORDER BY at", (aid,))}


def _refs(M, aid, key, v, kind, limit):
    if not isinstance(v, list):
        raise db.Refused(400, f"{key} ist eine Liste.")
    if len(v) > limit:
        raise db.Refused(400, f"{key}: höchstens {limit}.")
    have, out = blobs_of(M, aid), []
    label = "caption" if key == "images" else "label"
    for x in v:
        x = {"sha256": x} if isinstance(x, str) else x
        if not isinstance(x, dict):
            raise db.Refused(400, f"{key} ist eine Liste von {{sha256, {label}}}.")
        sha = str(x.get("sha256") or "")
        if sha not in have or have[sha]["kind"] != kind:
            raise db.Refused(400, f"{key}: „{sha[:12]}“ ist für diesen Eintrag nicht hochgeladen.")
        if any(o["sha256"] == sha for o in out):
            raise db.Refused(400, f"{key}: „{sha[:12]}“ steht zweimal darin.")
        item = {"sha256": sha, label: _caption(x.get(label), f"{key}.{label}")}
        if key == "files":
            item["name"] = have[sha]["name"]
        out.append(item)
    return out


def clean_doc(M, aid, cur, patch):
    """patch auf cur anwenden. Nur genannte Felder ändern sich; Listen ersetzen ganz."""
    doc = full(cur)
    for k, v in patch.items():
        if k not in DOC:
            raise db.Refused(400, f"„{k}“ ist kein Feld eines Eintrags (erlaubt: {', '.join(DOC)}).")
        if k == "texts":
            doc[k] = clean_texts(doc[k], v)
        elif k == "images":
            doc[k] = _refs(M, aid, k, v, "image", MAX_IMAGES)
        elif k == "files":
            doc[k] = _refs(M, aid, k, v, "file", MAX_FILES)
        elif k == "icon":
            doc[k] = _refs(M, aid, k, [v], "image", 1)[0]["sha256"] if v else ""
        elif k == "links":
            doc[k] = clean_links(M, v)
        elif k == "contacts":
            doc[k] = people.clean_contacts(M, v)
        elif k == "references":
            doc[k] = people.clean_references(v)
        elif k == "license":
            if len(str(v or "")) > 120:
                raise db.Refused(400, "license: höchstens 120 Zeichen.")
            doc[k] = str(v or "").strip()
        else:
            if not isinstance(v, list):
                raise db.Refused(400, f"{k} ist eine Liste.")
            if len(set(map(str, v))) > MAX_TAGS:
                raise db.Refused(400, f"{k}: höchstens {MAX_TAGS}.")
            doc[k] = M.clean_value(k, v)
    return doc


def file_hints(name, info):
    """Was eine Datei auf der Seite nicht können wird (RFC-0158 §4, §5). info = formats.about."""
    out, loads = [], info.get("loads") or []
    if loads:
        out.append(f"„{name}“ lädt {', '.join(loads[:5])}{' und weitere' if len(loads) > 5 else ''}: In der Vorschau "
                   "gibt es kein Netz, das fehlt dort. Bitte in die Datei einbetten")
    if info.get("frames"):
        out.append(f"„{name}“ enthält einen Rahmen (iframe, object, embed); in der Vorschau bleibt er leer")
    if info.get("store"):
        out.append(f"„{name}“ nutzt den Speicher des Browsers (localStorage o. Ä.); in der Vorschau ist er gesperrt, "
                   "der Zugriff wirft einen Fehler. Bitte abfangen oder weglassen")
    if info.get("notes"):
        out.append(f"„{name}“ enthält Sprechernotizen; wer die Datei lädt, liest sie mit")
    return out


def files_of(M, aid, doc):
    """[(Name, Endung, Prüfsumme, Beschriftung, Angaben)] der Dateien eines Stands, in ihrer Reihenfolge."""
    have = blobs_of(M, aid)
    return [(have[x["sha256"]]["name"], formats.ext(have[x["sha256"]]["name"]), x["sha256"], x["label"],
             db._loads(have[x["sha256"]].get("info"), {})) for x in doc["files"] if x["sha256"] in have]


def hints(M, doc, aid=None):
    """Was fehlt, aber nichts verhindert -- damit die KI es selbst sieht."""
    out = []
    files = files_of(M, aid, doc) if aid else []
    for name, _e, _s, _l, info in files:
        out += file_hints(name, info)
    if any(f[1] == "pptx" for f in files) and not any(f[1] == "pdf" for f in files):
        out.append("eine PowerPoint-Datei zeigt kein Browser: bitte ein PDF daneben legen")
    values = {c["id"]: c["facet"] for c in M.categories()}
    for f in M.facets():
        if f["id"] != db.DEFAULT_FACET and f["id"] in values.values() \
                and not any(values.get(c) == f["id"] for c in doc["categories"]):
            out.append(f"kein Wert aus dem Merkmal „{f['id']}“")
    if aid and doc["contacts"]:
        gone = {u for u, s in people.answers(M, aid).items() if s == "out"}
        out += [f"„{people.names(M).get(x['user'], x['user'])}“ hat sich als Ansprechpartner ausgetragen und erscheint nicht"
                for x in doc["contacts"] if x.get("user") in gone]
    langs = sorted(doc["texts"])
    for lang in langs:
        for k in ("title", "summary", "description"):
            if not doc["texts"][lang].get(k):
                out.append(f"texts.{lang}.{k} fehlt")
    if not doc["categories"]:
        out.append("keine Kategorie gesetzt")
    if not doc["images"]:
        out.append("kein Bild")
    else:
        first = blobs_of(M, aid).get(doc["images"][0]["sha256"]) if aid else None
        if first and first["size"] > MAX_CHAT_IMAGE:
            out.append(f"das erste Bild ist größer als {MAX_CHAT_IMAGE // 1000} KB: im Chat erscheint die Karte ohne Bild")
    for i, x in enumerate(doc["images"]):
        miss = [c for c in langs if c not in x["caption"]]
        if miss:
            out.append(f"images[{i}].caption fehlt in {', '.join(miss)}")
    return out


def image_names(M, aid, doc):
    """Name -> Prüfsumme der Bilder eines Stands: so nennt sie ein Text, ![…](name.png)."""
    have = blobs_of(M, aid)
    return {have[x["sha256"]]["name"]: x["sha256"] for x in reversed(doc["images"]) if x["sha256"] in have}


def image_for(M, aid, doc, way):
    """Für render.to_html: der Name eines Bildes -> seine Adresse unter `way`, sonst None."""
    names = image_names(M, aid, doc)

    def find(target):
        sha = names.get(unquote(target).removeprefix("./"))
        return way + sha if sha else None
    return find


def problems(M, aid, doc, need_image=False):
    """Die Qualitätsprüfung (§17, D19): was eine Maschine sicher feststellen kann. Mit einem
    Befund wartet auch die Fassung eines Urhebers, der selbst veröffentlichen darf."""
    out, names = [], image_names(M, aid, doc)
    for lang, t in sorted(doc["texts"].items()):
        out += [f"texts.{lang}.{k} fehlt" for k in db.TEXT_FIELDS if not t.get(k)]
        for _alt, target in render.IMAGE.findall(t.get("description") or ""):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I):
                out.append(f"texts.{lang}.description: Bild von einer fremden Adresse ({target[:80]}); "
                           "bitte hochladen und mit seinem Namen nennen")
            elif unquote(target).removeprefix("./") not in names:
                out.append(f"texts.{lang}.description nennt das Bild „{target[:80]}“, das der Eintrag nicht hat")
    if not doc["texts"]:
        out.append("texts fehlt")
    if not doc["categories"]:
        out.append("keine Kategorie gesetzt")
    if need_image and not doc["images"]:
        out.append("kein Bild (der Betreiber verlangt eines)")
    elif not doc["images"] and any(f[1] == "html" for f in files_of(M, aid, doc)):
        out.append("kein Bild: Ein Entwurf zum Ausprobieren braucht eines für seine Kachel")
    return out


def problems_of(M, a, doc):
    v = vendor(M, a["vendor"])
    if v and v["person"]:           # ein Mensch gibt Titel, Satz und Datei; mehr verlangt niemand (RFC-0158 §8.1)
        return []
    return problems(M, a["id"], full(doc), bool(v and v["need_image"]))


# ------------------------------------------------------------------ Einträge ---
def entry(M, aid):
    a = M.asset(aid)
    if not a or a["type"] != "entry":
        return None
    a["draft_doc"] = full(db._loads(a.get("draft"), {}))
    return a


def may_edit(M, p, a):
    if access.is_admin(p):
        return True
    return bool(a.get("vendor")) and a["vendor"] in {v["id"] for v in vendors_of(M, p)}


def create(M, aid, vid, patch, by):
    v = vendor(M, vid)
    if not v:
        raise db.Refused(400, f"Den Urheber „{vid}“ gibt es nicht.")
    if not ENTRY_ID.match(aid or "") or not aid.startswith(vid + "-"):
        raise db.Refused(400, f"id: Kleinbuchstaben, Ziffern, Bindestriche, höchstens 64 Zeichen, "
                              f"und sie beginnt mit „{vid}-“.")
    with M.lock:
        if M.asset(aid):
            raise db.Refused(409, f"„{aid}“ gibt es schon.")
        doc = clean_doc(M, aid, {}, patch)
        M._x([("INSERT INTO asset(id, type, visibility, free_channels, created_at, created_by, vendor, "
               "draft, draft_rev, draft_at, draft_by) VALUES (?,'entry',?,?,?,?,?,'{}',0,0,'')",
               (aid, json.dumps({"mode": "signed-in" if v["person"] else "anyone", "principals": []}), json.dumps(M.channels[:1]),
                time.time(), by, vid))])
        M.event("entry", aid, principal=by, detail=vid)
        _store_draft(M, aid, doc, by)
    return entry(M, aid)


def _store_draft(M, aid, doc, by):
    M._x([("UPDATE asset SET draft=?, draft_rev=draft_rev+1, draft_at=?, draft_by=? WHERE id=?",
           (json.dumps(doc, ensure_ascii=False), time.time(), by, aid))])
    a = M.asset(aid)
    if not a["live"]:                 # noch nie oder nicht mehr sichtbar: nur die Verwaltung sieht den Titel
        M.show_doc(aid, {"texts": doc["texts"]}, "")


def save(M, aid, patch, by, rev=None):
    with M.lock:
        a = entry(M, aid)
        if rev is not None and rev != a["draft_rev"]:
            raise db.Refused(409, f"Der Entwurf hat inzwischen den Stand {a['draft_rev']}, nicht {rev}. "
                                  "Bitte neu lesen und die Änderung wiederholen.")
        doc = clean_doc(M, aid, a["draft_doc"], patch)
        if not same(doc, a["draft_doc"]):
            _store_draft(M, aid, doc, by)
    return entry(M, aid)


def add_blob(M, aid, sha, kind, media, size, name, by, info=None):
    have = blobs_of(M, aid)
    if sha not in have and len(have) >= MAX_BLOBS:
        raise db.Refused(400, f"Höchstens {MAX_BLOBS} hochgeladene Dateien je Eintrag. Nicht mehr "
                              "gebrauchte zuerst löschen.")
    vid = M.asset(aid)["vendor"]
    quota = vendor(M, vid)["quota_mb"]
    if sha not in have and used_bytes(M, vid) + size > quota * 1024 * 1024:
        raise db.Refused(413, f"Der Speicher dieses Urhebers ist voll ({quota} MB). Nicht mehr gebrauchte "
                              "Dateien löschen oder den Betreiber um mehr bitten.")
    if sha in have and have[sha]["kind"] != kind:
        raise db.Refused(409, "Dieselbe Datei liegt hier schon in der anderen Rolle.")
    M._x([("INSERT OR IGNORE INTO file(sha256, size, media_type) VALUES (?,?,?)", (sha, size, media)),
          ("INSERT OR IGNORE INTO entry_blob(asset, sha256, kind, media_type, size, name, at, by, info) "
           "VALUES (?,?,?,?,?,?,?,?,?)", (aid, sha, kind, media, size, name, time.time(), by,
                                          json.dumps(info, ensure_ascii=False) if info else ""))])


def attach(M, aid, sha, role, caption, by):
    """Hochgeladenes gleich in den Entwurf hängen: icon, image oder file."""
    with M.lock:
        doc = entry(M, aid)["draft_doc"]
        if role == "icon":
            return save(M, aid, {"icon": sha}, by)
        key, label = ("images", "caption") if role == "image" else ("files", "label")
        items = [dict(x) for x in doc[key]]
        old = next((x for x in items if x["sha256"] == sha), None)
        if old is None:
            items.append({"sha256": sha, label: caption})
        elif caption:
            old[label] = caption
        return save(M, aid, {key: items}, by)


def doc_shas(doc):
    return {x["sha256"] for x in doc["images"] + doc["files"]} | ({doc["icon"]} if doc["icon"] else set())


def drop_blob(M, aid, sha, by):
    """Aus dem Entwurf nehmen; gelöscht wird, was keine Fassung mehr braucht. -> gelöscht?"""
    with M.lock:
        if sha not in blobs_of(M, aid):
            raise db.Refused(404, "Diese Datei gibt es hier nicht.")
        doc = entry(M, aid)["draft_doc"]
        patch = {}
        if doc["icon"] == sha:
            patch["icon"] = ""
        for key in ("images", "files"):
            if any(x["sha256"] == sha for x in doc[key]):
                patch[key] = [x for x in doc[key] if x["sha256"] != sha]
        if patch:
            save(M, aid, patch, by)
        if any(sha in doc_shas(full(db._loads(r.get("doc"), {}))) for r in M.releases(aid)):
            return False
        M._x([("DELETE FROM entry_blob WHERE asset=? AND sha256=?", (aid, sha))])
        return True


def _next_version(rels):
    if not rels:
        return "1.0.0"
    a, b, c, _r, _p = db.version_key(rels[0]["version"])
    return f"{a}.{b}.{c + 1}"


def publish(M, aid, version, notes, by, direct, gate=True):
    """Aus dem Entwurf eine Fassung machen. -> (release, neu?)
    direct: der Urheber darf selbst veröffentlichen, oder es ist der Betreiber. gate: dann
    zählt noch die Qualitätsprüfung (nicht beim Betreiber: er entscheidet selbst)."""
    notes = _notes(notes)
    with M.lock:
        a = entry(M, aid)
        doc = clean_doc(M, aid, {}, a["draft_doc"])        # Kategorien können inzwischen fehlen
        if not any(t.get("title") and t.get("summary") for t in doc["texts"].values()):
            raise db.Refused(400, "Zum Veröffentlichen braucht es title und summary in mindestens einer Sprache.")
        direct = direct and not (gate and problems_of(M, a, doc))
        rels = M.releases(aid)

        def settled(r):
            """Wartet genau dieser Stand noch, obwohl er jetzt gelten darf? Dann gilt er jetzt."""
            if direct and r["review"] == "pending":
                case = next((c for c in M.reviews(asset_id=aid) if c["kind"] == "entry"
                             and c["version"] == r["version"] and c["state"] == "open"), None)
                if case:
                    M.decide_review(case["id"], "approve", by, "auto" if gate else "admin",
                                    "Der Urheber darf selbst veröffentlichen." if gate else "")
            return M.release(aid, r["version"]), False
        is_same = lambda r: same(full(db._loads(r.get("doc"), {})), doc)      # noqa: E731
        if version:
            if not re.match(r"^\d+\.\d+\.\d+$", str(version)):
                raise db.Refused(400, "version ist eine Version wie 1.2.0.")
            old = next((r for r in rels if r["version"] == version), None)
            if old and is_same(old) and not old["yanked_at"]:
                return settled(old)
            if rels and db.version_key(version) <= db.version_key(rels[0]["version"]):
                raise db.Refused(409, f"Die Version muss höher sein als {rels[0]['version']}. "
                                      "Eine Version wird nie wiederverwendet.")
        else:
            cur = next((r for r in rels if not r["yanked_at"]
                        and (r.get("review") or "approved") in ("approved", "pending")), None)
            if cur and is_same(cur):
                return settled(cur)
            version = _next_version(rels)
        now, blobs = time.time(), blobs_of(M, aid)
        stmts = [("UPDATE release SET review='superseded' WHERE asset=? AND review='pending'", (aid,)),
                 ("UPDATE review SET state='superseded' WHERE asset=? AND kind='entry' AND state "
                  "IN ('open','escalated')", (aid,)),
                 ("INSERT INTO release(asset, version, notes, created_at, created_by, review, notes_i18n, doc) "
                  "VALUES (?,?,'',?,?,?,?,?)", (aid, version, now, by, "approved" if direct else "pending",
                                                json.dumps(notes, ensure_ascii=False),
                                                json.dumps(doc, ensure_ascii=False))),
                 ("INSERT INTO placement(asset, version, channel, placed_at, placed_by) VALUES (?,?,?,?,?)",
                  (aid, version, M.channels[0], now, by))]
        for i, f in enumerate(doc["files"]):
            stmts.append(("INSERT INTO release_file(asset, version, sha256, name, role) VALUES (?,?,?,?,?)",
                          (aid, version, f["sha256"], blobs[f["sha256"]]["name"], "extra" if i else "primary")))
        M._x(stmts)
        M.event("publish", aid, version, principal=by, detail="live" if direct else "pending")
        if direct:
            M.materialise(aid)
        else:
            M.open_review("entry", aid, version, by, {"gate": "passed", "type": "entry"})
        return M.release(aid, version), True


def _notes(notes):
    for lang, t in (notes.items() if isinstance(notes, dict) else ()):
        if len(str(t or "")) > 4000:
            raise db.Refused(400, f"notes.{lang}: höchstens 4000 Zeichen.")
    return db.clean_notes(notes)


def withdraw(M, aid, version, reason, by):
    """Eine Fassung (oder alle) von der Seite nehmen. Zurück geht es nur mit einer neuen."""
    with M.lock:
        rels = [r for r in M.releases(aid) if not r["yanked_at"]
                and (version in (None, r["version"]))]
        if version and not rels:
            raise db.Refused(404, "Diese Fassung gibt es nicht oder sie ist schon zurückgezogen.")
        if not (reason or "").strip():
            raise db.Refused(400, "Zurückziehen verlangt einen Grund (reason).")
        for r in rels:
            M.yank(aid, r["version"], reason, by)
            M._x([("UPDATE review SET state='superseded' WHERE asset=? AND version=? AND kind='entry' "
                   "AND state IN ('open','escalated')", (aid, r["version"]))])
        M.materialise(aid)
        return [r["version"] for r in rels]


def restore(M, aid, version, by):
    """Eine alte Fassung in den Entwurf holen. Sichtbar wird sie erst mit publish."""
    r = M.release(aid, version)
    if not r:
        raise db.Refused(404, "Diese Fassung gibt es nicht.")
    old = full(db._loads(r.get("doc"), {}))
    cats, lss = {c["id"] for c in M.categories()}, {x["id"] for x in M.landscapes()}
    old["categories"] = [c for c in old["categories"] if c in cats]
    old["landscapes"] = [x for x in old["landscapes"] if x in lss]
    with M.lock:
        doc = clean_doc(M, aid, {}, old)
        if not same(doc, entry(M, aid)["draft_doc"]):
            _store_draft(M, aid, doc, by)
    M.event("entry-restore", aid, version, principal=by)
    return entry(M, aid)


def delete(M, aid, by):
    """Nur, was nie veröffentlicht wurde. -> Prüfsummen, die jetzt keiner mehr braucht."""
    if M.releases(aid):
        raise db.Refused(409, "Der Eintrag hat schon Fassungen und bleibt erhalten. "
                              "Mit withdraw nehmen Sie ihn von der Seite.")
    shas = list(blobs_of(M, aid))
    M._x([("DELETE FROM entry_blob WHERE asset=?", (aid,)), ("DELETE FROM asset WHERE id=?", (aid,)),
          ("DELETE FROM asset_fts WHERE id=?" if M.fts else "SELECT ?", (aid,))])
    M.event("entry-delete", aid, principal=by)
    return shas


def public_images(M, sha):
    """[(Asset, Medientyp)]: Einträge, von denen eine geltende Fassung dieses Bild trägt -- auch
    eine ältere, die man noch lesen kann."""
    out = []
    for b in M._q("SELECT asset, media_type FROM entry_blob WHERE sha256=? AND kind='image'", (sha,)):
        if any(sha in doc_shas(full(db._loads(r.get("doc"), {}))) for r in M.releases(b["asset"])
               if not r["yanked_at"] and db.counts(r)):
            out.append((b["asset"], b["media_type"]))
    return out


def live_doc(M, a):
    if a["type"] != "entry" or not a.get("live"):
        return None
    r = M.release(a["id"], a["live"])
    return full(db._loads(r.get("doc"), {})) if r else None


def status(M, a):
    """Wo ein Eintrag steht: gilt, wartet, letzte Entscheidung, ungesicherte Änderungen."""
    rels = M.releases(a["id"])
    pend = next((r["version"] for r in rels if r.get("review") == "pending" and not r["yanked_at"]), None)
    cases = [c for c in M.reviews(asset_id=a["id"]) if c["kind"] == "entry" and c.get("decided_at")]
    last = max(cases, key=lambda c: c["decided_at"], default=None)
    base = next((r for r in rels if r["version"] == (pend or a["live"])), None)
    return {"state": "live" if a["live"] else "pending" if pend else "offline" if any(
                r["yanked_at"] for r in rels) else "draft",
            "live": a["live"] or None, "pending": pend,
            "changed": not (base and same(full(db._loads(base.get("doc"), {})), a["draft_doc"])),
            "last_decision": {"version": last["version"], "result": last["state"],
                              "reason": last.get("summary") or ""} if last else None}
