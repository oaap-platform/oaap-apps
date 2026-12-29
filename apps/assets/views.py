"""Die Seiten der Assets (RFC-0167 §3, §4). Titel, Schilder und Orte sind fremder Text und gehen nur maskiert hinaus."""
import json
import re
from datetime import datetime
from html import escape as esc
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import appframe as af
from etikett import MIDDLES, PER_PAGE, SHEETS
from store import KINDS, MAX_ACTIONS

try:
    TZ = ZoneInfo("Europe/Berlin")
except ZoneInfoNotFoundError:
    TZ = None       # Entwicklungsrechner ohne Zeitzonentabelle: seine eigene Ortszeit

STYLE = """
.a-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.a-row form{margin:0}a.oaap-btn{display:inline-flex;align-items:center}
.a-one{max-width:44rem;margin:0 auto}.a-pic{max-width:100%;max-height:16rem;background:#fff;border-radius:8px}
.a-go{display:grid;gap:12px;margin:var(--oaap-space-3) 0}.a-go .oaap-btn{min-height:52px;justify-content:center;font-size:1.1rem;text-align:center}
.a-plate{border:2px solid var(--oaap-color-border);border-radius:6px;padding:8px 14px;width:fit-content;max-width:100%;overflow-wrap:anywhere}
.a-plate dt{font-size:.85em;color:var(--oaap-color-text-muted)}.a-plate dd{margin:0 0 6px}
.oaap-form .a-tick,.a-tick{display:flex;flex-direction:row;align-items:center;gap:8px}.a-tick input{width:auto;flex:none;margin:0}
.a-two{display:grid;grid-template-columns:minmax(8rem,1fr) 2fr;gap:8px}.a-note{font-size:.9em;color:var(--oaap-color-text-muted)}
.a-lab input{width:9rem}#scan-bild{width:100%;max-width:24rem}.oaap-form textarea{font:inherit;min-height:7rem}
#ar{display:none}#ar:xr-overlay{display:block;position:fixed;inset:0;background:none;color:#fff}
#arm{position:absolute;top:1rem;left:1rem;right:1rem;margin:0;padding:.6rem .8rem;border-radius:.5rem;background:#10233fe8}
#arleiste{position:absolute;bottom:1rem;left:.6rem;right:.6rem;display:flex;flex-wrap:wrap;gap:8px;justify-content:center;align-items:center}
#arleiste button{min-height:48px;margin:0}#arleiste input{flex:1 1 55%;min-height:40px}#armeter{background:#10233fe8;padding:.3rem .6rem;border-radius:.5rem;min-width:5rem;text-align:center}
#arton{position:absolute;top:4.6rem;left:1rem;margin:0;padding:.3rem .7rem;border-radius:.5rem;background:#10233fe8;font-size:.9rem}
#arliste,#areinst,.a-reihe,.a-fenster{flex:1 1 100%;min-width:0}#arliste{max-height:42vh;overflow:auto;background:#10233fe8;border-radius:.6rem;padding:.4rem}
#arliste button{display:block;width:100%;text-align:left;margin:0 0 6px;white-space:normal}.a-fenster{background:#10233fe8;border-radius:.6rem;padding:.6rem;color:#fff}.a-fenster p{margin:0 0 .5rem}.a-fenster>button{display:block;width:100%;text-align:left;white-space:normal}#arleiste .a-fenster>button{margin-top:8px}#arsp{width:100%;min-height:3rem;touch-action:none;user-select:none;-webkit-user-select:none}#arliste p{margin:.2rem .3rem;font-size:.85rem;color:#dbe4f3}#areinst{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:center}
.a-reihe{display:flex;gap:8px}.a-reihe button{flex:1 1 0;min-width:0;padding-left:4px;padding-right:4px}
#ar [hidden],#raum [hidden]{display:none!important}
.a-sub{margin-left:26px}.a-sub:has(:disabled){opacity:.55}.oaap-table input[type=checkbox]{width:auto}@media(max-width:600px){.a-two{grid-template-columns:1fr}}
"""


def when(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ).strftime("%d.%m.%Y %H:%M") if iso else ""


def options(pairs, chosen):
    return "".join(f'<option value="{esc(k)}"{" selected" if k == chosen else ""}>{esc(t)}</option>' for k, t in pairs)


