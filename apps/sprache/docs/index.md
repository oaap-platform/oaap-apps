# Spracherkennung

Diese App macht aus einer kurzen Aufnahme Text. Andere Apps nutzen sie, zuerst **Personas**: Besucher fragen eine Figur im Raum mit der eigenen
Stimme. Sie selbst bedienen hier nichts.

## Was mit einer Aufnahme geschieht

1. Die App, in der jemand spricht, schickt die Aufnahme hierher, auf den eigenen Server. Kein fremder Dienst ist beteiligt.
2. Zurück kommt der erkannte Text.
3. Danach ist die Aufnahme weg. Ton, Text und Person werden weder gespeichert noch protokolliert.

## Für eine App einrichten

Als Administrator des Knotens, hier für Personas:

1. Diese App installieren. Sie braucht rund 1 GB Speicher.
2. Eine **Destination** mit dem Ziel `app:<Name dieser Instanz>` anlegen und bei Personas an den Bedarf **sprache** binden.
3. In Personas bei der Persona unter **Im Raum** das Häkchen **Besucher dürfen sprechen** setzen.

## Wenn es hakt

- **„Gerade sprechen zu viele“**: Die App bearbeitet eine Aufnahme nach der anderen. Nach ein paar Sekunden noch einmal sprechen.
- **Falsch verstanden**: näher ans Mikrofon, Lärm meiden. Wer spricht, sieht den Text immer, bevor er gefragt wird.
- Die Startseite der App zeigt Administratoren, ob sie bereit ist und wie lange sie je Aufnahme braucht.
