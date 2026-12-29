# Einrichten und aktualisieren

## Einrichten

Die App bringt alles mit, was sie braucht. Einmal je Mandant:

1. Der Betreiber installiert die App. Der Knoten braucht einen MQTT-Broker (Profil `broker`).
2. Der Betreiber gibt unter **Aufbau**, Abschnitt **Rezepte**, „Workshop-Halle einrichten“ für den Mandanten frei. Dort
   steht auch, dass ein Flow mit eigenem Programmcode mitkommt.
3. Die Verwaltung des Mandanten öffnet **Einrichten**, wählt das Rezept, setzt Modell, Ampeln und die Häkchen
   für die Werkzeuge, klickt **Was fehlt noch?** und danach **Einrichten**.

Fehlen Node-RED, MCP-Gateway oder Chat, installiert das Rezept sie. Ein Modell muss der Mandant selbst haben. Soll der
Bildschirm ohne Anmeldung laufen, öffnet jemand danach das Dashboard der Node-RED-Instanz auf deren Seite im Portal.

## Codes an den Maschinen

Ein zweites Rezept legt den Assistenten **An der Maschine** an, der erst nach einem Scan spricht. Die Schritte stehen unter
[Der Code an der Maschine](maschinenkarten.md).

## Andere Apps reagieren lassen

Ein viertes Rezept ist ein Beispiel: Ein fertiger Auftrag der Halle eröffnet einen Vorgang, siehe
[Andere Apps erfahren, was in der Halle passiert](nach-aussen.md).

## Der Assistent für die Spielleitung

Ein drittes Rezept, „Workshop-Halle: Assistent für die Spielleitung“, legt den Assistenten **Spielleitung** an, siehe
[Spiele mit Profil starten](spielleitung.md). Freigeben und ausführen wie das erste, mit sieben Häkchen.

Danach sehen ihn alle im Mandanten, auch wenn die Halle nur der Leitung gehorcht. Soll er bei den Teilnehmern nicht auftauchen:

1. Unter **Rollen & Rechte** aus den Vorlagen der App **MCP-Gateway** (nicht der App Chat) zwei Rollen anlegen: „Assistenten des Teams benutzen“
   und „Assistenten des Teams pflegen“. Zuweisen immer mit demselben Team, zum Beispiel `spielleitung`: „benutzen“ allen, die leiten,
   „pflegen“ der Person, die Schritt 2 macht.
2. Im Chat unter **Assistenten** die **Spielleitung** bearbeiten, bei **Wer sieht ihn?** „ein Team“ wählen und unter **Team** `spielleitung` eintragen.

Auch die Verwaltung sieht ihn danach nur mit einer dieser beiden Rollen.

## Die Hilfe für den Assistenten

Diese Seiten erscheinen von selbst in der App **Hilfe** des Mandanten. Soll auch der Assistent **Halle** daraus antworten, gibt die
Verwaltung im MCP-Gateway der Sicht `halle` die lesenden Werkzeuge der Hilfe frei: `help_search`, `help_read`, `help_topics` und
`help_products`. Läuft die Halle als Test-Instanz, sieht nur die Verwaltung ihre Seiten.

## Nach einem Update

Nichts ändert sich von selbst. Unter **Einrichten** steht beim Lauf „neuer Stand vorhanden“; **Was fehlt noch?** zeigt, was
neu ist. Hat jemand den Flow in Node-RED von Hand geändert, bleibt er unberührt. Im Feld „Wenn jemand den Flow von Hand
geändert hat“ wählst Du dann: `stop` hält an, `keep` lässt ihn so, `beside` legt die neue Fassung ausgeschaltet daneben.

Die Kacheln und Rechte zum Tauschen kamen mit 0.14.0. Ein Assistent, der schon da ist, bekommt sie nicht von selbst: Entweder den alten Lauf
**Rückgängig** machen und neu einrichten, oder im MCP-Gateway der Sicht `halle` die Werkzeuge `tauschangebote_lesen`, `tausch_anbieten`,
`tausch_annehmen` und `tausch_ablehnen` freigeben. Beim zweiten Weg fehlen nur die Kacheln, Sätze im Chat gehen.
Genauso kam mit 0.15.0 das Werkzeug `wetter_lesen` für Strom und Sonne dazu, mit 0.16.0 `eilfahrt_bestellen` und mit 0.17.0 `vorgang_anhalten`. Die beiden letzten
ändern etwas. Mit 0.18.0 kam `rundenuhr_lesen`, das nur liest. `leitung_lage` aus 0.19.0 braucht die Sicht `halle` nicht, es antwortet nur der Spielleitung.
Mit 0.21.0 kamen `regeln_lesen`, das nur liest, und `regel_schalten`, das etwas ändert. Seit 0.23.0 hat das
Bedienfeld 30 Kacheln in acht Gruppen; **Tauschen**, **Regeln** und **Rangliste, Uhr und Wetter** sind anfangs eingeklappt.

## Rückgängig

Unter **Einrichten**, beim Lauf: **Rückgängig** nimmt zurück, was dieser Lauf angelegt hat. Ein von Hand geänderter Flow und
andere Reiter bleiben. Hat der Lauf Node-RED selbst installiert, wird die Instanz entfernt; ihre Daten bleiben auf dem Knoten,
und eine neue Instanz mit demselben Namen hat sie wieder. Hielt ein Lauf an, geht es dort mit **Weitermachen** oder
**Rückgängig** weiter, vorher beginnt kein neuer.

Zwei Hallen in einem Mandanten brauchen je eine eigene Node-RED-Instanz, weil jede die Seite `/dashboard/halle` belegt.
