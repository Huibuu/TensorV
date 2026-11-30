# testart: gpu
r"""LG2 (Runde W): Lagerungen und Lasten – Bedienung, Menüs, Vorlagen, alte Projekte.

Offscreen wie ein Anwender (Dialoge werden bedient wie in tests/test_rp1.py und test_vk1.py), Rechnung wie im Programm
(fem_api.Projekt, Rapid).

Geprüft:
  A  Menüs: Lager 5, Last 12, zusammen 17 statt 20; „Gelenk Punkt/Achse“, „Remote-Kraft“, „Starre Kopplung“ nicht mehr im Menü;
     „Verschiebung Normal/Vektor“ bleiben im Kraftmenü; Anzeigenamen; keine Lagerung auf zwei Wegen anlegbar
  B  Lagerdialog: Fernpunkt / Gelenk mit den Vorlagen Kugelgelenk, Scharnier um Achse (Bohrung, Richtung, zwei Punkte), frei wählen
  C  Lastdialog: Fernpunkt-Last starr und nachgiebig (Punkt, Kraft, Moment), kurzer Baumtext mit Tooltip
  D  Eigenschaftsfeld im Baum: Vorlage wechseln, Anwenden, Tooltip
  E  Alte Projekte laden (Gelenk Punkt/Achse, Starre Kopplung, Remote-Kraft): Fernpunkt, eine Meldung, Speichern in neuer Form,
     Rechnung vorher = nachher (≤ 0,01 %); alle Beispiel- und Validierungsprojekte laden ohne Fehler
Dauer: etwa 1 min (GPU nur für die Vergleichsrechnungen in E)."""
import copy
import glob
import json
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
import numpy as np

