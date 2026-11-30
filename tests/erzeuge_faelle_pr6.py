"""Validierungsfälle PR6 (Exact-Rechnung: Kontakt, Reibung, Schraubenvorspannung; Doku 51 § 10).

Erzeugt Projektdatei (.json) und Messgrößen mit Sollwerten (.probes.json) in validation/cases/ (P14–P18). Geometrie und
Randbedingungen der Kontaktfälle des Rapid-Modus werden übernommen (gleiche STEP-Datei, gleiche Sollwerte), neue
Geometrien (Presssitz, Schnapphaken) entstehen hier mit build123d. Ohne GPU, ohne ccx.

    venv\\Scripts\\python.exe tests\\erzeuge_faelle_pr6.py
"""
import copy
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CASES = os.path.join(ROOT, "validation", "cases")


def lade(fall):
    with open(os.path.join(CASES, f"{fall}.json"), encoding="utf-8") as f:
        proj = json.load(f)
    with open(os.path.join(CASES, f"{fall}.probes.json"), encoding="utf-8") as f:
        meta = json.load(f)
    return proj, meta


def schreiben(fall, titel, proj, probes, netz=None, parts=1, vergleich=None, optionen=None):
    with open(os.path.join(CASES, f"{fall}.json"), "w", encoding="utf-8") as fh:
        json.dump(proj, fh, ensure_ascii=False, indent=1)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": parts, "modus": "praezise", "netz": netz or {}}
    if vergleich:
        meta["vergleich"] = vergleich
    if optionen:
        meta["optionen"] = optionen
    with open(os.path.join(CASES, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f"{fall}: {len(probes)} Messgrößen")


# ------------------------------------------------------------------------------------------- P14 Hertz (K4-Geometrie)
# Gleiche Geometrie, Lager, Last und Sollwerte wie der Voxelfall K4 (Zylinder R = 10 auf Block, reibungsfrei, Viertel-
# modell, F = 18 124,6 N je 2 mm). Netz: 0,2 mm an der Kontaktzone (b = 2 mm, 10 Elemente über die halbe Breite).
proj, meta = lade("K4_Hertz_Zylinder")
schreiben("P14_Hertz_Zylinder", "Exact-Modus Kontakt: Hertzscher Linienkontakt – Zylinder auf Ebene (K4-Geometrie), "
          "reibungsfrei, Fläche zu Fläche", proj, copy.deepcopy(meta["probes"]),
          netz={"h_max": 2.0, "kontakt_h": 0.2, "kruemmung": 24}, parts=2, vergleich="K4_Hertz_Zylinder")

# ------------------------------------------------------------------------------------------- P15 Schraube in Hülse (LS1)
# Schraube (ein Körper) in Hülse, Kopf/Mutter mit der Hülse verbunden (gemeinsames Netz), Vorspannung 10 kN in Schritt 1,
# Axiallast 5 kN in Schritt 2: Sollwerte wie LS1 (VDI 2230, Φ = A_S/(A_S + A_P)).
proj, meta = lade("LS1_Kraftverhaeltnis_Huelse")
schreiben("P15_Schraube_Huelse_Kraftverhaeltnis", "Exact-Modus Schraube: Schraube in Hülse, erst Anziehen, dann "
          "Axiallast (Kraftverhältnis, LS1-Geometrie)", proj, copy.deepcopy(meta["probes"]), netz={"h_max": 2.0},
          parts=2, vergleich="LS1_Kraftverhaeltnis_Huelse")

# ------------------------------------------------------------------------------------------- P16 Rutschgrenze (LS4)
# Überlappstoß mit Schraube (LS4-Geometrie), Fuge Reibung μ = 0,2, F_V = 10 kN in Schritt 1, Querlast in Schritt 2 über der
# Rutschgrenze: Lastfall 1 F_Q = 1,1·μ·F_V = 2 200 N, Lastfall 2 F_Q = 1,5·μ·F_V = 3 000 N. Die Fuge gleitet ganz, die
# Reibkraft ist μ·F_K (F_K = F_V, die Querlast ändert die Klemmkraft nicht), den Rest trägt die Schraube über Biegung.
proj, meta = lade("LS4_Rutschgrenze_Haften")
quer = next(b for b in proj["bcs"] if b.get("schritte"))
quer["value"] = [2200.0, 0.0, 0.0]
quer["display"] = "Querlast 1,1·μ·F_V bzw. 1,5·μ·F_V"
quer["load_cases"] = {"1": [2200.0, 0.0, 0.0], "2": [3000.0, 0.0, 0.0]}
proj["load_case_names"] = {"1": "F_Q = 1,1·μ·F_V", "2": "F_Q = 1,5·μ·F_V"}
schraube = next(b for b in proj["bcs"] if "Schraubenvorspannung" in str(b.get("subtype")))
schraube["load_cases"] = {"1": 10000.0, "2": 10000.0}         # Vorspannung in beiden Lastfällen (sonst nur Lastfall 1)
probes = []
for lf, fak in ((1, 1.1), (2, 1.5)):
    probes += [
        {"name": f"Reibschub/Kontaktdruck ∫|τ|/∫p in der Fuge, F_Q = {fak:g}·μ·F_V (Schritt 2)", "field": "friction_mu",
         "contact": 2, "point": [0, 0, 8], "schritt": 2, "lastfall": lf, "expected": 0.2, "tol": 0.005,
         "formula": "Gleiten: ∫|τ| dA = μ·∫p dA (Coulomb-Grenze überall erreicht, ±0,5 %)"},
        {"name": f"Reibkraft in der Fuge, F_Q = {fak:g}·μ·F_V (Schritt 2)", "field": "friction_force", "contact": 2,
         "point": [0, 0, 8], "schritt": 2, "lastfall": lf, "expected": 2000.0, "tol": 0.02,
         "formula": "Gleiten: Reibkraft = μ·F_K ≈ μ·F_V = 0,2·10 000 N (Rutschgrenze)"},
        {"name": f"Klemmkraft in der Fuge, F_Q = {fak:g}·μ·F_V (Schritt 2)", "field": "contact_force", "contact": 2,
         "point": [0, 0, 8], "schritt": 2, "lastfall": lf, "expected": 10000.0, "tol": 0.02,
         "formula": "F_K = F_V (Querlast ändert die Klemmkraft nicht)"},
        {"name": f"Schraubenkraft nach dem Anziehen (Schritt 1, Lastfall {lf})", "field": "bolt_force", "point": [0, 0, 8],
         "schritt": 1, "lastfall": lf, "expected": 10000.0, "tol": 0.02, "formula": "kraftgesteuert: F_S = F_V"}]
schreiben("P16_Rutschgrenze_Gleiten", "Exact-Modus Reibkontakt: Überlappstoß über der Rutschgrenze (Querlast "
          "1,1 und 1,5·μ·F_V), Schraubenvorspannung", proj, probes, netz={"h_max": 4.0, "kontakt_h": 2.5}, parts=3,
          vergleich="LS5_Rutschgrenze_Gleiten")

# ------------------------------------------------------------------------------------------- P17 Presssitz (Lamé)
# Welle (voll, Radius b + δ) in Nabe (Ring b … c), Übermaß δ radial, gleicher Stahl, ebene Dehnung (Stirnflächen
# geführt), Viertelmodell. Fugendruck (ebene Dehnung):  p = E·δ·(c² − b²) / (2·(1 − ν²)·b·c²)
# Nabe: σr = A − B/r², σθ = A + B/r², A = p·b²/(c² − b²), B = A·c²; Welle: σr = σθ = −p.
# u_r(c) = 2·(1 − ν²)·p·b²·c / (E·(c² − b²)).
from build123d import Align, Box, Compound, Cylinder, export_step  # noqa: E402

from src.geometry.importer import load_step_parts  # noqa: E402
from src.praezise.geometrie import face_hash  # noqa: E402

GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
E_ST, NU_ST = 210000.0, 0.3
STAHL = {"E": E_ST, "nu": NU_ST, "rho": 7.85, "name": "Stahl"}


def flaechen(teil, pred):
    return [face_hash(f) for f in teil["shape"].faces() if pred(f.center(), str(f.geom_type).split(".")[-1])]


def rb_gleit(i, hashes, anzeige):
    return {"type": "support", "art": "gleitend", "subtype": GLEIT, "value": "", "hashes": hashes,
            "key": f"bc_{i}_{hashes[0]}", "display": anzeige, "torque_center": None}


def projekt(cad, bcs, contacts, extra=None):
    p = {"cad_path": cad, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
         "resolution": 200, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs,
         "contacts": contacts}
    p.update(extra or {})
    return p


B_, C_, D_, L_ = 20.0, 40.0, 0.02, 10.0
quadrant = Box(2 * C_, 2 * C_, L_, align=(Align.MIN, Align.MIN, Align.MIN))
welle = Cylinder(B_ + D_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN)) & quadrant
nabe = (Cylinder(C_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))
        - Cylinder(B_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))) & quadrant
