// Wo die Tafel steht (static/look/lay.js). Aufruf: node test_look.mjs
import {age, assetIn, assetOf, follow, inquire, frame, labelOf, lay, pick} from "./static/look/lay.js";
let bad = 0; const check = (t, ok, x = "") => { if (!ok) bad++; console.log((ok ? "  PASS  " : "  FAIL  ") + t, ok ? "" : JSON.stringify(x)); };
const S = {w: 1000, h: 600}, B = {w: 300, h: 200}, box = (l, t, r, b) => ({l, t, r, b});
check("nur Etiketten dieses Chats", labelOf("https://x/?karte=ABCDEFGHJK") === "ABCDEFGHJK" && !labelOf("https://x/?karte=abc") && !labelOf("https://x/") && !labelOf(null));
const CHAT = new URL("https://chat.kix.knoten.example/ansehen"), E = "https://assets.kix.knoten.example/e/ABCDEFGHJK";
check("Etikett aus Assets, auch in Großbuchstaben", assetOf(E, CHAT) === E && assetOf(E.toUpperCase(), CHAT) === E);
for (const u of ["https://assets.bec.knoten.example/e/ABCDEFGHJK", "https://boese.example/e/ABCDEFGHJK", "http://assets.kix.knoten.example/e/ABCDEFGHJK", "https://a.assets.kix.knoten.example/e/ABCDEFGHJK", "https://x@assets.kix.knoten.example/e/ABCDEFGHJK",
  "https://assets.kix.knoten.example/e/ABCDEFGHJK?x=1", "https://assets.kix.knoten.example/e/ABC", "https://kix.knoten.example/e/ABCDEFGHJK", "", null]) check("wird nie gefragt: " + u, assetOf(u, CHAT) === "");
check("ein Chat ohne Mandantennamen fragt niemanden", assetOf("https://b.example/e/ABCDEFGHJK", new URL("https://a.example/")) === "");
const says = go => async (u, o) => ({ok: true, json: async () => ({go}), u, o});
check("führt hierher", await follow(E, CHAT, says("https://chat.kix.knoten.example/?karte=ABCDEFGHJK")) === "ABCDEFGHJK");
check("führt woandershin, Unsinn, Absage, kein Netz", (await Promise.all([says("https://chat.bec.knoten.example/?karte=ABCDEFGHJK"), says(7), says("quatsch"), says("https://chat.kix.knoten.example/"), async () => ({ok: false}), async () => { throw 1; }].map(f => follow(E, CHAT, f)))).every(x => x === ""));
const A = {title: "Sascha", kind: "Persona", plate: [["Rolle", "Techniker"], "x"], goes: [["Fragen", "https://personas.kix.knoten.example/c/s"], ["Böse", "javascript:alert(1)"], ["Alt", "http://x.example/"]], picture: "/a/1/bild?v=2"};
const got = await inquire(E, CHAT, async () => ({ok: true, json: async () => ({asset: A})}));
check("führt nicht hierher: das Asset selbst", got.card === "" && got.asset.title === "Sascha" && got.asset.plate.length === 1 && got.asset.picture === "https://assets.kix.knoten.example/a/1/bild?v=2", got);
check("nur Webadressen werden Knöpfe", got.asset.goes.length === 1 && got.asset.goes[0][0] === "Fragen", got.asset.goes);
check("Bild nur von dort, Unsinn gar nicht", assetIn({...A, picture: "https://boese.example/x"}, E, CHAT).picture === "" && [null, 7, {}, {title: 5}].every(x => assetIn(x, E, CHAT) === null) && assetIn({title: "x", plate: 3, goes: {}}, E, CHAT).goes.length === 0);
check("rechts vom Etikett", lay(box(400, 100, 500, 200), B, S).x === 514);
check("rechts kein Platz: links", lay(box(800, 100, 900, 200), B, S).x === 486);
const hoch = {w: 380, h: 700};
check("Hochformat: darunter", lay(box(100, 100, 280, 280), B, hoch).y === 294);
check("Hochformat, Etikett unten: darüber", lay(box(100, 400, 280, 580), B, hoch).y === 186);
check("nirgends Platz: unten, ganz im Bild", lay(box(10, 60, 370, 640), B, hoch).y === 494);
for (const [l, t] of [[-50, -50], [950, 550], [0, 550], [950, 0]]) { const p = lay(box(l, t, l + 100, t + 100), B, S); check("nie aus dem Bild " + [l, t], p.x >= 0 && p.y >= 0 && p.x + B.w <= S.w && p.y + B.h <= S.h, p); }
const F = [{code: "a", size: 5}, {code: "b", size: 9}];
check("die Tafel steht am größten", pick(F, "") === "b"); check("angetippt geht vor, solange es zu sehen ist", pick(F, "a") === "a" && pick(F, "c") === "b"); check("leer", pick([], "a") === "");
const f = frame([[0, 0], [192, 0], [192, 108], [0, 108]], {w: 1920, h: 1080}, {w: 960, h: 740});
check("Bildpunkte in Bühnenpunkte, mittig", f.l === 0 && f.r === 96 && f.t === 100 && f.b === 154, f);
check("Alter in Worten", age(0) === "gerade eben" && age(12.4) === "vor 12 Sekunden" && age(125) === "vor 2 Minuten");
console.log(bad ? bad + " Fehler" : "alles richtig"); process.exit(bad ? 1 : 0);
