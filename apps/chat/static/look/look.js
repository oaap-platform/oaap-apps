// 0.50.0 (RFC-0165 Stufe 1): die Kamera sieht ein Etikett, daneben steht, wie es dort gerade aussieht.
// Kein Bild und keine Lage verlässt diese Seite. Zum Server geht nur der Code eines Etiketts dieses Chats.
// 0.56.0 (RFC-0167): Ein Etikett aus Assets schlägt die Seite erst dort nach; danach gilt es wie eines von hier.
// 0.57.0: Führt es nicht hierher, zeigt die Tafel das Asset selbst: Bild, Typenschild und seine Ziele.
import {age, assetOf, inquire, frame, labelOf, lay, pick} from "./lay.js";
const $ = i => document.getElementById(i), v = $("v"), now = () => performance.now() / 1000;
const el = (tag, cls, text) => { const x = document.createElement(tag); if (cls) x.className = cls; if (text !== undefined) x.textContent = text; return x; };
const IDLE = 600, GONE = 30, LEFT = 1.5, AGAIN = 60;      // Sekunden: ohne Berührung, alte Werte weg, Etikett aus dem Bild, unbekannten Code neu fragen
const LABELS = new Map();                                // code oder Adresse in Assets -> {card, state, title, boards, aid, until}
let run = null, held = false, chosen = "", shown = "", seen = 0, touched = now(), box = null;
let B = null;                                            // die Tafel: {code, aid, values, at, bad, error, busy, next}
const say = t => { if ($("say").textContent !== t) $("say").textContent = t; };

async function post(path, body){
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), 10000);
  try {
    const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), signal: stop.signal});
    const doc = await r.json().catch(() => ({}));
    return Object.assign({status: r.status}, r.ok || doc.error ? doc : {error: r.status === 401 ? "Du bist nicht mehr angemeldet. Lade die Seite neu." : "Der Server antwortet nicht richtig (" + r.status + ")."});
  } catch (e) { return {status: 0, error: "Keine Verbindung zum Server."}; }
  finally { clearTimeout(t); }
}

// ---- Leser: immer nur ein Bild unterwegs
let worker = null, nr = 0;
function read(image){
  if (!worker) worker = new Worker("static/scan/worker.js");
  const w = worker, n = ++nr;
  return new Promise((ok, no) => {
    w.onmessage = e => { if (e.data.n === n) e.data.error ? no(new Error(e.data.error)) : ok(e.data.codes); };
    w.onerror = e => { e.preventDefault(); w.terminate(); worker = null; no(new Error("Der Leser startet nicht.")); };
    w.postMessage({n, image, formats: ["QRCode"]}, [image.data.buffer]);
  });
}

// ---- Etiketten: jedes wird einmal nachgeschlagen
async function look(code, counted){
  const L = {card: code, state: "wait", title: "", boards: [], aid: "", until: 0}; LABELS.set(code, L);
  if (code.includes("/")) {
    const got = await inquire(code, location); L.card = got.card;
    if (!L.card && got.asset) { Object.assign(L, {state: "ok", title: got.asset.title, asset: got.asset}); if (held || !run) draw(); return; }
    if (!L.card) { Object.assign(L, {state: "unknown", until: now() + AGAIN}); if (held || !run) draw(); return; }
  }
  const r = await post("api/board/find", {card: L.card, seen: !!counted});
  if (r.error) Object.assign(L, {state: r.status === 404 ? "unknown" : "later", until: now() + (r.status === 404 || r.status === 429 ? AGAIN : 5), error: r.error});
  else Object.assign(L, {state: "ok", title: r.title, boards: r.boards, aid: r.boards.length === 1 ? r.boards[0].id : ""});
  if (held || !run) draw();
}
const label = code => { const L = LABELS.get(code); if (!L || (L.until && L.state !== "wait" && now() > L.until)) { look(code); return LABELS.get(code); } return L; };

