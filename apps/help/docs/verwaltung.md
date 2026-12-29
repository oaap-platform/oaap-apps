# Die Hilfe verwalten

Für Administratoren: der Reiter **Verwaltung**. Darin wechselt die Leiste oben; **Übersicht** führt zurück.

| Reiter | Was dort steht |
| --- | --- |
| **Quellen** | woher die Dokumente kommen, wer sie sieht, **Jetzt holen** |
| **Aussehen** | Logo und Farbe der öffentlichen Seiten, Fußzeile, Übernahme von der Webseite |
| **Suchmaschinen** | wer die öffentlichen Seiten finden und lesen darf |
| **Anfragen** | ob Anfragen nach Anleitungen an sind und wie viele offen sind |
| **Eigene Notizen** | Texte, die nur auf diesem Server liegen |

## Quellen

Die Tabelle zeigt, woher die Hilfe ihre Dokumente hat, wer sie sieht und wann zuletzt
abgerufen wurde. Ein Klick auf den Namen öffnet die Einstellungen der Quelle.

| Quelle | Was |
| --- | --- |
| Plattform-Doku | ein Archiv über die Destination `docs-origin`; alle paar Stunden neu geholt |
| Apps | die Hilfe der installierten Apps, von der Plattform hereingereicht |
| Git | beliebige Repositories mit Markdown-Seiten, bis zu 20 |
| Geschrieben | Seiten, die Sie als ZIP hochladen oder ein Programm über REST schreibt, bis zu 10 Quellen |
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

## Eine geschriebene Quelle

Für Seiten ohne Repository: In der *Verwaltung* „Geschriebene Quelle anlegen“ wählen, Kennung und
Name eintragen, *Speichern*. Danach gibt es zwei Wege, und beide dürfen nebeneinander benutzt
werden.

**Hochladen:** Auf der Seite der Quelle ein ZIP mit Markdown-Seiten und Bildern wählen, *Prüfen …*.
Die Hilfe zeigt, was dazukommt, sich ändert und wegfällt. Erst *Ja, übernehmen* ersetzt den Inhalt.
Ein Paket wird ganz angenommen oder ganz abgelehnt.

**Über REST:** für eine Pipeline oder ein anderes Programm.

1. Im Portal ein Abo zum Angebot „Hilfeseiten schreiben“ anlegen und den Schlüssel sicher ablegen.
2. In der Hilfe auf der Seite der Quelle den **Namen** dieses Abos eintragen, *Speichern*. Ein Abo
   gehört zu genau einer Quelle. Der Schlüssel selbst wird hier nie eingetragen.
3. Schreiben, zum Beispiel eine Seite oder alles auf einmal:

```sh
curl -X PUT -H "Authorization: Bearer $SCHLUESSEL" -H "Content-Type: text/markdown" \
     --data-binary @start.md https://hilfe.example.org/pflege/v1/pages/start.md
curl -X PUT -H "Authorization: Bearer $SCHLUESSEL" -H "Content-Type: application/zip" \
     --data-binary @doku.zip https://hilfe.example.org/pflege/v1/package?dry=true
```

`dry=true` prüft nur; ohne den Zusatz ersetzt das Paket die Quelle. Nach wenigen Sekunden steht das
Neue in Suche und Seiten.

Ein Schlüssel ändert Seiten, nie die Einstellungen der Quelle. Ist die Quelle öffentlich, sind es
aber auch die Seiten, die er schreibt.

**Stände:** Die letzten zehn bleiben aufbewahrt, *Zurück zu diesem Stand …* holt einen zurück.
Einzelne Seiten desselben Abos innerhalb von zehn Minuten zählen als ein Stand. Wird eine
geschriebene Quelle entfernt, sind auch ihre Stände weg.

Bei einer Git-Quelle darf das eingetragene Abo nur den Abruf anstoßen (`POST /pflege/v1/fetch`),
zum Beispiel als letzter Schritt einer Pipeline.

## Bilder

Bilder aus derselben Quelle erscheinen im Text: PNG, JPEG, WebP und SVG bis 5 MB. Ein Bild sieht
nur, wer eine Seite sehen darf, in der es vorkommt. Bilder von fremden Adressen lädt die Hilfe
nicht, dort steht ein Link.

## Videos

