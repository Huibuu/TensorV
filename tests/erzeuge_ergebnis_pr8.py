"""Prüfdaten für PR8: rechnet einen Validierungsfall im Exact-Modus (alle Inkremente) und legt das Ergebnis mit
`praezise_auswertung.speichern` ab (Doku 51 § 11). Aufruf:
  venv\\Scripts\\python.exe tests\\erzeuge_ergebnis_pr8.py <Fall.json> <Ausgabeordner> [threads]
CPU (ccx/Gmsh), keine GPU; vorher die Rechensperre in koordination.md prüfen."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from src import fem_api                                                                      # noqa: E402
from src.postprocessing import praezise_auswertung as PA                                     # noqa: E402

fall, ordner = sys.argv[1], sys.argv[2]
threads = int(sys.argv[3]) if len(sys.argv) > 3 else 4
t0 = time.time()
erg = fem_api.praezise_rechnen(fall, inkremente="alle", threads=threads,
                               rueckmeldung=lambda f: print("  ", getattr(f, "phase", ""), getattr(f, "text", ""), flush=True))
print(f"Rechnung {time.time() - t0:.1f} s, Lastfälle {sorted(erg.lastfaelle)}", flush=True)
for nr, lf in erg.lastfaelle.items():
    print(f"LF{nr}: Schritte {len(lf.schritte)}, Inkremente {len(lf.inkremente)}, Verlaufspunkte {len(lf.verlauf)}", flush=True)
t0 = time.time()
n = PA.speichern(erg, ordner)
print(f"gespeichert: {n / 1e6:.2f} MB in {time.time() - t0:.1f} s -> {ordner}", flush=True)
