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
| Darf selbst veröffentlichen | Jede Fassung und jede Änderung am Profil wartet auf Sie | gilt sofort |
| Darf neue Kategorien anlegen | nimmt nur vorhandene | legt fehlende an |

## Freigeben

Wartende Fassungen stehen unter **Prüfungen**. Sie sehen alle Sprachen, Bilder
und Dateien; was von der heutigen Fassung abweicht, trägt die Marke
„geändert“. Bei einer Ablehnung liest die KI Ihre Begründung und kann
nachbessern. Einträge geben nur Sie frei, keine Prüf-KI. Der Schalter
`MARKET_REVIEW` gilt für Pakete und Dateien, nicht für Einträge.

Eine Änderung am Profil steht beim Urheber selbst, zum Übernehmen oder
Verwerfen.

## Zurückziehen

Unter **Assets** den Eintrag öffnen, Reiter **Fassungen**. Danach gilt die
nächstältere freigegebene Fassung, sonst ist der Eintrag weg.

## Seiten ohne Anmeldung abschalten

**Einstellungen → Seiten ohne Anmeldung zeigen.** Ohne den Haken führt jede
Seite zur Anmeldung. Die öffentliche Lese-API, ihre Bilder und Dateien bleiben
erreichbar. Soll ein einzelner Eintrag gar nicht öffentlich sein, stellen Sie
im Reiter **Zugang** die Sichtbarkeit um.
