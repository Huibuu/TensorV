# testart: gpu
"""Gelenk (Lagerart „Gelenk Punkt/Achse“, Gelenk), Rechenweg wie im GUI (tests/gui_like.py).
Aufruf:  venv/Scripts/python.exe tests/test_gelenk.py"""
import os
import sys

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from build123d import Box, Cylinder, Pos, Align
import gui_like as G
from src.physics import solver as S
from src.physics.field_mapping import VoxelFieldMapper

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


E, NU = 210000.0, 0.3
L, B, P = 200.0, 10.0, 1.0            # Balken 200 × 10 × 10, 1 MPa auf die Oberseite → q = 10 N/mm
Q = P * B
I_ = B ** 4 / 12
# TS1/V2: Sollwerte nach Timoshenko mit Schubanteil (κ = 5/6, wie T02 und H9), nicht Euler-Bernoulli: bei L/h = 20 macht der Schub
# +1,6 … +3,7 % der Durchbiegung aus (Toleranz bleibt ±5 %). Gelenkkraft aus w(L) = 0: R = 3qL/8·(κGAL² + 4EI)/(κGAL² + 3EI).
KGA = (5 / 6) * E / (2 * (1 + NU)) * B * B
R_GELENK = 3 * Q * L / 8 * (KGA * L ** 2 + 4 * E * I_) / (KGA * L ** 2 + 3 * E * I_)
HINGE_P = "Gelenk Punkt (Translation gesperrt, Drehung frei)"
HINGE_A = "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)"
MIN3 = (Align.MIN, Align.MIN, Align.MIN)

parts = G.import_shapes([Box(L, B, B, align=MIN3)])
vox, pitch = G.voxelize(parts, 200)
mp = VoxelFieldMapper(vox)


def beam_bcs(sub, **extra):
    return [G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(0, 0.0))),
            G.bc("support", sub, "", G.faces(parts, G.plane_at(0, L)), **extra),
            G.bc("force", "Druck (MPa)", P, G.faces(parts, G.plane_at(2, B)))]


def uz_at(r, x):
    return float(mp.interpolate(np.array([[x, B / 2, B / 2]]), {"v": np.asarray(r["displacements"])[:, 2]})["v"][0])


def w_prop(x):                        # eingespannt – Gelenk (Timoshenko: Biegeanteil + Schubanteil)
    wb = (R_GELENK * (L * x ** 2 / 2 - x ** 3 / 6) - Q / 6 * (L ** 3 * x - (L ** 4 - (L - x) ** 4) / 4)) / (E * I_)
    ws = (-R_GELENK * x + Q * (L * x - x ** 2 / 2)) / KGA
    return -(wb - ws)


def react(r, k):
    s = r["support_reactions"][k]
    return np.asarray(s["force"]), np.asarray(s["moment"])


# 1) Punktgelenk: Balkentheorie
rp = G.solve(parts, vox, pitch, beam_bcs(HINGE_P, hinge_point=[L, B / 2, B / 2]), solver_module=S)
F_h, M_h = react(rp, 1)
dev = [uz_at(rp, x) / -w_prop(x) - 1 for x in (60.0, 84.3, 140.0)]
check("Punktgelenk: Durchbiegung nach Timoshenko-Balkentheorie (±5 %)", max(abs(d) for d in dev) < 0.05,
      "Abweichung " + ", ".join(f"{100 * d:+.2f} %" for d in dev))
check("Punktgelenk: Gelenkkraft 3qL/8 mit Schubanteil (±5 %)", abs(F_h[2] / R_GELENK - 1) < 0.05, f"{F_h[2]:.2f} N (Soll {R_GELENK:.1f})")
check("Punktgelenk: überträgt kein Moment (< 1e-4 des Einspannmoments)", np.abs(M_h).max() < 1e-4 * Q * L ** 2 / 8,
      f"M {np.round(M_h, 4)} Nmm")
check("Punktgelenk: Gleichgewicht der Kräfte (Einspannung + Gelenk = q·L)", abs(react(rp, 0)[0][2] + F_h[2] - Q * L) < 2e-3 * Q * L,
      f"{react(rp, 0)[0][2] + F_h[2]:.2f} N (Soll {Q * L:.0f})")
