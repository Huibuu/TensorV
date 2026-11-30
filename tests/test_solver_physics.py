# testart: gpu
"""Physik-Regressionstests für den Solver (GPU), Rechenweg wie im GUI (tests/gui_like.py).
Aufruf:  venv/Scripts/python.exe tests/test_solver_physics.py"""
import sys, numpy as np, pyvista as pv
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import warp as wp
from physics import solver as S
NEW = S
from geometry.voxelizer import create_voxel_mesh

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    # Format "PASS|FAIL Name | Info": run_validation.py liest den Namen (gleich bleibend, für den Verlauf) getrennt
    # vom Messwert-Text
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)
# Alle Fälle rechnen wie im GUI (tests/gui_like.py, ab v3.10.0): STEP-Import, echte B-Rep-Flächen, Cut-Cells, CAD-Netz.
# Lastsummen aus dem Ergebnis (applied_load / applied_moment = Resultierende und Moment der aufgebrachten Lasten).
import gui_like as G
from build123d import Box as _BoxG, Cylinder as _CylG, Align as _AlG, Location as _LocG
_MIN = (_AlG.MIN, _AlG.MIN, _AlG.MIN)
def gsolve(parts, vox, pitch, bcs, **kw):
    return G.solve(parts, vox, pitch, bcs, solver_module=NEW, **kw)
class V2:
    def __init__(s, x, y, z): s.X, s.Y, s.Z = x, y, z
class Face2:
    def __init__(s, n): s.n = n
    def center(s): return None
    def normal_at(s, _): return V2(*s.n)

# 1) Schwerkraft: Summe der Last = m·g, m = ρ·V
bar = G.import_shapes(_BoxG(50, 10, 10, align=_MIN))
vox, p = G.voxelize(bar, 25)
fix0 = G.bc("support", "Fest", "", G.faces(bar, G.plane_at(0, 0.0)))
r = gsolve(bar, vox, p, [fix0], gravity=[0, 0, -9.81])
m = 7.85e-9 * 50 * 10 * 10
fz = float(r["applied_load"][2])
check("Schwerkraft Summe", abs(fz - (-m * 9810)) < 1e-9 * m * 9810 + 1e-12, f"{fz:.6e} vs {-m*9810:.6e}")

# 2) Drehmoment an der Endfläche: keine Resultierende, Moment um x = T
T = 10.0  # Nm
r = gsolve(bar, vox, p, [fix0, G.bc("force", "Drehmoment", [T, 0, 0], G.faces(bar, G.plane_at(0, 50.0)),
                                    torque_center=[50, 0, 0])])
net, mom = r["applied_load"], r["applied_moment"]
check("Drehmoment: keine Resultierende", np.linalg.norm(net) < 1e-9 * T * 1000, f"|F|={np.linalg.norm(net):.2e} N")
check("Drehmoment: Mx = T", abs(mom[0] - T * 1000) < 1e-6 * T * 1000, f"Mx={mom[0]:.3f} Nmm")
check("Drehmoment konvergiert", r["converged"])

# 2b) Drehmoment auf einer runden Stirnfläche (Randzellen) mit schrägem Momentvektor: Resultierende 0, Moment exakt
cyl = G.import_shapes(_CylG(10, 60, align=(_AlG.CENTER, _AlG.CENTER, _AlG.MIN)))
vox_c, pc = G.voxelize(cyl, 40)
M3 = np.array([3.0, -4.0, 12.0])   # Nm
r = gsolve(cyl, vox_c, pc, [G.bc("support", "Fest", "", G.faces(cyl, G.plane_at(2, 0.0))),
                            G.bc("force", "Drehmoment Vektor (Nm)", list(M3), G.faces(cyl, G.plane_at(2, 60.0)))])
net, mom = r["applied_load"], r["applied_moment"]
# das Moment der Knotenkräfte um den Ursprung enthält (Resultierende 0) nur das reine Moment
check("Drehmoment rund: keine Resultierende", np.linalg.norm(net) < 1e-9 * np.linalg.norm(M3) * 1000, f"|F|={np.linalg.norm(net):.2e} N")
check("Drehmoment rund: Moment exakt (3 Komponenten, 1e-5)", np.linalg.norm(mom - M3 * 1000) < 1e-5 * np.linalg.norm(M3) * 1000,
      f"M={np.round(mom, 3)} vs {M3 * 1000} Nmm")

# 2c) Schnittfläche der Schraube (H4): Schaft Ø 8 mit Kopf und Mutter Ø 16 – im Mittelschnitt nur der Schaftquerschnitt
_pf = None
try:
    from src.geometry.importer import part_from_solid as _pf
