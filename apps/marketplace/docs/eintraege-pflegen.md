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

- Ein **Entwurf** ist nirgends öffentlich, auch seine Bilder nicht.
- Eine **Fassung** hält Texte, Bilder und Dateien zusammen fest und ändert sich
  nie mehr. Ihre Version wird nie wiederverwendet.
- Darf der Urheber nicht selbst veröffentlichen, wartet die Fassung auf den
  Betreiber. Das Ergebnis steht im Eintrag unter `last_decision`.

## Lesen ohne Anmeldung

`GET /api/public/v1/assets` sucht und blättert (`q`, `vendor`, `cat`, `tag`,
`content=entry`, `lang`, `sort`, `limit`, `offset`, `facets=1`),
`GET /api/public/v1/assets/{id}` liest einen Eintrag. Beschreibung:
`GET /api/public/v1/openapi.json`. Der Weg geht auch, wenn die Seiten ohne
Anmeldung abgeschaltet sind.
