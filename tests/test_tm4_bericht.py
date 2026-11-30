# testart: gpu
"""Paket TM4, Teil C – Oberfläche, Bericht, Export, Vergleich (offscreen, wie im GUI: fem_api.Projekt = echtes MainWindow).

Fall TH7R/TH7 (freier Stab 100 × 10 × 10 mm, Temperatur 123/23 °C an den Enden, Wärmedehnung aus dem Feld):
 1. Rapid: Rechenbericht (PDF) mit Abschnitt „3.7 Temperatur“: Wärme-Randbedingungen, Bilder Temperatur und Wärmestrom,
    kleinste/größte Temperatur, Wärmebilanz; Export VTU/CSV mit Temperatur, ΔT, Wärmestromdichte.
 2. Exact (GUI-Ablauf: Schalter „Exact“, Rechnen): derselbe Bericht, VTU mit Temperaturfeldern.
 3. Vergleich Rapid ↔ Exact enthält die Temperatur (Abweichung klein gegen den Temperaturbereich).
 4. Prüfliste: ΔT je Bauteil neben Wärme-Randbedingungen → Warnung mit Handgriff „ΔT je Bauteil entfernen“.
Aufruf: venv\\Scripts\\python.exe tests\\test_tm4_bericht.py"""
import os
import re
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                  # noqa: E402
from PySide6.QtCore import QSettings, Qt                            # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox            # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                # noqa: E402
from src.fem_api import Projekt                                     # noqa: E402
from src.postprocessing import bericht as B, praezise_auswertung as PA   # noqa: E402

