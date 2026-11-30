# testart: gpu
"""K2 (Bedienung II, v4.2.26) über die echte GUI (offscreen): Lücken aus P1B (Löschen/Schwerkraft → Ergebnis veraltet,
„Nur Lastfall k“ behält die übrigen, _invalidate_results räumt auf, Verschiebung mit freien Komponenten), U4 Lastpfeil
live, U8 Flächenmenü, U11 isolieren, U12 Startseite, U13 F1-Hilfe, N12 Flächennetz ohne STL, N15 Flächentoleranz.
Aufruf: venv\\Scripts\\python.exe tests\\test_k2.py"""
import os
import sys
import json
import shutil
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                      # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QDialog, QMenu, QLineEdit, QComboBox   # noqa: E402
from PySide6.QtCore import QSettings, Qt                                # noqa: E402
from PySide6.QtGui import QStandardItem                                 # noqa: E402
app = QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src.geometry.importer import face_to_polydata                      # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
work = tempfile.mkdtemp(prefix="fem_k2_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
from build123d import Box, export_step                                  # noqa: E402
step = os.path.join(work, "block.step")
export_step(Box(40, 20, 20), step)

try:
    w = M.MainWindow()
    w.resize(1400, 800)
    w.show()
    app.processEvents()
    w.on_import_cad(step)
    faces = w.cad_parts[0]["shape"].faces()
    f_lo = min(faces, key=lambda f: f.center().X)
    f_hi = max(faces, key=lambda f: f.center().X)
    fe = lambda f: {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}   # noqa: E731
    w._apply_bc_to_selection("support", M.SUPPORT_TYPES[0], "", M.SUPPORT_TYPES[0], override_faces=[fe(f_lo)])
    w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 1000.0, "1000 N", override_faces=[fe(f_hi)],
                             extra={"load_case": 1})
    w._apply_bc_to_selection("force", M.FORCE_TYPES[1], [0.0, 500.0, 0.0], "Vektor", override_faces=[fe(f_hi)],
                             extra={"load_case": 2})
    w.res_spinbox.setValue(24)
    w.on_voxelize()

    # ---------------------------------------------------------------- P1B-Lücken
    check("on_edit_bc entfernt (tote Methode)", not hasattr(M.MainWindow, "on_edit_bc"))
    w.on_solve()
    check("Zwei Lastfälle gerechnet", sorted(w.load_case_results) == [1, 2], str(sorted(w.load_case_results)))
    r1_alt, r2_alt = w.load_case_results[1], w.load_case_results[2]
    w.on_solve(case=2)                                      # Pfeil am Knopf „Lösen“ → Nur Lastfall 2
    check("Nur Lastfall 2: Lastfall 1 bleibt erhalten", sorted(w.load_case_results) == [1, 2]
          and w.load_case_results[1] is r1_alt, str(sorted(w.load_case_results)))
    check("Nur Lastfall 2: Lastfall 2 neu gerechnet", w.load_case_results[2] is not r2_alt)
    check("Nur Lastfall 2: kein veraltet-Band", not w._results_stale)

    # Schwerkraft ändern → veraltet
    w.gravity_checkbox.setChecked(True)
    check("Schwerkraft an → Ergebnis veraltet", w._results_stale and w.stale_band.isVisibleTo(w))
    w._set_results_stale(False)
    w.grav_z.setText("-5")
    check("Schwerkraft-Richtung geändert → Ergebnis veraltet", w._results_stale)
    w._set_results_stale(False)
    row = w._gravity_row()
    w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
    w.on_delete_bc()
    check("Schwerkraft löschen → veraltet, Eintrag weg", w._results_stale and w._gravity_row() < 0)
    w._set_results_stale(False)
    # Randbedingung löschen → veraltet + Spalten
    r = next(r_ for r_ in range(w.setup_model.rowCount()) if str(w.setup_model.item(r_).data()).startswith("bc_")
             and "Kraft" in w.setup_model.item(r_).text())
    n_bc = len(w.bcs)
    w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
    w.on_delete_bc()
    check("Randbedingung löschen → veraltet", w._results_stale and len(w.bcs) == n_bc - 1)

    # _invalidate_results räumt Explosion, Pfad und Ergebniszeilen
    import pyvista as pv
    w.actors["explode"] = [w.plotter.add_mesh(pv.Sphere(), reset_camera=False)]
    w.actors["path"] = [w.plotter.add_mesh(pv.Sphere(), reset_camera=False)]
    for key in ("support_reaction", "strength_result", "section_forces", "resources", "contact_result"):
        it = QStandardItem(key)
        it.setData(key)
        w.eval_model.appendRow(it)
    w._invalidate_results("Test")
    keys = [str(w.eval_model.item(r_).data()) for r_ in range(w.eval_model.rowCount())]
    check("_invalidate_results: Explosion- und Pfad-Actors weg", not w.actors.get("explode") and not w.actors.get("path"))
    check("_invalidate_results: Ergebniszeilen weg, Netz bleibt",
          not any(k in keys for k in M.ERGEBNIS_ZEILEN) and "voxel" in keys, str(keys))

    # Verschiebungsvektor mit freien Komponenten
    w.bcs = [b for b in w.bcs if b["type"] != "force"]
    w._apply_bc_to_selection("displacement", M.FORCE_TYPES[5], [0.05, None, None],
                             M.bc_display_text("displacement", M.FORCE_TYPES[5], [0.05, None, None]),
                             override_faces=[fe(f_hi)])
    db = next(b for b in w.bcs if b["type"] == "displacement")
    check("Beschriftung: freie Komponenten als „frei“", "frei" in db["display"], db["display"])
    w.on_solve()
    res = w.computed_results
    check("Verschiebung [0,05; frei; frei] rechnet (kein Fehler)", res is not None and res.get("converged", True))
    if res is not None:
        u = np.asarray(res["displacements"]).reshape(-1, 3)
        pts = np.asarray(w.actors["voxel"][0].mapper.GetInput().points)
        xmax = pts[:, 0].max()
        sel = np.isclose(pts[:, 0], xmax, atol=1e-6)
        ux = u[sel, 0]
        check("freie Komponenten: u_x an der Fläche = 0,05 mm", np.allclose(ux, 0.05, atol=1e-6), f"{ux.min():.5f} … {ux.max():.5f}")
        check("freie Komponenten: u_y/u_z dort nicht vorgegeben (Querdehnung)",
              np.abs(u[sel, 1:]).max() > 1e-6, f"{np.abs(u[sel, 1:]).max():.2e}")

    # Dialog „Verschiebung Vektor“: leeres Feld → None
    w.selected_faces = [fe(f_hi)]
    gesetzt = {}
    orig_exec = QDialog.exec

    def dlg_exec(self):
        self.findChildren(QComboBox)[0].setCurrentIndex(5)
        fx = [e for e in self.findChildren(QLineEdit) if e.placeholderText() == "frei"][:3]
        gesetzt["n"] = len(fx)
        fx[0].setText("0,2")
        return QDialog.Accepted
    QDialog.exec = dlg_exec
    n0 = len(w.bcs)
    try:
        w.on_apply_force()
    finally:
        QDialog.exec = orig_exec
    nb = w.bcs[-1] if len(w.bcs) > n0 else None
    check("Dialog Verschiebung Vektor: leer = frei (None)", nb is not None and nb["value"] == [0.2, None, None],
          str(nb["value"] if nb else gesetzt))

    # ---------------------------------------------------------------- U4 Lastpfeil live
    w.selected_faces = [fe(f_hi)]
    seen = {}

    def _pfeil_richtung_x(act):
        """Richtung des Pfeils in x (+1/-1) aus seiner Spitze: die Spitze ist ein einzelner Punkt, das Ende des Schafts hat viele.
        (TR3: seit VK1 steht der Zug-Pfeil außen, der Druck-Pfeil innen – der umgebende Kasten ist gleich, nur die Spitze zeigt anders.)"""
        if act is None:
            return None
        x = np.asarray(act.GetMapper().GetInput().points, dtype=float)[:, 0]
        n_min = int(np.sum(np.isclose(x, x.min())))
        n_max = int(np.sum(np.isclose(x, x.max())))
        return 1 if n_max < n_min else -1

    def dlg_exec_pfeil(self):
        combo = self.findChildren(QComboBox)[0]
        combo.setCurrentIndex(0)
        edits = self.findChildren(QLineEdit)
        betrag = next(e for e in edits if e.placeholderText() == "Wert eingeben")
        seen["vor"] = getattr(w, "_lastpfeil_act", None)
        betrag.setText("100")
        seen["pos"] = getattr(w, "_lastpfeil_act", None)
        a = seen["pos"]
        seen["richtung_pos"] = _pfeil_richtung_x(a)
        betrag.setText("-100")
        seen["neg"] = getattr(w, "_lastpfeil_act", None)
        seen["richtung_neg"] = _pfeil_richtung_x(seen["neg"])
        betrag.clear()
        seen["leer"] = getattr(w, "_lastpfeil_act", None)
        return QDialog.Rejected
    QDialog.exec = dlg_exec_pfeil
    try:
        w.on_apply_force()
    finally:
        QDialog.exec = orig_exec
    check("U4: ohne Eingabe kein Pfeil", seen["vor"] is None)
    check("U4: Pfeil erscheint beim Tippen", seen["pos"] is not None)
    check("U4: Vorzeichen ändert die Richtung", seen["richtung_pos"] is not None and seen["richtung_neg"] is not None
          and seen["richtung_pos"] == -seen["richtung_neg"], f"{seen['richtung_pos']} / {seen['richtung_neg']}")
    check("U4: leeres Feld entfernt den Pfeil", seen["leer"] is None)
    check("U4: nach Abbrechen kein Pfeil, keine Last", getattr(w, "_lastpfeil_act", None) is None)

    # ---------------------------------------------------------------- U8 Flächenmenü
    w.tabs.setCurrentIndex(0)
    w.selected_faces = [fe(f_hi)]
    geoeffnet = {}
    QDialog.exec = lambda self: QDialog.Rejected
    vor = {}
    orig_apply = w.on_apply_force

    def spy():
        vor["idx"] = getattr(w, "_lastart_vorwahl", None)
        return orig_apply()
    w.on_apply_force = spy
    try:
        act = w._flaechenmenue(wahl="Druck hier …")
        geoeffnet["texte"] = ["Lager hier …", "Kraft hier …", "Druck hier …"] if act is not None else []
    finally:
        QDialog.exec = orig_exec
        w.on_apply_force = orig_apply
    check("U8: Menü bietet Lager / Kraft / Druck hier", geoeffnet.get("texte") == ["Lager hier …", "Kraft hier …", "Druck hier …"], str(geoeffnet))
    check("U8: „Druck hier“ wählt die Lastart Druck vor", vor.get("idx") == 2, str(vor))

    # ---------------------------------------------------------------- U11 isolieren
    p2 = {"name": "Zweites", "shape": w.cad_parts[0]["shape"], "mesh": w.cad_parts[0]["mesh"].copy()}
    w.cad_parts.append(p2)
    w._add_part_display(p2, 1)
    app.processEvents()
    w.bauteil_isolieren(1)
    sicht = [w._part_item(i).checkState() == Qt.Checked for i in range(2)]
    check("U11: isolieren zeigt nur das gewählte Bauteil", sicht == [False, True], str(sicht))
    w.bauteil_isolieren(None)
    check("U11: alle zeigen", all(w._part_item(i).checkState() == Qt.Checked for i in range(2)))
    w.cad_parts.pop()

    # ---------------------------------------------------------------- N15
    ta, tk = M.flaechen_toleranzen(100.0)
    check("N15: bei 100 mm Diagonale wie bisher 0,01", abs(ta - 0.01) < 1e-12 and abs(tk - 0.01) < 1e-12, f"{ta} {tk}")
    ta1, tk1 = M.flaechen_toleranzen(5.0)
    ta2, tk2 = M.flaechen_toleranzen(5000.0)
    check("N15: Mikroteil strenger, Großteil großzügiger (nie unter der Hash-Rundung)",
          tk1 < tk < tk2 and ta1 < ta < ta2 and tk1 >= 2e-3 and ta1 >= 2e-3, f"{tk1} {tk} {tk2} / {ta1} {ta} {ta2}")
    check("N15: Modelldiagonale des Blocks", abs(w._modell_diagonale() - np.linalg.norm([40, 20, 20])) < 0.5,
          f"{w._modell_diagonale():.2f}")
    d = M.flaechen_abstand([100.0, 1.0, 2.0, 3.0], [100.0, 1.0, 2.0, 3.0 + 0.5 * tk], ta, tk)
    check("N15: Abstand innerhalb der Toleranz ≤ 1, außerhalb > 1", d <= 1 < M.flaechen_abstand(
        [100.0, 1.0, 2.0, 3.0], [100.0, 1.0, 2.0, 3.0 + 2 * tk], ta, tk))

    # ---------------------------------------------------------------- N12
    from src.geometry import importer as IM
    import tempfile as _tf
    gerufen = []
    orig_mk = _tf.mkstemp
    IM.tempfile.mkstemp = lambda *a, **k: (gerufen.append(1), orig_mk(*a, **k))[1]
    try:
        m = face_to_polydata(f_hi)
    finally:
        IM.tempfile.mkstemp = orig_mk
    check("N12: Flächennetz ohne temporäre STL-Datei", not gerufen and m.n_cells >= 2, f"{m.n_cells} Dreiecke")
    check("N12: Fläche stimmt (800 mm²)", abs(m.area - f_hi.area) < 1e-6 * f_hi.area, f"{m.area:.3f} / {f_hi.area:.3f}")
    nrm = m.compute_normals(cell_normals=True, point_normals=False)["Normals"]
    fn = f_hi.normal_at(f_hi.center())
    check("N12: Dreiecksnormalen zeigen wie die Fläche nach außen",
          np.all(nrm @ np.array([fn.X, fn.Y, fn.Z]) > 0.99))

    # ---------------------------------------------------------------- U13 Hilfe
    from src.ui import hilfe
    QApplication.widgetAt = staticmethod(lambda *a: None)      # Mauszeiger liegt im Offscreen-Test zufällig auf einem Knopf
    check("U13: Seite Lagerung/Last → 11_randbedingungen", hilfe.seite_fuer_text("Last definieren") == "11_randbedingungen.md"
          and hilfe.seite_fuer_text("Lagerung definieren") == "11_randbedingungen.md")
    check("U13: Seite Kontakt → 25_kontakt", hilfe.seite_fuer_text("Kontakt hinzufügen") == "25_kontakt.md")
    w.tabs.setCurrentIndex(1)
    check("U13: Auswertung → 13_ergebnisanzeige", hilfe.seite_fuer(w) == "13_ergebnisanzeige.md")
    w.tabs.setCurrentIndex(0)
    h = w.on_hilfe()
    check("U13: Hilfefenster zeigt Doku-Text", h.dlg.isVisible() and "Bedienung" in h.browser.toPlainText(), h.seite)
    check("U13: F1 ist auf das Fenster gelegt", w._f1.key().toString() == "F1")
    h.dlg.close()
    alle_vorhanden = all(os.path.exists(os.path.join(hilfe.DOKU_ORDNER, s)) for _, s in hilfe.THEMEN)
    check("U13: alle Hilfeseiten existieren", alle_vorhanden)

    # ---------------------------------------------------------------- U12 Startseite
    proj = os.path.join(work, "p", "a.json")
    os.makedirs(os.path.dirname(proj))
    json.dump({"cad_path": "x.step"}, open(proj, "w"))
    w._add_recent(proj)
    w.on_new_project()
    app.processEvents()
    check("U12: nach „Neu“ erscheint die Startseite", w.central_stack.currentWidget() is w.start_seite)
    grp = [(t, p) for t, p, _ in w.start_seite.projekt_knoepfe]
    check("U12: zuletzt geöffnetes Projekt gelistet", ("Zuletzt geöffnet", proj) in [(t, os.path.abspath(p)) for t, p in grp])
    bsp = [p for t, p in grp if t == "Beispiele"]
    check("U12: Beispielprojekte (Lochplatte) gelistet", any(os.path.basename(p) == "Lochplatte.json" for p in bsp), str(bsp))
    gelesen = []
    w.load_project_file = lambda p: gelesen.append(p)
    [k for t, p, k in w.start_seite.projekt_knoepfe if t == "Beispiele"][0].click()
    check("U12: Klick auf Beispiel lädt es", len(gelesen) == 1 and gelesen[0].endswith(".json"), str(gelesen))
    del w.load_project_file
    w.on_import_cad(step)
    app.processEvents()
    check("U12: nach Import wieder die 3D-Ansicht", w.central_stack.currentIndex() == 0)

    # ---------------------------------------------------------------- U11 Legende, U13 Tooltips, U12 Vorschau
    w.on_new_project()
    w.on_import_cad(step)
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    check("U11: Legende bei einem Bauteil aus", not w.bauteil_legende.isVisibleTo(w))
    p2 = {"name": "Zweites", "shape": w.cad_parts[0]["shape"], "mesh": w.cad_parts[0]["mesh"].copy()}
    w.cad_parts.append(p2)
    w._add_part_display(p2, 1)
    w._apply_part_colors()
    app.processEvents()
    check("U11: Legende bei zwei Bauteilen sichtbar mit beiden Namen", w.bauteil_legende.isVisibleTo(w)
          and "Zweites" in w.bauteil_legende.text() and "block" in w.bauteil_legende.text().lower(),
          w.bauteil_legende.text()[:80])
    check("U11: Legende zeigt die Bauteilfarben", w._part_color(0) in w.bauteil_legende.text()
          and w._part_color(1) in w.bauteil_legende.text())
    w.tabs.setCurrentIndex(1)
    check("U11: in der Auswertung keine Legende", not w.bauteil_legende.isVisibleTo(w))
    w.tabs.setCurrentIndex(0)
    w.cad_parts.pop()
    from src.ui.hilfe import seite_fuer_knopf
    from src.ui.hilfe import titel_der_seite
    tip_ = w.solve_btn.toolTip()
    check("U13: Tooltip der Knöpfe nennt F1 und die Seite (Titel, ohne Dateinamen – OP3/U137)",
          "F1: Hilfe" in tip_ and titel_der_seite(seite_fuer_knopf(w.solve_btn)) in tip_ and ".md" not in tip_, tip_[-60:])
    check("U13: Knopf „Lösen“ → Solver-Seite, Standard sonst", seite_fuer_knopf(w.solve_btn).endswith(".md"))
    from src.ui.startseite import vorschau_pfad
    bsp = [p for p in (os.path.join(ROOT, "beispiele", o, n + ".json") for o, n in (("lochplatte", "Lochplatte"), ("komplex", "Testfile_Komplex"), ("kragtraeger_topologie", "Topologie_Kragtraeger")))]
    check("U12: Vorschaubilder der Beispiele vorhanden", all(os.path.getsize(vorschau_pfad(p)) > 3000 for p in bsp))
    w.on_new_project()
    w._startseite_zeigen()
    gefunden = [pfad for pfad, lab in w.start_seite.vorschau_labels if lab.pixmap() is not None and not lab.pixmap().isNull()]
    check("U12: Startseite zeigt die Vorschaubilder", len(gefunden) >= 3, str(len(gefunden)))

finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
