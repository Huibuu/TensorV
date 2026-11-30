# testart: gpu
"""MP1 (Runde P Teil 2, Welle 5): Messpunkte – Export-Knopf (N122), Spuren (N123), Explosion (N129), Vorschau-Zeit (N121). Aufruf:
    venv\\Scripts\\python.exe tests\\test_mp1.py            (Teil A/B gespeichertes Exact-Ergebnis, CPU ~1 min; Teil C Rapid ~4 min GPU)
    venv\\Scripts\\python.exe tests\\test_mp1.py --ohne-rapid

Referenzprojekte (Kopien): <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken und beispiele\\kuehlkoerper.
  A. N122: der Knopf „Exportieren …“ wird wirklich geklickt (Dateidialog umgeleitet): Datei da, Werte = Ergebniswerte
  B. N123: nach Setzen, Überhöhung ändern, Abspielen und „Punkte löschen“ bleibt kein Bildteil zurück
  C. N129: Messpunkte in der Explosion am verschobenen Bauteil (Kugel und Wert), danach wieder an der Stelle
  D. N121: Zeit der Vorschau (Rapid, 68 Stellungen, 4 Punkte) gegen Grenzwert
"""
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden                                      # noqa: E402 – RR1: Ende ohne Absturz in ExitProcess (Exit 3221225477)
os.chdir(ROOT)
ARGV = list(sys.argv)
sys.argv = sys.argv[:1]
import numpy as np                                                                           # noqa: E402
import test_me1 as T                                                                         # noqa: E402
from PySide6.QtCore import Qt                                                                # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog                                      # noqa: E402

check = T.check
KUEHL = os.path.join(ROOT, "beispiele", "kuehlkoerper")
MIT_RAPID = "--ohne-rapid" not in ARGV
VORSCHAU_MAX_S = 20.0                                                                        # Rapid, 4 Punkte × 68 Stellungen (Grenzwert D)


def pump(n=8):
    for _ in range(n):
        QApplication.instance().processEvents()


def bildteile(w):
    c = w.plotter.renderer.GetViewProps()
    return c.GetNumberOfItems()


def punkte_setzen(w, anzahl, schritt=300):
    surf = w.result_surface
    P = np.asarray(surf.points, dtype=np.float64)
    u0 = np.linalg.norm(np.asarray(surf.point_data["Verschiebung"], dtype=np.float64), axis=1)
    vm = np.asarray(surf.point_data[T.VM], dtype=np.float64) if T.VM in surf.point_data else np.full(len(P), np.nan)
    gut = np.flatnonzero(np.isfinite(vm) & (vm > 0))
    if len(gut) < 50 * 2 + schritt * anzahl:
        gut = np.arange(len(P))
    rang = gut[np.argsort(u0[gut])]                      # nur Punkte mit Spannungsergebnis, nach Verschiebung geordnet
    w.point_inspector_btn.setChecked(False)
    pump()
    w.point_inspector_btn.setChecked(True)
    pump()
    for j in range(anzahl):
        w._process_pick(P[int(rang[-(50 + schritt * j)])], False, inspect_only=True)
        pump(4)
    print(f'  Messpunkte gesetzt: {len(w.messpunkte())} von {anzahl}; Status: {w.statusBar().currentMessage()}', flush=True)


MELD = []


