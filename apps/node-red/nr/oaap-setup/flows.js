"use strict";
// Die Art `content` der Einrichtungstür (RFC-0161): ein Inhalt vom Typ nodered-flow
// ist EIN Reiter mit seinen Konfigurationsknoten.
//
//     {"kind": "content", "type": "nodered-flow", "id": "halle-boden@<Herkunft>",
//      "version": "1.0.0", "title": "…", "params": {"THEMA": "hallenteams"},
//      "changed": "stop" | "keep" | "beside",
//      "body": {"label", "info", "nodes": [], "configs": [], "mqtt_trees": {"THEMA": ["read", "write"]}}}
//
// Was ein Mensch am Reiter geändert hat, wird nie überschrieben. Der Vergleich läuft
// gegen den Stand, den Node-RED nach dem Einrichten zurückgab.
// Getrennt von index.js, damit es ohne Node-RED prüfbar ist: `api` spricht die Admin-API.

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const targets = require("./targets");

const TYPE = "nodered-flow";
const FIELDS = ["kind", "type", "id", "version", "title", "params", "changed", "body"];
const BODY_FIELDS = ["label", "info", "nodes", "configs", "mqtt_trees"];
const CHANGED = ["stop", "keep", "beside"];
const ID = /^[a-z0-9][a-z0-9-]{0,62}(@[a-zA-Z0-9._-]{1,64})?(\+[0-9][0-9a-z.-]{0,30})?$/;
const VERSION = /^[0-9]+\.[0-9]+\.[0-9]+(-[0-9a-z.]+)?$/;
const NAME = /^[A-Z][A-Z0-9_]{0,30}$/;
const ENV_REF = /^\$\{[A-Z][A-Z0-9_]*\}$/;
const MAX_NODES = 500;
// Dashboard 2.0 verträgt nur EINEN Grundknoten je Instanz: Mit einem zweiten zeigt keine Seite
// mehr etwas, auch die eines Menschen nicht (gemessen 24.12.2026). Der Inhalt benutzt also den
// vorhandenen; gibt es keinen, legt die Tür einen für alle Reiter an.
const BASE = "ui-base", BASE_ID = "oaap-ui-base", BASE_KEY = "shared:" + BASE;
// Felder, in denen ein Text zufällig wie eine Knotenkennung aussehen darf
const FREE_TEXT = new Set(["type", "name", "label", "info", "func", "initialize", "finalize", "format", "topic", "head"]);

const sha = (x) => crypto.createHash("sha256").update(x).digest("hex");

function canonical(v) {
  if (Array.isArray(v)) return v.map(canonical);
  if (v && typeof v === "object") return Object.fromEntries(Object.keys(v).sort().map((k) => [k, canonical(v[k])]));
  return v;
}

const isObject = (x) => !!x && typeof x === "object" && !Array.isArray(x);

