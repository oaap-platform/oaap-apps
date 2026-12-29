// Ein Asset auf seinem Bodenetikett (RFC-0167 §5): Maschine als Grundform, sonst das Bild als Aufsteller, darüber ein Schild.
// Erkennen und Hinstellen: raum.js. Kein Kamerabild und keine Lage verlässt das Gerät. Aktuelle Werte holt quelle.js beim Chat.
import * as G from "./geometrie.mjs";
import * as B from "./boden.mjs";
import { mal4, raum, leser } from "./raum.js";
import { figur, rand, kurz } from "./figur.mjs";
import { persona } from "./persona.js";
import * as W from "./werte.mjs";
import { quelle } from "./quelle.js";
const $ = i => document.getElementById(i), D = JSON.parse($("raum").dataset.asset), meter = h => h < 1 ? Math.round(h * 100) + " cm" : h.toFixed(2).replace(".", ",") + " m";
const breite = t => t.toUpperCase().endsWith("/E/" + D.code) ? D.mm : 0;
const WO = [["oben", "Schild: oben"], ["vorn", "Schild: vorn"], ["", "Schild: aus"]];
let Pn = null, hoehe = D.hoehe, wo = 0, geschoben = -1e9, steuer = null, gemerkt = 0, L = null; const Q = D.werte ? quelle(D.werte) : null;
const zahl = () => { $("armeter").textContent = meter(hoehe); };
$("arsk").value = hoehe; zahl();
const regler = () => { $("arsk").value = hoehe; $("arsk").oninput = () => { hoehe = +$("arsk").value; geschoben = performance.now(); }; $("arsk").onchange = zahl; }; regler();
$("arwo").onclick = () => { wo = (wo + 1) % 3; $("arwo").textContent = WO[wo][1]; };
$("arsetz").onclick = () => steuer?.hinstellen(); $("arende").onclick = () => steuer?.ende();
for (const b of document.querySelectorAll("#ar [data-ziel]")) b.onclick = () => { const ziel = b.dataset.ziel; steuer?.ende(); location.href = ziel; };

// Das Bild auf eine Leinwand, ohne leeren Rand: Die Füße stehen dann auf dem Boden, und die Größe gilt für die Figur
async function zeichnung() {
  const i = new Image(); i.src = D.bild; await i.decode();
  const h = 1600, b = Math.min(1600, Math.max(64, Math.round(h / D.verhaeltnis))), c = document.createElement("canvas"); c.width = b; c.height = Math.round(b * D.verhaeltnis);
  const g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(i, 0, 0, c.width, c.height);
  return { c, r: rand(g.getImageData(0, 0, c.width, c.height).data, c.width, c.height) };
}
const maleSchild = g => { const [b, h] = [900, 600], n = D.schild.length, miss = t => g.measureText(t).width; g.fillStyle = "rgba(16,35,63,.93)"; g.beginPath(); g.roundRect(0, 0, b, h, 40); g.fill(); g.fillStyle = "#fff"; g.textBaseline = "middle";
  let s = 84; do { g.font = `600 ${s}px system-ui`; s -= 4; } while (s > 44 && miss(D.titel) > b - 110); g.fillText(kurz(D.titel, miss, b - 110), 55, n ? 90 : h / 2);
  const zeile = Math.min(104, 420 / Math.max(1, n)); D.schild.forEach(([k, w], i) => { const y = 170 + (i + .5) * zeile; g.font = `${Math.min(54, zeile * .72)}px system-ui`; const links = kurz(k, miss, 380); g.fillStyle = "#b9c9e2"; g.fillText(links, 55, y);
    g.fillStyle = "#fff"; g.textAlign = "right"; g.fillText(kurz(w, miss, b - 140 - miss(links)), b - 55, y); g.textAlign = "left"; }); };

