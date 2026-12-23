"""Bestandshaus oder Neubau? Jede Entscheidung bekommt eine lesbare Begründung."""
import re
from datetime import date

# Hausbaufirmen und ihre Vertriebspartner. Sie inserieren Katalogentwürfe als "Haus zum Kauf".
HAUSBAUFIRMEN = re.compile(
    r"hausbau|fertigh[aä]us|massivhaus|massa[ -]?haus|\bokal\b|allkauf|scan-?haus|living ?haus|living fertig|"
    r"schwabenhaus|town ?& ?country|heinz von heiden|bien-?zenker|\bstreif\b|danwood|dan-wood|kern-?haus|\bhelma\b|"
    r"viebrock|weberhaus|hanse ?haus|fingerhut|\belk\b|ytong|gussek|büdenbender|rensch|luxhaus|baufritz|elmbau|"
    r"deutsche bauwelten|bauwelten|\bdfh\b|prohaus|dennert|wolf ?haus|haas ?haus|nordhaus|favorit ?massiv|"
    r"ebh haus|\bquality ?haus|bautr[aä]ger|baupartner|bauunternehm",
    re.I,
)
NEUBAU_WORTE = [
    (r"\bneu ?(?:errichtet|gebaut)", "neu errichtet"),
    (r"\bprojektiert|in planung|geplanter neubau|planungsphase", "projektiert"),
    (r"\berstbezug\b(?! nach)", "Erstbezug"),
    (r"\bneubau(?!gebiet|siedlung)", "Neubau im Text"),
    (r"town ?& ?country|raumwunder \d|\bflair \d{2,3}|\baura \d{2,3}|lichthaus \d|winkelbungalow \d|bungalow \d{2,3} in|"
     r"stadthaus \d{2,3}|landhaus \d{3}|city villa \d", "Typenhaus aus dem Katalog"),
    (r"scan-?haus|living ?haus|massa\b|allkauf|\bokal\b|schwabenhaus|sunsh?i?ne \d{3}", "Fertighausmarke im Text"),
    (r"förderhaus|musterhaus|traumhaus (?:bauen|planen)|werde bauherr|bauherr(?:en)?\b|baufamilie|bauvorhaben",
     "Bauangebot"),
    (r"inkl(?:\.|usive)?\s*(?:pv|photovoltaik)?[ -]*(?:anlage)?\s*(?:und|\+|&)?\s*(?:bau)?grundstück|"
     r"grundstückspreis inklusive|haus\s*(?:\+|mit|und|inkl\.?)\s*(?:bau)?grundstück\s*(?:zum|\+|top)|massa \+ grundstück",
     "Haus wird samt Baugrundstück angeboten"),
    (r"kfw[ -]?(?:40|55)\b|\bqng\b|effizienzhaus 40", "KfW-/QNG-Neubaustandard"),
    (r"schlüsselfertig|frei planbar|individuell (?:geplant|planbar)|maßgeschneidert und flexibel|grundriss variabel|"
     r"so individuell wie du|feels like home|gestaltungsmöglichkeiten sind|nach ihren wünschen (?:gebaut|geplant)|"
     r"wohntraum verwirklichen|verwirkliche\w*\b.{0,20}\btraum vo[mn] eigenheim|haus bauen|bauen sie", "Planungsangebot"),
]
BESTAND_WORTE = [
    (r"sanierungsbed|sanierungsstau|renovierungsbed|modernisierungsbed|teilsaniert|kernsaniert|\bsaniert|modernisiert|renoviert",
     "Sanierung/Modernisierung im Text"),
    (r"\bgepflegt|bezugsfertig|einziehen und|sofort (?:frei|verfügbar|bezugs)|bezugsfrei|vermietet", "bewohnbar oder vermietet"),
    (r"altbau|denkmal|bauernhaus|hofstelle|dreiseit|vierseit|gründerzeit|fachwerk|jahrhundert|baufällig|abriss|stallgebäude|scheune",
     "alte Bausubstanz"),
    (r"ausbaupotenzial|viel potenzial|handwerker|bestandsimmobilie|zweifamilienhaus|mehrgenerationenhaus|freizeitbungalow|wochenendhaus",
     "typische Bestandsbeschreibung"),
]
BAUJAHR = re.compile(
    r"(?:baujahr|\bbj\.?|errichtet(?: wurde)?(?: es)?(?: im jahr)?|erbaut(?: wurde)?(?: es)?(?: im jahr)?|gebaut(?: im jahr)?|"
    r"baubeginn war|aus dem jahre?|bezogen wurde das haus|dieses? im jahr|dieser im jahr)\D{0,14}((?:1[5-9]|20)\d\d)\b", re.I)
BAUJAHR_DAVOR = re.compile(r"\b((?:1[5-9]|20)\d\d)\s+(?:errichtete|erbaute|gebaute)", re.I)