def button(action, text, cls="", confirm="", **fields):
    return (f'<form method="post" action="{esc(action)}"' + (f' data-confirm="{esc(confirm)}"' if confirm else "") + ">"
            + "".join(f'<input type="hidden" name="{k}" value="{esc(str(x))}">' for k, x in fields.items())
            + f'<button class="{cls}">{esc(text)}</button></form>')


def listing(store, who, q):
    rows, editor = store.assets(who["editor"]), who["editor"]
    kinds = sorted({a["kind"] for a in rows})
    query = af.Query(q, filters=("art",), default_sort="titel")
    art = query.filters["art"]
    n = {r["asset"]: r["n"] for r in store.rows("SELECT asset, count(*) AS n FROM labels WHERE state='active' GROUP BY asset")}

    def row(a):
        off = " " + af.badge("abgeschaltet", "warn") if a["state"] != "active" else ""
        more = (f'<td>{len(a["actions"]) or af.badge("kein Ziel", "warn")}</td><td>{n.get(a["id"], 0)}</td>' if editor else "")
        return f'<tr><td><a href="/a/{a["id"]}">{esc(a["title"])}</a>{off}</td><td>{esc(a["kind"])}</td>{more}</tr>'

    cols = [("Titel", "titel", lambda a: a["title"], ""), ("Art", "art", lambda a: a["kind"], "")]
    if editor:
        cols += [("Ziele", "", None, ""), ("Etiketten", "", None, "")]
    acts = ('<a class="oaap-btn primary" href="/neu">Neues Asset</a> <a class="oaap-btn" href="/drucken">Etiketten drucken</a>'
            if editor else "")
    return af.pagehead("Assets", acts) + af.list_report(
        query, [a for a in rows if not art or a["kind"] == art], cols, row, noun="Assets",
        empty_text="Noch kein Asset." + (" Legen Sie eines an, oder lesen Sie eine Tabelle ein." if editor else ""),
        choices=[("art", "Art", [(k, k) for k in kinds])])


def card(a, usable):
    """Was jeder sieht: Bild, Titel, Typenschild und die Ziele als Knöpfe."""
    go = "".join(f'<a class="oaap-btn primary" href="{esc(url)}">{esc(title)}</a>' if usable(url) else
                 f'<p class="a-note">„{esc(title)}“ ist gerade nicht freigegeben.</p>' for title, url in a["actions"])
    plate = ('<dl class="a-plate">' + "".join(f"<dt>{esc(k)}</dt><dd>{esc(x)}</dd>" for k, x in a["plate"]) + "</dl>"
             if a["plate"] else "")
    pic = f'<img class="a-pic" src="/a/{a["id"]}/bild?v={a["picture"]}" alt="">' if a["picture"] else ""
    return pic + (f'<div class="a-go">{go}</div>' if go else
                  '<p class="a-note">Für dieses Asset ist noch kein Ziel eingetragen.</p>') + plate


ROOM_SCRIPT = '<script type="module" src="/static/raum/ansehen.js"></script>'


BTN = '<button type="button" id="{}"{}>{}</button>'
TALK_SET = ('<div class="a-reihe">' + BTN.format("artx", "", "Text") + BTN.format("arka", "", "Blase") + BTN.format("ardr", "", "Dreht sich mit")
            + '</div><div class="a-reihe">' + BTN.format("arto", "", "Ton") + BTN.format("arla", "", "Stimme") + BTN.format("arvor", "", "Wie vorgegeben")
            + '</div><div class="a-reihe">' + BTN.format("arwid", " hidden", "Sprechen: aus") + "</div>")
# Mündlich fragen (D13): auf der Seite vorab erlauben, im Raum zustimmen, den erkannten Text bestätigen
TALK_ALLOW = ('<div id="armikro" hidden><p class="a-note" id="arsagt"></p><button type="button" class="oaap-btn" id="arerl">Sprechen erlauben</button></div>')
TALK_ASK = ('<div class="a-fenster" id="arja" hidden><p id="arjatext"></p><div class="a-reihe">' + BTN.format("arjawohl", "", "Einverstanden")
            + BTN.format("arnee", "", "Lieber nicht") + '</div></div><div class="a-fenster" id="arverst" role="status" hidden></div>')
TALK_ROW = ('<div class="a-reihe" id="ariv" hidden>' + BTN.format("arnae", "", "Nächste Frage") + BTN.format("arnoc", "", "Nochmal")
            + BTN.format("arpau", "", "Pause") + "</div>")
TALK_MORE = '<div class="a-reihe">' + BTN.format("arsp", " hidden", "Sprechen") + "</div>" + BTN.format("arfr", " hidden", "Fragen") + BTN.format("arme", " hidden", "Einstellungen")


