// Wo die Tafel steht (static/look/lay.js). Aufruf: node test_look.mjs
import {age, frame, labelOf, lay, pick} from "./static/look/lay.js";
let bad = 0; const check = (t, ok, x = "") => { if (!ok) bad++; console.log((ok ? "  PASS  " : "  FAIL  ") + t, ok ? "" : JSON.stringify(x)); };
const S = {w: 1000, h: 600}, B = {w: 300, h: 200}, box = (l, t, r, b) => ({l, t, r, b});
check("nur Etiketten dieses Chats", labelOf("https://x/?karte=ABCDEFGHJK") === "ABCDEFGHJK" && !labelOf("https://x/?karte=abc") && !labelOf("https://x/") && !labelOf(null));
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
