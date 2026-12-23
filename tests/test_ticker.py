import contextlib
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import bestand
import heizung
import hochwasser
import plaene
import quellen
import sammeln
import umkreis
from robots import erlaubt

HEUTE = date(2026, 12, 22)


def h(titel="", **k):
    return quellen.haus(k.pop("url", "https://x.de/" + titel), titel, **k)


class Filter(unittest.TestCase):
    def status(self, *a, **k):
        baujahr_belegt = k.pop("baujahr_belegt", False)
        return bestand.einordnen(dict(h(*a, **k), baujahr_belegt=baujahr_belegt), HEUTE)[0]

    def test_neubau_wird_aussortiert(self):
        for fall in (
            dict(titel="Raumwunder 100 in Bad Düben", bauzustand="PROJECTED"),
            dict(titel="Endlich mehr Platz", anbieter=["Living Fertighaus GmbH"]),
            dict(titel="Dein Förderhaus wartet: massa + Grundstück + Top-Konditionen! inkl. PV"),
            dict(titel="Effizienzhaus 40! Ihr Traum-ScanHaus"),
            dict(titel="Neu errichteter Bungalow zum kleinen Preis!", baujahr=2023),
            dict(titel="Haus", baujahr=2027),
            dict(titel="Hier beginnt Ihre Familiengeschichte.", preis=423180),
            dict(titel="Modernes Design", anbieter=["massa haus - X"], baujahr=1995),  # Firmenjubiläum, kein Baujahr
        ):
            self.assertEqual(self.status(**fall), "neubau", fall)

    def test_bestand_bleibt(self):
        for fall in (
            dict(titel="Doppelhaushälfte in beliebter Wohnlage", baujahr=1936),
            dict(titel="gepflegter Bungalow (BJ 2021) mit Pool", baujahr=2021),
            dict(titel="Reihenhaus mit umfassendem Sanierungsbedarf"),
            dict(titel="Haus", bauzustand="MODERNISED"),
            dict(titel="Gebäude als Ausbauhaus mit Garagen", bauzustand="NEED_OF_RENOVATION"),
            dict(titel="Grundstück mit Haus", bauzustand="NO_INFORMATION", energieklasse="H"),
            dict(titel="Haus von 1998", anbieter=["XY Hausbau GmbH"], baujahr=1998, baujahr_belegt=True),
        ):
            self.assertEqual(self.status(**fall), "bestand", fall)

    def test_ohne_beleg_bleibt_unklar(self):
        self.assertEqual(self.status("Einfamilienhaus", bauzustand="NO_INFORMATION"), "unklar")
        self.assertEqual(self.status("Leerstehendes Gastronomiegebäude", text="saniert"), "unklar")

    def test_baujahr_im_text(self):
        for t, j in (("Baujahr ca. 1870 bietet", 1870), ("Das Haus wurde 1984 in", None), ("wurde errichtet 1984", 1984),
                     ("(BJ 2021)", 2021), ("Dieser im Jahr 2012 von einem", 2012), ("ca. 1963 errichtete", 1963), ("im Jahr 1920 errichtete und 1999 umfassend erweiterte Wohnhaus", 1920), ("13239 m²", None)):
            self.assertEqual(bestand.baujahr_aus_text(t), j, t)


class Lesen(unittest.TestCase):
    def test_zahlen(self):
        for s, w in (("1.187,3", 1187.3), ("83.85", 83.85), ("236.500", 236500), ("1.000", 1000), ("175,43", 175.43), ("", None), (None, None)):
            self.assertEqual(quellen.zahl(s), w, s)

    def test_preis(self):
        self.assertEqual(quellen.preis("€ 90.000,- Kaufpreis"), 90000)
        self.assertEqual(quellen.preis("295.000 € VB"), 295000)
        self.assertIsNone(quellen.preis("1.950 € /Mo."))

    def test_alter(self):
        self.assertEqual(quellen.vor_tagen("vor 5 Tagen", HEUTE), "2026-12-17")
        self.assertIsNone(quellen.vor_tagen("Vor 30+ Tagen", HEUTE))


class Heizung(unittest.TestCase):
    def test_arten(self):
        for t, a in (("Vaillant Gas-Brennwertheizung (Baujahr 2009)", ["Gas"]), ("Gaszentralheizung aus 2000", ["Gas"]), ("Heizungsanlage (Gastherme aus dem Jahr 2018)", ["Gas"]),
                     ("Beheizung erfolgt über eine Gas-Therme", ["Gas"]), ("Heizungsart: Zentralheizung - Wesentliche Energieträger: Gas Anbieter", ["Gas"]),
                     ("Ölzentralheizung der Firma Klöckner (1997) * Gasanschluss", ["Öl"]), ("1997 Buderus Öl-Heizung", ["Öl"]), ("Energieträger: Öl - Endenergie", ["Öl"]),
                     ("moderne Wärmepumpe, Wesentliche Energieträger: Strom", ["Wärmepumpe"]), ("Anschluss für Wärmepumpe", []), ("Wesentliche Energieträger: translation missing: de.p_labels.firing_types.Holz", ["Holz/Kohle"]), ("ältere Festbrennstoffheizung", ["Holz/Kohle"]),
                     ("Heizung mit Kohle/Holz zusätzlich Elektroheizungen", ["Holz/Kohle", "Strom"]), ("Fußbodenheizung in Küche und Bad, Glasfaser, Kaminofen", []), ("", [])):
            self.assertEqual(heizung.erkennen(t), a, t)


