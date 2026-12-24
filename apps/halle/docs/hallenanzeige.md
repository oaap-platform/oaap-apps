# Die Hallenanzeige lesen

Die Hallenanzeige ist das Dashboard für Beamer oder großen Bildschirm. Sie zeigt einen Raum und ändert nichts: Befehle kommen
aus dem Chat oder von der Leitung.

## Aufbau

| Bereich | Was dort steht |
|---|---|
| Oben | Maschinen 1 bis 3 |
| Mitte links | **Aufträge** mit Nummer, Material, gemeldeter Menge und Höchstmenge je Vorgang |
| Mitte | der Boden mit den Feldern A1 bis T20 |
| Mitte rechts | Name des Raums, Erklärung von Boden und Ampel, offene Bestellungen der Fahrzeuge |
| Unten | Maschinen 4 bis 6 |
| Rand rechts | **Logbuch** und **Rangliste** |

## Eine Maschine lesen

- Neben dem Namen steht der Status als Wort, darunter ein kurzer Text, zum Beispiel „fertigt 40 Stück“.
- **140 von 200** heißt: 140 Stück sind gemeldet, 200 verlangt der Auftrag.
- **+20 gefertigt** heißt: 20 Stück sind fertig, aber noch nicht gemeldet. Sie zählen erst nach der Meldung.
- Mit Fahrzeugen kommen zwei Balken dazu: **Material** und **Fertig**. Mehr dazu unter [Fahrzeuge und Lager](fahrzeuge.md).
- **nicht besetzt** heißt: In diesem Raum gibt es kein Team für diese Maschine.

## Ampel

| Farbe | Bedeutung |
|---|---|
| Grün | Produktion läuft |
| Gelb | rüstet gerade oder ist gerüstet |
| Rot | Störung |

Die Farbe steht nie allein, der Status ist immer auch als Wort zu lesen.

## Der Boden

- Der Boden hat 20 mal 20 Felder: Spalten A bis T, Zeilen 1 bis 20. `E15` ist Spalte E, Zeile 15.
- Gefärbt werden die Kanten der Felder, in Rot, Grün, Gelb, Blau, Violett oder Weiß; auch blinkend oder als Lauflicht.
- Helle Kästen zeigen ein Gewicht in Kilogramm.
- Rot gefüllte Felder mit Ausrufezeichen sind Gefahrenzonen. Nur die Leitung legt sie an, Fahrzeuge fahren außen herum.

## Logbuch und Rangliste

Das Logbuch zeigt die letzten Befehle mit Uhrzeit und Team. „abgelehnt“ ist kein Fehler der Technik: Eine Regel der Halle hat
den Befehl verhindert. Die Rangliste zählt gemeldete Stück und fertige Aufträge.

## Wenn die Anzeige leer bleibt

| Meldung | Ursache | Abhilfe |
|---|---|---|
| „Diesen Bildschirm-Link gibt es nicht mehr.“ | Die Leitung hat einen neuen Link erzeugt oder den Raum gelöscht. | Neuen Link unter **Zugänge** öffnen. |
| „Hier fehlt der Raum.“ | Die Adresse wurde ohne den Raum geöffnet. | Den ganzen Link unter **Zugänge** benutzen. |
| „Pause“ | Die Leitung hat die Halle angehalten. | Warten, bis es weitergeht. |
