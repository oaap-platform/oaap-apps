# Häufige Fragen

**Warum muss ich das Gespräch auf rot stellen?**
Weil Ihre Suchwörter an einen externen Suchdienst gehen und gelesene Seiten den Abruf sehen.
Rot heißt: Daten verlassen den Mandanten. Das soll bewusst geschehen.

**Speichert die App, wonach ich gesucht habe?**
Nein. Gezählt wird nur, wie oft jedes Werkzeug am Tag benutzt oder abgelehnt wurde – ohne
Suchwort, ohne Adresse, ohne Inhalt. Nach einem Neustart ist auch die Zählung weg.

**Der Assistent sagt, eine Seite könne nicht gelesen werden. Warum?**
Die App liest nur http und https auf den üblichen Ports, nur Text, HTML, Markdown und JSON bis
2 MB und PDF bis 10 MB, keine Seiten im eigenen Netz und keine gesperrten Domains. Die Antwort nennt den Grund in
einem Satz.

**Warum kommt von manchen Seiten kein Text?**
Manche Seiten, zum Beispiel das SAP Help Portal, bauen ihren Inhalt erst im Browser auf. Die
App hat keinen Browser; der Assistent erfährt das und nimmt eine andere Quelle. Prüft eine
Seite ihre Besucher auf Roboter, umgeht die App das nicht.

**Kann die App PDF-Dateien lesen?**
Ja, den Text. Eingescannte Seiten ohne Text und Dateien mit Kennwort liest sie nicht.

**Liest der Assistent lange Seiten ganz?**
Er bekommt sie in Teilen und kann weiterlesen. Bitten Sie ihn darum, wenn etwas fehlt: „Lies
die Seite bis zum Ende.“

**Warum gibt es nur die Suche, aber kein Lesen von Seiten?**
Entweder hat Ihr Administrator `web_fetch` ausgeschaltet, oder Ihr Mandant ist geschlossen
und erreicht das Internet nur über freigegebene Ziele.

**„Kein Suchdienst zugeordnet“ – was tun?**
Das kommt nur in einem geschlossenen Mandanten vor oder wenn der eigene Suchdienst
abgeschaltet ist. Der Administrator ordnet der App dann eine Destination `search` zu, siehe
[Recherche einrichten](einrichten.md).

**„Der Suchdienst ist nicht erreichbar“ – was tun?**
Der eigene Suchdienst der Instanz startet gerade oder läuft nicht. Kurz warten; bleibt es so,
sieht der Administrator auf der Gesundheitsseite nach der Instanz.
