"""Wiki-Seiten als Text (RFC-0157 §5): Ausschnitte lesen, Interview-Seiten schreiben und zurücklesen.

Die App zeigt nie Markdown an, sondern reinen Text. Beim Schreiben ins Wiki wird jedes Zeichen
geschützt, das dort etwas anderes bedeutete; beim Zurücklesen fallen Schutz und Auszeichnung wieder
weg. Verglichen wird ohne Rücksicht auf Leerraum: ein Umbruch mehr ist keine Änderung.
"""
import html
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote

OPEN = "_Offen._"
OPEN_WORDS = {"", "Offen.", "Übersprungen."}      # so steht eine Frage ohne Antwort da (Format von BDT)
PASSAGE = 1500
HEAD = re.compile(r"^ {0,3}(#{1,6})\s++(.*)$")
FENCE = re.compile(r"^\s*(```+|~~~+)")
LINK = re.compile(r"(!?)\[((?:\\.|[^\[\]\\])*)\]\(\s*+(<[^<>]*>|(?:[^()\s]|\([^()\s]*\))*+)(?:\s++\"[^\"]*\")?\s*+\)")
ENTRY = re.compile(r"/p/([^/?#\s]+)/e/([^/?#\s)>]+)")


def heading(line):
    """(Ebene, Text) einer Überschrift, sonst None. Die Rauten am Ende nimmt Python weg, nicht
    das Muster: „\\s+(.*?)\\s*#*\\s*$“ rechnet bei n Leerzeichen n³ Schritte und hält dabei
    den ganzen Prozess an (CS 1360)."""
    m = HEAD.match(line)
    return (len(m.group(1)), m.group(2).rstrip().rstrip("#").rstrip()) if m else None


def flat(text):
    return " ".join((text or "").split())


# ------------------------------------------------------- Markdown → Text
def _marks(t):
    """Unmaskierte Hervorhebungen weg; „5 * 3“ und „q_tag“ bleiben."""
    def cut(m):
        a, b = t[m.start() - 1:m.start()], t[m.end():m.end() + 1]
        blank = (not a or a.isspace()) and (not b or b.isspace())
        inner = m.group(0)[0] == "_" and a.isalnum() and b.isalnum()
        return m.group(0) if blank or inner else ""
    return re.sub(r"\*+|_+|~~", cut, t)


def inline(t, own=""):
    """Eine Zeile Markdown → Text. Eine Adresse bleibt lesbar; Verweise der App selbst (`own`) nicht."""
    kept = []           # was schon Text ist, steht als Platzhalter da und wird nicht mehr gedeutet

    def keep(s):
        kept.append(s)
        return f"\x00{len(kept) - 1}\x00"

    def back(t):
        while "\x00" in t:
            t = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], t)
        return t

    def rest(t):
        t = re.sub(r"<((?:https?|mailto):[^>\s]+)>", lambda m: keep(back(m[1])), t)
        t = re.sub(r"<br\s*/?>", "\n", t)
        t = re.sub(r"</?[A-Za-z][^<>]*>", "", t)
        return back(html.unescape(_marks(t)))

    def link(m):
        text, url = rest(m[2]), html.unescape(back(m[3].strip("<>")))
        if m[1]:
            return keep(f"[Bild{': ' + text if text else ''}]")
        return keep(text if not url or url == text or own and url.startswith(own) else f"{text} ({url})")

    def raw(m):
        return keep(m[1] if m[1] else m[3].strip() if m[3].strip()[:1] == "`" else m[3])
    t = re.sub(r"\\([!-/:-@\[-`{-~])|(`+)(.+?)(?<!`)\2(?!`)", raw, t.replace("\x00", ""))
    return rest(LINK.sub(link, t))


def plain(md, own=""):
    """Markdown → Text: Absätze durch Leerzeilen, Listenpunkte und Tabellenzeilen je Zeile."""
    out, fence, join = [], "", False
    for raw in (md or "").replace("\r\n", "\n").split("\n"):
        f = FENCE.match(raw)
        if f and (not fence or f[1].startswith(fence)):
            fence, join = ("" if fence else f[1]), False
            continue
        if fence:
            out.append(raw)
            continue
        line = re.sub(r"^\s*(?:>\s?)+", "", raw)
        hard = bool(re.search(r"(?<!\\)(?:\\\\)*\\$", line)) or raw.endswith("  ")
        line = (line[:-1] if hard and line.endswith("\\") else line).strip()
        if not line:
            if out and out[-1]:
                out.append("")
            join = False
            continue
        if (re.fullmatch(r"[\s:|-]+", line) and "-" in line and "|" in line[line.index("-"):]
                or re.fullmatch(r"-{3,}|\*{3,}|_{3,}", line)):
            join = False
            continue
        h = heading(line)
        own_line = h or re.match(r"[-*+]\s+|\d{1,9}[.)]\s+|\|", line)
        if h:
            line = h[1]
        elif line.startswith("|"):
            line = " | ".join(c.strip() for c in line.strip("|").split("|"))
        else:
            line = re.sub(r"^[*+]\s+", "- ", line)
        text = inline(line, own)
        if join and not own_line:
            out[-1] += " " + text
        else:
            out.append(text)
        join = not hard and not (own_line and re.match(r"#|\|", raw.strip()))
    return "\n".join(out).strip()