check("Punktgelenk: Endfläche starr, Drehung > 0", abs(rp["rigid_couplings"][0]["theta"][1]) > 1e-3,
      f"θ_y {rp['rigid_couplings'][0]['theta'][1]:.5f} rad")
check("Punktgelenk: konvergiert", rp["converged"], f"{rp['iterations']} Iterationen")

# 2) Referenzpunkt fehlt → Flächenschwerpunkt (gleiche Lösung)
r0 = G.solve(parts, vox, pitch, beam_bcs(HINGE_P), solver_module=S)
check("Punktgelenk: ohne Referenzpunkt = Flächenschwerpunkt", np.abs(np.asarray(r0["displacements"]) - np.asarray(rp["displacements"])).max() < 1e-9,
      f"max Abw. {np.abs(np.asarray(r0['displacements']) - np.asarray(rp['displacements'])).max():.1e} mm")

# 3) Achse in y (Biegeachse): gleiche Lösung wie das Punktgelenk
ry = G.solve(parts, vox, pitch, beam_bcs(HINGE_A, hinge_point=[L, B / 2, B / 2], hinge_axis=[0.0, 1.0, 0.0]), solver_module=S)
dd = np.abs(np.asarray(ry["displacements"]) - np.asarray(rp["displacements"])).max()
check("Achsgelenk um y (Biegeachse) = Punktgelenk", dd < 1e-6 * np.abs(np.asarray(rp["displacements"])).max() + 1e-9, f"max Abw. {dd:.1e} mm")

# 4) Achse in z: Drehung um y gesperrt → beidseitig eingespannt: F = qL/2, Mitte w = qL⁴/(384 E I)
rz = G.solve(parts, vox, pitch, beam_bcs(HINGE_A, hinge_point=[L, B / 2, B / 2], hinge_axis=[0.0, 0.0, 1.0]), solver_module=S)
F_z, M_z = react(rz, 1)
w_mid = Q * L ** 4 / (384 * E * I_) + Q * L ** 2 / (8 * KGA)      # Biegung + Schub (Timoshenko)
check("Achsgelenk um z (Drehung um y gesperrt) = beidseitig eingespannt: Kraft qL/2 (±5 %)", abs(F_z[2] / (Q * L / 2) - 1) < 0.05,
      f"{F_z[2]:.2f} N (Soll {Q * L / 2:.0f})")
check("Achsgelenk um z: Durchbiegung in Balkenmitte q L⁴/(384 E I) + q L²/(8 κ G A) (±5 %)", abs(uz_at(rz, L / 2) / -w_mid - 1) < 0.05,
      f"{uz_at(rz, L / 2):.4f} mm (Soll {-w_mid:.4f})")
check("Achsgelenk um z: Einspannmoment qL²/12 am Gelenk, Moment um die freie Achse z ≈ 0",
      abs(abs(M_z[1]) / (Q * L ** 2 / 12) - 1) < 0.05 and abs(M_z[2]) < 1e-4 * Q * L ** 2 / 12,
      f"M_y {M_z[1]:.0f} Nmm (Soll ±{Q * L ** 2 / 12:.0f}), M_z {M_z[2]:.3g}")

# 5) Zwischenspeicher der Lastfälle: zweite Rechnung mit demselben setup_cache liefert dasselbe (Gelenk wird wiedergegeben)
meshes = [p["mesh"] for p in parts]
cache = {}
res_c = []
for _ in range(2):
    res_c.append(S.WarpSolver(vox, beam_bcs(HINGE_P, hinge_point=[L, B / 2, B / 2]), {"E": E, "nu": NU, "rho": 7.85}, pitch,
                              use_cut_cells=True, cad_mesh=meshes, cad_parts_meshes=meshes, contacts=[], part_materials=[None],
                              contact_meshes=None, setup_cache=cache).solve())
du = np.abs(np.asarray(res_c[1]["displacements"]) - np.asarray(res_c[0]["displacements"])).max()
check("Gelenk mit Zwischenspeicher (Lastfälle): zweite Rechnung gleich", du < 1e-6 * np.abs(np.asarray(res_c[0]["displacements"])).max() and
      len(res_c[1]["support_reactions"]) == 2, f"max Abw. {du:.1e} mm, {len(res_c[1]['support_reactions'])} Lagerreaktionen")

