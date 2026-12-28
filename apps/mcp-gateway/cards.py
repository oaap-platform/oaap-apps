"""0.62.0 (RFC-0164 Stufe 1, oaap.ai.mcp-gateway §3.9f): Kontextkarten.

Ein gedruckter Code trägt nur eine zufällige Kennung. Was dazu gehört, liegt hier: die
Kartenart mit der Zusatzanweisung und den Schlüsseln, die Karte mit den Werten. Eine Karte
gibt kein Recht und beweist keine Anwesenheit. Gezählt wird je Karte und Tag, ohne Person.

Ohne HTTP; wer etwas pflegen darf, sagt die gemeinsame Regel in `assistants`.
"""
import json
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import assistants as arules

SCHEMA = """
-- 0.62 (RFC-0164): typ = 'kind' oder 'card'; `code` nur bei Karten, '' nach dem Löschen.
CREATE TABLE IF NOT EXISTS context_cards (
  typ         TEXT NOT NULL,
  id          TEXT NOT NULL,
  rev         INTEGER NOT NULL,
  doc         TEXT NOT NULL,
  code        TEXT NOT NULL DEFAULT '',
  state       TEXT NOT NULL DEFAULT 'active',
  changed_at  TEXT NOT NULL,
  changed_by  TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (typ, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS context_cards_code ON context_cards(code) WHERE code<>'';
-- Codes, die es gab: Ein altes Etikett darf nie wieder zu einer anderen Karte führen.
CREATE TABLE IF NOT EXISTS context_codes_gone (code TEXT PRIMARY KEY);
-- je Karte und Tag eine Zahl, nie eine Person (D10)
CREATE TABLE IF NOT EXISTS context_scans (
  card TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (card, day)
);
"""
STATES = ("active", "inactive", "deleted")
KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"      # ohne 0 O 1 I L
CODE = re.compile("^[" + ALPHABET + "]{10}$")
KIND_FIELDS = {"id", "title", "instruction", "greeting", "keys", "assistants", "rescan_hours"}
CARD_FIELDS = {"id", "kind", "title", "values", "icon", "color"}      # icon, color 0.65.0: fürs Druckblatt
MAX_KEYS, MAX_VALUE, MAX_ASSISTANTS, MAX_CARDS = 12, 200, 10, 2000
UNKNOWN = "Diesen Code kennt der Chat nicht, oder er gilt gerade nicht für dich."
_LOCK = threading.RLock()