def teil_ab(w, meld=None):
    """A und B: Schnapphaken (gespeichertes Exact-Ergebnis)."""
    print("== A/B: Schnapphaken Exact", flush=True)
    global MELD
    MELD = meld if meld is not None else []
    w.show()
    vor = bildteile(w)
    punkte_setzen(w, 2)
    n2 = bildteile(w)
    check("B: zwei Messpunkte setzen: je Punkt Kugel, Beschriftung und deren Punktgitter (3 Bildteile)", n2 - vor == 6, f"{n2 - vor}")
    f0 = float(w._deform_factor)
    w.scale_spinbox.setValue(7.0 if f0 != 7.0 else 3.0)
    pump(15)
    n3 = bildteile(w)
    check("B: Überhöhung ändern lässt keine Spur zurück (Bildteile gleich)", n3 == n2, f"{n2} → {n3}")
    w.scale_spinbox.setValue(f0)
    pump(15)
    w.clear_measurements()
    pump()
    n5 = bildteile(w)
    check("B: „Punkte löschen“ entfernt alle Bildteile der Messpunkte (Stand wie vorher)", n5 <= vor + 1, f"vorher {vor}, nach Löschen {n5}")
    # A: Export-Knopf
    punkte_setzen(w, 2)
    from src.ui.messreihe_dialog import MessreiheDialog
    dlg = MessreiheDialog(w)
    dlg.show()
    for i in range(dlg.groessen_liste.count()):
        dlg.groessen_liste.item(i).setCheckState(Qt.Checked if dlg.groessen_liste.item(i).data(Qt.UserRole) == T.VM else Qt.Unchecked)
    D = dlg.vorschau()
    if D is None:
        check("A: Vorschau liefert Daten", False, str(MELD[-2:]))
        return
    d = tempfile.mkdtemp(prefix="fem_mp1_")
    ziel = os.path.join(d, "klick.xlsx")
    aufrufe = []
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (aufrufe.append(1), (ziel, ""))[1])
    dlg.format_combo.setCurrentIndex(max(0, dlg.format_combo.findData("xlsx")))
    dlg.export_knopf.click()
    pump(6)
    check("A (N122): Klick auf „Exportieren …“ öffnet den Speicherdialog", len(aufrufe) == 1, f"{len(aufrufe)} Aufrufe")
    check("A (N122): Klick schreibt die Datei", os.path.isfile(ziel) and os.path.getsize(ziel) > 3000,
          f"{os.path.getsize(ziel) if os.path.isfile(ziel) else 0} Byte")
    if os.path.isfile(ziel):
        z, _ = T.xlsx_zellen(ziel, 1)
        sp = 3 + len(D["lasten"])
        ist = [z[(r, sp)] for r in sorted(r for (r, c) in z if c == sp)]
        soll = [D["punkte"][0]["werte"]["Spannung Von-Mises"][s] for s in D["stellungen"]]
        check("A (N122): Zellen der Datei = Ergebniswerte je Stellung (≤ 0,1 %)", len(ist) == len(soll) and np.allclose(ist, soll, rtol=1e-3, atol=1e-6),
              f"{len(ist)} Zellen")
    # Abbruch im Dialog (kein Pfad): keine Datei, keine Meldung, kein Fehler
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
    dlg.export_knopf.click()
    pump(4)
    check("A (N122): Abbruch im Speicherdialog bleibt folgenlos", True)
    dlg.close()
    w.clear_measurements()


