"""Wissen in beide Richtungen (RFC-0157 §5). Jeder Text hat genau ein Zuhause:

- Quelle: eine Wiki-Seite gehört dem Wiki, die App hält eine Abschrift mit Datum und Revision.
- Einträge gehören der App; ins Wiki gehen sie auf Knopfdruck, je Kategorie eine Seite. Was dort
  jemand ändert, kommt als Vorschlag zurück und gilt erst, wenn ein Gastgeber ihn übernimmt.
"""
import difflib
import hashlib
import json
import secrets

import answer as ans
import wikitext as wt
from store import Problem, day, dumps, norm, now, text_of
from wiki import MAX_PAGES, Refused

MAX_LINKS, MAX_PASSAGES, STALE_DAYS = 40, 2000, 30
OTHER = "Weitere Fragen"


# --------------------------------------------------------------- Quellen
def links(s, pid):
    out = s.rows("SELECT * FROM wiki_links WHERE persona=? ORDER BY id", pid)
    for x in out:
        x["pages"] = s.rows("SELECT * FROM wiki_pages WHERE link=? ORDER BY path", x["id"])
        x["stale"] = x["at"][:10] < day(-STALE_DAYS)
    return out


def link(s, pid, lid):
    r = next((x for x in links(s, pid) if str(x["id"]) == str(lid)), None)
    if not r:
        raise Problem(404, "Diese Quelle gibt es nicht (mehr).")
    return r


def passages(s, pid):
    """Alle Ausschnitte. Eine Seite, die über zwei Quellen kommt, zählt einmal, die jüngere Abschrift."""
    out, seen = [], {}
    for r in s.rows("SELECT a.id, a.head, a.text, p.link, p.path, p.title, p.url, p.revision, p.at, l.system, l.store "
                    "FROM wiki_passages a JOIN wiki_pages p ON p.link=a.link AND p.path=a.path "
                    "JOIN wiki_links l ON l.id=a.link WHERE l.persona=? ORDER BY p.at DESC, a.id", pid):
        if seen.setdefault((r["system"], r["store"], r["path"]), r["link"]) == r["link"]:
            r["label"] = r["title"] + (f" › {r['head']}" if r["head"] else "")
            out.append(r)
    return out


def fetch(book, path, base, own_paths, empty=False):
    """Liest alle Seiten unter `path`. → ([Seite mit Ausschnitten], [Satz, warum eine fehlt])"""
    todo, left = book.pages(path), []
    if not todo and not empty:
        raise Problem(404, "Dort gibt es keine Seite, die Sie lesen dürfen.")
    if len(todo) > MAX_PAGES:
        raise Problem(422, f"Das sind {len(todo)} Seiten, höchstens {MAX_PAGES} gehen. Bitte ein Kapitel oder einzelne "
                           "Seiten wählen.")
    out, got = [], book.read_all([p for p, _ in todo])
    for p, title in todo:
        d = got[p]
        if isinstance(d, Refused):
            left.append(("fehler", p, f"„{title}“: {d}"))
        elif p in own_paths or wt.is_ours(d["text"], base):
            left.append(("eigen", p, f"„{title}“ stammt von einer Persona und kann keine Quelle sein."))
        else:
            md = wt.from_html(d["text"]) if d["format"] == "html" else d["text"]
            out.append({**d, "path": p, "passages": wt.passages(md)})
    return out, left


def own_paths(s, system, store):
    return {r["path"] for r in s.rows("SELECT o.path FROM wiki_out o JOIN wiki_target t ON t.persona=o.persona "
                                      "WHERE t.system=? AND t.store=?", system, store)}


