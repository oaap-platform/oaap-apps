// Eine Persona, die im Raum spricht (RFC-0167 D9): Sprechblase, Fragenliste, Interview, Stimme und Einstellungen.
// Was sie sagt, kommt wörtlich aus der App Personas. Dorthin geht nur, welche Frage gewählt oder im Interview gehört wurde; gezählt wird ohne Namen.
// Das Mikrofon bleibt aus, bis jemand zustimmt und „Sprechen“ drückt (D13). Dann geht genau diese Aufnahme an Personas und wird dort zu Text.
import { aufsteller, blase, umbruch, rand, BLASE } from "./figur.mjs";
import * as V from "./stimme.js";
import { interview } from "./interview.mjs";
import { aufnahme, erlauben } from "./ton.js";
const FENSTER = ["arliste", "areinst", "arja", "arverst"], $ = i => document.getElementById(i), STUFEN = [["klein", 1], ["mittel", 1.4], ["groß", 1.9]], H = 1760;
const hole = async (url, art) => { const r = await fetch(url, { credentials: "include", signal: AbortSignal.timeout(8000) }); if (!r.ok) throw new Error("" + r.status); return r[art](); };
const alsUrl = b => new Promise((r, x) => { const f = new FileReader(); f.onload = () => r(f.result); f.onerror = x; f.readAsDataURL(b); });

