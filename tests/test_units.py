# testart: gpu
"""Einheitensystem der Oberfläche (F16, v4.2.27). Aufruf: venv\\Scripts\\python.exe tests\\test_units.py

Geprüft: Modul src/units.py (Umrechnung, Rundung, Beschriftung, Ergebnisnamen), Eingabewege (Lastart, Punkt/Moment,
Bettung, Gelenk, Material, Lastfalltabelle) in beiden Systemen mit Rundlauf nach INTERN (mm, N, MPa, Nm), Beschriftung der
Randbedingungen im Baum, Projekt speichern → laden in beiden Systemen, altes Projekt ohne „units“ = Standard, und ein
echtes (kleines) Ergebnis im Meter-System: Farbskala/Ergebnisart in GPa und m, interne Felder unverändert.
"""
import os
import sys
import json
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


from src import units as UN                                              # noqa: E402

METER = {"laenge": "m", "kraft": "kN", "spannung": "GPa", "moment": "Nm"}

# ---------------------------------------------------------------------------------------------- 1) Modul
UN.zuruecksetzen()
check("Standard: mm, N, MPa, Nm", UN.aktuell() == UN.STANDARD and UN.ist_standard())
check("Standard: alle Faktoren 1", all(UN.faktor(a) == 1.0 for a in ("L", "F", "S", "M", "A", "V", "C", "D", "W", "Mn")))
check("Standard: Einheiten wie bisher", [UN.einheit(a) for a in ("L", "F", "S", "M", "A", "V", "C", "E", "D", "Mn")]
      == ["mm", "N", "MPa", "Nm", "mm²", "mm³", "N/mm³", "Nmm", "g/cm³", "Nmm"])
check("Standard: Eingabe unverändert", UN.intern(0.1 + 0.2, "F") == 0.1 + 0.2 and UN.zahl_lesen("1,5", "L") == 1.5)
UN.setze(METER)
check("Meter-System gesetzt", UN.aktuell() == METER and not UN.ist_standard())
check("Faktoren", UN.faktor("L") == 1e-3 and UN.faktor("F") == 1e-3 and UN.faktor("S") == 1e-3 and UN.faktor("A") == 1e-6
      and abs(UN.faktor("C") - 1e6) < 1e-6 and UN.faktor("D") == 1000.0, f"{UN.faktor('C')}")
check("Einheiten abgeleitet", UN.einheit("A") == "m²" and UN.einheit("C") == "kN/m³" and UN.einheit("E") == "kN·m"
      and UN.einheit("D") == "kg/m³" and UN.einheit("Mn") == "Nm")
check("Rundlauf ohne Rundungsreste", all(UN.intern(UN.anzeige(v, a), a) == v for v in (0.1, 5.0, 210000.0, 7.85, 1234.5678)
                                         for a in ("L", "F", "S", "M", "C", "D")))
check("5 kN → genau 5000 N", UN.zahl_lesen("5", "F") == 5000.0 and UN.zahl_lesen("0,3", "F") == 300.0
      and UN.zahl_lesen("0,0035", "L") == 3.5)
check("Text aus Vorlage", UN.text("Punkt ({L}), E ({S}), c ({C})") == "Punkt (m), E (GPa), c (kN/m³)")
check("Ergebnisname", UN.feld_anzeigename("Spannung Von-Mises (MPa)") == "Spannung Von-Mises (GPa)"
      and UN.feld_anzeigename("Verschiebung X (mm)") == "Verschiebung X (m)"
      and UN.feld_anzeigename("Dehnung XX (%)") == "Dehnung XX (%)" and UN.feld_faktor("Dehnung XX (%)") == 1.0
      and UN.feld_faktor("Kontaktspalt (mm)") == 1e-3 and UN.feld_einheit("Hauptspannung S1 (MPa)") == "GPa"
      and UN.feld_einheit("Auslastung (%)") == "%")
UN.setze({"laenge": "mm", "kraft": "kN", "spannung": "MPa", "moment": "Nmm"})
check("Moment Nmm: Faktor 1000, Reaktionsmoment (intern Nmm) 1", UN.faktor("M") == 1000.0 and UN.faktor("Mn") == 1.0
      and UN.einheit("Mn") == "Nmm")
check("Unbekanntes wird Standard", UN.setze({"laenge": "km", "kraft": "N"}) and UN.aktuell() == UN.STANDARD)
check("Projekt: fehlender Eintrag = Standard", (UN.setze(METER), UN.aus_projekt(None))[1] and UN.ist_standard())
check("Projekt: Eintrag laden", UN.aus_projekt({"laenge": "m", "kraft": "kN", "spannung": "GPa", "moment": "Nm"})
      and UN.aktuell() == METER and UN.fuer_projekt() == METER)
UN.zuruecksetzen()

# ---------------------------------------------------------------------------------------------- 2) Oberfläche
from PySide6.QtWidgets import (QApplication, QFileDialog, QMessageBox, QLineEdit, QCheckBox, QDoubleSpinBox,  # noqa: E402
                               QPushButton, QDialog, QLabel)
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
from src.geometry.importer import face_to_polydata                      # noqa: E402

work = tempfile.mkdtemp(prefix="fem_units_")
dialog_answers = {}
messages = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dialog_answers["save"], ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (dialog_answers["open"], ""))
QMessageBox.exec = lambda self: 0
QMessageBox.clickedButton = lambda self: [b for b in self.buttons() if b.text().startswith("Nur Projekt")][0]
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda parent, title, text, *a, _n=_n, **k: messages.append((_n, title, text))))

