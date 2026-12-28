// Einziger Schiedsrichter EINES Raums; verteiler.js ruft ihn je Raum mit eigenem flow und env. Eingang: Befehle von MQTT oder msg.takt (alle 200 ms).
// Ausgang 1: MQTT-Nachrichten, 2: ganzes Bild fürs Dashboard, 3: Spielstand lesen, 4: Spielstand schreiben.
// Antworten: ein festes Thema je Team, die Nummer des Befehls steht darin. Ein neues Thema je Befehl kostet am Broker jedes Mal eine Rückfrage (RFC-0162 M4).
const antwortthema = t => 'ergebnis/' + ([1, 2, 3, 4, 5, 6].includes(Number(t)) ? Number(t) : 0);
const P = env.get('PRAEFIX'), jetzt = msg.jetzt || Date.now(), RUEST_MS = 8000, BLASE_MS = 9000, STAND_V = 3;
// Fahrzeuge (Plan §13): Lager je Maschine, Halteplatz vor jeder Maschine, vier Tore am rechten Rand (T9 bis T12) zum unsichtbaren Hauptlager.
const PLATZ = 80, LADUNG = 40, LADE_MS = 3000, HALT = [3, 10, 17, 383, 390, 397], TORE = [179, 199, 219, 239], WAS = { bringen: 'Teile bringen', abholen: 'Teile abholen' };
const flotte = n => Array.from({ length: n }, (_, i) => ({ nr: i + 1, ort: -1, tor: TORE[i % 4], tut: 'depot', m: 0, bis: 0, seit: 0, defekt: 0, geholt: false, steht: false }));
const FARBEN = { aus: '0', rot: '1', 'grün': '2', gelb: '3', blau: '4', violett: '5', 'weiß': '6' };
const MUSTER = { an: 'a', blinken: 'b', lauf: 'l' };
const auftrag = (nummer, material, soll, hoechst, hinweis = '') => ({ nummer, material, soll, hoechst, hinweis, ist: 0, maschine: 0, status: 'offen', kosten: 0 });
const neu = () => ({
    v: STAND_V, nr: 0, naechste: 1008, pause: false, fertig: [0, 0, 0, 0, 0, 0],
    f: Array(840).fill('0'), m: Array(840).fill('a'), kg: {},
    masch: [1, 2, 3, 4, 5, 6].map(nr => ({ nr, status: 'frei', text: 'bereit für einen Auftrag', auftrag: 0, stueck: 0, lauf: 0, ein: PLATZ, aus: 0, wartet: '' })),
    grad: 0, tempo: 2, fz: [], best: [], zonen: [], schlag: 0, ausfall: 0,
    auftraege: [auftrag(1000, 'Gehäuse G1', 120, 40), auftrag(1001, 'Welle W20', 60, 30), auftrag(1002, 'Flansch F8', 90, 30, 'eilt'),
        auftrag(1003, 'Deckel D4', 100, 50), auftrag(1004, 'Lager L6', 80, 20), auftrag(1005, 'Zahnrad Z32', 75, 25),
        auftrag(1006, 'Platte P2', 60, 20), auftrag(1007, 'Buchse B10', 150, 50)],
    umsatz: [0, 0, 0, 0, 0, 0], konto: [0, 0, 0, 0, 0, 0], spiel: 'stueck', tausch: false, angebote: [], angebot: 0, sonne: false, wetter: null, fahrgeld: false, fahrten: [0, 0, 0, 0, 0, 0], fahreuro: [0, 0, 0, 0, 0, 0], eilfolge: 0, vorzug: false, eilab: 0, eiltick: jetzt, aktiv: 0, uhr: null,
    punkte: [0, 0, 0, 0, 0, 0], log: [], gesehen: {}, reihe: [], frisch: true, demo: !!env.get('VORFUEHRUNG'), start: Number(env.get('AUFTRAEGE')) || 0
});
let S = flow.get('S');
// Eine neue Fassung des Flows findet den alten Spielstand im Speicher: Fehlendes ergänzen und alles neu melden.
const REGELN = '1.6.1'; if (S && S.regeln !== REGELN) { S = { ...neu(), ...S, regeln: REGELN, frisch: true, dirty: true }; flow.set('S', S); }
// ---- Auftragskarten (Plan §16): fünf Kategorien, je 1 bis 5 Sterne. Sterne heißen „viel davon“, nicht „gut“.
// Je Teil: Euro je Stück, Rüsten in Sekunden, kWh je Stück; alles erfunden. Umsatz und Rüsten zählen im Spiel „gewinn“, Energie nur, wenn die Leitung dazu „Strom und Sonne“ einschaltet.
// Was nicht zählt, hat einen leeren Wert, damit niemand danach plant.
const TEILWERTE = { 'Gehäuse G1': [8, 12, .25], 'Welle W20': [6, 6, .13], 'Flansch F8': [12, 20, .2], 'Deckel D4': [5, 8, .12], 'Lager L6': [10, 14, .52], 'Zahnrad Z32': [13, 24, .35], 'Platte P2': [5, 5, .37], 'Buchse B10': [9, 8, .32],
    'Kolben K5': [11, 16, .4], 'Ventil V12': [14, 22, .15], 'Hebel H3': [7, 12, .2], 'Ritzel R16': [9, 16, .13], 'Träger T9': [8, 10, .5], 'Rolle R40': [4, 6, .1], 'Nabe N7': [10, 14, .22], 'Spindel S25': [15, 24, .45] };
const zaehltJetzt = () => S.spiel === 'gewinn' ? ['umsatz', 'ruesten', 'komplex', 'dauer', ...(S.sonne ? ['energie'] : [])] : ['komplex', 'dauer'], MINI_MAX = 5;   // so viele Minikarten passen über eine Maschine
const sterne = (x, grenzen) => 1 + grenzen.filter(g => x >= g).length;
// ---- Gewinn (Plan §16 Stufe B). Gebucht wird immer, gezeigt nur im Spiel „gewinn“; so kann die Leitung mitten in der Runde umschalten.
// Kosten hängen am Auftrag, solange ein Team ihn hält: ein Tausch nimmt sie mit. Fertig oder freigegeben gehen sie aufs Konto des Teams, das ihn hatte.
const RUEST_EURO = 8, STUECK_EURO = 1, ANGEBOT_MS = 120000, ANGEBOTE_MAX = 3;
const ruestSek = a => S.spiel === 'gewinn' ? (TEILWERTE[a.material] || [8, 12])[1] : RUEST_MS / 1000;
const grundpreis = a => a.soll * (TEILWERTE[a.material] || [8])[0], erloes = a => grundpreis(a) + (a.plus || 0);     // plus: Aufschlag eines rechtzeitig fertigen Eilauftrags
const koste = (a, euro) => { a.kosten = (a.kosten || 0) + euro; };
const buche = a => { if (a.maschine) S.konto[a.maschine - 1] += a.kosten || 0; };
const loslassen = a => { buche(a); Object.assign(a, { maschine: 0, status: 'offen', kosten: 0 }); };     // wieder für alle, ohne die alten Kosten
const gewinn = t => S.umsatz[t - 1] - S.konto[t - 1] - S.auftraege.reduce((n, a) => n + (a.status === 'in Arbeit' && a.maschine === t ? a.kosten || 0 : 0), 0);
// ---- Strom und Sonne (Plan §16 Stufe C): Das Wetter macht den Strompreis, für alle gleich. Es gilt der Preis beim Start eines Vorgangs.
// arten[0] ist jetzt, [1] der nächste Abschnitt und sicher, [2] und [3] können sich beim nächsten Wechsel noch ändern. Kein Wetter kommt öfter als zweimal nacheinander.
const PREIS = { sonnig: 1, wolkig: 3, bedeckt: 5 }, WETTER_MS = 90000, ANDERS = .25;
const naechstes = (l, alt) => { const [x, y] = l.slice(-2), geht = w => !(w === x && w === y); if (alt && geht(alt) && Math.random() >= ANDERS) return alt;
    const topf = ['sonnig', 'sonnig', 'sonnig', 'wolkig', 'wolkig', 'wolkig', 'wolkig', 'bedeckt', 'bedeckt', 'bedeckt'].filter(geht); return topf[Math.floor(Math.random() * topf.length)]; };
