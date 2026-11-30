# testart: gpu
"""Paket EA1 (v5.3.78, Runde P Teil 2 Welle 2): Ergebnisanzeige (Befunde N75/N93, N76, N67/N72, N94).

1. N75/N93: Kräftebilanz 0 N gegen 0 N zeigt keine Prozentzahl („keine mechanische Last“), eine Funktion für Fenster, Bericht,
   Rapid und Exact; ein echter Lastfall (Kragbalken) bleibt unverändert (Abweichung als Zahl).
2. N76: Gesamturteil der Ergebniskarte: überschrittene Werkstoff-Temperaturgrenze → nie „ausreichend sicher“; Bauteile ohne
   Streckgrenze stehen als „nicht bewertet“ da. Kühlkörper (Wärme, Rapid, Quelle 10 W).
3. N67/N72: Karte nennt den Knotenwert mit dem Satz zum Fähnchen (Oberflächenwert); Hinweis zur Werkstoffgrenze nennt das Bauteil
   statt „Ergebnisbaum, Wärmebilanz“.
4. N94: Wechsel in den Modus Rapid entfernt das Fortschrittsfeld des Exact-Laufs („Fertig – … Freiheitsgrade“).
Aufruf: venv/Scripts/python.exe tests/test_ea1.py"""
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden                                      # noqa: E402 – RR1: Ende ohne Absturz in ExitProcess (Exit 3221225477)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)
import numpy as np

import src.main as M
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge
from src.postprocessing.bericht import kraeftebilanz
from src.ui.ergebnis_karte import gesamturteil, karte_zeilen

OUT = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(OUT, exist_ok=True)
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def pump(n=8):
    for _ in range(n):
        app.processEvents()


meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
QDialog.exec = lambda self: QDialog.Accepted


def beispiel(name, datei):
    tmp = tempfile.mkdtemp(prefix="ea1_")
    ziel = os.path.join(tmp, name)
    shutil.copytree(os.path.join(ROOT, "beispiele", name), ziel)
    w = M.MainWindow()
    w.resize(1600, 950)
    w._show_error_dialog = lambda titel, kurz, details="": meldungen.append(("critical", titel, kurz))
    w._restoring_autosave = True
    w.load_project_file(os.path.join(ziel, datei))
    w._restoring_autosave = False
    w.project_file = None
    w.setWindowModified(False)
    pump(10)
    return w


def baumtexte(w, mit_tooltip=False):
    out = []

    def rek(it):
        out.append(it.text())
        if mit_tooltip and it.toolTip():
            out.append(it.toolTip())
        for r in range(it.rowCount()):
            rek(it.child(r))
    for r in range(w.eval_model.rowCount()):
        rek(w.eval_model.item(r))
    return out


# ---------------------------------------------------------------------------------------------- 1) Funktionen ohne Rechnung
print("== 1 Kräftebilanz und Gesamturteil (Funktionen)", flush=True)
null = {"support_reactions": [{"force": (0.0, 0.0, 0.0)}], "applied_load": np.zeros(3)}
b0 = kraeftebilanz(null)
check("N75: 0 N gegen 0 N → keine Last, keine Prozentzahl", b0["keine_last"] and not np.isfinite(b0["abweichung_pct"]), str(b0["abweichung_pct"]))
klein = {"support_reactions": [{"force": (0.0, 0.0, 0.0)}], "applied_load": np.array([0.0, 0.0, 2e-3])}
b1 = kraeftebilanz(klein)
check("N93: 0,002 N gegen 0 N (Anzeige „0,0 N“) → keine Last (vorher 100,00 %)", b1["keine_last"] and not np.isfinite(b1["abweichung_pct"]))
echt = {"support_reactions": [{"force": (0.0, 0.0, -1000.0)}], "applied_load": np.array([0.0, 0.0, 1000.0])}
b2 = kraeftebilanz(echt)
check("Echter Lastfall 1000 N gegen −1000 N: Abweichung 0 %, nicht „keine Last“", not b2["keine_last"] and abs(b2["abweichung_pct"]) < 1e-9)
echt2 = {"support_reactions": [{"force": (0.0, 0.0, -990.0)}], "applied_load": np.array([0.0, 0.0, 1000.0])}
check("Echter Lastfall mit 1 % Rest: 1,00 %", abs(kraeftebilanz(echt2)["abweichung_pct"] - 1.0) < 1e-9)

gr = [{"bauteil": "Leistungsbaustein", "t_max": 265.3, "t_max_zul": 70.0}]
check("N76: Grenze überschritten, Kühlkörper grün → rot, nicht „ausreichend sicher“",
      gesamturteil("gruen", gr, ["Leistungsbaustein"])[0] == "rot" and "ausreichend" not in gesamturteil("gruen", gr)[1])
check("N76: nur Temperaturgrenze (ohne Streckgrenze im Modell) → rot", gesamturteil(None, gr)[0] == "rot")
check("N76: Streckgrenze UND Temperatur überschritten → beide genannt", "Streckgrenze und Werkstoffgrenze" in gesamturteil("rot", gr)[1])
st, kopf = gesamturteil("gruen", [], ["Leistungsbaustein"])
check("N76: grün, aber ein Bauteil ohne Streckgrenze → „nicht bewertet“ im Kopf", st == "gruen" and "nicht bewertet: Leistungsbaustein" in kopf, kopf)
check("N76: alles bewertet, keine Grenze → unverändert „ausreichend sicher“", gesamturteil("gruen", [], [])[1] == "ausreichend sicher")
check("N76: nichts hinterlegt → unverändert grau", gesamturteil(None, [], ["A"])[0] is None)
kopf2, z2 = karte_zeilen("94,15 MPa", 1.5, "Kühlkörper", "0,1 mm", 3.0, "gruen", grenzen=gr, nicht_bewertet=["Leistungsbaustein"])
check("N67/N72: Karte nennt Grenzbauteil und den Satz zum Fähnchen (Knotenwert / Oberflächenwert)",
      any("Leistungsbaustein" in z and "70,0 °C" in z for z in z2) and "Oberflächenwert" in z2[0], " | ".join(z2))

