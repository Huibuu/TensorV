"""
Erzeugt die Validierungsfälle: STEP-Geometrie (.stp), ladbare Projektdatei (.json) und Beschreibung (CASES.md).

Aufruf (im Projektordner):
    venv\\Scripts\\python.exe validation\\generate_cases.py

Jeder Fall hat eine analytische bzw. Literatur-Referenz und ist so aufgebaut, dass er 1:1 in einem anderen
FEM-Programm nachgerechnet werden kann (gleiche Geometrie, Lagerung und Lasten; Symmetrie über reibungsfreie Lager).
"""
import os
import sys
import json
import math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from build123d import Box, Cylinder, Sphere, Pos, Rot, Align, export_step, Compound   # noqa: E402
from src.geometry.importer import load_step_parts                                  # noqa: E402
from src.main import face_hash, bc_display_text                                     # noqa: E402
from src.bc_arten import temperatur_bc, temperatur_speichern                        # noqa: E402

OUT = os.path.join(ROOT, "validation", "cases")
E, NU, RHO = 210000.0, 0.3, 7.85
G = E / (2 * (1 + NU))
MAT = {"E": E, "nu": NU, "rho": RHO}

FEST = "Fest (XYZ gesperrt)"
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
ZYLIND = "Zylindrisch (radial/tangential/axial)"
K_NORMAL = "Kraft Normal (N)"
K_VEKTOR = "Kraft Vektor X,Y,Z (N)"
DRUCK = "Druck (MPa)"
MOMENT = "Drehmoment Vektor (Nm)"
U_NORMAL = "Verschiebung Normal (mm)"
U_VEKTOR = "Verschiebung Vektor (mm)"
VORSP = "Schraubenvorspannung (N)"



# ----------------------------------------------------------------------------------------- Helfer
def sel(shape, pred):
    """Flächen, deren Schwerpunkt/Typ das Prädikat erfüllen."""
    out = []
    for f in shape.faces():
        c = f.center()
        if pred(c.X, c.Y, c.Z, str(f.geom_type).split(".")[-1]):
            out.append(f)
    if not out:
        raise RuntimeError("Keine Fläche gefunden")
    return out


def bc(bc_type, subtype, value, faces, note, **extra):
    return {"type": bc_type, "subtype": subtype, "value": value, "faces": faces, "note": note, **extra}


def write_case(case):
    os.makedirs(OUT, exist_ok=True)
    name = case["id"]
    stp = os.path.join(OUT, f"{name}.stp")
    export_step(case["shape"], stp)
    parts = load_step_parts(stp)                       # exakt so, wie die App die Datei sieht
    R_frame = None
    if case.get("grid_frame") == "auto":                # Gitterausrichtung F21: R wie beim automatischen Import der App
        from src.geometry import grid_frame as GF
        from src.geometry.importer import part_from_solid
        R_frame, _info = GF.beste_ausrichtung([p["shape"] for p in parts])
        parts_frame = [part_from_solid(p["name"], GF.drehe_shape(p["shape"], R_frame)) for p in parts]
    bcs = []
    for i, b in enumerate(case["bcs"]):
        part = b.get("part", 0)
        if callable(part):                              # Bauteil über die Geometrie bestimmen (Reihenfolge im STEP)
            part = part(parts)
        faces = b["faces"](parts[part]["shape"])        # Auswahl im Modellsystem (CAD) …
        if R_frame is not None:                         # … Hashes dagegen von den Flächen im Rahmen (so speichert die App)
            cand = list(parts_frame[part]["shape"].faces())
            mapped = []
            for f in faces:
                c = f.center()
                cr = R_frame @ _np.array([c.X, c.Y, c.Z])
                best = min(cand, key=lambda g: (_np.linalg.norm(_np.array([g.center().X, g.center().Y, g.center().Z]) - cr)
                                                + abs(g.area - f.area)))
                mapped.append(best)
            faces = mapped
        hashes = [face_hash(f) for f in faces]
        display = bc_display_text(b["type"], b["subtype"], b["value"])
        bcs.append({"type": b["type"], "subtype": b["subtype"], "value": b["value"], "hashes": hashes,
                    "key": f"bc_{i}_{hashes[0]}", "display": display, "torque_center": None,
                    **({"bedding": b["bedding"]} if "bedding" in b else {}),
                    **{k: b[k] for k in ("hinge_point", "hinge_axis", "cyl_lock", "schritt", "schritte", "rp_gesperrt",
                                         "rp_wert", "rp_kopplung") if k in b}})
        b["n_faces"] = len(faces)
    project = {
        "cad_path": f"{name}.stp",
        "material": case.get("material", MAT), "material_units": "MPa", "pitch": 1.0,
        "res_preset_index": 2, "resolution": case["resolution"], "cut_cells": True,
        "gravity": {"enabled": case.get("gravity") is not None,
                    "vector": [str(v) for v in (case.get("gravity") or [0, 0, -9.81])]},
        "bcs": bcs,
    }
    if case.get("part_materials"):                      # eigener Werkstoff je Bauteil: [(Bauteil oder Funktion, Werkstoff)]
        project["part_materials"] = {}
        for sel_, mat_ in case["part_materials"]:
            project["part_materials"][str(sel_(parts) if callable(sel_) else sel_)] = dict(mat_)
    for sel_, dT_ in case.get("temperatur", []):        # Wärmedehnung (Doku 47): ΔT je Bauteil (None = alle), keine Flächen
        project["bcs"].append(temperatur_speichern(temperatur_bc(sel_(parts) if callable(sel_) else sel_, dT_)))
    if R_frame is not None:                             # wie ein von der App gespeichertes Projekt (Modus + R)
        project["grid_frame"] = GF.rahmen_fuer_projekt({"mode": "auto", "R": R_frame, "face": None})
    if case.get("contacts") is not None:               # Kontakt (Baugruppe); sonst erkennt die App beim Laden
        project["contacts"] = []
        for c in case["contacts"]:
            a = c["a"](parts) if callable(c["a"]) else c["a"]
            b_ = c["b"](parts) if callable(c["b"]) else c["b"]
            project["contacts"].append({"part_a": int(a), "part_b": int(b_), "type": c["type"], "mu": c.get("mu", 0.2),
                                        "search": c.get("search", 0.5), "close_gap": c.get("close_gap", 0.02)})
    with open(os.path.join(OUT, f"{name}.json"), "w", encoding="utf-8") as fh:
        json.dump(project, fh, indent=4)
    meta = {"id": name, "title": case["title"], "probes": case["probes"], "parts": len(parts)}
    with open(os.path.join(OUT, f"{name}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=4)
    return parts


# ----------------------------------------------------------------------------------------- Fälle
CASES = []

# T01 Zugstab, Kraft normal -------------------------------------------------------------------
F01, A01 = 10000.0, 100.0
CASES.append({
    "id": "T01_Zugstab_Kraft",
    "title": "Zugstab – Kraft normal (Normalkraft)",
    "shape": Box(100, 10, 10, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Quader 100 × 10 × 10 mm, x = 0…100, y = 0…10, z = 0…10",
    "resolution": 200,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "Seitenfläche y = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Seitenfläche z = 0"),
        bc("force", K_NORMAL, -F01, lambda s: sel(s, lambda x, y, z, t: abs(x - 100) < 1e-6), "Stirnfläche x = 100 (−10 000 N = Zug)"),
    ],
    "probes": [
        {"name": "σxx in Stabmitte", "field": "sxx", "point": [50, 5, 5], "expected": F01 / A01, "tol": 0.03,
         "formula": "σ = F / A = 10 000 / 100"},
        {"name": "Verlängerung u_x am Ende", "field": "ux", "point": [100, 5, 5], "expected": F01 * 100 / (E * A01), "tol": 0.03,
         "formula": "Δl = F·l / (E·A)"},
        {"name": "Querkontraktion u_y an y = 10", "field": "uy", "point": [50, 10, 5], "expected": -NU * F01 / (E * A01) * 10, "tol": 0.05,
         "formula": "u_y = −ν·σ/E · b"},
    ],
    "reference": "Elementare Festigkeitslehre (Hooke), exakt für diese Lagerung (statisch bestimmt, keine Querdehnungsbehinderung).",
    "literature": ["[1] Gross, Hauger, Schröder, Wall: Technische Mechanik 2 – Elastostatik, Kap. 1 (Zug und Druck in Stäben)", "[2] Hibbeler: Mechanics of Materials, Kap. 3–4 (Axial Load)"],
})

# T02 Kragbalken, Kraft Vektor ----------------------------------------------------------------
L02, b02, F02 = 200.0, 20.0, 1000.0
I02 = b02 ** 4 / 12
A02 = b02 ** 2
d_eb = F02 * L02 ** 3 / (3 * E * I02)
d_sh = F02 * L02 / (5 / 6 * G * A02)
CASES.append({
    "id": "T02_Kragbalken_KraftVektor",
    "title": "Kragbalken – Kraft als Vektor (Querkraft am Ende)",
    "shape": Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "Quader 200 × 20 × 20 mm, x = 0…200, y = −10…10, z = −10…10",
    "resolution": 200,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0"),
        bc("force", K_VEKTOR, [0.0, 0.0, -F02], lambda s: sel(s, lambda x, y, z, t: abs(x - 200) < 1e-6), "Stirnfläche x = 200, F = (0, 0, −1000) N"),
    ],
    "probes": [
        {"name": "Durchbiegung u_z am Ende", "field": "uz", "point": [200, 0, 0], "expected": -(d_eb + d_sh), "tol": 0.03,
         "formula": "w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko)"},
        {"name": "Biegespannung σxx oben bei L/2", "field": "sxx", "point": [100, 0, 10], "expected": F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = M·c/I, M = F·L/2"},
        {"name": "Biegespannung σxx unten bei L/2", "field": "sxx", "point": [100, 0, -10], "expected": -F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = −M·c/I"},
    ],
    "reference": "Timoshenko-Balkentheorie. Im 3D-Volumenmodell ist die Durchbiegung durch die Einspannung ~0.5 % größer.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)", "[4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Balken, Tabelle Kragträger mit Einzellast)", "[5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)"],
})

# T03 Dickwandiges Rohr, Innendruck (Viertel) -------------------------------------------------
ri, ro, p03 = 20.0, 40.0, 100.0
quarter = Box(50, 50, 20, align=(Align.MIN, Align.MIN, Align.MIN))
tube_q = (Cylinder(ro, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Cylinder(ri, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))) & quarter
k03 = (ro ** 2 + ri ** 2) / (ro ** 2 - ri ** 2)
s_t03 = p03 * k03
s_r03 = -p03
vm03 = math.sqrt(s_t03 ** 2 + s_r03 ** 2 - s_t03 * s_r03)
u03 = ri * p03 * ri ** 2 / (E * (ro ** 2 - ri ** 2)) * ((1 - NU) + (1 + NU) * ro ** 2 / ri ** 2)
CASES.append({
    "id": "T03_Rohr_Innendruck",
    "title": "Dickwandiges Rohr – Innendruck (Druck auf gekrümmter Fläche)",
    "shape": tube_q,
    "geometry": "Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 20 mm (z = 0…20), Quadrant x ≥ 0, y ≥ 0",
    "resolution": 120,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0"),
        bc("force", DRUCK, p03, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30), "Innenfläche r = 20 (100 MPa)"),
    ],
    "probes": [
        {"name": "Tangentialspannung σθ innen (= σxx bei x = 0)", "field": "sxx", "point": [0, ri, 10], "expected": s_t03, "tol": 0.05,
         "formula": "σθ(r_i) = p·(r_a² + r_i²)/(r_a² − r_i²)"},
        {"name": "Radialspannung σr innen (= σyy bei x = 0) ¹", "field": "syy", "point": [0, ri, 10], "expected": s_r03, "tol": 0.05,
         "formula": "σr(r_i) = −p"},
        {"name": "Tangentialspannung σθ außen", "field": "sxx", "point": [0, ro, 10], "expected": 2 * p03 * ri ** 2 / (ro ** 2 - ri ** 2), "tol": 0.05,
         "formula": "σθ(r_a) = 2·p·r_i²/(r_a² − r_i²)"},
        {"name": "Von-Mises innen", "field": "svm", "point": [0, ri, 10], "expected": vm03, "tol": 0.05,
         "formula": "√(σθ² + σr² − σθ·σr), σz = 0 (offenes Rohr)"},
        {"name": "Radialverschiebung innen (u_y bei x = 0)", "field": "uy", "point": [0, ri, 10], "expected": u03, "tol": 0.03,
         "formula": "u = r_i·p·r_i²/(E(r_a² − r_i²))·[(1−ν) + (1+ν)·r_a²/r_i²] (ebener Spannungszustand)"},
    ],
    "reference": "Lamé-Gleichungen, dickwandiges Rohr mit offenen Enden (σz = 0).",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (Rotationssymmetrische Spannungsverteilung – dickwandiges Rohr)", "[3] Dubbel, Festigkeitslehre (dickwandige Rohre)", "[4] Roark's Formulas for Stress and Strain, Kap. 13 (dickwandige Druckbehälter)"],
})

# T09 Dickwandiges Rohr, außen eingespannt (Viertel, ebener Verzerrungszustand) -------------------
# Prüft Spannungen DIREKT AN EINER FESTEN LAGERUNG auf einer gekrümmten Fläche (dokumentation/28, Maßnahme 5).
L09 = 10.0
tube_q09 = (Cylinder(ro, L09, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Cylinder(ri, L09, align=(Align.CENTER, Align.CENTER, Align.MIN))) & quarter
lam09 = E * NU / ((1 + NU) * (1 - 2 * NU))
mu09 = E / (2 * (1 + NU))
# u_r = A·r + B/r, u_r(r_a) = 0 -> B = −A·r_a²;  σr(r_i) = −p -> A = −p / (2(λ+μ) + 2μ r_a²/r_i²)
A09 = -p03 / (2 * (lam09 + mu09) + 2 * mu09 * ro ** 2 / ri ** 2)
B09 = -A09 * ro ** 2
s_r09 = lambda r: 2 * (lam09 + mu09) * A09 - 2 * mu09 * B09 / r ** 2     # noqa: E731
s_t09 = lambda r: 2 * (lam09 + mu09) * A09 + 2 * mu09 * B09 / r ** 2     # noqa: E731
CASES.append({
    "id": "T09_Rohr_Aussen_Eingespannt",
    "title": "Dickwandiges Rohr – Innendruck, Außenfläche fest eingespannt (Spannung an der Lagerung)",
    "shape": tube_q09,
    "geometry": "Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 10 mm (z = 0…10), Quadrant x ≥ 0, y ≥ 0",
    "resolution": 120,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0 (ebener Verzerrungszustand)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z - L09) < 1e-6), "Stirnfläche z = 10 (ebener Verzerrungszustand)"),
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) > 30), "Außenfläche r = 40 fest"),
        bc("force", DRUCK, p03, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30), "Innenfläche r = 20 (100 MPa)"),
    ],
    "probes": [
        {"name": "Radialspannung σr an der Einspannung (= σyy bei x = 0, r = 40)", "field": "syy", "point": [0, ro, 5], "expected": s_r09(ro), "tol": 0.05,
         "formula": "σr(r_a) = 2(λ+2μ)·A, A = −p/(2(λ+μ) + 2μ·r_a²/r_i²)"},
        {"name": "Tangentialspannung σθ an der Einspannung (= σxx bei x = 0, r = 40)", "field": "sxx", "point": [0, ro, 5], "expected": s_t09(ro), "tol": 0.05,
         "formula": "σθ(r_a) = 2λ·A"},
        {"name": "Tangentialspannung σθ innen", "field": "sxx", "point": [0, ri, 5], "expected": s_t09(ri), "tol": 0.05,
         "formula": "σθ(r_i) = 2(λ+μ)A + 2μB/r_i², B = −A·r_a²"},
        {"name": "Radialspannung σr innen", "field": "syy", "point": [0, ri, 5], "expected": -p03, "tol": 0.05,
         "formula": "σr(r_i) = −p"},
        {"name": "Radialverschiebung innen (u_y bei x = 0)", "field": "uy", "point": [0, ri, 5], "expected": A09 * ri + B09 / ri, "tol": 0.03,
         "formula": "u_r(r_i) = A·r_i + B/r_i (nach außen positiv)"},
    ],
    "reference": "Lamé, ebener Verzerrungszustand (Stirnflächen gleitend gelagert), Außenfläche u = 0: u_r = A·r + B/r.",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (Rotationssymmetrische Spannungsverteilung)", "[1] Gross et al.: Technische Mechanik 2 (dickwandige Rohre)"],
})

# T04 Torsion Rundwelle ------------------------------------------------------------------------
r04, L04, T04 = 10.0, 200.0, 100.0  # Nm
J04 = math.pi * (2 * r04) ** 4 / 32
tau04 = T04 * 1000 * r04 / J04
CASES.append({
    "id": "T04_Welle_Torsion",
    "title": "Rundwelle – Drehmoment (Torsion)",
    "shape": Cylinder(r04, L04, align=(Align.CENTER, Align.CENTER, Align.MIN)),
    "geometry": "Zylinder Ø 20 mm, Länge 200 mm (z = 0…200)",
    "resolution": 300,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0"),
        bc("force", MOMENT, [0.0, 0.0, T04], lambda s: sel(s, lambda x, y, z, t: abs(z - L04) < 1e-6), "Stirnfläche z = 200, M = (0, 0, 100) Nm"),
    ],
    "probes": [
        {"name": "Von-Mises an der Oberfläche (z = 100)", "field": "svm", "point": [r04, 0, 100], "expected": math.sqrt(3) * tau04, "tol": 0.05,
         "formula": "τ = T·r/J, σv = √3·τ"},
        {"name": "Verdrehung: u_y(z=150) − u_y(z=50) bei r = 10", "field": "uy_diff", "point": [r04, 0, 150], "point2": [r04, 0, 50],
         "expected": r04 * T04 * 1000 * 100 / (G * J04), "tol": 0.03, "formula": "Δφ = T·Δl/(G·J), u = r·Δφ"},
    ],
    "reference": "Torsion des Kreisquerschnitts (Saint-Venant), J = π·d⁴/32.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 5 (Torsion)", "[4] Roark's Formulas for Stress and Strain, Kap. 10 (Torsion, Vollkreisquerschnitt)"],
})

