"""Die Seiten „Wiki“ einer Persona (RFC-0157 §5): Quellen, Ziel, Abgleich, Vorschläge."""
from html import escape as esc

import appframe as af
import knowledge as kn
from views import STATUS, button, hidden, u, when

DIFF_MAX = 80
STATE = {"new": ("neu", "info"), "same": ("unverändert", "ok"), "change": ("wird geändert", "warn"),
         "waiting": ("Vorschläge offen", "warn"), "blocked": ("nicht möglich", "err")}
WHAT = {"change": "geändert", "new": "neu im Wiki", "gone": "im Wiki entfernt"}


def head(p, title, up="", name="Wiki"):
    base = f"/p/{u(p['id'])}"
    return af.back(base + up, name if up else p["name"]) + af.pagehead(title)


def many(n):
    return "1 Vorschlag" if n == 1 else f"{n} Vorschläge"


def slow(html):
    """Ein Knopf, dessen Aufgabe Sekunden dauert, sagt das (page.js)."""
    return html.replace("<form ", '<form class="p-slow" ', 1)


def overview(s, p, who, ready, message=""):
    base, links, t = f"/p/{u(p['id'])}/wiki", kn.links(s, p["id"]), kn.target(s, p["id"])
    out = [head(p, f"{p['name']} und das Wiki"), af.msg(message)]
    if not ready:
        out.append(af.msg("Diese App ist mit keinem Wiki verbunden. Wie das geht, steht in der Hilfe unter „Wiki "
                          "anschließen“.", True))
    ps = kn.proposals(s, p["id"])
    if ps:
        out.append('<div id="vorschlaege">' + af.card(f"Vorschläge aus dem Wiki ({len(ps)})", proposal_list(s, p, ps, who))
                   + "</div>")
    rows = [f'<tr><td><a href="{base}/quelle/{x["id"]}">{esc(x["title"])}</a></td><td>{len(x["pages"])}</td>'
            f'<td>{when(x["at"])} {af.badge("älter als 30 Tage", "warn") if x["stale"] else ""}</td>'
            f'<td>{esc(s.author_name("person:" + x["uid"]))}</td></tr>' for x in links]
    out.append(af.card("Aus dem Wiki in die Persona", '<p class="p-note">Aus diesen Seiten antwortet die Persona wörtlich und '
                       "nennt die Seite. Sie nutzt die Abschrift, nicht das Wiki selbst.</p>" + af.table(
                           "<th>Quelle</th><th>Seiten</th><th>Gelesen</th><th>Von</th>", rows, "Noch keine Quelle.")
                       + (f'<div class="p-row"><a class="oaap-btn" href="{base}/neu">Seiten verknüpfen</a></div>' if ready else "")))
    if who["host"]:
        out.append(af.card("Aus der Persona ins Wiki", target_html(s, p, t, base, ready)))
    return "".join(out)


def target_html(s, p, t, base, ready):
    note = ('<p class="p-note">Die bestätigten Einträge werden je Kategorie eine Wiki-Seite. Wer dort etwas ändert, macht '
            "einen Vorschlag; er gilt erst, wenn ein Gastgeber ihn hier übernimmt.</p>")
    if not t:
        return note + (f'<div class="p-row"><a class="oaap-btn" href="{base}/ziel">Buch wählen</a></div>' if ready else "")
    rows = [f'<tr><td>{esc(o["title"])}</td><td>{when(o["at"])}</td></tr>' for o in
            s.rows("SELECT * FROM wiki_out WHERE persona=? ORDER BY title", p["id"])]
    on = bool(t["open"])
    return (note + f"<p>Buch: <b>{esc(t['book'])}</b></p>" + af.table("<th>Seite</th><th>Geschrieben</th>", rows,
                                                                      "Noch nichts geschrieben.")
            + '<div class="p-row">' + (slow(button(base + "/abgleich", "Mit dem Wiki abgleichen", "primary")) if ready else "")
            + (f'<a class="oaap-btn" href="{base}/ziel">Anderes Buch</a>' if ready else "")
            + button(base + "/ziel", "Verbindung lösen", do="weg") + "</div>"
            + f'<p class="p-note">Offene Fragen stehen {"auch" if on else "nicht"} im Wiki. Sie stammen oft von Besuchern und '
              "können Namen enthalten; alle Leser des Buchs sähen sie. Dafür kann man sie dort beantworten.</p>"
            + button(base + "/ziel", "Offene Fragen weglassen" if on else "Offene Fragen mitschreiben", do="offen",
                     open="0" if on else "1"))


