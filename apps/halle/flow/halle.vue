<template>
  <div class="halle"><div v-if="d.unbekannt || !code" class="sperre"><b>{{ code ? 'Diesen Bildschirm-Link gibt es nicht mehr.' : 'Hier fehlt der Raum.' }}</b><span>Den Link zeigt die Leitung in der Hallen-App unter „Zugänge“.</span></div>
    <section v-for="r in [['oben', masch.slice(0, 3)], ['unten', masch.slice(3)]]" :key="r[0]" :class="['reihe', r[0]]"><div v-for="m in r[1]" :key="m.nr" :class="['maschine', 's-' + m.status, { unbesetzt: m.nr > teams, wartet: m.wartet, 'mit-marke': m.marke }]"><svg v-if="m.marke" class="marke" viewBox="0 0 100 100" shape-rendering="crispEdges"><rect width="100" height="100" fill="#fff"/><path :d="m.marke.pfad" :transform="`scale(${100 / (m.marke.seite + 6)}) translate(3 3.5)`" stroke="#000"/></svg><transition name="blase"><div v-if="m.blase" :key="m.blase_nr" class="blase">{{ m.blase }}</div></transition>
      <div class="minis"><div v-for="a in minis(m)" :key="a.nummer" :class="['mini', 'z-' + a.z]"><svg viewBox="-50 -50 100 100" class="polar"><circle r="48" class="rund"/><path v-for="(k, i) in a.karte" :key="k.art" :d="stueck(i, k.sterne)" :class="k.zaehlt ? 'a-' + k.art : 'a-grau'"/></svg>
        <div><b>{{ a.nummer }}</b><span>{{ a.wort }}</span><i class="strich"><u :style="{ width: anteil(a.ist, a.soll) }"></u></i><span>{{ a.ist }} / {{ a.soll }}</span></div></div><span v-if="!minis(m).length" class="leer">kein angefangener Auftrag</span></div>
      <div class="rumpf"><div class="bau" v-html="bau"></div><div class="daten"><div class="kopf"><b>Maschine {{ m.nr }}<i v-if="m.regeln && m.regeln.length" class="regeln">{{ m.regeln.length }} {{ m.regeln.length > 1 ? 'Regeln' : 'Regel' }}</i></b><span class="status">{{ m.nr > teams ? 'nicht besetzt' : m.wartet ? 'wartet' : worte[m.status] }}</span></div><div v-if="m.marke && !m.wartet && m.status !== 'stoerung'" class="text charge">{{ m.marke.nummer }}</div><div v-else-if="m.rat && !m.wartet && m.status !== 'stoerung'" class="text rat">💡 {{ m.rat.kurz }}</div><div v-else class="text">{{ m.text }}</div>
        <div v-if="grad" class="lager"><span>Material</span><i><b :class="{ knapp: m.lager.material <= 20 }" :style="{ width: anteil(m.lager.material, m.lager.platz) }"></b></i><span>Fertig</span><i><b class="fertig" :class="{ knapp: m.lager.fertigteile >= m.lager.platz - 20 }" :style="{ width: anteil(m.lager.fertigteile, m.lager.platz) }"></b></i></div>
        <div class="balken"><i :style="{ width: anteil(m.ist, m.soll) }"></i><i class="offen" :style="{ width: anteil(m.ungemeldet, m.soll) }"></i></div>
        <div class="menge"><span>{{ m.auftrag ? m.material + ' · ' + m.ist + ' von ' + m.soll : '–' }}</span><span v-if="m.ungemeldet">+{{ m.ungemeldet }} gefertigt</span></div></div></div></div></section>
    <section class="mitte">
      <div class="tafel auftraege"><h2 class="paar"><span>Offene Aufträge</span><span v-if="offene.length > 6" class="stapel">+{{ offene.length - 6 }} weitere im Stapel</span></h2><p v-if="!offene.length" class="leer">Alle Aufträge sind vergeben.</p>
        <div class="karten"><div v-for="a in offene.slice(0, 6)" :key="a.nummer" :class="['karte', { eilig: a.eil }]"><div class="kk"><b>{{ a.nummer }}</b><span v-if="a.eil" class="eilt">⏱ {{ frist(a.eil) }} · +{{ euro(a.eil.aufschlag) }}</span><span v-else-if="a.kunde" class="eilt kunde">Kunde · +{{ euro(bonus(a.kunde)) }}</span><span>{{ a.material }}</span></div>
          <div class="km"><div class="kl"><svg viewBox="-50 -50 100 100" class="polar"><circle r="48" class="rund"/><path v-for="(k, i) in a.karte" :key="k.art" :d="stueck(i, k.sterne)" :class="k.zaehlt ? 'a-' + k.art : 'a-grau'"/></svg><span><b>{{ a.soll }}</b> Stück</span><span class="klein">{{ a.ist ? a.ist + ' gemeldet' : 'höchstens ' + a.hoechst }}</span></div>
            <div class="kr"><div v-for="k in a.karte" :key="k.art" :class="['kz', k.zaehlt ? 'a-' + k.art : 'a-grau']"><span>{{ k.name }}</span><span class="st"><b>{{ '★'.repeat(k.sterne) }}</b>{{ '★'.repeat(5 - k.sterne) }}</span><span class="wert">{{ k.wert || '–' }}</span></div></div></div></div></div></div>
      <svg viewBox="-1 -1 21.3 21.3" class="boden"><rect x="0" y="0" width="20" height="20" fill="#11161c"/>
        <text v-for="i in 20" :key="'s' + i" :x="i - .5" y="-.35" class="achse">{{ String.fromCharCode(64 + i) }}</text><text v-for="i in 20" :key="'z' + i" x="-.5" :y="i - .33" class="achse">{{ i }}</text>
        <g v-for="g in gewichte" :key="g.n"><rect :x="g.x + .1" :y="g.y + .2" width=".8" height=".6" rx=".12" fill="#cfd8dc"/><text :x="g.x + .5" :y="g.y + .64" class="kg">{{ g.kg }}</text></g>
        <g v-if="zonen.length" class="zonen"><g v-for="z in zonen" :key="z.n"><rect :x="z.x + .06" :y="z.y + .06" width=".88" height=".88" rx=".1"/><path :d="`M${z.x + .5} ${z.y + .2}l.32 .56h-.64z`"/><text :x="z.x + .5" :y="z.y + .7">!</text></g></g>
        <g ref="kanten"></g>
        <g v-for="(p, i) in sperren" :key="'p' + i" class="sperrung"><rect v-for="z in p.felder" :key="z.n" :x="z.x" :y="z.y" width="1" height="1"/><path :d="p.rand"/><text :x="p.felder[0].x + .5" :y="p.felder[0].y + .68">T{{ p.team }}</text></g>
        <g v-if="grad" class="halt"><text v-for="(h, i) in halt" :key="i" :x="h[0]" :y="h[1]" v-show="i < teams">M{{ i + 1 }}</text></g>
        <g v-for="f in fahrzeuge" :key="'f' + f.nr" :class="['fz', { weg: !f.feld, defekt: f.status === 'defekt', steht: f.status === 'kein Weg' }]" :style="{ transform: `translate(${f.x}px, ${f.y}px)`, transitionDuration: (1 / fz.tempo + .1) + 's' }">
          <rect x=".08" y=".16" width=".84" height=".68" rx=".16" class="wagen"/><rect v-if="f.ladung" x=".2" y=".26" width=".6" height=".48" rx=".06" :class="f.ladung"/><text x=".5" y=".66">{{ f.nr }}</text></g></svg>
      <transition name="blase"><div v-if="d.pause && !(rundenuhr && rundenuhr.aus)" class="pause">Pause</div></transition>
      <transition name="blase"><div v-if="d.ende || rundenuhr && rundenuhr.aus" class="ende"><h2>Runde beendet</h2><div v-for="r in rang" :key="r.team" :class="'p' + r.platz"><span>{{ { 1: '🥇', 2: '🥈', 3: '🥉' }[r.platz] || r.platz + '.' }}</span><b>Team {{ r.team }}</b><span>{{ geld ? euro(r.gewinn) : r.punkte + ' Stück' }}</span></div></div></transition>
      <transition name="blase"><div v-if="ruf && !ruf.ende && jetzt - ruf.beginn < 9000 && !d.pause" class="ende rufgross"><h2>⚠ Rückruf</h2><p>{{ ruf.lieferant }} ruft {{ ruf.material }} zurück</p><b>{{ ruf.nummer }}</b><p>Zwei Minuten, um betroffene Chargen zu sperren.</p></div></transition>
      <transition name="blase"><div v-if="ruf && ruf.ergebnis && jetzt < ruf.zeigen && !(rundenuhr && rundenuhr.aus)" class="ende rufgross ergebnis"><h2>Rückruf {{ ruf.nummer }}</h2><div class="rk"><span>Stück</span><span>betroffen</span><span>gesperrt</span><span>umsonst</span><span>verpasst</span><span>Kosten</span></div><div v-for="r in ruf.ergebnis.slice(0, teams)" :key="r.team"><b>Team {{ r.team }}</b><span>{{ r.betroffen }}</span><span>{{ r.gesperrt }}</span><span>{{ r.umsonst }}</span><span :class="{ minus: r.verpasst }">{{ r.verpasst }}</span><b>{{ euro(r.euro) }}</b></div></div></transition>
      <div class="tafel legende"><h2 class="raum">{{ d.titel }}</h2>
        <div v-if="wetter" :class="['wetter', 'w-' + wetter[0].art]"><div class="wjetzt"><span class="wbild">{{ wetter[0].bild }}</span><div><b>{{ wetter[0].preis }} € je kWh</b><span>{{ wetter[0].art }}, {{ d.wetter.steht === null ? 'noch ' + wrest + ' s' : 'steht' }}</span></div></div>
          <div class="wdann"><div v-for="(w, i) in wetter.slice(1)" :key="i" :class="{ vielleicht: i }"><span>{{ w.bild }}{{ i ? '?' : '' }}</span><b>{{ w.preis }} €</b></div></div></div><template v-if="!grad"><h2>Karte lesen</h2><p v-for="k in arten" :key="k.art" :class="k.zaehlt ? 'a-' + k.art : 'a-grau'"><i class="feld"></i>{{ k.name }}<span v-if="!k.zaehlt"> zählt noch nicht</span></p><p class="klein">Großes Feld, viele Sterne: viel davon. Nicht: besser.</p></template>
        <template v-if="!(grad && wetter && d.angebote.length)"><h2>Rahmen</h2><p><i class="punkt gruen"></i>läuft <i class="punkt gelb"></i>rüstet <i class="punkt rot"></i>Störung</p></template><p v-if="!grad || !d.angebote.length" class="klein">Blau: fertig, bitte melden. Gestrichelt: unterbrochen, die gemeldete Menge bleibt.</p>
        <template v-if="d.angebote.length"><h2>Tauschangebote</h2><p v-for="o in d.angebote.slice(0, 3)" :key="'o' + o.nr" class="angebot">{{ o.auftrag }} → Team {{ o.an }}{{ o.gegen ? ' gegen ' + o.gegen : '' }}</p><p v-if="d.angebote.length > 3" class="klein">und {{ d.angebote.length - 3 }} weitere</p></template>
        <template v-if="grad"><h2>Fahrzeuge{{ grad === 1 ? ' fahren von selbst' : wetter ? '' : ' auf Bestellung' }}</h2><p><i class="kiste material"></i>Material <i class="kiste fertigteile"></i>Fertigteile</p><p v-if="zonen.length" class="warn">Rot gefüllt: Gefahrenzone</p><p v-if="sperren.length" class="warn">Rot umrandet: gesperrt</p>
          <p v-for="f in fahrzeuge.filter(f => ['defekt', 'kein Weg'].includes(f.status))" :key="'d' + f.nr" class="warn">Fahrzeug {{ f.nr }}: {{ f.status === 'defekt' ? 'außer Betrieb' : 'kein freier Weg' }}</p>
          <template v-if="grad > 1"><h2>Bestellungen{{ fz.preise ? ' ab ' + fz.preise.einfach + ' €' : '' }}</h2><p v-if="!fz.bestellungen.length">keine offen</p><p v-for="b in fz.bestellungen.slice(0, bmax)" :key="b.maschine + b.art"><span v-if="b.eil">⚡</span>Maschine {{ b.maschine }}: {{ b.art }}{{ b.fahrzeug ? ' (F' + b.fahrzeug + ')' : '' }}</p><p v-if="fz.bestellungen.length > bmax">und {{ fz.bestellungen.length - bmax }} weitere</p></template></template></div>
    </section>
    <aside class="tafel logbuch"><div v-if="rundenuhr" :class="['uhr', { schluss: rundenuhr.takte - rundenuhr.nr < 2 }]"><div><span>Takt {{ rundenuhr.nr }} von {{ rundenuhr.takte }}</span><b>{{ rundenuhr.aus ? 'Ende' : frist(rundenuhr) }}</b></div><i><u :style="{ width: anteil(rundenuhr.aus ? rundenuhr.takte : rundenuhr.nr - 1, rundenuhr.takte) }"></u></i></div><div v-if="ruf && !ruf.ergebnis" class="uhr ruf"><div><span>⚠ Rückruf</span><b>{{ ruf.ende ? 'Ende' : frist(ruf) }}</b></div><p>{{ ruf.lieferant }}: {{ ruf.material }}</p><p>{{ ruf.nummer }}</p></div><h2>Logbuch</h2><div class="liste"><div v-for="l in d.log" :key="l.zeit + l.kommando" :class="['zeile', { nein: !l.ok }]">
        <div class="klein">{{ uhr(l.zeit) }} · {{ l.team ? 'Team ' + l.team : 'Leitung' }}{{ l.ok ? '' : ' · abgelehnt' }}</div><div>{{ l.kommando }}</div></div></div>
      <h2>Rangliste{{ geld ? ' nach Gewinn' : '' }}</h2><p v-if="geld" class="klein">Umsatz fertiger Aufträge minus Kosten</p><div class="rang"><div v-for="r in rang" :key="r.team"><span>{{ r.platz }}. Team {{ r.team }}</span><span v-if="geld"><b :class="{ minus: r.gewinn < 0 }">{{ euro(r.gewinn) }}</b> · {{ r.fertig }} fertig</span><span v-else><b>{{ r.punkte }}</b> Stück · {{ r.fertig }} fertig</span></div></div>
      <div v-if="zaehler || d.rueckruf.an" class="zaehler" :style="{ gridTemplateColumns: `auto repeat(${teams}, minmax(0, 1fr))` }"><span>Team</span><b v-for="n in teams" :key="'t' + n">{{ n }}</b><template v-if="zaehler"><span>Nachfragen</span><b v-for="n in teams" :key="'n' + n">{{ zaehler.nachfragen[n - 1] }}</b></template><template v-if="zaehler && d.regeln"><span>Regeln</span><b v-for="n in teams" :key="'r' + n">{{ zaehler.regeln[n - 1] }}</b></template><template v-if="d.rueckruf.an"><span>Chargen</span><b v-for="n in teams" :key="'c' + n">{{ { auftrag: 'A', meldung: 'M' }[(masch[n - 1] || {}).fuehrung] || '–' }}</b></template></div><p v-if="d.rueckruf.an" class="klein">Chargen geführt: A je Auftrag, M je Meldung</p></aside>
  </div>
