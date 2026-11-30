# testart: gpu
"""MS2 (Runde P Teil 2, Welle 6, Anwenderwunsch): Materialstudie – Werkstoffe je Lastfall. Offscreen wie im Programm
(Hauptfenster, Fenster „Materialstudie anlegen“, Rechnung über `on_solve` / `on_solve_praezise`, Lastfall-Auswahl, Tabelle,
Bericht).
Aufruf: venv\\Scripts\\python.exe tests\\test_ms2.py [D|R|E|B]
  D  Datenmodell (ohne Rechnung, ~15 s): Materialstudie anlegen, Modellbaum, Speichern/Laden, Rückgängig, Altprojekt unverändert
  R  Rapid (~30 s): Kragbalken 200×20×20, F 450 N, Stahl / Alu / PA6 in einem Projekt – w = F·L³/(3·E·I) ± 5 %,
     Spannung im Schaft werkstoffunabhängig ± 1 %, Zwischenspeicher vermischt keine Werkstoffe, Tabelle
  E  Exact (~1–3 min CPU): dieselben drei Lastfälle – w ± 2 %, Spannung ± 1 %, eigene Rechnung je Lastfall (*MATERIAL)
  B  Bericht: Abschnitt „1.4 Materialstudie“, Werkstoff in der Lastfall-Überschrift
Sollwerte: I = 20⁴/12 = 13 333,3 mm⁴, L = 200 mm → w = 450·200³/(3·E·I): Stahl E 210 000 → 0,4286 mm, Alu E 70 000 →
1,2857 mm, PA6 (Liste, E 3 000) → 30,00 mm. σ im Schaft bei x = 100 mm (Oberseite) = M/W = 450·100/1 333,3 = 33,75 MPa."""
import json
import os
import re
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

ERG = []
TEILE = [a.upper() for a in sys.argv[1:]] or ["D", "R", "E", "B"]
BILD = os.path.join(_ROOT, "screenshots", "ergebnisse")
F, L, I_ = 450.0, 200.0, 20.0 ** 4 / 12.0
WERKSTOFFE = (("Aluminium (Standard)", 70000.0), ("PA6 (Polyamid 6)", 3000.0))
STAHL = ("Baustahl (S235JR)", 210000.0)
SIGMA_SOLL = F * 100.0 / (20.0 ** 3 / 6.0)


def w_soll(E):
    return F * L ** 3 / (3.0 * E * I_)


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if str(info) else ""), flush=True)


def pump(app, n=10):
    for _ in range(n):
        app.processEvents()


def start():
    app = QApplication.instance() or QApplication(sys.argv)
    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    return app


def speichern(w, pfad):
    """Projekt wie „Speichern unter“ (Dateiwahl vorgegeben); Rückgabe: Pfad der Projektdatei im Projektordner."""
    from PySide6.QtWidgets import QFileDialog
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (pfad, ""))
    assert w.save_project_files(), "Speichern fehlgeschlagen"
    return w.project_file


def kragbalken(app):
    """Balken 200×20×20, links fest, rechts Kraft −Fz 450 N; Werkstoff Baustahl aus der Liste (wie im Programm)."""
    import src.main as M
    from build123d import Box, Align, export_step
    from src.geometry.importer import face_to_polydata
    from src.fenster.hilfen import FORCE_TYPES
    step = os.path.join(tempfile.mkdtemp(prefix="fem_ms2_"), "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.on_import_cad(step)

    def flaeche(achse, wert):
        return next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
                    and abs(getattr(f.center(), "XYZ"[achse]) - wert) < 1e-6)

    def eintrag(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[eintrag(flaeche(0, 0.0))])
    w._apply_bc_to_selection("force", FORCE_TYPES[1], [0.0, 0.0, -F], "", override_faces=[eintrag(flaeche(0, 200.0))])
    w.material.update(w.werkstoff_aus_liste(STAHL[0]))
    pump(app)
    return w, step