except ImportError:
    from geometry.importer import part_from_solid as _pf
_C = (_AlG.CENTER, _AlG.CENTER, _AlG.MIN)
from build123d import Pos as _Pos
_bolt = (_Pos(0, 0, -6) * _CylG(8, 6, align=_C) + _CylG(4, 60, align=_C) + _Pos(0, 0, 60) * _CylG(8, 6, align=_C))
_m = _pf("b", _bolt)["mesh"]
a_mid = S.plane_section_area(_m, (0, 0, 1), 30.0)
a_head = S.plane_section_area(_m, (0, 0, 1), 63.0)
check("Schraube: Querschnitt im Mittelschnitt = Schaft (±0,2 %)", abs(a_mid / (np.pi * 16) - 1) < 0.002,
      f"{a_mid:.3f} vs {np.pi * 16:.3f} mm² (Volumen/Länge wäre {abs(_m.volume) / 72.0:.1f})")
check("Schraube: Querschnitt im Kopf (±0,2 %)", abs(a_head / (np.pi * 64) - 1) < 0.002, f"{a_head:.3f} vs {np.pi * 64:.3f} mm²")
check("Schnittfläche: Ebene außerhalb des Netzes = 0", S.plane_section_area(_m, (0, 0, 1), 100.0) == 0.0)

# 3) Schraubenvorspannung: freie Schraube (unten gelagert) muss KÜRZER werden
bolt = G.import_shapes(_CylG(4, 40, align=(_AlG.CENTER, _AlG.CENTER, _AlG.MIN)))
vox_b, pb = G.voxelize(bolt, 40)
r = gsolve(bolt, vox_b, pb, [G.bc("support", "Fest", "", G.faces(bolt, G.plane_at(2, 0.0))),
                             G.bc("force", "Schraubenvorspannung", 10000.0, G.faces(bolt, G.cylinder_r(4.0)))])
u = r["displacements"]; top = vox_b.points[:, 2] > vox_b.points[:, 2].max() - 1e-3
uz = u[top, 2].mean()
check("Vorspannung: Schraube wird kürzer", uz < 0, f"u_z oben = {uz:.4e} mm")
eps_expected = -10000.0 / (np.pi * 16) / 210000.0 * 40
check("Vorspannung: Größenordnung", 0.5 < uz / eps_expected < 2.0, f"erwartet ~{eps_expected:.3e} mm")

# 4) Baugruppe (zwei Bauteile, Verbund-Kontakt wie im GUI): das zweite Bauteil darf keine Steifigkeit verlieren –
#    gleiche Durchbiegung wie dasselbe Gesamtvolumen als EIN Bauteil (vorher Fehler: Randzellen des 2. Teils „außen“)
two = G.import_shapes([_BoxG(50, 10, 10, align=_MIN), _BoxG(50, 10, 10, align=_MIN).moved(_LocG((50, 0, 0)))])
one = G.import_shapes(_BoxG(100, 10, 10, align=_MIN))
vox2, p2 = G.voxelize(two, 50)
vox1, p1 = G.voxelize(one, 50)
r_two = gsolve(two, vox2, p2, [G.bc("support", "Fest", "", G.faces(two, G.plane_at(0, 0.0))),
                               G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -100.0, 0], G.faces(two, G.plane_at(0, 100.0)))],
               contacts=[{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.5 * p2}])
r_one = gsolve(one, vox1, p1, [G.bc("support", "Fest", "", G.faces(one, G.plane_at(0, 0.0))),
                               G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -100.0, 0], G.faces(one, G.plane_at(0, 100.0)))])
d = lambda r: r["displacements"][:, 1].min()
check("Baugruppe (Verbund) == ein Bauteil (±1 %)", abs(d(r_two) / d(r_one) - 1) < 0.01, f"{d(r_two):.5f} vs {d(r_one):.5f}")

# 5) Ohne Lager → Nicht-Konvergenz bzw. Zusammenbruch melden statt stiller Unsinn
# SK1: die Starrkörperprüfung bricht jetzt schon vor dem PCG mit Meldung in Worten ab (strenger als vorher)
try:
    r = gsolve(bar, vox, p, [G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -100.0, 0], G.faces(bar, G.plane_at(0, 50.0)))])
    check("Ungelagert: nicht als konvergiert gemeldet", not r["converged"], f"iters={r['iterations']}")
except ValueError as e_:
    check("Ungelagert: Abbruch mit Meldung „nicht ausreichend gehalten“ (SK1)", "nicht ausreichend gehalten" in str(e_), str(e_)[:120])