const neuesWetter = () => { const l = ['', '']; for (let i = 0; i < 4; i++) l.push(naechstes(l)); return { arten: l.slice(2), bis: S.uhr && !S.uhr.aus ? S.uhr.bis : jetzt + WETTER_MS, tick: jetzt }; };
// ---- Rundenuhr (Plan §16): Die Runde hat eine feste Zahl von Takten, so lang wie ein Abschnitt des Wetters. Wetter, Eilaufträge und neue Aufträge hängen am Takt.
// Nach dem letzten Takt steht die Halle (aus), bis die Leitung neu würfelt. In der Pause steht die Uhr.
const TAKTE = [0, 10, 20, 30], OFFEN_ZIEL = 6, zuEnde = () => !!(S.uhr && S.uhr.aus), rundenrest = () => !S.uhr ? Infinity : S.uhr.aus ? 0 : S.uhr.bis - S.uhr.tick + (S.uhr.takte - S.uhr.nr) * WETTER_MS;
const uhrbild = () => S.uhr ? { an: true, nr: S.uhr.nr, takte: S.uhr.takte, bis: S.uhr.bis, abschnitt: WETTER_MS, steht: S.uhr.aus ? 0 : S.pause ? S.uhr.bis - S.uhr.tick : null, aus: S.uhr.aus } : { an: false };
const wechsle = w => { const l = [w.arten[0], w.arten[1]]; l.push(naechstes(l, w.arten[2])); l.push(naechstes(l, w.arten[3])); l.push(naechstes(l)); w.arten = l.slice(1); w.bis += WETTER_MS; };
const strom = (a, stueck, preis) => Math.round(stueck * (TEILWERTE[a.material] || [8, 12, .25])[2] * preis);     // je Vorgang auf ganze Euro
const stromRest = (a, preis) => { let e = 0; for (let n = a.soll - a.ist; n > 0; n -= a.hoechst) e += strom(a, Math.min(n, a.hoechst), preis); return e; };
const jeWetter = f => Object.fromEntries(Object.entries(PREIS).map(([w, p]) => [w, f(p)]));
const preisJetzt = () => S.sonne ? PREIS[S.wetter.arten[0]] : 0;
const karte5 = a => { const [euro, ruest, kwh] = TEILWERTE[a.material] || [8, 12, .25], vorgaenge = Math.ceil(a.soll / a.hoechst), sek = Math.round(ruestSek(a) + a.soll / 2), ja = zaehltJetzt();
    return [['umsatz', 'Umsatz', sterne(a.soll * euro, [400, 700, 1000, 1400]), `${a.soll * euro} €`], ['ruesten', 'Rüsten', sterne(ruest, [8, 12, 16, 22]), `${ruest} s`],
        ['komplex', 'Komplexität', Math.min(5, vorgaenge), `${vorgaenge} ×`], ['dauer', 'Dauer', sterne(sek, [35, 50, 65, 85]), `${sek} s`], ['energie', 'Energie', sterne(a.soll * kwh, [10, 20, 30, 42]), `${Math.round(a.soll * kwh)} kWh`]]
        .map(([art, name, n, wert]) => { const zaehlt = ja.includes(art); return { art, name, sterne: n, zaehlt, wert: zaehlt ? wert : '' }; }); };
// Angefangen: Menge gemeldet, aber noch nicht fertig. Ein solcher Auftrag bleibt an seiner Maschine, auch wenn sie gerade etwas anderes tut.
const unterbrochen = a => a.status === 'in Arbeit' && S.masch[a.maschine - 1].auftrag !== a.nummer;
// ---- Vorziehen und Eilaufträge (Plan §16 Stufe E). frist: bis wann die letzte Menge gemeldet sein muss; steht in der Pause. Abgelaufen heißt normaler Umsatz, keine Strafe.
const EIL_PLUS = .5, EIL_GRUND_MS = 120000, AKTIV_MS = 300000;
const eilbild = a => a.frist ? { eil: { bis: a.frist, steht: S.pause ? a.frist - S.eiltick : null, aufschlag: a.aufschlag } } : a.verpasst ? { eil_verpasst: true } : a.plus ? { aufschlag_bekommen: a.plus } : {};
const auftragsbild = ({ kosten, frist, aufschlag, plus, verpasst, ...a }) => ({ ...a, hinweis: S.vorzug ? (frist ? 'eilt' : '') : a.hinweis, ...eilbild({ frist, aufschlag, plus, verpasst }), unterbrochen: unterbrochen(a), karte: karte5(a), ruest_s: ruestSek(a), ...(S.spiel === 'gewinn' ? { umsatz: erloes({ ...a, plus }), ruesten_euro: ruestSek(a) * RUEST_EURO, kosten: kosten || 0, kosten_noch: ruestSek(a) * RUEST_EURO + (a.soll - a.ist) * STUECK_EURO + stromRest(a, preisJetzt()) } : {}),
    ...(S.sonne ? { strom_jetzt: stromRest(a, preisJetzt()), strom_rest: jeWetter(p => stromRest(a, p)), strom_vorgang: jeWetter(p => strom(a, Math.min(a.hoechst, a.soll - a.ist), p)) } : {}) });
// ---- Neustart: Der Spielstand liegt abwechselnd in zwei Dateien; bricht ein Schreiben ab, gilt die andere. Vor dem Laden wirkt kein Befehl.
const datei = i => `${env.get('STAND')}-${i}.json`;
if (!S) {
    const L = flow.get('L') || { offen: null, beste: null }; flow.set('L', L);
    if (msg.geladen !== undefined) {
        if (!L.offen || !L.offen.includes(msg.geladen)) return null;
        L.offen = L.offen.filter(i => i !== msg.geladen); let x = null;
        if (!msg.error) { try { x = JSON.parse(msg.payload); } catch (e) { node.warn('Spielstand ' + msg.geladen + ' ist unlesbar'); } }
        if (x && x.v === STAND_V && Array.isArray(x.f) && x.f.length === 840 && x.m.length === 840 && x.masch.length === 6 && (!L.beste || x.nr > L.beste.nr)) L.beste = { ...neu(), ...x, masch: x.masch.map(m => ({ ein: PLATZ, aus: 0, wartet: '', ...m })) };   // ältere Stände kennen keine Lager
        if (L.offen.length) return null;
        S = L.beste || neu(); Object.assign(S, { frisch: true, boden: true, dirty: true, puls: 0 }); flow.set('S', S); flow.set('L', undefined);
        return null;
    }
    if (msg.takt) { if (L.offen) return null; L.offen = [0, 1]; return [null, null, [0, 1].map(i => ({ geladen: i, filename: datei(i) })), null]; }
    let id, tm; try { ({ id, team: tm } = Buffer.isBuffer(msg.payload) || typeof msg.payload !== 'object' ? JSON.parse(String(msg.payload)) : msg.payload); } catch (e) { }
    return !msg.retain && /^[\w-]{1,64}$/.test(id || '') ? [[{ topic: P + antwortthema(tm), payload: JSON.stringify({ id, ok: false, text: 'Die Halle startet gerade. Nichts ausgeführt, in ein paar Sekunden noch einmal.', werte: {} }), retain: false }], null, null, null] : null;
}
if (msg.geladen !== undefined) return null;
const aus = [], sende = (thema, inhalt, halten) => aus.push({ topic: P + thema, payload: JSON.stringify(inhalt), retain: !!halten });
const nein = text => { const e = new Error(text); e.regel = true; throw e; };
const ampel = m => m.wartet ? 'gelb' : ({ ruesten: 'gelb', bereit: 'gelb', produktion: 'gruen', stoerung: 'rot' })[m.status] || 'aus';
// Eingaben stehen nie wörtlich in einer Antwort: Sie landet im Logbuch, im Spielstand und über logbuch_lesen in der KI anderer Teams.
const ganzzahl = (n, was) => /^\d{1,6}$/.test(String(n)) ? Number(n) : nein(`${was} ist eine ganze Zahl.`);
const finde = n => { const k = ganzzahl(n, 'Die Auftragsnummer'); return S.auftraege.find(a => a.nummer === k) || nein(`Auftrag ${k} gibt es nicht.`); };
const maschinenbild = m => { const a = S.auftraege.find(x => x.nummer === m.auftrag);
    return { nr: m.nr, team: m.nr, status: m.status, ampel: ampel(m), text: m.text, auftrag: m.auftrag || null, material: a ? a.material : '',
        soll: a ? a.soll : 0, ist: a ? a.ist : 0, hoechst: a ? a.hoechst : 0, ungemeldet: m.stueck,
        blase: m.blase ? m.blase.text : '', blase_nr: m.blase ? m.blase.bis : 0,
        ...(S.grad ? { lager: { material: m.ein, fertigteile: m.aus, platz: PLATZ }, wartet: m.wartet, bestellt: S.best.filter(o => o.m === m.nr).map(o => o.art) } : {}) }; };
const zeigeMaschine = m => { sende('zustand/maschine/' + m.nr, maschinenbild(m), true); S.dirty = true; };
const zeigeAuftraege = () => { sende('zustand/auftraege', S.auftraege.map(auftragsbild), true); sende('zustand/rangliste', S.punkte.map((punkte, i) => ({ team: i + 1, punkte, auftraege: S.fertig[i], gewinn: gewinn(i + 1), ...(S.fahrgeld ? { fahrten: S.fahrten[i], fahrtkosten: S.fahreuro[i] } : {}) })), true); S.dirty = true; };
const wetterbild = () => S.sonne ? { an: true, arten: S.wetter.arten, preise: PREIS, bis: S.wetter.bis, abschnitt: WETTER_MS, steht: zuEnde() ? 0 : S.pause ? S.wetter.bis - jetzt : null } : { an: false };     // steht: Rest in der Pause
const zeigeWetter = () => { sende('zustand/wetter', wetterbild(), true); S.dirty = true; };
const zeigeAngebote = () => { sende('zustand/angebote', S.angebote, true); S.dirty = true; };

