"""Eine Funktion je Anbieter. Jede liefert eine Liste einfacher Haus-Dicts (Fakten und die Adresse des Titelfotos)."""
import html
import json
import re
from datetime import date, timedelta
from urllib.parse import unquote, urljoin

import bestand
import heizung
from lzstring import entpacken
from umkreis import ORTE, lage, luftlinie, ortsteil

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
    m = re.search(r"(?:vor|seit)\s+(\d+)(\+?)\s+(tag|stunde|minute|woche|monat)", t, re.I)
    if not m or m.group(2):
        return None
    n = int(m.group(1)) * {"tag": 1, "woche": 7, "monat": 30}.get(m.group(3).lower(), 0)
    return ((heute or date.today()) - timedelta(days=n)).isoformat()


def adresse(x):
    """'06774 Muldestausee OT Rösa' aus einer Trefferkarte (Felder mit | getrennt)"""
    return such(r"\b(\d{5},? [A-ZÄÖÜ][^|•]*)", x) or ""


def haus(url, titel, **k):
    h = dict(url=url, titel=titel, text="", preis=None, wohnflaeche=None, grundstueck=None, zimmer=None, baujahr=None,
             typ="", ort="Bad Düben", plz=PLZ, anbieter=[], eingestellt=None, bauzustand="", energieklasse="", bild=None, fotos=[], ortsteil=None, km=None, punkt=None, adresse=False, az=None)
    h.update(k)
    return h


# ---------- Portale ----------
KEIN_FOTO = re.compile(r"siegel|logo|testsieger|auszeichnung|energieausweis|visitenkarte|flyer|qr-?code|banner|award", re.I)
MAX_FOTOS = 15


