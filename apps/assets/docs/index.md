# Assets

Ein **Asset** ist ein Ding, an dem ein QR-Code hängen soll: eine Maschine, eine Persona, ein Raum, ein Exponat.
Die App druckt die Etiketten und weiß, was sich beim Scannen öffnet. Auf dem Etikett steht nur eine Adresse mit
zufälliger Kennung. Ziel, Titel und Typenschild können Sie deshalb ändern, **ohne neu zu drucken**.

## Scannen

Kamera des Telefons auf den Code halten und die Adresse antippen. Beim ersten Mal kommt die Anmeldung.

- Hat das Asset **ein Ziel**, öffnet es sich sofort.
- Bei **mehreren** erscheint eine Seite mit Bild, Typenschild und einem Knopf je Ziel.
- Ein **Bodenetikett** zeigt immer eine Seite, denn dort gibt es **Im Raum ansehen**.
- „Dieses Etikett gilt nicht, oder nicht mehr“: Es wurde zurückgezogen, oder das Asset ist abgeschaltet.

## Im Raum ansehen

Das geht mit einem **Bodenetikett** und mit **Chrome auf einem Android-Gerät**. Andere Browser, auch Firefox,
sagen das und zeigen die Ziele. Auf Android steht dort **In Chrome öffnen**; klappt das nicht, hilft **Adresse kopieren**.

1. Das Blatt flach auf den Boden legen und seinen Code mit der Kamera öffnen.
2. **Im Raum ansehen** antippen und die Kamera erlauben.
3. Die Kamera auf das Blatt halten. Nach kurzer Zeit steht das Asset auf dem Code. Man kann darum herumgehen.

Eine **Maschine** erscheint als einfache Form, alles andere mit seinem **Bild** als Aufsteller, der sich zur Person dreht. Ohne Bild
steht dort nur das Schild mit Titel und Typenschild. Der Regler unten ändert die **Größe**, der Knopf **Schild** setzt es nach oben,
nach vorn oder blendet es aus. Die Ziele stehen als Knöpfe daneben, **Beenden** führt zurück.

### Eine Persona im Raum treffen

Führt das Ziel zu einer Figur aus der App **Personas**, heißt der Knopf **Im Raum treffen**, und sie spricht:

- Ist ein **Interview** eingerichtet, beginnt es von selbst: Eine zweite Stimme fragt, die Persona antwortet. **Nächste Frage**, **Nochmal**
  und **Pause** steuern es.
- **Fragen** (im Interview: **Selbst fragen**) öffnet die Liste. Eine Frage antippen, die Antwort steht in der Sprechblase und wird gesprochen.
- **Einstellungen**: Größe, Textgröße, Platz der Blase, ob die Figur sich mitdreht, Ton und Stimme. **Wie vorgegeben** stellt alles zurück.
- Ganz unten in der Liste führt ein Knopf zur Web-App. Er verlässt den Raum. Dort kann man auch eigene Fragen eintippen.

Welche Frage gestellt wird, zählt die App Personas ohne Namen. Was sie sagt und wie das Interview läuft, stellt ein Gastgeber in **Personas**
unter **Im Raum** ein.

### Mündlich fragen

Das gibt es, wenn der Gastgeber es für diese Persona eingeschaltet hat.

1. Auf der Seite **Sprechen erlauben** antippen und die Frage des Browsers nach dem Mikrofon bestätigen. Am besten vor dem Raum, denn dort
   zeigt nicht jedes Gerät diese Frage.
2. Im Raum **Sprechen** gedrückt halten, reden, loslassen. Oder antippen und zum Beenden noch einmal antippen. Höchstens 15 Sekunden.
3. Der erkannte Text erscheint. **Fragen** stellt ihn, **Nochmal** und **Abbrechen** verwerfen ihn. Unter **Meinst du** steht eine ähnliche Frage,
   zu der es schon eine Antwort gibt.

Die Aufnahme geht an den eigenen Server, wird dort zu Text und gleich gelöscht. Unter **Einstellungen** nimmt **Sprechen: erlaubt** die Zustimmung
zurück. Sie gilt nur, bis die Seite neu geladen wird.

### Maschinen

