"""Holt alle Quellen, sortiert Neubau aus, führt Dubletten zusammen und schreibt docs/data/haeuser.json."""
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import bestand
import heizung
import hochwasser
import plaene
from quellen import KUNSTTITEL, NUR_LINK, QUELLEN, RANG, details
from robots import erlaubt
from umkreis import GEMEINDE, ORTSMITTE, UMKREIS, drin, entfernung, luftlinie, nachbarn, ortsname, ortsteil

ZIEL = Path(__file__).parent / "docs" / "data" / "haeuser.json"
KENNUNG = "Mozilla/5.0 (compatible; HausTicker/1.0)"
PAUSE = 2.5            # Sekunden zwischen zwei Abrufen beim selben Anbieter
MAX_DETAILS = 25       # neue Exposés je Lauf
LINK_TAGE = 10         # so lange gilt eine Anzeige weiter, wenn ihre Quelle gerade nicht lesbar ist
SAMMEL_TAGE = 2        # Sammelsuchen zeigen wechselnde Ausschnitte: erst nach zwei Tagen ohne Fund ist eine Anzeige dort weg
VERSCHWUNDEN_TAGE = 45 # so lange bleibt ein verschwundenes Haus sichtbar


KEINE_HAEUSER = re.compile(r"\b(?:ferien|eigentums)wohnung|\bloft\b|baugrundstück", re.I)  # stehen in manchen Portalen unter "Haus"
ZWISCHEN = os.environ.get("HAUSTICKER_ZWISCHENSPEICHER")


class Gesperrt(Exception):
    pass


class Netz:
    def __init__(self):
        self.robots, self.zuletzt = {}, {}

    def _roh(self, url, daten=None):
        kopf = {"User-Agent": KENNUNG, "Accept-Language": "de-DE,de;q=0.9", "Accept": "text/html,*/*;q=0.8", "Accept-Encoding": "gzip"}
        if daten:
            daten = urllib.parse.urlencode(daten).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=daten, headers=kopf), timeout=40) as a:
            b = a.read()
            if a.headers.get("Content-Encoding") == "gzip":
                b = gzip.decompress(b)
            zs = a.headers.get_content_charset() or "utf-8"
            return b.decode(zs, "replace")

    def holen(self, url, daten=None):
        if ZWISCHEN:  # nur für die Entwicklung: Seiten einmal holen, danach von der Platte lesen
            datei = Path(ZWISCHEN) / (hashlib.sha1(url.encode()).hexdigest() + ".html")
            if datei.exists():
                return datei.read_text("utf-8")
            seite = self._holen(url, daten)
            datei.write_text(seite, "utf-8")
            return seite
        return self._holen(url, daten)

    def _holen(self, url, daten=None):
        t = urllib.parse.urlsplit(url)
        wirt = f"{t.scheme}://{t.netloc}"
        if wirt not in self.robots:
            try:
                self.robots[wirt] = self._roh(wirt + "/robots.txt")
            except urllib.error.HTTPError as f:
                if f.code in (401, 403) or f.code >= 500:
                    raise Gesperrt(f"robots.txt nicht zugänglich ({f.code})")
                self.robots[wirt] = ""
        if not erlaubt(self.robots[wirt], url):
            raise Gesperrt("laut robots.txt nicht erlaubt")
        warten = PAUSE - (time.monotonic() - self.zuletzt.get(wirt, -99))
        if warten > 0:
            time.sleep(warten)
        try:
            try:
                return self._roh(url, daten)
            except urllib.error.HTTPError as f:
                if f.code < 500:
                    raise
                time.sleep(2 * PAUSE)  # Server kurz überlastet: ein zweiter Versuch
                return self._roh(url, daten)
        except urllib.error.HTTPError as f:
            if f.code in (401, 403, 428, 429):
                raise Gesperrt(f"Anbieter lehnt den Abruf ab ({f.code})")
            raise
        finally:
            self.zuletzt[wirt] = time.monotonic()


