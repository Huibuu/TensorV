# testart: gpu
"""Test Hinweise zum Ergebnis (Ausbauplan 1.3, 1.4, 1.6 – dokumentation/32_warnungen.md).
Geometrie-Erkennung (scharfe Innenkanten, kleine Radien), Ablauf über die echte GUI (offscreen): Winkel mit scharfer
Innenkante, festem Lager und kleinem Lastzapfen; Streckgrenze; große Verformung; Kontakt roh/geglättet und Breite.
Aufruf: venv\\Scripts\\python.exe tests\\test_warnungen.py"""
import os, sys, tempfile, shutil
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
    from build123d import Box, Pos, Cylinder, fillet, export_step
    from src.geometry.singularities import concave_features
    work = tempfile.mkdtemp(prefix="fem_warn_")
    try:
        # ---------------------------------------------------------------- 1) Geometrie
        box = Box(40, 20, 10)
        step = Box(40, 20, 20) - Pos(10, 0, 5) * Box(20, 20, 10)
        hole = Box(40, 40, 10) - Cylinder(5, 10)
        inner = [e for e in step.edges() if abs(e.center().X) < 1e-6 and abs(e.center().Z) < 1e-6]
        r2 = fillet(inner, 2.0)
        f = concave_features(step, 1.0)
        check("Geometrie: Quader ohne Innenkante", concave_features(box, 1.0) == [])
        check("Geometrie: Stufe -> eine scharfe Innenkante (90°, 20 mm)",
              len(f) == 1 and f[0]["kind"] == "innenkante" and abs(f[0]["angle_deg"] - 90) < 1 and abs(f[0]["length"] - 20) < 1e-6,
              [(x["kind"], round(x.get("angle_deg", 0)), round(x["length"], 2)) for x in f])
        check("Geometrie: Bohrungskanten sind konvex", concave_features(hole, 1.0) == [])
        check("Geometrie: Radius 2 mm bei Voxel 1 mm -> keine Meldung", concave_features(r2, 1.0) == [])
        f4 = concave_features(r2, 4.0)
        check("Geometrie: Radius 2 mm bei Voxel 4 mm -> kleiner Radius", len(f4) == 1 and f4[0]["kind"] == "kleiner_radius"
              and abs(f4[0]["radius"] - 2.0) < 1e-9, [x["kind"] for x in f4])

        # Facettierte Kerbe: Tasche mit regelmäßigem 18-Eck (Boden-Wand-Kanten hintereinander, je 20° Richtungswechsel)
        from build123d import Polygon, extrude
        n_f, R_f = 18, 8.0
        poly = [(R_f * np.cos(2 * np.pi * i / n_f), R_f * np.sin(2 * np.pi * i / n_f)) for i in range(n_f)]
        tasche = Box(40, 40, 10) - Pos(0, 0, 2) * extrude(Polygon(*poly, align=None), amount=3)
        ff = concave_features(tasche, 1.0)
        ketten = [x for x in ff if x.get("n_edges", 1) > 1]
        seite = 2 * R_f * np.sin(np.pi / n_f)
        check("Facettierte Tasche: Bodenkanten zu EINER Linie zusammengefasst",
              len(ketten) == 1 and ketten[0]["n_edges"] == n_f and abs(ketten[0]["length"] - n_f * seite) < 1e-3,
              [(x["kind"], x.get("n_edges", 1), round(x["length"], 1)) for x in ff][:4])
        check("Facettierte Tasche: Linie ist geschlossen (Anfang = Ende)",
              len(ketten) == 1 and np.linalg.norm(ketten[0]["points"][0] - ketten[0]["points"][-1]) < 1e-6)
        check("Facettierte Tasche: Wandkanten (quer) bleiben getrennt", sum(1 for x in ff if x.get("n_edges", 1) == 1) == n_f,
              len(ff))
        check("Stufe: einzelne Kante unverändert (kein n_edges)", "n_edges" not in f[0])

        # ---------------------------------------------------------------- 2) GUI: Winkel mit Innenkante, Lager, Zapfen
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        import src.main as M
        from src.geometry.importer import face_to_polydata
        messages = []
        for name in ("warning", "critical", "information"):
            setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: messages.append((_n, title, text))))
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        part = Pos(40, 0, 5) * Box(80, 20, 10) + Pos(5, 0, 20) * Box(10, 20, 40) + Pos(60, 0, 11) * Cylinder(0.6, 2)
        path = os.path.join(work, "winkel.step")
        export_step(part, path)
        w = M.MainWindow()
        w.on_import_cad(path)
        faces = w.cad_parts[0]["shape"].faces()
        fe = lambda f: {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}
        fx0 = min(faces, key=lambda f: f.center().X)
        fx80 = max(faces, key=lambda f: f.center().X)
        boss_top = max([f for f in faces if abs(f.center().X - 60) < 0.1], key=lambda f: f.center().Z)
        w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[fe(fx0)])
        w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -200.0], "Vektor [0, 0, -200] N",
                                 override_faces=[fe(fx80)])
        w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -5.0], "Zapfen 5 N",
                                 override_faces=[fe(boss_top)])
        w.material = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
        w.res_spinbox.setValue(60)
        w.cut_cell_checkbox.setChecked(True)
        w.on_voxelize()
        w.on_solve()
        kinds = [x["kind"] for x in w.result_warnings]
        check("Lösen: Hinweise erzeugt", len(w.result_warnings) > 0, kinds)
        check("Hinweis: scharfe Innenkante am Winkel", any(x["kind"] == "innenkante" and abs(np.vstack(x["lines"])[:, 0].mean() - 10) < 1
                                                            for x in w.result_warnings), kinds)
        check("Hinweis: Rand des festen Lagers", "lagerkante" in kinds, kinds)
        check("Hinweis: kleine Lastfläche (Zapfen)", "punktlast" in kinds, kinds)
        ms = [x for x in w.result_warnings if x["kind"] == "maximum_singular"]
        check("Hinweis: Maximum an Singularität mit Wert außerhalb", len(ms) == 1 and "außerhalb" in ms[0]["text"],
              ms[0]["text"][:160] if ms else "")
        check("Keine Streckgrenzen-Warnung bei Re = 235 MPa", "streckgrenze" not in kinds)
        roots = [w.eval_model.item(r) for r in range(w.eval_model.rowCount()) if w.eval_model.item(r).data() == "result_warnings"]
        check("Auswertungsbaum: ein Eintrag „Hinweise“ mit allen Hinweisen",
              len(roots) == 1 and roots[0].rowCount() == len(w.result_warnings), f"{[r.text() for r in roots]}")
        check("Ansicht: Markierungen gezeichnet", len(w.actors.get("warnings", [])) > 0, f"{len(w.actors.get('warnings', []))} Actors")
        w.eval_tree.setCurrentIndex(roots[0].child(0).index())
        check("Hinweis anklicken: Statuszeile zeigt den Text", w.result_warnings[0]["title"] in w.statusBar().currentMessage())
        w.warnings_checkbox.setChecked(False)
        check("Markierungen abschaltbar", len(w.actors.get("warnings", [])) == 0)
        w.warnings_checkbox.setChecked(True)
        # Markierungen folgen der Überhöhung (verformte Lage): Punkt = unverformt + f · u
        mk = list(getattr(w, "_warn_marker", []))
        u_all = np.vstack([u for _, _, u in mk]) if mk else np.zeros((0, 3))
        check("Markierungen: Verschiebung an den Hinweisstellen bestimmt", len(mk) > 0 and np.abs(u_all).max() > 0,
              f"max |u| = {np.abs(u_all).max() if len(u_all) else 0:.3g} mm")
        f0 = float(w._deform_factor)
        w._set_deformation_factor(40.0)
        d_mark = max(float(np.abs(np.asarray(m.points) - (b + 40.0 * u)).max()) for m, b, u in w._warn_marker)
        check("Markierungen: Lage = unverformt + 40 · u", d_mark < 1e-9, f"{d_mark:.2e}")
        sh = max(float(np.abs(np.asarray(m.points) - b).max()) for m, b, u in w._warn_marker)
        check("Markierungen: bei Überhöhung 40 sichtbar verschoben", sh > 1e-3, f"{sh:.3g} mm")
        w._set_deformation_factor(0.0)
        d0 = max(float(np.abs(np.asarray(m.points) - b).max()) for m, b, u in w._warn_marker)
        check("Markierungen: Überhöhung 0 = unverformte Lage", d0 < 1e-12, f"{d0:.2e}")
        # Schnitt in der verformten Lage: Schnittfläche liegt auf der Ebene, Außenfläche endet an ihr
        if getattr(w, "result_cad_mode", False):
            w._set_deformation_factor(40.0)
            w.clip_action_btn.setChecked(True)
            nrm = np.array([1.0, 0.0, 0.0])
            org = np.array([30.0, 0.0, 0.0])
            w._on_clip_plane_changed(nrm, org, True)
            app.processEvents()
            capa = getattr(w, "slice_clip_actor", None)
            if capa is not None:
                capa.GetMapper().Update()               # Rohrleitung ausführen (Eingabe sonst evtl. noch leer)
            import pyvista as _pv
            cap_pts = np.asarray(_pv.wrap(capa.GetMapper().GetInput()).points) if capa is not None else np.zeros((0, 3))
            dev = float(np.abs((cap_pts - org) @ nrm).max()) if len(cap_pts) else float("inf")
            check("Schnitt verformt (Überhöhung 40): Schnittfläche liegt auf der Ebene", len(cap_pts) > 0 and dev < 1e-6,
                  f"{len(cap_pts)} Punkte, Abweichung {dev:.2e} mm")
            osurf = _pv.wrap(w.actors["results"][0].mapper.GetInput())
            outer = np.asarray(osurf.points)[np.unique(osurf.faces.reshape(-1, 4)[:, 1:])]      # nur die benutzten Punkte
            check("Schnitt verformt: Außenfläche liegt auf der behaltenen Seite", len(outer) > 0 and ((outer - org) @ nrm).min() > -1e-6,
                  f"min {((outer - org) @ nrm).min():.3g}")
            w.clip_action_btn.setChecked(False)
        else:
            check("Schnitt verformt: CAD-Ansicht aktiv (Voraussetzung)", False, "result_cad_mode ist aus")
        w._set_deformation_factor(f0)
        data = w._collect_project_data("winkel.step")
        check("Projekt: Streckgrenze wird gespeichert", data["material"].get("Re") == 235.0, data["material"])

        # Streckgrenze klein -> Warnung auch abseits der Singularitäten
        w.material["Re"] = 1.0
        w.on_solve()
        kinds = [x["kind"] for x in w.result_warnings]
        check("Re = 1 MPa: Streckgrenze überschritten", "streckgrenze" in kinds, kinds)
        roots = [r for r in range(w.eval_model.rowCount()) if w.eval_model.item(r).data() == "result_warnings"]
        check("Neue Rechnung ersetzt die alten Hinweise", len(roots) == 1)
        # sehr weicher Werkstoff -> große Verformung
        w.material = {"E": 10.0, "nu": 0.3, "rho": 1.0}
        w.on_solve()
        kinds = [x["kind"] for x in w.result_warnings]
        check("E = 10 MPa: große Verformung (> 5 % der Bauteilgröße)", "grosse_verformung" in kinds, kinds)
        check("ohne Re keine Streckgrenzen-Prüfung", not any(k.startswith("streckgrenze") for k in kinds))
        check("Keine Fehlermeldung", not [m for m in messages if m[0] == "critical"], messages)

        # ---------------------------------------------------------------- 3) Kontakt roh/geglättet, Breite
        from src.physics import solver as S
        import pyvista as pv
        # Rechenweg wie im GUI (tests/gui_like.py, ab v3.10.0): Würfel als STEP-Baugruppe, B-Rep-Flächen, Rechennetze
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import gui_like as GL
        from build123d import Box as _BoxG, Align as _AlG, Location as _LocG
        parts = GL.import_shapes([_BoxG(10, 10, 10, align=(_AlG.MIN,) * 3),
                                  _BoxG(10, 10, 10, align=(_AlG.MIN,) * 3).moved(_LocG((0, 0, 10)))])
        A, B = parts[0]["mesh"], parts[1]["mesh"]

        def plane(axis, value, lo, hi, part, sign):
            return GL.faces(parts, GL.plane_at(axis, value), part=part)

        def bc(t, st, v, face):
            return GL.bc(t, st, v, face)
        F = 10000.0
        bcs = [bc("support", "Gleitend", "", plane(2, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0)),
               bc("support", "Gleitend", "", plane(0, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0)),
               bc("support", "Gleitend", "", plane(1, 0.0, (0, 0, 0), (10, 10, 10), 0, -1.0)),
               bc("support", "Gleitend", "", plane(0, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0)),
               bc("support", "Gleitend", "", plane(1, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0)),
               bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
        vox, pitch = GL.voxelize(parts, 20)
        r = GL.solve(parts, vox, pitch, bcs, {"E": 210000.0, "nu": 0.3, "rho": 7.85},
                     contacts=[{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}], solver_module=S)
        c = r["contact"]
        s0 = c["summary"][0]
        raw_force = float((np.asarray(c["pressure_raw"]) * np.asarray(c["area"])).sum())
        check("Kontakt roh: Kraftsumme = Normalkraft", abs(raw_force - s0["normal_force"]) < 1e-6 * F,
              f"{raw_force:.2f} / {s0['normal_force']:.2f} N")
        check("Kontakt roh: Knotenfeld vorhanden", "nodal_contact_pressure_raw" in r)
        check("Kontakt roh: Maximum >= geglättet", s0["max_pressure_raw"] >= s0["max_pressure"] - 1e-9,
              f"roh {s0['max_pressure_raw']:.1f} / geglättet {s0['max_pressure']:.1f} MPa")
        check("Kontaktbreite = Blockbreite (±1 Voxel)", abs(s0["width"] - 10.0) <= float(pitch) + 1e-9,
              f"{s0['width']:.2f} mm, Voxel {pitch:.2f} mm")
        from src.postprocessing.result_warnings import collect_warnings
        pts = np.asarray(vox.points)
        vm = np.ones(len(pts))
        warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [], float(pitch), pts, vm, None,
                                    contact=c, features=[[], []])
        check("Breite Kontaktzone (> 10 Voxel) -> kein Hinweis", "kontakt_schmal" not in [x["kind"] for x in warns])
        c2 = dict(c); c2["summary"] = [dict(s0, width=3 * float(pitch))]
        warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [], float(pitch), pts, vm, None,
                                    contact=c2, features=[[], []])
        sk = [x for x in warns if x["kind"] == "kontakt_schmal"]
        check("Schmale Kontaktzone (3 Voxel) -> Hinweis mit roh/geglättet", len(sk) == 1 and "roh" in sk[0]["text"],
              sk[0]["title"] if sk else "")

        # Lager auf gekrümmter Fläche: Zylindermantel 30° gekippt -> Hinweis (v3.10.0). Achsparallel bis v3.13.0
        # „kein Hinweis“ – mit Zustimmung des Nutzers geändert (v3.13.1): achsparallel streut die Einspannung sogar
        # stärker (−14 % gegen −6 % schräg, Messung zu Roadmap I1.4, Doku 33) -> jetzt ebenfalls Hinweis
        class _CylF:
            geom_type = "CYLINDER"
        for tilt_deg, expect in ((0.0, True), (30.0, True)):
            d_ = np.array([np.sin(np.radians(tilt_deg)), 0.0, np.cos(np.radians(tilt_deg))])
            cyl = pv.Cylinder(center=(0, 0, 0), direction=d_, radius=10, height=30, resolution=90).triangulate()
            n_ = np.asarray(cyl.compute_normals(cell_normals=True, point_normals=False).cell_data["Normals"])
            mantel = cyl.extract_cells(np.where(np.abs(n_ @ d_) < 0.5)[0]).extract_surface()
            sup = {"type": "support", "subtype": "Fest (XYZ gesperrt)", "display": "Fest", "face_mesh": mantel, "faces": [_CylF()]}
            warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [sup], float(pitch), pts, vm, None,
                                        contact=c, features=[[], []])
            ls = [x for x in warns if x["kind"] == "lager_schraeg"]
            check(f"Gekrümmtes Lager {tilt_deg:g}° schräg: {'Hinweis' if expect else 'kein Hinweis'}", (len(ls) == 1) == expect,
                  ls[0]["title"] if ls else "")
        class _PlaneF:
            geom_type = "PLANE"
        sup = {"type": "support", "subtype": "Fest (XYZ gesperrt)", "display": "Fest", "faces": [_PlaneF()],
               "face_mesh": pv.Plane(center=(0, 0, 0), direction=(0.3, 0.2, 1.0), i_size=10, j_size=10).triangulate()}
        warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [sup], float(pitch), pts, vm, None,
                                    contact=c, features=[[], []])
        check("Ebenes Lager (auch schräg): kein Hinweis „gekrümmte Fläche“",
              not [x for x in warns if x["kind"] == "lager_schraeg"])

        # Lagerrand auch bei Gelenk-, Zylinder- und Gleitlagern (v4.2.13); Gleitlager nur an nicht rechtwinkligen Rändern
        from build123d import Align as _Al, Rectangle as _Rect, extrude as _extr
        wuerfel = _BoxG(20, 20, 10, align=(_Al.CENTER, _Al.CENTER, _Al.MIN))
        keil = _extr(_Rect(20, 20), amount=10, taper=20)                 # Seitenflächen 20° geneigt
        gx, gy = np.meshgrid(np.arange(-10, 10.01, 1.0), np.arange(-10, 10.01, 1.0))
        Pg = np.vstack([np.c_[gx.ravel(), gy.ravel(), np.full(gx.size, z)] for z in (0.0, 1.0, 2.0)])
        rim = (np.abs(Pg[:, 0]) > 9.0) | (np.abs(Pg[:, 1]) > 9.0)
        vmg = np.where(rim & (Pg[:, 2] < 1.5), 10.0, 1.0)                # Spannung konzentriert am Lagerrand
        for kname, body in (("Quader (Rand rechtwinklig)", wuerfel), ("Keil (Rand 70°)", keil)):
            pp = GL.import_shapes([body])
            sh = pp[0]["shape"]
            base = GL.faces(pp, lambda f_: "PLANE" in str(f_.geom_type).upper() and abs(f_.center().Z) < 1e-6)
            for sub, extra, erwartet in (
                    ("Fest (XYZ gesperrt)", {}, True),
                    ("Gelenk Punkt (Translation gesperrt, Drehung frei)", {}, True),
                    ("Zylindrisch (radial/tangential/axial)", {"cyl_lock": ["radial", "axial"]}, True),
                    ("Zylindrisch (radial/tangential/axial)", {"cyl_lock": ["radial"]}, "schräg"),
                    ("Gleitend/Symmetrie (nur Normal gesperrt)", {}, "schräg"),
                    ("Elastisch gebettet (Bettung N/mm³)", {}, False)):
                soll = erwartet if isinstance(erwartet, bool) else kname.startswith("Keil")
                wr, _ = collect_warnings([sh], ["K"], [{}], [GL.bc("support", sub, "", base, **extra)], 1.0, Pg, vmg, None,
                                         features=[[]])
                lk = [x for x in wr if x["kind"] == "lagerkante"]
                check(f"Lagerrand {kname} – {sub.split(' (')[0]}{' ' + str(extra['cyl_lock']) if extra else ''}: "
                      f"{'Hinweis' if soll else 'kein Hinweis'}", (len(lk) == 1) == soll,
                      (lk[0]["title"] if lk else "kein Hinweis") + (f", {len(lk[0]['lines'])} Linienstücke" if lk else ""))

        # Punkt-/Kantenlast (v3.11.0): Hinweis „verteilt“ mit Laststelle
        pl = {"type": "force", "subtype": "Punktlast Vektor X,Y,Z (N)", "display": "Punktlast", "value": [0, 0, -1],
              "load_point": [5.0, 5.0, 20.0], "face_mesh": pv.Box(bounds=(0, 10, 0, 10, 19.99, 20.01)), "faces": []}
        warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [pl], float(pitch), pts, vm, None,
                                    contact=c, features=[[], []])
        lv = [x for x in warns if x["kind"] == "lastverteilung"]
        check("Punktlast: Hinweis „verteilt“ an der Laststelle", len(lv) == 1 and np.allclose(lv[0]["points"][0], [5, 5, 20]),
              lv[0]["title"] if lv else "")

        # Stabilisierungsfedern (Roadmap A4): B ohne eigenes Lager, nur reibungsfrei auf A. Senkrechte Last -> die
        # Federn tragen fast nichts (kein Hinweis); zusätzlich ein Kräftepaar um z (Summe 0, Moment 2000 N·mm) -> nur die
        # Federn halten B gegen das Drehen (Warnung). RG-13 (VR1): eine Querkraft gibt seit RK2 (v5.3.58) vor dem Rechnen den
        # Abbruch „reibungsfreier Kontakt hält keine Querkraft“ (gewollt); der Abbruch wird unten geprüft.
        def run_free(extra):
            b_ = bcs[:3] + [bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -F], plane(2, 20.0, (0, 0, 10), (10, 10, 20), 1, 1.0))]
            b_ += extra
            return GL.solve(parts, vox, pitch, b_, {"E": 210000.0, "nu": 0.3, "rho": 7.85},
                            contacts=[{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}], solver_module=S)
        for name, extra, expect in (
                ("senkrecht", [], False),
                ("mit Kräftepaar (Moment um z)",
                 [bc("force", "Kraft Vektor X,Y,Z (N)", [100.0, 0.0, 0.0], plane(1, 10.0, (0, 0, 10), (10, 10, 20), 1, 1.0)),
                  bc("force", "Kraft Vektor X,Y,Z (N)", [-100.0, 0.0, 0.0], plane(1, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0))],
                 True)):
            rf = run_free(extra)
            st = rf.get("stabilization")
            warns, _ = collect_warnings([None, None], ["A", "B"], [{}, {}], [], float(pitch), pts, vm, None,
                                        part_of_point=rf["node_part"], contact=rf["contact"], features=[[], []],
                                        stabilization=st)
            sw = [x for x in warns if x["kind"] == "stabilisierung"]
            check(f"Stabilisierung {name}: {'Warnung' if expect else 'kein Hinweis'}",
                  st is not None and (len(sw) == 1) == expect and (not expect or "B" in sw[0]["title"]),
                  f"Federkraft {st['force']:.3g} N / Last {st['reference']:.3g} N" if st else "keine Federn")
        # RK2 (gewollt): reibungsfreier Kontakt + Querkraft 100 N -> klarer Abbruch vor dem Rechnen, kein stilles Ergebnis
        try:
            run_free([bc("force", "Kraft Vektor X,Y,Z (N)", [100.0, 0.0, 0.0],
                         plane(0, 0.0, (0, 0, 10), (10, 10, 20), 1, -1.0))])
            ab = ""
        except Exception as ex_:                                  # noqa: BLE001
            ab = str(ex_)
        check("Stabilisierung mit Querkraft 100 N: Abbruch „reibungsfreier Kontakt hält keine Querkraft“ (RK2)",
              "nicht ausreichend gehalten" in ab and "hält keine Querkraft" in ab and "nicht gestartet" in ab, ab[:200])
        # (v4.2.28, O5) Spröde Werkstoffe: S1 gegen Rm statt σ_vM gegen Re. Reiner Schub (Torsion): τ = 100 MPa →
        # S1 = τ = 100 MPa, σ_vM = √3·τ = 173,2 MPa (Handrechnung); biaxialer Zug σ_x = σ_y = 100 MPa → S1 = 100,
        # σ_vM = 100. Rm = 120: kein Hinweis (σ_vM > Rm wäre falsch); Rm = 90: Warnung mit S1 = 100,0
        tau = 100.0
        pts1 = np.asarray(vox.points)
        vm_s, s1_s = np.full(len(pts1), np.sqrt(3.0) * tau), np.full(len(pts1), tau)

        def _sprod(rm, vm_, s1_, **kw):
            mat = {"E": 100000.0, "nu": 0.25, "sprod": True, "Rm": rm, "Re": 50.0}
            w_, _ = collect_warnings([None], ["A"], [mat], [], float(pitch), pts1, vm_, None, features=[[]], s1=s1_)
            return [x for x in w_ if x["kind"].startswith(("zugfestigkeit", "streckgrenze"))]
        w120 = _sprod(120.0, vm_s, s1_s)
        check("Spröde, reiner Schub (σ_vM 173,2, S1 100) mit Rm = 120 MPa: kein Hinweis (kein Von-Mises gegen Re/Rm)",
              not w120, [x["kind"] for x in w120])
        w90 = _sprod(90.0, vm_s, s1_s)
        check("Spröde, reiner Schub mit Rm = 90 MPa: Warnung „Zugfestigkeit überschritten“ mit S1 = 100,0 MPa, "
              "keine Streckgrenzen-Warnung", len(w90) == 1 and w90[0]["kind"] == "zugfestigkeit"
              and "S1 = 100,0 MPa" in w90[0]["text"] and "Rm = 90" in w90[0]["text"],     # RR2: Dezimalkomma seit BF3 (dcd0233)
              [(x["kind"], x["text"][:50]) for x in w90])
        wbi = _sprod(120.0, np.full(len(pts1), 100.0), np.full(len(pts1), 100.0))
        check("Spröde, biaxialer Zug (S1 = σ_vM = 100) mit Rm = 120 MPa: kein Hinweis", not wbi, [x["kind"] for x in wbi])
        wz = _sprod(120.0, vm_s, np.full(len(pts1), 130.0))
        check("Spröde, S1 = 130 MPa > Rm = 120 MPa (σ_vM 173,2): Warnung", len(wz) == 1 and wz[0]["kind"] == "zugfestigkeit")
        wz0 = _sprod(120.0, vm_s, None)
        check("Spröde ohne S1-Feld: keine Hinweise (Von-Mises gegen Re entfällt)", not wz0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("ALLE TESTS OK" if ok else "FEHLER")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
