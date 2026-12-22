"""Der Kern von help: Quellen holen, Index bauen, Antworten formen.

Seite, API und MCP-Tür rufen DIESELBEN drei Funktionen -- `search`,
`read`, `topics` -- und bekommen dieselben Felder. Die Sichtbarkeit
(`index.visible`) steht in diesen drei Funktionen, nicht in den Türen
(RFC-0078 §6: eine Prüfung hinter jeder Tür).

Links zum Original entstehen beim Antworten aus einer Vorlage (§7), nie
im Index: eine geänderte Vorlage ändert sofort jeden Link.
"""
import copy
import datetime
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import appearance
import apps_source
import finding
import guide_requests
import index as ix
import source_list as sl
import sources as src
import written

ARCHIVE_SOURCE = "oaap-docs"
# Die Doku im Paket (RFC-0078 §3 `seed`): antwortet, bis der erste Abruf
# gelingt, und auf einem Knoten ohne Destination (M10).
SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed", "oaap-docs.tar.gz")
LOCAL_SOURCE = "local"
# L20: so viele weitere passende Abschnitte nennt ein Treffer höchstens.
MORE_SECTIONS = 3
APPS_SOURCE = apps_source.SOURCE
# Was ein Hilfsprodukt ohne Anmeldung über sich sagt: kein Name der Instanz,
# keine Rollen.
PUBLIC_PRODUCT = {"product", "title", "color", "lang", "entry", "version", "channel", "app", "source"}
TRUST = {ARCHIVE_SOURCE: "platform", APPS_SOURCE: apps_source.TRUST, LOCAL_SOURCE: "local"}
# RFC-0094 §5: die Plattform-Doku ist ein Hilfsprodukt unter anderen. Typ
# nach Ordner, solange ein Dokument selbst keinen nennt.
OAAP_PRODUCTS = {
    "oaap": {"title": "OAAP-Plattform", "color": "#2b5f8a"},
    "oaap-cli": {"title": "OAAP-Kommandozeile", "color": "#4a4a46"},
    "notizen": {"title": "Eigene Notizen", "color": "#8a5a00"},
}
OAAP_KINDS = (("cli/", "cli"), ("szenarien/", "tutorial"), ("faq/", "faq"),
              ("betrieb/", "admin-guide"))


