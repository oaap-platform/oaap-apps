"""Mail lesen und schreiben, ohne Netz (RFC-0153 Stufe 1, RFC-0076 §3.2–§3.4).

Alles hier ist reine Funktion über Bytes und Texte: zerlegen, Faden erkennen,
automatische Mails erkennen, eine Antwort bauen. Das Netz (IMAP, SMTP) steht in
`mailbox.py`, damit die Tests ohne Postfach laufen.

Mailtext ist fremder Inhalt (RFC-0153 §9): er wird nie als HTML ausgegeben, nur
als Text, und HTML-Teile werden zu Text, ohne Bilder, ohne Links aufzulösen.
"""
import email
import email.policy
import hashlib
import html
import json
import re
import subprocess
import sys
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr

TOKEN = re.compile(r"\[(V-\d{4}-\d{4,})\]")
TEXT_MAX = 200_000
HTML_MAX = 2_000_000        # mehr HTML wird nicht angesehen
REFS_MAX = 100              # so viele Bezüge genügen für jeden Faden
READ_SECONDS = 10           # länger darf eine Mail beim Zerlegen nicht brauchen


class Unreadable(Exception):
    """Diese Mail ließ sich nicht zerlegen; noch ein Versuch hilft nicht."""


def _clean(value, line=False):
    """Text, den Datenbank und Kopfzeilen vertragen: keine halben Ersatzzeichen
    (aus `charset=utf-7` und Ähnlichem), in Kopfzeilen kein Zeilenumbruch."""
    s = str(value or "").encode("utf-8", "replace").decode("utf-8")
    return re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]+", " ", s).strip() if line else s


def read(raw, seconds=READ_SECONDS):
    """`parse` in einem eigenen Prozess mit Zeitgrenze.

    Schon der Mailparser von Python braucht für manche Kopfzeilen (16 KB
    Strichpunkte) über acht Sekunden, und solange steht jeder andere Faden der
    App. Eine Mail kann jeder schicken; sie darf die App nicht anhalten."""
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", __file__], input=raw,
                           capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        raise Unreadable(f"nach {seconds} s nicht zerlegt") from None
    if r.returncode:
        last = r.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["Prozess beendet"]
        raise Unreadable(last[0].split(":")[0][:80])
    return json.loads(r.stdout)


def peek(raw):
    """Absender und Betreff, roh und kurz, für eine Mail, die sich nicht zerlegen lässt."""
    out = []
    for name in (b"From", b"Subject"):
        hit = re.search(rb"(?im)^" + name + rb":([^\r\n]{0,200})", raw[:65536])
        out.append(_clean(hit.group(1).decode("utf-8", "replace"), line=True) if hit else "")
    return out


def _addr(value):
    return [a.lower() for _, a in getaddresses([value or ""]) if a]


_TAG = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)")
_END = {t: re.compile(rf"</{t}\s*>", re.I) for t in ("script", "style", "head")}


def _html_to_text(s):
    """HTML zu Text in einem Gang von links nach rechts: nichts wird zweimal
    gelesen, also wächst die Zeit nur mit der Länge."""
    s = s[:HTML_MAX]
    out, i, unclosed = [], 0, set()
    while True:
        lt = s.find("<", i)
        if lt < 0:
            out.append(s[i:])
            break
        out.append(s[i:lt])
        if s.startswith("<!--", lt):
            end = s.find("-->", lt + 4)
            if end < 0:
                break
            i = end + 3
            continue
        tag = _TAG.match(s, lt)
        if not tag and s[lt + 1:lt + 2] not in ("!", "?"):
            out.append("<")             # „a < b“ ist kein Tag
            i = lt + 1
            continue
        gt = s.find(">", lt)
        if gt < 0:
            out.append(s[lt:])
            break
        i = gt + 1
        name, closing = (tag.group(1).lower(), s[lt + 1] == "/") if tag else ("", False)
        if name in _END and not closing and name not in unclosed:
            end = _END[name].search(s, i)
            if end:
                i = end.end()
                out.append(" ")
            else:
                unclosed.add(name)      # weiter hinten kommt auch keines mehr
        elif name == "br" or closing and (name in ("p", "div", "li", "tr") or re.fullmatch(r"h\d", name)):
            out.append("\n")
    text = html.unescape("".join(out))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n(?:[^\S\n]*\n){2,}", "\n\n", text).strip()


def _ids(value):
    return re.findall(r"<[^<>\s]+>", value or "")


