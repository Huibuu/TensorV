# testart: gpu
"""Paket TR1 (Temperaturmodul, Wärmerechnung im Modus Rapid, physics/waerme.py): Leitmatrix der Zelle, Oberfläche wie im
GUI (Wärme anlegen, Rapid rechnen, nur Wärme ohne Lager, Ergebnisliste, Ergebnisbaum mit Wärmebilanz, Prüfliste ohne den
TM1-Hinweis „Rapid folgt“), Wärme + Mechanik, Lastfälle, Baugruppe im Verbund (Reihenschaltung zweier Werkstoffe),
Bauteil ohne Temperatur/Konvektion (klare Meldung), Gitterausrichtung, Rechenzeit Wärme gegen Mechanik (Kragbalken
≈ 1 Mio. Voxel, nur Information – kein Zeitziel, Entscheid).
Aufruf: venv/Scripts/python.exe tests/test_tr1.py"""
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np

from src.bc_arten import Art
from src.physics import waerme as WR

work = tempfile.mkdtemp(prefix="fem_tr1_")
ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


# ---------------------------------------------------------------------------------------------- 1) Element
print("== 1 Leitmatrix der Zelle (trilineares Hexaeder)", flush=True)
h = np.array([1.0, 2.0, 0.5])
A27 = WR.punkt_matrizen(h)
K = A27.sum(axis=0)
check("Zeilensummen 0 (konstante Temperatur ohne Wärmestrom), symmetrisch",
      np.abs(K.sum(axis=1)).max() < 1e-12 and np.allclose(K, K.T), f"{np.abs(K.sum(axis=1)).max():.1e}")
# lineares Feld T = a·x: Wärmestrom über die Zelle = λ·a·A_quer, Energie ½ Tᵀ K T = ½ a² V
xyz = WR._HEX * h
for d in range(3):
    T = xyz[:, d] * 3.0
    check(f"lineares Feld in Richtung {'xyz'[d]}: Tᵀ K T = a²·V (exakt)", rel(T @ K @ T, 9.0 * np.prod(h)) < 1e-12,
          f"{T @ K @ T:.6g} / {9.0 * np.prod(h):.6g}")
g0 = WR.mitten_gradient(h)
check("Gradient in der Zellmitte eines linearen Felds exakt", np.allclose(g0 @ (xyz @ [1.0, -2.0, 0.5]), [1.0, -2.0, 0.5]))
check("Gewichte der 27 Punkte: Summe 8", abs(WR._gp_gewicht27().sum() - 8.0) < 1e-12)

# ---------------------------------------------------------------------------------------------- 2) Oberfläche
print("== 2 Oberfläche wie im GUI (Rapid, nur Wärme)", flush=True)
from PySide6.QtWidgets import QApplication, QMessageBox                                       # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
ausnahmen = []
_alt_hook = sys.excepthook


def _hook(t, v, tb):
    import traceback
    ausnahmen.append("".join(traceback.format_exception(t, v, tb))[-300:])
    _alt_hook(t, v, tb)


sys.excepthook = _hook
import src.main as M                                                                          # noqa: E402
from src.geometry.importer import face_to_polydata                                            # noqa: E402
from build123d import Box, Compound, Cylinder, Location, export_step                          # noqa: E402

fehlerdialoge = []


def pump(n=5):
    for _ in range(n):
        app.processEvents()


def ent(f, i=0):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def fenster(step, res):
    w_ = M.MainWindow()
    w_.luft_setzen(aktiv=False)   # TW1
    w_.resize(1500, 900)
    w_.show()
    pump()
    w_._show_error_dialog = lambda title, short_text, details="": fehlerdialoge.append((title, short_text))
    w_.on_import_cad(step)
    pump()
    w_.res_spinbox.setValue(res)
    return w_


def baum(w_):
    out = []
    for r in range(w_.eval_model.rowCount()):
        it = w_.eval_model.item(r)
        out.append(it.text())
        out += ["  " + it.child(j).text() for j in range(it.rowCount())]
    return out


