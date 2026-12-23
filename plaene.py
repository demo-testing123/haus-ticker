"""Geplante Bauvorhaben rund um Bad Düben und ihre Entfernung zu einem Haus.

Quelle: RAPIS, das Raumordnungskataster der Landesdirektion Sachsen (Datenlizenz Deutschland – Namensnennung 2.0,
https://www.govdata.de/dl-de/by-2-0). Das Land ergänzt die Bauleitplanung normalerweise jeden Dienstag.
Windgebiete stehen in windgebiete.json, weil RAPIS nur ein Bild davon hat, und zwar vom überholten ersten Entwurf.
Sachsen-Anhalt fehlt: Dort gibt es keinen offenen Dienst mit Bauleitplänen.
"""
import json
import os
import re
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from math import cos, hypot, radians
from pathlib import Path

from umkreis import MITTE

DIENST = "https://rapis.ipm-gis.de/arcgis/rest/services/"
WIND = Path(__file__).with_name("windgebiete.json")
ALLE_TAGE = 3          # so oft wird RAPIS gefragt, die Daten ändern sich wöchentlich
GRAD = .115            # halbe Höhe des Suchfensters, knapp 13 km
PLANUNG_JAHRE = 6      # ältere Verfahren sind meist längst gebaut oder eingeschlafen
IN_KRAFT_JAHRE = 5     # so lange wird nach einem Beschluss oft noch gebaut
# So weit weg ist ein Vorhaben für ein Haus noch von Belang (Meter)
REICHWEITE = dict(wind=3000, strasse=2000, kies=2000, energie=1500, solar=1500, gewerbe=1500, handel=1000, freizeit=1000, wohnen=700, sonst=700)

# Geprüfter Stand, den RAPIS noch nicht kennt: Aktennummer im Kataster -> Stand und Fundstelle
ERGAENZT = {
    3180122: dict(name="Ortsumgehung Wellaune (B 2)", stand="im Bau seit April 2026, Fertigstellung bis Dezember 2027 vorgesehen", datum="2026-04-18",
                  link="https://www.l-iz.de/melder/verkehrsmelder/2026/04/spatenstich-fuer-ortsumgehung-wellaune-654404"),
    3250132: dict(stand="beschlossen, gilt seit 27.11.2026", datum="2026-11-27", link="https://loebnitz-am-see.de/leben-wohnen/bauen-wohnen/rechtskraeftige-bebauungsplaene/"),
    **{nr: dict(stand="von der Stadt als Bebauungsplan veröffentlicht, vielleicht schon gebaut", link="https://www.bad-dueben.de/stadtentwicklung/stadtentwicklung/bebauungsplaene/")
       for nr in (3230096, 3220095, 3220016, 3210092, 3210174)},
}


def _tag(ms):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms, hours=2)).date().isoformat() if ms and ms > 0 else ""


def adresse(ebene):
    b, l = MITTE
    dl = GRAD / cos(radians(b))
    return DIENST + ebene + "/query?" + urllib.parse.urlencode(dict(
        where="1=1", geometry=f"{l - dl:.3f},{b - GRAD:.3f},{l + dl:.3f},{b + GRAD:.3f}", geometryType="esriGeometryEnvelope", inSR=4326, spatialRel="esriSpatialRelIntersects",
        outFields="*", returnGeometry="true", outSR=4326, maxAllowableOffset=.00005, geometryPrecision=5, f="json"))


def lesen(text):
    """Antwort des Dienstes -> Liste (Felder in Kleinbuchstaben, Form). Fehler meldet er mit Status 200."""
    d = json.loads(text)
    if "features" not in d:
        raise ValueError(f"RAPIS: {str(d.get('error'))[:100]}")
    ergebnis = []
    for f in d["features"]:
        g = f.get("geometry") or {}
        teile = g.get("rings") or g.get("paths") or ([[[g["x"], g["y"]]]] if "x" in g else [])
        if teile:
            ergebnis.append(({k.lower(): v.strip() if isinstance(v, str) else v for k, v in f["attributes"].items()}, dict(art="flaeche" if "rings" in g else "linie", teile=teile)))
    return ergebnis


ARTEN = [("solar", r"photovolta|solar|\bpva\b|\bpv-|sonnen(?:wiese|farm)|energiepark"), ("energie", r"biogas|wasserstoff|batterie|speicher|umspannwerk|kraftwerk|leitung"),
         ("handel", r"einzelhandel|\blidl\b|\bmarkt\b|discounter"), ("freizeit", r"ferien|erholung|freizeit|camping|\bhotel"),
         ("wohnen", r"wohn|einfamilien|mehrfamilien|bauerngut"), ("gewerbe", r"gewerbe|industrie|betriebsgel")]


