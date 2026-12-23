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


# ---------- Zustand und Haken ----------
_NOETIG = re.compile(r"(?<!kein )(?<!keine )(?<!keinen )(?<!ohne )\b(sanierungs|modernisierungs|renovierungs)(?:-? (?:und|oder|bzw\.) \w+?)?(?:bed(?:ü|ue)rftig|bedarf|stau)|baufällig|ausbauhaus|unsaniert", re.I)
_NEBENBEI = re.compile(r"(?:werkstatt|nebengebäude|nebengelass|scheune|stall\w*|garage|schuppen)\b[^.|]*$", re.I)  # nur ein Nebengebäude ist gemeint
_ZUSTAND_WORT = [(r"teil\w*-? ?/? ?(?:voll)?(?:saniert|renoviert|modernisiert)|teilweise", "teilsaniert"), (r"modernisiert", "modernisiert"), (r"saniert|renoviert", "saniert"), (r"gepflegt", "gepflegt")]


def sanierung(text):
    """'sanierungs-', 'modernisierungs-' oder 'renovierungsbedürftig', wenn der Anzeigentext das sagt; das Schwerste zählt."""
    text = text or ""
    worte = [(m[1] or "sanierungs").lower() for m in _NOETIG.finditer(text) if not _NEBENBEI.search(text[max(0, m.start() - 60):m.start()])]
    return next((art + "bedürftig" for art in ("sanierungs", "modernisierungs", "renovierungs") if art in worte), None)


def zustand(angaben, text=""):
    """Ein Wort zum Zustand. Arbeit am Haus zählt aus jeder Quelle, Lob nur aus ausgefüllten Feldern ("Dach saniert" heißt nicht: Haus saniert)."""
    a = " ".join(ZUSTAND.get(x.upper(), x) for x in angaben if x).lower()
    noetig = sanierung(f"{a} . {text}")
    if noetig or re.search(r"renovierungsbed|need of renovation", a):
        return noetig or "renovierungsbedürftig"
    return next((wort for muster, wort in _ZUSTAND_WORT if re.search(muster, a)), None)


_HAKEN = [
    (r"(?<!un)(?<!nicht )(?<!kann )(?<!könnte )(?<!gut )\bvermietet(?:e[nrms]?)?\b(?!:? nein|:(?! ja)|\s+(?:werden|worden))", "ganz oder teilweise vermietet"),
    (r"(?<!kein )(?<!keine )(?<!ohne )\b(?:wohnrecht|wohnungsrecht|nie(?:ß|ss)brauch)", "Wohnrecht oder Nießbrauch"),
    (r"(?<!kein )\berb(?:baurecht|baugrundstück|pacht)(?! nein)\b", "Erbbaurecht"),
    (r"(?<!kein )(?<!nicht unter )(?<!keinem )\bdenkmal(?:schutz|gesch\w+|objekt)?\b(?!:? nein)", "Denkmal"),
    (r"baufällig|abrissreif|abrisshaus", "baufällig"),
]


def haken(text):
    """Was man vor dem Anruf wissen sollte, kurz und in fester Reihenfolge."""
    text = text or ""
    spaeter = re.search(r"\bin (\d+|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn) jahren (?:bezugs)?frei", text, re.I)
    return ([f"erst in {spaeter[1]} Jahren bezugsfrei"] if spaeter else []) + [wort for muster, wort in _HAKEN if re.search(muster, text, re.I)]


_AUSSTATTUNG = {
    "fussboden": r"fu(?:ß|ss)bodenheizung|\bFBH\b",
    "solar": r"photovoltai|\bPV[- ]?(?:Anlage|Module?)\b|solar(?:anlage|therm|kollektor|modul|strom|dach|heizung)|(?:Befeuerung|Energieträger):? \| [^|]*\bsolar\b",
    "keller": r"(?<!erd)keller(?!berg|stra(?:ß|ss)e|str\.|ersatz|meister|weg|mann)",  # auch unterkellert, Teilkeller, Kellergeschoss
}
_FEHLT_DAVOR = re.compile(r"\b(?:kein(?:e|en|er)?|ohne|nicht)\s+(?:\w+\s+)?\w*$", re.I)
_FEHLT_DANACH = re.compile(r"^\w*:?\s*\|?\s*(?:nein|nicht vorhanden)\b", re.I)
_NUR_MOEGLICH = re.compile(r"(?:möglich\w*|denkbar|nachrüst\w*|vorbereite\w*|vorbereitung|geplant|geeignet|vorgesehen)", re.I)


def ausstattung(text):
    """{'keller': True}: steht in der Anzeige. False: ausdrücklich nicht vorhanden. Fehlt der Eintrag, sagt die Anzeige nichts dazu."""
    text, e = text or "", {}
    for name, muster in _AUSSTATTUNG.items():
        for m in re.finditer(muster, text, re.I):
            davor, danach = re.split(r"[.|•*]", text[max(0, m.start() - 45):m.start()])[-1], text[m.end():m.end() + 45]
            if _FEHLT_DAVOR.search(davor) or _FEHLT_DANACH.search(danach):
                e.setdefault(name, False)
            elif name == "keller" or not _NUR_MOEGLICH.search(davor + " " + re.split(r"[.|•*,]", danach)[0]):
                e[name] = True
                break
    return e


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
