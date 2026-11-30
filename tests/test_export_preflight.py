# testart: gpu
"""Test VTU-/CSV-Export (F5) und Modellprüfung vor dem Lösen (F3) – Doku 29 § Export, Doku 32 § Preflight.
Rechnung wie im GUI (tests/gui_like.py: STEP-Import, B-Rep-Flächen, Voxelisierung mit Cut-Cells, WarpSolver).
Die Preflight-Fälle laufen über das echte Hauptfenster (offscreen, ohne Rechnung).
Aufruf: venv\\Scripts\\python.exe tests\\test_export_preflight.py   (GPU: eine Rechnung)"""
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


def main():
    import pyvista as pv
    from build123d import Box, Pos
    import gui_like as GL
    from src.postprocessing.export import export_vtu, export_csv
    work = tempfile.mkdtemp(prefix="fem_expf_")
    try:
        # ------------------------------------------------ 1) Export: Rechnung wie im GUI, Quader 40×20×20, Zug 1000 N
        parts = GL.import_shapes([Box(40, 20, 20)])
        sup = GL.faces(parts, GL.plane_at(0, -20.0))
        frc = GL.faces(parts, GL.plane_at(0, 20.0))
        vox, pitch = GL.voxelize(parts, 20)
        res = GL.solve(parts, vox, pitch, [GL.bc("support", "Fest (XYZ gesperrt)", "", sup),
                                           GL.bc("force", "Kraft Vektor X,Y,Z (N)", [1000.0, 0.0, 0.0], frc)])
        n = vox.n_points
        p = os.path.join(work, "modell")
        names = export_vtu(vox, res, p)
        check("VTU: Datei geschrieben (.vtu ergänzt)", os.path.isfile(p + ".vtu") and os.path.getsize(p + ".vtu") > 1000)
        g = pv.read(p + ".vtu")
        check("VTU: Knoten- und Zellzahl wie im Netz", g.n_points == n and g.n_cells == vox.n_cells, (g.n_points, g.n_cells))
        check("VTU: Zelltyp VTK_VOXEL erhalten", set(np.unique(g.celltypes)) == {11}, np.unique(g.celltypes))
        for nm in ("Verschiebung (mm)", "Verschiebung Betrag (mm)", "Spannung Von-Mises (MPa)", "Spannung XX (MPa)",
                   "Hauptspannung S1 (MPa)", "Dehnung Von-Mises (%)", "Spannungsunsicherheit (%)", "Bauteil-ID"):
            check(f"VTU: Feld „{nm}“", nm in g.point_data, "")
        check("VTU: Verschiebung ist ein 3-Vektor", np.asarray(g.point_data["Verschiebung (mm)"]).shape == (n, 3))
        check("VTU: Spannungswerte = Ergebnis (xx)", np.allclose(g.point_data["Spannung XX (MPa)"], res["nodal_stress_xx"], atol=1e-4))
        # Zug 1000 N auf 20×20 mm² → σxx = 2,5 MPa; u = σ·L/E = 2,5·40/210000
        mid = np.abs(np.asarray(vox.points)[:, 0]) < 5
        sxx = float(np.median(np.asarray(g.point_data["Spannung XX (MPa)"])[mid]))
        check("VTU: Zugspannung 2,5 MPa (±5 %)", abs(sxx - 2.5) < 0.125, f"{sxx:.4f}")
        ux = np.asarray(g.point_data["Verschiebung (mm)"])[:, 0]
        check("VTU: Verschiebung u_x,max = 2,5·40/E (±5 %)", abs(ux.max() - ux.min() - 2.5 * 40 / 210000) < 0.05 * 2.5 * 40 / 210000,
              f"{ux.max() - ux.min():.3e}")
        check("VTU: Bauteil-ID 1-basiert", set(np.unique(g.point_data["Bauteil-ID"])) == {1})
        check("VTU: Rückgabeliste enthält die Felder", "Spannung Von-Mises (MPa)" in names and "Verschiebung (mm)" in names)
        n_before = len(vox.point_data.keys())
        check("VTU: übergebenes Netz unverändert", len(vox.point_data.keys()) == n_before)
        bad = dict(res)
        bad["displacements"] = np.zeros((n - 1) * 3)
        try:
            export_vtu(vox, bad, os.path.join(work, "bad"))
            check("VTU: Längenfehler → ValueError", False)
        except ValueError:
            check("VTU: Längenfehler → ValueError", True)

        # ------------------------------------------------ 2) CSV
        vox2 = vox.copy()
        vox2.point_data["Spannung Von-Mises (MPa)"] = np.asarray(res["nodal_stress_vm"])
        vox2.point_data["Verschiebung (mm)"] = np.asarray(res["displacements"]).reshape(-1, 3)
        c = os.path.join(work, "flaeche")
        rows = export_csv(vox2, ["Spannung Von-Mises (MPa)", "Verschiebung (mm)"], c)
        lines = open(c + ".csv", encoding="utf-8-sig").read().splitlines()
        head = lines[0].split(";")
        check("CSV: Zeilenzahl = Punktzahl", rows == n and len(lines) == n + 1, (rows, len(lines)))
        check("CSV: Kopf x,y,z + Feld + Vektor in _x/_y/_z", head == ["x (mm)", "y (mm)", "z (mm)", "Spannung Von-Mises (MPa)",
              "Verschiebung (mm)_x", "Verschiebung (mm)_y", "Verschiebung (mm)_z"], head)
        v = np.array([[float(t) for t in ln.split(";")] for ln in lines[1:]])
        check("CSV: Werte = Feld", np.allclose(v[:, 3], res["nodal_stress_vm"], rtol=1e-6, atol=1e-6)
              and np.allclose(v[:, :3], vox.points, rtol=1e-7, atol=1e-7))
        try:
            export_csv(vox2, ["gibt es nicht"], os.path.join(work, "x"))
            check("CSV: unbekanntes Feld → KeyError", False)
        except KeyError:
            check("CSV: unbekanntes Feld → KeyError", True)

        # ------------------------------------------------ 3) Preflight über das echte Fenster
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication(sys.argv)
        import src.main as M
        from src.geometry.importer import face_to_polydata
        from src.preflight import pruefe_modell
        from build123d import export_step, Compound

        def fe(f, pi=0):
            return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": pi}

        def titles(items):
            return [i["title"] for i in items]

        w = M.MainWindow()
        check("Preflight: ohne Modell → Fehler", titles(pruefe_modell(w)) == ["Kein Modell"] and pruefe_modell(w)[0]["level"] == "fehler")
        # Baugruppe: zwei Blöcke nebeneinander, Block 2 ohne Lager
        step = os.path.join(work, "baug.step")
        export_step(Compound(children=[Box(40, 20, 20), Pos(40, 0, 0) * Box(40, 20, 20)]), step)
        w.on_import_cad(step)
        n_parts = len(w.cad_parts)
        check("Preflight: Baugruppe mit 2 Bauteilen", n_parts == 2, n_parts)
        r = pruefe_modell(w)
        check("Preflight: ohne Randbedingung → Fehler „Keine Randbedingung“",
              any(i["title"] == "Keine Randbedingung" and i["level"] == "fehler" for i in r), titles(r))
        f0 = w.cad_parts[0]["shape"].faces()
        f_lo = min(f0, key=lambda f: f.center().X)
        f_hi = max(f0, key=lambda f: f.center().X)
        w._apply_bc_to_selection("support", M.SUPPORT_TYPES[0], "", M.SUPPORT_TYPES[0], override_faces=[fe(f_lo, 0)])
        w._apply_bc_to_selection("force", M.FORCE_TYPES[0], 1000.0, "1000 N", override_faces=[fe(f_hi, 0)])
        w.res_spinbox.setValue(24)
        w.on_voxelize()
        w.contacts = []
        r = pruefe_modell(w)
        t = titles(r)
        nm = list(w._part_names())
        sk = [i for i in r if i["title"] == "Bauteil ohne Lager (Starrkörper)"]
        check("Preflight: Bauteil 2 ohne Lager → genau eine Warnung Starrkörper für Bauteil 2",
              len(sk) == 1 and sk[0]["level"] == "warnung" and sk[0]["text"].startswith(nm[1]) and nm[0] != nm[1], (nm, t))
        check("Preflight: Bauteil 1 gelagert → keine Meldung dazu", not any(i["text"].startswith(nm[0]) for i in sk))
        check("Preflight: Lasten liegen auf dem Netz → keine Meldung außerhalb",
              "Randbedingung außerhalb des Netzes" not in t, t)
        # Kontakt Verbund hält Bauteil 2
        w.contacts = [{"part_a": 0, "part_b": 1, "type": "bonded"}]
        t = titles(pruefe_modell(w))
        check("Preflight: Verbundkontakt hält Bauteil 2", "Bauteil ohne Lager (Starrkörper)" not in t, t)
        w.contacts = [{"part_a": 0, "part_b": 1, "type": "frictionless"}]
        t = titles(pruefe_modell(w))
        check("Preflight: nur reibungsfreier Kontakt → Hinweis",
              "Bauteil nur über reibungsfreien Kontakt gehalten" in t and "Bauteil ohne Lager (Starrkörper)" not in t, t)
        w.contacts = [{"part_a": 0, "part_b": 7, "type": "bonded"}]
        check("Preflight: Kontakt auf fehlendes Bauteil → „Kontakt ohne Partner“",
              "Kontakt ohne Partner" in titles(pruefe_modell(w)))
        w.contacts = []
        # Last außerhalb des Netzes: Randbedingung mit verschobener Fläche
        bc = next(b for b in w.bcs if b["type"] == "force")
        key = bc["key"]
        orig = bc["face_mesh"]
        bc["face_mesh"] = orig.copy().translate((500.0, 0.0, 0.0), inplace=False)
        r = pruefe_modell(w)
        hit = [i for i in r if i["title"] == "Randbedingung außerhalb des Netzes"]
        check("Preflight: Last außerhalb des Netzes → Warnung mit bc_key", len(hit) == 1 and hit[0]["bc_key"] == key, titles(r))
        bc["face_mesh"] = orig
        # Re fehlt
        w.material.pop("Re", None)
        w.part_materials = {}
        r = pruefe_modell(w)
        check("Preflight: fehlende Re → Hinweis", any(i["title"] == "Keine Streckgrenze hinterlegt" and i["level"] == "hinweis" for i in r))
        w.material["Re"] = 250.0
        check("Preflight: mit Re kein Hinweis", "Keine Streckgrenze hinterlegt" not in titles(pruefe_modell(w)))
        # Format der Einträge
        r = pruefe_modell(w)
        check("Preflight: Einträge {level,title,text,bc_key}",
              all(set(i) == {"level", "title", "text", "bc_key"} and i["level"] in ("fehler", "warnung", "hinweis") for i in r), r[:1])
        # leeres Bauteil: Netz mit empty_parts-Markierung
        vox_m = w.actors["voxel"][0].mapper.GetInput()
        vox_m.field_data["empty_parts"] = np.array([1], dtype=np.int32)
        t = titles(pruefe_modell(w))
        check("Preflight: field_data empty_parts → „Bauteil ohne Voxel“", "Bauteil ohne Voxel" in t, t)
        del vox_m.field_data["empty_parts"]
        # nur lesend
        n_bc, n_ct = len(w.bcs), len(w.contacts)
        pruefe_modell(w)
        check("Preflight: ändert das Modell nicht", len(w.bcs) == n_bc and len(w.contacts) == n_ct)
        # ------------------------------------------------ 4) Reicht der PC? Geschätzte Rechendauer (V3b)
        from src.ui import resources as R
        os.environ["FEM_RECHENZEITEN"] = os.path.join(work, "rechenzeiten.json")
        n_vox = w.actors["voxel"][0].mapper.GetInput().n_cells
        w.contacts = []
        r = pruefe_modell(w)
        d = [i for i in r if i["title"] == "Geschätzte Rechendauer"]
        check("Dauer: Hinweis „Geschätzte Rechendauer“ mit „ca.“ und Erfahrungswert", len(d) == 1 and d[0]["level"] == "hinweis"
              and "ca. " in d[0]["text"] and "noch keine Rechnung" in d[0]["text"], d[:1])
        check("Dauer: reales Netz auf dieser Maschine ohne Speicher-Fehler/-Warnung",
              not any(i["title"].startswith(("GPU-Speicher reicht", "GPU-Speicher knapp", "Arbeitsspeicher", "Keine CUDA")) for i in r),
              titles(r))
        # Modell gegen die Messungen (tests/messung_grundlast.py, RTX 3070 Laptop): ±25 %
        for nm_, n_, lf_, ct_, soll in (("4,39 Mio. ohne Kontakt", 4.394e6, 1, [], 13.1), ("1,73 Mio. verbunden", 1.728e6, 1, ["bonded"], 12.5),
                                        ("1,73 Mio. reibungsfrei", 1.728e6, 1, ["frictionless"], 15.0),
                                        ("5,83 Mio. reibungsfrei", 5.832e6, 1, ["frictionless"], 45.6), ("1,02 Mio. ohne Kontakt", 1.024e6, 1, [], 4.5)):
            m_ = R.zeit_modell(n_, lf_, ct_)
            check(f"Dauer: Modell {nm_} ≈ gemessen {soll} s (±25 %)", abs(m_ / soll - 1) < 0.25, f"{m_:.1f} s")
        check("Dauer: mehr Lastfälle, Kontakt und Voxel dauern länger",
              R.zeit_modell(1e6, 2) > R.zeit_modell(1e6, 1) and R.zeit_modell(1e6, 1, ["frictionless"]) > R.zeit_modell(1e6, 1)
              and R.zeit_modell(2e6) > R.zeit_modell(1e6) and R.zeit_modell(1e6, 3) < 3 * R.zeit_modell(1e6, 1))
        # Ausgleich: frühere Rechnungen dieser Maschine (hier doppelt so langsam wie das Modell)
        zf = os.environ["FEM_RECHENZEITEN"]
        check("Dauer: ohne Datei Faktor 1", R.zeit_ausgleich("TestGPU") == (1.0, 0))
        for n_ in (5e5, 1e6, 2e6):
            R.zeit_merken(n_, 2.0 * R.zeit_modell(n_), 1, [], "TestGPU")
        f_, k_ = R.zeit_ausgleich("TestGPU")
        check("Dauer: Ausgleich aus 3 früheren Rechnungen ≈ 2", k_ == 3 and abs(f_ - 2.0) < 0.01, (f_, k_))
        check("Dauer: Schätzung = Modell × Ausgleich", abs(R.zeit_schaetzen(3e6, 1, [], "TestGPU")["t"] - 2.0 * R.zeit_modell(3e6)) < 0.05)
        check("Dauer: Zeiten eines anderen Geräts gleichen nicht aus", R.zeit_ausgleich("andereGPU") == (1.0, 0))
        tx = R.zeit_text(1e6, 2, ["bonded"], "TestGPU")
        check("Dauer: Textbausteine", "nach 3 früheren Rechnungen" in tx and "2 Lastfälle" in tx and "1 Kontakt" in tx, tx)
        check("Dauer: Statuszeile-Funktion", R.statuszeile_schaetzung(1e6, 1, [], "TestGPU").startswith("Geschätzte Rechendauer ca. ")
              and R.statuszeile_schaetzung(0) == "")
        R.zeit_merken(1e6, 1e5, 1, [], "TestGPU")
        check("Dauer: Ausreißer wird begrenzt (Faktor ≤ 3)", R.zeit_ausgleich("TestGPU")[0] <= 3.0)
        with open(zf, "w") as fh_:
            fh_.write("{kaputt")
        check("Dauer: kaputte Datei → Faktor 1, kein Absturz", R.zeit_ausgleich("TestGPU") == (1.0, 0))
        os.remove(zf)
        check("Dauer: Speichern ignoriert unsinnige Werte", not R.zeit_merken(0, 5) and not R.zeit_merken(1e6, -1) and not os.path.exists(zf))
        # Speicherbedarf gegen die Messungen: nicht darunter, höchstens +15 % darüber
        for nm_, n_, ct_, gem in (("Referenzmodell 2,6 Mio.", 2.6e6, False, 1663), ("13,09 Mio.", 13.09e6, False, 7383),
                                  ("Kontakt 5,83 Mio.", 5.832e6, True, 3368)):
            b_ = R.gpu_bedarf(n_, ct_) / 2 ** 20
            check(f"Speicher: Bedarf {nm_} nicht unter Messung, höchstens +15 %", gem <= b_ <= 1.15 * gem, f"{b_:.0f} MB gegen {gem} MB")
        # Prüfung mit vorgetäuschter Hardware (die Prüfung liest R.gpu_status/R.ram_status zur Laufzeit)
        orig_gpu, orig_ram = R.gpu_status, R.ram_status
        need = R.gpu_bedarf(n_vox)
        GB = 2 ** 30
        try:
            R.gpu_status = lambda device="cuda:0": (True, int(0.5 * need), int(2 * need), "TestKarte")
            r = pruefe_modell(w)
            e_ = [i for i in r if i["title"] == "GPU-Speicher reicht nicht"]
            check("Speicher: Netz größer als freier GPU-Speicher → Fehler mit Zahlen", len(e_) == 1 and e_[0]["level"] == "fehler"
                  and "GB" in e_[0]["text"] and "Voxel" in e_[0]["text"] and "TestKarte" in e_[0]["text"], e_[:1])
            R.gpu_status = lambda device="cuda:0": (True, int(need / 0.9), int(2 * need), "TestKarte")
            t_ = [(i["title"], i["level"]) for i in pruefe_modell(w)]
            check("Speicher: 90 % des freien Speichers → Warnung „GPU-Speicher knapp“", ("GPU-Speicher knapp", "warnung") in t_, t_)
            R.gpu_status = lambda device="cuda:0": (True, int(need / 0.7), int(2 * need), "TestKarte")
            t_ = [(i["title"], i["level"]) for i in pruefe_modell(w)]
            check("Speicher: 70 % → Hinweis „fast voll“", ("GPU-Speicher fast voll", "hinweis") in t_, t_)
            R.gpu_status = lambda device="cuda:0": (True, int(10 * need), int(10 * need), "TestKarte")
            t_ = titles(pruefe_modell(w))
            check("Speicher: reichlich frei → keine Speichermeldung", not any(x.startswith("GPU-Speicher") for x in t_), t_)
            R.gpu_status = lambda device="cuda:0": (False, 0, 0, "")
            t_ = [(i["title"], i["level"]) for i in pruefe_modell(w)]
            check("CUDA fehlt → Fehler „Keine CUDA-Grafikkarte“", ("Keine CUDA-Grafikkarte", "fehler") in t_, t_)
            R.gpu_status = lambda device="cuda:0": (None, 0, 0, "")
            check("GPU nicht abfragbar → keine Speichermeldung, kein Absturz",
                  not any(x.startswith(("GPU-Speicher", "Keine CUDA")) for x in titles(pruefe_modell(w))))
            R.gpu_status = orig_gpu
            R.ram_status = lambda: (int(0.5 * R.ram_bedarf(n_vox)), 16 * GB)
            e_ = [i for i in pruefe_modell(w) if i["title"] == "Arbeitsspeicher reicht nicht"]
            check("Arbeitsspeicher: Bedarf über frei → Fehler mit Zahlen", len(e_) == 1 and e_[0]["level"] == "fehler" and "GB" in e_[0]["text"], e_[:1])
            R.ram_status = lambda: (int(R.ram_bedarf(n_vox) / 0.9), 16 * GB)
            check("Arbeitsspeicher: 90 % → Warnung", "Arbeitsspeicher knapp" in titles(pruefe_modell(w)))
            R.ram_status = lambda: (int(100 * R.ram_bedarf(n_vox)), 16 * GB)
            check("Arbeitsspeicher: reichlich → nichts", not any(x.startswith("Arbeitsspeicher") for x in titles(pruefe_modell(w))))
            # sehr langes Rechnen → Warnung statt Hinweis
            z0 = R.ZEIT_JE_VOXEL
            R.ZEIT_JE_VOXEL = 1800.0 / max(n_vox, 1) * 2
            t_ = [(i["title"], i["level"]) for i in pruefe_modell(w)]
            R.ZEIT_JE_VOXEL = z0
            check("Dauer: über 30 min → Warnung „Lange Rechendauer“", ("Lange Rechendauer", "warnung") in t_, t_)
        finally:
            R.gpu_status, R.ram_status = orig_gpu, orig_ram
        n_bc, n_ct = len(w.bcs), len(w.contacts)
        pruefe_modell(w)
        check("Preflight: ändert das Modell auch mit Ressourcenprüfung nicht", len(w.bcs) == n_bc and len(w.contacts) == n_ct)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\nGESAMT:", "BESTANDEN" if ok else "FEHLER", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
