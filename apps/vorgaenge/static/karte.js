// Karten und Spalten (RFC-0159 §6): für die Tafel (tafel.js) und den Bildschirm (anzeige.js).
// Texte kommen nur über textContent in die Seite.
"use strict";
window.Tafelkarte = (() => {
const el = (t, x, c) => { const e = document.createElement(t); if (x != null) e.textContent = x; if (c) e.className = c; return e; };
const datum = s => s.split("-").reverse().join(".");
const heute = (t = Date.now()) => { const d = new Date(t); return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); };
const tagISO = t => { const d = new Date(t); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, "0"), String(d.getDate()).padStart(2, "0")].join("-"); };
const zeit = t => new Date(t).toLocaleTimeString("de-DE", {hour: "2-digit", minute: "2-digit"});
let versatz = 0;                              // Uhr des Servers minus eigene, Sekunden
const jetzt = () => Date.now() + versatz * 1000;
const uhr = serverzeit => { versatz = serverzeit - Date.now() / 1000; };
const tage = k => Math.max(0, Math.round((heute(jetzt()) - heute(k.seit * 1000)) / 86400000));   // Kalendertage
const kennung = k => k.k || k.nr;             // ein Bildschirm kennt keine Vorgangsnummern

// ---- für jedes Feld [Klasse, Text], leer = nichts zu zeigen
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
  if (f === "round") return k.round ? ["t-marke", "Runde " + k.round] : null;
  if (f === "number") return k.nr ? ["", k.nr] : null;
  return k[f] ? ["", k[f]] : null;
}
const OBEN = ["category", "priority", "round"], HALLE = ["category", "priority", "age"];
function karte(cfg, k, halle) {
  const a = el("button", null, "t-karte" + (k.fertig ? " fertig" : ""));
  a.type = "button"; a.dataset.nr = kennung(k);
  const kat = cfg.kategorien.find(x => x.name === k.category);
  if (kat && cfg.felder.category === "card") a.classList.add("c-" + kat.color);
  const oben = el("span", null, "t-oben"), unten = el("span", null, "t-unten");
  if (k.ungesichtet) oben.append(el("span", "noch nicht gesichtet", "t-marke"));
  if (k.fertig) unten.append(el("span", k.status && k.status !== "closed" ? "✕ " + k.status_text : "✓ " + (k.status_text || "fertig")));
  else if (k.prozess) unten.append(el("span", "folgt einem Prozess"));
  for (const f of Object.keys(cfg.namen)) {
    if (cfg.felder[f] !== "card" || halle && !HALLE.includes(f)) continue;
    const x = feld(cfg, k, f);
    if (x) (OBEN.includes(f) ? oben : unten).append(el("span", x[1], x[0]));
  }
  a.append(oben, el("b", k.titel), unten);
  return a;
}

// ---- die Spalten. haken: klick(k), karte(a, k), spalte(s, phase)
function raster(cfg, ansicht, groesse, liste, neu, haken) {
  const r = el("div", null, "t-raster " + ansicht + " " + groesse);
  for (const [p, n] of cfg.phasen) {
    const s = el("section", null, "t-spalte"), h = el("h2", n), ks = liste.filter(k => k.phase === p);
    s.dataset.phase = p; s.setAttribute("aria-label", n);
    h.append(el("span", null, "t-seite"), el("span", ks.filter(k => !k.fertig).length)); s.append(h);
    ks.sort((a, b) => a.fertig - b.fertig || (b.priority === "high") - (a.priority === "high") || (a.seit || 0) - (b.seit || 0) || (kennung(a) < kennung(b) ? -1 : 1));
    const box = el("div", null, "t-karten");
    for (const k of ks) {
      const a = karte(cfg, k, ansicht === "hall");
      if (neu.has(kennung(k))) a.classList.add("neu");
      a.onclick = () => haken.klick(k);
      haken.karte?.(a, k);
      box.append(a);
    }
    s.append(ks.length ? box : el("p", "Keine Karten", "t-leer"));
    haken.spalte?.(s, p);
    r.append(s);
  }
  return r;
}

// ---- Halle: jede Spalte zeigt so viele Karten, wie hineinpassen, und blättert
const seiten = new Map(), BLATT = 15000, RUHE = 60000;
let ruhtBis = 0;
const ruhe = () => { ruhtBis = Date.now() + RUHE; };
function blaettern(r, weiter) {
  const voll = innerWidth >= 900;             // am Handy stehen die Spalten untereinander
  r.style.height = voll ? Math.max(320, innerHeight - r.getBoundingClientRect().top - scrollY - 16) + "px" : "";
  for (const s of r.querySelectorAll(".t-spalte")) {
    const box = s.querySelector(".t-karten"), z = s.querySelector(".t-seite"), p = s.dataset.phase;
    if (!box) { seiten.delete(p); continue; }
    const ks = [...box.children]; ks.forEach(k => { k.hidden = false; });
    const luft = parseFloat(getComputedStyle(box).rowGap) || 0, platz = box.clientHeight, blatt = [[]];
    let h = 0;
    for (const k of ks) {
      if (voll && blatt.at(-1).length && h + k.offsetHeight > platz) { blatt.push([]); h = 0; }
      blatt.at(-1).push(k); h += k.offsetHeight + luft;
    }
    // Was sich gerade geändert hat, soll man sehen: auf dessen Blatt springen
    const frisch = weiter ? -1 : blatt.findIndex(b => b.some(k => k.classList.contains("neu")));
    const i = frisch >= 0 ? frisch : ((seiten.get(p) || 0) + (weiter ? 1 : 0)) % blatt.length;
    seiten.set(p, i);
    ks.forEach(k => { k.hidden = !blatt[i].includes(k); });
    z.textContent = blatt.length > 1 ? `${i + 1} / ${blatt.length}` : "";
  }
}
// hole() liefert das Raster, das gerade in der Seite steht
function halle(hole) {
  setInterval(() => { const r = hole(); if (r?.matches(".hall") && Date.now() > ruhtBis && !document.querySelector("dialog[open]")) blaettern(r, true); }, BLATT);
  addEventListener("resize", () => { const r = hole(); if (r?.matches(".hall")) blaettern(r); });
}
return {el, datum, tagISO, zeit, uhr, kennung, feld, karte, raster, blaettern, halle, ruhe, RUHE};
})();
