"""Kommentare und Stimmen an Einträgen (RFC-0158 §7, §8.2).

Nur für Angemeldete, nur an Einträgen, nur mit dem Schalter „Kommentare und Stimmen“. Wer einen Eintrag
nicht sehen darf, erfährt auch hier nichts von ihm (der Aufrufer hat access.can_see geprüft; `news`
prüft selbst). Stimmen haben keine Namen: nicht auf der Seite, nicht im Protokoll, auch nicht für den Betreiber.
"""
import time
from urllib.parse import quote

import access
import db
import entries
import people

TEXT_MAX = 2000
PER_HOUR, PER_ENTRY = 30, 500
CHAT_LAST = 10


def on(M):
    return M.settings().get("talk") == "on"


# --------------------------------------------------------------- Varianten ---
def variants(M, a):
    """[(Prüfsumme, Name, Beschriftung)]: die HTML-Dateien der geltenden Fassung, wenn es mehrere sind."""
    doc = entries.live_doc(M, a)
    got = [(sha, name, label) for name, ext, sha, label, _i in (entries.files_of(M, a["id"], doc) if doc else []) if ext == "html"]
    return got if len(got) > 1 else []


def variant_name(v, lang):
    return db.resolve({k: {"title": x} for k, x in v[2].items()}, lang).get("title") or v[1].rsplit(".", 1)[0]


# -------------------------------------------------------------- Kommentare ---
def is_author(M, p, a):
    """Gehört der Eintrag dieser Person (oder dem Urheber, für den sie arbeitet)?"""
    return bool(a.get("vendor")) and a["vendor"] in {v["id"] for v in entries.vendors_of(M, p)}


def comments(M, p, a):
    """Was diese Person davon lesen darf, das Älteste zuerst. Verborgenes sehen nur, wer es schrieb und
    wer es verbergen darf."""
    boss = access.is_admin(p) or is_author(M, p, a)
    return [r for r in M._q("SELECT * FROM comment WHERE asset=? ORDER BY id", (a["id"],))
            if not r["hidden"] or boss or r["by"] == p["user"]]


def may(M, p, a, c):
    """Was diese Person mit einem Kommentar tun darf."""
    admin, author, mine = access.is_admin(p), is_author(M, p, a), c["by"] == p["user"]
    out = {"edit", "delete"} if mine else {"delete"} if admin else set()
    if c["hidden"]:
        # was der Betreiber verbirgt, zeigt nur er wieder
        return out | ({"show"} if admin or (author and c["hidden"] == "author") else set())
    return out | ({"hide"} if (admin or author) and not mine else set())


def _text(text):
    text = str(text or "").replace("\r\n", "\n").strip()
    if not text:
        raise db.Refused(400, "Der Kommentar ist leer.")
    if len(text) > TEXT_MAX:
        raise db.Refused(400, f"Der Kommentar hat {len(text)} Zeichen, höchstens {TEXT_MAX}.")
    return text


def add(M, p, a, text, variant=""):
    text, now = _text(text), time.time()
    if variant and variant not in {v[0] for v in variants(M, a)}:
        raise db.Refused(409, "Diese Variante gehört nicht mehr zur geltenden Fassung. Bitte die Seite neu laden.")
    with M.lock:
        n = lambda sql, *args: M._q(sql, args)[0]["n"]                               # noqa: E731
        if n("SELECT count(*) n FROM comment WHERE by=? AND at>?", p["user"], now - 3600) >= PER_HOUR:
            raise db.Refused(429, f"Höchstens {PER_HOUR} Kommentare in der Stunde. Bitte später noch einmal.")
        if n("SELECT count(*) n FROM comment WHERE asset=?", a["id"]) >= PER_ENTRY:
            raise db.Refused(429, f"Dieser Eintrag hat schon {PER_ENTRY} Kommentare.")
        M._x([("INSERT INTO comment(asset, version, variant, text, by, at) VALUES (?,?,?,?,?,?)",
               (a["id"], a["live"], variant, text, p["user"], now))])
        cid = n("SELECT max(id) n FROM comment")
    M.event("comment", a["id"], a["live"], principal=p["user"], detail=f"#{cid}")
    seen(M, p, a)
    return cid


