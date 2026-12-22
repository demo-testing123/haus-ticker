"""robots.txt nach RFC 9309 auswerten, mit Platzhaltern (* und $).

Pythons urllib.robotparser kennt keine Platzhalter und gibt dadurch
Adressen frei, die der Anbieter ausdrücklich gesperrt hat.
"""
import re
from urllib.parse import urlsplit


def _regel(muster):
    ende = muster.endswith("$")
    if ende:
        muster = muster[:-1]
    ausdruck = ".*".join(re.escape(teil) for teil in muster.split("*"))
    return re.compile(ausdruck + ("$" if ende else ""))


def gruppen(text):
    """Liste von (Agenten, Regeln); aufeinanderfolgende User-agent-Zeilen teilen sich eine Gruppe."""
    ergebnis, agenten, regeln, offen = [], [], [], True
    for zeile in text.lstrip("\ufeff").splitlines():
        zeile = zeile.split("#", 1)[0].strip()
        if ":" not in zeile:
            continue
        feld, wert = (t.strip() for t in zeile.split(":", 1))
        feld = feld.lower()
        if feld == "user-agent":
            if not offen:
                ergebnis.append((agenten, regeln))
                agenten, regeln = [], []
            agenten.append(wert.lower())
            offen = True
        elif feld in ("allow", "disallow"):
            offen = False
            if wert and agenten:
                regeln.append((feld == "allow", wert))
    if agenten:
        ergebnis.append((agenten, regeln))
    return ergebnis


def erlaubt(text, url, agent="hausticker"):
    teile = urlsplit(url)
    pfad = (teile.path or "/") + ("?" + teile.query if teile.query else "")
    alle = gruppen(text)
    eigene = [r for a, regeln in alle if agent in a for r in regeln]
    if not any(agent in a for a, _ in alle):
        eigene = [r for a, regeln in alle if "*" in a for r in regeln]
    treffer = [(len(m), ja) for ja, m in eigene if _regel(m).match(pfad)]
    # längste Regel gewinnt, bei Gleichstand gilt "Allow"
    return max(treffer)[1] if treffer else True
