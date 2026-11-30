"""Validierungsfälle TM7 (Abschluss Temperaturmodul, Referenzfälle aus der Literatur, Doku 60 § 6): TH12/TH12R und TH13/TH13R.

TH12 NAFEMS T4 „Zweidimensionale Wärmeübertragung mit Konvektion“ (Platte 0,6 × 1,0 m, λ 52 W/(m·K), Kante y = 0 auf 100 °C,
     Kante x = 0 wärmedicht, Kanten x = 0,6 und y = 1,0 Konvektion h 750 W/(m²·K) an 0 °C). Veröffentlichter Sollwert
     18,3 °C am Punkt E (x = 0,6, y = 0,2); die unabhängige Reihenlösung (Separation, 100 Glieder) gibt 18,254 °C – diese gilt als Soll.
TH13 NAFEMS „Hohlzylinder mit Wärmestrom“ (BMTTA(S) Nr. 15 (iii)): r 20 … 100 mm, Höhe 140 mm, λ 52 W/(m·K), Innenfläche z 40 … 100 mm
     mit 0,5 MW/m², Rest der Innenfläche wärmedicht, Boden, Deckel und Außenfläche 0 °C. Veröffentlichter Sollwert
     59,82 °C bei r = 40 mm, z = 40 mm. Gerechnet wird ein 90°-Ausschnitt (die Schnittebenen sind wärmedicht = Symmetrie).
Geometrie, Randbedingungen und Sollwerte aus öffentlich zugänglichen Beschreibungen der NAFEMS-Prüfaufgaben (Handbücher der
); die Platte ist zusätzlich durch die Reihenlösung bestätigt.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tm7.py
"""
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Align, Box, Compound, Cylinder, Pos, export_step  # noqa: E402
from build123d.topology import Shape  # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse  # noqa: E402
from scipy.optimize import brentq  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
WERKSTOFF = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 52.0, "c": 460.0, "name": "Werkstoff (λ 52)"}
TEXT = {"temp_flaeche": "Temperatur auf Fläche (°C)", "konvektion": "Konvektion (h, Umgebungstemperatur)",
        "waermestromdichte": "Wärmestromdichte auf Fläche (W/m²)"}
E_ = 1e-6
TOL = {True: 0.01, False: 0.02}                               # Exact 1 %, Rapid 2 %
_n = [0]


def rb(art, hashes, wert, anzeige, t_u=None):
    _n[0] += 1
    b = {"type": "thermal", "art": art, "subtype": TEXT[art], "value": wert, "hashes": hashes,
         "key": f"w_{_n[0]}_{hashes[0]}", "display": anzeige, "torque_center": None}
    if t_u is not None:
        b["t_umgebung"] = t_u
    return b


def projekt(cad, bcs, mat, res):
    return {"cad_path": cad, "material": dict(mat), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
            "resolution": res, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
            "bcs": bcs, "contacts": []}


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


# ------------------------------------------------------------------------------------------- TH12 NAFEMS T4
K, H, A, B, DICKE = 52.0, 750.0, 0.6, 1.0, 10.0
Bi = H / K
lam = np.array([brentq(lambda l: l * math.tan(l * A) - Bi, n * math.pi / A + 1e-9, (n + 0.5) * math.pi / A - 1e-9) for n in range(100)])
cn = 100 * (np.sin(lam * A) / lam) / (A / 2 + np.sin(2 * lam * A) / (4 * lam))


def t_reihe(x, y):
    f = (lam * np.cosh(lam * (B - y)) + Bi * np.sinh(lam * (B - y))) / (lam * np.cosh(lam * B) + Bi * np.sinh(lam * B))
    return float(np.sum(cn * np.cos(lam * x) * f))


D = lam * np.cosh(lam * B) + Bi * np.sinh(lam * B)
fs0 = -(lam * lam * np.sinh(lam * B) + Bi * lam * np.cosh(lam * B)) / D
Q_IN = -K * (DICKE * 1e-3) * float(np.sum(cn * fs0 * np.sin(lam * A) / lam))        # W über die Kante y = 0 (Plattendicke 10 mm)
E_PKT = t_reihe(A, 0.2)
STEP12 = "TH12_NAFEMS_T4.stp"
export_step(Box(600, 1000, DICKE, align=MIN), os.path.join(CASES, STEP12))
t12 = load_step_parts(os.path.join(CASES, STEP12))[0]


def fl(pred):
    return [face_hash(f) for f in t12["shape"].faces() if pred(f.center())]


