"""Freigegeben wird der Text, den die Person sah (mcp-gateway 0.65.2, CS 1377).

    python3 apps/mcp-gateway/test_shown_text.py

Gehalten wird:
  * zwischen Anzeige und Klick nachgereichter Text wird nie freigegeben -- beim Freigeben,
    Bestätigen, im Baum und je Zielsystem;
  * ein Tool, das sich nicht mehr als lesend meldet, bleibt nur ausdrücklich „lesen“;
  * eine unlesbare Ansicht lässt den Eintrag unverändert, auch nach dem nächsten commit.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = tempfile.mkdtemp(prefix="mcpgw-shown-")
os.environ["MCPGW_DATA_DIR"] = DATA
os.environ["MCPGW_MASTER_KEY"] = "x" * 64
sys.path.insert(0, HERE)

import app  # noqa: E402
import books  # noqa: E402
import guard  # noqa: E402
import landscape  # noqa: E402

fails = 0
db, LIM = app.DB, guard.clean(dict(guard.DEFAULTS))


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:500]}")


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except ValueError as exc:
        return str(exc)
    return ""


def offer(server, text, read=True, **more):
    books.store_catalog(db, server, {"tool": [dict(
        {"name": "lesen", "description": text, "inputSchema": {"type": "object"},
         "annotations": {"readOnlyHint": read}}, **more)]})
    return books.catalog_row(db, server, "tool", "lesen")["fingerprint"]


def item():
    return dict(books.item_row(db, "s", "tool", "lesen"))


for name in ("a", "b"):
    books.save_server(db, "op", name, f"http://{name}.example/mcp", "none", "yellow", LIM)
books.save_view(db, "op", "s", "execute")
A = offer("a", "A")
B = offer("a", "B")
ok("Freigeben: nachgereichter Text wird abgewiesen",
   "anderen Text" in refused(books.approve, db, "op", "s", "tool", "a", "lesen", None, "read", seen=A)
   and not books.item_row(db, "s", "tool", "lesen"))
key = ("a", "tool", "lesen")
for texts in ({key: A}, {}):
    added, _r, _c, errors = books.set_view_items(db, "op", "s", [key], [key], {key: "read"}, texts)
    ok(f"Baum: {'alter' if texts else 'kein'} Fingerabdruck -> nichts freigegeben", not added and errors, errors)
books.approve(db, "op", "s", "tool", "a", "lesen", "lesen", "read", seen=B)
ok("der gezeigte Text geht", item()["approved_fp"] == B)

C = offer("a", "C")
page = app.view_page("op", {"admin"}, "gw.example", "s")
ok("die Seite schickt den Fingerabdruck mit", f'name="text" value="{C}"' in page)
D = offer("a", "D")
ok("Bestätigen: nachgereichter Text wird abgewiesen",
   "anderen Text" in refused(books.confirm, db, "op", "s", "tool", "lesen", "read", seen=C)
   and item()["approved_fp"] == B)
books.confirm(db, "op", "s", "tool", "lesen", None, seen=D)
ok("der gezeigte geht; lesend bleibt ohne Umstand lesend", item()["approved_fp"] == D)

E = offer("a", "E", read=False)
ok("meldet sich nicht mehr als lesend: ohne Wahl keine Bestätigung",
   "nicht als lesend" in refused(books.confirm, db, "op", "s", "tool", "lesen", None, seen=E)
   and item()["approved_fp"] == D)
page = app.view_page("op", {"admin"}, "gw.example", "s")
ok("die Seite warnt und wählt die strengere Klasse vor",
   "meldet sich jetzt als" in page and page.count("Vorgewählt ist die") == 1)
books.confirm(db, "op", "s", "tool", "lesen", "write", seen=E)
ok("als schreibend geht es", item()["effect"] == "write")
books.confirm(db, "op", "s", "tool", "lesen", "read", seen=E, read_confirmed=True)
ok("ausdrücklich lesend geht auch", item()["effect"] == "read")

F = offer("a", "F", _meta={"ui": {"resourceUri": "ui://fehlt"}})
if books.catalog_row(db, "a", "tool", "lesen")["doc"].find("ui://fehlt") > 0:
    why = refused(books.confirm, db, "op", "s", "tool", "lesen", "read", seen=F, read_confirmed=True)
    db.commit()
    ok("unlesbare Ansicht: der Eintrag bleibt beim alten Text", "ließ sich nicht lesen" in why
       and item()["approved_fp"] == E, (why, item()["approved_fp"]))
else:
    ok("unlesbare Ansicht im Katalog", False, "das Tool verlor seine Ansicht")

print("\n-- je Zielsystem")
G = offer("a", "G")
books.confirm(db, "op", "s", "tool", "lesen", "read", seen=G)
for sid, srv in (("ref", "a"), ("prod", "b")):
    landscape.save_system(db, "op", sid, sid, "other", True, "", {}, "", "", [srv])
landscape.make_multi(db, "op", "s", "ref")
landscape.add_system(db, "op", "s", "prod")
H = offer("b", "H")
W = offer("b", "H", read=False)
ok("nachgereichter Text wird abgewiesen",
   "anderen Text" in refused(landscape.approve_for_system, db, "op", "s", "prod", "tool", "lesen", seen=H))
ok("dort schreibend, hier lesend: keine Freigabe",
   "Klasse des Eintrags" in refused(landscape.approve_for_system, db, "op", "s", "prod", "tool", "lesen", seen=W))
H = offer("b", "H")
page = app.view_page("op", {"admin"}, "gw.example", "s")
ok("die Seite zeigt den abweichenden Text", "Text ansehen" in page and f'name="text" value="{H}"' in page)
landscape.approve_for_system(db, "op", "s", "prod", "tool", "lesen", seen=H)
ok("der gezeigte geht", landscape.availability(db, "s", books.item_row(db, "s", "tool", "lesen"), "prod")[0]
   == "freigegeben")
print("\nrot" if fails else "\nalles grün")
sys.exit(1 if fails else 0)
