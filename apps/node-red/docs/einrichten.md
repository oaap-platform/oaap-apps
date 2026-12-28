# Einrichten

## 1. Installieren und Anmeldung anschließen

```
oaap app install node-red --tenant <mandant> --name <kurzname>
oaap idp app <connector> --instance <instanz>
```

Der zweite Schritt legt den Client beim Anmeldedienst an (Rücksprungadresse
`/editor/auth/strategy/callback`, Gruppen im Token). Ohne ihn meldet sich
niemand im Editor an.

## 2. Wer bearbeitet

- `OAAP_NR_EDIT_GROUP` – die Realm-Gruppe mit vollem Pfad
  (Vorgabe `/oaap-verwalter`). Leer heißt: nur die Gruppen der
  Einrichtungstür.
- Weitere Gruppen legt ein Aufbau des Mandanten über die Einrichtungstür an
  (Art `editors`, z. B. `{"kind": "editors", "id": "/Teams/halle"}`).

Für jeden Zweck eine eigene Instanz (Team, Projekt, Halle) – jede hat ihre
eigenen Bearbeiter und ihre eigenen Schlüssel.

## 3. Palette (weitere Knoten)

| `OAAP_NR_PALETTE` | Wirkung |
|---|---|
| `off` (Vorgabe) | nichts installierbar; nur die eingebauten Knoten und Dashboard 2.0 |
| `allowlist` | nur die Module aus `OAAP_NR_PALETTE_ALLOW`, z. B. `node-red-contrib-modbus` |
| `open` | alles aus der Registry – **nur für Test- und Demo-Systeme** |

```
oaap app config set <instanz> OAAP_NR_PALETTE allowlist
oaap app config set <instanz> OAAP_NR_PALETTE_ALLOW node-red-contrib-modbus
```

Danach die Instanz neu starten. Hochladen von Modul-Dateien ist immer aus.

## 4. Zugangsdaten

`OAAP_NR_CREDENTIAL_SECRET` wird erzeugt und verschlüsselt die Zugangsdaten
der Knoten (Kennwörter von MQTT-Brokern, Datenbanken, APIs). Nie ändern:
sonst kann Node-RED die gespeicherten Zugangsdaten nicht mehr lesen.

## 5. Sicherung

Alles liegt im Speicher `data`: Flows, Projekte, Zugangsspeicher, der
eigene SSH-Schlüssel der Instanz (`/data/oaap/git`).

## 6. Test → Produktion über Forgejo (ab 0.3.0, Plattform 0.1.491)

Ein Paar aus Testinstanz `<name>-test` und Produktionsinstanz `<name>` im
selben Mandanten, dazu ein Forgejo des Mandanten (ab 15.0.11+oaap.5) mit
der Organisation des Mandanten.

1. Testinstanz installieren (`--channel test`), im Editor unter
   *Projekte* ein Projekt anlegen (ohne eigenes Remote).
2. Repository anschließen:

   ```
   sudo oaap app flows connect <mandant>-<name>-test --forgejo <mandant>-git
   ```

   Die Plattform legt `<mandant>/<name>` in Forgejo an, trägt den
   Schlüssel der Testinstanz als schreibenden Deploy-Schlüssel ein und
   verbindet beide über einen App-Link. SSH bleibt dabei intern, kein Port
   ist offen.
3. Im Editor committen. Die Instanz pusht jeden neuen Commit selbst, binnen
   einer halben Minute. Wer committet, steht als Autor im Commit.
4. Promotion wie gewohnt (Portal oder `oaap app promote`). Mit geht genau
   der Commit, den die Testinstanz läuft. Sind die deployten Flows nicht
   committet oder noch nicht gepusht, lehnt die Promotion ab, bevor etwas
   installiert ist.
5. Zurück: `sudo oaap app flows release <mandant>-<name> --previous`.
   Stand ansehen: `sudo oaap app flows status <instanz>`.

Auf einer Produktionsinstanz, die einen Stand aus Test bekam, liest der
Editor nur – auch für die Bearbeiter-Gruppe. Eine Produktionsinstanz ohne
Testpartner bleibt bearbeitbar.

**Zugangsdaten gehen nie mit.** Test spricht mit Testsystemen, Produktion
mit echten. Knoten mit Zugangsdaten haben nach der ersten Freigabe in
Produktion leere Felder; Adressen und Schlüssel daher am besten aus
Umgebungswerten (`${OAAP_…}`) oder Destinationen nehmen.

## 7. Dashboard ohne Anmeldung und Ziele (ab 0.4.0, Plattform 0.1.492)

**Hallenanzeige.** Das Dashboard einer Instanz lässt sich ohne Anmeldung
öffnen: im Portal auf der Seite der Instanz, Reiter **Zugang**, Karte
**Ohne Anmeldung**, mit dem Haken als zweiter Bestätigung. Auf der
Kommandozeile:

