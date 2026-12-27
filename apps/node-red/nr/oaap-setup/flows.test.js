"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const door = require("./door");
const steps = require("./steps");
const flows = require("./flows");

const GRANTS = JSON.stringify([{ filter: "oaap-app/t1/halle/#", access: "read" }, { filter: "oaap-app/t1/halle/#", access: "write" }, { filter: "oaap-app/t1/zwei/zustand/#", access: "read" }]);
const inhalt = (version, more) => Object.assign({
  kind: "content", type: "nodered-flow", id: "halle-boden@i1", version, title: "Boden", params: { THEMA: "halle" },
  body: { label: "Halle", info: "", mqtt_trees: { THEMA: ["read", "write"] },
    nodes: [{ id: "h-ein", type: "mqtt in", name: "h-aus", topic: "${THEMA}/+/befehl/#", broker: "h-broker", wires: [["h-aus"]] },
      { id: "h-aus", type: "function", name: "v" + version, func: "return msg; // h-ein", wires: [[]] }],
    configs: [{ id: "h-broker", type: "mqtt-broker", broker: "${OAAP_MQTT_HOST}", credentials: { user: "${OAAP_MQTT_USER}" } }] },
}, more);

function welt(env) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "nr-flow-")), da = new Map([["mensch", { id: "mensch", label: "von Hand", nodes: [], configs: [] }]]);
  let n = 0;
  const kopie = (x) => JSON.parse(JSON.stringify(x));
  const global = { id: "global", configs: [] };
  const api = {
    get: async (id) => id === "global" ? kopie(global) : (da.has(id) ? kopie(da.get(id)) : null),
    add: async (f) => { const id = "t" + ++n; da.set(id, Object.assign(kopie(f), { id })); return id; },
    put: async (id, f) => { if (id === "global") global.configs = kopie(f.configs); else da.set(id, Object.assign(kopie(f), { id })); },
    del: async (id) => { da.delete(id); },
    all: async () => kopie(global.configs).concat([...da.values()].flatMap((t) => [{ id: t.id, type: "tab", label: t.label, disabled: t.disabled, env: t.env }].concat(kopie(t.nodes.concat(t.configs)).map((n) => Object.assign(n, { z: t.id }))))),
    types: async () => new Set(["mqtt in", "function", "mqtt-broker", "ui-base", "ui-page"]),
  };
  const ctx = { api, da, memory: new door.Memory(path.join(dir, "setup.json")), kept: new flows.Kept(path.join(dir, "content")),
    env: Object.assign({ OAAP_MQTT_GRANTS: GRANTS }, env), actor: "jo", now: door.now(), dry: false, readOnly: false };
  return { global, ctx, da, dry: Object.assign({}, ctx, { dry: true }) };
}

test("made, present, own ids, topic and tree filled in", async () => {
  const { ctx, da, dry } = welt();
  const v = await flows.apply(inhalt("1.0.0"), dry);
  assert.equal(v.result, "would_make");
  assert.match(v.note, /1 Knoten mit eigenem Programmcode/);
  assert.match(v.note, /MQTT-Broker der Plattform/);
  assert.equal(da.size, 1);
  assert.equal((await flows.apply(inhalt("1.0.0"), ctx)).result, "made");
  const t = da.get("t1"), [ein, aus] = t.nodes;
  assert.equal(ein.topic, "oaap-app/t1/halle/+/befehl/#");
  assert.deepEqual(ein.wires, [[aus.id]]);
  assert.equal(ein.broker, t.configs[0].id);
  assert.notEqual(ein.id, "h-ein");
  assert.equal(ein.name, "h-aus");                   // ein Name ist keine Kennung
  assert.equal(aus.func, "return msg; // h-ein");
  assert.deepEqual(t.env, [{ name: "THEMA", value: "oaap-app/t1/halle", type: "str" }]);
  assert.equal((await flows.apply(inhalt("1.0.0"), ctx)).result, "present");
  assert.equal((await flows.apply(inhalt("1.0.0"), dry)).result, "present");
  assert.equal(da.size, 2);
});

