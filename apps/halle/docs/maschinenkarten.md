# Der Code an der Maschine

An jeder Maschine hängt ein Etikett mit QR-Code. Wer es scannt, spricht mit dem Assistenten **An der Maschine**. Der weiß dann, vor
welcher Maschine Du stehst, und spricht nur über diese.

## Benutzen

1. Scanne das Etikett mit der Kamera des Telefons, oder öffne im Chat den Assistenten **An der Maschine** und tippe auf **Ort scannen**.
2. Oben im Gespräch steht die Maschine, zum Beispiel „Maschine 3“.
3. Frag nach dem Stand, oder nimm eine Kachel: **Ansehen**, **Rüsten**, **Starten**, **Menge melden**, **Störung beheben**.
4. Vor jedem Befehl fragt der Chat nach. Auf der Karte steht hinter der Maschine **von diesem Ort**.

**Menge melden** ohne Zahl meldet alles, was fertig und noch nicht gemeldet ist.

## Ansehen, ohne zu fragen

Die **Tafel** zeigt an der Maschine, wie das Spiel dort gerade steht: Zustand, Anzeige, Auftrag, Material, gemeldete Menge und was noch nicht
gemeldet ist. Sie erneuert sich etwa alle zwei Sekunden.

1. Im Chat links **An der Maschine ansehen** wählen, dann **Kamera starten**.
2. Die Kamera auf das Etikett halten. Die Tafel erscheint daneben. Mit dem großen Etikett geht das aus rund zwei Metern, mit dem kleinen aus etwa 50 cm.
3. Sind mehrere Etiketten im Bild, steht die Tafel am größten. Tippe auf ein anderes, um zu wechseln.
4. **Auf die Tafel tippen** hält sie fest: Die Kamera geht aus, die Werte laufen weiter.
5. **Assistent fragen** öffnet das Gespräch zu dieser Maschine, **Wieder ansehen** startet die Kamera neu.

Die Bilder der Kamera bleiben auf dem Gerät. Der Server erfährt nur, welches Etikett gemeint ist, und zählt Abfragen, ohne zu notieren, wer sie
gestellt hat. Werden die Werte grau, kam zuletzt nichts Neues an; nach 30 Sekunden verschwinden sie. Nach zehn Minuten ohne Berührung gehen Kamera
und Tafel aus.

## Wer darf hier was?

| Du stehst … | Ansehen | Bedienen |
|---|---|---|
| an der Maschine Deines Teams | ja | ja |
| an einer anderen Maschine | ja | nein, der Assistent nennt Deine Maschine |
| an einer Maschine, aber ohne Team | ja, solange es nur einen Raum gibt | nein, zuerst einem Team beitreten |

Der Code gibt kein Recht. Er sagt nur, wo Du stehst. Gehst Du zu einer anderen Maschine, scanne deren Code: Dann beginnt ein neues Gespräch.
Sagst Du nur „ich bin jetzt an Maschine 5“, bleibt der Assistent bei der gescannten.

Der Assistent **Halle** bleibt, wie er ist. Er braucht keinen Code und bedient immer die Maschine Deines Teams.

## Einrichten

Einmal je Mandant, für die Verwaltung. Die Halle selbst ist schon eingerichtet.

1. Der Betreiber gibt unter **Aufbau**, Abschnitt **Rezepte**, „Workshop-Halle: Assistent an der Maschine“ für den Mandanten frei.
2. **Einrichten** öffnen, das Rezept wählen, Modell, Ampeln und die sechs Häkchen setzen, **Was fehlt noch?**, dann **Einrichten**.
3. In der Workshop-Halle unter **Räume** die **Kartendatei herunterladen**.
4. Im Chat unter „Assistenten“, ⋯, „Kontextkarten“ **Datei einlesen …** wählen. Danach stehen dort sechs Karten.
5. Drucken und aufhängen: **Große Etiketten drucken** ergibt je Maschine ein halbes A4-Blatt mit Symbol, Nummer, Farbe und großem Code, gut zum Ansehen
   aus der Entfernung. **Etiketten drucken** ergibt die kleinen. Beide tragen denselben Code. Drucke mit 100 %, ohne „An Seite anpassen“.

War die Halle schon vor 0.13.0 eingerichtet, fehlt dem Assistenten die Tafel. Die Einrichtung ändert einen bestehenden Assistenten nie, darum:

1. Im Portal unter „Einrichten“ bei **Läufe** den alten Lauf „Workshop-Halle: Assistent an der Maschine“ öffnen und **Rückgängig** wählen.
2. Das Rezept (1.1.0) neu einrichten, mit denselben Angaben.
3. Die Kartendatei noch einmal einlesen; das bringt Symbol und Farbe.

Karten, Codes und gedruckte Etiketten gelten weiter. Hast du den Assistenten selbst geändert, bleibt er bei Schritt 1 stehen, und Schritt 2 meldet einen
Konflikt.

Die Karten gelten in jedem Raum: Welcher Raum gemeint ist, sagt das Team der Person. Ging ein Etikett verloren, gibt **Neuer Code** ein
frisches aus, das alte gilt dann nicht mehr.

Nötig sind Chat ab 0.50.0, MCP-Gateway ab 0.65.0 und die Plattform ab 0.1.563.
