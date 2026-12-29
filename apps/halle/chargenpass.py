"""Seiten zu den Chargen (RFC-0168 §4): Chargenpass, Materialcharge, Liste und Etiketten.

Zwei Sichten: „Öffentlich“ zeigt jedem Angemeldeten Teil, Menge, Herkunft und Verbrauch, „Intern“ dazu Team, Zeiten, Störungen und Kosten.
Intern sehen nur die Personen des Raums und die Leitung. Personennamen stehen in keiner.
"""
import html
import re
from datetime import datetime

import appframe as af
import chargen
import qr
import rueckruf

esc = html.escape
SPIEL = '<p><small>Spielwert: Lieferanten, Mengen, Strom und CO₂ sind erfunden, echt ist nur das Prinzip.</small></p>'


def zeit(ms, ganz=True):
    return datetime.fromtimestamp(ms / 1000, chargen.ZONE).strftime("%d.%m.%Y %H:%M" if ganz else "%H:%M:%S")


def zahl(x, stellen=2):
    return f"{x:,.{stellen}f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",") if stellen else str(x)


def weg(x, intern=False):
    return f'charge?c={x["code"]}' + ("&amp;sicht=intern" if intern else "")


def link(x, intern=False):
    return f'<a href="{weg(x, intern)}">{esc(x["nummer"])}</a>'


def kopf(*k):
    return "".join(f"<th>{esc(x)}</th>" for x in k)


def dauer(ms):
    s = max(0, round(ms / 1000))
    return f"{s} s" if s < 60 else f"{s // 60}:{s % 60:02d} min"


STATUS = {None: ("freigegeben", "ok"), "gesperrt": ("gesperrt", "warn"), "zurueck": ("zurückgerufen", "err")}


def umschalter(x, intern, darf):
    if not darf:
        return "<p><small>Öffentliche Sicht. Mehr sehen die Teams dieses Raums und die Leitung.</small></p>"
    return ('<p role="group" aria-label="Sicht">' + " ".join(f"<b aria-current='true'>{t}</b>" if an else f'<a href="{weg(x, i)}">{t}</a>' for t, i, an in (("Öffentlich", False, not intern), ("Intern", True, intern)))
            + "<br><small>Öffentlich ist, was auch ein Kunde sähe. Intern sehen nur die Teams dieses Raums und die Leitung.</small></p>")


def imzwilling(z, portal=""):
    """portal: nur für die Leitung, andere kommen dort nicht hinein"""
    if z in ("", "abgelehnt"):
        return af.badge("abgelehnt", "err") if z else af.badge("unterwegs", "warn")
    ort = z.rsplit(":", 1)[-1]
    return af.badge("eingetragen", "ok") + (f' <a href="{esc(portal)}/zwilling/object/{ort}">Im Portal ansehen</a>' if re.fullmatch(r"https?://[^\s\"'<>?#]{3,200}", portal) and re.fullmatch(r"[0-9a-f-]{36}", ort) else "")