class Orte(unittest.TestCase):
    def test_ortsteil(self):
        for titel, t, o in (("Doppelhaushälfte in Bad Düben OT Hammermühle", "", "Bad Düben-Hammermühle"), ("Einfamilienhaus in Pressel zu verkaufen", "", "Laußig-Pressel"), ("", "Gemeinde Laußig mit ihrem Ortsteil Kossa", "Laußig-Kossa"),
                            ("", "in Bad Düben-Wellaune bietet", "Bad Düben-Wellaune"), ("", "Angebote bieten der Gasthof Hammermühle", "Bad Düben"), ("", "", "Bad Düben"), ("Haus in Pouch", "", "Bad Düben")):
            self.assertEqual(umkreis.ortsname("Bad Düben", umkreis.ortsteil(titel, t, "Bad Düben")), o, (titel, t))

    def test_adresse_und_entfernung(self):
        for a, o, km in (("06774 Muldestausee OT Rösa", "Muldestausee-Rösa", 7.3), ("04838 Hohenprießnitz", "Zschepplin-Hohenprießnitz", 6.7), ("04849 Bad Dueben", "Bad Düben", 0), ("04509, Löbnitz, Land Sachsen", "Löbnitz", 8.4),
                         ("06774 Muldenstausee", "Muldestausee", None), ("06774 Muldestausee (Pouch)", "Muldestausee-Pouch", umkreis.FERN), ("06905 Bad Schmiedeberg", "Bad Schmiedeberg", umkreis.FERN), ("06905 Bad Schmiedeberg OT Söllichau", "Bad Schmiedeberg-Söllichau", 5.7)):
            l = umkreis.lage(a)
            name = umkreis.ortsname(l["ort"], l["ortsteil"])
            self.assertEqual((name, umkreis.entfernung(name)), (o, km), a)
        for a in ("04838 Eilenburg", "18314 Löbnitz", "01277 Dresden Gruna", "", None):  # gleichnamige Orte woanders
            self.assertIsNone(umkreis.lage(a), a)

    def test_grenze(self):
        self.assertEqual([umkreis.drin(k) for k in (0, 10.4, 10.6, None, umkreis.FERN)], [True, True, False, False, False])
        self.assertAlmostEqual(umkreis.luftlinie(51.6166, 12.4988), 6.55, delta=.05)


