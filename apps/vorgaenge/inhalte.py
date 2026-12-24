"""Prozesse als Inhalt: die Einrichtungstür /oaap/setup (RFC-0161 Stufe 3, RFC-0104).

    GET  ?                                 -> die Arten
    GET  ?kind=content[&id=…]              -> was aus Inhalten eingerichtet ist
    GET  ?kind=content-export[&id=…]       -> die Prozesse zum Speichern als Vorlage
    POST {"v": 1, "dry": …, "items": […]}  -> einrichten, je Inhalt ein Prozess
    POST {"v": 1, "dry": …, "remove": […]} -> zurücknehmen

Der Rumpf eines Inhalts der Art case-process ist ein BPMN-Modell als Text; `${NAME}` darin
ist ein Wert der Einrichtung. Die Kennung des Prozesses ist die Kennung des Inhalts. Ein
Prozess hat unveränderliche Versionen: ein neuer Stand wird die nächste, laufende Vorgänge
bleiben auf ihrer. Was ein Mensch veröffentlicht hat, wird nie ersetzt und nie entfernt.

Geprüft wird nur der Schlüssel (Authorization: Bearer <OAAP_SETUP_KEY>); Kopfzeilen über
Personen liest diese Tür nie.
"""
import hashlib
import hmac
import json
import os
import re
from xml.sax.saxutils import escape

import prozess

PATH = "/oaap/setup"
TYPE = "case-process"
MAX_BODY = 1280 * 1024                 # ein Inhalt hat bis 1 MB, dazu die Hülle
MAX_ITEMS = 50
FIELDS = {"kind", "type", "id", "version", "title", "params", "body", "changed"}
USE = re.compile(r"^([a-z0-9][a-z0-9-]{0,62})@[A-Za-z0-9._-]{1,80}(\+neu)?$")
VAR = re.compile(r"\$\{([^}]*)\}")
DECL = re.compile(r"^\ufeff?\s*<\?xml[^>]*\?>")
ENCODING = re.compile(rb"^\s*<\?xml[^>]*encoding=[\"']([A-Za-z0-9._-]+)[\"']")


class Malformed(Exception):
    pass


def authorized(header):
    want = (os.environ.get("OAAP_SETUP_KEY") or "").strip()
    header = header or ""
    given = header[7:].strip() if header[:7].lower() == "bearer " else ""
    return bool(want and given) and hmac.compare_digest(given.encode("utf-8"), want.encode("utf-8"))


def actor_of(header):
    return re.sub(r"[\x00-\x1f\x7f]", "", header or "").strip()[:200] or "?"


def _res(ident, result, note=""):
    return {"kind": "content", "id": ident, "result": result, "note": note}


def fill(body, params):
    """Der Text mit den Werten, für XML geschützt -> (bytes, '') oder (None, Satz)."""
    lacks = sorted({n for n in VAR.findall(body) if n not in params})
    if lacks:
        return None, "Im Modell stehen Werte, die der Inhalt nicht erklärt: " + ", ".join(x[:40] for x in lacks[:5])
    text = VAR.sub(lambda m: escape(str(params[m.group(1)]), {'"': "&quot;", "'": "&apos;"}), body)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + DECL.sub("", text).lstrip()).encode("utf-8"), ""


def describe(model, destination_url):
    """Was der Prozess tut, in einem Satz für die Vorschau."""
    n = sum(s["kind"] in prozess.BAR_KINDS for s in model["steps"].values())
    out = [f"Prozess „{model['name']}“ mit {n} {'Schritt' if n == 1 else 'Schritten'}"]
    rl = prozess.roles(model)
    if rl:
        out.append("Rollen: " + ", ".join(rl[:8]))
    trigger = prozess.start_trigger(model)
    if trigger == "timer":
        out.append("startet von selbst nach Zeitplan")
    elif trigger == "message":
        out.append("startet durch eine Lieferung an einem Tor")
    elif prozess.start_form(model):
        out.append("hat ein Startformular für Webseiten")
    for d in sorted({s["destination"] for s in model["steps"].values() if s["kind"] == "service"}):
        out.append(f"ruft den Dienst „{d}“" + ("" if destination_url(d) else
                                               " (diese Destination ist der Instanz noch nicht zugeordnet)"))
    return "; ".join(out)


