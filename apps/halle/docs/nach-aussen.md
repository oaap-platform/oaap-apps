# Andere Apps erfahren, was in der Halle passiert

Die Halle meldet fünf Dinge von sich aus, sobald sie geschehen. Andere Apps des Mandanten können darauf reagieren, ohne
ständig nachzufragen.

| Ereignis | Wann | Was darin steht |
|---|---|---|
| `app.halle.order.chosen.v1` | Ein Team rüstet zum ersten Mal für einen Auftrag. | Raum, Team, Auftrag, Menge |
| `app.halle.order.finished.v1` | Die ganze Menge ist gemeldet, von Hand oder durch eine Regel. | dazu Umsatz und Kosten, wenn die Rangliste nach Gewinn zählt |
| `app.halle.round.ended.v1` | Die Rundenuhr ist abgelaufen. | je Team Aufträge, Stück und bei Gewinn der Gewinn |
| `app.halle.batch.recorded.v1` | Eine Charge ist entstanden. Nur in Räumen mit **Chargen**; mit Rückruf nur, was ein Team je Meldung führt. | Raum, Team, Auftrag, Menge, Chargennummer |
| `app.halle.recall.started.v1` | Ein Lieferant ruft Material zurück. | Raum, Material, Lieferant, betroffene Teams |

Namen von Personen und Texte aus Sprechblasen stehen nie darin. Eine Vorführung meldet nichts. Einzelne Durchläufe und Fahrzeuge
meldet die Halle hier auch nicht: Das sind Zustände, die auf der Anzeige und im MQTT-Bereich der App stehen.

Ein Ereignis bekommt nur, wem die Verwaltung es freigibt.

## Beispiel: Ein fertiger Auftrag wird ein Vorgang

Das Rezept **Workshop-Halle: Vorgang je fertigem Auftrag (Beispiel)** legt einen kleinen Flow nach Node-RED. Ist ein Auftrag
fertig, eröffnet er einen Vorgang mit Auftrag, Team und Menge. Niemand fragt danach, und keine KI läuft mit. So könnte die
Fertigmeldung in ein ERP-System kommen.

Vorausgesetzt sind Node-RED und die App **Vorgänge** im selben Mandanten.

1. Der Betreiber gibt das Rezept unter **Aufbau**, Abschnitt **Rezepte**, für den Mandanten frei.
2. Die Verwaltung öffnet **Einrichten** und startet das Rezept.
3. Es hält beim ersten Schritt an und nennt zwei Freigaben im Portal: Node-RED darf das Ereignis empfangen, und die Halle darf
   es ihm liefern. Danach dort bestätigen.
4. Einen Auftrag fertig spielen. Nach einigen Sekunden steht der Vorgang in der App **Vorgänge**.

Beenden: In Node-RED den Reiter **Halle: Vorgang je Auftrag** ausschalten, oder den Lauf unter **Einrichten** rückgängig machen.

## Beispiel: Beim Rückruf bekommt jedes Team seinen Vorgang

Das Rezept **Workshop-Halle: Vorgang je Team beim Rückruf (Beispiel)** geht einen Schritt weiter: Jedes betroffene Team bekommt einen Vorgang in seinem
eigenen Bereich. So erreicht eine Meldung genau die, die handeln müssen. Gesperrt wird weiter in der Halle.

1. In der App **Vorgänge** unter **Bereiche** je Team einen Bereich anlegen, mit der Kennung `halle-team-1`, `halle-team-2` und so weiter.
2. Unter **Zuständige pflegen** die Personen des Teams als **Bearbeiter/in** eintragen. Dafür müssen sie Vorgänge einmal geöffnet haben.
3. Das Rezept freigeben und starten wie oben. Das Ereignis heißt hier `app.halle.recall.started.v1`.

Fehlt ein Bereich, landet der Vorgang im Eingang. Bei mehreren Räumen gilt das Rezept für alle, oder Sie nennen beim Start einen Raum.

## Beispiel: Der Chargenpass geht an ein anderes System

Das Rezept **Workshop-Halle: Chargenpass weitergeben (Beispiel)** zeigt, wie Daten ein Haus verlassen: Entsteht eine Charge, holt ein Flow in
Node-RED ihren Pass aus dem digitalen Zwilling und schickt ihn an ein anderes System. Niemand fragt dort ständig nach.

