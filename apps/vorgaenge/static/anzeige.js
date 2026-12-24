// Der Bildschirm in der Halle (RFC-0159 §14.6): eine Tafel ohne Anmeldung, in gekürzter Form.
// Alles, was er lädt, liegt unter seiner eigenen Adresse; mehr lässt das Gateway nicht durch.
"use strict";
(() => {
const {el, zeit, feld} = Tafelkarte, $ = i => document.getElementById(i);
const wurzel = $("anzeige"), basis = location.pathname.replace(/\/+$/, "") + "/", NACHFRAGE = 15000, KOPPLUNG = 20000;
let cfg = JSON.parse(wurzel.dataset.cfg);
const VERSION = cfg.v, HERZ = cfg.herz * 1000;
let karten = new Map(), stand = "", quelle = null, warten = 0, versuch = 0, frisch = 0, zuletzt = 0, art = "–", aus = false, laeuft = false, nochmal = false;

const kopf = () => $("t-spalten").firstChild;
function zeichne(neu = new Set()) {
  const r = Tafelkarte.raster(cfg, cfg.layout, cfg.design, [...karten.values()], neu, {klick: details});
  $("t-spalten").replaceChildren(r);
  if (cfg.layout === "hall") Tafelkarte.blaettern(r);
}
Tafelkarte.halle(kopf);
function rahmen(d) {
  document.title = $("a-titel").textContent = cfg.titel; $("a-ort").textContent = cfg.unit;
  $("a-neu").hidden = !cfg.vorschlag;
  $("a-offen").textContent = d.offen ? (d.offen === 1 ? "1 Vorschlag wartet" : d.offen + " Vorschläge warten") + " auf Sichtung" : "";
  if ($("t-verdeckt")) $("t-verdeckt").textContent = d.verdeckt ? "Weitere Karten, die du nicht lesen darfst: " + d.verdeckt + ". Der Bildschirm zeigt sie." : "";
}

// ---- Dialoge schließen sich von selbst: vor dem Bildschirm steht gleich jemand anderes
function dialog(titel) {
  document.querySelector("dialog[open]")?.close();
  const d = el("dialog", null, "t-dialog"); d.append(el("h2", titel)); document.body.append(d);
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.showModal(); return d;
}
function knopf(text, fn, cls) { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; }
function details(k) {
  Tafelkarte.ruhe();
  const d = dialog(k.titel), dl = el("dl"), z = el("div", null, "t-knoepfe");
  dl.append(el("dt", "Spalte"), el("dd", Object.fromEntries(cfg.phasen)[k.phase]));
  for (const f in cfg.namen) { const x = feld(cfg, k, f); if (x) dl.append(el("dt", cfg.namen[f]), el("dd", x[1], x[0] === "t-warnt" ? "t-warnt" : "")); }
  if (k.text) d.append(el("p", k.text, "t-text"));
  z.append(knopf("Schließen", () => d.close(), "primary")); d.append(dl, z);
  const t = setTimeout(() => d.close(), Tafelkarte.RUHE);
  d.addEventListener("close", () => clearTimeout(t));
}
function vorschlag() {
  const d = dialog("Vorschlag machen"), f = el("form"), fehler = el("p", "", "err"), rest = el("p", "", "t-warnt"), z = el("div", null, "t-knoepfe");
  const eingabe = (name, label, tag, max) => {
    const w = el("div"), l = el("label", label), e = el(tag); e.id = l.htmlFor = "a-" + name; e.name = name;
    if (max) e.maxLength = max; e.autocomplete = "off"; e.setAttribute("autocorrect", "off"); w.append(l, e); f.append(w); return e;
  };
  f.autocomplete = "off";
  const t = eingabe("title", "Worum geht es?", "input", 120); t.required = true;
  eingabe("text", "Was schlägst du vor? (optional)", "textarea", 2000);
  if (cfg.kategorien.length) {
    const k = eingabe("category", "Kategorie (optional)", "select");
    for (const [v, x] of [["", "–"], ...cfg.kategorien.map(c => [c.name, c.symbol + " " + c.name])]) { const o = el("option", x); o.value = v; k.append(o); }
  }
  const los = el("button", "Absenden", "primary"); z.append(los, knopf("Abbrechen", () => d.close()));
  f.append(el("p", "Ohne Namen. Gespeichert werden Text, Zeit und dieses Terminal.", "muted"), rest, fehler, z); d.append(f); t.focus();
  // Nach 60 Sekunden ohne Eingabe ist das Formular leer und zu, 10 Sekunden vorher steht es da
  let letzte = Date.now(), sendet = false;
  for (const e of ["input", "pointerdown", "keydown"]) d.addEventListener(e, () => { letzte = Date.now(); rest.textContent = ""; });
  const uhr = setInterval(() => {
    const s = Math.ceil((letzte + 60000 - Date.now()) / 1000);
    if (sendet) return;
    if (s <= 0) d.close(); else if (s <= 10) rest.textContent = `Noch da? Das Formular leert sich in ${s} s.`;
  }, 500);
  d.addEventListener("close", () => { clearInterval(uhr); f.reset(); });
  f.onsubmit = async ev => {
    ev.preventDefault(); if (sendet) return;
    sendet = los.disabled = true; fehler.textContent = "";
    let r, x = {};
    try {
      r = await fetch(basis + "vorschlag", {method: "POST", body: new URLSearchParams(new FormData(f)), redirect: "manual", signal: AbortSignal.timeout(15000)});
      x = await r.json().catch(() => ({}));
    } catch { /* unten */ }
    sendet = los.disabled = false; letzte = Date.now();
    if (!r?.ok) { fehler.textContent = x.fehler || "Das hat nicht geklappt. Bitte noch einmal versuchen."; return; }
    d.close();
    const dank = dialog("Danke!"); dank.append(el("p", "Das Team sieht sich deinen Vorschlag an. Danach steht er auf der Tafel."));
    setTimeout(() => dank.close(), 6000);
  };
}
$("a-neu").onclick = vorschlag;

// ---- Echtzeit: der Strom sagt nur, DASS sich etwas geändert hat
function version(v) { if (v && v !== VERSION && !document.querySelector("dialog[open]")) location.reload(); }
function lage(alt, text) { const l = $("t-lage"); l.className = alt ? "alt" : art === "strom" ? "live" : ""; if (l.textContent !== text) l.textContent = text; }
// Ist dieser Bildschirm noch gekoppelt? Der Strom merkt das Trennen erst, wenn er planmäßig endet (300 s);
// ohne diese Frage stünden die Karten so lange da. Der Aufruf verlängert auch das Cookie.
async function gekoppelt() {
  if (cfg.vorschau) return;
  try {
    const r = await fetch("/auth/terminal/state", {redirect: "manual", signal: AbortSignal.timeout(10000)});
    if (r.status === 401) { leer("Dieser Bildschirm ist nicht mehr gekoppelt.", "getrennt"); location.href = "/auth/terminal"; }
  } catch { /* gleich wieder */ }
}
async function holen() {
  let r, d;
  try {
    r = await fetch(basis + "karten", {redirect: "manual", signal: AbortSignal.timeout(10000)});
    if ([401, 403, 404].includes(r.status) || r.type === "opaqueredirect") return "aus";
    if (!r.ok) return false;
    d = await r.json();
  } catch { return false; }
  version(d.v); Tafelkarte.uhr(d.zeit);
  const vorher = karten, anders = JSON.stringify(cfg) !== JSON.stringify(d.cfg), da = new Map(d.karten.map(k => [k.k, k]));
  const neu = new Set(frisch ? [...da].filter(([n, k]) => JSON.stringify(vorher.get(n)) !== JSON.stringify(k)).map(([n]) => n) : []);
  const weg = [...vorher.keys()].some(n => !da.has(n)), erst = !frisch;
  cfg = d.cfg; karten = da; stand = d.stand; frisch = Date.now(); rahmen(d);
  if (erst || anders || weg || neu.size) zeichne(neu);
  return true;
}
// Mehrere Meldungen kurz nacheinander: eine Anfrage läuft, höchstens eine wartet
async function laden() {
  if (laeuft) { nochmal = true; return true; }
  laeuft = true;
  try { let x; do { nochmal = false; x = await holen(); } while (nochmal && x === true); return x; } finally { laeuft = false; }
}
function trennen() { if (quelle) { quelle.close(); quelle = null; } clearTimeout(warten); }
function spaeter(ms) { trennen(); warten = setTimeout(verbinden, ms); }
// Ausgeschaltet oder getrennt: nichts stehen lassen
function leer(text, kurz) {
  aus = true; trennen(); karten = new Map(); frisch = 0; document.querySelector("dialog[open]")?.close();
  $("a-neu").hidden = true; $("a-offen").textContent = ""; $("t-spalten").replaceChildren(el("p", text, "a-aus"));
  lage(true, kurz);
}
function dunkel() {            // und jede Minute nachsehen, ob sie wieder an ist
  leer("Diese Tafel ist gerade ausgeschaltet.", "ausgeschaltet"); gekoppelt(); warten = setTimeout(verbinden, 60000);
}
async function verbinden() {
  trennen(); if (document.hidden) return;
  const ok = await laden(); if (ok === "aus") return dunkel();
  if (!ok) { versuch++; return spaeter(Math.min(30000, 1000 * 2 ** versuch) * (.5 + Math.random() / 2)); }
  aus = false; versuch = 0; if (document.hidden) return; trennen();
  const q = quelle = new EventSource(basis + "strom?ab=" + encodeURIComponent(stand)); let offen = false;
  const merke = e => { zuletzt = frisch = Date.now(); if (e.lastEventId) stand = e.lastEventId; };
  q.onopen = () => { offen = true; art = "strom"; zuletzt = Date.now(); };
  q.addEventListener("herz", e => { merke(e); version(JSON.parse(e.data).v); });
  q.addEventListener("neu", async e => { merke(e); const x = await laden(); if (x === "aus") dunkel(); else if (!x) spaeter(1000); });
  q.addEventListener("ende", e => { merke(e); spaeter(Math.random() * 1000); });
  q.onerror = () => { if (quelle !== q) return; if (offen) return spaeter(500 + Math.random() * 1500); art = "nachfrage"; spaeter(NACHFRAGE); };
}
setInterval(() => {
  $("a-uhr").textContent = zeit(Date.now());
  if (aus || document.hidden) return;
  const grenze = (art === "nachfrage" ? NACHFRAGE : HERZ) + 5000, alt = !frisch || versuch >= 2 || Date.now() - frisch > grenze;
  if (alt && art === "strom" && quelle && Date.now() - zuletzt > grenze) spaeter(0);
  if (!frisch && !versuch) return;
  lage(alt, alt ? (frisch ? "Keine Verbindung – Stand von " + zeit(frisch) : "Keine Verbindung") : art === "nachfrage" ? "aktuell, alle 15 s" : "live");
}, 500);
// Der Bildschirm soll nicht einschlafen, wo der Browser das zulässt (nur über https)
const wach = () => { if (!document.hidden && !cfg.vorschau) navigator.wakeLock?.request("screen").catch(() => {}); };
document.addEventListener("visibilitychange", () => { if (document.hidden) trennen(); else { verbinden(); wach(); } });
setInterval(() => { if (!aus && !document.querySelector("dialog[open]")) zeichne(); }, 600000);     // die Tage zählen weiter
setInterval(gekoppelt, KOPPLUNG);
wach(); gekoppelt(); verbinden();
})();
