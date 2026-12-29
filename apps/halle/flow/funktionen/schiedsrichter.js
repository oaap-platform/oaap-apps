// Einziger Schiedsrichter EINES Raums; verteiler.js ruft ihn je Raum mit eigenem flow und env. Eingang: Befehle von MQTT oder msg.takt (alle 200 ms).
// Ausgang 1: MQTT-Nachrichten, 2: ganzes Bild fürs Dashboard, 3: Spielstand lesen, 4: Spielstand schreiben.
// Antworten: ein festes Thema je Team, die Nummer des Befehls steht darin. Ein neues Thema je Befehl kostet am Broker jedes Mal eine Rückfrage (RFC-0162 M4).
const antwortthema = t => 'ergebnis/' + ([1, 2, 3, 4, 5, 6].includes(Number(t)) ? Number(t) : 0);
const P = env.get('PRAEFIX'), jetzt = msg.jetzt || Date.now(), RUEST_MS = 8000, STUECK_MS = 500, BLASE_MS = 9000, STAND_V = 3;
// Fahrzeuge (Plan §13): Lager je Maschine, Halteplatz vor jeder Maschine, vier Tore am rechten Rand (T9 bis T12) zum unsichtbaren Hauptlager.
const PLATZ = 80, LADUNG = 40, LADE_MS = 3000, HALT = [3, 10, 17, 383, 390, 397], TORE = [179, 199, 219, 239], WAS = { bringen: 'Teile bringen', abholen: 'Teile abholen' };
const flotte = n => Array.from({ length: n }, (_, i) => ({ nr: i + 1, ort: -1, tor: TORE[i % 4], tut: 'depot', m: 0, bis: 0, seit: 0, defekt: 0, geholt: false, steht: false }));
const FARBEN = { aus: '0', rot: '1', 'grün': '2', gelb: '3', blau: '4', violett: '5', 'weiß': '6' };
const MUSTER = { an: 'a', blinken: 'b', lauf: 'l' }, LICHT = { blinken: 'blinkend', lauf: 'laufend' }, SPERREN_MAX = 3, SPERRE_FELDER = 40;
const auftrag = (nummer, material, soll, hoechst, hinweis = '') => ({ nummer, material, soll, hoechst, hinweis, ist: 0, maschine: 0, status: 'offen', kosten: 0 });
// Kassenbon: Kosten je Posten in Euro (r Rüsten, f Fertigen, s Strom), dazu Anzahl Rüsten n. Für den Sparhinweis: d doppeltes Rüsten, sm derselbe Strom bei Sonne,
// leer und halt sind Millisekunden, in denen die Maschine auf ein Kommando oder auf ein Fahrzeug wartete. weg: Kosten von Aufträgen, die wieder offen wurden; plus und entg: Aufschlag bekommen und entgangen.
const leererBon = () => ({ r: 0, f: 0, s: 0, n: 0, d: 0, sm: 0, leer: 0, halt: 0, weg: 0, plus: 0, entg: 0 });
const neu = () => ({
    v: STAND_V, nr: 0, naechste: 1008, pause: false, fertig: [0, 0, 0, 0, 0, 0],
    f: Array(840).fill('0'), m: Array(840).fill('a'), kg: {},
    masch: [1, 2, 3, 4, 5, 6].map(nr => ({ nr, status: 'frei', text: 'bereit für einen Auftrag', auftrag: 0, stueck: 0, lauf: 0, ein: PLATZ, aus: 0, wartet: '' })),
    grad: 0, tempo: 2, fz: [], best: [], zonen: [], sperren: [], vorf: null, schlag: 0, ausfall: 0,
    auftraege: [auftrag(1000, 'Gehäuse G1', 120, 40), auftrag(1001, 'Welle W20', 60, 30), auftrag(1002, 'Flansch F8', 90, 30),
        auftrag(1003, 'Deckel D4', 100, 50), auftrag(1004, 'Lager L6', 80, 20), auftrag(1005, 'Zahnrad Z32', 75, 25),
        auftrag(1006, 'Platte P2', 60, 20), auftrag(1007, 'Buchse B10', 150, 50)],
    umsatz: [0, 0, 0, 0, 0, 0], konto: [0, 0, 0, 0, 0, 0], spiel: 'stueck', tausch: false, angebote: [], angebot: 0, sonne: false, wetter: null, fahrgeld: false, fahrten: [0, 0, 0, 0, 0, 0], fahreuro: [0, 0, 0, 0, 0, 0], eilmehr: [0, 0, 0, 0, 0, 0], posten: Array.from({ length: 6 }, leererBon), eilfolge: 0, vorzug: false, eilab: 0, eiltick: jetzt, aktiv: 0, uhr: null,
    chargen: false, rueckrufan: false, fuehrung: Array(6).fill('keine'), fuehreuro: [0, 0, 0, 0, 0, 0], rueckeuro: [0, 0, 0, 0, 0, 0], rueckruf: null, runde: jetzt, lose: { nr: 0, da: {} }, chaus: [], regelnan: false, weiteran: false, schalter: Array.from({ length: 6 }, () => ({})), anlass: Array(6).fill(''), rat: Array(6).fill(null), fragen: [0, 0, 0, 0, 0, 0], regelzahl: [0, 0, 0, 0, 0, 0],
    training: false, liste: 0, wnr: 0, basis: 0, platz: [0, 0, 0, 0, 0, 0], je: 0, uebzeit: 0, fertigbei: [0, 0, 0, 0, 0, 0], vorbei: false, versuche: [], griffe: [0, 0, 0, 0, 0, 0], karten: Array.from({ length: 6 }, () => []), rechnungen: Array(6).fill(null), rechnr: 0,
    computer: Array(6).fill(null), comp: Array(6).fill(false), compzaehlt: true,      // wer an welcher Maschine sitzt { karte, von, runde, g }; comp: hat in dieser Runde gespielt
    punkte: [0, 0, 0, 0, 0, 0], log: [], gesehen: {}, reihe: [], frisch: true, demo: !!env.get('VORFUEHRUNG'), start: Number(env.get('AUFTRAEGE')) || 0
});
let S = flow.get('S');
// Eine neue Fassung des Flows findet den alten Spielstand im Speicher: Fehlendes ergänzen und alles neu melden.
const REGELN = '1.15.0'; if (S && S.regeln !== REGELN) { S = { ...neu(), ...S, regeln: REGELN, frisch: true, dirty: true }; flow.set('S', S); }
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
// Jeder Euro steht auch auf dem Bon des Auftrags; beim Buchen geht der Bon in den des Teams über.
const bonVon = a => a.bon || (a.bon = leererBon()), dazuBon = (x, y) => { for (const k of Object.keys(y)) x[k] = (x[k] || 0) + y[k]; return x; };
const kosteRuesten = a => { const e = ruestSek(a) * RUEST_EURO, b = bonVon(a); a.kosten = (a.kosten || 0) + e; b.r += e; if (b.n++) b.d += e; };
const kosteStueck = (a, n, preis) => { const s = strom(a, n, preis), b = bonVon(a), e = n * STUECK_EURO + s; a.kosten = (a.kosten || 0) + e; b.f += n * STUECK_EURO; b.s += s; if (preis) b.sm += strom(a, n, 1); return e; };
const buche = a => { if (a.maschine) { S.konto[a.maschine - 1] += a.kosten || 0; dazuBon(S.posten[a.maschine - 1], bonVon(a)); } };
const loslassen = a => { bonVon(a).weg = a.kosten || 0; buche(a); delete a.bon; delete a.kam; Object.assign(a, { maschine: 0, status: 'offen', kosten: 0 }); };     // wieder für alle, ohne die alten Kosten
const gewinn = t => S.umsatz[t - 1] - S.konto[t - 1] - S.auftraege.reduce((n, a) => n + (a.status === 'in Arbeit' && a.maschine === t ? a.kosten || 0 : 0), 0);
const teambon = t => { const l = S.auftraege.filter(a => a.status === 'in Arbeit' && a.maschine === t);
    return { ...l.reduce((x, a) => dazuBon(x, bonVon(a)), { ...S.posten[t - 1] }), offen: l.reduce((n, a) => n + (a.kosten || 0), 0), umsatz: S.umsatz[t - 1], fahrt: S.fahreuro[t - 1], eilmehr: S.eilmehr[t - 1], fuehrung: S.fuehreuro[t - 1], rueckruf: S.rueckeuro[t - 1], sonne: S.sonne }; };
