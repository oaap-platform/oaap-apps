# Melden statt abfragen: Ereignisse

Diese Seite ist unsere eigene Erklärung, keine Aussage des Fraunhofer IFF. Sie zeigt den Kern der
[datengetriebenen Fertigung](datengetriebene-fertigung.md) an Beispielen aus der Workshop-Halle.

## Der Unterschied

- **Abfragen** (englisch „Polling“): Ein System fragt immer wieder nach: „Schon fertig? Schon fertig?“
- **Ereignis**: Die Maschine meldet einmal: „Vorgang fertig, 40 Stück.“ Wer es wissen will, hat das Thema abonniert.

| | Abfragen | Ereignis |
|---|---|---|
| Wer beginnt? | wer die Auskunft braucht | wo etwas geschieht |
| Wie schnell? | erst bei der nächsten Abfrage | fast sofort |
| Aufwand, wenn nichts geschieht | jede Frage kostet trotzdem | keiner |
| Noch ein Empfänger | noch jemand, der ständig fragt | noch ein Abonnement, der Sender ändert nichts |
| Kurze Zwischenstände | können zwischen zwei Abfragen verloren gehen | werden einzeln gemeldet |

## Ein Beispiel

Ein Vorgang ist fertig. Dieselbe Meldung kann mehreres anstoßen:

- Der Leitstand schickt ein Fahrzeug, das die Fertigteile holt.
- Das ERP-System, also die Software für Aufträge, Bestände und Rechnungen, bucht die Menge.
- Die Anzeige zeigt die Maschine als frei.

Die Maschine kennt keinen dieser Empfänger. Kommt morgen eine Auswertung dazu, bleibt an der Maschine alles, wie es ist.

## Ein Ereignis ersetzt den aktuellen Stand nicht

Man braucht beides. Das **Ereignis** sagt, dass etwas geschehen ist. Der **Stand** sagt, wie es jetzt ist. Wer neu dazukommt, hat frühere
Ereignisse verpasst und muss den Stand lesen können. MQTT kennt dafür die „Retained Message“: Der Broker, also die Vermittlungsstelle für die
Nachrichten, hebt zu einem Thema die letzte so gekennzeichnete Nachricht auf und gibt sie neuen Abonnenten
([MQTT 5.0, Abschnitt 3.3.1.3](https://docs.oasis-open.org/mqtt/mqtt/v5.0/os/mqtt-v5.0-os.html)).

## Worauf man achten muss

- **Nichts verlieren:** War ein Empfänger kurz weg, muss die Meldung nachgeliefert werden oder der Stand lesbar sein.
- **Doppelte vertragen:** Eine Meldung kann zweimal ankommen. Sie darf nicht zweimal gebucht werden.
- **Gleiche Sprache:** Alle müssen dasselbe unter „fertig“ verstehen, mit Einheit und Zeitpunkt.
- **Rechte:** Wer darf melden, wer darf mithören?

## Wann Abfragen genügt

Ändert sich ein Wert selten, eilt es nicht und fragt nur ein System, ist eine Abfrage oft einfacher. Auch ein altes System, das selbst
nichts melden kann, muss man fragen. Ein kleines Programm davor kann aus den Antworten Ereignisse machen.

## Wo unsere Halle heute steht

- **Ereignisse und Stände:** Die Halle verschickt ihren Stand über MQTT, sobald sich etwas ändert. Die Hallenanzeige zeigt ihn ohne Nachfrage.
- **Eine Regel ohne KI:** Bei Schwierigkeit 1 schickt der Leitstand selbst ein Fahrzeug, sobald Platz für eine ganze Ladung Material ist oder
  eine ganze Ladung Fertigteile bereitliegt.
- **Regeln, die ein Team einschaltet:** Erlaubt die Leitung sie, meldet die Halle fertige Mengen, bestellt Material, lässt Fertigteile abholen und startet den nächsten Vorgang.
  Auslöser ist jedes Mal ein Ereignis an der Maschine. Mehr dazu im Produkt **Workshop-Halle**, Seite „Die Halle denkt mit“.
- **Abfragen:** Der Assistent im Chat fragt nach. Wartet er auf eine Maschine, tut er das höchstens 20 Sekunden am Stück und fragt dann erneut.