from build123d import Box, export_step                                  # noqa: E402
step_path = os.path.join(work, "balken.step")
export_step(Box(60, 20, 10), step_path)

w = M.MainWindow()
w.on_import_cad(step_path)
faces = w.cad_parts[0]["shape"].faces()
fx_min = min(faces, key=lambda f: f.center().X)
fx_max = max(faces, key=lambda f: f.center().X)
fz_max = max(faces, key=lambda f: f.center().Z)


def entry(f):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}


w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[entry(fx_min)])
w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "x", override_faces=[entry(fx_max)])
w._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "x", override_faces=[entry(fz_max)])
w._apply_bc_to_selection("force", "Drehmoment Vektor (Nm)", [0.0, 0.0, 50.0], "x", override_faces=[entry(fx_max)])
w.material = {"E": 70000.0, "nu": 0.34, "rho": 2.7, "Re": 250.0}


def tree_texts():
    return [w.setup_model.item(r).text() for r in range(w.setup_model.rowCount())]


check("Standard: Beschriftung wie bisher", w.bcs[1]["display"] == "Vektor [0.0, 0.0, -500.0] N"
      and w.bcs[2]["display"] == "2.0 MPa" and w.bcs[3]["display"] == "Drehmoment [0.0, 0.0, 50.0] Nm", str([b["display"] for b in w.bcs]))
# TN1 (veralteter Test, UA9/LG2 gewollt): der Baumtext einer Vektor-Last ist kurz („Kraft“), der Wert steht im Eigenschaftsfeld;
# Lasten mit einem Wert (Druck) zeigen ihn im Baum. Die Beschriftung der Vektor-Last mit Einheit prüft „display“.
check("Standard: Baumtext", "Kraft" in tree_texts() and "Kraft [2,0 MPa]" in tree_texts(), str(tree_texts()))      # RR3: Anzeige seit UB3 mit Dezimalkomma
check("Einheiten: Eintrag in Einstellungen, Knopf aus der Leiste, Statuszeile zeigt das System",
      w.units_action in w.settings_menu.actions() and not hasattr(w, "units_btn")
      and "mm, N, MPa, Nm" in w.units_action.toolTip() and "mm, N, MPa, Nm" in w.units_label.text())

# --- Eingabewege im Standard (Rundlauf wie bisher)
rw, rread = M.MainWindow._remote_widget([10.0, 0.0, 5.0], [0.0, 0.0, 100.0])
check("Standard: Kraftangriff Rundlauf", rread() == ([10.0, 0.0, 5.0], [0.0, 0.0, 100.0]), str(rread()))

# --- Meter-System
w.set_units(METER)
check("Meter: Wert intern unverändert", w.bcs[1]["value"] == [0.0, 0.0, -500.0] and w.bcs[2]["value"] == 2.0
      and w.bcs[3]["value"] == [0.0, 0.0, 50.0])
check("Meter: Kraftvektor in kN", w.bcs[1]["display"] == "Vektor [0.0, 0.0, -0.5] kN", w.bcs[1]["display"])
check("Meter: Druck in GPa", w.bcs[2]["display"] == "0.002 GPa", w.bcs[2]["display"])
check("Meter: Drehmoment in Nm", w.bcs[3]["display"] == "Drehmoment [0.0, 0.0, 50.0] Nm", w.bcs[3]["display"])
check("Meter: Baum aktualisiert", "Kraft" in tree_texts() and "Kraft [0,002 GPa]" in tree_texts(), str(tree_texts()))
check("Meter: Hinweis und Statuszeile", "m, kN, GPa, Nm" in w.units_action.toolTip() and "m, kN, GPa, Nm" in w.units_label.text())
check("Meter: Typtext der Lastart", M.typ_anzeigename("Kraft Normal (N)") == "Kraft Normal (kN)"
      and M.typ_anzeigename("Druck (MPa)") == "Druck (GPa)" and M.typ_anzeigename("Verschiebung Vektor (mm)") == "Verschiebung Vektor (m)"
      and M.typ_anzeigename("Drehmoment Vektor (Nm)") == "Drehmoment Vektor (Nm)"
      and M.typ_anzeigename("Elastisch gebettet (Bettung N/mm³)") == "Elastisch gebettet (Bettung kN/m³)")
check("Meter: Eintragsart je Lastart", M.FORCE_ART == ("F", "F", "S", "M", "L", "L", "F", "F", "F", "F", "F", "F")
      and len(M.FORCE_ART) == len(M.FORCE_TYPES))

# Kraftangriff
rw, rread = M.MainWindow._remote_widget([10.0, 0.0, 5.0], [0.0, 0.0, 100.0])
edits = [e.text() for e in rw.findChildren(QLineEdit)]
check("Meter: Kraftangriff angezeigt in m", edits[:3] == ["0.01", "0", "0.005"], str(edits))
pt, mo = rread()
check("Meter: Kraftangriff Rundlauf intern", pt == [10.0, 0.0, 5.0] and mo == [0.0, 0.0, 100.0], f"{pt} {mo}")
rw.findChildren(QLineEdit)[0].setText("0,02")
check("Meter: 0,02 m → 20 mm", rread()[0][0] == 20.0, str(rread()[0]))

