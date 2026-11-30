# testart: cpu
"""Auslastung und Sicherheit gegen Fließen (Q5): Rechenfunktionen gegen Handrechnung, ohne GPU.
Aufruf: venv\\Scripts\\python.exe tests\\test_festigkeit_felder.py

Handrechnung (Re = 250 MPa): σ = 100 / 200 / 500 / 0 MPa → Auslastung 40 / 80 / 200 / 0 %, Sicherheit 2,5 / 1,25 / 0,5 / 10 (gekappt).
Spröde (Rm = 200 MPa, S1 = 50 / 400): Auslastung 25 / 200 %, Sicherheit 4 / 0,5 – Von-Mises zählt dort nicht.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from src.postprocessing import festigkeit_felder as FF                  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


vm = np.array([100.0, 200.0, 500.0, 0.0])
one = np.zeros(4, dtype=np.int64)
S, U = FF.felder(vm, None, one, {0: (250.0, False)})
check("zäh, Re 250: Auslastung 40 / 80 / 200 / 0 %", np.allclose(U, [40.0, 80.0, 200.0, 0.0], atol=1e-12), U)
check("zäh, Re 250: Sicherheit 2,5 / 1,25 / 0,5 / 10 (gekappt)", np.allclose(S, [2.5, 1.25, 0.5, 10.0], atol=1e-12), S)
check("Auslastung und Sicherheit passen zusammen (S · Auslastung = 100 außer gekappt)", np.allclose((S * U)[:3], 100.0, atol=1e-9))

# zwei Bauteile: Stahl (Re 250, zäh) und Guss (Rm 200, spröde) – jeder Punkt mit dem Kennwert seines Bauteils
vm2 = np.array([100.0, 200.0, 300.0, 300.0])
s1 = np.array([90.0, 180.0, 50.0, 400.0])
part = np.array([0, 0, 1, 1])
kenn = {0: (250.0, False), 1: (200.0, True)}
S2, U2 = FF.felder(vm2, s1, part, kenn)
check("zwei Werkstoffe: Auslastung 40 / 80 / 25 / 200 % (spröde mit S1/Rm)", np.allclose(U2, [40.0, 80.0, 25.0, 200.0], atol=1e-12), U2)
check("zwei Werkstoffe: Sicherheit 2,5 / 1,25 / 4 / 0,5", np.allclose(S2, [2.5, 1.25, 4.0, 0.5], atol=1e-12), S2)
nw = FF.nachweis(vm2, s1, part, kenn, ["Stahl", "Guss"])
check("Nachweis je Bauteil: Stahl σ_vM,max 200 → 80 % / S 1,25; Guss σ1,max 400 → 200 % / S 0,5",
      abs(nw[0]["util"] - 80.0) < 1e-9 and abs(nw[0]["sf"] - 1.25) < 1e-12 and nw[0]["hyp"] == "σ_vM"
      and abs(nw[1]["util"] - 200.0) < 1e-9 and abs(nw[1]["sf"] - 0.5) < 1e-12 and nw[1]["hyp"] == "σ1", nw)

# Bauteil ohne Kennwert: NaN, kein Nachweis
S3, U3 = FF.felder(vm2, s1, part, {0: (250.0, False), 1: (None, False)})
nw3 = FF.nachweis(vm2, s1, part, {0: (250.0, False), 1: (None, False)}, ["Stahl", "Rest"])
check("Bauteil ohne Re: Felder NaN, Nachweis ohne Zahlen", np.isnan(S3[2:]).all() and np.isnan(U3[2:]).all()
      and nw3[1]["re"] is None, (S3, nw3[1]))
check("kein Bauteil mit Kennwert: keine Felder", FF.felder(vm, None, one, {0: (None, False)}) is None)

# Interpolation: nie die Sicherheit selbst – Mitte zwischen σ = 100 und 1000 MPa (Re 250) liegt bei σ = 550 → S = 0,4545
S_knoten = FF.sicherheit(np.array([100.0, 1000.0]), 250.0)
S_falsch = float(S_knoten.mean())                                      # lineare Interpolation der Sicherheit: 1,375 (über 1 → „sicher“)
S_richtig = float(FF.sicherheit(550.0, 250.0))
check("Mitte zwischen 100 und 1000 MPa: aus der Spannung 0,4545 (< 1), Interpolation der Sicherheit gäbe 1,375",
      abs(S_richtig - 250.0 / 550.0) < 1e-12 and S_falsch > 1.0 > S_richtig, f"{S_richtig:.4f} vs. {S_falsch:.4f}")

check("Ampel: S 2 grün, 1,5 grün, 1,2 gelb, 1,0 gelb, 0,99 rot",
      [FF.ampel(x) for x in (2.0, 1.5, 1.2, 1.0, 0.99)] == ["gruen", "gruen", "gelb", "gelb", "rot"])
check("Farbrichtung: Sicherheit umgekehrt (niedrig = rot), Auslastung normal (hoch = rot), Verschiebung jet",
      FF.farbkarte(FF.SAFETY_NAME) == "turbo_r" and FF.farbkarte(FF.UTIL_NAME) == "turbo" and FF.farbkarte("Verschiebung (mm)") == "jet")
check("feste Skalen: Auslastung 0 … 100 %, Sicherheit 1 … 3; kritische Seite magenta; andere Felder frei",
      FF.farbbereich(FF.UTIL_NAME) == (0.0, 100.0) and FF.farbbereich(FF.SAFETY_NAME) == (1.0, 3.0)
      and FF.farbgrenzen_farben(FF.UTIL_NAME) == (None, "magenta") and FF.farbgrenzen_farben(FF.SAFETY_NAME) == ("magenta", None)
      and FF.farbbereich("Spannung Von-Mises (MPa)") is None)

print("GESAMT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