ok_feat = ok


# ------------------------------------------------ Lager & Verschiebungsvorgaben (Stab 60 x 10 x 10)
E, nu, L, a = 210000.0, 0.3, 60.0, 10.0
box = G.import_shapes(_BoxG(L, a, a, align=_MIN))
vox, p = G.voxelize(box, 30)
def fb(ax, v):
    return G.faces(box, G.plane_at(ax, v))
sym = [G.bc("support", "Gleitend", "", fb(0, 0)), G.bc("support", "Gleitend", "", fb(1, 0)),
       G.bc("support", "Gleitend", "", fb(2, 0))]
ok = ok_feat
def run(mod, bcs, cut=True):
    return G.solve(box, vox, p, bcs, material={"E": E, "nu": nu}, solver_module=mod)
pts = vox.points
end = pts[:, 0] > L - 1e-3
# A) Zugstab mit 3 Symmetrie-Gleitlagern: exakt u_x(L) = F L / (E A), u_y(a) = -nu * F/(E A) * a
F = 21000.0
bcA = sym + [G.bc("force", "Kraft Vektor X,Y,Z (N)", [F, 0, 0], fb(0, L))]
rA = run(NEW, bcA); u = rA["displacements"]
ux_ana = F * L / (E * a * a); uy_ana = -nu * F / (E * a * a) * a
check("Zugstab u_x(L)", abs(u[end, 0].mean() / ux_ana - 1) < 0.02, f"{u[end,0].mean():.6f} vs {ux_ana:.6f} mm, Iter {rA['iterations']}")
top = pts[:, 1] > a - 1e-3
check("Zugstab Querkontraktion u_y", abs(u[top, 1].mean() / uy_ana - 1) < 0.05, f"{u[top,1].mean():.6f} vs {uy_ana:.6f} mm")
check("Gleitlager: u_x=0 auf x=0", np.abs(u[pts[:, 0] < 1e-3, 0]).max() < 1e-12, f"max |u_x| = {np.abs(u[pts[:,0]<1e-3,0]).max():.1e}")
# B) Verschiebungsvorgabe (Vektor) am Ende, fest am Anfang
bcB = [G.bc("support", "Fest", "", fb(0, 0)), G.bc("displacement", "Verschiebung Vektor (mm)", [0.01, -0.02, 0.0], fb(0, L))]
rB = run(NEW, bcB)
uB = rB["displacements"]
check("Vorgabe Vektor exakt", np.abs(uB[end] - [0.01, -0.02, 0.0]).max() < 1e-12, f"max Abw. {np.abs(uB[end]-[0.01,-0.02,0]).max():.1e}")
mid = np.abs(pts[:, 0] - L / 2) < 1.1
check("Vorgabe Vektor: Zug im Inneren", abs(rB["nodal_stress_xx"][mid].mean() / (E * 0.01 / L) - 1) < 0.05,
      f"sigma_xx Mitte {rB['nodal_stress_xx'][mid].mean():.1f} vs ~{E*0.01/L:.1f} MPa")
# C) Verschiebungsvorgabe normal (nur Normalenrichtung gesperrt)
bcC = [G.bc("support", "Fest", "", fb(0, 0)), G.bc("displacement", "Verschiebung Normal (mm)", -0.05, fb(0, L))]
rC = run(NEW, bcC); uC = rC["displacements"]
check("Vorgabe normal exakt", np.abs(uC[end, 0] - 0.05).max() < 1e-12, f"u_x Ende = {uC[end,0].mean():.6f}")
check("Vorgabe normal: Zug im Inneren", abs(rC["nodal_stress_xx"][mid].mean() / (E * 0.05 / L) - 1) < 0.05,
      f"sigma_xx Mitte {rC['nodal_stress_xx'][mid].mean():.1f} vs ~{E*0.05/L:.1f} MPa")
# D) Starrkörperverschiebung 100 mm zusätzlich zu B): Spannungen müssen gleich bleiben (Dehnung ist
#    translationsunabhängig; vorher wurde die Verschiebung vor der Dehnungsberechnung auf float32 gekürzt, Roadmap A1)
_t = np.array([100.0, 100.0, 100.0])
bcD = [G.bc("displacement", "Verschiebung Vektor (mm)", list(_t), fb(0, 0)),
       G.bc("displacement", "Verschiebung Vektor (mm)", list(_t + [0.01, -0.02, 0.0]), fb(0, L))]