```
sudo oaap app public <instanz> open /dashboard --confirm-public
sudo oaap app public <instanz> close /dashboard
```

Geöffnet wird immer das **ganze** Dashboard. Dashboard 2.0 schickt jedem
Betrachter alle Seiten und alle Werte. Für eine Hallenanzeige nimmst Du
deshalb eine eigene Instanz, die nur zeigt, was dort hängen darf.
Knöpfe und Eingaben bleiben bedienbar: Wer die Adresse kennt, kann damit
Flows auslösen. Der Editor und die HTTP-Eingänge bleiben hinter der
Anmeldung. Die Plattform bremst die offene Route wie jede öffentliche
(Karte **Drosselung öffentlicher Routen**). Eine Generalprobe öffnet nie;
Wartung und die Anmeldepflicht der Instanz gehen vor.

**Was ein Browser ändern darf (ab 0.8.2).** Betrachter geben Eingaben ab: Knöpfe,
Formulare, Regler, Schalter, Auswahl und Vorlagen, die selbst `send` oder `submit`
benutzen. Texte, Zeiger und Diagramme bekommen ihren Wert nur vom Flow. `ui_update`,
`class`, `enabled`, `visible` und `options` aus dem Browser fallen weg; wer damit
Bausteine umstellt, setzt sie im Flow, etwa mit einem Function-Knoten. Bekommt eine
Vorlage ihren Text erst zur Laufzeit und soll sie senden, muss `send` schon in der
gespeicherten Vorlage vorkommen. Was abgelehnt wurde, steht im Protokoll der Instanz.
Eine Vorlage, die zugleich sendet und `msg.payload` anzeigt, zeigt allen, was zuletzt
jemand sendete: Anzeige und Eingabe gehören in getrennte Vorlagen.

**Ziele nach außen.** Reiter **Netz**, Karte **Ziele nach außen**, zeigt,
mit wem die laufenden Flows sprechen: HTTP, MQTT, TCP, UDP, WebSocket und
Knoten erlaubter Zusatzmodule mit Host und Port. Gezeigt werden nur Schema,
Host und Port, nie Pfad, Query oder Benutzer. Ziele, die erst zur Laufzeit
feststehen (`msg.url`, `{{…}}`, `${…}`), stehen nur mit ihrem Knotentyp da.
Gelesen wird auf Knopfdruck und nach jeder Freigabe aus Test:

```
sudo oaap app targets <instanz>
```

## 8. Flows als Dienst für andere Apps (ab 0.5.0, Plattform 0.1.508)

Ein Prozess in den Vorgängen hat **Service-Aufgaben**: Dort ruft der
Vorgang ohne Person einen Dienst, schickt Felder und bekommt Felder zurück.
Ein Flow kann dieser Dienst sein.

**Im Flow:** ein Knoten **http in** mit Methode POST und einer Adresse, die
mit `/dienst/` beginnt, z. B. `/dienst/preis`, dahinter Deine Knoten und
am Ende **http response**. Der Vorgang schickt JSON:

```
{"case": "V-2026-0044", "process": "bestellung", "step": "preis",
 "name": "Preis holen", "fields": {"betrag": "8000"}}
```

und erwartet `{"fields": {"preis": 800}, "text": "…"}` zurück.

**Die Verbindung** legt die Verwaltung des Mandanten an, einmal je
Node-RED-Instanz:

```
sudo oaap destination add flows --tenant <mandant> --kind http --target app:<instanz>
sudo oaap destination bind <vorgaenge-instanz> flows
```

Im Prozessmodell heißt es dann `oaap:destination="flows"
oaap:path="/preis"`.

Was die Plattform dabei festlegt:

- Erreichbar ist **nur** `/dienst/…`. Editor, Dashboard und die
  Einrichtungstür liegen nicht darunter; ein Pfad mit `..` wird abgelehnt.
- Es kommt **keine Person** mit. Die Knoten für MCP und KI halten deshalb an
  (RFC-0146 D10); für ein Modell ohne Person gibt es die Destination `ki`.
- Wer ruft, steht in `msg.req.headers["x-oaap-source-instance"]` (dazu
  `-app` und `-tenant`). Diese Kopfzeilen setzt allein das Gateway; ein Flow
  kann sie prüfen, wenn nur eine bestimmte App rufen soll.
- Ein Schlüssel ist nicht nötig: Nur das Gateway erreicht den Container.
  Eine angemeldete Person kann `/dienst/…` weiter über die normale Adresse
  öffnen; dann fehlt `x-oaap-source-instance`.
- Nur Apps **desselben Mandanten**; eine geschlossene Instanz (RFC-0068)
  ruft keine andere App.

## Rechte je Instanz

