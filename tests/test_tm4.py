# testart: gpu
"""Paket TM4 (Spannung aus dem berechneten Temperaturfeld, Bericht, Export; Doku 60 § 4.4/§ 4.6, Doku 47).

Teil A – Exact (CalculiX, CPU; ohne Fenster über fem_api.praezise_rechnen, Projekt TH7/TH8 aus validation/cases):
 1. TH7 freier Stab, lineares Feld: Verlängerung α·∫ΔT dx, Spannung ≈ 0; TH8 gesperrter Stab, Gefälle über die Höhe:
    σ_xx(y) = −E·α·ΔT(y) (die Validierungsfälle selbst laufen in der Suite, hier die Kopplung im Detail).
 2. Das Mechanikergebnis enthält Temperatur und Wärmebilanz; Hinweis „Wärmedehnung berücksichtigt“ (kein „folgt später“).
 3. ΔT je Bauteil neben Wärme-Randbedingungen: es gilt nur das berechnete Feld (gleiches Ergebnis wie ohne ΔT), Hinweis.
 4. Lastschritte: Faktoren im gleichen Verhältnis (0,5/1) → halbe Verformung im Schritt 1 ohne zweite Wärmerechnung;
    verschiedene Verhältnisse → eigene Wärmerechnung des Schritts (gleich einer Einzelrechnung mit den Werten des Schritts).
 5. Fehlendes α bei berechnetem Feld → klare Meldung. Bezugstemperatur 0 gegen 23 °C gleiche Spannung bei gleichem ΔT.
Teil B – Rapid (GPU): ΔT je Bauteil neben Wärme-Randbedingungen wird nicht überlagert (gesperrter Stab: σ = −E·α·ΔT_Feld).
Teil C – Oberfläche/Bericht/Export (offscreen, wie im GUI): Prüfliste meldet ΔT + Wärme (Handgriff entfernt ΔT); Bericht mit
 Abschnitt „3.7 Temperatur“ in Rapid und Exact (Temperatur, Wärmebilanz, Bilder); Export CSV/VTU mit Temperatur,
 Temperaturänderung und Wärmestrom.
Teil D (XE1, TM4-Rest 3): Wärme-Randbedingung UND reibungsfreier Kontakt in einer Rechnung – zwei Stäbe Stirn an Stirn,
 Gleitlager, 123 °C an beiden Enden (Luft aus): σ_xx = −E·α·ΔT in beiden Stäben, Exact und Rapid (±5 %) aus der Projektdatei.
Aufruf: venv\\Scripts\\python.exe tests\\test_tm4.py"""
import copy
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import numpy as np                                                  # noqa: E402

from src.bc_arten import temperatur_bc, temperatur_speichern       # noqa: E402
from src.fem_api import praezise_rechnen                            # noqa: E402

CASES = os.path.join(ROOT, "validation", "cases")
ok = True
T_START = time.perf_counter()
work = tempfile.mkdtemp(prefix="fem_tm4_")


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


E, ALPHA = 210000.0, 1.2e-5
S1 = E * ALPHA * 100.0                                              # 252 MPa
NETZ = dict(h_max=5.0)


def projekt(fall):
    with open(os.path.join(CASES, fall + ".json"), encoding="utf-8") as fh:
        p = json.load(fh)
    p["cad_path"] = os.path.join(CASES, p["cad_path"])
    return p


def rechne(p, **kw):
    t0 = time.perf_counter()
    e = praezise_rechnen(p, **NETZ, **kw)
    return e, time.perf_counter() - t0


def u_x(e, pt, lf=None, schritt=None):
    l_ = e.lastfall(lf)
    f = l_.felder if schritt is None else l_.schritte[schritt - 1]
    from src.praezise.frd_lesen import Tet10Sonde
    if getattr(e, "_sonde", None) is None:
        e._sonde = Tet10Sonde(e.netz.knoten, e.netz.tets)
    return float(e._sonde.werte(np.asarray([pt], float), np.asarray(f["displacements"])[:, 0])[0])