def passseite(akte, c, intern, darf, adresse, raum, portal=""):
    v, teile = chargen.verbrauch(c), akte.herkunft(c)
    code = f'<div style="flex:none">{qr.svg(qr.encode(adresse), 3)}</div>' if adresse else ""
    b = af.card("Charge", umschalter(c, intern, darf) + '<div style="display:flex;gap:1.5em;flex-wrap:wrap;align-items:center">' + af.facts([
        ("Nummer", f'<b>{esc(c["nummer"])}</b>'), ("Teil", esc(c["teil"])), ("Menge", f'{c["menge"]} Stück'), ("Status", af.badge(*STATUS[c["status"]])), ("Gefertigt", zeit(c["zeit"]))]) + code + "</div>"
                + f'<p><a href="etiketten?c={c["code"]}">Etikett drucken</a></p>')
    b += af.card("Woraus sie besteht", af.table(kopf("Material", "Materialcharge", "Lieferant", "Angekommen", "Davon in dieser Charge"), [
        f'<tr><td>{esc(x["material"])}</td><td>{link(x, intern)}</td><td>{esc(x["lieferant"])}</td><td>{zeit(x["da"])}</td><td>{x["davon"]} Stück</td></tr>' for x in teile])
        + f'<p>Stückliste: Je Stück ein Rohling und {zahl(chargen.LITER)} l Kühlschmierstoff. Ein Klick auf die Materialcharge zeigt, in welchen Chargen sie noch steckt.</p>')
    b += af.card("Verbrauch", af.facts([("Strom", f'{zahl(v["kwh"])} kWh'), ("Eigener Solarstrom", "unbekannt" if v["solar"] is None else f'{round(v["solar"] * 100)} %'), ("Kühlschmierstoff", f'{zahl(v["schmierstoff_l"])} l'),
                                        ("CO₂, geschätzt", f'{zahl(v["co2"])} kg'), ("davon Material", f'{zahl(v["co2_material"])} kg'), ("davon Strom", f'{zahl(v["co2_strom"])} kg')]) + SPIEL)
    if intern:
        r = c.get("ruesten")
        b += af.card("Fertigung", af.facts([("Raum", esc(raum)), ("Auftrag", str(c["auftrag"]) + (" " + af.badge("Eilauftrag", "warn") if c["eilig"] else "")), ("Rückmeldung", f'die {c["lfd"]}., danach {c["ist"]} von {c["soll"]} gemeldet'), ("Team und Maschine", str(c["team"])),
                                            ("Beginn", zeit(c["von"], False)), ("Ende", zeit(c["bis"], False)), ("Zuletzt gerüstet", dauer(r["bis"] - r["von"]) + f' ab {zeit(r["von"], False)}' if r and r["bis"] else "unbekannt"),
                                            ("Störungen", str(c["stoerungen"])), ("Gewartet auf Material oder Platz", dauer(c["wartezeit"] * 1000)), ("Gemeldet", "von einer Regel der Halle" if c["regel"] else "vom Team"), *([("Geführt", rueckruf.NAME[c["fuehrung"]])] if c["fuehrung"] else []), *([("Digitaler Zwilling", imzwilling(c["zwilling"], portal))] if c.get("zwilling") is not None else [])]))
        if e := c.get("euro"):
            b += af.card("Kosten", af.facts([("Fertigen", f'{e["fertigen"]} €'), ("Strom", f'{e["strom"]} €'), ("Ein Rüsten für diesen Auftrag", f'{e["ruesten"]} €')]) + "<p><small>Mehrere Chargen eines Auftrags können sich ein Rüsten teilen. Fahrten stehen nicht hier, sie gehören keiner einzelnen Charge.</small></p>")
    return "Charge " + c["nummer"], b


def losseite(akte, l, intern, darf, einheiten=None):
    """einheiten: in einem Spiel mit Rückruf das, was dieses Team selbst führt (rueckruf.eigene); sonst None, dann steht alles hier"""
    if einheiten is not None:
        return "Materialcharge " + l["nummer"], af.card("Materialcharge", af.facts([("Nummer", f'<b>{esc(l["nummer"])}</b>'), ("Material", esc(l["material"])), ("Lieferant", esc(l["lieferant"])), ("Angekommen", zeit(l["da"]))]) + SPIEL) \
            + af.card("Worin sie bei Ihrem Team steckt", af.table(kopf("Geführt als", "Teil", "Menge"), [f'<tr><td>{esc(x["einheit"])}</td><td>{esc(x["teil"])}</td><td>{x["stueck"]} Stück</td></tr>' for x in einheiten])
                      + "<p>Dieses Spiel läuft mit Rückruf: Jedes Team sieht nur, was es selbst führt.</p>")
    drin = akte.verwendung(l)
    n = sum(x["davon"] for x in drin)
    b = af.card("Materialcharge", umschalter(l, intern, darf) + af.facts([("Nummer", f'<b>{esc(l["nummer"])}</b>'), ("Material", esc(l["material"])), ("Lieferant", esc(l["lieferant"])), ("Angekommen", zeit(l["da"])),
                                                                          ("Geliefert für", f'{l["menge"]} Stück'), ("Davon gemeldet", f"{n} Stück")]) + SPIEL)
    b += af.card("Worin sie steckt", af.table(kopf("Charge", "Teil", "Menge aus diesem Material", *(["Team"] if intern else []), "Gefertigt"), [
        f'<tr><td>{link(x, intern)}</td><td>{esc(x["teil"])}</td><td>{x["davon"]} von {x["menge"]}</td>{"<td>" + str(x["team"]) + "</td>" if intern else ""}<td>{zeit(x["zeit"])}</td></tr>' for x in drin], "Noch in keiner gemeldeten Charge.")
        + "<p>Der Rest liegt noch in den Lagern oder ist gefertigt und nicht gemeldet.</p>")
    return "Materialcharge " + l["nummer"], b