const szene = Z => ({ gl, programm, textur, schatten }) => {
  const schild = Q ? textur(...W.GROSS) : textur(900, 600, maleSchild); let gemalt = "", jetzt = null, K = null, F = null, modell, koerper, M;
  const bild = Z && textur(Z.r.b, Z.r.h, g => g.drawImage(Z.c, -Z.r.x, -Z.r.y));
  if (D.form === "maschine") {
    koerper = programm("attribute vec3 p;attribute vec3 n;attribute vec3 f;uniform mat4 u;uniform mat4 m;varying vec3 c;uniform float g;void main(){vec3 w=normalize(mat3(m)*n);float l=.5+.4*max(0.,dot(w,normalize(vec3(.4,1.,.5))))+.15*max(0.,dot(w,normalize(vec3(-.7,.2,-.4))));c=g<0.?f*l:f*g;gl_Position=u*m*vec4(p,1.);}",
      "precision mediump float;varying vec3 c;uniform float a;void main(){gl_FragColor=vec4(min(c,1.)*a,a);}", ["p", "n", "f"]);
    M = Object.entries(B.maschine()).map(([k, a]) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(a), gl.STATIC_DRAW); return { b, n: a.length / 9, k, g: ["rot", "gelb", "gruen"].includes(k) ? .3 : -1 }; });   // Lampen dunkel, bis ein Zustand gelesen ist
  }
  return {
    je({ steht, S, auge, zeit }) {
      if (zeit - gemerkt > 125) { gemerkt = zeit; zahl(); }                                                  // Beschriften bei jedem Bild ließ ein Tablet abstürzen (xr-probe 0.5.1)
      if (Q && zeit - (jetzt?.um ?? -1e9) > 250) { jetzt = { um: zeit, ...W.lage(Q, performance.now(), D.schild) }; const { um, ...x } = jetzt, neu = JSON.stringify(x);   // neu gemalt wird nur, wenn sich etwas ändert
        if (neu !== gemalt) { gemalt = neu; schild.neu(g => W.male(g, D.titel, jetzt, kurz)); for (const T of M || []) if (T.g >= 0) T.g = T.k === jetzt.lampe ? 1.7 : .3; } }
      K = WO[wo][0] ? B.karte(steht, hoehe, auge, WO[wo][0], Q ? W.GROSS[0] / W.GROSS[1] : 1.5) : null; if (bild) F = figur(steht, hoehe, auge, Z.r);
      modell = new Float32Array([...G.mal(S.x, hoehe), 0, ...G.mal(S.y, hoehe), 0, ...G.mal(S.z, hoehe), 0, ...S.t, 1]); return { karte: K, figur: F, hoehe, ...(jetzt ? { zustand: jetzt.zustand, lampe: jetzt.lampe, fuss: jetzt.fuss } : {}) };
    },
    koerper({ u, male, boden, deck }) {
      if (bild) { male(schatten, boden(.001), hoehe * .38, hoehe * .2, .6); male(bild, F, F.breite, F.hoehe); return; }
      if (!M) return;
      male(schatten, boden(.001), hoehe * 1.3, hoehe * .87); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
      const alles = () => { for (const T of M) { gl.useProgram(koerper.p); gl.bindBuffer(gl.ARRAY_BUFFER, T.b); for (const i of [0, 1, 2]) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12); } gl.uniformMatrix4fv(koerper.u("u"), false, u); gl.uniformMatrix4fv(koerper.u("m"), false, modell); gl.uniform1f(koerper.u("g"), T.g); gl.uniform1f(koerper.u("a"), deck); gl.drawArrays(gl.TRIANGLES, 0, T.n); } };
      if (deck < .99) { gl.colorMask(false, false, false, false); alles(); gl.colorMask(true, true, true, true); } alles();         // blass: erst nur die Tiefe, sonst schaut das Innere durch
    },
    karte({ male }) { if (K) male(schild, K, K.breite, K.hoehe); }
  };
};
$("arstart").onclick = async () => {
  $("are").textContent = ""; $("arstart").disabled = true; Pn?.vor(); Q?.an();
  try {
    L ??= leser(f => { $("are").textContent = "Der Leser antwortet nicht. Bitte noch einmal versuchen. (" + f + ")"; L = null; });
    const R = await raum({ overlay: $("ar"), leser: L, breite, name: D.titel, boden: "code", verblasst: false, pause: () => Pn ? Pn.pause() : performance.now() - geschoben < 400,
      meldung: t => { $("arm").textContent = t; $("arm").hidden = !t; }, zeile: () => {}, gruppe: () => D.form, bereit: s => { steuer = s; },
      wechsel: w => { $("arsetz").hidden = !w.hand; if (Pn) Pn.wechsel(w); else for (const i of ["areinst", "arwo"]) $(i).hidden = !w.steht; }, szene: Pn ? Pn.szene : szene(bild) });
    if (!R.begangen.length) $("are").textContent = "Der Code am Boden wurde nicht erkannt. Mehr Licht hilft oft.";
  } catch (e) { $("are").textContent = e.name === "NotAllowedError" ? "Der Browser hat die Kamera nicht freigegeben." : "Der Raum ließ sich nicht öffnen: " + e.message; }
  Pn?.nach(); Q?.aus(); steuer = null; $("arstart").disabled = false;
};
// Das Bild vorab laden: Der Raum darf nur aus dem Tippen heraus geöffnet werden, langes Warten dazwischen verfällt
const kann = await navigator.xr?.isSessionSupported("immersive-ar").catch(() => false) || false;
const bild = kann && D.form === "bild" ? await zeichnung().catch(() => null) : null;
if (kann && D.spricht) try { Pn = await persona(D.spricht); $("arstart").textContent = "Im Raum treffen"; } catch (e) { $("arstumm").hidden = false; }
if (kann) { $("arstart").hidden = $("arsay").hidden = false; }
else {                                              // kein Raum: sagen, womit es geht. Die Ziele stehen darunter
  const android = /Android/.test(navigator.userAgent), chrome = navigator.userAgentData?.brands.some(b => b.brand === "Google Chrome"), adresse = location.origin + "/e/" + D.code;
  $("arweil").textContent = !android ? "„Im Raum ansehen“ geht mit Chrome auf einem Android-Gerät."
    : chrome ? "Dieses Gerät kann „Im Raum ansehen“ gerade nicht. Es braucht die „Google Play-Dienste für AR“ aus dem Play Store."
    : "Dieser Browser kann „Im Raum ansehen“ nicht. Für die Raumansicht in Chrome öffnen:";
  $("archrome").hidden = !android || chrome; $("arnein").hidden = false;
  $("arlink").href = `intent://${location.host}/e/${D.code}#Intent;scheme=${location.protocol.slice(0, -1)};package=com.android.chrome;end`;
  $("arkopie").onclick = async () => { try { await navigator.clipboard.writeText(adresse); $("are").textContent = "Adresse kopiert. In Chrome in die Adresszeile einfügen."; } catch { $("are").textContent = "Diese Adresse in Chrome eingeben: " + adresse; } };
}
document.documentElement.dataset.bereit = "1";
