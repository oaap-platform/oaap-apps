# Andere Apps erfahren, was in der Halle passiert

Die Halle meldet vier Dinge von sich aus, sobald sie geschehen. Andere Apps des Mandanten können darauf reagieren, ohne
ständig nachzufragen.

| Ereignis | Wann | Was darin steht |
|---|---|---|
| `app.halle.order.chosen.v1` | Ein Team rüstet zum ersten Mal für einen Auftrag. | Raum, Team, Auftrag, Menge |
| `app.halle.order.finished.v1` | Die ganze Menge ist gemeldet, von Hand oder durch eine Regel. | dazu Umsatz und Kosten, wenn die Rangliste nach Gewinn zählt |
| `app.halle.round.ended.v1` | Die Rundenuhr ist abgelaufen. | je Team Aufträge, Stück und bei Gewinn der Gewinn |
| `app.halle.batch.recorded.v1` | Eine Charge ist entstanden. Nur in Räumen mit **Chargen**. | Raum, Team, Auftrag, Menge, Chargennummer |

Namen von Personen und Texte aus Sprechblasen stehen nie darin. Eine Vorführung meldet nichts. Einzelne Durchläufe und Fahrzeuge
meldet die Halle hier auch nicht: Das sind Zustände, die auf der Anzeige und im MQTT-Bereich der App stehen.

Ein Ereignis bekommt nur, wem die Verwaltung es freigibt.

## Beispiel: Ein fertiger Auftrag wird ein Vorgang

Das Rezept **Workshop-Halle: Vorgang je fertigem Auftrag (Beispiel)** legt einen kleinen Flow nach Node-RED. Ist ein Auftrag
fertig, eröffnet er einen Vorgang mit Auftrag, Team und Menge. Niemand fragt danach, und keine KI läuft mit. So könnte die
Fertigmeldung in ein ERP-System kommen.

Vorausgesetzt sind Node-RED und die App **Vorgänge** im selben Mandanten.

1. Der Betreiber gibt das Rezept unter **Aufbau**, Abschnitt **Rezepte**, für den Mandanten frei.
2. Die Verwaltung öffnet **Einrichten** und startet das Rezept.
3. Es hält beim ersten Schritt an und nennt zwei Freigaben im Portal: Node-RED darf das Ereignis empfangen, und die Halle darf
   es ihm liefern. Danach dort bestätigen.
4. Einen Auftrag fertig spielen. Nach einigen Sekunden steht der Vorgang in der App **Vorgänge**.

Beenden: In Node-RED den Reiter **Halle: Vorgang je Auftrag** ausschalten, oder den Lauf unter **Einrichten** rückgängig machen.

Die Nummer eines Auftrags gibt es in jedem Raum und in jeder Runde neu. Wer Ereignisse zuordnet, nimmt den Raum dazu. Startet
die Hallen-App genau in dem Augenblick neu, in dem etwas fertig wird, kann ein Ereignis fehlen.