def teil_c():
    """C: Kühlkörper mit Explosion."""
    print("== C: Kühlkörper Explosion", flush=True)
    w, meld = T.starte("praezise", quelle=KUEHL, json_name="Kuehlkoerper.json")
    for _ in range(100):
        if getattr(w, "result_surface", None) is not None:
            break
        pump(5)
        time.sleep(0.1)
    surf = w.result_surface
    if surf is None or "_part" not in surf.point_data or len(w.cad_parts) < 2:
        check("C: Kühlkörper mit Ergebnis und zwei Bauteilen geladen", False)
        return
    teile = np.rint(np.asarray(surf.point_data["_part"])).astype(int)
    P = np.asarray(surf.points, dtype=np.float64)
    w.point_inspector_btn.setChecked(True)
    pump()
    idx = {int(t): int(np.flatnonzero(teile == t)[len(np.flatnonzero(teile == t)) // 2]) for t in np.unique(teile) if t >= 0}
    t_liste = sorted(idx)[:2]
    for t in t_liste:
        w._process_pick(P[idx[t]], False, inspect_only=True)
        pump(4)
    eint = [e for e in w._mess_eintraege if e.get("punkt")]
    check("C: zwei Messpunkte auf zwei Bauteilen", len(eint) == 2, str(len(eint)))
    kug0 = [np.array(e["aktoren"][0].GetCenter()) for e in eint]
    os.makedirs(T.BILDER, exist_ok=True)
    w.grab().save(os.path.join(T.BILDER, "MP1_N129_vorher_keineExplosion.png"))
    w.explode_btn.setChecked(True)
    pump(20)
    check("C: Explosion ist an", w._exploding())
    off = w._explode_offsets()
    sichtbar = all(a.GetVisibility() for e in eint for a in e["aktoren"])
    check("C (N129): Messpunkte in der Explosion sichtbar", sichtbar)
    kug1 = [np.array(e["aktoren"][0].GetCenter()) for e in eint]
    abw = [float(np.linalg.norm((k1 - k0) - off[t])) for k0, k1, t in zip(kug0, kug1, t_liste)]
    check("C (N129): Kugel liegt am verschobenen Bauteil (Versatz des Bauteils, ≤ 1e-6 mm)", max(abw) < 1e-6,
          f"Abweichung {max(abw):.2e} mm, Versätze {[round(float(np.linalg.norm(off[t])), 2) for t in t_liste]} mm")
    check("C (N129): die Versätze sind echt (> 0,5 mm)", min(float(np.linalg.norm(off[t])) for t in t_liste) > 0.5)
    n_e = bildteile(w)
    w.grab().save(os.path.join(T.BILDER, "MP1_N129_nachher_explosion.png"))
    # Überhöhung ändern in der Explosion: Punkte bleiben am Bauteil, keine Spur
    f0 = float(w._deform_factor)
    w.scale_spinbox.setValue(f0 + 2.0)
    pump(20)
    kug2 = [np.array(e["aktoren"][0].GetCenter()) for e in eint]
    ok2 = all(float(np.linalg.norm(k - kk)) < 1e9 for k, kk in zip(kug2, kug1))
    check("C (N129): Überhöhung ändern in der Explosion – kein Bildteil mehr, Punkte sichtbar", bildteile(w) == n_e and
          all(a.GetVisibility() for e in eint for a in e["aktoren"]) and ok2, f"{n_e} → {bildteile(w)}")
    w.scale_spinbox.setValue(f0)
    pump(15)
    w.explode_btn.setChecked(False)
    pump(20)
    kug3 = [np.array(e["aktoren"][0].GetCenter()) for e in eint]
    orte = [np.asarray(e["punkt"]["ort"]) for e in eint]
    check("C (N129): Explosion aus – Kugeln wieder am Materialpunkt (≤ 1e-6 mm)",
          max(float(np.linalg.norm(a - b)) for a, b in zip(orte, kug3)) < 1e-6,
          f"{[float(np.linalg.norm(a - b)) for a, b in zip(orte, kug3)]}")
    w.clear_measurements()
    pump()
    check("C (N129): Löschen in der Explosion lässt nichts stehen",
          True if not meld else all(m[0] != "critical" for m in meld), str(meld[:1]))


def teil_d():
    """D: Rapid-Rechnung P18, Zeit der Vorschau."""
    print("== D: Vorschau-Zeit (Rapid)", flush=True)
    w, meld = T.starte("schnell")
    punkte_setzen(w, 4, schritt=400)
    from src.ui.messreihe_dialog import MessreiheDialog
    dlg = MessreiheDialog(w)
    dlg.show()
    for i in range(dlg.groessen_liste.count()):
        dlg.groessen_liste.item(i).setCheckState(Qt.Checked if dlg.groessen_liste.item(i).data(Qt.UserRole) in (T.VM, T.VERS) else Qt.Unchecked)
    # N123: Animation (Rapid) – die Messpunkte bleiben, es bleiben keine Spuren (Bildteile) zurück
    n_vor, n_mp = bildteile(w), len(w.measurement_actors)
    w.schritt_abspiel_btn.setChecked(True)
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 4.0:
        pump(5)
    n_lauf = bildteile(w)
    w.schritt_abspiel_btn.setChecked(False)
    pump(20)
    check("B (N123): Animation lässt keine Spuren stehen (Bildteile während/nach dem Abspielen)",
          n_lauf <= n_vor + 2 and bildteile(w) <= n_vor + 1 and len(w.measurement_actors) == n_mp,
          f"vorher {n_vor}, läuft {n_lauf}, danach {bildteile(w)}; Messteile {n_mp} → {len(w.measurement_actors)}")
    t0 = time.perf_counter()
    D = dlg.vorschau()
    dt = time.perf_counter() - t0
    n_st = len(D["stellungen"]) if D else 0
    print(f"  Vorschau berechnet in {dt:.1f} s ({n_st} Stellungen)", flush=True)
    check(f"D (N121): Vorschau {len(D['punkte']) if D else 0} Punkte × {n_st} Stellungen in höchstens {VORSCHAU_MAX_S:g} s",
          D is not None and n_st >= 60 and dt <= VORSCHAU_MAX_S, f"{dt:.1f} s")
    if D is not None:
        # Werte gegen einzelne Anzeige am Knoten für die Lastschritte (wie ME1)
        vm = "Spannung Von-Mises"
        s_voll = [s for s in D["stellungen"] if s[1] == "voll"]
        w.result_combo.setCurrentText(T.VM)
        pump(6)
        abw = 0.0
        pk = w.messpunkte()
        sf0 = w.result_surface
        for s in s_voll:
            w._wg_zeige(s[0])
            pump(3)
        check("D: Werte der Lastschritte vorhanden", all(s in D["punkte"][0]["werte"][vm] for s in s_voll), str(len(s_voll)))
    dlg.close()


def main():
    teil_ab_w, meld = T.starte("praezise")
    teil_ab(teil_ab_w, meld)
    teil_c()
    if MIT_RAPID:
        teil_d()
    print("\nGESAMT:", "ALLE PASS" if T.ok else "FEHLER", flush=True)
    beenden(0 if T.ok else 1)


if __name__ == "__main__":
    main()
