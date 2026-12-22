"""Eine Funktion je Anbieter. Jede liefert eine Liste einfacher Haus-Dicts (Fakten und die Adresse des Titelfotos)."""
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


# Beide Gemeinden teilen sich die 04849
ORTSTEILE = {"Bad Düben": ("Wellaune", "Hammermühle", "Tiefensee", "Schnaditz", "Brösen"),
             "Laußig": ("Authausen", "Durchwehna", "Görschlitz", "Gruna", "Kossa", "Pressel", "Pristäblich")}
_GEMEINDE = {teil: gemeinde for gemeinde, teile in ORTSTEILE.items() for teil in teile}
_ORTSTEIL = re.compile(r"(?:Ortsteils?|OT|Bad Düben,?(?: -|-)?|Laußig,?(?: -|-)?|[Hh]aus in|Wohnsiedlung von|Lagebeschreibung)\s*(" + "|".join(_GEMEINDE) + r")\b")


def ortsteil(t):
    """Nur eindeutige Angaben wie 'OT Hammermühle'. Ein 'Gasthof Hammermühle' in der Umgebung zählt nicht."""
    m = _ORTSTEIL.search(t or "")
    return m[1] if m else None


def ortsname(ort, teil):
    """'Laußig-Kossa', 'Bad Düben-Wellaune' oder nur die Gemeinde"""
    return f"{_GEMEINDE[teil]}-{teil}" if teil in _GEMEINDE else ort


def haus(url, titel, **k):
    h = dict(url=url, titel=titel, text="", preis=None, wohnflaeche=None, grundstueck=None, zimmer=None, baujahr=None,
             typ="", ort="Bad Düben", plz=PLZ, anbieter=[], eingestellt=None, bauzustand="", energieklasse="", bild=None, ortsteil=None)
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
            typ=(hf.get("title") or "").replace(" zum Kauf", ""), plz=a.get("zipCode") or PLZ, ortsteil=a.get("district") if a.get("district") in _GEMEINDE else None,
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


def ort_in(x):
    return (such(PLZ + r" ([A-ZÄÖÜ][^|,·(]+)", x) or "Bad Düben").strip()


def _karten(muster, t):
    """Trefferkarten einer Maklerseite. Keine einzige Karte heißt: Seitenaufbau geändert. Keine in 04849 ist dagegen normal."""
    karten = re.split(muster, ohne_ballast(t))[1:]
    if not karten:
        raise ValueError("keine Trefferkarten gefunden, Seitenaufbau geändert?")
    return karten


KEIN_HAUS = re.compile(r"wohnung\b|büro|praxis|gewerbe|laden|\| (?:- )?(?:bau)?grundstück|stellplatz \|", re.I)


def willuhn(t):
    liste = []
    for k in _karten(r'(?=<div class="item-listing-wrap)', t):
        x = " | ".join(felder(k))
        art = such(r"m² \| ([^|]+) \| Details", x) or ""
        if PLZ not in x or "Zu Verkaufen" not in x or KEIN_HAUS.search("| " + art):
            continue
        link = re.search(r'item-title">\s*<a href="([^"]+)">(.*?)</a>', k, re.S)
        liste.append(haus(
            html.unescape(link[1]), text(link[2]), preis=preis(re.sub(r"(\d)€", r"\1 €", x)), wohnflaeche=zahl(such(r"\| ([\d.,]+) \| m²", x)),
            zimmer=zahl(such(r"Zimmer: \| ([\d.,]+)", x)), typ=art, ort=ort_in(x), anbieter=["Willuhn Immobilien e.K."],
            bild=such(r'<img[^>]+src="(https://vvv-leipzig-immobilien\.de/wp-content/[^"]+)"', k)))
    return liste