stp = os.path.join(CASES, "P17_Presssitz.stp")
export_step(Compound([welle, nabe]), stp)
tp = load_step_parts(stp)
if not (tp[0]["shape"].volume < tp[1]["shape"].volume):
    raise SystemExit("Reihenfolge Welle/Nabe unerwartet")
e_ = 1e-6
bcs = []
for i, t in enumerate(tp):
    name = ("Welle", "Nabe")[i]
    bcs.append(rb_gleit(3 * i, flaechen(t, lambda c, g: g == "PLANE" and abs(c.X) < e_), f"Symmetrie x {name}"))
    bcs.append(rb_gleit(3 * i + 1, flaechen(t, lambda c, g: g == "PLANE" and abs(c.Y) < e_), f"Symmetrie y {name}"))
    bcs.append(rb_gleit(3 * i + 2, flaechen(t, lambda c, g: g == "PLANE" and (abs(c.Z) < e_ or abs(c.Z - L_) < e_)),
                        f"Stirnflächen {name} (ebene Dehnung)"))
p_ = E_ST * D_ * (C_ ** 2 - B_ ** 2) / (2 * (1 - NU_ST ** 2) * B_ * C_ ** 2)
A_ = p_ * B_ ** 2 / (C_ ** 2 - B_ ** 2)
Bk = A_ * C_ ** 2
u_c = 2 * (1 - NU_ST ** 2) * p_ * B_ ** 2 * C_ / (E_ST * (C_ ** 2 - B_ ** 2))
s45 = math.sqrt(0.5)
r1, r2, r0 = 20.5, 39.5, 10.0
probes = [
    {"name": "Fugendruck p (Maximum der Kontaktfläche)", "field": "contact_pmax", "point": [0, 0, 5], "expected": p_,
     "tol": 0.05, "formula": "p = E·δ·(c² − b²)/(2·(1 − ν²)·b·c²), ebene Dehnung"},
    {"name": "Normalkraft der Fuge (Viertel)", "field": "contact_force", "point": [0, 0, 5],
     "expected": p_ * math.pi / 2 * B_ * L_, "tol": 0.02, "formula": "N = p·(π/2)·b·L"},
    {"name": f"Nabe σθ bei r = {r1:g} (45°)", "field": "sproj", "dir": [-s45, s45, 0], "point": [r1 * s45, r1 * s45, 5],
     "expected": A_ + Bk / r1 ** 2, "tol": 0.02, "formula": "σθ = A + B/r² (Lamé)"},
    {"name": f"Nabe σθ bei r = {r2:g} (45°)", "field": "sproj", "dir": [-s45, s45, 0], "point": [r2 * s45, r2 * s45, 5],
     "expected": A_ + Bk / r2 ** 2, "tol": 0.02, "formula": "σθ = A + B/r² (Lamé)"},
    {"name": f"Nabe σr bei r = {r1:g} (45°)", "field": "sproj", "dir": [s45, s45, 0], "point": [r1 * s45, r1 * s45, 5],
     "expected": A_ - Bk / r1 ** 2, "tol": 0.02, "formula": "σr = A − B/r² (Lamé)"},
    {"name": f"Welle σr bei r = {r0:g} (45°)", "field": "sproj", "dir": [s45, s45, 0], "point": [r0 * s45, r0 * s45, 5],
     "expected": -p_, "tol": 0.02, "formula": "Vollwelle: σr = σθ = −p"},
    {"name": "Aufweitung der Nabe außen u_r(c)", "field": "ux", "point": [C_, 0.0, 5.0], "expected": u_c, "tol": 0.02,
     "formula": "u_r(c) = 2·(1 − ν²)·p·b²·c/(E·(c² − b²))"},
]
schreiben("P17_Presssitz", "Exact-Modus Kontakt: Presssitz Welle in Nabe (Übermaß 0,02 mm, Lamé), Reibung μ = 0,2",
          projekt("P17_Presssitz.stp", bcs, [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.2, "search": 0.1,
                                              "close_gap": 0.001}]),
          probes, netz={"h_max": 4.0}, parts=2)