// ---- Strom und Sonne (Plan §16 Stufe C): Das Wetter macht den Strompreis, für alle gleich. Es gilt der Preis beim Start eines Vorgangs.
// arten[0] ist jetzt, [1] der nächste Abschnitt und sicher, [2] und [3] können sich beim nächsten Wechsel noch ändern. Kein Wetter kommt öfter als zweimal nacheinander.
const PREIS = { sonnig: 1, wolkig: 3, bedeckt: 5 }, WETTER_MS = 90000, ANDERS = .25;
const losen = () => S.liste ? folgeVon(S.liste * 100003 + ++S.wnr)() : Math.random();     // im Training hängt das Wetter nur an der Liste
const naechstes = (l, alt) => { const [x, y] = l.slice(-2), geht = w => !(w === x && w === y); if (alt && geht(alt) && losen() >= ANDERS) return alt;
    const topf = ['sonnig', 'sonnig', 'sonnig', 'wolkig', 'wolkig', 'wolkig', 'wolkig', 'bedeckt', 'bedeckt', 'bedeckt'].filter(geht); return topf[Math.floor(losen() * topf.length)]; };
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
// Kunde wartet: Der Bonus beginnt, wenn der Auftrag erscheint, und schmilzt gleichmäßig auf null. Es zählt, was beim Melden der letzten Menge noch übrig ist.
const KUNDE_PLUS = .3, KUNDE_MS = 300000, KUNDE = 'Kunde wartet', bonusJetzt = a => a.kunde ? Math.round(a.bonus * Math.max(0, a.kunde - jetzt) / KUNDE_MS) : 0;
const kundenbild = a => a.kunde ? { kunde: { bis: a.kunde, steht: S.pause ? a.kunde - S.eiltick : null, dauer: KUNDE_MS, bonus: a.bonus } } : {};
const eilbild = a => a.frist ? { eil: { bis: a.frist, steht: S.pause ? a.frist - S.eiltick : null, aufschlag: a.aufschlag } } : a.verpasst ? { eil_verpasst: true } : a.plus ? { aufschlag_bekommen: a.plus } : {};
const auftragsbild = ({ stoer, lfd, gefuehrt, kosten, frist, aufschlag, plus, verpasst, kunde, bonus, kam, bon, ...a }) => ({ ...a, hinweis: frist ? 'eilt' : kunde ? KUNDE : '', ...eilbild({ frist, aufschlag, plus, verpasst }), ...kundenbild({ kunde, bonus }), unterbrochen: unterbrochen(a), karte: karte5(a), ruest_s: ruestSek(a), ...(S.spiel === 'gewinn' ? { umsatz: erloes({ ...a, plus }), ruesten_euro: ruestSek(a) * RUEST_EURO, kosten: kosten || 0, ...(bon ? { bon: { ...bon, sonne: S.sonne } } : {}), ...(kam ? { kam } : {}), kosten_noch: ruestSek(a) * RUEST_EURO + (a.soll - a.ist) * STUECK_EURO + stromRest(a, preisJetzt()) } : {}),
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
// STUMM: In der Simulation (RFC-0169) hört und sieht niemand zu. Meldungen, Bild, Empfehlungen und Spielstand entfallen, die Regeln nicht.
const STUMM = !!env.get('STUMM'), nurLaut = f => STUMM ? () => {} : f;
const aus = [], sende = nurLaut((thema, inhalt, halten) => aus.push({ topic: P + thema, payload: JSON.stringify(inhalt), retain: !!halten }));
const nein = text => { const e = new Error(text); e.regel = true; throw e; };
const ampel = m => m.wartet ? 'gelb' : ({ ruesten: 'gelb', bereit: 'gelb', produktion: 'gruen', stoerung: 'rot' })[m.status] || 'aus';
// Eingaben stehen nie wörtlich in einer Antwort: Sie landet im Logbuch, im Spielstand und über logbuch_lesen in der KI anderer Teams.
const ganzzahl = (n, was) => /^\d{1,6}$/.test(String(n)) ? Number(n) : nein(`${was} ist eine ganze Zahl.`);
const finde = n => { const k = ganzzahl(n, 'Die Auftragsnummer'); return S.auftraege.find(a => a.nummer === k) || nein(`Auftrag ${k} gibt es nicht.`); };
const maschinenbild = m => { const a = S.auftraege.find(x => x.nummer === m.auftrag);
    return { nr: m.nr, team: m.nr, status: m.status, ampel: ampel(m), text: m.text, auftrag: m.auftrag || null, material: a ? a.material : '',
        soll: a ? a.soll : 0, ist: a ? a.ist : 0, hoechst: a ? a.hoechst : 0, ungemeldet: m.stueck,
        blase: m.blase ? m.blase.text : '', blase_nr: m.blase ? m.blase.bis : 0,
        ...(S.rueckrufan ? { fuehrung: S.fuehrung[m.nr - 1] } : {}), ...(S.computer[m.nr - 1] ? { computer: true } : {}),
        ...(S.regelnan ? { regeln: Object.keys(REGEL).filter(r => regelAn(m, r)).map(r => REGEL[r]), weiter: wirdWeiter(m), rat: S.rat[m.nr - 1] } : {}),
        ...(S.grad ? { lager: { material: m.ein, fertigteile: m.aus, platz: PLATZ }, wartet: m.wartet, bestellt: S.best.filter(o => o.m === m.nr).map(o => o.art) } : {}) }; };
const zeigeMaschine = nurLaut(m => { sende('zustand/maschine/' + m.nr, maschinenbild(m), true); S.dirty = true; });
const zeigeAuftraege = nurLaut(() => { sende('zustand/auftraege', S.auftraege.map(auftragsbild), true); sende('zustand/rangliste', S.punkte.map((punkte, i) => ({ team: i + 1, punkte, auftraege: S.fertig[i], gewinn: gewinn(i + 1), ...(S.computer[i] ? { computer: true } : {}), ...(S.spiel === 'gewinn' ? { bon: teambon(i + 1) } : {}), ...(S.fahrgeld ? { fahrten: S.fahrten[i], fahrtkosten: S.fahreuro[i] } : {}), ...(S.rueckrufan ? { fuehrungskosten: S.fuehreuro[i], rueckrufkosten: S.rueckeuro[i] } : {}) })), true); if (S.liste) zeigeVersuche(); S.dirty = true; });
const zeigeVersuche = nurLaut(() => sende('zustand/versuche', { ...(S.liste && !S.vorbei ? { jetzt: versuch('läuft') } : {}), liste: S.liste, alle: S.versuche }, true));
const zeigeStrategien = nurLaut(() => sende('zustand/strategien', { karten: S.karten, rechnungen: S.rechnungen, computer: S.computer.map(c => c && { name: c.karte.name, von: c.von }) }, true));      // die App zeigt jedem Team nur seine
const wetterbild = () => S.sonne ? { an: true, arten: S.wetter.arten, preise: PREIS, bis: S.wetter.bis, abschnitt: WETTER_MS, steht: zuEnde() ? 0 : S.pause ? S.wetter.bis - jetzt : null } : { an: false };     // steht: Rest in der Pause
const zeigeWetter = nurLaut(() => { sende('zustand/wetter', wetterbild(), true); S.dirty = true; });
const zeigeRueckruf = nurLaut(() => { sende('zustand/rueckruf', rueckrufbild(), true); S.dirty = true; });
const zeigeAngebote = nurLaut(() => { sende('zustand/angebote', S.angebote, true); S.dirty = true; });

const zeigeBoden = () => { if (S.boden) { S.boden = false; sende('zustand/boden', { f: S.f.join(''), m: S.m.join(''), kg: S.kg }, true); } };
const zeigeHalle = nurLaut(() => { S.puls = jetzt; sende('zustand/halle', { zeit: jetzt, vorfuehrung: S.demo, ...(S.vorf ? { demo: { minuten: S.vorf.minuten, schleife: S.vorf.schleife, rest: S.vorf.aus ? 0 : Math.max(0, Math.round((S.vorf.ende - S.vorf.tick) / 1000)), fertig: !!S.vorf.aus } } : {}), pause: S.pause, spiel: S.spiel, tausch: S.tausch, sonne: S.sonne, fahrgeld: S.fahrgeld, vorzug: S.vorzug, chargen: S.chargen, rueckruf: S.rueckrufan, regeln: S.regelnan, weitermachen: S.weiteran, training: S.training, liste: S.liste, computer: S.computer.flatMap((c, i) => c ? [i + 1] : []), computerzaehlt: S.compzaehlt, uhr: uhrbild() }, true); });   // Lebenszeichen, daran erkennt die App einen alten Stand
const zeigeZaehler = nurLaut(() => { S.zaehlneu = false; S.zaehlzeit = jetzt; sende('zustand/zaehler', { nachfragen: S.fragen, regeln: S.regelzahl }, true); });
const feldname = i => String.fromCharCode(65 + i % 20) + (Math.floor(i / 20) + 1);
// ---- Fahrten kosten (Plan §16 Stufe D): bezahlt wird bei der Ankunft, vom Team und nicht vom Auftrag; voll oder halb leer kostet gleich viel.
const FAHRT = [0, 20, 25], EIL = 3, EIL_REIHE = 2, kostetFahrt = () => S.fahrgeld && S.grad > 1;     // eine Leistung, beide auf einer Fahrt; nach zwei Eilfahrten ist eine normale dran
const fahrpreis = l => FAHRT[Math.min(2, l.length)] * (l.some(o => o.eil) ? EIL : 1);
// Wartende Bestellungen in der Reihenfolge, in der sie drankommen. Was eine Maschine bestellt hat, fährt zusammen; ist etwas davon eilig, ist es die ganze Fahrt.
const folge = () => { const je = new Map(); for (const o of S.best) if (!o.f) je.set(o.m, [...(je.get(o.m) || []), o]);
    const eil = [], normal = [], r = []; for (const l of je.values()) (l.some(o => o.eil) ? eil : normal).push(l);
    for (let n = S.eilfolge; eil.length || normal.length;) { if (eil.length && !(n >= EIL_REIHE && normal.length)) { r.push(...eil.shift()); n++; } else { r.push(...normal.shift()); n = 0; } } return r; };
const fahrzeugbild = () => ({ grad: S.grad, tempo: tempo(), ladung: LADUNG, zonen: S.zonen.map(feldname), sperren: S.sperren.map(x => ({ ...x, felder: x.felder.map(feldname) })),
    fahrzeuge: S.fz.map(v => ({ nr: v.nr, feld: v.ort < 0 ? null : feldname(v.ort), tor: feldname(v.tor), status: v.defekt ? 'defekt' : v.steht ? 'kein Weg' : v.tut, maschine: v.m || null,
        ladung: v.tut === 'hin' && S.best.some(o => o.f === v.nr && o.art === 'bringen') ? 'material' : v.geholt ? 'fertigteile' : '' })),
    ...(kostetFahrt() ? { preise: { einfach: FAHRT[1], beides: FAHRT[2], eil: EIL } } : {}),
    bestellungen: [...S.best.filter(o => o.f), ...folge()].map(o => ({ maschine: o.m, art: o.art, fahrzeug: o.f || null, ...(o.eil ? { eil: true } : {}) })) });     // in der Reihenfolge, in der sie drankommen
const zeigeFahrzeuge = nurLaut(() => { S.fneu = false; S.fzeit = jetzt; sende('zustand/fahrzeuge', fahrzeugbild(), true); });
// Text aufs Bild: ohne Steuer- und Richtungszeichen (Emoji-Verbinder bleiben), höchstens zwei Zeichen übereinander.
// \p{Cs}: halbe Zeichen, die sich nicht als UTF-8 schreiben lassen. Kürzen nur mit kurz(), slice() auf Text schneidet Emojis durch.
const kurz = (t, n) => [...t].slice(0, n).join('');
const tempo = () => S.vorf ? Math.max(S.tempo, S.vorf.tempo) : S.tempo, ladezeit = () => S.vorf ? S.vorf.lade : LADE_MS;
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
    return [`${w.bereich.toUpperCase()} ${farbe === 'aus' ? 'Farbe gelöscht' : farbe + (muster === 'an' ? '' : ', ' + LICHT[muster])}`, { felder: fl.length, kanten: k.length }];
}, sperren (w, t) {     // hält Fahrzeuge wirklich auf, anders als Farbe. Grenzen, damit kein Team die Halle lahmlegt
    const l = felder(w.bereich).map(([s, z]) => z * 20 + s), name = w.bereich.toUpperCase().replace(/\s/g, ''), da = S.sperren.find(x => x.felder.some(i => l.includes(i)));
    if (l.length > SPERRE_FELDER) nein(`Eine Sperrfläche hat höchstens ${SPERRE_FELDER} Felder, das sind ${l.length}.`);
    if (da) nein(`Dort ist schon ${da.bereich} gesperrt, von ${da.team ? 'Team ' + da.team : 'der Leitung'}.`);
    if (S.sperren.filter(x => x.team === t).length >= SPERREN_MAX) nein(`Höchstens ${SPERREN_MAX} Sperrflächen je Team. Zuerst eine freigeben.`);
    const nr = [1, 2, 3, 4, 5, 6], vorher = nr.filter(erreichbar); S.sperren.push({ team: t, bereich: name, felder: l });
    const weg = vorher.filter(m => !erreichbar(m)); if (weg.length) { S.sperren.pop(); nein(`Nicht gesperrt: Kein Fahrzeug käme mehr zu Maschine ${weg.join(', ')}. Bitte eine Durchfahrt lassen.`); }
    S.dirty = true; zeigeFahrzeuge(); return [`${name} gesperrt`, { gesperrt: name, felder: l.length, wirkung: 'Fahrzeuge fahren außen herum.' }];
}, freigeben (w, t) {
    const l = felder(w.bereich).map(([s, z]) => z * 20 + s), da = S.sperren.filter(x => x.felder.some(i => l.includes(i))), mein = da.filter(x => !t || x.team === t);
    if (!mein.length) nein(da.length ? `${da[0].bereich} hat ${da[0].team ? 'Team ' + da[0].team : 'die Leitung'} gesperrt. Freigeben kann das nur ${da[0].team ? `Team ${da[0].team} oder ` : ''}die Leitung.` : l.some(i => S.zonen.includes(i)) ? 'Dort liegt eine Gefahrenzone der Leitung. Nur die Leitung hebt sie auf.' : 'Dort ist nichts gesperrt.');
    S.sperren = S.sperren.filter(x => !mein.includes(x)); S.dirty = true; zeigeFahrzeuge(); return [`${mein.map(x => x.bereich).join(', ')} freigegeben`, { freigegeben: mein.map(x => x.bereich) }];
} };
// ---- Chargen (RFC-0168): Jede Rückmeldung wird eine Charge. Hier entsteht, was nur hier bekannt ist: woraus sie besteht und wie sie lief. Die Nummer mit Datum und Spiel vergibt die App,
// sie führt auch die Akte. Was sie noch nicht bestätigt hat, bleibt in S.chaus und geht noch einmal hinaus.
// Material ist weiter eine Menge (m.ein); m.lose sagt dazu, aus welchen Lieferantenchargen sie besteht, in der Reihenfolge der Ankunft: R Rohling, K Kühlschmierstoff.
const LOSGROESSE = { R: 120, K: 200 }, NOCHMAL_MS = 10000, CHAUS_MAX = 400, MARKE_MS = 45000, dabei = m => m.nr <= (Number(env.get('TEAMS')) || 6);
const ausLos = (art, n) => { const l = []; while (n > 0) { let o = S.lose[art]; if (!o || !o.rest) { o = S.lose[art] = { nr: ++S.lose.nr, rest: LOSGROESSE[art] }; S.lose.da[o.nr] = jetzt; } const k = Math.min(n, o.rest); o.rest -= k; l.push({ l: o.nr, n: k }); n -= k; } return l; };
const summe = l => l.reduce((n, x) => n + x.n, 0), dazuLos = (l, x) => { const o = l.find(y => y.l === x.l); if (o) o.n += x.n; else l.push({ ...x }); };
const nimmAb = (l, n) => { const r = []; while (n > 0 && l.length) { const k = Math.min(n, l[0].n); r.push({ l: l[0].l, n: k }); l[0].n -= k; n -= k; if (!l[0].n) l.shift(); } return r; };
// Die Menge führt, die Herkunft folgt: Nach Lieferung, neuer Runde, geänderten Fahrzeugen oder einem alten Spielstand stimmt beides wieder überein.
const gleicheAn = m => { m.lose ||= { R: [], K: [] }; m.verb ||= { R: [], K: [] }; if (!S.grad) return;
    for (const art of ['R', 'K']) { const l = m.lose[art], d = m.ein - summe(l); if (d > 0) l.push(...ausLos(art, d)); else if (d < 0) { nimmAb(l.reverse(), -d); l.reverse(); } } };
const verbrauche = (m, n) => { for (const art of ['R', 'K']) { const l = m.lose[art]; if (summe(l) < n) l.push(...ausLos(art, Math.max(LADUNG, n))); for (const x of nimmAb(l, n)) dazuLos(m.verb[art], x); } };
// ---- Chargenführung und Rückruf (RFC-0168 §5): Jedes Team wählt, wie genau es Chargen führt. Die Halle schreibt immer alles auf, die Wahl entscheidet nur, was das Team davon sieht; das regelt die App.
// Hier sind nur Geld und Frist: Führen kostet beim Melden, die Abrechnung rechnet die App aus ihrer Akte, gebucht wird sie hier.
const FUEHREN = { keine: ['gar nicht', 0], auftrag: ['je Auftrag', 15], meldung: ['je Meldung', 10] }, RUECKRUF_MS = 120000, RUECKBILD_MS = 25000;
const fuehre = (m, a) => { if (!S.rueckrufan) return {}; const wie = S.fuehrung[m.nr - 1], neu_ = wie === 'meldung' || (wie === 'auftrag' && a.gefuehrt !== m.nr), e = neu_ ? FUEHREN[wie][1] : 0; if (wie === 'auftrag') a.gefuehrt = m.nr;
    S.konto[m.nr - 1] += e; S.fuehreuro[m.nr - 1] += e; return { fuehrung: wie, preis: (TEILWERTE[a.material] || [8])[0], kostet: e }; };
const ruecklaeuft = () => !!S.rueckruf && !S.rueckruf.ergebnis;
const rueckrufbild = () => { const r = S.rueckruf; return { an: S.rueckrufan, preise: { auftrag: FUEHREN.auftrag[1], meldung: FUEHREN.meldung[1] }, ruf: r ? { nr: r.nr, nummer: r.nummer, material: r.material, lieferant: r.lieferant, beginn: r.beginn, bis: r.bis, steht: r.ende ? 0 : S.pause ? r.bis - r.tick : null, ende: r.ende, ergebnis: r.ergebnis, zeigen: r.zeigen || 0 } : null }; };
const laufeRueckruf = () => { const r = S.rueckruf, lange = jetzt - r.tick; r.tick = jetzt; if (r.ergebnis) return;
    if (!r.ende && (S.pause || lange > 3000)) { r.bis += lange; r.beginn += lange; if (!S.pause) zeigeRueckruf(); return; }
    if (jetzt < r.bis) return; if (!r.ende) { r.ende = true; r.t = 0; notiere(`Frist zu Ende: Material ${r.nummer}`); zeigeRueckruf(); }
    if (jetzt - r.t >= NOCHMAL_MS) { r.t = jetzt; sende('ereignis/rueckruf', { nr: r.nr }); } };     // bis die App abgerechnet hat
