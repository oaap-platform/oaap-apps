# Marktplatz (`marketplace`) — RFC-0077 Stufen 1 und 2 (0.3: MVP Aufbau-Vorlagen, 0.4: RFC-0118)

Digitale Assets mit **Releases** (unveränderlich, nach SHA-256 abgelegt) und
**Kanälen** (`stable`, `beta`, global, D12). OAAP-Pakete sind ein Asset-Typ
(`oaap-app`), daneben gibt es `file` (PDF, Bilder, Texte, ZIP).

**Sehen ist nicht Bekommen.** Für eine Person oder Maschine ist ein Asset
*verborgen* (404), *sichtbar, gesperrt* oder *beziehbar*. Beziehbar ist es,
wenn sein Kanal frei ist oder eine **Berechtigung** (Benutzer oder Gruppe ×
Asset × Kanäle) besteht. Ein neues Asset startet *sichtbar, gesperrt* (D11).
Die Regel steht an genau einer Stelle: `access.py`.

## Wege

| Pfad | Route | Für |
|---|---|---|
| `/`, `/assets/<id>`, `/d/<sha256>`, `/api/public/v1/assets` | öffentlich | was `anyone` sehen darf |
| `/my/…` | angemeldet | dieselben Seiten mit Identität |
| `/api/v1/…` | angemeldet / API-Schlüssel | Suche, Details, Einchecken, Kanäle, Rückruf |
| `/feed/v1/oaap-apps?channel=stable`, `/feed/v1/files/<sha256>` | angemeldet / API-Schlüssel | Empfänger, z. B. ein Paketkatalog im Spiegelmodus |
| `/admin` | admin | Sichtbarkeit, freie Kanäle, Berechtigungen, Rechte zum Veröffentlichen, Empfänger |
| `/mcp` | angemeldet | MCP-Tür: `marketplace_search`, `marketplace_read`, `marketplace_requests` (nur lesen, dieselben Regeln wie die Seiten) |

## Schaufenster (Stufe 2)

- **Übersicht** (`/` öffentlich, `/my/` angemeldet): Suche über Name,
  Beschreibung und Schlagworte (Volltext, ohne Umlaute, als Präfix),
  Facetten Typ, Kategorie, Schlagwort, Kanal, Karten mit Icon, Version,
  Herausgeber und Zustand (*frei*, *berechtigt*, *freischalten*, *beta*).
  Gezählt wird erst, was die Person sehen darf.
- **Detailseite:** Icon, Laden je Kanal, Screenshots, Beschreibung in
  Markdown (rohes HTML erscheint als Text), Fakten (Versionen, Größe,
  Herausgeber, Lizenz, Links, Schlagworte), Versionsverlauf mit Notizen.
- **Freischalt-Anfrage:** Angemeldete fragen auf der Detailseite an (eine
  offene je Person und Asset). Der Betreiber schaltet unter `/admin` frei
  (das erzeugt die Berechtigung) oder lehnt mit einer Antwort ab, die die
  Person auf der Detailseite sieht.
- **Bearbeiten** (`/admin/assets/<id>`): Titel, Kurzbeschreibung,
  Beschreibung, Kategorien, Schlagworte, Herausgeber, Lizenz, Links, Bilder.
  Bilder nur PNG/JPEG/WebP (am Inhalt erkannt), höchstens 5 MB, bis zu
  8 Screenshots, kein SVG. Ein Bild ist so sichtbar wie sein Asset.
  Veröffentlicher können per API: `POST /api/v1/assets/<id>/images`
  (`file`, `role=icon|screenshot`), `DELETE /api/v1/assets/<id>/images/<sha256>`,
  `PUT /api/v1/assets/<id>` mit `tags`, `categories`, `links`, `license`,
  `publisher`.

## Einchecken (eine KI oder ein Skript)

1. Im Portal einen **Maschinenbenutzer** anlegen (z. B. `ci`) und unter
   **Zugänge** einen API-Schlüssel ausstellen (D10).
2. Im Marketplace unter `/admin` „Veröffentlichen dürfen“: Muster (`hbvp`,
   `oaap-*`), Benutzer `ci`, optional Kanäle.
3. Einchecken:

```sh
python3 tools/publish.py --url https://market.example --key-file ~/.oaap/ci.key \
    hbvp-0.0.222.zip --channels beta
```