def persona_at(store, goes):
    """Die Adresse des ersten Ziels, das ein Besucher-Code einer Persona im selben Mandanten sein kann (RFC-0167 D9).
    Ob dort wirklich eine Persona spricht, erfährt erst der Browser; sonst steht sie stumm da wie bisher."""
    for _, url in goes:
        p = urlparse(url)
        if store.site.beside(f"{p.scheme}://{p.netloc}".lower()) and re.fullmatch(r"/c/[A-Za-z0-9._:-]{1,100}", p.path):
            return f"{p.scheme}://{p.netloc}{p.path}"
    return ""


def values_at(store, goes):
    """Wo es die aktuellen Werte gibt: beim Chat desselben Mandanten, wenn ein Ziel eine Karte dort öffnet (0.6.0). Hat die Karte
    keine Tafel oder darf die Person sie nicht sehen, sagt es die Karte im Raum."""
    for _, url in goes:
        p = urlparse(url)
        m = re.fullmatch(r"karte=([0-9A-Za-z]{10})", p.query)
        if m and p.path in ("", "/") and store.site.beside(f"{p.scheme}://{p.netloc}".lower()):
            return f"{p.scheme}://{p.netloc}/api/board/at/{m[1].upper()}"
    return ""


def floor_page(store, a, lb):
    """Ein gescanntes Bodenetikett: „Im Raum ansehen“, wo der Browser es kann, und die Ziele. Kann er es nicht, sagt die
    Seite, womit es geht, und bietet auf Android Chrome an (0.3.0; vorher sprang sie weiter, und niemand erfuhr davon)."""
    goes = [(t, u) for t, u in a["actions"] if store.usable(u)]
    form = "maschine" if a["kind"].lower() == "maschine" else "bild" if a["picture"] else "schild"
    high = {"maschine": 0.5, "bild": 1.65 if a["kind"].lower() == "persona" else 1.0, "schild": 1.0}[form]
    data = {"code": lb["code"], "mm": lb["size"], "titel": a["title"], "schild": a["plate"], "form": form, "hoehe": high,
            "bild": f"/a/{a['id']}/bild?v={a['picture']}" if form == "bild" else "", "verhaeltnis": a["ratio"] or 1}
    spoken = persona_at(store, goes) if form == "bild" else ""
    data["spricht"] = spoken
    data["werte"] = values_at(store, goes) if form == "maschine" else ""
    buttons = "".join(f'<button type="button" data-ziel="{esc(u)}">{esc(t)}</button>' for t, u in goes)
    return (f'<div class="a-one">{af.pagehead(a["title"])}<p class="a-note">{esc(a["kind"])}</p>'
            f'<div id="raum" data-asset="{esc(json.dumps(data, ensure_ascii=False))}"><div class="a-go">'
            '<button type="button" class="oaap-btn primary" id="arstart" hidden>Im Raum ansehen</button></div>'
            '<p class="a-note" id="arsay" hidden>Halte die Kamera danach auf das Blatt am Boden. Die Bilder bleiben auf diesem Gerät.</p>'
            '<div id="arnein" hidden><p id="arweil"></p><div class="a-row" id="archrome" hidden><a class="oaap-btn" id="arlink" href="#">In Chrome öffnen</a>'
            '<button type="button" id="arkopie">Adresse kopieren</button></div></div><p id="are" role="status"></p>'
            f'{TALK_ALLOW if spoken else ""}'
            + ('<p class="a-note">Im Raum stehen die aktuellen Werte an der Maschine. Sie sind eine Auskunft, keine Sicherheitseinrichtung.</p>' if data["werte"] else "") +
            '<p class="a-note" id="arstumm" hidden>Die Persona ist gerade nicht zu erreichen. Im Raum steht nur ihr Bild.</p></div>'
            + card(a, store.usable) +
            '</div><div id="ar"><p id="arm" role="status">Gerät langsam bewegen, bis der Raum erkannt ist.</p><p id="arton" role="status" hidden></p><div id="arleiste">'
            f'{TALK_ASK if spoken else ""}'
            '<div id="arliste" hidden></div><div id="areinst" hidden><input type="range" id="arsk" min="0.3" max="2" step="0.05" aria-label="Größe"><span id="armeter"></span>'
            f'{TALK_SET if spoken else ""}</div>{TALK_ROW if spoken else ""}'
            '<button type="button" id="arsetz" hidden>Hier hinstellen</button><button type="button" id="arwo" hidden>Schild: oben</button>'
            f'<span class="a-row" id="arziele">{buttons}</span>{TALK_MORE if spoken else ""}<button type="button" id="arende">Beenden</button></div></div>')


