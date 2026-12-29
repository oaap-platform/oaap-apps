// Eine kurze Aufnahme zum Fragen (RFC-0167 D13). Herkunft: oaap-lab/xr-probe, dort an zwei Geräten gemessen.
// Losgelassen, während schon Ton kommt: Ende. Früher losgelassen: läuft weiter, bis man noch einmal tippt. Hier wird nichts gesendet.
const HOECHSTENS = 15000, pegel = a => { let s = 0; for (const v of a) s += v * v; return 10 * Math.log10(s / a.length + 1e-10); };
const oeffne = () => navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true }, video: false });
export async function erlauben() { const s = await oeffne(); s.getTracks().forEach(t => t.stop()); }
// zeige(lage, wert): "wartet", "laeuft" (wahr: Tippen beendet), "da" (Blob), "fehler" (Satz), "aus" (verworfen)
export function aufnahme(zeige) {
  let nr = 0, halte = null, frei = null;
  const los = async () => {
    if (halte) { halte(); return; }
    const n = ++nr; let offen = true, tippen = false, bereit = false, strom = null, ton = null; halte = () => { offen = false; }; frei = () => { if (bereit && !tippen) offen = false; else tippen = true; }; zeige("wartet");
    try {
      strom = await oeffne(); ton = new AudioContext(); await ton.resume(); const mess = ton.createAnalyser(); mess.fftSize = 2048; ton.createMediaStreamSource(strom).connect(mess);
      const puffer = new Float32Array(mess.fftSize), teile = [], rec = new MediaRecorder(strom, { audioBitsPerSecond: 32000 }); rec.ondataavailable = e => { if (e.data.size) teile.push(e.data); };
      const fertig = new Promise((r, x) => { rec.onstop = r; rec.onerror = e => x(e.error || new Error("Aufnahme")); }), an = new Promise(r => { rec.onstart = r; }); rec.start(); await an; const t = performance.now();
      await new Promise(r => { const takt = setInterval(() => { mess.getFloatTimeDomainData(puffer); const seit = performance.now() - t;
        if (!bereit && (pegel(puffer) > -99 || seit > 1500)) { bereit = true; navigator.vibrate?.(30); }       // Anfangs liefert das Gerät reine Nullen
        if (bereit) zeige("laeuft", tippen); if (!offen || seit > HOECHSTENS) { clearInterval(takt); r(); } }, 40); });
      if (rec.state !== "inactive") rec.stop(); await fertig;
      if (n !== nr) return; zeige(...bereit ? ["da", new Blob(teile, { type: "text/plain" })] : ["fehler", "Das Mikrofon war noch nicht bereit. Bitte noch einmal."]);   // text/plain: siehe melde() in persona.js
    } catch (e) { if (n === nr) zeige("fehler", e.name === "NotAllowedError" ? "Der Browser hat das Mikrofon nicht freigegeben. Beende den Raum und tippe auf der Seite „Sprechen erlauben“ an." : "Das Mikrofon geht gerade nicht: " + e.message); }
    finally { strom?.getTracks().forEach(x => x.stop()); ton?.close().catch(() => {}); if (n === nr) halte = frei = null; }
  };
  return { los, losgelassen: () => frei?.(), verwirf: () => { nr++; halte?.(); halte = frei = null; zeige("aus"); } };
}