# 6) Altprojekt: „Scharnier/Pinned“ wirkt weiter wie Fest (Einspannung, kein Gelenk)
rpin = G.solve(parts, vox, pitch, beam_bcs("Scharnier/Pinned (XYZ gesperrt, Rot frei)"), solver_module=S)
w_both = Q * L ** 4 / (384 * E * I_)
check("Altprojekt Scharnier/Pinned = Fest (beidseitig eingespannt)", abs(uz_at(rpin, L / 2) / -w_both - 1) < 0.05,
      f"{uz_at(rpin, L / 2):.4f} mm (Soll {-w_both:.4f})")

# 7) Achse aus der zylindrischen Fläche (Bolzen im Auge): Platte mit Bohrung, Gelenk auf der Bohrung, Einspannung am anderen Ende,
# Druck auf die Seitenfläche y = 20 (Biegung in der Plattenebene, um z). Achse = Bohrungsachse (z): Drehung um z frei (Moment 0)
plate = G.import_shapes([Box(100, 20, 10, align=MIN3) - Pos(10, 10, 0) * Cylinder(4, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))])
vp, pp = G.voxelize(plate, 200)
bcs_h = [G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(plate, G.plane_at(0, 100.0))),
         G.bc("support", HINGE_A, "", G.faces(plate, G.cylinder_r(4.0))),
         G.bc("force", "Druck (MPa)", 1.0, G.faces(plate, G.plane_at(1, 20.0)))]
rh = G.solve(plate, vp, pp, bcs_h, solver_module=S)
F_b, M_b = react(rh, 1)
th = np.asarray(rh["rigid_couplings"][0]["theta"])
check("Achse aus der Bohrung: nur Drehung um z (Bohrungsachse) frei", abs(th[2]) > 1e-4 and abs(th[0]) < 1e-9 and abs(th[1]) < 1e-9,
      f"θ {np.round(th, 6)} rad")
check("Achse aus der Bohrung: überträgt kein Moment um die freie Achse, nur Kraft",
      abs(M_b[2]) < 1e-4 * 1000.0 * 100.0 and abs(F_b[1] - 0.0) > 1.0, f"F {np.round(F_b, 2)} N, M {np.round(M_b, 4)} Nmm")
check("Achse aus der Bohrung: konvergiert", rh["converged"], f"{rh['iterations']} Iterationen")

# 8) zwei Gelenke (Achse y) an den Enden, sonst kein Lager: frei drehbar gelagerter Balken – das System ist lösbar, weil die
# Gelenkflächen gesperrt sind; Mittendurchbiegung 5 q L⁴/(384 E I), Auflagerkräfte qL/2, Gelenkmomente 0
r2g = G.solve(parts, vox, pitch, [G.bc("support", HINGE_A, "", G.faces(parts, G.plane_at(0, 0.0)), hinge_point=[0.0, B / 2, B / 2], hinge_axis=[0, 1, 0]),
                                  G.bc("support", HINGE_A, "", G.faces(parts, G.plane_at(0, L)), hinge_point=[L, B / 2, B / 2], hinge_axis=[0, 1, 0]),
                                  G.bc("force", "Druck (MPa)", P, G.faces(parts, G.plane_at(2, B)))], solver_module=S)
w_ss = 5 * Q * L ** 4 / (384 * E * I_)
Fa, Ma = react(r2g, 0)
Fb2, Mb2 = react(r2g, 1)
check("Zwei Gelenke: Mittendurchbiegung 5qL⁴/(384EI) (±5 %)", abs(uz_at(r2g, L / 2) / -w_ss - 1) < 0.05, f"{uz_at(r2g, L / 2):.4f} mm (Soll {-w_ss:.4f})")
check("Zwei Gelenke: Auflagerkräfte qL/2 (±1 %), Gelenkmomente 0", abs(Fa[2] / (Q * L / 2) - 1) < 0.01 and abs(Fb2[2] / (Q * L / 2) - 1) < 0.01
      and max(np.abs(Ma).max(), np.abs(Mb2).max()) < 1e-4 * Q * L ** 2 / 8, f"{Fa[2]:.2f} / {Fb2[2]:.2f} N, M {np.abs(Ma).max():.2g} / {np.abs(Mb2).max():.2g} Nmm")
check("Zwei Gelenke: konvergiert", r2g["converged"], f"{r2g['iterations']} Iterationen")

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
