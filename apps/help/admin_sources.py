"""Die Quellenliste und die Fußzeile auf der Verwaltungsseite (RFC-0156 §2, §3, §7).

Nur Darstellung und das Lesen der Formulare. Geprüft und gespeichert wird in
source_list.py; wer die Seite sehen darf, prüft app.py (Rolle admin, Formular
von derselben Seite).
"""
import hashlib
import html
import os
from urllib.parse import quote

import appframe as af
import source_list as sl
import sources as src

KIND_WORDS = {"platform": "Plattform", "apps": "Apps", "notes": "Notizen", "git": "Git"}
ROLE_WORDS = {"user": "Anwender (user)", "keyuser": "Key User (keyuser)", "support": "Support (support)",
              "admin": "Administratoren (admin)", "tenant_admin": "Mandantenverwaltung (tenant_admin)",
              "server_admin": "Betreiber (server_admin)"}


def esc(s):
    return html.escape(str("" if s is None else s), quote=True)


def who_sees(e):
    """Der Satz zu den zwei Schaltern (§3)."""
    if not e["enabled"]:
        return "ausgeschaltet"
    if e["reach"] == "public":
        return ("öffentlich, alle Dokumente" if not e["role_filter"] else
                "öffentlich, was für public bestimmt ist; angemeldet nach Rolle")
    return "angemeldet, nach Rolle" if e["role_filter"] else "alle Angemeldeten, ohne Rollenfilter"


def _state(lib, st, e):
    """Der Stand einer Quelle in einem Satz."""
    full = lib.state()
    built = (full.get("built") or {}).get(e["id"]) or {}
    bits = []
    if e["kind"] in ("platform", "git"):
        a = (full.get(e["id"]) if e["kind"] == "platform" else (full.get("git") or {}).get(e["id"])) or {}
        good = (full.get("last_good") if e["kind"] == "platform" else a.get("last_good")) or {}
        if not e["enabled"]:
            return "–"
        if a and not a.get("ok"):
            bits.append(f"<span class=err>{esc(a.get('at'))}: {esc(a.get('error'))}</span>")
        elif a:
            bits.append(f"geholt {esc(a.get('at'))}")
        else:
            bits.append("noch nicht geholt")
        if good and not a.get("ok"):
            bits.append(f"<span class=meta>antwortet: Stand {esc(good.get('at'))}, {esc(good.get('files'))} Dateien, "
                        f"{esc((good.get('sha256') or '')[:12])}</span>")
    elif e["kind"] == "apps" and e["enabled"]:
        ap = full.get("apps") or {}
        bits.append(f"{ap.get('products', 0)} Produkte" + (f" · {esc(ap.get('error'))}" if ap.get("error") else ""))
    if e["enabled"]:
        bits.append(f"{built.get('documents', 0)} Dokumente"
                    + (f", {built['images']} Bilder" if built.get("images") else ""))
        if built.get("images_missing"):
            bits.append(f"<span class=warn>{built['images_missing']} Bilder nicht gezeigt (fehlen, sind kein "
                        "PNG, JPEG, WebP oder SVG, oder größer als 5 MB)</span>")
        if built.get("note"):
            bits.append(f"<span class=warn>{esc(built['note'])}</span>")
    return "<br>".join(bits) or "–"


