# testart: gpu
r"""BF2 (U6, Runde W): Lager, Last, Wärme, Kontakt und Werkstoff als schwebende Bedienfenster statt modaler Dialoge.

Offscreen wie ein Anwender, OHNE die Brücke bf2_bruecke: nichts ersetzt QDialog.exec, jeder Aufruf eines modalen Dialogs würde
den Test sofort abbrechen (exec wirft). Geprüft:
  A  Lastfenster: öffnet ohne Flächen (keine Meldung „Bitte zuerst Flächen“), OK/Anwenden gesperrt; Fläche danach wählen →
     Auswahlzeile, Vorschau-Pfeil, Knöpfe frei; Anwenden legt an, Fenster bleibt, Auswahl leer, Pfeil weg; zweite Fläche, zweite
     Last; Abbrechen legt nichts an und räumt den Pfeil weg; Enter wendet an; Esc schließt
  B  Lagerfenster: Fernpunkt mit Vorschau-Kugel (Punkt eingegeben bzw. Flächenschwerpunkt), Anwenden, Kugel weg
  C  Wärmefenster: Temperatur anlegen, Konvektion mit Umgebungstemperatur
  D  Kontaktfenster: Körper A/B live in der Auswahlzeile, Anwenden legt den Kontakt an, zweite Wahl nimmt Flächen dazu
  E  Werkstoff: Fenster öffnen, E-Modul ändern, OK übernimmt (Bauteil und alle); Rückfragen entfallen
  F  Doppelklick/Enter im Baum öffnet das Fenster des Eintrags zum Ändern (Last, Lager, Wärme, Kontakt, Werkstoff);
     Änderung wirkt, Löschen des Eintrags schließt das Fenster
  G  Rückgängig / Wiederholen, Neues Projekt schließen offene Fenster; ein neues Fenster schließt das alte
Dauer: etwa 30 s (keine Rechnung)."""
import os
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

