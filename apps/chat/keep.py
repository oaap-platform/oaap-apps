"""0.44.0 (RFC-0102 Stufe 5): ein Block einer Antwort als Datei, eine Ansicht als Daten.

Speichern löst die Person aus, nie das Modell. Der Browser nennt nur Antwort und Nummer des
Blocks; was gespeichert wird, liest der Server selbst aus der Antwort. Die Blöcke zählt er wie
static/md/markdown.js (test_chat.py vergleicht beide). Diagramme und SVG bleiben Markdown mit
ihrem Codeblock: So zeichnet sie jede Seite, und ein SVG wird nie eine Datei, die Skripte trägt.
"""
import hashlib
import json
import re

MAX_KEPT = 40                       # je Gespräch
VIEW_TYPE = "application/vnd.oaap.view+json"
FENCE = re.compile(r"^\s*```\s*([\w+-]*)\s*$", re.A)
END = re.compile(r"^\s*```\s*$")
SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
HEAD = re.compile(r"^#{1,6}\s+.*$")
RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
ITEM = re.compile(r"^(\s*)([-*+]|[0-9]{1,3}[.)])\s+(.*)$")
NUMBER = re.compile(r"^[+-]?[\d.,\s]+(%|€|[A-Za-z]{1,4})?$")
KINDS = {"json": ("json", "Daten"), "csv": ("csv", "Tabelle"), "md": ("markdown", "Text"), "markdown": ("markdown", "Text")}


def _cells(line):
    t = line.strip()
    t = t[1:] if t.startswith("|") else t
    t = t[:-1] if t.endswith("|") else t
    return [c.strip() for c in t.split("|")]


def blocks(text):
    """[(Art, Inhalt)] in der Reihenfolge der Seite: code:<Sprache>, mermaid, svg, table."""
    lines, out, i = text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), [], 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if m:
            body, i = [], i + 1
            while i < len(lines) and not END.match(lines[i]):
                body.append(lines[i])
                i += 1
            lang = m.group(1).lower()
            out.append((lang if lang in ("mermaid", "svg") else "code:" + lang, "\n".join(body)))
            i += 1
        elif not lines[i].strip() or HEAD.match(lines[i]) or RULE.match(lines[i]):
            i += 1
        elif "|" in lines[i] and i + 1 < len(lines) and SEP.match(lines[i + 1]):
            rows, i = [_cells(lines[i])], i + 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            out.append(("table", rows))
        elif re.match(r"^\s*>", lines[i]):
            quote = []
            while i < len(lines) and re.match(r"^\s*>", lines[i]):
                quote.append(re.sub(r"^\s*>\s?", "", lines[i], count=1))
                i += 1
            out += blocks("\n".join(quote))
        elif ITEM.match(lines[i]):
            while i < len(lines) and (ITEM.match(lines[i]) or re.match(r"^\s{2,}\S", lines[i])):
                i += 1
        else:
            i += 1
    return out


def _cell(c):
    c = re.sub(r"\[([^\]\n]+)\]\([^\s)]+\)", r"\1", c)
    c = re.sub(r"`([^`\n]+)`|\*\*([^*\n]+)\*\*|__([^_\n]+)__|~~([^~\n]+)~~", lambda m: next(x for x in m.groups() if x), c)
    if c[:1] in "=+-@" and c and not NUMBER.match(c):
        c = "'" + c                     # sonst rechnet eine Tabellenkalkulation damit
    return '"' + c.replace('"', '""') + '"' if re.search(r'[;"\n]', c) else c


def file_of(kind, body):
    """(Name, Art wie bei Dokumenten, Text)"""
    if kind == "table":
        n = len(body[0])
        return "Tabelle.csv", "csv", "\n".join(";".join(_cell(c) for c in (r + [""] * n)[:n]) for r in body)
    if kind in ("mermaid", "svg"):
        return ("Diagramm.md" if kind == "mermaid" else "Grafik.md"), "markdown", f"```{kind}\n{body}\n```"
    lang = kind[5:]
    typ, word = KINDS.get(lang, ("text", f"Code ({lang})" if lang else "Text"))
    return word + {"json": ".json", "csv": ".csv", "markdown": ".md"}.get(typ, ".txt"), typ, body


def view_file(m, args):
    """Die Ansicht eines Werkzeugergebnisses als Daten (§6). Nur ASCII: so kommt sie überall mit
    derselben Prüfsumme an. Die Argumente nur, wenn die Person sie ankreuzt."""
    doc = {"tool": str(m.get("name") or ""), "view": m["view"], "result": m.get("raw") or {}}
    if args:
        doc["arguments"] = m.get("arguments") or {}
    return json.dumps(doc).replace("\x7f", "\\u007f").encode("ascii")


def view_entry(m, args):
    data = view_file(m, args)
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