# ---------- Dubletten ----------
def _nah(a, b, anteil, fest=0):
    return a and b and abs(a - b) <= max(fest, anteil * max(a, b))


def _titel(h):
    return re.sub(r"ab mtl.*|[^a-zäöüß0-9 ]", "", (h["titel"] or "").lower()).strip()


def _textstuecke(h):
    if "_stuecke" not in h:
        w = re.findall(r"\w+", (h["text"] or "").lower())
        h["_stuecke"] = {tuple(w[i:i + 6]) for i in range(len(w) - 5)}
    return h["_stuecke"]


def gleich(a, b):
    if a["url"] == b["url"]:
        return True
    if b["ort"] not in nachbarn(a["ort"]):
        return False
    if a.get("az") and b.get("az"):  # gleiches Aktenzeichen beim Amtsgericht
        return a["az"] == b["az"]
    fl, gr, pr = (_nah(a["wohnflaeche"], b["wohnflaeche"], .01, 1), _nah(a["grundstueck"], b["grundstueck"], .01, 1), _nah(a["preis"], b["preis"], .005))
    if a["wohnflaeche"] and b["wohnflaeche"] and not fl:
        return False
    ta, tb = _titel(a), _titel(b)
    aehnlich = bool(ta and tb) and SequenceMatcher(None, ta, tb).ratio() > .72
    zi = not (a["zimmer"] and b["zimmer"]) or a["zimmer"] == b["zimmer"]
    if fl and pr:
        return True
    if a["preis"] and a["preis"] == b["preis"] and zi and (len(_textstuecke(a) & _textstuecke(b)) >= 4 or KUNSTTITEL.search(a["titel"]) or KUNSTTITEL.search(b["titel"])):
        return True  # Sammelsuchen lassen oft Fläche und Titel weg: gleicher Preis und gleicher Wortlaut
    if fl and zi and a["ortsteil"] and a["ortsteil"] == b["ortsteil"] and _nah(a["preis"], b["preis"], .1):
        return True  # dasselbe Haus zum alten und zum neuen Preis
    # wortgleiche, ausreichend lange Überschrift und kein Widerspruch beim Preis
    if ta == tb and len(ta) > 25 and (pr or not (a["preis"] and b["preis"])):
        return True
    if fl and gr and (zi or aehnlich):
        return True
    return aehnlich and (pr or fl) and not (a["preis"] and b["preis"] and not _nah(a["preis"], b["preis"], .25))


def wasserlage(g, ort, teil):
    """Hochwasserlage aus der genauesten Angabe: Adresse, sonst ungefährer Punkt, sonst nur der Ort. None in Sachsen-Anhalt, dort gibt es keine freie Karte."""
    if any(h["plz"].startswith("06") for h in g) or GEMEINDE.get(teil, ort) in ("Muldestausee", "Gräfenhainichen", "Bad Schmiedeberg"):
        return None
    aus_expose = sorted((h["wasser"] for h in g if h.get("wasser")), key=lambda w: not w["genau"])
    genau = next((w for w in aus_expose if w["genau"]), None)
    mitte = ORTSMITTE.get(teil or ort)
    if genau or not mitte:
        return genau
    for h in g:
        if h["punkt"] and luftlinie(*h["punkt"], mitte) < 4:  # sonst passt der Punkt nicht zum genannten Ort
            return hochwasser.pruefen(*h["punkt"], genau=any(x["adresse"] for x in g))
    return aus_expose[0] if aus_expose else hochwasser.im_ort(*mitte)