test("two origins, two tabs, no shared node id", async () => {
  const { ctx, da } = welt();
  await flows.apply(inhalt("1.0.0"), ctx);
  await flows.apply(inhalt("1.0.0", { id: "halle-boden@i2" }), ctx);
  const ids = [...da.values()].flatMap((t) => t.nodes.concat(t.configs)).map((n) => n.id);
  assert.equal(ids.length, 6);
  assert.equal(new Set(ids).size, 6);
});

test("an untouched tab is replaced, undo brings the old one back, then removes", async () => {
  const { ctx, da, dry } = welt();
  await flows.apply(inhalt("1.0.0"), ctx);
  const before = flows.digest(da.get("t1"));
  assert.equal((await flows.apply(inhalt("1.1.0"), dry)).result, "outdated");
  assert.equal((await flows.apply(inhalt("1.1.0"), ctx)).result, "made");
  assert.equal(da.get("t1").nodes[1].name, "v1.1.0");
  const weg = { kind: "content", id: "halle-boden@i1" };
  assert.match((await flows.remove(weg, ctx)).note, /1\.0\.0 ist wieder da/);
  assert.equal(flows.digest(da.get("t1")), before);
  assert.equal((await flows.apply(inhalt("1.0.0"), ctx)).result, "present");
  assert.equal((await flows.remove(weg, ctx)).result, "removed");
  assert.deepEqual([...da.keys()], ["mensch"]);
  assert.equal((await flows.remove(weg, ctx)).result, "gone");
});

test("what a person changed is never overwritten or removed", async () => {
  const { ctx, da, dry } = welt();
  await flows.apply(inhalt("1.0.0"), ctx);
  da.get("t1").nodes[1].name = "meins";
  assert.equal((await flows.apply(inhalt("1.0.0"), dry)).result, "conflict");
  assert.equal((await flows.apply(inhalt("1.1.0"), ctx)).result, "conflict");
  assert.equal((await flows.apply(inhalt("1.1.0", { changed: "keep" }), ctx)).result, "present");
  assert.equal((await flows.remove({ kind: "content", id: "halle-boden@i1" }, ctx)).result, "conflict");
  assert.equal(da.size, 2);
  const r = await flows.apply(inhalt("1.1.0", { changed: "beside" }), ctx);
  assert.deepEqual([r.result, r.id], ["made", "halle-boden@i1+1.1.0"]);
  assert.equal(da.get("t1").nodes[1].name, "meins");
  assert.equal(da.get("t2").disabled, true);          // zwei Schiedsrichter an einem Baum gibt es nicht
  assert.equal((await flows.apply(inhalt("1.1.0", { changed: "beside" }), ctx)).result, "present");
  assert.equal((await flows.remove({ kind: "content", id: r.id }, ctx)).result, "removed");
  assert.equal(da.size, 2);
});

test("a tab a person deleted may be set up again", async () => {
  const { ctx, da } = welt();
  await flows.apply(inhalt("1.0.0"), ctx);
  da.delete("t1");
  assert.equal((await flows.apply(inhalt("1.0.0"), ctx)).result, "made");
});

test("without the grant: the preview says so, the run refuses", async () => {
  const { ctx, da, dry } = welt({ OAAP_MQTT_GRANTS: "[]" });
  const v = await flows.apply(inhalt("1.0.0"), dry);
  assert.equal(v.result, "would_make");
  assert.match(v.note, /mqtt-read halle, mqtt-write halle/);
  assert.equal((await flows.apply(inhalt("1.0.0"), ctx)).result, "refused");
  const teil = welt();                                  // eine Teilfreigabe ist nicht der Baum
  assert.equal((await flows.apply(inhalt("1.0.0", { params: { THEMA: "zwei" } }), teil.ctx)).result, "refused");
  assert.equal(da.size, 1);
});

test("a production instance with a release refuses", async () => {
  const { ctx } = welt();
  assert.equal((await flows.apply(inhalt("1.0.0"), Object.assign({}, ctx, { readOnly: true }))).result, "refused");
});