def oaap_product_kind(path):
    product = "oaap-cli" if path.startswith("cli/") else "oaap"
    kind = next((k for pre, k in OAAP_KINDS if path.startswith(pre)), "")
    return product, kind


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Library:
    def __init__(self, data_dir, env=os.environ):
        self.data_dir = data_dir
        self.env = env
        os.makedirs(src.local_dir(data_dir), exist_ok=True)
        self.index = ix.Index(os.path.join(data_dir, "index.db"))
        self.archive_file = os.path.join(data_dir, "archive.tar.gz")
        self.state_file = os.path.join(data_dir, "fetch.json")
        self.lock = threading.Lock()
        self.list = sl.SourceList(data_dir, lambda: self.env)
        self.look = appearance.Appearance(data_dir)
        self.requests = guide_requests.Requests(data_dir, env)
        self.link_prefix = ""
        self._touch = {"dirty": False, "running": False, "lock": threading.Lock()}

    @property
    def public(self):
        """Derselbe Kern über dem EIGENEN Index des öffentlichen Pfads, in dem nur
        steht, was öffentlich ist (0.11.0). Damit kennen auch Zähler, Pfade,
        Überdeckungen und Vorschläge nichts anderes -- nicht nur die Türen, an
        die jemand gedacht hat."""
        p = copy.copy(self)
        p.index = ix.Index(os.path.join(self.data_dir, "public.db"))
        p.link_prefix = "/public"
        return p

    # --- Einstellungen (Konfiguration der Instanz) ---------------------
    @property
    def archive_path(self):
        return (self.env.get("HELP_ARCHIVE_PATH") or "/tar.gz/refs/heads/main").strip()

    @property
    def public_base(self):
        """Die eigene öffentliche Adresse (RFC-0043: OAAP_INSTANCE_NAMES, die erste ist die
        kanonische) -- für klickbare Links auf die Leseseite (W5, 0.5.0). Leer ohne Namen."""
        names = [n.strip() for n in (self.env.get("OAAP_INSTANCE_NAMES") or "").split(",")]
        first = next((n for n in names if n.startswith(("https://", "http://"))), "")
        return first.rstrip("/")

    @property
    def searchable(self):
        """Dürfen Suchmaschinen die öffentlichen Seiten aufnehmen (RFC-0156 D10)?
        Nur freigegeben UND mit bekannter Adresse: ohne sie gäbe es keine kanonische. Eine
        Testinstanz nie: dort sagt schon die Plattform an jeder Antwort noindex."""
        return self.look.get()["search"] and bool(self.public_base) and finding.production(self.env)

    def link(self, doc, anchor=""):
        """Die Leseseite dieses Dokuments in der Hilfe selbst, auf dem Pfad, auf dem gefragt
        wurde: wer ohne Anmeldung fragt, bekommt keinen Link hinter die Anmeldung."""
        base = self.public_base
        if not base:
            return ""
        return (f"{base}{self.link_prefix}/doc/{quote(doc['source'])}/{quote(doc['id'])}"
                + (f"#{quote(anchor)}" if anchor else ""))

    @property
    def web_template(self):
        return (self.env.get("HELP_WEB_TEMPLATE") or "").strip()

    @property
    def oaap_docs(self):
        """Ist die Plattform-Doku eingeschaltet? Aus heißt: auch der seed bleibt
        draußen, die Destination docs-origin darf ungebunden sein."""
        return self.list.get(ARCHIVE_SOURCE)["enabled"]

    @property
    def docs_root(self):
        return apps_source.root_of(self.env)

    @property
    def max_bytes(self):
        try:
            return int(self.env.get("HELP_MAX_BYTES") or src.MAX_BYTES)
        except ValueError:
            return src.MAX_BYTES

    # --- Abruf und Bau ----------------------------------------------------
    def state(self):
        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _write_state(self, st):
        tmp = self.state_file + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.state_file)

    def _archive_docs(self):
        """Die Dokumente des zuletzt angenommenen Archivs -- oder, solange es
        keines gibt, die des seed im Paket. Gibt (Dokumente, Herkunft)."""
        for path, origin in ((self.archive_file, "fetch"), (self.seed, "seed")):
            try:
                with open(path, "rb") as f:
                    return src.read_archive(f.read()), origin
            except (OSError, src.Refused):
                continue
        return [], ""

    @property
    def seed(self):
        return self.env.get("HELP_SEED_FILE") or SEED

    def _archive_files(self, path, wanted, folder=""):
        try:
            with open(path, "rb") as f:
                return src.read_files(f.read(), wanted, folder)
        except (OSError, src.Refused):
            return {}

    def _platform(self, entry):
        archive, origin = self._archive_docs()
        docs = []
        for path, text in archive:
            product, kind = oaap_product_kind(path)
            docs.append({"path": path, "text": text, "product": product, "kind": kind, "lang": "de"})
        file = self.archive_file if origin == "fetch" else self.seed
        present = {d["product"] for d in docs}
        products = [dict(OAAP_PRODUCTS[p], product=p, entry="", version="", channel="", app="OAAP")
                    for p in ("oaap", "oaap-cli") if p in present]
        return docs, products, lambda wanted: self._archive_files(file, wanted), {"origin": origin}

    def _notes(self, entry):
        docs = [{"path": p, "text": t, "product": "notizen"} for p, t in src.read_local(self.data_dir)]
        products = [dict(OAAP_PRODUCTS["notizen"], product="notizen", entry="", version="",
                         channel="", app="OAAP")] if docs else []
        return docs, products, lambda wanted: src.read_below(src.local_dir(self.data_dir), wanted), {}

    def _apps(self, entry):
        docs, products, state = apps_source.read(self.docs_root)
        bases = {d["product"]: d["image_base"] for d in docs}

        def files(wanted):
            out = {}
            for pid, base in bases.items():
                mine = {w[len(pid) + 1:] for w in wanted if w.startswith(pid + "/")}
                out.update({f"{pid}/{k}": v for k, v in src.read_below(base, mine).items()})
            return out
        return docs, products, files, state

    def _git(self, entry):
        """Eine Git-Quelle aus ihrem zuletzt angenommenen Archiv (RFC-0156 §4)."""
        g = entry["git"]
        path = src.git_archive(self.data_dir, entry["id"])
        try:
            with open(path, "rb") as f:
                data = f.read()
            files = src.read_archive(data, folder=g["folder"])
        except OSError:
            return [], [], None, {}
        except src.Refused as e:         # der Ordner wurde seit dem Abruf geändert
            return [], [], None, {"note": str(e)}
        raw = src.read_files(data, {"help.yaml"}, g["folder"], src.MAX_DOC).get("help.yaml")
        return self._tree(entry, files, raw, lambda wanted: self._archive_files(path, wanted, g["folder"]))

    def _written(self, entry):
        """Eine geschriebene Quelle aus ihrem jetzigen Stand (RFC-0156 §5)."""
        store = written.Store(self.data_dir, entry["id"])
        pages = store.current()["pages"]
        got = store.files({p for p in pages if p.endswith(".md") or p == "help.yaml"})
        raw = got.pop("help.yaml", None)
        return self._tree(entry, [(p, t.decode("utf-8")) for p, t in sorted(got.items())], raw, store.files)

    def _tree(self, entry, files, raw, reader):
        """Ein Ordner mit Markdown und vielleicht `help.yaml`, egal woher."""
        d = entry["defaults"]
        meta, note = sl.help_yaml(raw.decode("utf-8", "replace"), ix.KINDS) if raw else ({"kinds": {}}, "")
        audience = meta.get("audience") or sl.default_audience(entry)
        lang = meta.get("lang") or d["lang"]
        docs = [{"path": p, "text": t, "product": d["product"], "lang": lang, "audience": audience,
                 "readers": meta.get("readers") or [], "kind": apps_source._kind(p, meta["kinds"])}
                for p, t in files]
        texts = dict(files)
        first = next((n for n in (meta.get("entry"), "index.md", "README.md") if n in texts), "")
        products = [{"product": d["product"], "title": meta.get("title") or entry["title"],
                     "color": meta.get("color") or "", "lang": lang, "version": "", "channel": "",
                     "entry": (ix.front_matter(texts[first])[0].get("id") or first[:-3]) if first else "",
                     "app": ""}]
        return docs, products, reader, {"note": note}

    def _documents(self, entries=None):
        """(Dokumente, Hilfsprodukte, {Quelle: Bildleser}, {Quelle: Zustand}) aller
        eingeschalteten Quellen. Reichweite und Rollenfilter kommen allein aus der
        Quellenliste (RFC-0156 §3), nie aus dem Inhalt."""
        docs, products, files, states = [], [], {}, {}
        taken = set(sl.FIXED_PRODUCTS)
        readers = {"platform": self._platform, "apps": self._apps, "notes": self._notes, "git": self._git,
                   "written": self._written}
        # Feste Quellen zuerst: ein Hilfsprodukt gehört der App, die es mitbringt.
        entries = sorted(self.list.all() if entries is None else entries, key=lambda e: e["kind"] in sl.OWN)
        for e in entries:
            sid = e["id"]
            if not e["enabled"]:
                continue
            found, prods, reader, states[sid] = readers[e["kind"]](e)
            if e["kind"] in sl.OWN and prods and prods[0]["product"] in taken:
                other = f"{prods[0]['product']}-{sid}"
                states[sid]["note"] = (f"Das Hilfsprodukt {prods[0]['product']} bringt schon eine App mit; "
                                       f"diese Quelle heißt hier {other}.")
                for x in found + prods:
                    x["product"] = other
            taken |= {p["product"] for p in prods}
            for d in found:
                d.update(source=sid, priority=e["priority"], trust=TRUST.get(sid, "tenant"),
                         reach=e["reach"], open=not e["role_filter"])
            docs += found
            products += [dict(p, source=sid) for p in prods]
            if reader:
                files[sid] = reader
        return docs, products, files, states

    def _build(self):
        docs, products, files, states = self._documents()
        rows = ix.prepare(docs)
        media = {}
        for sid, reader in files.items():
            wanted = set().union(*[r["images"] for (s, _i), r in rows.items() if s == sid] or [set()])
            for path, raw in (reader(wanted) if wanted else {}).items():
                kind = src.image_type(raw)
                if kind:
                    media[(sid, path)] = (kind, raw)
            have = sum(1 for p in wanted if (sid, p) in media)
            states[sid].update(images=have, images_missing=len(wanted) - have)
        public = {k: r for k, r in rows.items() if ix.is_public(r)}
        shown = {r["product"] for r in public.values()}
        # Erst der öffentliche: scheitert er, bleibt auch der andere, wie er war.
        ix.write(self.public.index.path, public,
                 [{k: v for k, v in p.items() if k in PUBLIC_PRODUCT} for p in products
                  if p["product"] in shown], media)
        ix.write(self.index.path, rows, products, media)
        self._apps_stamp = apps_source.stamp(self.docs_root)
        counts = {}
        for s, _i in rows:
            counts[s] = counts.get(s, 0) + 1
        for sid, x in states.items():
            x["documents"] = counts.get(sid, 0)
        self._apps_state = states.get(APPS_SOURCE) or {"ok": False, "error": "ausgeschaltet"}
        return states

    def _after_build(self, st, states):
        """Trägt in den Zustand ein, was der Bau gesehen hat."""
        origin = (states.get(ARCHIVE_SOURCE) or {}).get("origin")
        if origin:
            st["answering"] = origin
        st[LOCAL_SOURCE] = {"at": now(), "ok": True, "files": len(src.read_local(self.data_dir))}
        st[APPS_SOURCE] = self._apps_state
        st["built"] = {sid: {k: x[k] for k in ("documents", "images", "images_missing", "note") if x.get(k)}
                       for sid, x in states.items()}
        st["documents"] = self.index.count()

    def _get(self, entry):
        """Holt das Archiv EINER Quelle und prüft es ganz (ohne Sperre: ein
        langsames Ziel hält die Verwaltung nicht an). (Bytes, Dateien)"""
        if entry["kind"] == "platform":
            data = src.fetch(src.destination_url(self.env), self.archive_path, max_bytes=self.max_bytes)
            return data, len(src.read_archive(data))
        g = entry["git"]
        base = sl.destinations(self.env).get(g["destination"], "")
        data = src.fetch(base, g["archive_path"], max_bytes=self.max_bytes, missing=(
            f"Die Destination {g['destination']} ist dieser Instanz nicht zugeordnet (Portal: Seite "
            "der Instanz, Reiter Netz & Adressen, Destinationen, „Zuordnen“)."))
        return data, len(src.read_archive(data, folder=g["folder"]))

    def _room(self, path, size):
        """Alle Archive zusammen unter MAX_ALL (RFC-0156 §4)."""
        files = [self.archive_file] + [src.git_archive(self.data_dir, e["id"])
                                       for e in self.list.all() if e["kind"] == "git"]
        total = size + sum(os.path.getsize(f) for f in files if f != path and os.path.exists(f))
        if total > src.MAX_ALL:
            raise src.Refused(f"Alle geholten Quellen zusammen wären größer als "
                              f"{src.MAX_ALL // (1024 * 1024)} MB.")

    def refresh(self, only=None):
        """Holt die Archive (alle, oder die Quelle `only`) und baut den Index
        neu. Scheitert ein Abruf oder wird ein Archiv abgelehnt, antwortet der
        alte Stand dieser Quelle weiter, und der Fehler steht an ihr (§3.1, M4).
        Gibt den neuen Zustand zurück."""
        todo = [e for e in self.list.all() if e["kind"] in ("platform", "git") and e["enabled"]
                and only in (None, e["id"])]
        results = {}

        def one(e):
            try:
                results[e["id"]] = self._get(e) + ("",)
            except src.Refused as x:
                results[e["id"]] = (None, 0, str(x))
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(one, todo))
        with self.lock:
            st = self.state()
            for e in todo:
                sid, (data, files, error) = e["id"], results[e["id"]]
                now_e = self.list.get(sid)
                if e["kind"] == "git" and (not now_e or now_e["git"] != e["git"]):
                    continue              # inzwischen entfernt oder geändert
                path = self.archive_file if e["kind"] == "platform" else src.git_archive(self.data_dir, sid)
                entry = {"at": now(), "ok": False, "error": error, "sha256": "", "files": 0}
                if data is not None:
                    try:
                        self._room(path, len(data))
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path + ".new", "wb") as f:
                            f.write(data)
                        os.replace(path + ".new", path)
                        entry.update(ok=True, sha256=src.sha256(data), files=files)
                    except src.Refused as x:
                        entry["error"] = str(x)
                if e["kind"] == "platform":
                    st[sid] = entry
                    if entry["ok"]:
                        st["last_good"] = entry
                else:
                    g = st.setdefault("git", {})
                    g[sid] = dict(entry, last_good=entry if entry["ok"] else (g.get(sid) or {}).get("last_good"))
            if only in (None, ARCHIVE_SOURCE) and not self.oaap_docs:
                # Ohne Plattform-Doku kein Abruf.
                st[ARCHIVE_SOURCE] = {"at": now(), "ok": True, "error": "",
                                      "skipped": "HELP_OAAP_DOCS=off", "files": 0}
            self._after_build(st, self._build())
            self._write_state(st)
            return st

    def due(self, hours):
        """Die Quellen, deren nächster Abruf fällig ist."""
        st, out = self.state(), []
        for e in self.list.all():
            if e["kind"] not in ("platform", "git") or not e["enabled"]:
                continue
            last = st.get(e["id"]) if e["kind"] == "platform" else (st.get("git") or {}).get(e["id"])
            every = hours if e["kind"] == "platform" else e["git"]["every_hours"]
            try:
                t = datetime.datetime.strptime((last or {}).get("at") or "", "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                out.append(e["id"])
                continue
            age = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - t
            if not 0 <= age.total_seconds() < max(0.1, every) * 3600:
                out.append(e["id"])
        return out

    def rebuild(self):
        """Neu bauen aus den zuletzt angenommenen Archiven (oder seed), der
        App-Doku und den Notizen -- ohne neuen Abruf. Nach einer Änderung an
        den Quellen und wenn der Knoten die App-Doku geändert hat."""
        with self.lock:
            st = self.state()
            self._after_build(st, self._build())
            self._write_state(st)

    def touch(self):
        """Neu bauen, bald und im Hintergrund: wer fünfzig Seiten nacheinander
        schreibt, wartet nicht fünfzigmal auf den ganzen Index."""
        t = self._touch
        with t["lock"]:
            t["dirty"] = True
            if t["running"]:
                return
            t["running"] = True
        threading.Thread(target=self._settle, daemon=True).start()

    def _settle(self):
        t, tries = self._touch, 0
        while True:
            with t["lock"]:
                if not t["dirty"]:
                    t["running"] = False
                    return
            time.sleep(0.5)
            with t["lock"]:
                t["dirty"] = False
            try:
                self.rebuild()
                tries = 0
            except Exception as e:              # noqa: BLE001
                tries += 1
                print(f"Index nicht gebaut: {e}", flush=True)
                if tries < 5:
                    time.sleep(2 * tries)
                    with t["lock"]:
                        t["dirty"] = True

    # --- Quellenliste (RFC-0156 §2) -----------------------------------------
    def newly_public(self, entry):
        """[(Schlüssel, Titel)] der Dokumente, die mit dieser Änderung OHNE
        Anmeldung zu lesen wären und es bisher nicht sind (§3, D3)."""
        entry, entries = self.list.with_entry(entry)
        def pub(es):
            only = [e for e in es if e["id"] == entry["id"]]
            return {k: r["title"] for k, r in ix.prepare(self._documents(only)[0]).items() if ix.is_public(r)}
        before, after = pub(self.list.all()), pub(entries)
        return sorted((f"{k[0]}:{k[1]}", t) for k, t in after.items() if k not in before)

    def save_source(self, entry, new=False):
        entry = self.list.save(entry, new)
        self.rebuild()
        return entry

    def remove_source(self, sid):
        """Nimmt eine eigene Quelle heraus: Liste, Index, geholter Stand oder Ablage."""
        self.list.remove(sid)
        with self.lock:
            try:
                os.remove(src.git_archive(self.data_dir, sid))
            except FileNotFoundError:
                pass
            written.Store(self.data_dir, sid).forget()
            st = self.state()
            (st.get("git") or {}).pop(sid, None)
            self._write_state(st)
        self.rebuild()

    def footer(self, *, roles):
        """[(Text, Adresse, fremd?)] der Fußzeile. Ein Dokument, das die Person
        nicht sehen darf, fehlt."""
        out = []
        for x in self.list.links():
            if x["target"].startswith("https://"):
                out.append((x["label"], x["target"], True))
                continue
            d = self.index.get(x["target"])
            if d and ix.visible(d, roles):
                out.append((x["label"], f"{self.link_prefix}/doc/{quote(d['source'])}/{quote(d['id'])}", False))
        return out

    def legal_missing(self):
        """Impressum/Datenschutz ohne Link, obwohl etwas öffentlich ist (§7)."""
        if (self.env.get("HELP_PUBLIC") or "").strip().lower() != "on" or not any(
                e["enabled"] and e["reach"] == "public" for e in self.list.all()):
            return []
        labels = [x["label"].lower() for x in self.list.links()]
        return [w for w in ("Impressum", "Datenschutz") if not any(w.lower() in x for x in labels)]

    rebuild_local = rebuild

    def apps_changed(self):
        """Hat der Knoten die App-Doku geändert, seit zuletzt gebaut wurde?"""
        return apps_source.stamp(self.docs_root) != getattr(self, "_apps_stamp", None)

    # --- Antworten ---------------------------------------------------------
    def url(self, doc, anchor=""):
        template, folder = "", ""
        if doc["source"] == ARCHIVE_SOURCE:
            template = self.web_template
        else:
            g = (self.list.get(doc["source"]) or {}).get("git") or {}
            template, folder = g.get("web_template", ""), g.get("folder", "")
        if not template:
            return ""
        u = template.replace("{path}", quote(folder + doc["path"], safe="/"))
        return u + (f"#{anchor}" if anchor else "")

    def _meta(self, doc, version=None):
        out = {"id": doc["id"], "title": doc["title"], "source": doc["source"],
               "product": doc.get("product", ""), "kind": doc.get("kind", ""),
               "readers": doc.get("readers", []), "app_version": doc.get("app_version", ""),
               "channel": doc.get("channel", ""),
               "trust": doc["trust"], "url": self.url(doc), "link": self.link(doc),
               "checked_against": doc["checked_against"], "checked_on": doc["checked_on"],
               "applies_from": doc["applies_from"], "applies_until": doc["applies_until"],
               "audience": doc["audience"], "lang": doc["lang"], "tags": doc["tags"]}
        a = ix.applies(doc, version)
        if a is not None:
            out["applies_to_version"] = a
        return out

    def search(self, query, *, roles, limit=8, source=None, tags=None, version=None,
               product=None, kind=None):
        limit = max(1, min(int(limit or 8), ix.MAX_LIMIT))
        hits, by_doc = [], {}
        # L20 (0.6.0): ein Treffer je Dokument -- sein bester Abschnitt vorn,
        # die weiteren als `more`. Vorher füllte ein langes Dokument mit
        # vielen passenden Abschnitten die Liste (6 von 8) und verdrängte
        # andere Dokumente. Darum hier aus dem vollen Vorrat schöpfen.
        for h in self.index.search(query, limit=ix.MAX_LIMIT, source=source, tags=tags,
                                   product=product or None, kind=kind or None):
            d = h["doc"]
            if not ix.visible(d, roles):
                continue
            key = (d["source"], d["id"])
            if key in by_doc:
                more = by_doc[key].setdefault("more", [])
                if len(more) < MORE_SECTIONS:
                    more.append({"section": h["section"], "anchor": h["anchor"],
                                 "link": self.link(d, h["anchor"])})
                continue
            m = self._meta(d, version)
            m.update(section=h["section"], anchor=h["anchor"], snippet=h["snippet"],
                     url=self.url(d, h["anchor"]), link=self.link(d, h["anchor"]))
            by_doc[key] = m
            hits.append(m)
        # Lücke (§15.4): kein Abschnitt trägt alle Wörter -- ohne Personenbezug gezählt.
        if query and not self.index.strict(query):
            try:
                self.requests.record_gap(query)
            except Exception:
                pass
        # Ein Text, der für die genannte Version nicht stimmt, rückt nach
        # hinten (zentrale Instanz: markieren, nicht weglassen -- §8).
        hits.sort(key=lambda m: m.get("applies_to_version") is False)
        return hits[:limit]

    def read(self, ref, *, roles, section=None, version=None):
        """Das Dokument (oder ein Abschnitt) mit Metadaten; None, wenn es
        fehlt ODER nicht sichtbar ist -- beides gleich beantwortet (§11)."""
        d = self.index.get(ref)
        if not d or not ix.visible(d, roles):
            return None
        out = self._meta(d, version)
        body = d["body"]
        if section:
            want = ix.slug(section)
            parts = [s for s in ix.sections(body) if s[0] == want or ix.slug(s[1]) == want]
            if not parts:
                return None
            anchor, heading, text = parts[0]
            body = f"## {heading}\n\n{text}"
            out["section"], out["url"] = heading, self.url(d, anchor)
            out["link"] = self.link(d, anchor)
        out["markdown"] = body
        out["path"] = d["path"]
        out["sections"] = [{"anchor": a, "heading": h} for a, h, _t in ix.sections(d["body"]) if a]
        # Überdeckt (§3): wer antwortet hier, und welche Fassungen gibt es noch.
        out["shadowed_by"] = d["shadowed_by"]
        out["other_versions"] = [f"{s}:{d['id']}" for s in d["shadows"]]
        return out

    def media_of(self, doc):
        """{Ziel im Text: quelle/pfad} der Bilder eines gelesenen Dokuments, die es gibt.
        Für einen Aufrufer der API, der den Text samt Bildern übernimmt (§8.2)."""
        out = {}
        for m in ix.IMAGE.finditer(doc["markdown"]):
            p = ix.image_path(m.group(2), doc["path"])
            if p and self.index.has_image(doc["source"], p):
                out[m.group(2)] = quote(doc["source"]) + "/" + quote(p)
        return out

    def topics(self, prefix="", *, roles, product=None, links=False):
        tree = {}
        for d in self.index.docs(prefix=prefix or ""):
            if product and d["product"] != product:
                continue
            if ix.visible(d, roles):
                tree.setdefault(d["source"], []).append(
                    dict({"id": d["id"], "title": d["title"], "tags": d["tags"],
                          "product": d["product"], "kind": d["kind"]}, **({"link": self.link(d)} if links else {})))
        return tree

    def platform_notice(self, *, admin=False):
        """L9 (0.6.0): sagen, wenn die OAAP-Plattform-Doku fehlt oder nur der
        mitgelieferte Stand antwortet -- vorher stand es nur auf /admin, und
        eine leere Hilfe sah aus wie eine ohne passende Texte. None, wenn
        alles da ist oder die Plattform-Doku bewusst aus ist. `admin`: der
        Satz nennt den Weg (Destination im Portal), sonst nur, wen fragen."""
        if not self.oaap_docs or (self.link_prefix and
                                  self.list.get(ARCHIVE_SOURCE)["reach"] != "public"):
            return None
        st = self.state()
        bound = bool(src.destination_url(self.env))
        last = st.get(ARCHIVE_SOURCE) or {}
        if st.get("answering") == "fetch" or st.get("last_good"):
            return None
        how = (" Im Portal unter Destinationen eine Destination docs-origin (Adresse der "
               "oaap-docs, z. B. https://codeload.github.com/oaap-platform/oaap-docs) anlegen und "
               "dieser Instanz zuordnen (Seite der Instanz, Reiter Netz & Adressen), danach auf "
               "/admin „Jetzt holen“."
               if admin else " Die Verwaltung des Mandanten kann das einrichten.")
        if bound and last and not last.get("ok"):
            first = "Die OAAP-Plattform-Doku konnte noch nicht geholt werden"
            if admin:
                first += f" ({last.get('error') or 'Fehler'})"
            how = (" Die Adresse der Destination docs-origin prüfen, danach auf /admin "
                   "„Jetzt holen“." if admin else " Die Verwaltung des Mandanten ist zu fragen.")
        elif bound:
            return None                       # gebunden, der erste Abruf läuft noch
        else:
            first = "Die OAAP-Plattform-Doku ist nicht angebunden (Destination docs-origin fehlt)"
        if st.get("answering") == "seed":
            first += "; es antwortet nur der mitgelieferte Stand aus dem Paket"
        else:
            first += "; die Hilfe kennt nur die Doku der Apps und eigene Notizen"
        return first + "." + how

    def products(self, *, roles):
        """Die Hilfsprodukte, die diese Person sieht, mit Zahl der Dokumente
        je Typ (RFC-0094 §5). Ein Produkt ohne sichtbares Dokument fehlt."""
        counts = {}
        for d in self.index.docs():
            if ix.visible(d, roles):
                c = counts.setdefault(d["product"], {})
                c[d["kind"]] = c.get(d["kind"], 0) + 1
        out = []
        for p in self.index.products():
            c = counts.get(p.get("product"))
            if not c:
                continue
            out.append(dict(p, documents=sum(c.values()),
                            kinds={k: c[k] for k in ix.KINDS if k in c}))
        return out

    def resources(self, *, roles):
        return [{"uri": f"help://{d['source']}/{d['id']}", "name": d["title"],
                 "mimeType": "text/markdown"}
                for d in self.index.docs() if ix.visible(d, roles)]

    # --- Anfragen (RFC-0078 §15) --------------------------------------------
    def covered_by(self, text, *, roles):
        """Ein vorhandenes Dokument, in dem ein Abschnitt alle Wörter trägt --
        und das die fragende Person sehen darf."""
        return next((i for i in self.index.strict(text)
                     if ix.visible(self.index.get(i) or {"audience": []}, roles)), None)

    def doc_exists(self, doc_id):
        return bool(doc_id) and self.index.get(doc_id) is not None
