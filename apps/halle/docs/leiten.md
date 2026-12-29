# Eine Runde leiten

Für die Rollen `keyuser` und `admin`. Die App zeigt dann oben **Räume** und **Profile**. Profile gelten in allen Räumen, siehe
[Spiele mit Profil starten](spielleitung.md). In einem Raum gibt es sieben Reiter:

| Reiter | Wofür | Was dort steht |
|---|---|---|
| **Lage** | zusehen | Maschinen, Rangliste, Lager und Fahrzeuge, erneuert sich von selbst |
| **Spiel** | vorbereiten | Spiel mit Profil, Pause, neue Runde, Vorführung, alle Einstellungen dieses Raums |
| **Eingreifen** | mitten im Spiel handeln | Störung, Eilauftrag, Rückruf, Maschine oder Auftrag freigeben, Fahrzeuge, Gefahrenzonen, Boden leeren |
| **Aufträge** | zusehen | Aufträge und Logbuch, erneuert sich von selbst |
| **Chargen** | zurückverfolgen | alle [Chargen](chargen.md) je Spiel und Team, Etiketten |
| **Teams** | Personen | Zugänge mit QR-Codes, Team-Codes, wer in welchem Team ist, [Abrechnungen](bon.md) aller Teams, im [Training](training.md) alle Versuche |
| **Raum** | verwalten | Name, Zahl der Teams, letzter Tag, zurücksetzen, löschen |

## Vor dem Workshop

1. **Raum wählen oder öffnen.** Ein Raum ist eine eigene Halle mit Boden, Aufträgen, Teams und Punkten. Höchstens sechs Räume
   sind möglich.
2. Unter **Teams** die **Zugänge dieses Raums** öffnen: ein Link mit QR-Code für den Bildschirm und einer je Team.
3. Unter **Spiel**, Abschnitt **Neues Spiel**: Profil und Teams wählen, **Spiel vorbereiten**, dann **Los geht’s**. Eine laufende Vorführung
   endet dabei. Das geht auch im Chat mit dem Assistenten **Spielleitung**.
4. Für die nächste Gruppe reicht **Neue Runde mit denselben Einstellungen**. Sollen alle zugleich beginnen: erst **Pause: Halle anhalten**, dann die
   neue Runde, dann **Los geht’s**.

## Einzelne Einstellungen ändern

Unter **Spiel**, Abschnitt **Nur in diesem Raum ändern**, stehen alle Einstellungen in sieben Gruppen. Dieselbe Maske hat jedes Profil.

| Gruppe | Einstellungen |
|---|---|
| **Wertung** | Rangliste nach gemeldeten Stück oder nach [Gewinn](gewinn-und-tauschen.md) |
| **Zusätzlich, nur mit Gewinn** | Tauschen, [Strom und Sonne](strom-und-sonne.md), [Fahrten kosten](fahrten-kosten.md), [Vorziehen und Eilaufträge](vorziehen.md) |
| **Die Halle denkt mit** | [Regeln und Empfehlungen](regeln.md), dazu Weitermachen |
| **Rückverfolgung** | [Chargen](chargen.md): jede Rückmeldung bekommt eine Nummer und einen Chargenpass; dazu auf Wunsch [Chargenführung und Rückruf](rueckruf.md) |
| **Training** | [gleiche Aufträge für alle](training.md), zum Üben und Vergleichen |
| **Fahrzeuge und Wege** | Zahl und Betrieb der [Fahrzeuge](fahrzeuge.md), Tempo, Gefahrenzonen |
| **Runde** | Zahl der Aufträge, [Rundenuhr](rundenuhr.md) |

- **Jetzt übernehmen** wirkt sofort, Aufträge und Punkte bleiben. Zahl der Aufträge und Rundenuhr gelten erst mit einer neuen Runde. Lager und
  Bestellungen beginnen nur dann von vorn, wenn sich an den Fahrzeugen etwas ändert.
- **Übernehmen und neue Runde** beginnt für alle Teams von vorn.
- **Als Profil speichern** hebt die Einstellungen für andere Räume auf.

Am besten vor einer neuen Runde umstellen: Gebucht wird immer, aber die Rüstzeiten der Karten gelten nur mit Gewinn.

## Während der Runde

- **Pause: Halle anhalten** im Reiter **Spiel** lehnt neue Befehle ab, laufende Vorgänge laufen zu Ende.

Alles Weitere steht unter **Eingreifen**:

- **Störung auslösen** an einer Maschine, mit eigenem Text oder zufällig.
- **Auftrag freigeben**, wenn ein Team einen angefangenen Auftrag liegen lässt. Danach kann jedes Team ihn weiterführen, die gemeldete
  Menge bleibt. Den Knopf gibt es nur, solange ein Auftrag unterbrochen ist.
- **Aufträge dazuwürfeln**, wenn ein Team schneller ist als die anderen.
- **Eilauftrag einwerfen**, wenn „Vorziehen und Eilaufträge“ an ist. Etwa alle drei Minuten kommt auch von selbst einer.
- **Rückruf auslösen**, wenn „Chargenführung und Rückruf“ an ist: Die Teams haben zwei Minuten zum Sperren, siehe [Rückruf](rueckruf.md).
- **Zone sperren**, zum Beispiel `H8:K12`. Fahrzeuge fahren außen herum. **Zone aufheben** entfernt auch Flächen, die Teams gesperrt haben.

Für die Nachbesprechung stehen im Reiter **Teams** die Abrechnungen aller Teams, solange keine neue Runde begonnen hat.

Der Reiter **Lage** zeigt je Team, wie oft es nachgefragt hat und welche Regeln an sind.

## Chargen in den digitalen Zwilling

Im Reiter **Raum** den Haken **Chargen in den Zwilling** setzen und **Speichern**. Ab dann kommt jede neue Charge dieses Raums auch in den
[digitalen Zwilling](chargen.md) des Mandanten. Dafür muss im Spiel **Chargen** an sein. Für Übungsrunden den Haken besser weglassen: Die Halle
räumt alte Spiele ab, der Zwilling nicht. Dort löscht nur die Verwaltung, jedes Objekt einzeln.

## Vorführung für Videos und Präsentationen

Künstliche Teams spielen eine ganze Runde. Am Ende sind alle Aufträge fertig, und die Rangliste steht groß im Bild.

1. Im Reiter **Spiel** unter **Vorführung** die **Dauer** wählen: 2, 5 oder 15 Minuten. Bei 2 Minuten arbeiten die Maschinen schneller.
2. Unter **Zeigt** ein Profil wählen. **Volle Fabrik** zeigt am meisten.
3. **Vorführung starten.** Boden, Aufträge und Punkte beginnen von vorn.

Mit **danach von vorn** steht die Rangliste 20 Sekunden, dann beginnt die Vorführung neu. Das passt für einen Bildschirm im Foyer. Teams können
währenddessen nicht spielen. **Vorführung beenden und Halle leeren** räumt auf.

## Vorschlag für 45 Minuten

| Zeit | Was | Schwierigkeit |
|---|---|---|
| 5 min | Anzeige erklären, Teams treten bei | 0 |
| 10 min | Boden färben, erster Auftrag mit Kacheln | 0 |
| 10 min | ganzer Auftrag mit einem Satz, dazu eine Störung | 0 |
| 15 min | Fahrzeuge auf Bestellung, eine Zone sperren | 2 |
| 5 min | Rangliste, Logbuch, Fragen aus der Hilfe | – |

Zeiten sind eine Schätzung und noch nicht mit einer Gruppe erprobt.
