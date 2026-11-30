# testart: cpu
"""Darstellung und Hover (B3, Doku 34/27): Flächenzuordnung `FlaechenNetz` gegen die B-Rep-Wahrheit (`distance_to`) und die
Hover-Hervorhebung über die echte GUI (offscreen) per Mausweg. Aufruf: venv\\Scripts\\python.exe tests\\test_darstellung.py

Geprüft: (1) Fläche an Punkten auf dem Netz = nächste B-Rep-Fläche (Lochplatte, Komplex), (2) Hervorhebung einer Fläche hat
den Flächeninhalt der B-Rep-Fläche (±1 %), (3) Hover im Hauptfenster setzt Bauteil/Fläche und den Hervorhebungs-Akteur.
"""
import os
import sys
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


from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402
from PySide6.QtCore import QSettings                                    # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
from build123d import Vector                                            # noqa: E402
from src.geometry.importer import load_step_parts                       # noqa: E402
from src.geometry.flaechennetz import FlaechenNetz                      # noqa: E402
import src.main as M                                                    # noqa: E402

work = tempfile.mkdtemp(prefix="fem_darst_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3])))

try:
    # ---------------------------------------------------------------- (1)/(2) Flächenzuordnung
    for datei in ("lochplatte/Lochplatte_model.step", "komplex/Testfile_Komplex_model.stp"):    # seit v5.2.7 unter beispiele/
        parts = load_step_parts(os.path.join(ROOT, "beispiele", datei))
        for pi, p in enumerate(parts[:2]):
            fn = FlaechenNetz(p["shape"])
            pts = np.asarray(p["mesh"].points)
            sel = pts[np.random.default_rng(3).integers(0, len(pts), 40)]
            falsch = 0
            for x in sel:
                i = fn.flaeche_an(x)
                v = Vector(*map(float, x))
                d = [f.distance_to(v) for f in fn.faces]
                falsch += not (i == int(np.argmin(d)) or abs(d[i] - min(d)) < 1e-3)     # Gleichstand auf Kanten zählt nicht
            check(f"{datei} Bauteil {pi}: Fläche = nächste B-Rep-Fläche", falsch == 0,
                  f"{len(fn.faces)} Flächen, {fn.netz.n_cells} Dreiecke, {falsch} von 40 abweichend")
            k = len(fn.faces) // 2
            a_netz, a_brep = float(fn.auszug(k).area), float(fn.faces[k].area)
            check(f"{datei} Bauteil {pi}: Hervorhebung hat den Flächeninhalt der Fläche", abs(a_netz - a_brep) <= 0.01 * a_brep + 1e-9,
                  f"Netz {a_netz:.3f} / B-Rep {a_brep:.3f}")

    # ---------------------------------------------------------------- (3)/(4) Hover im Hauptfenster
    w = M.MainWindow()
    w.resize(1200, 800)
    w.show()
    app.processEvents()
    w.on_import_cad(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step"))
    app.processEvents()
    w.plotter.ren_win.SetSize(900, 700)           # offscreen hat sonst Größe 0 (der Picker träfe nichts)
    w.plotter.render()
    breite, hoehe = 900, 700
    import vtk

    def pick(x, y):
        pk = vtk.vtkCellPicker()
        pk.SetTolerance(0.005)
        pk.PickFromListOn()
        for a_ in w.actors["cad"]:
            pk.AddPickList(a_)
        pk.Pick(x, y, 0, w.plotter.renderer)
        return pk.GetActor() is not None, pk.GetPickPosition()

    # ein Bildpunkt, der das Bauteil trifft (die Lochplatte hat in der Mitte ein Loch)
    pos = next((x, y) for x in range(breite // 4, 3 * breite // 4, 25) for y in range(hoehe // 4, 3 * hoehe // 4, 25)
               if pick(x, y)[0])
    w._hover_pos = pos
    w.last_hovered_face = None
    w.hover_actor = None
    w._do_hover()
    check("Hover auf dem Bauteil: Bauteil/Fläche gesetzt, Hervorhebung da",
          isinstance(w.last_hovered_face, tuple) and w.hover_actor is not None, f"{w.last_hovered_face} bei {pos}")
    teil, fl = w.last_hovered_face
    netze, _loc = w._face_index()
    d = netze[teil].faces[fl].distance_to(Vector(*map(float, pick(*pos)[1])))
    check("Hover: gewählte Fläche liegt unter der Maus", d < 0.05, f"Abstand {d:.4f} mm")
    # Ecke des Bildes: nichts getroffen → keine Änderung
    vorher = w.last_hovered_face
    w._hover_pos = (2, 2)
    w._do_hover()
    check("Hover ins Leere ändert nichts", w.last_hovered_face == vorher)
    # nach Bauteil-Tausch (Index neu)
    w._face_idx_cache = None
    w._hover_pos = pos
    w.last_hovered_face = None
    w._do_hover()
    check("Hover nach Zurücksetzen des Index", w.last_hovered_face == (teil, fl))
    w.close()
except Exception:
    import traceback
    traceback.print_exc()
    ok = False

print("ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
