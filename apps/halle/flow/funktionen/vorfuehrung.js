// Künstliche Befehle für einen Raum, damit die Halle ohne Teams lebt; die Leitung schaltet sie ein. bauen.js ruft das je Raum auf.
const S = flow.get('S'); if (!S || !S.demo || S.pause) return null;
const n = (context.get('n') || 0) + 1; context.set('n', n);
const b = (thema, team, aktion, werte = {}) => ({ topic: env.get('PRAEFIX') + 'befehl/' + thema, payload: JSON.stringify({ id: `v-${Date.now()}-${n}`, zeit: Date.now(), team, person: 'Vorführung', aktion, werte }) });
if (S.auftraege.every(a => a.status === 'erledigt')) return b('leitung', 0, 'zuruecksetzen');
if (S.grad >= 2 && n % 2) for (const m of S.masch) for (const [art, not] of [['bringen', m.ein <= 40], ['abholen', m.aus >= 40]])
    if (not && !S.best.some(o => o.m === m.nr && o.art === art)) return b('maschine/' + m.nr, m.nr, art);
const krank = S.masch.find(m => m.status === 'stoerung');
if (krank && n % 6 === 0) return b('maschine/' + krank.nr, krank.nr, 'beheben');
if (!krank && n % 23 === 0) { const l = S.masch.filter(m => m.status === 'produktion'); if (l.length) return b('leitung', 0, 'stoerung', { maschine: l[n % l.length].nr, text: ['Werkzeugbruch', 'Kühlmittel leer', 'Tür offen'][n % 3] }); }
if (n % 7 === 3) { const t = 1 + n % 6; return b('maschine/' + t, t, 'sagen', { text: ['Läuft bei uns! 😎🚀', 'Kaffeepause? ☕🥐', 'Wer hat den 13er Schlüssel gesehen? 🔧👀', 'Schicht 1 grüßt Maschine 6 👋🤖', 'Rekord! 🏆🎉'][Math.floor(n / 7) % 5] }); }
if (n % 4 === 1) { const t = 1 + n % 6; return [
    b('boden', t, 'faerben', { bereich: 'A1>A10>T10', farbe: 'grün', muster: 'lauf', kanten: 'außen' }), b('boden', t, 'faerben', { bereich: 'E13:H17', farbe: 'gelb' }),
    b('gewicht', t, 'setzen', { feld: 'F15', kg: 75 }), b('boden', t, 'faerben', { bereich: 'M3:P6', farbe: 'rot', muster: 'blinken', kanten: 'außen' }),
    b('boden', t, 'faerben', { bereich: 'K12>K18>R18', farbe: 'blau', kanten: 'außen' }), b('gewicht', t, 'setzen', { feld: 'N5', kg: 320 }),
    b('boden', t, 'faerben', { bereich: 'A1:T20', farbe: 'aus' }), b('boden', t, 'faerben', { bereich: 'C3:C6,S13:S16', farbe: 'violett' })][Math.floor(n / 4) % 8]; }
const m = S.masch[n % 6], a = S.auftraege.find(x => x.nummer === m.auftrag), mein = S.auftraege.filter(x => x.status === 'in Arbeit' && x.maschine === m.nr && x !== a), offen = S.auftraege.find(x => x.status === 'offen' && x.frist) || S.auftraege.find(x => x.status === 'offen');
if (m.status === 'bereit' && a.ist && !mein.length && offen && n % 5 < 2) return b('maschine/' + m.nr, m.nr, 'ruesten', { auftrag: offen.nummer });     // zeigt einen unterbrochenen Auftrag
if (m.status === 'frei') { const o = mein[0] || offen; return o ? b('maschine/' + m.nr, m.nr, 'ruesten', { auftrag: o.nummer }) : null; }
if (m.status === 'bereit') return b('maschine/' + m.nr, m.nr, 'starten');
if (m.status === 'fertig') return b('maschine/' + m.nr, m.nr, 'melden', { auftrag: a.nummer, menge: n % 5 === 0 ? a.hoechst + 10 : m.stueck });
return null;
