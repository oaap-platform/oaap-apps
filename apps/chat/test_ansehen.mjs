// Die Kameraseite /ansehen und das große Etikett in Chrome, mit künstlicher Kamera und dem echten Server (test_place.py).
// Aufruf: node test_ansehen.mjs   (braucht Chrome; Bilder in $BILDER, wenn gesetzt)
import {spawn, spawnSync} from "node:child_process";
import {mkdtempSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createInterface} from "node:readline";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe", HERE = import.meta.dirname, nap = ms => new Promise(r => setTimeout(r, ms));
let bad = 0, port = 9500 + Math.floor(Math.random() * 300);
const check = (t, ok, x = "") => { if (!ok) bad++; console.log((ok ? "  PASS  " : "  FAIL  ") + t, ok ? "" : JSON.stringify(x)); };
const srv = spawn(process.platform === "win32" ? "py" : "python3", [...(process.platform === "win32" ? ["-3"] : []), join(HERE, "test_place.py")], {env: {...process.env, CHAT_TEST_KEEP: "1", PYTHONIOENCODING: "utf-8"}, stdio: ["pipe", "pipe", "inherit"]});
const lines = createInterface({input: srv.stdout}); let ready, answer = [];
const up = new Promise(r => { ready = r; });
lines.on("line", l => { if (l.startsWith("BEREIT ")) ready(JSON.parse(l.slice(7))); else if (l.startsWith("ok ")) answer.shift()?.(+l.split(" ")[2]); });
const tell = z => new Promise(r => { answer.push(r); srv.stdin.write(z + "\n"); });
const D = await up, W = 1280, H = 720, PC = new URL(D.base).port, PA = 8700 + Math.floor(Math.random() * 200);
// 0.56.0 (RFC-0167): die echte App Assets daneben, beide unter dem Namen eines Mandanten
const AS = join(HERE, "..", "assets"), PY = process.platform === "win32" ? ["py", ["-3"]] : ["python3", []], lager = mkdtempSync(join(tmpdir(), "assets-"));
const assets = spawn(PY[0], [...PY[1], join(AS, "app.py")], {env: {...process.env, PORT: PA, ASSETS_DATA_DIR: lager, OAAP_INSTANCE_NAMES: `http://assets.kix.localhost:${PA},http://chat.kix.localhost:${PC}`}, stdio: ["ignore", "ignore", "inherit"]});
const frage = async (path, form) => { const r = await fetch(`http://127.0.0.1:${PA}${path}`, {method: "POST", redirect: "manual", body: new URLSearchParams(form), headers: {"X-OAAP-User-Id": "k", "X-OAAP-User": "k", "X-OAAP-Roles": "keyuser"}}); return [r.headers.get("location"), await r.text()]; };
for (let i = 0; i < 50; i++) { try { await fetch(`http://127.0.0.1:${PA}/healthz`); break; } catch { await nap(100); } }
for (const [name, ziel] of [["a1", `http://chat.kix.localhost:${PC}/?karte=${D.k1}`], ["a2", `http://assets.kix.localhost:${PA}/healthz`]]) {
  const [wo] = await frage("/neu", name === "a1" ? {title: name, kind: "Maschine", at0: "Öffnen", au0: ziel} : {title: "Sascha", kind: "Persona", plate: "Rolle: Servicetechniker", at0: "Sascha fragen", au0: ziel}), [, blatt] = await frage("/blatt", {a: wo.split("/")[2].split("?")[0], s: "wand40"});
  const adresse = `HTTP://ASSETS.KIX.LOCALHOST:${PA}/E/` + blatt.match(/\b[2-9A-HJKMNP-Z]{10}\b/)[0];
  if (name === "a2") await fetch(`http://127.0.0.1:${PA}/a/${wo.split("/")[2].split("?")[0]}/bild`, {method: "POST", body: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 220"><rect x="30" y="60" width="40" height="150" fill="#c33"/><circle cx="50" cy="35" r="25" fill="#fc9"/></svg>`, headers: {"Content-Type": "image/svg+xml", "X-OAAP-User-Id": "k", "X-OAAP-User": "k", "X-OAAP-Roles": "keyuser"}});
  D.codes[name] = matrix(adresse);
}
D.codes.a3 = matrix(`HTTP://ASSETS.KIX.LOCALHOST:${PA}/E/2222222222`);
function matrix(adresse){
  return JSON.parse(spawnSync(PY[0], [...PY[1], "-c", "import sys,json;sys.path.insert(0,sys.argv[1]);import etikett;print(json.dumps([[int(v) for v in z] for z in etikett.matrix(sys.argv[2])]))", AS, adresse], {encoding: "utf8"}).stdout);
}
// Standbild: jede Matrix mit Kantenlänge s an (x, y), rundum weiß
function film(list){
  const y = Buffer.alloc(W * H, 120);
  for (const [name, x0, y0, s] of list) { const m = D.codes[name], n = m.length, q = s / n * 4;
    for (let y1 = Math.round(y0 - q); y1 < y0 + s + q; y1++) for (let x1 = Math.round(x0 - q); x1 < x0 + s + q; x1++) {
      if (x1 < 0 || y1 < 0 || x1 >= W || y1 >= H) continue; const r = Math.floor((y1 - y0) / s * n), c = Math.floor((x1 - x0) / s * n);
      y[y1 * W + x1] = r >= 0 && c >= 0 && r < n && c < n && m[r][c] ? 25 : 235; } }
  const uv = Buffer.alloc(W * H / 2, 128), f = Buffer.concat([Buffer.from("FRAME\n"), y, uv]);
  return Buffer.concat([Buffer.from(`YUV4MPEG2 W${W} H${H} F10:1 Ip A1:1 C420jpeg\n`), f, f, f]);
}
async function browser(name, list, size, run, path = "/ansehen"){
  const dir = mkdtempSync(join(tmpdir(), "look-")), file = join(dir, "k.y4m"), dp = port++; writeFileSync(file, film(list));
  const p = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${dp}`, `--user-data-dir=${join(dir, "p")}`, `--window-size=${size}`, "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${file}`, "about:blank"], {stdio: "ignore"});
  try {
    let t; for (let i = 0; i < 100 && !t; i++) { await nap(150); try { t = (await (await fetch(`http://127.0.0.1:${dp}/json`)).json()).find(x => x.type === "page"); } catch {} }
    const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.addEventListener("open", r)); let id = 0; const wait = new Map(), sent = [];
    ws.addEventListener("message", e => { const m = JSON.parse(e.data); wait.get(m.id)?.(m);
      if (m.method === "Network.requestWillBeSent") sent.push(m.params.request);
      if (m.method === "Runtime.exceptionThrown") check(name + ": keine Ausnahme", false, m.params.exceptionDetails.exception?.description);
      if (m.method === "Log.entryAdded" && m.params.entry.level === "error" && !(name.startsWith("assets") && /\/e\//.test(m.params.entry.text + m.params.entry.url)) && !/40[49]|50[23]/.test(m.params.entry.text)) check(name + ": kein Fehler in der Konsole", false, m.params.entry.text + " " + m.params.entry.url); });
    const send = (method, params = {}) => new Promise(r => { wait.set(++id, r); ws.send(JSON.stringify({id, method, params})); });
    const js = async x => { const r = await send("Runtime.evaluate", {expression: x, awaitPromise: true, returnByValue: true}); if (r.result.exceptionDetails) throw new Error(name + ": " + r.result.exceptionDetails.exception?.description + " in " + x); return r.result.result.value; };
    const until = async (x, s = 15) => { for (let i = 0; i < s * 10; i++) { try { if (await js(x)) return true; } catch (e) { if (i > s * 9) throw e; } await nap(100); } return false; };
    const pic = async n => { if (process.env.BILDER) writeFileSync(join(process.env.BILDER, n + ".png"), Buffer.from((await send("Page.captureScreenshot")).result.data, "base64")); };
    for (const x of ["Runtime", "Log", "Page", "Network"]) await send(x + ".enable");
    const [w, h] = size.split(",").map(Number); await send("Emulation.setDeviceMetricsOverride", {width: w, height: h, deviceScaleFactor: 1, mobile: w < 600});
    const wer = {"X-OAAP-User-Id": path === "/" ? "id-carl" : "id-anna", "X-OAAP-User-Assertion": path === "/" ? "ZS-carl-9" : "ZS-anna-9", "X-OAAP-Roles": path === "/" ? "user,tenant_admin" : "user", "X-OAAP-Display-Name": "Anna%20Test"};
    // Zwischen zwei Apps kämen Zusatzköpfe des Browsers einer Vorfrage gleich; dort hängt sie der Prüfstand unterwegs an, wie die Plattform
    if (name.startsWith("assets")) { await send("Fetch.enable", {patterns: [{urlPattern: "*"}]});
      ws.addEventListener("message", e => { const m = JSON.parse(e.data); if (m.method === "Fetch.requestPaused") send("Fetch.continueRequest", {requestId: m.params.requestId, headers: Object.entries({...m.params.request.headers, ...wer, "X-OAAP-User": "anna"}).map(([name, value]) => ({name, value}))}); });
    } else await send("Network.setExtraHTTPHeaders", {headers: wer});
    await send("Page.addScriptToEvaluateOnNewDocument", {source: "{const n=performance.now.bind(performance);window.VOR=0;performance.now=()=>n()+VOR*1000}"});
    await send("Page.navigate", {url: (name.startsWith("assets") ? `http://chat.kix.localhost:${PC}` : D.base) + path});
    if (path === "/ansehen") check(name + ": Seite bereit", await until("document.documentElement.dataset.ready==='1'"));
    await run({js, until, pic, send, sent, go: () => js("document.getElementById('go').click()")});
  } finally { p.kill(); await nap(400); try { rmSync(dir, {recursive: true, force: true}); } catch {} }
}
const T = i => `document.getElementById("${i}").textContent`, shown = i => `!document.getElementById("${i}").hidden`, click = i => `document.getElementById("${i}").click()`;
const posts = (sent, end) => sent.filter(r => r.method === "POST" && r.url.endsWith(end));
await Promise.all([
  browser("eins", [["k1", 300, 220, 220], ["fremd", 950, 60, 120]], "1100,760", async ({js, until, pic, sent, go}) => {
    check("vor dem Tippen keine Kamera", await js("!document.getElementById('v').srcObject")); await go();
    check("Tafel mit Werten", await until(T("bbody") + ".includes('Störung')"), await js("document.body.innerText")); check("Titel", await js(T("btitle")) === "Platz 1000");
    const n = await js("document.querySelectorAll('dd')[1].textContent"); check("Werte erneuern sich", await until(`document.querySelectorAll('dd')[1].textContent!=='${n}'`, 6), n);
    const g = await js("(()=>{const b=document.getElementById('board').getBoundingClientRect(),m=document.querySelector('.mark.on').getBoundingClientRect();return [b.left-m.right,b.right,innerWidth]})()"); check("rechts neben dem Etikett, ganz zu sehen", g[0] >= 0 && g[0] < 40 && g[1] <= g[2], g);
    check("der fremde Code bekommt keinen Rahmen", await js("document.querySelectorAll('.mark').length") === 1); await pic("tafel");
    await nap(3000); check("ein Etikett, viele Bilder: einmal nachgeschlagen", posts(sent, "/api/board/find").length === 1);
    const all = sent.filter(r => r.method === "POST"), keys = new Set(all.flatMap(r => Object.keys(JSON.parse(r.postData || "{}"))));
    check("kein Bild geht hinaus, nur Code und Assistent", all.every(r => (r.postData || "").length < 120) && [...keys].sort().join() === "assistant,card,seen", [...keys]);
    check("kein Weg zu einem fremden Server, kein Code in einer Adresse", sent.every(r => r.url.startsWith(D.base) && !r.url.includes(D.k1)), sent.map(r => r.url));
    await js(click("board")); check("Tippen hält fest: Kamera aus, Standbild, Knöpfe", await js("!document.getElementById('v').srcObject && !document.getElementById('still').hidden && !document.getElementById('acts').hidden"));
    const m = await js("document.querySelectorAll('dd')[1].textContent"); check("… die Werte laufen weiter", await until(`document.querySelectorAll('dd')[1].textContent!=='${m}'`, 6)); await pic("festgehalten");
    await js("VOR=601"); check("zehn Minuten ohne Berührung: Schluss mit einem Satz", await until(shown("start"), 4) && (await js(T("startsay"))).includes("Zehn Minuten")); const k = sent.length; await nap(3000); check("… und keine Abfrage mehr", sent.length === k);
    await go(); await until(shown("board")); await js(click("board")); const s0 = await tell("stand"); await js(click("ask"));
    check("„Assistent fragen“ öffnet den Chat an diesem Ort", await until("location.pathname==='/' && document.body.innerText.includes('Platz 1000')"), await js("location.href")); check("… ohne Code in der Adresse, ohne zweiten Scan zu zählen", !(await js("location.href")).includes("karte"));
    check("… das letzte Gespräch oder ein neues, nur mit dem Assistenten der Tafel", await until("[...document.querySelectorAll('#plpick button')].map(b=>b.textContent.split(':')[0].split(' (')[0]).join('|')==='Weitermachen|Neues Gespräch mit Tafel'"), await js("document.getElementById('plpick').innerText"));
    await js("[...document.querySelectorAll('#plpick button')].at(-1).click()");
    check("… mit dem Assistenten der Tafel", await until("current() && current().id==='tafel'"), await js("current() && current().id")); check("… und von dort zurück zur Tafel", await until(shown("placeboard"))); await pic("chat");
    await js(click("placeboard")); check("„Tafel zeigen“ zeigt sie gleich, ohne Kamera", await until("location.pathname==='/ansehen' && document.body.innerText.includes('Störung') && !document.getElementById('v').srcObject"), await js("document.body.innerText"));
    check("… gezählt wurde dabei nichts", JSON.parse(posts(sent, "/api/board/find").at(-1).postData).seen === true, s0);
  }),
  browser("telefon", [["k1", 540, 260, 200]], "390,780", async ({js, until, pic, go}) => {
    await go(); check("Telefon: Tafel steht ganz im Bild", await until(T("bbody") + ".includes('Störung')") && (await nap(400), await js("(()=>{const b=document.getElementById('board').getBoundingClientRect(),s=document.getElementById('stage').getBoundingClientRect();return b.left>=0&&b.right<=innerWidth&&b.top>=s.top&&b.bottom<=s.bottom})()")), await js("(()=>{const b=document.getElementById('board').getBoundingClientRect(),s=document.getElementById('stage').getBoundingClientRect();return [b.left,b.right,b.top,b.bottom,s.top,s.bottom,innerWidth]})()")); await pic("telefon");
  }),
  browser("quer", [["k1", 540, 260, 200]], "780,360", async ({js, until, go}) => {
    await go(); await until(T("bbody") + ".includes('Störung')"); await js(click("board"));
    check("Telefon quer, festgehalten: Tafel ganz auf der Bühne, sofort", await js("(()=>{const b=document.getElementById('board').getBoundingClientRect(),s=document.getElementById('stage').getBoundingClientRect();return b.top>=s.top&&b.bottom<=s.bottom&&b.left>=0&&b.right<=innerWidth})()"));
  }),
  browser("zwei", [["k1", 150, 200, 260], ["k2", 900, 250, 150]], "1100,760", async ({js, until, pic, sent, go}) => {
    await go(); check("zwei Etiketten: die Tafel steht am größten", await until(shown("board") + "&&" + T("btitle") + "==='Platz 1000'")); check("… das andere zeigt seinen Titel", await until("[...document.querySelectorAll('.mark')].some(m=>m.innerText.includes('Platz 2000'))"));
    await js("document.querySelector('.mark:not(.on)').click()"); check("Antippen wechselt", await until(T("btitle") + "==='Platz 2000'")); await nap(1500); check("… und bleibt", await js(T("btitle")) === "Platz 2000"); await pic("zwei");
    check("gelesen wird nur für die gezeigte Tafel", await (async () => { const n = posts(sent, "/api/board/read").length; await nap(4200); const x = posts(sent, "/api/board/read").slice(n); return x.length > 0 && x.length <= 3 && x.every(r => !r.postData.includes(D.k1)); })());
  }),
  browser("fremd", [["weg", 200, 200, 240], ["fremd", 800, 200, 240]], "1100,760", async ({js, until, sent, go}) => {
    await go(); check("unbekanntes Etikett: nur der Rahmen „unbekannt“", await until("document.querySelector('.mark')?.innerText.includes('unbekannt')") && await js("document.getElementById('board').hidden && document.querySelectorAll('.mark').length===1"));
    await nap(1500); check("… und kein Wert wird gelesen", posts(sent, "/api/board/read").length === 0 && posts(sent, "/api/board/find").length === 1);
  }),
  browser("assets", [["a1", 200, 200, 240], ["a2", 600, 200, 200], ["a3", 950, 200, 200]], "1100,760", async ({js, until, sent, go, pic}) => {
    await go(); check("Etikett aus Assets: Tafel mit Werten", await until(T("bbody") + ".includes('Störung')"), await js("document.body.innerText")); check("… mit dem Titel der Karte", await js(T("btitle")) === "Platz 1000"); await pic("assets");
    check("daneben: das andere mit Namen, ein ungültiges unbekannt", await until("(t=>/Sascha/.test(t)&&/no[^|]*unbekannt/.test(t))([...document.querySelectorAll('.mark')].map(m=>m.className+m.innerText).join('|'))"), await js("document.body.innerText"));
    await nap(1500); const f = sent.filter(r => r.url.includes("/e/")); check("je Etikett eine Frage an Assets, ohne Herkunftsseite", f.length === 3 && f.every(r => r.method === "GET" && r.url.endsWith("?ziel=1") && !r.headers.Referer), f.map(r => r.url));
    await js(click("board")); await js(click("ask")); check("„Assistent fragen“ geht auch von dort", await until("location.pathname==='/' && document.body.innerText.includes('Platz 1000')"));
    check("auch „Ort scannen“ versteht es", await js(`placeOf("HTTP://ASSETS.KIX.LOCALHOST:${PA}/E/2222222222")`) === "");
  }),
  browser("assets2", [["a2", 300, 180, 260]], "390,780", async ({js, until, sent, go, pic}) => {
    await go(); check("Persona: Tafel mit Name, Typenschild und Knopf", await until(shown("board") + "&&" + T("btitle") + "==='Sascha'") && await js(T("bbody")).then(x => x.includes("Servicetechniker") && x.includes("Sascha fragen")), await js("document.body.innerText"));
    check("… mit Bild aus Assets", await until("document.querySelector('.asset img')?.naturalWidth>0")); await js("window.KNOPF=document.querySelector('.asset button')"); await nap(1500); check("… der Knopf bleibt derselbe", await js("KNOPF.isConnected")); await pic("persona");
    check("… ganz im Bild", await js("(()=>{const b=document.getElementById('board').getBoundingClientRect(),s=document.getElementById('stage').getBoundingClientRect();return b.left>=0&&b.right<=innerWidth&&b.top>=s.top&&b.bottom<=s.bottom})()"));
    check("… der Chat selbst wird nichts gefragt", !sent.some(r => r.method === "POST")); await js(click("board")); check("festgehalten: Kamera aus, kein „Assistent fragen“", await js("!document.getElementById('v').srcObject && document.getElementById('ask').hidden && !document.getElementById('again').hidden")); await pic("persona-fest");
    await js("document.querySelector('.asset button').click()"); check("„Sascha fragen“ führt zum Ziel", await until(`location.host==='assets.kix.localhost:${PA}'`), await js("location.href"));
  }),
  browser("nurfremd", [["fremd", 500, 200, 260]], "1100,760", async ({js, until, sent, go}) => {
    await go(); check("nur ein fremder Code: ein Satz, keine Anfrage", await until(T("say") + ".includes('kein Etikett')") && !sent.some(r => r.method === "POST") && await js("!document.querySelector('.mark')"));
  }),
  browser("druck", [], "1300,900", async ({js, until, send, pic}) => {
    check("Chat steht", await until("typeof S==='object' && S && S.assistants && S.assistants.length>0")); await js("window.print=()=>{window.ALLE=[...document.querySelectorAll('#labels img')].every(i=>/mm$/.test(i.style.width));window.GEDRUCKT=1};openCards()"); await until("KC.kinds.length>0");
    await js("(()=>{const k=KC.kinds[0];const c=k.cards.map((x,i)=>Object.assign({},x,{icon:'gear',color:['teal','red'][i%2]}));return printLabels(k,[...c,...c,c[0]],true)})()"); check("großes Etikett gedruckt", await until("window.GEDRUCKT===1")); check("beim Drucken steht die Größe an jedem Code (0.50.1)", await js("ALLE"));
    await send("Emulation.setEmulatedMedia", {media: "print"});
    const m = await js("(()=>{const i=document.querySelector('#labels img'),s=i.naturalWidth/8,mm=i.getBoundingClientRect().width/96*25.4;return [mm*(s-8)/s,document.querySelector('#labels .label').getBoundingClientRect().height/96*25.4,document.querySelector('#labels .no').textContent]})()"); check("der Code ist 80 mm breit, die Nummer steht groß da", Math.abs(m[0] - 80) < .1 && m[2] === "1000", m);
    const pdf = Buffer.from((await send("Page.printToPDF", {preferCSSPageSize: true, printBackground: true})).result.data, "base64"); const n = (pdf.toString("latin1").match(/\/Type\s*\/Page\b/g) || []).length; check("fünf Etiketten, zwei je Blatt: drei Blätter", n === 3, n); if (process.env.BILDER) writeFileSync(join(process.env.BILDER, "gross.pdf"), pdf);
    await js("GEDRUCKT=0;printLabels(KC.kinds[0],KC.kinds[0].cards)"); check("die kleinen wie bisher", await until("GEDRUCKT===1 && !document.getElementById('labels').classList.contains('big')"));
  }, "/"),
]);
// verändert den Server, darum zuletzt
await browser("stoerung", [["k1", 300, 220, 220]], "1100,760", async ({js, until, pic, go}) => {
  await go(); await until(T("bbody") + ".includes('Störung')"); await tell("aus"); check("keine neuen Werte: die alten werden grau, mit Grund", await until("document.getElementById('board').classList.contains('old')") && (await js(T("bage"))).includes("antwortet"), await js(T("bage"))); await pic("grau");
  await js("VOR=31"); check("nach 30 Sekunden sind sie weg", await until("!document.querySelector('dd')", 5), await js(T("bbody"))); await tell("an"); check("kommt wieder", await until("!!document.querySelector('dd') && !document.getElementById('board').classList.contains('old')"));
  await tell("zwei"); await js("location.reload()"); await nap(500); await until("document.documentElement.dataset.ready==='1'"); await go();
  check("zwei Tafeln: die Person wählt", await until("document.querySelectorAll('.pick button').length===2")); await js("document.querySelectorAll('.pick button')[1].click()"); check("… einmal, ohne die Kamera anzuhalten", await until("!!document.querySelector('dd')") && await js("!!document.getElementById('v').srcObject"));
});
srv.stdin.write("ende\n"); assets.kill(); await nap(300); try { rmSync(lager, {recursive: true, force: true}); } catch {} console.log(bad ? `${bad} Fehler` : "alles richtig"); setTimeout(() => process.exit(bad ? 1 : 0), 300);
