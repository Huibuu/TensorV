# testart: gpu
"""Paket ST1 (Runde P Teil 2 Welle 2, v5.3.75; Nutzerprüfung NP1 B6/B7: N86, N87, N92, N95). Aufruf:
    venv\\Scripts\\python.exe tests\\test_st1_stellungen.py        (~3 min, GPU, Hauptfenster ohne Bildschirm)

(Der Name test_st1.py gehört schon dem früheren Paket ST1 v5.3.15, STL-Import.)

  0  ohne Rechnung: Kontaktdaten je Stellung knapp speichern und zurück, Herkunft der Farbe, Wiedergabefolge nur gerechneter
     Stellungen, endgültige Teilschrittzahl, Abspielfenster (Bereich), Rückfrage „Spannungen in Zwischenstellungen“ (N86)
  A  Referenz P18_Schnapphaken (Kopie, 1 Lastschritt, Rapid wie im Programm; fehlt der Ordner <Referenzordner>\\P18_Schnapphaken:
     SKIP mit Hinweis):
     N92  Stellung 34: Kontakt gespeichert, Σ Druck × Fläche = Normalkraft ± 5 %, Anzeige Kontaktdruck > 0 und Status
          geschlossen/gleitet an der Berührung, Beschriftung „gerechnet“; Speicher der Kontaktdaten < 5 % der Verschiebungen
     N87  alle Stellungen mit derselben (endgültigen) Teilschrittzahl; Fortschrittstexte springen nicht (nach einer Halbierung
          ohne Gesamtzahl, Anteil wächst)
     N86  Größe ohne gerechnete Stellungen (Spannung XX): ohne Haken „Zwischenbilder“ nur der Lastschritt, mit Haken alle
          Stellungen (Beschriftung ZWISCHENBILD); Verschiebung und Kontaktdruck immer mit Stellungen
     N95  Abspielfenster: öffnet über „Schritte abspielen“, Regler/Knöpfe/Tempo darin, Pause hält das Bild, Weiter spielt ab
          dort, Bereich von–bis, Endlosschleife, Stopp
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
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True
n_pass = n_fail = 0


def check(name, cond, info=""):
    global ok, n_pass, n_fail
    ok &= bool(cond)
    if cond:
        n_pass += 1
    else:
        n_fail += 1
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                         # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox               # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import stellungen as ST                                              # noqa: E402

work = tempfile.mkdtemp(prefix="fem_st1s_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld, fragen = [], []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
ANTWORT = [QMessageBox.Yes]
QMessageBox.question = staticmethod(lambda *a, **k: (fragen.append((a[1], str(a[2]))), ANTWORT[0])[1])
QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
QMessageBox.exec = QDialog.exec
REFERENZ = r"<Referenzordner>\P18_Schnapphaken"


def _ohne_wdh(xs):
    """Folge ohne direkt wiederholte Einträge."""
    return [x for i, x in enumerate(xs) if i == 0 or x != xs[i - 1]]


def pump(n=8):
    for _ in range(n):
        app.processEvents()


# ------------------------------------------------------------------------------------------------ 0 ohne Rechnung
print("== 0  ohne Rechnung", flush=True)
P = 1000
press = np.zeros(P)
shear = np.zeros(P)
status = np.zeros(P, dtype=np.int64)
press[[3, 10, 500]] = [2.0, 1e-9, 0.5]                     # 1e-9 MPa = Rauschen (unter 1 Pa)
shear[[3, 7]] = [0.4, 0.2]
status[[3, 7, 500]] = [2, 1, 1]
xm = np.arange(3 * P, dtype=np.float64).reshape(P, 3)
k = ST.kontakt_kompakt(press, shear, status, xm)
check("N92 kompakt: nur tragende Punkte (Druck/Reibung > 1 Pa oder Status > 0)", list(k["i"]) == [3, 7, 500], str(list(k["i"])))
check("N92 kompakt: Werte und Gegenpunkte zurück (float32/int8)",
      np.allclose(ST.kontakt_dicht(k, "p")[[3, 7, 500]], [2.0, 0.0, 0.5]) and list(ST.kontakt_dicht(k, "s")[[3, 7, 500]]) == [2, 1, 1]
      and np.allclose(k["xm"][0], xm[3]) and k["p"].dtype == np.float32 and k["s"].dtype == np.int8)
e_k = {"u": np.zeros((5, 3), np.float32), "kontakt": k}
e_vm = {"u": np.zeros((5, 3), np.float32), "vm": np.zeros(5, np.float32)}
e_0 = {"u": np.zeros((5, 3), np.float32)}
check("N86 Herkunft: Verschiebung immer gerechnet, Von-Mises/Kontakt nur mit Daten, sonst None",
      ST.quelle(e_0, "Verschiebung (mm)") == "u" and ST.quelle(e_0, "Verschiebung Y (mm)") == "u"
      and ST.quelle(e_vm, "Spannung Von-Mises (MPa)") == "vm" and ST.quelle(e_0, "Spannung Von-Mises (MPa)") is None
      and ST.quelle(e_k, "Kontaktdruck (MPa)") == "kontakt" and ST.quelle(e_k, "Kontaktstatus") == "kontakt"
      and ST.quelle(e_k, "Kontaktspalt (mm)") is None and ST.quelle(e_k, "Spannung XX (MPa)") is None)
voll = {"stellungen": [dict(e_k, teil=j, n_teil=4, schritt=2, anteil=j / 4) for j in (1, 2, 3)],
        "schritte": [{"stellungen": [dict(e_0, teil=j, n_teil=3, schritt=1, anteil=j / 3) for j in (1, 2)]}]}
f_alle = ST.wiedergabefolge(voll, 0)
f_xx = ST.wiedergabefolge(voll, 0, nur_gerechnet="Spannung XX (MPa)")
f_kd = ST.wiedergabefolge(voll, 0, nur_gerechnet="Kontaktdruck (MPa)")
check("N86 Wiedergabe ohne Zwischenbilder: Spannung XX nur Lastschritte, Kontaktdruck nur Stellungen mit Kontaktdaten",
      len(f_alle) == 7 and [b["art"] for b in f_xx] == ["voll", "voll"]
      and [b["art"] for b in f_kd] == ["voll", "stellung", "stellung", "stellung", "voll"], f"{len(f_alle)}/{len(f_xx)}/{len(f_kd)}")
sp = ST.StellungsSpeicher(10)
for j in (1, 2, 3):
    sp.add(1, j, 59 + 50 * (j == 2), np.zeros((10, 3)), anteil=j / 70)
sp.n_teil_setzen(1, 68)
check("N87 endgültige Teilschrittzahl in allen Stellungen des Lastschritts (vorher 59/109/59)",
      [e["n_teil"] for e in sp.liste] == [68, 68, 68] and "Stellung 2 von 68" in ST.bildtext(
          {"art": "stellung", "k": 1, "j": 2, "n": sp.liste[1]["n_teil"], "e": sp.liste[1]}, 1))
sp2 = ST.StellungsSpeicher(10, max_bytes=12 * 10 * 12 + 50)        # Platz für 12 Stellungen ohne Kontakt
for j in range(1, 13):
    sp2.add(1, j, 20, np.zeros((10, 3)), kontakt=ST.kontakt_kompakt(press, shear, status, xm))
check("Speicher: Kontaktdaten zählen bei der Obergrenze mit (Ausdünnen)", sp2.nbytes <= sp2.max_bytes or len(sp2.liste) <= 8,
      f"{len(sp2.liste)} Stellungen, {sp2.nbytes} B")

w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
af = w.abspiel_fenster
check("N95 Abspielfenster vorhanden, Regler/Knöpfe/Tempo/Zwischenbilder darin (nicht mehr im Reiter)",
      all(x.window() is af for x in (w.stellung_slider, w.schritt_vor_btn, w.schritt_zurueck_btn, w.schritt_tempo_combo,
                                     w.zwischenbilder_check))
      and w.schritt_abspiel_btn.window() is w)
check("N86 Zwischenbilder standardmäßig aus (nur gerechnete Bilder)", not w.zwischenbilder_check.isChecked())
af.bilder_setzen(40)
af.von.setValue(10)
af.bis.setValue(5)
check("N95 Bereich: von ≤ bis bleibt erhalten, Indizes 0-basiert", af.bereich() == (4, 4), str(af.bereich()))
af.bereich_alles()
check("N95 Bereich „alle“", af.bereich() == (0, 39))
# N86 Rückfrage: Kontakt mit Reibung + 3 Lastschritte
w.contacts = [{"type": "frictional", "mu": 0.2}]
w._active_bcs = lambda: [{"type": "displacement", "key": "w", "value": [-5, 0, 0], "schritte": {"1": 1 / 3, "2": 2 / 3, "3": 1.0}}]
# SI1 (Entscheid): Spannungen in den Zwischenstellungen werden immer gerechnet – die Option „Spannungen in
# Zwischenstellungen“ und die Rückfrage N86 entfallen (vorher hier geprüft: Rückfrage einmal, Ja/Nein, im Projekt gespeichert)
fragen.clear()
check("SI1: Rückfrage N86 und Option entfallen (keine Auswahl, kein Projektschlüssel „stellungen_vm“)",
      not hasattr(w, "stellungen_vm_fragen") and not hasattr(w, "stellungen_vm_combo")
      and "stellungen_vm" not in w._collect_project_data(None) and not fragen)
w.close()
del w

# ------------------------------------------------------------------------------------------------ A Referenz
if not os.path.isdir(REFERENZ):
    print(f"SKIP A: Referenzprojekt {REFERENZ} fehlt (Teil A braucht das Nutzerprojekt, nicht im Repository)", flush=True)
else:
    print("== A  Referenz P18_Schnapphaken, 1 Lastschritt", flush=True)
    ANTWORT[0] = QMessageBox.Yes                         # Rückfragen der Prüfliste: rechnen
    ziel = os.path.join(work, "p18")
    os.makedirs(ziel)
    for f in os.listdir(REFERENZ):
        if os.path.isfile(os.path.join(REFERENZ, f)):
            shutil.copy2(os.path.join(REFERENZ, f), ziel)
    pj = os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0])
    from src import progress_window as PW
    texte = []
    _st, _sl = PW.SolveProgress.step, PW.SolveProgress.stelle
    PW.SolveProgress.step = lambda self_, *a, **k: (texte.append(k.get("text") or (a[2] if len(a) > 2 else None)), _st(self_, *a, **k))[1]
    PW.SolveProgress.stelle = lambda self_, t: (texte.append(t), _sl(self_, t))[1]
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    af = w.abspiel_fenster
    pump(10)
    w.load_project_file(pj)
    pump(20)
    t0 = time.perf_counter()
    w.on_solve()
    pump(30)
    print(f"  gerechnet in {time.perf_counter() - t0:.0f} s", flush=True)
    PW.SolveProgress.step, PW.SolveProgress.stelle = _st, _sl
    w.set_reiter(5)
    pump(10)
    res = w.computed_results
    voll = w._voll_ergebnis(res)
    st = list(voll.get("stellungen") or [])
    check("Rechnung ohne Fehlermeldung, Stellungen da", res is not None and len(st) > 34
          and not [m for m in meld if m[0] == "critical"], f"{len(st)} Stellungen, {meld[:2]}")
    # N87
    n_teile = {e["n_teil"] for e in st}
    check("N87 eine Teilschrittzahl für alle Stellungen = Zahl der Stellungen + 1 (Lastschritt)", n_teile == {len(st) + 1},
          str(sorted(n_teile)))
    tt = [t for t in texte if t and "Teilschritt" in t]
    mit_von = [t for t in tt if " von " in t.split("Teilschritt", 1)[1].split("·")[0]]
    gesamt = set()
    for t in mit_von:
        try:
            gesamt.add(int(t.split("Teilschritt", 1)[1].split(" von ")[1].split()[0]))
        except Exception:
            pass
    prozent = [float(t.split("–")[-1].split("%")[0].strip()) for t in tt if "% des Lastschritts" in t]
    check("N87 Fortschritt: höchstens eine Gesamtzahl (keine springende Zahl), danach Anteil in % (wächst)",
          len(gesamt) <= 1 and all(b >= a - 1e-9 for a, b in zip(prozent, prozent[1:])) and (prozent or len(gesamt) == 1),
          f"Gesamtzahlen {sorted(gesamt)}, {len(prozent)} Texte mit %, z. B. {[t for t in tt if '%' in t][:1]}")
    # N92
    e34 = next((e for e in st if e["teil"] == 34), None)
    flaeche = np.asarray(res["contact"]["area"], dtype=np.float64)
    if e34 is None or e34.get("kontakt") is None:
        check("N92 Stellung 34 mit Kontaktdaten", False, "fehlt")
    else:
        kk = e34["kontakt"]
        fn_s = float(np.sum(np.asarray(kk["p"], np.float64) * flaeche[np.asarray(kk["i"], np.int64)]))
        check("N92 Stellung 34: Σ Druck × Fläche = Normalkraft ± 5 %", abs(fn_s / e34["normalkraft"] - 1.0) <= 0.05,
              f"{fn_s:.4f} N gegen {e34['normalkraft']:.4f} N ({100 * (fn_s / e34['normalkraft'] - 1):+.2f} %)")
        nb_k = sum(ST.kontakt_bytes(e) for e in st)
        nb_u = sum(e["u"].nbytes for e in st)
        check("N92 Speicher der Kontaktdaten < 5 % der Verschiebungen", nb_k < 0.05 * nb_u,
              f"{nb_k / 1e6:.2f} MB gegen {nb_u / 1e6:.0f} MB ({nb_k / len(st) / 1e3:.0f} kB je Stellung)")
        folge0 = w._st_folge0(voll)
        pos = next(i for i, b in enumerate(folge0) if b["art"] == "stellung" and b["e"] is e34)
        for name, soll in (("Kontaktdruck (MPa)", "druck"), ("Kontaktstatus", "status")):
            w.result_combo.setCurrentText(name)
            pump(10)
            w.stellung_slider.setValue(pos)
            pump(10)
            sw = w._st_w
            werte = np.asarray(sw["spiel"].point_data[sw["c"]["anz"]], dtype=np.float64) if sw is not None else np.zeros(1)
            a_ = w.plotter.renderer.actors.get("wiedergabe_text")
            txt = "" if a_ is None else " ".join((a_.GetText(i) or "") for i in range(4))
            if soll == "druck":
                check("N92 Anzeige Stellung 34 Kontaktdruck: Druck an der Berührung (nicht interpoliert)",
                      sw is not None and np.nanmax(werte) > 1.0 and "Kontakt dieses Teilschritts (gerechnet)" in txt,
                      f"max {np.nanmax(werte):.3f} MPa, {txt[:90]!r}")
            else:
                check("N92 Anzeige Stellung 34 Kontaktstatus: Punkte geschlossen/gleitend",
                      sw is not None and int(np.sum(np.nan_to_num(werte) >= 1)) > 100, f"{int(np.sum(np.nan_to_num(werte) >= 1))} Punkte")
        w.stellung_slider.setValue(len(folge0) - 1)
        pump(5)
    # N86 Filter – SI1: Spannungen und Dehnungen sind je Stellung gerechnet; eine Größe ohne Stellungswerte ist die
    # Spannungsunsicherheit
    w.result_combo.setCurrentText("Spannungsunsicherheit (MPa)")
    pump(10)
    w.zwischenbilder_check.setChecked(False)
    pump(5)
    n_aus = w.stellung_slider.maximum() + 1 if w.stellung_zeile.isVisibleTo(af) else 1
    w.zwischenbilder_check.setChecked(True)
    pump(5)
    n_an = w.stellung_slider.maximum() + 1
    check("N86 Spannungsunsicherheit: ohne Zwischenbilder nur der Lastschritt, mit Zwischenbildern alle Stellungen",
          n_aus == 1 and n_an == len(st) + 1, f"aus {n_aus}, an {n_an}")
    w.stellung_slider.setValue(5)
    pump(5)
    a_ = w.plotter.renderer.actors.get("wiedergabe_text")
    txt = "" if a_ is None else " ".join((a_.GetText(i) or "") for i in range(4))
    check("N86 interpoliertes Bild deutlich beschriftet (ZWISCHENBILD … NICHT gerechnet)", "ZWISCHENBILD" in txt
          and "NICHT gerechnet" in txt, txt[:120])
    w.zwischenbilder_check.setChecked(False)
    pump(5)
    w.result_combo.setCurrentText("Verschiebung (mm)")
    pump(10)
    n_u = w.stellung_slider.maximum() + 1
    check("N86 Verschiebung: auch ohne Zwischenbilder alle Stellungen (gerechnet)", n_u == len(st) + 1, str(n_u))
    # N95 Abspielfenster
    zeichnungen = []
    _orig = w._wg_bild

    def _merke(wg, b, render=True):
        zeichnungen.append((b["art"], b.get("j")))
        return _orig(wg, b, render)
    w._wg_bild = _merke
    w.stellung_slider.setValue(0)
    pump(5)
    w.schritt_tempo_combo.setCurrentIndex(3)
    w.schritt_abspiel_btn.click()
    pump(5)
    check("N95 Knopf „Schritte abspielen“ öffnet das Abspielfenster und spielt", af.isVisible() and w._schritt_timer.isActive()
          and af.spiel_btn.text() == "❚❚ Pause" and w.stellung_slider.isVisibleTo(af))
    t0 = time.time()
    while len(zeichnungen) < 6 and time.time() - t0 < 20:
        app.processEvents()
        time.sleep(0.01)
    af.spiel_btn.click()                                   # Pause
    pump(3)
    n_p, pos_p = len(zeichnungen), w._wg["pos"] if w._wg else None
    time.sleep(0.5)
    pump(10)
    check("N95 Pause: Zeitgeber steht, Bild bleibt (keine weiteren Bilder), Knopf „Weiter“",
          not w._schritt_timer.isActive() and len(zeichnungen) == n_p and w._wg is not None and w._wg["pos"] == pos_p
          and af.spiel_btn.text() == "▶ Weiter" and w.schritt_abspiel_btn.isChecked(), f"{n_p} → {len(zeichnungen)}")
    af.spiel_btn.click()                                   # Weiter
    t0 = time.time()
    while len(zeichnungen) < n_p + 3 and time.time() - t0 < 20:
        app.processEvents()
        time.sleep(0.01)
    check("N95 Weiter: spielt ab der Pausenstelle weiter", zeichnungen[n_p][1] == zeichnungen[n_p - 1][1] + 1,
          str(zeichnungen[n_p - 2:n_p + 2]))
    af.stopp_btn.click()
    pump(10)
    check("N95 Stopp beendet das Abspielen (Lastschritt oder Stellung steht, keine Kopie läuft)",
          not w.schritt_abspiel_btn.isChecked() and not w._schritt_timer.isActive() and af.spiel_btn.text() == "▶ Abspielen")
    # Bereich 10–20, ab Bild 1 (außerhalb) → beginnt bei 10, endet bei 20 und hält dort
    af.von.setValue(10)
    af.bis.setValue(20)
    w.stellung_slider.setValue(0)
    pump(5)
    zeichnungen.clear()
    w.schritt_abspiel_btn.click()
    t0 = time.time()
    while w.schritt_abspiel_btn.isChecked() and time.time() - t0 < 30:
        app.processEvents()
        time.sleep(0.01)
    pump(10)
    js = _ohne_wdh([j for a, j in zeichnungen if a == "stellung"])     # am Ende zeichnet der Regler Bild 20 noch einmal
    check("N95 Bereich Bild 10–20: genau diese Bilder, danach steht Bild 20", js == list(range(10, 21))
          and w.stellung_slider.value() == 19 and w._st_w is not None, f"{js[:3]}…{js[-3:]}, Regler {w.stellung_slider.value()}")
    # ab aktuellem Bild (15) im Bereich
    w.stellung_slider.setValue(14)
    pump(5)
    zeichnungen.clear()
    w.schritt_abspiel_btn.click()
    t0 = time.time()
    while w.schritt_abspiel_btn.isChecked() and time.time() - t0 < 30:
        app.processEvents()
        time.sleep(0.01)
    js = _ohne_wdh([j for a, j in zeichnungen if a == "stellung"])
    check("N95 ab dem aktuellen Bild (15) bis zum Bereichsende", js == list(range(15, 21)), str(js))
    # Endlosschleife
    af.schleife.setChecked(True)
    w.stellung_slider.setValue(9)
    pump(5)
    zeichnungen.clear()
    w.schritt_abspiel_btn.click()
    t0 = time.time()
    while len(zeichnungen) < 25 and time.time() - t0 < 30:
        app.processEvents()
        time.sleep(0.01)
    js = [j for a, j in zeichnungen if a == "stellung"]
    check("N95 Endlosschleife: nach Bild 20 wieder Bild 10", js[:12] == list(range(10, 21)) + [10] and w.schritt_abspiel_btn.isChecked(),
          str(js[:14]))
    af.schliessen()
    pump(10)
    check("N95 Fenster schließen beendet das Abspielen", not af.isVisible() and not w.schritt_abspiel_btn.isChecked()
          and not w._schritt_timer.isActive())
    w._wg_bild = _orig
    af.schleife.setChecked(False)
    af.bereich_alles()
    check("Keine Fehlermeldung während der Anzeige", not [m for m in meld if m[0] == "critical"], str(meld[:3]))
    w.close()

print(f"\n{n_pass} PASS, {n_fail} FAIL")
print("ALLE PASS" if ok else "FEHLER", flush=True)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden  # noqa: E402 – RR2: Ende ohne Absturz in ExitProcess (Exit 3221225477), wie TR3/RR1
beenden(0 if ok else 1)
