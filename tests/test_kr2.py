# testart: gpu
"""KR2: Kontaktrechnung – Frühabbruch ohne Fortschritt, Anfangsüberschneidung, neue Nachbarflächen im Kontakt (Befund N4c,
Doku 59; Doku 25 § 4, Doku 33 „KR2“).

Fall P18_Schnapphaken (<Referenzordner>, Kopie), Rapid wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve):
  A. Geometrie anpassen, „Offset“ der oberen Hakenfläche +0,5 mm (Weg des Nutzers): die beiden neu gebauten Rundungen der
     Hakenspitze bleiben Kontaktflächen (vorher fielen sie weg); „Aufdicken“ +0,5 mm: die neuen Seitenflächen kommen dazu.
  B. Rapid-Rechnung nach Offset +0,5 mm: der Haken steckt schon vor der Bewegung im Block → Warnung „Bauteile überschneiden sich
     am Anfang“, Kontaktrunden ohne Fortschritt → höchstens STILL_RUNDEN Runden je Versuch, Teilergebnis mit Meldung
     „vorzeitig beendet“ statt 150 Runden je Teilschritt (vorher > 15 min ohne Ende).
  D. Form des Nutzers (Skizze 07.11.: Rastnase vorn 0,5 mm höher, Schräge verlängert, Voxelzahl 299 874 wie im Protokoll),
     Modell austauschen: die drei neuen Flächen kommen in den Kontakt; ohne sie Frühabbruch (vorher 150 Runden je Teilschritt),
     mit ihnen rechnet die Form durch und rastet ein.
  C. Unveränderte P18 (gutartig): keine Überschneidungswarnung, kein Abbruch, eingerastet (Lagerkraft 0), konvergiert.
Dauer ~7 min (RTX 3070 Laptop). Aufruf: venv\\Scripts\\python.exe tests\\test_kr2.py
"""
import os
import re
import sys
import time
import shutil
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
ERG = []
REFERENZ = r"<Referenzordner>\P18_Schnapphaken"


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


class Mitschrift:
    """stdout mitschreiben (Ausgaben des Lösers) und weiterreichen."""

    def __init__(self, ziel):
        self.ziel, self.text = ziel, []

    def write(self, s):
        self.text.append(s)
        return self.ziel.write(s)

    def flush(self):
        self.ziel.flush()

    def __getattr__(self, k):
        return getattr(self.ziel, k)


def rastnase_hoeher(H, aus):
    """P18-Haken wie die Skizze des Nutzers (07.11.2026): Rastnase vorn senkrecht um H höher, Schräge (30°) in derselben Ebene
    verlängert, oben bleibt ein schmaler Rest (H = 0,5: 0,13 mm). STEP mit beiden Bauteilen in gleicher Reihenfolge."""
    from build123d import import_step, export_step, Compound, Polyline, make_face, extrude, Plane
    teile = import_step(os.path.join(REFERENZ, "P18_Schnapphaken_model.stp")).solids()
    haken = min(teile, key=lambda s: s.bounding_box().min.X)
    x_von_z = lambda z: 19.107 - (0.866 / 0.5) * (z - 0.515)          # Schräge durch (19,107; 0,515), Normale (0,5; 0,866)
    pts = [(17.268, 0.9), (17.268, 1.0 + H), (x_von_z(1.0 + H), 1.0 + H), (x_von_z(0.9), 0.9)]
    xz = Plane(origin=(0, 0, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))
    keil = extrude(make_face(Polyline(*[xz.from_local_coords(p) for p in pts], close=True)), amount=4.0, dir=(0, 1, 0))
    neu = (haken + keil).clean()
    neu = neu.solids()[0] if hasattr(neu, "solids") else neu
    export_step(Compound(children=[neu if s is haken else s for s in teile]), aus)


