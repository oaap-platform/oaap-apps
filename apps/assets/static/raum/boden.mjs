// Bodencode: Lage aufrecht machen, Lagen zusammenfassen, Karte ausrichten, Maschine als Dreiecke. Rechnen ohne Browser, darum mit node testbar.
import * as G from "./geometrie.mjs";
export const OBEN = [0, 1, 0];
const flach = v => [v[0], 0, v[2]];
// Aus der Lage im Raum (G.inWelt) bleibt nur Ort und Richtung: WebXR kennt die Senkrechte genauer als jeder Code.
// vorn zeigt zur Unterkante des Blattes. kipp: um so viel Grad liegt der Code nicht waagerecht.
export function aufrecht(W) {
  const vorn = G.norm(G.plus(flach(G.mal(W.y, -1)), G.kreuz(flach(W.x), OBEN)));
  return { t: W.t, vorn, kipp: G.winkel(W.z, OBEN) };
}
export const alsLage = ({ t, vorn }) => ({ x: G.kreuz(OBEN, vorn), y: OBEN, z: vorn, t });
export const richtung = v => Math.atan2(v[0], v[2]) * 180 / Math.PI;
export const abstandGrad = (a, b) => Math.abs((richtung(a) - richtung(b) + 540) % 360 - 180);
// Median des Ortes, mittlere Richtung; streut_cm: wie weit die Orte auseinanderliegen
export function zusammen(P) {
  const t = [0, 1, 2].map(i => G.median(P.map(p => p.t[i])));
  return { t, vorn: G.norm(P.map(p => p.vorn).reduce(G.plus)), streut_cm: 100 * Math.hypot(...[0, 1, 2].map(i => G.streuung(P.map(p => p.t[i])))) };
}
// Blicke, die zusammenpassen: wer mehr als 3 cm oder 6 Grad vom Median liegt, zählt nicht. Null, wenn weniger als mindestens übrig sind
export function einig(P, mindestens = 3) {
  if (P.length < mindestens) return null;
  const m = zusammen(P), Q = P.filter(p => G.laenge(G.minus(p.t, m.t)) < .03 && abstandGrad(p.vorn, m.vorn) < 6);
  return Q.length >= mindestens ? zusammen(Q) : null;
}
// Boden neben dem Code: H = Höhen erkannter waagerechter Flächen gegenüber dem Code, in Metern. Null, solange sie zu wenige sind oder nicht zusammenpassen
export function bodenhoehe(H) {
  if (H.length < 15) return null;
  const m = G.median(H), streut = G.median(H.map(h => Math.abs(h - m)));
  return streut < .015 ? { m, n: H.length, streut_cm: 100 * streut } : null;
}
// Standhöhe gegenüber dem Code. V = letzte Bodenhöhen [{zeit in ms, m}], bisher = jetzige. Boden über dem Code kann nicht sein: dann gilt der Code.
// Übernommen wird nur, was drei Sekunden lang auf 1,5 cm ruhig war, sonst bleibt es beim Bisherigen
export function standhoehe(V, bisher) {
  if (!V.length) return bisher;
  if (V.at(-1).m > .01) return 0;
  const jetzt = V.at(-1).zeit, F = V.filter(x => jetzt - x.zeit <= 3000), h = F.map(x => x.m);
  if (jetzt - V[0].zeit < 3000 || F.length < 5 || Math.max(...h) - Math.min(...h) > .015) return bisher;
  const m = Math.min(0, G.median(h)); return Math.abs(m - bisher) > .007 ? m : bisher;
}
// Wie sicher ist der Platz? Nach 3 m Weg ohne Code wird die Maschine blasser, ab 8 m bleibt ein Viertel
export const deckkraft = weg => 1 - .75 * Math.min(1, Math.max(0, (weg - 3) / 5));
// Zählt ein Treffer als Boden? Waagerecht, neben der Vorlage, nicht höher als sie und keine Tischhöhe tiefer
export const alsBoden = (S, t, n) => { const w = Math.hypot(t[0] - S.t[0], t[2] - S.t[2]), h = t[1] - S.t[1]; return n[1] > .95 && w > .35 && w < 2.5 && h < .1 && h > -.5 ? h : null; };
// Maßstab: Der Code steht still, also muss auge + k * v überall denselben Ort ergeben (v = Weg vom Auge zum Code laut Codegröße, auge laut Gerät).
// k > 1: Das Gerät hält den Raum für größer, als der Code sagt. fehler: Standardabweichung von k
export function massstab(P) {
  for (let runde = 0, Q = P; runde < 4; runde++) {
    const n = Q.length; if (n < 10) return null;
    const m = k => G.mal(Q.map(p => p[k]).reduce(G.plus), 1 / n), a0 = m("auge"), v0 = m("v"); let av = 0, vv = 0;
    for (const p of Q) { const v = G.minus(p.v, v0); av += G.punkt(G.minus(p.auge, a0), v); vv += G.punkt(v, v); }
    const spanne = Math.sqrt(vv / n); if (spanne < .25) return null;
    const k = -av / vv, R = Q.map(p => G.laenge(G.plus(G.minus(p.auge, a0), G.mal(G.minus(p.v, v0), k)))), grenze = Math.max(.02, 3 * G.median(R)), T = Q.filter((p, i) => R[i] <= grenze);
    if (T.length === n || runde === 3) return { k, n, spanne, fehler: Math.sqrt(R.reduce((s, r) => s + r * r, 0) / (3 * n - 4) / vv), rest_cm: 100 * G.median(R) };
    Q = T;
  }
}
// Anteil des Weges zum Ziel nach dt Sekunden: gleitet, statt zu springen
export function gleite(ist, soll, dt, tau = .25) {
  const a = 1 - Math.exp(-dt / tau), v = G.plus(G.mal(ist.vorn, 1 - a), G.mal(soll.vorn, a));
  return { t: G.plus(G.mal(ist.t, 1 - a), G.mal(soll.t, a)), vorn: G.laenge(v) > 1e-3 ? G.norm(v) : soll.vorn };
}
// relativ zu einem Anker und zurück (starre Lagen {x,y,z,t})
export const inAnker = (S, A) => { const f = v => [G.punkt(v, A.x), G.punkt(v, A.y), G.punkt(v, A.z)]; return { t: f(G.minus(S.t, A.t)), vorn: f(S.vorn) }; };
export const ausAnker = (S, A) => { const f = v => G.plus(G.plus(G.mal(A.x, v[0]), G.mal(A.y, v[1])), G.mal(A.z, v[2])); return { t: G.plus(f(S.t), A.t), vorn: G.norm(flach(f(S.vorn))) }; };
// Karte: schaut immer zum Auge. wo = "oben": über der Maschine, "vorn": zwischen Maschine und Person, wandert also mit
export function karte(S, hoehe, auge, wo, seite = 1.5) {
  const w = flach(G.minus(auge, S.t)), hin = G.laenge(w) > .05 ? G.norm(w) : S.vorn, d = G.laenge(G.minus(auge, S.t));
  const breite = Math.min(.8, Math.max(.16, d * .28)), h = breite / seite, steil = Math.min(1, Math.max(0, (auge[1] - S.t[1] - hoehe) / d));   // von oben gesehen rutscht die Karte sonst vor die Maschine
  const t = wo === "vorn" ? G.plus(S.t, G.plus(G.mal(hin, hoehe * .62), [0, hoehe * .55 + h / 4, 0])) : G.plus(S.t, [0, hoehe * 1.04 + h / 2 + h * .6 * steil, 0]);
  const z = G.norm(G.minus(auge, t)), quer = G.kreuz(OBEN, z), x = G.laenge(quer) > .05 ? G.norm(quer) : G.kreuz(OBEN, hin);
  return { x, y: G.kreuz(z, x), z, t, breite, hoehe: h };
}
// Von welcher Seite schaut die Person? 0 = vorn, zwölf Felder zu 30 Grad
export const feld = (S, auge) => Math.round(((richtung(G.minus(auge, S.t)) - richtung(S.vorn) + 720) % 360) / 30) % 12;
export const hoehenwinkel = (S, auge) => { const d = G.minus(auge, S.t); return Math.atan2(d[1], Math.hypot(d[0], d[2])) * 180 / Math.PI; };

