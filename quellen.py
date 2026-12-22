"""Eine Funktion je Anbieter. Jede liefert eine Liste einfacher Haus-Dicts (nur Fakten, keine Bilder)."""
import html
import json
import re
from datetime import date, timedelta
from urllib.parse import unquote, urljoin

import heizung
from lzstring import entpacken

PLZ = "04849"


# ---------- Hilfen ----------
def ohne_ballast(t):
    return re.sub(r"<(script|style|svg|noscript)\b.*?</\1>", "", t, flags=re.S)


def text(t, trenner=" "):
    t = html.unescape(re.sub(r"<[^>]+>", trenner, t)).replace("\xad", "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def felder(t):
    return [f.strip() for f in text(ohne_ballast(t), "|").split("|") if f.strip()]


def zahl(s):
    """'1.187,3' -> 1187.3 ; '83.85' -> 83.85 ; '236.500' -> 236500"""
    if s is None:
        return None
    s = re.sub(r"[^\d.,]", "", str(s)).strip(".,")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        w = float(s)
    except ValueError:
        return None
    return int(w) if w == int(w) else round(w, 2)


def such(muster, t):
    m = re.search(muster, t, re.I | re.S)
    return m.group(1) if m else None


def preis(t):
    p = zahl(such(r"(\d{1,3}(?:\.\d{3})+(?:,\d\d)?)\s*(?:€|EUR)", t) or such(r"€\s*(\d{1,3}(?:\.\d{3})+)", t))
    return p if p and p >= 5000 else None


def vor_tagen(t, heute=None):
    m = re.search(r"vor\s+(\d+)(\+?)\s+(tag|stunde|minute|woche)", t, re.I)
    if not m or m.group(2):
        return None
    n = int(m.group(1)) * {"tag": 1, "woche": 7}.get(m.group(3).lower(), 0)
    return ((heute or date.today()) - timedelta(days=n)).isoformat()


def haus(url, titel, **k):
    h = dict(url=url, titel=titel, text="", preis=None, wohnflaeche=None, grundstueck=None, zimmer=None, baujahr=None,
             typ="", ort="Bad Düben", plz=PLZ, anbieter=[], eingestellt=None, bauzustand="", energieklasse="", bild=None)
    h.update(k)
    return h


# ---------- Portale ----------
def immowelt(t):
    m = re.search(r'window\["__UFRN_FETCHER__"\]\s*=\s*JSON\.parse\(("(?:[^"\\]|\\.)*")\)', t, re.S)
    if not m:
        raise ValueError("Datenblock nicht gefunden, Seitenaufbau geändert?")
    daten = json.loads(json.loads(m.group(1)))["data"]["classified-serp-init-data"]
    daten = json.loads(entpacken(daten))["pageProps"]["classifiedsData"]
    liste = []
    for c in daten.values():
        a = c.get("location", {}).get("address", {})
        if a.get("city") != "Bad Düben":
            continue  # Vorschläge aus Nachbarorten
        roh, hf, b = c.get("rawData", {}), c.get("hardFacts", {}), c.get("mainDescription") or {}
        fl = roh.get("surface") or {}
        p = c.get("provider") or {}
        firma = "Privatanbieter" if p.get("isPrivateOwner") else (p.get("intermediaryCard") or {}).get("title")
        titel = b.get("headline") or hf.get("title") or "Haus zum Kauf"
        fotos = (c.get("gallery") or {}).get("images") or []
        foto = next((f for f in fotos if "FACADE" in ((f.get("classification") or {}).get("name") or "")), fotos[0] if fotos else None)
        liste.append(haus(
            c["url"].split("?")[0], text(titel), bild=foto["url"].split("?")[0] + "?w=525&h=394" if foto else None, text=text(b.get("description") or ""),
            preis=roh.get("price") or None, wohnflaeche=fl.get("main"), grundstueck=fl.get("plot"), zimmer=roh.get("nbroom"),
            typ=(hf.get("title") or "").replace(" zum Kauf", ""), plz=a.get("zipCode") or PLZ,
            anbieter=[firma] if firma else [], eingestellt=(c.get("metadata", {}).get("creationDate") or "")[:10] or None,
            bauzustand=(c.get("tracking") or {}).get("building_state") or ("FIRST_TIME_USE" if "Erstbezug" in (hf.get("title") or "") else ""),
            energieklasse=(c.get("energyClass") or "").replace("_PLUS", "+")))
    return liste


def kleinanzeigen(t):
    liste = []
    for k in re.split(r'<li data-clickable="card"', ohne_ballast(t))[1:]:
        link = such(r'href="(/s-anzeige/[^"]+)"', k)
        f = felder("<" + k)
        ort = next((x for x in f if re.match(r"\d{5} ", x)), "")
        if not link or not ort.startswith(PLZ):
            continue
        titel = text(such(r"<h3[^>]*>(.*?)</h3>", k) or "")
        flaeche = next((x for x in f if re.match(r"[\d.,]+ m²", x)), "")
        firma = such(r'alt="Logo des Unternehmens ([^"]+)"', k)  # Namen von Privatleuten werden nicht übernommen
        liste.append(haus(
            urljoin("https://www.kleinanzeigen.de", link), titel,
            text=text(such(r"</h3>\s*<p[^>]*>(.*?)</p>", k) or ""), preis=preis(" | ".join(f)),
            wohnflaeche=zahl(such(r"([\d.,]+) m²", flaeche)), zimmer=zahl(such(r"([\d.,]+) Zi", flaeche)),
            bild=such(r'<img[^>]+src="(https://img\.kleinanzeigen\.de/api/v1/prod-ads/images/[^"]+)"', k),
            anbieter=[html.unescape(firma)] if firma else []))
    return liste


def immosuchmaschine(t):
    liste = []
    for k in re.split(r'(?=<li class="block_item)', ohne_ballast(t))[1:]:
        k = k.split("</ul>")[0]
        f = felder(k)
        x = " | ".join(f)
        if PLZ not in x:
            continue
        titel = text(such(r'class="data_title">(.*?)</h3>', k) or "")
        nummer = such(r'id="item_(\d+)"', k)
        ziel = such(r'class="data_title"><a href="(https?://[^"]+)"', k) or f"https://www.immosuchmaschine.de/expose/{nummer}"
        liste.append(haus(
            html.unescape(ziel), titel, text=text(such(r'class="data_desc">(.*?)</div>', k) or ""),
            preis=preis(such(r"Kaufpreis \| (€[^|]+)", x) or ""),
            wohnflaeche=zahl(such(r"Wohnfläche \| ([\d.,]+)", x) or such(r"([\d.,]+)\s*m² Wohnfl", x)),
            grundstueck=zahl(such(r"([\d.,]+)\s*m² Grundst", x)), zimmer=zahl(such(r"Zimmer \| ([\d.,]+)", x)),
            typ=such(r"• ([^|]+?) kaufen", x) or "",
            bild=such(r'<img[^>]+src="(https://www\.immosuchmaschine\.de/fotos/[^"]+)"', k), eingestellt=vor_tagen(x)))
    return liste


def trovit(t):
    liste = []
    for k in re.split(r'(?=<[a-z]+[^>]*data-test="snippet")', ohne_ballast(t))[1:]:
        x = " | ".join(felder(k))
        if PLZ not in x[:700]:
            continue
        nummer = such(r'data-id="([^"]+)"', k)
        titel = text(such(r'title="([^"]+)"', k) or "")
        # hinter dem Alter steht das Ursprungsportal, oft mit Maklername
        portal = such(r"Vor [^|]+\| ([^|]+) \| Ansehen", x) or ""
        firma = portal.split(" - ", 1)[1].title() if " - " in portal else None
        liste.append(haus(
            f"https://de.trovit.com/immobilien/detail/{nummer}", titel,
            text=such(r"Land Sachsen \| (.*?) \| [\d.,]+ \| zimmer", x) or "", preis=preis(x),
            wohnflaeche=zahl(such(r"\| ([\d.,]+) m² \|", x)), zimmer=zahl(such(r"\| ([\d.,]+) \| zimmer", x)),
            anbieter=[firma] if firma else [], eingestellt=vor_tagen(x),
            bild=such(r'<img[^>]+src="(https://images\.trovit\.com/[^"]+)"', k), portal=portal.split(" - ")[0].title()))
    return liste


def eins_a(t):
    liste = []
    for k in re.split(r'(?=<div class="tabelle clearfix">)', ohne_ballast(t))[1:]:
        x = " | ".join(felder(k))
        link = such(r'href="(/expose/\d+\.html)"', k)
        if not link or PLZ not in x:
            continue
        firma = such(r"Monatsrate berechnen \| ([^|]+) \| Aktualisiert", x)
        liste.append(haus(
            urljoin("https://www.1a-immobilienmarkt.de", link), such(r"^([^|]+)", x).strip(), preis=preis(x),
            wohnflaeche=zahl(such(r"([\d.,]+) m² Wohnfl", x)), zimmer=zahl(such(r"\| ([\d.,]+) Zimmer", x)),
            anbieter=[firma.strip()] if firma else []))
    return liste


def markt(t):
    liste = []
    for k in re.split(r'(?=<[a-z]+[^>]*class="clsy-c-result-list-item(?:"| ))', ohne_ballast(t))[1:]:
        x = " | ".join(felder(k))
        link = such(r'class="clsy-c-result-list-item__title"><a href="([^"?]+)', k)
        if not link or PLZ not in x:
            continue
        tag = re.search(r"\b(\d\d)\.(\d\d)\.(20\d\d)\b", x)
        b = such(r"Merken \| (.*?) \| [\d.]+ €", x) or ""
        liste.append(haus(
            html.unescape(link), text(such(r'__title">(.*?)</h2>', k) or ""), text=b, preis=preis(such(r'__price-amount">(.*?)</div>', k) or ""),
            wohnflaeche=zahl(such(r"([\d.,]+)\s*m² (?:große )?Wohnfl", b)), zimmer=zahl(such(r"(\d+)[- ]Zimmer", b)),
            grundstueck=zahl(such(r"([\d.]+)\s*m² (?:großes )?Grundst", b)),
            bild=such(r'<img[^>]+src="(https://imagecache\.markt\.de/[^"]+)"', k),
            eingestellt=f"{tag[3]}-{tag[2]}-{tag[1]}" if tag else None))
    return liste


def reichenbach(t):
    liste = []
    for k in re.findall(r'<article class="thd-card.*?</article>', ohne_ballast(t), re.S):
        x = " | ".join(felder(k))
        if "VERKAUFEN" not in x or "Haus · Bad Düben" not in x:
            continue
        liste.append(haus(
            html.unescape(such(r'href="([^"]+)"', k)), text(such(r'thd-card__title">(.*?)</div>', k) or ""), preis=preis(x),
            wohnflaeche=zahl(text(such(r'title="Wohnfläche">(.*?)</span>', k) or "")),
            grundstueck=zahl(text(such(r'title="Grundstücksfläche">(.*?)</span>', k) or "")),
            zimmer=zahl(text(such(r'title="Zimmer">(.*?)</span>', k) or "")),
            bild=urljoin("https://reichenbach-immobilien.de", such(r'<img src="(/files/immobilien/[^"]+)"', k) or "") or None, anbieter=["A. Reichenbach Immobilien"]))
    return liste


def zvg(t):
    """Justizportal: Termine für Sachsen, PLZ 04849. Details sperrt robots.txt, darum führt der Link zur Suche."""
    if "Insgesamt" not in t:
        raise ValueError("Antwort ohne Trefferzahl")
    liste = []
    for k in re.split(r"(?=Aktenzeichen)", text(ohne_ballast(t)))[1:]:
        if PLZ not in k or not re.search(r"haus|hälfte|hof", k, re.I):
            continue
        az = such(r"Aktenzeichen (\d+ K \d+/\d+)", k)
        objekt = (such(r"Objekt/Lage (.*?) Verkehrswert", k) or "Haus").strip()
        liste.append(haus(
            "https://www.zvg-portal.de/index.php?button=Termine%20suchen#" + (az or "").replace(" ", ""),
            f"Zwangsversteigerung {az}: {objekt[:110]}", text=k[:400] + " Bestandsimmobilie",
            preis=zahl(such(r"Verkehrswert in € ([\d.,]+)", k)), anbieter=["Amtsgericht"], versteigerung=such(r"Termin (\w+, [\d. \w]+20\d\d)", k)))
    return liste


def kip(t):
    liste = []
    for link, inhalt in re.findall(r'<a[^>]+href="([^"]*(?:expose|immobilie/)[^"]*)"[^>]*>(.*?)</a>', ohne_ballast(t), re.S):
        x = text(inhalt)
        if len(x) > 12 and re.search(r"haus", x, re.I) and re.search(r"verkauf|kauf", x, re.I):
            liste.append(haus(urljoin("https://www.kip.net", link), x[:140], preis=preis(x), anbieter=["Kommunales Immobilienportal"]))
    return liste


# ---------- Exposés: liefern Baujahr und Grundstück ----------
def details(url, t):
    x = " | ".join(felder(t[t.find("<h1"):] if "<h1" in t else t))
    jahr = such(r"Baujahr \| (\d{4})", x)
    d = dict(baujahr=int(jahr) if jahr else None, grundstueck=zahl(such(r"Grundstück(?:sfläche)? \| ([\d.,]+) m²", x)),
             wohnflaeche=zahl(such(r"Wohnfläche \| ([\d.,]+) m²", x)), haustyp=such(r"Haustyp \| ([^|]+)", x),
             zustand=(such(r"Objektzustand \| ([^|]+)", x) or "").strip())
    if "kleinanzeigen.de" in url:
        volltext = text(such(r'id="viewad-description-text"[^>]*>(.*?)</p>', t) or "")
        d["beschreibung"] = volltext[:3000]
    else:
        volltext = x.split("Bildergalerie")[0].replace(" | ", " ")
    d = {k: (v.strip() if isinstance(v, str) else v) for k, v in d.items() if v and v != "No information"}
    return dict(d, heizung=heizung.erkennen(volltext))


_IW = "https://www.immowelt.de/suche/kaufen/haus/{}sachsen/bad-duben-04849/ad08de10201"
_ZVG = {"ger_name": "", "order_by": "2", "land_abk": "sn", "ger_id": "0", "plz": PLZ}

# name, Startseite für Menschen, Leser, Abrufe (Adresse oder (Adresse, Formulardaten))
QUELLEN = [
    dict(id="reichenbach", name="A. Reichenbach Immobilien", art="Makler vor Ort", leser=reichenbach, start="https://reichenbach-immobilien.de/immobilien/immobilienangebote.html",
         abrufe=["https://reichenbach-immobilien.de/immobilien/immobilienangebote.html"] + [f"https://reichenbach-immobilien.de/immobilien/immobilienangebote.html?page={n}" for n in (2, 3, 4)]),
    dict(id="immowelt", name="Immowelt / Immonet", art="Portal", leser=immowelt, start=_IW.format(""),
         abrufe=[_IW.format(s) for s in ("", "einfamilienhaus/", "doppelhaus/", "bungalow/", "mehrfamilienhaus/", "renovierungsbeduerftig/", "mit-keller/")]),
    dict(id="kleinanzeigen", name="Kleinanzeigen", art="Portal", leser=kleinanzeigen, start="https://www.kleinanzeigen.de/s-haus-kaufen/bad-dueben/c208l3923",
         abrufe=["https://www.kleinanzeigen.de/s-haus-kaufen/bad-dueben/c208l3923"] + [f"https://www.kleinanzeigen.de/s-haus-kaufen/04849/seite:{n}/c208l3923" for n in (2, 3)]),
    dict(id="immosuchmaschine", name="Immosuchmaschine", art="Sammelsuche, auch ImmoScout24", leser=immosuchmaschine, start="https://www.immosuchmaschine.de/g/04849-bad-dueben/haus-kaufen",
         abrufe=["https://www.immosuchmaschine.de/g/04849-bad-dueben/haus-kaufen", "https://www.immosuchmaschine.de/g/04849-bad-dueben/einfamilienhaus-kaufen"]),
    dict(id="trovit", name="Trovit", art="Sammelsuche, auch immobilien.de", leser=trovit, start="https://de.trovit.com/immobilien/haus-bad-d%C3%BCben",
         abrufe=["https://de.trovit.com/immobilien/haus-bad-d%C3%BCben"]),
    dict(id="markt", name="markt.de", art="Portal", leser=markt, start="https://www.markt.de/bad-dueben/immobilien/kaufen/haeuser/",
         abrufe=["https://www.markt.de/bad-dueben/immobilien/kaufen/haeuser/"]),
    dict(id="1a", name="1A-Immobilienmarkt", art="Portal", leser=eins_a, start="https://www.1a-immobilienmarkt.de/suchen/bad-dueben/haus-kaufen.html",
         abrufe=["https://www.1a-immobilienmarkt.de/suchen/bad-dueben/haus-kaufen.html"]),
    dict(id="zvg", name="ZVG-Portal der Justiz", art="Zwangsversteigerungen", leser=zvg, leer_ok=True, start="https://www.zvg-portal.de/index.php?button=Termine%20suchen",
         abrufe=[("https://www.zvg-portal.de/index.php?button=Suchen", _ZVG)]),
    dict(id="kip", name="Kommunales Immobilienportal", art="Stadt Bad Düben", leser=kip, leer_ok=True, start="https://www.kip.net/sachsen/bad-dueben",
         abrufe=["https://www.kip.net/sachsen/bad-dueben"]),
]
RANG = {q["id"]: i for i, q in enumerate(QUELLEN)}

# Diese Anbieter lehnen automatische Abrufe ab. Sie werden nicht umgangen, sondern verlinkt.
NUR_LINK = [
    ("ImmoScout24", "https://www.immobilienscout24.de/Suche/de/sachsen/nordsachsen-kreis/bad-dueben/haus-kaufen"),
    ("immobilien.de", "https://www.immobilien.de/"),
    ("Sparkassen-Immobilien", "https://immobilien.sparkasse.de/"),
    ("ohne-makler.net", "https://www.ohne-makler.net/immobilien/haus-kaufen/sachsen/"),
    ("Regionalimmobilien24", "https://www.regionalimmobilien24.de/"),
    ("Nestoria", "https://www.nestoria.de/haus/kaufen/bad-dueben"),
    ("Quoka", "https://www.quoka.de/immobilien/haus-kaufen/"),
    ("LVZ-Immo", "https://www.lvz-immo.de/"),
]
