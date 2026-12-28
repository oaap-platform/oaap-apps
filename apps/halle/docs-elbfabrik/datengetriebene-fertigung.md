# Datengetriebene Fertigung

So nennt das Fraunhofer IFF den Ansatz hinter der Elbfabrik: Daten aus der Produktion werden in Echtzeit genutzt, um zu verstehen,
vorherzusagen und zu verbessern. Kontaktperson des Whitepapers dazu ist Tobias Kutzler, Gruppenleiter für digitale
Logistikinfrastrukturen und -systeme am Institut.

## Das Problem

Das Whitepaper nennt drei Hürden:

1. **Unsichere Zeiten:** Nachfrage, Lieferungen und Personal ändern sich schneller, als starre Pläne es zulassen.
2. **Verstreute Daten:** Systeme sind einzeln miteinander verbunden, jede neue Verbindung macht das Ganze schwerer wartbar.
3. **Starre Abläufe:** Prozesse stecken fest in einzelnen Programmen, und viele Daten bleiben ungenutzt.

## Die Idee: ein gemeinsamer Datenraum

Statt vieler Einzelverbindungen gibt es eine zentrale Stelle, den **Unified Namespace**. Jedes System braucht nur noch eine Verbindung:
Es meldet dort, was geschieht, und liest dort, was es braucht. Die Daten bringen ihre Bedeutung mit, zum Beispiel „Temperatur in
Grad Celsius“ statt nur einer Zahl.

Darauf bauen drei Dinge auf:

- **Planung, die mitdenkt:** Sie passt Aufträge und Personal laufend an.
- **Abläufe zum Zusammenklicken:** Prozesse werden als Bild gezeichnet (BPMN) und mit wenig Programmierung automatisiert.
- **KI auf guter Datenbasis:** Sie erkennt Auffälligkeiten, sagt Störungen voraus und schlägt passende Wartungszeiten vor.

## In der Elbfabrik

Die Demonstratoren teilen ihre Daten in Echtzeit über einen zentralen **MQTT-Broker** mit vereinbarten Namen. Abläufe werden unter
anderem mit **Node-RED** modelliert. So beschreibt es ein Vortrag beim SAP Stammtisch Magdeburg im November 2025, Folie 9.

## Was das mit unserer Halle zu tun hat

Auch in der Workshop-Halle laufen die Nachrichten über MQTT, und der Leitstand ist ein Programm in Node-RED. Man kann dort also im
Kleinen erleben, wie Aufträge, Maschinen und Fahrzeuge über gemeinsame Nachrichten zusammenarbeiten. Die Halle ist trotzdem eine
eigene, vereinfachte Simulation, siehe [Vergleich](vergleich.md).

Zum Vertiefen: [Melden statt abfragen](ereignisse.md), [Reihenfolgeplanung und ihre Daten](reihenfolgeplanung.md),
[Fragen und Antworten](fragen-datengetrieben.md).

## Drei Empfehlungen aus dem Whitepaper

1. Daten zentral halten und abgleichen.
2. Von herstellereigenen Schnittstellen lösen und offene Standards nutzen, zum Beispiel OPC UA.
3. Neue Planungssysteme früh gemeinsam mit der Arbeitnehmervertretung vorbereiten.

## Zum Weiterlesen und Ansehen

| Beitrag | Art |
|---|---|
| [Einführung in die datengetriebene Fertigung, mit SAP-Perspektive](https://www.youtube.com/watch?v=VmIV7EXRXWY), Jörg Müller, Brandeis Labor News #3, Juni 2026 | Video, 32 Minuten |
| [Asset Administration Shell (AAS) bzw. Verwaltungsschale](https://www.youtube.com/watch?v=-0xiCo92CUY), Jörg Müller, Brandeis Labor News #2, Juni 2026 | Video, 14 Minuten |
| [Datengetriebene Fertigung – Smarte Lösungen für flexible Produktionsprozesse](https://web.archive.org/web/20251208063431/https://www.iff.fraunhofer.de/content/dam/iff/de/dokumente/paper-datengetriebene-fertigung-fraunhoferiff.pdf), Fraunhofer IFF | Whitepaper, 14 Seiten, Archivstand Dezember 2025 |
| [Die Automatisierung des Nicht-Automatisierbaren](https://hec.de/magazin/automatisierung-fraunhofer-iff-erforscht-die-intralogistik-der-zukunft), HEC, November 2026 | Artikel mit Aussagen von Tobias Kutzler. HEC ist Projektpartner. |
| [Komm in die Zukunft: Datengetriebene Fertigung in der Elbfabrik](https://events.in4md-service.de/sap-anwendertag-ost-2026), Tobias Kutzler und Jörg Müller, SAP Anwendertag Ost, 3. November 2026 | Vortrag, Kurzbeschreibung |
| [Introduction to data-driven manufacturing](https://www.brandeis.de/en/blog/brandeis-at-magdeburg-developer-days-2026/), Magdeburger Developer Days, Mai 2026 | Vortrag, Ankündigung auf Englisch |
| [Vom Datensilo zum Wissensraum](https://sapstammtisch.github.io/Magdeburg/archiv/20260323/datenraeume_preview.html), Tobias Kutzler, SAP Stammtisch Magdeburg, März 2026 | Vortrag über Datenräume zwischen Unternehmen, Kurzbeschreibung |
| [Datenorientierung: SAP Build Apps in der datengetriebenen Fertigung](https://sapstammtisch.github.io/Magdeburg/archiv/20251124/20251124_Brandeis_SAP_Stammtisch_Datenorientierung.pdf), Jörg Müller, November 2025 | Folien, dazu ein [Video](https://youtu.be/5p_0CDgER7s) |
| [Die Brücke zwischen Fabrik und IT](https://www.iff.fraunhofer.de/de/aktuell-am-fraunhoferiff/veranstaltungen/2025/webinar-integrationsplattform.html), Tobias Kutzler, 21. Februar 2025 | Webinar, Ankündigung |
| [IIoT-Plattform](https://www.iff.fraunhofer.de/de/geschaeftsbereiche/logistik-fabriksysteme/iot-plattform.html), Fraunhofer IFF | Beschreibung mit Praxisvideo |
| [Die Fabrik der Zukunft](https://factory-innovation.de/artikel/die-fabrik-der-zukunft-2/), Kutzler und Schäfer, 2024 | Fachartikel, kostenpflichtig. Wir kennen nur die Zusammenfassung. |
| [Unified Namespace and Asset Administration Shell](https://doi.org/10.1109/ETFA61755.2024.10710821), Mäule, Kutzler und andere, 2024 | Konferenzbeitrag auf Englisch. Wir kennen nur die Zusammenfassung. |
