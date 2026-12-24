# Workshop-Halle

Eine gespielte Fabrikhalle für Workshops. Auf dem Bildschirm liegt ein Boden aus Leuchtfeldern, darauf stehen Maschinen,
Lager und Fahrzeuge. Teams lösen Aufträge, indem sie dem Assistenten im Chat sagen, was geschehen soll. Es ist ein Spiel:
Dahinter steht keine echte Anlage.

## Mitspielen

1. Die Leitung gibt Deinem Team einen Code.
2. Öffne im Chat den Assistenten **Halle** und wähle im Bedienfeld **Team beitreten**, oder schreib ihm den Code.
3. Frag nach Deinem Auftrag, rüste eine Maschine, starte sie und melde die Stückzahl. Kacheln und freie Sätze gehen beide.

Was die Halle nicht erlaubt, sagt sie mit einem Satz, zum Beispiel: Das Werkzeug passt nicht zum Auftrag.

## Eine Runde leiten

Die Leitung (Rollen `keyuser` und `admin`) öffnet die App und dort die Seite für die Leitung: Räume anlegen, Codes anzeigen,
Aufträge würfeln, Störungen auslösen, pausieren, Rangliste. Den Link für den Bildschirm nennt die App unter **Zugänge**.

## Einrichten

Die App bringt alles mit, was sie braucht. Einmal je Mandant:

1. Der Betreiber installiert die App. Der Knoten braucht einen MQTT-Broker (Profil `broker`).
2. Der Betreiber gibt unter **Aufbau**, Abschnitt **Rezepte**, „Workshop-Halle einrichten“ für den Mandanten frei. Dort
   steht auch, dass ein Flow mit eigenem Programmcode mitkommt.
3. Die Verwaltung des Mandanten öffnet **Einrichten**, wählt das Rezept, setzt Modell, Ampeln und die zehn Häkchen
   für die Werkzeuge, klickt **Was fehlt noch?** und danach **Einrichten**.

Fehlen Node-RED, MCP-Gateway oder Chat, installiert das Rezept sie. Ein Modell muss der Mandant selbst haben. Soll der
Bildschirm ohne Anmeldung laufen, öffnet jemand danach das Dashboard der Node-RED-Instanz auf deren Seite im Portal.

## Nach einem Update

Nichts ändert sich von selbst. Unter **Einrichten** steht beim Lauf „neuer Stand vorhanden“; **Was fehlt noch?** zeigt, was
neu ist. Hat jemand den Flow in Node-RED von Hand geändert, bleibt er unberührt. Im Feld „Wenn jemand den Flow von Hand
geändert hat“ wählst Du dann: `stop` hält an, `keep` lässt ihn so, `beside` legt die neue Fassung ausgeschaltet daneben.

## Rückgängig

Unter **Einrichten**, beim Lauf: **Rückgängig** nimmt zurück, was dieser Lauf angelegt hat. Ein von Hand geänderter Flow und
andere Reiter bleiben. Hat der Lauf Node-RED selbst installiert, wird die Instanz entfernt; ihre Daten bleiben auf dem Knoten,
und eine neue Instanz mit demselben Namen hat sie wieder. Hielt ein Lauf an, geht es dort mit **Weitermachen** oder
**Rückgängig** weiter, vorher beginnt kein neuer.

Zwei Hallen in einem Mandanten brauchen je eine eigene Node-RED-Instanz, weil jede die Seite `/dashboard/halle` belegt.
