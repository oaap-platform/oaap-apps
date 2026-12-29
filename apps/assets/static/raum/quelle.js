// Holt die Werte einer Maschine beim Chat desselben Mandanten, mit der Anmeldung der Person. Kein Bild und keine Lage geht hinaus.
export function quelle(adresse) {
  const Q = { werte: null, seit: 0, fehler: "", an, aus }; let lauf = 0, helfer = "", pause = 2000, stop = null;
  async function an() {
    const n = ++lauf; Object.assign(Q, { werte: null, seit: 0, fehler: "" });
    while (n === lauf) {
      let warte = pause;
      if (!document.hidden) try {
        stop = new AbortController(); const uhr = setTimeout(() => stop.abort(), 8000);
        const r = await fetch(adresse + (helfer ? "?a=" + encodeURIComponent(helfer) : ""), { credentials: "include", redirect: "error", signal: stop.signal }), d = await r.json().catch(() => ({})); clearTimeout(uhr); if (n !== lauf) return;
        if (!r.ok) { if (r.status === 404) helfer = ""; if (r.status === 404 || r.status === 429) warte = 60000; throw Object.assign(new Error(d.error || "Der Chat antwortet nicht richtig."), { satz: true }); }
        if (d.assistant) helfer = d.assistant; if (d.refresh_s) pause = Math.max(2, d.refresh_s) * 1000; warte = pause; Object.assign(Q, { werte: d.values, seit: performance.now(), fehler: "" });
      } catch (e) { if (n !== lauf) return; Q.fehler = e.satz ? e.message : "Keine Verbindung zum Chat."; }
      await new Promise(r => setTimeout(r, warte));
    }
  }
  function aus() { lauf++; stop?.abort(); }
  return Q;
}