def studie_ueber_fenster(w, app, namen):
    """Fenster „Materialstudie anlegen“ wie der Anwender: Lastfall 1, Bauteil 1, Werkstoffe anhaken, „Anlegen“."""
    w.materialstudie_dialog(lastfall=1, bauteil=0, zeigen=False)
    dlg, lf_cb, teil_cb, baum, ok, anlegen = w._materialstudie_fenster
    for a in range(baum.topLevelItemCount()):
        top = baum.topLevelItem(a)
        for b in range(top.childCount()):
            it = top.child(b)
            if it.text(0) in namen:
                it.setCheckState(0, Qt.Checked)
    pump(app)
    vorher = ok.isEnabled()
    ok.click()
    pump(app)
    return vorher, getattr(w, "_materialstudie_neu", None)


def baum_zellen(w):
    """Texte der Spalten „LF k“ der Werkstoffzeile im Modellbaum."""
    m = w.setup_model
    for r in range(m.rowCount()):
        it = m.item(r, 0)
        if it is not None and str(it.data() or "").startswith("mat_"):
            return [m.item(r, k).text() if m.item(r, k) is not None else "" for k in range(1, m.columnCount())]
    return []


def sigma_schaft(punkte, vm):
    """Von-Mises am Knoten nächst (100, 10, 20) – Oberseite in Balkenmitte."""
    p = np.asarray(punkte, float)
    i = int(np.argmin(np.linalg.norm(p - np.array([100.0, 10.0, 20.0]), axis=1)))
    return float(np.asarray(vm, float)[i]), p[i]


