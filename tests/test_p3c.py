# testart: cpu
"""P3C (Bedienung, v4.2.1): Eingabeprüfung (U2), Bettung c = E/t, Autosicherung (F8), Meldungsliste (U6),
Modellprüfung in Schritt-Leiste/Lösen (U7, F3), Export-Knopf. Aufruf: venv\\Scripts\\python.exe tests\\test_p3c.py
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


from PySide6.QtWidgets import QApplication, QMessageBox, QLineEdit, QDialogButtonBox    # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: None))
import src.main as M                                                                    # noqa: E402
from src.ui.input_check import parse_number, check_text, attach_check, guard_dialog     # noqa: E402

# --- U2
check("Dezimalkomma", parse_number("1,5") == 1.5 and parse_number(" -2.25 ") == -2.25)
bad = 0
for t in ("abc", "", "nan", "inf", "1,2,3"):
    try:
        parse_number(t)
    except ValueError:
        bad += 1
check("ungültige Zahlen abgelehnt", bad == 5)
check("Arten", check_text("0", "positiv") and not check_text("1", "positiv") and not check_text("", "leer_ok_positiv")
      and not check_text("", "zahl_leer_ok") and check_text("-1", "nichtneg"))
e = QLineEdit("1,5")
v = attach_check(e, "positiv", "Dicke")
check("Feld gültig", v() and not e.property("eingabe_fehler"))
e.setText("x")
check("Feld rot + Tooltip", not v() and e.property("eingabe_fehler") is True and "Dicke" in e.toolTip(), e.toolTip())
bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
guard_dialog(bb.button(QDialogButtonBox.Ok), [(e, "positiv", "t")])
check("OK gesperrt", not bb.button(QDialogButtonBox.Ok).isEnabled())
e.setText("2")
check("OK frei", bb.button(QDialogButtonBox.Ok).isEnabled())

w = M.MainWindow()
w.resize(1400, 850)
w.show()
app.processEvents()

# --- Bettung E/t
wid, read, _f = w._bedding_widget(None, 210000.0)
r = read()
check("Bettung: Projektwerkstoff E/t = 210000/10", abs(r["bedding"] - 21000.0) < 1e-9 and r["bed_thickness"] == 10.0
      and r["bed_material"] == "Projektwerkstoff", r)
wid2, read2, _f = w._bedding_widget({"bedding": 123.0}, 210000.0)
check("Bettung: altes Projekt nur c → direkt", read2() == {"bedding": 123.0}, read2())
wid3, read3, _f = w._bedding_widget({"bedding": 1000.0, "bed_material": "Kunststoffe: ABS (Acrylnitril-Butadien-Styrol)",
                                     "bed_thickness": 4.0}, 210000.0)
check("Bettung: gespeicherte Werte → E/t = 2200/4", abs(read3()["bedding"] - 550.0) < 1e-9, read3())
check("EXTRA_BC_KEYS", "bed_material" in M.EXTRA_BC_KEYS and "bed_thickness" in M.EXTRA_BC_KEYS)

# --- Meldungsliste
w.statusBar().showMessage("Test A")
w.statusBar().showMessage("Fehler: Test B")
w.statusBar().showMessage("Fehler: Test B")
msgs = [t for _z, t, _b in w.message_log.entries]
check("Meldungsliste: Verlauf, Duplikat unterdrückt", msgs[-2:] == ["Test A", "Fehler: Test B"], msgs[-3:])
check("Meldungsliste: Problem erkannt, Knopf", w.message_log.entries[-1][2] and "🔔" in w.message_log.button.text(),
      w.message_log.button.text())

# --- Modellprüfung: ohne Modell/Lager blockiert das Lösen
errs = []
w._show_error_dialog = lambda title, short, det: errs.append((title, short))
check("Modellprüfung blockiert ohne Modell", w._preflight_check() is False and errs and "Modell" in errs[0][1], errs)

# --- Export ohne Ergebnis, Autosave
check("Export ohne Ergebnis → None", w._export_grid() is None)
work = tempfile.mkdtemp(prefix="fem_p3c_")
w._autosave_path = lambda: os.path.join(work, "auto", "autosave.json")
step = os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step")
w.on_import_cad(step)
app.processEvents()
check("Autosave: ohne Änderung nichts", (w.setWindowModified(False), w._autosave_now())[1] is None)
w.setWindowModified(True)
p = w._autosave_now()
check("Autosave: Datei geschrieben", p and os.path.exists(p) and os.path.getsize(p) > 100, p)
w._update_steps()
check("Schritt-Leiste: Modellprüfung zeigt Fehler", "Modellprüfung" in w.step_bar.info.text() and "Fehler" in w.step_bar.info.text(),
      w.step_bar.info.text())
w2 = M.MainWindow()
w2._autosave_path = w._autosave_path
w2.restore_autosave(p)
app.processEvents()
check("Autosave: Wiederherstellen lädt Bauteile, bleibt ungespeichert", len(w2.cad_parts) >= 1 and w2.isWindowModified()
      and w2.project_file is None, (len(w2.cad_parts), w2.isWindowModified()))
w2._autosave_clear()
check("Autosave: gelöscht", not os.path.exists(p))

print("ALLE TESTS OK" if ok else "FEHLER")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
