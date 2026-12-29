"""Der Code auf dem Etikett und die Bögen (RFC-0167 §3).

`qr.py` ist die Kopie aus dem Wegweiser und kennt nur Bytes. Hier kommt der dichtere Zeichensatz dazu
(Großbuchstaben, Ziffern, $%*+-./:): Dieselbe Adresse braucht damit 29 statt 33 Module, und gröbere
Module liest eine Kamera aus größerer Entfernung und flacher von der Seite.
"""
import functools
from html import escape as esc

import qr

ALNUM = {c: i for i, c in enumerate("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:")}
# Bogen → (Wand oder Boden, Breite des Codes in mm, Bezeichnung)
SHEETS = {"wand40": ("wall", 40, "Wand klein, 40 mm, 8 je Seite"), "wand80": ("wall", 80, "Wand groß, 80 mm, 2 je Seite"),
          "boden": ("floor", 165, "Boden, 165 mm, 1 je Seite"), "abschnitt": ("wall", 32, "Abschnitt vom Bodenblatt, 32 mm")}
PER_PAGE = {"wand40": 8, "wand80": 2, "boden": 1}      # für die Vorschau der Seitenzahl in der Druckmaske
MIDDLES = {"auto": "automatisch", "none": "nichts", "picture": "Bild", "plate": "Typenschild", "title": "Titel"}
SPARE = 1       # so viele Codewörter je Block bleiben frei; 7 von 29 Modulen sind so am S22 auf Papier gemessen (RFC-0167 F5)


