# Eine Sicht anlegen und Werkzeuge freigeben

Für die Verwaltung (Rolle `admin`).

## Sicht anlegen

1. Reiter **Sichten** → **+ Sicht anlegen**.
2. **Name**: wird Teil der Adresse (`/mcp/<name>`).
3. **Höchste Wirkungsklasse**: lesen, schreiben oder ausführen. Ein
   Werkzeug mit höherer Klasse ist in dieser Sicht nicht aufrufbar.
4. **Zugänge**: wer hinein darf – mit Schlüssel, mit Anmeldung am
   Anmeldedienst, über die Plattform (Personen aus einem Chat).

## Werkzeuge zuordnen

Auf der Seite der Sicht steht unter **Zuordnen** ein Baum aller Kataloge:
Server → Art → Eintrag.

- Haken setzen gibt frei. Der Name in der Sicht wird vorgeschlagen; die
  Wirkungsklasse wählst du daneben. Was der Server über sein Werkzeug sagt,
  ist nur ein Vorschlag.
- Haken entfernen nimmt heraus.
- **Zuordnung speichern**.

## Zuschnitt

Unter **Freigegebene Einträge** → **Zuschnitt ändern** lassen sich je
Eintrag ein eigener Name, eine eigene Beschreibung, **feste Argumente**
(verschwinden aus dem Schema, das der Client sieht) und **Grenzen**
(erlaubte Werte oder ein Muster wie `Z*`) setzen. Ein begrenztes Argument
ist Pflicht: Ein Aufruf ohne es wird abgelehnt.

## Abfragen einer Tafel

Liest jemand Werte über die Seite „An der Maschine ansehen“ im Chat, geschieht das alle paar Sekunden. Darum zählt das Gateway diese Abfragen nur,
je Tag, Zugangsprofil und Werkzeug, **ohne Namen**. Auf der Seite der Sicht lässt sich unter **Abfragen einer Tafel** auf Aufzeichnung mit Person
umstellen. Damit entsteht ein Verlauf, wer wann wo hingesehen hat: Kläre das vorher mit den Beschäftigten und, wo es einen gibt, mit dem Betriebsrat.
Schreibende Werkzeuge lehnt das Gateway für eine Tafel ab.

## Wenn ein Server seinen Text ändert

Meldet ein Server für ein freigegebenes Werkzeug einen anderen Text, ist es
in jeder Sicht gesperrt. Die Seite der Sicht zeigt alten und neuen Text
nebeneinander. Lies den neuen Text – er geht unmittelbar ins Modell – und
bestätige ihn erst dann. Übernommen wird genau der Text, den du gesehen hast:
Hat der Server ihn inzwischen wieder geändert, lade die Seite neu. Meldet sich
das Werkzeug jetzt als schreibend, ist die strengere Klasse vorgewählt.

## Kopieren, umbenennen, Multi-System

Auf der Seite der Sicht: **Kopieren oder umbenennen** (Freigaben gehen
mit). Liegen Server mehrerer Zielsysteme in der Sicht, lässt sie sich in
eine Multi-System-Sicht umwandeln; die Zielsysteme pflegst du im Reiter
**Systemlandschaft**.
