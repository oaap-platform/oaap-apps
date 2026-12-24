"""Gegenproben zu test_anzeige.py (RFC-0159 §14.8) und test_tafel_chat.py (§10), test_runde.py (RFC-0163): Ohne die Regel muss der Test fallen.

    python3 apps/vorgaenge/test_anzeige_gegenprobe.py

Jede Probe nimmt in einer Kopie der App genau eine Regel heraus.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PROBEN = [
    ("Sperre bei GET", "app.py", "        if self.is_display():\n            # RFC", "        if False:\n            # RFC"),
    ("Sperre bei POST", "app.py", "        if self.is_display():\n            return self.display_post", "        if False:\n            return self.display_post"),
    ("Kopfzeile nur von der Plattform", "anzeige.py", 'return "x-oaap-terminal" in', 'return True or "x-oaap-terminal" in'),
    ("Schalter je Tafel", "anzeige.py", 'b if b and b["settings"]["display"]["on"] else None', "b"),
    ("feste Feldliste", "anzeige.py", '"fertig": c["status"] in ENDED}', '"fertig": c["status"] in ENDED, "body": c["body"]}'),
    ("Kennung statt Nummer", "anzeige.py", 'hashlib.sha256(("anzeige:" + c["id"]).encode()).hexdigest()[:16]', 'c["number"]'),
    ("Name nur wenn erlaubt", "anzeige.py", 'if b["settings"]["display"]["names"] and shows("responsible")', 'if shows("responsible")'),
    ("ausgeblendete Felder", "anzeige.py", 'return f[k] != "hidden"', "return True"),
    ("nur Gesichtetes", "anzeige.py", 'cards(b["id"]) if c["screened"] and c["status"] != "rejected"]\n        names', 'cards(b["id"]) if c["status"] != "rejected"]\n        names'),
    ("Vorschau gibt kein Leserecht", "anzeige.py", "[c for c in rows if who is None or R.can_see(who, c)]", "rows"),
    ("Herkunft eines Vorschlags", "anzeige.py", "if not self.same_origin():", "if False:"),
    ("Strom ohne Nummern", "tafel_web.py", "if kurz and (nrs or nrs is None):", "if False:"),
    ("Zugewiesene sichten nicht", "tafel_web.py", 'seen=f.get("from"),\n                        screened=who.may("triage", c["queue"]))', 'seen=f.get("from"), screened=True)'),
    ("Text einer Zugewiesenen nimmt die Sichtung", "tafel.py", "if not screens and new", "if False and new"),
    ("Kommentierende sichten nicht", "tafel_web.py", 'screened=who.may("triage", b["queue"]))', "screened=True)"),
    ("Freigabe gilt für den gelesenen Titel", "tafel_web.py", 'if f.get("title", "") != c["title"] or', "if"),
    ("anderer Bereich nimmt die Sichtung", "tafel.py", "UPDATE cases SET screened='' WHERE id=NEW.id;", "SELECT 1;"),
    ("Grenze je Bildschirm und Stunde", "tafel.py", "if hour >= SUG_HOUR or n >= SUG_OPEN:", "if n >= SUG_OPEN:"),
    ("Grenze je Tafel", "tafel.py", "if hour >= SUG_HOUR or n >= SUG_OPEN:", "if hour >= SUG_HOUR:"),
    # die Pause trifft das Zeitfenster auch unter Last
    ("Grenze auch gleichzeitig", "tafel.py", '        with self.sug_lock:\n            with self.s.lock:\n                hour = self.s.db.execute("SELECT COUNT(*) FROM cases WHERE reporter LIKE \'board:%\' AND created>=? "\n                                         "AND json_extract(tech, \'$.attested.display\')=?",\n                                         (S._iso(time.time() - 3600), key)).fetchone()[0]\n                n = self._unscreened(board["id"])\n',
     '        if True:\n            with self.s.lock:\n                hour = self.s.db.execute("SELECT COUNT(*) FROM cases WHERE reporter LIKE \'board:%\' AND created>=? "\n                                         "AND json_extract(tech, \'$.attested.display\')=?",\n                                         (S._iso(time.time() - 3600), key)).fetchone()[0]\n                n = self._unscreened(board["id"])\n            time.sleep(0.2)\n'),
    ("Kennung kommt nicht wieder", "tafel.py", "INSERT OR IGNORE INTO boards_gone (id) VALUES (?)", "DELETE FROM boards_gone WHERE id=?"),
]
CHAT = [
    ("Chat: nur eigene Tafeln", "tafel_web.py", "boards, wanted = visible_boards(who, store)", "boards, wanted = store.boards.all()"),
    ("Chat: nur lesbare Karten", "tafel_web.py", "seen = [c for c in rows if R.can_see(who, c)]", "seen = rows"),
    ("Chat: Tafel der Karte sichtbar", "tafel_web.py", "if not b or not board_visible(who, b):\n        raise", "if not b:\n        raise"),
    ("Chat: nur Zuständige verschieben", "tafel_web.py", "    if not works(who, c):\n        raise", "    if False:\n        raise"),
    ("Chat: Titel muss stimmen", "tafel_web.py", 'if " ".join((title or "").split()) != " ".join(c["title"].split()):', "if False:"),
    ("Chat: Spalte muss stimmen", "tafel_web.py", "reason, seen=seen, screened=False)", "reason, screened=False)"),
    ("Chat: gibt nichts für die Halle frei", "tafel_web.py", "reason, seen=seen, screened=False)", "reason, seen=seen, screened=True)"),
]
RUNDE = [
    ("Runde: nur eigene Tafeln", "tafel_web.py", "boards, wanted = visible_boards(who, store)", "boards, wanted = store.boards.all()"),
    ("Runde: nur lesbare Karten", "runde.py", "[c for c in rows if W.R.can_see(who, c)]", "rows"),
    ("Runde: Prozess nicht dabei", "runde.py", 'if ende or c["tech"].get("process"):', "if ende:"),
    ("Runde: höchstens zwölf", "runde.py", "KARTEN = 12", "KARTEN = 99"),
    ("Runde: ausgeblendet ist kein Grund", "runde.py", """and b["settings"]["fields"]["responsible"] != "hidden" and""", "and"),
    ("Runde: Person nur aus dem Bereich", "runde.py", 'if passt(p) and who_is(p["uid"]).may("triage", queue)]', "if passt(p)]"),
    ("Runde: mehrere heißt fragen", "runde.py", "    if len(hit) == 1:\n", "    if hit:\n"),
    ("Runde: Vergangenes ablehnen", "runde.py", 'if due and new["due"] < _tag(time.time()):', "if False:"),
    ("Runde: Verantwortliche nur von Zuständigen", "runde.py", "if not W.R.can_set_roles(who, c):", "if False:"),
    ("Runde: fertig nur von Zuständigen", "runde.py", 'if not who.may("close", c["queue"]):', "if False:"),
    ("Runde: Titel muss stimmen", "tafel_web.py", 'if " ".join((title or "").split()) != " ".join(c["title"].split()):', "if False:"),
    ("Runde: alles oder nichts", "tafel.py", "                self._card(c, new, actor, actor_name, screens)\n            if role:",
     "                self._card(c, new, actor, actor_name, screens)\n                self.s.db.commit()\n            if role:"),
    ("Abschluss: nur von Zuständigen", "runde.py", 'if not who.may("triage", b["queue"]):', "if False:"),
    ("Abschluss: nicht aus der Zukunft", "runde.py", "if _epoch(started) > now:", "if False:"),
    ("Abschluss: höchstens zwölf Stunden", "runde.py", "if _epoch(started) < now - RUNDE_STD * 3600:", "if False:"),
    ("Abschluss: nicht zweimal", "tafel.py", 'if last and started <= last["ended"]:', "if False:"),
    ("Abschluss: fremde Karten nur als Zahl", "runde.py", "        if W.R.can_see(who, c) and W.R.can_read_internal(who, c):\n            out.append", "        if True:\n            out.append"),
    ("Abschluss: nur, solange sie auf dieser Tafel lag", "tafel.py", 'da = d["event"] == "put" and d.get("board") == m["board"]', 'da = True'),
    ("Abschluss: nichts von vor dem Beginn", "tafel.py", 'max(lo, last["hi"] if last else 0), hi))', "0, hi))"),
    ("Abschluss: nichts von danach", "tafel.py", "WHERE case_id=? AND seq<=? AND ", "WHERE case_id=? AND seq<=?+99999 AND "),
    ("Abschluss: ausgeblendete Felder bleiben weg", "runde.py", 'if neu[k] != alt[k] and felder.get(k) != "hidden"}', "if neu[k] != alt[k]}"),
    ("Abschluss: die Notiz ist Text", "runde.py", """f"<p>{e(m['note'])}</p>\"""", """f"<p>{m['note']}</p>\""""),
    ("Abschluss: die nächste Runde beginnt dort", "runde.py", 'since = last["ended"] if last else', "since ="),
]


