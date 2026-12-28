# Konversationen

**Konversationen** holt die Mails eines Postfachs Ihres Betriebs ab und macht aus
jeder neuen Mail einen **Vorgang** im Eingang „Posteingang“ der App Vorgänge. So
liegt die Arbeit dort, wo Sie auch alles andere klären.

## Wer hier arbeitet

Die Konversation gehört zu einem Vorgang, und der entscheidet: Wer ihn in der App Vorgänge
**sehen** darf, liest hier mit. Wer ihn **bearbeitet**, antwortet hier auch.

| Wer | darf |
|---|---|
| Zuständige des Bereichs „Posteingang“ | alles an seinen Konversationen: lesen, umsortieren, Entwürfe senden, Rückfragen beantworten, nachprüfen, schließen; dazu die Auswertung |
| wem ein Vorgang zugewiesen ist | diese Konversation lesen und beantworten, nicht umsortieren oder schließen |
| wer den Vorgang nur sieht (befragt, Leserecht) | lesen |
| Administration des Mandanten | alles, auch die Seite **Postfach** und Konversationen, deren Vorgang noch fehlt |

Zuständige trägt die Administration in der App Vorgänge unter **Bereiche** ein; es gilt
sofort. Die Person muss die App Vorgänge vorher einmal geöffnet haben.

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
   dort nur, wenn das eingeschaltet ist, und erst nach einer Sicherung (siehe unten).

Schreibt jemand von einer unbekannten Adresse und nennt im Betreff eine Vorgangsnummer, landet die
Mail nicht in diesem Vorgang, sondern in einem eigenen. Darin steht ein Hinweis auf die genannte Nummer.

Lässt sich eine Mail nicht lesen, weil sie beschädigt oder absichtlich überladen ist, bleibt sie
im Posteingang des Mailservers liegen, und die App macht mit der nächsten weiter. Die
Administration sieht solche Mails auf der Seite **Postfach** unter „Nicht verarbeitete Mails“.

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
Ein Doppelklick sendet nur einmal. Hat inzwischen jemand anderes geantwortet, wird Ihr Text
nicht gesendet, sondern bleibt als Entwurf liegen: prüfen Sie ihn und senden Sie noch einmal.
**Entwurf speichern** hält den Text fest, ohne zu senden. **Senden und Vorgang
schließen** beendet den Vorgang danach; das geht, sobald kein Bereich mehr daran arbeitet.
Schreibt der Absender später noch einmal, ist der Vorgang wieder offen.

Der Entwurf aus den Bereichen besteht aus festen Sätzen (Anrede, Dank, Grußformel) und den
Texten der Bereiche **im Wortlaut**; kein KI-Modell formuliert daran mit. Lesen Sie ihn vor
dem Senden und glätten Sie, was für den Absender zu knapp ist. Haben mehrere Bereiche
geantwortet, steht vor jedem Text die Kategorie. Steht eine interne Vorgangsnummer im Text,
warnt ein Hinweis. Ihren eigenen Entwurf überschreibt die App nie; mit **Entwurf neu
erstellen** verwerfen Sie ihn und bekommen wieder den aus den Bereichen.

Ohne einen Menschen geht nichts hinaus, solange die Administration nichts anderes
einstellt. Einschalten lässt sich eine kurze
Eingangsbestätigung mit der Vorgangsnummer. Sie geht nie auf automatische Mails
(Abwesenheitsnotizen, Newsletter, Zustellberichte), nie an die eigenen Adressen und
höchstens einmal je Absender und Tag.

## Zwischenstand

Ein Absender soll nicht länger als zugesagt warten, ohne etwas zu hören (Vorgabe: drei
Werktage, Montag bis Freitag, ohne Feiertage). Ist die Zeit um und arbeiten die Bereiche
noch, liegt hier ein Entwurf **Zwischenstand**: ein fester Text ohne Termin. Senden Sie ihn,
beginnt die Zeit neu; der Vorgang bleibt offen. Kommt vorher das Ergebnis, ersetzt es den
Zwischenstand. Wartet die App auf eine Antwort des Absenders, läuft keine Zeit.

