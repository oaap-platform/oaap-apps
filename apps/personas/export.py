"""Ausgabe als CSV und JSON (RFC-0157 §10)."""
import csv
import io
import json

HEAD = {
    "fragen": ["persona", "id", "question", "count", "places", "first", "last"],
    "eintraege": ["persona", "id", "question", "answer", "aliases", "status", "origin", "author", "place", "changedAt"],
    "gespraeche": ["conversation", "persona", "place", "at", "question", "answer", "kind", "basis"],
}


def rows(store, what, f):
    names = {p["id"]: p["name"] for p in store.personas()}
    out = []
    if what == "gespraeche":
        for c in store.conversations(f["place"], f["from"], f["to"], f["persona"]):
            out += [[c["id"], names.get(c["persona"], ""), c["place"], t["at"], t["question"], t["answer"], t["kind"],
                     t["basis"]] for t in c["turns"]]
        return out
    for pid, name in names.items():
        if f["persona"] and pid != f["persona"]:
            continue
        for e in store.entries(pid, "open" if what == "fragen" else None):
            a = e.get("asked") or {"count": 0, "places": {}, "first": "", "last": ""}
            if f["place"] and f["place"] not in a["places"] and e["place"] != f["place"]:
                continue
            if what == "fragen":
                if (f["from"] and a["last"][:10] < f["from"]) or (f["to"] and a["first"][:10] > f["to"]):
                    continue
                out.append([name, e["id"], e["question"], a["count"], a["places"], a["first"], a["last"]])
            else:
                out.append([name, e["id"], e["question"], e["answer"], e["aliases"], e["status"], e["serverOrigin"],
                            e["author"], e["place"] or "", e["changedAt"]])
    return out


def cell(v):
    if isinstance(v, dict):
        v = "; ".join(f"{k}: {n}" for k, n in v.items())
    elif isinstance(v, list):
        v = "; ".join(v)
    v = str(v)
    # Eine Tabellenkalkulation führt =, +, - und @ am Anfang als Formel aus.
    return "'" + v if v[:1] in "=+-@\t\r" and v else v


def make(store, what, fmt, f):
    """→ (Bytes, Typ, Dateiname, Anzahl)"""
    rs, head = rows(store, what, f), HEAD[what]
    if fmt == "json":
        data = json.dumps([dict(zip(head, r)) for r in rs], ensure_ascii=False, indent=1).encode()
        return data, "application/json; charset=utf-8", f"personas-{what}.json", len(rs)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(head)
    w.writerows([[cell(v) for v in r] for r in rs])
    return ("\ufeff" + out.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", f"personas-{what}.csv", len(rs)
