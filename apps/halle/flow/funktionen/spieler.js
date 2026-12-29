// Computerspieler (RFC-0169): eine Entscheidung nach der Strategiekarte, ohne Nebenwirkung und ohne KI.
// sicht: was das Team selbst sehen kann, von schiedsrichter.js. karte: { wahl, regeln, warten, denkt }. g: das Gedächtnis des Spielers { z, ab }.
// Ergebnis: [Aktion, Werte] wie von einem Menschen, oder null: gerade nichts zu tun.
const m = sicht.m, z = `${m.status} ${m.auftrag} ${m.ist}`, denkt = karte.denkt * 1000; if (g.z !== z) { g.z = z; g.ab = sicht.jetzt + denkt; }     // erst hinsehen, dann handeln
if (sicht.jetzt < g.ab) return null;
const tu = (aktion, werte = {}) => { g.ab = sicht.jetzt + denkt; return [aktion, werte]; };     // auch nach einer Ablehnung nicht hämmern
// Sekunden, bis der Auftrag fertig ist: Maschine plus alle Handgriffe, die keine Regel übernimmt.
const dauer = a => a.sekunden + karte.denkt * (1 + (karte.regeln.includes('weitermachen') ? 0 : a.vorgaenge - 1) + (karte.regeln.includes('melden') ? 0 : a.vorgaenge));
if (m.status === 'stoerung') return tu('beheben');
if (m.status === 'fertig') return tu('melden', { auftrag: m.auftrag, menge: m.stueck });
if (m.status === 'bereit') { const billiger = sicht.preis > sicht.naechster && (karte.warten === 'immer' || (karte.warten === 'wolken' && sicht.preis === 5));
    return billiger && sicht.rest - sicht.wechsel > dauer(m.offen) * 1000 ? null : tu('starten'); }     // nie so lange warten, dass es nicht mehr reicht
if (m.status !== 'frei') return null;
const l = sicht.offen.filter(a => dauer(a) * 1000 <= sicht.rest); if (!l.length) return null;      // was nicht mehr fertig wird, kostet nur
const wert = { umsatz: a => a.umsatz, gewinn: a => a.gewinn, minute: a => a.gewinn / dauer(a), ruesten: a => -a.ruesten }[karte.wahl];
return tu('ruesten', { auftrag: (wert ? l.reduce((x, a) => wert(a) > wert(x) ? a : x) : l[0]).nummer });
