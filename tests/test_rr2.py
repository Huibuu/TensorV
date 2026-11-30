# testart: gpu
r"""
RR2 (EX3-Befund, Doku 42): Ergebniskarte nach Exact mit Zwischenschritten. Ursache: war beim Ende der Rechnung „Rapid“
eingestellt (während der Rechnung umgeschaltet bzw. Rechnung ohne Moduswechsel gestartet), bildete die Karte ihre Zahlen aus
den fehlenden Rapid-Ergebnissen („cannot reshape array of size 1 into shape (3)“) – keine Karte, keine Ampel.

Prüft am mitgelieferten Kragbalken (Kopie), Exact mit großer Verformung und 5 Zwischenschritten:
  A  normal in Exact gerechnet: Karte, Ampel, Kurzfassung mit den Werten des Schrittendes
  B  gewählte Stellung mit vollen Feldern → deren Werte; ohne volle Felder → Schrittende
  C  während der Rechnung auf Rapid umgeschaltet → Ergebnis wird in Exact gezeigt, Karte wie in A

Aufruf: venv\Scripts\python.exe tests\test_rr2.py [bildordner]     (offscreen, Rechenkern nötig, ca. 2 min)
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


def karte():
    m = w.eval_model
    for r in range(m.rowCount()):
        if str(m.item(r).data()) == "ergebnis_karte":
            it = m.item(r)
            return it.text(), [it.child(i).text() for i in range(it.rowCount())]
    return None


def ende_werte(pe):
    f = pe.lastfall().felder
    return float(np.nanmax(f["nodal_stress_vm"])), float(np.nanmax(np.linalg.norm(f["displacements"], axis=1)))


def gleich(daten, soll):
    return daten[0] is not None and daten[3] is not None and abs(daten[0] - soll[0]) <= 1e-9 * soll[0] \
        and abs(daten[3] - soll[1]) <= 1e-9 * soll[1]


print("== A  Exact mit 5 Zwischenschritten", flush=True)
pe = rechne()
check("Exact-Rechnung fertig", pe is not None, meldungen[-2:])
if pe is None:
    beenden(1)
lr = pe.lastfall()
n_st = sum(1 for pf in lr.inkremente if pf.get("stellung"))
check("Zwischenschritte vorhanden (Stellungen)", n_st >= 3, f"{n_st} Stellungen, {len(lr.inkremente)} Inkremente")
soll = ende_werte(pe)
k = karte()
check("A Ergebniskarte vorhanden, Kopf und Kurzfassung (mindestens 3 Zeilen)", k is not None and len(k[1]) >= 3, k)
d = w._ergebnis_karte_daten()
check("A Karte zeigt das Schrittende (Spannung und Verschiebung), Sicherheit für die Ampel vorhanden",
      gleich(d, soll) and d[1] is not None and d[1] > 0, f"{d} gegen {soll}")
w.grab().save(os.path.join(bilder, "RR2_karte_A_exact.png"))

print("== B  gewählte Stellung", flush=True)
i_st = next(i for i, pf in enumerate(lr.inkremente) if pf.get("stellung"))
w._praezise_inkr = i_st
f_st = lr.inkremente[i_st]
soll_st = (float(np.nanmax(f_st["nodal_stress_vm"])),        # Stellungen sind einfach genau gespeichert → doppelt rechnen
           float(np.nanmax(np.linalg.norm(np.asarray(f_st["displacements"], float), axis=1))))
d = w._ergebnis_karte_daten()
check("B gewählte Stellung mit vollen Feldern → deren Werte", gleich(d, soll_st) and soll_st[0] < soll[0], f"{d}")
u_alt = f_st.pop("displacements")
d = w._ergebnis_karte_daten()
check("B Stellung ohne volle Felder → Schrittende", gleich(d, soll), f"{d}")
f_st["displacements"] = u_alt
w._praezise_inkr = None

print("== C  während der Rechnung auf Rapid umgeschaltet", flush=True)
w.zeige_praezise_schritt(1)
w._praezise_inkr = i_st                     # eine Stellung des alten Ergebnisses war gewählt
mit.text.clear()
pe2 = rechne(lambda: w.set_modus("schnell"))
check("C Exact-Rechnung fertig", pe2 is not None, meldungen[-2:])
if pe2 is not None:
    soll2 = ende_werte(pe2)
    check("C fertiges Ergebnis wird in Exact angezeigt, ohne alte Stellung",
          w.modus == "praezise" and w._praezise_anzeige_aktiv() and getattr(w, "_praezise_inkr", None) is None, w.modus)
    k = karte()
    check("C Ergebniskarte vorhanden", k is not None and len(k[1]) >= 3, k)
    check("C Karte zeigt das Schrittende", gleich(w._ergebnis_karte_daten(), soll2), f"{soll2}")
    check("C keine Meldung „Ergebniskarte nicht möglich“", "Ergebniskarte nicht möglich" not in "".join(mit.text))
    w.grab().save(os.path.join(bilder, "RR2_karte_C_nach_rapid.png"))
    # danach in Rapid ohne Rapid-Ergebnis: keine Zahlen statt Absturz beim Bilden der Karte
    w.set_modus("schnell")
    pump()
    mit.text.clear()
    try:
        d = w._ergebnis_karte_daten()
        check("C Rapid ohne Rapid-Ergebnis: keine Kartendaten, kein Fehler", d[0] is None and d[3] is None, f"{d}")
    except Exception as e:  # noqa: BLE001
        check("C Rapid ohne Rapid-Ergebnis: keine Kartendaten, kein Fehler", False, e)

print("== D  Hinweis auf dünne Wände überschreibt die Meldung der Aktion nicht", flush=True)
import src.geometry.wall_thickness as WT  # noqa: E402

WT.thin_wall_hint = lambda *a, **k: "PRÜFHINWEIS dünne Wände"
w.set_modus("schnell")
w.res_spinbox.setValue(40)
w.on_voxelize()
w.statusBar().showMessage("Rückgängig: Probe – Geometrie wiederhergestellt")
t0 = time.perf_counter()
while "PRÜFHINWEIS" not in w.statusBar().currentMessage() and time.perf_counter() - t0 < 30:
    app.processEvents()
    time.sleep(0.05)
st = w.statusBar().currentMessage()
check("D Meldung der Aktion und Hinweis stehen beide da", "Geometrie wiederhergestellt" in st and "PRÜFHINWEIS" in st, st[:160])
w.on_voxelize()
t0 = time.perf_counter()
while "PRÜFHINWEIS" not in w.statusBar().currentMessage() and time.perf_counter() - t0 < 30:
    app.processEvents()
    time.sleep(0.05)
st = w.statusBar().currentMessage()
check("D nach reiner Voxelisierung wie bisher: „Voxelisierung erfolgreich … Hinweis“",
      st.startswith("Voxelisierung erfolgreich") and "PRÜFHINWEIS" in st and st.count("PRÜFHINWEIS") == 1, st[:160])

print("ALLE PASS" if ok else "FEHLER", flush=True)
beenden(0 if ok else 1)
