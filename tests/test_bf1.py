# testart: cpu
"""BF1 (§ 5.2): Bedienfenster-Rahmen und Mess-Bedienfenster. Aufruf: venv\\Scripts\\python.exe tests\\test_bf1.py

A  Rahmen (src/ui/bedienfenster.py): schwebend und nicht modal, Auswahlzeile, „Erweitert ▸“, Enter = Anwenden, Esc = Abbrechen
   (schließt), OK = Anwenden + schließen, Lage wird gemerkt und folgt dem Hauptfenster
B  Mess-Bedienfenster am Platte-mit-Bohrung-Modell wie tests/test_messen.py: alle Messarten (Abstand Punkt–Punkt/Punkt–Fläche/
   Fläche–Fläche, Winkel Fläche–Fläche/Kante–Kante, Radius, Hüllquader, Punktwert) nur über die Knöpfe des Fensters; Messliste:
   einzeln löschen (mit dem Bildteil), alle löschen, kopieren; Zwischenmarken verschwinden; Fenster zu = Messen aus, Messungen
   bleiben; Messliste/Pfadliste stehen nicht mehr in der Seitenleiste; Pfadliste erscheint bei Pfaden
Kein Lösen, keine GPU.
"""
import os
import shutil
import sys
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QEvent, Qt                                   # noqa: E402
from PySide6.QtGui import QKeyEvent                                     # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox   # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as MAIN                                                 # noqa: E402
from src.ui.bedienfenster import Bedienfenster                          # noqa: E402
from build123d import Box, Compound, Cylinder, Pos, export_step        # noqa: E402

work = tempfile.mkdtemp(prefix="fem_bf1_")
msgs = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: msgs.append((_n, title, text))))


def taste(widget, key):
    for typ in (QEvent.KeyPress, QEvent.KeyRelease):
        app.sendEvent(widget, QKeyEvent(typ, key, Qt.NoModifier))
    app.processEvents()