rD = run(NEW, bcD)
_dvm = np.abs(rD["nodal_stress_vm"] - rB["nodal_stress_vm"]).max()
_dxx = np.abs(rD["stress_xx"] - rB["stress_xx"]).max()
_ref = float(np.max(rB["nodal_stress_vm"]))
check("Starrkörperverschiebung 100 mm: Spannungen unverändert", max(_dvm, _dxx) < 1e-3 * _ref,
      f"max Abw. Knoten {_dvm:.2e} / Zelle {_dxx:.2e} MPa bei max {_ref:.1f} MPa")

# ------------------------------------------------ Lochplatte (Kirsch): keine Treppen-Kerbspitzen
# 100x100x1 mm, Loch D10, sigma_0 = 10 MPa (Viertelmodell mit Symmetrie). Theorie (Heywood): sigma_xx max ~30.3, min ~-0.6
from physics.field_mapping import VoxelFieldMapper
_R, _W, _T, _S0 = 5.0, 50.0, 1.0, 10.0
_plate = G.import_shapes(_BoxG(_W, _W, _T, align=_MIN) - _CylG(_R, 3 * _T))
_cad = _plate[0]["mesh"]
_vox, _p = G.voxelize(_plate, 200)
_bcs = [G.bc("support", "Gleitend", "", G.faces(_plate, G.plane_at(0, 0.0))),
        G.bc("support", "Gleitend", "", G.faces(_plate, G.plane_at(1, 0.0))),
        G.bc("support", "Gleitend", "", G.faces(_plate, G.plane_at(2, 0.0))),
        G.bc("force", "Kraft Vektor X,Y,Z (N)", [_S0 * _W * _T, 0, 0], G.faces(_plate, G.plane_at(0, _W)))]
_r = G.solve(_plate, _vox, _p, _bcs, material={"E": 210000.0, "nu": 0.3}, solver_module=NEW)
_cc = _cad.cell_centers().points
_near = _cad.extract_cells(np.where(np.hypot(_cc[:, 0], _cc[:, 1]) < 3 * _R)[0]).extract_surface().triangulate().subdivide_adaptive(max_edge_len=_p)
_sxx = VoxelFieldMapper(_vox).interpolate(_near.points, {"s": _r["nodal_stress_xx"]})["s"]
check("Lochplatte: max sigma_xx ~30 MPa (keine Kerbspitze)", 29.0 < np.nanmax(_sxx) < 31.0, f"max {np.nanmax(_sxx):.2f} MPa, Iter {_r['iterations']}")
_th = np.radians(np.linspace(60, 90, 241))
_arc = VoxelFieldMapper(_vox).interpolate(np.stack([_R * np.cos(_th), _R * np.sin(_th), np.full_like(_th, 0.5)], axis=1), {"s": _r["nodal_stress_xx"]})["s"]
check("Lochplatte: Maximum am Scheitel (keine Spitzen daneben)", np.nanmax(_arc) - _arc[-1] < 0.3, f"max {np.nanmax(_arc):.2f} / Scheitel {_arc[-1]:.2f} MPa")
check("Lochplatte: min sigma_xx ~-0.6 MPa (keine Kerbspitze)", -1.5 < np.nanmin(_sxx) < 0.0, f"min {np.nanmin(_sxx):.2f} MPa")
check("Lochplatte: schnelle Konvergenz", _r["converged"] and _r["iterations"] < 60, f"{_r['iterations']} Iterationen")

# ------------------------------------------------ Ab v3.10.0: Rechenweg wie im GUI (tests/gui_like.py): STEP-Import,
# echte B-Rep-Flächen, Cut-Cells, CAD-Netz – die Ergebnisse sind dieselben wie bei einer Rechnung im Programm.
import gui_like as G
from build123d import Box as _BoxG, Cylinder as _CylG, Align as _AlG, Location as _LocG
_loads = []
_orig_stc = NEW.WarpSolver._surface_traction_consistent
def _spy_stc(self, bc, fn, orient=True):
    f_, a_ = _orig_stc(self, bc, fn, orient)
    _loads.append((bc.get("subtype", ""), f_.copy()))
    return f_, a_
NEW.WarpSolver._surface_traction_consistent = _spy_stc
def _load_of(subtype):
    return sum(f_ for st, f_ in _loads if subtype in st)
_STRESS = ["nodal_stress_xx", "nodal_stress_yy", "nodal_stress_zz", "nodal_stress_xy"]