test("bad bodies are refused with a sentence", async () => {
  const { ctx, da } = welt();
  const mit = (f) => { const i = inhalt("1.0.0"); f(i); return i; };
  for (const [i, why] of [
    [mit((x) => { x.type = "case-process"; }), /nodered-flow/],
    [mit((x) => { x.body.configs[0].credentials.password = "geheim"; }), /Zugangsdaten/],
    [mit((x) => { x.body.nodes[0].type = "subflow:abc"; }), /Subflows/],
    [mit((x) => { x.body.nodes.push({ id: "t", type: "tab" }); }), /tab/],
    [mit((x) => { x.body.nodes[0].type = "exec"; }), /kennt die Knoten nicht: exec/],
    [mit((x) => { x.body.nodes[1].id = "h-ein"; }), /zweimal/],
    [mit((x) => { x.params.OAAP_X = "1"; }), /nicht erlaubt/],
    [mit((x) => { x.id = "../x"; }), /id/],
    [mit((x) => { x.extra = 1; }), /unbekanntes Feld/],
    [mit((x) => { delete x.body; }), /body fehlt/],
  ]) {
    const r = await flows.apply(i, ctx);
    assert.equal(r.result, "refused");
    assert.match(r.note, why);
  }
  assert.equal(da.size, 1);
});

test("a call splits into its kinds, also when it removes", () => {
  const c = { kind: "content", id: "a-b" }, e = { kind: "editors", id: "/a" }, g = { kind: "git", id: "remote", url: "x" };
  let s = steps.split({ v: 1, items: [c, e, g] });
  assert.deepEqual([s.content, s.rest.items, s.git], [[c], [e], [g]]);
  assert.equal(steps.split({ v: 1, items: [c] }).rest, null);
  s = steps.split({ v: 1, remove: [c, e] });
  assert.deepEqual([s.content, s.rest.remove, s.git], [[c], [e], []]);
  assert.equal(steps.split({ v: 1, remove: [c] }).rest, null);
});

test("list names state and version, never the body", async () => {
  const { ctx, da } = welt();
  await flows.apply(inhalt("1.0.0"), ctx);
  assert.deepEqual(await flows.list(ctx), [{ id: "halle-boden@i1", type: "nodered-flow", title: "Boden", version: "1.0.0", state: "present" }]);
  da.get("t1").label = "x";
  assert.equal((await flows.list(ctx, "halle-boden@i1"))[0].state, "changed");
});

const mitSeite = (version, more) => {
  const i = inhalt(version, more);
  i.body.configs.push({ id: "h-base", type: "ui-base", path: "/dashboard" }, { id: "h-page", type: "ui-page", path: "/halle", ui: "h-base" });
  return i;
};
const seite = (t) => t.configs.find((n) => n.type === "ui-page");

test("the dashboard's one base is a person's own, or ours for all tabs", async () => {
  const w = welt();
  w.global.configs.push({ id: "meins", type: "ui-base", path: "/dashboard" });
  await flows.apply(mitSeite("1.0.0"), w.ctx);
  assert.equal(seite(w.da.get("t1")).ui, "meins");
  assert.equal(w.da.get("t1").configs.some((n) => n.type === "ui-base"), false);
  await flows.remove({ kind: "content", id: "halle-boden@i1" }, w.ctx);
  assert.deepEqual(w.global.configs.map((n) => n.id), ["meins"]);

  const v = welt();
  assert.equal((await flows.apply(mitSeite("1.0.0"), v.dry)).result, "would_make");
  assert.equal(v.global.configs.length, 0);
  await flows.apply(mitSeite("1.0.0"), v.ctx);
  assert.equal(seite(v.da.get("t1")).ui, v.global.configs[0].id);
  assert.equal((await flows.apply(mitSeite("1.0.0"), v.ctx)).result, "present");
  assert.equal((await flows.apply(mitSeite("1.1.0"), v.ctx)).result, "made");
  assert.equal(v.global.configs.length, 1);
  v.da.set("m2", { id: "m2", label: "später", nodes: [], configs: [{ id: "mp", type: "ui-page", path: "/x", ui: v.global.configs[0].id }] });
  await flows.remove({ kind: "content", id: "halle-boden@i1" }, v.ctx);
  await flows.remove({ kind: "content", id: "halle-boden@i1" }, v.ctx);
  assert.equal(v.global.configs.length, 1);             // ein Mensch benutzt ihn inzwischen
});

