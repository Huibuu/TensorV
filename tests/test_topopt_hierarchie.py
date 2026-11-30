# testart: gpu
"""Multigrid-Hierarchie der Topologieoptimierung: nur Zahlen neu (ab v4.2.29, Paket Z7, Doku 22 / 27 / 39).
Aufruf: venv\\Scripts\\python.exe tests\\test_topopt_hierarchie.py      (GPU; läuft in der Validierungs-Suite mit)

Ändern sich zwischen zwei Rechnungen nur die Dichtestufen (Werkstoffklassen je Element), behält die Hierarchie Gitter,
Grob-Elemente und -Knoten, Prolongation und Projektoren (`GeometricMultigrid.update_numbers`, `solver.py` Prüfsumme der
Struktur getrennt von der der Zahlen). Geprüft am Kragträger 60 × 20 × 4 mm mit Randzellen (Rechenweg wie im GUI):

  1. zweite Dichte, gleicher Zwischenspeicher: dieselbe Hierarchie (Objekt) mit neuen Zahlen, Meldung „Zahlen neu“
  2. Ergebnis gleich einer frischen Rechnung ohne Zwischenspeicher: Verschiebung ≤ 1e-7 (Atomics-Streuung), Iterationen gleich
  3. die Zahlen der Hierarchie (Randzellen-Matrizen, Diagonalen, grobe Inverse, Glätter-Intervalle) gleich einem frischen Aufbau
  4. zurück auf die erste Dichte: wieder gleich der frischen Rechnung; gleiche Dichte noch einmal: Hierarchie aus dem Zwischenspeicher
  5. geänderte Lager (Struktur): Neuaufbau (andere Hierarchie), Ergebnis = frische Rechnung
"""
import contextlib
import io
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
from build123d import Box, Pos                                          # noqa: E402

MAT = {"E": 210000.0, "nu": 0.3, "rho": 7.85}
TOL_U = 1e-7

L_, H_, W_ = 60.0, 20.0, 4.0
parts = G.import_shapes(Pos(L_ / 2, H_ / 2, W_ / 2) * Box(L_, H_, W_))
vox, pitch = G.voxelize(parts, 60)
bcs = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts, G.plane_at(0, 0.0))),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(parts, G.plane_at(0, L_)))]
bcs_lager2 = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts, G.plane_at(0, 0.0))),
              G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts, G.plane_at(1, 0.0))),
              G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(parts, G.plane_at(0, L_)))]
meshes = [p["mesh"] for p in parts]
n = vox.n_cells
c = np.asarray(vox.cell_centers().points)


def dichte(seed):
    """Glatt abfallend plus Rauschen auf 101 Stufen gerundet: gemischte Klassen unter den Kindern, Löcher, Volles."""
    r = np.random.default_rng(seed)
    d = 0.35 + 0.65 * np.clip(1.0 - c[:, 0] / L_, 0, 1) + 0.25 * r.standard_normal(n)
    d[r.random(n) < 0.05] = 0.0
    return np.clip(d, 0.0, 1.0)


def make(rho, cache, cut, bcs_k=bcs):
    return S.WarpSolver(vox, bcs_k, MAT, pitch, use_cut_cells=True, cad_mesh=meshes, cad_parts_meshes=meshes,
                        contacts=[], part_materials=[None], elem_density=rho, cut_cache=cut, setup_cache=cache)


def rechne(rho, cache, cut, bcs_k=bcs):
    s = make(rho, cache, cut, bcs_k)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = s.solve()
    return s, res, buf.getvalue()


def gleich(a, b):
    ua, ub = np.asarray(a["displacements"]), np.asarray(b["displacements"])
    return float(np.max(np.abs(ua - ub)) / np.max(np.abs(ub)))


rhoA, rhoB = dichte(1), dichte(2)
cache = {}
sA, resA, _ = rechne(rhoA, cache, None)
cut = sA.cut_result
mg0 = cache["mg"]["mg"]
sB, resB, outB = rechne(rhoB, cache, cut)
check("1. andere Dichte: dieselbe Hierarchie, Zahlen neu", cache["mg"]["mg"] is mg0 and "Zahlen neu" in outB,
      f"{'Zahlen neu' in outB}")

fr_cache = {}
sBf, resBf, _ = rechne(rhoB, fr_cache, cut)
d = gleich(resB, resBf)
check("2. Ergebnis = frische Rechnung (Verschiebung, Iterationen)", d <= TOL_U and resB["iterations"] == resBf["iterations"],
      f"u {d:.1e}, Iterationen {resB['iterations']} / {resBf['iterations']}")

mgA, mgF = cache["mg"]["mg"], fr_cache["mg"]["mg"]
maxrel = 0.0
for La, Lf in zip(mgA.levels, mgF.levels):
    for nm in ("Ke_custom", "Dinv", "D_elem", "Ke_std"):
        a, f = getattr(La, nm).numpy().astype(np.float64), getattr(Lf, nm).numpy().astype(np.float64)
        maxrel = max(maxrel, float(np.max(np.abs(a - f)) / max(np.max(np.abs(f)), 1e-300)))
    check(f"3. Ebene {mgA.levels.index(La)}: Struktur gleich (Elemente, Knoten, Klassen)",
          np.array_equal(La.elements_np, Lf.elements_np) and np.array_equal(La.elem_mat_np, Lf.elem_mat_np)
          and np.array_equal(La.custom_idx.numpy(), Lf.custom_idx.numpy()))
ainv = float(np.max(np.abs(mgA.levels[-1].Ainv.numpy() - mgF.levels[-1].Ainv.numpy())) /
             max(np.max(np.abs(mgF.levels[-1].Ainv.numpy())), 1e-300))
check("3. Zahlen (Ke_custom, Diagonalen, Dinv, Ke_std) gleich frischem Aufbau (relativ ≤ 1e-5)", maxrel <= 1e-5, f"{maxrel:.1e}")
check("3. grobe Inverse und Glätter-Intervalle gleich", ainv <= 1e-5 and np.allclose(mgA.lambda_max, mgF.lambda_max, rtol=1e-5),
      f"Ainv {ainv:.1e}, lambda_max {mgA.lambda_max} / {mgF.lambda_max}")

sA2, resA2, outA2 = rechne(rhoA, cache, cut)
sAf, resAf, _ = rechne(rhoA, {}, cut)
d = gleich(resA2, resAf)
check("4. zurück auf Dichte A: gleich frischer Rechnung", d <= TOL_U and resA2["iterations"] == resAf["iterations"] and
      cache["mg"]["mg"] is mg0, f"u {d:.1e}, Iterationen {resA2['iterations']} / {resAf['iterations']}")
sA3, resA3, outA3 = rechne(rhoA, cache, cut)
check("4. gleiche Dichte noch einmal: Hierarchie aus dem Zwischenspeicher", "aus dem Zwischenspeicher" in outA3 and
      "Zahlen neu" not in outA3)

sL, resL, outL = rechne(rhoA, cache, cut, bcs_lager2)
sLf, resLf, _ = rechne(rhoA, {}, cut, bcs_lager2)
d = gleich(resL, resLf)
check("5. anderes Lager: Neuaufbau (andere Hierarchie), Ergebnis = frische Rechnung",
      cache["mg"]["mg"] is not mg0 and "Zahlen neu" not in outL and d <= TOL_U, f"u {d:.1e}")

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
