# testart: gpu
"""Bedienoberfläche ab v3.8.0 (dokumentation/34_ui.md) über die echte GUI (offscreen), am Validierungsfall K3
(zwei Würfel, reibungsfreier Kontakt, Druck 100 MPa). Aufruf: venv\\Scripts\\python.exe tests\\test_ui.py

Geprüft: Werkzeugleiste (Gruppen je Tab, Icons, Tastenkürzel), Schrittleiste, Schwerkraft als Last ohne Flächenwahl
(Baum, Eigenschaften, Entf), Ergebnisart in zwei Stufen, Min/Max-Fähnchen (Wert und Lage = Extrem der sichtbaren
Fläche, mit Schnitt inkl. Schnittfläche, aus), Kontaktstatus, Warnung bei der Spannungsunsicherheit, Streckgrenzen-Ampel, frei
eingetippte Voxelzahl, Ressourcenauswertung nach dem Lösen, zuletzt geöffnete Projekte, Statusleiste.
"""
import os
import sys
import json
import shutil
import tempfile
import time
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


from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QToolButton, QPushButton, QLabel   # noqa: E402
from PySide6.QtCore import QSettings, Qt, QTimer                                             # noqa: E402
from PySide6.QtTest import QTest                                                     # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src.fenster.ergebnis import ROTATION_NAME as ROTATION_NAME_        # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ui_")
# zuletzt geöffnete Projekte nicht in die Registry des Nutzers schreiben
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