const chargeAus = (m, a, n, regel) => { gleicheAn(m);
    const teile = ['R', 'K'].flatMap(art => { const l = nimmAb(m.verb[art], n), fehlt = n - summe(l); for (const x of fehlt > 0 ? ausLos(art, fehlt) : []) dazuLos(l, x); return l.map(x => ({ nr: x.l, art, menge: x.n, los: LOSGROESSE[art], da: S.lose.da[x.l] || jetzt })); });
    if (!S.chargen || S.demo || S.vorf) return null;
    const v = m.lief || {}, { kostet, ...f } = fuehre(m, a), c = { id: `${S.runde}-${a.nummer}-${a.lfd = (a.lfd || 0) + 1}`, runde: S.runde, auftrag: a.nummer, lfd: a.lfd, team: m.nr, menge: n, teil: a.material, soll: a.soll, ist: a.ist, eilig: !!(a.frist || a.plus), regel: !!regel, zeit: jetzt,
        ruesten: m.ruest || null, von: v.von || jetzt, bis: v.bis || jetzt, wartezeit: Math.round((v.warte || 0) / 1000), stoerungen: v.stoer || 0, kwh: Math.round(n * (TEILWERTE[a.material] || [8, 12, .25])[2] * 100) / 100, wetter: v.wetter || null, teile, ...f,
        ...(S.spiel === 'gewinn' ? { euro: { ruesten: ruestSek(a) * RUEST_EURO, fertigen: n * STUECK_EURO, strom: strom(a, n, m.strom || 0) } } : {}) };
    S.chaus.push({ t: jetzt, c }); if (S.chaus.length > CHAUS_MAX) { S.chaus.shift(); node.warn('Eine Charge ist verloren, die Hallen-App bestätigt nichts mehr'); }
    S.sichern = true; sende('ereignis/charge', c); return { charge_lfd: a.lfd, charge_runde: S.runde, ...(kostet ? { chargenfuehrung_kostet_euro: kostet } : {}) }; };
