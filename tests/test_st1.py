# testart: cpu
"""Paket ST1 (Runde P, Nutzerprüfung NP1 T05/T03): STL-Fenster (Klickzeit, Protokoll jeder Aktion) und Vergleichsfenster mit
mehreren Variantenordnern. Aufruf:
    venv\\Scripts\\python.exe tests\\test_st1.py        (~1 min, CPU, ohne Bildschirm)

  A  protokoll.aktion: Beginn- und Endzeile, Warnung ab Schwelle, Fehler laufen weiter
  B  STL-Fenster (Platte mit Bohrung, ersatzweise Slider.stl): jeder Klick/jede Zeile < 1 s, Aktionen im Protokoll
  C  MehrOrdnerSpeicher: zwei Ordner, Ordnernamen, gleiche Kennung in beiden Ordnern, Laden/Umbenennen/Entfernen
  D  Vergleichsfenster mit zwei Ordnern: Liste mit Ordnernamen, Ergebnisse aus beiden Ordnern gleichzeitig angezeigt
  E  Beispielordner Kragbalken enthält mindestens drei Varianten
Bilder: screenshots/ergebnisse/ST1_vergleich_zwei_ordner.png
"""
import logging
import os
import shutil
import sys
# TR3 (Entscheid): Geschwindigkeitsprüfungen laufen nur auf dem eigenen Rechner; auf GitHub gilt nur „läuft und rechnet richtig“
AUF_GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
from PySide6.QtCore import Qt                                                                # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
ok = True


def check(name, bedingung, info=""):
    global ok
    ok = ok and bool(bedingung)
    print(("PASS " if bedingung else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: None))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

work = tempfile.mkdtemp(prefix="fem_st1_")
BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)

# ---------------------------------------------------------------------------------------------------- A  Protokoll
from src import protokoll                                                                    # noqa: E402


class _Sammler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.zeilen = []

    def emit(self, rec):
        self.zeilen.append((rec.levelno, rec.getMessage()))


samm = _Sammler()
lg = logging.getLogger("st1_test")
lg.setLevel(logging.INFO)
lg.propagate = False
lg.addHandler(samm)
alt_logger = protokoll._logger
protokoll._logger = lg
try:
    with protokoll.aktion("Probe schnell", haenger_s=0):
        pass
    with protokoll.aktion("Probe langsam", haenger_s=0, warn_s=0.05):
        time.sleep(0.1)
    fehler = False
    try:
        with protokoll.aktion("Probe Fehler", haenger_s=0):
            raise ValueError("x")
    except ValueError:
        fehler = True
finally:
    protokoll._logger = alt_logger
txt = [z[1] for z in samm.zeilen]
check("A Protokoll: Beginn- und Endzeile mit Dauer", "Probe schnell …" in txt and any(t.startswith("Probe schnell: ") and t.endswith(" s") for t in txt), str(txt[:2]))
check("A Protokoll: langsame Aktion als Warnung", any(l == logging.WARNING and "(langsam)" in t for l, t in samm.zeilen))
check("A Protokoll: Fehler laufen weiter und stehen mit Dauer im Protokoll", fehler and any(t.startswith("Probe Fehler: ") for t in txt))
protokoll.info("ohne Protokoll darf nichts passieren")                       # kein Logger → keine Ausnahme

# ---------------------------------------------------------------------------------------------------- B  STL-Fenster
import src.stl_import_dialog as SD                                                           # noqa: E402
from build123d import Box, Cylinder, Pos, export_stl                                         # noqa: E402

stl = os.path.join(work, "Platte_mit_Bohrung.stl")
koerper = Box(60, 40, 10) - Pos(10, 0, 0) * Cylinder(6, 10) - Pos(-15, 8, 0) * Cylinder(3, 10)
export_stl(koerper, stl, tolerance=0.01, angular_tolerance=0.1)
slider = os.path.join(ROOT, "beispiele", "STL_Import", "Slider.stl")
if os.path.exists(slider):
    stl = slider                                                              # lokale Nutzerdatei (nicht im Repository)