def feld_an(e, name, pt, schritt=None):
    l_ = e.lastfall()
    f = l_.felder if schritt is None else l_.schritte[schritt - 1]
    from src.praezise.frd_lesen import Tet10Sonde
    if getattr(e, "_sonde", None) is None:
        e._sonde = Tet10Sonde(e.netz.knoten, e.netz.tets)
    return float(e._sonde.werte(np.asarray([pt], float), np.asarray(f[name], float))[0])


# ------------------------------------------------------------------------------------------------------------- A1
print("== A1 Exact TH7 freier Stab, lineares Feld; TH8 gesperrter Stab, Gefälle über die Höhe", flush=True)
p7 = projekt("TH7_Stab_frei_Temperaturfeld")
e7, dt = rechne(p7)
ux = u_x(e7, [100.0, 5.0, 5.0])
soll = ALPHA * (5000.0 - 25.0 / 3.0)
check("TH7: u_x am Ende = α·(∫ΔT dx − 25/3) = 0,0599 mm (±0,1 %)", rel(ux, soll) < 1e-3, f"{ux:.6f} mm, {dt:.1f} s")
vm = max(feld_an(e7, "nodal_stress_vm", pt) for pt in ([50, 5, 5], [100, 10, 10], [10, 2, 8]))
check("TH7: Spannung ≈ 0 (≤ 0,5 % von E·α·ΔT_max)", vm <= 5e-3 * S1, f"{vm:.3g} MPa")
p8 = projekt("TH8_Stab_gesperrt_Temperaturgefaelle")
e8, dt = rechne(p8)
abw = [abs(feld_an(e8, "nodal_stress_xx", [50.0, y, 5.0]) + S1 * (1.0 - y / 10.0)) for y in (2.0, 5.0, 8.0)]
check("TH8: σ_xx(y) = −E·α·ΔT(y) bei y = 2/5/8 mm (±1 % von E·α·ΔT_max)", max(abw) < 1e-2 * S1,
      f"größte Abweichung {max(abw):.3g} MPa, {dt:.1f} s")

# ------------------------------------------------------------------------------------------------------------- A2
print("== A2 Ergebnis: Temperatur und Wärmebilanz im Mechanikergebnis, Hinweise", flush=True)
f = e7.lastfall().felder
check("Mechanikergebnis enthält Temperatur, ΔT, Wärmestrom und Wärmebilanz",
      all(k in f for k in ("nodal_temperature", "nodal_delta_t", "nodal_heat_flux", "waermebilanz"))
      and not f.get("nur_waerme"), sorted(k for k in f if "temp" in k or "heat" in k or "waerme" in k))
hin = " ".join(e7.lastfall().hinweise)
check("Hinweis: Wärmedehnung aus der berechneten Temperatur berücksichtigt (kein „folgt später“)",
      "Wärmedehnung aus der berechneten Temperatur berücksichtigt" in hin and "folgt mit einer späteren" not in hin, hin[-240:])
dT = np.asarray(f["nodal_delta_t"])
check("Temperaturänderung gegen Bezug 23 °C: 0 … 100 K", abs(dT.min()) < 1e-6 and abs(dT.max() - 100.0) < 1e-6,
      f"{dT.min():.4g} … {dT.max():.4g}")

# ------------------------------------------------------------------------------------------------------------- A3
print("== A3 ΔT je Bauteil neben Wärme-Randbedingungen: es gilt nur das berechnete Feld", flush=True)
p8d = copy.deepcopy(p8)
p8d["bcs"].append(temperatur_speichern(temperatur_bc(0, 50.0)))
e8d, dt = rechne(p8d)
d_s = max(abs(feld_an(e8d, "nodal_stress_xx", [50.0, y, 5.0]) - feld_an(e8, "nodal_stress_xx", [50.0, y, 5.0]))
          for y in (2.0, 5.0, 8.0))
check("TH8 mit zusätzlichem ΔT = 50 K je Bauteil: gleiche Spannung wie ohne (≤ 1e-6 MPa)", d_s < 1e-6, f"Δσ {d_s:.2e} MPa, {dt:.1f} s")
hin = " ".join(e8d.lastfall().hinweise)
check("Hinweis nennt, dass ΔT je Bauteil nicht berücksichtigt wird", "ΔT je Bauteil bleibt unberücksichtigt" in hin, hin[-200:])