# ---------------------------------------------------------------------------------------------- 2) Kühlkörper Rapid, Wärme
print("== 2 Kühlkörper Rapid, Wärme (ca. 10–20 s)", flush=True)
w = beispiel("kuehlkoerper", "Kuehlkoerper.json")
w.show()
w.setze_bauteil_quelle(1, 10.0)
m1 = dict(w._part_material(1))                              # wie im Nutzerfund N76: Baustein mit Werkstoffgrenze 70 °C, ohne Streckgrenze
m1["t_max"] = 70.0
m1["Re"] = None
w.part_materials[1] = m1
t0 = time.perf_counter()
w.on_voxelize()
w.on_solve()
pump(15)
dt = time.perf_counter() - t0
r = w.computed_results or {}
wb = r.get("waermebilanz") or {}
check("Kühlkörper gerechnet, Werkstoffgrenze überschritten (Voraussetzung)", bool(wb.get("grenzen")), f"{dt:.1f} s, Grenzen {len(wb.get('grenzen') or [])}")
w.set_reiter(5)
pump(10)
txt = baumtexte(w)
bil = [t for t in txt if t.startswith("Kräftebilanz")]
check("N75: Ergebnisbaum nennt „keine mechanische Last“ und keine Prozentzahl", bil and all("keine mechanische Last" in t and "%" not in t for t in bil), str(bil))
karte = w.eval_model.item(0)
kopf_t = karte.text() if karte is not None else ""
check("N76: Kopf der Ergebniskarte nicht grün „ausreichend sicher“, nennt die Werkstoffgrenze",
      "ausreichend sicher" not in kopf_t and "Werkstoffgrenze" in kopf_t, kopf_t)
farbe = karte.foreground().color().name() if karte is not None else ""
check("N76: Kopf der Karte rot", farbe.lower() == "#d6372f", farbe)
hinweise = " ".join(t for t in baumtexte(w, True) if "Werkstoffgrenze überschritten:" in t)
check("N72: Hinweis zur Werkstoffgrenze nennt das Bauteil, nicht „Ergebnisbaum, Wärmebilanz“ als Ort",
      hinweise and "Ort: Ergebnisbaum" not in hinweise and "am Bauteil" in hinweise, hinweise[:200])
try:
    w.grab().save(os.path.join(OUT, "EA1_kuehlkoerper_nachher.png"))
except Exception:                                          # noqa: BLE001
    pass
from src.postprocessing import bericht as B
dat = {}
try:
    sam = B.sammle_daten(w) if hasattr(B, "sammle_daten") else None
except Exception as e:                                     # noqa: BLE001
    sam = None
    print("Bericht-Sammeln nicht prüfbar:", e)

# ---------------------------------------------------------------------------------------------- 3) Modus-Wechsel (N94)
print("== 3 Exact-Fortschrittsfeld unter Rapid-Ergebnis (N94)", flush=True)
p = w._praezise_panel("Exact Rechnung")
p.beenden(True, "8 631 Freiheitsgrade")
pump(4)
check("Vorher: Fortschrittsfeld „Fertig – 8 631 Freiheitsgrade“ steht", w._praezise_fenster is p and "Fertig" in p.phase_label.text())
w.set_modus("praezise")
pump(6)
w.set_modus("schnell")
pump(8)
check("N94: Wechsel in den Modus Rapid entfernt das Fortschrittsfeld des Exact-Laufs", w._praezise_fenster is None)
w.close()

# ---------------------------------------------------------------------------------------------- 4) Kragbalken unverändert
print("== 4 Kragbalken Rapid unverändert (ca. 10 s)", flush=True)
w = beispiel("kragbalken", "Kragbalken.json")
w.show()
w.on_voxelize()
w.on_solve()
pump(15)
r = w.computed_results or {}
bil = kraeftebilanz(r)
check("Kragbalken: Last da, Abweichung als Zahl unter 1 %", not bil["keine_last"] and np.isfinite(bil["abweichung_pct"]) and bil["abweichung_pct"] < 1.0,
      f"aufgebracht {bil['na']:.1f} N, Reaktion {bil['nr']:.1f} N, Abweichung {bil['abweichung_pct']:.3f} %")
w.set_reiter(5)
pump(10)
txt = baumtexte(w)
bt = [t for t in txt if t.startswith("Kräftebilanz")]
check("Kragbalken: Baumzeile mit Prozent wie bisher", bt and "Abweichung" in bt[0] and "%" in bt[0] and "keine mechanische" not in bt[0], str(bt))
karte = w.eval_model.item(0)
check("Kragbalken: Ampel unverändert (grün/gelb/rot nach Sicherheit, nie Werkstoffgrenze-Text)",
      karte is not None and "Werkstoffgrenze" not in karte.text() and "nicht bewertet" not in karte.text(), karte.text() if karte else "")
try:
    w.grab().save(os.path.join(OUT, "EA1_kragbalken_nachher.png"))
except Exception:                                          # noqa: BLE001
    pass
w.close()

print(f"\nEA1: {'ALLE BESTANDEN' if ok else 'FEHLER'}", flush=True)
beenden(0 if ok else 1)
