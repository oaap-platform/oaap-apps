// Die Tafel im Browser (RFC-0159 §6, §7). Texte kommen nur über textContent in die Seite.
"use strict";
(() => {
const $ = i => document.getElementById(i);
const {el, tagISO, zeit, feld, karte} = Tafelkarte;

// ---- Vorschau beim Einrichten
const form = $("t-form");
if (form) {
  const cfg = JSON.parse($("t-vorschau").dataset.cfg);
  const zeig = () => {
    const v = new FormData(form);
    for (const f in cfg.felder) cfg.felder[f] = v.get("f_" + f);
    for (const p in cfg.warn) cfg.warn[p] = +v.get("w_" + p);
    cfg.kategorien = [];
    for (let i = 0; v.has("c_name_" + i); i++) if (v.get("c_name_" + i).trim())
      cfg.kategorien.push({name: v.get("c_name_" + i).trim(), color: v.get("c_color_" + i), symbol: v.get("c_symbol_" + i).trim() || "●"});
    const s = Date.now() / 1000, kat = i => (cfg.kategorien[i] || {}).name, in3 = tagISO(Date.now() + 3 * 864e5), vor2 = tagISO(Date.now() - 2 * 864e5);
    const w = $("t-vorschau"); w.className = v.get("design");
    w.replaceChildren(
      karte(cfg, {nr: "V-2027-0012", titel: "Ölspur an der Presse", phase: "do", seit: s - 16 * 86400, category: kat(0), priority: "high", due: vor2, responsible: "Kim Beispiel", asset: "Presse 2", unit: v.get("unit"), round: 2}),
      karte(cfg, {nr: "V-2027-0015", titel: "Werkzeugwagen fest zuordnen", phase: "plan", seit: s - 3 * 86400, category: kat(2), priority: "normal", due: in3, resubmit: in3, responsible: "Team", unit: v.get("unit")}));
    w.querySelectorAll("button").forEach(b => { b.tabIndex = -1; });
  };
  form.addEventListener("input", zeig); zeig();
}

// ---- die Tafel
const wurzel = $("tafel");
if (!wurzel) return;
const cfg = JSON.parse(wurzel.dataset.cfg), basis = "/tafel/" + encodeURIComponent(cfg.id) + "/";
const VERSION = cfg.v;                       // die Version, mit der DIESE Seite geladen wurde
const PH = cfg.phasen, NAME = Object.fromEntries(PH), HERZ = cfg.herz * 1000, NACHFRAGE = 15000;
const MERKER = "oaap-tafel-ansicht-" + cfg.id;
const karten = new Map();
let stand = "", quelle = null, zuletzt = 0, frisch = 0, warten = 0, versuch = 0, art = "–", zieht = null;
try { const m = localStorage.getItem(MERKER); if (m && [...$("t-layout").options].some(o => o.value === m)) $("t-layout").value = m; } catch { /* ohne Speicher gilt die Vorgabe */ }

const kopf = () => $("t-spalten").firstChild;
function zeichne(neu = new Set()) {
  if (zieht) return;                          // beim Ziehen nichts unter der Hand wegnehmen
  const fokus = document.activeElement?.dataset?.nr, ansicht = $("t-layout").value;
  const raster = Tafelkarte.raster(cfg, ansicht, cfg.design, [...karten.values()], neu, {
    klick: k => { Tafelkarte.ruhe(); details(k.nr); },
    karte: (a, k) => {
      if (!k.darf || k.prozess) return;
      a.draggable = true;
      a.ondragstart = e => { zieht = k; a.classList.add("zieht"); e.dataTransfer.setData("text/plain", k.nr); e.dataTransfer.effectAllowed = "move"; };
      a.ondragend = () => { zieht = null; zeichne(); };
    },
    spalte: (s, p) => {
      const passt = () => zieht && zieht.phase !== p && p !== "suggestion";
      s.ondragover = e => { if (passt()) { e.preventDefault(); s.classList.add("ziel"); } };
      s.ondragleave = e => { if (!s.contains(e.relatedTarget)) s.classList.remove("ziel"); };
      s.ondrop = e => { if (!passt()) return; e.preventDefault(); const k = zieht; zieht = null; schieben(k, p); };
    }});
  const quer = kopf()?.scrollLeft || 0;
  $("t-spalten").replaceChildren(raster); raster.scrollLeft = quer;
  if (ansicht === "hall") Tafelkarte.blaettern(raster);
  if (fokus) raster.querySelector(`[data-nr="${CSS.escape(fokus)}"]`)?.focus({preventScroll: true});
}
Tafelkarte.halle(kopf);

// ---- Dialoge
function dialog(titel) {
  const d = el("dialog", null, "t-dialog"); d.append(el("h2", titel));
  (document.fullscreenElement || document.body).append(d);
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", e => { if (e.target === d) d.close(); });
  d.showModal(); return d;
}
function knopf(text, fn, cls) { const b = el("button", text, cls); b.type = "button"; b.onclick = fn; return b; }
function eingabe(name, label, typ, wert, wahl) {
  const w = el("div"), l = el("label", label), e = el(typ === "select" ? "select" : typ === "textarea" ? "textarea" : "input");
  e.id = l.htmlFor = "te-" + name; e.name = name;
  if (wahl) for (const [v, t] of wahl) { const o = el("option", t); o.value = v; e.append(o); }
  if (e.tagName === "INPUT") e.type = typ;
  e.value = wert || ""; w.append(l, e); return w;
}
function meldung(text) { const d = dialog("Nicht möglich"); d.append(el("p", text)); const z = el("div", null, "t-knoepfe"); z.append(knopf("Schließen", () => d.close(), "primary")); d.append(z); }
// Was auf einem Bildschirm in der Halle zu lesen ist, sagt die Eingabe dazu
const HALLE = "Steht auf dem Bildschirm in der Halle, sobald jemand aus dem Bereich es gesichtet hat. Bitte keine Namen.";
const hallentext = w => {
  const e = eingabe("public_text", "Text für den Bildschirm (optional)", "textarea", w.public_text);
  e.lastChild.maxLength = 500; e.append(el("p", HALLE, "muted")); return e;
};
const kartenfelder = w => [
  eingabe("category", "Kategorie", "select", w.category, [["", "–"], ...cfg.kategorien.map(c => [c.name, c.symbol + " " + c.name]),
    ...(w.category && !cfg.kategorien.some(c => c.name === w.category) ? [[w.category, w.category]] : [])]),
  eingabe("priority", "Priorität", "select", w.priority || "normal", cfg.prioritaeten),
  eingabe("due", "Termin", "date", w.due), eingabe("asset", "Maschine / Objekt", "text", w.asset)];

// Eine Aktion schicken. Text = Fehler, "" = gut. Die eigene Karte kommt gleich, nicht erst über den Strom.
async function tun(aktion, daten) {
  let r;
  try { r = await fetch(basis + aktion, {method: "POST", body: new URLSearchParams(daten), redirect: "manual", signal: AbortSignal.timeout(15000)}); }
  catch { return "Keine Verbindung. Es wurde nichts bestätigt; bitte die Karte prüfen."; }
  if (r.type === "opaqueredirect" || r.status === 401) return "Bitte die Seite neu laden und wieder anmelden.";
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { laden(); return d.fehler || "Das hat nicht geklappt (" + r.status + ")."; }
  await laden([d.nr]); return "";
}
function grund(titel, frage, knopftext) {
  return new Promise(ok => {
    const d = dialog(titel), f = el("form"), e = eingabe("reason", frage, "textarea", ""), z = el("div", null, "t-knoepfe");
    let antwort = null; e.lastChild.required = true; e.lastChild.maxLength = 2000;
    const b = el("button", knopftext, "primary"); z.append(b, knopf("Abbrechen", () => d.close())); f.append(e, z); d.append(f);
    f.onsubmit = ev => { ev.preventDefault(); antwort = e.lastChild.value; d.close(); };
    d.addEventListener("close", () => ok(antwort)); e.lastChild.focus();
  });
}
async function schieben(k, nach) {
  let reason = "";
  if (k.phase === "check" && nach === "plan") {
    reason = await grund("Zurück nach Plan", "Was hat nicht gewirkt? Die Karte geht in die nächste Runde.", "Zurück nach Plan");
    if (reason === null) return zeichne();
  }
  const f = await tun("schieben", {number: k.nr, from: k.phase, to: nach, reason});
  if (f) meldung(f);
  zeichne();
}
async function details(nr) {
  const k = await fetch(basis + "karte/" + encodeURIComponent(nr), {redirect: "manual"}).then(r => r.ok ? r.json() : null).catch(() => null);
  if (!k) return meldung("Diese Karte lässt sich gerade nicht öffnen.");
  const d = dialog(k.titel), dl = el("dl"), fehler = el("p", "", "err");
  const zeile = (a, b, c) => dl.append(el("dt", a), el("dd", b, c));
  zeile("Spalte", NAME[k.phase]); zeile("Status", k.status_text);
  for (const f in cfg.namen) { const x = cfg.felder[f] !== "hidden" && feld(cfg, k, f); if (x) zeile(cfg.namen[f], x[1], x[0] === "t-warnt" ? "t-warnt" : ""); }
  d.append(dl); if (k.body) d.append(el("p", k.body, "t-text"));
  if (k.public_text) d.append(el("p", "Auf dem Bildschirm: " + k.public_text, "t-text"));
  if (k.ungesichtet) d.append(el("p", "Noch nicht gesichtet: Der Bildschirm zählt diese Karte nur. Mit „Auf die Tafel“, oder sobald ihr sie verschiebt, zeigt er den Titel"
    + (k.public_text ? " und den Text für den Bildschirm" : "") + ". Namen bitte vorher herausnehmen.", "muted"));
  for (const v of k.verlauf) if (v.grund) d.append(el("p", `${v.von} → ${v.nach}, ${v.wer}: ${v.grund}`, "muted"));
  const mach = async (a, x) => { const f = await tun(a, {number: k.nr, ...x}); if (f) fehler.textContent = f; else d.close(); };
  const z = el("div", null, "t-knoepfe");
  if (k.ungesichtet && k.ablehnen) z.append(knopf("Auf die Tafel", () => mach("freigeben", {title: k.titel, text: k.public_text}), "primary"));
  if (k.darf && !k.prozess) {
    const i = PH.findIndex(x => x[0] === k.phase);
    for (const [p, n] of PH.slice(1)) if (p !== k.phase)
      z.append(knopf((PH.findIndex(x => x[0] === p) > i ? "→ " : "← ") + n, () => { d.close(); schieben(k, p); }, PH[i + 1]?.[0] === p && !k.ungesichtet ? "primary" : ""));
    if (k.phase === "act" && k.schliessen) z.append(knopf("✓ Fertig", () => mach("fertig", {}), "primary"));
    if (k.phase === "suggestion" && k.ablehnen) z.append(knopf("Ablehnen", async () => {
      const g = await grund("Vorschlag ablehnen", "Begründung (steht im Vorgang; wer ihn mit Anmeldung gemeldet hat, sieht sie)", "Ablehnen"); if (g !== null) mach("ablehnen", {reason: g}); }));
  }
  d.append(z);
  if (k.werte) {
    const w = k.werte, f = el("form"), g = el("div", null, "t-felder"), t = eingabe("title", "Titel", "text", w.title);
    t.lastChild.required = true; t.lastChild.maxLength = 200;
    if (cfg.bildschirm) t.append(el("p", HALLE, "muted"));
    f.append(t); g.append(...kartenfelder(w));
    if ("responsible" in w) g.append(eingabe("responsible", "Verantwortlich", "select", w.responsible, [["", "– niemand –"], ...k.personen.map(p => [p.id, p.name])]));
    if ("resubmit" in w) g.append(eingabe("resubmit", "Wiedervorlage", "date", w.resubmit));
    const y = el("div", null, "t-knoepfe"); y.append(el("button", "Speichern"));
    if (k.ablehnen) y.append(knopf("Von der Tafel nehmen", () => mach("abnehmen", {})));
    if (cfg.bildschirm || w.public_text) f.append(hallentext(w));
    f.append(g, y); f.onsubmit = e => { e.preventDefault(); mach("karte", Object.fromEntries(new FormData(f))); };
    d.append(el("h2", "Ändern"), f);
  }
  const u = el("div", null, "t-knoepfe"), a = el("a", "Ganzer Vorgang " + k.nr, "oaap-btn"); a.href = k.url;
  u.append(a, knopf("Schließen", () => d.close())); d.append(fehler, u);
}
function neueKarte() {
  const d = dialog("Neue Karte"), f = el("form"), g = el("div", null, "t-felder"), fehler = el("p", "", "err");
  const t = eingabe("title", "Worum geht es?", "text", ""), b = eingabe("body", "Beschreibung (optional)", "textarea", "");
  t.lastChild.required = true; t.lastChild.maxLength = 200; b.lastChild.maxLength = 10000;
  g.append(eingabe("phase", "Spalte", "select", "suggestion", cfg.neu === "triage" ? PH : PH.slice(0, 1)), ...kartenfelder({}));
  const z = el("div", null, "t-knoepfe"), los = el("button", "Anlegen", "primary"); z.append(los, knopf("Abbrechen", () => d.close()));
  f.append(t);
  if (cfg.bildschirm && cfg.neu === "triage") { t.append(el("p", HALLE, "muted")); f.append(hallentext({})); }
  f.append(b, g, fehler, z); d.append(f); t.querySelector("input").focus();
  f.onsubmit = async e => { e.preventDefault(); los.disabled = true; const x = await tun("neu", Object.fromEntries(new FormData(f))); los.disabled = false; if (x) fehler.textContent = x; else d.close(); };
}

// ---- Echtzeit
function lage(alt, text) { const l = $("t-lage"); l.className = alt ? "alt" : art === "strom" ? "live" : ""; if (l.textContent !== text) l.textContent = text; }
// Die App wurde erneuert: diese Seite lädt sich neu, aber nicht unter einer offenen Eingabe
function version(v) { if (v && v !== VERSION && !document.querySelector("dialog[open]") && !zieht) location.reload(); }
// Ganze Tafel oder einzelne Karten. true = aktuell, "aus" = Zugang beendet
async function laden(nrs) {
  let r, d;
  try {
    r = await fetch(basis + "karten" + (nrs ? "?nr=" + nrs.map(encodeURIComponent).join(",") : ""), {redirect: "manual", signal: AbortSignal.timeout(10000)});
    if ([401, 403, 404].includes(r.status) || r.type === "opaqueredirect") return "aus";
    if (!r.ok) return false;
    d = await r.json();
  } catch { return false; }
  version(d.v); Tafelkarte.uhr(d.zeit);
  const vorher = new Map([...karten].map(([n, k]) => [n, JSON.stringify(k)])), erst = !frisch, da = new Map(d.karten.map(k => [k.nr, k]));
  for (const n of nrs || [...karten.keys()]) if (!da.has(n)) karten.delete(n);
  for (const [n, k] of da) karten.set(n, k);
  if (!nrs) { stand = d.stand; $("t-verdeckt").textContent = d.verdeckt ? (d.verdeckt === 1 ? "1 weitere Karte darfst" : d.verdeckt + " weitere Karten darfst") + " du nicht lesen." : "";
    if (String(d.runde) !== $("t-runde")?.dataset.nr) einstellungen(); }
  frisch = Date.now();
  const neu = new Set(erst ? [] : [...da].filter(([n, k]) => vorher.get(n) !== JSON.stringify(k)).map(([n]) => n));
  if (erst || neu.size || vorher.size !== karten.size || [...vorher.keys()].some(n => !karten.has(n))) zeichne(neu);
  return true;
}
function trennen() { if (quelle) { quelle.close(); quelle = null; } clearTimeout(warten); }
function spaeter(ms) { trennen(); warten = setTimeout(verbinden, ms); }
function beendet() { trennen(); karten.clear(); zeichne(); art = "aus"; lage(true, "Zugang beendet – bitte neu laden"); }
async function verbinden() {
  trennen(); if (document.hidden || art === "aus") return;
  const ok = await laden(); if (ok === "aus") return beendet();
  if (!ok) { versuch++; return spaeter(Math.min(30000, 1000 * 2 ** versuch) * (.5 + Math.random() / 2)); }     // gestreut, nicht alle zugleich
  versuch = 0; if (document.hidden) return; trennen();
  const q = quelle = new EventSource(basis + "strom?ab=" + encodeURIComponent(stand)); let offen = false;
  const merke = e => { zuletzt = frisch = Date.now(); if (e.lastEventId) stand = e.lastEventId; };
  q.onopen = () => { offen = true; art = "strom"; zuletzt = Date.now(); };
  q.addEventListener("herz", e => { merke(e); version(JSON.parse(e.data).v); });
  q.addEventListener("karten", async e => { merke(e); const x = await laden(JSON.parse(e.data).nr); if (x === "aus") beendet(); else if (!x) spaeter(1000); });
  q.addEventListener("alles", e => { merke(e); einstellungen(); spaeter(0); });
  q.addEventListener("ende", e => { merke(e); spaeter(Math.random() * 1000); });
  q.onerror = () => { if (quelle !== q) return; if (offen) return spaeter(500 + Math.random() * 1500); art = "nachfrage"; spaeter(NACHFRAGE); };
}
// „Letzte Teamrunde“ (RFC-0163): kommt fertig vom Server; hier nur der Austausch und die Ortszeit
function runde(neu) {
  const alt = $("t-runde");
  if (neu && alt) { neu.open = alt.open; alt.replaceWith(neu); }
  const t = $("t-runde")?.querySelector("time");
  if (t) t.textContent = new Date(t.dataset.t).toLocaleString("de-DE", {weekday: "long", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit"}) + " Uhr";
}
runde();
// Die Tafel wurde neu eingerichtet: Aussehen aus der Seite holen, ohne neu zu laden
async function einstellungen() {
  try {
    const t = await fetch(location.pathname, {redirect: "manual", signal: AbortSignal.timeout(10000)}).then(r => r.ok ? r.text() : "");
    const n = new DOMParser().parseFromString(t, "text/html").getElementById("tafel");
    if (n) { Object.assign(cfg, JSON.parse(n.dataset.cfg)); wurzel.querySelector("h1").textContent = n.querySelector("h1").textContent; runde(n.querySelector("#t-runde")); zeichne(); }
  } catch { /* beim nächsten Mal */ }
}
setInterval(() => {
  if (art === "aus" || document.hidden) return;
  const grenze = (art === "nachfrage" ? NACHFRAGE : HERZ) + 5000, alt = !frisch || versuch >= 2 || Date.now() - frisch > grenze;
  if (alt && art === "strom" && quelle && Date.now() - zuletzt > grenze) spaeter(0);          // still gestorbene Verbindung
  if (!frisch && !versuch) return;
  lage(alt, alt ? (frisch ? "Keine Verbindung – Stand von " + zeit(frisch) : "Keine Verbindung") : art === "nachfrage" ? "aktuell, alle 15 s" : "live");
}, 500);
// Ein verdeckter Reiter hält keine Verbindung: über HTTP/1.1 erlaubt der Browser nur sechs je Adresse
document.addEventListener("visibilitychange", () => document.hidden ? trennen() : verbinden());
setInterval(() => zeichne(), 600000);          // die Tage zählen auch ohne Änderung weiter
$("t-layout").onchange = () => { try { localStorage.setItem(MERKER, $("t-layout").value); } catch { /* gilt dann nur jetzt */ } zeichne(); };
document.addEventListener("fullscreenchange", () => zeichne());
$("t-voll").onclick = () => document.fullscreenElement ? document.exitFullscreen() : wurzel.requestFullscreen?.();
if ($("t-neu")) $("t-neu").onclick = neueKarte;
verbinden();
})();