Dieselbe Version mit denselben Bytes: `200`, nichts Neues. Mit anderen Bytes:
`409`. Eine Version wird nie wiederverwendet, auch nach einem Rückruf nicht.

Weitere Aufrufe (alle mit `Authorization: Bearer <schlüssel>`):

```sh
POST   /api/v1/assets/<id>/releases/<v>/channels/stable     # in stable legen
DELETE /api/v1/assets/<id>/releases/<v>/channels/beta       # aus beta nehmen
POST   /api/v1/assets/<id>/releases/<v>/yank  {"reason": "…"}  # zurückrufen
PUT    /api/v1/assets/<id>  {"title": …, "summary": …, "description": …}
```

Sichtbarkeit und freie Kanäle setzt nur der Betreiber (`/admin` oder `PUT`
als admin).

## Einen Knoten beliefern

Auf dem Knoten des Empfängers: Maschinenbenutzer im Marketplace (z. B.
`node-oaapx02`) mit API-Schlüssel, Berechtigung für die Assets und Kanäle.
Im Paketkatalog des Knotens die Destination `upstream` binden (Ziel = der
Marketplace, Authentifizierung `bearer` mit diesem Schlüssel). Der Katalog
folgt dem Feed (siehe `apps/package-catalog/README.md`).

## Konfiguration

| Schlüssel | Vorgabe | Bedeutung |
|---|---|---|
| `MARKET_NAME` | leer | Name im Kopf und im Feed; leer = „Marktplatz“ (englische Seiten: „Marketplace“) |
| `MARKET_MAX_FILE_MB` | `256` | größte Datei |
| `MARKET_MAX_RAW_MB` | `20` | größte Textdatei, die `/raw/` an andere Web-Apps liefert (1 bis 32); darüber `413` |
| `MARKET_CHANNELS` | `stable,beta` | Kanäle |
| `MARKET_TYPES` | `oaap-app,oaap-profile,oaap-content,file` | eingeschaltete Typen |
| `MARKET_FILE_EXTENSIONS` | siehe Manifest | Endungen für `file` |
| `MARKET_REVIEW` | `off` | `on` = vier Augen: ein Release zählt erst nach der Freigabe |
| `MARKET_REVIEW_ESCALATE_HOURS` | `24` | danach gilt ein offener Fall als eskaliert |
| `MARKET_DEFAULT_LANG` | `en` | Basissprache der Inhalte |
| `MARKET_PUBLIC_URL` | leer | Adresse für Teilen-Links und Feed (leer = aus der Anfrage) |

Daten: `/data/market.db` (SQLite) und `/data/blobs/` — im Backup des Knotens.

## Seit 0.3: MVP Aufbau-Vorlagen (RFC-0077 §15.8)

- **Landschaften und Kategorien** (`/admin/taxonomy`): `oaap` ist fest, weitere
  (z. B. `bdt`) legt der Betreiber an. Kategorien gehören zu einer Landschaft oder
  zu `default` (dann übergreifend). Logo, Titel und Beschreibung je Sprache. Beides
  sind Facetten, dazu der **Inhaltstyp** (OAAP-App, Aufbau-Vorlage, PDF, JSON …).
- **Aufbau-Vorlage** (`type=oaap-profile`): ein Mandanten-Profil
  (`oaap.tenant-profile/1`); Kennung und Version kommen aus dem Profil.
- **Texte je Sprache**: `texts = {en: {title, summary, description}, de: {…}}`,
  Release-Notizen als `notes_i18n`. Englisch ist die Basis; die Seite wählt nach
  `?lang=` (Cookie), `Accept-Language` oder der Vorgabe und sagt, wenn sie
  zurückfällt. Die Oberfläche spricht Englisch und Deutsch, die Verwaltung Deutsch.
- **Geheimnis-Sperre** (`secretguard.py`) vor jedem Speichern: Geheimnisdateien in
  Paketen (Liste aus RFC-0084), Muster wie `oaapk_…`, PEM, Tokens, in Profilen kein
  wörtlicher Wert für `…_PASSWORD`/`…_TOKEN`/… (stattdessen `generate: true` oder
  ein `{param}`). Antwort 422 mit Ort und Regel, nie mit dem Wert. Bild-Metadaten
  (EXIF/GPS, PNG-Text, XMP) werden entfernt.
