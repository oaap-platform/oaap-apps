"""Der Weg ins Wiki, immer als die Person, die gerade klickt (RFC-0157 §5, §14).

    App --> /platform/mcp/via/<gateway>/ --> MCP-Gateway --> Wiki-Konnektor --> Wiki

Die App hat kein eigenes Recht im Wiki. Jede Anfrage trägt die Zusicherung der Plattform für die
Person; ohne sie geht nichts. Die Ablagetür des Gateways kennt nur Bücher, die in einem Arbeitsraum
eingehängt sind: für jede Aufgabe entsteht einer und verschwindet danach wieder.
"""
import json
import secrets
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

MCP_VERSION = "2025-11-25"
MAX_PAGES, MAX_BYTES = 60, 4_000_000
KIND = "bookstack"


class WikiError(Exception):
    """Ein Satz für die Person: warum es im Wiki nicht ging."""


class Refused(WikiError):
    """Das Wiki oder das Gateway hat abgelehnt (die Verbindung selbst steht)."""


class Way:
    def __init__(self, url, key, view="personas", gateway="", timeout=60):
        self.url, self.key, self.view, self.gateway, self.timeout = url, key, view, gateway, timeout

    def ready(self):
        return bool(self.url and self.key)

    # ---------------------------------------------------------- HTTP
    def http(self, url, assertion, body=None, extra=None, act=True):
        h = {"Accept": "application/json, text/event-stream", "Authorization": "Bearer " + self.key, **(extra or {})}
        if act:
            if not assertion:
                raise WikiError("Die Plattform hat für diese Anfrage keine Person bestätigt. Bitte neu anmelden.")
            h["X-OAAP-Act-Assertion"] = assertion
        if body is not None:
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), h)
        try:
            r = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            r = e
        except OSError as e:
            raise WikiError(f"Das MCP-Gateway ist nicht erreichbar ({type(e).__name__}).") from None
        try:
            with r:
                raw = r.read(MAX_BYTES + 1)
        except OSError as e:
            raise WikiError(f"Die Antwort des MCP-Gateways brach ab ({type(e).__name__}).") from None
        if len(raw) > MAX_BYTES:
            raise WikiError("Die Antwort des MCP-Gateways ist zu groß.")
        text = raw.decode("utf-8", "replace")
        if (r.headers.get("Content-Type") or "").startswith("text/event-stream"):
            data = ["\n".join(x[5:].lstrip() for x in b.split("\n") if x.startswith("data:"))
                    for b in text.replace("\r\n", "\n").split("\n\n")]
            text = next((d for d in reversed(data) if d), "")
        try:
            doc = json.loads(text) if text.strip() else {}
        except ValueError:
            doc = {}
        return r.status, r.headers, doc if isinstance(doc, dict) else {}

    def via(self):
        if not self.ready():
            raise WikiError("Diese Instanz ist mit keinem MCP-Gateway verbunden.")
        st, _, doc = self.http(self.url, "", act=False)
        gws = [g for g in doc.get("gateways") or [] if isinstance(g, dict) and g.get("via") and g.get("name")]
        gws = [g for g in gws if g["name"] == self.gateway] if self.gateway else gws
        if st != 200 or not gws:
            raise WikiError("In diesem Mandanten gibt es kein MCP-Gateway für diese App."
                            if not self.gateway else f"Das eingestellte MCP-Gateway „{self.gateway}“ gibt es hier nicht.")
        if len(gws) > 1:
            raise WikiError("Es gibt mehrere MCP-Gateways. Welches gilt, trägt die Administration in den Einstellungen "
                            "dieser App ein: " + ", ".join(g["name"] for g in gws) + ".")
        return gws[0]["via"]

    # ----------------------------------------- Bücher wählen und anlegen
    def rooms(self, via, assertion, path="", body=None):
        st, _, doc = self.http(via + "/_workspaces" + path, assertion, body)
        if st != 200:
            raise Refused(str(doc.get("error") or f"Das MCP-Gateway antwortet {st}.")[:500])
        return doc

    def systems(self, assertion):
        """Die Wikis, die das Gateway kennt: [(Name, Titel)]"""
        doc = self.rooms(self.via(), assertion)
        out = [(s["name"], s.get("title") or s["name"]) for s in doc.get("systems") or []
               if s.get("kind") == KIND and s.get("active")]
        if not out:
            raise WikiError("Im MCP-Gateway ist kein Wiki als Ablagesystem eingetragen.")
        return out

    def books(self, assertion, system, offset=0):
        """→ ([(Kennung, Titel)], nächster Anfang oder None)"""
        doc = self.rooms(self.via(), assertion, "/_pick?" + urlencode({"system": system, "offset": offset}))
        return [(str(b["id"]), str(b.get("title") or b["id"])) for b in doc.get("stores") or []], doc.get("next")

    def new_book(self, assertion, system, title):
        made = self.rooms(self.via(), assertion, "/_pick", {"system": system, "title": title}).get("store") or {}
        if not made.get("id"):
            raise WikiError("Das Wiki hat kein Buch angelegt.")
        return str(made["id"]), str(made.get("title") or title)

    def open(self, assertion, system, store):
        return Book(self, assertion, system, store)


