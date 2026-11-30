# testart: gpu
"""Test "Geometrie anpassen": Operationen mit Flächenhistorie und der Ablauf über die echte GUI (offscreen).
Aufruf: venv\\Scripts\\python.exe tests\\test_geometry_edit.py"""
import os, sys, time, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def main():
    from build123d import Box, Cylinder, Pos, Axis, fillet, export_step, Edge
    from src.geometry import geometry_edit as ge

    # ------------------------------------------------------------------ 1) Operationen direkt
    def fresh():
        pt = Box(100, 40, 10) - Pos(20, 0, 0) * Cylinder(5, 10)
        return fillet(pt.edges().filter_by(Axis.Z).group_by(Axis.X)[-1], 4).solids()[0].wrapped

    s0 = fresh()
    F = ge.ordered_faces(s0)
    V0 = ge._volume(s0)
    top = max(range(len(F)), key=lambda i: ge.face_anchor(F[i])[0][2])
    hole = [i for i, f in enumerate(F) if (c := ge.cylinder_info(f)) and c[3]]
    fil = [i for i, f in enumerate(F) if (c := ge.cylinder_info(f)) and not c[3]]
    A_top = 100 * 40 - np.pi * 25 - (4 * 4 - np.pi * 4) * 2

    sh, m, _ = ge.run_operation(fresh(), "thicken", {"faces": [top], "value": 3.0})
    NF = ge.ordered_faces(sh)
    check("Aufdicken +3: Volumen", abs(ge._volume(sh) - V0 - 3 * A_top) < 1e-3 * V0, f"dV={ge._volume(sh) - V0:.1f}")
    check("Aufdicken: Deckfläche wandert auf z=8", len(m[top]) == 1 and abs(ge.face_anchor(NF[m[top][0]])[0][2] - 8) < 1e-6)
    sh, m, _ = ge.run_operation(fresh(), "thicken", {"faces": [top], "value": -2.0})
    check("Abtragen -2: Volumen", abs(ge._volume(sh) - V0 + 2 * A_top) < 1e-3 * V0, f"dV={ge._volume(sh) - V0:.1f}")
    sh, m, _ = ge.run_operation(fresh(), "remove_faces", {"faces": hole})
    check("Bohrung löschen", abs(ge._volume(sh) - V0 - np.pi * 25 * 10) < 1e-3 * V0 and m[hole[0]] == [])
    sh, m, _ = ge.run_operation(fresh(), "remove_faces", {"faces": fil})
    check("Radien löschen", ge._volume(sh) > V0 and all(m[i] == [] for i in fil))
    sh, m, _ = ge.run_operation(fresh(), "move_hole", {"faces": hole, "vector": [-15, 5, 0]})
    NF = ge.ordered_faces(sh)
    c = ge.cylinder_info(NF[m[hole[0]][0]]) if m[hole[0]] else None
    check("Bohrung verschieben", c is not None and np.allclose(c[1][:2], [5, 5], atol=1e-6)
          and abs(ge._volume(sh) - V0) < 1e-6 * V0, f"Achse {None if c is None else c[1]}")
    sh, m, _ = ge.run_operation(fresh(), "hole_diameter", {"faces": hole, "value": 6.0})
    check("Durchmesser 10 -> 6", abs(ge._volume(sh) - V0 - np.pi * (25 - 9) * 10) < 1e-3 * V0)
    E = ge.ordered_edges(s0)
    from build123d import Edge
    zedges = [i for i, e in enumerate(E) if abs(Edge(e).center().X + 50) < 1e-6 and abs(abs(Edge(e).center().Y) - 20) < 1e-6]
    sh, m, _ = ge.run_operation(fresh(), "add_fillet", {"edges": zedges, "value": 3.0})
    check("Radius hinzufügen", abs(ge._volume(sh) - V0 + 2 * (9 - np.pi * 9 / 4) * 10) < 1e-3 * V0
          and all(len(v) >= 1 for v in m.values()))
    sh, m, _ = ge.run_operation(fresh(), "offset", {"faces": [top], "value": 1.0})
    check("Offset einer Fläche", abs(ge._volume(sh) - V0 - A_top) < 1e-3 * V0)
    try:
        ge.run_operation(fresh(), "thicken", {"faces": [top], "value": -20.0})
        check("Abtragen zu tief -> Fehlermeldung", False)
    except ge.GeometryEditError as e:
        check("Abtragen zu tief -> Fehlermeldung", True, str(e)[:60])

    # ------------------------------------------------------------------ 1b) Fasen, Teilflächen, Bohrungsmerkmal
    # Platte mit Bohrung, Fase oben und Radius unten; Rotationsflächen wie in vielen STEP-Dateien in Hälften geteilt
    from build123d import chamfer, GeomType
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Torus

    def split_part():
        pt = Box(60, 40, 10) - Pos(10, 0, 0) * Cylinder(6, 10)
        pt = chamfer(pt.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z)[-1], 1.5)
        pt = fillet(pt.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z)[0], 1.0)
        d = ShapeUpgrade_ShapeDivideClosed(pt.solids()[0].wrapped)
        d.SetNbSplitPoints(1)
        d.Perform()
        return ge._solids(d.Result())[0]

    s2 = split_part()
    F2 = ge.ordered_faces(s2)
    V2 = ge._volume(s2)
    cyl2 = [i for i, f in enumerate(F2) if ge._surface_type(f) == GeomAbs_Cylinder]
    cone2 = [i for i, f in enumerate(F2) if ge._surface_type(f) == GeomAbs_Cone]
    tor2 = [i for i, f in enumerate(F2) if ge._surface_type(f) == GeomAbs_Torus]
    check("Testteil: Bohrung, Fase, Radius je in zwei Hälften", len(cyl2) == len(cone2) == len(tor2) == 2)
    check("Teilflächen: Fasenhälfte -> beide Hälften", ge.same_surface_faces(s2, cone2[0]) == sorted(cone2))
    check("Teilflächen: Radiushälfte -> beide Hälften", ge.same_surface_faces(s2, tor2[0]) == sorted(tor2))
    top2 = max(range(len(F2)), key=lambda i: ge.face_anchor(F2[i])[0][2])
    check("Teilflächen: Deckfläche bleibt allein", ge.same_surface_faces(s2, top2) == [top2])
    feat = ge.hole_feature_faces(s2, cyl2[0])
    check("Bohrungsmerkmal: Zylinder + Fase + Radius", feat == sorted(cyl2 + cone2 + tor2), f"{feat}")
    sh, m, ch, v = ge.run_operation_full(split_part(), "move_hole", {"faces": feat, "vector": [-15, 5, 0]})
    NF2 = ge.ordered_faces(sh)
    axes = [ge._axis_of(NF2[j]) for i in feat for j in m[i] if ge._axis_of(NF2[j]) is not None]
    check("Bohrung mit Fase und Radius verschieben (Drehkörper)",
          abs(v - V2) < 1e-6 * V2 and all(m[i] for i in feat) and axes and np.allclose(axes[0][0][:2], [-5, 5], atol=1e-6),
          f"dV={v - V2:+.2e}")
    E2 = ge.ordered_edges(s2)
    straight = [i for i, e in enumerate(E2) if abs(Edge(e).center().Z - 5) < 1e-6 and abs(abs(Edge(e).center().Y) - 20) < 1e-6]
    for kw, dv_exp, name in (({"value": 1.0}, -30.0, "Fase 1 mm"), ({"value": 1.0, "value2": 2.0}, -60.0, "Fase 1 × 2 mm"),
                             ({"value": 1.0, "angle": 30.0}, -0.5 * np.tan(np.radians(30)) * 60, "Fase 1 mm × 30°")):
        sh, m, ch, v = ge.run_operation_full(split_part(), "add_chamfer", dict(edges=straight[:1], **kw))
        check(name, abs(v - V2 - dv_exp) < 1e-6 * V2, f"dV={v - V2:+.3f}, erwartet {dv_exp:+.3f}")
    rim = ge.face_boundary_edges(s2, cyl2[0])
    check("Randkanten der Bohrung: 4 Halbkreise, keine Trennlinien", len(rim) == 4 and
          all(ge.BRepAdaptor_Curve(E2[i]).GetType() == ge.GeomAbs_Circle for i in rim), f"{rim}")
    chain = ge.edge_chain(s2, rim[0])
    check("Tangentenkette: Halbkreis -> ganzer Rand", len(chain) == 2, f"{chain}")
    sh, m, ch, v = ge.run_operation_full(split_part(), "add_fillet", {"edges": chain, "value": 0.5})
    check("Radius an doppelt gewählter Kette", v < V2 and all(len(x) >= 1 for x in m.values()))

    # ------------------------------------------------------------------ 2) Ablauf über die GUI
    from PySide6.QtWidgets import QApplication, QMessageBox, QDialog
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.geometry.importer import face_to_polydata
    from src.geometry_edit_dialog import GeometryEditDialog
    messages = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: messages.append((_n, title, text))))

    work = tempfile.mkdtemp(prefix="fem_geoedit_")
    step_path = os.path.join(work, "platte.step")
    export_step(Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10), step_path)
    w = M.MainWindow()
    w.on_import_cad(step_path)

    def entry(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}
    faces = w.cad_parts[0]["shape"].faces()
    fx_min = min(faces, key=lambda f: f.center().X)
    fx_max = max(faces, key=lambda f: f.center().X)
    hole_f = [f for f in faces if "CYLINDER" in str(f.geom_type).upper()]
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[entry(fx_min)])
    w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "Vektor [0.0, 0.0, -500.0] N",
                             override_faces=[entry(fx_max)])
    w._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa", override_faces=[entry(f) for f in hole_f])
    w.res_spinbox.setValue(40)
    w.on_voxelize()
    w.on_solve()
    check("Ausgangsmodell gelöst", w.computed_results is not None)

    def run_op(dlg, tool_idx, sel, **vals):
        dlg.tool_combo.setCurrentIndex(tool_idx)
        for k, v in vals.items():
            getattr(dlg, k).setValue(v)
        if sel is not None:
            dlg.sel_part, dlg.sel_ids = 0, list(sel)
        n_before = len(dlg.states)
        dlg._run()
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 150:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()
        return len(dlg.states) == n_before + 1

    def mouse(dlg, event, x, y, ctrl=False):
        """Echtes Mausereignis über den Interaktor (geht durch den Interaktionsstil des Fensters)."""
        iren = dlg.plotter.iren.interactor
        iren.SetEventInformation(int(x), int(y), int(ctrl), 0)
        iren.InvokeEvent(event)
        app.processEvents()

    def local_index(dlg, pred):
        st = dlg.state
        return [f.index - st["offsets"][0] for f in st["faces"] if f.part_idx == 0 and pred(f)]

    dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
    dlg.resize(1200, 800)
    dlg.show()
    app.processEvents()
    # offscreen hat das VTK-Fenster sonst die Größe 0x0 (Klickkoordinaten wären bedeutungslos)
    sz = dlg.plotter.interactor.size()
    dlg.plotter.ren_win.SetSize(sz.width(), sz.height())
    # Klick auf die Bohrung (Bildschirmkoordinaten) -> beide Teilflächen gewählt
    dlg.tool_combo.setCurrentIndex(1)
    ren = dlg.plotter.renderer
    dlg.plotter.view_isometric()
    app.processEvents()
    # Schrägansicht: der Sichtstrahl auf die Bohrungswand (x = 24, Mitte) geht durch die Bohrungsöffnung
    ren.SetWorldPoint(24.0, 0.0, 0.0, 1.0)
    ren.WorldToDisplay()
    x, y, _ = ren.GetDisplayPoint()
    # Hover: Fläche unter der Maus wird hervorgehoben
    mouse(dlg, "MouseMoveEvent", x, y)
    t0 = time.time()
    while dlg._hover_actor is None and time.time() - t0 < 2:
        app.processEvents()
        time.sleep(0.02)
    check("Hover hebt Fläche hervor", dlg._hover_actor is not None and dlg._hover_key is not None
          and dlg.state["faces"][dlg._hover_key[1]].ftype == "CYLINDER", f"{dlg._hover_key}")
    # Rechtsklick wählt; Kamera bleibt unverändert (kein Zoom mit der rechten Taste)
    cam0 = dlg.plotter.camera_position
    mouse(dlg, "RightButtonPressEvent", x, y)
    mouse(dlg, "MouseMoveEvent", x, y + 40)
    mouse(dlg, "RightButtonReleaseEvent", x, y + 40)
    check("Rechte Taste zoomt nicht", np.allclose(np.array(cam0.to_list(), dtype=float), np.array(dlg.plotter.camera_position.to_list(), dtype=float)))
    sel_types = {str(dlg.state["faces"][i].ftype) for i in dlg.sel_ids}
    check("Rechtsklick: Bohrung (alle Teilflächen) gewählt", sel_types == {"CYLINDER"} and len(dlg.sel_ids) == len(hole_f),
          f"{len(dlg.sel_ids)} Flächen, {sel_types}")
    ok1 = run_op(dlg, 1, None, mv_x=-10.0, mv_y=5.0, mv_z=0.0)
    check("GUI: Bohrung verschoben", ok1, dlg.busy_label.text()[:80])
    xmax = local_index(dlg, lambda f: f.ftype == "PLANE" and f.normal is not None and f.normal[0] > 0.99)
    # Strg+Rechtsklick: mehrere Flächen; einfacher Rechtsklick ersetzt die Auswahl
    dlg.tool_combo.setCurrentIndex(0)
    app.processEvents()
    st = dlg.state
    def disp(pt):
        ren.SetWorldPoint(*pt, 1.0)
        ren.WorldToDisplay()
        return ren.GetDisplayPoint()[:2]
    top_pt, side_pt = disp((0.0, 0.0, 5.0)), disp((0.0, 30.0, 0.0))
    mouse(dlg, "RightButtonPressEvent", *top_pt)
    top_sel = list(dlg.sel_ids)                  # Deckfläche samt ihrer ebenen Teilstücke (Teilflächen-Erkennung)
    mouse(dlg, "RightButtonPressEvent", *side_pt, ctrl=True)
    check("Strg+Rechtsklick: weitere Fläche dazu", len(dlg.sel_ids) > len(top_sel) and set(top_sel) <= set(dlg.sel_ids),
          f"{len(top_sel)} -> {len(dlg.sel_ids)}")
    mouse(dlg, "RightButtonPressEvent", *top_pt)
    check("Rechtsklick ersetzt Auswahl", sorted(dlg.sel_ids) == sorted(top_sel))
    ok2 = run_op(dlg, 0, xmax, thick_val=5.0)
    check("GUI: Stirnfläche aufgedickt", ok2, dlg.busy_label.text()[:80])
    # Kante per Klick wählen und verrunden, danach rückgängig
    dlg.tool_combo.setCurrentIndex(4)
    app.processEvents()
    ren.SetWorldPoint(-50.0, 30.0, 0.0, 1.0)
    dlg.plotter.view_isometric()
    app.processEvents()
    ren.SetWorldPoint(-50.0, 30.0, 0.0, 1.0)
    ren.WorldToDisplay()
    ex, ey, _ = ren.GetDisplayPoint()
    mouse(dlg, "RightButtonPressEvent", ex, ey)
    mouse(dlg, "RightButtonReleaseEvent", ex, ey)
    check("Rechtsklick: Kante gewählt", len(dlg.sel_ids) == 1)
    ok3 = run_op(dlg, 4, None, fil_val=2.0)
    check("GUI: Radius hinzugefügt", ok3, dlg.busy_label.text()[:80])
    dlg._undo()
    check("Rückgängig", len(dlg.states) == 3 and dlg.op_list.count() == 2)
    # Randbedingungen folgen der Geometrie (Anzeige im Fenster)
    cur_force, lost_force = dlg._bc_current(1)
    cur_pr, lost_pr = dlg._bc_current(2)
    st = dlg.state
    check("BC Kraft: auf verschobener Stirnfläche", not lost_force and len(cur_force) >= 1
          and all(abs(st["faces"][j].centroid[0] - 55) < 1e-6 for j in cur_force))
    check("BC Druck: auf verschobener Bohrung", not lost_pr and len(cur_pr) == len(hole_f)
          and all(st["faces"][j].ftype == "CYLINDER" and np.allclose(st["faces"][j].axis_pt[:2], [20, 5], atol=1e-6)
                  for j in cur_pr))
    dlg._accept()
    check("Übernehmen liefert Ergebnis", dlg.result is not None)
    w._apply_geometry_edit(dlg.result)
    check("Hauptfenster: 3 Randbedingungen", len(w.bcs) == 3, f"{len(w.bcs)}")
    fz = [f for bc in w.bcs if bc["subtype"].startswith("Kraft") for f in bc["faces"]]
    check("Hauptfenster: Kraft auf x=55", fz and all(abs(f.center().X - 55) < 1e-6 for f in fz))
    pr = [f for bc in w.bcs if bc["subtype"].startswith("Druck") for f in bc["faces"]]
    check("Hauptfenster: Druck auf neuer Bohrung", len(pr) == len(hole_f))
    check("Voxelnetz und Ergebnisse verworfen", "voxel" not in w.actors and w.computed_results is None and w.pitch is None)
    check("geändertes STEP abgelegt", os.path.exists(w.cad_path) and "_angepasst_" in w.cad_path)
    vol = w.cad_parts[0]["shape"].volume
    check("Volumen des neuen Modells", abs(vol - (100 * 60 * 10 - np.pi * 36 * 10 + 5 * 60 * 10)) < 1e-3 * vol, f"{vol:.1f}")
    w.on_voxelize()
    w.on_solve()
    check("neu vernetzt und gelöst", w.computed_results is not None)

    # Fläche mit Randbedingung löschen -> Prüfdialog
    from src import model_swap_dialog
    shown = []
    review = {}

    def review_exec(self):
        """Prüfdialog wirklich per Maus bedienen: Hover und Rechtsklick im rechten Fenster, kein Zoom."""
        shown.append(len(self.plans))
        self.resize(1400, 800)
        self.show()
        app.processEvents()
        sz = self.plotter.interactor.size()
        self.plotter.ren_win.SetSize(sz.width(), sz.height())
        self.plotter.render()
        ren = self.plotter.renderers[1]
        p0 = self._current()
        before = list(self.selection[p0.bc_index])
        # Punkt auf der Deckfläche des neuen Modells im rechten Fenster
        ren.SetWorldPoint(0.0, -20.0, 5.0, 1.0)
        ren.WorldToDisplay()
        x, y, _ = ren.GetDisplayPoint()
        iren = self.plotter.iren.interactor
        iren.SetEventInformation(int(x), int(y), 0, 0)
        iren.InvokeEvent("MouseMoveEvent")
        t0 = time.time()
        while self._hover_actor is None and time.time() - t0 < 2:
            app.processEvents()
            time.sleep(0.02)
        review["hover"] = self._hover_actor is not None
        cam0 = self.plotter.camera_position.to_list()
        iren.InvokeEvent("RightButtonPressEvent")
        iren.SetEventInformation(int(x), int(y) + 40, 0, 0)
        iren.InvokeEvent("MouseMoveEvent")
        iren.InvokeEvent("RightButtonReleaseEvent")
        app.processEvents()
        review["nozoom"] = np.allclose(np.array(cam0, dtype=float),
                                       np.array(self.plotter.camera_position.to_list(), dtype=float))
        review["changed"] = self.selection[p0.bc_index] != before
        self._finish()
        return QDialog.Accepted

    model_swap_dialog.ModelSwapDialog.exec = review_exec
    dlg2 = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
    dlg2.show()
    app.processEvents()
    hole_now = local_index(dlg2, lambda f: f.ftype == "CYLINDER")
    ok4 = run_op(dlg2, 3, hole_now)
    check("GUI: Bohrung gelöscht", ok4, dlg2.busy_label.text()[:80])
    check("Warnung: Druck verliert Fläche", "Druck" in dlg2.bc_label.text() or "MPa" in dlg2.bc_label.text(),
          dlg2.bc_label.text()[:80])
    dlg2._accept()
    w._apply_geometry_edit(dlg2.result)
    check("Prüfdialog gezeigt", shown == [1], f"{shown}")
    check("Prüfdialog: Hover hebt Fläche hervor", review.get("hover"))
    check("Prüfdialog: Rechtsklick ändert Auswahl", review.get("changed"))
    check("Prüfdialog: rechte Taste zoomt nicht", review.get("nozoom"))
    check("Lager und Kraft erhalten", sum(1 for bc in w.bcs if not bc["subtype"].startswith("Druck")) == 2)
    # Hauptfenster: Flächenwahl per Rechtsklick nach der Geometrieänderung
    w.resize(1600, 900)
    w.show()
    app.processEvents()
    sz = w.plotter.interactor.size()
    w.plotter.ren_win.SetSize(sz.width(), sz.height())
    w.plotter.view_isometric()
    w.plotter.render()
    check("nach Geometrieänderung im Setup-Tab", w.tabs.currentIndex() == 0)
    w.clear_selection()
    ren = w.plotter.renderer
    ren.SetWorldPoint(0.0, 0.0, 5.0, 1.0)
    ren.WorldToDisplay()
    x, y, _ = ren.GetDisplayPoint()
    iren = w.plotter.iren.interactor
    iren.SetEventInformation(int(x), int(y), 0, 0)
    iren.InvokeEvent("RightButtonPressEvent")
    iren.InvokeEvent("RightButtonReleaseEvent")
    t0 = time.time()
    while not w.selected_faces and time.time() - t0 < 2:      # Auswahl läuft verzögert (QTimer 50 ms)
        app.processEvents()
        time.sleep(0.02)
    check("Hauptfenster: Rechtsklick wählt Fläche nach Geometrieänderung", len(w.selected_faces) == 1,
          f"{len(w.selected_faces)}")

    # Fenster mit geteilten Flächen: Teilflächen/Merkmal per Rechtsklick, Randkanten, Fase über das Werkzeug
    from build123d import Solid as B3Solid
    from src.geometry.importer import part_from_solid
    dlg3 = GeometryEditDialog([part_from_solid("Platte", B3Solid(split_part()))], [], parent=w)
    dlg3.resize(1200, 800)
    dlg3.show()
    app.processEvents()
    sz = dlg3.plotter.interactor.size()
    dlg3.plotter.ren_win.SetSize(sz.width(), sz.height())
    dlg3.plotter.view_isometric()
    app.processEvents()
    ren3 = dlg3.plotter.renderer

    def click3(pt, tool):
        dlg3.tool_combo.setCurrentIndex(tool)
        app.processEvents()
        ren3.SetWorldPoint(*pt, 1.0)
        ren3.WorldToDisplay()
        x3, y3, _ = ren3.GetDisplayPoint()
        mouse(dlg3, "RightButtonPressEvent", x3, y3)
        mouse(dlg3, "RightButtonReleaseEvent", x3, y3)
        st3 = dlg3.state
        return sorted(str(st3["faces"][st3["offsets"][0] + i].ftype) for i in dlg3.sel_ids)

    # Fasenhälfte auf der der Kamera zugewandten Seite (x = 10 - 6,75)
    types = click3((3.25, 0.0, 4.25), 0)
    check("Fenster: Rechtsklick auf Fasenhälfte wählt beide Hälften", types == ["CONE", "CONE"], f"{types}")
    types = click3((3.25, 0.0, 4.25), 1)
    check("Fenster: Bohrung verschieben wählt ganze Bohrung", types.count("CYLINDER") == 2 and types.count("CONE") == 2
          and types.count("OTHER") + types.count("TORUS") == 2, f"{types}")
    click3((10.0 - 6.0 * np.cos(np.radians(30)), -3.0, 0.0), 5)
    check("Fenster: Rechtsklick auf Bohrungswand (Kantenwerkzeug) wählt ihre Randkanten", len(dlg3.sel_ids) == 4,
          f"{len(dlg3.sel_ids)} Kanten")
    E3 = ge.ordered_edges(dlg3.state["parts"][0]["shape"].wrapped)
    straight3 = [i for i, e in enumerate(E3) if abs(Edge(e).center().Z - 5) < 1e-6 and abs(abs(Edge(e).center().Y) - 20) < 1e-6]
    ok_ch = run_op(dlg3, 5, straight3[:1], cha_d1=1.0)
    check("Fenster: Fase hinzufügen", ok_ch and "ΔV = -30.0" in dlg3.state["label"], dlg3.busy_label.text()[:80])
    dlg3.close()

    # ------------------------------------------------------------------ 3) Fläche teilen / Flächen zuordnen
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp

    def area(f):
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(f, g)
        return float(g.Mass())

    s5 = fresh()
    F5 = ge.ordered_faces(s5)
    V5 = ge._volume(s5)
    top5 = max(range(len(F5)), key=lambda i: ge.face_anchor(F5[i])[0][2])
    A5 = area(F5[top5])
    cases = [("Ebene x = -10", {"mode": "plane", "point": [-10, 0, 0], "normal": [1, 0, 0]}, [1600.0, A5 - 1600.0]),
             ("Linie in x-Richtung", {"mode": "line", "point": [0, 0, 5], "direction": [1, 0, 0]}, [A5 / 2, A5 / 2]),
             ("Kreis R 6", {"mode": "circle", "center": [-30, 0, 5], "radius": 6}, [np.pi * 36, A5 - np.pi * 36]),
             ("Rechteck 20 × 10, 30° gedreht", {"mode": "rect", "center": [-30, 0, 5], "size": [20, 10], "angle": 30},
              [200.0, A5 - 200.0])]
    for name, prm, expect in cases:
        sh, m, ch, v = ge.run_operation_full(fresh(), "split_face", dict(prm, faces=[top5]))
        NF = ge.ordered_faces(sh)
        got = sorted(area(NF[j]) for j in m[top5])
        check(f"Fläche teilen: {name}", len(NF) == len(F5) + 1 and len(got) == 2 and abs(v - V5) < 1e-9 * V5
              and np.allclose(got, sorted(expect), rtol=1e-6) and ge.BRepCheck_Analyzer(sh).IsValid(),
              f"Flächen {[round(a, 2) for a in got]}, dV={v - V5:+.1e}")
    sh, m, ch, v = ge.run_operation_full(fresh(), "split_face", {"mode": "plane", "point": [-10, 0, 0],
                                                                  "normal": [1, 0, 0], "faces": [top5]})
    other = [i for i in range(len(F5)) if i != top5 and len(m[i]) == 1]
    check("Fläche teilen: übrige Flächen behalten ihre Fläche (Zuordnung vollständig)",
          len(other) == len(F5) - 1 and all(len(m[i]) >= 1 for i in m), f"{len(other)} von {len(F5) - 1}")
    for name, prm in (("außerhalb", {"mode": "plane", "point": [500, 0, 0], "normal": [1, 0, 0]}),
                      ("überdeckt die ganze Fläche", {"mode": "rect", "center": [0, 0, 5], "size": [500, 500]}),
                      ("Kreis auf gekrümmter Fläche", {"mode": "circle", "center": [15, 0, 0], "radius": 1,
                                                       "faces": hole[:1]})):
        try:
            ge.run_operation_full(fresh(), "split_face", dict({"faces": [top5]}, **prm))
            check(f"Fläche teilen: {name} -> Fehlermeldung", False)
        except ge.GeometryEditError as e:
            check(f"Fläche teilen: {name} -> Fehlermeldung", True, str(e)[:60])

    # Über die GUI: Balken 100 × 20 × 20 (x = -50 fest, x = +50 Druck 2 MPa), beide Stirnflächen an y = 0 teilen,
    # Lager auf die Hälfte y < 0, Last auf die Hälfte y > 0 beschränken, danach Kreis auf der Deckfläche teilen.
    # Handrechnung: Druck 2 MPa auf 200 mm² -> 400 N (nicht 800 N); Lagerreaktion Fx = 400 N;
    # Last- und Lagerschwerpunkt liegen 10 mm auseinander (y = +5 / -5) -> Moment um den Lagerschwerpunkt = 400 N · 10 mm.
    bar_path = os.path.join(work, "balken.step")
    export_step(Box(100, 20, 20), bar_path)
    w2 = M.MainWindow()
    w2.on_import_cad(bar_path)
    bf = w2.cad_parts[0]["shape"].faces()
    w2._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)",
                              override_faces=[entry(min(bf, key=lambda f: f.center().X))])
    w2._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa",
                              override_faces=[entry(max(bf, key=lambda f: f.center().X))])
    dlg4 = GeometryEditDialog(w2.cad_parts, w2.bcs, parent=w2)
    dlg4.resize(1200, 800)
    dlg4.show()
    app.processEvents()
    sz = dlg4.plotter.interactor.size()
    dlg4.plotter.ren_win.SetSize(sz.width(), sz.height())
    ren4 = dlg4.plotter.renderer

    def click4(pt, view, ctrl=False):
        dlg4.plotter.view_vector(view)
        app.processEvents()
        ren4.SetWorldPoint(*pt, 1.0)
        ren4.WorldToDisplay()
        x4, y4, _ = ren4.GetDisplayPoint()
        mouse(dlg4, "RightButtonPressEvent", x4, y4, ctrl=ctrl)
        mouse(dlg4, "RightButtonReleaseEvent", x4, y4, ctrl=ctrl)

    def sel_areas():
        st4 = dlg4.state
        return sorted(round(st4["faces"][st4["offsets"][0] + i].area, 6) for i in dlg4.sel_ids)

    dlg4.tool_combo.setCurrentIndex(7)
    dlg4.split_mode.setCurrentIndex(0)
    dlg4.sp_dir[0].setValue(0.0); dlg4.sp_dir[1].setValue(1.0); dlg4.sp_dir[2].setValue(0.0)
    n0 = len(dlg4.state["faces"])
    click4((50.0, 5.0, 0.0), (1.0, 0.4, 0.3))
    check("Fläche teilen (GUI): Rechtsklick wählt die Stirnfläche, Punkt mit Schwerpunkt vorbelegt",
          sel_areas() == [400.0] and np.allclose([b.value() for b in dlg4.sp_pt], [50, 0, 0], atol=1e-6),
          f"{sel_areas()}, {[b.value() for b in dlg4.sp_pt]}")
    check("Fläche teilen (GUI): Ebene an y = 0 (+x)", run_op(dlg4, 7, None), dlg4.busy_label.text()[:90])
    click4((-50.0, 5.0, 0.0), (-1.0, 0.4, 0.3))
    check("Fläche teilen (GUI): zweite Stirnfläche gewählt", sel_areas() == [400.0], f"{sel_areas()}")
    check("Fläche teilen (GUI): Ebene an y = 0 (-x)", run_op(dlg4, 7, None), dlg4.busy_label.text()[:90])
    check("Fläche teilen (GUI): zwei Flächen mehr, Volumen unverändert",
          len(dlg4.state["faces"]) == n0 + 2 and "ΔV = +0.0" in dlg4.state["label"].replace("-0.0", "+0.0"),
          f"{n0} -> {len(dlg4.state['faces'])}, {dlg4.state['label']}")
    # Zuordnen: Last (Randbedingung 2) nur auf die Hälfte y > 0, Lager (Randbedingung 1) nur auf die Hälfte y < 0
    dlg4.tool_combo.setCurrentIndex(8)
    dlg4.assign_act.setCurrentIndex(2)
    dlg4.assign_bc.setCurrentIndex(1)
    click4((50.0, 5.0, 0.0), (1.0, 0.4, 0.3))
    check("Zuordnen (GUI): Rechtsklick wählt nur die Hälfte", sel_areas() == [200.0], f"{sel_areas()}")
    check("Zuordnen (GUI): Last beschränkt", run_op(dlg4, 8, None), dlg4.busy_label.text()[:90])
    dlg4.assign_bc.setCurrentIndex(0)
    click4((-50.0, -5.0, 0.0), (-1.0, 0.4, 0.3))
    check("Zuordnen (GUI): Lager beschränkt", run_op(dlg4, 8, None), dlg4.busy_label.text()[:90])
    st4 = dlg4.state
    cur_sup, lost_sup = dlg4._bc_current(0)
    cur_frc, lost_frc = dlg4._bc_current(1)
    check("Randbedingungen auf den Hälften", not lost_sup and not lost_frc and len(cur_sup) == 1 and len(cur_frc) == 1
          and abs(st4["faces"][cur_sup[0]].area - 200) < 1e-6 and abs(st4["faces"][cur_frc[0]].area - 200) < 1e-6
          and abs(st4["faces"][cur_sup[0]].centroid[1] + 5) < 1e-6 and abs(st4["faces"][cur_frc[0]].centroid[1] - 5) < 1e-6,
          f"Lager y={st4['faces'][cur_sup[0]].centroid[1]:.2f}, Last y={st4['faces'][cur_frc[0]].centroid[1]:.2f}")
    # Kreis auf der Deckfläche teilen; die beschränkten Randbedingungen bleiben (Zuordnung läuft durch die Operation)
    dlg4.tool_combo.setCurrentIndex(7)
    dlg4.split_mode.setCurrentIndex(3)
    dlg4.sp_r.setValue(4.0)
    click4((0.0, 0.0, 10.0), (0.3, 0.4, 1.0))
    check("Kreis (GUI): Deckfläche gewählt", sel_areas() == [2000.0], f"{sel_areas()}")
    check("Kreis (GUI): Fläche geteilt", run_op(dlg4, 7, None), dlg4.busy_label.text()[:90])
    st4 = dlg4.state
    circ = [f for f in st4["faces"] if abs(f.area - np.pi * 16) < 1e-6]
    cur_sup, lost_sup = dlg4._bc_current(0)
    cur_frc, lost_frc = dlg4._bc_current(1)
    check("Kreis (GUI): Kreisfläche πr² entstanden, Randbedingungen unverändert",
          len(circ) == 1 and not lost_sup and not lost_frc and len(cur_sup) == 1 and len(cur_frc) == 1,
          f"{len(circ)} Kreisflächen")
    dlg4._undo()
    check("Rückgängig nach Teilung", len(dlg4.states) == 5 and dlg4.op_list.count() == 4)
    dlg4._accept()
    check("Übernehmen liefert Ergebnis (geteilt)", dlg4.result is not None)
    w2._apply_geometry_edit(dlg4.result)
    sup_b = [b for b in w2.bcs if b["type"] == "support"][0]
    frc_b = [b for b in w2.bcs if b["type"] != "support"][0]
    check("Hauptfenster: Last und Lager je auf einer Hälfte (Fläche 200 mm²)",
          len(sup_b["faces"]) == 1 and len(frc_b["faces"]) == 1 and abs(sup_b["faces"][0].area - 200) < 1e-6
          and abs(frc_b["faces"][0].area - 200) < 1e-6,
          f"{[f.area for f in sup_b['faces']]}, {[f.area for f in frc_b['faces']]}")
    w2.res_spinbox.setValue(40)
    w2.on_voxelize()
    w2.on_solve()
    r2 = w2.computed_results
    recs = (r2 or {}).get("support_reactions") or []
    check("Geteilte Flächen gelöst, eine Lagerreaktion", r2 is not None and len(recs) == 1, f"{len(recs)}")
    if recs:
        Fr, Mr, ctr = np.asarray(recs[0]["force"]), np.asarray(recs[0]["moment"]), np.asarray(recs[0]["center"])
        check("Handrechnung: Lagerreaktion |Fx| = 400 N = 2 MPa · 200 mm² (halbe Fläche; ganze Fläche wären 800 N)",
              abs(abs(Fr[0]) - 400.0) <= 0.004 * 400.0 + 1.0 and abs(Fr[1]) < 2.0 and abs(Fr[2]) < 2.0,
              f"F = {Fr.round(2)} N")
        check("Handrechnung: Lagerschwerpunkt y = -5 mm (halbe Fläche)", abs(ctr[1] + 5.0) < 0.05, f"{ctr.round(3)}")
        # Moment der Last (y = +5, x = +50) um den Lagerschwerpunkt (y = -5, x = -50): Mz = 400 N · 10 mm
        check("Handrechnung: Moment |Mz| = 400 N · 10 mm (Last und Lager je auf ihrer Hälfte)",
              abs(abs(Mr[2]) - 4000.0) <= 0.01 * 4000.0 + 20.0, f"M = {Mr.round(0)} Nmm")
    w2.close()
    w.close()
    pw3()
    v1b()
    v2c()
    return ok


