# testart: gpu
"""Rückgängig / Wiederholen für den Modellzustand (U1, F7 Teil 1) über die echte GUI (offscreen, Dialoge gemockt).
Je Bedienweg: Änderung wird gebucht und beschriftet → Rückgängig = Projektdaten wie vorher und Anzeige passt → Wiederholen =
Projektdaten wie nach der Änderung. Dazu Stapelgrenze 50, Speichern nach Rückgängig = Datei wie vor der Änderung, Ergebnis
bleibt (veraltet), Eingabefelder, Laden, Messung des Schnappschusses am größten Testprojekt.
Aufruf: venv/Scripts/python.exe tests/test_rueckgaengig.py"""
import os, sys, json, shutil, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PySide6.QtWidgets import (QApplication, QFileDialog, QMessageBox, QPushButton, QLineEdit, QComboBox, QDialog,
                               QCheckBox, QToolButton)
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
def main():
    app = QApplication(sys.argv)
    import src.main as M
    import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
    from src.geometry.importer import face_to_polydata

    work = tempfile.mkdtemp(prefix="fem_rueckgaengig_")
    from build123d import Box, Cylinder, Pos, Compound, export_step
    plate = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
    pin = Pos(30, 0, 0) * Cylinder(5.9, 30)
    step_path = os.path.join(work, "baugruppe.step")
    export_step(Compound([plate, pin]), step_path)

    meldungen = []
    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda parent, title, text, *a, _n=name, **k: meldungen.append((_n, title, text))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

    ok = True


    def check(name, cond, info=""):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


    w = M.MainWindow()
    w.on_import_cad(step_path)
    check("Import: 2 Bauteile, Verlauf leer, Knöpfe gesperrt",
          len(w.cad_parts) == 2 and w.ru_verlauf() == ([], []) and not w.undo_btn.isEnabled() and not w.redo_btn.isEnabled(),
          f"{len(w.cad_parts)} {w.ru_verlauf()}")


    def proj():
        """Projektdaten als Text (Reihenfolge der Schlüssel zählt: Datei muss gleich werden)."""
        return json.dumps(w._collect_project_data("m.step"), ensure_ascii=False)


    def ent(f, i):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


    def alle(cls):
        """Alle Widgets einer Klasse im Eigenschaftsfeld (ohne bereits zur Löschung vorgemerkte)."""
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        return [x for x in w.prop_layout.parentWidget().findChildren(cls)]


    def konsistent():
        """Anzeige passt zu den Daten: Baum, Actors, Haken, Kontakte, Schwerkraft, Farben, Namen, Lastfall-Spalten."""
        fehler = []
        keys = [b["key"] for b in w.bcs if b.get("key") and b.get("type") != "temperature"]
        zeilen = [str(w.setup_model.item(r, 0).data()) for r in range(w.setup_model.rowCount())]
        baum_bc = [z for z in zeilen if z.startswith("bc_")]
        if sorted(baum_bc) != sorted(keys):
            fehler.append(f"Baum {baum_bc} != Daten {keys}")
        for b in w.bcs:
            k = b.get("key")
            if b.get("type") == "temperature":
                continue
            if k not in w.actors:
                fehler.append(f"Actor fehlt {k}")
                continue
            akt = bool(b.get("active", True))
            if any(bool(a.GetVisibility()) != akt for a in w.actors[k]):
                fehler.append(f"Sichtbarkeit {k}")
            r = zeilen.index(k) if k in zeilen else None
            if r is not None and (w.setup_model.item(r, 0).checkState() == Qt.Checked) != akt:
                fehler.append(f"Haken {k}")
        extra_actors = [k for k in w.actors if str(k).startswith("bc_") and k not in keys]
        if extra_actors:
            fehler.append(f"Actors ohne Randbedingung {extra_actors}")
        if sum(1 for z in zeilen if z.startswith("contact_")) != len(w.contacts):
            fehler.append("Kontakte im Baum")
        if (("gravity" in zeilen) != w.gravity_checkbox.isChecked()):
            fehler.append("Schwerkraft im Baum")
        for i, p in enumerate(w.cad_parts):
            it = w._part_item(i)
            if it is None or not it.text().startswith(p["name"]):
                fehler.append(f"Bauteilname {i}")
            a = w.actors.get("cad", [])
            if 2 * i < len(a) and tuple(a[2 * i].prop.color.int_rgb) != tuple(int(("#b4b4b4" if getattr(w, "_cad_ist_grau", False) else w._part_color(i))[k:k + 2], 16) for k in (1, 3, 5)):   # UA8: grau bei Kontakt-Hervorhebung
                fehler.append(f"Bauteilfarbe {i}")
        if w.setup_model.columnCount() != 1 + w._n_load_case_columns():
            fehler.append("Lastfall-Spalten")
        return fehler


    def schritt(name, aktion, wort, stale=False):
        """Eine Änderung durchführen und prüfen: gebucht + beschriftet, Rückgängig, Wiederholen. Endet im Zustand NACH der
        Änderung. Rückgabe: (Projekttext vor, nach)."""
        vor = proj()
        n0 = len(w._ru_undo)
        aktion()
        app.processEvents()
        nach = proj()
        verlauf = w.ru_verlauf()[0]
        check(f"{name}: gebucht und beschriftet", len(verlauf) == n0 + 1 and nach != vor and wort in verlauf[-1],
              f"{verlauf[-1:]} (erwartet „{wort}“)")
        check(f"{name}: Knopf Rückgängig frei", w.undo_btn.isEnabled() and not w.redo_btn.isEnabled())
        check(f"{name}: Anzeige passt vor Rückgängig", not konsistent(), str(konsistent()))
        w.ru_rueckgaengig()
        app.processEvents()
        check(f"{name}: Rückgängig = Projektdaten wie vorher", proj() == vor,
              "" if proj() == vor else f"\n   vorher {vor[:600]}\n   jetzt  {proj()[:600]}")
        check(f"{name}: Anzeige passt nach Rückgängig", not konsistent(), str(konsistent()))
        check(f"{name}: Wiederholen frei, Beschriftung", w.redo_btn.isEnabled() and wort in w.ru_verlauf()[1][-1],
              str(w.ru_verlauf()[1][-1:]))
        w.ru_wiederholen()
        app.processEvents()
        check(f"{name}: Wiederholen = Projektdaten wie nach der Änderung", proj() == nach,
              "" if proj() == nach else f"\n   nachher {nach[:600]}\n   jetzt   {proj()[:600]}")
        check(f"{name}: Anzeige passt nach Wiederholen", not konsistent(), str(konsistent()))
        check(f"{name}: Wiederholen-Stapel wieder leer", w.ru_verlauf()[1] == [])
        return vor, nach


    faces = w.cad_parts[0]["shape"].faces()
    fx_min = min(faces, key=lambda f: f.center().X)
    fx_max = max(faces, key=lambda f: f.center().X)
    hole = [f for f in faces if "CYLINDER" in str(f.geom_type).upper()][0]
    pin_face = [f for f in w.cad_parts[1]["shape"].faces() if "CYLINDER" in str(f.geom_type).upper()][0]

    # --- Lager / Lasten anlegen (Auswahl wie beim Klick auf „Anwenden“)
    def lager_ueber_auswahl():
        w.selected_faces = [ent(fx_min, 0)]
        w.update_selection_visuals()
        w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)")
    schritt("Lager anlegen (Auswahl)", lager_ueber_auswahl, "Randbedingung hinzugefügt")
    schritt("Kraft anlegen",
            lambda: w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0],
                                             "Vektor [0.0, 0.0, -500.0] N", override_faces=[ent(fx_max, 0)]),
            "Randbedingung hinzugefügt")
    schritt("Druck anlegen",
            lambda: w._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa", override_faces=[ent(hole, 0)]),
            "Randbedingung hinzugefügt")
    schritt("Schraubenvorspannung anlegen",
            lambda: w._apply_bc_to_selection("force", "Schraubenvorspannung (N)", 1000.0, "Schraubenvorspannung 1000.0 N",
                                             override_faces=[ent(pin_face, 1)]),
            "Randbedingung hinzugefügt")
    check("4 Randbedingungen im Modell", len(w.bcs) == 4, f"{len(w.bcs)}")

    # --- Last ändern über das Eigenschaftsfeld (Baum anklicken, Wert ändern, „Anwenden“)
    def kraft_aendern():
        key = next(b["key"] for b in w.bcs if b["subtype"].startswith("Kraft Vektor"))   # UA9: Baumtext zeigt nur den Namen
        row = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == key)
        w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
        app.processEvents()
        z = next(e for e in alle(QLineEdit) if e.text() == "-500.0")
        z.setText("-800")
        next(b for b in alle(QPushButton) if b.text() == "Anwenden").click()
    schritt("Kraft ändern (Eigenschaftsfeld)", kraft_aendern, "Randbedingung geändert")
    check("Kraftwert nach Ändern -800", any(b.get("value") == [0.0, 0.0, -800.0] for b in w.bcs), str([b.get("value") for b in w.bcs]))

    # --- Aktivieren / Deaktivieren (Haken im Baum)
    def haken(an):
        key = next(b["key"] for b in w.bcs if b["subtype"].startswith("Druck"))
        r = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()) == key)
        w.setup_model.item(r, 0).setCheckState(Qt.Checked if an else Qt.Unchecked)
    schritt("Randbedingung deaktivieren", lambda: haken(False), "deaktiviert")
    schritt("Randbedingung aktivieren", lambda: haken(True), "aktiviert")


    # --- Löschen (Baum anklicken, Entf-Weg: on_delete_bc)
    def loeschen():
        row = next(r for r in range(w.setup_model.rowCount()) if "Schraubenvorspannung" in w.setup_model.item(r).text())
        w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
        w.on_delete_bc()
    schritt("Randbedingung löschen", loeschen, "gelöscht")
    check("3 Randbedingungen nach Löschen", len(w.bcs) == 3, f"{len(w.bcs)}")

    # --- Schwerkraft
    schritt("Schwerkraft einschalten", w.on_add_gravity, "Schwerkraft")
    schritt("Schwerkraft ändern", lambda: w.grav_z.setText("-20"), "Schwerkraft geändert")
    schritt("Schwerkraft entfernen", lambda: w.gravity_checkbox.setChecked(False), "Schwerkraft")
    w.on_add_gravity()                                # für die Lastfalltabelle wieder an

    # --- Werkstoff (Dialog wie in test_k1 gemockt)
    dialog_exec_orig = QDialog.exec


    def werkstoff_dialog(letzter):
        def fake_exec(self):
            if self.windowTitle() != "Material definieren":
                return dialog_exec_orig(self)
            combos = self.findChildren(QComboBox)
            cat = next(c for c in combos if c.findText("Manuell") >= 0)
            cat.setCurrentText("Metalle")
            mat = next(c for c in combos if c.findText("Grauguss") >= 0)
            mat.setCurrentIndex(mat.count() - 1 if letzter else 0)
            return QDialog.Accepted
        return fake_exec


    QDialog.exec = werkstoff_dialog(True)
    try:
        schritt("Werkstoff (alle Bauteile)", lambda: w.on_material(None), "Werkstoff geändert (alle")
        QDialog.exec = werkstoff_dialog(False)
        schritt("Werkstoff (Bauteil 2)", lambda: w.on_material(1), "Werkstoff geändert:")
    finally:
        QDialog.exec = dialog_exec_orig
    check("Bauteil 2 hat eigenen Werkstoff", 1 in w.part_materials, str(w.part_materials))

    # --- Kontakt (Eigenschaftsfeld und Löschen)
    def kontakt_aendern():
        row = next(r for r in range(w.setup_model.rowCount()) if str(w.setup_model.item(r, 0).data()).startswith("contact_"))
        w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
        app.processEvents()
        art = next(c for c in alle(QComboBox) if c.count() >= 3 and c.currentIndex() == 0)
        art.setCurrentIndex(2)
        next(b for b in alle(QPushButton) if b.text() == "Anwenden").click()
    check("Kontakt vorhanden", len(w.contacts) == 1, f"{len(w.contacts)}")
    schritt("Kontakt ändern (Eigenschaftsfeld)", kontakt_aendern, "Kontakt geändert")
    schritt("Kontakt löschen", lambda: w._delete_contact(0), "Kontakt gelöscht")
    # TR3: Seit KB1 (v5.3.35) legt „Kontakt anlegen“ ohne Auswahl einen gelöschten Kontakt NICHT wieder an (gelöscht = vergessen).
    n_v = len(w._ru_undo)
    w.on_add_contact()
    app.processEvents()
    check("Kontakt erkennen: gelöschter Kontakt bleibt gelöscht (KB1)", len(w.contacts) == 0 and len(w._ru_undo) == n_v,
          f"{len(w.contacts)} Kontakte, {len(w._ru_undo) - n_v} neue Buchungen")

    def kontakt_von_hand():
        from src.geometry.importer import face_to_polydata
        d0, d1 = w._flaechen_von_hash(0), w._flaechen_von_hash(1)
        h0, h1 = next(iter(d0)), next(iter(d1))
        w.selected_faces = [{"face": d0[h0], "hash": h0, "mesh": face_to_polydata(d0[h0]), "part_idx": 0},
                            {"face": d1[h1], "hash": h1, "mesh": face_to_polydata(d1[h1]), "part_idx": 1}]
        w.on_add_contact()
    schritt("Kontakt anlegen (Flächen von Hand gewählt)", kontakt_von_hand, "Kontakt hinzugefügt")

    # --- Lastfalltabelle
    schritt("Lastfall-Spalte hinzufügen", w.add_load_case_column, "Lastfall-Spalte hinzugefügt")


    def zelle():
        row_f = next(r for r, b in w._load_case_rows() if b != "gravity" and b.get("key") == next(
            x["key"] for x in w.bcs if "Vektor" in x["subtype"]))
        it = w.setup_model.item(row_f, 2)
        it.setText("0; 0; -1,5")
        w._on_load_case_cell_changed(it)
    schritt("Lastfalltabelle: Zelle ändern", zelle, "Lastfall-Tabelle geändert")
    schritt("Lastfall benennen", lambda: w.set_load_case_name(2, "Quer"), "Lastfall benannt")
    schritt("Lastfall-Spalte entfernen", w.remove_load_case_column, "Lastfall-Spalte entfernt")

    # --- Bauteil: Farbe, Name
    schritt("Bauteilfarbe ändern", lambda: w._choose_part_color(1, farbe="#112233"), "Farbe geändert")
    schritt("Bauteilfarbe automatisch", lambda: w._choose_part_color(1, auto=True), "Farbe geändert")
    schritt("Bauteil umbenennen", lambda: w.rename_part(1, "Bolzen M12"), "Bauteil umbenannt")


    def name_feld():
        w.setup_tree.setCurrentIndex(w.setup_model.indexFromItem(w._part_item(0)))
        app.processEvents()
        e = next(e for e in alle(QLineEdit) if e.text() == w.cad_parts[0]["name"])
        e.setText("Grundplatte")
        e.editingFinished.emit()
        app.processEvents()
    schritt("Bauteil umbenennen (Namensfeld)", name_feld, "Bauteil umbenannt")

    # --- Bezug der Verdrehung (Auswertung): steht nicht im Projekt, gehört aber zum Rückgängig-Zustand
    n0 = len(w._ru_undo)
    check("Drehachse: vorher kein eigener Bezug", w._ru_drehachse() is None)
    w.set_rotation_reference([0.0, 0.0, 0.0], [0.0, 1.0, 0.0], "frei")
    check("Drehachse: gebucht und beschriftet", len(w._ru_undo) == n0 + 1 and "Drehachse" in w.ru_verlauf()[0][-1],
          str(w.ru_verlauf()[0][-1:]))
    w.ru_rueckgaengig()
    check("Drehachse: Rückgängig stellt den Standard (kein eigener Bezug) wieder her", w._ru_drehachse() is None,
          str(w._ru_drehachse()))
    w.ru_wiederholen()
    check("Drehachse: Wiederholen setzt den Bezug", w._ru_drehachse() is not None and w._ru_drehachse()["label"] == "frei"
          and w._ru_drehachse()["axis"] == [0.0, 1.0, 0.0], str(w._ru_drehachse()))

    # --- Ergebnis bleibt erhalten, wird veraltet
    w.computed_results = {"stellvertreter": 1}               # ein Ergebnis ist vorhanden (ohne GPU-Rechnung)
    w.grav_x.setText("1.5")
    w._set_results_stale(False)
    w.ru_rueckgaengig()
    app.processEvents()
    check("Ergebnis: nach Rückgängig veraltet (Band), nicht gelöscht",
          w._results_stale and not w.stale_band.isHidden() and w.computed_results == {"stellvertreter": 1})
    w._set_results_stale(False)
    w.ru_wiederholen()
    check("Ergebnis: nach Wiederholen veraltet", w._results_stale and w.computed_results == {"stellvertreter": 1})
    w.computed_results = None
    w._set_results_stale(False)
    w.ru_rueckgaengig()
    w.grav_x.setText("0")

    # --- Neue Änderung nach Rückgängig leert Wiederholen
    w.grav_x.setText("0.5")
    w.ru_rueckgaengig()
    check("Wiederholen-Stapel gefüllt nach Rückgängig", len(w.ru_verlauf()[1]) == 1)
    w.grav_x.setText("1")
    check("Neue Änderung leert den Wiederholen-Stapel", w.ru_verlauf()[1] == [] and not w.redo_btn.isEnabled())
    w.grav_x.setText("0")

    # --- Menü am Knopf mit Beschriftungen, mehrere Schritte auf einmal
    n_vor = len(w._ru_undo)
    w._ru_menue_fuellen(w.undo_menu, w._ru_undo, w.ru_rueckgaengig)
    acts = w.undo_menu.actions()
    check("Menü: jüngster Schritt zuerst, mit Beschriftung", acts and acts[0].text().startswith("1.  ") and
          acts[0].text().endswith(w._ru_undo[-1][0]), acts[0].text() if acts else "-")
    vor3 = proj()
    w.grav_x.setText("2"); w.grav_x.setText("3"); w.grav_x.setText("4")
    w._ru_menue_fuellen(w.undo_menu, w._ru_undo, w.ru_rueckgaengig)
    w.undo_menu.actions()[2].trigger()                      # dritter Eintrag = drei Schritte
    check("Menü: dritter Eintrag macht drei Schritte rückgängig", proj() == vor3 and len(w.ru_verlauf()[1]) == 3,
          f"{len(w.ru_verlauf()[1])} Schritte im Wiederholen-Stapel")
    w.ru_wiederholen(3)
    check("Wiederholen mehrerer Schritte (3)", w.grav_x.text() == "4", w.grav_x.text())
    w.ru_rueckgaengig(3)

    # --- Ohne gespeicherte Flächenverweise: Wiederherstellen über die Hashes (wie beim Laden)
    z_mit = w._ru_zustand()
    w._apply_bc_to_selection("force", "Druck (MPa)", 3.0, "3.0 MPa", override_faces=[ent(hole, 0)])
    z_mit.flaechen = {}                                      # Verweise weg → Suche über den Flächen-Hash
    w._ru_anwenden(z_mit)
    check("Ohne Flächenverweise: Zustand aus Hashes hergestellt, Anzeige passt",
          json.dumps(w._ru_zustand().daten) == json.dumps(z_mit.daten) and not konsistent(), str(konsistent()))
    w._ru_basis()

    # --- Stapelgrenze 50
    w._ru_basis()
    w.grav_x.setText("0")
    for i in range(1, 61):
        w.grav_x.setText(str(i))
    check("Stapelgrenze: höchstens 50 Schritte", len(w._ru_undo) == 50, f"{len(w._ru_undo)}")
    w.ru_rueckgaengig(50)
    check("Stapelgrenze: 50 Schritte zurück = Zustand nach Schritt 10", w.grav_x.text() == "10", w.grav_x.text())
    check("Stapelgrenze: nichts mehr zurück", w.ru_rueckgaengig() == 0 and not w.undo_btn.isEnabled())
    w.ru_wiederholen(50)
    check("Stapelgrenze: Wiederholen bis zum Ende", w.grav_x.text() == "60", w.grav_x.text())
    w.grav_x.setText("0")

    # --- Speichern nach Rückgängig = Datei wie vor der Änderung
    w._ru_basis()
    datei = os.path.join(work, "test", "test.json")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (datei, ""))
    w.save_project_files()
    with open(datei, "rb") as f:
        bytes_vor = f.read()
    check("Speichern: Titel ohne Sternchen", not w.isWindowModified())
    w._apply_bc_to_selection("force", "Druck (MPa)", 7.0, "7.0 MPa", override_faces=[ent(hole, 0)])
    check("Änderung nach Speichern: Titel mit Sternchen", w.isWindowModified())
    w.ru_rueckgaengig()
    check("Rückgängig bis zum gespeicherten Stand: Titel ohne Sternchen", not w.isWindowModified())
    w.save_project_files()
    with open(datei, "rb") as f:
        bytes_nach = f.read()
    check("Speichern nach Rückgängig = Datei wie vor der Änderung (Byte für Byte)", bytes_vor == bytes_nach,
          f"{len(bytes_vor)} / {len(bytes_nach)} Byte")
    w.ru_wiederholen()
    check("Wiederholen nach dem Speichern: Titel mit Sternchen", w.isWindowModified())
    w.ru_rueckgaengig()

    # --- Laden: Verlauf leer, danach Rückgängig mit den geladenen Flächen
    w.load_project_file(datei)
    check("Laden: Verlauf leer, Knöpfe gesperrt", w.ru_verlauf() == ([], []) and not w.undo_btn.isEnabled(),
          str(w.ru_verlauf()))
    n_bcs = len(w.bcs)
    vor_laden = proj()
    w._apply_bc_to_selection("force", "Druck (MPa)", 9.0, "9.0 MPa",
                             override_faces=[ent([f for f in w.cad_parts[0]["shape"].faces()
                                                  if "CYLINDER" in str(f.geom_type).upper()][0], 0)])
    w.ru_rueckgaengig()
    check("Laden: danach Rückgängig stellt den geladenen Zustand her", proj() == vor_laden and len(w.bcs) == n_bcs
          and not konsistent(), str(konsistent()))

    # --- Neu: Verlauf leer
    w.on_new_project()
    check("Neues Projekt: Verlauf leer", w.ru_verlauf() == ([], []) and not w.undo_btn.isEnabled())
    w.on_import_cad(step_path)

    # --- Berechnung läuft: Rückgängig gesperrt (mit Hinweis)
    w.grav_x.setText("5")
    w.main_dock.setEnabled(False)
    n_ = w.ru_rueckgaengig()
    w.main_dock.setEnabled(True)
    check("Während der Berechnung: Rückgängig tut nichts", n_ == 0 and w.grav_x.text() == "5" and len(w._ru_undo) == 1)
    w.ru_rueckgaengig()

    # --- Geometrie ändert sich: Verlauf wird geleert (Geometrieschritte kommen in U2)
    w.grav_x.setText("6")
    check("Vor Geometrieänderung: Schritt vorhanden", len(w._ru_undo) == 1)
    w.cad_parts[0] = dict(w.cad_parts[0], mesh=w.cad_parts[0]["mesh"].copy())     # anderes Bauteil-Objekt = andere Geometrie
    w.grav_x.setText("7")
    check("Geometrie getauscht: Verlauf geleert statt falsch zurückgesetzt", w.ru_verlauf() == ([], []),
          str(w.ru_verlauf()))

    # =====================================================================================================================
    # U2 (F7 Teil 2): Geometrieschritte im Stapel – Gitterausrichtung, Modell austauschen, Geometrie anpassen, Topologie-Form
    # =====================================================================================================================
    import numpy as np
    import pyvista as pv
    from src.geometry import grid_frame as GF
    from src.geometry_edit_dialog import GeometryEditDialog

    w.on_new_project()
    w.on_import_cad(step_path)
    faces = w.cad_parts[0]["shape"].faces()
    fx_min = min(faces, key=lambda f: f.center().X)
    fx_max = max(faces, key=lambda f: f.center().X)
    hole = [f for f in faces if "CYLINDER" in str(f.geom_type).upper()][0]
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(fx_min, 0)])
    w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -500.0], "Vektor [0.0, 0.0, -500.0] N",
                             override_faces=[ent(fx_max, 0)])
    w._apply_bc_to_selection("force", "Druck (MPa)", 2.0, "2.0 MPa", override_faces=[ent(hole, 0)])
    w.res_spinbox.setValue(30)
    w.on_voxelize()
    w._ru_basis()
    check("Geometrie-Aufbau: 3 Randbedingungen, Voxelnetz da, Verlauf leer",
          len(w.bcs) == 3 and bool(w.actors.get("voxel")) and w.pitch and w.ru_verlauf() == ([], []))


    def geo_stand():
        """Alles, was nach einem Geometrieschritt wie vorher sein muss (Verweise und Zahlen)."""
        return {"formen": [(p["shape"], p["mesh"]) for p in w.cad_parts],
                "namen": [p["name"] for p in w.cad_parts],
                "grenzen": [tuple(np.round(p["mesh"].bounds, 6)) for p in w.cad_parts],
                "flaechen": {b["key"]: [id(e["face"]) for e in b["face_entries"]] for b in w.bcs if b.get("face_entries")},
                "hashes": {b["key"]: [e["hash"] for e in b["face_entries"]] for b in w.bcs if b.get("face_entries")},
                "R": np.array(w._grid_R()).round(9).tolist(), "modus": w.grid_frame.get("mode"), "datei": w.cad_path,
                "voxel": bool(w.actors.get("voxel")) and w.pitch is not None,
                "cad_sichtbar": bool(w.actors.get("cad")) and all(a.GetVisibility() for a in w.actors["cad"]),
                "baum_teile": sorted(str(w.setup_model.item(r, 0).data()) for r in range(w.setup_model.rowCount())
                                     if str(w.setup_model.item(r, 0).data() or "").startswith("part_")),
                "backup": getattr(w, "_topology_backup", None) is not None}


    def gleich(a, b):
        """Unterschiede zweier Geometrie-Stände als Text (leer = gleich)."""
        fehler = []
        for k in a:
            if k == "formen":
                if len(a[k]) != len(b[k]) or not all(x[0] is y[0] and x[1] is y[1] for x, y in zip(a[k], b[k])):
                    fehler.append("Formen/Netze nicht dieselben Objekte")
            elif a[k] != b[k]:
                fehler.append(f"{k}: {str(a[k])[:90]} != {str(b[k])[:90]}")
        return "; ".join(fehler)


    def geo_schritt(name, aktion, wort, ergebnis_weg=False):
        """Geometrieweg ausführen: EIN Schritt mit Beschriftung; Rückgängig = Projektdaten, Flächen (dieselben Objekte), Hashes,
        Rahmen, Voxelnetz wie vorher; Wiederholen = wie nach dem Schritt. Endet im Zustand nach dem Schritt."""
        vor, g_vor = proj(), geo_stand()
        n0 = len(w._ru_undo)
        aktion()
        app.processEvents()
        nach, g_nach = proj(), geo_stand()
        verlauf = w.ru_verlauf()[0]
        check(f"{name}: genau ein Schritt, beschriftet", len(verlauf) == n0 + 1 and wort in verlauf[-1],
              f"{n0} -> {len(verlauf)} {verlauf[-1:]} (erwartet „{wort}“)")
        check(f"{name}: Anzeige passt", not konsistent(), str(konsistent()))
        check(f"{name}: Knöpfe Rückgängig frei, Wiederholen gesperrt", w.undo_btn.isEnabled() and not w.redo_btn.isEnabled())
        w.ru_rueckgaengig()
        app.processEvents()
        check(f"{name}: Rückgängig = Projektdaten (Flächen-Hashes) wie vorher", proj() == vor,
              "" if proj() == vor else f"\n   vorher {vor[:500]}\n   jetzt  {proj()[:500]}")
        d = gleich(g_vor, geo_stand())
        check(f"{name}: Rückgängig = Formen, Flächen, Hashes, Rahmen, Voxelnetz wie vorher", not d, d)
        check(f"{name}: Anzeige passt nach Rückgängig", not konsistent(), str(konsistent()))
        check(f"{name}: Hinweis in der Statuszeile", "Geometrie wiederhergestellt" in w.statusBar().currentMessage(),
              w.statusBar().currentMessage()[:140])
        check(f"{name}: Wiederholen frei", w.redo_btn.isEnabled() and wort in w.ru_verlauf()[1][-1])
        w.ru_wiederholen()
        app.processEvents()
        check(f"{name}: Wiederholen = Projektdaten wie nach dem Schritt", proj() == nach,
              "" if proj() == nach else f"\n   nachher {nach[:500]}\n   jetzt   {proj()[:500]}")
        d = gleich(g_nach, geo_stand())
        check(f"{name}: Wiederholen = Formen, Flächen, Hashes, Rahmen, Voxelnetz wie nach dem Schritt", not d, d)
        check(f"{name}: Anzeige passt nach Wiederholen", not konsistent(), str(konsistent()))
        return vor, nach


    geo_start, proj_start = geo_stand(), proj()

    def rahmen_wechseln():
        """Gitterausrichtung zwischen „wie CAD“ und 20° wechseln (immer eine echte Änderung, neue Formen)."""
        if GF.ist_einheit(w._grid_R()):
            w._set_grid_frame("auto", R20, ask=False)
        else:
            w._set_grid_frame("aus", np.eye(3), ask=False)
    a = np.radians(20.0)
    R20 = np.array([[np.cos(a), -np.sin(a), 0.0], [np.sin(a), np.cos(a), 0.0], [0.0, 0.0, 1.0]])
    geo_schritt("Gitterausrichtung", lambda: w._set_grid_frame("auto", R20, ask=False), "Gitterausrichtung")
    check("Gitterausrichtung: Rahmen gedreht", not GF.ist_einheit(w._grid_R()))

    verschoben = os.path.join(work, "verschoben.step")
    export_step(Compound([Pos(10, 0, 0) * plate, Pos(10, 0, 0) * pin]), verschoben)
    geo_schritt("Modell austauschen", lambda: w.on_swap_model(verschoben), "Modell ausgetauscht")
    check("Modell austauschen: Datei im Modell", w.cad_path == verschoben, str(w.cad_path))


    def geometrie_anpassen():
        dlg = GeometryEditDialog(w.cad_parts, w.bcs, parent=w, R=w._grid_R())
        dlg.tool_combo.setCurrentIndex(0)                      # Fläche aufdicken
        eben = [f for f in dlg.state["faces"] if f.part_idx == 0 and f.ftype == "PLANE" and f.normal is not None]
        stirn = [max(eben, key=lambda f: f.normal[0]).index - dlg.state["offsets"][0]]     # Stirnfläche (Rahmen ist gedreht)
        dlg.sel_part, dlg.sel_ids = 0, stirn
        dlg.thick_val.setValue(5.0)
        n_ = len(dlg.states)
        dlg._run()
        t0 = time.time()
        while dlg._pending is not None and time.time() - t0 < 150:
            app.processEvents()
            time.sleep(0.05)
        app.processEvents()
        assert len(dlg.states) == n_ + 1, "Operation im Geometriefenster fehlgeschlagen"
        dlg._accept()
        assert dlg.result is not None
        w._apply_geometry_edit(dlg.result)


    geo_schritt("Geometrie anpassen", geometrie_anpassen, "Geometrie angepasst")
    check("Geometrie anpassen: Randbedingungen behalten", len(w.bcs) == 3, f"{len(w.bcs)}")
    w.on_voxelize()                                         # „Geometrie anpassen“ lässt das Netz weg; für die Topologie-Form nötig
    w._ru_basis()
    w.topology_result = {"surface": pv.Cube(center=(25.0, 0.0, 0.0), x_length=70.0, y_length=40.0, z_length=8.0).triangulate()}
    geo_schritt("Topologie-Form übernehmen", lambda: w.adopt_topology_shape(solve=False), "Topologie-Form übernommen")
    check("Topologie-Form übernommen: Merker für das Original gesetzt", w._topology_backup is not None)
    geo_schritt("Original wiederherstellen", lambda: w.restore_original_model(solve=False), "Original-Modell")
    check("Original wiederhergestellt: Merker weg", w._topology_backup is None)

    # --- alle Geometrieschritte zusammen zurück und wieder vor
    w._ru_basis()
    g_eins, p_eins = geo_stand(), proj()
    rahmen_wechseln()
    rahmen_wechseln()
    g_zwei, p_zwei = geo_stand(), proj()
    check("Zwei Geometrieschritte im Stapel", len(w._ru_undo) == 2, f"{w.ru_verlauf()[0]}")
    n_ = w.ru_rueckgaengig(2)
    d = gleich(g_eins, geo_stand())
    check("Beide Schritte zurück: Zustand am Anfang (Projektdaten, Formen, Flächen)", n_ == 2 and proj() == p_eins and not d, f"{n_} {d}")
    w.ru_wiederholen(2)
    d = gleich(g_zwei, geo_stand())
    check("Beide Schritte wieder vor: Zustand wie nach dem zweiten", proj() == p_zwei and not d, d)
    w.ru_rueckgaengig(2)

    # --- Modelländerung zwischen den Geometrieschritten (Lager, Werkstoff) bleibt im richtigen Schritt
    w._ru_basis()
    w.grav_x.setText("1")
    r0 = np.array(w._grid_R())
    rahmen_wechseln()
    w.grav_x.setText("2")
    check("Gemischte Schritte: Modell, Geometrie, Modell",
          [("Gitter" in t) for t, _ in w._ru_undo] == [False, True, False], str(w.ru_verlauf()[0]))
    p3 = proj()
    w.ru_rueckgaengig()
    check("Gemischt: erst Modelländerung zurück (Geometrie bleibt)", w.grav_x.text() == "1" and not np.allclose(w._grid_R(), r0))
    w.ru_rueckgaengig()
    check("Gemischt: dann die Geometrie", w.grav_x.text() == "1" and np.allclose(w._grid_R(), r0))
    w.ru_rueckgaengig()
    check("Gemischt: dann die Modelländerung", w.grav_x.text() == "0" and not w.undo_btn.isEnabled())
    w.ru_wiederholen(3)
    check("Gemischt: alles wieder vor", proj() == p3 and not konsistent(), str(konsistent()))
    w.ru_rueckgaengig(3)

    # --- Ergebnis: Prüfsumme – nach Rückgängig/Wiederholen wieder gültig, wenn der Zustand dem gerechneten entspricht
    w._ru_basis()
    w.on_solve()
    check("Rechnung: Ergebnis da, nicht veraltet", w.computed_results is not None and not w._results_stale)
    res_obj = w.computed_results
    w.grav_x.setText("3")
    check("Änderung nach der Rechnung: Ergebnis veraltet", w._results_stale and not w.stale_band.isHidden())
    w.ru_rueckgaengig()
    check("Rückgängig bis zum gerechneten Zustand: Ergebnis wieder gültig (Band weg, Ergebnis behalten)",
          not w._results_stale and w.stale_band.isHidden() and w.computed_results is res_obj,
          f"stale={w._results_stale}")
    w.ru_wiederholen()
    check("Wiederholen: Ergebnis wieder veraltet", w._results_stale and not w.stale_band.isHidden())
    w.ru_rueckgaengig()
    check("Und wieder gültig", not w._results_stale)
    w._apply_bc_to_selection("force", "Druck (MPa)", 4.0, "4.0 MPa", override_faces=[ent(hole, 0)])
    w.ru_rueckgaengig()
    check("Randbedingung hinzugefügt und zurück: Ergebnis wieder gültig", not w._results_stale and w.computed_results is res_obj)
    # Geometrieschritt: Ergebnis gehört zur anderen Geometrie → verworfen, Hinweis, nach Rückgängig kein falsches Ergebnis
    rahmen_wechseln()
    check("Gitterausrichtung nach Rechnung: Ergebnis verworfen", w.computed_results is None)
    w.ru_rueckgaengig()
    check("Rückgängig der Gitterausrichtung: kein altes Ergebnis zur falschen Geometrie", w.computed_results is None
          and not w._results_stale and "Geometrie wiederhergestellt" in w.statusBar().currentMessage(),
          w.statusBar().currentMessage()[:160])
    w.ru_wiederholen()
    w.ru_rueckgaengig()

    # --- Grenze: höchstens MAX_GEOMETRIE Geometrieschritte, ältere verfallen mit Hinweis
    from src.fenster import rueckgaengig as RG
    w._ru_basis()
    for i in range(RG.MAX_GEOMETRIE + 3):
        rahmen_wechseln()
    n_geo = len(w._ru_geometrie_schritte())
    check("Geometriegrenze: höchstens 10 Geometrieschritte im Stapel", n_geo == RG.MAX_GEOMETRIE, f"{n_geo}, {len(w._ru_undo)} Einträge")
    check("Geometriegrenze: Hinweis in der Statuszeile", "Ältere Geometrieschritte" in w._ru_hinweis, w._ru_hinweis)
    w.ru_rueckgaengig(50)
    check("Geometriegrenze: ältester gehaltener Zustand erreichbar, Anzeige passt", not konsistent() and not w.undo_btn.isEnabled(),
          str(konsistent()))
    w.ru_wiederholen(50)
    w._ru_basis()

    # --- Geometrie auf unbekanntem Weg geändert: Verlauf wird (wie in U1) geleert statt falsch angewendet
    w.on_new_project()
    w.on_import_cad(step_path)
    w.grav_x.setText("6")
    check("Unbekannter Weg: Schritt vorhanden", len(w._ru_undo) == 1)
    w.cad_parts[0] = dict(w.cad_parts[0], mesh=w.cad_parts[0]["mesh"].copy())     # anderes Bauteil-Objekt = andere Geometrie
    w.grav_x.setText("7")
    check("Unbekannter Weg: Verlauf geleert statt falsch zurückgesetzt", w.ru_verlauf() == ([], []), str(w.ru_verlauf()))

    # --- Eingabefelder: Strg+Z gehört dem Feld, nicht dem Modell
    ev = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Z, Qt.ControlModifier)
    ev.setAccepted(False)
    le = QLineEdit("abc")
    le.event(ev)
    check("Eingabefeld nimmt Strg+Z für sich (Shortcut-Override)", ev.isAccepted())
    ev2 = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Y, Qt.ControlModifier)
    ev2.setAccepted(False)
    le.event(ev2)
    check("Eingabefeld nimmt Strg+Y für sich (Shortcut-Override)", ev2.isAccepted())
    w.grav_x.setText("8")
    w.grav_x.setText("9")
    n_ru = len(w._ru_undo)
    w.show()
    app.processEvents()
    fokus = QLineEdit(w)
    fokus.setText("x")
    fokus.show()
    fokus.setFocus()
    app.processEvents()
    from PySide6.QtTest import QTest
    # Strg+Umschalt+Z: im Eingabefeld gehört es dem Feld (Wiederholen im Feld), sonst dem Modell
    w.activateWindow()
    app.processEvents()
    fokus.selectAll()
    fokus.insert("yz")
    fokus.undo()
    w.ru_rueckgaengig()                                      # etwas im Wiederholen-Stapel des Modells
    n_redo = len(w._ru_redo)
    if QApplication.focusWidget() is fokus:
        w._ru_wiederholen_taste()
        check("Strg+Umschalt+Z im Eingabefeld: Feld wiederholt, Modell nicht", len(w._ru_redo) == n_redo and fokus.text() == "yz",
              f"{len(w._ru_redo)} / {n_redo}, Feld „{fokus.text()}“")
    else:                                                    # Offscreen ohne aktives Fenster: Fokus nicht prüfbar
        print("INFO Fokus im Eingabefeld offscreen nicht herstellbar – Prüfung entfällt", flush=True)
    fokus.deleteLater()
    w.setup_tree.setFocus()
    app.processEvents()
    w._ru_wiederholen_taste()
    check("Strg+Umschalt+Z außerhalb von Eingabefeldern wiederholt das Modell", len(w._ru_redo) == n_redo - 1 and w.grav_x.text() == "9",
          f"{len(w._ru_redo)} / {n_redo}, g_x={w.grav_x.text()}")
    check("Tastenkürzel eingetragen: Strg+Z, Strg+Y, Strg+Umschalt+Z",
          w.undo_btn.shortcut().toString() == "Ctrl+Z" and w.redo_btn.shortcut().toString() == "Ctrl+Y"
          and w._redo_umschalt.key().toString() == "Ctrl+Shift+Z",
          f"{w.undo_btn.shortcut().toString()} {w.redo_btn.shortcut().toString()}")
    from src.ui import shortcuts as SC
    check("Shortcuts-Liste enthält Rückgängig und Wiederholen",
          ("undo_btn", "Rückgängig", "Ctrl+Z") in SC.SHORTCUTS and ("redo_btn", "Wiederholen", "Ctrl+Y") in SC.SHORTCUTS)
    w.hide()

    # --- Messung: Größe und Zeit eines Schnappschusses am größten Testprojekt (Komplex-Modell mit zehn Randbedingungen)
    komplex = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "beispiele", "komplex", "Testfile_Komplex.json")
    w.load_project_file(komplex)
    fl = w.cad_parts[0]["shape"].faces()
    for i in range(10):
        w._apply_bc_to_selection("force", "Druck (MPa)", 1.0 + i, f"{1.0 + i} MPa", override_faces=[ent(fl[i * 3 % len(fl)], 0)])
    zeiten = []
    for _ in range(30):
        t0 = time.perf_counter()
        z = w._ru_zustand()
        zeiten.append(time.perf_counter() - t0)
    zeiten.sort()
    med, mx = zeiten[len(zeiten) // 2], zeiten[-1]
    groesse = z.groesse()
    t0 = time.perf_counter()
    w.grav_x.setText("11")
    t_buchen = time.perf_counter() - t0
    check("Messung Komplex: Schnappschuss", med < 0.05, f"{len(w.cad_parts)} Bauteile, {len(fl)} Flächen, {len(w.bcs)} Randbedingungen: "
          f"Median {1000 * med:.2f} ms, max {1000 * mx:.2f} ms, {groesse} Byte JSON, Buchen einer Änderung {1000 * t_buchen:.2f} ms")
    t0 = time.perf_counter()
    w.ru_rueckgaengig()
    t_undo = time.perf_counter() - t0
    check("Messung Komplex: Rückgängig einer Änderung", t_undo < 2.0, f"{1000 * t_undo:.0f} ms (10 Randbedingungen neu aufgebaut)")

    QDialog.exec = dialog_exec_orig
    shutil.rmtree(work, ignore_errors=True)
    print("GESAMT:", "PASS" if ok else "FAIL", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)


if __name__ == "__main__":      # der Arbeiter des Geometriefensters (spawn) importiert diese Datei, ohne zu testen
    main()
