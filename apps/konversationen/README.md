# Konversationen (RFC-0153 Stufen 1–2)

Mail in Vorgänge: Postfach abholen (IDLE + Rückfall über UIDs), Konversation je
Faden, Vorgang je neuer Mail über `/platform/cases/submit`, Antworten des Absenders
als Eintrag (`op: note`, Vorgänge ≥ 0.35.0), Antwort aus einem Entwurf, den ein
Mensch sendet (Kopie per IMAP APPEND unter `\Sent`, weil der Server keine anlegt).

Seit 0.2.0 (Stufe 2) wird jede neue Konversation einsortiert: Regeln aus
`KONV_RULES` zuerst, dann der Agent über die Destination `ki` (nur JSON mit
Kategorien, Konfidenz, Grund; keine Werkzeuge; nur Namen aus `KONV_CATEGORIES`).
Unter `KONV_THRESHOLD` oder bei „Sonstiges“ wartet die Mail auf einen Menschen.
Jede Entscheidung ist ein Eintrag im Vorgang; ein spät angelegter Vorgang bekommt
den Faden nachgetragen (RFC-0153 §15 Befund 2).

| Datei | Inhalt |
|---|---|
| `mail.py` | zerlegen, Faden, automatische Mails, Antwort bauen – ohne Netz |
| `mailbox.py` | IMAP, SMTP, Tür zu den Vorgängen |
| `worker.py` | Abholer und Senden |
| `store.py` | SQLite unter /data, Rohmails `raw/<sha256>.eml` |
| `sorting.py` | Kategorien, Regeln, Agent, Schwelle – ohne Postfach |
| `app.py` | Oberfläche: Konversationen, Postfach, Umsortieren |

Tests: `py -3 -W ignore test_konversationen.py` und `py -3 -W ignore test_stufe2.py`
(Nachbildungen für IMAP, SMTP, Vorgänge und Modell in `testfakes.py`).

Einrichten auf einem Knoten:

```
oaap app destination add postfach-imap --tenant T --kind tcp --target tcp://imap.example:993 --auth basic --user U --secret-stdin
oaap app destination add postfach-smtp --tenant T --kind tcp --target tcp://smtp.example:465 --auth basic --user U --secret-stdin
oaap app install konversationen --tenant T --name T-konv
oaap app destination bind T-konv postfach-imap --as imap --tenant T
oaap app destination bind T-konv postfach-smtp --as smtp --tenant T
oaap app destination bind T-konv ki --as ki --tenant T      # optional, für den Agenten
```