print(f"P17: p = {p_:.3f} MPa, u_r(c) = {u_c:.6f} mm")

# ------------------------------------------------------------------------------------------- P19 Gegenrechnung LS7
# Stahlschraube in Aluminiumhülse, Erwärmung um 100 K nach dem Anziehen (LS7, radial freies Lager): Vergleich mit dem
# Rapid-Modus (GL1), Sollwerte wie LS7.
proj, meta = lade("LS7_Waermedehnung_nach_Anziehen")
schreiben_p19 = (proj, meta)

# ------------------------------------------------------------------------------------------- P18 Schnapphaken
# Kragarm (PA6, E = 2 500 MPa, ν = 0,35) L = 20 × b = 4 (y) × h = 2 (z, Oberseite z = 0), Wurzel x = 0 fest. Rastnase oben
# am Ende: Fügeschräge α = 30° (vorn, x = L − a … L), Rastfläche z = y_u = 1 (Länge c = 1), senkrechte Rückseite bei
# x = L − a − c. Gegenstück (Stahl): Block B = 2 × 3, Unterseite z = y_u − δ = 0,2 (Hinterschnitt δ = 0,8 mm), Kanten
# unten mit r = 0,2 gerundet, Abstand anfangs 0,2 mm; es wird um s = 5,5 mm in −x über den Haken geschoben (Weg vorgegeben):
#   Schritt 1 (s = 0,6): Gegenstück gleitet die Schräge hinunter, der Arm biegt sich nach unten (Messung früh auf der
#                        Schräge: der Arm hat sich kaum gedreht – bei s = 1,2 machte die Drehung um ≈ 2° schon +6 % aus),
#   Schritt 2 (s = 3,0): Gegenstück gleitet auf der Rastfläche (Auslenkung δ), Kontakt an der hinteren Nasenkante
#                        (Rastfläche unter beiden Nasenkanten für s = 2,79 … 3,39; bei s = 3,5 sitzt schon die hintere
#                        Rundung des Gegenstücks auf der vorderen Nasenkante),
#   Schritt 3 (s = 5,5): Gegenstück schnappt über die Nase, der Arm federt wieder hoch (Rückstellung).
# Grenze (Doku 51 § 10.7): auf der Rastfläche drückt die Nasenkante gegen die Unterseite des Gegenstücks; Nebenseite
# ist das feiner vernetzte Gegenstück, seine Punkte nahe der Nasenkante sehen die Schräge – dort W/P ≈ 1 statt μ.
# Handrechnung (Reaktion an der Wurzel R = −Kraft auf die Nase; Coulomb μ = 0,2):
#   Schräge: R_x/R_z = (μ + tan α)/(1 − μ·tan α)  (Kräftegleichgewicht an der Schräge, ohne Drehung des Arms)
#   Rastfläche: R_x/R_z = μ;  Auslenkkraft P = R_z = E·I·δ / (l²·(l/3 − μ·e/2)), I = b·h³/12, l = L − a − c (hintere
#     Nasenkante), e = y_u + h/2 (Hebel der Reibkraft zur Balkenachse) – Biegelinie des Kragarms mit Einzelkraft P und
#     Moment μ·P·e; ohne Reibung P = 3·E·I·δ/l³
#   nach dem Einrasten: Arm wieder in der Ausgangslage (u_z ≈ 0), Kontakt offen.
from build123d import Axis, Plane, Polygon, Pos, extrude, fillet  # noqa: E402

