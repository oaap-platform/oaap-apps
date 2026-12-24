# Bildschirm in der Halle

Ein Bildschirm kann eine Tafel zeigen, ohne dass sich jemand anmeldet. Er erreicht nur diese eine
Tafel, in gekürzter Form, und nimmt auf Wunsch Vorschläge ohne Namen an. Ändern kann man dort nichts.

## Bildschirm aufhängen

Sie brauchen: ein Gerät mit Browser, Netz zur Plattform, und einen Mandanten-Administrator mit Handy.

1. **Tafel vorbereiten:** Der Administrator öffnet die Tafel, **Einrichten**, Abschnitt **Bildschirm**, und stellt
   *Bildschirm eingeschaltet* auf *ja*. Vorher zeigt die Seite rechts, welche Titel in der Halle zu lesen sind.
2. **Am Bildschirm** im Browser die Adresse öffnen, die im selben Abschnitt steht (sie endet auf
   `/auth/terminal`). Es erscheinen ein QR-Code und drei Ziffern.
3. **Mit dem Handy** den Code scannen, anmelden, die Tafel wählen, die drei Ziffern vom Bildschirm abtippen, Ort
   und Dauer eintragen. Der Bildschirm zeigt danach die Tafel.
4. Am Bildschirm den Browser auf Vollbild stellen (meist F11) und Energiesparen ausschalten.

Der Bildschirm gehört in einen Raum, zu dem nicht jeder Zutritt hat.

**Trennen und verlängern** geht im Portal unter **Zugänge**, ohne hinzugehen. Nach dem Trennen wird der
Bildschirm nach spätestens 20 Sekunden leer und zeigt wieder einen Code zum Koppeln. Alle Bildschirme einer Tafel
auf einmal schalten Sie im Abschnitt **Bildschirm** aus.

## Was der Bildschirm zeigt

- Titel, Spalte, Kategorie, Priorität, Verweildauer, Termin, Maschine, Runde und den *Text für den Bildschirm*.
  Was die Tafel ausblendet, fehlt auch hier.
- Die Vorgangsnummer nur, wenn die Tafel sie auf der Karte zeigt.
- Namen von Verantwortlichen nur, wenn es im Abschnitt **Bildschirm** erlaubt ist.
- **Nie:** die Beschreibung, Kommentare, Anhänge, wer etwas gemeldet hat, abgelehnte Vorschläge.

In der Ansicht **Halle** blättert jede Spalte alle 15 Sekunden, wenn nicht alle Karten Platz haben („2 / 4“). Wer
eine Karte antippt, sieht ihre Einzelheiten; danach steht das Blättern eine Minute still.

Dieselbe Seite sehen Sie angemeldet als **Vorschau des Bildschirms** (Link im Abschnitt **Bildschirm**).

## Titel und Text für den Bildschirm

Der **Titel** einer Karte ist in der Halle zu lesen. Schreiben Sie keine Namen hinein. Wer einen Vorgang auf eine
solche Tafel legt, kann den Titel dabei ändern; der alte steht im Verlauf des Vorgangs.

Der **Text für den Bildschirm** (höchstens 500 Zeichen) erklärt, was das Team tut. Er steht in den Details der Karte.

## Vorschläge ohne Namen

Mit *Vorschläge ohne Namen annehmen* hat der Bildschirm den Knopf **Vorschlag machen**. Gespeichert werden Text,
Zeit und der Bildschirm, kein Name.

- Ein Vorschlag wird ein Vorgang im Bereich der Tafel, Spalte *Vorschläge*, gemeldet von „Ohne Namen (Ort)“.
- **Sichten:** Bis jemand aus dem Team ihn gesehen hat, zeigt der Bildschirm nur eine Zahl („2 Vorschläge warten auf
  Sichtung“). Karte öffnen, Titel prüfen, **Auf die Tafel** drücken. Wer sie gleich in eine Spalte schiebt, hat sie
  damit auch gesichtet. Dasselbe gilt für Vorschläge angemeldeter Kolleginnen und Kollegen.
- Eine Rückfrage ist nicht möglich, weil niemand bekannt ist.
- Je Bildschirm gehen 10 Vorschläge in der Stunde, je Tafel höchstens 30 ungesichtete.
- Das Formular leert sich nach einer Minute ohne Eingabe.

Geht ein Vorgang in einen anderen Bereich, verschwindet er vom Bildschirm, bis ihn dort jemand wieder freigibt.
Dasselbe geschieht, wenn eine zugewiesene Person, die nicht zum Bereich gehört, Titel, Text für den Bildschirm oder
Objekt ändert.

## Wenn etwas nicht stimmt

| Der Bildschirm zeigt | Das heißt |
| --- | --- |
| **live** | alles aktuell |
| **Keine Verbindung – Stand von …** | Netz oder Plattform weg; er verbindet sich selbst neu |
| **Diese Tafel ist gerade ausgeschaltet** | im Abschnitt **Bildschirm** wieder einschalten; er sieht jede Minute nach |
| QR-Code und Ziffern | getrennt, abgelaufen oder lange ausgeschaltet; neu koppeln |

Im Abschnitt **Bildschirm** steht, dass eine neuere Plattform nötig ist? Dann braucht der Knoten zuerst ein Update (ab
0.1.554).