// ---- Tafel: liest nur, solange jemand hinschaut
const watching = () => !document.hidden && shown && (held || now() - seen < LEFT);
function open(code){
  const L = LABELS.get(code), aid = L && L.aid || "";
  if (B && B.code === code && B.aid === aid) return;
  B = {code, aid, values: null, at: 0, bad: false, error: "", busy: false, next: 0};
}
async function beat(){
  const me = B, L = me && LABELS.get(me.code);
  if (!me || !me.aid || me.busy || !watching() || now() < me.next) return;
  me.busy = true;
  const r = await post("api/board/read", {card: L.card, assistant: me.aid}); me.busy = false;
  me.next = now() + (L.boards.find(b => b.id === me.aid) || {refresh_s: 5}).refresh_s;
  if (r.status === 404) { Object.assign(L, {state: "unknown", boards: [], aid: "", until: now() + AGAIN}); if (B === me) { B = null; draw(); } return; }
  if (r.error) { me.bad = true; me.error = r.error; if (r.status === 429) me.next = now() + AGAIN; }
  else Object.assign(me, {values: r.values, at: now(), bad: false, error: ""});
  if (B === me) draw();
}
// Nur einmal aufbauen: Ein Knopf, der unter dem Finger neu entsteht, lässt sich nicht tippen
let built = null;
function thing(body, a){
  if (built === a && body.firstChild && body.firstChild.className === "asset") return;
  const d = el("div", "asset"); built = a;
  if (a.picture) { const i = el("img"); i.alt = ""; i.src = a.picture; i.onerror = () => i.remove(); d.appendChild(i); }
  if (a.kind) d.appendChild(el("p", "small", a.kind));
  if (a.plate.length) { const l = el("dl"); for (const [k, x] of a.plate) l.append(el("dt", "", k), el("dd", "", x)); d.appendChild(l); }
  for (const [t, u] of a.goes) { const b = el("button", "primary", t); b.type = "button"; b.onclick = ev => { ev.stopPropagation(); location.href = u; }; d.appendChild(b); }
  if (!a.goes.length) d.appendChild(el("p", "", "Hier ist kein Ziel eingetragen."));
  body.replaceChildren(d);
}
function draw(){
  const b = $("board"), L = LABELS.get(shown), on = !!(shown && L && (held || now() - seen < LEFT)) && L.state !== "unknown" && L.state !== "wait";
  b.hidden = !on && !held; $("acts").hidden = !held; b.classList.toggle("held", held);
  if (b.hidden) return;
  if (!L || !on) { $("btitle").textContent = L && L.state === "wait" ? "Wird nachgeschlagen …" : "unbekannt"; $("bbody").textContent = L && L.state === "unknown" ? "Diesen Code kennt der Chat nicht, oder er gilt nicht für dich." : ""; $("bage").textContent = ""; $("ask").hidden = true; b.classList.remove("old"); return; }
  $("ask").hidden = L.state !== "ok" || !!L.asset; $("btitle").textContent = L.title || "Gerade nicht nachzuschlagen";
  const body = $("bbody"), t = B && B.at ? now() - B.at : 0; let text = "";
  if (B && B.bad && t > GONE) B.values = null;
  b.classList.toggle("old", !!(B && B.values && B.bad));
  if (L.asset) thing(body, L.asset);
  else if (L.state === "later") body.textContent = L.error;
  else if (!L.boards.length) body.textContent = "Zu diesem Ort gibt es keine Tafel.";
  else if (!L.aid) {
    if (body.firstChild && body.firstChild.className === "pick") return;
    const p = el("div", "pick"); p.appendChild(el("p", "", "Welche Tafel?"));
    for (const x of L.boards) { const c = el("button", "", x.title); c.type = "button"; c.onclick = ev => { ev.stopPropagation(); L.aid = x.id; open(shown); draw(); beat(); }; p.appendChild(c); }
    body.replaceChildren(p);
  } else if (B && B.values) {
    const d = el("dl"); for (const x of B.values) d.append(el("dt", "", x.label), el("dd", "", x.value + (x.unit ? " " + x.unit : "")));
    body.replaceChildren(d); text = "Stand " + age(t) + (B.bad ? ". " + B.error : "");
  } else body.textContent = B && B.bad ? B.error : "Wird gelesen …";
  $("bage").textContent = text;
}