def keep_pages(s, lid, pages, drop):
    """Ersetzt die Abschriften dieser Seiten; `drop` sind Pfade, die es nicht mehr gibt."""
    for path in [p["path"] for p in pages] + list(drop):
        for t in ("wiki_pages", "wiki_passages"):
            s.db.execute(f"DELETE FROM {t} WHERE link=? AND path=?", (lid, path))
    for p in pages:
        url = p["url"] if p["url"].startswith(("https://", "http://")) else ""
        s.db.execute("INSERT INTO wiki_pages VALUES(?,?,?,?,?,?)", (lid, p["path"], p["title"][:300], url, p["revision"], now()))
        s.db.executemany("INSERT INTO wiki_passages(link, path, head, text) VALUES(?,?,?,?)",
                         [(lid, p["path"], h[:300], t) for h, t in p["passages"]])
    pid = s.one("SELECT persona FROM wiki_links WHERE id=?", lid)["persona"]
    n = s.one("SELECT COUNT(*) n FROM wiki_passages WHERE link IN (SELECT id FROM wiki_links WHERE persona=?)", pid)["n"]
    if n > MAX_PASSAGES:
        raise Problem(422, f"Mit diesen Seiten hätte die Persona {n} Ausschnitte, höchstens {MAX_PASSAGES} gehen. Bitte "
                           "weniger Seiten verknüpfen.")


def add_link(s, way, assertion, pid, system, store, book_title, path, uid, base):
    if s.one("SELECT 1 FROM wiki_links WHERE persona=? AND system=? AND store=? AND path=?", pid, system, store, path):
        raise Problem(409, "Diese Quelle ist schon verknüpft.")
    if s.one("SELECT COUNT(*) n FROM wiki_links WHERE persona=?", pid)["n"] >= MAX_LINKS:
        raise Problem(422, f"Mehr als {MAX_LINKS} Quellen je Persona gehen nicht.")
    with way.open(assertion, system, store) as b:
        pages, left = fetch(b, path, base, own_paths(s, system, store))
    if not pages:
        raise Problem(422, "Nichts verknüpft. " + " ".join(t for _, _, t in left))
    parts = [x for x in path.split("/") if x]
    single = len(pages) == 1 and pages[0]["path"] == path
    title = pages[0]["title"] if single else book_title if not parts else f"{book_title}, Kapitel {parts[0]}"
    with s.tx():
        lid = s.db.execute("INSERT INTO wiki_links(persona, system, store, book, path, title, uid, at, note) "
                           "VALUES(?,?,?,?,?,?,?,?,?)", (pid, system, store, book_title[:200], path, title[:300], uid, now(),
                                                         " ".join(t for _, _, t in left)[:1000])).lastrowid
        keep_pages(s, lid, pages, [])
    return lid


def refresh(s, way, assertion, pid, lid, base):
    """Neu lesen. Eine Seite verschwindet hier nur, wenn das Wiki sie nicht mehr aufführt; kann es
    gerade nicht antworten, bleibt die alte Abschrift stehen."""
    x = link(s, pid, lid)
    with way.open(assertion, x["system"], x["store"]) as b:
        pages, left = fetch(b, x["path"], base, own_paths(s, x["system"], x["store"]), True)
    kept = {p for why, p, _ in left if why == "fehler"}
    have = {p["path"]: p["revision"] for p in x["pages"]}
    gone = set(have) - {p["path"] for p in pages} - kept
    with s.tx():
        if not s.one("SELECT 1 FROM wiki_links WHERE id=?", x["id"]):
            raise Problem(404, "Diese Quelle wurde inzwischen entfernt.")
        keep_pages(s, x["id"], pages, gone)
        s.db.execute("UPDATE wiki_links SET at=?, note=? WHERE id=?", (now(), " ".join(t for _, _, t in left)[:1000], x["id"]))
    changed = sum(have.get(p["path"]) != p["revision"] for p in pages)
    return f"{len(pages)} Seiten gelesen, {changed} davon neu oder geändert, {len(gone)} weggefallen."


def drop_link(s, pid, lid):
    x = link(s, pid, lid)
    with s.tx():
        for t in ("wiki_pages", "wiki_passages"):
            s.db.execute(f"DELETE FROM {t} WHERE link=?", (x["id"],))
        s.db.execute("DELETE FROM wiki_links WHERE id=?", (x["id"],))


def moved_on(s, pid, ref):
    """Steht die Seite, aus der ein Eintrag stammt, inzwischen in einer anderen Fassung da?"""
    r = s.one("SELECT p.revision FROM wiki_pages p JOIN wiki_links l ON l.id=p.link WHERE l.persona=? AND l.system=? AND "
              "l.store=? AND p.path=? ORDER BY p.at DESC", pid, ref.get("system"), ref.get("store"), ref.get("path"))
    return bool(r) and r["revision"] != ref.get("revision")