# Bettung
bw, bread, _bf = M.MainWindow._bedding_widget({"bedding": 100.0}, 210000.0)
bed_edits = bw.findChildren(QLineEdit)
check("Meter: Bettung c angezeigt in kN/m³", bed_edits[1].text() == "1e+08", bed_edits[1].text())
check("Meter: Bettung Rundlauf", abs(bread()["bedding"] - 100.0) < 1e-9, str(bread()))
bw2, bread2, _ = M.MainWindow._bedding_widget({"bed_material": "Projektwerkstoff", "bed_thickness": 12.5, "bedding": 16800.0}, 210000.0)
check("Meter: Bettung Dicke Rundlauf", bread2()["bed_thickness"] == 12.5 and abs(bread2()["bedding"] - 210000.0 / 12.5) < 1e-6,
      str(bread2()))
check("Meter: Bettung Dicke angezeigt in m", [e.text() for e in bw2.findChildren(QLineEdit)][0] == "0.0125")

# Gelenk (ab LG2 als Fernpunkt mit Vorlage „Scharnier um Achse“)
hw, hread = M.MainWindow._fernpunkt_widget({"hinge_point": [10.0, 20.0, 30.0], "rp_gesperrt": [True, True, True, False, True, True],
                                           "rp_achsen": [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]})
check("Meter: Gelenk Rundlauf (Punkt in m, Achse ohne Einheit)",
      hread()["hinge_point"] == [10.0, 20.0, 30.0] and hread()["rp_achsen"][0] == [0.0, 0.0, 1.0], str(hread()))
check("Meter: Gelenkpunkt angezeigt in m", [e.text() for e in hw.findChildren(QLineEdit)][:3] == ["0.01", "0.02", "0.03"],
      str([e.text() for e in hw.findChildren(QLineEdit)][:3]))

# Material: Felder in GPa und kg/m³
fe, fn, fr, fre, frm = QLineEdit("70"), QLineEdit("0.34"), QLineEdit("2700"), QLineEdit("0.25"), QLineEdit("")
sp = QCheckBox()
vals = M.MainWindow._material_aus_feldern(fe, fn, fr, fre, frm, sp)
check("Meter: Material intern MPa und g/cm³", vals == {"E": 70000.0, "nu": 0.34, "rho": 2.7, "Re": 250.0}, str(vals))
check("Meter: Streckgrenze-Text in GPa", M.MainWindow._re_text({"Re": 250.0}) == "0.25")
sp.setChecked(True)
frm.setText("0,2")
check("Meter: Zugfestigkeit Rm", M.MainWindow._material_aus_feldern(fe, fn, fr, fre, frm, sp)["Rm"] == 200.0)

# Lastfalltabelle: Zellen in kN, Eingabe zurück nach N
w.add_load_case_column()
row_f = next(r for r, b in w._load_case_rows() if b != "gravity" and b.get("key") == w.bcs[1]["key"])
it = w.setup_model.item(row_f, 1)
check("Meter: Lastfalltabelle Zelle in kN", it is not None and it.text() == "0; 0; -0,5", it.text() if it else "-")
it2 = w.setup_model.item(row_f, 2)
it2.setText("0; 0; -1,5")
w._on_load_case_cell_changed(it2)
check("Meter: Lastfalltabelle Eingabe → intern N", w.bcs[1]["load_cases"]["2"] == [0.0, 0.0, -1500.0], str(w.bcs[1].get("load_cases")))
w.bcs[1].pop("load_cases", None)
w.remove_load_case_column()

# Voxel-Schätzung
w.res_spinbox.setValue(32)
check("Meter: Schätzung in m", " m · " in w.voxel_estimate_label.text() or "mm" not in w.voxel_estimate_label.text().split("·")[1],
      w.voxel_estimate_label.text())

# Eigenschaftsformular einer Last in kN: Wert anzeigen, ändern, anwenden → intern N
w.setup_tree.setCurrentIndex(w.setup_model.index(next(r for r in range(w.setup_model.rowCount())
                                                       if w.setup_model.item(r).data() == w.bcs[1]["key"]), 0))
app.processEvents()
from PySide6.QtCore import QEvent
app.sendPostedEvents(None, QEvent.DeferredDelete)              # TN1: Felder des vorigen Eintrags wirklich entfernen
app.processEvents()
lab_texts = [l.text() for l in w.prop_layout.parentWidget().findChildren(QLabel)]
check("Meter: Eigenschaftsformular beschriftet in kN", any("Vektor (kN)" in t for t in lab_texts), str(lab_texts[:8]))
z_edit = [e for e in w.prop_layout.parentWidget().findChildren(QLineEdit) if e.text() == "-0.5"]
check("Meter: Eigenschaftsformular zeigt −0,5 kN", len(z_edit) == 1)
z_edit[0].setText("-2")
anwenden = next(b for b in w.prop_layout.parentWidget().findChildren(QPushButton) if b.text() == "Anwenden")
anwenden.click()
bc_k = next(b for b in w.bcs if b["subtype"].startswith("Kraft Vektor"))
check("Meter: Anwenden speichert −2 kN als −2000 N", bc_k["value"] == [0.0, 0.0, -2000.0], str(bc_k["value"]))
check("Meter: Typ bleibt unverändert (Schlüssel)", bc_k["subtype"] == "Kraft Vektor X,Y,Z (N)", bc_k["subtype"])
check("Meter: neue Beschriftung", bc_k["display"] == "Vektor [0.0, 0.0, -2.0] kN", bc_k["display"])
w.bcs[1]["value"] = [0.0, 0.0, -500.0]