# ----------------------------------------------------------- HTML → Text
class _Html(HTMLParser):
    """Nur zum Lesen: eine Seite, die mehr enthält als Markdown kann (Tabellen, Kästen)."""

    BLOCK = {"p", "div", "ul", "ol", "table", "blockquote", "pre", "details", "summary", "hr", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.cell = [], 0, False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in self.BLOCK:
            self.out.append("\n\n")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "tr":
            self.cell = False
        elif tag in ("td", "th"):
            self.out.append(" \\| " if self.cell else "")
            self.cell = True
        elif tag == "br":
            self.out.append("\\\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag == "tr":
            self.out.append("\\\n")
        elif tag in self.BLOCK or re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(_shield(re.sub(r"\s+", " ", data)))


def from_html(text):
    p = _Html()
    p.feed(text or "")
    p.close()
    return "".join(p.out)


# ------------------------------------------------------------ Ausschnitte
def passages(md):
    """[(Überschrift, Text)] -- je Abschnitt, lange an Absätzen geteilt. Wörtlich, ohne Auszeichnung."""
    parts, head, buf, fence = [], [], [], False

    def close():
        text = plain("\n".join(buf))
        if text:
            parts.append((" › ".join(h for _, h in head), text))
        buf.clear()
    for line in (md or "").replace("\r\n", "\n").split("\n"):
        fence ^= bool(FENCE.match(line))
        h = None if fence else heading(line)
        if h:
            close()
            level = h[0]
            head = [x for x in head if x[0] < level] + [(level, flat(inline(h[1])))]
        else:
            buf.append(line)
    close()
    out = []
    for title, text in parts:
        piece = ""
        for block in _pieces(text):
            if piece and len(piece) + len(block) + 2 > PASSAGE:
                out.append((title, piece))
                piece = ""
            piece += ("\n\n" if piece else "") + block
        out.append((title, piece))
    return out


def _pieces(text):
    for block in text.split("\n\n"):
        while len(block) > PASSAGE:
            at = max(block.rfind("\n", 200, PASSAGE), block.rfind(". ", 200, PASSAGE) + 1)
            at = at if at > 0 else block.rfind(" ", 200, PASSAGE)
            at = at if at > 0 else PASSAGE
            yield block[:at].strip()
            block = block[at:].strip()
        if block:
            yield block


# ------------------------------------------------------- Interview-Seiten
def _shield(t):
    """Text → Markdown, das im Wiki genau so aussieht."""
    t = re.sub(r"([\\`*_\[\]<>|~])", r"\\\1", t)
    return re.sub(r"&(?=#?\w+;)", "&amp;", t)


def block(text):
    """Eine Antwort als Markdown. „- “ am Zeilenanfang wird eine Liste, sonst gilt jedes Zeichen als Text."""
    out = []
    for part in re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n").strip()):
        lines = [x.strip() for x in part.split("\n") if x.strip()]
        for i, x in enumerate(lines):
            item = x.startswith("- ") and x[2:].strip()
            if item:
                x = "- " + _start(_shield(x[2:].strip()))
            else:
                x = _start(_shield(x))
            after = lines[i + 1] if i + 1 < len(lines) else ""
            if i and not item and lines[i - 1].startswith("- "):
                out.append("")          # sonst gehörte die Zeile zum letzten Punkt
            out.append(x + ("\\" if after and not after.startswith("- ") and not item else ""))
            if after.startswith("- ") and not item:
                out.append("")
        out.append("")
    return "\n".join(out).strip()


def _start(t):
    t = re.sub(r"^(#{1,6})(?=\s|$)", r"\\\1", t)
    t = re.sub(r"^([-+=:])", r"\\\1", t)
    return re.sub(r"^(\d{1,9})([.)])(?=\s|$)", r"\1\\\2", t)


def entry_url(base, pid, eid):
    return f"{base}/p/{quote(pid, safe='')}/e/{quote(eid, safe='')}"


def page(name, base, pid, items):
    """Die Seite einer Kategorie. `items`: [{id, question, answer, follow}]"""
    out = [f"> Diese Seite kommt aus der Persona [{_shield(name)}]({base}/p/{quote(pid, safe='')}). Wer hier etwas "
           "ändert, macht einen Vorschlag: Er gilt erst, wenn ein Gastgeber ihn dort übernimmt."]
    for e in items:
        out.append(f"{'###' if e['follow'] else '##'} [{_shield(flat(e['question']))}]({entry_url(base, pid, e['id'])})")
        out.append(block(e["answer"]) or OPEN)
    return "\n\n".join(out) + "\n"


def read_page(md, base, pid):
    """Eine Interview-Seite → [{id, question, answer, level}]; id leer: diese Frage kam im Wiki dazu.
    Der Verweis auf der Frage ist die Kennung (RFC-0157 §14 W3)."""
    out, cur, fence, seen = [], None, False, set()
    for line in (md or "").replace("\r\n", "\n").split("\n"):
        fence ^= bool(FENCE.match(line))
        h = None if fence else heading(line)
        if h and h[0] <= 3:
            cur = None
            if h[0] > 1:
                eid = next((unquote(m[2]) for m in ENTRY.finditer(h[1]) if unquote(m[1]) == pid), "")
                cur = {"id": "" if eid in seen else eid, "question": flat(inline(h[1], base + "/p/")), "lines": [],
                       "level": h[0]}
                seen.add(eid)
                if cur["question"]:
                    out.append(cur)
        elif cur:
            cur["lines"].append(line)
    for c in out:
        text = plain("\n".join(c.pop("lines")), base + "/p/")
        c["answer"] = "" if flat(text) in OPEN_WORDS else text
    return out


def is_ours(md, base):
    """Stammt die Seite von einer Persona dieser App? Dann ist sie keine Quelle (keine Schleifen)."""
    return any(m.start() >= len(base) and md[m.start() - len(base):m.start()] == base for m in ENTRY.finditer(md or ""))


def slug(name):
    """Wie der Wiki-Konnektor den Pfad zu einem Titel erwartet."""
    s = str(name or "").strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:190] or "seite"
