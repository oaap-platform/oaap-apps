// Ein Ereignis der Halle wird ein Vorgang. msg.event ist das ganze Ereignis, msg.payload sind seine Daten.
const e = msg.event || {}, d = msg.payload || {}, gesehen = context.get('gesehen') || [];
if (e.type !== 'app.halle.order.finished.v1' || !e.id || gesehen.includes(e.id)) return null;     // zweimal zugestellt, einmal angelegt
context.set('gesehen', [...gesehen, e.id].slice(-200));
const euro = d.revenue_euro === undefined ? '' : `\nUmsatz ${d.revenue_euro} €, Kosten ${d.cost_euro} €`;
return { payload: { title: `Auftrag ${d.order} fertig: ${d.quantity} Stück, Team ${d.team}`, queue: env.get('EINGANG') || 'eingang', object: { kind: 'halle-auftrag', id: e.subject },
    body: `Raum ${d.room}, Team ${d.team}\nAuftrag ${d.order}, ${d.quantity} Stück${euro}\nFertig: ${e.time}\n\nAngelegt durch einen Flow in Node-RED, ohne KI.` } };