# ------------------------------------------------------------------------------------------------------------- A4
print("== A4 Lastschritte: Faktoren der Wärme-Randbedingungen je Schritt", flush=True)
p7h = copy.deepcopy(p7)
for b in p7h["bcs"]:
    if b["type"] == "thermal":
        b["schritte"] = {"1": 0.5, "2": 1.0}
e7h, dt = rechne(p7h)
l_ = e7h.lastfall()
u1, u2 = u_x(e7h, [100.0, 5.0, 5.0], schritt=1), u_x(e7h, [100.0, 5.0, 5.0], schritt=2)
check("Faktoren 0,5/1: u_x(Schritt 1) = 0,5·u_x(Schritt 2) (±0,1 %), Schritt 2 = Einzelrechnung",
      len(l_.schritte) == 2 and rel(u1, 0.5 * u2) < 1e-3 and rel(u2, ux) < 1e-3, f"{u1:.6f} / {u2:.6f} (Einzel {ux:.6f}), {dt:.1f} s")
check("proportionale Faktoren: keine zweite Wärmerechnung", not any(k.startswith("waerme_lf1_s") for k in e7h.zeiten),
      [k for k in e7h.zeiten if k.startswith("waerme")])
e7e, dt = rechne(p7h, ein_schritt=True)
ue1, ue2 = u_x(e7e, [100.0, 5.0, 5.0], schritt=1), u_x(e7e, [100.0, 5.0, 5.0], schritt=2)
check("Option „ein Schritt“ mit Faktoren 0,5/1: Feld wächst mit der Last (Schritt 1 = 50 %, Schritt 2 = 100 %, ±1 %)",
      len(e7e.lastfall().schritte) == 2 and rel(ue1, 0.5 * ux) < 1e-2 and rel(ue2, ux) < 1e-3, f"{ue1:.6f} / {ue2:.6f}, {dt:.1f} s")
# nicht proportional: warme Fläche in beiden Schritten, kalte Fläche (−77 °C) erst im Schritt 2
p7n = copy.deepcopy(p7)
th = [b for b in p7n["bcs"] if b["type"] == "thermal"]
kalt = next(b for b in th if b["value"] == 23.0)
kalt["value"] = -77.0
kalt["schritte"] = {"1": 0.0, "2": 1.0}
next(b for b in th if b["value"] == 123.0)["schritte"] = {"1": 1.0, "2": 1.0}
e7n, dt = rechne(p7n)
ua, ub = u_x(e7n, [100.0, 5.0, 5.0], schritt=1), u_x(e7n, [100.0, 5.0, 5.0], schritt=2)
p7b = copy.deepcopy(p7)
next(b for b in p7b["bcs"] if b["type"] == "thermal" and b["value"] == 23.0)["value"] = -77.0
e7b, _ = rechne(p7b)
ub_soll = u_x(e7b, [100.0, 5.0, 5.0])
check("nicht proportional: Schritt 1 = Feld nur mit warmer Fläche (= TH7), Schritt 2 = Einzelrechnung 123/−77 °C (±0,1 %)",
      rel(ua, ux) < 1e-3 and abs(ub - ub_soll) < 1e-3 * abs(ux), f"{ua:.6f} (TH7 {ux:.6f}); {ub:.6f} (Einzel {ub_soll:.6f}), {dt:.1f} s")
check("nicht proportional: eigene Wärmerechnung für Schritt 1", any(k.startswith("waerme_lf1_s1") for k in e7n.zeiten),
      [k for k in e7n.zeiten if k.startswith("waerme")])