def baulage(g, ort, teil, vorhaben):
    """Geplante Vorhaben in der Nähe. genau: True = Adresse bekannt, False = ungefährer Punkt, None = nur ab Ortsmitte gemessen. Ohne Pläne oder in Sachsen-Anhalt None."""
    mitte = ORTSMITTE.get(teil or ort)
    if not vorhaben or any(h["plz"].startswith("06") for h in g):
        return None
    aus_expose = next((h["bau"] for h in g if h.get("bau") and h["bau"]["genau"]), None)
    if aus_expose or not mitte:
        return aus_expose
    for h in g:
        if h["punkt"] and luftlinie(*h["punkt"], mitte) < 4:
            return dict(genau=any(x["adresse"] for x in g), nahe=plaene.nahe(vorhaben, *h["punkt"]))
    return dict(genau=None, nahe=plaene.nahe(vorhaben, *mitte, zugabe=1000 if (teil or ort) == "Bad Düben" else 300))  # die Stadt ist größer als die Dörfer


def zusammenfuehren(treffer, vorhaben=()):
    gruppen = []
    for h in sorted(treffer, key=lambda h: RANG[h["quelle"]]):
        passend = [g for g in gruppen if any(gleich(h, x) for x in g)]
        if passend:
            passend[0].append(h)
            for g in passend[1:]:
                passend[0].extend(g)
                gruppen.remove(g)
        else:
            gruppen.append([h])
    ergebnis = []
    for g in gruppen:
        g.sort(key=lambda h: RANG[h["quelle"]])
        e = dict(g[0])
        for feld in ("preis", "wohnflaeche", "grundstueck", "zimmer", "bauzustand", "energieklasse", "typ", "versteigerung"):
            e[feld] = next((h.get(feld) for h in g if h.get(feld)), None)
        belegt = next((h["baujahr"] for h in g if h.get("baujahr_belegt")), None)
        e["baujahr"] = belegt or next((h["baujahr"] for h in g if h["baujahr"]), None)
        e["baujahr_belegt"] = bool(belegt)
        e["titel"] = next((h["titel"] for h in g if not KUNSTTITEL.search(h["titel"])), None)
        e["text"] = " . ".join(dict.fromkeys(f"{h['titel']} {h['text']} {h.get('beschreibung', '')}" for h in g))
        e["zustand"] = bestand.zustand([x for h in g for x in (h["bauzustand"], h.get("zustand"), h.get("sanierung"))], e["text"])
        reserviert = any(re.match(r"\W*reserviert\b", h["titel"], re.I) for h in g)
        e["hinweise"] = list(dict.fromkeys(["reserviert"] * reserviert + bestand.haken(e["text"]) + [w for h in g for w in h.get("hinweise") or []]))
        e["provision"] = next((h["provision"] for h in g if h.get("provision") is not None), None)
        e["heizung"] = list(dict.fromkeys([a for h in g for a in h.get("heizung") or []] + heizung.erkennen(e["text"])))
        e["bilder"] = list(dict.fromkeys(h["bild"] for h in sorted(g, key=lambda h: h["quelle"] != "immowelt")  # Immowelt liefert passende Größen
                                          if h.get("bild")))[:3]
        e["fotos"] = max((h["fotos"] for h in g), key=len)
        # Sammelsuchen verwechseln Bad Düben und Laußig (beide 04849), darum zählen zuerst Makler, Immowelt und Sparkasse
        gemeinde = next((h["ort"] for h in g if RANG[h["quelle"]] <= RANG["sparkasse"]), None) or next((h["ort"] for h in g if h["ort"] != "Bad Düben"), "Bad Düben")
        teil = next((h["ortsteil"] for h in g if h.get("ortsteil") and GEMEINDE[h["ortsteil"]] in nachbarn(gemeinde)), None) or ortsteil("", e["text"], gemeinde)
        e["ort"] = ortsname(gemeinde, teil)
        e["wasser"], e["bau"] = wasserlage(g, gemeinde, teil), baulage(g, gemeinde, teil, vorhaben)
        funde = [h.get("ausstattung") or {} for h in g] + [bestand.ausstattung(e["text"])]
        e["ausstattung"] = {k: any(f.get(k) for f in funde) for k in ("fussboden", "solar", "keller") if any(k in f for f in funde)}
        e["titel"] = e["titel"] or f"{bestand.art(dict(e, titel=g[0]['titel']))} in {teil or gemeinde}"
        e["km"] = entfernung(e["ort"])
        if not teil and gemeinde != "Bad Düben":  # ohne Ortsteil hilft die Koordinate
            e["km"] = next((h["km"] for h in g if h.get("km") is not None), e["km"])
        firmen = {}
        for h in g:
            for f in h["anbieter"]:
                firmen.setdefault(re.sub(r"[^a-z]", "", f.lower())[:11], f)
        e["anbieter"] = list(firmen.values())
        e["eingestellt"] = min((h["eingestellt"] for h in g if h["eingestellt"]), default=None)
        links = {}
        for h in g:
            if h["url"] not in links.values():  # meinestadt.de verlinkt direkt auf Immowelt
                links.setdefault(h["quelle"], h["url"])
        e["links"] = [dict(quelle=q, url=u) for q, u in links.items()]
        e["alle_urls"] = sorted({h["url"] for h in g})
        ergebnis.append(e)
    return ergebnis


