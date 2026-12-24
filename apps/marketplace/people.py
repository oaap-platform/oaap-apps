"""Menschen im Showroom (RFC-0158 §7, §8.1): wer Ideen einstellt, wer Ansprechpartner ist.

Eine App hat kein Verzeichnis der Personen ihres Mandanten. Der Marktplatz merkt sich deshalb den
Anzeigenamen, sobald jemand ihn angemeldet öffnet -- und nur, solange „Ideen von Angemeldeten“
oder „Kommentare und Stimmen“ eingeschaltet ist. Wer das erste Mal eine Idee einstellt, bekommt einen Urheber der Art „Person“:
Entwurf, Fassungen, Speichergrenze und Freigabe gelten dann wie für jeden Urheber (entries.py).
"""
import json
import re
import secrets
import time

import access
import db

MODES = ("off", "review", "on")
MAX_CONTACTS, MAX_REFS = 10, 10
QUOTA_MB = 200
REF_KINDS = ("partner", "product", "customer", "other")
LIMITS = {"role": 60, "name": 120, "reach": 200, "note": 300, "url": 500}
MAIL = re.compile(r"^[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+$")


def mode(M):
    """Dürfen Angemeldete Ideen einstellen? off | review (jede Fassung wartet) | on (gilt sofort)."""
    m = M.settings().get("people_add")
    return m if m in MODES else "off"


# ---------------------------------------------------------------- Personen ---
def names(M):
    """{Anmeldename: Anzeigename} derer, die hier schon angemeldet waren."""
    return {r["principal"]: r["name"] or r["principal"] for r in M._q("SELECT * FROM person ORDER BY name, principal")}


def remember(M, p):
    """Den Anzeigenamen einer Person merken, die eine Seite öffnet."""
    if p["anon"] or (mode(M) == "off" and M.settings().get("talk") != "on"):
        return
    name = p.get("name") or ""
    old = M._q("SELECT name, seen FROM person WHERE principal=?", (p["user"],))
    if old and old[0]["name"] == name and time.time() - (old[0]["seen"] or 0) < 86400:
        return
    M._x([("INSERT INTO person(principal, name, seen) VALUES (?,?,?) ON CONFLICT(principal) DO UPDATE SET "
           "name=excluded.name, seen=excluded.seen", (p["user"], name, time.time()))])
    v = own(M, p["user"])
    if v and old and old[0]["name"] != name:           # der Urheber heißt wie die Person
        M._x([("UPDATE vendor SET texts=? WHERE id=?", (_title(name or p["user"]), v["id"]))])
        for a in M.assets():
            if a.get("vendor") == v["id"]:
                M._reindex(a)


def _title(name):
    return json.dumps({"en": {"title": name}}, ensure_ascii=False)


def own(M, user):
    """Der Urheber, der diese Person selbst ist, oder None."""
    r = M._q("SELECT * FROM vendor WHERE person=?", (user,)) if user else []
    return r[0] if r else None


def ensure(M, p):
    """Ihn anlegen, wenn es ihn noch nicht gibt. Die Kennung ist gewürfelt: Sie steht in Adressen."""
    with M.lock:
        v = own(M, p["user"])
        if v:
            return v
        have = {r["id"] for r in M._q("SELECT id FROM vendor")}
        vid = next(x for x in iter(lambda: "p" + secrets.token_hex(4), None) if x not in have)
        M._x([("INSERT INTO vendor(id, texts, created_at, created_by, quota_mb, person) VALUES (?,?,?,?,?,?)",
               (vid, _title(p.get("name") or p["user"]), time.time(), p["user"], QUOTA_MB, p["user"]))])
        M.event("vendor", vid, principal=p["user"], detail="person")
        return own(M, p["user"])


def check_open(M, p, v):
    """Einstellen und Veröffentlichen als Person geht nur, solange der Schalter an ist."""
    if v and v.get("person") and mode(M) == "off" and not access.is_admin(p):
        raise db.Refused(403, "Der Betreiber nimmt zurzeit keine Ideen von Personen an. Eigene lesen und "
                              "zurückziehen geht weiter.")


# ------------------------------------------------- Ansprechpartner, Verweise ---
def _field(x, key, where):
    v = x.get(key)
    if v is not None and not isinstance(v, str):
        raise db.Refused(400, f"{where}.{key} ist ein Text.")
    v = " ".join((v or "").split())
    if len(v) > LIMITS[key]:
        raise db.Refused(400, f"{where}.{key} hat {len(v)} Zeichen, höchstens {LIMITS[key]}.")
    return v


def _rows(v, key, limit, allowed):
    if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
        raise db.Refused(400, f"{key} ist eine Liste von Objekten.")
    if len(v) > limit:
        raise db.Refused(400, f"{key}: höchstens {limit}.")
    for x in v:
        bad = [k for k in x if k not in allowed]
        if bad:
            raise db.Refused(400, f"„{bad[0]}“ ist kein Feld von {key} (erlaubt: {', '.join(allowed)}).")
    return v


