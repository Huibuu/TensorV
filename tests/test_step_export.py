# testart: gpu
"""Test STEP-Export (PX1, v4.2.18): Modell als STEP (Baugruppe, Gitterausrichtung F21) und Topologie-Form als STEP.
Export → Import (load_step_parts): gleiche Bauteilzahl, Volumen ±0,5 %, Quader/Würfel gleiche Flächenzahl.
Läuft über das echte Hauptfenster (offscreen), ohne GPU-Rechnung.
Aufruf: venv\Scripts\python.exe tests\test_step_export.py"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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


def vol(parts):
    return [float(p["shape"].volume) for p in parts]


def main():
    import pyvista as pv
    from build123d import Box, Cylinder, Pos, Compound, export_step
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from PySide6.QtWidgets import QMessageBox
    meldungen = []
    for fn in ("information", "warning", "critical", "question"):         # keine modalen Fenster im Test
        setattr(QMessageBox, fn, staticmethod(lambda *a, _f=fn, **k: (meldungen.append((_f, a[2:])), QMessageBox.Yes)[1]))
    from src.geometry.importer import load_step_parts, export_step_mesh, mesh_to_solid
    from src.geometry import grid_frame as GF
    work = tempfile.mkdtemp(prefix="fem_stepx_")
    try:
        # ------------------------------------------------ 1) Baugruppe: Quader + Platte mit Bohrung
        src_step = os.path.join(work, "baug.step")
        export_step(Compound(children=[Box(40, 20, 20), Pos(60, 0, 0) * (Box(40, 30, 10) - Cylinder(5, 10))]), src_step)
        w = M.MainWindow()
        w.on_import_cad(src_step)
        v0 = vol(w.cad_parts)
        nf0 = [len(p["shape"].faces()) for p in w.cad_parts]
        out = os.path.join(work, "export.step")
        check("Export ohne Modell: None und Hinweis", M.MainWindow().on_export_step(out) is None and len(meldungen) == 1)
        check("Export liefert Pfad", w.on_export_step(out) == out and os.path.getsize(out) > 0)
        back = load_step_parts(out)
        check("Baugruppe: gleiche Bauteilzahl", len(back) == len(w.cad_parts), len(back))
        v1 = vol(back)
        check("Baugruppe: Volumen je Bauteil ±0,5 %", all(abs(a / b - 1) < 0.005 for a, b in zip(sorted(v1), sorted(v0))),
              f"{sorted(v0)} → {sorted(v1)}")
        nf1 = sorted(len(p["shape"].faces()) for p in back)
        check("Baugruppe: gleiche Flächenzahl (Quader 6, Platte mit Bohrung 7)", nf1 == sorted(nf0), f"{sorted(nf0)} → {nf1}")
        names = open(out, encoding="utf-8", errors="ignore").read()
        check("Bauteilnamen im STEP", "Bauteil_1" in names and "Bauteil_2" in names)

        # ------------------------------------------------ 2) Gitterausrichtung (F21): Export liegt wieder im CAD-System
        a = np.radians(30.0)
        Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        rot = GF.drehe_shape(Box(80, 20, 10), Rz)
        rot_step = os.path.join(work, "gedreht.step")
        export_step(rot, rot_step)
        w2 = M.MainWindow()
        w2.grid_frame = {"mode": "auto", "R": None, "face": None, "info": None}
        w2.on_import_cad(rot_step)
        check("F21: Gitter wurde ausgerichtet (R ≠ I)", not GF.ist_einheit(w2._grid_R()))
        out2 = os.path.join(work, "export_gedreht.step")
        w2.on_export_step(out2)
        b2 = load_step_parts(out2)
        bb0 = rot.bounding_box()
        bb1 = b2[0]["shape"].bounding_box()
        d = max(abs(bb0.min.X - bb1.min.X), abs(bb0.max.X - bb1.max.X), abs(bb0.min.Y - bb1.min.Y),
                abs(bb0.max.Y - bb1.max.Y), abs(bb0.min.Z - bb1.min.Z), abs(bb0.max.Z - bb1.max.Z))
        check("F21: Export liegt wie das importierte Modell (Hüllquader)", d < 1e-3, f"max. Abweichung {d:.2e} mm")
        check("F21: Volumen", abs(vol(b2)[0] / vol(load_step_parts(rot_step))[0] - 1) < 0.005)

        # ------------------------------------------------ 3) Topologie-Form als STEP
        cube = pv.Cube(x_length=20, y_length=20, z_length=20).triangulate().clean()
        p3 = os.path.join(work, "wuerfel.step")
        info = export_step_mesh(cube, p3)
        b3 = load_step_parts(p3)
        check("Form Würfel: ein Körper, gültig", len(b3) == 1 and info["gueltig"], info)
        check("Form Würfel: Volumen ±0,5 %", abs(vol(b3)[0] / 8000.0 - 1) < 0.005, vol(b3))
        nf = len(b3[0]["shape"].faces())
        check("Form Würfel: facettiert (12 Dreiecke → 12 Flächen, nicht 6)", nf == 12, nf)

        sph = pv.Sphere(radius=10, theta_resolution=40, phi_resolution=40).triangulate()
        p4 = os.path.join(work, "kugel.step")
        info = export_step_mesh(sph, p4)
        b4 = load_step_parts(p4)
        check("Form Kugel: Volumen ±0,5 % gegen Netzvolumen", abs(vol(b4)[0] / abs(sph.volume) - 1) < 0.005, f"{vol(b4)[0]:.2f} / {sph.volume:.2f}")

        offen = cube.extract_cells(range(10))
        try:
            mesh_to_solid(offen.extract_surface())
            check("Offene Form wird abgelehnt", False)
        except ValueError as e:
            check("Offene Form wird abgelehnt", True, str(e)[:80])

        # Form aus dem GUI-Weg: Dichtefeld → Isofläche (density_surface) → save_topology_step
        import gui_like as GL
        from src.physics.topopt import density_surface
        parts = GL.import_shapes([Box(40, 20, 20)])
        vox, pitch = GL.voxelize(parts, 20)
        cen = np.asarray(vox.cell_centers().points)
        rho = (np.abs(cen[:, 1]) < 6).astype(float)                    # Steg y ∈ ±6 mm
        surf = density_surface(vox, rho)
        w.topology_result = {"surface": surf}
        p5 = os.path.join(work, "form.step")
        check("save_topology_step schreibt Datei", w.save_topology_step(p5) == p5 and os.path.getsize(p5) > 0)
        b5 = load_step_parts(p5)
        check("Form aus Dichtefeld: ein Körper, Volumen ±0,5 % gegen Netzvolumen",
              len(b5) == 1 and abs(vol(b5)[0] / abs(surf.volume) - 1) < 0.005, f"{vol(b5)} / {surf.volume:.2f}")
        # ------------------------------------------------ 4) Zylinder bleibt Zylinderfläche (V1b: kein ~20-Eck im Slicer)
        zyl_step = os.path.join(work, "zyl.step")
        export_step(Compound(children=[Pos(0, 0, 0) * Cylinder(10, 40), Pos(40, 0, 0) * (Box(20, 20, 20) - Cylinder(4, 20))]), zyl_step)
        w3 = M.MainWindow()
        w3.on_import_cad(zyl_step)
        out3 = os.path.join(work, "zyl_export.step")
        check("Zylinder: Export liefert Pfad", w3.on_export_step(out3) == out3)
        b6 = load_step_parts(out3)
        typen = [str(f.geom_type).split(".")[-1] for p_ in b6 for f in p_["shape"].faces()]
        check("Zylinder: Rundlauf – Zylinderflächen bleiben Zylinder (1 Mantel + 1 Bohrung), keine Facetten",
              typen.count("CYLINDER") == 2 and len(typen) == 3 + 7, f"{sorted(set(typen))}, {len(typen)} Flächen")
        vzyl = max(vol(b6))
        check("Zylinder: Volumen = π·r²·h (exakt, ein 20-Eck läge 1,6 % darunter)",
              abs(vzyl / (np.pi * 100 * 40) - 1) < 1e-9, f"{vzyl:.6f} / {np.pi * 100 * 40:.6f}")
        txt = open(out3, encoding="utf-8", errors="ignore").read()
        check("Zylinder: Datei enthält CYLINDRICAL_SURFACE, keine Dreiecks-Facetten (wenige ADVANCED_FACE)",
              "CYLINDRICAL_SURFACE" in txt and txt.count("ADVANCED_FACE") == 10, txt.count("ADVANCED_FACE"))
        w3.close()
        w.close(); w2.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("ALLES BESTANDEN" if ok else "FEHLER")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
