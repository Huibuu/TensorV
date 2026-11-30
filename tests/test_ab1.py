# testart: gpu
"""AB1 (Runde P Teil 2, Welle 5b): Abspielfenster und Skala (N127, N114, N115, Einzelspitze). Aufruf:
    venv\\Scripts\\python.exe tests\\test_ab1.py            (Exact ~1 min, ohne GPU-Rechnung)
    venv\\Scripts\\python.exe tests\\test_ab1.py --rapid    (zusätzlich Rapid: rechnet das Projekt auf der GPU, ~3 min)

Referenzprojekt <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken (auf Kopie); fehlt es, wird mit Hinweis
übersprungen.
  1. N127 Pfeilknöpfe „ein Bild vor/zurück“: genau eine Stellung – im Stand, nach einem Regler-Sprung, im Abspielen und in der
     Pause (die Knöpfe bleiben beim Abspielen bedienbar), an den Enden gesperrt
  2. N114 manuelle Skala bleibt bei Start, Pause/Weiter, Stopp + Neustart, Ende + Start und in der Endlosschleife
  3. N115 zuletzt eingegebene Grenzen je Größe: nach Aus/Ein, Größenwechsel und nach Speichern + Neuladen wieder da
  4. Einzelspitze: Standardskala bis zum 99,5-%-Wert, Spitze in der Meldung/Legende; Skala ohne Spitze unverändert
"""
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                          # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox                             # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src import units as UN                                                                  # noqa: E402
from src.postprocessing import festigkeit_felder as FF                                       # noqa: E402

REFERENZ = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
MIT_RAPID = "--rapid" in sys.argv
VM = "Spannung Von-Mises (MPa)"


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def starte(modus):
    work = tempfile.mkdtemp(prefix="fem_ab1_")
    ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: ini)
    meld = []
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    ziel = os.path.join(work, "P18")
    shutil.copytree(REFERENZ, ziel)
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    datei = os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0])
    w.load_project_file(datei)
    for _ in range(30):
        pump(2)
        time.sleep(0.05)
    w.set_modus(modus)
    if modus == "schnell":
        t0 = time.perf_counter()
        w.on_solve()
        pump(30)
        print(f"  Rapid gerechnet in {time.perf_counter() - t0:.0f} s", flush=True)
        w.set_reiter(5)
    pump(20)
    w.tabs.setCurrentIndex(1)
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(10)
    return w, meld, datei


def warte_ende(w, grenze=120):
    t0 = time.perf_counter()
    while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t0 < grenze:
        pump(10)
        time.sleep(0.02)
    pump(20)


def bereich(w):
    return tuple(float(x) for x in w.actors["results"][0].mapper.scalar_range)


def gleich(a, b):
    return all(abs(x - y) <= 1e-6 * max(abs(y), 1.0) for x, y in zip(a, b))


def spitze_pruefen(w, titel):
    """Einzelspitze (am echten Ergebnis: ein Punkt mit sehr großem Wert): Standardskala bis zum 99,5-%-Wert, Spitze gemeldet."""
    if not w.actors.get("results"):
        check(f"{titel}: Einzelspitze: Ergebnisfläche vorhanden", False)
        return
    w.use_custom_clim.setChecked(False)                          # Standardskala (nicht die manuelle aus Teil 2)
    pump(10)
    ds = w.actors["results"][0].mapper.dataset
    dn = UN.feld_anzeigename(VM)
    if dn in ds.point_data:
        w.update_clim_only()
        r0 = bereich(w)
        alt = float(ds.point_data[dn][0])
        ds.point_data[dn][0] = 1000.0 * max(r0[1], 1.0)
        w.update_clim_only()
        pump(5)
        r1 = bereich(w)
        check(f"{titel}: Einzelspitze: Skala reicht nicht bis zur Spitze ({r1[1]:.4g} gegen Spitze {1000.0 * max(r0[1], 1.0):.4g})",
              r1[1] < 0.2 * 1000.0 * max(r0[1], 1.0) and r1[1] >= 0.5 * r0[1] and getattr(w, "_skala_spitze", None) is not None,
              f"vorher {r0}, nachher {r1}")
        ds.point_data[dn][0] = alt
        w.update_clim_only()
        check(f"{titel}: ohne Spitze wieder Minimum … Maximum", gleich(bereich(w), r0) and w._skala_spitze is None,
              f"{bereich(w)} gegen {r0}")


