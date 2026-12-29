# Spracherkennung

Aufnahme hinein, Text heraus, auf dem eigenen Server (RFC-0167 D13). Version 0.1.1.

- **Weg:** `POST /dienst/erkennen?sprache=de`, Rumpf ist die Aufnahme (WebM/Opus, Ogg, MP4, WAV; höchstens 2 MB und 20 Sekunden).
  Antwort `{"text", "seconds", "took"}`. Leerer Text heißt: keine Sprache gehört.
- **Wer:** nur Apps desselben Mandanten über eine Destination `app:<instanz>`. Die Plattform setzt `X-OAAP-Source-Instance` und nimmt die
  Kopfzeile einem Browser weg.
- **Daten:** nur im Speicher. Kein Ton, kein Text und keine Person in Datei oder Protokoll.
- **Formate (0.1.1):** erkannt an den ersten Bytes, nur diese vier. FFmpeg darf das Format nicht selbst suchen: Es nimmt sonst auch
  Dateien, die nur auf anderes verweisen. Das Lesen dauert höchstens 10 Sekunden.
- **Technik:** faster-whisper 1.2.1 (MIT) mit Whisper small (MIT), int8 auf dem Prozessor. Eine Aufnahme zur Zeit, die übrigen warten kurz.

## Gemessen (29.12.2026, oaapx03, 4 von 6 Kernen, 18 Fragen, zwei künstliche Stimmen)

| Modell | Wortfehler klar / mit Lärm | ganz richtig | Zeit je Satz | Speicher |
|---|---|---|---|---|
| small | 2,3 % / 3,9 % | 15 / 14 von 18 | 1,9 s | 0,7 GB |
| large-v3-turbo | 1,6 % / – | 16 von 18 | 7,4 s | 1,3 GB |

Echte Stimmen sind nicht gemessen. Eine Vorgabe mit Fachwörtern (`initial_prompt`) half nicht. Zu Rauschen erfindet das Modell Text, wenn der
Sprachfilter aus ist; darum ist er immer an.

## Prüfen

`python3 test_sprache.py` prüft die App ohne Modell, `test_formate.py` die Formate (braucht `av` und `numpy`, auch im Container). Mit Modell: Image bauen, `test_echt.py` im Container laufen lassen.
