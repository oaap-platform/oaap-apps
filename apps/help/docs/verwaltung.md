# Die Hilfe verwalten

Für Administratoren: der Reiter **Verwaltung**.

## Quellen

Die Tabelle zeigt, woher die Hilfe ihre Dokumente hat, wer sie sieht und wann zuletzt
abgerufen wurde. Ein Klick auf den Namen öffnet die Einstellungen der Quelle.

| Quelle | Was |
| --- | --- |
| Plattform-Doku | ein Archiv über die Destination `docs-origin`; alle paar Stunden neu geholt |
| Apps | die Hilfe der installierten Apps, von der Plattform hereingereicht |
| Git | beliebige Repositories mit Markdown-Seiten, bis zu 20 |
| Eigene Notizen | Texte, die Sie hier ablegen |

**Jetzt holen** ruft Plattform-Doku und Git-Quellen sofort ab, statt auf den nächsten Abruf
zu warten. Scheitert ein Abruf, antwortet der alte Stand weiter, und der Grund steht an der
Quelle.

Fehlt die Destination, sagt die Hilfe das oben auf der Startseite – Administratoren mit
dem Weg zur Abhilfe. Ist die Plattform-Doku ausgeschaltet, braucht die Hilfe diese Destination
nicht.

## Wer eine Quelle sieht

Jede Quelle hat zwei Schalter:

| | Rollenfilter an | Rollenfilter aus |
| --- | --- | --- |
| **Nur angemeldet** | jede Person sieht, was für ihre Rollen bestimmt ist (Standard) | alle Angemeldeten sehen alles |
| **Öffentlich** | ohne Anmeldung nur Seiten, die `public` als Leserkreis nennen | jeder sieht alles, ohne Anmeldung |

Öffentlich heißt: unter `/public/`, und nur, wenn der Hauptschalter `HELP_PUBLIC` an ist.
Bevor Dokumente öffentlich werden, zeigt die Hilfe ihre Titel und fragt noch einmal. Seiten,
die später dazukommen und dieselben Bedingungen erfüllen, werden ohne weitere Frage
öffentlich.

## Ein Git-Repository als Quelle

1. Im Portal unter *Destinationen* eine Destination mit der Adresse des Repositorys anlegen,
   zum Beispiel `https://git.example.org/team/handbuch`. Für ein privates Repository das
   Lese-Token dort als Anmeldung eintragen; die Hilfe sieht es nie.
2. Auf der Seite der Hilfe im Portal, Reiter *Netz & Adressen*, die Destination zuordnen.
3. In der Hilfe unter *Verwaltung* „Git-Repository als Quelle anlegen“ wählen, Kennung, Name,
   Pfad des Archivs und Ordner eintragen, *Speichern*.

Der Pfad des Archivs ist bei Forgejo `/archive/main.tar.gz`. Bei GitHub muss die Destination auf
`https://codeload.github.com/<besitzer>/<repository>` zeigen, mit dem Pfad
`/tar.gz/refs/heads/main`. Die Hilfe folgt keiner Weiterleitung.

Geändert werden die Seiten nur im Repository. Für wen eine Seite ist, steht in ihrem Kopf
(`audience: [user]`); schweigt sie, gilt, was Sie an der Quelle ankreuzen. Eine Datei
`help.yaml` im Ordner kann Titel, Farbe und Dokumenttypen mitbringen, aber nie bestimmen, wer
die Quelle sieht:

```yaml
docs:
  - title: "Produkthandbuch"
    color: "#2b5f8a"
    kinds:
      faq.md: faq
      betrieb/: admin-guide
```

## Bilder

Bilder aus derselben Quelle erscheinen im Text: PNG, JPEG, WebP und SVG bis 5 MB. Ein Bild sieht
nur, wer eine Seite sehen darf, in der es vorkommt. Bilder von fremden Adressen lädt die Hilfe
nicht, dort steht ein Link.

## Fußzeile

Bis zu acht Links stehen auf jeder Seite, auch ohne Anmeldung. Tragen Sie bei einer öffentlichen
Hilfe Impressum und Datenschutz Ihrer Webseite ein; fehlt einer davon, erinnert die Verwaltung
daran. Ein Ziel ist eine `https`-Adresse oder ein Dokument der Hilfe als `quelle:id`, zum
Beispiel `local:kontakt`.

## Eigene Notizen

1. Einen Dateinamen eingeben, zum Beispiel `notizen/backup.md`.
2. Den Text in Markdown schreiben, *Speichern*.

Trägt eine Notiz im Kopf dieselbe `id` wie ein Text der Plattform, überdeckt sie ihn auf
Ihrem Server. Das Original bleibt lesbar und ist als „überdeckt“ markiert. *entfernen*
löscht die Notiz wieder.

## Einstellungen

| Einstellung | Bedeutung |
| --- | --- |
| `HELP_TITLE` | Name der Hilfe in Kopfzeile und Startseite (Standard „Hilfe“) |
| `HELP_LAYOUT` | `kacheln` oder `nüchtern` (Liste) |
| `HELP_OAAP_DOCS` | Plattform-Doku einbeziehen (`on`/`off`), bis Sie die Quelle in der Verwaltung speichern |
| `HELP_REQUESTS` | Assistenten dürfen fehlende Anleitungen anfragen (`on`/`off`) |
| `HELP_PUBLIC` | Hauptschalter für `/public/` ohne Anmeldung. Von selbst steht dort nur die Plattform-Doku; alles andere stellen Sie je Quelle öffentlich |

## Anfragen nach Anleitungen

Mit `HELP_REQUESTS=on` kann ein Assistent melden, dass eine Anleitung fehlt. Gleiche Anfragen
werden zu Stimmen gezählt, gespeichert ohne Adresse und ohne Person. Die Verwaltung zeigt,
wie viele offen sind.
