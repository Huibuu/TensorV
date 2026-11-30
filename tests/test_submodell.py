# testart: gpu
"""Submodell (ab v3.11.0, Roadmap I2.4 – dokumentation/38_submodell.md) und Python-Schnittstelle (I5.1, Doku 37).
Aufruf: venv\\Scripts\\python.exe tests\\test_submodell.py      (läuft in der Validierungs-Suite mit, GPU)

Fall H3 (Lochplatte 100 × 100 × 1 mm, Bohrung Ø 1 mm, σ0 = 10 MPa): im Gesamtmodell nur 4 Voxel über den Kerbradius
(−11,7 %). Submodell um die Bohrung mit 16 Voxeln über den Radius: Kerbspannung am Scheitel gegen Heywood ±5 %.
Gerechnet über die Python-Schnittstelle, also über das echte Programm (MainWindow ohne Fenster).
"""
import json
import os
import shutil
import sys
import tempfile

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


from src.fem_api import Projekt                                         # noqa: E402

SOLL = 30.003020202020203        # Heywood, wie im Validierungsfall H3
work = tempfile.mkdtemp(prefix="fem_submodell_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "H3_Lochplatte_kleines_Loch.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "h3.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))

    # ------------------------------------------------------------------ Python-Schnittstelle
    p = Projekt(proj)
    rb = p.randbedingungen
    check("Schnittstelle: Projekt geladen, 4 Randbedingungen", len(rb) == 4, [r["anzeige"] for r in rb])
    e = p.loese()
    z = e.zusammenfassung()
    grob = float(e.werte_an([[0, 0.5, 0.5]], "Spannung XX (MPa)")[0])
    check("Schnittstelle: gelöst, Zusammenfassung", z["konvergiert"] and z["voxel"] > 1e6, z)
    check("Schnittstelle: Wert am Punkt = Validierung H3 (−11,7 %)", abs(grob / SOLL - 1 + 0.1166) < 0.005,
          f"{grob:.3f} MPa ({100 * (grob / SOLL - 1):+.2f} %)")
    vmax, pmax = e.maximum("Spannung Von-Mises (MPa)")
    check("Schnittstelle: Maximum liegt an der Bohrung", np.hypot(pmax[0], pmax[1]) < 0.7, f"{vmax:.2f} MPa bei {pmax}")
    sf = e.schnittkraefte([25.0, 25.0, 0.5], [1.0, 0.0, 0.0])
    check("Schnittstelle: Schnittkraft x = 25 = 500 N Zug (±1 %)", sf is not None and abs(sf["N"] / 500.0 - 1) < 0.01,
          f"N {sf['N']:.2f} N" if sf else "")
    # Eine Konvention für alle Ausgaben (v4.2.17): F, M = Wirkung des weggeschnittenen Teils (hinter der Ebene) auf den
    # sichtbaren Teil (Seite der Normale); Zug heißt: dieser Zug zieht den sichtbaren Teil zum weggeschnittenen hin (F·n < 0)
    from src.postprocessing.section_forces import format_section_forces
    tx = format_section_forces(sf)
    Mn = sf["M"] / 1000.0
    check("Schnittstelle: Schnittkräfte-Konvention (Zug = F·n < 0, N = −F·n, M_t = −M·n, Text mit denselben Vektoren)",
          sf["N"] > 0 and float(sf["F"] @ sf["normal"]) < 0 and abs(sf["N"] + float(sf["F"] @ sf["normal"])) < 1e-6 * sf["N"]
          and abs(sf["M_t"] + float(sf["M"] @ sf["normal"])) < 1e-6 * max(abs(sf["M_t"]), 1.0)
          and f"F = ({sf['F'][0]:.1f}, {sf['F'][1]:.1f}, {sf['F'][2]:.1f}) N" in tx
          and f"M = ({Mn[0]:.3f}, {Mn[1]:.3f}, {Mn[2]:.3f}) Nm" in tx,
          f"F = {np.round(sf['F'], 1).tolist()} N, n = {np.round(sf['normal'], 3).tolist()}")

    # ------------------------------------------------------------------ Submodell um die Bohrung
    sm = e.submodell([0, 3, 0, 3, 0, 1], aufloesung=96, name="Submodell Bohrung", als_variante=True)
    fein = float(sm.werte_an([[0, 0.5, 0.5]], "nodal_stress_xx")[0])
    check("Submodell: 2 Schnittflächen (x = 3, y = 3), 3 Lager übernommen, Oberseite frei",
          sm.bericht[0].startswith("2 Schnittflächen") and sum("übernommen" in t for t in sm.bericht) == 3, sm.bericht)
    check("Submodell: Kerbspannung am Scheitel ±5 % (Gesamtmodell −11,7 %)", abs(fein / SOLL - 1) < 0.05,
          f"{fein:.3f} MPa ({100 * (fein / SOLL - 1):+.2f} %), {sm.voxel_mesh.n_cells} Voxel")
    check("Submodell: konvergiert", bool(sm.daten["converged"]), f"{sm.daten['iterations']} Iterationen")
    from src.postprocessing.result_snapshot import ResultStore, project_store_dir
    store = ResultStore(project_store_dir(proj))
    names = [v.get("name") if isinstance(v, dict) else str(v) for v in store.list()]
    check("Submodell: als Variante gespeichert", sm.variante == "Submodell Bohrung" and any("Submodell Bohrung" in str(n) for n in names),
          names)

    # ------------------------------------------------------------------ Pfad im Vergleichsfenster (v3.12.0)
    # Gesamtmodell und Submodell übereinander: vom Kerbscheitel (0; 0,5) nach außen entlang y. Das Submodell hat nur
    # im Kasten (y ≤ 3) Werte; am Scheitel ±5 % Heywood, das Gesamtmodell dort −11,7 %; abseits der Kerbe gleich.
    e.speichere_variante("Gesamtmodell")
    from PySide6.QtCore import Qt
    from src.postprocessing.compare_window import CompareWindow
    cw = CompareWindow(store.dir)
    for i in range(cw.list.count()):
        cw.list.item(i).setCheckState(Qt.Checked)
    s_, series, notes = cw.path_values([0.0, 0.5, 0.5], [0.0, 5.0, 0.5], "Spannung XX (MPa)")
    ser = dict(series)
    check("Vergleich Pfad: Gesamtmodell und Submodell als Kurven", set(ser) == {"Gesamtmodell", "Submodell Bohrung"}
          and not notes, f"{list(ser)} {notes}")
    if set(ser) == {"Gesamtmodell", "Submodell Bohrung"}:
        g_, f_ = ser["Gesamtmodell"], ser["Submodell Bohrung"]
        y = 0.5 + s_
        check("Vergleich Pfad: am Kerbscheitel Submodell ±5 %, Gesamtmodell darunter",
              abs(f_[0] / SOLL - 1) < 0.05 and g_[0] < f_[0],
              f"Submodell {100 * (f_[0] / SOLL - 1):+.2f} %, Gesamtmodell {100 * (g_[0] / SOLL - 1):+.2f} %")
        far = (y > 2.0) & (y < 2.8)
        dfar = float(np.max(np.abs(f_[far] / g_[far] - 1)))
        check("Vergleich Pfad: abseits der Kerbe (y 2…2,8 mm) beide gleich (±5 %)", dfar < 0.05, f"{100 * dfar:.2f} %")
        check("Vergleich Pfad: Submodell außerhalb des Kastens ohne Werte, Gesamtmodell durchgehend",
              np.all(np.isnan(f_[y > 3.1])) and np.all(np.isfinite(g_)))
    cw.close()

    # ------------------------------------------------------------------ Oberfläche (v4.3.0, B2): Kasten im 3D-Fenster
    # Dialog nicht modal, Kasten mit Griffen und farbigen Schnittflächen, Fortschrittsfenster, Ergebnis im 3D-Fenster
    # (eigene Farbskala, Gesamtmodell blass) und im Auswertungsbaum, Vergleich Grob/Fein. Rechenweg unverändert (oben).
    import pyvista as pv
    from tests.foto_hilfe import foto
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtTest import QTest
    app = QApplication.instance()
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, **k: print("MSG", a[1:3])))
    w = p._w
    w.resize(1400, 850)
    w.show()
    w.tabs.setCurrentIndex(1)
    app.processEvents()
    w.plotter.render_window.SetSize(1000, 700)
    os.makedirs(os.path.join(ROOT, "tests", "screenshots"), exist_ok=True)
    dlg = w.on_submodel()
    km = w._sm_kasten
    box0, res0 = w._submodel_proposal()
    check("Submodell-Dialog: nicht modal, Kasten mit Griffen im 3D-Fenster, vorbelegt aus dem Vorschlag",
          dlg is not None and not dlg.isModal() and km is not None and km.widget is not None
          and np.allclose([e_.value() for e_ in dlg._eds], box0) and dlg._res.value() == res0,
          f"Kasten {np.round(box0, 3).tolist()}, {res0} Voxel")
    check("Submodell-Dialog: Schnittflächen am Kasten farbig (orange Wandstücke hinter denen Material liegt)",
          km.flaechen is not None and km.flaechen.GetMapper().GetInput().GetNumberOfCells() > 0,
          f"{km.flaechen.GetMapper().GetInput().GetNumberOfCells() if km.flaechen is not None else 0} Vierecke")
    # v5.1.0: kleines Werkzeugfenster (nur Voxelzahl, Maße eingeklappt), Gesamtergebnis halbdurchsichtig, Speicherwächter
    check("Submodell-Fenster kompakt: Kastenmaße als Zahlen eingeklappt, schmal, Ergebnis beim Setzen halbdurchsichtig",
          not dlg._eds[0].isVisibleTo(dlg) and dlg.width() <= 400
          and w.actors["results"][0].GetProperty().GetOpacity() <= w.SM_PLATZIEREN_OPAK + 1e-9,
          f"Breite {dlg.width()} px, Deckkraft {w.actors['results'][0].GetProperty().GetOpacity():.2f}")
    dlg._res.setValue(900)                                                # Nutzerbefund: 900 Voxel füllten den Rechner
    r900 = w._submodell_ressourcen(w._kasten_im_rahmen(box0), 900)
    check("Submodell-Speicherwächter: 900 Voxel an diesem Kasten → rot, „Rechnen“ gesperrt, höchste Voxelzahl genannt",
          r900["level"] == "fehler" and not dlg._rechnen.isEnabled() and r900["res_max"] < 900 and "höchstens" in r900["text"],
          f"{r900['text'][:120]}")
    dlg._res.setValue(res0)
    c_k = np.array([(box0[0] + box0[1]) / 2, (box0[2] + box0[3]) / 2, (box0[4] + box0[5]) / 2])     # Kamera auf den Kasten (Fotos)
    d_k = 3.2 * max(box0[1] - box0[0], box0[3] - box0[2], box0[5] - box0[4])
    w.plotter.camera_position = [tuple(c_k + d_k * np.array([1.0, -1.2, 0.9])), tuple(c_k), (0.0, 0.0, 1.0)]
    w.plotter.camera.SetParallelScale(0.9 * d_k)                          # bei Parallelprojektion bestimmt der Maßstab den Ausschnitt
    w.plotter.renderer.ResetCameraClippingRange()
    w.plotter.render()
    foto(w, os.path.join(ROOT, "tests", "screenshots", "b2_submodell_kasten.png"))
    # Griff im Bild bewegt (Rückruf des Griffs mit neuem Kasten) → Zahlenfelder folgen
    km._griff(pv.Box(bounds=(0.0, 2.0, 0.0, 2.5, 0.0, 1.0)))
    felder = [e_.value() for e_ in dlg._eds]
    check("Submodell-Dialog: Griff im Bild bewegt → Zahlenfelder folgen", np.allclose(felder, [0, 2, 0, 2.5, 0, 1]), str(felder))
    # Zahlenfeld geändert → Kasten im Bild folgt
    dlg._eds[1].setValue(3.0)
    b_w = pv.PolyData()
    km.widget.GetPolyData(b_w)
    check("Submodell-Dialog: Zahlenfeld geändert → Kasten im Bild folgt", abs(b_w.bounds[1] - 3.0) < 1e-6, str(b_w.bounds))
    for e_, v_ in zip(dlg._eds, [0, 3, 0, 3, 0, 1]):
        e_.setValue(v_)
    dlg._res.setValue(96)
    stack_vor = w.central_stack.currentIndex()
    dlg.accept()                                                        # „Rechnen“: Fortschrittsfenster, Ergebnis zeigen
    app.processEvents()
    sub = getattr(w, "submodelle", [])
    key = sub[0]["key"] if sub else ""
    zeile = next((w.eval_model.item(r_) for r_ in range(w.eval_model.rowCount()) if w.eval_model.item(r_).data() == key), None)
    res0_a = w.actors["results"][0]
    check("Submodell: Dialog zu, Kasten-Griffe weg, Fortschrittsfenster wieder weg, Bedienung frei",
          getattr(w, "_sm_kasten", None) is None and not w.plotter.widgets.box_widgets and w.central_stack.currentIndex() == stack_vor
          and w.main_dock.isEnabled() and w.top_bar.isEnabled())
    check("Submodell: Ergebnis im 3D-Fenster (eigene Farbskala) und als Eintrag im Auswertungsbaum (Haken, Unterzeilen)",
          len(sub) == 1 and key in w.actors and len(w.actors[key]) == 2 and zeile is not None
          and zeile.isCheckable() and zeile.rowCount() >= 4 and "Submodell 1" in zeile.text(), zeile.text() if zeile else "")
    check("Submodell: Gesamtmodell blass, solange das Submodell zu sehen ist",
          res0_a.GetProperty().GetOpacity() <= 0.15 + 1e-9, f"Deckkraft {res0_a.GetProperty().GetOpacity():.2f}")
    foto(w, os.path.join(ROOT, "tests", "screenshots", "b2_submodell_ergebnis.png"))
    # UA3 (U02/U03): gemeinsame Skala und Legende mit dem Gesamtmodell, Netz des Submodells zuschaltbar
    if w.active_scalar == w.SM_NAME:
        r_g, r_s = tuple(w.actors["results"][0].mapper.scalar_range), tuple(w.actors[key][0].mapper.scalar_range)
        vm_s = float(np.nanmax(sub[0]["vm"])) * sub[0]["fak"]
        check("Submodell (UA3): Gesamtmodell und Submodell teilen eine Farbskala, die das Submodell-Maximum einschließt",
              np.allclose(r_g, r_s) and r_g[1] >= vm_s - 1e-6, f"Gesamt {r_g}, Submodell {r_s}, Submodell-Max {vm_s:.1f}")
        check("Submodell (UA3): nur eine Legende (die des Gesamtmodells)", sub[0]["bar"] is False
              and sub[0]["titel"] not in w.plotter.scalar_bars, str(list(w.plotter.scalar_bars.keys())))
    nk = sub[0].get("netz_key")
    ni = sub[0].get("netz_item")
    check("Submodell (UA3): Netz des Submodells als Zeile mit Haken, zunächst aus", nk in w.actors and ni is not None and ni.isCheckable()
          and not w.actors[nk][0].GetVisibility(), str(nk))
    if ni is not None:
        from PySide6.QtCore import Qt as _Qt
        ni.setCheckState(_Qt.Checked)
        app.processEvents()
        check("Submodell (UA3): Haken „Netz des Submodells zeigen“ blendet das Netz ein", w.actors[nk][0].GetVisibility()
              and w.actors[nk][0].GetMapper().GetInput().GetNumberOfCells() > 0)
        foto(w, os.path.join(ROOT, "tests", "screenshots", "ua3_submodell_netz.png"))
        ni.setCheckState(_Qt.Unchecked)
        app.processEvents()
    check("Submodell: Anzeige auf der glatten CAD-Fläche (nicht als Voxeltreppe), Fläche im Eintrag gemerkt",
          getattr(w, "_sm_flaeche_art", "") == "cad" and sub[0].get("surf") is not None and sub[0]["surf"].n_cells > 0,
          f"{getattr(w, '_sm_flaeche_art', '')}, {sub[0]['surf'].n_cells} Dreiecke")
    # Schnitt geht auch durch das Submodell; Esc blendet das Schnitt-Werkzeug aus
    w.clip_action_btn.click()
    app.processEvents()
    check("Schnitt durch das Submodell: Schnittebene wirkt auf die Submodell-Fläche",
          w.actors[key][0].mapper.GetNumberOfClippingPlanes() == 1 and w.clip_edit_btn.isEnabled() and w.clip_edit_btn.isChecked())
    w.activateWindow()
    w.plotter.interactor.setFocus()
    app.processEvents()
    QTest.keyClick(w, Qt.Key_Escape)
    check("Esc blendet das Schnitt-Werkzeug aus (der Schnitt bleibt)",
          not w.clip_edit_btn.isChecked() and w.clip_action_btn.isChecked())
    w.clip_action_btn.click()
    app.processEvents()
    check("Schnitt aus: Submodell-Fläche wieder ohne Schnittebene", w.actors[key][0].mapper.GetNumberOfClippingPlanes() == 0)
    # Submodell aus-/einblenden über das Menü am Knopf
    w._submodell_menue_fuellen()
    an0 = w.submodel_zeigen_action.isChecked()
    w._submodell_alle_zeigen(False)
    app.processEvents()
    aus = all(not a_.GetVisibility() for a_ in w.actors[key]) and res0_a.GetProperty().GetOpacity() > 0.9
    w._submodell_alle_zeigen(True)
    app.processEvents()
    check("Submodell-Menü: „Submodelle anzeigen“ aus/an blendet alle Submodelle und das blasse Gesamtmodell um",
          an0 and aus and all(a_.GetVisibility() for a_ in w.actors[key]), f"{an0} {aus}")
    zeile.setCheckState(Qt.Unchecked)                                   # Haken weg → Submodell aus, Gesamtmodell wieder voll
    app.processEvents()
    check("Submodell: Haken aus → Ergebnis unsichtbar, Gesamtmodell wieder deckend",
          all(not a_.GetVisibility() for a_ in w.actors[key]) and res0_a.GetProperty().GetOpacity() > 0.9)
    zeile.setCheckState(Qt.Checked)
    app.processEvents()
    check("Submodell: Haken an → wieder zu sehen", all(a_.GetVisibility() for a_ in w.actors[key])
          and res0_a.GetProperty().GetOpacity() <= 0.15 + 1e-9)
    vd = w._submodell_vergleich(1)
    v = vd.vergleich if vd is not None else {}
    check("Vergleich Grob/Fein: Maximum fein über grob (Gesamtmodell −11,7 % am Kerbscheitel), Pfad beginnt am Maximum",
          vd is not None and v["max_fein"] > v["max_grob"] and abs(v["fein"][0] / v["max_fein"] - 1) < 1e-6
          and np.isfinite(v["grob"][0]) and v["grob"][0] < v["fein"][0],
          f"grob {v.get('max_grob', 0):.3f} MPa, fein {v.get('max_fein', 0):.3f} MPa, Pfad {np.round(v.get('p0', [0, 0, 0]), 3)} → "
          f"{np.round(v.get('p1', [0, 0, 0]), 3)}")
    vd.close()
    w._submodell_loeschen()                                            # Menü „Alle Submodelle löschen“
    check("Submodell-Ergebnisse verwerfen: Baumzeile und Actors weg",
          not getattr(w, "submodelle", []) and key not in w.actors
          and not any(str(w.eval_model.item(r_).data()).startswith("submodell_") for r_ in range(w.eval_model.rowCount())))

    # ------------------------------------------------------------------ Werte ändern über die Schnittstelle
    p.setze_wert(3, -1000.0)
    e2 = p.loese()
    v2 = float(e2.werte_an([[0, 0.5, 0.5]], "Spannung XX (MPa)")[0])
    check("Schnittstelle: doppelte Kraft → doppelte Spannung (linear, ±0,5 %)", abs(v2 / (2 * grob) - 1) < 0.005,
          f"{v2:.3f} / {2 * grob:.3f} MPa")
    p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
