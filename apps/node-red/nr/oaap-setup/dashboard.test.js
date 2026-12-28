"use strict";
const test = require("node:test"), assert = require("node:assert");
const { check } = require("./dashboard");
const W = { zeigt: { type: "ui-template", format: "<p>{{msg.payload}}</p>" }, fragt: { type: "ui-template", format: "<button @click=\"send({payload:1})\">" },
  text: { type: "ui-text", format: "" }, regler: { type: "ui-slider", format: "" }, knopf: { type: "ui-button", format: "" }, fremd: { type: "ui-iframe", format: "" } };
const look = (id) => W[id] || null, geht = (...a) => check(a, look) === "";

test("Vorlage: nur eine, die sendet, bekommt etwas -- und nie ui_update", () => {
  assert.ok(!geht("widget-send", "zeigt", { payload: 1 }));
  assert.ok(!geht("widget-action", "zeigt", { ui_update: { format: "x" } }));
  const m = { payload: 1, eigen: 2, ui_update: { format: "x" }, _client: { socketId: "y" }, class: "z", enabled: false, visible: false, options: [] };
  assert.ok(geht("widget-send", "fragt", m));
  assert.deepStrictEqual(m, { payload: 1, eigen: 2 });
});
test("Anzeigen bekommen vom Browser keinen Wert", () => {
  assert.ok(!geht("widget-send", "text", { payload: 9 }));
  assert.ok(!geht("widget-change", "text", 9));
  assert.ok(!geht("widget-send", "regler", { payload: 9 }));
});
test("Eingaben bleiben", () => {
  assert.ok(geht("widget-change", "regler", 5));
  assert.ok(geht("widget-change", "regler", ["a", "b"]));
  assert.ok(geht("widget-action", "knopf", { payload: 1 }));
  assert.ok(geht("widget-load", "text"));
  assert.ok(geht("widget-send", "fremd", { payload: 1 }));
});
test("Listen: flach und gereinigt, nie verschachtelt", () => {
  const l = [{ payload: 1, ui_update: {} }];
  assert.ok(geht("widget-send", "fragt", l));
  assert.deepStrictEqual(l, [{ payload: 1 }]);
  assert.ok(!geht("widget-send", "fragt", [[{ payload: 1 }]]));
  assert.ok(!geht("ui-event", "all", [[{ payload: 1 }]]));
  assert.ok(!geht("widget-send", "fragt", [null]));
});
test("ein eigenes Ereignis eines Zusatzknotens wird auch gereinigt", () => {
  const m = { payload: 1, ui_update: { x: 1 } };
  assert.ok(geht("ui-event", "all", m));
  assert.deepStrictEqual(m, { payload: 1 });
});
test("ohne bekannten Baustein nichts", () => {
  assert.ok(!geht("widget-send", "weg", {}));
  assert.ok(!geht("widget-send", { a: 1 }, {}));
});