# ------------------------------------------------ Zylinderlager (Roadmap I4.2): ganzes dickwandiges Rohr mit Innendruck,
# ohne Symmetrieebenen. Innenfläche nur tangential gesperrt (verhindert Drehen und Verschieben quer), Stirnfläche z = 0
# gleitend (axial) → Lamé mit offenen Enden exakt: σθ(ri) = p (ro²+ri²)/(ro²−ri²), σθ(ro) = 2 p ri²/(ro²−ri²), σz = 0
_ri, _ro, _Lt, _p = 10.0, 20.0, 20.0, 100.0
_tube = G.import_shapes(_CylG(_ro, _Lt, align=(_AlG.CENTER, _AlG.CENTER, _AlG.MIN))
                        - _CylG(_ri, _Lt, align=(_AlG.CENTER, _AlG.CENTER, _AlG.MIN)))
_vt, _pt = G.voxelize(_tube, 80)
_inner = G.faces(_tube, G.cylinder_r(_ri))
_end = G.faces(_tube, G.plane_at(2, 0.0))
_load_p = G.bc("force", "Druck", _p, _inner)
_rt = G.solve(_tube, _vt, _pt, [G.bc("support", "Zylindrisch", "", _inner, cyl_lock=["tangential"]),
                                G.bc("support", "Gleitend", "", _end), _load_p], solver_module=NEW)
# Referenz mit dem bewährten Lager: Symmetrieebenen x = 0 und y = 0 (Ebenen durch das ganze Rohr, als Hilfsflächen –
# im GUI entspräche das einem Viertelmodell). Einzelpunkte streuen in beiden Varianten gleich (Randzellen-Rauschen,
# außen bis ±11 % an 5°-Versätzen, Doku 33) – geprüft wird der Mittelwert über den Umfang gegen Lamé und die Referenz.
_rq = G.solve(_tube, _vt, _pt, [
    {"type": "support", "subtype": "Gleitend", "face_mesh": pv.Box(bounds=(-0.01, 0.01, -_ro - 1, _ro + 1, -1, _Lt + 1)), "faces": [Face2((-1, 0, 0))]},
    {"type": "support", "subtype": "Gleitend", "face_mesh": pv.Box(bounds=(-_ro - 1, _ro + 1, -0.01, 0.01, -1, _Lt + 1)), "faces": [Face2((0, -1, 0))]},
    G.bc("support", "Gleitend", "", _end), _load_p], solver_module=NEW)
_k = (_ro ** 2 - _ri ** 2)
_sth_i, _sth_o = _p * (_ro ** 2 + _ri ** 2) / _k, 2 * _p * _ri ** 2 / _k
_mt = VoxelFieldMapper(_vt)
def _hoop(res_, r, phi):
    q = np.stack([r * np.cos(phi), r * np.sin(phi), np.full_like(phi, _Lt / 2)], axis=1)
    v = _mt.interpolate(q, {n: res_[n] for n in _STRESS})
    t = np.stack([-np.sin(phi), np.cos(phi)], axis=1)
    return (t[:, 0] ** 2 * v["nodal_stress_xx"] + t[:, 1] ** 2 * v["nodal_stress_yy"]
            + 2 * t[:, 0] * t[:, 1] * v["nodal_stress_xy"]), v["nodal_stress_zz"]
_phi_all = np.radians(np.arange(2.5, 360, 5.0))
_phi_q = _phi_all[_phi_all < np.pi / 2]
for _lab, _r0, _s0 in (("innen", _ri, _sth_i), ("aussen", _ro, _sth_o)):
    _h, _z = _hoop(_rt, _r0, _phi_all)
    _hq, _ = _hoop(_rq, _r0, _phi_q)
    _d, _dq = 100 * (np.nanmean(_h) / _s0 - 1), 100 * (np.nanmean(_hq) / _s0 - 1)
    check(f"Zylinderlager Rohr: sigma_theta {_lab} (Lame, Mittel ueber 72 Punkte) +-3 % und mindestens so gut wie Symmetrieebenen",
          abs(_d) < 3.0 and abs(_d) <= abs(_dq) + 0.5,
          f"{np.nanmean(_h):.1f} (Soll {_s0:.1f}) MPa = {_d:+.2f} %, Referenz Symmetrieebenen {_dq:+.2f} %, "
          f"Einzelwerte {np.nanmin(_h):.1f} bis {np.nanmax(_h):.1f}")
    check(f"Zylinderlager Rohr: sigma_z ~ 0 {_lab} (offene Enden)", np.nanmax(np.abs(_z)) < 0.03 * _sth_i,
          f"max |sigma_z| {np.nanmax(np.abs(_z)):.2f} MPa")