def prill(t):
    liste = []
    for k in _karten(r'(?=<div class="inx-property-list-item__body)', t):
        x = " | ".join(felder(k))
        ort = text(such(r'title="Lage"></i>\s*<div>(.*?)</div>', k) or "")
        art = text(such(r'item__property-type">.*?<div>(.*?)</div>', k) or "")
        if not re.search(r"Düben|Laußig", ort) or "vermarktungsart--kauf" not in k or KEIN_HAUS.search("| " + art):
            continue
        link = re.search(r'item__title[^>]*>\s*<a href="([^"?]+)[^>]*>(.*?)</a>', k, re.S)
        wert = lambda feld: zahl(text(such(rf'title="{feld}"></i>(.*?)</div>', k) or "").replace("m²", ""))
        liste.append(haus(html.unescape(link[1]), text(link[2]), preis=preis(x), wohnflaeche=wert("Wohnfläche"), grundstueck=wert("Grundstücksfläche"),
                          zimmer=wert("Zimmer"), typ=art, ort=ort, anbieter=["Prill Immobilien"]))
    return liste


def fn(t):
    liste = []
    for k in _karten(r'(?=<div class="property" role="listitem")', t):
        x = " | ".join(felder(k))
        link = re.search(r'property-title">\s*<a href="([^"]+/haus-[^"]*kaufen[^"]*)">(.*?)</a>', k, re.S)
        if not link or PLZ not in x:
            continue
        wert = lambda feld: zahl(such(rf"{feld}: \| ([\d.,]+)", x))
        liste.append(haus(html.unescape(link[1]), text(link[2]), preis=preis(such(r"Kaufpreis: \| ([^|]+)", x) or ""), wohnflaeche=wert(r"Wohnfläche ca\."),
                          grundstueck=wert(r"Grundstück ca\."), zimmer=wert("Zimmer"), typ=text(such(r'property-subtitle">(.*?)</div>', k) or "").split(", ")[-1],
                          ort=ort_in(x), bild=such(r'<img[^>]+src="(https://www\.fn-real-estate\.de/wp-content/[^"]+)"', k), anbieter=["FN Real Estate GmbH"]))
    return liste


def regio24(t):
    liste = []
    for k in _karten(r'(?=<article id="oid-)', t):
        x, nummer = " | ".join(felder(k)), such(r'^<article id="oid-(\d+)"', k)
        link = such(rf'(https://www\.regionalimmobilien24\.de/[a-z-]+/kaufen/[a-z-]+/{nummer}/)', k)
        if not link or PLZ not in text(such(r'listentry-adress[^>]*>(.*?)</p>', k) or ""):
            continue
        firma = such(r'images/makler/[^>]+alt="([^"]+)"', k)
        liste.append(haus(
            link, text(such(r"<h2[^>]*>(.*?)</h2>", k) or ""), preis=preis(such(r"([\d.,]+ €) \| Kaufpreis", x) or ""), wohnflaeche=zahl(such(r"([\d.,]+) m² \| Wohnfläche", x)),
            zimmer=zahl(such(r"\| ([\d.,]+) \| Räume", x)), ort=ort_in(x), anbieter=[html.unescape(firma)] if firma else [],
            bild=such(rf'(https://bilder\.regionalimmobilien24\.de/get-file/img/images/immo/[^/"]+/{nummer}/[^"\s)]+\.(?:jpe?g|png|webp))', t)))
    return liste


def ohnemakler(t):
    liste = []
    for k in _karten(r'(?=<a\s[^<]*data-om-id="\d+")', t):
        k = k.split("</a>")[0]
        x = " | ".join(felder(k))
        link = such(r'href="(/immobilie/\d+/)"', k)
        if not link or PLZ not in x:
            continue
        flaechen = re.findall(r"\| ([\d.,]+)\s?m²", x)
        liste.append(haus(
            urljoin("https://www.ohne-makler.net", link), text(such(r"<h4[^>]*>(.*?)</h4>", k) or ""), preis=preis(x), ort=ort_in(x), zimmer=zahl(such(PLZ + r"[^|]+\| (\d+) \|", x)),
            wohnflaeche=zahl(flaechen[0]) if flaechen else None, grundstueck=zahl(flaechen[1]) if len(flaechen) > 1 else None,
            bild=html.unescape(such(r'<img[^>]+src="(https://media\.ohne-makler\.net/[^"]+)"', k) or "") or None))
    return liste


