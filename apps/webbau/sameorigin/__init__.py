"""Eine Seite fremder Herkunft ändert in dieser App nichts.

Alle Apps eines Knotens liegen unter derselben Hauptadresse. Für den Browser
ist das „dieselbe Seite“: Schickt eine fremde Unteradresse heimlich ein
Formular an diese App, geht die Anmeldung mit. Nur `Origin` (und
`Sec-Fetch-Site`) verrät, woher es kam. Deshalb eine Stelle für alle statt
einer Abfrage je Weg:

    class Handler(OriginGuard, BodyGuard, BaseHTTPRequestHandler):

Vor JEDER schreibenden Anfrage gefragt, auch vor denen, die später jemand
ergänzt. Durch kommen: die eigenen Seiten; Skripte und Server (sie schicken
keins von beiden); Aufrufe mit Bearer-Schlüssel (den kann keine Seite einem
Formular mitgeben). Eine App mit öffentlichen Wegen, die einen eigenen
Schlüssel verlangen und auch fremde Seiten bedienen, nennt sie in
`open_paths` -- dort zählt die Anmeldung ohnehin nicht.

Quelle ist `lib/sameorigin`; die Kopien schreibt `check-shared.py --fix`.
"""

READING = ("GET", "HEAD", "OPTIONS")
TEXT = "Zugriff verweigert: Diese Anfrage kam von einer fremden Seite."


def foreign(headers):
    """Nennt der Browser eine andere Herkunft als die dieser App?"""
    origin = (headers.get("Origin") or "").strip()
    if origin and origin.split("://", 1)[-1].lower() != (headers.get("Host") or "").strip().lower():
        return True
    return (headers.get("Sec-Fetch-Site") or "same-origin").strip().lower() not in ("same-origin", "none")


class OriginGuard:
    """Mixin, steht als ERSTES vor `BaseHTTPRequestHandler`."""

    open_paths = ()

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.command in READING or not foreign(self.headers):
            return True
        if (self.headers.get("Authorization") or "")[:7].lower() == "bearer ":
            return True
        path = self.path.split("?")[0]
        if any(path == p or path.startswith(p + "/") for p in self.open_paths):
            return True
        # Den Rumpf abholen: Wer mit ungelesenen Bytes schließt, bricht die
        # Verbindung ab, und statt der Ablehnung käme ein Abbruch an.
        try:
            left = min(int(self.headers.get("Content-Length") or 0), 1 << 20)
            if left > 0:
                self.rfile.read(left)
        except (ValueError, OSError):
            pass
        data = TEXT.encode()
        self.send_response(403)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
        return False