def rechne(w_):
    t = time.perf_counter()
    w_.on_solve()
    pump()
    return time.perf_counter() - t


def T_an(w_, pkt, feld="nodal_temperature"):
    from src.physics.field_mapping import VoxelFieldMapper
    vox = w_.actors["voxel"][0].mapper.GetInput()
    return float(VoxelFieldMapper(vox).interpolate(np.asarray([pkt], float), {"v": np.asarray(w_.computed_results[feld])})["v"][0])


step = os.path.join(work, "stab.step")
export_step(Box(100, 10, 10), step)
w = fenster(step, 100)
fs = w.cad_parts[0]["shape"].faces()
f_x0, f_x1 = min(fs, key=lambda f: f.center().X), max(fs, key=lambda f: f.center().X)
X0 = f_x0.center().X
w.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(f_x0)])
w.waerme_anlegen(Art.KONVEKTION, 50.0, 20.0, faces=[ent(f_x1)])
material_std = dict(w.material)                                   # TW1 (N15): der Standard hat jetzt λ – der alte ohne Wärmewerte meldet es
w.material = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
pp = w._pruefpunkte()
check("Prüfliste Rapid, nur Wärme: kein „Keine Lagerung“, kein Hinweis „Rapid folgt“, λ fehlt (Werkstoff ohne λ) mit Handgriff",
      not any("Keine Lagerung" in p.text for p in pp) and not any("Rapid folgt" in p.text for p in pp)
      and any(p.stufe == "fehler" and "Wärmeleitfähigkeit" in p.text and p.beheben for p in pp), [p.text[:50] for p in pp])
w.material = material_std
w.part_materials[0] = dict(w._part_material(0), lam=50.0, alpha=1.2e-5)
pp = w._pruefpunkte()
check("Prüfliste nach λ = 50: keine Fehler, keine Warnung „Keine Last“", not any(p.stufe == "fehler" for p in pp)
      and not any("Keine Last" in p.text for p in pp), [p.text[:60] for p in pp])
t_gui = rechne(w)
res = w.computed_results or {}
check("Rapid, nur Wärme: Rechnung fertig, Ergebnis mit Temperatur", "nodal_temperature" in res and res.get("nur_waerme"),
      f"{t_gui:.1f} s, Meldungen {meldungen[-1:]}, Fehler {fehlerdialoge[-1:]}")