def clean_contacts(M, v):
    """[{user, role}] für Personen, die hier schon waren, sonst [{name, reach, role, agreed}] (D8)."""
    out, known = [], names(M)
    for x in _rows(v, "contacts", MAX_CONTACTS, ("user", "name", "reach", "role", "agreed")):
        role, user = _field(x, "role", "contacts"), x.get("user")
        if user:
            if not isinstance(user, str) or user not in known:
                raise db.Refused(400, f"contacts: „{str(user)[:80]}“ war hier noch nie angemeldet. Dann bitte name, "
                                      "reach (wie man die Person erreicht) und agreed angeben.")
            if any(o.get("user") == user for o in out):
                raise db.Refused(400, f"contacts: „{known[user]}“ steht zweimal darin.")
            out.append({"user": user, "role": role})
            continue
        name, reach = _field(x, "name", "contacts"), _field(x, "reach", "contacts")
        if not name:
            raise db.Refused(400, "contacts: Es fehlt der Name (oder user).")
        if not reach:
            raise db.Refused(400, f"„{name}“ kennt der Marktplatz nicht. Bitte aus den Vorschlägen wählen oder angeben, "
                                  "wie man die Person erreicht.")
        if x.get("agreed") is not True:
            raise db.Refused(400, f"„{name}“ gehört nicht zu den Angemeldeten. Bitte bestätigen, dass die Person mit der "
                                  "Nennung einverstanden ist (agreed).")
        out.append({"name": name, "reach": reach, "role": role, "agreed": True})
    return out


def clean_references(v):
    out = []
    for x in _rows(v, "references", MAX_REFS, ("kind", "name", "url", "note")):
        kind, name = x.get("kind") or "other", _field(x, "name", "references")
        url, note = _field(x, "url", "references"), _field(x, "note", "references")
        if kind not in REF_KINDS:
            raise db.Refused(400, f"references.kind ist eines von {', '.join(REF_KINDS)}.")
        if not name:
            raise db.Refused(400, "references: Es fehlt der Name.")
        if url and not re.match(r"^https?://[^\s<>\"']+$", url):
            raise db.Refused(400, f"Ein Verweis braucht eine http(s)-Adresse ({url[:60]}).")
        out.append({"kind": kind, "name": name, "url": url, "note": note})
    return out


def match(M, text):
    """Was jemand ins Namensfeld schreibt -> Anmeldename, wenn einer darin steht („Name (anmeldename)“ oder
    der Anmeldename allein). Ein Anzeigename genügt nicht: Den wählt jeder selbst, und ein Ansprechpartner
    darf bei „Nur diese Personen“ mitlesen."""
    text, known = " ".join((text or "").split()), names(M)
    m = re.search(r"\(([^()]+)\)$", text)
    if m and m.group(1) in known:
        return m.group(1)
    return text if text in known else None


def meant(M, text):
    """Wer unter diesem Anzeigenamen bekannt ist, zum Nachfragen: [„Name (anmeldename)“]."""
    text = " ".join((text or "").split()).casefold()
    return [label(u, n) for u, n in names(M).items() if text and n.casefold() == text]


def label(user, name):
    return f"{name} ({user})" if name != user else user


def answers(M, aid):
    """{Anmeldename: ok | out} -- was die Genannten dazu gesagt haben. Nichts gesagt: neu."""
    return {r["principal"]: r["state"] for r in M._q("SELECT * FROM contact_answer WHERE asset=?", (aid,))}


def answer(M, aid, user, state):
    if state not in ("ok", "out"):
        raise db.Refused(400, "Die Antwort ist ok oder out.")
    M._x([("INSERT INTO contact_answer(asset, principal, state, at) VALUES (?,?,?,?) ON CONFLICT(asset, principal) DO "
           "UPDATE SET state=excluded.state, at=excluded.at", (aid, user, state, time.time()))])
    M.event("contact-" + state, aid, principal=user)


def contacts_of(M, aid, doc):
    """Zum Zeigen: Name, Rolle, Weg. Wer sich ausgetragen hat, fehlt -- in jeder Fassung."""
    if not (doc or {}).get("contacts"):
        return []
    known, gone = names(M), {u for u, s in answers(M, aid).items() if s == "out"}
    return [dict({"name": known.get(x["user"], x["user"]), "user": x["user"]} if x.get("user") else
                 {"name": x["name"], "reach": x["reach"]}, role=x["role"])
            for x in doc["contacts"] if x.get("user") not in gone]


def mentions(M, user):
    """[(Kennung des Eintrags, new | ok | out)]: wo diese Person in der geltenden Fassung steht."""
    if not user:
        return []
    rows = M._q("SELECT a.id, r.doc FROM asset a JOIN release r ON r.asset=a.id AND r.version=a.live "
                "WHERE a.type='entry' AND a.live<>'' AND instr(r.doc, ?) > 0 ORDER BY a.id",
                (json.dumps(user, ensure_ascii=False),))
    hit = [r["id"] for r in rows if any(x.get("user") == user for x in db._loads(r["doc"], {}).get("contacts") or [])]
    return [(aid, answers(M, aid).get(user, "new")) for aid in hit]


def visible(M, p, news=()):
    """Gehört „Meine Ideen“ in den Kopf der Seite? -> (einstellen?, meine?, neue Nennungen und Kommentare).
    news: [(Eintrag, Zahl)] aus talk.py."""
    if p["anon"]:
        return False, False, 0
    named = mentions(M, p["user"])
    add = mode(M) != "off"
    return (add, add or bool(named) or bool(own(M, p["user"])) or M.settings().get("talk") == "on",
            sum(1 for _a, s in named if s == "new") + sum(n for _a, n in news))