# mehrere Lastfälle: warme Fläche 123 °C im Lastfall 1, 73 °C im Lastfall 2 (Lastfalltabelle) → halbes Feld, halbe Verformung
p7l = copy.deepcopy(p7)
next(b for b in p7l["bcs"] if b["type"] == "thermal" and b["value"] == 123.0)["load_cases"] = {"1": 123.0, "2": 73.0}
next(b for b in p7l["bcs"] if b["type"] == "thermal" and b["value"] == 23.0)["load_cases"] = {"1": 23.0, "2": 23.0}   # ohne Tabelle nur Lastfall 1
e7l, dt = rechne(p7l, lastfaelle=[1, 2])
ul1, ul2 = u_x(e7l, [100.0, 5.0, 5.0], lf=1), u_x(e7l, [100.0, 5.0, 5.0], lf=2)
check("zwei Lastfälle mit verschiedener Wärme (123/73 °C): u_x Lastfall 1 = TH7, Lastfall 2 = 0,5·u_x (±0,1 %)",
      rel(ul1, ux) < 1e-3 and rel(ul2, 0.5 * ux) < 1e-3, f"{ul1:.6f} / {ul2:.6f}, {dt:.1f} s")
# Standard ohne Faktoren, zweiter Schritt durch eine Kraft: Wärme wirkt nur im letzten Schritt
p7s = copy.deepcopy(p7)
h_ende = next(b for b in p7s["bcs"] if b["type"] == "thermal" and b["value"] == 23.0)["hashes"]
p7s["bcs"].append({"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)", "value": [0.0, 0.0, -0.001], "hashes": h_ende,
                   "key": "bc_kraft_schritte", "display": "Kraft", "torque_center": None, "schritte": {"1": 1.0, "2": 1.0}})
# nur um zwei Lastschritte zu erzeugen (0,001 N: ohne Wirkung auf u_x)
e7s, dt = rechne(p7s)
us1, us2 = u_x(e7s, [100.0, 5.0, 5.0], schritt=1), u_x(e7s, [100.0, 5.0, 5.0], schritt=2)
check("Standard (ohne Faktoren): Wärmedehnung nur im letzten Schritt (Schritt 1 ohne, Schritt 2 gleich Einzelrechnung)",
      len(e7s.lastfall().schritte) == 2 and abs(us1) < 1e-6 and rel(us2, ux) < 1e-3, f"{us1:.2e} / {us2:.6f}, {dt:.1f} s")

# ------------------------------------------------------------------------------------------------------------- A5
print("== A5 Werkstoff ohne α; Bezugstemperatur", flush=True)
p7a = copy.deepcopy(p7)
p7a["material"] = dict(p7a["material"], alpha=0.0)
try:
    rechne(p7a)
    check("ohne α: klare Meldung statt stillem Nullergebnis", False, "keine Meldung")
except Exception as ex:                                                  # noqa: BLE001
    t = str(getattr(ex, "meldung", ex))
    check("ohne α: klare Meldung statt stillem Nullergebnis", "α" in t and "Wärmedehnzahl" in t, t[:160])
p8b = copy.deepcopy(p8)
p8b["waerme"] = {"bezugstemperatur": 0.0, "anfangstemperatur": {}, "luft": (p8.get("waerme") or {}).get("luft")}   # TW1: Luft wie in p8
for b in p8b["bcs"]:
    if b["type"] == "thermal":
        b["value"] = b["value"] - 23.0
e8b, dt = rechne(p8b)
d_s = max(abs(feld_an(e8b, "nodal_stress_xx", [50.0, y, 5.0]) - feld_an(e8, "nodal_stress_xx", [50.0, y, 5.0]))
          for y in (2.0, 5.0, 8.0))
check("Bezug 0 °C mit um 23 K verschobenen Temperaturen: gleiche Spannung wie Bezug 23 °C (≤ 1e-3 MPa)", d_s < 1e-3,
      f"Δσ {d_s:.2e} MPa, {dt:.1f} s")

print(f"\nTeil A fertig nach {time.perf_counter() - T_START:.0f} s", flush=True)

# ------------------------------------------------------------------------------------------------------------- B
print("== B Rapid: ΔT je Bauteil neben Wärme-Randbedingungen wird nicht überlagert", flush=True)
import gui_like as G                                                # noqa: E402
from build123d import Align, Box                                    # noqa: E402

STAHL = {"E": E, "nu": 0.3, "rho": 7.85, "alpha": ALPHA, "lam": 50.0}
MIN3 = (Align.MIN,) * 3
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"


def flaeche(parts, axis, value):
    return G.faces(parts, G.plane_at(axis, value))