Führt eines der Ziele zu einem Ort im Chat und hat der Assistent dort eine Tafel, zeigt die Karte über der Maschine **aktuelle Werte**: groß und
farbig den Zustand, einen Balken für „12 von 40“, darunter Auftrag, Material und was die Tafel sonst nennt. Es sind dieselben Werte wie unter
**QR-Code erkennen** im Chat. Jeder sieht nur, was er dort auch sehen darf. Die KI wird dafür nicht gefragt.

An der Maschine leuchtet die passende Lampe: **grün** für Produktion, **gelb** für Rüsten und Warten, **rot** für Störung. Bei allen anderen
Zuständen bleiben die Lampen aus. Unten auf der Karte steht, wie alt die Werte sind. Ist die Verbindung gestört, gehen die Lampen aus und die
Farbe wird grau; nach 30 Sekunden verschwinden die Werte. Ohne Tafel zeigt die Karte Titel und Typenschild, die Lampen bleiben dunkel.

Karte und Lampen sind eine Auskunft, **keine Sicherheitseinrichtung**. Die Form ist ein Sinnbild und zeigt nicht, wie die Maschine wirklich aussieht.
Die Kamerabilder bleiben auf dem Gerät.

## Drucken

Bearbeiten und drucken dürfen die Rollen **keyuser** und **admin**.

1. **Drucken** öffnen, Bögen und Assets ankreuzen. Neben **Bögen zeigen** steht, wie viele Seiten es werden, etwa
   „8 Seiten: 1 Wand, 7 Boden“. Für **Im Raum ansehen** muss **Boden** angekreuzt sein.
2. Mit **100 %** drucken, nicht „an Seite anpassen“.
3. Die Linie unten auf der Seite nachmessen. Ist sie nicht 100 mm lang, tragen Sie ihre Länge beim Asset hinter dem
   Etikett ein. Für das Scannen ist das egal, für **Im Raum ansehen** nicht.

| Bogen | Code | je Seite |
|---|---|---|
| Wand klein | 40 mm | 8 |
| Wand groß | 80 mm | 2 |
| Boden | 165 mm | 1, mit Pfeil für vorn und kleinem Wandetikett zum Abschneiden |

Wer noch einmal druckt, bekommt **dieselben** Etiketten. Neue Kennungen entstehen nur mit **Zusätzliche Etiketten** oder
einem neuen **Ort**, etwa „Nordseite“. Ist ein Etikett verloren, ziehen Sie es beim Asset zurück; die anderen gelten weiter.

In der Mitte großer Codes kann das Bild, das Typenschild oder der Titel stehen. Auf Codes bis 40 mm bleibt die Mitte frei.

## Viele auf einmal: Einlesen

Eine Tabelle einfügen oder als CSV laden, je Zeile ein Asset:

```
Titel; Art; Adresse; Typenschild
Maschine 1; Maschine; https://chat.example.org/?karte=ABCDEFGH23; Baujahr=2026 | Typ=Fräse
Sascha; Persona; https://personas.example.org/c/k7m2; 
```

**Prüfen** zeigt eine Vorschau, erst **Übernehmen** ändert etwas. Gibt es Titel und Art schon, werden Adresse und
Typenschild ersetzt, die Etiketten bleiben gültig.

- **Maschinen und andere Orte mit Assistent:** im Chat unter den Kontextkarten **Adressen kopieren** und hier einfügen.
- **Personas:** Titel, Art und die Kennung des QR-Codes eintragen, und bei **Vor Adressen setzen** den Anfang, etwa
  `https://personas.example.org/c/`.
- **Ein einzelnes altes Etikett:** beim Asset auf **Erste Adresse von einem Etikett ablesen** tippen. Den Knopf gibt es nur in
  Browsern, die das können (Chrome unter Android).

## Wohin ein Etikett führen darf

Zu allen Apps dieses Mandanten. Weitere Namen gibt ein Administrator unter **Einstellungen** frei. Entzieht er einen
Namen, öffnen auch gedruckte Etiketten ihn nicht mehr.

## Was Sie wissen sollten

- **Der Code ist kein Schlüssel.** Ein Foto davon öffnet nur die Anmeldung. Was jemand dahinter sieht, entscheidet die
  App, zu der das Ziel führt.
- Titel, Bild und Typenschild sieht **jeder angemeldete Nutzer** des Mandanten.
- Scans werden je Etikett und Tag gezählt, **ohne Person**.
- Eine Kennung wird nie ein zweites Mal vergeben.
- Unter **Einstellungen** gibt ein Administrator alles als Datei aus, Kennungen eingeschlossen, und holt es zurück.
