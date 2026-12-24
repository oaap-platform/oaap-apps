/* „Idee einstellen“ (RFC-0158 §8.1): Dateien hineinziehen, sammeln, sehen, was mitgeht. Ohne dieses
 * Skript bleibt das gewöhnliche Dateifeld. Geprüft wird auf dem Server. */
(function () {
  "use strict";
  var form = document.querySelector("[data-idea]");
  if (!form) return;
  var input = form.querySelector("input[type=file]"), drop = form.querySelector("[data-drop]");
  var list = form.querySelector("[data-list]"), picked = [], sent = false;
  var max = Number(form.dataset.max) * 1024 * 1024;

  function total() { return picked.reduce(function (n, f) { return n + f.size; }, 0); }

  function show() {
    var dt = new DataTransfer();
    picked.forEach(function (f) { dt.items.add(f); });
    input.files = dt.files;
    list.replaceChildren.apply(list, picked.map(function (f, i) {
      var li = document.createElement("li"), b = document.createElement("button");
      li.textContent = f.name + " (" + Math.max(1, Math.round(f.size / 1024)) + " KB) ";
      b.type = "button"; b.className = "quiet"; b.textContent = "×"; b.setAttribute("aria-label", "× " + f.name);
      b.onclick = function () { picked.splice(i, 1); show(); };
      li.append(b);
      return li;
    }));
    list.hidden = !picked.length;
    input.setCustomValidity(total() > max ? form.dataset.toobig : "");
  }

  function add(files) {
    Array.from(files).forEach(function (f) {
      if (!picked.some(function (o) { return o.name === f.name && o.size === f.size && o.lastModified === f.lastModified; })) picked.push(f);
    });
    show();
  }

  input.addEventListener("change", function () { add(input.files); });
  ["dragover", "dragleave", "drop"].forEach(function (kind) {
    drop.addEventListener(kind, function (ev) {
      ev.preventDefault();
      drop.classList.toggle("over", kind === "dragover");
      if (kind === "drop") add(ev.dataTransfer.files);
    });
  });
  // Neben dem Feld losgelassen öffnete der Browser die Datei, und das Getippte wäre weg.
  ["dragover", "drop"].forEach(function (kind) { window.addEventListener(kind, function (ev) { ev.preventDefault(); }); });

  var people = form.querySelector("[data-people]");
  function who() { people.hidden = (form.querySelector("[name=who]:checked") || {}).value !== "principals"; }
  form.addEventListener("change", who);
  who();

  form.addEventListener("submit", function (ev) {
    if (sent) return ev.preventDefault();              // zweimal getippt ist nicht zweimal eingestellt
    sent = true;
    if (ev.submitter) ev.submitter.textContent = form.dataset.sending;
  });
  window.addEventListener("pageshow", function (ev) { if (ev.persisted) location.reload(); });
  if (input.files.length) add(input.files);
})();