_ut = _rt["displacements"]
_pp = _vt.points.astype(np.float64)
_R = np.maximum(np.hypot(_pp[:, 0], _pp[:, 1]), 1e-9)
_uth = (-_pp[:, 1] * _ut[:, 0] + _pp[:, 0] * _ut[:, 1]) / _R
_ur = (_pp[:, 0] * _ut[:, 0] + _pp[:, 1] * _ut[:, 1]) / _R
_rot = float(np.mean(_uth / _R))
check("Zylinderlager Rohr: keine Drehung und keine Querverschiebung, radial frei",
      abs(_rot) < 1e-6 and np.abs(_ut[:, :2].mean(axis=0)).max() < 1e-4 * _ur.max() and np.mean(np.abs(_uth)) < 1e-2 * np.mean(_ur)
      and _ur.max() > 0, f"Drehung {_rot:.1e} rad, mittel |u_theta| {np.mean(np.abs(_uth)):.1e} / u_r {np.mean(_ur):.2e} mm")
check("Zylinderlager Rohr: konvergiert", _rt["converged"], f"{_rt['iterations']} Iterationen")

# ------------------------------------------------ Lagerlast (Roadmap I4.3): Lasche 60 x 40 x 10 mit Bohrung r = 5 bei
# (20, 20), fest bei x = 60, Bolzen zieht mit F = 1000 N in −x. Erwartet: Resultierende exakt F, nur die belastete
# Hälfte trägt, Schwerpunkt der x-Kraft bei R·8/(3π) vor der Bohrungsmitte (cos-Verteilung; gleichmäßig wäre R·π/4)
_Rb, _Fb = 5.0, 1000.0
_lug = G.import_shapes(_BoxG(60, 40, 10, align=(_AlG.MIN, _AlG.MIN, _AlG.MIN)) - _CylG(_Rb, 30).moved(_LocG((20, 20, 5))))
_vl, _pl = G.voxelize(_lug, 120)
_loads.clear()
_rl = G.solve(_lug, _vl, _pl, [G.bc("support", "Fest", "", G.faces(_lug, G.plane_at(0, 60.0))),
                               G.bc("force", "Lagerlast", [-_Fb, 0.0, 0.0], G.faces(_lug, G.cylinder_r(_Rb)))], solver_module=NEW)
_fl = _load_of("Lagerlast")
_fs = _fl.sum(axis=0)
check("Lagerlast: Resultierende = F", abs(_fs[0] + _Fb) < 1e-6 * _Fb and np.abs(_fs[1:]).max() < 1e-3 * _Fb,
      f"({_fs[0]:.4f}, {_fs[1]:.2e}, {_fs[2]:.2e}) N")
_pts = _vl.points.astype(np.float64)
_fm = np.linalg.norm(_fl, axis=1)
check("Lagerlast: nur die belastete Hälfte (x < Bohrungsmitte) trägt", _fm[_pts[:, 0] > 20 + 0.6 * _pl].sum() < 0.01 * _fm.sum(),
      f"Anteil andere Hälfte {_fm[_pts[:, 0] > 20 + 0.6 * _pl].sum() / _fm.sum():.2e}")
_xc = float(np.sum(-_fl[:, 0] * (_pts[:, 0] - 20)) / np.sum(-_fl[:, 0]))
# Schwerpunkt gewichtet mit f_x = p cos θ dA: x̄ = R ∫p cos²θ / ∫p cos θ … für p ∝ cos θ: R·8/(3π); gleichmäßig: R·π/4
check("Lagerlast: cos-Verteilung (Schwerpunkt R·8/(3pi) vor der Mitte, ±3 %)", abs(-_xc / (_Rb * 8 / (3 * np.pi)) - 1) < 0.03,
      f"{-_xc:.3f} mm (cos: {_Rb * 8 / (3 * np.pi):.3f}, gleichmäßig wäre {_Rb * np.pi / 4:.3f})")
check("Lagerlast: konvergiert", _rl["converged"], f"{_rl['iterations']} Iterationen")

# ------------------------------------------------ Remote-Last (Roadmap I4.5): Kragbalken 100 x 10 x 10, fest bei x = 0,
# F = 100 N in −y am Punkt (150, 5, 5) = 50 mm hinter dem Ende, auf die Endfläche verteilt. Statisch gleichwertig:
# Resultierende F, Moment um die Einspannung (150, 0, 0) × F; Biegespannung bei x = 50: M = F·100 mm → σ = M/W = 60 MPa
_Lr = 100.0
_beam = G.import_shapes(_BoxG(_Lr, 10, 10, align=(_AlG.MIN, _AlG.MIN, _AlG.MIN)))
_vr, _prr = G.voxelize(_beam, 200)
_loads.clear()
_rr = G.solve(_beam, _vr, _prr, [G.bc("support", "Fest", "", G.faces(_beam, G.plane_at(0, 0.0))),
                                 G.bc("force", "Remote", [0.0, -100.0, 0.0], G.faces(_beam, G.plane_at(0, _Lr)),
                                      remote_point=[150.0, 5.0, 5.0])], solver_module=NEW)
