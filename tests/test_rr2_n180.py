# testart: gpu
r"""
N180 (NP1): Nach dem ersten Abspielen ist die letzte Stellung ohne Spannungen (dunkelblau, alles 0 MPa).
Kragbalken (Kopie), Exact, grosse Verformung, 5 Zwischenschritte; Abspielen, danach Farbfeld der stehenden Stellung pruefen.
Aufruf: venvScriptspython.exe tests	est_rr2_n180.py [bildordner]     (offscreen, Rechenkern, ca. 2 min)
"""
import io
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden  # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


class Mitschnitt(io.TextIOBase):
    """Ausgaben weiterreichen und merken (die Karte meldet Fehler nur auf der Konsole)."""

    def __init__(self, ziel):
        self.ziel, self.text = ziel, []

    def write(self, s):
        self.text.append(s)
        return self.ziel.write(s)

    def flush(self):
        self.ziel.flush()


app = QApplication.instance() or QApplication(sys.argv)
import src.main as M  # noqa: E402

work = tempfile.mkdtemp(prefix="rr2_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meldungen = []
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: meldungen.append(str(a[2])[:200])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
bilder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(bilder, exist_ok=True)
for _f in ("Kragbalken.json", "Kragbalken_model.stp"):
    shutil.copy2(os.path.join(ROOT, "beispiele", "kragbalken", _f), work)

mit = Mitschnitt(sys.stdout)
sys.stdout = mit


def pump(n=10):
    for _ in range(n):
        app.processEvents()


w = M.MainWindow()
w.resize(1600, 950)
w.show()
w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(str(kurz))
pump()
w.load_project_file(os.path.join(work, "Kragbalken.json"))
pump(20)
w.set_modus("praezise")
w.praezise_einst["grosse_verformung"] = True      # nichtlinear → CalculiX schreibt Inkremente (Stellungen)
w.praezise_einst["aus_voxel"] = False
w.zwischenschritte_rechnen, w.zwischenschritte_anzahl = True, 5


def rechne(waehrenddessen=None):
    vorher = w.praezise_ergebnis
    t0 = time.perf_counter()
    w.on_solve_praezise()
    getan = False
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        if waehrenddessen is not None and not getan:
            waehrenddessen()
            getan = True
        app.processEvents()
        time.sleep(0.05)
        if time.perf_counter() - t0 > 900:
            break
    pump(20)
    print(f"      (Exact {time.perf_counter() - t0:.1f} s)", flush=True)
    neu = w.praezise_ergebnis
    return neu if neu is not vorher else None

print("== Exact mit 5 Zwischenschritten", flush=True)
pe = rechne()
check("Exact-Rechnung fertig", pe is not None, meldungen[-2:])
if pe is None:
    beenden(1)


def feld_max():
    """Groesster Wert des angezeigten Skalarfelds auf der Ergebnisflaeche."""
    s = w.result_surface
    name = w.active_scalar
    from src import units as UN
    anz = UN.feld_anzeigename(name)
    arr = np.asarray(s.point_data[anz]) if anz in s.point_data else None
    return None if arr is None else float(np.nanmax(arr)), anz


print("   Auswahl:", w.result_combo.currentText(), "| Schritte:", w._schritt_anzahl(), flush=True)
c = w._wg_erfassen()
check("Wiedergabedaten erfasst", c is not None)
if c is not None:
    letzte = c["daten"][-1][0]
    check("letzter Lastschritt im Erfassten hat Spannungen > 0", float(np.nanmax(letzte)) > 1.0, f"max {np.nanmax(letzte):.3f}")
    st = c["exact"]
    mx = {k: (None if v[0] is None else round(float(np.nanmax(v[0])), 3)) for k, v in st.items()}
    print("   Stellungen max:", mx, flush=True)
    check("alle Stellungen haben Spannungsfeld > 0", all(v is not None and v > 0 for v in mx.values()), mx)
# Abspielen wie der Nutzer
w.schritt_abspiel_btn.setChecked(True)
t0 = time.perf_counter()
while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t0 < 120:
    app.processEvents()
    time.sleep(0.02)
pump(30)
m, anz = feld_max()
print("   nach Abspielen: Slider", w.stellung_slider.value(), "/", w.stellung_slider.maximum(), "Feld", anz, "max", m, flush=True)
check("nach dem Abspielen zeigt die letzte Stellung Spannungen (nicht 0)", m is not None and m > 1.0, f"max {m}")
w.grab().save(os.path.join(bilder, "RR2_N180_nach_abspielen.png"))
# jede Stellung am Regler: Feld nie leer (0 MPa)
nullen = []
for pos in range(w.stellung_slider.maximum() + 1):
    w.stellung_slider.setValue(pos)
    pump(5)
    m_, _ = feld_max()
    if m_ is None or m_ <= 1.0:
        nullen.append((pos, m_))
check("jede Stellung am Regler zeigt Spannungen > 0", not nullen, nullen)
# erneutes Abspielen (zweites Mal) und Ende
w.schritt_abspiel_btn.setChecked(True)
t0 = time.perf_counter()
while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t0 < 120:
    app.processEvents()
    time.sleep(0.02)
pump(30)
m, anz = feld_max()
check("nach dem zweiten Abspielen Spannungen > 0", m is not None and m > 1.0, m)
print("ALLE PASS" if ok else "FEHLER", flush=True)
beenden(0 if ok else 1)
