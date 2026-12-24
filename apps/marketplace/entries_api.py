"""Die Schnittstelle für Einträge und Urheber (RFC-0077 §16.4): /api/v1/me, /vendors,
/categories, /entries und /reports. Wer was darf, steht in entries.py; hier wird nur gelesen,
geprüft, aufgerufen und geantwortet. Fremdes ist 404, nie 403."""
import json
from urllib.parse import parse_qs, unquote, urlparse

import access
import db
import entries as en
import formats
import images
import multipart
import people
import reports
import secretguard

MAX_JSON = 1024 * 1024


def facets_view(M):
    return [{"id": f["id"], "texts": f["texts_map"], "multi": bool(f["multi"])} for f in M.facets()]


class Api:
    def __init__(self, h, M, B, tools):
        self.h, self.M, self.B, self.t = h, M, B, tools

    # -- Hilfen -----------------------------------------------------------------
    def body(self):
        try:
            doc = json.loads(self.h.body_bytes(MAX_JSON) or b"{}")
        except ValueError:
            raise db.Refused(400, "kein gültiges JSON")
        if not isinstance(doc, dict):
            raise db.Refused(400, "ein JSON-Objekt erwartet")
        self.scan(doc)
        return doc

    def scan(self, value):
        try:
            secretguard.scan_value(value, "Eintrag")
        except secretguard.Leak as e:
            raise self.t["leak"](e)

    def missing(self):
        return self.h.not_found(api=True)

    def upload(self, limit, check):
        """Eine Datei annehmen, prüfen, ablegen -> (sha, size, name, media, felder)."""
        files = {}
        try:
            try:
                fields, files = multipart.parse(
                    self.h.rfile, self.h.headers.get("Content-Type", ""),
                    int(self.h.headers.get("Content-Length") or 0), limit + 64 * 1024, tmpdir=self.B.tmp_dir())
            except multipart.MultipartError as e:
                raise db.Refused(400, str(e))
            up = files.get("file")
            if not up:
                raise db.Refused(400, "Es kam keine Datei an (Formularfeld „file“, multipart/form-data).")
            name, media = check(up, fields)
            sha, size = self.B.put_file(up["path"])
            files.pop("file", None)
            return sha, size, name, media, fields
        finally:
            multipart.cleanup(files)

    @staticmethod
    def check_image(up, _fields=None):
        try:
            mt = images.check(up["path"], up["bytes"])
            images.strip_metadata(up["path"], mt)
        except images.ImageRefused as e:
            raise db.Refused(400, str(e))
        return (up.get("filename") or "bild").replace("\\", "/").rsplit("/", 1)[-1][:120], mt

    def check_entry_image(self, up):
        """Bilder eines Eintrags: dazu SVG, wenn es passiv ist (§17, D22)."""
        with open(up["path"], "rb") as f:
            head = f.read(512).lstrip(b"\xef\xbb\xbf \t\r\n")
            if not head.startswith(b"<"):
                return self.check_image(up)
            f.seek(0)
            data = f.read(formats.MAX_SVG + 1)
        name = (up.get("filename") or "bild.svg").replace("\\", "/").rsplit("/", 1)[-1][:120]
        try:
            text = formats.check_text("x.svg", data)
        except formats.Bad as e:
            raise db.Refused(400, str(e))
        self.scan(text)
        return name, "image/svg+xml"

    def gc(self, shas):
        for sha in shas:
            if self.M.blob_unreferenced(sha) and not self.M.is_logo(sha):
                self.B.delete(sha)

    # -- Ansichten ----------------------------------------------------------------
    def vendor_view(self, v, own):
        o = self.h.origin()
        out = {"id": v["id"], "texts": v["texts_map"], "links": v["links_list"],
               "logo_url": f"{o}/logo/{v['logo']}" if v.get("logo") else None}
        if own:
            out.update(person=bool(v["person"]), may_publish=en.may_publish(self.M, access.ANON, v), may_categorize=bool(v["may_categorize"]),
                       need_image=bool(v["need_image"]), quota_mb=v["quota_mb"],
                       used_mb=round(en.used_bytes(self.M, v["id"]) / 1048576, 1),
                       pending=v["pending_map"] or None)
        return out

    def entry_view(self, a, detail=True):
        st = en.status(self.M, a)
        t = db.resolve(a["draft_doc"]["texts"], self.t["lang"])
        o, aid = self.h.origin(), a["id"]
        out = {"id": aid, "vendor": a["vendor"], "title": t.get("title") or "", "rev": a["draft_rev"], **st,
               "draft_at": self.t["date"](a["draft_at"]), "draft_by": a["draft_by"],
               "public_url": f"{o}/api/public/v1/assets/{aid}" if a["live"] else None}
        if detail:
            out["draft"] = a["draft_doc"]
            out["problems"] = en.problems_of(self.M, a, a["draft_doc"])
            out["hints"] = en.hints(self.M, a["draft_doc"], aid)
            out["open_reports"] = len(reports.find(self.M, "open", aid))
            out["uploads"] = [{"sha256": s, "kind": b["kind"], "name": b["name"], "size": b["size"],
                               "url": f"{o}/api/v1/entries/{aid}/blobs/{s}"}
                              for s, b in en.blobs_of(self.M, aid).items()]
            out["versions"] = [self.version_view(aid, r) for r in self.M.releases(aid)]
        return out

    def version_view(self, aid, r, doc=False):
        case = next((c for c in self.M.reviews(asset_id=aid)
                     if c["kind"] == "entry" and c["version"] == r["version"]), None)
        out = {"version": r["version"], "at": self.t["date"](r["created_at"]), "by": r["created_by"],
               "state": "withdrawn" if r["yanked_at"] else r.get("review") or "approved",
               "notes": r["notes_map"]}
        if r["yanked_at"]:
            out["reason"] = r.get("yank_reason") or ""
        elif case and case.get("summary"):
            out["reason"] = case["summary"]
        if doc:
            out["doc"] = en.full(db._loads(r.get("doc"), {}))
        return out

    # -- Wege -----------------------------------------------------------------------
    def serve(self, p, method, parts):
        """True, wenn dieser Weg hierher gehört und beantwortet ist."""
        head = parts[0] if parts else ""
        fn = {"me": self.me, "vendors": self.vendors, "categories": self.categories,
              "entries": self.entries, "reports": self.reports}.get(head)
        if not fn:
            return False
        self.q = {k: v[0] for k, v in parse_qs(urlparse(self.h.path).query).items()}
        fn(p, "GET" if method == "HEAD" else method, [unquote(x) for x in parts[1:]])
        return True

    def me(self, p, method, rest):
        if rest or method != "GET":
            return self.missing()
        v = en.vendor_of(self.M, p)
        self.h.json(200, {
            "user": p["user"], "operator": access.is_admin(p),
            "vendor": self.vendor_view(v, True) if v else None,
            "id_prefix": v["id"] + "-" if v else None,
            "limits": {"title": db.TEXT_MAX["title"], "summary": db.TEXT_MAX["summary"],
                       "description": db.TEXT_MAX["description"], "caption": en.CAPTION_MAX,
                       "images": en.MAX_IMAGES, "files": en.MAX_FILES, "uploads": en.MAX_BLOBS,
                       "tags": en.MAX_TAGS, "links": en.MAX_LINKS, "image_mb": images.MAX_IMAGE_BYTES >> 20,
                       "file_mb": self.t["max_bytes"] >> 20, "raw_mb": self.t["raw_mb"],
                       "file_types": sorted(self.t["extensions"]()), "html_mb": formats.MAX_HTML >> 20,
                       "html_preview": self.t["preview"](),
                       "image_types": ["jpeg", "png", "svg", "webp"]}})

    def vendors(self, p, method, rest):
        M, admin, mine = self.M, access.is_admin(p), {v["id"] for v in en.vendors_of(self.M, p)}
        if not rest and method == "GET":
            return self.h.json(200, {"vendors": [
                self.vendor_view(v, admin or v["id"] in mine) for v in en.vendors(M)
                if admin or v["id"] in mine or not v["person"]]})
        v = en.vendor(M, rest[0]) if rest else None
        own = bool(v) and (admin or v["id"] in mine)
        if v and len(rest) == 1 and method == "GET" and (own or not v["person"]):
            return self.h.json(200, self.vendor_view(v, own))
        if not own:
            return self.missing()
        direct = en.may_publish(M, p, v)
        if len(rest) == 1 and method == "PUT":
            doc = self.body()
            if "logo" in doc and doc["logo"]:
                raise db.Refused(400, "Das Logo kommt über POST …/logo; hier geht nur \"\" zum Entfernen.")
            had = en.logos(M, v["id"])
            applied = en.save_profile(M, v["id"], doc, p["user"], direct)
            self.gc(had)
        elif rest[1:] == ["logo"] and method == "POST":
            sha, *_ = self.upload(images.MAX_IMAGE_BYTES, self.check_image)
            had = en.logos(M, v["id"])
            try:
                applied = en.save_profile(M, v["id"], {"logo": sha}, p["user"], direct)
            finally:
                self.gc({sha, *had})              # löscht nur, worauf nichts verweist: ein abgelehntes, ein ersetztes
        elif rest[1:] == ["logo"] and method == "GET":        # auch das wartende, für Pflege und Freigabe
            sha = en.profile(v)["logo"]
            return self.image(sha) if sha else self.missing()
        else:
            return self.missing()
        self.h.json(200, dict(self.vendor_view(en.vendor(M, v["id"]), True),
                              applied=applied, note="" if applied else "Wartet auf die Freigabe des Betreibers."))

    def image(self, sha):
        with self.B.open(sha) as f:
            mt = images.media_type(f.read(16)) or "application/octet-stream"
        return self.h.send_image(sha, mt)

    def categories(self, p, method, rest):
        M, v = self.M, en.vendor_of(self.M, p)
        view = lambda c: {"id": c["id"], "facet": c["facet"], "landscape": c["landscape"],      # noqa: E731
                          "texts": c["texts_map"]}
        if not rest and method == "GET":
            return self.h.json(200, {"categories": [view(c) for c in M.categories()], "facets": facets_view(M)})
        if rest or method != "POST":
            return self.missing()
        if not (access.is_admin(p) or (v and v["may_categorize"])):
            raise db.Refused(403, "Kategorien legt der Betreiber an. Bitte eine vorhandene nehmen "
                                  "(GET /api/v1/categories) oder ihn um eine neue bitten.")
        doc = self.body()
        cid = str(doc.get("id") or "").strip().lower()
        if any(c["id"] == cid for c in M.categories()):
            raise db.Refused(409, f"Die Kategorie „{cid}“ gibt es schon.")
        M.set_category(cid, str(doc.get("landscape") or db.DEFAULT_LANDSCAPE),
                       en.clean_texts({}, doc.get("texts") or {}), by=p["user"],
                       facet=str(doc.get("facet") or db.DEFAULT_FACET))
        self.h.json(201, view(next(c for c in M.categories() if c["id"] == cid)))

    def entries(self, p, method, rest):
        M, admin, mine = self.M, access.is_admin(p), en.vendor_of(self.M, p)
        if not (admin or mine):
            raise db.Refused(403, "Dieser Benutzer gehört zu keinem Urheber. Der Betreiber trägt ihn unter "
                                  "Verwaltung → Urheber ein.")
        if not rest:
            if method == "GET":
                return self.list_entries(p)
            if method == "POST":
                doc = self.body()
                aid = str(doc.pop("id", "") or "").strip()
                vid = str(doc.pop("vendor", "") or (mine or {}).get("id") or "")
                if not admin and vid not in {v["id"] for v in en.vendors_of(M, p)}:
                    raise db.Refused(403, f"Sie pflegen nur „{mine['id']}“.")
                people.check_open(M, p, en.vendor(M, vid))
                return self.h.json(201, self.entry_view(en.create(M, aid, vid, doc, p["user"])))
            return self.missing()
        a = en.entry(M, rest[0])
        if not a or not en.may_edit(M, p, a):
            return self.missing()
        aid, tail, user = a["id"], rest[1:], p["user"]
        done = lambda x, code=200: self.h.json(code, self.entry_view(x))      # noqa: E731
        if not tail:
            if method == "GET":
                return done(a)
            if method == "PUT":
                doc = self.body()
                rev = doc.pop("rev", None)
                if rev is not None and (isinstance(rev, bool) or not isinstance(rev, int)):
                    raise db.Refused(400, "rev ist die Zahl aus der letzten Antwort.")
                return done(en.save(M, aid, doc, user, rev))
            if method == "DELETE":
                self.gc(en.delete(M, aid, user))
                return self.h.json(200, {"id": aid, "deleted": True})
        if tail == ["blobs"] and method == "POST":
            return self.add_blob(aid, user)
        if len(tail) == 2 and tail[0] == "blobs":
            b = en.blobs_of(M, aid).get(tail[1])
            if not b:
                return self.missing()
            if method == "GET":
                return (self.h.send_image(tail[1], b["media_type"]) if b["kind"] == "image"
                        else self.h.send_file(tail[1], b["name"], b["media_type"]))
            if method == "DELETE":
                gone = en.drop_blob(M, aid, tail[1], user)
                if gone:
                    self.gc([tail[1]])
                return self.h.json(200, {"sha256": tail[1], "deleted": gone, "draft": en.entry(M, aid)["draft_doc"]})
        if tail == ["publish"] and method == "POST":
            doc = self.body()
            v = en.vendor(M, a["vendor"])
            people.check_open(M, p, v)
            direct = en.may_publish(M, p, v)
            rel, new = en.publish(M, aid, doc.get("version"), doc.get("notes"), user, direct, gate=not admin)
            out = self.entry_view(en.entry(M, aid))
            waits = (rel.get("review") or "approved") == "pending"
            note = "" if not waits else ("Wartet auf die Freigabe des Betreibers." if not direct else
                                         "Wartet auf den Betreiber, weil die Qualitätsprüfung etwas gefunden hat "
                                         "(problems). Beheben und neu veröffentlichen, dann gilt die Fassung sofort.")
            return self.h.json(201 if new else 200, dict(out, created=new, version=rel["version"], note=note))
        if tail == ["withdraw"] and method == "POST":
            doc = self.body()
            gone = en.withdraw(M, aid, doc.get("version"), str(doc.get("reason") or ""), user)
            return self.h.json(200, dict(self.entry_view(en.entry(M, aid)), withdrawn=gone))
        if tail and tail[0] == "versions":
            if len(tail) == 1 and method == "GET":
                return self.h.json(200, {"versions": [self.version_view(aid, r) for r in M.releases(aid)]})
            r = M.release(aid, tail[1]) if len(tail) > 1 else None
            if r and len(tail) == 2 and method == "GET":
                return self.h.json(200, self.version_view(aid, r, doc=True))
            if r and tail[2:] == ["restore"] and method == "POST":
                self.h.body_bytes(MAX_JSON)
                return done(en.restore(M, aid, tail[1], user))
        return self.missing()

    def list_entries(self, p):
        M = self.M
        rows = [en.entry(M, a["id"]) for a in M.assets() if a["type"] == "entry" and en.may_edit(M, p, a)]
        views = [self.entry_view(a, detail=False) for a in rows]
        if self.q.get("state"):
            views = [v for v in views if v["state"] == self.q["state"]
                     or (self.q["state"] == "pending" and v["pending"])]
        lim, off = self.t["paging"](self.q)
        self.h.json(200, {"total": len(views), "limit": lim, "offset": off, "entries": views[off:off + lim]})

    def add_blob(self, aid, user):
        kind = {}

        def check(up, fields):
            role = (fields.get("role") or "image").strip()
            if role not in ("icon", "image", "file"):
                raise db.Refused(400, "role ist icon, image oder file.")
            kind["role"] = role
            raw = fields.get("caption") or fields.get("label") or "{}"
            try:
                kind["caption"] = en._caption(json.loads(raw), "caption")
            except ValueError:
                raise db.Refused(400, "caption ist JSON {sprache: text}.")
            self.scan(kind["caption"])
            if role != "file":
                return self.check_entry_image(up)
            name, media = self.t["check_file"](up)
            kind["info"] = formats.about(name, up["path"])
            return name, media
        sha, size, name, media, _f = self.upload(self.t["max_bytes"], check)
        role = kind["role"]
        try:
            en.add_blob(self.M, aid, sha, "file" if role == "file" else "image", media, size, name, user,
                        kind.get("info"))
            a = en.attach(self.M, aid, sha, role, kind["caption"], user)
        except db.Refused:
            self.gc([sha])
            raise
        self.h.json(201, {"sha256": sha, "size": size, "role": role, "rev": a["draft_rev"], "draft": a["draft_doc"],
                             "hints": en.file_hints(name, kind.get("info") or {})})

    # -- Meldungen (§17, D20) ---------------------------------------------------------
    def report_view(self, r, admin):
        out = {"id": r["id"], "entry": r["asset"], "version": r["version"] or None, "kind": r["kind"],
               "text": r["text"], "at": self.t["date"](r["at"]), "state": r["state"], "answer": r["answer"] or ""}
        if admin:
            out["by"] = r["by"] or None
        return out

    def reports(self, p, method, rest):
        """Der Urheber sieht die Meldungen zu seinen Einträgen, der Betreiber alle."""
        M, admin, mine = self.M, access.is_admin(p), en.vendor_of(self.M, p)      # wer beides ist: die des Urhebers
        if not (admin or mine):
            return self.missing()
        vid = None if admin else mine["id"]
        if not rest and method == "GET":
            state = self.q.get("state") or "open"
            if state != "all" and state not in reports.STATES:
                raise db.Refused(400, f"state ist eines von {', '.join(reports.STATES)} oder all.")
            rows = reports.find(M, None if state == "all" else state, self.q.get("entry"), vid)
            lim, off = self.t["paging"](self.q)
            return self.h.json(200, {"total": len(rows), "limit": lim, "offset": off,
                                     "reports": [self.report_view(r, admin) for r in rows[off:off + lim]]})
        r = reports.get(M, rest[0]) if len(rest) == 1 else None
        if not r or (vid and r["vendor"] != vid):
            return self.missing()
        if method == "POST":
            doc = self.body()
            reports.decide(M, r["id"], str(doc.get("state") or ""), doc.get("answer"), p["user"])
            r = reports.get(M, r["id"])
        elif method != "GET":
            return self.missing()
        return self.h.json(200, self.report_view(r, admin))