def overview(lib, st):
    rows = []
    for e in lib.list.all():
        fetch = (f'<form method=post action="/admin/fetch" style="display:inline"><input type=hidden name=id value="{esc(e["id"])}">'
                 "<button>Holen</button></form>" if e["kind"] == "git" and e["enabled"] else "")
        rows.append(f"<tr><td><a href=\"/admin/quelle/{quote(e['id'])}\">{esc(e['title'])}</a>"
                    f"<br><span class=meta>{esc(e['id'])} · {KIND_WORDS[e['kind']]} · Priorität {e['priority']}</span></td>"
                    f"<td>{esc(who_sees(e))}</td><td>{_state(lib, st, e)}</td><td>{fetch}</td></tr>")
    pub = [e["title"] for e in lib.list.all() if e["enabled"] and e["reach"] == "public"]
    if not st["public_path"]:
        path = "aus (<code>HELP_PUBLIC</code>)" + (f"; öffentlich gestellt, aber geschlossen: {esc(', '.join(pub))}" if pub else "")
    elif pub:
        path = f"an -- {lib.public.index.count()} Dokumente ohne Anmeldung aus: {esc(', '.join(pub))}"
    else:
        path = "an, aber keine Quelle ist öffentlich gestellt -- er ist leer"
    notes = ""
    if lib.list.error:
        notes += (f"<p class=err>{esc(lib.list.error)}. Das nächste Speichern legt die Liste neu an; "
                  "die unlesbare Datei bleibt daneben liegen.</p>")
    missing = lib.legal_missing()
    if missing:
        notes += (f"<p class=warn>Diese Hilfe ist öffentlich, aber die Fußzeile hat keinen Link namens "
                  f"{esc(' und '.join(missing))}.</p>")
    return af.card("Quellen", notes + '<div class="oaap-tablewrap"><table class="oaap-table"><thead><tr><th>Quelle</th>'
                   "<th>Wer sieht sie</th><th>Stand</th><th></th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
                   '<p><a href="/admin/quelle/neu">Git-Repository als Quelle anlegen</a></p>'
                   f"<p class=meta>{st['documents']} Dokumente · Suche: {'Volltext (FTS5)' if st['fts5'] else 'einfach (ohne FTS5)'}"
                   f" · Öffentlicher Pfad <code>/public/</code>: {path}</p>")


def footer_card(lib):
    links = lib.list.links()
    rows = "".join(
        f'<div class=pair><input type=text name=label{i} maxlength=60 aria-label="Text {i + 1}" placeholder="Text" value="{esc(x["label"])}">'
        f'<input type=text name=target{i} maxlength=500 aria-label="Ziel {i + 1}" placeholder="https://… oder quelle:id" value="{esc(x["target"])}"></div>'
        for i, x in enumerate(links + [{"label": "", "target": ""}] * (sl.MAX_LINKS - len(links))))
    return af.card("Fußzeile", "<p>Bis zu acht Links auf jeder Seite, auch ohne Anmeldung: zum Beispiel Impressum und "
                   "Datenschutz Ihrer Webseite. Ziel ist eine https-Adresse oder ein Dokument dieser Hilfe als "
                   "<code>quelle:id</code>. Ein Dokument, das jemand nicht sehen darf, fehlt dort.</p>"
                   f'<form method=post action="/admin/fusszeile" class="oaap-form" style="max-width:none">{rows}'
                   '<p><button class="primary">Fußzeile speichern</button></p></form>')


def links_from(f, lib):
    out = []
    for i in range(sl.MAX_LINKS):
        label, target = f.get(f"label{i}", "").strip(), f.get(f"target{i}", "").strip()
        if not label and not target:
            continue
        x = sl.check_link({"label": label, "target": target})
        if not x["target"].startswith("https://") and not lib.index.get(x["target"]):
            raise src.Refused(f"Ziel von „{x['label']}“: das Dokument {x['target']} gibt es nicht.")
        out.append(x)
    return out


def _tick(name, label, on):
    return f'<label class=tick><input type=checkbox name="{name}" value=on{" checked" if on else ""}> {esc(label)}</label>'


def _select(name, options, value):
    return (f'<select name="{name}">' + "".join(
        f'<option value="{esc(v)}"{" selected" if v == value else ""}>{esc(t)}</option>' for v, t in options) + "</select>")


def _text(name, label, value, hint="", **attrs):
    more = "".join(f' {k}="{esc(v)}"' for k, v in attrs.items() if v is not True) + (" required" if attrs.get("required") else "")
    return (f'<label>{esc(label)}<input type=text name="{name}" value="{esc(value)}"{more}></label>'
            + (f"<p class=meta>{hint}</p>" if hint else ""))


