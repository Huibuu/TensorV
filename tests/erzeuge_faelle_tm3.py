"""Validierungsfälle TM3 (Wärme zwischen Bauteilen im Modus Exact, Doku 60 V3): TH6, TH6b, TH6c, Gruppe „Präzise“.

Erzeugt Projektdatei (.json), STEP und Messgrößen mit Sollwerten (.probes.json) in validation/cases/. Ohne GPU, ohne ccx.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tm3.py

Zweikörper 2 × 50 mm Stahl λ 50 W/(m·K), Querschnitt 10 × 10 mm, 100 °C an x = 0 (Block A), 0 °C an x = 100 (Block B):
TH6  Kontakt reibungsfrei mit „überträgt Wärme“, h_c 500 W/(m²·K): q = 100/(L/λ + 1/h_c + L/λ) = 100/(1 + 2 + 1)
     = 25 mW/mm² (25 kW/m²), Fuge 75/25 °C, Sprung 50 K, Q = q·A = 2,5 W
TH6b Paar „nur Wärme“ (keine Mechanik), h_c 500: gleiches Ergebnis wie TH6
TH6c Kontakt reibungsfrei, Wärme ideal (h_c leer, *TIE): wie ein Körper, Fuge 50 °C, Q = 5 W
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Box, Compound, Pos, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 50.0, "c": 440.0, "name": "Stahl (λ 50)"}
TEXT = {"temp_flaeche": "Temperatur auf Fläche (°C)"}
E_ = 1e-6
L, LAM, HC = 50.0, 50.0, 0.5                                   # mm, W/(m·K) = mW/(mm·K), mW/(mm²·K) = 500 W/(m²·K)
A_QS = 100.0                                                   # mm²


def rb(hashes, wert, anzeige, n):
    return {"type": "thermal", "art": "temp_flaeche", "subtype": TEXT["temp_flaeche"], "value": wert, "hashes": hashes,
            "key": f"w_{n}_{hashes[0]}", "display": anzeige, "torque_center": None, "part_idx": n - 1}


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center())]


cad = "TH6_Zweikoerper.stp"
pfad = os.path.join(CASES, cad)
export_step(Compound(children=[Pos(L / 2, 5, 5) * Box(L, 10, 10), Pos(1.5 * L, 5, 5) * Box(L, 10, 10)]), pfad)
teile = load_step_parts(pfad)
ia = min(range(2), key=lambda i: teile[i]["shape"].center().X)
ib = 1 - ia
a0 = flaechen(teile[ia], lambda c: abs(c.X) < E_)
a1 = flaechen(teile[ia], lambda c: abs(c.X - L) < E_)
b0 = flaechen(teile[ib], lambda c: abs(c.X - L) < E_)
b1 = flaechen(teile[ib], lambda c: abs(c.X - 2 * L) < E_)
bcs = [rb(a0, 100.0, "T = 100 °C", 1), rb(b1, 0.0, "T = 0 °C", 2)]
bcs[0]["part_idx"], bcs[1]["part_idx"] = ia, ib


def kontakt(typ, h_c):
    c = {"part_a": ia, "part_b": ib, "type": typ, "mu": 0.2, "search": 0.5, "close_gap": 0.02, "faces_a": a1, "faces_b": b0}
    if h_c is not None:
        c["h_c"] = h_c
    return c


def projekt(c):
    return {"cad_path": cad, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
            "resolution": 200, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
            "bcs": bcs, "contacts": [c]}


def sonde(name, x, soll, formel):
    return {"name": name, "field": "temp", "point": [x, 5.0, 5.0], "expected": soll, "tol": 0.01, "formula": formel}


def fuge(name, feld, soll, formel):
    return {"name": name, "field": feld, "fuge": 0, "point": [L, 5.0, 5.0], "expected": soll, "tol": 0.01, "formula": formel}


def schreiben(fall, titel, proj, probes):
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        proj.setdefault("waerme", {"bezugstemperatur": 23.0, "anfangstemperatur": {}})["luft"] = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen": []}   # TW1: Literaturfälle sind wärmedicht
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": 2, "modus": "praezise", "netz": {"h_max": 5.0}}
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen")


q = 100.0 / (L / LAM + 1.0 / HC + L / LAM)                     # mW/mm²
bilanz = {"name": "Wärmebilanz zugeführt = abgeführt", "field": "bilanz", "point": [0, 5, 5], "expected": 1.0, "ref": 1.0,
          "tol": 0.01, "formula": "abgeführt/zugeführt = 1 (stationär)"}
mit_hc = [sonde("T bei x = 25 (Block A)", 25.0, 100.0 - q * 25.0 / LAM, "T(x) = 100 − q·x/λ"),
          sonde("T bei x = 75 (Block B)", 75.0, q * 25.0 / LAM, "T(x) = q·(2L − x)/λ"),
          fuge("Fugentemperatur Seite A", "fuge_ta", 100.0 - q * L / LAM, "T_A = 100 − q·L/λ = 75 °C"),
          fuge("Fugentemperatur Seite B", "fuge_tb", q * L / LAM, "T_B = q·L/λ = 25 °C"),
          fuge("Sprung an der Fuge", "fuge_sprung", q / HC, "ΔT_Fuge = q/h_c = 50 K"),
          fuge("Wärmestrom über die Fuge", "fuge_watt", q * A_QS * 1e-3, "Q = q·A = 25 kW/m² · 100 mm² = 2,5 W"),
          bilanz]
schreiben("TH6_Zweikoerper_Kontakt_Waermeuebergang",
          "Exact-Modus Wärme: zwei Stahlblöcke 50 mm, Kontakt reibungsfrei mit Wärmeübergang h_c 500 W/(m²·K), 100 °C / "
          "0 °C an den Enden – Fuge 75/25 °C (Doku 60 V3)", projekt(kontakt("frictionless", HC)), mit_hc)
schreiben("TH6b_Zweikoerper_nur_Waerme",
          "Exact-Modus Wärme: zwei Stahlblöcke 50 mm, Paar „nur Wärme“ (keine Mechanik) h_c 500 W/(m²·K) – gleich TH6 "
          "(Doku 60 V3)", projekt(kontakt("thermal", HC)), [dict(p) for p in mit_hc])
q_i = 100.0 / (2 * L / LAM)
schreiben("TH6c_Zweikoerper_ideal",
          "Exact-Modus Wärme: zwei Stahlblöcke 50 mm, Kontakt reibungsfrei mit Wärme ideal (h_c leer) – wie ein Körper, "
          "Fuge 50 °C (Doku 60 V1)",
          projekt(kontakt("frictionless", None)),
          [sonde("T bei x = 25", 25.0, 75.0, "T(x) = 100 − x (linear)"), sonde("T bei x = 75", 75.0, 25.0, "T(x) = 100 − x"),
           fuge("Fugentemperatur Seite A", "fuge_ta", 50.0, "T = 50 °C (ideal)"),
           fuge("Fugentemperatur Seite B", "fuge_tb", 50.0, "T = 50 °C (ideal)"),
           fuge("Wärmestrom über die Fuge", "fuge_watt", q_i * A_QS * 1e-3, "Q = λ·ΔT/(2L)·A = 5 W"), bilanz])
print(f"q = {q:.4f} mW/mm², Fuge {100 - q * L / LAM:.3f}/{q * L / LAM:.3f} °C, Q = {q * A_QS * 1e-3:.4f} W")
