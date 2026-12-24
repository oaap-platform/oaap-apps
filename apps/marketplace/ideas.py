"""Ideen im Browser einstellen (RFC-0158 §8.1): „Idee einstellen“ und „Meine Ideen“.

Ein Formular, ein Entwurf (entries.py). Es geht ohne Skript; static/ideas.js bringt nur das
Hineinziehen von Dateien dazu. Lehnt der Marktplatz eine Datei ab, bleibt alles andere als Entwurf
liegen, und die Seite sagt, welche und warum.

    GET  /my/ideas                     eigene Ideen, und wo man als Ansprechpartner steht
    GET  /my/ideas/new, /my/ideas/<id> das Formular
    POST dieselben                     speichern oder veröffentlichen (multipart)
    POST /my/ideas/<id>/<tat>          withdraw, delete, report; contact (state=ok|out)
"""
import html
import re
import unicodedata
from urllib.parse import quote, unquote

import access
import db
import entries
import formats
import multipart
import people
import reports
import talk
import views

esc = views.esc
IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "svg"}
SHOW_ROWS = 2                         # leere Zeilen für Ansprechpartner und Verweise
FIELDS_MAX = 1 << 20

STYLE = """<style>
  .idea{max-width:46rem;margin:0 auto} .idea label.f{display:block;font-weight:600;margin:1rem 0 .25rem}
  .idea label.f+input,.idea label.f+textarea{width:100%} .idea .hint{font-weight:400;color:var(--muted);font-size:.85rem}
  .idea fieldset{border:0;padding:0;margin:.9rem 0 0;min-width:0} .idea legend{font-weight:600;padding:0;margin-bottom:.25rem}
  .idea .pick{display:flex;flex-wrap:wrap;gap:.4rem}
  .idea .pick label{display:inline-flex;gap:.4rem;align-items:center;border:1px solid var(--border);border-radius:1.2rem;padding:.4rem .8rem;cursor:pointer}
  .idea .pick label:has(input:checked){background:var(--chip);color:var(--chip-t);border-color:transparent}
  .idea .drop{border:2px dashed var(--border);border-radius:.6rem;padding:1.1rem;text-align:center}
  .idea .drop.over{border-color:var(--blue-2);background:var(--tile)} .idea .drop ul{text-align:left;margin:.6rem 0 0}
  .idea .rowset{display:grid;grid-template-columns:1.2fr 1fr 1.2fr;gap:.4rem;margin-bottom:.6rem}
  .idea .rowset.ref{grid-template-columns:8rem 1fr 1.2fr} .idea .rowset .wide{grid-column:1/-1}
  @media (max-width:600px){.idea .rowset,.idea .rowset.ref{grid-template-columns:1fr}}
  .idea details{margin-top:1rem;border-top:1px solid var(--border);padding-top:.8rem} .idea summary{cursor:pointer;font-weight:600}
  .idea .people{max-height:14rem;overflow:auto;margin-top:.5rem} .idea .go{display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1.4rem}
  .idea .have{list-style:none;padding:0;margin:.2rem 0 .7rem} .idea .have li{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;padding:.25rem 0}
  .idea .have .n{flex:1;min-width:10rem;overflow-wrap:anywhere}
</style>"""


def _mine(M, p, aid):
    """Der eigene Eintrag, sonst None. Der Betreiber hat für fremde die Verwaltung."""
    a, me = entries.entry(M, aid), people.own(M, p["user"])
    return a if a and me and a["vendor"] == me["id"] else None


# ---------------------------------------------------------------- Formular ---
def _blank(ctx):
    return {"lang": ctx.ul, "title": "", "summary": "", "description": "", "categories": [], "contacts": [],
            "references": [], "who": "signed-in", "people": [], "agreed": False, "rev": ""}


def _values(ctx, a):
    """Der Entwurf, wie ihn das Formular zeigt."""
    doc, vis = a["draft_doc"], access.visibility_of(a)
    lang = ctx.lang if ctx.lang in doc["texts"] or not doc["texts"] else db.resolve(doc["texts"], ctx.lang).get("_lang")
    known, t = people.names(ctx.M), doc["texts"].get(lang) or {}
    return {"lang": lang, "title": t.get("title") or "", "summary": t.get("summary") or "",
            "description": t.get("description") or "", "categories": doc["categories"],
            "contacts": [{"name": people.label(x["user"], known.get(x["user"], x["user"])) if x.get("user") else x["name"],
                          "reach": x.get("reach") or "", "role": x["role"]} for x in doc["contacts"]],
            "references": doc["references"], "who": vis["mode"],
            "people": [x.get("name") for x in vis["principals"] if x.get("kind") == "user"],
            "agreed": any(x.get("agreed") for x in doc["contacts"]), "rev": str(a["draft_rev"])}