// wo: Adresse des Besucher-Codes in Personas. Wirft, wenn die Persona gerade nicht zu haben ist; dann steht sie stumm wie bisher
export async function persona(wo) {
  const P = await hole(wo + "/raum", "json"), D = P.defaults, IV = P.interview, toene = new Map();
  if (!P.questions.length || !P.face) throw new Error("noch keine Antworten");
  const ton = id => { if (!toene.has(id)) { const t = hole(`${wo}/ton/${id}`, "arrayBuffer"); t.catch(() => toene.delete(id)); toene.set(id, t); } return toene.get(id); };
  const Bilder = Object.fromEntries(await Promise.all(Object.entries(P.faces).map(async ([name, weg]) => { const i = new Image(); i.src = await alsUrl(await hole(`${wo}/${weg}`, "blob")); await i.decode(); return [name, i]; })));
  // Alle Gesichter in gleicher Größe; Kopf und Sohlen misst das ruhige. So wächst die Figur nicht, wenn sie die Arme hebt
  const muster = Bilder[P.face], B = Math.min(1600, Math.max(64, Math.round(H * (muster.naturalWidth || 100) / (muster.naturalHeight || 220)))), c = document.createElement("canvas"); c.width = B; c.height = H;
  const g0 = c.getContext("2d", { willReadFrequently: true }); g0.drawImage(muster, 0, 0, B, H); const mass = { b: B, h: H, r: rand(g0.getImageData(0, 0, B, H).data, B, H) };

  const LAGEN = [...(P.voice ? [[P.voice, null]] : []), ["Gerät", 1], ["Gerät tiefer", .75], ["Gerät tief", .55]];   // null: vorab gesprochen
  let hoehe, stufe, wo_, gewaehlt, dreht, laut, lage, jetzt = null, neuGemalt = true, geschoben = -1e9, schildAlt = false, schildZeit = 0, offen = false, begruesst = false, spiel = null; const gestellt = new Set();
  const cm = h => h < 1 ? Math.round(h * 100) + " cm" : h.toFixed(2).replace(".", ",") + " m";
  const beschrifte = () => { schildAlt = false; $("armeter").textContent = cm(hoehe); if (+$("arsk").value !== hoehe) $("arsk").value = hoehe; $("artx").textContent = "Text: " + STUFEN[stufe][0]; $("arka").textContent = wo_ === "oben" ? "Blase: oben" : "Blase: vorn";
    $("ardr").textContent = dreht ? "Dreht sich mit" : "Steht fest"; $("arto").textContent = laut ? "Ton: an" : "Ton: aus"; $("arla").textContent = "Stimme: " + LAGEN[lage][0]; };
  // Solange niemand den Platz wählt: unter 1 m über dem Kopf, sonst wie vorgegeben
  const groesse = h => { hoehe = h; const w = gewaehlt || (h < 1 ? "oben" : D.bubble); if (w !== wo_) { wo_ = w; neuGemalt = true; } beschrifte(); };
  const vorgabe = () => { gewaehlt = null; stufe = Math.max(0, STUFEN.findIndex(s => s[0] === D.text)); lage = 0; dreht = D.turns; laut = D.aloud; if (!laut) V.still(); groesse(Math.min(2, Math.max(.3, D.height / 100))); neuGemalt = true; };
  const zeig = (say, frage = "") => { jetzt = { ...say, frage }; neuGemalt = true; }, status = t => { $("arton").textContent = t; $("arton").hidden = !t; };

  // Für die Auswertung in Personas. text/plain, weil eine Vorabfrage des Browsers keine Anmeldung mitbringt. Geht es nicht, merkt der Besucher nichts
  let gespraech = ""; const melde = (e, how) => fetch(wo + "/raum/frage", { method: "POST", credentials: "include", keepalive: true, headers: { "Content-Type": "text/plain" }, body: JSON.stringify({ e, how, g: gespraech }) })
    .then(r => r.ok ? r.json() : {}).then(d => { if (how !== "interview" && d.g) gespraech = d.g; }).catch(() => {});

  // ---- Sprechen
  const sprich = (say, los) => { const [, tief] = LAGEN[lage]; return tief === null && say.tone ? V.spiele(ton(say.tone), los) : V.sprich(say.text, tief ?? 1, los); };
  const lies = async say => { if (!laut || !say.text) return; status("spricht gleich …"); const m = await sprich(say, () => status("spricht")); if (m.ende === "naechster") return;
    status(["fertig", "abgebrochen"].includes(m.ende) ? "" : m.ende === "keine Stimme" ? "Zu diesem Text gibt es keinen Ton, und das Gerät hat keine deutsche Stimme." : "Vorlesen ging nicht. " + m.ende); };
  // Ton aus oder nicht zu haben: Zeit zum Lesen
  const vortrag = async ({ wer, e }) => { const say = wer === "fragt" ? e : e.say; if (wer === "fragt") zeig({ text: "", mood: P.face }, say.text); else { zeig(say); if (e.id) melde(e.id, "interview"); } if (!say.text) return true;
    const lesen = () => new Promise(r => setTimeout(() => r(true), Math.max(2000, say.text.length * 65))); if (!laut) return lesen();
    const m = await sprich(say); return m.ende === "fertig" || !["naechster", "abgebrochen"].includes(m.ende) && lesen(); };
  const zustand = ({ lage: l, nr, von }) => { const an = l === "laeuft" || l === "pause"; $("ariv").hidden = !an; $("arpau").textContent = l === "pause" ? "Weiter" : "Pause"; $("arfr").textContent = an ? "Selbst fragen" : "Fragen";
    if (l === "laeuft") { $("arliste").hidden = true; status(nr ? `Interview: Frage ${nr} von ${von}` : "Interview"); } else if (l === "pause") status("Interview angehalten"); else if (l === "ende") { status("Jetzt fragst du."); klappe("arliste", true); } };
  const beginne = () => { spiel?.aus(); const finde = id => P.questions.find(q => q.id === id);
    spiel = interview({ fragen: IV.order.map(finde).map(q => ({ id: q.id, frage: q.ask, say: q.say })), anfang: IV.intro, ende: IV.end, gruss: { say: P.hello }, pause_ms: 1000 * IV.pause, sage: vortrag, still: () => V.still(), zeige: zustand }); spiel.start(); };
  const antworte = (q, how = "list") => { spiel?.halte(); gestellt.add(q.id); if (how) melde(q.id, how); $("arliste").hidden = true; zeig(q.say, q.ask.text); lies(q.say); };

  // ---- Mündlich fragen: zustimmen, aufnehmen, Text zeigen, erst dann fragen
  let darf = false, runde = 0; const hierhin = new URL(wo).host.split(".").slice(1).join("."), WAS = `Deine Aufnahme geht zur Erkennung an unseren Server (${hierhin}) und wird danach gelöscht. Du siehst den Text und fragst erst dann.`;
  const sende = async (weg, body, ms) => { const r = await fetch(`${wo}/raum/${weg}`, { method: "POST", credentials: "include", headers: { "Content-Type": "text/plain" }, body, signal: AbortSignal.timeout(ms) }), d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || "Das ging gerade nicht."); return d; };
  const satz = f => f.name === "TimeoutError" ? "Das dauert gerade zu lange. Bitte noch einmal." : f instanceof TypeError ? "Keine Verbindung. Bitte noch einmal." : f.message, gleich = t => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const zeigeRecht = () => { if (!P.mic) return; $("arsagt").textContent = darf ? "Sprechen ist erlaubt. " + WAS : `Du kannst ${P.name.split(",")[0]} auch mündlich fragen. ` + WAS; $("arerl").textContent = darf ? "Zurücknehmen" : "Sprechen erlauben"; $("arwid").textContent = darf ? "Sprechen: erlaubt" : "Sprechen: aus"; };
  const frage = async text => { const n = ++runde; $("arverst").hidden = true; status(P.name.split(",")[0] + " überlegt …");
    try { const d = await sende("frage", JSON.stringify({ q: text, how: "voice", g: gespraech }), 60000); if (n !== runde || !offen) return; gespraech = d.g; const q = d.id && P.questions.find(x => x.id === d.id); if (q) return antworte(q, "");
      const say = { text: d.text, mood: d.kind === "unknown" || d.kind === "away" ? P.lost : P.face, klein: d.basis || "", tone: d.tone || "" }; zeig(say, text); lies(say);
    } catch (f) { if (n === runde) status(satz(f)); } };
  const verstanden = ({ text, near }) => { if (!text) return status("Ich habe nichts verstanden. Bitte noch einmal, näher am Mikrofon."); status("");
    const nah = near.map(i => P.questions.find(q => q.id === i)).filter(q => q && gleich(q.ask.text) !== gleich(text)), p = document.createElement("p"); p.textContent = `Ich habe verstanden: „${text}“`;
    const zu = () => { $("arverst").hidden = true; }, reihe = document.createElement("div"); reihe.className = "a-reihe"; reihe.append(knopf("Fragen", () => frage(text)), knopf("Nochmal", () => { zu(); status("Halte „Sprechen“ gedrückt oder tippe es an."); }), knopf("Abbrechen", zu));
    $("arverst").replaceChildren(p, reihe, ...nah.map(q => knopf("Meinst du: " + q.ask.text, () => { zu(); antworte(q, "voice"); }))); klappe(""); $("arverst").hidden = false; };
  const mikro = aufnahme(async (l, w) => { $("arsp").textContent = l === "wartet" ? "Mikrofon startet …" : l === "laeuft" ? w ? "Ich höre zu. Antippen beendet" : "Ich höre zu. Loslassen beendet" : "Sprechen"; if (l === "fehler") return status(w); if (l !== "da") return; const n = ++runde; status("wird erkannt …");
    try { const d = await sende("hoeren?ja=1", w, 45000); if (n === runde && offen) verstanden(d); } catch (f) { if (n === runde) status(satz(f)); } });
  const recht = async an => { darf = false; if (an) try { await erlauben(); darf = true; } catch (f) { zeigeRecht(); return "Der Browser hat das Mikrofon nicht freigegeben."; } else mikro.verwirf(); zeigeRecht(); return ""; };
  if (P.mic) { $("armikro").hidden = false; $("arerl").onclick = async () => { $("are").textContent = await recht(!darf); }; $("arjatext").textContent = WAS; zeigeRecht(); }

  // ---- Knöpfe. Fragen und Einstellungen schließen sich gegenseitig, sonst bleibt der Blick auf die Figur frei
  const knopf = (text, tu) => { const b = document.createElement("button"); b.type = "button"; b.textContent = text; b.onclick = tu; return b; };
  const fuelle = () => { const war = new Set([...(spiel?.gehoert() || []), ...gestellt]), L = [...P.questions].sort((a, b) => war.has(a.id) - war.has(b.id)), ziele = [...document.querySelectorAll("#arziele [data-ziel]")];
    $("arliste").replaceChildren(...L.map(q => knopf((war.has(q.id) ? "✓ " : "") + q.ask.text, () => antworte(q))), ...(IV ? [knopf("Interview von vorn", beginne)] : []), ...ziele.map(z => knopf(z.textContent + " (verlässt den Raum)", () => z.click()))); if (P.note) { const n = document.createElement("p"); n.textContent = "Welche Frage gestellt wird, zählt ohne Namen. " + P.note; $("arliste").append(n); } };
  const klappe = (i, auf = i && $(i).hidden) => { for (const x of FENSTER) $(x).hidden = true; if (auf && i === "arliste") fuelle(); if (i) $(i).hidden = !auf; };
  const tu = { arfr: () => { spiel?.halte(); klappe("arliste"); }, arme: () => klappe("areinst"), arnae: () => spiel?.naechste(), arnoc: () => spiel?.nochmal(), arpau: () => spiel?.pause(),
    artx: () => { stufe = (stufe + 1) % 3; beschrifte(); }, arka: () => { gewaehlt = wo_ = wo_ === "oben" ? "vorn" : "oben"; neuGemalt = true; beschrifte(); }, ardr: () => { dreht = !dreht; beschrifte(); },
    arto: () => { laut = !laut; beschrifte(); if (spiel?.laeuft()) spiel.wiederhole(); else if (laut) lies(jetzt); else { V.still(); status(""); } },
    arla: () => { spiel?.halte(); lage = (lage + 1) % LAGEN.length; beschrifte(); lies(P.probe); }, arvor: vorgabe,
    arwid: async () => { if (darf) await recht(false); else klappe("arja", true); }, arnee: () => klappe(""), arjawohl: async () => { klappe(""); status(await recht(true) || "Halte „Sprechen“ gedrückt oder tippe es an."); } };
  document.addEventListener("visibilitychange", () => { if (document.hidden && offen) { mikro.verwirf(); spiel?.halte(); V.still(); } });

  return {
    vor: () => {                                           // der Raum geht auf
      for (const i in tu) $(i).onclick = tu[i]; $("arsp").onpointerdown = e => { try { $("arsp").setPointerCapture(e.pointerId); } catch {} if (!darf) return klappe("arja", true); runde++; spiel?.halte(); V.still(); klappe(""); status(""); mikro.los(); }; for (const x of ["onpointerup", "onpointercancel"]) $("arsp")[x] = () => mikro.losgelassen(); $("arsp").oncontextmenu = () => false; $("arwid").hidden = !P.mic;
      $("arsk").oninput = () => { hoehe = +$("arsk").value; geschoben = performance.now(); schildAlt = true; }; $("arsk").onchange = () => groesse(+$("arsk").value);
      vorgabe(); begruesst = false; offen = true; zeig(P.hello); status(""); if (P.voice) (async () => { for (const s of [P.hello, IV?.intro, ...P.questions.flatMap(q => [IV && q.ask, q.say]), IV?.end, ...(P.fixed || []).map(tone => ({ tone }))]) if (offen && s?.tone) await ton(s.tone).catch(() => {}); })(); },
    nach: () => { offen = false; runde++; mikro.verwirf(); klappe(""); $("arsp").hidden = true; spiel?.aus(); spiel = null; V.still(); status(""); $("ariv").hidden = true; },
    pause: () => performance.now() - geschoben < 400,
    wechsel: ({ steht }) => { for (const i of ["arfr", "arme"]) $(i).hidden = !steht; $("arsp").hidden = !steht || !P.mic; $("arziele").hidden = true; if (!steht) { klappe(""); return; }
      if (!begruesst) { begruesst = true; if (IV) beginne(); else lies(P.hello); } },
    szene: ({ textur, schatten }) => {
      const bild = textur(B, H), b = 1000, h = Math.round(b / BLASE), sprech = textur(b, h); let F, K, gemalt = null; neuGemalt = true;
      const maleBlase = () => sprech.neu(g => {            // Eine Frage hat keine Spitze: Die Persona sagt sie nicht
        const antwortet = !!jetzt.text, gf = antwortet ? .8 : 1.2, rd = 46, spitze = 60, unten = wo_ === "oben"; let s = 50, frage, antwort, klein, n; const miss = t => g.measureText(t).width;
        do { s -= 2; g.font = `600 ${s * gf}px system-ui`; frage = umbruch(jetzt.frage, miss, b - 2 * rd); g.font = `${s}px system-ui`; antwort = umbruch(jetzt.text, miss, b - 2 * rd); g.font = `${s * .7}px system-ui`; klein = umbruch(jetzt.klein || "", miss, b - 2 * rd); n = klein.length * s * .95 + (klein.length ? s * .4 : 0) + frage.length * s * gf * 1.3 + (frage.length ? s * .5 : 0) + antwort.length * s * 1.28 + 2 * rd; } while (n > h - spitze - 10 && s > 18);
        const y0 = unten ? h - spitze - n : spitze; g.fillStyle = "rgba(255,255,255,.96)"; g.strokeStyle = "#10233f"; g.lineWidth = 6; g.beginPath(); g.roundRect(5, y0, b - 10, n, 44); g.fill(); g.stroke();
        const y = unten ? y0 + n : y0, r = unten ? 1 : -1; if (antwortet) { g.beginPath(); g.moveTo(b / 2 - 40, y - 4 * r); g.lineTo(b / 2, y + (spitze - 8) * r); g.lineTo(b / 2 + 40, y - 4 * r); g.fill(); g.beginPath(); g.moveTo(b / 2 - 40, y); g.lineTo(b / 2, y + (spitze - 8) * r); g.lineTo(b / 2 + 40, y); g.stroke(); }
        let z = y0 + rd; g.textBaseline = "top"; g.fillStyle = "#4a5a75"; g.font = `600 ${s * gf}px system-ui`; for (const t of frage) { g.fillText(t, rd, z); z += s * gf * 1.3; } if (frage.length) z += s * .5;
        g.fillStyle = "#10151d"; g.font = `${s}px system-ui`; for (const t of antwort) { g.fillText(t, rd, z); z += s * 1.28; } if (klein.length) z += s * .4; g.fillStyle = "#4a5a75"; g.font = `${s * .7}px system-ui`; for (const t of klein) { g.fillText(t, rd, z); z += s * .95; } });
      return {
        je({ steht, auge }) {
          if (neuGemalt) { neuGemalt = false; if (jetzt.text || jetzt.frage) maleBlase(); if (gemalt !== jetzt.mood) { gemalt = jetzt.mood; bild.neu(g => g.drawImage(Bilder[gemalt] || muster, 0, 0, B, H)); } }
          const zeit = performance.now(); if (schildAlt && zeit - schildZeit > 125) { schildZeit = zeit; beschrifte(); }   // Beschriften bei jedem Bild ließ ein Tablet abstürzen (xr-probe 0.5.1)
          F = aufsteller(steht, hoehe, auge, mass, dreht); K = jetzt.text || jetzt.frage ? blase(steht, hoehe, auge, wo_, STUFEN[stufe][1]) : null;
          return { figur: F, karte: K, hoehe, gesicht: gemalt, frage: jetzt.frage, sagt: jetzt.text };
        },
        koerper({ male, boden }) { male(schatten, boden(.001), hoehe * .38, hoehe * .2, .6); male(bild, F, F.breite, F.hoehe); },
        karte({ male }) { if (K) male(sprech, K, K.breite, K.hoehe); }
      };
    }
  };
}