def main(teil):
    import numpy as np
    from PySide6.QtWidgets import QApplication, QMessageBox, QDialog
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    import src.model_swap_dialog as MSD
    from src.geometry_edit_dialog import GeometryEditDialog, TOOLS
    from src.physics import solver as S
    meldungen = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, a[1] if len(a) > 1 else "",
                                                                                      a[2] if len(a) > 2 else ""))))

    class Auto:                                       # Zuordnungsdialog: Vorschläge annehmen
        gezeigt = []

        def __init__(self, plans, new_faces, bcs, *a, **k):
            self.plans, self.decisions = plans, {}
            Auto.gezeigt = [p for p in plans if p.status != "auto"]

        def exec(self):
            for p in self.plans:
                if p.status != "auto":
                    self.decisions[p.bc_index] = list(p.new_indices)
            return QDialog.Accepted
    MSD.ModelSwapDialog = Auto

    ziel = tempfile.mkdtemp(prefix="test_kr2_")
    for f in os.listdir(REFERENZ):
        if os.path.isfile(os.path.join(REFERENZ, f)):
            shutil.copy2(os.path.join(REFERENZ, f), ziel)
    projekt = os.path.join(ziel, "P18_Schnapphaken.json")

    def neu_laden():
        w = M.MainWindow()
        w._show_error_dialog = lambda title, short_text, details="": meldungen.append(("critical", title, short_text))
        w.update_results_visualization = lambda *a, **k: None
        w.load_project_file(projekt)
        return w

    def anpassen(w, werkzeug, wert):
        """Obere Hakenfläche (Normale +z, z = 1) mit „Offset“ bzw. „Aufdicken“ um wert mm."""
        dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
        st = dlg.state
        j = [f.index - st["offsets"][0] for f in st["faces"] if f.part_idx == 0 and f.normal is not None
             and abs(f.normal[2] - 1.0) < 1e-6 and abs(f.centroid[2] - 1.0) < 1e-6][0]
        idx = [k for k, t in enumerate(TOOLS) if t[0] == werkzeug][0]
        dlg.tool_combo.setCurrentIndex(idx)
        (dlg.off_val if werkzeug == "offset" else dlg.thick_val).setValue(wert)
        dlg.sel_part, dlg.sel_ids = 0, [j]
        dlg._run()
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 150:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()
        ok = "Fertig" in dlg.busy_label.text()
        dlg._accept()
        w._apply_geometry_edit(dlg.result)
        return ok

    def freigeben(w_):
        """Fenster samt Ergebnis (Stellungen ~0,4 GB) schließen – sonst meldet die Modellprüfung zu wenig Arbeitsspeicher."""
        import gc
        w_.computed_results = None
        w_.close()
        w_.deleteLater()
        app.processEvents()
        gc.collect()

    def zylinder_im_kontakt(w):
        return sorted(h for h in w.contacts[0]["faces_a"] if h.startswith("CYLINDER"))

    def rechnen(w):
        alt = sys.stdout
        sys.stdout = mit = Mitschrift(alt)
        n0 = len(meldungen)
        t0 = time.perf_counter()
        try:
            w.computed_results = None
            w.on_solve()
        finally:
            sys.stdout = alt
        text = "".join(mit.text)
        runden, folge = [], 0
        for z in text.splitlines():                   # Runden je Versuch (Zähler beginnt je Teilschritt bei 1)
            m = re.match(r"Kontakt-Iteration (\d+)", z)
            if m:
                folge = int(m.group(1))
                runden.append(folge)
        return w.computed_results or {}, time.perf_counter() - t0, max(runden or [0]), meldungen[n0:]

    # ------------------------------------------------------------ C) unveränderte P18 (gutartig)
    if teil == "C":
        w3 = neu_laden()
        res3, dt3, rmax3, msg3 = rechnen(w3)
        titel3 = [mw.get("title") for mw in res3.get("model_warnings") or [] if isinstance(mw, dict)]
        sr = res3.get("support_reactions") or []
        F = np.asarray(sr[0]["force"], dtype=float) if sr else np.full(3, np.nan)
        print(f"C: {dt3:.1f} s, längster Versuch {rmax3} Kontakt-Iterationen, Lagerkraft {np.round(F, 4)} N", flush=True)
        check("C1 kein Abbruch, konvergiert", res3.get("abbruch") is None and (res3.get("contact") or {}).get("converged"))
        check("C2 keine Überschneidungswarnung", "Bauteile überschneiden sich am Anfang" not in titel3, str(titel3))
        check("C3 eingerastet: Lagerkraft 0 (±1e-6 N)", bool(np.all(np.abs(F) < 1e-6)), str(F))
        check("C4 keine Meldung", not msg3, str(msg3)[:200])
        freigeben(w3)

    # ------------------------------------------------------------ A) Kontaktflächen nach Offset / Aufdicken
    if teil == "AB":
        w = neu_laden()
        vor = sorted(w.contacts[0]["faces_a"])
        zyl_vor = zylinder_im_kontakt(w)
        check("A1 Offset +0,5 mm ausgeführt", anpassen(w, "offset", 0.5))
        zyl_nach = zylinder_im_kontakt(w)
        print("Rundungen im Kontakt vorher/nachher:", zyl_vor, "→", zyl_nach, flush=True)
        check("A2 Offset: Zahl der Kontaktflächen gleich (Rundungen neu gebaut, aber im Kontakt)",
              len(w.contacts[0]["faces_a"]) == len(vor), f"{len(vor)} → {len(w.contacts[0]['faces_a'])}")
        check("A3 Offset: beide Rundungen der Hakenspitze bleiben Kontaktflächen (neu gebaut)",
              len(zyl_vor) == 2 and len(zyl_nach) == 2 and not set(zyl_vor) & set(zyl_nach), f"{zyl_vor} → {zyl_nach}")
        check("A4 Offset: Kontakt ohne fehlende Fläche, nichts zur Prüfung vorgelegt",
              not w.contacts[0].get("flaechen_fehlen") and not [p for p in Auto.gezeigt if getattr(p, "kontakt", None)])
        w2 = neu_laden()
        check("A5 Aufdicken +0,5 mm ausgeführt", anpassen(w2, "thicken", 0.5))
        n_auf = len(w2.contacts[0]["faces_a"])
        check("A6 Aufdicken: die 4 neuen Seitenflächen gehören zum Kontakt", n_auf == len(vor) + 4, f"{len(vor)} → {n_auf}")
        freigeben(w2)

    # ------------------------------------------------------------ B) Rapid nach Offset +0,5 mm
    if teil == "AB":
        res, dt, rmax, msg = rechnen(w)
        ab = res.get("abbruch")
        print(f"B: {dt:.1f} s, längster Versuch {rmax} Kontakt-Iterationen, Abbruch {ab}", flush=True)
        check("B1 Teilergebnis vorhanden (keine leere Rechnung)", res.get("displacements") is not None)
        check("B2 vorzeitig beendet mit Anteil und Ort", isinstance(ab, dict) and 0.0 < ab.get("anteil", 0) < 1.0
              and ab.get("ort") is not None, str(ab)[:200])
        check(f"B3 höchstens {S.STILL_HART} Kontakt-Iterationen je Versuch, ohne Sprünge {S.STILL_RUNDEN} (vorher bis 150)",
              0 < rmax <= S.STILL_HART, str(rmax))
        check("B4 Rechenzeit unter 3 min (vorher > 15 min ohne Ende)", dt < 180.0, f"{dt:.0f} s")
        titel = [mw.get("title") for mw in res.get("model_warnings") or [] if isinstance(mw, dict)]
        check("B5 Warnung „Bauteile überschneiden sich am Anfang“", "Bauteile überschneiden sich am Anfang" in titel, str(titel))
        kurz, lang = w.konvergenz_meldung()
        check("B6 Meldung nennt „vorzeitig beendet“ und Teilergebnis", "vorzeitig beendet" in kurz and "Teilergebnis" in lang, kurz)
        check("B7 Meldung nennt Ursache und Abhilfe", "Kontaktfläche" in lang and "Abhilfe" in lang, lang[-160:])
        check("B8 Meldung im Fenster gezeigt", any("vorzeitig beendet" in str(m[2]) for m in msg), str(msg)[:200])
        freigeben(w)

    # ------------------------------------------------------------ D) Form des Nutzers: Rastnase vorn 0,5 mm höher
    if teil == "D":
        stp = os.path.join(ziel, "p18_rastnase_hoch05.stp")
        rastnase_hoeher(0.5, stp)
        w4 = neu_laden()
        w4.on_swap_model(stp)
        fa = list(w4.contacts[0]["faces_a"])
        neu = [h for h in fa if h.split("_")[1] in ("4.162", "0.532", "2.000") and float(h.split("_")[4]) > 1.0]
        print("Kontaktflächen Haken nach Austausch:", len(fa), "neue Rastnasenflächen:", neu, flush=True)
        check("D1 Modell austauschen: verlängerte Schräge, Oberseite und Vorderseite im Kontakt", len(neu) == 3, str(neu))
        # D2: alte Zuordnung (ohne die neuen Flächen) → Frühabbruch statt 150 Runden je Teilschritt
        w4.contacts[0]["faces_a"] = [h for h in fa if h not in neu]
        res4, dt4, rmax4, msg4 = rechnen(w4)
        print(f"D2: {dt4:.1f} s, längster Versuch {rmax4} Kontakt-Iterationen, Abbruch {res4.get('abbruch')}", flush=True)
        check("D2 ohne neue Flächen: vorzeitig beendet mit Teilergebnis", isinstance(res4.get("abbruch"), dict)
              and res4.get("displacements") is not None)
        check(f"D3 ohne neue Flächen: höchstens {S.STILL_HART} Runden je Versuch (vorher 150)",
              0 < rmax4 <= S.STILL_HART, str(rmax4))
        check("D4 ohne neue Flächen: unter 4 min (vorher endlos)", dt4 < 240.0, f"{dt4:.0f} s")
        w4.contacts[0]["faces_a"] = fa
        w4.computed_results = None
        res5, dt5, rmax5, msg5 = rechnen(w4)
        sr5 = res5.get("support_reactions") or []
        F5 = np.asarray(sr5[0]["force"], dtype=float) if sr5 else np.full(3, np.nan)
        fn5 = max([float(e.get("normalkraft") or 0.0) for e in res5.get("stellungen") or []] or [0.0])
        print(f"D5: {dt5:.1f} s, längster Versuch {rmax5} Runden, größte Normalkraft {fn5:.2f} N, Lagerkraft {np.round(F5, 4)}",
              flush=True)
        check("D5 mit neuen Flächen: rechnet durch (kein Abbruch, konvergiert)", res5.get("abbruch") is None
              and (res5.get("contact") or {}).get("converged"))
        check("D6 eingerastet: Lagerkraft am Ende 0 (±1e-6 N)", bool(np.all(np.abs(F5) < 1e-6)), str(F5))
        check("D7 stärkere Biegung: größte Normalkraft über der unveränderten P18 (3,53 N)", fn5 > 3.6, f"{fn5:.2f} N")
        kurz5, lang5 = w4.konvergenz_meldung()
        # VR1 (D5/D6 bleiben rot: das Einrasten selbst folgt nach dem Release, RK2-Rest): wenn Rapid nicht einrastet, darf es
        # kein stilles Ergebnis geben – Abbruch mit Anteil und Ort, Teilergebnis, Meldung mit Ursache und Abhilfe, Modellwarnung
        titel5 = [mw.get("title") for mw in res5.get("model_warnings") or [] if isinstance(mw, dict)]
        ab5 = res5.get("abbruch")
        print(f"D8: Abbruch {str(ab5)[:120]}, Meldung kurz: {kurz5!r}, Warnungen: {titel5}", flush=True)
        eingerastet = res5.get("abbruch") is None and bool(np.all(np.abs(F5) < 1e-6))
        gemeldet = (isinstance(ab5, dict) and 0.0 < ab5.get("anteil", 0) < 1.0 and ab5.get("ort") is not None
                    and res5.get("displacements") is not None
                    and "vorzeitig beendet" in kurz5 and "Teilergebnis" in kurz5
                    and "Ursache" in str(lang5) and "Abhilfe" in str(lang5)
                    and "Rechnung vorzeitig beendet (Kontakt)" in titel5)
        check("D8 kein stilles Ergebnis: eingerastet ODER Abbruch mit Anteil und Ort, Teilergebnis, Meldung „vorzeitig beendet“ "
              "mit Ursache und Abhilfe, Modellwarnung", eingerastet or gemeldet, f"{str(ab5)[:80]} | {kurz5}")
        freigeben(w4)

    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1:                             # ein Abschnitt in eigenem Prozess (Arbeitsspeicher, Stellungen ~0,4 GB)
        code = main(sys.argv[1])
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(code)
    import subprocess
    gesamt, ok_ = 0, 0
    for t_ in ("C", "AB", "D"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        gemeldet = False
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL")) or z_[:2] in ("A:", "B:", "C:", "D:") or z_.startswith(("D2:", "D5:", "Rundungen", "Kontaktfl")):
                print(z_, flush=True)
            m_ = re.match(r"(\d+)/(\d+) bestanden", z_)
            if m_:
                ok_, gesamt = ok_ + int(m_.group(1)), gesamt + int(m_.group(2))
                gemeldet = True
        if r_.returncode not in (0, 1) and gemeldet:
            # Absturz erst beim Beenden des Prozesses (Qt/VTK-Aufräumen, wie „Exit 139“ bei test_rueckgaengig) – alle
            # Prüfungen des Abschnitts sind vorher gelaufen und gezählt
            print(f"Hinweis: Abschnitt {t_} endete nach der Meldung beim Beenden mit Code {r_.returncode}", flush=True)
        elif r_.returncode not in (0, 1):
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode}", flush=True)
            gesamt += 1
    print(f"\n{ok_}/{gesamt} bestanden")
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok_ == gesamt else 1)