# ---------------------------------------------------------- Ziel im Wiki
def target(s, pid):
    return s.one("SELECT * FROM wiki_target WHERE persona=?", pid)


def set_target(s, pid, system, store, book, uid, with_open):
    with s.tx():
        old = target(s, pid)
        if old and (old["system"], old["store"]) != (system, store):
            drop_target(s, pid)
        s.db.execute("INSERT OR REPLACE INTO wiki_target VALUES(?,?,?,?,?,?,?)",
                     (pid, system, store, book[:200], uid, now(), int(with_open)))


def drop_target(s, pid):
    with s.tx():
        for t in ("wiki_target", "wiki_out", "wiki_proposals"):
            s.db.execute(f"DELETE FROM {t} WHERE persona=?", (pid,))


def category_titles(p):
    """{Kennung: „Arbeit mit SAP – Rückmeldung“}, in der Reihenfolge von BDT."""
    iv = ans.as_dict(p["payload"].get("interview"))
    cats = {ans.as_text(c.get("id")): c for c in iv.get("categories") or [] if isinstance(c, dict)} \
        if isinstance(iv.get("categories"), list) else {}
    out = {}
    for cid in cats:
        names, at, seen = [], cid, set()
        while at in cats and at not in seen:
            seen.add(at)
            names.insert(0, ans.as_text(cats[at].get("name")) or at)
            at = ans.as_text(cats[at].get("parentId"))
        if cid:
            out[cid] = " – ".join(names)
    return out


