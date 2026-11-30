"""UB2 (N136/N142/N153): Beispiel Schnapphaken überarbeiten – Streckgrenzen PA6/Stahl eintragen, Kontaktflächen von Hand
(= Vorschlag bei Suchabstand 5 mm, dann entfällt die Prüflisten-Warnung „Suchabstand sehr groß“), Rapid (und mit --exact auch Exact)
neu rechnen und die Ergebnisse ins Beispiel zurückschreiben.

    venv\\Scripts\\python.exe tests\\beispiel_schnapphaken_ub2.py [--exact] [--uebernehmen]

Ohne --uebernehmen bleibt das Beispiel im Repository unverändert (Arbeitsordner wird ausgegeben).
Ohne --exact wird nur Rapid gerechnet (≈ 40 s); die Prüfliste wird vorher und nachher in beiden Modi gedruckt."""
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
from PySide6.QtCore import QSettings, Qt                                                     # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: print("Meldung:", a[1], str(a[2])[:300], flush=True)))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
import src.main as M                                                                         # noqa: E402
from ablauf import bedienung as B                                                            # noqa: E402

NAME = "Schnapphaken"
QUELLE = os.path.join(ROOT, "beispiele", "schnapphaken")
work = tempfile.mkdtemp(prefix="fem_sh_ub2_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
M.MainWindow._autosave_path = lambda self: os.path.join(work, "autosave.json")
B.installiere()
ziel = os.path.join(work, NAME)
shutil.copytree(QUELLE, ziel)
for alt in ("varianten",):                                   # alte Rechnungen werden neu geschrieben
    shutil.rmtree(os.path.join(ziel, alt), ignore_errors=True)
shutil.rmtree(os.path.join(ziel, NAME + "_praezise"), ignore_errors=True)

with open(os.path.join(ziel, NAME + ".json"), encoding="utf-8") as f:
    p = json.load(f)
STRECKGRENZE = {"0": 50.0, "1": 235.0}                       # Werkstoffliste: PA6 (Polyamid 6) Re 50, Baustahl (S235JR) Re 235 MPa
for k, re_ in STRECKGRENZE.items():
    p["part_materials"][k]["Re"] = re_
p["material"]["Re"] = STRECKGRENZE["0"]
with open(os.path.join(ziel, NAME + ".json"), "w", encoding="utf-8") as f:
    json.dump(p, f, indent=1, ensure_ascii=False)

w = M.MainWindow()
w.resize(1500, 900)
w.show()
B.verarbeite(5)
B.datei_vorgeben(os.path.join(ziel, NAME + ".json"))
w.load_btn.click()
B.verarbeite(8)


def pruefliste(titel):
    for modus in ("schnell", "praezise"):
        w.modus = modus
        pk = w._pruefpunkte_kontakt()
        print(f"Prüfliste {titel} {modus}:", [(q.art if hasattr(q, "art") else "?", str(getattr(q, "text", q))[:90]) for q in pk], flush=True)
    w.modus = "schnell"


pruefliste("vorher")
c = w.contacts[0]
fa, fb, _ = w._kontaktflaechen(c)
c["faces_a"] = [h for _f, h in fa]
c["faces_b"] = [h for _f, h in fb]
print(f"Kontaktflächen von Hand: {len(c['faces_a'])} + {len(c['faces_b'])} (Suchabstand {c['search']} mm)", flush=True)
pruefliste("nachher")

t0 = time.perf_counter()
w.on_solve()
B.verarbeite(20)
B.warte(lambda: getattr(w, "computed_displacements", None) is not None and not getattr(w, "_solving", False), 1800)
zeit_rapid = time.perf_counter() - t0
r = w.computed_results
sr = r.get("support_reactions") or []
F = np.asarray(sr[0]["force"], float)
summ = ((r.get("contact") or {}).get("summary") or [{}])[0]
fn, fr = float(summ.get("normal_force", np.nan)), float(summ.get("friction_force", np.nan))
print(f"RAPID {zeit_rapid:.1f} s  R=({F[0]:.3f},{F[1]:.3f},{F[2]:.3f}) N  F_n {fn:.3f}  F_R {fr:.3f}  F_R/F_n {fr / fn:.4f}  "
      f"R_x/R_z {F[0] / F[2]:.4f}  vm_max {float(np.nanmax(np.asarray(r['nodal_stress_vm'], float))):.2f} MPa  "
      f"geschlossen {float(summ.get('closed_area', np.nan)):.2f} mm²", flush=True)
print("Sicherheit:", [(k, str(v)[:80]) for k, v in (r.get("strength") or {}).items()][:4] if isinstance(r.get("strength"), dict) else "?", flush=True)
vid = w.on_save_snapshot("Schnapphaken – Rapid")
print("Variante Rapid:", vid, flush=True)
if "--exact" in sys.argv:
    QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
    B.verarbeite(10)
    t0 = time.perf_counter()
    QTest.mouseClick(w.solve_btn, Qt.LeftButton)
    B.warte(lambda: not w._praezise_laeuft, 5400)
    print(f"EXACT {time.perf_counter() - t0:.1f} s, Ergebnis: {w.praezise_ergebnis is not None}", flush=True)
    w.on_save_snapshot("Schnapphaken – Exact")
w.save_project_files(direkt=True)
print("ARBEITSORDNER:", ziel, flush=True)
sys.stdout.flush()
os._exit(0)
