# testart: cpu
r"""
UI1 (Runde P, Doku 59 T02/T03/T04/T06/T07/T08): Projektname im Titel, Speichern-Einblendung, Maße im Eigenschaftsfeld,
STEP-Knopf im Reiter Geometrie, Esc hebt Auswahl auf, Umrissfarbe, Kontaktflächen statt ganzes Bauteil, Seitenleiste ohne
waagrechte Rollleiste, Linksklick in „Geometrie anpassen“.

Aufruf: venv\Scripts\python.exe tests\test_ui1.py     (offscreen, keine Rechnung; ca. 1 min)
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


from PySide6.QtCore import QEvent, QSettings, Qt                                             # noqa: E402
from PySide6.QtGui import QKeyEvent                                                           # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox                               # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ui1_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: QMessageBox.Yes))


def pump(n=10):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


def baum_eintraege(w):
    out = []

    def rec(p):
        for r in range(p.rowCount()):
            it = p.child(r, 0)
            out.append(it)
            rec(it)
    rec(w.setup_model.invisibleRootItem())
    return out


def waehle(w, it):
    w.setup_tree.setCurrentIndex(w.setup_model.indexFromItem(it))
    pump()


w = M.MainWindow()
w.resize(1400, 900)
w.show()
pump()

print("== T02 Titel", flush=True)
check("Neues Projekt heißt „Unbenannt“", w.windowTitle().startswith("Unbenannt – TensorV"), w.windowTitle())
KRAG = os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken.json")      # TR3: die eingecheckte Datei (der Ordner Kragbalken/ liegt nicht im Repository, GitHub-Lauf)
P18 = r"<Referenzordner>\P18_Schnapphaken\P18_Schnapphaken.json"
w.load_project_file(KRAG)
pump(30)
name = os.path.splitext(os.path.basename(w.project_file))[0]
check("Geladenes Projekt: Name in der Überschrift", w.windowTitle().startswith(f"{name} – TensorV"), w.windowTitle())
check("Überschrift trägt den Änderungsstern [*]", "[*]" in w.windowTitle(), w.windowTitle())
w.set_modus("praezise")
check("Exact: Name und Modus", w.windowTitle().startswith(f"{name} – TensorV – Exact"), w.windowTitle())
w.set_modus("schnell")
check("Rapid: ohne Exact-Zusatz", "Exact" not in w.windowTitle(), w.windowTitle())
w._einblenden("Projekt gespeichert: Test", 300)
lb = w._einblend_label
check("Speichern-Einblendung sichtbar", lb.isVisible())
t0 = time.time()
while time.time() - t0 < 1.0:
    pump(2)
check("Einblendung verschwindet nach der Zeit", not any(x.text().startswith("Projekt gespeichert: Test") and x.isVisible()
                                                         for x in w.findChildren(QLabel)))

print("== T04 Maße im Eigenschaftsfeld", flush=True)
teile = [it for it in baum_eintraege(w) if str(it.data()).startswith("part_")]
waehle(w, teile[0])
texte = [x.text() for x in w.findChildren(QLabel) if x.isVisible()]
mass = [t for t in texte if t.startswith("Außenmaße:")]
check("Außenmaße x/y/z", bool(mass) and "×" in mass[0], mass[:1])
check("Volumen und Masse", any("Volumen:" in t and "Masse:" in t for t in texte), [t for t in texte if "Volumen" in t][:1])
check("Kragbalken: 200 × 20 × 20 mm", bool(mass) and "200" in mass[0] and mass[0].count("20") >= 2, mass[:1])

print("== T07 STEP-Knopf im Reiter Geometrie", flush=True)
check("Knopf export_step_geo_btn vorhanden", hasattr(w, "export_step_geo_btn"))
w._reiter_delta(-10)
pump()
check("Knopf im Reiter 1 (Geometrie) sichtbar", w.export_step_geo_btn.isVisibleTo(w))
aufrufe = []
w.on_export_step = lambda *a: aufrufe.append(1)
w.export_step_geo_btn.click()
check("Knopf ruft die STEP-Ausgabe", aufrufe == [1])

print("== T03 Seitenleiste ohne waagrechte Rollleiste", flush=True)
sa = None
for i in range(w.tabs.count()):
    if w.tabs.tabText(i) == "Setup":
        w.tabs.setCurrentIndex(i)
        sa = w.tabs.widget(i)
pump()
bad = []
for it in baum_eintraege(w):
    waehle(w, it)
    if sa.horizontalScrollBar().maximum() > 0 or sa.widget().minimumSizeHint().width() > sa.viewport().width():
        bad.append((it.text()[:25], sa.widget().minimumSizeHint().width(), sa.viewport().width()))
check("Alle Baumeinträge (Bauteil, Werkstoff, Lager, Kraft …): 0 waagrechte Rollleisten", not bad, bad)
check("Rollbereich: waagrechte Leiste aus", sa.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff)

print("== T04 Esc hebt die Auswahl auf", flush=True)
bcs = [it for it in baum_eintraege(w) if str(it.data()).startswith("bc_")]
check("Randbedingung im Baum vorhanden", bool(bcs))
waehle(w, bcs[0])
check("Baumauswahl da", w.setup_tree.selectionModel().hasSelection())
w.selected_faces.append({"mesh": w.cad_parts[0]["mesh"], "part_idx": 0})
w.update_selection_visuals()
w.setup_tree.setFocus()
w.activateWindow()
pump()
ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
verbraucht = w._reiter_pfeilfilter.eventFilter(w.setup_tree, ev)
pump()
check("Esc wird verbraucht", verbraucht is True, verbraucht)
check("Esc: Baumauswahl aufgehoben", not w.setup_tree.selectionModel().hasSelection())
check("Esc: gewählte Flächen im 3D-Bild gelöscht", not w.selected_faces and not w.selected_actors)

print("== T08 Umrissfarbe, T04 Kontaktflächen", flush=True)
w._bg_is_white = False
check("Umriss weiß auf dunklem Hintergrund", w._umriss_farbe() == "white")
w._bg_is_white = True
check("Umriss schwarz auf hellem Hintergrund", w._umriss_farbe() == "black")
w._bg_is_white = False
from src.fenster.bauteile import KONTAKT_FARBE_A, KONTAKT_FARBE_B                             # noqa: E402
check("Kontaktfarben kräftig blau und rot", KONTAKT_FARBE_A == "#0050ff" and KONTAKT_FARBE_B == "#e60000")
if os.path.exists(P18):
    w.load_project_file(P18)
    pump(30)
    kont = [it for it in baum_eintraege(w) if str(it.data()).startswith("contact_")]
    check("Kontakt im Baum", len(kont) >= 1)
    if kont:
        waehle(w, kont[0])
        acts = w._contact_highlight
        teile_b = [p["mesh"].bounds for p in w.cad_parts]
        gesamt = max((b[1] - b[0]) * (b[3] - b[2]) * (b[5] - b[4]) for b in teile_b)
        vols = [(a.GetBounds()[1] - a.GetBounds()[0]) * (a.GetBounds()[3] - a.GetBounds()[2])
                * (a.GetBounds()[5] - a.GetBounds()[4]) for a in acts]
        check("Kontakt: Flächen markiert, Bauteile grau, nichts umschließt das ganze Bauteil",
              len(acts) >= 1 and getattr(w, "_cad_ist_grau", False) and max(vols) < gesamt,
              f"{len(acts)} Aktoren, größte Hülle {max(vols):.1f} < Bauteil {gesamt:.1f}")

print("== T06 Linksklick in „Geometrie anpassen“", flush=True)
import src.geometry_edit_dialog as G                                                          # noqa: E402
gerufen = []
d = G.GeometryEditDialog.__new__(G.GeometryEditDialog)
d.sketch_click = lambda x, y: False
d.on_right_click = lambda x, y, ctrl=False, alt=None: gerufen.append((x, y, ctrl))


class _I:
    def GetControlKey(self):
        return 1


class _P:
    class iren:
        interactor = _I()


d.plotter = _P()
d._links_klick(10, 20)
check("Linksklick wählt wie Rechtsklick (Strg wird mitgegeben)", gerufen == [(10, 20, True)], gerufen)

print("\nALLES GRÜN" if ok else "\nFEHLER")
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
