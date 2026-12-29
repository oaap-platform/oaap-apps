// Angekommen, endgültig abgelehnt oder später noch einmal. Die Kennung (id) bleibt gleich: Der Empfänger erkennt, was er schon hat.
const s = msg.statusCode, p = msg.pass;
if (s >= 200 && s < 300) { const n = (context.get('n') || 0) + 1; context.set('n', n); node.status({ fill: 'green', shape: 'dot', text: `${n} angekommen, zuletzt ${p.nummer}` }); return null; }
if (s >= 300 && s < 500 && ![401, 403, 404, 408, 425, 429].includes(s)) { node.status({ fill: 'red', shape: 'ring', text: `${p.nummer} abgelehnt (${s})` }); node.error(`Charge ${p.nummer}: Der Empfänger lehnt sie ab (HTTP ${s}).`, msg); return null; }
return { pass: p, grund: `Empfänger antwortet nicht richtig (${s})` };