// ---- Maschine: Höhe 1, vorn = +z, steht auf y = 0. Je Ecke Ort, Normale, Farbe
const quader = (o, x0, x1, y0, y1, z0, z1, f) => { const P = [x0, x1], Q = [y0, y1], R = [z0, z1];
  for (const [n, e] of [[[1, 0, 0], [[1, 0, 1], [1, 0, 0], [1, 1, 0], [1, 1, 1]]], [[-1, 0, 0], [[0, 0, 0], [0, 0, 1], [0, 1, 1], [0, 1, 0]]], [[0, 1, 0], [[0, 1, 1], [1, 1, 1], [1, 1, 0], [0, 1, 0]]],
    [[0, -1, 0], [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]]], [[0, 0, 1], [[0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]]], [[0, 0, -1], [[1, 0, 0], [0, 0, 0], [0, 1, 0], [1, 1, 0]]]])
    for (const i of [0, 1, 2, 0, 2, 3]) o.push(P[e[i][0]], Q[e[i][1]], R[e[i][2]], ...n, ...f); };
const zylinder = (o, x, z, r, y0, y1, f, n = 20) => { for (let i = 0; i < n; i++) { const [a, b] = [i, i + 1].map(k => [Math.sin(k * 2 * Math.PI / n), Math.cos(k * 2 * Math.PI / n)]);
  const e = ([s, c], y, no) => o.push(x + s * r, y, z + c * r, ...no, ...f), na = [a[0], 0, a[1]], nb = [b[0], 0, b[1]];
  e(a, y0, na); e(b, y0, nb); e(b, y1, nb); e(a, y0, na); e(b, y1, nb); e(a, y1, na);
  for (const [y, no] of [[y1, OBEN], [y0, [0, -1, 0]]]) { const [p, q] = y === y1 ? [a, b] : [b, a]; o.push(x, y, z, ...no, ...f); e(p, y, no); e(q, y, no); } } };
