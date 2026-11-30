# testart: gpu
"""LG1 (Befunde L2, L3, L4, Fernpunkt-Achsen, Fernpunkt-Last): Lagerungen im Rechenkern.

Rechnet wie im Programm: Projektdatei (STEP + Flächen-Kennungen) → Rapid über fem_api.Projekt (wie das Fenster) und Exact über
fem_api.praezise_rechnen; einzelne Fälle (Lastschritte, Meldung ohne Rechenpunkt) über tests/gui_like.py.

Geprüft:
  A  bc_arten: Achsensystem, Prüfung rp_achsen, Radiusstreuung, Migration, Fernpunkt-Last (Kennung, Rechenart)
  B Fest = Verschiebung (0,0,0) an der Bohrung (Rapid und Exact, ≤ 0,1 % in u und σ_max) – 
  C  Gleitend = Verschiebung Normal 0 an der Bohrung (≤ 0,1 %); Zylinder radial+tangential+axial = Fest
  D  Verschiebung mit Wert ≠ 0 an der Bohrung (Mischverfahren mit Sollwert): Starrkörper, Lastschritte, Rapid ↔ Exact
  E  Fernpunkt mit Achse (0,1,0) = Gelenk Achse y; schräge Achse 30° Rapid ↔ Exact ±1 %
  F  Migration: Ergebnisse wie v5.3.43 (≤ 0,01 %): Gelenk Achse y, Gelenk Punkt, Remote-Kraft, Starre Kopplung;
     Fernpunkt-Last starr/nachgiebig = Starre Kopplung/Remote-Kraft
  G  Gelenk Achse ohne Achse auf einer ebenen Fläche: Rapid und Exact Abbruch „Achse angeben“ (L3)
  H  Lager ohne Rechenpunkt: Meldung mit Lagername (L4)
Dauer: etwa 3 min (GPU, CalculiX einkernig).
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

T0 = time.time()
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} | {info}", flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


# ---------------------------------------------------------------------------------------------------------------- A
print("\n=== A) bc_arten ===")
from src import bc_arten as BA
from src.bc_arten import Art

for r_ in ([0, 1, 0], [1, 0, 0], [0, 0, 1], [0.3, -0.4, 0.866], [1, 1, 1]):
    for als in (0, 1, 2):
        A_ = BA.achsen_aus_richtung(r_, als)
        e_ = np.asarray(r_, float) / np.linalg.norm(r_)
        ok_ = np.allclose(A_ @ A_.T, np.eye(3), atol=1e-12) and np.linalg.det(A_) > 0 and np.allclose(A_[als], e_)
        if not ok_:
            break
check("achsen_aus_richtung: rechtwinklig, Rechtssystem, Richtung an der gewünschten Stelle (15 Fälle)", ok_)
A_ = BA.achsen_aus_richtung([0, 1, 0], 0)
check("Achse auf Modellachse y → übrige Richtungen sind Modellachsen", np.allclose(np.abs(A_), np.round(np.abs(A_))), A_.tolist())
check("fernpunkt_achsen ohne Angabe = Einheitsmatrix", np.allclose(BA.fernpunkt_achsen({}), np.eye(3)))
for falsch, text in (([[1, 0, 0], [0, 1, 0], [0, 1, 0]], "nicht rechtwinklig"), ([[2, 0, 0], [0, 1, 0], [0, 0, 1]], "Länge"),
                     ([[1, 0, 0], [0, 1, 0], [0, 0, -1]], "Linkssystem"), ([[1, 0], [0, 1]], "drei Richtungen"),
                     ([[1, 0, 0], [0, 1, 0], [0, 0, float("nan")]], "nicht endlich")):
    try:
        BA.fernpunkt_achsen({"rp_achsen": falsch, "display": "FP"})
        check(f"fernpunkt_achsen {text} → Fehler", False, "kein Fehler")
    except ValueError as e:
        check(f"fernpunkt_achsen {text} → Fehler mit Text", "FP" in str(e), str(e)[:90])
check("radius_streuung Kreis = 0, Ellipse 1:1,2 > Grenze",
      BA.radius_streuung([5.0] * 10) < 1e-12 and BA.radius_streuung(np.hypot(5 * np.cos(np.linspace(0, 6.28, 90)),
                                                                              6 * np.sin(np.linspace(0, 6.28, 90)))) > BA.ZYLINDER_STREUUNG_MAX)
check("eine Grenze für beide Modi: ZYLINDER_STREUUNG_MAX = 5 %", BA.ZYLINDER_STREUUNG_MAX == 0.05)
_t = np.linspace(0, 2 * np.pi, 72, endpoint=False)
_kreis = np.stack([8 * np.cos(_t), 8 * np.sin(_t), np.zeros_like(_t)], axis=1)
_nk = np.stack([np.cos(_t), np.sin(_t), np.zeros_like(_t)], axis=1)
_ab_z = BA.zylinder_abweichung(_kreis, _nk, [0, 0, 0], [0, 0, 1])[0]
# vier Löcher r = 2,5 auf den Ecken eines Rechtecks (wie die Prüfbaugruppe): gleicher Abstand zur Mitte
_ecken = [(100, 60), (-100, 60), (100, -60), (-100, -60)]
_p4 = np.vstack([np.stack([x + 2.5 * np.cos(_t), y + 2.5 * np.sin(_t), np.zeros_like(_t)], axis=1) for x, y in _ecken])
_n4 = np.vstack([_nk] * 4)
_ab_4 = BA.zylinder_abweichung(_p4, _n4, [0, 0, 0], [0, 0, 1])
check("zylinder_abweichung: Bohrung ≈ 0; vier Löcher auf einem Kreis > Grenze (Radius allein streut nur wenig)",
      _ab_z < 1e-9 and _ab_4[0] > BA.ZYLINDER_STREUUNG_MAX and BA.radius_streuung(np.linalg.norm(_p4[:, :2], axis=1)) < 0.05,
      f"Bohrung {_ab_z:.2e}, vier Löcher {_ab_4[0]:.3f} (Radius {_ab_4[1]:.1f} mm)")

gp = BA.migriere({"type": "support", "subtype": BA.TEXTE[Art.GELENK_PUNKT], "value": "", "hinge_point": [1, 2, 3], "key": "g"})
check("Migration Gelenk Punkt → Fernpunkt (u gesperrt, Drehungen frei, starr, Punkt bleibt)",
      gp["art"] == "fernpunkt" and gp["rp_gesperrt"] == [True, True, True, False, False, False] and "rp_kopplung" not in gp
      and gp["hinge_point"] == [1, 2, 3] and gp["key"] == "g", {k: gp[k] for k in ("art", "rp_gesperrt", "subtype")})
ga = BA.migriere({"type": "support", "art": "gelenk_achse", "subtype": BA.TEXTE[Art.GELENK_ACHSE], "value": "", "hinge_axis": [0, 2, 0]})
check("Migration Gelenk Achse (Achse angegeben) → Fernpunkt, Richtung 1 = Achse, nur Drehung 1 frei",
      ga["art"] == "fernpunkt" and ga["rp_gesperrt"] == [True, True, True, False, True, True]
      and np.allclose(ga["rp_achsen"][0], [0, 1, 0]) and "hinge_axis" not in ga, ga.get("rp_achsen"))
gz = BA.migriere({"type": "support", "art": "gelenk_achse", "subtype": BA.TEXTE[Art.GELENK_ACHSE], "value": ""})
check("Migration Gelenk Achse ohne Achse → Achse aus der Zylinderfläche beim Rechnen",
      gz.get("rp_achse_aus") == BA.ACHSE_AUS_ZYLINDER and "rp_achsen" not in gz)
sk = BA.migriere({"type": "force", "subtype": BA.TEXTE[Art.STARRE_KOPPLUNG], "value": [0, 0, -1], "remote_point": [3, 0, 0],
                  "schritte": {"1": 0.5, "2": 1.0}, "load_cases": {"1": 1.0}})
rk = BA.migriere({"type": "force", "subtype": BA.TEXTE[Art.FERNLAST], "value": [0, 0, -1], "remote_point": [3, 0, 0]})
check("Migration Starre Kopplung → Fernpunkt-Last starr (Wert, Punkt, Lastschritte, Lastfälle bleiben)",
      sk["art"] == "fernpunkt_last" and "rp_kopplung" not in sk and sk["value"] == [0, 0, -1] and sk["schritte"] == {"1": 0.5, "2": 1.0}
      and sk["load_cases"] == {"1": 1.0} and BA.rechenart(sk) == Art.STARRE_KOPPLUNG)
check("Migration Remote-Kraft → Fernpunkt-Last nachgiebig", rk["art"] == "fernpunkt_last" and rk["rp_kopplung"] == "nachgiebig"
      and BA.rechenart(rk) == Art.FERNLAST)
sc = BA.migriere({"type": "support", "subtype": "Scharnier/Pinned (XYZ gesperrt, Rot frei)", "value": ""})
check("Migration Scharnier → Fest", sc["art"] == "fest" and sc["subtype"] == BA.TEXTE[Art.FEST])
fe = {"type": "support", "subtype": BA.TEXTE[Art.FEST], "value": ""}
check("Migration lässt andere Arten unverändert (dasselbe Objekt)", BA.migriere(fe) is fe)
check("Fernpunkt-Last: Kennung aus dem Text, Typ force, alte Kennungen lesbar",
      BA.art_aus_text("force", BA.TEXTE[Art.FERNPUNKT_LAST]) == Art.FERNPUNKT_LAST and BA.typ_von_art(Art.FERNPUNKT_LAST) == "force"
      and BA.art_aus_text("force", BA.TEXTE[Art.STARRE_KOPPLUNG]) == Art.STARRE_KOPPLUNG
      and BA.art_aus_text("support", BA.TEXTE[Art.GELENK_ACHSE]) == Art.GELENK_ACHSE)

# ---------------------------------------------------------------------------------------------------------------- Modelle
from build123d import Align, Box, Cylinder, Pos, export_step
from src.geometry.importer import load_step_parts
from src.fem_api import Projekt, praezise_rechnen
import gui_like as GL

WORK = tempfile.mkdtemp(prefix="test_lg1_")
E, nu = 210000.0, 0.3


def hashes(step):
    return {GL.face_hash(f): f for f in load_step_parts(step)[0]["shape"].faces()}


balken = Pos(0, -10, -10) * Box(200, 20, 20, align=(Align.MIN, Align.MIN, Align.MIN))
SB = os.path.join(WORK, "balken.stp"); export_step(balken, SB)
lasche = Box(100, 40, 10, align=(Align.MIN, Align.MIN, Align.MIN)) - Pos(20, 20, 5) * Cylinder(8, 10)
SL = os.path.join(WORK, "lasche.stp"); export_step(lasche, SL)
HB, HL = hashes(SB), hashes(SL)
pick = lambda H, f: [h for h, F in H.items() if f(F)][0]
X0 = pick(HB, lambda F: abs(F.center().X) < 1e-6)
XL = pick(HB, lambda F: abs(F.center().X - 200) < 1e-6)
LOCH = pick(HL, lambda F: "CYLINDER" in str(F.geom_type).upper())
LE = pick(HL, lambda F: abs(F.center().X - 100) < 1e-6 and "PLANE" in str(F.geom_type).upper())
LA = pick(HL, lambda F: abs(F.center().X) < 1e-6 and "PLANE" in str(F.geom_type).upper())


def bc(typ, sub, val, h, i, **x):
    d = {"type": typ, "subtype": sub, "value": val, "hashes": [h], "key": f"bc_{i}_{len(x)}", "display": sub}
    d.update(x)
    return d


def projekt(name, step, bcs):
    d = {"cad_path": os.path.basename(step), "material": {"E": E, "nu": nu, "rho": 7.85}, "material_units": "MPa",
         "pitch": 1.0, "res_preset_index": 2, "resolution": 200, "cut_cells": True,
         "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs}
    p = os.path.join(WORK, name + ".json")
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p


def rapid(p, P):
    """(u am Punkt P (3,), max. von Mises) Rapid wie im Fenster."""
    pr = Projekt(p)
    try:
        e = pr.loese(aufloesung=200)
        u = np.asarray(e.werte_an([P], "Verschiebung")).reshape(-1)[:3]
        return u, float(e.maximum()[0])               # größte Vergleichsspannung wie in der Anzeige
    finally:
        pr.schliessen()


def exact(p, P):
    x = praezise_rechnen(p, h_max=4.0)
    u = np.asarray(x.werte_an([P], "displacements")).reshape(-1)[:3]
    f = x.lastfall().felder if hasattr(x.lastfall(), "felder") else x.lastfall()
    return u, float(np.nanmax(np.asarray(f["nodal_stress_vm"])))


def beide(name, step, bcs, P):
    p = projekt(name, step, bcs)
    t0 = time.time()
    r = rapid(p, P)
    t1 = time.time()
    x = exact(p, P)
    print(f"    {name}: Rapid u {np.round(r[0], 6)} σmax {r[1]:.3f} ({t1 - t0:.0f} s) | Exact u {np.round(x[0], 6)} "
          f"σmax {x[1]:.3f} ({time.time() - t1:.0f} s)", flush=True)
    return r, x


FEST = "Fest (XYZ gesperrt)"
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
VV, VN = "Verschiebung Vektor (mm)", "Verschiebung Normal (mm)"
KV = "Kraft Vektor X,Y,Z (N)"
FP = "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)"
P_LE = [100.0, 20.0, 5.0]

# ---------------------------------------------------------------------------------------------------------------- B, C
print("\n=== B) Fest = Verschiebung (0,0,0) an der Bohrung (Lasche, F_z −500 N am Ende) ===")
LAST_Z = bc("force", KV, [0.0, 0.0, -500.0], LE, 9)
rF, xF = beide("fest", SL, [bc("support", FEST, "", LOCH, 0), LAST_Z], P_LE)
rV, xV = beide("weg0", SL, [bc("displacement", VV, [0.0, 0.0, 0.0], LOCH, 0), LAST_Z], P_LE)
for m_, a_, b_ in (("Rapid", rV, rF), ("Exact", xV, xF)):
    check(f"{m_}: u_z Verschiebung 0 = Fest (≤ 0,1 %)", rel(a_[0][2], b_[0][2]) <= 1e-3, f"{a_[0][2]:.6f} / {b_[0][2]:.6f} mm")
    check(f"{m_}: σ_max Verschiebung 0 = Fest (≤ 0,1 %)", rel(a_[1], b_[1]) <= 1e-3, f"{a_[1]:.3f} / {b_[1]:.3f} MPa")
check("Rapid ↔ Exact Fest: u_z ±1 %", rel(rF[0][2], xF[0][2]) <= 0.01, f"{rF[0][2]:.6f} / {xF[0][2]:.6f}")

print("\n=== C) Gleitend = Verschiebung Normal 0 an der Bohrung; Zylinder (alle drei) = Fest ===")
LAST_Y = bc("force", KV, [0.0, -500.0, 0.0], LA, 9)
P_LA = [0.0, 20.0, 5.0]
rG, xG = beide("gleit", SL, [bc("support", FEST, "", LE, 1), bc("support", GLEIT, "", LOCH, 0), LAST_Y], P_LA)
rN, xN = beide("normal0", SL, [bc("support", FEST, "", LE, 1), bc("displacement", VN, 0.0, LOCH, 0), LAST_Y], P_LA)
for m_, a_, b_ in (("Rapid", rN, rG), ("Exact", xN, xG)):
    check(f"{m_}: u_y Verschiebung Normal 0 = Gleitend (≤ 0,1 %)", rel(a_[0][1], b_[0][1]) <= 1e-3, f"{a_[0][1]:.6f} / {b_[0][1]:.6f} mm")
    check(f"{m_}: σ_max Verschiebung Normal 0 = Gleitend (≤ 0,1 %)", rel(a_[1], b_[1]) <= 1e-3, f"{a_[1]:.3f} / {b_[1]:.3f} MPa")
rZ, xZ = beide("zyl3", SL, [bc("support", "Zylindrisch (radial/tangential/axial)", "", LOCH, 0,
                               cyl_lock=["radial", "tangential", "axial"]), LAST_Z], P_LE)
for m_, a_, b_ in (("Rapid", rZ, rF), ("Exact", xZ, xF)):
    check(f"{m_}: Zylinder radial+tangential+axial = Fest (u_z, σ_max ≤ 0,1 %)",
          rel(a_[0][2], b_[0][2]) <= 1e-3 and rel(a_[1], b_[1]) <= 1e-3, f"{a_[0][2]:.6f}/{a_[1]:.3f} gegen {b_[0][2]:.6f}/{b_[1]:.3f}")

# ---------------------------------------------------------------------------------------------------------------- D
print("\n=== D) Verschiebung mit Wert ≠ 0 an der Bohrung ===")
parts = GL.import_shapes(lasche)
loch = GL.faces(parts, GL.cylinder_r(8.0))
vox, pitch = GL.voxelize(parts, 200)
w_ = GL.bc("displacement", VV, [0.0, 0.0, -0.1], loch, art=Art.VERSCHIEBUNG_VEKTOR, key="weg")
r = GL.solve(parts, vox, pitch, [w_])
u = np.asarray(r["displacements"]).reshape(-1, 3)
vm = np.asarray(r["nodal_stress_vm"])
check("nur Verschiebung (0,0,−0,1) an der Bohrung: Starrkörper u_z = −0,1 überall (±1e-4 mm), σ ≈ 0",
      np.nanmax(np.abs(u[:, 2] + 0.1)) < 1e-4 and np.nanmax(np.abs(u[:, :2])) < 1e-4 and np.nanmax(vm) < 0.5,
      f"u_z {np.nanmin(u[:, 2]):.6f}…{np.nanmax(u[:, 2]):.6f}, σ_max {np.nanmax(vm):.3g} MPa")
w2 = GL.bc("displacement", VV, [0.0, 0.0, -0.1], loch, art=Art.VERSCHIEBUNG_VEKTOR, key="weg", schritte={"1": 0.5, "2": 1.0})
r2 = GL.solve(parts, vox, pitch, [w2])
u1 = np.asarray(r2["schritte"][0]["displacements"]).reshape(-1, 3)[:, 2]
u2 = np.asarray(r2["displacements"]).reshape(-1, 3)[:, 2]
check("Lastschritte: Faktor 0,5 / 1 → u_z −0,05 / −0,1 mm (Sollwert der Federzeilen folgt dem Faktor)",
      np.nanmax(np.abs(u1 + 0.05)) < 1e-4 and np.nanmax(np.abs(u2 + 0.1)) < 1e-4, f"{np.nanmean(u1):.6f} / {np.nanmean(u2):.6f}")
P_LO = [20.0, 30.0, 5.0]                     # Rand der Bohrung (Radius 8 um (20, 20)) oben
rW, xW = beide("normal_wert", SL, [bc("support", FEST, "", LE, 1), bc("displacement", VN, -0.01, LOCH, 0)], [60.0, 20.0, 5.0])
# Doku 33 LG1: Rapid Auflösung 200 −1,6 %, 400 −0,9 % gegen Exact (h 4 und h 2 gleich auf 0,02 %); v5.3.43 +0,9 / +0,4 %.
# Die Federn an der echten Fläche (SUPPORT_ALPHA) geben bei einer Wegvorgabe ≠ 0 etwas nach – Grenze hier 2 %.
check("Verschiebung Normal −0,01 mm an der Bohrung: Rapid ↔ Exact u_x bei x = 60 ±2 % (Auflösung 200)",
      rel(rW[0][0], xW[0][0]) <= 0.02, f"{rW[0][0]:.6g} / {xW[0][0]:.6g} mm ({100 * (rW[0][0] / xW[0][0] - 1):+.2f} %)")
check("Verschiebung Normal −0,01 mm: Vorzeichen (negativ = aus dem Material heraus, Bohrung zieht sich zusammen → x = 60 "
      "bewegt sich in −x)", rW[0][0] < 0 and xW[0][0] < 0)

# ---------------------------------------------------------------------------------------------------------------- E, F
print("\n=== E/F) Fernpunkt mit Achse, Gelenk als Fernpunkt (Werte wie v5.3.43) ===")
ROLLE = bc("displacement", VV, [None, None, 0.0], XL, 1)
MOM = bc("force", "Drehmoment Vektor (Nm)", [0.0, 10.0, 0.0], XL, 2)
P_MID = [100.0, 0.0, 0.0]
ALT = {"rapid": 0.00892381, "exact": 0.0089241}          # Gelenk Achse y / Gelenk Punkt, v5.3.43 (Doku 33 LG1)
rGA, xGA = beide("gelenk_achse_y", SB, [bc("support", "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", "", X0, 0,
                                           hinge_axis=[0, 1, 0]), ROLLE, MOM], P_MID)
rFA, xFA = beide("fernpunkt_achse_y", SB, [bc("support", FP, "", X0, 0, rp_gesperrt=[True, True, True, False, True, True],
                                              rp_achsen=BA.achsen_aus_richtung([0, 1, 0], 0).tolist()), ROLLE, MOM], P_MID)
rGP, xGP = beide("gelenk_punkt", SB, [bc("support", "Gelenk Punkt (Translation gesperrt, Drehung frei)", "", X0, 0), ROLLE, MOM], P_MID)
for n_, rr_, xx_ in (("Gelenk Achse y", rGA, xGA), ("Gelenk Punkt", rGP, xGP)):
    check(f"{n_}: Rapid wie v5.3.43 (≤ 0,01 %)", rel(rr_[0][2], ALT["rapid"]) <= 1e-4, f"{rr_[0][2]:.8f} / {ALT['rapid']}")
    check(f"{n_}: Exact wie v5.3.43 (≤ 0,01 %)", rel(xx_[0][2], ALT["exact"]) <= 1e-4, f"{xx_[0][2]:.8f} / {ALT['exact']}")
for m_, a_, b_ in (("Rapid", rFA, rGA), ("Exact", xFA, xGA)):
    check(f"{m_}: Fernpunkt mit Achse (0,1,0) = Gelenk Achse y (≤ 0,01 %)", rel(a_[0][2], b_[0][2]) <= 1e-4,
          f"{a_[0][2]:.8f} / {b_[0][2]:.8f}")
ax30 = [0.0, np.cos(np.radians(30)), np.sin(np.radians(30))]
r30, x30 = beide("fernpunkt_achse_30", SB, [bc("support", FP, "", X0, 0, rp_gesperrt=[True, True, True, False, True, True],
                                               rp_achsen=BA.achsen_aus_richtung(ax30, 0).tolist()), ROLLE, MOM], P_MID)
check("Fernpunkt schräge Achse 30°: Rapid ↔ Exact u_y und u_z Mitte ±1 %",
      rel(r30[0][1], x30[0][1]) <= 0.01 and rel(r30[0][2], x30[0][2]) <= 0.01, f"{np.round(r30[0], 7)} / {np.round(x30[0], 7)}")
# Drehung um die schräge Achse: der Balken weicht seitlich aus (u_y ≠ 0), bei Achse y nicht (u_y ≈ 0)
check("Fernpunkt schräge Achse 30°: Achse wirkt (u_y deutlich ≠ 0; Achse y: u_y ≈ 0)",
      abs(r30[0][1]) > 0.1 * abs(r30[0][2]) and abs(rFA[0][1]) < 1e-3 * abs(rFA[0][2]),
      f"30°: u_y {r30[0][1]:.6g}, Achse y: u_y {rFA[0][1]:.2e} (u_z {rFA[0][2]:.6g})")
r30n, x30n = beide("fernpunkt_achse_30_nachgiebig", SB, [bc("support", FP, "", X0, 0, rp_gesperrt=[True, True, True, False, True, True],
                                                            rp_achsen=BA.achsen_aus_richtung(ax30, 0).tolist(),
                                                            rp_kopplung="nachgiebig"), ROLLE, MOM], P_MID)
check("Fernpunkt schräge Achse 30° nachgiebig: Rapid ↔ Exact u_y und u_z Mitte ±1 %",
      rel(r30n[0][1], x30n[0][1]) <= 0.01 and rel(r30n[0][2], x30n[0][2]) <= 0.01, f"{np.round(r30n[0], 7)} / {np.round(x30n[0], 7)}")

# Kragbalken 200×20×20 (Beispiel), Remote-Kraft / Starre Kopplung / Fernpunkt-Last
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "beispiele", "kragbalken")
shutil.copy(os.path.join(SRC, "Kragbalken_model.stp"), WORK)
BASIS = json.load(open(os.path.join(SRC, "Kragbalken.json"), encoding="utf-8"))
BASIS["material"] = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 1.2e-5}
K0, KL = "PLANE_400.000_0.000_0.000_-0.000", "PLANE_400.000_200.000_0.000_-0.000"


def kragbalken(name, last):
    d = copy.deepcopy(BASIS)
    d["bcs"] = [bc("support", FEST, "", K0, 0), last]
    p = os.path.join(WORK, name + ".json")
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p


P_END = [200.0, 0.0, 0.0]
ALT2 = {"Remote-Kraft": (-1.66395, -1.66382), "Starre Kopplung": (-1.66383, -1.66375)}     # v5.3.43 (Doku 33 LG1)
for alt, sub, neu in (("Remote-Kraft", "Remote-Kraft Vektor X,Y,Z (N)", {"rp_kopplung": "nachgiebig"}),
                      ("Starre Kopplung", "Starre Kopplung Vektor X,Y,Z (N)", {})):
    werte = {}
    for name, last in ((alt, bc("force", sub, [0.0, 0.0, -1000.0], KL, 1, remote_point=[300.0, 0.0, 0.0], remote_moment=[0.0, 0.0, 0.0])),
                       ("Fernpunkt-Last " + alt, bc("force", BA.TEXTE[Art.FERNPUNKT_LAST], [0.0, 0.0, -1000.0], KL, 1, art="fernpunkt_last",
                                                   remote_point=[300.0, 0.0, 0.0], remote_moment=[0.0, 0.0, 0.0], **neu))):
        p = kragbalken(name.replace(" ", "_"), last)
        werte[name] = (rapid(p, P_END)[0][2], exact(p, P_END)[0][2])
        print(f"    {name}: Rapid {werte[name][0]:.6f}  Exact {werte[name][1]:.6f}", flush=True)
    for i_, m_ in enumerate(("Rapid", "Exact")):
        check(f"{m_}: {alt} wie v5.3.43 (≤ 0,01 %)", rel(werte[alt][i_], ALT2[alt][i_]) <= 1e-4, f"{werte[alt][i_]:.6f} / {ALT2[alt][i_]}")
        check(f"{m_}: Fernpunkt-Last ({'nachgiebig' if neu else 'starr'}) = {alt} (≤ 0,01 %)",
              rel(werte["Fernpunkt-Last " + alt][i_], werte[alt][i_]) <= 1e-4,
              f"{werte['Fernpunkt-Last ' + alt][i_]:.6f} / {werte[alt][i_]:.6f}")

# ---------------------------------------------------------------------------------------------------------------- G
print("\n=== G) Gelenk Achse ohne Achse auf einer ebenen Fläche ===")
p = projekt("gelenk_ohne_achse", SB, [bc("support", "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", "", X0, 0),
                                      ROLLE, MOM])
for m_, f_ in (("Rapid", lambda: rapid(p, P_MID)), ("Exact", lambda: exact(p, P_MID))):
    t0 = time.time()
    try:
        f_()
        check(f"{m_}: Abbruch mit „Achse angeben“", False, "rechnet")
    except Exception as e:                                           # noqa: BLE001 – Meldung prüfen
        check(f"{m_}: Abbruch mit „Achse angeben“ (< 30 s)", "Achse angeben" in str(e) and time.time() - t0 < 30,
              f"{time.time() - t0:.0f} s: …{str(e)[-160:]}")

platte4 = Box(240, 160, 5, align=(Align.MIN, Align.MIN, Align.MIN))
for x_, y_ in ((20, 20), (220, 20), (20, 140), (220, 140)):
    platte4 = platte4 - Pos(x_, y_, 2.5) * Cylinder(2.5, 5)
SP = os.path.join(WORK, "platte4.stp"); export_step(platte4, SP)
HP = hashes(SP)
LOECHER = [h for h, F in HP.items() if "CYLINDER" in str(F.geom_type).upper()]
OBEN = pick(HP, lambda F: abs(F.center().Z - 5) < 1e-6 and "PLANE" in str(F.geom_type).upper())
d4 = bc("support", "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", "", LOECHER[0], 0)
d4["hashes"] = LOECHER
p4 = projekt("vier_loecher", SP, [d4, bc("force", KV, [0.0, 0.0, -100.0], OBEN, 1)])
for m_, f_ in (("Rapid", lambda: rapid(p4, [120.0, 80.0, 2.5])), ("Exact", lambda: exact(p4, [120.0, 80.0, 2.5]))):
    t0 = time.time()
    try:
        f_()
        check(f"{m_}: Gelenk Achse ohne Achse auf vier getrennten Löchern (Prüfbaugruppe) → „Achse angeben“", False, "rechnet")
    except Exception as e:                                           # noqa: BLE001 – Meldung prüfen
        check(f"{m_}: Gelenk Achse ohne Achse auf vier getrennten Löchern (Prüfbaugruppe) → „Achse angeben“",
              "Achse angeben" in str(e), f"{time.time() - t0:.0f} s: …{str(e)[-120:]}")

# ---------------------------------------------------------------------------------------------------------------- H
print("\n=== H) Lager ohne Rechenpunkt ===")
weit = GL.bc("support", FEST, "", loch, art=Art.FEST, key="weit", display="Lager weit weg")
weit["face_mesh"] = weit["face_mesh"].translate((0.0, 0.0, 500.0), inplace=False)
try:
    GL.solve(parts, vox, pitch, [weit, GL.bc("force", KV, [0.0, 0.0, -1.0], GL.faces(parts, GL.plane_at(0, 100.0)),
                                             art=Art.KRAFT_VEKTOR, key="f")])
    check("Meldung „kein Rechenpunkt“ mit Lagername", False, "keine Meldung")
except Exception as e:                                               # noqa: BLE001
    check("Meldung „kein Rechenpunkt“ mit Lagername (statt „Keine Einspannungsknoten“)",
          "kein Rechenpunkt" in str(e) and "Lager weit weg" in str(e) and "Einspannungsknoten" not in str(e), str(e)[:140])

shutil.rmtree(WORK, ignore_errors=True)
n_ok = sum(ERG)
print(f"\n{'ALLE TESTS OK' if n_ok == len(ERG) else 'FEHLER'}: {n_ok}/{len(ERG)} in {time.time() - T0:.0f} s", flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if n_ok == len(ERG) else 1)
