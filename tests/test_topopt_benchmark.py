# testart: schwer
"""Topologie-Benchmark Kragscheibe 2000 × 1000 × 10 mm (ab v4.2.14, Doku 39 § Benchmark): Formänderungsenergie gegen die Literatur.
Aufruf: venv\Scripts\python.exe tests\test_topopt_benchmark.py      (GPU; Suite: run_validation.py --case TEST_test_topopt_benchmark)

Aufgabe: links fest, 86 000 N nach unten auf 100 mm Mitte der freien Stirnseite, E 211 000 MPa, ν 0,29, Zielvolumen
50 %, Voxel 5 mm (400 × 200 × 2), kleinste Strebenbreite 50 mm (Filterradius 25 mm = 5 Voxel). Sollwert: Formänderungsenergie
½·F·u = ½·c = 114,7 J ±5 % (Ochoa, Valdez, Botello, Cardoso: „Topology Optimization Benchmark I“, CIMAT 2016).
Rechenweg wie im GUI (tests/gui_like.py): STEP-Import (Stirnfläche in drei Flächen geteilt, die mittlere trägt die Last),
Cut-Cells, derselbe Solver; Energie aus der Nachgiebigkeit der letzten Iteration (c = Σ fᵀu in Nmm, ½c/1000 in J).
Ab v5.3.60 (TO5) zwei Läufe: Literaturverfahren ohne Projektion gegen 114,7 J ±5 %; Programmweg (mit Projektion,
schwarz-weiß) höchstens +5 %, Form zusammenhängend.
"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


import gui_like as G                                                    # noqa: E402
from src.physics import solver as S                                     # noqa: E402
from src.physics import topopt as T                                     # noqa: E402
from build123d import Box, Pos, Shape                                   # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse                            # noqa: E402

MAT = {"E": 211000.0, "nu": 0.29, "rho": 7.85}
LX, LY, LZ, LAST_B, KRAFT = 2000.0, 1000.0, 10.0, 100.0, 86000.0
SOLL_J, TOL = 114.7, 0.05
VOXEL, VOLUMEN, STREBE = 5.0, 0.5, 50.0

# Platte aus drei Streifen entlang y verschmolzen, ohne Flächen zu vereinigen → Stirnfläche x = 2000 in drei Flächen geteilt
y0, y1 = 0.5 * (LY - LAST_B), 0.5 * (LY + LAST_B)
streifen = [Pos(LX / 2, 0.5 * (a + b), LZ / 2) * Box(LX, b - a, LZ) for a, b in ((0, y0), (y0, y1), (y1, LY))]
shape = streifen[0].wrapped
for st in streifen[1:]:
    shape = BRepAlgoAPI_Fuse(shape, st.wrapped).Shape()
solid = Shape.cast(shape).solids()[0]
parts = G.import_shapes(solid)
vox, pitch = G.voxelize(parts, int(round(LX / VOXEL)))
h = S.get_voxel_spacing(vox)
mitte = lambda f: ("PLANE" in str(f.geom_type).upper() and abs(f.center().X - LX) < 1e-6                # noqa: E731
                   and abs(f.center().Y - 0.5 * LY) < 1e-6)
bcs = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts, G.plane_at(0, 0.0))),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -KRAFT, 0], G.faces(parts, mitte))]
n_last = len(G.faces(parts, mitte))
check("Aufbau: Stirnfläche geteilt, Last auf 100 mm (eine Fläche), 160 000 Voxel von 5 mm",
      n_last == 1 and abs(pitch - VOXEL) < 1e-9 and vox.n_cells == 160000,
      f"{vox.n_cells} Voxel, Voxel {pitch:g} mm, Lastfläche {bcs[1]['face_mesh'].area:.0f} mm²")
meshes = [p["mesh"] for p in parts]


def make(rho, cache, bcs_k=None):
    return S.WarpSolver(vox, bcs_k if bcs_k is not None else bcs, MAT, pitch, use_cut_cells=True, cad_mesh=meshes,
                        cad_parts_meshes=meshes, contacts=[], part_materials=[None], elem_density=rho, cut_cache=cache)


radius, hint = T.strut_filter_radius(STREBE, h)
check("Strebenbreite 50 mm → Filterradius 25 mm = 5 Voxel, kein Hinweis", abs(radius - 5.0) < 1e-9 and hint is None,
      f"{radius:g} Voxel")
# 1) Verfahren der Literatur: Dichtefilter ohne Schwarz-Weiß-Projektion (graue Übergänge, SIMP p = 3) – so rechnete das
#    Programm bis v5.3.4 (114,96 J, +0,23 %). Seit v5.3.5 (TO4) projiziert die Steifigkeitsoptimierung immer (Form hängt
#    zusammen); die schwarz-weiße Form ist bei gleichem Volumen steifer (107,56 J) – Vergleich mit dem grauen Literaturwert
#    nur im Literaturverfahren (TO5, Entscheid Variante A, Doku 33 „TO5“).
out = T.optimize(make, vox, bcs, h, VOLUMEN, log=lambda s: None, filter_radius=radius, max_iter=150, projektion=False)
hist = out["history"]
c_end = hist[-1][1]
energie = 0.5 * c_end / 1000.0
dev = energie / SOLL_J - 1.0
check("Benchmark Kragscheibe (Literaturverfahren, ohne Projektion): Formänderungsenergie ½·F·u gegen Literatur 114,7 J (±5 %)",
      abs(dev) <= TOL,
      f"{energie:.2f} J gegen {SOLL_J} J ({100 * dev:+.2f} %), {len(hist)} Iterationen, {sum(x[4] for x in hist):.0f} s, "
      f"Volumen {100 * hist[-1][2]:.2f} %, Grauanteil {100 * hist[-1][5]:.1f} %")
check("Benchmark Kragscheibe (Literaturverfahren): Zielvolumen 50 % (±0,5 %), konvergiert",
      abs(hist[-1][2] - VOLUMEN) < 0.005 and out["converged"], f"{100 * hist[-1][2]:.2f} %, konvergiert {out['converged']}")

# 2) Rechenweg des Programms (Standard: mit Projektion): mindestens so steif wie die Literatur (≤ +5 %), Form hängt
#    zusammen, Volumen am Ziel, konvergiert, symmetrisch
out = T.optimize(make, vox, bcs, h, VOLUMEN, log=lambda s: None, filter_radius=radius, max_iter=150)
hist = out["history"]
energie_p = 0.5 * hist[-1][1] / 1000.0
zus = out.get("zusammenhang") or {}
check("Benchmark Kragscheibe (Programm, schwarz-weiß): Energie höchstens Literatur + 5 % (mindestens so steif), Form "
      "zusammenhängend", energie_p <= SOLL_J * (1.0 + TOL) and not zus.get("zerfallen") and zus.get("teile") == 1,
      f"{energie_p:.2f} J ({100 * (energie_p / SOLL_J - 1):+.2f} % gegen {SOLL_J} J), {len(hist)} Iterationen, "
      f"{sum(x[4] for x in hist):.0f} s, Grauanteil {100 * hist[-1][5]:.1f} %, Teile {zus.get('teile')}")
check("Benchmark Kragscheibe (Programm): Zielvolumen 50 % (±0,5 %), konvergiert",
      abs(hist[-1][2] - VOLUMEN) < 0.005 and out["converged"], f"{100 * hist[-1][2]:.2f} %, konvergiert {out['converged']}")
rho = out["density"]
c = np.asarray(vox.cell_centers().points)
key = lambda P: np.round(P / pitch * 2).astype(np.int64)                # noqa: E731
idx = {tuple(k): i for i, k in enumerate(key(c))}
mir = np.array([idx.get(tuple(k), -1) for k in key(c * [1, -1, 1] + [0, LY, 0])])
asym = float(np.mean(np.abs(rho - rho[mir]))) if np.all(mir >= 0) else np.inf
check("Benchmark Kragscheibe: Form symmetrisch zur Mittellinie y = 500 mm (mittlere Abweichung < 0,02)", asym < 0.02,
      f"{asym:.4f}")
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