**Was hinausgeht:** Nummer, Artikel, Menge, Zeitpunkt, Status, die Materialchargen mit Lieferant und Stückzahl, Strom, Kühlschmierstoff und CO₂. Das ist, was
auch ein Kunde sähe. Team, Raum, Auftrag, Störungen und Kosten bleiben im Haus; der Flow fragt sie gar nicht erst ab.

**Wohin:** Das legt nur die Verwaltung fest. Sie legt eine **Destination** an und ordnet sie der Node-RED-Instanz beim Bedarf `ziel` zu. Adresse und Zugangsdaten
stehen nie im Flow. Auch das Rezept kann kein Ziel setzen: Eine App darf nicht selbst bestimmen, wohin Daten gehen.

1. Im Raum müssen **Chargen** und **Chargen in den Zwilling** angehakt sein.
2. Das Rezept freigeben und starten wie oben. Der erste Schritt nennt die Rechte: Node-RED liest drei Typen im Zwilling und empfängt
   `app.halle.batch.recorded.v1`. Dazu kommt die Destination.
3. Mit dem Haken bei **Beispiel-Empfänger** kommt ein zweiter Reiter mit, der den Kunden spielt. Seine Seite ist `/dienst/chargenpass` hinter der Adresse
   von Node-RED, zum Beispiel `https://flows.example.org/dienst/chargenpass`. Jede angemeldete Person im Mandanten kann sie öffnen.
4. Einen Auftrag melden. Nach einigen Sekunden die Seite neu laden: Der Pass ist da.

So sieht ein Pass aus:

```
{"format": "oaap.halle.batch/1", "id": "urn:oaap:obj:…", "number": "C-26122901-1009-02", "status": "released",
 "readAt": "…", "madeAt": "…", "quantity": 30,
 "article": {"name": "Flansch F8", "billOfMaterial": "…", "energyPerPieceKwh": 0.3},
 "madeFrom": [{"lot": "M-26122901-07", "material": "Rohling", "supplier": "Musterguss", "pieces": 30, "arrivedAt": "…"}],
 "footprint": {"energyKwh": 9, "solarSharePercent": 50, "lubricantLitres": 1.5, "co2Kg": 20.3},
 "invented": true}
```

- **Antwortet der Empfänger nicht,** versucht der Flow es rund 30 Minuten lang immer seltener. Startet Node-RED in dieser Zeit neu, ist der Versuch verloren.
  Im Zwilling steht die Charge weiter.
- **Zweimal geschickt ist einmal da:** Die `id` bleibt gleich, daran erkennt der Empfänger, was er schon hat.
- **Der Pass gilt für den Augenblick,** in dem er gelesen wurde (`readAt`). Wird die Charge später zurückgerufen, erfährt der Empfänger das hier nicht.
- **Ein echtes anderes System:** In der Destination steht dann dessen Adresse, der Haken beim Beispiel-Empfänger bleibt aus. Geschickt wird an
  `/chargenpass` dahinter.

**Schicken oder lesen lassen?** Ein Partner kann den Zwilling auch selbst lesen, aber nur seinen Ausschnitt. Dafür gibt es im Portal unter **Integration** die
**Freigaben für Partner**: Ausgangspunkt ist ein Artikel, etwa Flansch F8, dazu die Beziehungen `^hallIsOf` und `hallMadeFrom` und die Gruppen `halle.part`,
`halle.batch` und `halle.lot`. Der Partner sieht dann alle Chargen dieses Artikels mit ihrem Material und sonst nichts, auch einen späteren Rückruf.

In der Industrie gibt es für solche Pässe ein gemeinsames Format, die **Verwaltungsschale** (englisch Asset Administration Shell). Das hier ist ein eigenes,
einfaches Format der Halle.

## Gut zu wissen

Die Nummer eines Auftrags gibt es in jedem Raum und in jeder Runde neu. Wer Ereignisse zuordnet, nimmt den Raum dazu. Startet
die Hallen-App genau in dem Augenblick neu, in dem etwas fertig wird, kann ein Ereignis fehlen.
