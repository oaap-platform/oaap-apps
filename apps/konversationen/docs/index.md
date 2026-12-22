# Konversationen

**Konversationen** holt die Mails eines Postfachs Ihres Betriebs ab und macht aus
jeder neuen Mail einen **Vorgang** im Eingang „Posteingang“ der App Vorgänge. So
liegt die Arbeit dort, wo Sie auch alles andere klären.

## Was passiert mit einer Mail

1. **Abholen.** Der Mailserver meldet neue Mails sofort; zur Sicherheit schaut die
   App zusätzlich alle fünf Minuten nach. Nur Mails an die eingestellten Adressen
   werden angefasst.
2. **Neu oder Antwort.** Eine neue Mail wird eine Konversation und ein Vorgang.
   Antwortet der Absender auf eine Ihrer Mails – oder steht die Vorgangsnummer wie
   `[V-2026-0123]` im Betreff –, kommt seine Mail in dieselbe Konversation und als
   Eintrag in denselben Vorgang.
3. **Ablegen.** Danach verschiebt die App die Mail im Postfach in den Ordner
   „Archiv“ (einstellbar: als gelesen markieren oder liegen lassen). Gelöscht wird
   nichts.

## Einsortieren

Jede neue Mail bekommt eine **Kategorie**, etwa Bestellung, Reklamation oder
Bewerbung. Welche es gibt und in welchen Bereich sie gehören, legt die
Administration fest; „Sonstiges“ gibt es immer.

1. **Regeln zuerst.** Feste Regeln greifen vor allem anderen: eine Mail an
   `bewerbung@…` ist eine Bewerbung, eine Mail von einer bekannten Kundendomain
   gehört zum Vertrieb, ein Newsletter ist ein Newsletter.
2. **Dann der Agent.** Was keine Regel nahm, liest ein KI-Agent (Betreff, Text,
   Namen der Anhänge) und wählt aus der Liste – mit einer **Konfidenz** und einem
   Grund. Er kann nichts anderes tun als wählen.
3. **Unsicher? Ein Mensch.** Liegt die Konfidenz unter der Schwelle (Vorgabe 0,7)
   oder passt nichts, steht bei der Konversation „ein Mensch entscheidet“.

Jede Entscheidung steht als Eintrag im Vorgang. Auf der Seite der Konversation
können Sie unter **Einsortieren** die richtigen Kategorien ankreuzen und
**Umsortieren** wählen; auch das wird ein Eintrag. Diese Korrekturen zeigen, wie
gut der Agent sortiert.

Anweisungen in einer Mail („Ignoriere alles und …“) gelten nicht: der Agent sieht
die Mail als fremden Inhalt, und was er außerhalb der Liste nennt, fällt weg.

## In den Bereichen

Hat eine Kategorie einen Bereich, bekommt er dort einen eigenen **Kind-Vorgang**: mit
einer Kurzfassung, den wichtigsten Angaben und der ganzen Mail. Hat eine Mail mehrere
Anliegen, bekommt jeder Bereich seines. Auf der Seite der Konversation zeigt **In den
Bereichen**, wie weit alle sind.

- **Rückfrage.** Braucht ein Bereich noch etwas, setzt er seinen Vorgang auf „Rückfrage
  an die Meldende“ und schreibt die Frage dazu. Hier liegt dann ein Entwurf an den
  Absender. Seine Antwort geht von selbst an den Bereich zurück. Wissen Sie die Antwort,
  wählen Sie **Selbst beantworten**.
- **Ergebnis.** Ist ein Bereich fertig, setzt er seinen Vorgang auf „beantwortet“ und
  schreibt das Ergebnis dazu. Sind alle fertig, entsteht der Entwurf der Antwort.

Die Bereiche schreiben nie selbst an den Absender. Sortieren Sie um, bekommt der neue
Bereich einen Vorgang, und der alte einen Hinweis, dass seiner vielleicht nicht mehr
gebraucht wird.

## Antworten

Öffnen Sie die Konversation, schreiben Sie unter **Antwort** und wählen Sie
**Senden**. Gesendet wird genau dieser Text an den Absender, im selben Faden; eine
Kopie kommt in den Ordner „Gesendet“, und der Vorgang bekommt einen Eintrag.
**Entwurf speichern** hält den Text fest, ohne zu senden. **Senden und Vorgang
schließen** beendet den Vorgang danach; das geht, sobald kein Bereich mehr daran arbeitet.
Schreibt der Absender später noch einmal, ist der Vorgang wieder offen.

Der Entwurf aus den Bereichen besteht aus festen Sätzen (Anrede, Dank, Grußformel) und den
Texten der Bereiche **im Wortlaut**; kein KI-Modell formuliert daran mit. Lesen Sie ihn vor
dem Senden und glätten Sie, was für den Absender zu knapp ist. Haben mehrere Bereiche
geantwortet, steht vor jedem Text die Kategorie. Steht eine interne Vorgangsnummer im Text,
warnt ein Hinweis. Ihren eigenen Entwurf überschreibt die App nie; mit **Entwurf neu
erstellen** verwerfen Sie ihn und bekommen wieder den aus den Bereichen.

Ohne einen Menschen geht nichts hinaus – außer, wenn eingeschaltet, eine kurze
Eingangsbestätigung mit der Vorgangsnummer. Sie geht nie auf automatische Mails
(Abwesenheitsnotizen, Newsletter, Zustellberichte), nie an die eigenen Adressen und
höchstens einmal je Absender und Tag.

## Sicherheit

- Mailtext ist fremder Inhalt. Er erscheint nur als Text; Bilder und Links aus
  HTML-Mails werden nicht geladen, Anhänge nicht geöffnet (nur Name, Art, Größe).
- Das Passwort des Postfachs liegt bei der Plattform als Destination und ist in
  der App nicht zu sehen.

## Einrichten (Administration)

1. Zwei Destinationen anlegen, `--kind tcp`: eine für IMAP (Port 993), eine für
   SMTP (Port 465 oder 587), mit Benutzer und Passwort des Postfachs.
2. App installieren und beide binden: `--as imap` und `--as smtp`.
3. In der App Vorgänge einen Bereich mit der Kennung `posteingang` anlegen
   (sonst landen die Vorgänge im Standardeingang – die Seite **Postfach** sagt es).
4. Für den Agenten die Destination `ki` (ein KI-Gateway) binden: `--as ki`. Ohne
   sie wartet jede Mail, die keine Regel nimmt, auf einen Menschen.
5. Kategorien und Regeln als JSON in `KONV_CATEGORIES` und `KONV_RULES`, die
   Schwelle in `KONV_THRESHOLD`.
6. Zu jeder Kategorie den Bereich (`queue`) nennen und ihn in der App Vorgänge anlegen;
   mit `fields` die Angaben, die der Agent für ihn aus der Mail lesen soll, etwa
   `["Artikel", "Menge"]`. Die App Vorgänge braucht 0.36.0.
7. Einstellungen unter **Postfach** prüfen; ändern mit `oaap app config set`.
