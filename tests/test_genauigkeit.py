# testart: gpu
"""Genauigkeit (v3.3.0): Element mit inkompatiblen Moden, Patch-Rückgewinnung der Randschicht, Wandstärken-Hinweis.
Aufruf:  venv\\Scripts\\python.exe tests\\test_genauigkeit.py      (läuft in der Validierungs-Suite mit, GPU)

Geprüft wird:
  * Element: symmetrisch, genau 6 Starrkörpermoden, Patch-Test (lineares Verschiebungsfeld -> Zusatzmoden 0)
  * Cut-Cells: Patch-Test auch in angeschnittenen Zellen (Taylor-Korrektur über den Materialanteil)
  * Kragbalken mit nur 2 Voxeln über die Höhe: Durchbiegung und Oberflächenspannung nahe der Theorie
    (vor v3.3.0: Durchbiegung -12 %, Spannung -37 %)
  * Kragbalken 20 Voxel: Oberflächenspannung ±0,5 % (vor v3.3.0: -2,8 % durch die Randextrapolation)
  * Fehlerschätzer: Felder vorhanden, bei gut aufgelöster Biegung klein
  * Hybrid-Lager mit Knoten genau auf der Bauteiloberfläche (v3.7.0): Kerbspannung glatt, schnelle Konvergenz
  * Wandstärken-Hinweis bei dünnen Platten, keiner bei dicken
Siehe dokumentation/26_elementgenauigkeit_locking.md und 28_genauigkeit_ausbau.md.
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
from geometry.voxelizer import create_voxel_mesh
from geometry.wall_thickness import thin_wall_hint, wall_thickness_voxels
# Rechnungen wie im GUI (tests/gui_like.py, ab v3.10.0): STEP-Import, B-Rep-Flächen, Rechennetz, Cut-Cells
sys.path.insert(0, os.path.join(_ROOT, "tests"))
import gui_like as GL
from build123d import Box as _BoxG, Cylinder as _CylG, Align as _AlG

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


E, NU = 210000.0, 0.3
NODES = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)

# ---------------------------------------------------------------- Element
K, R = S.incompatible_standard(E, NU, (1.0, 1.0, 1.0))
ev = np.linalg.eigvalsh(K)
check("Element symmetrisch", np.abs(K - K.T).max() < 1e-9 * np.abs(K).max())
check("Element: genau 6 Starrkörpermoden", int((np.abs(ev) < 1e-8 * ev.max()).sum()) == 6, f"{np.sort(np.abs(ev))[:7]}")
A = np.random.default_rng(0).normal(size=(3, 3))
u_lin = (NODES @ A.T).ravel()
check("Element: Patch-Test (lineares Feld -> alpha = 0)", np.abs(R @ u_lin).max() < 1e-12, f"{np.abs(R @ u_lin).max():.1e}")
K0 = S.get_hexahedron_stiffness(E, NU, 1.0, incompatible=False)
u_b = np.zeros(24)
for i, n in enumerate(NODES):
    u_b[3 * i] = 2 * (n[0] - 0.5) * (n[2] - 0.5); u_b[3 * i + 2] = -(n[0] - 0.5) ** 2
check("Element: weicher in Biegung als HEXA8", (u_b @ K @ u_b) < 0.7 * (u_b @ K0 @ u_b),
      f"Energie {u_b @ K @ u_b / (u_b @ K0 @ u_b):.3f} des HEXA8")

# ---------------------------------------------------------------- Cut-Cells: Patch-Test mit schräger Oberfläche
blk = pv.Box(bounds=(0, 4, 0, 4, 0, 4)).triangulate().clip(normal=(1, 1, 1), origin=(2.3, 2.1, 1.9)).fill_holes(100).triangulate()
vox_c, p_c = create_voxel_mesh(blk, 4, partial_cells=True)
ids = np.arange(vox_c.n_cells)
Kc, pat, vf, ins, Rc, Gb, _fr = S.compute_cut_cell_matrices(E, NU, p_c, vox_c, ids, blk)
part = (vf > 0.05) & (vf < 0.95)
h = p_c
nod = NODES * h
u_c = (nod @ A.T).ravel()
err = np.abs(np.einsum("pij,j->pi", Rc, u_c)).max() if len(Rc) else 0.0
check("Cut-Cells: Patch-Test in angeschnittenen Zellen (alpha = 0)", err < 1e-9 * np.abs(u_c).max() / h,
      f"{int(part.sum())} teilgefüllte Zellen, {len(Rc)} Muster, max |alpha| {err:.1e}")
sym = max(np.abs(k - k.T).max() / np.abs(k).max() for k in Kc)
check("Cut-Cells: Matrizen symmetrisch", sym < 1e-9, f"{sym:.1e}")

# ---------------------------------------------------------------- Kragbalken
L, B, H, F = 100.0, 10.0, 10.0, 100.0
beam_parts = GL.import_shapes(_BoxG(L, B, H, align=(_AlG.MIN,) * 3))
I = B * H ** 3 / 12
G = E / (2 * (1 + NU))
w_th = F * L ** 3 / (3 * E * I) + F * L / (5 / 6 * G * B * H)


def beam(n):
    vox, p = GL.voxelize(beam_parts, int(round(n * L / H)))
    r = GL.solve(beam_parts, vox, p, [GL.bc("support", "Fest", "", GL.faces(beam_parts, GL.plane_at(0, 0.0))),
                                     GL.bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], GL.faces(beam_parts, GL.plane_at(0, L)))],
                {"E": E, "nu": NU, "rho": 7.85}, solver_module=S)
    pts = np.asarray(vox.points)
    u = np.asarray(r["displacements"]).reshape(-1, 3)
    w = -u[np.abs(pts[:, 0] - pts[:, 0].max()) < 1e-6, 2].mean()
    xm = pts[np.argmin(np.abs(pts[:, 0] - L / 2)), 0]
    sel = (np.abs(pts[:, 0] - xm) < 1e-6) & (np.abs(pts[:, 2] - H) < 1e-6)
    s_th = F * (L - xm) * (H / 2) / I
    beam.last = (r, sel)
    return w, float(np.asarray(r["nodal_stress_xx"])[sel].mean()), s_th


w2, s2, st2 = beam(2)
check("Kragbalken 2 Voxel: Durchbiegung ±3 % (Timoshenko)", abs(w2 / w_th - 1) < 0.03, f"{100 * (w2 / w_th - 1):+.2f} %")
check("Kragbalken 2 Voxel: Biegespannung oben ±2 %", abs(s2 / st2 - 1) < 0.02, f"{s2:.2f} / {st2:.2f} MPa")
w8, s8, st8 = beam(20)
check("Kragbalken 20 Voxel: Biegespannung oben ±0,5 %", abs(s8 / st8 - 1) < 0.005, f"{s8:.3f} / {st8:.3f} MPa")

# ---------------------------------------------------------------- Fehlerschätzer (v3.5.0, Ausbauplan 31, 1.5)
r20, sel20 = beam.last
check("Fehlerschätzer: Felder vorhanden", "nodal_stress_err" in r20 and "nodal_stress_err_rel" in r20)
e_top = float(np.asarray(r20["nodal_stress_err_rel"])[sel20].mean())
check("Fehlerschätzer: Kragbalken 20 Voxel oben klein (< 2 %)", e_top < 2.0, f"{e_top:.2f} %")

# ---------------------------------------------------------------- Lager an der Lochplatte, 40 Voxel über den Lochradius
# Wie im GUI (Symmetrieflächen als B-Rep-Flächen gewählt). Vor v3.7.0 schwankte die Kerbspannung am Scheitel über die
# Dicke 29,6…33,8 MPa (Hybrid-Lager sperrte Knoten auf der Oberfläche nur teilweise), 34 statt 5 PCG-Iterationen.
from physics.field_mapping import VoxelFieldMapper
_R, _W, _T, _S0 = 5.0, 50.0, 1.0, 10.0
_plate = GL.import_shapes(_BoxG(_W, _W, _T, align=(_AlG.MIN,) * 3) - _CylG(_R, 3 * _T))
_vox, _p = GL.voxelize(_plate, 400)
_bcs = [GL.bc("support", "Gleitend", "", GL.faces(_plate, GL.plane_at(0, 0.0))),
        GL.bc("support", "Gleitend", "", GL.faces(_plate, GL.plane_at(1, 0.0))),
        GL.bc("support", "Gleitend", "", GL.faces(_plate, GL.plane_at(2, 0.0))),
        GL.bc("force", "Kraft Vektor X,Y,Z (N)", [_S0 * _W * _T, 0, 0], GL.faces(_plate, GL.plane_at(0, _W)))]
_r = GL.solve(_plate, _vox, _p, _bcs, {"E": E, "nu": NU}, solver_module=S)
_z = np.linspace(1e-4, _T - 1e-4, 9)
_ap = VoxelFieldMapper(_vox).interpolate(np.stack([np.zeros(9), np.full(9, _R), _z], 1), {"s": _r["nodal_stress_xx"]})["s"]
check("Lager auf der Oberfläche: Kerbspannung über die Dicke glatt (< 1,5 MPa)", np.ptp(_ap) < 1.5,
      f"Scheitel {np.min(_ap):.2f}…{np.max(_ap):.2f} MPa")
check("Lager auf der Oberfläche: schnelle Konvergenz", _r["converged"] and _r["iterations"] < 60, f"{_r['iterations']} Iterationen")

# ---------------------------------------------------------------- Wandstärke
thin = np.argwhere(np.ones((40, 40, 2), bool))
thick = np.argwhere(np.ones((40, 40, 6), bool))
t2, _ = wall_thickness_voxels(thin)
check("Wandstärke: Platte mit 2 Voxeln erkannt", 1.0 <= np.median(t2) <= 2.5, f"{np.median(t2):.1f}")
check("Hinweis bei 2 Voxeln über die Wand", thin_wall_hint(thin, pitch=1.0) is not None)
check("kein Hinweis bei 6 Voxeln über die Wand", thin_wall_hint(thick, pitch=1.0) is None)

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