</template>
<script>
export default {
  data () {
    return { bild: null, nun: Date.now(), versatz: 0, halt: [[3.5, .64], [10.5, .64], [17.5, .64], [3.5, 19.64], [10.5, 19.64], [17.5, 19.64]], code: new URLSearchParams(location.search).get('raum') || '', worte: { frei: 'frei', ruesten: 'Rüsten', bereit: 'gerüstet', produktion: 'Produktion', fertig: 'fertig', stoerung: 'Störung' },
      bau: `<svg viewBox="0 0 120 100"><rect x="6" y="26" width="92" height="66" rx="7" fill="#455a64"/><rect x="6" y="26" width="92" height="12" rx="6" fill="#607d8b"/>
<rect x="14" y="43" width="56" height="38" rx="3" fill="#0d1318" stroke="#90a4ae" stroke-width="2"/><rect x="38" y="43" width="9" height="13" fill="#90a4ae"/><g class="spindel"><path d="M37 56h11l-3 8h-5z" fill="#eceff1"/><path d="M42.5 56v8" stroke="#455a64" stroke-width="2"/></g>
<rect x="26" y="68" width="33" height="8" fill="#b0bec5"/><rect x="19" y="76" width="46" height="4" fill="#78909c"/><rect x="76" y="45" width="16" height="13" rx="2" fill="#4fc3f7" opacity=".8"/><circle cx="80" cy="66" r="2.6" fill="#eceff1"/><circle cx="88" cy="66" r="2.6" fill="#ef5350"/>
<rect x="12" y="92" width="14" height="5" fill="#263238"/><rect x="78" y="92" width="14" height="5" fill="#263238"/><rect x="106" y="34" width="3" height="58" fill="#78909c"/>
<circle class="l-rot" cx="107.5" cy="9" r="6.5"/><circle class="l-gelb" cx="107.5" cy="23" r="6.5"/><circle class="l-gruen" cx="107.5" cy="37" r="6.5"/></svg>` }
  },
  computed: {
    wetter () { const w = this.d.wetter; return w && w.an ? w.arten.map(art => ({ art, preis: w.preise[art], bild: { sonnig: '☀️', wolkig: '⛅', bedeckt: '☁️' }[art] })) : null },
    wrest () { return Math.max(0, Math.ceil((this.d.wetter.bis - this.nun - this.versatz) / 1000)) },
    zaehler () { const z = this.d.zaehler; return z && (this.d.regeln || z.nachfragen.some(n => n)) ? z : null },   // wer oft nachfragt, soll es sehen; für die Rangliste zählt es nicht
    ruf () { return this.d.rueckruf.ruf || null }, jetzt () { return this.nun + this.versatz },
    rundenuhr () { const u = this.d.uhr; return u && u.an ? u : null },
    d () { return { ...this.leer(), ...this.bild } },
    masch () { return this.d.maschinen },
    geld () { return this.d.spiel === 'gewinn' },
    bmax () { return Math.max(1, (this.d.angebote.length ? 2 : 5) - (this.wetter ? 3 : 0)) },   // Angebote und Bestellungen teilen sich die Legende
    teams () { return this.d.teams || 6 },
    offene () { return this.d.auftraege.filter(a => a.status === 'offen').sort((a, b) => !!b.eil - !!a.eil) },   // der Eilauftrag liegt vorn
    arten () { return (this.d.auftraege[0] || { karte: [] }).karte },
    gewichte () { return Object.entries(this.d.kg).map(([n, kg]) => ({ n, kg, x: n.charCodeAt(0) - 65, y: Number(n.slice(1)) - 1 })) },
    fz () { return this.d.fahrzeuge || { grad: 0, tempo: 2, zonen: [], fahrzeuge: [], bestellungen: [] } }, grad () { return this.fz.grad },
    fahrzeuge () { return this.fz.fahrzeuge.map(f => ({ ...f, ...(f.feld ? this.ort(f.feld) : { x: 20, y: this.ort(f.tor).y }) })) }, zonen () { return this.fz.zonen.map(n => ({ n, ...this.ort(n) })) },
    sperren () { return (this.fz.sperren || []).map(p => { const drin = new Set(p.felder), l = p.felder.map(n => ({ n, ...this.ort(n) })), da = (x, y) => drin.has(String.fromCharCode(65 + x) + (y + 1))
      return { team: p.team, felder: l, rand: l.map(({ x, y }) => (da(x, y - 1) ? '' : `M${x} ${y}h1`) + (da(x, y + 1) ? '' : `M${x} ${y + 1}h1`) + (da(x - 1, y) ? '' : `M${x} ${y}v1`) + (da(x + 1, y) ? '' : `M${x + 1} ${y}v1`)).join('') } }) },
    rang () { return this.d.punkte.map((punkte, i) => ({ team: i + 1, punkte, fertig: this.d.fertig[i], gewinn: (this.d.gewinn || [])[i] || 0 })).slice(0, this.teams).map(r => ({ ...r, wert: this.geld ? r.gewinn : r.punkte })).sort((a, b) => b.wert - a.wert || b.fertig - a.fertig || a.team - b.team)
      .map((r, i, l) => { const v = l[i - 1]; r.platz = v && v.wert === r.wert && v.fertig === r.fertig ? v.platz : i + 1; return r }) }
  },
  created () { this.nimm() },
  mounted () {
    const g = this.$refs.kanten; this.linien = []; this.alt = { f: '', m: '' }
    for (let k = 0; k < 840; k++) {
      const l = document.createElementNS('http://www.w3.org/2000/svg', 'line'), w = k < 420, i = w ? k : k - 420, z = Math.floor(i / (w ? 20 : 21)), s = i % (w ? 20 : 21)
      const p = w ? [s + 0.08, z, s + 0.92, z] : [s, z + 0.08, s, z + 0.92]; ['x1', 'y1', 'x2', 'y2'].forEach((a, n) => l.setAttribute(a, p[n]))
      l.setAttribute('class', 'k f0'); g.appendChild(l); this.linien.push(l)
    }
    this.male(); this.melde(); this.uhrwerk = setInterval(this.melde, 2000); this.sekunde = setInterval(() => { this.nun = Date.now() }, 500)
  },
  unmounted () { clearInterval(this.uhrwerk); clearInterval(this.sekunde) },
  watch: { msg () { if (!this.nimm()) return; this.nun = Date.now(); if (this.d.zeit) this.versatz = this.d.zeit - this.nun; this.male() } },
  methods: {
    nimm () { // Das Dashboard reicht verschachtelte Listen eines fremden Browsers ungeprüft an alle weiter. Gültig ist nur, was der Flow an diesen Schirm richtet (_client); sonst bleibt das letzte Bild.
      const m = this.msg, p = m && !Array.isArray(m) && m._client && m.payload
      if (!p || !(Array.isArray(p.maschinen) || p.unbekannt)) return false
      this.bild = p; return true },
    stueck (i, n) { // Feld i von fünf im Polardiagramm, so weit hinaus wie die Zahl der Sterne
      const r = n * 9.4, p = w => `${(r * Math.cos(w)).toFixed(1)} ${(r * Math.sin(w)).toFixed(1)}`, w = (72 * i - 126) * Math.PI / 180
      return `M0 0L${p(w)}A${r} ${r} 0 0 1 ${p(w + 72 * Math.PI / 180)}Z` },
    minis (m) { // zuerst der Auftrag auf der Maschine, dann die unterbrochenen
      const z = m.wartet ? ['gelb', 'wartet'] : { ruesten: ['gelb', '⚙ rüstet'], bereit: ['gelb', 'gerüstet'], produktion: ['gruen', '▶ läuft'], fertig: ['blau', '✔ melden'], stoerung: ['rot', '⚠ Störung'] }[m.status] || ['pause', '']
      return this.d.auftraege.filter(a => a.maschine === m.nr).sort((a, b) => (b.nummer === m.auftrag) - (a.nummer === m.auftrag) || a.nummer - b.nummer)
        .map(a => a.nummer === m.auftrag ? { ...a, z: z[0], wort: a.eil ? '⏱ ' + this.frist(a.eil) : z[1] } : { ...a, z: 'pause', wort: (o => o ? '⇄ T' + o.an : a.eil ? '⏱ ' + this.frist(a.eil) : 'Pause')(this.d.angebote.find(o => o.auftrag === a.nummer)) }) },
    ort (n) { return { x: n.charCodeAt(0) - 65, y: Number(n.slice(1)) - 1 } },
    melde () { if (this.code) this.send({ anzeige: this.code }) },
    leer () { return { rueckruf: {}, maschinen: [], auftraege: [], angebote: [], log: [], kg: {}, punkte: [], fertig: [] } },
    frist (e) { const s = Math.max(0, Math.ceil((e.steht ?? e.bis - this.nun - this.versatz) / 1000)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') },
    bonus (k) { return Math.round(k.bonus * Math.max(0, k.steht ?? k.bis - this.nun - this.versatz) / k.dauer) },
    anteil (a, b) { return (b ? Math.min(100, 100 * a / b) : 0) + '%' },
    euro (n) { return n.toLocaleString('de-DE').replace('-', '−') + ' €' },
    uhr (t) { return new Date(t).toLocaleTimeString('de-DE') },
    male () { // immer das ganze Bild, gezeichnet wird nur der Unterschied
      const { f, m } = this.d; if (!f || !this.linien) return
      for (let k = 0; k < 840; k++) if (f[k] !== this.alt.f[k] || m[k] !== this.alt.m[k]) this.linien[k].setAttribute('class', 'k f' + f[k] + ' m' + m[k])
      this.alt = { f, m }
    }
  }
}
</script>
<style>
.halle { position: fixed; inset: 0; z-index: 2000; box-sizing: border-box; padding: 1.2vh; background: #0b0f13; color: #eceff1; display: grid; gap: 1.2vh; grid-template: 20.5vh minmax(0, 1fr) 20.5vh / minmax(0, 1fr) 16.5vw; font-size: 1.55vh; line-height: 1.3; overflow: hidden }
.halle h2 { font-size: 1.8vh; margin: 0 0 .7vh; color: #90caf9 } .halle .klein { font-size: 1.35vh; color: #b0bec5 } .halle p { margin: 0 0 .8vh }
.halle .reihe { grid-column: 1; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1.2vh } .halle .oben { grid-row: 1 } .halle .unten { grid-row: 3 }
.halle .maschine { position: relative; background: #182028; border-radius: 1vh; border-left: .7vh solid #546e7a; display: flex; flex-direction: column; gap: .7vh; padding: 1vh; min-width: 0 }
.halle .rumpf { flex: 1; min-height: 0; display: flex; gap: 1vh }
.halle .s-produktion { border-color: #43a047 } .halle .s-ruesten, .halle .s-bereit { border-color: #fdd835 } .halle .s-stoerung { border-color: #e53935; background: #3a1a1c } .halle .s-fertig { border-color: #4fc3f7 }
.halle .bau { flex: 0 0 11.5vh } .halle .bau svg { width: 100%; height: 100% } .halle .daten { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between }
.halle .kopf { display: flex; justify-content: space-between; font-size: 2vh } .halle .status { font-weight: 700 } .halle .text { white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
.halle .balken { height: 1.3vh; background: #37474f; border-radius: 1vh; overflow: hidden; display: flex } .halle .balken i { background: #43a047; transition: width .3s } .halle .balken i.offen { background: #4fc3f7 }
.halle .lager { display: flex; align-items: center; gap: .6vh; font-size: 1.35vh; color: #b0bec5 } .halle .lager i { flex: 1; height: 1.1vh; background: #37474f; border-radius: .3vh; overflow: hidden } .halle .lager b { display: block; height: 100%; background: #ffb74d; transition: width .4s } .halle .lager b.fertig { background: #81d4fa } .halle .lager b.knapp { background: #ff5b55 }
.halle .maschine.wartet { border-color: #fdd835; background: #2f2a14 } .halle .wartet .text { color: #ffe93b; font-weight: 700 } .halle .maschine.wartet .bau .l-gruen { fill: #263238 } .halle .maschine.wartet .bau .l-gelb { fill: #ffe93b; animation: hblink 1s steps(2, jump-none) infinite } .halle .maschine.wartet .spindel { animation: none }
.halle .fz { transition: transform .6s linear, opacity .4s } .halle .fz.weg { opacity: 0 } .halle .fz text { font-size: .5px; font-weight: 700; text-anchor: middle; fill: #102027 } .halle .wagen { fill: #eceff1; stroke: #0b0f13; stroke-width: .06 } .halle .fz .material, .halle .kiste.material { fill: #ffb74d; background: #ffb74d } .halle .fz .fertigteile, .halle .kiste.fertigteile { fill: #81d4fa; background: #81d4fa }
.halle .fz.defekt .wagen { fill: #ff4b45; animation: hblink 1s steps(2, jump-none) infinite } .halle .fz.steht .wagen { fill: #ffe93b } .halle .halt text { fill: #78909c; font-size: .42px; text-anchor: middle } .halle .kiste { display: inline-block; width: 1.5vh; height: 1.5vh; border-radius: .3vh; margin-right: .5vh; vertical-align: -.2vh } .halle .warn { color: #ff9e99 }
.halle .zonen rect { fill: #b71c1c; opacity: .55 } .halle .zonen path { fill: #ffe02e } .halle .zonen text { fill: #102027; font-size: .42px; font-weight: 700; text-anchor: middle }
.halle .sperrung rect { fill: #ff3b36; opacity: .16 } .halle .sperrung path { fill: none; stroke: #ff3b36; stroke-width: .16; stroke-linecap: round; animation: hblink 1.6s steps(2, jump-none) infinite } .halle .sperrung text { fill: #ffb3b0; font-size: .5px; font-weight: 700; text-anchor: middle }
.halle .mit-marke { padding-left: 20vh } .halle .mit-marke .bau { display: none } .halle .mit-marke .minis { overflow: hidden } .halle .marke { position: absolute; left: 1vh; top: 1vh; width: 18.5vh; height: calc(100% - 2vh) } .halle .charge { color: #a5f0c5; font-weight: 700 }
.halle .menge { display: flex; justify-content: space-between; font-weight: 700 }
.halle circle[class] { fill: #263238; stroke: #90a4ae } .halle .s-produktion .bau .l-gruen { fill: #66ff6a } .halle .s-ruesten .bau .l-gelb, .halle .s-bereit .bau .l-gelb { fill: #ffe93b } .halle .s-stoerung .bau .l-rot { fill: #ff4b45; animation: hblink 1s steps(2, jump-none) infinite }
.halle .s-produktion .spindel { transform-origin: 42.5px 60px; animation: hspindel .5s steps(3, jump-none) infinite alternate }
.halle .paar { display: flex; justify-content: space-between; gap: .6vh; white-space: nowrap }
.halle .pause { position: absolute; z-index: 4; inset: 0; margin: auto; width: 34vh; height: 12vh; display: grid; place-items: center; border-radius: 2vh; background: #fdd835; color: #102027; font-size: 7vh; font-weight: 700; line-height: 1 }
.halle .uhr { margin-bottom: 1.2vh; padding: .8vh 1vh; border-radius: .8vh; background: #22303b; border-left: .6vh solid #4fc3f7 } .halle .uhr div { display: flex; justify-content: space-between; align-items: center; font-size: 2vh; white-space: nowrap } .halle .uhr b { font-size: 4vh; line-height: 1.1; font-variant-numeric: tabular-nums } .halle .uhr i { display: block; height: .8vh; margin-top: .5vh; border-radius: .4vh; background: #37474f; overflow: hidden } .halle .uhr u { display: block; height: 100%; background: #4fc3f7 } .halle .uhr.schluss { border-color: #fdd835 } .halle .uhr.schluss b { color: #ffe93b } .halle .uhr.schluss u { background: #fdd835 }
.halle .ende { position: absolute; z-index: 4; inset: 0; margin: auto; width: 62vh; height: fit-content; padding: 2.4vh 3vh; border-radius: 2vh; background: #22303b; border: .4vh solid #fdd835; box-shadow: 0 1vh 4vh rgba(0, 0, 0, .7) } .halle .ende h2 { font-size: 4vh; color: #fdd835; text-align: center } .halle .ende div { display: grid; grid-template-columns: 6vh 1fr auto; font-size: 2.8vh; padding: .5vh 0 } .halle .ende .p1 { font-size: 3.6vh }
.halle .uhr.ruf { background: #4a1f22; border-color: #ff4b45 } .halle .uhr.ruf p { margin: .2vh 0 0; white-space: nowrap } .halle .uhr.ruf b { color: #ffb3b0 }
.halle .rufgross { border-color: #ff4b45; text-align: center; font-size: 2.8vh } .halle .rufgross h2 { color: #ff9e99 } .halle .rufgross > b { font-size: 5vh } .halle .rufgross p { margin: 1vh 0 } .halle .ergebnis { width: 78vh } .halle .ergebnis div { grid-template-columns: 14vh repeat(4, 1fr) 14vh; font-size: 2.6vh; text-align: right } .halle .ergebnis div > :first-child { text-align: left } .halle .ergebnis .rk { font-size: 1.8vh; color: #b0bec5 }
.halle .mitte { position: relative; grid-column: 1; grid-row: 2; display: grid; grid-template-columns: minmax(0, 1fr) auto 24vh; gap: 1.2vh; min-height: 0 } .halle .boden { height: 100%; min-height: 0; aspect-ratio: 1 }
.halle .blase { position: absolute; z-index: 5; left: 1.5vh; right: 1.5vh; padding: 1.4vh 2vh; border-radius: 2.4vh; background: #fff; color: #102027; font-size: 2.9vh; line-height: 1.25; font-weight: 600; text-align: center; overflow-wrap: anywhere; box-shadow: 0 .8vh 2.4vh rgba(0, 0, 0, .55) }
.halle .blase::after { content: ''; position: absolute; left: 6vh; border: 1.5vh solid transparent } .halle .oben .blase { top: calc(100% + 1.6vh); transform-origin: 7.5vh -1.5vh } .halle .oben .blase::after { bottom: 100%; border-bottom-color: #fff }
.halle .unten .blase { bottom: calc(100% + 1.6vh); transform-origin: 7.5vh calc(100% + 1.5vh) } .halle .unten .blase::after { top: 100%; border-top-color: #fff }
.halle .blase-enter-active { transition: transform .45s cubic-bezier(.3, 1.6, .5, 1), opacity .15s } .halle .blase-leave-active { transition: transform .3s ease-in, opacity .3s } .halle .blase-enter-from, .halle .blase-leave-to { transform: scale(0); opacity: 0 }
.halle .unbesetzt { opacity: .3 } .halle .raum { font-size: 2.6vh; color: #fff; overflow-wrap: anywhere } .halle .sperre { position: absolute; inset: 0; z-index: 9; display: grid; place-content: center; gap: 2vh; text-align: center; background: #0b0f13; font-size: 2.6vh } .halle .sperre b { font-size: 5vh }
html { overflow: hidden !important } .halle svg text { letter-spacing: 0 }
.halle .minis { display: flex; gap: .4vh; height: 6.8vh } .halle .leer { color: #90a4ae; align-self: center; font-size: 1.4vh }
.halle .mini { flex: 0 0 7.75vh; box-sizing: border-box; display: flex; gap: .3vh; align-items: center; background: #0f151b; border: .35vh solid #37474f; border-radius: .8vh; padding: .2vh .3vh; line-height: 1.15 } .halle .mini .polar { flex: 0 0 2.9vh; width: 2.9vh } .halle .mini div { min-width: 0 } .halle .mini b { display: block; font-size: 1.5vh } .halle .mini span { display: block; white-space: nowrap; font-size: .98vh }
.halle .z-gruen, .halle .z-gelb, .halle .z-rot, .halle .z-blau { flex-basis: 11.4vh } .halle .z-gruen { border-color: #43a047 } .halle .z-gelb { border-color: #fdd835 } .halle .z-rot { border-color: #e53935 } .halle .z-blau { border-color: #4fc3f7 } .halle .z-pause { border-style: dashed; border-color: #90a4ae }
.halle .mini:not(.z-pause) .polar { flex-basis: 5vh; width: 5vh } .halle .mini:not(.z-pause) span { font-size: 1.15vh } .halle .strich { display: block; height: .6vh; margin: .15vh 0; background: #37474f; border-radius: .4vh; overflow: hidden } .halle .strich u { display: block; height: 100%; background: #81c784 }
.halle .auftraege { display: flex; flex-direction: column } .halle .stapel { font-size: 1.5vh; font-weight: 400 } .halle .karten { flex: 1; min-height: 0; display: grid; grid-template: repeat(3, minmax(0, 1fr)) / repeat(2, minmax(0, 1fr)); gap: .8vh }
.halle .karte { background: #22303b; border: .2vh solid #546e7a; border-radius: 1vh; padding: .5vh .9vh; min-height: 0; overflow: hidden; display: flex; flex-direction: column } .halle .kk { display: flex; justify-content: space-between; align-items: center; gap: .8vh; font-size: 1.65vh; line-height: 1.2; white-space: nowrap } .halle .kk b { font-size: 1.8vh } .halle .eilt { margin-right: auto; padding: 0 .6vh; border-radius: .5vh; background: #fdd835; color: #102027; font-size: 1.2vh; font-weight: 700 }
.halle .eilig { border-color: #fdd835 } .halle .km { flex: 1; min-height: 0; display: flex; gap: .8vh } .halle .kl { flex: 0 0 8vh; display: flex; flex-direction: column; align-items: center; justify-content: center; font-size: 1.4vh; line-height: 1.25; white-space: nowrap } .halle .kl .polar { width: 7.6vh; height: 7.6vh } .halle .kl .klein { font-size: 1.2vh }
.halle .kr { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-evenly } .halle .kz { display: grid; grid-template-columns: 8vh 6vh minmax(0, 1fr); font-size: 1.4vh; line-height: 1.25; align-items: center } .halle .st { font-size: 1.25vh; white-space: nowrap; color: #3a4853 } .halle .st b { font-weight: 400; color: var(--f) } .halle .wert { font-size: 1.3vh; text-align: right; white-space: nowrap }
.halle .a-umsatz { --f: #5ee0b0 } .halle .a-ruesten { --f: #b39ddb } .halle .a-komplex { --f: #4fc3f7 } .halle .a-dauer { --f: #f48fb1 } .halle .a-energie { --f: #ffb74d } .halle .a-grau { --f: #5a6a76; color: #90a4ae } .halle .polar path { fill: var(--f); stroke: #0f151b; stroke-width: 2 } .halle .polar .rund { fill: #0f151b; stroke: #37474f }
.halle .feld { display: inline-block; width: 1.4vh; height: 1.4vh; border-radius: .3vh; margin-right: .7vh; vertical-align: -.2vh; background: var(--f) } .halle .legende .punkt:not(:first-child) { margin-left: .4vh } .halle .angebot { color: #ffe082 } .halle .minus { color: #ff9e99 } .halle .legende .punkt { margin-right: .4vh }
.halle .wetter { background: #22303b; border-radius: .8vh; border-left: .6vh solid #90a4ae; padding: .5vh .8vh; margin: 0 0 .9vh } .halle .w-sonnig { border-color: #ffe02e } .halle .w-wolkig { border-color: #ffb74d } .halle .w-bedeckt { border-color: #ff7043 } .halle .wjetzt { display: flex; align-items: center; gap: .8vh; line-height: 1.2 } .halle .wjetzt b { display: block; font-size: 2vh } .halle .wbild { font-size: 3.4vh; line-height: 1 }
.halle .wdann { display: flex; gap: .5vh; margin-top: .4vh } .halle .wdann div { flex: 1; display: flex; justify-content: center; gap: .3vh; padding: .1vh; border-radius: .5vh; background: #11181e; border: .15vh solid #546e7a; font-size: 1.4vh; white-space: nowrap } .halle .wdann .vielleicht { border-style: dashed }
.halle .achse { fill: #90a4ae; font-size: .5px; text-anchor: middle } .halle .kg { fill: #102027; font-size: .4px; font-weight: 700; text-anchor: middle }
.halle .tafel { background: #182028; border-radius: 1vh; padding: 1.2vh; min-height: 0; overflow: hidden } .halle .zeile { padding: .55vh 0; border-bottom: 1px solid #2b3640 }
.halle .logbuch { grid-column: 2; grid-row: 1 / 4; display: flex; flex-direction: column } .halle .liste { flex: 1; min-height: 0; overflow: hidden; margin-bottom: 1.2vh } .halle .nein { color: #ff9e99 }
.halle .rang div { display: flex; justify-content: space-between; font-size: 1.8vh; padding: .2vh 0 }
.halle .regeln { margin-left: .8vh; padding: 0 .6vh; border-radius: .5vh; background: #2e4a3a; color: #a5f0c5; font-size: 1.3vh; font-style: normal; font-weight: 700; vertical-align: .2vh } .halle .rat { color: #ffe082; font-weight: 700 }
.halle .zaehler { display: grid; gap: .1vh .4vh; margin-top: .9vh; padding-top: .7vh; border-top: 1px solid #2b3640; font-size: 1.45vh; text-align: right } .halle .zaehler span { text-align: left; color: #b0bec5 }
.halle .punkt { display: inline-block; width: 1.5vh; height: 1.5vh; border-radius: 50%; margin-right: .8vh; vertical-align: -.2vh } .halle .gruen { background: #66ff6a } .halle .gelb { background: #ffe93b } .halle .rot { background: #ff4b45 }
.halle .k { stroke-width: .13; stroke-linecap: round } .halle .f0 { stroke: #2b3640; stroke-width: .05 } .halle .f1 { stroke: #ff3b36 } .halle .f2 { stroke: #3ddc55 } .halle .f3 { stroke: #ffe02e } .halle .f4 { stroke: #3fa0ff } .halle .f5 { stroke: #b455ff } .halle .f6 { stroke: #fff }
.halle .mb { animation: hblink 1.6s steps(2, jump-none) infinite } .halle .ml { stroke-dasharray: .2 .15; animation: hlauf 1s linear infinite }
@keyframes hblink { from { opacity: 1 } to { opacity: .2 } } @keyframes hlauf { to { stroke-dashoffset: -.7 } } @keyframes hspindel { to { transform: scaleX(.3) } }
</style>
