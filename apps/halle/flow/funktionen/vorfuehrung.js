// Künstliche Befehle für einen Raum, damit die Halle ohne Teams lebt; die Leitung schaltet sie ein. bauen.js ruft das je Raum zweimal je Sekunde auf.
// Den Zeitplan führt schiedsrichter.js (S.vorf): Hier wird nur nachgesehen, was an jeder Maschine als Nächstes dran ist. Dieselben Befehle wie von Teams, mit denselben Regeln.
const S = flow.get('S'), v = S && S.demo && S.vorf; if (!v || S.pause || v.aus) return null;
const t = v.tick, abstand = { 2: 5000, 5: 9000, 15: 16000 }[v.minuten]; let c = context.get('c'); if (!c || c.nr !== v.nr) c = { nr: v.nr, n: 0, ab: {}, krank: {}, e: Math.max(0, Math.floor((t - v.beginn - 2500) / abstand)), s: 0, eil: 0, falsch: false };
const aus = [], b = (thema, team, aktion, werte = {}) => aus.push({ topic: env.get('PRAEFIX') + 'befehl/' + thema, payload: JSON.stringify({ id: `v-${Date.now()}-${++c.n}`, zeit: Date.now(), team, person: 'Vorführung', aktion, werte }) });
const teil = (t - v.beginn) / (v.ende - v.beginn), offen = S.auftraege.filter(a => a.status === 'offen');
for (const m of S.masch.slice(0, v.teams)) {
    const tu = (aktion, werte, ms) => { b('maschine/' + m.nr, m.nr, aktion, werte); c.ab[m.nr] = t + ms; }, regel = S.schalter[m.nr - 1], a = S.auftraege.find(x => x.nummer === m.auftrag);
    const noch = v.je > v.dran[m.nr - 1] || a;      // am Ende nichts mehr bestellen, was niemand braucht
    if (S.grad >= 2 && noch) for (const [art, not, r] of [['bringen', m.ein <= 40, 'nachschub'], ['abholen', m.aus >= 40, 'abholen']]) if (not && !(S.regelnan && regel[r]) && !S.best.some(o => o.m === m.nr && o.art === art)) b('maschine/' + m.nr, m.nr, art);
    if (m.status !== 'stoerung') delete c.krank[m.nr]; else if (t - (c.krank[m.nr] ||= t) < 4000) continue;
    if (t < (c.ab[m.nr] || 0)) continue;
    if (m.status === 'stoerung') tu('beheben', {}, 800);
    else if (m.status === 'frei') { const o = S.auftraege.find(x => x.status === 'in Arbeit' && x.maschine === m.nr) || offen.find(x => x.frist) || offen[0], dran = v.dran[m.nr - 1];
        if (o && (dran >= v.je || t >= v.beginn + 1500 + (m.nr - 1) * v.versatz + dran * v.abschnitt)) { tu('ruesten', { auftrag: o.nummer }, 1000); if (offen.includes(o)) offen.splice(offen.indexOf(o), 1); } }
    else if (m.status === 'bereit') tu('starten', {}, 1000);
    else if (m.status === 'fertig' && a) { const zuviel = !c.falsch && teil > .15; if (zuviel) c.falsch = true; tu('melden', { auftrag: a.nummer, menge: zuviel ? a.hoechst + 10 : m.stueck }, zuviel ? 1500 : 500); }     // einmal lehnt die Halle etwas ab
}
if (c.s < (v.minuten === 2 ? 1 : v.minuten === 5 ? 2 : 5) && teil > (c.s + 1) * (v.minuten === 15 ? .15 : .3)) { const l = S.masch.filter(m => m.nr <= v.teams && m.status === 'produktion' && !m.wartet);
    if (l.length) { b('leitung', 0, 'stoerung', { maschine: l[c.s % l.length].nr, text: ['Werkzeugbruch', 'Kühlmittel leer', 'Tür offen'][c.s % 3] }); c.s++; } }
if (S.vorzug && c.eil < (v.minuten === 15 ? 3 : 1) && teil > .2 + c.eil * .25 && offen.length < 12) { c.eil++; if (!offen.some(a => a.frist)) b('leitung', 0, 'eilauftrag'); }
// Leben auf dem Boden: der Reihe nach, in den letzten zehn Prozent nichts Neues mehr.
if (teil < .9 && t - v.beginn > 2500 + c.e * abstand) { const k = 1 + c.e % v.teams, sag = text => b('maschine/' + k, k, 'sagen', { text }), male = (bereich, farbe, rest = {}) => b('boden', k, 'faerben', { bereich, farbe, ...rest });
    [() => male('A1>A10>T10', 'grün', { muster: 'lauf', kanten: 'außen' }), () => sag('Läuft bei uns! 😎🚀'), () => { male('E13:H17', 'gelb'); b('gewicht', k, 'setzen', { feld: 'F15', kg: 75 }); },
        () => { if (!S.sperren.length) { b('boden', k, 'sperren', { bereich: 'M4:O6' }); c.wer = k; } }, () => sag('Wer hat den 13er Schlüssel gesehen? 🔧👀'), () => male('K12>K18>R18', 'blau', { kanten: 'außen' }),
        () => sag('Kaffeepause? ☕🥐'), () => { if (c.wer) b('boden', c.wer, 'freigeben', { bereich: 'M4:O6' }); c.wer = 0; }, () => b('gewicht', k, 'setzen', { feld: 'N14', kg: 320 }), () => sag('Rekord! 🏆🎉'),
        () => male('C3:C6,S13:S16', 'violett'), () => male('A1:T20', 'aus')][c.e % 12](); c.e++; }
context.set('c', c); return aus.length ? aus : null;
