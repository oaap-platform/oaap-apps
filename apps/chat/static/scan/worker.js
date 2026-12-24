// 0.40.0 (RFC-0102): liest Codes aus einem Bild. Ein eigener Arbeiter, damit nur ER
// WebAssembly starten darf (seine Antwort trägt diese Regel, app.py SCAN_CSP), nicht die Chatseite.
importScripts("zxing.js");
// Ohne diese Angabe lädt die Bibliothek ihr WebAssembly von einem fremden Server.
ZXingWASM.prepareZXingModule({overrides: {locateFile: f => new URL(f, self.location.href).href}});
const FORMATS = ["QRCode", "DataMatrix", "EAN13", "EAN8", "UPCA", "Code128", "Code39"];
self.onmessage = async e => {
  const {n, image} = e.data;
  try {
    const r = await ZXingWASM.readBarcodes(image, {formats: FORMATS, tryHarder: true, maxNumberOfSymbols: 5});
    self.postMessage({n, codes: r.filter(x => x.isValid).map(x => ({format: x.format, text: x.text}))});
  } catch (err) { self.postMessage({n, error: String(err)}); }
};
