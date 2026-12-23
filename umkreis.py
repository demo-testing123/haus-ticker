"""Orte um Bad Düben: Gemeinde, Ortsteil und Entfernung.

Kilometer: Luftlinie von Ortsmitte zu Ortsmitte (Koordinaten aus Wikidata). Ohne Angabe liegt der Ortsteil weiter als 13 km weg.
"""
import re
from math import asin, cos, radians, sin, sqrt

MITTE = (51.592, 12.585)
UMKREIS = 10
FERN = 99


def _fern(namen):
    return {n: FERN for n in namen.split(",")}


ORTE = {
    "Bad Düben": {"Bad Düben": 0, "Hammermühle": 2.4, "Schnaditz": 2.7, "Alaunwerk": 3.0, "Wellaune": 3.0, "Tiefensee": 4.0, "Brösen": 6.2},
    "Laußig": {"Laußig": 6.0, "Pristäblich": 3.2, "Görschlitz": 4.7, "Durchwehna": 6.2, "Authausen": 6.5, "Kossa": 7.3, "Gruna": 7.4, "Pressel": 8.4, "Neumühle": 10.3},
    "Zschepplin": {"Zschepplin": 10.1, "Glaucha": 4.5, "Hohenprießnitz": 6.7, "Noitzsch": 7.5, "Krippehna": 10.4, "Steubeln": 10.8, "Naundorf": 11.8, "Rödgen": 12.1, "Kämmereiforst": 12.5},
    "Löbnitz": {"Löbnitz": 8.4, "Roitzschjora": 6.8, "Reibitz": 9.7, "Sausedlitz": 11.1},
    "Muldestausee": {"Schwemsal": 4.7, "Brösa": 5.5, "Rösa": 7.3, "Krina": 9.5, "Plodda": 11.3, "Schmerz": 12.2, "Gossa": 12.9,
                     **_fern("Burgkemnitz,Friedersdorf,Gröbern,Mühlbeck,Muldenstein,Pouch,Schlaitz")},
    "Bad Schmiedeberg": {"Söllichau": 5.7, "Moschwig": 12.8, **_fern("Bad Schmiedeberg,Großwig,Korgau,Meuro,Ogkeln,Patzschwig,Pretzsch,Priesitz,Reinharz,Sackwitz,Scholis,Splau,Trebitz,Kleinzerbst,Österitz,Schnellin,Bösewig,Merkwitz")},
    "Gräfenhainichen": {"Tornau": 4.7, "Schköna": 10.8, "Hohenlubast": 12.0, **_fern("Gräfenhainichen,Buchholz,Jüdenberg,Mescheide,Möhlau,Strohwalde,Zschornewitz")},
    "Schönwölkau": {"Scholitz": 8.6, "Badrina": 8.9, "Lindenhayn": 10.3, "Wannewitz": 10.9, "Göritz": 11.1, "Gollmenz": 11.9, "Wölkau": 12.2,
                    **_fern("Boyda,Brinnis,Großwölkau,Kleinwölkau,Hohenroda,Luckowehna,Mocherwitz")},
    "Doberschütz": {"Wöllnau": 9.8, "Mörtitz": 10.8, "Mensdorf": 10.8, "Winkelmühle": 10.9, "Battaune": 12.1, **_fern("Doberschütz,Bunitz,Mölbitz,Paschwitz,Rote Jahne,Sprotta,Sprotta-Siedlung")},
}
# Ortsmitten in Sachsen (Wikidata), für die Hochwasserkarte
ORTSMITTE = {
    "Bad Düben": (51.5919, 12.5853), "Hammermühle": (51.6133, 12.5849), "Schnaditz": (51.5898, 12.5465), "Alaunwerk": (51.6081, 12.5509), "Wellaune": (51.5713, 12.5564),
    "Tiefensee": (51.5819, 12.5294), "Brösen": (51.5482, 12.5299), "Laußig": (51.5458, 12.6306), "Pristäblich": (51.5658, 12.6049), "Görschlitz": (51.578, 12.6499),
    "Durchwehna": (51.6204, 12.6621), "Authausen": (51.5917, 12.6789), "Kossa": (51.6167, 12.6833), "Gruna": (51.5283, 12.6183), "Pressel": (51.579, 12.7043),
    "Zschepplin": (51.5017, 12.6036), "Glaucha": (51.5512, 12.5828), "Hohenprießnitz": (51.5327, 12.5972), "Noitzsch": (51.527, 12.5549), "Löbnitz": (51.594, 12.464),
    "Roitzschjora": (51.5919, 12.4864), "Reibitz": (51.556, 12.4576), "Scholitz": (51.546, 12.4852), "Badrina": (51.5401, 12.4866), "Lindenhayn": (51.5171, 12.4973), "Wöllnau": (51.5436, 12.7035),
}
PLZEN = {"Bad Düben": ("04849",), "Laußig": ("04838", "04849"), "Zschepplin": ("04838",), "Löbnitz": ("04509",), "Muldestausee": ("06774",), "Bad Schmiedeberg": ("06905",),
         "Gräfenhainichen": ("06772", "06773", "06774"), "Schönwölkau": ("04509",), "Doberschütz": ("04838",)}
