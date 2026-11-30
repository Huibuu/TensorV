# testart: gpu
"""BF3 (Runde P, Welle 6): Zahlenformat, Bericht, Prüfliste. Teil 1: gemeinsame Zahlendarstellung (N141/N151/N158).
Aufruf: venv\\Scripts\\python.exe tests\\test_bf3.py (Dauer unter 5 s, keine GPU)."""
import os
import sys

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import zahlformat as ZF  # noqa: E402
from src import units as UN  # noqa: E402

ok = fail = 0


def pruefe(name, bedingung, info=""):
    global ok, fail
    if bedingung:
        ok += 1
        print(f"PASS  {name}")
    else:
        fail += 1
        print(f"FAIL  {name}  {info}")


# --- komma(): Dezimalpunkt in Anzeigetexten, Versionen und Namen bleiben
pruefe("komma Warntext", ZF.komma("erreicht 21.6 MPa (55.7 %), 5.4 mm") == "erreicht 21,6 MPa (55,7 %), 5,4 mm")
pruefe("komma Version bleibt", ZF.komma("Programmversion 5.3.94, Netz v2.3") == "Programmversion 5.3.94, Netz v2.3")
pruefe("komma schon deutsch", ZF.komma("24,09 MPa und 3.3 N") == "24,09 MPa und 3,3 N")

# --- zahl(): gültige Stellen, nie Exponent
pruefe("zahl 1060", ZF.zahl(1060.4) == "1060")
pruefe("zahl klein", ZF.zahl(0.00038191, 4) == "0,0003819", ZF.zahl(0.00038191, 4))
pruefe("zahl keine Exponentenschreibweise", "e" not in ZF.zahl(1.234e9) and "e" not in ZF.zahl(1.234e-9))

# --- formatiere(): g-Formate ohne Exponent, mit Komma
pruefe("formatiere .4g groß", ZF.formatiere(1.06e7, ".4g") == "10600000", ZF.formatiere(1.06e7, ".4g"))
pruefe("formatiere .1f", ZF.formatiere(3.28, ".1f") == "3,3")
pruefe("formatiere .3g", ZF.formatiere(0.656, ".3g") == "0,656")

# --- Einheitentexte (ue, mit_einheit) mit Komma
pruefe("mit_einheit Komma", UN.mit_einheit(0.7, "F", ".2g").startswith("0,7"), UN.mit_einheit(0.7, "F", ".2g"))
try:
    from src.fenster.hilfen import ue
    pruefe("ue Komma", ue(5.5, "S", ".1f") == "5,5 MPa", ue(5.5, "S", ".1f"))
except Exception as exc:                                    # pragma: no cover
    pruefe("ue importierbar", False, repr(exc))

# --- N160: Modellbaum-Kurztext behält die Einheit von h; Lager-Zusätze in Klammern fallen weiter weg
try:
    from src.fenster.hilfen import baum_kurztext
    t = baum_kurztext("Wärme [h = 10 W/(m²·K), T∞ = 23 °C]")
    pruefe("N160 Wärme-Zeile mit Einheit", t == "Wärme: h = 10 W/(m²·K), T∞ = 23 °C", t)
    t = baum_kurztext("Lager [Gelenk Achse (Translation gesperrt, Drehung um Achse frei)]")
    pruefe("Lager-Kurztext unverändert", t == "Lager: Gelenk Achse", t)
except Exception as exc:                                    # pragma: no cover
    pruefe("baum_kurztext importierbar", False, repr(exc))

# --- Farbleiste: Format ohne Exponent, ohne Punkt am Ende
for lo, hi in ((23.0, 1405.4), (95.4, 165.0), (0.0, 0.0444), (0.0, 1e6)):
    f = ZF.leiste_format(lo, hi)
    pruefe(f"Farbleisten-Format {lo}…{hi}", f.startswith("%.") and f.endswith("f"), f)
    marken = [f % (lo + i * (hi - lo) / 4) for i in range(5)]
    pruefe(f"Farbleiste Marken verschieden {lo}…{hi}", len(set(marken)) == 5, str(marken))
    pruefe(f"Farbleiste ohne Exponent/Endpunkt {lo}…{hi}", all("e" not in m and not m.endswith(".") for m in marken), str(marken))

print(f"\n{ok} PASS, {fail} FAIL")
sys.exit(1 if fail else 0)