try:
    # ------------------------------------------------------------------ Start: Leiste, Icons, Tabs
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    app.processEvents()
    btns = [b for b in w.findChildren(QToolButton) if b.property("icon_name")]
    check("Leiste: Knöpfe mit Icon", len(btns) >= 20 and all(not b.icon().isNull() for b in btns), f"{len(btns)} Knöpfe")
    check("Leiste: Tastenkürzel", w.solve_btn.shortcut().toString() == "F5" and w.save_btn.shortcut().toString() == "Ctrl+S"
          and w.minmax_btn.shortcut().toString() == "M" and w.clip_action_btn.shortcut().toString() == "S")
    vis = lambda b: b.isVisibleTo(w)                                   # noqa: E731
    # v5 (UI1): sieben Reiter, das Band zeigt je Reiter nur dessen Gruppen; Ansicht/Schnellzugriff immer
    immer = ("save_btn", "new_btn", "undo_btn", "clip_action_btn", "screenshot_btn", "view_btn", "settings_btn",
             "solve_btn", "measure_btn")   # „Rechnen“ steht in der Kopfzeile: aus jedem Reiter erreichbar; UI3: „Messen“ oben neben der Deckkraft
    REITER = {
        0: ("import_btn", "swap_btn", "geo_edit_btn"),
        1: ("material_btn", "bezug_btn", "contact_detect_btn", "contact_btn", "contact_del_btn"),
        2: ("force_btn", "support_btn", "gravity_btn", "delete_bc_btn", "add_case_btn", "del_case_btn", "schritte_btn"),
        3: ("voxelize_btn", "grid_btn", "res_preset_combo"),   # PR7: die Gruppe „Exact-Netz“ erscheint nur im Modus Exact (eigener Abschnitt unten)
        4: ("topo_btn",),
        5: ("minmax_btn", "principal_btn", "anim_btn", "point_inspector_btn", "path_btn", "submodel_btn",
            "konvergenz_btn", "snapshot_btn", "compare_btn"),
        6: ("report_btn", "report_edit_btn", "export_vtu_btn", "export_csv_btn", "export_step_btn"),
    }
    alle = {n for v in REITER.values() for n in v}
    fehler = []
    for k, soll in REITER.items():
        w.set_reiter(k)
        app.processEvents()
        for n in alle | set(immer):
            ist = vis(getattr(w, n))
            if ist != (n in soll or n in immer):
                fehler.append(f"Reiter {k + 1}: {n} {'sichtbar' if ist else 'unsichtbar'}")
        if w.tabs.currentIndex() != (0 if k < 4 else 1):
            fehler.append(f"Reiter {k + 1}: Dock-Seite {w.tabs.currentIndex()}")
    check("Leiste je Reiter: genau die Gruppen des Reiters sichtbar (7 Reiter), Ansicht/Schnellzugriff immer", not fehler,
          "; ".join(fehler[:6]))
    check("Reiter: Dock-Reiterleiste verborgen, Modus Rapid, Modus Exact wählbar (PR7; früher gesperrt)",
          not w.tabs.tabBar().isVisibleTo(w) and w.praezise_vorschau_btn.isEnabled() and w.modus == "schnell"
          and w.modus_praezise_btn.isEnabled() and "Rapid" in w.sb_modus.text())
    # Wechsel per Tastatur: Strg+1…7, Alt+Pfeil, Strg+Tab, Pfeiltasten auf der Reiterleiste, Klick
    w.set_reiter(0)
    QTest.keyClick(w, Qt.Key_5, Qt.ControlModifier)
    r_strg5 = w._reiter
    QTest.keyClick(w, Qt.Key_Right, Qt.AltModifier)
    r_alt_r = w._reiter
    QTest.keyClick(w, Qt.Key_Left, Qt.AltModifier)
    QTest.keyClick(w, Qt.Key_Left, Qt.AltModifier)
    r_alt_l = w._reiter
    QTest.keyClick(w, Qt.Key_Tab, Qt.ControlModifier)
    r_tab = w._reiter
    QTest.keyClick(w, Qt.Key_Tab, Qt.ControlModifier | Qt.ShiftModifier)
    r_btab = w._reiter
    check("Reiter per Tastatur: Strg+5, Alt+Pfeil rechts/links, Strg+Tab / Strg+Umschalt+Tab",
          (r_strg5, r_alt_r, r_alt_l, r_tab, r_btab) == (4, 5, 3, 4, 3), f"{(r_strg5, r_alt_r, r_alt_l, r_tab, r_btab)}")
    w.step_bar.buttons["bcs"].click()                                  # Klick auf den Reiter 3: Fokus auf die Leiste
    app.processEvents()
    r_klick = w._reiter
    QTest.keyClick(w.step_bar, Qt.Key_Right)
    QTest.keyClick(w.step_bar, Qt.Key_Right)
    r_rechts = w._reiter
    QTest.keyClick(w.step_bar, Qt.Key_Left)
    r_links = w._reiter
    QTest.keyClick(w.step_bar, Qt.Key_End)
    r_ende = w._reiter
    QTest.keyClick(w.step_bar, Qt.Key_Right)                           # am Ende bleibt es beim letzten Reiter
    r_rand = w._reiter
    QTest.keyClick(w.step_bar, Qt.Key_Home)
    r_pos1 = w._reiter
    check("Reiter per Klick und Pfeiltasten auf der Leiste (Links/Rechts, Pos1/Ende, ohne Umlauf)",
          (r_klick, r_rechts, r_links, r_ende, r_rand, r_pos1) == (2, 4, 3, 6, 6, 0)
          and w.step_bar.buttons["import"].property("aktiv") == "true" and w.step_bar.buttons["bcs"].property("aktiv") == "false",
          f"{(r_klick, r_rechts, r_links, r_ende, r_rand, r_pos1)}")
    # Pfeil links/rechts auch, wenn der Fokus woanders liegt (Programmstart: 3D-Ansicht); nicht in Eingabefeldern
    w.activateWindow()
    w.set_reiter(2)
    w.plotter.interactor.setFocus()
    app.processEvents()
    fokus_3d = type(app.focusWidget()).__name__
    QTest.keyClick(app.focusWidget() or w, Qt.Key_Right)
    r_3d_r = w._reiter
    QTest.keyClick(app.focusWidget() or w, Qt.Key_Left)
    QTest.keyClick(app.focusWidget() or w, Qt.Key_Left)
    r_3d_l = w._reiter
    w.voxel_count_edit.setFocus()
    app.processEvents()
    QTest.keyClick(w.voxel_count_edit, Qt.Key_Left)
    r_feld = w._reiter
    check("Reiter per Pfeil links/rechts auch bei Fokus in der 3D-Ansicht; im Eingabefeld bleibt der Reiter (Pfeile für den Cursor)",
          (r_3d_r, r_3d_l, r_feld) == (3, 1, 1), f"Fokus {fokus_3d}: {(r_3d_r, r_3d_l, r_feld)}")
    w.set_reiter(0)
    w.set_reiter(0)
    check("Rechnen aus jedem Reiter erreichbar (Knopf in der Kopfzeile, F5)",
          all((w.set_reiter(k) or True) and vis(w.solve_btn) and w.solve_btn.isEnabled() for k in range(7))
          and w.solve_btn.shortcut().toString() == "F5")
    w.set_reiter(0)
    w.tabs.setCurrentIndex(1)                                          # Code setzt die Dock-Seite: Reiter folgt (Ergebnisse)
    app.processEvents()
    ok_seite1 = w._reiter == 5
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    check("Dock-Seite direkt gesetzt (Rechnen, Projekt laden): Reiter folgt (Ergebnisse 6 / zurück Lasten & Lager 3)",
          ok_seite1 and w._reiter == 2, f"{ok_seite1}, {w._reiter}")
    w.set_reiter(0)

    check("Schwerkraft nicht mehr in der Leiste", not w.gravity_checkbox.isVisibleTo(w) and not w.grav_z.isVisibleTo(w))
    check("Deckkraft: Schieber nur einmal (CAD in beiden Tabs gleich)", w.slider_cad_eval is w.slider_cad)

    # ------------------------------------------------------------------ Projekt laden (K3), Schrittleiste
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "K3_Kontakt_Bloecke_Druck.json"), encoding="utf-8"))
    pdir = os.path.join(work, "projekt")
    os.makedirs(pdir)
    shutil.copy(os.path.join(cases, d["cad_path"]), pdir)
    d["cad_path"] = os.path.join(pdir, os.path.basename(d["cad_path"]))
    proj = os.path.join(pdir, "k3.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (proj, ""))
    w._update_steps()
    st0 = {k: b.property("state") for k, b in w.step_bar.buttons.items()}
    w.on_load_project()
    app.processEvents()
    w._update_steps()
    st1 = {k: b.property("state") for k, b in w.step_bar.buttons.items()}
    # Laden eines Projekts erzeugt das Voxelnetz gleich mit → danach ist Lösen der nächste Schritt
    check("Schrittleiste: leer → Import ist dran; geladen → Import/Material/RB/Netz erledigt, Lösen dran",
          st0["import"] == "current" and all(st1[k] == "done" for k in ("import", "material", "bcs", "mesh"))
          and st1["solve"] == "current",
          f"{st0['import']} / {st1}")
    check("Zuletzt geöffnet: Projekt in der Liste", os.path.normcase(os.path.abspath(proj)) in
          [os.path.normcase(p) for p in w._recent_projects()])
    w._fill_recent_menu()
    check("Zuletzt geöffnet: Menü am Öffnen-Knopf", any(proj in a.text() for a in w.recent_menu.actions()))

    # ------------------------------------------------------------------ Speichern direkt / Speichern unter, Fenstergröße
    fragen = []
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (fragen.append(a[2] if len(a) > 2 else "") or proj, ""))
    w.on_save_project(direkt=True)
    n_direkt = len(fragen)
    w.on_save_project()
    n_unter = len(fragen) - n_direkt
    check("Speichern: mit bekannter Projektdatei ohne Dateidialog; „Speichern unter“ fragt nach dem Ziel",
          n_direkt == 0 and n_unter == 1 and hasattr(w, "save_unter_action"), f"{n_direkt} / {n_unter}")
    mh = w.minimumSizeHint()
    check("Fenster: Mindestgröße klein (passt auf jeden Bildschirm, wächst nicht mit dem Modell/Reiter)",
          mh.width() < 900 and mh.height() < 600, f"{mh.width()} x {mh.height()}")
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (proj, ""))

    # ------------------------------------------------------------------ Voxelzahl eintippen
    res0 = w.res_spinbox.value()
    w.voxel_count_edit.setText("50 k")
    w._on_voxel_count_entered()
    vol, ext = w._cad_volume_and_extent()
    pitch = ext / w.res_spinbox.value()
    n = vol / pitch ** 3
    check("Voxelzahl eingetippt („50 k“) → Kante angepasst, ≈ 50 000 Voxel", 0.85 * 5e4 < n < 1.15 * 5e4
          and w.res_spinbox.value() != res0, f"Kante {w.res_spinbox.value()} Voxel, ≈ {n:.0f} Voxel")
    check("Netz-Schätzung sichtbar", "Voxel" in w.voxel_estimate_label.text() and "GB GPU" in w.voxel_estimate_label.text(),
          w.voxel_estimate_label.text())
    w.res_spinbox.setValue(res0)                                        # wieder wie im Fall (Ergebnis wie K3)

    # ------------------------------------------------------------------ Schwerkraft als Last (ohne Flächenwahl)
    w.clear_selection()
    w.set_reiter(2)                                    # UA5: Schwerkraft steht im Baum nur im Reiter „Lasten & Lager“
    w.on_add_gravity()
    row = w._gravity_row()
    check("Schwerkraft: Kachel legt Eintrag im Baum an – ohne gewählte Fläche", row >= 0 and w.gravity_checkbox.isChecked()
          and "9,81" in w.setup_model.item(row).text(), w.setup_model.item(row).text() if row >= 0 else "")
    w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
    app.processEvents()
    texts = [w.prop_layout.itemAt(i).widget().text() for i in range(w.prop_layout.count())
             if w.prop_layout.itemAt(i).widget() is not None and hasattr(w.prop_layout.itemAt(i).widget(), "text")]
    check("Schwerkraft: Eigenschaftsfeld mit Richtung/Entfernen", any("Schwerkraft entfernen" in t for t in texts))
    w.grav_z.setText("-20")
    w._sync_gravity_item()
    check("Schwerkraft: Baumtext folgt dem Wert", "-20" in w.setup_model.item(w._gravity_row()).text())
    w.setup_tree.setFocus()
    w.setup_tree.setCurrentIndex(w.setup_model.index(w._gravity_row(), 0))
    QTest.keyClick(w.setup_tree, Qt.Key_Delete)
    app.processEvents()
    check("Schwerkraft: Entf löscht sie", w._gravity_row() < 0 and not w.gravity_checkbox.isChecked())
    w.grav_z.setText("-9.81")
    w.set_reiter(0)

    # ------------------------------------------------------------------ Lösen, Ressourcen, Statusleiste
    w.on_voxelize()
    w.on_solve()
    app.processEvents()
    check("Lösen: Ergebnis da", w.computed_results is not None and w.tabs.currentIndex() == 1)
    w._update_steps()
    # Sichtbarkeit je Reiter: Standard Geometrie (1–3), Voxelnetz (4), Ergebnis (5–7); Haken im Baum bleiben unverändert
    def cad_an():                                   # alle Bauteile mit gesetztem Haken sind zu sehen (mindestens eines)
        akt = [a for i, a in enumerate(w.actors["cad"]) if w._part_item(i // 2).checkState() == Qt.Checked]
        return bool(akt) and all(a.GetVisibility() for a in akt)
    def vox_an():
        return all(a.GetVisibility() for a in w.actors["voxel"])
    haken0 = w._part_item(0).checkState() == Qt.Checked
    sicht = {}
    for k in range(7):
        w.set_reiter(k)
        app.processEvents()
        sicht[k] = (cad_an(), vox_an(), w._part_item(0).checkState() == Qt.Checked)
    check("Sichtbarkeit je Reiter: 1–3 Geometrie, 4 Voxelnetz, 5–7 Ergebnis; Haken am Modell bleibt immer gesetzt",
          haken0 and all(sicht[k][0] and not sicht[k][1] for k in (0, 1, 2)) and sicht[3][1]
          and all((not sicht[k][0]) and not sicht[k][1] for k in (4, 5, 6)) and all(v[2] for v in sicht.values()),
          str(sicht) + f" Deckkraft {[a.GetProperty().GetOpacity() for a in w.actors['cad']]} Haken {[w._part_item(i).checkState() for i in range(len(w.cad_parts))]} Wunsch {getattr(w, '_sicht_cad', None)}")
    w.set_reiter(5)
    vi = next(w.setup_model.item(r) for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).data() == "voxel")
    vi.setCheckState(Qt.Checked)                                       # Voxelnetz einblenden (Haken im Modellbaum)
    app.processEvents()
    vox_ein = vox_an()
    w._haken_klick = True                                              # wie ein Mausklick auf den Haken
    w._part_item(0).setCheckState(Qt.Unchecked)
    w._part_item(0).setCheckState(Qt.Checked)                          # Geometrie einblenden
    w._haken_klick = False
    app.processEvents()
    check("Haken überschreiben den Standard: Voxelnetz und Geometrie im Reiter Ergebnisse einblendbar, Haken bleiben",
          vox_ein and cad_an() and vi.checkState() == Qt.Checked, f"{vox_ein} {cad_an()}")
    vi.setCheckState(Qt.Unchecked)
    w._sicht_cad = None
    w.set_reiter(5)
    check("Schrittleiste nach dem Lösen: alles erledigt",
          all(b.property("state") == "done" for b in w.step_bar.buttons.values()))
    r = w.last_resources
    check("Ressourcen: GPU-Speicher, Rechenzeit und Verfeinerungsangabe",
          r is not None and r.get("gpu_peak", 0) > 0 and "GPU-Speicher" in r["text"] and "Rechenzeit" in r["text"]
          and ("Feiner möglich" in r["text"] or "Feiner kaum" in r["text"] or "zu knapp" in r["text"]),
          (r or {}).get("text", "").replace("\n", " | "))
    check("Statusleiste: Voxel, Rechnung, GPU", w.sb_solve.isVisibleTo(w) and "konvergiert" in w.sb_solve.text()
          and "GPU" in w.sb_gpu.text(), f"{w.sb_solve.text()} {w.sb_gpu.text()}")
    check("Auswertungsbaum: Eintrag Ressourcen", any(w.eval_model.item(i).data() == "resources"
                                                    for i in range(w.eval_model.rowCount())))

    # ------------------------------------------------------------------ Ergebnisart in zwei Stufen
    groups = [w.result_group_combo.itemData(i) for i in range(w.result_group_combo.count())]
    check("Ergebnisart: Gruppen", groups[:3] == ["Verschiebung", "Spannung", "Dehnung"] and "Kontakt" in groups
          and "Unsicherheit" in groups, groups)
    w.result_group_combo.setCurrentIndex(groups.index("Spannung"))
    app.processEvents()
    items = [w.result_item_combo.itemText(i) for i in range(w.result_item_combo.count())]
    check("Ergebnisart: Spannung → Von-Mises zuerst, dann Worst Principal", items[:2] == ["Von-Mises", "Worst Principal"]
          and w.result_combo.currentText() == "Spannung Von-Mises (MPa)", items[:4])
    w.result_combo.setCurrentText("Hauptspannung S3 (MPa)")               # im Programm gesetzt → Auswahl folgt
    app.processEvents()
    check("Ergebnisart: Auswahl folgt der Ergebnisart", w.result_group_combo.currentData() == "Spannung"
          and w.result_item_combo.currentData() == "Hauptspannung S3 (MPa)")

    # ------------------------------------------------------------------ Min/Max-Fähnchen
    def shown_values(name):
        vals = [np.asarray(m.point_data[name]) for m in w._visible_result_meshes() if name in m.point_data]
        v = np.concatenate(vals)
        return np.nanmin(v), np.nanmax(v)

    w.result_combo.setCurrentText("Spannung ZZ (MPa)")
    app.processEvents()
    ext = w.minmax_values
    lo, hi = shown_values("Spannung ZZ (MPa)")
    check("Min/Max: Fähnchen an (Standard), Werte = Extrem der angezeigten Fläche",
          w.minmax_btn.isChecked() and len(w.actors.get("minmax", [])) == 4 and np.isclose(ext["max"][1], hi)
          and np.isclose(ext["min"][1], lo), f"Min {ext['min'][1]:.2f} Max {ext['max'][1]:.2f} MPa")
    surf = w._visible_result_meshes()[0]
    d_max = np.min(np.linalg.norm(np.asarray(surf.points) - ext["max"][0], axis=1))
    check("Min/Max: Fähnchen sitzt auf einem Punkt der Fläche", d_max < 1e-6, f"{d_max:.2e} mm")
    caps = [a for a in w.actors["minmax"] if a.IsA("vtkCaptionActor2D")]
    check("Min/Max: Schilder mit Wert und Einheit", len(caps) == 2 and all("MPa" in c.GetCaption() for c in caps)
          and any(c.GetCaption().startswith("Max:") for c in caps), [c.GetCaption() for c in caps])
    w.clip_action_btn.setChecked(True)
    w.on_clip_toggled(True)
    app.processEvents()
    lo2, hi2 = shown_values("Spannung ZZ (MPa)")
    ext2 = w.minmax_values
    n_mesh = len(w._visible_result_meshes())
    check("Min/Max mit Schnitt: Außenfläche + Schnittfläche zählen", n_mesh == 2 and np.isclose(ext2["max"][1], hi2)
          and np.isclose(ext2["min"][1], lo2), f"{n_mesh} Flächen, Max {ext2['max'][1]:.2f}")
    w.clip_action_btn.setChecked(False)
    w.on_clip_toggled(False)
    w.minmax_btn.setChecked(False)
    app.processEvents()
    check("Min/Max aus: keine Fähnchen", not w.actors.get("minmax"))
    w.minmax_btn.setChecked(True)
    app.processEvents()
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    check("Min/Max: nur in der Auswertung sichtbar", all(not a.GetVisibility() for a in w.actors.get("minmax", [])))
    w.tabs.setCurrentIndex(1)
    app.processEvents()

    # Hauptspannungs-Kreuze (v3.13.2, Roadmap I3.9): K3 ist einachsig auf Druck (σzz = −100 MPa) -> an den
    # Seitenflächen blaue, senkrechte Striche (z), keine nennenswerten Zugstriche
    w.principal_btn.setChecked(True)
    app.processEvents()
    pa = w.actors.get("principal", [])
    g_ = pa[0].mapper.dataset if pa else None
    if g_ is not None and g_.GetNumberOfCells():
        import pyvista as _pv
        g_ = _pv.wrap(g_)
        seg = np.diff(np.asarray(g_.points).reshape(-1, 2, 3), axis=1)[:, 0]
        lng = np.linalg.norm(seg, axis=1)
        big = lng > 0.5 * lng.max()
        blue = np.all(np.asarray(g_.cell_data["rgb"]) == [31, 119, 180], axis=1)
        zdir = np.abs(seg[:, 2]) > 0.95 * lng
        okp = big.sum() > 20 and np.all(blue[big]) and zdir[big].mean() > 0.95
        info = f"{g_.n_cells} Striche, lange: {int(big.sum())}, davon blau {int(blue[big].sum())}, senkrecht {zdir[big].mean():.2f}"
    else:
        okp, info = False, "keine Striche"
    check("Hauptspannungen: K3 Druck -> lange Striche blau und senkrecht (z)", okp, info)
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    check("Hauptspannungen: nur in der Auswertung sichtbar", all(not a.GetVisibility() for a in w.actors.get("principal", [])))
    w.tabs.setCurrentIndex(1)
    w.principal_btn.setChecked(False)
    app.processEvents()
    check("Hauptspannungen aus: keine Striche", not w.actors.get("principal"))

    # Explosionsdarstellung (v3.13.2, Roadmap I3.10): K3 = zwei Blöcke übereinander -> in z auseinander
    w.explode_btn.setChecked(True)
    app.processEvents()
    ex = w.actors.get("explode", [])
    pos = [np.array(a.GetPosition()) for a in ex]
    cadp = [np.array(a.GetPosition()) for a in w.actors.get("cad", [])]
    okx = (len(ex) == 2 and abs(pos[0][2] + pos[1][2]) < 1e-9 and abs(pos[0][2]) > 1.0
           and np.allclose([p_[:2] for p_ in pos], 0) and not w.actors["results"][0].GetVisibility()
           and any(np.linalg.norm(c_) > 1.0 for c_ in cadp)
           and all(not a.GetVisibility() for a in w.actors.get("minmax", [])))
    check("Explosion: zwei Bauteile in z auseinander (Ergebnis je Bauteil, CAD verschoben, Min/Max aus)", okx,
          f"{len(ex)} Teile, Versatz {[round(float(p_[2]), 2) for p_ in pos]} mm")
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    check("Explosion: auch im Setup verschoben (ab v4.3.0, B2), Voxelnetz dort aus; Flächenwahl rechnet den Versatz zurück",
          any(np.linalg.norm(a.GetPosition()) > 1.0 for a in w.actors.get("cad", []))
          and all(not a.GetVisibility() for a in w.actors.get("voxel", [])))
    w.tabs.setCurrentIndex(1)
    w.explode_btn.setChecked(False)
    app.processEvents()
    check("Explosion aus: alles wieder an seinem Platz",
          not w.actors.get("explode") and w.actors["results"][0].GetVisibility()
          and all(np.allclose(a.GetPosition(), 0) for a in w.actors.get("cad", [])))

    # ------------------------------------------------------------------ Kontaktstatus
    w.result_combo.setCurrentText(M.CONTACT_STATUS_NAME)
    app.processEvents()
    s = w._visible_result_meshes()[0]
    v = np.asarray(s.point_data[M.CONTACT_STATUS_NAME])
    fin = v[np.isfinite(v)]
    check("Kontaktstatus: angeboten und angezeigt (K3: Kontakt überall geschlossen)",
          w.active_scalar == M.CONTACT_STATUS_NAME and len(fin) > 0 and set(np.unique(fin)) <= {0.0, 1.0, 2.0}
          and np.mean(fin == 1.0) > 0.95, f"{len(fin)} Punkte, Anteil geschlossen {np.mean(fin == 1.0):.3f}")
    check("Kontaktstatus: keine Min/Max-Fähnchen (Kategorie, kein Messwert)", not w.actors.get("minmax"))

    # ------------------------------------------------------------------ Warnung Spannungsunsicherheit (Vorgabe Nutzer)
    w.result_combo.setCurrentText("Spannungsunsicherheit (%)")
    app.processEvents()
    bars = list(getattr(w.plotter, "scalar_bars", {}).keys())
    gi = [w.result_group_combo.itemData(i) for i in range(w.result_group_combo.count())].index("Unsicherheit")
    check("Spannungsunsicherheit: Warnfeld sichtbar, Farbskala „grober Schätzer“, Statuszeile, Tooltip",
          w.uncertainty_banner.isVisibleTo(w) and "grober Schätzer" in w.uncertainty_banner.text()
          and "10–70 %" in w.uncertainty_banner.text() and any("grober Schätzer" in b for b in bars)
          and "grober Schätzer" in w.statusBar().currentMessage()
          and "grober Schätzer" in str(w.result_group_combo.itemData(gi, Qt.ToolTipRole))
          and "grober Schätzer" in w.result_item_combo.toolTip(), bars)
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    app.processEvents()
    check("Spannungsunsicherheit: Warnung verschwindet bei anderer Ergebnisart",
          not w.uncertainty_banner.isVisibleTo(w) and not any("grober Schätzer" in b for b in w.plotter.scalar_bars.keys()))

    # ------------------------------------------------------------------ Verformung: Skalierung, Animation, Farbstufen (v3.9.0)
    import time as _time
    check("Skalierung: Zahlen eintippen zeichnet erst nach Enter neu", not w.scale_spinbox.keyboardTracking())
    # alle Zahlenfelder, die neu zeichnen oder neu schätzen: erst nach Enter/Verlassen (Vorgabe Nutzer, v3.12.0)
    _sb = {"Kante": w.res_spinbox, "Skalierung": w.scale_spinbox, "Farbe min": w.clim_min, "Farbe max": w.clim_max,
           "Farbstufen": w.color_steps_spin}
    check("Zahlenfelder: kein Neuzeichnen bei jeder Ziffer", not any(s.keyboardTracking() for s in _sb.values()),
          ", ".join(k for k, s in _sb.items() if s.keyboardTracking()))
    for cad in (True, False):
        w.cad_result_checkbox.setChecked(cad)
        app.processEvents()
        surf0 = w.result_surface
        w.scale_spinbox.setValue(500)
        app.processEvents()
        s_ = w.result_surface
        u_ = np.asarray(s_.point_data["Verschiebung"])
        base = (w._cad_result_cache["base"] if cad else None)
        if base is None:                               # Voxelansicht: unverformte Hülle aus dem Voxelnetz
            base = np.asarray(s_.points) - 500.0 * u_
        dev = np.abs(np.asarray(s_.points) - (base + 500.0 * u_)).max()
        check(f"Skalierung {'CAD' if cad else 'Voxel'}: Fläche nur verschoben (gleiche Fläche, Punkte = unverformt + 500·u)",
              s_ is surf0 and dev < 1e-6 and w.actors["results"][0].mapper.GetInput().GetNumberOfPoints() == s_.n_points,
              f"Abw. {dev:.1e} mm")
        w.scale_spinbox.setValue(1)
        app.processEvents()
    w.cad_result_checkbox.setChecked(True)
    app.processEvents()
    w.scale_spinbox.setValue(200)
    app.processEvents()
    w.anim_btn.setChecked(True)
    t0 = _time.time()
    pts_seen = []
    while _time.time() - t0 < 1.5:
        app.processEvents()
        pts_seen.append(float(np.asarray(w.result_surface.points)[:, 2].max()))
    w.anim_btn.setChecked(False)
    app.processEvents()
    u_ = np.asarray(w.result_surface.point_data["Verschiebung"])
    dev = np.abs(np.asarray(w.result_surface.points) - (w._cad_result_cache["base"] + 200.0 * u_)).max()
    check("Animation: Bilder laufen, Form bewegt sich, danach wieder Skalierung 200",
          w._anim_frames >= 5 and np.ptp(pts_seen) > 0 and dev < 1e-6 and len(w.actors.get("minmax", [])) == 4,
          f"{w._anim_frames} Bilder, je {1000 * w._anim_time / max(w._anim_frames, 1):.0f} ms, Abw. {dev:.1e}")
    w.scale_spinbox.setValue(1)
    w.color_steps_spin.setValue(10)
    app.processEvents()
    lut = w.actors["results"][0].mapper.lookup_table
    check("Farbstufen 10: Farbtabelle mit 10 Farben", lut.n_values == 10)
    w.result_combo.setCurrentText("Verschiebung (mm)")
    app.processEvents()
    check("Farbstufen bleiben beim Wechsel der Ergebnisart", w.actors["results"][0].mapper.lookup_table.n_values == 10)
    w.color_steps_spin.setValue(0)
    app.processEvents()
    check("Farbstufen 0: stufenlos (256 Farben)", w.actors["results"][0].mapper.lookup_table.n_values == 256)
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    app.processEvents()

    # ------------------------------------------------------------------ Schnittkräfte (v3.10.0, Doku 14)
    # K3: 100 MPa auf 20 x 20 mm → Schnitt waagerecht durch Würfel A: N = −40 000 N (Druck), Q ≈ 0, Momente ≈ 0
    w.clip_plane.SetNormal(0.0, 0.0, 1.0)
    w.clip_plane.SetOrigin(10.0, 10.0, 10.0)
    w.clip_action_btn.setChecked(True)
    w.on_clip_toggled(True)
    app.processEvents()
    sf = getattr(w, "section_forces", None)
    rows = [w.eval_model.item(i) for i in range(w.eval_model.rowCount()) if w.eval_model.item(i).data() == "section_forces"]
    check("Schnittkräfte: Eintrag im Baum, N = −40 000 N (±1 %), Q und Momente ≈ 0",
          sf is not None and len(rows) == 1 and abs(sf["N"] / -40000.0 - 1) < 0.01 and sf["Q"] < 0.01 * 40000
          and abs(sf["M_t"]) < 1e-3 * 40000 * 20 and sf["M_b"] < 1e-2 * 40000 * 20,
          f"N {sf['N']:.1f} N, Q {sf['Q']:.2f} N, M_b {sf['M_b']:.1f}, M_t {sf['M_t']:.2f} Nmm" if sf else "keine")
    w.clip_action_btn.setChecked(False)
    w.on_clip_toggled(False)
    app.processEvents()
    check("Schnittkräfte: ohne Schnitt kein Eintrag",
          not any(w.eval_model.item(i).data() == "section_forces" for i in range(w.eval_model.rowCount())))

    # ------------------------------------------------------------------ Wert unter der Maus (v3.10.0)
    ren = w.plotter.renderer
    c = np.asarray(w.result_surface.center)
    ren.SetWorldPoint(c[0], c[1], c[2], 1.0)
    ren.WorldToDisplay()
    dx, dy, _ = ren.GetDisplayPoint()
    w._hover_xy = (int(dx), int(dy))
    w._hover_value()
    check("Wert unter der Maus: Statusleiste zeigt Ergebnisart, Wert und Ort", w.sb_hover.isVisibleTo(w)
          and "MPa" in w.sb_hover.text() and "bei (" in w.sb_hover.text(), w.sb_hover.text())

    # ------------------------------------------------------------------ Ansichten speichern, Farbskala anklicken (v3.10.0)
    cam = w.plotter.renderer.GetActiveCamera()
    pos0 = np.array(cam.GetPosition())
    w.save_view("Test-Ansicht")
    cam.Azimuth(40); cam.Elevation(20)
    w.plotter.render()
    moved = np.linalg.norm(np.array(cam.GetPosition()) - pos0)
    w.restore_view("Test-Ansicht")
    back = np.linalg.norm(np.array(cam.GetPosition()) - pos0)
    views_saved = w._collect_project_data("x.stp").get("views", [])
    check("Ansichten: speichern, verdrehen, wiederherstellen, im Projekt", moved > 1.0 and back < 1e-6
          and any(v["name"] == "Test-Ansicht" for v in views_saved), f"verdreht {moved:.2f}, zurück {back:.1e} mm")
    x0, y0, x1, y1 = w._scalar_bar_box(list(w.plotter.scalar_bars.values())[0])
    bx, by = (x0 + x1) / 2, (y0 + y1) / 2
    check("Farbskala: Klick auf die Skala wird erkannt, daneben nicht", w._scalar_bar_hit(bx, by) and not w._scalar_bar_hit(5, 5),
          f"Skala bei ({bx:.0f}, {by:.0f})")
    w.edit_color_range(50.0, 120.0)
    rng = w.actors["results"][0].mapper.scalar_range
    check("Farbskala: Min/Max gesetzt, manuelle Skala an", w.use_custom_clim.isChecked() and abs(rng[0] - 50) < 1e-9
          and abs(rng[1] - 120) < 1e-9, f"{rng}")
    w.use_custom_clim.setChecked(False)
    w.update_clim_only()

    # ------------------------------------------------------------------ Pfadauswertung (v3.10.0)
    s_, v_, nm = w.path_values([20.0, 20.0, 0.5], [20.0, 20.0, 39.5], name="Spannung ZZ (MPa)")
    check("Pfad senkrecht durch beide Würfel: sigma_zz = −100 MPa überall (±3 %), kein Wert fehlt",
          np.all(np.isfinite(v_)) and np.max(np.abs(v_ / -100.0 - 1)) < 0.03 and abs(s_[-1] - 39.0) < 1e-9,
          f"{np.nanmin(v_):.2f} … {np.nanmax(v_):.2f} MPa über {s_[-1]:.1f} mm")
    w.path_btn.setChecked(True)
    surf_pts = np.asarray(w.result_surface.points)
    w.on_pick(surf_pts[np.argmin(surf_pts[:, 2])])
    w.on_pick(surf_pts[np.argmax(surf_pts[:, 2])])
    app.processEvents()
    csv = os.path.join(work, "pfad.csv")
    last = getattr(w, "_path_last", None)
    if last is not None:
        w.save_path_csv(csv, *last)
    check("Pfad per Rechtsklick: zwei Punkte → Diagramm und CSV", getattr(w, "_path_dialog", None) is not None
          and w._path_dialog.isVisible() and os.path.exists(csv) and len(open(csv, encoding="utf-8").readlines()) == 2 + w.PATH_SAMPLES)
    sp = getattr(w, "_path_sp", None)
    d_off, straight = np.inf, np.inf
    if sp is not None:
        base, _, proj = w._path_surface()
        q_, _, _ = proj.project(sp.points)
        d_off = float(np.max(np.linalg.norm(q_ - sp.points, axis=1)))
        straight = float(np.linalg.norm(sp.points[-1] - sp.points[0]))
    check("Pfad entlang der Oberfläche (v3.16.0): alle Punkte auf der Ergebnisfläche, Weg ≥ gerade Strecke, Werte da",
          sp is not None and d_off < 1e-6 and sp.s[-1] >= straight - 1e-9 and last is not None
          and np.all(np.isfinite(last[1])) and len(sp.s) == w.PATH_SAMPLES,
          "" if sp is None else f"Abstand {d_off:.1e} mm, Weg {sp.s[-1]:.2f} / gerade {straight:.2f} mm")
    # Art des Pfads: „gerade“ (Standard; ab v4.3.0, B2: gerade Strecke auf die Fläche projiziert, beide Längen); Ebene x = konst.
    plane_ok, x_ok = False, False
    if sp is not None:
        s0_, s1_ = sp.strecke
        plane_ok = (w.path_mode == "gerade" and np.allclose(sp.points[0], s0_) and np.allclose(sp.points[-1], s1_)
                    and abs(sp.laenge_strecke - np.linalg.norm(s1_ - s0_)) < 1e-9 and sp.s[-1] >= sp.laenge_strecke - 1e-9)
        w.set_path_mode("x")
        x_ok = np.ptp(w._path_sp.points[:, 0]) < 1e-6
        w.set_path_mode("gerade")
    check("Pfad-Art: gerade = Strecke zwischen den Punkten auf die Fläche projiziert (Strecke und Linie), „x = konstant“ bleibt bei x des Anfangspunkts",
          plane_ok and x_ok and w.path_mode == "gerade")
    # Pfad folgt bei aktivem Schnitt der Schnittfläche (v4.2.17), danach wieder der Oberfläche
    key_off = w._path_sp.key if sp is not None else None
    w.clip_plane.SetNormal(0.0, 0.0, 1.0)
    w.clip_plane.SetOrigin(10.0, 10.0, 10.0)
    w.clip_action_btn.setChecked(True)
    w.on_clip_toggled(True)
    app.processEvents()
    capm, is_cap = w._path_mesh()
    sp_c = getattr(w, "_path_sp", None)
    z_cap = float(np.max(np.abs(sp_c.at(np.asarray(capm.points))[:, 2] - 10.0))) if sp_c is not None and is_cap else np.inf
    check("Pfad bei aktivem Schnitt: bestehender Pfad wird auf die Schnittfläche gelegt (Linie in der Schnittebene)",
          is_cap and sp_c is not None and sp_c.key[4] and key_off is not None and not key_off[4] and z_cap < 1e-4,
          f"Abstand der Linie zur Ebene z = 10: {z_cap:.2e} mm (Schnittfläche {is_cap})")
    w._path_points = []                                         # neuer Pfad per Rechtsklick auf die Schnittfläche
    cp = np.asarray(capm.points)
    w.on_pick(cp[np.argmin(cp[:, 0] + 0.5 * cp[:, 1])])
    w.on_pick(cp[np.argmax(cp[:, 0] + 0.5 * cp[:, 1])])
    app.processEvents()
    sp_n, last_n = getattr(w, "_path_sp", None), getattr(w, "_path_last", None)
    capm2 = w._path_mesh()[0]
    q_n = sp_n.at(np.asarray(capm2.points)) if sp_n is not None else None
    v_cap = sp_n.at(np.asarray(capm2.point_data["Spannung ZZ (MPa)"], dtype=float)) if sp_n is not None else None
    check("Pfad auf der Schnittfläche: Punkte in der Schnittebene, Werte der Schnittfläche (σ_zz ≈ −100 MPa)",
          sp_n is not None and sp_n.key[4] and np.max(np.abs(q_n[:, 2] - 10.0)) < 1e-4 and last_n is not None
          and np.all(np.isfinite(v_cap)) and np.max(np.abs(v_cap / -100.0 - 1)) < 0.05,
          "" if sp_n is None else f"σ_zz {np.nanmin(v_cap):.1f} … {np.nanmax(v_cap):.1f} MPa")
    # Schnittkräfte-Konvention (v4.2.17): F, M = Wirkung des weggeschnittenen Teils auf den sichtbaren Teil (Seite der
    # Normale +z, Druck von oben → der untere Teil drückt mit +40 000 N hoch); N > 0 Zug = −F·n
    sf2 = getattr(w, "section_forces", None)
    txt = " ".join(w.eval_model.item(i).child(j).text() for i in range(w.eval_model.rowCount())
                   if w.eval_model.item(i).data() == "section_forces" for j in range(w.eval_model.item(i).rowCount()))
    check("Schnittkräfte-Konvention: F = Wirkung des weggeschnittenen auf den sichtbaren Teil (F_z = +40 000 N), "
          "N = −F·n, im Baumtext dieselben Zahlen",
          sf2 is not None and abs(sf2["F"][2] / 40000.0 - 1) < 0.01 and abs(sf2["N"] + sf2["F"] @ sf2["normal"]) < 1e-6 * 40000
          and f"Kraft F = ({sf2['F'][0]:.2f}, {sf2['F'][1]:.2f}, {sf2['F'][2]:.2f}) N".replace(".", ",") in txt,      # UB3: Dezimalkomma in der Anzeige
          "" if sf2 is None else f"F = {np.round(sf2['F'], 1).tolist()} N, N = {sf2['N']:.1f} N")
    w.clip_action_btn.setChecked(False)
    w.on_clip_toggled(False)
    app.processEvents()
    check("Pfad: Schnitt aus → Pfad wieder auf der Ergebnisfläche", not w._path_mesh()[1]
          and getattr(w, "_path_sp", None) is not None and not w._path_sp.key[4])
    # Foto (B2): Strecke von der Oberseite zur Seitenfläche über die Kante, auf den Körper projiziert (gelb gerade, rot projiziert)
    from tests.foto_hilfe import foto
    bb_ = w.result_surface.bounds
    ym_, dy_ = 0.5 * (bb_[2] + bb_[3]), bb_[3] - bb_[2]
    pa_ = np.array([bb_[0] + 0.3 * (bb_[1] - bb_[0]), ym_, bb_[5]])
    pb_ = np.array([bb_[1], ym_ - 0.15 * dy_, bb_[5] - 0.3 * (bb_[5] - bb_[4])])
    w._path_points = []
    w.on_pick(pa_)
    w.on_pick(pb_)
    app.processEvents()
    sp_k = getattr(w, "_path_sp", None)
    d_k_ = float(np.ptp(np.array(bb_).reshape(3, 2), axis=1).max())
    check("Pfad über die Kante Oberseite → Seitenfläche (Foto): Strecke gerade, Linie auf der Fläche und länger als die Strecke",
          sp_k is not None and sp_k.laenge_strecke > 0 and sp_k.s[-1] >= sp_k.laenge_strecke - 1e-9
          and np.linalg.norm(w._path_surface()[2].project(sp_k.points)[0] - sp_k.points, axis=1).max() < 1e-6,
          "" if sp_k is None else f"Strecke {sp_k.laenge_strecke:.3f} mm, Linie {sp_k.s[-1]:.3f} mm")
    mk_ = 0.5 * (pa_ + pb_)
    w.plotter.camera_position = [tuple(mk_ + d_k_ * np.array([0.9, -1.1, 0.8])), tuple(mk_), (0.0, 0.0, 1.0)]
    w.plotter.camera.SetParallelScale(0.45 * d_k_)
    w.plotter.renderer.ResetCameraClippingRange()
    w.plotter.render()
    os.makedirs(os.path.join(ROOT, "tests", "screenshots"), exist_ok=True)
    foto(w, os.path.join(ROOT, "tests", "screenshots", "b2_pfad.png"))
    w._path_dialog.close()
    w.path_btn.setChecked(False)

    # Gewählter Punkt rastet nicht mehr auf den nächsten Netzknoten ein (v4.2.24): Dreiecksmitte der Ergebnisfläche
    from src.postprocessing.surface_path import _triangles
    surf_p = w.result_surface
    tr_p = _triangles(surf_p)
    t_ = tr_p[len(tr_p) // 3]
    cen_ = np.asarray(surf_p.points)[t_].mean(axis=0)
    base_p, tri_p, _ = w._path_surface()
    soll_p = base_p[t_].mean(axis=0)
    knoten_p = base_p[int(np.argmin(np.linalg.norm(np.asarray(surf_p.points) - cen_, axis=1)))]
    got_p = w._undeformed_point(cen_)
    check("Punkt wählen: unverformte Lage = genau die gewählte Stelle (Dreiecksmitte), nicht der nächste Knoten",
          np.linalg.norm(got_p - soll_p) < 1e-6 and np.linalg.norm(knoten_p - soll_p) > 1e-3,
          f"Abweichung {np.linalg.norm(got_p - soll_p):.1e} mm, nächster Knoten wäre {np.linalg.norm(knoten_p - soll_p):.2f} mm daneben")
    # Messen in der Auswertung: Rechtsklick auf die Ergebnisfläche, gemessen wird am unverformten CAD-Modell
    w.set_measure_mode("flaeche_flaeche")
    pts_m = np.asarray(w.result_surface.points)
    unten = pts_m[pts_m[:, 2] < pts_m[:, 2].min() + 1e-6]               # Punkte der Unterseite, Wahl nahe der Flächenmitte
    oben = pts_m[pts_m[:, 2] > pts_m[:, 2].max() - 0.05]
    w.on_pick(unten[np.argmin(np.linalg.norm(unten[:, :2] - unten[:, :2].mean(axis=0), axis=1))])
    w.on_pick(oben[np.argmin(np.linalg.norm(oben[:, :2] - oben[:, :2].mean(axis=0), axis=1))])
    app.processEvents()
    rm = w.measure_results[-1] if w.measure_results else None
    check("Messen in der Auswertung: Unterseite–Oberseite der beiden Würfel 40 mm, Maßlinie im Bild",
          rm is not None and abs(rm.wert - 40.0) < 1e-6 and len(w.measurement_actors) >= 3 and w.tabs.currentIndex() == 1,
          "" if rm is None else rm.text())
    w.measure_btn.setChecked(False)
    w.clear_measurements()

    # Rechte Maustaste zoomt nie (v4.0.0): PyVista prüft bei jedem Doppelklick links auf Diagramme und setzte dabei
    # seinen Standardstil (Zoom mit rechts) – danach gingen Punkt-Inspektor, Pfad und Farbskala nicht mehr
    st_before = w.plotter.iren.interactor.GetInteractorStyle()
    w.plotter.iren._toggle_chart_interaction((5, 5))          # was ein Doppelklick auslöst
    st_after = w.plotter.iren.interactor.GetInteractorStyle()
    check("Doppelklick in die Ansicht: eigener Stil bleibt (kein Zoom mit der rechten Taste)",
          st_after is w.custom_style and st_before is w.custom_style, f"{type(st_after).__name__}")

    # ------------------------------------------------------------------ Verschiebungskomponenten, Verdrehung (v3.16.0)
    vox_ = w.actors["voxel"][0].mapper.GetInput()
    U_ = np.asarray(w.computed_displacements, dtype=np.float64).reshape(-1, 3)
    check("Verschiebung X/Y/Z: Komponenten der Verschiebung als Ergebnisarten",
          all(f"Verschiebung {a} (mm)" in vox_.point_data for a in "XYZ")
          and np.allclose(vox_.point_data["Verschiebung Z (mm)"], U_[:, 2])
          and w.result_combo.findText("Verschiebung X (mm)") >= 0)
    c_, th_ = np.array([20.0, 20.0, 0.0]), np.radians(0.5)
    Xr = np.asarray(vox_.points, dtype=np.float64) - c_
    Ur = np.stack([np.cos(th_) * Xr[:, 0] - np.sin(th_) * Xr[:, 1] - Xr[:, 0],
                   np.sin(th_) * Xr[:, 0] + np.cos(th_) * Xr[:, 1] - Xr[:, 1], np.zeros(len(Xr))], axis=1)
    w._rotation_ref = {"label": "Z", "point": c_, "axis": np.array([0.0, 0.0, 1.0])}
    phi_ = w._rotation_field(vox_, Ur)
    near = np.hypot(Xr[:, 0], Xr[:, 1]) < float(w.pitch)
    check("Verdrehung: starre Drehung 0,5° um Z → überall 0,5° (±1e-9), an der Achse kein Wert",
          np.all(np.isnan(phi_[near])) and np.max(np.abs(phi_[~near] - 0.5)) < 1e-9,
          f"{np.nanmin(phi_):.9f} … {np.nanmax(phi_):.9f}°")
    w.set_rotation_reference(c_, [0.0, 0.0, 1.0], "Z")
    w.result_combo.setCurrentText(M.ROTATION_NAME)
    app.processEvents()
    check("Verdrehung als Ergebnisart: auf der Ergebnisfläche, Knopf „Drehachse …“ sichtbar",
          M.ROTATION_NAME in w.result_surface.point_data and w.rot_axis_widget.isVisibleTo(w)
          and "Z" in w.rot_axis_label.text(), w.rot_axis_label.text())
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    app.processEvents()

    # ------------------------------------------------------------------ Neue Randbedingungen: Zusatzwerte (v3.10.0)
    cw, cread = w._cyl_lock_widget(["tangential"])
    rw, rread = w._remote_widget([1, 2, 3], [0, 0, 5])
    check("Zylinderlager/Remote: Zusatzfelder lesen", cread() == ["tangential"] and rread() == ([1.0, 2.0, 3.0], [0.0, 0.0, 5.0]))
    top_faces = [e for b in w.bcs if b["type"] == "force" for e in b["face_entries"]]
    side = w.bcs[0]["face_entries"]
    w._apply_bc_to_selection("force", M.FORCE_TYPES[M.FORCE_FERNLAST_IDX], [0.0, 0.0, -100.0], "Fernlast", override_faces=top_faces,
                             extra={"remote_point": [10.0, 10.0, 60.0], "remote_moment": [0.0, 0.0, 0.0]})
    w._apply_bc_to_selection("support", M.SUPPORT_TYPES[M.SUPPORT_CYL_IDX], "", "Zyl", override_faces=side,
                             extra={"cyl_lock": ["radial"]})
    d = w._collect_project_data("x.stp")
    saved = d["bcs"] if d else []
    check("Neue Randbedingungen: Zusatzwerte werden gespeichert",
          any(b.get("remote_point") == [10.0, 10.0, 60.0] for b in saved) and any(b.get("cyl_lock") == ["radial"] for b in saved),
          [{k: b.get(k) for k in ("subtype", "remote_point", "cyl_lock")} for b in saved][-2:])
    for b in [b for b in w.bcs if b.get("remote_point") or b.get("cyl_lock")]:
        w.bcs.remove(b)

    # ------------------------------------------------------------------ Streckgrenzen-Ampel
    w.material["Re"] = 50.0                                            # σ_vM ≈ 100 MPa im Block
    w._update_yield_lamp()
    red = w.yield_lamp.text()
    w.material["Re"] = 1000.0
    w._update_yield_lamp()
    green = w.yield_lamp.text()
    w.material.pop("Re", None)
    w._update_yield_lamp()
    grey = w.yield_lamp.text()
    check("Streckgrenzen-Ampel: rot / grün / keine Re", "überschritten" in red and "eingehalten" in green
          and "Keine Streckgrenze" in grey, f"{red[-60:]} | {green[-60:]}")

    # ------------------------------------------------------------------ Q5: Auslastung / Sicherheit gegen Fließen (Handrechnung, Farbe)
    from src.postprocessing import festigkeit_felder as FF
    vm_alle = np.asarray(w._warning_surface()[1], dtype=np.float64)
    vmax_q5 = float(np.nanmax(vm_alle))
    w.material["Re"] = 400.0
    w._geom_key = None                                                 # schnelle Pfade übergehen: Felder mit neuem Re neu aufbauen
    w.update_results_visualization()
    srf = w.result_surface
    vm_s = np.asarray(srf.point_data["Spannung Von-Mises (MPa)"], dtype=np.float64)
    soll_u = 100.0 * np.maximum(vm_s, 0.0) / 400.0
    soll_s = np.minimum(400.0 / np.maximum(vm_s, 1e-12), 10.0)
    check("Q5 Handrechnung: Ergebnisfläche, Auslastung = 100·σ_vM/400 und Sicherheit = 400/σ_vM an jedem Punkt",
          np.allclose(srf.point_data[FF.UTIL_NAME], soll_u, rtol=1e-9, atol=1e-9)
          and np.allclose(srf.point_data[FF.SAFETY_NAME], soll_s, rtol=1e-9, atol=1e-9),
          f"max Auslastung {float(np.nanmax(srf.point_data[FF.UTIL_NAME])):.3f} % (soll {float(np.nanmax(soll_u)):.3f}), "
          f"min Sicherheit {float(np.nanmin(srf.point_data[FF.SAFETY_NAME])):.4f} (soll {float(np.nanmin(soll_s)):.4f})")
    for nm, bereich, karte in ((FF.UTIL_NAME, (0.0, 100.0), "turbo"), (FF.SAFETY_NAME, (1.0, 3.0), "turbo_r")):
        w.result_combo.setCurrentText(nm)
        app.processEvents()
        rng = tuple(float(x) for x in w.actors["results"][0].mapper.scalar_range)
        check(f"Q5 Farbe: {nm} feste Skala {bereich}, Farbkarte {karte} (Rot = kritisch)",
              rng == bereich and w.cmap_name == karte, f"Skala {rng}, Karte {w.cmap_name}")
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    app.processEvents()
    # Ampel: drei Stufen (Auslastung 80 % = Sicherheit 1,25 → gelb; 50 % → grün; 125 % → rot)
    for faktor, erwartet in ((0.5, "eingehalten"), (0.8, "geringe Reserve"), (1.25, "überschritten")):
        w.material["Re"] = vmax_q5 / faktor
        w._update_yield_lamp()
        txt = w.yield_lamp.text()
        check(f"Q5 Ampel: Auslastung {faktor * 100:.0f} % → „{erwartet}“", erwartet in txt and f"{faktor * 100:.0f} %" in txt
              or (erwartet == "überschritten" and erwartet in txt), txt[:110])
    w.material.pop("Re", None)

    # ------------------------------------------------------------------ Einstellungen als Menü
    texts = [a.text() for a in w.settings_menu.actions()]
    check("Einstellungen: Menü (Theme, Hintergrund, Tastenkürzel)", any("Theme" in t for t in texts)
          and any("Hintergrund" in t for t in texts) and any("Tastenkürzel" in t for t in texts))
    dark0 = w.is_dark
    w.toggle_theme()
    check("Theme umschalten: Icons neu gezeichnet", w.is_dark != dark0 and not w.solve_btn.icon().isNull())
    w.toggle_theme()

    # ------------------------------------------------------------------ H5: „Scharnier/Pinned“ (v4.1.16 Beschriftung; ab A2,
    # Entscheid, nicht mehr im Menü – wirkte wie Fest; Altprojekte laden als Fest, test_bc_arten)
    from PySide6.QtWidgets import QComboBox
    check("H5: Scharnier/Pinned nicht mehr im Lagermenü", not any("Pinned" in t for t in M.SUPPORT_TYPES), M.SUPPORT_TYPES)
    cb = QComboBox()
    cb.addItems(list(M.SUPPORT_TYPES))
    M.apply_support_tooltips(cb)
    tip = cb.itemData(M.SUPPORT_FERNPUNKT_IDX, Qt.ToolTipRole) or ""
    check("H5/LG2: Tooltip am Eintrag Fernpunkt / Gelenk (Kugelgelenk, Scharnier um Achse, frei wählen)",
          "Gelenk" in tip and "Kugelgelenk" in tip and "Scharnier" in tip, tip[:60])
    for alt_ in ("Scharnier/Pinned (XYZ gesperrt, Rot frei)", "Scharnier/Pinned (wirkt wie Fest – kein Gelenk)"):
        M.MainWindow._select_bc_subtype(w, cb, list(M.SUPPORT_TYPES), alt_)
        check(f"H5: alter Text {alt_!r} wählt „Fest“, kein „(unbekannt)“",
              cb.currentIndex() == 0 and cb.count() == len(M.SUPPORT_TYPES), f"Index {cb.currentIndex()}, {cb.count()} Einträge")
    # ------------------------------------------------------------------ Gelenk als Fernpunkt (LG2): Vorlagen, Eingabe, Speichern, Texte
    SCH_ = [True, True, True, False, True, True]
    hw, hread = w._fernpunkt_widget({"hinge_point": [1, 2, 3], "rp_gesperrt": SCH_, "rp_achsen": [[0, 0, 1], [1, 0, 0], [0, 1, 0]]})
    check("Gelenk: Vorlage „Scharnier um Achse“ erkannt, Formular liest Punkt, Sperren und Achse",
          hw.rp_vorlage.currentData() == "scharnier" and hread()["hinge_point"] == [1.0, 2.0, 3.0]
          and hread()["rp_gesperrt"] == SCH_ and np.allclose(hread()["rp_achsen"][0], [0, 0, 1]), str(hread()))
    hw.rp_vorlage.setCurrentIndex(0)
    check("Gelenk: Vorlage „Kugelgelenk“ = Punkt gesperrt, Drehungen frei, keine Achse",
          hread()["rp_gesperrt"] == [True, True, True, False, False, False] and "rp_achsen" not in hread()
          and "rp_achse_aus" not in hread(), str(hread()))
    hw2, hread2 = w._fernpunkt_widget(None)
    check("Gelenk: Vorgabe ohne Angaben = frei wählen, alle sechs gesperrt, Punkt leer (Flächenschwerpunkt)",
          hw2.rp_vorlage.currentData() == "frei" and hread2() == {"rp_gesperrt": [True] * 6}, str(hread2()))
    hw3, hread3 = w._fernpunkt_widget({"hinge_point": [1, 2, 3]})
    hw3.rp_punkt[1].setText("")
    try:
        hread3()
        unvollst = False
    except ValueError:
        unvollst = True
    check("Gelenk: unvollständiger Punkt wird abgewiesen", unvollst)
    hw4, hread4 = w._fernpunkt_widget(None)
    hw4.rp_vorlage.setCurrentIndex(1)
    hw4.rp_achse_art.setCurrentIndex(0)
    check("Gelenk: Scharnier „Achse der Bohrung“ → rp_achse_aus = zylinder, nur Drehung 1 frei",
          hread4() == {"rp_gesperrt": SCH_, "rp_achse_aus": "zylinder"}, str(hread4()))
    hw4.rp_achse_art.setCurrentIndex(1)
    try:
        hread4()
        leer_ = False
    except ValueError as e_:
        leer_ = "Achse" in str(e_)
    for e_, v_ in zip(hw4.rp_richtung.k, ("0", "1", "0")):
        e_.setText(v_)
    hw4.rp_richtung.modus.setCurrentIndex(2)
    check("Gelenk: Scharnier mit Richtung (0, 1, 0): ohne Eingabe Meldung „Achse …“, mit Eingabe rp_achsen (Zeile 1 = Achse)",
          leer_ and np.allclose(hread4()["rp_achsen"][0], [0, 1, 0]) and hread4()["rp_gesperrt"] == SCH_, str(hread4()))
    check("Gelenk: Lagerliste (ohne Scharnier ab A2, ohne Gelenk Punkt/Achse ab LG2), Indizes passen zu den Einträgen",
          M.SUPPORT_TYPES[:4] == ["Fest (XYZ gesperrt)", "Gleitend/Symmetrie (nur Normal gesperrt)",
                                 "Zylindrisch (radial/tangential/axial)", "Elastisch gebettet (Bettung N/mm³)"]
          and len(M.SUPPORT_TYPES) == 5 and "Fernpunkt" in M.SUPPORT_TYPES[4] and M.SUPPORT_FERNPUNKT_IDX == 4
          and M.SUPPORT_CYL_IDX == 2 and M.SUPPORT_BED_IDX == 3, str(M.SUPPORT_TYPES))
    w._apply_bc_to_selection("support", M.SUPPORT_TYPES[M.SUPPORT_FERNPUNKT_IDX], "", "x",
                             override_faces=w.bcs[0]["face_entries"],
                             extra={"hinge_point": [4.0, 5.0, 6.0], "rp_gesperrt": SCH_, "rp_achsen": [[0, 1, 0], [0, 0, 1], [1, 0, 0]]})
    saved = (w._collect_project_data("x.stp") or {}).get("bcs", [])
    check("Gelenk: Punkt und Achse werden gespeichert, Baumtext „Gelenk (Achse)“",
          any(b.get("hinge_point") == [4.0, 5.0, 6.0] and b.get("rp_achsen")[0] == [0, 1, 0] and b.get("display") == "Gelenk (Achse)"
              for b in saved),
          [{k: b.get(k) for k in ("subtype", "hinge_point", "rp_achsen", "display")} for b in saved][-1:])
    for b in [b for b in w.bcs if b.get("hinge_point")]:
        w.bcs.remove(b)
    w.close()

    # ------------------------------------------------------------------ Netz-Import mit Vorschau (PX5, v4.2.20)
    # echter Dialog offscreen; exec() wird durch ein Skript ersetzt, das den Dialog wie ein Nutzer bedient
    from build123d import import_step, export_stl
    import src.stl_import_dialog as SD
    stl_dir = os.path.join(work, "stl")
    os.makedirs(stl_dir)
    stl = os.path.join(stl_dir, "Lochplatte.stl")
    export_stl(import_step(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step")), stl, tolerance=0.01, angular_tolerance=0.1)
    ablauf = {}
    msgs = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda parent, title, text, *a, _n=n, **k: msgs.append((_n, title, text))))
    orig_exec = SD.StlImportDialog.exec
    typen_ = lambda d_: [d_.tabelle.item(r, 2).text() for r in range(d_.tabelle.rowCount())]          # noqa: E731

    def skript(dlg):
        ablauf["dlg"] = dlg
        ablauf["typen"] = typen_(dlg)
        ablauf["info"] = dlg.info.text()
        rgb = np.asarray(dlg._poly.cell_data["rgb"])
        ablauf["farben_gebiet"] = len({tuple(c) for c in rgb.tolist()})       # Q2: Standard = eigene Farbe je Gebiet
        k0_ = dlg.koerper[0]
        kp_ = k0_.netz.kanten_paare
        rand_ = k0_.label[kp_[:, 0]] != k0_.label[kp_[:, 1]]
        ablauf["nachbarn_verschieden"] = bool(rand_.any() and (rgb[kp_[rand_, 0]] != rgb[kp_[rand_, 1]]).any(axis=1).all())
        dlg.je_gebiet.setChecked(False)
        rgb = np.asarray(dlg._poly.cell_data["rgb"])
        ablauf["farben"] = len({tuple(c) for c in rgb.tolist()})
        dlg.je_gebiet.setChecked(True)
        ablauf["grenzen"] = "grenzen" in dlg.plotter.renderer.actors
        dlg.plotter.window_size = (800, 600)
        dlg.plotter.render()
        treffer = {dlg.waehle_bei(int(800 * fx), int(600 * fy)) for fx in np.linspace(0.1, 0.9, 17) for fy in np.linspace(0.1, 0.9, 17)} - {None}
        ablauf["pick"] = treffer
        ablauf["aktion"](dlg)
        return dlg.result()
    SD.StlImportDialog.exec = skript

    # Abbruch: nichts wird geladen, keine STEP-Datei geschrieben
    wi = M.MainWindow()
    wi.stl_vorschau = True
    ablauf["aktion"] = lambda d_: d_.reject()
    wi.on_import_cad(stl)
    check("Netz-Import: Vorschau zeigt 6 Ebenen + Zylinder, Farben je Typ, Grenzlinien",
          sorted(ablauf["typen"]) == ["Ebene"] * 6 + ["Zylinder"] and ablauf["farben"] == 2 and ablauf["grenzen"],
          f"{ablauf['typen']}, {ablauf['farben']} Farben, Grenzlinien {ablauf['grenzen']}")
    check("Netz-Import (Q2): Farbe je Gebiet – Nachbargebiete nie gleich gefärbt, mehr Farben als Typen",
          ablauf["nachbarn_verschieden"] and ablauf["farben_gebiet"] > ablauf["farben"],
          f"{ablauf['farben_gebiet']} Farben je Gebiet, {ablauf['farben']} je Typ, Nachbarn verschieden {ablauf['nachbarn_verschieden']}")
    check("Netz-Import: Klick in die Vorschau wählt Gebiete", len(ablauf["pick"]) >= 2, str(ablauf["pick"]))
    check("Netz-Import: Abbruch lädt nichts und schreibt keine STEP-Datei",
          not wi.cad_parts and not os.path.exists(os.path.join(stl_dir, "Lochplatte_aus_stl.step")))

    # Bearbeiten: zwei nicht benachbarte Gebiete, Rest markieren, zurück, Zusammenfügen, neu erkennen
    def bearbeiten(d_):
        d_.waehle_zeile(0)
        d_.waehle_zeile(1, True)
        ablauf["getrennt"] = (d_.zusammenfuegen(), d_.meldung.text())
        zyl = typen_(d_).index("Zylinder")
        d_.waehle_zeile(zyl)
        ablauf["masse"] = d_.tabelle.item(zyl, 4).text()
        ablauf["rest"] = d_.als_restflaeche()
        ablauf["nach_rest"] = typen_(d_)
        ablauf["zurueck"] = d_.rueckgaengig()
        ablauf["nach_zurueck"] = typen_(d_)
        d_.waehle_zeile(0)
        d_.waehle_zeile(2, True)
        n_vor = d_.tabelle.rowCount()
        ablauf["verbund"] = d_.zusammenfuegen()
        ablauf["nach_verbund"] = (typen_(d_), d_.meldung.text())
        ablauf["q2_blitz"] = (d_._blitz is not None and len(d_._blitz["keys"]) == 1 and d_._blitz["farbe"] == SD.FARBE_NEU
                              and f"{n_vor} → {d_.tabelle.rowCount()}" in d_.meldung.text()
                              and "umriss_neu" in d_.plotter.renderer.actors)
        rgb_ = np.asarray(d_._poly.cell_data["rgb"])
        neu_ = [r_ for r_ in range(d_.tabelle.rowCount()) if d_._zeilen_key[r_] in d_._blitz["keys"]]
        ablauf["q2_gruen"] = bool((rgb_[d_.tri_zeile == neu_[0]] == rgb_[d_.tri_zeile == neu_[0]][0]).all()
                                  and rgb_[d_.tri_zeile == neu_[0]][0][1] > rgb_[d_.tri_zeile == neu_[0]][0][0])
        ablauf["q2_zurueck"] = d_.rueckgaengig()
        ablauf["q2_zurueck_text"] = (d_._blitz["farbe"], d_.meldung.text(), d_.tabelle.rowCount() == n_vor)
        d_.winkel_spin.setValue(20.0)
        d_.verrauscht.setChecked(True)
        ablauf["neu"] = d_._erkennen()
        ablauf["nach_neu"] = typen_(d_)
        d_.reject()
    ablauf["aktion"] = bearbeiten
    wi.on_import_cad(stl)
    check("Netz-Import: nicht aneinandergrenzende Gebiete lassen sich nicht zusammenfügen",
          ablauf["getrennt"][0] is False and "grenzen nicht aneinander" in ablauf["getrennt"][1], ablauf["getrennt"][1])
    check("Netz-Import: Liste zeigt Radius und Achse", ablauf["masse"].startswith("r = 5 mm, Achse"), ablauf["masse"])
    check("Netz-Import: Als Restfläche und Rückgängig",
          ablauf["rest"] and "Restfläche" in ablauf["nach_rest"] and ablauf["zurueck"] and "Restfläche" not in ablauf["nach_zurueck"]
          and sorted(ablauf["nach_zurueck"]) == sorted(ablauf["typen"]), f"{ablauf['nach_rest']} → {ablauf['nach_zurueck']}")
    check("Netz-Import: Zusammenfügen passt nicht → Restfläche mit Begründung",
          ablauf["verbund"] and "Restfläche" in ablauf["nach_verbund"][0] and "Restfläche" in ablauf["nach_verbund"][1],
          f"{ablauf['nach_verbund'][1]}")
    check("Netz-Import (Q2): Zusammenfügen zeigt die neue Fläche (grün, Umriss) und die Zahl vorher → nachher; Rückgängig "
          "zeigt den alten Stand orange mit Zahl",
          ablauf["q2_blitz"] and ablauf["q2_gruen"] and ablauf["q2_zurueck"] and ablauf["q2_zurueck_text"][0] == SD.FARBE_ZURUECK
          and "Rückgängig" in ablauf["q2_zurueck_text"][1] and "→" in ablauf["q2_zurueck_text"][1] and ablauf["q2_zurueck_text"][2],
          f"{ablauf['nach_verbund'][1]} | {ablauf['q2_zurueck_text'][1]}")
    check("Netz-Import: Neu erkennen mit Winkel 20° und „verrauscht“ verwirft die Änderungen und erkennt wieder",
          ablauf["neu"] and sorted(ablauf["nach_neu"]) == sorted(ablauf["typen"]), str(ablauf["nach_neu"]))
    check("Netz-Import: Abbruch nach Bearbeiten lädt nichts", not wi.cad_parts)

    # Übernahme mit Restfläche: Zylinder als Restfläche → Bauteil hat keine Zylinderfläche, Modellbaum nennt Restflächen
    def uebernehmen_rest(d_):
        d_.waehle_zeile(typen_(d_).index("Zylinder"))
        d_.als_restflaeche()
        ablauf["ok"] = d_.uebernehmen()
    ablauf["aktion"] = uebernehmen_rest
    wi.on_import_cad(stl)
    baum = [wi.setup_model.item(i).text() for i in range(wi.setup_model.rowCount())]
    flaechen = [f.geom_type for f in wi.cad_parts[0]["shape"].faces()] if wi.cad_parts else []
    check("Netz-Import: Übernahme mit Restfläche – Bohrung nicht als Zylinder",
          ablauf["ok"] and len(wi.cad_parts) == 1 and not any("CYLINDER" in str(t) for t in flaechen)
          and len(flaechen) == 7 and any("BSPLINE" in str(t) for t in flaechen),
          f"{len(flaechen)} Flächen: {sorted(set(str(t) for t in flaechen))}")     # ab B-STL-2b: Restfläche = eine Freiformfläche
    check("Netz-Import: Modellbaum nennt Herkunft, erkannte Flächen und Restflächen",
          any("aus STL, 6 Flächen erkannt, 1 Restflächen" in t for t in baum), str(baum))
    os.remove(os.path.join(stl_dir, "Lochplatte_aus_stl.step"))
    wi.close()

    # Übernahme unverändert: Bohrung bleibt Zylinder, Bericht nach dem Import
    wj = M.MainWindow()
    wj.stl_vorschau = True
    msgs.clear()
    ablauf["aktion"] = lambda d_: ablauf.__setitem__("ok", d_.uebernehmen())
    wj.on_import_cad(stl)
    baum = [wj.setup_model.item(i).text() for i in range(wj.setup_model.rowCount())]
    flaechen = [str(f.geom_type) for f in wj.cad_parts[0]["shape"].faces()] if wj.cad_parts else []
    check("Netz-Import: Übernahme unverändert – 7 Flächen, 1 Zylinder, Baum und Bericht",
          ablauf["ok"] and len(flaechen) == 7 and sum("CYLINDER" in t for t in flaechen) == 1
          and any("aus STL, 7 Flächen erkannt, 0 Restflächen" in t for t in baum)
          and any(m_[1] == "Netz importiert" for m_ in msgs), f"{flaechen}, {baum}")
    wj.close()
    SD.StlImportDialog.exec = orig_exec

    # ------------------------------------------------------------------ V2b (v4.2.23): Baugruppe aus zwei Dateien, Farbe, Darstellung
    from build123d import Box as _Box, Cylinder as _Cyl, Pos as _Pos, export_step as _exp_step
    from src.geometry.importer import load_step_parts, anzeige_netz, add_part_actors
    from src.geometry import importer as _imp
    d2 = os.path.join(work, "v2b")
    os.makedirs(d2)
    f_a = os.path.join(d2, "adapter eckig klein.stp")
    f_b = os.path.join(d2, "Platte.stp")
    _exp_step(_Box(40, 30, 10) - _Cyl(6, 10), f_a)
    _exp_step(_Pos(0, 0, 10) * _Box(60, 40, 5), f_b)
    wb = M.MainWindow()
    wb.resize(1300, 800)
    wb.show()
    app.processEvents()
    wb.on_import_cad(f_a)
    wb.on_import_cad(f_b)
    app.processEvents()
    zeilen = [(wb.setup_model.item(r_).text(), str(wb.setup_model.item(r_).data()))
              for r_ in range(wb.setup_model.rowCount())]
    teile = [z for z in zeilen if z[1].startswith("part_")]
    check("V2b: zwei Dateien → je Bauteil genau ein Baumeintrag, Dateiname als Name, kein Eintrag je Datei",
          [t[0] for t in teile] == ["adapter eckig klein", "Platte"] and not any(z[1] == "cad" for z in zeilen),
          str(zeilen))
    check("V2b: Namen eindeutig (Werkstoff-Auswahl, Kontakte)", len(set(wb._part_names())) == 2, str(wb._part_names()))
    # gleiche Namen aus zwei Dateien („Bauteil_1“ in beiden) werden unterschieden
    f_c = os.path.join(d2, "baug_a.step")
    f_d = os.path.join(d2, "baug_b.step")
    from build123d import Compound as _Comp
    _exp_step(_Comp(children=[_Box(10, 10, 10), _Pos(20, 0, 0) * _Box(10, 10, 10)]), f_c)
    _exp_step(_Comp(children=[_Pos(0, 30, 0) * _Box(10, 10, 10), _Pos(20, 30, 0) * _Box(10, 10, 10)]), f_d)
    wd = M.MainWindow()
    wd.on_import_cad(f_c)
    wd.on_import_cad(f_d)
    check("V2b: gleiche Namen aus zwei Dateien werden eindeutig (4 verschiedene)", len(set(wd._part_names())) == 4,
          str(wd._part_names()))
    wd.close()
    # Haken schaltet nur dieses Bauteil (Fläche + Kanten), Deckkraft und Tab-Wechsel heben ihn nicht auf
    it0 = wb._part_item(0)
    it0.setCheckState(Qt.Unchecked)
    acts = wb.actors["cad"]
    check("V2b: Haken am Bauteil blendet nur dieses Bauteil aus",
          [bool(a.GetVisibility()) for a in acts] == [False, False, True, True])
    wb.tabs.setCurrentIndex(1)
    wb.tabs.setCurrentIndex(0)
    wb.slider_cad.setValue(5)
    wb.slider_cad.setValue(10)
    check("V2b: Tab-Wechsel und Deckkraft ändern den Haken nicht",
          [bool(a.GetVisibility()) for a in acts] == [False, False, True, True])
    it0.setCheckState(Qt.Checked)
    # Auswählen: Eigenschaften mit Farbe; Farbe automatisch (Palette) und überschreibbar
    f0, f1 = wb._part_color(0), wb._part_color(1)
    check("V2b: Farben automatisch verschieden, Actors haben die Farbe",
          f0 != f1 and tuple(acts[0].prop.color.int_rgb) == tuple(int(f0[k:k + 2], 16) for k in (1, 3, 5)),
          f"{f0} {f1}")
    wb.setup_tree.setCurrentIndex(wb.setup_model.indexFromItem(wb._part_item(1)))
    app.processEvents()
    check("V2b: Auswahl des Bauteils zeigt Eigenschaften mit Farbknopf",
          any("Farbe" in b_.text() for b_ in wb.findChildren(QPushButton)))
    wb._choose_part_color(1, farbe="#112233")
    check("V2b: Farbe überschreibbar", wb._part_color(1) == "#112233" and wb.part_colors == {1: "#112233"}
          and tuple(acts[2].prop.color.int_rgb) == (0x11, 0x22, 0x33), str(acts[2].prop.color))
    # Projekt speichern und laden: Baugruppe aus zwei Dateien kommt mit Namen, Farbe, Anzahl zurück
    pdir = os.path.join(d2, "projekt_b")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(pdir, "gruppe.json"), ""))
    erfolg = wb.save_project_files()
    wl = M.MainWindow()
    wl.load_project_file(os.path.join(pdir, "gruppe", "gruppe.json") if os.path.isdir(os.path.join(pdir, "gruppe"))
                         else os.path.join(pdir, "gruppe.json"))
    app.processEvents()
    check("V2b: speichern/laden – zwei Bauteile mit Namen und gewählter Farbe",
          erfolg and len(wl.cad_parts) == 2 and sorted(wl._part_names()) == sorted(["adapter eckig klein", "Platte"].copy())
          and wl.part_colors.get(1) == "#112233" and wl._part_color(0) == f0, f"{wl._part_names()} {wl.part_colors}")
    wl.close()
    # Darstellung: Normalen je CAD-Fläche (ebene Fläche: genau eine Normale), Zylinder glatt
    ps = load_step_parts(f_a)[0]
    nm = anzeige_netz(ps["mesh"])
    N = np.asarray(nm.point_data["Normals"]); P = np.asarray(nm.points)
    oben = (P[:, 2] > 4.99) & (N[:, 2] > 0.5)
    check("V2b: Anzeigenetz – ebene Deckfläche hat überall dieselbe Normale (kein Fächer-Schatten)",
          oben.sum() > 0 and np.allclose(N[oben], [0, 0, 1], atol=1e-6), f"{int(oben.sum())} Punkte")
    wand = np.abs(np.hypot(P[:, 0], P[:, 1]) - 6) < 1e-3
    wand &= np.abs(N[:, 2]) < 1e-6
    ang = np.degrees(np.arctan2(N[wand, 1], N[wand, 0])); pol = np.degrees(np.arctan2(P[wand, 1], P[wand, 0]))
    dd = np.abs(((ang - pol) % 360) - 180)                 # Außennormale der Wand zeigt zur Bohrungsachse
    check("V2b: Anzeigenetz – Bohrungswand glatt (Normale zeigt radial, Abweichung < 0,5°)", wand.sum() > 20 and dd.max() < 0.5,
          f"{int(wand.sum())} Punkte, max. {dd.max():.3f}°")
    check("V2b: Rechennetz unverändert (Anzeige ist eine Kopie)", "Normals" not in ps["mesh"].point_data)
    # Kanten: Tiefenversatz aktiv
    import vtk as _vtk
    check("V2b: Kanten mit Polygon-Versatz gezeichnet (VTK-Modus an)",
          _vtk.vtkMapper.GetResolveCoincidentTopology() == _vtk.VTK_RESOLVE_SHIFT_ZBUFFER or
          _vtk.vtkMapper.GetResolveCoincidentTopology() == 1)
    wb.close()

    # ------------------------------------------------------------------ V2a (v4.2.22): Eingaben und Menüs
    from PySide6.QtWidgets import QDialog, QLineEdit, QComboBox
    from PySide6.QtCore import QPoint
    from src.ui.load_case_table import is_vector
    wv = M.MainWindow()
    wv.resize(1300, 800)
    wv.show()
    app.processEvents()
    mins = []
    for i_ in (0, 1):
        wv.tabs.setCurrentIndex(i_)
        app.processEvents()
        mins.append(wv.main_dock.minimumSizeHint().width())
    wv.tabs.setCurrentIndex(0)
    check("Seitenmenü: Mindestbreite klein (Setup und Auswertung), nicht von langen Texten bestimmt",
          max(mins) <= 400, f"{mins} px")
    wv.add_load_case_column()
    app.processEvents()
    check("Seitenmenü: auch mit mehr Lastfall-Spalten nicht breiter", wv.main_dock.minimumSizeHint().width() <= 400)
    # Untermenü „Deckkraft“ öffnet beim Darüberfahren (Maus in den Knopf)
    bm = wv.view_btn
    geoeffnet = []
    bm.menu().aboutToShow.connect(lambda: (geoeffnet.append(1), QTimer.singleShot(0, bm.menu().close)))
    QTest.mouseMove(bm, bm.rect().center())
    QTest.mouseMove(bm, bm.rect().center() + QPoint(2, 1))
    t0 = time.time()
    while time.time() - t0 < 1.0 and not geoeffnet:
        app.processEvents()
    check("Menü „Deckkraft“ öffnet beim Darüberfahren", bool(geoeffnet))
    # Projekt mit Vektor-Last (C1): Lastfall-Tabelle bearbeiten mit Maus
    dc = json.load(open(os.path.join(cases, "C1_Welle_Biegung_Torsion.json"), encoding="utf-8"))
    pdc = os.path.join(work, "c1")
    os.makedirs(pdc)
    shutil.copy(os.path.join(cases, dc["cad_path"]), pdc)
    dc["cad_path"] = os.path.join(pdc, os.path.basename(dc["cad_path"]))
    projc = os.path.join(pdc, "c1.json")
    json.dump(dc, open(projc, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (projc, ""))
    wv.on_load_project()
    app.processEvents()
    wv.add_load_case_column()
    app.processEvents()
    zeile, vbc = [(r_, b_) for r_, b_ in wv._load_case_rows() if b_ != "gravity" and is_vector(b_)][0]
    tv = wv.setup_tree
    idx = wv.setup_model.index(zeile, 2)
    tv.scrollTo(idx)
    app.processEvents()
    pos = tv.visualRect(idx).center()
    QTest.mouseClick(tv.viewport(), Qt.LeftButton, pos=pos)
    QTest.mouseDClick(tv.viewport(), Qt.LeftButton, pos=pos)
    app.processEvents()
    felder = tv.viewport().findChildren(QLineEdit)
    check("Lastfall-Tabelle: Doppelklick auf Vektor-Zelle öffnet drei Felder X / Y / Z", len(felder) == 3, f"{len(felder)} Felder")
    if len(felder) == 3:
        felder[0].setFocus()
        felder[0].selectAll()
        QTest.keyClicks(felder[0], "5")
        felder[1].setFocus()
        felder[1].clear()                                    # leer
        felder[2].setFocus()
        felder[2].selectAll()
        QTest.keyClicks(felder[2], "-3,5")
        QTest.keyClick(felder[2], Qt.Key_Return)
        app.processEvents()
        app.processEvents()
        check("Lastfall-Tabelle: Komponenten einzeln eingegeben, leeres Feld = 0",
              vbc.get("load_cases", {}).get("2") == [5.0, 0.0, -3.5], str(vbc.get("load_cases")))
    # Dialog „Last definieren“: leere Komponenten = 0
    wv.selected_faces = list(vbc["face_entries"])
    gesetzt = {}

    def dlg_exec(self):
        combo = self.findChildren(QComboBox)[0]
        combo.setCurrentIndex(sorted(M.FORCE_VECTOR_IDX)[0])
        fx = [e for e in self.findChildren(QLineEdit) if e.placeholderText() == "0"][:3]
        gesetzt["n"] = len(fx)
        fx[0].setText("7")
        return QDialog.Accepted
    n_vor = len(wv.bcs)
    orig_dexec = QDialog.exec
    QDialog.exec = dlg_exec
    try:
        wv.on_apply_force()
    finally:
        QDialog.exec = orig_dexec
    neu = wv.bcs[-1] if len(wv.bcs) > n_vor else None
    check("Last definieren: nur X eingegeben → [7, 0, 0] (leer = 0)", neu is not None and neu["value"] == [7.0, 0.0, 0.0],
          str(neu["value"] if neu else gesetzt))
    wv.close()

    # ------------------------------------------------------------------ L3 (v4.3.2): Lastschritte – Schritt-Tabelle, Schrittauswahl
    from PySide6.QtWidgets import QDialog, QComboBox, QLineEdit, QDialogButtonBox
    from src.fenster.lastschritte import LastschrittDialog
    from PySide6.QtGui import QCursor
    QCursor.setPos(2, 2)                          # Maus aus dem Bild: sonst öffnet das Hover-Menü „Deckkraft“ (Ribbon) blockierend
    wl = M.MainWindow()
    wl.resize(1300, 800)
    wl.show()
    app.processEvents()
    dl3 = json.load(open(os.path.join(cases, "C1_Welle_Biegung_Torsion.json"), encoding="utf-8"))
    pl3 = os.path.join(work, "l3")
    os.makedirs(pl3)
    shutil.copy(os.path.join(cases, dl3["cad_path"]), pl3)
    dl3["cad_path"] = os.path.join(pl3, os.path.basename(dl3["cad_path"]))
    projl3 = os.path.join(pl3, "l3.json")
    json.dump(dl3, open(projl3, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (projl3, ""))
    wl.on_load_project()
    app.processEvents()
    kraft3 = next(b for b in wl.bcs if "Kraft" in b["subtype"])
    moment3 = next(b for b in wl.bcs if "Drehmoment" in b["subtype"])
    seen = {}

    def dlg_zeigen(self):
        seen["texte"] = self.zellen_text()
        seen["spalten"] = self.tabelle.columnCount()
        seen["kursiv"] = [self.tabelle.item(r, 1).font().italic() for r in range(self.tabelle.rowCount())]
        return QDialog.Rejected
    LastschrittDialog.exec = dlg_zeigen
    QTest.mouseClick(wl.schritte_btn, Qt.LeftButton)
    check("Lastschritte: Knopf öffnet die Tabelle; ohne Eingabe ein Schritt, Standard grau/kursiv angezeigt",
          seen.get("spalten") == 2 and [z[1] for z in seen["texte"]] == ["1000;0;0 N", "0;0;100 Nm"] and all(seen["kursiv"])
          and wl.schrittzahl_modell() == 1, str(seen))

    def dlg_bedienen(self):
        """Wie ein Anwender: + Schritt, Vektor je Schritt eingeben (UA9: Wert je Richtung X, Y, Z statt Faktor), übernehmen."""
        QTest.mouseClick(self.plus_btn, Qt.LeftButton)
        app.processEvents()

        def tippen(zeile, spalte, werte):
            self.setze_vektor(zeile, spalte, werte, [False, False, False])
            app.processEvents()
        tippen(0, 1, [500.0, 0.0, 0.0])
        seen["nach1"] = self.zellen_text()
        seen["kursiv2"] = [self.tabelle.item(r, 1).font().italic() for r in range(self.tabelle.rowCount())]
        tippen(0, 2, [1000.0, 0.0, 0.0])
        tippen(1, 1, [0.0, 0.0, 50.0])
        seen["nach2"] = self.zellen_text()
        QTest.mouseClick(self.bb.button(QDialogButtonBox.Ok), Qt.LeftButton)
        return QDialog.Accepted
    LastschrittDialog.exec = dlg_bedienen
    QTest.mouseClick(wl.schritte_btn, Qt.LeftButton)
    app.processEvents()
    z1 = [r[1:] for r in seen["nach1"]]
    check("Lastschritte: Vektor eingeben macht die Zeile zur Eingabe; die andere Zeile zeigt den Standard grau",
          z1 == [["500;0;0 N", "0;0;0 N"], ["0;0;0 Nm", "0;0;100 Nm"]] and seen["kursiv2"] == [False, True], f"{z1} {seen['kursiv2']}")
    check("Lastschritte: Übernehmen schreibt die Faktoren; Schrittzahl 2",
          kraft3.get("schritte") == {"1": 0.5, "2": 1.0} and moment3.get("schritte") == {"1": 0.5, "2": 1.0}
          and wl.schrittzahl_modell() == 2, f"{kraft3.get('schritte')} {moment3.get('schritte')}")
    tx = [wl.setup_model.item(r).text() for r in range(wl.setup_model.rowCount())]
    check("Lastschritte: Baumzeilen zeigen die Faktoren je Schritt", any("Schritte 0,5 → 1" in t for t in tx), str(tx))
    verlauf = [b for b, _ in wl._ru_undo]
    check("Lastschritte: Rückgängig angemeldet (Eintrag „Lastschritte geändert“)",
          any(b.startswith("Lastschritte geändert") for b in verlauf), str(verlauf[-3:]))
    n_rueck = wl.ru_rueckgaengig()
    check("Lastschritte: Rückgängig stellt die Angaben wieder her (keine Faktoren, 1 Schritt)",
          n_rueck == 1 and all("schritte" not in b for b in wl.bcs) and wl.schrittzahl_modell() == 1,
          f"{[b.get('schritte') for b in wl.bcs]}")
    wl.ru_wiederholen()
    kraft3 = next(b for b in wl.bcs if "Kraft" in b["subtype"])
    moment3 = next(b for b in wl.bcs if "Drehmoment" in b["subtype"])
    check("Lastschritte: Wiederholen bringt sie zurück", kraft3.get("schritte") == {"1": 0.5, "2": 1.0}
          and moment3.get("schritte") == {"1": 0.5, "2": 1.0}, f"{kraft3.get('schritte')}")
    del LastschrittDialog.exec

    # --- Rechnen und Ergebnis nach Schritt wählen (Lastfall × Schritt)
    wl.res_spinbox.setValue(60)
    wl.on_voxelize()
    wl.on_solve()
    app.processEvents()

    def umax(r):
        return float(np.max(np.linalg.norm(np.asarray(r["displacements"]).reshape(-1, 3), axis=1)))
    check("Schrittauswahl: nach dem Lösen sichtbar, 2 Einträge, Standard letzter Schritt",
          wl.schritt_combo.isVisibleTo(wl) and wl.schritt_combo.count() == 2 and wl.schritt_combo.currentIndex() == 1
          and wl.computed_results.get("schritt") == 2 and len(wl.computed_results.get("schritte") or []) == 1,
          f"{wl.schritt_combo.count()} {wl.schritt_combo.currentText()}")
    u2_ = umax(wl.computed_results)
    ver0 = wl._result_version
    wl.schritt_combo.setCurrentIndex(0)
    app.processEvents()
    u1_ = umax(wl.computed_results)
    check("Schrittauswahl: Schritt 1 zeigt die halbe Last (u 0,5-fach, ≤ 1e-6), Anzeige neu gezeichnet",
          wl.computed_results.get("schritt") == 1 and abs(u1_ / u2_ - 0.5) <= 1e-6 and wl._result_version > ver0
          and np.allclose(np.asarray(wl.computed_displacements), np.asarray(wl.computed_results["displacements"])),
          f"{u1_ / u2_:.7f}")
    check("Schrittauswahl: Ergebnis der Schnittstelle bleibt der letzte Schritt",
          wl._voll_ergebnis(wl.computed_results).get("schritt") == 2)
    wl.schritt_combo.setCurrentIndex(1)
    app.processEvents()
    check("Schrittauswahl: zurück auf Schritt 2 = ursprüngliches Ergebnis", wl.computed_results.get("schritt") == 2
          and abs(umax(wl.computed_results) - u2_) <= 1e-12 * max(u2_, 1.0))
    # zwei Lastfälle: Lastfall 2 = halbe Kraft, kein Drehmoment
    wl.add_load_case_column()
    wl.set_load_case_table([[1, 1], [1000.0, 500.0], [100.0, 0.0]])
    wl.on_solve()
    app.processEvents()
    check("Lastfall × Schritt: beide Auswahlfelder da, 2 Lastfälle × 2 Schritte, letzter Schritt von Lastfall 1",
          wl.load_case_combo.count() == 2 and wl.schritt_combo.count() == 2 and wl.computed_results.get("schritt") == 2
          and wl.computed_results is wl.load_case_results[1], f"{wl.load_case_combo.count()} {wl.schritt_combo.count()}")
    wl.schritt_combo.setCurrentIndex(0)
    wl.load_case_combo.setCurrentIndex(1)
    app.processEvents()
    r2 = wl.computed_results
    check("Lastfall × Schritt: Lastfall 2 behält den gewählten Schritt 1 (Ansicht des Schritts, gehört zu Lastfall 2)",
          r2.get("schritt") == 1 and r2.get("_voll") is wl.load_case_results[2] and wl.schritt_combo.currentIndex() == 0)
    u_lf2_s1, u_lf2_s2 = umax(r2), umax(wl.load_case_results[2])
    check("Lastfall × Schritt: Lastfall 2 Schritt 1 = halber Schritt 2 (≤ 1e-6)", abs(u_lf2_s1 / u_lf2_s2 - 0.5) <= 1e-6
          and u_lf2_s2 < u2_, f"{u_lf2_s1 / u_lf2_s2:.7f}")
    wl.load_case_combo.setCurrentIndex(0)
    app.processEvents()
    check("Lastfall × Schritt: zurück zu Lastfall 1, Schritt 1 bleibt", wl.computed_results.get("schritt") == 1
          and wl.computed_results.get("_voll") is wl.load_case_results[1])
    wl.zeige_schritt(2)
    app.processEvents()
    check("zeige_schritt(2): letzter Schritt von Lastfall 1", wl.computed_results is wl.load_case_results[1])
    wl.close()

    # ====================================================================== PR7: Exact-Modus in der Oberfläche
    # Ablauf des Nutzers: schnell im Voxelmodus, dann Wechsel auf „Exact“ und richtige Analyse (Mausklicks wie im GUI).
    # Rechnet Gmsh + CalculiX (CPU, kleine Lochplatte); ohne beide Programme entfällt der Rechenteil.
    import src.fenster.praezise as PZ
    from PySide6.QtWidgets import QDialog, QDialogButtonBox
    from src.ui import praezise_fenster as PF

    def warte(bedingung, sekunden=300):
        t_ = time.time()
        while not bedingung() and time.time() - t_ < sekunden:
            app.processEvents()
            time.sleep(0.03)
        app.processEvents()
        return bedingung()

    meldungen = []
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, **k: meldungen.append(str(a[1]) + " | " + str(a[2]))))
    wp = M.MainWindow()
    wp.resize(1500, 900)
    wp.show()
    app.processEvents()
    wp.load_project_file(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte.json"))
    app.processEvents()
    check("PR7 Modus: Knopf „Exact“ ist wählbar, Start im Modus Rapid",
          wp.modus_praezise_btn.isEnabled() and wp.modus == "schnell" and wp.modus_schnell_btn.isChecked())
    wp.set_reiter(3)
    app.processEvents()
    check("PR7 Modus Rapid: Voxelnetz-Gruppe sichtbar, Gruppe „Exact-Netz“ verborgen",
          wp.voxelize_btn.isVisibleTo(wp) and not wp.praezise_vorschau_btn.isVisibleTo(wp)
          and not wp.praezise_einst_btn.isVisibleTo(wp))
    wp.res_spinbox.setValue(40)
    wp.on_voxelize()
    wp.on_solve()
    app.processEvents()
    vm_schnell = float(np.max(wp.computed_results["nodal_stress_vm"]))
    check("PR7 Rapid: erst ein paar schnelle Iterationen im Voxelmodus (Ergebnis da, Ergebnisfläche gezeigt)",
          bool(wp.actors.get("results")) and vm_schnell > 0, f"σ_vM max {vm_schnell:.2f}")
    # --- Moduswechsel per Mausklick
    wp.set_reiter(0)
    app.processEvents()
    QTest.mouseClick(wp.modus_praezise_btn, Qt.LeftButton)
    app.processEvents()
    check("UA1 Klick auf „Exact“ springt direkt in den Reiter „Netz & Modus“ (aus Reiter 1)", wp._reiter == 3, str(wp._reiter))
    check("UA1 Modus Exact: Voxelnetz nicht sichtbar (auch nicht im Reiter Netz), Titel/Statusleiste ohne Voxel, "
          "Submodell/Topologie/Konvergenzstudie weg",
          not any(a.GetVisibility() for a in wp.actors.get("voxel", [])) and "Voxel" not in wp.windowTitle()
          and "Voxel" not in wp.sb_voxels.text() and "NICHT konvergiert" not in wp.sb_solve.text()
          and not wp.sb_gpu.isVisibleTo(wp) and not wp.submodel_btn.isVisibleTo(wp) and not wp.konvergenz_btn.isVisibleTo(wp),
          f"{wp.windowTitle()} | {wp.sb_voxels.text()} | {wp.sb_solve.text()}")
    check("UA1 Modus Exact: Zeilen „Voxelnetz“ und „Ressourcen der Rechnung“ im Ergebnisbaum verborgen",
          all(wp.eval_tree.isRowHidden(r, wp.eval_tree.rootIndex()) for r in range(wp.eval_model.rowCount())
              if str(wp.eval_model.item(r, 0).data() or "") in ("voxel", "resources")))
    wp.set_reiter(3)
    app.processEvents()
    check("PR7 Modus: Klick auf „Exact“ schaltet um (Statuszeile, Knopf, Akzent)",
          wp.modus == "praezise" and wp.modus_praezise_btn.isChecked() and "Exact" in wp.sb_modus.text()
          and "#8b5cf6" in wp.top_bar.styleSheet().lower() + wp.top_bar.styleSheet(), wp.sb_modus.text())
    check("PR7 Modus Exact: Gruppe „Exact-Netz“ sichtbar (Einstellungen, Verfeinern, Vernetzen), Voxelgruppe weg",
          wp.praezise_vorschau_btn.isVisibleTo(wp) and wp.praezise_einst_btn.isVisibleTo(wp)
          and wp.praezise_verfeinern_btn.isVisibleTo(wp) and not wp.voxelize_btn.isVisibleTo(wp))
    check("PR7 Modus Exact: Das Rapid-Ergebnis wird nicht als Exact-Ergebnis gezeigt, Daten bleiben",
          not wp.actors.get("results") and wp.computed_results is not None and wp.praezise_ergebnis is None)
    check("PR7 Reiter: Titel nennt „Exact“", "Exact" in wp.reiter_titel.text(), wp.reiter_titel.text())
    # --- Einstellungen per Dialog
    seen = {}

    def dlg_einst(self):
        seen["feinheit"] = [self.feinheit.itemText(i) for i in range(self.feinheit.count())]
        seen["vor"] = self.vor_label.text()
        seen["nl"] = self.nl_label.text()
        seen["voxel_hinweis"] = self.hat_schnell.text()
        self.aus_voxel.setChecked(False)
        self.feinheit.setCurrentText("Fein")
        seen["vor2"] = self.vor_label.text()
        self.aus_voxel.setChecked(True)
        self.feinheit.setCurrentText("Grob")
        self.stufe.setValue(2)
        self.fhg.setValue(60_000)
        seen["ein_standard"] = self.ein_schritt.isChecked()          # UK3
        seen["ein_tipp"] = self.ein_schritt.toolTip()
        self.ein_schritt.setChecked(True)
        QTest.mouseClick(self.bb.button(QDialogButtonBox.Ok), Qt.LeftButton)
        return QDialog.Accepted
    # UA8/U115: der Dialog ist ohne Modus (3D-Bild bleibt anklickbar) – das Skript bedient ihn nach dem Öffnen
    QTest.mouseClick(wp.praezise_einst_btn, Qt.LeftButton)
    app.processEvents()
    dlg_einst(wp._praezise_dialog)
    app.processEvents()
    check("PR7 Einstellungen: Grob/Mittel/Fein, Voranschlag mit Freiheitsgraden, Zeit und Speicher",
          seen.get("feinheit") == ["Grob", "Mittel", "Fein"] and "Freiheitsgrade" in seen.get("vor", "")
          and "GB" in seen.get("vor", "") and "Voranschlag" in seen.get("vor", ""), seen.get("vor"))
    check("PR7 Einstellungen: Voranschlag folgt den Einstellungen (Fein ohne Verfeinern: anderer Text)",
          seen.get("vor2") != seen.get("vor"), seen.get("vor2"))
    check("PR7 Einstellungen: „Linear gerechnet“ ohne nichtlinearen Werkstoff/Kontakt (automatisch aus Werkstoffen)",
          "Linear gerechnet" in seen.get("nl", ""), seen.get("nl"))
    check("PR7 Einstellungen: Übernehmen speichert (Grob, Stufe 2, 60 000) und ändert das Projekt",
          wp.praezise_einst["feinheit"] == "Grob" and wp.praezise_einst["stufe"] == 2
          and wp.praezise_einst["fhg_max"] == 60_000 and wp.isWindowModified(), str(wp.praezise_einst))
    check("UK3 Einstellungen: „Alle Lastschritte in einem Schritt“ standardmäßig aus, Tipp nennt Nutzen (Rechenzeit) und Grenzen (Schraube, Rückstellung, nächstliegendes Inkrement), Übernehmen speichert die Wahl",
          seen.get("ein_standard") is False and "Rechenzeit" in seen.get("ein_tipp", "") and "Schraube" in seen.get("ein_tipp", "")
          and "nächstliegend" in seen.get("ein_tipp", "") and wp.praezise_einst.get("ein_schritt") is True, seen.get("ein_tipp"))
    wp.praezise_einst["ein_schritt"] = False                          # die folgenden Prüfungen rechnen mit einem Lastschritt
    wp.praezise_einst["threads"] = 2                                   # Rechner nicht auslasten (Tests)
    # --- Vernetzen (UA1: im Hauptfenster, keine Zusatzfenster)
    check("UA1 Vernetzen: Knopf heißt „Vernetzen“, „Netz anzeigen“ und „Größenfeld“ sind vor dem Vernetzen gesperrt",
          wp.praezise_vorschau_btn.text() == "Vernetzen" and not wp.praezise_netz_btn.isEnabled()
          and not wp.praezise_feld_btn.isEnabled())
    fenster_vorher = {id(x) for x in app.topLevelWidgets() if x.isVisible()}
    QTest.mouseClick(wp.praezise_vorschau_btn, Qt.LeftButton)
    app.processEvents()
    # EF2 (N166, Nutzer): während des Vernetzens steht das Feld groß anstelle der 3D-Ansicht (vorher darunter)
    check("UA1 Vernetzen: Fortschritt im Hauptfenster (großes Feld anstelle der 3D-Ansicht, kein eigenes Fenster), Eingaben "
          "gesperrt, Rechnen währenddessen gesperrt",
          wp._praezise_fenster is not None and wp._praezise_fenster.isVisible() and not wp._praezise_fenster.isWindow()
          and wp.central_stack.currentWidget() is wp._praezise_fenster and not wp.solve_btn.isEnabled()
          and not wp.main_dock.isEnabled() and not wp.top_bar.isEnabled() and wp._praezise_fenster.abbrechen_btn.isEnabled())
    fertig_ = warte(lambda: wp._praezise_netz is not None or not wp._praezise_laeuft, 240)
    check("UA1 Vernetzen: kein zusätzliches Fenster und kein Popup, Eingaben wieder frei",
          fertig_ and {id(x) for x in app.topLevelWidgets() if x.isVisible()} <= fenster_vorher and not meldungen
          and wp.main_dock.isEnabled() and wp.top_bar.isEnabled(), "; ".join(meldungen[-2:]))
    check("UA1 nach dem Vernetzen: 3D-Ansicht wieder da, Fortschrittsfeld unter der Ansicht",
          wp.central_stack.currentIndex() == 0 and wp._praezise_fenster is not None
          and wp._praezise_fenster.parent() is wp.centralWidget())
    check("PR7 Netzvorschau: Netz im Bild und Kennzahlen (Elemente, Freiheitsgrade, Netzgüte, Voranschlag) im Fortschrittsfeld",
          wp.actors.get("praezise_netz") and wp._praezise_fenster is not None, "; ".join(meldungen[-2:]))
    if wp._praezise_fenster is not None and wp.actors.get("praezise_netz"):
        vtxt = wp._praezise_fenster.hinweis_label.text()
        check("PR7 Netzvorschau: Text nennt Elemente, Freiheitsgrade, Netzgüte, Voranschlag",
              all(k in vtxt for k in ("Elemente", "Freiheitsgrade", "Netzgüte", "Voranschlag")), vtxt[:160])
        check("UA1 Vernetzen: Kennzahlen stehen auch in der Meldungsleiste",
              any("Netzgüte" in e[1] for e in wp.message_log.entries) and any("Voranschlag" in e[1] for e in wp.message_log.entries))
        check("PR7 Netzvorschau: Bauteil und Voxelnetz ausgeblendet, solange das Netz steht",
              not any(a.GetVisibility() for a in wp.actors.get("cad", [])) and not any(a.GetVisibility() for a in wp.actors.get("voxel", [])))
        check("UA1 Netz-Knöpfe bedienbar, „Netz anzeigen“ an", wp.praezise_netz_btn.isEnabled() and wp.praezise_netz_btn.isChecked()
              and wp.praezise_feld_btn.isEnabled() and not wp.praezise_feld_btn.isChecked())
        QTest.mouseClick(wp.praezise_feld_btn, Qt.LeftButton)
        app.processEvents()
        check("PR7 Netzvorschau: „Größenfeld“ ersetzt das Netz durch das Größenfeld (Elementgröße)",
              bool(wp.actors.get("praezise_netz")) and "Elementgröße (mm)" in wp.plotter.scalar_bars
              and not wp.praezise_netz_btn.isChecked())
        wp.set_reiter(2)
        app.processEvents()
        check("UA1 Netz nur im Reiter „Netz & Modus“: in anderen Reitern kommt das normale Modell",
              not any(a.GetVisibility() for a in wp.actors.get("praezise_netz", []))
              and any(a.GetVisibility() for a in wp.actors.get("cad", [])))
        wp.set_reiter(3)
        app.processEvents()
        QTest.mouseClick(wp.praezise_feld_btn, Qt.LeftButton)
        app.processEvents()
        check("UA1 „Größenfeld“ aus: das normale Modell kommt zurück, kein Voxelgitter",
              not wp.actors.get("praezise_netz") and any(a.GetVisibility() for a in wp.actors.get("cad", []))
              and not any(a.GetVisibility() for a in wp.actors.get("voxel", [])))
        QTest.mouseClick(wp.praezise_netz_btn, Qt.LeftButton)
        app.processEvents()
        check("UA1 „Netz anzeigen“ an/aus: Netz erscheint wieder (Netz bleibt für das Rechnen erhalten)",
              bool(wp.actors.get("praezise_netz")) and wp._praezise_netz_fertig is not None)
    warte(lambda: not wp._praezise_laeuft, 30)
    # --- Rechnen: Hintergrund, Fortschritt, Ergebnis
    vorher_phasen = set()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    app.processEvents()
    fw = wp._praezise_fenster
    check("UA1 Rechnen: Fortschrittsfeld im Hauptfenster (Phase, Abbrechen), Eingaben gesperrt, 3D-Ansicht bedienbar",
          fw is not None and fw.isVisible() and not fw.isWindow() and fw.abbrechen_btn.isEnabled() and wp.isEnabled()
          and not wp.top_bar.isEnabled() and not wp.main_dock.isEnabled() and wp.plotter.interactor.isEnabled())
    n_pump = 0
    t_ = time.time()
    while wp._praezise_laeuft and time.time() - t_ < 300:
        app.processEvents()
        time.sleep(0.03)
        n_pump += 1
        vorher_phasen.add(fw.phase_label.text().split(" – ")[0])
    check("PR7 Rechnen: Phasen im Fortschritt sichtbar (Netz erzeugen, Rechnen, Ergebnis lesen)",
          {"Netz erzeugen", "Rechnen (CalculiX)"} <= vorher_phasen or "Fertig" in fw.phase_label.text(), str(sorted(vorher_phasen)))
    pe = wp.praezise_ergebnis
    check("PR7 Rechnen: Ergebnis übernommen, Reiter „Ergebnisse“, Ergebnisfläche da",
          pe is not None and wp._reiter == 5 and bool(wp.actors.get("results")), "; ".join(meldungen[-2:]))
    if pe is None:
        raise SystemExit("PR7: keine Exact-Rechnung – weitere Prüfungen entfallen: " + "; ".join(meldungen[-3:]))
    check("PR7 Rechnen: Fortschrittsfeld zeigt Zeitbilanz und „Fertig“, Schließen frei, Eingaben wieder frei",
          "Fertig" in fw.phase_label.text() and fw.schliessen_btn.isVisibleTo(fw) and fw.tabelle.rowCount() >= 3
          and wp.solve_btn.isEnabled() and wp.main_dock.isEnabled() and wp.top_bar.isEnabled(), fw.phase_label.text())
    check("UA1 Rechnen: das beim Vernetzen erzeugte Netz wird wiederverwendet (U08), Statusleiste ohne Voxel",
          bool((pe.netz_info or {}).get("wiederverwendet")) and "Voxel" not in wp.sb_voxels.text()
          and "NICHT konvergiert" not in wp.sb_solve.text(), f"{(pe.netz_info or {}).get('wiederverwendet')} {wp.sb_voxels.text()}")
    check("UA1 Rechnen: Fortschrittsfeld nennt kein neues Vernetzen (keine Phase „Netzgröße bestimmen“ in der Zeitbilanz)",
          all("Netzgröße" not in (fw.tabelle.item(r, 0).text() if fw.tabelle.item(r, 0) else "") for r in range(fw.tabelle.rowCount())),
          str([fw.tabelle.item(r, 0).text() for r in range(fw.tabelle.rowCount())]))
    lf = pe.lastfall()
    vm_p = float(np.max(lf.felder["nodal_stress_vm"]))
    check("PR7 Ergebnis: Exact zeigt höhere Spitze am Lochrand als das grobe Voxelnetz (σ_vM max)",
          vm_p > vm_schnell, f"Exact {vm_p:.2f} gegen Voxel {vm_schnell:.2f} MPa")
    F_ = sum(np.asarray(r["force"]) for r in lf.felder["support_reactions"])
    check("PR7 Ergebnis: Lagerreaktion im Gleichgewicht mit der Last (1000 N, ≤ 0,5 %)",
          abs(abs(F_[0]) + abs(F_[1]) + abs(F_[2]) - 1000.0) <= 5.0, f"ΣF = {F_}")
    check("PR7 Kennzeichnung: Titel der Farbskala und Statuszeile nennen „Exact“",
          any("Exact" in t for t in wp.plotter.scalar_bars.keys()) and "Exact" in wp.sb_voxels.text()
          and "Exact" in wp.sb_solve.text() and "Exact" in wp.reiter_titel.text(),
          f"{list(wp.plotter.scalar_bars.keys())} {wp.sb_voxels.text()}")
    names_ = [wp.result_combo.itemText(i) for i in range(wp.result_combo.count())]
    # UA3 (U17–U19): Verdrehung, Spannungsunsicherheit und – mit Re/Rm eines Bauteils – Sicherheit/Auslastung gibt es auch in Exact
    hat_re_ = any(r_ is not None for r_, _s in wp._safety_kennwerte(max(len(wp.cad_parts), 1)).values())
    check("PR7/UA3 Ergebnisliste: Verformung, Spannungen, Verdrehung, Unsicherheit vorhanden; Sicherheit/Auslastung genau dann, wenn ein Werkstoff Re/Rm hat",
          "Spannung Von-Mises (MPa)" in names_ and "Verschiebung (mm)" in names_ and ROTATION_NAME_ in names_
          and "Spannungsunsicherheit (MPa)" in names_ and ("Auslastung (%)" in names_) == hat_re_
          and ("Sicherheit gegen Fließen (-)" in names_) == hat_re_, f"Re vorhanden: {hat_re_}; {names_}")
    # --- Anzeige: Größe wechseln, Verformung, Schnitt, Min/Max, Pfad
    wp.result_combo.setCurrentText("Verschiebung (mm)")
    app.processEvents()
    check("PR7 Anzeige: Größe wechseln (Verschiebung) färbt die Exact-Fläche, Skalentitel bleibt „Exact“",
          wp.active_scalar == "Verschiebung (mm)" and any("Exact" in t and "Verschiebung" in t for t in wp.plotter.scalar_bars.keys()),
          str(list(wp.plotter.scalar_bars.keys())))
    wp.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    app.processEvents()
    p0 = np.array(wp.result_surface.points, copy=True)
    wp.scale_spinbox.setValue(wp.scale_spinbox.value() * 2 + 5)
    app.processEvents()
    check("PR7 Anzeige: Verformungsfaktor verschiebt die Ergebnisfläche",
          float(np.abs(np.asarray(wp.result_surface.points) - p0).max()) > 1e-6)
    wp.minmax_btn.setChecked(True)
    app.processEvents()
    check("PR7 Anzeige: Min/Max-Fähnchen auf der Exact-Fläche", bool(wp.actors.get("minmax")))
    wp.minmax_btn.setChecked(False)
    # Schnitt
    QTest.mouseClick(wp.clip_action_btn, Qt.LeftButton) if not wp.clip_action_btn.isChecked() else None
    app.processEvents()
    check("PR7 Anzeige: Schnittansicht durch das Tet10-Ergebnis (Schnittfläche mit Feldern)",
          wp.clip_action_btn.isChecked() and getattr(wp, "slice_clip_actor", None) is not None
          and wp._section_cap_mesh is not None and wp._section_cap_mesh.n_cells > 0,
          str(getattr(wp, "_section_cap_mesh", None)))
    # Pfad entlang der Ergebnisfläche
    b_ = np.asarray(wp.result_surface.bounds).reshape(3, 2)
    wp.clip_action_btn.setChecked(False)
    app.processEvents()
    pa, pb = wp._undeformed_point(wp.result_surface.points[0]), wp._undeformed_point(wp.result_surface.points[len(wp.result_surface.points) // 2])
    try:
        s_, v_, nm_, sp_ = wp.surface_path_values(pa, pb, n=30)
        check("PR7 Anzeige: Pfad entlang der Ergebnisfläche liefert Werte der Exact-Rechnung",
              len(v_) == 30 and np.isfinite(v_).sum() >= 20, f"{np.nanmin(v_):.2f} … {np.nanmax(v_):.2f} MPa")
    except Exception as e_:                                                           # noqa: BLE001
        check("PR7 Anzeige: Pfad entlang der Ergebnisfläche liefert Werte der Exact-Rechnung", False, repr(e_))
    # Sonde an Punkten (Tet10 mit quadratischen Formfunktionen)
    pt_ = np.asarray(pe.netz.knoten[pe.netz.tets[0, :4]]).mean(axis=0)
    check("PR7 Sonde: Wert an einem Punkt im Netz (Tet10-Formfunktionen) endlich",
          np.isfinite(pe.werte_an([pt_], "nodal_stress_vm")).all())
    # --- Rückkehr in den Rapid-Modus
    QTest.mouseClick(wp.modus_schnell_btn, Qt.LeftButton)
    app.processEvents()
    check("PR7 Rückkehr: Rapid zeigt wieder das Voxelergebnis (Skala ohne „Exact“), Exact-Ergebnis bleibt erhalten",
          wp.modus == "schnell" and bool(wp.actors.get("results")) and wp.praezise_ergebnis is pe
          and not any("Exact" in t for t in wp.plotter.scalar_bars.keys()), str(list(wp.plotter.scalar_bars.keys())))
    QTest.mouseClick(wp.modus_praezise_btn, Qt.LeftButton)
    app.processEvents()
    check("PR7 Rückkehr: Exact zeigt das Ergebnis ohne neue Rechnung",
          bool(wp.actors.get("results")) and wp.praezise_ergebnis is pe and any("Exact" in t for t in wp.plotter.scalar_bars.keys()))
    # --- Veralten
    wp._mark_results_stale("Test: Last geändert")
    check("PR7 Veralten: Änderung am Modell markiert das Exact-Ergebnis als veraltet (gelbes Band)",
          wp._praezise_stale and wp.stale_band.isVisibleTo(wp))
    # --- Speichern und Laden
    pfad_ = os.path.join(work, "pr7.json")
    wp.project_file = pfad_
    import json as _json
    with open(pfad_, "w", encoding="utf-8") as f_:                     # wie save_project_files, ohne Dateidialog
        _json.dump(wp._collect_project_data(os.path.abspath(wp.cad_path)), f_)
    with open(pfad_, encoding="utf-8") as f_:
        daten_ = json.load(f_)
    check("PR7 Projekt: Einstellungen stehen in der Projektdatei (Schlüssel „praezise“)",
          daten_.get("praezise", {}).get("feinheit") == "Grob" and daten_["praezise"].get("fhg_max") == 60_000, str(daten_.get("praezise")))
    wp.praezise_einst["feinheit"] = "Fein"
    wp.load_project_file(pfad_)
    app.processEvents()
    check("PR7 Projekt: Laden stellt die Einstellungen wieder her und verwirft das alte Exact-Ergebnis",
          wp.praezise_einst["feinheit"] == "Grob" and wp.praezise_ergebnis is None)
    # --- Fehlerfälle für Anwender
    wp.set_modus("praezise")
    wp.praezise_einst["threads"] = 2
    import src.praezise.ccx_lauf as CL
    orig_finde = CL.finde_ccx

    def ohne_ccx():
        raise CL.RechenkernFehlt(CL.meldung_text("Rechenkern CalculiX nicht gefunden", "ccx.exe fehlt.", "Ordner rechenkern\\bin anlegen."))
    CL.finde_ccx = ohne_ccx
    meldungen.clear()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    app.processEvents()
    check("PR7 Fehler ccx fehlt: Meldung mit Installationshinweis, keine Rechnung gestartet",
          meldungen and "Rechenkern" in meldungen[-1] and "rechenkern" in meldungen[-1].lower() and not wp._praezise_laeuft
          and wp._praezise_thread is None, str(meldungen[-1:]))
    CL.finde_ccx = orig_finde
    import importlib.util as _iu
    orig_spec = _iu.find_spec
    _iu.find_spec = lambda name, *a, **k: None if name == "gmsh" else orig_spec(name, *a, **k)
    meldungen.clear()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    app.processEvents()
    check("PR7 Fehler Gmsh fehlt: Meldung mit Installationsbefehl (pip install gmsh)",
          meldungen and "pip install gmsh" in meldungen[-1] and not wp._praezise_laeuft, str(meldungen[-1:])[:200])
    _iu.find_spec = orig_spec
    # nicht übersetzbar: vor der Rechnung klar melden
    orig_vor = PZ.vorabpruefung
    PZ.vorabpruefung = lambda a: ["„Schraube“: folgt mit PR6 – Vorspannung"]
    meldungen.clear()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    app.processEvents()
    check("PR7 Fehler nicht übersetzbar: Liste mit Grund vor dem Rechnen, Hinweis auf den Rapid-Modus",
          meldungen and "nicht übersetzbar" in meldungen[-1] and "Schraube" in meldungen[-1] and "Rapid" in meldungen[-1]
          and not wp._praezise_laeuft, str(meldungen[-1:])[:200])
    PZ.vorabpruefung = orig_vor
    class _A:
        kontakte = []
        @staticmethod
        def uebersetzbarkeit():
            return [("Schraube", "spaeter", "PR6", "Vorspannung"), ("Fest", "uebersetzt", "PR1", "ok")]
    check("PR7 Vorabprüfung: nennt nur Nicht-Übersetzbares mit Paket und Grund",
          PZ.vorabpruefung(_A) == ["„Schraube“: folgt mit PR6 – Vorspannung"], str(PZ.vorabpruefung(_A)))
    # Netz scheitert: Obergrenze der Freiheitsgrade viel zu klein
    wp.praezise_einst.update(fhg_max=1_500, feinheit="Grob", aus_voxel=False)
    meldungen.clear()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    warte(lambda: not wp._praezise_laeuft and wp._praezise_thread is None, 120)
    check("PR7 Fehler Netz: Meldung nennt Ursache und Abhilfe (Obergrenze/Netz), kein Ergebnis übernommen",
          meldungen and any(k in meldungen[-1] for k in ("Obergrenze", "Netz", "Vernetz")) and wp.praezise_ergebnis is None
          and wp.solve_btn.isEnabled(), str(meldungen[-1:])[:300])
    # keine Konvergenz: Text mit Tipps
    from src.praezise.rechnung import RechnungFehler
    meldungen.clear()
    wp._praezise_fenster = PF.PraeziseFortschritt(wp, "x")
    wp._praezise_gescheitert(RechnungFehler("Keine Konvergenz in Lastfall 1, Schritt 1 von 1: erreicht 50 % der Schrittlast\n"
                                            "Ursache: (vermutet) Traglast erreicht\nAbhilfe: Last verringern"), "Exact Rechnung")
    check("PR7 Fehler keine Konvergenz: Ort/Ursache/Abhilfe aus der Rechnung plus Tipps (Lastschritte, große Verformungen)",
          meldungen and "Keine Konvergenz" in meldungen[-1] and "Tipps" in meldungen[-1] and "Lastschritte" in meldungen[-1],
          str(meldungen[-1:])[:200])
    wp._praezise_panel_weg()
    # Abbruch
    wp.praezise_einst.update(fhg_max=80_000, feinheit="Mittel", aus_voxel=False)
    meldungen.clear()
    QTest.mouseClick(wp.solve_btn, Qt.LeftButton)
    app.processEvents()
    fw = wp._praezise_fenster
    warte(lambda: fw.phase_label.text() != "Rechnung startet …", 60)
    QTest.mouseClick(fw.abbrechen_btn, Qt.LeftButton)
    warte(lambda: not wp._praezise_laeuft and wp._praezise_thread is None, 60)
    check("PR7 Abbruch: Rechnung endet ohne Ergebnis und ohne Fehlerdialog, Rechnen wieder frei",
          wp.praezise_ergebnis is None and not meldungen and wp.solve_btn.isEnabled() and "abgebrochen" in wp.statusBar().currentMessage(),
          wp.statusBar().currentMessage())
    wp.setWindowModified(False)
    wp.close()

    # ------------------------------------------------------------------ UA5: Modellbaum je Reiter, Icons, Neues Projekt, Haken, Vorschaubild
    from build123d import Box as _UBox, Cylinder as _UCyl, Compound as _UComp, export_step as _uexp
    from src.geometry.importer import face_to_polydata as _u_fpd
    from src.fenster.modellbaum import gruppe_von as _u_gruppe
    pfad_u = os.path.join(work, "ua5")
    os.makedirs(pfad_u)
    f_u = os.path.join(pfad_u, "Block_Bolzen.step")
    _uexp(_UComp(children=[_UBox(60, 30, 20) - _UCyl(5, 20), _UCyl(5, 40)]), f_u)
    wu = M.MainWindow()
    wu.resize(1300, 800)
    wu.show()
    app.processEvents()
    wu.on_import_cad(f_u)
    app.processEvents()

    def fe_u(f_, i_):
        return {"face": f_, "hash": M.face_hash(f_), "mesh": _u_fpd(f_), "part_idx": i_}
    fl0, fl1 = wu.cad_parts[0]["shape"].faces(), wu.cad_parts[1]["shape"].faces()
    # Lasten zuerst am zweiten Bauteil: die Reihenfolge im Baum richtet sich trotzdem nach dem Bauteil
    wu._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "Vektor [0.0, 0.0, -500.0] N",
                              override_faces=[fe_u(max(fl1, key=lambda f_: f_.center().Z), 1)])
    wu._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)",
                              override_faces=[fe_u(min(fl0, key=lambda f_: f_.center().X), 0)])
    wu._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa",
                              override_faces=[fe_u(max(fl0, key=lambda f_: f_.center().X), 0)])
    wu.part_materials[1] = {"E": 70000.0, "nu": 0.33, "rho": 2.7}
    wu._detect_contacts(report=False)
    wu.on_add_gravity()

    def baum_u(k_):
        wu.set_reiter(k_)
        for _ in range(4):
            app.processEvents()
        return [(str(wu.setup_model.item(r_, 0).data() or ""), wu.setup_model.item(r_, 0).text())
                for r_ in range(wu.setup_model.rowCount())
                if not wu.setup_tree.isRowHidden(r_, wu.setup_tree.rootIndex())]
    sicht = {k_: baum_u(k_) for k_ in range(5)}
    gr = {k_: [_u_gruppe(s_[0]) for s_ in v_] for k_, v_ in sicht.items()}
    check("UA5 Baum Geometrie: nur Bauteile", [s_[0] for s_ in sicht[0]] == ["part_0", "part_1"], str(sicht[0]))
    check("UA5 Baum Werkstoffe: je Bauteil sein Werkstoff, dann seine Kontakte (KB2/N22: jeder Kontakt unter BEIDEN Bauteilen)",
          [s_[0] for s_ in sicht[1]] == ["part_0", "mat_0", "contact_0", "part_1", "mat_1", "kontaktref_0"], str(sicht[1]))
    check("UA5 Baum Werkstoffe: Werkstoff je Bauteil (Standard bzw. eigener)",
          "(Standard)" in sicht[1][1][1] and "70000" in sicht[1][4][1] and "(Standard)" not in sicht[1][4][1], str(sicht[1]))
    check("UA5 Baum Lasten & Lager: je Bauteil Lager, Lasten – Werkstoffe und Kontakte ausgeblendet (SL1, Schalter „alles zeigen“), danach die Schwerkraft",
          gr[2] == ["part", "bc", "bc", "part", "bc", "gravity"], str(gr[2]))
    check("UA5 Baum Netz & Modus: Bauteile und Gitter, keine Lasten", all(g_ in ("part", "gridframe", "voxel", "andere") for g_ in gr[3])
          and "bc" not in gr[3] and "gridframe" in gr[3], str(gr[3]))
    check("UA5 Baum Rechnen: alles", {"part", "mat", "bc", "gravity", "contact", "gridframe"} <= set(gr[4]), str(gr[4]))
    check("UA5 Baum: Zeilen bleiben im Modell, nur ausgeblendet (Rückkehr zeigt wieder alles)",
          [s_[0] for s_ in baum_u(0)] == ["part_0", "part_1"] and len(baum_u(2)) == len(sicht[2]))

    # Icons: je Art ein Icon, farbig = aktiv, grau und durchgestrichen = aus; Klick auf das Icon schaltet den Haken
    wu.set_reiter(2)
    app.processEvents()
    zeilen_u = {str(wu.setup_model.item(r_, 0).data()): r_ for r_ in range(wu.setup_model.rowCount())}
    namen_u = {k_: (wu._baum_icon_spez(wu.setup_model.index(r_, 0)) or (None,))[0] for k_, r_ in zeilen_u.items()}
    bc_keys_u = [b_["key"] for b_ in wu.bcs]
    check("UA5 Icons: Bauteil, Werkstoff, Lager, Kraft, Druck, Schwerkraft, Kontakt je eigenes Icon",
          namen_u["part_0"] == "part" and namen_u["mat_0"] == "material" and namen_u["gravity"] == "gravity"
          and namen_u["contact_0"] == "contact" and {namen_u[k_] for k_ in bc_keys_u} == {"force", "support", "druck"}, str(namen_u))
    wu.set_reiter(0)
    app.processEvents()
    tv_u = wu.setup_tree
    idx_u = wu.setup_model.index(zeilen_u["part_1"], 0)
    rect_u = tv_u.visualRect(idx_u)
    pos_u = rect_u.center()
    pos_u.setX(rect_u.left() + 12)
    haken0 = wu._part_item(1).checkState()
    QTest.mouseClick(tv_u.viewport(), Qt.LeftButton, pos=pos_u)
    app.processEvents()
    haken1 = wu._part_item(1).checkState()
    QTest.mouseClick(tv_u.viewport(), Qt.LeftButton, pos=pos_u)
    app.processEvents()
    check("UA5 Icon statt Kästchen: Klick auf das Icon schaltet den Haken aus und wieder an",
          haken0 == Qt.Checked and haken1 == Qt.Unchecked and wu._part_item(1).checkState() == Qt.Checked,
          f"{haken0}, {haken1}, {wu._part_item(1).checkState()}")
    from src.ui.icons import baum_icon as _u_icon
    check("UA5 Icon aus: graues, durchgestrichenes Bild unterscheidet sich vom farbigen",
          _u_icon("part", "#4a90d9", False).pixmap(20, 20).toImage() != _u_icon("part", "#4a90d9", True).pixmap(20, 20).toImage())

    # Neues Projekt fragt bei ungespeicherten Änderungen
    fragen_u = []
    antwort_u = ["abbrechen"]
    wu._rueckfrage_im_test = True                       # sonst fragt die Plattform „offscreen“ nie
    wu._ungespeichert_rueckfrage = lambda text_: (fragen_u.append(text_), antwort_u[0])[1]
    gespeichert_u = []
    wu.save_project_files = lambda: (gespeichert_u.append(1), True)[1]
    wu.setWindowModified(False)
    n_vor = len(wu.cad_parts)
    wu.on_new_project_fragen()
    check("UA5 Neues Projekt ohne Änderungen: keine Rückfrage, Projekt leer", not fragen_u and not wu.cad_parts)
    wu.on_import_cad(f_u)
    app.processEvents()
    wu.setWindowModified(True)
    wu.on_new_project_fragen()
    check("UA5 Neues Projekt: Rückfrage, „Abbrechen“ behält das Projekt", len(fragen_u) == 1 and len(wu.cad_parts) == n_vor)
    antwort_u[0] = "speichern"
    wu.on_new_project_fragen()
    check("UA5 Neues Projekt: „Speichern“ speichert, dann leer", len(fragen_u) == 2 and gespeichert_u == [1] and not wu.cad_parts)
    wu.on_import_cad(f_u)
    app.processEvents()
    wu.setWindowModified(True)
    wu.save_project_files = lambda: False
    wu.on_new_project_fragen()
    check("UA5 Neues Projekt: Speichern schlägt fehl/abgebrochen → Projekt bleibt", len(wu.cad_parts) == n_vor)
    antwort_u[0] = "verwerfen"
    wu.on_new_project_fragen()
    check("UA5 Neues Projekt: „Verwerfen“ leert ohne Speichern", not wu.cad_parts)

    # Haken Rechnen/Ergebnisse/Bericht auch für ein (geladenes) Exact-Ergebnis, Netz für Netz/Ergebnis im Modus Exact
    import types as _utypes
    wu.on_import_cad(f_u)
    app.processEvents()
    wu._update_steps()
    erledigt0 = set(wu._steps_key[0])
    wu.praezise_ergebnis = _utypes.SimpleNamespace(netz=_utypes.SimpleNamespace(tets=[0, 1, 2]))   # nur, was die Statusleiste liest
    wu.modus = "praezise"
    wu._update_steps()
    erledigt1 = set(wu._steps_key[0])
    wu.praezise_ergebnis = None
    wu.modus = "schnell"
    wu._update_steps()
    check("UA5 Haken: Exact-Ergebnis → Rechnen, Ergebnisse, Bericht (und Netz) erledigt, vorher nicht",
          not ({"solve", "eval", "report"} & erledigt0) and {"solve", "eval", "report", "mesh"} <= erledigt1,
          f"{sorted(erledigt0)} → {sorted(erledigt1)}")

    # Vorschaubild: eigene isometrische Kamera, die Kamera des Nutzers bleibt
    wu.plotter.camera_position = [(0.0, -200.0, 5.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)]
    vor_u = tuple(round(c_, 6) for c_ in wu.plotter.renderer.GetActiveCamera().GetPosition())
    proj_u = os.path.join(pfad_u, "p.json")
    wu._vorschau_speichern(proj_u)
    nach_u = tuple(round(c_, 6) for c_ in wu.plotter.renderer.GetActiveCamera().GetPosition())
    check("UA5 Vorschaubild: Kamera des Nutzers bleibt unverändert", vor_u == nach_u, f"{vor_u} / {nach_u}")
    from src.ui.startseite import vorschau_pfad as _u_vp
    if os.path.exists(_u_vp(proj_u)):
        from PySide6.QtGui import QImage as _UQImage
        check("UA5 Vorschaubild: Datei 320 px breit", _UQImage(_u_vp(proj_u)).width() == 320)
    wu.setWindowModified(False)
    wu.close()

    # ------------------------------------------------------------------ EL1: Einstellungen → Einführung anzeigen, Erststart
    import src.tutorial as TU
    we = M.MainWindow()
    we.resize(1500, 900)
    we.show()
    app.processEvents()
    _ini.remove(TU.SCHLUESSEL_GESEHEN)                                 # leerer Zustand wie beim allerersten Start
    check("EL1 Hilfe: Eintrag 'Einführung anzeigen' mit allen Teilen (seit EW1 im Menü Hilfe, nicht in Einstellungen)",
          we.einfuehrung_menue.menuAction() in we.hilfe_menu.actions() and we.einfuehrung_menue.menuAction() not in we.settings_menu.actions()
          and [a.text() for a in we.einfuehrung_menue.actions()] == [n for _, n in TU.TEILE],
          str([a.text() for a in we.einfuehrung_menue.actions()]))
    check("EL1 Erststart (leerer Zustand): Einführung noch nicht gesehen", TU.einfuehrung_gesehen(we) is False)
    TU.erststart_pruefen(we, verzoegerung_ms=10)
    warte(lambda: TU.aktive_fuehrung(we) is not None, 10)
    fe = TU.aktive_fuehrung(we)
    check("EL1 Erststart: öffnet sich von selbst, Flag gesetzt, Projekt unverändert",
          fe is not None and fe.teil == "erststart" and TU.einfuehrung_gesehen(we) and not we.isWindowModified())
    fe.abbrechen()
    for teil, _name in TU.TEILE[1:4]:                                  # Reiter, Modus, Vergleich: Menüpunkt startet genau diesen Teil
        we.einfuehrung_aktionen[teil].trigger()
        app.processEvents()
        ft = TU.aktive_fuehrung(we)
        check(f"EL1 Einstellungen: '{teil}' startet genau diesen Teil", ft is not None and ft.teil == teil and ft.index == 0)
        ft.abbrechen()
    check("EL1 Einstellungen: zweiter Aufruf nach 'gesehen' startet wieder, ohne Erststart-Automatik",
          TU.erststart_pruefen(we, verzoegerung_ms=10) is False)
    we.setWindowModified(False)
    we.close()

finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
