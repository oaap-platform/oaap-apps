"""Der Rumpf einer Anfrage gehört zu DIESER Anfrage — auch wenn ihn niemand liest.

`BaseHTTPRequestHandler` mit `protocol_version = "HTTP/1.1"` hält die
Verbindung offen und liest die nächste Anfrage dort weiter, wo der Handler
aufgehört hat. Antwortet eine App, ohne den Rumpf (ganz) zu lesen, steht
dessen Rest am Anfang der nächsten Anfrage. Das passiert an vielen Stellen:
eine frühe Ablehnung, ein unbekannter Pfad, ein GET mit Rumpf, ein Formular
über der Lesegrenze. Deshalb eine Stelle für alle statt einer je Zweig:

    class Handler(BodyGuard, BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

Was der Wächter tut:

* Während der Anfrage liefert `self.rfile` höchstens den angekündigten
  Rumpf. Danach ist Ende, wie bei einer Datei.
* Nach der Antwort wird ein ungelesener Rest bis `DRAIN_MAX` verworfen,
  die Verbindung bleibt offen.
* Ist der Rest größer, kommt er nicht rechtzeitig, oder ist das Ende nicht
  sicher zu erkennen (`Transfer-Encoding`, eine `Content-Length`, die keine
  schlichte Zahl oder mehrfach verschieden da ist), schließt die Verbindung.

Die App sieht davon nichts und ändert ihre Antworten nicht. Quelle ist
`lib/httpbody`; die Kopien in den Apps schreibt `check-shared.py --fix`.
"""
import re
import time

DRAIN_MAX = 1 << 20      # so viel Rest wird verworfen, damit die Verbindung bleibt
DRAIN_SECONDS = 5        # und so lange höchstens darauf gewartet
_DIGITS = re.compile(r"[0-9]{1,18}\Z")


class _Body:
    """`rfile` für genau einen Rumpf. `left` ist None, wenn die Länge nicht aus
    der Kopfzeile hervorgeht (chunked): dann liest die App den Strom selbst."""

    def __init__(self, raw, left):
        self.raw = raw
        self.left = left
        self.touched = False

    def _want(self, n):
        self.touched = True
        if self.left is None:
            return n
        return self.left if n is None or n < 0 else min(n, self.left)

    def _took(self, data):
        if self.left is not None:
            self.left -= len(data)
        return data

    def read(self, n=-1):
        n = self._want(n)
        return self._took(self.raw.read(n)) if n else b""

    def read1(self, n=-1):
        n = self._want(n)
        return self._took(self.raw.read1(n)) if n else b""

    def readinto(self, buf):
        data = self.read(len(buf))
        buf[:len(data)] = data
        return len(data)

    def readline(self, limit=-1):
        n = self._want(limit)
        return self._took(self.raw.readline(n)) if n else b""

    def readable(self):
        return True

    @property
    def closed(self):
        return self.raw.closed

    def close(self):
        self.raw.close()


class BodyGuard:
    """Mixin, steht VOR `BaseHTTPRequestHandler`. Alle eigenen Namen beginnen mit
    `_httpbody`: eine App darf selbst `_body` oder `drain` haben."""

    _httpbody = None
    _httpbody_framed = True     # Ende des Rumpfs sicher bekannt?

    def parse_request(self):
        if not super().parse_request():
            return False
        lengths = {v.strip() for v in self.headers.get_all("Content-Length") or []}
        length = next(iter(lengths), "0")
        chunked = self.headers.get("Transfer-Encoding") is not None
        self._httpbody_framed = not chunked and len(lengths) < 2 and bool(_DIGITS.match(length))
        left = None if chunked else int(length) if self._httpbody_framed else 0
        self._httpbody = self.rfile = _Body(self.rfile, left)
        return True

    def end_headers(self):
        # Wer schließen wird, sagt es vorher: sonst schickt die Gegenseite die
        # nächste Anfrage auf eine Verbindung, die gerade zugeht.
        body = self._httpbody
        if body is not None and not self.close_connection \
                and (not self._httpbody_framed or body.left > DRAIN_MAX):
            self.send_header("Connection", "close")
        super().end_headers()

    def handle_one_request(self):
        raw = self.rfile
        try:
            super().handle_one_request()
        finally:
            body, self._httpbody, self.rfile = self._httpbody, None, raw
        if body is None:
            return
        if not self._httpbody_framed:
            self.close_connection = True
            if body.left is None and not body.touched:
                self._httpbody_drain(raw, None)
        elif body.left:
            if not self._httpbody_drain(raw, body.left):
                self.close_connection = True

    def _httpbody_drain(self, raw, left):
        """Den Rest verwerfen. True: er war ganz da, die Verbindung ist sauber.

        Auch vor dem Schließen gelesen: liegen beim Schließen noch Bytes im
        Puffer, bricht das Betriebssystem die Verbindung ab, und die Gegenseite
        verliert womöglich die schon geschickte Antwort. `left` None heißt
        chunked: hier reicht es, wegzunehmen, was bis zum Schlussstück kommt."""
        budget, until, tail = DRAIN_MAX, time.monotonic() + DRAIN_SECONDS, b""
        try:
            while budget > 0 and (left is None or left > 0):
                wait = until - time.monotonic()
                if wait <= 0:
                    return False
                self.connection.settimeout(wait)
                data = raw.read1(min(65536, budget, budget if left is None else left))
                if not data:
                    return False
                budget -= len(data)
                if left is None:
                    tail = (tail + data)[-7:]
                    if tail.endswith(b"0\r\n\r\n"):
                        return False
                else:
                    left -= len(data)
            return left == 0
        except OSError:
            return False
        finally:
            try:
                self.connection.settimeout(self.timeout)
            except OSError:
                pass