def pw3():
    """
    Paket PW3 (ohne GPU, ohne Lösung): Vorschau, Fläche drehen, Ziehen am Pfeil-Werkzeug, Radienverlauf –
    Kern (Handrechnung der Volumenänderung) und Ablauf über das echte Fenster (Mausereignisse über den Interaktor).
    Einzeln: venv\\Scripts\\python.exe tests\\test_geometry_edit.py --pw3
    """
    import math
    from build123d import Box, Cylinder, Pos, Edge, Solid
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.BRep import BRep_Tool
    from src.geometry import geometry_edit as ge

    def plate(hole=True):
        b = Box(100, 40, 10)
        if hole:
            b = b - Pos(20, 0, 0) * Cylinder(5, 10)
        return b.solids()[0].wrapped

    # ------------------------------------------------------------------ Fläche drehen (Kern)
    s0 = plate()
    F = ge.ordered_faces(s0)
    V0 = ge._volume(s0)
    top = max(range(len(F)), key=lambda i: ge.face_anchor(F[i])[0][2])
    holef = [i for i, f in enumerate(F) if ge.cylinder_info(f)]
    axes = ge.straight_boundary_edges(s0, [top])
    check("Drehachsen der Deckfläche: vier gerade Randkanten", len(axes) == 4, f"{[(k, round(L, 1)) for k, _, _, L in axes]}")
    ax = {"rechts": next((p, d) for k, p, d, L in axes if abs(p[0] - 50) < 1e-6 and abs(d[1]) > 0.5),
          "links": next((p, d) for k, p, d, L in axes if abs(p[0] + 50) < 1e-6 and abs(d[1]) > 0.5)}
    for name in ax:
        p, d = ax[name]
        d = d if d[1] > 0 else -d                                   # Richtung +Y: Rechtsschraubensinn eindeutig
        for th in (5.0, -5.0, 15.0 if name == "rechts" else -10.0):
            sh, m, ch, v = ge.run_operation_full(plate(), "tilt_face", {"faces": [top], "axis_point": p, "axis_dir": d,
                                                                         "angle": th})
            t = math.tan(math.radians(th))
            # Höhe über der alten Deckfläche: (xA - x)·tan(th), xA = Lage der Achse; ohne Loch ∫ = 40 · 100²/2,
            # das Loch (Mittelpunkt x = 20, Fläche 25π) nimmt davon seinen Anteil weg (Handrechnung)
            xa = 50.0 if name == "rechts" else -50.0
            sign = 1.0 if name == "rechts" else -1.0
            exp = sign * t * (40 * 5000.0 - 25 * math.pi * sign * (xa - 20.0))
            NF = ge.ordered_faces(sh)
            n_new = ge.face_anchor(NF[m[top][0]])[1] if m[top] else None
            n_exp = np.array([math.sin(math.radians(th)), 0.0, math.cos(math.radians(th))])
            check(f"Fläche drehen: Achse {name}, {th:+g}°: ΔV = Keil (Handrechnung)",
                  abs((v - V0) - exp) < 2e-3 * abs(exp), f"dV={v - V0:.1f}, erwartet {exp:.1f}")
            check(f"Fläche drehen: Achse {name}, {th:+g}°: Normale gedreht, alle Flächen zugeordnet, gleiche Flächenzahl",
                  n_new is not None and np.allclose(n_new, n_exp, atol=1e-6) and all(len(x) >= 1 for x in m.values())
                  and len(NF) == len(F) and m[top][0] in ch and ge.BRepCheck_Analyzer(sh).IsValid())
    for name, kw in (("Achse durch die Fläche", dict(axis_point=[0, 0, 5], axis_dir=[0, 1, 0], angle=5)),
                     ("Achse nicht in der Fläche", dict(axis_point=[50, 0, 5], axis_dir=[0, 0, 1], angle=5)),
                     ("Winkel 0", dict(axis_point=[50, 0, 5], axis_dir=[0, 1, 0], angle=0)),
                     ("Abtrag tiefer als die Dicke", dict(axis_point=[50, 0, 5], axis_dir=[0, 1, 0], angle=-20))):
        try:
            ge.run_operation(plate(), "tilt_face", dict(kw, faces=[top]))
            check(f"Fläche drehen: {name} -> Fehlermeldung", False)
        except ge.GeometryEditError as e:
            check(f"Fläche drehen: {name} -> Fehlermeldung", True, str(e)[:60])
    try:
        ge.run_operation(plate(), "tilt_face", {"faces": holef[:1], "axis_point": [50, 0, 5], "axis_dir": [0, 1, 0],
                                                "angle": 5})
        check("Fläche drehen: Zylinderfläche -> Fehlermeldung", False)
    except ge.GeometryEditError as e:
        check("Fläche drehen: Zylinderfläche -> Fehlermeldung", True, str(e)[:60])

    # ------------------------------------------------------------------ variable Radien (Kern)
    sb = Box(100, 40, 10).solids()[0].wrapped
    VB = ge._volume(sb)
    E = ge.ordered_edges(sb)
    idx = [i for i, e in enumerate(E) if abs(Edge(e).center().X - 50) < 1e-6 and abs(Edge(e).center().Z - 5) < 1e-6][0]
    st, en, closed = ge.fillet_ends(sb, [idx])[0]
    yS, yE = st[1], en[1]

    def verts(shape):
        mp = ge._shape_map(shape, TopAbs_VERTEX)
        out = []
        for i in range(1, mp.Extent() + 1):
            q = BRep_Tool.Pnt_s(ge.TopoDS.Vertex(mp.FindKey(i)))
            out.append((q.X(), q.Y(), q.Z()))
        return out

    def has(vs, q):
        return any(np.allclose(v_, q, atol=1e-6) for v_ in vs)
    check("Radienverlauf: Anfang/Ende der Kette bekannt", not closed and abs(abs(yS) - 20) < 1e-9 and abs(yS + yE) < 1e-9,
          f"Anfang y={yS}, Ende y={yE}")
    sh, m, ch, v = ge.run_operation_full(sb, "add_fillet", {"edges": [idx], "value": 1.0, "value2": 4.0})
    vs = verts(sh)
    check("Radienverlauf R1 = 1 am Anfang, R2 = 4 am Ende (Eckpunkte der Rundung)",
          has(vs, (50, yS, 4.0)) and has(vs, (49, yS, 5.0)) and has(vs, (50, yE, 1.0)) and has(vs, (46, yE, 5.0)))
    mean_r2 = (1 + 4 + 16) / 3.0                                    # mittleres R² bei linearem Verlauf 1 → 4
    exp = (1 - math.pi / 4) * mean_r2 * 40
    check("Radienverlauf: ΔV ≈ (1 − π/4) · mittleres R² · L (±5 %)", abs((v - VB) + exp) < 0.05 * exp,
          f"dV={v - VB:.2f}, erwartet {-exp:.2f}")
    sh, m, ch, v = ge.run_operation_full(sb, "add_fillet", {"edges": [idx], "value": 1.0, "value2": 4.0, "swap": True})
    vs = verts(sh)
    check("Radienverlauf: Enden tauschen -> R = 4 am Anfang, R = 1 am Ende",
          has(vs, (50, yS, 1.0)) and has(vs, (46, yS, 5.0)) and has(vs, (50, yE, 4.0)))
    sh, m, ch, v = ge.run_operation_full(sb, "add_fillet", {"edges": [idx], "value": 2.0, "value2": 2.0})
    check("Radienverlauf: R1 = R2 -> konstanter Radius (1 − π/4)·R²·L", abs((v - VB) + (1 - math.pi / 4) * 4 * 40) < 1e-3 * 100,
          f"dV={v - VB:.3f}")
    rim = ge.face_boundary_edges(s0, holef[0])
    try:
        ge.run_operation(plate(), "add_fillet", {"edges": rim, "value": 1.0, "value2": 2.0})
        check("Radienverlauf: geschlossene Kette -> Fehlermeldung", False)
    except ge.GeometryEditError as e:
        check("Radienverlauf: geschlossene Kette -> Fehlermeldung", True, str(e)[:60])

    # ------------------------------------------------------------------ über das echte Fenster
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from src.geometry.importer import part_from_solid
    from src.geometry_edit_dialog import GeometryEditDialog
    pt = Solid(plate())
    parts = [part_from_solid("platte", pt)]
    fcs = pt.faces()
    bcs = [{"type": "support", "display": "Lager", "face_entries": [{"face": min(fcs, key=lambda f: f.center().X), "part_idx": 0}]},
           {"type": "force", "display": "Last", "face_entries": [{"face": max(fcs, key=lambda f: f.center().X), "part_idx": 0}]},
           {"type": "force", "display": "Druck Bohrung",
            "face_entries": [{"face": f, "part_idx": 0} for f in fcs if "CYLINDER" in str(f.geom_type).upper()]}]
    dlg = GeometryEditDialog(parts, bcs)
    dlg.resize(1200, 800)
    dlg.show()
    app.processEvents()
    sz = dlg.plotter.interactor.size()
    dlg.plotter.ren_win.SetSize(sz.width(), sz.height())
    ren = dlg.plotter.renderer

    def wait():
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 120:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()

    def mouse(event, x, y, ctrl=False):
        iren = dlg.plotter.iren.interactor
        iren.SetEventInformation(int(x), int(y), int(ctrl), 0)
        iren.InvokeEvent(event)
        app.processEvents()

    def top_face():
        st = dlg.state
        return max(range(len(st["faces"])), key=lambda i: st["faces"][i].centroid[2])

    # Vorschau
    dlg.tool_combo.setCurrentIndex(0)
    dlg.sel_part, dlg.sel_ids = 0, [top_face()]
    dlg.thick_val.setValue(3.0)
    dlg._show_selection()
    n0 = len(dlg.states)
    dlg._run(preview=True)
    wait()
    pv_ = dlg._preview
    check("Vorschau: Ergebnis steht bereit, Änderungsliste unverändert, Ergebnisform transparent über abgeblendetem Modell",
          pv_ is not None and len(dlg.states) == n0 and len(dlg._prev_actors) == 2
          and abs(dlg._base_actor.GetProperty().GetOpacity() - 0.25) < 1e-9
          and all(a.GetProperty().GetOpacity() < 1.0 for a in dlg._prev_actors), dlg.busy_label.text()[:80])
    dv_prev = pv_["state"]["volume"] - V0 if pv_ else 0.0
    A_top = 100 * 40 - 25 * math.pi
    check("Vorschau: ΔV = 3 mm · Deckfläche (Handrechnung)", abs(dv_prev - 3 * A_top) < 1e-3 * V0, f"dV={dv_prev:.1f}")
    dlg._run()
    check("Ausführen übernimmt die Vorschau sofort (keine neue Rechnung)",
          dlg._pending is None and len(dlg.states) == n0 + 1 and abs(dlg.state["volume"] - V0 - dv_prev) < 1e-9
          and abs(dlg._base_actor.GetProperty().GetOpacity() - 1.0) < 1e-9 and dlg._preview is None)
    dlg._undo()
    dlg.sel_part, dlg.sel_ids = 0, [top_face()]
    dlg._show_selection()
    dlg._run(preview=True)
    wait()
    dlg.thick_val.setValue(2.0)
    check("Vorschau: Wertänderung verwirft sie", dlg._preview is None and not dlg._prev_actors
          and abs(dlg._base_actor.GetProperty().GetOpacity() - 1.0) < 1e-9)
    dlg._run(preview=True)
    wait()
    dlg.thick_val.setValue(3.0)
    dlg._run()
    wait()
    check("Ausführen nach geänderten Werten rechnet neu (nicht die alte Vorschau)",
          len(dlg.states) == 2 and abs(dlg.state["volume"] - V0 - 3 * A_top) < 1e-3 * V0)
    dlg._undo()
    dlg.sel_part, dlg.sel_ids = 0, [top_face()]
    dlg._run(preview=True)
    wait()
    dlg._undo()                                                       # nichts zum Zurücknehmen, Vorschau bleibt
    dlg._clear_selection()
    check("Vorschau: Auswahl leeren verwirft sie", dlg._preview is None and not dlg._prev_actors)

    # Fläche drehen über das Fenster
    dlg.tool_combo.setCurrentIndex(9)
    dlg.sel_part, dlg.sel_ids = 0, [top_face()]
    dlg._fill_tilt_axes()
    dlg._show_selection()
    check("Fläche drehen (GUI): vier Drehachsen zur Wahl + „frei“", dlg.tilt_axis.count() == 5, dlg.tilt_axis.count())
    for i, a in enumerate(dlg._tilt_axes):
        if abs(a[0][0] - 50) < 1e-6 and abs(a[1][1]) > 0.5:
            dlg.tilt_axis.setCurrentIndex(i)
    check("Fläche drehen (GUI): Achswahl füllt Punkt und Richtung (Modellsystem)",
          np.allclose([abs(b.value()) for b in dlg.tilt_dir], [0, 1, 0]) and abs(dlg.tilt_pt[0].value() - 50) < 1e-6)
    d_y = dlg.tilt_dir[1].value()                                      # Richtung +Y oder −Y je nach Kantenrichtung
    dlg.tilt_ang.setValue(5.0 * d_y)                                   # Rechtsschraubensinn um +Y: +5°
    n_before = len(dlg.states)
    dlg._run(preview=True)
    wait()
    check("Fläche drehen (GUI): Vorschau", dlg._preview is not None and len(dlg.states) == n_before, dlg.busy_label.text()[:90])
    dlg._run()
    exp = math.tan(math.radians(5.0)) * (40 * 5000.0 - 25 * math.pi * 30.0)
    cur = [dlg._bc_current(b) for b in range(3)]
    check("Fläche drehen (GUI): ΔV = Keil, Randbedingungen laufen mit (keine Fläche verloren)",
          len(dlg.states) == n_before + 1 and abs(dlg.state["volume"] - V0 - exp) < 2e-3 * exp
          and all(c[0] and not c[1] for c in cur), f"dV={dlg.state['volume'] - V0:.1f}, erwartet {exp:.1f}, BC {cur}")
    dlg._undo()

    # Radienverlauf über das Fenster
    dlg.tool_combo.setCurrentIndex(4)
    dlg.fil_var.setChecked(True)
    Es = ge.ordered_edges(dlg.state["parts"][0]["shape"].wrapped)
    idg = [i for i, e in enumerate(Es) if abs(Edge(e).center().X - 50) < 1e-6 and abs(Edge(e).center().Z - 5) < 1e-6][0]
    dlg.sel_part, dlg.sel_ids = 0, [idg]
    dlg.fil_val.setValue(1.0)
    dlg.fil_val2.setValue(4.0)
    dlg._show_selection()
    check("Radienverlauf (GUI): Anfang und Ende markiert", dlg._fil_ends is not None and len(dlg._fil_ends) == 1
          and abs(abs(dlg._fil_ends[0][0][1]) - 20) < 1e-9, f"{dlg._fil_ends}")
    n_before = len(dlg.states)
    dlg._run()
    wait()
    exp = (1 - math.pi / 4) * mean_r2 * 40
    check("Radienverlauf (GUI): ΔV ≈ (1 − π/4) · mittleres R² · L (±5 %)",
          len(dlg.states) == n_before + 1 and abs((dlg.state["volume"] - V0) + exp) < 0.05 * exp,
          f"dV={dlg.state['volume'] - V0:.2f}, erwartet {-exp:.2f}")
    dlg._undo()
    dlg.fil_var.setChecked(False)

    # Ziehen am Pfeil-Werkzeug (Bohrung verschieben)
    dlg.tool_combo.setCurrentIndex(1)
    dlg.plotter.view_isometric()
    app.processEvents()
    hole = [f.index for f in dlg.state["faces"] if f.ftype == "CYLINDER"]
    dlg.sel_part, dlg.sel_ids = 0, hole
    dlg._show_selection()
    gz = dlg.gizmo
    check("Bohrung verschieben (GUI): Pfeil-Werkzeug erscheint an der gewählten Bohrung",
          gz is not None and np.allclose(gz.o, [20, 0, 0], atol=1e-6) and len(gz.handles) == 4, f"{None if gz is None else gz.o}")
    cam0 = dlg.plotter.camera_position
    tip = gz.o + gz.R[:, 0] * gz.size * 0.6
    ren.SetWorldPoint(*tip, 1.0)
    ren.WorldToDisplay()
    x, y, _ = ren.GetDisplayPoint()
    mouse("MouseMoveEvent", x, y)
    mouse("LeftButtonPressEvent", x, y)
    grabbed = gz.dragging
    ren.SetWorldPoint(*(tip + gz.R[:, 0] * 20.0), 1.0)
    ren.WorldToDisplay()
    x2, y2, _ = ren.GetDisplayPoint()
    mouse("MouseMoveEvent", 0.5 * (x + x2), 0.5 * (y + y2))
    mouse("MouseMoveEvent", x2, y2)
    mouse("LeftButtonReleaseEvent", x2, y2)
    dx = dlg.mv_x.value()
    check("Bohrung verschieben (GUI): Ziehen am X-Pfeil schreibt ΔX (≈ 20 mm), ΔY = ΔZ = 0, Kamera bleibt",
          grabbed and not gz.dragging and 15.0 < dx < 25.0 and dlg.mv_y.value() == 0.0 and dlg.mv_z.value() == 0.0
          and dlg.plotter.camera_position == cam0, f"ΔX = {dx:.2f}")
    check("Bohrung verschieben (GUI): Geist der Auswahl wandert mit",
          dlg._ghost is not None and np.allclose(dlg._ghost.GetPosition(), [dx, 0, 0], atol=1e-6))
    dlg.mv_x.setValue(18.0)                                           # Eingabe von Hand führt den Pfeil nach
    check("Bohrung verschieben (GUI): Wert von Hand verschiebt Pfeile und Geist",
          np.allclose(dlg.gizmo.o, [38, 0, 0], atol=1e-6) and np.allclose(dlg._ghost.GetPosition(), [18, 0, 0], atol=1e-6))
    n_before = len(dlg.states)
    dlg._run(preview=True)
    wait()
    check("Bohrung verschieben (GUI): Vorschau", dlg._preview is not None and len(dlg.states) == n_before)
    dlg._run()
    ax2 = [ge.cylinder_info(f.face.wrapped) for f in dlg.state["faces"] if f.ftype == "CYLINDER"]
    check("Bohrung verschieben (GUI): Bohrung liegt um das gezogene ΔX = 18 mm verschoben (x = 38)",
          len(dlg.states) == n_before + 1 and ax2 and np.allclose(ax2[0][1][:2], [38, 0], atol=1e-6)
          and abs(dlg.state["volume"] - V0) < 1e-6 * V0, f"{[None if c is None else c[1] for c in ax2]}")
    dlg.sel_part, dlg.sel_ids = None, []
    dlg._show_selection()
    check("Bohrung verschieben (GUI): ohne Auswahl keine Pfeile", dlg.gizmo is None)
    dlg.sel_part, dlg.sel_ids = 0, [f.index for f in dlg.state["faces"] if f.ftype == "CYLINDER"]
    dlg._show_selection()
    cam1 = dlg.plotter.camera_position
    mouse("LeftButtonPressEvent", 5, 5)
    mouse("MouseMoveEvent", 40, 30)
    mouse("LeftButtonReleaseEvent", 40, 30)
    check("Klick neben die Pfeile dreht weiter die Ansicht", dlg.plotter.camera_position != cam1)
    dlg.close()