## Automatisch senden

Die Administration kann einstellen, dass die Entwürfe der App ohne einen Menschen
hinausgehen: Rückfragen, Zwischenstände und Antworten. Nach der Antwort ist der Vorgang
geschlossen. Der Text eines Bereichs geht dann **ohne zweiten Leser** an den Absender.

Ein Entwurf bleibt trotzdem für einen Menschen liegen, wenn er einen Hinweis hat (etwa eine
interne Vorgangsnummer), wenn heute in diesem Vorgang schon eine Mail automatisch hinausging,
wenn der Absender eine eigene Adresse ist oder wenn das Senden fehlschlug. Der Grund steht
beim Entwurf.

**Nachprüfung.** Die ersten zehn automatischen Mails prüft immer ein Mensch nach, danach eine
Stichprobe (Vorgabe: 20 von 100). Sie stehen unter **Nachprüfung**. Mit **Beanstanden**
schreiben Sie, was falsch war; das wird ein Eintrag im Vorgang und **hält das automatische
Senden an**. Unter **Postfach** schalten Sie es wieder ein.

## Übersicht

Über der Liste filtern Sie nach dem Stand: wer ist dran, und wo ist die Zusage
überschritten? „Automatische Mail auf unsere Antwort“ heißt: Ihre Antwort kam vielleicht
nicht an (unzustellbar) oder der Absender ist abwesend. **Auswertung** zeigt die Mails je Tag, wie viel Regeln, Agent und Menschen
einsortiert haben, wie oft der Agent berichtigt wurde und wie lange die erste Antwort dauert.

## Auf dem Mailserver löschen

Steht `KONV_AFTER` auf `delete`, löscht die App eine Mail im Archiv des Postfachs, sobald
eine Sicherung der Plattform sie enthält. Bis dahin bleibt sie liegen; in der App bleibt sie
immer. Gelöscht wird nur, was Byte für Byte die gesicherte Mail ist, und nur, was seit dem
Einschalten abgeholt wurde. Unter **Postfach** stehen der Füllstand, bis wann die App
gesichert ist und warum etwas liegen blieb. Fehlt eine Sicherung, sagt die Seite das.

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
   (sonst landen die Vorgänge im Standardeingang – die Seite **Postfach** sagt es) und die
   Zuständigen eintragen. Der Zugang für sie braucht Vorgänge ab 0.37.0.
4. Für den Agenten die Destination `ki` (ein KI-Gateway) binden: `--as ki`. Ohne
   sie wartet jede Mail, die keine Regel nimmt, auf einen Menschen.
5. Kategorien und Regeln als JSON in `KONV_CATEGORIES` und `KONV_RULES`, die
   Schwelle in `KONV_THRESHOLD`.
6. Zu jeder Kategorie den Bereich (`queue`) nennen und ihn in der App Vorgänge anlegen;
   mit `fields` die Angaben, die der Agent für ihn aus der Mail lesen soll, etwa
   `["Artikel", "Menge"]`. Die App Vorgänge braucht 0.36.0.
7. Zugesagte Antwort in `KONV_PROMISE_DAYS` (0: keine). Automatisch senden:
   `KONV_ANSWER=automatisch`, Stichprobe in `KONV_REVIEW`. Das ist erst sinnvoll, wenn
   die Bereiche ganze Sätze schreiben, die so an den Absender gehen können.
8. Löschen nach einer Sicherung: `KONV_AFTER=delete`, ab Plattform 0.1.537. Test-Instanzen
   lässt die Sicherung des Knotens meist aus, dort würde nie gelöscht.
9. Einstellungen unter **Postfach** prüfen; ändern mit `oaap app config set`.