// '' oder der Satz, warum dieser Inhalt nicht genommen wird.
function check(item) {
  for (const f of Object.keys(item)) if (!FIELDS.includes(f)) return `unbekanntes Feld ${JSON.stringify(f)}`;
  if (item.type !== TYPE) return `Node-RED nimmt nur Inhalte vom Typ ${TYPE}, nicht ${JSON.stringify(item.type)}`;
  if (!ID.test(item.id || "")) return "id: klein geschrieben, zum Beispiel halle-boden";
  if (!VERSION.test(item.version || "")) return "version: x.y.z";
  if (item.changed !== undefined && !CHANGED.includes(item.changed)) return "changed: " + CHANGED.join(", ");
  const p = item.params === undefined ? {} : item.params;
  if (!isObject(p)) return "params: ein Objekt";
  for (const [k, v] of Object.entries(p)) {
    if (!NAME.test(k) || k.startsWith("OAAP_") || k.startsWith("NR_")) return `params: der Name ${JSON.stringify(k)} ist nicht erlaubt`;
    if (typeof v !== "string" || v.length > 500) return `params: ${k} ist ein Text bis 500 Zeichen`;
  }
  const b = item.body;
  if (!isObject(b)) return "body fehlt";
  for (const f of Object.keys(b)) if (!BODY_FIELDS.includes(f)) return `body: unbekanntes Feld ${JSON.stringify(f)}`;
  if (typeof b.label !== "string" || !b.label.trim() || b.label.length > 80) return "body.label: der Name des Reiters, bis 80 Zeichen";
  if (b.info !== undefined && typeof b.info !== "string") return "body.info: ein Text";
  if (!Array.isArray(b.nodes) || !b.nodes.length || !Array.isArray(b.configs)) return "body.nodes und body.configs sind Listen, nodes ist nicht leer";
  if (b.nodes.length + b.configs.length > MAX_NODES) return `höchstens ${MAX_NODES} Knoten`;
  const seen = new Set();
  for (const n of b.nodes.concat(b.configs)) {
    if (!isObject(n) || typeof n.id !== "string" || !n.id || typeof n.type !== "string" || !n.type) return "jeder Knoten braucht id und type";
    if (seen.has(n.id)) return `die Kennung ${n.id} kommt zweimal vor`;
    seen.add(n.id);
    if (n.type === "tab" || n.type === "group" || n.type === "subflow" || n.type.startsWith("subflow:")) return `Knoten vom Typ ${n.type} nimmt die Tür nicht: ein Inhalt ist ein Reiter ohne Subflows und Gruppen`;
    if (n.credentials !== undefined) {
      if (!isObject(n.credentials) || Object.values(n.credentials).some((v) => typeof v !== "string" || !ENV_REF.test(v))) return `Knoten ${n.name || n.id}: Zugangsdaten stehen nie im Inhalt, nur Namen aus der Umgebung wie \${OAAP_MQTT_USER}`;
    }
  }
  const t = b.mqtt_trees === undefined ? {} : b.mqtt_trees;
  if (!isObject(t)) return "body.mqtt_trees: ein Objekt";
  for (const [k, v] of Object.entries(t)) {
    if (!(k in p)) return `body.mqtt_trees: ${k} ist kein Wert dieses Inhalts`;
    if (!Array.isArray(v) || !v.length || v.some((a) => a !== "read" && a !== "write")) return `body.mqtt_trees.${k}: read und/oder write`;
  }
  return "";
}

