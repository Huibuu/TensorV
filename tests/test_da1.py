# testart: gpu
"""DA1 (Runde P Teil 2, Welle 5b, N119): Rapid-Schnittfläche in den Stellungen glatt wie das übrige Bauteil statt Voxeltreppe.
Aufruf: venv\\Scripts\\python.exe tests\\test_da1.py   (~3 min, Rapid-Rechnung P18 auf der GPU)

Referenzprojekt <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken (auf Kopie); fehlt es: übersprungen.
  1. Stellung mit Schnitt: Rand der Schnittfläche liegt auf der glatten Fläche des Bildes (≤ 0,1 Voxel; vorher Voxeltreppe)
  2. Werte an Messpunkten im Inneren = Wert des Voxelschnitts (± 1 %)
  3. Zeit je Bild (Stellung wechseln) genannt, ≤ 1 s
Bilder vorher/nachher: screenshots/ergebnisse/DA1_N119_vorher.png / _nachher.png
"""
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


REFERENZ = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
if not os.path.isdir(REFERENZ):
    print("SKIP Referenzprojekt P18 fehlt")
    sys.exit(0)

from PySide6.QtCore import QSettings                                                          # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox                             # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import pyvista as pv                                                                         # noqa: E402
import src.main as M                                                                         # noqa: E402
from src.postprocessing import schnitt_innen as SI                                           # noqa: E402

VM = "Spannung Von-Mises (MPa)"


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def randabstand(cap, hull):
    rand = cap.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
    if not rand.n_points:
        return float("nan")
    P = np.asarray(rand.points)
    cl = hull.find_closest_cell(P, return_closest_point=True)[1]
    return float(np.percentile(np.linalg.norm(P - cl, axis=1), 95))


work = tempfile.mkdtemp(prefix="fem_da1_")
ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: ini)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: None))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
ziel = os.path.join(work, "P18")
shutil.copytree(REFERENZ, ziel)
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w._show_error_dialog = lambda *a, **k: None
w.load_project_file(os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0]))
for _ in range(30):
    pump(2)
    time.sleep(0.05)
w.set_modus("schnell")
t0 = time.perf_counter()
w.on_solve()
pump(30)
print(f"  Rapid gerechnet in {time.perf_counter() - t0:.0f} s", flush=True)
w.set_reiter(5)
pump(20)
w.tabs.setCurrentIndex(1)
pump(10)
w.result_combo.setCurrentText(VM)
pump(10)
h = float(getattr(w, "pitch", 1.0))

folge = w._st_folge0(w._wg_voll())
w.clip_action_btn.click()
pump(15)
w.schritt_abspiel_btn.click()
pump(10)
pos = len(folge) // 2
zeiten = []
for p_ in (pos - 1, pos):
    t0 = time.perf_counter()
    w.stellung_slider.setValue(p_)
    pump(20)
    zeiten.append(time.perf_counter() - t0)
sw = w._st_aktiv()
cap = getattr(w, "_si_deckel_mesh", None)
check("Stellung mit Schnitt: Schnittfläche sichtbar", sw is not None and cap is not None and cap.n_cells > 0,
      f"Stellung {pos}, {0 if cap is None else cap.n_points} Punkte")
if sw is None or cap is None:
    print("ERGEBNIS: FAIL")
    sys.exit(1)
hull = sw["spiel"]
c, b = sw["c"], sw["b"]
anz = c["anz"]
# Vergleich: alter Weg (Voxelschnitt ohne Kontur) an derselben Stellung
feld, u, _q = w._si_volumen_bild(c, b)
n_ = np.array(w.clip_plane.GetNormal())
o_ = np.array(w.clip_plane.GetOrigin())
f = float(w.scale_spinbox.value())
alt = SI.schnitt(c["vol"]["ger"], u, f, {anz: np.asarray(feld)}, n_, o_, versatz=0.02 * h)
d_neu, d_alt = randabstand(cap, hull), randabstand(alt, hull)
check("Rand der Schnittfläche auf der glatten Fläche (95 %-Wert ≤ 0,1 Voxel)", d_neu <= 0.1 * h,
      f"neu {d_neu:.4f} mm, vorher (Voxeltreppe) {d_alt:.4f} mm, Voxel {h:.4f} mm")
check("Vorher war der Rand gestuft (Vergleich aussagekräftig)", d_alt > 2 * d_neu, f"{d_alt:.4f} > 2·{d_neu:.4f}")

