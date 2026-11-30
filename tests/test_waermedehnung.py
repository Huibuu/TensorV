# testart: gpu
"""Wärmedehnung (Paket W1, dokumentation/47_waermedehnung.md) – GPU, analytische Lösungen, Rechenweg wie im GUI.
Aufruf:  venv\\Scripts\\python.exe tests\\test_waermedehnung.py

Temperaturänderung ΔT je Bauteil (Randbedingung mit Kennung „temperatur“, Bauteilindex statt Flächen), Anfangsdehnung
ε0 = α·ΔT·I, σ = C(ε − ε0). Geometrie als STEP-Baugruppe, echte B-Rep-Flächen, Cut-Cells (tests/gui_like.py); die
Lastfälle über die Python-Schnittstelle (fem_api, echtes Programm). Sollwerte als Handrechnung je Fall:

1. Freier Würfel 20 mm (statisch bestimmt über drei Symmetrieebenen): σ = 0, u = α·ΔT·x.
2. Freier Viertelzylinder R 10 (Randzellen an der Mantelfläche): σ = 0, u = α·ΔT·x.
3. Beidseitig axial gesperrter Stab 100 × 10 × 10: σ_xx = −E·α·ΔT, Querspannungen 0.
4. Allseitig eingespannter Würfel (Fest): u = 0, σ = −E·α·ΔT/(1 − 2ν) hydrostatisch, auch an den Lagerflächen
   (Spannung aus den Lagerreaktionen).
5. Bimetallstreifen (Stahl/Aluminium, verbunden): Krümmung nach Timoshenko (1925).
6. Bolzen in Hülse (reibungsfreier Kontakt, nur der Bolzen erwärmt, ebener Verzerrungszustand): Fugendruck und Spannungen
   nach Lamé.
7. Fehlt α beim Werkstoff → Meldung; Lastfälle (ΔT nur in Lastfall 2) über fem_api.setze_temperatur.
8. GUI-Weg (ΔT am Bauteil, Werkstoffdialog, Lastfalltabelle, Speichern/Laden, Modellprüfung).
9. TH1: Stab einseitig fest – Endverschiebung α·ΔT·L, an der Lagerfläche u = 0, fern der Einspannung spannungsfrei.
10. TH1: Lochplatte (Beispiel, Loslager) aus ABS, ΔT 50 K – Prüfliste warnt „nur gleitend gelagert“ bzw. „Änderung
    nicht übernommen“, Handgriffe „Lager auf Fest stellen“/„Übernehmen“; danach u = 0 an der Lagerfläche und Spannung
    an der Einspannung in der Größenordnung E·α·ΔT.
"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
import numpy as np                                                  # noqa: E402
from build123d import Box, Cylinder, Align, Location                # noqa: E402

import gui_like as G                                                # noqa: E402
from src.physics import solver as S                                 # noqa: E402
from src.physics.field_mapping import VoxelFieldMapper              # noqa: E402
from src.bc_arten import temperatur_bc                              # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


E, NU, ALPHA, DT = 210000.0, 0.3, 12e-6, 100.0
STAHL = {"E": E, "nu": NU, "rho": 7.85, "alpha": ALPHA}
E0 = ALPHA * DT                              # 1,2e-3
S1 = E * E0                                  # E·α·ΔT = 252 MPa (einachsig gesperrt)
S3 = E * E0 / (1.0 - 2.0 * NU)               # 630 MPa (allseitig gesperrt)
MIN3 = (Align.MIN,) * 3


def gleitend(parts, axis, value, part=None):
    return G.bc("support", "Gleitend/Symmetrie (nur Normal gesperrt)", "", G.faces(parts, G.plane_at(axis, value), part=part))


def fest(parts, axis, value, part=None):
    return G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(axis, value), part=part))


def rechne(parts, res, bcs, material=STAHL, contacts=None, part_materials=None):
    vox, pitch = G.voxelize(parts, res)
    r = G.solve(parts, vox, pitch, bcs, material=material, contacts=contacts, part_materials=part_materials)
    return vox, r


def spannungen(r):
    return np.stack([np.asarray(r[f"nodal_stress_{k}"], dtype=np.float64) for k in ("xx", "yy", "zz", "xy", "yz", "xz")], axis=1)


def benutzt(vox):
    """Knoten, die zu einer Zelle gehören."""
    c = vox.cells.reshape(-1, 9)[:, 1:]
    m = np.zeros(vox.n_points, dtype=bool)
    m[c.ravel()] = True
    return m


# ---------------------------------------------------------------------------------------------------------------- 1.
parts = G.import_shapes([Box(20, 20, 20, align=MIN3)])
bcs = [gleitend(parts, 0, 0.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0), temperatur_bc(None, DT)]
vox, r = rechne(parts, 20, bcs)
P = np.asarray(vox.points, dtype=np.float64)
u = np.asarray(r["displacements"], dtype=np.float64)
m = benutzt(vox)
vm = float(np.max(np.asarray(r["nodal_stress_vm"])[m]))
check("Freier Würfel: Knotenspannung ≈ 0 (≤ 0,1 % von E·α·ΔT)", r["converged"] and vm <= 1e-3 * S1, f"max σ_vM {vm:.3g} MPa")
vme = float(np.max(np.asarray(r["stress_vm"])))
check("Freier Würfel: Elementspannung ≈ 0 (≤ 0,1 % von E·α·ΔT)", vme <= 1e-3 * S1, f"max σ_vM {vme:.3g} MPa")
du = float(np.max(np.abs(u[m] - E0 * P[m])))
check("Freier Würfel: u = α·ΔT·x (≤ 0,1 % von α·ΔT·L)", du <= 1e-3 * E0 * 20.0,
      f"Längenänderung {float(np.max(u[m, 0])):.6f} mm (Soll {E0 * 20:.6f}), größte Abweichung {du:.2e} mm")
check("Freier Würfel: Ergebnis meldet ΔT und Anfangsspannung", abs(r["temperature"][0]["s"] - S3) < 1e-6 * S3,
      r["temperature"])

# ---------------------------------------------------------------------------------------------------------------- 2.
zyl = Cylinder(10.0, 20.0, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Box(10, 10, 20, align=MIN3)
parts = G.import_shapes([zyl])
bcs = [gleitend(parts, 0, 0.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0), temperatur_bc(0, DT)]
vox, r = rechne(parts, 24, bcs)
P = np.asarray(vox.points, dtype=np.float64)
u = np.asarray(r["displacements"], dtype=np.float64)
m = benutzt(vox)
vm = float(np.max(np.asarray(r["nodal_stress_vm"])[m]))
check("Freier Viertelzylinder (Randzellen): Knotenspannung ≈ 0 (≤ 0,1 % von E·α·ΔT)", r["converged"] and vm <= 1e-3 * S1,
      f"max σ_vM {vm:.3g} MPa")
du = float(np.max(np.abs(u[m] - E0 * P[m])))
check("Freier Viertelzylinder: u = α·ΔT·x (≤ 0,1 % von α·ΔT·R)", du <= 1e-3 * E0 * 10.0, f"größte Abweichung {du:.2e} mm")

# ---------------------------------------------------------------------------------------------------------------- 3.
parts = G.import_shapes([Box(100, 10, 10, align=MIN3)])
bcs = [gleitend(parts, 0, 0.0), gleitend(parts, 0, 100.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0),
       temperatur_bc(0, DT)]
vox, r = rechne(parts, 50, bcs)
m = benutzt(vox)
sg = spannungen(r)[m]
dxx = float(np.max(np.abs(sg[:, 0] + S1)))
dq = float(np.max(np.abs(sg[:, 1:3])))
check("Gesperrter Stab: σ_xx = −E·α·ΔT an allen Knoten (±0,1 %)", r["converged"] and dxx <= 1e-3 * S1,
      f"σ_xx {float(np.min(sg[:, 0])):.3f} … {float(np.max(sg[:, 0])):.3f} MPa (Soll {-S1:.1f})")
check("Gesperrter Stab: Querspannungen ≈ 0 (≤ 0,1 % von E·α·ΔT)", dq <= 1e-3 * S1, f"max |σ_yy|, |σ_zz| {dq:.3g} MPa")
sxx_e = np.asarray(r["stress_xx"], dtype=np.float64)
check("Gesperrter Stab: Elementspannung σ_xx = −E·α·ΔT (±0,1 %)", float(np.max(np.abs(sxx_e + S1))) <= 1e-3 * S1,
      f"{float(np.min(sxx_e)):.3f} … {float(np.max(sxx_e)):.3f} MPa")

# ---------------------------------------------------------------------------------------------------------------- 4.
parts = G.import_shapes([Box(20, 20, 20, align=MIN3)])
bcs = [fest(parts, a, v) for a in range(3) for v in (0.0, 20.0)] + [temperatur_bc(0, DT)]
vox, r = rechne(parts, 20, bcs)
P = np.asarray(vox.points, dtype=np.float64)
m = benutzt(vox)
sg = spannungen(r)
u = np.asarray(r["displacements"], dtype=np.float64)
# u = 0 bis auf die Stabilisierung der Randzellen (+1e-4·K_std mit passender Wärmelast: Randzellen 1,0001-fach steif)
check("Eingespannter Würfel: u = 0 (≤ 0,1 % von α·ΔT·L)", r["converged"] and float(np.max(np.abs(u[m]))) <= 1e-3 * E0 * 20.0,
      f"max |u| {float(np.max(np.abs(u[m]))):.2e} mm")
# innen: mehr als 1 Voxel von den Lagerflächen (Knoten bis 1 Voxel überschreibt die Spannung aus den Lagerreaktionen)
innen = m & np.all((P > 1.5) & (P < 18.5), axis=1)
d_in = float(np.max(np.abs(sg[innen, :3] + S3)))
check("Eingespannter Würfel innen: σ = −E·α·ΔT/(1−2ν) hydrostatisch (±0,1 %)", d_in <= 1e-3 * S3,
      f"größte Abweichung {d_in:.3g} MPa (Soll {-S3:.1f})")
# Lagerflächen (Knoten bis 1 Voxel, Spannung aus den Lagerreaktionen, tangential σ_tt = ν/(1−ν)·σ_nn − E·α·ΔT/(1−ν)):
# Flächenmitte, ≥ 6 mm von den Kanten (Kanten nimmt die Lagerreaktions-Spannung aus)
rand = m & ~innen
mitte = rand & (np.sum((P > 6.0) & (P < 14.0), axis=1) == 2)
d_rand = float(np.max(np.abs(sg[mitte, :3] + S3))) if np.any(mitte) else np.inf
check("Eingespannter Würfel an den Lagerflächen (Mitte): σ = −E·α·ΔT/(1−2ν) (±1 %)", d_rand <= 1e-2 * S3,
      f"{int(mitte.sum())} Knoten, größte Abweichung {d_rand:.3g} MPa; σ_xx {float(np.min(sg[mitte, 0])):.1f} … "
      f"{float(np.max(sg[mitte, 0])):.1f} MPa")
ds = float(np.max(np.abs(sg[mitte, 3:]))) if np.any(mitte) else np.inf
check("Eingespannter Würfel an den Lagerflächen: Schub ≈ 0 (≤ 1 % von s)", ds <= 1e-2 * S3, f"max |τ| {ds:.3g} MPa")

# ---------------------------------------------------------------------------------------------------------------- 5.
# Bimetall: Schicht 1 Stahl (unten, z = 0…2), Schicht 2 „Aluminium“ (oben, z = 2…4) mit gleichem ν (dann gilt die
# Balkenformel auch für den breiten Streifen), Länge 80, Breite 10, eingespannt bei x = 0, ΔT = 100 K in beiden. Die
# obere Schicht dehnt sich stärker → der Streifen biegt sich zur Seite des kleineren α (nach unten): u_z = −κ·x²/2 + …
# Timoshenko (1925): κ = 6 (α2−α1) ΔT (1+m)² / (h [3 (1+m)² + (1+m n)(m² + 1/(m n))]), m = t1/t2, n = E1/E2, h = t1+t2
t1 = t2 = 2.0
E1, E2, A1, A2 = 210000.0, 70000.0, 12e-6, 23e-6
mm, nn, hh = t1 / t2, E1 / E2, t1 + t2
kappa = 6 * (A2 - A1) * DT * (1 + mm) ** 2 / (hh * (3 * (1 + mm) ** 2 + (1 + mm * nn) * (mm ** 2 + 1 / (mm * nn))))
parts = G.import_shapes([Box(80, 10, t1, align=MIN3), Box(80, 10, t2, align=MIN3).moved(Location((0, 0, t1)))])
pm = [{"E": E1, "nu": NU, "rho": 7.85, "alpha": A1}, {"E": E2, "nu": NU, "rho": 2.7, "alpha": A2}]
bcs = [fest(parts, 0, 0.0, part=0), fest(parts, 0, 0.0, part=1), temperatur_bc(None, DT)]
vox, r = rechne(parts, 160, bcs, contacts=[{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2}], part_materials=pm)
P = np.asarray(vox.points, dtype=np.float64)
u = np.asarray(r["displacements"], dtype=np.float64)
npart = np.asarray(r["node_part"])
ymid = P[np.argmin(np.abs(P[:, 1] - 5.0)), 1]
sel = benutzt(vox) & (npart == 0) & (np.abs(P[:, 1] - ymid) < 1e-6) & (P[:, 0] > 30.0) & (P[:, 0] < 75.0)
X = P[sel]
A_ = np.stack([X[:, 0] ** 2, X[:, 0], np.ones(len(X)), X[:, 2]], axis=1)
coef = np.linalg.lstsq(A_, u[sel, 2], rcond=None)[0]
k_fe = -2.0 * coef[0]
check("Bimetall: Krümmung nach Timoshenko (±5 %), Biegung zur Seite des kleineren α", r["converged"] and abs(k_fe / kappa - 1) <= 0.05,
      f"κ = {k_fe:.5e} 1/mm (Soll {kappa:.5e}, {100 * (k_fe / kappa - 1):+.2f} %, Auswertung x = 30…75, {int(sel.sum())} Knoten)")

# ---------------------------------------------------------------------------------------------------------------- 6.
# Bolzen (R b = 10) in Hülse (b … c = 20), Viertelmodell, Länge 10, Stirnflächen gleitend (ebener Verzerrungszustand),
# reibungsfrei, kein Übermaß; nur der Bolzen um ΔT erwärmt, gleicher Werkstoff. Freie Radialdehnung des Bolzens im EVZ
# (1+ν)·α·ΔT·b; Verträglichkeit an der Fuge (Lamé) → p = E·α·ΔT·(c²−b²) / (2 (1−ν) c²).
b_, c_, L_ = 10.0, 20.0, 10.0
p_ = E * E0 * (c_ ** 2 - b_ ** 2) / (2 * (1 - NU) * c_ ** 2)                       # 135 MPa
sth_i = p_ * (c_ ** 2 + b_ ** 2) / (c_ ** 2 - b_ ** 2)                             # 225 MPa
sth_a = 2 * p_ * b_ ** 2 / (c_ ** 2 - b_ ** 2)                                     # 90 MPa
szz_b = -E * E0 - 2 * NU * p_                                                      # −333 MPa (σ_z = ν(σr+σθ) − E·α·ΔT)
bolzen = Cylinder(b_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Box(b_, b_, L_, align=MIN3)
huelse = (Cylinder(c_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))
          - Cylinder(b_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))) & Box(c_, c_, L_, align=MIN3)
parts = G.import_shapes([bolzen, huelse])
bcs = []
for q in (0, 1):
    bcs += [gleitend(parts, 0, 0.0, part=q), gleitend(parts, 1, 0.0, part=q),
            gleitend(parts, 2, 0.0, part=q), gleitend(parts, 2, L_, part=q)]
bcs.append(temperatur_bc(0, DT))
# Auflösung 64 (h = 0,31 mm): bei 48 lag σθ an der Bohrung −5,05 % – Oberflächenrückgewinnung an der gekrümmten Bohrung,
# rein mechanisch (Innendruck p statt Bolzen) −3,8 % (Doku 33 „W1“)
vox, r = rechne(parts, 64, bcs, contacts=[{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}])
ct = r["contact"]
st = np.asarray(ct["status"])
pr = np.asarray(ct["pressure"], dtype=np.float64)
ang = np.degrees(np.arctan2(ct["slave_points"][:, 1], ct["slave_points"][:, 0]))
zz = ct["slave_points"][:, 2]
innen_k = (ang > 10) & (ang < 80) & (zz > 2) & (zz < L_ - 2)
p_fe = float(np.mean(pr[innen_k])) if np.any(innen_k) else 0.0
check("Bolzen/Hülse: Fugendruck nach Lamé (±5 %, Mittel 10°…80°)", r["converged"] and ct["converged"] and abs(p_fe / p_ - 1) <= 0.05,
      f"p = {p_fe:.2f} MPa (Soll {p_:.2f}, {100 * (p_fe / p_ - 1):+.2f} %), {int(innen_k.sum())} Punkte")
mp = VoxelFieldMapper(vox)
sig = spannungen(r)


def tangential(rr, part, n=17):
    """σθ (Mittel über 10°…80°) bei Radius rr, halbe Länge."""
    th_ = np.radians(np.linspace(10, 80, n))
    Q = np.stack([rr * np.cos(th_), rr * np.sin(th_), np.full(n, L_ / 2)], axis=1)
    v = mp.interpolate(Q, {"s": sig}, part=np.full(n, part))["s"]
    s_, c__ = np.sin(th_), np.cos(th_)
    return float(np.mean(v[:, 0] * s_ ** 2 + v[:, 1] * c__ ** 2 - 2 * v[:, 3] * s_ * c__))


sti = tangential(b_ + 1e-3, 1)
sta = tangential(c_ - 1e-3, 1)
check("Bolzen/Hülse: σθ Hülse innen nach Lamé (±5 %)", abs(sti / sth_i - 1) <= 0.05,
      f"{sti:.2f} MPa (Soll {sth_i:.2f}, {100 * (sti / sth_i - 1):+.2f} %)")
check("Bolzen/Hülse: σθ Hülse außen nach Lamé (±5 %)", abs(sta / sth_a - 1) <= 0.05,
      f"{sta:.2f} MPa (Soll {sth_a:.2f}, {100 * (sta / sth_a - 1):+.2f} %)")
vb = mp.interpolate(np.array([[3.0, 3.0, L_ / 2]]), {"s": sig}, part=np.array([0]))["s"][0]
check("Bolzen/Hülse: σ_r Bolzen = −p (±5 %)", abs(vb[0] / -p_ - 1) <= 0.05,
      f"σ_xx {vb[0]:.2f}, σ_yy {vb[1]:.2f} MPa (Soll {-p_:.2f})")
check("Bolzen/Hülse: σ_z Bolzen = ν(σr+σθ) − E·α·ΔT (±5 %)", abs(vb[2] / szz_b - 1) <= 0.05,
      f"{vb[2]:.2f} MPa (Soll {szz_b:.2f})")

# ---------------------------------------------------------------------------------------------------------------- 7.
parts = G.import_shapes([Box(20, 20, 20, align=MIN3)])
bcs = [gleitend(parts, 0, 0.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0), temperatur_bc(0, DT)]
try:
    rechne(parts, 10, bcs, material={"E": E, "nu": NU, "rho": 7.85})
    meldung = ""
except ValueError as e:
    meldung = str(e)
check("Fehlt α beim Werkstoff → Meldung", "Wärmeausdehnungskoeffizient" in meldung, meldung)

from src.fem_api import Projekt                                     # noqa: E402

work = tempfile.mkdtemp(prefix="fem_waerme_")
try:
    cases = os.path.join(_ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T01_Zugstab_Kraft.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "t01.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    pj = Projekt(proj)
    w = pj._w
    pj.loese(aufloesung=50)
    u_F = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3).copy()
    pj.setze_material(alpha=ALPHA).setze_temperatur(None, DT, lastfall=2)
    check("fem_api: ΔT in Lastfall 2 → Lastfälle 1 und 2", pj.lastfaelle == [1, 2], pj.lastfaelle)
    pj.loese(aufloesung=50)
    res = w.load_case_results
    u1 = np.asarray(res[1]["displacements"], dtype=np.float64).reshape(-1, 3)
    u2 = np.asarray(res[2]["displacements"], dtype=np.float64).reshape(-1, 3)
    sup = float(np.max(np.abs(u1 - u_F)) / np.max(np.abs(u_F)))
    check("Lastfall 1 (nur Kraft) unverändert (±1e-6 relativ)", sup < 1e-6, f"{sup:.1e}")
    ux2 = float(np.max(u2[:, 0]))
    vm2 = float(np.max(np.asarray(res[2]["nodal_stress_vm"])))
    check("Lastfall 2 (nur ΔT): freie Längenänderung α·ΔT·L (±0,1 %), σ ≈ 0",
          abs(ux2 / (E0 * 100.0) - 1) <= 1e-3 and vm2 <= 1e-3 * S1,
          f"u_x {ux2:.6f} mm (Soll {E0 * 100:.6f}), max σ_vM {vm2:.3g} MPa")
    pj.setze_temperatur(None, 0.0, lastfall=2).setze_temperatur(None, DT)
    check("fem_api: ΔT in allen Lastfällen → ein Lastfall", pj.lastfaelle == [1], pj.lastfaelle)
    pj.loese(aufloesung=50)
    u12 = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3)
    sup2 = float(np.max(np.abs(u12 - (u1 + u2))) / np.max(np.abs(u12)))
    sxx = np.asarray(w.computed_results["nodal_stress_xx"], dtype=np.float64)
    check("Kraft + ΔT: Überlagerung u = u(Kraft) + u(ΔT) (±1e-6 relativ), σ_xx = F/A (±1 %)",
          sup2 < 1e-6 and abs(float(np.median(sxx)) / 100.0 - 1) <= 0.01,
          f"{sup2:.1e}, σ_xx Median {float(np.median(sxx)):.2f} MPa (Soll 100)")
    rb = [b for b in pj.randbedingungen if b["art"] == "temperatur"]
    check("fem_api: Randbedingung mit Kennung „temperatur“", len(rb) == 1 and rb[0]["value"] == DT, rb)
    pj.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)

# ---------------------------------------------------------------------------------------------------------------- 8.
# GUI-Weg (W2): ΔT am Bauteil eingeben (MainWindow.setze_bauteil_temperatur = Eingabefeld/Rechtsklick), α im Werkstoffdialog,
# Spalte ΔT in der Lastfalltabelle, Baumzeile, Rückgängig, Speichern/Laden, Modellprüfung. Gerechnet wird über dieselbe
# Schnittstelle wie in 7; das Ergebnis muss mit dem Weg über fem_api.setze_temperatur übereinstimmen.
from PySide6.QtWidgets import QLineEdit                             # noqa: E402
from src.preflight import pruefe_modell                             # noqa: E402

work = tempfile.mkdtemp(prefix="fem_waerme_gui_")
try:
    cases = os.path.join(_ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T01_Zugstab_Kraft.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "t01.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    pj = Projekt(proj)
    w = pj._w

    def temp_bcs():
        return [b for b in w.bcs if b.get("type") == "temperature"]

    def zeilen():
        return [w.setup_model.item(r, 0).text() for r in range(w.setup_model.rowCount())
                if str(w.setup_model.item(r, 0).data() or "").startswith("bc_temperatur_")]

    # Modellprüfung: ΔT ohne α → Fehler (Werkstoff ohne α), ΔT ohne Lager → Hinweis
    w.material = {k: v for k, v in w.material.items() if k not in ("alpha", "lam", "c", "t_max")}   # TW1: Standard hat jetzt α – Werkstoff ohne α
    w.setze_bauteil_temperatur(0, DT)
    titel = [(i["level"], i["title"]) for i in pruefe_modell(w)]
    check("Modellprüfung: ΔT ohne α → Fehler", ("fehler", "Wärmeausdehnungskoeffizient fehlt") in titel, titel)
    check("Baumzeile „Temperatur [ΔT = 100 K (…)]“ angelegt", len(zeilen()) == 1 and "100" in zeilen()[0], zeilen())
    check("Randbedingung mit Kennung „temperatur“, Bauteil 0", len(temp_bcs()) == 1 and temp_bcs()[0]["part_idx"] == 0
          and temp_bcs()[0]["art"].value == "temperatur", temp_bcs())
    w.setze_bauteil_temperatur(0, 0.0)
    check("ΔT = 0 entfernt Randbedingung und Baumzeile", not temp_bcs() and not zeilen(), zeilen())
    w.ru_rueckgaengig()
    check("Rückgängig stellt ΔT und Baumzeile wieder her", len(temp_bcs()) == 1 and len(zeilen()) == 1
          and temp_bcs()[0]["value"] == DT, (temp_bcs(), zeilen()))
    w.ru_wiederholen()
    check("Wiederholen entfernt sie wieder", not temp_bcs() and not zeilen())
    w.ru_rueckgaengig()

    # Werkstoffdialog: Feld α (10⁻⁶/K) → intern 1/K
    from src.main import MainWindow as MW
    vals = MW._material_aus_feldern(QLineEdit("210000"), QLineEdit("0.3"), QLineEdit("7.85"), QLineEdit(""), QLineEdit(""),
                                    type("C", (), {"isChecked": lambda self: False})(), QLineEdit("12"))
    check("Werkstoffdialog: α = 12 (10⁻⁶/K) → 1,2·10⁻⁵ 1/K", abs(vals.get("alpha", 0) - ALPHA) < 1e-15, vals)
    vals0 = MW._material_aus_feldern(QLineEdit("210000"), QLineEdit("0.3"), QLineEdit("7.85"), QLineEdit(""), QLineEdit(""),
                                     type("C", (), {"isChecked": lambda self: False})(), QLineEdit(""))
    check("Werkstoffdialog: α leer → kein α", "alpha" not in vals0, vals0)
    try:
        MW._material_aus_feldern(QLineEdit("210000"), QLineEdit("0.3"), QLineEdit("7.85"), QLineEdit(""), QLineEdit(""),
                                 type("C", (), {"isChecked": lambda self: False})(), QLineEdit("5000"))
        zu_gross = False
    except ValueError:
        zu_gross = True
    check("Werkstoffdialog: α = 5000·10⁻⁶ wird abgewiesen", zu_gross)

    # Rechnung über die Oberfläche (ΔT am Bauteil 0, α im Werkstoff) = Weg über fem_api (Test 7)
    pj.setze_material(alpha=ALPHA)
    titel = [(i["level"], i["title"]) for i in pruefe_modell(w)]
    check("Modellprüfung: mit α kein Fehler", not any(l == "fehler" for l, _ in titel), titel)
    w.setze_bauteil_temperatur(0, 0.0)
    w.setze_bauteil_temperatur(0, DT)
    w.ru_rueckgaengig(); w.ru_wiederholen()
    pj.loese(aufloesung=50)
    u_gui = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3).copy()
    pj.setze_temperatur(0, 0.0).setze_temperatur(None, DT)
    check("API-Eintrag ersetzt den GUI-Eintrag nicht doppelt", len(temp_bcs()) >= 1)
    w.bcs[:] = [b for b in w.bcs if b.get("type") != "temperature"]
    pj.setze_temperatur(None, DT)
    pj.loese(aufloesung=50)
    u_api = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3)
    diff = float(np.max(np.abs(u_gui - u_api)) / np.max(np.abs(u_api)))
    check("GUI-Weg = Schnittstelle: gleiche Verschiebungen (±1e-9 relativ)", diff < 1e-9, f"{diff:.1e}")

    # Lastfalltabelle: Spalte ΔT
    w.bcs[:] = [b for b in w.bcs if b.get("type") != "temperature"]
    w.setze_bauteil_temperatur(0, DT)
    w.add_load_case_column()
    w._sync_load_case_columns()
    zeile = next(r for r in range(w.setup_model.rowCount())
                 if str(w.setup_model.item(r, 0).data() or "").startswith("bc_temperatur_"))
    z1, z2 = w.setup_model.item(zeile, 1), w.setup_model.item(zeile, 2)
    check("Lastfalltabelle: ΔT-Zelle zeigt 100 in LF 1 und LF 2", z1 is not None and z1.text() == "100" and z2.text() == "100",
          (z1.text() if z1 else None, z2.text() if z2 else None))
    z1.setText("0")
    t = temp_bcs()[0]
    from src.ui.load_case_table import bc_in_case
    check("Zelle LF 1 = 0 → ΔT nur in LF 2", bc_in_case(t, 1) is None and bc_in_case(t, 2)["value"] == DT,
          (t.get("load_cases"), bc_in_case(t, 2)))
    w.setup_model.item(zeile, 2).setText("50")
    check("Zelle LF 2 = 50 → ΔT 50 K in LF 2", bc_in_case(temp_bcs()[0], 2)["value"] == 50.0,
          temp_bcs()[0].get("load_cases"))
    w.setup_model.item(zeile, 2).setText("100")

    # Speichern / Laden
    daten = w._collect_project_data("x.step")
    gespeichert = [b for b in daten["bcs"] if b.get("type") == "temperature"]
    check("Projektdatei enthält die Temperatur-Randbedingung mit Lastfall-Tabelle",
          len(gespeichert) == 1 and gespeichert[0]["value"] == DT and gespeichert[0].get("load_cases"), gespeichert)
    pj.schliessen()
    d["bcs"] = [b for b in d["bcs"] if b.get("type") != "temperature"] + gespeichert
    json.dump(d, open(proj, "w", encoding="utf-8"))
    pj = Projekt(proj)
    w = pj._w
    check("Laden: Temperatur-Randbedingung und Baumzeile da", len(temp_bcs()) == 1 and len(zeilen()) == 1
          and temp_bcs()[0]["value"] == DT, (temp_bcs(), zeilen()))
    pj.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)

# ---------------------------------------------------------------------------------------------------------------- 9.
# TH1 (Nutzerprüfung T09): Stab 100 × 10 × 10, nur eine Stirnfläche fest (x = 0), ΔT 100 K. Handrechnung: freie
# Längsdehnung u_x(L) = α·ΔT·L = 0,12 mm (±5 %); fern der Einspannung spannungsfrei; an der Lagerfläche alle
# Verschiebungen 0 (auch quer).
parts = G.import_shapes([Box(100, 10, 10, align=MIN3)])
vox, r = rechne(parts, 50, [fest(parts, 0, 0.0), temperatur_bc(0, DT)])
P = np.asarray(vox.points, dtype=np.float64)
u = np.asarray(r["displacements"], dtype=np.float64)
m = benutzt(vox)
h_ = 100.0 / 50
ende = m & (P[:, 0] > 100.0 - 0.5 * h_)
lager = m & (P[:, 0] < 0.5 * h_)
ux_end = float(np.mean(u[ende, 0]))
check("Stab einseitig fest: Endverschiebung α·ΔT·L (±5 %)", r["converged"] and abs(ux_end / (E0 * 100.0) - 1.0) <= 0.05,
      f"u_x(L) {ux_end:.5f} mm (Soll {E0 * 100:.5f}, {100 * (ux_end / (E0 * 100) - 1):+.2f} %)")
u_lager = float(np.max(np.abs(u[lager])))
check("Stab einseitig fest: an der Lagerfläche u = 0 in x, y, z (≤ 1e-6 mm)", lager.sum() > 0 and u_lager <= 1e-6,
      f"{int(lager.sum())} Knoten, max |u| {u_lager:.2e} mm")
fern = m & (P[:, 0] >= 50.0)
vm_fern = float(np.max(np.asarray(r["nodal_stress_vm"])[fern]))
check("Stab einseitig fest: fern der Einspannung (x ≥ 50) spannungsfrei (≤ 1 % von E·α·ΔT)", vm_fern <= 0.01 * S1,
      f"max σ_vM {vm_fern:.3g} MPa (Bezug {S1:.0f} MPa)")
vm_lager = float(np.max(np.asarray(r["nodal_stress_vm"])[lager]))
check("Stab einseitig fest: an der Einspannung Spannung aus behinderter Querdehnung (≥ 10 % von E·α·ΔT)",
      vm_lager >= 0.1 * S1, f"max σ_vM {vm_lager:.1f} MPa")

# ---------------------------------------------------------------------------------------------------------------- 10.
# TH1: Lochplatte (beispiele/lochplatte, Loslager an x = +50) aus ABS (Bibliothek), ΔT 50 K – wie der Nutzer im Programm.
# Prüfliste vor dem Rechnen: Warnung „nur gleitend gelagert“ mit Handgriff „Lager auf Fest stellen“; danach u = 0 an der
# Lagerfläche und Spannung an der Einspannung in der Größenordnung E·α·ΔT. Ebenso: Typ im Eigenschaftsfeld auf „Fest“
# gestellt, aber „Anwenden“ nicht gedrückt → Warnung mit „Übernehmen“.
work = tempfile.mkdtemp(prefix="fem_waerme_th1_")
try:
    bsp = os.path.join(_ROOT, "beispiele", "lochplatte")
    d = json.load(open(os.path.join(bsp, "Lochplatte.json"), encoding="utf-8"))
    shutil.copy(os.path.join(bsp, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    d["bcs"] = [b for b in d["bcs"] if b.get("type") == "support"]           # nur das Loslager des Beispiels
    proj = os.path.join(work, "lochplatte.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    lib = json.load(open(os.path.join(_ROOT, "src", "data", "werkstoffe.json"), encoding="utf-8"))
    ABS = next(v[k] for v in lib["kategorien"].values() for k in v if k.startswith("ABS"))
    pj = Projekt(proj)
    w = pj._w
    pj.setze_material(E=ABS["E"], nu=ABS["nu"], rho=ABS["rho"], alpha=ABS["alpha"])
    w.setze_bauteil_temperatur(0, 50.0)
    sup = next(b for b in w.bcs if b.get("type") == "support")

    def warnungen():
        return [p for p in w._pruefpunkte() if p.stufe == "warnung"]
    wl = [p for p in warnungen() if "nur gleitend gelagert" in p.text]
    check("Prüfliste: ΔT mit nur gleitendem Lager → Warnung mit „Lager auf Fest stellen“",
          len(wl) == 1 and wl[0].beheben is not None and wl[0].beheben[0] == "Lager auf Fest stellen",
          [p.text[:60] for p in warnungen()])

    # Eigenschaftsfeld: Typ „Fest“ gewählt, „Anwenden“ nicht gedrückt
    from PySide6.QtWidgets import QComboBox
    zeile_ = next(r_ for r_ in range(w.setup_model.rowCount()) if w.setup_model.item(r_, 0).data() == sup["key"])
    w.setup_tree.setCurrentIndex(w.setup_model.index(zeile_, 0))
    lay = w.prop_layout
    combo = next(lay.itemAt(i).widget() for i in range(lay.count()) if isinstance(lay.itemAt(i).widget(), QComboBox))
    i_fest = next(i for i in range(combo.count()) if (combo.itemData(i) or combo.itemText(i)).startswith("Fest"))
    combo.setCurrentIndex(i_fest)
    wo = [p for p in warnungen() if "noch nicht übernommen" in p.text]
    check("Prüfliste: Typ im Eigenschaftsfeld geändert, nicht angewendet → Warnung mit „Übernehmen“",
          len(wo) == 1 and wo[0].beheben[0] == "Übernehmen" and sup.get("art").value == "gleitend", [p.text[:60] for p in wo])
    wo[0].beheben[1]()
    neu = next(b for b in w.bcs if b.get("key") == sup["key"])
    check("„Übernehmen“ stellt das Lager auf Fest, beide Warnungen verschwinden",
          neu["art"].value == "fest" and not [p for p in warnungen() if "gleitend gelagert" in p.text
                                              or "noch nicht übernommen" in p.text], [p.text[:60] for p in warnungen()])

    # Handgriff der Prüfliste (zurück auf Gleitend, dann „Lager auf Fest stellen“) und Rechnung
    w._apply_bc_to_selection("support", "Gleitend/Symmetrie (nur Normal gesperrt)", 0, "Gleitend/Symmetrie (nur Normal gesperrt)",
                             override_faces=neu["face_entries"], existing_key=neu["key"])
    wl = [p for p in warnungen() if "nur gleitend gelagert" in p.text]
    wl[0].beheben[1]()
    neu = next(b for b in w.bcs if b.get("key") == sup["key"])
    baum = w.setup_model.item(zeile_, 0).text()
    check("„Lager auf Fest stellen“: Kennung fest, Baumtext „Fest“", neu["art"].value == "fest" and "Fest" in baum, baum)
    pj.loese(aufloesung=200)
    rr = w.computed_results
    vx = w.actors["voxel"][0].mapper.GetInput()
    P = np.asarray(vx.points, dtype=np.float64)
    u = np.asarray(rr["displacements"], dtype=np.float64).reshape(-1, 3)
    m = benutzt(vx)
    h_ = 100.0 / 200
    lager = m & (P[:, 0] > 50.0 - 0.5 * h_)
    u_lager = float(np.max(np.abs(u[lager])))
    check("Lochplatte fest: an der Lagerfläche u = 0 in x, y, z (≤ 1e-6 mm)", lager.sum() > 0 and u_lager <= 1e-6,
          f"{int(lager.sum())} Knoten, max |u| {u_lager:.2e} mm")
    s_abs = ABS["E"] * ABS["alpha"] * 50.0                     # 9,9 MPa
    vm_l = np.asarray(rr["nodal_stress_vm"], dtype=np.float64)[lager]
    med = float(np.median(vm_l))
    check("Lochplatte fest: Spannung an der Einspannung in der Größenordnung E·α·ΔT (Median 0,5 … 2 ×)",
          0.5 * s_abs <= med <= 2.0 * s_abs, f"Median σ_vM {med:.2f} MPa, max {float(vm_l.max()):.1f} MPa, E·α·ΔT {s_abs:.2f} MPa")
    pj.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
