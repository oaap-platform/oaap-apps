# Assets

Dinge und ihre Etiketten für Wand und Boden (RFC-0167, Stufen 1 und 2). Version 0.5.0.

| Datei | Zweck |
|---|---|
| `store.py` | SQLite: Assets, Etiketten, erlaubte Adressen, Einlesen, Ausgeben und Zurückholen |
| `etikett.py` | QR-Code im dichteren Zeichensatz, Bildfenster in der Mitte, Bögen |
| `views.py`, `app.py`, `static/page.js` | Seiten, Webserver, Skript im Browser |
| `static/raum/` | „Im Raum ansehen“: `ansehen.js` und `figur.mjs` von hier, `persona.js` und `stimme.js` nach `oaap-lab/xr-probe`, das Übrige von dort; `zxing*` ist zxing-wasm wie im Chat (Lizenz liegt dabei) |
| `qr.py`, `svgcheck.py` | Kopien aus `apps/wegweiser` und `apps/personas` (der Test vergleicht) |

- **Eine Kennung je Stück Papier.** Auch der Abschnitt am Bodenblatt hat eine eigene, weil er anders groß ist.
- **Adresse in Großbuchstaben** (`ASSETS_CAPITALS`): 29 statt 33 Module bei bis zu 61 Zeichen. Gerechnet liest der Decoder einen
  Bodencode damit aus 2,5 m, mit 33 Modulen nicht. `/e/…` nimmt deshalb jede Schreibweise an.
- **Ziele** gehen nur zu Namen neben der App (letzter Eintrag in `OAAP_INSTANCE_NAMES`) und zu freigegebenen, geprüft beim
  Speichern und noch einmal beim Scannen.

- **Bodenetikett:** Es öffnet immer die Seite, weil dort „Im Raum ansehen“ steht. Kann der Browser keinen Raum, sagt
  die Seite das und bietet auf Android „In Chrome öffnen“ an (`intent:`-Adresse) und „Adresse kopieren“. Der Code gilt als Boden, seine Breite kommt aus dem Etikett. Art „Maschine“ zeigt eine Grundform, sonst steht das Bild als Aufsteller.
- **Werte an der Maschine** (ab 0.6.0, braucht `chat` ab 0.58.0): Führt ein Ziel zu `https://<chat>/?karte=<code>` daneben, liest `raum/quelle.js` im Raum
  `GET /api/board/at/<code>` mit der Anmeldung der Person; `connect-src` nennt genau diese eine App. `raum/werte.mjs` deutet die Beschriftung: „Zustand“ oder „Status“ gibt
  Farbe und Lampe, „12 von 40“ den Balken. Ein unbekanntes Wort bekommt keine Farbe.
- **`/e/<kennung>?ziel=1`** beantwortet einer anderen App des Mandanten, ob ein Etikett zu ihr führt (`Origin`). Dann nennt es die Adresse,
  sonst Titel, Art, Typenschild, Bild und Ziele, also was jeder Angemeldete auf der Seite des Assets sieht (ab 0.3.0). Lesen darf die Antwort nur eine
  App desselben Mandanten; allen anderen klingt jede Absage gleich. Der Chat erkennt damit diese Etiketten in seiner Kamera (ab 0.56.0, die zweite Art ab 0.57.0).

- **Eine Persona spricht** (ab 0.4.0, D9): Führt ein Ziel zu einem Besucher-Code der App Personas im selben Mandanten (`/c/<code>`),
  holt der Browser dort mit der Anmeldung der Person Antworten, Gesichter und Töne (`/c/<code>/raum`). `connect-src` nennt nur diese
  eine App. Antwortet sie nicht, steht das Bild stumm da wie bisher. Fehlt ein Ton, spricht eine deutsche Stimme auf dem Gerät, nie eine
  aus dem Netz; gibt es keine, bleibt Zeit zum Lesen. An Personas geht, welche Frage gewählt oder gehört wurde (ab 0.4.1).
- **Mündlich fragen** (ab 0.5.0, D13): nur, wenn der Gastgeber es in Personas eingeschaltet hat. Erst zustimmen, dann „Sprechen“ halten oder antippen
  (`ton.js`, höchstens 15 s), dann den erkannten Text bestätigen. Die Aufnahme geht nur an Personas. `microphone=(self)` steht nur auf dieser einen Seite.

Nicht enthalten: verschiebbares Typenschild (Stufe 3), Zwilling (Stufe 4).

Test: `py -3 test_assets.py`, `node test_raum.mjs` (braucht Chrome und `../personas`; `NUR=mündlich` prüft nur diese Seite)
