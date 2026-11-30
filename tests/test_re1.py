# testart: cpu
# (nur Oberfläche, offscreen, keine Rechnung)
"""Paket RE1 (Runde P Teil 2 Welle 5b): Standardanzeige je Reiter (N128), Rundung Auslastung (N118), Reibkraft-Rauschen (N124),
Kontakttext und Einführung (N130, N132). Aufruf:   venv\Scripts\python.exe tests\test_re1.py   (~20 s)
Bericht des Teilergebnisses (N120): braucht ein echtes Exact-Teilergebnis (Abbruch im Lauf, ~5 min, GPU-Vorlauf) – geprüft in
tests/test_rw1.py --teil (RW1, Teil D)."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def main():
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    _ini = QSettings(os.path.join(tempfile.mkdtemp(prefix="fem_re1t_"), "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: _ini)
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, **k: QMessageBox.Ok))
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    w = M.MainWindow()
    w.show()
    for _ in range(8):
        app.processEvents()

    # A  N128: Reiterwechsel 6 -> 2 -> 4 -> 5 (Nummern 1-basiert): Standard des neuen Reiters, Abweichung bis zum nächsten Wechsel
    w.set_reiter(5)                                           # Reiter 6
    w._sicht_cad, w._sicht_voxel = False, True                # Nutzer weicht ab
    check("A1 Abweichung gilt im Reiter", w._voxel_soll_sichtbar() is True and w._cad_soll_sichtbar() is False)
    w.set_reiter(1)                                           # Reiter 2
    check("A2 6 -> 2: Standard (Bauteil an, Voxelnetz aus)", w._sicht_cad is None and w._sicht_voxel is None
          and w._cad_soll_sichtbar() and not w._voxel_soll_sichtbar())
    w.set_reiter(3)                                           # Reiter 4 (Netz)
    check("A3 2 -> 4: Voxelnetz an", w._voxel_soll_sichtbar())
    w._sicht_voxel = False
    check("A4 Abweichung im Netz-Reiter möglich", not w._voxel_soll_sichtbar())
    w.set_reiter(4)                                           # Reiter 5
    check("A5 4 -> 5: Standard, Voxelnetz aus", w._sicht_voxel is None and not w._voxel_soll_sichtbar())
    w.set_reiter(4)
    w._sicht_cad = False
    w.set_reiter(4)                                           # gleicher Reiter: keine Rücksetzung
    check("A6 gleicher Reiter setzt die Abweichung nicht zurück", w._sicht_cad is False)

    # B  N118: Auslastung klein nicht auf 0 bzw. 1 runden
    from src.fenster.ergebnis import _klein_zahl
    check("B1 0,4 MPa bleibt 0,4", _klein_zahl(0.4) == "0,4", _klein_zahl(0.4))
    check("B2 Auslastung 0,9 % bleibt 0,9", _klein_zahl(0.9) == "0,9")
    check("B3 ab 10 ganzzahlig", _klein_zahl(14.13) == "14")

    # C  N124: Reibkraft-Rauschen
    from src.postprocessing.bericht import _reib_null
    check("C1 1,79e-17 N bei 100 N Normalkraft -> 0", _reib_null(1.79e-17, 100.0) == 0.0)
    check("C2 echte Reibkraft bleibt", _reib_null(5.0, 100.0) == 5.0)
    check("C3 1e-5 N bei 1e5 N Normalkraft -> 0 (relativ)", _reib_null(1e-5, 1e5) == 0.0)

    # D  N130/N132: Texte
    from src.fenster.hilfen import KONTAKT_WIRKUNG, NO_SEPARATION
    check("D1 Kontaktdialog: Ohne Abheben erklärt", "verbunden bleiben" in KONTAKT_WIRKUNG[NO_SEPARATION][0])
    src = open(os.path.join(ROOT, "src", "tutorial.py"), encoding="utf-8").read()
    check("D2 Einführung nennt „Messwerte (Excel)“", "„Messwerte (Excel)“" in src)
    check("D3 Einführung: Kontakt ausschalten", "ausschalten" in src and "Kontakt löschen" in src)
    w.close()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    sys.exit(main())
