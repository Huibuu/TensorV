"""Validierungsfälle TM6 (Strahlung an die Umgebung und Wärmequelle im Bauteil, Doku 60 V9/V11): TH10, TH11 (Exact,
Gruppe „Präzise“) und TH10R, TH11R (Rapid, Rapid-Gruppe). Gleiche Modelle, Randbedingungen und Sollwerte in beiden Modi.

TH10 Stab 100 × 10 × 10 mm, λ 5 W/(m·K), 300 °C an einem Ende, Strahlung ε 0,8 an die Umgebung 20 °C am anderen Ende
     (V9): Bilanz λ(T₁ − T₂)/L = ε·σ·(T₂⁴ − T∞⁴) in Kelvin, σ = 5,670·10⁻¹¹ mW/(mm²·K⁴) → T₂ = 242,5405 °C (iterativ gelöst),
     Wärmestromdichte q = 2,873 kW/m², Verlauf linear.
TH11 Stab 100 × 10 × 10 mm, λ 50 W/(m·K), beide Enden 20 °C, Wärmequelle 5 W im ganzen Bauteil (V11): q_v = P/V = 0,5 mW/mm³;
     T_max = T_s + q_v·L²/(8λ) = 32,5 °C in der Mitte, T(x) = T_s + q_v·x·(L − x)/(2λ); je Seite fließen 2,5 W ab.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tm6.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Align, Box, export_step  # noqa: E402
from scipy.optimize import brentq  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
SIGMA = 5.670e-11                                              # mW/(mm²·K⁴)
KUNSTSTOFFARTIG = {"E": 3000.0, "nu": 0.35, "rho": 1.2, "alpha": 8e-5, "lam": 5.0, "c": 1400.0, "name": "Werkstoff (λ 5)"}
STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 50.0, "c": 440.0, "name": "Stahl (λ 50)"}
TEXT = {"temp_flaeche": "Temperatur auf Fläche (°C)", "strahlung": "Strahlung (Emissionsgrad, Umgebungstemperatur)"}
E_ = 1e-6
L = 100.0
TOL_EXACT, TOL_RAPID = 0.01, 0.02
_n = [0]


def rb(art, hashes, wert, anzeige, t_u=None):
    _n[0] += 1
    b = {"type": "thermal", "art": art, "subtype": TEXT[art], "value": wert, "hashes": hashes,
         "key": f"w_{_n[0]}_{hashes[0]}", "display": anzeige, "torque_center": None}
    if t_u is not None:
        b["t_umgebung"] = t_u
    return b


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center())]


def projekt(cad, bcs, mat, res=200, quellen=None):
    p = {"cad_path": cad, "material": dict(mat), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
         "resolution": res, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
         "bcs": bcs, "contacts": []}
    if quellen:
        p["waerme"] = {"bezugstemperatur": 23.0, "anfangstemperatur": {}, "quellen": quellen}
    return p


def sonde(name, x, soll, formel, feld="temp", tol=TOL_EXACT):
    return {"name": name, "field": feld, "point": [x, 5.0, 5.0], "expected": soll, "tol": tol, "formula": formel}


def bilanz(tol):
    return {"name": "Wärmebilanz zugeführt = abgeführt", "field": "bilanz", "point": [0, 5, 5], "expected": 1.0, "ref": 1.0,
            "tol": tol, "formula": "abgeführt/zugeführt = 1 (stationär)"}


def schreiben(fall, titel, proj, probes, exact, netz=None):
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        proj.setdefault("waerme", {"bezugstemperatur": 23.0, "anfangstemperatur": {}})["luft"] = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen": []}   # TW1: Literaturfälle sind wärmedicht
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": 1}
    if exact:
        meta.update(modus="praezise", netz=netz or {})
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen")


# ------------------------------------------------------------------------------------------- TH10 Strahlung
EPS, T1, TINF, LAM_A = 0.8, 300.0, 20.0, 5.0
T2 = brentq(lambda t: LAM_A * (T1 - t) / L - EPS * SIGMA * ((t + 273.15) ** 4 - (TINF + 273.15) ** 4), TINF, T1)
Q10 = LAM_A * (T1 - T2) / L                                    # mW/mm²
STEP10 = "TH10_Stab_Strahlung.stp"
export_step(Box(L, 10, 10, align=MIN), os.path.join(CASES, STEP10))
t10 = load_step_parts(os.path.join(CASES, STEP10))[0]
x0 = flaechen(t10, lambda c: abs(c.X) < E_)
xL = flaechen(t10, lambda c: abs(c.X - L) < E_)
bcs = [rb("temp_flaeche", x0, T1, "T = 300 °C"), rb("strahlung", xL, EPS, "ε = 0.8, T∞ = 20 °C", TINF)]
for fall, exact, tol, res in (("TH10_Stab_Strahlung", True, TOL_EXACT, 200), ("TH10R_Stab_Strahlung", False, TOL_RAPID, 200)):
    modus = "Exact-Modus" if exact else "Rapid-Modus"
    probes = [sonde("T an der Strahlungsfläche x = L", L, T2, "λ(T₁ − T₂)/L = ε·σ·(T₂,K⁴ − T∞,K⁴), σ = 5,670e-11 mW/(mm²·K⁴)", tol=tol),
              sonde("T bei x = 50", 50, T1 - Q10 * 50 / LAM_A, "T(x) = T₁ − q·x/λ", tol=tol),
              sonde("Wärmestromdichte", 50, 1000.0 * Q10, "q = λ·(T₁ − T₂)/L", feld="hfl", tol=tol),
              {"name": "Wärmestrom an die Umgebung (Strahlung)", "field": "waermestrom", "zeile": 1, "point": [0, 5, 5],
               "expected": -Q10 * 100.0 * 1e-3, "tol": tol, "formula": "Q = −q·A (abgeführt)"},
              bilanz(tol)]
    schreiben(fall, f"{modus} Wärme: Stab 100 mm, λ 5 W/(m·K), 300 °C an einem Ende, Strahlung ε 0,8 an die Umgebung "
                    "20 °C am anderen (Doku 60 V9)", projekt(STEP10, bcs, KUNSTSTOFFARTIG, res), probes, exact,
              netz={"h_max": 5.0})

# ------------------------------------------------------------------------------------------- TH11 Wärmequelle
P_W, TS, LAM_B = 5.0, 20.0, 50.0
QV = P_W * 1e3 / (L * 10 * 10)                                 # mW/mm³
TMAX = TS + QV * L * L / (8 * LAM_B)
STEP11 = "TH11_Stab_Waermequelle.stp"
export_step(Box(L, 10, 10, align=MIN), os.path.join(CASES, STEP11))
t11 = load_step_parts(os.path.join(CASES, STEP11))[0]
x0 = flaechen(t11, lambda c: abs(c.X) < E_)
xL = flaechen(t11, lambda c: abs(c.X - L) < E_)
bcs = [rb("temp_flaeche", x0, TS, "T = 20 °C"), rb("temp_flaeche", xL, TS, "T = 20 °C")]
for fall, exact, tol, res in (("TH11_Stab_Waermequelle", True, TOL_EXACT, 200), ("TH11R_Stab_Waermequelle", False, TOL_RAPID, 200)):
    modus = "Exact-Modus" if exact else "Rapid-Modus"
    probes = [sonde("T in der Mitte x = 50 (Maximum)", 50, TMAX, "T_max = T_s + q·L²/(8λ)", tol=tol),
              sonde("T bei x = 25", 25, TS + QV * 25 * 75 / (2 * LAM_B), "T(x) = T_s + q·x·(L − x)/(2λ)", tol=tol),
              {"name": "Wärmestrom über die Fläche x = 0 (abgeführt)", "field": "waermestrom", "zeile": 0, "point": [0, 5, 5],
               "expected": -P_W / 2, "tol": tol, "formula": "Q = −P/2 je Seite"},
              {"name": "Wärmequelle in der Bilanz", "field": "waermestrom", "zeile": 2, "point": [0, 5, 5],
               "expected": P_W, "tol": tol, "formula": "Σ Quelle = P = 5 W"},
              bilanz(tol)]
    schreiben(fall, f"{modus} Wärme: Stab 100 mm, beide Enden 20 °C, Wärmequelle 5 W im Bauteil (Doku 60 V11)",
              projekt(STEP11, bcs, STAHL, res, quellen={"0": P_W * 1e3}), probes, exact, netz={"h_max": 5.0})
print(f"TH10 T2 = {T2:.4f} °C, q = {Q10 * 1000:.2f} W/m²; TH11 T_max = {TMAX:.3f} °C, q_v = {QV:.3f} mW/mm³")
