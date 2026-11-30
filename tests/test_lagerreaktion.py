# testart: gpu
"""F1/F4 : Lagerreaktionen je Lager, Kräftebilanz und Festigkeitsfelder – über die echte GUI (offscreen)
am Validierungsfall T02 (Kragbalken 200 × 20 × 20 mm, F = −1000 N in z am Ende, Baustahl Re 235 MPa).
Aufruf: venv\\Scripts\\python.exe tests\\test_lagerreaktion.py

Geprüft: Reaktion = −Last (Kraft ≤ 0,1 %), Moment um den Flächenschwerpunkt = F·L (≤ 1 %), Gruppe „Lagerreaktionen“
mit Zeile „Kräftebilanz“ im Auswertungsbaum, Felder „Sicherheit gegen Fließen“ (gekappt bei 10) und „Auslastung“,
Auslastungszeile je Bauteil.
"""
import os
import sys
import json
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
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


from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox      # noqa: E402
app = QApplication(sys.argv)
import src.main as M                                                      # noqa: E402

CD = os.path.join(ROOT, "validation", "cases")
case = "T02_Kragbalken_KraftVektor"
d = json.load(open(os.path.join(CD, case + ".json"), encoding="utf-8"))
d["cad_path"] = os.path.join(CD, d["cad_path"])
proj = os.path.join(tempfile.mkdtemp(), case + ".json")
json.dump(d, open(proj, "w", encoding="utf-8"))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (proj, ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: None))
w = M.MainWindow()
w.on_load_project()
w.material["Re"] = 235.0                       # T02 hat keine Streckgrenze hinterlegt
w.on_solve()
r = w.computed_results

recs = r.get("support_reactions") or []
check("Ergebnis enthält genau eine Lagerreaktion", len(recs) == 1, len(recs))
F = np.asarray(recs[0]["force"]) if recs else np.zeros(3)
Mo = np.asarray(recs[0]["moment"]) if recs else np.zeros(3)
dev = abs(F[2] - 1000.0) / 1000.0 * 100
check("Reaktion Fz = −Last (≤ 0,1 %)", dev <= 0.1 and abs(F[0]) < 1.0 and abs(F[1]) < 1.0, f"F = {F.round(3)} N, Abw. {dev:.4f} %")
my = -200.0 * 1000.0
devm = abs(Mo[1] - my) / abs(my) * 100
check("Moment My = −F·L um den Flächenschwerpunkt (≤ 1 %)", devm <= 1.0, f"M = {Mo.round(0)} Nmm, Abw. {devm:.3f} %")


def tree_texts():
    out = []

    def walk(it):
        out.append(it.text())
        for i in range(it.rowCount()):
            walk(it.child(i))
    for i in range(w.eval_model.rowCount()):
        walk(w.eval_model.item(i))
    return out


tx = tree_texts()
check("Baum: Gruppe „Lagerreaktionen“", "Lagerreaktionen" in tx)
bal = [t for t in tx if t.startswith("Kräftebilanz")]
check("Baum: Zeile „Kräftebilanz“ mit aufgebracht / Reaktion / Abweichung",
      len(bal) == 1 and "aufgebracht" in bal[0] and "Reaktion" in bal[0] and "Abweichung" in bal[0], bal)

vox = w.actors["voxel"][0].mapper.GetInput()
check("Feld „Sicherheit gegen Fließen“ vorhanden", M.SAFETY_NAME in vox.point_data)
check("Feld „Auslastung“ vorhanden", M.UTIL_NAME in vox.point_data)
if M.SAFETY_NAME in vox.point_data:
    sf = np.asarray(vox.point_data[M.SAFETY_NAME])
    ut = np.asarray(vox.point_data[M.UTIL_NAME])
    vm = np.asarray(vox.point_data["Spannung Von-Mises (MPa)"])
    check("Sicherheit gekappt bei 10", float(np.nanmax(sf)) <= 10.0 + 1e-9, f"max {np.nanmax(sf):.2f}")
    i = int(np.argmax(vm))
    check("Auslastung = σ_vM/Re", abs(ut[i] - 100.0 * vm[i] / 235.0) < 1e-3 * max(ut[i], 1.0), f"{ut[i]:.2f} %")
    check("Sicherheit·Auslastung = 100 (wo nicht gekappt)", abs(sf[i] * ut[i] - 100.0) < 1e-2 or sf[i] >= 10.0,
          f"{sf[i] * ut[i]:.3f}")
check("Ergebnisart in Auswahl", w.result_combo.findText(M.SAFETY_NAME) >= 0 and w.result_combo.findText(M.UTIL_NAME) >= 0)
check("Baum: Auslastung je Bauteil", any("Auslastung" in t and "%" in t for t in tx))

# Orientierungsprobe (G3, Zweitprüfung 18.10.): Lagerfläche mit nach innen gedrehter Triangulierung → Stichprobe erkennt
# das, warnt und prüft alle Dreiecke; Spannungen an der Lagerfläche wie mit richtig orientierter Fläche
szz_ref = np.asarray(r["nodal_stress_zz"], dtype=np.float64).copy()
sxx_ref = np.asarray(r["nodal_stress_xx"], dtype=np.float64).copy()
warn_ref = [x for x in (r.get("model_warnings") or []) if x.get("title") == "Flächenorientierung korrigiert"]
check("richtig orientierte Lagerfläche: keine Orientierungswarnung", not warn_ref, warn_ref)
sup = [b for b in w.bcs if b.get("type") == "support"]
for b in sup:
    b["face_mesh"] = b["face_mesh"].extract_surface().triangulate().flip_faces()
w.on_solve()
r2 = w.computed_results
warn2 = [x for x in (r2.get("model_warnings") or []) if x.get("title") == "Flächenorientierung korrigiert"]
check("umgedrehte Lagerfläche: Orientierungswarnung", len(warn2) == 1, warn2)
szz2 = np.asarray(r2["nodal_stress_zz"], dtype=np.float64)
sxx2 = np.asarray(r2["nodal_stress_xx"], dtype=np.float64)
dmax = max(float(np.nanmax(np.abs(szz2 - szz_ref))), float(np.nanmax(np.abs(sxx2 - sxx_ref))))
ref = float(np.nanmax(np.abs(sxx_ref)))
check("umgedrehte Lagerfläche: Spannungen gleich (≤ 1e-6 des Maximums)", dmax <= 1e-6 * ref,
      f"max. Abweichung {dmax:.3g} MPa bei σxx,max {ref:.1f} MPa")

# Bauteil ohne Re: kein Feld
w.material.pop("Re", None)
w.part_materials.clear()
w._add_safety_fields(vox)
check("ohne Re: kein Sicherheitsfeld", M.SAFETY_NAME not in vox.point_data and M.UTIL_NAME not in vox.point_data)

print("ERGEBNIS: " + ("ALLE BESTANDEN" if ok else "FEHLER"), flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
