// Sprechen im Raum: vorab gesprochene Texte, sonst die Stimme des Geräts. Herkunft: oaap-lab/xr-probe.
// Vom Gerät nur Stimmen, die der Browser als „auf dem Gerät“ meldet: Kein Text geht dafür ins Netz.
const da = () => "speechSynthesis" in window;
if (da()) speechSynthesis.getVoices();                    // der erste Aufruf lädt die Liste
export const hier = () => da() ? speechSynthesis.getVoices().filter(v => /^de/i.test(v.lang) && v.localService).sort((a, b) => b.default - a.default || a.name.localeCompare(b.name))[0] || null : null;
let ausgabe = null, laufend = null;
export function still(warum = "abgebrochen") { const l = laufend; if (!l) return; laufend = null; l.ende(warum); if (l.stopp) l.stopp(); else speechSynthesis.cancel(); }
// daten: Versprechen auf die Bytes einer MP3. Ergebnis {ende: "fertig" | "naechster" | "abgebrochen" | Grund}; beginnt(): der erste Ton kommt
export async function spiele(daten, beginnt = () => {}) {
  still("naechster");
  return new Promise(async r => {
    let q = null; const l = { stopp: () => q?.stop(), ende: wie => { if (laufend === l) laufend = null; r({ ende: wie }); } }; laufend = l;
    try {
      const roh = await daten; ausgabe ??= new AudioContext(); await Promise.race([ausgabe.resume(), new Promise(w => setTimeout(w, 3000))]); if (ausgabe.state !== "running") throw new Error("Die Tonausgabe startet nicht.");
      const ton = await ausgabe.decodeAudioData(roh.slice(0)); if (laufend !== l) return;
      q = ausgabe.createBufferSource(); q.buffer = ton; q.connect(ausgabe.destination); q.onended = () => { if (laufend === l) l.ende("fertig"); }; q.start(); beginnt();
    } catch (f) { if (laufend === l) l.ende("Fehler " + f.message); }
  });
}
// lage: 1 = wie die Stimme ist, darunter tiefer
export function sprich(text, lage = 1, beginnt = () => {}) {
  still("naechster"); const v = hier(); if (!v) return Promise.resolve({ ende: "keine Stimme" });
  return new Promise(r => {
    const u = new SpeechSynthesisUtterance(text); let uhr = 0;
    const l = { u, ende: wie => { clearTimeout(uhr); if (laufend === l) laufend = null; r({ ende: wie }); } }; laufend = l;   // u festhalten, sonst räumt Chrome es weg und das Ende kommt nie
    u.voice = v; u.lang = v.lang; u.pitch = lage; u.onstart = () => { if (laufend === l) { clearTimeout(uhr); beginnt(); } };
    u.onend = () => { if (laufend === l) l.ende("fertig"); }; u.onerror = e => { if (laufend === l) l.ende("Fehler " + e.error); };
    uhr = setTimeout(() => { if (laufend === l) still("startet nicht"); }, 5000); speechSynthesis.speak(u);
  });
}