class Book:
    """Ein Buch, solange eine Aufgabe dauert (with …)."""

    def __init__(self, way, assertion, system, store):
        self.way, self.assertion, self.system, self.store = way, assertion, system, store
        self.room, self.session = "personas-" + secrets.token_hex(8), ""

    def __enter__(self):
        self.via = self.way.via()
        self.way.rooms(self.via, self.assertion, "", {"id": self.room, "title": "Personas (vorübergehend)", "mounts": [
            {"alias": "wiki", "system": self.system, "store": self.store, "role": "work", "home": True}]})
        try:
            st, h, doc = self.post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": MCP_VERSION, "capabilities": {}, "clientInfo": {"name": "personas", "version": "1"}}})
            self.session = h.get("Mcp-Session-Id") or ""
            if st != 200 or not self.session:
                why = str((doc.get("error") or {}).get("message") or "") if isinstance(doc.get("error"), dict) else ""
                raise WikiError(f"Das MCP-Gateway lässt diese App nicht hinein ({st}). " + (why or "Fehlt das "
                                f"Zugangsprofil oder die Sicht „{self.way.view}“?"))
            self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *a):
        try:
            self.way.rooms(self.via, self.assertion, f"/{self.room}/delete", {})
        except WikiError as e:
            print(f"Arbeitsraum blieb liegen: {e}", flush=True)

    def post(self, msg):
        h = {"X-OAAP-Assistant": "personas", "X-OAAP-Workspace": self.room}
        if self.session:
            h.update({"Mcp-Session-Id": self.session, "MCP-Protocol-Version": MCP_VERSION})
        return self.way.http(f"{self.via}/{self.way.view}", self.assertion, msg, h)

    def call(self, tool, **args):
        st, _, doc = self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                "params": {"name": tool, "arguments": args}})
        err = doc.get("error")
        if err or st != 200:
            raise WikiError(str((err or {}).get("message") if isinstance(err, dict) else err or "")[:500]
                            or f"Das MCP-Gateway antwortet {st}.")
        res = doc.get("result") or {}
        text = "".join(c.get("text", "") for c in res.get("content") or [] if isinstance(c, dict))
        if res.get("isError"):
            raise Refused(text[:500].removeprefix("„wiki“: ") or "Das Wiki lehnt ab.")
        out = res.get("structuredContent")
        if not isinstance(out, dict):
            try:
                out = json.loads(text or "{}")
            except ValueError:
                raise WikiError("Das MCP-Gateway antwortet unverständlich.") from None
        return out

    # ------------------------------------------------------------ Inhalt
    def items(self, path="/"):
        return [i for i in self.call("store_list", path="wiki:" + path).get("items") or []
                if isinstance(i, dict) and i.get("name")]

    def pages(self, path="/"):
        """[(Pfad, Titel)] aller Seiten unter `path`: das Buch, ein Kapitel oder genau eine Seite."""
        parts = [x for x in path.split("/") if x]
        if len(parts) == 2:
            return [(p, t) for p, t in self.pages("/" + parts[0]) if p == path]
        top, out = self.items(), []
        if parts:
            hit = [i for i in top if i["name"] == parts[0]]
            # Heißen Kapitel und Seite gleich, meint der Pfad das Kapitel.
            hit.sort(key=lambda i: i.get("kind") != "folder")
            top = hit[:1]
        for i in top:
            if i.get("kind") == "folder":
                out += [(f"/{i['name']}/{x['name']}", str(x.get("title") or x["name"]))
                        for x in self.items("/" + i["name"]) if x.get("kind") == "document"]
            else:
                out.append(("/" + i["name"], str(i.get("title") or i["name"])))
        return out

    def read(self, path):
        """→ {text, format, title, revision, url, by}; lange Seiten in mehreren Teilen."""
        for _ in range(3):
            d = self.call("store_read", path="wiki:" + path)
            text, more, rev = [str(d.get("text") or "")], d.get("continue_at"), d.get("revision")
            while more and sum(map(len, text)) < MAX_BYTES:
                x = self.call("store_read", path="wiki:" + path, from_line=more)
                if x.get("revision") != rev:
                    break
                text.append(str(x.get("text") or ""))
                more = x.get("continue_at")
            if not more:
                return {"text": "\n".join(text), "format": d.get("format") or "markdown", "title": str(d.get("title") or path),
                        "revision": str(rev or ""), "url": str(d.get("url") or ""), "by": str(d.get("updated_by") or "")}
        raise WikiError(f"Die Seite {path} wird gerade geändert. Bitte gleich noch einmal.")

    def read_all(self, paths):
        """Mehrere Seiten, vier zugleich: {Pfad: Seite oder Refused}"""
        def one(p):
            try:
                return self.read(p)
            except Refused as e:
                return e
        with ThreadPoolExecutor(4) as ex:
            return dict(zip(paths, ex.map(one, paths)))

    def write(self, path, title, text, revision=""):
        a = {"path": "wiki:" + path, "text": text, "title": title, "shrink_ok": True}
        if revision:
            a["revision"] = revision
        d = self.call("store_write", **a)
        return str(d.get("path") or path).removeprefix("wiki:"), str(d.get("revision") or "")
