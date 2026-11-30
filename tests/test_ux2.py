# testart: cpu
r"""
Benutzerfreundlichkeit UX2 (Doku 54 § 6, Doku 57 § 6.1): U126 „Projekt öffnen“ fragt bei ungespeicherten Änderungen,
U128 Prüfliste ohne „Trotzdem rechnen“ bei Fehlern und nur eine Rückfrage, U132 Tastenkürzel (fensterweit, feste Kürzel),
U63 lange Meldung gekürzt, U100 Fenster im Bild, B8 Enter im Dialog schließt nicht, U135 Texte („rechnen“, „Sie“).

Aufruf: venv\Scripts\python.exe tests\test_ux2.py     (offscreen, keine Rechnung, keine GPU)
"""
import os
import sys
import tempfile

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


from PySide6.QtCore import QSettings, Qt                                                      # noqa: E402
from PySide6.QtGui import QShortcut                                                           # noqa: E402
from PySide6.QtTest import QTest                                                              # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QMessageBox, QVBoxLayout     # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ux2_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: QMessageBox.Yes))


def pump(n=8):
    for _ in range(n):
        app.processEvents()


w = M.MainWindow()
w.show()
pump()

print("== U126 Projekt öffnen fragt", flush=True)
geladen, antworten = [], []
w.load_project_file = lambda p: geladen.append(p)
w._rueckfrage_im_test = True
w._ungespeichert_rueckfrage = lambda text: (antworten.append(text), w._antwort)[1]
w.cad_parts = [object()]
w.setWindowModified(True)
w._antwort = "abbrechen"
w.projekt_oeffnen_fragen("a.json")
check("Abbrechen: Projekt wird nicht geöffnet, es wurde gefragt", not geladen and len(antworten) == 1 and "Öffnen" in antworten[0], antworten)
w._antwort = "verwerfen"
w.projekt_oeffnen_fragen("b.json")
check("Verwerfen: Projekt wird geöffnet", geladen == ["b.json"], geladen)
w.setWindowModified(False)
n = len(antworten)
w.projekt_oeffnen_fragen("c.json")
check("Ohne Änderungen keine Rückfrage", geladen[-1] == "c.json" and len(antworten) == n)
w.cad_parts = []
w.setWindowModified(False)

print("== U128 Prüfliste", flush=True)
from src.ui.pruefliste import Pruefpunkt, PruefListe                                          # noqa: E402
d1 = PruefListe(w, [Pruefpunkt("fehler", "Keine Lagerung: x", 2)])
check("Fehler: kein „Trotzdem rechnen“", d1.rechnen_btn.isHidden() and not d1.abbrechen_btn.isHidden())
d2 = PruefListe(w, [Pruefpunkt("warnung", "Keine Last: x", 2)])
check("Warnung: „Trotzdem rechnen“ da und Standard", not d2.rechnen_btn.isHidden() and d2.rechnen_btn.isDefault())
import inspect                                                                                # noqa: E402
src_solve = inspect.getsource(M.MainWindow.on_solve) + inspect.getsource(M.MainWindow._rapid_rechnen)   # RR1: der Rapid-Teil steht seit WK1 (88e012c) in _rapid_rechnen
check("Modellprüfung fragt nach der Prüfliste nicht zweimal", "_pruefliste_gezeigt" in src_solve)

print("== U132 Tastenkürzel", flush=True)
from src.ui import shortcuts as SC                                                            # noqa: E402
qs = [q for q in w.findChildren(QShortcut) if q.key().toString() in ("Ctrl+I", "Ctrl+G", "Ctrl+P")]
check("Strg+I/G/P als Fensterkürzel (wirken in jedem Reiter)", len(qs) == 3 and w.import_btn.shortcut().isEmpty(),
      [q.key().toString() for q in qs])
check("Tooltip nennt das Kürzel", "Ctrl+I" in w.import_btn.toolTip())
check("Rückgängig/Rechnen behalten ihr Knopfkürzel", w.undo_btn.shortcut().toString() == "Ctrl+Z"
      and w.solve_btn.shortcut().toString() == "F5")
standard = {d for _, _, d in SC.SHORTCUTS if d}
check("Standardbelegung kollidiert nicht mit festen Kürzeln", not (standard & set(SC.FESTE_KUERZEL)), standard & set(SC.FESTE_KUERZEL))
SC.apply(w)
qs2 = [q for q in w.findChildren(QShortcut) if q.key().toString() == "Ctrl+I" and q.isEnabled()]
check("Erneutes Anwenden doppelt keine Kürzel", len(qs2) == 1, len(qs2))

print("== U63 Meldung gekürzt", flush=True)
lang = "⚠ Modellprüfung: 3 Fehler, 5 Warnung(en) – Klick auf „Rechnen“ zeigt die Ursache und noch viel mehr Text dahinter"
w.meldung_kurz_setzen(lang)
check("Meldung gekürzt mit Tooltip", w.step_bar.info.text().endswith("…") and w.step_bar.info.toolTip() == lang
      and w.step_bar.info.maximumWidth() <= 340, w.step_bar.info.text())

print("== U100 Fenster im Bild", flush=True)
from PySide6.QtGui import QGuiApplication                                                     # noqa: E402
g = QGuiApplication.primaryScreen().availableGeometry()
w.move(g.right() - 200, g.top())
pump()
w._im_bild_halten()
check("Fenster nach Verschieben wieder ganz im Bild", g.contains(w.frameGeometry()) or w.frameGeometry().right() <= g.right() + 1,
      f"{w.frameGeometry()} in {g}")
check("Größen-/Lageänderung löst die Prüfung aus", getattr(w, "_bild_timer", None) is not None)

print("== B8 Enter im Dialog", flush=True)
from src.ui.input_check import enter_springt_weiter                                           # noqa: E402
dlg = QDialog(w)
lay = QVBoxLayout(dlg)
e1, e2 = QLineEdit(), QLineEdit()
lay.addWidget(e1)
lay.addWidget(e2)
from PySide6.QtWidgets import QDialogButtonBox                                                # noqa: E402
bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
bb.accepted.connect(dlg.accept)
lay.addWidget(bb)
enter_springt_weiter(dlg)
dlg.show()
e1.setFocus()
pump()
QTest.keyClick(e1, Qt.Key_Return)
pump()
check("Enter im ersten Feld: Dialog bleibt offen, Fokus im nächsten Feld", dlg.isVisible() and dlg.result() == 0 and e2.hasFocus(),
      f"visible={dlg.isVisible()} fokus_e2={e2.hasFocus()}")
dlg.close()

print("== U135 Texte", flush=True)
import glob, re                                                                               # noqa: E402
treffer = []
for f in glob.glob(os.path.join(ROOT, "src", "**", "*.py"), recursive=True):
    for i, z in enumerate(open(f, encoding="utf-8"), 1):
        if z.lstrip().startswith("#") or "print(" in z:
            continue
        if re.search(r"[\"'][^\"']*(neu lösen|zuerst lösen|Lastfälle lösen|\bBitte wähle\b|\bKlicke auf\b)", z):
            treffer.append(f"{os.path.basename(f)}:{i}")
check("Keine „lösen“-/Du-Texte mehr in Meldungen", not treffer, treffer)

w.hide()
print("\nGESAMT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
