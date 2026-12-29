# Knoten der Plattform

In der Palette gibt es die Gruppe **OAAP**. Ihre Knoten sprechen mit der
Plattform, ohne dass Du einen Schlüssel einträgst: Die Plattform gibt der
Instanz ihre Türen selbst.

| Knoten | Wozu |
|---|---|
| **oaap case** | einen Vorgang eröffnen, z. B. bei einer Störung; oder die Eingänge lesen |
| **oaap twin** | Objekte im digitalen Zwilling lesen und schreiben |
| **oaap event out** | ein Ereignis an andere Apps des Mandanten senden |
| **oaap event in** | Ereignisse empfangen, die dieser Instanz zustehen |
| **oaap ai** | ein Sprachmodell fragen |
| **oaap mcp** | ein Werkzeug an einem MCP-Gateway rufen |

## Vorgänge

Jede Instanz darf Vorgänge eröffnen. Gib dem Knoten einen Titel (oder
`msg.topic`), den Inhalt in `msg.payload` und, wenn Du willst, einen Eingang.
Zurück kommt die Nummer des Vorgangs.

## Zwilling und Ereignisse: Rechte je Instanz

Welche Typen eine Node-RED-Instanz im Zwilling lesen oder schreiben darf und
welche Ereignisse sie senden oder empfangen darf, legt die **Verwaltung je
Instanz** fest. Eine Instanz für die Halle braucht andere Typen als eine für
den Einkauf. Ohne Vergabe antwortet der Zwilling mit 403, und der Knoten
zeigt den Satz rot an.

Eigene Ereignistypen einer Instanz beginnen mit
`app.nodered.<instanz>.`, zum Beispiel
`app.nodered.inv1flows.alarm.raised.v1`. Wie die Verwaltung sie vergibt:
[Einrichten](einrichten.md#rechte-je-instanz).

## MQTT mit anderen Apps (ab 0.6.0)

Manche Apps haben einen eigenen MQTT-Bereich, zum Beispiel die Workshop-Halle.
Gibt die Verwaltung ihn frei ([Einrichten](einrichten.md#rechte-je-instanz)),
erreichst Du ihn mit den MQTT-Knoten von Node-RED. Lege dazu **einen**
MQTT-Broker an und trage die Werte genau so ein, Node-RED setzt sie selbst ein:

| Feld | Wert |
|---|---|
| Server | `${OAAP_MQTT_HOST}` |
| Port | `${OAAP_MQTT_PORT}` |
| TLS | aus |
| Client-ID | leer lassen |
| Benutzername | `${OAAP_MQTT_USER}` |
| Passwort | `${OAAP_MQTT_PASSWORD}` |

Welche Themen freigegeben sind, steht in der Variablen `OAAP_MQTT_GRANTS`.
Benutze feste Themen: Eine Nummer gehört in die Nachricht, nicht ins Thema.
Eine Nachricht darf höchstens 256 KB groß sein, sonst trennt der Broker die
Verbindung.

## KI und MCP: im Auftrag einer Person

Ein Sprachmodell oder ein MCP-Werkzeug ruft der Knoten **mit den Rechten der
Person, die den Flow angestoßen hat**. Dazu beginnt der Flow mit
**HTTP-in**: Du öffnest seine Adresse angemeldet über die Plattform, und der
Knoten reicht Deine Anmeldung weiter. Eine Anmeldung gilt dafür fünf
Minuten.

Ein Flow ohne Person, etwa nach Zeitplan, bekommt kein MCP. Ein
Sprachmodell bekommt er nur, wenn die Verwaltung der Instanz eine
**Destination ki** zuordnet; der Schlüssel dazu bleibt auf der Plattform.

## Daten an ein anderes System schicken (ab 0.9.0)

Ordnet die Verwaltung der Instanz eine **Destination ziel** zu, steht deren
Adresse in der Variablen `OAAP_DESTINATION_ZIEL_URL`. Ein Function-Knoten
liest sie mit `env.get("OAAP_DESTINATION_ZIEL_URL")`, setzt daraus `msg.url`,
und der Knoten **http request** schickt dorthin. Adresse und Zugangsdaten des
anderen Systems bleiben auf der Plattform und stehen nie im Flow. Ist kein
Ziel zugeordnet, ist die Variable leer. Beispiel: „Chargenpass weitergeben“
der Workshop-Halle.