- **Review** (`MARKET_REVIEW=on`): ein neues Release zählt erst nach der Freigabe;
  Prüfer trägt der Betreiber unter „Freigaben“ ein (z. B. den Maschinenbenutzer
  einer Prüf-KI). Wer einstellt, prüft nicht selbst. `GET /api/v1/reviews`,
  `POST /api/v1/reviews/{id}` mit `{verdict: approve|reject|escalate, summary,
  findings}`. Textänderungen sind sofort sichtbar und werden danach geprüft.
  `tools/review.py` ist der Referenz-Prüfer: ohne Modell eskaliert er immer.
- **Detailseite als ObjectPage**: oben Icon, Titel, Anbieter, Landschaft, die eine
  Hauptaktion und **Teilen** (Link kopieren, QR-Code), darunter die Galerie;
  Abschnitte Übersicht · Versionen · Technische Details.
- **Startseite**: Empfohlen, Landschaften, Neu, Meistgeladen (90 Tage, ohne
  Feed-Abrufe) -- Reihen, Akzentfarbe, Logo und Sprache unter „Einstellungen“.
- **Partner light** (`/my/manage`): wer in ein Asset einstellen darf, beantwortet
  dessen Anfragen (auch mit einem Link, z. B. einer Einladung) und vergibt
  Berechtigungen -- nur für dieses Asset und nur in seinen Kanälen.

### Einen Ordner abgleichen

```sh
python3 tools/publish.py --url https://market.example --key-file ~/.oaap/market.key \
    sync vorlagen/handballverein
```

`market.json` im Ordner beschreibt das Asset (Datei, Kanäle, Landschaften,
Kategorien, Schlagworte, Texte je Sprache mit `description_file`, Notizen,
Bilder). Ein zweiter Lauf ändert nichts.

### Prüf-KI

```sh
python3 tools/review.py --url https://market.example --key-file ~/.oaap/pruefer.key \
    --llm-url https://ki.example/v1 --llm-key-file ~/.oaap/ki.key --llm-model NAME
```

## Noch nicht (spätere Stufen)

S3, Statistikseiten (Stufe 3); Partnerstufen, Kampagnen, Coupons,
Sicherheitshinweise, Bewertungen, Support, kaskadierende Marketplaces (Folge-RFC
„Marketplace als Plattform“, §15.8.10).

## Seit 0.6: Einträge und Urheber (RFC-0077 §16)

- **Eintrag** (`type=entry`, `entries.py`, `entries_api.py`): Texte je Sprache, Bilder mit Unterschrift, Dateien.
  Entwurf und Fassungen; eine Fassung ist ein Release mit `doc` (alles zusammen, unveränderlich). Die Spalten des
  Assets zeigen die höchste geltende Fassung (`Market.materialise`); ein Entwurf ist kein sichtbares Asset.
- **Urheber** (`/admin/vendors`): Profil, Benutzer (jeder bei genau einem), „darf selbst veröffentlichen“, „darf
  Kategorien anlegen“. Ohne das erste wartet jede Fassung und Profiländerung auf den Betreiber (nicht auf einen
  Prüfer; `MARKET_REVIEW` gilt hier nicht).
- **Schreiben**: `/api/v1/me|entries|vendors|categories`, beschrieben in `api/pflege-openapi.json`
  (`GET /api/v1/openapi.json`). **Lesen ohne Anmeldung**: `/api/public/v1/assets|vendors|taxonomy`, jetzt mit
  Blättern, Sortieren, `facets=1` und CORS (`api/openapi.json`). Höchstens 200 je Seite, Vorgabe 100.
- **Schalter** „Seiten ohne Anmeldung zeigen“ (Einstellungen): aus = `/` und `/assets/…` führen zur Anmeldung, die
  Lese-API, `/img` und `/d` bleiben.
- Der Feed für Paketkataloge und das Einchecken von Paketen sind unverändert.

## Seit 0.7: Freigaben, Qualitätsprüfung, Formate, Meldungen (RFC-0077 §17)

- **Freigaben**: Zahl am Reiter, Karte auf der ersten Seite, Knopf am Eintrag, viele auf einmal (`/admin/approve`).
  Bearbeiten im Browser am selben Entwurf (`/admin/assets/<id>?tab=bearbeiten`).
- **Qualitätsprüfung** (`entries.problems`): Eine Fassung mit Befund wartet, auch wenn der Urheber selbst
  veröffentlichen darf.
