// Immer länger warten: 5 s, 10 s, 20 s … höchstens 5 Minuten. Zwölf Versuche sind rund 30 Minuten. Ausgang 1: neu lesen. Ausgang 2: nur neu senden.
const p = msg.pass, grund = msg.grund || (msg.error || {}).message || 'unbekannt', n = p.versuch + 1, lesen = !p.fertig;
if (n >= 12) { node.status({ fill: 'yellow', shape: 'ring', text: `${p.nummer} aufgegeben` }); node.warn(`Charge ${p.nummer} nicht weitergegeben: ${grund}${lesen && msg.grund ? '. Schreibt der Raum in den Zwilling?' : ''}`); return null; }
const raus = { pass: { nummer: p.nummer, raum: p.raum, versuch: n, ...(lesen ? {} : { fertig: p.fertig }) }, delay: Math.min(300000, 5000 * 2 ** (n - 1)) };
return lesen ? [raus, null] : [null, raus];