def baujahr_aus_text(text):
    funde = [m for m in (BAUJAHR.search(text or ""), BAUJAHR_DAVOR.search(text or "")) if m]
    return int(min(funde, key=lambda m: m.start())[1]) if funde else None  # "1920 errichtete und 1999 erweiterte": das erste zählt


def _funde(liste, text):
    return [grund for muster, grund in liste if re.search(muster, text, re.I)]


def einordnen(haus, heute=None):
    """Gibt (status, grund) zurück; status ist 'bestand', 'neubau' oder 'unklar'."""
    heute = heute or date.today()
    text = f"{haus.get('titel') or ''} . {haus.get('text') or ''}"
    anbieter = " / ".join(haus.get("anbieter") or [])
    jahr, belegt = haus.get("baujahr"), haus.get("baujahr_belegt")
    zustand = (haus.get("bauzustand") or "").upper()
    if zustand in ("NO_INFORMATION", "UNKNOWN", "NONE", "OTHER"):
        zustand = ""
    neu, alt = _funde(NEUBAU_WORTE, text), _funde(BESTAND_WORTE, text)

    if art(haus) == "Gewerbe":
        return "unklar", "Gewerbeobjekt, kein reines Wohnhaus"
    # 1. Harte Neubau-Belege
    if jahr and jahr >= heute.year - 1:
        return "neubau", f"Baujahr {jahr}"
    if zustand in NEUBAU_ZUSTAND:
        return "neubau", "vom Portal als projektiert/Neubau gekennzeichnet"
    if jahr and jahr >= heute.year - 4 and "neu errichtet" in neu:
        return "neubau", f"neu errichtet, Baujahr {jahr}"
    # 2. Hausbaufirmen: ein Jahr im Werbetext ("seit 1995") zählt nicht, nur ein ausgefülltes Baujahr-Feld
    if HAUSBAUFIRMEN.search(anbieter) and not (jahr and belegt):
        return "neubau", "Anbieter ist eine Hausbaufirma"
    # 3. Harte Bestands-Belege
    if jahr:
        return "bestand", f"Baujahr {jahr}"
    if zustand:
        return "bestand", "Zustand laut Portal: " + ZUSTAND.get(zustand, zustand.replace("_", " ").lower())
    # 4. Wortlaut
    if neu and not alt:
        return "neubau", neu[0]
    if alt and not neu:
        return "bestand", alt[0]
    if neu and alt:
        return "unklar", f"widersprüchlich: {neu[0]} / {alt[0]}"
    # 5. Schwache Hinweise
    if (haus.get("energieklasse") or "")[:1] in tuple("CDEFGH"):
        return "bestand", f"Energieklasse {haus['energieklasse']}"
    if (haus.get("preis") or 0) >= 200000 and haus["preis"] % 500:
        return "neubau", "krummer Katalogpreis, kein Baujahr genannt"
    return "unklar", "kein Baujahr und keine eindeutigen Angaben"


NEUBAU_ZUSTAND = ("PROJECTED", "NEW_BUILD", "NEW", "UNDER_CONSTRUCTION", "FIRST_TIME_USE", "FIRST_TIME_OCCUPANCY")
ZUSTAND = {"MODERNISED": "modernisiert", "RENOVATED": "renoviert", "REFURBISHED": "saniert", "WELL_KEPT": "gepflegt", "MAINTAINED": "gepflegt",
           "NEED_OF_RENOVATION": "renovierungsbedürftig", "TO_BE_RENOVATED": "renovierungsbedürftig", "PARTLY_REFURBISHED": "teilsaniert", "FULLY_RENOVATED": "vollständig renoviert", "PARTLY_RENOVATED": "teilweise renoviert"}


def art(haus):
    kopf = f"{haus.get('titel') or ''} {haus.get('typ') or ''}".lower()
    if re.search(r"gastronomie|gaststätte|bürogebäude|lagerhalle|werkstatt|ladenlokal|\bhotel|pension\b", (haus.get("titel") or "").lower()):
        return "Gewerbe"
    if re.search(r"freizeit|wochenend|ferienhaus|erholungsgrund|gartenhaus zu", kopf):
        return "Wochenendhaus"
    if re.search(r"zweifamilien", kopf):
        return "Zweifamilienhaus"
    if re.search(r"doppelhaus|\bdhh\b", kopf):
        return "Doppelhaushälfte"
    if re.search(r"reihen(?:end|mittel|eck)?haus", kopf):
        return "Reihenhaus"
    if re.search(r"mehrfamilien|mehrgeneration|wohn- ?(?:und|&) ?gesch", kopf):
        return "Mehrfamilienhaus"
    if re.search(r"bungalow", kopf):
        return "Bungalow"
    if re.search(r"villa", (haus.get("titel") or "").lower()):
        return "Villa"
    if re.search(r"hof\b|bauernhaus|dreiseit|vierseit", kopf):
        return "Hof"
    return "Einfamilienhaus"
