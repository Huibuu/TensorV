# testart: gpu
"""KR4: Kontakt-Reste aus GW2 (Doku 33 „## KR4“, Doku 42).

Rechnung wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve bzw. on_solve_praezise, Startfrage
„Ja, 5 Zwischenschritte“). Die Modelle erzeugt der Test selbst (build123d, keine fremden Geometrien):
  R  Rapid – Bauteil am Fernpunkt mit freier Richtung, nur über Kontakt MIT Anfangsspiel gehalten (vorher Abbruch „in den
     freien Richtungen hält nichts …“), Sollwerte aus der Handrechnung (Doku 33 „GW2 Teil 13“), Rapid ±5 %:
       WB0  Welle (r 10) dreht 3° in Buchse (Spiel 0,05), Querkraft 1 000 N, reibungsfrei: Moment an Welle und Buchse ≈ 0
       WB2  wie WB0, μ 0,2: M = μ·F·r = 2,0 Nm (Welle), Buchse dasselbe
       K0   Kolben (r 10, Spiel 0,05) 2 mm verschoben, Querkraft 500 N, reibungsfrei: Axialkraft ≈ 0
       K2   wie K0, μ 0,2: Axialkraft μ·F = 100 N
       ZW   Zahnwelle 6 Zähne, Flankenspiel 0,05, Drehmoment 20 Nm, φz frei: Σ M an der Nabe = 20 Nm
  E  Exact (±2 %): WB2, K2, ZW.
  F  Kontaktfläche fehlt: Klotz gleitet 3 mm gegen eine Wand des Grundkörpers, die nicht im Kontakt ist → Abbruch mit
     Teilergebnis und Meldung „Kontaktfläche fehlt … in den Kontakt aufnehmen“ (vorher: Durchdringung ohne Meldung).
Aufruf: venv\\Scripts\\python.exe tests\\test_kr4.py [R|E|F]   (ohne Angabe alle Abschnitte, je ein eigener Prozess)
Dauer: R ~8 min, E ~10 min, F ~1 min (RTX 3070 Laptop, Exact CPU).
"""
import json
import math
import os
import re
import sys
import time
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
ERG = []
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


# ------------------------------------------------------------------------------------------------ Modelle (eigene Erzeugung)
def _flaechen(stp):
    from tests.gui_like import face_hash
    from src.geometry.importer import load_step_parts
    out = []
    for i, p in enumerate(load_step_parts(stp)):
        for f in p["shape"].faces():
            c = f.center()
            out.append(dict(teil=i, typ=str(f.geom_type).split(".")[-1], flaeche=f.area, x=c.X, y=c.Y, z=c.Z,
                            r=getattr(f, "radius", None), n=f.normal_at(c) if str(f.geom_type).endswith("PLANE") else None,
                            hash=face_hash(f)))
    return out


def _projekt(ordner, name, teile, bcs, kontakte):
    from src.materials import standard_werkstoff
    stahl = standard_werkstoff()
    for i, b in enumerate(bcs):
        b["key"] = f"bc_{i + 1}_{b['hashes'][0]}"
        b.setdefault("active", True)
        b.setdefault("display", b.get("subtype"))
    d = {
        "projekt_format": 2, "programm_version": "5.3.96", "cad_path": f"{name}_model.stp",
        "material": stahl, "material_units": "MPa", "units": {"laenge": "mm", "kraft": "N", "spannung": "MPa", "moment": "Nm"},
        "cut_cells": True, "res_preset_index": 2, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
        "bcs": bcs, "load_case_names": {}, "part_materials": {str(i): dict(stahl) for i in range(len(teile))},
        "part_colors": {}, "part_names": teile, "contacts": kontakte, "geloeschte_kontakte": [],
        "views": [], "konvergenzstudien": [], "pfade": [],
        "praezise": {"feinheit": "Grob", "aus_voxel": False, "stufe": 3, "fhg_max": 300000, "grosse_verformung": False,
                     "inkremente": "schrittende", "ein_schritt": False, "threads": 3},
    }
    pj = os.path.join(ordner, f"{name}.json")
    with open(pj, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=2, ensure_ascii=False)
    return pj


FERN = "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)"