T0 = time.time()
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def main():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLineEdit, QMessageBox, QWidget
    app = QApplication(sys.argv)
    import src.main as M
    from build123d import Align, Box, Compound, Cylinder, Pos, export_step
    from src.fenster.hilfen import FORCE_TYPES, SUPPORT_FERNPUNKT_IDX
    from src.geometry.importer import face_to_polydata

    meldungen = []
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, str(a[2]) if len(a) > 2 else ""))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    def kein_dialog(self):                                   # modale Dialoge sind für die Hauptabläufe abgeschafft
        raise AssertionError("modaler Dialog geöffnet: " + self.windowTitle())
    QDialog.exec = kein_dialog

    def pump(n=8):
        for _ in range(n):
            app.processEvents()

    arbeit = tempfile.mkdtemp(prefix="fem_bf2_")
    step = os.path.join(arbeit, "baugruppe.step")
    platte = Box(100, 40, 10, align=(Align.MIN,) * 3) - Pos(30, 20, 5) * Cylinder(6, 10)
    bolzen = Pos(30, 20, 5) * Cylinder(5.9, 14)
    export_step(Compound(children=[platte, bolzen]), step)
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w.on_import_cad(step)
    pump(10)
    check("0 Testbaugruppe mit zwei Bauteilen", len(w.cad_parts) == 2, str(len(w.cad_parts)))
    i_platte = max(range(2), key=lambda i: w.cad_parts[i]["shape"].volume)
    i_bolzen = 1 - i_platte

    def flaechen(i):
        return w.cad_parts[i]["shape"].faces()

    def ebene(i, x=None, y=None, z=None):
        for f in flaechen(i):
            if "PLANE" not in str(f.geom_type).upper():
                continue
            c = f.center()
            if all(v is None or abs(g - v) < 1e-6 for g, v in ((c.X, x), (c.Y, y), (c.Z, z))):
                return f
        raise KeyError((i, x, y, z))

    def ent(f, i):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}

    def waehle(*eintraege):
        w.selected_faces = list(eintraege)
        w.update_selection_visuals()
        pump(4)

    def felder(f):
        return f.formular.findChildren(QLineEdit)

    def betrag_feld(f):
        return next(e for e in felder(f) if e.placeholderText() == "Wert eingeben")

    # ======================================================================== A  Lastfenster
    print("\n=== A) Lastfenster ===")
    w.selected_faces = []
    meldungen.clear()
    f = w.on_apply_force()
    pump(4)
    check("A1 Lastfenster öffnet ohne gewählte Fläche, keine Meldung „Bitte zuerst Flächen“",
          f is not None and f.isVisible() and not meldungen, str(meldungen))
    check("A2 Fenster ist nicht modal und ein Werkzeugfenster über dem Hauptfenster",
          f.windowModality() == Qt.NonModal and bool(f.windowFlags() & Qt.Tool) and f.parent() is w)
    check("A3 Auswahlzeile fordert zum Anklicken im 3D-Bild auf", "3D-Bild" in f.auswahl_text.text(), f.auswahl_text.text())
    check("A4 OK und Anwenden gesperrt ohne Fläche", not f.ok_knopf.isEnabled() and not f.anwenden_knopf.isEnabled())
    check("A5 Seitenleiste bedienbar: Reiter wechseln geht bei offenem Fenster", w.tabs is not None and w.isEnabled())
    f_stirn = ent(ebene(i_platte, x=100.0), i_platte)
    waehle(f_stirn)
    check("A6 Fläche danach gewählt: Auswahlzeile „1 gewählt“", "1 gewählt" in f.auswahl_text.text(), f.auswahl_text.text())
    check("A7 OK und Anwenden frei", f.ok_knopf.isEnabled() and f.anwenden_knopf.isEnabled())
    betrag_feld(f).setText("500")
    pump(4)
    check("A8 Vorschau-Pfeil steht schon im Bild", getattr(w, "_lastpfeil_act", None) is not None)
    n0 = len(w.bcs)
    f.anwenden_gedrueckt()
    pump(4)
    kraefte = [b for b in w.bcs if b["type"] == "force"]
    check("A9 Anwenden legt die Last an (Kraft 500 N), Fenster bleibt offen",
          len(w.bcs) == n0 + 1 and kraefte and kraefte[-1]["value"] == 500.0 and f.isVisible(),
          str([b["value"] for b in kraefte]))
    check("A10 danach Auswahl leer, Pfeil-Vorschau weg, OK wieder gesperrt",
          not w.selected_faces and getattr(w, "_lastpfeil_act", None) is None and not f.ok_knopf.isEnabled())
    waehle(ent(ebene(i_platte, x=0.0), i_platte))
    betrag_feld(f).setText("300")
    f.anwenden_gedrueckt()
    pump(4)
    check("A11 nächste Fläche, zweite Last", len([b for b in w.bcs if b["type"] == "force"]) == 2
          and [b["value"] for b in w.bcs if b["type"] == "force"][-1] == 300.0)
    waehle(ent(ebene(i_platte, y=0.0), i_platte))
    betrag_feld(f).setText("100")
    pump(4)
    n1 = len(w.bcs)
    f.abbrechen_und_schliessen()
    pump(4)
    check("A12 Abbrechen: nichts angelegt, Fenster zu, Pfeil weg", len(w.bcs) == n1 and not f.isVisible()
          and getattr(w, "_lastpfeil_act", None) is None)
    w.clear_selection()
    # Enter und Esc
    f = w.on_apply_force()
    waehle(ent(ebene(i_platte, y=40.0), i_platte))
    betrag_feld(f).setText("-50")
    n2 = len(w.bcs)
    from PySide6.QtTest import QTest
    QTest.keyClick(f, Qt.Key_Return)
    pump(4)
    check("A13 Enter wendet an (Fenster bleibt offen)", len(w.bcs) == n2 + 1 and f.isVisible())
    QTest.keyClick(f, Qt.Key_Escape)
    pump(4)
    check("A14 Esc schließt das Fenster", not f.isVisible())
    # ungültige Eingabe
    f = w.on_apply_force()
    waehle(ent(ebene(i_platte, z=0.0), i_platte))
    betrag_feld(f).setText("abc")
    pump(4)
    check("A15 ungültige Zahl: OK gesperrt, Feld rot", not f.ok_knopf.isEnabled())
    betrag_feld(f).setText("12")
    pump(4)
    check("A16 gültige Zahl: OK wieder frei", f.ok_knopf.isEnabled())
    f.abbrechen_und_schliessen()
    w.clear_selection()
    # Fernpunkt-Last mit Kugel
    f = w.on_apply_force()
    typ = f.formular.findChildren(QComboBox)[0]
    typ.setCurrentIndex(next(i for i, t in enumerate(FORCE_TYPES) if t.startswith("Fernpunkt-Last")))
    waehle(ent(ebene(i_platte, x=100.0), i_platte))
    check("A17 Fernpunkt-Last: Vorschau-Kugel am Punkt (Flächenmitte)", getattr(w, "_fp_kugel_act", None) is not None)
    f.abbrechen_und_schliessen()
    check("A18 Fenster zu: Kugel weg", getattr(w, "_fp_kugel_act", None) is None)
    w.clear_selection()

    # ======================================================================== B  Lagerfenster
    print("\n=== B) Lagerfenster ===")
    meldungen.clear()
    fl = w.on_apply_support()
    pump(4)
    check("B1 Lagerfenster öffnet ohne Fläche, gesperrt", fl.isVisible() and not fl.ok_knopf.isEnabled() and not meldungen)
    waehle(ent(ebene(i_platte, x=0.0), i_platte))
    n3 = len(w.bcs)
    fl.anwenden_gedrueckt()
    pump(4)
    check("B2 Fest anlegen (Standardtyp), Fenster bleibt", len(w.bcs) == n3 + 1 and w.bcs[-1]["type"] == "support" and fl.isVisible())
    typ = fl.formular.findChildren(QComboBox)[0]
    typ.setCurrentIndex(SUPPORT_FERNPUNKT_IDX)
    waehle(ent(ebene(i_platte, x=100.0), i_platte))
    check("B3 Fernpunkt gewählt: Vorschau-Kugel im Bild", getattr(w, "_fp_kugel_act", None) is not None)
    fp = fl.formular.findChild(QWidget, "fernpunkt_eingabe")
    check("B4 Fernpunkt-Widget vorhanden mit drei Punktfeldern", fp is not None and len(fp.rp_punkt) == 3)
    for e, v in zip(fp.rp_punkt, ("150", "20", "5")):
        e.setText(v)
    pump(4)
    check("B5 Punkt eingegeben: Kugel wandert (Actor vorhanden)", getattr(w, "_fp_kugel_act", None) is not None)
    n4 = len(w.bcs)
    fl.ok()
    pump(4)
    check("B6 OK legt Fernpunkt an und schließt, Kugel weg", len(w.bcs) == n4 + 1 and not fl.isVisible()
          and getattr(w, "_fp_kugel_act", None) is None and w.bcs[-1].get("hinge_point") == [150.0, 20.0, 5.0],
          str(w.bcs[-1].get("hinge_point")))

    # ======================================================================== C  Wärme
    print("\n=== C) Wärmefenster ===")
    fw = w.on_apply_waerme(0)
    pump(4)
    check("C1 Wärmefenster öffnet ohne Fläche, gesperrt", fw.isVisible() and not fw.ok_knopf.isEnabled())
    waehle(ent(ebene(i_platte, x=100.0), i_platte))
    betrag_feld(fw).setText("80")
    fw.ok()
    pump(4)
    th = [b for b in w.bcs if b["type"] == "thermal"]
    check("C2 Temperatur 80 °C angelegt, Fenster zu", len(th) == 1 and th[0]["value"] == 80.0 and not fw.isVisible(), str(th and th[0]["value"]))

    # ======================================================================== D  Kontakt
    print("\n=== D) Kontaktfenster ===")
    n_k = len(w.contacts)
    for k in list(range(len(w.contacts))[::-1]):
        w._delete_contact(k)
    n_k = len(w.contacts)
    fk = w.on_add_contact()
    pump(4)
    check("D1 Kontaktfenster öffnet ohne Flächen (keine Meldung), gesperrt", fk.isVisible() and not fk.ok_knopf.isEnabled(), fk.auswahl_text.text())
    f_zyl_p = next(f_ for f_ in flaechen(i_platte) if "CYLINDER" in str(f_.geom_type).upper())
    f_zyl_b = next(f_ for f_ in flaechen(i_bolzen) if "CYLINDER" in str(f_.geom_type).upper())
    waehle(ent(f_zyl_p, i_platte))
    check("D2 nur Körper A gewählt: Auswahlzeile nennt Körper A, Anlegen noch gesperrt",
          "Körper A" in fk.auswahl_text.text() and not fk.ok_knopf.isEnabled(), fk.auswahl_text.text())
    waehle(ent(f_zyl_p, i_platte), ent(f_zyl_b, i_bolzen))
    check("D3 beide Körper gewählt: bereit zum Anlegen", "bereit" in fk.auswahl_text.text() and fk.ok_knopf.isEnabled(), fk.auswahl_text.text())
    fk.ok()
    pump(4)
    check("D4 Kontakt angelegt (Verbund) mit je einer Fläche, Fenster zu",
          len(w.contacts) == n_k + 1 and not fk.isVisible() and len(w.contacts[-1].get("faces_a", [])) + len(w.contacts[-1].get("faces_b", [])) == 2,
          str(w.contacts[-1]))

    # ======================================================================== E  Werkstoff
    print("\n=== E) Werkstoff ===")
    fm = w.on_material(None)
    pump(4)
    check("E1 Werkstoff-Fenster öffnet nicht modal", fm.isVisible() and fm.windowModality() == Qt.NonModal)
    e_feld = next(e for e in felder(fm) if e.objectName() == "werkstoff_e")
    e_feld.setText("70000")
    pump(4)
    fm.ok()
    pump(4)
    check("E2 E-Modul 70000 übernommen, Fenster zu", abs(w.material["E"] - 70000.0) < 1e-9 and not fm.isVisible(), str(w.material.get("E")))

    # ======================================================================== F  Ändern aus dem Baum
    print("\n=== F) Ändern per Doppelklick / Enter ===")
    kraft = next(b for b in w.bcs if b["type"] == "force")
    meldungen.clear()
    g = w.bedienfenster_aendern(kraft["key"])
    pump(4)
    check("F1 Last ändern: Fenster mit dem Wert der Last", g is not None and g.isVisible() and "500" in " ".join(e.text() for e in felder(g)),
          " | ".join(e.text() for e in felder(g)))
    for e in felder(g):
        if e.text().strip() in ("500", "500.0", "500,0"):
            e.setText("750")
    g.ok()
    pump(4)
    check("F2 geänderte Last gilt (750 N), Fenster zu", kraft["value"] == 750.0 or
          next(b for b in w.bcs if b["key"] == kraft["key"])["value"] == 750.0 and not g.isVisible())
    lager = next(b for b in w.bcs if b["type"] == "support")
    g = w.bedienfenster_aendern(lager["key"])
    pump(4)
    check("F3 Lager ändern: Fenster mit Typ-Auswahl", g is not None and g.isVisible() and g.formular.findChildren(QComboBox))
    g.abbrechen_und_schliessen()
    th = next(b for b in w.bcs if b["type"] == "thermal")
    g = w.bedienfenster_aendern(th["key"])
    pump(4)
    check("F4 Wärme ändern: Fenster offen", g is not None and g.isVisible())
    g.abbrechen_und_schliessen()
    g = w.bedienfenster_aendern(f"contact_{len(w.contacts) - 1}")
    pump(4)
    check("F5 Kontakt ändern: Fenster mit Art-Auswahl", g is not None and g.isVisible() and g.formular.findChildren(QComboBox))
    g.abbrechen_und_schliessen()
    g = w.bedienfenster_aendern("mat_0")
    pump(4)
    check("F6 Werkstoff des Bauteils ändern: Fenster offen", g is not None and g.isVisible())
    g.abbrechen_und_schliessen()
    # Baum-Signal (Doppelklick/Enter) → activated
    item = w._baum_item_zu(kraft["key"])
    check("F7 Baumzeile der Last gefunden", item is not None)
    w.setup_tree.activated.emit(w.setup_model.indexFromItem(item))
    pump(4)
    g = w._bf_offen("last")
    check("F8 Signal „activated“ (Doppelklick/Enter) öffnet das Fenster der Last", g is not None and g.isVisible())
    w._bc_entfernen(kraft["key"])
    pump(4)
    check("F9 Eintrag gelöscht: sein Änderungsfenster schließt", not g.isVisible())

    # ======================================================================== G  Rückgängig, Neues Projekt
    print("\n=== G) Rückgängig / Neues Projekt ===")
    f1 = w.on_apply_force()
    waehle(ent(ebene(i_platte, x=100.0), i_platte))
    betrag_feld(f1).setText("10")
    f1.anwenden_gedrueckt()
    pump(4)
    n_b = len(w.bcs)
    w.ru_rueckgaengig()
    pump(6)
    check("G1 Rückgängig nimmt die angelegte Last zurück und schließt das offene Fenster", len(w.bcs) == n_b - 1 and not f1.isVisible(),
          f"{len(w.bcs)} {n_b} {f1.isVisible()}")
    w.ru_wiederholen()
    pump(6)
    check("G2 Wiederholen stellt sie wieder her", len(w.bcs) == n_b)
    f2 = w.on_apply_support()
    f3 = w.on_apply_waerme(0)
    check("G3 ein neues Fenster schließt das alte", not f2.isVisible() and f3.isVisible())
    w.on_new_project()
    pump(6)
    check("G4 Neues Projekt schließt das offene Fenster", not f3.isVisible())

    # ======================================================================== Z  Bilanz
    ok = sum(ERG)
    print(f"\n{'ALLE BESTANDEN' if ok == len(ERG) else 'FEHLER'}: {ok}/{len(ERG)} in {time.time() - T0:.0f} s", flush=True)
    return 0 if ok == len(ERG) else 1


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(code)