# ------------------------------------------------------------------------------------------------------------- D
def teil_d():
    app = start()
    w, step = kragbalken(app)
    work = tempfile.mkdtemp(prefix="fem_ms2_d_")
    alt_pfad = os.path.join(work, "alt.json")
    alt_pfad = speichern(w, alt_pfad)
    with open(alt_pfad, encoding="utf-8") as f:
        alt = json.load(f)
    check("D1 Projekt ohne Materialstudie: kein Schlüssel „load_case_materials“ in der Datei (Altformat unverändert)",
          "load_case_materials" not in alt, sorted(alt)[:5])
    n_ru = len(w._ru_undo)
    vorher_ok, neu = studie_ueber_fenster(w, app, [n for n, _ in WERKSTOFFE] + [STAHL[0]])
    check("D2 Fenster: „Anlegen“ frei; Stahl (= Grundwerkstoff) übersprungen → 2 neue Lastfälle 2, 3",
          vorher_ok and neu == [2, 3], str(neu))
    from src import materialstudie as MS
    stahl_ohne_namen = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0, "alpha": 1.2e-05, "lam": 54.0, "c": 440.0, "t_max": 400.0}
    check("D2b Projektwerkstoff ohne Namen mit den Werten von Baustahl gilt als „Baustahl“ der Liste (kein doppelter Lastfall), "
          "Alu nicht", MS.gleich(stahl_ohne_namen, w.werkstoff_aus_liste(STAHL[0]))
          and not MS.gleich(stahl_ohne_namen, w.werkstoff_aus_liste(WERKSTOFFE[0][0])))
    titel = [w._load_case_title(k) for k in (1, 2, 3)]
    check("D3 Namen „LF 1 – Aluminium“, „LF 1 – PA6“", titel[1].endswith("LF 1 – Aluminium") and titel[2].endswith("LF 1 – PA6"),
          str(titel))
    tab = w.load_case_materials or {}
    check("D4 Datenmodell: Lastfall 2 Alu E 70 000, Lastfall 3 PA6 E 3 000, Lastfall 1 ohne Eintrag",
          "1" not in tab and tab.get("2", {}).get("0", {}).get("E") == 70000.0 and tab.get("3", {}).get("0", {}).get("E") == 3000.0,
          json.dumps({k: {i: m.get("bib_name") for i, m in v.items()} for k, v in tab.items()}, ensure_ascii=False))
    kraft = next(b for b in w.bcs if b.get("type") == "force")
    from src.ui.load_case_table import case_vector
    check("D5 Lasten gleich: Kraft in allen drei Lastfällen (0, 0, −450) N",
          all(np.allclose(case_vector(kraft, k), [0, 0, -F]) for k in (1, 2, 3)), str([case_vector(kraft, k) for k in (1, 2, 3)]))
    w._sync_load_case_columns()
    z = baum_zellen(w)
    check("D6 Modellbaum: Werkstoffzeile zeigt je Lastfall „wie Grund“, „Aluminium“, „PA6“", z[:3] == ["wie Grund", "Aluminium", "PA6"], str(z))
    check("D7 Ein Rückgängig-Schritt für die ganze Studie", len(w._ru_undo) == n_ru + 1 and
          w._ru_undo[-1][0].startswith("Materialstudie angelegt"), str([t for t, _ in w._ru_undo[-2:]]))
    w.ru_rueckgaengig()
    pump(app)
    check("D8 Rückgängig: wieder ein Lastfall, keine Werkstoffe je Lastfall",
          w._n_load_case_columns() == 1 and not w.load_case_materials, f"{w._n_load_case_columns()} {w.load_case_materials}")
    w.ru_wiederholen()
    pump(app)
    check("D9 Wiederholen: drei Lastfälle, Werkstoffe wieder da", w._n_load_case_columns() == 3 and
          set(w.load_case_materials or {}) == {"2", "3"})
    # Menü im Modellbaum: Lastfall 1 auf Alu Hochfest und zurück
    menue = w.lf_werkstoff_menue(1, 0)
    sub = next(a.menu() for a in menue.actions() if a.menu() is not None and a.text() == "Metalle")
    akt = next(a for a in sub.actions() if a.text() == "Aluminium (Hochfest 7075)")
    akt.trigger()
    pump(app)
    check("D10 Menü im Modellbaum (Doppelklick-Zelle): Lastfall 1 → Aluminium (Hochfest 7075)",
          (w.load_case_materials or {}).get("1", {}).get("0", {}).get("bib_name") == "Aluminium (Hochfest 7075)"
          and "(Werkstoff: Aluminium Hochfest 7075)" in w._load_case_title(1), w._load_case_title(1))
    menue = w.lf_werkstoff_menue(1, 0)
    menue.actions()[0].trigger()                              # „wie Grundwerkstoff“
    pump(app)
    check("D11 „wie Grundwerkstoff“ entfernt den Eintrag", "1" not in (w.load_case_materials or {}))
    # Tabelle „Werkstoff je Lastfall“
    w.werkstoff_je_lastfall_dialog(zeigen=False)
    dlg, tab_w, felder, uebernehmen = w._lf_werkstoff_dialog
    cb = felder[(3, 0)]
    check("D12 Tabelle: Zelle LF 3 zeigt PA6", "PA6" in cb.currentText(), cb.currentText())
    cb.setCurrentIndex(cb.findText("PA66 (Polyamid 66)", Qt.MatchStartsWith))
    uebernehmen()
    pump(app)
    check("D13 Tabelle übernommen: LF 3 = PA66", (w.load_case_materials or {}).get("3", {}).get("0", {}).get("bib_name")
          == "PA66 (Polyamid 66)")
    w.ru_rueckgaengig()
    pump(app)
    check("D14 Rückgängig der Tabellenänderung: LF 3 wieder PA6",
          (w.load_case_materials or {}).get("3", {}).get("0", {}).get("bib_name") == "PA6 (Polyamid 6)",
          str(w._ru_undo[-1][0] if w._ru_undo else ""))
    # Speichern / Laden
    neu_pfad = os.path.join(work, "studie.json")
    neu_pfad = speichern(w, neu_pfad)
    with open(neu_pfad, encoding="utf-8") as f:
        gesp = json.load(f)
    check("D15 Speichern: Schlüssel „load_case_materials“ mit Lastfall 2 und 3",
          set((gesp.get("load_case_materials") or {})) == {"2", "3"})
    import src.main as M
    w2 = M.MainWindow()
    w2.load_project_file(neu_pfad)
    pump(app)
    check("D16 Laden: gleiche Werkstoffe je Lastfall, Namen, drei Lastfälle",
          w2.load_case_materials == w.load_case_materials and w2._n_load_case_columns() == 3
          and w2._load_case_title(3) == w._load_case_title(3), w2._load_case_title(3))
    w3 = M.MainWindow()
    w3.load_project_file(alt_pfad)
    pump(app)
    d3 = w3._collect_project_data("")
    check("D17 Altprojekt lädt gleich: keine Werkstoffe je Lastfall, gespeicherte Daten ohne neuen Schlüssel",
          not w3.load_case_materials and "load_case_materials" not in d3 and d3.get("material") == alt.get("material")
          and d3.get("bcs") == alt.get("bcs"), "")
    # Lastfall entfernen: Einträge rücken nach
    w2.remove_load_case_column(2)
    pump(app)
    check("D18 Lastfall 2 entfernt: PA6 rückt auf Lastfall 2", set(w2.load_case_materials or {}) == {"2"}
          and w2.load_case_materials["2"]["0"]["bib_name"] == "PA6 (Polyamid 6)", str(list(w2.load_case_materials or {})))
    # Prüfliste nennt die Studie
    pp = [p.text for p in w._pruefpunkte()]
    check("D19 Prüfliste: Hinweis „Materialstudie: 2 von 3 Lastfällen … etwa 3-mal so lange“",
          any(t.startswith("Materialstudie: 2 von 3") and "3-mal" in t for t in pp), str([t[:80] for t in pp]))
    for x in (w, w2, w3):
        x.close()