def immowelt(t):
    m = re.search(r'window\["__UFRN_FETCHER__"\]\s*=\s*JSON\.parse\(("(?:[^"\\]|\\.)*")\)', t, re.S)
    if not m:
        raise ValueError("Datenblock nicht gefunden, Seitenaufbau geändert?")
    daten = json.loads(json.loads(m.group(1)))["data"]["classified-serp-init-data"]
    daten = json.loads(entpacken(daten))["pageProps"]["classifiedsData"]
    liste = []
    for c in daten.values():
        a = c.get("location", {}).get("address", {})
        wo, teil = lage(f"{a.get('zipCode') or ''} {a.get('city') or ''}"), a.get("district")
        if not wo or a.get("city") not in ORTE:
            continue  # außerhalb des Umkreises
        wo["ortsteil"] = teil if teil in ORTE[wo["ort"]] else None
        wo["adresse"] = bool(a.get("street"))  # die Straße selbst bleibt draußen
        roh, hf, b = c.get("rawData", {}), c.get("hardFacts", {}), c.get("mainDescription") or {}
        fl = roh.get("surface") or {}
        p = c.get("provider") or {}
        firma = "Privatanbieter" if p.get("isPrivateOwner") else (p.get("intermediaryCard") or {}).get("title")
        titel = b.get("headline") or hf.get("title") or "Haus zum Kauf"
        fotos = (c.get("gallery") or {}).get("images") or []
        fotos = [f for f in fotos if not KEIN_FOTO.search(f"{f.get('description') or ''} {f.get('title') or ''}")] or fotos
        foto = next((f for f in fotos if "FACADE" in ((f.get("classification") or {}).get("name") or "")), fotos[0] if fotos else None)
        liste.append(haus(
            c["url"].split("?")[0], text(titel), fotos=[f["url"].split("?")[0] for f in ([foto] + [f for f in fotos if f is not foto])[:MAX_FOTOS]] if foto else [], bild=foto["url"].split("?")[0] + "?w=525&h=394" if foto else None, text=text(b.get("description") or ""),
            preis=roh.get("price") or None, wohnflaeche=fl.get("main"), grundstueck=fl.get("plot"), zimmer=roh.get("nbroom"),
            typ=(hf.get("title") or "").replace(" zum Kauf", ""), **wo,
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
        titel = text(such(r"<h3[^>]*>(.*?)</h3>", k) or "")
        wo = lage(ort) or (lage(titel) if ort.startswith(("04838", "04509")) else None)  # Eilenburg und Delitzsch stehen oft für die Dörfer ringsum
        if not link or not wo:
            continue
        flaeche = next((x for x in f if re.match(r"[\d.,]+ m²", x)), "")
        firma = such(r'alt="Logo des Unternehmens ([^"]+)"', k)  # Namen von Privatleuten werden nicht übernommen
        liste.append(haus(
            urljoin("https://www.kleinanzeigen.de", link), titel, **wo,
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
        wo = lage(adresse(x))
        if not wo:
            continue
        titel = text(such(r'class="data_title">(.*?)</h3>', k) or "")
        nummer = such(r'id="item_(\d+)"', k)
        ziel = such(r'class="data_title"><a href="(https?://[^"]+)"', k) or f"https://www.immosuchmaschine.de/expose/{nummer}"
        liste.append(haus(
            html.unescape(ziel), titel, **wo, text=text(such(r'class="data_desc">(.*?)</div>', k) or ""),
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
        wo = lage(adresse(x[:700]))
        if not wo:
            continue
        nummer = such(r'data-id="([^"]+)"', k)
        titel = text(such(r'title="([^"]+)"', k) or "")
        # hinter dem Alter steht das Ursprungsportal, oft mit Maklername
        portal = such(r"Vor [^|]+\| ([^|]+) \| Ansehen", x) or ""
        firma = portal.split(" - ", 1)[1].title() if " - " in portal else None
        liste.append(haus(
            f"https://de.trovit.com/immobilien/detail/{nummer}", titel, **wo,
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
        wo = lage(adresse(x))
        if not link or not wo:
            continue
        firma = such(r"Monatsrate berechnen \| ([^|]+) \| Aktualisiert", x)
        liste.append(haus(
            urljoin("https://www.1a-immobilienmarkt.de", link), such(r"^([^|]+)", x).strip(), **wo, preis=preis(x),
            wohnflaeche=zahl(such(r"([\d.,]+) m² Wohnfl", x)), zimmer=zahl(such(r"\| ([\d.,]+) Zimmer", x)),
            anbieter=[firma.strip()] if firma else []))
    return liste


def markt(t):
    liste = []
    for k in re.split(r'(?=<[a-z]+[^>]*class="clsy-c-result-list-item(?:"| ))', ohne_ballast(t))[1:]:
        x = " | ".join(felder(k))
        link = such(r'class="clsy-c-result-list-item__title"><a href="([^"?]+)', k)
        wo = lage(adresse(x))
        if not link or not wo:
            continue
        tag = re.search(r"\b(\d\d)\.(\d\d)\.(20\d\d)\b", x)
        b = such(r"Merken \| (.*?) \| [\d.]+ €", x) or ""
        liste.append(haus(
            html.unescape(link), text(such(r'__title">(.*?)</h2>', k) or ""), **wo, text=b, preis=preis(such(r'__price-amount">(.*?)</div>', k) or ""),
            wohnflaeche=zahl(such(r"([\d.,]+)\s*m² (?:große )?Wohnfl", b)), zimmer=zahl(such(r"(\d+)[- ]Zimmer", b)),
            grundstueck=zahl(such(r"([\d.]+)\s*m² (?:großes )?Grundst", b)),
            bild=such(r'<img[^>]+src="(https://imagecache\.markt\.de/[^"]+)"', k),
            eingestellt=f"{tag[3]}-{tag[2]}-{tag[1]}" if tag else None))
    return liste


def reichenbach(t):
    liste = []
    for k in re.findall(r'<article class="thd-card.*?</article>', ohne_ballast(t), re.S):
        x = " | ".join(felder(k))
        wo = lage(such(r"Haus · ([^|]+)", x) or "")
        if "VERKAUFEN" not in x or not wo:
            continue
        liste.append(haus(
            html.unescape(such(r'href="([^"]+)"', k)), text(such(r'thd-card__title">(.*?)</div>', k) or ""), **wo, preis=preis(x),
            wohnflaeche=zahl(text(such(r'title="Wohnfläche">(.*?)</span>', k) or "")),
            grundstueck=zahl(text(such(r'title="Grundstücksfläche">(.*?)</span>', k) or "")),
            zimmer=zahl(text(such(r'title="Zimmer">(.*?)</span>', k) or "")),
            bild=urljoin("https://reichenbach-immobilien.de", such(r'<img src="(/files/immobilien/[^"]+)"', k) or "") or None, anbieter=["A. Reichenbach Immobilien"]))
    return liste


def zvg(t):
    """Justizportal: Termine je Postleitzahl im Umkreis. Details sperrt robots.txt, darum führt der Link zur Suche."""
    if "Insgesamt" not in t:
        raise ValueError("Antwort ohne Trefferzahl")
    liste = []
    for k in re.split(r"(?=Aktenzeichen)", text(ohne_ballast(t)))[1:]:
        az = such(r"Aktenzeichen (\d+ K \d+/\d+)", k)
        objekt = (such(r"Objekt/Lage (.*?) Verkehrswert", k) or "").strip()
        wo = lage(objekt)
        if not wo or not re.search(r"haus|hälfte|hof", objekt, re.I):  # aufgehobene Termine nennen kein Objekt
            continue
        liste.append(haus(
            "https://www.zvg-portal.de/index.php?button=Termine%20suchen#" + (az or "").replace(" ", ""),
            f"Zwangsversteigerung {az}: {objekt[:110]}", **wo, az=az, text=k[:400] + " Bestandsimmobilie",
            preis=zahl(such(r"Verkehrswert in € ([\d.,]+)", k)), anbieter=["Amtsgericht"], versteigerung=such(r"Termin (\w+, [\d. \w]+20\d\d)", k)))
    return liste


def zvg24(t):
    """Zweiter Weg zu den Zwangsversteigerungen: Das Justizportal nimmt von GitHubs Servern oft keine Verbindung an."""
    if "Zwangsversteigerungen" not in t:
        raise ValueError("Trefferliste nicht gefunden, Seitenaufbau geändert?")
    liste = []
    for k in re.split(r'(?=<article class="group)', ohne_ballast(t))[1:]:
        url, titel, x = such(r'href="(https://www\.zvg24\.net/zwangsversteigerung/amtsgericht/[^"]+)"', k), text(such(r"<h2[^>]*>(.*?)</h2>", k) or ""), text(k)
        wo = lage(such(r"(\d{5} [^·€|]{2,60}) · Amtsgericht", x))
        if not url or not wo or not re.search(r"haus|hälfte|hof\b", titel, re.I) or re.search(r"rohbau|hofräume", titel, re.I):
            continue
        az = re.search(r"/(\d+)-k-(\d+)-(\d+)/", url)
        az = az and f"{az[1]} K {az[2]}/{az[3]}"
        wert = lambda feld: zahl(such(rf"{feld} ([\d.,]+) m²", x))
        liste.append(haus(url, f"Zwangsversteigerung {az}: {titel[:110]}", **wo, az=az, text="Bestandsimmobilie", preis=preis(x), wohnflaeche=wert(r"Wfl\."), grundstueck=wert(r"Grundst\."),
                          anbieter=["Amtsgericht"], versteigerung=such(r"Termin (\d\d\.\d\d\.\d{4})", x)))  # das Bild ist ein Musterbild
    return liste


def kip(t):
    liste = []
    for link, inhalt in re.findall(r'<a[^>]+href="([^"]*(?:expose|immobilie/)[^"]*)"[^>]*>(.*?)</a>', ohne_ballast(t), re.S):
        x = text(inhalt)
        if len(x) > 12 and re.search(r"haus", x, re.I) and re.search(r"verkauf|kauf", x, re.I):
            liste.append(haus(urljoin("https://www.kip.net", link), x[:140], preis=preis(x), anbieter=["Kommunales Immobilienportal"]))
    return liste


def _karten(muster, t):
    """Trefferkarten einer Maklerseite. Keine einzige Karte heißt: Seitenaufbau geändert. Keine im Umkreis ist dagegen normal."""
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
        wo = lage(adresse(x))
        if not wo or "Zu Verkaufen" not in x or KEIN_HAUS.search("| " + art) or "Zinshaus" in art:  # Zinshaus: hier meist Ferienwohnungen
            continue
        link = re.search(r'item-title">\s*<a href="([^"]+)">(.*?)</a>', k, re.S)
        liste.append(haus(
            html.unescape(link[1]), text(link[2]), preis=preis(re.sub(r"(\d)€", r"\1 €", x)), wohnflaeche=zahl(such(r"\| ([\d.,]+) \| m²", x)),
            zimmer=zahl(such(r"Zimmer: \| ([\d.,]+)", x)), typ=art, **wo, anbieter=["Willuhn Immobilien e.K."],
            bild=such(r'<img[^>]+src="(https://vvv-leipzig-immobilien\.de/wp-content/[^"]+)"', k)))
    return liste


def prill(t):
    liste = []
    for k in _karten(r'(?=<div class="inx-property-list-item__body)', t):
        x = " | ".join(felder(k))
        ort = text(such(r'title="Lage"></i>\s*<div>(.*?)</div>', k) or "")
        art = text(such(r'item__property-type">.*?<div>(.*?)</div>', k) or "")
        wo = lage(ort)
        if not wo or "vermarktungsart--kauf" not in k or KEIN_HAUS.search("| " + art):
            continue
        link = re.search(r'item__title[^>]*>\s*<a href="([^"?]+)[^>]*>(.*?)</a>', k, re.S)
        wert = lambda feld: zahl(text(such(rf'title="{feld}"></i>(.*?)</div>', k) or "").replace("m²", ""))
        liste.append(haus(html.unescape(link[1]), text(link[2]), preis=preis(x), wohnflaeche=wert("Wohnfläche"), grundstueck=wert("Grundstücksfläche"),
                          zimmer=wert("Zimmer"), typ=art, **wo, anbieter=["Prill Immobilien"]))
    return liste


def fn(t):
    liste = []
    for k in _karten(r'(?=<div class="property" role="listitem")', t):
        x = " | ".join(felder(k))
        link = re.search(r'property-title">\s*<a href="([^"]+/haus-[^"]*kaufen[^"]*)">(.*?)</a>', k, re.S)
        wo = lage(adresse(x))
        if not link or not wo:
            continue
        wert = lambda feld: zahl(such(rf"{feld}: \| ([\d.,]+)", x))
        liste.append(haus(html.unescape(link[1]), text(link[2]), preis=preis(such(r"Kaufpreis: \| ([^|]+)", x) or ""), wohnflaeche=wert(r"Wohnfläche ca\."),
                          grundstueck=wert(r"Grundstück ca\."), zimmer=wert("Zimmer"), typ=text(such(r'property-subtitle">(.*?)</div>', k) or "").split(", ")[-1],
                          **wo, bild=such(r'<img[^>]+src="(https://www\.fn-real-estate\.de/wp-content/[^"]+)"', k), anbieter=["FN Real Estate GmbH"]))
    return liste


def regio24(t):
    liste = []
    for k in _karten(r'(?=<article id="oid-)', t):
        x, nummer = " | ".join(felder(k)), such(r'^<article id="oid-(\d+)"', k)
        link = such(rf'(https://www\.regionalimmobilien24\.de/[a-z-]+/kaufen/[a-z-]+/{nummer}/)', k)
        wo = lage(text(such(r'listentry-adress[^>]*>(.*?)</p>', k) or ""))
        if not link or not wo:
            continue
        firma = such(r'images/makler/[^>]+alt="([^"]+)"', k)
        liste.append(haus(
            link, text(such(r"<h2[^>]*>(.*?)</h2>", k) or ""), preis=preis(such(r"([\d.,]+ €) \| Kaufpreis", x) or ""), wohnflaeche=zahl(such(r"([\d.,]+) m² \| Wohnfläche", x)),
            zimmer=zahl(such(r"\| ([\d.,]+) \| Räume", x)), **wo, anbieter=[html.unescape(firma)] if firma else [],
            bild=such(rf'(https://bilder\.regionalimmobilien24\.de/get-file/img/images/immo/[^/"]+/{nummer}/[^"\s)]+\.(?:jpe?g|png|webp))', t)))
    return liste


def ohnemakler(t):
    liste = []
    for k in _karten(r'(?=<a\s[^<]*data-om-id="\d+")', t):
        k = k.split("</a>")[0]
        x = " | ".join(felder(k))
        link = such(r'href="(/immobilie/\d+/)"', k)
        wo = lage(adresse(x))
        if not link or not wo:
            continue
        flaechen = re.findall(r"\| ([\d.,]+)\s?m²", x)
        liste.append(haus(
            urljoin("https://www.ohne-makler.net", link), text(such(r"<h4[^>]*>(.*?)</h4>", k) or ""), preis=preis(x), **wo, zimmer=zahl(such(r"\d{5} [^|]+\| (\d+) \|", x)),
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
            if e.get("propertyType") != "house" or e.get("propertyMarketingType") != "sale" or not (wo := lage(" ".join(orte))):
                continue
            wert = lambda d, feld: ((d or {}).get(feld) or {}).get("min")
            fotos = e.get("uploadCareImageIds")
            liste.append(haus(
                f"https://www.engelvoelkers.com/de/de/exposes/{e['id']}", e["profile"]["title"], **wo, preis=wert(e.get("price"), "salesPrice"), wohnflaeche=wert(e.get("area"), "livingSurface"),
                grundstueck=wert(e.get("area"), "plotSurface"), zimmer=wert(e, "rooms"), anbieter=[e.get("shopName") or "Engel & Völkers"],
                bauzustand="PROJECTED" if e.get("isDevelopmentProject") or e.get("isDevelopmentUnit") else "",
                bild=f"https://uploadcare.engelvoelkers.com/{fotos[0]}/-/resize/640x/" if fotos else None))
    return liste


def sparkasse(t):
    """Trefferliste 'Bad Düben + 10 km' als JSON, mit Koordinaten"""
    if '"totalItems":' not in t:
        raise ValueError("Datenblock nicht gefunden, Seitenaufbau geändert?")
    liste, lesen = {}, json.JSONDecoder()
    for m in re.finditer(r'\{"id":"[^"]+","estateSubTypeId"', t):
        e, _ = lesen.raw_decode(t, m.start())
        wo = lage(e.get("subtitle"))
        if not wo or e.get("objectType") != "house" or e.get("marketingType") != "buy":
            continue
        werte = {f["name"]: zahl(such(r"([\d.,]+)", f.get("value") or "")) for f in e.get("mainFacts") or []}  # im Feld "numeric" fehlt das Komma
        liste[e["id"]] = haus(
            f"https://immobilien.sparkasse.de/expose/{e['id']}.html", text(e["title"]), **wo, preis=preis(e.get("price") or ""), wohnflaeche=werte.get("livingSpace"),
            grundstueck=werte.get("propertySpace"), zimmer=werte.get("roomNumber"), bild=next(iter(e.get("images") or []), None))
        if e.get("lat") and e.get("lng"):
            liste[e["id"]].update(km=luftlinie(e["lat"], e["lng"]), punkt=(e["lat"], e["lng"]))
    return list(liste.values())


def maklerkontor(t):
    liste = []
    for k in _karten(r'(?=<h2 class="smallsubtitle">)', t.split("Aktuelle Mietobjekte")[0]):
        x = " | ".join(felder(k))
        wo, titel = lage((such(r"Anschrift: \| (.*?\d{5} [^|]+)", x) or "").replace("|", " ")), x.split(" | ")[0]
        if not wo or "Kaufpreis" not in x or re.search(r"wohnung|\bETW\b|büro|praxis|gewerbe|grundstück", titel, re.I):
            continue
        wert = lambda feld: zahl(such(rf"{feld}: \| (?:ca\. )?([\d.,]+)", x))
        liste.append(haus("https://www.bitterfeld-maklerkontor.de/immobilienangebote#" + re.sub(r"\W+", "-", titel.lower()), titel, **wo, preis=wert("Kaufpreis"), wohnflaeche=wert("Wohnfläche"),
                          grundstueck=wert("Grundstück"), zimmer=wert("Zimmer"), bild=such(r'<img[^>]+src="(https://assets\.coco-online\.de/[^"]+)"', k), anbieter=["Maklerkontor Bitterfeld-Köthen"]))
    return liste


def bhimmo(t):
    liste = []
    for k in _karten(r"(?=<article\b)", t):
        x = " | ".join(felder(k))
        link, titel = such(r'href="(/properties/[^"]+)"', k), text(such(r"<h3[^>]*>(.*?)</h3>", k) or "")
        wo = lage(such(r"Zum Kauf \| ([^|]+)", x))
        if not wo or not link or re.search(r"grundstück in|baugrundstück|wohnung\b", titel, re.I):
            continue
        liste.append(haus(urljoin("https://bh-immo.de", link), titel, **wo, preis=preis(x), wohnflaeche=zahl(such(r"([\d.,]+) \| m²", x)), zimmer=zahl(such(r"([\d.,]+) \| Zimmer", x)), anbieter=["BH Immo"]))
    return liste


def meinestadt(t):
    """Zeigt Immowelt-Anzeigen nach Entfernung sortiert und verlinkt direkt dorthin."""
    liste = []
    for k in _karten(r'(?=<div data-component="MsResultListItem")', t):
        x = " | ".join(felder(k))
        link = such(r'aria-label="Go to estate" href="([^"?]+)', k)
        wo = lage(text(such(r'<span class="mb-16 truncate[^"]*">(.*?)</span>', k) or ""))
        if not link or not wo:
            continue
        liste.append(haus(html.unescape(link), text(such(r'data-component="MsHeadline"[^>]*>(.*?)</span>', k) or ""), **wo, preis=preis(x), wohnflaeche=zahl(such(r"\| ([\d.,]+) m²", x)),
                          zimmer=zahl(such(r"\| ([\d.,]+) Zimmer", x)), bild=html.unescape(such(r'<img[^>]+src="(https://[^"]+)"', k) or "") or None))
    return liste


def immobilo(t):
    liste = []
    for k in _karten(r'(?=<a\s+class="js-item-title-link)', t):
        feld = lambda n: html.unescape(such(rf'\bdata-{n}="([^"]*)"', k) or "")
        wo = lage(feld("address"))
        x = " | ".join(felder(k))
        if not wo or not feld("url") or "Kapitalanlage" in (such(r"Immobilientyp: ([^|]+)", x) or ""):
            continue
        liste.append(haus(urljoin("https://www.immobilo.de", feld("url")), feld("title"), **wo, preis=preis(feld("price")), wohnflaeche=zahl(feld("space")), zimmer=zahl(feld("rooms")), bild=feld("image") or None,
                          typ=(such(r"Immobilientyp: ([^|]+)", x) or "").strip(), text=(such(r"Immobilientyp: [^|]+\|(.*)", x) or "").replace(" | ", " ")[:3000], portal=such(r"Quelle: \| ([^|]+)", x)))
    return liste


KUNSTTITEL = re.compile(r"haus zum kaufen|^haus - \d|^\d+ schlafzimmer |\b(?:LS)?\d{9}$|^über diese immobilie$|^haus „", re.I)  # von Sammelsuchen erzeugt


def nestoria(t):
    m = re.search(r'<script type="application/ld\+json">(\[.*?\])</script>', t, re.S)
    orte = {}
    for block in json.loads(m[1]) if m else []:
        for e in block.get("about") or []:
            a = e.get("address") or {}
            orte[e.get("name")] = f"{a.get('postalCode') or ''} {a.get('addressLocality') or ''}"
    liste = []
    for k in _karten(r'(?=<article class="property-snippet)', t):
        titel, nummer = text(such(r'class="property-title">(.*?)</div>', k) or ""), such(r'data-id="([^"]+)"', k)
        wo = lage(orte.get(titel) or text(such(r'<span class="highlight">(.*?)</span>', k) or ""))
        if not wo or 'data-operation-type="SALE"' not in k:
            continue
        x, beschreibung = " | ".join(felder(k)), text(such(r'property-description-full">(.*?)</div>', k) or "")
        wo["ortsteil"] = wo["ortsteil"] or ortsteil(titel, beschreibung, wo["ort"])
        if KUNSTTITEL.search(titel) and wo["ort"] in ("Muldestausee", "Schönwölkau") and not wo["ortsteil"]:
            continue  # weder Ortsteil noch Wohnfläche: nicht zuzuordnen
        liste.append(haus(f"https://www.nestoria.de/adclickdetail/{nummer}", titel, **wo, preis=preis(such(r'property-cover-price">(.*?)</div>', k) or ""), wohnflaeche=zahl(such(r"\| ([\d.,]+) \| m² \|", x)),
                          zimmer=zahl(such(r"\| ([\d.,]+) \| Zimmer \|", x)), text=beschreibung, eingestellt=vor_tagen(such(r'published-date">(.*?)</span>', k) or ""),
                          bild=such(r'<img[^>]+src="(https://images\.nestoria\.com/[^"]+)"', k), portal=text(such(r'source-name">(.*?)</span>', k) or "")))
    return liste


# ---------- Exposés: liefern Baujahr, Grundstück und Heizung ----------
_ENDE = re.compile(r"Durch das Absenden|Ähnliche Immobilien|Kontaktieren Sie uns bei Bedarf|Ich stimme der Verarbeitung|Bildergalerie|Sie wünschen sich unverbindliche Konditionen")


def details(url, t):
    x = _ENDE.split(" | ".join(felder(t[t.find("<h1"):] if "<h1" in t else t)))[0]
    jahr = such(r"(?<!Energiepass )Baujahr:? \| (\d{4})", x)
    d = dict(baujahr=int(jahr) if jahr else None, grundstueck=zahl(such(r"Grundstück(?:sfläche| ca\.)?:? \| ~?([\d.,]+) m²", x)),
             wohnflaeche=zahl(such(r"Wohnfläche(?: ca\.)?:? \| ~?([\d.,]+) m²(?! (?:\| )?Grundst)", x)), haustyp=such(r"Haustyp \| ([^|]+)", x),
             zustand=(such(r"(?:Objektz|\| Z)ustand:? \| ([^|]+)", x) or "").strip())
    punkt, merkmale = None, ""
    vermietet = " vermietet" if "| Aktuell vermietet |" in x + " |" else ""  # Häkchen bei Kleinanzeigen
    if "kleinanzeigen.de" in url:
        volltext = text(such(r'id="viewad-description-text"[^>]*>(.*?)</p>', t) or "")
        d["beschreibung"] = volltext[:3000]
        galerie = [such(r'"(https://img\.kleinanzeigen\.de/api/v1/prod-ads/images/[^"?]+)', g) for g in re.split(r'class="galleryimage-element(?: [^"]*)?"\s+data-ix', t)[1:]]
        d["fotos"] = [f"{f}?rule=$_59.AUTO" for f in dict.fromkeys(filter(None, galerie))][:MAX_FOTOS]
        merkmale = " | ".join(re.findall(r'<li[^>]*class="[^"]*checktag[^"]*"[^>]*>\s*([^<]+)', t))
        x += " | " + volltext
        if such(r'id="street-address"[^>]*>\s*([^<\s])', t):  # nur mit Straße ist die Koordinate genau, sonst liegt sie irgendwo im Ort
            punkt = tuple(float(such(rf'og:{k}" content="([\d.]+)', t) or 0) for k in ("latitude", "longitude")) + (True,)
    else:
        volltext = x.replace(" | ", " ")
    d = {k: (v.strip() if isinstance(v, str) else v) for k, v in d.items() if (v or k == "fotos") and v != "No information"}
    return dict(d, heizung=heizung.erkennen(volltext), ortsteil=ortsteil("", volltext), hinweise=bestand.haken(volltext + vermietet), ausstattung=bestand.ausstattung(f"{volltext} | {merkmale}" if merkmale else x if "kleinanzeigen.de" not in url else volltext),
                punkt=punkt if punkt and all(punkt) else None, sanierung=bestand.sanierung(volltext), **provision(x))


def provision(x):
    """Käuferprovision in Prozent (0 = keine) oder als Betrag; leer, wenn die Höhe nirgends steht."""
    for feld in re.findall(r"(?:Käuferprovision|Provision für Käufer|Anmerkung zur Provision|\| Provision):? \| ([^|]+)", x) + re.findall(r"Käuferprovision(?: beträgt|:) ([^|]{1,40})", x):
        prozent, betrag = re.match(r"(?:Die Käuferprovision beträgt )?(\d+(?:[.,]\d+)?) ?%", feld), re.match(r"([\d.]+(?:,\d\d)?) (?:EUR|Euro|€)", feld)
        if prozent:
            wert = float(prozent[1].replace(",", "."))
            return dict(provision=round(wert * 1.19, 2) if re.match(r"[\d.,]+ ?% (?:zzgl|zuzüglich|plus)", feld) else wert)
        if betrag:
            return dict(provision_euro=zahl(betrag[1]))
        if re.match(r"provisionsfrei|keine", feld, re.I):
            return dict(provision=0)
    return {}


_IW = "https://www.immowelt.de/suche/kaufen/haus/{}sachsen/bad-duben-04849/ad08de10201"
_IW_ORT = "https://www.immowelt.de/suche/{}/haeuser/kaufen"
_KA = "https://www.kleinanzeigen.de/s-haus-kaufen/{}/{}c208l{}"
_SP = "https://immobilien.sparkasse.de/immobilien/treffer?estateTypeGroupingId=396&marketingType=buy&{}perimeter=10&sortBy=default_asc&usageType=residential&zipCityEstateId=51.59167%2F12.58528%2F0__Bad%20D%C3%BCben"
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
    dict(id="maklerkontor", name="Maklerkontor Bitterfeld-Köthen", art="Makler, Bitterfeld", leser=maklerkontor, leer_ok=True, start="https://www.bitterfeld-maklerkontor.de/immobilienangebote",
         abrufe=["https://www.bitterfeld-maklerkontor.de/immobilienangebote"]),
    dict(id="bhimmo", name="BH Immo", art="Makler, Bitterfeld-Wolfen", leser=bhimmo, leer_ok=True, start="https://bh-immo.de/properties", abrufe=["https://bh-immo.de/properties"]),
    dict(id="immowelt", name="Immowelt / Immonet", art="Portal", leser=immowelt, start=_IW.format(""),
         abrufe=[_IW.format(s) for s in ("", "einfamilienhaus/", "doppelhaus/", "bungalow/", "mehrfamilienhaus/", "renovierungsbeduerftig/", "mit-keller/")]
         + [_IW_ORT.format(o) for o in ("laussig", "zschepplin", "loebnitz-b-delitzsch", "schoenwoelkau", "schwemsal", "roesa", "krina", "soellichau", "135059")]  # 135059 = Muldestausee
         + ["https://www.immowelt.de/suche/kaufen/haus/grafenhainichen-06772/tornau-6772/nbh2de63039"]),
    dict(id="sparkasse", name="Sparkassen-Immobilien", art="Sparkassen, LBS und Partner", leser=sparkasse, start=_SP.format(""),
         abrufe=[_SP.format(f"page={n}&" if n > 1 else "") for n in range(1, 21)], seiten=lambda t: int(such(r'"pageCount":(\d+)', t) or 1)),
    dict(id="kleinanzeigen", name="Kleinanzeigen", art="Portal", leser=kleinanzeigen, start="https://www.kleinanzeigen.de/s-haus-kaufen/bad-dueben/c208l3923",
         abrufe=[_KA.format("bad-dueben", "", 3923), _KA.format("04849", "seite:2/", 3923), _KA.format("04849", "seite:3/", 3923), _KA.format("laussig", "", 29869), _KA.format("muldestausee", "", 19274),
                 _KA.format("muldestausee", "seite:2/", 19274), _KA.format("04838", "", 3922), _KA.format("04838", "seite:2/", 3922)]),
    dict(id="ohnemakler", name="ohne-makler.net", art="Portal, Verkauf von privat", leser=ohnemakler, leer_ok=True, start="https://www.ohne-makler.net/immobilien/haus-kaufen/sachsen/bad-duben/",
         abrufe=["https://www.ohne-makler.net/immobilien/haus-kaufen/sachsen/bad-duben/"]),
    dict(id="engel", name="Engel & Völkers", art="Maklerkette", leser=engel, leer_ok=True, start="https://www.engelvoelkers.com/de/de/immobilien/res/kaufen/haus/sachsen/bad-dueben",
         abrufe=["https://www.engelvoelkers.com/de/de/immobilien/res/kaufen/haus/sachsen/bad-dueben"]),
    dict(id="regio24", name="Regionalimmobilien24", art="Portal", leser=regio24, leer_ok=True, start="https://www.regionalimmobilien24.de/nordsachsen/bad-dueben/kaufen/haus/",
         abrufe=["https://www.regionalimmobilien24.de/nordsachsen/bad-dueben/kaufen/haus/", "https://www.regionalimmobilien24.de/nordsachsen/laussig/kaufen/haus/"]),
    dict(id="immosuchmaschine", name="Immosuchmaschine", art="Sammelsuche, auch ImmoScout24", leser=immosuchmaschine, start="https://www.immosuchmaschine.de/g/04849-bad-dueben/haus-kaufen",
         abrufe=["https://www.immosuchmaschine.de/g/04849-bad-dueben/haus-kaufen", "https://www.immosuchmaschine.de/g/04849-bad-dueben/einfamilienhaus-kaufen", "https://www.immosuchmaschine.de/g/04838-laussig/haus-kaufen",
                 "https://www.immosuchmaschine.de/g/04509-loebnitz/haus-kaufen", "https://www.immosuchmaschine.de/g/06774-muldestausee/haus-kaufen"]),
    dict(id="trovit", name="Trovit", art="Sammelsuche, auch immobilien.de", leser=trovit, start="https://de.trovit.com/immobilien/haus-bad-d%C3%BCben",
         abrufe=["https://de.trovit.com/immobilien/haus-bad-d%C3%BCben", "https://de.trovit.com/immobilien/haus-lau%C3%9Fig", "https://de.trovit.com/immobilien/haus-muldestausee", "https://de.trovit.com/immobilien/schwemsal"]),
    dict(id="immobilo", name="immobilo", art="Sammelsuche, auch ImmoScout24", leser=immobilo, start="https://www.immobilo.de/kaufen/haus/bad-dueben",
         abrufe=[f"https://www.immobilo.de/kaufen/haus/{o}" for o in ("bad-dueben", "laussig", "muldestausee")]),
    dict(id="nestoria", name="Nestoria", art="Sammelsuche", leser=nestoria, start="https://www.nestoria.de/immobilien/kaufen/bad-dueben",
         abrufe=[f"https://www.nestoria.de/immobilien/kaufen/{o}" for o in ("bad-dueben", "bad-dueben?page=2", "laussig", "zschepplin", "muldestausee")]),
    dict(id="meinestadt", name="meinestadt.de", art="Portal, zeigt Immowelt-Anzeigen", leser=meinestadt, start="https://www.meinestadt.de/bad-dueben/immobilien/haus-kaufen",
         abrufe=[f"https://www.meinestadt.de/{o}" for o in ("bad-dueben/immobilien/haus-kaufen", "bad-dueben/immobilien/haus-kaufen?page=2", "laussig/immobilien/haus-kaufen", "zschepplin/immobilien/haus-kaufen", "muldestausee/immobilien/haus-kaufen")]),
    dict(id="markt", name="markt.de", art="Portal", leser=markt, start="https://www.markt.de/bad-dueben/immobilien/kaufen/haeuser/",
         abrufe=[f"https://www.markt.de/{o}/immobilien/kaufen/haeuser/" for o in ("bad-dueben", "laussig", "muldestausee")]),
    dict(id="1a", name="1A-Immobilienmarkt", art="Portal", leser=eins_a, start="https://www.1a-immobilienmarkt.de/suchen/bad-dueben/haus-kaufen.html",
         abrufe=["https://www.1a-immobilienmarkt.de/suchen/bad-dueben/haus-kaufen.html"]),
    dict(id="zvg", name="ZVG-Portal der Justiz", art="Zwangsversteigerungen", leser=zvg, leer_ok=True, start="https://www.zvg-portal.de/index.php?button=Termine%20suchen",
         abrufe=[("https://www.zvg-portal.de/index.php?button=Suchen", dict(_ZVG, land_abk=land, plz=plz)) for land, plz in (("sn", "04849"), ("sn", "04838"), ("sn", "04509"), ("st", "06774"), ("st", "06905"), ("st", "06772"))]),
    dict(id="zvg24", name="Zvg24", art="Zwangsversteigerungen, Ersatz für das Justizportal", leser=zvg24, leer_ok=True, start="https://www.zvg24.net/zwangsversteigerung/bad-dueben",
         abrufe=["https://www.zvg24.net/zwangsversteigerung/bad-dueben"] + [f"https://www.zvg24.net/zwangsversteigerung/bad-dueben?page={n}" for n in (2, 3, 4)],
         seiten=lambda t: int(such(r"Seite \d+ von (\d+)", text(t)) or 1)),
    dict(id="kip", name="Kommunales Immobilienportal", art="Stadt Bad Düben", leser=kip, leer_ok=True, start="https://www.kip.net/sachsen/bad-dueben",
         abrufe=["https://www.kip.net/sachsen/bad-dueben"]),
]
RANG = {q["id"]: i for i, q in enumerate(QUELLEN)}

# Lehnen automatische Abrufe ab oder haben keine lesbare Trefferliste. Sie werden nicht umgangen, sondern verlinkt.
NUR_LINK = [
    ("ImmoScout24", "https://www.immobilienscout24.de/Suche/de/sachsen/nordsachsen-kreis/bad-dueben/haus-kaufen"),
    ("immobilien.de", "https://www.immobilien.de/"),
    ("Busch Immobilien", "https://www.busch-immobilien-leipzig.de/"),
    ("HausHirsch", "https://haushirsch.de/suche/"),
    ("Estelle Immobilien", "https://estelle-immobilien.de/immobilien-angebote/"),
    ("Heimat Makler", "https://www.heimat-makler.de/immobilien/"),
    ("Senger & Frank, Dessau", "https://ivc-frank.de/immobilienangebote.html"),
    ("Quoka", "https://www.quoka.de/immobilien/haus-kaufen/"),
    ("LVZ-Immo", "https://www.lvz-immo.de/"),
]
