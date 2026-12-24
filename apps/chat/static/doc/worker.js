// 0.42.0 (RFC-0102 Stufe 3): holt den Text aus einer PDF. Ein eigener Arbeiter, dessen Antwort jede
// Verbindung verbietet (app.py DOC_CSP): Fremde Dateien liest nur er, die Chatseite bekommt Text.
// pdf.js läuft hier ganz ohne zweiten Arbeiter; dafür liegt dessen Teil schon in globalThis. Beim
// Laden hängt sich dieser Teil sonst selbst an onmessage; ein vorhandenes `window` hält ihn davon ab.
globalThis.window = globalThis;
globalThis.pdfjsWorker = await import("./pdf.worker.min.mjs");
delete globalThis.window;
const lib = await import("./pdf.min.mjs");
const MAXCHARS = 2000000;
self.onmessage = async e => {
  let task;
  try {
    task = lib.getDocument({data: e.data, isEvalSupported: false, useWasm: false, disableFontFace: true, useSystemFonts: false,
      enableXfa: false, isOffscreenCanvasSupported: false, isImageDecoderSupported: false, verbosity: 0});
    const pdf = await task.promise, out = []; let n = 0, read = 0;
    for (let p = 1; p <= pdf.numPages && n < MAXCHARS; p++) {
      const page = await pdf.getPage(p), c = await page.getTextContent({includeMarkedContent: false});
      const t = c.items.map(i => i.str + (i.hasEOL ? "\n" : "")).join("").trim(); page.cleanup(); read = p;
      if (t) { out.push("[Seite " + p + "]\n" + t); n += t.length; }
    }
    self.postMessage({text: out.join("\n\n"), pages: pdf.numPages, read});
  } catch (err) { self.postMessage({error: err && err.name || "Error"}); }
  finally { if (task) task.destroy().catch(() => {}); }
};
self.postMessage({ready: true});