def einordnen(name, plantyp=""):
    for art, muster in ARTEN:
        if re.search(muster, name, re.I):
            return art
    return {"W": "wohnen", "M": "wohnen", "SATZ": "wohnen", "G": "gewerbe"}.get(plantyp) or ("wohnen" if re.match(r"(?:Erg|Abr)Satz|(?:Ergänzungs|Klarstellungs|Einbeziehungs)", name) else "sonst")


def sauber(name):
    """'V-BPlan Laußig Solarpark Pressel' -> 'Laußig Solarpark Pressel'"""
    return re.sub(r"^(?:V-)?B-?Plan(?: Nr\. ?[\d.]+)? |^(?:Erg|Abr)Satz(?: Nr\. ?\d+ BauGB)? |^Ergänzungssatzung |^Klarstellungs- und Abrundungssatzung ", "", name).strip()


STAND = {"im Verfahren": "in Aufstellung", "RO konform": "Entwurf liegt vor", "RO konform mit Maßgaben": "Entwurf liegt vor, das Land verlangt Änderungen",
         "RO nicht konform": "Entwurf liegt vor, das Land hat Einwände", "genehmigt": "genehmigt", "rechtskräftig": "beschlossen, vielleicht schon gebaut"}


def _eintrag(a, form, art, name, stand, datum, **mehr):
    gemeinde = re.sub(r", Stadt$", "", a.get("gemeinde") or "")
    e = dict(id=str(a.get("rok_nr") or a.get("betriebsnu") or a["objectid"]), art=art, name=name, ort=gemeinde, teil=re.sub(r"^OT ", "", a.get("standort") or ""), stand=stand, datum=datum, form=form, **mehr)
    return {k: v for k, v in e.items() if v not in ("", None)}


def _verbinden(liste):
    """Ein Vorhaben mit mehreren Flächen oder Trassenstücken ist ein Eintrag."""
    nach_id = {}
    for e in liste:
        if e["id"] in nach_id:
            nach_id[e["id"]]["form"]["teile"] += e["form"]["teile"]
        else:
            nach_id[e["id"]] = e
    return list(nach_id.values())


def zusammenstellen(ebenen, heute):
    """ebenen: Name -> gelesene Merkmale. Ergebnis: Vorhaben, die noch etwas verändern können."""
    seit = lambda jahre: f"{int(heute[:4]) - jahre}{heute[4:]}"
    zuletzt = lambda a: max(_tag(a.get(f)) for f in ("dat_ro", "dat_genehm", "dat_bekann", "dat_antrag"))
    ha = lambda a: round((a.get("shape_area") or 0) / 1e4, 1) or None
    plan = lambda a, f: _eintrag(a, f, einordnen(a["name"], a.get("plantyp")), sauber(a["name"]), STAND.get(a.get("status"), a.get("status")), zuletzt(a), ha=ha(a))

    in_kraft = [plan(a, f) for a, f in ebenen["in_kraft"] if zuletzt(a) >= seit(IN_KRAFT_JAHRE)]
    planung = [plan(a, f) for a, f in ebenen["planung"] if zuletzt(a) >= seit(PLANUNG_JAHRE)]
    # derselbe Plan ist inzwischen beschlossen: gleiche Fläche, Beschluss nicht älter als der Entwurf
    beschlossen = [dict(datum=zuletzt(a), form=f) for a, f in ebenen["in_kraft"]]
    planung = list({(re.sub(r"\W", "", p["name"]), p.get("ort")): p for p in sorted(planung, key=lambda p: p["datum"])}.values())  # neuester Stand je Plan
    planung = [p for p in planung if not any(k["datum"] >= p["datum"] and abstand(*_mitte(p["form"]), k["form"]) == 0 for k in beschlossen)]
    strasse = [_eintrag(a, f, "strasse", a["name"], STAND.get(a.get("status"), a.get("status")), zuletzt(a)) for a, f in ebenen["strasse"] if (a.get("thema_det") or "").startswith("Bundes") or a.get("rok_nr") not in ERGAENZT]
    energie = [plan(a, f) | dict(art=einordnen(f"{a['name']} {a.get('thema_det')}") if einordnen(f"{a['name']} {a.get('thema_det')}") == "solar" else "energie")
               for a, f in ebenen["energie"] if zuletzt(a) >= seit(PLANUNG_JAHRE)]
    antraege = [a for a, _ in ebenen["kies_antrag"] if zuletzt(a) >= seit(PLANUNG_JAHRE) and a.get("status") not in ("genehmigt", "rechtskräftig")]
    kies = {}
    for a, f in ebenen["kies"]:
        if a.get("status") == "Aktiv" and _tag(a.get("bp_bis")) >= heute:
            e = kies.setdefault(a["name"], _eintrag(a, dict(f, teile=[]), "kies", a["name"], "", "", ha=0) | dict(ha=0, bis=""))
            e["form"]["teile"] += f["teile"]
            e["bis"], e["ha"] = max(e["bis"], _tag(a["bp_bis"])), max(e["ha"], ha(a) or 0)
    for e in kies.values():
        e["stand"] = f"Abbau genehmigt bis {e.pop('bis')[:4]}"
        for a in antraege:
            if e["name"].split(" ", 1)[1] in a["name"]:
                e["stand"] += ", Abschluss beantragt" if a.get("thema_det") == "Abschlussbetriebsplan" else ", Änderung beantragt"
    wind = json.loads(WIND.read_text("utf-8")) if WIND.exists() else dict(gebiete=[])
    windgebiete = [dict(art="wind", **{k: v for k, v in wind.items() if k in ("stand", "datum", "link")}, **g) for g in wind["gebiete"]]
    alle = windgebiete + _verbinden(strasse) + _verbinden(planung + in_kraft + energie) + list(kies.values())
    for e in alle:
        e.update(ERGAENZT.get(int(e["id"]) if e["id"].isdigit() else None, {}))
    return alle


