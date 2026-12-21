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

## Antworten

Öffnen Sie die Konversation, schreiben Sie unter **Antwort** und wählen Sie
**Senden**. Gesendet wird genau dieser Text an den Absender, im selben Faden; eine
Kopie kommt in den Ordner „Gesendet“, und der Vorgang bekommt einen Eintrag.
**Entwurf speichern** hält den Text fest, ohne zu senden.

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
4. Einstellungen unter **Postfach** prüfen; ändern mit `oaap app config set`.
