"""Beispiel „Schnapphaken“ bauen und in Rapid rechnen (BS1, N131): Geometrie aus validation/cases/P18_Schnapphaken.stp
(eigenes Erzeugungsskript tests/erzeuge_faelle_pr6.py, build123d), Projekt aus validation/cases/P18_Schnapphaken.json,
Kontakt wie im Referenzfall (Reibung μ = 0,2, Haken PA6 – Gegenstück Stahl). Weg 3 mm (Rastfläche, 1 Schritt), damit die Reibung
sichtbar wird (bei 5,5 mm rastet der Haken ein, der Kontakt ist am Ende offen).

    venv\\Scripts\\python.exe tests\\beispiel_schnapphaken_bauen.py [--exact]

Ergebnis im Arbeitsordner (Ausgabe „ARBEITSORDNER“); von dort nach beispiele/schnapphaken/ übernehmen."""
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
if "--sichtbar" not in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
from PySide6.QtCore import QSettings, Qt                                                     # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: print("Meldung:", a[1], str(a[2])[:300], flush=True)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
import src.main as M                                                                         # noqa: E402
from ablauf import bedienung as B                                                            # noqa: E402

NAME = "Schnapphaken"
WEG = 3.0
work = tempfile.mkdtemp(prefix="fem_schnapphaken_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
M.MainWindow._autosave_path = lambda self: os.path.join(work, "autosave.json")
B.installiere()

ziel = os.path.join(work, NAME)
os.makedirs(ziel)
shutil.copyfile(os.path.join(ROOT, "validation", "cases", "P18_Schnapphaken.stp"), os.path.join(ziel, NAME + "_model.stp"))
with open(os.path.join(ROOT, "validation", "cases", "P18_Schnapphaken.json"), encoding="utf-8") as f:
    p = json.load(f)
p["cad_path"] = NAME + "_model.stp"
weg = next(b for b in p["bcs"] if b["type"] == "displacement")
weg["value"] = [-WEG, 0.0, 0.0]
weg.pop("schritte", None)
weg["display"] = f"Gegenstück einschieben ({WEG:g} mm)"
with open(os.path.join(ziel, NAME + ".json"), "w", encoding="utf-8") as f:
    json.dump(p, f, indent=1, ensure_ascii=False)

w = M.MainWindow()
w.resize(1500, 900)
w.show()
B.verarbeite(5)
B.datei_vorgeben(os.path.join(ziel, NAME + ".json"))
w.load_btn.click()
B.verarbeite(8)
print("Teile:", len(w.cad_parts), "Kontakte:", [(c["type"], c["mu"]) for c in w.contacts], "Modus:", w.modus, flush=True)
print("Voxelzahl:", w.res_spinbox.value(), flush=True)

t0 = time.perf_counter()
w.on_solve()
B.verarbeite(20)
B.warte(lambda: getattr(w, "computed_displacements", None) is not None and not getattr(w, "_solving", False), 1800)
zeit_rapid = time.perf_counter() - t0
r = w.computed_results
sr = r.get("support_reactions") or []
F = np.asarray(sr[0]["force"], float)
summ = ((r.get("contact") or {}).get("summary") or [{}])[0]
fn, fr = float(summ.get("normal_force", np.nan)), float(summ.get("friction_force", np.nan))
print(f"RAPID {zeit_rapid:.1f} s  R=({F[0]:.3f},{F[1]:.3f},{F[2]:.3f}) N  F_n {fn:.3f}  F_R {fr:.3f}  F_R/F_n {fr / fn:.4f}  "
      f"R_x/R_z {F[0] / F[2]:.4f}  vm_max {float(np.nanmax(np.asarray(r['nodal_stress_vm'], float))):.2f} MPa  "
      f"geschlossen {float(summ.get('closed_area', np.nan)):.2f} mm²", flush=True)
vid = w.on_save_snapshot("Schnapphaken – Rapid")
print("Variante Rapid:", vid, flush=True)
if "--exact" in sys.argv:
    QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
    B.verarbeite(10)
    t0 = time.perf_counter()
    QTest.mouseClick(w.solve_btn, Qt.LeftButton)
    B.warte(lambda: not w._praezise_laeuft, 5400)
    print(f"EXACT {time.perf_counter() - t0:.1f} s, Ergebnis: {w.praezise_ergebnis is not None}", flush=True)
    w.on_save_snapshot("Schnapphaken – Exact")
w.save_project_files(direkt=True)
print("ARBEITSORDNER:", ziel, flush=True)
os._exit(0)