if "nodal_temperature" in res:
    TL, T0, Tm = T_an(w, [X0 + 100.0, 0, 0]), T_an(w, [X0, 0, 0]), T_an(w, [X0 + 50.0, 0, 0])
    check("V2: T(L) = 92,73 °C, T(0) = 100 °C, T(L/2) = 96,36 °C (±0,5 %)",
          rel(TL, 92.727) < 5e-3 and rel(T0, 100.0) < 1e-6 and rel(Tm, 96.364) < 5e-3, f"{TL:.4f} / {T0:.4f} / {Tm:.4f}")
    check("V2: Wärmestromdichte 3,636 kW/m² (±1 %)", rel(T_an(w, [X0 + 50.0, 0, 0], "nodal_heat_flux"), 3636.4) < 1e-2,
          f"{T_an(w, [X0 + 50.0, 0, 0], 'nodal_heat_flux'):.1f} W/m²")
    check("nur Wärme: Verschiebung 0, Spannung 0", not np.any(res["displacements"]) and not np.any(res["nodal_stress_vm"]), "")
    items = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    from src.praezise.waerme import FELDER as WFELDER                                         # noqa: E402
    check("Ergebnisliste: Temperatur, ΔT, Wärmestromdichte (Betrag, X/Y/Z), Gefälle; Temperatur gewählt",
          all(n in items for n in WFELDER.values()) and w.result_combo.currentText() == "Temperatur (°C)",
          w.result_combo.currentText())
    grp = [w.result_group_combo.itemText(i) for i in range(w.result_group_combo.count())]
    check("Ergebnisgruppe „Temperatur“", any(g.startswith("Temperatur") for g in grp), grp)
    sf = getattr(w, "result_surface", None)
    sw = None if sf is None or "Temperatur (°C)" not in sf.point_data else np.asarray(sf.point_data["Temperatur (°C)"])
    check("Farbbild: Temperatur auf der CAD-Oberfläche 92,7 … 100 °C", sw is not None and abs(float(sw.min()) - 92.73) < 0.2
          and abs(float(sw.max()) - 100.0) < 0.05, "" if sw is None else f"{sw.min():.3f} … {sw.max():.3f}")
    b_ = baum(w)
    check("Ergebnisbaum: Wärmebilanz (Rapid) mit Flächen, Summen, Abweichung", any("Wärmebilanz (Rapid" in t for t in b_)
          and any("Abweichung" in t for t in b_) and any("Summe zugeführt" in t for t in b_), [t for t in b_ if " W" in t][:5])
    bil = res["waermebilanz"]
    check("Bilanz: zugeführt 0,3636 W (±1 %), Abweichung < 1 %", rel(bil["zugefuehrt_w"], 0.36364) < 1e-2
          and bil["abweichung_prozent"] < 1.0, f"{bil['zugefuehrt_w']:.5f} W, {bil['abweichung_prozent']:.3g} %")
    w.result_combo.setCurrentText("Wärmestromdichte (W/m²)")
    pump()
    check("Anzeige wechselt auf Wärmestromdichte", w.active_scalar == "Wärmestromdichte (W/m²)", w.active_scalar)
    try:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from foto_hilfe import foto
        os.makedirs(os.path.join(ROOT, "screenshots", "ergebnisse"), exist_ok=True)
        w.result_combo.setCurrentText("Temperatur (°C)")
        pump()
        foto(w, os.path.join(ROOT, "screenshots", "ergebnisse", "TR1_temperatur_stab.png"))
    except Exception as e:                                                                    # noqa: BLE001
        print("Bild nicht möglich:", e)

print("== 3 Wärme + Mechanik, Lastfälle", flush=True)
w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(f_x0)])
w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -100.0], "Vektor [0.0, 0.0, -100.0] N",
                         override_faces=[ent(f_x1)])
rechne(w)
res = w.computed_results or {}
check("Wärme + Mechanik: Spannung und Temperatur im selben Ergebnis",
      np.max(np.asarray(res.get("nodal_stress_vm", [0]))) > 0 and "nodal_temperature" in res and not res.get("nur_waerme")
      and rel(T_an(w, [X0 + 100.0, 0, 0]), 92.727) < 5e-3, "")
# seit TR2 (v5.3.29): die Spannungen enthalten die Wärmedehnung des Felds – kein Hinweis „noch nicht“ mehr
check("TR2: Spannungen enthalten die Wärmedehnung des Felds (Feld je Bauteil gemeldet, kein Hinweis „noch nicht“)",
      bool(res.get("temperatur_feld")) and not any("Wärmedehnung aus der berechneten Temperatur" in (m_.get("text") or "")
                                                   for m_ in res.get("model_warnings") or []), res.get("temperatur_feld"))
# Lastfalltabelle: Temperatur in Lastfall 2 = 60 °C
tb = next(b for b in w.bcs if b.get("type") == "thermal" and b.get("art") == Art.TEMP_FLAECHE.value)
tb["load_cases"] = {"1": 100.0, "2": 60.0}
for b in w.bcs:
    if b.get("type") == "force":
        b["load_cases"] = {"1": [0.0, 0.0, -100.0], "2": [0.0, 0.0, -100.0]}
    elif b.get("art") == Art.KONVEKTION.value:          # Konvektion: h in beiden Lastfällen (Tabelle, 0 = aus)
        b["load_cases"] = {"1": b["value"], "2": b["value"]}
