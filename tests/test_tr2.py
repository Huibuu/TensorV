# testart: gpu
"""Paket TR2 (Temperaturmodul Rapid, Teil 2; Doku 47 „Temperaturfeld“, Doku 60 § 2.2/§ 4.3).

1. Konstantes Temperaturfeld = ΔT je Bauteil (Sonderfall): freier Würfel spannungsfrei, u = α·ΔT·x; gesperrter Stab
   σ_xx = −E·α·ΔT (wie test_waermedehnung 1 und 3, ±0,1 %).
2. TH7R freier Stab mit linearem Feld ΔT(x) = 100·(1 − x/100) K: Verlängerung α·∫ΔT dx = 0,06 mm (±0,5 %), Spannung ≈ 0
   (≤ 0,5 % von E·α·ΔT_max).
3. TH8R Stab, längs gesperrt, Temperaturgefälle über die Höhe ΔT(y) = 100·(1 − y/10) K: σ_xx(y) = −E·α·ΔT(y) (exakte
   Lösung, ±1 %; ein längs veränderliches Feld gäbe in einem nur an den Enden gesperrten Stab eine konstante Normalkraft).
4. Lastschritte: Wärme-Randbedingung ohne Schrittangabe wirkt im letzten Schritt, mit Faktor 0,5/1 je Schritt.
5. TH6R Zweikörper mit Wärmeübergang (Doku 60 V3, 2 × 50 mm Stahl, h_c 500 W/(m²·K), 100/0 °C): Fuge 75/25 °C, 2,5 W
   (±1 %), als Kontakt reibungsfrei mit „überträgt Wärme“, als Paar „nur Wärme“, mit Spalt 0,05 mm; ideal (h_c leer) wie
   ein Körper; „überträgt Wärme“ aus → kein Wärmeaustausch; Paar „nur Wärme“ wirkt mechanisch nicht.
6. Zweikörper mit Kontakt: Temperatur und Spannung aus Temperatur in einer Rechnung (Größenordnung E·α·ΔT).
Aufruf: venv/Scripts/python.exe tests/test_tr2.py"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                  # noqa: E402
from build123d import Align, Box, Compound, Pos                    # noqa: E402

import gui_like as G                                                # noqa: E402
from src.physics.field_mapping import VoxelFieldMapper              # noqa: E402
from src.bc_arten import temperatur_bc                              # noqa: E402

ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


E, NU, ALPHA, LAM = 210000.0, 0.3, 12e-6, 50.0
STAHL = {"E": E, "nu": NU, "rho": 7.85, "alpha": ALPHA, "lam": LAM}
BEZUG = 23.0
S1 = E * ALPHA * 100.0                       # 252 MPa
MIN3 = (Align.MIN,) * 3
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
BETT = "Elastisch gebettet (Bettung N/mm³)"


def flaeche(parts, axis, value, part=None):
    return G.faces(parts, G.plane_at(axis, value), part=part)


def gleitend(parts, axis, value, part=None):
    return G.bc("support", GLEIT, "", flaeche(parts, axis, value, part))


def temp(parts, axis, value, t, part=None, **extra):
    return G.bc("thermal", "Temperatur auf Fläche (°C)", t, flaeche(parts, axis, value, part), art="temp_flaeche",
                key=f"w_{axis}_{value}_{part}", **extra)


def rechne(parts, res, bcs, wbcs, contacts=None):
    vox, pitch = G.voxelize(parts, res)
    t0 = time.perf_counter()
    r = G.solve(parts, vox, pitch, bcs, material=STAHL, contacts=contacts, waerme_bcs=wbcs, bezug=BEZUG,
                part_materials=[dict(STAHL) for _ in parts])
    return vox, r, time.perf_counter() - t0


def benutzt(vox):
    c = vox.cells.reshape(-1, 9)[:, 1:]
    m = np.zeros(vox.n_points, dtype=bool)
    m[c.ravel()] = True
    return m


def an(vox, r, feld, pts):
    v = np.asarray(r[feld], dtype=np.float64)
    return VoxelFieldMapper(vox).interpolate(np.asarray(pts, float), {"v": v})["v"]


def bettung(parts, axis, value):
    return G.bc("support", BETT, "", flaeche(parts, axis, value), bedding=10.0)


# ------------------------------------------------------------------------------------------------------------- 1.
print("== 1 Konstantes Temperaturfeld = ΔT je Bauteil", flush=True)
parts = G.import_shapes([Box(20, 20, 20, align=MIN3)])
wb = [temp(parts, a, v, BEZUG + 100.0) for a in range(3) for v in (0.0, 20.0)]
vox, r, dt = rechne(parts, 20, [gleitend(parts, 0, 0.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0)], wb)
P = np.asarray(vox.points, dtype=np.float64)
u = np.asarray(r["displacements"], dtype=np.float64)
m = benutzt(vox)
vm = float(np.max(np.asarray(r["nodal_stress_vm"])[m]))
check("Freier Würfel, Feld 123 °C (ΔT 100 K): Knotenspannung ≈ 0 (≤ 0,1 % von E·α·ΔT)", r["converged"] and vm <= 1e-3 * S1,
      f"max σ_vM {vm:.3g} MPa, {dt:.1f} s")
du = float(np.max(np.abs(u[m] - ALPHA * 100.0 * P[m])))
check("Freier Würfel: u = α·ΔT·x (≤ 0,1 % von α·ΔT·L)", du <= 1e-3 * ALPHA * 100.0 * 20.0, f"größte Abweichung {du:.2e} mm")
tf = r.get("temperatur_feld") or {}
check("Ergebnis meldet das Feld je Bauteil (ΔT 100 K, α)", 0 in tf and abs(tf[0]["dT_mittel"] - 100.0) < 1e-6
      and tf[0]["alpha"] == ALPHA and not r.get("temperature"), tf)

parts = G.import_shapes([Box(100, 10, 10, align=MIN3)])
wb = [temp(parts, 0, 0.0, BEZUG + 100.0), temp(parts, 0, 100.0, BEZUG + 100.0)]
lager = [gleitend(parts, 0, 0.0), gleitend(parts, 0, 100.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0)]
vox, r, dt = rechne(parts, 50, lager, wb)
m = benutzt(vox)
sxx = np.asarray(r["nodal_stress_xx"], dtype=np.float64)[m]
check("Gesperrter Stab, Feld ΔT 100 K: σ_xx = −E·α·ΔT an allen Knoten (±0,1 %)",
      r["converged"] and float(np.max(np.abs(sxx + S1))) <= 1e-3 * S1, f"σ_xx {sxx.min():.3f} … {sxx.max():.3f} MPa, {dt:.1f} s")
# gleiche Rechnung mit ΔT je Bauteil: Verschiebungen und Spannungen gleich
vox2, r2, _ = rechne(parts, 50, lager + [temperatur_bc(0, 100.0)], None)
d_u = float(np.max(np.abs(np.asarray(r["displacements"]) - np.asarray(r2["displacements"]))))
d_s = float(np.max(np.abs(np.asarray(r["nodal_stress_xx"]) - np.asarray(r2["nodal_stress_xx"]))))
check("Feld = ΔT je Bauteil: gleiche Verschiebung (±1e-6 mm) und Spannung (±0,1 % von E·α·ΔT)",
      d_u < 1e-6 and d_s < 1e-3 * S1, f"Δu {d_u:.2e} mm, Δσ {d_s:.3g} MPa")

# ------------------------------------------------------------------------------------------------------------- 2.
print("== 2 TH7R freier Stab, lineares Feld ΔT(x) = 100·(1 − x/100)", flush=True)
wb = [temp(parts, 0, 0.0, BEZUG + 100.0), temp(parts, 0, 100.0, BEZUG)]
# Auflösung 200 (Voxel 0,5 mm): die Knotenspannung an den Stirnkanten hat einen Netzfehler erster Ordnung (gemessen
# Voxel 2 / 1 / 0,5 mm: 3,08 / 1,54 / 0,77 MPa; innen 0,12 / 0,035 / 0,011 MPa, Doku 33 „TR2“)
vox, r, dt = rechne(parts, 200, [gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0), bettung(parts, 0, 0.0)], wb)
m = benutzt(vox)
T_m = an(vox, r, "nodal_temperature", [[50.0, 5.0, 5.0]])[0]
check("Temperatur in der Mitte 73 °C (±0,1 %)", rel(T_m, BEZUG + 50.0) < 1e-3, f"{T_m:.4f} °C, {dt:.1f} s")
U =np.asarray(r["displacements"], dtype=np.float64)
ux = VoxelFieldMapper(vox).interpolate(np.array([[0.0, 5.0, 5.0], [100.0, 5.0, 5.0]]), {"v": U[:, 0]})["v"]
dL = float(ux[1] - ux[0])
check("TH7R: Verlängerung α·∫ΔT dx = 0,06 mm (±0,5 %)", rel(dL, ALPHA * 5000.0) < 5e-3, f"{dL:.6f} mm")
# Bettung hält die mittlere Verschiebung der Stirnfläche x = 0 bei 0: u_x(100, 5, 5) = α·(5000 − 25/3) (exakte Lösung)
check("TH7R: u_x am Ende (100, 5, 5) = 0,0599 mm (±0,5 %)", rel(float(ux[1]), ALPHA * (5000.0 - 25.0 / 3.0)) < 5e-3,
      f"{float(ux[1]):.6f} mm")
vm = float(np.max(np.asarray(r["nodal_stress_vm"])[m]))
vme = float(np.max(np.asarray(r["stress_vm"])))
check("TH7R: Spannung ≈ 0 (Knoten und Zellen ≤ 0,5 % von E·α·ΔT_max = 1,26 MPa)", vm <= 5e-3 * S1 and vme <= 5e-3 * S1,
      f"max σ_vM Knoten {vm:.3g}, Zellen {vme:.3g} MPa")

# ------------------------------------------------------------------------------------------------------------- 3.
print("== 3 TH8R Stab längs gesperrt, Gefälle über die Höhe ΔT(y) = 100·(1 − y/10)", flush=True)
wb8 = [temp(parts, 1, 0.0, BEZUG + 100.0), temp(parts, 1, 10.0, BEZUG)]
lager8 = [gleitend(parts, 0, 0.0), gleitend(parts, 0, 100.0), gleitend(parts, 2, 0.0), bettung(parts, 1, 0.0)]
vox, r8, dt = rechne(parts, 100, lager8, wb8)
ys = np.array([2.0, 5.0, 8.0])
pts = [[50.0, y, 5.0] for y in ys]
s_ = an(vox, r8, "nodal_stress_xx", pts)
soll = -E * ALPHA * 100.0 * (1.0 - ys / 10.0)
abw = np.abs(s_ - soll) / S1
check("TH8R: σ_xx(y) = −E·α·ΔT(y) bei y = 2/5/8 mm (±1 % von E·α·ΔT_max)", r8["converged"] and float(abw.max()) < 1e-2,
      f"{np.round(s_, 2)} MPa (Soll {np.round(soll, 2)}), {dt:.1f} s")
syy = an(vox, r8, "nodal_stress_yy", pts)
check("TH8R: Querspannung σ_yy ≈ 0 (≤ 1 % von E·α·ΔT_max)", float(np.max(np.abs(syy))) < 1e-2 * S1, f"{np.round(syy, 3)} MPa")
se = np.asarray(r8["stress_xx"], dtype=np.float64)
cc = np.asarray(vox.cell_centers().points)
innen = (cc[:, 0] > 20) & (cc[:, 0] < 80)
yc = cc[innen, 1]
d_e = float(np.max(np.abs(se[innen] + E * ALPHA * 100.0 * (1.0 - yc / 10.0)))) / S1
check("TH8R: Elementspannung σ_xx = −E·α·ΔT(Zellmitte) (±1 %)", d_e < 1e-2, f"größte Abweichung {100 * d_e:.3f} %")

# ------------------------------------------------------------------------------------------------------------- 4.
print("== 4 Lastschritte", flush=True)
kraft = G.bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1.0], flaeche(parts, 2, 10.0), schritte={"1": 1.0, "2": 1.0})
vox, r4, dt = rechne(parts, 100, lager8 + [kraft], wb8)
st = r4.get("schritte") or []
if len(st) >= 1:
    s1 = an(vox, st[0], "nodal_stress_xx", [[50.0, 2.0, 5.0]])[0]
    s2 = an(vox, r4, "nodal_stress_xx", [[50.0, 2.0, 5.0]])[0]
    check("Wärme ohne Schrittangabe: Schritt 1 ohne Wärmedehnung (|σ_xx| < 1 MPa), Schritt 2 mit (−201,6 MPa ±1 %)",
          abs(s1) < 1.0 and rel(s2, -0.8 * S1) < 1e-2, f"{s1:.3f} / {s2:.2f} MPa, {dt:.1f} s")
else:
    check("Lastschritte: Ergebnis je Schritt", False, list(r4)[:5])
wb8h = [dict(b, schritte={"1": 0.5, "2": 1.0}) for b in wb8]
vox, r4, dt = rechne(parts, 100, lager8 + [kraft], wb8h)
st = r4.get("schritte") or []
if len(st) >= 1:
    s1 = an(vox, st[0], "nodal_stress_xx", [[50.0, 2.0, 5.0]])[0]
    s2 = an(vox, r4, "nodal_stress_xx", [[50.0, 2.0, 5.0]])[0]
    check("Wärme mit Faktor 0,5/1: Schritt 1 halbe Spannung (−100,8 MPa), Schritt 2 volle (−201,6 MPa) (±1 %)",
          rel(s1, -0.4 * S1) < 1e-2 and rel(s2, -0.8 * S1) < 1e-2, f"{s1:.2f} / {s2:.2f} MPa, {dt:.1f} s")
else:
    check("Lastschritte mit Faktor: Ergebnis je Schritt", False, "")

# ------------------------------------------------------------------------------------------------------------- 5.
print("== 5 TH6R Zweikörper mit Wärmeübergang (Doku 60 V3)", flush=True)
L, HC = 50.0, 0.5


def zwei(spalt=0.0):
    ps = G.import_shapes([Box(L, 10, 10, align=MIN3), Pos(L + spalt, 0, 0) * Box(L, 10, 10, align=MIN3)])
    ia = min(range(2), key=lambda i: ps[i]["shape"].center().X)
    return ps, ia, 1 - ia


def kontakt(ia, ib, typ, h_c, **extra):
    c = {"part_a": ia, "part_b": ib, "type": typ, "mu": 0.2, "search": 0.5, "close_gap": 0.02}
    if h_c is not None:
        c["h_c"] = h_c
    c.update(extra)
    return c


def fuge_rechnen(c, spalt=0.0, res=100):
    ps, ia, ib = zwei(spalt)
    for c_ in c if isinstance(c, list) else [c]:
        c_["part_a"], c_["part_b"] = ia, ib
    wb_ = [temp(ps, 0, 0.0, 100.0, part=ia), temp(ps, 0, 2 * L + spalt, 0.0, part=ib)]
    return (ps, ia, ib) + rechne(ps, res, [], wb_, contacts=c if isinstance(c, list) else [c])


q = 100.0 / (L / LAM + 1.0 / HC + L / LAM)                        # 25 mW/mm²
for name, typ, spalt in (("Kontakt reibungsfrei mit Wärme", "frictionless", 0.0), ("Paar „nur Wärme“", "thermal", 0.0),
                         ("Kontakt reibungsfrei, Spalt 0,05 mm", "frictionless", 0.05),
                         ("Paar „nur Wärme“, Spalt 0,05 mm", "thermal", 0.05)):
    ps, ia, ib, vox, r, dt = fuge_rechnen(kontakt(0, 1, typ, HC), spalt)
    fz = ((r.get("waermebilanz") or {}).get("fugen") or [None])[0]
    if fz is None:
        check(f"TH6R {name}: Fuge ausgewertet", False, (r.get("model_warnings") or [])[:2])
        continue
    Ta, Tb = an(vox, r, "nodal_temperature", [[25.0, 5.0, 5.0], [75.0 + spalt, 5.0, 5.0]])
    check(f"TH6R {name}: Fuge 75/25 °C, Sprung 50 K, 2,5 W, T(25) 87,5 / T(75) 12,5 °C (±1 %)",
          rel(fz["t_a"], 75.0) < 1e-2 and rel(fz["t_b"], 25.0) < 1e-2 and rel(fz["sprung_k"], 50.0) < 1e-2
          and rel(fz["watt"], q * 100.0 * 1e-3) < 1e-2 and rel(Ta, 87.5) < 1e-2 and rel(Tb, 12.5) < 1e-2,
          f"T_A {fz['t_a']:.3f}, T_B {fz['t_b']:.3f} °C, Sprung {fz['sprung_k']:.3f} K, {fz['watt']:.4f} W, "
          f"T {Ta:.3f}/{Tb:.3f} °C, {dt:.1f} s")
    bil = r["waermebilanz"]
    check(f"TH6R {name}: Bilanz < 1 %, h_c 500 W/(m²·K) in der Fuge", bil["abweichung_prozent"] < 1.0
          and abs(fz["h_c_w_m2k"] - 500.0) < 1e-9, f"{bil['abweichung_prozent']:.3g} %")
    if typ == "thermal" and spalt == 0.0:
        check("Paar „nur Wärme“ ohne Lager/Lasten: nur Wärme, keine Mechanik", bool(r.get("nur_waerme"))
              and not np.any(r["displacements"]), "")

ps, ia, ib, vox, r, dt = fuge_rechnen(kontakt(0, 1, "frictionless", None))
fz = ((r.get("waermebilanz") or {}).get("fugen") or [None])[0]
check("TH6cR Kontakt mit Wärme ideal (h_c leer): wie ein Körper, Fuge 50 °C (±0,5 K), 5 W (±1 %)",
      fz is not None and abs(fz["t_a"] - 50.0) < 0.5 and abs(fz["t_b"] - 50.0) < 0.5 and rel(fz["watt"], 5.0) < 1e-2,
      fz and f"{fz['t_a']:.3f}/{fz['t_b']:.3f} °C, {fz['watt']:.4f} W, {dt:.1f} s")
ps, ia, ib, vox, r, dt = fuge_rechnen(kontakt(0, 1, "frictionless", HC, waerme=False))
Ta, Tb = an(vox, r, "nodal_temperature", [[25.0, 5.0, 5.0], [75.0, 5.0, 5.0]])
check("Kontakt mit „überträgt Wärme“ aus: kein Wärmeaustausch (A 100 °C, B 0 °C), keine Fuge",
      abs(Ta - 100.0) < 1e-6 and abs(Tb) < 1e-6 and not (r.get("waermebilanz") or {}).get("fugen"), f"{Ta:.4f}/{Tb:.4f} °C")

# ------------------------------------------------------------------------------------------------------------- 6.
print("== 6 Zweikörper: Temperatur und Spannung aus Temperatur in einer Rechnung", flush=True)
ps, ia, ib = zwei()
c6 = [kontakt(ia, ib, "bonded", None)]
wb6 = [temp(ps, 0, 0.0, 100.0, part=ia), temp(ps, 0, 2 * L, 0.0, part=ib)]
lager6 = [G.bc("support", "Fest (XYZ gesperrt)", "", flaeche(ps, 0, 0.0, ia)),
          G.bc("support", "Fest (XYZ gesperrt)", "", flaeche(ps, 0, 2 * L, ib))]
vox, r6, dt = rechne(ps, 100, lager6, wb6, contacts=c6)
s6 = an(vox, r6, "nodal_stress_xx", [[50.0 - 10.0, 5.0, 5.0], [50.0 + 10.0, 5.0, 5.0]])
# beidseitig fest, ΔT(x) = 77 − x (Bezug 23 °C): mittlere Temperaturänderung 27 K → σ_xx ≈ −E·α·27 = −68 MPa
# (Normalkraft konstant; Querdehnung an den Einspannungen behindert → Größenordnung, ±15 %)
check("Verbund, beidseitig fest: σ_xx in Stabmitte ≈ −E·α·ΔT_mittel = −68 MPa (Größenordnung ±15 %)",
      r6["converged"] and all(rel(v, -E * ALPHA * 27.0) < 0.15 for v in s6),
      f"{np.round(s6, 2)} MPa, {dt:.1f} s")
check("Temperatur und Spannung im selben Ergebnis, Feld je Bauteil gemeldet", "nodal_temperature" in r6
      and len(r6.get("temperatur_feld") or {}) == 2, r6.get("temperatur_feld"))
c6 = [kontakt(ia, ib, "frictionless", HC)]
vox, r6b, dt = rechne(ps, 100, lager6, wb6, contacts=c6)
fz = ((r6b.get("waermebilanz") or {}).get("fugen") or [None])[0]
s6b = an(vox, r6b, "nodal_stress_xx", [[50.0 - 10.0, 5.0, 5.0]])[0]
check("Kontakt reibungsfrei mit h_c: Fuge 75/25 °C (±1 %) und Druckspannung aus Wärmedehnung (σ_xx < 0)",
      fz is not None and rel(fz["t_a"], 75.0) < 1e-2 and rel(fz["t_b"], 25.0) < 1e-2 and s6b < -10.0,
      f"{fz and round(fz['t_a'], 3)}/{fz and round(fz['t_b'], 3)} °C, σ_xx {s6b:.2f} MPa, {dt:.1f} s")

# ------------------------------------------------------------------------------------------------------------- 7.
print("== 7 WR1 (TR2-Rest): Stahlschraube in Aluminiumhülse mit Temperaturgefälle, Rapid gegen Exact", flush=True)
# Schraube (Bauteil 1): Kopf Ø24 × 8 (z −8…0), Schaft Ø8 (z 0…40), Mutter Ø24 × 8 (z 40…48), Stahl; Hülse (Bauteil 2)
# Ø20/Ø10 × 40 (z 0…40), Aluminium; Kopf und Mutter im Verbund mit den Hülsenenden. Schritt 1: Vorspannung 10 kN (ohne
# Wärme). Schritt 2 (Wärme ohne Schrittangabe = letzter Schritt): Kopfunterseite 100 °C, Mutteroberseite 23 °C, sonst
# wärmedicht (Luft aus) – Temperaturgefälle längs der Schraube und der Hülse, Schraube eingefroren. Die Aluminiumhülse
# dehnt sich stärker als die Stahlschraube → Schraubenkraft steigt. Prüfung: Kraftänderung ΔF Rapid gegen Exact (±5 %);
# wie im Fenster: Projekt aufbauen, speichern, über die Projektdatei rechnen.
import json                                                         # noqa: E402
import tempfile                                                     # noqa: E402

from build123d import Cylinder, export_step                         # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

import src.main as Mw                                               # noqa: E402
from src import waerme_luft as WL                                   # noqa: E402
from src.fem_api import Projekt, praezise_rechnen                   # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
work7 = tempfile.mkdtemp(prefix="fem_tr2_schraube_")
F_V7 = 10000.0
STAHL7 = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 12e-6, "lam": 50.0, "name": "Stahl"}
ALU7 = {"E": 70000.0, "nu": 0.33, "rho": 2.7, "alpha": 23e-6, "lam": 200.0, "name": "Aluminium"}


def _zyl(r, h, z0):
    return Pos(0, 0, z0) * Cylinder(r, h, align=(Align.CENTER, Align.CENTER, Align.MIN))


schraube7 = _zyl(12, 8, -8) + _zyl(4, 40, 0) + _zyl(12, 8, 40)
huelse7 = _zyl(10, 40, 0) - _zyl(5, 40, 0)
step7 = os.path.join(work7, "schraube_huelse.step")
export_step(Compound(children=[schraube7, huelse7]), step7)
w7 = Mw.MainWindow()
w7.on_import_cad(step7)
p7 = w7.cad_parts
i_s = 0 if abs(p7[0]["shape"].bounding_box().min.Z + 8.0) < 1e-3 else 1     # Schraube: reicht bis z = −8
i_h = 1 - i_s
w7.part_materials[i_s] = dict(STAHL7)
w7.part_materials[i_h] = dict(ALU7)
w7.material = dict(STAHL7)
w7.luft = dict(WL.standard(), aktiv=False)
for c_ in w7.contacts:
    c_["type"] = "bonded"
mantel7 = lambda f: "CYLINDER" in str(f.geom_type).upper() and abs(f.radius - 12.0) < 1e-3 and f.center().Z < 0  # noqa: E731
b7 = [G.bc("support", GLEIT, "", flaeche(p7, 2, -8.0, i_s)),
      G.bc("support", "Zylindrisch (radial/tangential/axial)", "", G.faces(p7, mantel7, part=i_s), cyl_lock=["tangential"]),
      G.bc("force", "Schraubenvorspannung (N)", F_V7, G.faces(p7, G.cylinder_r(4.0), part=i_s)) | {"part": i_s},
      temp(p7, 2, -8.0, 100.0, part=i_s), temp(p7, 2, 48.0, 23.0, part=i_s)]
for k_, b_ in enumerate(b7):
    b_.setdefault("key", f"s7_{k_}")
    b_["active"] = True
w7.bcs = b7
pfad7 = os.path.join(work7, "schraube_huelse.json")
with open(pfad7, "w", encoding="utf-8") as fh:
    json.dump(w7._collect_project_data(os.path.abspath(step7)), fh, ensure_ascii=False, indent=1)
w7.close()
check("Schraube in Hülse: 2 Bauteile, Kontakt Schraube ↔ Hülse im Verbund (Kopf und Mutter)",
      len(p7) == 2 and len(w7.contacts) >= 1 and all(c_["type"] == "bonded" for c_ in w7.contacts),
      f"{len(p7)} Bauteile, {len(w7.contacts)} Kontakt(e)")

t0 = time.perf_counter()
F_r, hin_r, Tmid_r = [float("nan")] * 2, "", float("nan")
pr7 = Projekt(pfad7)
try:
    r7 = pr7.loese(aufloesung=112)
    F_r = [r7.schritt(1).schraubenkraefte[0], r7.schraubenkraefte[0]]
    Tmid_r = float(np.asarray(r7.werte_an([[0.0, 0.0, 20.0]], "Temperatur (°C)")).reshape(-1)[0])
    hin_r = f"{r7.schritte} Schritte"
except Exception as ex_:                                            # noqa: BLE001 – Fehler ist das Prüfergebnis
    hin_r = f"Rapid-Fehler: {ex_}"[:300]
finally:
    pr7.schliessen()
dt_r7 = time.perf_counter() - t0
t0 = time.perf_counter()
F_e, hin_e, Tmid_e = [float("nan")] * 2, "", float("nan")
try:
    e7 = praezise_rechnen(pfad7, h_max=2.0)
    lf7 = e7.lastfall()
    F_e = [float(lf7.schritte[0]["bolt_forces"][0]), float(lf7.schritte[-1]["bolt_forces"][0])]
    Tmid_e = float(e7.werte_an([[0.0, 0.0, 20.0]], "nodal_temperature")[0])
    hin_e = f"{len(lf7.schritte)} Schritte " + " ".join(lf7.hinweise)[:200]
except Exception as ex_:                                            # noqa: BLE001
    hin_e = f"Exact-Fehler: {ex_}"[:300]
dt_e7 = time.perf_counter() - t0
dF_r, dF_e = F_r[1] - F_r[0], F_e[1] - F_e[0]
print(f"INFO Schraube in Hülse: Rapid F {F_r[0]:.1f} → {F_r[1]:.1f} N (ΔF {dF_r:.1f} N, T(z 20) {Tmid_r:.2f} °C, "
      f"{dt_r7:.1f} s, {hin_r}); Exact F {F_e[0]:.1f} → {F_e[1]:.1f} N (ΔF {dF_e:.1f} N, T(z 20) {Tmid_e:.2f} °C, "
      f"{dt_e7:.1f} s, {hin_e})", flush=True)
check("Schraube in Hülse: Schritt 1 beide Modi F = F_V (±2 %)", rel(F_r[0], F_V7) < 0.02 and rel(F_e[0], F_V7) < 0.02,
      f"Rapid {F_r[0]:.1f}, Exact {F_e[0]:.1f} N")
check("Schraube in Hülse: Temperatur in Schaftmitte Rapid gegen Exact (±1 K)", abs(Tmid_r - Tmid_e) <= 1.0,
      f"Rapid {Tmid_r:.3f}, Exact {Tmid_e:.3f} °C")
check("Schraube in Hülse: Schraubenkraft steigt beim Erwärmen (Aluminium dehnt sich stärker), ΔF Rapid gegen Exact ±5 %",
      dF_e > 0.0 and rel(dF_r, dF_e) <= 0.05, f"ΔF Rapid {dF_r:.1f} N, Exact {dF_e:.1f} N ({100 * (dF_r / dF_e - 1):+.2f} %)")

print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
print("ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