def _fern(hashes, teil, punkt, gesperrt, wert):
    return {"type": "support", "art": "fernpunkt", "subtype": FERN, "value": "", "hashes": hashes,
            "face_parts": [teil] * len(hashes), "hinge_point": list(punkt), "rp_gesperrt": gesperrt, "rp_wert": wert,
            "rp_kopplung": "starr", "torque_center": list(punkt)}


def _fest(hashes, teil):
    return {"type": "support", "art": "fest", "subtype": "Fest (XYZ gesperrt)", "value": "", "hashes": hashes,
            "face_parts": [teil] * len(hashes)}


def welle_buchse(work, mu):
    """Welle r 10 (z 0…40) in Buchse r_i 10,05 / r_a 16 (z 10…30); φz = 3° vorgegeben, u_y frei, F_y = −1 000 N."""
    from build123d import Compound, Cylinder, Pos, export_step
    name = f"WB{int(round(mu * 10))}"
    o = os.path.join(work, name)
    os.makedirs(o, exist_ok=True)
    w_, b_ = Pos(0, 0, 20) * Cylinder(10.0, 40.0), Pos(0, 0, 20) * (Cylinder(16.0, 20.0) - Cylinder(10.05, 20.0))
    stp = os.path.join(o, f"{name}_model.stp")
    export_step(Compound(children=[w_, b_]), stp)
    fl = _flaechen(stp)
    h = lambda sel: [f["hash"] for f in fl if sel(f)]                                     # noqa: E731
    stirn = h(lambda f: f["teil"] == 0 and f["typ"] == "PLANE")
    bcs = [_fern(stirn, 0, (0, 0, 20), [True, False, True, True, True, True], [0, 0, 0, 0, 0, math.radians(3.0)]),
           _fest(h(lambda f: f["teil"] == 1 and f["typ"] == "CYLINDER" and abs((f["r"] or 0) - 16.0) < 1e-3), 1),
           {"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)", "value": [0.0, -1000.0, 0.0], "hashes": stirn,
            "face_parts": [0] * len(stirn)}]
    k = [{"part_a": 0, "part_b": 1, "type": "frictional" if mu > 0 else "frictionless", "mu": mu, "search": 0.5,
          "close_gap": 0.0, "faces_a": h(lambda f: f["teil"] == 0 and f["typ"] == "CYLINDER"),
          "faces_b": h(lambda f: f["teil"] == 1 and f["typ"] == "CYLINDER" and abs((f["r"] or 0) - 10.05) < 1e-3)}]
    return _projekt(o, name, ["Welle", "Buchse"], bcs, k)


def kolben(work, mu):
    """Kolben r 10 (z 5…20) im Rohr r_i 10,05 / r_a 15; u_z = 2 mm vorgegeben, u_y frei, F_y = −500 N."""
    from build123d import Compound, Cylinder, Pos, export_step
    name = f"K{int(round(mu * 10))}"
    o = os.path.join(work, name)
    os.makedirs(o, exist_ok=True)
    k_, r_ = Pos(0, 0, 12.5) * Cylinder(10.0, 15.0), Pos(0, 0, 20) * (Cylinder(15.0, 40.0) - Cylinder(10.05, 40.0))
    stp = os.path.join(o, f"{name}_model.stp")
    export_step(Compound(children=[k_, r_]), stp)
    fl = _flaechen(stp)
    h = lambda sel: [f["hash"] for f in fl if sel(f)]                                     # noqa: E731
    stirn = h(lambda f: f["teil"] == 0 and f["typ"] == "PLANE")
    bcs = [_fern(stirn, 0, (0, 0, 12.5), [True, False, True, True, True, True], [0, 0, 2.0, 0, 0, 0]),
           _fest(h(lambda f: f["teil"] == 1 and f["typ"] == "CYLINDER" and abs((f["r"] or 0) - 15.0) < 1e-3), 1),
           {"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)", "value": [0.0, -500.0, 0.0], "hashes": stirn,
            "face_parts": [0] * len(stirn)}]
    k = [{"part_a": 0, "part_b": 1, "type": "frictional" if mu > 0 else "frictionless", "mu": mu, "search": 0.5,
          "close_gap": 0.0, "faces_a": h(lambda f: f["teil"] == 0 and f["typ"] == "CYLINDER"),
          "faces_b": h(lambda f: f["teil"] == 1 and f["typ"] == "CYLINDER" and abs((f["r"] or 0) - 10.05) < 1e-3)}]
    return _projekt(o, name, ["Kolben", "Rohr"], bcs, k)


