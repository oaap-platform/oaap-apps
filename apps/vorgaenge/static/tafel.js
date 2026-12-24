// Die Tafel im Browser (RFC-0159 §6, §7). Texte kommen nur über textContent in die Seite.
"use strict";
(() => {
const $ = i => document.getElementById(i);
const el = (t, x, c) => { const e = document.createElement(t); if (x != null) e.textContent = x; if (c) e.className = c; return e; };
const datum = s => s.split("-").reverse().join(".");
const heute = (t = Date.now()) => { const d = new Date(t); return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); };
const tagISO = t => { const d = new Date(t); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-"); };
const zeit = t => new Date(t).toLocaleTimeString("de-DE", {hour: "2-digit", minute: "2-digit"});
let uhr = 0;                                  // Uhr des Servers minus eigene, Sekunden
const jetzt = () => Date.now() + uhr * 1000;
const tage = k => Math.max(0, Math.round((heute(jetzt()) - heute(k.seit * 1000)) / 86400000));   // Kalendertage

// ---- eine Karte: für jedes Feld [Klasse, Text], leer = nichts zu zeigen
function feld(cfg, k, f) {
  if (f === "category") {
    if (!k.category) return null;
    const c = cfg.kategorien.find(x => x.name === k.category) || {color: "neutral", symbol: "●"};
    return ["t-marke c-" + c.color, c.symbol + " " + k.category];
  }
  if (f === "priority") return k.priority === "high" ? ["t-marke c-err", "↑ Priorität hoch"] : k.priority === "low" ? ["", "↓ Priorität niedrig"] : null;
  if (f === "age") {
    if (k.seit == null || k.fertig) return null;
    const t = tage(k), w = cfg.warn[k.phase], alt = w && t >= w;
    return [alt ? "t-warnt" : "", (alt ? "⚠ " : "") + (t === 0 ? "seit heute hier" : t === 1 ? "1 Tag hier" : t + " Tage hier")];
  }
  if (f === "due") {
    if (!k.due) return null;
    const h = tagISO(jetzt()), alt = k.due < h && !k.fertig;
    return [alt ? "t-warnt" : "", alt ? "⚠ überfällig seit " + datum(k.due) : k.due === h ? "heute fällig" : "bis " + datum(k.due)];
  }
  if (f === "resubmit") return k.resubmit ? [k.resubmit <= tagISO(jetzt()) ? "t-warnt" : "", "Wiedervorlage " + datum(k.resubmit)] : null;
  if (f === "responsible") return k.responsible ? ["", k.responsible] : null;
  if (f === "round") return k.round ? ["t-marke", "Runde " + k.round] : null;
  if (f === "number") return ["", k.nr];
  return k[f] ? ["", k[f]] : null;
}
const OBEN = ["category", "priority", "round"];
function karte(cfg, k) {
  const a = el("button", null, "t-karte" + (k.fertig ? " fertig" : ""));
  a.type = "button"; a.dataset.nr = k.nr;
  const kat = cfg.kategorien.find(x => x.name === k.category);
  if (kat && cfg.felder.category === "card") a.classList.add("c-" + kat.color);
  const oben = el("span", null, "t-oben"), unten = el("span", null, "t-unten");
  if (k.fertig) unten.append(el("span", (k.status === "closed" ? "✓ " : "✕ ") + k.status_text));
  else if (k.prozess) unten.append(el("span", "folgt einem Prozess"));
  for (const f of Object.keys(cfg.namen)) {
    if (cfg.felder[f] !== "card") continue;
    const x = feld(cfg, k, f);
    if (x) (OBEN.includes(f) ? oben : unten).append(el("span", x[1], x[0]));
  }
  a.append(oben, el("b", k.titel), unten);
  return a;
}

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
const PH = cfg.phasen, NAME = Object.fromEntries(PH), HERZ = cfg.herz * 1000, NACHFRAGE = 15000;
const MERKER = "oaap-tafel-ansicht-" + cfg.id;
const karten = new Map();
let stand = "", quelle = null, zuletzt = 0, frisch = 0, warten = 0, versuch = 0, art = "–", zieht = null;
try { const m = localStorage.getItem(MERKER); if (m && [...$("t-layout").options].some(o => o.value === m)) $("t-layout").value = m; } catch { /* ohne Speicher gilt die Vorgabe */ }

function zeichne(neu = new Set()) {
  if (zieht) return;                          // beim Ziehen nichts unter der Hand wegnehmen
  const fokus = document.activeElement?.dataset?.nr, raster = el("div", null, "t-raster " + $("t-layout").value + " " + cfg.design);
  for (const [p, n] of PH) {
    const s = el("section", null, "t-spalte"), h = el("h2", n), ks = [...karten.values()].filter(k => k.phase === p);
    s.dataset.phase = p; s.setAttribute("aria-label", n);
    h.append(el("span", ks.filter(k => !k.fertig).length)); s.append(h);
    ks.sort((a, b) => a.fertig - b.fertig || (b.priority === "high") - (a.priority === "high") || (a.seit || 0) - (b.seit || 0) || (a.nr < b.nr ? -1 : 1));
    const box = el("div", null, "t-karten");
    for (const k of ks) {
      const a = karte(cfg, k);
      if (neu.has(k.nr)) a.classList.add("neu");
      a.onclick = () => details(k.nr);
      if (k.darf && !k.prozess) {
        a.draggable = true;
        a.ondragstart = e => { zieht = k; a.classList.add("zieht"); e.dataTransfer.setData("text/plain", k.nr); e.dataTransfer.effectAllowed = "move"; };
        a.ondragend = () => { zieht = null; zeichne(); };
      }
      box.append(a);
    }
    s.append(ks.length ? box : el("p", "Keine Karten", "t-leer"));
    const passt = () => zieht && zieht.phase !== p && p !== "suggestion";
    s.ondragover = e => { if (passt()) { e.preventDefault(); s.classList.add("ziel"); } };
    s.ondragleave = e => { if (!s.contains(e.relatedTarget)) s.classList.remove("ziel"); };
    s.ondrop = e => { if (!passt()) return; e.preventDefault(); const k = zieht; zieht = null; schieben(k, p); };
    raster.append(s);
  }
  const quer = $("t-spalten").firstChild?.scrollLeft || 0;
  $("t-spalten").replaceChildren(raster); raster.scrollLeft = quer;
  if (fokus) raster.querySelector(`[data-nr="${CSS.escape(fokus)}"]`)?.focus({preventScroll: true});
}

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
  for (const v of k.verlauf) if (v.grund) d.append(el("p", `${v.von} → ${v.nach}, ${v.wer}: ${v.grund}`, "muted"));
  const mach = async (a, x) => { const f = await tun(a, {number: k.nr, ...x}); if (f) fehler.textContent = f; else d.close(); };
  const z = el("div", null, "t-knoepfe");
  if (k.darf && !k.prozess) {
    const i = PH.findIndex(x => x[0] === k.phase);
    for (const [p, n] of PH.slice(1)) if (p !== k.phase)
      z.append(knopf((PH.findIndex(x => x[0] === p) > i ? "→ " : "← ") + n, () => { d.close(); schieben(k, p); }, PH[i + 1]?.[0] === p ? "primary" : ""));
    if (k.phase === "act" && k.schliessen) z.append(knopf("✓ Fertig", () => mach("fertig", {}), "primary"));
    if (k.phase === "suggestion" && k.ablehnen) z.append(knopf("Ablehnen", async () => {
      const g = await grund("Vorschlag ablehnen", "Begründung (die vorschlagende Person sieht sie)", "Ablehnen"); if (g !== null) mach("ablehnen", {reason: g}); }));
  }
  d.append(z);
  if (k.werte) {
    const w = k.werte, f = el("form"), g = el("div", null, "t-felder"); g.append(...kartenfelder(w));
    if ("responsible" in w) g.append(eingabe("responsible", "Verantwortlich", "select", w.responsible, [["", "– niemand –"], ...k.personen.map(p => [p.id, p.name])]));
    if ("resubmit" in w) g.append(eingabe("resubmit", "Wiedervorlage", "date", w.resubmit));
    const y = el("div", null, "t-knoepfe"); y.append(el("button", "Speichern"));
    if (k.ablehnen) y.append(knopf("Von der Tafel nehmen", () => mach("abnehmen", {})));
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
  f.append(t, b, g, fehler, z); d.append(f); t.lastChild.focus();
  f.onsubmit = async e => { e.preventDefault(); los.disabled = true; const x = await tun("neu", Object.fromEntries(new FormData(f))); los.disabled = false; if (x) fehler.textContent = x; else d.close(); };
}

// ---- Echtzeit
function lage(alt, text) { const l = $("t-lage"); l.className = alt ? "alt" : art === "strom" ? "live" : ""; if (l.textContent !== text) l.textContent = text; }
// Ganze Tafel oder einzelne Karten. true = aktuell, "aus" = Zugang beendet
async function laden(nrs) {
  let r, d;
  try {
    r = await fetch(basis + "karten" + (nrs ? "?nr=" + nrs.map(encodeURIComponent).join(",") : ""), {redirect: "manual", signal: AbortSignal.timeout(10000)});
    if ([401, 403, 404].includes(r.status) || r.type === "opaqueredirect") return "aus";
    if (!r.ok) return false;
    d = await r.json();
  } catch { return false; }
  uhr = d.zeit - Date.now() / 1000;
  const vorher = new Map([...karten].map(([n, k]) => [n, JSON.stringify(k)])), erst = !frisch, da = new Map(d.karten.map(k => [k.nr, k]));
  for (const n of nrs || [...karten.keys()]) if (!da.has(n)) karten.delete(n);
  for (const [n, k] of da) karten.set(n, k);
  if (!nrs) { stand = d.stand; $("t-verdeckt").textContent = d.verdeckt ? (d.verdeckt === 1 ? "1 weitere Karte darfst" : d.verdeckt + " weitere Karten darfst") + " du nicht lesen." : ""; }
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
  q.addEventListener("herz", merke);
  q.addEventListener("karten", async e => { merke(e); const x = await laden(JSON.parse(e.data).nr); if (x === "aus") beendet(); else if (!x) spaeter(1000); });
  q.addEventListener("alles", e => { merke(e); einstellungen(); spaeter(0); });
  q.addEventListener("ende", e => { merke(e); spaeter(Math.random() * 1000); });
  q.onerror = () => { if (quelle !== q) return; if (offen) return spaeter(500 + Math.random() * 1500); art = "nachfrage"; spaeter(NACHFRAGE); };
}
// Die Tafel wurde neu eingerichtet: Aussehen aus der Seite holen, ohne neu zu laden
async function einstellungen() {
  try {
    const t = await fetch(location.pathname, {redirect: "manual", signal: AbortSignal.timeout(10000)}).then(r => r.ok ? r.text() : "");
    const n = new DOMParser().parseFromString(t, "text/html").getElementById("tafel");
    if (n) { Object.assign(cfg, JSON.parse(n.dataset.cfg)); wurzel.querySelector("h1").textContent = n.querySelector("h1").textContent; zeichne(); }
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
$("t-voll").onclick = () => document.fullscreenElement ? document.exitFullscreen() : wurzel.requestFullscreen?.();
if ($("t-neu")) $("t-neu").onclick = neueKarte;
verbinden();
})();