def engel(t):
    m = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
    if not m:
        raise ValueError("Datenblock nicht gefunden, Seitenaufbau geändert?")
    liste = []
    for abfrage in json.loads(m[1])["props"]["pageProps"]["dehydratedState"]["queries"]:
        daten = abfrage["state"].get("data")
        for e in (daten.get("listings") or [] if isinstance(daten, dict) else []):
            e = e["listing"]
            orte = [a["text"] for a in e.get("addressComponents") or []]
            if e.get("propertyType") != "house" or e.get("propertyMarketingType") != "sale" or "Düben" not in " ".join(orte):
                continue
            wert = lambda d, feld: ((d or {}).get(feld) or {}).get("min")
            fotos = e.get("uploadCareImageIds")
            liste.append(haus(
                f"https://www.engelvoelkers.com/de/de/exposes/{e['id']}", e["profile"]["title"], preis=wert(e.get("price"), "salesPrice"), wohnflaeche=wert(e.get("area"), "livingSurface"),
                grundstueck=wert(e.get("area"), "plotSurface"), zimmer=wert(e, "rooms"), anbieter=[e.get("shopName") or "Engel & Völkers"],
                bauzustand="PROJECTED" if e.get("isDevelopmentProject") or e.get("isDevelopmentUnit") else "",
                bild=f"https://uploadcare.engelvoelkers.com/{fotos[0]}/-/resize/640x/" if fotos else None))
    return liste


# ---------- Exposés: liefern Baujahr, Grundstück und Heizung ----------
_ENDE = re.compile(r"Durch das Absenden|Ähnliche Immobilien|Kontaktieren Sie uns bei Bedarf|Ich stimme der Verarbeitung|Bildergalerie")


def details(url, t):
    x = _ENDE.split(" | ".join(felder(t[t.find("<h1"):] if "<h1" in t else t)))[0]
    jahr = such(r"(?<!Energiepass )Baujahr:? \| (\d{4})", x)
    d = dict(baujahr=int(jahr) if jahr else None, grundstueck=zahl(such(r"Grundstück(?:sfläche| ca\.)?:? \| ~?([\d.,]+) m²", x)),
             wohnflaeche=zahl(such(r"Wohnfläche(?: ca\.)?:? \| ~?([\d.,]+) m²(?! (?:\| )?Grundst)", x)), haustyp=such(r"Haustyp \| ([^|]+)", x),
             zustand=(such(r"(?:Objektz|\| Z)ustand:? \| ([^|]+)", x) or "").strip())
    if "kleinanzeigen.de" in url:
        volltext = text(such(r'id="viewad-description-text"[^>]*>(.*?)</p>', t) or "")
        d["beschreibung"] = volltext[:3000]
    else:
        volltext = x.replace(" | ", " ")
    d = {k: (v.strip() if isinstance(v, str) else v) for k, v in d.items() if v and v != "No information"}
    return dict(d, heizung=heizung.erkennen(volltext), ortsteil=ortsteil(volltext))


_IW = "https://www.immowelt.de/suche/kaufen/haus/{}sachsen/bad-duben-04849/ad08de10201"
_ZVG = {"ger_name": "", "order_by": "2", "land_abk": "sn", "ger_id": "0", "plz": PLZ}

