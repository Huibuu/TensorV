# testart: gpu
"""End-to-End-Test Speichern/Laden über die echte GUI (offscreen, Dialoge gemockt).
Aufruf: venv/Scripts/python.exe tests/test_saveload_gui.py"""
import os, sys, json, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")      # Baumeinträge enthalten z.B. "↔"
except Exception:
    pass
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication(sys.argv)
import src.main as M
from src.geometry.importer import face_to_polydata

work = tempfile.mkdtemp(prefix="fem_saveload_")
cad_dir = os.path.join(work, "cad"); proj_dir = os.path.join(work, "projekt"); proj2_dir = os.path.join(work, "projekt2")
for d in (cad_dir, proj_dir, proj2_dir):
    os.makedirs(d)

# --- STEP-Baugruppe: Platte mit Bohrung + Bolzen
from build123d import Box, Cylinder, Pos, Compound, export_step
plate = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
pin = Pos(30, 0, 0) * Cylinder(5.9, 30)
step_path = os.path.join(cad_dir, "baugruppe.step")
export_step(Compound([plate, pin]), step_path)

# --- Dialoge mocken
dialog_answers = {}
messages = []
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dialog_answers["save"], ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (dialog_answers["open"], ""))
QMessageBox.exec = lambda self: 0
QMessageBox.clickedButton = lambda self: [b for b in self.buttons() if b.text().startswith(dialog_answers.get("save_option", "Beides"))][0]
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
from PySide6.QtWidgets import QInputDialog
QInputDialog.getText = staticmethod(lambda *a, **k: (dialog_answers.get("variant", "Variante"), True))
from src.postprocessing.result_snapshot import ResultStore, project_store_dir
for name in ("warning", "critical", "information"):
    setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: messages.append((_n, title, text))))

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    # Format "PASS|FAIL Name | Info": run_validation.py liest den Namen (gleich bleibend, für den Verlauf) getrennt
    # vom Messwert-Text
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)

w = M.MainWindow()
w.on_import_cad(step_path)
check("Import: 2 Bauteile", len(w.cad_parts) == 2, f"{len(w.cad_parts)}")

def face_entry(f, part_idx):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": part_idx}

faces = w.cad_parts[0]["shape"].faces()
fx_min = min(faces, key=lambda f: f.center().X)
fx_max = max(faces, key=lambda f: f.center().X)
hole = [f for f in faces if "CYLINDER" in str(f.geom_type).upper()][0]
pin_face = [f for f in w.cad_parts[1]["shape"].faces() if "CYLINDER" in str(f.geom_type).upper()][0]

w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[face_entry(fx_min, 0)])
w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "Vektor [0.0, 0.0, -500.0] N", override_faces=[face_entry(fx_max, 0)])
w._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa", override_faces=[face_entry(hole, 0)])
w._apply_bc_to_selection("force", "Schraubenvorspannung (N)", 1000.0, "Schraubenvorspannung 1000.0 N", override_faces=[face_entry(pin_face, 1)])
w.material = {"E": 70000.0, "nu": 0.34, "rho": 2.7}
w.res_spinbox.setValue(56)            # kein Preset-Wert
w.gravity_checkbox.setChecked(True); w.grav_z.setText("-20")
w.cut_cell_checkbox.setChecked(False)
w.on_voxelize()
n_vox_1 = w.actors["voxel"][0].mapper.GetInput().n_cells
w.on_solve()
u1 = np.array(w.computed_displacements).copy()

# --- 0) Neue Ergebnisgrößen: alle Einträge der Ergebnisauswahl anzeigbar
bad = []
for i in range(w.result_combo.count()):
    try:
        w.result_combo.setCurrentIndex(i)
    except Exception as e:
        bad.append(f"{w.result_combo.itemText(i)}: {e!r}")
check("Ergebnisauswahl: alle Größen anzeigbar", w.result_combo.count() >= 20 and not bad, f"{w.result_combo.count()} Größen {bad}")
res = w.computed_results if isinstance(w.computed_results, dict) else {}
if "nodal_stress_p1" in res:
    p1, p2, p3 = (np.asarray(res[k]) for k in ("nodal_stress_p1", "nodal_stress_p2", "nodal_stress_p3"))
    check("Hauptspannungen S1 >= S2 >= S3", np.all(p1 >= p2 - 1e-6) and np.all(p2 >= p3 - 1e-6))
w.result_combo.setCurrentIndex(0)