def gleitend(parts, axis, value):
    return G.bc("support", GLEIT, "", flaeche(parts, axis, value))


def temp(parts, axis, value, t):
    return G.bc("thermal", "Temperatur auf Fläche (°C)", t, flaeche(parts, axis, value), art="temp_flaeche",
                key=f"w_{axis}_{value}")


def rechne_rapid(parts, res, bcs, wbcs):
    vox, pitch = G.voxelize(parts, res)
    return vox, G.solve(parts, vox, pitch, bcs, material=STAHL, waerme_bcs=wbcs, bezug=23.0,
                        part_materials=[dict(STAHL) for _ in parts])


parts = G.import_shapes([Box(100, 10, 10, align=MIN3)])
wb = [temp(parts, 0, 0.0, 123.0), temp(parts, 0, 100.0, 123.0)]
lager = [gleitend(parts, 0, 0.0), gleitend(parts, 0, 100.0), gleitend(parts, 1, 0.0), gleitend(parts, 2, 0.0)]
t0 = time.perf_counter()
vox, r1 = rechne_rapid(parts, 50, lager, wb)
vox, r2 = rechne_rapid(parts, 50, lager + [temperatur_bc(0, 50.0)], wb)
c = vox.cells.reshape(-1, 9)[:, 1:]
m = np.zeros(vox.n_points, dtype=bool)
m[c.ravel()] = True
sxx1 = np.asarray(r1["nodal_stress_xx"], float)[m]
sxx2 = np.asarray(r2["nodal_stress_xx"], float)[m]
check("Rapid, gesperrter Stab, Feld ΔT 100 K: σ_xx = −E·α·ΔT (±0,1 %)",
      r1["converged"] and float(np.max(np.abs(sxx1 + S1))) <= 1e-3 * S1, f"{sxx1.min():.3f} … {sxx1.max():.3f} MPa")
check("Rapid: zusätzlich ΔT = 50 K je Bauteil ändert nichts (nicht überlagert, 150 K wären σ = −378 MPa)",
      float(np.max(np.abs(sxx2 - sxx1))) < 1e-3 and not r2.get("temperature"),     # float32-Rauschen ~2e-4 MPa, Überlagerung gäbe 126 MPa
      
      f"Δσ {float(np.max(np.abs(sxx2 - sxx1))):.2e} MPa, {time.perf_counter() - t0:.1f} s")
mw = r2.get("model_warnings") or []
check("Rapid: Hinweis in den Modellwarnungen", any("ΔT je Bauteil nicht berücksichtigt" in str(w_.get("title", "")) for w_ in mw),
      str([w_.get("title") for w_ in mw][:3]))

print(f"\nTeil B fertig nach {time.perf_counter() - T_START:.0f} s", flush=True)

# ------------------------------------------------------------------------------------------------------------- D
print("== D (XE1, TM4-Rest 3) Wärme-Randbedingung UND Kontakt in einer Rechnung: Zweikörper, Exact und Rapid", flush=True)
# Zwei Stäbe 50×10×10 mm Stirn an Stirn (x 0…50 und 50…100), reibungsfreier Kontakt (Wärme leitet ideal), Gleitlager an
# x = 0 (A), x = 100 (B), y = 0 und z = 0 (beide); Wärme: 123 °C auf x = 0 und x = 100, Luft aus → Feld überall 123 °C,
# ΔT = 100 K gegen die Bezugstemperatur 23 °C. Ausdehnung gesperrt → σ_xx = −E·α·ΔT in beiden Stäben, die Kraft geht über den
# Kontakt (Kontaktkraft = E·α·ΔT·A). Wie im Fenster: Projekt aufbauen, speichern, über die Projektdatei rechnen.
import src.main as Mw                                              # noqa: E402
from build123d import Compound, Pos, export_step                   # noqa: E402
from PySide6.QtWidgets import QApplication                         # noqa: E402
from src import waerme_luft as WL                                  # noqa: E402
from src.fem_api import Projekt                                    # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)
step_d = os.path.join(work, "tm4_d_zweistab.step")
export_step(Compound(children=[Box(50, 10, 10, align=MIN3), Pos(50, 0, 0) * Box(50, 10, 10, align=MIN3)]), step_d)
w = Mw.MainWindow()
w.on_import_cad(step_d)
pd = w.cad_parts
w.material = dict(w.material, E=E, nu=0.3, alpha=ALPHA)
w.luft = dict(WL.standard(), aktiv=False)
check("D: Kontakt automatisch erkannt (ein Paar)", len(w.contacts) == 1, str(w.contacts))
w.contacts[0]["type"] = "frictionless"
w.contacts[0]["mu"] = 0.0
bd = [gleitend(pd, 0, 0.0), gleitend(pd, 0, 100.0), gleitend(pd, 1, 0.0), gleitend(pd, 2, 0.0),
      temp(pd, 0, 0.0, 123.0), temp(pd, 0, 100.0, 123.0)]