const GEWICHT = { setzen (w) {
    const [s, z] = feld(w.feld), kg = w.kg, name = String.fromCharCode(65 + s) + (z + 1);
    if (typeof kg !== 'number' || !(kg >= 0 && kg <= 1000)) nein('Das Gewicht ist eine Zahl von 0 bis 1000 kg.');
    if (kg === 0) delete S.kg[name]; else S.kg[name] = kg;
    S.boden = S.dirty = true; return [`${name} trägt ${kg} kg`, { feld: name, kg }];
} };
// ---- Nach außen (RFC-0166 §8): nur diese drei Dinge, nur Zahlen. Die Hallen-App macht daraus Ereignisse; eine Vorführung meldet nichts.
const melde = (art, kennung, werte) => { if (!S.demo && !S.vorf) !(werte.team && S.computer[werte.team - 1]) && sende('ereignis/meldung', { id: `${art}-${kennung}-${jetzt}`, art, ...werte }); };
const MASCHINE = {
    ruesten (m, w) {
        if (!['frei', 'bereit'].includes(m.status)) nein(`Maschine ${m.nr} ist nicht frei (${m.text}).`);
        const a = finde(w.auftrag); if (a.status === 'erledigt') nein(`Auftrag ${a.nummer} ist schon erledigt.`);
        if (a.fuer && a.fuer !== m.nr) nein(`Auftrag ${a.nummer} ist für Team ${a.fuer} vorgemerkt.${eigene(m.nr)}`);
        if (a.maschine && a.maschine !== m.nr) nein(unterbrochen(a) ? `Auftrag ${a.nummer} ist an Maschine ${a.maschine} angefangen und bleibt dort. Nur die Leitung kann ihn freigeben.` : `Auftrag ${a.nummer} läuft schon auf Maschine ${a.maschine}.`);
        const alt = S.auftraege.find(x => x.nummer === m.auftrag), bleibt = alt && alt !== a && alt.ist > 0;
        const dann = S.auftraege.filter(x => x !== a && x.status === 'in Arbeit' && x.maschine === m.nr && (x !== alt || bleibt)).length + 1;
        if (dann > MINI_MAX) nein(`An Maschine ${m.nr} liegen schon ${dann - 1} angefangene Aufträge. Zuerst einen davon fertigstellen.`);
        if (alt && alt !== a && !bleibt) loslassen(alt);     // ohne gemeldete Menge ist er wieder für alle da
        m.folgt = false; m.ruest = { von: jetzt, bis: 0 }; const sek = ruestSek(a); if (a.maschine !== m.nr) melde('gewaehlt', a.nummer, { team: m.nr, auftrag: a.nummer, menge: a.soll }); a.maschine = m.nr; a.status = 'in Arbeit'; kosteRuesten(a);
        Object.assign(m, { status: 'ruesten', text: `rüstet für ${a.material}`, auftrag: a.nummer, stueck: 0, bis: jetzt + (S.vorf ? planeVorf(m, sek * 1000) : sek * 1000) });
        zeigeAuftraege(); return [`Maschine ${m.nr} rüstet für Auftrag ${a.nummer}`, { fertig_in_sekunden: sek, ...(sek * 1000 + (a.soll - a.ist) * 500 > rundenrest() ? { achtung: `Dieser Auftrag wird bis zum Ende der Runde nicht mehr fertig, sie dauert noch ${Math.round(rundenrest() / 1000)} Sekunden.` } : {}), ...(S.spiel === 'gewinn' ? { kosten_euro: sek * RUEST_EURO } : {}), ...(bleibt ? { unterbrochen: `Auftrag ${alt.nummer} bleibt angefangen an Maschine ${m.nr}: ${alt.ist} von ${alt.soll}` } : {}) }];
    },
    starten (m) {
        if (m.status !== 'bereit') nein(m.status === 'ruesten' ? `Maschine ${m.nr} rüstet noch ${Math.ceil((m.bis - jetzt) / 1000)} Sekunden.` : m.status === 'frei' ? `Maschine ${m.nr} hat keinen Auftrag. Zuerst rüsten.`
            : m.status === 'fertig' ? `Zuerst die ${m.stueck} gefertigten Stück melden.` : `Maschine ${m.nr} kann nicht starten (${m.text}).`);
        const a = finde(m.auftrag); m.lauf = Math.min(a.hoechst, a.soll - a.ist); m.takt = S.vorf ? taktVorf(m, a) : STUECK_MS;
        Object.assign(m, { status: 'produktion', text: `fertigt ${m.lauf} Stück`, stueck: 0, start: jetzt, strom: preisJetzt(), folgt: true, verb: { R: [], K: [] }, lief: { von: jetzt, bis: 0, warte: 0, stoer: 0, wetter: S.sonne ? S.wetter.arten[0] : '' } });
        const reicht = Math.min(m.ein, PLATZ - m.aus);
        return [`Maschine ${m.nr} fertigt ${m.lauf} Stück`, { menge: m.lauf, fertig_in_sekunden: m.lauf * m.takt / 1000, ...(S.sonne ? { wetter: S.wetter.arten[0], strompreis_euro_je_kwh: m.strom, strom_euro: strom(a, m.lauf, m.strom) } : {}),
            ...(S.grad && reicht < m.lauf ? { achtung: `Die Lager reichen für ${reicht} von ${m.lauf} Stück, danach wartet die Maschine auf ein Fahrzeug.` } : {}) }];
    },
    anhalten (m) {   // der Rest des Vorgangs entfällt; bezahlt wird, was fertig ist
        if (!S.vorzug) nein('Anhalten geht nur, wenn die Leitung „Vorziehen und Eilaufträge“ eingeschaltet hat. Warten, bis der Vorgang fertig ist.');
        if (m.status !== 'produktion') nein(m.status === 'stoerung' ? `Maschine ${m.nr} ist gestört. Zuerst die Störung beheben.` : m.status === 'ruesten' ? `Maschine ${m.nr} rüstet. Rüsten lässt sich nicht anhalten.` : `Maschine ${m.nr} fertigt gerade nicht (${m.text}).`);
        if (m.lief) m.lief.bis = jetzt; const a = finde(m.auftrag), n = m.stueck, e = kosteStueck(a, n, m.strom || 0);
        Object.assign(m, { folgt: false, lauf: n, wartet: '', ...(n ? { status: 'fertig', text: `angehalten, ${n} Stück fertig, bitte melden` } : { status: 'bereit', text: 'angehalten, gerüstet' }) }); zeigeAuftraege();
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
    regel (m, w) {   // jedes Team für seine Maschine, wenn die Leitung es erlaubt
        if (!S.regelnan) nein('Regeln sind in diesem Raum ausgeschaltet. Die Leitung schaltet sie ein.');
        if (typeof w.an !== 'boolean') nein('Regel: an ist true oder false.'); const alle = Object.keys(REGEL), l = w.regel === 'alle' ? alle.filter(r => !w.an || erlaubt(r)) : alle.filter(r => r === w.regel);
        if (!l.length) nein('Regeln heißen: Fertig melden, Nachschub, Abholen, Weitermachen oder alle.'); if (w.an && !l.every(erlaubt)) nein('„Weitermachen“ hat die Leitung in diesem Raum nicht freigegeben.');
        const s = S.schalter[m.nr - 1]; for (const r of l) if (!w.an) delete s[r]; else if (!s[r]) s[r] = jetzt;     // seit wann; das Team steht im Logbuch
        const ohne = l.filter(r => ['nachschub', 'abholen'].includes(r)); return [`Maschine ${m.nr}: ${l.length > 1 ? 'Regeln' : 'Regel'} ${l.map(r => `„${REGEL[r]}“`).join(', ')} ${w.an ? 'eingeschaltet' : 'ausgeschaltet'}`,
            { regeln_an: alle.filter(r => regelAn(m, r)).map(r => REGEL[r]), ...(w.an && ohne.length && S.grad < 2 ? { hinweis: `${ohne.map(r => `„${REGEL[r]}“`).join(' und ')} ${ohne.length > 1 ? 'wirken' : 'wirkt'} erst, wenn Fahrzeuge auf Bestellung fahren.` } : {}) }];
    },
    // ---- Strategiekarten und Simulation (RFC-0169). Die Karte spielt spieler.js, gerechnet wird in simulation.js. Nur im Training, auch in der Pause und nach dem Ende.
    strategie (m, w) {
        if (!S.training) nein('Strategiekarten gibt es nur im Training mit gleichen Aufträgen.'); const l = S.karten[m.nr - 1], name = kartenname(w.name), alt = l.findIndex(k => k.name === name);
        const k = karteVon(w);
        if (alt < 0 && l.length >= KARTEN_MAX) nein(`Höchstens ${KARTEN_MAX} Strategiekarten je Team. Zuerst eine löschen oder unter demselben Namen speichern.`);
        if (alt < 0) l.push(k); else l[alt] = k; zeigeStrategien();
        return [`Strategiekarte „${name}“ ${alt < 0 ? 'gespeichert' : 'geändert'}`, { karten: l.map(x => x.name), ...(k.regeln.every(erlaubt) ? {} : { hinweis: 'Eine Regel dieser Karte hat die Leitung nicht freigegeben. Sie wird beim Durchrechnen weggelassen.' }) }];
    },
    strategie_weg (m, w) {
        const l = S.karten[m.nr - 1], i = l.findIndex(k => k.name === w.name); if (i < 0) nein('Diese Strategiekarte gibt es nicht.'); l.splice(i, 1); zeigeStrategien(); return [`Strategiekarte „${w.name}“ gelöscht`, { karten: l.map(x => x.name) }];
    },
    durchrechnen (m, w) {   // liste 0: zehn fremde Listen; sonst die eines eigenen, abgeschlossenen Versuchs
        if (!S.training) nein('Durchrechnen geht nur im Training mit gleichen Aufträgen.'); const da = S.rechnungen[m.nr - 1]; if (da && !da.fertig) nein('Eure letzte Rechnung läuft noch. Danach geht die nächste.');
        if (!Array.isArray(w.namen) || !w.namen.length || w.namen.length > 2 || new Set(w.namen).size !== w.namen.length) nein('Eine oder zwei verschiedene Strategiekarten auswählen.');
        const karten = w.namen.map(n => S.karten[m.nr - 1].find(k => k.name === n) || nein('Diese Strategiekarte gibt es nicht.')), nr = w.liste || 0; let wie = S.liste ? { je: S.je, takte: S.uhr ? S.uhr.takte : 0, spiel: S.spiel, sonne: S.sonne } : { je: 4, takte: 10, spiel: S.spiel, sonne: S.sonne }, listen, eigen = null;
        if (nr) { if (nr === S.liste && !S.vorbei) nein(`Liste ${nr} wird gerade gespielt. Durchrechnen geht nach dem Versuch, sonst wäre es der Lösungszettel.`);
            const v = S.versuche.filter(x => x.liste === nr && x.ende === 'fertig' && x.teams.some(t => t.team === m.nr)).at(-1); if (!v) nein(`Mit Liste ${nr} habt ihr noch keinen Versuch zu Ende gespielt.`);
            wie = { je: v.je, takte: v.takte, spiel: v.spiel, sonne: v.sonne }; listen = [nr]; eigen = { versuch: v.nr, ...v.teams.find(t => t.team === m.nr) }; }
        else { const z = new Set(); while (z.size < LISTEN_JE_RECHNUNG) { const n = 1 + Math.floor(Math.random() * LISTEN); if (n !== S.liste) z.add(n); } listen = [...z]; }
        S.rechnungen[m.nr - 1] = { nr: ++S.rechnr, seit: jetzt, karten: karten.map(k => ({ ...k, regeln: k.regeln.filter(erlaubt) })), listen, ...wie, regelnan: S.regelnan, weiteran: S.weiteran, eigen, n: 0, fertig: false, werte: null }; zeigeStrategien();
        return [`Die Halle rechnet ${karten.length === 1 ? 'eine Karte' : 'zwei Karten'} auf ${nr ? `Liste ${nr}` : `${listen.length} Listen`} durch`, { rechnung: S.rechnr, runden: karten.length * listen.length }];
    },
    fuehren (m, w) {   // gilt ab der nächsten Meldung, Vergangenes lässt sich nicht nachkaufen
        if (!S.rueckrufan) nein('Chargenführung ist in diesem Raum ausgeschaltet. Die Leitung schaltet sie ein.'); if (typeof w.wie !== 'string' || !Object.hasOwn(FUEHREN, w.wie)) nein('Chargen führen: gar nicht, je Auftrag oder je Meldung.');
        const [name, euro] = FUEHREN[w.wie]; if (S.fuehrung[m.nr - 1] === w.wie) nein(`Team ${m.nr} führt Chargen schon ${name}.`); S.fuehrung[m.nr - 1] = w.wie;
        return [`Team ${m.nr} führt Chargen ${name}`, { kostet: euro ? `${euro} € ${name}` : 'nichts', gilt: 'ab der nächsten Meldung' }];
    },
    chargen_sperren (m, w) {   // welche Chargen, weiß die App; hier zählt nur, ob die Frist noch läuft
        const r = S.rueckruf; if (!ruecklaeuft() || r.nr !== w.rueckruf) nein('Gerade läuft kein Rückruf. Sperren geht nur, solange einer läuft.'); if (r.ende || jetzt >= r.bis) nein('Die Frist ist zu Ende, es wird abgerechnet.');
        const n = ganzzahl(w.stueck, 'Die Stückzahl'); if (typeof w.frei !== 'boolean') nein('Sperren: frei ist true oder false.'); return [`Team ${m.nr} ${w.frei ? 'gibt' : 'sperrt'} ${n} Stück${w.frei ? ' wieder frei' : ''}`, {}];
    },
    sagen (m, w) {   // Sprechblase, klappt nach BLASE_MS von selbst zu; ein neuer Text ersetzt den alten
        if (typeof w.text !== 'string') nein('Es fehlt der Text.');
        const text = saeubern(w.text), n = [...text].length;
        if (n > 80) nein(`Eine Sprechblase fasst 80 Zeichen, das sind ${n}.`);
        if (!text) { delete m.blase; return [`Maschine ${m.nr}: Sprechblase zugeklappt`, {}]; }
        m.blase = { text, bis: jetzt + BLASE_MS }; return [`Maschine ${m.nr} sagt: ${text}`, { sichtbar_sekunden: BLASE_MS / 1000 }];
    },
    melden (m, w, regel) {
        const a = finde(w.auftrag), n = w.menge; if (m.auftrag !== a.nummer) nein(`Auftrag ${a.nummer} läuft nicht auf Maschine ${m.nr}.`);
        if (!Number.isInteger(n) || n < 1) nein('Die Menge ist eine ganze Zahl ab 1.');
        if (n > a.hoechst) nein(`Höchstmenge je Vorgang ist ${a.hoechst}, gemeldet wurden ${n}. In mehreren Vorgängen fertigen.`);
        if (m.status !== 'fertig') nein(`Maschine ${m.nr} ist noch nicht fertig (${m.text}).`);
        if (n > m.stueck) nein(`Gefertigt sind nur ${m.stueck} Stück, gemeldet wurden ${n}.`);
        a.ist += n; m.stueck -= n; S.punkte[m.nr - 1] += n; const c = chargeAus(m, a, n, regel);
        const fertig = a.ist >= a.soll;
        if (fertig) { const b = bonVon(a); a.plus = a.frist && jetzt <= a.frist ? a.aufschlag : bonusJetzt(a); b.plus = a.plus; b.entg = Math.max(0, (a.aufschlag || a.bonus || 0) - a.plus); a.frist = a.kunde = 0; buche(a); S.umsatz[m.nr - 1] += erloes(a); a.status = 'erledigt'; a.fertig_um = jetzt; S.fertig[m.nr - 1]++; melde('erledigt', a.nummer, { team: m.nr, auftrag: a.nummer, menge: a.soll, ...(S.spiel === 'gewinn' ? { umsatz: Math.round(erloes(a)), kosten: Math.round(a.kosten || 0) } : {}) }); Object.assign(m, { status: 'frei', text: `Auftrag ${a.nummer} erledigt`, auftrag: 0, stueck: 0 }); }
        else if (m.stueck) m.text = `noch ${m.stueck} Stück melden`; else Object.assign(m, { status: 'bereit', text: 'gerüstet, nächster Vorgang möglich' });
        const nach = fertig && S.liste ? rueckeNach(m.nr) : null;
        zeigeAuftraege(); return [`${n} Stück gemeldet, Auftrag ${a.nummer}: ${a.ist} von ${a.soll}`, { ist: a.ist, soll: a.soll, rest: a.soll - a.ist, ...(c || {}), ...(nach ? { neuer_auftrag: nach } : {}), ...(fertig && S.spiel === 'gewinn' ? { umsatz_euro: erloes(a), ...(a.plus ? { davon_aufschlag_euro: a.plus } : {}), kosten_euro: a.kosten || 0, gewinn_des_teams_euro: gewinn(m.nr) } : {}) }];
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
            if (m.auftrag === x.nummer) { Object.assign(m, { status: 'frei', text: 'bereit für einen Auftrag', auftrag: 0, stueck: 0 }); zeigeMaschine(m); } x.kam = { team: x.maschine, euro: x.kosten || 0 }; x.maschine = nach; }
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
// ---- Die Halle denkt mit (RFC-0166). Eine Regel tut nach einem Ereignis eine feste Sache, mit derselben Funktion wie ein Befehl von Hand.
// anlass: was an einer Maschine zuletzt geschah und noch nicht geprüft ist. Einmal geprüft ist er weg, auch nach einer Ablehnung: kein Kreis. In der Pause bleibt er liegen.
const REGEL = { melden: 'Fertig melden', nachschub: 'Nachschub', abholen: 'Abholen', weitermachen: 'Weitermachen' };
const erlaubt = r => S.regelnan && (r !== 'weitermachen' || S.weiteran), regelAn = (m, r) => erlaubt(r) && !!S.schalter[m.nr - 1][r];
const anstoss = (m, was) => { if (S.regelnan) S.anlass[m.nr - 1] = was; };
const aufMaschine = m => S.auftraege.find(a => a.nummer === m.auftrag), bestellt = (m, art) => S.best.some(o => o.m === m.nr && o.art === art);
const nochZuFertigen = (m, a) => a ? Math.max(0, a.soll - a.ist - m.stueck) : 0;
const naechsterVorgang = (m, a) => !a ? 0 : m.status === 'produktion' ? m.lauf - m.stueck : Math.min(a.hoechst, nochZuFertigen(m, a));
// Nur, was das Team auf dieser Rüstung selbst begonnen hat; nach „Vorgang anhalten“ und solange der Auftrag zum Tausch angeboten ist, nicht.
const darfWeiter = (m, a) => m.status === 'bereit' && !!m.folgt && !!a && a.ist > 0 && nochZuFertigen(m, a) > 0 && !S.angebote.some(o => o.auftrag === a.nummer || o.gegen === a.nummer);
const materialDa = (m, a) => !S.grad || m.ein >= naechsterVorgang(m, a), platzDa = (m, a) => !S.grad || PLATZ - m.aus >= naechsterVorgang(m, a);
const wirdWeiter = m => { const a = aufMaschine(m); return regelAn(m, 'weitermachen') && darfWeiter(m, a) && (S.grad === 1 || ((materialDa(m, a) || bestellt(m, 'bringen')) && (platzDa(m, a) || bestellt(m, 'abholen')))); };     // wer wartet, muss nichts tun
const REGELTUN = {
    melden: (m, a) => m.status === 'fertig' && m.stueck > 0 && a && (() => MASCHINE.melden(m, { auftrag: a.nummer, menge: Math.min(m.stueck, a.hoechst) }, true)),
    // Auch ohne Platz für eine volle Ladung, wenn sonst der nächste Vorgang nicht reicht: Sonst stünde die Maschine für immer.
    nachschub: (m, a) => S.grad > 1 && nochZuFertigen(m, a) > m.ein && (m.ein <= PLATZ - LADUNG || !materialDa(m, a)) && !bestellt(m, 'bringen') && (() => bestelle(m, ['bringen'])),
    abholen: (m, a) => S.grad > 1 && m.aus > 0 && (m.aus >= LADUNG || !platzDa(m, a)) && !bestellt(m, 'abholen') && (() => bestelle(m, ['abholen'])),
    weitermachen: (m, a) => darfWeiter(m, a) && materialDa(m, a) && platzDa(m, a) && (() => MASCHINE.starten(m, {}))
};
const denke = () => { for (const m of S.masch) { const was = S.anlass[m.nr - 1]; if (!was) continue; S.anlass[m.nr - 1] = '';
    for (const r of Object.keys(REGEL)) { const tun = regelAn(m, r) && REGELTUN[r](m, aufMaschine(m)); if (!tun) continue; let ok = true, text;
        try { text = tun()[0]; S.regelzahl[m.nr - 1]++; S.aktiv = jetzt; } catch (e) { if (!e.regel) node.error(e.stack || String(e)); ok = false; text = e.regel ? e.message : 'Interner Fehler, nichts geändert.'; }
        const z = { zeit: jetzt, team: m.nr, ...(S.computer[m.nr - 1] ? { computer: true } : {}), aktion: 'regel', ok, kommando: `Regel „${REGEL[r]}“ (${was}): ${text}`, vorfuehrung: false }; S.log.unshift(z); S.log.length = Math.min(S.log.length, 200); sende('ereignis/logbuch', z);
        S.dirty = S.sichern = S.zaehlneu = true; zeigeMaschine(m); } } };
// ---- Empfehlungen: ein ausgerechneter Satz je Maschine, der mit dem größten Betrag. Feste Worte und Zahlen, nie Text von Personen. Sie tun nichts und verschwinden, wenn sie nicht mehr gelten.
// Dieselbe Schätzung wie dauer() in werkzeuge.py; der Test hält beide zusammen.
const GRIFF = 15, GRIFF_REGEL = 1, RAT_AB = 5, griff = m => regelAn(m, 'melden') && regelAn(m, 'weitermachen') ? GRIFF_REGEL : GRIFF;
const dauer = (x, m, ruesten) => { const n = Math.max(0, x.soll - x.ist - (x.nummer === m.auftrag ? m.stueck : 0)); return (ruesten ? ruestSek(x) : 0) + Math.ceil(n / 2) + griff(m) * Math.max(1, Math.ceil(n / x.hoechst)); };
const empfehlung = m => { if (!S.regelnan || S.spiel !== 'gewinn' || S.pause || zuEnde()) return null; const a = aufMaschine(m), l = [], rest = rundenrest();
    if (S.sonne && a && m.status === 'bereit' && !(S.uhr && S.uhr.nr >= S.uhr.takte)) { const n = naechsterVorgang(m, a), [nun, dann] = S.wetter.arten.map(w => strom(a, n, PREIS[w])), d = dann - nun;
        if (Math.abs(d) >= RAT_AB) l.push({ euro: Math.abs(d), bis: S.wetter.bis, kurz: `${d > 0 ? 'Jetzt starten' : 'Warten'} spart ${Math.abs(d)} € Strom`, text: d > 0 ? `Jetzt starten spart ${d} € Strom gegenüber dem nächsten Abschnitt.` : `Im nächsten Abschnitt kostet der Strom für diesen Vorgang ${-d} € weniger.` }); }
    const x = S.vorzug && S.auftraege.find(y => y.frist && y !== a && (y.status === 'offen' || (y.maschine === m.nr && unterbrochen(y))));
    if (x) { const zeit = (x.frist - jetzt) / 1000, noch = dauer(x, m, true), bleibt = a ? x.aufschlag - ruestSek(a) * RUEST_EURO : 0, r = (euro, kurz, text) => l.push({ euro, bis: x.frist, kurz: `Eilauftrag ${x.nummer} ${kurz}: +${euro} €`, text });
        if (noch <= zeit) { if (!a) r(x.aufschlag, 'schaffbar', `Eilauftrag ${x.nummer} ist in der Frist noch zu schaffen und bringt ${x.aufschlag} € Aufschlag.`);
            else if (dauer(a, m, false) + noch <= zeit) r(x.aufschlag, 'danach', `Nach Auftrag ${a.nummer} reicht die Zeit noch für Eilauftrag ${x.nummer} mit ${x.aufschlag} € Aufschlag.`);
            else if (bleibt >= RAT_AB) r(bleibt, 'vorziehen', `Eilauftrag ${x.nummer} vorziehen bringt ${bleibt} € Vorteil, das neue Rüsten für Auftrag ${a.nummer} ist schon abgezogen.`); } }
    if (a && dauer(a, m, false) * 1000 > rest) { const e = nochZuFertigen(m, a) * STUECK_EURO + stromRest(a, preisJetzt()); l.push({ euro: e, bis: null, kurz: `Auftrag ${a.nummer} wird nicht mehr fertig`, text: `Auftrag ${a.nummer} wird bis zum Rundenende nicht mehr fertig. Weiterfertigen kostet noch etwa ${e} € und bringt keinen Umsatz.` }); }
    return l.sort((p, q) => q.euro - p.euro)[0] || null; };
// Neu gerechnet wird, wenn sich an Maschine, Wetter oder Eilauftrag etwas ändert, sonst alle drei Sekunden: Ein Satz an der Grenze soll nicht flackern.
const berate = () => { if (!S.regelnan) return; const lage = [S.pause, zuEnde(), S.wetter && S.wetter.bis, S.uhr && S.uhr.nr, S.auftraege.filter(a => a.frist).map(a => a.nummer + a.status), ...S.masch.map(m => m.status + m.auftrag), S.schalter].map(x => JSON.stringify(x)).join();
    if (lage === S.ratlage && jetzt - S.ratzeit < 3000) return; S.ratlage = lage; S.ratzeit = jetzt;
    for (const m of S.masch) { const r = empfehlung(m), alt = S.rat[m.nr - 1]; if ((r && r.text) !== (alt && alt.text) || (r && r.bis) !== (alt && alt.bis)) { S.rat[m.nr - 1] = r; zeigeMaschine(m); } } };
const gesperrt = () => new Set([...S.zonen, ...S.sperren.flatMap(x => x.felder)]);      // Gefahrenzonen der Leitung und Sperrflächen der Teams
const nachbarn = i => [i % 20 ? i - 1 : -1, i % 20 < 19 ? i + 1 : -1, i - 20, i < 380 ? i + 20 : -1].filter(x => x >= 0);
// Entfernung jedes Feldes zum nächsten Ziel. Defekte Fahrzeuge und Gefahrenzonen sperren; ab 1000: in einer Zone, von dort geht es nur hinaus.
const karte = ziele => { const d = Array(400).fill(Infinity), zu = gesperrt(), fest = new Set(S.fz.filter(v => v.defekt).map(v => v.ort));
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
            const l = S.best.filter(o => o.f === v.nr); if (kostetFahrt() && l.length) { const e = fahrpreis(l); S.konto[m.nr - 1] += e; S.fahreuro[m.nr - 1] += e; if (l.some(o => o.eil)) S.eilmehr[m.nr - 1] += e - e / EIL; S.fahrten[m.nr - 1]++; zeigeAuftraege(); }
            for (const o of l) { if (o.art === 'bringen') m.ein = Math.min(PLATZ, m.ein + LADUNG); else { m.aus = Math.max(0, m.aus - LADUNG); v.geholt = true; } }
            S.best = S.best.filter(o => o.f !== v.nr); Object.assign(v, { tut: 'zurueck', m: 0 }); anstoss(m, 'Fahrzeug war da'); zeigeMaschine(m); S.sichern = true; }
    }
    for (const o of S.best) if (!o.f) { const v = nimmtMit(o); if (v) { o.f = v.nr; if (o.art === 'bringen') v.bis = Math.max(v.bis, t + ladezeit()); } }
    for (const o of folge()) { if (o.f) continue; const v = S.fz.find(x => x.tut === 'depot' && !x.defekt); if (!v) break;
        if (!erreichbar(o.m)) continue;
        o.f = v.nr; for (const x of S.best) if (x.m === o.m && !x.f) x.f = v.nr;     // beides auf einer Fahrt
        S.eilfolge = S.best.some(x => x.f === v.nr && x.eil) ? S.eilfolge + 1 : 0;
        Object.assign(v, { m: o.m, tut: 'laden', bis: t + (S.best.some(x => x.f === v.nr && x.art === 'bringen') ? ladezeit() : 0) }); }
    for (const v of S.fz) if (v.tut === 'laden' && !v.defekt && t >= v.bis) { const d = karte([HALT[v.m - 1]]), frei = TORE.filter(i => d[i] < 1000 && !S.fz.some(x => x.ort === i)).sort((a, b) => d[a] - d[b]);
        if (frei.length) { Object.assign(v, { ort: frei[0], tor: frei[0], tut: 'hin', seit: t }); } }
    // Vorrang hat, wer am längsten unterwegs ist. Wer im Weg steht, muss zuerst ausweichen (PIBT): kein Zusammenstoß, kein Platztausch, kein Verklemmen.
    const auf = S.fz.filter(v => v.ort >= 0), faehrt = auf.filter(v => !v.defekt && v.tut !== 'dock').sort((a, b) => a.seit - b.seit || a.nr - b.nr), zu = gesperrt(), nach = new Map(), D = new Map();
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
    for (const v of faehrt) { v.ort = nach.get(v); if (v.tut === 'hin' && v.ort === HALT[v.m - 1]) { Object.assign(v, { tut: 'dock', bis: t + ladezeit() }); } }
    S.fneu = S.dirty = true;
};
// ---- Leitung
const zufall = (l, r = Math.random) => l[Math.floor(r() * l.length)], OFFEN_MAX = 12;   // so viele unerledigte Aufträge zugleich
const TEILE = ['Gehäuse G1', 'Welle W20', 'Flansch F8', 'Deckel D4', 'Lager L6', 'Zahnrad Z32', 'Platte P2', 'Buchse B10', 'Kolben K5', 'Ventil V12', 'Hebel H3', 'Ritzel R16', 'Träger T9', 'Rolle R40', 'Nabe N7', 'Spindel S25'];
const wuerfle = n => { const teile = [...TEILE], v = S.vorf;
    return Array.from({ length: n }, () => { const hoechst = zufall(v ? [20, 25, 30] : [20, 25, 30, 40, 50]);   // immer mindestens zwei Vorgänge, der letzte oft kleiner
        return auftrag(S.naechste++, teile.splice(Math.floor(Math.random() * teile.length), 1)[0], hoechst * zufall(v ? v.vorgaenge : [2, 3, 4]) - zufall([0, 0, 5, 10]), hoechst, zufall(['', '', '', KUNDE])); }); };