# --- 1) Speichern "Beides": Projektordner <Name>/<Name>.json + Modellkopie + Variante
dialog_answers.update(save=os.path.join(proj_dir, "test.json"), save_option="Beides", variant="V1")
w.on_save_project()
proj_file = os.path.join(proj_dir, "test", "test.json")
check("Speichern: Projektordner + Datei", os.path.exists(proj_file), proj_file)
check("Speichern: Modellkopie", os.path.exists(os.path.join(proj_dir, "test", "test_model.step")))
store = ResultStore(project_store_dir(proj_file))
vs = store.list()
check("Speichern: 1 Variante", len(vs) == 1, f"{[v['id'] for v in vs]}")
if vs:
    vdir = os.path.join(store.dir, vs[0]["id"])
    check("Variante: ergebnis/aufbau/modell", all(os.path.exists(os.path.join(vdir, f)) for f in ("ergebnis.npz", "aufbau.json", "modell.step")), str(os.listdir(vdir)))
    surf, meta = store.load(vs[0]["id"])
    u_snap = np.linalg.norm(np.asarray(surf.point_data["Verschiebung"]), axis=1).max()
    u_ref = np.linalg.norm(u1.reshape(-1, 3), axis=1).max()
    check("Variante: Verschiebung plausibel", abs(u_snap - u_ref) <= 0.05 * u_ref, f"{u_snap:.4e} / {u_ref:.4e}")
dialog_answers["save"] = proj_file
data = json.load(open(proj_file, encoding="utf-8"))
check("Speichern: 4 Randbedingungen", len(data["bcs"]) == 4, f"{len(data['bcs'])}")
check("Speichern: Hashes geometrisch", all(isinstance(h, str) for b in data["bcs"] for h in b["hashes"]))

# --- 1b) Bearbeiten einer Randbedingung (Dialog "OK" mit unveränderten Werten)
from PySide6.QtWidgets import QDialog
QDialog.exec = lambda self: QDialog.Accepted
row = next(r for r in range(w.setup_model.rowCount())          # UA9: Vektor-Lasten tragen vorne nur den Namen; Zeile über den Schlüssel
           if any(b.get("key") == w.setup_model.item(r).data() and "Vektor" in b["subtype"] for b in w.bcs))
w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
n_before = len(w.bcs)
try:
    app.processEvents()
    from PySide6.QtWidgets import QPushButton
    anwenden = next(b for b in w.findChildren(QPushButton) if b.text() == "Anwenden")
    anwenden.click()                                        # Bearbeiten über das Eigenschaftsfeld (on_edit_bc entfällt)
    check("Bearbeiten: Randbedingung bleibt erhalten", len(w.bcs) == n_before and any("Vektor" in b["subtype"] for b in w.bcs), f"{n_before} -> {len(w.bcs)}")
except Exception as e:
    check("Bearbeiten: Randbedingung bleibt erhalten", False, repr(e))
# --- 1c) Randbedingung im Baum anklicken → gelb hervorgehoben, übrige blass; Wechsel/Tab stellt zurück
def _bc_rows():
    return [r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r).data()).startswith("bc_")]
def _props(key):
    return [(a.GetProperty().GetColor(), round(a.GetProperty().GetOpacity(), 3)) for a in w.actors[key]]
w.setup_tree.clearSelection(); app.processEvents()          # vorige Auswahl (Bearbeiten) aufheben
rows = _bc_rows()
keys = [w.setup_model.item(r).data() for r in rows]
orig = {k: _props(k) for k in keys}
check("Hervorhebung: Auswahl aufheben stellt alles wieder her", all(op == 1.0 for k in keys for _, op in orig[k]))
w.setup_tree.setCurrentIndex(w.setup_model.index(rows[0], 0)); app.processEvents()
yellow = tuple(M.MainWindow.BC_HIGHLIGHT_COLOR)
sel = _props(keys[0])
check("Hervorhebung: gewählte Randbedingung gelb", all(abs(c[0] - yellow[0]) < 1e-6 and abs(c[1] - yellow[1]) < 1e-6 for c, _ in sel), str(sel[:1]))
check("Hervorhebung: übrige blass", all(op <= M.MainWindow.BC_DIM_OPACITY + 1e-6 for k in keys[1:] for _, op in _props(k)))
w.setup_tree.setCurrentIndex(w.setup_model.index(rows[1], 0)); app.processEvents()
check("Hervorhebung: Wechsel stellt die vorige wieder her", _props(keys[0])[0][0] == orig[keys[0]][0][0]
      and all(abs(c[1] - yellow[1]) < 1e-6 for c, _ in _props(keys[1])))
