"""Fehler melden (RFC-0077 §17, D20).

Wer ein Asset sieht, darf einen Fehler daran melden. Der Urheber liest und
beantwortet die Meldungen zu seinen Einträgen, der Betreiber alle. Wer gemeldet
hat, sieht nur der Betreiber. Eine Meldung ändert nie selbst einen Eintrag.

Ohne Anmeldung geht es nur, wenn der Betreiber es einschaltet, und dann mit
Obergrenzen je Asset und je Tag statt mit gespeicherten Adressen.
"""
import time

import db

KINDS = {"content": "Inhalt falsch", "file": "Datei defekt oder fehlt", "language": "Sprache oder Übersetzung",
         "rights": "Rechte oder Datenschutz", "other": "Sonstiges"}
STATES = {"open": "offen", "resolved": "behoben", "rejected": "kein Fehler"}
TEXT_MAX = 2000
ANON_PER_ASSET, ANON_PER_DAY, OPEN_PER_USER = 10, 100, 20


def public_on(M):
    return M.settings().get("reports_public") == "on"


def add(M, a, kind, text, by):
    """by = "" heißt: ohne Anmeldung (der Aufrufer hat public_on geprüft)."""
    text = str(text or "").strip()
    if kind not in KINDS:
        raise db.Refused(400, f"kind ist eines von {', '.join(KINDS)}.")
    if len(text) < 5:
        raise db.Refused(400, "Bitte kurz beschreiben, was nicht stimmt.")
    if len(text) > TEXT_MAX:
        raise db.Refused(400, f"text hat {len(text)} Zeichen, höchstens {TEXT_MAX}.")
    with M.lock:
        one = lambda sql, *args: M._q(sql, args)[0]["n"]                             # noqa: E731
        if by:
            full = one("SELECT count(*) n FROM report WHERE by=? AND state='open'", by) >= OPEN_PER_USER
        else:
            full = (one("SELECT count(*) n FROM report WHERE by='' AND state='open' AND asset=?", a["id"])
                    >= ANON_PER_ASSET
                    or one("SELECT count(*) n FROM report WHERE by='' AND at>?", time.time() - 86400) >= ANON_PER_DAY)
        if full:
            raise db.Refused(429, "Es liegen schon viele offene Meldungen vor. Bitte später noch einmal.")
        M._x([("INSERT INTO report(asset, version, kind, text, by, at, state, answer) VALUES (?,?,?,?,?,?,'open','')",
               (a["id"], a.get("live") or "", kind, text, by, time.time()))])
        rid = one("SELECT max(id) n FROM report")
    M.event("report", a["id"], a.get("live") or "", principal=by or "anonymous", detail=f"{kind} #{rid}")
    return rid


def find(M, state=None, asset=None, vendor=None):
    sql, args = ("SELECT r.*, a.vendor FROM report r JOIN asset a ON a.id=r.asset WHERE 1=1"), []
    for col, v in (("r.state", state), ("r.asset", asset), ("a.vendor", vendor)):
        if v:
            sql += f" AND {col}=?"
            args.append(v)
    return M._q(sql + " ORDER BY r.id DESC", args)


def get(M, rid):
    return next((r for r in find(M) if str(r["id"]) == str(rid)), None)


def decide(M, rid, state, answer, by):
    if state not in STATES:
        raise db.Refused(400, f"state ist eines von {', '.join(STATES)}.")
    answer = str(answer or "").strip()
    if len(answer) > TEXT_MAX:
        raise db.Refused(400, f"answer: höchstens {TEXT_MAX} Zeichen.")
    if state == "rejected" and not answer:
        raise db.Refused(400, "„Kein Fehler“ braucht eine Begründung (answer).")
    r = get(M, rid)
    M._x([("UPDATE report SET state=?, answer=?, decided_by=?, decided_at=? WHERE id=?",
           (state, answer, by, time.time(), r["id"]))])
    M.event("report-" + state, r["asset"], principal=by, detail=f"#{r['id']}")
