"""Die Teamrunde an der Tafel (RFC-0163 Teil 1): Tagesordnung, Karte ändern, Karte fertig melden -- für den Chat.

Der Server wählt die Karten und zählt, das Modell spricht, ein Mensch bestätigt jede Änderung. Rechte
und Felder kommen von der Tafel (tafel_web.py): Hier steht kein zweiter Maßstab. Zahlen je Person gibt es nicht.
"""
import calendar
import time

import tafel as T
import tafel_web as W
from store import ENDED, Refused, _iso

SEIT_TAGE = 7                      # ohne abgeschlossene Runde (Teil 2) reicht der Blick so weit zurück
KARTEN = 12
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
    since = _iso(now - SEIT_TAGE * 86400)
    rows = store.boards.cards(b["id"])
    seen = [c for c in rows if W.R.can_see(who, c)]
    names = {p["uid"]: p["name"] for p in store.people()}
    put, moved, back = store.boards.happened(b["id"], [c["id"] for c in seen if W.R.can_read_internal(who, c)], since)
    was, offen = {"finished": [], "new": [], "moved": []}, []
    for c in seen:
        ende = c["status"] in ENDED
        # jede Karte zählt einmal
        art = ("finished" if c["status"] == "closed" and c["ended"] >= since else "" if ende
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
           "since_text": f"in den letzten {SEIT_TAGE} Tagen",
           "happened": {a: {"count": len(t), "titles": t[:TITEL]} for a, t in was.items()},
           "agenda_count": len(agenda), "agenda": agenda}
    if len(offen) > KARTEN:
        out["not_listed"] = len(offen) - KARTEN
    if len(rows) > len(seen):
        out["hidden_cards"] = len(rows) - len(seen)
    out["dates"] = {_datum(_tag(now + n * 86400)): _tag(now + n * 86400) for n in range(TAGE)}
    out["started"] = _iso(now)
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