def v1b():
    """
    Paket V1b (ohne GPU, v4.2.21): Quader mit Bohrung über den echten Mausweg – nur die Bohrungsfläche wird gewählt
    (keine Ebene, auch nicht beim erneuten Klick), Verschieben lässt einen Körper mit einer Bohrung; Verschiebung einer
    Durchgangsbohrung entlang ihrer Achse; Hervorhebungen liegen minimal vor der Bauteilfläche (Z-Fighting).
    Einzeln: python tests/test_geometry_edit.py --v1b
    """
    from build123d import Box, Cylinder, Pos, Rot, Solid
    from src.geometry import geometry_edit as ge
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from src.geometry.importer import part_from_solid
    from src.geometry_edit_dialog import GeometryEditDialog

    # ------------------------------------------------------------------ Durchgangsbohrung entlang ihrer Achse verschieben
    bx = (Box(60, 40, 20) - Rot(0, 90, 0) * Cylinder(5, 80)).solids()[0].wrapped
    Fb = ge.ordered_faces(bx)
    hb = [i for i, f in enumerate(Fb) if ge.cylinder_info(f)]
    V_b = ge._volume(bx)
    sh, m, _ = ge.run_operation(bx, "move_hole", {"faces": hb, "vector": [8, 0, 0]})
    check("Durchgangsbohrung entlang der Achse verschoben: Volumen bleibt (Bohrung bleibt durchgehend)",
          abs(ge._volume(sh) - V_b) < 1e-9 * V_b, f"{ge._volume(sh):.3f} / {V_b:.3f}")

    # ------------------------------------------------------------------ Quader mit Bohrung über den echten Mausweg
    part = part_from_solid("Quader", (Box(60, 40, 20) - Pos(10, 0, 0) * Cylinder(5, 20)).solids()[0])
    dlg = GeometryEditDialog([part], [])
    dlg.resize(1200, 800)
    dlg.show()
    app.processEvents()
    sz = dlg.plotter.interactor.size()
    dlg.plotter.ren_win.SetSize(sz.width(), sz.height())
    dlg.plotter.view_isometric()
    app.processEvents()
    ren = dlg.plotter.renderer
    V0 = ge._volume(part["shape"].wrapped)

    def mouse(event, x, y, alt=False):
        iren = dlg.plotter.iren.interactor
        iren.SetEventInformation(int(x), int(y), 0, 0)
        if alt and hasattr(iren, "SetAltKey"):
            iren.SetAltKey(1)
        iren.InvokeEvent(event)
        if alt and hasattr(iren, "SetAltKey"):
            iren.SetAltKey(0)
        app.processEvents()

    def klick(pt, alt=False):
        ren.SetWorldPoint(*pt, 1.0)
        ren.WorldToDisplay()
        x, y, _ = ren.GetDisplayPoint()
        mouse("RightButtonPressEvent", x, y, alt)
        mouse("RightButtonReleaseEvent", x, y, alt)

    def typen():
        st = dlg.state
        return sorted(str(st["faces"][st["offsets"][0] + i].ftype) for i in dlg.sel_ids)

    dlg.tool_combo.setCurrentIndex(1)                      # Bohrung verschieben
    app.processEvents()
    wand = (10 + 5 * np.cos(np.radians(150)), 5 * np.sin(np.radians(150)), 0.0)        # Bohrungswand, Sicht durch die Öffnung
    klick(wand)
    check("Maus: Bohrungswand wählt nur die Bohrung (Zylinder)", typen() == ["CYLINDER"], typen())
    for k in range(3):                                      # erneuter Klick an derselben Stelle: nie eine Ebene dahinter
        klick(wand)
    check("Maus: wiederholter Klick wählt weiter nur die Bohrung (keine Ebene)", set(typen()) == {"CYLINDER"}, typen())
    sel0 = list(dlg.sel_ids)
    klick((-20, 0, 10))                                     # Oberseite: keine Bohrung getroffen
    check("Maus: Klick auf die Oberseite wählt keine Fläche (Auswahl bleibt, Hinweis)", dlg.sel_ids == sel0
          and "Keine Bohrungswand" in dlg.busy_label.text(), dlg.busy_label.text()[:60])
    klick((-20, 0, 10), alt=True)
    check("Maus: Alt + Rechtsklick wählt beliebige Flächen (Ebene)", typen() == ["PLANE"], typen())
    klick(wand)
    dlg.mv_x.setValue(-15.0)
    dlg.mv_y.setValue(5.0)
    dlg.mv_z.setValue(0.0)
    n_before = len(dlg.states)
    dlg._run()
    t0 = time.time()
    while dlg._pending is not None and time.time() - t0 < 120:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    sh = dlg.state["parts"][0]["shape"].wrapped
    cyl = [ge.cylinder_info(f) for f in ge.ordered_faces(sh) if ge.cylinder_info(f)]
    check("Bohrung verschoben: ein Körper, eine Bohrung an der Zielstelle, Volumen gleich",
          len(dlg.states) == n_before + 1 and len(ge._solids(sh)) == 1 and cyl
          and np.allclose(cyl[0][1][:2], [-5, 5], atol=1e-6) and abs(dlg.state["volume"] - V0) < 1e-6 * V0,
          f"{len(dlg.states) - n_before} Schritt(e), {len(ge._solids(sh))} Körper, Achse {None if not cyl else cyl[0][1]}")

    # ------------------------------------------------------------------ Hervorhebung minimal vor der Fläche
    dlg.tool_combo.setCurrentIndex(0)
    top = max(range(len(dlg.state["faces"])), key=lambda i: dlg.state["faces"][i].centroid[2])
    base = dlg.face_mesh.extract_cells(np.flatnonzero(np.asarray(dlg.face_mesh.cell_data["face_id"]) == dlg.state["faces"][top].index))
    base = base.extract_surface(algorithm="dataset_surface")
    lift = dlg._lift(base, 3)
    dz = np.asarray(lift.points)[:, 2] - np.asarray(base.points)[:, 2]
    diag = float(np.linalg.norm(np.asarray(dlg.face_mesh.bounds).reshape(3, 2).ptp(axis=1) if False else np.ptp(np.asarray(dlg.face_mesh.bounds).reshape(3, 2), axis=1)))
    check("Hervorhebung: Deckfläche liegt minimal über der Bauteilfläche (Z-Fighting)",
          bool(np.all(dz > 0.0)) and float(dz.max()) < 5e-3 * diag, f"Versatz {dz.min():.4f} … {dz.max():.4f} mm bei Diagonale {diag:.1f}")
    dlg.close()


