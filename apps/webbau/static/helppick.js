// Webbaukasten: die Auswahl eines Hilfeartikels (0.13.0, RFC-0156 §8.2). Zeigt nur, was
// die Hilfe ohne Anmeldung beantwortet; der Server fragt sie, nie der Browser.
var HelpPick = (function () {
  "use strict";
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); };
  var box = null, done = null, st = null, timer = null, turn = 0;

  function get(path, args) {
    return fetch(path + "?" + Object.keys(args).map(function (k) { return k + "=" + encodeURIComponent(args[k] || ""); }).join("&"),
      {credentials: "same-origin"}).then(function (r) { return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.error); return j; }); });
  }
  function close() { if (box) box.remove(); box = null; document.removeEventListener("keydown", key); }
  function key(e) { if (e.key === "Escape") close(); }
  function choose(v) { var d = done; close(); d(v); }

  function open(cur, cb) {
    close(); done = cb;
    st = {help: (cur && cur.help) || "", product: (cur && cur.product) || "", q: ""};
    box = document.createElement("div"); box.className = "wb-start";
    box.innerHTML = '<div class="wb-start-box wb-hp-box" role="dialog" aria-modal="true" aria-labelledby="hp-h">' +
      '<header class="wb-start-head"><h2 id="hp-h">Hilfeartikel wählen</h2>' +
      '<button type="button" class="wb-start-x" data-x aria-label="Schließen">✕</button></header>' +
      '<div class="wb-start-body"><form class="wb-hp-form"><label data-helps hidden>Hilfe<select name="help"></select></label>' +
      '<label>Thema<select name="product"><option value="">alle</option></select></label>' +
      '<label class="wb-hp-q">Suchen<input type="search" name="q" placeholder="Wörter aus Titel oder Text" autocomplete="off"></label></form>' +
      '<p class="wb-hint">Zur Wahl stehen nur Artikel, die ohne Anmeldung zu lesen sind.</p><div data-out></div></div></div>';
    document.body.appendChild(box);
    document.addEventListener("keydown", key);
    var f = box.querySelector("form");
    f.addEventListener("submit", function (e) { e.preventDefault(); load(); });
    f.q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 350); });
    f.product.addEventListener("change", load);
    f.help.addEventListener("change", function () { f.product.value = ""; load(); });
    box.addEventListener("click", click);
    load(); f.q.focus();
  }

  function load() {
    var f = box.querySelector("form"), mine = ++turn;
    if (f.help.options.length) { st.help = f.help.value; st.product = f.product.value; }
    st.q = f.q.value;
    get("/edit/api/help", st).then(function (j) { if (box && mine === turn) draw(j); }, function (e) {
      if (box && mine === turn) out('<p class="wb-terr">' + esc(e.message) + "</p>"); });
  }
  function out(html) { box.querySelector("[data-out]").innerHTML = html; }

  function draw(j) {
    var f = box.querySelector("form");
    if (!j.helps.length) {
      f.hidden = true;
      return out('<p class="wb-terr">' + (j.bound ? "Hinter den zugeordneten Destinationen antwortet keine öffentliche Hilfe." :
        "Dieser Instanz ist noch keine Hilfe zugeordnet.") + "</p><p>So geht es: In der App „Hilfe“ den öffentlichen Pfad " +
        "einschalten (<code>HELP_PUBLIC</code>) und eine Quelle öffentlich stellen. Im Portal eine Destination mit dem Ziel " +
        "<code>app:&lt;Instanz der Hilfe&gt;</code> anlegen und diesem Webbaukasten zuordnen.</p>");
    }
    f.help.innerHTML = j.helps.map(function (h) {
      return '<option value="' + esc(h.name) + '"' + (h.name === j.help ? " selected" : "") + ">" + esc(h.label) + "</option>"; }).join("");
    box.querySelector("[data-helps]").hidden = j.helps.length < 2;
    f.product.innerHTML = '<option value="">alle</option>' + j.products.map(function (p) {
      return '<option value="' + esc(p.product) + '"' + (p.product === st.product ? " selected" : "") + ">" + esc(p.title) +
        " (" + (+p.documents || 0) + ")</option>"; }).join("");
    st.help = j.help;
    var rows = j.hits.map(function (h) {
      return '<li><div><b>' + esc(h.title) + "</b>" + (h.section && h.section !== h.title ? "<small>Treffer im Abschnitt „" +
        esc(h.section) + "“</small>" : "") + '</div><span><button type="button" class="oaap-btn" data-parts="' + esc(h.ref) +
        '">Abschnitt …</button> <button type="button" class="oaap-btn oaap-btn-primary" data-ref="' + esc(h.ref) + '" data-t="' + esc(h.title) +
        '">Ganzer Artikel</button></span><div class="wb-hp-parts" hidden></div></li>'; }).join("");
    var p = j.products.filter(function (x) { return x.product === st.product; })[0];
    out((p ? '<p><button type="button" class="oaap-btn" data-list="' + esc(p.product) + '" data-t="' + esc(p.title) +
         '">Liste aller Artikel zu „' + esc(p.title) + '“ einfügen</button></p>' : "") +
      (rows ? '<ul class="wb-hp-hits">' + rows + "</ul>" : '<p class="wb-muted">' +
       (st.q ? "Keine Treffer." : "Suchen Sie nach einem Artikel, oder wählen Sie ein Thema.") + "</p>"));
  }

  function click(e) {
    var d = e.target.dataset;
    if (e.target === box || d.x !== undefined) return close();
    if (d.list) return choose({help: st.help, mode: "list", product: d.list, title: d.t});
    if (d.ref) return choose({help: st.help, mode: "article", ref: d.ref, section: d.anchor || "", title: d.t});
    if (d.parts) {
      var el = e.target.closest("li").querySelector(".wb-hp-parts");
      if (!el.hidden) { el.hidden = true; return; }
      el.hidden = false; el.textContent = "Lade …";
      get("/edit/api/help/doc", {help: st.help, ref: d.parts}).then(function (j) {
        el.innerHTML = j.sections.length ? j.sections.map(function (s) {
          return '<button type="button" class="oaap-btn" data-ref="' + esc(d.parts) + '" data-anchor="' + esc(s.anchor) + '" data-t="' +
            esc(s.heading) + '">' + esc(s.heading) + "</button>"; }).join(" ") : "Dieser Artikel hat keine Abschnitte.";
      }, function (x) { el.textContent = x.message; });
    }
  }
  return {open: open};
})();
