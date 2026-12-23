/* Vorschau eines Entwurfs, die Seite darum (RFC-0158 §4). Startet auf Klick: holt die Datei mit den
 * Rechten der Person, öffnet die Vorschau-Adresse in einem Rahmen und reicht ihr die Datei als
 * Nachricht. „Beenden“ entfernt den Rahmen, damit auch einen Entwurf, der den Browser beschäftigt. */
(function () {
  "use strict";
  var root = document.querySelector("[data-preview]");
  if (!root) return;
  var box = root.dataset.box, view = root.querySelector(".pv-view"), rest = view.innerHTML;
  var stop = root.querySelector("[data-stop]"), wide = root.querySelector("[data-wide]");
  var frame = null, html = null, timer = 0;

  function end(text) {
    clearTimeout(timer);
    frame = html = null;
    view.innerHTML = rest;
    if (text) view.querySelector("[data-say]").textContent = text;
    stop.hidden = wide.hidden = true;
    root.classList.remove("wide");
  }

  function start() {
    var mine = {};
    frame = mine;
    view.querySelector("[data-start]").disabled = true;
    view.querySelector("[data-say]").textContent = root.dataset.loading;
    fetch(root.dataset.src, {credentials: "same-origin"}).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.text();
    }).then(function (text) {
      if (frame !== mine) return;
      html = text;
      frame = document.createElement("iframe");
      frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms");
      frame.title = document.title;
      frame.src = box + "/ui-sandbox";
      view.replaceChildren(frame);
      stop.hidden = wide.hidden = false;
      timer = setTimeout(function () { end(root.dataset.silent); }, 15000);
    }).catch(function () { if (frame === mine) end(root.dataset.failed); });
  }

  window.addEventListener("message", function (ev) {
    if (!html || !frame || ev.origin !== box || ev.source !== frame.contentWindow) return;
    if (!ev.data || ev.data.oaap !== "preview-ready") return;
    clearTimeout(timer);
    frame.contentWindow.postMessage({oaap: "preview", html: html}, box);
    html = null;
  });
  root.addEventListener("click", function (ev) {
    var b = ev.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-start")) start();
    else if (b === stop) end();
    else if (b === wide) root.classList.toggle("wide");
  });
})();
