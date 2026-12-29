// Decoder im eigenen Arbeiter, damit Bild und AR nicht stocken
importScripts("zxing.js", "fein.js");
const Z = self.ZXingWASM;
// Startet der Server gerade neu, kommt der Decoder nicht an: bis zu zehnmal versuchen, beim nächsten Bild wieder
let da = null;
const laden = () => da ??= (async () => {
  let grund = "";
  for (let i = 0; i < 10; i++) {
    try { const r = await fetch("zxing_reader.wasm"); if (r.ok) { const wasmBinary = await r.arrayBuffer(); return Z.prepareZXingModule({ overrides: { wasmBinary }, fireImmediately: true }); } grund = "Fehler " + r.status; } catch (e) { grund = "" + e; }
    await new Promise(r => setTimeout(r, 1000));
  }
  throw new Error("Decoder nicht geladen, " + grund);
})().catch(e => { da = null; throw e; });
onmessage = async e => {
  const { id, breite, hoehe, daten, umdrehen, zurueck } = e.data; let t = performance.now();
  if (umdrehen) { const a = new Uint8Array(daten), z = breite * 4, h = new Uint8Array(z); for (let y = 0; y < hoehe >> 1; y++) { const o = y * z, u = (hoehe - 1 - y) * z; h.set(a.subarray(o, o + z)); a.copyWithin(o, u, u + z); a.set(h, u); } }
  try {
    await laden(); t = performance.now();
    const r = await Z.readBarcodes(new ImageData(new Uint8ClampedArray(daten), breite, hoehe),
      { formats: ["QRCode", "DataMatrix", "EAN13", "Code128"], tryHarder: true, maxNumberOfSymbols: 8 });
    const ms = performance.now() - t, rgba = new Uint8ClampedArray(daten);
    const codes = r.filter(x => x.isValid).map(x => {
      const ecken = ["topLeft", "topRight", "bottomRight", "bottomLeft"].map(k => [x.position[k].x, x.position[k].y]);
      const f = /QR|Matrix/.test(x.format) && x.symbol ? feineEcken(rgba, breite, hoehe, ecken, x.symbol, false) : null;
      return { format: x.format, text: x.text, spiegel: !!x.isMirrored, ecken: f ? f.ecken : ecken, fein: !!f };
    });
    postMessage({ id, ms, fein_ms: performance.now() - t - ms, codes, ...(zurueck ? { daten } : {}) }, zurueck ? [daten] : []);   // Speicher zurückgeben statt je Bild 7 MB neu
  } catch (f) { postMessage({ id, ms: 0, codes: [], fehler: "" + f, ...(zurueck ? { daten } : {}) }, zurueck ? [daten] : []); }
};