# T05 Zugstab, Verschiebung normal -------------------------------------------------------------
CASES.append({
    "id": "T05_Zugstab_VerschiebungNormal",
    "title": "Zugstab – vorgegebene Verschiebung normal",
    "shape": Box(100, 10, 10, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Quader 100 × 10 × 10 mm, x = 0…100, y = 0…10, z = 0…10",
    "resolution": 200,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "Seitenfläche y = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Seitenfläche z = 0"),
        bc("displacement", U_NORMAL, -0.05, lambda s: sel(s, lambda x, y, z, t: abs(x - 100) < 1e-6), "Stirnfläche x = 100: −0.05 mm (= 0.05 mm nach außen)"),
    ],
    "probes": [
        {"name": "σxx in Stabmitte", "field": "sxx", "point": [50, 5, 5], "expected": E * 0.05 / 100, "tol": 0.03, "formula": "σ = E·Δl/l"},
        {"name": "u_x am Ende", "field": "ux", "point": [100, 5, 5], "expected": 0.05, "tol": 0.01, "formula": "Vorgabe"},
        {"name": "u_x in Stabmitte", "field": "ux", "point": [50, 5, 5], "expected": 0.025, "tol": 0.02, "formula": "linear"},
    ],
    "reference": "Hooke, exakt (statisch bestimmt).",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 1 (Hookesches Gesetz)"],
})

# T06 Kragbalken, Verschiebung Vektor (geführtes Ende) ----------------------------------------
d06 = 0.5
F06 = d06 / (L02 ** 3 / (12 * E * I02) + L02 / (5 / 6 * G * A02))
CASES.append({
    "id": "T06_Balken_VerschiebungVektor",
    "title": "Balken – Ende per Verschiebungsvektor geführt",
    "shape": Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "Quader 200 × 20 × 20 mm, x = 0…200, y = −10…10, z = −10…10",
    "resolution": 200,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0"),
        bc("displacement", U_VEKTOR, [0.0, 0.0, -d06], lambda s: sel(s, lambda x, y, z, t: abs(x - 200) < 1e-6), "Stirnfläche x = 200: (0, 0, −0.5) mm"),
    ],
    "probes": [
        {"name": "σxx oben bei L/4", "field": "sxx", "point": [50, 0, 10], "expected": F06 * (L02 / 4) * 10 / I02, "tol": 0.05,
         "formula": "M(x) = F·(L/2 − x), F = δ / (L³/(12EI) + L/(κGA))"},
        {"name": "σxx oben bei 3L/4", "field": "sxx", "point": [150, 0, 10], "expected": -F06 * (L02 / 4) * 10 / I02, "tol": 0.05,
         "formula": "Wendepunkt in Balkenmitte"},
        {"name": "u_z in Balkenmitte", "field": "uz", "point": [100, 0, 0], "expected": -d06 / 2, "tol": 0.03, "formula": "Symmetrie: δ/2"},
    ],
    "reference": "Beidseitig eingespannter Balken mit Endverschiebung (Timoshenko).",
    "literature": ["[4] Roark's Formulas for Stress and Strain, Kap. 8 (Balken: Einspannung / geführtes Ende)", "[1] Gross et al.: Technische Mechanik 2, Kap. 4 (statisch unbestimmte Balken)"],
})

# T07 Hängender Stab, Schwerkraft --------------------------------------------------------------
L07 = 1000.0
g07 = 9.81
rho_t = RHO * 1e-9
CASES.append({
    "id": "T07_Stab_Schwerkraft",
    "title": "Hängender Stab – Eigengewicht (Schwerkraft)",
    "shape": Box(20, 20, L07, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Quader 20 × 20 × 1000 mm, z = 0…1000, oben (z = 1000) aufgehängt",
    "resolution": 500,
    "gravity": [0.0, 0.0, -g07],
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z - L07) < 1e-6), "Oberseite z = 1000"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Seitenfläche x = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "Seitenfläche y = 0"),
    ],
    "probes": [
        {"name": "σzz bei halber Höhe", "field": "szz", "point": [10, 10, 500], "expected": rho_t * g07 * 1000 * 500, "tol": 0.03,
         "formula": "σ(z) = ρ·g·z"},
        {"name": "σzz knapp unter der Aufhängung (z = 900)", "field": "szz", "point": [10, 10, 900], "expected": rho_t * g07 * 1000 * 900, "tol": 0.03,
         "formula": "σ(z) = ρ·g·z"},
        {"name": "Absenkung des unteren Endes", "field": "uz", "point": [10, 10, 0], "expected": -rho_t * g07 * 1000 * L07 ** 2 / (2 * E), "tol": 0.03,
         "formula": "w = ρ·g·L²/(2E)"},
    ],
    "reference": "Stab unter Eigengewicht, exakt. Erdbeschleunigung 9.81 m/s² in −Z, Dichte 7850 kg/m³.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 1 (Stab unter Eigengewicht)"],
})

# T08 Schraube in Hülse, Vorspannung -----------------------------------------------------------
F08 = 10000.0
bolt = Cylinder(4, 60, align=(Align.CENTER, Align.CENTER, Align.MIN))
disc_lo = Cylinder(12, 6, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Cylinder(4, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
tube08 = Pos(0, 0, 6) * (Cylinder(10, 48, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Cylinder(6, 48, align=(Align.CENTER, Align.CENTER, Align.MIN)))
disc_hi = Pos(0, 0, 54) * disc_lo
sleeve = disc_lo + tube08 + disc_hi
A_s08 = math.pi * (10 ** 2 - 6 ** 2)
A_b08 = math.pi * 4 ** 2
CASES.append({
    "id": "T08_Schraube_Vorspannung",
    "title": "Schraube in Hülse – Schraubenvorspannung",
    "shape": Compound([bolt, sleeve]),
    "geometry": ("Baugruppe: Schraube Ø 8 × 60 mm (z = 0…60) und Hülse (Rohr Ø 20/12, z = 6…54) mit zwei Scheiben "
                 "Ø 24 × 6 mm (Bohrung Ø 8) an den Enden. Schraube und Scheiben sind in den Bohrungen verbunden (verklebt), "
                 "zwischen Schaft und Hülse 2 mm Spalt."),
    "resolution": 240,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6 and t == "PLANE"), "Unterseite der unteren Scheibe (z = 0)", ) | {"part": 1},
        bc("force", VORSP, F08, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER"), "Mantelfläche der Schraube, 10 000 N") | {"part": 0},
    ],
    "probes": [
        {"name": "σzz in der Hülse (Mitte)", "field": "szz", "point": [8, 0, 30], "expected": -F08 / A_s08, "tol": 0.05,
         "formula": "Hülse trägt −F: σ = −F/A_Hülse (Gleichgewicht)"},
        {"name": "σzz im Schraubenschaft (Mitte)", "field": "szz", "point": [0, 0, 30], "expected": F08 / A_b08, "tol": 0.05,
         "formula": "σ = F/A_Schaft (inkl. Vorspannung)"},
        {"name": "erreichte Schraubenkraft", "field": "bolt_force", "point": [0, 0, 30], "expected": F08, "tol": 0.02,
         "formula": "Vorgabe (kraftgesteuerte Vorspannung)"},
    ],
    "reference": "Gleichgewicht im verspannten System. Vorspannkraft 10 000 N auf den Schaft, Kontakt Schraube/Scheiben 'Verbund'.",
    "literature": ["[7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kräfte im verspannten System)"],
})

# T10 Schraube mit Kopf und Mutter (ein Körper), Vorspannung ------------------------------------
# Wie T08, aber der Schraubenkörper hat Kopf und Mutter (Ø 16 × 6 mm, mit dem Schaft verschmolzen). Der Querschnitt
# im Mittelschnitt ist der Schaft (Ø 8), nicht Volumen/Länge des ganzen Körpers.
bolt10 = (Pos(0, 0, -6) * Cylinder(8, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))
          + Cylinder(4, 60, align=(Align.CENTER, Align.CENTER, Align.MIN))
          + Pos(0, 0, 60) * Cylinder(8, 6, align=(Align.CENTER, Align.CENTER, Align.MIN)))
CASES.append({
    "id": "T10_Schraube_Kopf_Vorspannung",
    "title": "Schraube mit Kopf und Mutter in Hülse – Schraubenvorspannung (Querschnitt im Mittelschnitt)",
    "shape": Compound([bolt10, sleeve]),
    "geometry": ("Wie T08, aber der Schraubenkörper ist ein Bauteil aus Schaft Ø 8 × 60 mm (z = 0…60), Kopf Ø 16 × 6 mm "
                 "(z = 60…66) und Mutter Ø 16 × 6 mm (z = −6…0). Volumen/Länge des ganzen Körpers wäre 75 mm² statt "
                 "50,3 mm² Schaftquerschnitt."),
    "resolution": 240,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6 and t == "PLANE"), "Unterseite der unteren Scheibe (z = 0)", ) | {"part": 1},
        bc("force", VORSP, F08, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and abs(z - 30) < 1e-6), "Schaftmantel der Schraube, 10 000 N") | {"part": 0},
    ],
    "probes": [
        {"name": "σzz in der Hülse (Mitte)", "field": "szz", "point": [8, 0, 30], "expected": -F08 / A_s08, "tol": 0.05,
         "formula": "Hülse trägt −F: σ = −F/A_Hülse (Gleichgewicht)"},
        {"name": "σzz im Schraubenschaft (Mitte)", "field": "szz", "point": [0, 0, 30], "expected": F08 / A_b08, "tol": 0.05,
         "formula": "σ = F/A_Schaft (inkl. Vorspannung)"},
        {"name": "erreichte Schraubenkraft", "field": "bolt_force", "point": [0, 0, 30], "expected": F08, "tol": 0.02,
         "formula": "Vorgabe (kraftgesteuert)"},
    ],
    "reference": "Gleichgewicht im verspannten System; Schnitt in Schaftmitte: Schaft +F, Hülse −F (statisch bestimmt, unabhängig von Kopf und Mutter).",
    "literature": ["[7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kräfte im verspannten System)"],
})

# C1 Welle Biegung + Torsion ------------------------------------------------------------------
I_c1 = math.pi * (2 * r04) ** 4 / 64
s_b = 1000.0 * 100 * r04 / I_c1
CASES.append({
    "id": "C1_Welle_Biegung_Torsion",
    "title": "Kombiniert: Rundwelle mit Querkraft und Drehmoment",
    "shape": Cylinder(r04, L04, align=(Align.CENTER, Align.CENTER, Align.MIN)),
    "geometry": "Zylinder Ø 20 mm, Länge 200 mm (z = 0…200)",
    "resolution": 300,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0"),
        bc("force", K_VEKTOR, [1000.0, 0.0, 0.0], lambda s: sel(s, lambda x, y, z, t: abs(z - L04) < 1e-6), "Stirnfläche z = 200, F = (1000, 0, 0) N"),
        bc("force", MOMENT, [0.0, 0.0, T04], lambda s: sel(s, lambda x, y, z, t: abs(z - L04) < 1e-6), "Stirnfläche z = 200, M = (0, 0, 100) Nm"),
    ],
    "probes": [
        {"name": "Von-Mises bei z = 100, x = +10 (Druckseite)", "field": "svm", "point": [r04, 0, 100], "expected": math.sqrt(s_b ** 2 + 3 * tau04 ** 2), "tol": 0.05,
         "formula": "σv = √(σb² + 3τ²), σb = F·(L−z)·r/I, τ = T·r/J"},
        {"name": "Von-Mises bei z = 100, x = −10 (Zugseite)", "field": "svm", "point": [-r04, 0, 100], "expected": math.sqrt(s_b ** 2 + 3 * tau04 ** 2), "tol": 0.05,
         "formula": "wie oben"},
        {"name": "Biegespannung σzz bei z = 100, x = −10", "field": "szz", "point": [-r04, 0, 100], "expected": s_b, "tol": 0.05,
         "formula": "Kraft in +x biegt die Welle nach +x → Zug auf der Seite x = −10"},
    ],
    "reference": "Superposition Biegung (Euler-Bernoulli) und Torsion, Gestaltänderungsenergiehypothese.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4, 5 und 9 (Biegung, Torsion, Festigkeitshypothesen)", "[9] Roloff/Matek: Maschinenelemente, Kap. Achsen und Wellen (Vergleichsspannung)"],
})

# C2 Rohr Innendruck + Axialzug ---------------------------------------------------------------
s_z = 50.0
A_q = math.pi * (ro ** 2 - ri ** 2) / 4
vm_c2 = math.sqrt(0.5 * ((s_t03 - s_r03) ** 2 + (s_r03 - s_z) ** 2 + (s_z - s_t03) ** 2))
CASES.append({
    "id": "C2_Rohr_Druck_Axialzug",
    "title": "Kombiniert: dickwandiges Rohr mit Innendruck und Axialzug",
    "shape": tube_q,
    "geometry": "wie T03: Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 20 mm",
    "resolution": 120,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0"),
        bc("force", DRUCK, p03, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30), "Innenfläche r = 20 (100 MPa)"),
        bc("force", K_NORMAL, -round(s_z * A_q, 3), lambda s: sel(s, lambda x, y, z, t: abs(z - 20) < 1e-6), f"Stirnfläche z = 20: −{s_z * A_q:.1f} N (Zug, σz = 50 MPa)"),
    ],
    "probes": [
        {"name": "σθ innen (σxx bei x = 0)", "field": "sxx", "point": [0, ri, 10], "expected": s_t03, "tol": 0.05, "formula": "Lamé"},
        # Toleranz 6 %: konvergierte Lösung +5,05 % (Diskretisierung an der gekrümmten Innenwand), siehe "reference"
        {"name": "σz (σzz) innen", "field": "szz", "point": [0, ri, 10], "expected": s_z, "tol": 0.05, "formula": "σz = F/A"},
        {"name": "Von-Mises innen", "field": "svm", "point": [0, ri, 10], "expected": vm_c2, "tol": 0.05, "formula": "σv aus σθ, σr, σz"},
        {"name": "Radialverschiebung innen (u_y)", "field": "uy", "point": [0, ri, 10], "expected": u03 - NU * s_z * ri / E, "tol": 0.04,
         "formula": "Lamé + Querkontraktion −ν·σz·r/E"},
    ],
    "reference": "Lamé + Superposition Axialspannung. Toleranz ±5 % (ab v3.7.1 einheitlich, Vorgabe Nutzer; bis v3.7.0 ±6 %): Die voll auskonvergierte Lösung (PCG 1e-9) lag bei +5,05 % – Diskretisierungsfehler der Voxel an der gekrümmten Innenwand. Bis v3.0.2 lag der Wert nur deshalb in ±5 %, weil der PCG mit dem damaligen Glätter früher abbrach (+4,8 … +4,9 %).",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (dickwandiges Rohr)", "[4] Roark's Formulas for Stress and Strain, Kap. 13"],
})

# K1 Lochplatte (Viertel) ----------------------------------------------------------------------
plate = Box(50, 50, 1, align=(Align.MIN, Align.MIN, Align.MIN)) - Cylinder(5, 3)
dW = 10.0 / 100.0
kt_net = 2 + (1 - dW) ** 3   # Heywood
CASES.append({
    "id": "K1_Lochplatte",
    "title": "Komplex: Lochplatte unter Zug (Kerbspannung)",
    "shape": plate,
    "geometry": "Viertel der Platte 100 × 100 × 1 mm mit Bohrung Ø 10 mm (Mitte im Ursprung): x = 0…50, y = 0…50, z = 0…1",
    "resolution": 400,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Unterseite z = 0"),
        bc("force", K_NORMAL, -500.0, lambda s: sel(s, lambda x, y, z, t: abs(x - 50) < 1e-6), "Stirnfläche x = 50: −500 N (σ0 = 10 MPa Zug)"),
    ],
    "probes": [
        {"name": "Kerbspannung σxx am Lochscheitel", "field": "sxx", "point": [0, 5, 0.5], "expected": kt_net * 10 / (1 - dW), "tol": 0.04,
         "formula": "Heywood: Kt,net = 2 + (1 − d/W)³, σmax = Kt,net·σ0/(1 − d/W)"},
        {"name": "Nennspannung σxx weit weg", "field": "sxx", "point": [45, 45, 0.5], "expected": 10.0, "tol": 0.03, "formula": "σ0 = F/A"},
    ],
    "reference": "Heywood (1952) bzw. Peterson's Stress Concentration Factors, Chart 4.1 (d/W = 0.1 → Kt,g ≈ 3.03).",
    "literature": ["[10] Pilkey, Pilkey: Peterson's Stress Concentration Factors, 3. Aufl., Kap. 4 (Platte endlicher Breite mit zentraler Bohrung unter Zug)", "[11] Heywood: Designing by Photoelasticity, Chapman & Hall, 1952 (Näherungsformel Kt,net = 2 + (1 − d/W)³)", "[12] Kirsch: Die Theorie der Elastizität und die Bedürfnisse der Festigkeitslehre, Zeitschrift des VDI 42 (1898), S. 797–807"],
})

