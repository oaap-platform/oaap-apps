// Ein Rückruf der Halle wird je betroffenem Team ein Vorgang, jeder im Bereich seines Teams. Gesperrt wird in der Halle, nicht hier.
const e = msg.event || {}, d = msg.payload || {}, gesehen = context.get('gesehen') || [], raum = env.get('RAUM') || 'alle';
if (e.type !== 'app.halle.recall.started.v1' || !e.id || gesehen.includes(e.id) || !Array.isArray(d.teams) || (raum !== 'alle' && raum !== d.room)) return null;     // zweimal zugestellt, einmal angelegt
context.set('gesehen', [...gesehen, e.id].slice(-200));
return [d.teams.map(team => ({ payload: { title: `Rückruf ${d.lot}: Team ${team} prüft und sperrt`, queue: `${env.get('BEREICH') || 'halle-team'}-${team}`, object: { kind: 'halle-materialcharge', id: e.subject },
    body: `Lieferant ${d.supplier} ruft ${d.material} ${d.lot} zurück. Ihr Team hat dieses Material verarbeitet.\n\n1. In der Halle nachsehen, was betroffen ist: im Chat „Was betrifft uns der Rückruf?“ oder auf der Seite „Mein Team“.\n2. Dort innerhalb von zwei Minuten sperren.\n3. Hier festhalten, was gesperrt wurde und warum, dann den Vorgang erledigen.\n\nRaum ${d.room}. Angelegt durch einen Flow in Node-RED, ohne KI.` } }))];