CASES = os.path.join(ROOT, "validation", "cases")
work = tempfile.mkdtemp(prefix="fem_tm4_bericht_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("Meldung:", a[1], str(a[2])[:200], flush=True)))
ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def warte(bed, s=300):
    t = time.time()
    while not bed() and time.time() - t < s:
        app.processEvents()
        time.sleep(0.03)
    pump()


def pdf_text(pfad):
    from PySide6.QtPdf import QPdfDocument
    d = QPdfDocument()
    d.load(pfad)
    n = d.pageCount()
    text = "\n".join(d.getAllText(i).text() for i in range(n))
    d.close()
    return n, text


WAERME_FELDER = ("Temperatur (°C)", "Temperaturänderung ΔT (K)", "Wärmestromdichte (W/m²)")

# ------------------------------------------------------------------------------------------------------------- 1 Rapid
print("== 1 Rapid: Bericht und Export", flush=True)
pr = Projekt(os.path.join(CASES, "TH7R_Stab_frei_Temperaturfeld.json"))
w = pr._w
t0 = time.perf_counter()
erg = pr.loese(aufloesung=100)
print(f"INFO Rapid gerechnet in {time.perf_counter() - t0:.1f} s", flush=True)
pdf1 = os.path.join(work, "bericht_rapid.pdf")
bi1 = os.path.join(work, "bilder_rapid")
r1 = B.erstelle(w, pdf1, bilder_ordner=bi1)
n1, t1 = pdf_text(pdf1)
check("Rapid-Bericht: Unterabschnitt „Temperatur“ in 3", bool(re.search(r"3\.\d+ Temperatur", t1)), f"{n1} Seiten")
check("Rapid-Bericht: Wärme-Randbedingungen, Bezugstemperatur und Kopplung genannt",
      "Bezugstemperatur 23" in t1 and "Wärmedehnung" in t1 and "T = 123" in t1, "")
check("Rapid-Bericht: Wärmebilanz-Tabelle (Summe zugeführt/abgeführt) und Größtwerte",
      "Summe zugeführt" in t1 and "Summe abgeführt" in t1 and "Größte Temperatur" in t1 and "Kleinste Temperatur" in t1, "")
check("Rapid-Bericht: Bilder Temperatur und Wärmestromdichte (PNG)", os.path.isfile(os.path.join(bi1, "erg_temp.png"))
      and os.path.isfile(os.path.join(bi1, "erg_waerme.png")), str(sorted(os.listdir(bi1))[:12]))
d = B.sammle(w)["waerme"]
check("Berichtsdaten: T_max 123 °C an x = 0, T_min 23 °C an x = 100 (±0,5 K)",
      d is not None and abs(d["t_max"]["wert"] - 123.0) < 0.5 and abs(d["t_min"]["wert"] - 23.0) < 0.5
      and abs(d["bezug"] - 23.0) < 1e-9, f"{d['t_max']['wert']:.3f} / {d['t_min']['wert']:.3f}" if d else "keine Daten")
# Export: VTU/CSV mit Temperatur, ΔT, Wärmestromdichte
grid, namen = w._export_grid()
check("Export Rapid (VTU): Temperatur, ΔT und Wärmestromdichte mit Anzeigenamen", all(n_ in namen for n_ in WAERME_FELDER), str(namen[-12:]))
from src.postprocessing.export import export_csv                    # noqa: E402
pcsv = os.path.join(work, "rapid.csv")
n = export_csv(grid, list(WAERME_FELDER), pcsv)
kopf = open(pcsv, encoding="utf-8-sig").readline().strip()
check("Export Rapid (CSV): Spalten Temperatur, ΔT, Wärmestromdichte", n > 0 and all(f in kopf for f in WAERME_FELDER), kopf)
T_rapid = np.asarray(grid.point_data["Temperatur (°C)"], float)
check("Export: Temperatur im Bereich 23 … 123 °C", T_rapid.min() > 22.0 and T_rapid.max() < 124.0, f"{T_rapid.min():.2f} … {T_rapid.max():.2f}")

# ------------------------------------------------------------------------------------------------------------- 2 Exact
print("== 2 Exact: Bericht, Export und Vergleich", flush=True)
QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
pump(10)
w.praezise_einst.update(feinheit="Mittel", stufe=3, fhg_max=100_000, threads=3)
t0 = time.perf_counter()
QTest.mouseClick(w.solve_btn, Qt.LeftButton)
warte(lambda: not w._praezise_laeuft, 600)
check("Exact gerechnet (Ergebnis vorhanden)", w.praezise_ergebnis is not None, f"{time.perf_counter() - t0:.1f} s")
f_ex = w.praezise_ergebnis.lastfall().felder
check("Exact-Ergebnis enthält Temperatur und Wärmebilanz, Mechanik (nicht nur Wärme)",
      "nodal_temperature" in f_ex and "waermebilanz" in f_ex and not f_ex.get("nur_waerme"), "")
pdf2 = os.path.join(work, "bericht_exact.pdf")
bi2 = os.path.join(work, "bilder_exact")
r2 = B.erstelle_praezise(w, pdf2, bilder_ordner=bi2)
n2, t2 = pdf_text(pdf2)
check("Exact-Bericht: Unterabschnitt „Temperatur“ mit Bilanz, Größtwerten und Bezugstemperatur",
      bool(re.search(r"3\.\d+ Temperatur", t2)) and "Summe zugeführt" in t2 and "Größte Temperatur" in t2 and "Bezugstemperatur 23" in t2, f"{n2} Seiten")
check("Exact-Bericht: Bilder Temperatur und Wärmestromdichte (PNG)", os.path.isfile(os.path.join(bi2, "erg_temp.png"))
      and os.path.isfile(os.path.join(bi2, "erg_waerme.png")), "")
d2 = B.sammle(w)["waerme"]
check("Exact-Berichtsdaten: T_max 123 °C, T_min 23 °C (±0,5 K)",
      d2 is not None and abs(d2["t_max"]["wert"] - 123.0) < 0.5 and abs(d2["t_min"]["wert"] - 23.0) < 0.5, str(d2 and d2["t_max"]))
pvtu = os.path.join(work, "exact.vtu")
namen = PA.export_vtu(w.praezise_ergebnis, pvtu, w._praezise_lf, w._praezise_schritt)
check("Export Exact (VTU): Temperatur, ΔT und Wärmestromdichte", all(n_ in namen for n_ in WAERME_FELDER), str(namen[-8:]))
import pyvista as pv                                                # noqa: E402
g = pv.read(pvtu)
Tx = np.asarray(g.point_data["Temperatur (°C)"], float)
check("VTU gelesen: Temperatur 23 … 123 °C", abs(Tx.min() - 23.0) < 0.5 and abs(Tx.max() - 123.0) < 0.5, f"{Tx.min():.2f} … {Tx.max():.2f}")
pcsv2 = os.path.join(work, "exact.csv")
from src.postprocessing.export import export_csv as ecsv           # noqa: E402
n = ecsv(PA.gitter(w.praezise_ergebnis, w._praezise_lf, w._praezise_schritt, mit_teil=False), list(WAERME_FELDER), pcsv2)
check("Export Exact (CSV): Spalten Temperatur, ΔT, Wärmestromdichte", n > 0
      and all(f in open(pcsv2, encoding="utf-8-sig").readline() for f in WAERME_FELDER), "")

gg, grund = w.praezise_gegenueberstellung()
check("Vergleich Rapid ↔ Exact möglich", gg is not None, grund)
if gg is not None:
    gr = gg.groessen()
    check("Vergleich enthält Temperatur und Temperaturänderung", "Temperatur (°C)" in gr and "Temperaturänderung ΔT (K)" in gr, str(gr))
    v = gg.ergebnis("Temperatur (°C)")
    check("Vergleich Temperatur: RMS-Abweichung Rapid ↔ Exact < 1 % des Bereichs (100 K)", v["n"] > 0 and v["rms"] < 1.0,
          f"RMS {v['rms']:.3f} K, größter Rapid {v['max_schnell'][0]:.2f}, Exact {v['max_praezise'][0]:.2f} °C")

# ------------------------------------------------------------------------------------------------------------- 4 Prüfliste
print("== 3 Prüfliste: ΔT je Bauteil neben Wärme-Randbedingungen", flush=True)
QTest.mouseClick(w.modus_schnell_btn, Qt.LeftButton) if hasattr(w, "modus_schnell_btn") else None
pump(6)
pl0 = w._pruefpunkte()
check("ohne ΔT je Bauteil: keine Warnung dazu", not any("zugleich eine Temperatur berechnet" in p.text for p in pl0), "")
w.setze_bauteil_temperatur(0, 50.0)
pl = w._pruefpunkte()
hit = [p for p in pl if "zugleich eine Temperatur berechnet" in p.text]
check("ΔT = 50 K und Wärme-Randbedingungen: Warnung „es gilt nur die berechnete Verteilung“",
      len(hit) == 1 and hit[0].stufe == "warnung" and "nicht berücksichtigt" in hit[0].text, hit[0].text[:100] if hit else "fehlt")
check("Handgriff „ΔT je Bauteil entfernen“", bool(hit) and hit[0].beheben and hit[0].beheben[0] == "ΔT je Bauteil entfernen", "")
if hit:
    hit[0].beheben[1]()
    pump(6)
    check("Handgriff entfernt ΔT, Warnung verschwindet", not any(b.get("type") == "temperature" for b in w.bcs)
          and not any("zugleich eine Temperatur berechnet" in p.text for p in w._pruefpunkte()), "")

check("mit α im Werkstoff: keine Warnung wegen fehlender Wärmedehnzahl", not any("keine Wärmedehnzahl" in p.text for p in w._pruefpunkte()), "")
w.material = {k: v for k, v in w.material.items() if k != "alpha"}
if getattr(w, "part_materials", None):
    w.part_materials = {k: {kk: vv for kk, vv in v.items() if kk != "alpha"} for k, v in w.part_materials.items()}
pl_a = [p for p in w._pruefpunkte() if "keine Wärmedehnzahl" in p.text]
check("Werkstoff ohne α bei Wärme-Randbedingungen und Lagern: Warnung vor der Rechnung mit Handgriff „Werkstoff öffnen“",
      len(pl_a) == 1 and pl_a[0].stufe == "warnung" and pl_a[0].beheben and pl_a[0].beheben[0] == "Werkstoff öffnen",
      pl_a[0].text[:90] if pl_a else "fehlt")

pr.schliessen()
print(f"\nGesamt {time.perf_counter() - T_START:.0f} s", flush=True)
print("ERGEBNIS:", "alle bestanden" if ok else "FEHLER", flush=True)
sys.exit(0 if ok else 1)