class Makler(unittest.TestCase):
    """Kurze Ausschnitte im Aufbau der echten Trefferlisten."""

    def test_fn(self):
        karte = """<div class="property" role="listitem"><img src="https://www.fn-real-estate.de/wp-content/a.jpeg"><h3 class="property-title"> <a href="https://www.fn-real-estate.de/immobilien/{0}/">Haus mit Garten</a></h3>
            <div class="property-subtitle"> 04849 {1}, Einfamilienhaus </div><div>Zimmer:</div><div>5</div><div>Wohn&shy;fläche&nbsp;ca.:</div><div>160&#8239;m²</div><div>Grund&shy;stück&nbsp;ca.:</div><div>860&#8239;m²</div><div>{2}:</div><div>145.000&#8239;EUR</div></div>"""
        l = quellen.fn(karte.format("haus-efh-in-bad-dueben-kaufen-1", "Bad Düben", "Kaufpreis") + karte.format("haus-efh-mieten-2", "Bad Düben", "Miete") + karte.format("haus-dhh-kaufen-3", "Laußig", "Kaufpreis"))
        self.assertEqual([(h["preis"], h["wohnflaeche"], h["grundstueck"], h["zimmer"], h["typ"], h["ort"]) for h in l],
                         [(145000, 160, 860, 5, "Einfamilienhaus", "Bad Düben"), (145000, 160, 860, 5, "Einfamilienhaus", "Laußig")])
        self.assertTrue(l[0]["bild"])

    def test_willuhn(self):
        karte = """<div class="item-listing-wrap x"><a>Zu {0}</a><h2 class="item-title"> <a href="https://vvv-leipzig-immobilien.de/property/a{1}/">Ruhe &amp; Wald</a> </h2><li>99.900€</li><address>04849 Bad Düben</address>
            <span>Zimmer:</span> <span>1</span><span>40</span> <span>m²</span><li>{1}</li><a>Details</a></div>"""
        l = quellen.willuhn(karte.format("Verkaufen", "Bungalow") + karte.format("Vermieten", "Bungalow") + karte.format("Verkaufen", "Erdgeschosswohnung"))
        self.assertEqual([(h["titel"], h["preis"], h["wohnflaeche"], h["zimmer"], h["typ"]) for h in l], [("Ruhe & Wald", 99900, 40, 1, "Bungalow")])

    def test_regio24(self):
        karte = """<article id="oid-{0}"><h2 class="x">Haus am Park</h2><p class="listentry-adress y">{1} Laußig</p><i data-u="https://www.regionalimmobilien24.de/leipzig/kaufen/haus/{0}/"></i>
            <div>150.000,00 €</div><div>Kaufpreis</div><div>112,86 m²</div><div>Wohnfläche</div><div>4</div><div>Räume</div></article>"""
        l = quellen.regio24(karte.format("0995", "04849") + karte.format("0996", "04509"))
        self.assertEqual([(h["preis"], h["wohnflaeche"], h["zimmer"], h["ort"]) for h in l], [(150000, 112.86, 4, "Laußig")])

    def test_ohnemakler(self):
        karte = """<a class="z" href="/immobilie/{0}/" data-om-id="{0}"><span>120.000 €</span><h4 class="q">Haus mit Hof</h4><span>{1}</span><span>6</span><span>120m²</span><span>464m²</span></a>"""
        l = quellen.ohnemakler(karte.format(1, "04849 Bad Düben") + karte.format(2, "06901 Kemberg"))
        self.assertEqual([(h["preis"], h["zimmer"], h["wohnflaeche"], h["grundstueck"]) for h in l], [(120000, 6, 120, 464)])

    def test_sparkasse(self):
        e = dict(id="F1", estateSubTypeId="9", title="Haus &amp; Hof", subtitle="06774 Muldestausee", objectType="house", marketingType="buy", price="249.000 €", images=["https://b.de/1.jpg"], lat=51.62, lng=12.5,
                 mainFacts=[dict(name="livingSpace", value="238,8 m²", numeric=2388), dict(name="propertySpace", value="2.300 m²", numeric=2300), dict(name="roomNumber", value="6 Zi.", numeric=6)])
        t = '"totalItems":3 ' + " , ".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in (e, dict(e, id="F2", subtitle="04109 Leipzig"), dict(e, id="F3", marketingType="rent")))
        l = quellen.sparkasse(t)
        self.assertEqual([(h["titel"], h["preis"], h["wohnflaeche"], h["grundstueck"], h["zimmer"], h["ort"], round(h["km"])) for h in l], [("Haus & Hof", 249000, 238.8, 2300, 6, "Muldestausee", 7)])

    def test_maklerkontor(self):
        karte = """<h2 class="smallsubtitle">{0}</h2><b>Anschrift:</b><i>Dorfstr. 1</i><i>{1}</i><b>Wohnfläche:</b><i>ca. 190 m²</i><b>Zimmer:</b><i>7</i><b>{2}:</b><i>115.000 €</i>"""
        l = quellen.maklerkontor(karte.format("Zweifamilienhaus in Rösa", "06774 Muldestausee OT Rösa", "Kaufpreis") + karte.format("Eigentumswohnung", "06774 Muldestausee OT Rösa", "Kaufpreis") + karte.format("Haus", "06749 Bitterfeld", "Kaufpreis")
                                 + "Aktuelle Mietobjekte" + karte.format("Haus", "04849 Bad Düben", "Kaufpreis"))
        self.assertEqual([(h["titel"], h["preis"], h["wohnflaeche"], h["zimmer"], h["ortsteil"]) for h in l], [("Zweifamilienhaus in Rösa", 115000, 190, 7, "Rösa")])

    def test_bhimmo(self):
        karte = """<article><a href="/properties/{0}"><h3>{1}</h3></a><i>Zum Kauf</i><i>{2}</i><b>99.000 €</b><i>120</i> <i>m²</i><i>5</i> <i>Zimmer</i></article>"""
        l = quellen.bhimmo(karte.format(1, "Haus am Teich", "04849 Laußig") + karte.format(2, "Baugrundstück", "04849 Laußig") + karte.format(3, "Haus", "06766 Wolfen"))
        self.assertEqual([(h["url"], h["preis"], h["wohnflaeche"], h["zimmer"], h["ort"]) for h in l], [("https://bh-immo.de/properties/1", 99000, 120, 5, "Laußig")])

    def test_meinestadt(self):
        karte = """<div data-component="MsResultListItem"><a aria-label="Go to estate" href="https://www.immowelt.de/expose/{0}?x=1"></a><span data-component="MsHeadline" class="q">Haus</span><span class="mb-16 truncate y">{1}</span><i>180.000 €</i><i>92 m²</i><i>4 Zimmer</i></div>"""
        l = quellen.meinestadt(karte.format("a1", "04849 Laußig") + karte.format("a2", "04509 Delitzsch"))
        self.assertEqual([(h["url"], h["preis"], h["wohnflaeche"], h["zimmer"], h["ort"]) for h in l], [("https://www.immowelt.de/expose/a1", 180000, 92, 4, "Laußig")])

    def test_immobilo(self):
        karte = """<a
              class="js-item-title-link" data-url="/immobilien/h{0}" data-title="Haus" data-address="{1}" data-price="449.000 €" data-space="233,34" data-rooms="8"></a><i>Immobilientyp: {2}</i><p>Erbaut 1920</p>"""
        l = quellen.immobilo(karte.format(1, "04849 Bad Düben", "Einfamilienhaus") + karte.format(2, "04849 Bad Düben", "Kapitalanlage") + karte.format(3, "04109 Leipzig", "Villa"))
        self.assertEqual([(h["url"], h["preis"], h["wohnflaeche"], h["zimmer"], h["typ"]) for h in l], [("https://www.immobilo.de/immobilien/h1", 449000, 233.34, 8, "Einfamilienhaus")])

    def test_nestoria(self):
        kopf = '<script type="application/ld+json">' + json.dumps([dict(about=[dict(name="Bungalow", address=dict(postalCode="06774", addressLocality="Muldestausee")), dict(name="5 Schlafzimmer Haus 104910912", address=dict(postalCode="06774", addressLocality="Muldestausee"))])]) + "</script>"
        karte = """<article class="property-snippet" data-id="{0}" data-operation-type="{1}"><div class="property-title">{2}</div><div class="property-cover-price">520.000 €</div><i>120</i><i>m²</i><i>5</i><i>Zimmer</i>
            <div class="property-description-full">{3}</div></article>"""
        l = quellen.nestoria(kopf + karte.format("n1", "SALE", "Bungalow", "Haus im Ortsteil Krina (Gemeinde Muldestausee)") + karte.format("n2", "SALE", "5 Schlafzimmer Haus 104910912", "Schönes Haus") + karte.format("n3", "RENT", "Bungalow", "Krina"))
        self.assertEqual([(h["url"], h["preis"], h["ort"], h["ortsteil"]) for h in l], [("https://www.nestoria.de/adclickdetail/n1", 520000, "Muldestausee", "Krina")])

    def test_fotos_bei_kleinanzeigen(self):
        bild = '<div class="galleryimage-element{0}"\n data-ix="{1}"><script>{{"contentUrl":"https://img.kleinanzeigen.de/api/v1/prod-ads/images/a{1}?rule=$_59.JPG"}}</script><img src="https://img.kleinanzeigen.de/api/v1/prod-ads/images/a{1}?rule=$_59.AUTO"></div>'
        d = quellen.details("https://www.kleinanzeigen.de/x", "<h1>Haus</h1>" + bild.format(" current", 0) + bild.format("", 1) + '<li><img src="https://img.kleinanzeigen.de/api/v1/prod-ads/images/fremd?rule=$_2.AUTO"></li>')
        self.assertEqual([f[-14:] for f in d["fotos"]], ["a0?rule=$_59.AUTO"[-14:], "a1?rule=$_59.AUTO"[-14:]])
        self.assertEqual(quellen.details("https://www.kleinanzeigen.de/x", "<h1>Haus</h1>")["fotos"], [])

    def test_leere_seite_faellt_auf(self):
        for leser in (quellen.fn, quellen.willuhn, quellen.prill, quellen.regio24, quellen.ohnemakler, quellen.engel, quellen.sparkasse, quellen.maklerkontor, quellen.bhimmo, quellen.meinestadt, quellen.immobilo, quellen.nestoria):
            self.assertRaises(ValueError, leser, "<html><p>Wartungsarbeiten</p></html>")

    def test_expose(self):
        d = quellen.details("https://www.fn-real-estate.de/x", "<h1>Haus</h1><b>Grundstück ca.</b><i>860 m²</i><b>Wesentlicher Energieträger</b><i>Gas</i><b>Baujahr</b><i>1935</i><b>Baujahr lt. Energieausweis</b><i>1994</i>")
        self.assertEqual((d["baujahr"], d["grundstueck"], d["heizung"]), (1935, 860, ["Gas"]))
        # Baujahr aus der Überschrift einer empfohlenen fremden Anzeige darf nicht übernommen werden
        d = quellen.details("https://www.kleinanzeigen.de/x", '<h1>Ruhe</h1><p id="viewad-description-text">Wochenendhaus</p><h3>Familientraum | Baujahr 2000 | Wärmepumpe aus 2020</h3>')
        self.assertEqual((d.get("baujahr"), d["heizung"]), (None, []))
        d = quellen.details("https://www.regionalimmobilien24.de/x", "<h1>Haus</h1><b>Befeuerung</b><i>Befeuerung mit Oel</i><b>Energiepass Baujahr</b><i>1990</i>")
        self.assertEqual((d.get("baujahr"), d["heizung"]), (None, ["Öl"]))


