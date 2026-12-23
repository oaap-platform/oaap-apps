"""Ansichten des Marktplatzes im Chat (MCP Apps, RFC-0075; RFC-0158 §9.1).

Die gemeinsame Tür (mcpdoor, eine Kopie aus lib/) kennt nur Text. Hier kommen
dazu: die Ansicht eines Werkzeugs (`_meta.ui`), `resources/*` für ihren Inhalt
und Ergebnisse, die kein Text sind (ein Bild).
"""
import os

import mcpdoor

UI_MIME = "text/html;profile=mcp-app"
CARDS = "ui://marketplace/cards"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cards.html"), encoding="utf-8") as _f:
    VIEWS = {CARDS: ("Einträge als Karten", _f.read())}


class Content(list):
    """Ein fertiges `content` nach MCP, z. B. ein Bild -- statt eines JSON-Textes."""


class ViewDoor(mcpdoor.Door):
    def view_tool(self, name, *a, uri, visibility=None, **k):
        """Wie tool(); das Werkzeug bringt eine Ansicht mit. visibility ["app"]: nur Ansichten rufen es."""
        def wrap(fn):
            super(ViewDoor, self).tool(name, *a, **k)(fn)
            self.tools[name][0]["_meta"] = {"ui": {"resourceUri": uri, **({"visibility": visibility} if visibility else {})}}
            return fn
        return wrap

    def answer(self, msg, who):
        ok = isinstance(msg, dict) and msg.get("jsonrpc") == "2.0" and "id" in msg
        method, params = (msg.get("method"), msg.get("params") or {}) if ok else ("", {})

        def result(r):
            return {"jsonrpc": "2.0", "id": msg["id"], "result": r}
        if method == "initialize":
            out = super().answer(msg, who)
            out["result"]["capabilities"]["resources"] = {}
            return out
        if method == "resources/list":
            return result({"resources": [{"uri": u, "name": n, "mimeType": UI_MIME} for u, (n, _h) in VIEWS.items()]})
        if method == "resources/templates/list":      # gehört zur Fähigkeit; ohne Antwort hielte ein Gateway alles an
            return result({"resourceTemplates": []})
        if method == "resources/read":
            uri = params.get("uri") if isinstance(params, dict) else None
            if uri not in VIEWS:
                return {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32002, "message": "Resource not found"}}
            return result({"contents": [{"uri": uri, "mimeType": UI_MIME, "text": VIEWS[uri][1],
                                         "_meta": {"ui": {"csp": {}, "prefersBorder": True}}}]})
        if method == "tools/call" and isinstance(params, dict):
            entry = self.tools.get(params.get("name"))
            if entry and getattr(entry[1], "content", False):
                try:
                    args = params.get("arguments")
                    return result({"content": list(entry[1](args if isinstance(args, dict) else {}, who)), "isError": False})
                except mcpdoor.Refused as e:
                    return result({"content": [{"type": "text", "text": str(e)}], "isError": True})
        return super().answer(msg, who)
