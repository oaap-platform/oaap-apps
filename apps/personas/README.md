# Personas

Erfundene Figuren, die man per QR-Code fragen kann (RFC-0157, Stufe 1). Version 0.1.0.

- **BDT modelliert**, die App hält eine eigene Fassung und läuft ohne BDT weiter: Schnittstelle `/sync/v1`
  (Revision je Objekt, Änderungsliste mit Zähler, Stapel mit Probelauf), beschrieben in `api/sync-openapi.json`.
- **Strenge Antworten** (`answer.py`): gleiche Frage → gespeicherte Antwort ohne Modell; sonst sucht ein Modell
  über die Destination `ki` nur die Nummer des passenden Eintrags. Einträge erscheinen immer wörtlich.
- **Offene Fragen** mit Standort, gezählt statt wiederholt; benannte Experten beantworten sie, sofort gültig überall.
- **Standorte, QR-Codes** (Zeitraum, Sperre, Verlauf ja/nein), Auswertung, Ausgabe als CSV und JSON.

| Datei | Zweck |
|---|---|
| `store.py` | SQLite, Revisionen, Änderungsliste, Rechte der Experten |
| `sync.py` | `/sync/v1` |
| `answer.py` | Auswahl der Antwort, Modellaufruf, Prüfung |
| `svgcheck.py` | Erlaubnisliste für Figuren |
| `views.py`, `app.py` | Seiten und Webserver |
| `export.py` | CSV und JSON |
| `qr.py` | Kopie aus `apps/wegweiser` (der Test vergleicht beide) |

Rollen: `user` fragt; benannte Experten antworten; `keyuser` und `admin` sind Gastgeber; nur `admin` löscht eine Persona.

Nicht enthalten: Wiki (Stufe 2), Zwilling (Stufe 3), Experten-Interview (Stufe 4), Gerät ohne Anmeldung
(Stufe 5). Eine App kann die Gruppen der Plattform nicht lesen; eine ganze Gruppe trägt man als Liste von
Benutzernamen ein.

Test: `py -3 test_personas.py`
