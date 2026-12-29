"""Die Seiten der Personas: für Besucher (/c/…), Experten und Gastgeber (RFC-0157 §8).

Alles, was von BDT, Besuchern, Experten oder dem Modell kommt, ist fremder Text und geht nur
maskiert auf die Seite.
"""
import json
from datetime import datetime, timezone
from html import escape as esc
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import answer as ans
import appframe as af
import export
import knowledge as kn

try:
    TZ = ZoneInfo("Europe/Berlin")
except ZoneInfoNotFoundError:
    TZ = None       # Entwicklungsrechner ohne Zeitzonentabelle: seine eigene Ortszeit
STATUS = {"open": ("offen", "warn"), "proposed": ("Vorschlag", "info"), "confirmed": ("bestätigt", "ok"),
          "withdrawn": ("zurückgezogen", "")}
ORIGIN = {"bdt-profile": "BDT, aus dem Steckbrief", "bdt-ai": "BDT, von einer KI", "bdt-user": "BDT, von Hand",
          "page": "Frage eines Besuchers", "expert": "Experte", "wiki": "Wiki"}
KIND = {"visitor": "Besucher", "expert": "Experten"}
UNKNOWN = "Das weiß ich noch nicht."

STYLE = """
.p-visit{max-width:44rem;margin:0 auto}
.p-who{display:flex;gap:var(--oaap-space-3);align-items:center}
.p-who img{height:9.5rem;width:auto;max-width:40%;flex:none}
.p-who h1{margin:0 0 4px;font-size:1.3rem}.p-who p{margin:0 0 6px}
.p-quote{font-style:italic;color:var(--oaap-color-text-muted)}
.p-turn{margin:0 0 var(--oaap-space-3)}
.p-q,.p-a{padding:10px 14px;border-radius:14px;overflow-wrap:anywhere;white-space:pre-line}
.p-q{margin:0 0 6px auto;width:fit-content;max-width:85%;background:var(--oaap-color-accent-soft)}
.p-a{width:fit-content;max-width:92%;border:1px solid var(--oaap-color-border);background:var(--oaap-color-surface)}
.p-a small,.p-note{display:block;font-size:.85em;color:var(--oaap-color-text-muted);white-space:normal}
.p-a small{margin-top:6px}
.p-ask{display:flex;gap:8px;margin:var(--oaap-space-3) 0 6px}
.p-ask textarea{flex:1;min-width:0;font:inherit;font-size:16px;padding:10px;resize:vertical}
.p-ask button{min-height:44px}
.p-known form{margin:0}.p-known li{margin:4px 0;list-style:none}.p-known ul{padding:0;margin:0 0 8px}
.p-known .p-follow{margin-left:1.2rem}
.p-known button{text-align:left;width:100%;min-height:40px;white-space:normal}
.p-known summary,.p-more summary{cursor:pointer;padding:8px 0}
.p-small{height:5rem;width:auto}.p-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.p-row form{margin:0}a.oaap-btn{display:inline-flex;align-items:center}.p-form textarea{min-height:7rem;font:inherit}
.p-nr{width:3.5rem!important}label.oaap-btn{cursor:pointer}
.p-qr{width:16rem;max-width:100%;height:auto;background:#fff}
.p-text{white-space:pre-line;overflow-wrap:anywhere}
.oaap-form .p-tick{display:flex;flex-direction:row;align-items:center;gap:8px}.oaap-form .p-tick input{width:auto;flex:none;margin:0}
.p-diff{margin-bottom:8px}.p-diff div{padding:2px 8px;overflow-wrap:anywhere}.p-diff .weg{text-decoration:line-through;
color:var(--oaap-color-text-muted)}.p-diff .neu{background:var(--oaap-color-accent-soft)}
"""


def when(iso, only_day=False):
    if not iso:
        return ""
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    except ValueError:
        return esc(iso)
    return t.strftime("%d.%m.%Y" if only_day else "%d.%m.%Y %H:%M")


