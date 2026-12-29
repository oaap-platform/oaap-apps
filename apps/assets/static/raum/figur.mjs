// Bild als Aufsteller. Rechnen ohne Browser, darum mit node testbar.
import * as G from "./geometrie.mjs";
const OBEN = [0, 1, 0];
// Steht mit der Unterkante auf S.t, ist hoehe Meter hoch und schaut immer zur Person. r = {b, h} Bildmaß
export function figur(S, hoehe, auge, r) {
  const w = [auge[0] - S.t[0], 0, auge[2] - S.t[2]], z = G.laenge(w) > .05 ? G.norm(w) : S.vorn;
  return { x: G.kreuz(OBEN, z), y: OBEN, z, t: G.plus(S.t, [0, hoehe / 2, 0]), breite: hoehe * r.b / r.h, hoehe };
}
// Kasten um alles, was nicht durchsichtig ist (RGBA, Zeile 0 oben); ein leeres Bild bleibt ganz
export function rand(d, b, h) {
  let x0 = b, x1 = -1, y0 = h, y1 = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < b; x++) if (d[(y * b + x) * 4 + 3] > 24) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; }
  return x1 < 0 ? { x: 0, y: 0, b, h } : { x: x0, y: y0, b: x1 - x0 + 1, h: y1 - y0 + 1 };
}
// Text, der in eine Breite passt, sonst mit … am Ende
export function kurz(t, miss, breite) { if (miss(t) <= breite) return t; let z = [...t]; while (z.length > 1 && miss(z.join("") + "…") > breite) z.pop(); return z.join("").trimEnd() + "…"; }

// ---- Persona, die spricht (Herkunft: oaap-lab/xr-probe)
const zurPerson = (S, auge) => { const w = [auge[0] - S.t[0], 0, auge[2] - S.t[2]]; return G.laenge(w) > .05 ? G.norm(w) : S.vorn; };
// Ganzes Blatt b x h, gemessen am Kasten r: dessen Unterkante auf S.t, dessen Höhe = hoehe. dreht: schaut immer zur Person, sonst fest nach vorn
export function aufsteller(S, hoehe, auge, { b, h, r }, dreht) {
  const z = dreht ? zurPerson(S, auge) : S.vorn, x = G.kreuz(OBEN, z), f = hoehe / r.h;
  return { x, y: OBEN, z, t: G.plus(S.t, G.plus(G.mal(x, (b / 2 - r.x - r.b / 2) * f), [0, (r.y + r.h - h / 2) * f, 0])), breite: b * f, hoehe: h * f };
}
// Sprechblase, schaut immer zum Auge. Fest ist ihre Kante an der Figur, der Rest klappt nach oben oder unten weg: so verdeckt sie das Gesicht aus keiner Höhe.
// "oben": Unterkante am Scheitel. "vorn": Oberkante unter dem Kinn, davor. f: Größenstufe
export const BLASE = 1.35;                              // Breite zu Höhe
export function blase(S, hoehe, auge, wo, f = 1) {
  const hin = zurPerson(S, auge), r = wo === "vorn" ? -1 : 1, kante = G.plus(S.t, r < 0 ? G.plus(G.mal(hin, hoehe * .2), [0, hoehe * .72, 0]) : [0, hoehe * 1.03, 0]);
  const e = G.minus(auge, kante), d = G.laenge(e), breite = f * Math.min(1, Math.max(.2, d * .33)), h = breite / BLASE;
  // Kante, Mitte und Auge bilden ein rechtwinkliges Dreieck: der Blick auf die Mitte liegt um beta neben dem Blick auf die Kante
  const w = Math.atan2(G.punkt(e, hin), e[1]), beta = Math.asin(Math.min(.95, h / 2 / d)), a = Math.PI / 2 - w - r * beta;
  const z = G.plus(G.mal(hin, Math.cos(a)), [0, Math.sin(a), 0]), x = G.kreuz(OBEN, hin), y = G.kreuz(z, x), t = G.plus(kante, G.mal(y, r * h / 2));
  return { x, y, z, t, breite, hoehe: h };
}
// Text in Zeilen; miss(text) = Breite. Ein zu langes Wort steht allein in seiner Zeile
export function umbruch(text, miss, breite) {
  const Z = []; let z = ""; for (const w of text.split(/\s+/).filter(Boolean)) { const n = z ? z + " " + w : w; if (z && miss(n) > breite) { Z.push(z); z = w; } else z = n; }
  return z ? [...Z, z] : Z;
}