GEMEINDE = {teil: g for g, teile in ORTE.items() for teil in teile}
_wort = lambda namen: re.compile(r"\b(" + "|".join(sorted(map(re.escape, namen), key=len, reverse=True)) + r")\b")
_ORT, _TEIL = _wort(ORTE), _wort(GEMEINDE)
_IM_TEXT = re.compile(r"(?:Ortsteils?|OT|(?:" + "|".join(ORTE) + r"),?(?: -|-|/| \()?|[Hh]aus in|Wohnsiedlung von|Lagebeschreibung)\s*" + _TEIL.pattern)
_SCHREIBWEISEN = {"Dueben": "Düben", "Muldenstausee": "Muldestausee", "Laussig": "Laußig", "Loebnitz": "Löbnitz", "Grafenhainichen": "Gräfenhainichen"}


def _norm(t):
    for falsch, richtig in _SCHREIBWEISEN.items():
        t = t.replace(falsch, richtig)
    return t


def nachbarn(gemeinde):
    """Bad Düben und Laußig teilen sich die 04849 und werden in Portalen oft verwechselt."""
    return ("Bad Düben", "Laußig") if gemeinde in ("Bad Düben", "Laußig") else (gemeinde,)


def lage(t):
    """Adresse ('06774 Muldestausee OT Rösa') -> ort, plz und ortsteil. None: keine Gemeinde im Umkreis."""
    t = _norm(t or "")
    m = re.search(r"\b\d{5}\b", t)
    plz = m[0] if m else ""
    passt = lambda g: not plz or plz in PLZEN[g]
    g = next((n for n in _ORT.findall(t) if passt(n)), None)
    if not g and plz:  # '04838 Hohenprießnitz'
        g = next((GEMEINDE[n] for n in _TEIL.findall(t) if passt(GEMEINDE[n])), "Bad Düben" if plz == "04849" else None)
    if not g and t.strip() in GEMEINDE:
        g = GEMEINDE[t.strip()]
    if not g:
        return None
    teil = next((n for n in _TEIL.findall(t) if n in ORTE[g] and n != g), None)
    return dict(ort=g, plz=plz or (PLZEN[g][0] if len(PLZEN[g]) == 1 else ""), ortsteil=teil)


def ortsteil(titel, text="", gemeinde=None):
    """In der Überschrift zählt jeder Ortsteil, im Text nur Eindeutiges wie 'OT Hammermühle': Ein 'Gasthof Hammermühle' ist bloß in der Nähe."""
    erlaubt = lambda n: not gemeinde or GEMEINDE[n] in nachbarn(gemeinde)
    funde = [n for n in _TEIL.findall(_norm(titel or "")) if n not in ORTE] + [m[1] for m in _IM_TEXT.finditer(_norm(text or "")) if m[1] not in ORTE]
    return next(filter(erlaubt, funde), None)


def ortsname(gemeinde, teil):
    """'Laußig-Kossa', 'Muldestausee-Rösa' oder nur die Gemeinde"""
    return f"{GEMEINDE[teil]}-{teil}" if teil in GEMEINDE and teil not in ORTE else gemeinde


def entfernung(name):
    """km zu 'Laußig-Kossa' oder 'Löbnitz'. None bei Muldestausee und Schönwölkau: Sie bestehen nur aus Dörfern, ohne Ortsteil bleibt die Lage offen."""
    teil = next((n for n in GEMEINDE if name.endswith("-" + n) and name == ortsname("", n)), name)
    return ORTE.get(GEMEINDE.get(teil), {}).get(teil)


def luftlinie(breite, laenge, zu=MITTE):
    b, l = radians(breite - zu[0]), radians(laenge - zu[1])
    return 12742 * asin(sqrt(sin(b / 2) ** 2 + cos(radians(zu[0])) * cos(radians(breite)) * sin(l / 2) ** 2))


def drin(km):
    return km is not None and round(km) <= UMKREIS
