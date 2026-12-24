# Die Hilfe vorführen (Drehbuch)

Dieses Blatt steht absichtlich nicht in der Hilfe: Sonst fände die Suche das Drehbuch und die KI läse die erwarteten Antworten mit.

Dieselben Texte, drei Wege, alle im Chat. Niemand hat die Seiten von Hand kopiert, sie kommen mit der Hallen-App.

## Vorher einrichten

1. Der Mandant hat die App **Hilfe**. Nach dem Einspielen der Halle braucht sie etwa eine halbe Minute.
2. Im MCP-Gateway stehen in der Sicht `halle` die Werkzeuge `help_search`, `help_read`, `help_topics` und `help_products`.
   Von selbst kommen sie nur in Sichten, die es gab, als das Gateway die Hilfe zum ersten Mal sah. Sonst einmal von Hand freigeben:
   `docker exec <mcp-gateway> python3 /srv/app.py view add halle <hilfe> help_search --effect read`, ebenso für die drei anderen.
3. Die Halle läuft als **Produktion**. Aus einer Test-Instanz sieht nur die Verwaltung (`keyuser`, `admin`) die Seiten,
   Teilnehmer nicht.

## 1. Eine Seite zeigen, ohne KI

Im Chat unten in der Leiste **Hilfe & Wiki** öffnen, **Workshop-Halle** wählen, dann **Die Hallenanzeige lesen**.
**Original öffnen** führt in die Hilfe-App.

## 2. Suchen, ohne KI

Im selben Fenster in das Suchfeld eingeben. Ist eine Hilfe offen, sucht es nur dort.

| Suchen | Was man daran sieht |
|---|---|
| `Höchstmenge` | derselbe Begriff auf mehreren Seiten, je Seite ein Treffer |
| `Fußboden` | nur Seiten über das Vorbild |
| `Fahrzeuge` | Treffer in beiden Hilfen, zur Halle und zum Vorbild |
| `Roboterauto` | kein Treffer: Die Suche findet Wörter, keine Bedeutung. Guter Übergang zur KI |

Wer nach Produkt und Typ filtern will, sucht in der Hilfe-App.

## 3. Die KI fasst zusammen

Bei einer offenen Seite **Dazu fragen** klicken oder den Assistenten **Halle** öffnen:

- „Fasse in fünf Sätzen zusammen, was die Elbfabrik ist. Nenne die Quellen.“
- „Welche Demonstratoren der Elbfabrik haben mit Transport zu tun? Mach eine Tabelle.“
- „Was ist beim Fußboden der Elbfabrik anders als beim Boden unserer Halle?“
- „Erklär mir die Hallenanzeige in drei Sätzen.“

Danach einen genannten Verweis öffnen und zeigen, dass die Aussage dort steht.

## 4. Zeigen, dass die KI nicht rät

„Was kostet eine Führung durch die Elbfabrik?“ Die Hilfe kennt keinen Preis, und die KI soll genau das sagen.

## Warum das zählt

Ohne die Hilfe hielt derselbe Assistent bei der Messung die Elbfabrik für unsere simulierte Halle und nannte Spielstände als Quelle.
Mit der Hilfe nannte er Fraunhofer IFF, Fläche, Eröffnung und die Quellen.

## Gemessen

24.12.2026 auf `oaap-test`, je Frage ein Lauf, 8 bis 13 Sekunden. Antworten einer KI fallen nicht jedes Mal gleich aus: vorher mit
dem Modell des Workshops ausprobieren.
