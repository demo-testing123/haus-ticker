"""LZ-String (Base64-Variante) entpacken. So liefert Immowelt die Trefferliste im HTML mit."""
_ZEICHEN = {c: i for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")}


def entpacken(text):
    stelle, maske, wert = 1, 32, _ZEICHEN[text[0]]

    def bits(anzahl):
        nonlocal stelle, maske, wert
        ergebnis = 0
        for potenz in range(anzahl):
            if wert & maske:
                ergebnis |= 1 << potenz
            maske >>= 1
            if maske == 0:
                maske = 32
                wert = _ZEICHEN[text[stelle]] if stelle < len(text) else 0
                stelle += 1
        return ergebnis

    art = bits(2)
    if art == 2:
        return ""
    wort = chr(bits(8 if art == 0 else 16))
    buch, groesse, frei, breite = {3: wort}, 4, 4, 3
    ausgabe = [wort]
    while stelle <= len(text) + 1:
        code = bits(breite)
        if code == 2:
            return "".join(ausgabe)
        if code in (0, 1):
            buch[groesse] = chr(bits(8 if code == 0 else 16))
            code = groesse
            groesse += 1
            frei -= 1
            if frei == 0:
                frei, breite = 1 << breite, breite + 1
        eintrag = buch[code] if code in buch else wort + wort[0]
        ausgabe.append(eintrag)
        buch[groesse] = wort + eintrag[0]
        groesse += 1
        frei -= 1
        wort = eintrag
        if frei == 0:
            frei, breite = 1 << breite, breite + 1
    raise ValueError("LZ-String unvollständig")