class Haken(unittest.TestCase):
    def test_haken(self):
        for text, soll in [("Haus in ruhiger Lage - in 5 Jahren bezugsfrei", ["erst in 5 Jahren bezugsfrei"]), ("eines leerstehend, das andere vermietet", ["ganz oder teilweise vermietet"]),
                           ("Vermietet: nein Erbpachtobjekt nein Denkmalschutz: nein", []), ("nicht vermietet, kann vermietet werden, unvermietet", []), ("Vermietet: ja", ["ganz oder teilweise vermietet"]),
                           ("lebenslanges Wohnrecht, steht unter Denkmalschutz", ["Wohnrecht oder Nießbrauch", "Denkmal"]), ("kein Wohnrecht, nicht unter Denkmalschutz", []), ("Haus Herrenhaus Rittergut Denkmal", ["Denkmal"])]:
            self.assertEqual(bestand.haken(text), soll, text)

    def test_zustand(self):
        for angaben, text, soll in [(["NEED_OF_RENOVATION", "gepflegt"], "", "renovierungsbedürftig"), (["WELL_KEPT"], "Dach wurde saniert", "gepflegt"), ([None], "Dach wurde saniert", None),
                                    (["teil-/Vollrenovierungsbedürftig"], "", "renovierungsbedürftig"), (["Teil-/ Vollrenovierungsbeduerftig"], "", "renovierungsbedürftig"), (["Need of renovation"], "", "renovierungsbedürftig"),
                                    (["Sanierungsbeduerftig"], "", "sanierungsbedürftig"), (["teil-/vollsaniert"], "", "teilsaniert"), (["PARTLY_RENOVATED"], "", "teilsaniert"), (["FULLY_RENOVATED"], "", "saniert"),
                                    ([None], "kein Sanierungsstau", None), ([None], "Insbesondere die Werkstatt befindet sich in sanierungsbedürftigem Zustand. Stall", None), (["Need of renovation"], "gepflegt, jedoch modernisierungsbedürftig", "modernisierungsbedürftig"), (["NEED_OF_RENOVATION", "sanierungsbedürftig"], "", "sanierungsbedürftig"), (["NO_INFORMATION"], "mit Sanierungsbedarf", "sanierungsbedürftig")]:
            self.assertEqual(bestand.zustand(angaben, text), soll, (angaben, text))

    def test_provision(self):
        for x, soll in [("a | Käuferprovision | 3,57 % inkl. MwSt.", dict(provision=3.57)), ("a | Provision | 6.069,00 EUR | b", dict(provision_euro=6069)), ("a | Provision | Keine zusätzliche Käuferprovision", dict(provision=0)),
                        ("a | Provision | Mit Provision", {}), ("a | Käuferprovision | provisionspflichtig | Anmerkung zur Provision | Die Käuferprovision beträgt 3,00 % inkl.", dict(provision=3)), ("Gesamtprovision in Höhe von 7,14 %", {}), ("a | Käuferprovision | 3 % zzgl. MwSt.", dict(provision=3.57)), ("a | Provision | Mit Provision | Käuferprovision: 5.95% inkl. gesetzl. MwSt.", dict(provision=5.95))]:
            self.assertEqual(quellen.provision(x), soll, x)

    def test_laengste_fotoreihe(self):
        g = Dubletten().gruppen(("immowelt", h("Haus", preis=100000, wohnflaeche=90, fotos=["a"])), ("kleinanzeigen", h("Haus", preis=100000, wohnflaeche=90, fotos=["b", "c"])), ("sparkasse", h("Haus", preis=100000, wohnflaeche=90)))
        self.assertEqual([x["fotos"] for x in g], [["b", "c"]])

    def test_reserviert_nur_im_titel(self):
        g = Dubletten().gruppen(("willuhn", h("RESERVIERT: Haus am See", preis=1, text="Stellplatz reserviert")), ("willuhn", h("Haus am Wald", preis=9, text="Stellplatz reserviert")))
        self.assertEqual([x["hinweise"] for x in g], [["reserviert"], []])


