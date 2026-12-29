// RFC-0168 §8: Eine neue Charge der Halle. Das Ereignis nennt nur ihre Nummer; was sie ausmacht, steht im Zwilling.
const e = msg.event || {}, d = msg.payload || {}, gesehen = context.get('gesehen') || [], raum = env.get('RAUM') || 'alle';
if (e.type !== 'app.halle.batch.recorded.v1' || !e.id || gesehen.includes(e.id) || (raum !== 'alle' && raum !== d.room)) return null;     // zweimal zugestellt, einmal weitergegeben
if (![d.batch, d.room].every(x => typeof x === 'string' && /^[A-Za-z0-9-]{1,40}$/.test(x))) return null;
context.set('gesehen', [...gesehen, e.id].slice(-1000));
return { pass: { nummer: d.batch, raum: d.room, versuch: 0 }, operation: 'query' };
