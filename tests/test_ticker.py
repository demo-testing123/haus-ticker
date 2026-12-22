import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import bestand
import heizung
import quellen
import sammeln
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
                     ("(BJ 2021)", 2021), ("Dieser im Jahr 2012 von einem", 2012), ("ca. 1963 errichtete", 1963), ("13239 m²", None)):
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
                     ("moderne Wärmepumpe, Wesentliche Energieträger: Strom", ["Wärmepumpe"]), ("Anschluss für Wärmepumpe", []), ("ältere Festbrennstoffheizung", ["Holz/Kohle"]),
                     ("Heizung mit Kohle/Holz zusätzlich Elektroheizungen", ["Holz/Kohle", "Strom"]), ("Fußbodenheizung in Küche und Bad, Glasfaser, Kaminofen", []), ("", [])):
            self.assertEqual(heizung.erkennen(t), a, t)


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

    def test_verschiedene_haeuser_bleiben_getrennt(self):
        g = self.gruppen(("immowelt", h("Doppelhaushälfte A", preis=150000, wohnflaeche=125, zimmer=7, grundstueck=1400)),
                         ("immowelt", h("Einfamilienhaus B", preis=150000, wohnflaeche=112, zimmer=4, grundstueck=1580)))
        self.assertEqual(len(g), 2)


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
