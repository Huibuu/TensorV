"""Validierungsfälle TR2 (Temperaturmodul Rapid, Teil 2; Doku 60 § 6, Doku 47 „Temperaturfeld“), Rapid-Gruppe.

TH6R/TH6bR/TH6cR  Zweikörper mit Wärmeübergang wie TH6/TH6b/TH6c (Exact, tests/erzeuge_faelle_tm3.py), nur ohne
                  "modus": "praezise" – Kontakt reibungsfrei mit h_c 500 W/(m²·K), Paar „nur Wärme“, ideal.
TH6dR             wie TH6R mit Spalt 0,05 mm zwischen den Blöcken (Spalt bis Suchabstand 0,5 mm überbrückt).
TH7R              freier Stab 100 × 10 × 10 mm, lineares Feld ΔT(x) = 100·(1 − x/100) K (Temperatur 123/23 °C an den
                  Enden, Bezug 23 °C): Verlängerung α·∫ΔT dx, Spannung ≈ 0. Gelagert gleitend y = 0 und z = 0, Bettung 10 N/mm³ auf x = 0 (hält nur die Verschiebung längs, ohne die Wärmedehnung zu behindern).
TH8R              Stab 100 × 10 × 10 mm längs gesperrt (gleitend x = 0 und x = 100, z = 0, Bettung y = 0), Gefälle über
                  die Höhe ΔT(y) = 100·(1 − y/10) K: σ_xx(y) = −E·α·ΔT(y) (exakte Lösung; u_x = 0, ε_yy = ε_zz =
                  (1 + ν)·α·ΔT, verträglich für lineares ΔT).

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_tr2.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")

from build123d import Align, Box, Compound, Pos, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5, "lam": 50.0, "c": 440.0, "name": "Stahl (λ 50)"}
E_, ALPHA, NU, E = 1e-6, 1.2e-5, 0.3, 210000.0
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
BETT = "Elastisch gebettet (Bettung N/mm³)"
TEMP = "Temperatur auf Fläche (°C)"


def schreiben(fall, titel, proj, probes, parts=1):
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        proj.setdefault("waerme", {"bezugstemperatur": 23.0, "anfangstemperatur": {}})["luft"] = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen": []}   # TW1
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": parts}
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen, Auflösung {proj['resolution']}")


# ---------------------------------------------------------------------------------------------- TH6R/TH6bR/TH6cR
for fall in ("TH6_Zweikoerper_Kontakt_Waermeuebergang", "TH6b_Zweikoerper_nur_Waerme", "TH6c_Zweikoerper_ideal"):
    with open(os.path.join(CASES, f"{fall}.json"), encoding="utf-8") as fh:
        proj = json.load(fh)
    with open(os.path.join(CASES, f"{fall}.probes.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    nr, rest = fall.split("_", 1)
    proj["resolution"] = 100
    titel = meta["title"].replace("Exact-Modus Wärme", "Rapid-Modus Wärme")
    schreiben(f"{nr}R_{rest}", titel, proj, meta["probes"], parts=2)


# ---------------------------------------------------------------------------------------------- TH6dR (Spalt)
def rb_temp(hashes, wert, n, teil):
    return {"type": "thermal", "art": "temp_flaeche", "subtype": TEMP, "value": wert, "hashes": hashes,
            "key": f"w_{n}_{hashes[0]}", "display": f"T = {wert:g} °C", "torque_center": None, "part_idx": teil}


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center())]


L, LAM, HC, SPALT = 50.0, 50.0, 0.5, 0.05
cad = "TH6dR_Zweikoerper_Spalt.stp"
export_step(Compound(children=[Pos(L / 2, 5, 5) * Box(L, 10, 10), Pos(1.5 * L + SPALT, 5, 5) * Box(L, 10, 10)]),
            os.path.join(CASES, cad))
teile = load_step_parts(os.path.join(CASES, cad))
ia = min(range(2), key=lambda i: teile[i]["shape"].center().X)
ib = 1 - ia
bcs = [rb_temp(flaechen(teile[ia], lambda c: abs(c.X) < E_), 100.0, 1, ia),
       rb_temp(flaechen(teile[ib], lambda c: abs(c.X - 2 * L - SPALT) < E_), 0.0, 2, ib)]
kontakt = {"part_a": ia, "part_b": ib, "type": "frictionless", "mu": 0.2, "search": 0.5, "close_gap": 0.02, "h_c": HC,
           "faces_a": flaechen(teile[ia], lambda c: abs(c.X - L) < E_),
           "faces_b": flaechen(teile[ib], lambda c: abs(c.X - L - SPALT) < E_)}
q = 100.0 / (L / LAM + 1.0 / HC + L / LAM)                     # 25 mW/mm²
proj = {"cad_path": cad, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
        "resolution": 100, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
        "bcs": bcs, "contacts": [kontakt]}


def sonde(name, feld, pkt, soll, formel, tol=0.01, **extra):
    d = {"name": name, "field": feld, "point": list(pkt), "expected": soll, "tol": tol, "formula": formel}
    d.update(extra)
    return d


schreiben("TH6dR_Zweikoerper_Spalt",
          "Rapid-Modus Wärme: zwei Stahlblöcke 50 mm mit Spalt 0,05 mm, Kontakt reibungsfrei mit Wärmeübergang h_c "
          "500 W/(m²·K) – Spalt bis Suchabstand überbrückt, Fuge 75/25 °C wie ohne Spalt (Doku 60 V3, § 7)", proj,
          [sonde("T bei x = 25 (Block A)", "temp", [25.0, 5.0, 5.0], 100.0 - q * 25.0 / LAM, "T(x) = 100 − q·x/λ"),
           sonde("T bei x = 75,05 (Block B)", "temp", [75.0 + SPALT, 5.0, 5.0], q * 25.0 / LAM, "T = q·(2L − x′)/λ"),
           sonde("Fugentemperatur Seite A", "fuge_ta", [L, 5, 5], 100.0 - q * L / LAM, "T_A = 75 °C", fuge=0),
           sonde("Fugentemperatur Seite B", "fuge_tb", [L, 5, 5], q * L / LAM, "T_B = 25 °C", fuge=0),
           sonde("Sprung an der Fuge", "fuge_sprung", [L, 5, 5], q / HC, "ΔT_Fuge = q/h_c = 50 K", fuge=0),
           sonde("Wärmestrom über die Fuge", "fuge_watt", [L, 5, 5], q * 100.0 * 1e-3, "Q = q·A = 2,5 W", fuge=0),
           sonde("Wärmebilanz zugeführt = abgeführt", "bilanz", [0, 5, 5], 1.0, "abgeführt/zugeführt = 1", ref=1.0)],
          parts=2)

# ---------------------------------------------------------------------------------------------- TH7R / TH8R
cad = "TH7R_Stab_Temperaturfeld.stp"
export_step(Box(100, 10, 10, align=(Align.MIN,) * 3), os.path.join(CASES, cad))
stab = load_step_parts(os.path.join(CASES, cad))[0]


def ebene(achse, wert):
    return flaechen(stab, lambda c: abs((c.X, c.Y, c.Z)[achse] - wert) < E_)


def lager(subtype, achse, wert, n, **extra):
    h = ebene(achse, wert)
    d = {"type": "support", "subtype": subtype, "value": "", "hashes": h, "key": f"bc_{n}_{h[0]}", "display": subtype,
         "torque_center": None}
    d.update(extra)
    return d


def stab_projekt(bcs, res):
    return {"cad_path": cad, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
            "resolution": res, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
            "bcs": bcs}


S1 = E * ALPHA * 100.0                                             # 252 MPa
bcs7 = [lager(GLEIT, 1, 0.0, 0), lager(GLEIT, 2, 0.0, 1), lager(BETT, 0, 0.0, 2, bedding=10.0),
        rb_temp(ebene(0, 0.0), 123.0, 3, 0), rb_temp(ebene(0, 100.0), 23.0, 4, 0)]
schreiben("TH7R_Stab_frei_Temperaturfeld",
          "Rapid-Modus Wärmedehnung aus dem Temperaturfeld: freier Stab 100 mm, ΔT(x) = 100·(1 − x/100) K – Verlängerung "
          "α·∫ΔT dx, spannungsfrei", stab_projekt(bcs7, 200),
          [sonde("Temperatur in der Mitte", "temp", [50.0, 5.0, 5.0], 73.0, "T = 23 + 100·(1 − 50/100)"),
           # Bettung auf x = 0 hält die mittlere Verschiebung der Stirnfläche bei 0; exakte Lösung
           # u_x = α·(100·x − x²/2 + (y² + z²)/2 − 33,33) → u_x(100, 5, 5) = α·(5000 − 8,333)
           sonde("Verschiebung u_x am Ende (x = 100, Mitte)", "ux", [100.0, 5.0, 5.0], ALPHA * (5000.0 - 25.0 / 3.0),
                 "u_x = α·∫ΔT dx − α·b·(⟨y²+z²⟩ − y²−z²)/2 = 0,0599 mm"),
           sonde("Von-Mises-Spannung in der Mitte", "svm", [50.0, 5.0, 5.0], 0.0, "spannungsfrei (≤ 0,5 % von E·α·ΔT)",
                 tol=0.005, ref=S1),
           sonde("Von-Mises-Spannung an der Stirnkante", "svm", [100.0, 10.0, 10.0], 0.0,
                 "spannungsfrei (≤ 0,5 % von E·α·ΔT)", tol=0.005, ref=S1)])
bcs8 = [lager(GLEIT, 0, 0.0, 0), lager(GLEIT, 0, 100.0, 1), lager(GLEIT, 2, 0.0, 2), lager(BETT, 1, 0.0, 3, bedding=10.0),
        rb_temp(ebene(1, 0.0), 123.0, 4, 0), rb_temp(ebene(1, 10.0), 23.0, 5, 0)]
schreiben("TH8R_Stab_gesperrt_Temperaturgefaelle",
          "Rapid-Modus Wärmedehnung aus dem Temperaturfeld: Stab längs gesperrt, Gefälle über die Höhe "
          "ΔT(y) = 100·(1 − y/10) K – σ_xx(y) = −E·α·ΔT(y)", stab_projekt(bcs8, 100),
          [sonde(f"σ_xx bei y = {y:g} mm", "sxx", [50.0, y, 5.0], -S1 * (1.0 - y / 10.0), "σ_xx = −E·α·ΔT(y)")
           for y in (2.0, 5.0, 8.0)]
          + [sonde("σ_yy bei y = 5 mm", "syy", [50.0, 5.0, 5.0], 0.0, "σ_yy = 0 (≤ 1 % von E·α·ΔT)", ref=S1)])
