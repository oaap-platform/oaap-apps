// Die Karte einer Maschine im Raum: aktuelle Werte aus der Tafel des Chats (RFC-0167 §5). Hier wird nur gerechnet und gemalt.
// Was die Werte bedeuten, sagt ihre Beschriftung: „Zustand“ oder „Status“ gibt Farbe und Lampe, „12 von 40“ wird ein Balken.
export const FARBEN = { gruen: ["#16a34a", "#fff"], gelb: ["#f5b301", "#1a1a1a"], rot: ["#dc2626", "#fff"], blau: ["#2563eb", "#fff"], "": ["#475569", "#fff"] };
const WORTE = [["rot", /stör|fehler|defekt|not-?halt/], ["gelb", /rüst|wart|pause/], ["gruen", /^produ|läuft|in betrieb|fertigt/], ["blau", /^fertig/]];
const WEG = 30000, LEER = "–";
// Ein unbekanntes Wort bekommt keine Farbe: Eine falsche Lampe ist schlimmer als keine
export const farbe = wort => (WORTE.find(([, w]) => w.test(String(wort).toLowerCase())) || [""])[0];
export const anteil = text => { const m = /^(\d+) von (\d+)$/.exec(text); return m && +m[2] ? Math.min(1, m[1] / m[2]) : null; };
export const alter = ms => ms < 5000 ? "gerade eben" : ms < 60000 ? `vor ${Math.floor(ms / 5000) * 5} s` : `vor ${Math.floor(ms / 60000)} min`;
// Q: {werte, seit, fehler} → was auf der Karte steht. Gestörte Verbindung: Lampen aus, die alten Werte noch 30 s und als alt bezeichnet
export function lage(Q, jetzt, schild = []) {
  const alt = jetzt - Q.seit, da = Q.werte && !(Q.fehler && alt > WEG) ? Q.werte : null;
  if (!da) return { zustand: "", farbe: "", lampe: "", balken: null, zeilen: schild.slice(0, 5), fuss: Q.fehler ? "Keine aktuellen Werte. " + Q.fehler : "Werte werden gelesen …", alt: !!Q.fehler };
  const z = da.find(x => /^(zustand|status)$/i.test(x.label) && x.value !== LEER), b = da.find(x => anteil(x.value) !== null), f = z ? farbe(z.value) : "";
  const zeilen = [...da.filter(x => x !== z && x !== b && x.value !== LEER).map(x => [x.label, x.value + (x.unit ? " " + x.unit : "")]), ...schild].slice(0, b ? 4 : 5);
  return { zustand: z ? z.value : "", farbe: f, lampe: Q.fehler || f === "blau" ? "" : f, balken: b ? { text: `${b.label}: ${b.value}`, teil: anteil(b.value) } : null, zeilen, fuss: "Stand " + alter(alt) + (Q.fehler ? ", Verbindung gestört" : ""), alt: !!Q.fehler };
}
export const GROSS = [900, 780];
export function male(g, titel, K, kurz) {
  const [b, h] = GROSS, r = 55, miss = t => g.measureText(t).width, schrift = (s, w = "") => { g.font = `${w} ${s}px system-ui`; };
  g.fillStyle = "rgba(16,35,63,.95)"; g.beginPath(); g.roundRect(0, 0, b, h, 40); g.fill(); g.textBaseline = "middle"; g.textAlign = "left"; g.fillStyle = "#fff"; schrift(76, 600); g.fillText(kurz(titel, miss, b - 2 * r), r, 80);
  let y = 150;
  if (K.zustand) { const [grund, wort] = K.alt ? FARBEN[""] : FARBEN[K.farbe]; g.fillStyle = grund; g.beginPath(); g.roundRect(r, y, b - 2 * r, 116, 24); g.fill(); g.fillStyle = wort; schrift(72, 700); g.fillText(kurz(K.zustand, miss, b - 2 * r - 70), r + 35, y + 60); y += 140; }
  if (K.balken) { schrift(48); g.fillStyle = "#fff"; g.fillText(kurz(K.balken.text, miss, b - 2 * r), r, y + 30); g.fillStyle = "#33496b"; g.beginPath(); g.roundRect(r, y + 66, b - 2 * r, 30, 15); g.fill();
    if (K.balken.teil > 0) { g.fillStyle = "#5cc4ff"; g.beginPath(); g.roundRect(r, y + 66, Math.max(30, (b - 2 * r) * K.balken.teil), 30, 15); g.fill(); } y += 116; }
  const zeile = Math.min(84, (h - 80 - y) / Math.max(1, K.zeilen.length)), s = Math.min(48, zeile * .66);
  K.zeilen.forEach(([k, w], i) => { const m = y + (i + .5) * zeile; schrift(s); g.fillStyle = "#b9c9e2"; schrift(s, 600); const wert = Math.min(miss(w), 480); schrift(s); const links = kurz(k, miss, b - 2 * r - 30 - wert); g.fillText(links, r, m); const platz = b - 2 * r - 30 - miss(links); schrift(s, 600); g.fillStyle = "#fff"; g.textAlign = "right"; g.fillText(kurz(w, miss, platz), b - r, m); g.textAlign = "left"; });
  schrift(34); g.fillStyle = K.alt ? "#ffd27a" : "#b9c9e2"; g.fillText(kurz(K.fuss, miss, b - 2 * r), r, h - 42);
}
