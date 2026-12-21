# Konversationen (RFC-0153 Stufe 1)

Mail in Vorgänge: Postfach abholen (IDLE + Rückfall über UIDs), Konversation je
Faden, Vorgang je neuer Mail über `/platform/cases/submit`, Antworten des Absenders
als Eintrag (`op: note`, Vorgänge ≥ 0.35.0), Antwort aus einem Entwurf, den ein
Mensch sendet (Kopie per IMAP APPEND unter `\Sent`, weil der Server keine anlegt).

| Datei | Inhalt |
|---|---|
| `mail.py` | zerlegen, Faden, automatische Mails, Antwort bauen – ohne Netz |
| `mailbox.py` | IMAP, SMTP, Tür zu den Vorgängen |
| `worker.py` | Abholer und Senden |
| `store.py` | SQLite unter /data, Rohmails `raw/<sha256>.eml` |
| `app.py` | Oberfläche: Konversationen, Postfach |

Test: `py -3 -W ignore test_konversationen.py` (Nachbildungen für IMAP, SMTP, Vorgänge).

Einrichten auf einem Knoten:

```
oaap app destination add postfach-imap --tenant T --kind tcp --target tcp://imap.example:993 --auth basic --user U --secret-stdin
oaap app destination add postfach-smtp --tenant T --kind tcp --target tcp://smtp.example:465 --auth basic --user U --secret-stdin
oaap app install konversationen --tenant T --name T-konv
oaap app destination bind T-konv postfach-imap --as imap --tenant T
oaap app destination bind T-konv postfach-smtp --as smtp --tenant T
```