const WERKSTATT = ['Werkzeugbruch', 'Kühlmittel leer', 'Schutztür offen', 'Sensor verschmutzt', 'Material klemmt'];
// ---- Training (CS 1409): Jedes Team bekommt dieselben Aufträge, für seine Maschine vorgemerkt. Aufträge, Störungen und Wetter folgen allein aus der Nummer der Liste und der Stelle darin:
// Dieselbe Nummer ergibt in jedem Raum dieselbe Runde. Störungen hängen an der gefertigten Menge, nicht an der Uhr, so trifft jede jedes Team an derselben Stelle.
// Wer hier oder bei TEILE und TEILWERTE etwas ändert, ändert alle Listen.
const LISTEN = 9999, JE_TEAM = 6, VERSUCHE_MAX = 12, teamzahl = () => Math.min(6, Number(env.get('TEAMS')) || 6);
const folgeVon = n => () => { n = (n + 0x6D2B79F5) | 0; let t = Math.imul(n ^ n >>> 15, 1 | n); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };     // mulberry32: gleiche Zahl, gleiche Folge
const aufgabe = k => { const teile = [...TEILE], p = folgeVon(S.liste * 1009), r = folgeVon(S.liste * 1009 + k); for (let i = 15; i > 0; i--) { const j = Math.floor(p() * (i + 1)); [teile[i], teile[j]] = [teile[j], teile[i]]; }
    const hoechst = zufall([20, 25, 30, 40, 50], r), soll = hoechst * zufall([2, 3, 4], r) - zufall([0, 0, 5, 10], r); return { teil: teile[(k - 1) % 16], hoechst, soll, ...(r() < .3 ? { stoer: { bei: 5 + Math.floor(r() * (soll - 10)), text: zufall(WERKSTATT, r) } } : {}) }; };
// Die Nummer endet auf das Team: 1023 ist die zweite Aufgabe für Team 3, wenn die Liste bei 1010 beginnt.
const vormerken = (t, n) => Array.from({ length: n }, () => { const k = ++S.platz[t - 1], { teil, soll, hoechst, stoer } = aufgabe(k); S.naechste = Math.max(S.naechste, S.basis + 10 * k);
    return { ...auftrag(S.basis + 10 * (k - 1) + t, teil, soll, hoechst), fuer: t, platz: k, ...(stoer ? { stoer } : {}) }; });
const vormerkenAlle = n => { const l = Array.from({ length: teamzahl() }, (_, i) => vormerken(i + 1, n)); return l[0].flatMap((_, k) => l.map(x => x[k])); };
const unfertig = t => S.auftraege.filter(a => a.fuer === t && a.status !== 'erledigt'), eigene = t => { const l = S.liste ? unfertig(t).map(a => a.nummer) : []; return l.length ? ` Für Team ${t}: ${l.join(', ')}.` : ''; };
// Mit Uhr rückt sofort der nächste nach, damit schnelle Teams nicht warten. Ohne Uhr ist die Liste endlich; sind alle fertig, ist der Versuch zu Ende.
const rueckeNach = t => { if (S.uhr) { const [a] = vormerken(t, 1); S.auftraege.push(a); stutze(); return a.nummer; }
    if (!unfertig(t).length) { S.fertigbei[t - 1] = S.uebzeit; if (!S.auftraege.some(a => a.fuer && a.status !== 'erledigt')) { beendeVersuch('fertig'); notiere(`Training mit Liste ${S.liste}: Alle Teams sind fertig`); } } return null; };
const versuch = ende => ({ liste: S.liste, nr: Math.max(0, ...S.versuche.filter(v => v.liste === S.liste).map(v => v.nr)) + 1, ende, beginn: S.runde, sekunden: Math.round(S.uebzeit / 1000), takte: S.uhr ? S.uhr.takte : 0, je: S.je, spiel: S.spiel, sonne: S.sonne,
    teams: S.punkte.map((stueck, i) => { const b = teambon(i + 1); return { team: i + 1, stueck, auftraege: S.fertig[i], gewinn: gewinn(i + 1), ruesten: b.r, strom: b.s, wartezeit: Math.round(b.leer / 1000), sekunden: S.fertigbei[i] ? Math.round(S.fertigbei[i] / 1000) : null, nachfragen: S.fragen[i], griffe: S.griffe[i], ...(S.comp[i] ? { computer: true } : {}), regeln: Object.keys(REGEL).filter(r => regelAn(S.masch[i], r)).map(r => REGEL[r]) }; }).filter(x => x.stueck || x.gewinn) });
const beendeVersuch = ende => { if (!S.liste || S.vorbei) return; const v = versuch(ende); S.vorbei = true; if (v.teams.some(x => x.stueck)) { S.versuche.push(v); while (S.versuche.length > VERSUCHE_MAX) S.versuche.shift(); } S.dirty = S.sichern = true; zeigeVersuche(); };
const zeigeAlles = () => { S.frisch = false; zeigeVersuche(); zeigeStrategien(); zeigeZaehler(); S.boden = true; S.masch.forEach(zeigeMaschine); zeigeAuftraege(); zeigeAngebote(); zeigeRueckruf(); zeigeWetter(); zeigeFahrzeuge(); };
const leeren = () => { beendeVersuch('abgebrochen'); const { training, versuche, karten, rechnungen, rechnr, computer, compzaehlt, chargen, rueckrufan, chaus, log, gesehen, reihe, demo, pause, naechste, nr, grad, tempo, zonen, fz, spiel, tausch, angebot, sonne, fahrgeld, vorzug, regelnan, weiteran } = S;
    S = Object.assign(neu(), { training, versuche, karten, rechnungen, rechnr, computer, compzaehlt, chargen, rueckrufan, chaus, log, gesehen, reihe, demo, pause, naechste, nr, grad, tempo, zonen, spiel, tausch, angebot, sonne, fahrgeld, vorzug, regelnan, weiteran, wetter: sonne ? neuesWetter() : null, fz: flotte(fz.length), start: 0 }); flow.set('S', S); };
// Die Zeit des Wetters steht in der Pause und nach einem Neustart: Dann rückt das Ende des Abschnitts mit.
const laufeWetter = () => { const w = S.wetter, lange = jetzt - w.tick; w.tick = jetzt; if (S.uhr) return;     // dann wechselt es mit dem Takt
    if (S.pause || lange > 3000) { w.bis += lange; if (!S.pause) zeigeWetter(); return; }
    if (jetzt >= w.bis) { wechsle(w); S.sichern = true; zeigeWetter(); zeigeAuftraege(); } };
const stutze = () => { while (S.auftraege.length > (S.liste ? 60 : 40)) S.auftraege.splice(S.auftraege.findIndex(a => a.status === 'erledigt'), 1); };
const dazu = l => { S.auftraege.push(...l); stutze(); zeigeAuftraege(); };
const notiere = text => { const z = { zeit: jetzt, team: 0, aktion: 'halle', ok: true, kommando: text, vorfuehrung: false }; S.log.unshift(z); S.log.length = Math.min(S.log.length, 200); S.dirty = S.sichern = true; sende('ereignis/logbuch', z); };
// Eilaufträge: höchstens einer liegt mit laufender Frist offen. Ein neuer räumt abgelaufene weg, die niemand angefangen hat.
const liegtEilig = () => S.auftraege.find(a => a.status === 'offen' && a.frist);
const wirfEin = () => { const weg = a => a.verpasst && a.status === 'offen' && !a.ist; if (S.auftraege.filter(a => a.status !== 'erledigt' && !weg(a)).length >= (S.vorf ? 2 * OFFEN_MAX : OFFEN_MAX)) return null;
    S.auftraege = S.auftraege.filter(a => !weg(a)); const [a] = wuerfle(1); a.hinweis = ''; a.frist = jetzt + Math.min(rundenrest(), EIL_GRUND_MS + 2000 * Math.round(ruestSek(a) + a.soll / 2)); a.aufschlag = Math.round(grundpreis(a) * EIL_PLUS);
    S.eilab = jetzt + 150000 + Math.random() * 60000; dazu([a]); return a; };
const eiltext = a => `Eilauftrag ${a.nummer}: ${a.soll} × ${a.material}, ${a.aufschlag} € Aufschlag`;
// In der Pause und nach einem Neustart rücken alle Fristen mit. Von selbst kommt ein Eilauftrag nur, solange Teams spielen.
const laufeEil = () => { const lange = jetzt - S.eiltick, l = S.auftraege.filter(a => a.frist), k = S.auftraege.filter(a => a.kunde); S.eiltick = jetzt;
    if (S.pause || lange > 3000) { for (const a of l) a.frist += lange; for (const a of k) a.kunde += lange; if (S.eilab) S.eilab += lange; if (!S.pause && l.length + k.length) zeigeAuftraege(); return; }
    const wartet = S.auftraege.filter(a => a.hinweis === KUNDE && a.bonus === undefined && a.status !== 'erledigt'), satt = k.filter(a => jetzt >= a.kunde);
    for (const a of wartet) Object.assign(a, { bonus: Math.round(grundpreis(a) * KUNDE_PLUS), kunde: jetzt + KUNDE_MS }); for (const a of satt) a.kunde = 0; if (wartet.length + satt.length) { S.sichern = true; zeigeAuftraege(); }
    for (const a of l) if (jetzt > a.frist) { a.frist = 0; a.verpasst = true; notiere(`Auftrag ${a.nummer}: Frist abgelaufen, normaler Umsatz`); zeigeAuftraege(); }
    if (S.uhr || S.vorf || jetzt - S.aktiv >= AKTIV_MS) return;     // mit Uhr kommt er in jedem zweiten Takt
    if (!S.eilab) S.eilab = jetzt + 60000 + Math.random() * 30000;
    if (jetzt >= S.eilab && !liegtEilig()) { const a = wirfEin(); if (a) notiere(eiltext(a)); else S.eilab = jetzt + 30000; } };
