# Tafeln

Eine **Tafel** ist das schwarze Brett eines Teams: Karten in den Spalten **Vorschläge**,
**Plan**, **Do**, **Check** und **Act**. Ändert jemand eine Karte, sehen es alle, die die Tafel
geöffnet haben, sofort, ohne neu zu laden. Jede Karte ist ein ganz normaler Vorgang.

## Eine Tafel lesen

1. Reiter **Tafeln**, dann die Tafel anklicken. Der Reiter erscheint, wenn es eine Tafel gibt,
   deren Bereich Sie lesen dürfen.
2. Unter **Ansicht** zwischen **Spalten**, **Vier Felder** und **Halle** (große Schrift, blättert von selbst) wählen. Das gilt nur für Sie in
   diesem Browser.
3. **Vollbild** ist für den großen Bildschirm gedacht. Ohne Anmeldung geht es mit einem [Bildschirm in der Halle](bildschirm.md).

Neben dem Titel steht, ob die Tafel aktuell ist:

| Anzeige | Bedeutung |
| --- | --- |
| **live** | Änderungen kommen sofort |
| **aktuell, alle 15 s** | zu viele Tafeln sind offen; diese fragt alle 15 Sekunden nach |
| **Keine Verbindung – Stand von …** | was Sie sehen, kann veraltet sein; die Tafel verbindet sich selbst neu |

Steht unten „weitere Karten darfst du nicht lesen“, liegen dort Vorgänge aus Bereichen, die Sie
nicht sehen. Eine Tafel gibt niemandem ein Leserecht dazu.

## Mit Karten arbeiten

- **Neue Karte:** Knopf oben rechts. In *Vorschläge* wartet sie auf eine Entscheidung.
- **Verschieben:** Karte ziehen, oder anklicken und die Spalte als Knopf wählen (auch mit der
  Tastatur und auf dem Handy).
- **Zurück von Check nach Plan:** fragt, was nicht gewirkt hat. Die Karte geht in die nächste
  Runde und zeigt „Runde 2“.
- **Fertig:** in *Act* auf die Karte klicken, **✓ Fertig**. Der Vorgang wird geschlossen; die Karte
  bleibt 14 Tage sichtbar.
- **Ablehnen:** nur bei Vorschlägen und nur mit Begründung.
- **Ändern:** Titel, Kategorie, Priorität, Termin, Maschine / Objekt, Verantwortliche und Wiedervorlage in
  den Details der Karte.
- **Von der Tafel nehmen:** Der Vorgang bleibt, nur die Karte verschwindet.

Einen **vorhandenen Vorgang** legen Sie auf seiner eigenen Seite auf eine Tafel. Von selbst kommt
nichts auf eine Tafel. Ein Vorgang, der einem Prozess folgt, lässt sich nicht verschieben: Dort
bestimmt der Prozess den Ablauf.

## Im Chat

Der Assistent **Vorgänge** liest Ihre Tafeln: „Was hängt bei uns in Check?“ oder „Was ist auf der Tafel überfällig?“.
Er sieht dieselben Karten wie Sie auf der Seite.

**Verschieben:** „Schieb die Ölspur nach Do.“ Der Chat zeigt eine Karte mit Titel, alter und neuer Spalte; erst nach
**Ausführen** bewegt er sie, unter Ihrem Namen. Alle offenen Tafeln zeigen es sofort. Zurück von Check nach Plan fragt
er, was nicht gewirkt hat. Hat jemand die Karte inzwischen bewegt, passiert nichts.

Neue Karten und *Ablehnen* gehen nur auf der Tafel, ebenso das Freigeben für den
[Bildschirm in der Halle](bildschirm.md).

Den Assistenten legt der Administrator im Portal unter **Assistenten** aus der Vorlage *Offene Vorgänge* an. Damit er
verschieben kann, muss dort *Karten auf Tafeln verschieben* angehakt sein.

## Die Teamrunde

Der Assistent **Teamrunde** führt ein Team Karte für Karte durch seine Tafel. Die Tafel hängt an der Wand, eine Person hat
den Chat offen und tippt für alle.

1. „Teamrunde“ schreiben. Der Assistent sagt, was seit der letzten abgeschlossenen Runde fertig, neu und
   bewegt wurde; gab es noch keine, in den letzten sieben Tagen.
2. Er nennt die Karten einzeln, höchstens zwölf: überfällige zuerst, dann solche, die zu lange liegen, aus Check
   zurückkamen oder in Check stehen, dann neue Vorschläge und Karten ohne Verantwortliche. Dazu sagt er, warum sie dran sind.
3. Antworten Sie, wie Sie es sagen würden: „Lars macht das bis Freitag“, „Hat gewirkt“, „Weiter“ oder „Überspringen“.
   Jede Änderung zeigt der Chat zum Bestätigen; erst nach **Ausführen** steht sie auf der Tafel.
4. Am Ende sagt er, was geändert wurde und was offen blieb.
5. „Runde abschließen“ schreiben, auf Wunsch mit einer kurzen Notiz (höchstens 80 Zeichen), und bestätigen. Er nennt, was
   vereinbart ist. Unter der Tafel steht es danach als **Letzte Teamrunde**; ein Klick klappt die Liste auf.

Gut zu wissen:

- Im Verlauf steht die Person, deren Chat offen ist, nicht, wer es gesagt hat. Wer dabei war, wird nicht festgehalten.
- Von einer abgeschlossenen Runde bleiben ein Jahr lang Beginn, Ende, die Notiz und wer sie abgeschlossen hat.
- Die Liste der Vereinbarungen kommt aus dem Verlauf der Vorgänge, nicht vom Modell. Sie enthält auch, was während der Runde
  auf der Tafel selbst geändert wurde, und zeigt je Karte das Ergebnis.
- Schließt niemand ab, geht nichts verloren: Die Änderungen stehen in den Vorgängen. Abschließen geht bis zwölf Stunden nach dem Beginn.
- Verantwortlich kann nur werden, wer den Bereich bearbeitet. Passen mehrere Namen, fragt der Assistent nach.
- **Fertig** geht wie auf der Tafel nur in *Act*.
- Einen Termin oder Verantwortliche ganz entfernen und die Wiedervorlage setzen Sie auf der Tafel.

Der Administrator legt den Assistenten im Portal unter **Assistenten** aus der Vorlage *Moderator der Teamrunde* an und hakt
einzeln an, was er darf. Nehmen Sie ein schnelles Modell: Das Team wartet auf jede Antwort.

## Eine Tafel einrichten

Für Mandanten-Administratoren.

1. Zuerst den [Bereich](bereiche-einrichten.md) des Teams mit seinen Zuständigen anlegen. Wer den
   Bereich bearbeitet, bearbeitet auch die Karten.
2. Reiter **Tafeln**, Titel, Bereich und Team oder Ort eintragen, anlegen.
3. **Einrichten:** Ansicht, Kartengröße, welche Angaben auf der Karte, in den Details oder gar nicht
   stehen, Kategorien mit Farbe und Zeichen, und ab wie vielen Tagen eine Karte in ihrer Spalte
   warnt. Die Vorschau zeigt das Ergebnis sofort.

Eine Tafel lässt sich nur löschen, wenn keine offenen Karten mehr darauf liegen.