# K2 Hohlkugel Innendruck (Achtel) -------------------------------------------------------------
oct_box = Box(50, 50, 50, align=(Align.MIN, Align.MIN, Align.MIN))
sph = (Sphere(ro) - Sphere(ri)) & oct_box
s_t_k2 = p03 * (ro ** 3 + 2 * ri ** 3) / (2 * (ro ** 3 - ri ** 3))
u_k2 = p03 * ri / (E * (ro ** 3 - ri ** 3)) * ((1 - 2 * NU) * ri ** 3 + (1 + NU) * ro ** 3 / 2)
CASES.append({
    "id": "K2_Hohlkugel_Innendruck",
    "title": "Komplex: dickwandige Hohlkugel unter Innendruck",
    "shape": sph,
    "geometry": "Achtel einer Hohlkugel r_i = 20, r_a = 40 mm (Mittelpunkt im Ursprung), x, y, z ≥ 0",
    "resolution": 200,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6 and t == "PLANE"), "Schnittfläche z = 0"),
        bc("force", DRUCK, p03, lambda s: sel(s, lambda x, y, z, t: t == "SPHERE" and math.sqrt(x * x + y * y + z * z) < 30), "innere Kugelfläche (100 MPa)"),
    ],
    "probes": [
        {"name": "Von-Mises innen (Raumdiagonale)", "field": "svm", "point": [ri / 3 ** 0.5] * 3, "expected": s_t_k2 + p03, "tol": 0.05,
         "formula": "σv = σt − σr, σt(r_i) = p·(r_a³ + 2r_i³)/(2(r_a³ − r_i³)), σr = −p"},
        {"name": "Von-Mises außen (Raumdiagonale)", "field": "svm", "point": [ro / 3 ** 0.5] * 3, "expected": 1.5 * p03 * ri ** 3 / (ro ** 3 - ri ** 3), "tol": 0.05,
         "formula": "σv(r_a) = σt(r_a) = 3·p·r_i³/(2(r_a³ − r_i³))"},
        {"name": "Tangentialspannung innen (σyy auf der x-Achse)", "field": "syy", "point": [ri, 0, 0], "expected": s_t_k2, "tol": 0.05,
         "formula": "σt(r_i) = p·(r_a³ + 2r_i³)/(2(r_a³ − r_i³))"},
        {"name": "Radialspannung innen (σxx auf der x-Achse) ¹", "field": "sxx", "point": [ri, 0, 0], "expected": -p03, "tol": 0.05, "formula": "σr(r_i) = −p"},
        {"name": "Radialverschiebung innen (u_x auf der x-Achse)", "field": "ux", "point": [ri, 0, 0], "expected": u_k2, "tol": 0.03,
         "formula": "u = p·r_i/(E(r_a³ − r_i³))·[(1−2ν)r_i³ + (1+ν)r_a³/2]"},
        {"name": "Radialverschiebung innen, Diagonale (u_x = u/√3)", "field": "ux", "point": [ri / 3 ** 0.5] * 3, "expected": u_k2 / 3 ** 0.5, "tol": 0.03,
         "formula": "u_x = u(r_i)/√3"},
    ],
    "reference": "Lamé-Lösung der dickwandigen Hohlkugel (z.B. Timoshenko/Goodier, Theory of Elasticity, §141).",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. zur rotationssymmetrischen Spannungsverteilung in der Kugel (dickwandige Hohlkugel unter Innendruck)", "[4] Roark's Formulas for Stress and Strain, Kap. 13 (dickwandige Kugelbehälter)"],
})


# H9 Balken mit Gelenk an einem Ende  --------------------------------
# Einseitig eingespannt, am anderen Ende gelenkig gelagert (Translation gesperrt, Drehung frei), Gleichstreckenlast durch
# Druck auf die Oberseite. Gelenk am Flächenschwerpunkt der Stirnfläche (Schwerachse).
L9, b9, p9 = 200.0, 10.0, 1.0
I9, A9, q9 = b9 ** 4 / 12, b9 * b9, p9 * b9
# TS1/V2 (Entscheid „Ja, genauer“): Timoshenko mit Schubanteil, κ = 5/6, G = E/(2(1+ν)) wie T02. Bei L/h = 20 macht
# der Schubanteil +1,6 … +3,7 % der Durchbiegung aus (vorher Euler-Bernoulli: bis 74 % der Toleranz verbraucht). Die Gelenkkraft
# folgt aus w(L) = 0 mit Biege- und Schubanteil: R = 3qL/8 · (κGAL² + 4EI)/(κGAL² + 3EI) (+0,065 % gegenüber Euler-Bernoulli).
KGA9, EI9 = (5 / 6) * (E / (2 * (1 + 0.3))) * A9, E * I9
R9 = 3 * q9 * L9 / 8 * (KGA9 * L9 ** 2 + 4 * EI9) / (KGA9 * L9 ** 2 + 3 * EI9)  # Gelenkkraft (Auflagerkraft) nach oben
# Biegeanteil und Schubanteil der Absenkung (nach oben positiv gerechnet), x vom Einspannende aus
_wb9 = lambda x: (R9 * (L9 * x ** 2 / 2 - x ** 3 / 6) - q9 / 6 * (L9 ** 3 * x - (L9 ** 4 - (L9 - x) ** 4) / 4)) / EI9   # noqa: E731
_ws9 = lambda x: (-R9 * x + q9 * (L9 * x - x ** 2 / 2)) / KGA9                                                         # noqa: E731
w9 = lambda x: -(_wb9(x) - _ws9(x))                                                                                  # noqa: E731  Durchbiegung (nach unten)
M9 = lambda x: R9 * (L9 - x) - q9 * (L9 - x) ** 2 / 2                                                                # noqa: E731  Biegemoment vom Gelenk aus
CASES.append({
    "id": "H9_Balken_Gelenk",
    "title": "Balken eingespannt und am anderen Ende mit Gelenk (Drehung frei) – Gleichstreckenlast",
    "shape": Box(L9, b9, b9, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Quader 200 × 10 × 10 mm, x = 0…200; links fest, rechts Gelenk am Schwerpunkt (200, 5, 5); 1 MPa auf die Oberseite (q = 10 N/mm)",
    "resolution": 400,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0 fest"),
        bc("support", "Gelenk Punkt (Translation gesperrt, Drehung frei)", "", lambda s: sel(s, lambda x, y, z, t: abs(x - L9) < 1e-6),
           "Stirnfläche x = 200: Gelenk am Punkt (200, 5, 5)", hinge_point=[L9, b9 / 2, b9 / 2]),
        bc("force", DRUCK, p9, lambda s: sel(s, lambda x, y, z, t: abs(z - b9) < 1e-6), "Oberseite (1 MPa → q = 10 N/mm)"),
    ],
    "probes": [
        {"name": f"Durchbiegung u_z bei x = {x:g} (Schwerachse)", "field": "uz", "point": [x, b9 / 2, b9 / 2], "expected": -w9(x), "tol": 0.05,
         "formula": "Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 (Euler-Bernoulli: q x² (L − x)(3L − 2x)/(48EI))"} for x in (40.0, 84.3, 120.0, 160.0)
    ] + [
        {"name": "Gelenkkraft F_z (Auflagerkraft)", "field": "reaction_force", "support": 1, "dir": [0, 0, 1], "expected": R9, "tol": 0.05,
         "formula": "F = 3 q L / 8 · (κGAL² + 4EI)/(κGAL² + 3EI)"},
        {"name": "Einspannkraft F_z", "field": "reaction_force", "support": 0, "dir": [0, 0, 1], "expected": q9 * L9 - R9, "tol": 0.05,
         "formula": "F = q L − R"},
        {"name": "Einspannmoment M_y", "field": "reaction_moment", "support": 0, "dir": [0, 1, 0], "expected": -(q9 * L9 ** 2 / 2 - R9 * L9), "tol": 0.05,
         "formula": "M = q L²/2 − R L (≈ q L² / 8; Reaktion auf den Balken, um den Flächenschwerpunkt)"},
        {"name": "Biegemoment am Gelenk = 0 (M_y, bezogen auf das Einspannmoment q L²/8)", "field": "reaction_moment", "support": 1,
         "dir": [0, 1, 0], "expected": 0.0, "ref": q9 * L9 ** 2 / 8, "tol": 0.01, "formula": "M(L) = 0"},
    ] + [
        {"name": f"Biegespannung σxx unten bei x = {x:g}", "field": "sxx", "point": [x, b9 / 2, 0.0], "expected": M9(x) * (b9 / 2) / I9, "tol": 0.05,
         "formula": "σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2"} for x in (60.0, 120.0, 180.0)
    ],
    "reference": "Einseitig eingespannter, am anderen Ende gelenkig gelagerter Balken unter Gleichstreckenlast (Timoshenko-Balkentheorie "
                 "mit Schubanteil, κ = 5/6; bei L/h = 20 +1,6 … +3,7 % gegenüber Euler-Bernoulli); Einspanneffekte (Querdehnung) bleiben unter 3 %. Das Gelenk koppelt die Endfläche starr an den "
                 "Schwerpunkt (Translation gesperrt, Drehung frei) und überträgt kein Moment.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, statisch unbestimmte Systeme)"],
})


# RP1–RP3 Lagerart „Fernpunkt“ (RP1, Doku 59 N20): Fläche starr an einen Punkt, sechs Freiheitsgrade einzeln ----------------
FERNPUNKT = "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)"
# RP1: Kragbalken wie T02, eingespannt über einen Fernpunkt 50 mm VOR der Stirnfläche (außerhalb des Bauteils), alle sechs
# Richtungen gesperrt → wirkt wie die feste Einspannung; Reaktionsmoment um den Fernpunkt = F · (L + 50)
CASES.append({
    "id": "RP1_Kragbalken_Fernpunkt_eingespannt",
    "title": "Kragbalken eingespannt über einen Fernpunkt außerhalb des Bauteils (alle sechs Richtungen gesperrt)",
    "shape": Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "Quader 200 × 20 × 20 mm, x = 0…200; Stirnfläche x = 0 starr an den Fernpunkt (−50, 0, 0), alle sechs "
                "Richtungen gesperrt; Stirnfläche x = 200 F = (0, 0, −1000) N",
    "resolution": 200,
    "bcs": [
        bc("support", FERNPUNKT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6),
           "Stirnfläche x = 0: Fernpunkt (−50, 0, 0), alles gesperrt", hinge_point=[-50.0, 0.0, 0.0], rp_gesperrt=[True] * 6),
        bc("force", K_VEKTOR, [0.0, 0.0, -F02], lambda s: sel(s, lambda x, y, z, t: abs(x - 200) < 1e-6), "Stirnfläche x = 200, F = (0, 0, −1000) N"),
    ],
    "probes": [
        {"name": "Durchbiegung u_z am Ende", "field": "uz", "point": [200, 0, 0], "expected": -(d_eb + d_sh), "tol": 0.03,
         "formula": "w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko)"},
        {"name": "Biegespannung σxx oben bei L/2", "field": "sxx", "point": [100, 0, 10], "expected": F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = M·c/I, M = F·L/2"},
        {"name": "Biegespannung σxx unten bei L/2", "field": "sxx", "point": [100, 0, -10], "expected": -F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = −M·c/I"},
        {"name": "Lagerkraft F_z am Fernpunkt", "field": "reaction_force", "support": 0, "dir": [0, 0, 1], "expected": F02, "tol": 0.05,
         "formula": "F = 1000 N (Gleichgewicht)"},
        {"name": "Lagermoment M_y um den Fernpunkt (−50, 0, 0)", "field": "reaction_moment", "support": 0, "dir": [0, 1, 0],
         "expected": -F02 * (L02 + 50.0), "tol": 0.05, "formula": "M = −F · (L + 50 mm) (Reaktion auf den Balken, Hebelarm bis zum Fernpunkt)"},
    ],
    "reference": "Timoshenko-Balkentheorie wie T02. Alle sechs Richtungen des Fernpunkts gesperrt halten die starre Stirnfläche "
                 "vollständig fest (wie „Fest“); das Lagermoment bezieht sich auf den Fernpunkt außerhalb des Bauteils.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)",
                   "[5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)"],
})

# RP2: Balken wie H9, am rechten Ende Fernpunkt im Schwerpunkt mit NUR „Drehung um y“ frei (Gelenk um die y-Achse);
# Sollwerte wie H9 (Biegung um y; die gesperrten Drehungen um x und z bekommen bei Last in z kein Moment)
CASES.append({
    "id": "RP2_Balken_Fernpunkt_Gelenkachse",
    "title": "Balken eingespannt, am anderen Ende Fernpunkt mit nur der Drehung um y frei (Gelenk um eine Achse) – Gleichstreckenlast",
    "shape": Box(L9, b9, b9, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Quader 200 × 10 × 10 mm, x = 0…200; links fest, rechts Fernpunkt (200, 5, 5): u_x, u_y, u_z, Drehung x, z "
                "gesperrt, Drehung y frei; 1 MPa auf die Oberseite (q = 10 N/mm)",
    "resolution": 400,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0 fest"),
        bc("support", FERNPUNKT, "", lambda s: sel(s, lambda x, y, z, t: abs(x - L9) < 1e-6),
           "Stirnfläche x = 200: Fernpunkt (200, 5, 5), nur Drehung um y frei", hinge_point=[L9, b9 / 2, b9 / 2],
           rp_gesperrt=[True, True, True, True, False, True]),
        bc("force", DRUCK, p9, lambda s: sel(s, lambda x, y, z, t: abs(z - b9) < 1e-6), "Oberseite (1 MPa → q = 10 N/mm)"),
    ],
    "probes": [
        {"name": f"Durchbiegung u_z bei x = {x:g} (Schwerachse)", "field": "uz", "point": [x, b9 / 2, b9 / 2], "expected": -w9(x), "tol": 0.05,
         "formula": "Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0"} for x in (40.0, 84.3, 120.0, 160.0)
    ] + [
        {"name": "Lagerkraft F_z am Fernpunkt", "field": "reaction_force", "support": 1, "dir": [0, 0, 1], "expected": R9, "tol": 0.05,
         "formula": "F = 3 q L / 8 · (κGAL² + 4EI)/(κGAL² + 3EI)"},
        {"name": "Einspannkraft F_z", "field": "reaction_force", "support": 0, "dir": [0, 0, 1], "expected": q9 * L9 - R9, "tol": 0.05,
         "formula": "F = q L − R"},
        {"name": "Einspannmoment M_y", "field": "reaction_moment", "support": 0, "dir": [0, 1, 0], "expected": -(q9 * L9 ** 2 / 2 - R9 * L9), "tol": 0.05,
         "formula": "M = q L²/2 − R L (Reaktion auf den Balken, um den Flächenschwerpunkt)"},
        {"name": "Moment M_y am Fernpunkt = 0 (freie Drehung, bezogen auf q L²/8)", "field": "reaction_moment", "support": 1,
         "dir": [0, 1, 0], "expected": 0.0, "ref": q9 * L9 ** 2 / 8, "tol": 0.01, "formula": "M(L) = 0"},
    ] + [
        {"name": f"Biegespannung σxx unten bei x = {x:g}", "field": "sxx", "point": [x, b9 / 2, 0.0], "expected": M9(x) * (b9 / 2) / I9, "tol": 0.05,
         "formula": "σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2"} for x in (60.0, 120.0, 180.0)
    ],
    "reference": "Wie H9 (einseitig eingespannter, am anderen Ende gelenkig gelagerter Balken, Timoshenko mit Schubanteil κ = 5/6). "
                 "Der Fernpunkt mit nur „Drehung um y“ frei ist ein Gelenk um die y-Achse durch (200, 5, 5).",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, statisch unbestimmte Systeme)"],
})

# RP3: Kragbalken wie T02, am freien Ende Fernpunkt (200, 0, 0) mit NUR u_z gesperrt und Wert −1 mm (alles andere frei):
# vorgegebene Absenkung des Endes ohne Moment und ohne Längskraft → Kraft F = w0 / (L³/(3EI) + L/(κGA))
w03 = -1.0
F03 = -w03 / (d_eb / F02 + d_sh / F02)                       # Betrag der Kraft, die die Absenkung erzeugt (N)
CASES.append({
    "id": "RP3_Kragbalken_Fernpunkt_Absenkung",
    "title": "Kragbalken, am freien Ende Fernpunkt mit vorgegebener Absenkung u_z = −1 mm (übrige Richtungen frei)",
    "shape": Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "Quader 200 × 20 × 20 mm, x = 0…200; x = 0 fest; Stirnfläche x = 200 starr an den Fernpunkt (200, 0, 0): "
                "u_z = −1 mm vorgegeben, u_x, u_y und alle Drehungen frei",
    "resolution": 200,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0 fest"),
        bc("support", FERNPUNKT, "", lambda s: sel(s, lambda x, y, z, t: abs(x - 200) < 1e-6),
           "Stirnfläche x = 200: Fernpunkt (200, 0, 0), u_z = −1 mm, Rest frei", hinge_point=[200.0, 0.0, 0.0],
           rp_gesperrt=[False, False, True, False, False, False], rp_wert=[0.0, 0.0, w03, 0.0, 0.0, 0.0]),
    ],
    "probes": [
        {"name": "Absenkung u_z am Ende (vorgegeben)", "field": "uz", "point": [200, 0, 0], "expected": w03, "tol": 0.03,
         "formula": "u_z = w0 = −1 mm"},
        {"name": "Lagerkraft F_z am Fernpunkt", "field": "reaction_force", "support": 1, "dir": [0, 0, 1], "expected": -F03, "tol": 0.05,
         "formula": "F = w0 / (L³/(3EI) + L/(κ·G·A)), κ = 5/6 (Timoshenko)"},
        {"name": "Einspannkraft F_z", "field": "reaction_force", "support": 0, "dir": [0, 0, 1], "expected": F03, "tol": 0.05,
         "formula": "Gleichgewicht: −F am Fernpunkt"},
        {"name": "Moment M_y am Fernpunkt = 0 (Drehung frei, bezogen auf F·L)", "field": "reaction_moment", "support": 1,
         "dir": [0, 1, 0], "expected": 0.0, "ref": F03 * L02, "tol": 0.01, "formula": "M(L) = 0"},
        {"name": "Biegespannung σxx oben bei L/2", "field": "sxx", "point": [100, 0, 10], "expected": F03 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = M·c/I, M = F·L/2"},
        {"name": "Biegespannung σxx unten bei L/2", "field": "sxx", "point": [100, 0, -10], "expected": -F03 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = −M·c/I"},
    ],
    "reference": "Timoshenko-Kragträger mit Einzellast am Ende (wie T02), hier weggesteuert: die Absenkung w0 am Fernpunkt ist "
                 "vorgegeben, Längsverschiebung und Drehungen sind frei (kein Moment, keine Längskraft am Ende).",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)",
                   "[4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Kragträger mit Einzellast)"],
})

