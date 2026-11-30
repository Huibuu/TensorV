# testart: gpu
"""KR1: Kontaktflächen wandern bei Geometrieänderung und Modell-Austausch mit (Befund N4b, Doku 59).

Fall P18_Schnapphaken (<Referenzordner>), offscreen wie tests/gui_like.py, keine Rechnung:
  1. Geometrie anpassen: eine Kontaktfläche des Hakens um 0,5 mm aufdicken → Zahl der Kontaktflächen vorher = nachher.
  2. Eine Kontaktfläche löschen (Flächenhistorie „verloren“) → Vorschlag aus dem Flächenabgleich im Zuordnungsdialog.
  3. Dialog lässt eine Fläche ohne Zuordnung → Prüfliste meldet „Fläche nach Geometrieänderung nicht gefunden“ als Fehler.
  4. Modell austauschen mit derselben STEP-Datei → alle Kontaktflächen automatisch.
Aufruf: venv\\Scripts\\python.exe tests\\test_kr1_kontakt.py
"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
ERG = []
PROJ = r"<Referenzordner>\P18_Schnapphaken\P18_Schnapphaken.json"


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def main():
    from PySide6.QtWidgets import QApplication, QMessageBox, QDialog
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    import src.model_swap_dialog as MSD
    from src.geometry_edit_dialog import GeometryEditDialog
    messages = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: messages.append((_n, title, text))))

    def neu_laden():
        w = M.MainWindow()
        w.load_project_file(PROJ)
        return w

    def n_kf(w):
        return [(len(c.get("faces_a") or []), len(c.get("faces_b") or [])) for c in w.contacts]

    def op(dlg, tool_idx, sel, **vals):
        dlg.tool_combo.setCurrentIndex(tool_idx)
        for k, v in vals.items():
            getattr(dlg, k).setValue(v)
        dlg.sel_part, dlg.sel_ids = sel[0], list(sel[1])
        n0 = len(dlg.states)
        dlg._run()
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 150:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()
        return len(dlg.states) == n0 + 1

    def kontakt_flaechen_lokal(w, dlg, teil, key):
        st = dlg.state
        hs = set(w.contacts[0][key])
        return [f.index - st["offsets"][teil] for f in st["faces"] if f.part_idx == teil and M.face_hash(f.face) in hs]

    class Auto:                                     # Zuordnungsdialog: Vorschläge annehmen / leer lassen
        leer = False
        gezeigt = []

        def __init__(self, plans, new_faces, bcs, *a, **k):
            self.plans = plans
            self.decisions = {}
            Auto.gezeigt = [bcs[p.bc_index].get("display") for p in plans if p.status != "auto"]

        def exec(self):
            for p in self.plans:
                if p.status != "auto":
                    self.decisions[p.bc_index] = [] if Auto.leer else list(p.new_indices)
            return QDialog.Accepted
    MSD.ModelSwapDialog = Auto

    # ---------------------------------------------------------------- 1) Fläche verschieben
    w = neu_laden()
    vor = n_kf(w)
    print("Kontaktflächen vorher (A, B):", vor, flush=True)
    check("Projekt geladen: Kontakt mit Flächen", len(w.contacts) == 1 and vor[0][0] > 0 and vor[0][1] > 0, str(vor))
    w2_alt_a, w2_alt_b = list(w.contacts[0]["faces_a"]), list(w.contacts[0]["faces_b"])
    dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
    teil = w.contacts[0]["part_b"]
    lok = kontakt_flaechen_lokal(w, dlg, teil, "faces_b")
    ebenen = [j for j in lok if dlg.state["faces"][teil and dlg.state["offsets"][teil] + j].ftype == "PLANE"]
    print("Ebenen Seite B:", ebenen, flush=True)
    ziel = max(ebenen, key=lambda j: dlg.state["faces"][dlg.state["offsets"][teil] + j].centroid[2])
    t0 = time.time()
    ok = op(dlg, 0, (teil, [ziel]), thick_val=0.5)
    check("Fläche um 0,5 mm verschoben", ok, dlg.busy_label.text()[:60])
    dlg._accept()
    w._apply_geometry_edit(dlg.result)
    nach = n_kf(w)
    print("Kontaktflächen nachher (A, B):", nach, f"({time.time() - t0:.1f} s)", flush=True)
    # KR2 (v5.3.11): die vier neuen Seitenflächen der aufgedickten Kontaktfläche gehören jetzt ebenfalls zum Kontakt
    # (vorher 9 + 7 → 9 + 7, jetzt 9 + 7 → 9 + 11; Doku 33 „KR2“ Nr. 8)
    erwartet = [(vor[0][0], vor[0][1] + 4)]
    check("Geometrie verschoben: alle Kontaktflächen mitgeführt, dazu 4 neue Seitenflächen (KR2)", nach == erwartet,
          f"{vor} → {nach}, erwartet {erwartet}")
    fa, fb, _h = w._kontaktflaechen(w.contacts[0])
    alt_hashes = set(w2_alt_a), set(w2_alt_b)
    treffer_alt = sum(1 for h in alt_hashes[0] if h in w._flaechen_von_hash(0)) +         sum(1 for h in alt_hashes[1] if h in w._flaechen_von_hash(1))
    print(f"wirksame Kontaktflächen nachher {len(fa)}+{len(fb)}; ohne Mitführen (alte Kennungen im neuen Modell) {treffer_alt}", flush=True)
    check("Alle Kontaktflächen im neuen Modell auffindbar", len(fa) == vor[0][0] and len(fb) == vor[0][1] + 4, f"{len(fa)}+{len(fb)}")
    check("keine Meldung über verlorene Kontakte", not w.contacts[0].get("flaechen_fehlen"))
    check("Prüfliste ohne Kontaktfehler", not [p for p in w._pruefpunkte_kontakt() if p.stufe == "fehler"])

    # ---------------------------------------------------------------- 2) Fläche gelöscht → Vorschlag
    w = neu_laden()
    dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w)
    lok = kontakt_flaechen_lokal(w, dlg, teil, "faces_b")
    Auto.leer = False
    typen = [(j, str(dlg.state["faces"][dlg.state["offsets"][teil] + j].ftype)) for j in lok]
    print("Kontaktflächen Seite B:", typen, flush=True)
    rund = [j for j, t in typen if t != "PLANE"]
    ok = op(dlg, 3, (teil, rund[:1] or [ziel]))
    check("Kontaktfläche gelöscht", ok, dlg.busy_label.text()[:60])
    dlg._accept()
    vor2 = n_kf(w)
    Auto.gezeigt = []
    w._apply_geometry_edit(dlg.result)
    check("Gelöschte Fläche: Zuordnungsdialog zeigt den Kontakt", any(g and "Kontakt" in g for g in Auto.gezeigt), str(Auto.gezeigt))
    check("Vorschlag übernommen: Seite B nicht leer", len(w.contacts[0]["faces_b"]) >= 1, f"{vor2} → {n_kf(w)}")
    check("Dialog liefert Flächenhistorie für Kontakte", dlg.result.get("orig_faces") is not None
          and dlg.result.get("orig_map") is not None)

    # ---------------------------------------------------------------- 3) Modell austauschen (gleiche Datei)
    w = neu_laden()
    vor = n_kf(w)
    Auto.leer = False
    Auto.gezeigt = []
    t0 = time.time()
    w.on_swap_model(w.cad_path)
    nach = n_kf(w)
    check("Modell austauschen: gleiche Zahl Kontaktflächen", nach == vor, f"{vor} → {nach} ({time.time() - t0:.1f} s)")
    check("Modell austauschen: nichts zur Prüfung vorgelegt", not Auto.gezeigt, str(Auto.gezeigt))

    # ---------------------------------------------------------------- 4) nicht zuordenbar → Fehler in der Prüfliste
    w = neu_laden()
    from src.geometry.face_matching import BCTransfer
    plan = BCTransfer(bc_index=len(w.bcs), status="delete", old_faces=[], new_indices=[], kontakt=(0, "b"))
    fehlt = w._kontaktflaechen_uebernehmen([plan], {}, [])
    check("Fläche ohne Zuordnung wird gemeldet", len(fehlt) == 1 and w.contacts[0].get("flaechen_fehlen") == ["b"], str(fehlt))
    err = [p.text for p in w._pruefpunkte_kontakt() if p.stufe == "fehler"]
    check("Prüfliste: Fehler „Fläche nach Geometrieänderung nicht gefunden“", len(err) == 1 and "nicht gefunden" in err[0], str(err))

    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(code)
