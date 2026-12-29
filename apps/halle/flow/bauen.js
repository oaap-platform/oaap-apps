// Baut ../content/halle-boden.json und die Beispiel-Flows halle-vorgang, halle-rueckruf, halle-weitergabe und halle-empfaenger (RFC-0161): node bauen.js. Bei jeder Änderung FASSUNG erhöhen, sonst sieht niemand „neuer Stand“.
// Weg und Schlüssel zum Broker nimmt Node-RED aus seiner Umgebung (OAAP_MQTT_*, RFC-0162); THEMA ist beim Einrichten der Name
// der Hallen-App, die Einrichtungstür von Node-RED macht daraus ihren Themenbaum. Die Tests bekommen mit alsListe() einen
// gewöhnlichen Flow mit festem Baum.
const fs = require("fs"), path = require("path"), lies = n => fs.readFileSync(path.join(__dirname, n), "utf8").replace(/\r\n/g, "\n");
const FASSUNG = "1.15.0", THEMA = "${THEMA}", Z = "halle", k = (id, type, name, x, y, wires, rest = {}) => ({ id, type, z: Z, name, x, y, wires, ...rest });
const fn = (id, name, func, x, y, wires) => k(id, "function", name, x, y, wires, { func, outputs: wires.length, timeout: 0, noerr: 0, initialize: "", finalize: "", libs: [] });
const takt = (id, name, y, sek, wires) => k(id, "inject", name, 140, y, wires, { props: [{ p: "takt", v: "true", vt: "bool" }], repeat: String(sek), crontab: "", once: true, onceDelay: 0.5, topic: "" });
// Dieselben Regeln je Raum: schiedsrichter.js und vorfuehrung.js sehen nur flow und env ihres Raums.
const verteiler = `const spiel = (msg, flow, env) => {\n${lies("funktionen/schiedsrichter.js")}};\nconst spieler = (sicht, karte, g) => {\n${lies("funktionen/spieler.js")}};\n${lies("funktionen/verteiler.js").replace("{ SIMULATION }", () => `{\n${lies("funktionen/simulation.js")}}`)}`;
const vorfuehrung = `const einer = (flow, env, context) => {\n${lies("funktionen/vorfuehrung.js")}};
return [Object.values(flow.get('RAEUME') || {}).flatMap(r => einer({ get: k => r.spiel[k] }, { get: () => env.get('THEMA') + '/' + r.id + '/' }, { get: () => r.vor, set: (k, v) => { r.vor = v; } }) || [])];\n`;
const nodes = [
  { id: "h-broker", type: "mqtt-broker", name: "OAAP-Broker", broker: "${OAAP_MQTT_HOST}", port: "${OAAP_MQTT_PORT}", tls: "", clientid: "", autoConnect: true, usetls: false, credentials: { user: "${OAAP_MQTT_USER}", password: "${OAAP_MQTT_PASSWORD}" }, protocolVersion: "5", keepalive: "30", cleansession: true, autoUnsubscribe: true },
  { id: "h-base", type: "ui-base", name: "Halle", path: "/dashboard", appIcon: "", includeClientData: true, acceptsClientConfig: ["ui-notification", "ui-control", "ui-template"], showPathInSidebar: false, headerContent: "page", navigationStyle: "none", titleBarStyle: "hidden", showReconnectNotification: true, notificationDisplayTime: 5, showDisconnectNotification: true, allowInstall: false },
  { id: "h-theme", type: "ui-theme", name: "dunkel", colors: { surface: "#182028", primary: "#0094ce", bgPage: "#0b0f13", groupBg: "#0b0f13", groupOutline: "#0b0f13" }, sizes: { density: "default", pagePadding: "0px", groupGap: "0px", groupBorderRadius: "0px", widgetGap: "0px" } },
  { id: "h-page", type: "ui-page", name: "Halle", ui: "h-base", path: "/halle", icon: "factory", layout: "grid", theme: "h-theme", breakpoints: [{ name: "Default", px: "0", cols: "12" }], order: 1, className: "", visible: "true", disabled: "false" },
  { id: "h-group", type: "ui-group", name: "Halle", page: "h-page", width: "12", height: "1", order: 1, showTitle: false, className: "", visible: "true", disabled: "false", groupType: "default" },
  k("h-ein", "mqtt in", "Befehle", 140, 100, [["h-richter"]], { topic: THEMA + "/+/befehl/#", qos: "1", datatype: "auto-detect", broker: "h-broker", nl: false, rap: true, rh: "2", inputs: 0 }),
  k("h-liste", "mqtt in", "Räume", 140, 60, [["h-richter"]], { topic: THEMA + "/raeume", qos: "1", datatype: "auto-detect", broker: "h-broker", nl: false, rap: true, rh: "0", inputs: 0 }),
  takt("h-takt", "alle 200 ms", 160, 0.2, [["h-richter"]]),
  fn("h-richter", "Räume und Schiedsrichter", verteiler, 380, 120, [["h-aus"], ["h-anzeige"], ["h-lies"], ["h-schreib"], ["h-weg"]]),
  fn("h-anzeige", "Bild je Raum", lies("funktionen/anzeige.js"), 640, 160, [["h-bild"]]),
  k("h-lies", "file in", "Spielstand lesen", 640, 200, [["h-richter"]], { filename: "filename", filenameType: "msg", format: "utf8", chunk: false, sendError: false, encoding: "none", allProps: true }),
  k("h-keiner", "catch", "kein Spielstand", 140, 200, [["h-richter"]], { scope: ["h-lies"], uncaught: false }),
  k("h-schreib", "file", "Spielstand schreiben", 650, 230, [[]], { filename: "filename", filenameType: "msg", appendNewline: false, createDir: false, overwriteFile: "true", encoding: "none" }),
  k("h-weg", "file", "Spielstand löschen", 650, 260, [[]], { filename: "filename", filenameType: "msg", appendNewline: false, createDir: false, overwriteFile: "delete", encoding: "none" }),
  k("h-nichts", "catch", "war schon weg", 140, 240, [[]], { scope: ["h-weg"], uncaught: false }),
  k("h-aus", "mqtt out", "Zustand, Ergebnis, Logbuch", 660, 100, [], { topic: "", qos: "1", retain: "", respTopic: "", contentType: "", userProps: "", correl: "", expiry: "", broker: "h-broker" }),
  k("h-bild", "ui-template", "Hallenbild", 850, 160, [["h-anzeige"]], { group: "h-group", page: "", ui: "", order: 1, width: "12", height: "1", head: "", format: lies("halle.vue"), storeOutMessages: true, passthru: false, resendOnRefresh: true, templateScope: "local", className: "" }),
  takt("h-vtakt", "jede halbe Sekunde", 300, 0.5, [["h-vor"]]),
  fn("h-vor", "Vorführung", vorfuehrung, 380, 300, [["h-vaus"]]),
  k("h-vaus", "mqtt out", "künstliche Befehle", 640, 300, [], { topic: "", qos: "1", retain: "false", respTopic: "", contentType: "", userProps: "", correl: "", expiry: "", broker: "h-broker" })];
