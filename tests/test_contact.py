# testart: gpu
"""Kontakt-Regressionstests (GPU, analytische Lösungen).  Aufruf:  venv/Scripts/python.exe tests/test_contact.py

Zwei Würfel 10 × 10 × 10 mm übereinander (A unten z = 0…10, B oben z = 10…20), Stahl. Lagerung über reibungsfreie
Lager (Symmetrieebenen x = 0, y = 0) und A unten (z = 0). Rechenweg wie im GUI (tests/gui_like.py). Geprüft werden Kräfte, Spannungen und Verschiebungen,
die sich ohne FE-Rechnung exakt angeben lassen.
"""
import os
import sys
import numpy as np
import pyvista as pv

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
from src.physics import solver as S                                # noqa: E402
from src.geometry.voxelizer import create_voxel_mesh               # noqa: E402
from src.physics.field_mapping import VoxelFieldMapper             # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

E, NU = 210000.0, 0.3
MAT = {"E": E, "nu": NU, "rho": 7.85}
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    # Format "PASS|FAIL Name | Info": run_validation.py liest den Namen (gleich bleibend, für den Verlauf) getrennt
    # vom Messwert-Text
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


# Rechenweg wie im GUI (tests/gui_like.py, ab v3.10.0): Würfel als STEP-Baugruppe, echte B-Rep-Flächen, Rechennetze,
# Cut-Cells, Kontakt-Rechennetze. Vorher: Würfel als PyVista-Quader und dünne Hilfsquader als Flächen.
sys.path.insert(0, os.path.join(_ROOT, "tests"))
import gui_like as G                                                # noqa: E402
from build123d import Box as _Box, Align as _Al, Location as _Loc   # noqa: E402
_cur = []


def plane(axis, value, lo, hi, part, normal_sign=1.0):
    """Ebene Fläche des Bauteils `part` auf der Koordinatenebene (wie per Rechtsklick gewählt; lo/hi nur zur Lesbarkeit)."""
    return G.faces(_cur, G.plane_at(axis, value), part=part)


def bc(bc_type, subtype, value, face):
    return G.bc(bc_type, subtype, value, face)


def blocks(gap=0.0):
    parts = G.import_shapes([_Box(10, 10, 10, align=(_Al.MIN,) * 3),
                             _Box(10, 10, 10, align=(_Al.MIN,) * 3).moved(_Loc((0, 0, 10 + gap)))])
    _cur[:] = parts
    return parts[0], parts[1]


def run(parts, bcs, contacts, res=20):
    vox, pitch = G.voxelize(list(parts), res)
    r = G.solve(list(parts), vox, pitch, bcs, material=MAT, contacts=contacts, solver_module=S)
    return vox, r


def probe(vox, r, pt, part, key="nodal_stress_zz"):
    m = VoxelFieldMapper(vox)
    v = np.asarray(r[key]) if key != "uz" else np.asarray(r["displacements"])[:, 2]
    return float(m.interpolate(np.array([pt], dtype=float), {"v": v}, part=part)["v"][0])


def symmetry_bcs(top, part_b_lateral=True):
    """A: unten z = 0, x = 0, y = 0 gleitend. B: x = 0, y = 0 gleitend (optional)."""
    out = [bc("support", "Gleitend", "", plane(2, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0)),
           bc("support", "Gleitend", "", plane(0, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0)),
           bc("support", "Gleitend", "", plane(1, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0))]
    if part_b_lateral:
        out += [bc("support", "Gleitend", "", plane(0, 0.0, (0, 0, 10), (10, 10, top), 1, -1.0)),
                bc("support", "Gleitend", "", plane(1, 0.0, (0, 0, 10), (10, 10, top), 1, -1.0))]
    return out


p = 100.0                                         # MPa
A, B = blocks()
F = p * 100.0