Was eine Instanz im Zwilling und bei den Ereignissen darf, vergibst Du je
Instanz: im Portal auf der Seite der Instanz, Reiter **Netz**, Karte
**Rechte je Instanz** (ab Plattform 0.1.488). Dort steht jedes Recht mit
„Entziehen“, darunter je Art ein Formular. Vergeben dürfen der Server-Admin
und der Mandanten-Admin. Auf dem Knoten geht dasselbe so:

```
oaap app rights <instanz>
oaap app rights <instanz> grant read StockArticle
oaap app rights <instanz> grant write StockArticle --group sortiment.article
oaap app rights <instanz> grant publish app.nodered.<instanz>.alarm.raised.v1 --title "Alarm ausgelöst"
oaap app rights <instanz> grant subscribe app.vorgaenge.case.statuschanged.v1 --why "Status der eigenen Vorgänge"
oaap app rights <instanz> grant mqtt-read halle/+/zustand
oaap app rights <instanz> revoke read StockArticle
```

- **read / write**: ein Typ des Zwillings. Schreiben heißt: Die Instanz
  legt Objekte des Typs an und schreibt deren Gruppen, wie ein
  Integrations-Client.
  Ein neues Objekt braucht eine Gruppe seines Typs: Nenne sie beim
  Schreiben mit (`--group`, im Portal das Feld *Gruppe*). Die Instanz legt
  damit eigene Objekte an; Gruppen, die eine andere App angelegt hat,
  bleiben deren.
- **publish**: ein eigener Typ der Instanz, immer unter
  `app.nodered.<instanz ohne Bindestriche>.`.
- **subscribe**: ein Typ, den die Instanz empfängt. Typen anderer Apps
  brauchen zusätzlich deren Freigabe (`oaap events grant`).
- **mqtt-read / mqtt-write** (ab 0.6.0, Plattform 0.1.555): der MQTT-Bereich
  einer anderen App desselben Mandanten, ganz oder ein Teil davon, immer samt
  allem darunter. `+` steht für eine beliebige Ebene. Bei jeder Änderung
  startet die Instanz einmal neu.

Die erste Vergabe startet die Instanz einmal neu, damit sie ihren Schlüssel
bekommt. Jede Vergabe und jeder Entzug steht im Audit-Log des Mandanten.

## Flows, die eine andere App mitbringt (ab 0.7.0)

Eine App kann einen fertigen Flow mitbringen, zum Beispiel die Workshop-Halle. Eingerichtet wird er im Portal unter
**Einrichten**, nachdem der Betreiber es freigegeben hat; die Vorschau sagt, was der Flow tut.

- Er kommt als **eigener Reiter**. Andere Reiter bleiben, wie sie sind.
- Hast Du ihn geändert, überschreibt ihn kein Update und kein Rückbau. Die neue Fassung kommt auf Wunsch ausgeschaltet daneben.
- Das Dashboard verträgt je Instanz nur **einen** Grundknoten (`ui-base`). Der mitgebrachte Flow benutzt den vorhandenen.
  Gilt Deiner nur für einen Reiter, stell ihn im Editor auf „alle Flows“.
- Dieselbe Dashboard-Seite gibt es je Instanz nur einmal.
- Eine Produktionsinstanz mit Freigabeweg nimmt keine Flows an; sie kommen in die Testinstanz.

## Einen eigenen Reiter als Vorlage speichern (ab 0.8.0)

Im Portal unter **Einrichten**, Abschnitt **Eigene Inhalte**, lässt sich ein Reiter als Vorlage speichern, als Datei holen und
in einem anderen Mandanten wieder hochladen und einrichten.

- Gespeichert wird, was übernommen ist (**Deploy**). Mit gehen auch die Konfigurationsknoten, die der Reiter benutzt.
- **Zugangsdaten gehen nie mit.** Steht ein Kennwort in einem Funktionsknoten, wird nichts gespeichert; die Meldung nennt den Knoten.
- Hört der Flow auf eine andere App über MQTT, fragt die Einrichtung nach der Instanz im neuen Mandanten. Die Freigabe dafür
  (`mqtt-read`, `mqtt-write`) braucht es vorher; ohne sie hält schon die Vorschau an.
- Umgebungsvariablen des Reiters werden zu Werten, die man beim Einrichten ändern kann.
- Nicht möglich sind Subflows und Verweise auf andere Reiter. Gruppen im Editor fallen weg, die Knoten bleiben.
- Ein Flow ist ein Programm. Der Betreiber erlaubt eigene Flows deshalb einmal je Mandant (Portal, **Aufbau**).

## Ein Modell für Flows ohne Person

Für den Knoten „oaap ai“ in Flows ohne angemeldete Person ordnest Du der
Instanz eine Destination `ki` zu (`oaap destination bind <instanz> <destination>`).
Ohne sie fragt der Knoten das KI-Gateway nur im Auftrag einer Person.