def zahnwelle(work):
    """Zahnwelle (Kern r 8, 6 Zähne Breite 3 bis r 10, z 0…20) in Nabe (r_i 8,05, r_a 16, Nuten 3,10 = Flankenspiel 0,05);
    Fernpunkt alles gesperrt außer φz, Drehmoment 20 Nm; je Zahn ein reibungsfreier Kontakt (beide Flanken)."""
    from build123d import Box, Compound, Cylinder, Pos, Rot, export_step
    o = os.path.join(work, "ZW")
    os.makedirs(o, exist_ok=True)

    def zahn(b, r0, r1, k):
        return Rot(0, 0, 60.0 * k) * Pos(0.5 * (r0 + r1), 0, 10.0) * Box(r1 - r0, b, 20.0)
    w_ = Pos(0, 0, 10) * Cylinder(8.0, 20.0)
    n_ = Pos(0, 0, 10) * (Cylinder(16.0, 20.0) - Cylinder(8.05, 20.0))
    for k in range(6):
        w_ = w_ + zahn(3.0, 7.9, 10.0, k)
        n_ = n_ - zahn(3.1, 7.85, 10.05, k)
    stp = os.path.join(o, "ZW_model.stp")
    export_step(Compound(children=[w_, n_]), stp)
    fl = _flaechen(stp)
    h = lambda sel: [f["hash"] for f in fl if sel(f)]                                     # noqa: E731
    stirn_ = lambda f: f["typ"] == "PLANE" and (abs(f["z"]) < 1e-6 or abs(f["z"] - 20.0) < 1e-6)   # noqa: E731
    flanke = lambda f: f["typ"] == "PLANE" and not stirn_(f) and 8.0 < math.hypot(f["x"], f["y"]) < 10.2  # noqa: E731
    nr = lambda f: int(round((math.degrees(math.atan2(f["y"], f["x"])) % 360.0) / 60.0)) % 6          # noqa: E731
    stirn = h(lambda f: f["teil"] == 0 and stirn_(f))
    bcs = [_fern(stirn, 0, (0, 0, 10), [True, True, True, True, True, False], [0, 0, 0, 0, 0, 0]),
           _fest(h(lambda f: f["teil"] == 1 and f["typ"] == "CYLINDER" and abs((f["r"] or 0) - 16.0) < 1e-3), 1),
           {"type": "force", "subtype": "Drehmoment Vektor (Nm)", "value": [0.0, 0.0, 20.0], "hashes": stirn,
            "face_parts": [0] * len(stirn), "torque_center": [0.0, 0.0, 10.0]}]
    k = [{"part_a": 0, "part_b": 1, "type": "frictionless", "mu": 0.0, "search": 0.3, "close_gap": 0.0,
          "faces_a": h(lambda f, _k=z: f["teil"] == 0 and flanke(f) and nr(f) == _k),
          "faces_b": h(lambda f, _k=z: f["teil"] == 1 and flanke(f) and nr(f) == _k)} for z in range(6)]
    return _projekt(o, "ZW", ["Zahnwelle", "Nabe"], bcs, k)