_fr = _load_of("Remote")
_P = _vr.points.astype(np.float64)
_Mo = np.cross(_P - [0.0, 5.0, 5.0], _fr).sum(axis=0)
_Me = np.cross(np.array([150.0, 0.0, 0.0]), [0.0, -100.0, 0.0])
check("Remote: Resultierende = F", np.abs(_fr.sum(axis=0) - [0, -100.0, 0]).max() < 1e-6 * 100, f"{np.round(_fr.sum(axis=0), 6)} N")
check("Remote: Moment um die Einspannung = (X_r − x0) × F", np.abs(_Mo - _Me).max() < 1e-6 * np.abs(_Me).max(),
      f"{np.round(_Mo, 4)} vs {np.round(_Me, 4)} Nmm")
_q = np.array([[50.0, 10.0, 5.0], [50.0, 0.0, 5.0]])
_sxr = VoxelFieldMapper(_vr).interpolate(_q, {"s": _rr["nodal_stress_xx"]})["s"]
check("Remote: Biegespannung bei x = 50 (±60 MPa, ±3 %)", abs(_sxr[0] / 60.0 - 1) < 0.03 and abs(_sxr[1] / -60.0 - 1) < 0.03,
      f"oben {_sxr[0]:.2f}, unten {_sxr[1]:.2f} MPa")

# ------------------------------------------------ Schnittkräfte (Roadmap I2.2) am selben Balken: Schnitt bei x, Normale +x.
# Kraft des weggeschnittenen Teils (Wurzel, hinter dem Schnitt) auf den sichtbaren (Richtung Ende, Seite der Normale) = F; Moment um den Flächenschwerpunkt
# (50, 5, 5)… = (150 − x, 0, 0) × F → N = 0, Q = 100 N, M_b = 100·(150 − x) Nmm, M_t = 0 (±1 %)
from src.postprocessing.section_forces import section_forces
_mr = VoxelFieldMapper(_vr)
for _xs in (25.0, 50.0, 75.0):
    _sf = section_forces(_beam[0]["mesh"], [1, 0, 0], [_xs, 5, 5], _prr, _mr, _rr, voxel_points=_vr.points)
    _Mexp = 100.0 * (150.0 - _xs)
    check(f"Schnittkräfte x = {_xs:g}: N = 0, Q = 100 N, M_b = F·(150 − x), M_t = 0 (±1 %)",
          _sf is not None and _sf["method"] == "gleichgewicht" and abs(_sf["N"]) < 0.01 * 100 and abs(_sf["Q"] / 100.0 - 1) < 0.01
          and abs(_sf["M_b"] / _Mexp - 1) < 0.01 and abs(_sf["M_t"]) < 0.01 * _Mexp and _sf["F"][1] > 0,
          f"A {_sf['area']:.2f} mm², N {_sf['N']:.3f}, Q {_sf['Q']:.3f} N, M_b {_sf['M_b']:.1f} (Soll {_Mexp:.0f}), "
          f"M_t {_sf['M_t']:.2f} Nmm; Kontrolle Spannungsintegral Q {np.linalg.norm(_sf['F_stress'][1:]):.2f} N" if _sf else "keine Schnittfläche")
