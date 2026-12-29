/* Videos der Leseseite (RFC-0156 §6.1): Erst der Klick verbindet mit YouTube. Vorher weiß dort niemand,
   dass jemand diese Seite liest. Die Adresse baut dieses Skript selbst; aus dem Text kommt nur die Kennung. */
document.addEventListener('click', function (e) {
  var b = e.target.closest && e.target.closest('.video button');
  if (!b) return;
  var id = b.getAttribute('data-yt') || '';
  if (!/^[A-Za-z0-9_-]{11}$/.test(id)) return;
  var f = document.createElement('iframe');
  f.title = b.getAttribute('data-title') || 'Video';
  f.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-presentation allow-popups allow-popups-to-escape-sandbox');
  f.allow = 'autoplay; fullscreen; encrypted-media; picture-in-picture';
  // YouTube spielt ohne Herkunft nicht ab (Fehler 153): Es erfährt den Rechnernamen, nicht die Seite.
  f.referrerPolicy = 'strict-origin';
  f.src = 'https://www.youtube-nocookie.com/embed/' + id + '?autoplay=1&rel=0';
  b.replaceWith(f);
  f.focus();
});