# ---------- Ablauf ----------
def quelle_lesen(netz, q):
    s = dict(id=q["id"], name=q["name"], art=q["art"], start=q["start"], ok=False, anzahl=0, hinweis="")
    gefunden, fehler = {}, []
    for nummer, abruf in enumerate(q["abrufe"]):
        url, daten = abruf if isinstance(abruf, tuple) else (abruf, None)
        try:
            seite = netz.holen(url, daten)
            neu = {h["url"]: h for h in q["leser"](seite)}
            s["ok"] = True
            for u, h in neu.items():
                gefunden.setdefault(u, h)
            if "seiten" in q and nummer + 1 >= q["seiten"](seite):
                break  # letzte Seite erreicht
        except urllib.error.HTTPError as f:
            if f.code == 404 and nummer and re.search(r"page|seite", url):
                break  # Seite gibt es nicht mehr, die Liste ist kürzer geworden
            fehler.append(str(f))
        except Exception as f:  # eine kaputte Quelle darf den Ticker nicht anhalten
            fehler.append(str(f) or type(f).__name__)
            if isinstance(f, Gesperrt) or len(fehler) > 1 and isinstance(f, (urllib.error.URLError, TimeoutError)):
                break  # gesperrt oder Server antwortet nicht: nicht jede weitere Seite abwarten
    s["anzahl"] = len(gefunden)
    if fehler:
        s["hinweis"] = fehler[0][:140]
    elif not gefunden and not q.get("leer_ok"):
        s["ok"], s["hinweis"] = False, "keine Treffer gelesen, Seitenaufbau vielleicht geändert"
    s["vollstaendig"] = s["ok"] and not fehler
    gefunden = {u: h for u, h in gefunden.items() if not KEINE_HAEUSER.search(h["titel"]) or "haus" in h["titel"].lower()}
    for h in gefunden.values():
        h["quelle"] = q["id"]
        h["ortsteil"] = h["ortsteil"] or ortsteil(h["titel"], h["text"], h["ort"])
        h["baujahr"] = h["baujahr"] or bestand.baujahr_aus_text(f"{h['titel']} {h['text']}")
    return list(gefunden.values()), s


def abrufen(netz):
    """Verschiedene Anbieter gleichzeitig, beim selben Anbieter nacheinander und mit Pause."""
    with ThreadPoolExecutor(len(QUELLEN)) as pool:
        ergebnisse = list(pool.map(lambda q: quelle_lesen(netz, q), QUELLEN))
    for _, s in ergebnisse:
        print(f"{'ok ' if s['ok'] else 'AUS'} {s['name']:30} {s['anzahl']:3}  {s['hinweis']}")
    return [h for t, _ in ergebnisse for h in t], [s for _, s in ergebnisse]


def zu_weit(h):
    km = entfernung(ortsname(h["ort"], h["ortsteil"]))
    return km is not None and not drin(km)


