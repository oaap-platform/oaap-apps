"""Server löschen (CS 1291, mcp-gateway 0.58.2): nicht, solange eine Ablage ihn nutzt.

    python3 apps/mcp-gateway/test_delete_server.py

Gehalten wird, gegen die echte Datenbank und die Einrichtungstür des Gateways:
  * ein Server, über den ein Ablagesystem läuft, bleibt; die Meldung nennt die Ablage,
    auch eine abgeschaltete;
  * danach geht das Löschen, und kein Rest wartet auf einen späteren Server gleichen Namens;
  * die Einrichtung nimmt Ablage und Server in ihrer Reihenfolge zurück; die falsche
    Reihenfolge ist ein conflict und lässt beides stehen.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.update({"MCPGW_DATA_DIR": tempfile.mkdtemp(prefix="mcpgw-del-"), "MCPGW_MASTER_KEY": "x" * 64,
                   "MCPGW_CATALOG_MINUTES": "0"})
sys.path.insert(0, HERE)
import app  # noqa: E402
import books  # noqa: E402
import landscape  # noqa: E402
import workspaces  # noqa: E402

DB = app.DB
fails = passes = 0


def ok(label, cond, detail=""):
    global fails, passes
    fails += not cond
    passes += bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:700]}")


def refused(name):
    try:
        books.delete_server(DB, "t", name)
    except ValueError as exc:
        return str(exc)
    return ""


def tool(desc):
    return {"name": "search", "description": desc, "annotations": {"readOnlyHint": True},
            "inputSchema": {"type": "object", "properties": {}}}


for name in ("a", "b", "w"):
    books.save_server(DB, "t", name, f"http://10.0.0.1/{name}", "none", "green", {})
    books.store_catalog(DB, name, {"tool": [tool("Suche " + name)]})
workspaces.save_system(DB, "t", "wiki", "Wiki", workspaces.KINDS[0], "w")

said = refused("w")
ok("Server mit Ablage: abgelehnt, die Ablage ist genannt", "wiki" in said, said)
ok("Server und Ablage stehen noch", books.server_row(DB, "w") is not None
   and workspaces.system_row(DB, "wiki")["server"] == "w")
if books.server_row(DB, "w") is None:
    books.save_server(DB, "t", "w", "http://10.0.0.1/w", "none", "green", {})
workspaces.save_system(DB, "t", "wiki", "Wiki", workspaces.KINDS[0], "w", active=False)
ok("auch eine abgeschaltete Ablage hält ihn", "wiki" in refused("w"))
if books.server_row(DB, "w"):
    workspaces.delete_system(DB, "t", "wiki")
    ok("ohne Ablage lässt er sich löschen", refused("w") == "" and books.server_row(DB, "w") is None)

# Zielsystem: Zuordnung und Freigaben gehen mit, niemand erbt sie
landscape.save_system(DB, "t", "sys-a", "System A", servers=["a"])
landscape.save_system(DB, "t", "sys-b", "System B", servers=["b"])
books.save_view(DB, "t", "sicht", "read")
books.approve(DB, "t", "sicht", "tool", "a", "search", read_confirmed=True)
landscape.make_multi(DB, "t", "sicht", "sys-a")
landscape.add_system(DB, "t", "sicht", "sys-b")
landscape.approve_for_system(DB, "t", "sicht", "sys-b", "tool", "search")
ok("Server mit Eintrag in einer Sicht: weiter abgelehnt", "sicht" in refused("a"))
ok("der Server des weiteren Systems lässt sich löschen", refused("b") == "")
left = [t for t in ("system_servers", "system_items", "catalog", "store_systems", "personal_credentials")
        if DB.execute(f"SELECT 1 FROM {t} WHERE server='b'").fetchone()]
ok("und hinterlässt nichts, was ein neuer Server gleichen Namens erben könnte", not left, left)

# Einrichtung: wie sie anlegt (Server, dann Ablage) und rückwärts zurücknimmt
def made(kind, sid):
    books.setup_remember(DB, kind, sid, "t", "w", books.setup_digest(
        app.store_digest_part(sid) if kind == "store" else app.setup_observed(kind, sid)))


books.save_server(DB, "setup:t", "neu", "http://10.0.0.1/neu", "none", "yellow", {})
made("server", "neu")
workspaces.save_system(DB, "setup:t", "neu-ablage", "Neu", workspaces.KINDS[0], "neu")
made("store", "neu-ablage")
got = app.setup_remove({"kind": "server", "id": "neu"}, "t")
ok("Einrichtung, Server zuerst: conflict, beides bleibt", got[0] == "conflict" and "neu-ablage" in got[1]
   and books.server_row(DB, "neu") is not None, got)
got = [app.setup_remove({"kind": k, "id": i}, "t")[0] for k, i in (("store", "neu-ablage"), ("server", "neu"))]
ok("Einrichtung rückwärts: beides entfernt", got == ["removed", "removed"], got)

# Neue Adresse, alter Zugang (0.58.3, CS 1302)
def save(address, kind="bearer", **k):
    try:
        books.save_server(DB, "t", "z", address, kind, "green", {}, **k)
    except ValueError as exc:
        return str(exc)
    return ""


cred = lambda: books.server_row(DB, "z")["credential"]                              # noqa: E731
X = {"token_url": "https://idp.de/token", "client_id": "c", "audience": "a"}
ok("angelegt", save("https://api.de/mcp", sealed_credential="S1") == "" and cred() == "S1")
said = save("https://fremd.example/mcp")
ok("anderer Server ohne neue Zugangsdaten: abgelehnt, nichts geändert", "anderen Server" in said
   and books.server_row(DB, "z")["address"] == "https://api.de/mcp", said)
ok("auch auf dem Umweg über „ohne Zugang“", "anderen Server" in save("https://fremd.example/mcp", "none"))
ok("GEGENPROBE: anderer Pfad behält sie", save("https://api.de/mcp2") == "" and cred() == "S1")
ok("Token-Tausch: das Geheimnis ginge an den Anmeldedienst", "anderen Server" in save("https://api.de/mcp2", "exchange", exchange=X))
ok("... mit neuem Geheimnis geht es", save("https://api.de/mcp2", "exchange", exchange=X, sealed_credential="S2") == "")
ok("... die Adresse des Servers ist dann frei, das Geheimnis geht nicht dorthin",
   save("https://neu.de/mcp", "exchange", exchange=X) == "" and cred() == "S2")
ok("... ein anderer Token-Endpunkt nicht", "anderen Server" in save("https://neu.de/mcp", "exchange",
                                                                    exchange=dict(X, token_url="https://fremd.example/t")))
ok("mit „entfernen“ geht jede Adresse", save("https://fremd.example/mcp", "none", drop_credential=True) == "" and not cred())
P = {"send": "bearer", "prefix": "", "hint": "", "link": ""}
ok("Verfahren U angelegt", save("https://wiki.de/mcp", "personal", personal=P) == "")
books.personal_store(DB, "platform", "anna", "z", "ANNA")
said = save("https://fremd.example/mcp", "personal", personal=P)
ok("Verfahren U: fremder Server mit hinterlegten Zugängen abgelehnt", "1 Person" in said
   and books.personal_row(DB, "platform", "anna", "z") is not None, said)
ok("... mit „entfernen“ sind sie weg", save("https://fremd.example/mcp", "personal", personal=P, drop_credential=True) == ""
   and books.personal_row(DB, "platform", "anna", "z") is None)

print("")
print(f"{passes} passed, {fails} failed")
sys.stdout.flush()
os._exit(1 if fails else 0)