def klotz_wand(work):
    """Grundkörper 20×10×2 (z −2…0) mit Wand x 5…7 bis z 3; Klotz x −3…3, y −3…3, z 0,05…2,05 (Spalt 0,05); Klotz um 3 mm in +x
    verschoben (Fernpunkt, alles vorgegeben). Kontakt NUR Klotz-Unterseite ↔ Oberseite des Grundkörpers – die Wand fehlt.
    Nach 2 mm trifft der Klotz die Wand und dringt ohne Kontaktfläche ein."""
    from build123d import Box, Compound, Pos, export_step
    o = os.path.join(work, "KW")
    os.makedirs(o, exist_ok=True)
    g_ = Pos(0, 0, -1) * Box(20.0, 10.0, 2.0) + Pos(6, 0, 1.5) * Box(2.0, 10.0, 3.0)
    k_ = Pos(0, 0, 1.05) * Box(6.0, 6.0, 2.0)          # 0,05 mm über der Grundplatte (Kontakt offen)
    stp = os.path.join(o, "KW_model.stp")
    export_step(Compound(children=[k_, g_]), stp)
    fl = _flaechen(stp)
    h = lambda sel: [f["hash"] for f in fl if sel(f)]                                     # noqa: E731
    oben = lambda f: f["typ"] == "PLANE" and abs(f["z"]) < 1e-6 and f["n"] is not None and f["n"].Z > 0.9   # noqa: E731
    unten = lambda f: f["typ"] == "PLANE" and abs(f["z"] - 0.05) < 1e-6 and f["n"] is not None and f["n"].Z < -0.9  # noqa: E731
    bcs = [_fern(h(lambda f: f["teil"] == 0 and f["typ"] == "PLANE" and abs(f["z"] - 2.05) < 1e-6), 0, (0, 0, 2.05),
                 [True] * 6, [3.0, 0, 0, 0, 0, 0]),
           _fest(h(lambda f: f["teil"] == 1 and f["typ"] == "PLANE" and abs(f["z"] + 2.0) < 1e-6), 1)]
    k = [{"part_a": 0, "part_b": 1, "type": "frictionless", "mu": 0.0, "search": 0.5, "close_gap": 0.0,
          "faces_a": h(lambda f: f["teil"] == 0 and unten(f)), "faces_b": h(lambda f: f["teil"] == 1 and oben(f))}]
    return _projekt(o, "KW", ["Klotz", "Grundkörper"], bcs, k)