def form(lib, e):
    """(Titel, Inhalt) der Seite einer Quelle; e = None: eine neue Git-Quelle."""
    new = e is None
    dests = sl.destinations(lib.env)
    e = e or {"id": "", "kind": "git", "title": "", "enabled": True, "reach": "signed-in", "role_filter": True,
              "priority": sl.GIT_PRIORITY, "defaults": {"product": "", "lang": "de", "audience": []},
              "git": {"destination": next(iter(dests), ""), "archive_path": "/archive/main.tar.gz", "folder": "",
                      "every_hours": 6, "web_template": ""}}
    title = "Git-Repository als Quelle" if new else e["title"]
    fields = [f'<input type=hidden name=new value="{int(new)}">']
    if e["kind"] == "git":
        g, d = e["git"], e["defaults"]
        if new:
            fields.append(_text("id", "Kennung", "", "Kleinbuchstaben, Ziffern, Bindestrich. Steht in jedem Link und "
                                "lässt sich später nicht ändern.", required=True, maxlength=31, placeholder="handbuch"))
        fields.append(_text("title", "Name", e["title"], required=True, maxlength=60, placeholder="Produkthandbuch"))
        options = [(n, n) for n in dests]
        if g["destination"] and g["destination"] not in dests:
            options.insert(0, (g["destination"], g["destination"] + " (nicht zugeordnet)"))
        if options:
            fields.append("<label>Destination" + _select("destination", options, g["destination"]) + "</label>"
                          "<p class=meta>Die Adresse des Repositorys; ein Token für ein privates hält die Plattform. "
                          "Weitere ordnet das Portal zu: Seite der Instanz, Reiter Netz &amp; Adressen, Destinationen.</p>")
        else:
            fields.append("<p class=warn>Dieser Instanz ist noch keine Destination für Git zugeordnet. Im Portal unter "
                          "Destinationen eine anlegen und auf der Seite der Instanz, Reiter Netz &amp; Adressen, "
                          "zuordnen; danach diese Seite neu laden.</p>")
        fields += [
            _text("archive_path", "Pfad des Archivs", g["archive_path"], "Hinter der Adresse der Destination. Forgejo: "
                  "<code>/archive/main.tar.gz</code>, GitHub über codeload.github.com: "
                  "<code>/tar.gz/refs/heads/main</code>.", required=True, maxlength=300),
            _text("folder", "Ordner im Repository (leer = alles)", g["folder"], maxlength=200, placeholder="docs/"),
            _text("every_hours", "Abstand der Abrufe in Stunden", g["every_hours"], maxlength=3, inputmode="numeric"),
            _text("web_template", "Vorlage für Links zum Original (leer = keine)", g["web_template"], maxlength=500,
                  placeholder="https://…/src/branch/main/{path}"),
            _text("product", "Hilfsprodukt (leer = Kennung)", d["product"], "Unter diesem Namen filtern Suche und Chat.",
                  maxlength=40),
            _text("lang", "Sprache", d["lang"], maxlength=5),
            "<fieldset><legend>Für wen, wenn eine Seite es nicht selbst sagt</legend>"
            + "".join(_tick("aud_" + r, ROLE_WORDS[r], r in d["audience"]) for r in sl.AUDIENCE)
            + "<p class=meta>Nichts angekreuzt: nur Support, Mandantenverwaltung und Betreiber.</p></fieldset>"]
    fields.append(_tick("enabled", "Eingeschaltet", e["enabled"]))
    if new:
        fields.append("<p class=meta>Eine neue Quelle sehen zuerst nur Angemeldete. Öffentlich stellen Sie sie hier, "
                      "sobald sie geholt ist und Sie sehen, welche Dokumente das wären.</p>")
    else:
        fields.append("<label>Reichweite" + _select("reach", [("signed-in", "Nur angemeldet"),
                      ("public", "Öffentlich, auch ohne Anmeldung")], e["reach"]) + "</label>")
    fields += [_tick("role_filter", "Rollenfilter: jede Person sieht nur, was für ihre Rollen bestimmt ist", e["role_filter"]),
               "<p class=meta>Öffentlich mit Rollenfilter zeigt ohne Anmeldung nur Dokumente, die <code>public</code> als "
               "Leserkreis nennen; ohne Rollenfilter alle.</p>",
               _text("priority", "Priorität (1 bis 100)", e["priority"], "Bei gleicher <code>id</code> antwortet die Quelle mit "
                     "der höheren Zahl. Plattform-Doku 50, Apps 70, Notizen 90.", maxlength=3, inputmode="numeric")]
    if e["kind"] == "platform":
        fields.append("<p class=meta>Bis zum ersten Speichern hier folgt diese Quelle der Konfiguration der Instanz "
                      "(<code>HELP_OAAP_DOCS</code>, <code>HELP_PUBLIC</code>), danach dieser Seite"
                      + (" -- das ist jetzt so" if lib.list.is_saved(e["id"]) else "")
                      + ". <code>HELP_PUBLIC</code> bleibt der Hauptschalter des öffentlichen Pfads.</p>")
    body = [af.pagehead(title)]
    if not new:
        body.append(af.card("Stand", f"<p>{_state(lib, None, e)}</p>" + (
            f'<form method=post action="/admin/fetch"><input type=hidden name=id value="{esc(e["id"])}"><button>Jetzt holen</button></form>'
            if e["enabled"] and e["kind"] in ("git", "platform") else "")))
    if not new:
        fields.append(f'<input type=hidden name=id value="{esc(e["id"])}">')
    body.append(af.card("Einstellungen", '<form method=post action="/admin/quelle" class="oaap-form">' + "".join(fields)
                        + '<p><button class="primary">Speichern</button></p></form>'))
    if e["kind"] == "git" and not new:
        body.append(af.card("Entfernen", '<form method=post action="/admin/quelle/entfernen">'
                            f'<input type=hidden name=id value="{esc(e["id"])}"><button class=danger>Quelle entfernen …</button></form>'))
    return title, "".join(body)