const laufeUhr = () => { const u = S.uhr, lange = jetzt - u.tick; u.tick = jetzt; if (S.pause || lange > 3000) { u.bis += lange; if (S.sonne) S.wetter.bis = u.bis; if (!S.pause) { zeigeHalle(); if (S.sonne) zeigeWetter(); } return; }
    if (jetzt < u.bis) return;
    if (u.nr >= u.takte) { u.aus = true; beendeVersuch('fertig'); for (const a of S.auftraege) { a.kunde = 0; if (a.frist) { a.frist = 0; a.verpasst = true; } } if (S.angebote.length) { S.angebote = []; zeigeAngebote(); }
        notiere('Die Runde ist zu Ende'); melde('runde_zu_ende', u.takte, { teams: S.punkte.slice(0, Math.min(6, Number(env.get('TEAMS')) || 6)).map((stueck, i) => ({ team: i + 1, auftraege: S.fertig[i], stueck, ...(S.computer[i] ? { computer: true } : {}), ...(S.spiel === 'gewinn' ? { gewinn: Math.round(gewinn(i + 1)) } : {}) })) }); zeigeAuftraege(); if (S.sonne) zeigeWetter(); zeigeHalle(); return; }
    u.nr++; u.bis += WETTER_MS; if (S.sonne) { wechsle(S.wetter); S.wetter.bis = u.bis; S.wetter.tick = jetzt; zeigeWetter(); }
    const l = S.auftraege.filter(a => a.status !== 'erledigt'), rest = u.takte - u.nr, neue = Math.min(u.offen - l.filter(a => a.status === 'offen').length, OFFEN_MAX - 1 - l.length);     // einer bleibt für den Eilauftrag frei
    if (rest >= 1 && neue > 0 && !S.liste) { const n = wuerfle(neue); dazu(n); notiere(`Neue Aufträge: ${n.map(a => a.nummer).join(', ')}`); }
    if (S.vorzug && u.nr % 2 === 0 && rest >= 2 && !liegtEilig()) { const a = wirfEin(); if (a) notiere(eiltext(a)); }
    if (rest === 1) notiere('Noch zwei Takte bis zum Ende der Runde'); if (!rest) notiere('Letzter Takt'); S.sichern = true; zeigeAuftraege(); zeigeHalle(); };
// ---- Vorführung: eine Runde, die nach 2, 5 oder 15 Minuten mit lauter fertigen Aufträgen endet. Was getan wird, entscheidet vorfuehrung.js; hier stehen Zeitplan und Geschwindigkeit.
// Jede Maschine bekommt je Abschnitt einen Auftrag. Sie fertigt so schnell, dass sie am Ende des Abschnitts fertig ist; wer auf ein Fahrzeug warten musste, holt auf.
const VORF = { 2: { je: 3, vorgaenge: [2], tempo: 4, lade: 1500 }, 5: { je: 5, vorgaenge: [2, 3], tempo: 3, lade: 2500 }, 15: { je: 10, vorgaenge: [2, 3], tempo: 3, lade: 3000 } }, VORF_BILD_MS = 20000, GRIFF_MS = 1800;
const anfangVorf = (m, k) => S.vorf.beginn + 1500 + (m - 1) * S.vorf.versatz + k * S.vorf.abschnitt;
const dranVorf = m => Math.max(S.vorf.dran[m - 1], Math.floor((jetzt - anfangVorf(m, 0)) / S.vorf.abschnitt + .4));      // wer zu spät ist, lässt einen Abschnitt aus
const planeVorf = (m, ms) => { const v = S.vorf, k = dranVorf(m.nr); v.dran[m.nr - 1] = k + 1; m.ziel = Math.max(jetzt + 9000, Math.min(v.ende - 4000, anfangVorf(m.nr, k + 1) - 1000)); return Math.min(ms, v.abschnitt / 5, (m.ziel - jetzt) / 4); };
const taktVorf = (m, a) => { const n = a.soll - a.ist; return Math.min(700, Math.max(60, (m.ziel - jetzt - Math.ceil(n / a.hoechst) * GRIFF_MS) / n)); };
const fuehreVor = (minuten, schleife) => { leeren(); const p = VORF[minuten], teams = Math.min(6, Number(env.get('TEAMS')) || 6), je = S.grad === 3 ? Math.ceil(p.je * .6) : p.je, versatz = Math.min(1500, minuten * 400);
    Object.assign(S, { demo: true, pause: false, uhr: null, vorf: { ...p, je, minuten, schleife, teams, nr: jetzt, tick: jetzt, beginn: jetzt, ende: jetzt + minuten * 60000, versatz, abschnitt: (minuten * 60000 - 6000 - (teams - 1) * versatz) / je, dran: Array(6).fill(0), aus: 0 } });
    if (S.regelnan) for (const m of S.masch) if (m.nr % 2) for (const r of Object.keys(REGEL)) if (erlaubt(r)) S.schalter[m.nr - 1][r] = jetzt;     // die Hälfte mit Regeln, damit man beides sieht
    S.auftraege = wuerfle(Math.min(OFFEN_MAX, je * teams)); zeigeAlles(); zeigeHalle(); };
const laufeVorf = () => { const v = S.vorf, lange = jetzt - v.tick; v.tick = jetzt; if (S.pause || lange > 3000) { v.beginn += lange; v.ende += lange; if (v.aus) v.aus += lange; for (const m of S.masch) if (m.ziel) m.ziel += lange; return; }
    if (v.aus) { if (v.schleife && jetzt - v.aus >= VORF_BILD_MS) fuehreVor(v.minuten, true); return; }
    const offen = S.auftraege.filter(a => a.status === 'offen').length, braucht = S.masch.slice(0, v.teams).reduce((n, m) => n + Math.max(0, v.je - dranVorf(m.nr)), 0);
    if (offen < braucht && offen <= OFFEN_ZIEL) dazu(wuerfle(Math.min(braucht, OFFEN_MAX) - offen));
    if (!braucht && S.auftraege.every(a => a.status === 'erledigt')) { v.aus = jetzt; notiere('Alle Aufträge sind fertig'); zeigeHalle(); } };
const trainiere = (je, takte, liste, dazuda) => {
    if (je > JE_TEAM) nein(`Im Training liegen je Team 1 bis ${JE_TEAM} Aufträge bereit.`); if (S.grad) nein('Training mit gleichen Aufträgen geht nur ohne Fahrzeuge.');
    if (dazuda) { if (S.vorbei) nein('Der Versuch ist zu Ende. Zuerst eine neue Runde würfeln.'); const voll = Array.from({ length: teamzahl() }, (_, i) => unfertig(i + 1).length); if (Math.max(...voll) + je > JE_TEAM) nein(`Höchstens ${JE_TEAM} unerledigte Aufträge je Team, jetzt sind es bis zu ${Math.max(...voll)}.`);
        const l = vormerkenAlle(je); S.fertigbei.fill(0); dazu(l); return [`Für jedes Team ${je === 1 ? 'ein weiterer Auftrag' : `${je} weitere Aufträge`} aus Liste ${S.liste}`, { auftraege: l.map(a => a.nummer) }]; }
    S.vorf = null; leeren(); S.demo = false; Object.assign(S, { liste: liste || 1 + Math.floor(Math.random() * LISTEN), je, basis: Math.ceil(S.naechste / 10) * 10 });
    S.rechnungen = S.rechnungen.map(j => j && !j.fertig && j.listen.includes(S.liste) ? null : j);     // die Liste wird jetzt gespielt, ihre Lösung verrät niemand
    if (takte) S.uhr = { takte, nr: 1, bis: jetzt + WETTER_MS, tick: jetzt, aus: false, offen: 0 }; if (S.sonne) S.wetter = neuesWetter();
    S.auftraege = vormerkenAlle(je); zeigeAlles(); zeigeHalle();
    return [`Training mit Liste ${S.liste}: jedes Team bekommt ${je === 1 ? 'denselben Auftrag' : `dieselben ${je} Aufträge`}${takte ? `, ${takte} Takte` : ''}`, { liste: S.liste, versuch: versuch('').nr, auftraege: S.auftraege.map(a => a.nummer) }]; };
const WAHL = ['reihe', 'umsatz', 'gewinn', 'minute', 'ruesten'], WARTEN = ['nie', 'wolken', 'immer'], DENKT = [3, 8, 15], KARTEN_MAX = 3, LISTEN_JE_RECHNUNG = 10;
const kartenname = n => typeof n === 'string' && /^[\p{L}\d][\p{L}\d .\-]{0,23}$/u.test(n) && n === n.trim() ? n : nein('Der Name einer Strategiekarte hat 1 bis 24 Zeichen: Buchstaben, Ziffern, Leerzeichen, Punkt und Bindestrich.');
// Was ein Team von der Halle sehen kann, und nur das: Der Computerspieler kennt keine künftigen Aufträge, keine Störungen und nichts hinter dem sicheren nächsten Wetter.
const karteVon = w => { if (!WAHL.includes(w.wahl) || !WARTEN.includes(w.warten) || !DENKT.includes(w.denkt) || !Array.isArray(w.regeln) || !w.regeln.every(r => ['melden', 'weitermachen'].includes(r))) nein('Die Strategiekarte ist unvollständig.');
    return { name: kartenname(w.name), wahl: w.wahl, regeln: [...new Set(w.regeln)].sort(), warten: w.warten, denkt: w.denkt }; };
const sichtVon = t => { const m = S.masch[t - 1], p = preisJetzt(), w = S.sonne ? S.wetter : null, a = S.auftraege.find(x => x.nummer === m.auftrag), preis = x => ({ sekunden: (x.soll - x.ist) / 2, vorgaenge: Math.ceil((x.soll - x.ist) / x.hoechst) });
    return { jetzt, rest: rundenrest(), preis: p, naechster: w ? PREIS[w.arten[1]] : 0, wechsel: w ? w.bis - jetzt : 0, m: { status: m.status, auftrag: m.auftrag, stueck: m.stueck, ist: a ? a.ist : 0, offen: a ? preis(a) : null },
        offen: S.auftraege.filter(x => x.status === 'offen' && x.fuer === t).map(x => { const o = preis(x), r = ruestSek(x); return { nummer: x.nummer, umsatz: grundpreis(x), gewinn: grundpreis(x) - r * RUEST_EURO - x.soll * STUECK_EURO - stromRest(x, p), ruesten: r, vorgaenge: o.vorgaenge, sekunden: r + o.sekunden }; }) }; };