L_, BH, H_, YU, ALPHA, C_N, DELTA, BLK, R_K, SPIEL, WEG = 20.0, 4.0, 2.0, 1.0, 30.0, 1.0, 0.8, 2.0, 0.2, 0.2, 5.5
PA6 = {"E": 2500.0, "nu": 0.35, "rho": 1.13, "name": "PA6 (Richtwert)"}
ta = math.tan(math.radians(ALPHA))
A_N = YU / ta
arm = Box(L_, BH, H_, align=(Align.MIN, Align.MIN, Align.MAX))
nase_2d = Polygon((L_ - A_N - C_N, 0.0), (L_ - A_N - C_N, YU), (L_ - A_N, YU), (L_, 0.0), align=None)
nase = extrude(Plane.XZ * nase_2d, amount=BH)
haken = arm + nase
z_u = YU - DELTA
x_b = L_ - A_N + (YU - z_u) / ta + SPIEL                 # vordere Unterkante des Gegenstücks
block = Pos(x_b, 0, z_u) * Box(BLK, BH, 3.0, align=(Align.MIN, Align.MIN, Align.MIN))
block = fillet(block.edges().filter_by(Axis.Y).group_by(Axis.Z)[0], radius=R_K)
stp = os.path.join(CASES, "P18_Schnapphaken.stp")
export_step(Compound([haken, block]), stp)
th = load_step_parts(stp)
if not (th[0]["shape"].center().X < th[1]["shape"].center().X):
    raise SystemExit("Reihenfolge Haken/Gegenstück unerwartet")
