// Ecken auf Bruchteile eines Bildpunkts: der Decoder rundet sie auf ganze Punkte, das kostet in 1 m Abstand einige Prozent.
// Hier wird das gelesene Muster auf das Bild eingepasst (Gauß-Newton über die acht Eckwerte, dazu Helligkeit und Kontrast).
// Gewöhnliches Skript, damit es im Arbeiter (importScripts) und in node läuft.
globalThis.feineEcken = (() => {
  function loese(A, n) {                      // A: n Zeilen mit n+1 Spalten, wird überschrieben
    for (let i = 0; i < n; i++) {
      let p = i; for (let r = i + 1; r < n; r++) if (Math.abs(A[r][i]) > Math.abs(A[p][i])) p = r;
      if (Math.abs(A[p][i]) < 1e-12) return null;
      const z = A[i]; A[i] = A[p]; A[p] = z;
      for (let r = 0; r < n; r++) if (r !== i) { const f = A[r][i] / A[i][i]; if (f) for (let c = i; c <= n; c++) A[r][c] -= f * A[i][c]; }
    }
    return A.map((r, i) => r[n] / r[i]);
  }
  const Q = [[0, 0], [1, 0], [1, 1], [0, 1]];
  const hom = e => loese(Q.flatMap(([x, y], i) => { const [u, v] = e[i]; return [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]]; }), 8);
  // rgba: Bilddaten, muster: {data, width, height} mit 0 = dunkel. Rückgabe: Ecken, oder null, wenn es nicht passt
  return (rgba, b, h, ecken, muster, spiegel) => {
    const n = muster.width, m = muster.height; if (n > 60 || m > 60) return null;
    const M = (i, j) => i >= 0 && j >= 0 && i < n && j < m ? (muster.data[j * n + (spiegel ? n - 1 - i : i)] ? 1 : 0) : 1;
    const kante = Math.hypot(ecken[0][0] - ecken[1][0], ecken[0][1] - ecken[1][1]) / n; if (kante < 1.5) return null;
    const w = Math.min(.9, 1.3 / kante), P = [];                          // w: Unschärfe durch einen Bildpunkt, in Modulen
    const anteil = (x, a) => { const i = Math.floor(x), f = x - i, l = Math.max(0, w / 2 - f), r = Math.max(0, f + w / 2 - 1); return a ? [i, l / w, r / w] : i; };
    for (let y = -.5; y < m + 1; y += .5) for (let x = -.5; x < n + 1; x += .5) { // auf Kanten und Mitten, denn nur Kanten zeigen Verschiebung
      const [i, xl, xr] = anteil(x, 1), [j, yl, yr] = anteil(y, 1); let s = 0;
      for (const [di, gx] of [[-1, xl], [0, 1 - xl - xr], [1, xr]]) if (gx) for (const [dj, gy] of [[-1, yl], [0, 1 - yl - yr], [1, yr]]) if (gy) s += gx * gy * M(i + di, j + dj);
      P.push([x / n, y / m, s]);
    }
    const grau = (x, y) => { const i = (y * b + x) * 4; return .3 * rgba[i] + .59 * rgba[i + 1] + .11 * rgba[i + 2]; };
    const hell = (u, v) => { u -= .5; v -= .5; const x = Math.floor(u), y = Math.floor(v), a = u - x, c = v - y; if (x < 1 || y < 1 || x > b - 3 || y > h - 3) return null;
      return (1 - c) * ((1 - a) * grau(x, y) + a * grau(x + 1, y)) + c * ((1 - a) * grau(x, y + 1) + a * grau(x + 1, y + 1)); };
    let e = ecken.map(p => [...p]), guete = 0;
    for (let runde = 0; runde < 8; runde++) {
      const H = hom(e); if (!H) return null;
      const D = []; for (let k = 0; k < 8; k++) { const f = e.map(p => [...p]); f[k >> 1][k & 1] += .1; const x = hom(f); if (!x) return null; D.push(x); }
      const A = Array.from({ length: 10 }, () => new Float64Array(11)), zeilen = []; let si = 0, st = 0, sii = 0, stt = 0, sit = 0, z = 0;
      for (const [x, y, t] of P) {
        const q = H[6] * x + H[7] * y + 1, u = (H[0] * x + H[1] * y + H[2]) / q, v = (H[3] * x + H[4] * y + H[5]) / q, I = hell(u, v); if (I === null) return null;
        const gu = (hell(u + .5, v) - hell(u - .5, v)), gv = (hell(u, v + .5) - hell(u, v - .5)), J = new Float64Array(10);
        for (let k = 0; k < 8; k++) { const d = D[k], r = d[6] * x + d[7] * y + 1; J[k] = (gu * ((d[0] * x + d[1] * y + d[2]) / r - u) + gv * ((d[3] * x + d[4] * y + d[5]) / r - v)) * 10; }
        J[8] = -t; J[9] = -1; zeilen.push([J, I]); si += I; st += t; sii += I * I; stt += t * t; sit += I * t; z++;
      }
      const korr = (z * sit - si * st) / Math.sqrt((z * sii - si * si) * (z * stt - st * st)); if (!(korr > .6)) return null; guete = korr;
      for (const [J, I] of zeilen) for (let r = 0; r < 10; r++) { for (let c = 0; c < 10; c++) A[r][c] += J[r] * J[c]; A[r][10] -= J[r] * I; }
      for (let k = 0; k < 8; k++) A[k][k] *= 1.0001;
      const d = loese(A, 10); if (!d) return null; let gross = 0;
      e = e.map((p, i) => p.map((x, j) => { const s = Math.max(-2, Math.min(2, d[i * 2 + j])); gross = Math.max(gross, Math.abs(s)); return x + s; }));
      if (gross < .01) break;
    }
    return e.every((p, i) => Math.hypot(p[0] - ecken[i][0], p[1] - ecken[i][1]) < Math.max(4, kante * 1.5)) ? { ecken: e, guete } : null;
  };
})();