w._sync_load_case_columns()
rechne(w)
lcr = getattr(w, "load_case_results", {}) or {}
if 1 in lcr and 2 in lcr:
    q1 = lcr[1]["waermebilanz"]["zugefuehrt_w"]
    q2 = lcr[2]["waermebilanz"]["zugefuehrt_w"]
    check("Lastfälle: Lastfall 2 mit 60 °C → Wärmestrom (60 − 20)/(100 − 20) = halb so groß", rel(q2 / q1, 0.5) < 1e-3,
          f"{q1:.5f} / {q2:.5f} W")
else:
    check("Lastfälle: zwei Ergebnisse", False, list(lcr))

print("== 4 Baugruppe im Verbund: Stahl + Aluminium in Reihe", flush=True)
step2 = os.path.join(work, "zwei.step")
export_step(Compound([Box(50, 10, 10).moved(Location((25, 0, 0))), Box(50, 10, 10).moved(Location((75, 0, 0)))]), step2)
w2 = fenster(step2, 100)
n_teile = len(w2.cad_parts)
check("zwei Bauteile importiert", n_teile == 2, n_teile)
if n_teile == 2:
    w2.part_materials[0] = dict(w2._part_material(0), lam=50.0)
    w2.part_materials[1] = dict(w2._part_material(1), lam=200.0)
    fa = w2.cad_parts[0]["shape"].faces()
    fb = w2.cad_parts[1]["shape"].faces()
    a0 = min(fa, key=lambda f: f.center().X)
    b1 = max(fb, key=lambda f: f.center().X)
    xa, xb = a0.center().X, b1.center().X
    w2.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(a0, 0)])
    w2.waerme_anlegen(Art.TEMP_FLAECHE, 0.0, faces=[ent(b1, 1)])
    # ohne Kontakt: Bauteile tauschen keine Wärme → klare Meldung statt falscher Zahl
    w2.contacts = []
    fehlerdialoge.clear()
    rechne(w2)
    r0 = w2.computed_results or {}
    check("ohne Verbund: kein Wärmeaustausch – Bauteil 1 überall 100 °C, Bauteil 2 überall 0 °C",
          "nodal_temperature" in r0 and abs(T_an(w2, [xa + 40.0, 0, 0]) - 100.0) < 1e-6
          and abs(T_an(w2, [xb - 40.0, 0, 0])) < 1e-6, fehlerdialoge[-1:])
    w2.contacts = [{"part_a": 0, "part_b": 1, "type": "bonded"}]
    w2._refresh_contact_items()
    fehlerdialoge.clear()
    rechne(w2)
    r2 = w2.computed_results or {}
    if "nodal_temperature" in r2:
        # Reihe: q = ΔT/(L1/λ1 + L2/λ2) = 100/(1 + 0,25) = 80 mW/mm²; Gefälle 1,6 K/mm (Stahl), 0,4 K/mm (Alu);
        # Fuge T = 100 − 1,6·50 = 20 °C; Messpunkte 0,3 mm vor und hinter der Fuge
        Tf = T_an(w2, [0.5 * (xa + xb) - 0.3, 0, 0])
        Tf2 = T_an(w2, [0.5 * (xa + xb) + 0.3, 0, 0])
        Ta = T_an(w2, [xa + 25.0, 0, 0])
        check("Verbund leitet ideal: 0,3 mm vor/hinter der Fuge 20,48/19,88 °C, T(25) = 60 °C (±2 %, Fuge ±0,1 K)",
              abs(Tf - 20.48) < 0.1 and abs(Tf2 - 19.88) < 0.1 and rel(Ta, 60.0) < 2e-2,
              f"Fuge {Tf:.3f} / {Tf2:.3f} °C, T(25) {Ta:.3f} °C, {r2.get('waerme_info', {}).get('verbund_punkte')} Kopplungspunkte")
        check("Wärmestrom 8 W über beide Flächen (±2 %), Bilanz < 1 %", rel(r2["waermebilanz"]["zugefuehrt_w"], 8.0) < 2e-2
              and r2["waermebilanz"]["abweichung_prozent"] < 1.0,
              f"{r2['waermebilanz']['zugefuehrt_w']:.4f} W, {r2['waermebilanz']['abweichung_prozent']:.3g} %")
    else:
        check("Verbund: Rechnung fertig", False, fehlerdialoge[-1:])
    # Bauteil 2 ohne Temperatur/Konvektion und ohne Verbund → Meldung
    w2.contacts = []
    w2.bcs = [b for b in w2.bcs if not (b.get("type") == "thermal" and (b.get("face_entries") or [{}])[0].get("part_idx") == 1)]
    fehlerdialoge.clear()
    rechne(w2)
    check("Bauteil ohne Temperatur/Konvektion und ohne Verbund: klare Meldung mit Abhilfe",
          any("Temperatur oder Konvektion" in t[1] for t in fehlerdialoge), [t[1][:120] for t in fehlerdialoge][-1:])

