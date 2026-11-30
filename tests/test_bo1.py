# testart: gpu
"""Paket BO1 (Runde P Teil 1e, Doku 59 N25): Boolesche Operation im Fenster „Geometrie anpassen“ – Bauteil A von Bauteil B
abziehen (A bleibt, B bekommt die Aussparung; Doku 18 „Bauteil abziehen“). Aufruf:
    venv\\Scripts\\python.exe tests\\test_bo1.py        (~2–4 min, GPU und CalculiX; Fenster offscreen wie tests/gui_like.py)

  A  Kern (geometry_edit.op_subtract): Volumen gegen Handrechnung, Flächenhistorie (Platte oben/unten bleiben Bild, Seiten
     unverändert, Bohrungswand neu), Randkerbe am Rand, Fehlermeldungen (getrennt, nur Berührung, Platte ganz im Werkzeug).
  B  Fenster: Werkzeug in der Liste, Bolzen von Platte abziehen (Vorschau, Ausführen, Rückgängig), Fehlermeldung ohne Schnitt,
     „von allen anderen“ überspringt Bauteile ohne Schnitt, Übernehmen führt Lager/Last mit und erkennt den neuen Kontakt.
  C  Rechnung: Platte mit Bolzen – durch Abziehen gebohrt gegen von vornherein gebohrt (Rapid und Exact gleich), Rapid gegen
     Exact ≤ 5 %, Zugstab-Handrechnung der Nettoquerschnitt-Spannung.
"""
import math
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def teil_a():
    from build123d import Box, Cylinder, Pos, Align
    from src.geometry import geometry_edit as ge
    A = (Align.MIN, Align.MIN, Align.MIN)
    platte = Box(80, 60, 10, align=A)
    d = tempfile.mkdtemp(prefix="bo1_a_")

    def werkzeug(shape, name):
        p = os.path.join(d, name)
        ge.write_brep(shape.wrapped, p)
        return p
    v0 = 80 * 60 * 10
    sh, mp, ch, v1 = ge.run_operation_full(platte.wrapped, "subtract", {"tool_brep": werkzeug(Pos(40, 30, 5) * Cylinder(4, 30), "b")})
    check("A1 Bolzen Ø8 von Platte: Volumen gleich Platte − π·r²·t (Handrechnung)",
          abs(v1 - (v0 - math.pi * 16 * 10)) < 1e-6 * v0, f"{v1:.3f} gegen {v0 - math.pi * 16 * 10:.3f} mm³")
    alt, neu = ge.ordered_faces(platte.wrapped), ge.ordered_faces(sh)
    check("A2 Flächenhistorie: alle 6 alten Flächen haben ein Bild, neu kommt genau die Bohrungswand",
          all(len(v) == 1 for v in mp.values()) and len(neu) == len(alt) + 1 and len(ch) == 3, f"{mp}, geändert {ch}")
    sh5, mp5, ch5, v5 = ge.run_operation_full(platte.wrapped, "subtract", {"tool_brep": werkzeug(Pos(0, 30, 5) * Cylinder(4, 30), "r")})
    check("A3 Bolzen am Rand: Kerbe (halbes Loch), Volumen stimmt, Stirnfläche in zwei Teile geteilt",
          abs(v5 - (v0 - math.pi * 16 * 10 / 2)) < 1e-6 * v0 and any(len(v) == 2 for v in mp5.values()), f"{v5:.3f}, {mp5}")
    for name, form, text in (("g", Pos(200, 0, 0) * Box(20, 20, 10, align=A), "getrennt"),
                             ("b", Pos(0, 0, 10) * Box(80, 60, 10, align=A), "berührt nur"),
                             ("z", Pos(40, 30, 5) * Box(200, 200, 200), "ganz im Werkzeug")):
        try:
            ge.run_operation_full(platte.wrapped, "subtract", {"tool_brep": werkzeug(form, name)})
            fehler = ""
        except ge.GeometryEditError as e:
            fehler = str(e)
        gut = ("schneiden sich nicht" in fehler) if name != "z" else ("ganze Bauteil" in fehler)
        check(f"A4 Fehlermeldung bei Fall „{text}“ klar und ohne Ergebnis", gut, fehler[:90])


