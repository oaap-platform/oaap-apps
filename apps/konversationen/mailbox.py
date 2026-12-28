"""Das Netz: IMAP und SMTP des Postfachs, die Tür zu den Vorgängen.

Zugangsdaten kommen aus den Destinationen `imap` und `smtp` (RFC-0153 §9: das
Passwort ist ein Geheimnis der Destination) und werden nie ausgegeben, auch
nicht in Fehlermeldungen.

Stufe 0 (RFC-0153 §14) hat gemessen: IDLE meldet eine neue Mail nach 0,5 s,
MOVE und UIDPLUS sind da, und der Server legt beim Senden KEINE Kopie unter
„Gesendet“ ab -- deshalb `append_sent`.
"""
import hashlib
import http.client
import imaplib
import json
import re
import select
import smtplib
import socket
import ssl
import time
import urllib.error
import urllib.request

CTX = ssl.create_default_context()
BATCH_BYTES = 60_000_000      # so viel holt ein Durchgang höchstens in den Speicher


class Imap:
    """Die Einstellungen; jede Verbindung ist ein eigenes `open()`."""

    def __init__(self, host, port, user, password, timeout=30):
        self.host, self.port, self.user, self._pw = host, int(port or 993), user, password
        self.timeout = timeout

    def configured(self):
        return bool(self.host and self.user and self._pw)

    def open(self):
        return Conn(self)


class Conn:
    def __init__(self, cfg):
        self.host, self.port, self.user, self._pw = cfg.host, cfg.port, cfg.user, cfg._pw
        self.timeout = cfg.timeout
        self.m = None
        self.folders = {}
        self.caps = set()

    def __enter__(self):
        if self.port == 993:
            self.m = imaplib.IMAP4_SSL(self.host, self.port, ssl_context=CTX, timeout=self.timeout)
        else:
            self.m = imaplib.IMAP4(self.host, self.port, timeout=self.timeout)
            self.m.starttls(ssl_context=CTX)
        self.m.login(self.user, self._pw)
        self.caps = set(self.m.capabilities)
        self._special()
        return self

    def __exit__(self, *a):
        try:
            self.m.logout()
        except Exception:  # noqa: BLE001
            pass
        self.m = None

    def _special(self):
        """Ordner mit besonderer Verwendung (RFC 6154): \\Sent, \\Archive."""
        self.folders = {}
        typ, data = self.m.list()
        for line in data or []:
            s = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            mt = re.match(r'\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$', s)
            if not mt:
                continue
            name = mt.group("name").strip()
            for flag in ("\\Sent", "\\Archive", "\\Trash"):
                if flag.lower() in mt.group("flags").lower():
                    self.folders.setdefault(flag, name)

    def new_messages(self, last_uid, limit=50):
        """[(uid, rohe Bytes)] mit UID > last_uid, gelesen mit BODY.PEEK (lässt
        die Mail ungelesen), dazu die UIDVALIDITY des Posteingangs."""
        self.m.select("INBOX")
        validity = (self.m.untagged_responses.get("UIDVALIDITY") or [b"0"])[-1]
        validity = validity.decode() if isinstance(validity, bytes) else str(validity)
        typ, data = self.m.uid("SEARCH", None, "UID", f"{int(last_uid) + 1}:*")
        uids = [int(u) for u in (data[0].split() if data and data[0] else [])]
        # „n:*“ liefert immer auch die höchste UID, selbst wenn sie kleiner ist
        uids = sorted(u for u in uids if u > int(last_uid))[:limit]
        out, size = [], 0
        for u in uids:
            typ, d = self.m.uid("FETCH", str(u), "(BODY.PEEK[])")
            raw = next((x[1] for x in d or [] if isinstance(x, tuple)), None)
            if raw is not None:
                out.append((u, raw))
                size += len(raw)
                if size > BATCH_BYTES:      # der Rest kommt mit dem nächsten Durchgang
                    break
        return validity, out

    def has_new(self, last_uid):
        """Liegt schon eine Mail mit UID > last_uid da? IDLE meldet nur, was nach
        seinem Beginn ankommt; was während des Sortierens kam, fände es nie
        (RFC-0153 §16 Befund 1)."""
        self.m.select("INBOX")
        typ, data = self.m.uid("SEARCH", None, "UID", f"{int(last_uid) + 1}:*")
        return any(int(u) > int(last_uid) for u in (data[0].split() if data and data[0] else []))

    def archive(self, uid):
        target = self.folders.get("\\Archive") or "Archive"
        if "MOVE" in self.caps:
            typ, _ = self.m.uid("MOVE", str(uid), _quote(target))
            return typ == "OK"
        typ, _ = self.m.uid("COPY", str(uid), _quote(target))
        if typ != "OK":
            return False
        self.m.uid("STORE", str(uid), "+FLAGS", "(\\Deleted)")
        if "UIDPLUS" in self.caps:
            self.m.uid("EXPUNGE", str(uid))
        return True

    def delete_archived(self, message_id, sha256):
        """Genau diese Mail aus dem Archiv löschen (Stufe 4, nach einer Sicherung).

        Gesucht wird nach der Message-ID, gelöscht nur, was Byte für Byte die gesicherte Mail
        ist. Rückgabe: geloescht, fehlt, oder ein Grund, warum sie bleibt."""
        if "UIDPLUS" not in self.caps:
            return "der Server kann nicht einzeln löschen (UIDPLUS)"
        if not re.fullmatch(r"<[!-~]+>", message_id or "") or re.search(r'["\\]', message_id):
            return "keine brauchbare Message-ID"
        typ, _ = self.m.select(_quote(self.folders.get("\\Archive") or "Archive"))
        if typ != "OK":
            return "Archiv nicht zu öffnen"
        typ, data = self.m.uid("SEARCH", None, "HEADER", "Message-ID", f'"{message_id}"')
        if typ != "OK":
            return "Suche im Archiv fehlgeschlagen"
        uids = [u.decode() for u in (data[0].split() if data and data[0] else [])]
        if not uids:
            return "fehlt"
        for u in uids:
            typ, d = self.m.uid("FETCH", u, "(BODY.PEEK[])")
            raw = next((x[1] for x in d or [] if isinstance(x, tuple)), None)
            if raw is None or hashlib.sha256(raw).hexdigest() != sha256:
                continue
            if self.m.uid("STORE", u, "+FLAGS", "(\\Deleted)")[0] != "OK":
                return "Löschen abgelehnt"
            return "geloescht" if self.m.uid("EXPUNGE", u)[0] == "OK" else "Löschen abgelehnt"
        return "im Archiv liegt eine andere Fassung"

    def quota(self):
        """(belegt, Grenze) in KiB oder None (IMAP QUOTA, RFC 9208)."""
        if not any(c.startswith("QUOTA") for c in self.caps):
            return None
        typ, data = self.m.getquotaroot("INBOX")
        hit = re.search(r"STORAGE (\d+) (\d+)", str(data))
        return (int(hit.group(1)), int(hit.group(2))) if typ == "OK" and hit else None

    def mark_seen(self, uid):
        typ, _ = self.m.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
        return typ == "OK"

    def append_sent(self, raw):
        target = self.folders.get("\\Sent")
        if not target:
            return False
        typ, _ = self.m.append(_quote(target), "(\\Seen)",
                               imaplib.Time2Internaldate(time.time()), raw)
        return typ == "OK"

    def idle(self, seconds):
        """Wartet bis zu `seconds` auf eine neue Mail (IDLE, RFC 2177). True,
        wenn der Server eine meldete; ohne IDLE einfach Warten (False)."""
        if "IDLE" not in self.caps:
            time.sleep(seconds)
            return False
        self.m.select("INBOX")
        tag = self.m._new_tag().decode()
        self.m.send(f"{tag} IDLE\r\n".encode())
        self.m.readline()  # "+ idling"
        # Warten mit select statt mit einer Zeitgrenze am Socket: nach einer
        # abgelaufenen Zeitgrenze ist die Datei von imaplib unbrauchbar
        # („cannot read from timed out object“, RFC-0153 §16 Befund 2).
        got = False
        t0 = time.time()
        while True:
            left = seconds - (time.time() - t0)
            if left <= 0:
                break
            pending = getattr(self.m.sock, "pending", lambda: 0)()
            if not pending and not select.select([self.m.sock], [], [], left)[0]:
                break
            line = self.m.readline().decode(errors="replace")
            if not line:
                break
            if "EXISTS" in line or "RECENT" in line:
                got = True
                break
        self.m.send(b"DONE\r\n")
        # bis zur Antwort auf das IDLE lesen
        for _ in range(50):
            line = self.m.readline().decode(errors="replace")
            if not line or line.startswith(tag):
                break
        return got


