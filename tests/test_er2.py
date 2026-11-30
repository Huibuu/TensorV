# testart: gpu
# ruff: noqa: F821  (Namen kommen per exec aus test_stellungen_anzeige.py)
"""Paket ER2 (Runde P, Nutzerprüfung NP1 N5/N6, Rest ER1): Fähnchen und Punktwerte in Stellungen bei EINEM Lastschritt,
Max-/Min-Kugel unabhängig von der Überhöhung, gespeicherte Pfade im Vergleichsfenster. Aufruf:
    venv\\Scripts\\python.exe tests\\test_er2.py        (~1 min, GPU, Hauptfenster ohne Bildschirm)

  A  N5: P18, ein Lastschritt, 5 Stellungen: Fähnchen und Punkt-Inspektor-Wert = Wert des angezeigten Feldes (±1 %)
  B  N6: Durchmesser der Max-Kugel auf dem Bildschirm bei Überhöhung 1 und 100 gleich (±10 %), auch in einer Stellung
  C  Vergleichsfenster: gespeicherte Pfade des Hauptfensters wählbar, Pfad und Diagramm erscheinen
Bilder: screenshots/ergebnisse/ER2_kugel_skala1.png, ER2_kugel_skala100.png, ER2_vergleich_pfad.png
"""
import os
import shutil
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
import vtk                                                                                   # noqa: E402
import foto_hilfe                                                                            # noqa: E402

_src = open(os.path.join(ROOT, "tests", "test_stellungen_anzeige.py"), encoding="utf-8").read()
_kopf = _src.split("# ------------------------------------------------------------------------------------------------ Teil A")[0]
exec(compile(_kopf, "test_stellungen_anzeige_kopf", "exec"))        # noqa: S102 – check, rechne, pump, meld, work, QFileDialog …

BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)


def feld_extrema(w):
    name = w.active_scalar
    v = np.asarray(w.actors["results"][0].mapper.GetInput().point_data[name], dtype=float)
    v = v[np.isfinite(v)]
    return float(v.max()), float(v.min())


