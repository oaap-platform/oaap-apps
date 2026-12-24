# Einträge pflegen (Schnittstelle)

Ein **Eintrag** hat Texte in mehreren Sprachen, Bilder, Dateien und Fassungen.
Er wird über die REST-Schnittstelle gepflegt, meist von einer KI. Die genaue
Beschreibung liefert `GET /api/v1/openapi.json`.

| Schritt | Aufruf |
| --- | --- |
| Wer bin ich, welche Grenzen gelten | `GET /api/v1/me` |
| Entwurf anlegen | `POST /api/v1/entries` |
| Entwurf ändern | `PUT /api/v1/entries/{id}` |
| Bild oder Datei hochladen | `POST /api/v1/entries/{id}/blobs` |
| Fassung veröffentlichen | `POST /api/v1/entries/{id}/publish` |
| Alte Fassung in den Entwurf holen | `POST /api/v1/entries/{id}/versions/{version}/restore` |
| Von der Seite nehmen | `POST /api/v1/entries/{id}/withdraw` |
| Fehlermeldungen lesen, beantworten | `GET /api/v1/reports`, `POST /api/v1/reports/{id}` |

- Ein **Entwurf** ist nirgends öffentlich, auch seine Bilder nicht.
- Eine **Fassung** hält Texte, Bilder und Dateien zusammen fest und ändert sich
  nie mehr. Ihre Version wird nie wiederverwendet.
- Darf der Urheber nicht selbst veröffentlichen, wartet die Fassung auf den
  Betreiber. Das Ergebnis steht im Eintrag unter `last_decision`.
- **Befunde** (`problems`) halten eine Fassung auf, auch wenn der Urheber selbst
  veröffentlichen darf. Beheben und noch einmal veröffentlichen. **Hinweise**
  (`hints`) halten nichts auf.

## Bilder und Formate

| Was | Formate |
| --- | --- |
| Bild | PNG, JPEG, WebP, SVG |
| Datei, auf der Seite lesbar | Markdown, YAML, JSON, SVG, Text |
| Datei, auf der Seite zu sehen | PDF |
| Klickbarer Entwurf | HTML, nur wenn der Betreiber es einschaltet (`html_preview` in `GET /api/v1/me`) |
| Datei zum Laden | PowerPoint (`.pptx`), ZIP, PNG, JPG und was der Betreiber zulässt |

- Ein Bild im Text heißt `![Unterschrift](name.png)`, mit dem Dateinamen eines
  Bildes desselben Eintrags. Bilder fremder Seiten werden nicht geladen.
- Ein Diagramm ist ein Codeblock mit der Sprache `mermaid`.
- SVG darf nichts Aktives enthalten: keine Skripte, keine Ereignisse, keine
  Adressen außerhalb der Datei.
- **HTML-Entwürfe:** alles in einer Datei, Bilder und Schriften als `data:`. Der
  Entwurf läuft ohne Netz und ohne Speicher. Die Antwort nennt unter `hints`, was
  fehlen wird. Mehrere HTML-Dateien sind Varianten; `label` benennt den Reiter. Ein
  Bild gehört dazu, sonst wartet die Fassung auf den Betreiber.
- **PowerPoint:** ohne Makros. Ein PDF mit demselben Namen (`idee.pptx`, `idee.pdf`)
  macht die Folien auf der Seite lesbar. Der Text der Folien ist zu finden, wenn die
  Datei frei ist. Sprechernotizen bleiben in der Datei; wer sie lädt, liest sie.
- YAML, JSON und SVG werden beim Hochladen geprüft. Der Fehler nennt die Stelle.

## Merkmale

`GET /api/v1/categories` nennt die Merkmale (`facets`, zum Beispiel Branche,
Abteilung, Reifegrad, Ideentyp) und ihre Werte. Ein Eintrag trägt die Kennungen
seiner Werte in `categories`. Bei `multi: false` ist nur ein Wert erlaubt. Merkmale
legt der Betreiber an; Werte auch ein Urheber mit dem Recht dazu.

## Ansprechpartner und Verweise

- `contacts`: Wer den Marktplatz schon angemeldet geöffnet hat, steht mit `user`
  (Anmeldename) und `role` darin und kann sich selbst austragen. Das gibt es nur,
  wenn der Betreiber Ideen von Angemeldeten annimmt. Alle anderen brauchen `name`,
  `reach` (Mail, Telefon) und `agreed: true`, also das Einverständnis der Person.
  Bitte nie erfinden oder ohne Auftrag eintragen.
- `references`: `kind` (`partner`, `product`, `customer`, `other`), `name`, dazu
  freiwillig `url` und `note`.

Ansprechpartner sehen nur Angemeldete; Verweise stehen auch in der Lese-API.

## Lesen ohne Anmeldung

`GET /api/public/v1/assets` sucht und blättert (`q`, `vendor`, `cat`, `tag`,
`content=entry`, `cat` auch mehrfach, `lang`, `sort`, `limit`, `offset`, `facets=1`),
`GET /api/public/v1/assets/{id}` liest einen Eintrag, mit `html=1` auch die
fertig dargestellte Beschreibung. Je Datei nennt die Antwort `raw_url` (Rohtext)
und `html_url` (dargestellt, nur bis 2 MB). `raw_url` ist der Weg für andere
Web-Apps: Er geht aus jeder Webseite und endet bei der Grenze, die der Betreiber
im Portal einstellt (`MARKET_MAX_RAW_MB`, Vorgabe 20 MB; `GET /api/v1/me` nennt sie
als `raw_mb`). Darüber fehlt `raw_url`, und der Abruf antwortet `413`. Eine frühere Fassung liest
`GET /api/public/v1/assets/{id}/versions/{version}`. Beschreibung:
`GET /api/public/v1/openapi.json`. Der Weg geht auch, wenn die Seiten ohne
Anmeldung abgeschaltet sind.
