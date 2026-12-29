# Die Hallenanzeige lesen

Die Hallenanzeige ist das Dashboard für Beamer oder großen Bildschirm. Sie zeigt einen Raum und ändert nichts: Befehle kommen
aus dem Chat oder von der Leitung.

## Aufbau

| Bereich | Was dort steht |
|---|---|
| Oben | Maschinen 1 bis 3 |
| Mitte links | **Offene Aufträge** als Karten, höchstens sechs; weitere liegen im Stapel, der Chat kennt sie alle |
| Mitte | der Boden mit den Feldern A1 bis T20 |
| Mitte rechts | Name des Raums, mit Strom und Sonne das Wetter mit Strompreis und Vorhersage, Erklärung von Karten und Rahmen, offene Bestellungen der Fahrzeuge |
| Unten | Maschinen 4 bis 6 |
| Rand rechts | **Logbuch** und **Rangliste**, darüber die [Rundenuhr](rundenuhr.md), wenn die Leitung sie gestellt hat |

## Eine Auftragskarte lesen

Jede Karte beschreibt den Auftrag in fünf Kategorien, mit ein bis fünf Sternen und als Bild.

| Kategorie | Was die Zahl heißt |
|---|---|
| **Komplexität** | so oft muss mindestens gefertigt und gemeldet werden; 150 Stück bei höchstens 50 sind `3 ×` |
| **Dauer** | einmal rüsten und alle Stück fertigen, in Sekunden, ohne Pausen dazwischen |
| **Umsatz** | Euro, wenn der Auftrag fertig ist; zählt nur, wenn die Rangliste nach Gewinn geht |
| **Rüsten** | so lange dauert das Rüsten; zählt nur mit Gewinn, sonst dauert es immer 8 Sekunden |
| **Energie** | so viel Strom braucht der ganze Auftrag, in kWh; zählt nur mit [Strom und Sonne](strom-und-sonne.md) |

Was gerade nicht zählt, steht grau und ohne Zahl.

Viele Sterne und ein großes Feld im Bild heißen „viel davon“, nicht „besser“. Ein gelbes Schild mit Uhr heißt Eilauftrag: Es zeigt
Restzeit und Aufschlag. Steht dort `Kunde` mit einem Betrag, wartet ein Kunde, und dieser Bonus schmilzt gerade. Beides gibt es nur mit
[Vorziehen und Eilaufträgen](vorziehen.md).

## Angefangene Aufträge

Über jeder Maschine liegen kleine Karten: vorn der Auftrag, der gerade gerüstet ist oder läuft, daneben die unterbrochenen.

| Rahmen | Bedeutung |
|---|---|
| Grün | läuft |
| Gelb | rüstet, ist gerüstet oder wartet auf ein Fahrzeug |
| Blau | fertig, die Menge ist noch zu melden |
| Rot | Störung |
| Gestrichelt | unterbrochen; Balken und Zahl zeigen, was schon gemeldet ist |

Ein Auftrag mit gemeldeter Menge bleibt an seiner Maschine, auch wenn das Team für einen anderen rüstet. Fünf Karten haben Platz. Steht dort
`⇄ T5` statt „Pause“, ist er Team 5 zum Tausch angeboten.

## Eine Maschine lesen

- Neben dem Namen steht der Status als Wort, darunter ein kurzer Text, zum Beispiel „fertigt 40 Stück“.
- **140 von 200** heißt: 140 Stück sind gemeldet, 200 verlangt der Auftrag.
- **+20 gefertigt** heißt: 20 Stück sind fertig, aber noch nicht gemeldet. Sie zählen erst nach der Meldung.
- Mit Fahrzeugen kommen zwei Balken dazu: **Material** und **Fertig**. Mehr dazu unter [Fahrzeuge und Lager](fahrzeuge.md).
- Eine **Glühbirne** zeigt eine Empfehlung der Halle, ein grünes Schild wie **3 Regeln**, was sie für das Team selbst erledigt, siehe [Regeln und Empfehlungen](regeln.md).
- Ein **Code** neben der Maschine führt zum Pass der Charge, die das Team gerade gemeldet hat, siehe [Chargen und Chargenpass](chargen.md). Er verschwindet nach 45 Sekunden.
- Im [Training](training.md) steht je Aufgabe eine Karte mit den Zahlen der Teams: grau offen, gelb in Arbeit, grün fertig. Oben rechts die Nummer der Liste und der Versuch.
- Ein rotes Feld **Rückruf** rechts oben zeigt Material und Restzeit. Unter der Rangliste steht je Team, wie es Chargen führt: **A** je Auftrag, **M** je Meldung, siehe [Rückruf](rueckruf.md).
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
- Rot blinkend umrandete Felder mit `T2` hat Team 2 gesperrt. Auch dort fährt kein Fahrzeug, siehe [Boden färben und sperren](boden.md).

## Logbuch und Rangliste

Das Logbuch zeigt die letzten Befehle mit Uhrzeit und Team. „abgelehnt“ ist kein Fehler der Technik: Eine Regel der Halle hat
den Befehl verhindert. Die Rangliste zählt gemeldete Stück und fertige Aufträge oder, wenn
die Leitung das gewählt hat, den Gewinn. Mehr dazu unter [Gewinn und Tauschen](gewinn-und-tauschen.md).
Darunter steht, wie oft jedes Team **nachgefragt** hat. Das zählt nicht für die Rangliste.

## Wenn die Anzeige leer bleibt

| Meldung | Ursache | Abhilfe |
|---|---|---|
| „Diesen Bildschirm-Link gibt es nicht mehr.“ | Die Leitung hat einen neuen Link erzeugt oder den Raum gelöscht. | Neuen Link unter **Zugänge** öffnen. |
| „Hier fehlt der Raum.“ | Die Adresse wurde ohne den Raum geöffnet. | Den ganzen Link unter **Zugänge** benutzen. |
| „Pause“ | Die Leitung hat die Halle angehalten. | Warten, bis es weitergeht. |
