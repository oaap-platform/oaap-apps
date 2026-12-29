# Personas

Eine **Persona** ist eine erfundene Figur mit Steckbrief, Zeichnung und einem Interview. Besucher
scannen einen QR-Code, melden sich an und fragen sie. Die Persona antwortet **nur mit dem, was
gespeichert ist**. Was sie nicht weiß, wird eine offene Frage, die ein Experte beantwortet.

## Als Besucher fragen

1. QR-Code mit der Kamera scannen und anmelden.
2. Frage eintippen, oder unter **Das wurde schon gefragt** eine antippen.
3. Unter jeder Antwort steht, worauf sie beruht: eine gespeicherte Antwort, eine Wiki-Seite oder der Steckbrief.

Weiß die Persona etwas nicht, sagt sie das und notiert die Frage. Bitte keine Namen echter Personen
eingeben. Ob ein Gespräch gespeichert wird und wie lange, steht direkt unter dem Eingabefeld.

## Als Experte antworten

Experten sind je Persona eingetragen. Sie öffnen die Persona über einen Experten-QR-Code oder in der App.

- **Offene Fragen** stehen oben, die häufigsten zuerst.
- Eine Antwort gilt **sofort an allen Standorten** und erscheint Wort für Wort. Schreiben Sie in der
  Ich-Form der Persona.
- **Schon beantwortet?** ordnet eine Frage einem vorhandenen Eintrag als weitere Formulierung zu.
- Eigene Antworten können Sie ändern und zurückziehen.
- Ihren Namen sehen Besucher nur, wenn Sie **Namen zeigen** wählen. Gastgeber und andere Experten sehen ihn immer.

- Wiki-Seiten können Sie als Quelle freigeben: siehe [Persona und Wiki](wiki.md).

## Als Gastgeber einrichten

Gastgeber sind Personen mit der Rolle **keyuser** oder **admin**.

1. **Standorte**: etwa „Stand 3“. Ein Standort gilt für alle Personas.
2. **QR-Codes**: Persona, Standort und für wen (Besucher oder Experten). Dazu ab wann und bis wann er gilt
   und ob Gespräche gespeichert werden. **Zum Drucken** gibt es ein Blatt mit Figur und Code.
3. **Experten**: auf der Seite der Persona. Benutzernamen eintragen, auch eine ganze Teilnehmerliste auf
   einmal. Wer sich über einen Experten-Code meldet, wartet dort auf die Freigabe.
4. **Vorschläge** bestätigen: Antworten, die eine KI in BDT erfunden hat, sehen Besucher erst danach.

5. **Wiki**: Einträge ins Wiki schreiben und Vorschläge von dort übernehmen: siehe [Persona und Wiki](wiki.md).

6. **Im Raum**: Größe, Begrüßung, Interview und Stimme für die Raumansicht, siehe unten.

Der QR-Code ist kein Schlüssel. Er sagt nur, welche Persona und welcher Standort. Wer ihn fotografiert,
muss sich trotzdem anmelden.

## Im Raum

Steht die Persona über ein **Bodenetikett** der App Assets im Raum, spricht sie dort ihre bestätigten Antworten. Das Asset braucht als Ziel die Adresse
eines Besucher-QR-Codes dieser Persona. Auf der Seite der Persona stellen Gastgeber unter **Im Raum** ein:

- **Vorgaben**: Größe, Textgröße, Sprechblase, Begrüßung. Jeder kann sie im Raum für sich ändern.
- **Interview**: Fragen mit einer Nummer stellt eine zweite Stimme der Reihe nach, danach fragt der Besucher selbst.
- **Gesicht** je Antwort, soweit eine Zeichnung da ist.
- **Mündlich fragen**: Besucher dürfen sprechen, nachdem sie zugestimmt haben. Anfangs aus. Dafür muss ein Administrator die App
  **Spracherkennung** an den Bedarf **sprache** dieser App binden. Aufnahmen werden nie gespeichert.
- **Gesprochene Texte**: eine Datei mit fertigen Tönen laden. Ohne sie spricht die Stimme des Geräts.
  Ist **Mündlich fragen** an, gehören auch zwei feste Sätze dazu: „Das weiß ich noch nicht.“ und der Satz, wenn die KI gerade nicht erreichbar
  ist. Antworten, die die KI frei formuliert, spricht immer die Stimme des Geräts.

Ein Ton gilt **nur für genau seinen Wortlaut**. Nach einer geänderten Antwort nennt die Seite den Text unter **Ohne Ton**, und dort spricht die
Stimme des Geräts, bis eine neue Datei geladen ist.

## Auswertung und Daten

**Auswertung** zeigt Fragen je Standort und gespeicherte Gespräche und gibt offene Fragen, Einträge und Gespräche als CSV oder JSON aus.

- **Was gefragt wurde**: die häufigsten Fragen, getrennt nach Web-Seite, Liste im Raum und gesprochen. **Im Interview gehört** zählt extra, denn dort
  fragt niemand selbst. Gezählt wird ohne Namen, ab Version 0.4.0.
- **Noch ohne Antwort**: was die Persona nicht wusste, das Häufigste zuerst. Ein Klick öffnet die Frage zum Beantworten.

- Gespräche werden nur gespeichert, wenn das am QR-Code eingeschaltet ist, ohne Namen und ohne
  Netzwerkadresse. Nach der eingestellten Frist (Vorgabe 30 Tage) werden sie gelöscht.
- Eine **Sicherung** des Servers kann gelöschte Gespräche noch enthalten, bis sie selbst abläuft.
- Eine heruntergeladene Datei löscht die App nicht.
- **Person vergessen** ersetzt den Namen eines Experten durch „ehemaliger Experte“. Seine Antworten bleiben.

## Wenn das Modell fehlt

Ist das KI-Modell nicht erreichbar oder das Tageskontingent verbraucht, gehen Steckbrief und gespeicherte
Fragen weiter. Neue Formulierungen kann die Persona dann nicht zuordnen und sagt das.
