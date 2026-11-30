# testart: gpu
# (Oberfläche offscreen, kleine Rapid-Rechnungen am Kragbalken-Beispiel, Beispiel Schnapphaken mit Rapid-Rechnung ≈ 40 s)
"""Paket UB2 (Runde P Teil 2 Welle 6, Nutzerprüfung B8–B15): Bedienung und Beispiele. Aufruf:
    venv\\Scripts\\python.exe tests\\test_ub2.py        (~1,5 min, davon ≈ 40 s Rapid am Schnapphaken)

  A  N147 Exportieren mit Topologie-Form: STEP (facettiert, lädt wieder, Volumen) und STL entstehen; Fehler nie als Python-Text
  B  N148 Berichtsversion: immer die Programmversion aus src/version.py, auch ohne Git
  C  N157 Hell-Theme bleibt nach dem Neustart (gespeicherte Einstellung)
  D  N140 Kontaktzeile: 3 gültige Stellen unter 10 (0,656 N statt 1 N)
  E  N139 Pfad-Diagramm öffnet sich nicht mehr bei jedem Klick im Schnittmenü (nur auf Wunsch; ein offenes wird ersetzt)
  F  N146 Auswahlfeld Netz zeigt „Benutzerdefiniert“ bei Handänderung der Kante, Preset setzt die Kante
  G  N143 Exact-Referenzlauf (Rapid) vor dem Vernetzen lässt den Reiter stehen
  H  N136/N142/N153 Beispiel Schnapphaken: keine Prüflisten-Warnung, Streckgrenzen, Rapid-Rechnung (F_R/F_n 0,2 ± 5 %, Sicherheit)
"""
import json
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def main():
    import numpy as np
    import pyvista as pv
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from ablauf import bedienung as B
    work = tempfile.mkdtemp(prefix="fem_ub2t_")
    ini_pfad = os.path.join(work, "recent.ini")
    _ini = QSettings(ini_pfad, QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: QSettings(ini_pfad, QSettings.IniFormat))
    M.MainWindow._autosave_path = lambda self: os.path.join(work, "autosave.json")
    meldungen = []

    def _meldung(art):
        return staticmethod(lambda *a, **k: (meldungen.append((art, str(a[1]), str(a[2]))), QMessageBox.Ok)[1])
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, _meldung(n_))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QMessageBox.exec = lambda self_, *a, **k: (meldungen.append(("exec", self_.text(), self_.informativeText() + "|" + self_.detailedText())), 0)[1]
    B.installiere()
    QMessageBox.exec = lambda self_, *a, **k: (meldungen.append(("exec", self_.text(), self_.informativeText() + "|" + self_.detailedText())), 0)[1]

    def kopie(name):
        ziel = os.path.join(work, name)
        shutil.copytree(os.path.join(ROOT, "beispiele", name.lower() if name != "Kragbalken" else "kragbalken"), ziel)
        return ziel

    def laden(w, ordner, projekt):
        B.datei_vorgeben(os.path.join(ordner, projekt))
        w.load_btn.click()
        B.verarbeite(8)

    # ============================================================================ C  N157 Theme (vor allem anderen: frische Einstellungen)
    w0 = M.MainWindow()
    w0.show()
    B.verarbeite(5)
    check("C Start ohne gespeicherte Wahl: dunkel", w0.is_dark is True)
    w0.toggle_theme()
    check("C Umschalten auf hell: Fenster hell", w0.is_dark is False)
    w1 = M.MainWindow()
    w1.show()
    B.verarbeite(5)
    check("C Neustart (neues Fenster, gleiche Einstellungen): hell bleibt", w1.is_dark is False and w1.styleSheet() == M.LIGHT_QSS,
          f"is_dark={w1.is_dark}")
    check("C 3D-Hintergrund passt zum hellen Theme (weiß)", getattr(w1, "_bg_is_white", None) is True)
    w1.toggle_theme()
    w2 = M.MainWindow()
    w2.show()
    B.verarbeite(5)
    check("C Zurück auf dunkel: Neustart dunkel", w2.is_dark is True and w2.styleSheet() == M.DARK_QSS)
    w0.close(); w1.close()

    w = w2
    # ============================================================================ F  N146 Auswahlfeld
    kb = kopie("Kragbalken")
    laden(w, kb, "Kragbalken.json")
    n_presets = len(M.RESOLUTION_PRESETS)
    check("F Auswahlfeld hat den Eintrag „Benutzerdefiniert“ hinter den Presets", w.res_preset_combo.count() == n_presets + 1
          and w.res_preset_combo.itemText(n_presets).startswith("Benutzerdefiniert"))
    w.res_preset_combo.setCurrentIndex(1)
    B.verarbeite(3)
    k_grob = w.res_spinbox.value()
    check("F Preset „Grob“ setzt die Kante und bleibt stehen", w.res_preset_combo.currentIndex() == 1 and k_grob > 8, f"Kante {k_grob}")
    w.res_spinbox.setValue(k_grob + 7)
    B.verarbeite(3)
    check("F Kante von Hand geändert → „Benutzerdefiniert“", w.res_preset_combo.currentIndex() == n_presets,
          w.res_preset_combo.currentText())
    kante_hand = w.res_spinbox.value()
    w.res_preset_combo.setCurrentIndex(n_presets)
    B.verarbeite(3)
    check("F „Benutzerdefiniert“ wählen ändert die Kante nicht", w.res_spinbox.value() == kante_hand)
    w.res_preset_combo.setCurrentIndex(2)
    B.verarbeite(3)
    check("F anderes Preset setzt die Kante neu", w.res_preset_combo.currentIndex() == 2 and w.res_spinbox.value() != kante_hand)
    w.res_spinbox.setValue(k_grob)
    B.verarbeite(3)
    check("F Kante = Kante von „Grob“ von Hand eingetippt → Feld zeigt „Grob“", w.res_preset_combo.currentIndex() == 1)
    w.res_spinbox.setValue(k_grob + 3)
    B.verarbeite(3)
    w.project_file = os.path.join(work, "F_projekt.json")
    w.save_project_files(direkt=True)
    pfile = w.project_file
    w9 = M.MainWindow()
    w9.show()
    B.verarbeite(5)
    laden(w9, os.path.dirname(pfile), os.path.basename(pfile))
    check("F Speichern und Laden: „Benutzerdefiniert“ und Kante bleiben", w9.res_preset_combo.currentIndex() == n_presets
          and w9.res_spinbox.value() == k_grob + 3, f"{w9.res_preset_combo.currentText()} / {w9.res_spinbox.value()}")
    w9.close()
    w.res_preset_combo.setCurrentIndex(1)
    B.verarbeite(3)

    # ============================================================================ A  N147 Export mit Topologie-Form
    box = pv.Box(bounds=(0, 20, 0, 10, 0, 5)).triangulate().subdivide(2)
    sollvol = 20 * 10 * 5
    orig_teile = list(w.cad_parts)
    form = {"name": "Topologie-Form", "shape": None, "mesh": box.copy(), "topology": True}
    w.cad_parts = [form]
    n0 = len(meldungen)
    p_step = os.path.join(work, "form.step")
    r = w.on_export_step(p_step)
    check("A1 Exportieren (STEP) mit Form-Bauteil ohne CAD-Körper: Datei entsteht", r == p_step and os.path.isfile(p_step)
          and os.path.getsize(p_step) > 1000, f"{os.path.getsize(p_step) if os.path.isfile(p_step) else 0} Byte")
    check("A1 keine Fehlermeldung (kein „NoneType“)", not any("NoneType" in (m[1] + m[2]) or "wrapped" in (m[1] + m[2]) for m in meldungen[n0:]),
          str(meldungen[n0:])[:200])
    from src.geometry.importer import load_step_parts
    teile = load_step_parts(p_step)
    vol = abs(float(teile[0]["shape"].volume)) if teile else 0.0
    check("A2 STEP lädt wieder: 1 Körper, Volumen stimmt", len(teile) == 1 and abs(vol - sollvol) / sollvol < 1e-3, f"{vol:.2f} mm³ (Soll {sollvol})")
    p_stl = os.path.join(work, "form.stl")
    r = w.on_export_step(p_stl)
    s = pv.read(p_stl) if os.path.isfile(p_stl) else None
    check("A3 Exportieren als STL: Datei entsteht und lädt wieder", r == p_stl and s is not None and s.n_cells == box.n_cells
          and abs(abs(float(s.volume)) - sollvol) / sollvol < 1e-3, f"{0 if s is None else s.n_cells} Dreiecke")
    # offene (nicht geschlossene) Fläche: verständliche Meldung, kein Python-Text im Hauptsatz
    offen = box.copy()
    offen.remove_cells([0, 1], inplace=True)
    w.cad_parts = [{"name": "Form", "shape": None, "mesh": offen, "topology": True}]
    n0 = len(meldungen)
    r = w.on_export_step(os.path.join(work, "offen.step"))
    txt = [m for m in meldungen[n0:] if m[0] == "exec"]
    check("A4 nicht geschlossene Form: Meldung verständlich (nennt STL), Hauptsatz ohne Python-Text",
          r is None and txt and "geschlossen" in txt[0][1] and "STL" in txt[0][2].split("|")[0] and "Error" not in txt[0][1] and "NoneType" not in txt[0][1],
          str(txt)[:240])
    # Rückfrage bei vorhandener, noch nicht übernommener Form: „optimierte Form“ → Weg der Topologie, Datei mit der Form
    w.cad_parts = orig_teile
    w.topology_result = {"surface": box.copy()}
    p3 = os.path.join(work, "frage_form.stl")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (p3, "STL Dateien (*.stl)"))
    antworten = []

    def exec_wahl(self_, *a, **k):
        antworten.append(self_.text())
        self_._wahl = next((b for b in self_.buttons() if b.text().startswith("Die optimierte Form")), None)
        return 0
    orig_exec, orig_clicked = QMessageBox.exec, QMessageBox.clickedButton
    QMessageBox.exec = exec_wahl
    QMessageBox.clickedButton = lambda self_: getattr(self_, "_wahl", None)
    try:
        r = w.on_export_step()
    finally:
        QMessageBox.exec, QMessageBox.clickedButton = orig_exec, orig_clicked
    check("A5 Exportieren mit vorhandener Topologie-Form fragt nach und schreibt die Form",
          bool(antworten) and "optimierte Form" in antworten[0] and r == p3 and os.path.isfile(p3) and pv.read(p3).n_cells == box.n_cells,
          str(antworten)[:120])
    w.topology_result = None
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))

    # ============================================================================ B  N148 Berichtsversion
    from src.postprocessing import bericht as BR
    from src.version import PROGRAMM_VERSION
    v = BR.programmversion()
    check("B Programmversion im Bericht = src/version.py (mit Git)", v.startswith(PROGRAMM_VERSION) and "nicht ermittelbar" not in v, v)
    git_alt = BR._git
    BR._git = lambda *a: ""
    try:
        v2 = BR.programmversion()
    finally:
        BR._git = git_alt
    check("B ohne Git: Version bleibt (nicht „nicht ermittelbar“)", v2 == PROGRAMM_VERSION, v2)
    quelle = open(os.path.join(ROOT, "src", "postprocessing", "bericht.py"), encoding="utf-8").read()
    check("B Abschnitt 5.5 nennt die Version dieses Berichts mit, wenn sie von der geprüften abweicht",
          "Dieser Bericht wurde mit Programmversion" in quelle)

    # ============================================================================ D  N140 Kontaktzeile
    from src.fenster.hilfen import stellen_fmt, ue
    # RR2: seit BF3 (dcd0233) zeigt das Programm das Dezimalkomma; seit EX3 (d00340f) heißt es „Normalkraft (Summe)“
    check("D stellen_fmt: 0,656 N → 3 gültige Stellen, 25 N → ganzzahlig", ue(0.656, "F", stellen_fmt(0.656, ".0f")) == "0,656 N"
          and ue(25.4, "F", stellen_fmt(25.4, ".0f")) == "25 N", ue(0.656, "F", stellen_fmt(0.656, ".0f")))
    w.contacts = [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.2, "search": 1.0, "close_gap": 0.001}]
    w.computed_results = {"contact": {"summary": [{"index": 0, "slave": 0, "master": 1, "type": "frictional", "normal_force": 3.279,
                                                   "friction_force": 0.6555, "closed_area": 3.0, "area": 51.0, "max_pressure": 5.5}]}}
    w._show_contact_summary()
    zeilen = [w.eval_model.item(i).text() for i in range(w.eval_model.rowCount()) if w.eval_model.item(i).data() == "contact_result"]
    check("D Kontaktzeile: „Normalkraft (Summe) 3,28 N, Reibkraft 0,655 N“ (nicht 3 N / 1 N)",
          bool(zeilen) and "Normalkraft (Summe) 3,28 N" in zeilen[0] and "Reibkraft 0,655 N" in zeilen[0],
          zeilen[0][:160] if zeilen else "keine Zeile")
    w.computed_results = None
    w.contacts = []

    # ============================================================================ E  N139 Pfad-Diagramm und Schnitt; G  N143 Reiter
    laden(w, kb, "Kragbalken.json")
    t0 = time.perf_counter()
    w.on_solve()
    B.verarbeite(10)
    B.warte(lambda: getattr(w, "computed_displacements", None) is not None and not getattr(w, "_solving", False), 600)
    print(f"      (Kragbalken Rapid {time.perf_counter() - t0:.1f} s)", flush=True)
    w.set_reiter(5)
    B.verarbeite(10)
    bb = np.asarray(w.cad_parts[0]["mesh"].bounds, float)
    p0 = np.array([bb[0] + 0.2 * (bb[1] - bb[0]), 0.5 * (bb[2] + bb[3]), bb[5]])
    p1 = np.array([bb[0] + 0.8 * (bb[1] - bb[0]), 0.5 * (bb[2] + bb[3]), bb[5]])
    for p_ in (p0, p1):
        w._path_add_point(p_)
    B.verarbeite(5)
    d_erst = getattr(w, "_path_dialog", None)
    check("E Pfad (2 Punkte): Diagramm geöffnet (ausdrücklicher Wunsch)", d_erst is not None and d_erst.isVisible())
    d_erst.close()
    B.verarbeite(3)
    alle = lambda: [d for d in app.topLevelWidgets() if isinstance(d, QDialog) and d.windowTitle().startswith("Pfad:") and d.isVisible()]
    w._path_neu_bestimmen()                      # was ein Klick im Schnittmenü auslöst
    B.verarbeite(5)
    check("E Klick im Schnittmenü (Pfad neu bestimmen) öffnet das geschlossene Diagramm NICHT wieder", len(alle()) == 0, f"{len(alle())} offen")
    w._show_path_dialog(*w._path_last[:3], w._path_last[3], w._path_last[4], w._path_last[5], w._path_sp)
    n_vorher = len(alle())
    w._path_neu_bestimmen()
    B.verarbeite(5)
    check("E offenes Diagramm wird ersetzt, nicht vermehrt (1 offen)", n_vorher == 1 and len(alle()) == 1, f"{n_vorher} → {len(alle())}")
    for d in alle():
        d.close()
    B.verarbeite(3)
    try:                                         # echter Schnittklick: Schnitt ein und aus
        w.clip_action_btn.click()
        B.verarbeite(10)
        w.clip_action_btn.click()
        B.verarbeite(10)
        check("E Schnitt ein/aus (echter Klick) öffnet kein Pfad-Diagramm", len(alle()) == 0, f"{len(alle())} offen")
    except Exception as e:                       # noqa: BLE001
        check("E Schnitt ein/aus (echter Klick) öffnet kein Pfad-Diagramm", False, str(e)[:100])
    w.set_path_mode("gerade")
    B.verarbeite(5)
    check("E Pfad-Art wählen (ausdrücklich) zeigt das Diagramm", len(alle()) == 1, f"{len(alle())} offen")
    for d in alle():
        d.close()

    # G  N143: Exact-Referenzlauf (Rapid) → Reiter bleibt
    w.set_modus("praezise")
    w.praezise_einst["aus_voxel"] = True
    w._results_stale = True                      # Rapid-Ergebnis veraltet → der Vorlauf rechnet Rapid neu
    w.set_reiter(3)
    B.verarbeite(10)
    reiter_vorher = w._reiter
    w._rapid_vorlauf_fuer_netz()
    B.verarbeite(10)
    check("G Referenzlauf (Rapid) vor dem Vernetzen: Reiter „Netz“ bleibt stehen (nicht Ergebnisse)",
          reiter_vorher == 3 and w._reiter == 3 and getattr(w, "computed_displacements", None) is not None
          and w.modus == "praezise", f"Reiter {reiter_vorher} → {w._reiter}, Modus {w.modus}")
    w.set_modus("schnell")

    # ============================================================================ H  N136/N142/N153 Beispiel Schnapphaken
    sh = kopie("Schnapphaken")
    laden(w, sh, "Schnapphaken.json")
    check("H N136 Exact-Ergebnis des Beispiels wird mitgeladen und gilt nicht als veraltet",
          getattr(w, "praezise_ergebnis", None) is not None and not w._praezise_stale, f"stale={w._praezise_stale}")
    import src.projektformat as PF
    s0, ver0 = w._praezise_pruefsumme(), PF.PROGRAMM_VERSION
    PF.PROGRAMM_VERSION = "9.9.9"
    try:
        s1 = w._praezise_pruefsumme()
    finally:
        PF.PROGRAMM_VERSION = ver0
    check("H Prüfsumme „Ergebnis veraltet“ hängt nicht von der Programmversion ab (nach einem Update bleiben Ergebnisse gültig)", s0 == s1 and s0)
    pm = w.part_materials
    re_ok = all(float((pm.get(i) or {}).get("Re") or 0) > 0 for i in (0, 1))
    check("H N142 Streckgrenzen PA6 und Stahl im Beispiel eingetragen", re_ok, str({i: (pm.get(i) or {}).get("Re") for i in (0, 1)}))
    wk = {}
    for modus in ("schnell", "praezise"):
        w.modus = modus
        wk[modus] = w._pruefpunkte_kontakt()
    w.modus = "schnell"
    check("H N153 Prüfliste Kontakt: keine Warnung am ausgelieferten Beispiel (Rapid und Exact)",
          not any(len(v) for v in wk.values()), str({k: [str(getattr(q, 'text', q))[:70] for q in v] for k, v in wk.items()}))
    d = json.load(open(os.path.join(sh, "beispiel.json"), encoding="utf-8"))
    check("H N135 Beschreibung erklärt die 3 mm (Rastpunkt bei 5 mm)", "5 mm" in json.dumps(d, ensure_ascii=False) and "3 mm" in json.dumps(d, ensure_ascii=False))
    t0 = time.perf_counter()
    w.on_solve()
    B.verarbeite(20)
    B.warte(lambda: getattr(w, "computed_displacements", None) is not None and not getattr(w, "_solving", False), 1800)
    zeit = time.perf_counter() - t0
    res = w.computed_results
    summ = ((res.get("contact") or {}).get("summary") or [{}])[0]
    fn, fr = float(summ.get("normal_force", np.nan)), float(summ.get("friction_force", np.nan))
    check("H Rapid-Rechnung am Beispiel: F_R/F_n = 0,2 ± 5 %", abs(fr / fn - 0.2) <= 0.01, f"{fr / fn:.4f}, {zeit:.1f} s")
    texte = []

    def sammle(item):
        texte.append(item.text())
        for i in range(item.rowCount()):
            sammle(item.child(i))
    for i in range(w.eval_model.rowCount()):
        sammle(w.eval_model.item(i))
    sicher = [t for t in texte if "Sicherheit" in t]
    check("H N142 Ergebnisliste zeigt die kleinste Sicherheit (nicht „nicht bestimmt“)",
          bool(sicher) and not any("nicht bestimmt" in t and "Sicherheit" in t for t in texte), str(sicher[:2])[:160])

    ok = all(ERG)
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden", flush=True)
    sys.stdout.flush()
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