def kugel_px(w):
    """Bildschirmdurchmesser der Max-Kugel in Pixeln (Rand der Hüllquader-Mitte der Kugel, projiziert)."""
    ren = w.plotter.renderer
    for a in w.actors.get("minmax", []):
        if isinstance(a, vtk.vtkActor):
            b = a.GetBounds()
            c = np.array([(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2])
            r = (b[1] - b[0]) / 2
            cam = ren.GetActiveCamera()
            import src.postprocessing.measure as M
            par = cam.GetParallelScale() if cam.GetParallelProjection() else None
            wpp = M.welt_je_pixel(cam.GetPosition(), cam.GetFocalPoint(), c, w._ansicht_hoehe(), cam.GetViewAngle(), par)
            return 2 * r / wpp
    return None


print("== A  N5: ein Lastschritt, Stellungen", flush=True)
w = rechne(nur_schritt1)
n = w.stellung_slider.maximum()
check("Stellungen vorhanden", n >= 3, f"{n + 1} Bilder")
w.minmax_btn.setChecked(True)
alle_ok, info = True, []
for pos in range(0, n + 1):
    w.stellung_slider.setValue(pos)
    pump(10)
    mx, mn = feld_extrema(w)
    f = {}
    for a in w.actors.get("minmax", []):
        if hasattr(a, "GetCaption"):
            import re
            m = re.match(r"(Max|Min): (-?[\d,]+(?:e[+-]\d+)?)", a.GetCaption())
            f[m.group(1).lower()] = float(m.group(2).replace(",", "."))
    # Punkt-Inspektor: Wert am Max-Punkt, über denselben Weg wie ein Rechtsklick
    ext = w.minmax_values
    p = np.asarray(ext["max"][0], dtype=float)
    w.point_inspector_btn.setChecked(True)
    w.statusBar().showMessage("")
    w._process_pick(p, False, inspect_only=True)
    txt = w.statusBar().currentMessage()
    import re as _re
    mm = _re.search(r"Wert an Mausposition: (-?[\d.]+)", txt)
    punkt = float(mm.group(1)) if mm else None
    w.point_inspector_btn.setChecked(False)
    ok_f = ("max" in f and "min" in f and abs(f["max"] - mx) <= 0.01 * abs(mx) + 1e-9)
    ok_p = punkt is not None and abs(punkt - mx) <= 0.01 * abs(mx) + 1e-2
    alle_ok &= ok_f and ok_p
    info.append(f"{pos}: Fähnchen {f.get('max')} Punkt {punkt} Feld {mx:.4g}")
check("Fähnchen und Punktwert = Feld (±1 %) in jeder Stellung", alle_ok, "; ".join(info))

print("== B  N6: Kugelgröße", flush=True)
w.stellung_slider.setValue(n)
pump(10)
ergebnis = {}
for sk in (1, 100):
    w.scale_spinbox.setValue(sk)
    pump(20)
    d = kugel_px(w)
    ergebnis[sk] = d
    foto_hilfe.foto(w, os.path.join(BILD, f"ER2_kugel_skala{sk}.png"), groesse=(1100, 700))
check("Kugeldurchmesser Skalierung 1 / 100 gleich (±10 %)",
      None not in ergebnis.values() and abs(ergebnis[100] - ergebnis[1]) <= 0.1 * ergebnis[1],
      f"{ergebnis[1]} px / {ergebnis[100]} px")
w.stellung_slider.setValue(max(1, n // 2))
pump(10)
d2 = kugel_px(w)
check("Auch in einer Stellung bei Skalierung 100 gleich groß", d2 is not None and abs(d2 - ergebnis[1]) <= 0.1 * ergebnis[1],
      f"{d2} px")

print("== C  Vergleichsfenster: gespeicherte Pfade", flush=True)
from src.postprocessing.compare_window import CompareWindow                                  # noqa: E402

bsp = os.path.join(ROOT, "beispiele", "kragbalken", "varianten")
ord_ = os.path.join(work, "krag_var")
shutil.copytree(bsp, ord_)
from PySide6.QtWidgets import QWidget                                                        # noqa: E402


class _Eltern(QWidget):
    pass


el = _Eltern()
el.pfade = []
cw0 = CompareWindow(ord_, el)
check("Ohne gespeicherte Pfade: Auswahl deaktiviert", not cw0.pfad_gespeichert_combo.isEnabled())
cw0.close()
cw = CompareWindow(ord_, el)
cw.resize(1500, 900)
cw.show()
pump(10)
for i in range(cw.list.count()):
    cw.list.item(i).setCheckState(Qt.Checked)
pump(10)
surf = cw._views[0]["surf"]
P = np.asarray(surf.points)
lo, hi = P.min(axis=0), P.max(axis=0)
ax = int(np.argmax(hi - lo))
p0 = P[np.argmin(P[:, ax])]
p1 = P[np.argmax(P[:, ax])]
el.pfade = [{"name": "Pfad 1", "p0": list(map(float, p0)), "p1": list(map(float, p1)), "art": "gerade", "sichtbar": True}]
cw._gespeicherte_pfade_laden()
check("Gespeicherter Pfad steht in der Auswahl", cw.pfad_gespeichert_combo.isEnabled() and cw.pfad_gespeichert_combo.count() == 2,
      str([cw.pfad_gespeichert_combo.itemText(i) for i in range(cw.pfad_gespeichert_combo.count())]))
cw.pfad_gespeichert_combo.setCurrentIndex(1)
cw._gespeicherten_pfad_waehlen()
pump(20)
check("Pfad erscheint in allen Ansichten und das Diagramm öffnet sich",
      len(cw._path_lines) == len(cw._views) and cw._path_dialog is not None and cw._path_last is not None,
      f"{len(cw._path_lines)} Linien, {len(cw._views)} Ansichten")
try:
    cw.plotter.screenshot(os.path.join(BILD, "ER2_vergleich_pfad.png"))
except Exception as e:                                                                       # noqa: BLE001
    print("Bild nicht erzeugt:", e)
check("Keine Fehlermeldung", not [m for m in meld if m[0] == "critical"], str(meld[:2]))
print("ALLE BESTANDEN" if ok else "FEHLER", flush=True)
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
