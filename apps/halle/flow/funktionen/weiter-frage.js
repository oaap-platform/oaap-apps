// Nur die Gruppe halle.batch: was auch ein Kunde sähe. Team, Zeiten, Störungen und Kosten (halle.production) holt der Flow gar nicht erst.
return { pass: { nummer: msg.pass.nummer, raum: msg.pass.raum, versuch: msg.pass.versuch }, operation: 'query', payload: { type: 'HallBatch', fields: 'halle.batch', limit: 2,
    where: [`halle.batch.hallBatchNumber=${msg.pass.nummer}`, `halle.production.hallRoom=${msg.pass.raum}`] } };
