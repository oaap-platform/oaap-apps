// Lage eines ebenen Codes aus seinen vier Ecken. Rechnen ohne Browser, darum mit node testbar.
// Kamera: x rechts, y unten, z nach vorn. Code: x rechts, y unten, z in die Wand hinein. Alles in Millimetern.
export const kreuz = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const punkt = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const laenge = a => Math.hypot(...a);
export const mal = (a, s) => a.map(x => x * s);
export const plus = (a, b) => a.map((x, i) => x + b[i]);
export const minus = (a, b) => a.map((x, i) => x - b[i]);
export const norm = a => mal(a, 1 / laenge(a));
export const median = a => { const s = [...a].sort((x, y) => x - y), n = s.length; return n ? (n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2) : null; };
export const streuung = a => { const m = a.reduce((x, y) => x + y, 0) / a.length; return Math.sqrt(a.reduce((x, y) => x + (y - m) ** 2, 0) / a.length); };

function loese(A, b) {                       // Gauß mit Zeilentausch
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let i = 0; i < n; i++) {
    let p = i; for (let r = i + 1; r < n; r++) if (Math.abs(M[r][i]) > Math.abs(M[p][i])) p = r;
    if (Math.abs(M[p][i]) < 1e-12) return null;
    [M[i], M[p]] = [M[p], M[i]];
    for (let r = 0; r < n; r++) if (r !== i) { const f = M[r][i] / M[i][i]; for (let c = i; c <= n; c++) M[r][c] -= f * M[i][c]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}
export function homographie(von, nach) {
  const A = [], b = [];
  von.forEach(([x, y], i) => { const [u, v] = nach[i];
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]); b.push(u, v); });
  const h = loese(A, b);
  return h && [...h, 1];
}
export const eckenMm = ([w, h]) => [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]];

// K = {fx, fy, cx, cy} in Bildpunkten -> {x, y, z: Achsen des Codes, t: Mitte} im Kameraraum, oder null
export function lage(ecken, mm, K) {
  const H = homographie(eckenMm(mm), ecken.map(([u, v]) => [(u - K.cx) / K.fx, (v - K.cy) / K.fy]));
  if (!H) return null;
  let a = [H[0], H[3], H[6]], b = [H[1], H[4], H[7]], t = [H[2], H[5], H[8]];
  const s = 2 / (laenge(a) + laenge(b));
  if (!isFinite(s)) return null;
  [a, b, t] = [mal(a, s), mal(b, s), mal(t, s)];
  if (t[2] < 0) [a, b, t] = [mal(a, -1), mal(b, -1), mal(t, -1)];
  // a und b sollen senkrecht sein: den Fehler auf beide verteilen
  const c = norm(plus(norm(a), norm(b))), d = norm(minus(norm(a), norm(b))), q = Math.SQRT1_2;
  const x = norm(plus(mal(c, q), mal(d, q))), y = norm(minus(mal(c, q), mal(d, q)));
  return { x, y, z: kreuz(x, y), t };
}
export const abbild = (p, L, K) => { const v = plus(L.t, plus(mal(L.x, p[0]), mal(L.y, p[1]))); return [K.fx * v[0] / v[2] + K.cx, K.fy * v[1] / v[2] + K.cy]; };
export const neigung = L => Math.acos(Math.min(1, Math.abs(punkt(L.z, norm(L.t))))) * 180 / Math.PI;
export const winkel = (a, b) => Math.acos(Math.max(-1, Math.min(1, punkt(a, b)))) * 180 / Math.PI;
export const kameraAus = (b, h, grad) => { const f = Math.max(b, h) / 2 / Math.tan(grad * Math.PI / 360); return { fx: f, fy: f, cx: b / 2, cy: h / 2 }; };
export const gradAus = (K, b, h) => 2 * Math.atan(Math.max(b, h) / 2 / K.fx) * 180 / Math.PI;

// WebXR: y oben, z nach hinten, Meter, Matrizen spaltenweise. Bild mit Zeile 0 oben.
export const kameraAusProjektion = (p, b, h) => ({ fx: b / 2 * p[0], fy: h / 2 * p[5], cx: (1 - p[8]) * b / 2, cy: h - (1 - p[9]) * h / 2 });
export const drehe = (m, v) => [0, 1, 2].map(i => m[i] * v[0] + m[4 + i] * v[1] + m[8 + i] * v[2]);
const f = ([x, y, z]) => [x, -y, -z];
// Achsen in der Welt: x rechts, y oben, z aus der Wand heraus; t in Metern
export function inWelt(L, m) {
  const t = drehe(m, mal(f(L.t), .001));
  return { x: drehe(m, f(L.x)), y: drehe(m, mal(f(L.y), -1)), z: drehe(m, mal(f(L.z), -1)), t: plus(t, [m[12], m[13], m[14]]) };
}
// Tafel an einer getippten Stelle: Flächennormale n, Betrachter auge
export function ausFlaeche(t, n, auge) {
  const oben = Math.abs(n[1]) < .7 ? [0, 1, 0] : norm([t[0] - auge[0], 0, t[2] - auge[2]]);
  const z = norm(n), x = norm(kreuz(oben, z));
  return { x, y: kreuz(z, x), z, t };
}
export const alsMatrix = L => [...L.x, 0, ...L.y, 0, ...L.z, 0, ...L.t, 1];
export const ausMatrix = m => ({ x: m.slice(0, 3), y: m.slice(4, 7), z: m.slice(8, 11), t: m.slice(12, 15) });
export function quat({ x, y, z }) {
  const s = x[0] + y[1] + z[2]; let q;
  if (s > 0) { const w = Math.sqrt(s + 1) / 2; q = [(y[2] - z[1]) / 4 / w, (z[0] - x[2]) / 4 / w, (x[1] - y[0]) / 4 / w, w]; }
  else if (x[0] > y[1] && x[0] > z[2]) { const a = Math.sqrt(1 + x[0] - y[1] - z[2]) / 2; q = [a, (x[1] + y[0]) / 4 / a, (x[2] + z[0]) / 4 / a, (y[2] - z[1]) / 4 / a]; }
  else if (y[1] > z[2]) { const a = Math.sqrt(1 + y[1] - x[0] - z[2]) / 2; q = [(x[1] + y[0]) / 4 / a, a, (y[2] + z[1]) / 4 / a, (z[0] - x[2]) / 4 / a]; }
  else { const a = Math.sqrt(1 + z[2] - x[0] - y[1]) / 2; q = [(x[2] + z[0]) / 4 / a, (y[2] + z[1]) / 4 / a, a, (x[1] - y[0]) / 4 / a]; }
  return { x: q[0], y: q[1], z: q[2], w: q[3] };
}
export function mitte(Ls) {                  // je Achse der Median, danach wieder rechtwinklig
  const m = k => [0, 1, 2].map(i => median(Ls.map(L => L[k][i]))), z = norm(m("z")), x = norm(kreuz(m("y"), z));
  return { x, y: kreuz(z, x), z, t: m("t") };
}