# ---------------------------------------------------------------------------------------------- 3) Projekt
def gespeichert(pfad):
    """Speichern legt Projektordner <Name>/<Name>.json an (Modellkopie dabei)."""
    stem = os.path.splitext(os.path.basename(pfad))[0]
    return os.path.join(os.path.dirname(pfad), stem, os.path.basename(pfad))


proj = os.path.join(work, "p_meter.json")
dialog_answers.update(save=proj)
w.on_save_project()
proj = gespeichert(proj)
data = json.load(open(proj, encoding="utf-8"))
check("Projekt: units gespeichert", data.get("units") == METER, str(data.get("units")))
check("Projekt: Werte intern gespeichert", [b["value"] for b in data["bcs"] if b["type"] != "support"][0] in
      ([0.0, 0.0, -500.0], [0.0, 0.0, -2000.0]) and data["material"]["E"] == 70000.0, str([b["value"] for b in data["bcs"]]))

w.on_new_project()
check("Neues Projekt behält das gewählte System", UN.aktuell() == METER)
w.set_units(UN.STANDARD)
dialog_answers["open"] = proj
w.on_load_project()
check("Laden: Meter-System aus dem Projekt", UN.aktuell() == METER, str(UN.aktuell()))
check("Laden: Randbedingungen intern gleich", len(w.bcs) == 4 and w.bcs[2]["value"] == 2.0 and w.material["E"] == 70000.0,
      str([b["value"] for b in w.bcs]))
check("Laden: Baum in kN/GPa", w.bcs[1]["display"].endswith(" kN") and any("0,002 GPa" in t for t in tree_texts()), f"{w.bcs[1]['display']} {tree_texts()}")

# zurück in den Standard, speichern, laden
w.set_units(UN.STANDARD)
proj2 = os.path.join(work, "p_standard.json")
dialog_answers["save"] = proj2
w.on_save_project()
proj2 = gespeichert(proj2)
data2 = json.load(open(proj2, encoding="utf-8"))
check("Projekt Standard: units gespeichert", data2.get("units") == UN.STANDARD)
w.set_units(METER)
dialog_answers["open"] = proj2
w.on_load_project()
check("Laden: Standard aus dem Projekt (Sitzung war Meter)", UN.ist_standard() and w.bcs[1]["display"].endswith(" N")
      and any("2,0 MPa" in t for t in tree_texts()), f"{w.bcs[1]['display']} {tree_texts()}")
check("Laden: Baum wie zuvor im Standard", "Kraft" in tree_texts() and "Kraft [2,0 MPa]" in tree_texts()
      and w.bcs[1]["display"] in ("Vektor [0.0, 0.0, -500.0] N", "Vektor [0.0, 0.0, -2000.0] N"), f"{w.bcs[1]['display']} {tree_texts()}")

# altes Projekt (ohne „units“)
alt = dict(data2)
alt.pop("units")
proj3 = os.path.join(os.path.dirname(proj2), "p_alt.json")     # neben der Modellkopie (cad_path relativ)
json.dump(alt, open(proj3, "w", encoding="utf-8"))
w.set_units(METER)
dialog_answers["open"] = proj3
w.on_load_project()
check("Altes Projekt ohne units = Standard", UN.ist_standard() and "units" not in alt, str(UN.aktuell()))
check("Altes Projekt: Beschriftung wie bisher", w.bcs[1]["display"].endswith(" N") and "Kraft [2,0 MPa]" in tree_texts(), f"{w.bcs[1]['display']} {tree_texts()}")

# Python-Schnittstelle bleibt intern (fem_api importiert units nicht)
import src.fem_api as API                                               # noqa: E402
check("Python-Schnittstelle: kein Einheitenmodul im API", "units" not in open(os.path.join(ROOT, "src", "fem_api.py"), encoding="utf-8").read())

# ---------------------------------------------------------------------------------------------- 4) Ergebnis im Meter-System
UN.zuruecksetzen()
w.on_new_project()
w.on_import_cad(step_path)
faces = w.cad_parts[0]["shape"].faces()
fx_min = min(faces, key=lambda f: f.center().X)
fx_max = max(faces, key=lambda f: f.center().X)
w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[entry(fx_min)])
w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], "x", override_faces=[entry(fx_max)])
w.material = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 250.0}
w.res_spinbox.setValue(24)
w.on_voxelize()
w.on_solve()
check("Ergebnis vorhanden", getattr(w, "computed_displacements", None) is not None)
vm_int = np.asarray(w.computed_results["nodal_stress_vm"], dtype=float)
u_int = float(np.linalg.norm(np.asarray(w.computed_displacements).reshape(-1, 3), axis=1).max())
w.tabs.setCurrentIndex(1)
w.update_results_visualization()
mp_std = w.actors["results"][0].mapper
rng_std = tuple(mp_std.scalar_range)
bars_std = list(w.plotter.scalar_bars.keys())
check("Standard: Skala in MPa", any("(MPa)" in b for b in bars_std), str(bars_std))
w.set_units(METER)
app.processEvents()
bars = list(w.plotter.scalar_bars.keys())
check("Meter: Farbskala trägt die Einheit GPa", any("(GPa)" in b for b in bars) and not any("(MPa)" in b for b in bars), str(bars))
ds = w.actors["results"][0].mapper.dataset
check("Meter: Spiegelfeld in GPa vorhanden, internes Feld unverändert",
      "Spannung Von-Mises (GPa)" in ds.point_data and "Spannung Von-Mises (MPa)" in ds.point_data)