def listenseite(akte, rid, spiel, team, teams, an, blick=None, einheiten=()):
    """spiel: Spielnummer oder None für das neueste. blick: nur, was dieses Team sehen darf, None: alles (die Leitung)"""
    spiele = akte.spiele(rid)
    if not spiele:
        return af.card("Chargen", "<p>" + ("Noch keine. Die nächste Rückmeldung wird die erste Charge." if an else "Dieser Raum schreibt keine Chargen. Die Leitung schaltet sie unter „Spiel“ ein.") + "</p>")
    s = next((x for x in spiele if x["nummer"] == spiel), spiele[0])
    zu = blick is not None and rueckruf.geheim(s)
    l = akte.liste(rid, s["nummer"], team, hoechstens=1000, blick=blick)
    wahl = lambda n, w, a: f'<select name="{n}">' + "".join(f'<option value="{k}"{" selected" if str(k) == str(a) else ""}>{esc(t)}</option>' for k, t in w) + "</select>"
    b = (f'<form method="get" action="chargen"><input type="hidden" name="raum" value="{rid}"><label>Spiel {wahl("spiel", [(x["nummer"], x["nummer"] + ("" if blick is not None and rueckruf.geheim(x) else f", {x['chargen']} Chargen")) for x in spiele], s["nummer"])}</label> '
         f'<label>Team {wahl("team", [(0, "alle"), *((n, str(n)) for n in range(1, teams + 1))], team)}</label> <button type="submit">Anzeigen</button></form>')
    if zu:
        b += "<p>Dieses Spiel läuft mit Rückruf: Ihr Team sieht nur, was es selbst führt.</p>"
        if l_ := [x for x in einheiten if x["wie"] == "auftrag"]:
            b += "<h3>Je Auftrag geführt</h3>" + af.table(kopf("Auftrag", "Teil", "Menge", "Material"), [f'<tr><td>{esc(x["einheit"])}</td><td>{esc(x["teil"])}</td><td>{x["stueck"]}</td><td>{", ".join(link(z) for z in x["material"])}</td></tr>' for x in l_])
        b += "<h3>Je Meldung geführt</h3>"
    ruf = blick is None and s["geheim"]
    b += af.table(kopf("Charge", "Teil", "Menge", "Team", "Gefertigt", *(["Geführt", "Status"] if s["geheim"] else [])), [f'<tr><td>{link(x, True)}</td><td>{esc(x["teil"])}</td><td>{x["menge"]}</td><td>{x["team"]}</td><td>{zeit(x["zeit"])}</td>{f"""<td>{rueckruf.NAME[x["fuehrung"] or "meldung"]}</td><td>{af.badge(*STATUS[x["status"]])}</td>""" if s["geheim"] else ""}</tr>' for x in l], "Keine Charge, die Ihr Team einzeln führt." if zu else "Keine Charge von diesem Team.")
    if z := [x["zwilling"] for x in l if x["zwilling"] is not None]:
        b += f'<p>Im digitalen Zwilling: {sum(x not in ("", "abgelehnt") for x in z)} von {len(z)}' + (f', {z.count("")} unterwegs' if "" in z else "") + (f', {z.count("abgelehnt")} abgelehnt' if "abgelehnt" in z else "") + ".</p>"
    if l:
        b += f'<p><a href="etiketten?raum={rid}&amp;spiel={s["nummer"]}&amp;team={team}">Etiketten drucken</a>, die neuesten {min(len(l), 24)}</p>' if len(l) > 24 else f'<p><a href="etiketten?raum={rid}&amp;spiel={s["nummer"]}&amp;team={team}">Etiketten drucken</a></p>'
    if ruf:
        frage = "Danach sehen alle Teams alle Chargen dieses Spiels, auch die der anderen. Zurück geht es nicht. Aufdecken?"
        b += "<p>Für alle Teams aufgedeckt.</p>" if s["offen"] else (f'<form method="post" action="aufdecken" onsubmit="return confirm(&quot;{frage}&quot;)"><input type="hidden" name="raum" value="{rid}"><input type="hidden" name="reiter" value="chargen"><input type="hidden" name="spiel" value="{s["nummer"]}">'
                                                                     '<button type="submit">Für alle Teams aufdecken</button> Zum Besprechen nach der Runde.</form>')
    return af.card(f"Chargen ({len(l)})", b + f"<p><small>Aufgehoben werden die letzten {chargen.BEHALTEN} Spiele dieses Raums.{'' if an else ' Zurzeit schreibt der Raum keine Chargen.'}</small></p>")


