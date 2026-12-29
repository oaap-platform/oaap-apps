// Beispiel für das andere System: Es nimmt Chargenpässe an und merkt sich die letzten 200, bis Node-RED neu startet.
const nein = (code, text) => ({ req: msg.req, res: msg.res, statusCode: code, headers: { 'Content-Type': 'application/json' }, payload: { error: text } });
if (!msg.req.headers['x-oaap-source-instance']) return nein(403, 'Nur eine App des Mandanten liefert hier, über ein Ziel der Verwaltung.');      // die Kopfzeile setzt allein das Gateway
const c = msg.payload, wort = (x, n) => typeof x === 'string' && x.length > 0 && x.length <= n, zahl = x => typeof x === 'number' && Number.isFinite(x) && x >= 0;
if (!c || typeof c !== 'object' || c.format !== 'oaap.halle.batch/1') return nein(400, 'Erwartet wird format oaap.halle.batch/1.');
if (!wort(c.id, 80) || !wort(c.number, 40) || !wort(c.status, 20) || !wort(c.madeAt, 40) || !zahl(c.quantity) || !c.article || !wort(c.article.name, 80) || !c.footprint || !Array.isArray(c.madeFrom) || !c.madeFrom.length || c.madeFrom.length > 50
    || !c.madeFrom.every(t => t && wort(t.lot, 40) && wort(t.material, 40) && wort(t.supplier, 80) && zahl(t.pieces))) return nein(422, 'Der Pass ist unvollständig.');
const da = flow.get('paesse') || [], neu = !da.some(x => x.id === c.id);
flow.set('paesse', [{ id: c.id, da: Date.now(), von: String(msg.req.headers['x-oaap-source-instance']).slice(0, 64), pass: c }, ...da.filter(x => x.id !== c.id)].slice(0, 200));
return { req: msg.req, res: msg.res, statusCode: neu ? 201 : 200, headers: { 'Content-Type': 'application/json' }, payload: { received: c.id, new: neu } };
