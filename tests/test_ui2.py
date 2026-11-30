# testart: cpu
r"""
UI2 (Runde P Teil 1e, Doku 59 N31/N32/N33 und Anwenderwunsch): Dialoge nie höher als der Bildschirm, Seitenleiste
nicht breiter als nötig, deutsche Beschriftung der Skalenränder, Schalter Perspektive/Parallelansicht.

Aufruf: venv\Scripts\python.exe tests\test_ui2.py     (offscreen, keine Rechnung; ca. 1 min)
"""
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
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


import numpy as np                                                                            # noqa: E402
from PySide6.QtCore import QEvent, QSettings                                                  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QLabel, QMessageBox,   # noqa: E402
                               QVBoxLayout)
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402
from src.ui import dialog_hoehe as DH                                                         # noqa: E402
from src.postprocessing import festigkeit_felder as FF                                        # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ui2_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: QMessageBox.Yes))


def pump(n=10):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
    time.sleep(0.05)
    for _ in range(n):
        app.processEvents()


w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump()

# ---------------------------------------------------------------- N33: Dialoghöhe
avail = DH.verfuegbare_hoehe(w)
print(f"  nutzbare Bildschirmhöhe {avail} px", flush=True)


def dialog(zeilen):
    d = QDialog(w)
    d.setWindowTitle("Testdialog")
    lay = QVBoxLayout(d)
    boxen = []
    for i in range(zeilen):
        c = QCheckBox(f"Zeile {i} – ein etwas längerer Text zur Eintragung")
        lay.addWidget(c)
        boxen.append(c)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    lay.addWidget(bb)
    return d, bb, boxen


d, bb, boxen = dialog(120)                                       # weit höher als jeder Bildschirm
d.show()
pump(20)
check("N33a hoher Dialog: Höhe <= nutzbare Bildschirmhöhe", d.frameGeometry().height() <= avail,
      f"{d.frameGeometry().height()} <= {avail}")
ok_knopf = bb.button(QDialogButtonBox.Ok)
unten = ok_knopf.mapTo(d, ok_knopf.rect().bottomLeft()).y()
check("N33b OK-Knopf liegt vollständig im Dialog (unten, sichtbar)", ok_knopf.isVisible() and 0 <= unten <= d.height(),
      f"unten {unten} von {d.height()}")
sa = getattr(d, "_scroll_bereich", None)
check("N33c Inhalt im Scrollbereich, letzter Eintrag per Rollen erreichbar",
      sa is not None and sa.verticalScrollBar().maximum() > 0, "" if sa is None else f"Rollweg {sa.verticalScrollBar().maximum()}")
d.close()
d.deleteLater()

d, bb, boxen = dialog(3)                                         # passt: unverändert
d.show()
pump(10)
check("N33d kleiner Dialog bleibt unverändert (kein Scrollbereich)", not getattr(d, "_scroll_gepackt", False))
d.close()
d.deleteLater()

# echte Dialoge der Anwendung
from src.fenster.werkstoff_dialog import WerkstoffDialog                                      # noqa: E402
wd = WerkstoffDialog(w, {"E": 210000.0, "nu": 0.3}, "Stahl")
wd.show()
pump(20)
check("N33e Werkstoff-Dialog passt auf den Bildschirm", wd.frameGeometry().height() <= avail,
      f"{wd.frameGeometry().height()} <= {avail}")
wd.close()
wd.deleteLater()

# ---------------------------------------------------------------- N32: Seitenleiste
w._an_bildschirm_anpassen()
pump(20)
from src.fenster.reiter import SEITENLEISTE_START_BREITE                                      # noqa: E402
bd = w.main_dock.width()
# RG-15 (VR1): seit UI3 (TR3-Befund) höchstens 44 % der Fensterbreite (3D-Ansicht behält ≥ 400 px); im Offscreen-Bildschirm
# (800 px breit) ist das Fenster 800 px → 352 px. Soll = min(Vorgabe, 44 % der Fensterbreite), Toleranz unverändert ±4 px.
soll_bd = min(SEITENLEISTE_START_BREITE, int(0.44 * w.width()))
check("N32a Startbreite der Seitenleiste = Vorgabe (höchstens 44 % der Fensterbreite), nicht die Wunschbreite der Rollbereiche (453 px)",
      abs(bd - soll_bd) <= 4 and bd < 400, f"{bd} px (Soll {soll_bd}, Vorgabe {SEITENLEISTE_START_BREITE}, Fenster {w.width()} px)")
