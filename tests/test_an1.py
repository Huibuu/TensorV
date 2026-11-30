# testart: gpu
"""AN1 (Runde P Teil 2, Welle 4): Ansicht, Schnitt und Animation (N104–N108, N111). Aufruf:
    venv\\Scripts\\python.exe tests\\test_an1.py            (Teil A Exact ~1 min, Teil B Rapid ~3 min mit GPU-Rechnung)
    venv\\Scripts\\python.exe tests\\test_an1.py --ohne-rapid

Referenzprojekt <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken (Exact-Ergebnis, auf Kopie); fehlt es,
wird mit Hinweis übersprungen. Teil B rechnet dasselbe Projekt im Modus Rapid (Kopie).
  1. N104 Schnitt in der Stellung k: der Deckel (Schnittfläche des Endzustands) bleibt nicht stehen, die Schnittebene wirkt im
     Bild der Stellung (Exact und Rapid/CAD-Fläche), danach im Lastschritt wieder Deckel + Schnitt
  2. N106 Wechselreihenfolgen Größe × Stellung × Schnitt × manuelle Skala: die Auswahl bleibt stehen (springt nicht auf
     Von-Mises), Von-Mises-Skala nie unter 0
  3. N107/N111 manuelle Skala an/aus in Stellung und Animation: aus gilt wieder die Skala aller Bilder, Felder nur bei „an“
     bedienbar und mit den sichtbaren Werten vorbelegt
  4. N105 Punkte löschen entfernt auch die Punkte ohne Maß
  5. N108 Explosion im Fenster ausgeschaltet, dann „Schnitt“: Explosion bleibt aus
"""
import os
import random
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
from src.fenster import praezise as PZ                                                       # noqa: E402

REFERENZ = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
MIT_RAPID = "--ohne-rapid" not in sys.argv
VM = "Spannung Von-Mises (MPa)"


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def starte(modus):
    work = tempfile.mkdtemp(prefix="fem_an1_")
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
    w.load_project_file(os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0]))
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
    return w, meld