def proposal_list(s, p, ps, who):
    out = []
    for d in ps:
        e = s.entry(p["id"], d["entry"]) if d["entry"] else None
        was, new = (e["question"], e["answer"]) if e else ("", ""), (d["question"], d["answer"])
        lines = []
        for a, b in zip(was, ("", "") if d["kind"] == "gone" else new):
            lines += [f'<div class="weg p-text">{esc(a)}</div>'] if a and a != b else []
            lines += [f'<div class="{"neu " if a != b else ""}p-text">{esc(b)}</div>'] if b else []
        link = f' · <a href="{esc(d["url"])}">Wiki-Seite</a>' if d["url"].startswith("http") else ""
        act = f"/p/{u(p['id'])}/wiki/vorschlag/{d['id']}"
        if d["kind"] == "gone":
            text = "Eintrag zurückziehen", "Eintrag behalten"
        else:
            text = "Übernehmen", "Ablehnen"
        out.append(f'<h3>{WHAT[d["kind"]]}{link}</h3><p class="p-note">Seite zuletzt bearbeitet von {esc(d["who"] or "unbekannt")}, '
                   f'gelesen am {when(d["at"])}' + (f'. Der Eintrag ist zurzeit: {STATUS[e["status"]][0]}' if e else "") + "</p>"
                   f'<div class="p-diff">{"".join(lines)}</div>'
                   + (f'<div class="p-row">{button(act, text[0], "primary", do="ok", rev=e["revision"] if e else "")}'
                      f'{button(act, text[1], do="nein")}</div>' if who["host"] else ""))
    return "".join(out) + ("" if who["host"] else '<p class="p-note">Darüber entscheidet ein Gastgeber.</p>')


# ------------------------------------------------------- Seiten verknüpfen
def pick_system(p, aim, systems):
    return head(p, "Welches Wiki?", "/wiki") + af.table("<th>Wiki</th>", [
        f'<tr><td><a href="?system={u(n)}">{esc(t)}</a></td></tr>' for n, t in systems])


def pick_book(p, aim, system, books, more):
    rows = []
    for bid, title in books:
        rows.append(f'<tr><td>{esc(title)}</td><td>' + (
            button("ziel", "Dieses Buch", system=system, store=bid, book=title) if aim == "ziel" else
            f'<a href="?system={u(system)}&amp;store={u(bid)}&amp;book={u(title)}">Öffnen</a>') + "</td></tr>")
    out = head(p, "In welches Buch schreiben?" if aim == "ziel" else "Aus welchem Buch?", "/wiki")
    out += '<p class="p-note">Hier stehen die Bücher, die Sie im Wiki sehen dürfen.</p>'
    if aim == "ziel":
        out += af.card("Neues Buch", f'<form class="oaap-form p-slow" method="post" action="ziel">{hidden(do="neu", system=system)}'
                       f'<label>Titel<input name="title" maxlength="100" required value="{esc("Wissen von " + p["name"])}"></label>'
                       '<p class="p-note">Ein neues Buch sehen im Wiki alle, die dort neue Bücher lesen dürfen.</p>'
                       '<div><button class="primary">Anlegen</button></div></form>')
    out += af.table("<th>Buch</th><th></th>", rows, "Sie sehen im Wiki kein Buch.")
    return out + (f'<p><a href="?system={u(system)}&amp;offset={int(more)}">Weitere Bücher</a></p>' if more else "")


