// Simulation (RFC-0169): derselbe Schiedsrichter mit eigener Uhr, ein Team, ohne Raum, MQTT und Bild. Gerechnet wird in Portionen, sonst stünden alle Hallen still.
// Den Auftrag führt der Schiedsrichter des Raums (S.rechnungen); hier läuft nur, was gerade gerechnet wird. Nach einem Neustart beginnt es von vorn.
const PORTION_MS = 40, SCHRITT_MS = 200;      // derselbe Schritt wie in der echten Halle, ein anderer gäbe andere Ergebnisse
const beginne = (j, karte, liste) => { const s = {}, f = { get: k => s[k], set: (k, v) => { s[k] = v; } }, e = { PRAEFIX: 'sim/', STAND: '/sim', TEAMS: 1, STUMM: true }, u = { s, zeit: 1e12, n: 0, g: {}, karte };
    u.roh = m => spiel({ jetzt: u.zeit, ...m }, f, { get: k => e[k] });
    u.tu = (thema, team, aktion, werte) => { u.roh({ topic: 'sim/befehl/' + thema, payload: { id: 's' + ++u.n, team, aktion, werte } }); return s.S.gesehen['s' + u.n]; };
    const muss = r => { if (!r.ok) throw new Error(r.text); };
    for (const l of u.roh({ takt: true })[2]) u.roh({ ...l, error: { message: 'ENOENT' } }); u.roh({ takt: true });
    muss(u.tu('leitung', 0, 'spiel', { rangliste: j.spiel, tausch: false, sonne: j.sonne, regeln: j.regelnan, weitermachen: j.weiteran, training: true })); muss(u.tu('leitung', 0, 'wuerfeln', { anzahl: j.je, takte: j.takte, liste }));
    if (s.S.pause) muss(u.tu('leitung', 0, 'pause', { an: false })); for (const regel of karte.regeln) u.tu('maschine/1', 1, 'regel', { regel, an: true });
    return u; };
const schritt = u => { u.zeit += SCHRITT_MS; u.roh({ takt: true }); const S = u.s.S; if (S.vorbei || u.zeit - 1e12 > 36e5) return true;      // eine Stunde ist die Grenze ohne Rundenuhr
    const b = spieler(u.roh({ sicht: 1 }), u.karte, u.g); if (b) u.tu('maschine/1', 1, ...b); return S.vorbei; };
return ms => { const ende = Date.now() + (ms || PORTION_MS); let x = flow.get('SIM') || null;
    const auftrag = x && R[x.raum] && R[x.raum].spiel.S && R[x.raum].spiel.S.rechnungen[x.team - 1]; if (x && (!auftrag || auftrag.nr !== x.nr)) x = null;      // zurückgezogen oder Raum weg
    if (!x) { let wer = null; for (const r of Object.values(R)) for (const [i, j] of ((r.spiel.S || {}).rechnungen || []).entries()) if (j && !j.fertig && (!wer || j.seit < wer.j.seit)) wer = { r, i, j };
        if (!wer) { if (flow.get('SIM')) flow.set('SIM', null); return; } x = { raum: wer.r.id, team: wer.i + 1, nr: wer.j.nr, n: 0, u: null, werte: wer.j.karten.map(() => []) }; }
    flow.set('SIM', x); const r = R[x.raum], j = r.spiel.S.rechnungen[x.team - 1], alle = j.karten.length * j.listen.length, melde = (rest = {}) => spiele(r, { rechnung: { team: x.team, nr: x.nr, n: x.n, ...rest } });
    try { while (Date.now() < ende) { const k = x.n % j.karten.length; if (!x.u) x.u = beginne(j, j.karten[k], j.listen[Math.floor(x.n / j.karten.length)]);
        let aus = false; for (let i = 0; i < 25 && !aus; i++) aus = schritt(x.u); if (!aus) continue;
        const t = (x.u.s.S.versuche.at(-1) || { teams: [] }).teams[0] || {}; x.werte[k].push({ gewinn: t.gewinn || 0, stueck: t.stueck || 0, auftraege: t.auftraege || 0, ruesten: t.ruesten || 0, strom: t.strom || 0, wartezeit: t.wartezeit || 0, sekunden: t.sekunden ?? null });
        x.u = null; x.n++; if (x.n < alle) { melde(); continue; } melde({ werte: x.werte }); flow.set('SIM', null); return; } }
    catch (e) { node.error('Simulation: ' + (e.stack || e)); melde({ werte: [], fehler: true }); flow.set('SIM', null); } };
