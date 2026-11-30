# testart: gpu
"""Paket VK1 (Runde P Teil 1e, Doku 59 N13): Kraft mit Betrag und Richtung (Punkt A -> Punkt B, gerade Kante, x/y/z).
Aufruf:  venv\\Scripts\\python.exe tests\\test_vk1.py        (Teil A-C ~30 s; Teil D Rechnung Rapid ~20 s, GPU)

  A  Zahlen:   src/lastrichtung.py (Einheitsvektor, A->B, Kante, Komponenten, Gegenrichtung, Fehlerfaelle, Herkunft)
  B  Dialog:   echter Lastdialog (exec() wird durch ein Skript ersetzt, das ihn bedient wie ein Nutzer): neue Lastart
               "Kraft Betrag + Richtung"; angelegt wird eine normale "Kraft Vektor" + Herkunft; Pfeil; Fehlermeldungen
  C  Anklicken: Punktwahl im 3D-Bild (Ecke, Kreismitte, Kantenmitte, gerade Kante), Eigenschaftsfeld, Speichern/Laden,
               Rueckgaengig/Wiederholen, Lastschritte
  D  Rechnung: Kragbalken, 1000 N schraeg A->B gegen dieselben Komponenten von Hand: Rapid gleich auf 0,1 %
Bilder: screenshots/ergebnisse/VK1_*.png (nicht committen).
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np  # noqa: E402

BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info and not ok else ""), flush=True)


def bild(w, name):
    os.makedirs(BILDER, exist_ok=True)
    try:
        from tests.foto_hilfe import foto
        foto(w, os.path.join(BILDER, f"VK1_{name}.png"))
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print("Bild nicht möglich:", e)


def teil_a():
    from src import lastrichtung as LR
    r = LR.richtung_punkte([0, 0, 0], [60, 0, -80])
    check("A1 A->B: Einheitsvektor (0,6; 0; -0,8)", np.allclose(r, [0.6, 0, -0.8], atol=1e-14), str(r))
    k = LR.komponenten(1000.0, r)
    check("A2 1000 N A->B = (600; 0; -800) N", np.allclose(k, [600.0, 0.0, -800.0], atol=1e-9), str(k))
    check("A3 Betrag der Komponenten = Betrag", abs(np.linalg.norm(k) - 1000.0) < 1e-9, str(np.linalg.norm(k)))
    check("A4 negativer Betrag = Gegenrichtung", np.allclose(LR.komponenten(-1000.0, r), [-600.0, 0.0, 800.0], atol=1e-9))
    check("A5 Richtung genau in x: keine Rundungsreste (1000; 0; 0)", LR.komponenten(1000.0, [3, 0, 0]) == [1000.0, 0.0, 0.0],
          str(LR.komponenten(1000.0, [3, 0, 0])))
    check("A6 Kante mit Umkehren", np.allclose(LR.richtung_kante([0, 0, 0], [0, 5, 0], True), [0, -1, 0]))
    for name, f in (("A=B", lambda: LR.richtung_punkte([1, 2, 3], [1, 2, 3])), ("Richtung 0", lambda: LR.komponenten(5, [0, 0, 0])),
                    ("NaN", lambda: LR.richtung_punkte([float("nan"), 0, 0], [1, 0, 0]))):
        try:
            f()
            ok_ = False
        except ValueError as e:
            ok_ = len(str(e)) > 10
        check(f"A7 Fehlerfall {name}: ValueError mit Text", ok_)
    m = LR.meta_bauen(LR.MODUS_PUNKTE, 1000.0, r, a=[0, 0, 0], b=[60, 0, -80])
    check("A8 Herkunft passt zu den Komponenten, nicht mehr nach Aenderung",
          LR.passt_zum_wert(m, k) and not LR.passt_zum_wert(m, [600.0, 0.0, -799.0]))
    check("A9 Beschreibung nennt Betrag, A und B", "1000" in LR.beschreibung(m) and "Punkt A" in LR.beschreibung(m)
          and "Punkt B" in LR.beschreibung(m), LR.beschreibung(m))


def main():
    t0 = time.time()
    from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QLabel, QLineEdit, QMessageBox
    app = QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    import gui_like as G
    from build123d import Align, Box, Cylinder, Pos, export_step
    from src import lastrichtung as LR
    from src.bc_arten import Art, art_von_bc
    from src.fenster.hilfen import FORCE_RICHTUNG_IDX, FORCE_TYPES
    from src.fenster.richtung_widget import RichtungEingabe
    from src.geometry.importer import face_to_polydata

    teil_a()

    meldungen = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, str(a[2]) if len(a) > 2 else ""))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    def pump(n=8):
        for _ in range(n):
            app.processEvents()

    arbeit = tempfile.mkdtemp(prefix="fem_vk1_")
    step = os.path.join(arbeit, "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w.on_import_cad(step)
    pump(10)

    def flaeche(x=None, y=None, z=None):
        for f in w.cad_parts[0]["shape"].faces():
            if "PLANE" not in str(f.geom_type).upper():
                continue
            c = f.center()
            if all(v is None or abs(g - v) < 1e-6 for g, v in ((c.X, x), (c.Y, y), (c.Z, z))):
                return f
        raise KeyError((x, y, z))

    def ent(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(flaeche(x=0.0))])
    stirn = ent(flaeche(x=200.0))

    zustand = {}

    def dialog_bedienen(aktion):
        """Ersetzt QDialog.exec: `aktion(dialog, typ_combo, betrag, richtung)` bedient den Dialog; Rückgabe = angenommen?"""
        def exec_(self):
            typ = next(c for c in self.findChildren(QComboBox) if c.parent() is self)
            betrag = next(e for e in self.findChildren(QLineEdit) if e.placeholderText() == "Wert eingeben")
            rw = self.findChild(RichtungEingabe)
            return QDialog.Accepted if aktion(self, typ, betrag, rw) else QDialog.Rejected
        return exec_

    def lege_an(aktion, flaechen=None):
        w.selected_faces = list(flaechen or [stirn])
        n0 = len(w.bcs)
        meldungen.clear()
        orig = QDialog.exec
        QDialog.exec = dialog_bedienen(aktion)
        try:
            w.on_apply_force()
        finally:
            QDialog.exec = orig
        pump(4)
        return w.bcs[-1] if len(w.bcs) > n0 else None

    # ======================================================================== B  Dialog
    check("B1 neue Lastart steht in der Liste", FORCE_TYPES[FORCE_RICHTUNG_IDX] == "Kraft Betrag + Richtung (N)")

    def a_nach_b(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        pump(2)
        zustand["lastart_sichtbar"] = rw.isVisibleTo(dlg) and not dlg.findChild(QLineEdit, "").isHidden() if False else rw.isVisibleTo(dlg)
        betrag.setText("1000")
        rw.modus.setCurrentIndex(0)
        for felder, p in ((rw.a, (0, 0, 0)), (rw.b, (60, 0, -80))):
            for e, c in zip(felder, p):
                e.setText(str(c))
        pump(4)
        zustand["pfeil_im_dialog"] = getattr(w, "_lastpfeil_act", None) is not None
        zustand["komp_text"] = " ".join(lb.text() for lb in dlg.findChildren(QLabel) if "Kraft Fx" in lb.text())
        return True
    bc = lege_an(a_nach_b)
    check("B2 Richtungsfeld erscheint bei der neuen Lastart", zustand.get("lastart_sichtbar"))
    check("B3 Pfeil der berechneten Richtung schon im Dialog", zustand.get("pfeil_im_dialog"))
    check("B4 Komponenten stehen im Dialog (600 / -800)", "600" in zustand.get("komp_text", "") and "-800" in zustand.get("komp_text", ""),
          zustand.get("komp_text", ""))
    check("B5 Pfeil nach dem Dialog nur noch der echte (Vorschau weg)", getattr(w, "_lastpfeil_act", None) is None)
    check("B6 1000 N von A nach B angelegt: Wert (600; 0; -800)", bc is not None and np.allclose(bc["value"], [600.0, 0.0, -800.0], atol=1e-9),
          str(bc and bc["value"]))
    check("B7 gespeichert wird eine normale Kraft Vektor (Text und Kennung)", bc is not None and bc["subtype"] == FORCE_TYPES[1]
          and art_von_bc(bc) == Art.KRAFT_VEKTOR and bc["type"] == "force", str(bc and (bc["subtype"], bc.get("art"))))
    check("B8 Herkunft gemerkt (Punkte A und B, Betrag, Richtung)", bc is not None and bc.get("kraft_richtung", {}).get("modus") == "punkte"
          and bc["kraft_richtung"]["b"] == [60.0, 0.0, -80.0] and abs(bc["kraft_richtung"]["betrag"] - 1000.0) < 1e-9,
          str(bc and bc.get("kraft_richtung")))
    key_ab = bc["key"] if bc else None
    bild(w, "kraft_ab_pfeil")

    def gegen(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("-1000")
        for felder, p in ((rw.a, (0, 0, 0)), (rw.b, (60, 0, -80))):
            for e, c in zip(felder, p):
                e.setText(str(c))
        return True
    bc2 = lege_an(gegen)
    check("B9 negativer Betrag = Gegenrichtung (-600; 0; 800)", bc2 is not None and np.allclose(bc2["value"], [-600.0, 0.0, 800.0], atol=1e-9),
          str(bc2 and bc2["value"]))

    def komp_modus(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("1000")
        rw.modus.setCurrentIndex(2)
        for e, c in zip(rw.k, ("1", "1", "0")):
            e.setText(c)
        return True
    bc3 = lege_an(komp_modus)
    s2 = 1000.0 / np.sqrt(2.0)
    check("B10 x-, y-, z-Anteile (1; 1; 0): 1000 N -> (707,1; 707,1; 0)", bc3 is not None and np.allclose(bc3["value"], [s2, s2, 0.0], atol=1e-9),
          str(bc3 and bc3["value"]))
    check("B11 Betrag der Komponenten bleibt 1000 N", bc3 is not None and abs(np.linalg.norm(bc3["value"]) - 1000.0) < 1e-9)

    def kante(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("500")
        rw.modus.setCurrentIndex(1)
        rw._kante = ([0.0, 0.0, 0.0], [0.0, 20.0, 0.0])
        rw.umkehren.setChecked(True)
        return True
    bc4 = lege_an(kante)
    check("B12 Kante (0,0,0)->(0,20,0), umgekehrt, 500 N -> (0; -500; 0)", bc4 is not None and np.allclose(bc4["value"], [0.0, -500.0, 0.0], atol=1e-9),
          str(bc4 and bc4["value"]))

    n_vorher = len(w.bcs)

    def a_gleich_b(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("1000")
        rw.modus.setCurrentIndex(0)
        for felder in (rw.a, rw.b):
            for e, c in zip(felder, (5, 5, 5)):
                e.setText(str(c))
        return True
    r_ = lege_an(a_gleich_b)
    check("B13 A = B: nichts angelegt, Klartext-Meldung", r_ is None and len(w.bcs) == n_vorher and any("derselbe Punkt" in m[1] for m in meldungen),
          str(meldungen))

    def ohne_kante(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("10")
        rw.modus.setCurrentIndex(1)
        return True
    r_ = lege_an(ohne_kante)
    check("B14 Kantenmodus ohne gewählte Kante: Meldung, nichts angelegt", r_ is None and len(w.bcs) == n_vorher
          and any("Kante" in m[1] for m in meldungen), str(meldungen))

    def ohne_betrag(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        return True
    r_ = lege_an(ohne_betrag)
    check("B15 ohne Betrag: Meldung, nichts angelegt", r_ is None and len(w.bcs) == n_vorher and meldungen, str(meldungen))

    def merkt(dlg, typ, betrag, rw):
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        zustand["betrag_vorbelegt"] = betrag.text()
        zustand["modus_vorbelegt"] = rw.modus.currentData()
        zustand["b_vorbelegt"] = [e.text() for e in rw.b]
        return False
    lege_an(merkt)
    check("B16 Dialog merkt sich Betrag und Richtung der letzten Eingabe", zustand.get("betrag_vorbelegt") == "500"
          and zustand.get("modus_vorbelegt") == "kante", str((zustand.get("betrag_vorbelegt"), zustand.get("modus_vorbelegt"))))

    # ======================================================================== C  Anklicken, Eigenschaftsfeld, Speichern, Rueckgaengig
    # C1: Punkt wird im 3D-Bild angeklickt: Ecke rastet ein
    w.plotter.camera_position = "iso"
    w.plotter.reset_camera()
    pump(6)
    erg = {}
    w._punktwahl_starten("Punkt A", lambda r: erg.update(r), "punkt")
    check("C1 Punktwahl ist an (Statuszeile nennt sie)", bool(getattr(w, "_punktwahl", None)))
    ecke = np.array([200.0, 20.0, 20.0])
    w.on_pick(ecke + np.array([0.3, -0.3, -0.3]))
    check("C2 Klick nahe einer Ecke: Punkt rastet auf die Ecke ein", erg.get("art") == "ecke" and np.allclose(erg["punkt"], ecke, atol=1e-6),
          str(erg))
    check("C3 Punktwahl danach aus", not getattr(w, "_punktwahl", None))

    erg.clear()
    w._punktwahl_starten("Gerade Kante", lambda r: erg.update(r), "kante")
    w.on_pick(np.array([100.0, 20.0, 19.8]))             # mitten auf der Kante y = 20, z = 20 (Mitte x = 100 wuerde als Kantenmitte einrasten)
    pump(2)
    check("C4 Kantenwahl: gerade Kante in x gefunden", "kante" in erg and str(erg["kante"].geom_type).upper().endswith("LINE"), str(erg))
    erg.clear()
    w._punktwahl_starten("Gerade Kante", lambda r: erg.update(r), "kante")
    w.on_pick(np.array([60.0, 20.0, 10.0]))              # Mitte der Balkenseite, weit weg von Kanten und Kantenmitten
    check("C5 Kantenwahl weit weg von jeder Kante: Modus bleibt an, nichts gewaehlt", not erg and bool(getattr(w, "_punktwahl", None)))
    w._punktwahl_beenden()

    # C6: Kreismitte (Zylinder) – Kreismittelpunkt direkt waehlbar
    zyl = os.path.join(arbeit, "zylinder.step")
    export_step(Pos(0, 0, 0) * Cylinder(10.0, 30.0, align=(Align.CENTER, Align.CENTER, Align.MIN)), zyl)
    w2 = M.MainWindow()
    w2.resize(1500, 900)
    w2.show()
    pump(10)
    w2.on_import_cad(zyl)
    pump(10)
    w2.plotter.camera_position = "iso"
    w2.plotter.reset_camera()
    pump(6)
    erg = {}
    w2._punktwahl_starten("Punkt B", lambda r: erg.update(r), "punkt")
    w2.on_pick(np.array([10.0 * np.cos(0.7), 10.0 * np.sin(0.7), 30.0]) * 0.97)   # auf der Deckflaeche nahe der Mitte
    mitte_gefunden = erg.get("art") == "kreismitte" and np.allclose(erg["punkt"], [0.0, 0.0, 30.0], atol=1e-6)
    if not mitte_gefunden:                                # Fangradius 12 Pixel: naeher an die Mitte klicken
        erg.clear()
        w2._punktwahl_starten("Punkt B", lambda r: erg.update(r), "punkt")
        w2.on_pick(np.array([0.2, 0.1, 30.0]))
        mitte_gefunden = erg.get("art") == "kreismitte" and np.allclose(erg["punkt"], [0.0, 0.0, 30.0], atol=1e-6)
    check("C6 Klick nahe der Kreismitte der Deckflaeche: Mittelpunkt (0; 0; 30) rastet ein", mitte_gefunden, str(erg))
    w2.setWindowModified(False)
    w2.close()

    # C7: Dialog + Anklicken: Knopf "A anklicken" macht den Dialog nicht-modal und durchsichtig, Klick fuellt die Felder
    from PySide6.QtCore import Qt
    def mit_anklicken(dlg, typ, betrag, rw):
        dlg = dlg.window()                                   # BF2: das Bedienfenster selbst (früher der Dialog)
        typ.setCurrentIndex(FORCE_RICHTUNG_IDX)
        betrag.setText("1000")
        rw.modus.setCurrentIndex(0)
        dlg.setWindowModality(Qt.ApplicationModal)           # so steht der Dialog unter exec()
        zustand["modal_vorher"] = dlg.windowModality()
        rw.a_btn.click()
        zustand["modal_waehrend"] = dlg.windowModality()
        zustand["opak_waehrend"] = dlg.windowOpacity()
        w.on_pick(np.array([0.0, 0.0, 0.0]) + 0.2)
        zustand["a_text"] = [e.text() for e in rw.a]
        zustand["modal_danach"] = dlg.windowModality()
        zustand["opak_danach"] = dlg.windowOpacity()
        rw.b_btn.click()
        w.on_pick(np.array([200.0, 0.0, 0.0]) + np.array([-0.2, 0.2, 0.2]))
        zustand["b_text"] = [e.text() for e in rw.b]
        return True
    bc5 = lege_an(mit_anklicken)
    check("C7 Knopf A anklicken: Dialog waehrenddessen nicht-modal und durchsichtig", zustand.get("modal_waehrend") == Qt.NonModal
          and zustand.get("opak_waehrend", 1.0) < 0.9, str((zustand.get("modal_waehrend"), zustand.get("opak_waehrend"))))
    check("C8 nach dem Klick: Dialog wieder modal und deckend, Felder A gefuellt (0; 0; 0)",
          zustand.get("modal_danach") == zustand.get("modal_vorher") and zustand.get("opak_danach") == 1.0
          and [float(t.replace(",", ".")) for t in zustand.get("a_text", [])] == [0.0, 0.0, 0.0], str(zustand))
    check("C9 Richtung A=(0;0;0) -> B=(200;0;0): 1000 N in +x", bc5 is not None and np.allclose(bc5["value"], [1000.0, 0.0, 0.0], atol=1e-6),
          str(bc5 and bc5["value"]))

    # C10: Eigenschaftsfeld zeigt Herkunft; unveraendertes Anwenden behaelt sie, geaenderte Komponenten verwerfen sie
    def eigenschaften(key):
        w.setup_tree.selectionModel().clearSelection()
        r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == key)
        from PySide6.QtCore import QItemSelectionModel
        w.setup_tree.selectionModel().select(w.setup_model.index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
        pump(8)
    from PySide6.QtWidgets import QPushButton
    eigenschaften(key_ab)
    texte = [lb.text() for lb in w.prop_layout.parentWidget().findChildren(QLabel)]
    check("C10 Eigenschaftsfeld nennt: Angelegt als Betrag + Richtung", any("Betrag + Richtung" in t and "Punkt A" in t for t in texte), str(texte)[:300])
    anwenden = next(b for b in w.prop_layout.parentWidget().findChildren(QPushButton) if b.text() == "Anwenden")
    anwenden.click()
    pump(6)
    bc_a = next(b for b in w.bcs if b["key"] == key_ab)
    check("C11 Anwenden ohne Aenderung: Herkunft bleibt", bc_a.get("kraft_richtung", {}).get("modus") == "punkte")
    eigenschaften(key_ab)
    zeilen = [e for e in w.prop_layout.parentWidget().findChildren(QLineEdit)]
    # Komponenten X aendern
    x_feld = next((e for e in zeilen if e.text() in ("600", "600.0")), None)
    if x_feld is not None:
        x_feld.setText("550")
        next(b for b in w.prop_layout.parentWidget().findChildren(QPushButton) if b.text() == "Anwenden").click()
        pump(6)
        bc_a = next(b for b in w.bcs if b["key"] == key_ab)
        check("C12 Komponente von Hand geaendert: Wert uebernommen, Herkunft verworfen", abs(bc_a["value"][0] - 550.0) < 1e-9 and not bc_a.get("kraft_richtung"),
              str((bc_a["value"], bc_a.get("kraft_richtung"))))
        w.ru_rueckgaengig()
        pump(4)
        bc_a = next(b for b in w.bcs if b["key"] == key_ab)
        check("C13 Rueckgaengig stellt Wert und Herkunft her", abs(bc_a["value"][0] - 600.0) < 1e-9 and bc_a.get("kraft_richtung"),
              str((bc_a["value"], bc_a.get("kraft_richtung"))))
    else:
        check("C12 X-Feld im Eigenschaftsfeld gefunden", False, str([e.text() for e in zeilen]))

    # C14: Lastschritte wie bei jeder Kraft
    w.setze_lastschritte(key_ab, schritte={"1": 0.5, "2": 1.0})
    from src.bc_arten import schritt_faktor, schrittzahl
    b_ = next(b for b in w.bcs if b["key"] == key_ab)
    check("C14 Lastschritte: 2 Schritte, Faktor 0,5 / 1", schrittzahl(w.bcs) == 2 and schritt_faktor(b_, 1, 2) == 0.5 and schritt_faktor(b_, 2, 2) == 1.0)
    w.setze_lastschritte(key_ab, schritte=None)

    # C15: Speichern und Laden
    projekt = os.path.join(arbeit, "vk1proj", "vk1proj.json")
    os.makedirs(os.path.dirname(projekt), exist_ok=True)
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (projekt, ""))
    vor = {b["key"]: (list(b["value"]) if isinstance(b["value"], list) else b["value"], b.get("kraft_richtung")) for b in w.bcs if b["type"] == "force"}
    w.save_project_files()
    w.setWindowModified(False)
    w.close()
    w3 = M.MainWindow()
    w3.resize(1500, 900)
    w3.show()
    pump(10)
    w3.load_project_file(projekt)
    pump(20)
    nach = {b["key"]: (list(b["value"]) if isinstance(b["value"], list) else b["value"], b.get("kraft_richtung")) for b in w3.bcs if b["type"] == "force"}
    check("C15 Speichern + Laden: Werte und Herkunft aller Kraefte gleich", vor == nach and any(v[1] for v in nach.values()),
          f"{len(vor)} vor, {len(nach)} nach")
    bild(w3, "geladen_pfeile")
    w3.setWindowModified(False)
    w3.close()

    # ======================================================================== D  Rechnung Rapid
    parts = G.import_shapes([Box(200, 20, 20, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 100)
    lager = G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(0, 0.0)))
    punktA, punktB = [0.0, 0.0, 0.0], [0.0, 60.0, -80.0]
    komp_ab = LR.komponenten(1000.0, LR.richtung_punkte(punktA, punktB))
    komp_hand = [0.0, 600.0, -800.0]
    check("D0 A->B (0;60;-80) ergibt von Hand (0; 600; -800)", np.allclose(komp_ab, komp_hand, atol=1e-9), str(komp_ab))

    def rechne(komp):
        b = G.bc("force", "Kraft Vektor X,Y,Z (N)", list(komp), G.faces(parts, G.plane_at(0, 200.0)))
        return G.solve(parts, vox, pitch, [lager, b])
    t1 = time.time()
    r1, r2 = rechne(komp_ab), rechne(komp_hand)
    u1, u2 = (np.asarray(r["displacements"]).reshape(-1, 3) for r in (r1, r2))
    vm1, vm2 = (np.asarray(r["nodal_vm"] if "nodal_vm" in r else r.get("von_mises", [0.0])) for r in (r1, r2))
    spitze = lambda u: np.abs(u).max(axis=0)  # noqa: E731
    check("D1 Rapid: A->B und dieselben Komponenten von Hand: Verschiebungen gleich auf 0,1 %",
          np.allclose(u1, u2, rtol=1e-3, atol=1e-9) and spitze(u1)[2] > 0.1, f"{spitze(u1)} / {spitze(u2)}")
    if vm1.size > 1:
        check("D2 Rapid: Von-Mises-Maximum gleich auf 0,1 %", abs(vm1.max() / vm2.max() - 1) < 1e-3, f"{vm1.max()} / {vm2.max()}")
    # Handrechnung: Biegung um y (Fz) und um z (Fy): w = F L^3 / (3 E I)
    E, L, b_, h_ = 210000.0, 200.0, 20.0, 20.0
    I = b_ * h_ ** 3 / 12.0
    w_soll_z = 800.0 * L ** 3 / (3 * E * I)
    w_soll_y = 600.0 * L ** 3 / (3 * E * I)
    check("D3 Handrechnung Balken (EI): Spitze z und y innerhalb 5 %", abs(spitze(u1)[2] / w_soll_z - 1) < 0.05 and abs(spitze(u1)[1] / w_soll_y - 1) < 0.05,
          f"z {spitze(u1)[2]:.4f} (Soll {w_soll_z:.4f}), y {spitze(u1)[1]:.4f} (Soll {w_soll_y:.4f})")
    print(f"      Rechnung Rapid 2x: {time.time() - t1:.0f} s", flush=True)

    # ======================================================================== E  Rechnung Exact (CalculiX, nur CPU)
    try:
        from src.praezise import ccx_lauf
        from src.praezise import geometrie as PG
        from src.praezise import rechnung as RE
        from src.praezise.ccx_lauf import finde_ccx
        ccx_da = bool(finde_ccx())
    except Exception:  # noqa: BLE001 – ohne ccx/Gmsh wird Teil E ausgelassen
        ccx_da = False
    if not ccx_da:
        print("INFO  Teil E (Exact) ausgelassen: CalculiX nicht gefunden", flush=True)
    else:
        import json
        cases = os.path.join(ROOT, "validation", "cases")
        daten0 = json.load(open(os.path.join(cases, "P3_Kragbalken_KraftVektor.json"), encoding="utf-8"))
        # P3: Balken 400 mm, Kraft auf die Stirn; hier schraeg: A = (0;0;0) -> B = (0;60;-80), 1000 N
        def exact(komp, name):
            d = json.loads(json.dumps(daten0))
            for b in d["bcs"]:
                if b["type"] == "force":
                    b["value"] = [float(c) for c in komp]
            a, sh = PG.auftrag_aus_daten(d, cases, name=name)
            return RE.rechne(a, sh, basis=os.path.join(arbeit, "exact_" + name)).lastfall().felder
        t2 = time.time()
        f1, f2 = exact(komp_ab, "ab"), exact(komp_hand, "hand")
        e1, e2 = (np.asarray(f["displacements"], float) for f in (f1, f2))
        check("E1 Exact: A->B und Komponenten von Hand: Verschiebungen gleich auf 0,1 %",
              np.allclose(e1, e2, rtol=1e-3, atol=1e-9) and np.abs(e1).max() > 0.1, f"{np.abs(e1).max():.4f} / {np.abs(e2).max():.4f}")
        uy_, uz_ = np.abs(e1[:, 1]).max(), np.abs(e1[:, 2]).max()
        check("E2 Exact: Verhaeltnis der Durchbiegungen y/z = 600/800 (innerhalb 3 %)", abs(uy_ / uz_ / 0.75 - 1) < 0.03, f"{uy_ / uz_:.4f}")
        print(f"      Exact 2x: {time.time() - t2:.0f} s; max |u| {np.abs(e1).max():.4f} mm", flush=True)

    # ======================================================================== F  Pfeilrichtungen (Druck bleibt, Zug aussen)
    import pyvista as pv
    w4 = M.MainWindow()
    w4.resize(1500, 900)
    w4.show()
    pump(10)
    w4.on_import_cad(step)
    pump(10)

    def fl4(achse, wert):
        for f in w4.cad_parts[0]["shape"].faces():
            c = f.center()
            if "PLANE" in str(f.geom_type).upper() and abs((c.X, c.Y, c.Z)[achse] - wert) < 1e-6:
                return f

    def richtung(act, f):
        """'hinein' wenn der Pfeil auf die Flaeche zeigt (Spitze an der Flaeche), 'heraus' wenn er von ihr weg zeigt, 'quer' wenn er
        in der Flaechenebene liegt. Der Kegelansatz (groesster Abstand zur Achse) liegt bei 25 % (Spitze vorn) bzw. 75 % der Laenge."""
        n = f.normal_at(f.center())
        n = np.array([n.X, n.Y, n.Z])
        c = np.array([f.center().X, f.center().Y, f.center().Z])
        P = np.asarray(pv.wrap(act.GetMapper().GetInput()).points)
        t = (P - c) @ n
        if t.max() - t.min() < 0.3 * 20.0:
            return "quer"
        r = np.linalg.norm((P - c) - np.outer(t, n), axis=1)
        t_basis = t[int(np.argmax(r))]
        return "hinein" if (t_basis - t.min()) < 0.5 * (t.max() - t.min()) else "heraus"

    fall_f = {"x": fl4(0, 200.0), "z": fl4(2, 20.0)}
    n_f = {k: np.array([f.normal_at(f.center()).X, f.normal_at(f.center()).Y, f.normal_at(f.center()).Z]) for k, f in fall_f.items()}
    faelle = []                                    # (Name, Typ, Untertyp, Wert, Flaeche, erwartet)
    for fk in ("x", "z"):
        n_ = n_f[fk]
        quer = [float(c) for c in np.roll(n_, 1) * 100.0]        # liegt in der Flaechenebene
        faelle += [(f"Kraft Normal +100 ({fk})", "force", "Kraft Normal (N)", 100.0, fk, "hinein"),
                   (f"Kraft Normal -100 ({fk})", "force", "Kraft Normal (N)", -100.0, fk, "heraus"),
                   (f"Druck +5 ({fk})", "force", "Druck (MPa)", 5.0, fk, "hinein"),
                   (f"Druck -5 ({fk})", "force", "Druck (MPa)", -5.0, fk, "heraus"),
                   (f"Kraft Vektor in die Flaeche ({fk})", "force", "Kraft Vektor X,Y,Z (N)", [float(c) for c in -100.0 * n_], fk, "hinein"),
                   (f"Kraft Vektor aus der Flaeche ({fk})", "force", "Kraft Vektor X,Y,Z (N)", [float(c) for c in 100.0 * n_], fk, "heraus"),
                   (f"Kraft Vektor quer ({fk})", "force", "Kraft Vektor X,Y,Z (N)", quer, fk, "quer")]
    for name, typ, sub, wert, fk, soll in faelle:
        f = fall_f[fk]
        w4._apply_bc_to_selection(typ, sub, wert, str(wert), override_faces=[{"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}])
        bc_ = w4.bcs[-1]
        ist = richtung(w4.actors[bc_["key"]][1], f)
        check(f"F Pfeil beim Anlegen: {name} = {soll}", ist == soll, ist)
    pump(4)
    w4._lastpfeile_aktualisieren()                  # Lastfall-/Schrittanzeige zeichnet die Pfeile neu (lastfaelle.py)
    ist_alle = []
    for (name, typ, sub, wert, fk, soll), bc_ in zip(faelle, w4.bcs):
        acts = w4.actors[bc_["key"]]
        ist = richtung(acts[1], fall_f[fk]) if len(acts) > 1 else "kein Pfeil"
        ist_alle.append((name, soll, ist))
        check(f"F Pfeil nach Neuzeichnen (Lastfallanzeige): {name} = {soll}", ist == soll, ist)
    # Vorschau im Dialog
    w4.selected_faces = [{"face": fall_f["x"], "hash": M.face_hash(fall_f["x"]), "mesh": face_to_polydata(fall_f["x"]), "part_idx": 0}]
    for name, idx, bet, komp, soll in (("Kraft Normal +100", 0, "100", ("", "", ""), "hinein"), ("Kraft Normal -100", 0, "-100", ("", "", ""), "heraus"),
                                       ("Druck +5", 2, "5", ("", "", ""), "hinein"), ("Druck -5", 2, "-5", ("", "", ""), "heraus"),
                                       ("Vektor +x (heraus)", 1, "", ("100", "0", "0"), "heraus"), ("Vektor -x (hinein)", 1, "", ("-100", "0", "0"), "hinein")):
        w4._lastpfeil_vorschau(idx, bet, komp)
        act = getattr(w4, "_lastpfeil_act", None)
        check(f"F Vorschaupfeil im Dialog: {name} = {soll}", act is not None and richtung(act, fall_f["x"]) == soll,
              richtung(act, fall_f["x"]) if act is not None else "kein Pfeil")
    w4._lastpfeil_entfernen()
    w4.setWindowModified(False)
    w4.close()

    n_ok, n_all = sum(ERG), len(ERG)
    print(f"\nGESAMT: {n_ok}/{n_all} bestanden, {time.time() - t0:.0f} s", flush=True)
    return 0 if n_ok == n_all else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