def _facets(ctx, chosen):
    M, out = ctx.M, []
    cats = M.categories()
    for f in M.facets():
        vals = [c for c in cats if c["facet"] == f["id"]]
        if not vals:
            continue
        kind = "checkbox" if f["multi"] else "radio"
        name = "cat" if f["multi"] else "cat_" + f["id"]
        opts = "".join(f'<label><input type={kind} name="{esc(name)}" value="{esc(c["id"])}"'
                       f'{" checked" if c["id"] in chosen else ""}>{esc(views.label_of(ctx, c)[0])}</label>' for c in vals)
        if not f["multi"]:
            none = not any(c["id"] in chosen for c in vals)
            opts += f'<label><input type=radio name="{esc(name)}" value=""{" checked" if none else ""}>{ctx.t("id_none")}</label>'
        out.append(f'<fieldset><legend>{esc(views.label_of(ctx, f)[0])}</legend><div class=pick>{opts}</div></fieldset>')
    return "".join(out)


def _files(ctx, a):
    """Was schon da ist: beschriften oder entfernen."""
    if not a:
        return ""
    doc, have = a["draft_doc"], entries.blobs_of(ctx.M, a["id"])
    rows = ""
    for key, lab in (("images", "caption"), ("files", "label")):
        for x in doc[key]:
            sha = x["sha256"]
            text = db.resolve({k: {"title": v} for k, v in x[lab].items()}, ctx.lang).get("title") or ""
            rows += (f'<li><span class=n>{esc(have[sha]["name"])} <span class="muted small">{max(1, round(have[sha]["size"] / 1024))} KB</span></span>'
                     f'<input type=text name="label_{sha}" value="{esc(text)}" maxlength={entries.CAPTION_MAX} '
                     f'placeholder="{ctx.t("id_label")}" aria-label="{ctx.t("id_label")}: {esc(have[sha]["name"])}">'
                     f'<label class=small><input type=checkbox name=drop value={sha}> {ctx.t("id_remove")}</label></li>')
    return f"<ul class=have>{rows}</ul>" if rows else ""


def _who(ctx, v):
    M, me = ctx.M, ctx.p["user"]
    opt = lambda k, key: (f'<label><input type=radio name=who value="{k}"{" checked" if v["who"] == k else ""}>'      # noqa: E731
                          f'{ctx.t(key)}</label>')
    known = people.names(M)
    known.update({u: u for u in v["people"] if u not in known})
    boxes = "".join(f'<label><input type=checkbox name=people value="{esc(u)}"{" checked" if u in v["people"] else ""}>'
                    f'{esc(people.label(u, n))}</label>' for u, n in known.items() if u != me)
    return (f'<fieldset><legend>{ctx.t("id_who")}</legend><div class=pick>'
            f'{opt("anyone", "id_who_public") if v["who"] == "anyone" else ""}{opt("signed-in", "id_who_all")}'
            f'{opt("principals", "id_who_some")}</div><div class=people data-people><p class=hint>{ctx.t("id_who_hint")}</p>'
            f'<div class=pick>{boxes or "<span class=muted>" + ctx.t("id_nobody") + "</span>"}</div></div></fieldset>')


def _contact_rows(ctx, v):
    rows = v["contacts"] + [{}] * max(SHOW_ROWS, 1 - len(v["contacts"]))
    cell = lambda k, i, x, ph: (f'<input type=text name="c_{k}_{i}" value="{esc(x.get(k) or "")}" maxlength={people.LIMITS[k]} '     # noqa: E731
                                f'placeholder="{ctx.t(ph)}" aria-label="{ctx.t(ph)}"{" list=known" if k == "name" else ""}>')
    known = "".join(f'<option value="{esc(people.label(u, n))}">' for u, n in people.names(ctx.M).items())
    return (f'<datalist id=known>{known}</datalist><p class=hint>{ctx.t("id_contacts_hint")}</p>'
            + "".join(f'<div class=rowset>{cell("name", i, x, "id_c_name")}{cell("role", i, x, "id_c_role")}'
                      f'{cell("reach", i, x, "id_c_reach")}</div>' for i, x in enumerate(rows[:people.MAX_CONTACTS]))
            + f'<label class=small><input type=checkbox name=agreed value=1{" checked" if v["agreed"] else ""}> '
              f'{ctx.t("id_agreed")}</label>')


