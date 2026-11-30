# testart: gpu
"""P1B: Ergebnis-Zustand und Schutz der Oberfläche (H3/U1, H6, H7, H8, H9, H2-Anzeige) über die echte GUI (offscreen).
Aufruf: venv/Scripts/python.exe tests/test_p1b_zustand.py"""
import os, sys, tempfile, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PySide6.QtCore import Qt
app = QApplication(sys.argv)
import src.main as M
from src.geometry.importer import face_to_polydata

shown = []
for name in ("warning", "critical", "information"):
    setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: shown.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)

work = tempfile.mkdtemp(prefix="fem_p1b_")
from build123d import Box, export_step
step = os.path.join(work, "block.step")
export_step(Box(40, 20, 20), step)

w = M.MainWindow()
w.on_import_cad(step)
faces = w.cad_parts[0]["shape"].faces()
f_lo = min(faces, key=lambda f: f.center().X)
f_hi = max(faces, key=lambda f: f.center().X)
fe = lambda f: {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

w._apply_bc_to_selection("support", M.SUPPORT_TYPES[0], "", M.SUPPORT_TYPES[0], override_faces=[fe(f_lo)])
w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 1000.0, "1000 N", override_faces=[fe(f_hi)])
w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 10.0, "10 N", override_faces=[fe(f_hi)])
keys = [b["key"] for b in w.bcs]
check("H6: Schlüssel eindeutig", len(set(keys)) == 3, keys)
w.bcs = [b for b in w.bcs if b["key"] != keys[0]]
w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 5.0, "5 N", override_faces=[fe(f_hi)])
keys = [b["key"] for b in w.bcs]
check("H6: nach Löschen kein doppelter Schlüssel", len(set(keys)) == 3, keys)
w._apply_bc_to_selection("support", M.SUPPORT_TYPES[0], "", M.SUPPORT_TYPES[0], override_faces=[fe(f_lo)])
w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 1000.0, "1000 N", override_faces=[fe(f_hi)])
w.bcs = [b for b in w.bcs if b["value"] not in (10.0, 5.0)]

w.res_spinbox.setValue(24)
w.on_voxelize()
n1 = w.actors["voxel"][0].mapper.GetInput().n_cells
w.on_solve()
check("Rechnung liefert Ergebnis", w.computed_results is not None and w.computed_displacements is not None)
check("kein Band nach Rechnung", not w.stale_band.isVisibleTo(w) and not w._results_stale)

w.material["E"] = 100000.0
w._mark_results_stale("Test")
check("U1: Band nach Änderung", w.stale_band.isVisibleTo(w) and w._results_stale)
check("Ergebnis bleibt bei 'veraltet'", w.computed_results is not None)

# H9: inaktive BC wird nicht gerechnet
force = next(b for b in w.bcs if b["type"] == "force")
item = next(w.setup_model.item(r) for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).data() == force["key"])
item.setCheckState(Qt.Unchecked)
check("H9: Haken aus → active False, nicht in _active_bcs", force["active"] is False and force not in w._active_bcs())
check("H9: auch nicht im Lastfall", force not in w._bcs_for_load_case(1))
data = w._collect_project_data("x.step")
check("H9: im Projekt gespeichert", any(b["active"] is False for b in data["bcs"]))
item.setCheckState(Qt.Checked)
check("H9: Haken an → aktiv", force["active"] is True and force in w._active_bcs())

# H2: Modellwarnungen anzeigen
w.computed_results["model_warnings"] = [{"level": "warnung", "title": "Last ignoriert", "text": "Test", "bc_key": force["key"]},
                                        {"level": "hinweis", "title": "Info", "text": "", "bc_key": None}]
w._update_result_warnings()
titles = [x["title"] for x in w.result_warnings]
check("H2: Modellwarnungen in Hinweisen", "Last ignoriert" in titles and "Info" in titles, titles)
w._popup_model_warnings(w._model_warnings_from_results())
check("H2: Warnung als Dialogtext", "Last ignoriert" in getattr(w, "_last_model_warning_popup", ""))

# H3: Neu-Voxelisieren verwirft das Ergebnis
w.res_spinbox.setValue(32)
w.on_voxelize()
n2 = w.actors["voxel"][0].mapper.GetInput().n_cells
check("H3: Netz anders", n2 != n1, f"{n1} -> {n2}")
check("H3: Ergebnis verworfen", w.computed_results is None and w.computed_displacements is None and not w.actors.get("results"))
w.update_results_visualization()
w.on_solve()
check("H3: neu gelöst", w.computed_results is not None)

# H7: Fehler im Solver → Dialog mit Details, Ergebnis verworfen
import src.physics.solver as S
orig = S.WarpSolver.solve
def boom(self, *a, **k):
    raise RuntimeError("Absicht")
S.WarpSolver.solve = boom
shown.clear()
box_calls = []
orig_dlg = w._show_error_dialog
w._show_error_dialog = lambda t, s, d: box_calls.append((t, s, d))
w.on_solve()
S.WarpSolver.solve = orig
w._show_error_dialog = orig_dlg
check("H7: Fehlerdialog mit Traceback", len(box_calls) == 1 and "Absicht" in box_calls[0][1] and "Traceback" in box_calls[0][2])
check("H7: kein Ergebnis des vorigen Laufs", w.computed_results is None)

# Schwerkraft mit ungültigem Feld → Fehlermeldung
w.gravity_checkbox.setChecked(True)
w.grav_z.setText("abc")
box_calls.clear()
w._show_error_dialog = lambda t, s, d: box_calls.append((t, s, d))
w.on_solve()
w._show_error_dialog = orig_dlg
check("Schwerkraft ungültig: Fehlermeldung, nicht stillschweigend", len(box_calls) == 1 and "Schwerkraft" in box_calls[0][0])
check("Schwerkraft ungültig: nichts angehängt", not any(b.get("type") == "gravity" for b in w.bcs))
w.gravity_checkbox.setChecked(False)

# H8: Schließen während der Rechnung verweigert
from PySide6.QtGui import QCloseEvent
w._progress = object()
ev = QCloseEvent()
w.closeEvent(ev)
check("H8: Schließen während der Rechnung verweigert", not ev.isAccepted())
w._progress = None
w.setWindowModified(True)
ev = QCloseEvent()
w.closeEvent(ev)
check("H8: sonst akzeptiert (offscreen ohne Rückfrage)", ev.isAccepted())

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
