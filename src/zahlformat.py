"""BF3 (N141/N151/N158): gemeinsame Zahlendarstellung für Fenster, Bericht, Hinweistexte und Farbleisten.

Regeln: Dezimalkomma, gültige Stellen statt fester Nachkommastellen, nie Exponentenschreibweise („1.06e+03“), keine
Tausendertrennung und kein Punkt am Ende („369.“). Intern bleibt alles mit Punkt (Dateien, Eingabe, Rechnung)."""
import math
import re

# Eine Zahl mit Dezimalpunkt, die für sich steht (nicht Teil von 5.3.94, 2.23.1 oder dateiname1.5b).
_ZAHL_PUNKT = re.compile(r"(?<![\w.,])(\d+)\.(\d+)(?![\w.]|,\d)")


def komma(text):
    """Dezimalpunkt in Anzeigetexten durch ein Komma ersetzen („21.6 MPa“ → „21,6 MPa“). Versionsnummern (5.3.94),
    Namen mit Buchstaben und schon deutsche Zahlen bleiben unverändert."""
    return _ZAHL_PUNKT.sub(r"\1,\2", str(text))


def zahl(x, stellen=4):
    """Zahl mit `stellen` gültigen Stellen, Dezimalkomma, ohne Exponent und ohne Tausendertrennung; None/nan/inf → „–“."""
    if x is None:
        return "–"
    x = float(x)
    if not math.isfinite(x):
        return "–"
    if x == 0.0:
        return "0"
    dez = min(12, max(0, stellen - 1 - int(math.floor(math.log10(abs(x))))))
    return f"{x:.{dez}f}".replace(".", ",")


def prozent(p):
    """Prozentangabe mit 3 gültigen Stellen; unter 0,001 % „< 0,001 %“ (Rundungsrauschen), nicht berechenbar „–“."""
    if p is None or not math.isfinite(p):
        return "–"
    return "< 0,001 %" if abs(p) < 1e-3 else zahl(p, 3) + " %"


def formatiere(wert, fmt):
    """`format(wert, fmt)` (z. B. „.4g“, „.1f“) mit Dezimalkomma und ohne Exponentenschreibweise: Ein „g“-Format, das
    sonst „1.06e+03“ liefern würde, wird mit denselben gültigen Stellen ausgeschrieben."""
    wert = float(wert)
    if not math.isfinite(wert):
        return "–"
    if fmt and fmt.endswith(("g", "G")):
        try:
            stellen = int(fmt[fmt.index(".") + 1:-1]) if "." in fmt else 6
        except ValueError:
            stellen = 6
        s = format(wert, fmt)
        if "e" in s.lower():
            return zahl(wert, max(1, stellen))
        return s.replace(".", ",")
    return format(wert, fmt).replace(".", ",")


def leiste_stellen(lo, hi, n=5):
    """Nachkommastellen für Farbleisten-Beschriftung: so viele, dass benachbarte Marken (Abstand (hi−lo)/(n−1)) verschieden
    lesbar bleiben, höchstens 6, nie negativ. Ergibt ein printf-Format ohne Exponenten („%.1f“)."""
    try:
        lo, hi = float(lo), float(hi)
    except (TypeError, ValueError):
        return 2
    schritt = abs(hi - lo) / max(int(n) - 1, 1)
    if not math.isfinite(schritt) or schritt <= 0.0:
        return 2
    d = max(0, 2 - int(math.floor(math.log10(schritt))))     # 3 gültige Stellen beim Markenabstand
    return min(d, 6)


def leiste_format(lo, hi, n=5):
    """printf-Format für die Farbleiste („%.2f“), ohne Exponent und ohne abschließenden Punkt."""
    return f"%.{leiste_stellen(lo, hi, n)}f"
