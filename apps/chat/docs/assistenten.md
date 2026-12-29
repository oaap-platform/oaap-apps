# Assistenten wählen und pflegen

Ein Assistent ist eine Beschreibung: welches Modell er nimmt, welche
Werkzeuge er bekommt (eine *Sicht* des MCP-Gateways) und welche
Anweisungen er hat. Ein Assistent ohne Sicht spricht nur, ohne Werkzeuge.

## Wer welchen Assistenten sieht

| Sichtbarkeit | Wer sieht ihn | Wer pflegt ihn |
|---|---|---|
| **privat** | nur Du | Du |
| **Team** | wer im Team „Assistenten des Teams benutzen“ hat | wer „Assistenten des Teams pflegen“ hat |
| **Mandant** | alle im Mandanten | die Verwaltung des Mandanten |

Die Rechte für Teams vergibt die Verwaltung in **Rollen & Rechte**. Wird ein
Recht entzogen, läuft schon die nächste Antwort nicht mehr.

## Einen Assistenten anlegen

1. **Assistenten** unten in der Leiste öffnen.
2. **Neuer Assistent** (nur am großen Bildschirm).
3. Name, Anweisungen, **Modell** aus der Liste wählen. Für Werkzeuge im
   Feld **Sicht** tippen – der Chat schlägt die Sichten vor, die Du von hier
   aus öffnen kannst.
4. Speichern. Danach steht auf der Karte **Neues Gespräch**.

**Einrichtung prüfen** (Menü ⋯ oder `/pruefen`) geht Schritt für Schritt
durch, was der Assistent braucht, und nennt beim ersten fehlenden Teil den
nächsten Schritt.

## Werkzeuge noch nicht eingerichtet

Zeigt eine Karte „2 Werkzeuge noch nicht eingerichtet – einrichten“,
braucht ein Werkzeug Deinen eigenen Zugang. Der Link führt zu **Meine
Werkzeuge** im MCP-Gateway; dort richtest Du ihn einmal ein.

## Auswertung

Wer einen Assistenten pflegt, sieht auf seiner Karte **Auswertung**: je
Revision, wie oft er benutzt wurde, Fehler, die Verteilung der Sterne und
die Meldungen „Nicht zufrieden“. „Revisionen vergleichen“ zeigt, ob eine
Änderung besser geworden ist.

## Bilder und Fotos erlauben

Die Haken **Bilder hinzufügen** und **Fotos aufnehmen** erlauben Bilder in
einer Nachricht. Dafür braucht der Assistent ein Modell, das Bilder versteht;
in der Auswahl steht das beim Modell dabei. Passt es nicht, sagt das Formular
es, und die Knöpfe bleiben gesperrt. Was die Person damit tun kann, steht unter
[Codes, Bilder, Fotos und Dokumente](eingaben.md).

## Dokumente erlauben

Der Haken **Dokumente hinzufügen** erlaubt PDF, Text, Markdown, CSV und JSON.
Das geht mit jedem Modell. Wie viel Text hineinpasst, hängt von ihm ab; der Chat
kennt die Grenze, wenn im KI-Gateway beim Modell der Kontext eingetragen ist.
Für ganze Handbücher eignen sich die Ablagen eines Arbeitsraums besser.

## Codes scannen erlauben

Der Haken **Codes scannen** im Formular des Assistenten gibt allen, die ihn
benutzen, das Symbol neben der Eingabezeile. Ohne Haken fehlt es. Mehr unter
[Codes, Bilder, Fotos und Dokumente](eingaben.md).

## Einen Ort verlangen

Ein Assistent kann erst nach einem Scan sprechen, etwa an einem Arbeitsplatz oder einer Maschine. Trage im Formular die Kennung der Kartenart ein
und setze den Haken „Ohne Scan beginnt kein Gespräch“. Kartenarten, Karten und Etiketten pflegst du unter „Assistenten“, ⋯, „Kontextkarten“.
Gibt eine App eine Datei mit Karten mit, liest **Datei einlesen …** Kartenart und Karten in einem Zug ein.

Unter „Werte des Ortes in Werkzeugen“ legst du fest, welches Feld der Chat selbst ausfüllt, je Zeile eines:

`create_case asset = arbeitsplatz`

