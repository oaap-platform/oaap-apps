"""Aussehen, Suchmaschinen und „Von der Webseite übernehmen“ auf der Verwaltungsseite
(RFC-0156 §7, §8.1). Nur Darstellung; geprüft wird in appearance.py."""
import appframe as af
import appearance
import source_list as sl
from admin_sources import _select, _tick, esc


def look_card(lib):
    look = lib.look.get()
    logo = ('<p><img src="/logo" alt="Ihr Logo" style="max-height:48px;max-width:200px"></p>'
            + _tick("nologo", "Logo entfernen", False)) if look["logo"] else ""
    if look["search"] and not lib.public_base:
        found = ("<p class=warn>Diese Instanz hat keinen eigenen Namen mit https. Ohne feste Adresse bleiben die Seiten für "
                 "Suchmaschinen gesperrt.</p>")
    elif look["search"]:
        u = lib.public_base + "/public/sitemap.xml"
        found = f'<p class=meta>Freigegeben. Sitemap für die Search Console: <a href="{esc(u)}">{esc(u)}</a></p>'
    else:
        found = "<p class=meta>Zurzeit bittet jede öffentliche Seite Suchmaschinen, sie nicht aufzunehmen.</p>"
    return af.card("Aussehen ohne Anmeldung", "<p>Gilt für die Seiten unter <code>/public/</code>. Angemeldet sieht die Hilfe "
                   "aus wie jede App der Plattform. Der Name kommt aus <code>HELP_TITLE</code>.</p>"
                   '<form method=post action="/admin/aussehen" enctype="multipart/form-data" class="oaap-form">'
                   "<label>Logo (PNG, JPEG oder WebP, bis 512 KB)<input type=file name=logo accept=\"image/png,image/jpeg,image/webp\"></label>"
                   + logo + _tick("own_color", "Eigene Akzentfarbe", bool(look["accent"]))
                   + f'<label>Akzentfarbe<input type=color name=accent value="{esc(look["accent"] or appearance.DEFAULT_ACCENT)}"></label>'
                   "<p class=meta>Ist sie zu hell oder zu dunkel zum Lesen, passt die Hilfe sie an.</p>"
                   + _tick("search", "Für Suchmaschinen freigeben", look["search"]) + found
                   + '<p><button class="primary">Aussehen speichern</button></p></form>')


def site_card(lib):
    dests, site = sl.destinations(lib.env), lib.look.get()["site"]
    text = ("<p>Impressum, Datenschutz und andere Seiten stehen auf Ihrer Webseite, die Hilfe verlinkt sie. Übernommen werden "
            "Adressen, auf Wunsch auch Logo und Hauptfarbe, nie Texte.</p>")
    if site:
        text += (f"<p class=meta>Zuletzt gelesen: {esc(site.get('name'))}, {esc(site['url'])}, {esc(site.get('at'))}</p>"
                 + (f"<p class=warn>{esc(site['error'])} (geprüft {esc(site.get('checked'))})</p>" if site.get("error") else "")
                 + ("<p class=warn>Das ist eine Test-Ausgabe. Nehmen Sie für die Fußzeile die Produktiv-Ausgabe.</p>"
                    if site.get("test") else ""))
    if not dests:
        return af.card("Von der Webseite übernehmen", text + "<p class=meta>Noch keine Destination zugeordnet. Legen Sie im "
                       "Portal eine mit dem Ziel <code>app:&lt;Instanz des Webbaukastens&gt;</code> an und ordnen Sie sie dieser "
                       "Hilfe zu; für eine Webseite woanders deren Adresse mit <code>/_seite/v1</code>.</p>")
    form = ('<form method=post action="/admin/webseite" class="oaap-form"><label>Destination der Webseite'
            + _select("destination", [(d, d) for d in dests], (site or {}).get("destination", ""))
            + '</label><p><button class="primary">Von der Webseite übernehmen …</button></p></form>')
    if site:
        form += '<form method=post action="/admin/webseite/vergessen"><button>Webseite vergessen</button></form>'
    return af.card("Von der Webseite übernehmen", text + form)


def site_question(lib, site):
    links = lib.list.links()
    have = {x["target"] for x in links}
    mine = any(x["target"].startswith(site["url"] + "/") for x in links)
    rows = "".join(
        f'<label class=tick><input type=checkbox name="page{i}" value="{esc(x["url"])}"'
        f'{" checked" if x["url"] in have or (not mine and x["legal"]) else ""}> {esc(x["title"])} '
        f'<span class=meta>{esc(x["url"])}</span></label>' for i, x in enumerate(site["pages"]))
    look = _tick("logo", "Logo der Webseite nehmen", False) if site["logo"] else ""
    if site["primary"]:
        fitted = appearance.fit(site["primary"], appearance.LIGHT_BG)
        look += _tick("color", f"Hauptfarbe {site['primary']} als Akzentfarbe nehmen"
                      + (f" (zum Lesen angepasst: {fitted})" if fitted != site["primary"].lower() else ""), False)
    return (af.pagehead("Von der Webseite übernehmen")
            + ('<p class=warn>Das ist eine Test-Ausgabe, nicht die echte Webseite.</p>' if site["test"] else "")
            + af.card(site["name"] or site["url"],
                      '<form method=post action="/admin/webseite/ja" class="oaap-form" style="max-width:none">'
                      f'<input type=hidden name=destination value="{esc(site["destination"])}">'
                      f"<fieldset><legend>Links in der Fußzeile</legend>{rows or '<p>Die Webseite nennt keine Seiten.</p>'}</fieldset>"
                      "<p class=meta>Links dieser Webseite, die Sie abwählen, fallen aus der Fußzeile. Andere Links bleiben.</p>"
                      + (f"<fieldset><legend>Aussehen ohne Anmeldung</legend>{look}</fieldset>" if look else "")
                      + '<p><button class="primary">Übernehmen</button> <a href="/admin">Abbrechen</a></p></form>'))