print("== 5 Rechenzeit Wärme gegen Mechanik (Kragbalken mit Loch, ≈ 1 Mio. Voxel)", flush=True)
step3 = os.path.join(work, "balken.step")
export_step(Box(200, 40, 20) - Cylinder(8, 20), step3)
w3 = fenster(step3, 380)
w3.part_materials[0] = dict(w3._part_material(0), lam=50.0, alpha=1.2e-5)
fs3 = w3.cad_parts[0]["shape"].faces()
g0, g1 = min(fs3, key=lambda f: f.center().X), max(fs3, key=lambda f: f.center().X)
w3._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(g0)])
w3._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], "Vektor [0.0, 0.0, -1000.0] N",
                          override_faces=[ent(g1)])
w3.on_voxelize()
pump()
n_vox = w3.actors["voxel"][0].mapper.GetInput().n_cells
t_mech = rechne(w3)                                     # nur Mechanik
w3.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(g0)])
w3.waerme_anlegen(Art.KONVEKTION, 25.0, 20.0, faces=[ent(f) for f in fs3 if f is not g0])
t_beide = rechne(w3)
r3 = w3.computed_results or {}
wi = r3.get("waerme_info") or {}
t_w = float(wi.get("zeit_s", float("nan")))
print(f"INFO {n_vox} Voxel: Mechanik allein {t_mech:.1f} s, mit Wärme {t_beide:.1f} s, Wärme {t_w:.2f} s "
      f"(CG {wi.get('iterationen')} Iterationen {wi.get('zeit_cg_s', 0):.2f} s, Aufbau {wi.get('zeit_aufbau_s', 0):.2f} s), "
      f"Bilanz {r3.get('waermebilanz', {}).get('abweichung_prozent', float('nan')):.3g} %", flush=True)
# WR1 (Entscheid, wie TR3 für Exact): kein Zeitziel für die Wärmerechnung – die Prüfung
# „Wärme < 20 % der Mechanik“ entfällt (das Ziel war ohne Auftrag des Nutzers gesetzt); die Zeit bleibt als Information.
print(f"INFO Rechenzeit Wärme {t_w:.2f} s, Mechanik {t_mech:.1f} s ({100 * t_w / max(t_mech, 1e-9):.1f} %), "
      f"{n_vox / 1e6:.2f} Mio. Voxel", flush=True)
check("Kragbalken mit Konvektion: Bilanz < 1 %, konvergiert", r3.get("waermebilanz", {}).get("abweichung_prozent", 99) < 1.0
      and wi.get("konvergiert"), f"{wi.get('residuum')}")
try:
    w3.result_combo.setCurrentText("Temperatur (°C)")
    pump()
    foto(w3, os.path.join(ROOT, "screenshots", "ergebnisse", "TR1_temperatur_kragbalken.png"))
except Exception as e:                                                                        # noqa: BLE001
    print("Bild nicht möglich:", e)
check("keine Ausnahme in der Oberfläche (Qt-Slots)", not ausnahmen, ausnahmen[:2])

print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
print("ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
