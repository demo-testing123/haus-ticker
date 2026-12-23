"""Baut hochwasser.bin: amtliche Hochwasserkarten Sachsens (LfULG) als Raster für den Umkreis von Bad Düben.

Einmal im Jahr von Hand starten (braucht numpy und Pillow): python hochwasserkarte.py
Der Ticker selbst liest nur die fertige Datei und fragt den Kartendienst nie ab.
"""
import io
import json
import time
import urllib.parse
import urllib.request
import zlib

import numpy as np
from PIL import Image

from hochwasser import BREITE, DATEI, HOEHE, NORD, OST, SUED, TIEFEN, WEST

DIENST = "https://luis.sachsen.de/arcgis/rest/services/wasser/"
STUFEN = ["0-0,5 m", "> 0,5-1,0 m", "> 1,0-2,0 m", "> 2,0-4,0 m", "> 4,0 m"]


def flaeche(dienst, ebene, bedingung="1=1"):
    """True, wo die Ebene eine Fläche hat: schwarz auf durchsichtig zeichnen lassen und die Deckkraft lesen."""
    symbol = dict(type="esriSFS", style="esriSFSSolid", color=[0, 0, 0, 255], outline=None)
    zeichnung = [dict(id=1, source=dict(type="mapLayer", mapLayerId=ebene), definitionExpression=bedingung, drawingInfo=dict(renderer=dict(type="simple", symbol=symbol)))]
    frage = dict(bbox=f"{WEST},{SUED},{OST},{NORD}", bboxSR=4326, imageSR=4326, size=f"{BREITE},{HOEHE}", dpi=96, format="png32", transparent="true", f="image", dynamicLayers=json.dumps(zeichnung))
    anfrage = urllib.request.Request(DIENST + dienst + "/MapServer/export", data=urllib.parse.urlencode(frage).encode(), headers={"User-Agent": "Mozilla/5.0 (compatible; HausTicker/1.0)"})
    with urllib.request.urlopen(anfrage, timeout=120) as a:
        bild = Image.open(io.BytesIO(a.read())).convert("RGBA")
    assert bild.size == (BREITE, HOEHE), bild.size
    time.sleep(1.5)
    f = np.asarray(bild)[:, :, 3] > 127
    print(f"{dienst} {ebene} {bedingung}: {f.mean():.2%}", flush=True)
    return f


def main():
    tiefe, merkmale = np.zeros((HOEHE, BREITE), np.uint8), np.zeros((HOEHE, BREITE), np.uint8)
    for schutz, versatz in (("ja", 0), ("nein", len(TIEFEN))):  # ungeschützt überschreibt geschützt
        for n, stufe in enumerate(STUFEN, 1):
            tiefe[flaeche("hochwassergefaehrdung", 8, f"HWS='{schutz}' AND WT_KLASSIF='{stufe}'")] = n + versatz
    for bit, (dienst, ebene, bedingung) in enumerate([("hochwassergefaehrdung", 6, "HWS='nein'"), ("hochwassergefaehrdung", 10, "1=1"), ("ueg_uegef", 1, "1=1"),
                                                      ("hochwasserereignisse_uefl", 1, "1=1"), ("hochwasserereignisse_uefl", 0, "1=1")]):
        merkmale[flaeche(dienst, ebene, bedingung)] |= 1 << bit
    DATEI.write_bytes(zlib.compress(tiefe.tobytes() + merkmale.tobytes(), 9))
    print(DATEI.name, DATEI.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