samm.zeilen.clear()
protokoll._logger = lg
try:
    t0 = time.perf_counter()
    dlg = SD.StlImportDialog(stl)
    dlg.plotter.window_size = (900, 650)
    laden_ok = dlg.laden()
    dlg.plotter.render()
    t_laden = time.perf_counter() - t0
    zeiten = []
    for r in range(len(dlg.zeilen)):
        t1 = time.perf_counter()
        dlg.waehle_zeile(r)
        zeiten.append(time.perf_counter() - t1)
    klick = []
    n_treffer = 0
    for x in range(60, 840, 40):
        for y in range(50, 600, 40):
            t1 = time.perf_counter()
            if dlg.waehle_bei(x, y) is not None:
                n_treffer += 1
            klick.append(time.perf_counter() - t1)
    t1 = time.perf_counter()
    zeilen_kette = dlg.waehle_kette(0)
    t_kette = time.perf_counter() - t1
    dlg.rueckgaengig()
finally:
    protokoll._logger = alt_logger
txt = [z[1] for z in samm.zeilen]
name = os.path.basename(stl)
check("B STL-Fenster: Laden und Erkennen, Gebiete vorhanden", laden_ok and len(dlg.zeilen) >= 3,
      f"{len(dlg.zeilen)} Gebiete, {t_laden:.1f} s ({name})")
check("B STL-Fenster: Zeile wählen je < 1 s", (max(zeiten) < 1.0 or AUF_GITHUB), f"max {max(zeiten) * 1000:.0f} ms bei {len(zeiten)} Zeilen")
check("B STL-Fenster: Klick im Bild je < 1 s (Ziel des Pakets)", (max(klick) < 1.0 or AUF_GITHUB) and n_treffer > 0,
      f"max {max(klick) * 1000:.0f} ms bei {len(klick)} Klicks, {n_treffer} Treffer")
check("B STL-Fenster: Flächenkette < 1 s", (t_kette < 1.0 or AUF_GITHUB) and len(zeilen_kette) >= 1, f"{t_kette * 1000:.0f} ms")
check("B STL-Fenster: Import im Protokoll (Laden, Klicks, Kette, Rückgängig)",
      any("Datei laden und Flächen erkennen …" in t for t in txt) and any("Klick im Bild: " in t for t in txt)
      and any("Flächenkette wählen: " in t for t in txt) and any("Rückgängig: " in t for t in txt)
      and all(name in t for t in txt), f"{len(txt)} Zeilen, z. B. {txt[0] if txt else ''}")
dlg.reject()

# ---------------------------------------------------------------------------------------------------- C  MehrOrdnerSpeicher
from src.postprocessing.result_snapshot import ResultStore, MehrOrdnerSpeicher               # noqa: E402

bsp = os.path.join(ROOT, "beispiele", "kragbalken", "varianten")
quelle = ResultStore(bsp)
metas = quelle.list()
check("E Beispielordner Kragbalken: mindestens drei Varianten, Namen verschieden",
      len(metas) >= 3 and len({m["name"] for m in metas}) == len(metas), str([m["name"] for m in metas]))
ord_a, ord_b = os.path.join(work, "ordnerA", "varianten"), os.path.join(work, "ordnerB", "varianten")
shutil.copytree(bsp, ord_a)
shutil.copytree(bsp, ord_b)                                                  # gleiche Kennungen in beiden Ordnern
for m in metas[1:]:
    shutil.rmtree(os.path.join(ord_a, m["id"]))                              # A: nur die erste Variante
shutil.rmtree(os.path.join(ord_b, metas[0]["id"]))                           # B: ohne die erste (aber alle anderen)
speicher = MehrOrdnerSpeicher([ord_a, ord_b])
liste = speicher.list()
ids = [m["id"] for m in liste]
check("C Zwei Ordner: alle Varianten beider Ordner, Ordnername je Variante",
      len(liste) == 1 + (len(metas) - 1) and {m["ordner"] for m in liste} == {"varianten"} and len(speicher.ordner) == 2,
      f"{len(liste)} Varianten")
