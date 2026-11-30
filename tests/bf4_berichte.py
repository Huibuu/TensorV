# -*- coding: utf-8 -*-
"""BF4: Berichte der vier Beispielfaelle erzeugen und Bestand messen (Seiten, Woerter, Abschnittsueberschriften).

Aufruf: venv\\Scripts\\python.exe tests\\bf4_berichte.py <kragbalken|schnapphaken|kuehlkoerper|materialstudie> <ausgabeordner>
       [--exact | --gespeichert]
Rechnung wie im Programm (Hauptfenster offscreen); --gespeichert nimmt das mitgelieferte Exact-Ergebnis (keine Rechnung).
Erzeugt den Standardbericht (Knopf „Bericht (PDF)“), die Seitenbilder und misst Seiten und Wörter. Kein Test.
"""
import os
import re
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:  # noqa: BLE001
    pass

PROJEKT = {"kragbalken": ("kragbalken", "Kragbalken.json"), "schnapphaken": ("schnapphaken", "Schnapphaken.json"),
           "kuehlkoerper": ("kuehlkoerper", "Kuehlkoerper.json")}


def warten(app, w):
    t0 = time.perf_counter()
    while getattr(w, "_praezise_laeuft", False) or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
        if time.perf_counter() - t0 > 3600:
            break
    for _ in range(30):
        app.processEvents()


def main():
    fall, ziel = sys.argv[1], os.path.abspath(sys.argv[2])
    exact = "--exact" in sys.argv
    os.makedirs(ziel, exist_ok=True)
    from tests.test_kr4 import _fenster
    from src.postprocessing import bericht as B
    app, M, meld = _fenster()
    t0 = time.perf_counter()
    if fall == "materialstudie":
        from tests import test_ms2 as T
        app = T.start()
        w, _neu = T._fenster_mit_studie(app)
        w.show()
        w.resize(1500, 900)
        T.pump(app, 20)
        w.on_solve()
        T.pump(app, 30)
        w.tabs.setCurrentIndex(1)
        T.pump(app, 20)
    else:
        ordner, datei = PROJEKT[fall]
        tmp = tempfile.mkdtemp(prefix="bf4_")
        shutil.copytree(os.path.join(ROOT, "beispiele", ordner), os.path.join(tmp, ordner))
        w = M.MainWindow()
        w._show_error_dialog = lambda t, k, d="": meld.append(("critical", t, k))
        w._restoring_autosave = True
        w.load_project_file(os.path.join(tmp, ordner, datei))
        w._restoring_autosave = False
        w.show()
        w.resize(1500, 900)
        app.processEvents()
        if "--gespeichert" in sys.argv:
            w.set_modus("praezise")
        elif exact:
            w.on_solve_praezise()
            warten(app, w)
        else:
            w.on_solve()
            warten(app, w)
        w.tabs.setCurrentIndex(1)
        app.processEvents()
    print(f"Rechnung {fall}: {time.perf_counter() - t0:.1f} s", flush=True)
    pdf = os.path.join(ziel, f"{fall}.pdf")
    t1 = time.perf_counter()
    r = B.erstelle(w, pdf)
    print(f"Bericht: {r['seiten']} Seiten, {r['groesse_b'] / 1e6:.1f} MB, {time.perf_counter() - t1:.1f} s", flush=True)
    # Text je Seite (QtPdf wie test_bericht) fuer Wortzahl und Abschnittstabelle
    try:
        from PySide6.QtPdf import QPdfDocument
        d = QPdfDocument()
        d.load(pdf)
        woerter, zeilen = 0, []
        for i in range(d.pageCount()):
            sel = d.getAllText(i)
            t = sel.text()
            n = len(t.split())
            woerter += n
            kopf = [z.strip() for z in t.splitlines() if re.match(r"^\d+(\.\d+)*\s+\S", z.strip())]
            zeilen.append((i + 1, n, kopf))
        print(f"WORTE gesamt: {woerter}", flush=True)
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QImage, QPainter
        for i in range(d.pageCount()):                       # Seitenbilder zum Ansehen
            im = d.render(i, QSize(827, 1169))
            weiss = QImage(im.size(), QImage.Format_RGB32)
            weiss.fill(0xFFFFFFFF)
            p = QPainter(weiss)
            p.drawImage(0, 0, im)
            p.end()
            weiss.save(os.path.join(ziel, f"{fall}_s{i + 1:02d}.png"))
        with open(os.path.join(ziel, f"{fall}_seiten.txt"), "w", encoding="utf-8") as f:
            f.write(f"{fall}: {d.pageCount()} Seiten, {woerter} Woerter\n")
            for s, n, kopf in zeilen:
                f.write(f"Seite {s}: {n} Woerter | " + " | ".join(kopf) + "\n")
            f.write("\n")
            for i in range(d.pageCount()):
                f.write(f"===== Seite {i + 1} =====\n{d.getAllText(i).text()}\n")
    except Exception as e:  # noqa: BLE001
        print("Textauswertung nicht moeglich:", e, flush=True)
    print("Meldungen:", [m[2][:80] for m in meld][:5], flush=True)
    os._exit(0)


main()