def main():
    teil_a()
    import numpy as np
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.geometry.importer import face_to_polydata
    from build123d import Box, Cylinder, Pos, Align, Compound, export_step
    from src.geometry_edit_dialog import GeometryEditDialog, TOOLS

    meld = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meld.append((_n, a[1:3]))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    A = (Align.MIN, Align.MIN, Align.MIN)
    arbeit = tempfile.mkdtemp(prefix="fem_bo1_")

    def modell(formen, name):
        stp = os.path.join(arbeit, name + ".step")
        export_step(Compound(children=formen), stp)
        w = M.MainWindow()
        w.on_import_cad(stp)
        app.processEvents()
        return w

    def flaeche(w, x, teil=0):
        for f in w.cad_parts[teil]["shape"].faces():
            if "PLANE" in str(f.geom_type).upper() and abs(f.center().X - x) < 1e-6:
                return f

    def ent(w, f, teil=0):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": teil}

    def randbedingungen(w):
        w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(w, flaeche(w, 0.0))])
        w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [4000.0, 0.0, 0.0], "x", override_faces=[ent(w, flaeche(w, 80.0))])

    def warte(dlg, s=60):
        t0 = time.time()
        while (dlg._pending is not None or dlg._sub_queue is not None) and time.time() - t0 < s:
            app.processEvents()
            time.sleep(0.03)
        app.processEvents()
        return time.time() - t0

    # ---------------------------------------------------------------------------------------------- Teil B
    w = modell([Box(80, 60, 10, align=A), Pos(40, 30, 5) * Cylinder(4, 30), Pos(200, 0, 0) * Box(20, 20, 10, align=A)], "drei")
    randbedingungen(w)
    hash_lager = w.bcs[0]["faces"][0] if False else w.bcs[0]["hash"] if "hash" in w.bcs[0] else None
    dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
    idx = [k for k, t in enumerate(TOOLS) if t[0] == "subtract"]
    check("B1 Werkzeug „Bauteil abziehen“ steht in der Liste", len(idx) == 1)
    dlg.tool_combo.setCurrentIndex(idx[0])
    app.processEvents()
    check("B2 Seite mit zwei Bauteilfeldern, Hinweis nennt A und B, Knöpfe frei",
          dlg.pages.currentWidget() is not None and dlg.sub_tool.count() == 3 and dlg.sub_target.count() == 3
          and "wird von" in dlg.sel_label.text() and dlg.btn_run.isEnabled(), dlg.sel_label.text())
    dlg.sub_tool.setCurrentIndex(1)
    dlg.sub_target.setCurrentIndex(1)
    app.processEvents()
    check("B3 A = B: Hinweis und Knöpfe gesperrt", "dasselbe" in dlg.sel_label.text() and not dlg.btn_run.isEnabled(),
          dlg.sel_label.text())
    dlg.sel_part = 0                                   # Rechtsklick auf die Platte trägt sie als B ein
    dlg._update_sel_label()
    check("B4 Rechtsklick auf ein Bauteil trägt es als B ein", dlg.sub_target.currentIndex() == 0 and dlg.btn_run.isEnabled())
    dlg.sel_part = None
    vol0 = [p.get("volume") for p in dlg.state["parts"]]
    t = time.time()
    dlg._run(preview=True)
    warte(dlg)
    check("B5 Vorschau: Platte mit Loch gezeigt, noch nichts übernommen", dlg._preview is not None and len(dlg.states) == 1
          and "Vorschau" in dlg.busy_label.text(), dlg.busy_label.text()[:90])
    dlg._run()
    check("B6 Ausführen übernimmt die fertige Vorschau sofort (ohne neue Rechnung)", dlg._pending is None and len(dlg.states) == 2,
          f"{len(dlg.states)} Zustände")
    v = [p.get("volume") for p in dlg.state["parts"]]
    check("B7 nur B verändert (−π·r²·t), A und das dritte Bauteil unverändert",
          abs(v[0] - (vol0[0] - math.pi * 16 * 10)) < 1e-3 and v[1] == vol0[1] and v[2] == vol0[2], f"{vol0} → {v}")
    check("B8 Änderungsliste zeigt den Schritt mit ΔV", dlg.op_list.count() == 1 and "ΔV" in dlg.op_list.item(0).text(),
          dlg.op_list.item(0).text())
    dlg._undo()
    v = [p.get("volume") for p in dlg.state["parts"]]
    check("B9 Rückgängig stellt die Platte wieder her", len(dlg.states) == 1 and v == vol0, str(v))
    dlg.sub_tool.setCurrentIndex(2)
    dlg.sub_target.setCurrentIndex(0)
    dlg._run()
    warte(dlg)
    check("B10 Block (kein Schnitt) von Platte: Fehlermeldung, nichts geändert",
          "schneiden sich nicht" in dlg.busy_label.text() and len(dlg.states) == 1, dlg.busy_label.text()[:110])
    dlg.sub_tool.setCurrentIndex(1)
    dlg.sub_all.setChecked(True)
    app.processEvents()
    check("B11 „von allen anderen“: Vorschau gesperrt, Ausführen frei", not dlg.btn_preview.isEnabled() and dlg.btn_run.isEnabled())
    dlg._run()
    warte(dlg)
    check("B12 von allen anderen: Platte gebohrt, Block ohne Schnitt übersprungen und genannt",
          len(dlg.states) == 2 and "Bauteil_3" in dlg.busy_label.text() and "1 Bauteil" in dlg.busy_label.text(),
          dlg.busy_label.text()[:120])
    meld.clear()
    dlg._accept()
    w._apply_geometry_edit(dlg.result)
    app.processEvents()
    check("B13 Übernehmen: Lager und Last bleiben (beide Randbedingungen, ohne Prüfdialog/Meldung)",
          len(w.bcs) == 2 and not [m for m in meld if m[0] != "information"], f"{len(w.bcs)} Randbedingungen, {meld[-2:]}")
    check("B14 Platte im Modell hat das Loch (Volumen), Bolzen unverändert",
          abs(w.cad_parts[0]["volume"] - (vol0[0] - math.pi * 16 * 10)) < 1e-3 and abs(w.cad_parts[1]["volume"] - vol0[1]) < 1e-6,
          f"{w.cad_parts[0]['volume']:.2f}")
    paare = sorted(tuple(sorted((c["part_a"], c["part_b"]))) for c in w.contacts)
    check("B15 Bolzen in der Bohrung: Kontakt Platte ↔ Bolzen wird erkannt", (0, 1) in paare, str(paare))
    w.setWindowModified(False)
    w.close()

    # ---------------------------------------------------------------------------------------------- Teil C
    from src.fem_api import praezise_rechnen
    from PySide6.QtWidgets import QFileDialog

    def rechne_rapid(w):
        w.res_spinbox.setValue(110)
        t0 = time.time()
        w.computed_results = None
        w.on_solve()
        return w.computed_results or {}, time.time() - t0

    def kennzahlen(res):
        u = np.asarray(res["displacements"], float).reshape(-1, 3)
        return float(np.nanmax(np.linalg.norm(u, axis=1))), float(np.nanmax(np.asarray(res["nodal_stress_vm"], float)))

    def exact(w, name, h_max=3.0):
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(arbeit, name, name + ".json"), ""))
        os.makedirs(os.path.join(arbeit, name), exist_ok=True)
        w.save_project_files(False)
        t0 = time.time()
        e = praezise_rechnen(os.path.join(arbeit, name, name + ".json"), h_max=h_max)
        f = e.lastfall().felder
        u = np.asarray(f["displacements"], float).reshape(-1, 3)
        vm = np.asarray(f["nodal_stress_vm"], float)
        return float(np.nanmax(np.linalg.norm(u, axis=1))), float(np.nanmax(vm)), time.time() - t0

    # durch Abziehen gebohrt
    wa = modell([Box(80, 60, 10, align=A), Pos(40, 30, 5) * Cylinder(4, 30)], "abgezogen")
    randbedingungen(wa)
    dl = GeometryEditDialog(wa.cad_parts, wa.bcs, parent=wa)
    dl.tool_combo.setCurrentIndex([k for k, t in enumerate(TOOLS) if t[0] == "subtract"][0])
    dl.sub_tool.setCurrentIndex(1)
    dl.sub_target.setCurrentIndex(0)
    dl._run()
    warte(dl)
    dl._accept()
    wa._apply_geometry_edit(dl.result)
    app.processEvents()
    # von vornherein gebohrt (Bezug)
    loch = Box(80, 60, 10, align=A) - Pos(40, 30, 5) * Cylinder(4, 30)
    wn = modell([loch, Pos(40, 30, 5) * Cylinder(4, 30)], "gebohrt")
    randbedingungen(wn)
    ka = sorted(tuple(sorted((c["part_a"], c["part_b"]))) for c in wa.contacts)
    kn = sorted(tuple(sorted((c["part_a"], c["part_b"]))) for c in wn.contacts)
    check("C0 beide Modelle gleich aufgebaut: Kontakt Platte ↔ Bolzen", ka == kn == [(0, 1)], f"{ka} / {kn}")
    t0 = time.time()
    ra, dta = rechne_rapid(wa)
    rn, dtn = rechne_rapid(wn)
    print("Schlüssel Rapid:", sorted(k for k in ra.keys())[:40], flush=True)
    ua, va = kennzahlen(ra)
    un, vn = kennzahlen(rn)
    check("C1 Rapid: Verschiebung abgezogen gegen von vornherein gebohrt ≤ 1 %", abs(ua / un - 1) <= 0.01,
          f"{ua:.5f} gegen {un:.5f} mm ({dta:.0f} s / {dtn:.0f} s)")
    check("C2 Rapid: größte Vergleichsspannung abgezogen gegen gebohrt ≤ 1 %", abs(va / vn - 1) <= 0.01, f"{va:.2f} gegen {vn:.2f} MPa")
    # Handrechnung: Nettoquerschnitt (60 − 8) · 10 mm², F = 4000 N, Mittelspannung 7,69 MPa, Spitze Kt ≈ 2,3–2,5 (Bolzen verbunden:
    # kleiner) – als grobe Plausibilität (Spitze zwischen Nennspannung und 3,2-fachem)
    sig_n = 4000.0 / ((60 - 8) * 10)
    check("C3 Handrechnung: Spitze zwischen Nennspannung im Nettoquerschnitt und 3,2-fachem", sig_n <= va <= 3.2 * sig_n,
          f"Nennspannung {sig_n:.2f}, Spitze {va:.2f} MPa ({va / sig_n:.2f}-fach)")
    ea = exact(wa, "ex_abgezogen")
    print(f"Exact abgezogen: u {ea[0]:.5f} mm, σ {ea[1]:.2f} MPa, {ea[2]:.0f} s", flush=True)
    check("C4 Exact läuft durch (Bohrung + Bolzen im Verbund)", np.isfinite(ea[0]) and ea[0] > 0)
    check("C5 Rapid gegen Exact: Verschiebung ≤ 5 %", abs(ua / ea[0] - 1) <= 0.05, f"Rapid {ua:.5f}, Exact {ea[0]:.5f} mm")
    en = exact(wn, "ex_gebohrt")
    check("C6 Exact: abgezogen gegen von vornherein gebohrt ≤ 1 %", abs(ea[0] / en[0] - 1) <= 0.01,
          f"{ea[0]:.5f} gegen {en[0]:.5f} mm ({en[2]:.0f} s)")
    print(f"Teil C gesamt {time.time() - t0:.0f} s", flush=True)
    wa.setWindowModified(False)
    wn.setWindowModified(False)

    print(f"{sum(ERG)}/{len(ERG)} PASS", flush=True)
    print("ALLE PASS" if all(ERG) else "FEHLER", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if all(ERG) else 1)


if __name__ == "__main__":
    main()
