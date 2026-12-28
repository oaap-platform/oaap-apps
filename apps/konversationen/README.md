# Konversationen (RFC-0153 Stufen 1–4)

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

Seit 0.3.0 (Stufe 3, braucht Vorgänge ≥ 0.36.0) bekommt jede Kategorie mit `queue` dort
einen Kind-Vorgang (`op: child`) mit Kurzfassung, den Angaben aus `fields` und dem
Originaltext. Alle 30 s (`KONV_FOLLOW_SECONDS`) holt `Worker.follow` den Stand: Rückfragen
und Ergebnisse werden Entwürfe, gesendet wird nur von einem Menschen. Den Entwurf eines
Menschen überschreibt die App nie; über einen Modellaufruf wird keine Sperre gehalten.
Seit 0.4.0 stehen die Texte der Bereiche wörtlich im Entwurf, das Modell schreibt nur noch
die Kurzfassung für den Bereich (RFC-0153 §18: 7 von 20 frei formulierten Entwürfen waren
falsch oder irreführend).

Seit 0.5.0 (Stufe 4): Zwischenstand nach `KONV_PROMISE_DAYS` Werktagen (`Worker.remind`);
`KONV_ANSWER=automatisch` sendet die Entwürfe der App selbst (`auto_send`, Sperren in
`auto_block`, nie ein zweiter Versuch), mit Stichprobe und Stopp nach einer Beanstandung
(`judge`); Vorgabe bleibt `entwurf`. `KONV_AFTER=delete` löscht im Archiv des Mailservers,
was vor `covered_until` gespeichert war (`purge`); die Zeit schreibt die Plattform nach
`/data/.oaap-backup.json` (Manifest 0.35 `backup.covered`, oaap.data.backup 2.10).

Seit 0.6.0 (braucht Vorgänge ≥ 0.37.0) arbeiten die Zuständigen selbst in der App. Die Route
lässt jede angemeldete Person durch, `Handler.enter` fragt je Anfrage mit `op: access`, was sie an
den Vorgängen darf (`read`, `work`, `triage`, `close`); ohne Antwort von Vorgänge kommt nur die
Administration herein (503). Eine fremde Konversation sieht aus wie eine unbekannte (404).

Seit 0.6.4 (CS 1379) geht jeder Text genau einmal hinaus. Das Formular trägt die letzte gesendete
Mail, die die Seite zeigte; ging seither eine hinaus (Doppelklick, zweite Person), sendet die App
nicht noch einmal. Ein anderer Text bleibt als Entwurf liegen.

Seit 0.6.3 (CS 1363) hält eine unbrauchbare Modellantwort nur ihre eigene Mail auf: halbe Zeichen
werden zu „?“, jeder andere Fehler zählt als Versuch, nach dreien entscheidet ein Mensch.

Seit 0.6.2 (CS 1299) ordnet die Vorgangsnummer im Betreff eine Mail nur dann zu, wenn die Adresse
in dieser Konversation schon schrieb; die Nummern sind fortlaufend und kein Ausweis. Sonst entsteht
ein eigener Vorgang mit Hinweis. Wer im Mailfaden antwortet, wird wie bisher erkannt, auch von
einer anderen Adresse. Eine gefälschte Absenderadresse erkennt die App nicht, das ist Sache des Mailservers.

Seit 0.6.1 (CS 1293) zerlegt `mail.read` jede Mail in einem eigenen Prozess mit Zeitgrenze
(10 s); was daran scheitert, bleibt im Postfach liegen und steht auf der Seite „Postfach“. Netz-
und Plattenfehler dagegen gelten dem Durchgang und werden wiederholt.

| Datei | Inhalt |
|---|---|
| `mail.py` | zerlegen, Faden, automatische Mails, Antwort bauen – ohne Netz |
| `mailbox.py` | IMAP, SMTP, Tür zu den Vorgängen |
| `worker.py` | Abholer und Senden |
| `store.py` | SQLite unter /data, Rohmails `raw/<sha256>.eml` |
| `sorting.py` | Kategorien, Regeln, Agent, Schwelle – ohne Postfach |
| `answering.py` | Kurzfassung je Bereich, Entwürfe für Rückfrage und Antwort, Zahlenprüfung – ohne Netz |
| `watch.py` | Zusage, Werktage, Zahlen der Auswertung, Zeit der letzten Sicherung – ohne Netz |
| `app.py` | Oberfläche: Konversationen, Auswertung, Nachprüfung, Postfach, Umsortieren, Bereiche |

Tests: `py -3 -W ignore test_konversationen.py`, ebenso `test_stufe2.py`, `test_stufe3.py`, `test_stufe4.py` und `test_stufe5.py`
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