def _ref_rows(ctx, v):
    rows = v["references"] + [{}] * SHOW_ROWS
    out = f'<p class=hint>{ctx.t("id_refs_hint")}</p>'
    for i, x in enumerate(rows[:people.MAX_REFS]):
        opts = "".join(f'<option value={k}{" selected" if x.get("kind") == k else ""}>{ctx.t("ref_" + k)}</option>'
                       for k in people.REF_KINDS)
        cell = lambda k, ph, cls="": (f'<input type=text name="r_{k}_{i}" value="{esc(x.get(k) or "")}" '      # noqa: E731
                                      f'maxlength={people.LIMITS[k]} placeholder="{ctx.t(ph)}" aria-label="{ctx.t(ph)}"{cls}>')
        out += (f'<div class="rowset ref"><select name="r_kind_{i}" aria-label="{ctx.t("id_r_kind")}">{opts}</select>'
                f'{cell("name", "id_r_name")}{cell("url", "id_r_url")}{cell("note", "id_r_note", " class=wide")}</div>')
    return out


def render_form(ctx, v, a=None, msg="", ok=False, max_mb=256, types=()):
    """Titel, Satz, Dateien, Merkmale, wer es sieht -- der Rest ist zugeklappt."""
    here = "/my/ideas/" + (quote(a["id"]) if a else "new")
    st = entries.status(ctx.M, a) if a else {}
    note = f'<div class=card role=status><p class="{"ok" if ok else "err"}" style="margin:0">{esc(msg)}</p></div>' if msg else ""
    if st.get("last_decision") and st["last_decision"]["result"] == "rejected" and not st["pending"]:
        note += (f'<div class=card><p class=err style="margin:0">{ctx.t("id_rejected")} '
                 f'{esc(st["last_decision"]["reason"])}</p></div>')
    if a:
        hints = [h for n, _e, _s, _l, info in entries.files_of(ctx.M, a["id"], a["draft_doc"]) for h in entries.file_hints(n, info)]
        exts = {f[1] for f in entries.files_of(ctx.M, a["id"], a["draft_doc"])}
        hints += [ctx.t("id_need_pdf")] if "pptx" in exts and "pdf" not in exts else []
        hints += [ctx.t("id_need_pic")] if a["draft_doc"]["files"] and not a["draft_doc"]["images"] else []
        note += ("<div class=card><ul class=small style=margin:0>" + "".join(f"<li>{esc(h)}.</li>" for h in hints) + "</ul></div>"
                 if hints else "")
    openc = " open" if v["contacts"] or v["agreed"] else ""
    accept = ",".join("." + x for x in sorted(types))
    form = (
        f'<form method=post action="{here}" enctype="multipart/form-data" data-idea data-max="{max_mb}" '
        f'data-toobig="{ctx.t("id_too_big", mb=max_mb)}" data-sending="{ctx.t("id_sending")}">'
        f'<input type=hidden name=rev value="{esc(v["rev"])}"><input type=hidden name=lang value="{esc(v["lang"])}">'
        f'<label class=f for=i-title>{ctx.t("id_title")}</label><input id=i-title type=text name=title required '
        f'maxlength={db.TEXT_MAX["title"]} value="{esc(v["title"])}">'
        f'<label class=f for=i-summary>{ctx.t("id_summary")} <span class=hint>{ctx.t("id_summary_hint")}</span></label>'
        f'<input id=i-summary type=text name=summary required maxlength={db.TEXT_MAX["summary"]} value="{esc(v["summary"])}">'
        f'<label class=f for=i-files>{ctx.t("id_files")}</label>{_files(ctx, a)}'
        f'<div class=drop data-drop><input id=i-files type=file name=files multiple accept="{esc(accept)}">'
        f'<p class=hint style="margin:.5rem 0 0">{ctx.t("id_files_hint", mb=max_mb)}</p><ul data-list hidden></ul></div>'
        f'{_facets(ctx, v["categories"])}{_who(ctx, v)}'
        f'<details{" open" if v["description"] else ""}><summary>{ctx.t("description")}</summary>'
        f'<p class=hint>{ctx.t("id_desc_hint")}</p><textarea name=description maxlength={db.TEXT_MAX["description"]} '
        f'aria-label="{ctx.t("description")}">\n{esc(v["description"])}</textarea></details>'
        f'<details{openc}><summary>{ctx.t("contacts")}</summary>{_contact_rows(ctx, v)}</details>'
        f'<details{" open" if v["references"] else ""}><summary>{ctx.t("references")}</summary>{_ref_rows(ctx, v)}</details>'
        f'<div class=go><button name=do value=publish>{ctx.t("id_submit" if people.mode(ctx.M) == "review" else "id_publish")}</button>'
        f'<button class=quiet name=do value=save>{ctx.t("id_save")}</button></div></form>')
    title = ctx.t("id_edit" if a else "id_new")
    tail = ""
    if a and (st["live"] or st["pending"]):
        tail = (f'<details class=card><summary>{ctx.t("id_withdraw")}</summary><p class=small>{ctx.t("id_withdraw_hint")}</p>'
                f'<form method=post action="{here}/withdraw"><button class=danger>{ctx.t("id_withdraw")}</button></form></details>')
    elif a and not ctx.M.releases(a["id"]):
        tail = (f'<details class=card><summary>{ctx.t("id_delete")}</summary>'
                f'<form method=post action="{here}/delete"><p><button class=danger>{ctx.t("id_delete")}</button></p></form></details>')
    return views.page(ctx, title, (
        f'{STYLE}<div class=idea><p><a href="/my/ideas">← {ctx.t("my_ideas")}</a></p>{note}'
        f'<section class=card><h1>{title}</h1>{form}</section>{tail}</div><script src=/static/ideas.js defer></script>'))