# ------------------------------------------------ Punkt- und Kantenlast (Roadmap I4.1): Platte 60 x 60 x 10, unten fest,
# 1000 N nach unten auf der Deckfläche – als Punktlast in der Mitte bzw. als Kantenlast auf der Kante x = 60.
# Erwartet: Resultierende exakt, Last nur im Umkreis R = 2,5 Voxel, belastete Fläche ≈ π R² bzw. ≈ L·R (Streifen)
_pl_parts = G.import_shapes(_BoxG(60, 60, 10, align=_MIN))
_vpl, _ppl = G.voxelize(_pl_parts, 60)
_top = G.faces(_pl_parts, G.plane_at(2, 10.0))
_Rl = NEW.LOAD_SPREAD_VOXELS * _ppl
_P = _vpl.points.astype(np.float64)
for _kind, _extra in (("Punktlast", {"load_point": [30.0, 30.0, 10.0]}),
                      ("Kantenlast", {"load_edge": [[60.0, 0.0, 10.0], [60.0, 60.0, 10.0]]})):
    _loads.clear()
    _bcl = G.bc("force", f"{_kind} Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], _top, **_extra)
    _rp = G.solve(_pl_parts, _vpl, _ppl, [G.bc("support", "Fest", "", G.faces(_pl_parts, G.plane_at(2, 0.0))), _bcl],
                  solver_module=NEW)
    _fp = _load_of(_kind)
    _on = np.linalg.norm(_fp, axis=1) > 1e-9
    if _kind == "Punktlast":
        _dist = np.linalg.norm(_P[_on] - [30.0, 30.0, 10.0], axis=1)
        _A_exp = np.pi * _Rl ** 2
    else:
        _dist = np.abs(_P[_on, 0] - 60.0)
        _A_exp = 60.0 * _Rl
    _A = float(_bcl.get("_spread_area", np.nan))          # belastete Fläche (vom Solver an der Randbedingung vermerkt)
    check(f"{_kind}: Resultierende exakt, Last nur im Umkreis R = 2,5 Voxel (+1 Voxel Ansatzfunktionen)",
          np.abs(_fp.sum(axis=0) - [0, 0, -1000.0]).max() < 1e-6 * 1000 and _dist.max() <= _Rl + 1.75 * _ppl,
          f"Summe {np.round(_fp.sum(axis=0), 6)} N, belastete Knoten bis {_dist.max():.2f} mm (R = {_Rl:.2f} mm)")
    check(f"{_kind}: belastete Fläche ≈ {'pi R²' if _kind == 'Punktlast' else 'L·R'} (±10 %)",
          np.isfinite(_A) and abs(_A / _A_exp - 1) < 0.10, f"{_A:.2f} mm² (Soll {_A_exp:.2f} mm²)")
    check(f"{_kind}: konvergiert", _rp["converged"], f"{_rp['iterations']} Iterationen")
# ------------------------------------------------ Starre Kopplung (RBE2, Roadmap I4.5b): derselbe Kragbalken wie bei der
# Remote-Last, Endfläche starr an (150, 5, 5) gekoppelt, F = 100 N in −y. Erwartet: Endfläche bewegt sich exakt als
# starrer Körper, die Kopplung überträgt F und Moment 0 um den Referenzpunkt, Biegespannung bei x = 50 wie bei RBE3
_rk = G.solve(_beam, _vr, _prr, [G.bc("support", "Fest", "", G.faces(_beam, G.plane_at(0, 0.0))),
                                 G.bc("force", "Starre Kopplung Vektor X,Y,Z (N)", [0.0, -100.0, 0.0],
                                      G.faces(_beam, G.plane_at(0, _Lr)), remote_point=[150.0, 5.0, 5.0])],
              solver_module=NEW)
_Pk = _vr.points.astype(np.float64)
_end = np.abs(_Pk[:, 0] - _Lr) < 0.6 * _prr
_uk = _rk["displacements"][_end]
_rc = _rk["rigid_couplings"][0]
_fit = np.asarray(_rc["U"]) + np.cross(np.asarray(_rc["theta"])[None, :], _Pk[_end] - [150.0, 5.0, 5.0])
_nf = np.asarray(_rk["nodal_forces"], dtype=np.float64)[_end]
_Fk = _nf.sum(axis=0)
_Mk = np.cross(_Pk[_end] - [150.0, 5.0, 5.0], _nf).sum(axis=0)
check("Starre Kopplung: Endfläche bewegt sich als starrer Körper", np.abs(_uk - _fit).max() < 1e-9 * np.abs(_uk).max(),
      f"max Abw. {np.abs(_uk - _fit).max():.1e} mm bei |u| {np.abs(_uk).max():.4f} mm")
check("Starre Kopplung: überträgt F = 100 N und Moment 0 um den Referenzpunkt (float32-Knotenkräfte, 1e-4)",
      np.abs(_Fk - [0, -100.0, 0]).max() < 1e-4 * 100 and np.abs(_Mk).max() < 1e-4 * 100 * 150,
      f"F {np.round(_Fk, 4)} N, M {np.round(_Mk, 3)} Nmm")
_sxk = VoxelFieldMapper(_vr).interpolate(_q, {"s": _rk["nodal_stress_xx"]})["s"]
check("Starre Kopplung: Biegespannung bei x = 50 (±60 MPa, ±3 %)", abs(_sxk[0] / 60.0 - 1) < 0.03 and abs(_sxk[1] / -60.0 - 1) < 0.03,
      f"oben {_sxk[0]:.2f}, unten {_sxk[1]:.2f} MPa")
check("Starre Kopplung: konvergiert", _rk["converged"], f"{_rk['iterations']} Iterationen")
print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