def pick_page(p, system, store, book, items, chapter, inside):
    q = f"?system={u(system)}&amp;store={u(store)}&amp;book={u(book)}"
    rows = []
    for i in inside if inside is not None else items:
        path = (f"/{chapter}" if chapter else "") + "/" + i["name"]
        title = esc(str(i.get("title") or i["name"]))
        if i.get("kind") == "folder":
            title = f'<a href="{q}&amp;kapitel={u(i["name"])}">{title}</a> {af.badge("Kapitel")}'
        rows.append(f'<tr><td>{title}</td><td><a href="{q}&amp;path={u(path)}">Verknüpfen</a></td></tr>')
    whole = f'<a class="oaap-btn" href="{q}&amp;path={u("/" + chapter)}">' + ("Ganzes Kapitel" if chapter else "Ganzes Buch")
    return head(p, book or "Seiten wählen", f"/wiki/neu?system={u(system)}", "Bücher") + f'<div class="p-row">{whole} verknüpfen</a></div>' + \
        af.table("<th>Seite</th><th></th>", rows, "Hier steht noch nichts.")


def consent(p, system, store, book, path, pages):
    if not pages:
        return head(p, "Nichts gefunden", "/wiki") + "<p>Dort gibt es keine Seite, die Sie lesen dürfen.</p>"
    form = (f'<form class="oaap-form p-slow" method="post" action="neu">{hidden(system=system, store=store, book=book, path=path)}'
            '<label class="p-tick"><input type="checkbox" name="ja" value="1" required> Ich darf diese Inhalte weitergeben und '
            'gebe sie dafür frei.</label><div><button class="primary">Freigeben und verknüpfen</button></div></form>')
    return (head(p, "Für alle Besucher freigeben?", "/wiki")
            + af.card("", f"<p><b>Alle, die {esc(p['name'])} fragen dürfen, bekommen Ausschnitte aus diesen Seiten zu "
                      "sehen</b>, auch wenn sie die Seiten im Wiki selbst nicht öffnen dürfen.</p>"
                      '<p class="p-note">Die App macht jetzt eine Abschrift, mit Ihren Rechten. Spätere Änderungen im Wiki kommen '
                      "erst an, wenn Sie die Quelle neu lesen. Bilder und Anhänge werden nicht übernommen.</p>")
            + af.card(f"{book}: {len(pages)} Seiten" if len(pages) > 1 else book,
                      "<ul>" + "".join(f"<li>{esc(t)}</li>" for _, t in pages) + "</ul>" + form))


def source(s, p, who, x, is_expert, message=""):
    act, mine = f"/p/{u(p['id'])}/wiki/quelle/{x['id']}", x["uid"] == who["uid"]
    b = slow(button(act, "Neu lesen", "primary", do="neu")) if mine else ""
    b += button(act, "Quelle entfernen", "danger", do="weg") if mine or who["host"] else ""
    out = [head(p, x["title"], "/wiki"), af.msg(message), af.msg(x["note"], True) if x["note"] else "",
           af.card("", af.facts([("Buch", esc(x["book"])), ("Gelesen", when(x["at"]) + (
               " " + af.badge("älter als 30 Tage", "warn") if x["stale"] else "")),
               ("Freigegeben von", esc(s.author_name("person:" + x["uid"])))]) + f'<div class="p-row">{b}</div>'
               + ("" if mine else '<p class="p-note">Neu lesen kann nur, wer die Quelle verknüpft hat, denn gelesen wird mit '
                  "dessen Rechten. Ist die Person nicht mehr da: entfernen und selbst verknüpfen.</p>"))]
    texts = {}
    for a in s.rows("SELECT * FROM wiki_passages WHERE link=? ORDER BY id", x["id"]):
        texts.setdefault(a["path"], []).append(a)
    # Eine Seite, die auch über eine jüngere Quelle kommt, zählt nur dort: hier dann ohne Übernehmen.
    live = {a["id"] for a in kn.passages(s, p["id"])}
    for g in x["pages"]:
        name = f'<a href="{esc(g["url"])}">im Wiki öffnen</a>' if g["url"] else ""
        body = "".join((f"<h3>{esc(a['head'])}</h3>" if a["head"] else "") + f'<p class="p-text">{esc(a["text"])}</p>'
                       + (f'<p class="p-note"><a href="/p/{u(p["id"])}/neu?aus={a["id"]}">Als Eintrag übernehmen</a></p>'
                          if is_expert and a["id"] in live else "") for a in texts.get(g["path"], []))
        out.append(f'<details class="p-more"{" open" if len(x["pages"]) == 1 else ""}><summary>{esc(g["title"])} '
                   f'({len(texts.get(g["path"], []))} Ausschnitte)</summary><p class="p-note">Fassung {esc(g["revision"])} vom '
                   f'{when(g["at"])}. {name}</p>{body or "<p>Die Seite enthält keinen Text.</p>"}</details>')
    return "".join(out)


