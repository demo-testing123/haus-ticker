# Haus-Ticker Bad Düben

Zeigt aktuelle **Bestandshäuser** in Bad Düben (04849) und bis 10 km Umkreis aus mehreren Quellen auf einer Seite. Neubau-Werbung von Hausbaufirmen wird aussortiert, dasselbe Haus auf mehreren Portalen erscheint nur einmal.

**Seite:** https://demo-testing123.github.io/haus-ticker/

## Ablauf

GitHub Actions startet viermal täglich `sammeln.py`:

1. `quellen.py` liest die Trefferlisten der Anbieter. Pro Anbieter gibt es eine Funktion.
2. `bestand.py` entscheidet zwischen Bestand, Neubau und unklar und nennt den Grund.
3. `umkreis.py` kennt die Orte ringsum mit ihrer Entfernung (Luftlinie, Wikidata) und erkennt den Ortsteil.
4. `sammeln.py` führt Dubletten zusammen, merkt sich Preisänderungen und verschwundene Häuser und schreibt `docs/data/haeuser.json`.
5. `docs/index.html` zeigt das Ergebnis.

Von Hand starten: Reiter *Actions* → *Ticker aktualisieren* → *Run workflow*.

## Regeln

- `robots.txt` wird vor jedem Abruf geprüft (`robots.py`, mit Platzhaltern). Lehnt ein Anbieter ab, wird das nicht umgangen. Er steht dann nur als Link auf der Seite.
- Kleinanzeigen, Trovit und Regionalimmobilien24 weisen GitHubs Server zeitweise ab. Ein Lauf vom eigenen PC (`python sammeln.py`, dann committen und pushen) frischt sie auf. Ihre Anzeigen gelten danach noch zehn Tage.
- Sammelsuchen zeigen wechselnde Ausschnitte. Fehlt eine Anzeige nur dort, gilt sie noch zwei Tage weiter (`SAMMEL_TAGE`).
- Das Justizportal (zvg-portal.de) nimmt von GitHubs Servern oft keine Verbindung an. Zwangsversteigerungen kommen darum auch über zvg24.net, gleiche Aktenzeichen werden zusammengeführt.
- Höchstens ein Abruf alle 2,5 Sekunden je Anbieter.
- Gespeichert werden Eckdaten und der Link zum Original. Keine Beschreibungstexte, keine Namen von Privatleuten.
- Bis zu 15 Fotos je Haus kommen aus der Immowelt-Trefferliste oder dem Kleinanzeigen-Exposé, Siegel und Logos werden ausgelassen. Fotos werden nicht kopiert: Gespeichert ist nur die Adresse, das Gerät lädt sie direkt vom Portal. Fehlt ein Foto oder sperrt das Portal, erscheint ein Platzhalter.
- Der Ortsteil kommt von Immowelt oder aus eindeutigen Angaben im Text, ersatzweise zählt die Koordinate der Sparkasse. Gezeigt wird, was auf ganze Kilometer gerundet höchstens 10 km entfernt ist (`UMKREIS` in `umkreis.py`). Nennt eine Anzeige in Muldestausee oder Schönwölkau keinen Ortsteil, steht das Haus unter „nicht sicher zuzuordnen“. Straßen werden nicht übernommen.
- Haken wie „vermietet“, „erst in 5 Jahren bezugsfrei“, Wohnrecht oder Denkmal, dazu Zustand und Käuferprovision, werden aus dem Anzeigentext und den Feldern der Exposés gelesen (`bestand.py`, `provision` in `quellen.py`). Sanierungsbedarf zählt aus jeder Quelle, „saniert“ nur aus ausgefüllten Feldern.
- „Nebenkosten“ sind ein Überschlag: Grunderwerbsteuer (Sachsen 5,5 %, Sachsen-Anhalt 5 %), rund 2 % für Notar und Grundbuch, Käuferprovision, soweit bekannt (`nebenkosten` in `docs/app.js`).
- „Seit deinem letzten Besuch“ vergleicht mit den Häusern und Preisen, die das Gerät beim vorigen Besuch gesehen hat (30 Minuten Pause zählen als neuer Besuch).
- Gemerkte und ausgeblendete Häuser und Notizen liegen nur im Browser des Geräts. „Merkliste schicken“ erzeugt einen Link mit den Kennungen der Häuser, ohne Notizen.
- Die Heizungsart kommt aus dem Anzeigentext (`heizung.py`). Häuser mit Gas- oder Ölheizung und Häuser über 4.000 € je m² Wohnfläche (`TEUER_AB` in `docs/app.js`) stehen immer unten.