class Robots(unittest.TestCase):
    R = "User-agent: *\nDisallow: */classified-search?*\nDisallow: /ad/\nAllow: /ad/ok$\n\nUser-agent: boese\nDisallow: /"

    def test_platzhalter(self):
        self.assertFalse(erlaubt(self.R, "https://a.de/classified-search?x=1"))
        self.assertTrue(erlaubt(self.R, "https://a.de/suche/kaufen"))
        self.assertFalse(erlaubt(self.R, "https://a.de/ad/1"))
        self.assertTrue(erlaubt(self.R, "https://a.de/ad/ok"))
        self.assertFalse(erlaubt(self.R, "https://a.de/", "boese"))


class Dubletten(unittest.TestCase):
    def gruppen(self, *haeuser):
        return sammeln.zusammenfuehren([dict(x, quelle=q) for q, x in haeuser])

    def test_selbes_haus_auf_mehreren_portalen(self):
        g = self.gruppen(("immowelt", h("DHH in beliebter Wohnlage", preis=130000, wohnflaeche=99.5, zimmer=4, grundstueck=729)),
                         ("kleinanzeigen", h("Doppelhaushälfte zu verkaufen", preis=130000, wohnflaeche=99.54, zimmer=4)),
                         ("reichenbach", h("Doppelhaushälfte", preis=125000, wohnflaeche=100, grundstueck=729, zimmer=4)))
        self.assertEqual(len(g), 1)
        self.assertEqual(len(g[0]["links"]), 3)

    def test_sammelsuche_ohne_flaeche(self):
        t = "In dem geplanten Gebiet befindet sich ein zweistöckiges massiv errichtetes Objekt mit zwei Garagen"
        g = self.gruppen(("immowelt", h("Gebäude als Ausbauhaus", preis=140000, wohnflaeche=350, text=t)), ("immobilo", h("Massives Objekt", preis=140000, text=t)),
                         ("nestoria", h("10 Schlafzimmer Haus Bad Düben LS107117012", preis=67000)), ("kleinanzeigen", h("Reihenhaus mit viel Platz", preis=67000, wohnflaeche=210)))
        self.assertEqual(sorted((x["titel"], x["wohnflaeche"]) for x in g), [("Gebäude als Ausbauhaus", 350), ("Reihenhaus mit viel Platz", 210)])

    def test_katalogpreis_daneben(self):
        g = self.gruppen(("immowelt", h("Stadtvilla individuell planen", preis=448690, wohnflaeche=151)), ("nestoria", h("8 Schlafzimmer Haus Bad Düben Deutschland 104910912", preis=449000)))
        self.assertEqual(len(g), 2)

    def test_gleicher_preis_in_anderem_ort_ist_ein_anderes_haus(self):
        g = self.gruppen(("immowelt", h("Haus A", preis=150000, wohnflaeche=120)), ("immowelt", h("Haus B", preis=150000, wohnflaeche=120, ort="Löbnitz")))
        self.assertEqual([(x["ort"], round(x["km"])) for x in g], [("Bad Düben", 0), ("Löbnitz", 8)])

    def test_verschiedene_haeuser_bleiben_getrennt(self):
        g = self.gruppen(("immowelt", h("Doppelhaushälfte A", preis=150000, wohnflaeche=125, zimmer=7, grundstueck=1400)),
                         ("immowelt", h("Einfamilienhaus B", preis=150000, wohnflaeche=112, zimmer=4, grundstueck=1580)))
        self.assertEqual(len(g), 2)


class Abruf(unittest.TestCase):
    def test_stummer_server_haelt_den_lauf_nicht_auf(self):
        class Netz:
            n = 0

            def holen(self, *a):
                self.n += 1
                raise sammeln.urllib.error.URLError("timed out")

        netz = Netz()
        treffer, stand = sammeln.quelle_lesen(netz, dict(id="zvg", name="", art="", start="", leser=quellen.zvg, abrufe=["https://a.de/%d" % i for i in range(6)]))
        self.assertEqual((netz.n, treffer, stand["ok"], stand["vollstaendig"]), (2, [], False, False))