# RP4: wie RP1, aber Anbindung NACHGIEBIG (RBE3-artig): die Stirnfläche darf sich verformen (Querdehnung, Wölbung), nur ihre
# mittlere Bewegung folgt dem Fernpunkt. Sollwerte wie RP1/T02 (Durchbiegung Timoshenko gilt für die nicht versteifte Fläche
# sogar besser: gemessen −0,05 % statt −0,77 % starr)
CASES.append({
    "id": "RP4_Kragbalken_Fernpunkt_nachgiebig",
    "title": "Kragbalken eingespannt über einen Fernpunkt außerhalb, Anbindung nachgiebig (Fläche verformt sich)",
    "shape": Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "Quader 200 × 20 × 20 mm, x = 0…200; Stirnfläche x = 0 nachgiebig an den Fernpunkt (−50, 0, 0), alle sechs "
                "Richtungen gesperrt; Stirnfläche x = 200 F = (0, 0, −1000) N",
    "resolution": 200,
    "bcs": [
        bc("support", FERNPUNKT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6),
           "Stirnfläche x = 0: Fernpunkt (−50, 0, 0) nachgiebig, alles gesperrt", hinge_point=[-50.0, 0.0, 0.0],
           rp_gesperrt=[True] * 6, rp_kopplung="nachgiebig"),
        bc("force", K_VEKTOR, [0.0, 0.0, -F02], lambda s: sel(s, lambda x, y, z, t: abs(x - 200) < 1e-6), "Stirnfläche x = 200, F = (0, 0, −1000) N"),
    ],
    "probes": [
        {"name": "Durchbiegung u_z am Ende", "field": "uz", "point": [200, 0, 0], "expected": -(d_eb + d_sh), "tol": 0.03,
         "formula": "w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko)"},
        {"name": "Biegespannung σxx oben bei L/2", "field": "sxx", "point": [100, 0, 10], "expected": F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = M·c/I, M = F·L/2"},
        {"name": "Biegespannung σxx unten bei L/2", "field": "sxx", "point": [100, 0, -10], "expected": -F02 * (L02 / 2) * 10 / I02, "tol": 0.05,
         "formula": "σ = −M·c/I"},
        {"name": "Lagerkraft F_z am Fernpunkt", "field": "reaction_force", "support": 0, "dir": [0, 0, 1], "expected": F02, "tol": 0.05,
         "formula": "F = 1000 N (Gleichgewicht)"},
        {"name": "Lagermoment M_y um den Fernpunkt (−50, 0, 0)", "field": "reaction_moment", "support": 0, "dir": [0, 1, 0],
         "expected": -F02 * (L02 + 50.0), "tol": 0.05, "formula": "M = −F · (L + 50 mm)"},
    ],
    "reference": "Timoshenko-Balkentheorie wie T02/RP1. Nachgiebige Anbindung: die Kopplungskraft ist statisch gleichwertig wie "
                 "eine Remote-Kraft über die Fläche verteilt, die Fläche wird nicht versteift; gehalten wird das Bauteil "
                 "allein über die mittlere Bewegung der Fläche.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)",
                   "[5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)"],
})


# ----------------------------------------------------------------------------------------- Ausgabe
def write_markdown(cases):
    lines = ["# Validierungsfälle",
             "",
             "Alle Fälle: Baustahl **E = 210 000 MPa, ν = 0.3, ρ = 7.85 g/cm³** (linear-elastisch, isotrop). Einheiten mm, N, MPa.",
             "Jeder Fall liegt in `validation/cases/` als Geometrie (`.stp`) und als in der App ladbares Projekt (`.json`).",
             "Symmetrien sind als reibungsfreie Lagerung (Gleitend) modelliert – in anderen FEM-Programmen identisch nachbaubar.",
             "**Testen mit einem Klick:** `Solver_Validierung.bat` im Projektordner doppelklicken → „Alle Tests starten“.",
             "Ergebnis: `validation/REPORT.md` (aktueller Lauf mit Trend zum vorherigen) und `validation/HISTORY.md` (Protokoll aller Läufe).",
             "Konsole: `venv\\Scripts\\python.exe validation\\run_validation.py` (optional `--only FALL1 FALL2`, `--list` zeigt alle IDs).",
             "Neue Fälle: in `validation/generate_cases.py` ergänzen und `python validation/generate_cases.py FALL_ID` ausführen",
             "(ohne Argument werden alle Fälle neu erzeugt). Der Testlauf findet neue Fälle automatisch.",
             "",
             "## Was der 1-Klick-Test prüft",
             "",
             f"1. **{len(cases)} Validierungsfälle** (dieses Dokument): Projekt laden → voxelisieren → lösen → Messgrößen mit Sollwert",
             "   vergleichen. Messgrößen-Typen: Verschiebung `ux/uy/uz`, Spannung `sxx/syy/szz`, Von-Mises `svm` (am Punkt,",
             "   trilinear aus den Voxelknoten), Differenz zweier Punkte `<feld>_diff`, Schraubenkraft `bolt_force`, Kontakt:",
             "   Normalkraft `contact_force`, resultierende Reibkraft `friction_force`, max. Kontaktdruck `contact_pmax`.",
             "   Lastschritte (Doku 48): der Schlüssel `schritt` liest die Messgröße aus dem Ergebnis dieses Schritts (Standard: der",
             "   letzte), `schritt_diff` = [k1, k2] bildet Wert(k1) − Wert(k2).",
             "2. **Regressionstests** `tests/test_*.py` (Fall-ID `TEST_<Datei>`), jede Prüfung als eigene Zeile:",
             "   * `test_solver_physics.py` – Solver direkt: Schwerkraftsumme, Drehmoment (keine Resultierende, Mx = T),",
             "     Schraubenvorspannung, ungelagertes Modell (darf nicht als konvergiert gelten), Zugstab, Gleitlager, vorgegebene",
             "     Verschiebungen, Lochplatte (keine Kerbspitzen, schnelle Konvergenz).",
             "   * `test_contact.py` – Kontakt am Solver, analytisch: reibungsfrei unter Druck/Zug, Verbund, Spalt schließt sich,",
             "     Reibung Haften und Gleiten.",
             "   * `test_saveload_gui.py` – echte Oberfläche (offscreen): Baugruppe mit Kontakt, alle Ergebnisgrößen,",
             "     Speichern/Laden/Varianten/Vergleich, identisches Ergebnis nach dem Laden.",
             "",
             "| Gruppe | Fälle |",
             "|---|---|",
             "| Lastarten (T) | " + ", ".join(c["id"] for c in cases if c["id"].startswith("T")) + " |",
             "| Kombiniert (C) | " + ", ".join(c["id"] for c in cases if c["id"].startswith("C")) + " |",
             "| Kerben/komplex (K1–K2) | " + ", ".join(c["id"] for c in cases if c["id"].startswith("K") and not c.get("contacts")) + " |",
             "| Kontakt (K3–K6, W3–W4) | " + ", ".join(c["id"] for c in cases if c.get("contacts") and not c["id"].startswith("LS")) + " |",
             "| Lastschritte (LS) | " + ", ".join(c["id"] for c in cases if c["id"].startswith("LS")) + " |",
             "",
             "Ein Fall ist **bestanden**, wenn alle Messgrößen in der Toleranz liegen und der Solver konvergiert ist.",
             ""]
    for c in cases:
        lines += [f"## {c['id']} – {c['title']}", "",
                  f"**Geometrie:** {c['geometry']}  ", f"**Datei:** `cases/{c['id']}.stp`, Projekt `cases/{c['id']}.json`  ",
                  f"**Voxel-Auflösung (längste Kante):** {c['resolution']}", ""]
        if c.get("gravity"):
            lines += [f"**Schwerkraft:** {c['gravity']} m/s²", ""]
        if c.get("contacts"):
            lines += ["| Kontakt | Art | Parameter |", "|---|---|---|"]
            for k in c["contacts"]:
                par = f"Suchabstand {k.get('search', 0.5):g} mm" + (f", μ = {k['mu']:g}" if k["type"] == "frictional" else "") \
                    + (f", Berührung bis {k['close_gap']:g} mm" if "close_gap" in k else "")
                lines.append(f"| Bauteil A ↔ B | {CONTACT_DE[k['type']]} | {par} |")
            lines.append("")
        lines += ["| Randbedingung | Fläche | Wert |", "|---|---|---|"]
        for b in c["bcs"]:
            val = b["value"] if b["value"] != "" else "–"
            unit = {"Druck (MPa)": " MPa", "Drehmoment Vektor (Nm)": " Nm"}.get(b["subtype"], " mm" if b["type"] == "displacement" else (" N" if b["type"] == "force" else ""))
            if "schritt" in b:
                schr = f" – Anziehschritt {b['schritt']}"
            elif "schritte" in b:
                schr = " – Faktor je Schritt " + ", ".join(f"{k}: {v:g}" for k, v in b["schritte"].items())
            else:
                schr = ""
            lines.append(f"| {b['subtype']} | {b['note']}{schr} | {val}{unit if val != '–' else ''} |")
        lines += ["", "| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |", "|---|---|---|---|---|"]
        for pr in c["probes"]:
            unit = "mm" if pr["field"].startswith("u") else (
                "N" if pr["field"] in ("bolt_force", "contact_force", "friction_force", "reaction_force") else (
                    "Nmm" if pr["field"] == "reaction_moment" else "MPa"))
            pt = (f"{len(pr['points'])} Punkte ({'Mittel' if pr.get('stat') == 'mean' else 'größte Abweichung'})"
                  if "points" in pr else ("Lager {} in Richtung {}".format(pr.get("support", 0), pr["dir"])
                                          if pr["field"].startswith("reaction_") else
                                          (pr["point"] if "point2" not in pr else f"{pr['point']} − {pr['point2']}")))
            if pr.get("schritt_diff"):
                pt = f"Schritt {pr['schritt_diff'][0]} − Schritt {pr['schritt_diff'][1]}"
            elif pr.get("schritt"):
                pt = f"{pt}, Schritt {pr['schritt']}" if pt not in ("", None) else f"Schritt {pr['schritt']}"
            lines.append(f"| {pr['name']} | {pt} | {pr['expected']:.5g} {unit} | {pr['formula']} | ±{pr['tol'] * 100:.0f} % |")
        lines += ["", f"*Referenz:* {c['reference']}", ""]
        if c.get("literature"):
            lines += ["*Literatur:*", ""] + [f"- {l}" for l in c["literature"]] + [""]
    lines += ["---", "",
              "¹ **Normalspannung direkt an einer druckbelasteten Fläche** (σr = −p): Sie ist eine Randbedingung, die",
              "Finite Elemente nur schwach (im Mittel) erfüllen. Im Voxel-Verfahren liegt sie typischerweise 9–15 % unter p",
              "und konvergiert langsam; auch andere FE-Netze erreichen −p an der Fläche nur sehr fein. Verschiebungen,",
              "Tangential- und Vergleichsspannungen sind davon kaum betroffen. Bis v3.7.0 deshalb eigene Toleranz ±15 %, ab v3.7.1 einheitlich ±5 % (Vorgabe Nutzer).", "",
              "## Literatur", "",
              "1. D. Gross, W. Hauger, J. Schröder, W. A. Wall: *Technische Mechanik 2 – Elastostatik.* Springer Vieweg (aktuelle Auflage).",
              "2. R. C. Hibbeler: *Mechanics of Materials.* Pearson.",
              "3. K.-H. Grote, B. Bender, D. Göhlich (Hrsg.): *Dubbel – Taschenbuch für den Maschinenbau.* Springer Vieweg (Festigkeitslehre: dickwandige Behälter, Kerbwirkung).",
              "4. W. C. Young, R. G. Budynas, A. M. Sadegh: *Roark's Formulas for Stress and Strain*, 8th ed. McGraw-Hill, 2012.",
              "5. S. P. Timoshenko, J. M. Gere: *Mechanics of Materials.* Van Nostrand Reinhold.",
              "6. S. P. Timoshenko, J. N. Goodier: *Theory of Elasticity*, 3rd ed. McGraw-Hill, 1970.",
              "7. VDI 2230 Blatt 1: *Systematische Berechnung hochbeanspruchter Schraubenverbindungen – Zylindrische Einschraubenverbindungen.* Beuth, 2015.",
              "9. H. Wittel, C. Spura, D. Jannasch: *Roloff/Matek Maschinenelemente.* Springer Vieweg.",
              "10. W. D. Pilkey, D. F. Pilkey: *Peterson's Stress Concentration Factors*, 3rd ed. Wiley, 2008.",
              "11. R. B. Heywood: *Designing by Photoelasticity.* Chapman & Hall, London, 1952.",
              "12. G. Kirsch: Die Theorie der Elastizität und die Bedürfnisse der Festigkeitslehre. *Zeitschrift des VDI* 42 (1898), S. 797–807.",
              "13. P. Wriggers: *Computational Contact Mechanics*, 2nd ed. Springer, 2006.",
              "14. K. L. Johnson: *Contact Mechanics.* Cambridge University Press, 1985.",
              "",
              "Kapitel-/Tabellenangaben beziehen sich auf die genannten Auflagen und können in anderen Auflagen abweichen."]
    with open(os.path.join(ROOT, "validation", "CASES.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

# ============================================================================== Kontakt (Baugruppen)
CONTACT_DE = {"bonded": "Verbund", "no_separation": "Ohne Abheben", "frictionless": "Reibungsfrei",
              "frictional": "Reibung (Coulomb)"}


def part_at(z_lo, z_hi):
    """Bauteil, dessen Hüllquader-Mitte in z zwischen z_lo und z_hi liegt."""
    def f(parts):
        for i, p in enumerate(parts):
            b = p["mesh"].bounds
            if z_lo < 0.5 * (b[4] + b[5]) < z_hi:
                return i
        raise RuntimeError("Bauteil nicht gefunden")
    return f


# K3 Zwei Blöcke, reibungsfreier Kontakt unter Druck --------------------------------------------
F_k3 = 40000.0
A_k3 = Box(20, 20, 20, align=(Align.MIN, Align.MIN, Align.MIN))
B_k3 = Pos(0, 0, 20) * Box(20, 20, 20, align=(Align.MIN, Align.MIN, Align.MIN))
low, up = part_at(-1, 20), part_at(20, 41)
CASES.append({
    "id": "K3_Kontakt_Bloecke_Druck",
    "title": "Kontakt reibungsfrei – zwei Würfel unter Druck",
    "shape": Compound([A_k3, B_k3]),
    "geometry": "Baugruppe: Würfel A 20 × 20 × 20 mm (z = 0…20) und Würfel B darauf (z = 20…40), getrennte Bauteile",
    "resolution": 80,
    "contacts": [{"a": low, "b": up, "type": "frictionless", "search": 0.5}],
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "A: Unterseite z = 0") | {"part": low},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "A: Symmetrie x = 0") | {"part": low},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "A: Symmetrie y = 0") | {"part": low},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "B: Symmetrie x = 0") | {"part": up},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "B: Symmetrie y = 0") | {"part": up},
        bc("force", K_VEKTOR, [0.0, 0.0, -F_k3], lambda s: sel(s, lambda x, y, z, t: abs(z - 40) < 1e-6),
           "B: Oberseite z = 40, F = 40 000 N") | {"part": up},
    ],
    "probes": [
        {"name": "Kontakt-Normalkraft", "field": "contact_force", "point": [10, 10, 20], "expected": F_k3, "tol": 0.01,
         "formula": "Gleichgewicht: F"},
        {"name": "Kontaktdruck (Maximum)", "field": "contact_pmax", "point": [10, 10, 20], "expected": F_k3 / 400, "tol": 0.05,
         "formula": "p = F / A (gleichmäßig)"},
        {"name": "σzz in A", "field": "szz", "point": [10, 10, 10], "expected": -F_k3 / 400, "tol": 0.02, "formula": "σ = −F/A"},
        {"name": "σzz in B", "field": "szz", "point": [10, 10, 30], "expected": -F_k3 / 400, "tol": 0.02, "formula": "σ = −F/A"},
        {"name": "Stauchung u_z oben", "field": "uz", "point": [10, 10, 40], "expected": -F_k3 / 400 * 40 / E, "tol": 0.02,
         "formula": "Δl = σ·(l_A + l_B)/E"},
    ],
    "reference": "Exakt (einachsiger Druck, Querdehnung frei, reibungsfrei).",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 1", "[13] Wriggers: Computational Contact Mechanics, Kap. 2"],
})

