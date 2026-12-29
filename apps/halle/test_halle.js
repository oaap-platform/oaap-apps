// Broker (aedes) und der echte Schiedsrichter ohne Node-RED: node test_halle.js <ordner mit node_modules> <port>. Zeilen auf der Eingabe: stumm (Puls ja, Antwort nein), tot (gar nichts), los.
const net = require("net"), path = require("path"), M = path.resolve(process.argv[2]), q = n => require(require.resolve(n, { paths: [M] }));
const BAUM = "oaap-app/t1/halle";   // so tief wie auf dem Knoten
// Spielstand: Die Dateien gibt es hier nicht.
const FRIST = process.argv[4], quelle = require("./flow/bauen.js").verteiler; if (FRIST && !quelle.includes("RUECKRUF_MS = 120000")) throw new Error("Frist nicht gefunden");     // damit ein Test nicht zwei Minuten wartet
const F = new Function("msg", "flow", "env", "node", "context", FRIST ? quelle.replace("RUECKRUF_MS = 120000", "RUECKRUF_MS = " + Number(FRIST)) : quelle);
const s = {}, flow = { get: k => s[k], set: (k, v) => { s[k] = v } }, env = { get: k => ({ THEMA: BAUM, ORDNER: "/data" })[k] }, node = { warn: x => console.log("WARN", x), error: x => console.log("FEHLER", x) };
let modus = "los";
(async () => {
  const { Aedes } = q("aedes"), br = await Aedes.createBroker(), srv = net.createServer(br.handle); await new Promise(r => srv.listen(Number(process.argv[3]), "127.0.0.1", r));
  let kette = Promise.resolve(); const raus = r => { if (r) (r[2] || []).forEach(m => raus(F({ ...m, error: { message: "ENOENT" } }, flow, env, node, {}))); if (r) (r[0] || []).forEach(m => { kette = kette.then(() => new Promise(f => br.publish({ topic: m.topic, payload: Buffer.from(m.payload), retain: !!m.retain, qos: 0 }, f))) }) };   // Reihenfolge wie bei mosquitto
  br.subscribe(BAUM + "/#", (p, fertig) => { if (modus === "los" && /^(raeume|[^/]+\/befehl\/.+)$/.test(p.topic.slice(BAUM.length + 1))) raus(F({ topic: p.topic, payload: p.payload }, flow, env, node, {})); fertig() }, () => {});
  setInterval(() => modus !== "tot" && raus(F({ takt: true }, flow, env, node, {})), 200);
  require("readline").createInterface({ input: process.stdin }).on("line", l => { modus = l.trim(); console.log("modus", modus) }).on("close", () => process.exit(0)); console.log("bereit");
})();