class Ausstattung(unittest.TestCase):
    def test_erkennen(self):
        a = bestand.ausstattung
        self.assertEqual(a("Das Haus ist voll unterkellert. PV-Anlage (8,6 kW) | Fußbodenheizung im EG"), dict(fussboden=True, solar=True, keller=True))
        self.assertEqual(a("Der Bau ist nicht unterkellert"), dict(keller=False))
        self.assertEqual(a("unterkellert | nein | Solaranlage: nein"), dict(keller=False, solar=False))
        self.assertEqual(a("Ohne Keller, keine Fußbodenheizung."), dict(keller=False, fussboden=False))
        self.assertEqual(a("Badezimmer | Teilkeller | Garage"), dict(keller=True))
        self.assertEqual(a("Kein Garten. Der Keller ist trocken."), dict(keller=True))

    def test_nichts_erfinden(self):
        a = bestand.ausstattung
        self.assertEqual(a("Fußbodenbelag / Fliesen, Am Kellerberg 2, mit Erdkeller"), {})
        self.assertEqual(a("Das Dach ist für eine Photovoltaikanlage geeignet"), {})
        self.assertEqual(a("Vorbereitung für Solaranlage"), {})

    def test_kleinanzeigen_ohne_fremde_anzeigen(self):
        t = '<h1>Haus</h1><p id="viewad-description-text">Schönes Haus.</p><li class="checktag">Keller</li><div>Ähnliche Anzeigen: Haus mit PV-Anlage und Fußbodenheizung</div>'
        d = quellen.details("https://www.kleinanzeigen.de/s-anzeige/1", t)
        self.assertEqual((d["ausstattung"], d["punkt"]), (dict(keller=True), None))

    def test_mehrere_anzeigen_zusammen(self):
        a = dict(h("Altbau saniert", preis=100000, wohnflaeche=90), quelle="immowelt", ausstattung=dict(keller=False))
        b = dict(h("Altbau", url="https://k.de/7", preis=100000, wohnflaeche=90), quelle="kleinanzeigen", ausstattung=dict(keller=True))
        self.assertEqual(sammeln.zusammenfuehren([a, b])[0]["ausstattung"], dict(keller=True))


class Hochwasser(unittest.TestCase):
    def test_amtlich_gepruefte_punkte(self):
        """Gegen die Punktabfrage des LfULG vom 23.12.2026: Muldewiese, Kirchhof am Deich, Postweg"""
        p = hochwasser.pruefen
        wiese = p(51.5895, 12.577, True)
        self.assertEqual((wiese["stufe"], wiese["haeufig"], wiese["jahre"]), ("hoch", True, [2002, 2013]))
        self.assertEqual(p(51.59284, 12.55358, True)["stufe"], "deich")
        self.assertEqual(p(51.59658, 12.59364, True), dict(stufe="frei", genau=True))
        self.assertIsNone(p(52.5, 13.4, True))

    def test_lage_des_hauses(self):
        lage = lambda *g: sammeln.wasserlage([dict(dict(plz="04849", punkt=None, adresse=False), **x) for x in g], "Bad Düben", None)
        postweg = (51.59658, 12.59364)
        self.assertEqual(lage(dict(punkt=postweg))["genau"], False)
        self.assertEqual(lage(dict(punkt=postweg), dict(adresse=True))["genau"], True)
        self.assertEqual(lage(dict()), dict(stufe="ort", betroffen=True))
        self.assertEqual(lage(dict(punkt=(51.50, 12.70)))["stufe"], "ort")  # Punkt passt nicht zum Ort
        self.assertIsNone(lage(dict(plz="06774", punkt=postweg)))           # Sachsen-Anhalt