def _mitte(form):
    p = max(form["teile"], key=len)
    x, y = [q[0] for q in p], [q[1] for q in p]
    return (min(y) + max(y)) / 2, (min(x) + max(x)) / 2


def abstand(breite, laenge, form):
    """Meter bis zum Rand des Vorhabens, 0 mitten darin. Dieselbe Rechnung steht in docs/app.js."""
    mx, my = 111320 * cos(radians(breite)), 111320
    innen, nah = False, 1e9
    for teil in form["teile"]:
        p = [((x - laenge) * mx, (y - breite) * my) for x, y in teil]
        if len(p) == 1:
            nah = min(nah, hypot(*p[0]))
        for (x1, y1), (x2, y2) in zip(p, p[1:]):
            dx, dy = x2 - x1, y2 - y1
            t = max(0, min(1, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy or 1)))
            nah = min(nah, hypot(x1 + t * dx, y1 + t * dy))
            if form["art"] == "flaeche" and (y1 > 0) != (y2 > 0) and x1 - y1 * dx / dy > 0:
                innen = not innen
    return 0 if innen else nah


def runden(m):
    """Grob genug, dass sich aus mehreren Entfernungen keine Adresse zurückrechnen lässt."""
    return 0 if m < 1 else max(100, round(m / 100) * 100) if m < 1000 else round(m / 500) * 500


def nahe(liste, breite, laenge, zugabe=0):
    """[[id, Meter], …], das Nächste zuerst"""
    funde = [(abstand(breite, laenge, e["form"]), e) for e in liste]
    return [[e["id"], runden(m)] for m, e in sorted(funde, key=lambda f: f[0]) if m <= REICHWEITE[e["art"]] + zugabe]


EBENEN = dict(planung=["RO_BPLAN_Planung/MapServer/0"], in_kraft=["RO_BPLAN_in_Kraft/MapServer/0"], strasse=["PL_Strassennetz_Planung/MapServer/0"],
              energie=["RO_Energieversorgung/MapServer/4", "RO_Energieversorgung/MapServer/5"], kies=["RO_Bergbau/MapServer/1", "RO_Bergbau/MapServer/2"], kies_antrag=["RO_Bergbau/MapServer/0"])


def erneuern(holen, datei, heute=None):
    """Alle paar Tage neu abrufen. Klappt das nicht ganz, bleibt der alte Stand mit seinem Datum stehen."""
    heute = heute or date.today().isoformat()
    alt = json.loads(datei.read_text("utf-8")) if datei.exists() else dict(abruf="", vorhaben=[])
    if not os.environ.get("PLAENE_NEU") and alt["abruf"] and date.fromisoformat(heute) - date.fromisoformat(alt["abruf"]) < timedelta(days=ALLE_TAGE):
        return alt["vorhaben"]
    try:
        vorhaben = zusammenstellen({n: [x for e in pfade for x in lesen(holen(adresse(e)))] for n, pfade in EBENEN.items()}, heute)
        if len(vorhaben) < len(alt["vorhaben"]) / 2:
            raise ValueError(f"nur {len(vorhaben)} statt {len(alt['vorhaben'])} Vorhaben, das ist verdächtig wenig")
    except Exception as f:
        print("    Bauvorhaben nicht erneuert:", str(f)[:140])
        return alt["vorhaben"]
    datei.write_text(json.dumps(dict(abruf=heute, reichweite=REICHWEITE, vorhaben=vorhaben), ensure_ascii=False, separators=(",", ":")).replace('{"id"', '\n{"id"'), "utf-8", newline="\n")
    print(f"    {len(vorhaben)} Bauvorhaben im Umkreis")
    return vorhaben
