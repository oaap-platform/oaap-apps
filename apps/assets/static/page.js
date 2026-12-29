(function () {
  const $ = q => [...document.querySelectorAll(q)];
  const say = (box, text) => { if (box) box.textContent = text; };
  $("[data-print]").forEach(b => b.onclick = () => print());
  $("form[data-confirm]").forEach(f => f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
  // Die Auswahl der Liste schickt sich im gemeinsamen Rahmen mit onchange ab. Das verbietet die Regel dieser Seite, darum hier
  $('select[onchange*="submit"]').forEach(x => x.addEventListener("change", () => x.form.submit()));
  // Alle an oder aus
  $("[data-all]").forEach(c => c.onchange = () => $(`input[name="${c.dataset.all}"]`).forEach(x => x.checked = c.checked));
  // Druckmaske: der Abschnitt gehört zum Bodenblatt, und die Seitenzahl steht vor dem Drucken da
  const pages = document.getElementById("seiten");
  if (pages) {
    const count = () => {
      const n = $('input[name="a"]:checked').length, sum = {};
      $("input[data-per]:checked").forEach(x => sum[x.dataset.word] = (sum[x.dataset.word] || 0) + Math.ceil(n / x.dataset.per));
      const all = Object.values(sum).reduce((a, b) => a + b, 0);
      $('input[name="strip"]').forEach(x => x.disabled = !$('input[name="s"][value="boden"]:checked').length);
      pages.textContent = !n ? "Kein Asset angekreuzt." : !all ? "Kein Bogen angekreuzt."
        : `${all} ${all === 1 ? "Seite" : "Seiten"}: ${Object.entries(sum).map(([w, k]) => `${k} ${w}`).join(", ")}`;
    };
    document.addEventListener("change", count); addEventListener("pageshow", count); count();
  }
  // Tabelle aus einer Datei in das Textfeld
  $("input[data-table]").forEach(f => f.onchange = async () => { if (f.files[0]) document.getElementById(f.dataset.table).value = await f.files[0].text(); });

  async function send(url, body, type, box) {
    say(box, "wird übertragen …");
    try {
      const r = await fetch(url, { method: "POST", body, headers: { "Content-Type": type } }), d = await r.json();
      if (d.go) location.href = d.go; else say(box, d.error || "Das ging nicht.");
    } catch (e) { say(box, "Das ging nicht. Bitte noch einmal versuchen."); }
  }
  // Fotos werden hier verkleinert. Dabei fallen auch Aufnahmeort und Gerätedaten weg.
  $("input[data-picture]").forEach(f => f.onchange = async () => {
    const file = f.files[0], box = document.getElementById("bild-text"); if (!file) return;
    if (file.type === "image/svg+xml") return send(f.dataset.picture, file, file.type, box);
    try {
      const b = await createImageBitmap(file), s = Math.min(1, 900 / Math.max(b.width, b.height)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(b.width * s)); c.height = Math.max(1, Math.round(b.height * s)); c.getContext("2d").drawImage(b, 0, 0, c.width, c.height);
      const type = file.type === "image/jpeg" ? "image/jpeg" : "image/png";
      c.toBlob(x => send(f.dataset.picture, x, type, box), type, .88);
    } catch (e) { say(box, "Dieses Bild kann der Browser nicht lesen."); }
  });
  $("input[data-restore]").forEach(f => f.onchange = () => {
    if (f.files[0] && confirm("Assets mit gleicher Kennung werden überschrieben. Einlesen?")) send(f.dataset.restore, f.files[0], "application/json", document.getElementById("datei-text"));
  });
  // Ein Etikett, das schon irgendwo hängt: seine Adresse in das Feld übernehmen
  if ("BarcodeDetector" in window && navigator.mediaDevices) $("button[data-scan]").forEach(b => {
    b.hidden = false;
    b.onclick = async () => {
      const box = document.getElementById("scan-text"), v = document.getElementById("scan-bild"), field = document.getElementById(b.dataset.scan);
      let stream; try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }); } catch (e) { return say(box, "Die Kamera ist nicht freigegeben."); }
      const stop = () => { stream.getTracks().forEach(t => t.stop()); v.hidden = true; v.srcObject = null; clearTimeout(end); };
      let on = true; const end = setTimeout(() => { on = false; stop(); say(box, "Kein Code gefunden."); }, 30000);
      v.hidden = false; v.srcObject = stream; await v.play(); say(box, "Kamera auf den Code halten.");
      const d = new BarcodeDetector({ formats: ["qr_code"] });
      while (on) {
        const hit = await d.detect(v).catch(() => []);
        if (hit[0] && /^https?:\/\//i.test(hit[0].rawValue)) { on = false; stop(); field.value = hit[0].rawValue; say(box, "Adresse übernommen. Noch speichern."); }
        await new Promise(r => setTimeout(r, 120));
      }
    };
  });
})();
