"""Server umbenennen (CS 1289, mcp-gateway 0.58.1): alles, was den Server nennt, zieht mit.

    python3 apps/mcp-gateway/test_rename.py

Gehalten wird, gegen die echte Datenbank des Gateways:
  * ein Ablagesystem und ein Zielsystem zeigen nach dem Umbenennen auf denselben Server;
  * die Freigabe eines abweichenden Eintrags an einem weiteren System bleibt gültig;
  * ein Rest unter dem neuen Namen hält das Umbenennen nicht auf;
  * jede Tabelle mit einer Spalte `server` ist entweder mitgeführt oder hier begründet ausgenommen.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import books  # noqa: E402
import landscape  # noqa: E402
import workspaces  # noqa: E402

fails = passes = 0


def ok(label, cond, detail=""):
    global fails, passes
    fails += not cond
    passes += bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:700]}")


def tool(desc):
    return {"name": "search", "description": desc, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}}}


DB = books.connect(os.path.join(tempfile.mkdtemp(prefix="mcpgw-ren-"), "gateway.db"))
for name, desc in (("a", "Suche"), ("b", "Suche, anderer Text"), ("w", "Wiki")):
    books.save_server(DB, "t", name, f"http://10.0.0.1/{name}", "none", "green", {})
    books.store_catalog(DB, name, {"tool": [tool(desc)]})
landscape.save_system(DB, "t", "sys-a", "System A", servers=["a"])
landscape.save_system(DB, "t", "sys-b", "System B", servers=["b"])
books.save_view(DB, "t", "sicht", "read")
books.approve(DB, "t", "sicht", "tool", "a", "search", read_confirmed=True)
landscape.make_multi(DB, "t", "sicht", "sys-a")
landscape.add_system(DB, "t", "sicht", "sys-b")
landscape.approve_for_system(DB, "t", "sicht", "sys-b", "tool", "search")
workspaces.save_system(DB, "t", "wiki", "Wiki", workspaces.KINDS[0], "w")


def state(sid):
    return landscape.availability(DB, "sicht", books.item_row(DB, "sicht", "tool", "search"), sid)[:2]


ok("vorher: Referenz und Freigabe stehen", (state("sys-a"), state("sys-b")) == (("referenz", "a"), ("freigegeben", "b")),
   (state("sys-a"), state("sys-b")))

books.rename_server(DB, "t", "w", "w2")
ok("das Ablagesystem zeigt auf den neuen Namen", workspaces.system_row(DB, "wiki")["server"] == "w2",
   workspaces.system_row(DB, "wiki")["server"])

hit = books.rename_server(DB, "t", "b", "b2")
ok("das Zielsystem behält seinen Server", landscape.servers_of(DB, "sys-b") == ["b2"], landscape.servers_of(DB, "sys-b"))
ok("die Freigabe am weiteren System bleibt", state("sys-b") == ("freigegeben", "b2"), state("sys-b"))
ok("auch diese Sicht wird als betroffen genannt", hit == ["sicht"], hit)
books.rename_server(DB, "t", "a", "a2")
ok("der Server des Referenzsystems zieht mit", state("sys-a") == ("referenz", "a2")
   and landscape.servers_of(DB, "sys-a") == ["a2"], state("sys-a"))
last = [r["detail"] for r in books.audit(DB) if r["action"] == "server.rename" and r["subject"] == "w"][0]
ok("die Prüfspur nennt das Ablagesystem", "wiki" in last, last)

DB.execute("INSERT OR REPLACE INTO system_servers (server, system) VALUES ('frei', 'sys-a')")   # Rest von früher
DB.commit()
try:
    books.rename_server(DB, "t", "b2", "frei")
    ok("ein Rest unter dem neuen Namen hält nicht auf, das eigene Zielsystem gilt",
       landscape.servers_of(DB, "sys-b") == ["frei"] and landscape.servers_of(DB, "sys-a") == ["a2"])
except Exception as exc:  # noqa: BLE001
    DB.rollback()
    ok("ein Rest unter dem neuen Namen hält nicht auf, das eigene Zielsystem gilt", False, repr(exc))

# Der Wächter: Eine neue Tabelle mit `server` fällt hier auf, statt still vergessen zu werden.
HISTORY = {"usage"}        # Messzeilen behalten den alten Namen (Spec §3.11)
FOLLOW = {"catalog", "items", "personal_credentials", "system_servers", "system_items", "store_systems"}
have = {t for (t,) in DB.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        if "server" in [c[1] for c in DB.execute(f"PRAGMA table_info({t})")]}
ok("jede Tabelle mit einer Spalte server ist bedacht", have - HISTORY - {"views"} == FOLLOW, have)
ok("nirgends bleibt ein alter Name", not [
    (t, r[0]) for t in FOLLOW for r in DB.execute(f"SELECT server FROM {t}") if not books.server_row(DB, r[0])])

print("")
print(f"{passes} passed, {fails} failed")
sys.exit(1 if fails else 0)
