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

Mehrere Einträge trennt ein Komma. Der Eintrag erlaubt nur dem Browser den Aufruf. Zugang gibt allein der
Schlüssel.

## Die Regeln

| Regel | Bedeutung |
|---|---|
| Anlegen | `PUT` mit `If-None-Match: *` |
| Ändern, Löschen | mit `If-Match: "<revision>"`; die Revision steht im `ETag` |
| `428` | beide Kopfzeilen fehlen |
| `412` | der Stand ist veraltet; `current` enthält den aktuellen |
| `GET /changes?since=<cursor>` | alles Geänderte der Reihe nach; `cursor` für das nächste Mal merken |
| `410` | der Cursor ist zu alt (über 180 Tage) oder unbekannt: ohne `since` alles neu lesen |
| Fehlende Felder | bleiben, wie sie sind. Nur `DELETE` löscht |
| `ignored` | Felder, die der Server führt oder nicht annimmt |

Eine Persona wird **ohne** ihre Einträge geschrieben; `payload.interview.entries` wird übergangen. Die
Einträge folgen einzeln oder mit `POST /personas/<id>/entries:batch`, bis zu 200 auf einmal. Mit
`?dry=true` wird nur geprüft.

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
