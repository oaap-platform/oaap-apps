// Räume: Die Hallen-App führt die Liste (<THEMA>/raeume, gehalten), hier läuft je Raum ein eigenes Spiel.
// Davor setzt bauen.js: const spiel = (msg, flow, env) => { schiedsrichter.js }.
// Ausgang 1: MQTT, 2: Bilder {raum, payload}, 3: Spielstand lesen, 4: schreiben, 5: löschen.
const BASIS = env.get('THEMA') + '/', R = flow.get('RAEUME') || {}, bekannt = !!flow.get('RAEUME'), raus = [[], [], [], [], []];
const stand = id => `${env.get('ORDNER')}/halle-stand-${id}`;
const spiele = (r, m) => {
    const e = { PRAEFIX: BASIS + r.id + '/', STAND: stand(r.id), VORFUEHRUNG: false, AUFTRAEGE: r.start, TEAMS: r.teams };
    const x = spiel(m, { get: k => r.spiel[k], set: (k, v) => { r.spiel[k] = v; } }, { get: k => e[k] }); if (!x) return;
    raus[0].push(...x[0] || []); if (x[1]) raus[1].push({ raum: r.id, payload: x[1].payload });
    for (const l of x[2] || []) raus[2].push({ ...l, raum: r.id }); if (x[3]) raus[3].push(x[3]);
};
// Computerspieler (RFC-0169): nach jedem Takt eine Entscheidung je Computer, mit derselben Funktion wie in der Simulation. Beim Hinsetzen und in jeder neuen Runde stellt er zuerst seine Regeln ein.
const spieleComputer = (r, zeit) => { const S = r.spiel.S; if (!S || !S.liste || S.demo || S.vorf) return;
    for (const [i, c] of (S.computer || []).entries()) { if (!c) continue; if (i >= r.teams) { S.computer[i] = null; continue; }
        const t = i + 1, da = () => r.spiel.S.computer[i] === c && !r.spiel.S.vorbei && !(S.uhr && S.uhr.aus); let n = 0;
        const tu = (aktion, werte = {}) => spiele(r, { ...zeit, computer: true, topic: `${BASIS}${r.id}/befehl/maschine/${t}`, payload: { id: `computer-${t}-${zeit.jetzt || Date.now()}-${++n}`, team: t, aktion, werte } });
        if (!da()) continue;
        if (c.runde !== S.runde) { c.runde = S.runde; c.g = {}; for (const regel of ['melden', 'weitermachen']) { const an = c.karte.regeln.includes(regel) && S.regelnan && (regel !== 'weitermachen' || S.weiteran); if (an !== !!S.schalter[i][regel] && S.regelnan) tu('regel', { regel, an }); } }
        if (S.pause) { c.g = {}; continue; }      // nach der Pause sieht er neu hin
        const b = spieler(spiel({ ...zeit, sicht: t }, { get: k => r.spiel[k], set () {} }, { get: k => ({ PRAEFIX: BASIS + r.id + '/', TEAMS: r.teams })[k] }), c.karte, c.g); if (b) tu(...b); } };
const rechne = (() => { SIMULATION })();
const gib = () => raus.map(l => l.length ? l : null);

if (msg.takt) { for (const r of Object.values(R)) { spiele(r, msg); spieleComputer(r, msg.jetzt ? { jetzt: msg.jetzt } : {}); } rechne(); return gib(); }
if (msg.geladen !== undefined) { if (Object.hasOwn(R, msg.raum)) spiele(R[msg.raum], msg); return gib(); }

if (msg.topic === BASIS + 'raeume') {
    let l = msg.payload; try { if (typeof l !== 'object' || Buffer.isBuffer(l)) l = JSON.parse(String(l)); } catch (e) { l = null; }
    const gut = x => x && /^[a-z0-9-]{1,40}$/.test(x.id || '') && x.id !== 'raeume' && /^[A-Za-z0-9]{8,64}$/.test(x.anzeige || '') && Number.isInteger(x.teams) && x.teams >= 1 && x.teams <= 6;
    if (!Array.isArray(l) || l.length > 6 || !l.every(gut) || new Set(l.map(x => x.id)).size !== l.length) { node.warn('Liste der Räume ist ungültig, die alte gilt weiter'); return null; }
    for (const x of l) {
        const r = R[x.id] || { id: x.id, spiel: {} }, start = Number.isInteger(x.start) && x.start >= 1 && x.start <= 12 ? x.start : 0;
        Object.assign(r, { titel: String(x.titel || '').slice(0, 40), teams: x.teams, anzeige: x.anzeige, start }); R[x.id] = r;
        if (r.spiel.S) r.spiel.S.dirty = true;      // Name oder Teams können neu sein: Bild noch einmal
    }
    for (const id of Object.keys(R)) if (!l.some(x => x.id === id)) {
        delete R[id];
        for (const t of ['boden', 'auftraege', 'rangliste', 'halle', 'angebote', 'wetter', 'fahrzeuge', 'zaehler', 'rueckruf', 'versuche', 'strategien', ...[1, 2, 3, 4, 5, 6].map(n => 'maschine/' + n)]) raus[0].push({ topic: BASIS + id + '/zustand/' + t, payload: '', retain: true });
        for (const i of [0, 1]) raus[4].push({ filename: `${stand(id)}-${i}.json` });
    }
    flow.set('RAEUME', R); return gib();
}

const [, id, rest] = /^([a-z0-9-]{1,40})\/(befehl\/.+)$/.exec(String(msg.topic).slice(BASIS.length)) || [];
if (!rest) return null;
if (Object.hasOwn(R, id)) { spiele(R[id], msg); return gib(); }
let b = msg.payload; try { if (typeof b !== 'object' || Buffer.isBuffer(b)) b = JSON.parse(String(b)); } catch (e) { b = null; }
if (msg.retain || !b || !/^[\w-]{1,64}$/.test(b.id || '')) return null;
raus[0].push({ topic: BASIS + id + '/ergebnis/' + ([1, 2, 3, 4, 5, 6].includes(Number(b.team)) ? Number(b.team) : 0), retain: false, payload: JSON.stringify({ id: b.id, ok: false, werte: {}, text: bekannt ? 'Diesen Raum gibt es nicht mehr.' : 'Die Halle startet gerade. Nichts ausgeführt, in ein paar Sekunden noch einmal.' }) });
return gib();