# K4 Hertz – Zylinder auf Ebene (Linienkontakt, ebener Verzerrungszustand) ---------------------
R_k4, L_k4, b_k4 = 20.0, 2.0, 2.0
H_k4 = 60.0                                                  # Blocktiefe = 30·b (PK3: Halbraum-Annahme, Doku 33 „PK3“); Block 2·H × H
E_star = E / (2 * (1 - NU ** 2))                             # zwei gleiche Werkstoffe
Fp_k4 = b_k4 ** 2 * math.pi * E_star / (4 * R_k4)            # Linienlast (voller Zylinder) für Halbbreite b
p0_k4 = 2 * Fp_k4 / (math.pi * b_k4)
F_k4 = Fp_k4 / 2 * L_k4                                      # Halbmodell (Symmetrie x = 0)
block_k4 = Pos(H_k4, L_k4 / 2, -H_k4 / 2) * Box(2 * H_k4, L_k4, H_k4)
cyl_k4 = (Pos(0, L_k4 / 2, R_k4) * Rot(90, 0, 0) * Cylinder(R_k4, L_k4)) & (Pos(10, L_k4 / 2, 10) * Box(20, L_k4, 20))
blk, cyl = part_at(-H_k4 - 1, 0), part_at(0, 21)
CASES.append({
    "id": "K4_Hertz_Zylinder",
    "title": "Hertzscher Linienkontakt – Zylinder auf Ebene",
    "shape": Compound([block_k4, cyl_k4]),
    "geometry": (f"Baugruppe, Halbmodell (Symmetrie x = 0), ebener Verzerrungszustand (Dicke {L_k4:g} mm, y-Flächen gleitend): "
                 f"Block {2 * H_k4:g} × {L_k4:g} × {H_k4:g} mm (z = −{H_k4:g}…0) und Viertelzylinder R = {R_k4:g} mm (Achse in y bei z = {R_k4:g}), "
                 "der den Block in der Linie x = 0, z = 0 berührt"),
    "resolution": 900,                                       # Voxelkante 120/900 = 0,133 mm wie vorher (40/300)
    "contacts": [{"a": blk, "b": cyl, "type": "frictionless", "search": 0.5, "close_gap": 0.001}],
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z + H_k4) < 1e-6), f"Block: Unterseite z = −{H_k4:g}") | {"part": blk},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6), "Block: Symmetrie x = 0") | {"part": blk},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 or abs(y - L_k4) < 1e-6),
           "Block: y = 0 und y = 2 (ebener Verzerrungszustand)") | {"part": blk},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Zylinder: Symmetrie x = 0") | {"part": cyl},
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: (abs(y) < 1e-6 or abs(y - L_k4) < 1e-6) and t == "PLANE"),
           "Zylinder: y = 0 und y = 2") | {"part": cyl},
        bc("force", K_VEKTOR, [0.0, 0.0, -round(F_k4, 3)], lambda s: sel(s, lambda x, y, z, t: abs(z - R_k4) < 1e-6 and t == "PLANE"),
           f"Zylinder: Schnittfläche z = {R_k4:g} (Last F' / 2 · L)") | {"part": cyl},
    ],
    "probes": [
        {"name": "Kontakt-Normalkraft", "field": "contact_force", "point": [0, 1, 0], "expected": F_k4, "tol": 0.01,
         "formula": "Gleichgewicht"},
        {"name": "Hertz-Pressung p₀ (Maximum)", "field": "contact_pmax", "point": [0, 1, 0], "expected": p0_k4, "tol": 0.05,
         "formula": "p₀ = 2F'/(π b), b = √(4F'R/(π E*)), E* = E/(2(1−ν²))"},
        {"name": "σzz unter der Mitte, Tiefe b", "field": "szz", "point": [0, 1, -b_k4], "expected": -p0_k4 / math.sqrt(2), "tol": 0.05,
         "formula": "σz = −p₀ / √(1 + z²/b²)"},
        {"name": "σzz unter der Mitte, Tiefe 2b", "field": "szz", "point": [0, 1, -2 * b_k4], "expected": -p0_k4 / math.sqrt(5), "tol": 0.05,
         "formula": "σz = −p₀ / √(1 + z²/b²)"},
        {"name": "Von-Mises-Maximum unter der Oberfläche (Tiefe 0,70·b)", "field": "svm", "point": [0, 1, -0.704 * b_k4],
         "expected": 0.5575 * p0_k4, "tol": 0.05,
         "formula": "σv,max = 0,557·p₀ bei z = 0,704·b (ν = 0,3, ebener Verzerrungszustand; σx, σz nach McEwen, σy = ν(σx+σz))"},
        {"name": "Von-Mises an der Oberfläche (Kontaktmitte)", "field": "svm", "point": [0, 1, -0.05],
         "expected": 0.40 * p0_k4, "tol": 0.05,
         "formula": "σx = σz = −p₀, σy = −2ν·p₀ → σv = (1−2ν)·p₀ = 0,40·p₀ (kleiner als das Maximum darunter)"},
    ],
    "reference": (f"Hertz (Linienkontakt, gleiche Werkstoffe): b = {b_k4:g} mm, p₀ = {p0_k4:.0f} MPa bei F' = {Fp_k4:.0f} N/mm. "
                  "Halbraum-Annahme: Block 30·b tief (120 × 60 mm), Zylinderradius 10·b. Halbmodell + ebener Verzerrungszustand "
                  "über reibungsfreie Lager. **Von-Mises ist im Kontakt NICHT am größten**: an der Kontaktmitte "
                  "herrscht fast allseitiger Druck (σx = σz = −p₀, σy = −0,6 p₀ → σv = 0,40 p₀); das Maximum 0,56 p₀ liegt "
                  "in 0,70·b Tiefe in beiden Körpern (Ursache der Grübchenbildung). Blocktiefe: bis v5.1.0 war der Block "
                  "nur 10·b tief (40 × 20 mm) und das Maximum lag ~10 % zu hoch – Ursache ist der endliche Block, nicht das "
                  "Netz (Doku 33 Paket G2 und PK3: Block 80 × 40 / 120 × 60 mm +5,2 / +3,6 % im Voxelmodell, Präzise +5,7 / +4,7 %); "
                  "seit PK3 (Entscheid) 120 × 60 mm bei gleicher Voxelkante, Sollwert und Toleranz unverändert. "
                  "Toleranz ab v3.7.1 einheitlich ±5 % (Vorgabe Nutzer; bis v3.7.0 ±15 %)."),
    "literature": ["[14] K. L. Johnson: Contact Mechanics, Cambridge University Press 1985, Kap. 4 (Zylinderkontakt)",
                   "[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 13 (Hertz)",
                   "[4] Roark's Formulas for Stress and Strain, Kap. 14 (Bearing and Contact Stress)"],
})

# K5 / K6 Reibung – Würfel auf Würfel -------------------------------------------------------------
F_k5 = 10000.0
A_k5 = Box(10, 10, 10, align=(Align.MIN, Align.MIN, Align.MIN))
B_k5 = Pos(0, 0, 10) * Box(10, 10, 10, align=(Align.MIN, Align.MIN, Align.MIN))
lo5, up5 = part_at(-1, 10), part_at(10, 21)
_fric_common = [
    bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "A: Unterseite z = 0 (fest)") | {"part": lo5},
    bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6), "B: y = 0 (gleitend)") | {"part": up5},
    bc("force", K_VEKTOR, [0.0, 0.0, -F_k5], lambda s: sel(s, lambda x, y, z, t: abs(z - 20) < 1e-6),
       "B: Oberseite z = 20, Normalkraft 10 000 N") | {"part": up5},
]
CASES.append({
    "id": "K5_Reibung_Gleiten",
    "title": "Kontakt mit Reibung – Gleiten (Coulomb)",
    "shape": Compound([A_k5, B_k5]),
    "geometry": "Baugruppe: Würfel A 10 × 10 × 10 mm (z = 0…10), Würfel B darauf (z = 10…20)",
    "resolution": 40,
    "contacts": [{"a": lo5, "b": up5, "type": "frictional", "mu": 0.2, "search": 0.5}],
    "bcs": _fric_common + [
        bc("displacement", U_NORMAL, -0.05, lambda s: sel(s, lambda x, y, z, t: abs(x - 10) < 1e-6),
           "B: Seitenfläche x = 10, 0,05 mm nach außen (B gleitet)") | {"part": up5}],
    "probes": [
        {"name": "Kontakt-Normalkraft", "field": "contact_force", "point": [5, 5, 10], "expected": F_k5, "tol": 0.01,
         "formula": "Gleichgewicht"},
        {"name": "Reibkraft beim Gleiten", "field": "friction_force", "point": [5, 5, 10], "expected": 0.2 * F_k5, "tol": 0.02,
         "formula": "F_R = μ·F_N, μ = 0,2"},
    ],
    "reference": "Coulomb-Reibung, ganze Fläche gleitet.",
    "literature": ["[1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)", "[13] Wriggers: Computational Contact Mechanics, Kap. 5"],
})
CASES.append({
    "id": "K6_Reibung_Haften",
    "title": "Kontakt mit Reibung – Haften (Querkraft unter der Haftgrenze)",
    "shape": Compound([A_k5, B_k5]),
    "geometry": "Baugruppe: Würfel A 10 × 10 × 10 mm (z = 0…10), Würfel B darauf (z = 10…20)",
    "resolution": 40,
    "contacts": [{"a": lo5, "b": up5, "type": "frictional", "mu": 0.6, "search": 0.5}],
    "bcs": _fric_common + [
        bc("force", K_VEKTOR, [2000.0, 0.0, 0.0], lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6),
           "B: Seitenfläche x = 0, Querkraft 2 000 N") | {"part": up5}],
    "probes": [
        {"name": "Kontakt-Normalkraft", "field": "contact_force", "point": [5, 5, 10], "expected": F_k5, "tol": 0.01,
         "formula": "Gleichgewicht"},
        {"name": "Reibkraft (Haften)", "field": "friction_force", "point": [5, 5, 10], "expected": 2000.0, "tol": 0.03,
         "formula": "Gleichgewicht: F_R = Querkraft < μ·F_N = 6 000 N"},
    ],
    "reference": ("Gleichgewicht; Haftgrenze μ·F_N = 6 000 N wird nicht erreicht. Am Rand gleitet ein Teil der Fläche "
                  "(Schubspannungsspitze, Teilgleiten nach Cattaneo/Mindlin)."),
    "literature": ["[14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten)"],
})


# =============================================================================================================
# Härtere Fälle (ab v3.5.0, dokumentation/31_ausbauplan_genauigkeit.md, Maßnahme 1.1): gedrehte Geometrie (keine
# Fläche auf Gitterebenen), kleiner Kerbradius, feste Lagerung auf gedrehter gekrümmter Fläche, dünne Wand.
# Gemessen wird überwiegend STATISTISCH (Maßnahme 1.2): Mittelwert und größte Abweichung über viele Oberflächenpunkte
# ("points" + "stat"); die Vergleichsspannung ist drehinvariant. Die Toleranzen sind VOR dem ersten Lauf festgelegt
# und werden nicht nachträglich angepasst – Fehlschläge zeigen die Grenzen des Programms.
# =============================================================================================================
import numpy as _np


def _rotated(loc, p):
    """Punkt p (lokale Koordinaten) mit der build123d-Lage loc in globale Koordinaten."""
    v = (loc * Pos(*p)).position
    return [round(v.X, 6), round(v.Y, 6), round(v.Z, 6)]


def _local(loc, c):
    """Globaler Punkt (Vector) in lokale Koordinaten der Lage loc."""
    v = (loc.inverse() * Pos(c.X, c.Y, c.Z)).position
    return v.X, v.Y, v.Z


def _sel_local(loc, pred):
    """Flächen nach Prädikat in LOKALEN Koordinaten (x, y, z, Typ)."""
    def f(shape):
        out = []
        for fc in shape.faces():
            x, y, z = _local(loc, fc.center())
            if pred(x, y, z, str(fc.geom_type).split(".")[-1]):
                out.append(fc)
        if not out:
            raise RuntimeError("Keine Fläche gefunden")
        return out
    return f


def _vm(s1, s2, s3):
    return math.sqrt(0.5 * ((s1 - s2) ** 2 + (s2 - s3) ** 2 + (s3 - s1) ** 2))


def _stat_probes(name, pts, expected, formula, tol_mean, tol_max):
    """Zwei Messgrößen über viele Punkte: Mittelwert der Abweichung und größte Abweichung (Vergleichsspannung)."""
    return [
        {"name": f"{name}: Mittel über {len(pts)} Punkte", "field": "svm", "points": pts, "stat": "mean",
         "expected": expected, "tol": tol_mean, "formula": formula},
        {"name": f"{name}: größte Abweichung", "field": "svm", "points": pts, "stat": "maxabs",
         "expected": expected, "tol": tol_max, "formula": formula},
    ]


# H1 Dickwandiges Rohr, schräg im Raum, einseitig eingespannt ---------------------------------------------
ROT_H1 = Rot(17, 23, 0)
L_H1 = 160.0
tube_h1 = ROT_H1 * (Cylinder(ro, L_H1, align=(Align.CENTER, Align.CENTER, Align.MIN))
                    - Cylinder(ri, L_H1, align=(Align.CENTER, Align.CENTER, Align.MIN)))
st_i_h1 = p03 * (ro ** 2 + ri ** 2) / (ro ** 2 - ri ** 2)
st_o_h1 = 2 * p03 * ri ** 2 / (ro ** 2 - ri ** 2)
vm_h1_i = _vm(st_i_h1, -p03, 0.0)
vm_h1_o = st_o_h1
ang_h1 = _np.radians(_np.arange(0, 360, 5.0))
pts_h1_i = [_rotated(ROT_H1, (ri * math.cos(a), ri * math.sin(a), L_H1 / 2)) for a in ang_h1]
pts_h1_o = [_rotated(ROT_H1, (ro * math.cos(a), ro * math.sin(a), L_H1 / 2)) for a in ang_h1]
CASES.append({
    "id": "H1_Rohr_schraeg_Innendruck",
    "title": "Härtefall: dickwandiges Rohr schräg im Raum (keine Fläche auf Gitterebenen), Innendruck",
    "shape": tube_h1,
    "geometry": "Rohr r_i = 20, r_a = 40 mm, Länge 160 mm, Achse um (17°, 23°, 0°) gedreht",
    "resolution": 160,
    "bcs": [
        bc("support", FEST, "", _sel_local(ROT_H1, lambda x, y, z, t: abs(z) < 1e-4 and t == "PLANE"), "Stirnfläche lokal z = 0 fest"),
        bc("force", DRUCK, p03, _sel_local(ROT_H1, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30), "Innenfläche (100 MPa)"),
    ],
    "probes": _stat_probes("Von-Mises innen (Rohrmitte, Umfang)", pts_h1_i, vm_h1_i,
                           "Lamé, offenes Rohr: √(σθ² + σr² − σθσr), σθ = p(r_a²+r_i²)/(r_a²−r_i²), σr = −p", 0.05, 0.05)
    + _stat_probes("Von-Mises außen (Rohrmitte, Umfang)", pts_h1_o, vm_h1_o,
                   "Lamé, offenes Rohr: σθ(r_a) = 2p·r_i²/(r_a²−r_i²)", 0.05, 0.05),
    "reference": "Lamé-Gleichungen, offenes Rohr (σz = 0) – in Rohrmitte, zwei Durchmesser von der Einspannung.",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4"],
})

# H2 Hohlkugel-Achtel, schräg im Raum (Symmetrieebenen schräg) ---------------------------------------------
ROT_H2 = Rot(11, 29, 7)
sph_h2 = ROT_H2 * ((Sphere(ro) - Sphere(ri)) & oct_box)
_rng = _np.random.default_rng(2)
_d = _np.abs(_rng.normal(size=(400, 3)))
_d /= _np.linalg.norm(_d, axis=1)[:, None]
_d = _d[_np.all(_d > 0.2, axis=1)][:120]                 # Abstand zu den Symmetrieebenen
vm_h2_i = s_t_k2 + p03
vm_h2_o = p03 * ri ** 3 * 1.5 / (ro ** 3 - ri ** 3)
CASES.append({
    "id": "H2_Hohlkugel_schraeg_Innendruck",
    "title": "Härtefall: Hohlkugel-Achtel schräg im Raum (Symmetrieebenen schräg zum Gitter), Innendruck",
    "shape": sph_h2,
    "geometry": "Achtel einer Hohlkugel r_i = 20, r_a = 40 mm, um (11°, 29°, 7°) gedreht",
    "resolution": 160,
    "bcs": [
        bc("support", GLEIT, "", _sel_local(ROT_H2, lambda x, y, z, t: abs(x) < 1e-4 and t == "PLANE"), "Schnittfläche lokal x = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H2, lambda x, y, z, t: abs(y) < 1e-4 and t == "PLANE"), "Schnittfläche lokal y = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H2, lambda x, y, z, t: abs(z) < 1e-4 and t == "PLANE"), "Schnittfläche lokal z = 0"),
        bc("force", DRUCK, p03, _sel_local(ROT_H2, lambda x, y, z, t: t == "SPHERE" and math.sqrt(x * x + y * y + z * z) < 30), "Innenfläche (100 MPa)"),
    ],
    "probes": _stat_probes("Von-Mises innen (Kugelfläche)", [_rotated(ROT_H2, tuple(ri * d)) for d in _d], vm_h2_i,
                           "Lamé Kugel: σt = p(r_a³+2r_i³)/(2(r_a³−r_i³)), σr = −p, σv = σt − σr", 0.05, 0.05)
    + _stat_probes("Von-Mises außen (Kugelfläche)", [_rotated(ROT_H2, tuple(ro * d)) for d in _d], vm_h2_o,
                   "Lamé Kugel: σv(r_a) = 1,5·p·r_i³/(r_a³−r_i³)", 0.05, 0.05),
    "reference": "Lamé, dickwandige Kugel unter Innendruck; Punkte mit Abstand zu den Symmetrieebenen.",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4"],
})