# ------------------------------------------------------------ Meine Ideen ---
def render_list(ctx, msg="", ok=True):
    M, p, me = ctx.M, ctx.p, people.own(ctx.M, ctx.p["user"])
    note = f'<div class=card role=status><p class="{"ok" if ok else "err"}" style="margin:0">{esc(msg)}</p></div>' if msg else ""
    rows = ""
    for a in [entries.entry(M, x["id"]) for x in M.assets() if me and x.get("vendor") == me["id"] and x["type"] == "entry"]:
        st, aid = entries.status(M, a), quote(a["id"])
        title = db.resolve(a["draft_doc"]["texts"], ctx.lang).get("title") or a["id"]
        said = [ctx.t("st_" + st["state"])]
        if st["live"] and st["pending"]:
            said.append(ctx.t("st_pending"))
        elif st["changed"] and st["state"] == "live":
            said.append(ctx.t("st_changed"))
        links = f'<a class="btn quiet" href="/my/ideas/{aid}">{ctx.t("id_edit")}</a>'
        if st["live"]:
            links = f'<a class="btn quiet" href="/my/assets/{aid}">{ctx.t("id_view")}</a> ' + links
        told = "".join(
            f'<form method=post action="/my/ideas/{aid}/report"><p class=small><strong>{ctx.t("id_reported")}</strong> '
            f'{esc(r["text"])} <input type=hidden name=id value={r["id"]}><button class=quiet>{ctx.t("id_report_done")}</button></p></form>'
            for r in reports.find(M, "open", a["id"]))
        rows += (f'<tr><td><strong>{esc(title)}</strong>{told}</td><td>{" · ".join(said)}</td><td>{links}</td></tr>')
    named = ""
    for aid, state in people.mentions(M, p["user"]):
        a = M.asset(aid)
        seen = access.can_see(p, a, M.entitlements(aid))
        title = (f'<a href="/my/assets/{quote(aid)}">{esc(views.tx(ctx, a)["title"])}</a>' if seen else ctx.t("id_hidden"))
        acts = {"new": ("ok", "out"), "ok": ("out",), "out": ("ok",)}[state]
        named += (f'<tr><td>{title}</td><td>{ctx.t("ct_" + state)}</td><td><form method=post '
                  f'action="/my/ideas/{quote(aid)}/contact">' + " ".join(
                      f'<button class=quiet name=state value={x}>{ctx.t("ct_back" if state == "out" else "ct_do_" + x)}</button>'
                      for x in acts) + "</form></td></tr>")
    fresh = "".join(f'<tr><td><a href="/my/assets/{quote(a["id"])}#talk">{esc(views.tx(ctx, a)["title"])}</a></td>'
                    f'<td>{ctx.t("tk_new_n", n=n)}</td></tr>' for a, n in talk.news(M, p))
    add = f'<a class=btn href="/my/ideas/new">{ctx.t("id_new")}</a>' if people.mode(M) != "off" else ""
    return views.page(ctx, ctx.t("my_ideas"), (
        note + f'<div class=section-title><h1>{ctx.t("my_ideas")}</h1>{add}</div>'
        + (f'<section class=card><h2>{ctx.t("tk_news")}</h2><table>{fresh}</table></section>' if fresh else "")
        + (f'<section class=card style="overflow-x:auto"><h2>{ctx.t("ct_named")}</h2><p class=small>{ctx.t("ct_hint")}</p>'
           f'<table>{named}</table></section>' if named else "")
        + f'<section class=card style="overflow-x:auto">{"<table>" + rows + "</table>" if rows else "<p class=muted>" + ctx.t("id_empty") + "</p>"}</section>'))