for i_, b_ in enumerate(bd):
    b_.setdefault("key", f"d_{i_}")
    b_["active"] = True
w.bcs = bd
pfad_d = os.path.join(work, "tm4_d_zweistab.json")
with open(pfad_d, "w", encoding="utf-8") as fh:
    json.dump(w._collect_project_data(os.path.abspath(step_d)), fh, ensure_ascii=False, indent=1)
w.close()
PKT_D = [[25.0, 5.0, 5.0], [75.0, 5.0, 5.0]]
t0 = time.perf_counter()
sx_e, t_e, hin_e = [float("nan")] * 2, float("nan"), ""
try:
    e_d = praezise_rechnen(pfad_d, h_max=3.0)
    sx_e = [feld_an(e_d, "nodal_stress_xx", pt) for pt in PKT_D]
    t_e = feld_an(e_d, "nodal_temperature", [50.0, 5.0, 5.0])
    hin_e = " ".join(e_d.lastfall().hinweise)
except Exception as ex_:                                           # noqa: BLE001 – Fehler ist das Prüfergebnis
    hin_e = f"Exact-Fehler: {ex_}"[:300]
dt_e = time.perf_counter() - t0
check("D Exact: Temperatur an der Fuge 123 °C (±0,5 K)", abs(t_e - 123.0) <= 0.5, f"{t_e:.3f} °C, {dt_e:.1f} s {hin_e[:200]}")
check("D Exact: σ_xx = −E·α·ΔT = −252 MPa in beiden Stäben (±5 %)", all(rel(s_, -S1) <= 0.05 for s_ in sx_e),
      f"A {sx_e[0]:.1f}, B {sx_e[1]:.1f} MPa")
t0 = time.perf_counter()
pr_d = Projekt(pfad_d)
try:
    r_d = pr_d.loese(aufloesung=60)
    sx_r = [float(np.asarray(r_d.werte_an([pt], "Spannung XX (MPa)")).reshape(-1)[0]) for pt in PKT_D]
    kn_r = [round(float(k_.get("normal_force") or 0.0), 1) for k_ in r_d.kontakt]
except Exception as ex_:                                           # noqa: BLE001
    sx_r, kn_r = [float("nan")] * 2, [str(ex_)[:200]]
finally:
    pr_d.schliessen()
dt_r = time.perf_counter() - t0
check("D Rapid: σ_xx = −252 MPa in beiden Stäben (±5 %)", all(rel(s_, -S1) <= 0.05 for s_ in sx_r),
      f"A {sx_r[0]:.1f}, B {sx_r[1]:.1f} MPa, Kontakt-Normalkraft {kn_r} N (Hand {S1 * 100:.0f} N), {dt_r:.1f} s")
check("D Rapid ↔ Exact σ_xx ±5 %", all(rel(a_, b_) <= 0.05 for a_, b_ in zip(sx_r, sx_e)),
      f"{[f'{(a_ / b_ - 1) * 100:+.2f} %' for a_, b_ in zip(sx_r, sx_e)]}")
print(f"\nTeil D fertig nach {time.perf_counter() - T_START:.0f} s", flush=True)
print("ERGEBNIS:", "alle bestanden" if ok else "FEHLER", flush=True)
sys.exit(0 if ok else 1)