// ---- Computerspieler live (RFC-0169 Stufe 2): Er sitzt an einer Maschine und schickt dieselben Befehle wie ein Mensch; das besorgt verteiler.js nach jedem Takt.
// Steht er auf, bleibt die Maschine, wie sie ist, auch mit ihren Regeln.
const zeigeComputer = () => { S.masch.forEach(zeigeMaschine); zeigeAuftraege(); zeigeStrategien(); zeigeHalle(); S.sichern = true; };
const LEITUNG = {
    computer (w) {   // welche Maschinen frei sind, weiß die App; hier nur: ein Computer, eine Karte
        if (!S.training) nein('Computerspieler gibt es nur im Training mit gleichen Aufträgen.'); if (S.demo || S.vorf) nein('Die Vorführung läuft. Zuerst beenden.');
        if (!Number.isInteger(w.team) || w.team < 1 || w.team > teamzahl()) nein('Diese Maschine gibt es in diesem Raum nicht.'); const karte = karteVon(w.karte && typeof w.karte === 'object' ? w.karte : {}), von = [1, 2, 3, 4, 5, 6].includes(w.von) ? w.von : 0;
        S.computer[w.team - 1] = { karte, von, runde: 0, g: {} }; zeigeComputer(); return [`Ein Computer spielt an Maschine ${w.team} mit`, {}];
    },
    computer_weg (w) {   // team 0: alle
        const l = S.computer.flatMap((c, i) => c && (w.team === 0 || w.team === i + 1) ? [i + 1] : []); if (!l.length) nein(w.team === 0 ? 'Gerade spielt kein Computer mit.' : 'An dieser Maschine spielt kein Computer.');
        for (const t of l) S.computer[t - 1] = null; zeigeComputer(); return [w.mensch === true ? `Ein Mensch übernimmt Maschine ${l[0]} vom Computer` : `Kein Computer mehr an Maschine ${l.join(', ')}`, { maschinen: l }];
    },
    computer_zaehlt (w) {
        if (typeof w.an !== 'boolean') nein('Rangliste: an ist true oder false.'); S.compzaehlt = w.an; zeigeComputer(); return [`Computer zählen in der Rangliste ${w.an ? 'mit' : 'nicht mit'}`, {}];
    },
    rueckruf (w) {   // Welche Charge wen trifft, weiß die App. Was davon noch in den Lagern oder ungemeldet an den Maschinen liegt, tauscht die Halle aus: Betroffen ist nur, was schon gemeldet ist.
        if (!S.rueckrufan) nein('Rückrufe gibt es nur, wenn „Chargenführung und Rückruf“ eingeschaltet ist.'); if (S.demo || S.vorf) nein('In einer Vorführung gibt es keinen Rückruf.'); if (zuEnde()) nein('Die Runde ist zu Ende. Zuerst eine neue Runde würfeln.');
        if (ruecklaeuft()) nein('Ein Rückruf läuft schon. Danach geht der nächste.'); if (rundenrest() < RUECKRUF_MS + 10000) nein('Die Runde dauert keine zwei Minuten mehr, für einen Rückruf ist es zu spät.');
        if (w.runde !== S.runde) nein('Diese Materialcharge gehört zu einem früheren Spiel.'); const nr = ganzzahl(w.nr, 'Der Rückruf'), los = ganzzahl(w.los, 'Die Materialcharge');
        if (!/^M-\d{8,9}-\d{2,6}$/.test(w.nummer) || !['R', 'K'].includes(w.art) || ![w.material, w.lieferant].every(x => typeof x === 'string' && /^[\p{L} ]{2,30}$/u.test(x))) nein('Der Rückruf ist unvollständig.');
        if (S.lose[w.art] && S.lose[w.art].nr === los) S.lose[w.art] = null;
        for (const m of S.masch) if (dabei(m) || m.auftrag) { gleicheAn(m); for (const l of [m.lose[w.art], m.verb[w.art]]) { const n = summe(l.filter(x => x.l === los)); if (n) l.splice(0, l.length, ...l.filter(x => x.l !== los), ...ausLos(w.art, n)); } }
        S.rueckruf = { nr, los, nummer: w.nummer, material: w.material, lieferant: w.lieferant, beginn: jetzt, bis: jetzt + RUECKRUF_MS, tick: jetzt, ende: false, ergebnis: null }; zeigeRueckruf();
        return [`Rückruf: ${w.lieferant} ruft ${w.material} ${w.nummer} zurück`, { frist_sekunden: RUECKRUF_MS / 1000 }];
    },
    rueckruf_abrechnen (w) {   // kommt von der App, nachdem die Frist zu Ende ist; zweimal geschickt, einmal gebucht
        const r = S.rueckruf; if (!r || r.nr !== w.nr) nein('Diesen Rückruf gibt es nicht mehr.'); if (r.ergebnis) return ['Rückruf ist schon abgerechnet', {}]; if (!r.ende) nein('Die Frist läuft noch.');
        const F = ['team', 'betroffen', 'gesperrt', 'umsonst', 'verpasst', 'euro'], l = Array.isArray(w.teams) ? w.teams : []; if (!l.length || l.length > 6 || !l.every(x => x && F.every(f => Number.isInteger(x[f]) && x[f] >= 0 && x[f] < 1e7) && x.team >= 1 && x.team <= 6) || new Set(l.map(x => x.team)).size !== l.length) nein('Die Abrechnung ist unvollständig.');
        r.ergebnis = l.map(x => Object.fromEntries(F.map(f => [f, x[f]]))); r.zeigen = jetzt + RUECKBILD_MS; for (const x of r.ergebnis) { S.konto[x.team - 1] += x.euro; S.rueckeuro[x.team - 1] += x.euro; } zeigeRueckruf(); zeigeAuftraege();
        return [`Rückruf ${r.nummer} ist abgerechnet`, {}];
    },
    eilauftrag () {
        if (zuEnde()) nein('Die Runde ist zu Ende. Zuerst eine neue Runde würfeln.');
        if (!S.vorzug) nein('Eilaufträge gibt es nur, wenn „Vorziehen und Eilaufträge“ eingeschaltet ist.');
        const da = liegtEilig(); if (da) nein(`Eilauftrag ${da.nummer} liegt noch offen. Höchstens einer zugleich.`);
        const a = wirfEin() || nein(`Höchstens ${OFFEN_MAX} unerledigte Aufträge zugleich.`); return [eiltext(a), { auftrag: a.nummer }];
    },
    wuerfeln (w) {   // dazu: weitere Aufträge in die laufende Runde; sonst neue Runde mit leerer Halle
        if (!Number.isInteger(w.anzahl) || w.anzahl < 1 || w.anzahl > OFFEN_MAX) nein(`Die Anzahl ist eine ganze Zahl von 1 bis ${OFFEN_MAX}.`);
        const takte = w.takte ?? 0; if (!TAKTE.includes(takte)) nein('Eine Runde hat 10, 20 oder 30 Takte oder 0 für ohne Uhr.'); if (w.dazu && zuEnde()) nein('Die Runde ist zu Ende. Zuerst eine neue Runde würfeln.');
        const liste = w.liste ?? 0; if (!Number.isInteger(liste) || liste < 0 || liste > LISTEN) nein(`Die Nummer der Liste ist eine ganze Zahl von 1 bis ${LISTEN}.`); if (liste && (!S.training || w.dazu)) nein('Eine Liste gibt es nur bei einer neuen Runde mit „Gleiche Aufträge für alle“.');
        if (S.training && !(w.dazu && !S.liste)) return trainiere(w.anzahl, takte, liste, w.dazu);
        if (w.dazu) { const offen = S.auftraege.filter(a => a.status !== 'erledigt').length;
            if (offen + w.anzahl > OFFEN_MAX) nein(`Höchstens ${OFFEN_MAX} unerledigte Aufträge zugleich, jetzt sind es ${offen}.`);
            const n = wuerfle(w.anzahl); dazu(n);
            return [`Neue Aufträge: ${n.map(a => a.nummer).join(', ')}`, { auftraege: n.map(a => a.nummer) }]; }
        S.vorf = null; leeren(); S.demo = false; if (takte) { S.uhr = { takte, nr: 1, bis: jetzt + WETTER_MS, tick: jetzt, aus: false, offen: Math.min(OFFEN_ZIEL, w.anzahl) }; if (S.sonne) S.wetter.bis = S.uhr.bis; } S.auftraege = wuerfle(w.anzahl); zeigeAlles(); zeigeHalle();
        return [`Neue Runde mit ${w.anzahl} ${w.anzahl === 1 ? 'Auftrag' : 'Aufträgen'}${takte ? `, ${takte} Takte` : ''}`, { auftraege: S.auftraege.map(a => a.nummer) }];
    },
    pause (w) {
        if (typeof w.an !== 'boolean') nein('Pause: an ist true oder false.');
        if (S.sonne && w.an !== S.pause) laufeWetter(); if (S.vorzug && w.an !== S.pause) laufeEil(); if (S.uhr && !S.uhr.aus && w.an !== S.pause) laufeUhr(); if (S.rueckruf && w.an !== S.pause) laufeRueckruf(); S.pause = w.an; if (S.rueckruf) zeigeRueckruf(); if (S.vorzug) zeigeAuftraege(); S.dirty = true; zeigeHalle(); if (S.sonne) zeigeWetter(); return [w.an ? 'Pause: Die Halle nimmt keine Befehle an' : 'Es geht weiter', {}];
    },
    freigeben (w) {   // hilft einem Team, das feststeckt; Ungemeldetes verfällt
        const m = S.masch[w.maschine - 1] || nein('Maschinen heißen 1 bis 6.'), a = S.auftraege.find(x => x.nummer === m.auftrag); if (a) { if ((m.vor ? m.vor.status : m.status) === 'produktion') kosteStueck(a, m.stueck, m.strom || 0); loslassen(a); }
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
        const regelnan = w.regeln ?? false, weiteran = w.weitermachen ?? false; if (typeof regelnan !== 'boolean' || typeof weiteran !== 'boolean') nein('Regeln und Weitermachen: true oder false.');
        const chargen = w.chargen ?? false; if (typeof chargen !== 'boolean') nein('Chargen: true oder false.');
        const rueckrufan = w.rueckruf ?? false; if (typeof rueckrufan !== 'boolean') nein('Chargenführung und Rückruf: true oder false.'); if (rueckrufan && (!chargen || w.rangliste !== 'gewinn')) nein('Chargenführung und Rückruf geht nur mit „Chargen“ und wenn die Rangliste nach Gewinn zählt.');
        const training = w.training ?? false; if (typeof training !== 'boolean') nein('Gleiche Aufträge für alle: true oder false.'); if (training && (w.tausch || vorzug || rueckrufan)) nein('„Gleiche Aufträge für alle“ geht nicht mit Tauschen, Eilaufträgen oder Rückruf: Jedes Team arbeitet für sich.');
        if (!rueckrufan && ruecklaeuft()) nein('Ein Rückruf läuft noch. Erst nach der Abrechnung ausschalten.');
        if (weiteran && !regelnan) nein('„Weitermachen“ geht nur zusammen mit „Regeln und Empfehlungen“.');
        if (!training) S.computer = Array(6).fill(null);
        if (!fahrgeld) for (const o of S.best) delete o.eil;
        for (const s of S.schalter) for (const r of Object.keys(s)) if (!regelnan || (r === 'weitermachen' && !weiteran)) delete s[r];     // ein Schalter stoppt alle, und Wiedereinschalten weckt keine alte Regel
        const anders = regelnan !== S.regelnan || weiteran !== S.weiteran || rueckrufan !== S.rueckrufan; if (rueckrufan !== S.rueckrufan) S.fuehrung.fill('keine'); if (!regelnan) { S.anlass.fill(''); S.rat.fill(null); }
        if (vorzug !== S.vorzug) { S.eilab = 0; S.eiltick = jetzt; if (!vorzug) for (const a of S.auftraege) { for (const f of ['frist', 'aufschlag', 'verpasst', 'kunde', 'bonus']) if (a.status !== 'erledigt') delete a[f]; } }
        if (!training && S.liste) { beendeVersuch('abgebrochen'); S.liste = 0; for (const a of S.auftraege) { delete a.fuer; delete a.platz; delete a.stoer; } zeigeVersuche(); }     // die Aufträge sind dann für alle da
        if (!chargen) for (const m of S.masch) delete m.marke;
        Object.assign(S, { training, chargen, rueckrufan, regelnan, weiteran, fahrgeld, vorzug, spiel: w.rangliste, tausch: w.tausch, angebote: w.tausch ? S.angebote : [], sonne, wetter: sonne ? S.wetter || neuesWetter() : null }); if (anders) S.masch.forEach(zeigeMaschine); zeigeAuftraege(); zeigeAngebote(); zeigeRueckruf(); zeigeWetter(); zeigeFahrzeuge(); zeigeHalle();
        return [`Rangliste nach ${S.spiel === 'gewinn' ? 'Gewinn' : 'Stück'}, Tauschen ${S.tausch ? 'an' : 'aus'}, Strom und Sonne ${S.sonne ? 'an' : 'aus'}, Fahrten ${S.fahrgeld ? 'kosten Geld' : 'kostenlos'}${S.fahrgeld && S.grad < 2 ? ' (wirkt, sobald Fahrzeuge auf Bestellung fahren)' : ''}, Vorziehen und Eilaufträge ${S.vorzug ? 'an' : 'aus'}, Regeln und Empfehlungen ${S.regelnan ? S.weiteran ? 'an, auch Weitermachen' : 'an' : 'aus'}${S.chargen ? ', Chargen an' : ''}${S.rueckrufan ? ', Chargenführung und Rückruf an' : ''}${S.training ? ', gleiche Aufträge für alle ab der nächsten neuen Runde' : ''}`, {}];
    },
    boden_leeren () { S.f.fill('0'); S.m.fill('a'); S.kg = {}; S.sperren = []; S.boden = S.dirty = true; zeigeFahrzeuge(); return ['Boden geleert: Farben, Gewichte und Sperrflächen der Teams', {}]; },
    stoerung (w) {   // Maschine 0: eine, die gerade arbeitet
        const m = w.maschine === 0 ? zufall(S.masch.filter(x => ['ruesten', 'produktion'].includes(x.status))) || nein('Gerade arbeitet keine Maschine.') : S.masch[w.maschine - 1] || nein('Maschinen heißen 1 bis 6.'); if (m.status === 'stoerung') nein(`Maschine ${m.nr} ist schon gestört.`);
        if (m.status === 'produktion' && m.lief) m.lief.stoer++; m.wartet = ''; m.vor = { status: m.status, text: m.text, rest: (m.bis || jetzt) - jetzt, lief: jetzt - (m.start || jetzt) };
        Object.assign(m, { status: 'stoerung', text: kurz(saeubern(w.text || ''), 60) || zufall(WERKSTATT) }); zeigeMaschine(m); return [`Störung an Maschine ${m.nr}: ${m.text}`, {}];
    },
    fahrzeuge (w) {   // Grad 0 ohne, 1 Automatik, 2 auf Zuruf, 3 knapp; Lager und Bestellungen beginnen von vorn, Aufträge und Punkte bleiben
        if (![0, 1, 2, 3].includes(w.grad)) nein('Der Schwierigkeitsgrad ist 0, 1, 2 oder 3.'); if (w.grad && S.training) nein('Training mit gleichen Aufträgen geht nur ohne Fahrzeuge.'); const n = w.grad === 3 ? w.anzahl ?? 3 : w.grad ? 4 : 0;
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
        for (const i of l) if (w.an) z.add(i); else z.delete(i); S.zonen = [...z].sort((a, b) => a - b); if (!w.an) S.sperren = S.sperren.filter(x => !x.felder.some(i => l.includes(i))); S.dirty = true; zeigeFahrzeuge();
        const weg = w.an ? [1, 2, 3, 4, 5, 6].filter(m => !erreichbar(m)) : [];
        return [`Gefahrenzone ${w.bereich.toUpperCase()} ${w.an ? 'gesperrt' : 'aufgehoben'}${weg.length ? `. Kein Fahrzeug erreicht mehr Maschine ${weg.join(', ')}` : ''}`, { felder: l.length, nicht_erreichbar: weg }];
    },
    zuruecksetzen () { if (S.vorf) { fuehreVor(S.vorf.minuten, S.vorf.schleife); return ['Vorführung beginnt von vorn', {}]; } leeren(); zeigeAlles(); zeigeHalle(); return ['Halle zurückgesetzt', {}]; },
    vorfuehrung (w) {   // aus = Runde beginnt: ohne Reste der künstlichen Befehle
        if (typeof w.an !== 'boolean') nein('Vorführung: an ist true oder false.');
if (!w.an) { leeren(); S.demo = false; zeigeAlles(); zeigeHalle(); return ['Vorführung beendet, Halle zurückgesetzt', {}]; }
        const minuten = w.minuten ?? 5; if (!Object.hasOwn(VORF, minuten)) nein('Eine Vorführung dauert 2, 5 oder 15 Minuten.'); fuehreVor(Number(minuten), w.schleife !== false);
        return [`Vorführung läuft, ${minuten} Minuten${S.vorf.schleife ? ', danach von vorn' : ''}`, { minuten: Number(minuten) }];
    }
};