a_gpa = np.asarray(ds.point_data["Spannung Von-Mises (GPa)"], dtype=float)
a_mpa = np.asarray(ds.point_data["Spannung Von-Mises (MPa)"], dtype=float)
check("Meter: GPa = MPa / 1000 (je Punkt)", np.allclose(a_gpa, a_mpa * 1e-3, rtol=1e-5, atol=0), f"{np.nanmax(a_gpa):.4g} / {np.nanmax(a_mpa):.4g}")
rng = tuple(w.actors["results"][0].mapper.scalar_range)
check("Meter: Skalenbereich in GPa", abs(rng[1] - np.nanmax(a_gpa)) < 1e-6 * max(abs(rng[1]), 1e-12) + 1e-9
      and rng[1] < rng_std[1] * 0.01, f"{rng} (MPa-Skala {rng_std})")
check("Meter: Solver-Ergebnis intern unverändert", np.allclose(np.asarray(w.computed_results["nodal_stress_vm"], dtype=float), vm_int))
w.result_combo.setCurrentText("Verschiebung (mm)")
w.update_results_visualization()
bars = list(w.plotter.scalar_bars.keys())
check("Meter: Verschiebung in m", any("Verschiebung (m)" in b for b in bars), str(bars))
ds = w.actors["results"][0].mapper.dataset
check("Meter: Verschiebung in m = mm / 1000", abs(float(np.nanmax(ds.point_data["Verschiebung (m)"])) * 1e3
                                                   - float(np.nanmax(ds.point_data["Verschiebung (mm)"]))) < 1e-4)
w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
w.update_results_visualization()
# Min/Max-Fähnchen: Schild in GPa
from src.postprocessing.minmax import label_text                        # noqa: E402
txt = label_text("max", 250.0, "Spannung Von-Mises (MPa)")
check("Meter: Min/Max-Schild in GPa", txt.endswith("GPa") and txt.startswith("Max: 0,25"), txt)
check("Meter: Gruppenbeschriftung Spannung in GPa", any(lbl == "Spannung (GPa)" for _g, lbl, _it in w._result_struct),
      str([lbl for _g, lbl, _it in w._result_struct]))
# Ampel in GPa
w._update_yield_lamp()
lamp = w.yield_lamp.text()
check("Meter: Ampel in GPa", "GPa" in lamp and "MPa" not in lamp, lamp)
# zurück: Standard stellt die Darstellung wieder her
w.set_units(UN.STANDARD)
app.processEvents()
bars = list(w.plotter.scalar_bars.keys())
check("Zurück: Farbskala in MPa", any("(MPa)" in b for b in bars) and not any("(GPa)" in b for b in bars), str(bars))
rng_back = tuple(w.actors["results"][0].mapper.scalar_range)
check("Zurück: Skalenbereich wie vorher", np.allclose(rng_back, rng_std, rtol=1e-5), f"{rng_back} / {rng_std}")

# ---------------------------------------------------------------------------------------------- 5) Schnittfläche (O6)
# Die Schnittfläche färbt über dieselben Spiegelfelder (_sync_section_colors liest den Feldnamen aus dem Mapper): im
# Meter-System muss das Feld in GPa auf der Schnittfläche liegen, Skala und Werte wie die Außenfläche.
w.set_units(METER)
app.processEvents()
w.clip_action_btn.setChecked(True)
w.on_clip_toggled(True)
app.processEvents()
cap_act = getattr(w, "slice_clip_actor", None)
check("Schnitt Meter: Schnittfläche vorhanden", cap_act is not None and cap_act.GetVisibility())
if cap_act is not None:
    cm, sm = cap_act.GetMapper(), w.actors["results"][0].GetMapper()
    check("Schnitt Meter: Schnittfläche färbt mit dem GPa-Feld", cm.GetArrayName() == "Spannung Von-Mises (GPa)" == sm.GetArrayName(),
          f"{cm.GetArrayName()} / {sm.GetArrayName()}")
    cds = w._section_cap_mesh
    c_gpa = np.asarray(cds.point_data["Spannung Von-Mises (GPa)"], dtype=float)
    c_mpa = np.asarray(cds.point_data["Spannung Von-Mises (MPa)"], dtype=float)
    check("Schnitt Meter: GPa = MPa / 1000 je Punkt der Schnittfläche",
          cds.n_points > 0 and np.allclose(c_gpa, c_mpa * 1e-3, rtol=1e-5, atol=0),
          f"{cds.n_points} Punkte, max {np.nanmax(c_gpa):.4g} GPa")
    check("Schnitt Meter: Skala der Schnittfläche = Skala der Außenfläche (GPa)",
          np.allclose(cm.GetScalarRange(), sm.GetScalarRange(), rtol=1e-9) and sm.GetScalarRange()[1] < 1.0,
          f"{cm.GetScalarRange()} / {sm.GetScalarRange()}")
w.set_units(UN.STANDARD)
app.processEvents()
cap_act = getattr(w, "slice_clip_actor", None)
check("Schnitt zurück im Standard: Schnittfläche färbt mit dem MPa-Feld",
      cap_act is not None and cap_act.GetMapper().GetArrayName() == "Spannung Von-Mises (MPa)",
      "-" if cap_act is None else cap_act.GetMapper().GetArrayName())
w.clip_action_btn.setChecked(False)
w.on_clip_toggled(False)
app.processEvents()

