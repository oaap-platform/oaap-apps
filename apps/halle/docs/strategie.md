# Strategie durchrechnen

Im [Training](training.md) schreibt jedes Team auf eine **Strategiekarte**, wie seine Maschine arbeiten soll. Ein **Computerspieler** spielt die Karte in
wenigen Sekunden durch: ganze Runden, mit denselben Regeln der Halle wie ihr. Er ist ein gewöhnliches Programm und keine KI. Mit derselben Karte und
derselben Liste kommt immer dasselbe heraus.

## Die Karte

| Feld | Auswahl |
|---|---|
| **Welcher Auftrag zuerst?** | der Reihe nach, höchster Umsatz, höchster Gewinn, höchster Gewinn je Minute, kürzestes Rüsten |
| **Regeln** | „Fertig melden“, „Weitermachen“ ([Regeln](regeln.md)) |
| **Auf billigeren Strom warten?** | nie, nur bei Wolken (5 €), immer, wenn es billiger wird |
| **Reaktion** | ruhig (15 s), normal (8 s), schnell (3 s) |

Die Reaktion ist die Zeit, die der Computerspieler vor jedem Handgriff nachdenkt. Ohne sie gewänne er immer, allein durch sein Tempo.
Nach einem Versuch schlägt die Seite Regeln und Reaktion vor, die zu eurem Spiel passen.

**Er weiß nur, was ihr seht:** eure offenen Aufträge, eure Maschine, das Wetter jetzt und im nächsten Abschnitt. Kommende Aufträge und Störungen kennt er nicht.
Einen Auftrag, der bis zum Ende der Runde nicht mehr fertig würde, rüstet er nicht. Die Regel „Weitermachen“ startet bei jedem Strompreis, auch wenn die Karte warten will.

## So geht es

1. Auf **Mein Team** in der Karte **Strategie** einen Namen und die Felder wählen, dann **Karte speichern**. Drei Karten passen hinein.
   Derselbe Name ändert die Karte.
2. Unter **Durchrechnen** eine Karte wählen, dazu im Vergleich mit einer zweiten, und **Strategie durchrechnen** drücken.
3. Das Ergebnis erscheint von selbst, bei einer Karte nach etwa zehn Sekunden, bei zweien nach zwanzig. Rechnen mehrere Teams, geht es der Reihe nach.

Im Chat geht dasselbe mit den Kacheln **Strategiekarte anlegen**, **Strategie durchrechnen** und **Strategien ansehen** in der Gruppe **Strategie im Training**.

## Das Ergebnis lesen

Gerechnet wird auf **zehn zufälligen Listen**. Zwei Karten spielen immer dieselben zehn. Wichtiger als der Mittelwert ist der Satz darunter:
„Plan A“ war auf 8 von 10 Listen besser. Liegen beide nah beieinander, sagt die Halle, dass es zu knapp ist.

Nach einem Versuch, der zu Ende gespielt ist, könnt ihr auch **die eigene Liste** wählen. Dann steht euer Ergebnis neben dem der Karte. Während des Versuchs ist
diese Liste gesperrt, sonst wäre die Simulation der Lösungszettel.

Eine Simulation steht nie in der Rangliste. Andere Teams sehen weder eure Karten noch eure Ergebnisse; die Leitung sieht die Ergebnisse im Reiter **Teams**.

## Und in der echten Fabrik?

Dort heißt eine solche Karte Prioritätsregel. Sie erst zu simulieren und dann an die Maschine zu geben, ist eine Aufgabe für den digitalen Zwilling. Einen
Unterschied gibt es: Hier stimmt das Modell genau, denn es ist dieselbe Halle. In der Wirklichkeit ist ein Modell immer eine Vereinfachung, und wie gut es ist,
entscheidet, was die Antwort wert ist.