// Aus dem Namen einer App-Instanz ihr Themenbaum (RFC-0162): nur, was die Freigaben
// dieser Instanz ganz öffnen. -> [Werte, was fehlt]
function resolveTrees(item, env) {
  const values = Object.assign({}, item.params || {});
  let grants = [];
  try { grants = JSON.parse(env.OAAP_MQTT_GRANTS || "[]"); } catch (e) { /* keine */ }
  if (!Array.isArray(grants)) grants = [];
  const missing = [];
  // Ein Mensch nennt die Instanz, wie er sie sieht („saal“); im Thema steht sie mit dem Mandanten davor
  // („verein-saal“). Der kurze Name gilt, wenn er unter den Freigaben genau eine Instanz meint.
  const names = [...new Set(grants.filter((g) => g && typeof g.filter === "string").map((g) => g.filter.replace(/\/#$/, "").split("/")).filter((s) => s.length === 3).map((s) => s[2]))];
  const full = (v) => { const hits = names.includes(v) ? [v] : names.filter((n) => v && n.endsWith("-" + v)); return hits.length === 1 ? hits[0] : v; };
  for (const [name, needs] of Object.entries(item.body.mqtt_trees || {})) {
    let tree = "";
    for (const access of needs) {
      const hit = grants.filter((g) => g && g.access === access && typeof g.filter === "string")
        .map((g) => g.filter.replace(/\/#$/, "")).find((f) => { const s = f.split("/"); return s.length === 3 && s[2] === full(values[name]); });
      if (!hit) missing.push(`mqtt-${access} ${values[name]}`);
      else tree = hit;
    }
    if (tree) values[name] = tree;
  }
  return [values, missing];
}

// Der Reiter, wie ihn POST /flow nimmt. Jede Verwendung bekommt eigene Kennungen.
function build(item, key, values, disabled, base) {
  const pre = sha(key).slice(0, 8) + "-";
  const all = item.body.nodes.concat(item.body.configs);
  const ids = new Set(all.map((n) => n.id));
  const bases = new Set(all.filter((n) => n.type === BASE).map((n) => n.id));
  const swap = (v, field) => {
    if (typeof v === "string") return FREE_TEXT.has(field) || !ids.has(v) ? v : bases.has(v) ? base : pre + v;
    if (Array.isArray(v)) return v.map((x) => swap(x, field));
    if (isObject(v)) return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, swap(x, k)]));
    return v;
  };
  const one = (n) => {
    const out = swap(n, "");
    delete out.z;
    // Node-RED setzt eine Variable nur ein, wenn sie der ganze Wert ist; Themen brauchen sie mittendrin.
    if (typeof out.topic === "string") out.topic = out.topic.replace(/\$\{([A-Z][A-Z0-9_]*)\}/g, (m, k) => (k in values ? values[k] : m));
    return out;
  };
  return {
    label: item.body.label, info: item.body.info || "", disabled: !!disabled,
    env: Object.entries(values).map(([name, value]) => ({ name, value, type: "str" })),
    nodes: item.body.nodes.map(one), configs: item.body.configs.filter((n) => n.type !== BASE).map(one),
  };
}

// Der Grundknoten des Dashboards und die Seiten der anderen. -> {base, make, refuse}
async function dashboard(item, ctx, ownTab, disabled) {
  const want = item.body.configs.filter((n) => n.type === BASE), pages = item.body.configs.filter((n) => n.type === "ui-page");
  if (!want.length && !pages.length) return {};
  if (want.length > 1) return { refuse: "body.configs: höchstens ein Knoten ui-base" };
  const all = await ctx.api.all(), tabs = new Map(all.filter((n) => n.type === "tab").map((n) => [n.id, n]));
  const alive = all.filter((n) => n.z !== ownTab && !(tabs.get(n.z) || {}).disabled);
  if (!disabled) {
    for (const p of pages) {
      const hit = alive.find((n) => n.type === "ui-page" && n.path === p.path);
      if (hit) return { refuse: `die Seite /dashboard${p.path} gibt es in diesem Node-RED schon${tabs.has(hit.z) ? ` (Reiter „${tabs.get(hit.z).label}“)` : ""}; für eine zweite eine eigene Instanz nehmen` };
    }
  }
  if (!want.length) return {};
  const have = alive.filter((n) => n.type === BASE), hit = have.find((n) => !n.z);
  if (hit) return { base: hit.id };
  if (have.length) return { refuse: `der Grundknoten des Dashboards (ui-base) gilt nur für den Reiter „${(tabs.get(have[0].z) || {}).label || "?"}“; im Editor auf „alle Flows“ stellen` };
  const make = Object.assign({}, want[0], { id: BASE_ID });
  delete make.z;
  return { base: BASE_ID, make };
}

async function makeBase(node, ctx) {
  const g = await ctx.api.get("global");
  await ctx.api.put("global", Object.assign({}, g, { configs: (g.configs || []).concat(node) }));
  ctx.memory.put(BASE_KEY, { actor: ctx.actor, at: ctx.now, id: node.id });
}

// Den selbst angelegten Grundknoten wieder weg, sobald ihn keine Seite mehr braucht.
async function dropBase(ctx) {
  const mine = ctx.memory.made()[BASE_KEY];
  if (!mine || (await ctx.api.all()).some((n) => n.ui === mine.id)) return;
  const g = await ctx.api.get("global");
  await ctx.api.put("global", Object.assign({}, g, { configs: (g.configs || []).filter((n) => n.id !== mine.id) }));
  ctx.memory.drop(BASE_KEY);
}

// Was ein Mensch ändern könnte, in fester Reihenfolge; Zugangsdaten gibt Node-RED nicht her.
function digest(flow) {
  const plain = (n) => { const c = Object.assign({}, n); delete c.z; delete c.credentials; return canonical(c); };
  const list = (flow.nodes || []).concat(flow.configs || []).map(plain).sort((a, b) => (a.id < b.id ? -1 : 1));
  return sha(JSON.stringify([flow.label || "", flow.info || "", !!flow.disabled, canonical(flow.env || []), list]));
}

// Was der Flow tut, in Sätzen für den, der ihn freigibt (RFC-0161 §5.1).
function describe(body) {
  const all = body.nodes.concat(body.configs), n = (f) => all.filter(f).length;
  const out = [`ein Reiter „${body.label}“ mit ${body.nodes.length} Knoten`];
  const fn = n((x) => x.type === "function");
  if (fn) out.push(fn === 1 ? "1 Knoten mit eigenem Programmcode" : `${fn} Knoten mit eigenem Programmcode`);
  const ui = n((x) => x.type === "ui-template");
  if (ui) out.push(`${ui === 1 ? "1 eigene Vorlage" : ui + " eigene Vorlagen"} im Dashboard, deren Programmcode beim Betrachten im Browser läuft`);
  if (n((x) => x.type === "file" || x.type === "file in")) out.push("liest oder schreibt Dateien im Speicher der Instanz");
  if (n((x) => x.type === "http in")) out.push("nimmt Aufrufe von außen an");
  if (n((x) => x.type === "ui-page" || x.type === "ui-template")) out.push("zeigt eine Seite im Dashboard");
  if (n((x) => x.type === "mqtt-broker" && x.broker === "${OAAP_MQTT_HOST}")) out.push("spricht mit dem MQTT-Broker der Plattform");
  const t = targets.of(all);
  if (t.items.length) out.push("spricht nach außen mit " + t.items.map((i) => i.id).join(", "));
  if (t.runtime.length) out.push("Ziele, die erst beim Lauf feststehen: " + t.runtime.map((i) => i.type).join(", "));
  return out.join("; ");
}

// Die ausgelieferte Fassung je Inhalt liegt neben setup.json, für den Rückbau.
class Kept {
  constructor(dir) { this.dir = dir; }
  file(key, what) { return path.join(this.dir, sha(key).slice(0, 24) + "." + what + ".json"); }
  read(key, what) { try { return JSON.parse(fs.readFileSync(this.file(key, what), "utf8")); } catch (e) { return null; } }
  write(key, what, item) {
    fs.mkdirSync(this.dir, { recursive: true });
    const f = this.file(key, what);
    fs.writeFileSync(f + ".new", JSON.stringify(item), "utf8");
    fs.renameSync(f + ".new", f);
  }
  drop(key, what) { fs.rmSync(this.file(key, what), { force: true }); }
}

const row = (item, id, result, note) => ({ kind: "content", id: id || item.id, result, note: note || "" });
const memKey = (id) => "content:" + id;

// ctx: {api, memory, kept, env, actor, now, dry, readOnly}
//   api.all() -> alle Knoten als Liste, api.get(id) -> Reiter ("global": was für alle gilt) | null, api.add(flow) -> id, api.put(id, flow), api.del(id), api.types() -> Set
async function apply(item, ctx) {
  const bad = check(item);
  if (bad) return row(item, "", "refused", bad);
  if (ctx.readOnly) return row(item, "", "refused", "Diese Produktionsinstanz nimmt Flows nur über eine Freigabe aus ihrer Testinstanz");
  const types = await ctx.api.types();
  const lacks = [...new Set(item.body.nodes.concat(item.body.configs).map((n) => n.type))].filter((t) => t !== "junction" && !types.has(t));
  if (lacks.length) return row(item, "", "refused", "Diese Instanz kennt die Knoten nicht: " + lacks.join(", "));
  const [values, missing] = resolveTrees(item, ctx.env);
  const want = sha(JSON.stringify(canonical([item.version, values, item.body])));
  const about = describe(item.body);
  const old = ctx.memory.made()[memKey(item.id)];
  const now = old ? await ctx.api.get(old.tab) : null;
  // Bei der Einrichtung einer App gibt ein früherer Schritt die Rechte; einen eigenen Inhalt (@eigen)
  // richtet niemand sonst ein, darum hält schon die Vorschau an.
  if (missing.length && (!ctx.dry || /@eigen$/.test(item.id))) return row(item, "", "refused", "Zuerst freigeben (Rechte je Instanz): " + missing.join(", "));
  const later = missing.length ? "; braucht vorher die Freigabe " + missing.join(", ") : "";

  if (now && digest(now) !== old.digest) {
    if (item.changed === "keep") return row(item, "", "present", "von Hand geändert, bleibt so");
    if (item.changed !== "beside") return row(item, "", "conflict", `der Reiter „${now.label}“ wurde von Hand geändert und wird nicht überschrieben; behalten oder die Fassung ${item.version} daneben legen`);
    const id = item.id + "+" + item.version, has = ctx.memory.made()[memKey(id)];
    if (has && await ctx.api.get(has.tab)) return row(item, id, "present", "liegt schon daneben");
    const d = await dashboard(item, ctx, "", true);
    if (d.refuse) return row(item, id, "refused", d.refuse);
    if (ctx.dry) return row(item, id, "would_make", "kommt daneben, ausgeschaltet; der geänderte Reiter bleibt" + later);
    if (d.make) await makeBase(d.make, ctx);
    await store(item, id, build(item, id, values, true, d.base), want, null, ctx);
    return row(item, id, "made", "liegt daneben, ausgeschaltet; der geänderte Reiter bleibt");
  }
  if (now && old.want === want) return row(item, "", "present", "Fassung " + item.version);
  const d = await dashboard(item, ctx, now ? old.tab : "", false);
  if (d.refuse) return row(item, "", "refused", d.refuse);
  const flow = build(item, item.id, values, false, d.base);
  if (d.make && !ctx.dry) await makeBase(d.make, ctx);
  if (now) {
    const say = `eingerichtet ist ${old.version}, neu ist ${item.version}`;
    if (ctx.dry) return row(item, "", "outdated", say + "; wird ersetzt: " + about + later);
    await store(item, item.id, flow, want, old.tab, ctx);
    return row(item, "", "made", say + "; ersetzt");
  }
  if (ctx.dry) return row(item, "", "would_make", about + later);
  await store(item, item.id, flow, want, null, ctx);
  return row(item, "", "made", about);
}

async function store(item, id, flow, want, tab, ctx) {
  if (tab) {
    const before = ctx.kept.read(id, "cur");
    if (before) ctx.kept.write(id, "prev", before);
    await ctx.api.put(tab, flow);
  } else {
    ctx.kept.drop(id, "prev");
    tab = await ctx.api.add(flow);
  }
  ctx.kept.write(id, "cur", item);
  await remember(item, id, want, tab, ctx);
}

async function remember(item, id, want, tab, ctx) {
  const got = await ctx.api.get(tab);
  if (!got) throw new Error("the flow is not there after setting it up");
  ctx.memory.put(memKey(id), { actor: ctx.actor, at: ctx.now, version: item.version, title: item.title || "", tab, want, digest: digest(got) });
}

async function remove(item, ctx) {
  const id = item.id;
  if (typeof id !== "string" || !ID.test(id)) return row(item, "", "refused", "id: klein geschrieben, zum Beispiel halle-boden");
  const old = ctx.memory.made()[memKey(id)];
  const now = old ? await ctx.api.get(old.tab) : null;
  const forget = () => { ctx.memory.drop(memKey(id)); ctx.kept.drop(id, "cur"); ctx.kept.drop(id, "prev"); };
  if (!now) { if (old && !ctx.dry) forget(); return row(item, "", "gone"); }
  if (digest(now) !== old.digest) return row(item, "", "conflict", `der Reiter „${now.label}“ wurde von Hand geändert und bleibt`);
  if (ctx.dry) return row(item, "", "would_remove");
  const prev = ctx.kept.read(id, "prev");
  if (prev && !ctx.readOnly) {
    const [values, missing] = resolveTrees(prev, ctx.env);
    const d = await dashboard(prev, ctx, old.tab, !!now.disabled);
    if (!missing.length && !d.refuse) {
      if (d.make) await makeBase(d.make, ctx);
      await ctx.api.put(old.tab, build(prev, id, values, !!now.disabled, d.base));
      ctx.kept.write(id, "cur", prev);
      ctx.kept.drop(id, "prev");
      await remember(prev, id, sha(JSON.stringify(canonical([prev.version, values, prev.body]))), old.tab, ctx);
      return row(item, "", "removed", `die vorige Fassung ${prev.version} ist wieder da`);
    }
  }
  await ctx.api.del(old.tab);
  forget();
  await dropBase(ctx);
  return row(item, "", "removed");
}

// GET ?kind=content: was eingerichtet ist, ohne die Körper.
async function list(ctx, id) {
  const made = ctx.memory.made(), out = [];
  for (const k of Object.keys(made).filter((x) => x.startsWith("content:") && (!id || x === memKey(id)))) {
    const m = made[k], now = await ctx.api.get(m.tab);
    out.push({ id: k.slice(8), type: TYPE, title: m.title || "", version: m.version, state: !now ? "gone" : digest(now) === m.digest ? "present" : "changed" });
  }
  return out;
}

// --- „Als Vorlage speichern“ (RFC-0161 Stufe 2): GET ?kind=content-export ----------------------------
// Ein Reiter wird zum Inhalt. Zugangsdaten gibt Node-RED nicht her; was sonst ein Kennwort sein könnte,
// prüft die Plattform, bevor sie speichert.

// Die Reiter dieser Instanz, die man speichern könnte.
async function pieces(ctx) {
  const all = await ctx.api.all();
  return all.filter((n) => n.type === "tab").map((t) => {
    const mine = all.filter((n) => n.z === t.id), sub = mine.some((n) => n.type.startsWith("subflow:"));
    return { id: t.id, type: TYPE, title: t.label || t.id, can: mine.length > 0 && !sub,
             note: sub ? "enthält Subflows, das geht nicht" : mine.length ? "" : "leer" };
  });
}

// Alles, worauf ein Knoten verweist: jede Zeichenkette, die eine Knotenkennung ist.
function refs(v, ids, out, field) {
  if (typeof v === "string") { if (ids.has(v) && !FREE_TEXT.has(field)) out.add(v); }
  else if (Array.isArray(v)) v.forEach((x) => refs(x, ids, out, field));
  else if (isObject(v)) for (const [k, x] of Object.entries(v)) if (k !== "id" && k !== "z" && k !== "g") refs(x, ids, out, k);
}

const treeOf = (filter) => { const f = String(filter || "").replace(/\/#$/, "").split("/"); return f.length === 3 ? f.join("/") : ""; };

// -> {piece: {title, params, body}, notes} oder {note: warum nicht}
async function exportOne(ctx, id) {
  const all = await ctx.api.all(), tab = all.find((n) => n.type === "tab" && n.id === id);
  if (!tab) return { note: "Diesen Reiter gibt es nicht mehr." };
  const byId = new Map(all.map((n) => [n.id, n])), ids = new Set(byId.keys()), notes = [];
  const take = new Map(all.filter((n) => n.z === id && n.type !== "group").map((n) => [n.id, n]));
  const isNode = (n) => Array.isArray(n.wires);
  // Konfigurationsknoten, die für alle Reiter gelten, kommen mit -- auch die, auf die sie selbst verweisen.
  const todo = [...take.values()];
  while (todo.length) {
    const found = new Set();
    refs(todo.pop(), ids, found, "");
    for (const r of found) {
      const n = byId.get(r);
      if (take.has(r) || n.type === "tab" || n.type === "group") continue;
      if (n.type === "subflow") return { note: "Der Reiter benutzt einen Subflow; das kann ein Inhalt nicht." };
      if (n.z || isNode(n)) return { note: `Der Reiter hängt mit einem anderen zusammen (Knoten „${n.name || n.type}“ auf „${(byId.get(n.z) || {}).label || "?"}“); ein Inhalt ist genau ein Reiter.` };
      take.set(r, n);
      todo.push(n);
    }
  }
  const list = [...take.values()];
  if (list.some((n) => n.type.startsWith("subflow:"))) return { note: "Der Reiter enthält Subflows; das kann ein Inhalt nicht." };
  if (all.some((n) => n.z === id && n.type === "group")) notes.push("Gruppierungen im Editor gehen nicht mit; die Knoten bleiben, wie sie sind.");

  // Kam der Reiter selbst aus einem Inhalt, dessen Werte wieder zu Werten machen.
  const made = ctx.memory.made(), key = Object.keys(made).find((k) => k.startsWith("content:") && made[k].tab === id);
  const src = key ? ctx.kept.read(key.slice(8), "cur") : null, params = {}, trees = {}, known = new Map();
  for (const e of tab.env || []) {
    if (e.type !== "str" || !NAME.test(e.name || "") || e.name.startsWith("OAAP_") || e.name.startsWith("NR_")) {
      notes.push(`Die Variable ${e.name} des Reiters geht nicht mit (nur Texte in Großbuchstaben).`);
      continue;
    }
    const t = src && src.body.mqtt_trees && src.body.mqtt_trees[e.name];
    params[e.name] = { kind: "text", label: e.name, default: t ? "" : String(e.value || "") };
    if (t) { trees[e.name] = t; if (e.value) known.set(String(e.value), e.name); }
  }
  // Themen im Bereich einer App (RFC-0162) gehören diesem Mandanten: Aus dem Bereich wird ein Wert.
  let grants = [];
  try { grants = JSON.parse(ctx.env.OAAP_MQTT_GRANTS || "[]"); } catch (e) { /* keine */ }
  const own = [...new Set((Array.isArray(grants) ? grants : []).map((g) => treeOf(g && g.filter)).filter(Boolean))].concat([...known.keys()]);
  const under = (topic, tree) => topic === tree || topic.startsWith(tree + "/");
  const topics = new Map();
  for (const n of list) {
    const tree = typeof n.topic === "string" && own.find((t) => under(n.topic, t));
    if (!tree) continue;
    if (!known.has(tree)) {
      let name = "THEMA", i = 2;
      while (params[name]) name = "THEMA_" + i++;
      known.set(tree, name);
      trees[name] = [];
    }
    const name = known.get(tree), access = n.type === "mqtt in" ? "read" : "write";
    if (trees[name] && !trees[name].includes(access)) trees[name].push(access);
    topics.set(n.id, "${" + name + "}" + n.topic.slice(tree.length));
  }
  for (const name of Object.keys(trees)) params[name] = { kind: "text", label: "Instanz der App, deren MQTT-Bereich der Flow benutzt" + (name === "THEMA" ? "" : ` (${name})`) };
  for (const [tree] of known) if (list.some((n) => typeof n.func === "string" && n.func.includes(tree))) notes.push(`In einem Funktionsknoten steht der MQTT-Bereich ${tree} fest drin; der gilt nur in diesem Mandanten.`);

  // Die eigenen Kennungen der Verwendung wieder abnehmen, sonst wachsen sie mit jedem Speichern.
  const pre = key ? sha(key.slice(8)).slice(0, 8) + "-" : "", have = new Set(list.map((n) => n.id));
  const bare = (v, field) => {
    if (typeof v === "string") return pre && have.has(v) && v.startsWith(pre) && !FREE_TEXT.has(field) ? v.slice(pre.length) : v;
    if (Array.isArray(v)) return v.map((x) => bare(x, field));
    return isObject(v) ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, bare(x, k)])) : v;
  };
  const clean = (n) => {
    const out = bare(n, "");
    delete out.z; delete out.g; delete out.credentials;
    if (topics.has(n.id)) out.topic = topics.get(n.id);
    if (n.type === "mqtt-broker" && n.broker === "${OAAP_MQTT_HOST}") out.credentials = { user: "${OAAP_MQTT_USER}", password: "${OAAP_MQTT_PASSWORD}" };
    else if (ctx.api.secret && ctx.api.secret(n.id)) notes.push(`„${n.name || n.type}“ hat Zugangsdaten; sie stehen nicht im Inhalt und müssen am neuen Ort eingetragen werden.`);
    return out;
  };
  const title = (tab.label || "Flow").trim() || "Flow";
  const body = { label: title.slice(0, 80), info: tab.info || "", nodes: list.filter(isNode).map(clean), configs: list.filter((n) => !isNode(n)).map(clean) };
  if (Object.keys(trees).length) body.mqtt_trees = trees;
  // Dieselbe Prüfung wie beim Annehmen: Was hier hinausgeht, nimmt eine andere Instanz auch.
  const why = check({ kind: "content", type: TYPE, id: "x", version: "1.0.0", params: Object.fromEntries(Object.keys(params).map((k) => [k, ""])), body });
  return why ? { note: "So lässt sich der Reiter nicht speichern: " + why } : { piece: { title, params, body }, notes };
}

module.exports = { TYPE, pieces, exportOne, check, resolveTrees, build, digest, describe, Kept, apply, remove, list };