# ---------------------------------------------------------------------------------------------- 6) Export (O6)
# VTU bleibt immer intern (mm, N, MPa; Koordinaten tragen keine Einheit), CSV und Pfad-CSV folgen dem System.
import csv as _csv                                                      # noqa: E402
from src.postprocessing.export import export_csv, export_vtu, build_result_grid   # noqa: E402


def csv_lesen(pfad):
    with open(pfad, encoding="utf-8-sig", newline="") as fh:
        z = list(_csv.reader(fh, delimiter=";"))
    return z[0], np.array([[float(x) for x in r] for r in z[1:]])


grid_e, _names_e = build_result_grid(w.actors["voxel"][0].mapper.GetInput(), w.computed_results)
felder_e = ["Spannung Von-Mises (MPa)", "Verschiebung Betrag (mm)", "Dehnung Von-Mises (%)"]
UN.zuruecksetzen()
export_csv(grid_e, felder_e, os.path.join(work, "e_std.csv"))
kopf_s, dat_s = csv_lesen(os.path.join(work, "e_std.csv"))
check("Export CSV Standard: Köpfe wie bisher", kopf_s[:3] == ["x (mm)", "y (mm)", "z (mm)"] and kopf_s[3] == "Spannung Von-Mises (MPa)"
      and kopf_s[4] == "Verschiebung Betrag (mm)" and kopf_s[5] == "Dehnung Von-Mises (%)", str(kopf_s))
soll_std = [f"{v:.8g}" for v in np.asarray(grid_e.point_data["Spannung Von-Mises (MPa)"], dtype=np.float64)[:50]]
with open(os.path.join(work, "e_std.csv"), encoding="utf-8-sig") as fh:
    zeilen_std = fh.read().splitlines()
check("Export CSV Standard: Zahlen unverändert (8 gültige Stellen)", [z.split(";")[3] for z in zeilen_std[1:51]] == soll_std)
UN.setze(METER)
export_csv(grid_e, felder_e, os.path.join(work, "e_m.csv"))
kopf_m, dat_m = csv_lesen(os.path.join(work, "e_m.csv"))
check("Export CSV Meter: Köpfe mit Einheit des Systems", kopf_m[:3] == ["x (m)", "y (m)", "z (m)"]
      and kopf_m[3] == "Spannung Von-Mises (GPa)" and kopf_m[4] == "Verschiebung Betrag (m)" and kopf_m[5] == "Dehnung Von-Mises (%)", str(kopf_m))
check("Export CSV Meter: Werte umgerechnet (x · 1e-3, MPa · 1e-3, Dehnung unverändert)",
      np.allclose(dat_m[:, :5], dat_s[:, :5] * 1e-3, rtol=1e-6, atol=1e-12) and np.allclose(dat_m[:, 5], dat_s[:, 5], rtol=1e-6, atol=0),
      f"max {dat_m[:, 3].max():.4g} GPa / {dat_s[:, 3].max():.4g} MPa")
export_csv(grid_e, ["Knotenkraft K·u (N)"], os.path.join(work, "e_f_m.csv"))
UN.zuruecksetzen()
export_csv(grid_e, ["Knotenkraft K·u (N)"], os.path.join(work, "e_f_s.csv"))
kf_m, df_m = csv_lesen(os.path.join(work, "e_f_m.csv"))
kf_s, df_s = csv_lesen(os.path.join(work, "e_f_s.csv"))
check("Export CSV: Knotenkraft in kN bzw. N", kf_s[3] == "Knotenkraft K·u (N)_x" and kf_m[3] == "Knotenkraft K·u (kN)_x"
      and np.allclose(df_m[:, 3:], df_s[:, 3:] * 1e-3, rtol=1e-6, atol=1e-12), str(kf_m[3:]))
UN.setze(METER)
export_vtu(w.actors["voxel"][0].mapper.GetInput(), w.computed_results, os.path.join(work, "e_m.vtu"))
UN.zuruecksetzen()
export_vtu(w.actors["voxel"][0].mapper.GetInput(), w.computed_results, os.path.join(work, "e_s.vtu"))
import pyvista as _pv                                                   # noqa: E402
vtu_m, vtu_s = _pv.read(os.path.join(work, "e_m.vtu")), _pv.read(os.path.join(work, "e_s.vtu"))
check("Export VTU Meter = Standard (immer mm, N, MPa, Feldnamen mit Einheit)",
      np.array_equal(np.asarray(vtu_m.points), np.asarray(vtu_s.points)) and list(vtu_m.point_data.keys()) == list(vtu_s.point_data.keys())
      and all(np.array_equal(np.asarray(vtu_m.point_data[k]), np.asarray(vtu_s.point_data[k])) for k in vtu_s.point_data.keys())
      and "Spannung Von-Mises (MPa)" in vtu_m.point_data, f"{len(vtu_s.point_data.keys())} Felder")