def vollstaendig(url, d, plankennung=None):
    """Ältere Einträge ohne die neuen Angaben werden einmal nachgelesen, Anzeigen mit Adresse auch, wenn neue Bauvorhaben dazukommen: Die Adresse speichern wir nicht."""
    if plankennung and d.get("wasser") and d.get("plan") != plankennung:
        return False
    return "ausstattung" in d and ("kleinanzeigen.de" not in url or d.get("karte") == hochwasser.STAND)


def exposes_ergaenzen(netz, treffer, speicher, vorhaben=()):
    """Baujahr und Grundstück aus Exposés nachladen: nur wo erlaubt, nur einmal je Anzeige, nicht für erkannten Neubau."""
    kennung = hashlib.sha1(" ".join(sorted(v["id"] for v in vorhaben)).encode()).hexdigest()[:8] if vorhaben else None

    def laden(quelle):
        offen = [h for h in treffer if h["quelle"] == quelle and not vollstaendig(h["url"], speicher.get(h["url"], {}), kennung) and not zu_weit(h) and bestand.einordnen(h)[0] != "neubau"]
        for h in offen[:MAX_DETAILS]:
            try:
                d = details(h["url"], netz.holen(h["url"]))
                punkt = d.pop("punkt")  # gespeichert wird nur das Ergebnis
                speicher[h["url"]] = dict(d, karte=hochwasser.STAND, wasser=hochwasser.pruefen(*punkt) if punkt else None,
                                          **(dict(plan=kennung, bau=dict(genau=punkt[2], nahe=plaene.nahe(vorhaben, *punkt[:2]))) if punkt and vorhaben else {}))
            except Gesperrt as f:
                print("    Exposés gesperrt:", quelle, f)
                break
            except Exception as f:
                print("    Exposé nicht lesbar:", h["url"][:90], f)
        return min(len(offen), MAX_DETAILS)

    quellen = ("reichenbach", "fn", "prill", "willuhn", "sparkasse", "kleinanzeigen", "ohnemakler", "engel", "regio24")
    with ThreadPoolExecutor(len(quellen)) as pool:
        print(f"    {sum(pool.map(laden, quellen))} neue Exposés gelesen")
    for h in treffer:
        d = speicher.get(h["url"])
        if not d:
            continue
        h["baujahr_belegt"] = bool(d.get("baujahr"))
        h["baujahr"] = d.get("baujahr") or h["baujahr"] or d.get("baujahr_text") or bestand.baujahr_aus_text(d.get("beschreibung"))
        h["grundstueck"] = h["grundstueck"] or d.get("grundstueck")
        h["wohnflaeche"] = h["wohnflaeche"] or d.get("wohnflaeche")
        h["typ"] = h["typ"] or d.get("haustyp") or ""
        h["zustand"] = d.get("zustand")
        h["fotos"] = h["fotos"] or d.get("fotos") or []
        h["heizung"] = d.get("heizung")
        h["ortsteil"] = h["ortsteil"] or d.get("ortsteil")
        h["beschreibung"] = d.get("beschreibung", "")
        h["ausstattung"], h["wasser"] = d.get("ausstattung"), d.get("wasser")
        h["bau"] = d.get("bau")
        h["hinweise"], h["sanierung"], h["provision"] = d.get("hinweise"), d.get("sanierung"), d.get("provision")
        if h["provision"] is None and d.get("provision_euro") and h["preis"]:
            h["provision"] = round(100 * d["provision_euro"] / h["preis"], 2)


def genauer(neu, vorher):
    """Die genauere Lage gewinnt, bei gleicher Genauigkeit die neue."""
    return max((neu, vorher), key=lambda w: -1 if not w else {True: 2, False: 1}.get(w.get("genau"), 0))


