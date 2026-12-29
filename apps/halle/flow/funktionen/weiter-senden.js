// Wohin, sagt allein die Verwaltung: Sie ordnet dieser Instanz das Ziel „ziel“ zu. Adresse und Zugangsdaten stehen nie im Flow.
const ziel = (env.get('OAAP_DESTINATION_ZIEL_URL') || '').replace(/\/+$/, '');
if (!ziel) { node.status({ fill: 'red', shape: 'ring', text: 'kein Ziel zugeordnet' }); return [null, { pass: msg.pass, grund: 'dieser Instanz ist kein Ziel „ziel“ zugeordnet' }]; }
node.status({ fill: 'green', shape: 'dot', text: msg.pass.nummer });
return [{ pass: msg.pass, method: 'POST', url: ziel + (env.get('PFAD') || '/chargenpass'), headers: { 'Content-Type': 'application/json' }, requestTimeout: 20000, followRedirects: false, payload: JSON.stringify(msg.pass.fertig) }, null];