def teil(w, titel, datei):
    print(f"== {titel}", flush=True)
    voll = w._wg_voll()
    folge = w._st_folge0(voll)
    sl = w.stellung_slider
    n = len(folge)
    check(f"{titel}: Stellungen vorhanden", n > 10, f"{n} Bilder")

    # ---- 1. N127 Pfeile
    sl.setValue(n // 2)
    pump(15)
    for i, (knopf, d) in enumerate(((w.schritt_vor_btn, 1), (w.schritt_vor_btn, 1), (w.schritt_zurueck_btn, -1),
                                    (w.schritt_zurueck_btn, -1), (w.schritt_zurueck_btn, -1))):
        v0 = sl.value()
        knopf.click()
        pump(15)
        check(f"{titel}: N127 Pfeil {'vor' if d > 0 else 'zurück'} {i + 1}: genau ein Bild ({v0} → {sl.value()})",
              sl.value() == v0 + d and not w.schritt_abspiel_btn.isChecked(), f"Regler {sl.value()}")
    # nach einem Pfeil muss die Stellung auch wirklich im Bild stehen (Kopie der Fläche im Mapper)
    check(f"{titel}: N127 Stellung steht im Bild", w._st_aktiv() is not None)
    sl.setValue(n - 1)
    pump(15)
    check(f"{titel}: N127 am Ende ist „vor“ gesperrt", not w.schritt_vor_btn.isEnabled() and w.schritt_zurueck_btn.isEnabled())
    w.schritt_zurueck_btn.click()
    pump(15)
    check(f"{titel}: N127 vom letzten Bild ein Bild zurück", sl.value() == n - 2, f"Regler {sl.value()}")
    sl.setValue(0)
    pump(15)
    check(f"{titel}: N127 am Anfang ist „zurück“ gesperrt", not w.schritt_zurueck_btn.isEnabled() and w.schritt_vor_btn.isEnabled())
    # im Abspielen und in der Pause
    sl.setValue(3)
    pump(10)
    w.schritt_abspiel_btn.click()
    for _ in range(10):
        pump(10)
        time.sleep(0.05)
    laeuft_bedienbar = w.schritt_vor_btn.isEnabled() and w.schritt_zurueck_btn.isEnabled()
    w._wg_spiel_pause()
    pump(5)
    p0 = sl.value()
    check(f"{titel}: N127 in der Pause sind beide Pfeile bedienbar", w.schritt_abspiel_btn.isChecked() and laeuft_bedienbar
          and w.schritt_vor_btn.isEnabled() and w.schritt_zurueck_btn.isEnabled(), f"Regler {p0}")
    w.schritt_vor_btn.click()
    pump(15)
    check(f"{titel}: N127 Pause + Pfeil vor: genau ein Bild ({p0} → {sl.value()})", sl.value() == p0 + 1
          and not w.schritt_abspiel_btn.isChecked())
    w.schritt_zurueck_btn.click()
    pump(15)
    check(f"{titel}: N127 Pfeil zurück danach: wieder {p0}", sl.value() == p0, f"Regler {sl.value()}")

    # ---- 2. N114 manuelle Skala bleibt
    w.use_custom_clim.setChecked(True)
    pump(5)
    w.clim_min.setValue(2.0)
    w.clim_max.setValue(7.5)
    w._clim_eingegeben()
    pump(10)
    soll = (2.0, 7.5)
    sl.setValue(1)
    pump(10)
    w.schritt_abspiel_btn.click()
    for _ in range(6):
        pump(10)
        time.sleep(0.05)
    check(f"{titel}: N114 Start: manuelle Skala bleibt im Abspielen", gleich(bereich(w), soll), str(bereich(w)))
    w._wg_spiel_pause()
    pump(5)
    check(f"{titel}: N114 Pause: Skala bleibt", gleich(bereich(w), soll), str(bereich(w)))
    w.schritt_abspiel_btn.setChecked(False)                                  # Stopp
    pump(10)
    check(f"{titel}: N114 nach Stopp: Skala bleibt", gleich(bereich(w), soll) and w.use_custom_clim.isChecked(), str(bereich(w)))
    w.schritt_abspiel_btn.click()                                             # Neustart nach Pause/Stopp
    for _ in range(6):
        pump(10)
        time.sleep(0.05)
    check(f"{titel}: N114 Neustart: Skala bleibt", gleich(bereich(w), soll), str(bereich(w)))
    w._wg_spiel_pause()
    w._wg_spiel_pause()                                                       # Pause + Weiter
    pump(10)
    check(f"{titel}: N114 Pause + Weiter: Skala bleibt", gleich(bereich(w), soll), str(bereich(w)))
    w.abspiel_fenster.schleife.setChecked(False)
    w.schritt_tempo_combo.setCurrentIndex(w.schritt_tempo_combo.count() - 1)  # schnellstes Tempo
    warte_ende(w)
    check(f"{titel}: N114 Ende erreicht: Skala bleibt", not w.schritt_abspiel_btn.isChecked() and gleich(bereich(w), soll),
          str(bereich(w)))
    w.schritt_abspiel_btn.click()                                             # Ende + Start
    for _ in range(6):
        pump(10)
        time.sleep(0.05)
    check(f"{titel}: N114 Ende + Start: Skala bleibt", gleich(bereich(w), soll), str(bereich(w)))
    w.schritt_abspiel_btn.setChecked(False)
    pump(10)
    w.abspiel_fenster.schleife.setChecked(True)
    w.schritt_abspiel_btn.click()
    for _ in range(10):
        pump(10)
        time.sleep(0.05)
    check(f"{titel}: N114 Endlos: Skala bleibt", gleich(bereich(w), soll), str(bereich(w)))
    w.schritt_abspiel_btn.setChecked(False)
    w.abspiel_fenster.schleife.setChecked(False)
    pump(10)

    spitze_pruefen(w, titel)
    # ---- 3. N115 Grenzen merken
    w.use_custom_clim.setChecked(False)
    pump(10)
    check(f"{titel}: N115 aus: Felder zeigen wieder automatische Werte", not w.clim_min.isEnabled())
    w.use_custom_clim.setChecked(True)
    pump(10)
    check(f"{titel}: N115 wieder an: zuletzt eingegebene Grenzen (2 … 7,5) stehen in den Feldern und im Bild",
          abs(w.clim_min.value() - 2.0) < 1e-9 and abs(w.clim_max.value() - 7.5) < 1e-9 and gleich(bereich(w), soll),
          f"{w.clim_min.value()}…{w.clim_max.value()} / {bereich(w)}")
    namen = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    anderes = next((x for x in namen if x != VM and "Verschiebung" in x), None) or next(x for x in namen if x != VM)
    w.result_combo.setCurrentText(anderes)
    pump(15)
    w.clim_min.setValue(0.01)
    w.clim_max.setValue(0.5)
    w._clim_eingegeben()
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(15)
    check(f"{titel}: N115 Größe gewechselt und zurück: Von-Mises wieder 2 … 7,5", w.use_custom_clim.isChecked()
          and abs(w.clim_min.value() - 2.0) < 1e-9 and abs(w.clim_max.value() - 7.5) < 1e-9 and gleich(bereich(w), soll),
          f"{w.clim_min.value()}…{w.clim_max.value()} / {bereich(w)}")
    w.result_combo.setCurrentText(anderes)
    pump(15)
    check(f"{titel}: N115 andere Größe ({anderes}) behält eigene Grenzen 0,01 … 0,5",
          abs(w.clim_min.value() - 0.01) < 1e-9 and abs(w.clim_max.value() - 0.5) < 1e-9,
          f"{w.clim_min.value()}…{w.clim_max.value()}")
    w.result_combo.setCurrentText(VM)
    pump(15)
    daten = w._collect_project_data(w.cad_path)
    sg = daten.get("skala_grenzen") or {}
    check(f"{titel}: N115 im Projekt gespeichert (je Größe)", sg.get(VM) == [2.0, 7.5] and sg.get(anderes) == [0.01, 0.5], str(sg))
    # speichern, Programm-Zustand verwerfen, neu laden
    w.save_project_files(direkt=True)
    pump(20)
    datei = w.project_file                                       # Speichern legt einen Projektordner an
    inhalt = json.load(open(datei, encoding="utf-8"))
    check(f"{titel}: N115 Datei enthält „skala_grenzen“", (inhalt.get("skala_grenzen") or {}).get(VM) == [2.0, 7.5],
          str(inhalt.get("skala_grenzen")))
    w.load_project_file(datei)
    for _ in range(30):
        pump(2)
        time.sleep(0.05)
    w.tabs.setCurrentIndex(1)
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(10)
    check(f"{titel}: N115 nach Neuladen sind die Grenzen da", (w.skala_grenzen or {}).get(VM) == [2.0, 7.5], str(w.skala_grenzen))
    w.use_custom_clim.setChecked(True)
    pump(10)
    check(f"{titel}: N115 nach Neuladen: manuelle Skala an → 2 … 7,5", abs(w.clim_min.value() - 2.0) < 1e-9
          and abs(w.clim_max.value() - 7.5) < 1e-9, f"{w.clim_min.value()}…{w.clim_max.value()}")
    w.use_custom_clim.setChecked(False)
    pump(10)

    # ---- 4. Einzelspitze: siehe spitze_pruefen (läuft vor dem Speichern und Neuladen; ein neu geladenes Rapid-Projekt zeigt
    #      die gespeicherte Rechnung nicht mehr an)


def einheit():
    print("== Einzelspitze (Hilfsfunktion)", flush=True)
    rng = np.random.default_rng(3)
    w = rng.uniform(0.0, 100.0, 20000)
    (lo, hi), sp = FF.robuster_bereich(w)
    check("Hilfsfunktion: ohne Spitze Minimum … Maximum, keine Spitze", sp is None and abs(hi - w.max()) < 1e-12 and abs(lo - w.min()) < 1e-12)
    w2 = np.append(w, 77879.0)
    (lo, hi), sp = FF.robuster_bereich(w2)
    check("Hilfsfunktion: Spitze 77 879 gekappt (Skala bis ≈ 99,5-%-Wert, Spitze gemeldet)", sp == 77879.0 and 95.0 < hi < 100.5,
          f"Skala {lo:.3g} … {hi:.3g}, Spitze {sp}")
    (lo, hi), sp = FF.robuster_bereich(np.append(w, 300.0))
    check("Hilfsfunktion: kleine Überhöhung (3-fach) wird nicht gekappt", sp is None and hi == 300.0)
    (lo, hi), sp = FF.robuster_bereich(np.array([0.0, 1.0, 5000.0]))
    check("Hilfsfunktion: wenige Werte (< 200) nie gekappt", sp is None and hi == 5000.0)


einheit()
if not os.path.isdir(REFERENZ):
    print(f"HINWEIS: Referenzprojekt fehlt ({REFERENZ}) – GUI-Teile übersprungen")
else:
    w, meld, datei = starte("praezise")
    teil(w, "Exact", datei)
    if MIT_RAPID:
        w2, meld2, datei2 = starte("schnell")
        teil(w2, "Rapid", datei2)
        meld += meld2
    fehler = [m for m in meld if m[0] == "critical"]
    check("keine Fehlerdialoge", not fehler, str(fehler[:2]))
print("ALLES BESTANDEN" if ok else "FEHLER", flush=True)
os._exit(0 if ok else 1)
