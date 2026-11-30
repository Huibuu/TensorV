"""EL1: gespeicherte Rechnung des Beispiels Kragbalken erzeugen (beispiele/kragbalken/varianten + Werte in beispiel.json).
Aufruf: venv\Scripts\python.exe tests\erzeuge_beispiel_el1.py     (GPU! vorher die Rechensperre in koordination.md prüfen)

Wie im GUI: Projekt laden (aus einer Arbeitskopie), `on_solve`, Variante speichern (`on_save_snapshot`), Werte an den Messpunkten
des Falls T02 mit demselben Messweg wie die Suite lesen (`VoxelFieldMapper`). Die Vorlage in beispiele/ wird erst am Ende
um `varianten/` und die gerechneten Werte ergänzt. Das Tutorial rechnet nie, es zeigt nur dieses Ergebnis."""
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
import numpy as np                                                      # noqa: E402
from PySide6.QtCore import QSettings                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
from src.physics.field_mapping import VoxelFieldMapper                  # noqa: E402
import src.tutorial as T                                                # noqa: E402

work = tempfile.mkdtemp(prefix="fem_el1_beispiel_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3], flush=True)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

proj = os.path.join(work, "Kragbalken")
os.makedirs(proj)
for n in ("Kragbalken.json", "Kragbalken_model.stp"):
    shutil.copy2(os.path.join(T.BEISPIEL_ORDNER, n), proj)
w = M.MainWindow()
w.resize(1400, 900)
w.show()
app.processEvents()
w.load_project_file(os.path.join(proj, "Kragbalken.json"))
t0 = time.time()
w.on_solve()
zeit = time.time() - t0
res = w.computed_results
assert res is not None, "keine Rechnung"
vox = w.actors["voxel"][0].mapper.GetInput()
mapper = VoxelFieldMapper(vox)
R = np.asarray(w._grid_R(), dtype=np.float64)
u = np.asarray(res["displacements"])
felder = {"uz": u[:, 2], "sxx": np.asarray(res["nodal_stress_xx"])}


def am(feld, pt):
    return float(mapper.interpolate(np.asarray([pt], dtype=np.float64) @ R.T, {"v": felder[feld]})["v"][0])


ist = [am("uz", (200, 0, 0)), am("sxx", (100, 0, 10)), am("sxx", (100, 0, -10))]
vid = w.on_save_snapshot("Kragbalken (Beispiel)")
print("Variante:", vid, flush=True)
store = os.path.join(proj, "varianten")
ziel = os.path.join(T.BEISPIEL_ORDNER, "varianten")
shutil.rmtree(ziel, ignore_errors=True)
shutil.copytree(store, ziel)

d = json.load(open(T.BEISPIEL_DATEN, encoding="utf-8"))
for e, x in zip(d["erwartet"], ist):
    e["ist"] = round(x, 5)
    e["abweichung_prozent"] = round(100.0 * (x - e["soll"]) / abs(e["soll"]), 2)
d["rechenzeit_s"] = round(zeit, 1)
d["stand"] = time.strftime("%d.%m.%Y")
d["aufloesung"] = json.load(open(os.path.join(proj, "Kragbalken.json"), encoding="utf-8")).get("resolution")
json.dump(d, open(T.BEISPIEL_DATEN, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for e in d["erwartet"]:
    print(f"{e['name']}: soll {e['soll']:.5g}, ist {e['ist']:.5g} ({e['abweichung_prozent']:+.2f} %, Toleranz ±{e['toleranz_prozent']} %)", flush=True)
print(f"Rechenzeit {zeit:.1f} s", flush=True)
w.setWindowModified(False)
shutil.rmtree(work, ignore_errors=True)
os._exit(0)
