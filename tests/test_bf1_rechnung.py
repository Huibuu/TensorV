# testart: gpu
# ruff: noqa: F821  (Namen kommen per exec aus test_stellungen_anzeige.py)
"""BF1: Punktwert und Pfad im Mess-Bedienfenster an einer ECHTEN Rechnung (Schnapphaken P18, Rapid, nur Lastschritt 1).
    venv\\Scripts\\python.exe tests\\test_bf1_rechnung.py        (~1 min, GPU, Hauptfenster ohne Bildschirm)

Prüft, dass der Punktwert über den Knopf im Fenster in der Messliste im Fenster landet (Wert = Feldwert an der Stelle) und einzeln
löschbar ist, und dass gespeicherte Pfade in der Pfadliste im Fenster stehen. Bild: screenshots/ergebnisse/BF1_punktwert_pfad.png
"""
import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import numpy as np                                                                           # noqa: E402

_src = open(os.path.join(ROOT, "tests", "test_stellungen_anzeige.py"), encoding="utf-8").read()
_kopf = _src.split("# ------------------------------------------------------------------------------------------------ Teil A")[0]
exec(compile(_kopf, "test_stellungen_anzeige_kopf", "exec"))        # noqa: S102 – check, rechne, pump, meld, work, nur_schritt1 …

from src import units as UN                                                                   # noqa: E402
BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)

w = rechne(nur_schritt1)
mf = w.mess_fenster
check("Ergebnis da, Reiter Auswertung, Mess-Fenster zu", w.tabs.currentIndex() == 1 and not mf.isVisible()
      and getattr(w, "active_scalar", None) is not None)
w.measure_btn.click()
pump(5)
mf.knoepfe["punkt"].click()
pump(5)
check("Punktwert über den Knopf im Fenster: Punkt-Inspektor an, Fenster offen",
      w.point_inspector_btn.isChecked() and mf.isVisible() and mf.knoepfe["punkt"].isChecked())
surf = w.result_surface
P = np.asarray(surf.points)
feld = np.asarray(surf.point_data[w.active_scalar], dtype=float)
idx = [int(np.argmax(feld)), int(len(P) // 3), int(len(P) // 2)]
n0 = mf.messliste.count()
for i in idx:
    w.on_pick(P[i])
    pump(8)
check("3 Klicks auf die Ergebnisfläche: 3 Zeilen 'P(x, y, z): Wert' in der Messliste im Fenster",
      mf.messliste.count() == n0 + 3 and all(mf.messliste.item(n0 + k).text().startswith("P(") for k in range(3)),
      " | ".join(mf.messliste.item(n0 + k).text() for k in range(mf.messliste.count() - n0)))
wert1 = float(mf.messliste.item(n0).text().rsplit(":", 1)[1].replace(",", "."))
soll1 = feld[idx[0]] * UN.feld_faktor(w.active_scalar)
check("Wert der ersten Zeile = Feldwert am Punkt (±2 %, Anzeigeeinheit)", abs(wert1 - soll1) <= 0.02 * max(abs(soll1), 1e-9),
      f"{wert1} / {soll1}")
def fensterbild(name):
    """Hauptfenster samt schwebendem Mess-Fenster (eigenes Fenster, w.grab() lässt es aus) als Bild ablegen."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPainter
    w.resize(1500, 900)
    pump(10)
    bild = w.grab()
    mf.an_lage_setzen()
    qp = QPainter(bild)
    qp.drawPixmap(w.mapFromGlobal(mf.mapToGlobal(QPoint(0, 0))), mf.grab())
    qp.end()
    bild.save(os.path.join(BILD, name))


fensterbild("BF1_punktwert_pfad.png")
w.main_dock.grab().save(os.path.join(BILD, "BF1_nachher_seitenleiste_ergebnisse.png"))
mf.messliste.setCurrentRow(n0)
mf.messliste.item(n0).setSelected(True)
mf.loeschen_knopf.click()
pump(5)
check("Einzelne Punktwert-Zeile löschen: Zeile und Marke im Bild weg", mf.messliste.count() == n0 + 2
      and len(w._mess_eintraege) == n0 + 2)
mf.alle_loeschen_knopf.click()
check("Alle löschen: Liste leer, Maßakteure weg", mf.messliste.count() == 0 and not w.measurement_actors)
mf.knoepfe["punkt"].click()
w.path_btn.setChecked(True)
pump(5)
check("Pfadmessung an: Pfadliste im Fenster sichtbar", mf.pfade_box.isVisibleTo(mf))
w._path_add_point(P[0])
w._path_add_point(P[len(P) // 2])
pump(10)
check("Pfad gespeichert: Zeile in der Pfadliste im Fenster", mf.pfade_list.count() == 1 and len(w.pfade) == 1,
      str(mf.pfade_list.count()))
check("Keine Fehlermeldungsfenster", not [m for m in meld if m[0] == "critical"], str(meld[:3]))
from tests.prozessende import beenden                                                       # noqa: E402
print("ALLE TESTS OK" if ok else "FEHLER", flush=True)
beenden(0 if ok else 1)
