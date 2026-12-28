// 0.40.0 (RFC-0102): liest Codes aus einem Bild. Ein eigener Arbeiter, damit nur ER
// WebAssembly starten darf (seine Antwort trägt diese Regel, app.py SCAN_CSP), nicht die Chatseite.
importScripts("zxing.js");
const FORMATS = ["QRCode", "DataMatrix", "EAN13", "EAN8", "UPCA", "Code128", "Code39"];
// 0.50.0: Startet der Server gerade neu, kommt das WebAssembly nicht an. Dann bis zu zehnmal versuchen und
// beim nächsten Bild wieder von vorn. Es kommt immer von hier, nie von der Adresse, die die Bibliothek vorgibt.
let ready = null;
const load = () => ready ??= (async () => {
  let why = "";
  for (let i = 0; i < 10; i++) {
    try {
      const r = await fetch(new URL("zxing_reader.wasm", self.location.href));
      if (r.ok) return await ZXingWASM.prepareZXingModule({overrides: {wasmBinary: await r.arrayBuffer()}, fireImmediately: true});
      why = "Antwort " + r.status;
    } catch (e) { why = String(e); }
    await new Promise(r => setTimeout(r, 1000));
  }
  throw new Error("Der Leser ist nicht geladen: " + why);
})().catch(e => { ready = null; throw e; });
self.onmessage = async e => {
  const {n, image, formats} = e.data;
  try {
    await load();
    const r = await ZXingWASM.readBarcodes(image, {formats: formats || FORMATS, tryHarder: true, maxNumberOfSymbols: 5});
    self.postMessage({n, codes: r.filter(x => x.isValid).map(x => ({format: x.format, text: x.text,
      corners: ["topLeft", "topRight", "bottomRight", "bottomLeft"].map(k => [x.position[k].x, x.position[k].y])}))});
  } catch (err) { self.postMessage({n, error: String(err)}); }
};
