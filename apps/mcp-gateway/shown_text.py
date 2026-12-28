"""Nur für die Tests: das Feld `text`, das die Seite der Person mitschickt (0.65.2) -- der
Fingerabdruck des Textes, den der Katalog gerade zeigt."""


def add(books, db, path, form):
    """Ergänzt `form` um `text`, wenn die Seite dort eines hätte und der Test keines nennt."""
    if "text" in form or path not in ("/item-add", "/item-confirm", "/view-system-approve"):
        return form
    kind = form.get("kind", "tool")
    if path == "/item-add":
        cat = books.catalog_row(db, form.get("server", ""), kind, form.get("source", ""))
    else:
        item = books.item_row(db, form.get("view", ""), kind, form.get("name", ""))
        if not item:
            return form
        server = item["server"]
        if path == "/view-system-approve":
            import landscape
            server = landscape.availability(db, form["view"], item, form.get("system", ""))[1]
        cat = books.catalog_row(db, server, kind, item["source"])
    return dict(form, text=cat["fingerprint"]) if cat else form


def pairs(books, db, rows):
    """Dasselbe für den Baum (/view-items): je gezeigtem Eintrag ein Feld `txt`."""
    out = list(rows)
    for name, value in rows:
        if name == "seen" and value.count("\t") == 2:
            cat = books.catalog_row(db, *value.split("\t"))
            if cat:
                out.append(("txt\t" + value, cat["fingerprint"]))
    return out