def _quote(name):
    return name if name.startswith('"') else '"' + name.replace('"', '\\"') + '"'


class Smtp:
    def __init__(self, host, port, user, password, timeout=30):
        self.host, self.port, self.user, self._pw = host, int(port or 465), user, password
        self.timeout = timeout

    def configured(self):
        return bool(self.host and self.user and self._pw)

    def send(self, msg):
        if self.port == 465:
            s = smtplib.SMTP_SSL(self.host, self.port, context=CTX, timeout=self.timeout)
        else:
            s = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
            s.starttls(context=CTX)
        try:
            s.login(self.user, self._pw)
            s.send_message(msg)
        finally:
            try:
                s.quit()
            except Exception:  # noqa: BLE001
                pass


class Cases:
    """Die Tür /platform/cases/submit (OAAP_CASES_URL, OAAP_CASES_KEY)."""

    def __init__(self, url, key):
        self.url, self._key = url, key

    def configured(self):
        return bool(self.url and self._key)

    def _post(self, doc):
        req = urllib.request.Request(self.url, method="POST", data=json.dumps(doc).encode(),
                                     headers={"Authorization": f"Bearer {self._key}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read() or b"{}")
            except ValueError:
                body = {}
            return e.code, body
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
            # nicht erreichbar (Neustart, Aktualisierung): wie eine Absage, später noch einmal
            return 0, {"error": f"Vorgänge nicht erreichbar ({type(e).__name__})"}

    def submit(self, doc):
        return self._post(doc)

    def note(self, number, body, name, reopen=False):
        return self._post({"op": "note", "number": number, "body": body, "name": name,
                           **({"reopen": True} if reopen else {})})

    # Stufe 3 (Vorgänge 0.36.0)
    def child(self, number, doc):
        return self._post(dict(doc, op="child", number=number))

    def close(self, number, body, name):
        return self._post({"op": "close", "number": number, "body": body, "name": name})

    # 0.6.0 (Vorgänge 0.37.0): was darf diese Person an unseren Vorgängen?
    def access(self, uid, number=""):
        return self._post({"op": "access", "user": uid, **({"number": number} if number else {})})

    def read(self, number):
        return self._post({"op": "read", "number": number})
