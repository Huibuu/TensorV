# testart: gpu
r"""EW1: Einführung und Hilfe (Runde P, Doku 59 T01/T02).
Aufruf: venv\Scripts\python.exe tests\test_ew1.py [--offscreen]

Teil 1: Fehler A „Schwarzbild nach der Einführung“. Die 3D-Ansicht lässt sich nur in einem echten Fenster auslesen (offscreen
meldet VTK „Render window is not current“); deshalb öffnet dieser Test ein echtes, kleines Fenster (ca. 20 s, Position 20/20)
und liest die 3D-Ansicht vor und nach der ganzen Einführung. Mit --offscreen entfällt der Pixelvergleich, die übrigen
Prüfungen laufen. Außerdem: Menü Hilfe / Einstellungen, Texte der Schritte, Schildgröße (höchstens 40 Wörter)."""
import os
import shutil
import sys
import tempfile

if "--offscreen" in sys.argv:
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


import numpy as np                                                      # noqa: E402
from PySide6.QtCore import QSettings                                    # noqa: E402
from PySide6.QtTest import QTest                                        # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402
import shiboken6                                                        # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
import src.tutorial as T                                                # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ew1_")
_ini = QSettings(os.path.join(work, "einstellungen.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
ECHT = "--offscreen" not in sys.argv


def warte(ms=50):
    QTest.qWait(ms)
    app.processEvents()


def dreid(w):
    """3D-Bild des Hauptfensters (Zeilen × Spalten × RGB) oder None, wenn offscreen nicht auslesbar."""
    try:
        return w.plotter.screenshot(return_img=True)
    except Exception as e:                                              # noqa: BLE001
        print("3D-Bild nicht lesbar:", type(e).__name__, e, flush=True)
        return None


try:
    w = M.MainWindow()
    w.resize(1200, 800)
    if ECHT:
        w.move(20, 20)
    w.show()
    warte(300)

    # ------------------------------------------------------------------ Menü Hilfe / Einstellungen
    from src.ui import systemdialoge as SD                              # Systemprüfung/Fehlerbericht hängt main() an (hier nur das Menü)
    SD.installiere(w, pruefen=False, nachfragen=False)
    hilfe = [a.text() for a in w.hilfe_menu.actions() if a.text()]
    einst = [a.text() for a in w.settings_menu.actions() if a.text()]
    check("Menü Hilfe: Anleitung, Einführung, Begriffe, Systemprüfung, Fehlerbericht, Protokoll, Rechenkern einrichten (LZ3), Über",
          [t for t in hilfe] == ["Bedienungsanleitung (F1)", "Einführung anzeigen", "Begriffe …", "Systemprüfung …",
                                 "Fehlerbericht speichern …", "Protokoll öffnen", "Rechenkern einrichten …",
                                 "Über TensorV und Lizenzen …"], hilfe)
    check("Menü Einstellungen: nur Theme, Hintergrund, Einheiten, Tastenkürzel, Ansicht zurück/wiederholen, Farbskala; keine Schriftgröße (N51)",
          not any(x in t for t in einst for x in ("Einführung", "Begriffe", "Systemprüfung", "Fehlerbericht", "Protokoll", "Über"))
          and any("Theme" in t for t in einst) and any("Hintergrund" in t for t in einst) and any("Einheiten" in t for t in einst)
          and any("Tastenkürzel" in t for t in einst) and any("zurück" in t for t in einst) and any("wiederholen" in t for t in einst)
          and not any("Schriftgröße" in t for t in einst),
          einst)
    check("Hilfe-Knopf öffnet das Menü Hilfe", w.help_btn.menu() is w.hilfe_menu)
    h = w.on_hilfe()
    check("F1 / Bedienungsanleitung öffnet die Anleitung", h.dlg.isVisible())
    h.dlg.close()

    # ------------------------------------------------------------------ Kragbalken laden
    ziel = os.path.join(work, "bsp")
    shutil.copytree(T.BEISPIEL_ORDNER, ziel)
    w._restoring_autosave = True
    w.load_project_file(os.path.join(ziel, "Kragbalken.json"))
    w._restoring_autosave = False
    w.project_file = None
    w.setWindowModified(False)
    warte(500)
    w.set_reiter(2)
    warte(200)
    vorher = dreid(w)

    # ------------------------------------------------------------------ Fehler A: ganze Einführung durchlaufen
    f = T.starte(w, "erststart")
    n = len(f.schritte)
    fenster_gesehen = set()
    for i in range(n):
        warte(30)
        fenster_gesehen.add(type(f.fenster).__name__)
        if f.ergebnis is not None:
            break
        f.weiter()
    warte(800)
    check("Einführung: alle Schritte durchlaufen, Ende 'fertig' ohne Fehler", f.ergebnis == "fertig" and f.fehler is None,
          f"{n} Schritte, Ergebnis {f.ergebnis}, Fehler {f.fehler}, Fenster {sorted(fenster_gesehen)}")
    check("Einführung: eigene Fenster (Vergleich, STL, Geometrie) kamen vor", len(fenster_gesehen) >= 3, sorted(fenster_gesehen))
    check("Einführung endet mit sichtbarem Hauptfenster", w.isVisible() and w.plotter.isVisible() and not w.isMinimized())
    check("Einführung endet: Hauptfenster-Ansicht nicht zerstört", shiboken6.isValid(w.plotter) and w.plotter.ren_win is not None
          if hasattr(w.plotter, "ren_win") else shiboken6.isValid(w.plotter))
    nachher = dreid(w)
    if vorher is not None and nachher is not None:
        check("Einführung endet mit sichtbarem 3D-Bild (nicht schwarz, nicht leer)",
              float(np.mean(nachher)) > 1.0 and float(np.std(nachher)) > 5.0,
              f"Mittel {np.mean(nachher):.1f}, Streuung {np.std(nachher):.1f} (vor der Einführung {np.mean(vorher):.1f}/{np.std(vorher):.1f})")
        check("Einführung endet: 3D-Bild wie vorher (Mittel ±5 %)",
              abs(float(np.mean(nachher)) - float(np.mean(vorher))) <= 0.05 * max(1.0, float(np.mean(vorher))))
    else:
        print("INFO 3D-Pixelprüfung entfällt (offscreen)", flush=True)
    # das Programm ist ohne Neustart benutzbar: Reiter wechseln, Modus wechseln, erneut rendern
    w.set_reiter(5)
    warte(200)
    w.set_reiter(2)
    warte(200)
    nach2 = dreid(w)
    if nach2 is not None:
        check("Nach der Einführung: Reiterwechsel rendert weiter", float(np.std(nach2)) > 5.0, f"Streuung {np.std(nach2):.1f}")

    # ------------------------------------------------------------------ Punkt 7: ohne NVIDIA-Karte läuft die Einführung im Modus Exact
    from src import startpruefung as SP                                 # noqa: E402
    w._systempruefung = SP.Systempruefung(punkte=[SP.Pruefpunkt("gpu", "Grafikkarte (CUDA)", SP.FEHLER, "keine Karte")],
                                          schnellmodus=False, praezisionsmodus=True, gesperrt_schnell="keine Karte")
    check("Ohne NVIDIA: Erkennung über die Systemprüfung", T.rapid_gesperrt(w) is True)
    w.set_modus("praezise")
    f = T.starte(w, "erststart")
    ids = [x.kennung for x in f.schritte]
    check("Ohne NVIDIA: Hinweisschild direkt nach Willkommen, Schilder nur für Rapid entfallen",
          ids[:2] == ["willkommen", "ohne_rapid"] and not [k for k in ids if any(k == "reiter_" + n for n in T.NUR_RAPID)], ids[:3])
    check("Ohne NVIDIA: Hinweis nennt den Grund", "NVIDIA" in f.schritte[1].text and "Exact" in f.schritte[1].text)
    modi_ohne = set()
    for i in range(len(f.schritte)):
        warte(30)
        if f.ergebnis is not None:
            break
        modi_ohne.add(w.modus)
        f.weiter()
    warte(500)
    check("Ohne NVIDIA: ganze Einführung nie im Modus Rapid, Ende 'fertig'", f.ergebnis == "fertig" and modi_ohne == {"praezise"},
          f"{f.ergebnis} {f.fehler} {modi_ohne}")
    check("Ohne NVIDIA: Hauptfenster danach sichtbar", w.isVisible())
    w._systempruefung = None
    f = T.starte(w, "erststart")
    check("Mit NVIDIA: kein Hinweisschild, Schilder für Rapid vorhanden",
          "ohne_rapid" not in [x.kennung for x in f.schritte] and "reiter_netz_voxelize" in [x.kennung for x in f.schritte])
    f.abbrechen()
    # ------------------------------------------------------------------ Teil 2 Punkt 6: Mitmach-Führung (Nutzer führt Schritte selbst aus)
    from PySide6.QtCore import QPoint, QTimer                            # noqa: E402

    def warte_bis(bed, ms=6000):
        t = 0
        while t < ms and not bed():
            warte(100)
            t += 100
        return bed()

    def schritt_nr(f_, kennung):
        return [x.kennung for x in f_.schritte].index(kennung)

    w.set_modus("schnell")
    f = T.starte(w, "mitmachen_1")
    ids = [x.kennung for x in f.schritte]
    check("Mitmachen 1: Start, Werkstoff, Schwerkraft, Last ändern", ids == ["mitmachen_start", "mitmachen_werkstoff",
          "mitmachen_schwerkraft", "mitmachen_last_aendern", "mitmachen_kontakt"], ids)
    f.weiter()
    o = f.overlay
    check("Mitmachen: Aufgabe sichtbar, 'Weiter' gesperrt, 'Überspringen' da", f.aktueller.kennung == "mitmachen_werkstoff"
          and o.aufgabe.isVisible() is not False and not o.weiter_btn.isEnabled() and not o.ueberspringen_btn.isHidden())
    f.weiter()
    check("Mitmachen: 'Weiter' ohne erledigte Aufgabe bleibt wirkungslos", f.aktueller.kennung == "mitmachen_werkstoff")
    os.makedirs(os.path.join(ROOT, "screenshots", "ergebnisse"), exist_ok=True)
    f.bild(os.path.join(ROOT, "screenshots", "ergebnisse", "EW1_mitmachen_werkstoff.png"))
    inner = o.karte.geometry().center()
    fern = QPoint(5, w.height() - 40)
    check("Mitmachen: nur Karte und Ring fangen Klicks ab, der Rest geht ans Programm",
          o.mask().contains(inner) and not o.mask().contains(fern), f"Maske {o.mask().boundingRect()}")
    w.material = dict(w.material or {}, E=70000.0, nu=0.33, name="Aluminium (Test)")      # wie die Werkstoffauswahl
    check("Mitmachen: Werkstoff geändert → Aufgabe erkannt, 'Weiter' frei", warte_bis(lambda: f.erledigt) and o.weiter_btn.isEnabled())
    f.weiter()
    check("Mitmachen: nach Erledigung geht es weiter (Schwerkraft)", f.aktueller.kennung == "mitmachen_schwerkraft")
    w.gravity_btn.click()
    warte(100)
    check("Mitmachen: Schwerkraft angelegt → erkannt", warte_bis(lambda: f.erledigt))
    f.weiter()
    check("Mitmachen: 'Last im Modellbaum ändern' wartet auf eine Änderung", f.aktueller.kennung == "mitmachen_last_aendern" and not f.erledigt)
    f.ueberspringen()
    check("Mitmachen: Kontakt-Schritt (EW2) folgt und lässt sich überspringen", f.aktueller.kennung == "mitmachen_kontakt")
    f.ueberspringen()
    check("Mitmachen: 'Überspringen' geht immer, letzter Schritt Weiter = fertig", f.ergebnis in (None, "fertig"))
    if f.ergebnis is None:
        f.weiter()
    check("Mitmachen 1 endet 'fertig'", f.ergebnis == "fertig", f.ergebnis)

    f = T.starte(w, "mitmachen_2")
    warte(200)
    f.weiter() if f.erledigt else None
    f.ueberspringen() if f.aktueller.kennung != "mitmachen_netz" else None
    check("Mitmachen 2: Schritt 'Netz erzeugen' wartet auf den Klick", f.aktueller.kennung == "mitmachen_netz" and not f.erledigt)
    w.voxelize_btn.click()
    check("Mitmachen 2: Voxelnetz-Klick erkannt", warte_bis(lambda: f.erledigt, 20000))
    f.weiter()
    check("Mitmachen 2: Rechnen-Schritt wartet auf ein Ergebnis", f.aktueller.kennung == "mitmachen_rechnen" and not f.erledigt)
    w.solve_band_btn.click()
    check("Mitmachen 2: Rechnung fertig → erkannt", warte_bis(lambda: f.erledigt, 90000), f"Reiter {w._reiter + 1}")
    f.abbrechen()

    f = T.starte(w, "mitmachen_3")
    f.gehe_zu(schritt_nr(f, "mitmachen_ergebnisse"))
    check("Mitmachen 3: Ergebnisse-Schritt wartet auf den Reiter", not f.erledigt or w._reiter == 5)
    w.set_reiter(5)
    check("Mitmachen 3: Reiter Ergebnisse erkannt", warte_bis(lambda: f.erledigt))
    f.weiter()
    check("Mitmachen 3: Schritt Geometrie wartet", f.aktueller.kennung == "mitmachen_geometrie" and not f.erledigt)
    QTimer.singleShot(1200, lambda: QApplication.activeModalWidget() and QApplication.activeModalWidget().reject())
    w.geo_edit_btn.click()                                              # öffnet das (modale) Fenster, das Timer-Slot wieder schließt
    check("Mitmachen 3: Fenster geöffnet und wieder geschlossen → erkannt", warte_bis(lambda: f.erledigt, 8000))
    f.abbrechen()
    check("Mitmachen: Hauptfenster danach sichtbar, Menü bietet vier Mitmach-Einträge",
          w.isVisible() and [t for t, _ in T.TEILE if t.startswith("mitmachen")] == ["mitmachen", "mitmachen_1", "mitmachen_2", "mitmachen_3"])
finally:
    print("\nERGEBNIS:", "ALLE BESTANDEN" if ok else "FEHLER", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)