# H3 Lochplatte mit kleinem Loch (Kerbradius 4 Voxel) -------------------------------------------------------
r_h3 = 0.5
plate_h3 = Box(50, 50, 1, align=(Align.MIN, Align.MIN, Align.MIN)) - Cylinder(r_h3, 3)
dW_h3 = 2 * r_h3 / 100.0
kt_h3 = 2 + (1 - dW_h3) ** 3
# TS1/V3 (Entscheid „Ja, genauer“): Der Heywood-Wert ist ein 2D-Wert (ebener Spannungszustand). In Plattenmitte einer
# Platte mit t/r = 2 liegt die 3D-Kerbspannung höher. Faktor 1,03 aus der Tet10-Konvergenzreihe (CalculiX, tests/messung_ts1_h3.py,
# fünf Netze 126 000 … 997 000 FHG: +2,5 … +3,2 % gegen den 2D-Wert, Mittel +2,9 %; Literatur: 3D-Kt in Plattenmitte 3–4 % über 2D).
F3D_H3 = 1.03
CASES.append({
    "id": "H3_Lochplatte_kleines_Loch",
    "title": "Härtefall: Lochplatte mit kleinem Loch (Kerbradius nur 4 Voxel)",
    "shape": plate_h3,
    "geometry": "Viertel der Platte 100 × 100 × 1 mm mit Bohrung Ø 1 mm (Mitte im Ursprung)",
    "resolution": 400,
    "bcs": [
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE"), "Schnittfläche x = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE"), "Schnittfläche y = 0 (Symmetrie)"),
        bc("support", GLEIT, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Unterseite z = 0"),
        bc("force", K_NORMAL, -500.0, lambda s: sel(s, lambda x, y, z, t: abs(x - 50) < 1e-6), "Stirnfläche x = 50: −500 N (σ0 = 10 MPa Zug)"),
    ],
    "probes": [
        {"name": "Kerbspannung σxx am Lochscheitel", "field": "sxx", "point": [0, r_h3, 0.5], "expected": F3D_H3 * kt_h3 * 10.0 / (1 - dW_h3),
         "tol": 0.05, "formula": "Heywood 2D: Kt,net = 2 + (1 − d/W)³, σmax = Kt,net·σ0/(1 − d/W), × 1,03 (3D in Plattenmitte, t/r = 2)"},
    ],
    "reference": "Heywood bzw. Peterson, d/W = 0,01 → Kt ≈ 3,0. Kerbradius 0,5 mm bei Voxelkante 0,125 mm (4 Voxel).",
    "literature": ["Peterson's Stress Concentration Factors, Chart 4.1"],
})

# H4 Rohr außen eingespannt (wie T09), schräg im Raum --------------------------------------------------------
ROT_H4 = Rot(13, 0, 31)
tube_h4 = ROT_H4 * tube_q09
sz_h4 = lambda r: NU * (s_r09(r) + s_t09(r))            # noqa: E731  ebener Verzerrungszustand
vm_h4_i = _vm(s_r09(ri), s_t09(ri), sz_h4(ri))
vm_h4_o = _vm(s_r09(ro), s_t09(ro), sz_h4(ro))
ang_h4 = _np.radians(_np.arange(10, 81, 2.0))
CASES.append({
    "id": "H4_Rohr_Aussen_Eingespannt_schraeg",
    "title": "Härtefall: Rohr-Viertel, Außenfläche fest eingespannt, schräg im Raum (Spannung an der Lagerung)",
    "shape": tube_h4,
    "geometry": "wie T09 (r_i = 20, r_a = 40, Länge 10), um (13°, 0°, 31°) gedreht",
    "resolution": 120,
    "bcs": [
        bc("support", GLEIT, "", _sel_local(ROT_H4, lambda x, y, z, t: abs(x) < 1e-4 and t == "PLANE"), "Schnittfläche lokal x = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H4, lambda x, y, z, t: abs(y) < 1e-4 and t == "PLANE"), "Schnittfläche lokal y = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H4, lambda x, y, z, t: abs(z) < 1e-4), "Stirnfläche lokal z = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H4, lambda x, y, z, t: abs(z - L09) < 1e-4), "Stirnfläche lokal z = 10"),
        bc("support", FEST, "", _sel_local(ROT_H4, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) > 30), "Außenfläche fest"),
        bc("force", DRUCK, p03, _sel_local(ROT_H4, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30), "Innenfläche (100 MPa)"),
    ],
    "probes": _stat_probes("Von-Mises innen (Umfang 10°–80°)", [_rotated(ROT_H4, (ri * math.cos(a), ri * math.sin(a), L09 / 2)) for a in ang_h4],
                           vm_h4_i, "Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ)", 0.05, 0.05)
    + _stat_probes("Von-Mises an der Einspannung (Umfang 10°–80°)", [_rotated(ROT_H4, (ro * math.cos(a), ro * math.sin(a), L09 / 2)) for a in ang_h4],
                   vm_h4_o, "Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ)", 0.05, 0.05),
    "reference": "Wie T09; prüft die Spannung direkt an einer festen Lagerung auf einer schrägen, gekrümmten Fläche.",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4"],
})

# H5 Dünnwandiges Rohr (3 Voxel über die Wand), Innendruck --------------------------------------------------
ri5, ro5, L5, p5 = 50.0, 52.0, 200.0, 10.0
tube_h5 = (Cylinder(ro5, L5, align=(Align.CENTER, Align.CENTER, Align.MIN))
           - Cylinder(ri5, L5, align=(Align.CENTER, Align.CENTER, Align.MIN)))
st5_i = p5 * (ro5 ** 2 + ri5 ** 2) / (ro5 ** 2 - ri5 ** 2)
st5_o = 2 * p5 * ri5 ** 2 / (ro5 ** 2 - ri5 ** 2)
ang5 = _np.radians(_np.arange(0, 360, 5.0))
CASES.append({
    "id": "H5_Duennwandrohr_Innendruck",
    "title": "Härtefall: dünnwandiges Rohr (Wand 2 mm = 3 Voxel), Innendruck",
    "shape": tube_h5,
    "geometry": "Rohr r_i = 50, r_a = 52 mm, Länge 200 mm (z = 0…200), einseitig eingespannt",
    "resolution": 300,
    "bcs": [
        bc("support", FEST, "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6 and t == "PLANE"), "Stirnfläche z = 0 fest"),
        bc("force", DRUCK, p5, lambda s: sel(s, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 51), "Innenfläche (10 MPa)"),
    ],
    "probes": _stat_probes("Von-Mises innen (Rohrmitte, Umfang)", [[ri5 * math.cos(a), ri5 * math.sin(a), L5 / 2] for a in ang5],
                           _vm(st5_i, -p5, 0.0), "Lamé, offenes Rohr", 0.05, 0.05)
    + _stat_probes("Von-Mises außen (Rohrmitte, Umfang)", [[ro5 * math.cos(a), ro5 * math.sin(a), L5 / 2] for a in ang5],
                   st5_o, "Lamé, offenes Rohr", 0.05, 0.05),
    "reference": "Lamé (dickwandige Formel, gilt auch für dünne Wand), offenes Rohr; Wand 2 mm bei Voxelkante 0,67 mm.",
    "literature": ["[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4", "[3] Dubbel, Festigkeitslehre (Kesselformel)"],
})


# H6 Kragbalken schräg im Raum (gerade, nicht gitterparallele Einspannung; v4.1.x) -------------------------------
ROT_H6 = Rot(17, 23, 11)
F_h6 = _rotated(ROT_H6, (0.0, 0.0, -F02))
sig_h6 = lambda x: F02 * (L02 - x) * (b02 / 2) / I02    # noqa: E731  Randfaser, M = F·(L − x)
ys_h6 = [-8.0, -6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0, 8.0]
CASES.append({
    "id": "H6_Kragbalken_schraeg",
    "title": "Härtefall: Kragbalken schräg im Raum (ebene Einspannung nicht parallel zum Gitter)",
    "shape": ROT_H6 * Pos(100, 0, 0) * Box(L02, b02, b02),
    "geometry": "wie T02 (200 × 20 × 20 mm), um (17°, 23°, 11°) gedreht",
    "resolution": 200,
    "bcs": [
        bc("support", FEST, "", _sel_local(ROT_H6, lambda x, y, z, t: abs(x) < 1e-4), "Stirnfläche lokal x = 0"),
        bc("force", K_VEKTOR, F_h6, _sel_local(ROT_H6, lambda x, y, z, t: abs(x - L02) < 1e-4), "Stirnfläche lokal x = 200, F = 1000 N lokal −z"),
    ],
    "probes": _stat_probes("Von-Mises Oberseite bei x = 0,1 L (eine Balkenhöhe vor der Einspannung)",
                           [_rotated(ROT_H6, (0.1 * L02, y, b02 / 2)) for y in ys_h6], sig_h6(0.1 * L02),
                           "σ = M·c/I, M = F·(L − x); an der Oberfläche τ = 0", 0.05, 0.05)
    + _stat_probes("Von-Mises Oberseite bei L/2", [_rotated(ROT_H6, (L02 / 2, y, b02 / 2)) for y in ys_h6], sig_h6(L02 / 2),
                   "σ = M·c/I", 0.05, 0.05),
    "reference": "Balkentheorie wie T02; prüft das Hybrid-Lager an einer ebenen, schrägen Einspannung. Direkt an der Einspannkante singulär (nicht gemessen).",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung)"],
})

# H7 Block auf elastischer Bettung (Lagerart „Elastisch gebettet“, ab v4.1.4) ----------------------------------------
c_h7, p_h7, t_h7 = 100.0, 10.0, 20.0
CASES.append({
    "id": "H7_Block_Bettung",
    "title": "Block auf elastischer Bettung – Druck oben (Lagerart „Elastisch gebettet“)",
    "shape": Box(40, 40, t_h7, align=(Align.CENTER, Align.CENTER, Align.MIN)),
    "geometry": "Quader 40 × 40 × 20 mm, z = 0…20, Unterseite gebettet c = 100 N/mm³",
    "resolution": 80,
    "bcs": [
        bc("support", "Elastisch gebettet (Bettung N/mm³)", "", lambda s: sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Unterseite z = 0, c = 100 N/mm³", bedding=c_h7),
        bc("force", DRUCK, p_h7, lambda s: sel(s, lambda x, y, z, t: abs(z - t_h7) < 1e-6), "Oberseite (10 MPa)"),
    ],
    "probes": [
        {"name": "Setzung + Stauchung u_z oben (Mitte)", "field": "uz", "point": [0, 0, t_h7], "expected": -(p_h7 / c_h7 + p_h7 * t_h7 / E), "tol": 0.03,
         "formula": "u = p/c + p·t/E (Winkler-Bettung + einachsige Stauchung)"},
        {"name": "σzz in der Mitte", "field": "szz", "point": [0, 0, t_h7 / 2], "expected": -p_h7, "tol": 0.03, "formula": "σ = −p"},
    ],
    "reference": "Winkler-Bettung: Pressung = c·u; seitliche Federkräfte aus der Querdehnung < 0,5 % von p.",
    "literature": ["[4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Balken auf elastischer Bettung)"],
})

# H8 Würfel schräg auf drei Gleitflächen (schräges Gleitlager, Hybrid; v4.1.x) --------------------------------------
a_h8, p_h8 = 20.0, 10.0
uv_h8 = [2.5, 6.0, 10.0, 14.0, 17.5]
pts_h8 = [_rotated(ROT_H6, (x, y, 0.0)) for x in uv_h8[1:4] for y in uv_h8[1:4]]
CASES.append({
    "id": "H8_Wuerfel_Gleitlager_schraeg",
    "title": "Härtefall: Würfel schräg im Raum auf drei Gleitflächen (schräges Gleitlager)",
    "shape": ROT_H6 * Box(a_h8, a_h8, a_h8, align=(Align.MIN, Align.MIN, Align.MIN)),
    "geometry": "Würfel 20 mm, lokal 0…20, um (17°, 23°, 11°) gedreht",
    "resolution": 60,
    "bcs": [
        bc("support", GLEIT, "", _sel_local(ROT_H6, lambda x, y, z, t: abs(z) < 1e-4), "Unterseite lokal z = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H6, lambda x, y, z, t: abs(x) < 1e-4), "Seite lokal x = 0"),
        bc("support", GLEIT, "", _sel_local(ROT_H6, lambda x, y, z, t: abs(y) < 1e-4), "Seite lokal y = 0"),
        bc("force", DRUCK, p_h8, _sel_local(ROT_H6, lambda x, y, z, t: abs(z - a_h8) < 1e-4), "Oberseite lokal z = 20 (10 MPa)"),
    ],
    "probes": _stat_probes("Von-Mises auf der schrägen Gleitfläche (Unterseite)", pts_h8, p_h8,
                           "einachsiger Druck: σ_vM = p", 0.05, 0.05)
    + _stat_probes("Von-Mises im Inneren (Mitte)", [_rotated(ROT_H6, (10.0, 10.0, z)) for z in (5.0, 10.0, 15.0)], p_h8,
                   "σ_vM = p", 0.05, 0.05),
    "reference": "Einachsiger Druck: drei reibungsfreie Gleitflächen lassen die Querdehnung frei, Spannung überall σ = −p in lokal z.",
    "literature": ["[1] Gross et al.: Technische Mechanik 2, Kap. 1 (Zug und Druck)"],
})

# H6A / H8A: wie H6 / H8, aber mit automatisch ausgerichtetem Gitter (Projektschlüssel grid_frame, Doku 20, P3E-3) --
# Geometrie, Lagerung, Lasten, Messpunkte (Modellsystem) und Sollwerte/Toleranzen unverändert; die Messpunkte werden in
# run_validation ins Modellsystem-Ergebnis des Rahmens umgerechnet. Zusätzlich je Fall eine Komponenten-Messgröße
# ("sproj": n·σ·n im Modellsystem, n = gedrehte Richtung) – die Von-Mises-Größen sind gegenüber R invariant.
def _dir_modell(loc, d):
    """Richtung d (lokal) in globale Koordinaten (Drehung ohne Verschiebung)."""
    o, v = _rotated(loc, (0.0, 0.0, 0.0)), _rotated(loc, d)
    return [round(v[i] - o[i], 9) for i in range(3)]


_h6, _h8 = [c for c in CASES if c["id"] == "H6_Kragbalken_schraeg"][0], [c for c in CASES if c["id"] == "H8_Wuerfel_Gleitlager_schraeg"][0]
_n_h6 = _dir_modell(ROT_H6, (1.0, 0.0, 0.0))        # gedrehte Balkenachse
_n_h8 = _dir_modell(ROT_H6, (0.0, 0.0, 1.0))        # gedrehte Druckrichtung
_pts_h6a = [_rotated(ROT_H6, (0.1 * L02, y, b02 / 2)) for y in ys_h6]
_pts_h6b = [_rotated(ROT_H6, (L02 / 2, y, b02 / 2)) for y in ys_h6]


def _sproj(name, pts, n, expected, formula, tol_mean, tol_max):
    return [{"name": f"{name}: Mittel über {len(pts)} Punkte", "field": "sproj", "dir": n, "points": pts, "stat": "mean",
             "expected": expected, "tol": tol_mean, "formula": formula},
            {"name": f"{name}: größte Abweichung", "field": "sproj", "dir": n, "points": pts, "stat": "maxabs",
             "expected": expected, "tol": tol_max, "formula": formula}]


CASES.append({
    **{k: v for k, v in _h6.items() if k not in ("id", "title", "probes", "reference")},
    "id": "H6A_Kragbalken_schraeg_ausgerichtet",
    "title": "Härtefall: Kragbalken schräg im Raum, Gitter automatisch ausgerichtet (wie H6)",
    "grid_frame": "auto",
    "probes": list(_h6["probes"])
    + _sproj("Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei x = 0,1 L", _pts_h6a, _n_h6, sig_h6(0.1 * L02),
             "σ = M·c/I, M = F·(L − x); Tensor-Projektion n·σ·n mit n = R_H6·e_x", 0.05, 0.05)
    + _sproj("Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei L/2", _pts_h6b, _n_h6, sig_h6(L02 / 2),
             "σ = M·c/I; Tensor-Projektion n·σ·n", 0.05, 0.05),
    "reference": "Wie H6 (Balkentheorie wie T02), aber das Gitter wird beim Import ans Bauteil ausgerichtet (grid_frame \"auto\"): "
                 "die Einspannung liegt gitterparallel, Ein- und Ausgaben bleiben im CAD-System. Die Komponenten-Messgröße prüft "
                 "die Rückdrehung des Spannungstensors ins Modellsystem.",
})
CASES.append({
    **{k: v for k, v in _h8.items() if k not in ("id", "title", "probes", "reference")},
    "id": "H8A_Wuerfel_Gleitlager_schraeg_ausgerichtet",
    "title": "Härtefall: Würfel schräg im Raum auf drei Gleitflächen, Gitter automatisch ausgerichtet (wie H8)",
    "grid_frame": "auto",
    "probes": list(_h8["probes"])
    + _sproj("Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Unterseite", pts_h8, _n_h8, -p_h8,
             "einachsiger Druck: n·σ·n = −p mit n = R_H6·e_z", 0.05, 0.05)
    + _sproj("Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Inneres",
             [_rotated(ROT_H6, (10.0, 10.0, z)) for z in (5.0, 10.0, 15.0)], _n_h8, -p_h8,
             "n·σ·n = −p", 0.05, 0.05),
    "reference": "Wie H8 (einachsiger Druck, drei Gleitflächen), aber mit automatisch ausgerichtetem Gitter (grid_frame \"auto\"): "
                 "die Würfelflächen liegen gitterparallel. Die Komponenten-Messgröße prüft σ entlang der gedrehten Druckrichtung "
                 "im Modellsystem.",
})


# ============================================================================== Wärmedehnung (Doku 47, Paket W2)
# Stahl E 210 000, ν 0,3, α 12·10⁻⁶ 1/K, ΔT = 100 K → ε0 = α·ΔT = 1,2·10⁻³, E·α·ΔT = 252 MPa. Die Sollwerte sind
# Handrechnungen (Randbedingungen siehe Fallbeschreibung); Temperatur ohne Flächen: "temperatur": [(Bauteil, ΔT)].
ALPHA_W, DT_W = 12e-6, 100.0
E0_W = ALPHA_W * DT_W
S_W = E * E0_W                                         # 252 MPa
MAT_W = {**MAT, "alpha": ALPHA_W}
MIN3_W = (Align.MIN, Align.MIN, Align.MIN)
LIT_W = ["[5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)",
         "[6] Timoshenko, Goodier: Theory of Elasticity, Kap. 14 (Thermal Stress; Lamé-Lösung des dickwandigen Rohrs)"]

# W1 Freier Würfel: Dehnung ohne Spannung ----------------------------------------------------
CASES.append({
    "id": "W1_Waermedehnung_Wuerfel_frei",
    "title": "Wärmedehnung – freier Würfel (ΔT 100 K): Dehnung ohne Spannung",
    "shape": Box(20, 20, 20, align=MIN3_W),
    "geometry": "Würfel 20 × 20 × 20 mm, drei Gleitflächen an x = 0, y = 0, z = 0 (statisch bestimmt), ΔT = 100 K im ganzen Bauteil",
    "resolution": 40,
    "material": MAT_W,
    "temperatur": [(None, DT_W)],
    "bcs": [
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x) < 1e-6), "Fläche x = 0"),
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(y) < 1e-6), "Fläche y = 0"),
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z) < 1e-6), "Fläche z = 0"),
    ],
    "probes": [
        {"name": "u_x an der freien Fläche x = 20", "field": "ux", "point": [20, 10, 10], "expected": E0_W * 20.0, "tol": 0.01,
         "formula": "u = α·ΔT·x = 1,2·10⁻³ · 20 mm"},
        {"name": "u_z an der freien Fläche z = 20", "field": "uz", "point": [10, 10, 20], "expected": E0_W * 20.0, "tol": 0.01,
         "formula": "u = α·ΔT·z"},
        {"name": "Von-Mises in der Mitte (Sollwert 0, bezogen auf E·α·ΔT)", "field": "svm", "point": [10, 10, 10],
         "expected": 0.0, "ref": S_W, "tol": 0.005, "formula": "freie Dehnung: σ = 0 (Bezug E·α·ΔT = 252 MPa)"},
    ],
    "reference": "Freie Wärmedehnung eines statisch bestimmt gelagerten Körpers: ε = α·ΔT, σ = 0 (Anfangsdehnungs-Methode, "
                 "σ = C(ε − ε0)).",
    "literature": LIT_W,
})