def asset_page(store, who, a, editing=True, message=""):
    editor = who["editor"] and editing
    acts = (f'<a class="oaap-btn" href="/a/{a["id"]}/aendern">Ändern</a> <a class="oaap-btn" href="/drucken?a={a["id"]}">Drucken</a>'
            if editor else "")
    out = ('<div class="a-one">' + (af.back("/") if editing else "") + af.pagehead(a["title"], acts) + af.msg(message)
           + (af.msg("Abgeschaltet: Die Etiketten öffnen gerade nichts.", True) if a["state"] != "active" else "")
           + f'<p class="a-note">{esc(a["kind"])}</p>' + card(a, store.usable) + "</div>")
    if not editor:
        return out
    rows = []
    for lb in store.labels(a["id"]):
        kind, live, act = SHEETS[lb["sheet"]][2].split(",")[0], lb["state"] == "active", f"/etikett/{lb['code']}"
        size = f'{lb["size"]:g}'.replace(".", ",") + " mm"
        rows.append(
            f'<tr><td><code>{lb["code"]}</code></td><td>{kind}, {size}</td>' + (
                f'<td><form class="a-row a-lab" method="post" action="{act}"><input name="place" maxlength="80" value="{esc(lb["place"])}" '
                'aria-label="Ort des Etiketts" placeholder="Ort, etwa Nordseite"><input name="line" inputmode="decimal" '
                'aria-label="Länge der gedruckten 100-mm-Linie" placeholder="Linie in mm"><button>Speichern</button></form></td>'
                if live else f'<td>{esc(lb["place"])}</td>')
            + f'<td>{lb["scans"]}</td><td>' + (
                f'<div class="a-row"><a class="oaap-btn" href="/blatt?code={lb["code"]}">Drucken</a>'
                + button(act, "Zurückziehen", "danger", "Dieses Etikett öffnet danach nichts mehr, auch nicht nach erneutem Drucken. "
                         "Zurückziehen?", do="weg") + "</div>" if live else af.badge("zurückgezogen")) + "</td></tr>")
    return out + af.card("Etiketten", af.table("<th>Kennung</th><th>Bogen</th><th>Ort und Maß</th><th>Scans in 30 Tagen</th><th></th>",
                                               rows, "Noch kein Etikett. Es entsteht beim Drucken.")
                         + '<p class="a-note">Ist die gedruckte Linie nicht 100 mm lang, tragen Sie ihre Länge ein. Scans '
                           "werden je Tag gezählt, ohne Person.</p>")


