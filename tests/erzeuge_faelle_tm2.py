"""Validierungsfälle TM2 (Wärmerechnung im Modus Exact, Doku 60 § 6): TH1–TH5, Gruppe „Präzise“.

Erzeugt Projektdatei (.json), STEP und Messgrößen mit Sollwerten (.probes.json) in validation/cases/. Stationäre
Wärmeleitung, Handrechnungen (Toleranz ≤ ±5 %, Ziel ±1 %). Ohne GPU, ohne ccx.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tm2.py

TH1 Stab 1D (V1): λ 50, 100/20 °C an den Enden → linear, q = λ·ΔT/L = 40 kW/m²
TH2 Stab mit Konvektion am Ende (V2): h 50 W/(m²K), T∞ 20 → T(L) = 92,73 °C
TH3 Wärmestromdichte + Konvektion (V6): q 500 W/m², h 50 → T(0) = 31, T(L) = 30 °C
TH4 Hohlzylinder (V4), Viertelmodell: T(r) = T_i − (T_i − T_a)·ln(r/r_i)/ln(r_a/r_i), Q = 2πλLΔT/ln(r_a/r_i)
TH5 Kühlrippe (V5): Rechteckrippe, Mantel Konvektion, Spitze adiabat: θ/θ_b = cosh(m(L−x))/cosh(mL), m = √(hP/(λA))
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Align, Box, Cylinder, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 50.0, "c": 440.0, "name": "Stahl (λ 50)"}
ALU = {"E": 70000.0, "nu": 0.33, "rho": 2.7, "alpha": 2.3e-5, "lam": 200.0, "c": 900.0, "name": "Aluminium (λ 200)"}
TEXT = {"temp_flaeche": "Temperatur auf Fläche (°C)", "konvektion": "Konvektion (h, Umgebungstemperatur)",
        "waermestrom": "Heizleistung auf Fläche (W)", "waermestromdichte": "Wärmestromdichte (W/m²)"}
_n = [0]


def rb(art, hashes, wert, anzeige, t_u=None):
    """Wärme-Randbedingung wie im Programm (Typ "thermal", Wert intern: °C, h mW/(mm²K), q mW/mm², P mW)."""
    _n[0] += 1
    b = {"type": "thermal", "art": art, "subtype": TEXT[art], "value": wert, "hashes": hashes,
         "key": f"w_{_n[0]}_{hashes[0]}", "display": anzeige, "torque_center": None}
    if t_u is not None:
        b["t_umgebung"] = t_u
    return b


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center(), str(f.geom_type).split(".")[-1])]


def projekt(cad, bcs, mat):
    return {"cad_path": cad, "material": dict(mat), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
            "resolution": 200, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
            "bcs": bcs, "contacts": []}


def schreiben(fall, titel, proj, probes, netz=None):
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        proj.setdefault("waerme", {"bezugstemperatur": 23.0, "anfangstemperatur": {}})["luft"] = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen": []}   # TW1: Literaturfälle sind wärmedicht
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": 1, "modus": "praezise", "netz": netz or {}}
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen")


def step(name, form):
    p = os.path.join(CASES, f"{name}.stp")
    export_step(form, p)
    return os.path.basename(p), load_step_parts(p)[0]


def sonde(name, x, soll, formel, feld="temp", tol=0.01, punkt=None):
    return {"name": name, "field": feld, "point": punkt or [x, 5.0, 5.0], "expected": soll, "tol": tol, "formula": formel}


E_ = 1e-6
L, LAM = 100.0, 50.0

# ------------------------------------------------------------------------------------------- TH1 Stab 1D
cad, t = step("TH1_Stab_Waermeleitung", Box(L, 10, 10, align=MIN))
x0 = flaechen(t, lambda c, g: abs(c.X) < E_)
xL = flaechen(t, lambda c, g: abs(c.X - L) < E_)
bcs = [rb("temp_flaeche", x0, 100.0, "T = 100 °C"), rb("temp_flaeche", xL, 20.0, "T = 20 °C")]
probes = [sonde("T bei x = 25", 25, 80.0, "T(x) = 100 − 80·x/L"),
          sonde("T bei x = 50 (Mitte)", 50, 60.0, "T(L/2) = 60 °C"),
          sonde("T bei x = 75", 75, 40.0, "T(x) = 100 − 80·x/L"),
          sonde("Wärmestromdichte Mitte", 50, 40000.0, "q = λ·ΔT/L = 50·80/100 mW/mm² = 40 kW/m²", feld="hfl"),
          {"name": "Wärmestrom über die heiße Fläche", "field": "waermestrom", "zeile": 0, "point": [0, 5, 5],
           "expected": 4.0, "tol": 0.01, "formula": "Q = q·A = 40 kW/m²·100 mm² = 4 W"},
          {"name": "Wärmebilanz zugeführt = abgeführt", "field": "bilanz", "point": [0, 5, 5], "expected": 1.0,
           "ref": 1.0, "tol": 0.01, "formula": "abgeführt/zugeführt = 1 (stationär)"}]
schreiben("TH1_Stab_Waermeleitung", "Exact-Modus Wärme: Stab 100 mm, λ 50 W/(m·K), 100 °C / 20 °C an den Enden "
          "(linearer Verlauf, Doku 60 V1)", projekt(cad, bcs, STAHL), probes, netz={"h_max": 5.0})

# ------------------------------------------------------------------------------------------- TH2 Stab mit Konvektion
H = 0.05                                                       # 50 W/(m²K) = 0,05 mW/(mm²K)
q2 = 80.0 / (L / LAM + 1.0 / H)                                # mW/mm²
cad, t = step("TH2_Stab_Konvektion", Box(L, 10, 10, align=MIN))
x0 = flaechen(t, lambda c, g: abs(c.X) < E_)
xL = flaechen(t, lambda c, g: abs(c.X - L) < E_)
bcs = [rb("temp_flaeche", x0, 100.0, "T = 100 °C"), rb("konvektion", xL, H, "h = 50 W/(m²·K), T∞ = 20 °C", 20.0)]
probes = [sonde("T am Ende x = L (Konvektion)", L, 100.0 - q2 * L / LAM, "T(L) = T0 − q·L/λ, q = (T0 − T∞)/(L/λ + 1/h)"),
          sonde("T bei x = 50", 50, 100.0 - q2 * 50 / LAM, "T(x) = T0 − q·x/λ"),
          sonde("Wärmestromdichte", 50, 1000.0 * q2, "q = 80/(L/λ + 1/h) = 3,636 kW/m²", feld="hfl"),
          {"name": "Wärmestrom an die Umgebung", "field": "waermestrom", "zeile": 1, "point": [0, 5, 5],
           "expected": -q2 * 100.0 * 1e-3, "tol": 0.01, "formula": "Q = −q·A (abgeführt)"}]
schreiben("TH2_Stab_Konvektion", "Exact-Modus Wärme: Stab 100 mm, 100 °C an einem Ende, Konvektion h 50 W/(m²·K) "
          "an 20 °C am anderen (Doku 60 V2)", projekt(cad, bcs, STAHL), probes, netz={"h_max": 5.0})

# ------------------------------------------------------------------------------------------- TH3 Wärmestrom + Konvektion
cad, t = step("TH3_Waermestrom_Konvektion", Box(L, 10, 10, align=MIN))
x0 = flaechen(t, lambda c, g: abs(c.X) < E_)
xL = flaechen(t, lambda c, g: abs(c.X - L) < E_)
bcs = [rb("waermestromdichte", x0, 0.5, "q = 500 W/m²"), rb("konvektion", xL, H, "h = 50 W/(m²·K), T∞ = 20 °C", 20.0)]
probes = [sonde("T an der beheizten Fläche x = 0", 0, 31.0, "T(0) = T∞ + q/h + q·L/λ = 20 + 10 + 1"),
          sonde("T an der Konvektionsfläche x = L", L, 30.0, "T(L) = T∞ + q/h = 30 °C"),
          {"name": "Wärmebilanz zugeführt = abgeführt", "field": "bilanz", "point": [0, 5, 5], "expected": 1.0,
           "ref": 1.0, "tol": 0.01, "formula": "abgeführt/zugeführt = 1 (stationär)"}]
schreiben("TH3_Waermestrom_Konvektion", "Exact-Modus Wärme: Stab 100 mm, Wärmestromdichte 500 W/m² an einem Ende, "
          "Konvektion h 50 W/(m²·K) an 20 °C am anderen (Doku 60 V6)", projekt(cad, bcs, STAHL), probes,
          netz={"h_max": 5.0})

# ------------------------------------------------------------------------------------------- TH4 Hohlzylinder
RI, RA, LZ = 10.0, 20.0, 10.0
quad = Box(RA, RA, LZ, align=MIN)
rohr = (Cylinder(RA, LZ, align=(Align.CENTER, Align.CENTER, Align.MIN))
        - Cylinder(RI, LZ, align=(Align.CENTER, Align.CENTER, Align.MIN))) & quad
cad, t = step("TH4_Hohlzylinder", rohr)
innen = flaechen(t, lambda c, g: g == "CYLINDER" and math.hypot(c.X, c.Y) < 0.5 * (RI + RA))
aussen = flaechen(t, lambda c, g: g == "CYLINDER" and math.hypot(c.X, c.Y) > 0.5 * (RI + RA))
bcs = [rb("temp_flaeche", innen, 100.0, "T innen = 100 °C"), rb("temp_flaeche", aussen, 20.0, "T außen = 20 °C")]
s45 = math.sqrt(0.5)
probes = [sonde(f"T bei r = {r:g} (45°)", 0, 100.0 - 80.0 * math.log(r / RI) / math.log(RA / RI),
                "T(r) = T_i − (T_i − T_a)·ln(r/r_i)/ln(r_a/r_i)", punkt=[r * s45, r * s45, 5.0])
          for r in (12.5, 15.0, 17.5)]
Q4 = 2 * math.pi * LAM * LZ * 80.0 / math.log(RA / RI) / 4 * 1e-3        # W, Viertel
probes += [{"name": "Wärmestrom innen (Viertel)", "field": "waermestrom", "zeile": 0, "point": [0, 0, 5], "expected": Q4,
            "tol": 0.01, "formula": "Q = 2πλLΔT/ln(r_a/r_i)/4"},
           sonde("Wärmestromdichte bei r = 15", 0, 1000.0 * LAM * 80.0 / (15.0 * math.log(RA / RI)),
                 "q(r) = λ·ΔT/(r·ln(r_a/r_i))", feld="hfl", punkt=[15 * s45, 15 * s45, 5.0])]
schreiben("TH4_Hohlzylinder", "Exact-Modus Wärme: Hohlzylinder r 10/20 mm (Viertelmodell, Schnittflächen wärmedicht), "
          "innen 100 °C, außen 20 °C – logarithmischer Verlauf (Doku 60 V4)", projekt(cad, bcs, STAHL), probes,
          netz={"h_max": 2.0, "kruemmung": 48})

# ------------------------------------------------------------------------------------------- TH5 Kühlrippe
LR, TR, WR, LAM_A = 50.0, 2.0, 20.0, 200.0
P_, A_ = 2 * (TR + WR), TR * WR
m = math.sqrt(H * P_ / (LAM_A * A_))
cad, t = step("TH5_Kuehlrippe", Box(LR, WR, TR, align=MIN))
fuss = flaechen(t, lambda c, g: abs(c.X) < E_)
mantel = flaechen(t, lambda c, g: E_ < c.X < LR - E_)
bcs = [rb("temp_flaeche", fuss, 100.0, "T Fuß = 100 °C"), rb("konvektion", mantel, H, "h = 50 W/(m²·K), T∞ = 20 °C", 20.0)]
probes = [sonde(f"T bei x = {x:g}", x, 20.0 + 80.0 * math.cosh(m * (LR - x)) / math.cosh(m * LR),
                "θ/θ_b = cosh(m(L − x))/cosh(mL), m = √(hP/(λA))", punkt=[x, WR / 2, TR / 2]) for x in (25.0, 50.0)]
Q5 = math.sqrt(H * P_ * LAM_A * A_) * 80.0 * math.tanh(m * LR) * 1e-3
probes += [{"name": "Wärmestrom über den Fuß", "field": "waermestrom", "zeile": 0, "point": [0, 0, 0], "expected": Q5,
            "tol": 0.01, "formula": "Q = √(hPλA)·θ_b·tanh(mL)"},
           {"name": "Wärmebilanz zugeführt = abgeführt", "field": "bilanz", "point": [0, 0, 0], "expected": 1.0,
            "ref": 1.0, "tol": 0.01, "formula": "abgeführt/zugeführt = 1 (stationär)"}]
schreiben("TH5_Kuehlrippe", "Exact-Modus Wärme: Rechteck-Kühlrippe 50 × 20 × 2 mm, Aluminium λ 200, Fuß 100 °C, "
          "Mantel h 50 W/(m²·K) an 20 °C, Spitze wärmedicht (Doku 60 V5)", projekt(cad, bcs, ALU), probes,
          netz={"h_max": 2.0})
print(f"TH2 T(L) = {100.0 - q2 * L / LAM:.4f} °C; TH4 Q/4 = {Q4:.4f} W; TH5 m = {m:.5f}/mm, mL = {m * LR:.4f}, "
      f"T(L) = {20 + 80 / math.cosh(m * LR):.4f} °C, Q = {Q5:.4f} W")
