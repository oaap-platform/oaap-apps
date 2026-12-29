// Ausgang 1: das nächste Objekt holen. Ausgang 2: der fertige Pass. Ausgang 3: noch nicht im Zwilling, später noch einmal.
const p = msg.pass, a = msg.payload || {}, urn = r => r.target;
if (!p.charge) {
    const c = (a.objects || [])[0];
    if (!c) return [null, null, { pass: p, grund: 'steht nicht im Zwilling' }];
    const r = c.groups['halle.batch'].relations;
    p.charge = c; p.stand = a.at; p.teile = {};
    p.offen = [...new Set([...r.filter(x => x.key === 'hallIsOf'), ...r.filter(x => x.key === 'hallMadeFrom')].map(urn))];
} else p.teile[a.id] = a;
if (p.offen.length) return [{ pass: p, operation: 'get', payload: p.offen.shift() }, null, null];
const g = p.charge.groups['halle.batch'], w = g.attributes, von = k => g.relations.filter(r => r.key === k), artikel = von('hallIsOf').map(r => p.teile[urn(r)].groups['halle.part'].attributes)[0] || {};
const pass = { format: 'oaap.halle.batch/1', id: p.charge.id, number: w.hallBatchNumber, status: (p.charge.status || {}).value, readAt: p.stand, madeAt: w.hallMadeAt, quantity: w.hallQuantity,
    article: { name: artikel.hallPartName, billOfMaterial: artikel.hallBillOfMaterial, energyPerPieceKwh: artikel.hallEnergyPerPiece },
    madeFrom: von('hallMadeFrom').map(r => { const l = p.teile[urn(r)].groups['halle.lot'].attributes; return { lot: l.hallLotNumber, material: l.hallMaterial, supplier: l.hallSupplier, pieces: (r.annotations || {}).hallPieces, arrivedAt: l.hallArrivedAt }; }),
    footprint: { energyKwh: w.hallEnergy, solarSharePercent: w.hallSolarShare, lubricantLitres: w.hallLubricant, co2Kg: w.hallCarbon },
    invented: true };       // Spielwerte: Lieferanten, Mengen, Strom und CO₂ sind erfunden
return [null, { pass: { nummer: p.nummer, raum: p.raum, versuch: 0, fertig: pass } }, null];
