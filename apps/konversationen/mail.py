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
import re
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr

TOKEN = re.compile(r"\[(V-\d{4}-\d{4,})\]")
TEXT_MAX = 200_000


def _addr(value):
    return [a.lower() for _, a in getaddresses([value or ""]) if a]


def _html_to_text(s):
    s = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>|</h\d>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", s).strip()


def _ids(value):
    return re.findall(r"<[^<>\s]+>", value or "")


def parse(raw):
    """Eine Mail als dict. Nie eine Ausnahme wegen einer kaputten Mail: was
    nicht lesbar ist, bleibt leer."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)

    def h(name):
        try:
            return str(msg.get(name, "") or "").strip()
        except Exception:  # noqa: BLE001 -- kaputte Kopfzeile
            return ""

    text, html_text, atts = "", "", []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = (part.get_content_disposition() or "").lower()
        ctype = part.get_content_type()
        name = part.get_filename()
        if disp == "attachment" or (name and disp != "inline") or (
                name and not ctype.startswith("text/")):
            try:
                size = len(part.get_payload(decode=True) or b"")
            except Exception:  # noqa: BLE001
                size = 0
            atts.append({"name": str(name or "unbenannt")[:200], "type": ctype, "size": size})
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
        "references": _ids(h("References")),
        "subject": h("Subject")[:500],
        "from_addr": frm.lower(),
        "from_name": name[:200],
        "reply_to": reply_to.lower(),
        "to": _addr(h("To")),
        "cc": _addr(h("Cc")),
        "date": h("Date")[:100],
        "text": text.replace("\r\n", "\n")[:TEXT_MAX],
        "attachments": atts,
        "automatic": automatic(msg),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def automatic(msg):
    """RFC-0076 §3.4 / RFC-0153 §9: auf diese Mails nie automatisch antworten.
    Gibt den Grund zurück oder ''."""
    auto = str(msg.get("Auto-Submitted", "") or "").strip().lower()
    if auto and auto != "no":
        return f"Auto-Submitted: {auto}"
    prec = str(msg.get("Precedence", "") or "").strip().lower()
    if prec in ("bulk", "list", "junk"):
        return f"Precedence: {prec}"
    if msg.get("List-Id") or msg.get("List-Unsubscribe"):
        return "Verteiler (List-Id)"
    if msg.get_content_type() == "multipart/report":
        return "Zustellbericht"
    frm = parseaddr(str(msg.get("From", "") or ""))[1].lower()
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
