# Wiki anschließen

Einmalig, für die Administration des Mandanten. Der Weg: diese App → MCP-Gateway → Wiki, immer als die
Person, die gerade klickt.

1. **Wiki freigeben**, falls noch nicht geschehen: im Portal auf der Seite der Wiki-Instanz, Karte „MCP“,
   **Für den Chat freigeben**. Damit kennt das MCP-Gateway das Wiki als Ablagesystem.
2. **Sicht** im MCP-Gateway anlegen: Name `personas`, Zugang „Plattform“, höchste Wirkungsklasse „schreiben“.
   Werkzeuge braucht sie keine.
3. **Zugangsprofil** anlegen: Gruppen `@<Name dieser App-Instanz>`, Sicht `personas`, höchste Wirkungsklasse
   „schreiben“, Ampel mindestens so hoch wie die des Wikis (meist gelb).
4. Reiter **Ablagen**, unten: die **Ablagetür** für dieses Zugangsprofil einschalten.

Auf der Kommandozeile dasselbe:

```sh
docker exec <gateway> python3 /srv/app.py view set personas --max-effect write --ways platform
docker exec <gateway> python3 /srv/app.py profile create personas --groups @<app-instanz> \
  --views personas --max-effect write --ceiling yellow
docker exec <gateway> python3 /srv/app.py key stores personas an
```

Heißt die Sicht anders oder hat der Mandant mehrere MCP-Gateways, tragen Sie beides in den Einstellungen
dieser App ein. Das Wiki braucht den Konnektor ab Version 0.4.0.

## Wenn etwas nicht geht

- **„lässt diese App nicht hinein“**: Zugangsprofil oder Sicht fehlt (Schritte 2 und 3).
- **„Die Ablagetür ist für diesen Zugang nicht eingeschaltet“**: Schritt 4.
- **„Du hast noch kein Konto im Wiki“**: Die Person muss sich einmal im Wiki anmelden.
- **„nicht freigegeben“ mit Ampel**: Das Wiki ist strenger eingestuft als das Zugangsprofil.
