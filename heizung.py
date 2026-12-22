"""Heizungsart aus dem Anzeigentext lesen. Ein bloßer Gasanschluss ist noch keine Gasheizung."""
import re

_ZUSATZ = r"[- ]?(?:zentral|etagen|brennwert|brennwert[- ]?zentral|fußboden|raum|niedertemperatur)?[- ]?"
MUSTER = [
    ("Gas", rf"\b(?:erd|flüssig)?gas{_ZUSATZ}(?:heizung|therme|heiztherme|kessel|brennwert\w*|ofen|öfen|außenwandheiz\w*)"),
    ("Öl", rf"\b(?:heiz)?öl{_ZUSATZ}(?:heizung|kessel|brennwert\w*|brenner)"),
    # nicht zählen: "Anschluss für eine Wärmepumpe", "vorbereitet für ...", "Wärmepumpe möglich"
    ("Wärmepumpe", r"(?<!für )(?<!für eine )(?<!mögliche )(?<!geplante )\b[a-zäöü/-]{0,20}wärmepumpe(?!n? (?:möglich|nachrüst|vorbereitet|geplant))"),
    ("Fernwärme", r"\b(?:fern|nah)wärme"),
    ("Pellets", r"pellet"),
    ("Holz/Kohle", r"festbrennstoff|holz(?:vergaser|heizung|zentralheizung)|heizung mit (?:kohle|holz)|kohle(?:heizung|öfen|ofen)|ofenheizung"),
    ("Strom", r"nachtspeicher|elektro[- ]?heizung|elektrische heizung|infrarotheizung|stromheizung"),
]
TRAEGER = re.compile(r"(?:energietr(?:ä|ae)ger|befeuerung)\W{1,5}(?:befeuerung mit |translation missing: \S*firing_types\.)?((?:erd|flüssig)?gas|heizöl|öl|oel|fernwärme|strom|elektro|holz|pellet|kohle|wärmepumpe|erdwärme|umweltwärme|luft)", re.I)
_NAME = [("gas", "Gas"), ("öl", "Öl"), ("oel", "Öl"), ("fern", "Fernwärme"), ("strom", "Strom"), ("elektro", "Strom"), ("pellet", "Pellets"),
         ("holz", "Holz/Kohle"), ("kohle", "Holz/Kohle"), ("wärme", "Wärmepumpe"), ("luft", "Wärmepumpe")]


def erkennen(text):
    """Liste der genannten Heizungsarten, leer wenn nichts Belastbares dasteht."""
    text = text or ""
    arten = [name for name, muster in MUSTER if re.search(muster, text, re.I)]
    for treffer in TRAEGER.finditer(text):
        wort = treffer.group(1).lower()
        art = next(name for teil, name in _NAME if teil in wort)
        # "Energieträger: Strom" gehört bei einer Wärmepumpe dazu und ist keine zweite Heizung
        if art not in arten and not (art == "Strom" and "Wärmepumpe" in arten):
            arten.append(art)
    return arten