def form(store, a, error=""):
    new = not a.get("id")
    act = "/neu" if new else f"/a/{a['id']}/aendern"
    kinds = sorted(set(KINDS) | {x["kind"] for x in store.assets()})
    acts = [list(x) for x in a["actions"]] + [["", ""]] * (MAX_ACTIONS - len(a["actions"]))
    plate = "\n".join(f"{k}: {x}" if k else x for k, x in a["plate"])
    fields = "".join(f'<div class="a-two"><input name="at{i}" maxlength="60" value="{esc(t)}" placeholder="Beschriftung" '
                     f'aria-label="Beschriftung {i + 1}"><input name="au{i}" id="au{i}" maxlength="600" value="{esc(url)}" '
                     f'placeholder="https://…" aria-label="Adresse {i + 1}"></div>' for i, (t, url) in enumerate(acts))
    out = (af.back("/" if new else f"/a/{a['id']}", "Zurück") + af.pagehead("Neues Asset" if new else a["title"]) + af.msg(error, True)
           + f'<form class="oaap-form" method="post" action="{act}"><label>Titel<input name="title" maxlength="80" required '
             f'value="{esc(a["title"])}"></label><label>Art<input name="kind" maxlength="40" list="arten" value="{esc(a["kind"])}">'
             f'</label><datalist id="arten">{"".join(f"<option>{esc(k)}</option>" for k in kinds)}</datalist>'
             f"<p>Ziele: Eines öffnet sich beim Scannen sofort, mehrere erscheinen als Knöpfe.</p>{fields}"
             '<div class="a-row"><button type="button" data-scan="au0" hidden>Erste Adresse von einem Etikett ablesen</button>'
             '<span id="scan-text" role="status"></span></div><video id="scan-bild" playsinline muted hidden></video>'
             f'<label>Typenschild, je Zeile „Bezeichnung: Wert“, höchstens 8<textarea name="plate" maxlength="1100">{esc(plate)}'
             "</textarea></label>"
             f'<label class="a-tick"><input type="checkbox" name="crop" value="1"{" checked" if a["crop"] else ""}> '
             "Vom Bild im Code nur den oberen Teil zeigen (für stehende Figuren)</label>"
             f'<label class="a-tick"><input type="checkbox" name="off" value="1"{" checked" if a["state"] == "inactive" else ""}> '
             'Abgeschaltet: Etiketten öffnen nichts</label><div><button class="primary">Speichern</button></div></form>')
    if new:
        return out + '<p class="a-note">Ein Bild fügen Sie nach dem Speichern hinzu.</p>'
    img = f'<p><img class="a-pic" src="/a/{a["id"]}/bild?v={a["picture"]}" alt=""></p>' if a["picture"] else ""
    return (out + af.card("Bild", img + f'<label>PNG, JPEG, WebP oder SVG<input type="file" accept="image/*" data-picture="/a/{a["id"]}/bild">'
                          '</label><p id="bild-text" role="status"></p>'
                          + (button(f"/a/{a['id']}/bildweg", "Bild entfernen") if img else ""))
            + af.card("Löschen", "<p>Die Etiketten öffnen danach nichts mehr. Die Kennungen werden nie neu vergeben.</p>"
                      + button(f"/a/{a['id']}/loeschen", "Asset löschen", "danger", f"„{a['title']}“ und seine Etiketten löschen?")))


def print_form(store, chosen, art, error=""):
    rows = [a for a in store.assets(False) if not art or a["kind"] == art]
    kinds = sorted({a["kind"] for a in store.assets(False)})
    pick = "".join(f'<a class="oaap-btn" href="/drucken?art={esc(quote(k))}">nur {esc(k)}</a>' for k in kinds) if len(kinds) > 1 else ""
    lines = [f'<tr><td><input type="checkbox" name="a" value="{a["id"]}" id="a{a["id"]}"'
             f'{" checked" if not chosen or a["id"] in chosen else ""}></td><td><label for="a{a["id"]}">{esc(a["title"])}</label></td>'
             f'<td>{esc(a["kind"])}</td><td>{"" if a["actions"] else af.badge("kein Ziel", "warn")}</td></tr>' for a in rows]
    if not lines:
        return af.pagehead("Etiketten drucken") + af.msg(error, True) + af.empty('Noch kein Asset. <a href="/neu">Neues Asset</a>')
    sheets = "".join(f'<label class="a-tick"><input type="checkbox" name="s" value="{k}" data-per="{PER_PAGE[k]}" data-word="{"Wand" if x[0] == "wall" else "Boden"}"'
                     f'{" checked" if k == "wand40" else ""}> {x[2]}</label>' for k, x in SHEETS.items() if k in PER_PAGE)
    return (af.pagehead("Etiketten drucken") + af.msg(error, True) + f'<div class="a-row">{pick}'
            + ('<a class="oaap-btn" href="/drucken">alle</a>' if pick and art else "")
            + '</div><form method="post" action="/blatt">' + af.card("Bögen", sheets +
              '<label class="a-tick a-sub"><input type="checkbox" name="strip" value="1" checked> unten daran ein kleines Wandetikett zum '
              "Abschneiden</label>")
            + af.card("Assets", af.table('<th><input type="checkbox" data-all="a" checked aria-label="alle"></th><th>Titel</th>'
                                         "<th>Art</th><th></th>", lines))
            + '<section class="oaap-card"><details><summary>Mehr Einstellungen</summary><div class="oaap-form">'
              f'<label>In der Mitte der Codes ab 80 mm<select name="middle">{options(MIDDLES.items(), "auto")}</select></label>'
              '<p class="a-note">Automatisch: auf dem Boden das Bild, sonst nichts. Codes bis 40 mm bleiben immer frei.</p>'
              '<label>Ort, etwa „Nordseite“ (leer: egal)<input name="place" maxlength="80"></label>'
              '<label class="a-tick"><input type="checkbox" name="plate" value="1" checked> Typenschild neben dem Code</label>'
              '<label class="a-tick"><input type="checkbox" name="fresh" value="1"> Zusätzliche Etiketten mit neuer Kennung; '
              "sonst wird das vorhandene noch einmal gedruckt</label></div></details></section>"
              '<div class="a-row"><button class="primary">Bögen zeigen</button><span id="seiten" role="status"></span></div></form>')


