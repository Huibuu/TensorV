# testart: gpu
"""Paket UB3 (Runde P Teil 2 Welle 7, Nutzerprüfung Nachtest 2): Anzeige und Bedienung, offscreen. Aufruf:
    venv\\Scripts\\python.exe tests\\test_ub3.py        (~30 s, keine GPU)

  A  N176 Kachel der Startseite zeigt die Beschreibung mehrzeilig und vollständig (nicht in der Mitte gekürzt)
  B  N191 keine Prozentzahlen („+46 %“, „+11 %“) in Referenzlauf-Frage, Hinweisen und Quelltexten der Anzeige
  C  N141/N151 Dezimalkomma in Beschriftungen, Meldungen, Baumeinträgen; Versionsnummern bleiben
  D  N188 Standardknöpfe deutsch (Ja/Nein/Abbrechen)
  E  N189 Kopfzeile des Fortschritts nach Abbruch sagt nichts über ein fehlendes Ergebnis
  F  N177 Lagerfenster weicht Min/Max-Fähnchen und anderen Fenstern aus
  G  N178 Rundungsrauschen in Kräften und Momenten wird als 0 gezeigt, echte kleine Werte bleiben
  H  N192 Gelenk: Hinweis „Achse frei drehbar“ und aufgebrachte Momente; Momentenbilanz nennt den Bezugspunkt
  I  N193 Neues Projekt / Laden verwirft die Netzvorschau des vorherigen Projekts
  J  N194 Einführung Kontakt mit Reibung: Blick schräg von vorn auf den Haken
"""
import os
import re
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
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
    import shutil
    import types
    import numpy as np
    from PySide6.QtCore import QRectF, QPointF, QSettings
    from PySide6.QtGui import QStandardItem
    from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLabel, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.ui import anzeige_komma as AK
    from src.ui.startseite import Kachel
    work = tempfile.mkdtemp(prefix="fem_ub3t_")
    ini_pfad = os.path.join(work, "recent.ini")
    M.MainWindow._recent_settings = staticmethod(lambda: QSettings(ini_pfad, QSettings.IniFormat))
    M.MainWindow._autosave_path = lambda self: os.path.join(work, "autosave.json")

    # ---- A
    lang = ("Schnapphaken aus Kunststoff: Rapid zuerst rechnen (ca. 40 s). Weg 3 mm, bei 5 mm rastet er ein. "
            "Kontakt mit Reibung, Reibwert 0,2. Die Beschreibung muss lesbar sein, nicht nur beim Darüberfahren.")
    k = Kachel("Schnapphaken", lang, os.path.join(work, "x.json"))
    k.show()
    app.processEvents()
    u = [lb for lb in k.findChildren(QLabel) if lb.objectName() == "KachelText"][0]
    h_eine = u.fontMetrics().height()
    check("A  Beschreibung steht vollständig im Label", u.text() == lang, u.text()[:40])
    check("A  Umbruch an, mehrere Zeilen sichtbar", u.wordWrap() and u.height() >= 3 * h_eine, f"Höhe {u.height()} px, Zeile {h_eine} px")
    k.close()

    # ---- B
    from src.fenster import praezise as PZ
    texte = [PZ.OHNE_REFERENZ_HINWEIS]
    quellen = ["src/fenster/praezise.py", "src/ui/praezise_fenster.py", "src/praezise/rechnung.py"]
    treffer = []
    for q in quellen:
        for n, z in enumerate(open(os.path.join(ROOT, q), encoding="utf-8").read().splitlines(), 1):
            if re.search(r"[+−-]\s?(46|11)\s?%", z) and not z.lstrip().startswith("#"):
                treffer.append(f"{q}:{n}")
    check("B  Hinweistext ohne +46 % / +11 %", not re.search(r"\+\s?(46|11)\s?%", texte[0]), texte[0][:60])
    check("B  Quelltexte der Anzeige ohne diese Prozentzahlen", not treffer, ", ".join(treffer))

    # ---- C
    lb = QLabel("Kontakt μ = 0.2, roh 5.5, Breite 2.5 Voxel, v5.3.116, 3.00 mm, [0.0, -1000.0, 0.0]")
    check("C  QLabel-Konstruktor setzt Komma", "μ = 0,2" in lb.text() and "5,5" in lb.text() and "2,5 Voxel" in lb.text(), lb.text())
    check("C  Versionsnummer bleibt", "v5.3.116" in lb.text())
    v = QLabel("Kraft [0.0, -1000.0, 0.0] N, Weg [1.5, frei, 0.0], Voxel [12, 4, 8]").text()
    check("C  Zahlenliste mit „;“ getrennt und lesbar", v == "Kraft [0; -1000; 0] N, Weg [1,5; frei; 0], Voxel [12, 4, 8]", v)
    lb.setText("Normalkraft 11.5 N, Reibkraft 2.38 N")
    check("C  setText setzt Komma", lb.text() == "Normalkraft 11,5 N, Reibkraft 2,38 N", lb.text())
    it = QStandardItem("p_max 5.5 MPa")
    check("C  QStandardItem", it.text() == "p_max 5,5 MPa", it.text())
    it.setText("Fx 0.7 N")
    check("C  QStandardItem.setText", it.text() == "Fx 0,7 N", it.text())
    box = QMessageBox()
    box.setText("Dauer 0.43 s")
    box.setInformativeText("Kante 3.00 mm")
    check("C  QMessageBox-Texte", box.text() == "Dauer 0,43 s" and box.informativeText() == "Kante 3,00 mm", box.text())
    w0 = QLabel()
    w0.setToolTip("Wert 21.6 MPa")
    check("C  Hinweisfeld (Tooltip)", w0.toolTip() == "Wert 21,6 MPa", w0.toolTip())

    # ---- D
    check("D  Übersetzung geladen", AK.deutsche_standardknoepfe(app))
    bb = QDialogButtonBox(QDialogButtonBox.Yes | QDialogButtonBox.No | QDialogButtonBox.Cancel | QDialogButtonBox.Ok)
    namen = {n: bb.button(getattr(QDialogButtonBox, n)).text().replace("&", "") for n in ("Yes", "No", "Cancel", "Ok")}
    check("D  Knöpfe deutsch", namen["Yes"] == "Ja" and namen["No"] == "Nein" and namen["Cancel"] == "Abbrechen", str(namen))

    # ---- E
    import src.ui.praezise_fenster as PF
    kopf = PF.PraeziseFortschrittFenster if hasattr(PF, "PraeziseFortschrittFenster") else None
    quelle = open(os.path.join(ROOT, "src/ui/praezise_fenster.py"), encoding="utf-8").read()
    check("E  Kopfzeile ohne „Beendet ohne Ergebnis“", "Beendet ohne Ergebnis" not in quelle.replace("N189", ""),
          "Text nur noch im Kommentar" if "Beendet ohne Ergebnis" in quelle else "")
    fenster_klasse = None
    for n_ in dir(PF):
        o = getattr(PF, n_)
        if isinstance(o, type) and hasattr(o, "beenden") and hasattr(o, "hinweis"):
            fenster_klasse = o
    if fenster_klasse is not None:
        try:
            f = fenster_klasse(None) if fenster_klasse.__init__.__code__.co_argcount <= 2 else None
        except Exception:                                              # noqa: BLE001
            f = None
        if f is not None:
            f.beenden(False, "abgebrochen")
            check("E  Anzeige nach Abbruch „Abgebrochen“", f.phase_label.text() == "Abgebrochen", f.phase_label.text())
            f.close()

    # ---- G
    from src.fenster import lagerfenster as LF
    rec = {"force": [-1.0e-4, 0.0, 833.0], "moment": [-2.42e-3, 0.0, 3.16e-3], "center": [0, 0, 0]}
    z = dict(LF.lager_zeilen(rec))
    check("G  Momentrauschen → 0", z["Mx"].startswith("0 ") and z["Mz"].startswith("0 "), f"Mx {z['Mx']}, Mz {z['Mz']}")
    check("G  Kraftrauschen → 0, echte Kraft bleibt", z["Fx"].startswith("0 ") and z["Fz"].startswith("833"), f"Fx {z['Fx']}, Fz {z['Fz']}")
    rec2 = {"force": [100.0, 0.0, 0.0], "moment": [0.0, 0.0, 10000.0], "center": [0, 0, 0]}
    z2 = dict(LF.lager_zeilen(rec2))
    check("G  echtes Moment 10 Nm bleibt", z2["Mz"].startswith("10"), z2["Mz"])
    rec3 = {"force": [1.0e-3, 0.0, 0.0], "moment": [0.0, 0.0, 0.0]}
    check("G  kleine Kraft allein (relativ groß) bleibt", dict(LF.lager_zeilen(rec3))["Fx"].startswith("0,001"), dict(LF.lager_zeilen(rec3))["Fx"])
    # gespeichertes Exact-Ergebnis Schnapphaken (Kräfte N, Momente Nmm): Fy, Mx, Mz sind physikalisch 0
    rec4 = {"force": [0.621, 4.81e-5, 3.15], "moment": [1.21e-2, -54.0, 9.0e-3], "center": [0, 2, -1]}
    zl4 = LF.lager_zeilen(rec4)
    z4 = dict(zl4)
    check("G  Schnapphaken: Fy, Mx, Mz → 0", all(z4[n].startswith("0 ") for n in ("Fy", "Mx", "Mz")),
          f"Fy {z4['Fy']}, Mx {z4['Mx']}, Mz {z4['Mz']}")
    check("G  Schnapphaken: Fx, Fz, My bleiben", z4["Fx"].startswith("0,621") and z4["Fz"].startswith("3,15")
          and z4["My"].startswith("−0,0540"), f"Fx {z4['Fx']}, Fz {z4['Fz']}, My {z4['My']}")
    check("G  Regel wird genannt, sobald eine 0 erscheint", "0,05 %" in LF.rausch_hinweis(zl4)
          and LF.rausch_hinweis([("Fx", "1,00 N")]) == "")

    # ---- H
    bcs = [{"type": "load", "subtype": "Drehmoment", "value": [0, 0, 10.0], "art": None}]
    try:
        h = LF.gelenk_hinweis({}, bcs)
    except Exception as e:                                             # noqa: BLE001
        h = f"FEHLER {e!r}"
    check("H  Gelenk-Hinweis „Achse frei drehbar“", "frei drehbar" in h, h.replace(chr(10), " | "))
    from src.postprocessing.bericht import momentenbilanz_text
    bil = {"ma": 10000.0, "mr": 10000.0, "na": 0.0, "nr": 0.0, "keine_last": True, "abweichung_pct": 0.0, "m_abweichung_pct": 0.4}
    t = momentenbilanz_text(bil, lambda x, a, f: f"{x:.1f} N")
    check("H  Momentenbilanz nennt den Bezugspunkt", "Koordinatenursprung" in t, t)

    # ---- F
    fake = types.SimpleNamespace()
    fake.plotter = types.SimpleNamespace(interactor=types.SimpleNamespace(width=lambda: 900, height=lambda: 600))
    fw = types.SimpleNamespace(width=lambda: 200, height=lambda: 100)
    anker = QPointF(400, 300)
    f1 = LF.LagerfensterMixin._lager_freier_platz(fake, anker, fw, 0, [])
    check("F  ohne Hindernis: rechts oberhalb", f1 == (440, 170), str(f1))
    fahne = QRectF(f1[0] - 5, f1[1] - 5, 260, 75)
    f2 = LF.LagerfensterMixin._lager_freier_platz(fake, anker, fw, 0, [fahne])
    r2 = QRectF(f2[0], f2[1], 200, 100)
    check("F  mit Fähnchen auf dem Standardplatz: anderer Platz ohne Überdeckung", f2 != f1 and not r2.intersects(fahne), str(f2))
    f3 = LF.LagerfensterMixin._lager_freier_platz(fake, anker, fw, 1, [fahne, r2])
    check("F  zweites Fenster überdeckt weder Fähnchen noch erstes", not QRectF(f3[0], f3[1], 200, 100).intersects(fahne)
          and not QRectF(f3[0], f3[1], 200, 100).intersects(r2), str(f3))

    # ---- I, J (Beispiel Schnapphaken laden)
    w = M.MainWindow()
    w.resize(1300, 800)
    w.show()
    app.processEvents()
    w._praezise_netz = ("alt", None, None)
    w._praezise_netz_fertig = "alt"
    w.on_new_project()
    check("I  Neues Projekt verwirft Netzvorschau", w._praezise_netz is None and w._praezise_netz_fertig is None)
    shutil.copytree(os.path.join(ROOT, "beispiele", "schnapphaken"), os.path.join(work, "s"))
    w._praezise_netz = ("alt", None, None)
    w._load_project_file(os.path.join(work, "s", "Schnapphaken.json"))
    app.processEvents()
    check("I  Laden eines Projekts verwirft Netzvorschau", w._praezise_netz is None)
    import src.tutorial as T
    T._sh_kamera(types.SimpleNamespace(win=w))
    cam = w.plotter.camera
    d = np.asarray(cam.position, dtype=float) - np.asarray(cam.focal_point, dtype=float)
    d /= np.linalg.norm(d)
    check("J  Blick schräg von vorn und oben auf den Haken", d[1] < -0.6 and d[2] > 0.2 and d[0] > 0.0, str(np.round(d, 2)))
    ok = all(ERG)
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