# gleiche Kennung in beiden Ordnern → beide sichtbar
shutil.copytree(os.path.join(bsp, metas[0]["id"]), os.path.join(ord_b, metas[0]["id"]))
liste = speicher.list()
ids = [m["id"] for m in liste]
check("C Gleiche Kennung in beiden Ordnern: beide bleiben getrennt erhalten", len(liste) == len(metas) + 1 and len(set(ids)) == len(ids),
      str(ids))
vid_b = next(i for i in ids if "/" in i)
surf, meta = speicher.load(vid_b)
check("C Laden aus dem zweiten Ordner liefert Fläche und Metadaten", surf.n_points > 1000 and meta["id"] == vid_b or meta.get("name"),
      f"{surf.n_points} Knoten")
check("C Ordner doppelt hinzufügen wird abgelehnt, letzter Ordner bleibt", not speicher.hinzu(ord_a) and not MehrOrdnerSpeicher(ord_a).entfernen(ord_a))
neu = speicher.rename(ids[-1], "Umbenannt ST1")
check("C Umbenennen im richtigen Ordner, Kennung bleibt auffindbar", speicher.meta(neu)["name"] == "Umbenannt ST1", neu)

# ---------------------------------------------------------------------------------------------------- D  Vergleichsfenster
from src.postprocessing.compare_window import CompareWindow                                  # noqa: E402

shutil.rmtree(ord_b)
os.makedirs(os.path.join(work, "projekt_alu"))
ord_b = os.path.join(work, "projekt_alu", "varianten_alu")
shutil.copytree(bsp, ord_b)
for m in metas:
    if m["name"] != "Kragbalken Aluminium":
        shutil.rmtree(os.path.join(ord_b, m["id"]))
ord_a2 = os.path.join(work, "projekt_500", "varianten_500")
shutil.copytree(bsp, ord_a2)
for m in metas:
    if m["name"] != "Kragbalken 500 N":
        shutil.rmtree(os.path.join(ord_a2, m["id"]))
cw = CompareWindow(ord_a2)
cw.resize(1500, 900)
cw.show()
app.processEvents()
n1 = cw.list.count()
text1 = cw.folder_label.text()
check("D Ein Ordner: Liste wie bisher, Ordnername oben", n1 == 1 and "varianten_500" in text1 and "[" not in cw.list.item(0).text(), text1)
check("D Ein Ordner: Knopf „Ordner aus der Liste nehmen“ ausgeblendet", not cw.btn_drop.isVisible())
check("D Weiteren Ordner hinzufügen", cw._add_folder(ord_b) and cw.list.count() == 2, f"{cw.list.count()} Zeilen")
texte = [cw.list.item(i).text() for i in range(cw.list.count())]
check("D Liste zeigt die Ordnernamen", any("[varianten_500]" in t for t in texte) and any("[varianten_alu]" in t for t in texte), str(texte))
check("D Ordnerzeile nennt beide Ordner", "varianten_500" in cw.folder_label.text() and "varianten_alu" in cw.folder_label.text(),
      cw.folder_label.text())
for i in range(cw.list.count()):
    cw.list.item(i).setCheckState(Qt.Checked)
app.processEvents()
check("D Ergebnisse aus beiden Ordnern gleichzeitig angezeigt", len(cw._views) == 2, f"{len(cw._views)} Ansichten")
d = {}
for vid in cw._checked_ids():
    s_, m_ = cw._get(vid)
    d[m_["name"]] = s_.n_points
check("D Beide Ergebnisse laden (zwei verschiedene Varianten)", len(d) == 2, str(sorted(d)))
pfad_bild = os.path.join(BILD, "ST1_vergleich_zwei_ordner.png")
try:
    cw.plotter.screenshot(pfad_bild)
except Exception as e:                                                       # noqa: BLE001
    print("Bild nicht erzeugt:", e)
check("D Ordner wieder aus der Liste nehmen", cw._drop_folder(ord_b) and cw.list.count() == 1 and len(cw.store.ordner) == 1,
      f"{cw.list.count()} Zeile(n)")
check("D Letzten Ordner nicht entfernbar", cw._drop_folder() is False)
cw.close()

shutil.rmtree(work, ignore_errors=True)
print("ALLE BESTANDEN" if ok else "FEHLER", flush=True)
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