for i in range(w.tabs.count()):
    w.tabs.setCurrentIndex(i)
    pump(5)
    check(f"N32b Reiter {w.tabs.tabText(i)}: Seitenleiste bleibt bei der Startbreite", abs(w.main_dock.width() - bd) <= 4,
          f"{w.main_dock.width()} px")

# ---------------------------------------------------------------- N31: deutsche Skalenränder
kw = FF.grenz_beschriftung("magenta", None, 1.0, 3.0)
check("N31a Sicherheit: nur unten beschriftet, deutsch", kw == {"below_label": "unter 1"}, str(kw))
kw = FF.grenz_beschriftung(None, "magenta", 0.0, 1.0)
check("N31b Ausnutzung: nur oben beschriftet, deutsch", kw == {"above_label": "über 1"}, str(kw))
kw = FF.grenz_beschriftung("blue", "darkred")
check("N31c eigene Skala: unter/über", kw == {"below_label": "unter", "above_label": "über"}, str(kw))
import pyvista as pv                                                                          # noqa: E402
pl = pv.Plotter(off_screen=True)
m = pv.Sphere()
m["f"] = np.linspace(0, 1, m.n_points)
pl.add_mesh(m, scalars="f", clim=(0.2, 0.8), below_color="magenta", above_color="blue",
            scalar_bar_args={"title": "Test", **FF.grenz_beschriftung("magenta", "blue", 0.2, 0.8)})
sb = list(pl.scalar_bars.values())[0]
texte = (sb.GetBelowRangeAnnotation(), sb.GetAboveRangeAnnotation())
check("N31d Skalenbalken zeigt „unter 0.2“ / „über 0.8“ statt Below/Above", texte == ("unter 0.2", "über 0.8"), str(texte))
pl.close()
quelltexte = ""
for pfad in ("src/fenster/ergebnis.py", "src/fenster/praezise.py", "src/postprocessing/bericht.py"):
    quelltexte += open(os.path.join(ROOT, pfad), encoding="utf-8").read()
check("N31e Ergebnisanzeige: Skalenbalken mit Grenzfarben bekommen immer deutsche Beschriftung",
      quelltexte.count("grenz_beschriftung(") >= 4, f"{quelltexte.count('grenz_beschriftung(')} Stellen")

# ---------------------------------------------------------------- Perspektive / Parallelansicht
cam = w.plotter.renderer.GetActiveCamera()
check("P1 Start: Perspektive, Knopf aus", not w.parallel_ansicht and not w.parallel_btn.isChecked())
dist0 = float(np.linalg.norm(np.array(cam.GetPosition()) - np.array(cam.GetFocalPoint())))
w.parallel_btn.setChecked(True)
pump(5)
check("P2 Knopf an → Parallelansicht", w.parallel_ansicht and cam.GetParallelProjection())
sc = cam.GetParallelScale()
erw = dist0 * np.tan(np.radians(cam.GetViewAngle() / 2))
check("P3 Parallelskala = Abstand·tan(Winkel/2) (gleicher Bildausschnitt)", abs(sc - erw) <= 1e-6 * max(erw, 1), f"{sc:.4f} vs {erw:.4f}")
from src.fenster import geometrie as G                                                        # noqa: E402
sc_vor = cam.GetParallelScale()
G.kamera_zoom_zur_maus(w.plotter.renderer, 300, 300, 1.21)
check("P4 Zoomen mit Mausrad in der Parallelansicht verkleinert die Skala um 1,21", abs(cam.GetParallelScale() - sc_vor / 1.21) < 1e-9,
      f"{cam.GetParallelScale():.4f}")