const zeigeBoden = () => { if (S.boden) { S.boden = false; sende('zustand/boden', { f: S.f.join(''), m: S.m.join(''), kg: S.kg }, true); } };
const zeigeHalle = () => { S.puls = jetzt; sende('zustand/halle', { zeit: jetzt, vorfuehrung: S.demo, pause: S.pause, spiel: S.spiel, tausch: S.tausch, sonne: S.sonne, fahrgeld: S.fahrgeld, vorzug: S.vorzug, uhr: uhrbild() }, true); };   // Lebenszeichen, daran erkennt die App einen alten Stand
const feldname = i => String.fromCharCode(65 + i % 20) + (Math.floor(i / 20) + 1);
// ---- Fahrten kosten (Plan §16 Stufe D): bezahlt wird bei der Ankunft, vom Team und nicht vom Auftrag; voll oder halb leer kostet gleich viel.
const FAHRT = [0, 20, 25], EIL = 3, EIL_REIHE = 2, kostetFahrt = () => S.fahrgeld && S.grad > 1;     // eine Leistung, beide auf einer Fahrt; nach zwei Eilfahrten ist eine normale dran
const fahrpreis = l => FAHRT[Math.min(2, l.length)] * (l.some(o => o.eil) ? EIL : 1);
// Wartende Bestellungen in der Reihenfolge, in der sie drankommen. Was eine Maschine bestellt hat, fährt zusammen; ist etwas davon eilig, ist es die ganze Fahrt.
const folge = () => { const je = new Map(); for (const o of S.best) if (!o.f) je.set(o.m, [...(je.get(o.m) || []), o]);
    const eil = [], normal = [], r = []; for (const l of je.values()) (l.some(o => o.eil) ? eil : normal).push(l);
    for (let n = S.eilfolge; eil.length || normal.length;) { if (eil.length && !(n >= EIL_REIHE && normal.length)) { r.push(...eil.shift()); n++; } else { r.push(...normal.shift()); n = 0; } } return r; };
const fahrzeugbild = () => ({ grad: S.grad, tempo: S.tempo, ladung: LADUNG, zonen: S.zonen.map(feldname),
    fahrzeuge: S.fz.map(v => ({ nr: v.nr, feld: v.ort < 0 ? null : feldname(v.ort), tor: feldname(v.tor), status: v.defekt ? 'defekt' : v.steht ? 'kein Weg' : v.tut, maschine: v.m || null,
        ladung: v.tut === 'hin' && S.best.some(o => o.f === v.nr && o.art === 'bringen') ? 'material' : v.geholt ? 'fertigteile' : '' })),
    ...(kostetFahrt() ? { preise: { einfach: FAHRT[1], beides: FAHRT[2], eil: EIL } } : {}),
    bestellungen: [...S.best.filter(o => o.f), ...folge()].map(o => ({ maschine: o.m, art: o.art, fahrzeug: o.f || null, ...(o.eil ? { eil: true } : {}) })) });     // in der Reihenfolge, in der sie drankommen
