"""ST1: zwei weitere Varianten für das Beispiel Kragbalken (beispiele/kragbalken/varianten), damit das Vergleichsfenster
im Beispiel einen echten Vergleich zeigt: „Kragbalken 500 N“ (halbe Last) und „Kragbalken Aluminium“ (E = 70000 MPa, 1000 N).
Aufruf: venv\\Scripts\\python.exe tests\\erzeuge_beispiel_st1.py     (GPU! vorher die Rechensperre in koordination.md prüfen)

Wie tests/erzeuge_beispiel_el1.py: Arbeitskopie des Beispiels, Projekt laden, `on_solve` (je ~1,5 s), `on_save_snapshot`.
Die vorhandene Variante bleibt unberührt, die neuen kommen dazu (gemeinsame Geometrie in _geometrie wird mitgenutzt)."""
import json
import os
import shutil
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
from PySide6.QtCore import QSettings                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
import src.tutorial as T                                                # noqa: E402

work = tempfile.mkdtemp(prefix="fem_st1_beispiel_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3], flush=True)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

proj = os.path.join(work, "Kragbalken")
os.makedirs(proj)
for n in ("Kragbalken.json", "Kragbalken_model.stp"):
    shutil.copy2(os.path.join(T.BEISPIEL_ORDNER, n), proj)
shutil.copytree(os.path.join(T.BEISPIEL_ORDNER, "varianten"), os.path.join(proj, "varianten"))
pj = os.path.join(proj, "Kragbalken.json")
vorlage = json.load(open(pj, encoding="utf-8"))

VARIANTEN = [("Kragbalken 500 N", {"kraft": -500.0}), ("Kragbalken Aluminium", {"E": 70000.0, "nu": 0.33})]
w = M.MainWindow()
w.resize(1400, 900)
w.show()
app.processEvents()
for name, aend in VARIANTEN:
    d = json.loads(json.dumps(vorlage))
    if "kraft" in aend:
        for b in d["bcs"]:
            if b["type"] == "force":
                b["value"] = [0.0, 0.0, aend["kraft"]]
                b["display"] = f"Vektor [0.0, 0.0, {aend['kraft']}] N"
    if "E" in aend:
        d["material"]["E"] = aend["E"]
        d["material"]["nu"] = aend["nu"]
    json.dump(d, open(pj, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    w.load_project_file(pj)
    t0 = time.time()
    w.on_solve()
    zeit = time.time() - t0
    assert w.computed_results is not None, "keine Rechnung"
    vid = w.on_save_snapshot(name)
    uz = float(w.computed_results["displacements"][:, 2].min())
    print(f"{name}: {zeit:.1f} s, Variante {vid}, min u_z {uz:.4f} mm", flush=True)
    w.setWindowModified(False)
ziel = os.path.join(T.BEISPIEL_ORDNER, "varianten")
shutil.copytree(os.path.join(proj, "varianten"), ziel, dirs_exist_ok=True)
w.setWindowModified(False)
shutil.rmtree(work, ignore_errors=True)
os._exit(0)
