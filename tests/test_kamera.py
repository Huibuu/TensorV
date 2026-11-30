# testart: cpu
"""
UA7 (U12/U13): Kamera – Zoom zur Maus und Verschieben auf der Fläche (Doku 34 „Kamera“).

Teil 1 (Messung, ohne Hauptfenster): U-Bügel, dessen Mitte in der Luft liegt; die Maus zeigt auf die Rückwand hinter dem
Brennpunkt. Verglichen werden der bisherige VTK-Radschritt (Kamera fährt auf den Brennpunkt zu, Abstand / 1,21) und der neue
Zoom zur Maus: je Radschritt die Vergrößerung auf der Fläche unter der Maus (Bildschirmweg von 1 mm) und wie weit dieser
Punkt auf dem Bildschirm wegläuft; danach Verschieben um 40 Bildpunkte bei starkem Zoom (wie weit folgt die Fläche).
Teil 2 (Hauptfenster offscreen): Lochplatte laden, Radereignisse an den echten Interactor-Style (CustomStyle) schicken.

Aufruf: venv\\Scripts\\python.exe tests\\test_kamera.py      (kurz, keine Rechnung; Bild offscreen)
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
import pyvista as pv                                                                         # noqa: E402

from src.fenster.geometrie import (kamera_zoom_zur_maus, brennpunkt_auf_flaeche, punkt_unter_maus,   # noqa: E402
                                   RAD_FAKTOR_STANDARD)

n_ok = n_fail = 0


def check(name, cond, info=""):
    global n_ok, n_fail
    if cond:
        n_ok += 1
        print(f"  PASS  {name}", flush=True)
    else:
        n_fail += 1
        print(f"  FAIL  {name}  {info}", flush=True)


def bildpunkt(ren, p):
    ren.SetWorldPoint(float(p[0]), float(p[1]), float(p[2]), 1.0)
    ren.WorldToDisplay()
    return np.array(ren.GetDisplayPoint()[:2])


def pan_vtk(ren, x0, y0, x1, y1):
    """Verschieben wie vtkInteractorStyleTrackballCamera::Pan: Mausweg in der Brennpunktebene umrechnen."""
    cam = ren.GetActiveCamera()
    f = np.array(cam.GetFocalPoint())
    ren.SetWorldPoint(*f, 1.0)
    ren.WorldToDisplay()
    zf = ren.GetDisplayPoint()[2]

    def welt(x, y):
        ren.SetDisplayPoint(x, y, zf)
        ren.DisplayToWorld()
        w = np.array(ren.GetWorldPoint())
        return w[:3] / w[3]
    mv = welt(x0, y0) - welt(x1, y1)
    cam.SetFocalPoint(*(f + mv))
    cam.SetPosition(*(np.array(cam.GetPosition()) + mv))
    ren.ResetCameraClippingRange()


# ------------------------------------------------------------------------------------------------ Teil 1: Messung
print("== 1 U-Bügel: Mitte in der Luft, Maus auf der Rückwand", flush=True)
buegel = (pv.Box((-50, 50, -50, 50, 0, 5)) + pv.Box((-50, -45, -50, 50, 5, 100))
          + pv.Box((45, 50, -50, 50, 5, 100)))
buegel = buegel.triangulate()
P0 = np.array([20.0, 10.0, 5.0])                       # Punkt auf der Rückwand (Innenseite), nicht in Bildmitte
STEPS = 30


def szene():
    pl = pv.Plotter(off_screen=True, window_size=(800, 600))
    pl.add_mesh(buegel, color="lightgray")
    pl.camera_position = [(0, 0, 400), (0, 0, 52.5), (0, 1, 0)]      # Brennpunkt = Mitte des Bügels (in der Luft)
    pl.render()
    return pl


ergebnis = {}
for art in ("vorher", "nachher"):
    pl = szene()
    ren = pl.renderer
    cam = ren.GetActiveCamera()
    maus = bildpunkt(ren, P0)
    mx, my = int(round(maus[0])), int(round(maus[1]))
    groesse, weg, abst = [], [], []
    for i in range(STEPS):
        q = punkt_unter_maus(ren, mx, my)
        if q is None:
            break
        a = np.linalg.norm(bildpunkt(ren, q + [1.0, 0, 0]) - bildpunkt(ren, q))
        if art == "vorher":
            cam.Dolly(RAD_FAKTOR_STANDARD)
            ren.ResetCameraClippingRange()
        else:
            kamera_zoom_zur_maus(ren, mx, my, RAD_FAKTOR_STANDARD)
        pl.render()
        b = np.linalg.norm(bildpunkt(ren, q + [1.0, 0, 0]) - bildpunkt(ren, q))
        groesse.append(b / a)
        weg.append(float(np.linalg.norm(bildpunkt(ren, q) - [mx, my])))
        abst.append(float(np.dot(q - np.array(cam.GetPosition()), cam.GetDirectionOfProjection())))
    # Verschieben um 40 Bildpunkte nach rechts: wie weit folgt die Fläche unter der Maus?
    q = punkt_unter_maus(ren, mx, my)
    vor = bildpunkt(ren, q)
    if art == "nachher":
        brennpunkt_auf_flaeche(ren, mx, my)
    pan_vtk(ren, mx, my, mx + 40, my)
    pl.render()
    pan = float(bildpunkt(ren, q)[0] - vor[0])
    ergebnis[art] = (groesse, weg, abst, pan)
    pl.close()
    print(f"  {art}: Vergrößerung je Radschritt  1: {groesse[0]:.3f}  5: {groesse[4]:.3f}  10: {groesse[9]:.3f}  "
          f"20: {groesse[19]:.3f}  30: {groesse[-1]:.3f}", flush=True)
    print(f"  {art}: Punkt unter der Maus läuft weg (px) nach 10/30 Schritten: {weg[9]:.1f} / {weg[-1]:.1f}; "
          f"Abstand Kamera–Fläche {abst[0]:.1f} -> {abst[-1]:.2f} mm; Gesamtvergrößerung {np.prod(groesse):.1f}×", flush=True)
    print(f"  {art}: Verschieben um 40 px nach 30 Schritten: Fläche folgt {pan:.1f} px", flush=True)

g0, w0, a0, p0 = ergebnis["vorher"]
g1, w1, a1, p1 = ergebnis["nachher"]
check("vorher (Beleg U12): Vergrößerung je Schritt fällt (Schritt 30 < 1,02)", g0[-1] < 1.02, f"{g0[-1]:.3f}")
check("vorher (Beleg U13): Verschieben folgt bei starkem Zoom kaum (< 5 von 40 px)", abs(p0) < 5.0, f"{p0:.1f}")
check("nachher: jeder Radschritt vergrößert gleich (1,21 ± 1 %)",
      all(abs(g - RAD_FAKTOR_STANDARD) < 0.01 * RAD_FAKTOR_STANDARD for g in g1), f"{min(g1):.3f}..{max(g1):.3f}")
check("nachher: Punkt unter der Maus bleibt stehen (< 1,5 px)", max(w1) < 1.5, f"{max(w1):.2f}")
check("nachher: Verschieben folgt der Maus (40 ± 1 px)", abs(p1 - 40.0) < 1.0, f"{p1:.1f}")

# Rauszoomen ist die Umkehrung: 10 rein, 10 raus → Kamera wie vorher
pl = szene()
ren = pl.renderer
cam = ren.GetActiveCamera()
c0, f0 = np.array(cam.GetPosition()), np.array(cam.GetFocalPoint())
mx, my = [int(round(v)) for v in bildpunkt(ren, P0)]
for i in range(10):
    kamera_zoom_zur_maus(ren, mx, my, RAD_FAKTOR_STANDARD)
    pl.render()
for i in range(10):
    kamera_zoom_zur_maus(ren, mx, my, 1.0 / RAD_FAKTOR_STANDARD)
    pl.render()
check("10× rein, 10× raus: Kameraort zurück (< 0,5 mm)", np.linalg.norm(np.array(cam.GetPosition()) - c0) < 0.5,
      f"{np.linalg.norm(np.array(cam.GetPosition()) - c0):.3f}")
# Maus über leerem Hintergrund: Zoom zum Punkt auf dem Mausstrahl in Brennpunkttiefe (kein Sprung, kein Fehler)
d0 = cam.GetDistance()
kamera_zoom_zur_maus(ren, 5, 5, RAD_FAKTOR_STANDARD)
pl.render()
check("Maus über Hintergrund: Zoom wirkt (Abstand / 1,21)", abs(cam.GetDistance() - d0 / RAD_FAKTOR_STANDARD) < 1e-6 * d0,
      f"{cam.GetDistance():.3f} vs {d0 / RAD_FAKTOR_STANDARD:.3f}")
# Parallelprojektion: Maßstab / Faktor, Punkt unter der Maus bleibt
cam.ParallelProjectionOn()
pl.render()
mx, my = [int(round(v)) for v in bildpunkt(ren, P0)]
s0 = cam.GetParallelScale()
q = punkt_unter_maus(ren, mx, my)
kamera_zoom_zur_maus(ren, mx, my, RAD_FAKTOR_STANDARD)
pl.render()
check("Parallelprojektion: Maßstab / 1,21 und Punkt bleibt (< 1,5 px)",
      abs(cam.GetParallelScale() - s0 / RAD_FAKTOR_STANDARD) < 1e-9 * s0
      and np.linalg.norm(bildpunkt(ren, q) - [mx, my]) < 1.5)
pl.close()

# ------------------------------------------------------------------------------------------------ Teil 2: Hauptfenster
print("== 2 Hauptfenster: Radereignisse am echten Interactor-Style", flush=True)
from PySide6.QtCore import QSettings                                                         # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
_ini = QSettings(os.path.join(tempfile.mkdtemp(prefix="ua7k_"), "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: None))
w = M.MainWindow()
w.resize(1200, 800)
w.show()
for _ in range(10):
    app.processEvents()
w.load_project_file(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte.json"))
for _ in range(20):
    app.processEvents()
st = getattr(w, "custom_style", None)
check("CustomStyle nach dem Laden aktiv", st is not None and w.plotter.iren.style is st)
ren = w.plotter.renderer
if min(w.plotter.render_window.GetSize()) < 10:          # offscreen meldet das 3D-Fenster 0 × 0 – Größe wie das Widget
    iw = w.plotter.interactor
    w.plotter.render_window.SetSize(max(iw.width(), 800), max(iw.height(), 600))
w.plotter.render()
cam = ren.GetActiveCamera()
sz = w.plotter.render_window.GetSize()
# Bildpunkt auf dem Modell suchen (etwas neben der Mitte)
mx = my = None
for dx in (60, 40, 20, 0, -20, -40):
    q = punkt_unter_maus(ren, sz[0] // 2 + dx, sz[1] // 2 + dx // 2)
    if q is not None:
        mx, my = sz[0] // 2 + dx, sz[1] // 2 + dx // 2
        break
check("Punkt auf dem Modell unter der Maus gefunden", mx is not None)
if mx is not None:
    iren = w.plotter.iren.interactor
    weg, gr = [], []
    for i in range(12):
        q = punkt_unter_maus(ren, mx, my)
        if q is None:
            break
        e = np.cross(cam.GetDirectionOfProjection(), cam.GetViewUp())
        a = np.linalg.norm(bildpunkt(ren, q + e) - bildpunkt(ren, q))
        iren.SetEventPosition(mx, my)
        st.InvokeEvent("MouseWheelForwardEvent")
        w.plotter.render()
        gr.append(np.linalg.norm(bildpunkt(ren, q + e) - bildpunkt(ren, q)) / a)
        weg.append(float(np.linalg.norm(bildpunkt(ren, q) - [mx, my])))
    print(f"  Rad vor ×{len(gr)}: Vergrößerung je Schritt {min(gr):.3f}..{max(gr):.3f}, Punkt läuft weg max {max(weg):.2f} px",
          flush=True)
    check("Hauptfenster: Rad vergrößert je Schritt gleich (1,21 ± 1 %)",
          len(gr) == 12 and all(abs(g - RAD_FAKTOR_STANDARD) < 0.01 * RAD_FAKTOR_STANDARD for g in gr),
          f"{gr}")
    check("Hauptfenster: Punkt unter der Maus bleibt stehen (< 1,5 px)", max(weg) < 1.5, f"{max(weg):.2f}")
    d0 = cam.GetDistance()
    iren.SetEventPosition(mx, my)
    st.InvokeEvent("MouseWheelBackwardEvent")
    w.plotter.render()
    check("Hauptfenster: Rad zurück zoomt heraus", cam.GetDistance() > d0 * 1.1, f"{cam.GetDistance():.2f} vs {d0:.2f}")

print(f"\nkamera: {n_ok} PASS, {n_fail} FAIL", flush=True)
if n_fail == 0:
    print("ALLE TESTS BESTANDEN", flush=True)
w.close()
for _ in range(5):
    app.processEvents()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if n_fail == 0 else 1)
