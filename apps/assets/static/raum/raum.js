// Gemeinsamer Baustein (RFC-0165 D16): Raum öffnen, Bodencode finden, etwas darauf hinstellen und am Platz halten.
// Was dort steht, bringt die App als Szene mit. Hier steht nichts über Maschinen oder Figuren.
//   overlay   Element über dem Kamerabild          breite(text)  Breite des Codes in mm, 0 = fremder Code
//   lies      aus leser()                          name          "die Maschine", für die Hinweise
//   meldung, zeile(text)   Hinweis und Statuszeile  gruppe()      Name, unter dem Zeiten und Abweichungen gezählt werden
//   boden      "erkannt": Standhöhe folgt der erkannten Fläche unter dem Code (Code auf Tisch oder Bildschirm). "code": der Code liegt auf dem Boden und gilt als Boden
//   verblasst  nach langem Weg ohne Code blasser werden: richtig, wo Millimeter zählen, falsch für eine Figur
//   pause()   wahr: gerade keine neuen Kamerabilder holen (optional)
//   wechsel({steht, hand})  Knöpfe ein- und ausblenden            bereit({ende, hinstellen})
//   szene(z)  -> {je(bild), koerper(ansicht), karte(ansicht)}     je einmal je Bild, die anderen je Auge
// Herkunft: oaap-lab/xr-probe. Hier anders: Ort des Lesers und die Sätze, solange etwas steht.
// Rückgabe: Messwerte. Kein Bild und keine Lage verlässt diese Datei.
import * as G from "./geometrie.mjs";
import * as B from "./boden.mjs";
const rund = (x, n = 1) => x == null ? null : Math.round(x * 10 ** n) / 10 ** n, komma = (x, n = 1) => x.toFixed(n).replace(".", ",");
const ERST = 5, FRISCH = 5000, LUECKE = 1500, KIPP = 25, RUHE_CM = 1.5, RUHE_GRAD = 2, GLEITEN = 1, WEIT_CM = 15, WEIT_GRAD = 15;   // Zeiten in ms; unter RUHE_* bleibt alles stehen
export const mal4 = (a, b) => { const o = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) for (let k = 0; k < 4; k++) o[i * 4 + j] += a[k * 4 + j] * b[i * 4 + k]; return o; };
const programm = (gl, vs, fs, namen) => { const p = gl.createProgram(); for (const [a, q] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const s = gl.createShader(a); gl.shaderSource(s, q); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); gl.attachShader(p, s); }
  namen.forEach((n, i) => gl.bindAttribLocation(p, i, n)); gl.linkProgram(p); return { p, u: n => gl.getUniformLocation(p, n) }; };

// Decoder im Arbeiter, immer nur ein Bild unterwegs. fehler(text) meldet, was schiefging
export function leser(fehler = () => {}) {
  const W = new Worker(new URL("leser.js", import.meta.url)); let nr = 0, warte = null; const fertig = d => { const w = warte; warte = null; w?.(d); };
  W.onmessage = e => { if (e.data.fehler) fehler(e.data.fehler.slice(0, 200)); fertig(e.data); };
  W.onerror = e => { fehler("" + e.message); fertig({ ms: 0, codes: [], fehler: "" + e.message }); };
  return { frei: () => !warte, lies: (buf, breite, hoehe) => new Promise(r => { warte = r; W.postMessage({ id: ++nr, breite, hoehe, daten: buf, umdrehen: true, zurueck: true }, [buf]); }) };
}