# 1) Reibungsfrei, Druck: σzz = −p in beiden Würfeln, Kontaktkraft = p·A
bcs = symmetry_bcs(20) + [bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}])
c = r["contact"]["summary"][0]
check("Reibungsfrei Druck: Kontaktkraft = p·A", abs(c["normal_force"] - F) < 0.02 * F, f"{c['normal_force']:.1f} vs {F:.1f} N")
check("Reibungsfrei Druck: σzz in A", abs(probe(vox, r, [5, 5, 5], 0) + p) < 0.03 * p, f"{probe(vox, r, [5, 5, 5], 0):.2f} MPa")
check("Reibungsfrei Druck: σzz in B", abs(probe(vox, r, [5, 5, 15], 1) + p) < 0.03 * p, f"{probe(vox, r, [5, 5, 15], 1):.2f} MPa")
uz = probe(vox, r, [5, 5, 20], 1, "uz")
check("Reibungsfrei Druck: Stauchung oben", abs(uz + p * 20 / E) < 0.03 * p * 20 / E, f"{uz:.5f} vs {-p * 20 / E:.5f} mm")
check("Reibungsfrei Druck: Kontaktdruck", abs(c["max_pressure"] - p) < 0.1 * p, f"max {c['max_pressure']:.1f} MPa")
check("Reibungsfrei Druck: konvergiert", r["contact"]["converged"] and r["converged"], f"{r['contact']['iterations']} Kontakt-Iterationen")
ref1 = dict(c=c, sA=probe(vox, r, [5, 5, 5], 0), uz=uz, p=np.asarray(r["contact"]["pressure"]))

# 1b) Wie 1), aber die ganze Baugruppe zusätzlich um 50 mm in x verschoben (Vorgabe an x = 0 statt Gleitlager):
#     Kontaktkraft, Druck und Spannungen müssen gleich bleiben. Die Eindringungs-Toleranz hing von der größten
#     Verschiebung ab (1e-3·50 mm = 0,1 Voxel) – jetzt höchstens 1e-3 Voxel (Roadmap A2)
sh = 50.0
bcs = symmetry_bcs(20)
bcs[1] = bc("displacement", "Verschiebung Normal (mm)", sh, plane(0, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0))
bcs[3] = bc("displacement", "Verschiebung Normal (mm)", sh, plane(0, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0))
bcs += [bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}])
c = r["contact"]["summary"][0]
uz1 = probe(vox, r, [5, 5, 20], 1, "uz")
dp = float(np.max(np.abs(np.asarray(r["contact"]["pressure"]) - ref1["p"])))
check("Verschoben 50 mm: Kontaktkraft gleich", abs(c["normal_force"] - ref1["c"]["normal_force"]) < 1e-3 * F,
      f"{c['normal_force']:.2f} vs {ref1['c']['normal_force']:.2f} N")
check("Verschoben 50 mm: Kontaktdruck gleich", dp < 1e-3 * p, f"max Abw. {dp:.2e} MPa")
check("Verschoben 50 mm: σzz in A gleich", abs(probe(vox, r, [5, 5, 5], 0) - ref1["sA"]) < 1e-3 * p,
      f"{probe(vox, r, [5, 5, 5], 0):.3f} vs {ref1['sA']:.3f} MPa")
check("Verschoben 50 mm: Stauchung gleich", abs(uz1 - ref1["uz"]) < 1e-3 * abs(ref1["uz"]), f"{uz1:.6f} vs {ref1['uz']:.6f} mm")
check("Verschoben 50 mm: konvergiert", r["contact"]["converged"] and r["converged"], f"{r['contact']['iterations']} Kontakt-Iterationen")

# 2) Reibungsfrei, Zug: Kontakt öffnet → keine Kraftübertragung, A spannungsfrei
bcs = symmetry_bcs(20) + [bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0)),
                         bc("support", "Fest", "", plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
bcs = bcs[:-2] + [bc("displacement", "Verschiebung Vektor (mm)", [0.0, 0.0, 0.05], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}])
c = r["contact"]["summary"][0]
check("Reibungsfrei Zug: Kontakt offen", c["closed_area"] < 0.05 * c["area"] and abs(c["normal_force"]) < 1.0,
      f"geschlossen {c['closed_area']:.1f}/{c['area']:.1f} mm², Kraft {c['normal_force']:.2f} N")
check("Reibungsfrei Zug: A spannungsfrei", abs(probe(vox, r, [5, 5, 5], 0)) < 0.5, f"{probe(vox, r, [5, 5, 5], 0):.3f} MPa")

