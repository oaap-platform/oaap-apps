# halle — Workshop-Halle

Eine simulierte Fabrikhalle für Workshops: LED-Boden, Maschinen, Aufträge, Fahrzeuge. Teams steuern sie über den KI-Chat,
in mehreren Räumen zugleich. Alles ist Spiel; es gibt keine echte Anlage dahinter.

| Teil | Ordner | Wo er läuft |
|---|---|---|
| App: Räume, Teams, Zugänge, MCP-Werkzeuge | `app.py`, `chargen.py`, `chargenpass.py`, `ereignisse.py`, `halle.py`, `raeume.py`, `rueckruf.py`, `spielprofile.py`, `werkzeuge.py`, `zwilling.py` | eigener Container |
| Flow: Boden, Regeln, Fahrzeuge | `flow/` → `content/halle-boden.json` | Node-RED des Mandanten, als eigener Reiter |
| Einrichtung samt Assistent und Kacheln | `setup/halle-einrichten.json` | „Einrichten“ im Portal (RFC-0161) |
| Assistent für die Spielleitung (CS 1373) | `setup/halle-spielleitung.json` | „Einrichten“ |
| Beispiel: fertiger Auftrag eröffnet einen Vorgang (RFC-0166 Stufe 3) | `setup/halle-vorgang.json` → `content/halle-vorgang.json` | „Einrichten“; der Flow läuft in Node-RED |
| Beispiel: Rückruf eröffnet je Team einen Vorgang (RFC-0168 Stufe 3) | `setup/halle-rueckruf.json` → `content/halle-rueckruf.json` | „Einrichten“; der Flow läuft in Node-RED |
| Beispiel: jede Charge geht als JSON an ein anderes System (RFC-0168 Stufe 4) | `setup/halle-weitergabe.json` → `content/halle-weitergabe.json`, Beispiel-Empfänger `content/halle-empfaenger.json` | „Einrichten“; beide Flows laufen in Node-RED |
| Assistent an der Maschine, spricht erst nach einem Scan (RFC-0164), mit Tafel (RFC-0165) | `setup/halle-maschinenkarten.json`, Karten in `karten.json` | „Einrichten“, danach die Karten im Chat einlesen |

Ob ein Befehl gilt, entscheidet allein der Schiedsrichter im Flow. App und Flow sprechen über den MQTT-Bereich, den die
Plattform der App gibt (RFC-0162).

**Warten (RFC-0166 Stufe 2):** `auf_maschine_warten` und `an_maschine_ansehen` (mit `sekunden`) melden `weiter_warten` und tragen `_meta["oaap/wait"]`. Mit MCP-Gateway ab
0.68.0 und Chat ab 0.54.0 wartet der Chat damit bis zu fünf Minuten, ohne das Modell zu fragen. Mit älteren Versionen fragt die KI wie bisher nach.

**Ereignisse (RFC-0166 Stufe 3):** Der Schiedsrichter meldet auf `ereignis/meldung`, `ereignisse.py` macht daraus drei dünne Ereignisse auf dem
Ereignisdienst des Mandanten (`events/` sind ihre Schemata). Ohne Ereignisdienst auf dem Knoten geschieht nichts.

**Hilfe:** `docs/` erklärt die Halle, `docs-elbfabrik/` das Vorbild aus öffentlichen Quellen; beide erscheinen in der App Hilfe
(RFC-0094). Das Drehbuch zum Vorführen steht in `VORFUEHREN.md`, nicht in der Hilfe.

**Chargen (RFC-0168 Stufe 1):** Der Schiedsrichter weiß, woraus eine Rückmeldung besteht, und schickt sie als `ereignis/charge`, alle zehn Sekunden
wieder, bis die App mit `befehl/quittung` bestätigt. Die App gibt die Nummer und führt die Akte in `/data/chargen.sqlite` (letzte fünf Spiele je Raum).

**Zwilling (Stufe 2):** In Räumen mit Haken legt die Akte in derselben Buchung einen Eintrag in ihren Ausgang; `zwilling.py` stellt ihn an `/twin/v1/batch` zu und wiederholt,
bis er ankommt. Schlüssel im Zwilling ist die zufällige Kennung, nicht die Nummer.

**Rückruf (Stufe 3):** Der Flow kennt Frist, Beträge und Führung je Maschine, die Akte weiß immer alles. `rueckruf.py` rechnet ab und entscheidet an einer Stelle (`sieht`, `hinaus`), was
ein Team erfährt. Jede neue Seite, jedes neue Werkzeug und jedes Ereignis zu Chargen muss dort fragen; `test_app.py … rueckruf` prüft jede Tür einzeln.

**Flow ändern:** `flow/funktionen/*.js` und `flow/halle.vue` ändern, `FASSUNG` in `flow/bauen.js` erhöhen, `node flow/bauen.js`.
`content/halle-boden.json` nie von Hand ändern.

| Prüfung | Aufruf |
|---|---|
| Regeln, Räume, Chargen und Weitergabe | `node flow/test/regeln.js`, `node flow/test/raeume.js`, `node flow/test/chargen.js`, `node flow/test/weitergabe.js` |
| App Ende zu Ende | `python test_app.py <ordner>`; braucht `paho-mqtt==2.1.0`, im Ordner `npm i aedes` |
| Bild im echten Node-RED | `node flow/test/bild.js <ordner>`; mit `chargen` dahinter der Code an der Maschine und der Rückruf. Einzeln laufen lassen, zwei Browser bremsen sich. Dort `npm i node-red@5.0.10 @flowfuse/node-red-dashboard@1.39.0 aedes mqtt` |
| Räume auf einem Knoten | `python test_raeume.py http://<knoten>:<port> 6` |
| Rezept und Inhalt gegen die Regeln der Plattform | `test/test_app_content.py` in `oaap-reference` |

Voraussetzungen: Plattform mit Manifest 0.38, Profil `broker`, Node-RED ab 0.7.0, MCP-Gateway ab 0.59.0, Chat ab 0.39.0. Die Rezepte brauchen wegen der Suchhilfen
MCP-Gateway 0.66.0 und Chat 0.51.0, „Workshop-Halle einrichten“ MCP-Gateway 0.67.0 und Chat 0.52.0 (30 Kacheln, drei Gruppen anfangs eingeklappt).