- **Formate** (`formats.py`): eine Tabelle für Endung, Prüfung und Darstellung. Ein weiteres Format ist eine Zeile
  und bei Bedarf eine Funktion. Markdown, YAML, JSON, SVG und Text sind auf der Seite lesbar, dargestellt und roh.
  `static/md/` ist eine Kopie von `lib/mdview` (Mermaid), geprüft von `check-shared.py`.
- **Meldungen** (`reports.py`): „Fehler melden“ an jedem Asset, ohne Anmeldung nur mit Schalter.
- **Speicher je Urheber**, Vorgabe 2048 MB. Schema 5, der Umstieg von 0.6 geschieht beim Start.

## Seit 0.8: Showroom (RFC-0158 Stufe 1)

- **Merkmale** (`facet`, Schema 6): Eine Kategorie ist ein Wert eines Merkmals, ohne Angabe von „Kategorie“. Filter:
  ODER im Merkmal, UND dazwischen. „Vorschlag anlegen“ setzt Branche, Abteilung, Reifegrad, Ideentyp.
- **Vorschau** (`static/sandbox.html`, `static/preview.js`): HTML-Entwürfe laufen auf der Adresse `ui_sandbox` in einem
  Rahmen ohne eigene Herkunft und ohne Netz. Die Sperre ist wörtlich die des Chats; `test_showroom.py` vergleicht sie.
  Schalter `html_preview`, Vorgabe aus. Nur angemeldet und nur, wer die Datei laden darf.
- **PowerPoint** (`formats.read_pptx`): Text der Folien in die Suche, keine Makros, PDF gleichen Namens zum Ansehen.
- **Suche** (`db.find`): Füllwörter fallen weg; passt nichts ganz, kommen Teiltreffer mit `match: some`. Entschieden
  wird das nach der Rechteprüfung, sonst verriete die Suche Verborgenes.

## Seit 0.9: die Frage im Chat (RFC-0158 Stufe 2)

- **`marketplace_search`** antwortet dem Modell knapp: Treffer mit `match` (`all`/`some`), Merkmale mit Zahlen, Wörter ohne
  Treffer. **`marketplace_show`** zeigt ausgewählte Einträge als Karten (`chatview/cards.html`, `ui://marketplace/cards`).
- **`marketplace_picture`** ist nur für die Ansicht (`visibility: ["app"]`): Das Bild geht am Modell vorbei. Bis 700 KB.
- **`chatview.ViewDoor`** erweitert die gemeinsame Tür um Ansichten; `mcpdoor/` bleibt eine Kopie.
- **Endungen** (`db.stem`): „Projekten“ findet Projekt; das Wort selbst steht vorn.

## Seit 0.10: Ideen im Browser (RFC-0158 Stufe 3)

- Schalter **Ideen von Angemeldeten** (`people_add`: `off`, `review`, `on`; Vorgabe `off`). Seiten in `ideas.py`,
  Regeln in `people.py`.
- Eine Person ist ein Urheber mit `vendor.person`. Kennung gewürfelt, Name wie im Portal, 200 MB, nie in der öffentlichen Liste.
- Entwürfe bekommen `contacts` und `references`. Ansprechpartner stehen in keiner öffentlichen Antwort; der Chat bekommt Name und Rolle.
- Eine App hat kein Personenverzeichnis: Vorgeschlagen wird, wer den Marktplatz schon geöffnet hat. Benachrichtigt wird nur in der App.

## Seit 0.11: Kommentare und Stimmen (RFC-0158 Stufe 4)

- Schalter **Kommentare und Stimmen an Einträgen** (`talk`, Vorgabe aus). Regeln, Zahlen und Absenden in `talk.py`, Schema 8. Nur für
  Angemeldete, nur an Einträgen; ohne Anmeldung stehen nicht einmal die Zahlen da.
- Kommentare merken sich Fassung und Variante. Autor und Betreiber verbergen, wer schrieb, ändert und löscht; löschen kann auch der Betreiber.
- Eine Stimme für eine Variante gilt der **Datei**. Eine neue Datei fängt bei null an. Stimmen stehen ohne Namen auch nicht im Protokoll.
- Neuigkeiten sind eine Zahl an „Meine Ideen“, errechnet statt verschickt (`talk.news`): So entscheidet das Recht von jetzt, nicht das von damals.
- Lesen über `/api/v1/assets/<id>/comments`; `marketplace_read` nennt die letzten zehn. Mails gibt es nicht (RFC-0158 D12).
- Behoben: Bei Einträgen mit lesbaren Dateien fehlte die Meldung oben auf der Seite.

