"""Was ist diese Datei? Entschieden wird an den Bytes, nie am Namen (RFC-0102 §3).

Bilder (PNG, JPEG, WebP) werden bis zum Ende gelesen und ohne Beiwerk zurückgegeben, Text ohne
Steuer- und Richtungszeichen. Nichts wird entpackt oder ausgeführt. Nur Standardbibliothek.
Chat und Vorgänge tragen dieselbe Kopie (check-shared.py): Was der Chat abgelegt hat, kommt in
einem Vorgang mit derselben Prüfsumme an.
"""
import struct
import unicodedata
import zlib

MAX_SIDE = 2048


class Refused(Exception):
    """Ein Satz für die Person."""


def clean(text):
    """Zeilen bleiben, andere Steuerzeichen (auch die Trenner in GS1-Codes) werden ein
    Leerzeichen; Richtungs- und unsichtbare Zeichen fallen weg."""
    out = []
    for ch in text.replace("\r\n", "\n"):
        kind = unicodedata.category(ch)
        if ch == "\n" or kind not in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp"):
            out.append(ch)
        elif kind == "Cc":
            out.append(" ")
    return "".join(out).strip()


def lines(text):
    """Wie clean, aber Tabulatoren bleiben: Sie trennen Spalten."""
    return "\t".join(clean("|" + part + "|")[1:-1]
                     for part in text.replace("\r\n", "\n").replace("\r", "\n").split("\t")).strip()


# ------------------------------------------------------------ Lesen und säubern

def _png(b):
    out, pos, size, data, end = [b[:8]], 8, None, False, False
    while pos + 12 <= len(b) and not end:
        n, kind = struct.unpack(">I4s", b[pos:pos + 8])
        body = b[pos + 8:pos + 8 + n]
        if len(body) != n or b[pos + 8 + n:pos + 12 + n] != struct.pack(">I", zlib.crc32(kind + body)):
            raise ValueError
        if (size is None) != (kind == b"IHDR"):
            raise ValueError
        if kind == b"IHDR":
            if n != 13:
                raise ValueError
            size = struct.unpack(">II", body[:8])
        elif kind == b"acTL":
            raise Refused("Bewegte Bilder gehen hier nicht.")
        elif kind == b"IDAT":
            data = True
        elif kind == b"IEND":
            end = True
        elif kind[:1].isupper() and kind != b"PLTE":
            raise ValueError
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            out.append(b[pos:pos + 12 + n])
        pos += 12 + n
    if not (end and data):
        raise ValueError
    return b"".join(out), size


def _jpeg(b):
    out, pos, size, scan = [b"\xff\xd8"], 2, None, False
    while True:
        if b[pos:pos + 1] != b"\xff":
            raise ValueError
        while b[pos:pos + 1] == b"\xff":
            pos += 1
        if pos >= len(b):
            raise ValueError
        mark = b[pos]
        pos += 1
        if mark == 0xD9:                                    # Ende: alles dahinter fällt weg
            if not (size and scan):
                raise ValueError
            return b"".join(out) + b"\xff\xd9", size
        if mark in (0x00, 0x01, 0xD8) or 0xD0 <= mark <= 0xD7:
            raise ValueError
        n = int.from_bytes(b[pos:pos + 2], "big")
        seg = b[pos:pos + n]
        if n < 2 or len(seg) != n:
            raise ValueError
        pos += n
        if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
            if size or n < 8:
                raise ValueError
            size = (int.from_bytes(seg[5:7], "big"), int.from_bytes(seg[3:5], "big"))
        # APP14 von Adobe sagt, wie die Farben gemeint sind; alle anderen APPn und COM sind Beiwerk
        if mark == 0xEE and seg[2:7] == b"Adobe" and n == 14 or not (0xE0 <= mark <= 0xEF or mark == 0xFE):
            out.append(b"\xff" + bytes([mark]) + seg)
        if mark == 0xDA:
            scan, start = True, pos
            while True:
                pos = b.find(b"\xff", pos)
                if pos < 0 or pos + 1 >= len(b):
                    raise ValueError
                if b[pos + 1] == 0 or 0xD0 <= b[pos + 1] <= 0xD7:
                    pos += 2
                else:
                    break
            out.append(b[start:pos])


def _webp(b):
    end = 8 + int.from_bytes(b[4:8], "little")
    if end > len(b) or end < 20:
        raise ValueError
    pos, parts, size, alpha = 12, [], None, False
    while pos + 8 <= end:
        kind, n = b[pos:pos + 4], int.from_bytes(b[pos + 4:pos + 8], "little")
        body = b[pos + 8:pos + 8 + n]
        if len(body) != n or pos + 8 + n > end:
            raise ValueError
        if kind in (b"ANIM", b"ANMF"):
            raise Refused("Bewegte Bilder gehen hier nicht.")
        if kind in (b"VP8 ", b"VP8L"):
            if size:
                raise ValueError
            if kind == b"VP8 ":
                if n < 10 or body[3:6] != b"\x9d\x01\x2a":
                    raise ValueError
                size = tuple(x & 0x3FFF for x in struct.unpack("<HH", body[6:10]))
            else:
                if n < 5 or body[0] != 0x2F:
                    raise ValueError
                bits = int.from_bytes(body[1:5], "little")
                size = ((bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1)
        if kind in (b"VP8 ", b"VP8L", b"ALPH"):
            alpha = alpha or kind == b"ALPH"
            parts.append(kind + struct.pack("<I", n) + body + b"\0" * (n & 1))
        pos += 8 + n + (n & 1)
    if not size:
        raise ValueError
    if alpha:                                               # nur dann braucht es den erweiterten Kopf
        parts.insert(0, b"VP8X" + struct.pack("<II", 10, 0x10) + (size[0] - 1).to_bytes(3, "little")
                     + (size[1] - 1).to_bytes(3, "little"))
    body = b"WEBP" + b"".join(parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body, size


def read(data):
    """(Bytes ohne Beiwerk, Typ, (Breite, Höhe)) oder Refused mit einem Satz."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        how, kind = _png, "image/png"
    elif data[:3] == b"\xff\xd8\xff":
        how, kind = _jpeg, "image/jpeg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        how, kind = _webp, "image/webp"
    else:
        raise Refused("Das ist kein Bild, das hier geht (PNG, JPEG oder WebP).")
    try:
        clean, size = how(data)
    except (ValueError, IndexError, struct.error):
        raise Refused("Dieses Bild ist beschädigt oder enthält etwas anderes als ein Bild.") from None
    if not all(1 <= x <= MAX_SIDE for x in size):
        raise Refused(f"Ein Bild hat höchstens {MAX_SIDE} Bildpunkte je Seite.")
    return clean, kind, size