def local_input(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%dT%H:%M") if iso else ""


def from_local(text):
    """Wert eines datetime-local-Felds (Ortszeit) → UTC mit Zone; leer bleibt leer."""
    if not text:
        return None
    return datetime.fromisoformat(text).replace(tzinfo=TZ).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def u(s):
    return quote(str(s), safe="")


def hidden(**kv):
    return "".join(f'<input type="hidden" name="{k}" value="{esc(str(v))}">' for k, v in kv.items())


def button(action, text, cls="", **kv):
    return f'<form method="post" action="{esc(action)}">{hidden(**kv)}<button class="{cls}">{esc(text)}</button></form>'


def options(pairs, cur):
    return "".join(f'<option value="{esc(v)}"{" selected" if v == cur else ""}>{esc(t)}</option>' for v, t in pairs)


def figure(store, pid, *wanted, cls="", alt=""):
    f = store.best_figure(pid, *wanted)
    return f'<img class="{cls}" src="/figur/{u(pid)}/{u(f[0])}?v={f[1]}" alt="{esc(alt)}">' if f else ""


# ------------------------------------------------------------- Besucher
def who_card(store, p, mood):
    pl = p["payload"]
    role, quote_ = ans.as_text(pl.get("role")), ans.as_text(pl.get("quote"))
    wanted = [mood] if mood else [ans.as_text(pl.get("defaultEmotion"))]
    return (f'<div class="p-who">{figure(store, p["id"], *wanted, alt="Zeichnung von " + p["name"])}<div>'
            f'<h1>{esc(p["name"])}</h1>' + (f"<p>{esc(role)}</p>" if role else "")
            + (f'<p class="p-quote">„{esc(quote_)}“</p>' if quote_ else "") + "</div></div>")


def profile_html(p):
    pl, out = p["payload"], []
    demo = ans.as_dict(pl.get("demographics"))
    facts = [("Alter", ans.as_text(pl.get("age")))] + [(label, ans.as_text(demo.get(k))) for k, label in ans.DEMO]
    facts = [(k, esc(v)) for k, v in facts if v]
    if facts:
        out.append(af.card("Zur Person", af.facts(facts)))
    for k, label in ans.TEXTS:
        if k != "quote" and ans.as_text(pl.get(k)):
            out.append(af.card(label, f'<p class="p-text">{esc(ans.as_text(pl[k]))}</p>'))
    for k, label in ans.LISTS:
        if ans.as_list(pl.get(k)):
            out.append(af.card(label, "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in ans.as_list(pl[k])) + "</ul>"))
    tc, apps = ans.sap(pl)
    if tc or apps:
        out.append(af.card("Arbeitet in SAP mit", "<ul>" + "".join(
            f"<li><b>{esc(t)}</b>{' ' + esc(x) if x else ''}</li>" for t, x in tc)
            + "".join(f"<li>{esc(a)}</li>" for a in apps) + "</ul>"))
    return "".join(out) or af.empty("Es gibt noch keinen Steckbrief.")


def categories(p):
    iv = ans.as_dict(p["payload"].get("interview"))
    cats = [c for c in iv.get("categories") or [] if isinstance(c, dict)] if isinstance(iv.get("categories"), list) else []
    return [(ans.as_text(c.get("id")), ans.as_text(c.get("name"))) for c in cats if ans.as_text(c.get("id"))]


def known_html(p, code, rows, token):
    """„Das wurde schon gefragt“: ein Tipp zeigt die gespeicherte Antwort, ohne Modell."""
    known = [r for r in rows if r["status"] == "confirmed"]
    ids = {r["id"] for r in known}
    if not known:
        return ""

    def item(r, follow=False):
        return (f'<li class="{"p-follow" if follow else ""}">'
                + button(f"/c/{u(code['id'])}/frage", r["question"], e=r["id"], g=token) + "</li>"
                + "".join(item(x, True) for x in known if x["parent"] == r["id"] and not follow))
    top = [r for r in known if r["parent"] not in ids or not r["parent"]]
    out, cats = [], categories(p)
    seen = {c for c, _ in cats}
    for cid, name in cats + [("", "Weitere Fragen")]:
        rs = [r for r in top if (r["category"] == cid if cid else r["category"] not in seen)]
        if rs:
            out.append(f"<details><summary>{esc(name)} ({len(rs)})</summary><ul>{''.join(map(item, rs))}</ul></details>")
    return af.card("Das wurde schon gefragt", f'<div class="p-known">{"".join(out)}</div>')


def visit(store, p, code, place, talk, token, error="", is_expert=False):
    turns = talk["turns"] if talk else []
    out = []
    for t in turns:
        basis = ""
        if t["kind"] == "entry":
            by = f" · {esc(t['author'])}" if t.get("author") else ""
            basis = f"<small>Gespeicherte Antwort auf: „{esc(t['basis'])}“{by}</small>"
        elif t["kind"] == "wiki":
            w = t["wiki"]
            page = f'<a href="{esc(w["url"])}">{esc(t["basis"])}</a>' if w["url"] else esc(t["basis"])
            take = (f' · <a href="/p/{u(p["id"])}/neu?aus={w["id"]}&amp;frage={u(t["q"])}&amp;ort={u(place["key"])}">Als '
                    "Eintrag übernehmen</a>") if is_expert else ""
            basis = f"<small>Aus dem Wiki: {page}, Abschrift vom {when(w['at'], True)}{take}</small>"
        elif t["kind"] == "profile":
            basis = f"<small>Aus dem Steckbrief ({esc(t['basis'])}), von einer KI formuliert.</small>"
        elif t["kind"] == "unknown":
            basis = "<small>Ihre Frage ist notiert. Sobald ein Experte antwortet, weiß ich es überall.</small>"
        out.append(f'<div class="p-turn"><div class="p-q">{esc(t["q"])}</div>'
                   f'<div class="p-a">{esc(t["a"])}{basis}</div></div>')
    mood = "confused" if turns and turns[-1]["kind"] == "unknown" else ""
    ask = (f'<form class="p-ask" method="post" action="/c/{u(code["id"])}/frage" id="frage">{hidden(g=token)}'
           '<textarea name="q" rows="2" maxlength="500" required aria-label="Ihre Frage" '
           'placeholder="Ihre Frage"></textarea><button class="primary">Fragen</button></form>'
           f'<p class="p-note">{kept(code)} Bitte keine Namen eingeben. {esc(p["name"])} ist erfunden; eine KI sucht die '
           'passende Antwort heraus.</p>')
    new = (f'<p><a href="/c/{u(code["id"])}">Neues Gespräch</a></p>' if turns else "")
    body = ('<div class="p-visit">' + af.msg(error, True) + who_card(store, p, mood)
            + f'<p class="p-note">Standort: {esc(place["label"])}</p>'
            + f'<div id="gespraech">{"".join(out)}</div>' + ask + new
            + known_html(p, code, store.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", p["id"]), token)
            + f'<details class="p-more"><summary>Steckbrief ansehen</summary>{profile_html(p)}</details></div>')
    return body


# --------------------------------------------------- Experten, Gastgeber
def badge(status):
    return af.badge(*STATUS[status])


def persona_list(store, who, expert):
    ps = [p for p in store.personas() if who["host"] or p["id"] in expert]
    if not ps and not who["host"]:
        return af.pagehead("Personas") + af.empty(
            "Eine Persona erreichen Sie über ihren QR-Code. Scannen Sie ihn mit der Kamera Ihres Telefons.")
    rows = []
    for p in ps:
        n = {r["status"]: r["n"] for r in store.rows(
            "SELECT status, COUNT(*) n FROM entries WHERE persona=? GROUP BY status", p["id"])}
        rows.append(f'<tr><td>{figure(store, p["id"], cls="p-small")}</td>'
                    f'<td><a href="/p/{u(p["id"])}">{esc(p["name"])}</a></td>'
                    f'<td>{n.get("open", 0)}</td><td>{n.get("proposed", 0)}</td><td>{n.get("confirmed", 0)}</td></tr>')
    return af.pagehead("Personas") + af.table(
        "<th></th><th>Name</th><th>Offene Fragen</th><th>Vorschläge</th><th>Bestätigt</th>", rows,
        "Noch keine Persona. Sie entstehen in BDT und kommen über die Schnittstelle hierher (Hilfe: „BDT anschließen“).")


def entry_table(store, p, es, places, empty, ort):
    rows, is_open = [], all(e["status"] == "open" for e in es)
    for e in es:
        a = e.get("asked")
        asked = f'{a["count"]} × ({esc(", ".join(places.get(k, k) for k in a["places"]))})' if a else ""
        rows.append(f'<tr><td><a href="/p/{u(p["id"])}/e/{u(e["id"])}{ort}">{esc(e["question"])}</a></td>'
                    + ("" if is_open else f'<td>{esc(e["answer"][:160])}</td>') + f"<td>{asked}</td></tr>")
    return af.table("<th>Frage</th>" + ("" if is_open else "<th>Antwort</th>") + "<th>Gefragt</th>", rows, empty)


def persona_page(store, p, who, is_expert, ort, message=""):
    es = store.entries(p["id"])
    places = {x["key"]: x["label"] for x in store.places()}
    q = f"?ort={u(ort)}" if ort else ""
    by = lambda s: [e for e in es if e["status"] == s]  # noqa: E731
    opened = sorted(by("open"), key=lambda e: -(e.get("asked") or {"count": 0})["count"])
    new = f'<a class="oaap-btn" href="/p/{u(p["id"])}/neu{q}">Neuer Eintrag</a>' if is_expert else ""
    admin = f'<a class="oaap-btn danger" href="/p/{u(p["id"])}/loeschen">Löschen</a>' if who["admin"] else ""
    n = store.one("SELECT COUNT(*) n FROM wiki_proposals WHERE persona=? AND state='open'", p["id"])["n"]
    wiki = f'<a class="oaap-btn" href="/p/{u(p["id"])}/wiki">Wiki{f" ({n} {'Vorschlag' if n == 1 else 'Vorschläge'})" if n else ""}</a>'
    space = f'<a class="oaap-btn" href="/p/{u(p["id"])}/raum">Im Raum</a>' if who["host"] else ""
    out = [af.back("/"), af.pagehead(p["name"], f'<div class="p-row">{new}{wiki}{space}{admin}</div>'), af.msg(message)]
    if ort in places:
        out.append(f'<p class="p-note">Sie antworten vom Standort {esc(places[ort])}.</p>')
    if not is_expert:
        out.append('<p class="p-note">Fragen beantworten kann nur, wer unten als Experte steht.</p>')
    out.append(af.card(f"Offene Fragen ({len(opened)})", entry_table(store, p, opened, places, "Keine offene Frage.", q)))
    if by("proposed"):
        out.append(af.card(f"Vorschläge ({len(by('proposed'))})", '<p class="p-note">Für Besucher unsichtbar, bis ein '
                           "Gastgeber sie bestätigt.</p>" + entry_table(store, p, by("proposed"), places, "", q)))
    out.append(af.card(f"Bestätigt ({len(by('confirmed'))})", entry_table(store, p, by("confirmed"), places,
                                                                         "Noch keine Antwort.", q)))
    if by("withdrawn"):
        out.append(af.card(f"Zurückgezogen ({len(by('withdrawn'))})", entry_table(store, p, by("withdrawn"), places, "", q)))
    if is_expert:
        me = store.one("SELECT show_name FROM people WHERE uid=?", who["uid"])
        on = bool(me and me["show_name"])
        out.append(af.card("Mein Name", f"<p>Besucher sehen bei Ihren Antworten {'Ihren Namen' if on else 'keinen Namen'}."
                           "</p>" + button(f"/p/{u(p['id'])}/name", "Namen verbergen" if on else "Namen zeigen",
                                           show="0" if on else "1")))
    if who["host"]:
        out.append(experts_card(store, p))
    out.append(f'<details class="p-more"><summary>Steckbrief</summary>{who_card(store, p, "")}{profile_html(p)}</details>')
    return "".join(out)


def experts_card(store, p):
    rows, act = [], f"/p/{u(p['id'])}/experten"
    for e in store.experts(p["id"]):
        pending = e["state"] == "pending"
        b = button(act, "Freigeben", "primary", do="ok", user=e["user"]) if pending else ""
        b += button(act, "Ablehnen" if pending else "Entfernen", do="weg", user=e["user"])
        if e["uid"] and not pending:
            b += button(act, "Person vergessen", "danger", do="vergessen", uid=e["uid"])
        state = af.badge("möchte Experte sein", "warn") if pending else \
            af.badge("aktiv", "ok") if e["uid"] else af.badge("noch nicht hier gewesen")
        rows.append(f'<tr><td>{esc(e["user"])}</td><td>{esc(e["name"] or "")}</td><td>{state}</td>'
                    f'<td><div class="p-row">{b}</div></td></tr>')
    return af.card("Experten", '<p class="p-note">Ihre Antworten gelten sofort an allen Standorten. „Person vergessen“ '
                   "nimmt die Rechte bei allen Personas und ersetzt den Namen durch „ehemaliger Experte“.</p>"
                   + af.table("<th>Benutzer</th><th>Name</th><th>Stand</th><th></th>", rows, "Noch keine Experten.")
                   + f'<form class="oaap-form p-form" method="post" action="{act}">{hidden(do="neu")}<label>Benutzernamen, '
                   'einer je Zeile (auch eine ganze Teilnehmerliste)<textarea name="users" required></textarea></label>'
                   "<div><button>Hinzufügen</button></div></form>")


def entry_form(action, question, answer, rev="", label="Speichern", extra=""):
    return (f'<form class="oaap-form p-form" method="post" action="{esc(action)}">{hidden(rev=rev, do="antwort")}{extra}'
            f'<label>Frage<textarea name="question" maxlength="4000" required rows="2">{esc(question)}</textarea></label>'
            f'<label>Antwort<textarea name="answer" maxlength="4000" required rows="6">{esc(answer)}</textarea></label>'
            '<p class="p-note">Die Antwort erscheint Wort für Wort so. Schreiben Sie sie in der Ich-Form der Persona, '
            f'ohne Namen echter Personen. Sie gilt sofort an allen Standorten.</p><div><button class="primary">{label}'
            "</button></div></form>")


def new_entry(p, ort, passage=None, question=""):
    back = f"/p/{u(p['id'])}" + (f"?ort={u(ort)}" if ort else "")
    note, d = "", ("", "")
    if passage:
        d = question or passage["head"].split(" › ")[-1] or passage["title"], passage["text"]
        note = (f'<p class="p-note">Aus dem Wiki: {esc(passage["label"])}. Der Eintrag merkt sich Seite und Fassung. '
                "Danach gehört der Text der Persona; Änderungen im Wiki ändern ihn nicht.</p>")
    return af.back(back, p["name"]) + af.pagehead("Neuer Eintrag") + af.card(
        "", note + entry_form(f"/p/{u(p['id'])}/neu", *d, extra=hidden(ort=ort, aus=passage["id"] if passage else "")))


def wiki_ref(store, p, e):
    if not e["wiki"]:
        return ""
    ref = json.loads(store.entry_row(p["id"], e["id"])["wiki"])
    name = f'<a href="{esc(ref["url"])}">{esc(ref["title"])}</a>' if ref["url"] else esc(ref["title"])
    return name + (" " + af.badge("Seite hat sich seither geändert", "warn") if kn.moved_on(store, p["id"], ref) else "")


def entry_page(store, p, e, who, is_expert, mine, ort, error="", draft=None):
    base = f"/p/{u(p['id'])}"
    act = f"{base}/e/{u(e['id'])}"
    places = {x["key"]: x["label"] for x in store.places()}
    parent = store.entry(p["id"], e["parentId"]) if e["parentId"] else None
    after = store.entry(p["id"], e["askedAfter"]) if e["askedAfter"] else None
    a = e.get("asked")
    facts = [("Stand", badge(e["status"])), ("Herkunft", esc(ORIGIN[e["serverOrigin"]])),
             ("Aus der Wiki-Seite", wiki_ref(store, p, e)), ("Verfasser", esc(e["author"])), ("Standort", esc(places.get(e["place"], e["place"] or ""))),
             ("Folgefrage zu", esc(parent["question"]) if parent else ""),
             ("Gestellt nach", esc(after["question"]) if after else ""),
             ("Gefragt", f'{a["count"]} ×, zuletzt {when(a["last"])}: '
              + esc(", ".join(f"{places.get(k, k)} {n} ×" for k, n in a["places"].items())) if a else ""),
             ("Geändert", f'{when(e["changedAt"])} von {esc(e["changedBy"])}'),
             ("Andere Formulierungen", esc("; ".join(e["aliases"])))]
    out = [af.back(base + (f"?ort={u(ort)}" if ort else ""), p["name"]), af.msg(error, True),
           af.pagehead(e["question"]), af.card("", af.facts(facts) + (
               f'<h2>Antwort</h2><p class="p-text">{esc(e["answer"])}</p>' if e["answer"] else ""))]
    if is_expert and (e["status"] == "open" or mine):
        d = draft or (e["question"], e["answer"])
        out.append(af.card("Antworten" if e["status"] == "open" else "Meine Antwort ändern",
                           entry_form(act, *d, rev=e["revision"], extra=hidden(ort=ort))))
    if is_expert and e["status"] == "open":
        known = [(x["id"], x["question"][:140]) for x in store.entries(p["id"], "confirmed", False)]
        if known:
            out.append(af.card("Schon beantwortet?", '<p class="p-note">Die Frage wird eine weitere Formulierung des '
                               "gewählten Eintrags und verschwindet hier.</p>"
                               f'<form class="oaap-form" method="post" action="{act}">{hidden(do="alias", rev=e["revision"])}'
                               f'<label>Eintrag<select name="target">{options(known, "")}</select></label>'
                               "<div><button>Zuordnen</button></div></form>"))
    b = ""
    if who["host"] and e["status"] in ("proposed", "withdrawn") and e["answer"]:
        b += button(act, "Bestätigen", "primary", do="ok", rev=e["revision"])
    if (who["host"] or mine) and e["status"] in ("proposed", "confirmed"):
        b += button(act, "Zurückziehen", do="weg", rev=e["revision"])
    if who["host"] and e["serverOrigin"] == "page" and e["status"] == "open":
        b += button(act, "Frage löschen", "danger", do="loeschen", rev=e["revision"])
    if b:
        out.append(f'<div class="p-row">{b}</div>')
    if e["statusHistory"]:
        out.append(af.card("Verlauf", "<ul>" + "".join(
            f'<li>{when(h["at"])}: {esc(STATUS[h["status"]][0])} ({esc(h["by"])})</li>' for h in e["statusHistory"])
            + "</ul>"))
    return "".join(out)


def places_page(store, message="", error=""):
    used = {}
    for c in store.codes():
        used[c["place"]] = used.get(c["place"], 0) + 1
    rows = [f'<tr><td>{esc(x["label"])}</td><td><code>{esc(x["key"])}</code></td><td>{used.get(x["key"], 0)}</td><td>'
            + ("" if x["key"] in used else button("/standorte", "Entfernen", do="weg", key=x["key"])) + "</td></tr>"
            for x in store.places()]
    return (af.pagehead("Standorte") + af.msg(message) + af.msg(error, True)
            + af.table("<th>Name</th><th>Schlüssel</th><th>QR-Codes</th><th></th>", rows, "Noch kein Standort.")
            + af.card("Neuer Standort", f'<form class="oaap-form" method="post" action="/standorte">{hidden(do="neu")}'
                      '<label>Name, etwa „Stand 3“<input name="label" maxlength="200" required></label>'
                      "<div><button class=\"primary\">Anlegen</button></div></form>"))


def code_fields(store, c):
    ps = [(p["id"], p["name"]) for p in store.personas()]
    pl = [(x["key"], x["label"]) for x in store.places()]
    return (f'<label>Persona<select name="persona">{options(ps, c["persona"])}</select></label>'
            f'<label>Standort<select name="place">{options(pl, c["place"])}</select></label>'
            f'<label>Für<select name="kind">{options(list(KIND.items()), c["kind"])}</select></label>'
            f'<label>Gilt ab (leer: sofort)<input type="datetime-local" name="from" value="{local_input(c["validFrom"])}"></label>'
            f'<label>Gilt bis (leer: ohne Ende)<input type="datetime-local" name="until" value="{local_input(c["validUntil"])}"></label>'
            f'<label>Gespräche speichern<select name="history">{options([("0", "nein"), ("1", "ja")], str(int(c["history"])))}'
            "</select></label>"
            f'<label>Tage bis zum Löschen<input type="number" name="days" min="1" max="365" value="{c["historyDays"]}"></label>')


def codes_page(store, error=""):
    ps = {p["id"]: p["name"] for p in store.personas()}
    pl = {x["key"]: x["label"] for x in store.places()}
    rows = []
    for c in store.codes():
        shut = store.code_closed(c)
        rows.append(f'<tr><td><a href="/codes/{u(c["id"])}">{esc(c["id"])}</a></td><td>{esc(ps.get(c["persona"], ""))}</td>'
                    f'<td>{esc(pl.get(c["place"], ""))}</td><td>{KIND[c["kind"]]}</td>'
                    f'<td>{af.badge(shut, "warn") if shut else af.badge("gilt", "ok")}</td></tr>')
    if ps and pl:
        blank = {"persona": "", "place": "", "kind": "visitor", "validFrom": None, "validUntil": None, "history": False,
                 "historyDays": 30}
        form = (f'<form class="oaap-form" method="post" action="/codes">{code_fields(store, blank)}'
                '<div><button class="primary">Anlegen</button></div></form>')
    else:
        form = "<p>Dafür braucht es zuerst eine Persona und einen Standort.</p>"
    return (af.pagehead("QR-Codes") + af.msg(error, True) + af.table(
        "<th>Code</th><th>Persona</th><th>Standort</th><th>Für</th><th>Stand</th>", rows, "Noch kein QR-Code.")
        + af.card("Neuer QR-Code", form))


def code_page(store, c, url, message="", error=""):
    act, shut = f"/codes/{u(c['id'])}", store.code_closed(c)
    return (af.back("/codes") + af.pagehead(f"QR-Code {c['id']}", f'<a class="oaap-btn" href="{act}/druck">Zum Drucken</a>')
            + af.msg(message) + af.msg(error, True) + (af.msg(shut, True) if shut else "")
            + af.card("", f'<img class="p-qr" src="{act}/qr.svg" alt="QR-Code"><p><a href="{esc(url)}">{esc(url)}</a></p>'
                      f'<div class="p-row"><a class="oaap-btn" href="{act}/qr.png" download>PNG</a>'
                      f'<a class="oaap-btn" href="{act}/qr.svg" download>SVG</a>'
                      + button(act, "Entsperren" if c["locked"] else "Sperren", "" if c["locked"] else "danger",
                               do="sperre", rev=c["revision"], locked="0" if c["locked"] else "1") + "</div>")
            + af.card("Einstellungen", f'<form class="oaap-form" method="post" action="{act}">'
                      f'{hidden(do="speichern", rev=c["revision"])}{code_fields(store, c)}'
                      "<div><button class=\"primary\">Speichern</button></div></form>"))


def print_page(store, c, p, place, url):
    call = "Wissen Sie es besser? Antworten Sie hier." if c["kind"] == "expert" else "Fragen Sie mich."
    return ('<!doctype html><html lang="de"><head><meta charset="utf-8"><title>QR-Code</title><style>'
            "body{font-family:sans-serif;text-align:center;margin:2cm;color:#000;background:#fff}h1{font-size:32pt;margin:0}"
            "p{font-size:18pt}.f{height:7cm}.q{width:8cm}small{font-size:10pt}</style></head><body>"
            f'{figure(store, p["id"], cls="f")}<h1>{esc(p["name"])}</h1><p>{call}</p>'
            f'<img class="q" src="/codes/{u(c["id"])}/qr.svg" alt="QR-Code"><p><small>{esc(url)}<br>'
            f'{esc(place["label"])}</small></p></body></html>')


def kept(code):
    """Was von einem Gespräch bleibt, als Satz für Besucher; gilt auf der Seite und im Raum."""
    return (f"Dieses Gespräch wird {code['historyDays']} Tage gespeichert, ohne Ihren Namen." if code["history"]
            else "Gespeichert werden nur offene Fragen, nicht dieses Gespräch.")


HOW = (("web", "Web-Seite"), ("list", "Liste im Raum"), ("voice", "Gesprochen"))


def asked_html(store, f, ps):
    """Welche Fragen wie oft und auf welchem Weg (seit 0.4.0), und die Lücken."""
    seen = {}
    for r in store.rows("SELECT * FROM asks"):
        if (f["persona"] and r["persona"] != f["persona"]) or (f["place"] and r["place"] != f["place"]) or \
                (f["from"] and r["day"] < f["from"]) or (f["to"] and r["day"] > f["to"]):
            continue
        k = seen.setdefault((r["persona"], r["entry"]), {})
        k[r["how"]] = k.get(r["how"], 0) + r["n"]
    names = {(r["persona"], r["id"]): r["question"] for r in store.rows("SELECT persona, id, question FROM entries")}
    total = lambda k: sum(k.get(h, 0) for h, _ in HOW)       # noqa: E731
    cells = lambda k: "".join(f"<td>{k.get(h, 0)}</td>" for h, _ in HOW) + f"<td>{total(k)}</td><td>{k.get('interview', 0)}</td>"     # noqa: E731
    known = sorted((x for x in seen.items() if x[0][1] and x[0] in names), key=lambda x: (-total(x[1]), -x[1].get("interview", 0), names[x[0]]))
    rows = [f'<tr><td><a href="/p/{u(p)}/e/{u(e)}">{esc(names[p, e])}</a></td><td>{esc(ps.get(p, p))}</td>{cells(k)}</tr>'
            for (p, e), k in known[:50]]
    rest = {}
    for (p, e), k in seen.items():
        if (p, e) not in names:
            for h, n in k.items():
                rest[h] = rest.get(h, 0) + n
    if rest:
        rows.append(f"<tr><td>ohne eigenen Eintrag (Wiki, Steckbrief, unbekannt, entfernt)</td><td></td>{cells(rest)}</tr>")
    gaps = sorted(((p, *r) for p in ps if f["persona"] in ("", p) for r in export.rows(store, "fragen", {**f, "persona": p})),
                  key=lambda r: -r[4])
    open_ = [f'<tr><td><a href="/p/{u(p)}/e/{u(eid)}">{esc(q)}</a></td><td>{esc(name)}</td><td>{n}</td>'
             f"<td>{when(last) if last else ''}</td></tr>" for p, name, eid, q, n, _, _, last in gaps[:30]]
    return (af.card("Was gefragt wurde", '<p class="p-note">Gezählt wird ohne Namen, seit Version 0.4.0. „Im Interview gehört“ '
                    "zählt nicht zur Summe, denn dort fragt niemand selbst.</p>" + (
                        f'<p class="p-note">Die 50 häufigsten von {len(known)}.</p>' if len(known) > 50 else "") + af.table(
                        "<th>Frage</th><th>Persona</th>" + "".join(f"<th>{t}</th>" for _, t in HOW)
                        + "<th>Summe</th><th>Im Interview gehört</th>", rows, "Noch keine Frage."))
            + af.card(f"Noch ohne Antwort ({len(gaps)})", af.table("<th>Frage</th><th>Persona</th><th>Gefragt</th><th>Zuletzt</th>", open_,
                                                                "Keine offene Frage.")
                      + ('<p class="p-note">Die 30 häufigsten. Alle stehen in der Ausgabe.</p>' if len(gaps) > 30 else "")))


def report(store, f):
    """Auswertung: Zahlen, Gespräche, Ausgabe. `f`: place, persona, from, to."""
    ps, pl = {p["id"]: p["name"] for p in store.personas()}, {x["key"]: x["label"] for x in store.places()}
    bar = ('<form class="oaap-filter" method="get" action="/auswertung">'
           f'<label>Persona<select name="persona">{options([("", "alle"), *ps.items()], f["persona"])}</select></label>'
           f'<label>Standort<select name="place">{options([("", "alle"), *pl.items()], f["place"])}</select></label>'
           f'<label>Von<input type="date" name="from" value="{esc(f["from"])}"></label>'
           f'<label>Bis<input type="date" name="to" value="{esc(f["to"])}"></label><button>Anzeigen</button></form>')
    n = {}
    for r in store.rows("SELECT * FROM stats"):
        if (f["persona"] and r["persona"] != f["persona"]) or (f["place"] and r["place"] != f["place"]) or \
                (f["from"] and r["day"] < f["from"]) or (f["to"] and r["day"] > f["to"]):
            continue
        k = n.setdefault((r["persona"], r["place"]), {})
        k[r["kind"]] = k.get(r["kind"], 0) + r["n"]
    kinds = ("entry", "wiki", "profile", "unknown", "away", "model")
    rows = [f"<tr><td>{esc(ps.get(p, p))}</td><td>{esc(pl.get(o, o))}</td>" + "".join(f"<td>{k.get(x, 0)}</td>" for x in kinds)
            + "</tr>" for (p, o), k in sorted(n.items())]
    talks = store.conversations(f["place"], f["from"], f["to"], f["persona"])
    shown = []
    for t in reversed(talks[-50:]):
        lines = "".join(f'<p><b>{esc(x["question"])}</b><br>{esc(x["answer"])}</p>' for x in t["turns"])
        shown.append(f'<details><summary>{when(t["started"])}, {esc(pl.get(t["place"], t["place"]))}, '
                     f'{len(t["turns"])} Fragen</summary>{lines}</details>')
    export = (f'<form class="oaap-form" method="post" action="/export">'
              f'{hidden(persona=f["persona"], place=f["place"], **{"from": f["from"], "to": f["to"]})}'
              '<label>Was<select name="what"><option value="fragen">Offene Fragen</option><option value="eintraege">Alle '
              'Einträge</option><option value="gespraeche">Gespräche</option></select></label>'
              '<label>Format<select name="format"><option value="csv">CSV</option><option value="json">JSON</option></select>'
              "</label><p class=\"p-note\">Es gilt die Auswahl oben; der Zeitraum zählt für Fragen und Gespräche. Eine "
              "Datei außerhalb der App löscht niemand automatisch. Gesprächstexte können Menschen erkennbar machen. "
              "Jede Ausgabe wird protokolliert.</p><div><button>Herunterladen</button></div></form>")
    log = "".join(f'<li>{when(a["at"])}: {esc(a["what"])} ({esc(store.author_name(a["who"]))})</li>'
                  for a in store.rows("SELECT * FROM audit ORDER BY rowid DESC LIMIT 20"))
    return (af.pagehead("Auswertung") + bar + af.card("Fragen", af.table(
        "<th>Persona</th><th>Standort</th><th>Bestätigte Antwort</th><th>Aus dem Wiki</th><th>Aus dem Steckbrief</th><th>Unbekannt</th>"
        "<th>Ohne Modell nicht möglich</th><th>Aufrufe des Modells</th>", rows, "Noch keine Frage.")) + asked_html(store, f, ps)
        + af.card(f"Gespräche ({len(talks)})", ("<p class=\"p-note\">Die letzten 50. Alle stehen in der Ausgabe.</p>"
                                                if len(talks) > 50 else "")
                  + ("".join(shown) or af.empty("Keine gespeicherten Gespräche. Das schalten Sie je QR-Code ein.")))
        + af.card("Ausgabe", export) + (af.card("Protokoll", f"<ul>{log}</ul>") if log else ""))
