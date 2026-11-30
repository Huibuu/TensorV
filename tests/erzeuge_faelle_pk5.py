"""Validierungsfall PK5 (Exact-Rechnung: Übermaß eines weichen Teils schrittweise herausdrücken; Doku 51 § 10.5b).

P20 O-Ring zwischen zwei Stahlplatten: Schnur d = 4 mm (Neo-Hooke, NR der Bibliothek), ebene Dehnung (Scheibe 0,5 mm,
Stirnflächen geführt), Viertelquerschnitt (Symmetrie x = 0 und z = 0, die untere Platte ist das Spiegelbild der oberen).
Die Platte ist in der Lage für 15 % Verpressung gezeichnet – sie durchdringt die Schnur um 0,3 mm (Übermaß). Schritt 1
drückt das Übermaß heraus (Platte steht), Schritte 2 und 3 fahren die Platte auf 20 % und 25 % Verpressung.

Sollwerte: Konvergenz in sich (Richardson-Extrapolation der Netzfolge, wie P13; Doku 33 „PK5“), dazu als Richtwert
Lindley, P. B. (O-Ring zwischen ebenen Platten, J. Inst. Rubber Ind. 1, 1967):
F/L = E·d·(1,25·c^1,5 + 50·c^6) (ganze Schnur zwischen zwei Platten, c = Verpressung).

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_pk5.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
from build123d import Align, Box, Compound, Cylinder, Pos, Rot, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

CASES = os.path.join(ROOT, "validation", "cases")
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
U_VEKTOR = "Verschiebung Vektor (mm)"
STAHL = {"name": "Stahl", "E": 210000.0, "nu": 0.3, "rho": 7.85}


def bibliothek(name):
    """Werkstoff aus src/data/werkstoffe.json (Kategorie → Name)."""
    with open(os.path.join(ROOT, "src", "data", "werkstoffe.json"), encoding="utf-8") as f:
        daten = json.load(f)
    for kat in daten["kategorien"].values():
        if name in kat:
            return {"name": name, **kat[name]}
    raise KeyError(name)


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center(), str(f.geom_type).split(".")[-1])]


def rb(i, subtype, art, typ, hashes, anzeige, wert="", **extra):
    return {"type": typ, "art": art, "subtype": subtype, "value": wert, "hashes": hashes, "key": f"bc_{i}_{hashes[0]}",
            "display": anzeige, "torque_center": None, **extra}


# ------------------------------------------------------------------------------------------- P20 O-Ring
D_, T_ = 4.0, 0.5                    # Schnurstärke, Dicke der Scheibe (ebene Dehnung)
R_ = D_ / 2.0
C0, C1 = 0.15, 0.25                  # Verpressung durch das Übermaß (Schritt 1) und am Ende (Schritt 3)
B_P, H_P = 1.5 * D_, 2.0             # Platte (halbe Breite, Dicke)
Z_P = R_ * (1.0 - C0)                # Unterseite der Platte: Übermaß R·C0 = 0,3 mm
WEG = R_ * (C1 - C0)                 # Plattenweg Schritt 1 → 3 (Viertel: halbe Verpressung)
FAK = {"1": 0.0, "2": 0.5, "3": 1.0}
NR = bibliothek("NR (Naturkautschuk)")

viertel = Box(R_, T_, R_, align=(Align.MIN, Align.MIN, Align.MIN))
schnur = (Rot(-90, 0, 0) * Cylinder(R_, T_, align=(Align.CENTER, Align.CENTER, Align.MIN))) & viertel
platte = Pos(0, 0, Z_P) * Box(B_P, T_, H_P, align=(Align.MIN, Align.MIN, Align.MIN))
stp = os.path.join(CASES, "P20_ORing.stp")
export_step(Compound([schnur, platte]), stp)
tp = load_step_parts(stp)
if not (tp[0]["shape"].volume < tp[1]["shape"].volume):
    raise SystemExit("Reihenfolge Schnur/Platte unerwartet")
e_ = 1e-6
s_x0 = flaechen(tp[0], lambda c, g: g == "PLANE" and abs(c.X) < e_)
s_z0 = flaechen(tp[0], lambda c, g: g == "PLANE" and abs(c.Z) < e_)
s_y = flaechen(tp[0], lambda c, g: g == "PLANE" and (abs(c.Y) < e_ or abs(c.Y - T_) < e_))
p_x0 = flaechen(tp[1], lambda c, g: g == "PLANE" and abs(c.X) < e_)
p_y = flaechen(tp[1], lambda c, g: g == "PLANE" and (abs(c.Y) < e_ or abs(c.Y - T_) < e_))
p_oben = flaechen(tp[1], lambda c, g: g == "PLANE" and abs(c.Z - (Z_P + H_P)) < e_)
if not all(len(x) == n for x, n in ((s_x0, 1), (s_z0, 1), (s_y, 2), (p_x0, 1), (p_y, 2), (p_oben, 1))):
    raise SystemExit("Flächenwahl nicht eindeutig")
bcs = [rb(0, GLEIT, "gleitend", "support", s_x0, "Symmetrie x Schnur"),
       rb(1, GLEIT, "gleitend", "support", s_z0, "Symmetrie z Schnur (Spiegelbild = untere Platte)"),
       rb(2, GLEIT, "gleitend", "support", s_y, "Stirnflächen Schnur (ebene Dehnung)"),
       rb(3, GLEIT, "gleitend", "support", p_x0, "Symmetrie x Platte"),
       rb(4, GLEIT, "gleitend", "support", p_y, "Stirnflächen Platte (ebene Dehnung)"),
       rb(5, U_VEKTOR, "verschiebung_vektor", "displacement", p_oben,
          "Platte: 15 % (Übermaß) → 20 % → 25 % Verpressung", wert=[0.0, 0.0, -WEG], schritte=FAK)]
proj = {"cad_path": "P20_ORing.stp", "material": dict(NR), "material_units": "MPa", "pitch": 1.0,
        "res_preset_index": 2, "resolution": 200, "cut_cells": True,
        "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs,
        "part_materials": {"0": dict(NR), "1": dict(STAHL)},
        "contacts": [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 1.0, "close_gap": 0.001}]}

# Referenz (Doku 33 „PK5“ Nr. 9–10): Kraft Schnur ↔ Platte je Schritt (Viertel, Scheibe T_). Netzfolge mit K = 100·E₀/h
# (Kontaktnetz 0,34 / 0,24 / 0,17 mm, 5 898 / 9 087 / 15 510 FHG) auf ±0,15 % gleich, nicht monoton (Richardson nicht
# anwendbar) → feinstes Netz; dazu der Rest der Kontaktsteifigkeit auf K → ∞ hochgerechnet (Durchdringung ∝ 1/α: α = 1 000
# am mittleren Netz +0,16 / +0,24 / +0,29 %, ·10/9). Toleranz 3 % wie P13 (vor der Messung festgelegt).
REFERENZ_P20 = {"1": 0.34543, "2": 0.54618, "3": 0.80943}
E0 = NR["E"]


def lindley(c):
    """Lindley (1967): Kraft je Länge der ganzen Schnur (N/mm), c = Verpressung."""
    return E0 * D_ * (1.25 * c ** 1.5 + 50.0 * c ** 6)


probes = []
# Kraft auf die Platte = Reaktion der Symmetrieebene z der Schnur (Lager 1; Gleichgewicht der Schnur, reibungsfrei) – die
# vorgegebene Verschiebung der Platte steht nicht unter den Lagerreaktionen. Die Kuppe der Schnur taugt nicht als Messpunkt:
# sie liegt anfangs in der Platte (Übermaß), die Sonde fände dort ein Element der Platte.
for k, f in FAK.items():
    c = C0 + (C1 - C0) * f
    if REFERENZ_P20:
        probes.append({"name": f"Kraft Schnur ↔ Platte bei {100 * c:g} % Verpressung (Viertel, Scheibe {T_:g} mm)",
                       "field": "reaction_force", "support": 1, "dir": [0, 0, 1], "schritt": int(k),
                       "expected": REFERENZ_P20[k], "tol": 0.03,
                       "formula": f"Konvergenz in sich: Richardson-Extrapolation der Netzfolge (Doku 33 „PK5“); "
                                  f"Richtwert Lindley {lindley(c) * T_ / 2:.4g} N"})
if REFERENZ_P20:
    probes.append({"name": "Normalkraft des Kontakts = Kraft auf die Schnur (25 %)", "field": "contact_force",
                   "point": [0, T_ / 2, R_], "schritt": 3, "expected": REFERENZ_P20["3"], "tol": 0.03,
                   "formula": "Gleichgewicht der Schnur (reibungsfrei)"})
with open(os.path.join(CASES, "P20_ORing.json"), "w", encoding="utf-8") as fh:
    json.dump(proj, fh, ensure_ascii=False, indent=1)
meta = {"id": "P20_ORing", "title": "Exact-Modus Kontakt: O-Ring (NR) zwischen Stahlplatten – Übermaß 15 % "
        "herausdrücken, Verpressung bis 25 %, Kraft-Weg (ebene Dehnung)", "probes": probes, "parts": 2,
        "modus": "praezise", "netz": {"h_max": 0.6, "kontakt_h": 0.24}, "optionen": {"inkremente": "alle"}}
with open(os.path.join(CASES, "P20_ORing.probes.json"), "w", encoding="utf-8") as fh:
    json.dump(meta, fh, ensure_ascii=False, indent=1)
print(f"P20: {len(probes)} Messgrößen; Übermaß {R_ * C0:.3f} mm, Plattenweg {WEG:.3f} mm; Lindley (Viertel, "
      + ", ".join(f"{100 * c:g} %: {lindley(c) * T_ / 2:.4f} N" for c in (0.15, 0.20, 0.25)) + ")")
