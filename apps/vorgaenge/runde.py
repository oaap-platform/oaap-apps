"""Die Teamrunde an der Tafel (RFC-0163 Teile 1 und 2): Tagesordnung, Karte ändern, fertig melden, Runde abschließen.

Der Server wählt die Karten und zählt, das Modell spricht, ein Mensch bestätigt jede Änderung. Rechte
und Felder kommen von der Tafel (tafel_web.py): Hier steht kein zweiter Maßstab. Zahlen je Person gibt es nicht.
"""
import calendar
import re
import time

import tafel as T
import tafel_web as W
from store import ENDED, Refused, _epoch, _iso

SEIT_TAGE = 7                      # ohne abgeschlossene Runde reicht der Blick so weit zurück
RUNDE_STD = 12                     # älter darf der Beginn beim Abschließen nicht sein
NOTIZ = 80                         # so viel zeigt die Bestätigungskarte ganz
KARTEN = 12
LISTE = 40                         # geänderte Karten in der Antwort beim Abschließen
TITEL = 5                          # Titel je Zahl in „seit der letzten Runde“
TAGE = 14                          # Kalender: „Freitag“ wird nachgeschlagen, nicht gerechnet
WOCHENTAG = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def _tag(t):
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def _ts(day):
    return calendar.timegm(time.strptime(day, "%Y-%m-%d"))


def _datum(day):
    t = time.gmtime(_ts(day))
    return f"{WOCHENTAG[t.tm_wday]}, {time.strftime('%d.%m.%Y', t)}"


def _seit(n):
    return "seit heute" if n < 1 else "seit einem Tag" if n == 1 else f"seit {n} Tagen"