def probe(p):
    name, datei, alt, neu = p
    test = "test_tafel_chat.py" if p in CHAT else "test_runde.py" if p in RUNDE else "test_anzeige.py"
    ziel = os.path.join(tempfile.mkdtemp(prefix="gegenprobe-"), "app")
    shutil.copytree(HERE, ziel, ignore=shutil.ignore_patterns("__pycache__"))
    weg = os.path.join(ziel, datei)
    with open(weg, encoding="utf-8") as fh:
        s = fh.read()
    if s.count(alt) != 1:
        return name, None, f"Stelle {s.count(alt)}-mal gefunden"
    with open(weg, "w", encoding="utf-8") as fh:
        fh.write(s.replace(alt, neu))
    r = subprocess.run([sys.executable, os.path.join(ziel, test)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    shutil.rmtree(os.path.dirname(ziel), ignore_errors=True)
    rot = [z[6:] for z in r.stdout.splitlines() if z.startswith("FAIL")]
    return name, bool(rot), "; ".join(rot[:2]) or (r.stderr.strip().splitlines() or ["alles grün"])[-1]


with ThreadPoolExecutor(10) as ex:
    erg = list(ex.map(probe, PROBEN + CHAT + RUNDE))
for name, fiel, text in erg:
    print(f"{'PASS' if fiel else 'FAIL'}  ohne „{name}“ fällt der Test: {text[:150]}")
fehler = sum(not f for _, f, _ in erg)
print("\nALLES GRÜN" if not fehler else f"\n{fehler} FEHLER")
sys.exit(1 if fehler else 0)