class Bauvorhaben(unittest.TestCase):
    HEUTE = "2026-12-23"

    def flaeche(self, l=12.60, b=51.60, d=.002):
        return dict(art="flaeche", teile=[[[l, b], [l + d, b], [l + d, b + d], [l, b + d], [l, b]]])

    def zusammen(self, **ebenen):
        leer = {n: [] for n in plaene.EBENEN}
        return [v for v in plaene.zusammenstellen({**leer, **ebenen}, self.HEUTE) if v["art"] != "wind"]

    def plan(self, name, jahr, nr=1, status="im Verfahren", **k):
        ms = int((date(jahr, 6, 1) - date(1970, 1, 1)).total_seconds() * 1000)
        return dict(dict(name=name, status=status, dat_ro=ms, rok_nr=nr, objectid=nr, gemeinde="Bad Düben, Stadt", shape_area=20000), **k)

    def test_abstand(self):
        f = self.flaeche()
        self.assertEqual(plaene.abstand(51.601, 12.601, f), 0)
        self.assertAlmostEqual(plaene.abstand(51.599, 12.601, f), 111, delta=2)       # 0,001 Grad südlich
        linie = dict(art="linie", teile=[[[12.60, 51.60], [12.61, 51.60]]])
        self.assertAlmostEqual(plaene.abstand(51.601, 12.605, linie), 111, delta=2)   # Lot auf die Strecke, nicht zum Endpunkt
        ring = dict(art="flaeche", teile=[*self.flaeche(d=.01)["teile"], *self.flaeche(12.604, 51.604, .002)["teile"]])
        self.assertGreater(plaene.abstand(51.605, 12.605, ring), 50)                  # im Loch der Fläche

    def test_runden(self):
        self.assertEqual([plaene.runden(m) for m in (0, 20, 449, 960, 1100, 1300, 2749)], [0, 100, 400, 1000, 1000, 1500, 2500])

    def test_arten_und_namen(self):
        for name, typ, art in (("BPlan Agrar-Photovoltaik Pristäblich", "", "solar"), ("V-BPlan Laußig Solarpark Pressel", "S", "solar"), ("BPlan sonstiges Sondergebiet Biogasanlage Wannewitz", "", "energie"),
                               ("BPlan B-Zentrum Einzelhandelsstandort Dommitzscher Straße", "S", "handel"), ("BPlan Krautgärten", "W", "wohnen"), ("ErgSatz Pressener Straße", "", "wohnen"), ("BPlan Umnutzung alte Gärtnerei (Körbitzweg)", "", "sonst")):
            self.assertEqual(plaene.einordnen(name, typ), art, name)
        self.assertEqual(plaene.sauber("V-BPlan Laußig Solarpark Pressel"), "Laußig Solarpark Pressel")
        self.assertEqual(plaene.sauber("BPlan Nr. 22 Ferienhof Sausedlitz"), "Ferienhof Sausedlitz")

    def test_altes_und_erledigtes_faellt_weg(self):
        neu, alt = (self.plan("BPlan Neu", 2025, 1), self.flaeche()), (self.plan("BPlan Alt", 1998, 2), self.flaeche(12.7))
        self.assertEqual([v["name"] for v in self.zusammen(planung=[neu, alt])], ["Neu"])
        fertig = (self.plan("BPlan Neu", 2026, 3, "rechtskräftig"), self.flaeche())
        self.assertEqual([(v["name"], v["stand"]) for v in self.zusammen(planung=[neu], in_kraft=[fertig])], [("Neu", "beschlossen, vielleicht schon gebaut")])
        zweimal = [(self.plan("BPlan Park, 2. Änderung", 2022, 4), self.flaeche()), (self.plan("BPlan Park, 2.Änderung", 2021, 5), self.flaeche())]
        self.assertEqual([v["id"] for v in self.zusammen(planung=zweimal)], ["4"])

    def test_kiesgrube(self):
        ms = lambda j: int((date(j, 12, 30) - date(1970, 1, 1)).total_seconds() * 1000)
        g = lambda bis: (dict(name="Kiessandtagebau Brösen", status="Aktiv", bp_bis=ms(bis), betriebsnu=6008, objectid=1, shape_area=1e6), self.flaeche())
        antrag = (self.plan("ABP Kiessandtagebau Brösen, Betr.-Nr.: 6008", 2023, thema_det="Abschlussbetriebsplan"), self.flaeche())
        (v,) = self.zusammen(kies=[g(2028), g(2030)], kies_antrag=[antrag])
        self.assertEqual((v["stand"], len(v["form"]["teile"])), ("Abbau genehmigt bis 2030, Abschluss beantragt", 2))
        self.assertEqual(self.zusammen(kies=[g(2025)]), [])

    def test_fehlermeldung_mit_status_200(self):
        with self.assertRaises(ValueError):
            plaene.lesen('{"error":{"code":500}}')

    def test_ausfall_laesst_alten_stand_stehen(self):
        with tempfile.TemporaryDirectory() as o:
            d = Path(o) / "plaene.json"
            d.write_text(json.dumps(dict(abruf="2026-12-01", vorhaben=[dict(id="1")])), "utf-8")
            def kaputt(url):
                raise OSError("keine Verbindung")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(plaene.erneuern(kaputt, d, self.HEUTE), [dict(id="1")])
            self.assertEqual(json.loads(d.read_text("utf-8"))["abruf"], "2026-12-01")
            d.write_text(json.dumps(dict(abruf="2026-12-22", vorhaben=[dict(id="1")])), "utf-8")
            self.assertEqual(plaene.erneuern(None, d, self.HEUTE), [dict(id="1")])    # erst nach drei Tagen wieder fragen
            gefragt = []
            with mock.patch.dict("os.environ", PLAENE_NEU="1"), contextlib.redirect_stdout(io.StringIO()):
                plaene.erneuern(gefragt.append, d, self.HEUTE)                          # von Hand angestoßen: sofort
            self.assertEqual(len(gefragt), 1)

    def test_lage_des_hauses(self):
        v = [dict(id="7", art="wohnen", form=self.flaeche(12.59364, 51.59658))]
        lage = lambda *g, v=v: sammeln.baulage([dict(dict(plz="04849", punkt=None, adresse=False), **x) for x in g], "Bad Düben", None, v)
        self.assertEqual(lage(dict(punkt=(51.597, 12.594), adresse=True)), dict(genau=True, nahe=[["7", 0]]))
        self.assertEqual(lage(dict())["genau"], None)
        self.assertIsNone(lage(dict(plz="06774", punkt=(51.597, 12.594))))
        self.assertIsNone(lage(dict(), v=[]))   # ohne Pläne nicht behaupten, dass nichts geplant ist

    def test_adresse_wird_bei_neuen_plaenen_nachgelesen(self):
        d = dict(ausstattung={}, karte=hochwasser.STAND, wasser=dict(stufe="frei", genau=True), plan="alt")
        u = "https://www.kleinanzeigen.de/s-anzeige/1"
        self.assertEqual([sammeln.vollstaendig(u, d, k) for k in ("alt", "neu", None)], [True, False, True])
        self.assertTrue(sammeln.vollstaendig(u, dict(d, wasser=None), "neu"))          # nie eine Adresse gehabt

    def test_windgebiete(self):
        w = json.loads(plaene.WIND.read_text("utf-8"))["gebiete"]
        self.assertEqual({g["id"] for g in w}, {"wind-13", "wind-14", "wind-16"})
        self.assertAlmostEqual(plaene.abstand(51.592, 12.585, w[0]["form"]), 2050, delta=60)