// ---- Bild
const small = document.createElement("canvas"), pen = small.getContext("2d", {willReadFrequently: true});
function show(codes, pic){
  const stage = {w: $("stage").clientWidth, h: $("stage").clientHeight}, found = [], marks = $("marks"); let alone = false;
  for (const c of codes) {
    const code = labelOf(c.text) || assetOf(c.text, location); if (!code) { alone = true; continue; }       // fremde Codes: nichts zeigen, nichts senden
    if (found.some(f => f.code === code)) continue;
    const f = frame(c.corners, pic, stage); found.push(Object.assign(f, {code, size: (f.r - f.l) * (f.b - f.t)}));
  }
  const main = pick(found, chosen); if (main !== chosen) chosen = "";
  const have = new Map([...marks.children].map(m => [m.dataset.code, m]));
  for (const f of found) {
    const L = label(f.code); let m = have.get(f.code); have.delete(f.code);
    if (!m) { m = el("button", "mark"); m.type = "button"; m.dataset.code = f.code; m.appendChild(el("span")); m.onclick = () => { chosen = f.code; }; marks.appendChild(m); }
    m.className = "mark" + (f.code === main ? " on" : "") + (L.state === "unknown" ? " no" : "");
    const name = L.state === "unknown" ? "unbekannt" : L.state === "ok" ? L.title : "…", s = m.firstChild;
    if (s.textContent !== name) s.textContent = name; s.hidden = f.code === main && L.state === "ok";
    Object.assign(m.style, {left: f.l + "px", top: f.t + "px", width: f.r - f.l + "px", height: f.b - f.t + "px"});
    if (f.code === main) box = f;
  }
  if (found.length || now() - seen > LEFT) for (const m of have.values()) m.remove();
  if (main) { const other = main !== shown; shown = main; seen = now(); if (LABELS.get(main).state === "ok") open(main); if (other) draw(); beat(); }
  const b = $("board"); if (b.hidden && main) draw(); if (!main && now() - seen > LEFT) { shown = ""; draw(); }
  if (!b.hidden && box) { const p = lay(box, {w: b.offsetWidth, h: b.offsetHeight}, stage); b.style.transform = `translate(${Math.round(p.x)}px,${Math.round(p.y)}px)`; }
  say(!b.hidden ? "Tippe auf die Tafel, um sie festzuhalten." : alone && !found.length ? "Das ist kein Etikett eines Ortes." : "Halte die Kamera auf ein Etikett.");
}
function off(){
  if (run) { run.off = true; if (run.stream) for (const t of run.stream.getTracks()) t.stop(); run = null; }
  v.pause(); v.srcObject = null; v.hidden = true; $("marks").replaceChildren();
}
function pause(text){                                    // Kamera aus, nichts wird mehr gelesen
  off(); held = false; shown = chosen = ""; B = null; box = null; $("still").hidden = true; draw();
  $("startsay").textContent = text; $("start").hidden = false; say("");
}
async function start(){
  off(); held = false; shown = chosen = ""; B = null; box = null; touched = now(); $("still").hidden = true; $("start").hidden = true; draw();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { pause("Dieser Browser gibt hier keine Kamera frei."); return; }
  const me = run = {off: false, stream: null}; say("Kamera wird geöffnet …");
  try {
    const s = await navigator.mediaDevices.getUserMedia({audio: false, video: {facingMode: {ideal: "environment"}, width: {ideal: 1920}, height: {ideal: 1080}}});
    me.stream = s; if (me.off) { for (const t of s.getTracks()) t.stop(); return; }
    v.srcObject = s; v.hidden = false; await v.play();
  } catch (e) {
    if (!me.off) pause(e.name === "NotAllowedError" ? "Die Kamera ist für diese Seite nicht erlaubt. Erlaube sie im Browser." : e.name === "NotFoundError" ? "Hier gibt es keine Kamera." : "Die Kamera geht gerade nicht.");
    return;
  }
  say("Der Leser wird geladen …");
  while (!me.off) {
    await new Promise(r => v.requestVideoFrameCallback ? v.requestVideoFrameCallback(r) : requestAnimationFrame(r));
    if (me.off || !v.videoWidth) continue;
    const s = Math.min(1, 1920 / Math.max(v.videoWidth, v.videoHeight)), w = Math.round(v.videoWidth * s), h = Math.round(v.videoHeight * s);
    if (small.width !== w || small.height !== h) { small.width = w; small.height = h; }
    pen.drawImage(v, 0, 0, w, h);
    try { const got = await read(pen.getImageData(0, 0, w, h)); if (!me.off) show(got, {w, h}); }
    catch (e) { if (!me.off) say("Der Leser antwortet nicht. Neuer Versuch …"); await new Promise(r => setTimeout(r, 1000)); }
  }
}
function hold(){
  if (held || !shown) return;
  const c = $("still"); if (v.videoWidth) { c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d").drawImage(v, 0, 0); c.hidden = false; }
  off(); held = true; draw(); say((LABELS.get(shown) || {}).asset ? "Festgehalten. Die Kamera ist aus." : "Festgehalten. Die Kamera ist aus, die Werte laufen weiter."); beat();
}
$("board").onclick = hold;
$("board").onkeydown = ev => { if ((ev.key === "Enter" || ev.key === " ") && ev.target === $("board")) { ev.preventDefault(); hold(); } };
$("go").onclick = $("again").onclick = start;
// Der Code geht im Speicher dieses Reiters hinüber, nie in einer Adresse
$("ask").onclick = () => { try { sessionStorage.setItem("chat.place", JSON.stringify({code: LABELS.get(shown).card, assistant: LABELS.get(shown).aid})); } catch (e) {} location.href = "./"; };
for (const k of ["pointerdown", "keydown"]) addEventListener(k, () => { touched = now(); }, {capture: true, passive: true});
document.addEventListener("visibilitychange", () => { if (document.hidden && run) pause("Die Kamera ist aus, weil die Seite nicht zu sehen war."); else beat(); });
addEventListener("pagehide", () => off());
setInterval(() => {
  if ((run || held) && now() - touched > IDLE) { pause("Zehn Minuten ohne Berührung: Kamera und Tafel sind aus."); return; }
  if (!$("board").hidden) draw();
  beat();
}, 500);
// Aus dem Chat mit einem schon gescannten Ort: gleich die Tafel, ohne Kamera
(() => { let c = ""; try { c = sessionStorage.getItem("look.place") || ""; sessionStorage.removeItem("look.place"); } catch (e) {}
  if (!labelOf("?karte=" + c)) return;
  $("start").hidden = true; held = true; shown = c; look(c, true).then(() => { if (shown === c && LABELS.get(c).state === "ok") { open(c); draw(); beat(); } }); draw(); })();
document.documentElement.dataset.ready = "1";