class Inhalte:
    def __init__(self, store, destination_url):
        self.store, self.destination_url = store, destination_url
        with store.lock, store.db:
            store.db.execute("CREATE TABLE IF NOT EXISTS process_contents (use TEXT NOT NULL, seq INTEGER NOT NULL, "
                             "key TEXT NOT NULL, version INTEGER NOT NULL, content_version TEXT NOT NULL, "
                             "at TEXT NOT NULL, actor TEXT NOT NULL, PRIMARY KEY (use, seq))")

    def _last(self, use):
        """Was diese Tür für den Inhalt zuletzt veröffentlicht hat; nur wenn es noch da ist."""
        r = self.store.db.execute("SELECT c.* FROM process_contents c JOIN processes p ON p.key=c.key AND "
                                  "p.version=c.version WHERE c.use=? ORDER BY c.seq DESC LIMIT 1", (use,)).fetchone()
        return dict(r) if r else None

    def _publish(self, use, key, xml, item, actor):
        made = self.store.publish_process(key, xml, "oaap-setup", f"Einrichtung ({actor})")
        with self.store.db:
            n = self.store.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM process_contents WHERE use=?", (use,)).fetchone()[0]
            self.store.db.execute("INSERT INTO process_contents VALUES (?,?,?,?,?,?,?)", (
                use, n, key, made["version"], str(item.get("version") or ""), self._now(), actor))
        return made

    def _now(self):
        return self.store.db.execute("SELECT strftime('%Y-%m-%dT%H:%M:%SZ', 'now')").fetchone()[0]

    # --- einrichten
    def apply(self, item, dry, actor):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("kind"), str):
            raise Malformed("item needs kind and id")
        use = item["id"]
        if item["kind"] != "content":
            return dict(_res(use, "refused", "diese App kennt nur die Art content"), kind=item["kind"])
        extra = sorted(set(item) - FIELDS)
        m = USE.match(use)
        if extra or not m or m.group(2):
            return _res(use, "refused", f"unbekanntes Feld {extra[0]}" if extra else "id: <inhalt>@<herkunft>")
        if item.get("type") != TYPE:
            return _res(use, "refused", f"diese App nimmt nur Inhalte der Art {TYPE}")
        if not isinstance(item.get("body"), str) or not isinstance(item.get("params", {}), dict):
            return _res(use, "refused", "der Inhalt eines Prozesses ist ein BPMN-Modell als Text")
        key = m.group(1)
        if not prozess.KEY.match(key):
            return _res(use, "refused", "die Kennung eines Prozesses beginnt mit einem Buchstaben und hat höchstens 40 Zeichen")
        xml, why = fill(item["body"], item.get("params") or {})
        if why:
            return _res(use, "refused", why)
        try:
            model = prozess.parse(xml)
        except prozess.ModelError as e:
            return _res(use, "refused", "das Modell passt nicht: " + "; ".join(e.reasons[:5])[:600])
        with self.store.lock:
            return self._put(item, use, key, xml, model, dry, actor)

    def _put(self, item, use, key, xml, model, dry, actor):
        sha, last, now = hashlib.sha256(xml).hexdigest(), self._last(use), self.store.process(key)
        about = describe(model, self.destination_url)
        if now and now["sha256"] == sha:
            return _res(use, "present", f"Version {now['version']}" + ("" if last else ", gab es hier schon"))
        if now and not last:
            return _res(use, "conflict", f"einen Prozess mit der Kennung {key} gibt es schon („{now['name']}“); er kam nicht "
                                         "aus diesem Inhalt und bleibt")
        if now and now["version"] != last["version"]:
            changed = item.get("changed") or "stop"
            if changed == "keep":
                return _res(use, "present", f"Version {now['version']} hat ein Mensch veröffentlicht, sie bleibt")
            if changed != "beside":
                return _res(use, "conflict", f"von „{now['name']}“ gibt es eine neuere Version {now['version']} von "
                                             f"{now['published_by_name']}; behalten oder den neuen Stand daneben legen")
            return self._beside(item, use + "+neu", key + "-neu", xml, sha, model, dry, actor)
        if now:
            say = f"eingerichtet ist {last['content_version']}, neu ist {item.get('version')}"
            if dry:
                return _res(use, "outdated", f"{say}; wird Version {now['version'] + 1}: {about}")
            made = self._publish(use, key, xml, item, actor)
            return _res(use, "made", f"{say}; ist jetzt Version {made['version']}, laufende Vorgänge bleiben auf ihrer")
        if not dry:
            self._publish(use, key, xml, item, actor)
        return _res(use, "would_make" if dry else "made", about)

    def _beside(self, item, use, key, xml, sha, model, dry, actor):
        if prozess.start_trigger(model) == "timer":
            return _res(use, "refused", "dieser Prozess startet nach Zeitplan; daneben gelegt liefen beide")
        if not prozess.KEY.match(key):
            return _res(use, "refused", "die Kennung ist zu lang, um den neuen Stand daneben zu legen")
        last, now = self._last(use), self.store.process(key)
        if now and now["sha256"] == sha:
            return _res(use, "present", f"liegt schon daneben ({key})")
        if now and (not last or now["version"] != last["version"]):
            return _res(use, "conflict", f"den Prozess {key} gibt es schon, und er ist nicht von hier")
        if not dry:
            self._publish(use, key, xml, item, actor)
        return _res(use, "would_make" if dry else "made", f"kommt daneben, unter der Kennung {key}")

    # --- zurücknehmen
    def remove(self, item, dry):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise Malformed("item needs kind and id")
        use = item["id"]
        if item.get("kind") != "content" or not USE.match(use):
            return dict(_res(use, "refused", "diese App kennt nur die Art content"), kind=item.get("kind"))
        s = self.store
        with s.lock:
            last = self._last(use)
            if not last:
                return _res(use, "gone")
            key, version = last["key"], last["version"]
            now = s.process(key)
            if now["version"] != version:
                return _res(use, "conflict", f"von „{now['name']}“ gibt es eine neuere Version von "
                                             f"{now['published_by_name']}; der Prozess bleibt")
            n = s.db.execute("SELECT COUNT(*) FROM cases WHERE json_extract(tech, '$.process.key')=? AND "
                             "json_extract(tech, '$.process.version')=?", (key, version)).fetchone()[0]
            if n:
                return _res(use, "conflict", f"{n} {'Vorgang benutzt' if n == 1 else 'Vorgänge benutzen'} „{now['name']}“ "
                                             f"Version {version}; der Prozess bleibt")
            if dry:
                return _res(use, "would_remove")
            s.withdraw_process(key, version)
            with s.db:
                s.db.execute("DELETE FROM process_contents WHERE use=? AND seq>=?", (use, last["seq"]))
            back = s.process(key)
            return _res(use, "removed", f"Version {back['version']} gilt wieder" if back else "")

    # --- lesen
    def state(self, use):
        with self.store.lock:
            last = self._last(use)
            now = self.store.process(last["key"]) if last else None
        if not now:
            return {"state": "absent", "ready": False, "version": ""}
        own = now["version"] == last["version"]
        return {"state": "present" if own else "changed", "ready": True, "version": last["content_version"]}

    def listing(self):
        with self.store.lock:
            uses = [r[0] for r in self.store.db.execute("SELECT DISTINCT use FROM process_contents ORDER BY use")]
        rows = [dict(self.state(u), id=u, title=u.split("@")[0]) for u in uses]
        return [r for r in rows if r["state"] != "absent"]

    def pieces(self):
        return [{"id": p["key"], "type": TYPE, "title": f"Prozess {p.get('label') or p['name']}"}
                for p in self.store.processes()]

    def export(self, key):
        p = self.store.process(key, xml=True) if prozess.KEY.match(key or "") else None
        if not p:
            return {"note": "Diesen Prozess gibt es nicht mehr."}
        enc = ENCODING.match(p["xml"])
        try:
            text = p["xml"].decode(enc.group(1).decode("ascii") if enc else "utf-8-sig")
        except (LookupError, UnicodeDecodeError):
            return {"note": "Die Datei dieses Prozesses ist kein lesbarer Text."}
        if VAR.search(text):
            return {"note": "Im Modell steht ${…}; das wäre in einer Vorlage ein Wert. Bitte dort anders schreiben."}
        notes = []
        for s in p["model"]["steps"].values():
            if s["kind"] == "service":
                notes.append(f"„{s['name']}“ ruft den Dienst „{s['destination']}“; die Destination ordnet der andere Mandant selbst zu.")
            if s["kind"] == "call" and s.get("process"):
                notes.append(f"„{s['name']}“ startet den Prozess {s['process']}; er geht nicht mit.")
        return {"piece": {"title": p["name"], "params": {}, "body": text}, "notes": notes[:10]}

    # --- die Tür
    def get(self, q):
        kind, use = q.get("kind", ""), q.get("id", "")
        if not kind:
            return 200, {"v": 1, "kinds": ["content", "content-export"]}
        if kind == "content-export":
            return 200, dict({"v": 1, "kind": kind}, **(dict(self.export(use), id=use) if use else {"items": self.pieces()}))
        if kind == "content":
            return 200, dict({"v": 1, "kind": kind}, **(dict(self.state(use), id=use) if use else {"items": self.listing()}))
        return 200, {"v": 1, "kind": kind, "id": use, "state": "absent", "ready": False, "note": "unknown kind"}

    def post(self, raw, actor):
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise Malformed("body is not JSON")
        if not isinstance(body, dict) or body.get("v") != 1:
            raise Malformed('body must be {"v": 1, ...}')
        field = "remove" if "remove" in body else "items"
        items = body.get(field)
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise Malformed(f"{field} must be a list of at most {MAX_ITEMS}")
        dry = bool(body.get("dry"))
        return {"v": 1, "results": [self.remove(i, dry) if field == "remove" else self.apply(i, dry, actor) for i in items]}
