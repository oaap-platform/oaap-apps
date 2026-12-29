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
