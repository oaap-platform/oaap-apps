# BDT anschließen

BDT führt Steckbrief und Figur. Hier entstehen Standorte, offene Fragen und die Antworten der Experten.
Beide gleichen sich über die Schnittstelle `/sync/v1` ab.

## Zugang anlegen

1. Im Portal an dieser App die Schnittstelle **Personas pflegen und abgleichen** öffnen und ein Abo
   anlegen, am besten eines je Person oder Gerät. So lässt sich ein verlorenes Gerät einzeln sperren.
2. Den Schlüssel in BDT hinterlegen. Er öffnet nur diese Schnittstelle dieser App.
3. Nur wenn BDT als **Webseite** direkt aus dem Browser aufruft, trägt die Administration dessen Adresse in
   den Einstellungen bei „Webadressen, von denen ein Browser die Schnittstelle aufrufen darf“ ein. VS Code,
   Desktop und Instanzen mit angemeldeter Person rufen nicht aus dem Browser auf und brauchen keinen Eintrag.

| Eintrag | erlaubt |
|---|---|
| `https://app.bdt.btocs.de` | genau diese Adresse |
| `https://*.bdt.btocs.de` | jeden Namen darunter, nicht `bdt.btocs.de` selbst |
| `chrome-extension://*` | jede Browser-Erweiterung; ihre Kennung wechselt je Installation |
| `http://localhost:*` | jeden Port des eigenen Rechners, für Entwickler auf Testknoten |

Mehrere Einträge trennt ein Komma. Der Eintrag erlaubt nur dem Browser den Aufruf. Zugang gibt allein der
Schlüssel.

## Die Regeln

| Regel | Bedeutung |
|---|---|
| Anlegen | `PUT` mit `If-None-Match: *` |
| Ändern, Löschen | mit `If-Match: "<revision>"`; die Revision steht im `ETag`, auch mit `-zstd` oder `-gzip` am Ende gültig |
| `428` | beide Kopfzeilen fehlen |
| `412` | der Stand ist veraltet; `current` enthält den aktuellen |
| `GET /changes?since=<cursor>` | alles Geänderte der Reihe nach; `cursor` für das nächste Mal merken |
| `since=latest` | nur der heutige `cursor` |
| `persona=<id>` | bei `/changes`: nur diese Persona, ihre Figuren und Einträge |
| `410` | der Cursor ist zu alt (über 180 Tage) oder unbekannt: ohne `since` alles neu lesen |
| Fehlende Felder | bleiben, wie sie sind. An einem Eintrag entfernt `null` ein Feld, das der Server nicht kennt |
| `ignored` | Felder, die der Server führt oder nicht annimmt |

Eine Persona wird **ohne** ihre Einträge geschrieben; `payload.interview.entries` wird übergangen. Die
Einträge folgen einzeln oder mit `POST /personas/<id>/entries:batch`, bis zu 200 auf einmal. Mit
`?dry=true` wird nur geprüft. Die Liste heißt `items`:

```json
{"items": [{"id": "q-1", "ifNoneMatch": "*", "entry": {"question": "Was ist das?", "answer": ""}},
           {"id": "q-2", "ifMatch": "17", "entry": {"answer": "Ein Hauptschalter."}}]}
```

Die Antwort ist `200`, auch wenn einzelne Einträge scheitern: `failed` zählt sie, `results` nennt je Eintrag den Grund.

`figureRevisions` an der Persona nennt je Figur Revision und Prüfsumme (SHA-256). So muss man nur geänderte Figuren
laden. Die ganze Beschreibung liefert `GET /sync/v1/openapi.json`.

## Einträge

`origin` bleibt `profile`, `ai` oder `user`. Dazu kommt unser Feld `status`:

| `status` | wann |
|---|---|
| `open` | die Antwort ist leer |
| `proposed` | es gibt eine Antwort, `confirmed` ist `false` |
| `confirmed` | es gibt eine Antwort, `confirmed` ist `true`; nur diese sehen Besucher |
| `withdrawn` | zurückgezogen; bleibt so, bis `status: confirmed` geschickt wird |

`author`, `place`, `asked` (wie oft und wo gefragt), `statusHistory`, `serverOrigin` und `wiki` (Seite, aus der
der Eintrag stammt) führt der Server.
Die Zähler unter `asked` ändern die Revision nicht.

## Gespräche

`GET /conversations` ist gesperrt, bis die Administration den Namen des Abos in den Einstellungen einträgt.
