# testart: gpu
"""Kontakt: Spannungen an der Kontaktoberfläche (v3.7.1) – K4 Hertz, Zylinder auf Ebene, gegen die Theorie.
Aufruf:  venv\\Scripts\\python.exe tests\\test_kontakt_oberflaeche.py      (läuft in der Validierungs-Suite mit, GPU)

Geprüft wird an der Oberfläche von Block und Zylinder bei x = 0 / 0,5 / 1,0 / 1,5 mm (Halbbreite b = 2 mm):
  * σzz = −p(x)      (Spannungsvektor an der Kontaktfläche = Kontaktdruck)
  * S1  = −2ν p(x)   (größte Hauptspannung = σyy im ebenen Verzerrungszustand)
Toleranz ±5 % von p₀. Bis v3.7.0 setzte die Spannungsrückgewinnung in der Kontaktzone teils "freie Fläche" an
(Block: σzz = 0 statt −p, Zylinder ab x = 1,3 mm) – sichtbar als Treppenstufen. Bilder: tests/k4_bilder.py.
Siehe dokumentation/25_kontakt.md.
"""
import os, sys, math
import numpy as np
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


app = QApplication.instance() or QApplication(sys.argv)
import src.main as M
from src.physics.field_mapping import VoxelFieldMapper

project = os.path.join(_ROOT, "validation", "cases", "K4_Hertz_Zylinder.json")
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (project, ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: None))
w = M.MainWindow()
w.update_results_visualization = lambda *a, **k: None
w.on_load_project()
w.on_solve()
res = w.computed_results
mapper = VoxelFieldMapper(w.actors["voxel"][0].mapper.GetInput())
h = float(np.min(mapper.h))

R, b, NU = 20.0, 2.0, 0.3
p0 = b * 210000.0 / (2 * (1 - NU ** 2)) / (2 * R)
xs = np.array([0.0, 0.5, 1.0, 1.5])
p = p0 * np.sqrt(1 - (xs / b) ** 2)
fields = {"szz": np.asarray(res["nodal_stress_zz"]), "s1": np.asarray(res["nodal_stress_p1"])}
for name, part, z in (("Block", 0, np.full_like(xs, -0.01 * h)), ("Zylinder", 1, R - np.sqrt(R * R - xs * xs) + 0.01 * h)):
    v = mapper.interpolate(np.stack([xs, np.full_like(xs, 1.0), z], axis=1), fields, part=part)
    e_zz = np.abs(v["szz"] + p) / p0
    e_s1 = np.abs(v["s1"] + 2 * NU * p) / p0
    check(f"{name}: σzz an der Kontaktfläche = −p (±5 % p₀)", np.all(e_zz < 0.05),
          "  ".join(f"x={x:.1f}: {s:.0f}/{-q:.0f}" for x, s, q in zip(xs, v["szz"], p)))
    check(f"{name}: S1 an der Kontaktfläche = −2νp (±5 % p₀)", np.all(e_s1 < 0.05),
          "  ".join(f"x={x:.1f}: {s:.0f}/{-2 * NU * q:.0f}" for x, s, q in zip(xs, v["s1"], p)))

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