w.tabs.setCurrentIndex(1); app.processEvents(); w.tabs.setCurrentIndex(0); app.processEvents()
check("Hervorhebung: Tabwechsel stellt alles wieder her", all(_props(k) == orig[k] for k in keys))
w.setup_tree.clearSelection(); app.processEvents()

labels_1 = sorted(w.setup_model.item(r).text() for r in range(w.setup_model.rowCount()) if not w.setup_model.item(r).text().startswith("Ergebnis") and not w.setup_model.item(r).text().lower().endswith((".step", ".stp")))

# --- 2) Neues Projekt + Laden (Einstellungen vorher absichtlich verstellen)
w.on_new_project()
w.res_spinbox.setValue(96); w.gravity_checkbox.setChecked(False); w.grav_z.setText("-9.81"); w.cut_cell_checkbox.setChecked(True)
dialog_answers["open"] = dialog_answers["save"]
w.on_load_project()
check("Laden: 2 Bauteile", len(w.cad_parts) == 2, f"{len(w.cad_parts)}")
check("Laden: 4 Randbedingungen", len(w.bcs) == 4, f"{len(w.bcs)}")
check("Laden: Material", w.material.get("E") == 70000.0 and w.material.get("nu") == 0.34, f"{w.material}")
check("Laden: Voxel-Auflösung", w.res_spinbox.value() == 56, f"{w.res_spinbox.value()}")
check("Laden: Schwerkraft", w.gravity_checkbox.isChecked() and w.grav_z.text() == "-20", f"{w.gravity_checkbox.isChecked()} {w.grav_z.text()}")
check("Laden: Cut-Cells", not w.cut_cell_checkbox.isChecked(), f"{w.cut_cell_checkbox.isChecked()}")
check("Laden: part_idx Vorspannung", any(b["part_idx"] == 1 for b in w.bcs if "Schrauben" in b["subtype"]))
labels_2 = sorted(w.setup_model.item(r).text() for r in range(w.setup_model.rowCount()) if not w.setup_model.item(r).text().startswith("Ergebnis") and not w.setup_model.item(r).text().lower().endswith((".step", ".stp")))
check("Laden: gleiche Baumeinträge", labels_1 == labels_2, f"\n   vorher {labels_1}\n   nachher {labels_2}")
voxel_ok = "voxel" in w.actors and w.actors["voxel"]
check("Laden: Voxelnetz automatisch", voxel_ok and w.actors["voxel"][0].mapper.GetInput().n_cells == n_vox_1)
if voxel_ok:
    w.on_solve()
    u2 = np.array(w.computed_displacements)
    check("Laden: identisches Ergebnis", u2.shape == u1.shape and np.allclose(u1, u2, rtol=1e-6, atol=1e-12),
          f"max |u| {np.abs(u1).max():.4e} / {np.abs(u2).max():.4e}")

# --- 3) Geladenes Projekt erneut in denselben Ordner speichern + "Nur Ergebnis"
messages.clear()
dialog_answers.update(save=proj_file, save_option="Nur Projekt")
w.on_save_project()
check("Erneut speichern (gleicher Ordner)", not [m for m in messages if m[0] == "critical"]
      and not os.path.exists(os.path.join(proj_dir, "test", "test")), f"{messages}")
dialog_answers.update(save_option="Nur Ergebnis", variant="V2")
w.on_save_project()
check("Nur Ergebnis: 2 Varianten", len(store.list()) == 2, f"{len(store.list())}")

# --- 3b) Vergleichsfenster mit beiden Varianten
try:
    from PySide6.QtCore import Qt
    w.on_compare_results()
    cw = w._compare_window
    for i in range(cw.list.count()):
        cw.list.item(i).setCheckState(Qt.Checked)
    check("Vergleich: 2 Varianten angezeigt", cw.plotter is not None and cw.field_combo.count() > 5, f"{cw.field_combo.count()} Felder")
    cw.close()
except Exception as e:
    import traceback; traceback.print_exc()
    check("Vergleich: 2 Varianten angezeigt", False, repr(e))

# --- 4) Laden in ein bereits geöffnetes Projekt (ohne 'Neu')
w.on_load_project()
check("Doppelt laden: 2 Bauteile", len(w.cad_parts) == 2, f"{len(w.cad_parts)}")
check("Doppelt laden: 4 Randbedingungen", len(w.bcs) == 4, f"{len(w.bcs)}")