// Aufs Bild kommt, was noch zu tun ist: offene als Karten, angefangene als Minikarten an ihrer Maschine.
const bildAuftraege = () => S.auftraege.filter(a => a.status !== 'erledigt').map(auftragsbild).map(({ bon, kam, ...a }) => a);
if (msg.sicht) return sichtVon(msg.sicht);
if (msg.rechnung) { const x = msg.rechnung, j = S.rechnungen[x.team - 1]; if (!j || j.nr !== x.nr || j.fertig) return null;      // Fortschritt und Ergebnis der Simulation
    j.n = x.n; if (x.werte) Object.assign(j, { fertig: true, werte: x.werte, fehler: !!x.fehler }); if (x.werte) S.sichern = true; zeigeStrategien(); return [aus, null, null, null]; }
if (msg.takt) {
    if (S.frisch) { if (S.start) { S.auftraege = wuerfle(S.start); S.start = 0; S.sichern = true; } zeigeAlles(); }
    if (S.demo && !S.vorf) fuehreVor(5, true); if (S.vorf) laufeVorf();
    if (S.uhr && !S.uhr.aus) laufeUhr();
    if (!(jetzt - S.puls < 5000)) zeigeHalle();
    for (const m of S.masch) {
        if (m.blase && jetzt >= m.blase.bis) { delete m.blase; zeigeMaschine(m); }
        if (zuEnde()) continue;     // alles bleibt stehen, damit sich der Stand am Ende nicht mehr ändert
        if (m.marke && jetzt >= m.marke.bis) { delete m.marke; S.dirty = true; }
        if (dabei(m) || m.auftrag) gleicheAn(m);
        if (m.status === 'ruesten' && jetzt >= m.bis) { if (m.ruest) m.ruest.bis = jetzt; Object.assign(m, { status: 'bereit', text: 'gerüstet, bereit zum Start' }); anstoss(m, 'gerüstet'); zeigeMaschine(m); }
        if (m.status === 'produktion') { let n = Math.min(m.lauf, Math.floor((jetzt - m.start) / (m.takt || STUECK_MS))), wartet = '';
            if (S.grad) { const kann = m.stueck + Math.min(m.ein, PLATZ - m.aus);     // ohne Material oder Platz steht die Zeit der Maschine still
                if (n > kann || (m.wartet && kann === m.stueck)) { n = kann; m.start = jetzt - n * (m.takt || STUECK_MS); wartet = m.aus + n - m.stueck >= PLATZ ? 'platz' : 'material'; }
                m.ein -= n - m.stueck; m.aus += n - m.stueck; }
            verbrauche(m, n - m.stueck); if (m.lief) { if (wartet && m.lief.t) m.lief.warte += Math.min(1000, jetzt - m.lief.t); m.lief.t = jetzt; }
            const text = wartet === 'platz' ? 'wartet: Fertiglager voll' : wartet ? 'wartet: kein Material' : `fertigt ${m.lauf} Stück`;
            if (wartet && wartet !== m.wartet) anstoss(m, wartet === 'platz' ? 'Fertiglager voll' : 'Material leer');
            if (n !== m.stueck || text !== m.text) { Object.assign(m, { stueck: n, wartet, text }); if (n >= m.lauf) { if (m.lief) m.lief.bis = jetzt; Object.assign(m, { status: 'fertig', wartet: '', text: `${n} Stück fertig, bitte melden` }); anstoss(m, 'Vorgang fertig'); const a = S.auftraege.find(x => x.nummer === m.auftrag); if (a) { kosteStueck(a, n, m.strom || 0); zeigeAuftraege(); } } zeigeMaschine(m); } }
    }
    if (S.liste && !zuEnde()) for (const m of S.masch) { const a = m.status === 'produktion' && aufMaschine(m); if (a && a.stoer && a.ist + m.stueck >= a.stoer.bei) { const { text } = a.stoer; delete a.stoer; notiere(LEITUNG.stoerung({ maschine: m.nr, text })[0]); } }
    const dt = S.pause || zuEnde() ? 0 : Math.min(1000, Math.max(0, jetzt - (S.tick || jetzt))); S.tick = jetzt;
    if (dt && S.liste && !S.vorbei) S.uebzeit += dt;
    if (dt) for (const m of S.masch) { const wo = ['bereit', 'fertig'].includes(m.status) ? 'leer' : m.status === 'produktion' && m.wartet ? 'halt' : '', a = wo && S.auftraege.find(x => x.nummer === m.auftrag); if (a) bonVon(a)[wo] += dt; }
    if (S.sonne) laufeWetter();
    if (S.vorzug && !zuEnde()) laufeEil(); if (S.rueckruf) laufeRueckruf();
    // Angebote verfallen nach ihrer Zeit, oder wenn einer der Aufträge nicht mehr dem Team gehört
    const gilt = o => jetzt < o.bis && [[o.auftrag, o.von], [o.gegen, o.an]].every(([n, t]) => !n || S.auftraege.some(a => a.nummer === n && a.status === 'in Arbeit' && a.maschine === t));
    if (!S.angebote.every(gilt)) { S.angebote = S.angebote.filter(gilt); zeigeAngebote(); }
    if (S.grad && !zuEnde()) { const takt = 1000 / tempo(); if (!(jetzt - S.schlag < 3000)) S.schlag = jetzt - takt;     // nach einem Neustart weiter, nicht nachholen
        while (jetzt - S.schlag >= takt) { S.schlag += takt; schlag(S.schlag); }
        if (S.fneu && !(jetzt - S.fzeit < 1000)) zeigeFahrzeuge(); }
    if (S.regelnan && !S.pause && !zuEnde()) denke(); if (!STUMM) berate(); if (S.zaehlneu && !(jetzt - S.zaehlzeit < 1000)) zeigeZaehler();
    for (const x of S.chaus.filter(x => jetzt - x.t >= NOCHMAL_MS).slice(0, 20)) { x.t = jetzt; sende('ereignis/charge', x.c); }
    zeigeBoden();
    const bild = S.dirty && !STUMM ? { payload: { f: S.f.join(''), m: S.m.join(''), kg: S.kg, maschinen: S.masch.map(m => m.marke ? { ...maschinenbild(m), marke: m.marke } : maschinenbild(m)), auftraege: bildAuftraege(), punkte: S.punkte, fertig: S.fertig, spiel: S.spiel, gewinn: S.punkte.map((_, i) => gewinn(i + 1)), angebote: S.angebote, rueckruf: rueckrufbild(), wetter: wetterbild(), uhr: uhrbild(), compzaehlt: S.compzaehlt, uebung: S.liste ? { liste: S.liste, versuch: S.vorbei ? 0 : versuch('').nr, platz: S.platz } : null, ende: !!(S.vorf && S.vorf.aus) || (S.vorbei && !S.uhr), fahrzeuge: fahrzeugbild(), pause: S.pause, regeln: S.regelnan, zaehler: { nachfragen: S.fragen, regeln: S.regelzahl }, log: S.log.slice(0, 16) } } : null;
    S.dirty = false; let stand = null;   // höchstens 200 ms nach einem Befehl; was die Zeit allein ändert, rechnet der nächste Takt nach
    if (S.sichern && !STUMM) { S.sichern = false; S.nr++; stand = { filename: datei(S.nr % 2), payload: JSON.stringify(S) }; }
    // Von jedem gehaltenen Thema nur der letzte Stand: Wer auf die Maschine wartet, sieht nie das „fertig“, das eine Regel im selben Takt schon gemeldet hat.
    const letzte = new Map(); aus.forEach((x, i) => { if (x.retain) letzte.set(x.topic, i); });
    return [aus.filter((x, i) => !x.retain || letzte.get(x.topic) === i), bild, null, stand];
}

// ---- Befehl
let b = msg.payload; try { if (typeof b !== 'object' || Buffer.isBuffer(b)) b = JSON.parse(String(b)); } catch (e) { b = null; }
// Die App meldet jeden lesenden Aufruf eines Teams: nur eine Zahl für die Anzeige, ohne Antwort und ohne Logbuch.
if (msg.topic === P + 'befehl/nachfrage') { if (!msg.retain && b && [1, 2, 3, 4, 5, 6].includes(b.team) && !zuEnde()) { S.fragen[b.team - 1]++; S.dirty = S.zaehlneu = true; } return null; }
// Die App hat Chargen in ihrer Akte. marke: Nummer und Code der neuesten, für die Anzeige an der Maschine.
if (msg.topic === P + 'befehl/quittung') { if (msg.retain || !b || !Array.isArray(b.ids)) return null;
    S.chaus = S.chaus.filter(x => !b.ids.includes(x.c.id)); S.sichern = true; const k = b.marke, m = k && S.masch[k.maschine - 1];
    if (m && S.chargen && /^C-\d{8,9}-\d{1,6}-\d{2,3}$/.test(k.nummer) && Number.isInteger(k.seite) && k.seite > 0 && k.seite < 200 && typeof k.pfad === 'string' && k.pfad.length < 12000 && /^[Mhvz\d -]*$/.test(k.pfad)) { m.marke = { nummer: k.nummer, seite: k.seite, pfad: k.pfad, bis: jetzt + MARKE_MS }; S.dirty = true; }
    return null; }
if (msg.retain || !b || typeof b !== 'object' || !/^[\w-]{1,64}$/.test(b.id || '')) { node.warn('Befehl ohne gültige Form verworfen'); return null; }
if (Object.hasOwn(S.gesehen, b.id)) { sende(antwortthema(b.team), { id: b.id, ...S.gesehen[b.id] }); return [aus, null, null, null]; }   // jede id wirkt nur einmal
const [art, nr] = msg.topic.slice((P + 'befehl/').length).split('/'), w = b.werte && typeof b.werte === 'object' ? b.werte : {}, team = Number(b.team), leitung = team === 0;
const ANLASS = { ruesten: 'Auftrag gewählt', melden: 'Menge gemeldet', anhalten: 'Vorgang angehalten', beheben: 'Störung behoben', regel: 'Regel eingeschaltet' };
const tafeln = { boden: BODEN, gewicht: GEWICHT, maschine: MASCHINE, leitung: LEITUNG, tausch: TAUSCH }, tafelVon = art => Object.hasOwn(tafeln, art) ? tafeln[art] : {};
const STILL = ['strategie', 'strategie_weg', 'durchrechnen'];      // geht jederzeit und steht nicht im Logbuch: Die Karte ist Sache des Teams
let erg; const griff1 = !leitung && art === 'maschine' && ['starten', 'melden'].includes(b.aktion), griffe1 = S.griffe[team - 1];
try {
    if (!Number.isInteger(team) || team < 0 || team > 6 || b.team === null || b.team === '') nein('Kein Team angegeben.');
    const tun = typeof b.aktion === 'string' && Object.hasOwn(tafelVon(art), b.aktion) ? tafelVon(art)[b.aktion] : nein('Diese Aktion gibt es nicht.');
    if (!leitung && !msg.computer && S.computer[team - 1]) { S.computer[team - 1] = null; notiere(`Ein Mensch übernimmt Maschine ${team} vom Computer`); zeigeComputer(); }      // msg.computer setzt nur verteiler.js, über MQTT kommt es nicht
    if (zuEnde() && !leitung && !['sagen', ...STILL].includes(b.aktion)) nein('Die Runde ist zu Ende. Nichts ausgeführt; die Leitung beginnt eine neue.');
    if (S.pause && !leitung && !['sagen', 'regel', 'fuehren', ...STILL].includes(b.aktion)) nein('Pause: Die Leitung hat die Halle angehalten. Nichts ausgeführt; warten, bis es weitergeht.');
    let r; if (griff1) S.griffe[team - 1]++;      // vorher: Der letzte Handgriff beendet vielleicht den Versuch
    if (art === 'maschine') { const m = S.masch[Number(nr) - 1] || nein('Maschinen heißen 1 bis 6.');
        if (!leitung && team !== m.nr) nein(`Team ${team} bedient nur Maschine ${team}.`); r = tun(m, w); if (ANLASS[b.aktion]) anstoss(m, ANLASS[b.aktion]); zeigeMaschine(m); }
    else { if (art === 'leitung' && !leitung) nein('Das darf nur die Leitung.'); if (art === 'tausch' && (leitung || !S.tausch)) nein(leitung ? 'Tauschen können nur Teams.' : 'Tauschen ist in diesem Raum ausgeschaltet. Die Leitung schaltet es ein.'); r = tun(w, team); }
    if (msg.computer) S.comp[team - 1] = true; if (!leitung) S.aktiv = jetzt; erg = { ok: true, text: r[0], werte: r[1] };
} catch (e) { if (griff1 && griffe1 !== undefined) S.griffe[team - 1] = griffe1; if (!e.regel) node.error(e.stack || String(e)); erg = { ok: false, text: e.regel ? e.message : 'Interner Fehler, nichts geändert.', werte: {} }; }
S.gesehen[b.id] = erg; S.reihe.push(b.id); if (S.reihe.length > 300) delete S.gesehen[S.reihe.shift()];
const zeile = { zeit: jetzt, team, aktion: typeof b.aktion === 'string' && Object.hasOwn(tafelVon(art), b.aktion) ? b.aktion : 'unbekannt', ok: erg.ok, kommando: erg.text, vorfuehrung: b.person === 'Vorführung', ...(S.computer[team - 1] ? { computer: true } : {}) };
const still = STILL.includes(b.aktion); if (!still) { S.log.unshift(zeile); S.log.length = Math.min(S.log.length, 200); } S.dirty = S.sichern = true;
zeigeBoden(); if (!still) sende('ereignis/logbuch', zeile); sende(antwortthema(team), { id: b.id, ...erg });   // Antwort zuletzt: wer danach liest, sieht schon die Wirkung
return [aus, null, null, null];