# ------------------------------------------------------------------------------------------------------------- R
def _fenster_mit_studie(app):
    w, step = kragbalken(app)
    _ok, neu = studie_ueber_fenster(w, app, [n for n, _ in WERKSTOFFE])
    return w, neu


def teil_r():
    app = start()
    w, neu = _fenster_mit_studie(app)
    w.show()
    w.resize(1500, 900)
    pump(app, 20)
    t = time.perf_counter()
    w.on_solve()
    pump(app, 30)
    dt = time.perf_counter() - t
    print(f"Rechnung Rapid, 3 Lastfälle: {dt:.1f} s", flush=True)
    res = w.load_case_results or {}
    check("R1 drei Lastfälle gerechnet", sorted(res) == [1, 2, 3], str(sorted(res)))
    vox = w.actors["voxel"][0].mapper.GetInput()
    pts = np.asarray(vox.points)
    sig = {}
    for k, (name, E) in zip((1, 2, 3), (STAHL,) + WERKSTOFFE):
        r = res.get(k) or {}
        u = np.asarray(r.get("displacements"), float).reshape(-1, 3)
        w_ = float(np.max(np.abs(u[:, 2]))) if u.size else float("nan")
        soll = w_soll(E)
        check(f"R{k + 1} Rapid {name}: w = {w_:.4g} mm, Soll {soll:.4g} mm (± 5 %)", abs(w_ / soll - 1.0) <= 0.05,
              f"{100 * (w_ / soll - 1):+.2f} %")
        sig[k] = sigma_schaft(pts, r.get("nodal_stress_vm"))[0]
    rel = max(abs(sig[k] / sig[1] - 1.0) for k in sig)
    check("R5 Spannung im Schaft werkstoffunabhängig (± 1 %)", rel <= 0.01,
          ", ".join(f"LF {k}: {v:.3f} MPa" for k, v in sig.items()) + f"; Soll {SIGMA_SOLL:.2f} MPa")
    # Zwischenspeicher: Randzellen je Werkstoffsatz getrennt
    wc = getattr(w, "_solve_cache", None) or {}
    check("R6 Zwischenspeicher: Randzellen des Grundwerkstoffs und genau ein zusätzlicher Werkstoffsatz (Arbeitsspeicher begrenzt)",
          wc.get("cut") is not None and len(wc.get("cut_je") or {}) == 1, str(len(wc.get("cut_je") or {})))
    # Wiederholung: nur Lastfall 2 neu rechnen (Zwischenspeicher mit Werkstoffen von LF 1 und 3 vorhanden)
    w.on_solve(case=2)
    pump(app, 20)
    u2 = np.asarray(w.load_case_results[2]["displacements"], float).reshape(-1, 3)
    check("R7 Nur Lastfall 2 neu: Alu bleibt Alu (kein vermischter Zwischenspeicher)",
          abs(float(np.max(np.abs(u2[:, 2]))) / w_soll(70000.0) - 1.0) <= 0.05, f"{float(np.max(np.abs(u2[:, 2]))):.4g} mm")
    # Ergebnis: Lastfall-Auswahl mit Werkstoff, Ampel/Sicherheit des Lastfalls
    items = [w.load_case_combo.itemText(i) for i in range(w.load_case_combo.count())]
    check("R8 Lastfall-Auswahl nennt den Werkstoff", len(items) == 3 and "Aluminium" in items[1] and "PA6" in items[2], str(items))
    w.tabs.setCurrentIndex(1)
    w.load_case_combo.setCurrentIndex(2)
    pump(app, 10)
    re_ = w._ergebnis_werkstoff(0).get("Re")
    check("R9 Angezeigter Lastfall 3: Festigkeit aus PA6 (Re 50 MPa)", re_ == 50.0, str(re_))
    check("R10 Knopf „Materialstudie (Tabelle)“ sichtbar", w.materialstudie_btn.isVisibleTo(w))
    w.materialstudie_tabelle(zeigen=False)
    dlg, tab, zeilen = w._materialstudie_tabelle
    check("R11 Tabelle: 3 Zeilen, Werkstoffe Baustahl / Aluminium / PA6 (mit Kennlinie: „Rapid: linear mit E“)",
          [z["werkstoff"] for z in zeilen] == [STAHL[0], WERKSTOFFE[0][0], WERKSTOFFE[1][0] + " (Rapid: linear mit E)"],
          str([z["werkstoff"] for z in zeilen]))
    um = [z["u_max"] for z in zeilen]
    check("R12 Tabelle: max. Verschiebung steigt Stahl < Alu < PA6, Verhältnis Alu/Stahl = 3,0 (± 5 %)",
          um[0] < um[1] < um[2] and abs(um[1] / um[0] / 3.0 - 1.0) <= 0.05, str([f"{x:.4g}" for x in um]))
    mm = [z["masse"] for z in zeilen]
    m_soll = [80000.0 * r * 1e-6 for r in (7.85, 2.7, 1.13)]
    check("R13 Tabelle: Masse 0,628 / 0,216 / 0,0904 kg (± 1 %)",
          all(m is not None and abs(m / s - 1.0) <= 0.01 for m, s in zip(mm, m_soll)), str(mm))
    check("R14 Tabelle: kleinste Sicherheit je Werkstoff vorhanden, Anzeige danach wieder Lastfall 3",
          all(z["sicherheit"] is not None for z in zeilen) and w.load_case_combo.currentIndex() == 2,
          str([z["sicherheit"] for z in zeilen]))
    os.makedirs(BILD, exist_ok=True)
    dlg.resize(1100, 260)
    dlg.show()
    pump(app, 10)
    dlg.grab().save(os.path.join(BILD, "MS2_Tabelle_Rapid.png"))
    dlg.close()
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)") if w.result_combo.findText("Spannung Von-Mises (MPa)") >= 0 else None
    pump(app, 20)
    w.grab().save(os.path.join(BILD, "MS2_Kragbalken_PA6_Rapid.png"))
    w.close()
    return dt