# Werte an Messpunkten im Inneren: neue Fläche gegen Voxelschnitt (± 1 %)
from scipy.spatial import cKDTree                                                            # noqa: E402
rand = alt.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
XA = np.asarray(alt.points)
dr, _ = cKDTree(np.asarray(rand.points)).query(XA)
innen = np.where(dr > 2.0 * h)[0]
rng = np.random.default_rng(1)
wahl = rng.choice(innen, size=min(20, len(innen)), replace=False) if len(innen) else []
wa = np.asarray(alt.point_data[anz], dtype=np.float64)
ref = max(float(np.max(np.abs(wa))), 1e-12)
# wahrer Wert: trilinear aus dem verformten Voxelvolumen an denselben Punkten (in der Ebene, ohne Versatz)
vol = SI._als_hexaeder(SI._verformt(c["vol"]["ger"], u, f, {anz: np.asarray(feld)}))
P = XA[wahl] + n_ * 0.02 * h
wahr = np.asarray(pv.PolyData(P).sample(vol).point_data[anz], dtype=np.float64)
wn = np.asarray(pv.PolyData(XA[wahl]).sample(cap, tolerance=0.05 * h).point_data[anz], dtype=np.float64)
f_neu = np.abs(wn - wahr) / np.maximum(np.abs(wahr), 0.01 * ref)
f_alt = np.abs(wa[wahl] - wahr) / np.maximum(np.abs(wahr), 0.01 * ref)
i_ = int(np.argmax(f_neu))
check("Werte an 20 Messpunkten im Inneren = Wert im Volumen (± 1 %)", len(wahl) >= 5 and float(f_neu.max()) <= 0.01,
      f"{len(wahl)} Punkte, neu größte Abweichung {100 * float(f_neu.max()):.3f} % (Punkt: neu {wn[i_]:.4f}, Volumen "
      f"{wahr[i_]:.4f}, Voxelschnitt {wa[wahl][i_]:.4f} MPa), vorher (Voxelschnitt) {100 * float(f_alt.max()):.3f} %")

# Längsschnitt durch die gekrümmte Hakennase (Achse mit dem größten Treppenunterschied), ohne Anzeige
best = None
for ax in range(3):
    if abs(n_[ax]) > 0.9:
        continue
    nn = np.zeros(3)
    nn[ax] = 1.0
    oo = np.asarray(hull.center)
    a_ = SI.schnitt(c["vol"]["ger"], u, f, {anz: np.asarray(feld)}, nn, oo)
    g_ = SI.schnitt(c["vol"]["ger"], u, f, {anz: np.asarray(feld)}, nn, oo, kontur=hull, pitch=h)
    if a_.n_points and g_.n_points:
        da, dg = randabstand(a_, hull), randabstand(g_, hull)
        if best is None or da > best[1]:
            best = (ax, da, dg, a_, g_, nn, oo)
if best is not None:
    ax, da, dg, a_, g_, nn, oo = best
    check(f"Längsschnitt (Normale Achse {ax}): Rand glatt (95 %-Wert ≤ 0,1 Voxel)", dg <= 0.1 * h,
          f"neu {dg:.4f} mm, vorher {da:.4f} mm")
    check("Längsschnitt: Spitzenwert bleibt (± 1 %)",
          abs(float(np.max(g_.point_data[anz])) - float(np.max(a_.point_data[anz]))) <= 0.01 * ref,
          f"neu {float(np.max(g_.point_data[anz])):.3f}, vorher {float(np.max(a_.point_data[anz])):.3f} MPa")
check("Spitzenwert der Schnittfläche bleibt (± 1 %)",
      abs(float(np.max(cap.point_data[anz])) - float(np.max(wa))) <= 0.01 * ref,
      f"neu {float(np.max(cap.point_data[anz])):.3f}, Voxelschnitt {float(np.max(wa)):.3f} MPa")
check("Zeit je Bild ≤ 1 s", max(zeiten) <= 1.0, f"{', '.join(f'{z:.2f}' for z in zeiten)} s")

# Bilder vorher/nachher (gleiche Kamera)
os.makedirs(os.path.join(ROOT, "screenshots", "ergebnisse"), exist_ok=True)
try:
    rng_ = tuple(w._si_akt.mapper.scalar_range)
    if best is not None:                                 # Längsschnitt zeigt die Treppe an der Krümmung
        alt, cap, n_, o_ = best[3], best[4], best[5], best[6]
    haut = hull.clip(normal=n_, origin=o_)
    for datei, deckel in (("DA1_N119_vorher.png", alt), ("DA1_N119_nachher.png", cap)):
        pl = pv.Plotter(off_screen=True, window_size=(1600, 1000))
        pl.add_mesh(haut, color="lightgray", opacity=0.35)
        pl.add_mesh(deckel, scalars=anz, cmap="jet", clim=rng_, show_edges=False, scalar_bar_args={"title": anz})
        pl.view_vector(n_)
        pl.reset_camera()
        pl.camera.zoom(1.3)
        pl.add_text("vorher: Voxeltreppe" if "vorher" in datei else "nachher: glatter Rand (DA1)", font_size=12)
        pl.screenshot(os.path.join(ROOT, "screenshots", "ergebnisse", datei))
        pl.close()
    print("  Bilder: screenshots/ergebnisse/DA1_N119_vorher.png, _nachher.png", flush=True)
except Exception as e_:                                                                      # noqa: BLE001
    print(f"  Bild nicht möglich: {e_}")
print("ERGEBNIS: " + ("PASS" if ok else "FAIL"), flush=True)
os._exit(0 if ok else 1)