# W2 Gesperrter Stab: Wärmespannung E·α·ΔT ---------------------------------------------------
CASES.append({
    "id": "W2_Waermedehnung_Stab_gesperrt",
    "title": "Wärmedehnung – beidseitig gesperrter Stab (ΔT 100 K): σ = −E·α·ΔT",
    "shape": Box(100, 10, 10, align=MIN3_W),
    "geometry": "Quader 100 × 10 × 10 mm, beide Stirnflächen (x = 0 und x = 100) gleitend gesperrt, Seitenflächen y = 0 und z = 0 gleitend "
                "(Querdehnung frei), ΔT = 100 K",
    "resolution": 100,
    "material": MAT_W,
    "temperatur": [(None, DT_W)],
    "bcs": [
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x) < 1e-6), "Stirnfläche x = 0"),
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x - 100) < 1e-6), "Stirnfläche x = 100"),
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(y) < 1e-6), "Seitenfläche y = 0"),
        bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z) < 1e-6), "Seitenfläche z = 0"),
    ],
    "probes": [
        {"name": "σxx in Stabmitte", "field": "sxx", "point": [50, 5, 5], "expected": -S_W, "tol": 0.02,
         "formula": "σ = −E·α·ΔT = −252 MPa (Druck)"},
        {"name": "σxx nahe der Stirnfläche", "field": "sxx", "point": [10, 5, 5], "expected": -S_W, "tol": 0.02,
         "formula": "σ = −E·α·ΔT"},
        {"name": "Querspannung σyy (Sollwert 0, bezogen auf E·α·ΔT)", "field": "syy", "point": [50, 5, 5], "expected": 0.0,
         "ref": S_W, "tol": 0.005, "formula": "Querdehnung frei: σyy = 0"},
    ],
    "reference": "Behinderte Längsdehnung: ε_x = 0 ⇒ σ_x = −E·α·ΔT (einachsig, Querdehnung frei).",
    "literature": LIT_W,
})

# W3 Bimetallstreifen (Timoshenko 1925) --------------------------------------------------------
t_w3, L_w3 = 2.0, 80.0
E1_w3, E2_w3, A1_w3, A2_w3 = 210000.0, 70000.0, 12e-6, 23e-6
m_w3, n_w3, h_w3 = 1.0, E1_w3 / E2_w3, 2 * t_w3
kappa_w3 = (6 * (A2_w3 - A1_w3) * DT_W * (1 + m_w3) ** 2
            / (h_w3 * (3 * (1 + m_w3) ** 2 + (1 + m_w3 * n_w3) * (m_w3 ** 2 + 1 / (m_w3 * n_w3)))))
AL_W3 = {"E": E2_w3, "nu": NU, "rho": 2.7, "alpha": A2_w3}
unten_w3, oben_w3 = part_at(-1, t_w3), part_at(t_w3, 2 * t_w3 + 1)
CASES.append({
    "id": "W3_Waermedehnung_Bimetall",
    "title": "Wärmedehnung – Bimetallstreifen Stahl/Aluminium, einseitig eingespannt (ΔT 100 K)",
    "shape": Compound([Box(L_w3, 10, t_w3, align=MIN3_W), Pos(0, 0, t_w3) * Box(L_w3, 10, t_w3, align=MIN3_W)]),
    "geometry": "Zwei verbundene Streifen 80 × 10 × 2 mm: unten Stahl (E 210 000, α 12·10⁻⁶), oben Aluminium (E 70 000, α 23·10⁻⁶, "
                "gleiches ν 0,3), Einspannung an x = 0, ΔT = 100 K in beiden",
    "resolution": 160,
    "material": MAT_W,
    "part_materials": [(oben_w3, AL_W3)],
    "temperatur": [(None, DT_W)],
    "contacts": [{"a": unten_w3, "b": oben_w3, "type": "bonded", "search": 0.2}],
    "bcs": [
        bc("support", FEST, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x) < 1e-6), "Einspannung x = 0, unterer Streifen") | {"part": unten_w3},
        bc("support", FEST, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x) < 1e-6), "Einspannung x = 0, oberer Streifen") | {"part": oben_w3},
    ],
    "probes": [
        {"name": "Durchbiegung u_z am freien Ende (Grenzfläche)", "field": "uz", "point": [L_w3, 5, t_w3],
         "expected": -kappa_w3 * L_w3 ** 2 / 2, "tol": 0.05,
         "formula": "u = −κ L²/2, κ nach Timoshenko (1925) = 3,8077·10⁻⁴ 1/mm (Biegung zur Seite des kleineren α)"},
    ],
    "reference": "Timoshenko (1925): κ = 6 (α2−α1) ΔT (1+m)² / (h [3 (1+m)² + (1+m n)(m² + 1/(m n))]), m = t1/t2, n = E1/E2, h = t1+t2.",
    "literature": ["[5] Timoshenko, Gere: Mechanics of Materials", "[6] Timoshenko, Goodier: Theory of Elasticity",
                   "Timoshenko, S.: Analysis of Bi-Metal Thermostats. J. Opt. Soc. Am. 11 (1925), S. 233–255"],
})

# W4 Bolzen in Hülse (Lamé), nur der Bolzen erwärmt ---------------------------------------------
b_w4, c_w4, L_w4 = 10.0, 20.0, 10.0
p_w4 = E * E0_W * (c_w4 ** 2 - b_w4 ** 2) / (2 * (1 - NU) * c_w4 ** 2)               # 135 MPa Fugendruck
bolzen_w4 = Cylinder(b_w4, L_w4, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Box(b_w4, b_w4, L_w4, align=MIN3_W)
huelse_w4 = ((Cylinder(c_w4, L_w4, align=(Align.CENTER, Align.CENTER, Align.MIN))
              - Cylinder(b_w4, L_w4, align=(Align.CENTER, Align.CENTER, Align.MIN))) & Box(c_w4, c_w4, L_w4, align=MIN3_W))


def teil_w4(radius_max):
    """Bauteil, dessen Hüllquader in x bis radius_max reicht (Bolzen 10, Hülse 20)."""
    def f(parts):
        for i, p_ in enumerate(parts):
            if abs(p_["mesh"].bounds[1] - radius_max) < 0.5:
                return i
        raise RuntimeError("Bauteil nicht gefunden")
    return f


bolzen_i, huelse_i = teil_w4(b_w4), teil_w4(c_w4)


def sth_w4(r):
    """Lamé: σθ(r) in der Hülse bei Fugendruck p."""
    return p_w4 * b_w4 ** 2 / (c_w4 ** 2 - b_w4 ** 2) * (1 + c_w4 ** 2 / r ** 2)


def sym_w4(part):
    return [bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x) < 1e-6), "Symmetrieebene x = 0") | {"part": part},
            bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(y) < 1e-6), "Symmetrieebene y = 0") | {"part": part},
            bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z) < 1e-6), "Stirnfläche z = 0 (ebener Verzerrungszustand)") | {"part": part},
            bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z - L_w4) < 1e-6), "Stirnfläche z = 10 (ebener Verzerrungszustand)") | {"part": part}]


r_i, r_a = b_w4 + 0.5, c_w4 - 0.5
cos45 = math.cos(math.radians(45.0))
CASES.append({
    "id": "W4_Waermedehnung_Huelse_Bolzen",
    "title": "Wärmedehnung – erwärmter Bolzen in kalter Hülse (reibungsfreier Kontakt, Lamé)",
    "shape": Compound([bolzen_w4, huelse_w4]),
    "geometry": "Viertelmodell: Bolzen R 10 in Hülse R 10…20, Länge 10 mm, Symmetrieebenen x = 0, y = 0, Stirnflächen gleitend "
                "(ebener Verzerrungszustand), kein Übermaß, reibungsfreier Kontakt; nur der Bolzen um ΔT = 100 K erwärmt",
    "resolution": 64,
    "material": MAT_W,
    "temperatur": [(bolzen_i, DT_W)],
    "contacts": [{"a": bolzen_i, "b": huelse_i, "type": "frictionless", "search": 0.2}],
    "bcs": sym_w4(bolzen_i) + sym_w4(huelse_i),
    "probes": [
        {"name": "σ_r im Bolzen (= −Fugendruck)", "field": "sxx", "point": [3, 3, L_w4 / 2], "expected": -p_w4, "tol": 0.05,
         "formula": "p = E·α·ΔT (c²−b²) / (2 (1−ν) c²) = 135 MPa; im Bolzen hydrostatisch in der Ebene: σ_r = σ_θ = −p"},
        {"name": "σ_z im Bolzen", "field": "szz", "point": [3, 3, L_w4 / 2], "expected": -E * E0_W - 2 * NU * p_w4, "tol": 0.05,
         "formula": "σ_z = ν (σ_r + σ_θ) − E·α·ΔT = −333 MPa (ebener Verzerrungszustand)"},
    ] + _sproj("σθ in der Hülse innen (r = 10,5, 45°)", [[r_i * cos45, r_i * cos45, z] for z in (3.0, 5.0, 7.0)],
               [-cos45, cos45, 0.0], sth_w4(r_i), "Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²)", 0.05, 0.05
    ) + _sproj("σθ in der Hülse außen (r = 19,5, 45°)", [[r_a * cos45, r_a * cos45, z] for z in (3.0, 5.0, 7.0)],
               [-cos45, cos45, 0.0], sth_w4(r_a), "Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²)", 0.05, 0.05),
    "reference": "Freie Radialdehnung des Bolzens im ebenen Verzerrungszustand (1+ν)·α·ΔT·b; Verträglichkeit an der Fuge "
                 "(Lamé) → p = E·α·ΔT (c²−b²) / (2 (1−ν) c²).",
    "literature": LIT_W,
})


# ============================================================================== Lastschritte (Doku 48 § 4, L3)
# Schraubenverbindungen mit Anziehen und Betriebslast in getrennten Schritten. Geometrien wie tests/messung_lastschritte.py.
# Stahl E = 210 000 MPa, ν = 0,3, F_V = 10 000 N, Reibung μ = 0,2 (nur Fuge Platte/Platte bzw. Hülse/Hülse).
LIT_LS = ["[7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, "
          "Kopf-/Mutternnachgiebigkeit, Klemmkraft)",
          "[1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)",
          "[14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten, Rutschgrenze)"]
F_V_LS, MU_LS = 10000.0, 0.2
ZMIN_LS = (Align.CENTER, Align.CENTER, Align.MIN)
MIN3_LS = (Align.MIN, Align.MIN, Align.MIN)


def zyl_ls(r, h, z0):
    return Pos(0, 0, z0) * Cylinder(r, h, align=ZMIN_LS)


def teil_xmax(v):
    """Bauteil, dessen Hüllquader in x bis v reicht."""
    def f(parts):
        for i, p_ in enumerate(parts):
            if abs(p_["mesh"].bounds[1] - v) < 0.5:
                return i
        raise RuntimeError("Bauteil nicht gefunden")
    return f


def ringpunkte(r0, r1, z, n_r=4, n_t=24):
    """Prüfpunkte mit gleicher Fläche je Punkt im Kreisring r0…r1 (Mittel = Flächenmittel)."""
    pts = []
    for i in range(n_r):
        r = math.sqrt(r0 ** 2 + (r1 ** 2 - r0 ** 2) * (i + 0.5) / n_r)
        for j in range(n_t):
            t = 2 * math.pi * (j + 0.5 * (i % 2)) / n_t
            pts.append([round(r * math.cos(t), 4), round(r * math.sin(t), 4), z])
    return pts


# --- Hülse mit Schraube (LS1, LS7): Mutter Ø 24 × 8 (z = −8…0), Schaft Ø 8 (z = 0…40), Kopf Ø 24 × 8 (z = 40…48), Hülse Ø 20/10
A_S_LS = math.pi * 4.0 ** 2
A_P_LS = math.pi * (10.0 ** 2 - 5.0 ** 2)
PHI_LS = A_S_LS / (A_S_LS + A_P_LS)                    # Hand: gleiche Länge, gleicher Werkstoff, Kopf und Mutter starr
bolt_ls = zyl_ls(12, 8, -8) + zyl_ls(4, 40, 0) + zyl_ls(12, 8, 40)
tube_ls = zyl_ls(10, 40, 0) - zyl_ls(5, 40, 0)
b_ls, t_ls = teil_xmax(12), teil_xmax(10)
KONTAKT_AX = [{"a": b_ls, "b": t_ls, "type": "bonded", "search": 0.2}]


def bcs_axial(last, waerme_frei=False):
    """waerme_frei (LS7): Mutter-Unterseite gleitend, Mutter-Mantel zylindrisch nur tangential – Wärmedehnung der Mutter frei,
    Starrkörper gesperrt. „Fest“ auf der Unterseite sperrt die radiale Wärmedehnung der Mutter (gleiches α: −645 N statt 0,
    Doku 48 § 6.4, GL1)."""
    if waerme_frei:
        lager = [bc("support", GLEIT, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z + 8) < 1e-6 and t == "PLANE"),
                    "Mutter unten (z = −8) gleitend") | {"part": b_ls},
                 bc("support", ZYLIND, "", lambda s_: sel(s_, lambda x, y, z, t: t == "CYLINDER" and abs(z + 4) < 1e-6),
                    "Mutter-Mantel zylindrisch, nur tangential gesperrt (radial und axial frei)") | {"part": b_ls,
                                                                                                  "cyl_lock": ["tangential"]}]
    else:
        lager = [bc("support", FEST, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z + 8) < 1e-6 and t == "PLANE"),
                    "Mutter unten (z = −8) fest") | {"part": b_ls}]
    out = lager + [
           bc("force", VORSP, F_V_LS, lambda s_: sel(s_, lambda x, y, z, t: t == "CYLINDER" and abs(z - 20) < 1e-6),
              "Schaftmantel, 10 000 N (Schritt 1)") | {"part": b_ls}]
    return out + last


LS1_SS = F_V_LS + PHI_LS * 5000.0
LS1_SP = -(F_V_LS - (1 - PHI_LS) * 5000.0)
CASES.append({
    "id": "LS1_Kraftverhaeltnis_Huelse",
    "title": "Lastschritte – Schraube in Hülse: erst Anziehen, dann Axiallast (Kraftverhältnis nach VDI 2230)",
    "shape": Compound([bolt_ls, tube_ls]),
    "geometry": "Schraube als ein Körper: Mutter Ø 24 × 8 (z = −8…0), Schaft Ø 8 × 40 (z = 0…40), Kopf Ø 24 × 8 (z = 40…48); "
                "Hülse Rohr Ø 20/10, z = 0…40 (Schaft frei, Spiel 1 mm); Kopf/Hülse und Mutter/Hülse verbunden. Mutter unten fest.",
    "resolution": 112,
    "contacts": KONTAKT_AX,
    "bcs": bcs_axial([bc("force", K_VEKTOR, [0.0, 0.0, 5000.0], lambda s_: sel(s_, lambda x, y, z, t: abs(z - 48) < 1e-6 and t == "PLANE"),
                         "Kopf oben (z = 48), F_A = 5 000 N, ohne Schrittangabe = letzter Schritt (Standard)") | {"part": b_ls}]),
    "probes": [
        {"name": "Schraubenkraft nach dem Anziehen (Schritt 1)", "field": "bolt_force", "point": [0, 0, 20], "schritt": 1,
         "expected": F_V_LS, "tol": 0.02, "formula": "kraftgesteuert: F_S = F_V"},
        {"name": "Hülsenkraft nach dem Anziehen (Schritt 1), σzz", "field": "szz", "points": ringpunkte(5.5, 9.5, 20.0), "stat": "mean",
         "schritt": 1, "expected": -F_V_LS / A_P_LS, "tol": 0.02, "formula": "Gleichgewicht: Hülse trägt −F_V"},
        {"name": "Schraubenkraft unter Betriebslast (Schritt 2)", "field": "bolt_force", "point": [0, 0, 20], "schritt": 2,
         "expected": LS1_SS, "tol": 0.02, "formula": "F_S = F_V + Φ·F_A, Φ = A_S/(A_S + A_P) = 0,1758"},
        {"name": "Hülsenkraft unter Betriebslast (Schritt 2), σzz", "field": "szz", "points": ringpunkte(5.5, 9.5, 20.0), "stat": "mean",
         "schritt": 2, "expected": LS1_SP / A_P_LS, "tol": 0.02, "formula": "F_P = −(F_V − (1 − Φ)·F_A)"},
        {"name": "Zusatzkraft der Schraube Φ·F_A (Schritt 2 − Schritt 1)", "field": "bolt_force", "point": [0, 0, 20],
         "schritt_diff": [2, 1], "expected": PHI_LS * 5000.0, "tol": 0.05,
         "formula": "ΔF_S = Φ·F_A (Kopf/Mutter starr angenommen; die FE-Rechnung enthält ihre Nachgiebigkeit, Φ_FE ≈ 3 % kleiner)"},
    ],
    "reference": "Verspannungsschaubild: nach dem Anziehen trägt die Schraube F_V; die Betriebslast F_A verteilt sich nach den "
                 "Nachgiebigkeiten, die Schraube erhält Φ·F_A, die Hülse wird um (1 − Φ)·F_A entlastet. Die Schraubenverkürzung "
                 "bleibt nach dem Anziehen eingefroren (Doku 48).",
    "literature": ["[7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, "
                   "Verspannungsschaubild)"],
})

