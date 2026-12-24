# Assets verwalten (Betreiber)

Die Verwaltung erreichst du im Katalog oben über **Verwaltung**. Ihre Reiter:

| Reiter | Inhalt |
| --- | --- |
| Übersicht | Kennzahlen, die neuesten offenen Anfragen, wer den Feed abruft |
| Assets | alle Assets, durchsuchbar und filterbar nach Typ und Sichtbarkeit |
| Anfragen | alle Freischalt-Anfragen; eine öffnen, um zu entscheiden |
| Rechte | Berechtigungen und wer einstellen darf |
| Freigaben | wartende Einträge von Urhebern, Fälle der Prüfung mit vier Augen, Prüfer |
| Meldungen | gemeldete Fehler |
| Landschaften & Kategorien | die Ordnung des Katalogs, mit Merkmalen wie Branche oder Reifegrad |
| Einstellungen | Akzentfarbe, Logo, Reihen der Startseite, Sprache, Vorschau für HTML-Entwürfe |

## Ein Asset bearbeiten

Öffne unter **Assets** ein Asset. Die Seite hat vier Reiter:

- **Texte** – Titel, Kurzbeschreibung und Beschreibung (Markdown) je Sprache.
  Englisch ist die Basis; eine weitere Sprache legst du an, indem du ihr
  Kürzel an die Adresse hängst (zum Beispiel `?lang=fr`). Alle Felder leer
  entfernt eine Sprache.
- **Merkmale** – Landschaften, Kategorien, Empfohlen, Schlagworte,
  Herausgeber, Lizenz, Links.
- **Bilder** – Icon und bis zu acht Screenshots (PNG, JPEG, WebP, höchstens
  5 MB, kein SVG). Metadaten wie GPS werden entfernt.
- **Zugang** – wer das Asset sieht (alle, Angemeldete, nur Berechtigte),
  welche Kanäle frei sind, wer berechtigt ist, welche Anfragen offen sind.

## Sichtbarkeit und freie Kanäle

- **alle (öffentlich)** – auch ohne Anmeldung sichtbar.
- **Angemeldete** – nur nach der Anmeldung sichtbar. Bei Ideen von Personen gilt:
  Was Sie hier umstellen, kann der Autor danach enger fassen, aber nicht weiter.
- **nur Berechtigte** – nur für Personen mit Berechtigung.

Ein **freier Kanal** lädt jeder, der das Asset sieht. Ohne freien Kanal
braucht es eine Berechtigung.

## Wer einstellen darf

Unter **Rechte → Veröffentlichen dürfen** legst du ein Muster für die
Kennung fest (zum Beispiel `hbvp` oder `oaap-*`), den Benutzer und optional
die Kanäle. Wer einstellen darf, sieht **Meine Assets** und beantwortet die
Anfragen seiner Assets.

## Einen Showroom einrichten

Ein Marktplatz kann Ideen und klickbare Entwürfe zeigen. Nimm dafür am besten eine
eigene Instanz.

1. **Landschaften & Kategorien → Vorschlag anlegen** legt vier Merkmale an: Branche,
   Abteilung, Reifegrad und Ideentyp. Titel und Werte änderst du danach frei.
2. Je Merkmal stellst du ein, ob ein Eintrag mehrere Werte tragen darf. Beim Reifegrad
   ist es nur einer.
3. Unter **Einstellungen** den Haken **HTML-Entwürfe annehmen und ausprobieren lassen**
   setzen. Ohne ihn nimmt der Marktplatz
   keine HTML-Dateien an und zeigt keine.
4. Lege einen Urheber an, der einstellen darf (siehe [Urheber und Freigabe](urheber.md)).

Entwürfe laufen auf einer eigenen Adresse der Plattform (`<Name>--ui…`), ohne Netz und
ohne Zugriff auf die Anmeldung. Ausprobieren kann nur, wer angemeldet ist und die Datei
laden darf. Im Entwurf eines Eintrags steht für dich neben jeder HTML-Datei
**ausprobieren**, damit du vor der Freigabe hineinsehen kannst.
