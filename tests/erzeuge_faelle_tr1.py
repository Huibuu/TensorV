"""Validierungsfälle TR1 (Wärmerechnung im Modus Rapid, Doku 60 § 6): TH1R–TH5R, Rapid-Gruppe.

Gleiche Modelle, Randbedingungen und Sollwerte wie TH1–TH5 (Exact, tests/erzeuge_faelle_tm2.py) – nur ohne
"modus": "praezise", d. h. sie rechnen auf dem Voxelnetz (GPU). Toleranz ±2 % (Doku 60 § 6: ≤ ±5 %, Ziel ±1–2 % für
Rapid); Auflösung je Fall (Voxel entlang der längsten Kante). STEP-Dateien der TH-Fälle werden mitbenutzt.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tr1.py
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "validation", "cases")
TOL = 0.02
# Fall (Exact) → Auflösung im Rapid-Fall (Voxel entlang der längsten Kante)
FAELLE = {"TH1_Stab_Waermeleitung": 200, "TH2_Stab_Konvektion": 200, "TH3_Waermestrom_Konvektion": 200,
          "TH4_Hohlzylinder": 80, "TH5_Kuehlrippe": 200}


def rapid_id(fall):
    nr, rest = fall.split("_", 1)
    return f"{nr}R_{rest}"


for fall, res in FAELLE.items():
    with open(os.path.join(CASES, f"{fall}.json"), encoding="utf-8") as fh:
        proj = json.load(fh)
    with open(os.path.join(CASES, f"{fall}.probes.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    neu = rapid_id(fall)
    proj["resolution"] = res
    meta.pop("modus", None)
    meta.pop("netz", None)
    meta["id"] = neu
    meta["title"] = meta["title"].replace("Exact-Modus Wärme", "Rapid-Modus Wärme")
    for p in meta["probes"]:
        p["tol"] = TOL
    with open(os.path.join(CASES, f"{neu}.json"), "w", encoding="utf-8") as fh:
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(CASES, f"{neu}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{neu}: {len(meta['probes'])} Messgrößen, Auflösung {res}")