# --- 5) Projektordner verschieben (relativer CAD-Pfad)
shutil.copytree(proj_dir, os.path.join(work, "verschoben"))
w.on_new_project()
dialog_answers["open"] = os.path.join(work, "verschoben", "test", "test.json")
w.on_load_project()
check("Verschobener Ordner: 4 Randbedingungen", len(w.bcs) == 4, f"{len(w.bcs)}")

# --- 6) Variante als Projekt laden
w.on_new_project()
w.load_project_file(store.setup_file(store.list()[0]["id"]))
check("Variante laden: 4 Randbedingungen", len(w.bcs) == 4, f"{len(w.bcs)}")
check("Variante laden: kein eigenes Projekt", w.project_file is None, f"{w.project_file}")

# --- 6b) Verschiebungs-Randbedingung anlegen und wieder löschen
faces0 = w.cad_parts[0]["shape"].faces()
fz = max(faces0, key=lambda f: f.center().Z)
w._apply_bc_to_selection("displacement", "Verschiebung Normal (mm)", -0.1, "-0.1 mm", override_faces=[face_entry(fz, 0)])
row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).text().startswith("Verschiebung"))
w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
n_before = len(w.bcs); messages.clear()
w.on_delete_bc()
check("Löschen: Verschiebungs-Randbedingung", len(w.bcs) == n_before - 1, f"{n_before} -> {len(w.bcs)} {messages}")

# --- 6c) W1/A4: Temperatur-Randbedingung (ΔT je Bauteil, ohne Flächen) überlebt Speichern und Laden
from src.bc_arten import temperatur_bc
w.bcs.append(temperatur_bc(1, 80.0, lastfaelle={"1": 40.0}))
n_flaechen = len(w.bcs)
messages.clear()
dialog_answers.update(save=proj_file, save_option="Nur Projekt")
w.on_save_project()
data = json.load(open(proj_file, encoding="utf-8"))
tj = [b for b in data["bcs"] if b.get("type") == "temperature"]
check("ΔT speichern: ein Eintrag mit Bauteilindex", len(tj) == 1 and tj[0].get("part_idx") == 1 and tj[0]["value"] == 80.0,
      f"{tj}")
w.on_new_project()
dialog_answers["open"] = proj_file
w.on_load_project()
tl = [b for b in w.bcs if b.get("type") == "temperature"]
check("ΔT laden: Randbedingung erhalten", len(tl) == 1 and tl[0]["value"] == 80.0 and tl[0]["part_idx"] == 1
      and tl[0].get("load_cases") == {"1": 40.0} and tl[0].get("active", True), f"{tl}")
check("ΔT laden: übrige Randbedingungen unverändert", len(w.bcs) == n_flaechen, f"{len(w.bcs)} / {n_flaechen}")

# --- 6d) L3: Lastschritte (Anziehschritt, Faktoren je Schritt, Schwerkraft) überleben Speichern und Laden
schr = next(b for b in w.bcs if "Schrauben" in b["subtype"])
kraft = next(b for b in w.bcs if "Vektor" in b["subtype"])
schr["schritt"] = 2
kraft["schritte"] = {"1": 0.5, "2": 1.0}
temp_ = next(b for b in w.bcs if b.get("type") == "temperature")
temp_["schritte"] = {"1": 0.0, "2": 1.0}
w.gravity_schritte = {"1": 0.0, "2": 1.0}
messages.clear()
w.on_save_project()
data = json.load(open(proj_file, encoding="utf-8"))
bj = {b["type"] + ":" + str(b.get("subtype")): b for b in data["bcs"]}
check("Lastschritte speichern: Schraube, Kraft, Temperatur, Schwerkraft",
      next(b for b in data["bcs"] if "Schrauben" in b["subtype"]).get("schritt") == 2
      and next(b for b in data["bcs"] if "Vektor" in b["subtype"]).get("schritte") == {"1": 0.5, "2": 1.0}
      and next(b for b in data["bcs"] if b["type"] == "temperature").get("schritte") == {"1": 0.0, "2": 1.0}
      and data["gravity"].get("schritte") == {"1": 0.0, "2": 1.0}, f"{[(b['type'], b.get('schritt'), b.get('schritte')) for b in data['bcs']]}")
check("Lastschritte speichern: Stand unverändert gegenüber Altprojekt ohne Angaben",
      all("schritt" not in b and "schritte" not in b for b in data["bcs"] if b["type"] == "support"))