p = G.punkt_unter_maus(w.plotter.renderer, 300, 300)
check("P5 Anklicken in der Parallelansicht liefert einen endlichen Punkt oder keinen (kein Fehler)",
      p is None or np.isfinite(np.asarray(p)).all(), str(p))
w.save_view("par")
d_ = w._collect_project_data(None)
check("P6 Projekt speichert die Einstellung", d_.get("parallel_ansicht") is True)
v = next(x for x in w.saved_views if x["name"] == "par")
check("P7 gespeicherte Ansicht merkt Parallelansicht", v["parallel"] is True)
w.parallel_btn.setChecked(False)
pump(5)
check("P8 Knopf aus → Perspektive, Abstand wie vorher (±1 %)",
      (not cam.GetParallelProjection()) and abs(np.linalg.norm(np.array(cam.GetPosition()) - np.array(cam.GetFocalPoint())) - dist0 / 1.21) < 0.01 * dist0,
      f"{np.linalg.norm(np.array(cam.GetPosition()) - np.array(cam.GetFocalPoint())):.3f} (erwartet {dist0 / 1.21:.3f})")
w.restore_view("par")
pump(5)
check("P9 gespeicherte Ansicht wiederherstellen schaltet auf Parallel und der Knopf folgt",
      cam.GetParallelProjection() and w.parallel_btn.isChecked())
w.set_parallel_ansicht(False, status=False)
pump(5)
check("P10 Knopf per Code zurück: Perspektive", not cam.GetParallelProjection() and not w.parallel_btn.isChecked())
d_ = w._collect_project_data(None)
check("P11 Projekt speichert Perspektive", d_.get("parallel_ansicht") is False)

# Manuelle Skala bei Sicherheit/Ausnutzung: „über“ darf bei der Sicherheit nicht wieder Rot werden
check("N31f Sicherheit, manuelle Skala: unter = kritisch (magenta), über = ohne Sonderfarbe (nicht rot)",
      FF.manuelle_grenzfarben(FF.SAFETY_NAME) == (FF.UEBERSCHRITTEN, None), str(FF.manuelle_grenzfarben(FF.SAFETY_NAME)))
check("N31g Ausnutzung, manuelle Skala: über = kritisch (magenta), unter = ohne Sonderfarbe",
      FF.manuelle_grenzfarben(FF.UTIL_NAME) == (None, FF.UEBERSCHRITTEN), str(FF.manuelle_grenzfarben(FF.UTIL_NAME)))
check("N31h/N52 andere Felder, manuelle Skala: blau unter, magenta über (N52: Dunkelrot war kaum zu erkennen)",
      FF.manuelle_grenzfarben("Spannung Von-Mises (MPa)") == ("blue", FF.UEBERSCHRITTEN))
w.use_custom_clim.setChecked(True)
w.clim_min.setValue(1.0)
w.clim_max.setValue(5.0)
pump(3)
import re as _re                                                                              # noqa: E402
quelle = open(os.path.join(ROOT, "src/fenster/ergebnis.py"), encoding="utf-8").read()
check("N31i ergebnis.py: keine feste blau/dunkelrot-Vorgabe mehr in der manuellen Skala",
      '"blue", "darkred"' not in quelle and "SetAboveRangeColor(0.5,0,0,1)" not in quelle)
w.use_custom_clim.setChecked(False)

# Bericht übernimmt die Einstellung (Übersichtsbild)
from src.postprocessing import bericht as BR                                                  # noqa: E402
pl = pv.Plotter(off_screen=True, window_size=(800, 600))
pl.add_mesh(pv.Cube(x_length=10, y_length=4, z_length=2))
BR._einpassen(pl, parallel=True)
check("P12 Bericht: _einpassen(parallel=True) erzeugt eine Parallelansicht", pl.camera.parallel_projection)
BR._einpassen(pl, parallel=False)
check("P13 Bericht: _einpassen(parallel=False) bleibt Perspektive", not pl.camera.parallel_projection)
pl.close()

print("\nGESAMT:", "ALLE PASS" if ok else "FEHLER", flush=True)
w._modified = False
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
