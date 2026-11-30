"""Topologie-Optimierung des Hauptfensters (N3, A6): Dialog, Lauf, Ergebnisfelder, Ergebnisform übernehmen.
Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
import os
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QFileDialog, QLabel, QMessageBox, QCheckBox, QDialog
)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer
import numpy as np
from src.geometry import grid_frame as GF
from src.ui.input_check import parse_number
from src import units as UN                     # F16: Einheitensystem der Oberfläche (intern immer mm, N, MPa)
from src.bc_arten import Art   # A1/M1: feste Kennung bc["art"] (Doku 11 „Kennungen“)
from src.fenster.hilfen import _anz_zahl, ue
from src.fenster.rueckgaengig import geometrieschritt


class TopologieMixin:

    # ------------------------------------------------------------------ Topologieoptimierung (Roadmap I1.7, Doku 39)
    def _topology_bcs(self):
        bcs = [b for b in self._mechanik_bcs() if b.get("type") != "gravity"]
        if self.gravity_checkbox.isChecked():
            bcs.append({"type": "gravity", "art": Art.SCHWERKRAFT, "value": [0.0, 0.0, 0.0]})
        return bcs

    def on_topology(self):
        """Knopf „Topologie“: Zielart, Zielvolumen bzw. zulässige Spannung und Lastfall je Last abfragen, optimieren,
        Kontrollrechnung, Form mit Spannungen zeigen, STL anbieten."""
        from PySide6.QtWidgets import QDialog, QFormLayout, QDialogButtonBox, QSpinBox, QDoubleSpinBox, QComboBox
        from src.physics.topopt import check_supported
        if not self.cad_parts:
            QMessageBox.warning(self, "Topologie", "Bitte importiere zuerst ein CAD-Modell!")
            return
        from src.physics.topopt import rollen_von
        msg = check_supported(self._topology_bcs(), self.contacts,
                              rollen_von(getattr(self, "topologie_baugruppe", None), len(self.cad_parts)))
        if msg:
            QMessageBox.warning(self, "Topologie", msg)
            return
        # Sperre gegen zweiten Aufruf (v4.2.21): lief on_topology schon (Dialog offen, Rechnung oder Ergebnisfenster),
        # entstand ein zweiter Dialog mit zweiten OK/Abbrechen-Knöpfen – Ursache: kein Schutz gegen erneutes Auslösen
        # (Knopf, Menü, Tastenkürzel, Doppelklick während Modalschleifen), Nachstellung Doku 33
        if getattr(self, "_topology_dialog_offen", False):
            return
        self._topology_dialog_offen = True
        try:
            self._on_topology_dialog()
        finally:
            self._topology_dialog_offen = False

    def _baugruppe_fenster(self, fenster_fertig=None):
        """TO3: Fenster „Baugruppe festlegen“ (Rollen, Wandmodus, Wandstärke je Fläche) vor dem Optimierungsfenster.
        Nicht-modal, damit Flächen im 3D-Bild gewählt werden können. Rückgabe True bei „Weiter“ (Angaben stehen dann in
        self.topologie_baugruppe), False bei Abbruch."""
        from PySide6.QtCore import QEventLoop
        from src.ui.topologie_baugruppe import BaugruppeFenster, ROLLEN_FARBE, WAND_FARBE
        from src.geometry.importer import face_to_polydata
        namen = self._part_names()
        wk = [str((self._part_material(i) or {}).get("name", "")) for i in range(len(self.cad_parts))]

        def bild_neu(rollen, wand, zeile):                   # Bauteile nach Rolle färben, Wandflächen orange
            self._clear_contact_highlight()
            self._cad_grau(True)
            for i, r in enumerate(rollen):
                if r != "fest":
                    self._contact_highlight.append(self._markierung_merken(self.plotter.add_mesh(
                        self.cad_parts[i]["mesh"], color=ROLLEN_FARBE[r], opacity=0.55, pickable=False, reset_camera=False), i))
            for k, w in enumerate(wand):
                fl = self._flaechen_von_hash(w["teil"]) if isinstance(w.get("teil"), int) and 0 <= w["teil"] < len(self.cad_parts) else {}
                for h in w.get("flaechen", []):
                    if h in fl:
                        try:
                            self._contact_highlight.append(self._markierung_merken(self.plotter.add_mesh(
                                face_to_polydata(fl[h]), color=WAND_FARBE, opacity=1.0 if k == zeile else 0.8,
                                pickable=False, reset_camera=False), w["teil"]))
                        except Exception as e:               # noqa: BLE001 – einzelne Fläche nicht darstellbar
                            print(f"Wandfläche nicht darstellbar ({e})")
            self.plotter.render()
        fw = BaugruppeFenster(self, namen, wk, getattr(self, "topologie_baugruppe", None), self.contacts,
                              float(self.pitch or 0.0), self._baugruppe_auswahl(), bild_neu)
        self._baugruppe_fenster_offen = fw
        fw.setModal(False)
        schleife = QEventLoop()
        fw.finished.connect(schleife.quit)
        fw.show()
        if fenster_fertig is not None:                       # Tests: Fenster ohne Bedienung abschließen
            QTimer.singleShot(0, lambda: fenster_fertig(fw))
        schleife.exec()
        ok_ = fw.result() == QDialog.Accepted
        if ok_:
            neu = fw.werte()
            if neu != (getattr(self, "topologie_baugruppe", None) or {}):
                self.topologie_baugruppe = neu
                self._mark_modified("Topologie: Baugruppe festgelegt")
        self._baugruppe_fenster_offen = None
        self._clear_contact_highlight()
        fw.deleteLater()
        return ok_

    def _baugruppe_auswahl(self):
        return [(f.get("part_idx"), f["hash"]) for f in getattr(self, "selected_faces", None) or []
                if f.get("hash") and f.get("part_idx") is not None]

    def _baugruppe_auswahl_live(self):
        """Flächenwahl im 3D-Bild an das offene Baugruppen-Fenster weitergeben."""
        fw = getattr(self, "_baugruppe_fenster_offen", None)
        if fw is not None and fw.isVisible():
            fw.auswahl_aktualisieren(self._baugruppe_auswahl())

    def _on_topology_dialog(self):
        from PySide6.QtWidgets import QDialog, QFormLayout, QDialogButtonBox, QSpinBox, QDoubleSpinBox, QComboBox
        if len(self.cad_parts) > 1 and not self._baugruppe_fenster(getattr(self, "_baugruppe_test_hook", None)):
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Topologieoptimierung")
        # Aufbau ab v4.2.15 (Rückmeldung Nutzer): Gruppen Ziel / Wandstärke / Fertigung, Erklärung je Bedingung unter dem
        # Feld und als Hinweis beim Darüberfahren; Zahlenfelder markieren beim Anklicken ihren Inhalt (direkt tippen)
        from PySide6.QtWidgets import QGroupBox
        from PySide6.QtCore import QObject, QEvent
        outer = QVBoxLayout(dlg)
        dlg.setMaximumWidth(640)                             # lange Erklärungen umbrechen statt den Dialog zu verbreitern

        class _AllesMarkieren(QObject):                      # Klick ins Feld: Inhalt markieren, Tippen ersetzt ihn
            def eventFilter(self, obj, ev):
                if ev.type() in (QEvent.FocusIn, QEvent.MouseButtonPress) and not obj.hasSelectedText():
                    QTimer.singleShot(0, obj.selectAll)
                return False
        _markierer = _AllesMarkieren(dlg)

        def _feld(w_):
            w_.lineEdit().installEventFilter(_markierer)
            return w_

        def _erkl(txt):
            l_ = QLabel(txt)
            l_.setWordWrap(True)
            l_.setStyleSheet("color: gray; font-size: 9pt;")
            return l_

        def _gruppe(titel):
            g_ = QGroupBox(titel)
            f_ = QFormLayout(g_)
            outer.addWidget(g_)
            return f_
        lay = _gruppe("Ziel")
        goal = QComboBox()
        goal.addItems(["Steifigkeit – Zielvolumen vorgeben", "Spannung – zulässige Spannung vorgeben"])
        lay.addRow("Ziel:", goal)
        vol = _feld(QSpinBox()); vol.setRange(5, 95); vol.setValue(40); vol.setSuffix(" %")
        vol.setToolTip("Anteil des Bauraums, der Material bleibt")
        lay.addRow("Zielvolumen:", vol)
        re_ = self.material.get("Re")
        ul_, dl_ = UN.einheit("L"), (0 if UN.ist_standard() or UN.aktuell()["laenge"] == "mm" else 3)   # F16: m → 3 Stellen mehr
        sig = _feld(QDoubleSpinBox())
        sig.setRange(UN.anzeige(0.1, "S"), UN.anzeige(1e5, "S")); sig.setDecimals(1 + (3 if UN.aktuell()["spannung"] == "GPa" else 0))
        sig.setSuffix(f" {UN.einheit('S')}")
        sig.setValue(UN.anzeige(float(re_) / 1.5 if re_ not in (None, "") else 100.0, "S"))
        sig.setToolTip("Zulässige Von-Mises-Spannung (Vorschlag: Streckgrenze / 1,5)")
        lay.addRow("Zulässige Spannung:", sig)
        n_lc = len(self._topology_cases() or [None])
        lay.addRow(_erkl(f"Lastfälle: {n_lc} – wie in den Spalten „LF“ im Modellbaum (dort ändern)"))

        wl = _gruppe("Wandstärke")
        hv0 = float(self.pitch or 0.0)
        strut = _feld(QDoubleSpinBox()); strut.setRange(0.0, UN.anzeige(1e5, "L")); strut.setDecimals(2 + dl_)
        strut.setSuffix(f" {ul_}")
        strut.setSpecialValueText("automatisch (3 Voxel)")
        if hv0 > 0:                                          # Vorgabe in mm: 3 Voxel = Mindestradius 1,5 Voxel (wie bisher)
            strut.setValue(UN.anzeige(np.ceil(3.0 * hv0 * 100.0) / 100.0, "L"))
        strut.setToolTip(f"Kleinste Wand- bzw. Strebenbreite in {ul_}. Ohne Haken „garantieren“ nur ungefähr (Filter: dünnere\n"
                         "Stellen sind möglich), mit Haken garantiert (jede Stelle liegt in einer Kugel dieses Durchmessers).")
        strut_hint = QLabel(""); strut_hint.setWordWrap(True); strut_hint.setStyleSheet("color: #b36b00;")

        def _strut_hint(*_):                                 # Hinweis bei Wandstärke < 3 Voxel (Netz aus der Gruppe Netz)
            hv_ = float(self.pitch or 0.0)
            txt = []
            if hv_ > 0:
                from src.physics.topopt import strut_filter_radius, wand_max_hinweis
                if strut.value() > 0:
                    txt.append(strut_filter_radius(UN.intern(strut.value(), "L"), [hv_])[1] or "")
                if wmax.value() > 0:
                    txt.append(wand_max_hinweis(UN.intern(wmax.value(), "L"), [hv_]) or "")
            txt = "\n".join(t_ for t_ in txt if t_)
            strut_hint.setText(txt)
            strut_hint.setVisible(bool(txt))
            dlg.adjustSize()
        strut.valueChanged.connect(_strut_hint)
        wl.addRow("Kleinste Wandstärke:", strut)
        strut_g = QCheckBox("garantieren (genauer, etwa 2–3 × langsamer)")
        strut_g.setToolTip("Mit Haken: keine Stelle dünner als die kleinste Wandstärke (Nachweis nach der Optimierung).\n"
                           "Ohne Haken: Dichtefilter, nur ungefähr.")
        wl.addRow("", strut_g)
        wmax = _feld(QDoubleSpinBox()); wmax.setRange(0.0, UN.anzeige(1e5, "L")); wmax.setDecimals(2 + dl_)
        wmax.setSuffix(f" {ul_}")
        wmax.setSpecialValueText("keine")
        wmax.setToolTip("Keine Stelle dicker als dieser Wert (z. B. gegen Lunker beim Gießen, Einfallstellen beim\n"
                        "Spritzguss). Allein kann das geschlossene Hohlräume ergeben – dann mit Entformung kombinieren.")
        wl.addRow("Größte Wandstärke:", wmax)
        wmax.valueChanged.connect(_strut_hint)
        wl.addRow(strut_hint)
        strut_hint.setVisible(False)
        wl.addRow(_erkl(f"Netz: Voxel {_anz_zahl(hv0, 'L'):.3g} {ul_} – Wände unter 3 Voxeln kann das Netz nicht auflösen." if hv0 > 0 else
                        "Wände unter 3 Voxeln kann das Netz nicht auflösen."))

        # Lager- und Lastflächen (ab v4.2.16, PT3, Wunsch Nutzer): je Randbedingung „Fläche darf schrumpfen“, Standard aus
        # (dann bleiben die Voxel an der Fläche volles Material wie bisher). Der Haken wird an der Randbedingung gespeichert.
        sl = _gruppe("Lager- und Lastflächen (optional)")
        schrumpf_cb = []
        for b_ in self._topology_bcs():
            if b_.get("type") not in ("support", "force") or b_.get("face_mesh") is None:
                continue
            cb_ = QCheckBox(f"{b_.get('display') or b_.get('subtype', '')} – Fläche darf schrumpfen")
            cb_.setChecked(bool(b_.get("schrumpfen")))
            cb_.setToolTip("Ohne Haken bleibt die Fläche ganz Material. Mit Haken entscheidet die Optimierung, wo an der\n"
                           "Fläche Material bleibt: die Last wirkt in voller Höhe auf dem verbliebenen Teil (Resultierende\n"
                           "bleibt), das Lager hält nur dort, wo Material bleibt.")
            sl.addRow(cb_)
            schrumpf_cb.append((b_, cb_))
        sl.addRow(_erkl("Mit Haken darf die Optimierung die Fläche verkleinern – volle Last auf dem Rest, Lager nur am "
                        "Material. Ohne Haken bleibt die Fläche voll (Standard)."))

        fl = _gruppe("Fertigung (optional)")
        ent_mode = QComboBox()
        ent_mode.addItems(["keine", "eine Richtung – Form wird in die Richtung abgezogen",
                           "zwei Richtungen – zweiteilige Form, Trennfläche dazwischen"])
        ent_mode.setToolTip("Guss / Spritzguss: das Teil muss sich aus der Form ziehen lassen, ohne Hinterschnitte.\n"
                            "Eine Richtung: von der Zugrichtung her ist jede Stelle frei zugänglich.\n"
                            "Zwei Richtungen: zwei Formhälften (±Richtung), entlang der Richtung keine Lücke zwischen Material.")
        for cb_ in (goal, ent_mode):                         # breite Einträge nicht zur Dialogbreite machen
            cb_.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb_.setMinimumContentsLength(24)
        ent_dir = QComboBox()
        ent_dir.addItems(["+X", "−X", "+Y", "−Y", "+Z", "−Z"])
        ent_dir.setToolTip("Zugrichtung der Form (bei zwei Richtungen: die Achse)")
        ent_box = QWidget(); hl_ = QHBoxLayout(ent_box); hl_.setContentsMargins(0, 0, 0, 0)
        hl_.addWidget(ent_mode, 1); hl_.addWidget(ent_dir)
        fl.addRow("Entformung:", ent_box)
        fl.addRow(_erkl("Gießen / Spritzgießen: keine Hinterschnitte in Zugrichtung."))
        sym_box = QWidget(); hs_ = QHBoxLayout(sym_box); hs_.setContentsMargins(0, 0, 0, 0)
        sym_cb = [QCheckBox(f"Ebene ⊥ {a_}") for a_ in "XYZ"]
        for cb_ in sym_cb:
            cb_.setToolTip("Form spiegelgleich zu dieser Ebene (durch die Mitte des Bauraums)")
            hs_.addWidget(cb_)
        fl.addRow("Symmetrie:", sym_box)
        fl.addRow(_erkl("Form spiegelgleich zur Ebene durch die Bauraummitte."))
        ext_dir = QComboBox()
        ext_dir.addItems(["keine", "entlang X", "entlang Y", "entlang Z"])
        ext_dir.setToolTip("Gleicher Querschnitt über die ganze Länge in dieser Richtung")
        fl.addRow("Extrusion:", ext_dir)
        fl.addRow(_erkl("Gleicher Querschnitt entlang der Richtung (Strangpressprofil, Laser-/Wasserstrahlzuschnitt)."))
        # ab v5.3.5 (TO4): Muster (Drehmuster / lineares Muster) und 3D-Druck ohne Stützen
        mus_art = QComboBox()
        mus_art.addItems(["keines", "Drehmuster um X", "Drehmuster um Y", "Drehmuster um Z",
                          "lineares Muster entlang X", "lineares Muster entlang Y", "lineares Muster entlang Z"])
        mus_art.setToolTip("Drehmuster: die Form wiederholt sich n-mal um die Achse durch die Bauraummitte (z. B. Speichen).\n"
                           "Lineares Muster: n gleiche Abschnitte hintereinander (z. B. Rippen im gleichen Abstand).")
        mus_n = QSpinBox(); mus_n.setRange(2, 72); mus_n.setValue(4); mus_n.setPrefix("Anzahl ")
        mus_box = QWidget(); hm_ = QHBoxLayout(mus_box); hm_.setContentsMargins(0, 0, 0, 0)
        hm_.addWidget(mus_art, 1); hm_.addWidget(mus_n)
        fl.addRow("Muster:", mus_box)
        fl.addRow(_erkl("Wiederholt die Form: Speichen eines Rades oder Rippen im gleichen Abstand."))
        mus_n.setEnabled(False)
        mus_art.currentIndexChanged.connect(lambda i_: mus_n.setEnabled(i_ > 0))
        dr_dir = QComboBox()
        dr_dir.addItems(["kein", "Aufbau in +X", "Aufbau in −X", "Aufbau in +Y", "Aufbau in −Y", "Aufbau in +Z",
                         "Aufbau in −Z"])
        dr_dir.setToolTip("3D-Druck: Richtung, in der die Schichten wachsen (von der Druckplatte weg).\n"
                          "Die Form bekommt keine Überhänge, die flacher als der Winkel sind – keine Stützen nötig.")
        dr_w = QDoubleSpinBox(); dr_w.setRange(10.0, 89.0); dr_w.setDecimals(0); dr_w.setValue(45.0); dr_w.setSuffix(" °")
        dr_w.setToolTip("Flachster Überhang ohne Stütze, von der Druckplatte aus gemessen (üblich 45°)")
        dr_box = QWidget(); hd_ = QHBoxLayout(dr_box); hd_.setContentsMargins(0, 0, 0, 0)
        hd_.addWidget(dr_dir, 1); hd_.addWidget(dr_w)
        fl.addRow("3D-Druck ohne Stützen:", dr_box)
        fl.addRow(_erkl("Material nur dort, wo es von der Schicht darunter getragen wird. Nicht zusammen mit Entformung."))
        dr_w.setEnabled(False)
        dr_dir.currentIndexChanged.connect(lambda i_: dr_w.setEnabled(i_ > 0))
        R_ = self._grid_R()
        if GF.ist_einheit(R_):
            fl.addRow(_erkl("Richtungen X, Y, Z = Achsen des CAD-Modells."))
        else:
            ax_ = ", ".join(f"{a_} = ({v_[0]:.3g}, {v_[1]:.3g}, {v_[2]:.3g})" for a_, v_ in zip("XYZ", R_))
            fl.addRow(_erkl(f"Richtungen = Gitterachsen (Gitterausrichtung), im CAD-Modell: {ax_}"))
        ent_dir.setEnabled(False)
        ent_mode.currentIndexChanged.connect(lambda i_: ent_dir.setEnabled(i_ > 0))

        # Dauer grob schätzen (ab v4.2.21): Voxel × Lastfälle × erwartete Iterationen × Zeit je Voxel/Lastfall/Iteration der
        # letzten Rechnung (ohne Messung: Richtwert aus Doku 39)
        dauer_lab = QLabel("")
        dauer_lab.setWordWrap(True)
        dauer_lab.setStyleSheet("font-weight: bold;")
        outer.addWidget(dauer_lab)

        def _dauer(*_):
            proj_ = True                                     # ab v5.3.5 immer mit Projektion (Form hängt zusammen)
            dauer_lab.setText(self._topo_dauer_text(proj_, goal.currentIndex() == 1, n_lc))
            dlg.adjustSize()
        for sig_ in (goal.currentIndexChanged, ent_mode.currentIndexChanged, dr_dir.currentIndexChanged, strut_g.toggled,
                     wmax.valueChanged):
            sig_.connect(_dauer)
        _dauer()

        def _goal(i_):                                       # nur das Feld des gewählten Ziels zeigen (v3.16.0)
            lay.setRowVisible(vol, i_ == 0)
            lay.setRowVisible(sig, i_ == 1)
            dlg.adjustSize()
        goal.currentIndexChanged.connect(_goal)
        _goal(0)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        outer.addWidget(bb)
        erg_ = dlg.exec()
        dlg.deleteLater()                                    # sonst bleibt jeder Dialog als verstecktes Kind des Fensters
        if erg_ != QDialog.Accepted:
            return
        for b_, cb_ in schrumpf_cb:                          # an der Randbedingung merken (wird mit dem Projekt gespeichert)
            if cb_.isChecked():
                b_["schrumpfen"] = True
            else:
                b_.pop("schrumpfen", None)
        stress = goal.currentIndex() == 1
        e_ = np.eye(3)
        fert = {"entformung": (e_[ent_dir.currentIndex() // 2] * (1 - 2 * (ent_dir.currentIndex() % 2))
                               if ent_mode.currentIndex() > 0 else None),
                "zweiseitig": ent_mode.currentIndex() == 2,
                "symmetrie": tuple(i_ for i_, cb_ in enumerate(sym_cb) if cb_.isChecked()),
                "extrusion": e_[ext_dir.currentIndex() - 1] if ext_dir.currentIndex() > 0 else None,
                "drehung": ((e_[mus_art.currentIndex() - 1], mus_n.value()) if 1 <= mus_art.currentIndex() <= 3
                            else None),
                "muster": (e_[mus_art.currentIndex() - 4], mus_n.value()) if mus_art.currentIndex() >= 4 else None,
                "druck": (e_[(dr_dir.currentIndex() - 1) // 2] * (1 - 2 * ((dr_dir.currentIndex() - 1) % 2))
                          if dr_dir.currentIndex() > 0 else None),
                "ueberhang": dr_w.value()}
        out = self.run_topology(None if stress else vol.value() / 100.0,
                                objective="spannung" if stress else "steifigkeit",
                                sigma_allow=UN.intern(sig.value(), "S") if stress else None,      # F16: intern MPa/mm
                                strut_width=UN.intern(strut.value(), "L") if strut.value() > 0 else None, fertigung=fert,
                                wand={"garantiert": strut_g.isChecked(),
                                      "max": UN.intern(wmax.value(), "L") if wmax.value() > 0 else None})
        self._topology_nach_lauf(out)

    def _topology_nach_lauf(self, out):
        """Meldung nach der Optimierung: Abbruch (Fortsetzen / Leeren / Zwischenstand behalten) oder Ergebnis."""
        if out is None:
            return
        if out.get("abgebrochen") == "abbrechen":
            box = QMessageBox(self)
            box.setWindowTitle("Topologieoptimierung abgebrochen")
            box.setText(f"Abgebrochen nach Iteration {out['history'][-1][0]} (Volumen {100 * out['history'][-1][2]:.1f} %, "
                        f"Nachgiebigkeit {ue(out['history'][-1][1], 'E')}). Angezeigt ist die Form der letzten Iteration "
                        "(ohne Kontrollrechnung).")
            box.setInformativeText("Der Zwischenstand bleibt erhalten: „Fortsetzen“ rechnet weiter, „Leeren“ verwirft "
                                   "Zwischenstand und angezeigte Form. Fortsetzen geht auch später über das Menü am Knopf "
                                   "„Topologie“.")
            b_fort = box.addButton("Fortsetzen", QMessageBox.AcceptRole)
            b_leer = box.addButton("Leeren", QMessageBox.DestructiveRole)
            box.addButton("Zwischenstand behalten", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_fort:
                self.topology_fortsetzen()
            elif box.clickedButton() is b_leer:
                self.topology_leeren()
            return
        while True:
            box = QMessageBox(self)
            box.setWindowTitle("Topologieoptimierung")
            box.setText(self._topology_report(out))
            box.setInformativeText("„Form nachrechnen“ übernimmt die Form als Bauteil (gleiche Lager und Lasten, alle "
                                   "Lastfälle) und rechnet sie normal – mit Verformung, Pfad, Schnitt usw. Das Original "
                                   "kommt über das Kontextmenü im Modellbaum zurück. „Form exportieren“ speichert die Form "
                                   "als STEP (facettiert) oder STL.")
            b_calc = box.addButton("Form nachrechnen", QMessageBox.AcceptRole)
            b_exp = box.addButton("Form exportieren …", QMessageBox.ActionRole)     # UB2 (N147): auch hier, nicht nur im Pfeilmenü
            box.addButton("Schließen", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_exp:
                self.topologie_form_exportieren()
                continue                                     # danach wieder die Auswahl (Nachrechnen / Schließen)
            if box.clickedButton() is b_calc:
                self.adopt_topology_shape()
            break

    def topology_fortsetzen(self):
        """Abgebrochene Optimierung (Ziel Steifigkeit) mit denselben Einstellungen weiterrechnen (ab v4.2.21)."""
        z = getattr(self, "topology_zwischenstand", None)
        if z is None:
            QMessageBox.information(self, "Topologie", "Kein Zwischenstand vorhanden.")
            return None
        vox = (self.actors.get("voxel") or [None])[0]
        if vox is None or int(vox.mapper.GetInput().n_cells) != z["n_cells"]:
            QMessageBox.warning(self, "Topologie", "Das Netz hat sich seit dem Abbruch geändert – der Zwischenstand passt "
                                "nicht mehr und wird verworfen.")
            self.topology_leeren()
            return None
        if getattr(self, "_topology_fortsetzen_aktiv", False):
            return None
        self._topology_fortsetzen_aktiv = True
        try:
            out = self.run_topology(fortsetzen=z["out"]["zustand"], **z["args"])
            self._topology_nach_lauf(out)
            return out
        finally:
            self._topology_fortsetzen_aktiv = False

    def topology_leeren(self):
        """Zwischenstand und angezeigte Zwischenform verwerfen (ab v4.2.21)."""
        z = getattr(self, "topology_zwischenstand", None)
        self.topology_zwischenstand = None
        out = getattr(self, "topology_result", None)
        if out is not None and out.get("abgebrochen") == "abbrechen":
            self.set_topology_visible(False)
            self.topology_result = None
            row = next((r for r in range(self.setup_model.rowCount())
                        if self.setup_model.item(r, 0) is not None and self.setup_model.item(r, 0).data() == "topology"), -1)
            if row >= 0:
                self.setup_model.removeRow(row)
        self.statusBar().showMessage("Topologie: Zwischenstand geleert" if z is not None else "Topologie: nichts zu leeren")

    # Zeit je Iteration und Lastfall = TOPO_T0 + TOPO_S_JE_VOXEL · Voxel (T0: Aufbau von Multigrid und Lagern je Rechnung,
    # unabhängig von der Größe). Richtwerte aus T02 (1 250 Voxel: 0,43 s) und Doku 39 (38 400 Voxel, 2 Lastfälle, 60 It.,
    # 86 s); nach jeder fertigen Rechnung werden sie aus der Messung ersetzt.
    TOPO_T0 = 0.43

    TOPO_S_JE_VOXEL = 6.0e-6

    TOPO_ITER = (60, 150)             # erwartete Iterationen ohne / mit Projektion (Entformung, garantierte Wandstärke)

    def _topo_kalibrierung(self):
        """Zeiten der letzten Rechnung (QSettings) oder die Richtwerte: (s je Voxel/Lastfall/Iteration, Iterationen ohne,
        Iterationen mit Projektion)."""
        st = self._recent_settings()
        try:
            return (float(st.value("topologie/s_je_voxel_lastfall_iter", self.TOPO_S_JE_VOXEL)),
                    float(st.value("topologie/iter_normal", self.TOPO_ITER[0])),
                    float(st.value("topologie/iter_proj", self.TOPO_ITER[1])))
        except (TypeError, ValueError):
            return self.TOPO_S_JE_VOXEL, self.TOPO_ITER[0], self.TOPO_ITER[1]

    def _topo_merke_zeiten(self, n_voxel, n_cases, projiziert, s_je_iter, n_iter):
        """Messwerte einer fertigen Rechnung für die nächste Schätzung merken."""
        if not (n_voxel and n_cases and s_je_iter and n_iter):
            return
        st = self._recent_settings()
        st.setValue("topologie/s_je_voxel_lastfall_iter",
                    max((float(s_je_iter) / n_cases - self.TOPO_T0) / n_voxel, 1e-7))
        st.setValue("topologie/iter_proj" if projiziert else "topologie/iter_normal", float(n_iter))

    def _topo_dauer_text(self, projiziert, stress, n_cases):
        """Text „Geschätzte Dauer …“ für den Dialog (grob: Optimierung ohne Kontrollrechnung und Glättung)."""
        from src.progress_window import zeit_text
        vox = self.actors.get("voxel")
        n_vox = int(vox[0].mapper.GetInput().n_cells) if vox else 0
        ca = "" if n_vox else "ca. "
        if not n_vox:
            try:
                n_vox = int(parse_number(self.voxel_count_edit.text())) if self.voxel_count_edit.text().strip() else 0
            except Exception:                                # noqa: BLE001
                n_vox = 0
        if n_vox <= 0:
            return "Geschätzte Dauer: Netz noch nicht erzeugt – Schätzung nach „Voxelnetz generieren“."
        s_vox, it_n, it_p = self._topo_kalibrierung()
        its = it_p if projiziert else it_n
        faktor = 3.5 if stress else 1.0                      # Spannung: Suche über mehrere Zielvolumen (bis 6 Läufe, Start vom vorigen)
        je_it = max(n_cases, 1) * (self.TOPO_T0 + s_vox * n_vox)
        sek = je_it * its * faktor
        return (f"Geschätzte Dauer: {ca}{zeit_text(sek)} (grob: {je_it:.2f} s je Iteration bei {n_vox:,} Voxeln und "
                f"{max(n_cases, 1)} Lastfall/-fällen × {its:.0f} erwartete Iterationen{' × 3,5 Läufe' if stress else ''}; "
                f"Zeiten der letzten Rechnung; dazu Kontrollrechnung und Glättung)").replace(",", " ")

    @staticmethod
    def _topology_report(out):
        """Text: Ziel, Volumen, Iterationen, Kontrollrechnung je Lastfall."""
        from src.physics.topopt import FILTER_RADIUS as T_FILTER_RADIUS
        h = out["history"]
        if out["objective"] == "spannung":
            runs = ", ".join(f"{100 * v:.0f} % → {ue(sm, 'S')}" for v, sm, _ in out.get("search", []))
            head = (f"Ziel Spannung ≤ {ue(out['sigma_allow'], 'S', 'g')}: kleinstes Volumen {100 * h[-1][2]:.1f} %"
                    + ("" if out.get("reached", True) else " – NICHT erreicht (auch das größte Volumen überschreitet)")
                    + f"\nLäufe (Zielvolumen → größte Spannung): {runs}")
        else:
            head = (f"Ziel Steifigkeit: Volumen {100 * h[-1][2]:.1f} %, Nachgiebigkeit {UN.anzeige(h[0][1], 'E'):.4g} → {ue(h[-1][1], 'E')} "
                    f"in {len(h)} Iterationen ({sum(x[4] for x in h):.0f} s)")
        if not out["converged"]:
            head += " – nicht konvergiert (Iterationsgrenze)"
        if out.get("abgebrochen") == "beenden":
            head += f" – vorzeitig beendet nach Iteration {h[-1][0]} (letzte Lösung übernommen)"
        if out.get("nan_abbruch"):
            head += " – ABGEBROCHEN: " + out["nan_abbruch"]
        zus_ = out.get("zusammenhang") or {}
        if zus_.get("zerfallen"):                            # ab v5.3.5 (TO4): Form nicht zusammenhängend
            head += "\nACHTUNG: " + str(zus_.get("meldung"))
        elif zus_.get("lose_voxel"):
            head += f"\n{zus_['lose_voxel']} Voxel lose Stücke (ohne Verbindung zu Lager/Last) entfernt."
        lines = [head]
        fe = out.get("fertigung")
        if fe:                                               # Fertigungsbedingungen (ab v4.2.15): Nachweis am Ergebnis
            t = f"Fertigung: {fe['text']}"
            if "Entformung" in fe["text"]:
                t += f" – Hinterschnitte {fe['hinterschnitte']} Voxel"
            if "Symmetrie" in fe["text"]:
                t += f" – Symmetrieabweichung {fe['symmetrie']:.2g}"
                if fe.get("ohne_spiegel"):
                    t += f" ({fe['ohne_spiegel']} Voxel ohne Spiegelbild im Bauraum, dort nicht symmetrisch)"
            if "Extrusion" in fe["text"]:
                t += f" – Abweichung vom Querschnitt {fe['extrusion']:.2g}"
            if "muster" in fe["text"].lower():               # ab v5.3.5 (TO4)
                t += f" – Abweichung vom Muster {fe.get('muster', 0.0):.2g}"
                if fe.get("ohne_partner"):
                    t += f" ({fe['ohne_partner']} Voxel ohne gedrehtes Gegenstück im Bauraum)"
            if "3D-Druck" in fe["text"]:
                t += f" – Überhang ohne Stütze {100 * fe.get('ueberhang', 0.0):.1f} % der Materialvoxel"
            lines.append(t)
        wd = out.get("wand")
        if wd:                                               # Wandstärken (ab v4.2.15): Nachweis am Ergebnis
            t = []
            if wd.get("mindestbreite"):
                t.append(f"Mindestwandstärke {ue(wd['mindestbreite'], 'L', '.3g')} garantiert – dünner: {100 * wd['duenn']:.2f} % "
                         f"des Materials")
            if wd.get("maximalbreite"):
                t.append(f"größte Wandstärke {ue(wd['maximalbreite'], 'L', '.3g')} – dicker: {100 * wd['dick']:.2f} % des Materials")
            lines.append("Wandstärke: " + "; ".join(t) + " (gilt auch an Lager-/Lastflächen, außer bei „Fläche darf schrumpfen“)")
        if out.get("wand_hint"):
            lines.append("  ⚠ " + out["wand_hint"])
        if out.get("strut_hint") and not (wd and wd.get("mindestbreite")):
            lines.append("  ⚠ " + out["strut_hint"])
        elif out.get("filter_radius") and out["filter_radius"] > T_FILTER_RADIUS + 0.05:
            lines.append(f"Filterradius {out['filter_radius']:.2f} Voxel (aus der kleinsten Strebenbreite; ungefähre "
                         f"Mindestbreite, keine Garantie)")
        gl = out.get("smoothing")
        if gl:
            if gl.get("fehler"):
                lines.append(f"Glättung nicht möglich ({gl['fehler']}) – ungeglättete Form")
            else:
                lines.append(f"Glättung der Form (Taubin): Kontrollrechnung {gl['vorher']:.4g} → {gl['nachher']:.4g} "
                             + ("– geglättete Form übernommen" if gl["accepted"] else "– schlechter, ungeglättete Form bleibt"))
        lines += ["", "Kontrollrechnung der fertigen Form (neu vernetzt):"]
        bg_ = out.get("baugruppe")
        if bg_:                                              # TO3: Rollen und Meldungen der Baugruppe
            lines.append("  Baugruppe: " + ", ".join(f"{k + 1} {r_}" for k, r_ in enumerate(bg_.get("rollen", []))))
            for m_ in bg_.get("meldungen") or []:
                lines.append("  ⚠ " + str(m_))
        n_loose = (out.get("check") or {}).get("loose_parts", 0)
        if (out.get("check") or {}).get("loads_detached", 0):
            lines.append("  ⚠ WARNUNG: Die Form verbindet nicht alle Lasten mit einem Lager – sie trägt die Last nicht. "
                         "Feineres Netz, mehr Volumen oder mehr Iterationen wählen.")
        if n_loose:
            lines.append(f"  {n_loose} lose(s) Teil(e) ohne Verbindung zu einem Lager vor der Kontrollrechnung entfernt")
        for k, c in enumerate((out.get("check") or {}).get("cases", []), start=1):
            t = (f"  Lastfall {k}: Von-Mises max. {ue(c['max_vm_outside'], 'S')} ab 3 Voxeln Abstand zu Lagern/Lasten "
                 f"(dort {ue(c['max_vm'], 'S')}), Verschiebung max. {ue(c['max_u'], 'L')}")
            if out["objective"] == "spannung" and np.isfinite(c["max_vm_outside"]):
                t += (" – eingehalten" if c["max_vm_outside"] <= out["sigma_allow"] else
                      f" – {100 * (c['max_vm_outside'] / out['sigma_allow'] - 1):.0f} % über der zulässigen Spannung")
            lines.append(t)
        return "\n".join(lines)

    def _topology_cases(self):
        """Lastfälle der Topologie aus den Lastfall-Spalten (ohne Schwerkraft, nur Fälle mit Last); None = ein Lastfall
        wie bisher (alle Lager und Lasten)."""
        nums = self._load_case_numbers()
        if len(nums) <= 1 and not self._has_load_case_table():
            return None
        cases = [[b for b in self._bcs_for_load_case(k) if b.get("type") != "gravity"] for k in nums]
        return [self._bcs_im_rahmen(c_) for c_ in cases if any(b.get("type") == "force" for b in c_)] or None

    def run_topology(self, volume_fraction, max_iter=None, case_of_load=None, objective="steifigkeit", sigma_allow=None,
                     strut_width=None, fertigung=None, wand=None, fortsetzen=None, baugruppe=None):
        """Topologieoptimierung auf dem aktuellen Netz (Netz wird bei Bedarf erzeugt), Rechenweg wie „Lösen“, danach
        Kontrollrechnung der Form. strut_width: kleinste Strebenbreite in mm (Filterradius = Hälfte, mind. 1,5 Voxel;
        None = 1,5 Voxel). fertigung: dict entformung (Richtung im Gitter), zweiseitig, symmetrie (Achsen), extrusion
        (Richtung) – Fertigungsbedingungen (ab v4.2.15, topopt.Fertigung). wand: dict garantiert (Mindestwandstärke =
        strut_width garantiert, ohne Angabe 3 Voxel), max (größte Wandstärke in mm). Rückgabe: dict aus topopt.optimize plus surface (Form mit Feldern der
        Kontrollrechnung) und check (topopt.verify) oder None bei Fehler. Abbruch im Fortschrittsfenster (ab v4.2.21):
        „Abbrechen“ → out["abgebrochen"] = „abbrechen“, Form = Isofläche der letzten Iteration ohne Kontrollrechnung,
        Zwischenstand in self.topology_zwischenstand (fortsetzen = dessen Zustand setzt die Iterationen fort);
        „Beenden und letzte Lösung übernehmen“ → wie ein reguläres Ende (Kontrollrechnung, Glättung)."""
        from src.physics import topopt as T
        from src.physics.solver import WarpSolver, get_voxel_spacing
        from src.progress_window import SolveProgress, zeit_text   # noqa: F401
        if "voxel" not in self.actors or not self.actors["voxel"]:
            self.on_voxelize()
        self._solve_cache_leeren("Topologieoptimierung")   # GPU-Speicher der gehaltenen Hierarchie (Z1) für die Optimierung
        vox = self.actors["voxel"][0].mapper.GetInput()
        bcs = self._bcs_im_rahmen([b for b in self._mechanik_bcs() if b.get("type") != "gravity"])   # Rahmen (F21)
        fert = None
        fk = dict(fertigung or {})
        if (fk.get("entformung") is not None or fk.get("symmetrie") or fk.get("extrusion") is not None
                or fk.get("druck") is not None or fk.get("drehung") is not None or fk.get("muster") is not None):
            try:                                             # Richtungen im Gitter, gitterparallel (sonst Hinweis)
                fert = T.Fertigung(vox, entformung=fk.get("entformung"), zweiseitig=bool(fk.get("zweiseitig")),
                                   symmetrie=tuple(fk.get("symmetrie") or ()), extrusion=fk.get("extrusion"),
                                   druck=fk.get("druck"), ueberhang=float(fk.get("ueberhang") or T.UEBERHANG_STD),
                                   drehung=fk.get("drehung"), muster=fk.get("muster"))
            except ValueError as e:
                QMessageBox.warning(self, "Topologie", f"Fertigungsbedingung: {e}")
                return None
        meshes = [p["mesh"] for p in self.cad_parts]
        use_cut = self.cut_cell_checkbox.isChecked()
        mats = [self.part_materials.get(i) for i in range(len(self.cad_parts))]
        # Baugruppe (TO2, ab v5.3.3, Doku 39): Rollen optimieren/fest/Sperrbereich, nur Kontakt „Verbund“
        bg = dict(baugruppe if baugruppe is not None else (getattr(self, "topologie_baugruppe", None) or {}))
        rollen = T.rollen_von(bg, len(self.cad_parts))
        modell, vox_t, kmeshes, contacts_t, feste, mat_bau = None, vox, None, [], [], None
        if len(self.cad_parts) > 1 and (self.contacts or any(r != T.ROLLE_OPT for r in rollen)):
            msg_ = T.check_supported(bcs, self.contacts, rollen)
            if msg_:
                QMessageBox.warning(self, "Topologie", msg_)
                return None
            try:
                modell = T.topologie_modell(self.cad_parts, rollen, self.contacts, mats, vox)
            except ValueError as e:                          # z. B. überlappende Bauteile: klare Meldung, keine Rechnung
                print(str(e), flush=True)
                QMessageBox.warning(self, "Topologie", str(e))
                return None
            vox_t, meshes, mats = modell["vox"], modell["meshes"], modell["mats"]
            kmeshes, contacts_t, feste = modell["kontakt_meshes"], modell["contacts"], modell["feste"]
            bau = [k for k, r in enumerate(modell["rollen"]) if r == T.ROLLE_OPT]
            mat_bau = mats[bau[0]] if mats[bau[0]] else self.material
            if len({str(sorted((mats[k] or self.material).items())) for k in bau}) > 1:
                modell["meldungen"].append("Mehrere Bauräume mit verschiedenen Werkstoffen: die Kontrollrechnung der Form "
                                           f"nutzt den Werkstoff des ersten Bauraums ({mat_bau.get('name', '')}).")
            for m_ in modell["meldungen"]:
                print("Topologie: " + m_, flush=True)

        prog = None

        class _NurResiduum:                                  # Phasen des Solvers nicht in die Zeitbilanz der Optimierung
            def __init__(self, p):
                self.p = p

            def iteration(self, *a):
                self.p.iteration(*a)

            def stage(self, *a, **k):
                pass

            def step(self, *a, **k):
                pass

        def make(rho, cache, bcs_k):
            if modell is not None:                           # Bauteilnummern des Topologie-Netzes (ohne Sperrbereiche)
                bcs_k = T.bcs_umnummern(bcs_k, modell["a2n"])
            s_ = WarpSolver(vox_t, bcs_k, self.material, self.pitch, use_cut_cells=use_cut, cad_mesh=meshes,
                            cad_parts_meshes=meshes, contacts=contacts_t, part_materials=mats, elem_density=rho,
                            cut_cache=cache, contact_meshes=kmeshes)
            s_.progress = _NurResiduum(prog)                 # Residuum je Rechnung im Diagramm (bis v3.15.1 leer)
            return s_

        def make_shape(vox2, pitch2, bcs_k, surf):
            teile_ = [surf] + [m_ for m_, _ in feste]        # Baugruppe: Form + feste Teile, verbunden (TO2)
            if modell is not None:                           # Form = Teil 0, feste Teile 1…
                bcs_k = T.bcs_umnummern(bcs_k, modell["form_abbild"])
            s_ = WarpSolver(vox2, bcs_k, self.material, pitch2, use_cut_cells=use_cut, cad_mesh=teile_,
                            cad_parts_meshes=teile_, contacts=T.kontakte_form(len(feste), get_voxel_spacing(vox)),
                            part_materials=([mat_bau] + [w_ for _, w_ in feste]) if modell is not None else
                            [mats[0] if mats else None])
            s_.progress = _NurResiduum(prog)
            return s_
        prog = SolveProgress(self, "Topologieoptimierung")
        prog.steuerung(True)                                 # Abbrechen / Beenden und letzte Lösung übernehmen
        self.central_stack.addWidget(prog)
        self.central_stack.setCurrentWidget(prog)
        self.main_dock.setEnabled(False)
        self.top_bar.setEnabled(False)
        projiziert = (fert is not None and fert.nichtlinear) or bool((wand or {}).get("garantiert") or
                                                                        (wand or {}).get("max"))
        n_max = int(max_iter or (T.PROJ_MAX_ITER if projiziert else T.MAX_ITER))
        cases = self._topology_cases() if case_of_load is None else None
        n_cases = len(cases) if cases is not None else len(T.load_cases_from(bcs, case_of_load))
        s_vox_, it_n_, it_p_ = self._topo_kalibrierung()
        prog.erwartet(it_p_ if projiziert else it_n_)        # erwartete Iterationen für die Restzeit
        what = (f"zul. Spannung {sigma_allow:g} MPa" if objective == "spannung" else
                f"Zielvolumen {100 * volume_fraction:.0f} %")
        if fert is not None:
            what += "; " + fert.beschreibung()
        prog.stage(f"Optimierung ({what}, {n_cases} Lastfall/-fälle, {vox.n_cells:,} Voxel)".replace(",", " "))
        out = None
        try:
            import time as _t
            t_it = [_t.time()]

            def step(it, c, vol, ch, grau=0.0):
                # je Iteration eine Zeile in „Phase / Dauer“ (bis v3.16.1 blieb die Tabelle bis zum Ende leer – die
                # Optimierung ist eine einzige Phase, die Phasen des Solvers werden bewusst nicht gezeigt)
                now = _t.time()
                prog.detail_row(f"Iteration {it}: Nachgiebigkeit {ue(c, 'E')}, Volumen {100 * vol:.1f} %", now - t_it[0])
                t_it[0] = now
                prog.step(it, n_max, f"Iteration {it}: Nachgiebigkeit {ue(c, 'E')}, Volumen {100 * vol:.1f} %")
                prog.verlauf(it, c, ch, grau)
            if fortsetzen is not None:                       # bisheriger Verlauf wieder ins Diagramm (Fortsetzen)
                prog.fortsetzung()
                for h_ in fortsetzen["history"]:
                    prog.verlauf(h_[0], h_[1], h_[3], h_[5], wiederholung=True)
                t_it[0] = _t.time()
            h_vox = get_voxel_spacing(vox)
            f_rad, strut_hint = T.strut_filter_radius(strut_width, h_vox)
            if strut_hint:
                print("Topologie: " + strut_hint, flush=True)
                self.statusBar().showMessage("Topologie: " + strut_hint)
            wk = dict(wand or {})                            # Wandstärken (ab v4.2.15): garantiert / größte
            w_min = ((strut_width or 2 * T.FILTER_RADIUS * float(np.max(h_vox))) if wk.get("garantiert") else None)
            w_kw = {"fertigung": fert, "mindestbreite": w_min, "maximalbreite": wk.get("max")}
            if modell is not None:                           # Baugruppe: Rollen je Zelle, Wandmodus (TO2)
                w_kw.update(rolle=modell["rolle"], wand_gemeinsam=bg.get("wand_modus", "gemeinsam") != "getrennt")
            if objective == "spannung":
                out = T.optimize_stress(make, vox_t, bcs, h_vox, sigma_allow, mat_bau or self.material, feste=feste,
                                        make_solver_shape=make_shape, case_of_load=case_of_load, max_iter=n_max,
                                        progress=step, stage=prog.stage, cases=cases, filter_radius=f_rad,
                                        cancelled=prog.abbruch_modus, **w_kw)
            else:
                out = T.optimize(make, vox_t, bcs, h_vox, volume_fraction, max_iter=n_max,
                                 case_of_load=case_of_load, progress=step, cases=cases, filter_radius=f_rad,
                                 cancelled=prog.abbruch_modus, fortsetzen=fortsetzen, **w_kw)
                prog.stage("Form (Isofläche) aufbauen")
                shape = T.density_surface(vox_t, T.form_dichte(out))
                zus_ = out.get("zusammenhang") or {}
                if out.get("abgebrochen") == "abbrechen":    # nur die Form der letzten Iteration zeigen, Zwischenstand bleibt
                    out["surface"] = shape
                elif zus_.get("zerfallen"):                  # ab v5.3.5: zerfallene Form – keine (wertlose) Kontrollrechnung
                    print("Topologie: " + str(zus_.get("meldung")), flush=True)
                    out["surface"], out["check"] = shape, None
                else:
                    prog.stage("Kontrollrechnung der Form je Lastfall")
                    chk0 = T.verify(shape, vox_t, out["cases"], mat_bau or self.material, h_vox, make_solver_shape=make_shape,
                                    feste=feste)
                    prog.stage("Glättung der Form mit Kontrollrechnung")
                    out["check"], _, out["smoothing"] = T.smoothed_check(shape, chk0, vox_t, out["cases"], mat_bau or self.material,
                                                                        h_vox, make_solver_shape=make_shape, feste=feste)
                    out["surface"] = out["check"]["surface"]
            out["filter_radius"], out["strut_hint"] = f_rad, strut_hint
            out["wand_hint"] = T.wand_max_hinweis(wk.get("max"), h_vox)
            if out.get("abgebrochen") == "abbrechen" and out.get("zustand") is not None:
                # Zwischenstand behalten (Fortsetzen im Topologie-Menü oder im Meldungsfenster, „Leeren“ verwirft ihn)
                self.topology_zwischenstand = {"out": out, "n_cells": int(vox.n_cells),
                                               "args": {"volume_fraction": volume_fraction, "max_iter": max_iter,
                                                        "case_of_load": case_of_load, "objective": objective,
                                                        "sigma_allow": sigma_allow, "strut_width": strut_width,
                                                        "fertigung": fertigung, "wand": wand, "baugruppe": baugruppe}}
            else:
                self.topology_zwischenstand = None
            if not out.get("abgebrochen") and objective != "spannung":      # Messwerte für die nächste Schätzung
                self._topo_merke_zeiten(int(vox.n_cells), n_cases, projiziert, prog.zeit_je_iteration(),
                                        len(out["history"]))
            it_ende = out["history"][-1][0] if out.get("history") else 0
            prog.finish(True, {"abbrechen": f"abgebrochen nach Iteration {it_ende}, Zwischenstand behalten",
                               "beenden": f"beendet nach Iteration {it_ende}, letzte Lösung übernommen"}.get(
                out.get("abgebrochen"), ""))
        except Exception as e:                               # noqa: BLE001
            import traceback
            traceback.print_exc()
            prog.finish(False, str(e))
            QMessageBox.critical(self, "Topologie", f"Topologieoptimierung fehlgeschlagen: {e}")
            out = None
        finally:
            self.main_dock.setEnabled(True)
            self.top_bar.setEnabled(True)
            self.central_stack.setCurrentIndex(0)
            self.central_stack.removeWidget(prog)
            prog.deleteLater()                                   # UA7 (U01): Fortschrittsfeld nicht liegen lassen
        if out is None:
            return None
        self.topology_result = out
        d_ = out["density"]
        if modell is not None:                               # Baugruppe: Meldungen, Dichte auf das ganze Netz (Sperrbereich 0)
            out["baugruppe"] = {"rollen": rollen, "meldungen": modell["meldungen"], "behalten": modell["behalten"],
                                "form_abbild": dict(modell["form_abbild"]),
                                "feste_teile": [i for i, r in enumerate(rollen) if r == T.ROLLE_FEST]}
            if vox_t is not vox:
                d_ = np.zeros(vox.n_cells)
                d_[modell["behalten"]] = out["density"]
        vox.cell_data["Dichte (Topologie)"] = d_
        self.show_topology_field("Von-Mises max. (MPa)")
        if out.get("abgebrochen") == "abbrechen":
            self.statusBar().showMessage(f"Topologie abgebrochen nach Iteration {out['history'][-1][0]} – Zwischenstand "
                                         "behalten (Menü am Knopf „Topologie“: fortsetzen oder leeren)")
        else:
            self.statusBar().showMessage(self._topology_report(out).split("\n")[0] + " – Form mit Von-Mises der "
                                         "Kontrollrechnung (Voxel/CAD im Baum wieder einblendbar)")
        return out

    def show_topology_field(self, name):
        """Form der Topologieoptimierung mit einem Feld der Kontrollrechnung zeigen (Farbskala, Min/Max-Fähnchen)."""
        out = getattr(self, "topology_result", None)
        if out is None:
            return
        self._topology_field = name
        from src.postprocessing.minmax import find_extremes, make_markers
        for a in self.actors.pop("topology", []):
            self.plotter.remove_actor(a)
        for key in ("voxel", "cad", "results", "minmax", "principal", "explode", "path", "pfade", "warnings"):
            for a in self.actors.get(key, []):
                a.SetVisibility(False)
        for bar in getattr(self.plotter, "scalar_bars", {}).values():   # Legende des Ergebnisses ausblenden
            bar.SetVisibility(False)
        self._topology_tree_item(True)
        surf = out["surface"]
        if not surf.n_points:
            return
        acts = []
        if name in surf.point_data:
            acts.append(self.plotter.add_mesh(surf, scalars=name, cmap="jet" if "Verschiebung" in name else "turbo",
                                              smooth_shading=True, reset_camera=False, name="topology",
                                              scalar_bar_args={"title": "Topologie: " + name}))
            ext = find_extremes([surf], name)
            diag = float(np.linalg.norm(np.ptp(np.asarray(surf.points), axis=0)))
            for a in make_markers(ext, name, max(0.45 * float(self.pitch or 1.0), 0.006 * diag),
                                  dark_background=not getattr(self, "_bg_is_white", False)):
                self.plotter.renderer.AddActor(a)
                acts.append(a)
        else:
            acts.append(self.plotter.add_mesh(surf, color="#c8ccd2", smooth_shading=True, reset_camera=False,
                                              name="topology"))
        bg_ = out.get("baugruppe")
        if bg_:                                              # TO3: feste Bauteile grau neben der farbigen Form des Bauraums
            for i, r_ in enumerate(bg_.get("rollen", [])):
                if r_ == "fest" and i < len(self.cad_parts):
                    acts.append(self.plotter.add_mesh(self.cad_parts[i]["mesh"], color="#9aa0a8", opacity=0.85,
                                                      pickable=False, reset_camera=False))
        self.actors["topology"] = acts
        self.plotter.render()

    def _fill_topology_menu(self):
        """Menü am Knopf „Topologie“ (ab v3.16.0): STL-Export und Nachrechnen gehören hierher, nicht in den Dialog."""
        m = self.topo_menu
        m.clear()
        m.addAction("Topologieoptimierung starten …", lambda: self.on_topology())
        has = getattr(self, "topology_result", None) is not None
        a = m.addAction("Form als STL speichern …", lambda: self.save_topology_stl())
        a.setEnabled(has)
        a = m.addAction("Form als STEP speichern (facettiert) …", lambda: self.save_topology_step())
        a.setEnabled(has)
        a = m.addAction("Form nachrechnen (als Bauteil übernehmen und rechnen)", lambda: self.adopt_topology_shape())
        a.setEnabled(has)
        a = m.addAction("Zwischenstand fortsetzen", lambda: self.topology_fortsetzen())
        a.setEnabled(getattr(self, "topology_zwischenstand", None) is not None)
        a = m.addAction("Zwischenstand leeren", lambda: self.topology_leeren())
        a.setEnabled(getattr(self, "topology_zwischenstand", None) is not None)
        a = m.addAction("Original-Modell wiederherstellen", lambda: self.restore_original_model())
        a.setEnabled(getattr(self, "_topology_backup", None) is not None)

    def _topology_tree_item(self, checked=None):
        """Eintrag „Topologie-Form“ im Modellbaum (anlegen; Haken setzen, ohne Signal)."""
        row = next((r for r in range(self.setup_model.rowCount())
                    if self.setup_model.item(r, 0) is not None and self.setup_model.item(r, 0).data() == "topology"), -1)
        if row < 0:
            it = QStandardItem("Topologie-Form (Kontrollrechnung) – Kontextmenü: nachrechnen, STL")
            it.setCheckable(True)
            it.setEditable(False)
            it.setData("topology")
            self.setup_model.appendRow(it)
        else:
            it = self.setup_model.item(row, 0)
        if checked is not None:
            self.setup_model.blockSignals(True)
            it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            self.setup_model.blockSignals(False)
            self.setup_tree.viewport().update()
        return it

    def set_topology_visible(self, on):
        """Topologie-Form zeigen (mit ihrer Legende) oder ausblenden (Modell/Ergebnis wie im Baum angehakt, Legende des
        Ergebnisses zurück). Bis v3.15.0 blieb die Form immer sichtbar."""
        if on:
            name = getattr(self, "_topology_field", None) or "Von-Mises max. (MPa)"
            self.show_topology_field(name)
            return
        for a in self.actors.pop("topology", []):
            self.plotter.remove_actor(a)
        for t in list(getattr(self.plotter, "scalar_bars", {}).keys()):
            if t.startswith("Topologie:"):
                self.plotter.remove_scalar_bar(t, render=False)
        for bar in getattr(self.plotter, "scalar_bars", {}).values():
            bar.SetVisibility(True)
        checked = {self.setup_model.item(r, 0).data(): self.setup_model.item(r, 0).checkState() == Qt.Checked
                   for r in range(self.setup_model.rowCount()) if self.setup_model.item(r, 0) is not None}
        for key in ("voxel", "results", "path"):
            vis = checked.get(key, True) and (key != "voxel" or self.tabs.currentIndex() == 0)   # Voxel nur im Setup
            for a in self.actors.get(key, []):
                a.SetVisibility(vis)
        self._apply_cad_visibility()                         # Bauteile: Haken je Bauteil im Baum
        for a in self.actors.get("warnings", []):            # Hinweise zum Ergebnis (nur Auswertung)
            a.SetVisibility(self.tabs.currentIndex() == 1)
        if getattr(self, "topology_result", None) is not None:
            self._topology_tree_item(False)
        if self.actors.get("results"):
            self._refresh_result_overlays()
        self.plotter.render()

    def _topology_export_flaeche(self, umfang=None):
        """Fläche für STL/STEP. Baugruppe mit festen Teilen (TO3): umfang „vereinigt“ (Form + feste Teile) oder
        „optimiert“ (nur das optimierte Teil); None → nachfragen. Rückgabe (Fläche im Gitterrahmen, umfang) oder None."""
        out = self.topology_result
        surf = out["surface"]
        fest = [i for i, r_ in enumerate((out.get("baugruppe") or {}).get("rollen", [])) if r_ == "fest"
                and i < len(self.cad_parts)]
        if not fest:
            return surf, "optimiert"
        if umfang is None:
            box = QMessageBox(self)
            box.setWindowTitle("Export")
            box.setText("Was soll exportiert werden?")
            b_v = box.addButton("Vereinigt (Form + feste Bauteile)", QMessageBox.AcceptRole)
            b_o = box.addButton("Nur das optimierte Teil", QMessageBox.AcceptRole)
            box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.exec()
            umfang = "vereinigt" if box.clickedButton() is b_v else ("optimiert" if box.clickedButton() is b_o else None)
            if umfang is None:
                return None
        if umfang == "vereinigt":
            import pyvista as pv
            teile = [surf.copy()] + [self.cad_parts[i]["mesh"].extract_surface().triangulate() for i in fest]
            for t_ in teile:
                t_.clear_data()
            surf = pv.merge(teile).extract_surface().triangulate()
        return surf, umfang

    def save_topology_stl(self, path=None, umfang=None):
        out = getattr(self, "topology_result", None)
        if out is None:
            return None
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Form als STL speichern", "topologie.stl", "STL (*.stl)")
        if path:
            wahl = self._topology_export_flaeche(umfang)
            if wahl is None:
                return None
            surf = wahl[0]
            R_ = self._grid_R()
            if not GF.ist_einheit(R_):                       # Form liegt im Rahmen → zurück ins CAD-System (Rᵀ)
                surf = surf.copy()
                surf.points = GF.vek_ins_modell(np.asarray(surf.points, dtype=float), R_)
            surf.save(path)
            self.statusBar().showMessage(f"Form gespeichert: {path}")
        return path or None

    def topologie_form_exportieren(self, path=None):
        """UB2 (N147): Form der Topologieoptimierung exportieren – Dateityp STEP (facettiert) oder STL nach dem Dateinamen;
        gleicher Weg wie im Pfeilmenü des Knopfs „Topologie“. Rückgabe: Pfad oder None."""
        if getattr(self, "topology_result", None) is None:
            return None
        if path is None:
            base = os.path.splitext(self.project_file or self.cad_path or "topologie")[0] + "_form.step"
            path, filt = QFileDialog.getSaveFileName(self, "Form exportieren (STEP facettiert oder STL)", base,
                                                     "STEP Dateien (*.step *.stp);;STL Dateien (*.stl)")
            if path and not os.path.splitext(path)[1]:
                path += ".stl" if "stl" in str(filt).lower() else ".step"
        if not path:
            return None
        if path.lower().endswith(".stl"):
            return self.save_topology_stl(path)
        return self.save_topology_step(path)

    def save_topology_step(self, path=None, umfang=None):
        """Topologie-Form als STEP-Volumenkörper. Grenze: facettiert (jede Dreiecksfläche eine Ebene), keine Regelgeometrie."""
        out = getattr(self, "topology_result", None)
        if out is None:
            return None
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Form als STEP speichern (facettiert)", "topologie.step",
                                                  "STEP Dateien (*.step *.stp)")
        if not path:
            return None
        wahl = self._topology_export_flaeche(umfang)
        if wahl is None:
            return None
        surf = wahl[0]
        n = int(surf.n_cells)
        if n > 150_000 and QMessageBox.question(
                self, "Form als STEP",
                f"Die Form hat {n} Dreiecke; das Umwandeln in einen STEP-Körper dauert dann mehrere Minuten und die "
                "Datei wird sehr groß (jede Facette eine eigene Fläche).\n\nFortfahren?") != QMessageBox.Yes:
            return None
        R_ = self._grid_R()
        if not GF.ist_einheit(R_):                           # Form liegt im Rahmen → zurück ins CAD-System (Rᵀ)
            surf = surf.copy()
            surf.points = GF.vek_ins_modell(np.asarray(surf.points, dtype=float), R_)
        from src.geometry.importer import export_step_mesh
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.statusBar().showMessage(f"Form wird in einen STEP-Körper umgewandelt ({n} Dreiecke) …")
        QApplication.processEvents()
        try:
            info = export_step_mesh(surf, path)
        except Exception as e:                               # noqa: BLE001 – UB2: nie den Python-Fehlertext zeigen
            QApplication.restoreOverrideCursor()
            self._export_fehler("STEP", e, [surf])
            return None
        QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"Form als STEP gespeichert: {path} ({info['dreiecke']} Facetten, "
                                     f"Volumen {info['volumen']:.4g} mm³; facettierter Körper, keine Regelgeometrie)")
        return path

    def _modell_diagonale(self):
        """Diagonale der Hüllbox aller Bauteile (mm); ohne Bauteile 100."""
        if not self.cad_parts:
            return 100.0
        b = np.array([np.asarray(p["mesh"].bounds, dtype=float).reshape(3, 2) for p in self.cad_parts])
        return float(np.linalg.norm(b[:, :, 1].max(axis=0) - b[:, :, 0].min(axis=0)))

    @geometrieschritt("Topologie-Form übernommen")                   # U2: ein Schritt in „Rückgängig“
    def adopt_topology_shape(self, solve=True):
        """„Form nachrechnen“ (v3.15.1, Wunsch Nutzer): Topologie-Form als Bauteil übernehmen – gleiche Lager, Lasten,
        Lastfälle und Werkstoff –, neu vernetzen und normal lösen. Das Original bleibt gemerkt
        (restore_original_model). Die Flächen der Form sind nicht wählbar (Randbedingungen gelten weiter)."""
        out = getattr(self, "topology_result", None)
        if out is None or not out["surface"].n_points:
            return None
        surf = out["surface"].copy()
        surf.clear_data()
        if getattr(self, "_topology_backup", None) is None:
            self._topology_backup = {"cad_parts": list(self.cad_parts), "part_materials": dict(self.part_materials),
                                     "contacts": [dict(c) for c in self.contacts]}
            # Fläche darf schrumpfen (v4.2.16): Lager/Lasten nur auf dem Teil der Fläche, der auf der Form liegt (wie in
            # der Kontrollrechnung, topopt.form_faelle), volle Last; beim Wiederherstellen zurück auf die ganze Fläche
            form = {b.get("key"): b for c_ in out.get("cases") or [] for b in c_ if b.get("face_mesh_voll") is not None}
            fl = []
            for b in self.bcs:
                f_ = form.get(b.get("key"))
                if f_ is not None and b.get("schrumpfen"):
                    fl.append((b, b["face_mesh"]))
                    b.update(face_mesh=f_["face_mesh"], flaeche_voll=f_["flaeche_voll"], face_mesh_voll=f_["face_mesh_voll"])
            self._topology_backup["flaechen"] = fl
        self.set_topology_visible(False)
        bk = self._topology_backup
        bg = out.get("baugruppe") or {}
        feste_i = [i for i in bg.get("feste_teile") or [] if 0 <= i < len(bk["cad_parts"])]
        form_name = "Topologie-Form (Kontextmenü: Original wiederherstellen)"
        if not feste_i:                                      # ein Bauteil wie bisher (Werkstoff von Teil 0)
            mat0 = bk["part_materials"].get(0)
            self.part_materials = {0: mat0} if mat0 else {}
            self.contacts = []
            neue_teile = [{"name": form_name, "shape": None, "mesh": surf, "topology": True}]
        else:
            # Baugruppe (TO5, TO3-Rest „Form übernehmen verliert feste Teile“): Form = Teil 0 mit dem Werkstoff des
            # Bauraums, feste Teile 1… unverändert (CAD, Werkstoff), Verbund Form–festes Teil wie in der Kontrollrechnung
            # (topopt.kontakte_form); Lager/Lasten auf den neuen Teilnummern (form_abbild), Original im Backup
            from src.physics import topopt as T
            from src.physics.solver import get_voxel_spacing
            from src.physics.contact import DEFAULT_CLOSE_GAP
            abbild = {int(k): int(v) for k, v in (bg.get("form_abbild") or {}).items()}
            rollen = list(bg.get("rollen") or [])
            bau = [i for i, r in enumerate(rollen) if r == T.ROLLE_OPT]
            mat_bau = bk["part_materials"].get(bau[0]) if bau else None
            self.part_materials = {0: mat_bau} if mat_bau else {}
            for k, i in enumerate(feste_i, start=1):
                if bk["part_materials"].get(i):
                    self.part_materials[k] = bk["part_materials"][i]
            vox_o = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
            such = (float(np.linalg.norm(get_voxel_spacing(vox_o))) if vox_o is not None else
                    float(self.pitch or 1.0) * 3 ** 0.5)
            self.contacts = [dict(c, mu=0.2, search=round(such, 4), close_gap=DEFAULT_CLOSE_GAP)
                             for c in T.kontakte_form(len(feste_i), [such / 3 ** 0.5] * 3)]
            if "bc_teile" not in bk:                         # Teilnummern der Randbedingungen merken (je Schlüssel), umnummern
                bk["bc_teile"] = {b.get("key"): (b.get("part_idx"), b.get("face_entries")) for b in self.bcs if b.get("key")}
                for b in self.bcs:
                    try:
                        b2 = T.bcs_umnummern([b], abbild)[0]
                    except ValueError:                       # Randbedingung auf einem Sperrbereich (Topologie lehnt das ab)
                        continue
                    if b.get("part_idx") is not None:
                        b["part_idx"] = b2["part_idx"]
                    if b.get("face_entries"):
                        b["face_entries"] = b2["face_entries"]
            neue_teile = ([{"name": form_name, "shape": None, "mesh": surf, "topology": True}]
                          + [dict(bk["cad_parts"][i]) for i in feste_i])
        self._replace_parts(neue_teile)
        self._refresh_contact_items()                        # Baum zeigt die Kontakte der Form (U2: Anzeige passt zu den Daten)
        self.on_voxelize()
        self.statusBar().showMessage("Topologie-Form übernommen – wird gerechnet. Original: Kontextmenü am Bauteil.")
        if solve:
            self.on_solve()
        return True

    @geometrieschritt("Original-Modell wiederhergestellt")          # U2: ein Schritt in „Rückgängig“
    def restore_original_model(self, solve=False):
        """Original-Bauteile nach „Form nachrechnen“ zurückholen (neu vernetzt; Ergebnis der Form bleibt bis zum
        nächsten Lösen sichtbar)."""
        bk = getattr(self, "_topology_backup", None)
        if bk is None:
            return None
        self._replace_parts(bk["cad_parts"])
        bt = bk.get("bc_teile") or {}                        # Baugruppe (TO5): Teilnummern der Randbedingungen zurück
        for b in self.bcs:
            pi, fe = bt.get(b.get("key"), (None, None))
            if pi is not None:
                b["part_idx"] = pi
            if fe:
                b["face_entries"] = fe
        for b, fm in bk.get("flaechen", []):                 # schrumpfende Flächen wieder ganz (v4.2.16)
            b["face_mesh"] = fm
            for k_ in ("flaeche_voll", "face_mesh_voll", "_bc_voll"):
                b.pop(k_, None)
        self.part_materials = dict(bk["part_materials"])
        self.contacts = [dict(c) for c in bk["contacts"]]
        self._refresh_contact_items()
        self._topology_backup = None
        self.on_voxelize()
        self.statusBar().showMessage("Original-Modell wiederhergestellt – bitte neu rechnen.")
        if solve:
            self.on_solve()
        return True
