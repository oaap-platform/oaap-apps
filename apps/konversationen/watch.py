"""Überwachen (RFC-0153 §4 Zusage, §10, Stufe 4): was ist zugesagt, was liegt, wie schnell geht es.

Reine Funktionen über Nachrichten und Zeiten, ohne Postfach und Ablage. Werktage sind
Montag bis Freitag; Feiertage kennt die App nicht.
"""
import json
import os
import statistics
import time
from datetime import datetime, timedelta


def owed_since(msgs):
    """Seit wann der Absender auf uns wartet (None: niemand wartet auf uns).

    Eine Mail startet die Zusage, eine Antwort oder Rückfrage beendet sie (dann ist er dran),
    ein Zwischenstand verlängert sie. Automatische Mails und die Eingangsbestätigung zählen nicht."""
    base = None
    for m in msgs:
        if m["direction"] == "in":
            if base is None and not m["automatic"]:
                base = m["at"]
        elif m["kind"] == "interim":
            base = m["at"]
        elif m["kind"] in ("answer", "question"):
            base = None
    return base


def deadline(base, days):
    """`days` Werktage nach `base`, gleiche Uhrzeit (Ortszeit)."""
    d, left = datetime.fromtimestamp(base), int(days)
    while left > 0:
        d += timedelta(days=1)
        left -= d.weekday() < 5
    return d.timestamp()


def covered_until(path, now=None):
    """Der Beginn der letzten Sicherung, die diese App enthält (oaap.data.backup 2.10), oder 0.
    Eine unlesbare Angabe oder eine Zeit in der Zukunft gilt als keine."""
    try:
        with open(os.path.join(path, ".oaap-backup.json"), encoding="utf-8") as f:
            d = datetime.fromisoformat(json.load(f)["covered_until"])
        if d.tzinfo is None:
            return 0
        return d.timestamp() if d.timestamp() <= (now or time.time()) else 0
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def span(seconds):
    if seconds is None:
        return "—"
    if seconds < 3600:
        return f"{max(1, round(seconds / 60))} min"
    if seconds < 48 * 3600:
        return f"{seconds / 3600:.1f} h".replace(".", ",")
    return f"{seconds / 86400:.1f} Tage".replace(".", ",")


def figures(convs, messages, sortings, now, days=14):
    """§10 je Postfach: Mails je Tag, wer einsortierte, umsortiert, Zeit bis zur Antwort.
    `messages`: alle Nachrichten nach id; `sortings`: alle Entscheidungen nach id."""
    today = datetime.fromtimestamp(now).date()
    per_day = {today - timedelta(days=i): [0, 0] for i in range(days)}
    first_in, first_answer = {}, {}
    for m in messages:
        day = datetime.fromtimestamp(m["at"]).date()
        if day in per_day:
            per_day[day][m["direction"] == "out"] += 1
        if m["direction"] == "in" and not m["automatic"]:
            first_in.setdefault(m["conv_id"], m["at"])
        elif m["kind"] == "answer":
            first_answer.setdefault(m["conv_id"], m["at"])
    first, last = {}, {}
    for s in sortings:
        first.setdefault(s["conv_id"], s)
        last[s["conv_id"]] = s
    # Umsortiert: ein Mensch wählte andere Kategorien, als Regel oder Agent zuerst eingetragen hatten
    moved = [c for c in first if first[c]["by"] != "person" and last[c]["by"] == "person"
             and set(first[c]["categories"]) != set(last[c]["categories"])]
    times = [first_answer[c] - first_in[c] for c in first_answer if c in first_in]
    return {"per_day": sorted(per_day.items(), reverse=True), "conversations": len(convs),
            "by": {k: sum(1 for c in convs if c["sort_state"] == k) for k in ("regel", "agent", "mensch", "wartet", "")},
            "moved": len(moved), "sorted_by_agent": sum(1 for s in first.values() if s["by"] == "agent"),
            "moved_agent": sum(1 for c in moved if first[c]["by"] == "agent"),
            "answered": len(times), "median": statistics.median(times) if times else None,
            "longest": max(times) if times else None}