def change(M, p, a, cid, what, text=None):
    """edit, delete, hide, show. Was jemand nicht darf, gibt es für ihn nicht."""
    c = next((x for x in comments(M, p, a) if str(x["id"]) == str(cid)), None)
    if not c or what not in may(M, p, a, c):
        raise db.Refused(404, "Diesen Kommentar gibt es nicht.")
    if what == "edit":
        text = _text(text)
        if text == c["text"]:
            return
        M._x([("UPDATE comment SET text=?, edited_at=? WHERE id=?", (text, time.time(), c["id"]))])
    elif what == "delete":
        M._x([("DELETE FROM comment WHERE id=?", (c["id"],))])
    else:
        by = "" if what == "show" else "operator" if access.is_admin(p) else "author"
        M._x([("UPDATE comment SET hidden=? WHERE id=?", (by, c["id"]))])
    M.event("comment-" + what, a["id"], c["version"], principal=p["user"], detail=f"#{c['id']}")


# ----------------------------------------------------------------- Stimmen ---
def vote(M, p, a, kind, value):
    """kind: like (value 1 oder leer) | variant (Prüfsumme oder leer = zurücknehmen). Kein Ereignis: Stimmen sind ohne Namen."""
    if kind == "variant" and value and value not in {v[0] for v in variants(M, a)}:
        raise db.Refused(409, "Diese Variante gehört nicht mehr zur geltenden Fassung. Bitte die Seite neu laden.")
    if value:
        M._x([("INSERT INTO vote(asset, principal, kind, value) VALUES (?,?,?,?) ON CONFLICT(asset, principal, kind) DO "
               "UPDATE SET value=excluded.value", (a["id"], p["user"], kind, value))])
    else:
        M._x([("DELETE FROM vote WHERE asset=? AND principal=? AND kind=?", (a["id"], p["user"], kind))])


def votes(M, p, a):
    """{likes, liked, variants: {Prüfsumme: Zahl}, chosen, old: Stimmen für Dateien früherer Fassungen}"""
    rows = M._q("SELECT principal, kind, value FROM vote WHERE asset=?", (a["id"],))
    now = {v[0]: 0 for v in variants(M, a)}
    out = {"likes": 0, "liked": False, "variants": now, "chosen": "", "old": 0}
    for r in rows:
        me = r["principal"] == p["user"]
        if r["kind"] == "like":
            out["likes"] += 1
            out["liked"] |= me
        elif r["value"] in now:
            now[r["value"]] += 1
            out["chosen"] = r["value"] if me else out["chosen"]
        else:
            out["old"] += 1
    return out


def counts(M):
    """{Eintrag: (Gefällt mir, Kommentare)} für die Kacheln."""
    likes = {r["asset"]: r["n"] for r in M._q("SELECT asset, count(*) n FROM vote WHERE kind='like' GROUP BY asset")}
    said = {r["asset"]: r["n"] for r in M._q("SELECT asset, count(*) n FROM comment WHERE hidden='' GROUP BY asset")}
    return {k: (likes.get(k, 0), said.get(k, 0)) for k in {*likes, *said}}


# ------------------------------------------------------------- Neuigkeiten ---
def involved(M, p, a):
    """Wen ein neuer Kommentar angeht: Autor, Ansprechpartner, wer selbst geschrieben hat."""
    return (is_author(M, p, a) or any(x.get("user") == p["user"] for x in people.contacts_of(M, a["id"], entries.live_doc(M, a)))
            or bool(M._q("SELECT 1 FROM comment WHERE asset=? AND by=? LIMIT 1", (a["id"], p["user"]))))


def news(M, p):
    """[(Eintrag, Zahl)]: neue Kommentare anderer, an Einträgen, die diese Person angehen und die sie JETZT sieht."""
    if p["anon"] or not on(M):
        return []
    out = []
    for r in M._q("SELECT c.asset, count(*) n FROM comment c LEFT JOIN talk_seen s ON s.asset=c.asset AND s.principal=? "
                  "WHERE c.by<>? AND c.hidden='' AND c.id > coalesce(s.top, 0) GROUP BY c.asset ORDER BY max(c.id) DESC",
                  (p["user"], p["user"])):
        a = M.asset(r["asset"])
        if a and involved(M, p, a) and access.can_see(p, a, M.entitlements(a["id"])):
            out.append((a, r["n"]))
    return out


