"use strict";
// CS 1379: was ein Browser an Dashboard 2.0 schicken darf. Dashboard 1.39.0
// nimmt von jedem Betrachter Nachrichten für JEDEN Baustein an und behandelt
// `ui_update` darin wie aus dem Flow: Die Vorlage eines ui-template ließ sich
// für alle ersetzen, samt Skript. Hier kommt nur durch, was ein Baustein
// selbst schickt; wie er aussieht und was er anzeigt, bestimmt der Flow.

// Eingaben, deren Wert alle sehen (widget-change). Alles andere Eingebaute
// zeigt nur an oder meldet über widget-action, das nichts speichert.
const CHANGE = new Set(["ui-button-group", "ui-dropdown", "ui-number-input", "ui-radio-group", "ui-slider", "ui-switch", "ui-text-input"]);
const BUILTIN = new Set([...CHANGE, "ui-audio", "ui-button", "ui-chart", "ui-control", "ui-event", "ui-file-input", "ui-form",
  "ui-gauge", "ui-markdown", "ui-notification", "ui-progress", "ui-spacer", "ui-table", "ui-text"]);
// Damit stellt ein Flow Bausteine ein oder wählt Empfänger; ein Browser nie.
const FLOW_ONLY = ["ui_update", "_client", "enabled", "visible", "class", "options"];
// Eine Vorlage, die nie sendet, bekommt auch nichts: ihr Wert gehört dem Flow.
const SENDS = /\bsend\b|\bsubmit\b|\$socket\b/;

function clean(msg) {
  if (msg && typeof msg === "object") for (const k of FLOW_ONLY) delete msg[k];
  return msg;
}

// [Ereignis, Baustein, Nachricht] -> der Grund, es nicht anzunehmen, oder "".
// Die Nachricht wird dabei von den Angaben befreit, die nur ein Flow macht.
function check(args, look) {
  const [event, id, msg] = args;
  if (event === "widget-load") return "";
  if (event === "widget-send" || event === "widget-action" || event === "widget-change") {
    if (typeof id !== "string") return "ohne Baustein";
    const w = look(id);
    if (!w) return "Baustein unbekannt";
    if (w.type === "ui-template" ? !SENDS.test(w.format)
      : event === "widget-change" ? BUILTIN.has(w.type) && !CHANGE.has(w.type)
        : event === "widget-send" && BUILTIN.has(w.type)) return `${event} an ${w.type}`;
    // Ein Wert darf eine Liste sein; er landet in msg.payload.
    if (event === "widget-change") { clean(msg); return ""; }
  }
  for (const a of args.slice(1)) {
    if (!Array.isArray(a)) { clean(a); continue; }
    // Eine Liste sind mehrere Nachrichten. Verschachtelt gingen sie ohne
    // Absender an alle Browser weiter (CS 1375).
    if (a.some((m) => !m || typeof m !== "object" || Array.isArray(m))) return "Liste in der Liste";
    a.forEach(clean);
  }
  return "";
}

let RED = null;
const known = new WeakMap();       // Laufzeitknoten -> {type, format}; ein Deploy legt neue an
function look(id) {
  const node = RED && RED.nodes.getNode(id);
  if (!node) return null;
  if (!known.has(node)) {
    let format = "";
    if (node.type === "ui-template") RED.nodes.eachNode((n) => { if (n.id === (node._alias || id)) format = String(n.format || ""); });
    known.set(node, { type: node.type, format });
  }
  return known.get(node);
}

const told = new Map();
function tell(why) {               // höchstens einmal je Minute und Grund
  const now = Date.now();
  if (now - (told.get(why) || 0) < 60000) return;
  if (told.size > 200) told.clear();
  told.set(why, now);
  console.warn("oaap-node-red: vom Browser nicht angenommen: " + why);
}

// settings.dashboard.ioMiddleware. Die ersten Zeilen sind die Vorgabe von
// Dashboard 1.39.0 (nodes/config/ui_base.js): eine eigene ersetzt sie.
function ioMiddleware(socket, next) {
  if (socket.client.conn.request.url.indexOf("transport=websocket") !== -1) { socket.client.conn.close(); return; }
  if (socket.handshake.xdomain !== false) { socket.disconnect(true); return; }
  socket.use((args, pass) => {
    let why;
    try { why = check(args, look); } catch (e) { why = "unlesbar"; }
    if (why) tell(why); else pass();
  });
  next();
}

module.exports = { check, ioMiddleware, bind: (red) => { RED = red; } };