Links stehen das Werkzeug und sein Feld, rechts der Schlüssel der Karte. Die KI kann dann keinen anderen Ort eintragen, und Kacheln fragen nicht
danach. Fehlt das Feld oder der Wert, bietet der Chat das Werkzeug dort nicht an; „Einrichtung prüfen“ sagt, was fehlt.

Das macht Aufrufe richtig, ist aber keine Sperre. Was eine Person darf, regeln die App und die Sicht im MCP-Gateway.

## Eine Tafel an der Maschine

Hat ein Assistent eine **Tafel**, zeigt [QR-Code erkennen](ansehen.md) Werte neben dem Etikett, ohne die KI zu fragen. Die Tafel kommt mit
der Einrichtung einer App (Feld `board`: ein lesendes Werkzeug, bis acht Felder seiner Antwort, Abstand der Abfragen). Ein Formular dafür gibt es
noch nicht; beim Ändern des Assistenten bleibt sie erhalten. Das Werkzeug muss im MCP-Gateway als **lesend** eingestuft sein, sonst zeigt die Tafel
nichts. „Einrichtung prüfen“ sagt, was fehlt.

## Etiketten drucken

Unter „Kontextkarten“ gibt es zwei Größen mit demselben Code:

- **Etiketten drucken**: viele auf ein Blatt, lesbar aus etwa 50 cm.
- **Große Etiketten drucken**: zwei je A4-Blatt, der Code 80 mm breit, dazu Symbol, Nummer und Farbe der Karte. Lesbar aus rund zwei Metern.

Für den Boden, viele Etiketten auf einmal oder eigene Bilder nimm die App **Assets**: **Adressen kopieren** und dort unter **Einlesen** einfügen.

Symbol und Farbe wählst du an der Karte. Drucke mit 100 %, ohne „An Seite anpassen“.

## Ein Bedienfeld pflegen

Wer einen Assistenten pflegt, gibt ihm im Menü ⋯ seiner Karte unter
**Bedienfeld …** Kacheln (nur am großen Bildschirm):

1. **+ Gruppe**, dann **+ Kachel**. Werkzeug wählen und beschriften. Es
   passen 60 Kacheln in 12 Gruppen. Selten Gebrauchtes legst du in eine
   Gruppe mit dem Haken **Anfangs eingeklappt**.
2. Je Feld entscheiden: **fragen**, **vorbelegen** oder **fest**. Sind alle
   Felder fest, wird die Kachel ein Knopf, sonst ein Formular. Das steht
   gleich neben der Kachel.
3. Freiwillig: Bei einem Feld mit Text oder Zahl statt **keine Auswahlliste**
   ein Werkzeug wählen, das eine Liste liefert. **Wert aus dem Feld** nennt
   das Feld der Liste, das eingesetzt wird, **Beschriftung** den Text dazu,
   zum Beispiel `{auftrag} · {material}`. **Angaben für das Werkzeug**
   schränken die Liste ein, zum Beispiel `{"status": "offen"}`.
   **Auswahl prüfen** zeigt die ersten Einträge; passt ein Name nicht, steht
   da, welche es gibt. Es gehen nur Werkzeuge, die nichts ändern.
4. Freiwillig: **Dieselbe Aktion als Satz**. In geschweiften Klammern
   steht der Name eines Felds, zum Beispiel `{auftrag}`.
5. **Speichern**. Das gibt eine neue Fassung des Assistenten.

Der Haken **Zusätzlich alle übrigen Werkzeuge der Sicht als Kacheln
anbieten** zeigt sie in der Gruppe „Alle Werkzeuge“. Feste Werte können
alle lesen, die den Assistenten benutzen: Trage dort keine Geheimnisse ein.

## Export und Import

Assistenten lassen sich als Datei exportieren und wieder importieren. Ein
Import gilt ganz oder gar nicht.

## Einen Link zu einem Assistenten bauen

Häng an die Adresse des Chats `?assistent=` und seine Kennung an, zum
Beispiel `https://<adresse-des-chats>/?assistent=halle`. Wer den Link
öffnet, bekommt ein neues Gespräch mit diesem Assistenten. Gesendet wird
dabei nichts. Wer den Assistenten nicht sehen darf, sieht einen Hinweis und
wählt selbst.
