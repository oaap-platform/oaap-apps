# Fragen zur datengetriebenen Fertigung

Kurze Antworten für Workshops. Wo keine Quelle steht, ist es unsere eigene Erklärung und keine Aussage des Fraunhofer IFF.

## Was heißt datengetriebene Fertigung in einem Satz?

Maschinen, Fahrzeuge und Programme melden, was geschieht, und andere reagieren sofort darauf, statt auf Listen und Nachfragen zu warten.
Mehr: [Datengetriebene Fertigung](datengetriebene-fertigung.md).

## Was ist der Unterschied zwischen Polling und Ereignissen?

Polling heißt: immer wieder nachfragen. Bei einem Ereignis meldet sich, wo etwas geschieht. Mehr mit Beispiel:
[Melden statt abfragen](ereignisse.md).

## Was ist ein Unified Namespace?

Ein gemeinsamer Ort für alle aktuellen Daten eines Betriebs, geordnet nach vereinbarten Namen. Jedes System braucht nur eine Verbindung dorthin.
Das Whitepaper des Fraunhofer IFF nennt ihn die „Single Source of Truth“ im Unternehmen, also die eine Stelle, die gilt.

Ein erfundenes Beispiel für so einen Namen: `werk1/halle2/maschine3/zustand`.

## Was sind Punkt-zu-Punkt-Verbindungen, und was stört daran?

Jedes System ist einzeln mit jedem anderen verbunden, mit dem es Daten tauscht. Bei zehn Systemen können das bis zu 45 Verbindungen werden. Über
eine gemeinsame Stelle sind es zehn. Jede Änderung an einem System betrifft sonst alle seine Partner.

## Was ist die Automatisierungspyramide?

Das klassische Bild der Fabrik-IT: unten Sensoren und Steuerungen, darüber die Fertigungssteuerung (MES), ganz oben das ERP. Daten wandern Stufe für
Stufe. Laut Whitepaper führt das zu Verzögerungen und widersprüchlichen Daten.

## Braucht man für datengetriebene Fertigung KI?

Nein. Viele Reaktionen sind einfache Regeln: „Vorgang fertig, also Fahrzeug schicken.“ Das ist schnell, günstig und jedes Mal gleich. KI lohnt sich,
wo abgewogen oder etwas in eigenen Worten gefragt wird. Und sie braucht dafür verlässliche Daten.

## Warum soll die KI nicht einfach ständig nachfragen?

Jede Nachfrage eines KI-Assistenten kostet Rechenzeit und oft Geld, auch wenn sich nichts geändert hat. Besser meldet sich die Maschine, eine Regel erledigt
das Übliche, und die KI kommt dazu, wenn jemand sie braucht.

## Was hat das ERP von der datengetriebenen Fertigung?

Es erfährt sofort, was in der Halle geschieht, und kann selbst etwas melden, zum Beispiel einen freigegebenen Auftrag. Jörg Müller zeigte das 2025
beim SAP Stammtisch Magdeburg: Start, Pause und Stopp an einer Maschine werden zu Ereignissen, und das SAP-System kann umgekehrt den Messwert einer Waage lesen
([Folien 10 bis 12](https://sapstammtisch.github.io/Magdeburg/archiv/20251124/20251124_Brandeis_SAP_Stammtisch_Datenorientierung.pdf)).

## Muss man dafür alles neu kaufen?

Das Whitepaper beschreibt den Weg als schrittweise. In seinem Beispiel aus der Möbelindustrie wurden zuerst einzelne Systeme angebunden. Der Aufwand
für Anbindungen sank dort laut Fraunhofer IFF um bis zu 50 Prozent. Das ist ein Einzelfall, kein Versprechen für andere Betriebe.

## Womit fängt man an?

Mit einem Ablauf, der heute wehtut, nicht mit der Technik. Zum Beispiel: Die Maschine steht, weil niemand gemerkt hat, dass Material fehlt. Fragt dann:

1. Welches Ereignis müsste gemeldet werden?
2. Wer weiß es zuerst?
3. Wer muss es erfahren, und was soll dann geschehen?

## Was sind MQTT und Node-RED?

**MQTT** ist ein schlankes Protokoll für Nachrichten: Sender schicken sie an einen Broker, Empfänger abonnieren Themen. **Node-RED** ist ein Werkzeug, in dem
man Abläufe aus Bausteinen verbindet. Beides kommt in der Elbfabrik vor ([Folie 9](https://sapstammtisch.github.io/Magdeburg/archiv/20251124/20251124_Brandeis_SAP_Stammtisch_Datenorientierung.pdf)) und in
unserer Halle.

## Was ist eine Verwaltungsschale (AAS)?

Ein genormt aufgebautes digitales Gegenstück zu einem Ding, zum Beispiel einer Maschine. Sie heißt auf Englisch Asset Administration Shell. Die
Industrial Digital Twin Association schreibt, sie setze den digitalen Zwilling für die Industrie 4.0 um ([IDTA](https://industrialdigitaltwin.org/technologie)).
So können auch Betriebe Angaben austauschen, die verschiedene Software benutzen.

## Was ist der digitale Batteriepass?

Eine elektronische Akte zu einer einzelnen Batterie. Ab dem 18. Februar 2027 brauchen ihn in der EU neu in Verkehr gebrachte Batterien von
Elektrofahrzeugen und leichten Verkehrsmitteln, dazu Industriebatterien mit mehr als 2 kWh
([Verordnung (EU) 2023/1542, Artikel 77](https://eur-lex.europa.eu/legal-content/DE/TXT/HTML/?uri=CELEX:32023R1542)). Viele Angaben dafür entstehen in der
Fertigung. Wer sie dort gleich erfasst, muss sie später nicht zusammensuchen. Das ist keine Rechtsberatung.

## Gehen dadurch Arbeitsplätze verloren?

Das kann diese Hilfe nicht beantworten. Das Whitepaper empfiehlt, neue Planungssysteme früh gemeinsam mit der Arbeitnehmervertretung vorzubereiten.
In unserer Halle machen Programme Vorschläge oder erledigen Fahrten. Was gefertigt wird, entscheidet das Team.

## Warum scheitert gute Planung oft an den Daten?

Weil Zeiten fehlen, Systeme sich widersprechen oder der Plan den Zustand von gestern kennt. Mehr: [Reihenfolgeplanung und ihre Daten](reihenfolgeplanung.md).

## Wo kann ich mehr sehen oder lesen?

Zwei Videos von Jörg Müller, Brandeis Consulting. Das erste führt in das Thema ein und zeigt die SAP-Sicht:

![Einführung in die datengetriebene Fertigung, 32 Minuten](https://www.youtube.com/watch?v=VmIV7EXRXWY)

Das zweite erklärt die Verwaltungsschale:

![Asset Administration Shell bzw. Verwaltungsschale, 14 Minuten](https://www.youtube.com/watch?v=-0xiCo92CUY)

Weitere Beiträge: [Datengetriebene Fertigung](datengetriebene-fertigung.md), Abschnitt „Zum Weiterlesen und Ansehen“.
