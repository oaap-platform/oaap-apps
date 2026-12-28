# Reihenfolgeplanung und ihre Daten

Welcher Auftrag kommt zuerst auf welche Maschine? Das heißt Reihenfolgeplanung oder Sequenzierung. Diese Seite fasst Folien von Tobias Kutzler
zusammen, Fraunhofer IFF, Kickstart-Webinar vom 27. Februar 2026. Einen öffentlichen Verweis auf die Folien haben wir nicht gefunden. Was mit
„In unserer Halle“ beginnt, stammt von uns.

## Was zu beachten ist

Liefertermine und Prioritäten, die Auslastung von Personal und Maschinen, Rüst- und Nebenzeiten, die Durchlaufzeit. Dazu kommen Grenzen: Welche
Maschine kann was, wann wird sie gewartet, und wer ist dafür ausgebildet?

## Drei Zielkonflikte

| Man möchte … | … und zugleich | In unserer Halle |
|---|---|---|
| Termine halten | selten rüsten | Ein Eilauftrag bringt mehr, kostet aber oft ein neues Rüsten |
| Maschinen auslasten | kurze Durchlaufzeiten | Wer immer etwas Neues anfängt, hat viele halbfertige Aufträge |
| beweglich bleiben | verlässlich planen | Störung, Wetter und Eilauftrag werfen den Plan um |

Eine Reihenfolge, die in allem die beste ist, gibt es darum meist nicht. Man muss entscheiden, was gerade wichtiger ist.

## Warum es oft an den Daten liegt

- **Sie fehlen:** Rüst- und Störungszeiten werden nicht erfasst oder nur mühsam von Hand.
- **Sie stimmen nicht:** Zwei Systeme nennen verschiedene Werte, oder dasselbe Wort bedeutet Verschiedenes.
- **Sie sind zu grob:** Bekannt ist der Auftrag, aber nicht der einzelne Arbeitsgang.
- **Sie kommen zu spät:** Der Plan kennt den Zustand von gestern.

Das trifft jedes Verfahren. Einer KI fehlen geeignete Beispiele zum Lernen. Feste Rechenregeln arbeiten mit geschätzten Werten, und ein Fehler
darin verschiebt das Ergebnis.

## Was hilft

Der Vortrag schlägt eine gemeinsame Datenbasis nach dem Muster des [Unified Namespace](datengetriebene-fertigung.md) vor, mit früheren Werten und
aktuellen Zuständen. KI kann darauf mehrere Pläne ausrechnen, die Menschen anhand von Kennzahlen vergleichen. Auch die Akzeptanz gehört dazu: Erfahrung
und IT-System widersprechen sich manchmal, und von Hand wird eingegriffen.

## In unserer Halle ausprobieren

- „Welche offenen Aufträge haben eine kurze Rüstzeit, und was bringen sie?“
- „Vergleich zwei Reihenfolgen: zuerst der Eilauftrag oder zuerst der alte.“
- „Welche Angabe fehlt dir für einen besseren Plan?“