export const SPINDEL = [-.1, .06];                    // Drehachse x, z
export function latte(meter = 1.5) {                   // Messlatte in Metern neben der großen Maschine, je 10 cm rot und weiß, bei 50 und 100 cm breiter
  const o = []; for (let i = 0; i < Math.round(meter * 10); i++) quader(o, -.015, .015, i / 10, (i + 1) / 10, -.015, .015, i % 2 ? [.95, .95, .95] : [.85, .12, .1]);
  for (const y of [.5, 1, meter]) quader(o, -.06, .06, y - .006, y, -.012, .012, [.1, .1, .1]); return o;
}
export function maschine() {
  const T = { fest: [], spindel: [], rot: [], gelb: [], gruen: [] }, F = T.fest;
  const hell = [.86, .88, .9], dunkel = [.2, .23, .27], blau = [.07, .33, .66], innen = [.42, .46, .5], stahl = [.72, .74, .77];
  quader(F, -.45, .45, 0, .08, -.3, .3, dunkel);
  quader(F, -.44, .44, .08, .78, -.28, -.1, hell);                                                    // Rückteil
  quader(F, -.44, -.32, .08, .78, -.1, .28, hell); quader(F, .12, .44, .08, .78, -.1, .28, hell);     // Säulen
  quader(F, -.32, .12, .66, .78, -.1, .28, blau); quader(F, -.32, .12, .08, .26, -.1, .28, hell);     // Balken über und unter dem Arbeitsraum
  quader(F, -.32, .12, .26, .66, -.1, -.095, innen);
  quader(F, -.26, .06, .26, .31, -.06, .2, dunkel); quader(F, -.17, -.03, .31, .37, 0, .12, [.85, .55, .2]);   // Tisch und Werkstück
  quader(F, .19, .39, .42, .64, .28, .31, dunkel); quader(F, .21, .37, .5, .62, .31, .314, [.45, .8, 1]);      // Bedienpult
  for (let i = 0; i < 4; i++) quader(F, .22 + i * .042, .25 + i * .042, .445, .47, .31, .318, i ? stahl : [.85, .15, .12]);
  for (let i = 0; i < 5; i++) quader(F, -.3, .1, .2 + i * .09, .24 + i * .09, -.29, -.28, dunkel);    // Lüftung: daran erkennt man hinten
  quader(F, .2, .36, .25, .45, -.3, -.28, [.95, .75, .1]);                                            // Schaltkasten
  zylinder(F, .3, -.18, .012, .78, .85, stahl);
  zylinder(T.rot, .3, -.18, .035, .85, .9, [1, .13, .1]); zylinder(T.gelb, .3, -.18, .035, .9, .95, [1, .75, .1]); zylinder(T.gruen, .3, -.18, .035, .95, 1, [.15, .85, .3]);
  zylinder(T.spindel, ...SPINDEL, .05, .52, .66, stahl); quader(T.spindel, SPINDEL[0] - .035, SPINDEL[0] + .035, .47, .52, SPINDEL[1] - .008, SPINDEL[1] + .008, blau); quader(T.spindel, SPINDEL[0] - .008, SPINDEL[0] + .008, .385, .47, SPINDEL[1] - .008, SPINDEL[1] + .008, dunkel);
  return T;
}
