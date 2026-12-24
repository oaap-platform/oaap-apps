// 0.43.0 (RFC-0102 Stufe 4): Anlagen an einem Vorgang. Bilder zeichnet der Browser neu (kleiner, ohne
// Standort), Texte schickt er als UTF-8. Was eine Datei ist, entscheidet danach der Server.
addEventListener("DOMContentLoaded", () => {
  const SIDE = 2048, MOST = 10000000, SOURCE = 25000000;
  const toBlob = (c, type, q) => new Promise(ok => c.toBlob(ok, type, q));
  async function picture(f) {
    const url = URL.createObjectURL(f), im = new Image();
    try {
      im.src = url;
      try { await im.decode(); } catch (e) { throw new Error("„" + f.name + "“ kann der Browser nicht öffnen. Speichere das Bild als JPEG oder PNG."); }
      const w = im.naturalWidth || 1024, h = im.naturalHeight || 1024, s = Math.min(1, SIDE / Math.max(w, h));
      const c = document.createElement("canvas"), x = c.getContext("2d");
      c.width = Math.max(1, Math.round(w * s)); c.height = Math.max(1, Math.round(h * s));
      x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.imageSmoothingQuality = "high"; x.drawImage(im, 0, 0, c.width, c.height);
      const sharp = /jpe?g|hei[cf]|webp|avif/i.test(f.type) ? null : await toBlob(c, "image/png");
      return sharp && sharp.size <= 2000000 ? sharp : await toBlob(c, "image/jpeg", .86);
    } finally { URL.revokeObjectURL(url); }
  }
  async function text(f) {
    const b = await f.arrayBuffer(), h = new Uint8Array(b.slice(0, 2));
    if (h[0] === 0xFF && h[1] === 0xFE) return new Blob([new TextDecoder("utf-16le").decode(b)]);
    if (h[0] === 0xFE && h[1] === 0xFF) return new Blob([new TextDecoder("utf-16be").decode(b)]);
    try { new TextDecoder("utf-8", {fatal: true}).decode(b); return f; }
    catch (e) { return new Blob([new TextDecoder("windows-1252").decode(b)]); }     // CSV aus Excel
  }
  async function send(form, files, say) {
    const tick = form.querySelector("[data-intern]"), intern = !!(tick && tick.checked), bad = [];
    let sent = 0;
    for (const f of files) {
      say("Übertrage „" + f.name + "“ …");
      try {
        const pic = f.type.startsWith("image/") || /\.hei[cf]$/i.test(f.name);
        if (f.size > (pic ? SOURCE : MOST)) throw new Error("„" + f.name + "“ ist zu groß (höchstens 10 MB).");
        if (/\.(docx?|xlsx?|pptx?)$/i.test(f.name)) throw new Error("„" + f.name + "“ geht nicht. Speichere die Datei als PDF oder CSV.");
        const body = pic ? await picture(f) : /\.(txt|md|markdown|csv|json)$/i.test(f.name) ? await text(f) : f;
        const head = {"Content-Type": "application/octet-stream", "X-Anlage-Name": encodeURIComponent(f.name.slice(0, 200))};
        if (intern) head["X-Anlage-Intern"] = "1";
        let r; try { r = await fetch(form.dataset.anlage, {method: "POST", headers: head, body}); }
        catch (e) { throw new Error("„" + f.name + "“ kam nicht an. Prüfe die Verbindung."); }
        if (!r.ok) { let d = {}; try { d = await r.json(); } catch (e) {} throw new Error("„" + f.name + "“: " + (d.error || (r.status === 413 ? "zu groß (höchstens 10 MB)." : "Antwort " + r.status))); }
        sent++;
      } catch (e) { bad.push(e.message); }
    }
    if (bad.length) { say((sent ? sent + " hinzugefügt (nach dem Neuladen zu sehen). " : "") + bad.join(" ")); return; }
    location.hash = intern ? "intern" : "verlauf"; location.reload();
  }
  document.querySelectorAll("form[data-anlage]").forEach(form => {
    const pick = form.querySelector("input[type=file]"), go = form.querySelector("button"), out = form.querySelector("[role=status]");
    form.hidden = false; form.onsubmit = e => e.preventDefault();
    go.onclick = () => pick.click();
    pick.onchange = async () => { const l = [...pick.files]; pick.value = ""; if (!l.length) return;
      go.disabled = true; try { await send(form, l, t => { out.textContent = t; }); } finally { go.disabled = false; } };
  });
});
