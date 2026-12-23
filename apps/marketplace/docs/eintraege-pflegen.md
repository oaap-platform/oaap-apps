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
| Datei zum Laden | PDF, ZIP, PNG, JPG und was der Betreiber zulässt |

- Ein Bild im Text heißt `![Unterschrift](name.png)`, mit dem Dateinamen eines
  Bildes desselben Eintrags. Bilder fremder Seiten werden nicht geladen.
- Ein Diagramm ist ein Codeblock mit der Sprache `mermaid`.
- SVG darf nichts Aktives enthalten: keine Skripte, keine Ereignisse, keine
  Adressen außerhalb der Datei.
- YAML, JSON und SVG werden beim Hochladen geprüft. Der Fehler nennt die Stelle.

## Lesen ohne Anmeldung

`GET /api/public/v1/assets` sucht und blättert (`q`, `vendor`, `cat`, `tag`,
`content=entry`, `lang`, `sort`, `limit`, `offset`, `facets=1`),
`GET /api/public/v1/assets/{id}` liest einen Eintrag, mit `html=1` auch die
fertig dargestellte Beschreibung. Je Datei nennt die Antwort `raw_url` (Rohtext)
und `html_url` (dargestellt, nur bis 2 MB). `raw_url` ist der Weg für andere
Web-Apps: Er geht aus jeder Webseite und endet bei der Grenze, die der Betreiber
im Portal einstellt (`MARKET_MAX_RAW_MB`, Vorgabe 20 MB; `GET /api/v1/me` nennt sie
als `raw_mb`). Darüber fehlt `raw_url`, und der Abruf antwortet `413`. Eine frühere Fassung liest
`GET /api/public/v1/assets/{id}/versions/{version}`. Beschreibung:
`GET /api/public/v1/openapi.json`. Der Weg geht auch, wenn die Seiten ohne
Anmeldung abgeschaltet sind.