w.on_new_project()
dialog_answers["open"] = proj_file
w.on_load_project()
schr2 = next(b for b in w.bcs if "Schrauben" in b["subtype"])
kraft2 = next(b for b in w.bcs if "Vektor" in b["subtype"])
temp2 = next(b for b in w.bcs if b.get("type") == "temperature")
check("Lastschritte laden: Anziehschritt", schr2.get("schritt") == 2, f"{schr2.get('schritt')}")
check("Lastschritte laden: Faktoren der Kraft", kraft2.get("schritte") == {"1": 0.5, "2": 1.0}, f"{kraft2.get('schritte')}")
check("Lastschritte laden: Temperatur", temp2.get("schritte") == {"1": 0.0, "2": 1.0}, f"{temp2.get('schritte')}")
check("Lastschritte laden: Schwerkraft", w.gravity_schritte == {"1": 0.0, "2": 1.0}, f"{w.gravity_schritte}")
# Schraube in Schritt 2 und der Druck ohne Angabe (Standard: letzter Schritt) → die Last folgt dem Anziehen: Schritt 3 (Doku 48 § 3.2)
check("Lastschritte laden: Schrittzahl 3 (Anziehen in 2, Druck ohne Angabe danach)", w.schrittzahl_modell() == 3, f"{w.schrittzahl_modell()}")
# ohne Angaben: wie vorher (nichts in der Datei, nichts im Fenster)
for b in w.bcs:
    b.pop("schritt", None); b.pop("schritte", None)
w.gravity_schritte = None
dialog_answers.update(save=proj_file, save_option="Nur Projekt")
w.on_save_project()
data = json.load(open(proj_file, encoding="utf-8"))
check("Altprojekt ohne Angaben: keine Schlüssel in der Datei",
      all("schritt" not in b and "schritte" not in b for b in data["bcs"]) and "schritte" not in data["gravity"])
w.on_new_project()
w.on_load_project()
check("Altprojekt ohne Angaben: lädt unverändert (Schraube + Last = 2 Standardschritte)",
      all("schritt" not in b and "schritte" not in b for b in w.bcs) and w.schrittzahl_modell() == 2, f"{w.schrittzahl_modell()}")

# --- 6e) L3: Schritt-Tabelle – Schraube (Klick auf den Anziehschritt), Zeile auf Standard, „− Schritt“
from src.fenster.lastschritte import LastschrittDialog
dl_ = LastschrittDialog(w, w._schritt_zeilen())
zs = [i for i, (_, b, _) in enumerate(dl_._zeilen) if "Schrauben" in str(b.get("subtype"))][0]
t0_ = dl_.zellen_text()[zs][1:]
dl_.tabelle.cellClicked.emit(zs, 2)
t1_ = dl_.zellen_text()[zs][1:]
check("Schritt-Tabelle: Schraube Standard Schritt 1; Klick auf Schritt 2 → Anziehen in Schritt 2, Schrittzahl 3 (Druck danach)",
      t0_[0] == "● Anziehen" and t1_[:2] == ["–", "● Anziehen"] and dl_._arbeit[zs].get("schritt") == 2
      and dl_.n_rechnung() == 3 and dl_.tabelle.columnCount() == 4, f"{t0_} {t1_}")
check("Schritt-Tabelle: − Schritt wird abgelehnt, solange der letzte Schritt gebraucht wird (Druck folgt dem Anziehen)",
      dl_.schritt_weg() is False and dl_.n_rechnung() == 3)
dl_.setze_anziehschritt(zs, 1)
check("Schritt-Tabelle: Anziehschritt 1 = Standard (Angabe entfernt)", "schritt" not in dl_._arbeit[zs] and dl_.n_rechnung() == 2)
ok_fehler = False
try:
    dl_.setze_faktor(zs, 1, 1.0)
except Exception as e_:
    ok_fehler = type(e_).__name__ == "SchrittFehler"
check("Schritt-Tabelle: Faktor an einer Schraube → SchrittFehler", ok_fehler)
dl_.close()

# --- 7) Ergebnis-Anzeige nach 'Neues Projekt' darf nicht abstürzen
w.on_new_project()
try:
    w.update_results_visualization()
    check("Neu: Ergebnisanzeige ohne Absturz", True)
except Exception as e:
    check("Neu: Ergebnisanzeige ohne Absturz", False, repr(e))

print("Meldungen:", [m for m in messages if m[0] != "information"])
print("\nALLE TESTS OK" if ok else "\nFEHLER")
shutil.rmtree(work, ignore_errors=True)
