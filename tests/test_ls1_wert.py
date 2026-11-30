# testart: gpu
"""LS1 (Runde P, Befund N1): Angezeigter Wert = gerechneter Wert bei Lastschritten (offscreen, wie test_rueckgaengig).
Je Lastart (Kraft Normal, Druck, Drehmoment, Verschiebung Normal, Verschiebung Vektor, Temperatur; Schraube hat keinen
Faktor): Faktor 1,1 im Lastschrittfenster, ein Schritt → Wert wird in bc["value"] übernommen (Baum, Eigenschaftsfeld,
Lastschrittfenster zeigen dieselbe Zahl, Faktor 1). Umgekehrt: Wert im Eigenschaftsfeld ändern → Lastschrittfenster zeigt ihn.
Rückgängig bucht eine Änderung. Mehrere Schritte: Baum zeigt Endwert „(n Schritte)“. Solver: −5 mm × 1,1 = −5,5 mm am
Lastort (Rechnung, ca. 10 s).
Aufruf: venv/Scripts/python.exe tests/test_ls1_wert.py"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtWidgets import QApplication, QMessageBox

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def main():
    app = QApplication(sys.argv)
    import src.main as M
    import gui_like as G
    from build123d import Box, Align
    from src.bc_arten import mit_einzelfaktor
    from src.fenster.hilfen import bc_anzeige
    from src.fenster.lastschritte import LastschrittDialog, ist_vektor_zeile, vektor_text, wert_text
    from src.geometry.importer import face_to_polydata

    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    import tempfile
    from build123d import export_step
    step = os.path.join(tempfile.mkdtemp(prefix="fem_ls1_"), "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.on_import_cad(step)

    def ent(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    fl = {n: next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
                  and abs(getattr(f.center(), "XYZ"[a]) - v) < 1e-6) for n, (a, v) in
          {"x0": (0, 0.0), "x1": (0, 200.0), "y0": (1, 0.0), "z1": (2, 20.0)}.items()}
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(fl["x0"])])
    lasten = [  # (Name, Typ, Untertyp, Wert, Fläche, Faktorquelle)
        ("Kraft Normal", "force", "Kraft Normal (N)", 100.0, "x1"),
        ("Druck", "force", "Druck (MPa)", 2.0, "y0"),
        ("Drehmoment", "force", "Drehmoment Vektor (Nm)", [0.0, 0.0, 50.0], "z1"),
        ("Verschiebung Normal", "displacement", "Verschiebung Normal (mm)", -5.0, "x1"),
        ("Verschiebung Vektor", "displacement", "Verschiebung Vektor (mm)", [0.0, 0.0, -5.0], "x1"),
    ]
    keys = {}
    for name, typ, sub, wert, f in lasten:
        n0 = len(w.bcs)
        w._apply_bc_to_selection(typ, sub, wert, str(wert), override_faces=[ent(fl[f])])
        keys[name] = w.bcs[-1]["key"]
        check(f"{name}: angelegt", len(w.bcs) == n0 + 1)
    w.setze_bauteil_temperatur(0, 40.0)
    keys["Temperatur"] = next(b["key"] for b in w.bcs if b["type"] == "temperature")

    def bc_von(key):
        return next(b for b in w.bcs if b["key"] == key)

    def baumtext(key):
        for r in range(w.setup_model.rowCount()):
            it = w.setup_model.item(r, 0)
            if it.data() == key:
                return it.text()

    def skal(v, f):
        return [None if c is None else c * f for c in v] if isinstance(v, list) else v * f

    # ---- 1 Schritt: Faktor 1,1 → Wert übernommen, Faktor 1
    for name in keys:
        b = bc_von(keys[name])
        basis = list(b["value"]) if isinstance(b["value"], list) else b["value"]
        n_undo = len(w._ru_undo)
        w.setze_lastschritte(keys[name], schritte={"1": 1.1})
        app.processEvents()
        b = bc_von(keys[name])
        soll = skal(basis, 1.1)
        gleich = np.allclose(np.array(b["value"], dtype=float), np.array(soll, dtype=float), rtol=1e-12)
        check(f"{name}: Wert = Basis × 1,1 übernommen", gleich and "schritte" not in b, f"{b['value']} (Soll {soll}), schritte {b.get('schritte')}")
        check(f"{name}: Rechnung bekommt denselben Wert (kein Faktor mehr)", mit_einzelfaktor(b) is b)
        txt = baumtext(keys[name]) or ""
        zahl = (f"{float(np.array(soll, dtype=float).ravel()[-1] if isinstance(soll, list) else soll):g}").replace(".", ",")
        if not ist_vektor_zeile(b):
            check(f"{name}: Baumzeile zeigt den Wert", zahl in txt.replace("−", "-"), txt)      # RR3: Dezimalkomma seit UB3
        # Lastschrittfenster zeigt ebenfalls diesen Wert
        zeilen = w._schritt_zeilen()
        dlg = LastschrittDialog(w, zeilen, w)
        i = next(j for j, (_, bb, _) in enumerate(zeilen) if bb.get("key") == keys[name])
        ztxt = dlg.tabelle.item(i, 1).text().replace("−", "-")
        check(f"{name}: Lastschrittfenster zeigt den Wert", zahl in ztxt, ztxt)
        dlg.deleteLater()
        check(f"{name}: Rückgängig-Eintrag genau einer", len(w._ru_undo) == n_undo + 1, f"{len(w._ru_undo) - n_undo}")
        w.ru_rueckgaengig()
        app.processEvents()
        b = bc_von(keys[name])
        check(f"{name}: Rückgängig stellt Basiswert und Faktor her",
              np.allclose(np.array(b["value"], dtype=float), np.array(basis, dtype=float)) and "schritte" not in b,
              f"{b['value']} {b.get('schritte')}")

    # ---- Umgekehrt: Wert im Eigenschaftsfeld ändern → Lastschrittfenster zeigt den neuen Wert
    k = keys["Verschiebung Normal"]
    b = bc_von(k)
    w._apply_bc_to_selection(b["type"], b["subtype"], -7.0, "-7", override_faces=[ent(fl["x1"])], existing_key=k)
    zeilen = w._schritt_zeilen()
    dlg = LastschrittDialog(w, zeilen, w)
    i = next(j for j, (_, bb, _) in enumerate(zeilen) if bb.get("key") == k)
    check("Eigenschaftsfeld −7 → Lastschrittfenster zeigt −7 mm", dlg.tabelle.item(i, 1).text().replace("−", "-").startswith("-7 "),
          dlg.tabelle.item(i, 1).text())
    dlg.deleteLater()

    # ---- Mehrere Schritte: Baum zeigt Endwert mit „(n Schritte)“, Wert im Eigenschaftsfeld bleibt die Basis × Faktor des Endes
    k = keys["Kraft Normal"]
    w.setze_lastschritte(k, schritte={"1": 0.5, "2": 1.0})
    txt = baumtext(k).replace("−", "-")
    check("2 Schritte, Endfaktor 1: Baum zeigt Endwert und „(2 Schritte)“", "100" in txt and "(2 Schritte)" in txt, txt)
    w.setze_lastschritte(k, schritte={"1": 0.5, "2": 1.2})
    txt = baumtext(k).replace("−", "-")
    check("2 Schritte, Endfaktor 1,2: Baum zeigt 120 N (gerechneter Endwert)", "120" in txt and "(2 Schritte)" in txt, txt)
    check("Bearbeiten im Eigenschaftsfeld behält die Schritt-Angaben",
          (lambda: (w._apply_bc_to_selection("force", "Kraft Normal (N)", 100.0, "100", override_faces=[ent(fl["x1"])], existing_key=k),
                    bc_von(k).get("schritte") == {"1": 0.5, "2": 1.2})[1])(), str(bc_von(k).get("schritte")))
    w.setze_lastschritte(k, schritte=None)

    # ---- Rechnung: −5 mm mit Faktor 1,1 (alter Weg ohne Einrechnen) und eingerechnet −5,5 mm, Verschiebung am Lastort
    parts = G.import_shapes([Box(200, 20, 20, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 100)
    lager = G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(0, 0.0)))

    def last(wert, extra):
        return G.bc("displacement", "Verschiebung Vektor (mm)", [0.0, 0.0, wert], G.faces(parts, G.plane_at(0, 200.0))) | extra

    def uz(b):
        r = G.solve(parts, vox, pitch, [lager, b])
        return float(np.asarray(r["displacements"]).reshape(-1, 3)[:, 2].min())
    u_tab = uz(last(-5.0, {"schritte": {"1": 1.1}}))
    u_dir = uz(last(-5.5, {}))
    u_bas = uz(last(-5.0, {}))
    check("Rechnung: Basis −5 mit Faktor 1,1 (Tabelle, N = 1) = −5,5 direkt", abs(u_tab - u_dir) < 1e-6 and abs(u_tab) > abs(u_bas) + 0.4,
          f"Tabelle {u_tab:.5f}, direkt {u_dir:.5f}, ohne Faktor {u_bas:.5f} mm")
    check("Rechnung: Verschiebung am Lastort ≈ −5,5 mm (1 %)", abs(u_dir / -5.5 - 1) < 0.01, f"{u_dir:.4f} mm")

    print("\nGESAMT: " + ("ALLE PASS" if ok else "FEHLER"), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
