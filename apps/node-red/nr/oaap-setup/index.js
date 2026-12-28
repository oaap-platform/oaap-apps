"use strict";
// Node-RED-Plugin: die Einrichtungstür /oaap/setup (RFC-0104) auf dem
// HTTP-Router der Flows. Plugins laden vor den Flows, also gewinnt diese
// Route gegen einen Flow, der denselben Pfad nimmt.
const path = require("path");
const door = require("./door");
const config = require("./config");
const { Git, readOnly } = require("./git");
const steps = require("./steps");
const targets = require("./targets");
const content = require("./flows");
const dashboard = require("./dashboard");

// RFC-0161: ein Inhalt hat bis 1 MB, dazu die Hülle.
const MAX_BODY = 1280 * 1024;

function readJson(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on("data", (c) => {
      size += c.length;
      if (size > MAX_BODY) { reject(new door.Malformed("body too large")); req.destroy(); return; }
      chunks.push(c);
    });
    req.on("end", () => {
      try { resolve(JSON.parse(Buffer.concat(chunks).toString("utf8") || "null")); }
      catch (e) { reject(new door.Malformed("body is not JSON")); }
    });
    req.on("error", reject);
  });
}

module.exports = function (RED) {
  dashboard.bind(RED);
  const env = process.env;
  const memory = new door.Memory(path.join(RED.settings.userDir || "/data", "oaap", "setup.json"));
  const configGroup = () => env.OAAP_NR_EDIT_GROUP || "";
  const userDir = RED.settings.userDir || "/data";
  const git = new Git(userDir, memory, { label: "oaap-node-red " + (config.origin(env) || "instance") });
  const production = (env.OAAP_INSTANCE_CHANNEL || "").trim() === "production";

  // RFC-0146 Stufe 3: der Schlüssel der Instanz entsteht beim ersten Start.
  git.ensureKey().catch((e) => RED.log.error("oaap-setup: " + e.message));

  // Nach einer Freigabe lädt Node-RED die Flows aus der Datei neu -- über die
  // eigene Admin-API mit dem Schlüssel nur dieses Prozesses.
  async function reload() {
    const port = RED.settings.uiPort || 1880;
    const r = await fetch(`http://127.0.0.1:${port}/editor/flows`, {
      method: "POST",
      headers: { Authorization: "Bearer " + config.localToken(), "Content-Type": "application/json",
                 "Node-RED-API-Version": "v2", "Node-RED-Deployment-Type": "reload" },
      body: JSON.stringify({ flows: [] }),
    });
    if (!r.ok) throw new Error("reload answered " + r.status);
  }

  // RFC-0161: ein Reiter über die eigene Admin-API; die übrigen Flows laufen weiter.
  async function admin(method, where, body, missingIsNull) {
    const r = await fetch(`http://127.0.0.1:${RED.settings.uiPort || 1880}/editor${where}`, {
      method, headers: { Authorization: "Bearer " + config.localToken(), "Content-Type": "application/json", Accept: "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (r.status === 404 && missingIsNull) return null;
    if (!r.ok) throw new Error(`${method} ${where.split("/")[1]} answered ${r.status}: ${(await r.text()).slice(0, 200)}`);
    return r.status === 204 ? {} : r.json();
  }
  const tabs = {
    get: (id) => admin("GET", "/flow/" + encodeURIComponent(id), null, true),
    add: async (flow) => (await admin("POST", "/flow", flow)).id,
    put: (id, flow) => admin("PUT", "/flow/" + encodeURIComponent(id), Object.assign({ id }, flow)),
    del: (id) => admin("DELETE", "/flow/" + encodeURIComponent(id)),
    all: running,
    // Hat dieser Knoten Zugangsdaten? Nur ja oder nein, nie der Wert.
    secret: (id) => { const c = RED.nodes.getCredentials(id); return !!c && Object.values(c).some(Boolean); },
    types: async () => new Set((await admin("GET", "/nodes")).filter((s) => s.enabled && !s.err).flatMap((s) => s.types)),
  };
  const kept = new content.Kept(path.join(userDir, "oaap", "content"));
  const ctxOf = (actor, dry) => ({ api: tabs, memory, kept, env, actor, dry, now: door.now(), readOnly: readOnly(env, memory) });
  // Eine Einrichtung nach der anderen: zwei zugleich legten denselben Inhalt zweimal an.
  let queue = Promise.resolve();
  const inTurn = (fn) => { const p = queue.then(fn); queue = p.catch(() => {}); return p; };

  // F15: was Node-RED gerade laufen hat, um es mit dem Commit zu vergleichen.
  async function running() {
    const port = RED.settings.uiPort || 1880;
    const r = await fetch(`http://127.0.0.1:${port}/editor/flows`, {
      headers: { Authorization: "Bearer " + config.localToken(), "Node-RED-API-Version": "v1" },
    });
    if (!r.ok) throw new Error("flows answered " + r.status);
    return r.json();
  }

  // Test: neue Commits pushen, sobald die Plattform eine Adresse gab.
  if (!production) {
    const t = setInterval(() => {
      git.pushIfAhead(door.now()).then((r) => {
        if (r.pushed) RED.log.info("oaap-setup: pushed " + r.sha.slice(0, 12));
      }).catch((e) => RED.log.warn("oaap-setup: push: " + e.message));
    }, 20000);
    if (t.unref) t.unref();
  }

  function send(res, code, doc) {
    res.status(code).set("Cache-Control", "no-store").json(doc);
  }

  RED.httpNode.get("/oaap/setup", (req, res) => {
    if (!door.authorized(req.get("Authorization"), env.OAAP_SETUP_KEY)) return send(res, 403, { v: 1, error: "forbidden" });
    const kind = String(req.query.kind || "");
    if (kind === "git" || kind === "release") {
      return git.status(running).then((st) => send(res, 200, steps.gitView(kind, st, production, readOnly(env, memory))))
        .catch((e) => { RED.log.error("oaap-setup: " + e); send(res, 500, { v: 1, error: "internal" }); });
    }
    // RFC-0161 Stufe 2: was sich als Vorlage speichern lässt, und ein Stück davon.
    if (kind === "content-export") {
      const id = String(req.query.id || ""), ctx = ctxOf("", true);
      return (id ? content.exportOne(ctx, id) : content.pieces(ctx).then((items) => ({ items })))
        .then((out) => send(res, 200, Object.assign({ v: 1, kind }, id ? { id } : {}, out)))
        .catch((e) => { RED.log.error("oaap-setup: " + e); send(res, 500, { v: 1, error: "internal" }); });
    }
    if (kind === "content") {
      const id = String(req.query.id || "");
      return content.list(ctxOf("", true), id).then((items) => send(res, 200, id
        ? { v: 1, kind, id, state: items.length ? items[0].state : "absent", ready: !!items.length && items[0].state !== "gone", version: items.length ? items[0].version : "" }
        : { v: 1, kind, items }))
        .catch((e) => { RED.log.error("oaap-setup: " + e); send(res, 500, { v: 1, error: "internal" }); });
    }
    // Stufe 4 (D5/D21): die Ziele der laufenden Flows, nur Schema, Host, Port.
    // Bewusst ein Eintrag (id flows), keine Listen-Abfrage: die nennt nie eine Adresse.
    if (kind === "targets") {
      return running().then((flows) => send(res, 200, targets.of(flows)))
        .catch((e) => { RED.log.error("oaap-setup: " + e); send(res, 500, { v: 1, error: "internal" }); });
    }
    const [code, doc] = door.get(kind, String(req.query.id || ""), configGroup(), memory);
    send(res, code, doc);
  });

  RED.httpNode.post("/oaap/setup", async (req, res) => {
    if (!door.authorized(req.get("Authorization"), env.OAAP_SETUP_KEY)) return send(res, 403, { v: 1, error: "forbidden" });
    const actor = door.actorOf(req.get("X-OAAP-Setup-Actor"));
    try {
      // Ein Body-Parser vor uns (http-in) hat vielleicht schon gelesen.
      const body = req.body !== undefined && req._body ? req.body : await readJson(req);
      const split = steps.split(body);
      const [code, doc] = split.rest ? door.post(split.rest, actor, configGroup(), memory) : [200, { v: 1, results: [] }];
      for (const item of split.git) {
        doc.results.push(await steps.apply(item, { git, actor, dry: !!body.dry, production, reload, now: door.now() }));
      }
      for (const item of split.content) {
        const ctx = ctxOf(actor, !!body.dry);
        doc.results.push(await inTurn(() => ("remove" in body ? content.remove(item, ctx) : content.apply(item, ctx))));
      }
      RED.log.info("oaap-setup by " + actor + ": " + JSON.stringify(doc).slice(0, 500));
      send(res, code, doc);
    } catch (e) {
      if (e instanceof door.Malformed) return send(res, 400, { v: 1, error: e.message });
      RED.log.error("oaap-setup: " + e);
      send(res, 500, { v: 1, error: "internal" });
    }
  });

  RED.plugins.registerPlugin("oaap-setup", { type: "oaap-setup" });
};