# name, Startseite für Menschen, Leser, Abrufe (Adresse oder (Adresse, Formulardaten))
QUELLEN = [
    dict(id="reichenbach", name="A. Reichenbach Immobilien", art="Makler vor Ort", leser=reichenbach, start="https://reichenbach-immobilien.de/immobilien/immobilienangebote.html",
         abrufe=["https://reichenbach-immobilien.de/immobilien/immobilienangebote.html"] + [f"https://reichenbach-immobilien.de/immobilien/immobilienangebote.html?page={n}" for n in (2, 3, 4)]),
    dict(id="fn", name="FN Real Estate", art="Makler, Leipzig", leser=fn, leer_ok=True, start="https://www.fn-real-estate.de/immobilien/",
         abrufe=["https://www.fn-real-estate.de/immobilien/"] + [f"https://www.fn-real-estate.de/immobilien/page/{n}/" for n in (2, 3, 4)]),
    dict(id="prill", name="Prill Immobilien", art="Makler, Leipzig", leser=prill, leer_ok=True, start="https://www.prill-immobilienmakler-leipzig.de/alle-immobilienangebote.html",
         abrufe=["https://www.prill-immobilienmakler-leipzig.de/alle-immobilienangebote.html"]),
    dict(id="willuhn", name="Willuhn Immobilien", art="Makler, Leipzig", leser=willuhn, leer_ok=True, start="https://vvv-leipzig-immobilien.de/immobilienangebote-haeuser-wohnungen-zum-kauf/",
         abrufe=["https://vvv-leipzig-immobilien.de/immobilienangebote-haeuser-wohnungen-zum-kauf/"]),
    dict(id="immowelt", name="Immowelt / Immonet", art="Portal", leser=immowelt, start=_IW.format(""),
         abrufe=[_IW.format(s) for s in ("", "einfamilienhaus/", "doppelhaus/", "bungalow/", "mehrfamilienhaus/", "renovierungsbeduerftig/", "mit-keller/")]),
    dict(id="kleinanzeigen", name="Kleinanzeigen", art="Portal", leser=kleinanzeigen, start="https://www.kleinanzeigen.de/s-haus-kaufen/bad-dueben/c208l3923",
         abrufe=["https://www.kleinanzeigen.de/s-haus-kaufen/bad-dueben/c208l3923"] + [f"https://www.kleinanzeigen.de/s-haus-kaufen/04849/seite:{n}/c208l3923" for n in (2, 3)]),
    dict(id="ohnemakler", name="ohne-makler.net", art="Portal, Verkauf von privat", leser=ohnemakler, leer_ok=True, start="https://www.ohne-makler.net/immobilien/haus-kaufen/sachsen/bad-duben/",
         abrufe=["https://www.ohne-makler.net/immobilien/haus-kaufen/sachsen/bad-duben/"]),
    dict(id="engel", name="Engel & Völkers", art="Maklerkette", leser=engel, leer_ok=True, start="https://www.engelvoelkers.com/de/de/immobilien/res/kaufen/haus/sachsen/bad-dueben",
         abrufe=["https://www.engelvoelkers.com/de/de/immobilien/res/kaufen/haus/sachsen/bad-dueben"]),
    dict(id="regio24", name="Regionalimmobilien24", art="Portal", leser=regio24, leer_ok=True, start="https://www.regionalimmobilien24.de/nordsachsen/bad-dueben/kaufen/haus/",
         abrufe=["https://www.regionalimmobilien24.de/nordsachsen/bad-dueben/kaufen/haus/"]),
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

# Lehnen automatische Abrufe ab oder haben keine lesbare Trefferliste. Sie werden nicht umgangen, sondern verlinkt.
NUR_LINK = [
    ("ImmoScout24", "https://www.immobilienscout24.de/Suche/de/sachsen/nordsachsen-kreis/bad-dueben/haus-kaufen"),
    ("immobilien.de", "https://www.immobilien.de/"),
    ("Sparkassen-Immobilien", "https://immobilien.sparkasse.de/"),
    ("Busch Immobilien", "https://www.busch-immobilien-leipzig.de/"),
    ("HausHirsch", "https://haushirsch.de/suche/"),
    ("Estelle Immobilien", "https://estelle-immobilien.de/immobilien-angebote/"),
    ("Heimat Makler", "https://www.heimat-makler.de/immobilien/"),
    ("Nestoria", "https://www.nestoria.de/haus/kaufen/bad-dueben"),
    ("Quoka", "https://www.quoka.de/immobilien/haus-kaufen/"),
    ("LVZ-Immo", "https://www.lvz-immo.de/"),
]