class Refused(Exception):
    def __init__(self, errors, status=400):
        super().__init__(" ".join(errors))
        self.errors, self.status = errors, status


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _line(v, n):
    """Eine Zeile Text ohne Steuer- und Richtungszeichen."""
    return (isinstance(v, str) and 0 < len(v.strip()) and len(v) <= n
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp") for c in v))


def _id(v):
    return isinstance(v, str) and bool(arules.ID.match(v))


def check_kind(d):
    if not isinstance(d, dict):
        return ["Eine Kartenart ist ein Objekt."]
    errs = [f"{f}: unbekanntes Feld einer Kartenart." for f in sorted(set(d) - KIND_FIELDS)]
    if not _id(d.get("id")):
        errs.append("id: Kleinbuchstaben, Ziffern, Bindestrich, höchstens 48 Zeichen.")
    if not _line(d.get("title"), 80):
        errs.append("title: eine Zeile mit 1 bis 80 Zeichen.")
    for f, n in (("instruction", 2000), ("greeting", 500)):
        if f in d and not (isinstance(d[f], str) and 0 < len(d[f].strip()) and len(d[f]) <= n):
            errs.append(f"{f}: Text mit 1 bis {n} Zeichen.")
    keys = d.get("keys")
    if not isinstance(keys, dict) or not 1 <= len(keys) <= MAX_KEYS:
        errs.append(f"keys: 1 bis {MAX_KEYS} Schlüssel.")
    else:
        for k, v in keys.items():
            if k in arules.RIGHTS:
                errs.append(f"keys: {k} sieht nach einem Recht aus. Eine Karte gibt keine Rechte.")
            elif not KEY.match(k):
                errs.append(f"keys: {k[:40]} -- Kleinbuchstaben, Ziffern, Unterstrich, beginnt mit einem Buchstaben, "
                            "höchstens 32 Zeichen.")
            if not isinstance(v, dict) or set(v) - {"title", "show", "required"} or not _line(v.get("title"), 40) \
                    or not all(isinstance(v.get(b, False), bool) for b in ("show", "required")):
                errs.append(f"keys.{k[:40]}: {{title (1 bis 40 Zeichen), show, required}}.")
    a = d.get("assistants")
    if not isinstance(a, list) or not 1 <= len(a) <= MAX_ASSISTANTS or not all(_id(x) for x in a) \
            or len(set(a)) != len(a):
        errs.append(f"assistants: 1 bis {MAX_ASSISTANTS} Kennungen von Assistenten, jede einmal.")
    h = d.get("rescan_hours")
    if "rescan_hours" in d and (isinstance(h, bool) or not isinstance(h, int) or not 1 <= h <= 168):
        errs.append("rescan_hours: eine ganze Zahl von 1 bis 168.")
    return errs


def check_card(d, kind):
    """`kind`: das Dokument der Kartenart oder None."""
    if not isinstance(d, dict):
        return ["Eine Karte ist ein Objekt."]
    errs = [f"{f}: unbekanntes Feld einer Karte." + (" Den Code vergibt das Gateway." if f == "code" else "")
            for f in sorted(set(d) - CARD_FIELDS)]
    if not _id(d.get("id")):
        errs.append("id: Kleinbuchstaben, Ziffern, Bindestrich, höchstens 48 Zeichen.")
    if not _line(d.get("title"), 80):
        errs.append("title: eine Zeile mit 1 bis 80 Zeichen.")
    for f, have in (("icon", arules.PANEL_ICONS), ("color", arules.PANEL_COLORS)):
        if f in d and d[f] not in have:
            errs.append(f"{f}: eines von " + ", ".join(have) + ".")
    values = d.get("values")
    if not isinstance(values, dict):
        return errs + ["values: {Schlüssel: Wert}."]
    if kind is None:
        return errs + [f"kind: die Kartenart {str(d.get('kind'))[:48]} gibt es nicht."]
    for k, v in values.items():
        if k not in kind["keys"]:
            errs.append(f"values: {str(k)[:40]} ist kein Schlüssel der Kartenart „{kind['title']}“.")
        elif not _line(v, MAX_VALUE):
            errs.append(f"values.{k}: eine Zeile Text mit 1 bis {MAX_VALUE} Zeichen.")
    for k, v in kind["keys"].items():
        if v.get("required") and k not in values:
            errs.append(f"values: {k} ({v['title']}) fehlt.")
    return errs


def _row(r):
    return {"typ": r["typ"], "id": r["id"], "rev": r["rev"], "doc": json.loads(r["doc"]), "code": r["code"],
            "state": r["state"], "changed_at": r["changed_at"], "changed_by": r["changed_by"]}


def row(db, typ, cid):
    r = db.execute("SELECT * FROM context_cards WHERE typ=? AND id=?", (typ, cid)).fetchone()
    return _row(r) if r else None


def living(db, typ, cid):
    r = row(db, typ, cid) if isinstance(cid, str) else None
    return r if r and r["state"] != "deleted" else None


def cards_of(db, kind):
    return [c for c in (_row(r) for r in db.execute(
        "SELECT * FROM context_cards WHERE typ='card' AND state<>'deleted' ORDER BY id"))
        if c["doc"]["kind"] == kind]


def may_maintain(db, doc, who, assistant_row):
    """D6: wer jeden Assistenten pflegen darf, den die Art nennt; gibt es keinen mehr, der tenant_admin."""
    left = [a for a in (assistant_row(db, x) for x in doc.get("assistants") or []) if a and a["state"] != "deleted"]
    if not left:
        return "tenant_admin" in who.roles
    return all(arules.can_manage(a["doc"], who) for a in left)


def new_code(db):
    while True:
        c = "".join(secrets.choice(ALPHABET) for _ in range(10))
        if not db.execute("SELECT 1 FROM context_cards WHERE code=? UNION SELECT 1 FROM context_codes_gone WHERE code=?",
                          (c, c)).fetchone():
            return c


def _retire(db, code):
    if code:
        db.execute("INSERT OR IGNORE INTO context_codes_gone (code) VALUES (?)", (code,))


def _put(db, typ, doc, by):
    old = row(db, typ, doc["id"])
    code = "" if typ == "kind" else (old["code"] if old and old["state"] != "deleted" and old["code"] else new_code(db))
    state = old["state"] if old and old["state"] != "deleted" else "active"
    rev = (old["rev"] if old else 0) + 1
    db.execute("INSERT INTO context_cards (typ, id, rev, doc, code, state, changed_at, changed_by) VALUES (?,?,?,?,?,?,?,?) "
               "ON CONFLICT(typ, id) DO UPDATE SET rev=excluded.rev, doc=excluded.doc, code=excluded.code, "
               "state=excluded.state, changed_at=excluded.changed_at, changed_by=excluded.changed_by",
               (typ, doc["id"], rev, json.dumps(doc, ensure_ascii=False), code, state, now(), by))
    return rev


def save(db, kinds, cards, who, by, assistant_row):
    """Alles oder nichts. Gibt [(typ, id, rev)] zurück oder wirft Refused."""
    many = len(kinds) + len(cards) > 1

    def at(typ, i, errs):
        return [(f"[{'Kartenart' if typ == 'kind' else 'Karte'} {i + 1}] " if many else "") + e for e in errs]
    with _LOCK:
        errs, fresh, denied = [], {}, False
        for i, d in enumerate(kinds):
            bad = check_kind(d)
            if not bad:
                old = living(db, "kind", d["id"])
                for a in d["assistants"]:
                    r = assistant_row(db, a)
                    if not r or r["state"] == "deleted" or not arules.can_see(r["doc"], who):
                        bad.append(f"assistants: den Assistenten {a} gibt es für dich nicht.")
                if not bad and not (may_maintain(db, d, who, assistant_row)
                                    and (not old or may_maintain(db, old["doc"], who, assistant_row))):
                    bad, denied = [f"Die Kartenart {d['id']} pflegt, wer alle ihre Assistenten pflegen darf."], True
                if not bad:
                    fresh[d["id"]] = d
            errs += at("kind", i, bad)
        new = {c["id"] for c in cards if isinstance(c, dict) and isinstance(c.get("id"), str)}
        for kid, d in fresh.items():        # passt jede vorhandene Karte noch?
            broken = [c["id"] for c in cards_of(db, kid) if c["id"] not in new and check_card(c["doc"], d)]
            if broken:
                errs.append(f"Die Kartenart {kid} passt so nicht mehr zu {len(broken)} Karten, z. B. "
                            f"{', '.join(broken[:3])}. Ändere zuerst die Karten.")
        seen = set()
        for i, d in enumerate(cards):
            kid = d.get("kind") if isinstance(d, dict) and isinstance(d.get("kind"), str) else ""
            kr = living(db, "kind", kid)
            kind = fresh.get(kid) or (kr["doc"] if kr else None)
            bad = check_card(d, kind)
            if not bad:
                old = living(db, "card", d["id"])
                homes = [kind] + ([living(db, "kind", old["doc"]["kind"])["doc"]]
                                  if old and living(db, "kind", old["doc"]["kind"]) else [])
                if not all(may_maintain(db, k, who, assistant_row) for k in homes):
                    bad, denied = [f"Die Karte {d['id']} pflegt, wer alle Assistenten ihrer Kartenart pflegen darf."], True
                elif d["id"] in seen:
                    bad = [f"id: {d['id']} kommt zweimal vor."]
                seen.add(d["id"])
            errs += at("card", i, bad)
        have = {r["id"] for r in db.execute("SELECT id FROM context_cards WHERE typ='card' AND state<>'deleted'")}
        if len(have | seen) > MAX_CARDS:
            errs.append(f"Höchstens {MAX_CARDS} Karten je Mandant.")
        if errs:
            raise Refused(errs[:20], 403 if denied else 400)
        done = [("kind", d["id"], _put(db, "kind", d, by)) for d in kinds] \
            + [("card", d["id"], _put(db, "card", d, by)) for d in cards]
        db.commit()
        return done


def _own(db, typ, cid, who, assistant_row):
    """Die Zeile, wenn die Person sie pflegen darf; sonst wie unbekannt."""
    r = living(db, typ, cid) if typ in ("kind", "card") else None
    kr = r if typ == "kind" else (living(db, "kind", r["doc"]["kind"]) if r else None)
    if not r or not kr or not may_maintain(db, kr["doc"], who, assistant_row):
        raise Refused(["Diese Kartenart oder Karte gibt es für dich nicht."], 404)
    return r


def set_state(db, typ, cid, state, who, by, assistant_row):
    if state not in STATES:
        raise Refused(["state ist active, inactive oder deleted."])
    with _LOCK:
        r = _own(db, typ, cid, who, assistant_row)
        gone = [r] + (cards_of(db, cid) if typ == "kind" and state == "deleted" else [])
        for x in gone:
            if state == "deleted":
                _retire(db, x["code"])
            db.execute("UPDATE context_cards SET state=?, code=?, changed_at=?, changed_by=? WHERE typ=? AND id=?",
                       (state, "" if state == "deleted" else x["code"], now(), by, x["typ"], x["id"]))
            if state == "deleted" and x["typ"] == "card":
                db.execute("DELETE FROM context_scans WHERE card=?", (x["id"],))
        db.commit()


def renew_code(db, cid, who, by, assistant_row):
    with _LOCK:
        r = _own(db, "card", cid, who, assistant_row)
        code = new_code(db)
        _retire(db, r["code"])
        db.execute("UPDATE context_cards SET code=?, changed_at=?, changed_by=? WHERE typ='card' AND id=?",
                   (code, now(), by, cid))
        db.commit()
        return code


def listing(db, who, assistant_row):
    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    scans = {r["card"]: r["n"] for r in db.execute(
        "SELECT card, SUM(n) AS n FROM context_scans WHERE day>=? GROUP BY card", (since,))}
    out = []
    for r in [_row(x) for x in db.execute("SELECT * FROM context_cards WHERE typ='kind' AND state<>'deleted' ORDER BY id")]:
        if may_maintain(db, r["doc"], who, assistant_row):
            out.append(dict(r["doc"], rev=r["rev"], state=r["state"], cards=[
                dict(c["doc"], rev=c["rev"], state=c["state"], code=c["code"], scans=scans.get(c["id"], 0))
                for c in cards_of(db, r["id"])]))
    return out


def _opens(db, kind, who, assistant_row):
    """Die Assistenten, die diese Person mit dieser Art öffnen kann: Beide Seiten müssen sich nennen."""
    out = []
    for aid in kind["assistants"]:
        a = assistant_row(db, aid)
        if a and a["state"] == "active" and arules.can_see(a["doc"], who) and arules.takes_card(a["doc"], kind["id"]):
            out.append({"id": aid, "title": a["doc"]["title"]})
    return out


def _live(db, r):
    k = living(db, "kind", r["doc"]["kind"]) if r and r["state"] == "active" else None
    return k if k and k["state"] == "active" else None


def scan(db, code, who, assistant_row, count=True):
    """{card, kind, assistants} oder None -- warum nicht, erfährt niemand."""
    if not isinstance(code, str) or not CODE.match(code):
        return None
    f = db.execute("SELECT * FROM context_cards WHERE typ='card' AND code=?", (code,)).fetchone()
    r = _row(f) if f else None
    k = _live(db, r)
    opens = _opens(db, k["doc"], who, assistant_row) if k else []
    if not opens:
        return None
    if count:
        with _LOCK:
            db.execute("INSERT INTO context_scans (card, day, n) VALUES (?,?,1) ON CONFLICT(card, day) DO UPDATE SET n=n+1",
                       (r["id"], now()[:10]))
            db.commit()
    kd, cd = k["doc"], r["doc"]
    return {"card": {"id": r["id"], "rev": r["rev"], "title": cd["title"],
                     "values": [{"key": x, "title": v["title"], "value": cd["values"][x], "show": bool(v.get("show"))}
                                for x, v in kd["keys"].items() if x in cd["values"]]},
            "kind": {"id": kd["id"], "rev": k["rev"], "title": kd["title"], "instruction": kd.get("instruction", ""),
                     "greeting": kd.get("greeting", ""), "rescan_hours": kd.get("rescan_hours", 0)},
            "assistants": opens}


def still(db, cid, aid, who, assistant_row, code=None):
    """Die Fassung der Karte, solange sie für diese Person und diesen Assistenten gilt, sonst 0.
    0.65.0 (RFC-0165): mit `code` nur, wenn das noch ihr Code ist."""
    r = living(db, "card", cid)
    k = _live(db, r)
    ok = bool(k) and (code is None or code == r["code"]) \
        and any(a["id"] == aid for a in _opens(db, k["doc"], who, assistant_row))
    return r["rev"] if ok else 0


class Pace:
    """Höchstens n Scans je Person und Minute -- im Speicher, nirgends geschrieben."""

    def __init__(self, n=30, span=60):
        self.n, self.span, self.seen, self.lock = n, span, {}, threading.Lock()

    def ok(self, uid):
        t = time.monotonic()
        with self.lock:
            if len(self.seen) > 5000:
                self.seen = {k: v for k, v in self.seen.items() if v and t - v[-1] < self.span}
            have = [x for x in self.seen.get(uid, ()) if t - x < self.span]
            if len(have) >= self.n:
                self.seen[uid] = have
                return False
            self.seen[uid] = have + [t]
            return True
