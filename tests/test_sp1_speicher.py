# testart: gpu
"""SP1 (Runde P Teil 1c, Nutzerprüfung N10/N11): Arbeitsspeicher und Varianten.

Aufruf: venv\\Scripts\\python.exe tests\\test_sp1_speicher.py      (GPU, ~3 min; Rechnung wie im GUI, Fenster offscreen)

N11 – Varianten nur auf Wunsch:
  * „Alle vergleichen“ legt im Variantenordner des Projekts nichts an (temporärer Ordner, beim Schließen gelöscht);
  * der Speichern-Dialog hat den Standardknopf „Nur Projekt“ und nennt die Zahl der vorhandenen Varianten;
  * Strg+S (Standardknopf) mit Ergebnis legt keine Variante an;
  * „Variante speichern“ legt genau eine an und die Statusleiste nennt die Zahl.
N10 – Arbeitsspeicher: Kragbalken (Beispiel) bei 1,25 Mio. Voxel, 3 Lastfälle × 5 Rechnungen, jede Runde Varianten aller
  Lastfälle ablegen und „Alle vergleichen“ öffnen/schließen. Schwelle (Messung Doku 33 „## SP1“, vorher 1,60 / 1,41):
  Spitze und Stand nach der 5. Rechnung höchstens das 1,5-Fache des Stands nach der 1. Rechnung; Feldspeicher des
  Interpolators nach jeder Rechnung leer; bei knappem Arbeitsspeicher keine Variante, sondern Warnung (kein Absturz).
"""
import gc
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import psutil                                                           # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings, QCoreApplication, QEvent          # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
from src.postprocessing.result_snapshot import ResultStore, project_store_dir   # noqa: E402
from src.ui.load_case_table import reference_value                      # noqa: E402