wurzel = flaechen(th[0], lambda c, g: g == "PLANE" and abs(c.X) < e_)
oben_g = flaechen(th[1], lambda c, g: g == "PLANE" and abs(c.Z - (z_u + 3.0)) < e_)
fak18 = {"1": 0.6 / WEG, "2": 3.0 / WEG, "3": 1.0}
bcs = [{"type": "support", "art": "fest", "subtype": "Fest (XYZ gesperrt)", "value": "", "hashes": wurzel,
        "key": f"bc_0_{wurzel[0]}", "display": "Wurzel des Hakens", "torque_center": None},
       {"type": "displacement", "art": "verschiebung_vektor", "subtype": "Verschiebung Vektor (mm)",
        "value": [-WEG, 0.0, 0.0], "hashes": oben_g, "key": f"bc_1_{oben_g[0]}", "display": "Gegenstück einschieben",
        "torque_center": None, "schritte": fak18}]
I_ = BH * H_ ** 3 / 12.0
l_k = L_ - A_N - C_N
e_r = YU + H_ / 2.0
mu_ = 0.2
P_rast = PA6["E"] * I_ * DELTA / (l_k ** 2 * (l_k / 3.0 - mu_ * e_r / 2.0))
probes = [
    {"name": "Schräge (Schritt 1): Fügekraft/Auslenkkraft R_x/R_z an der Wurzel", "field": "reaction_ratio", "support": 0,
     "dir": [1, 0, 0], "dir2": [0, 0, 1], "schritt": 1, "expected": (mu_ + ta) / (1 - mu_ * ta), "tol": 0.05,
     "formula": "W/P = (μ + tan α)/(1 − μ·tan α), α = 30°, μ = 0,2 (ohne Drehung des Arms; mit Drehung θ ≈ 1,5·y/l wird "
                "α_eff = α + θ)"},
    {"name": "Schräge (Schritt 1): Reibschub/Kontaktdruck ∫|τ|/∫p (Gleiten)", "field": "friction_mu", "schritt": 1,
     "point": [L_, 0, 0], "expected": mu_, "tol": 0.01, "formula": "Coulomb: Gleiten bei τ = μ·p"},
    {"name": "Rastfläche (Schritt 2): Fügekraft/Auslenkkraft R_x/R_z an der Wurzel", "field": "reaction_ratio",
     "support": 0, "dir": [1, 0, 0], "dir2": [0, 0, 1], "schritt": 2, "expected": mu_, "tol": 0.02,
     "formula": "auf der Rastfläche nur Reibung: W/P = μ"},
    {"name": "Rastfläche (Schritt 2): Auslenkkraft P = R_z an der Wurzel", "field": "reaction_force", "support": 0,
     "dir": [0, 0, 1], "schritt": 2, "expected": P_rast, "tol": 0.05,
     "formula": "P = E·I·δ/(l²·(l/3 − μ·e/2)), l = L − a − c, e = y_u + h/2 (Kragarm, Einzelkraft + Reibmoment)"},
    {"name": "eingerastet (Schritt 3): Arm zurück in der Ausgangslage, u_z der Nase (Bezug δ)", "field": "uz",
     "point": [L_ - A_N - 0.5 * C_N, BH / 2, YU], "schritt": 3, "expected": 0.0, "ref": DELTA, "tol": 0.01,
     "formula": "Rückstellung: elastisch, kein Kontakt mehr → u_z = 0"},
    {"name": "eingerastet (Schritt 3): Kraft an der Wurzel R_z (Bezug P)", "field": "reaction_force", "support": 0,
     "dir": [0, 0, 1], "schritt": 3, "expected": 0.0, "ref": P_rast, "tol": 0.01,
     "formula": "Kontakt offen → keine Kraft"},
]
schreiben("P18_Schnapphaken", "Exact-Modus Kontakt: Schnapphaken – Fügen über die Schräge, Gleiten auf der "
          "Rastfläche, Einrasten und Rückstellung (Reibung μ = 0,2, großes Gleiten)",
          projekt("P18_Schnapphaken.stp", bcs, [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": mu_, "search": 5.0,
                                                 "close_gap": 0.001}],
                  {"material": dict(PA6), "part_materials": {"0": dict(PA6), "1": dict(STAHL)},
                   "praezise": {"grosse_verformung": True}}),
          probes, netz={"h_max": 1.0, "kontakt_h": 0.3}, parts=2, optionen={"inkremente": "alle"})
print(f"P18: l = {l_k:.3f} mm, P = {P_rast:.4f} N (ohne Reibmoment {3 * PA6['E'] * I_ * DELTA / l_k ** 3:.4f} N), "
      f"W/P Schräge {(mu_ + ta) / (1 - mu_ * ta):.4f}")

proj, meta = schreiben_p19
schreiben("P19_Waermedehnung_nach_Anziehen", "Exact-Modus Schraube: Stahlschraube in Aluminiumhülse, Erwärmung um "
          "100 K nach dem Anziehen (Gegenrechnung LS7)", proj, copy.deepcopy(meta["probes"]), netz={"h_max": 2.0},
          parts=2, vergleich="LS7_Waermedehnung_nach_Anziehen")