const inhalt = {
  content: "oaap.content/1", type: "nodered-flow", id: "halle-boden", version: FASSUNG, title: "Workshop-Halle: Boden, Maschinen, Aufträge",
  summary: "Zeigt die Halle als Dashboard und entscheidet, ob ein Befehl gilt.",
  params: { THEMA: { kind: "word", label: "Instanz der Hallen-App" }, ORDNER: { kind: "text", label: "Ordner für den Spielstand", default: "/data" } },
  body: { label: "Halle", info: "Kommt mit der App Workshop-Halle. Von Hand geändert, wird dieser Reiter nie mehr ersetzt.", mqtt_trees: { THEMA: ["read", "write"] },
    nodes: nodes.filter(n => n.z).map(({ z, ...n }) => n), configs: nodes.filter(n => !n.z) },
};
// RFC-0166 §8, das Beispiel: Ein fertiger Auftrag der Halle eröffnet einen Vorgang. Niemand fragt danach, keine KI läuft mit.
const beispiel = {
  content: "oaap.content/1", type: "nodered-flow", id: "halle-vorgang", version: "1.0.0", title: "Workshop-Halle: Vorgang je fertigem Auftrag",
  summary: "Hört auf das Ereignis „Ein Auftrag der Halle ist fertig“ und legt dafür einen Vorgang an.",
  params: { EINGANG: { kind: "word", label: "Bereich der Vorgänge", default: "eingang" } },
  body: { label: "Halle: Vorgang je Auftrag", info: "Beispiel der App Workshop-Halle. Jeder fertige Auftrag wird ein Vorgang; zum Ändern gedacht.",
    nodes: [k("v-ein", "oaap event in", "Auftrag fertig", 140, 80, [["v-text"]], { eventType: "app.halle.order.finished.v1", every: 5 }),
      fn("v-text", "Vorgang daraus", lies("funktionen/vorgang.js"), 360, 80, [["v-aus"]]),
      k("v-aus", "oaap case", "Vorgang eröffnen", 580, 80, [[]], { mode: "submit", title: "", queue: "" }),
      k("v-fehler", "catch", "nicht angelegt", 360, 140, [["v-sag"]], { scope: ["v-aus"], uncaught: false }),
      k("v-sag", "debug", "Grund ins Protokoll", 580, 140, [], { active: true, tosidebar: true, console: true, tostatus: false, complete: "error", targetType: "msg", statusVal: "", statusType: "auto" })].map(({ z, ...n }) => n), configs: [] },
};
// RFC-0168 §6: Ein Rückruf eröffnet je betroffenem Team einen Vorgang in dessen Bereich.
const rueckruf = {
  content: "oaap.content/1", type: "nodered-flow", id: "halle-rueckruf", version: "1.0.0", title: "Workshop-Halle: Vorgang je Team beim Rückruf",
  summary: "Hört auf das Ereignis „Ein Lieferant ruft Material zurück“ und legt für jedes betroffene Team einen Vorgang in seinem Bereich an.",
  params: { BEREICH: { kind: "word", label: "Anfang der Bereichskennung, dahinter kommen Bindestrich und Teamnummer", default: "halle-team" }, RAUM: { kind: "word", label: "Kennung des Raums oder alle", default: "alle" } },
  body: { label: "Halle: Vorgang je Rückruf", info: "Beispiel der App Workshop-Halle. Jedes betroffene Team bekommt einen Vorgang; zum Ändern gedacht.",
    nodes: [k("r-ein", "oaap event in", "Rückruf beginnt", 140, 80, [["r-text"]], { eventType: "app.halle.recall.started.v1", every: 5 }),
      fn("r-text", "Je Team ein Vorgang", lies("funktionen/rueckruf.js"), 360, 80, [["r-aus"]]),
      k("r-aus", "oaap case", "Vorgang eröffnen", 580, 80, [[]], { mode: "submit", title: "", queue: "" }),
      k("r-fehler", "catch", "nicht angelegt", 360, 140, [["r-sag"]], { scope: ["r-aus"], uncaught: false }),
      k("r-sag", "debug", "Grund ins Protokoll", 580, 140, [], { active: true, tosidebar: true, console: true, tostatus: false, complete: "error", targetType: "msg", statusVal: "", statusType: "auto" })].map(({ z, ...n }) => n), configs: [] },
};
// RFC-0168 §8, Stufe 4: Jede Charge geht als JSON an ein Ziel, das die Verwaltung zuordnet; der zweite Reiter spielt den Empfänger.
const sag = (id, y, von) => [k(id + "-f", "catch", "Fehler", 140, y, [[id]], { scope: von, uncaught: false }), k(id, "debug", "Grund ins Protokoll", 360, y, [], { active: true, tosidebar: true, console: true, tostatus: false, complete: "error", targetType: "msg", statusVal: "", statusType: "auto" })];
const warte = (id, name, y, wires) => k(id, "delay", name, 1010, y, wires, { pauseType: "delayv", timeout: "5", timeoutUnits: "seconds", rate: "1", nbRateUnits: "1", rateUnits: "second", randomFirst: "1", randomLast: "5", randomUnits: "seconds", drop: false, allowrate: false, outputs: 1 });
const zwilling = (id, name, x, y, wires) => k(id, "oaap twin", name, x, y, wires, { operation: "query", objectType: "", fields: "", limit: "" });
const weiter = {
  content: "oaap.content/1", type: "nodered-flow", id: "halle-weitergabe", version: "1.0.0", title: "Workshop-Halle: Chargenpass weitergeben",
  summary: "Hört auf das Ereignis „Eine Charge ist entstanden“, liest ihren öffentlichen Teil aus dem Zwilling und schickt ihn als JSON an das zugeordnete Ziel.",
  params: { RAUM: { kind: "word", label: "Kennung des Raums oder alle", default: "alle" }, PFAD: { kind: "text", label: "Pfad beim Empfänger", default: "/chargenpass" } },
  body: { label: "Halle: Chargenpass weitergeben", info: "Beispiel der App Workshop-Halle. Weitergegeben wird nur, was auch ein Kunde sähe; zum Ändern gedacht.",
    nodes: [k("w-ein", "oaap event in", "Neue Charge", 120, 80, [["w-suche"]], { eventType: "app.halle.batch.recorded.v1", every: 5 }),
      fn("w-suche", "Einmal je Charge", lies("funktionen/weiter-suche.js"), 300, 80, [["w-frage"]]),
      fn("w-frage", "Öffentlicher Teil", lies("funktionen/weiter-frage.js"), 480, 80, [["w-lies"]]),
      zwilling("w-lies", "Zwilling lesen", 660, 80, [["w-sammeln"]]),
      fn("w-sammeln", "Pass zusammensetzen", lies("funktionen/weiter-sammeln.js"), 480, 160, [["w-lies"], ["w-senden"], ["w-warten"]]),
      fn("w-senden", "An das Ziel", lies("funktionen/weiter-senden.js"), 660, 200, [["w-http"], ["w-warten"]]),
      k("w-http", "http request", "Senden", 830, 200, [["w-antwort"]], { method: "use", ret: "txt", paytoqs: "ignore", url: "", tls: "", persist: false, proxy: "", insecureHTTPParser: false, authType: "", senderr: false, headers: [] }),
      fn("w-antwort", "Angekommen?", lies("funktionen/weiter-antwort.js"), 1000, 200, [["w-warten"]]),
      k("w-fehlt", "catch", "Zwilling antwortet nicht", 480, 280, [["w-warten"]], { scope: ["w-lies"], uncaught: false }),
      fn("w-warten", "Später noch einmal", lies("funktionen/weiter-warten.js"), 800, 280, [["w-neu"], ["w-noch"]]),
      warte("w-neu", "warten, neu lesen", 260, [["w-frage"]]), warte("w-noch", "warten, neu senden", 300, [["w-senden"]]),
      ...sag("w-sag", 360, ["w-antwort", "w-sammeln"])].map(({ z, ...n }) => n), configs: [] },
};
const hin = (id, method, name, y, wires) => k(id, "http in", name, 160, y, wires, { url: "/dienst/chargenpass", method, upload: false, swaggerDoc: "" });
const empfang = {
  content: "oaap.content/1", type: "nodered-flow", id: "halle-empfaenger", version: "1.0.0", title: "Workshop-Halle: Beispiel-Empfänger für Chargenpässe",
  summary: "Spielt das andere System: nimmt Chargenpässe an und zeigt sie angemeldeten Personen auf einer einfachen Seite.", params: {},
  body: { label: "Kunde: Wareneingang", info: "Beispiel der App Workshop-Halle. Steht für das System eines Kunden; die Seite ist /dienst/chargenpass dieser Node-RED-Instanz.",
    nodes: [hin("e-post", "post", "Pass annehmen", 80, [["e-pruefen"]]), fn("e-pruefen", "Prüfen und merken", lies("funktionen/empfang-post.js"), 400, 80, [["e-aus"]]),
      hin("e-get", "get", "Seite", 140, [["e-seite"]]), fn("e-seite", "Was angekommen ist", lies("funktionen/empfang-seite.js"), 400, 140, [["e-aus"]]),
      k("e-aus", "http response", "Antwort", 620, 110, [], { statusCode: "", headers: {} })].map(({ z, ...n }) => n), configs: [] },
};
const alsListe = (baum, ordner) => [{ id: Z, type: "tab", label: "Halle", env: [{ name: "THEMA", value: baum, type: "str" }, { name: "ORDNER", value: ordner, type: "str" }] },
  ...nodes.map(({ credentials, ...n }) => n.topic ? { ...n, topic: n.topic.replace("${THEMA}", baum) } : { ...n })];
module.exports = { verteiler, vorfuehrung, inhalt, beispiel, rueckruf, weiter, empfang, alsListe };
if (require.main === module) for (const i of [inhalt, beispiel, rueckruf, weiter, empfang]) fs.writeFileSync(path.join(__dirname, `../content/${i.id}.json`), JSON.stringify(i, null, 1) + "\n");
