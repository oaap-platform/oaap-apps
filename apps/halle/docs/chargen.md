# Chargen und Chargenpass

Hat die Leitung **Chargen** eingeschaltet, wird aus jeder Rückmeldung eine **Charge**: die Stück, die zusammen gemeldet wurden. Zu ihr gibt es einen
**Chargenpass**. Er sagt, woraus sie besteht, wie sie entstand und was sie verbraucht hat. Das kostet nichts und ändert nichts an der Rangliste.
Mit [Rückruf und Chargenführung](rueckruf.md) ist es anders: Dann bezahlen Teams für genaue Chargen und sehen nur ihre eigenen.

## Die Nummer

| Teil von `C-26122901-1009-02` | Bedeutung |
|---|---|
| `C` | Charge; `M` steht für eine Materialcharge vom Lieferanten |
| `261229` | Tag, an dem das Spiel begann: 29.12.2026 |
| `01` | das erste Spiel dieses Tages mit Chargen, über alle Räume gezählt |
| `1009` | Auftrag |
| `02` | zweite Rückmeldung zu diesem Auftrag |

Im Chat reicht die kurze Form `1009-2`. Sie meint das neueste Spiel im eigenen Raum.

## Den Chargenpass öffnen

- **Vom Bildschirm:** Nach dem Melden zeigt die Maschine 45 Sekunden lang einen Code. Mit dem Telefon scannen, anmelden, fertig.
- **Im Chat:** „Woraus besteht Charge 1009-2?“ Die Antwort nennt auch den Link.
- **In der App:** **Mein Team**, dann **Chargen Ihres Teams ansehen**. Die Leitung findet im Raum den Reiter **Chargen**.
- **Vom Etikett:** **Etikett drucken** im Chargenpass oder **Etiketten drucken** unter der Liste.

Oben im Chargenpass wechselt man die Sicht:

| Sicht | Zeigt | Für wen |
|---|---|---|
| **Öffentlich** | Teil, Menge, Material, Lieferant, Verbrauch | alle Angemeldeten |
| **Intern** | dazu Team, Zeiten, Störungen, Kosten | Teams dieses Raums und die Leitung |

Namen von Personen stehen in keiner Sicht.

## Vorwärts und rückwärts suchen

Jedes Stück braucht einen Rohling und etwas Kühlschmierstoff. Beides kommt in **Materialchargen** von erfundenen Lieferanten. Eine Lieferung
Rohlinge reicht für 120 Stück und landet meist bei mehreren Teams.

- **Rückwärts:** Von der Charge zum Material. „Von welchem Lieferanten sind die Rohlinge in 1009-2?“
- **Vorwärts:** Vom Material zu allen Chargen. „Wo steckt Materialcharge M-7?“

Im Chargenpass führt ein Klick auf die Materialcharge dorthin und zurück. So grenzt ein Betrieb einen Fehler ein: Ist ein Rohling schlecht, sind genau
die Chargen betroffen, in denen er steckt.

## Im digitalen Zwilling

Der **digitale Zwilling** ist das gemeinsame Verzeichnis des Mandanten: Andere Apps, Flows und Assistenten lesen dort nach, ohne die Halle zu
fragen. Hakt die Leitung im Raum **Chargen in den Zwilling** an, kommt jede neue Charge von selbst auch dorthin.

| Im Zwilling | Ist | Beispiel |
|---|---|---|
| **Artikel (Halle)** | was für alle Stücke gilt: Stückliste, Strom je Stück | Flansch F8 |
| **Charge (Halle)** | was für diese Stücke gilt: Menge, Zeit, Verbrauch, Fertigung | C-26122901-1009-02 |
| **Materialcharge (Halle)** | eine Lieferung mit ihrem Lieferanten | M-26122901-07 Rohling |

Dazwischen stehen Beziehungen: Eine Charge **ist vom Artikel** Flansch F8 und **besteht aus** Materialchargen, jeweils mit der Stückzahl. In der
Gegenrichtung **steckt** eine Materialcharge **in** ihren Chargen. So bleibt die Herkunft erhalten, auch wenn die Halle das Spiel längst abgeräumt hat.

Ob eine Charge angekommen ist, steht in der internen Sicht des Chargenpasses unter **Digitaler Zwilling**. Fehlt der Zwilling gerade, geht das
Spiel weiter, und die Halle liefert nach.

Nach einem [Rückruf](rueckruf.md) ändert sich auch dort der Status: Betroffenes ist zurückgerufen, umsonst Gesperrtes bleibt gesperrt. Chargen, die
ein Team nicht je Meldung führt, kommen nicht in den Zwilling.

Aus dem Zwilling kann der Chargenpass auch [an ein anderes System](nach-aussen.md#beispiel-der-chargenpass-geht-an-ein-anderes-system) gehen, etwa an das eines Kunden.

## Charge oder Seriennummer?

| | Gilt für | Beispiel |
|---|---|---|
| **Artikel** | alle Stücke dieser Art | Flansch F8 |
| **Charge** | die Stücke, die zusammen entstanden sind | 30 Flansche aus einer Rückmeldung |
| **Seriennummer** | genau ein Stück | dieser eine Flansch |

Auf einer Medikamentenschachtel steht beides: die Charge und eine Seriennummer für die einzelne Packung. Wo ein einzelnes Teil wenig kostet, reicht oft
die Charge. Der Digitale Produktpass der EU soll solche Angaben für viele Produkte abrufbar machen. Der Chargenpass hier zeigt nur das Prinzip.

## Gut zu wissen

- Nur gemeldete Stück werden eine Charge. Meldet ein Team einen Durchlauf in zwei Teilen, sind es zwei.
- Wird ein Auftrag getauscht, zählen die Chargen weiter. Jede nennt das Team, das sie gefertigt hat.
- Lieferanten, Strom und CO₂ sind erfunden. Der Hinweis **Spielwert** erinnert daran.
- In der Halle aufgehoben werden die letzten fünf Spiele je Raum. Eine Vorführung schreibt keine Chargen.