def entry_from(f, old):
    """Der Eintrag aus dem Formular. Eine neue Quelle ist nie öffentlich."""
    e = {"id": old["id"] if old else f.get("id", "").strip().lower(), "title": f.get("title", ""),
         "enabled": f.get("enabled") == "on", "role_filter": f.get("role_filter") == "on",
         "reach": f.get("reach") if old else "signed-in", "priority": f.get("priority", "")}
    if not old or old["kind"] == "git":
        e["defaults"] = {"product": f.get("product", "").strip(), "lang": f.get("lang", ""),
                         "audience": [r for r in sl.AUDIENCE if f.get("aud_" + r) == "on"]}
        e["git"] = {k: f.get(k, "") for k in ("destination", "archive_path", "folder", "every_hours", "web_template")}
    return e


def digest(gained):
    """Die Bestätigung gilt für genau die Liste, die gezeigt wurde."""
    return hashlib.sha256("\n".join(k for k, _t in gained).encode("utf-8")).hexdigest()[:24]


def public_question(lib, e, gained, f):
    on = (lib.env.get("HELP_PUBLIC") or "").strip().lower() == "on"
    keep = "".join(f'<input type=hidden name="{esc(k)}" value="{esc(v)}">' for k, v in f.items() if k != "confirm")
    items = "".join(f"<li>{esc(t)} <span class=meta>{esc(k)}</span></li>" for k, t in gained[:200])
    more = f"<li>… und {len(gained) - 200} weitere</li>" if len(gained) > 200 else ""
    return (af.pagehead("Ohne Anmeldung zeigen?")
            + af.card("", f"<p>Mit dieser Änderung an „{esc(e['title'])}“ kann jeder ohne Anmeldung diese "
                      f"<strong>{len(gained)} Dokumente</strong> lesen, samt ihren Bildern"
                      + ("." if on else ", sobald der öffentliche Pfad an ist (<code>HELP_PUBLIC</code>).")
                      + " Was später dazukommt und dieselben Bedingungen erfüllt, wird ohne weitere Frage öffentlich.</p>"
                      f"<ul class=plain>{items}{more}</ul>"
                      f'<form method=post action="/admin/quelle">{keep}<input type=hidden name=confirm value="{digest(gained)}">'
                      '<p><button class="primary">Ja, öffentlich zeigen</button> <a href="/admin">Abbrechen</a></p></form>'))


def remove_question(lib, e):
    n = ((lib.state().get("built") or {}).get(e["id"]) or {}).get("documents", 0)
    p = src.git_archive(lib.data_dir, e["id"])
    kb = (os.path.getsize(p) + 1023) // 1024 if os.path.exists(p) else 0
    return (af.pagehead("Quelle entfernen?")
            + af.card("", f"<p>„{esc(e['title'])}“ verschwindet mit <strong>{n} Dokumenten</strong> aus Suche, Seiten und "
                      f"Chat; der geholte Stand ({kb} KB) wird gelöscht. Das Repository bleibt unberührt, die Quelle lässt "
                      "sich neu anlegen und holen.</p>"
                      f'<form method=post action="/admin/quelle/entfernen"><input type=hidden name=id value="{esc(e["id"])}">'
                      '<input type=hidden name=confirm value=ja><p><button class=danger>Ja, entfernen</button> '
                      '<a href="/admin">Abbrechen</a></p></form>'))