test("our base goes when nobody needs it; a base of one tab only is said", async () => {
  const v = welt();
  await flows.apply(mitSeite("1.0.0"), v.ctx);
  await flows.remove({ kind: "content", id: "halle-boden@i1" }, v.ctx);
  assert.equal(v.global.configs.length, 0);
  v.da.get("mensch").configs.push({ id: "eng", type: "ui-base", path: "/dashboard" });
  const r = await flows.apply(mitSeite("1.0.0"), v.ctx);
  assert.equal(r.result, "refused");
  assert.match(r.note, /alle Flows/);
});

test("the same page twice is refused before it breaks both", async () => {
  const w = welt();
  await flows.apply(mitSeite("1.0.0"), w.ctx);
  const r = await flows.apply(mitSeite("1.0.0", { id: "halle-boden@i2" }), w.ctx);
  assert.equal(r.result, "refused");
  assert.match(r.note, /eigene Instanz/);
  w.da.get("t1").nodes[0].name = "meins";
  assert.equal((await flows.apply(mitSeite("1.1.0", { changed: "beside" }), w.ctx)).result, "made");
});

// --- „Als Vorlage speichern“ (Stufe 2)
const raus = async (w, id) => flows.exportOne(w.ctx, id);
const wieder = (piece, params) => ({ kind: "content", type: "nodered-flow", id: "eigen@eigen", version: "1.0.0", title: piece.title, params, body: piece.body });

test("a tab set up from a content is saved as that content again", async () => {
  const w = welt();
  await flows.apply(mitSeite("1.0.0"), w.ctx);
  assert.deepEqual((await flows.pieces(w.ctx)).map((p) => [p.id, p.title, p.can]), [["mensch", "von Hand", false], ["t1", "Halle", true]]);
  const r = await raus(w, "t1"), b = r.piece.body;
  assert.equal(b.nodes[0].topic, "${THEMA}/+/befehl/#");
  assert.deepEqual(b.nodes.map((n) => n.id).sort(), ["h-aus", "h-ein"]);           // ohne die Vorsilbe der Verwendung
  assert.deepEqual(b.mqtt_trees, { THEMA: ["read", "write"] });
  assert.equal("default" in r.piece.params.THEMA, false);                           // der andere Mandant nennt seine App
  assert.deepEqual(b.configs.find((n) => n.type === "mqtt-broker").credentials, { user: "${OAAP_MQTT_USER}", password: "${OAAP_MQTT_PASSWORD}" });
  assert.equal(b.configs.filter((n) => n.type === "ui-base").length, 1);            // der gemeinsame Grundknoten geht mit
  // und in einer anderen Instanz mit einer anderen App
  const z = welt({ OAAP_MQTT_GRANTS: JSON.stringify(["read", "write"].map((access) => ({ filter: "oaap-app/t2/saal/#", access }))) });
  assert.equal((await flows.apply(wieder(r.piece, { THEMA: "saal" }), z.ctx)).result, "made");
  assert.equal(z.da.get("t1").nodes[0].topic, "oaap-app/t2/saal/+/befehl/#");
});

