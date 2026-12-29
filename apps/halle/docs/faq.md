# Häufige Fragen

## Steuert die Halle echte Maschinen?

Nein. Boden, Maschinen, Aufträge und Fahrzeuge sind simuliert. Es gibt keine Verbindung zur Elbfabrik oder einer anderen Anlage.

## Ist das eine App von Fraunhofer oder der Elbfabrik?

Nein. Die Halle ist von der Elbfabrik angeregt, aber kein Angebot von ihr oder vom Fraunhofer IFF. Was öffentlich über das
Vorbild bekannt ist, steht im Produkt „Elbfabrik (öffentliche Quellen)“, mit Verweisen auf die Originale.

## Warum wurde mein Befehl abgelehnt?

Der Satz der Halle nennt den Grund. Häufig sind:

| Satz | Was hilft |
|---|---|
| „Höchstmenge je Vorgang ist 40 …“ | in mehreren Vorgängen fertigen |
| „… hat keinen Auftrag. Zuerst rüsten.“ | für einen Auftrag rüsten |
| „Zuerst die 40 gefertigten Stück melden.“ | Menge melden, dann neu starten |
| „Auftrag 1000 läuft schon auf Maschine 2.“ | einen anderen offenen Auftrag nehmen |
| „Auftrag 1000 ist an Maschine 2 angefangen und bleibt dort.“ | einen anderen offenen Auftrag nehmen oder die Leitung um Freigabe bitten |
| „An Maschine 2 liegen schon 5 angefangene Aufträge.“ | zuerst einen davon fertigstellen |
| „Sie gehören noch zu keinem Team.“ | mit dem Team-Code beitreten |

## Kann ich die Maschine eines anderen Teams bedienen?

Nein. Dein Team ergibt sich aus Deiner Anmeldung, nicht aus dem, was Du schreibst.

## Darf jedes Team den Boden färben?

Ja, überall. Die letzte Farbe gilt. Eine gesperrte Fläche hebt nur das Team auf, das sie gesperrt hat, oder die Leitung.

## Geht es auch ohne KI?

Ja. Die Kacheln im Bedienfeld führen eine Aktion direkt aus. Auch die Suche in dieser Hilfe kommt ohne KI aus.

## Woher weiß die KI, wie es in der Halle steht?

Sie fragt mit Werkzeugen nach, zum Beispiel nach Maschinen, Aufträgen und Lagern. Diese Werkzeuge folgen dem offenen Standard
MCP (Model Context Protocol), über den KI-Programme Funktionen anderer Systeme aufrufen.

## Welche Technik steckt dahinter?

Der Ablauf und die Anzeige laufen in Node-RED, einem Werkzeug, in dem man Abläufe als Bausteine verbindet. Die App und Node-RED
tauschen Nachrichten über MQTT aus, ein schlankes Protokoll, das in Fabriken und bei vernetzten Geräten verbreitet ist.

## Was passiert nach dem letzten Tag eines Raums?

Ansehen geht weiter, Befehle nicht mehr. Die Leitung kann den Tag ändern.

## Kann ich den Assistenten „Halle“ auch zur Hilfe fragen?

Ja, wenn die Verwaltung ihm die Hilfe freigegeben hat. Dann sucht er in diesen Seiten und nennt, woher die Antwort stammt. Sagt er,
dass seine Werkzeuge das nicht hergeben, fehlt die Freigabe. Lesen und suchen kannst Du selbst im Chat unter **Hilfe & Wiki**.