# --- LS7: Stahlschraube in Aluminiumhülse, ΔT = +100 K nach dem Anziehen
AL_LS = {"E": 70000.0, "nu": NU, "rho": 2.7, "alpha": 23e-6}
ST_LS = {**MAT, "alpha": 12e-6}
dT_ls, L_ls = 100.0, 40.0
delta_ls = (23e-6 - 12e-6) * dT_ls * L_ls                         # freie Längendifferenz Hülse − Schraube
dS_starr = L_ls / (E * A_S_LS)                                    # Nachgiebigkeit des Schafts (Kopf/Mutter starr)
dP_ls = L_ls / (70000.0 * A_P_LS)
dSK_ls = 2 * 0.4 * 8.0 / (E * math.pi * 8.0 ** 2 / 4)            # Kopf + Mutter nach VDI 2230: δ_SK = 0,4·d/(E·A_N)
dF_starr = delta_ls / (dS_starr + dP_ls)                          # 7 083 N (Doku 48 § 4)
dF_vdi = delta_ls / (dS_starr + dSK_ls + dP_ls)                   # mit Kopf-/Mutternnachgiebigkeit
CASES.append({
    "id": "LS7_Waermedehnung_nach_Anziehen",
    "title": "Lastschritte – Stahlschraube in Aluminiumhülse: Erwärmung um 100 K nach dem Anziehen",
    "shape": Compound([bolt_ls, tube_ls]),
    "geometry": "Wie LS1; die Hülse aus Aluminium (E 70 000 MPa, α 23·10⁻⁶ 1/K), Schraube aus Stahl (α 12·10⁻⁶ 1/K). Schritt 1: "
                "Anziehen mit 10 000 N bei der Anfangstemperatur, Schritt 2: ΔT = +100 K in beiden Bauteilen (ohne Schrittangabe = "
                "letzter Schritt). Lager: Mutter-Unterseite gleitend, Mutter-Mantel zylindrisch nur tangential gesperrt (die "
                "Wärmedehnung der Mutter ist frei; „Fest“ auf der Unterseite sperrte sie radial – Zwang −645 N bei gleichem α, Doku 48 § 6.4).",
    "resolution": 112,
    "material": ST_LS,
    "part_materials": [(t_ls, AL_LS)],
    "temperatur": [(None, dT_ls)],
    "contacts": KONTAKT_AX,
    "bcs": bcs_axial([], waerme_frei=True),
    "probes": [
        {"name": "Schraubenkraft nach dem Anziehen (Schritt 1)", "field": "bolt_force", "point": [0, 0, 20], "schritt": 1,
         "expected": F_V_LS, "tol": 0.02, "formula": "kraftgesteuert: F_S = F_V (ΔT wirkt erst in Schritt 2)"},
        {"name": "Schraubenkraft nach der Erwärmung (Schritt 2), mit Kopf-/Mutternnachgiebigkeit", "field": "bolt_force",
         "point": [0, 0, 20], "schritt": 2, "expected": F_V_LS + dF_vdi, "tol": 0.05,
         "formula": "ΔF_S = (α_P − α_S)·ΔT·L / (δ_S + δ_SK + δ_P), δ_SK = 2·0,4·d/(E_S·A_N) nach VDI 2230 (Kopf + Mutter), "
                    f"ΔF_S = {dF_vdi:.0f} N"},
        {"name": "Schraubenkraft nach der Erwärmung (Schritt 2), Kopf/Mutter starr", "field": "bolt_force",
         "point": [0, 0, 20], "schritt": 2, "expected": F_V_LS + dF_starr, "tol": 0.05,
         "formula": f"ΔF_S = (α_P − α_S)·ΔT·L / (δ_S + δ_P) = {dF_starr:.0f} N (Kopf/Mutter starr; die FE-Rechnung enthält ihre "
                    "Nachgiebigkeit, Doku 48 § 7.4)"},
    ],
    "reference": "Die Aluminiumhülse dehnt sich stärker als die Stahlschraube; bei fest eingespannter Länge (Schraubenkopf und Mutter) "
                 "wächst die Schraubenkraft um ΔF_S = Δ/(δ_S + δ_SK + δ_P). Weil die Schraube in Schritt 1 bei ΔT = 0 angezogen "
                 "wird und ihre Verkürzung danach eingefroren bleibt, ändert die Wärmedehnung die Schraubenkraft; ein Schritt mit "
                 "Kraftsteuerung würde sie ausgleichen (F_S bliebe 10 000 N).",
    "literature": ["[7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Nachgiebigkeiten von "
                   "Schaft, Kopf und Mutter, Temperatureinfluss)",
                   "[5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)"],
})

# --- Überlappstoß (LS4, LS5): zwei Platten, Schraube, Querlast, Reibung μ = 0,2
p1_ls = Pos(-40, -15, 0) * Box(60, 30, 8, align=MIN3_LS) - zyl_ls(4.5, 8, 0)
p2_ls = Pos(-20, -15, 8) * Box(60, 30, 8, align=MIN3_LS) - zyl_ls(4.5, 8, 8)
bolt_q = zyl_ls(8, 6, -6) + zyl_ls(4, 16, 0) + zyl_ls(8, 6, 16)
bq, pl1, pl2 = teil_xmax(8), teil_xmax(20), teil_xmax(40)
KONTAKT_Q = [{"a": bq, "b": pl1, "type": "bonded", "search": 0.2},
             {"a": bq, "b": pl2, "type": "bonded", "search": 0.2},
             {"a": pl1, "b": pl2, "type": "frictional", "mu": MU_LS, "search": 0.2}]


def fall_quer(kennung, titel, f_q, probes, reference, geometry_extra=""):
    return {
        "id": kennung, "title": titel, "shape": Compound([bolt_q, p1_ls, p2_ls]),
        "geometry": "Überlappstoß: Platte 1 x = −40…20, y = ±15, z = 0…8 (Bohrung Ø 9), Platte 2 x = −20…40, z = 8…16 (Bohrung Ø 9); "
                    "Schraube als ein Körper (Mutter Ø 16 × 6 unten, Schaft Ø 8 z = 0…16, Kopf Ø 16 × 6 oben), Spiel zur Bohrung "
                    "0,5 mm; Kopf/Platte 2 und Mutter/Platte 1 verbunden, Fuge Platte 1/Platte 2 mit Reibung μ = 0,2. "
                    "Schritt 1: Vorspannung 10 000 N, Schritt 2: Querlast." + geometry_extra,
        "resolution": 160, "contacts": KONTAKT_Q,
        "bcs": [bc("support", FEST, "", lambda s_: sel(s_, lambda x, y, z, t: abs(x + 40) < 1e-6 and t == "PLANE"),
                   "Platte 1: Stirnfläche x = −40 fest") | {"part": pl1},
                bc("force", VORSP, F_V_LS, lambda s_: sel(s_, lambda x, y, z, t: t == "CYLINDER" and abs(z - 8) < 1e-6),
                   "Schaftmantel, 10 000 N (Schritt 1)") | {"part": bq},
                bc("force", K_VEKTOR, [f_q, 0.0, 0.0], lambda s_: sel(s_, lambda x, y, z, t: abs(x - 40) < 1e-6 and t == "PLANE"),
                   f"Platte 2: Stirnfläche x = 40, Querlast {f_q:.0f} N nur in Schritt 2") | {"part": pl2, "schritte": {"1": 0.0, "2": 1.0}}],
        "probes": probes, "reference": reference, "literature": LIT_LS}


_ref_quer = ("Rutschgrenze einer Reibverbindung: Haften, solange die Querlast unter μ·n·F_K bleibt (F_K = Klemmkraft = Vorspannkraft, "
             "n = 1 Reibfläche); darüber gleitet die Fuge mit der Coulomb-Kraft μ·F_K, die Schraube trägt den Rest. Die Klemmkraft "
             "ändert sich durch die Querlast nicht.")
CASES.append(fall_quer(
    "LS4_Rutschgrenze_Haften", "Lastschritte – Überlappstoß unter der Rutschgrenze (Querlast 0,8·μ·F_V, Haften)", 0.8 * MU_LS * F_V_LS,
    [{"name": "Klemmkraft in der Fuge (Schritt 2)", "field": "contact_force", "contact": 2, "point": [0, 0, 8], "schritt": 2,
      "expected": F_V_LS, "tol": 0.02, "formula": "F_K = F_V (Querlast ändert die Klemmkraft nicht)"},
     {"name": "Reibkraft in der Fuge (Schritt 2)", "field": "friction_force", "contact": 2, "point": [0, 0, 8], "schritt": 2,
      "expected": 0.8 * MU_LS * F_V_LS, "tol": 0.03, "formula": "Haften: Reibkraft = F_Q = 0,8·μ·F_V = 1 600 N"},
     {"name": "Schraubenkraft (Schritt 2)", "field": "bolt_force", "point": [0, 0, 8], "schritt": 2,
      "expected": F_V_LS, "tol": 0.02, "formula": "Querlast ändert die Schraubenzugkraft nicht"}],
    _ref_quer))
CASES.append(fall_quer(
    "LS5_Rutschgrenze_Gleiten", "Lastschritte – Überlappstoß über der Rutschgrenze (Querlast 1,2·μ·F_V, Gleiten)", 1.2 * MU_LS * F_V_LS,
    [{"name": "Klemmkraft in der Fuge (Schritt 2)", "field": "contact_force", "contact": 2, "point": [0, 0, 8], "schritt": 2,
      "expected": F_V_LS, "tol": 0.02, "formula": "F_K = F_V"},
     {"name": "Reibkraft in der Fuge (Schritt 2)", "field": "friction_force", "contact": 2, "point": [0, 0, 8], "schritt": 2,
      "expected": MU_LS * F_V_LS, "tol": 0.05, "formula": "Gleiten: Reibkraft = μ·F_K = 2 000 N (die Schraube trägt den Rest, 400 N)"}],
    _ref_quer))

# --- LS8: Rutschgrenze mit Axiallast – Hülse in z = 20 geteilt, Fuge mit Reibung
lo_ls = zyl_ls(10, 20, 0) - zyl_ls(5, 20, 0)
hi_ls = zyl_ls(10, 20, 20) - zyl_ls(5, 20, 20)
bk_ls, lo_i, hi_i = part_at(15, 25), part_at(5, 15), part_at(25, 35)
KONTAKT_K = [{"a": bk_ls, "b": hi_i, "type": "bonded", "search": 0.2},
             {"a": bk_ls, "b": lo_i, "type": "bonded", "search": 0.2},
             {"a": lo_i, "b": hi_i, "type": "frictional", "mu": MU_LS, "search": 0.2}]
F_A_LS8 = 5000.0
F_K_LS8 = F_V_LS - (1 - PHI_LS) * F_A_LS8                          # 5 879 N Klemmkraft unter Betriebslast


def fall_kombi(kennung, titel, f_q, probes, reference):
    return {
        "id": kennung, "title": titel, "shape": Compound([bolt_ls, lo_ls, hi_ls]),
        "geometry": "Wie LS1, die Hülse aber in z = 20 geteilt (untere Hülse z = 0…20, obere z = 20…40); Kopf/obere Hülse und "
                    "Mutter/untere Hülse verbunden, Fuge z = 20 mit Reibung μ = 0,2. Schritt 1: Vorspannung 10 000 N, Schritt 2: "
                    f"Axiallast F_A = 5 000 N auf den Kopf und Querlast {f_q:.0f} N auf den Mantel der oberen Hülse.",
        "resolution": 112, "contacts": KONTAKT_K,
        "bcs": [bc("support", FEST, "", lambda s_: sel(s_, lambda x, y, z, t: abs(z + 8) < 1e-6 and t == "PLANE"),
                   "Mutter unten (z = −8) fest") | {"part": bk_ls},
                bc("force", VORSP, F_V_LS, lambda s_: sel(s_, lambda x, y, z, t: t == "CYLINDER" and abs(z - 20) < 1e-6),
                   "Schaftmantel, 10 000 N (Schritt 1)") | {"part": bk_ls},
                bc("force", K_VEKTOR, [0.0, 0.0, F_A_LS8], lambda s_: sel(s_, lambda x, y, z, t: abs(z - 48) < 1e-6 and t == "PLANE"),
                   "Kopf oben (z = 48), F_A = 5 000 N (Schritt 2)") | {"part": bk_ls, "schritte": {"1": 0.0, "2": 1.0}},
                bc("force", K_VEKTOR, [f_q, 0.0, 0.0],
                   lambda s_: [f for f in s_.faces() if str(f.geom_type).endswith("CYLINDER") and abs(f.area - 2 * math.pi * 10 * 20) < 1.0],
                   f"Mantel der oberen Hülse, Querlast {f_q:.0f} N (Schritt 2)") | {"part": hi_i, "schritte": {"1": 0.0, "2": 1.0}}],
        "probes": probes, "reference": reference, "literature": LIT_LS}


_ref_kombi = ("Unter Axiallast sinkt die Klemmkraft auf F_K = F_V − (1 − Φ)·F_A = 5 879 N, die Rutschgrenze auf μ·F_K = 1 176 N. "
              "Ein Schritt mit F_V − F_A (1 000 N) stuft die Verbindung dagegen falsch ein (Doku 48 § 2).")
CASES.append(fall_kombi(
    "LS8_Rutschgrenze_Axiallast_Haften", "Lastschritte – Rutschgrenze mit Axiallast: Querlast 1 100 N unter μ·F_K (haftet)", 1100.0,
    [{"name": "Klemmkraft in der Fuge (Schritt 2)", "field": "contact_force", "contact": 2, "point": [0, 0, 20], "schritt": 2,
      "expected": F_K_LS8, "tol": 0.02, "formula": "F_K = F_V − (1 − Φ)·F_A = 5 879 N"},
     {"name": "Schraubenkraft (Schritt 2)", "field": "bolt_force", "point": [0, 0, 20], "schritt": 2,
      "expected": LS1_SS, "tol": 0.02, "formula": "F_S = F_V + Φ·F_A = 10 879 N"},
     # TS1/V4: die Proben oben sind für Haften und Gleiten gleich – diese prüft das Haften selbst (Gleichgewicht der Fuge:
     # haftet sie, trägt die Reibkraft genau die Querlast; Gleiten hätte μ·F_K = 1 176 N, Abstand 6,5 %)
     {"name": "Reibkraft in der Fuge = Querlast (Haften, Schritt 2)", "field": "friction_force", "contact": 2, "point": [0, 0, 20],
      "schritt": 2, "expected": 1100.0, "tol": 0.05, "formula": "Haften: Reibkraft ≈ F_Q = 1 100 N (Gleichgewicht der oberen Hülse; die Schraube trägt über den Kopf einen kleinen Rest, gemessen 3,9 %); Gleiten gäbe μ·F_K = 1 176 N (+6,9 %)"}],
    _ref_kombi))
CASES.append(fall_kombi(
    "LS8G_Rutschgrenze_Axiallast_Gleiten", "Lastschritte – Rutschgrenze mit Axiallast: Querlast 1 300 N über μ·F_K (gleitet)", 1300.0,
    [{"name": "Klemmkraft in der Fuge (Schritt 2)", "field": "contact_force", "contact": 2, "point": [0, 0, 20], "schritt": 2,
      "expected": F_K_LS8, "tol": 0.02, "formula": "F_K = F_V − (1 − Φ)·F_A = 5 879 N"},
     {"name": "Reibkraft in der Fuge (Schritt 2)", "field": "friction_force", "contact": 2, "point": [0, 0, 20], "schritt": 2,
      "expected": MU_LS * F_K_LS8, "tol": 0.05, "formula": "Gleiten: Reibkraft = μ·F_K = 1 176 N"}],
    _ref_kombi))


if __name__ == "__main__":
    only = sys.argv[1:]                             # optional: nur diese Fälle neu erzeugen (Beschreibung immer komplett)
    for c in CASES:
        if only and c["id"] not in only:
            continue
        parts = write_case(c)
        print(f"{c['id']}: {len(parts)} Bauteil(e), {sum(b['n_faces'] for b in c['bcs'])} BC-Flächen")
    write_markdown(CASES)
    print(f"→ {len(CASES)} Fälle in {OUT}, Beschreibung in validation/CASES.md")