# Pfad-CSV (Hauptfenster und Vergleich)
from src.postprocessing.path_chart import save_path_csv as pfad_csv_vgl   # noqa: E402
s_p = np.linspace(0.0, 40.0, 5)
v_p = np.array([100.0, 150.0, np.nan, 250.0, 300.0])
p0_p, p1_p = np.array([0.0, 0.0, 0.0]), np.array([40.0, 0.0, 0.0])
UN.zuruecksetzen()
M.MainWindow.save_path_csv(os.path.join(work, "p_s.csv"), s_p, v_p, "Spannung XX (MPa)", p0_p, p1_p)
pfad_csv_vgl(os.path.join(work, "pv_s.csv"), s_p, [("A", v_p)], "Spannung XX (MPa)", p0_p, p1_p)
UN.setze(METER)
M.MainWindow.save_path_csv(os.path.join(work, "p_m.csv"), s_p, v_p, "Spannung XX (MPa)", p0_p, p1_p)
pfad_csv_vgl(os.path.join(work, "pv_m.csv"), s_p, [("A", v_p)], "Spannung XX (MPa)", p0_p, p1_p)
UN.zuruecksetzen()
ps = open(os.path.join(work, "p_s.csv"), encoding="utf-8").read().splitlines()
pm = open(os.path.join(work, "p_m.csv"), encoding="utf-8").read().splitlines()
check("Pfad-CSV Standard: Köpfe und Zahlen wie bisher",
      ps[0].startswith("# Pfad von [") and ps[0].endswith("] mm; Ergebnisart Spannung XX (MPa)")
      and ps[1] == "weg_mm;x_mm;y_mm;z_mm;wert" and ps[2] == "0;0;0;0;100" and ps[4] == "20;20;0;0;" and ps[6] == "40;40;0;0;300", str(ps))
check("Pfad-CSV Meter: Köpfe in m und GPa, Werte umgerechnet", pm[0].endswith("m; Ergebnisart Spannung XX (GPa)")
      and pm[1] == "weg_m;x_m;y_m;z_m;wert_GPa" and pm[3] == "0.01;0.01;0;0;0.15" and pm[4] == "0.02;0.02;0;0;" and pm[6] == "0.04;0.04;0;0;0.3", str(pm))
vs_ = open(os.path.join(work, "pv_s.csv"), encoding="utf-8").read().splitlines()
vm_ = open(os.path.join(work, "pv_m.csv"), encoding="utf-8").read().splitlines()
check("Pfad-CSV Vergleich Standard: wie bisher", vs_[1] == "weg_mm;x_mm;y_mm;z_mm;A" and vs_[2] == "0;0;0;0;100", str(vs_[:3]))
check("Pfad-CSV Vergleich Meter: m und GPa", vm_[1] == "weg_m;x_m;y_m;z_m;A" and vm_[3] == "0.01;0.01;0;0;0.15"
      and vm_[0].endswith("Ergebnisart Spannung XX (GPa)"), str(vm_[:4]))

# ---------------------------------------------------------------------------------------------- 7) Messliste, Hinweise, Prüfung (O6)
from src.postprocessing import measure as MS                            # noqa: E402
from src.postprocessing import result_warnings as RW                    # noqa: E402
mr = MS.Messergebnis("punkt_punkt", 12.5, "mm", daten={"delta": [10.0, 5.0, 5.0]})
mrr = MS.Messergebnis("radius", 6.0, "mm", daten={"radius": 6.0, "verfahren": "Zylinder"})
t_s = mr.text(), mrr.text()
UN.setze(METER)
t_m = mr.text(), mrr.text()
UN.zuruecksetzen()
check("Messliste Standard: mm wie bisher", t_s[0] == "Abstand 12,500 mm (Δx 10,000, Δy 5,000, Δz 5,000)"
      and t_s[1] == "Radius 6,000 mm, Durchmesser 12,000 mm (Zylinder)", str(t_s))
check("Messliste Meter: m mit gleicher Genauigkeit", t_m[0] == "Abstand 0,012500 m (Δx 0,010000, Δy 0,005000, Δz 0,005000)"
      and t_m[1] == "Radius 0,006000 m, Durchmesser 0,012000 m (Zylinder)", str(t_m))
# RR2: seit BF3 (dcd0233) Dezimalkomma und nie Exponentenschreibweise (3e-05 m² → 0,00003000 m²); die Werte sind gleich
check("Hinweistext Standard: Werte unverändert", RW._v(123.456, "S", ".1f") == "123,5 MPa" and RW._v(2.5, "L", ".2f") == "2,50 mm"
      and RW._v(30.0, "A", ".2f") == "30,00 mm²" and RW._v(7.0, "F", ".3g") == "7 N")
UN.setze(METER)
check("Hinweistext Meter: gewählte Einheiten", RW._v(123.456, "S", ".1f") == "0,1235 GPa" and RW._v(2.5, "L", ".2f") == "0,0025 m"
      and RW._v(30.0, "A", ".2f") == "0,00003000 m²" and RW._v(7000.0, "F", ".3g") == "7 kN")
UN.zuruecksetzen()
from src import preflight as PF                                         # noqa: E402
import inspect as _insp                                                 # noqa: E402
check("Modellprüfung: Abstand der Hüllquader mit Einheit des Systems (keine feste „mm“)",
      "UN.einheit('L')" in _insp.getsource(PF) and "):.3g} mm" not in _insp.getsource(PF))