def seen(M, p, a):
    """Bis hierher gelesen. Gemerkt wird das nur bei denen, die es angeht: Wer sonst etwas ansieht, bleibt unvermerkt."""
    # -> bis wohin sie vorher gelesen hatte, oder None, wenn es sie nichts angeht
    if not involved(M, p, a):
        return None
    top = M._q("SELECT max(id) n FROM comment WHERE asset=?", (a["id"],))[0]["n"] or 0
    have = M._q("SELECT top FROM talk_seen WHERE asset=? AND principal=?", (a["id"], p["user"]))
    before = have[0]["top"] if have else 0
    if top > before:
        M._x([("INSERT INTO talk_seen(asset, principal, top) VALUES (?,?,?) ON CONFLICT(asset, principal) DO UPDATE SET "
               "top=max(top, excluded.top)", (a["id"], p["user"], top))])
    return before


# ------------------------------------------------------------------- Lesen ---
def shown_name(known, user):
    """Der Anzeigename ist frei wählbar: Tragen ihn zwei, steht der Anmeldename dabei."""
    name = known.get(user, user)
    twin = any(n.casefold() == name.casefold() and u != user for u, n in known.items())
    return people.label(user, name) if twin else name


def view(M, p, a, lang, last=None):
    """Für die Schnittstelle und den Chat: Zahlen und Kommentare, ohne Anmeldenamen."""
    known, vs, v = people.names(M), variants(M, a), votes(M, p, a)
    name = {x[0]: variant_name(x, lang) for x in vs}
    said = [c for c in comments(M, p, a) if not c["hidden"]]
    day = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))              # noqa: E731
    return {"likes": v["likes"], "variants": [{"sha256": k, "name": name[k], "votes": n} for k, n in v["variants"].items()],
            "comment_count": len(said),
            "comments": [{"id": c["id"], "name": shown_name(known, c["by"]), "at": day(c["at"]), "edited": bool(c["edited_at"]),
                          "version": c["version"], "variant": name.get(c["variant"]) if c["variant"] else None, "text": c["text"]}
                         for c in (said[-last:] if last else said)]}


# --------------------------------------------------------------- Absenden ---
def post(h, M, p, aid, form, scan, again):
    """POST /my/assets/<id>/talk. again(Satz, Status, Getipptes) zeigt die Seite noch einmal mit dem Text."""
    a = M.asset(aid)
    if not on(M) or not a or a["type"] != "entry" or not access.can_see(p, a, M.entitlements(aid)):
        return h.not_found()
    one = lambda k: form.get(k) if isinstance(form.get(k), str) else ""              # noqa: E731
    what, text = one("do"), one("text")
    ctx = h.ctx(p, "/my", f"/my/assets/{quote(aid)}", "")
    n = one("page")
    to = f"/my/assets/{quote(aid)}" + (f"/preview?v={n}" if n.isdigit() and len(n) < 4 else "")
    mark = "talk"
    try:
        if what in ("add", "edit"):
            scan(text)
        if what == "add":
            mark = f"c{add(M, p, a, text, one('variant'))}"
        elif what in ("edit", "delete", "hide", "show"):
            change(M, p, a, one("id"), what, text)
            mark = "talk" if what == "delete" else f"c{int(one('id'))}"
        elif what == "like":
            vote(M, p, a, "like", "1" if one("value") else "")
            mark = ""
        elif what == "variant":
            vote(M, p, a, "variant", one("value"))
        else:
            return h.not_found()
    except db.Refused as e:
        if what in ("add", "edit") and e.status != 404:
            return again(ctx, a, str(e), e.status, {"id": one("id") if what == "edit" else "", "text": text, "variant": one("variant")})
        return h.send(303, "", extra={"Location": f"{to}{'&' if '?' in to else '?'}err=1&m=" + quote(str(e))})
    return h.send(303, "", extra={"Location": to + (f"#{mark}" if mark else "")})
