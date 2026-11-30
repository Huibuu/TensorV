# testart: gpu
"""Paket KB1 (Runde P Teil 1e, Doku 59 N19/N27): Kontakte in der Baugruppe – Rechnung. Aufruf:
    venv\\Scripts\\python.exe tests\\test_kb1.py        (~1 min, GPU; Rechenweg wie im GUI, tests/gui_like.py)

  A  Bausteine: Kontaktergebnis auf definierte Kontakte beschränken (N27), Meldungstexte, Vorprüfung „Kontaktfläche?“
  B  Testbaugruppen (tests/messung_kb1.py): Stab Ø8 quer durch einen Block ohne Bohrung (Verbund) und zwei Quader mit
     Spalt/Überdeckung −2 … +2 Voxel (Verbund): kein Loch im Ergebnis (N19), Kontakt hat Punkte, Spannung ±5 % gegen
     passende Flächen, Verschiebung plausibel (vorher: 0 Kontaktpunkte, Bauteil hing an den Stabilisierungsfedern,
     3000–4400 mm Verschiebung; Stab: 7938 Flächenpunkte ohne Ergebnis).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
import pyvista as pv                                                                         # noqa: E402

ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


# ------------------------------------------------------------------------------------------------ Teil A
from src.physics.contact import kontaktergebnis_filtern, kontakt_texte, kontakt_vorpruefung    # noqa: E402
from src.geometry.voxelizer import ueberschneidung_texte, UEBERSCHNEIDUNG_KEY                  # noqa: E402

res = {"contact": {"slave_part": np.array([0, 0, 2, 2]), "master_part": np.array([1, 1, 3, 3]),
                   "pressure": np.array([1.0, 2.0, 15700.0, 9.0]), "slave_points": np.zeros((4, 3)),
                   "master_points": np.zeros((4, 3)), "gap": np.zeros(4)}}
weg = kontaktergebnis_filtern(res, [{"part_a": 1, "part_b": 0, "type": "bonded"}])
check("A1 N27: Kontaktdruck eines gelöschten Kontakts fällt aus dem Ergebnis", weg == 2
      and res["contact"]["pressure"].tolist() == [1.0, 2.0], f"{weg} entfernt, Rest {res['contact']['pressure'].tolist()}")
check("A2 N27: Kontakt in anderer Reihenfolge (B/A) bleibt", len(res["contact"]["slave_part"]) == 2)
t = kontakt_texte([{"index": 0, "type": "bonded", "n_points": 0, "search": 2.053}],
                  [{"part_a": 3, "part_b": 5, "_namen": ["antriebsstange", "Baugr: stange"]}])
check("A3 Kontakt ohne Fläche: Warnung mit Bauteilnamen", len(t) == 1 and t[0][0] == "warnung"
      and "antriebsstange" in t[0][2] and "Baugr: stange" in t[0][2], t[0][2][:90] if t else "")
g = pv.ImageData(dimensions=(2, 2, 2)).cast_to_unstructured_grid()
g.field_data[UEBERSCHNEIDUNG_KEY] = np.array([[3, 4, 100, 1.0, 2.0, 3.0]])
tv = ueberschneidung_texte(g, 1.0, [{"part_a": 4, "part_b": 3, "type": "bonded"}], ["a", "b", "c", "Block", "Stab"])
tw = ueberschneidung_texte(g, 1.0, [], ["a", "b", "c", "Block", "Stab"])
check("A4 Durchdringung mit Verbund: Hinweis mit Namen; ohne Kontakt: Warnung",
      tv and tv[0][0] == "hinweis" and "Block und Stab" in tv[0][2] and tw and tw[0][0] == "warnung")
q1 = pv.Box((0, 20, 0, 20, 0, 20)).triangulate()
q2 = pv.Box((0, 20, 0, 20, 20.5, 40.5)).triangulate()
q3 = pv.Box((0, 20, 0, 20, 30, 50)).triangulate()
st = pv.Cylinder(center=(10, 10, 10), direction=(0, 1, 0), radius=4, height=60, resolution=48).triangulate()
r_pass = kontakt_vorpruefung([q1, pv.Box((0, 20, 0, 20, 20, 40)).triangulate()], {"part_a": 0, "part_b": 1}, 1.0)
r_vers = kontakt_vorpruefung([q1, q2], {"part_a": 0, "part_b": 1, "search": 0.2}, 1.0)
r_weit = kontakt_vorpruefung([q1, q3], {"part_a": 0, "part_b": 1, "search": 0.2}, 1.0)
r_tief = kontakt_vorpruefung([q1, st], {"part_a": 0, "part_b": 1, "search": 0.2}, 1.0)
check("A5 Vorprüfung: passend / Versatz 0,5 mm / 10 mm weit weg / Stab im Block",
      (r_pass["art"], r_vers["art"], r_weit["art"], r_tief["art"]) == ("passt", "versatz", "keine", "durchdringung"),
      f"{r_pass['art']}, {r_vers['art']} ({r_vers['abstand']:.2f} mm), {r_weit['art']}, {r_tief['art']}")

# ------------------------------------------------------------------------------------------------ Teil B
import messung_kb1 as MK                                                                     # noqa: E402

s = MK.fall_stange()
check("B1 N19 Stab durch Block (Verbund): kein Loch im Ergebnis", s["nan"] == 0, f"{s['nan']} Punkte ohne Ergebnis")
check("B2 Stab hängt am Block (Verschiebung < 0,1 mm, vorher 4463 mm)", s["umax"] < 0.1, f"{s['umax']:.4f} mm")
ref = MK.fall_versatz(0.0)
for dv in (-2.0, -1.0, -0.5, 0.5, 1.0, 2.0):
    r = MK.fall_versatz(dv)
    abw = (r["vm_max"] / ref["vm_max"] - 1.0) * 100.0
    check(f"B3 Verbund mit Versatz {dv:+.1f} Voxel: kein Loch, σ_vM max ±5 % gegen passende Flächen",
          r["nan"] == 0 and abs(abw) <= 5.0, f"{r['vm_max']:.2f} gegen {ref['vm_max']:.2f} MPa ({abw:+.2f} %), {r['nan']} NaN")
    check(f"B4 Versatz {dv:+.1f} Voxel: oberer Block verbunden (u_max < 2 × passend)", r["umax"] < 2.0 * ref["umax"],
          f"{r['umax']:.5f} gegen {ref['umax']:.5f} mm")

# ------------------------------------------------------------------------------------------------ Teil C (Oberfläche)
# Anwender: „Gelöschte Kontakte sollten gelöscht und vergessen sein“ – drei Quader übereinander (zwei Kontakte),
# einen löschen, automatische Erkennung (wie beim Hinzufügen eines Bauteils) und „Kontakte erkennen“: bleibt gelöscht;
# Speichern/Laden behält das; von Hand angelegt kommt er wieder.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import tempfile                                                                              # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                                      # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from build123d import Align, Box, Compound, Pos, export_step                                 # noqa: E402
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, **k: QMessageBox.Ok))
d_ = tempfile.mkdtemp(prefix="fem_kb1_c_")
stp = os.path.join(d_, "drei.step")
A_ = (Align.CENTER, Align.CENTER, Align.MIN)
export_step(Compound(children=[Box(20, 20, 10, align=A_), Pos(0, 0, 10) * Box(20, 20, 10, align=A_),
                               Pos(0, 0, 20) * Box(20, 20, 10, align=A_)]), stp)
w = M.MainWindow()
w.on_import_cad(stp)
app.processEvents()
paare = sorted(tuple(sorted((c["part_a"], c["part_b"]))) for c in w.contacts)
check("C1 drei Quader: zwei Kontakte erkannt", len(paare) == 2, str(paare))
weg_paar = paare[0]
w._delete_contact(0)
w._detect_contacts(report=False)
w._detect_contacts(report=True)
jetzt = sorted(tuple(sorted((c["part_a"], c["part_b"]))) for c in w.contacts)
check("C2 gelöschter Kontakt kommt bei der automatischen Erkennung nicht wieder", weg_paar not in jetzt and len(jetzt) == 1,
      str(jetzt))
daten = w._collect_project_data(stp)
check("C3 Projekt merkt die gelöschten Kontakte", daten.get("geloeschte_kontakte") == [list(weg_paar)],
      str(daten.get("geloeschte_kontakte")))
w._geloeschte_kontakte.discard(weg_paar)                     # wie „Kontakt anlegen“ von Hand
w._detect_contacts(report=False)
check("C4 von Hand freigegeben: Erkennung legt ihn wieder an", len(w.contacts) == 2)

print(f"{sum(ERG)}/{len(ERG)} PASS", flush=True)
print("ALLE PASS" if all(ERG) else "FEHLER", flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if all(ERG) else 1)