y0 = fl(lambda c: abs(c.Y) < E_)
konv = fl(lambda c: abs(c.X - 600) < E_ or abs(c.Y - 1000) < E_)
bcs12 = [rb("temp_flaeche", y0, 100.0, "T = 100 °C"), rb("konvektion", konv, H / 1000.0, "h = 750 W/(m²·K), T∞ = 0 °C", 0.0)]
for fall, exact, res in (("TH12_NAFEMS_T4", True, 200), ("TH12R_NAFEMS_T4", False, 200)):
    tol = TOL[exact]
    modus = "Exact-Modus" if exact else "Rapid-Modus"

    def sd(name, x, y, soll, formel):
        return {"name": name, "field": "temp", "point": [x, y, DICKE / 2], "expected": soll, "tol": tol, "formula": formel}
    probes = [sd("Punkt E (x = 0,6 m, y = 0,2 m) – NAFEMS-Sollwert 18,3 °C", 600.0, 200.0, E_PKT, "Reihenlösung (Separation); veröffentlicht 18,3 °C"),
              sd("Isolierkante (x = 0, y = 0,2 m)", 0.0, 200.0, t_reihe(0.0, 0.2), "Reihenlösung"),
              sd("Plattenmitte (x = 0,3 m, y = 0,5 m)", 300.0, 500.0, t_reihe(0.3, 0.5), "Reihenlösung"),
              {"name": "Wärmestrom über die Kante y = 0 (zugeführt)", "field": "waermestrom", "zeile": 0, "point": [0, 0, 5],
               "expected": Q_IN, "tol": tol, "formula": "Q = −λ·t·∫(∂T/∂y)dx (Reihenlösung)"},
              bilanz(tol)]
    schreiben(fall, f"{modus} Wärme: NAFEMS T4 – Platte 0,6 × 1,0 m, λ 52, 100 °C an einer Kante, Konvektion h 750 an 0 °C "
                    "an zwei Kanten, eine Kante wärmedicht; Sollwert E 18,3 °C (Doku 60 § 6)",
              projekt(STEP12, bcs12, WERKSTOFF, res), probes, exact, netz={"h_max": 10.0})

# ------------------------------------------------------------------------------------------- TH13 NAFEMS Hohlzylinder
RI, RA, HZ, Z1, Z2, QD = 20.0, 100.0, 140.0, 40.0, 100.0, 500.0           # mm, mW/mm² (= 0,5 MW/m²)
quad = Box(120, 120, HZ, align=MIN)


def ring(z0, z1):
    c = (Align.CENTER, Align.CENTER, Align.MIN)
    return (Pos(0, 0, z0) * (Cylinder(RA, z1 - z0, align=c) - Cylinder(RI, z1 - z0, align=c))) & quad


stuecke = [ring(0, Z1), ring(Z1, Z2), ring(Z2, HZ)]
koerper = stuecke[0]
for s_ in stuecke[1:]:                                   # Fläche der Innenwand bleibt geteilt (Wärmestrom nur z 40 … 100)
    f = BRepAlgoAPI_Fuse(koerper.wrapped, s_.wrapped)
    f.SimplifyResult(False, False, 0)
    f.Build()
    koerper = Shape.cast(f.Shape())
STEP13 = "TH13_NAFEMS_Hohlzylinder.stp"
export_step(Compound(children=list(koerper.solids())), os.path.join(CASES, STEP13))
t13 = load_step_parts(os.path.join(CASES, STEP13))[0]


def fl13(pred):
    return [face_hash(f) for f in t13["shape"].faces() if pred(f)]


def innen(f):
    return f.geom_type.name == "CYLINDER" and abs(f.radius - RI) < 1e-3


def aussen(f):
    return f.geom_type.name == "CYLINDER" and abs(f.radius - RA) < 1e-3


flussflaeche = fl13(lambda f: innen(f) and Z1 < f.center().Z < Z2)
kalt = fl13(lambda f: aussen(f) or (f.geom_type.name == "PLANE" and (abs(f.center().Z) < E_ or abs(f.center().Z - HZ) < E_)))
A_FLUSS = math.pi / 2 * RI * (Z2 - Z1)
bcs13 = [rb("waermestromdichte", flussflaeche, QD, "q = 0,5 MW/m²"), rb("temp_flaeche", kalt, 0.0, "T = 0 °C")]
pg = [40 * math.cos(math.pi / 4), 40 * math.sin(math.pi / 4), 40.0]
for fall, exact, res in (("TH13_NAFEMS_Hohlzylinder", True, 140), ("TH13R_NAFEMS_Hohlzylinder", False, 140)):
    tol = TOL[exact]
    modus = "Exact-Modus" if exact else "Rapid-Modus"
    probes = [{"name": "Punkt G (r = 40 mm, z = 40 mm) – NAFEMS-Sollwert 59,82 °C", "field": "temp", "point": pg, "expected": 59.82,
               "tol": tol, "formula": "NAFEMS BMTTA(S) Nr. 15 (iii), veröffentlicht 59,82 °C"},
              {"name": "Wärmestrom in die Innenfläche (90°-Ausschnitt)", "field": "waermestrom", "zeile": 0, "point": pg,
               "expected": QD * A_FLUSS * 1e-3, "tol": tol, "formula": "Q = q·A = 0,5 MW/m² · (π/2 · 20 · 60) mm²"},
              bilanz(tol)]
    schreiben(fall, f"{modus} Wärme: NAFEMS-Hohlzylinder (r 20 … 100, Höhe 140 mm, λ 52), 0,5 MW/m² auf der Innenfläche z 40 … 100, "
                    "Boden, Deckel und Außenfläche 0 °C, 90°-Ausschnitt; Sollwert G 59,82 °C (Doku 60 § 6)",
              projekt(STEP13, bcs13, WERKSTOFF, res), probes, exact, netz={"h_max": 5.0})
print(f"TH12: E {E_PKT:.4f} °C (veröffentlicht 18,3), Q_in {Q_IN:.4f} W; TH13: Q {QD * A_FLUSS * 1e-3:.2f} W")