const zeigeFahrzeuge = () => { S.fneu = false; S.fzeit = jetzt; sende('zustand/fahrzeuge', fahrzeugbild(), true); };
// Text aufs Bild: ohne Steuer- und Richtungszeichen (Emoji-Verbinder bleiben), höchstens zwei Zeichen übereinander.
// \p{Cs}: halbe Zeichen, die sich nicht als UTF-8 schreiben lassen. Kürzen nur mit kurz(), slice() auf Text schneidet Emojis durch.
const kurz = (t, n) => [...t].slice(0, n).join('');
const saeubern = t => String(t).replace(/(?!\u200D)[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/gu, ' ').replace(/(\p{Mn}{2})\p{Mn}+/gu, '$1').replace(/\s+/g, ' ').trim();

// ---- Boden: Spalten A-T, Zeilen 1-20. Kanten 0-419 waagerecht, 420-839 senkrecht (siehe Plan §3).
const feld = t => { const x = /^([A-T])([1-9]|1\d|20)$/.exec(String(t).trim().toUpperCase()); return x ? [x[1].charCodeAt(0) - 65, Number(x[2]) - 1] : nein(`„${kurz(saeubern(t), 8)}“ ist kein Feld. Felder heißen A1 bis T20.`); };
const strecke = ([a, b], [c, d]) => { if (a !== c && b !== d) nein('Ein Weg geht nur gerade: Nenne jeden Eckpunkt, zum Beispiel E3>E15>K15.');
    const n = Math.max(Math.abs(c - a), Math.abs(d - b)), r = []; for (let i = 0; i <= n; i++) r.push([a + Math.sign(c - a) * i, b + Math.sign(d - b) * i]); return r; };
const felder = bereich => { const r = new Map(); if (typeof bereich !== 'string' || !bereich.trim() || bereich.length > 200) nein('Es fehlt der Bereich: ein Feld (E15), ein Rechteck (E3:H8) oder ein Weg (E3>E15>K15).');
    for (const teil of bereich.split(',')) { let l;
        if (teil.includes('>')) { const p = teil.split('>').map(feld); l = p.slice(1).flatMap((q, i) => strecke(p[i], q)); }
        else if (teil.includes(':')) { const e = teil.split(':'); if (e.length !== 2) nein('Ein Rechteck hat genau zwei Ecken, zum Beispiel E3:H8.'); const [p, q] = e.map(feld); l = [];
            for (let s = Math.min(p[0], q[0]); s <= Math.max(p[0], q[0]); s++) for (let z = Math.min(p[1], q[1]); z <= Math.max(p[1], q[1]); z++) l.push([s, z]); }
        else l = [feld(teil)];
        for (const [s, z] of l) r.set(s + '/' + z, [s, z]); }
    return [...r.values()]; };
const kanten = (fl, nurAussen) => { const z = new Map(); for (const [s, y] of fl) for (const k of [y * 20 + s, (y + 1) * 20 + s, 420 + y * 21 + s, 421 + y * 21 + s]) z.set(k, (z.get(k) || 0) + 1);
    return [...z].filter(([, n]) => !nurAussen || n === 1).map(([k]) => k); };

const BODEN = { faerben (w) {
    const farbe = w.farbe === 'gruen' ? 'grün' : w.farbe === 'weiss' ? 'weiß' : w.farbe, muster = w.muster || 'an';
    if (!Object.hasOwn(FARBEN, farbe)) nein('Diese Farbe gibt es nicht. Möglich: ' + Object.keys(FARBEN).join(', ') + '.');
    if (!Object.hasOwn(MUSTER, muster)) nein('Dieses Muster gibt es nicht. Möglich: ' + Object.keys(MUSTER).join(', ') + '.');
    if (!['alle', 'außen', 'aussen', undefined].includes(w.kanten)) nein('Kanten: alle oder außen.');
    const fl = felder(w.bereich), k = kanten(fl, w.kanten === 'außen' || w.kanten === 'aussen');
    for (const i of k) { S.f[i] = FARBEN[farbe]; S.m[i] = farbe === 'aus' ? 'a' : MUSTER[muster]; }
    S.boden = S.dirty = true;
    return [`${w.bereich.toUpperCase()} ${farbe}${muster === 'an' ? '' : ', ' + muster}`, { felder: fl.length, kanten: k.length }];
} };
const GEWICHT = { setzen (w) {
    const [s, z] = feld(w.feld), kg = w.kg, name = String.fromCharCode(65 + s) + (z + 1);
    if (typeof kg !== 'number' || !(kg >= 0 && kg <= 1000)) nein('Das Gewicht ist eine Zahl von 0 bis 1000 kg.');
    if (kg === 0) delete S.kg[name]; else S.kg[name] = kg;
    S.boden = S.dirty = true; return [`${name} trägt ${kg} kg`, { feld: name, kg }];
} };
const MASCHINE = {
    ruesten (m, w) {
        if (!['frei', 'bereit'].includes(m.status)) nein(`Maschine ${m.nr} ist nicht frei (${m.text}).`);
        const a = finde(w.auftrag); if (a.status === 'erledigt') nein(`Auftrag ${a.nummer} ist schon erledigt.`);
        if (a.maschine && a.maschine !== m.nr) nein(unterbrochen(a) ? `Auftrag ${a.nummer} ist an Maschine ${a.maschine} angefangen und bleibt dort. Nur die Leitung kann ihn freigeben.` : `Auftrag ${a.nummer} läuft schon auf Maschine ${a.maschine}.`);
        const alt = S.auftraege.find(x => x.nummer === m.auftrag), bleibt = alt && alt !== a && alt.ist > 0;
        const dann = S.auftraege.filter(x => x !== a && x.maschine === m.nr && (x !== alt || bleibt)).length + 1;
        if (dann > MINI_MAX) nein(`An Maschine ${m.nr} liegen schon ${dann - 1} angefangene Aufträge. Zuerst einen davon fertigstellen.`);
        if (alt && alt !== a && !bleibt) loslassen(alt);     // ohne gemeldete Menge ist er wieder für alle da
        const sek = ruestSek(a); a.maschine = m.nr; a.status = 'in Arbeit'; koste(a, sek * RUEST_EURO);
        Object.assign(m, { status: 'ruesten', text: `rüstet für ${a.material}`, auftrag: a.nummer, stueck: 0, bis: jetzt + sek * 1000 });
        zeigeAuftraege(); return [`Maschine ${m.nr} rüstet für Auftrag ${a.nummer}`, { fertig_in_sekunden: sek, ...(sek * 1000 + (a.soll - a.ist) * 500 > rundenrest() ? { achtung: `Dieser Auftrag wird bis zum Ende der Runde nicht mehr fertig, sie dauert noch ${Math.round(rundenrest() / 1000)} Sekunden.` } : {}), ...(S.spiel === 'gewinn' ? { kosten_euro: sek * RUEST_EURO } : {}), ...(bleibt ? { unterbrochen: `Auftrag ${alt.nummer} bleibt angefangen an Maschine ${m.nr}: ${alt.ist} von ${alt.soll}` } : {}) }];
    },
    starten (m) {
        if (m.status !== 'bereit') nein(m.status === 'ruesten' ? `Maschine ${m.nr} rüstet noch ${Math.ceil((m.bis - jetzt) / 1000)} Sekunden.` : m.status === 'frei' ? `Maschine ${m.nr} hat keinen Auftrag. Zuerst rüsten.`
            : m.status === 'fertig' ? `Zuerst die ${m.stueck} gefertigten Stück melden.` : `Maschine ${m.nr} kann nicht starten (${m.text}).`);
        const a = finde(m.auftrag); m.lauf = Math.min(a.hoechst, a.soll - a.ist);
        Object.assign(m, { status: 'produktion', text: `fertigt ${m.lauf} Stück`, stueck: 0, start: jetzt, strom: preisJetzt() });
        const reicht = Math.min(m.ein, PLATZ - m.aus);
        return [`Maschine ${m.nr} fertigt ${m.lauf} Stück`, { menge: m.lauf, fertig_in_sekunden: m.lauf / 2, ...(S.sonne ? { wetter: S.wetter.arten[0], strompreis_euro_je_kwh: m.strom, strom_euro: strom(a, m.lauf, m.strom) } : {}),
            ...(S.grad && reicht < m.lauf ? { achtung: `Die Lager reichen für ${reicht} von ${m.lauf} Stück, danach wartet die Maschine auf ein Fahrzeug.` } : {}) }];
    },
    anhalten (m) {   // der Rest des Vorgangs entfällt; bezahlt wird, was fertig ist
        if (!S.vorzug) nein('Anhalten geht nur, wenn die Leitung „Vorziehen und Eilaufträge“ eingeschaltet hat. Warten, bis der Vorgang fertig ist.');
        if (m.status !== 'produktion') nein(m.status === 'stoerung' ? `Maschine ${m.nr} ist gestört. Zuerst die Störung beheben.` : m.status === 'ruesten' ? `Maschine ${m.nr} rüstet. Rüsten lässt sich nicht anhalten.` : `Maschine ${m.nr} fertigt gerade nicht (${m.text}).`);
        const a = finde(m.auftrag), n = m.stueck, e = n * STUECK_EURO + strom(a, n, m.strom || 0); koste(a, e);
        Object.assign(m, { lauf: n, wartet: '', ...(n ? { status: 'fertig', text: `angehalten, ${n} Stück fertig, bitte melden` } : { status: 'bereit', text: 'angehalten, gerüstet' }) }); zeigeAuftraege();
        return [`Maschine ${m.nr} angehalten, ${n} Stück fertig`, { auftrag: a.nummer, gefertigt: n, vorgang_kostet_euro: e, naechster_schritt: n ? `Die ${n} Stück melden. Danach umrüsten oder ohne neues Rüsten weiterfertigen.` : 'Umrüsten oder ohne neues Rüsten wieder starten.' }];
    },
    beheben (m) {
        if (m.status !== 'stoerung') nein(`Maschine ${m.nr} hat keine Störung.`);
        const v = m.vor; Object.assign(m, { status: v.status, text: v.text, bis: jetzt + v.rest, start: jetzt - v.lief }); delete m.vor;
        return [`Störung an Maschine ${m.nr} behoben`, {}];
    },
    bringen: m => bestelle(m, ['bringen']), abholen: m => bestelle(m, ['abholen']),
    eilfahrt (m, w) {   // kommt vor den normalen dran; holt auch eine wartende eigene Bestellung nach vorn
        if (!['bringen', 'abholen', 'beides'].includes(w.was)) nein('Eilfahrt: bringen, abholen oder beides.');
        return bestelle(m, w.was === 'beides' ? ['bringen', 'abholen'] : [w.was], true);
    },
    sagen (m, w) {   // Sprechblase, klappt nach BLASE_MS von selbst zu; ein neuer Text ersetzt den alten
        if (typeof w.text !== 'string') nein('Es fehlt der Text.');
        const text = saeubern(w.text), n = [...text].length;
        if (n > 80) nein(`Eine Sprechblase fasst 80 Zeichen, das sind ${n}.`);
        if (!text) { delete m.blase; return [`Maschine ${m.nr}: Sprechblase zugeklappt`, {}]; }
        m.blase = { text, bis: jetzt + BLASE_MS }; return [`Maschine ${m.nr} sagt: ${text}`, { sichtbar_sekunden: BLASE_MS / 1000 }];
    },
    melden (m, w) {
        const a = finde(w.auftrag), n = w.menge; if (m.auftrag !== a.nummer) nein(`Auftrag ${a.nummer} läuft nicht auf Maschine ${m.nr}.`);
        if (!Number.isInteger(n) || n < 1) nein('Die Menge ist eine ganze Zahl ab 1.');
        if (n > a.hoechst) nein(`Höchstmenge je Vorgang ist ${a.hoechst}, gemeldet wurden ${n}. In mehreren Vorgängen fertigen.`);
        if (m.status !== 'fertig') nein(`Maschine ${m.nr} ist noch nicht fertig (${m.text}).`);
        if (n > m.stueck) nein(`Gefertigt sind nur ${m.stueck} Stück, gemeldet wurden ${n}.`);
        a.ist += n; m.stueck -= n; S.punkte[m.nr - 1] += n;
        const fertig = a.ist >= a.soll;
        if (fertig) { if (a.frist && jetzt <= a.frist) a.plus = a.aufschlag; a.frist = 0; buche(a); S.umsatz[m.nr - 1] += erloes(a); a.status = 'erledigt'; S.fertig[m.nr - 1]++; Object.assign(m, { status: 'frei', text: `Auftrag ${a.nummer} erledigt`, auftrag: 0, stueck: 0 }); }
        else if (m.stueck) m.text = `noch ${m.stueck} Stück melden`; else Object.assign(m, { status: 'bereit', text: 'gerüstet, nächster Vorgang möglich' });
        zeigeAuftraege(); return [`${n} Stück gemeldet, Auftrag ${a.nummer}: ${a.ist} von ${a.soll}`, { ist: a.ist, soll: a.soll, rest: a.soll - a.ist, ...(fertig && S.spiel === 'gewinn' ? { umsatz_euro: erloes(a), ...(a.plus ? { davon_aufschlag_euro: a.plus } : {}), kosten_euro: a.kosten || 0, gewinn_des_teams_euro: gewinn(m.nr) } : {}) }];
    }
};
// ---- Tauschen: Ein Team bietet an, das andere nimmt an. Menge und Kosten wandern mit, den Umsatz bekommt, wer fertigstellt.
const haelt = (n, t) => { const a = finde(n), m = S.masch[t - 1]; if (a.status !== 'in Arbeit' || a.maschine !== t) nein(`Auftrag ${a.nummer} gehört nicht Team ${t}.`);
    if (!a.ist) nein(`Auftrag ${a.nummer} hat noch keine gemeldete Menge. Tauschen geht nur mit angefangenen Aufträgen.`);
    if (m.auftrag === a.nummer && (m.status !== 'bereit' || m.stueck)) nein(`Maschine ${t} arbeitet gerade an Auftrag ${a.nummer}. Erst fertig werden lassen und die Menge melden.`);
    return a; };
const platzBei = (t, weg) => { if (S.auftraege.filter(a => a.status === 'in Arbeit' && a.maschine === t && a !== weg).length >= MINI_MAX) nein(`Bei Team ${t} liegen schon ${MINI_MAX} angefangene Aufträge.`); };
const angebot = n => { const k = ganzzahl(n, 'Die Angebotsnummer'); return S.angebote.find(o => o.nr === k) || nein(`Angebot ${k} gibt es nicht mehr. Angebote gelten zwei Minuten.`); };
const TAUSCH = {
    anbieten (w, t) {
        const an = w.an; if (!Number.isInteger(an) || an < 1 || an > 6) nein('Es fehlt das Team, dem der Auftrag angeboten wird.'); if (an === t) nein('Das ist das eigene Team.');
        const a = haelt(w.auftrag, t), g = w.gegen === undefined ? null : haelt(w.gegen, an); platzBei(an, g);
        if (S.angebote.some(o => o.auftrag === a.nummer)) nein(`Auftrag ${a.nummer} ist schon angeboten. Das alte Angebot zuerst zurückziehen.`);
        if (S.angebote.filter(o => o.von === t).length >= ANGEBOTE_MAX) nein(`Höchstens ${ANGEBOTE_MAX} Angebote zugleich.`);
        const o = { nr: ++S.angebot, von: t, an, auftrag: a.nummer, gegen: g ? g.nummer : null, bis: jetzt + ANGEBOT_MS }; S.angebote.push(o); zeigeAngebote();
        return [`Angebot ${o.nr}: Team ${t} bietet Team ${an} Auftrag ${a.nummer} an${g ? ` gegen Auftrag ${g.nummer}` : ''}`, { angebot: o.nr, gilt_sekunden: ANGEBOT_MS / 1000 }];
    },
    annehmen (w, t) {
        const o = angebot(w.angebot); if (o.an !== t) nein(`Angebot ${o.nr} richtet sich an Team ${o.an}.`);
        const a = haelt(o.auftrag, o.von), g = o.gegen ? haelt(o.gegen, t) : null; platzBei(t, g);
        for (const [x, nach] of [[a, t], [g, o.von]]) if (x) { const m = S.masch[x.maschine - 1];
            if (m.auftrag === x.nummer) { Object.assign(m, { status: 'frei', text: 'bereit für einen Auftrag', auftrag: 0, stueck: 0 }); zeigeMaschine(m); } x.maschine = nach; }
        S.angebote = S.angebote.filter(x => ![x.auftrag, x.gegen].some(n => n && (n === a.nummer || (g && n === g.nummer)))); zeigeAngebote(); zeigeAuftraege();
        return [`Angebot ${o.nr} angenommen: Auftrag ${a.nummer} gehört jetzt Team ${t}${g ? `, Auftrag ${g.nummer} Team ${o.von}` : ''}`, { auftrag: a.nummer, gemeldet: a.ist, soll: a.soll, uebernommene_kosten_euro: a.kosten || 0, ...(g ? { abgegeben: g.nummer } : {}), naechster_schritt: 'Zum Weiterfertigen die eigene Maschine dafür rüsten.' }];
    },
    ablehnen (w, t) {
        const o = angebot(w.angebot); if (![o.von, o.an].includes(t)) nein(`Angebot ${o.nr} betrifft Team ${o.von} und Team ${o.an}.`);
        S.angebote = S.angebote.filter(x => x !== o); zeigeAngebote(); return [`Angebot ${o.nr} ${o.von === t ? 'zurückgezogen' : 'abgelehnt'}`, {}];
    }
};
// ---- Fahrzeuge. Teams bestellen eine Leistung; welches Fahrzeug wann welchen Weg fährt, entscheidet nur dieser Leitstand.
// Fährt schon eines zu dieser Maschine, nimmt es die zweite Bestellung mit: Fertigteile immer, Material nur, solange es noch lädt.
const nimmtMit = o => S.fz.find(x => x.m === o.m && !x.defekt && (x.tut === 'laden' || o.art === 'abholen'));
const bestelle = (m, arten, eil = false) => {
    if (!S.grad) nein('Zurzeit fahren keine Fahrzeuge. Material und Platz sind immer genug da.');
    if (S.grad === 1) nein('Die Fahrzeuge fahren zurzeit von selbst, Bestellen ist nicht nötig.');
    if (eil && !S.fahrgeld) nein('Eilfahrten gibt es nur, wenn die Leitung „Fahrten kosten“ eingeschaltet hat. Bestell normal.');
    const davor = o => folge().indexOf(o), meine = art => S.best.find(o => o.m === m.nr && o.art === art);
    for (const art of arten) { const da = meine(art);     // erst alles prüfen, dann bestellen
        if (da && (!eil || da.f || da.eil)) nein(`„${WAS[art]}“ ist für Maschine ${m.nr} schon ${da.eil ? 'als Eilfahrt ' : ''}bestellt: ${da.f ? `Fahrzeug ${da.f} ist unterwegs` : `noch ${davor(da)} Bestellungen davor`}. Warten genügt.`);
        if (eil) { const v = nimmtMit({ m: m.nr, art }); if (v) nein(`Fahrzeug ${v.nr} ist schon für Maschine ${m.nr} unterwegs und nimmt „${WAS[art]}“ mit, wenn du normal bestellst. Eine Eilfahrt wäre nur teurer.`); }
        if (art === 'bringen' && m.ein >= PLATZ) nein(`Das Materiallager von Maschine ${m.nr} ist voll.`);
        if (art === 'abholen' && !m.aus) nein(`Bei Maschine ${m.nr} liegen keine Fertigteile.`); }
    const l = arten.map(art => { let o = meine(art); if (!o) S.best.push(o = { m: m.nr, art, f: 0 }); if (eil) o.eil = true; return o; }); zeigeFahrzeuge();
    return [`Maschine ${m.nr}: ${eil ? 'Eilfahrt, ' : ''}${arten.map(a => WAS[a]).join(' und ')} bestellt`, { bestellungen_davor: Math.max(0, davor(l[0])), ladung_hoechstens: LADUNG, ...(kostetFahrt() ? kostenDazu(m, l[0]) : {}) }];
};
// Was die Fahrt nach dem Stand von jetzt kostet, und ob noch etwas mitfahren könnte.
const kostenDazu = (m, o) => { const v = nimmtMit(o), l = S.best.filter(x => x === o || (v ? x.f === v.nr : x.m === o.m && !x.f)), da = art => S.best.some(x => x.m === m.nr && x.art === art), mehr = fahrpreis([...l, {}]) - fahrpreis(l);
    const tipp = !da('abholen') && m.aus ? [WAS.abholen, m.aus] : !da('bringen') && m.ein < PLATZ && !(v && v.tut !== 'laden') ? [WAS.bringen, PLATZ - m.ein] : null;
    return { fahrt_kostet_bei_ankunft_euro: fahrpreis(l), ...(l.length < 2 && tipp ? { tipp: `„${tipp[0]}“ auf derselben Fahrt kostet nur ${mehr} € mehr, jetzt für ${Math.min(LADUNG, tipp[1])} Stück.` } : {}) }; };
const nachbarn = i => [i % 20 ? i - 1 : -1, i % 20 < 19 ? i + 1 : -1, i - 20, i < 380 ? i + 20 : -1].filter(x => x >= 0);
// Entfernung jedes Feldes zum nächsten Ziel. Defekte Fahrzeuge und Gefahrenzonen sperren; ab 1000: in einer Zone, von dort geht es nur hinaus.
const karte = ziele => { const d = Array(400).fill(Infinity), zu = new Set(S.zonen), fest = new Set(S.fz.filter(v => v.defekt).map(v => v.ort));
    let q = ziele.filter(i => !zu.has(i) && !fest.has(i)); q.forEach(i => { d[i] = 0; });
    for (let k = 0; k < q.length; k++) for (const n of nachbarn(q[k])) if (d[n] === Infinity && !zu.has(n) && !fest.has(n)) { d[n] = d[q[k]] + 1; q.push(n); }
    for (let k = 0; k < q.length; k++) for (const n of nachbarn(q[k])) if (d[n] === Infinity && zu.has(n) && !fest.has(n)) { d[n] = Math.max(1000, d[q[k]] + 1); q.push(n); }
    return d; };
const erreichbar = m => { const d = karte([HALT[m - 1]]); return TORE.some(t => d[t] < 1000); };
const ausfallen = (v, bis) => { v.defekt = bis; for (const o of S.best) if (o.f === v.nr) o.f = 0; v.m = 0; v.steht = false; v.tut = v.ort < 0 ? 'depot' : 'zurueck'; };   // Bestellungen gehen zurück in die Reihe
const schlag = t => {   // ein gemeinsamer Takt: jedes Fahrzeug geht höchstens ein Feld weiter
    if (S.grad === 1) for (const m of S.masch) for (const art of ['bringen', 'abholen'])
        if ((art === 'bringen' ? m.ein <= PLATZ - LADUNG : m.aus >= LADUNG) && !S.best.some(o => o.m === m.nr && o.art === art)) S.best.push({ m: m.nr, art, f: 0 });
    if (S.grad === 3) { if (!S.ausfall) S.ausfall = t + 90000 + Math.random() * 60000;
        else if (t >= S.ausfall) { S.ausfall = 0; const l = S.fz.filter(v => v.ort >= 0 && !v.defekt && v.tut !== 'dock'); if (l.length && !S.fz.some(v => v.defekt)) ausfallen(l[Math.floor(Math.random() * l.length)], t + 20000); } }
    for (const v of S.fz) {
        if (v.defekt > 1 && t >= v.defekt) v.defekt = 0;     // 1: bis die Leitung es wieder einschaltet
        if (v.defekt) continue;
        if (v.tut === 'zurueck' && TORE.includes(v.ort)) Object.assign(v, { tor: v.ort, ort: -1, tut: 'depot', geholt: false, bis: t });
        if (v.tut === 'dock' && t >= v.bis) { const m = S.masch[v.m - 1];
            const l = S.best.filter(o => o.f === v.nr); if (kostetFahrt() && l.length) { const e = fahrpreis(l); S.konto[m.nr - 1] += e; S.fahreuro[m.nr - 1] += e; S.fahrten[m.nr - 1]++; zeigeAuftraege(); }
            for (const o of l) { if (o.art === 'bringen') m.ein = Math.min(PLATZ, m.ein + LADUNG); else { m.aus = Math.max(0, m.aus - LADUNG); v.geholt = true; } }
            S.best = S.best.filter(o => o.f !== v.nr); Object.assign(v, { tut: 'zurueck', m: 0 }); zeigeMaschine(m); S.sichern = true; }
    }
    for (const o of S.best) if (!o.f) { const v = nimmtMit(o); if (v) { o.f = v.nr; if (o.art === 'bringen') v.bis = Math.max(v.bis, t + LADE_MS); } }
    for (const o of folge()) { if (o.f) continue; const v = S.fz.find(x => x.tut === 'depot' && !x.defekt); if (!v) break;
        if (!erreichbar(o.m)) continue;
        o.f = v.nr; for (const x of S.best) if (x.m === o.m && !x.f) x.f = v.nr;     // beides auf einer Fahrt
        S.eilfolge = S.best.some(x => x.f === v.nr && x.eil) ? S.eilfolge + 1 : 0;
        Object.assign(v, { m: o.m, tut: 'laden', bis: t + (S.best.some(x => x.f === v.nr && x.art === 'bringen') ? LADE_MS : 0) }); }
    for (const v of S.fz) if (v.tut === 'laden' && !v.defekt && t >= v.bis) { const d = karte([HALT[v.m - 1]]), frei = TORE.filter(i => d[i] < 1000 && !S.fz.some(x => x.ort === i)).sort((a, b) => d[a] - d[b]);
        if (frei.length) { Object.assign(v, { ort: frei[0], tor: frei[0], tut: 'hin', seit: t }); } }
    // Vorrang hat, wer am längsten unterwegs ist. Wer im Weg steht, muss zuerst ausweichen (PIBT): kein Zusammenstoß, kein Platztausch, kein Verklemmen.
    const auf = S.fz.filter(v => v.ort >= 0), faehrt = auf.filter(v => !v.defekt && v.tut !== 'dock').sort((a, b) => a.seit - b.seit || a.nr - b.nr), zu = new Set(S.zonen), nach = new Map(), D = new Map();
    for (const v of auf) if (!faehrt.includes(v)) nach.set(v, v.ort);
    for (const v of faehrt) { D.set(v, karte(v.tut === 'hin' ? [HALT[v.m - 1]] : TORE)); v.steht = D.get(v)[v.ort] === Infinity; }
    const zug = (v, fuer) => { const d = D.get(v), besetzt = i => auf.some(x => x !== v && x.ort === i);
        const wahl = [v.ort, ...nachbarn(v.ort)].filter(i => i === v.ort || !zu.has(i) || zu.has(v.ort)).sort((a, b) => (d[a] === d[b] ? 0 : d[a] - d[b]) || besetzt(a) - besetzt(b));
        for (const i of wahl) {
            if ([...nach].some(([x, n]) => x !== v && n === i) || (fuer && fuer.ort === i) || [...nach].some(([x, n]) => x !== v && x.ort === i && n === v.ort)) continue;
            nach.set(v, i); const x = auf.find(y => y !== v && y.ort === i); if (x && !nach.has(x) && !zug(x, v)) continue;
            return true; }
        nach.set(v, v.ort); return false; };
    for (const v of faehrt) if (!nach.has(v)) zug(v);
    for (const v of faehrt) { v.ort = nach.get(v); if (v.tut === 'hin' && v.ort === HALT[v.m - 1]) { Object.assign(v, { tut: 'dock', bis: t + LADE_MS }); } }
    S.fneu = S.dirty = true;
};
// ---- Leitung
const zufall = l => l[Math.floor(Math.random() * l.length)], OFFEN_MAX = 12;   // so viele unerledigte Aufträge zugleich
const TEILE = ['Gehäuse G1', 'Welle W20', 'Flansch F8', 'Deckel D4', 'Lager L6', 'Zahnrad Z32', 'Platte P2', 'Buchse B10', 'Kolben K5', 'Ventil V12', 'Hebel H3', 'Ritzel R16', 'Träger T9', 'Rolle R40', 'Nabe N7', 'Spindel S25'];
const wuerfle = n => { const teile = [...TEILE];
    return Array.from({ length: n }, () => { const hoechst = zufall([20, 25, 30, 40, 50]);   // immer mindestens zwei Vorgänge, der letzte oft kleiner
        return auftrag(S.naechste++, teile.splice(Math.floor(Math.random() * teile.length), 1)[0], hoechst * zufall([2, 3, 4]) - zufall([0, 0, 5, 10]), hoechst, zufall(['', '', '', 'eilt', 'Kunde wartet'])); }); };
const zeigeAlles = () => { S.frisch = false; S.boden = true; S.masch.forEach(zeigeMaschine); zeigeAuftraege(); zeigeAngebote(); zeigeWetter(); zeigeFahrzeuge(); };
const leeren = () => { const { log, gesehen, reihe, demo, pause, naechste, nr, grad, tempo, zonen, fz, spiel, tausch, angebot, sonne, fahrgeld, vorzug } = S;
    S = Object.assign(neu(), { log, gesehen, reihe, demo, pause, naechste, nr, grad, tempo, zonen, spiel, tausch, angebot, sonne, fahrgeld, vorzug, wetter: sonne ? neuesWetter() : null, fz: flotte(fz.length), start: 0 }); flow.set('S', S); };
// Die Zeit des Wetters steht in der Pause und nach einem Neustart: Dann rückt das Ende des Abschnitts mit.
const laufeWetter = () => { const w = S.wetter, lange = jetzt - w.tick; w.tick = jetzt; if (S.uhr) return;     // dann wechselt es mit dem Takt
    if (S.pause || lange > 3000) { w.bis += lange; if (!S.pause) zeigeWetter(); return; }
    if (jetzt >= w.bis) { wechsle(w); S.sichern = true; zeigeWetter(); zeigeAuftraege(); } };
const dazu = l => { S.auftraege.push(...l); while (S.auftraege.length > 40) S.auftraege.splice(S.auftraege.findIndex(a => a.status === 'erledigt'), 1); zeigeAuftraege(); };
const notiere = text => { const z = { zeit: jetzt, team: 0, aktion: 'halle', ok: true, kommando: text, vorfuehrung: false }; S.log.unshift(z); S.log.length = Math.min(S.log.length, 200); S.dirty = S.sichern = true; sende('ereignis/logbuch', z); };
// Eilaufträge: höchstens einer liegt mit laufender Frist offen. Ein neuer räumt abgelaufene weg, die niemand angefangen hat.
const liegtEilig = () => S.auftraege.find(a => a.status === 'offen' && a.frist);
const wirfEin = () => { const weg = a => a.verpasst && a.status === 'offen' && !a.ist; if (S.auftraege.filter(a => a.status !== 'erledigt' && !weg(a)).length >= OFFEN_MAX) return null;
    S.auftraege = S.auftraege.filter(a => !weg(a)); const [a] = wuerfle(1); a.hinweis = ''; a.frist = jetzt + Math.min(rundenrest(), EIL_GRUND_MS + 2000 * Math.round(ruestSek(a) + a.soll / 2)); a.aufschlag = Math.round(grundpreis(a) * EIL_PLUS);
    S.eilab = jetzt + 150000 + Math.random() * 60000; dazu([a]); return a; };
const eiltext = a => `Eilauftrag ${a.nummer}: ${a.soll} × ${a.material}, ${a.aufschlag} € Aufschlag`;
// In der Pause und nach einem Neustart rücken alle Fristen mit. Von selbst kommt ein Eilauftrag nur, solange Teams spielen.
const laufeEil = () => { const lange = jetzt - S.eiltick, l = S.auftraege.filter(a => a.frist); S.eiltick = jetzt;
    if (S.pause || lange > 3000) { for (const a of l) a.frist += lange; if (S.eilab) S.eilab += lange; if (!S.pause && l.length) zeigeAuftraege(); return; }
    for (const a of l) if (jetzt > a.frist) { a.frist = 0; a.verpasst = true; notiere(`Auftrag ${a.nummer}: Frist abgelaufen, normaler Umsatz`); zeigeAuftraege(); }
    if (S.uhr || jetzt - S.aktiv >= AKTIV_MS) return;     // mit Uhr kommt er in jedem zweiten Takt
    if (!S.eilab) S.eilab = jetzt + 60000 + Math.random() * 30000;
    if (jetzt >= S.eilab && !liegtEilig()) { const a = wirfEin(); if (a) notiere(eiltext(a)); else S.eilab = jetzt + 30000; } };
const laufeUhr = () => { const u = S.uhr, lange = jetzt - u.tick; u.tick = jetzt; if (S.pause || lange > 3000) { u.bis += lange; if (S.sonne) S.wetter.bis = u.bis; if (!S.pause) { zeigeHalle(); if (S.sonne) zeigeWetter(); } return; }
    if (jetzt < u.bis) return;
    if (u.nr >= u.takte) { u.aus = true; for (const a of S.auftraege) if (a.frist) { a.frist = 0; a.verpasst = true; } if (S.angebote.length) { S.angebote = []; zeigeAngebote(); }
        notiere('Die Runde ist zu Ende'); zeigeAuftraege(); if (S.sonne) zeigeWetter(); zeigeHalle(); return; }
    u.nr++; u.bis += WETTER_MS; if (S.sonne) { wechsle(S.wetter); S.wetter.bis = u.bis; S.wetter.tick = jetzt; zeigeWetter(); }
    const l = S.auftraege.filter(a => a.status !== 'erledigt'), rest = u.takte - u.nr, neue = Math.min(u.offen - l.filter(a => a.status === 'offen').length, OFFEN_MAX - 1 - l.length);     // einer bleibt für den Eilauftrag frei
    if (rest >= 1 && neue > 0) { const n = wuerfle(neue); dazu(n); notiere(`Neue Aufträge: ${n.map(a => a.nummer).join(', ')}`); }
    if (S.vorzug && u.nr % 2 === 0 && rest >= 2 && !liegtEilig()) { const a = wirfEin(); if (a) notiere(eiltext(a)); }
    if (rest === 1) notiere('Noch zwei Takte bis zum Ende der Runde'); if (!rest) notiere('Letzter Takt'); S.sichern = true; zeigeAuftraege(); zeigeHalle(); };
const LEITUNG = {
    eilauftrag () {
        if (zuEnde()) nein('Die Runde ist zu Ende. Zuerst eine neue Runde würfeln.');
        if (!S.vorzug) nein('Eilaufträge gibt es nur, wenn „Vorziehen und Eilaufträge“ eingeschaltet ist.');
        const da = liegtEilig(); if (da) nein(`Eilauftrag ${da.nummer} liegt noch offen. Höchstens einer zugleich.`);
        const a = wirfEin() || nein(`Höchstens ${OFFEN_MAX} unerledigte Aufträge zugleich.`); return [eiltext(a), { auftrag: a.nummer }];
    },
    wuerfeln (w) {   // dazu: weitere Aufträge in die laufende Runde; sonst neue Runde mit leerer Halle
        if (!Number.isInteger(w.anzahl) || w.anzahl < 1 || w.anzahl > OFFEN_MAX) nein(`Die Anzahl ist eine ganze Zahl von 1 bis ${OFFEN_MAX}.`);
        const takte = w.takte ?? 0; if (!TAKTE.includes(takte)) nein('Eine Runde hat 10, 20 oder 30 Takte oder 0 für ohne Uhr.'); if (w.dazu && zuEnde()) nein('Die Runde ist zu Ende. Zuerst eine neue Runde würfeln.');
        if (w.dazu) { const offen = S.auftraege.filter(a => a.status !== 'erledigt').length;
            if (offen + w.anzahl > OFFEN_MAX) nein(`Höchstens ${OFFEN_MAX} unerledigte Aufträge zugleich, jetzt sind es ${offen}.`);
            const n = wuerfle(w.anzahl); dazu(n);
            return [`Neue Aufträge: ${n.map(a => a.nummer).join(', ')}`, { auftraege: n.map(a => a.nummer) }]; }
        leeren(); S.demo = false; if (takte) { S.uhr = { takte, nr: 1, bis: jetzt + WETTER_MS, tick: jetzt, aus: false, offen: Math.min(OFFEN_ZIEL, w.anzahl) }; if (S.sonne) S.wetter.bis = S.uhr.bis; } S.auftraege = wuerfle(w.anzahl); zeigeAlles(); zeigeHalle();
        return [`Neue Runde mit ${w.anzahl} ${w.anzahl === 1 ? 'Auftrag' : 'Aufträgen'}${takte ? `, ${takte} Takte` : ''}`, { auftraege: S.auftraege.map(a => a.nummer) }];
    },
    pause (w) {
        if (typeof w.an !== 'boolean') nein('Pause: an ist true oder false.');
        if (S.sonne && w.an !== S.pause) laufeWetter(); if (S.vorzug && w.an !== S.pause) laufeEil(); if (S.uhr && !S.uhr.aus && w.an !== S.pause) laufeUhr(); S.pause = w.an; if (S.vorzug) zeigeAuftraege(); S.dirty = true; zeigeHalle(); if (S.sonne) zeigeWetter(); return [w.an ? 'Pause: Die Halle nimmt keine Befehle an' : 'Es geht weiter', {}];
    },
    freigeben (w) {   // hilft einem Team, das feststeckt; Ungemeldetes verfällt
        const m = S.masch[w.maschine - 1] || nein('Maschinen heißen 1 bis 6.'), a = S.auftraege.find(x => x.nummer === m.auftrag); if (a) { if ((m.vor ? m.vor.status : m.status) === 'produktion') koste(a, m.stueck * STUECK_EURO + strom(a, m.stueck, m.strom || 0)); loslassen(a); }
        delete m.vor; Object.assign(m, { status: 'frei', text: 'bereit für einen Auftrag', auftrag: 0, stueck: 0, lauf: 0, wartet: '' }); zeigeMaschine(m); zeigeAuftraege();
        return [`Maschine ${m.nr} freigegeben${a ? `, Auftrag ${a.nummer} wieder offen` : ''}`, {}];
    },
    auftrag_freigeben (w) {   // ein unterbrochener Auftrag geht zurück an alle, die gemeldete Menge bleibt
        const a = finde(w.auftrag); if (!unterbrochen(a)) nein(a.status === 'in Arbeit' ? `Auftrag ${a.nummer} liegt gerade auf Maschine ${a.maschine}. Dafür die Maschine freigeben.` : `Auftrag ${a.nummer} ist nicht angefangen an einer Maschine.`);
        loslassen(a); zeigeAuftraege(); return [`Auftrag ${a.nummer} wieder offen, ${a.ist} von ${a.soll} gemeldet`, {}];
    },
    spiel (w) {   // Rangliste nach Stück oder Gewinn; Tauschen sowie Strom und Sonne setzen den Gewinn voraus
        if (!['stueck', 'gewinn'].includes(w.rangliste) || typeof w.tausch !== 'boolean') nein('Rangliste: stueck oder gewinn, tausch: true oder false.');
        if (w.tausch && w.rangliste !== 'gewinn') nein('Tauschen geht nur, wenn die Rangliste nach Gewinn zählt.');
        const sonne = w.sonne ?? false; if (typeof sonne !== 'boolean') nein('Strom und Sonne: true oder false.');
        if (sonne && w.rangliste !== 'gewinn') nein('Strom und Sonne geht nur, wenn die Rangliste nach Gewinn zählt.');
        const fahrgeld = w.fahrgeld ?? false; if (typeof fahrgeld !== 'boolean') nein('Fahrten kosten: true oder false.');
        if (fahrgeld && w.rangliste !== 'gewinn') nein('Fahrten kosten nur, wenn die Rangliste nach Gewinn zählt.');
        const vorzug = w.vorzug ?? false; if (typeof vorzug !== 'boolean') nein('Vorziehen und Eilaufträge: true oder false.');
        if (vorzug && w.rangliste !== 'gewinn') nein('Vorziehen und Eilaufträge geht nur, wenn die Rangliste nach Gewinn zählt.');
        if (!fahrgeld) for (const o of S.best) delete o.eil;
        if (vorzug !== S.vorzug) { S.eilab = 0; S.eiltick = jetzt; if (!vorzug) for (const a of S.auftraege) { delete a.frist; delete a.aufschlag; delete a.verpasst; } }
        Object.assign(S, { fahrgeld, vorzug, spiel: w.rangliste, tausch: w.tausch, angebote: w.tausch ? S.angebote : [], sonne, wetter: sonne ? S.wetter || neuesWetter() : null }); zeigeAuftraege(); zeigeAngebote(); zeigeWetter(); zeigeFahrzeuge(); zeigeHalle();
        return [`Rangliste nach ${S.spiel === 'gewinn' ? 'Gewinn' : 'Stück'}, Tauschen ${S.tausch ? 'an' : 'aus'}, Strom und Sonne ${S.sonne ? 'an' : 'aus'}, Fahrten ${S.fahrgeld ? 'kosten Geld' : 'kostenlos'}${S.fahrgeld && S.grad < 2 ? ' (wirkt, sobald Fahrzeuge auf Bestellung fahren)' : ''}, Vorziehen und Eilaufträge ${S.vorzug ? 'an' : 'aus'}`, {}];
    },
    boden_leeren () { S.f.fill('0'); S.m.fill('a'); S.kg = {}; S.boden = S.dirty = true; return ['Boden und Gewichte geleert', {}]; },
    stoerung (w) {   // Maschine 0: eine, die gerade arbeitet
        const m = w.maschine === 0 ? zufall(S.masch.filter(x => ['ruesten', 'produktion'].includes(x.status))) || nein('Gerade arbeitet keine Maschine.') : S.masch[w.maschine - 1] || nein('Maschinen heißen 1 bis 6.'); if (m.status === 'stoerung') nein(`Maschine ${m.nr} ist schon gestört.`);
        m.wartet = ''; m.vor = { status: m.status, text: m.text, rest: (m.bis || jetzt) - jetzt, lief: jetzt - (m.start || jetzt) };
        Object.assign(m, { status: 'stoerung', text: kurz(saeubern(w.text || ''), 60) || zufall(['Werkzeugbruch', 'Kühlmittel leer', 'Schutztür offen', 'Sensor verschmutzt', 'Material klemmt']) }); zeigeMaschine(m); return [`Störung an Maschine ${m.nr}: ${m.text}`, {}];
    },
    fahrzeuge (w) {   // Grad 0 ohne, 1 Automatik, 2 auf Zuruf, 3 knapp; Lager und Bestellungen beginnen von vorn, Aufträge und Punkte bleiben
        if (![0, 1, 2, 3].includes(w.grad)) nein('Der Schwierigkeitsgrad ist 0, 1, 2 oder 3.'); const n = w.grad === 3 ? w.anzahl ?? 3 : w.grad ? 4 : 0;
        if (w.grad === 3 && ![2, 3].includes(n)) nein('Im Grad 3 fahren 2 oder 3 Fahrzeuge.'); if (![2, 3].includes(w.tempo ?? 2)) nein('Das Tempo ist 2 oder 3 Felder je Sekunde.');
        Object.assign(S, { grad: w.grad, tempo: w.tempo ?? 2, fz: flotte(n), best: [], schlag: 0, ausfall: 0, eilfolge: 0 });
        for (const m of S.masch) { Object.assign(m, { ein: PLATZ, aus: 0, wartet: '' }); zeigeMaschine(m); } zeigeFahrzeuge();
        return [['Fahrzeuge: keine', 'Fahrzeuge: vier, fahren von selbst', 'Fahrzeuge: vier, fahren auf Bestellung', `Fahrzeuge: ${n}, fahren auf Bestellung und fallen manchmal aus`][w.grad], {}];
    },
    fahrzeug (w) {   // 0: irgendeines, das gerade fährt
        if (typeof w.an !== 'boolean') nein('Fahrzeug: an ist true oder false.'); const v = w.nr === 0 && !w.an ? zufall(S.fz.filter(x => x.ort >= 0 && !x.defekt)) || nein('Gerade fährt keines.') : S.fz.find(x => x.nr === w.nr) || nein('Dieses Fahrzeug gibt es zurzeit nicht.');
        if (!!v.defekt !== w.an) nein(`Fahrzeug ${v.nr} ist schon ${w.an ? 'in' : 'außer'} Betrieb.`);
        if (w.an) v.defekt = 0; else ausfallen(v, 1); S.dirty = true; zeigeFahrzeuge(); return [`Fahrzeug ${v.nr} ${w.an ? 'wieder in' : 'außer'} Betrieb`, {}];
    },
    zone (w) {   // nur die Leitung: vom Team gefärbte Felder halten kein Fahrzeug auf
        if (typeof w.an !== 'boolean') nein('Zone: an ist true oder false.'); const l = felder(w.bereich).map(([s, z]) => z * 20 + s), z = new Set(S.zonen);
        for (const i of l) if (w.an) z.add(i); else z.delete(i); S.zonen = [...z].sort((a, b) => a - b); S.dirty = true; zeigeFahrzeuge();
        const weg = w.an ? [1, 2, 3, 4, 5, 6].filter(m => !erreichbar(m)) : [];
        return [`Gefahrenzone ${w.bereich.toUpperCase()} ${w.an ? 'gesperrt' : 'aufgehoben'}${weg.length ? `. Kein Fahrzeug erreicht mehr Maschine ${weg.join(', ')}` : ''}`, { felder: l.length, nicht_erreichbar: weg }];
    },
    zuruecksetzen () { leeren(); zeigeAlles(); zeigeHalle(); return ['Halle zurückgesetzt', {}]; },
    vorfuehrung (w) {   // aus = Runde beginnt: ohne Reste der künstlichen Befehle
        if (typeof w.an !== 'boolean') nein('Vorführung: an ist true oder false.');
        S.demo = w.an; if (w.an) { S.uhr = null; if (S.sonne) laufeWetter(); if (S.vorzug) laufeEil(); S.pause = false; if (S.vorzug) zeigeAuftraege(); if (S.sonne) zeigeWetter(); } else { leeren(); zeigeAlles(); } zeigeHalle(); return [w.an ? 'Vorführung läuft' : 'Vorführung beendet, Halle zurückgesetzt', {}];
    }
};

// Aufs Bild kommt, was noch zu tun ist: offene als Karten, angefangene als Minikarten an ihrer Maschine.
const bildAuftraege = () => S.auftraege.filter(a => a.status !== 'erledigt').map(auftragsbild);
if (msg.takt) {
    if (S.frisch) { if (S.start) { S.auftraege = wuerfle(S.start); S.start = 0; S.sichern = true; } zeigeAlles(); }
    if (S.uhr && !S.uhr.aus) laufeUhr();
    if (!(jetzt - S.puls < 5000)) zeigeHalle();
    for (const m of S.masch) {
        if (m.blase && jetzt >= m.blase.bis) { delete m.blase; zeigeMaschine(m); }
        if (zuEnde()) continue;     // alles bleibt stehen, damit sich der Stand am Ende nicht mehr ändert
        if (m.status === 'ruesten' && jetzt >= m.bis) { Object.assign(m, { status: 'bereit', text: 'gerüstet, bereit zum Start' }); zeigeMaschine(m); }
        if (m.status === 'produktion') { let n = Math.min(m.lauf, Math.floor((jetzt - m.start) / 500)), wartet = '';
            if (S.grad) { const kann = m.stueck + Math.min(m.ein, PLATZ - m.aus);     // ohne Material oder Platz steht die Zeit der Maschine still
                if (n > kann || (m.wartet && kann === m.stueck)) { n = kann; m.start = jetzt - n * 500; wartet = m.aus + n - m.stueck >= PLATZ ? 'platz' : 'material'; }
                m.ein -= n - m.stueck; m.aus += n - m.stueck; }
            const text = wartet === 'platz' ? 'wartet: Fertiglager voll' : wartet ? 'wartet: kein Material' : `fertigt ${m.lauf} Stück`;
            if (n !== m.stueck || text !== m.text) { Object.assign(m, { stueck: n, wartet, text }); if (n >= m.lauf) { Object.assign(m, { status: 'fertig', wartet: '', text: `${n} Stück fertig, bitte melden` }); const a = S.auftraege.find(x => x.nummer === m.auftrag); if (a) { koste(a, n * STUECK_EURO + strom(a, n, m.strom || 0)); zeigeAuftraege(); } } zeigeMaschine(m); } }
    }
    if (S.sonne) laufeWetter();
    if (S.vorzug && !zuEnde()) laufeEil();
    // Angebote verfallen nach ihrer Zeit, oder wenn einer der Aufträge nicht mehr dem Team gehört
    const gilt = o => jetzt < o.bis && [[o.auftrag, o.von], [o.gegen, o.an]].every(([n, t]) => !n || S.auftraege.some(a => a.nummer === n && a.status === 'in Arbeit' && a.maschine === t));
    if (!S.angebote.every(gilt)) { S.angebote = S.angebote.filter(gilt); zeigeAngebote(); }
    if (S.grad && !zuEnde()) { const takt = 1000 / S.tempo; if (!(jetzt - S.schlag < 3000)) S.schlag = jetzt - takt;     // nach einem Neustart weiter, nicht nachholen
        while (jetzt - S.schlag >= takt) { S.schlag += takt; schlag(S.schlag); }
        if (S.fneu && !(jetzt - S.fzeit < 1000)) zeigeFahrzeuge(); }
    zeigeBoden();
    const bild = S.dirty ? { payload: { f: S.f.join(''), m: S.m.join(''), kg: S.kg, maschinen: S.masch.map(maschinenbild), auftraege: bildAuftraege(), punkte: S.punkte, fertig: S.fertig, spiel: S.spiel, gewinn: S.punkte.map((_, i) => gewinn(i + 1)), angebote: S.angebote, wetter: wetterbild(), uhr: uhrbild(), fahrzeuge: fahrzeugbild(), pause: S.pause, log: S.log.slice(0, 16) } } : null;
    S.dirty = false; let stand = null;   // höchstens 200 ms nach einem Befehl; was die Zeit allein ändert, rechnet der nächste Takt nach
    if (S.sichern) { S.sichern = false; S.nr++; stand = { filename: datei(S.nr % 2), payload: JSON.stringify(S) }; }
    return [aus, bild, null, stand];
}

// ---- Befehl
let b = msg.payload; try { if (typeof b !== 'object' || Buffer.isBuffer(b)) b = JSON.parse(String(b)); } catch (e) { b = null; }
if (msg.retain || !b || typeof b !== 'object' || !/^[\w-]{1,64}$/.test(b.id || '')) { node.warn('Befehl ohne gültige Form verworfen'); return null; }
if (Object.hasOwn(S.gesehen, b.id)) { sende(antwortthema(b.team), { id: b.id, ...S.gesehen[b.id] }); return [aus, null, null, null]; }   // jede id wirkt nur einmal
const [art, nr] = msg.topic.slice((P + 'befehl/').length).split('/'), w = b.werte && typeof b.werte === 'object' ? b.werte : {}, team = Number(b.team), leitung = team === 0;
const tafeln = { boden: BODEN, gewicht: GEWICHT, maschine: MASCHINE, leitung: LEITUNG, tausch: TAUSCH }, tafelVon = art => Object.hasOwn(tafeln, art) ? tafeln[art] : {};
let erg;
try {
    if (!Number.isInteger(team) || team < 0 || team > 6 || b.team === null || b.team === '') nein('Kein Team angegeben.');
    const tun = typeof b.aktion === 'string' && Object.hasOwn(tafelVon(art), b.aktion) ? tafelVon(art)[b.aktion] : nein('Diese Aktion gibt es nicht.');
    if (zuEnde() && !leitung && b.aktion !== 'sagen') nein('Die Runde ist zu Ende. Nichts ausgeführt; die Leitung beginnt eine neue.');
    if (S.pause && !leitung && b.aktion !== 'sagen') nein('Pause: Die Leitung hat die Halle angehalten. Nichts ausgeführt; warten, bis es weitergeht.');
    let r;
    if (art === 'maschine') { const m = S.masch[Number(nr) - 1] || nein('Maschinen heißen 1 bis 6.');
        if (!leitung && team !== m.nr) nein(`Team ${team} bedient nur Maschine ${team}.`); r = tun(m, w); zeigeMaschine(m); }
    else { if (art === 'leitung' && !leitung) nein('Das darf nur die Leitung.'); if (art === 'tausch' && (leitung || !S.tausch)) nein(leitung ? 'Tauschen können nur Teams.' : 'Tauschen ist in diesem Raum ausgeschaltet. Die Leitung schaltet es ein.'); r = tun(w, team); }
    if (!leitung) S.aktiv = jetzt; erg = { ok: true, text: r[0], werte: r[1] };
} catch (e) { if (!e.regel) node.error(e.stack || String(e)); erg = { ok: false, text: e.regel ? e.message : 'Interner Fehler, nichts geändert.', werte: {} }; }
S.gesehen[b.id] = erg; S.reihe.push(b.id); if (S.reihe.length > 300) delete S.gesehen[S.reihe.shift()];
const zeile = { zeit: jetzt, team, aktion: typeof b.aktion === 'string' && Object.hasOwn(tafelVon(art), b.aktion) ? b.aktion : 'unbekannt', ok: erg.ok, kommando: erg.text, vorfuehrung: b.person === 'Vorführung' };
S.log.unshift(zeile); S.log.length = Math.min(S.log.length, 200); S.dirty = S.sichern = true;
zeigeBoden(); sende('ereignis/logbuch', zeile); sende(antwortthema(team), { id: b.id, ...erg });   // Antwort zuletzt: wer danach liest, sieht schon die Wirkung
return [aus, null, null, null];