# ------------------------------------------------------------------ Seiten ---
def _slug(title):
    t = unicodedata.normalize("NFKD", title.lower().replace("ß", "ss").translate(
        str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"}))).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40].strip("-") or "idee"


def get(h, M, p, path, query, one, limits):
    """h = der Handler, query für den Umschalter der Sprache. -> beantwortet"""
    ctx = h.ctx(p, "/my", path, query)
    if p["anon"]:
        return h.not_found()
    add, mine, _n = people.visible(M, p)
    key = unquote(path[len("/my/ideas"):]).strip("/")
    msg, ok = one("m")[:600], not one("err")
    if not key:
        return h.send(200, render_list(ctx, msg, ok)) if mine else h.not_found()
    if key == "new":
        return h.send(200, render_form(ctx, _blank(ctx), **limits)) if add else h.not_found()
    a = _mine(M, p, key)
    return h.send(200, render_form(ctx, _values(ctx, a), a, msg, ok, **limits)) if a else h.not_found()


def _read(h, B, max_bytes):
    try:
        length = int(h.headers.get("Content-Length") or 0)
        return multipart.parse(h.rfile, h.headers.get("Content-Type", ""), length, max_bytes + FIELDS_MAX,
                               tmpdir=B.tmp_dir(), repeat=True)
    except (multipart.MultipartError, ValueError) as e:
        raise db.Refused(400, str(e))


def _typed(M, f):
    """Was im Formular stand: (zum Wiederzeigen, der Patch für den Entwurf)."""
    one = lambda k: (f.get(k) or [""])[0].strip()              # noqa: E731
    cats = [x for k, v in f.items() if k == "cat" or k.startswith("cat_") for x in v if x]
    lang = one("lang") if db.LANG_RE.match(one("lang")) else "en"
    contacts, agreed = [], bool(one("agreed"))
    refs = []
    for i in range(people.MAX_CONTACTS + SHOW_ROWS):
        x = {k: one(f"c_{k}_{i}") for k in ("name", "role", "reach")}
        if any(x.values()):
            contacts.append(x)
    for i in range(people.MAX_REFS + SHOW_ROWS):
        x = {k: one(f"r_{k}_{i}") for k in ("name", "url", "note")}
        if any(x.values()):
            refs.append(dict(x, kind=one(f"r_kind_{i}") or "other"))
    v = {"lang": lang, "title": one("title"), "summary": one("summary"), "description": one("description").replace("\r\n", "\n"),
         "categories": cats, "contacts": contacts, "references": refs, "agreed": agreed, "rev": one("rev"),
         "who": one("who") if one("who") in ("anyone", "signed-in", "principals") else "signed-in",
         "people": [x for x in f.get("people") or [] if x]}
    patch = {"texts": {lang: {k: v[k] for k in db.TEXT_FIELDS}}, "categories": cats, "references": refs, "contacts": []}
    for x in contacts:
        user = people.match(M, x["name"])
        patch["contacts"].append({"user": user, "role": x["role"]} if user else dict(x, agreed=agreed))
    return v, patch


def _named(ctx, contacts):
    """Ein bloßer Anzeigename ist niemand Bestimmtes: nachfragen, statt still jemanden zu nehmen."""
    for x in contacts:
        like = [] if x.get("user") or x.get("reach") else people.meant(ctx.M, x["name"])
        if like:
            raise db.Refused(400, html.unescape(ctx.t("id_c_which", n=x["name"], who=", ".join(like))))


def _visibility(ctx, a, v, contacts):
    """Wer es sehen soll, geprüft und noch nicht gesetzt. „Nur diese“ schließt die Person selbst und die
    Ansprechpartner des Mandanten ein."""
    M, p = ctx.M, ctx.p
    cur = access.visibility_of(a or {"visibility": '{"mode": "signed-in"}'})
    if v["who"] == "anyone" and cur["mode"] != "anyone":
        raise db.Refused(403, "Ohne Anmeldung sichtbar macht nur der Betreiber eine Idee.")
    old = {x.get("name") for x in cur["principals"] if x.get("kind") == "user"}
    known = people.names(M)
    if any(u not in known and u not in old for u in v["people"]):
        raise db.Refused(400, "Diese Person kennt der Marktplatz nicht.")
    who = [] if v["who"] != "principals" else (
        [x for x in cur["principals"] if x.get("kind") == "group"]
        + [{"kind": "user", "name": u} for u in dict.fromkeys(
            [p["user"], *v["people"], *(x["user"] for x in contacts if x.get("user"))])])
    new = {"mode": v["who"], "principals": who}
    if a and not access.is_admin(p):
        # die Person selbst zählt nicht: Sie kennt ihre Idee
        more = dict(new, principals=[x for x in who if x != {"kind": "user", "name": p["user"]}])
        limit, st = access.limit_of(a), entries.status(M, a)
        if limit and access.widens(more, limit):
            raise db.Refused(403, html.unescape(ctx.t("id_who_limit")))
        if people.mode(M) == "review" and (st["live"] or st["pending"]) and access.widens(more, cur):
            raise db.Refused(403, html.unescape(ctx.t("id_who_review")))
    return None if entries.same(new, cur) else new


def _take(api, M, B, aid, user, up, check_file, gc):
    """Eine Datei in den Entwurf: Bilder an die Bilder, alles andere an die Dateien."""
    if not up["bytes"]:
        raise db.Refused(400, "Die Datei ist leer.")
    info = None
    if formats.ext(up["filename"]) in IMAGE_EXT:
        kind, (name, media) = "image", api.check_entry_image(up)
    else:
        kind, (name, media) = "file", check_file(up)
        info = formats.about(name, up["path"])
    had = entries.blobs_of(M, aid)
    sha, size = B.put_file(up["path"])
    try:
        entries.add_blob(M, aid, sha, kind, media, size, name, user, info)
        entries.attach(M, aid, sha, kind, {}, user)
    except db.Refused:
        if sha not in had and sha in entries.blobs_of(M, aid):
            entries.drop_blob(M, aid, sha, user)
        gc([sha])
        raise


def save(h, M, B, p, key, tools, limits):
    """Das Formular annehmen: speichern, und wenn alles stimmt, veröffentlichen."""
    ctx, api = h.ctx(p, "/my", "/my/ideas/" + quote(key), ""), h.entries_api()
    a, files, v = None, {}, _blank(ctx)
    if key != "new":
        a = _mine(M, p, key)
        if not a:
            return h.not_found()
    try:
        try:
            fields, files = _read(h, B, tools["max_bytes"])
            v, patch = _typed(M, fields)
            people.check_open(M, p, people.own(M, p["user"]) or {"person": p["user"]})
            api.scan(dict(patch, labels={k: x for k, x in fields.items() if k.startswith("label_")}))
            if not v["title"] or not v["summary"]:
                raise db.Refused(400, ctx.t("id_need"))
            _named(ctx, patch["contacts"])
            with M.lock:
                a = a and _mine(M, p, key)            # in der Sperre: Der Betreiber kann gerade etwas festlegen
                if key != "new" and not a:
                    return h.not_found()
                vis = _visibility(ctx, a, v, patch["contacts"])
                if a:
                    a = entries.save(M, a["id"], patch, p["user"], int(v["rev"]) if v["rev"].isdigit() else -1)
                else:
                    vid = people.ensure(M, p)["id"]
                    base = aid = f"{vid}-{_slug(v['title'])}"
                    n = 1
                    while M.asset(aid):
                        n += 1
                        aid = f"{base}-{n}"
                    a = entries.create(M, aid, vid, patch, p["user"])
                if vis:
                    M.update_asset(a["id"], {"visibility": vis}, p["user"])
        except db.Refused as e:
            # nichts oder nur ein Teil ist gespeichert: das Getippte bleibt stehen
            again = " " + ctx.t("id_again") if any(u["filename"] for u in files.get("files") or []) else ""
            if a:
                v["rev"] = str(entries.entry(M, a["id"])["draft_rev"]) if e.status != 409 else v["rev"]
            return h.send(e.status, render_form(ctx, v, a, str(e) + again, **limits))
        aid, bad = a["id"], []
        for sha in fields.get("drop") or []:
            if sha in entries.blobs_of(M, aid) and entries.drop_blob(M, aid, sha, p["user"]):
                api.gc([sha])
        _labels(M, aid, fields, v["lang"], p["user"], bad)
        for up in [u for u in files.get("files") or [] if u["filename"]]:
            try:
                _take(api, M, B, aid, p["user"], up, tools["check_file"], api.gc)
            except db.Refused as e:
                bad.append(f"„{up['filename'][:80]}“: {e}")
    finally:
        multipart.cleanup(files)
    if bad:
        return h.send(303, "", extra={"Location": f"/my/ideas/{quote(aid)}?err=1&m=" + quote(
            (ctx.t("id_partly") + " " + " ".join(bad))[:600])})
    if (fields.get("do") or [""])[0] != "publish":
        return h.redirect(f"/my/ideas/{quote(aid)}", ctx.t("id_saved"))
    rel, new = entries.publish(M, aid, None, {}, p["user"], entries.may_publish(M, p, entries.vendor(M, a["vendor"])))
    if not db.counts(rel):
        return h.redirect("/my/ideas", ctx.t("id_waits"))
    return h.redirect(f"/my/assets/{quote(aid)}", ctx.t("id_live" if new else "id_same"))


def _labels(M, aid, fields, lang, user, bad):
    doc = entries.entry(M, aid)["draft_doc"]
    patch = {}
    for key, lab in (("images", "caption"), ("files", "label")):
        items = []
        for x in doc[key]:
            got = fields.get("label_" + x["sha256"])
            if got is not None:
                text = " ".join(got[0].split())
                shown = db.resolve({k: {"title": t} for k, t in x[lab].items()}, lang).get("title") or ""
                if text != shown:                    # eine andere Sprache bleibt, wie sie war
                    x = dict(x, **{lab: dict(x[lab], **{lang: text})})
            items.append(x)
        if items != doc[key]:
            patch[key] = items
    try:
        entries.save(M, aid, patch, user)
    except db.Refused as e:
        bad.append(str(e))


def act(h, M, p, key, what):
    """Die Knöpfe außerhalb des Formulars."""
    ctx, form = h.ctx(p, "/my", "/my/ideas", ""), h.form()
    if what == "contact":
        if key not in {aid for aid, _s in people.mentions(M, p["user"])}:
            return h.not_found()
        people.answer(M, key, p["user"], form.get("state", ""))
        return h.redirect("/my/ideas", ctx.t("ct_done_" + form["state"]))
    a = _mine(M, p, key)
    if not a:
        return h.not_found()
    if what == "withdraw":
        entries.withdraw(M, key, None, ctx.t("id_withdraw_reason"), p["user"])
        return h.redirect("/my/ideas", ctx.t("id_withdrawn"))
    if what == "delete":
        h.entries_api().gc(entries.delete(M, key, p["user"]))
        return h.redirect("/my/ideas", ctx.t("id_deleted"))
    if what == "report":
        r = reports.get(M, form.get("id", ""))
        if not r or r["asset"] != key:
            return h.not_found()
        reports.decide(M, r["id"], "resolved", "", p["user"])
        return h.redirect("/my/ideas", ctx.t("id_report_thanks"))
    return h.not_found()


def post(h, M, B, p, path, tools, limits):
    key, _, what = unquote(path[len("/my/ideas/"):]).strip("/").partition("/")
    if not what:
        return save(h, M, B, p, key, tools, limits)
    try:
        return act(h, M, p, key, what)
    except db.Refused as e:
        return h.send(303, "", extra={"Location": "/my/ideas?err=1&m=" + quote(str(e))})