try:
    platte = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
    step = os.path.join(work, "platte.step")
    export_step(Compound([platte]), step)
    w = MAIN.MainWindow()
    w.resize(1400, 850)
    w.show()
    app.processEvents()
    w.on_import_cad(step)
    app.processEvents()
    sh = w.cad_parts[0]["shape"]
    bb = sh.bounding_box()
    lo, hi = np.array([bb.min.X, bb.min.Y, bb.min.Z]), np.array([bb.max.X, bb.max.Y, bb.max.Z])
    mitte = 0.5 * (lo + hi)
    w.plotter.render_window.SetSize(1000, 700)
    w.plotter.render()
    app.processEvents()

    # ------------------------------------------------------------------------------------------ A: Rahmen
    ereignisse = []

    class Probe(Bedienfenster):
        def __init__(self, mw):
            super().__init__(mw, "probe", "Probe", ansicht=mw.plotter)
            self.n_anwenden = self.n_abbrechen = 0
            self.geschlossen.connect(lambda: ereignisse.append("zu"))

        def anwenden(self):
            self.n_anwenden += 1
            return None

        def abbrechen(self):
            self.n_abbrechen += 1

    pf = Probe(w)
    check("Rahmen: Tool-Fenster mit Hauptfenster als Eltern, nicht modal, zuerst unsichtbar",
          pf.parent() is w and not pf.isModal() and not pf.isVisible() and bool(pf.windowFlags() & Qt.Tool))
    pf.set_auswahl("Flächen: 2 gewählt", "ändern", lambda: ereignisse.append("aendern"))
    pf.zeigen()
    app.processEvents()
    check("Rahmen: Auswahlzeile und Knopf „ändern“ sichtbar, Knopf ruft seine Aktion",
          pf.isVisible() and pf.auswahl_text.text() == "Flächen: 2 gewählt" and pf.auswahl_knopf.isVisibleTo(pf))
    pf.auswahl_knopf.click()
    check("Rahmen: Knopf „ändern“ löst die Aktion aus", ereignisse[-1:] == ["aendern"])
    pf.set_auswahl("")
    check("Rahmen: leere Auswahlzeile ist ausgeblendet", not pf._auswahl_zeile.isVisibleTo(pf))
    check("Rahmen: „Erweitert“ erst auf Anforderung sichtbar, dann ein-/ausklappbar",
          not pf.erweitert_knopf.isVisibleTo(pf))
    pf.erweitert_zeigen(True)
    pf.erweitert_knopf.click()
    check("Rahmen: Erweitert aufgeklappt", pf.erweitert_widget.isVisibleTo(pf))
    pf.erweitert_knopf.click()
    check("Rahmen: Erweitert wieder zu", not pf.erweitert_widget.isVisibleTo(pf))
    taste(pf, Qt.Key_Return)
    check("Rahmen: Enter = Anwenden, Fenster bleibt offen", pf.n_anwenden == 1 and pf.isVisible())
    pf.anwenden_knopf.click()
    check("Rahmen: Knopf Anwenden wirkt wie Enter", pf.n_anwenden == 2 and pf.isVisible())
    pf.ok_knopf.click()
    check("Rahmen: OK = Anwenden + schließen", pf.n_anwenden == 3 and not pf.isVisible() and ereignisse[-1] == "zu")
    pf.zeigen()
    taste(pf, Qt.Key_Escape)
    check("Rahmen: Esc = Abbrechen und schließen, ohne Anwenden", pf.n_abbrechen == 1 and pf.n_anwenden == 3
          and not pf.isVisible())
    # Lage: oben rechts in der 3D-Ansicht; Ziehen merkt die Lage; folgt dem Hauptfenster
    pf.zeigen()
    app.processEvents()
    from PySide6.QtCore import QPoint
    o = w.plotter.mapToGlobal(QPoint(0, 0))
    check("Rahmen: erstes Öffnen oben rechts in der 3D-Ansicht",
          abs((o.x() + w.plotter.width()) - (pf.x() + pf.width()) - 12) <= 2 and abs(pf.y() - o.y() - 12) <= 2,
          f"{pf.geometry().getRect()} Ansicht {o.x()},{o.y()},{w.plotter.width()}")
    pf.verschieben(QPoint(pf.x() - 150, pf.y() + 80))
    pf.lage_merken()
    x1, y1 = pf.x(), pf.y()
    pf.hide()
    pf.zeigen()
    check("Rahmen: gemerkte Lage nach erneutem Öffnen", (pf.x(), pf.y()) == (x1, y1), f"{(pf.x(), pf.y())} / {(x1, y1)}")
    pf.verschieben(QPoint(-5000, -5000))
    gx = w.mapToGlobal(QPoint(0, 0))
    check("Rahmen: bleibt im Hauptfenster (Ziehen weit hinaus wird begrenzt)",
          pf.x() >= gx.x() - pf.width() + 1 and pf.y() >= gx.y(), str(pf.geometry().getRect()))
    pf.hide()

    # ------------------------------------------------------------------------------------------ B: Messen im Fenster
    mf = w.mess_fenster
    check("Mess-Fenster: beim Start zu; Knopf Messen im Band aus", not mf.isVisible() and not w.measure_btn.isChecked())
    check("Messliste und Pfadliste stehen in der Seitenleiste, nicht im Fenster (UI3, Anwenderwunsch)",
          w.measurements_list.window() is not mf and w.pfade_list.window() is not mf
          and all(w.main_dock.isAncestorOf(x) for x in (w.measurements_list, w.pfade_list, w.pfad_loeschen_btn,
                                                        w.clear_measurements_btn)))
    w.measure_btn.click()
    app.processEvents()
    check("Mess-Fenster: Knopf Messen im Band öffnet das Fenster; Auswahlzeile nennt die Art",
          mf.isVisible() and w.measure_btn.isChecked() and "anklicken" in mf.auswahl_text.text(), mf.auswahl_text.text())
    check("Mess-Fenster: Knopf Abstand ist an, Messart Punkt–Punkt (die erste), Art-Auswahl sichtbar",
          mf.knoepfe["abstand"].isChecked() and w.measure_mode == "punkt_punkt" and mf._art_zeile.isVisibleTo(mf)
          and mf.art_box.count() == 3)

    def rechtsklick(p):
        w.on_pick(np.asarray(p, dtype=float))
        app.processEvents()

    def art(box, schluessel):
        i = box.findData(schluessel)
        box.setCurrentIndex(i)
        box.activated.emit(i)
        app.processEvents()

    # Abstand Fläche–Fläche über Knopf + Art-Auswahl
    mf.knoepfe["abstand"].click()                                       # an -> aus
    check("Mess-Fenster: Knopf Abstand nochmal drücken schaltet Messen aus", not w.measure_btn.isChecked()
          and not mf.knoepfe["abstand"].isChecked())
    mf.knoepfe["abstand"].click()
    art(mf.art_box, "flaeche_flaeche")
    check("Mess-Fenster: Art Fläche–Fläche gewählt", w.measure_mode == "flaeche_flaeche" and w.measure_btn.isChecked())
    n0 = len(getattr(w, "measurement_actors", []))
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    check("Messen im Fenster: erste Wahl – eine Zwischenmarke, Hinweis „2 von 2“, noch kein Ergebnis",
          len(w._measure_sel) == 1 and not w.measure_results and len(w._mess_vorlaeufig) == 1
          and "2 von 2" in mf.auswahl_text.text(), mf.auswahl_text.text())
    mf.auswahl_knopf.click()
    check("Messen im Fenster: Knopf „neu“ verwirft die angefangene Auswahl samt Zwischenmarke",
          not w._measure_sel and not w._mess_vorlaeufig and len(w.measurement_actors) == n0
          and "1 von 2" in mf.auswahl_text.text())
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 20, lo[1] + 15, lo[2]])
    r = w.measure_results[-1] if w.measure_results else None
    check("Messen im Fenster: Fläche–Fläche Oberseite–Unterseite 10 mm, Zeile in der Messliste im Fenster, Zwischenmarke weg",
          r is not None and abs(r.wert - 10.0) < 1e-9 and mf.messliste.count() == 1 and not w._mess_vorlaeufig
          and "10,000 mm" in mf.messliste.item(0).text() and len(w.measurement_actors) >= n0 + 3)
    art(mf.art_box, "punkt_punkt")
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 80, lo[1] + 45, hi[2] - 1e-3])
    soll = float(np.linalg.norm([60.0, 30.0]))
    check("Messen im Fenster: Punkt–Punkt √(60² + 30²)", abs(w.measure_results[-1].wert - soll) < 1e-6,
          w.measure_results[-1].text())
    art(mf.art_box, "punkt_flaeche")
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 50, lo[1] + 15, lo[2]])
    check("Messen im Fenster: Punkt–Fläche 10 mm", abs(w.measure_results[-1].wert - 10.0) < 1e-9)
    mf.knoepfe["winkel"].click()
    check("Mess-Fenster: Knopf Winkel – Art-Auswahl mit Fläche–Fläche und Kante–Kante", w.measure_mode == "winkel_flaechen"
          and mf.art_box.count() == 2 and mf.knoepfe["winkel"].isChecked() and not mf.knoepfe["abstand"].isChecked())
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([hi[0], lo[1] + 30, mitte[2]])
    check("Messen im Fenster: Winkel Fläche–Fläche 90°", abs(w.measure_results[-1].wert - 90.0) < 1e-9)
    art(mf.art_box, "winkel_kanten")
    rechtsklick([hi[0], lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 20, hi[1], hi[2]])
    check("Messen im Fenster: Winkel Kante–Kante 90°", abs(w.measure_results[-1].wert - 90.0) < 1e-9)
    mf.knoepfe["radius"].click()
    check("Mess-Fenster: Knopf Radius – keine Art-Auswahl", w.measure_mode == "radius" and not mf._art_zeile.isVisibleTo(mf))
    cx = mitte[0] + 30.0
    rechtsklick([cx + 6.0, mitte[1], mitte[2]])
    r = w.measure_results[-1]
    check("Messen im Fenster: Radius der Bohrung R 6, Ø 12", abs(r.daten["radius"] - 6.0) < 1e-9 and "Durchmesser 12,000" in r.text())
    check("Messliste im Fenster: 6 Zeilen = 6 Ergebnisse, je Zeile ein Eintrag mit Bildteil",
          mf.messliste.count() == 6 == len(w.measure_results) == len(w._mess_eintraege)
          and all(e["anzeige"] is not None for e in w._mess_eintraege))
    # Löschen einer einzelnen Messung entfernt auch ihr Bild
    anz0 = len(w._mess_anzeigen)
    akt0 = len(w.measurement_actors)
    erste = w._mess_eintraege[0]["anzeige"]
    n_akt_erste = len(erste.aktoren)
    mf.messliste.setCurrentRow(0)
    mf.messliste.item(0).setSelected(True)
    mf.loeschen_knopf.click()
    app.processEvents()
    check("Löschen: genau eine Messung weg (Liste, Ergebnis, Maßlinie und Beschriftung im Bild)",
          mf.messliste.count() == 5 and len(w.measure_results) == 5 and len(w._mess_anzeigen) == anz0 - 1
          and len(w.measurement_actors) == akt0 - n_akt_erste and "Fläche–Fläche 10,000" not in
          " ".join(mf.messliste.item(i).text() for i in range(5)))
    # Kopieren
    QApplication.clipboard().clear()
    mf.messliste.selectAll()
    mf.kopieren_knopf.click()
    zb = QApplication.clipboard().text()
    check("Kopieren: gewählte Zeilen in der Zwischenablage", zb.count("\n") == 4 and "Radius" in zb, zb[:80])
    # Hüllquader
    mf.knoepfe["huell"].click()
    app.processEvents()
    bi = w.bbox_info
    check("Hüllquader über Knopf: 100 × 60 × 10 mm, Knopf gedrückt, Messen bleibt an",
          bi is not None and np.allclose(bi["groesse"], [100, 60, 10], atol=1e-9) and mf.knoepfe["huell"].isChecked()
          and w.bbox_btn.isChecked() and len(w.actors.get("bbox", [])) == 2)
    check("Hüllquader-Art unter „Erweitert“: Bauteil ausgerichtet",
          mf.erweitert_knopf.isVisibleTo(mf) and mf.huell_box.findData("bauteil") >= 0)
    art(mf.huell_box, "bauteil")
    check("Hüllquader-Art im Fenster gewählt: Länge 100, Breite 60, Höhe 10",
          w.bbox_mode == "bauteil" and np.allclose(w.bbox_info["groesse"], [100, 60, 10], atol=1e-9))
    mf.knoepfe["huell"].click()
    check("Hüllquader aus über Knopf", not w.bbox_btn.isChecked() and not w.actors.get("bbox"))
    # Punktwert
    mf.knoepfe["punkt"].click()
    check("Punktwert über Knopf: Punkt-Inspektor an, Messen aus (Fenster bleibt offen)",
          w.point_inspector_btn.isChecked() and not w.measure_btn.isChecked() and mf.isVisible()
          and mf.knoepfe["punkt"].isChecked() and not mf.knoepfe["radius"].isChecked())
    mf.knoepfe["punkt"].click()
    check("Punktwert aus", not w.point_inspector_btn.isChecked())
    # Alle löschen
    mf.knoepfe["abstand"].click()
    mf.alle_loeschen_knopf.click()
    check("Alle löschen: Liste, Ergebnisse, Maßlinien weg", mf.messliste.count() == 0 and not w.measure_results
          and not w.measurement_actors and not w._mess_eintraege)
    # Fenster zu = Messen aus; Messungen bleiben
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 80, lo[1] + 45, hi[2] - 1e-3])
    n_m = mf.messliste.count()
    n_a = len(w.measurement_actors)
    taste(mf, Qt.Key_Escape)
    check("Fenster zu (Esc): Messen aus, Messungen bleiben in Liste und Bild",
          not mf.isVisible() and not w.measure_btn.isChecked() and mf.messliste.count() == n_m >= 1
          and len(w.measurement_actors) == n_a > 0)
    w.measure_btn.click()
    check("Knopf Messen im Band öffnet das Fenster wieder, Liste unverändert", mf.isVisible() and mf.messliste.count() == n_m)
    w.measure_btn.click()
    check("Knopf Messen im Band nochmal: Fenster zu", not mf.isVisible() and not w.measure_btn.isChecked())
    w.clear_measurements()

    # Punktwert-Zeile (Auswertung) wird einzeln löschbar
    w._mess_eintrag_neu("P(1.0, 2.0, 3.0): 4.20", aktoren=[])
    check("Punktwert-Eintrag steht in der Messliste im Fenster und lässt sich löschen",
          mf.messliste.count() == 1 and (w.mess_eintrag_loeschen([0]) or True) and mf.messliste.count() == 0)

    # Pfade
    check("Pfadliste zuerst ausgeblendet (keine Pfade, Pfadmessung aus)", not mf.pfade_box.isVisibleTo(mf))
    w.path_btn.setChecked(True)
    app.processEvents()
    check("Pfadmessung an: Mess-Fenster bleibt zu, Pfadliste in der Seitenleiste sichtbar (UI3)",
          not mf.isVisible() and mf.pfade_box.isVisibleTo(w.eval_tab))
    w.path_btn.setChecked(False)
    w.pfad_speichern([0, 0, 0], [10, 0, 0], "gerade")
    app.processEvents()
    check("Pfad gespeichert: Zeile in der Pfadliste der Seitenleiste, Löschknopf frei",
          mf.pfade_list.count() == 1 and mf.pfad_loeschen_btn.isEnabled() and mf.pfade_box.isVisibleTo(w.eval_tab))
    w.pfad_loeschen(0)
    app.processEvents()
    check("Pfad gelöscht: Liste leer, Pfadliste wieder ausgeblendet", mf.pfade_list.count() == 0
          and not mf.pfade_box.isVisibleTo(mf))
    mf.schliessen()
    check("Keine Fehlermeldungsfenster in den Tests", not msgs, str(msgs[:3]))
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER", flush=True)
from tests.prozessende import beenden                                   # noqa: E402
beenden(0 if ok else 1)