## Lokal

```
python -m unittest discover -s tests
python sammeln.py
python -m http.server 8779 --directory docs
```

Es wird nur die Python-Standardbibliothek gebraucht. Mit `HAUSTICKER_ZWISCHENSPEICHER=<Ordner>` werden Seiten nur einmal geholt.

## Hochwasser

- `hochwasser.bin` ist ein Raster der amtlichen Karten Sachsens (LfULG, [Kartendienst](https://luis.sachsen.de/arcgis/rest/services/wasser)): Gefährdung bei 20- und 100-jährlichem und bei Extremhochwasser, Deichschutz, festgesetzte Überschwemmungsgebiete, überflutete Flächen 2002 und 2013. Ein Bildpunkt ist rund 6 x 9 m groß. Der Ticker fragt den Kartendienst im Betrieb nicht ab.
- Einmal im Jahr erneuern: `python hochwasserkarte.py` (braucht numpy und Pillow), danach `STAND` in `hochwasser.py` ändern.
- „Genau“ heißt: Die Anzeige nennt die Straße. Sonst zählt der ungefähre Punkt mit 300 m Umkreis, ohne Punkt nur der Ort. Koordinaten und Straßen werden nicht gespeichert, nur das Ergebnis.
- Sachsen-Anhalt schließt automatische Abrufe seiner Hochwasserkarten per robots.txt aus. Dort führt ein Link zur Karte.

## Checkliste

Fußbodenheizung, Solaranlage und Keller liest `bestand.ausstattung` aus Text und Ausstattungsliste der Anzeigen. Sagt eine Anzeige nichts dazu, steht das Haus unter „ohne Angabe“ und verschwindet nicht.

## Bauvorhaben

- `plaene.py` holt alle drei Tage Bebauungspläne, Straßenplanung, Energievorhaben und Kiesabbau aus [RAPIS](https://rapis.sachsen.de), dem Raumordnungskataster der Landesdirektion Sachsen ([dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0)), und schreibt `docs/data/plaene.json`. Fällt der Dienst aus, bleibt der alte Stand mit seinem Datum stehen. Sofort neu abrufen: `gh workflow run ticker.yml -f plaene_neu=true`.
- Gezeigt werden Planungen der letzten sechs und Beschlüsse der letzten fünf Jahre. `ERGAENZT` in `plaene.py` enthält von Hand geprüfte Stände, die RAPIS noch nicht kennt, etwa zur Ortsumgehung Wellaune.
- `windgebiete.json` stammt aus dem zweiten Entwurf der [Teilfortschreibung Erneuerbare Energien](https://www.rpv-westsachsen.de/laufende-fortschreibungen/) (Karte 1). RAPIS zeigt noch den ersten Entwurf. **Nach dem Beschluss des Regionalplans von Hand erneuern.**
- Je Haus wird nur gespeichert, welches Vorhaben wie weit weg ist, auf 100 oder 500 m gerundet. Die Adressprüfung in der App fragt OpenStreetMap (Nominatim) und rechnet auf dem Gerät.
- Sachsen-Anhalt hat keinen offenen Dienst mit Bauleitplänen, dort verlinkt die App die Seiten der Gemeinde Muldestausee.
