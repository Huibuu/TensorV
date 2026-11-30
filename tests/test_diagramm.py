# testart: cpu
"""QC1 (v5.0.0): Diagramme ohne Qt Charts (nur GPL-3, Doku 50 § 2.3) – gemeinsame Hilfe src/ui/diagramm.py (pyqtgraph, MIT).
Aufruf: venv\\Scripts\\python.exe tests\\test_diagramm.py      (CPU, keine Rechnung)

  1. Lizenz: weder in src/ noch in tests/ kommt der Qt-Charts-Modulname vor; das Modul ist auch nicht geladen.
  2. Diagramm: Kurven (anhängen, ersetzen, leeren, zählen, Lücken), logarithmische Achse, Achsentitel, Ansicht merken
     und zurücksetzen, Hover (nächster Punkt), Export als Bild und als CSV.
  3. Die fünf Stellen: Fortschrittsfenster (PCG live, Topologie mit Geisterlinien), Pfad Vergleich, Pfad Hauptfenster,
     Submodell-Vergleich, Konvergenzstudie – jeweils Kurven mit den erwarteten Daten und Beschriftungen.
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


# --------------------------------------------------------------------------------------------------- 1. Lizenz
GESUCHT = "Qt" + "Charts"                                  # der Name steht hier nur zusammengesetzt, damit diese Datei sich nicht selbst findet
treffer = []
for wurzel in ("src", "tests"):
    for ordner, _, dateien in os.walk(os.path.join(ROOT, wurzel)):
        if "__pycache__" in ordner or os.sep + "screenshots" in ordner:
            continue
        for d in dateien:
            if d.endswith(".py"):
                pfad = os.path.join(ordner, d)
                if GESUCHT in open(pfad, encoding="utf-8", errors="replace").read():
                    treffer.append(os.path.relpath(pfad, ROOT))
check("Lizenz: kein Qt-Charts-Name in src/ und tests/ (Qt Charts nur GPL-3)", not treffer, treffer)

from PySide6.QtCore import QPoint, QPointF, Qt                          # noqa: E402
from PySide6.QtGui import QWheelEvent                                  # noqa: E402
from PySide6.QtTest import QTest                                       # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget                    # noqa: E402
app = QApplication.instance() or QApplication([])
from src.ui import diagramm as D                                        # noqa: E402
check("Lizenz: Diagramm-Hilfe lädt, Qt Charts nicht im Prozess geladen",
      GESUCHT not in " ".join(sorted(m for m in sys.modules if m.startswith("PySide6"))),
      [m for m in sys.modules if m.startswith("PySide6")])

# --------------------------------------------------------------------------------------------------- 2. Diagramm
d = D.Diagramm("Weg (mm)", "Spannung (MPa)", legende=True, dateiname="test")
d.resize(500, 300)
d.show()
k = d.linie("A", "#1f77b4")
check("Kurve: leer", k.count() == 0)
for i in range(100):
    k.append(i, i * i)
check("Kurve: 100 Punkte angehängt (über die Anfangsgröße hinaus)", k.count() == 100 and k.daten()[1][99] == 99 ** 2)
k.clear()
check("Kurve: leeren", k.count() == 0)
x = np.linspace(0, 10, 50)
y = np.sin(x)
y[20:25] = np.nan
k.setze(x, y)
check("Kurve: ersetzen, Lücke (NaN) bleibt erhalten", k.count() == 50 and int(np.isnan(k.daten()[1]).sum()) == 5)
check("Achsentitel x/y", d.achsentitel("x") == "Weg (mm)" and d.achsentitel("y") == "Spannung (MPa)",
      f"{d.achsentitel('x')} / {d.achsentitel('y')}")
d.bereich(x=(0, 10), y=(-2, 2))
vx, vy = d.getPlotItem().vb.viewRange()
check("Bereich gesetzt", abs(vx[0]) < 1e-9 and abs(vx[1] - 10) < 1e-9 and abs(vy[0] + 2) < 1e-9 and abs(vy[1] - 2) < 1e-9,
      f"{vx} {vy}")
d.getPlotItem().vb.setXRange(3, 4, padding=0)
d.ansicht_zuruecksetzen()
vx, _ = d.getPlotItem().vb.viewRange()
check("Ansicht zurücksetzen (Doppelklick): gemerkter Bereich", abs(vx[0]) < 1e-9 and abs(vx[1] - 10) < 1e-9, vx)

d.getPlotItem().vb.setXRange(3, 4, padding=0)
QTest.mouseMove(d.viewport(), QPoint(240, 140))
QTest.mouseDClick(d.viewport(), Qt.LeftButton, pos=QPoint(250, 150))
vx, _ = d.getPlotItem().vb.viewRange()
check("Doppelklick mit der Maus setzt die Ansicht zurück", abs(vx[0]) < 1e-9 and abs(vx[1] - 10) < 1e-9, vx)
ev = QWheelEvent(QPointF(250, 150), d.viewport().mapToGlobal(QPointF(250, 150)), QPoint(0, 0), QPoint(0, 120), Qt.NoButton,
                 Qt.NoModifier, Qt.NoScrollPhase, False)
QApplication.sendEvent(d.viewport(), ev)
vx, _ = d.getPlotItem().vb.viewRange()
check("Mausrad zoomt (Bereich kleiner als 0 … 10)", vx[1] - vx[0] < 10 - 1e-6, vx)
d.ansicht_zuruecksetzen()

# Bild und CSV
tmp = tempfile.mkdtemp(prefix="fem_diagramm_")
png = d.bild_speichern(os.path.join(tmp, "d.png"))
check("Export als Bild (PNG)", os.path.isfile(png) and os.path.getsize(png) > 1000, os.path.getsize(png))
k2 = d.linie("B", "#d62728")
k2.setze(x, np.cos(x))
text = d.csv_text()
zeilen = text.strip().splitlines()
check("CSV: gleiche x-Werte → eine x-Spalte, Kopfzeile mit Namen, 50 Zeilen", zeilen[1] == "x;A;B" and len(zeilen) == 52,
      f"{zeilen[1]} / {len(zeilen)} Zeilen")
check("CSV: Lücke als leere Zelle, Werte mit 8 gültigen Stellen",
      zeilen[2 + 20].split(";")[1] == "" and abs(float(zeilen[2 + 10].split(";")[2]) - np.cos(x[10])) < 1e-7, zeilen[2 + 20])
k3 = d.linie("C", "#2ca02c")
k3.setze([0, 1, 2], [1, 2, 3])
zeilen = d.csv_text().strip().splitlines()
check("CSV: verschiedene x-Werte → x/y-Paar je Kurve", zeilen[1] == "x_A;A;x_B;B;x_C;C", zeilen[1])
csv = d.csv_speichern(os.path.join(tmp, "d.csv"))
check("Export als CSV (Datei)", os.path.isfile(csv) and open(csv, encoding="utf-8").read().startswith("# x: Weg (mm)"))

# Hover: nächster Punkt
d2 = D.Diagramm("x", "y")
d2.resize(400, 300)
d2.show()
d2.linie("L", "#1f77b4").setze([0, 1, 2, 3, 4], [0, 10, 20, 30, 40])
d2.bereich(x=(0, 4), y=(0, 40))
for _ in range(3):
    app.processEvents()
vb = d2.getPlotItem().vb
pos = vb.mapViewToScene(QPointF(2.02, 20.3))
d2._maus(pos)
check("Hover: Anzeige am nächsten Punkt (2, 20)", d2._text.isVisible() and "x = 2" in d2._text.toPlainText()
      and "y = 20" in d2._text.toPlainText(), d2._text.toPlainText())
pos = vb.mapViewToScene(QPointF(0.5, 38.0))
d2._maus(pos)
check("Hover: weit von der Kurve entfernt → keine Anzeige", not d2._text.isVisible())

# logarithmische Achse
dl = D.Diagramm("Iteration", "", y_log=True, maus=False)
dl.resize(400, 250)
dl.show()
kl = dl.linie("r")
for i in range(1, 30):
    kl.append(i, 10 ** (-0.2 * i))
kl.append(30, 0.0)                                      # nicht darstellbar → Lücke statt Fehler
dl.bereich(x=(0, 30), y=(1e-7, 1.0))
dl.aktualisieren()
for _ in range(3):
    app.processEvents()
_, vy = dl.getPlotItem().vb.viewRange()
check("Logarithmische Achse: Bereich 1e-7 … 1 (Dekaden −7 … 0)", abs(vy[0] + 7) < 1e-6 and abs(vy[1]) < 1e-6, vy)
check("Logarithmische Achse: Bild ohne Fehler", dl.grab().width() > 100)
check("Live-Diagramm: Maus aus (kein Verschieben/Zoomen)", dl.getPlotItem().vb.mouseEnabled() == [False, False],
      dl.getPlotItem().vb.mouseEnabled())

# --------------------------------------------------------------------------------------------------- 3. fünf Stellen
import src.progress_window as PW                                        # noqa: E402
PW._VERLAEUFE.clear()
for j in range(3):
    PW._VERLAEUFE.append({"titel": "x", "c": [(i, 1 - 0.01 * i) for i in range(1, 11)],
                          "change": [(i, 0.5 / i) for i in range(1, 11)], "grau": [(i, 0.4 / i) for i in range(1, 11)]})
p = PW.SolveProgress(title="Test")
p.stage("PCG")
for it in range(1, 41):
    p.iteration(it, 10 ** (-0.1 * it), tol=1e-3)
check("Fortschritt: PCG-Kurve 40 Punkte, Zielgenauigkeit zwei Punkte", p.series.count() == 40 and p.tol_series.count() == 2,
      f"{p.series.count()} / {p.tol_series.count()}")
p.iteration(1, 0.5, tol=1e-3)                                           # neue Rechnung: Kurve beginnt von vorn
check("Fortschritt: Iteration 1 leert die Kurve", p.series.count() == 1)
for it in range(1, 13):
    p.verlauf(it, 100.0 / it, 0.5 / it, 0.3 / it)
check("Fortschritt: Topologie – drei Kurven mit 12 Punkten, 9 Geisterlinien, Diagramm sichtbar",
      all(p.topo_series[q].count() == 12 for q in ("c", "change", "grau")) and len(p.topo_ghosts) == 9
      and p.topo_view.isVisibleTo(p), f"{len(p.topo_ghosts)} Geisterlinien")
check("Fortschritt: erster Wert der Nachgiebigkeit = 1 (relativ zur ersten Iteration)",
      abs(p.topo_series["c"].daten()[1][0] - 1.0) < 1e-12)
check("Fortschritt: log. Achse der PCG-Kurve, ganze Iterationszahlen",
      p.pcg_view.y_log and p.pcg_view.getPlotItem().getAxis("bottom").ganzzahl)
p.finish(True, "")
p.close()

from src.postprocessing.path_chart import show_path_chart               # noqa: E402
s_ = np.linspace(0, 40, 100)
a, b = 100 + s_, 80 + s_
b[40:50] = np.nan
dlg = show_path_chart(None, s_, [("A", a), ("B", b)], "Spannung Von-Mises (MPa)", [0, 0, 0], [40, 0, 0])
dd = dlg.diagramm
check("Pfad Vergleich: zwei Kurven, Lücke in B, Legende, Achsentitel",
      len(dd.kurven()) == 2 and int(np.isnan(dd.kurven()[1].daten()[1]).sum()) == 10 and dd._legende is not None
      and "Weg" in dd.achsentitel("x") and "Von-Mises" in dd.achsentitel("y"), f"{dd.achsentitel('x')} / {dd.achsentitel('y')}")
vx, vy = dd.getPlotItem().vb.viewRange()
check("Pfad Vergleich: Bereich 0 … Länge, y mit Rand um min/max", abs(vx[0]) < 1e-9 and abs(vx[1] - 40) < 1e-9
      and vy[0] < 80 and vy[1] > 140, f"{vx} {vy}")
dlg.close()

from src.fenster.auswertung import AuswertungMixin                      # noqa: E402
from src.fenster.submodell import SubmodellMixin                        # noqa: E402


class _Fenster(QWidget, AuswertungMixin, SubmodellMixin):
    SM_NAME = "Spannung Von-Mises (MPa)"
    submodelle = [{"nr": 1}]

    def _pt_modell(self, q):
        return np.asarray(q, dtype=float)

    def _submodell_vergleichswerte(self, s):
        w = np.linspace(0, 6, 50)
        return {"max_grob": 120.0, "max_fein": 171.0, "weg": w, "grob": 120 * np.exp(-w / 4), "fein": 171 * np.exp(-w / 2.2),
                "p0": np.zeros(3), "p1": np.array([6.0, 0, 0])}


f = _Fenster()
w1 = _Fenster._show_path_dialog(f, s_, a, "Spannung Von-Mises (MPa)", np.zeros(3), np.array([40.0, 0, 0]))
dd = w1.diagramm
check("Pfad Hauptfenster: eine Kurve mit 100 Punkten, keine Legende, Achsentitel",
      len(dd.kurven()) == 1 and dd.kurven()[0].count() == 100 and dd._legende is None and "Weg" in dd.achsentitel("x"))
w1.close()
w2 = f._submodell_vergleich(1)
dd = w2.diagramm
check("Submodell-Vergleich: Kurven Grob (grau) und Fein (rot), Legende, Maximum fein bei Weg 0",
      [q.name for q in dd.kurven()] == ["Gesamtmodell (grob)", "Submodell (fein)"] and dd._legende is not None
      and abs(dd.kurven()[1].daten()[1][0] - 171.0) < 1e-9, [q.name for q in dd.kurven()])
w2.close()

from src.fenster import konvergenz_dialog as KD                         # noqa: E402
g = {"name": "Maximum", "art": "max", "feld": "Spannung Von-Mises (MPa)", "h": [0.8, 0.4, 0.2, 0.1],
     "werte": [101.0, 118.0, 126.0, 129.5], "extrapoliert": 133.0, "band": [131.5, 134.5]}
dk = KD.diagramm(g, 1.0)
nm = [q.name for q in dk.kurven()]
check("Konvergenz: Stufen (4 Punkte), Extrapolation bei 0, Verbindung und Band", nm == ["Stufen", "Extrapolation", "Verbindung", "Band"]
      and dk.kurven()[0].count() == 4 and dk.kurven()[1].daten()[0][0] == 0.0, nm)
vx, vy = dk.getPlotItem().vb.viewRange()
check("Konvergenz: Bereich enthält Extrapolation und Band (Rand links für die Raute)", vx[0] < 0 and vy[0] < 101 and vy[1] > 134.5,
      f"{vx} {vy}")
g2 = dict(g, extrapoliert=None, band=None)
check("Konvergenz ohne Extrapolation: nur die Stufen", [q.name for q in KD.diagramm(g2, 1.0).kurven()] == ["Stufen"])

print("\nALLE PASS" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
