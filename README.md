# Haus-Ticker Bad Düben

Zeigt aktuelle **Bestandshäuser** in Bad Düben (04849) aus mehreren Quellen auf einer Seite. Neubau-Werbung von Hausbaufirmen wird aussortiert, dasselbe Haus auf mehreren Portalen erscheint nur einmal.

**Seite:** https://demo-testing123.github.io/haus-ticker/

## Ablauf

GitHub Actions startet viermal täglich `sammeln.py`:

1. `quellen.py` liest die Trefferlisten der Anbieter. Pro Anbieter gibt es eine Funktion.
2. `bestand.py` entscheidet zwischen Bestand, Neubau und unklar und nennt den Grund.
3. `sammeln.py` führt Dubletten zusammen, merkt sich Preisänderungen und verschwundene Häuser und schreibt `docs/data/haeuser.json`.
4. `docs/index.html` zeigt das Ergebnis.

Von Hand starten: Reiter *Actions* → *Ticker aktualisieren* → *Run workflow*.

## Regeln

- `robots.txt` wird vor jedem Abruf geprüft (`robots.py`, mit Platzhaltern). Lehnt ein Anbieter ab, wird das nicht umgangen. Er steht dann nur als Link auf der Seite.
- Kleinanzeigen und Trovit weisen GitHubs Server zeitweise ab. Ein Lauf vom eigenen PC (`python sammeln.py`, dann committen und pushen) frischt sie auf. Ihre Anzeigen gelten danach noch zehn Tage.
- Höchstens ein Abruf alle 2,5 Sekunden je Anbieter.
- Gespeichert werden Eckdaten und der Link zum Original. Keine Beschreibungstexte, keine Namen von Privatleuten.
- Fotos werden nicht kopiert: Gespeichert ist nur die Adresse, das Gerät lädt sie direkt vom Portal. Fehlt ein Foto oder sperrt das Portal, erscheint ein Platzhalter.
- Der Ortsteil kommt von Immowelt oder aus eindeutigen Angaben im Text. 04849 gilt auch für Laußig (Pressel, Kossa …), der Filter „Nur Bad Düben“ blendet diese Häuser aus. Straßen werden nicht übernommen.
- Die Heizungsart kommt aus dem Anzeigentext (`heizung.py`). Häuser mit Gas- oder Ölheizung und Häuser über 4.000 € je m² Wohnfläche (`TEUER_AB` in `docs/app.js`) stehen immer unten.

## Lokal

```
python -m unittest discover -s tests
python sammeln.py
python -m http.server 8779 --directory docs
```

Es wird nur die Python-Standardbibliothek gebraucht. Mit `HAUSTICKER_ZWISCHENSPEICHER=<Ordner>` werden Seiten nur einmal geholt.