# ------------------------------------------------------------------------------------------------------------- E
def pa6_linear(w):
    """PA6 mit den Werten der Liste (E 3 000, ν 0,39, ρ 1,13), aber linear-elastisch – für die Sollformel w = F·L³/(3·E·I),
    die nur für linear-elastische Werkstoffe gilt (der Listen-PA6 hat eine Kennlinie, die Exact rechnet)."""
    from src.materials import NL_FELDER
    m = {k: v for k, v in w.werkstoff_aus_liste(WERKSTOFFE[1][0]).items() if k not in NL_FELDER}
    m["bib_name"] = "PA6 linear (E aus der Liste)"
    m.pop("bib_gruppe", None)
    return m


def teil_e():
    """Lastfälle 1 Stahl, 2 Alu, 3 PA6 aus der Liste (Kennlinie), 4 PA6 linear-elastisch (E 3 000)."""
    app = start()
    w, neu = _fenster_mit_studie(app)
    n4 = w.materialstudie_anlegen(1, 0, [pa6_linear(w)])
    check("E0 vierter Lastfall „LF 1 – PA6 linear“ angelegt", n4 == [4], str(n4))
    work = tempfile.mkdtemp(prefix="fem_ms2_e_")
    pj = os.path.join(work, "studie.json")
    pj = speichern(w, pj)
    w.set_modus("praezise")
    pump(app)
    t0 = time.perf_counter()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
        if time.perf_counter() - t0 > 3600:
            break
    pump(app, 20)
    dt = time.perf_counter() - t0
    print(f"Rechnung Exact, 4 Lastfälle: {dt:.1f} s", flush=True)
    pe = w.praezise_ergebnis
    check("E1 Exact-Ergebnis mit vier Lastfällen", pe is not None and sorted(pe.lastfaelle) == [1, 2, 3, 4],
          str(sorted(pe.lastfaelle) if pe else None))
    if pe is None:
        w.close()
        return dt
    sig, wz = {}, {}
    for k, (name, E) in ((1, STAHL), (2, WERKSTOFFE[0]), (4, ("PA6 linear-elastisch", WERKSTOFFE[1][1]))):
        f = pe.lastfall(k).felder
        u = np.asarray(f["displacements"], float).reshape(-1, 3)
        w_ = float(np.max(np.abs(u[:, 2])))
        soll = w_soll(E)
        check(f"E{k + 1} Exact {name}: w = {w_:.4g} mm, Soll {soll:.4g} mm (± 2 %)", abs(w_ / soll - 1.0) <= 0.02,
              f"{100 * (w_ / soll - 1):+.2f} %")
        sig[k] = sigma_schaft(pe.netz.knoten, f["nodal_stress_vm"])[0]
    rel = max(abs(sig[k] / sig[1] - 1.0) for k in sig)
    check("E6 Spannung im Schaft werkstoffunabhängig (linear-elastische Werkstoffe, ± 1 %)", rel <= 0.01,
          ", ".join(f"LF {k}: {v:.3f} MPa" for k, v in sig.items()) + f"; Soll {SIGMA_SOLL:.2f} MPa")
    # PA6 aus der Liste: Exact rechnet die Kennlinie – der Kunststoff gibt nach, w größer als linear (Rapid: linear mit E)
    f3 = pe.lastfall(3).felder
    w3 = float(np.max(np.abs(np.asarray(f3["displacements"], float).reshape(-1, 3)[:, 2])))
    w4 = float(np.max(np.abs(np.asarray(pe.lastfall(4).felder["displacements"], float).reshape(-1, 3)[:, 2])))
    check("E7 PA6 mit Kennlinie: Exact-Verschiebung größer als linear-elastisch (Werkstoff gibt nach)", w3 > w4 * 1.02,
          f"Kennlinie {w3:.4g} mm, linear {w4:.4g} mm ({100 * (w3 / w4 - 1):+.1f} %)")
    from src.praezise.auftrag import auftrag_fuer_lastfall
    nl3 = [b.werkstoff.verhalten for b in auftrag_fuer_lastfall(pe.auftrag, 3).bauteile]
    nl4 = [b.werkstoff.verhalten for b in auftrag_fuer_lastfall(pe.auftrag, 4).bauteile]
    check("E8 Exact-Auftrag: Lastfall 3 Werkstoff mit Kennlinie (elastisch-plastisch), Lastfall 4 linear, Lastfall 1 Grund",
          nl3 == ["elastisch_plastisch"] and nl4 == ["linear"] and auftrag_fuer_lastfall(pe.auftrag, 1) is pe.auftrag,
          f"{nl3} {nl4}")
    items = [w.load_case_combo.itemText(i) for i in range(w.load_case_combo.count())]
    check("E9 Exact-Lastfall-Auswahl nennt den Werkstoff", len(items) == 4 and "PA6" in items[2] and "PA6 linear" in items[3],
          str(items))
    w.materialstudie_tabelle(zeigen=False)
    dlg, tab, zeilen = w._materialstudie_tabelle
    um = [z["u_max"] for z in zeilen]
    check("E10 Tabelle (Exact): 4 Zeilen, Verschiebung Stahl < Alu < PA6 linear < PA6 Kennlinie, Kennlinie markiert",
          len(zeilen) == 4 and um[0] < um[1] < um[3] < um[2] and zeilen[2]["werkstoff"].endswith("(Kennlinie)"),
          str([f"{x:.4g}" for x in um]) + " " + zeilen[2]["werkstoff"])
    dlg.resize(1100, 260)
    dlg.show()
    pump(app, 10)
    os.makedirs(BILD, exist_ok=True)
    dlg.grab().save(os.path.join(BILD, "MS2_Tabelle_Exact.png"))
    dlg.close()
    w.close()
    return dt


