// Die Seite eines Bodenetiketts und „Im Raum ansehen“ in Chrome, mit dem echten Server und nachgestelltem WebXR.
// Kein Ersatz für ein echtes Gerät. Aufruf: node test_raum.mjs   (braucht Chrome; Bilder in $BILDER, wenn gesetzt)
import {spawn, spawnSync} from "node:child_process";
import {existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {createServer, request} from "node:http";
import {join} from "node:path";
import * as G from "./static/raum/geometrie.mjs";
import {figur, kurz, rand} from "./static/raum/figur.mjs";
const CHROME = process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe", HERE = import.meta.dirname, nap = ms => new Promise(r => setTimeout(r, ms));
const PORT = 8300 + Math.floor(Math.random() * 300), BASE = `http://localhost:${PORT}`, lager = mkdtempSync(join(tmpdir(), "raum-")), WER = {"X-OAAP-User-Id": "k", "X-OAAP-User": "k", "X-OAAP-Roles": "keyuser"};
const ASSETS = `http://assets.kix.localhost:${PORT}`, PERSONAS = `http://personas.kix.localhost:${PORT}`, PLAGER = mkdtempSync(join(tmpdir(), "persona-"));
let bad = 0, dp = 9200 + Math.floor(Math.random() * 250); const check = (t, ok, x = "") => { if (!ok) bad++; console.log((ok ? "  PASS  " : "  FAIL  ") + t, ok ? "" : JSON.stringify(x)); };

// ---- Rechnen
const S0 = {t: [0, 0, 0], vorn: [0, 0, 1]}, f0 = figur(S0, 1.65, [2, 1.6, 0], {b: 100, h: 200});
check("Aufsteller: Füße am Boden, so hoch wie gewünscht, schaut zur Person", f0.t[1] - f0.hoehe / 2 === 0 && f0.hoehe === 1.65 && f0.breite === .825 && G.winkel(f0.z, [1, 0, 0]) < .1, f0);
check("direkt darüber: bleibt nach vorn gerichtet", figur(S0, 1, [0, 2, 0], {b: 1, h: 1}).z[2] === 1);
{ const d = new Uint8Array(10 * 8 * 4); for (const [x, y] of [[3, 2], [6, 5]]) d[(y * 10 + x) * 4 + 3] = 255; const r = rand(d, 10, 8); check("leerer Rand fällt weg", r.x === 3 && r.y === 2 && r.b === 4 && r.h === 4, r); check("leeres Bild bleibt ganz", rand(new Uint8Array(16), 2, 2).b === 2); }
check("langer Text endet mit …", kurz("Maschine", t => t.length, 5) === "Masc…" && kurz("kurz", t => t.length, 5) === "kurz");
check("raum.js und seine Teile rufen nichts ins Netz", ["raum.js", "ansehen.js", "boden.mjs", "geometrie.mjs", "fein.js", "figur.mjs"].every(n => !/fetch\(|XMLHttpRequest|sendBeacon|WebSocket|toBlob|toDataURL/.test(readFileSync(join(HERE, "static/raum", n), "utf8"))));

// ---- Server mit drei Assets
const PY = process.platform === "win32" ? ["py", ["-3"]] : ["python3", []];
const srv = spawn(PY[0], [...PY[1], join(HERE, "app.py")], {env: {...process.env, PORT: PORT + 1, ASSETS_DATA_DIR: lager, OAAP_INSTANCE_NAMES: `${BASE},${ASSETS}`}, stdio: "ignore"});
// davor ein Vermittler wie das Gateway: hängt die Person an jede Anfrage, auch an die des Lesers, und liefert /platform/
const tor = createServer((q, a) => { if (q.url.startsWith("/platform/")) { const f = join(HERE, "..", "..", "..", "oaap-reference", "platform", "static", "theme.css"); a.writeHead(200, {"Content-Type": q.url.endsWith(".css") ? "text/css" : "text/javascript"}); a.end(q.url.endsWith(".css") && existsSync(f) ? readFileSync(f) : ""); return; }
  q.pipe(request({port: PORT + (q.headers.host.startsWith("personas.") ? 2 : 1), host: "127.0.0.1", path: q.url, method: q.method, headers: {...q.headers, ...WER}}, r => { a.writeHead(r.statusCode, r.headers); r.pipe(a); }).on("error", () => a.destroy())); });
await new Promise(r => tor.listen(PORT, r));
for (let i = 0; i < 60; i++) { try { if (!(await fetch(BASE + "/healthz")).ok) throw 0; break; } catch { await nap(100); } if (i === 59) throw new Error("der Server startet nicht"); }
// ---- Sascha mit drei Antworten in der App Personas daneben: r-1 und die Fragen vorab gesprochen (stille MP3), r-2 ohne Ton, r-3 nur ein Vorschlag
const SAAT = `import sys,json,base64;sys.path.insert(0,sys.argv[1]);import store,room
s=store.Store(sys.argv[2]+"/personas.db");w="person:x";F=lambda c,arme:('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 220" width="100" height="220"><rect x="30" y="60" width="40" height="150" fill="%s"/><circle cx="50" cy="35" r="25" fill="#fc9"/>%s</svg>'%(c,'<rect x="2" y="0" width="8" height="90" fill="#33c"/>' if arme else "")).encode()
s.put_persona("p",{"name":"Sascha","payload":{"quote":"Los!"}},w,none_match="*")
for n,c,a in (("neutral","#c33",0),("happy","#3a3",1)): s.put_figure("p",n,"image/svg+xml",F(c,a),w,none_match="*")
s.put_place("ort",{"label":"Ort"},w,none_match="*");s.put_code("sascha",{"persona":"p","place":"ort","kind":"visitor"},w,none_match="*")
with s.tx():
  for i,a,st in (("r-1","Antwort eins.","confirmed"),("r-2","Antwort <b>zwei</b>.","confirmed"),("r-3","Geheim.","proposed")): s.write_entry("p",i,{"question":"Frage "+i+"?","answer":a,"status":st,"origin":"expert","author":w},w)
p=s.persona("p");m=base64.b64encode((b"\\xff\\xfb\\x50\\xc4"+b"\\0"*204)*25).decode();T=lambda n,*t:{"name":n,"texte":{x:{"s":.6,"mp3":m} for x in t}}
room.add_sounds(s,p,json.dumps({"persona":T("Thorsten","Hallo, ich bin Sascha. Los!","Antwort eins.","So klinge ich."),"fragt":T("Kerstin","Hör zu.","Frage r-1?","Frage r-2?","Jetzt du.")}),w)
room.save(s,p,{"height":"135","text":"mittel","bubble":"vorn","turns":"1","aloud":"1","on":"1","intro":"Hör zu.","end":"Jetzt du.","pause":"0","e0":"r-1","n0":"2","m0":"happy","e1":"r-2","n1":"1"},w)`;
{ const r = spawnSync(PY[0], [...PY[1], "-c", SAAT, join(HERE, "..", "personas"), PLAGER], {encoding: "utf8"}); if (r.status) throw new Error(r.stderr); }
const srv2 = spawn(PY[0], [...PY[1], join(HERE, "..", "personas", "app.py")], {env: {...process.env, PORT: PORT + 2, PERSONAS_DATA_DIR: PLAGER, OAAP_INSTANCE_NAMES: PERSONAS}, stdio: "ignore"});
const post = async (path, body, type) => { const r = await fetch(BASE + path, {method: "POST", redirect: "manual", body: typeof body === "string" ? body : new URLSearchParams(body), headers: type ? {...WER, "Content-Type": type} : WER}); return [r.headers.get("location"), await r.text()]; };
const FIGUR = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 220"><rect x="30" y="60" width="40" height="150" fill="#c33"/><circle cx="50" cy="35" r="25" fill="#fc9"/></svg>`;
const lege = async (title, kind, plate, ziele, bild) => { const [wo] = await post("/neu", Object.assign({title, kind, plate}, ...ziele.map(([t, u], i) => ({["at" + i]: t, ["au" + i]: u})))), id = wo.split("/")[2].split("?")[0];
  if (bild) await post(`/a/${id}/bild`, bild, "image/svg+xml"); const [, blatt] = await post("/blatt", {a: id, s: "boden"}); return blatt.match(/\b[2-9A-HJKMNP-Z]{10}\b/)[0]; };
const M = await lege("Maschine 1", "Maschine", "Raum: Elbfabrik\nTyp: <b>Fräse</b> mit einer sehr langen Bezeichnung, die nicht passt", [["Im Chat öffnen", BASE + "/healthz?chat"]]), P = await lege("Sascha", "Persona", "Rolle: Servicetechniker", [["Sascha fragen", BASE + "/healthz?sascha"], ["Zweites", BASE + "/healthz?zwei"]], FIGUR);
const S = await lege("Sascha", "Persona", "Rolle: Servicetechniker", [["Sascha fragen", PERSONAS + "/c/sascha"]], FIGUR), W = await lege("Weg", "Persona", "", [["Fragen", PERSONAS + "/c/gibtsnicht"]], FIGUR);
const muster = code => JSON.parse(spawnSync(PY[0], [...PY[1], "-c", "import sys,json;sys.path.insert(0,sys.argv[1]);import etikett;print(json.dumps([[int(v) for v in z] for z in etikett.matrix(sys.argv[2])]))", HERE, `HTTP://LOCALHOST:${PORT}/E/${code}`], {encoding: "utf8"}).stdout);

// ---- Nachgestellter Raum: ein Blatt am Boden, drei Blicke rundum. WAHR = wo es liegt
const b = 1280, h = 720, K = G.kameraAus(b, h, 70), proj = [2 * K.fx / b, 0, 0, 0, 0, 2 * K.fy / h, 0, 0, 0, 0, -1, -1, 0, 0, -.02, 0], w0 = Math.PI / 6, vorn = [Math.sin(w0), 0, Math.cos(w0)];
const WAHR = {x: G.kreuz([0, 1, 0], vorn), y: G.mal(vorn, -1), z: [0, 1, 0], t: [.2, -1.5, -.3]};
function bild(L, m, mm){                                 // Kamerabild des Codes, Grauwerte, Zeile 0 oben
  const o = new Uint8Array(b * h), n = m.length, tz = G.punkt(L.t, L.z);
  for (let v = 0; v < h; v++) for (let u = 0; u < b; u++) { let s = 0; for (const [du, dv] of [[.17, .17], [.5, .17], [.83, .17], [.17, .5], [.5, .5], [.83, .5], [.17, .83], [.5, .83], [.83, .83]]) {
    const d = [(u + du - K.cx) / K.fx, (v + dv - K.cy) / K.fy, 1], p = G.minus(G.mal(d, tz / G.punkt(d, L.z)), L.t), i = Math.floor((G.punkt(p, L.x) / mm + .5) * n), j = Math.floor((G.punkt(p, L.y) / mm + .5) * n);
    s += i >= 0 && j >= 0 && i < n && j < n ? m[j][i] ? 25 : 235 : i >= -4 && j >= -4 && i < n + 4 && j < n + 4 ? 235 : 150; } o[v * b + u] = s / 9; }
  return o;
}
const blick = (grad, m) => { const a = w0 + grad * Math.PI / 180, auge = [.2 + 1.5 * Math.sin(a), 0, -.3 + 1.5 * Math.cos(a)], z = G.norm(G.minus(auge, G.plus(WAHR.t, [0, .35, 0]))), x = G.norm(G.kreuz([0, 1, 0], z)), y = G.kreuz(z, x), k = v => [G.punkt(v, x), -G.punkt(v, y), -G.punkt(v, z)];
  return {m: [...x, 0, ...y, 0, ...z, 0, ...auge, 1], bild: Buffer.from(bild({x: k(WAHR.x), y: G.mal(k(WAHR.y), -1), z: G.mal(k(WAHR.z), -1), t: G.mal(k(G.minus(WAHR.t, auge)), 1000)}, m, 165)).toString("base64")}; };
const raum = code => { const BL = [0, 120, 240].map(g => blick(g, muster(code))); return `(()=>{const P=${JSON.stringify(proj)},M=${JSON.stringify(BL.map(x => x.m))},D=${JSON.stringify(BL.map(x => x.bild))};window.BLICK=0;window.PRUEFEN=true;
 const inv=m=>{const r=[0,1,2].map(i=>[m[i*4],m[i*4+1],m[i*4+2]]),s=r.map(a=>-(a[0]*m[12]+a[1]*m[13]+a[2]*m[14]));return[r[0][0],r[1][0],r[2][0],0,r[0][1],r[1][1],r[2][1],0,r[0][2],r[1][2],r[2][2],0,...s,1]};
 class S extends EventTarget{constructor(){super();this.renderState={};this.enabledFeatures=["camera-access"]}updateRenderState(s){Object.assign(this.renderState,s)}async requestReferenceSpace(n){return n}async requestHitTestSource(){return{}}requestAnimationFrame(f){requestAnimationFrame(t=>f(t,F))}async end(){if(this.aus)throw 0;this.aus=1;this.dispatchEvent(new Event("end"))}}
 const F={getViewerPose:()=>{const m=M[BLICK];return{transform:{position:{x:m[12],y:m[13],z:m[14]}},views:[{projectionMatrix:P,transform:{matrix:m,inverse:{matrix:inv(m)}},camera:{width:${b},height:${h}}}]}},getHitTestResults:()=>[],createAnchor:async t=>({anchorSpace:t}),getPose:a=>({transform:{matrix:a.matrix}})};
 window.XRRay=class{};window.XRRigidTransform=class{constructor(p,q){const{x,y,z,w}=q;this.matrix=[1-2*(y*y+z*z),2*(x*y+z*w),2*(x*z-y*w),0,2*(x*y-z*w),1-2*(x*x+z*z),2*(y*z+x*w),0,2*(x*z+y*w),2*(y*z-x*w),1-2*(x*x+y*y),0,p.x,p.y,p.z,1]}};
 window.XRWebGLLayer=class{constructor(s,gl){window.GL=gl;gl.canvas.width=${b};gl.canvas.height=${h};this.framebuffer=null}getViewport(){return{x:0,y:0,width:${b},height:${h}}}};
 const grau=i=>Uint8Array.from(atob(D[i]),c=>c.charCodeAt(0));
 window.XRWebGLBinding=class{constructor(s,gl){this.gl=gl;this.t={}}getCameraImage(){const gl=this.gl,n=BLICK;if(!this.t[n]){const g=grau(n),o=new Uint8Array(${b * h * 4});for(let y=0;y<${h};y++)for(let x=0;x<${b};x++){const d=((${h}-1-y)*${b}+x)*4;o[d]=o[d+1]=o[d+2]=g[y*${b}+x];o[d+3]=255}
  const alt=gl.getParameter(gl.TEXTURE_BINDING_2D);this.t[n]=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,this.t[n]);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,${b},${h},0,gl.RGBA,gl.UNSIGNED_BYTE,o);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.bindTexture(gl.TEXTURE_2D,alt)}return this.t[n]}};
 Object.defineProperty(navigator,"xr",{value:{isSessionSupported:async()=>true,requestSession:async(a,o)=>{window.WUNSCH=o;return window.SITZUNG=new S()}}});
 window.AUFNAHME=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>{const c=document.createElement("canvas");c.width=${b};c.height=${h};const g=c.getContext("2d"),i=g.createImageData(${b},${h});grau(BLICK).forEach((v,k)=>{i.data[k*4]=i.data[k*4+1]=i.data[k*4+2]=v;i.data[k*4+3]=255});g.putImageData(i,0,0);g.drawImage(GL.canvas,0,0);r(c.toDataURL("image/png").slice(22))})))})()`; };
async function seite(name, code, vorab, tun, base = BASE){
  const prof = mkdtempSync(join(tmpdir(), "rp-")), port = dp++, p = spawn(CHROME, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, "--window-size=1200,900", "--autoplay-policy=no-user-gesture-required", "about:blank"], {stdio: "ignore"});
  try {
    let t; for (let i = 0; i < 100 && !t; i++) { await nap(150); try { t = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === "page"); } catch {} }
    const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.addEventListener("open", r)); let id = 0; const w = new Map(), sent = [];
    ws.addEventListener("message", e => { const m = JSON.parse(e.data); w.get(m.id)?.(m); if (m.method === "Network.requestWillBeSent") sent.push(m.params.request);
      if (m.method === "Runtime.exceptionThrown") check(name + ": keine Ausnahme", false, m.params.exceptionDetails.exception?.description); if (m.method === "Log.entryAdded" && m.params.entry.level === "error" && !/favicon/.test(m.params.entry.url) && !(name === "drucken" && /inline event handler/.test(m.params.entry.text)) && !(name === "stumm" && /404|CORS|ERR_FAILED/.test(m.params.entry.text))) check(name + ": kein Fehler in der Konsole", false, m.params.entry.text); });
    const send = (method, params = {}) => new Promise(r => { w.set(++id, r); ws.send(JSON.stringify({id, method, params})); });
    const js = async x => { const r = await send("Runtime.evaluate", {expression: x, awaitPromise: true, returnByValue: true, userGesture: true}); if (r.result.exceptionDetails) throw new Error(name + ": " + r.result.exceptionDetails.exception?.description + " in " + x.slice(0, 100)); return r.result.result.value; };
    const bis = async (x, s = 15) => { for (let i = 0; i < s * 10; i++) { try { if (await js(x)) return true; } catch {} await nap(100); } return false; };
    const pic = async (n, roh) => { if (process.env.BILDER) writeFileSync(join(process.env.BILDER, n + ".png"), Buffer.from(roh || (await send("Page.captureScreenshot")).result.data, "base64")); };
    for (const x of ["Runtime", "Log", "Page", "Network"]) await send(x + ".enable"); if (vorab) await send("Page.addScriptToEvaluateOnNewDocument", {source: vorab});
    await send("Page.navigate", {url: base + "/e/" + code}); await tun({js, bis, pic, sent, send});
  } finally { p.kill(); await nap(400); try { rmSync(prof, {recursive: true, force: true}); } catch {} }
}
const klick = i => `document.getElementById("${i}").click()`, da = i => `!document.getElementById("${i}").hidden`, abstand = s => 100 * G.laenge(G.minus(s.t, WAHR.t)), OHNE = `Object.defineProperty(navigator,"xr",{value:undefined})`;
await Promise.all([
  seite("maschine", M, raum(M), async ({js, bis, pic, sent}) => {
    check("Bodenetikett: Seite mit „Im Raum ansehen“, kein Sprung", await bis(da("arstart")) && await js("location.pathname") === "/e/" + M); check("… das Ziel daneben", (await js("document.querySelector('.a-one').innerText")).includes("Im Chat öffnen")); await pic("seite");
    await js(klick("arstart")); check("die Maschine erscheint", await bis("!!window.GEZEICHNET"), await js("document.getElementById('arm').textContent+document.getElementById('are').textContent")); await nap(500);
    let s = await js("({...GEZEICHNET.stand,h:GEZEICHNET.hoehe,tiefe:GEZEICHNET.tiefe,k:GEZEICHNET.karte})"); check("auf dem Code, richtig gedreht, 50 cm, auf Höhe des Codes", abstand(s) < 2 && G.winkel(s.vorn, vorn) < 1.5 && s.h === .5 && s.tiefe === 0, s); await pic("maschine-gross", await js("AUFNAHME()"));
    check("Regler und Schild erst jetzt zu sehen", await js(`${da("arsk")} && ${da("arwo")} && !${da("arsetz")}`)); check("nichts im Weg: kein Hinweis, solange alles stimmt", await js("document.getElementById('arm').hidden"));
    await js("{const r=document.getElementById('arsk');r.value=.3;r.oninput();r.onchange()}"); await nap(300); check("kleiner geschoben", await js("GEZEICHNET.hoehe===.3 && document.getElementById('armeter').textContent==='30 cm'")); await pic("maschine-klein", await js("AUFNAHME()"));
    for (const i of [1, 2]) { await js(`BLICK=${i}`); await nap(1300); s = await js("GEZEICHNET.stand"); check(`von der anderen Seite (${i * 120}°): bleibt stehen`, abstand(s) < 2, abstand(s)); } await js(klick("arwo")); await js(klick("arwo")); await nap(200); check("Schild aus", await js("GEZEICHNET.karte===null"));
    check("während der Raum offen ist, geht nichts hinaus", sent.every(r => r.method === "GET" && r.url.startsWith(BASE)), sent.map(r => r.url)); check("der Browser wird um Kamera und Boden gebeten, sonst um nichts", await js("[...WUNSCH.requiredFeatures,...WUNSCH.optionalFeatures].sort().join()==='anchors,camera-access,dom-overlay,hit-test'"));
    await js(klick("arende")); check("beendet: zurück zur Seite, kein Fehler", await bis("!document.getElementById('arstart').disabled") && await js("document.getElementById('are').textContent===''"), await js("document.getElementById('are').textContent"));
    await js(klick("arstart")); await nap(800); check("ein zweites Mal", await bis(da("arsk"))); await js("document.querySelector('#ar [data-ziel]').click()"); check("Knopf im Raum führt zum Ziel", await bis("location.search==='?chat'"));
  }),
  seite("sascha", P, raum(P), async ({js, bis, pic}) => {
    await bis(da("arstart")); await js(klick("arstart")); check("Sascha erscheint", await bis("!!window.GEZEICHNET"), await js("document.getElementById('are').textContent")); await nap(500);
    const g = await js("({...GEZEICHNET.stand,f:GEZEICHNET.figur,h:GEZEICHNET.hoehe})"); check("1,65 m, Füße auf dem Code, ohne den leeren Rand des Bildes", abstand(g) < 2 && g.h === 1.65 && Math.abs(g.f.t[1] - g.h / 2 - g.t[1]) < 1e-6 && Math.abs(g.f.breite / g.f.hoehe - 50 / 200) < .01, g); await pic("sascha-gross", await js("AUFNAHME()"));
    await js("{const r=document.getElementById('arsk');r.value=.5;r.oninput()}"); await js("BLICK=1"); await nap(1300); const f = await js("({z:GEZEICHNET.figur.z,t:GEZEICHNET.stand.t})"), auge = await js("1"); check("dreht sich mit der Person", G.winkel(f.z, vorn) > 100, G.winkel(f.z, vorn)); await pic("sascha-klein", await js("AUFNAHME()"));
    check("beide Ziele als Knöpfe", await js("[...document.querySelectorAll('#ar [data-ziel]')].map(x=>x.textContent).join()") === "Sascha fragen,Zweites");
  }),
  seite("spricht", S, raum(S) + ";window.TOENE=0;const _s=AudioBufferSourceNode.prototype.start;AudioBufferSourceNode.prototype.start=function(...a){window.TOENE++;return _s.apply(this,a)}", async ({js, bis, pic, sent, send}) => {
    const leiste = async n => { if (!process.env.BILDER) return; await js("{const s=document.createElement('style');s.id='zz';s.textContent='#ar{display:block;position:fixed;inset:0;background:#667;color:#fff;z-index:9}';document.head.append(s)}"); await send("Emulation.setDeviceMetricsOverride", {width: 360, height: 740, deviceScaleFactor: 1.5, mobile: true}); await nap(200); await pic(n); await send("Emulation.clearDeviceMetricsOverride"); await js("document.getElementById('zz').remove()"); };
    const txt = i => js(`document.getElementById("${i}").textContent`), sagt = () => js("GEZEICHNET.sagt"), liste = () => js("[...document.querySelectorAll('#arliste button')].map(x=>x.textContent).join('|')");
    check("spricht: der Knopf sagt es", await bis(da("arstart")) && await txt("arstart") === "Im Raum treffen", await txt("arstumm")); await js(klick("arstart")); check("spricht: Sascha erscheint, das Interview beginnt von selbst", await bis("!!window.GEZEICHNET && !document.getElementById('ariv').hidden"), await txt("are"));
    const g = await js("({...GEZEICHNET.stand,h:GEZEICHNET.hoehe,f:GEZEICHNET.figur})"); check("spricht: 1,35 m wie vorgegeben, Füße auf dem Code", abstand(g) < 2 && g.h === 1.35 && Math.abs(g.f.t[1] - g.f.hoehe / 2 + g.f.hoehe * 10 / 220 - g.t[1]) < .01, g);
    check("spricht: erst die Begrüßung, dann Frage r-2, Sascha antwortet wörtlich", await bis("GEZEICHNET.sagt==='Hallo, ich bin Sascha. Los!' && GEZEICHNET.gesicht==='happy'") && await bis("GEZEICHNET.frage==='Frage r-2?'") && await bis("GEZEICHNET.sagt==='Antwort <b>zwei</b>.'"), await js("[GEZEICHNET.sagt,GEZEICHNET.frage]")); await pic("spricht-blase", await js("AUFNAHME()"));
    check("spricht: ohne Ton und ohne Gerätestimme bleibt Zeit zum Lesen", await sagt() === "Antwort <b>zwei</b>."); await js(klick("arpau")); await leiste("spricht-interview"); check("spricht: Pause", await txt("arpau") === "Weiter" && (await txt("arton")).includes("angehalten"));
    await js(klick("arnae")); check("spricht: nächste Frage, mit Ton und anderem Gesicht", await bis("GEZEICHNET.sagt==='Antwort eins.' && GEZEICHNET.gesicht==='happy'"), await sagt()); check("spricht: danach fragt der Besucher, die Liste ist offen", await bis(da("arliste")) && (await txt("arton")).includes("Jetzt fragst du") && await js("document.getElementById('ariv').hidden"), await txt("arton"));
    check("spricht: beide Fragen als gestellt, kein Vorschlag, der Weg hinaus steht dabei", await liste() === "✓ Frage r-1?|✓ Frage r-2?|Interview von vorn|Sascha fragen (verlässt den Raum)", await liste()); await leiste("spricht-liste");
    const vorher = await js("TOENE"); await js("document.querySelector('#arliste button').click()"); check("spricht: eigene Frage, Antwort in der Blase und hörbar, der Raum bleibt offen", await bis(`GEZEICHNET.sagt==='Antwort eins.' && GEZEICHNET.frage==='Frage r-1?' && TOENE>${vorher}`) && await js("!SITZUNG.aus && location.pathname.startsWith('/e/')"), await sagt());
    await js(klick("arme")); check("spricht: Einstellungen", await js(da("areinst")) && await txt("artx") === "Text: mittel" && await txt("arla") === "Stimme: Thorsten"); await leiste("spricht-einstellungen");
    for (const i of ["artx", "arka", "ardr", "arto"]) await js(klick(i)); check("spricht: Text, Blase, Drehen und Ton wechseln", (await Promise.all(["artx", "arka", "ardr", "arto"].map(txt))).join() === "Text: groß,Blase: oben,Steht fest,Ton: aus"); await js("BLICK=1"); await nap(600); check("spricht: steht fest", G.winkel(await js("GEZEICHNET.figur.z"), vorn) < 3, await js("GEZEICHNET.figur.z"));
    await js("{const r=document.getElementById('arsk');r.value=.5;r.oninput();r.onchange()}"); await nap(200); check("spricht: Größe", await js("GEZEICHNET.hoehe===.5") && await txt("armeter") === "50 cm"); await js(klick("arvor")); await nap(200); check("spricht: wie vorgegeben", await js("GEZEICHNET.hoehe===1.35") && await txt("arto") === "Ton: an" && await txt("arka") === "Blase: vorn");
    check("spricht: gelesen wird nur hier und bei Personas, gesendet nur, welche Frage", sent.every(r => r.method === "POST" ? r.url === PERSONAS + "/c/sascha/raum/frage" && /^\{"e":"[\w-]+","how":"(list|interview)","g":"[\w-]*"\}$/.test(r.postData) : r.method === "GET" && (r.url.startsWith("data:") || r.url.startsWith(ASSETS) || r.url.startsWith(PERSONAS + "/c/sascha/"))), sent.map(r => r.method + r.url.slice(0, 90))); check("spricht: das Mikrofon wird nicht verlangt", await js("[...WUNSCH.requiredFeatures,...WUNSCH.optionalFeatures].length===4"));
    const seite2 = await (await fetch(`http://localhost:${PORT + 2}/auswertung`, {headers: WER})).text(), zahl = f => (seite2.split(f)[1] || "").split("</tr>")[0].match(/<td>\d+/g)?.map(x => +x.slice(4)).join() || "";
    check("spricht: Personas zählt Liste und Interview getrennt", zahl("Frage r-1?") === "0,1,0,1,1" && zahl("Frage r-2?") === "0,0,0,0,1", [zahl("Frage r-1?"), zahl("Frage r-2?")]);
    await js(klick("arende")); check("spricht: beendet, still", await bis("!document.getElementById('arstart').disabled") && await txt("are") === ""); await js("window.GEZEICHNET=null;" + klick("arstart")); check("spricht: ein zweites Mal von vorn", await bis("window.GEZEICHNET?.sagt==='Hallo, ich bin Sascha. Los!' || window.GEZEICHNET?.frage==='Hör zu.'"));
    await js("GEZEICHNET=null"); await js(klick("arfr")); check("spricht: selbst fragen hält das Interview an", (await txt("arton")).includes("angehalten") && await js(da("arliste"))); await js("[...document.querySelectorAll('#arliste button')].at(-1).click()"); check("spricht: der Weg zur Web-App bleibt", await bis("location.origin===" + JSON.stringify(PERSONAS)));
  }, ASSETS),
  seite("stumm", W, raum(W), async ({js, bis}) => { check("Persona nicht zu haben: Hinweis, Bild steht trotzdem, Ziel als Knopf", await bis(da("arstart")) && await js(da("arstumm")) && await js("document.getElementById('arstart').textContent") === "Im Raum ansehen"); await js(klick("arstart")); check("stumm: erscheint mit Schild", await bis("!!window.GEZEICHNET?.karte") && await js(`${da("arziele")} && ${da("areinst")} && document.getElementById("arfr").hidden`)); }, ASSETS),
  seite("fremd", P, raum(M), async ({js, bis}) => { await bis(da("arstart")); await js(klick("arstart")); check("ein anderes Blatt wird nicht verwechselt", await bis("document.getElementById('arm').textContent.includes('anderer Code')") && !await js("!!window.GEZEICHNET")); }),
  seite("ohne", M, OHNE, async ({js, bis}) => { check("ohne Raum und mit einem Ziel: bleibt, sagt womit es geht, Ziel darunter", await bis(da("arnein")) && await js("document.getElementById('arweil').textContent.includes('Chrome auf einem Android') && document.getElementById('archrome').hidden && location.pathname.startsWith('/e/') && document.querySelectorAll('.a-one .a-go a').length===1"), await js("location.href")); }),
  seite("firefox", P, OHNE + ';Object.defineProperty(navigator,"userAgent",{value:"Mozilla/5.0 (Android 16; Mobile; rv:162.0) Gecko/162.0 Firefox/162.0"});Object.defineProperty(navigator,"userAgentData",{value:undefined})', async ({js, bis, pic}) => { check("Firefox auf Android: In Chrome öffnen, mit der Adresse dieses Etiketts", await bis(da("archrome")) && await js("document.getElementById('arlink').href") === `intent://localhost:${PORT}/e/${P}#Intent;scheme=http;package=com.android.chrome;end`, await js("document.getElementById('arlink').href")); await pic("firefox");
    await js("Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.KOPIE=t}}});document.getElementById('arkopie').click()"); check("Adresse kopieren", await bis("window.KOPIE===" + JSON.stringify(`${BASE}/e/${P}`))); }),
  seite("ohne2", P, OHNE, async ({js, bis}) => { check("ohne Raum und mit zwei Zielen: die Person wählt", await bis(da("arnein")) && await js("document.querySelectorAll('.a-one .a-go a').length===2 && document.getElementById('arstart').hidden")); }),
  seite("drucken", P, OHNE, async ({js, bis, pic}) => { await bis(da("arnein")); await js("location.href='/drucken'"); await bis("document.getElementById('seiten')?.textContent"); const zahl = () => js("document.getElementById('seiten').textContent"), tipp = q => js(`document.querySelector('${q}').click()`), ab = () => js("document.querySelector('[name=strip]').disabled");
    check("Druckmaske: die Seitenzahl steht da, ohne Boden kein Abschnitt", await zahl() === "1 Seite: 1 Wand" && await ab(), await zahl()); await pic("drucken-1");
    await tipp("[value=boden]"); check("mit Boden: der Abschnitt ist wählbar und gewählt", await zahl() === "5 Seiten: 1 Wand, 4 Boden" && !await ab() && await js("document.querySelector('[name=strip]').checked"), await zahl()); await pic("drucken-2");
    await tipp("[name=a]"); check("ein Asset weniger", await zahl() === "4 Seiten: 1 Wand, 3 Boden", await zahl()); await tipp("[data-all]"); await tipp("[data-all]"); check("alle aus: gesagt, nicht null Seiten", ["Kein Asset angekreuzt.", "5 Seiten: 1 Wand, 4 Boden"].includes(await zahl()), await zahl());
    await tipp("[value=boden]"); await tipp("[value=wand40]"); check("kein Bogen: gesagt", (await zahl()).startsWith("Kein "), await zahl());
    await js("location.href='/?'"); await bis("document.readyState==='complete' && document.querySelector('select[name=art]')"); await js("{const x=document.querySelector('select[name=art]');x.value='Persona';x.dispatchEvent(new Event('change',{bubbles:true}))}"); check("die Auswahl der Liste wirkt", await bis("location.search.includes('art=Persona')"), await js("location.href"));
  }),
]);
srv.kill(); srv2.kill(); await nap(300); try { rmSync(PLAGER, {recursive: true, force: true}); } catch {} try { rmSync(lager, {recursive: true, force: true}); } catch {}
console.log(bad ? `${bad} Fehler` : "alles richtig"); process.exit(bad ? 1 : 0);
