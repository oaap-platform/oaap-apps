// 0.50.0 (RFC-0165): wo die Tafel steht und an welchem Etikett. Reines Rechnen, geprüft von test_look.mjs.
export const LABEL = /[?&]karte=([2-9A-HJKMNP-Z]{10})(?:&|#|$)/;
export const labelOf = t => (LABEL.exec(t || "") || ["", ""])[1];

// 0.56.0 (RFC-0167): ein Etikett aus der App Assets desselben Mandanten, https://<app>.<mandant>.<knoten>/e/<kennung>, auch in
// Großbuchstaben. Zurück kommt die Adresse zum Nachschlagen; home ist location. Andere Namen werden nie gefragt.
export function assetOf(t, home){
  const m = /^(https?:)\/\/([a-z0-9.-]+(?::\d+)?)\/e\/([2-9A-HJKMNP-Z]{10})$/i.exec(t || ""), up = h => h.split(":")[0].split(".").slice(1).join(".");
  if (!m || m[1].toLowerCase() !== home.protocol) return "";
  const host = m[2].toLowerCase(), above = up(host);
  return above.includes(".") && above === up(home.host.toLowerCase()) ? home.protocol + "//" + host + "/e/" + m[3].toUpperCase() : "";
}
// Wohin es führt, sagt Assets nur der App, zu der es führt. Leer: nicht hierher, oder nicht zu erfahren
export async function follow(url, home, get = fetch){
  const stop = new AbortController(), t = setTimeout(() => stop.abort(), 8000);
  try {
    const r = await get(url + "?ziel=1", {credentials: "include", redirect: "error", referrerPolicy: "no-referrer", signal: stop.signal});
    const go = r.ok ? (await r.json()).go : "";
    return typeof go === "string" && new URL(go).origin === home.origin ? labelOf(go) : "";
  } catch (e) { return ""; }
  finally { clearTimeout(t); }
}

// Das Etikett mit der Tafel: das angetippte, solange es im Bild ist, sonst das größte
export function pick(found, chosen){
  if (chosen && found.some(f => f.code === chosen)) return chosen;
  let best = null;
  for (const f of found) if (!best || f.size > best.size) best = f;
  return best ? best.code : "";
}

// Kasten um die vier Ecken, von Bildpunkten der Kamera in Punkte der Bühne (Bild ganz sichtbar, mittig)
export function frame(corners, pic, stage){
  const s = Math.min(stage.w / pic.w, stage.h / pic.h), ox = (stage.w - pic.w * s) / 2, oy = (stage.h - pic.h * s) / 2;
  const p = corners.map(([x, y]) => [x * s + ox, y * s + oy]), xs = p.map(q => q[0]), ys = p.map(q => q[1]);
  return {points: p, l: Math.min(...xs), r: Math.max(...xs), t: Math.min(...ys), b: Math.max(...ys)};
}

// Rechts neben dem Etikett, sonst links, darunter, darüber; passt nichts, unten am Rand
export function lay(box, size, stage, gap = 14, edge = 6){
  const mid = (v, room, len) => Math.max(edge, Math.min(v, room - len - edge));
  const y = mid(box.t, stage.h, size.h), x = mid((box.l + box.r - size.w) / 2, stage.w, size.w);
  if (box.r + gap + size.w + edge <= stage.w) return {x: box.r + gap, y};
  if (box.l - gap - size.w >= edge) return {x: box.l - gap - size.w, y};
  if (box.b + gap + size.h + edge <= stage.h) return {x, y: box.b + gap};
  if (box.t - gap - size.h >= edge) return {x, y: box.t - gap - size.h};
  return {x, y: stage.h - size.h - edge};
}

export const age = s => s < 1.5 ? "gerade eben" : s < 90 ? "vor " + Math.round(s) + " Sekunden" : "vor " + Math.round(s / 60) + " Minuten";
