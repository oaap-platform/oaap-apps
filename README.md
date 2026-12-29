# oaap-apps — Plattform-eigene Apps

Monorepo der Apps, die **die Plattform selbst** mitbringt. Grundsatz
(vereinbart 2026-08-06): Jörg entwickelt kunden- und partnereigene Apps in
eigenen Repositories; hier entstehen die plattformeigenen Apps — und zwar
als **ganz normale OAAP-Apps nach dem App Deployment Contract**, nicht als
Portal-Innereien. Was für unsere Anwender gilt, gilt für uns auch
(Dogfooding); das Portal bleibt schlank.

## Struktur

```text
apps/<app-id>/          ein Verzeichnis je App, Name = App-ID
  oaap-app.yaml         Manifest (Pflicht)
  Dockerfile            bei App-Typ `native` (Pflicht)
  README.md             was die App tut, bewusste Entscheidungen
data_models/<id>/       ein Verzeichnis je data_models-Artefakt (RFC-0012 §8.5):
  oaap-app.yaml         Manifest -- NUR `app`+`data_model`, kein Dienst
  README.md             was der Typ ist, warum ohne App
lib/<modul>/            Quelle von Modulen, die mehrere Apps teilen
                        (gwcore: Bücher der Gateways, RFC-0065;
                        assistants: Prüfung von Assistenten;
                        mdview: Markdown mit Mermaid und SVG, formatiert/roh;
                        appframe: Rahmen und Listenbericht, RFC-0118;
                        mcpdoor: MCP-Tür einer App, RFC-0118)
oaap-store.json         Store-Liste „OAAP Plattform-Apps"
check-store.py          prüft, ob Store-Liste und die Tabelle unten
                        noch dasselbe sagen wie die Manifeste
check-shared.py         prüft, ob jede App dieselbe Kopie von lib/ trägt
check-design.py         prüft jede App gegen RFC-0118 (Name, Rahmen, Hilfe,
                        MCP-Tür, keine eigene Palette)
```

## Gemeinsame Module

Eine App wird nur aus ihrem eigenen Ordner gebaut (`docker build
apps/<id>/`), ein Paket als ZIP enthält auch nur diesen Ordner. Ein
Modul, das zwei Apps teilen, liegt deshalb **als Kopie** in jeder davon;
die Quelle ist `lib/<modul>/`. Geändert wird nur dort:

```bash
python3 lib/test_gwcore.py      # das Modul für sich
python3 check-shared.py --fix   # Kopien in die Apps schreiben
python3 check-shared.py         # meldet jede abweichende Kopie
```

Danach die Tests jeder App, die das Modul trägt, und deren Version
anheben: Eine geänderte Kopie ist eine geänderte App.

## Nach jeder Versionsanhebung

Die Version einer App steht hier an **drei** Stellen: im Manifest
(daraus wird installiert — es gilt), in `oaap-store.json` (das zeigt
die Store-Seite) und in der Tabelle unten. Dieselbe Angabe dreimal
läuft auseinander, sobald niemand sie zählt:

```bash
python3 check-store.py          # meldet, was auseinanderläuft
python3 check-store.py --fix    # zieht Store-Liste und Tabelle nach
```

Geprüft werden Version, Name, Typ, App-Klasse und die Rollen. Am
21.09.2026 hob ein Commit drei Manifeste an und ließ die Store-Liste
stehen; einen Tag später bot die Store-Seite „Aktualisieren auf
v0.4.2" über einer Instanz, die 0.4.3 lief — und nannte für FleetView
weiter die Rolle `partner`, die derselbe Commit gerade ersetzt hatte.
`released` muss von Hand nachgetragen werden, das Skript sagt bei
welcher App.

Ein `data_models`-Artefakt ist kein App-Paket im engeren Sinn (kein
Dienst, kein Dockerfile, keine Instanz) -- `oaap.data.model` 0.1 §2.8
sagt genau, was es validiert. Siehe
[`kundenzufriedenheit`](data_models/kundenzufriedenheit/) als erstes
Beispiel.