def fortschreiben(gruppen, alt, stand, jetzt):
    """Mit dem letzten Stand abgleichen: Entdeckungsdatum, Preisverlauf, verschwundene Häuser."""
    heute = jetzt[:10]
    erstlauf = not alt.get("haeuser")
    bekannt = {u: h for h in alt.get("haeuser", []) for u in h["alle_urls"]}
    benutzt, liste = set(), []
    voll = {s["id"] for s in stand if s["vollstaendig"]}
    sammel = {s["id"] for s in stand if s.get("art", "").startswith("Sammelsuche")}
    vor_tagen = lambda n: (date.fromisoformat(heute) - timedelta(days=n)).isoformat()

    def noch_gueltig(link):
        """Quelle diesmal nicht lesbar oder eine Sammelsuche, die Anzeige dort aber vor Kurzem noch gesehen."""
        tage = LINK_TAGE if link["quelle"] not in voll else SAMMEL_TAGE if link["quelle"] in sammel else None
        return tage is not None and link.get("gesehen", "") >= vor_tagen(tage)

    for g in gruppen:
        vor = next((bekannt[u] for u in g["alle_urls"] if u in bekannt and bekannt[u]["id"] not in benutzt), None)
        if vor:
            benutzt.add(vor["id"])
            for feld in ("baujahr", "grundstueck", "wohnflaeche", "zimmer"):  # Angaben aus gerade gesperrten Quellen behalten
                g[feld] = g[feld] or vor[feld]
            for feld in ("heizung", "bilder", "fotos"):
                g[feld] = g[feld] or vor.get(feld) or []
            if any(l["quelle"] not in voll and noch_gueltig(l) for l in vor["links"]):
                g["hinweise"] = list(dict.fromkeys(g["hinweise"] + vor.get("hinweise", [])))
                g["zustand"] = g["zustand"] or vor.get("zustand")
                g["ausstattung"] = {**(vor.get("ausstattung") or {}), **g["ausstattung"]}
                g["provision"] = vor.get("provision") if g["provision"] is None else g["provision"]
            g["wasser"], g["bau"] = genauer(g["wasser"], vor.get("wasser")), genauer(g["bau"], vor.get("bau"))
            if g["ort"] == "Bad Düben" or g["km"] is None:
                g["ort"], g["km"] = vor["ort"], vor.get("km", entfernung(vor["ort"]))
        if g["zimmer"] and g["wohnflaeche"] and g["wohnflaeche"] / g["zimmer"] > 100:
            g["zimmer"] = None  # Platzhalter im Portal, etwa 1 Zimmer auf 350 m²
        links = [dict(l, gesehen=heute) for l in g["links"]]
        da = {l["quelle"] for l in links}
        links += [l for l in (vor["links"] if vor else []) if l["quelle"] not in da and noch_gueltig(l)]
        links.sort(key=lambda l: RANG[l["quelle"]])
        status, grund = bestand.einordnen(g)
        if g["km"] is None and status != "neubau":
            status, grund = "unklar", f"Ortsteil nicht genannt, vielleicht weiter als {UMKREIS} km entfernt"
        h = dict(
            id=vor["id"] if vor else hashlib.sha1(g["alle_urls"][0].encode()).hexdigest()[:10],
            titel=re.sub(r"[\s!–-]*\bab mtl\..*", "", g["titel"], flags=re.I).strip(), art=bestand.art(g), status=status, grund=grund, preis=g["preis"], wohnflaeche=g["wohnflaeche"],
            grundstueck=g["grundstueck"], zimmer=g["zimmer"], baujahr=g["baujahr"] if status == "bestand" else None, energieklasse=g["energieklasse"] or None, heizung=g["heizung"] if status != "neubau" else [], bilder=g["bilder"], fotos=g["fotos"] if status != "neubau" else [],
            zustand=g["zustand"], hinweise=g["hinweise"] if status != "neubau" else [], ausstattung=g["ausstattung"] if status != "neubau" else {}, wasser=g["wasser"] if status != "neubau" else None, bau=g["bau"] if status != "neubau" else None, provision=g["provision"], versteigerung=g.get("versteigerung"), plz=g["plz"], ort=g["ort"], km=None if g["km"] is None else round(g["km"]), anbieter=[re.split(r" - | in Vertretung| Inh\. ", f)[0].strip() for f in g["anbieter"]] or (vor["anbieter"] if vor else []), links=links,
            alle_urls=sorted(set(g["alle_urls"]) | set(vor["alle_urls"] if vor else [])),
            eingestellt=min((d for d in (g["eingestellt"], vor and vor["eingestellt"]) if d), default=None),
            entdeckt=vor["entdeckt"] if vor else (None if erstlauf else jetzt), zuletzt=jetzt, weg=None,
            preise=list(vor["preise"]) if vor else [])
        if h["preis"] and (not h["preise"] or h["preise"][-1]["preis"] != h["preis"]):
            h["preise"].append(dict(datum=heute, preis=h["preis"]))
        liste.append(h)
    grenze = vor_tagen(VERSCHWUNDEN_TAGE)
    for h in alt.get("haeuser", []):
        if h["id"] in benutzt:
            continue
        if not h["weg"] and not any(noch_gueltig(l) for l in h["links"]):
            h["weg"] = heute
        if not h["weg"] or (h["status"] == "bestand" and h["weg"] >= grenze):
            liste.append(h)
    liste.sort(key=lambda h: (h["eingestellt"] or (h["entdeckt"] or "")[:10] or "0", h["id"]), reverse=True)
    return liste