test("a tab made by hand: shared config nodes, own topics, groups, credentials", async () => {
  const w = welt();
  w.global.configs.push({ id: "br", type: "mqtt-broker", name: "Haus", broker: "mqtt.example", tls: "tls1" }, { id: "tls1", type: "tls-config", name: "t" }, { id: "fremd", type: "tls-config", name: "nicht gebraucht" });
  w.da.set("hand", { id: "hand", label: "Meins", configs: [], env: [{ name: "GRENZE", value: "5", type: "str" }, { name: "geheim", value: "", type: "cred" }], nodes: [
    { id: "a1", type: "mqtt in", topic: "oaap-app/t1/halle/zustand", broker: "br", g: "g1", wires: [["f1"]] },
    { id: "f1", type: "function", name: "F", func: "// oaap-app/t1/halle/x", wires: [["o1"]] },
    { id: "o1", type: "mqtt out", topic: "oaap-app/t1/halle/befehl", broker: "br", wires: [] }] });
  w.ctx.api.secret = (id) => id === "br";
  const r = await raus(w, "hand"), b = r.piece.body;
  assert.deepEqual(b.configs.map((n) => n.id).sort(), ["br", "tls1"]);
  assert.equal(b.nodes[0].topic, "${THEMA}/zustand");
  assert.deepEqual(b.mqtt_trees, { THEMA: ["read", "write"] });
  assert.equal(r.piece.params.GRENZE.default, "5");
  assert.equal(JSON.stringify(b).includes('"g"'), false);
  assert.match(r.notes.join("\n"), /„Haus“ hat Zugangsdaten/);
  assert.match(r.notes.join("\n"), /steht der MQTT-Bereich oaap-app\/t1\/halle fest drin/);
  assert.match(r.notes.join("\n"), /geheim/);
});

test("bait: what is no single tab is not handed out, with the reason", async () => {
  const w = welt();
  w.da.set("x", { id: "x", label: "X", configs: [], nodes: [{ id: "l1", type: "link out", links: ["l2"], wires: [] }] });
  w.da.set("y", { id: "y", label: "Y", configs: [], nodes: [{ id: "l2", type: "link in", name: "Ziel", links: ["l1"], wires: [[]] }] });
  w.da.set("s", { id: "s", label: "S", configs: [], nodes: [{ id: "s1", type: "subflow:abc", wires: [] }] });
  assert.match((await raus(w, "x")).note, /hängt mit einem anderen zusammen .*„Ziel“ auf „Y“/);
  assert.match((await raus(w, "s")).note, /Subflow/);
  assert.match((await raus(w, "mensch")).note, /lässt sich der Reiter nicht speichern/);
  assert.match((await raus(w, "gibtsnicht")).note, /nicht mehr/);
});

test("the short name of an instance is enough when it is clear", () => {
  const g = (...n) => ({ OAAP_MQTT_GRANTS: JSON.stringify(n.map((x) => ({ filter: `oaap-app/t/${x}/#`, access: "read" }))) });
  const i = (v) => ({ params: { THEMA: v }, body: { mqtt_trees: { THEMA: ["read"] } } });
  assert.deepEqual(flows.resolveTrees(i("saal"), g("verein-saal", "verein-hof")), [{ THEMA: "oaap-app/t/verein-saal" }, []]);
  assert.deepEqual(flows.resolveTrees(i("saal"), g("verein-saal", "saal"))[0], { THEMA: "oaap-app/t/saal" });
  assert.equal(flows.resolveTrees(i("saal"), g("a-saal", "b-saal"))[1].length, 1);   // zweideutig: nicht raten
  assert.equal(flows.resolveTrees(i(""), g("a-saal"))[1].length, 1);
});

test("own content without the grant stops in the preview already", async () => {
  const w = welt({ OAAP_MQTT_GRANTS: "[]" });
  assert.equal((await flows.apply(inhalt("1.0.0"), w.dry)).result, "would_make");            // eine App: der Lauf gibt sie vorher
  const r = await flows.apply(inhalt("1.0.0", { id: "boden@eigen" }), w.dry);
  assert.equal(r.result, "refused");
  assert.match(r.note, /Zuerst freigeben .*mqtt-read halle, mqtt-write halle/);
});

test("the description names the code of dashboard templates (CS 1350)", () => {
  const say = (...types) => flows.describe({ label: "x", nodes: types.map((type, i) => ({ id: "n" + i, type })), configs: [] });
  assert.match(say("ui-template"), /1 eigene Vorlage im Dashboard, deren Programmcode/);
  assert.match(say("ui-template", "ui-template", "function"), /1 Knoten mit eigenem Programmcode; 2 eigene Vorlagen im Dashboard/);
  assert.doesNotMatch(say("ui-page", "template"), /Programmcode/);
});