def wanted(s, p, with_open):
    """[(Kategorie, Seitentitel, Einträge)] -- was im Wiki stehen soll. Eine Folgefrage steht unter
    ihrer Elternfrage, auch wenn sie selbst in einer anderen Kategorie liegt."""
    ok = ("confirmed", "open") if with_open else ("confirmed",)
    rows = [r for r in s.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", p["id"]) if r["status"] in ok]
    ids, kids = {r["id"]: r for r in rows}, {}
    for r in rows:
        if r["parent"] in ids:
            kids.setdefault(r["parent"], []).append(r)
    titles, pages, seen = category_titles(p), {}, set()

    def put(r, into, follow):
        if r["id"] in seen:
            return
        seen.add(r["id"])
        into.append({"id": r["id"], "question": r["question"], "answer": r["answer"], "follow": follow})
        for k in kids.get(r["id"], []):
            put(k, into, True)
    # Der zweite Durchgang holt Einträge, deren Eltern im Kreis aufeinander zeigen.
    for r in [r for r in rows if r["parent"] not in ids] + rows:
        cat = r["category"] if r["category"] in titles else ""
        put(r, pages.setdefault(cat, []), False)
    out, used = [], set()
    for cat, name in [*titles.items(), ("", OTHER)]:
        if pages.get(cat):
            title = f"{wt.flat(p['name'])} – {name}"[:200]
            if wt.slug(title) in used:
                title += " " + str(len(used) + 1)
            used.add(wt.slug(title))
            out.append((cat, title, pages[cat]))
    return out


def differences(page_items, base, ours, find):
    """Was im Wiki anders steht als geschrieben. `base`: geschrieben, `ours`: heute in der App, beide
    {id: (Frage, Antwort)}; `find(Frage)` → id eines Eintrags mit dieser Frage oder ''."""
    out, there, parent = [], set(), ""
    ids = {e["id"] for e in page_items if e["id"]}
    for e in page_items:
        eid = e["id"]
        if not eid:                     # der Verweis ist weg: dieselbe Frage ist derselbe Eintrag
            eid = find(e["question"])
            eid = "" if eid in ids or eid in there else eid
        there.add(eid)
        parent = eid if e["level"] == 2 else parent
        mine = (wt.flat(e["question"]), wt.flat(e["answer"]))
        if eid and mine in (base.get(eid), ours.get(eid)):
            continue
        if eid in ours:
            kind = "change" if mine[1] else "gone"
            if not mine[1] and (not ours[eid][1] or mine[0] != ours[eid][0] and mine[0] != (base.get(eid) or ("",))[0]):
                continue                # eine offene Frage bleibt offen
        elif mine[1]:
            kind = "new"
        else:
            continue
        out.append({"kind": kind, "entry": eid if eid in ours else "", "question": e["question"], "answer": e["answer"],
                    "parent": parent if e["level"] == 3 and parent != eid else ""})
    for eid, was in base.items():
        if eid not in there and was[1] and eid in ours and ours[eid][1]:
            out.append({"kind": "gone", "entry": eid, "question": was[0], "answer": "", "parent": ""})
    return out


def key_of(d):
    return hashlib.sha256(dumps([d["kind"], d["entry"] or norm(d["question"]), wt.flat(d["question"]),
                                 wt.flat(d["answer"])]).encode()).hexdigest()


def reconcile(s, way, assertion, p, base_url):
    """Liest die geschriebenen Seiten, legt Vorschläge an und sagt, was ein Schreiben änderte."""
    t = target(s, p["id"])
    if not t:
        raise Problem(422, "Zuerst ein Buch wählen.")
    outs = {o["category"]: o for o in s.rows("SELECT * FROM wiki_out WHERE persona=?", p["id"])}
    with way.open(assertion, t["system"], t["store"]) as b:
        listed = {path for path, _ in b.pages()}
        got = b.read_all([o["path"] for o in outs.values() if o["path"] in listed])
    want = wanted(s, p, t["open"])
    want += [(c, o["title"], []) for c, o in outs.items() if c not in {w[0] for w in want}]
    rows = {r["id"]: r for r in s.rows("SELECT * FROM entries WHERE persona=?", p["id"])}
    trip = lambda items: {e["id"]: (wt.flat(e["question"]), wt.flat(e["answer"])) for e in  # noqa: E731
                          wt.read_page(wt.page(p["name"], base_url, p["id"], items), base_url, p["id"])}
    ours = trip([{"id": i, "question": r["question"], "answer": r["answer"], "follow": 0} for i, r in rows.items()
                 if r["status"] in ("confirmed", "open")])
    by_question = {}
    for i, r in rows.items():
        by_question.setdefault(r["norm"], i)
    plan = []
    with s.tx():
        s.db.execute("DELETE FROM wiki_proposals WHERE persona=? AND state='open'", (p["id"],))
        no = {r["key"] for r in s.rows("SELECT key FROM wiki_proposals WHERE persona=?", p["id"])}
        for cat, title, items in want:
            o = outs.get(cat)
            page = got.get(o["path"]) if o else None
            x = {"category": cat, "title": title, "state": "new", "revision": "", "diff": [], "human": False, "open": 0,
                 "url": "", "count": len(items), "why": ""}
            plan.append(x)
            if page is None:
                if not items:
                    s.db.execute("DELETE FROM wiki_out WHERE persona=? AND category=?", (p["id"], cat))
                    plan.pop()
                continue
            if isinstance(page, Refused):
                x.update(state="blocked", why=str(page))
                continue
            x.update(url=page["url"], revision=page["revision"], human=page["revision"] != o["revision"])
            if page["format"] != "markdown":
                x.update(state="blocked", why="Die Seite enthält inzwischen Gestaltung, die beim Schreiben verloren ginge, "
                                              "etwa eine Tabelle oder einen Kasten. Die App liest und schreibt sie nicht mehr.")
                continue
            written = json.loads(o["entries"])
            found = wt.read_page(page["text"], base_url, p["id"])
            if x["human"]:
                for d in differences(found, trip(written), ours, lambda q: by_question.get(norm(q), "")):
                    k = key_of(d)
                    if k in no:
                        continue
                    no.add(k)
                    x["open"] += 1
                    s.db.execute("INSERT INTO wiki_proposals(persona, category, kind, entry, parent, question, answer, who, "
                                 "url, at, state, key) VALUES(?,?,?,?,?,?,?,?,?,?,'open',?)",
                                 (p["id"], cat, d["kind"], d["entry"], d["parent"], d["question"], d["answer"], page["by"],
                                  page["url"], now(), k))
            own = base_url + "/p/"
            a = [y for y in wt.plain(page["text"], own).split("\n") if y.strip()]
            b_ = [y for y in wt.plain(wt.page(p["name"], base_url, p["id"], items), own).split("\n") if y.strip()]
            if wt.flat(" ".join(a)) == wt.flat(" ".join(b_)) and page["title"] == title:
                x["state"] = "same"
                s.db.execute("UPDATE wiki_out SET revision=?, entries=? WHERE persona=? AND category=?",
                             (page["revision"], dumps(items), p["id"], cat))
                continue
            x["state"] = "waiting" if x["open"] else "change"
            x["diff"] = [y for y in difflib.unified_diff(a, b_, lineterm="", n=0)
                         if not y.startswith(("---", "+++", "@@"))]
            if page["title"] != title:
                x["diff"][:0] = ["-Titel: " + page["title"], "+Titel: " + title]
    return plan


def write_pages(s, way, assertion, p, base_url, chosen):
    """Schreibt die gewählten Kategorien, jede nur auf dem Stand, den die Person gesehen hat.
    `chosen`: {Kategorie: Revision oder '' für neu}. → [(Titel, '' oder warum nicht)]"""
    t = target(s, p["id"])
    if not t:
        raise Problem(422, "Zuerst ein Buch wählen.")
    outs = {o["category"]: o for o in s.rows("SELECT * FROM wiki_out WHERE persona=?", p["id"])}
    want = {c: (title, items) for c, title, items in wanted(s, p, t["open"])}
    done = []
    with way.open(assertion, t["system"], t["store"]) as b:
        for cat, rev in chosen.items():
            o = outs.get(cat)
            if cat not in want and not o:
                continue
            title, items = want.get(cat) or (o["title"], [])
            if s.one("SELECT 1 FROM wiki_proposals WHERE persona=? AND category=? AND state='open'", p["id"], cat):
                done.append((title, "Dort warten noch Vorschläge."))
                continue
            path = o["path"] if o and rev else "/" + wt.slug(title)
            try:
                path, new_rev = b.write(path, title, wt.page(p["name"], base_url, p["id"], items), rev)
            except Refused as e:
                done.append((title, str(e)))
                continue
            with s.tx():
                s.db.execute("INSERT OR REPLACE INTO wiki_out VALUES(?,?,?,?,?,?,?)",
                             (p["id"], cat, path, title, new_rev, dumps(items), now()))
            done.append((title, ""))
    return done


# ------------------------------------------------------------ Vorschläge
def proposals(s, pid):
    return s.rows("SELECT * FROM wiki_proposals WHERE persona=? AND state='open' ORDER BY id", pid)


def decide(s, pid, n, take, rev, me):
    with s.tx():
        d = s.one("SELECT * FROM wiki_proposals WHERE persona=? AND id=? AND state='open'", pid, n)
        if not d:
            raise Problem(404, "Über diesen Vorschlag ist schon entschieden.")
        if not take:
            # Nur der Fingerabdruck bleibt, damit derselbe Vorschlag nicht wiederkommt.
            s.db.execute("UPDATE wiki_proposals SET state='rejected', question='', answer='', who='', url='' WHERE id=?",
                         (d["id"],))
            return
        eid, row = d["entry"], s.entry_row(pid, d["entry"]) if d["entry"] else None
        if d["kind"] == "gone":
            s.edit(pid, eid, rev, me, status="withdrawn")
        else:
            f = {"question": text_of(d["question"], "Die Frage", need=True), "answer": text_of(d["answer"], "Die Antwort", need=True),
                 "status": "confirmed", "origin": "wiki", "author": me}
            if row:
                s.edit(pid, eid, rev, me, **f)
            else:
                eid = "w-" + secrets.token_hex(8)
                s.write_entry(pid, eid, {**f, "category": d["category"], "parent": d["parent"]
                                         if s.entry_row(pid, d["parent"]) else ""}, me)
        # Ab jetzt ist das der gemeinsame Stand; sonst käme derselbe Text nach der nächsten Änderung wieder.
        o = s.one("SELECT entries FROM wiki_out WHERE persona=? AND category=?", pid, d["category"])
        if o:
            items = [e for e in json.loads(o["entries"]) if e["id"] != eid]
            if d["kind"] != "gone":
                items.append({"id": eid, "question": d["question"], "answer": d["answer"], "follow": bool(d["parent"])})
            s.db.execute("UPDATE wiki_out SET entries=? WHERE persona=? AND category=?", (dumps(items), pid, d["category"]))
        s.db.execute("DELETE FROM wiki_proposals WHERE id=?", (d["id"],))
