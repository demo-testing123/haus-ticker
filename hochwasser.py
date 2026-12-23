"""Hochwasserlage eines Hauses nach den amtlichen Karten Sachsens (hochwasser.bin, gebaut von hochwasserkarte.py).

Gespeichert und veröffentlicht wird nur das Ergebnis, nie die Koordinate.
"""
import zlib
from functools import lru_cache
from math import cos, hypot, radians
from pathlib import Path

DATEI = Path(__file__).parent / "hochwasser.bin"
STAND = "2026-12"                                      # Abruf der Karten; nach dem Neubau ändern, dann wird jedes Haus neu geprüft
WEST, SUED, OST = 12.415, 51.485, 12.755                 # Umkreis von knapp 12 km um Bad Düben
BREITE, HOEHE = 4096, 2578                                # Bildpunkte, je rund 6 x 9 m
NORD = SUED + HOEHE * (OST - WEST) / BREITE               # gleiches Seitenverhältnis, sonst dehnt der Kartendienst den Ausschnitt
TIEFEN = ["bis 0,5 m", "0,5 bis 1 m", "1 bis 2 m", "2 bis 4 m", "über 4 m"]
HAEUFIG, EXTREM, FESTGESETZT, FLUT2002, FLUT2013 = 1, 2, 4, 8, 16


@lru_cache(1)
def _karte():
    roh = zlib.decompress(DATEI.read_bytes())
    return roh[:BREITE * HOEHE], roh[BREITE * HOEHE:]


def _umgebung(breite, laenge, meter):
    """Höchste Tiefenstufe (0 bis 10, ab 6 ohne Deichschutz) und alle Merkmale im Kreis"""
    tiefe, merkmale = _karte()
    mx, my = (OST - WEST) / BREITE * 111320 * cos(radians(breite)), (NORD - SUED) / HOEHE * 111320
    x, y = (laenge - WEST) / (OST - WEST) * BREITE, (NORD - breite) / (NORD - SUED) * HOEHE
    if not (0 <= x < BREITE and 0 <= y < HOEHE):
        return None
    t = m = 0
    for j in range(max(0, int(y - meter / my)), min(HOEHE, int(y + meter / my) + 1)):
        for i in range(max(0, int(x - meter / mx)), min(BREITE, int(x + meter / mx) + 1)):
            if hypot((i + .5 - x) * mx, (j + .5 - y) * my) <= meter or (i, j) == (int(x), int(y)):
                t, m = max(t, tiefe[j * BREITE + i]), m | merkmale[j * BREITE + i]
    return t, m


def _stufe(t, m):
    """hoch: rechnerisch alle 100 Jahre überflutet. deich: nur trocken, solange der Schutz hält. selten: nur bei Extremhochwasser."""
    return "hoch" if t > 5 or m & FESTGESETZT else "deich" if t else "selten" if m & EXTREM else "frei"


RANG = ["frei", "selten", "deich", "hoch"]


def pruefen(breite, laenge, genau):
    """Lage am Haus selbst, dazu die nächste Entfernung in Metern, ab der es schlechter wird.

    genau: Die Anzeige nennt die Adresse. Sonst stimmt der Punkt nur ungefähr.
    """
    hier = _umgebung(breite, laenge, 0)
    if hier is None:
        return None
    t, m = hier
    e = dict(stufe=_stufe(t, m), genau=genau)
    if t:
        e["tiefe"] = TIEFEN[(t - 1) % 5]
    if m & HAEUFIG:
        e["haeufig"] = True
    jahre = [j for bit, j in ((FLUT2002, 2002), (FLUT2013, 2013)) if m & bit]
    if jahre:
        e["jahre"] = jahre
    for meter in (25, 100) if genau else (300,):
        rund = _stufe(*_umgebung(breite, laenge, meter))
        if RANG.index(rund) > max(1, RANG.index(e["stufe"])):  # Extremhochwasser nebenan ist keine Meldung wert
            e.update(nahe=meter, nahe_stufe=rund)
            break
    return e


def im_ort(breite, laenge, meter=700):
    """Liegen Teile des Ortes in einem Gebiet, das alle 100 Jahre oder bei Deichbruch überflutet wird?"""
    u = _umgebung(breite, laenge, meter)
    return u and dict(stufe="ort", betroffen=_stufe(*u) in ("hoch", "deich"))
