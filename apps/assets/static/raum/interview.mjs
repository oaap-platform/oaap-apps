// Ablauf eines Interviews: eine Stimme fragt, die Persona antwortet, der Zuhörer kann jederzeit eingreifen. Ohne Browser, darum mit node testbar.
//   fragen [{id, frage, text, ...}] in der gewählten Reihenfolge, anfang und ende (Texte der fragenden Stimme), gruss (Beitrag der Persona)
//   sage({wer: "fragt" | "persona", e}) -> wahr, wenn zu Ende gesprochen; falsch, wenn unterbrochen       still()  bringt die Stimme zum Schweigen
//   zeige({lage: "laeuft" | "pause" | "ende" | "aus", nr, von})       warte(ms)
export function interview({ fragen, anfang, gruss, ende, pause_ms = 1200, sage, still, zeige, warte = ms => new Promise(r => setTimeout(r, ms)) }) {
  const N = fragen.length, Z = { gestellt: 0, naechste: 0, nochmal: 0, pause: 0, zuende: false }; let lauf = 0, jetzt = -1, offen = -1, lage = "aus";   // jetzt: zuletzt gespielt, offen: hier geht es weiter
  const melde = l => { lage = l; zeige({ lage: l, nr: Math.min(N, Math.max(0, jetzt + 1)), von: N }); };
  const ab = async i => {
    const n = ++lauf, gilt = () => n === lauf, sagt = async (wer, e) => { const ganz = await sage({ wer, e }); if (gilt() && !ganz) { lauf++; melde("pause"); } return gilt(); };
    still(); jetzt = offen = i; melde("laeuft");
    if (i < 0) { if (!await sagt("fragt", anfang) || !await sagt("persona", gruss)) return; i = 0; await warte(pause_ms); if (!gilt()) return; }
    for (; i < N; i++) { jetzt = offen = i; Z.gestellt = Math.max(Z.gestellt, i + 1); melde("laeuft"); if (!await sagt("fragt", fragen[i].frage) || !await sagt("persona", fragen[i])) return; offen = i + 1; await warte(pause_ms); if (!gilt()) return; }
    jetzt = N - 1; offen = N; if (!await sagt("fragt", ende)) return; Z.zuende = true; melde("ende");
  };
  const an = () => lage === "laeuft" || lage === "pause", halte = () => { if (lage !== "laeuft") return; lauf++; melde("pause"); still(); };
  return {
    zahlen: Z, an, laeuft: () => lage === "laeuft", start: () => ab(-1), halte, weiter: () => { if (lage === "pause") ab(offen); },
    pause: () => { if (lage === "laeuft") { Z.pause++; halte(); } else if (lage === "pause") ab(offen); },
    naechste: () => { if (an()) { Z.naechste++; ab(jetzt + 1); } }, nochmal: () => { if (an()) { Z.nochmal++; ab(jetzt); } }, wiederhole: () => { if (lage === "laeuft") ab(jetzt); },
    aus: () => { if (lage === "aus") return; lauf++; melde("aus"); still(); }, gehoert: () => fragen.slice(0, Z.gestellt).map(f => f.id)
  };
}