# ------------------------------------------------------------------------------------------------------------- B
def teil_b():
    from src.postprocessing import bericht as B
    app = start()
    w, neu = _fenster_mit_studie(app)
    w.show()
    w.resize(1500, 900)
    pump(app, 20)
    w.on_solve()
    pump(app, 30)
    w.tabs.setCurrentIndex(1)
    w.load_case_combo.setCurrentIndex(2)
    pump(app, 20)
    daten = B.sammle(w)
    txt = B.html(daten, {})
    m_ = __import__("re").search(r"1\.\d Materialstudie", txt)
    i = m_.start() if m_ else -1
    check("B1 Bericht: Abschnitt „Materialstudie“ mit drei Lastfällen", i >= 0 and txt.count("LF 1 – ", i) >= 2
          and "Baustahl (S235JR)" in txt[i:i + 6000], str(i))
    check("B2 Bericht-Kopf: Lastfall 3 mit Werkstoff PA6", "LF 1 – PA6" in (daten.get("lastfall") or ""), daten.get("lastfall"))
    check("B3 Bericht 1.1: Werkstoff des berichteten Lastfalls (PA6, E 3 000)",
          daten["bauteile"][0]["E"] == 3000.0 and "PA6" in daten["bauteile"][0]["werkstoff"], str(daten["bauteile"][0]["werkstoff"]))
    check("B4 Anzeige nach dem Bericht wieder Lastfall 3", w.load_case_combo.currentIndex() == 2)
    w.close()


def main():
    t_ges = time.perf_counter()
    for teil, fn in (("D", teil_d), ("R", teil_r), ("B", teil_b), ("E", teil_e)):
        if teil in TEILE:
            t = time.perf_counter()
            fn()
            print(f"Teil {teil}: {time.perf_counter() - t:.1f} s", flush=True)
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden ({time.perf_counter() - t_ges:.0f} s)", flush=True)
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(code)