# ------------------------------------------------------------------------------------------------ Rechnen wie im Programm
def _fenster():
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QSettings
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    meld = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1] if len(a) > 1 else "",
                                                                                   str(a[2]) if len(a) > 2 else ""))))
    _ini = QSettings(os.path.join(tempfile.mkdtemp(prefix="kr4_ini_"), "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: _ini)
    return app, M, meld


def rapid(pj, zs=5):
    app, M, meld = _fenster()
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(pj)
    app.processEvents()
    if zs:                                            # Startfrage „Ja, 5 Zwischenschritte“ (offscreen keine Frage)
        w.zwischenschritte_rechnen, w.zwischenschritte_anzahl = True, zs
    t0 = time.perf_counter()
    w.computed_results = None
    w.on_solve()
    return w, w.computed_results or {}, time.perf_counter() - t0, meld


def lager(res, subtyp):
    """Kraft (N) und Moment um die z-Achse durch (0, 0) (Nm) des Lagers (Reaktion auf das Bauteil). subtyp „Fernpunkt“ =
    Lager 1 (bc_1_…), „Fest“ = Lager 2 (bc_2_…) – in Rapid und Exact gleich (Schlüssel aus _projekt)."""
    import numpy as np
    k_ = "bc_1_" if subtyp == "Fernpunkt" else "bc_2_"
    for sr in res.get("support_reactions") or []:
        if str(sr.get("key", "")).startswith(k_):
            F, M = np.asarray(sr["force"], dtype=float), np.asarray(sr["moment"], dtype=float)
            c = np.asarray(sr.get("center", sr.get("bezug", np.zeros(3))), dtype=float)
            return F, (M[2] + c[0] * F[1] - c[1] * F[0]) / 1000.0
    return np.full(3, np.nan), float("nan")


def bild(w, name, titel, vmax):
    """Von-Mises-Schnitt z = Mitte durch das Voxelnetz (Skala 0 … vmax MPa) nach screenshots/ergebnisse/KR4_<name>.png."""
    try:
        import numpy as np
        import pyvista as pv
        g = pv.wrap(w.actors["voxel"][0].mapper.GetInput()).copy()
        vm = np.asarray((w.computed_results or {}).get("stress_vm"), dtype=float)
        if len(vm) == g.n_points:
            g.point_data["Von-Mises"] = vm
        else:
            g.cell_data["Von-Mises"] = vm
        s = g.slice(normal="z", origin=g.center)
        pl = pv.Plotter(off_screen=True, window_size=(1000, 800))
        pl.add_mesh(s, scalars="Von-Mises", clim=(0.0, vmax), cmap="turbo",
                    scalar_bar_args={"title": "Von-Mises (MPa)", "n_labels": 5, "color": "black"})
        pl.set_background("white")
        pl.add_text(titel, font_size=10, color="black")
        pl.view_xy()
        os.makedirs(BILDER, exist_ok=True)
        pl.screenshot(os.path.join(BILDER, f"KR4_{name}.png"))
        pl.close()
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print(f"Hinweis: Bild {name} nicht erstellt ({e})", flush=True)


def teil_r():
    import numpy as np
    work = tempfile.mkdtemp(prefix="test_kr4_r_")
    faelle = [("WB0", welle_buchse(work, 0.0)), ("WB2", welle_buchse(work, 0.2)), ("K0", kolben(work, 0.0)),
              ("K2", kolben(work, 0.2)), ("ZW", zahnwelle(work))]
    for name, pj in faelle:
        w, res, dt, meld = rapid(pj)
        fehler = [m for m in meld if m[0] == "critical"]
        print(f"{name}: {dt:.1f} s, Abbruch {res.get('abbruch')}, Meldungen {str(fehler)[:200]}", flush=True)
        check(f"R {name}: rechnet (kein Abbruch „hält nichts“), Kontakt konvergiert",
              bool(res) and not fehler and res.get("abbruch") is None and (res.get("contact") or {}).get("converged"),
              str(fehler)[:160])
        F_f, M_f = lager(res, "Fernpunkt")
        F_b, M_b = lager(res, "Fest")
        print(f"  Fernpunkt F {np.round(F_f, 2)} N, M_z {M_f:.4f} Nm | Fest F {np.round(F_b, 2)} N, M_z {M_b:.4f} Nm", flush=True)
        if name == "WB0":
            check("R WB0 reibungsfrei: Moment an der Welle ≈ 0 (≤ 0,1 Nm = 5 % von μ·F·r bei μ 0,2)", abs(M_f) <= 0.1, f"{M_f:.4f}")
            check("R WB0 reibungsfrei: Moment an der Buchse ≈ 0 (≤ 0,1 Nm)", abs(M_b) <= 0.1, f"{M_b:.4f}")
            check("R WB0: Querkraft an der Buchse 1 000 N (±5 %)", abs(F_b[1] - 1000.0) <= 50.0, f"{F_b[1]:.1f}")
        if name == "WB2":
            check("R WB2 μ 0,2: Moment an der Welle μ·F·r = 2,0 Nm (±5 %)", abs(abs(M_f) - 2.0) <= 0.1, f"{M_f:.4f}")
            check("R WB2 μ 0,2: Moment an der Buchse 2,0 Nm (±5 %)", abs(abs(M_b) - 2.0) <= 0.1, f"{M_b:.4f}")
        if name == "K0":
            check("R K0 reibungsfrei: Axialkraft ≈ 0 (≤ 5 N = 5 % von μ·F bei μ 0,2)", abs(F_b[2]) <= 5.0, f"{F_b[2]:.2f}")
        if name == "K2":
            check("R K2 μ 0,2: Axialkraft μ·F = 100 N (±5 %)", abs(abs(F_b[2]) - 100.0) <= 5.0, f"{F_b[2]:.2f}")
        if name == "ZW":
            check("R ZW: Moment an der Nabe Σ M = 20 Nm (±5 %)", abs(abs(M_b) - 20.0) <= 1.0, f"{M_b:.4f}")
        bild(w, f"R_{name}", f"KR4 Rapid {name} ({dt:.0f} s)", {"ZW": 100.0, "K0": 10.0, "K2": 10.0}.get(name, 15.0))
        w.computed_results = None
        w.close()


def teil_f():
    import numpy as np
    work = tempfile.mkdtemp(prefix="test_kr4_f_")
    w, res, dt, meld = rapid(klotz_wand(work), zs=5)
    ab = res.get("abbruch")
    print(f"F: {dt:.1f} s, Abbruch {str(ab)[:300]}", flush=True)
    check("F1 Teilergebnis vorhanden", res.get("displacements") is not None)
    check("F2 vorzeitig beendet mit Anteil und Ort", isinstance(ab, dict) and 0.0 < ab.get("anteil", 0) < 1.0
          and ab.get("ort") is not None, str(ab)[:160])
    txt = str((ab or {}).get("text", ""))
    check("F3 Meldung „Kontaktfläche fehlt“ mit Abhilfe „in den Kontakt aufnehmen“",
          "Kontaktfläche fehlt" in txt and "in den Kontakt aufnehmen" in txt, txt[:200])
    o = np.asarray((ab or {}).get("ort") or [np.nan] * 3)
    check("F4 Ort an der Wand (x 2,5 … 3,5 mm, Klotzvorderseite)", 2.5 <= o[0] <= 3.5, str(np.round(o, 2)))
    check("F5 abgebrochen kurz nach dem Auftreffen (Anteil 0,6 … 0,95)", 0.6 <= (ab or {}).get("anteil", 0) <= 0.95,
          str((ab or {}).get("anteil")))
    kurz, lang = w.konvergenz_meldung()
    check("F6 Meldung im Programm: „vorzeitig beendet“ mit Ursache", "vorzeitig beendet" in kurz and "Kontaktfläche fehlt" in lang,
          kurz)
    bild(w, "F_kontaktflaeche_fehlt", f"KR4 Kontaktfläche fehlt (Abbruch bei {100 * (ab or {}).get('anteil', 0):.0f} %)", 100.0)


SPINDEL = r"<Referenzordner>\GW2_Testfaelle\spindel_gw2\Spindel_moment"


def teil_g():
    """G (Punkt 4): Exact mit Option „alle Inkremente“ an der Spindel Tr 16×4 (Moment −7,5 Nm, Projekt des GW2-Pakets, Kopie):
    Hinweis mit Abhilfe (große Verformung automatisch wurde gemessen und verworfen: 3 298 s, 1 781 N); Axialkraft F = 2π·T/P
    = 11 781 N ±2 % bleibt rot (−6,3 %, Grenze der linearen Rechnung mit Kontakt je Inkrement, Doku 42)."""
    import shutil
    import numpy as np
    if not os.path.isdir(SPINDEL):
        print(f"SKIP G: {SPINDEL} fehlt (Projekt nicht im Repository)", flush=True)
        return
    work = tempfile.mkdtemp(prefix="test_kr4_g_")
    ziel = os.path.join(work, "Spindel_moment")
    shutil.copytree(SPINDEL, ziel)
    pj = os.path.join(ziel, "Spindel_moment.json")
    with open(pj, encoding="utf-8") as f_:
        d = json.load(f_)
    d.setdefault("praezise", {})["inkremente"] = "alle"
    with open(pj, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=2, ensure_ascii=False)
    w, f, dt, meld = exact(pj)
    pe = w.praezise_ergebnis
    hinw = " ".join(list(getattr(pe, "hinweise", []) or []) + list(getattr(pe.lastfall(), "hinweise", []) or [])) if pe else ""
    lr_ = pe.lastfall() if pe else None
    ende_ = (lr_.schritte[-1] if lr_ is not None and getattr(lr_, "schritte", None) else f)     # Ende des letzten Schritts
    print("G: Inkremente", len(getattr(lr_, "inkremente", []) or []), "Schritte", len(getattr(lr_, "schritte", []) or []),
          "Schlüssel", sorted(ende_.keys())[:8] if isinstance(ende_, dict) else type(ende_), flush=True)
    Fz = [abs(float(s_["force"][2])) for s_ in (ende_.get("support_reactions") if isinstance(ende_, dict) else None) or []
          if str(s_.get("key", "")).startswith("bc_")]
    Fz_f = [abs(float(s_["force"][2])) for s_ in f.get("support_reactions") or [] if str(s_.get("key", "")).startswith("bc_")]
    print("G: konvergiert", ende_.get("converged") if isinstance(ende_, dict) else None, "Zeit", ende_.get("zeit") if isinstance(ende_, dict) else None,
          "Inkrement-Zeiten", [round(float(i_.get("zeit", -1)), 3) for i_ in (getattr(lr_, "inkremente", []) or [])], "Hinweise", hinw[-400:], flush=True)
    print("G: Axialkräfte felder", np.round(Fz_f, 1).tolist(), "Schrittende", np.round(Fz, 1).tolist(), flush=True)
    print(f"G: {dt:.1f} s, Axialkräfte {np.round(Fz, 1).tolist()}, Hinweis {hinw[:200]}", flush=True)
    check("G1 Hinweis: aller Inkremente + gleitender Kontakt → Hebelarme näherungsweise, Abhilfe „Zwischenschritte mitrechnen“",
          "aller Inkremente" in hinw and "Zwischenschritte mitrechnen" in hinw, hinw[:160])
    F_ = max(Fz) if Fz else float("nan")
    check("G2 Axialkraft 11 781 N ±2 % (vorher 11 042 N, −6,3 %)", abs(F_ / 11781.0 - 1.0) <= 0.02, f"{F_:.1f} N")
    w.close()


def main(teil):
    if teil == "R":
        teil_r()
    if teil == "F":
        teil_f()
    if teil == "E":
        teil_e()
    if teil == "G":
        teil_g()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


def exact(pj):
    app, M, meld = _fenster()
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(pj)
    app.processEvents()
    t0 = time.perf_counter()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
        if time.perf_counter() - t0 > 3600:
            break
    for _ in range(20):
        app.processEvents()
    pe = w.praezise_ergebnis
    return w, (pe.lastfall().felder if pe is not None else {}), time.perf_counter() - t0, meld


def teil_e():
    """Exact (±2 %): dieselben Modelle wie R, 1 Lastschritt, Feinheit Grob."""
    import numpy as np
    work = tempfile.mkdtemp(prefix="test_kr4_e_")
    for name, pj in (("WB2", welle_buchse(work, 0.2)), ("K2", kolben(work, 0.2)), ("ZW", zahnwelle(work))):
        w, f, dt, meld = exact(pj)
        print(f"E{name}: {dt:.1f} s, Lager {[(s_.get('key', '')[:5], np.round(s_.get('force'), 2).tolist()) for s_ in f.get('support_reactions') or []]}",
              flush=True)
        check(f"E {name}: Exact-Ergebnis vorhanden", bool(f), str([m for m in meld if m[0] == 'critical'])[:160])
        F_f, M_f = lager(f, "Fernpunkt")
        F_b, M_b = lager(f, "Fest")
        print(f"  Fernpunkt F {np.round(F_f, 2)} N, M_z {M_f:.4f} Nm | Fest F {np.round(F_b, 2)} N, M_z {M_b:.4f} Nm", flush=True)
        if name == "WB2":
            check("E WB2 μ 0,2: Moment an der Buchse 2,0 Nm (±2 %)", abs(abs(M_b) - 2.0) <= 0.04, f"{M_b:.4f}")
        if name == "K2":
            check("E K2 μ 0,2: Axialkraft 100 N (±2 %)", abs(abs(F_b[2]) - 100.0) <= 2.0, f"{F_b[2]:.2f}")
        if name == "ZW":
            check("E ZW: Moment an der Nabe 20 Nm (±2 %)", abs(abs(M_b) - 20.0) <= 0.4, f"{M_b:.4f}")
        w.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        code = main(sys.argv[1])
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(code)
    import subprocess
    gesamt, ok_ = 0, 0
    for t_ in ("R", "E", "F", "G"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        gemeldet = False
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "  Fernpunkt")) or re.match(r"^(WB|K|ZW|F|E|G)\w*: ", z_):
                print(z_, flush=True)
            m_ = re.match(r"(\d+)/(\d+) bestanden", z_)
            if m_:
                ok_, gesamt = ok_ + int(m_.group(1)), gesamt + int(m_.group(2))
                gemeldet = True
        if r_.returncode not in (0, 1) and not gemeldet:
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode}", flush=True)
            print(r_.stderr[-1500:], flush=True)
            gesamt += 1
    print(f"\n{ok_}/{gesamt} bestanden")
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(0 if ok_ == gesamt else 1)