class Versteigerung(unittest.TestCase):
    KARTE = """<h1>Zwangsversteigerungen in Bad Düben</h1><article class="group x"><a href="https://www.zvg24.net/zwangsversteigerung/amtsgericht/leipzig/456-k-12-25/7">Bild</a>
      <span>118.000 €</span><h2 class="mt-1"><a>Einfamilienhaus</a></h2><p>04849 Bad Düben · Amtsgericht Leipzig</p><p>Termin 05.02.2027 Wfl. 99 m² Grundst. 757 m²</p></article>
      <article class="group x"><a href="https://www.zvg24.net/zwangsversteigerung/amtsgericht/leipzig/456-k-13-25/8">Bild</a><h2>Eigentumswohnung</h2><p>04849 Bad Düben · Amtsgericht Leipzig</p></article>
      <article class="group x"><a href="https://www.zvg24.net/zwangsversteigerung/amtsgericht/leipzig/456-k-14-25/9">Bild</a><h2>Reihenhaus</h2><p>04315 Leipzig · Amtsgericht Leipzig</p></article>"""

    def test_zvg24(self):
        (x,) = quellen.zvg24(self.KARTE)
        self.assertEqual((x["az"], x["preis"], x["wohnflaeche"], x["grundstueck"], x["versteigerung"], x["ort"]), ("456 K 12/25", 118000, 99, 757, "05.02.2027", "Bad Düben"))
        justiz = dict(x, url="https://www.zvg-portal.de/#1", wohnflaeche=None, titel="Zwangsversteigerung 456 K 12/25: Haus")
        self.assertTrue(sammeln.gleich(x, justiz))
        self.assertFalse(sammeln.gleich(x, dict(justiz, az="456 K 99/25")))


class Verlauf(unittest.TestCase):
    def lauf(self, haeuser, alt, jetzt, voll=True):
        stand = [dict(id="immowelt", vollstaendig=voll)]
        g = sammeln.zusammenfuehren([dict(x, quelle="immowelt") for x in haeuser])
        return dict(haeuser=sammeln.fortschreiben(g, alt, stand, jetzt))

    def test_preis_neu_und_verschwunden(self):
        a, b = h("Altbau saniert", preis=100000, wohnflaeche=90), h("Hof mit Scheune", preis=200000, wohnflaeche=150)
        s1 = self.lauf([a], {}, "2026-12-20T06:00:00+00:00")
        self.assertIsNone(s1["haeuser"][0]["entdeckt"])  # Erstlauf: nicht alles als "neu" melden
        s2 = self.lauf([dict(a, preis=90000), b], s1, "2026-12-21T06:00:00+00:00")
        alt = next(x for x in s2["haeuser"] if x["titel"] == a["titel"])
        self.assertEqual([p["preis"] for p in alt["preise"]], [100000, 90000])
        self.assertTrue(next(x for x in s2["haeuser"] if x["titel"] == b["titel"])["entdeckt"])
        s3 = self.lauf([b], s2, "2026-12-22T06:00:00+00:00", voll=False)
        self.assertIsNone(next(x for x in s3["haeuser"] if x["titel"] == a["titel"])["weg"])  # Quelle gestört
        s4 = self.lauf([b], s3, "2026-12-23T06:00:00+00:00")
        self.assertEqual(next(x for x in s4["haeuser"] if x["titel"] == a["titel"])["weg"], "2026-12-23")
        s5 = self.lauf([a, b], s4, "2026-12-24T06:00:00+00:00")
        self.assertEqual(len(s5["haeuser"]), 2)
        self.assertIsNone(next(x for x in s5["haeuser"] if x["titel"] == a["titel"])["weg"])

    def test_sammelsuche_mit_wechselnder_liste(self):
        """Einmal nicht in der Liste heißt bei einer Sammelsuche noch nicht verkauft, nach zwei Tagen schon."""
        def lauf(haeuser, alt, tag):
            g = sammeln.zusammenfuehren([dict(x, quelle="immobilo") for x in haeuser])
            return dict(haeuser=sammeln.fortschreiben(g, alt, [dict(id="immobilo", art="Sammelsuche", vollstaendig=True)], tag + "T06:00:00+00:00"))

        s = lauf([h("Altbau saniert", preis=100000, wohnflaeche=90)], {}, "2026-12-20")
        s = lauf([], s, "2026-12-22")
        self.assertIsNone(s["haeuser"][0]["weg"])
        s = lauf([], s, "2026-12-23")
        self.assertEqual(s["haeuser"][0]["weg"], "2026-12-23")

    def test_gesperrte_quelle(self):
        """GitHub kommt nicht an Kleinanzeigen heran: Link und Baujahr bleiben, laufen aber irgendwann ab."""
        iw = h("Doppelhaushälfte im Grünen", preis=130000, wohnflaeche=99)
        ka = h("DHH", url="https://k.de/1", preis=130000, wohnflaeche=99, baujahr=1936)
        nur_ka = h("Hof mit Scheune privat", url="https://k.de/2", preis=80000, wohnflaeche=140)

        def lauf(treffer, alt, tag, ka_ok):
            stand = [dict(id="immowelt", vollstaendig=True), dict(id="kleinanzeigen", vollstaendig=ka_ok)]
            g = sammeln.zusammenfuehren([dict(x, quelle=q) for q, x in treffer])
            return dict(haeuser=sammeln.fortschreiben(g, alt, stand, tag + "T06:00:00+00:00"))

        s = lauf([("immowelt", iw), ("kleinanzeigen", ka), ("kleinanzeigen", nur_ka)], {}, "2026-12-20", True)
        s = lauf([("immowelt", iw)], s, "2026-12-22", False)
        dhh = next(x for x in s["haeuser"] if len(x["links"]) == 2)
        hof = next(x for x in s["haeuser"] if x is not dhh)
        self.assertEqual((dhh["baujahr"], dhh["status"], hof["weg"]), (1936, "bestand", None))
        s = lauf([("immowelt", iw)], s, "2027-01-05", False)
        dhh, hof = (next(x for x in s["haeuser"] if x["id"] == i["id"]) for i in (dhh, hof))
        self.assertEqual((dhh["baujahr"], len(dhh["links"]), hof["weg"]), (1936, 1, "2027-01-05"))


if __name__ == "__main__":
    unittest.main()