EXAMPLE = "Titel; Art; Adresse; Typenschild\nMaschine 1; Maschine; https://…; Baujahr=2026 | Typ=Fräse\nSascha; Persona; https://…;"


def import_page(text="", prefix="", rows=None, error="", message=""):
    out = af.pagehead("Einlesen") + af.msg(message) + af.msg(error, True)
    good = rows and not any(r["error"] for r in rows)
    if rows:
        out += af.card("Vorschau", af.table("<th>Titel</th><th>Art</th><th>Adresse</th><th>Typenschild</th><th></th>", [
            f'<tr><td>{esc(r["title"])}</td><td>{esc(r["kind"])}</td><td>{esc(r["url"])}</td><td>{len(r["plate"]) or ""}</td><td>'
            + (af.badge(r["error"], "err") if r["error"] else af.badge("wird geändert", "info") if r["id"] else af.badge("neu", "ok"))
            + "</td></tr>" for r in rows]))
    return out + (
        '<form class="oaap-form" method="post" action="/einlesen">'
        "<p>Je Zeile ein Asset, Spalten mit Semikolon oder aus einer Tabelle kopiert. Nur der Titel ist Pflicht. Gibt es Titel und Art "
        "schon, werden Adresse und Typenschild ersetzt; die Etiketten gelten weiter.</p>"
        f'<label>Tabelle<textarea name="text" id="tabelle" rows="10" placeholder="{esc(EXAMPLE)}">{esc(text)}</textarea></label>'
        '<label>Oder aus einer Datei (CSV)<input type="file" accept=".csv,.txt,text/csv,text/plain" data-table="tabelle"></label>'
        f'<label>Vor Adressen setzen, die nicht mit https:// beginnen<input name="prefix" maxlength="300" value="{esc(prefix)}" '
        'placeholder="https://…/c/"></label>'
        f'<div class="a-row"><button{"" if good else " class=primary"}>Prüfen</button>'
        + ('<button class="primary" name="do" value="ja">Übernehmen</button>' if good else "") + "</div></form>")


def settings(store, who, message="", error=""):
    hosts = "".join(f"<li><div class=\"a-row\"><code>{esc(h)}</code>"
                    + (button("/einstellungen", "Entziehen", do="weg", host=h) if who["admin"] else "") + "</div></li>" for h in store.hosts())
    s = store.site
    own = f"alle Apps unter <code>{esc(s.suffix)}</code>" if s.suffix else "nur diese App"
    log = "".join(f'<li>{when(r["at"])}: {esc(r["what"])} ({esc(r["who"])})</li>'
                  for r in store.rows("SELECT * FROM audit ORDER BY rowid DESC LIMIT 30"))
    admin = who["admin"]
    return (af.pagehead("Einstellungen") + af.msg(message) + af.msg(error, True)
            + af.card("Wohin Etiketten führen dürfen", f"<p>Immer: {own}.</p>" + (f"<ul>{hosts}</ul>" if hosts else "") + (
                '<form class="oaap-form" method="post" action="/einstellungen"><input type="hidden" name="do" value="neu"><label>Weiterer Name, '
                'etwa wiki.example.org oder *.example.org<input name="host" maxlength="200" required></label><div><button>Freigeben</button>'
                "</div></form>" if admin else '<p class="a-note">Weitere Namen gibt ein Administrator frei.</p>'))
            + af.card("Wer sieht was", "<p>Titel, Bild und Typenschild sieht jeder angemeldete Nutzer dieses Mandanten. Was hinter einem Ziel "
                                       "steht, entscheidet die App, zu der es führt.</p>")
            + (af.card("Ausgeben und zurückholen", '<p>Die Datei enthält alle Assets mit Bildern und Kennungen. Nach dem Zurückholen gelten '
                       'gedruckte Etiketten wieder, solange die Adresse der App gleich bleibt.</p><p><a class="oaap-btn" href="/ausgabe.json" download>'
                       'Datei ausgeben</a></p><label>Datei zurückholen<input type="file" accept=".json,application/json" '
                       'data-restore="/zurueckholen"></label><p id="datei-text" role="status"></p>') if admin else "")
            + (af.card("Protokoll", f"<ul>{log}</ul>") if log else ""))