def bogen(liste, adresse):
    """Druckseite für A4, drei Etiketten nebeneinander. adresse: Funktion Charge → Link im Code."""
    e = "".join(f'<div class="e">{qr.svg(qr.encode(adresse(c)), 3)}<div><b>{esc(c["teil"])}</b><span>{c["menge"]} Stück</span><span>{zeit(c["zeit"])}</span><strong>{esc(c["nummer"])}</strong><small>Workshop-Halle, Spielwert</small></div></div>' for c in liste)
    return ('<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Etiketten</title><style>@page{size:A4;margin:8mm}*{box-sizing:border-box}body{font:9pt/1.25 system-ui,sans-serif;margin:0;color:#000;background:#fff}'
            ".kopf{padding:4mm 0}.bogen{display:flex;flex-wrap:wrap;gap:2mm}.e{width:63mm;height:34mm;border:.2mm solid #999;border-radius:2mm;padding:1mm;display:flex;align-items:center;gap:1mm;break-inside:avoid;overflow:hidden}.e svg{width:29mm;height:29mm;flex:none}"
            ".e div{min-width:0}.e span,.e strong,.e small,.e b{display:block}.e strong{font-size:7.5pt;overflow-wrap:anywhere}.e small{font-size:6pt}@media print{.kopf{display:none}}</style></head><body>"
            f'<div class="kopf"><button onclick="print()">Drucken</button> {len(liste)} {"Etikett" if len(liste) == 1 else "Etiketten"}, A4, ohne Skalierung drucken.</div><div class="bogen">{e}</div></body></html>')


# ---- dasselbe als Antwort im Chat
def chargensicht(akte, c, adresse="", intern=True):
    v, r = chargen.verbrauch(c), c.get("ruesten")
    alles = {"charge": c["nummer"], "teil": c["teil"], "menge": c["menge"], "status": STATUS[c["status"]][0], "gefertigt": zeit(c["zeit"]),
            "auftrag": {"nummer": c["auftrag"], "rueckmeldung": c["lfd"], "danach_gemeldet": c["ist"], "soll": c["soll"], "eilauftrag": c["eilig"]},
            "fertigung": {"team": c["team"], "maschine": c["team"], "von": zeit(c["von"], False), "bis": zeit(c["bis"], False), "zuletzt_geruestet": dauer(r["bis"] - r["von"]) if r and r["bis"] else "unbekannt", "stoerungen": c["stoerungen"], "gewartet_sekunden": c["wartezeit"], "gemeldet": "durch eine Regel" if c["regel"] else "vom Team"},
            "material": [{"material": x["material"], "materialcharge": x["nummer"], "lieferant": x["lieferant"], "stueck": x["davon"]} for x in akte.herkunft(c)],
            "verbrauch": {"strom_kwh": v["kwh"], "solaranteil": "unbekannt" if v["solar"] is None else f'{round(v["solar"] * 100)} %', "kuehlschmierstoff_liter": v["schmierstoff_l"], "co2_kg_geschaetzt": v["co2"]},
            **({"kosten_euro": {"fertigen": c["euro"]["fertigen"], "strom": c["euro"]["strom"]}} if c.get("euro") else {}), "hinweis": "Lieferanten, Strom und CO₂ sind erfundene Spielwerte.", **({"chargenpass": adresse} if adresse else {})}
    return alles if intern else {k: v for k, v in alles.items() if k not in ("auftrag", "fertigung", "kosten_euro")}


def lossicht(akte, l, eigenes=0, einheiten=None):
    if einheiten is not None:
        return {"materialcharge": l["nummer"], "material": l["material"], "lieferant": l["lieferant"], "angekommen": zeit(l["da"]), "bei_uns_steckt_es_in": [{"einheit": x["einheit"], "teil": x["teil"], "stueck": x["stueck"]} for x in einheiten],
                "hinweis": "Spiel mit Rückruf: Jedes Team sieht nur, was es selbst führt."}
    drin = akte.verwendung(l)
    return {"materialcharge": l["nummer"], "material": l["material"], "lieferant": l["lieferant"], "angekommen": zeit(l["da"]), "geliefert_fuer_stueck": l["menge"], "davon_in_gemeldeten_chargen_stueck": sum(x["davon"] for x in drin), "steckt_in": len(drin), "teams": sorted({x["team"] for x in drin}),
            "chargen": [{"charge": x["nummer"], "team": x["team"], "teil": x["teil"], "davon_stueck": x["davon"], "menge": x["menge"], **({"eigene": True} if x["team"] == eigenes else {})} for x in drin], "hinweis": "Lieferanten sind erfunden."}
