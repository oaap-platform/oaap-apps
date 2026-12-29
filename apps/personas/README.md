# Personas

Erfundene Figuren, die man per QR-Code fragen kann (RFC-0157, Stufen 1 und 2). Version 0.6.0.

- **BDT modelliert**, die App hält eine eigene Fassung und läuft ohne BDT weiter: Schnittstelle `/sync/v1`
  (Revision je Objekt, Änderungsliste mit Zähler, Stapel mit Probelauf), beschrieben in `api/sync-openapi.json`.
- **Strenge Antworten** (`answer.py`): gleiche Frage → gespeicherte Antwort ohne Modell; sonst sucht ein Modell
  über die Destination `ki` nur die Nummer des passenden Eintrags. Einträge erscheinen immer wörtlich.
- **Offene Fragen** mit Standort, gezählt statt wiederholt; benannte Experten beantworten sie, sofort gültig überall.
- **Wiki in beide Richtungen**, immer mit den Rechten der Person, die klickt: Seiten als Quelle freigeben (Abschrift mit
  Fassung und Datum, wörtlicher Ausschnitt mit Link); Einträge je Kategorie als Seite schreiben, Änderungen dort kommen
  als Vorschlag zurück.
- **Feste Sätze** (ab 0.6.0): „Das weiß ich noch nicht“ und der Satz bei fehlendem Modell stehen mit unter den Texten, für die „Im Raum“ einen Ton erwartet.
  Die Figur sagt sie dann mit ihrer Stimme. Was ein Modell frei formuliert, spricht weiter das Gerät.
- **Mündlich fragen** (ab 0.5.0, RFC-0167 D13): `POST /c/<code>/raum/hoeren?ja=1` bringt eine Aufnahme über die Destination `sprache` zur App
  Spracherkennung und gibt Text und ähnliche Fragen zurück. Gefragt wird erst mit dem bestätigten Text (`/raum/frage`, `q`). Je Persona einschaltbar, anfangs aus.
- **Auswertung** (ab 0.4.0): zählt je Eintrag, wie oft und auf welchem Weg gefragt wurde (Web-Seite, Liste im Raum, gesprochen) und was im Interview zu hören war, ohne Person; dazu die Fragen ohne Antwort. Der Raum meldet über `POST /c/<code>/raum/frage`.
- **Im Raum** (ab 0.3.0, RFC-0167 D9): `/c/<code>/raum` gibt einer Raumansicht im selben Mandanten die bestätigten Antworten, Gesichter,
  Interview und Vorgaben, `/c/<code>/ton/<id>` die vorab gesprochenen Texte. Ein Ton gehört zu seinem Wortlaut und gilt nach einer Änderung
  nicht mehr. Fragen im Raum zählen nicht in der Auswertung.
- **Standorte, QR-Codes** (Zeitraum, Sperre, Verlauf ja/nein), Auswertung, Ausgabe als CSV und JSON.

| Datei | Zweck |
|---|---|
| `store.py` | SQLite, Revisionen, Änderungsliste, Rechte der Experten |
| `sync.py` | `/sync/v1` |
| `answer.py` | Auswahl der Antwort, Modellaufruf, Prüfung |
| `svgcheck.py` | Erlaubnisliste für Figuren |
| `wiki.py` | Weg über das MCP-Gateway ins Wiki |
| `wikitext.py` | Markdown und HTML als Text, Interview-Seiten schreiben und zurücklesen |
| `knowledge.py`, `views_wiki.py` | Quellen, Abgleich, Vorschläge und ihre Seiten |
| `room.py`, `views_room.py` | Persona im Raum: Daten, Töne, Einstellungsseite |
| `views.py`, `app.py` | Seiten und Webserver |
| `export.py` | CSV und JSON |
| `qr.py` | Kopie aus `apps/wegweiser` (der Test vergleicht beide) |

Rollen: `user` fragt; benannte Experten antworten; `keyuser` und `admin` sind Gastgeber; nur `admin` löscht eine Persona.

Nicht enthalten: Zwilling (Stufe 3), Experten-Interview (Stufe 4), Gerät ohne Anmeldung
(Stufe 5). Eine App kann die Gruppen der Plattform nicht lesen; eine ganze Gruppe trägt man als Liste von
Benutzernamen ein.

Test: `py -3 test_personas.py` und `py -3 test_wiki.py`
