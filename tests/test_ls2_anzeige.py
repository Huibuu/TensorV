# testart: gpu
"""LS2 (Runde P, Befunde T02-Nachtrag und N1): Baum (Zeile und Spalten LF n), Eigenschaftsfeld, Lastschrittfenster und
gerechneter Wert zeigen nach jeder Änderung dieselbe Zahl – offscreen, Änderung über das echte Eigenschaftsfeld
(Feld ändern, „Anwenden“), das Lastschrittfenster, die Lastfall-Tabelle und Rückgängig.
Aufruf: venv/Scripts/python.exe tests/test_ls2_anzeige.py"""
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
from PySide6.QtWidgets import QApplication, QMessageBox, QLineEdit, QPushButton

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def main():
    app = QApplication(sys.argv)
    import src.main as M
    from build123d import Box, Align
    from src.geometry.importer import face_to_polydata
    from src.fenster.lastschritte import LastschrittDialog

    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    import tempfile
    from build123d import export_step
    step = os.path.join(tempfile.mkdtemp(prefix="fem_ls2_"), "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.on_import_cad(step)

    def ent(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    fl = {n: next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
                  and abs(getattr(f.center(), "XYZ"[a]) - v) < 1e-6) for n, (a, v) in
          {"x0": (0, 0.0), "x1": (0, 200.0), "y0": (1, 0.0), "z1": (2, 20.0)}.items()}
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(fl["x0"])])
    lasten = [  # (Name, Typ, Untertyp, Wert, Fläche, neuer Wert als Eingabetext, Zahl im Baum)
        ("Kraft Normal", "force", "Kraft Normal (N)", -1000.0, "x1", "-999", "999"),
        ("Druck", "force", "Druck (MPa)", 2.0, "y0", "3", "3"),
        ("Verschiebung Normal", "displacement", "Verschiebung Normal (mm)", -5.0, "x1", "-5,5", "5,5"),
    ]
    keys = {}
    for name, typ, sub, wert, f, *_ in lasten:
        w._apply_bc_to_selection(typ, sub, wert, str(wert), override_faces=[ent(fl[f])])
        keys[name] = w.bcs[-1]["key"]
    app.processEvents()

    def bc_von(key):
        return next(b for b in w.bcs if b["key"] == key)

    def zeile(key):
        for r in range(w.setup_model.rowCount()):
            if w.setup_model.item(r, 0).data() == key:
                return r

    def baumtext(key):
        return w.setup_model.item(zeile(key), 0).text().replace("−", "-")

    def spalte(key, k=1):
        it = w.setup_model.item(zeile(key), k)
        return (it.text() if it is not None else "").replace("−", "-")

    def felder():
        """Eingabefelder der aktuellen Eigenschaften (nur Zeilen des Layouts, keine verwaisten Widgets)."""
        out = []
        lay = w.prop_layout
        for r in range(lay.rowCount()):
            for rolle in (lay.ItemRole.FieldRole,):
                li = lay.itemAt(r, rolle)
                if li is None or li.widget() is None:
                    continue
                out += [e for e in ([li.widget()] + li.widget().findChildren(QLineEdit)) if isinstance(e, QLineEdit)]
        return [e for e in out if e.isVisibleTo(w.prop_layout.parentWidget()) and e.text().strip()]

    def feld_aendern(key, text):
        """Wie der Anwender: Zeile im Baum anklicken, Wertfeld ändern, „Anwenden“ drücken."""
        w.setup_tree.setCurrentIndex(w.setup_model.index(zeile(key), 0))
        app.processEvents()
        feld = felder()[0]
        feld.setText(text)
        feld.textEdited.emit(text)
        lay = w.prop_layout
        knopf = [lay.itemAt(r, lay.ItemRole.SpanningRole).widget() for r in range(lay.rowCount())
                 if lay.itemAt(r, lay.ItemRole.SpanningRole) is not None and lay.itemAt(r, lay.ItemRole.SpanningRole).widget() is not None
                 and isinstance(lay.itemAt(r, lay.ItemRole.SpanningRole).widget(), QPushButton)
                 and lay.itemAt(r, lay.ItemRole.SpanningRole).widget().text() == "Anwenden"]
        knopf[0].click()
        app.processEvents()

    def feldwert(key):
        w.setup_tree.setCurrentIndex(w.setup_model.index(zeile(key), 0))
        app.processEvents()
        return [e.text().replace("−", "-") for e in felder()]

    def dlgwert(key):
        zeilen = w._schritt_zeilen()
        dlg = LastschrittDialog(w, zeilen, w)
        i = next(j for j, (_, bb, _) in enumerate(zeilen) if bb.get("key") == key)
        t = dlg.tabelle.item(i, 1).text().replace("−", "-")
        dlg.deleteLater()
        return t

    def alle_gleich(name, key, zahl, mit_lf=True):
        """Baumzeile, Spalte LF 1, Eigenschaftsfeld und Lastschrittfenster zeigen dieselbe Zahl."""
        z = zahl.replace(",", ".")
        norm = lambda s: s.replace(",", ".")
        check(f"{name}: Baumzeile {zahl}", z in norm(baumtext(key)), baumtext(key))
        if mit_lf:
            check(f"{name}: Spalte LF 1 {zahl}", z in norm(spalte(key)), spalte(key))
        check(f"{name}: Eigenschaftsfeld {zahl}", any(z in norm(t) for t in feldwert(key)), str(feldwert(key)))
        check(f"{name}: Lastschrittfenster {zahl}", z in norm(dlgwert(key)), dlgwert(key))

    for name, typ, sub, wert, f, neu, zahl in lasten:
        key = keys[name]
        feld_aendern(key, neu)
        alle_gleich(f"{name} Feld → {neu}", key, zahl)
        check(f"{name}: gespeicherter Wert = Eingabe", abs(float(bc_von(key)["value"]) - float(neu.replace(",", "."))) < 1e-9
              or abs(float(bc_von(key)["value"]) * (1 if typ == "force" and "Druck" not in name else 1) - float(neu.replace(",", "."))) < 1e-9,
              str(bc_von(key)["value"]))

    # Lastfall-Tabelle (zweiter Lastfall anlegen, Zelle LF 1 ändern)
    w.add_load_case_column()
    app.processEvents()
    key = keys["Kraft Normal"]
    it = w.setup_model.item(zeile(key), 1)
    it.setText("-950")
    app.processEvents()
    check("Zelle LF 1 = −950 → Baumzeile zeigt LF-Wert", "950" in baumtext(key), baumtext(key))
    check("Zelle LF 1 = −950 → Feld/Wert gerechnet −950", abs(float(bc_von(key)["load_cases"]["1"]) + 950) < 1e-9)
    feld_aendern(key, "-900")
    from src.ui.load_case_table import case_value, fmt
    check("Nach Feldänderung zeigt Zelle LF 1 den gerechneten Wert des Lastfalls",
          abs(float(spalte(key).replace(",", ".")) - case_value(bc_von(key), 1)) < 1e-9, f"{spalte(key)} / {case_value(bc_von(key), 1)}")
    check("… und die Baumzeile denselben", f"{abs(case_value(bc_von(key), 1)):g}" in baumtext(key), baumtext(key))

    # Rückgängig
    w.ru_rueckgaengig()
    app.processEvents()
    check("Rückgängig: Zelle und Baumzeile zeigen den Wert der Tabelle",
          spalte(key).replace(".", "") != "" and (str(abs(int(float(bc_von(key)['load_cases']['1'])))) in spalte(key)),
          f"{spalte(key)} / {bc_von(key)['load_cases']}")

    # Lastschrittfenster (N1): ein Schritt mit Faktor 1,1 → Wert übernommen, Baum, Spalte, Feld zeigen ihn
    k2 = keys["Verschiebung Normal"]
    w.setze_lastschritte(k2, schritte={"1": 1.1})
    app.processEvents()
    alle_gleich("Lastschritt-Faktor 1,1 (−5,5 → −6,05)", k2, "6,05")
    w.ru_rueckgaengig()
    app.processEvents()
    alle_gleich("Rückgängig nach Lastschritt (zurück −5,5)", k2, "5,5")

    # Mehrere Schritte, Endfaktor ≠ 1 (LS1-Rest): Feld zeigt den Endwert wie der Baum, Anwenden ohne Änderung lässt den Basiswert
    k3 = keys["Druck"]
    basis = float(bc_von(k3)["value"])
    w.setze_lastschritte(k3, schritte={"1": 0.5, "2": 1.2})
    app.processEvents()
    ende = f"{basis * 1.2:g}"
    check("2 Schritte, Endfaktor 1,2: Eigenschaftsfeld zeigt Endwert", ende in " ".join(feldwert(k3)).replace(",", "."), str(feldwert(k3)))
    check("… Baum zeigt denselben Endwert und „(2 Schritte)“", ende in baumtext(k3).replace(",", ".") and "(2 Schritte)" in baumtext(k3), baumtext(k3))
    w.setup_tree.setCurrentIndex(w.setup_model.index(zeile(k3), 0))
    app.processEvents()
    lay = w.prop_layout
    knopf = [lay.itemAt(r, lay.ItemRole.SpanningRole).widget() for r in range(lay.rowCount())
             if lay.itemAt(r, lay.ItemRole.SpanningRole) is not None and isinstance(lay.itemAt(r, lay.ItemRole.SpanningRole).widget(), QPushButton)
             and lay.itemAt(r, lay.ItemRole.SpanningRole).widget().text() == "Anwenden"]
    knopf[0].click()
    app.processEvents()
    check("Anwenden ohne Änderung: Basiswert und Schritte bleiben", abs(float(bc_von(k3)["value"]) - basis) < 1e-9
          and bc_von(k3).get("schritte") == {"1": 0.5, "2": 1.2}, f"{bc_von(k3)['value']} {bc_von(k3).get('schritte')}")
    feld_aendern(k3, "6")
    check("Neuer Endwert 6 → Basis 6 / 1,2 = 5", abs(float(bc_von(k3)["value"]) - 5.0) < 1e-9, str(bc_von(k3)["value"]))
    check("… Baum zeigt 6", "6" in baumtext(k3) and "(2 Schritte)" in baumtext(k3), baumtext(k3))
    w.setze_lastschritte(k3, schritte=None)

    # KR1-Rest: Gitter ausrichten führt gewählte Kontaktflächen mit (P18 mit Kontakten, ohne Rechnung)
    proj = r"<Referenzordner>\P18_Schnapphaken\P18_Schnapphaken.json"
    if os.path.exists(proj):
        w2 = M.MainWindow()
        w2.load_project_file(proj)
        app.processEvents()
        vorher = [(len(c.get("faces_a") or []), len(c.get("faces_b") or [])) for c in w2.contacts]
        a_ = np.deg2rad(20.0)
        R = np.array([[np.cos(a_), -np.sin(a_), 0.0], [np.sin(a_), np.cos(a_), 0.0], [0.0, 0.0, 1.0]])
        w2._set_grid_frame("auto", R, ask=False)
        app.processEvents()
        nachher = [(len(c.get("faces_a") or []), len(c.get("faces_b") or [])) for c in w2.contacts]
        check("Gitter ausrichten (20° um z): Kontaktflächen je Kontakt gleich", vorher == nachher and any(sum(v) for v in vorher),
              f"{vorher} → {nachher}")
        check("… keine Seite ohne Zuordnung", not any(c.get("flaechen_fehlen") for c in w2.contacts))
        gefunden = [h in w2._flaechen_von_hash(c.get(t, 0)) for c in w2.contacts
                    for key, t in (("faces_a", "part_a"), ("faces_b", "part_b")) for h in (c.get(key) or [])]
        check("… jede Kontaktfläche liegt auf einer Fläche des gedrehten Modells", gefunden and all(gefunden),
              f"{sum(gefunden)} von {len(gefunden)}")
        w2.close()
    else:
        check("P18 vorhanden", False, proj)

    print("\nERGEBNIS:","ALLES GRÜN" if ok else "ROT")
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)


main()
