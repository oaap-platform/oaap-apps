"""Die Seite „Im Raum“ einer Persona, für Gastgeber."""
import appframe as af
import room
from views import button, esc, options, u

FACES = {"neutral": "neutral", "default": "Vorgabe", "happy": "froh", "excited": "begeistert", "curious": "neugierig", "thinking": "nachdenklich",
         "confused": "ratlos", "worried": "besorgt", "frustrated": "frustriert", "bored": "gelangweilt", "sad": "traurig", "angry": "ärgerlich",
         "surprised": "überrascht"}
WHO = {"persona": "Persona", "fragt": "fragende Stimme"}


def page(store, p, message="", hears=False):
    d, here = room.settings(store, p), f"/p/{u(p['id'])}/raum"
    names = [r["emotion"] for r in store.rows("SELECT emotion FROM figures WHERE persona=? ORDER BY emotion", p["id"])]
    faces = lambda cur: options([(n, FACES.get(n, n)) for n in names], cur)              # noqa: E731
    tick = lambda k, text: f'<label class="p-tick"><input type="checkbox" name="{k}" value="1"{" checked" if d[k] else ""}>{text}</label>'     # noqa: E731
    line = lambda k, text, hint="": f'<label>{text}<input name="{k}" maxlength="600" value="{esc(d[k])}">{hint}</label>'        # noqa: E731
    rows = []
    for i, r in enumerate(room.confirmed(store, p["id"])):
        n = d["order"].index(r["id"]) + 1 if r["id"] in d["order"] else ""
        rows.append(f'<tr><td><input type="hidden" name="e{i}" value="{esc(r["id"])}"><input class="p-nr" name="n{i}" inputmode="numeric" '
                    f'maxlength="2" value="{n}" aria-label="Reihenfolge"></td><td>{esc(r["question"])}</td><td><select name="m{i}" '
                    f'aria-label="Gesicht">{faces(d["moods"].get(r["id"], "neutral"))}</select></td></tr>')
    have = store.one("SELECT COUNT(*) n, COALESCE(SUM(LENGTH(data)),0) b FROM sounds WHERE persona=?", p["id"])
    gaps = room.missing(store, p)
    voice = " und ".join(f"„{esc(n)}“ ({WHO[w]})" for w, n in d["voices"].items() if n and w in WHO)
    sound = (f"<p>{have['n']} gesprochene Texte, {have['b'] / 1048576:.1f} MB".replace(".", ",") + (f", Stimmen {voice}" if voice else "") + ".</p>"
             if have["n"] else "<p>Noch keine gesprochenen Texte. Die Persona spricht mit der Stimme des Geräts.</p>")
    if have["n"] and gaps:
        sound += ("<details class=\"p-more\"><summary>Ohne Ton: " + (f"{len(gaps)} Texte" if len(gaps) > 1 else "1 Text") + ". Dort spricht die Stimme des Geräts</summary><ul>"
                  + "".join(f"<li>{WHO[w]}: {esc(t)}</li>" for w, t in gaps) + "</ul></details>")
    elif have["n"]:
        sound += "<p>Alles, was gesprochen wird, hat einen Ton.</p>"
    return (af.back(f"/p/{u(p['id'])}") + af.pagehead(f"{p['name']} im Raum") + af.msg(message)
            + '<p class="p-note">Steht die Persona über ein Bodenetikett der App Assets im Raum, spricht sie dort ihre bestätigten Antworten. '
            "Das Etikett muss zu einem Besucher-QR-Code dieser Persona führen.</p>"
            + f'<form class="oaap-form p-form" method="post" action="{here}">'
            + af.card("Vorgaben", '<p class="p-note">So beginnt es. Jeder kann es im Raum für sich ändern.</p>'
                      f'<label>Größe in cm<input name="height" inputmode="numeric" value="{d["height"]}"></label>'
                      f'<label>Text<select name="text">{options([(x, x) for x in room.TEXTS], d["text"])}</select></label>'
                      f'<label>Sprechblase<select name="bubble">{options([("vorn", "vorn"), ("oben", "über dem Kopf")], d["bubble"])}</select></label>'
                      + tick("turns", "dreht sich zur Person") + tick("aloud", "spricht laut")
                      + line("hello", "Begrüßung") + f'<label>Gesicht dabei<select name="hellomood">{faces(d["helloMood"])}</select></label>')
            + af.card("Interview", tick("on", "beginnt mit einem Interview") + '<p class="p-note">Eine zweite Stimme stellt die Fragen mit Nummer, '
                      "der Reihe nach. Danach fragt der Besucher selbst, alle Fragen stehen in einer Liste.</p>"
                      + line("intro", "Einleitung der fragenden Stimme") + line("end", "Schluss der fragenden Stimme")
                      + f'<label>Pause zwischen den Fragen in Sekunden<input name="pause" inputmode="decimal" value="{str(d["pause"]).replace(".", ",")}"></label>'
                      + af.table("<th>Nr.</th><th>Frage</th><th>Gesicht</th>", rows, "Noch keine bestätigte Antwort."))
            + af.card("Mündlich fragen", tick("mic", "Besucher dürfen sprechen") + '<p class="p-note">Erst nach ihrer Zustimmung. Die Aufnahme geht an die App '
                      "Spracherkennung auf diesem Server, wird dort zu Text und gleich gelöscht. Der Besucher sieht den Text und fragt erst dann.</p>"
                      + ("" if hears else '<p class="p-note"><b>Noch nicht eingerichtet:</b> Ein Administrator muss die App Spracherkennung an den Bedarf „sprache“ dieser App binden.</p>'))
            + '<div><button class="primary">Speichern</button></div></form>'
            + af.card("Gesprochene Texte", sound + f'<p class="p-note">Ein Ton gilt nur für genau seinen Wortlaut. Wird eine Antwort geändert, '
                      'spricht dort die Stimme des Geräts, bis eine neue Datei geladen ist.</p><label class="oaap-btn">Datei laden'
                      f'<input type="file" accept="application/json,.json" data-ton="{here}/ton" hidden></label> <span id="ton-text" role="status"></span>'
                      + (button(f"{here}/still", "Alle entfernen", "danger") if have["n"] else "")))