work = tempfile.mkdtemp(prefix="sp1_test_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, str(a[1]), str(a[2])[:300]))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
PROC = psutil.Process()
MB = 2 ** 20


def pump(n=6):
    for _ in range(n):
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def rss():
    pump(10)
    gc.collect()
    pump(4)
    return PROC.memory_info().rss / MB


def anzahl(w):
    return len(ResultStore(project_store_dir(w.project_file)).list())


try:
    quelle = os.path.join(ROOT, "beispiele", "kragbalken")
    ziel = os.path.join(work, "kragbalken")
    shutil.copytree(quelle, ziel)
    shutil.rmtree(os.path.join(ziel, "varianten"), ignore_errors=True)       # leerer Variantenordner
    w = M.MainWindow()
    w.resize(1400, 900)
    w.show()
    pump(10)
    w.load_project_file(os.path.join(ziel, "Kragbalken.json"))
    pump(20)
    w.res_spinbox.setValue(500)
    lasten = [b for b in w.bcs if b.get("type") == "force"]
    ref0 = reference_value(lasten[0])
    w.set_reiter(3)

    def rechnen(r):
        lasten[0]["load_cases"] = {str(k): ref0 * (1.0 + 0.1 * r) * (0.5 ** (k - 1)) for k in (1, 2, 3)}
        w._refresh_load_case_labels()
        if r == 1:
            w.on_voxelize()
        w.on_solve()
        pump(30)
        assert w.computed_results is not None, f"nicht gerechnet {meld[-2:]}"

    # ---- N11: keine ungefragten Varianten --------------------------------------------------------------------------
    rechnen(1)
    check("3 Lastfälle gerechnet", len(w.load_case_results) == 3, sorted(w.load_case_results))
    w.save_project_files(True)                                      # Projektordner anlegen (wie Strg+S ohne Ergebnisfrage)
    n0 = anzahl(w)
    w.on_compare_load_cases()
    cw = getattr(w, "_compare_window", None)
    tmp = getattr(cw, "temp_ordner", None)
    check("Alle vergleichen: Fenster mit 3 Lastfällen, nichts im Variantenordner des Projekts",
          cw is not None and len(cw._views) == 3 and anzahl(w) == n0 and tmp and os.path.isdir(tmp),
          f"{n0} -> {anzahl(w)}, Ansichten {None if cw is None else len(cw._views)}")
    cw.close()
    pump(10)
    check("Alle vergleichen: temporärer Ordner nach dem Schließen gelöscht", tmp and not os.path.exists(tmp), tmp)

    texte = {}
    _exec, _clicked = QMessageBox.exec, QMessageBox.clickedButton

    def fake_exec(self):
        texte["standard"] = self.defaultButton().text().replace("&", "")
        texte["info"] = self.informativeText()
        return 0

    QMessageBox.exec = fake_exec
    QMessageBox.clickedButton = lambda self: self.defaultButton()          # Nutzer drückt nur Enter
    try:
        n_vor = anzahl(w)
        w.on_save_project(direkt=True)
    finally:
        QMessageBox.exec, QMessageBox.clickedButton = _exec, _clicked
    check("Speichern-Dialog: Standardknopf „Nur Projekt“", texte.get("standard") == "Nur Projekt", texte.get("standard"))
    erwartet = "bisher 1 Variante." if n_vor == 1 else f"bisher {n_vor} Varianten."
    check("Speichern-Dialog nennt die Zahl der Varianten", erwartet in texte.get("info", ""),
          texte.get("info", "")[-120:])
    check("Strg+S (Enter im Dialog) legt keine Variante an", anzahl(w) == n_vor, f"{n_vor} -> {anzahl(w)}")

    vids = w._save_load_case_snapshots("T", choice=("T", [0]))
    check("„Variante speichern“ legt genau die gewählte Variante an", vids and len(vids) == 1 and anzahl(w) == n_vor + 1,
          f"{n_vor} -> {anzahl(w)}")
    check("Statusleiste nennt die Zahl der Varianten", f"{anzahl(w)} Varianten" in w.statusBar().currentMessage(),
          w.statusBar().currentMessage())

    # ---- N10: Speicher über 5 Runden -------------------------------------------------------------------------------
    rss_rechnung, spitze = [], []
    for r in range(1, 6):
        if r > 1:
            rechnen(r)
        rss_rechnung.append(rss())
        sm = getattr(w, "_shared_mapper", None)
        gpu_ = getattr(sm[1], "_gpu", None) if sm else None
        leer = gpu_ is None or not getattr(gpu_, "_cache", None)
        check(f"Runde {r}: Feldspeicher des Interpolators nach der Rechnung leer", leer)
        w._save_load_case_snapshots(f"R{r}", choice=(f"R{r}", [0, 1, 2]))
        spitze.append(rss())
        if r in (1, 5):
            w.on_compare_load_cases()
            pump(30)
            spitze.append(rss())
            cwr = getattr(w, "_compare_window", None)
            if cwr is not None:
                cwr.close()
                cwr.deleteLater()
            pump(30)
            spitze.append(rss())
    print(f"RSS nach jeder Rechnung {[round(x) for x in rss_rechnung]} MB; Spitzen/Stände {[round(x) for x in spitze]} MB",
          flush=True)
    check("Nach 15 Rechnungen: Stand höchstens das 1,5-Fache der 1. Rechnung",
          rss_rechnung[-1] <= 1.5 * rss_rechnung[0], f"{rss_rechnung[-1]:.0f} / {rss_rechnung[0]:.0f} = "
                                                    f"{rss_rechnung[-1] / rss_rechnung[0]:.2f}")
    check("Höchster Stand (Varianten, Vergleichsfenster) höchstens das 1,5-Fache der 1. Rechnung",
          max(spitze) <= 1.5 * rss_rechnung[0], f"{max(spitze):.0f} / {rss_rechnung[0]:.0f} = {max(spitze) / rss_rechnung[0]:.2f}")

    # ---- knapper Arbeitsspeicher: Warnung statt Absturz --------------------------------------------------------------
    n_vor = anzahl(w)
    meld.clear()
    _knapp = M.MainWindow._ram_knapp
    M.MainWindow._ram_knapp = lambda self: True
    try:
        v = w.on_save_snapshot(name="knapp")
    finally:
        M.MainWindow._ram_knapp = _knapp
    check("Arbeitsspeicher knapp: Variante nicht gespeichert, Warnung statt Absturz",
          v is None and anzahl(w) == n_vor and any("knapp" in m[1] for m in meld), f"{v} {meld[-1:]}")
    w.close()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