# ---------------------------------------------------------------------------------------------- 8) Vergleichsfenster (O6)
# Zwei Varianten (synthetische Felder, B = 2 × A) im Vergleichsfenster: Auswahl, Farbskala, Titel, Skala und Differenzbild im
# gewählten System; das interne Feld (Schlüssel) bleibt mm/MPa.
from test_result_export import synthetic_fields                          # noqa: E402
from src.postprocessing.result_snapshot import ResultStore               # noqa: E402
from src.postprocessing.compare_window import CompareWindow              # noqa: E402
from src.geometry.voxelizer import create_voxel_mesh                     # noqa: E402
import pyvista as pv                                                     # noqa: E402
from PySide6.QtCore import Qt                                            # noqa: E402
cyl = pv.Cylinder(radius=10, height=30, resolution=48).triangulate().clean()
vmc, pitch_c = create_voxel_mesh(cyl, resolution=24, partial_cells=True)
synthetic_fields(vmc)
store = ResultStore(os.path.join(work, "varianten"))
vidA = store.add(None, "A", E=210000.0, nu=0.3, voxel_mesh=vmc, part_meshes=[cyl], materials=[(210000.0, 0.3)], pitch=pitch_c)
vmc2 = vmc.copy()
for k in list(vmc2.point_data.keys()):
    vmc2.point_data[k] = np.asarray(vmc2.point_data[k]) * 2.0
vidB = store.add(None, "B", E=210000.0, nu=0.3, voxel_mesh=vmc2, part_meshes=[cyl], materials=[(210000.0, 0.3)], pitch=pitch_c)
FVM, FU = "Spannung Von-Mises (MPa)", "Verschiebung (mm)"


def vergleich_oeffnen():
    cw_ = CompareWindow(store.dir)
    cw_.show()
    for i in range(cw_.list.count()):
        it_ = cw_.list.item(i)
        if it_.data(Qt.UserRole) in (vidA, vidB):
            it_.setCheckState(Qt.Checked)
    app.processEvents()
    cw_._waehle(cw_.field_combo, FVM)
    app.processEvents()
    return cw_


UN.zuruecksetzen()
cw = vergleich_oeffnen()
rng_s = tuple(cw._views[0]["actor"].mapper.scalar_range)
bars_s = list(cw.plotter.scalar_bars.keys())
items_s = [cw.field_combo.itemText(i) for i in range(cw.field_combo.count())]
check("Vergleich Standard: Auswahl und Skala in MPa", FVM in items_s and any("(MPa)" in b for b in bars_s)
      and cw._feld(cw.field_combo) == FVM, f"{rng_s} {bars_s}")
cw.close()
UN.setze(METER)
cw = vergleich_oeffnen()
items_m = [cw.field_combo.itemText(i) for i in range(cw.field_combo.count())]
bars_m = list(cw.plotter.scalar_bars.keys())
rng_m = tuple(cw._views[0]["actor"].mapper.scalar_range)
check("Vergleich Meter: Auswahl mit Einheiten des Systems, Schlüssel intern",
      "Spannung Von-Mises (GPa)" in items_m and "Verschiebung (m)" in items_m and "Dehnung Von-Mises (%)" in items_m
      and "Spannung Von-Mises (MPa)" not in items_m and cw._feld(cw.field_combo) == FVM and cw.field_combo.currentText() == "Spannung Von-Mises (GPa)",
      f"{cw.field_combo.currentText()}")
check("Vergleich Meter: Farbskala in GPa", any("(GPa)" in b for b in bars_m) and not any("(MPa)" in b for b in bars_m), str(bars_m))
check("Vergleich Meter: Skalenbereich = MPa-Bereich / 1000", np.allclose(rng_m, np.asarray(rng_s) * 1e-3, rtol=1e-4),
      f"{rng_m} gegen {rng_s}")
imax_int = max(float(np.nanmax(v_["surf"].point_data[FVM])) for v_ in cw._views)
check("Vergleich Meter: interne Fläche unverändert (MPa)", abs(imax_int - rng_s[1]) < 1e-6 * rng_s[1], f"{imax_int:.4g} MPa gegen {rng_s[1]:.4g}")
# Verschiebung: m
cw._waehle(cw.field_combo, FU)
app.processEvents()
bars_u = list(cw.plotter.scalar_bars.keys())
rng_u = tuple(cw._views[0]["actor"].mapper.scalar_range)
umax_mm = max(float(np.nanmax(v_["surf"].point_data[FU])) for v_ in cw._views)
check("Vergleich Meter: Verschiebung in m", any("(m)" in b for b in bars_u) and abs(rng_u[1] - umax_mm * 1e-3) < 1e-9 + 1e-6 * rng_u[1],
      f"{rng_u[1]:.6g} m / {umax_mm:.6g} mm {bars_u}")
# Differenzbild: Skala in GPa
cw._waehle(cw.field_combo, FVM)
cw.diff_cb.setChecked(True)
app.processEvents()
diff_v = [v for v in cw._views if v.get("diff")]
if diff_v:
    drng = tuple(diff_v[0]["actor"].mapper.scalar_range)
    check("Vergleich Meter: Differenzbild symmetrisch, Skala in GPa", abs(drng[0] + drng[1]) < 1e-9 * max(abs(drng[1]), 1e-9) and 0 < drng[1] < 1.0,
          f"{drng}")
else:
    check("Vergleich Meter: Differenzbild vorhanden", False, "keine Differenzansicht")
cw.diff_cb.setChecked(False)
# Schnitt im Vergleichsfenster: Schnittfläche folgt dem Spiegelfeld
cw.clip_action_btn.setChecked(True)
app.processEvents()
v0 = cw._views[0]
check("Vergleich Meter: Schnittfläche in GPa gefärbt", v0["cap"] is not None
      and v0["cap"].GetMapper().GetArrayName() == "Spannung Von-Mises (GPa)",
      "-" if v0["cap"] is None else v0["cap"].GetMapper().GetArrayName())
cw.clip_action_btn.setChecked(False)
cw.close()
UN.zuruecksetzen()

UN.zuruecksetzen()
print("\nGESAMT:", "ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