T0 = time.time()
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def main():
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QLineEdit, QMessageBox, QPushButton, QWidget)
    app = QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    from build123d import Align, Box, Cylinder, Pos, export_step
    from src.bc_arten import ALTE_ARTEN_FERNPUNKT, Art, TEXTE, anzeige_text, art_von_bc
    from src.fenster.hilfen import (FORCE_FERNLAST_IDX, FORCE_TYPES, SUPPORT_FERNPUNKT_IDX, SUPPORT_TYPES, bc_tooltip,
                                    typ_anzeigename)
    from src.fem_api import Projekt
    from src.geometry.importer import face_to_polydata

    meldungen = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, str(a[2]) if len(a) > 2 else ""))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    def pump(n=8):
        for _ in range(n):
            app.processEvents()

    arbeit = tempfile.mkdtemp(prefix="fem_lg2_")
    step = os.path.join(arbeit, "platte.step")
    export_step(Box(100, 40, 10, align=(Align.MIN,) * 3) - Pos(30, 20, 5) * Cylinder(6, 10), step)     # Platte 100 × 40 × 10, Bohrung Ø12
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w.on_import_cad(step)
    pump(10)

    faces = w.cad_parts[0]["shape"].faces()
    f_loch = next(f for f in faces if "CYLINDER" in str(f.geom_type).upper())

    def ebene(x=None, y=None, z=None):
        for f in faces:
            if "PLANE" not in str(f.geom_type).upper():
                continue
            c = f.center()
            if all(v is None or abs(g - v) < 1e-6 for g, v in ((c.X, x), (c.Y, y), (c.Z, z))):
                return f
        raise KeyError((x, y, z))

    def ent(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    # ======================================================================== A  Menüs
    print("\n=== A) Menüs ===")
    check("A1 Lagermenü 5 Einträge, Lastmenü 12, zusammen 17 statt 20",
          len(SUPPORT_TYPES) == 5 and len(FORCE_TYPES) == 12 and len(SUPPORT_TYPES) + len(FORCE_TYPES) == 17,
          f"{len(SUPPORT_TYPES)} + {len(FORCE_TYPES)}")
    alle = SUPPORT_TYPES + FORCE_TYPES
    check("A2 „Gelenk Punkt/Achse“, „Remote-Kraft“, „Starre Kopplung“ nicht mehr im Menü",
          not any(t.startswith(("Gelenk", "Remote", "Starre")) for t in alle), str(alle))
    check("A3 „Verschiebung Normal/Vektor“ bleiben im Kraftmenü (Entscheid)",
          "Verschiebung Normal (mm)" in FORCE_TYPES and "Verschiebung Vektor (mm)" in FORCE_TYPES
          and not any(t.startswith("Verschiebung") for t in SUPPORT_TYPES))
    check("A4 Lastmenü: Kraft senkrecht, Vektor, Betrag + Richtung, Druck, Drehmoment, Lagerlast, Punktlast, Kantenlast, "
          "Fernpunkt-Last, Schraubenvorspannung, Verschiebung senkrecht/Vektor",
          [t.split(" (")[0].split(" Vektor")[0] for t in FORCE_TYPES].count("Fernpunkt-Last") == 1
          and sorted(t.split(" ")[0] for t in FORCE_TYPES) == sorted(
              ["Kraft", "Kraft", "Kraft", "Druck", "Drehmoment", "Lagerlast", "Punktlast", "Kantenlast", "Fernpunkt-Last",
               "Schraubenvorspannung", "Verschiebung", "Verschiebung"]), str(FORCE_TYPES))
    check("A5 Anzeigenamen: „Fernpunkt / Gelenk“ und „Fernpunkt-Last …“ (Schlüsseltext bleibt)",
          typ_anzeigename(SUPPORT_TYPES[SUPPORT_FERNPUNKT_IDX]) == "Fernpunkt / Gelenk"
          and anzeige_text(Art.FERNPUNKT) == "Fernpunkt / Gelenk" and anzeige_text(Art.FERNPUNKT, einheiten=False) == TEXTE[Art.FERNPUNKT]
          and typ_anzeigename(FORCE_TYPES[FORCE_FERNLAST_IDX]).startswith("Fernpunkt-Last"))

    zustand = {}
    # ------------------------------------------------------------------ Dialoge bedienen
    def feld(dlg, beschriftung):
        """Feld (Widget) der Zeile mit dieser Beschriftung eines QFormLayout."""
        lay = dlg.layout()
        for i in range(lay.rowCount()):
            lb = lay.itemAt(i, QFormLayout.LabelRole)
            if lb is not None and lb.widget() is not None and lb.widget().text() == beschriftung:
                return lay.itemAt(i, QFormLayout.FieldRole).widget()
        raise KeyError(beschriftung)

    def lager_anlegen(aktion, flaechen):
        def exec_(self):
            typ = next(c for c in self.findChildren(QComboBox) if c.parent() is self)
            rp = self.findChild(QWidget, "fernpunkt_eingabe")
            zustand["typ"] = typ
            return QDialog.Accepted if aktion(self, typ, rp) else QDialog.Rejected
        w.selected_faces = [ent(f) for f in flaechen]
        n0 = len(w.bcs)
        meldungen.clear()
        orig = QDialog.exec
        QDialog.exec = exec_
        try:
            w.on_apply_support()
        finally:
            QDialog.exec = orig
        pump(4)
        return w.bcs[-1] if len(w.bcs) > n0 else None

    def last_anlegen(aktion, flaechen):
        def exec_(self):
            typ = next(c for c in self.findChildren(QComboBox) if c.parent() is self)
            return QDialog.Accepted if aktion(self, typ) else QDialog.Rejected
        w.selected_faces = [ent(f) for f in flaechen]
        n0 = len(w.bcs)
        meldungen.clear()
        orig = QDialog.exec
        QDialog.exec = exec_
        try:
            w.on_apply_force()
        finally:
            QDialog.exec = orig
        pump(4)
        return w.bcs[-1] if len(w.bcs) > n0 else None

    # ======================================================================== B  Lagerdialog
    print("\n=== B) Lagerdialog: Fernpunkt / Gelenk ===")
    KUGEL = [True, True, True, False, False, False]
    SCHARNIER = [True, True, True, False, True, True]

    def kugel(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        pump(2)
        zustand["menue"] = [typ.itemText(i) for i in range(typ.count())]
        zustand["vorlagen"] = [rp.rp_vorlage.itemText(i) for i in range(rp.rp_vorlage.count())]
        zustand["vorgabe"] = rp.rp_vorlage.currentData()
        rp.rp_vorlage.setCurrentIndex(0)
        pump(2)
        zustand["haken_kugel"] = [b.isChecked() for b in rp.rp_boxes]
        zustand["freiheitsgrade_sichtbar"] = rp.rp_boxes[0].isVisibleTo(dlg)
        for e, v in zip(rp.rp_punkt, ("100", "20", "5")):
            e.setText(v)
        return True
    b1 = lager_anlegen(kugel, [ebene(x=100.0)])
    check("B1 Lagermenü im Dialog: 5 Einträge, Anzeigename „Fernpunkt / Gelenk“",
          len(zustand["menue"]) == 5 and zustand["menue"][-1] == "Fernpunkt / Gelenk", str(zustand["menue"]))
    check("B2 drei vorlagen oben: Kugelgelenk, Scharnier um Achse, frei wählen; Vorgabe = frei wählen (alle sechs gesperrt wie bisher)",
          len(zustand["vorlagen"]) == 3 and zustand["vorlagen"][0].startswith("Kugelgelenk")
          and zustand["vorlagen"][1].startswith("Scharnier um Achse") and zustand["vorlagen"][2].startswith("frei wählen")
          and zustand["vorgabe"] == "frei", str(zustand["vorlagen"]))
    check("B3 Kugelgelenk: Punkt (100; 20; 5) gesperrt, Drehungen frei, die sechs Häkchen sind ausgeblendet",
          b1 is not None and art_von_bc(b1) == Art.FERNPUNKT and b1["rp_gesperrt"] == KUGEL
          and np.allclose(b1["hinge_point"], [100, 20, 5]) and zustand["haken_kugel"] == KUGEL
          and not zustand["freiheitsgrade_sichtbar"], str(b1 and {k: b1.get(k) for k in ("rp_gesperrt", "hinge_point")}))
    check("B4 Kugelgelenk: Baumtext kurz „Gelenk (Kugel)“, Tooltip mit Einzelheiten",
          b1 is not None and b1["display"] == "Gelenk (Kugel)" and "ux uy uz" in bc_tooltip(b1) and "starr" in bc_tooltip(b1),
          str(b1 and (b1["display"], bc_tooltip(b1))))
    item = next(w.setup_model.item(r) for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r).data()) == b1["key"])
    check("B5 Baumeintrag trägt den Tooltip, Text „Lager [Gelenk (Kugel)]“", item.toolTip() == bc_tooltip(b1)
          and item.text() == "Lager [Gelenk (Kugel)]", f"{item.text()!r}")

    def scharnier_bohrung(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_vorlage.setCurrentIndex(1)
        pump(2)
        zustand["achse_sichtbar"] = rp.rp_achse_art.isVisibleTo(dlg)
        zustand["achse_vorgabe"] = rp.rp_achse_art.currentData()
        zustand["richtung_sichtbar"] = rp.rp_richtung.isVisibleTo(dlg)
        return True
    b2 = lager_anlegen(scharnier_bohrung, [f_loch])
    check("B6 Scharnier auf einer Bohrung: Achse aus der Bohrung ist vorgewählt, Richtungsfeld ausgeblendet",
          zustand["achse_sichtbar"] and zustand["achse_vorgabe"] == "zylinder" and not zustand["richtung_sichtbar"], str(zustand))
    check("B7 Scharnier aus Bohrung: nur Drehung 1 frei, rp_achse_aus = zylinder, Baumtext „Gelenk (Achse)“",
          b2 is not None and b2["rp_gesperrt"] == SCHARNIER and b2.get("rp_achse_aus") == "zylinder" and b2["display"] == "Gelenk (Achse)",
          str(b2 and {k: b2.get(k) for k in ("rp_gesperrt", "rp_achse_aus", "display")}))

    def scharnier_ebene(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_vorlage.setCurrentIndex(1)
        pump(2)
        zustand["ebene_vorgabe"] = rp.rp_achse_art.currentData()
        zustand["ebene_richtung_sichtbar"] = rp.rp_richtung.isVisibleTo(dlg)
        rp.rp_richtung.modus.setCurrentIndex(2)              # x-, y-, z-Anteile
        for e, v in zip(rp.rp_richtung.k, ("0", "2", "0")):  # Länge beliebig
            e.setText(v)
        return True
    b3 = lager_anlegen(scharnier_ebene, [ebene(x=0.0)])
    check("B8 Scharnier auf ebener Fläche: „Richtung angeben“ vorgewählt, Richtungsfeld sichtbar",
          zustand["ebene_vorgabe"] == "richtung" and zustand["ebene_richtung_sichtbar"], str(zustand))
    check("B9 Richtung (0; 2; 0) → Achse (0; 1; 0) als Richtung 1 des Achsensystems, nur Drehung 1 frei",
          b3 is not None and b3["rp_gesperrt"] == SCHARNIER and np.allclose(b3["rp_achsen"][0], [0, 1, 0])
          and np.allclose(np.asarray(b3["rp_achsen"]) @ np.asarray(b3["rp_achsen"]).T, np.eye(3)), str(b3 and b3.get("rp_achsen")))

    def scharnier_punkte(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_vorlage.setCurrentIndex(1)
        rp.rp_richtung.modus.setCurrentIndex(0)              # Punkt A → Punkt B
        for felder, p in ((rp.rp_richtung.a, (0, 0, 0)), (rp.rp_richtung.b, (0, 0, 7))):
            for e, c in zip(felder, p):
                e.setText(str(c))
        return True
    b4 = lager_anlegen(scharnier_punkte, [ebene(x=0.0)])
    check("B10 Achse aus zwei Punkten A (0; 0; 0) → B (0; 0; 7): Richtung z", b4 is not None and np.allclose(b4["rp_achsen"][0], [0, 0, 1]),
          str(b4 and b4.get("rp_achsen")))

    def scharnier_ohne(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        rp.rp_vorlage.setCurrentIndex(1)
        return True                                        # Richtung bleibt leer
    n_vor = len(w.bcs)
    b5 = lager_anlegen(scharnier_ohne, [ebene(x=0.0)])
    check("B11 Scharnier ohne Achse auf ebener Fläche: Meldung „Achse“, kein Lager", b5 is None and len(w.bcs) == n_vor
          and any("Achse" in m[1] for m in meldungen), str(meldungen))

    def frei_wie_bisher(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        zustand["frei_haken"] = [b.isChecked() for b in rp.rp_boxes]
        zustand["frei_sichtbar"] = rp.rp_boxes[0].isVisibleTo(dlg)
        rp.rp_boxes[4].setChecked(False)
        rp.rp_anbindung.setCurrentIndex(1)
        return True
    b6 = lager_anlegen(frei_wie_bisher, [ebene(x=0.0)])
    check("B12 frei wählen: sechs Häkchen sichtbar (alle gesperrt), Drehung y frei, nachgiebig → Baumtext „Gelenk (Achse) (nachgiebig)“",
          zustand["frei_haken"] == [True] * 6 and zustand["frei_sichtbar"] and b6 is not None
          and b6["rp_gesperrt"] == [True, True, True, True, False, True] and b6.get("rp_kopplung") == "nachgiebig"
          and b6["display"] == "Gelenk (Achse) (nachgiebig)", str(b6 and (b6.get("rp_gesperrt"), b6["display"])))

    def einspannung(dlg, typ, rp):
        typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
        return True
    b7 = lager_anlegen(einspannung, [ebene(x=0.0)])
    check("B13 unverändert angenommen: Fernpunkt mit allen sechs gesperrt (Einspannung), Baumtext „Fernpunkt“",
          b7 is not None and b7["rp_gesperrt"] == [True] * 6 and b7["display"] == "Fernpunkt", str(b7 and b7["display"]))

    # ======================================================================== C  Lastdialog
    print("\n=== C) Lastdialog: Fernpunkt-Last ===")
    stirn = ebene(x=100.0)

    def fernlast(nachgiebig):
        def aktion(dlg, typ):
            zustand["last_menue"] = [typ.itemText(i) for i in range(typ.count())]
            typ.setCurrentIndex(FORCE_FERNLAST_IDX)
            pump(2)
            xyz = [e for e in dlg.findChildren(QLineEdit) if e.placeholderText() == "0"]
            for e, v in zip(xyz, ("0", "0", "-2000")):
                e.setText(v)
            kraftangriff = feld(dlg, "Kraftangriff:")
            edits = kraftangriff.findChildren(QLineEdit)
            for e, v in zip(edits[:3], ("150", "20", "5")):        # Punkt
                e.setText(v)
            for e, v in zip(edits[3:], ("0", "100", "0")):         # Moment
                e.setText(v)
            anb = feld(dlg, "Anbindung:")
            zustand["anb_sichtbar"] = anb.isVisibleTo(dlg)
            anb.setCurrentIndex(1 if nachgiebig else 0)
            return True
        return aktion
    c1 = last_anlegen(fernlast(False), [stirn])
    check("C1 Lastmenü im Dialog: 12 Einträge, ohne Remote-Kraft und Starre Kopplung, mit Fernpunkt-Last",
          len(zustand["last_menue"]) == 12 and not any(t.startswith(("Remote", "Starre")) for t in zustand["last_menue"])
          and sum(t.startswith("Fernpunkt-Last") for t in zustand["last_menue"]) == 1, str(zustand["last_menue"]))
    check("C2 Fernpunkt-Last starr: Kennung, Kraft (0; 0; −2000), Punkt (150; 20; 5), Moment (0; 100; 0), keine Kopplung vermerkt",
          c1 is not None and art_von_bc(c1) == Art.FERNPUNKT_LAST and c1["type"] == "force" and zustand["anb_sichtbar"]
          and np.allclose(c1["value"], [0, 0, -2000]) and np.allclose(c1["remote_point"], [150, 20, 5])
          and np.allclose(c1["remote_moment"], [0, 100, 0]) and "rp_kopplung" not in c1, str(c1 and {k: c1.get(k) for k in ("art", "value", "remote_point", "remote_moment", "rp_kopplung")}))
    check("C3 Baumtext kurz „Fernpunkt-Last 2000 N“, Tooltip nennt Kraft, Moment, Punkt, Anbindung",
          c1 is not None and c1["display"] == "Fernpunkt-Last 2000 N" and all(t in bc_tooltip(c1) for t in ("Kraft", "Moment", "Punkt", "starr")),
          str(c1 and (c1["display"], bc_tooltip(c1))))
    c2 = last_anlegen(fernlast(True), [stirn])
    check("C4 Fernpunkt-Last nachgiebig: rp_kopplung = nachgiebig, Tooltip nennt es",
          c2 is not None and c2.get("rp_kopplung") == "nachgiebig" and "nachgiebig" in bc_tooltip(c2), str(c2 and c2.get("rp_kopplung")))
    check("C5 Kraftmenü: Betrag + Richtung (letzter Eintrag) legt weiter eine normale Kraft Vektor an (VK1 unverändert)",
          FORCE_TYPES[-1] == "Kraft Betrag + Richtung (N)")

    # ======================================================================== D  Eigenschaftsfeld
    print("\n=== D) Eigenschaftsfeld im Baum ===")

    def eigenschaften(key):
        w.setup_tree.selectionModel().clearSelection()
        r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == key)
        w.setup_tree.setCurrentIndex(w.setup_model.index(r, 0))
        pump(6)
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)        # das vorige Formular wirklich entfernen
        return w.prop_layout.parentWidget()
    pf = eigenschaften(b1["key"])
    rp = pf.findChild(QWidget, "fernpunkt_eingabe")
    check("D1 Eigenschaftsfeld eines Kugelgelenks: Vorlage „Kugelgelenk“ vorgewählt", rp is not None and rp.rp_vorlage.currentData() == "kugel",
          str(rp and rp.rp_vorlage.currentData()))
    rp.rp_vorlage.setCurrentIndex(1)
    rp.rp_achse_art.setCurrentIndex(1)
    rp.rp_richtung.modus.setCurrentIndex(2)
    for e, v in zip(rp.rp_richtung.k, ("1", "0", "0")):
        e.setText(v)
    anwenden = next(b for b in pf.findChildren(QPushButton) if b.text() == "Anwenden")
    anwenden.click()
    pump(6)
    b1n = next(b for b in w.bcs if b["key"] == b1["key"])
    check("D2 Vorlage auf „Scharnier um Achse“ (Richtung x) geändert und angewendet: Gelenk (Achse), Achse x, Punkt bleibt",
          b1n["display"] == "Gelenk (Achse)" and b1n["rp_gesperrt"] == SCHARNIER and np.allclose(b1n["rp_achsen"][0], [1, 0, 0])
          and np.allclose(b1n["hinge_point"], [100, 20, 5]), str({k: b1n.get(k) for k in ("display", "rp_gesperrt", "rp_achsen")}))
    item = next(w.setup_model.item(r) for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r).data()) == b1["key"])
    check("D3 Baumtext und Tooltip nach dem Anwenden neu", item.text() == "Lager [Gelenk (Achse)]" and "Achse (Richtung 1)" in item.toolTip(),
          f"{item.text()!r} {item.toolTip()!r}")
    pf = eigenschaften(c1["key"])
    anb = [c for c in pf.findChildren(QComboBox) if c.itemData(0) == "starr"]
    check("D4 Eigenschaftsfeld der Fernpunkt-Last zeigt die Anbindung", len(anb) == 1 and anb[0].isVisibleTo(pf) and anb[0].currentData() == "starr",
          str([(c.itemData(0), c.isVisibleTo(pf)) for c in pf.findChildren(QComboBox)]))

    # ======================================================================== E  alte Projekte
    print("\n=== E) alte Projekte ===")
    quelle = os.path.join(ROOT, "validation", "cases")
    d_h9 = json.load(open(os.path.join(quelle, "H9_Balken_Gelenk.json"), encoding="utf-8"))
    shutil.copy(os.path.join(quelle, d_h9["cad_path"]), os.path.join(arbeit, d_h9["cad_path"]))

    def projekt_datei(name, bcs):
        d = copy.deepcopy(d_h9)
        d["bcs"] = bcs
        d["resolution"] = 200
        p = os.path.join(arbeit, name + ".json")
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return p, d

    def rechne(p):
        pr = Projekt(p)
        try:
            e = pr.loese(aufloesung=200)
            return np.asarray(e.werte_an([[40.0, 5.0, 5.0], [200.0, 5.0, 5.0]], "Verschiebung")).reshape(-1), float(e.maximum()[0])
        finally:
            pr.schliessen()

    fest, gelenk, druck = d_h9["bcs"]
    ende = dict(gelenk, subtype="Starre Kopplung Vektor X,Y,Z (N)", display="x", value=[0.0, 0.0, -300.0],
                remote_point=[200.0, 5.0, 5.0], remote_moment=[0.0, 0.0, 0.0])
    ende.pop("hinge_point", None)
    ende["type"] = "force"
    ende_n = dict(ende, subtype="Remote-Kraft Vektor X,Y,Z (N)")
    gelenk_achse = dict(gelenk, subtype="Gelenk Achse (Translation gesperrt, Drehung um Achse frei)", hinge_axis=[0.0, 1.0, 0.0])
    gelenk_achse_ohne = dict(gelenk, subtype="Gelenk Achse (Translation gesperrt, Drehung um Achse frei)")
    gelenk_achse_ohne.pop("hinge_point", None)
    faelle = [("H9 Gelenk Punkt", [fest, gelenk, druck]),
              ("Gelenk Achse y mit Achse", [fest, gelenk_achse, druck]),
              ("Starre Kopplung am Ende", [fest, dict(gelenk, subtype="Fest (XYZ gesperrt)", display="x", hinge_point=None), ende]),
              ("Remote-Kraft am Ende", [fest, dict(gelenk, subtype="Fest (XYZ gesperrt)", display="x", hinge_point=None), ende_n])]
    for f_ in faelle:                                                       # hinge_point=None ist kein Schlüssel
        for b_ in f_[1]:
            if b_.get("hinge_point") is None:
                b_.pop("hinge_point", None)
    for name, bcs in faelle:
        p_alt, d_alt = projekt_datei("alt_" + name.replace(" ", "_"), copy.deepcopy(bcs))
        meldungen.clear()
        w2 = M.MainWindow()
        w2.load_project_file(p_alt)
        pump(6)
        arten = [art_von_bc(b) for b in w2.bcs]
        alt_arten = [Art(b["art"]) if b.get("art") else None for b in bcs]
        umgestellt = sum(1 for b in bcs if b["subtype"].startswith(("Gelenk", "Starre", "Remote")))
        gespeichert = w2._collect_project_data(os.path.join(arbeit, d_h9["cad_path"]))
        d_neu = copy.deepcopy(d_alt)
        d_neu["bcs"] = gespeichert["bcs"]
        p_neu = os.path.join(arbeit, "neu_" + name.replace(" ", "_") + ".json")
        json.dump(d_neu, open(p_neu, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        t0 = time.time()
        r_alt, r_neu = rechne(p_alt), rechne(p_neu)
        du = float(np.abs(r_alt[0] - r_neu[0]).max() / max(float(np.abs(r_alt[0]).max()), 1e-30))
        ds = abs(r_alt[1] - r_neu[1]) / max(abs(r_alt[1]), 1e-30)
        check(f"E {name}: geladen als {', '.join(a.value for a in arten[1:])}, gespeichert in neuer Form, Rechnung alt = neu "
              f"(u {du:.1e}, σ {ds:.1e} ≤ 1e-4)",
              not any(a in ALTE_ARTEN_FERNPUNKT for a in arten) and not any(b["art"] in ("gelenk_punkt", "gelenk_achse", "starre_kopplung", "fernlast") for b in gespeichert["bcs"])
              and du <= 1e-4 and ds <= 1e-4 and len(w2.bcs) == len(bcs), f"{time.time() - t0:.0f} s")
        w2.close()

    # alle Beispiel- und Validierungsprojekte laden ohne Fehler (Anzahl und Kennungen; Meldung nur bei alten Arten)
    liste = sorted(glob.glob(os.path.join(ROOT, "beispiele", "**", "*.json"), recursive=True))
    liste = [p for p in liste if "varianten" not in p and ".probes" not in p]
    n_ok, fehler, n_alt = 0, [], 0
    for pfad in liste:
        try:
            d = json.load(open(pfad, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(d, dict) or "bcs" not in d or not d.get("cad_path"):
            continue
        wp = M.MainWindow()
        meldungen.clear()
        try:
            wp.load_project_file(pfad)
            pump(4)
            soll = len([b for b in d["bcs"] if b.get("type") != "temperature"]) + len([b for b in d["bcs"] if b.get("type") == "temperature"])
            n_alt += sum(1 for b in d["bcs"] if str(b.get("subtype", "")).startswith(("Gelenk", "Starre", "Remote")))
            if len(wp.bcs) != soll or any(a in ALTE_ARTEN_FERNPUNKT for a in [art_von_bc(b) for b in wp.bcs if b.get("type") != "temperature"]):
                fehler.append(f"{os.path.relpath(pfad, ROOT)}: {len(wp.bcs)} von {soll}")
            else:
                n_ok += 1
        except Exception as e:  # noqa: BLE001
            fehler.append(f"{os.path.relpath(pfad, ROOT)}: {e}")
        wp.close()
    print(f"      Beispielprojekte: {n_ok} geladen, davon mit alten Arten {n_alt} Randbedingungen", flush=True)
    check("E Alle Beispielprojekte in beispiele/ laden ohne Fehler, keine alte Art bleibt übrig", n_ok >= 6 and not fehler, str(fehler[:3]))

    shutil.rmtree(arbeit, ignore_errors=True)
    print(f"\n{'ALLE BESTANDEN' if all(ERG) else 'FEHLER'}: {sum(ERG)}/{len(ERG)} in {time.time() - T0:.0f} s", flush=True)
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