def main():
    jetzt = datetime.now(timezone.utc).isoformat(timespec="seconds")
    alt = json.loads(ZIEL.read_text("utf-8")) if ZIEL.exists() else {}
    speicher_datei = ZIEL.with_name("exposes.json")
    speicher = json.loads(speicher_datei.read_text("utf-8")) if speicher_datei.exists() else {}
    netz = Netz()
    treffer, stand = abrufen(netz)
    if not treffer:
        print("Keine einzige Quelle lieferte Daten, der alte Stand bleibt.")
        return 1
    vorhaben = plaene.erneuern(netz.holen, ZIEL.with_name("plaene.json"), jetzt[:10])
    exposes_ergaenzen(netz, treffer, speicher, vorhaben)
    # letzten Erfolg je Quelle merken
    frueher = {s["id"]: s for s in alt.get("quellen", [])}
    for s in stand:
        s["letzter_erfolg"] = jetzt if s["ok"] else frueher.get(s["id"], {}).get("letzter_erfolg")
    gruppen = zusammenfuehren(treffer, vorhaben)
    nah = [g for g in gruppen if drin(g["km"]) or g["km"] is None and bestand.einordnen(g)[0] != "neubau"]
    haeuser = fortschreiben(nah, alt, stand, jetzt)
    aktuell = {u for h in haeuser for u in h["alle_urls"]} | {h["url"] for h in treffer}
    # Beschreibungstexte werden nicht veröffentlicht, nur das daraus gelesene Baujahr
    for d in speicher.values():
        jahr = bestand.baujahr_aus_text(d.pop("beschreibung", None))
        if jahr and not d.get("baujahr"):
            d["baujahr_text"] = jahr
    speicher = {u: d for u, d in speicher.items() if u in aktuell}
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    ZIEL.write_text(json.dumps(dict(stand=jetzt, ort="Bad Düben", plz="04849", umkreis=UMKREIS, quellen=stand,
        nur_link=[dict(name=n, url=u) for n, u in NUR_LINK], haeuser=haeuser), ensure_ascii=False, indent=1), "utf-8", newline="\n")
    speicher_datei.write_text(json.dumps(speicher, ensure_ascii=False, indent=1), "utf-8", newline="\n")
    n = lambda s: sum(h["status"] == s and not h["weg"] for h in haeuser)
    print(f"{len(treffer)} Anzeigen -> {len(haeuser)} Häuser: {n('bestand')} Bestand, {n('unklar')} unklar, {n('neubau')} Neubau aussortiert, {len(gruppen) - len(nah)} weiter als {UMKREIS} km weg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
