# testart: gpu
"""Konvergenz des Solvers über die Querdehnzahl (GPU).  Aufruf:  venv\\Scripts\\python.exe tests\\test_solver_konvergenz.py

Kragbalken L = 100 mm, Querschnitt 10 x 10 mm, Einspannung x = 0, 100 N Querlast an der Spitze.
Geprüft wird für nu = 0,3 … 0,499:
  * der PCG konvergiert (vor v3.0.3 divergierte er ab nu ~ 0,41: Glätter-Dämpfung fest 0,6, siehe multigrid.py)
  * die Iterationszahl bleibt klein (Grenzen mit Reserve)
  * die Glätter-Dämpfung je Ebene erfüllt omega * lambda_max < 2 (Stabilität des Jacobi-Glätters)
  * Plausibilität: bei nu = 0,3 und 8 Voxeln über die Höhe liegt die Spitzendurchbiegung nahe der Balkentheorie
"""
import os, sys
import numpy as np, pyvista as pv
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
from physics import solver as S
import src.physics.multigrid as MG
from geometry.voxelizer import create_voxel_mesh

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)

L, B, H, F, E = 100.0, 10.0, 10.0, 100.0, 210000.0
# Rechenweg wie im GUI (tests/gui_like.py, ab v3.10.0): STEP-Import, B-Rep-Flächen, Rechennetz, Cut-Cells
sys.path.insert(0, os.path.join(_ROOT, "tests"))
import gui_like as GL
from build123d import Box as _BoxG, Align as _AlG
beam_parts = GL.import_shapes(_BoxG(L, B, H, align=(_AlG.MIN,) * 3))

mgs = []
_init = MG.GeometricMultigrid.__init__
def _spy(self, *a, **k):
    _init(self, *a, **k)
    mgs.append(self)
MG.GeometricMultigrid.__init__ = _spy


def solve(nu, n):
    vox, p = GL.voxelize(beam_parts, int(round(n * L / H)))
    r = GL.solve(beam_parts, vox, p, [GL.bc("support", "Fest", "", GL.faces(beam_parts, GL.plane_at(0, 0.0))),
                                      GL.bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], GL.faces(beam_parts, GL.plane_at(0, L)))],
                 {"E": E, "nu": nu, "rho": 7.85}, solver_module=S)
    pts = np.asarray(vox.points)
    u = np.asarray(r["displacements"]).reshape(-1, 3)
    w = -u[np.abs(pts[:, 0] - pts[:, 0].max()) < 1e-6, 2].mean()
    return r, w


# Iterationsgrenzen mit Reserve (gemessen v3.0.3: 9 / 12 / 16 / 34 / 100; v3.1.0 Chebyshev: 7 / 7 / 8 / 19 / 55)
LIMITS = {0.3: 20, 0.4: 30, 0.45: 40, 0.49: 80, 0.499: 250}
for nu, lim in LIMITS.items():
    mgs.clear()
    r, w = solve(nu, 4)
    it = r.get("iterations")
    check(f"nu={nu}: konvergiert", r.get("converged"), f"{it} Iterationen")
    check(f"nu={nu}: Iterationen <= {lim}", it is not None and it <= lim, f"{it}")
    mg = mgs[-1] if mgs else None
    if mg is not None:
        # lambda_max unabhängig neu messen (Potenzmethode, viele Iterationen). Der Chebyshev-Glätter dämpft das
        # Intervall bis zum geschätzten lambda_max – liegt das echte darüber, werden diese Eigenformen verstärkt.
        MG.POWER_ITERS = 60
        meas = [mg._lambda_max(Lv) for Lv in mg.levels[:len(mg.lambda_max)]]
        MG.POWER_ITERS = 15
        check(f"nu={nu}: lambda_max nicht unterschätzt (Chebyshev-Intervall)",
              all(e >= m for e, m in zip(mg.lambda_max, meas)),
              "Schätzung / Messung je Ebene " + ", ".join(f"{e:.2f}/{m:.2f}" for e, m in zip(mg.lambda_max, meas)))
        stab = [float(Lv.omega) * m for Lv, m in zip(mg.levels, meas)]
        check(f"nu={nu}: Jacobi-Dämpfung stabil (omega*lambda < 2)", all(s < 2.0 for s in stab),
              "omega*lambda je Ebene " + ", ".join(f"{s:.2f}" for s in stab))

I = B * H ** 3 / 12
G = E / (2 * 1.3)
w_beam = F * L ** 3 / (3 * E * I) + F * L / (5 / 6 * G * B * H)
r, w = solve(0.3, 8)
check("nu=0.3, 8 Voxel über die Höhe: Durchbiegung wie Balkentheorie (±3 %)", abs(w / w_beam - 1) < 0.03,
      f"w = {w:.4f} mm, Theorie {w_beam:.4f} mm ({100 * (w / w_beam - 1):+.1f} %)")

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
