// Schickt jedem Bildschirm nur das Bild seines Raums. Der Bildschirm meldet alle zwei Sekunden den Code aus seiner Adresse (?raum=…).
// Eingang: {raum, payload} vom Verteiler oder {anzeige, _client} vom Bildschirm. Das Dashboard hängt _client an alles, was aus einem Browser kommt:
// Damit zählt davon nur die Anmeldung, nie ein Bild und nie eine Uhrzeit. Nie eine Nachricht ohne _client: Die ginge an alle.
const R = flow.get('RAEUME'), V = context.get('V') || {}, B = context.get('B') || {}, jetzt = Date.now(), HOECHSTENS = 300; context.set('V', V); context.set('B', B);
const raum = code => Object.values(R || {}).find(r => r.anzeige === code);
const an = (socketId, payload) => ({ payload, _client: { socketId } });
const bild = r => ({ ...B[r.id], titel: r.titel, teams: r.teams, zeit: jetzt });     // zeit: der Bildschirm rechnet Restzeiten damit, seine Uhr darf falsch gehen
if (msg._client || msg.anzeige !== undefined) {
    const s = msg._client && msg._client.socketId; if (!s || typeof msg.anzeige !== 'string') return null;
    for (const k of Object.keys(V)) if (V[k].bis < jetzt) delete V[k];
    const code = msg.anzeige.slice(0, 64), r = raum(code), alt = V[s];
    const sieht = !R ? '' : !r ? '?' : B[r.id] ? r.id : '';      // vor der ersten Liste weiß niemand, ob es den Raum gibt
    if (!alt && Object.keys(V).length >= HOECHSTENS) return null;
    V[s] = { code, bis: jetzt + 10000, sieht };
    if (!sieht || (alt && alt.code === code && alt.sieht === sieht)) return null;
    return an(s, r ? bild(r) : { unbekannt: true });
}
if (!msg.raum || !R || !Object.hasOwn(R, msg.raum)) return null;
B[msg.raum] = msg.payload; for (const id of Object.keys(B)) if (!Object.hasOwn(R, id)) delete B[id];
const r = R[msg.raum], l = Object.entries(V).filter(([, v]) => v.bis >= jetzt && v.code === r.anzeige);
for (const [, v] of l) v.sieht = r.id;
return l.length ? [l.map(([s]) => an(s, bild(r)))] : null;
