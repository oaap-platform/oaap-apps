# Urheber und Freigabe (Betreiber)

Ein **Urheber** bietet Einträge an, zum Beispiel BDT oder ein Partner. Jeder
Eintrag gehört genau einem Urheber, und seine Kennung beginnt mit dessen
Kennung (`bdt-lagerverwaltung`).

## Eine KI für einen Urheber pflegen lassen

1. Verwaltung → **Urheber** → **Neuer Urheber**: Kennung und Name eintragen.
2. Im Portal einen **Maschinenbenutzer** nur für diese KI anlegen, Rolle
   `user`, und unter **Zugänge** einen Schlüssel für diese Marktplatz-Instanz
   ausstellen.
3. Beim Urheber unter **Wer pflegt** den Benutzernamen eintragen, genau so, wie
   er im Portal steht.
4. Unter **Rechte** festlegen, was die KI darf.

Ein Benutzer gehört zu genau einem Urheber. Geben Sie einer KI nie die Rolle
`admin`: Damit dürfte sie alles, auch freigeben.

## Rechte

| Haken | aus (Vorgabe) | an |
| --- | --- | --- |
| Darf selbst veröffentlichen | Jede Fassung und jede Änderung am Profil wartet auf Sie | gilt sofort, wenn die Qualitätsprüfung nichts findet |
| Mindestens ein Bild verlangen | ein fehlendes Bild ist nur ein Hinweis | ohne Bild wartet die Fassung auf Sie |
| Darf neue Kategorien anlegen | nimmt nur vorhandene | legt fehlende an |

Dazu kommt der **Speicher** für Bilder und Dateien, Vorgabe 2048 MB.

## Die Qualitätsprüfung

Sie prüft bei jeder Fassung, was sich ohne Urteil prüfen lässt: Fehlt in einer
Sprache Titel, Kurzbeschreibung oder Beschreibung? Fehlt die Kategorie? Nennt
ein Text ein Bild, das es im Eintrag nicht gibt? Eine Fassung mit Befund wartet
auf Sie, auch wenn der Urheber selbst veröffentlichen darf. Die KI liest die
Befunde und kann nachbessern. Ob der Inhalt stimmt, prüft sie nicht. Dafür gibt
es [Fehler melden](fehler-melden.md).

## Freigeben

Die Zahl am Reiter **Freigaben** nennt, was wartet. Dieselbe Liste steht auf der
ersten Seite der Verwaltung und beim Urheber.

- **Mehrere auf einmal:** ankreuzen, dann **Ausgewählte freigeben und
  veröffentlichen**. Angekreuzt ist, was ohne Befund ist.
- **Einzeln:** den Eintrag öffnen, Reiter **Wartet auf Freigabe**. Sie sehen alle
  Sprachen, Bilder und Dateien; was von der heutigen Fassung abweicht, trägt die
  Marke „geändert“. Ablehnen verlangt eine Begründung, die KI liest sie.

Erlauben Sie das Veröffentlichen erst später, gilt es nicht rückwirkend: Was schon
wartet, geben Sie frei, oder die KI veröffentlicht es noch einmal.

Einträge geben nur Sie frei, keine Prüf-KI. Der Schalter
`MARKET_REVIEW` gilt für Pakete und Dateien, nicht für Einträge.

Eine Änderung am Profil steht beim Urheber selbst, zum Übernehmen oder
Verwerfen.

## Selbst berichtigen

Am Eintrag im Reiter **Bearbeiten** ändern Sie Texte, Schlagworte und Kategorien.
Sie arbeiten am selben Entwurf wie die KI. Bilder und Dateien pflegt der Urheber.

## Zurückziehen

Unter **Assets** den Eintrag öffnen, Reiter **Fassungen**. Danach gilt die
nächstältere freigegebene Fassung, sonst ist der Eintrag weg.

## Ideen von Angemeldeten

**Einstellungen → Ideen von Angemeldeten** erlaubt jeder angemeldeten Person,
selbst Ideen einzustellen ([so geht es](idee-einstellen.md)): sofort sichtbar oder
erst nach Ihrer Freigabe. Vorgabe ist *nein*.

- Mit der ersten Idee entsteht ein Urheber mit dem Namen der Person. Er hat 200 MB
  Speicher; mehr geben Sie ihm am Urheber.
- Solche Ideen sehen nur Angemeldete, auch die öffentliche Lese-API nennt sie nicht.
  Im Reiter **Zugang** können Sie das für eine Idee ändern.
- Der Marktplatz merkt sich dafür Anmelde- und Anzeigenamen derer, die ihn öffnen,
  und zeigt sie allen, die Ideen einstellen dürfen.
- Schalten Sie es wieder ab, bleiben die Ideen stehen. Ihre Autoren können sie noch
  zurückziehen, aber nichts Neues veröffentlichen.

## Kommentare und Stimmen

**Einstellungen → Kommentare und Stimmen an Einträgen.** Vorgabe ist *aus*. Dann
können Angemeldete jeden Eintrag, den sie sehen, [kommentieren und bewerten](kommentieren.md).

- **Verbergen** nimmt einen Kommentar von der Seite. Wer ihn schrieb, sieht ihn
  weiter, mit dem Vermerk, dass Sie ihn verborgen haben. Wieder zeigen können nur Sie.
- **Löschen** entfernt ihn endgültig, zum Beispiel wenn jemand die Löschung seiner
  Daten verlangt.
- Autoren verbergen Kommentare an ihren eigenen Einträgen. Sie sehen auch diese und
  können sie wieder zeigen.
- **Stimmen haben keine Namen**, auch für Sie nicht.
- Schalten Sie es ab, bleibt alles gespeichert, wird aber nicht mehr gezeigt.

## Seiten ohne Anmeldung abschalten

**Einstellungen → Seiten ohne Anmeldung zeigen.** Ohne den Haken führt jede
Seite zur Anmeldung. Die öffentliche Lese-API, ihre Bilder und Dateien bleiben
erreichbar. Soll ein einzelner Eintrag gar nicht öffentlich sein, stellen Sie
im Reiter **Zugang** die Sichtbarkeit um.
