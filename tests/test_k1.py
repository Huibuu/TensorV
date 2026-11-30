# testart: gpu
"""Paket K1 (N13/F18): Abbruch der Rechnung, Werkstoffbibliothek, spröde Werkstoffe, alte Projekte.
Aufruf: venv\\Scripts\\python.exe tests\\test_k1.py      (GPU: rechnet einen kleinen Fall wie im GUI)

Geprüft:
  * Bibliothek: mitgelieferte Datei, eigener Werkstoff speichern/lesen/löschen (Benutzerordner per Umgebungsvariable
    auf ein Temp-Verzeichnis gelegt), mitgelieferte Namen nicht überschreibbar, Grauguss = spröde mit Rm, ohne Re
  * Festigkeit: spröde → Rm, alte Projekte (sprod + Re) → Re bleibt die Festigkeit
  * Abbruch: Knopf während der PCG-Iteration → keine Ergebnisse, Meldung, Fenster/Bedienelemente zurück, Schwerkraft-
    Randbedingung entfernt; danach rechnet dieselbe Oberfläche normal
  * Spröde Auswertung: Sicherheitsfelder nach größter Hauptspannung gegen Rm
  * Alte Projekte laden (Zuordnung der Bauteilnamen über den Index)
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


work = tempfile.mkdtemp(prefix="fem_k1_")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "eigene", "werkstoffe_eigene.json")
try:
    # ------------------------------------------------------------------ Bibliothek
    from src import materials as MT
    db = MT.bibliothek()
    n_mit = sum(len(d) for d in db.values())
    # WD1 (v5.1.0): + PA66-GF30 und Kategorie Elastomere (5) – Inhalt der Bibliothek, Doku 52 § 3
    check("Bibliothek: mitgelieferte Werkstoffe aus JSON (28 Einträge, 3 Kategorien)",
          n_mit == 28 and set(db) == {"Metalle", "Kunststoffe", "Elastomere"}, n_mit)
    s235 = db["Metalle"]["Baustahl (S235JR)"]
    check("Bibliothek: Baustahl unverändert (E 210000, ν 0,3, ρ 7,85, Re 235)",
          (s235["E"], s235["nu"], s235["rho"], s235["Re"]) == (210000.0, 0.3, 7.85, 235.0), s235)
    gg = db["Metalle"]["Grauguss"]
    check("Grauguss: spröde, Rm statt Re", gg.get("sprod") is True and gg.get("Rm") == 200.0 and "Re" not in gg, gg)
    check("Festigkeit: Grauguss → (Rm, spröde)", MT.festigkeit(gg) == (200.0, True, "Rm"), MT.festigkeit(gg))
    check("Festigkeit: Baustahl → (Re, duktil)", MT.festigkeit(s235) == (235.0, False, "Re"))
    check("Festigkeit: altes Projekt (sprod + Re 150, kein Rm) → Re gilt als Festigkeit",
          MT.festigkeit({"E": 1e5, "nu": 0.26, "sprod": True, "Re": 150.0}) == (150.0, True, "Rm"))
    check("Festigkeit: ohne Angabe → None", MT.festigkeit({"E": 1e5, "nu": 0.3})[0] is None)

    MT.eigenen_speichern("Mein Guss", {"E": 90000, "nu": 0.27, "rho": 7.1, "Rm": 300, "sprod": True})
    MT.eigenen_speichern("Mein Stahl", {"E": 205000, "nu": 0.3, "rho": 7.8, "Re": 355}, kategorie="Metalle")
    db2 = MT.bibliothek()
    check("Eigene Werkstoffe: Datei im Benutzerordner angelegt", os.path.exists(MT.eigene_datei()))
    check("Eigener Werkstoff erscheint in „Eigene“ mit Rm/sprod und Kennzeichen",
          db2["Eigene"]["Mein Guss"]["Rm"] == 300.0 and db2["Eigene"]["Mein Guss"]["sprod"] and db2["Eigene"]["Mein Guss"]["eigen"])
    check("Eigener Werkstoff in vorhandener Kategorie (Metalle)", db2["Metalle"]["Mein Stahl"]["Re"] == 355.0)
    check("Mitgelieferte Werkstoffe unverändert", all(db[c][n] == {k: v for k, v in db2[c][n].items() if k != "eigen"}
                                                      for c in db for n in db[c]))
    try:
        MT.eigenen_speichern("Grauguss", {"E": 1, "nu": 0.3, "rho": 1})
        check("Mitgelieferter Name nicht überschreibbar", False)
    except ValueError:
        check("Mitgelieferter Name nicht überschreibbar", True)
    for schlecht in ({"E": -5, "nu": 0.3, "rho": 7}, {"E": 1e5, "nu": 0.7, "rho": 7}):
        try:
            MT.eigenen_speichern("Quatsch", schlecht)
            check(f"Ungültiger Werkstoff abgelehnt {schlecht}", False)
        except ValueError:
            check(f"Ungültiger Werkstoff abgelehnt {schlecht}", True)
    # TN1 (veralteter Test, gewollt seit WS2): ein eigener Werkstoff steht immer unter „Eigene“ UND in seiner Kategorie; die Gruppe
    # „Eigene“ bleibt deshalb, solange „Mein Stahl“ (Kategorie Metalle) da ist. Geprüft wird, dass nur der gelöschte verschwindet.
    check("Eigenen löschen", MT.eigenen_loeschen("Mein Guss") and "Mein Guss" not in MT.bibliothek().get("Eigene", {})
          and "Mein Guss" not in MT.bibliothek()["Metalle"] and "Mein Stahl" in MT.bibliothek()["Metalle"]
          and "Mein Stahl" in MT.bibliothek()["Eigene"])
    check("Letzten Eigenen löschen: Gruppe „Eigene“ verschwindet, Mitgelieferte unverändert",
          MT.eigenen_loeschen("Mein Stahl") and "Eigene" not in MT.bibliothek() and "Mein Stahl" not in MT.bibliothek()["Metalle"]
          and sum(len(d) for d in MT.bibliothek().values()) == n_mit)
    MT.eigenen_speichern("Mein Stahl", {"E": 205000, "nu": 0.3, "rho": 7.8, "Re": 355}, kategorie="Metalle")
    open(MT.eigene_datei(), "w", encoding="utf-8").write("{kaputt")
    check("Beschädigte Benutzerdatei: mitgelieferte Liste bleibt nutzbar", len(MT.bibliothek()["Metalle"]) == 9)
    os.remove(MT.eigene_datei())

    # ------------------------------------------------------------------ GUI: Abbruch
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    app = QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    import src.progress_window as PW
    check("MATERIAL_DB in main kommt aus der Bibliothek", M.MATERIAL_DB["Metalle"]["Grauguss"].get("sprod") is True)

    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T01_Zugstab_Kraft.json"), encoding="utf-8"))
    d["cad_path"] = os.path.join(cases, d["cad_path"])
    d["resolution"] = 60
    proj = os.path.join(work, "T01.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (proj, ""))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    meldungen = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda parent, title, text, *a, _n=n, **k: meldungen.append((_n, title, text))))
    w = M.MainWindow()
    w.on_load_project()
    check("Projekt geladen (Voxelnetz da)", bool(w.actors.get("voxel")))

    # Altes Projekt: Zuordnung über den Index – Bauteilnamen kommen aus den Bauteilen, nicht aus dem Projekt
    names = w._part_names()
    check("Alte Projektdatei (ohne Bauteilnamen): Namen vorhanden", len(names) >= 1 and all(isinstance(x, str) and x for x in names), names)

    # Abbruch-Knopf: nach der 3. PCG-Iteration „klicken“
    orig_iter = PW.SolveProgress.iteration
    stand = {"n": 0, "knopf_sichtbar": None}

    def iter_mit_klick(self, it, rel, tol=None):
        stand["n"] += 1
        if stand["knopf_sichtbar"] is None:
            stand["knopf_sichtbar"] = not self.hart_box.isHidden()
        if stand["n"] == 3:
            self.hart_btn.click()
        return orig_iter(self, it, rel, tol)
    PW.SolveProgress.iteration = iter_mit_klick
    bcs_vorher = len(w.bcs)
    w.on_solve()
    PW.SolveProgress.iteration = orig_iter
    check("Abbruch: Knopf war während der Rechnung sichtbar", stand["knopf_sichtbar"] is True)
    check("Abbruch: Rechnung stoppte bald nach dem Klick (nicht bis zur Konvergenz)", 3 <= stand["n"] <= 4, stand["n"])
    check("Abbruch: kein Ergebnis übernommen", w.computed_results is None and not w.load_case_results)
    check("Abbruch: Meldung in der Statuszeile", "abgebrochen" in w.statusBar().currentMessage().lower(),
          w.statusBar().currentMessage())
    check("Abbruch: Bedienelemente wieder frei, Fortschrittsfenster entfernt",
          w.main_dock.isEnabled() and w.top_bar.isEnabled() and w._progress is None and w.central_stack.currentIndex() == 0)
    check("Abbruch: Randbedingungen unverändert (keine Schwerkraft-Reste)", len(w.bcs) == bcs_vorher and
          not any(b.get("key") == "global_gravity" for b in w.bcs))
    check("Abbruch: kein Fehlerdialog", not [m for m in meldungen if m[0] == "critical"], meldungen)

    # danach normal rechnen
    w.on_solve()
    r = w.computed_results
    check("Nach dem Abbruch rechnet die nächste Rechnung normal und konvergiert",
          r is not None and bool(r.get("converged", True)) and r.get("iterations", 0) > 4, None if r is None else r.get("iterations"))

    # ------------------------------------------------------------------ spröde Auswertung am echten Ergebnis
    vm_ = w.actors["voxel"][0].mapper.GetInput()
    s1max = float(np.nanmax(vm_.point_data["Hauptspannung S1 (MPa)"]))
    vmmax = float(np.nanmax(vm_.point_data["Spannung Von-Mises (MPa)"]))
    w.material.update({"E": 100000.0, "nu": 0.26, "rho": 7.2, "Rm": 200.0, "sprod": True})
    w.material.pop("Re", None)
    w._add_safety_fields(vm_)
    z = w._safety_summary[0]
    check("Spröde Auswertung: Bezugsspannung = größte Hauptspannung S1", z["brittle"] and abs(z["vm_max"] - s1max) < 1e-6 * max(1.0, s1max)
          and z["kennwert"] == "Rm", f"S1 {s1max:.3f}, vM {vmmax:.3f}, Eintrag {z}")
    check("Spröde Auswertung: Auslastung = 100·S1/Rm, Sicherheit = Rm/S1", abs(z["util"] - 100 * s1max / 200.0) < 1e-6 * 100
          and abs(z["sf"] - min(200.0 / s1max, M.SAFETY_CAP)) < 1e-9, f"{z['util']:.3f} %, {z['sf']:.3f}")
    check("Spröde Auswertung: Sicherheitsfeld nutzt S1 (Maximum Auslastung)",
          abs(float(np.nanmax(vm_.point_data[M.UTIL_NAME])) - 100 * s1max / 200.0) < 1e-6 * 100)
    w._update_yield_lamp()
    check("Spröde Ampel nennt Zugfestigkeit/σ1", "Zugfestigkeit" in w.yield_lamp.text() and "σ1" in w.yield_lamp.text(),
          w.yield_lamp.text()[:120])
    w.material.update({"Re": 235.0})
    w.material.pop("sprod", None); w.material.pop("Rm", None)
    w._add_safety_fields(vm_)
    z = w._safety_summary[0]
    check("Duktil (Gegenprobe): weiter Von-Mises gegen Re", (not z["brittle"]) and abs(z["vm_max"] - vmmax) < 1e-6 * max(1.0, vmmax)
          and z["kennwert"] == "Re", z)
    from src.preflight import pruefe_modell
    w.material.pop("Re", None); w.material.update({"sprod": True, "Rm": 200.0})
    titel = [i["title"] for i in pruefe_modell(w)]
    check("Modellprüfung: spröder Werkstoff mit Rm → kein Hinweis „keine Streckgrenze“", "Keine Streckgrenze hinterlegt" not in titel, titel)

    # ------------------------------------------------------------------ Materialdialog: Grauguss wählen → spröde, Rm, keine Re
    from PySide6.QtWidgets import QComboBox, QDialog, QCheckBox
    dialog_exec_orig = QDialog.exec
    dlg_info = {}

    def fake_exec(self):
        if self.windowTitle() != "Material definieren":
            return dialog_exec_orig(self)
        combos = self.findChildren(QComboBox)
        cat = next(c for c in combos if c.findText("Manuell") >= 0)
        cat.setCurrentText("Metalle")
        mat = next(c for c in combos if c.findText("Grauguss") >= 0)
        mat.setCurrentText("Grauguss")
        cb = next(c for c in self.findChildren(QCheckBox) if "Spröder" in c.text())
        dlg_info["sprod_gesetzt"] = cb.isChecked()
        dlg_info["kategorien"] = [cat.itemText(i) for i in range(cat.count())]
        return QDialog.Accepted
    QDialog.exec = fake_exec
    try:
        for k_ in ("Re", "Rm", "sprod"):
            w.material.pop(k_, None)
        w.on_material(None)
    finally:
        QDialog.exec = dialog_exec_orig
    check("Materialdialog: Grauguss übernimmt sprod + Rm 200 und keine Streckgrenze",
          dlg_info.get("sprod_gesetzt") is True and w.material.get("sprod") is True and w.material.get("Rm") == 200.0
          and "Re" not in w.material, (dlg_info, w.material))
finally:
    shutil.rmtree(work, ignore_errors=True)

print("GESAMT:", "PASS" if ok else "FAIL", flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