Die Struktur ist absichtlich dieselbe wie in `oaap-store`: kompatibel zu
`oaap app install --path` und die Store-Liste zeigt direkt auf die Pfade.

## Apps

| App                                | Was es tut                                                 | Version |
| ---------------------------------- | ---------------------------------------------------------- | ------- |
| [Studio](apps/studio/)             | Vorhaben, KI-Briefings, Pakete prüfen und ausrollen        | 0.9.7   |
| [FleetView](apps/fleetview/)       | Lesende Übersicht über Knoten, Instanzen, Auffälligkeiten  | 1.2.5   |
| [Store Editor](apps/store-editor/) | Store-Listen gegen Format und Manifeste prüfen und pflegen | 0.4.2   |
| [LiveKit](apps/livekit/)           | WebRTC-Medienserver (wrapped) — Referenz Echtzeit-Medien   | 0.2.0   |
| [Keycloak](apps/keycloak/)         | Anmeldedienst (OIDC), ein Realm je Mandant — RFC-0041      | 0.3.0   |
| [KI-Gateway](apps/ai-gateway/)     | OpenAI-kompatibler Endpunkt: Aliasse, API-Keys, Verbrauch; seit 0.20.0 KI-Punkte je Bezugsquelle (RFC-0155) | 0.20.12   |
| [MCP-Gateway](apps/mcp-gateway/)  | MCP-Server je Sicht: Bündel, Anmeldung, Freigabe, Klassen, Schutz, Verbrauch, Vorlagen für Werkzeuge, Systemlandschaft und Multi-System-Sichten; seit 0.56.0 der Name der Quelle an jedem Werkzeug (RFC-0154), seit 0.57.0 Wiki lesbar per „Für den Chat freigeben“, seit 0.60.0 Bedienfeld am Assistenten (RFC-0160) | 0.68.1   |
| [Chat](apps/chat/)                 | Plattform-Chat: Assistenten (privat/Team/Mandant), Werkzeuge als die Person, Zustimmung vor dem Schreiben — RFC-0074; seit 0.31.0 „Feedback“ und Schreibtisch „Vorgänge“ (RFC-0138); seit 0.32.0 legt „Neu…“ auch in einer Organisation an (RFC-0131); seit 0.33.0 Bestätigungskarte statt JSON, seit 0.34.0 mit Satzvorlagen der Quellen (RFC-0154); seit 0.36.0 KI-Punkte und „Mein Verbrauch“ (RFC-0155); seit 0.39.0 Bedienfeld mit Kacheln und Formularen ohne KI (RFC-0160); seit 0.42.0 Codes, Bilder, Fotos und Dokumente je Assistent (RFC-0102), seit 0.43.0 als Anlagen in einen Vorgang, seit 0.44.0 Teile einer Antwort als Datei; seit 0.56.0 erkennt die Kamera auch Etiketten aus Assets (RFC-0167) | 0.57.0   |
| [Recherche](apps/recherche/)       | Websuche (SearXNG hinter einer Destination) und Webseiten als lesende MCP-Quelle; startet rot — RFC-0116; seit 0.4.0 PDF und Markdown, lange Seiten in Teilen, nie ein leerer Erfolg | 0.4.2   |
| [Wegweiser](apps/wegweiser/)       | Kurzlinks, Zählpixel, Einmal-Übergaben unter eigener Domain; REST-API, QR-Code, Kampagnen | 0.10.6  |
| [Paketkatalog](apps/package-catalog/) | Freigegebene ZIP-Pakete mit Versionsverlauf; Store-Quelle des Knotens (RFC-0050); Spiegel eines Marketplace-Feeds (RFC-0077) | 0.5.2   |
| [Marketplace](apps/marketplace/)   | Digitale Assets mit Kanälen, Sichtbarkeit und Berechtigungen; Schaufenster mit Suche, Facetten, Bildern, Freischalt-Anfragen; Einchecken per API, Feed für Paketkataloge (RFC-0077 Stufen 1–2); Einträge von Urhebern mit Fassungen, per REST gepflegt, ohne Anmeldung lesbar; Freigaben gesammelt, Qualitätsprüfung, Fehler melden; Showroom mit klickbaren Entwürfen; seit 0.9.0 Ideen im Chat finden und als Karten zeigen (RFC-0158); seit 0.11.1 Kommentare und Stimmen | 0.12.3   |
| [Ollama-Modelle](apps/ollama-models/) | Modelle sehen, holen, löschen; Anschluss ans KI-Gateway    | 0.2.3   |
| [Code-Server](apps/code-server/)   | VS Code im Browser (wrapped), ein Container je Mensch — Schulungsarbeitsplatz | 0.2.0   |
| [Webtop](apps/webtop/)             | Linux-Desktop im Browser (wrapped): Eclipse/ADT, VS Code, Claude Desktop, goose, opencode | 0.2.1   |
| [VPN-Client](apps/vpn-client/)    | Tunnel als App (RFC-0060): fremdes OpenVPN in einem Container, Ziele dahinter als Destination `through`; Installation nur mit `--confirm-tun` | 0.4.0   |
| [Partnerverwaltung](apps/partnerverwaltung/) | Referenz-App digitaler Zwilling: Owner von Firma/Kontaktperson, zweiter Owner von Projekt (RFC-0031) | 0.3.5   |
| [Rollen & Rechte](apps/rollen-rechte/) | Werkzeug des Mandanten-Admins: wer darf was in welcher App — Rollen, Berechtigungspakete, Zuordnungen, Gruppen (RFC-0045 A7); privilegiert, Installation nur mit `--confirm-administer` | 0.5.1   |
| [Vorgänge](apps/vorgaenge/)       | Melden, Klären und Übergeben zwischen Mandanten (RFC-0061 Stufe 1+2): nimmt den Feedback-Knopf der Plattform an, Bereiche als Kontexte aus „Rollen & Rechte“; eine Instanz je Mandant, Löschfrist je Mandant; seit 0.3.0 kündigt der Knoten seinen Neustart hier an (RFC-0069); seit 0.12.0 nimmt sie Anfragen der Mandanten an den Betreiber an (RFC-0109); seit 0.13.0 Erstbearbeitung durch KI-Spezialisten, seit 0.14.0 Freigabe ihrer Pläne und Entwürfe, seit 0.15.0 Rückfragen (RFC-0105); seit 0.20.0 meldet sie den Status eines Vorgangs aus dem Backend einer App als adressiertes Ereignis an diese App zurück (RFC-0127); seit 0.21.0 nimmt sie Lieferungen durch ein Tor der Plattform an (RFC-0135, Tore ab Plattform 0.1.383); seit 0.22.0 Aufträge eines leitenden Spezialisten, seit 0.23.0 Schließen durch den Leiter mit Beleg und Prüfmerkmal mit Stichprobe (RFC-0134); seit 0.24.0 Schreibtisch im Chat (RFC-0138): /platform/cases/desk mit Kacheln, Listen, Karte und Aktionen; MCP-Werkzeug my_desk; seit 0.26.0 Prozesse als BPMN-Modell mit Formularen, Regeln und Entscheidungen der Leitung (RFC-0152 Stufe 1), seit 0.27.0 dasselbe Formular im Chat (step_form, step_complete); seit 0.33.0 Prozesse als Karten und „Ihre Aufgabe jetzt“ (V23), seit 0.33.1 Titel und seit 0.34.0 Satzvorlagen für die Bestätigungskarte des Chats (RFC-0154); seit 0.35.0 Einträge einer App zu ihren eigenen Vorgängen (op note/read, RFC-0153); Plattform ab 0.1.201; seit 0.37.0 fragt eine App, was eine Person an ihren Vorgängen darf; seit 0.38.0 Tafeln (PDCA) mit Echtzeit, seit 0.39.0 auch auf einem Bildschirm ohne Anmeldung, mit Vorschlägen ohne Namen (RFC-0159; Bildschirme ab Plattform 0.1.554); seit 0.43.0 Anlagen, seit 0.44.0 auch Ansichten aus dem Chat (RFC-0102) | 0.46.1  |
| [Konversationen](apps/konversationen/) | Mail in Vorgänge (RFC-0153 Stufen 1–4, RFC-0076 reduziert): Postfach als zwei tcp-Destinationen abholen (IDLE + Rückfall über UIDs), jede neue Mail eine Konversation und ein Vorgang im Posteingang, Antworten des Absenders im selben Faden und als Eintrag, Antwort aus einem Entwurf, den ein Mensch sendet (Kopie unter Gesendet), wahlweise Eingangsbestätigung; seit 0.2.0 Einsortieren durch Regeln und einen Agenten (Destination ki), unter der Schwelle ein Mensch, umsortieren von Hand; seit 0.3.0 Kind-Vorgänge in den Bereichen, deren Rückfragen und Ergebnisse Entwürfe an den Absender werden, seit 0.4.0 im Wortlaut der Bereiche; seit 0.5.0 Zwischenstand, wahlweise automatisches Senden mit Nachprüfung, Auswertung und Löschen auf dem Server nach einer Sicherung (ab Plattform 0.1.537); seit 0.6.0 Zugang für die Zuständigen des Posteingangs; braucht Vorgänge ab 0.37.0 | 0.6.4  |
| [Assets](apps/assets/) | Dinge und ihre QR-Etiketten für Wand und Boden (RFC-0167 Stufen 1 und 2): viele auf einmal drucken, Ziele ändern ohne neu zu drucken, Einlesen aus einer Tabelle, Maschine oder Figur im Raum auf dem Bodenblatt, eine Persona spricht dort — Version 0.5.0 |
| [Personas](apps/personas/) | Erfundene Figuren, die man per QR-Code fragen kann (RFC-0157 Stufen 1 und 2): BDT pflegt sie über `/sync/v1`, Antworten nur aus gespeicherten Einträgen und wörtlich, offene Fragen mit Standort, benannte Experten, Wiki als Quelle und als Ziel (Änderungen dort als Vorschlag), Verlauf mit Löschfrist, Ausgabe als CSV und JSON · im Raum einer App daneben sprechen — Version 0.5.0 |
| [Spracherkennung](apps/sprache/) | Kurze Aufnahme hinein, Text heraus, auf dem eigenen Server (Whisper small); andere Apps des Mandanten rufen sie über eine Destination, zuerst Personas (RFC-0167 D13); speichert nichts — Version 0.1.1 |
| [Spezialisten](apps/spezialisten/) | KI-Spezialisten, die Vorgänge im Hintergrund bearbeiten: eigener Agent, nur lesende Werkzeuge der eigenen Sicht, jeder Schritt intern im Vorgang, Grenzen, Stopp, Rückgabe an die Zuständigen; schreibt nur nach Freigabe eines Menschen, fragt andere Spezialisten oder Menschen um Rat — RFC-0105 Stufe 1–3; seit 0.7.0 leitet ein Spezialist ein Team mit Aufträgen (RFC-0134 Stufe 2, Vorgänge ab 0.22.0), seit 0.8.0 schließt er Vorgänge aus einem Tor mit Beleg, ein prüfender Spezialist urteilt (Stufe 3, Vorgänge ab 0.23.0); braucht Vorgänge ab 0.15.0, MCP-Gateway ab 0.34.0 | 0.8.4   |
| [RACI](apps/raci/)                 | Referenz-App digitaler Zwilling: Contributor `raci.assignments` (RFC-0031) | 0.3.5   |
| [Mitarbeiterverwaltung](apps/mitarbeiterverwaltung/) | Referenz-App digitaler Zwilling: unabhängiger Owner von Mitarbeiter -- erzeugt die erste echte Dublette (RFC-0031) | 0.3.5   |
| [Projekt-App](apps/projekt/)       | Referenz-App digitaler Zwilling: definiert Projekt, Partnerverwaltung legt eigene Instanzen an -- ein Typ, zwei Owner (RFC-0031) | 0.3.5   |
| [Sortiment](apps/sortiment/)       | Artikel eines Dienstleisters mit Versionen und Bestellregeln, gespiegelt in den Zwilling (RFC-0123) | 0.2.3   |
| [Bestand](apps/bestand/)           | Kunden bauen ihren Bestand, indem sie hineinbestellen: drei Spalten, Warenkorb, Übernehmen, Ansprechpartner (RFC-0123) | 0.3.4   |
| [OData als MCP-Werkzeuge](apps/odata-mcp/) | Ein OData-Dienst (V2/V4) als MCP-Werkzeuge: nur Freigegebenes, jeder Aufruf als die Person im SAP (RFC-0150, Stufe 1 lesend) | 0.1.3   |
| [OAAP-Hilfe](apps/help/)           | Die Doku für jede KI (RFC-0078): Suche über MCP, API und Seite, nach Rolle gefiltert; holt über die Destination `docs-origin`, Kopie im Paket; zentral zusätzlich öffentlich (`HELP_PUBLIC`); fehlende Anleitungen anfordern (`HELP_REQUESTS`); Lese-API als Angebot mit Abos (`apis`, RFC-0147 §11); Quellenliste mit Git-Repositories, Bildern und Fußzeile, Schreiben über REST und ZIP-Upload, Logo, Farbe und Suchmaschinen-Freigabe, Baustein im Webbaukasten (RFC-0156); robots.txt, llms.txt und KI-Wahl wie dort | 0.17.1  |
| [Wiki (BookStack)](apps/bookstack/) | Wiki für den Mandanten (wrapped, drei Container): Anmeldung über den Realm, Gruppen werden Rollen, Bilder geschützt wie ihre Seite — RFC-0110 Stufe 1, Regale als Bereiche (RFC-0131) | 0.4.1   |
| [Node-RED (Flows)](apps/node-red/) | Flows für den Mandanten (wrapped, ein Container): Node-RED 5.0.10 mit Dashboard 2.0, Anmeldung über den Realm, eine Bearbeiter-Gruppe je Instanz, Exec entfernt, Palette aus oder per Positivliste, Flows über Forgejo nach Produktion, Dashboard je Instanz auch ohne Anmeldung — MQTT-Bereiche anderer Apps nach Freigabe — ein Reiter lässt sich als Vorlage speichern — RFC-0146 Stufen 1–4, RFC-0161, RFC-0162 | 0.9.0   |
| [Workshop-Halle](apps/halle/) | Simulierte Fabrikhalle für Workshops: Teams steuern Boden, Maschinen und Fahrzeuge über den KI-Chat; bringt Flow, Rechte und Assistent selbst mit (RFC-0161, RFC-0162) | 0.32.0   |
| [Portainer (Gast-Stacks)](apps/portainer/) | Werkzeug des Betreibers für fremde Compose-Stacks (RFC-0122 §8): Portainer CE 2.45.4, hält den Docker-Socket — nur mit Profil `stacks` und `--confirm-docker-socket`, Tür nur für den server_admin; OAAP liest Nummer, Git und Namen der Variablen; Plattform ab 0.1.442 | 0.1.1   |
| [Kundenzufriedenheit](data_models/kundenzufriedenheit/) | `data_models`-Artefakt (kein App-Dienst): dritte Herkunftsgruppe auf Firma, gepflegt im Zwillings-Browser (RFC-0031) | 0.1.0   |

## Installation

Einzeln aus diesem Repo:

```sh
sudo oaap app install https://github.com/oaap-platform/oaap-apps --path apps/studio
```

Oder die ganze Liste als Store-Quelle eintragen — danach erscheinen die
Apps im Portal unter „Store" und lassen sich mit einem Klick installieren:

```sh
sudo oaap store add-source \
  https://raw.githubusercontent.com/oaap-platform/oaap-apps/main/oaap-store.json \
  --name "OAAP Plattform-Apps"
```

## Offen

- **Lizenz noch nicht entschieden** (gilt fürs ganze Programm, nicht nur
  hier): Die Store-Einträge lassen das Feld deshalb bewusst leer. →
  ADR-Kandidat.