def teil(w, titel, rapid):
    print(f"== {titel}", flush=True)
    res = w.actors["results"][0]
    mapper = res.mapper
    voll = w._wg_voll()
    folge = w._st_folge0(voll)
    check(f"{titel}: Stellungen vorhanden", len(folge) > 10, f"{len(folge)} Bilder")

    # ---- 1. N104 Schnitt in Stellung
    w.clip_action_btn.click()
    pump(15)
    n_vor = mapper.GetNumberOfClippingPlanes()
    cap = getattr(w, "slice_clip_actor", None)
    check(f"{titel}: N104 Schnitt an, Deckel im Lastschritt sichtbar", w.clip_action_btn.isChecked() and cap is not None
          and bool(cap.GetVisibility()))
    w.schritt_abspiel_btn.click()
    pump(10)
    n_pkt = []
    for pos in (len(folge) // 3, 2 * len(folge) // 3, 1):
        w.stellung_slider.setValue(pos)
        pump(15)
        sw = w._st_aktiv()
        m = w.actors["results"][0].mapper
        cap = getattr(w, "slice_clip_actor", None)
        n_ = np.array(w.clip_plane.GetNormal())
        o_ = np.array(w.clip_plane.GetOrigin())
        pts = np.asarray(sw["spiel"].points) if sw is not None else np.zeros((0, 3))
        weg = float(np.mean((pts - o_) @ n_ < 0.0)) if len(pts) else 0.0
        check(f"{titel}: N104 Stellung {pos}: Deckel des Endzustands ausgeblendet, Schnittebene im Mapper, Fläche reicht über "
              f"die Ebene (Schnitt wirkt)", sw is not None and (cap is None or not cap.GetVisibility())
              and m.GetNumberOfClippingPlanes() >= 1 and 0.05 < weg < 0.95,
              f"Ebenen {m.GetNumberOfClippingPlanes()}, {100 * weg:.0f} % der Punkte geschnitten")
        n_pkt.append(len(pts))
    check(f"{titel}: N104 Wiedergabefläche = volle Ergebnisfläche (gleiche Punktzahl in allen Stellungen)", len(set(n_pkt)) == 1,
          str(n_pkt))
    w.stellung_slider.setValue(len(folge) - 1)
    pump(15)
    cap = getattr(w, "slice_clip_actor", None)
    check(f"{titel}: N104 zurück im Lastschritt: Deckel wieder sichtbar, Schnitt unverändert", w._st_aktiv() is None and cap is not None
          and bool(cap.GetVisibility()) and w.clip_action_btn.isChecked())
    # Abspielen mit Schnitt: Ende ohne Fehler, Deckel danach sichtbar
    w.schritt_abspiel_btn.setChecked(False)
    pump(5)
    w.schritt_abspiel_btn.click()
    t0 = time.perf_counter()
    while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t0 < 120:
        pump(10)
        time.sleep(0.02)
    pump(20)
    cap = getattr(w, "slice_clip_actor", None)
    check(f"{titel}: N104 Abspielen mit Schnitt beendet, Deckel danach sichtbar", not w.schritt_abspiel_btn.isChecked()
          and cap is not None and bool(cap.GetVisibility()), f"{time.perf_counter() - t0:.1f} s")
    w.clip_action_btn.click()
    pump(10)

    # ---- 3. N107/N111 manuelle Skala
    w.use_custom_clim.setChecked(False)
    w.schritt_abspiel_btn.click() if not w.schritt_abspiel_btn.isChecked() else None
    pump(10)
    w.stellung_slider.setValue(len(folge) // 2)
    pump(15)
    bereich = w._wg_bereich()
    m = w.actors["results"][0].mapper
    check(f"{titel}: N111 Felder „Skala min/max“ bei automatischer Skala gesperrt, mit der gezeigten Skala vorbelegt",
          not w.clim_min.isEnabled() and bereich is not None
          and abs(w.clim_min.value() - bereich[0]) <= 1e-2 * max(abs(bereich[1]), 1e-9)
          and abs(w.clim_max.value() - bereich[1]) <= 1e-2 * max(abs(bereich[1]), 1e-9),
          f"Felder {w.clim_min.value():.4g}…{w.clim_max.value():.4g}, Skala {bereich}")
    w.use_custom_clim.click()
    pump(10)
    check(f"{titel}: N111 Manuelle Skala an: Felder bedienbar, Skala = sichtbare Grenzen",
          w.clim_min.isEnabled() and w.clim_max.isEnabled() and abs(m.scalar_range[1] - w.clim_max.value()) <= 1e-2 * abs(bereich[1]),
          f"{m.scalar_range}")
    w.use_custom_clim.click()
    pump(10)
    check(f"{titel}: N107 Manuelle Skala lässt sich in der Stellung wieder ausschalten, Skala wieder die aller Bilder",
          not w.use_custom_clim.isChecked() and not w.clim_min.isEnabled()
          and abs(m.scalar_range[1] - bereich[1]) <= 1e-6 * max(abs(bereich[1]), 1e-9) and m.scalar_range[0] >= 0.0,
          f"{tuple(m.scalar_range)} gegen {bereich}")
    w.schritt_abspiel_btn.setChecked(False)
    pump(5)
    w.schritt_abspiel_btn.click()                                              # Animation läuft
    for _ in range(8):
        pump(20)
    w.use_custom_clim.click()
    pump(10)
    an_ = w.use_custom_clim.isChecked()
    w.use_custom_clim.click()
    pump(10)
    check(f"{titel}: N107 Manuelle Skala bei laufender Animation an und wieder aus", an_ and not w.use_custom_clim.isChecked())
    w.schritt_abspiel_btn.setChecked(False)
    pump(20)

    # ---- 2. N106 Wechselreihenfolgen
    namen = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    rng = random.Random(11)
    sprung = []
    negativ = []
    gewaehlt = VM
    for i in range(60):
        a = rng.choice(["g", "g", "g", "g", "s", "e", "c", "m"])
        if a == "g":
            gewaehlt = rng.choice(namen)
            w.result_combo.setCurrentText(gewaehlt)
        elif a == "s":
            if not w.schritt_abspiel_btn.isChecked():
                w.schritt_abspiel_btn.click()
            w.stellung_slider.setValue(rng.randrange(len(folge)))
        elif a == "e":
            w.stellung_slider.setValue(len(folge) - 1)
        elif a == "c":
            w.clip_action_btn.click()
        elif a == "m":
            w.use_custom_clim.setChecked(not w.use_custom_clim.isChecked())
        pump(6)
        if w.result_combo.currentText() != gewaehlt:
            sprung.append((i, a, gewaehlt, w.result_combo.currentText()))
            gewaehlt = w.result_combo.currentText()
        m = w.actors["results"][0].mapper
        if w.result_combo.currentText() == VM and not w.use_custom_clim.isChecked() and m.scalar_range[0] < -1e-9:
            negativ.append((i, tuple(m.scalar_range)))
    check(f"{titel}: N106 60 zufällige Wechsel (Größe × Stellung × Schnitt × Skala): die Auswahl springt nie auf eine andere Größe",
          not sprung, str(sprung[:2]))
    check(f"{titel}: N106 Von-Mises-Skala nie unter 0 (vorher −0,0182 …)", not negativ, str(negativ[:2]))
    # gezielt: Größe, die das Exact-Inkrement nicht hat, in der Stellung
    for nm in ("Dehnung plastisch XX (%)", "Dehnung XX (%)", "Spannung XY (MPa)"):
        if nm not in namen:
            continue
        w.use_custom_clim.setChecked(False)
        if w.clip_action_btn.isChecked():
            w.clip_action_btn.click()
        w.stellung_slider.setValue(len(folge) - 1)
        pump(10)
        w.result_combo.setCurrentText(nm)
        pump(10)
        w.stellung_slider.setValue(len(folge) // 2)
        pump(15)
        w.stellung_slider.setValue(len(folge) // 2 + 2)
        pump(15)
        check(f"{titel}: N106 {nm} in Stellungen: Auswahl bleibt", w.result_combo.currentText() == nm, w.result_combo.currentText())
    w.stellung_slider.setValue(len(folge) - 1)
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(10)


def teil_messung_explosion(w, titel):
    # ---- 4. N105
    from src.fenster.messmarken import Anzeige2D
    ren = w.plotter.renderer
    n0 = ren.GetViewProps().GetNumberOfItems()
    diag = w._measure_diag()
    w._measure_sel = []
    w._mess_vorlaeufig = []
    for p in ([1.0, 1.0, 1.0], [2.0, 1.0, 1.0]):
        w._mess_vorlaeufig.append(w._measure_zeichne([], [np.array(p)], None, diag, farbe=(1.0, 0.8, 0.0)))
    n1 = ren.GetViewProps().GetNumberOfItems()
    w.clear_measurements()
    pump(5)
    n2 = ren.GetViewProps().GetNumberOfItems()
    check(f"{titel}: N105 „Messungen löschen“ entfernt auch die Punkte ohne Maß (gelbe Marken)",
          n1 > n0 and n2 <= n0 and not w._mess_vorlaeufig, f"Bildteile {n0} → {n1} → {n2}")
    # ---- 5. N108
    if len(w.cad_parts) > 1:
        w.explode_btn.setChecked(False)
        w.explode_btn.click()                                                  # Fenster öffnet, Explosion an
        pump(10)
        f = w._bf_offen("explosion")
        an = f.felder["an"] if f is not None else None
        if an is not None:
            an.setChecked(False)                                               # im Fenster ausschalten
            pump(5)
        w.clip_action_btn.click()                                              # Schnitt öffnen: Explosion darf nicht wieder an
        pump(10)
        check(f"{titel}: N108 Explosion im Fenster aus, dann „Schnitt“: Explosion bleibt aus, Schnitt an",
              not w.explode_btn.isChecked() and w.clip_action_btn.isChecked() and not w.actors.get("explode"),
              f"Explosion {w.explode_btn.isChecked()}, Schnitt {w.clip_action_btn.isChecked()}")
        w.clip_action_btn.click()
        pump(5)
        # und umgekehrt: Explosion an (übernommen), Schnitt öffnen → Explosion bleibt an
        w.explode_btn.click()
        pump(10)
        w.clip_action_btn.click()
        pump(10)
        check(f"{titel}: N108 Explosion an, dann „Schnitt“: Explosion bleibt an", w.explode_btn.isChecked() and w.clip_action_btn.isChecked())
        w.clip_action_btn.click()
        w.explode_btn.setChecked(False)
        pump(10)


if not os.path.isdir(REFERENZ):
    print(f"SKIP: Referenzprojekt {REFERENZ} fehlt (Nutzerprojekt, nicht im Repository)", flush=True)
    sys.exit(0)

t_start = time.perf_counter()
w, meld = starte("praezise")
check("Exact-Ergebnis geladen", w._praezise_anzeige_aktiv() and not [m for m in meld if m[0] == "critical"], str(meld[:2]))
teil(w, "Exact", False)
teil_messung_explosion(w, "Exact")
print(f"Teil A {time.perf_counter() - t_start:.0f} s", flush=True)

if MIT_RAPID:
    t1 = time.perf_counter()
    w2, meld2 = starte("schnell")
    check("Rapid gerechnet, kein Fehler", w2.computed_results is not None and not [m for m in meld2 if m[0] == "critical"], str(meld2[:2]))
    check("Rapid: CAD-Ergebnisfläche aktiv (Schnitt in der unverformten Lage)", bool(getattr(w2, "result_cad_mode", False)))
    teil(w2, "Rapid", True)
    print(f"Teil B {time.perf_counter() - t1:.0f} s", flush=True)

print("ALLES BESTANDEN" if ok else "ES GIBT FEHLER", flush=True)
sys.stdout.flush()
from tests.prozessende import beenden                                                        # noqa: E402
beenden(0 if ok else 1)