def v2c():
    """
    Paket V2c (ohne GPU, v4.2.22): Fläche teilen mit Skizze. Kern: Maße relativ zu einer Bezugskante (Rechteck, Kreis,
    Linie, auch vom anderen Kantenende) liefern Teilflächen mit Sollfläche und Sollort. Fenster über den echten Mausweg:
    Rechteck an einer Kante bemaßt (Vorschau, dann Ausführen), Skizzenpunkte per Linksklick mit Einrasten auf Ecke,
    Kreismittelpunkt und Kantenmitte (Rechteck, Kreis, Linie), Ziehen setzt keinen Punkt, gekrümmte Fläche hat keine Skizze.
    Einzeln: python tests/test_geometry_edit.py --v2c
    """
    from build123d import Box, Cylinder, Pos
    from src.geometry import geometry_edit as ge
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from src.geometry.importer import part_from_solid
    from src.geometry_edit_dialog import GeometryEditDialog

    def props(f):
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(f, g)
        c = g.CentreOfMass()
        return float(g.Mass()), np.array([c.X(), c.Y(), c.Z()])

    # ------------------------------------------------------------------ Kern: Maße relativ zur Bezugskante
    def box():
        return Box(100, 40, 10).solids()[0].wrapped

    s0 = box()
    F0 = ge.ordered_faces(s0)
    V0 = ge._volume(s0)
    top0 = max(range(len(F0)), key=lambda i: ge.face_anchor(F0[i])[0][2])
    A0, C0 = props(F0[top0])
    k, p0, d, ln = sorted(ge.straight_boundary_edges(s0, [top0]), key=lambda e: -e[3])[0]
    pt0, n0 = ge.face_anchor(F0[top0])
    fr = ge.sketch_frame(p0, d, n0, pt0)
    check("Skizze: Koordinatensystem orthonormal, b zählt von der Bezugskante in die Fläche hinein",
          abs(np.dot(fr["u"], fr["v"])) < 1e-12 and abs(np.dot(fr["u"], fr["n"])) < 1e-12
          and np.dot(fr["v"], C0 - p0) > 0 and np.allclose(fr["u"], d), f"u={fr['u']}, v={fr['v']}")
    fr_flip = ge.sketch_frame(p0 + ln * d, -d, n0, pt0)

    def along_perp(c, o, u):
        """Lage eines Punkts zur Bezugskante (Anfang o, Richtung u): (entlang, Abstand)."""
        q = c - o
        return float(np.dot(q, u)), float(np.linalg.norm(np.cross(q, u)))

    cases = [("Rechteck an der Kante a=10, b=0, 20 × 10", fr, "rect", dict(a=10, b=0, w=20, h=10), 200.0, (20.0, 5.0)),
             ("Rechteck a=30, b=12, 40 × 8", fr, "rect", dict(a=30, b=12, w=40, h=8), 320.0, (50.0, 16.0)),
             ("Rechteck vom anderen Kantenende", fr_flip, "rect", dict(a=10, b=0, w=20, h=10), 200.0, (20.0, 5.0)),
             ("Kreis a=50, b=20, R 6", fr, "circle", dict(a=50, b=20, r=6), np.pi * 36, (50.0, 20.0))]
    for name, f_, mode, kw, a_exp, (al, pe) in cases:
        prm = dict(ge.sketch_split_params(f_, mode, **kw), faces=[top0])
        sh, m, ch, v = ge.run_operation_full(box(), "split_face", prm)
        NF = ge.ordered_faces(sh)
        got = sorted((props(NF[j]) for j in m[top0]), key=lambda t: t[0])
        # Ort der kleineren Teilfläche relativ zur Bezugskante (beim gespiegelten Rahmen: vom Kantenende aus)
        o_ = f_["o"]
        a_, p_ = along_perp(got[0][1], o_, f_["u"])
        check(f"Skizze Kern: {name}", len(got) == 2 and abs(got[0][0] - a_exp) < 1e-6 and abs(v - V0) < 1e-9 * V0
              and abs(a_ - al) < 1e-6 and abs(p_ - pe) < 1e-6 and ge.BRepCheck_Analyzer(sh).IsValid()
              and len(NF) == len(F0) + 1, f"Fläche {got[0][0]:.4f} (Soll {a_exp:.4f}), entlang {a_:.4f}, Abstand {p_:.4f}")
    for name, kw, exp in (("Linie parallel zur Kante im Abstand 15", dict(a=0, b=15, angle=0.0), [1500.0, 2500.0]),
                          ("Linie senkrecht zur Kante bei a = 30", dict(a=30, b=0, angle=90.0), [1200.0, 2800.0])):
        prm = dict(ge.sketch_split_params(fr, "line", **kw), faces=[top0])
        sh, m, ch, v = ge.run_operation_full(box(), "split_face", prm)
        got = sorted(props(ge.ordered_faces(sh)[j])[0] for j in m[top0])
        check(f"Skizze Kern: {name}", np.allclose(got, exp, atol=1e-6) and abs(v - V0) < 1e-9 * V0, f"{got}")

    # ------------------------------------------------------------------ Fenster, echter Mausweg
    part = part_from_solid("Platte", (Box(100, 40, 10) - Pos(20, 0, 0) * Cylinder(5, 10)).solids()[0])
    dlg = GeometryEditDialog([part], [])
    dlg.resize(1200, 800)
    dlg.show()
    app.processEvents()
    sz = dlg.plotter.interactor.size()
    dlg.plotter.ren_win.SetSize(sz.width(), sz.height())
    ren = dlg.plotter.renderer
    A_TOP = 4000.0 - 25 * np.pi

    def mouse(event, x, y):
        iren = dlg.plotter.iren.interactor
        iren.SetEventInformation(int(x), int(y), 0, 0)
        iren.InvokeEvent(event)
        app.processEvents()

    def px(pt):
        ren.SetWorldPoint(*pt, 1.0)
        ren.WorldToDisplay()
        return ren.GetDisplayPoint()[:2]

    def rechts(pt):
        x, y = px(pt)
        mouse("RightButtonPressEvent", x, y)
        mouse("RightButtonReleaseEvent", x, y)

    def links(pt, dx=3, dy=-2):
        x, y = px(pt)
        mouse("LeftButtonPressEvent", x + dx, y + dy)
        mouse("LeftButtonReleaseEvent", x + dx, y + dy)

    def warten():
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 120:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()

    def oben():
        dlg.plotter.view_xy()
        app.processEvents()

    def stuecke(st, area):
        """Flächen der Deckfläche (z = 5) mit der gegebenen Fläche (Seitenflächen können dieselbe Fläche haben)."""
        return [f for f in st["faces"] if abs(f.area - area) < 1e-6 and abs(f.centroid[2] - 5.0) < 1e-6]

    def waehle_deckflaeche():
        oben()
        rechts((-30.0, 0.0, 5.0))
        st = dlg.state
        return [round(st["faces"][st["offsets"][0] + i].area, 6) for i in dlg.sel_ids]

    dlg.tool_combo.setCurrentIndex(7)                       # Fläche teilen
    dlg.split_mode.setCurrentIndex(2)                       # Rechteck
    app.processEvents()
    sel = waehle_deckflaeche()
    check("Maus: Rechtsklick wählt die Deckfläche, Skizze mit bemaßbaren Kanten bereit",
          sel == [round(A_TOP, 6)] and dlg._sk is not None and dlg.sk_edge.count() == 5,
          f"{sel}, {dlg.sk_edge.count()} Bezugskanten")
    check("Skizze: Rechteck in der Flächenmitte vorbelegt, Vorschau nennt die Teilfläche",
          "Teilfläche" in dlg.sk_info.text(), dlg.sk_info.text()[:90])
    k, p0, d, ln = dlg._sk["edges"][0]
    # Rechteck an der Bezugskante bemaßt: 20 × 10, 10 mm vom Kantenanfang, direkt an der Kante
    for sp, val in ((dlg.sk_a, 10.0), (dlg.sk_b, 0.0), (dlg.sp_w, 20.0), (dlg.sp_h, 10.0)):
        sp.setValue(val)
    app.processEvents()
    check("Live-Vorschau: Teilfläche 200 mm² genannt", "200,00 mm²" in dlg.sk_info.text(), dlg.sk_info.text()[:100])   # RR3: Komma
    n_faces = len(dlg.state["faces"])
    dlg.btn_preview.click()
    warten()
    pv_ = dlg._preview
    piece = [] if pv_ is None else stuecke(pv_["state"], 200.0)
    check("Vorschau (Knopf): genau eine Teilfläche von 200 mm²", len(piece) == 1, dlg.busy_label.text()[:90])
    if piece:
        al, pe = along_perp(np.asarray(piece[0].centroid), p0, d)
        check("Teilfläche liegt an der Bezugskante: 20 mm entlang (10 + 20/2), Abstand 5 mm (0 + 10/2)",
              abs(al - 20.0) < 1e-6 and abs(pe - 5.0) < 1e-6, f"entlang {al:.4f}, Abstand {pe:.4f}")
    n_states = len(dlg.states)
    dlg.btn_run.click()
    warten()
    check("Ausführen übernimmt die Vorschau: eine Fläche mehr, Volumen gleich",
          len(dlg.states) == n_states + 1 and len(dlg.state["faces"]) == n_faces + 1 and dlg._preview is None
          and "ΔV = +0.0" in dlg.state["label"].replace("-0.0", "+0.0"),
          f"{n_faces} -> {len(dlg.state['faces'])}, {dlg.state['label']}")
    dlg._undo()

    # Skizzenpunkte per Linksklick: Ecke und Kreismittelpunkt der Bohrung (Gegenecken des Rechtecks)
    waehle_deckflaeche()
    links((-50.0, -20.0, 5.0))
    check("Linksklick 1: rastet auf die Ecke ein", len(dlg._sk_clicks) == 1 and "Ecke" in dlg.busy_label.text(),
          dlg.busy_label.text()[:90])
    links((20.0, 0.0, 5.0))
    v = dlg._sketch_values()
    check("Linksklick 2: rastet auf den Kreismittelpunkt der Bohrung ein, Rechteck 70 × 20 exakt",
          "Mittelpunkt" in dlg.busy_label.text() and abs(v["w"] - 70.0) < 1e-9 and abs(v["h"] - 20.0) < 1e-9,
          f"{dlg.busy_label.text()[:60]}, w={v['w']!r}, h={v['h']!r}")
    A_R = 1400.0 - 25 * np.pi / 4                           # die Bohrung liegt mit einem Viertel im Rechteck
    check("Live-Vorschau zum geklickten Rechteck", f"{A_R:.2f}".replace(".", ",") + " mm²" in dlg.sk_info.text(), dlg.sk_info.text()[:110])
    n_faces = len(dlg.state["faces"])
    ok_r = run_op_v2c(dlg, app)
    check("Geklicktes Rechteck ausgeführt: Teilfläche 1400 − π·25/4", ok_r and len(stuecke(dlg.state, A_R)) == 1
          and len(dlg.state["faces"]) == n_faces + 1, dlg.busy_label.text()[:90])
    dlg._undo()

    # Ziehen mit der linken Taste dreht nur die Ansicht und setzt keinen Punkt
    waehle_deckflaeche()
    x, y = px((-10.0, 10.0, 5.0))
    mouse("LeftButtonPressEvent", x, y)
    mouse("MouseMoveEvent", x + 40, y + 10)
    mouse("LeftButtonReleaseEvent", x + 40, y + 10)
    check("Ziehen mit der linken Taste setzt keinen Skizzenpunkt", len(dlg._sk_clicks) == 0)
    oben()

    # Kreis: Mittelpunkt auf die Bohrung einrasten, Radius 8 -> Ring um die Bohrung
    dlg.split_mode.setCurrentIndex(3)
    links((20.0, 0.0, 5.0))
    dlg.sp_r.setValue(8.0)
    app.processEvents()
    A_K = 39 * np.pi
    check("Kreis: Mittelpunkt rastet auf die Bohrungsmitte ein, Live-Vorschau Ring 39π", f"{A_K:.2f}".replace(".", ",") + " mm²" in dlg.sk_info.text()
          and "Mittelpunkt" in dlg.busy_label.text(), f"{dlg.busy_label.text()[:50]} | {dlg.sk_info.text()[:90]}")
    n_faces = len(dlg.state["faces"])
    ok_k = run_op_v2c(dlg, app)
    check("Kreis ausgeführt: Ringfläche 39π, eine Fläche mehr", ok_k and len(stuecke(dlg.state, A_K)) == 1
          and len(dlg.state["faces"]) == n_faces + 1, dlg.busy_label.text()[:90])
    dlg._undo()

    # Linie durch zwei Punkte: Ecke und Kantenmitte -> Dreieck 1000 mm² und Rest
    dlg.split_mode.setCurrentIndex(1)
    waehle_deckflaeche()
    links((-50.0, -20.0, 5.0))
    links((50.0, 0.0, 5.0))
    check("Linie: zweiter Punkt rastet auf die Kantenmitte ein", "Mitte" in dlg.busy_label.text(), dlg.busy_label.text()[:90])
    n_faces = len(dlg.state["faces"])
    ok_l = run_op_v2c(dlg, app)
    check("Linie ausgeführt: Teilflächen 1000 mm² und 3000 − 25π", ok_l and len(stuecke(dlg.state, 1000.0)) == 1
          and len(stuecke(dlg.state, 3000.0 - 25 * np.pi)) == 1 and len(dlg.state["faces"]) == n_faces + 1,
          f"{dlg.busy_label.text()[:50]} | Flächen {sorted(round(f.area, 3) for f in dlg.state['faces'] if f.ftype == 'PLANE')}"
          f" | a,b,Winkel {dlg._sketch_values()}")
    dlg._undo()

    # gekrümmte Fläche: keine Skizze, klare Meldung
    dlg.split_mode.setCurrentIndex(2)
    dlg.plotter.view_isometric()
    app.processEvents()
    rechts((20.0 + 5 * np.cos(np.radians(225)), 5 * np.sin(np.radians(225)), 3.0))      # Wand gegenüber der Kamera
    st = dlg.state
    typ = sorted(str(st["faces"][st["offsets"][0] + i].ftype) for i in dlg.sel_ids)
    check("Bohrungswand gewählt: keine Skizze, Hinweis 'ebenen Flächen'", typ == ["CYLINDER"] and dlg._sk is None
          and "ebenen Flächen" in dlg.sk_info.text(), f"{typ}, {dlg.sk_info.text()[:60]}")
    n_before = len(dlg.states)
    dlg._run()
    warten()
    check("Rechteck auf gekrümmter Fläche -> Fehlermeldung, nichts geändert", len(dlg.states) == n_before
          and "Nicht möglich" in dlg.busy_label.text(), dlg.busy_label.text()[:90])
    dlg.close()


def run_op_v2c(dlg, app):
    """Ausführen (über den Knopf) und auf das Ende der Rechnung warten; True, wenn ein neuer Zustand entstand."""
    n = len(dlg.states)
    dlg.btn_run.click()
    t0 = time.time()
    while dlg._pending is not None and time.time() - t0 < 120:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    return len(dlg.states) == n + 1


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if "--v2c" in sys.argv:                       # nur Paket V2c (ohne GPU)
        v2c()
        res = ok
        print("ALLE TESTS OK" if res else "FEHLER", flush=True)
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(0 if res else 1)
    if "--v1b" in sys.argv:                       # nur Paket V1b (ohne GPU)
        v1b()
        res = ok
        print("ALLE TESTS OK" if res else "FEHLER", flush=True)
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(0 if res else 1)
    if "--pw3" in sys.argv:                       # nur Paket PW3 (ohne GPU)
        pw3()
        res = ok
        print("ALLE TESTS OK" if res else "FEHLER", flush=True)
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(0 if res else 1)
    res = main()
    print("ALLE TESTS OK" if res else "FEHLER", flush=True)
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if res else 1)