export async function raum({ overlay, leser: { lies, frei }, breite, name, meldung: hinweis, zeile, gruppe, wechsel, bereit, szene, pause = () => false, verblasst = true, boden: bodenVon = "erkannt" }) {
  const gl = document.createElement("canvas").getContext("webgl2", { xrCompatible: true, alpha: true }); if (!gl) throw new Error("kein WebGL2");
  const session = await navigator.xr.requestSession("immersive-ar", { requiredFeatures: ["hit-test", "dom-overlay"], optionalFeatures: ["anchors", "camera-access"], domOverlay: { root: overlay } });
  const R = { features: session.enabledFeatures ? [...session.enabledFeatures] : null, art: null, anker: null, leseversuche: 0, treffer: 0, zu_schief: 0, unruhig: 0, ohne_lage: 0, luecken: [], nachgerueckt: 0, umgesetzt: 0, uneinig: 0, massstab: null, rucke: 0, groessen: {}, begangen: [], gelesen_von: [], weg_m: 0, boden_von: bodenVon };
  const lese = [], hole = [], takt = [], sicht = {}, rest = {};
  try {
    session.updateRenderState({ baseLayer: new XRWebGLLayer(session, gl) });
    const raum = await session.requestReferenceSpace("local"), sichtraum = await session.requestReferenceSpace("viewer"), strahl = await session.requestHitTestSource({ space: sichtraum });
    let tief = null; try { tief = await session.requestHitTestSource({ space: sichtraum, offsetRay: new XRRay({ x: 0, y: 0, z: 0, w: 1 }, { x: 0, y: -.35, z: -1, w: 0 }) }); } catch { /* dann nur die Bildmitte */ }
    const bindung = "XRWebGLBinding" in window ? new XRWebGLBinding(session, gl) : null, fb = gl.createFramebuffer(), pbo = gl.createBuffer();
    // ---- Zeichnen
    const flaeche = programm(gl, "attribute vec2 p;uniform mat4 u;uniform vec2 r;varying vec2 t;void main(){t=vec2(p.x+.5,.5-p.y);gl_Position=u*vec4(p*r,0.,1.);}",
      "precision mediump float;varying vec2 t;uniform sampler2D s;uniform float a;void main(){gl_FragColor=texture2D(s,t)*a;}", ["p"]);
    const viereck = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, viereck); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-.5, -.5, .5, -.5, -.5, .5, .5, .5]), gl.STATIC_DRAW);
    const textur = (b, h, male) => { const l = document.createElement("canvas"); l.width = b; l.height = h; const x = gl.createTexture(), g = l.getContext("2d"); const neu = m => { g.clearRect(0, 0, b, h); m(g); gl.bindTexture(gl.TEXTURE_2D, x); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, l);
      for (const [k, w] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, w); }; if (male) neu(male); return { x, neu }; };
    const rahmen = textur(256, 256, g => { g.strokeStyle = "#22c55e"; g.lineWidth = 12; g.strokeRect(6, 6, 244, 244); });
    const schatten = textur(256, 256, g => { g.filter = "blur(18px)"; g.fillStyle = "rgba(0,0,0,.55)"; g.fillRect(40, 40, 176, 176); });

    let stand = null, rel = null, anker = null, soll = null, proben = [], letzter = 0, lueckeAb = 0, codeMm = 165, massP = [], hoehen = [], tiefe = 0, tiefeZiel = 0, bodenZeit = 0, bodenV = [], um = null, deck = 1, wegSeit = 0, weg = 0, vorher = null, ende = false, holt = null, laeuft = false, letztesBild = 0, start = 0, letzteZeit = 0, hand = false, wunsch = false, fremd = 0, text = "", puffer = null, abstand = 250;
    const meldung = t => { if (t !== text) hinweis(text = t); };
    const vonHand = () => { hand = true; wechsel({ steht: !!stand, hand }); meldung("Hier findet die Seite den Code nicht selbst. Bildmitte auf das Blatt halten und „Hier hinstellen“ antippen."); };
    const aufnahme = e => e.preventDefault(); overlay.addEventListener("beforexrselect", aufnahme); session.addEventListener("end", () => overlay.removeEventListener("beforexrselect", aufnahme));
    const Z = await szene({ gl, programm: (...a) => programm(gl, ...a), textur, schatten }); if (ende) return R;
    bereit({ ende: () => session.end(), hinstellen: () => { wunsch = true; } });

    const setze = (frame, S) => { const neu = !stand; stand = { t: S.t, vorn: S.vorn }; soll = null; if (!neu) { const A = ankerLage(frame); if (A) rel = B.inAnker(stand, A); return; }
      const L = B.alsLage(stand), p = L.t, h = frame.createAnchor?.(new XRRigidTransform({ x: p[0], y: p[1], z: p[2] }, G.quat(L)), raum);
      if (h) h.then(a => { anker = a; R.anker = true; }, e => { R.anker = "" + e.name; }); else R.anker = false; wechsel({ steht: true, hand }); };
    const ankerLage = frame => { const a = anker && frame.getPose(anker.anchorSpace, raum); return a ? G.ausMatrix([...a.transform.matrix]) : null; };

    // Kamerabild ohne Warten holen: jetzt bestellen, in einem der nächsten Bilder abholen
    const bestelle = (view, zeit, erwartet) => { const { width: b, height: h } = view.camera; gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, bindung.getCameraImage(view.camera), 0);
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo); if (pbo.g !== b * h) { gl.bufferData(gl.PIXEL_PACK_BUFFER, b * h * 4, gl.STREAM_READ); pbo.g = b * h; } gl.readPixels(0, 0, b, h, gl.RGBA, gl.UNSIGNED_BYTE, 0);
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, null, 0); const f = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush();
      R.bild = [b, h]; holt = { f, b, h, zeit, erwartet, m: [...view.transform.matrix], K: G.kameraAusProjektion(view.projectionMatrix, b, h) }; };
    // abstand: ein langsames Gerät liest seltener
    const hole_ab = async () => { const { b, h, f, m, K, zeit, erwartet } = holt; if (gl.clientWaitSync(f, 0, 0) === gl.TIMEOUT_EXPIRED) return; gl.deleteSync(f); holt = null; laeuft = true;
      const t0 = performance.now(), roh = puffer?.byteLength === b * h * 4 ? new Uint8Array(puffer) : new Uint8Array(b * h * 4); puffer = null; gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo); gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, roh); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); hole.push(performance.now() - t0);
      const r = await lies(roh.buffer, b, h); laeuft = false; puffer = r.daten || null; abstand = Math.min(700, Math.max(250, 3 * r.ms)); if (ende) return; R.leseversuche++; lese.push(r.ms); if (r.fehler) { meldung("Der Decoder antwortet nicht: " + r.fehler); return; }
      const x = r.codes.find(c => breite(c.text)), mm = x ? breite(x.text) : 0; let gut = false;
      if (x) { const E = x.spiegel ? x.ecken.map(([u, w]) => [u, h - w]) : x.ecken, L = G.lage(E, [mm, mm], K);
        if (L) { const W = G.inWelt(L, m), A = B.aufrecht(W), auge = [m[12], m[13], m[14]]; codeMm = R.code_mm = mm; R.treffer++; gut = true; R.weitester_mm = Math.max(R.weitester_mm || 0, Math.round(G.laenge(L.t))); if (x.fein) R.fein = (R.fein || 0) + 1;
          if (A.kipp > KIPP) { R.zu_schief++; if (!stand) meldung("Das Blatt muss flach liegen."); } else { const p = { zeit, vorn: A.vorn, auge, v: G.minus(W.t, auge) }; proben.push(p); massP.push(p); if (massP.length > 120) massP.shift(); } } }
      else if (r.codes.length && !stand && ++fremd > 5) meldung("Das ist ein anderer Code. Bitte das Bodenblatt ansehen.");
      if (erwartet) { const s = sicht[erwartet] ??= { versuche: 0, gelesen: 0 }; s.versuche++; if (gut) s.gelesen++; } };

    const lagen = () => proben.map(p => ({ ...p, quelle: p, t: G.plus(p.auge, p.v) }));
    const verarbeite = (frame, zeit) => {                                   // neue Blicke einrechnen
      proben = proben.filter(p => zeit - p.zeit < FRISCH).slice(-12); const neu = proben.filter(p => !p.alt); if (!neu.length) return; neu.forEach(p => p.alt = 1);
      massP = massP.filter(p => zeit - p.zeit < 45000); const k = B.massstab(massP); if (k) { R.massstab = { k: rund(k.k, 3), fehler: rund(k.fehler, 4), n: k.n, spanne_m: rund(k.spanne, 2), rest_cm: rund(k.rest_cm) }; }                 // nur gemessen: nachstellen ließ die Maschine springen (0.4.0)
      if (!stand) { const T = B.einig(lagen().slice(-ERST), ERST - 1); if (!T) { if (proben.length >= ERST) R.unruhig++; meldung(proben.length < ERST ? "Code erkannt, kurz draufhalten …" : "Noch unruhig, Gerät etwas ruhiger halten."); return; }
        R.erste_streuung_cm = rund(T.streut_cm, 2); setze(frame, T); letzter = zeit; wegSeit = 0; return; }
      if (neu[0].zeit - letzter > LUECKE && !lueckeAb) lueckeAb = neu[0].zeit;
      const P = lagen().filter(p => p.zeit >= lueckeAb).slice(-5), T = B.einig(P), fern = X => [100 * G.laenge(G.minus(X.t, stand.t)), B.abstandGrad(X.vorn, stand.vorn)];
      if (!lueckeAb) for (const p of P) if (neu.includes(p.quelle)) (rest[gruppe()] ??= []).push(fern(p));
      if (T) { const [cm, grad] = fern(T); if (lueckeAb) { if (R.luecken.length < 60) R.luecken.push({ cm: rund(cm), grad: rund(grad), weg_m: rund(wegSeit), s: rund((lueckeAb - letzter) / 1000) }); lueckeAb = 0; }
        if (um || cm > WEIT_CM || grad > WEIT_GRAD) { if (!um) R.umgesetzt++; um = T; soll = null; }   // weit weg: ausblenden und neu hinstellen statt quer durchs Bild zu gleiten
        else if (cm > RUHE_CM || grad > RUHE_GRAD) { if (!soll) R.nachgerueckt++; soll = T; } } else if (P.length >= 3) R.uneinig++;
      const von = neu.at(-1).auge, s = B.feld(stand, von), w = Math.round(B.hoehenwinkel(stand, von)); if (!R.gelesen_von.includes(s)) R.gelesen_von.push(s); R.flachster_blick = Math.min(R.flachster_blick ?? 90, w);
      if (!lueckeAb) { letzter = neu.at(-1).zeit; wegSeit = 0; } };

    await new Promise((fertig, fehler) => {
      session.addEventListener("end", () => { ende = true; fertig(); });
      const runde = (zeit, frame) => { if (ende) return; session.requestAnimationFrame(runde); try {
        start ||= zeit; const dt = letzteZeit ? Math.min(.2, (zeit - letzteZeit) / 1000) : 0; if (stand && dt && takt.length < 20000) takt.push(zeit - letzteZeit); letzteZeit = zeit;
        const lage = frame.getViewerPose(raum), ebene = session.renderState.baseLayer; gl.bindFramebuffer(gl.FRAMEBUFFER, ebene.framebuffer); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        if (!lage) { R.ohne_lage++; if (stand) meldung("Das Gerät hat den Raum verloren. Langsam wieder zum Blatt schwenken."); return; }
        const p = lage.transform.position, auge = [p.x, p.y, p.z]; if (vorher) { const d = G.laenge(G.minus(auge, vorher)); if (dt && d / dt > 4) R.rucke++; if (d > .02) { if (stand) { weg += d; wegSeit += d; } vorher = auge; } } else vorher = auge;
        const kam = lage.views.find(x => x.camera);
        if (!R.art && kam && bindung?.getCameraImage) { R.art = "rohbild"; meldung(`Das Blatt am Boden ansehen, ${name} erscheint von selbst.`); } else if (!R.art && zeit - start > 1500) { R.art = "hand"; vonHand(); }
        // zuerst dem Anker folgen, dann zum Code gleiten
        if (stand && anker) { const A = ankerLage(frame); if (A) { if (rel) stand = B.ausAnker(rel, A); } }
        if (stand && soll) { stand = B.gleite(stand, soll, dt, GLEITEN); if (G.laenge(G.minus(stand.t, soll.t)) < .001) soll = null; }
        if (stand && zeit - bodenZeit > 100) { bodenZeit = zeit;                 // Boden rings um die Vorlage suchen
          for (const q of [strahl, tief]) { const h = q && frame.getHitTestResults(q)[0]?.getPose(raum)?.transform; if (!h) continue; const x = B.alsBoden(stand, [h.position.x, h.position.y, h.position.z], [...h.matrix.slice(4, 7)]); if (x !== null) { hoehen.push(x); if (hoehen.length > 80) hoehen.shift(); } }
          const b = B.bodenhoehe(hoehen); if (b) { R.boden = { cm: rund(100 * b.m), n: b.n, streut_cm: rund(b.streut_cm, 2) }; if (!R.boden_verlauf || Math.abs(R.boden_verlauf.at(-1) - 100 * b.m) > 1) (R.boden_verlauf ??= []).push(rund(100 * b.m)); bodenV.push({ zeit, m: b.m }); if (bodenV.length > 60) bodenV.shift(); if (b.m > .01) R.boden_ueber_code = (R.boden_ueber_code || 0) + 1; if (bodenVon !== "code") tiefeZiel = B.standhoehe(bodenV, tiefeZiel); R.standhoehe_cm = rund(100 * tiefeZiel); } }
        if (stand) { deck += ((um ? 0 : verblasst ? B.deckkraft(wegSeit) : 1) - deck) * (1 - Math.exp(-dt / (um ? .08 : .3))); if (um && deck < .03) { setze(frame, um); um = null; hoehen = []; bodenV = []; } }
        tiefe += (tiefeZiel - tiefe) * (1 - Math.exp(-dt / GLEITEN));
        if (stand && anker) { const A = ankerLage(frame); if (A) rel = B.inAnker(stand, A); }
        if (hand && wunsch) { wunsch = false; const h = frame.getHitTestResults(strahl)[0]?.getPose(raum); if (h) { const q = h.transform.position, t = [q.x, q.y, q.z]; setze(frame, { t, vorn: G.norm([auge[0] - t[0], 0, auge[2] - t[2]]) }); meldung("Steht. Auf diesem Gerät rückt es nicht von selbst nach."); } else meldung("Hier ist noch kein Boden erkannt. Gerät langsam seitlich bewegen."); }
        if (R.art === "rohbild") {
          if (holt) hole_ab().catch(e => { laeuft = false; R.bildfehler = ("" + e).slice(0, 200); });
          else if (kam && frei() && !laeuft && !(stand && pause()) && zeit - letztesBild > (stand ? abstand : 120)) { letztesBild = zeit; let erwartet = null;
            if (stand) { const v = mal4(kam.projectionMatrix, kam.transform.inverse.matrix), q = [0, 1, 2, 3].map(i => v[i] * stand.t[0] + v[4 + i] * stand.t[1] + v[8 + i] * stand.t[2] + v[12 + i]), d = G.laenge(G.minus(auge, stand.t));
              const w = B.hoehenwinkel(stand, auge); if (q[3] > 0 && Math.abs(q[0] / q[3]) < .8 && Math.abs(q[1] / q[3]) < .85) erwartet = d < 1 ? "bis 1 m" : d < 1.5 ? "1 bis 1,5 m" : d < 2 ? "1,5 bis 2 m" : d < 2.5 ? "2 bis 2,5 m" : d < 3 ? "2,5 bis 3 m" : "über 3 m"; if (erwartet) erwartet += w < 35 ? ", unter 35°" : w < 50 ? ", 35 bis 50°" : w < 65 ? ", 50 bis 65°" : ", über 65°"; }
            try { bestelle(kam, zeit, erwartet); } catch (e) { R.bildfehler = ("" + e).slice(0, 200); if (!stand) { R.art = "hand"; vonHand(); } } gl.bindFramebuffer(gl.FRAMEBUFFER, ebene.framebuffer); }
          verarbeite(frame, zeit);
        }
        if (!stand) return;
        const f = B.feld(stand, auge), g = gruppe(); if (!R.begangen.includes(f)) R.begangen.push(f); const e = R.groessen[g] ??= { s: 0, felder: [] }; e.s += dt; if (!e.felder.includes(f)) e.felder.push(f);
        const alt = zeit - letzter; if (R.art === "rohbild") { meldung(wegSeit < 5 ? "" : "Schau kurz auf den Code am Boden, dann stimmt der Platz wieder genau."); zeile(`Herumgegangen: ${e.felder.length} von 12 Seiten · ${!R.boden ? "Boden noch nicht erkannt" : tiefeZiel > -.01 ? "steht auf Höhe des Codes" : `steht ${komma(-100 * tiefeZiel)} cm unter dem Code`}`); }
        const steht = { ...stand, t: G.plus(stand.t, [0, tiefe, 0]) }, S = B.alsLage(steht), boden = o => ({ x: S.x, y: G.mal(S.z, -1), z: S.y, t: G.plus(S.t, [0, o, 0]) });
        const m = Z.je({ stand, steht, S, auge, dt, zeit, tiefe, deck });
        if (window.PRUEFEN !== false) window.GEZEICHNET = { stand, tiefe, deck, ...m };
        for (const w of lage.views) { const q = ebene.getViewport(w); gl.viewport(q.x, q.y, q.width, q.height); const u = mal4(w.projectionMatrix, w.transform.inverse.matrix);
          const male = (T, L, b, h, a = 1) => { gl.useProgram(flaeche.p); gl.bindBuffer(gl.ARRAY_BUFFER, viereck); gl.enableVertexAttribArray(0); gl.disableVertexAttribArray(1); gl.disableVertexAttribArray(2); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, T.x); gl.uniformMatrix4fv(flaeche.u("u"), false, mal4(u, G.alsMatrix(L))); gl.uniform2f(flaeche.u("r"), b, h); gl.uniform1f(flaeche.u("a"), a * deck); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); };
          const eben = () => { gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); };
          eben(); Z.koerper({ u, male, boden, S, deck, zeit }); eben(); if (alt < 700) male(rahmen, boden(.002 - tiefe), codeMm / 1000 + .02, codeMm / 1000 + .02, .7); Z.karte({ u, male }); }
      } catch (e) { ende = true; fehler(e); } };
      session.requestAnimationFrame(runde);
    });
    R.weg_m = rund(weg);
  } finally { try { await session.end(); } catch { /* schon beendet */ } wechsel({ steht: false, hand: false }); }
  const q = (a, x) => { const s = [...a].sort((m, n) => m - n); return s.length ? rund(s[Math.min(s.length - 1, Math.floor(s.length * x))]) : null; };
  R.sicht = sicht; R.rest = {}; for (const k in rest) if (rest[k].length) R.rest[k] = { n: rest[k].length, cm: [q(rest[k].map(x => x[0]), .5), q(rest[k].map(x => x[0]), .95)], grad: [q(rest[k].map(x => x[1]), .5), q(rest[k].map(x => x[1]), .95)] };
  R.bild_ms = [q(takt, .5), q(takt, .95)]; R.holen_ms = q(hole, .5); R.lesen_ms = q(lese, .5); for (const k in R.groessen) R.groessen[k].s = rund(R.groessen[k].s, 0);
  return R;
}
