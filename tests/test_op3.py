# testart: cpu
r"""
Paket OP3 (Runde O): U133 Kraft 0 sofort rot (Eingabeprüfung), Drehmoment-Pfeil folgt Lastfall/Schritt, U137 (Gitter
ausrichten ohne Modell meldet sich, Pfad und Punkt-Inspektor nie gleichzeitig, F1-Tooltip ohne Dateinamen),
STL-Import: gekrümmte Fläche braucht mindestens drei verschiedene Normalen (P18-Haken).

Aufruf: venv\Scripts\python.exe tests\test_op3.py     (offscreen, keine Rechnung, keine GPU)
"""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


import numpy as np                                                                           # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
from src.ui.input_check import check_text                                                    # noqa: E402
from src.geometry.stl_import import _zu_wenige_richtungen                                    # noqa: E402

# --- U133: Kraft 0 sofort rot (Art "ungleich_null_leer_ok"), leer und andere Werte bleiben gültig
check("U133: 0 ist ungültig", check_text("0", "ungleich_null_leer_ok") is not None)
check("U133: 0,0 ist ungültig", check_text("0,0", "ungleich_null_leer_ok") is not None)
check("U133: leer gültig", check_text("", "ungleich_null_leer_ok") is None)
check("U133: -5 gültig", check_text("-5", "ungleich_null_leer_ok") is None)
check("U133: Art darf eine Funktion sein", check_text("0", lambda: "zahl_leer_ok") is None)
check("U133: Buchstaben bleiben ungültig", check_text("abc", "ungleich_null_leer_ok") is not None)

# --- STL: zwei Ebenen (60° Ecke) sind kein Zylinder; ein Fächer von Normalen schon
n2 = np.array([[0, 0, 1], [0, 0, 1], [np.sin(np.radians(60)), 0, np.cos(np.radians(60))], [np.sin(np.radians(60)), 0, np.cos(np.radians(60))]])
n3 = np.array([[np.sin(np.radians(a)), 0, np.cos(np.radians(a))] for a in (0, 20, 40, 60)])
check("STL: zwei Normalenrichtungen beweisen keine Krümmung", _zu_wenige_richtungen(n2))
check("STL: vier verschiedene Normalen genügen", not _zu_wenige_richtungen(n3))

import src.main as M                                                                          # noqa: E402
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: QMessageBox.Yes))
w = M.MainWindow()

# --- U137: Gitter ausrichten ohne Modell meldet sich
w.statusBar().clearMessage()
w.on_grid_frame_auto()
check("U137: Gitter ausrichten ohne Modell meldet sich", "Modell" in w.statusBar().currentMessage(), w.statusBar().currentMessage())

# --- U137: Pfad und Punkt-Inspektor nie gleichzeitig
w.path_btn.setChecked(True)
w.point_inspector_btn.setChecked(True)
check("U137: Punkt-Inspektor schaltet Pfad aus", w.point_inspector_btn.isChecked() and not w.path_btn.isChecked())
w.path_btn.setChecked(True)
check("U137: Pfad schaltet Punkt-Inspektor aus", w.path_btn.isChecked() and not w.point_inspector_btn.isChecked())
w.path_btn.setChecked(False)

# --- U137: F1-Tooltip ohne interne Dateinamen
tips = [b.toolTip() for b in w.findChildren(__import__("PySide6.QtWidgets", fromlist=["QToolButton"]).QToolButton) if "F1: Hilfe" in b.toolTip()]
check("U137: F1-Tooltips ohne Dateinamen", len(tips) > 0 and not any(".md" in t for t in tips), f"{len(tips)} Tooltips")

# --- Drehmoment-Pfeil folgt Lastfall/Schritt
from build123d import Box, export_step                                                       # noqa: E402
from src.geometry.importer import face_to_polydata                                           # noqa: E402
step = os.path.join(tempfile.mkdtemp(prefix="fem_op3_"), "q.step")
export_step(Box(40, 20, 10), step)
w.on_import_cad(step)
f_max = max(w.cad_parts[0]["shape"].faces(), key=lambda f: f.center().X)
w._apply_bc_to_selection("force", "Drehmoment Vektor (Nm)", [0.0, 0.0, 50.0], "x",
                         override_faces=[{"face": f_max, "hash": M.face_hash(f_max), "mesh": face_to_polydata(f_max), "part_idx": 0}])
b = next(x for x in w.bcs if "Drehmoment" in x["subtype"])
acts = w.actors[b["key"]]
n0 = len(acts)
w._lastpfeile_aktualisieren()
acts = w.actors[b["key"]]
check("Drehmoment: Pfeil bleibt bei der Ansicht-Aktualisierung erhalten", len(acts) >= 2, f"{n0} -> {len(acts)}")
print("\nGESAMT:", "PASS" if ok else "FAIL")
w.hide()
sys.exit(0 if ok else 1)
