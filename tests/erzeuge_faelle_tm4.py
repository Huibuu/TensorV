"""Validierungsfälle TM4 (Spannung aus dem berechneten Temperaturfeld im Modus Exact, Doku 60 V7/V8), Gruppe „Präzise“.

TH7  freier Stab 100 × 10 × 10 mm, Temperatur 123 °C an x = 0 und 23 °C an x = 100 (Bezug 23 °C) → T(x) linear aus der
     Wärmerechnung, ΔT(x) = 100·(1 − x/100) K. Gelagert gleitend y = 0 und z = 0 und weich gebettet (10 N/mm³) auf x = 0
     (hält die Verschiebung längs, ohne die Wärmedehnung zu behindern): Verlängerung α·∫ΔT dx, Spannung ≈ 0.
TH8  Stab längs gesperrt (gleitend x = 0 und x = 100, z = 0, Bettung y = 0), Temperatur 123 °C an y = 0 und 23 °C an y = 10
     → Gefälle über die Höhe ΔT(y) = 100·(1 − y/10) K: σ_xx(y) = −E·α·ΔT(y). (Ein längs veränderliches ΔT in einem nur an
     den Enden gesperrten Stab gibt eine konstante Normalkraft, siehe Doku 47 „Temperaturfeld“ – deshalb das Gefälle über
     die Höhe wie bei TH8R.)
Gleiche Geometrie und Sollwerte wie die Rapid-Fälle TH7R/TH8R (tests/erzeuge_faelle_tr2.py).

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tm4.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Align, Box, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 50.0, "c": 440.0, "name": "Stahl (λ 50)"}
E_, ALPHA, E = 1e-6, 1.2e-5, 210000.0
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
BETT = "Elastisch gebettet (Bettung N/mm³)"
TEMP = "Temperatur auf Fläche (°C)"
S1 = E * ALPHA * 100.0                                             # 252 MPa

cad = "TH7_Stab_Temperaturfeld.stp"
export_step(Box(100, 10, 10, align=(Align.MIN,) * 3), os.path.join(CASES, cad))
stab = load_step_parts(os.path.join(CASES, cad))[0]


def flaechen(pred):
    return [face_hash(f) for f in stab["shape"].faces() if pred(f.center())]


def ebene(achse, wert):
    return flaechen(lambda c: abs((c.X, c.Y, c.Z)[achse] - wert) < E_)


def lager(subtype, achse, wert, n, **extra):
    h = ebene(achse, wert)
    d = {"type": "support", "subtype": subtype, "value": "", "hashes": h, "key": f"bc_{n}_{h[0]}", "display": subtype,
         "torque_center": None}
    d.update(extra)
    return d


def rb_temp(achse, wert_pos, wert, n):
    h = ebene(achse, wert_pos)
    return {"type": "thermal", "art": "temp_flaeche", "subtype": TEMP, "value": wert, "hashes": h,
            "key": f"w_{n}_{h[0]}", "display": f"T = {wert:g} °C", "torque_center": None, "part_idx": 0}


def sonde(name, feld, pkt, soll, formel, tol=0.01, **extra):
    d = {"name": name, "field": feld, "point": list(pkt), "expected": soll, "tol": tol, "formula": formel}
    d.update(extra)
    return d


def schreiben(fall, titel, bcs, probes):
    proj = {"cad_path": cad, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
            "resolution": 100, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
            "bcs": bcs}
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        proj.setdefault("waerme", {"bezugstemperatur": 23.0, "anfangstemperatur": {}})["luft"] = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen": []}   # TW1: Literaturfälle sind wärmedicht
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": 1, "modus": "praezise", "netz": {"h_max": 5.0}}
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen")


bcs7 = [lager(GLEIT, 1, 0.0, 0), lager(GLEIT, 2, 0.0, 1), lager(BETT, 0, 0.0, 2, bedding=10.0),
        rb_temp(0, 0.0, 123.0, 3), rb_temp(0, 100.0, 23.0, 4)]
schreiben("TH7_Stab_frei_Temperaturfeld",
          "Exact-Modus Wärmedehnung aus dem berechneten Temperaturfeld: freier Stab 100 mm, ΔT(x) = 100·(1 − x/100) K – "
          "Verlängerung α·∫ΔT dx, spannungsfrei (Doku 60 V7)", bcs7,
          [sonde("Temperatur in der Mitte", "temp", [50.0, 5.0, 5.0], 73.0, "T = 23 + 100·(1 − 50/100)"),
           # Bettung auf x = 0 hält die mittlere Verschiebung der Stirnfläche bei 0; exakte Lösung wie TH7R
           sonde("Verschiebung u_x am Ende (x = 100, Mitte)", "ux", [100.0, 5.0, 5.0], ALPHA * (5000.0 - 25.0 / 3.0),
                 "u_x = α·∫ΔT dx − α·b·(⟨y²+z²⟩ − y²−z²)/2 = 0,0599 mm"),
           sonde("Von-Mises-Spannung in der Mitte", "svm", [50.0, 5.0, 5.0], 0.0, "spannungsfrei (≤ 0,5 % von E·α·ΔT)",
                 tol=0.005, ref=S1),
           sonde("Von-Mises-Spannung an der Stirnkante", "svm", [100.0, 10.0, 10.0], 0.0,
                 "spannungsfrei (≤ 0,5 % von E·α·ΔT)", tol=0.005, ref=S1)])
bcs8 = [lager(GLEIT, 0, 0.0, 0), lager(GLEIT, 0, 100.0, 1), lager(GLEIT, 2, 0.0, 2), lager(BETT, 1, 0.0, 3, bedding=10.0),
        rb_temp(1, 0.0, 123.0, 4), rb_temp(1, 10.0, 23.0, 5)]
schreiben("TH8_Stab_gesperrt_Temperaturgefaelle",
          "Exact-Modus Wärmedehnung aus dem berechneten Temperaturfeld: Stab längs gesperrt, Gefälle über die Höhe "
          "ΔT(y) = 100·(1 − y/10) K – σ_xx(y) = −E·α·ΔT(y) (Doku 60 V8)", bcs8,
          [sonde(f"σ_xx bei y = {y:g} mm", "sxx", [50.0, y, 5.0], -S1 * (1.0 - y / 10.0), "σ_xx = −E·α·ΔT(y)")
           for y in (2.0, 5.0, 8.0)]
          + [sonde("σ_yy bei y = 5 mm", "syy", [50.0, 5.0, 5.0], 0.0, "σ_yy = 0 (≤ 1 % von E·α·ΔT)", ref=S1)])