Steht `![Titel](https://www.youtube.com/watch?v=…)` allein in einem Absatz, zeigt die Seite dort eine Fläche
**Video abspielen**. Erst der Klick darauf verbindet den Browser mit YouTube, vorher erfährt YouTube nichts. Beim Abspielen
gelten die Regeln von YouTube (Google): Es erfährt die IP-Adresse und den Rechnernamen der Hilfe, nicht welche Seite
jemand liest. Mitten in einem Satz oder in einer Tabelle steht nur ein Link. Andere Videodienste bettet die Hilfe nicht ein.

Ist Ihre Hilfe öffentlich, nennen Sie YouTube in Ihrer Datenschutzerklärung.

## Fußzeile

Bis zu acht Links stehen auf jeder Seite, auch ohne Anmeldung. Tragen Sie bei einer öffentlichen
Hilfe Impressum und Datenschutz Ihrer Webseite ein; fehlt einer davon, erinnert die Verwaltung
daran. Ein Ziel ist eine `https`-Adresse oder ein Dokument der Hilfe als `quelle:id`, zum
Beispiel `local:kontakt`.

### Von der Webseite übernehmen

Haben Sie Ihre Webseite mit dem Webbaukasten gebaut, müssen Sie nichts abtippen:

1. Im Portal unter **Destinationen** eine mit dem Ziel `app:<Instanz des Webbaukastens>` anlegen und
   dieser Hilfe zuordnen. Bei einer Redaktion mit Ausgaben nehmen Sie die Produktiv-Ausgabe.
2. In der Verwaltung der Hilfe, Reiter **Aussehen**, **Von der Webseite übernehmen …** drücken.
3. Seiten für die Fußzeile ankreuzen, auf Wunsch auch Logo und Hauptfarbe, dann **Übernehmen**.

Übernommen werden Adressen, nie Texte: Ihr Impressum steht weiterhin nur auf der Webseite. Ändert
sich dort eine Adresse, drücken Sie den Knopf noch einmal. Die Hilfe sieht stündlich nach und
markiert Links, die es auf der Webseite nicht mehr gibt.

Den umgekehrten Weg, einen Hilfeartikel auf der Webseite, gehen Sie im Webbaukasten mit dem
Baustein **Hilfeartikel**.

## Aussehen ohne Anmeldung

Die Seiten unter `/public/` können Ihr Logo (PNG, JPEG oder WebP, bis 512 KB) und eine Akzentfarbe
tragen. Ist die Farbe zum Lesen zu hell oder zu dunkel, passt die Hilfe sie an, getrennt für helle
und dunkle Darstellung. Angemeldet sieht die Hilfe aus wie jede App der Plattform.

## Gefunden werden

Hier legen Sie fest, wer die Seiten unter `/public/` finden und lesen darf. Die Wörter sind dieselben wie
im Webbaukasten im Reiter „Sichtbarkeit“.

- **Für Suchmaschinen freigeben:** Von selbst bittet jede öffentliche Seite Suchmaschinen, sie nicht
  aufzunehmen. Mit dem Haken fällt diese Bitte weg, jeder Artikel nennt seine feste Adresse, und
  `/robots.txt` nennt die Liste aller Artikel (`/public/sitemap.xml`). Dafür braucht die Instanz einen
  eigenen Namen mit `https`. Suchtreffer in der Hilfe bleiben gesperrt.
- **KI-Assistenten:** „Ja, gern“ (lesen und lernen), „Nur für Antworten“ oder „Nein“. Das ist eine Bitte in
  `/robots.txt`. Außer bei „Nein“ liegt unter `/llms.txt` eine Karte aller Artikel, sobald
  Suchmaschinen freigegeben sind. Die öffentliche MCP-Tür der Hilfe bleibt in jedem Fall offen.
- **Bestätigungscodes** für die Google Search Console und die Bing Webmaster Tools. Melden Sie dort die
  Adresse mit `/public/` an, bei Google als „URL-Präfix“: Die Startseite davor liegt hinter der Anmeldung.

Was im Portal bei der Instanz steht, geht vor:

| Im Portal | Folge für die Hilfe |
| --- | --- |
| Testinstanz | nie in Suchmaschinen, auch mit dem Haken |
| Reiter „Statistik“, **KI-Abrufer** gesperrt | die Plattform weist sie ab und beantwortet `/robots.txt` selbst, dann ohne die Sitemap |
| Reiter „Statistik“, **Hinweise zur Webseite** | meldet, wenn Google ausbleibt oder Fehler zunehmen |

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