# --------------------------------------------------------------- Abgleich
def plan_page(s, p, plan):
    base, rows, ready = f"/p/{u(p['id'])}/wiki", [], 0
    for x in plan:
        can = x["state"] in ("new", "change")
        ready += can
        # Was ein Mensch im Wiki schrieb, wird nur überschrieben, wenn hier jemand den Haken setzt.
        box = (f'<input type="checkbox" name="s:{esc(x["category"])}" value="1"{"" if x["human"] else " checked"} '
               f'aria-label="{esc(x["title"])} schreiben">{hidden(**{"r:" + x["category"]: x["revision"]})}') if can else ""
        text = esc(x["why"])
        if x["open"]:
            text = f'{many(x["open"])}. Zuerst <a href="{base}#vorschlaege">entscheiden</a>, dann erneut abgleichen.'
        elif x["state"] == "change" and x["human"]:
            text = "Diese Seite wurde im Wiki bearbeitet. Schreiben ersetzt sie; was unten durchgestrichen ist, geht verloren."
        diff = "".join(f'<div class="{"weg" if y[:1] == "-" else "neu"}">{esc(y[1:])}</div>' for y in x["diff"][:DIFF_MAX])
        if diff:
            more = f"<p>… und {len(x['diff']) - DIFF_MAX} weitere Zeilen</p>" if len(x["diff"]) > DIFF_MAX else ""
            text += f'<details><summary>Unterschied</summary><div class="p-diff">{diff}</div>{more}</details>'
        name = f'<a href="{esc(x["url"])}">{esc(x["title"])}</a>' if x["url"].startswith("http") else esc(x["title"])
        rows.append(f'<tr><td>{box}</td><td>{name}</td><td>{x["count"]}</td><td>{af.badge(*STATE[x["state"]])}</td>'
                    f"<td>{text}</td></tr>")
    n = sum(x["open"] for x in plan)
    out = head(p, "Abgleich mit dem Wiki", "/wiki")
    if n:
        out += af.msg(f"{many(n)} aus dem Wiki {'wartet' if n == 1 else 'warten'} auf Sie.")
    out += '<p class="p-note">Geschrieben ist noch nichts. Geschrieben wird mit Ihrem Namen.</p>'
    table = af.table("<th></th><th>Seite</th><th>Einträge</th><th>Stand</th><th></th>", rows, "Noch kein bestätigter Eintrag.")
    if not ready:
        return out + table
    return out + f'<form class="p-slow" method="post" action="{base}/schreiben">{table}<p><button class="primary">Ausgewählte ' \
                 "Seiten schreiben</button></p></form>"


def written(p, done):
    rows = [f'<tr><td>{esc(t)}</td><td>{af.badge("nicht geschrieben", "err") if why else af.badge("geschrieben", "ok")}</td>'
            f"<td>{esc(why)}</td></tr>" for t, why in done]
    return head(p, "Ins Wiki geschrieben", "/wiki") + af.table("<th>Seite</th><th></th><th></th>", rows,
                                                                "Keine Seite ausgewählt.")
