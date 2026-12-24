"""Sprachen (RFC-0077 §15.8.3): Englisch ist die Basis, Deutsch die zweite Sprache
der Oberfläche. Inhalte (Titel, Texte, Notizen) können jede Sprache tragen.

Gewählt wird: ?lang= (dann im Cookie market_lang gemerkt -- ohne Identität),
sonst das Cookie, sonst Accept-Language, sonst die Vorgabe des Betreibers.
Die Verwaltung (/admin) bleibt deutsch: sie ist die Werkbank des Betreibers.
"""
import re

UI_LANGS = ("en", "de")
LANG_NAMES = {"en": "English", "de": "Deutsch", "fr": "Français", "es": "Español",
              "it": "Italiano", "nl": "Nederlands", "pl": "Polski"}

S = {
    "sign_in": ("Sign in", "Anmelden"),
    "overview": ("Overview", "Übersicht"),
    "admin": ("Administration", "Verwaltung"),
    "manage": ("My assets", "Meine Assets"),
    "search_ph": ("Search: name, description, tag", "Suchen: Name, Beschreibung, Schlagwort"),
    "search": ("Search", "Suchen"),
    "assets_n": ("{n} assets", "{n} Assets"),
    "asset_1": ("1 asset", "1 Asset"),
    "nothing": ("Nothing found.", "Nichts gefunden."),
    "no_filters": ("No filters.", "Keine Filter."),
    "f_ls": ("Landscape", "Landschaft"),
    "f_vendor": ("Publisher", "Urheber"),
    "f_cat": ("Category", "Kategorie"),
    "f_content": ("Content", "Inhalt"),
    "f_tag": ("Tag", "Schlagwort"),
    "f_channel": ("Channel", "Kanal"),
    "c_app": ("OAAP app", "OAAP-App"),
    "c_template": ("Setup template", "Aufbau-Vorlage"),
    "c_pdf": ("PDF", "PDF"),
    "c_json": ("JSON", "JSON"),
    "c_image": ("Image", "Bild"),
    "c_text": ("Text", "Text"),
    "c_archive": ("Archive", "Archiv"),
    "c_entry": ("Entry", "Eintrag"),
    "c_file": ("File", "Datei"),
    "no_release": ("no release yet", "noch kein Release"),
    "b_free": ("free", "frei"),
    "b_locked": ("unlock", "freischalten"),
    "b_entitled": ("entitled", "berechtigt"),
    "b_operator": ("operator", "Betreiber"),
    "b_review": ("in review", "in Prüfung"),
    "featured": ("Featured", "Empfohlen"),
    "landscapes": ("Landscapes", "Landschaften"),
    "new": ("New", "Neu"),
    "popular": ("Most downloaded", "Meistgeladen"),
    "show_all": ("Show all", "Alle anzeigen"),
    "download": ("Download", "Laden"),
    "request": ("Request access", "Freischaltung anfragen"),
    "share": ("Share", "Teilen"),
    "copy_link": ("Copy link", "Link kopieren"),
    "copied": ("Copied", "Kopiert"),
    "share_hint": ("Scan or copy the link. Operators paste it into their package catalog "
                   "(„Add from clipboard“).",
                   "Scannen oder Link kopieren. Betreiber fügen ihn in ihrem Paketkatalog ein "
                   "(„Aus Zwischenablage hinzufügen“)."),
    "share_hint_entry": ("Scan or copy the link.", "Scannen oder Link kopieren."),
    "tab_overview": ("Overview", "Übersicht"),
    "tab_versions": ("Versions", "Versionen"),
    "tab_tech": ("Technical details", "Technische Details"),
    "description": ("Description", "Beschreibung"),
    "no_description": ("No description.", "Keine Beschreibung."),
    "links": ("Links", "Links"),
    "only_in": ("Only available in {lang}.", "Nur auf {lang} vorhanden."),
    "version": ("Version", "Version"),
    "channels": ("Channels", "Kanäle"),
    "notes": ("Notes", "Notizen"),
    "yanked": ("withdrawn", "zurückgerufen"),
    "id": ("Identifier", "Kennung"),
    "type": ("Type", "Typ"),
    "publisher": ("Publisher", "Herausgeber"),
    "license": ("Licence", "Lizenz"),
    "files": ("Files", "Dateien"),
    "size": ("Size", "Größe"),
    "share_link": ("Link for package catalogs", "Link für Paketkataloge"),
    "dl_link": ("Download link", "Download-Link"),
    "tags": ("Tags", "Schlagworte"),
    "locked_anon": ("Locked. <a href=\"{href}\">Sign in</a> to request access.",
                    "Gesperrt. <a href=\"{href}\">Anmelden</a>, um eine Freischaltung anzufragen."),
    "req_open": ("Your request of {date} is open. A new message adds to it.",
                 "Deine Anfrage vom {date} ist offen. Eine neue Nachricht ergänzt sie."),
    "req_rejected": ("Declined on {date}:", "Abgelehnt am {date}:"),
    "req_granted": ("Granted on {date}.", "Freigeschaltet am {date}."),
    "req_note_ph": ("What do you need it for? (optional)", "Wofür brauchst du es? (optional)"),
    "req_send": ("Request", "Anfragen"),
    "channel": ("Channel", "Kanal"),
    "in_review": ("Version {v} is in review and not yet published.",
                  "Version {v} ist in Prüfung und noch nicht veröffentlicht."),
    "not_found": ("Not found", "Nicht gefunden"),
    "please_sign_in": ("Please sign in.", "Bitte anmelden."),
    "waiting_n": ("{n} waiting", "{n} warten"),
    "read_files": ("Read files", "Dateien lesen"),
    "rendered": ("Rendered", "Dargestellt"),
    "reset": ("Reset search and filters", "Suche und Filter zurücksetzen"),
    "partial": ("No entry contains all words. These contain some of them, best first.",
                "Kein Eintrag enthält alle Wörter. Diese enthalten einige davon, das Beste zuerst."),
    "try_it": ("Try it", "Ausprobieren"),
    "pv_note": ("Draft by {v}. Do not enter real data.", "Entwurf von {v}. Keine echten Daten eingeben."),
    "pv_start": ("Start", "Starten"),
    "pv_stop": ("Stop", "Beenden"),
    "pv_wide": ("Large", "Groß zeigen"),
    "pv_hint": ("The draft runs sealed off: without network, without your session, and it stores nothing.",
                "Der Entwurf läuft abgeschottet: ohne Netz, ohne Ihre Anmeldung, und er speichert nichts."),
    "pv_none": ("At this address there is no preview. Please open the marketplace under its regular address.",
                "Unter dieser Adresse gibt es keine Vorschau. Bitte den Marktplatz über seine normale Adresse öffnen."),
    "pv_loading": ("Loading the draft …", "Der Entwurf wird geladen …"),
    "pv_failed": ("The draft could not be loaded.", "Der Entwurf ließ sich nicht laden."),
    "pv_silent": ("The preview address does not answer. Its certificate may still be missing; the operator can check.",
                  "Die Adresse der Vorschau antwortet nicht. Vielleicht fehlt noch ihr Zertifikat; das prüft der Betreiber."),
    "pdf_open": ("Open in its own tab", "Einzeln öffnen"),
    "pptx_pdf": ("view as PDF: {name}", "ansehen als PDF: {name}"),
    "pptx_no_pdf": ("no browser shows PowerPoint, and there is no PDF beside it",
                    "PowerPoint zeigt kein Browser, und ein PDF daneben fehlt"),
    "raw": ("Raw", "Roh"),
    "report": ("Report an error", "Fehler melden"),
    "report_sign_in": ("Sign in to report an error", "Anmelden, um einen Fehler zu melden"),
    "report_kind": ("What is it about?", "Worum geht es?"),
    "report_ph": ("What is wrong, and where?", "Was stimmt nicht, und an welcher Stelle?"),
    "report_send": ("Send report", "Meldung senden"),
    "report_thanks": ("Thank you. The report was sent.", "Danke. Die Meldung ist angekommen."),
    "rk_content": ("Wrong content", "Inhalt falsch"),
    "rk_file": ("File broken or missing", "Datei defekt oder fehlt"),
    "rk_language": ("Language or translation", "Sprache oder Übersetzung"),
    "rk_rights": ("Rights or privacy", "Rechte oder Datenschutz"),
    "rk_other": ("Other", "Sonstiges"),
    "language": ("Language", "Sprache"),
    # RFC-0158 §8.1: Ideen im Browser, Ansprechpartner, Verweise
    "my_ideas": ("My ideas", "Meine Ideen"),
    "contacts": ("Contacts", "Ansprechpartner"),
    "references": ("References", "Verweise"),
    "refs_note": ("A reference does not say that there is an agreement with the one named.",
                  "Ein Verweis besagt nicht, dass es mit dem Genannten eine Vereinbarung gibt."),
    "ref_partner": ("Partner", "Partner"),
    "ref_product": ("Product", "Produkt"),
    "ref_customer": ("Customer", "Kunde"),
    "ref_other": ("Other", "Sonstiges"),
    "id_new": ("Add an idea", "Idee einstellen"),
    "id_edit": ("Edit", "Bearbeiten"),
    "id_view": ("View", "Ansehen"),
    "id_title": ("Title", "Titel"),
    "id_summary": ("In one sentence", "In einem Satz"),
    "id_summary_hint": ("what it is and for whom", "was es ist und für wen"),
    "id_files": ("Files", "Dateien"),
    "id_files_hint": ("Drop files here or choose them: pictures, PDF, PowerPoint, HTML drafts, text. Together up to {mb} MB. "
                      "The first picture becomes the tile.",
                      "Dateien hierher ziehen oder auswählen: Bilder, PDF, PowerPoint, HTML-Entwürfe, Texte. Zusammen bis "
                      "{mb} MB. Das erste Bild wird die Kachel."),
    "id_too_big": ("Together more than {mb} MB.", "Zusammen mehr als {mb} MB."),
    "id_label": ("Label", "Beschriftung"),
    "id_remove": ("remove", "entfernen"),
    "id_none": ("not stated", "keine Angabe"),
    "id_who": ("Who may see it?", "Wer darf es sehen?"),
    "id_who_all": ("Everyone signed in", "Alle Angemeldeten"),
    "id_who_some": ("Only these people", "Nur diese Personen"),
    "id_who_public": ("Everyone, also without signing in (set by the operator)",
                      "Alle, auch ohne Anmeldung (vom Betreiber eingestellt)"),
    "id_who_hint": ("With “Only these people”: you, the ones ticked, and contacts from this list. Whoever is missing has not opened the "
                    "marketplace yet. The operator sees everything.",
                    "Bei „Nur diese Personen“: Sie, die Angekreuzten und Ansprechpartner aus dieser Liste. Wer fehlt, hat den Marktplatz noch nie "
                    "geöffnet. Der Betreiber sieht alles."),
    "id_nobody": ("Nobody else has been here yet.", "Außer Ihnen war noch niemand hier."),
    "id_desc_hint": ("As long as you like; Markdown works.", "So lang Sie mögen; Markdown geht."),
    "id_contacts_hint": ("Whoever can answer questions. People from the suggestions see it under “My ideas” and can remove themselves. "
                         "For others, say how to reach them.",
                         "Wer Fragen beantworten kann. Personen aus den Vorschlägen sehen es unter „Meine Ideen“ und können sich austragen. "
                         "Bei anderen bitte angeben, wie man sie erreicht."),
    "id_c_name": ("Name", "Name"),
    "id_c_role": ("Role, e.g. subject", "Rolle, z. B. Fachlich"),
    "id_c_reach": ("Mail or phone (others only)", "Mail oder Telefon (nur bei anderen)"),
    "id_agreed": ("The people named who are not in the suggestions agreed to this.",
                  "Die genannten Personen, die nicht in den Vorschlägen stehen, sind einverstanden."),
    "id_refs_hint": ("Partners, products or customers it is about.", "Partner, Produkte oder Kunden, um die es geht."),
    "id_r_kind": ("Kind", "Art"),
    "id_r_name": ("Name", "Name"),
    "id_r_url": ("Link (optional)", "Link (freiwillig)"),
    "id_r_note": ("One sentence (optional)", "Ein Satz dazu (freiwillig)"),
    "id_publish": ("Publish", "Veröffentlichen"),
    "id_submit": ("Submit for approval", "Zur Freigabe geben"),
    "id_save": ("Save as draft", "Als Entwurf speichern"),
    "id_sending": ("Sending …", "Wird gesendet …"),
    "id_need": ("Title and sentence are needed.", "Titel und Satz fehlen noch."),
    "id_again": ("Please choose the files again.", "Dateien bitte noch einmal auswählen."),
    "id_need_pdf": ("No browser shows PowerPoint; put a PDF beside it", "PowerPoint zeigt kein Browser; legen Sie ein PDF daneben"),
    "id_need_pic": ("Without a picture the tile shows only a letter", "Ohne Bild zeigt die Kachel nur einen Buchstaben"),
    "id_partly": ("Kept as a draft, not published. This did not work:", "Als Entwurf gespeichert, nicht veröffentlicht. Das ging nicht:"),
    "id_saved": ("Draft saved. Only you and the operator see it.", "Entwurf gespeichert. Ihn sehen nur Sie und der Betreiber."),
    "id_live": ("Published.", "Veröffentlicht."),
    "id_same": ("Nothing changed.", "Nichts geändert."),
    "id_waits": ("Submitted. It appears once the operator approves it.", "Eingereicht. Sie erscheint, sobald der Betreiber sie freigibt."),
    "id_rejected": ("The operator declined the last edition:", "Der Betreiber hat die letzte Fassung abgelehnt:"),
    "id_withdraw": ("Withdraw", "Zurückziehen"),
    "id_withdraw_hint": ("It disappears for everyone. Your draft stays; publishing again brings it back.",
                         "Sie verschwindet für alle. Ihr Entwurf bleibt; mit Veröffentlichen kommt sie zurück."),
    "id_withdraw_reason": ("Withdrawn by the author", "Vom Autor zurückgezogen"),
    "id_withdrawn": ("Withdrawn.", "Zurückgezogen."),
    "id_delete": ("Delete draft", "Entwurf löschen"),
    "id_deleted": ("Deleted.", "Gelöscht."),
    "id_empty": ("You have not added an idea yet.", "Sie haben noch keine Idee eingestellt."),
    "id_hidden": ("An entry you may not see", "Ein Eintrag, den Sie nicht sehen dürfen"),
    "id_reported": ("Error reported:", "Fehler gemeldet:"),
    "id_report_done": ("Done", "Erledigt"),
    "id_report_thanks": ("Marked as done.", "Als erledigt vermerkt."),
    "st_live": ("published", "veröffentlicht"),
    "st_pending": ("waiting for approval", "wartet auf Freigabe"),
    "st_offline": ("withdrawn", "zurückgezogen"),
    "st_draft": ("draft", "Entwurf"),
    "st_changed": ("draft changed", "Entwurf geändert"),
    "ct_named": ("You are named as a contact", "Sie sind als Ansprechpartner genannt"),
    "ct_hint": ("Signed-in people who may see the entry see your name there.",
                "Ihren Namen sehen dort die Angemeldeten, die den Eintrag sehen dürfen."),
    "ct_new": ("new", "neu"),
    "ct_ok": ("confirmed", "bestätigt"),
    "ct_out": ("you removed yourself", "Sie haben sich ausgetragen"),
    "ct_do_ok": ("All right", "In Ordnung"),
    "ct_do_out": ("Remove me", "Mich austragen"),
    "ct_back": ("Name me again", "Doch wieder nennen"),
    "ct_done_ok": ("Thank you. You are shown as a contact.", "Danke. Sie stehen dort als Ansprechpartner."),
    "ct_done_out": ("Your name no longer appears there.", "Ihr Name erscheint dort nicht mehr."),
}


def t(ui, key, **kw):
    pair = S.get(key)
    if not pair:
        return key
    s = pair[1] if ui == "de" else pair[0]
    return s.format(**kw) if kw else s


def ui_lang(lang):
    return lang if lang in UI_LANGS else "en"


LANG_RE = re.compile(r"^[a-z]{2}$")


def choose(query_lang, cookie_header, accept, default="en"):
    """-> (Sprache, ob ein Cookie zu setzen ist)."""
    if query_lang and LANG_RE.match(query_lang):
        return query_lang, True
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "market_lang" and LANG_RE.match(v):
            return v, False
    for item in (accept or "").split(","):
        code = item.split(";")[0].strip().lower()[:2]
        if LANG_RE.match(code):
            return code, False
    return default, False