def reasons(who, c, k, b, back):
    """[(Rang, Satz)]: warum diese Karte dran ist. `k` kommt aus card_facts und kennt nur, was die Tafel
    zeigt: Blendet das Team den Termin aus, ist hier nichts überfällig."""
    out = []
    if k.get("overdue"):
        n = max(1, int((_ts(_tag(time.time())) - _ts(c["due"])) // 86400))
        out.append((1, f"überfällig {_seit(n)}"))
    if k.get("too_long"):
        out.append((2, f"{_seit(k['days_in_column'])} in {T.PHASE_LABEL[c['phase']]}"))
    if c["phase"] == "plan" and c["id"] in back and b["settings"]["fields"]["round"] != "hidden":
        out.append((3, "aus Check zurück nach Plan"))
    if c["phase"] == "check":
        out.append((4, "in Check, die Wirkung ist zu beurteilen"))
    if c["phase"] == "suggestion":
        out.append((5, "neuer Vorschlag"))
    # nur wer die Zuständigen sehen darf, erfährt, dass es keine gibt
    if (c["phase"] in ("plan", "do") and not c["responsible"] and not c["assignee"]
            and b["settings"]["fields"]["responsible"] != "hidden" and W.R.can_read_internal(who, c)):
        out.append((6, "niemand ist verantwortlich"))
    return out


def meeting(store, who, wanted=""):
    """Die Tagesordnung einer Tafel. Liest nur und hinterlässt keine Spur."""
    b, liste = W.one_board(store, who, wanted)
    if not b:
        return liste
    now = time.time()
    last = store.boards.meeting(b["id"])
    since = last["ended"] if last else _iso(now - SEIT_TAGE * 86400)
    # was seitdem fertig wurde, auch wenn die Tafel es nicht mehr zeigt
    rows = store.boards.cards(b["id"], now=min(now, _epoch(since) + T.DONE_DAYS * 86400))
    seen = [c for c in rows if W.R.can_see(who, c)]
    names = {p["uid"]: p["name"] for p in store.people()}
    put, moved, back, closed = store.boards.happened(b["id"], [c["id"] for c in seen if W.R.can_read_internal(who, c)],
                                                     since, last["hi"] if last else 0)
    was, offen = {"finished": [], "new": [], "moved": []}, []
    for c in seen:
        ende = c["status"] in ENDED
        # jede Karte zählt einmal
        art = ("finished" if c["status"] == "closed" and (c["id"] in closed if last else c["ended"] >= since) else "" if ende
               else "new" if c["id"] in put else "moved" if c["id"] in moved else "")
        if art:
            was[art].append(c["title"])
        if ende or c["tech"].get("process"):
            continue
        d = W.card_doc(who, c, b, names)
        k = W.card_facts(d, b, _tag(now))
        why = reasons(who, c, k, b, back)
        if why:
            offen.append(((why[0][0], d.get("due", "") if why[0][0] == 1 else "", c["phase_since"], c["number"]), c, d, k, why))
    offen.sort(key=lambda x: x[0])
    agenda = []
    for i, (_, c, d, k, why) in enumerate(offen[:KARTEN], 1):
        x = {"position": i, "number": c["number"], "title": c["title"], "column": c["phase"],
             "column_name": T.PHASE_LABEL[c["phase"]], "why": [s for _, s in why]}
        x.update({f: k[f] for f in ("responsible", "priority", "round") if k.get(f)})
        if k.get("due"):
            x["due"] = _datum(k["due"])
        x["may_change"] = d["darf"]
        if d["darf"] and d["schliessen"] and c["phase"] == "act":
            x["may_finish"] = True
        agenda.append(x)
    out = {"board": {"id": b["id"], "title": b["title"], "unit": b["unit"]}, "since": since[:10],
           "since_text": f"seit der letzten Teamrunde am {_datum(since[:10])}" if last else f"in den letzten {SEIT_TAGE} Tagen",
           "happened": {a: {"count": len(t), "titles": t[:TITEL]} for a, t in was.items()},
           "agenda_count": len(agenda), "agenda": agenda}
    if len(offen) > KARTEN:
        out["not_listed"] = len(offen) - KARTEN
    if len(rows) > len(seen):
        out["hidden_cards"] = len(rows) - len(seen)
    out["dates"] = {_datum(_tag(now + n * 86400)): _tag(now + n * 86400) for n in range(TAGE)}
    out["started"] = _iso(now)
    out["may_close"] = who.may("triage", b["queue"])
    return out


def person(store, who_is, queue, name):
    """Die eine Person dieses Namens unter den Zuständigen des Bereichs. Nie die ähnlichste: Passt keine
    oder passen mehrere, wird abgelehnt, mit den Namen."""
    def anzeige(p):
        return f"{p['name']} ({p['username']})" if p.get("username") else p["name"]
    wort = " ".join((name or "").split()).casefold()
    def passt(p):
        teile = p["name"].casefold().split()
        return wort in (anzeige(p).casefold(), (p.get("username") or "").casefold()) or (
            bool(wort) and all(w in teile for w in wort.split()))
    # erst der Name, dann das Recht: das Recht fragt die Plattform
    hit = [p for p in store.people() if passt(p) and who_is(p["uid"]).may("triage", queue)]
    genau = [p for p in hit if wort == anzeige(p).casefold()]
    hit = genau if len(genau) == 1 else hit
    if len(hit) == 1:
        return hit[0]
    if hit:
        raise Refused("Mehrere passen: " + ", ".join(anzeige(p) for p in hit[:10]) + ". Frag, wer gemeint ist, und "
                      "nimm den Eintrag wörtlich, mit der Klammer.")
    da = sorted({m["name"] for m in store.members(queue)}, key=str.lower)
    raise Refused(f"Unter den Zuständigen des Bereichs heißt niemand „{' '.join((name or '').split())[:80]}“. "
                  + ("Zuständig sind: " + ", ".join(da[:20]) + "." if da else "Eingetragen ist dort niemand."))


def change(store, who, c, args, who_is):
    """Verantwortliche, Termin, Priorität EINER Karte: alles oder nichts. Ein leeres Feld heißt „nicht genannt“;
    ein Feld leeren geht nur auf der Tafel."""
    b = W.chat_card(store, who, c, str(args.get("title") or ""))
    name, due, prio = (str(args.get(k) or "").strip() for k in ("responsible", "due", "priority"))
    if not (name or due or prio):
        raise Refused("Nichts zu ändern: Es fehlt, wer verantwortlich ist, bis wann oder wie dringend.")
    new, p = T.check_card({k: v for k, v in (("due", due), ("priority", prio)) if v}, b), None
    if due and new["due"] < _tag(time.time()):
        raise Refused(f"Der Termin liegt in der Vergangenheit ({_datum(new['due'])}).")
    if name:
        if not W.R.can_set_roles(who, c):
            raise Refused("Verantwortliche setzen die Zuständigen des Bereichs.")
        p = person(store, who_is, c["queue"], name)
    if not store.boards.change(c, b, new, p["uid"] if p else None, who.id, who.name, screens=who.may("triage", c["queue"])):
        raise Refused("Das steht schon so auf der Karte.")
    out = {"number": c["number"], "title": c["title"], "changed": True}
    if p:
        out["responsible"] = p["name"]
    if due:
        out["due"] = _datum(new["due"])
    if prio:
        out["priority"] = dict(T.PRIORITIES)[new["priority"]]
    return out


def finish(store, who, c, title):
    W.chat_card(store, who, c, title)
    if not who.may("close", c["queue"]):
        raise Refused("Fertig melden die Zuständigen des Bereichs.")
    store.boards.done(c, who.id, who.name)
    return {"number": c["number"], "title": c["title"], "finished": True}


# ---------------------------------------------------------------- Runde abschließen (Teil 2)
def _worte(b, entries, names):
    """Was sich an einer Karte im Ergebnis geändert hat, als Sätze. Zweimal geändert zählt das Letzte; was am Ende
    wieder wie vorher ist, steht nicht da. Ausgeblendete Felder der Tafel bleiben weg."""
    alt, neu, grund, weg = {}, {}, "", False
    def merk(k, a, z):
        alt.setdefault(k, a or "")
        neu[k] = z or ""
    for art, text, d in entries:
        if art == "off":
            weg = True
        elif art == "board" and d.get("event") == "put":
            merk("auf", "", "1")
            merk("phase", "", d.get("phase"))
            weg = False
        elif art == "phase":
            merk("phase", d.get("from"), d.get("to"))
            grund = text
        elif art == "status":
            merk("status", d.get("from"), d.get("to"))
        elif art == "card":
            for k, (a, z) in (d.get("changes") or {}).items():
                merk(k, a, z)
        elif art == "role" and d.get("role") == "responsible":
            merk("responsible", d.get("from"), d.get("to"))
        elif art == "resubmit" and d.get("event") != "due":
            merk("resubmit", "?", d.get("date"))         # der alte Tag steht nicht im Verlauf
        elif art == "move":
            merk("bereich", d.get("from"), d.get("to"))
            if d.get("responsible_cleared"):
                merk("responsible", d["responsible_cleared"], "")
    felder = b["settings"]["fields"]
    anders = {k for k in neu if neu[k] != alt[k] and felder.get(k) != "hidden"}
    out = []
    def sag(k, mit, ohne=""):
        if k in anders:
            out.append(mit if neu[k] else ohne)
    if "auf" in anders:
        out.append(f"neu auf der Tafel, in {T.PHASE_LABEL.get(neu['phase'], '?')}")
    elif "phase" in anders:
        out.append(f"von {T.PHASE_LABEL.get(alt['phase'], '?')} nach {T.PHASE_LABEL.get(neu['phase'], '?')}"
                   + (f", Grund: {grund[:200]}" if grund else ""))
    if "status" in anders:
        if neu["status"] in ENDED:
            out.append("fertig" if neu["status"] == "closed" else "abgelehnt")
        elif alt["status"] in ENDED:
            out.append("wieder geöffnet")
    sag("responsible", f"verantwortlich: {names.get(neu.get('responsible'), '?')}", "niemand mehr verantwortlich")
    sag("due", f"Termin: {_datum(neu['due'])}" if neu.get("due") else "", "Termin entfernt")
    sag("priority", f"Priorität: {dict(T.PRIORITIES).get(neu.get('priority'), '?')}")
    sag("category", f"Kategorie: {neu.get('category')}", "Kategorie entfernt")
    sag("asset", f"Maschine / Objekt: {neu.get('asset')}", "Maschine / Objekt entfernt")
    sag("resubmit", f"Wiedervorlage: {_datum(neu['resubmit'])}" if neu.get("resubmit") else "", "keine Wiedervorlage mehr")
    sag("title", "Titel geändert")
    sag("public_text", "Text für den Bildschirm geändert", "Text für den Bildschirm entfernt")
    sag("bereich", "an einen anderen Bereich gegeben")
    if weg:
        out.append("von der Tafel genommen")
    return out


def agreed(store, who, b, m):
    """(Karten mit ihren Änderungen, Zahl der geänderten Karten, die die Person nicht lesen darf). Der Server liest das aus
    dem Verlauf (D6); wer etwas geändert hat, steht nicht dabei."""
    names, out, verdeckt = {p["uid"]: p["name"] for p in store.people()}, [], 0
    for nr, entries in store.boards.meeting_entries(m).items():
        worte = _worte(b, entries, names)
        if not worte:
            continue
        c = store.get(nr)
        if W.R.can_see(who, c) and W.R.can_read_internal(who, c):
            out.append({"number": nr, "title": c["title"], "changes": worte})
        else:
            verdeckt += 1
    return out, verdeckt


def close(store, who, args):
    """Die Runde festhalten: Zeiten, wer abschloss, Notiz. Mehr nicht; wer dabei war, wird nicht gefragt."""
    wanted, started = str(args.get("board") or "").strip(), str(args.get("started") or "").strip()
    note = " ".join(str(args.get("note") or "").split())
    if not wanted:
        raise Refused("Es fehlt, welche Tafel: board.")
    b, _ = W.one_board(store, who, wanted)
    if not b:
        raise Refused("Mehrere Tafeln heißen so. Bitte mit der Kennung.")
    if not who.may("triage", b["queue"]):
        raise Refused("Eine Teamrunde schließen die Zuständigen des Bereichs ab.")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", started) or not _epoch(started):
        raise Refused("started fehlt oder stimmt nicht: der Wert started aus meeting_read, wörtlich.")
    now = time.time()
    if _epoch(started) > now:
        raise Refused("Der Beginn liegt in der Zukunft. started ist der Wert aus meeting_read, wörtlich.")
    if _epoch(started) < now - RUNDE_STD * 3600:
        raise Refused(f"Der Beginn liegt mehr als {RUNDE_STD} Stunden zurück. Diese Runde lässt sich nicht mehr abschließen; "
                      "die Änderungen stehen in den Vorgängen.")
    if len(note) > NOTIZ:
        raise Refused(f"Die Notiz hat höchstens {NOTIZ} Zeichen.")
    m = store.boards.close_meeting(b["id"], started, note, who.id, who.name)
    karten, verdeckt = agreed(store, who, b, m)
    out = {"board": b["title"], "closed": True, "changed_count": len(karten), "changed": karten[:LISTE]}
    if len(karten) > LISTE:
        out["not_listed"] = len(karten) - LISTE
    if verdeckt:
        out["hidden_cards"] = verdeckt
    if note:
        out["note"] = note
    return out


def section(store, who, b):
    """„Letzte Teamrunde“ auf der Seite der Tafel. Die Uhrzeit setzt der Browser ein (data-t)."""
    m, e = store.boards.meeting(b["id"]), W.esc
    if not m:
        return "<div id=t-runde data-nr=0></div>"
    karten, verdeckt = agreed(store, who, b, m)
    zahl = "keine Karte geändert" if not karten else "1 Karte geändert" if len(karten) == 1 else f"{len(karten)} Karten geändert"
    li = "".join(f"<li><a href='/v/{e(k['number'])}'>{e(k['title'])}</a> <span class=muted>{e(k['number'])}</span><br>"
                 f"{e('; '.join(k['changes']))}</li>" for k in karten)
    return (f"<details id=t-runde data-nr={m['id']}><summary>Letzte Teamrunde: <time data-t='{e(m['ended'])}'>{e(_datum(m['ended'][:10]))}</time>, {zahl}</summary>"
            + (f"<p>{e(m['note'])}</p>" if m["note"] else "") + (f"<ul>{li}</ul>" if li else "")
            + (f"<p class=muted>Weitere geänderte Karten, die du nicht lesen darfst: {verdeckt}.</p>" if verdeckt else "")
            + f"<p class=muted>Abgeschlossen von {e(m['closed_name'])}. Die Liste kommt aus dem Verlauf der Vorgänge und nennt, was während der "
              "Runde an den Karten geändert wurde, auch auf der Tafel.</p></details>")