def _alnum_words(text, version):
    total = sum(n * k for n, k in qr.BLOCKS[version][1])
    bits = "0010" + format(len(text), "011b" if version >= 10 else "09b")
    for i in range(0, len(text) - 1, 2):
        bits += format(ALNUM[text[i]] * 45 + ALNUM[text[i + 1]], "011b")
    if len(text) % 2:
        bits += format(ALNUM[text[-1]], "06b")
    if len(bits) > total * 8:
        return None
    bits += "0" * min(4, total * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    return words + [(0xEC, 0x11)[i % 2] for i in range(total - len(words))]


@functools.lru_cache(maxsize=1024)
def matrix(text):
    """Text → Modulmatrix; im dichteren Zeichensatz, wenn er dafür reicht."""
    if not all(c in ALNUM for c in text):
        return tuple(map(tuple, qr.encode(text)))
    for version in range(1, 11):
        words = _alnum_words(text, version)
        if words:
            break
    else:
        raise ValueError("Die Adresse ist zu lang für einen QR-Code.")
    g = qr._Grid(version)
    g.draw_functions()
    g.place(qr.final_codewords(words, version))
    best = None
    for mask in range(8):
        g.apply_mask(mask)
        g.draw_format(mask)
        score = g.penalty()
        if best is None or score < best[0]:
            best = score, tuple(map(tuple, g.m))
        g.apply_mask(mask)
    return best[1]


@functools.lru_cache(maxsize=16)
def window(n):
    """(Anfang, Breite) der Mitte, die ein Bild verdecken darf, gerechnet für diese Codegröße: Jeder Block
    muss seine verdeckten Codewörter zurückrechnen können und SPARE dazu. Breite 0: kein Platz."""
    version = (n - 17) // 4
    ec, groups = qr.BLOCKS[version]
    sizes = [k for count, k in groups for _ in range(count)]
    owner = [b for i in range(max(sizes)) for b, k in enumerate(sizes) if i < k] + list(range(len(sizes))) * ec
    g = qr._Grid(version)
    g.draw_functions()
    word, idx, col, up = {}, 0, n - 1, True
    while col > 0:                      # derselbe Weg wie qr._Grid.place
        col -= col == 6
        for r in range(n - 1, -1, -1) if up else range(n):
            for c in (col, col - 1):
                if not g.func[r][c]:
                    word[r, c] = idx // 8
                    idx += 1
        col, up = col - 2, not up
    for k in (7, 5):
        a = (n - k) // 2
        cells = [(r, c) for r in range(a, a + k) for c in range(a, a + k)]
        if any(x not in word for x in cells):
            continue
        hit = [0] * len(sizes)
        for w in {word[x] for x in cells}:
            if w < len(owner):
                hit[owner[w]] += 1
        if max(hit) <= ec // 2 - SPARE:
            return a, k
    return 0, 0


def middle_of(label, asset):
    """Was wirklich in der Mitte steht. Auf kleinen Wandetiketten nichts: Das ist nicht gemessen (D6)."""
    m = label["middle"]
    if SHEETS[label["sheet"]][1] <= 40:
        return "none"
    if m == "auto":
        m = "picture" if label["sheet"] == "boden" else "none"
    if m == "picture" and not asset["picture"] or m == "plate" and not asset["plate"]:
        return "none"
    return m


def _lines(text, most=3):
    """Titel auf höchstens drei Zeilen verteilen."""
    words, best = text.split(), None
    for rows in range(1, most + 1):
        width = max(len(w) for w in words)
        while True:
            out = [words[0]]
            for w in words[1:]:
                if len(out[-1]) + 1 + len(w) <= width:
                    out[-1] += " " + w
                else:
                    out.append(w)
            if len(out) <= rows:
                break
            width += 1
        size = min(1 / len(out), 1.6 / width)
        if best is None or size > best[0]:
            best = size, out
    return best[1]


def code_svg(url, label, asset):
    """Der Code als SVG, genau so breit wie der Bogen es sagt, ohne Rand."""
    m = matrix(url)
    n, mm, mid = len(m), SHEETS[label["sheet"]][1], middle_of(label, asset)
    a, k = window(n) if mid != "none" else (0, 0)
    d = "".join(f"M{x} {y}h1v1h-1z" for y, row in enumerate(m) for x, bit in enumerate(row)
                if bit and not (a <= x < a + k and a <= y < a + k))
    inner = ""
    if k and mid == "picture":
        # Nur oben: das Bild auf volle Breite, was unten übersteht, schneidet das innere SVG ab. „slice“ wirkt bei
        # SVG-Bildern nicht, und die Höhe muss stimmen: Chrome setzt sie sonst mittig in den Kasten.
        high = round(100 * asset["ratio"], 1) if asset["crop"] and asset["ratio"] > 1 else 100
        inner = (f'<svg x="{a + .4}" y="{a + .4}" width="{k - .8:.1f}" height="{k - .8:.1f}" viewBox="0 0 100 100" overflow="hidden">'
                 f'<image href="/a/{esc(asset["id"])}/bild?v={esc(asset["picture"])}" width="100" height="{high}" '
                 f'preserveAspectRatio="xMidYMid meet"/></svg>')
    elif k:
        rows = _lines(asset["title"]) if mid == "title" else [" ".join(x for x in p if x) for p in asset["plate"][:4]]
        h = (k - 1.6) / len(rows)
        size = min(h * .75, *((k - 1.5) / max(1, len(s)) / .6 for s in rows))
        inner = (f'<rect x="{a + .5}" y="{a + .5}" width="{k - 1}" height="{k - 1}" rx=".5" fill="none" stroke="#000" '
                 'stroke-width=".12"/>' + "".join(
                     f'<text x="{n / 2}" y="{a + .8 + h * (i + .5) + size * .35:.2f}" font-size="{size:.2f}" '
                     f'text-anchor="middle">{esc(s)}</text>' for i, s in enumerate(rows)))
    return (f'<svg class="code" style="width:{mm}mm;height:{mm}mm" viewBox="0 0 {n} {n}" role="img" aria-label="QR-Code">'
            f'<path shape-rendering="crispEdges" d="{d}"/>{inner}</svg>')


# ------------------------------------------------------------- Bögen
STYLE = """
@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;background:#fff;color:#000;font:11pt system-ui,sans-serif}
.bar{padding:12px;background:#eef2f7;font-size:12pt}.bar button{font:inherit;padding:8px 18px}.bar p{margin:6px 0}
.seite{position:relative;width:210mm;height:296mm;overflow:hidden;break-after:page;break-inside:avoid}
.seite:last-of-type{break-after:auto}
.code{display:block;flex:none}h2{margin:0 0 1mm;line-height:1.1;overflow-wrap:anywhere}p{margin:0 0 1mm;overflow-wrap:anywhere}
.linie{position:absolute;left:55mm;width:100mm;bottom:7mm;border-top:.4mm solid #000;text-align:center;font-size:8pt;padding-top:.6mm}
.klein{display:grid;grid-template-columns:95mm 95mm;grid-auto-rows:67mm;padding:8mm 10mm 0}
.klein .e{display:flex;align-items:center;gap:6mm;padding:0 2mm 0 6mm;border:.1mm dashed #999;overflow:hidden;font-size:9pt}
.klein h2{font-size:14pt}.gross{padding:8mm 10mm 0}
.gross .e{display:flex;align-items:center;gap:13mm;height:134mm;padding:0 3mm 0 13mm;border:.1mm dashed #999;overflow:hidden;font-size:12pt}
.gross h2{font-size:27pt}.gross img{max-width:55mm;max-height:42mm;display:block;margin:0 0 3mm}
.schild{border:.3mm solid #000;border-radius:1mm;padding:1mm 1.5mm;margin:1mm 0;font-size:.9em}.schild p{margin:0}
.k{font-size:7.5pt;font-family:monospace}
.boden>.code{margin:22mm auto 0}.boden .unter{text-align:center;padding:23mm 15mm 0}.boden h2{font-size:22pt}
.pfeil{font-size:15pt;font-weight:700}
.schnitt{position:absolute;left:0;right:0;bottom:16mm;height:44mm;border-top:.3mm dashed #000;display:flex;align-items:center;gap:7mm;
padding:0 12mm;font-size:10pt}.schnitt h2{font-size:15pt}.schnitt:before{content:"✂";position:absolute;top:-3.4mm;left:4mm}
@media print{.bar{display:none}}@media screen{.seite{margin:8px auto;box-shadow:0 0 4px #999}}
"""


def _plate(asset, most):
    rows = asset["plate"][:most]
    return '<div class="schild">' + "".join(f"<p>{esc(a + ': ' if a else '')}{esc(b)}</p>" for a, b in rows) + "</div>" if rows else ""


def _words(label, asset, plate, most, cls=""):
    img = (f'<img src="/a/{esc(asset["id"])}/bild?v={esc(asset["picture"])}" alt="">'
           if cls == "gross" and asset["picture"] and middle_of(label, asset) != "picture" else "")
    room, long = {"klein": 12, "gross": 14}.get(cls, 40), max(map(len, asset["title"].split()))
    fit = f' style="font-size:{room / long:.2f}em"' if long > room else ""
    return (f'<div>{img}<h2><span{fit}>{esc(asset["title"])}</span></h2>' + (f'<p>{esc(label["place"])}</p>' if label["place"] else "")
            + (_plate(asset, most) if plate else "") + f'<p class="k">{esc(label["code"])}</p></div>')


LINE = '<div class="linie">Diese Linie muss genau 100 mm lang sein.</div>'


def sheets(items, url_of, plate=True):
    """items: [(Etikett, Asset, Etikett des Abschnitts oder None)] → HTML der Seiten."""
    small = [x for x in items if x[0]["sheet"] in ("wand40", "abschnitt")]
    large = [x for x in items if x[0]["sheet"] == "wand80"]
    out = []
    for group, per, cls, most in ((small, 8, "klein", 4), (large, 2, "gross", 8)):
        for i in range(0, len(group), per):
            out.append(f'<section class="seite"><div class="{cls}">' + "".join(
                f'<div class="e">{code_svg(url_of(lb), lb, a)}{_words(lb, a, plate, most, cls)}</div>'
                for lb, a, _ in group[i:i + per]) + f"</div>{LINE}</section>")
    for lb, a, strip in items:
        if lb["sheet"] != "boden":
            continue
        place = f' <small>{esc(lb["place"])}</small>' if lb["place"] else ""
        cut = f'<div class="schnitt">{code_svg(url_of(strip), strip, a)}{_words(strip, a, plate, 2)}</div>' if strip else ""
        out.append(f'<section class="seite boden">{code_svg(url_of(lb), lb, a)}<div class="unter"><h2>{esc(a["title"][:60])}{place}</h2>'
                   f'<p class="pfeil">↓ vorn ↓</p><p class="k">{esc(lb["code"])}</p></div>{cut}{LINE}</section>')
    return "".join(out)


def document(body, count, note=""):
    return ('<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>Etiketten</title><style>{STYLE}</style><script src="/static/page.js" defer></script></head><body>'
            f'<div class="bar"><button data-print>Drucken</button> <a href="/drucken">Zurück</a><p>{count} auf A4. Mit 100 % drucken, '
            "nicht „an Seite anpassen“. Danach die Linie messen: Ist sie nicht 100 mm lang, das Maß beim Etikett eintragen."
            f"</p>{f'<p>{esc(note)}</p>' if note else ''}</div>{body}</body></html>")