## 0.12.0 (CS 1336, RFC-0161 Stufe 3)

- **Inhaltspaket** (`type=oaap-content`): ein ZIP mit `oaap-content.json` und `content/*.json`, also Flows, Prozesse
  und Vorlagen ohne eigene App. Kennung, Version und Texte kommen aus dem Paket (`contentinfo.py`), die Seite nennt
  die Inhalte mit ihrer Art. Man lädt es herunter und im Portal unter *Einrichten → Eigene Inhalte* hoch.
- Wer `MARKET_TYPES` selbst gesetzt hat, trägt `oaap-content` dort nach.

## 0.11.3 (CS 1334)

- Nur die Kopie von `lib/mdview` nachgezogen. Der Marktplatz wandelt Markdown auf dem Server um (`render.py`) und war vom Fehler darin nicht betroffen.

## 0.11.2 (CS 1322, neunte Suchrunde)

- **Grenze des Betreibers:** Setzt er die Sichtbarkeit, steht sie als `limit` neben ihr (`access.limit_of`). Der Autor geht enger, nie weiter.
  Mit Freigabe je Fassung öffnet er eine wartende oder geltende Idee nicht weiter: erst zurückziehen, dann neu einreichen. Was der
  Betreiber vor 0.11.2 begrenzt hat, trägt noch keine Grenze.
- **Ansprechpartner:** Ein Anzeigename allein trifft niemanden mehr, denn den wählt jeder selbst. Es zählt der Anmeldename.
- **Logos:** Ein abgelehntes liegt nicht mehr auf der Platte, ein ersetztes wird gelöscht.
- Kanäle setzen lässt „nur Berechtigte“ in Ruhe; vorher gingen dabei die Personen verloren.

## Tests

```sh
python3 test_marketplace.py
python3 test_storefront.py
python3 test_mvp.py        # §15.8: Sperre, Review, Sprachen, Landschaften, Teilen, Partner
python3 test_tools.py      # publish.py sync, review.py
python3 test_entries.py    # 0.6: Einträge, Urheber, Lese-API, Schalter
python3 test_quality.py    # 0.7: Freigaben, Qualitätsprüfung, Formate, Meldungen
python3 test_chat.py       # 0.9: Werkzeuge und Karten im Chat
python3 test_ideas.py      # 0.10: Ideen im Browser, Ansprechpartner, Verweise
python3 test_talk.py       # 0.11: Kommentare, Stimmen, Neuigkeiten
python3 test_showroom.py   # 0.8: Merkmale, Vorschau, PowerPoint, Suche
python3 test_frame.py      # 0.4: Rahmen, Listenberichte, Objektseiten, MCP-Tür
```

## Seit 0.4: ein Gesicht mit der Plattform (RFC-0118)

- **Verwaltung und „Meine Assets“ im Rahmen** (`admin_views.py`, `appframe/`):
  Kopfleiste mit Hilfe, Fragen und Benutzermenü, eine Reiterleiste (Übersicht,
  Assets, Anfragen, Rechte, Freigaben, Landschaften & Kategorien, Einstellungen),
  Listenberichte mit Suche, Filtern, Sortierung und Blättern. Handlungen stehen auf
  Objektseiten (`/admin/assets/<id>?tab=texte|merkmale|bilder|zugang`,
  `/admin/requests/<id>`, `/admin/grants/<id>`, `/admin/publishers/<id>`,
  `/admin/reviews/<id>`, `/admin/reviewers/<id>`, `/admin/landscapes/<id>`,
  `/admin/categories/<id>`, `/my/manage/assets|requests|grants/<id>`), nicht mehr in
  Tabellenzeilen. Die POST-Wege blieben; ein Feld `back` führt zur Seite zurück.
- **Das Schaufenster behält sein Gesicht** (Sprache, Akzentfarbe, `MARKET_NAME`); seine
  Farben kommen aus den Variablen des Kits.
- **MCP-Tür** (`mcpdoor/`): drei Lesewerkzeuge und zwei Vorlagen; was die Person im
  Katalog nicht sieht, sieht sie auch hier nicht.
- **Hilfe** in `docs/` (Manifest `docs:`).