def parse(raw):
    """Eine Mail als dict. Nie eine Ausnahme wegen einer kaputten Mail: was
    nicht lesbar ist, bleibt leer."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)

    def h(name):
        try:
            return _clean(msg.get(name, ""), line=True)
        except Exception:  # noqa: BLE001 -- kaputte Kopfzeile
            return ""

    text, html_text, atts = "", "", []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = (part.get_content_disposition() or "").lower()
        ctype = part.get_content_type()
        try:
            name = part.get_filename()
        except Exception:  # noqa: BLE001 -- kaputter Name ist ein Anhang ohne Namen
            name = "unbenannt"
        if disp == "attachment" or (name and disp != "inline") or (
                name and not ctype.startswith("text/")):
            try:
                size = len(part.get_payload(decode=True) or b"")
            except Exception:  # noqa: BLE001
                size = 0
            atts.append({"name": _clean(name, line=True)[:200] or "unbenannt", "type": _clean(ctype, line=True)[:200], "size": size})
            continue
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            body = part.get_content()
        except Exception:  # noqa: BLE001
            body = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        if ctype == "text/plain" and not text:
            text = body
        elif ctype == "text/html" and not html_text:
            html_text = body
    if not text and html_text:
        text = _html_to_text(html_text)
    name, frm = parseaddr(h("From"))
    reply_name, reply_to = parseaddr(h("Reply-To"))
    return {
        "message_id": (_ids(h("Message-ID")) or [""])[0],
        "in_reply_to": (_ids(h("In-Reply-To")) or [""])[0],
        "references": _ids(h("References"))[-REFS_MAX:],
        "subject": h("Subject")[:500],
        "from_addr": frm.lower(),
        "from_name": name[:200],
        "reply_to": reply_to.lower(),
        "to": _addr(h("To")),
        "cc": _addr(h("Cc")),
        "date": h("Date")[:100],
        "text": _clean(text[:2 * TEXT_MAX]).replace("\r\n", "\n")[:TEXT_MAX],
        "attachments": atts,
        "automatic": _clean(automatic(msg), line=True)[:200],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def automatic(msg):
    """RFC-0076 §3.4 / RFC-0153 §9: auf diese Mails nie automatisch antworten.
    Gibt den Grund zurück oder ''."""
    def h(name):
        try:
            return str(msg.get(name, "") or "").strip()
        except Exception:  # noqa: BLE001 -- kaputte Kopfzeile
            return ""

    auto = h("Auto-Submitted").lower()
    if auto and auto != "no":
        return f"Auto-Submitted: {auto}"
    prec = h("Precedence").lower()
    if prec in ("bulk", "list", "junk"):
        return f"Precedence: {prec}"
    if h("List-Id") or h("List-Unsubscribe"):
        return "Verteiler (List-Id)"
    if msg.get_content_type() == "multipart/report":
        return "Zustellbericht"
    frm = parseaddr(h("From"))[1].lower()
    if frm.startswith(("mailer-daemon@", "postmaster@", "no-reply@", "noreply@")) or not frm:
        return "Absender ohne Antwortweg"
    return ""


def addressed_to(m, addresses):
    """Fetch-Regel (RFC-0076 §3.1): nur Mails an eine der gesammelten Adressen."""
    want = {a.lower() for a in addresses if a}
    return bool(want & set(m["to"] + m["cc"]))


def case_number(subject):
    t = TOKEN.search(subject or "")
    return t.group(1) if t else ""


def reply_subject(subject, number):
    s = (subject or "").strip() or "Ihre Nachricht"
    if not re.match(r"(?i)^(re|aw|antw)\s*:", s):
        s = "Re: " + s
    if number and f"[{number}]" not in s:
        s = f"{s} [{number}]"
    return s[:300]


def build(*, from_addr, from_name, to, subject, text, in_reply_to="", references=(),
          auto=False):
    """Eine ausgehende Mail. `auto` setzt Auto-Submitted: auto-replied, damit
    kein Abwesenheitsassistent darauf antwortet (RFC 3834)."""
    msg = EmailMessage()
    msg["From"] = f"{from_name} <{from_addr}>" if from_name else from_addr
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=from_addr.split("@")[-1] or "localhost")
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        refs = [r for r in references if r] + ([in_reply_to] if in_reply_to not in references else [])
        msg["References"] = " ".join(refs[-20:])
    if auto:
        msg["Auto-Submitted"] = "auto-replied"
    msg.set_content(text)
    return msg


def quote_for_case(m, limit=8000):
    """Der Mailtext für den Vorgang: als Textblock, damit nichts darin als
    Markdown oder Link wirkt (fremder Inhalt)."""
    t = (m.get("text") or "").strip()
    if len(t) > limit:
        t = t[:limit] + "\n[… gekürzt, ganzer Text in Konversationen]"
    t = t.replace("```", "ʼʼʼ")
    return "```text\n" + (t or "(kein Text)") + "\n```"


if __name__ == "__main__":      # siehe read()
    sys.stdout.write(json.dumps(parse(sys.stdin.buffer.read())))