# 3) Verbund, Zug (Verschiebung oben): σzz = E·ε in beiden Würfeln (Querdehnung frei)
d = 0.02
bcs = symmetry_bcs(20) + [bc("displacement", "Verschiebung Normal (mm)", -d, plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2}])
s_exp = E * d / 20
check("Verbund Zug: σzz in A", abs(probe(vox, r, [5, 5, 5], 0) - s_exp) < 0.03 * s_exp, f"{probe(vox, r, [5, 5, 5], 0):.2f} vs {s_exp:.2f} MPa")
check("Verbund Zug: σzz in B", abs(probe(vox, r, [5, 5, 15], 1) - s_exp) < 0.03 * s_exp, f"{probe(vox, r, [5, 5, 15], 1):.2f} vs {s_exp:.2f} MPa")
c = r["contact"]["summary"][0]
check("Verbund Zug: Bindungskraft (Zug)", abs(c["normal_force"] + s_exp * 100) < 0.03 * s_exp * 100, f"{c['normal_force']:.1f} vs {-s_exp * 100:.1f} N")

# 4) Spalt 0,05 mm schließt sich: oben −0,1 mm vorgegeben → Stauchung nur um 0,05 mm
g = 0.05
A, B2 = blocks(gap=g)
top = 20 + g
bcs = symmetry_bcs(top) + [bc("displacement", "Verschiebung Normal (mm)", 0.1, plane(2, top, (0, 0, 10 + g), (10, 10, top), 1, 1.0))]
vox, r = run([A, B2], bcs, [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}], res=20)
s_exp = -E * (0.1 - g) / 20
check("Spalt schließt: σzz in A", abs(probe(vox, r, [5, 5, 5], 0) - s_exp) < 0.03 * abs(s_exp), f"{probe(vox, r, [5, 5, 5], 0):.2f} vs {s_exp:.2f} MPa")
c = r["contact"]["summary"][0]
check("Spalt schließt: Kontaktkraft", abs(c["normal_force"] + s_exp * 100) < 0.03 * abs(s_exp) * 100, f"{c['normal_force']:.0f} vs {-s_exp * 100:.0f} N")

# 5) Reibung, Haften: Querkraft 2000 N < μ·N = 6000 N → Reibkraft = 2000 N (Teilgleiten nur am Rand, wo die
#    Schubspannung eine Spitze hat – physikalisch richtig)
A, B = blocks()
bcs = symmetry_bcs(20, part_b_lateral=False)[:3] + [
    bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0)),
    bc("force", "Kraft Vektor X,Y,Z (N)", [2000.0, 0.0, 0.0], plane(0, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0)),
    bc("support", "Gleitend", "", plane(1, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0))]
# A muss die Querkraft aufnehmen: A fest unten statt gleitend
bcs[0] = bc("support", "Fest", "", plane(2, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0))
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.6, "search": 0.2}])
c = r["contact"]["summary"][0]
check("Reibung Haften: Reibkraft = Querkraft", abs(c["friction_force"] - 2000) < 0.03 * 2000, f"{c['friction_force']:.0f} N")
check("Reibung Haften: überwiegend Haften", c["sliding_area"] < 0.4 * c["closed_area"], f"gleitend {c['sliding_area']:.1f}/{c['closed_area']:.1f} mm²")
check("Reibung Haften: konvergiert", r["contact"]["converged"], f"{r['contact']['iterations']} Kontakt-Iterationen")

# 6) Reibung, Gleiten: B wird seitlich um 0,05 mm verschoben → Reibkraft = μ·N = 0,2 · 10 000 N
bcs[4] = bc("displacement", "Verschiebung Normal (mm)", -0.05, plane(0, 10.0, (0, 0, 10), (10, 10, 20), 1, 1.0))
vox, r = run([A, B], bcs, [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.2, "search": 0.2}])
c = r["contact"]["summary"][0]
check("Reibung Gleiten: Reibkraft = μ·N", abs(c["friction_force"] - 0.2 * F) < 0.05 * 0.2 * F,
      f"{c['friction_force']:.0f} vs {0.2 * F:.0f} N (N = {c['normal_force']:.0f} N)")
check("Reibung Gleiten: gleitet", c["sliding_area"] > 0.9 * c["area"], f"gleitend {c['sliding_area']:.1f}/{c['area']:.1f} mm²")

print("\nALLE TESTS OK" if ok else "\nFEHLER")
