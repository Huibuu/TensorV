"""Randbedingungen des Hauptfensters (N3, A4): Kräfte und Lager anlegen, Widget-Fabriken der Eingabeformulare,
Lastpfeil-Vorschau, Baum-Kontextmenü, Hervorheben, Löschen, Schwerkraft und die Auswahl im Baum. Wörtlich aus `main.py`
verschoben; die Klasse wird in `MainWindow` eingemischt."""
import numpy as np
import pyvista as pv

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox, QWidget)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer

from src import units as UN
from src.bc_arten import ALTE_ARTEN_FERNPUNKT, Art, TEXTE as ART_TEXTE, art_aus_text
from src.geometry.importer import face_to_polydata
from src.ui.input_check import GRUPPE_NULL_TEXT, parse_number
from src.fenster.modellbaum import kontakt_nummer
from src import lastrichtung as LR
from src.fenster.richtung_widget import RichtungEingabe
from src.fenster.hilfen import (CYL_LOCK_DEFAULT, EXTRA_BC_KEYS, FORCE_ART, FORCE_EDGE_IDX, FORCE_POINT_IDX, FORCE_POINT_LIKE_IDX,
                                FORCE_RICHTUNG_IDX, FORCE_TYPES, FORCE_VECTOR_IDX, MATERIAL_DB, SUPPORT_BED_IDX, SUPPORT_CYL_IDX,
                                SUPPORT_FERNPUNKT_IDX, SUPPORT_TYPES, bc_tooltip, fernpunkt_kurztext,
                                _VEKTOR_PRAEFIX, _anz_zahl,
                                _eingabe_text, apply_support_tooltips, bc_display_text, bc_tree_label, face_hash,
                                fuelle_typ_combo)
from src.fenster.lastart_auswahl import LastartAuswahl


def zeile_zeigen(layout, widget, an):
    """Zeile eines QFormLayout samt Beschriftung ein-/ausblenden (UX1, U60: keine Beschriftung ohne Feld)."""
    if layout.getWidgetPosition(widget)[0] >= 0:
        layout.setRowVisible(widget, bool(an))
    else:
        widget.setVisible(bool(an))


class RandbedingungenMixin:
    # ------------------------------------------------------------------ Schwerkraft als Last (ohne Flächenwahl)
    def _gravity_text(self):
        def f(e):
            try:
                return f"{parse_number(e.text()):g}".replace(".", ",")
            except ValueError:
                return e.text()
        return f"Schwerkraft  g = ({f(self.grav_x)}; {f(self.grav_y)}; {f(self.grav_z)}) m/s²"

    def _gravity_row(self):
        for row in range(self.setup_model.rowCount()):
            it = self.setup_model.item(row)
            if it is not None and it.data() == "gravity":
                return row
        return -1

    def _sync_gravity_item(self):
        """Eintrag „Schwerkraft“ im Modellbaum passend zu gravity_checkbox / grav_x/y/z."""
        if not hasattr(self, "setup_model"):
            return
        row = self._gravity_row()
        on = self.gravity_checkbox.isChecked()
        if on and row < 0:
            it = QStandardItem(self._gravity_text())
            it.setEditable(False)
            it.setData("gravity")
            self.setup_model.appendRow(it)
        elif on:
            it = self.setup_model.item(row)
            t = self._gravity_text()
            if it.text() != t:
                it.setText(t)
        elif row >= 0:
            self.setup_model.removeRow(row)

    def _on_gravity_changed(self):
        """Schwerkraft an/aus oder Richtung geändert: Baumeintrag, Hinweis „Ergebnis veraltet“, Lastfall-Spalten."""
        self._sync_gravity_item()
        self._mark_results_stale("Schwerkraft geändert")
        self._sync_load_case_columns()

    def on_add_gravity(self):
        """Kachel „Schwerkraft“: wirkt auf das ganze Modell – keine Fläche nötig."""
        if not self.cad_parts:
            QMessageBox.warning(self, "Warnung", "Bitte importiere zuerst ein CAD-Modell!")
            return
        self.gravity_checkbox.setChecked(True)
        self._sync_gravity_item()
        row = self._gravity_row()
        if row >= 0:
            self.setup_tree.setCurrentIndex(self.setup_model.index(row, 0))
        self.statusBar().showMessage("Schwerkraft hinzugefügt (wirkt auf das ganze Modell) – Richtung im Eigenschaftsfeld.")

    def _show_gravity_properties(self):
        lbl = QLabel("Eigengewicht des ganzen Modells (Dichte aus dem Werkstoff). Keine Flächenwahl nötig.")
        lbl.setWordWrap(True)
        self.prop_layout.addRow(lbl)
        edits = []
        row = QHBoxLayout()
        for name, src in (("X:", self.grav_x), ("Y:", self.grav_y), ("Z:", self.grav_z)):
            e = QLineEdit(src.text())
            e.setMaximumWidth(70)
            e.editingFinished.connect(lambda e=e, src=src: src.setText(e.text().replace(",", ".")))
            row.addWidget(QLabel(name))
            row.addWidget(e)
            edits.append(e)
        w = QWidget()
        w.setLayout(row)
        self.prop_layout.addRow("g (m/s²):", w)
        presets = QHBoxLayout()
        for text, vec in (("−Z", ("0", "0", "-9.81")), ("−Y", ("0", "-9.81", "0")), ("−X", ("-9.81", "0", "0"))):
            b = QPushButton(f"9,81 nach {text}")

            def apply(_=False, vec=vec):
                for e, src, v in zip(edits, (self.grav_x, self.grav_y, self.grav_z), vec):
                    src.setText(v)
                    e.setText(v)
            b.clicked.connect(apply)
            presets.addWidget(b)
        pw = QWidget()
        pw.setLayout(presets)
        self.prop_layout.addRow("Richtung:", pw)
        rm = QPushButton("Schwerkraft entfernen")
        rm.clicked.connect(lambda *_: self.gravity_checkbox.setChecked(False))
        self.prop_layout.addRow(rm)

    def _flaechenmenue(self, pos=None, wahl=None):
        """U8: Kontextmenü an der Maus für die soeben gewählte Fläche. Strg+Rechtsklick (Mehrfachauswahl) und Esc zeigen
        bzw. wählen nichts weiter; die Auswahl bleibt in jedem Fall stehen."""
        if not self.selected_faces or self.tabs.currentIndex() != 0:
            return None
        from PySide6.QtGui import QCursor
        menu = QMenu(self)
        a_lager = menu.addAction("Lager hier …")
        a_kraft = menu.addAction("Kraft hier …")
        a_druck = menu.addAction("Druck hier …")
        a_waerme = menu.addAction("Wärme hier …")
        a_kontakt = menu.addAction("Kontaktfläche …")
        a_netz = menu.addAction("Netz hier feiner …")
        menu.addSeparator()
        menu.addAction("Nur auswählen")
        aktionen = {a_lager: self.on_apply_support,
                    a_kraft: lambda: self._lastart_dialog(0),
                    a_druck: lambda: self._lastart_dialog(2), a_waerme: lambda: self.on_apply_waerme(0),
                    a_kontakt: self._kontaktflaeche_hier, a_netz: self._netz_hier_feiner}
        if wahl is not None:                                 # ohne Popup (Tests): Eintrag nach Text wählen
            act = next((a for a in menu.actions() if a.text() == wahl), None)
            if act in aktionen:
                aktionen[act]()
            return act
        for a_, f_ in aktionen.items():                      # nicht blockierend: die Auswahl läuft weiter, das Menü schwebt
            a_.triggered.connect(lambda *_, f=f_: f())
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(pos if pos is not None else QCursor.pos())
        return None

    def _kontaktflaeche_hier(self):
        """UX1: Menüpunkt „Kontaktfläche“ – springt in den Reiter Werkstoffe & Kontakte, wo die Kontaktflächen gewählt werden."""
        self.set_reiter(1)
        self.statusBar().showMessage("Kontakte: Kontakt wählen, dann „Flächen hinzufügen“ – die zuletzt gewählten Flächen "
                                     "bleiben markiert.")

    def _netz_hier_feiner(self):
        """UX1: Menüpunkt „Netz hier feiner“ – Exact: erweiterte Netzeinstellungen mit den gewählten Flächen; Rapid: Hinweis."""
        if self.modus == "praezise":
            self.on_praezise_einstellungen(erweitert=True)
        else:
            self.statusBar().showMessage("Ein feineres Netz nur an dieser Stelle gibt es im Modus Exact; im Modus Rapid "
                                         "gilt die Voxelfeinheit für das ganze Modell (Reiter Netz & Modus).")

    def _lastart_dialog(self, idx):
        """Lastdialog mit vorgewählter Lastart (0 Kraft Normal, 2 Druck)."""
        self._lastart_vorwahl = idx
        self.on_apply_force()

    # ------------------------------------------------------------------ Zusatzfelder Zylinderlager / Remote-Kraft (v3.10.0)
    @staticmethod
    def _cyl_lock_widget(current=None):
        """Drei Häkchen radial / tangential / axial. Rückgabe (Widget, Lesefunktion -> Liste)."""
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        cur = set(current if current is not None else CYL_LOCK_DEFAULT)
        boxes = {}
        for k, txt in (("radial", "radial"), ("tangential", "tangential (Drehung)"), ("axial", "axial")):
            cb = QCheckBox(txt)
            cb.setChecked(k in cur)
            lay.addWidget(cb)
            boxes[k] = cb
        w.setToolTip("Gesperrte Richtungen in Zylinderkoordinaten der gewählten Fläche (Bohrung, Welle).\n"
                     "Die Achse wird aus der Fläche bestimmt. Welle im Lager: radial + axial (dreht frei).")
        return w, (lambda: [k for k, cb in boxes.items() if cb.isChecked()])

    @staticmethod
    def _anbindung_combo(current=None):
        """Anbindung der Fläche an den Fernpunkt (Lager und Last): starr oder nachgiebig; Daten „starr“ / „nachgiebig“."""
        anb = QComboBox()
        anb.addItem("starr (Fläche bleibt eben)", "starr")
        anb.addItem("nachgiebig (Fläche verformt sich, folgt dem Punkt im Mittel)", "nachgiebig")
        anb.setCurrentIndex(1 if current == "nachgiebig" else 0)
        anb.setToolTip("Starr: die Fläche bewegt sich als starre Platte mit dem Punkt (versteift die Fläche, Spannungsspitze am "
                       "Flächenrand).\nNachgiebig: die Fläche darf sich verformen, nur ihre mittlere Bewegung folgt dem Punkt "
                       "(kein Versteifen,\nrealistischer, wenn das Gegenstück weich ist oder die Fläche groß).")
        return anb

    @staticmethod
    def _fernpunkt_widget(current=None, fenster=None, dialog=None, flaechen=None):
        """Fernpunkt / Gelenk (RP1, Doku 59 N20; LG2 ): oben drei Vorlagen – „Kugelgelenk“ (Punkt gesperrt, Drehungen
        frei), „Scharnier um Achse“ (Achse aus Bohrung/Zylinder, Kante, zwei Punkten oder x/y/z) und „frei wählen“ (sechs Richtungen
        einzeln gesperrt/frei/Wert; Verschiebung in der Längeneinheit, Drehung in Grad). Punkt leer = Flächenschwerpunkt.
        `fenster`/`dialog`: für das Anklicken der Achse im 3D-Bild; `flaechen`: die gewählten Flächen (Vorbelegung der Achse).
        Rückgabe (Widget, Lesefunktion -> {"rp_gesperrt", ggf. "rp_wert" (mm, rad), "hinge_point" (mm), "rp_achsen" bzw.
        "rp_achse_aus", "rp_kopplung"}, ValueError mit Text bei unvollständiger/ungültiger Eingabe)."""
        from PySide6.QtWidgets import QGridLayout
        from src.bc_arten import achsen_aus_richtung, ACHSE_AUS_ZYLINDER
        cur = current or {}
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        KUGEL, SCHARNIER = [True, True, True, False, False, False], [True, True, True, False, True, True]
        gesp = list(cur.get("rp_gesperrt") or [True] * 6)
        wert = list(cur.get("rp_wert") or [0.0] * 6)
        ohne_wert = not any(abs(float(x or 0.0)) > 0.0 for x in wert)
        eigene_achsen = bool(cur.get("rp_achse_aus")) or (
            cur.get("rp_achsen") is not None and float(np.abs(np.asarray(cur["rp_achsen"], dtype=float) - np.eye(3)).max()) > 1e-9)
        z_ = 0
        vorl = QComboBox()
        vorl.addItem("Kugelgelenk – Punkt fest, Drehung frei", "kugel")
        vorl.addItem("Scharnier um Achse – nur die Drehung um die Achse frei", "scharnier")
        vorl.addItem("frei wählen – sechs Richtungen einzeln", "frei")
        vorl.setItemData(0, "Kugelgelenk:\n     ●      der Punkt ist festgehalten,\n    ╱ ╲     das Bauteil dreht sich um ihn in alle "
                            "Richtungen.\nDas Gelenk überträgt Kraft, aber kein Moment.", Qt.ToolTipRole)
        vorl.setItemData(1, "Scharnier (Bolzen in einer Bohrung):\n     ═●═    der Punkt ist festgehalten,\n            gedreht wird nur um "
                            "die Achse.\nAchse: Bohrung/Zylinderfläche, gerade Kante, zwei Punkte oder x, y, z.", Qt.ToolTipRole)
        vorl.setItemData(2, "Jede der sechs Richtungen einzeln: gesperrt (mit Wert, 0 = fest) oder frei.\nAlle sechs gesperrt = "
                            "Einspannung über eine starre Fläche.", Qt.ToolTipRole)
        if ohne_wert and gesp == KUGEL:
            vorl.setCurrentIndex(0)
        elif ohne_wert and gesp == SCHARNIER:
            vorl.setCurrentIndex(1)
        else:
            vorl.setCurrentIndex(2)
        erkl = QLabel("")
        erkl.setWordWrap(True)
        erkl.setStyleSheet("color: #909090;")
        g.addWidget(QLabel("Vorlage:"), z_, 0)
        g.addWidget(vorl, z_, 1, 1, 3)
        z_ += 1
        g.addWidget(erkl, z_, 0, 1, 4)
        z_ += 1
        pt = cur.get("hinge_point")
        pe = []
        for i in range(3):
            e = QLineEdit(_eingabe_text(pt[i], "L", True) if pt is not None else "")
            e.setPlaceholderText("Schwerpunkt")
            pe.append(e)
        g.addWidget(QLabel(f"Punkt ({UN.einheit('L')}):"), z_, 0)
        for i in range(3):
            g.addWidget(pe[i], z_, i + 1)
        z_ += 1
        # Achse (nur Scharnier): aus der Bohrung oder Richtung angeben (Kante, zwei Punkte, x/y/z)
        def _fl():                                           # BF2: `flaechen` darf eine Funktion sein (Auswahl ändert sich bei offenem Fenster)
            return list((flaechen() if callable(flaechen) else flaechen) or [])

        def _zyl():
            return any(str(f["face"].geom_type).split(".")[-1].upper() == "CYLINDER" for f in _fl() if "face" in f)
        achse_art = QComboBox()
        achse_art.addItem("Achse der gewählten Bohrung / Zylinderfläche", ACHSE_AUS_ZYLINDER)
        achse_art.addItem("Richtung angeben (Kante, zwei Punkte oder x, y, z)", "richtung")
        richt = RichtungEingabe(fenster, dialog)
        achse_lbl = QLabel("Achse:")
        achse_hinw = QLabel("Die gewählte Fläche ist keine Bohrung/kein Zylinder – bitte „Richtung angeben“ wählen.")
        achse_hinw.setWordWrap(True)
        achse_hinw.setStyleSheet("color: #c07000;")
        if cur.get("rp_achsen") is not None and eigene_achsen and not cur.get("rp_achse_aus"):
            achse_art.setCurrentIndex(1)
            richt.setze({"modus": LR.MODUS_KOMPONENTEN, "richtung": [float(c) for c in cur["rp_achsen"][0]]})
        elif cur.get("rp_achse_aus") or _zyl() or not _fl():
            achse_art.setCurrentIndex(0)
        else:
            achse_art.setCurrentIndex(1)
        g.addWidget(achse_lbl, z_, 0)
        g.addWidget(achse_art, z_, 1, 1, 3)
        z_ += 1
        g.addWidget(richt, z_, 0, 1, 4)
        z_ += 1
        g.addWidget(achse_hinw, z_, 0, 1, 4)
        z_ += 1
        # sechs Richtungen (nur „frei wählen“)
        namen = ("Verschiebung x", "Verschiebung y", "Verschiebung z", "Drehung um x", "Drehung um y", "Drehung um z")
        if eigene_achsen:
            namen = ("Verschiebung in Richtung 1", "Verschiebung in Richtung 2", "Verschiebung in Richtung 3",
                     "Drehung um Richtung 1 (Achse)", "Drehung um Richtung 2", "Drehung um Richtung 3")
        boxes, edits, richtungs_zeilen = [], [], []
        for i, nm in enumerate(namen):
            cb = QCheckBox(nm + " gesperrt")
            cb.setChecked(bool(gesp[i]))
            v = float(wert[i] or 0.0)
            txt = _eingabe_text(v, "L", True) if i < 3 else f"{np.degrees(v):g}"
            e = QLineEdit(txt)
            e.setToolTip("Vorgegebener Wert der gesperrten Richtung (0 = festgehalten)." if i < 3 else
                         "Vorgegebene Drehung der gesperrten Richtung in Grad (0 = festgehalten).")
            e.setEnabled(cb.isChecked())
            cb.toggled.connect(e.setEnabled)
            lbl_u = QLabel(UN.einheit("L") if i < 3 else "°")
            g.addWidget(cb, z_, 0, 1, 2)
            g.addWidget(e, z_, 2)
            g.addWidget(lbl_u, z_, 3)
            richtungs_zeilen.append((cb, e, lbl_u))
            boxes.append(cb)
            edits.append(e)
            z_ += 1
        anb = RandbedingungenMixin._anbindung_combo(cur.get("rp_kopplung"))
        g.addWidget(QLabel("Anbindung:"), z_, 0)
        g.addWidget(anb, z_, 1, 1, 3)

        def zeigen(*_):
            v_ = vorl.currentData()
            erkl.setText({"kugel": "Der Punkt ist festgehalten, das Bauteil darf sich um ihn in alle Richtungen drehen.",
                          "scharnier": "Der Punkt ist festgehalten, gedreht werden darf nur um die Achse (z. B. Bolzen in einer Bohrung).",
                          "frei": "Jede Richtung einzeln: gesperrt (Wert, 0 = fest) oder frei. Alle sechs gesperrt = Einspannung."}[v_])
            sch = v_ == "scharnier"
            for x in (achse_lbl, achse_art):
                x.setVisible(sch)
            richt.setVisible(sch and achse_art.currentData() == "richtung")
            achse_hinw.setVisible(sch and achse_art.currentData() == ACHSE_AUS_ZYLINDER and not _zyl() and bool(_fl()))
            for cb_, e_, u_ in richtungs_zeilen:
                cb_.setVisible(v_ == "frei")
                e_.setVisible(v_ == "frei")
                u_.setVisible(v_ == "frei")

        def vorlage_gewaehlt(*_):
            v_ = vorl.currentData()
            if v_ in ("kugel", "scharnier"):                  # Vorlage setzt die sechs Richtungen
                for cb_, s_ in zip(boxes, KUGEL if v_ == "kugel" else SCHARNIER):
                    cb_.setChecked(s_)
                for i_, e_ in enumerate(edits):
                    e_.setText("0")
            zeigen()
        vorl.currentIndexChanged.connect(vorlage_gewaehlt)
        achse_art.currentIndexChanged.connect(zeigen)
        zeigen()

        def flaechen_neu():
            """BF2: die Auswahl im 3D-Bild hat sich geändert – Bohrung/Zylinder erkannt → Achse aus der Bohrung vorbelegen."""
            if cur.get("rp_achsen") is None and not cur.get("rp_achse_aus"):
                achse_art.setCurrentIndex(0 if (_zyl() or not _fl()) else 1)
            zeigen()
        w.rp_flaechen_neu = flaechen_neu
        w.setObjectName("fernpunkt_eingabe")
        w.rp_punkt, w.rp_boxes, w.rp_edits, w.rp_anbindung = pe, boxes, edits, anb      # für Tests (Bedienung wie ein Nutzer)
        w.rp_vorlage, w.rp_achse_art, w.rp_richtung = vorl, achse_art, richt
        w.setToolTip("Die Fläche wird an den Punkt gekoppelt. Vorlagen: Kugelgelenk (Drehung frei), Scharnier um Achse (nur die\n"
                     "Drehung um die Achse frei), frei wählen (je Richtung gesperrt mit Wert oder frei).\n"
                     "Alle sechs gesperrt = Einspannung; ohne Häkchen = frei (dort überträgt das Lager weder Kraft noch Moment).")

        def read():
            out = {}
            txt = [e.text().strip() for e in pe]
            if any(txt):
                if not all(txt):
                    raise ValueError("Fernpunkt: Punkt vollständig (x, y, z) oder gar nicht angeben.")
                out["hinge_point"] = [UN.zahl_lesen(t, "L") for t in txt]
            v_ = vorl.currentData()
            if v_ == "kugel":
                out["rp_gesperrt"] = list(KUGEL)
            elif v_ == "scharnier":
                out["rp_gesperrt"] = list(SCHARNIER)
                if achse_art.currentData() == ACHSE_AUS_ZYLINDER:
                    out["rp_achse_aus"] = ACHSE_AUS_ZYLINDER
                else:
                    try:
                        r_, _kw = richt.richtung()
                        out["rp_achsen"] = achsen_aus_richtung(r_, 0).tolist()
                    except ValueError as e_:
                        raise ValueError("Fernpunkt: Achse – " + str(e_)) from None
            else:
                gs = [cb.isChecked() for cb in boxes]
                if not any(gs):
                    raise ValueError("Fernpunkt: mindestens eine Richtung sperren – sonst hält das Lager nichts.")
                vs = []
                for i, e in enumerate(edits):
                    t = e.text().strip()
                    if not gs[i] or not t:
                        vs.append(0.0)
                    elif i < 3:
                        vs.append(float(UN.zahl_lesen(t, "L")))
                    else:
                        vs.append(float(np.radians(float(t.replace(",", ".")))))
                out["rp_gesperrt"] = gs
                if any(vs):
                    out["rp_wert"] = vs
                if cur.get("rp_achse_aus"):                       # eigene Achsen bleiben beim Bearbeiten erhalten
                    out["rp_achse_aus"] = cur["rp_achse_aus"]
                elif eigene_achsen:
                    out["rp_achsen"] = [list(map(float, z)) for z in cur["rp_achsen"]]
            if anb.currentData() == "nachgiebig":
                out["rp_kopplung"] = "nachgiebig"
            return out
        return w, read

    @staticmethod
    def _bedding_widget(current=None, project_e=210000.0):
        """Elastische Bettung: Werkstoff des Gegenstücks + Dicke t → c = E/t (N/mm³); optional c direkt.
        Rückgabe (Widget, Lesefunktion -> dict mit bedding [+ bed_material, bed_thickness], ValueError mit Text, Prüffelder)."""
        from src.ui.input_check import parse_number, attach_check
        cur = current or {}
        w = QWidget()
        lay = QFormLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        us, ul, uc = UN.einheit("S"), UN.einheit("L"), UN.einheit("C")                  # F16: Einheiten der Anzeige
        mats = [(f"Projektwerkstoff (E = {_anz_zahl(float(project_e), 'S'):g} {us})", "Projektwerkstoff", float(project_e))]
        for cat, d in MATERIAL_DB.items():
            for name, v in d.items():
                mats.append((f"{cat}: {name} (E = {_anz_zahl(float(v['E']), 'S'):g} {us})", f"{cat}: {name}", float(v["E"])))
        combo = QComboBox()
        for lbl, _key, _e in mats:
            combo.addItem(lbl)
        combo.setToolTip("Werkstoff des nachgiebigen Gegenstücks (Gummi, Kunststoff, Platte …), auf dem das Bauteil aufliegt.")
        t_edit = QLineEdit(_eingabe_text(10, "L", True))
        t_edit.setToolTip(f"Dicke t des nachgiebigen Gegenstücks in {ul}. Bettungsziffer c = E / t ({uc}).")
        direct = QCheckBox("Bettungsziffer direkt eingeben")
        c_edit = QLineEdit(_eingabe_text(100, "C", True))
        c_edit.setToolTip(f"Bettungsziffer c in {uc}: Flächenpressung je {ul} Eindrückung (alle Richtungen).\n"
                          "Nachgiebiges Gegenstück statt starrer Wand – die Spannung an der Lagerkante bleibt endlich.")
        c_lbl = QLabel("")
        mat_lbl, t_lbl, c_in_lbl = QLabel("Gegenstück:"), QLabel(f"Dicke t ({ul}):"), QLabel(f"Bettung c ({uc}):")
        lay.addRow(mat_lbl, combo)
        lay.addRow(t_lbl, t_edit)
        lay.addRow("", c_lbl)
        lay.addRow(direct)
        lay.addRow(c_in_lbl, c_edit)
        v_t = attach_check(t_edit, "positiv", "Dicke t")
        v_c = attach_check(c_edit, "positiv", "Bettungsziffer c")
        if cur.get("bed_material") and cur.get("bed_thickness"):
            for i, (_l, key, _e) in enumerate(mats):
                if key == cur["bed_material"]:
                    combo.setCurrentIndex(i)
            t_edit.setText(_eingabe_text(float(cur['bed_thickness']), "L", True))
        elif cur.get("bedding"):                                   # altes Projekt: nur c gespeichert
            direct.setChecked(True)
            c_edit.setText(_eingabe_text(float(cur['bedding']), "C", True))

        def refresh(*_):
            d = direct.isChecked()
            for x in (mat_lbl, combo, t_lbl, t_edit):
                x.setEnabled(not d)
            c_in_lbl.setEnabled(d)
            c_edit.setEnabled(d)
            try:
                c = mats[combo.currentIndex()][2] / UN.intern(parse_number(t_edit.text()), "L")
                c_lbl.setText(f"c = E / t = {_anz_zahl(c, 'C'):.4g} {uc}")
            except (ValueError, ZeroDivisionError):
                c_lbl.setText("c = E / t = –")
        for sig in (combo.currentIndexChanged, direct.toggled, t_edit.textChanged):
            sig.connect(refresh)
        refresh()

        def read():
            if direct.isChecked():
                c = UN.intern(parse_number(c_edit.text()), "C")
                if c <= 0.0:
                    raise ValueError("Bettungsziffer c muss größer als 0 sein.")
                return {"bedding": c}
            t = UN.intern(parse_number(t_edit.text()), "L")
            if t <= 0.0:
                raise ValueError("Dicke t muss größer als 0 sein.")
            _l, key, e = mats[combo.currentIndex()]
            return {"bedding": e / t, "bed_material": key, "bed_thickness": t}
        w.setToolTip("Bettung c = E / t aus Werkstoff und Dicke des Gegenstücks – oder c direkt (Ausnahme).")
        fields = lambda: [(t_edit, "positiv", "Dicke t") if not direct.isChecked() else (c_edit, "positiv", "Bettungsziffer c")]  # noqa: E731
        return w, read, fields

    @staticmethod
    def _remote_widget(point=None, moment=None):
        """Kraftangriffspunkt (Länge) und Zusatzmoment. Übergabe und Rückgabe intern (mm, Nm), Felder in den gewählten
        Einheiten (F16). Rückgabe (Widget, Lesefunktion -> (Punkt, Moment))."""
        from PySide6.QtWidgets import QGridLayout
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        pe = [QLineEdit(_eingabe_text(v, "L", True)) for v in (point if point is not None else [0.0, 0.0, 0.0])]
        me = [QLineEdit(_eingabe_text(v, "M", True)) for v in (moment if moment is not None else [0.0, 0.0, 0.0])]
        g.addWidget(QLabel(f"Punkt ({UN.einheit('L')}):"), 0, 0)
        g.addWidget(QLabel(f"Moment ({UN.einheit('M')}):"), 1, 0)
        for i, e in enumerate(pe):
            g.addWidget(e, 0, i + 1)
        for i, e in enumerate(me):
            g.addWidget(e, 1, i + 1)
        w.setToolTip("Kraft (und Moment) greifen an diesem Punkt im Raum an und werden statisch gleichwertig auf die\n"
                     "gewählte Fläche verteilt (ohne die Fläche zu versteifen) – z. B. Kraft über einen Hebel.")
        w.punkt_felder = pe                                   # BF2: Vorbelegung aus der Auswahl und Vorschau-Kugel
        return w, (lambda: ([UN.zahl_lesen(e.text(), "L") for e in pe], [UN.zahl_lesen(e.text(), "M") for e in me]))

    def _point_load_extra(self, idx, faces=None):
        """Zusatzwerte für Punkt-/Kantenlast aus dem letzten Klickpunkt: {"load_point": P} bzw. {"load_edge": Punkte der
        nächstgelegenen Kante der ersten gewählten Fläche}."""
        pt = getattr(self, "_last_pick_point", None)
        faces = faces if faces is not None else (getattr(self, "selected_faces", None) or [])
        if pt is None or not faces:
            raise ValueError("Zuerst die Fläche per Rechtsklick an der Laststelle wählen.")
        if idx == FORCE_POINT_IDX:
            return {"load_point": [float(x) for x in self._pt_modell(pt)]}      # Pick im Rahmen → Modellsystem
        from build123d import Vector
        p = Vector(*pt)
        best, best_d = None, None
        for f in faces:
            for e in f["face"].edges():
                d = e.distance_to(p)
                if best_d is None or d < best_d:
                    best, best_d = e, d
        if best is None:
            raise ValueError("Die gewählte Fläche hat keine Kanten.")
        n = max(2, int(np.ceil(best.length / max(0.25 * float(self.pitch or 1.0), 1e-6))) + 1)
        P_ = [best.position_at(t) for t in np.linspace(0.0, 1.0, min(n, 2000))]
        return {"load_edge": [[float(x) for x in self._pt_modell([q.X, q.Y, q.Z])] for q in P_]}

    def _lastpfeil_vorschau(self, idx, betrag="", komp=("", "", "")):
        """U4: Pfeil der Last live im 3D-Fenster, solange der Lastdialog offen ist (Richtung und Vorzeichen sichtbar vor OK).
        Normalrichtungen: Last wirkt in die Fläche hinein (Betrag > 0), Vektoren im Modellsystem → Rahmen. Leere oder
        ungültige Eingabe: kein Pfeil. Der Pfeil ist nur Vorschau und gehört nicht zum Modell (nicht pickbar)."""
        import pyvista as pv
        self._lastpfeil_entfernen(render=False)
        faces = getattr(self, "selected_faces", None) or []
        if not faces or not self.cad_parts:
            return
        try:
            if idx in FORCE_VECTOR_IDX:
                if not any(str(t).strip() for t in komp):
                    return
                v = np.array([parse_number(t) if str(t).strip() else 0.0 for t in komp], dtype=float)
                v = self._grid_R() @ v
            else:
                b = parse_number(betrag) if str(betrag).strip() else 0.0
                n = faces[0]["face"].normal_at(faces[0]["face"].center())
                v = -np.array([n.X, n.Y, n.Z], dtype=float) * (1.0 if b >= 0 else -1.0) * (1.0 if b != 0 else 0.0)
        except (ValueError, TypeError):
            return
        nv = np.linalg.norm(v)
        if nv < 1e-12:
            return
        v = v / nv
        scale = self.cad_parts[0]["mesh"].length / 10.0
        center = np.mean([np.asarray(f["mesh"].center_of_mass()) for f in faces], axis=0)
        zug_ = False
        if idx in FORCE_VECTOR_IDX or idx in (0, 2):          # VK1: Kraft aus dem Bauteil heraus (Zug, negativer Druck) → Pfeil außen
            try:
                n_ = faces[0]["face"].normal_at(faces[0]["face"].center())
                zug_ = float(np.dot(v, [n_.X, n_.Y, n_.Z])) > 0.05
            except (KeyError, AttributeError, TypeError):
                zug_ = False
        arrow = pv.Arrow(start=tuple(center if zug_ else center - v * scale), direction=tuple(v), scale=scale)
        act = self.plotter.add_mesh(arrow, color="#e8590c", reset_camera=False, pickable=False)
        self._lastpfeil_act = act
        self.plotter.render()

    def _fernpunkt_kugel(self, punkt_modell=None, render=True):
        """BF2: Vorschau-Kugel am Fernpunkt (Punkt im Modellsystem; None = Kugel entfernen). Nur Vorschau, nicht pickbar."""
        act = getattr(self, "_fp_kugel_act", None)
        if act is not None:
            try:
                self.plotter.remove_actor(act)
            except Exception:  # noqa: BLE001 – Actor evtl. schon entfernt
                pass
            self._fp_kugel_act = None
        if punkt_modell is not None and self.cad_parts:
            p = np.asarray(self._pt_rahmen(punkt_modell), dtype=float)
            r = max(float(self.cad_parts[0]["mesh"].length) / 28.0, 1e-6)
            self._fp_kugel_act = self.plotter.add_mesh(pv.Sphere(radius=r, center=tuple(p)), color="#2b8a3e", reset_camera=False,
                                                       pickable=False)
        if render:
            self.plotter.render()

    @staticmethod
    def _achsen_text(v):
        """Richtung als Klartext: „+X“ bei fast achsparallel, sonst die drei Komponenten (UX1, U61)."""
        v = np.asarray(v, dtype=float)
        k = int(np.argmax(np.abs(v)))
        if abs(v[k]) > 0.98:
            return ("+" if v[k] > 0 else "−") + "XYZ"[k]
        return "(" + "; ".join(f"{c:+.2f}".replace(".", ",") for c in v) + ")"

    def _last_hinweis_text(self, idx, betrag=""):
        """Satz unter der Lastart im Lastdialog: Richtung (bei „Normal“-Arten aus der gewählten Fläche), Vorzeichen und was
        stattdessen für eine Last quer zur Fläche zu wählen ist (UX1, U61: „Kraft Normal“ wirkte als Zug in Balkenachse)."""
        faces = getattr(self, "selected_faces", None) or []
        if idx in (0, 2, 4):
            art = {0: "Kraft", 2: "Druck", 4: "Verschiebung"}[idx]
            text = f"{art} senkrecht zur Fläche, positiver Wert = in die Fläche hinein (Druck auf das Bauteil)."
            try:
                n = faces[0]["face"].normal_at(faces[0]["face"].center())
                nach_innen = -self._grid_R() @ np.array([n.X, n.Y, n.Z], dtype=float)
                text += f" Richtung hier: {self._achsen_text(nach_innen)}."
            except (IndexError, KeyError, AttributeError, TypeError):
                pass
            if idx == 0:
                text += " Für eine Last quer zur Fläche (Biegung): „Kraftkomponenten“ wählen."
            return text
        if idx in FORCE_POINT_LIKE_IDX:
            return ("Fernpunkt-Last: Kraft (X-, Y-, Z-Anteil im Modellsystem) und Moment greifen an einem Punkt an, z. B. Kraft über "
                    "einen Hebel; die Fläche ist an den Punkt gekoppelt (starr oder nachgiebig).")
        if idx in FORCE_VECTOR_IDX:
            return "Richtung und Betrag als X-, Y-, Z-Anteil im Modellsystem; der Pfeil im Bild zeigt die Richtung."
        return ""

    def _last_art_gemischt(self, bc_type):
        """Eine Fläche soll nicht zugleich Kraft und Verschiebung tragen (UX1, Nutzerbefund 02.11.: Verschiebung 0, 0, 1 und
        0, 0, −5 aus einer vergessenen Kraft). Gibt die Texte der schon vorhandenen Gegenart auf den gewählten Flächen zurück."""
        gegen = "displacement" if bc_type == "force" else "force"
        hashes = {f.get("hash") for f in (getattr(self, "selected_faces", None) or [])}
        return [str(bc.get("display") or bc.get("subtype") or gegen) for bc in getattr(self, "bcs", [])
                if bc.get("type") == gegen and hashes & set(bc.get("hashes") or [])]

    def _lastpfeil_entfernen(self, render=True):
        act = getattr(self, "_lastpfeil_act", None)
        if act is not None:
            try:
                self.plotter.remove_actor(act)
            except Exception:  # noqa: BLE001 – Actor evtl. schon entfernt
                pass
            self._lastpfeil_act = None
            if render:
                self.plotter.render()

    def on_apply_force(self):
        """Last anlegen als Bedienfenster (BF2): das Fenster öffnet zuerst, die Flächen werden danach (oder währenddessen) im
        3D-Bild gewählt; Pfeil-Vorschau live; „Anwenden“ legt an und lässt das Fenster für die nächste Fläche offen."""
        from PySide6.QtWidgets import QComboBox, QLineEdit, QHBoxLayout, QLabel, QWidget, QMessageBox
        dialog = self._bf_oeffnen("last", "Last definieren", breite=420)
        layout = dialog.form
        
        type_combo = QComboBox()
        fuelle_typ_combo(type_combo, FORCE_TYPES)              # F16: Anzeige mit gewählter Einheit, Schlüssel unverändert
        vorwahl = getattr(self, "_lastart_vorwahl", None)      # U8: Menü „Kraft hier / Druck hier“ wählt die Lastart vor
        self._lastart_vorwahl = None
        if vorwahl is not None:
            type_combo.setCurrentIndex(int(vorwahl))
        
        # U3: keine vorbelegten Zahlenwerte – leer bzw. zuletzt verwendeter Wert dieser Lastart
        last = getattr(self, "_last_load_values", None)
        if last is None:
            last = self._last_load_values = {}
        val_input = QLineEdit()
        val_input.setPlaceholderText("Wert eingeben")
        
        vec_layout = QHBoxLayout()
        val_x = QLineEdit(); val_y = QLineEdit(); val_z = QLineEdit()
        for _e in (val_x, val_y, val_z):
            _e.setPlaceholderText("0")
        vec_layout.addWidget(QLabel("X:")); vec_layout.addWidget(val_x)
        vec_layout.addWidget(QLabel("Y:")); vec_layout.addWidget(val_y)
        vec_layout.addWidget(QLabel("Z:")); vec_layout.addWidget(val_z)
        vec_widget = QWidget()
        vec_widget.setLayout(vec_layout)
        
        remote_w, remote_read = self._remote_widget(self._selection_center())
        anb_last = self._anbindung_combo(None)                       # LG2: Fernpunkt-Last starr oder nachgiebig
        betrag_lbl, vektor_lbl = QLabel(""), QLabel("")
        richtung_w = RichtungEingabe(self, dialog)                  # VK1 (N13): Betrag + Richtung
        richtung_w.setze((getattr(self, "_last_load_values", None) or {}).get("richtung_meta"))
        komp_lbl = QLabel("")
        komp_lbl.setWordWrap(True)

        def komp_zeigen(*_):
            """Aus Betrag und Richtung berechnete Komponenten live anzeigen (Anwenderwunsch: „berechnet und angezeigt“)."""
            try:
                b = UN.zahl_lesen(val_input.text(), "F")
                r, _kw = richtung_w.richtung()
                k = LR.komponenten(b, r)
                komp_lbl.setStyleSheet("")
                fx, fy, fz = (f"{UN.anzeige(c, 'F'):.6g}".replace(".", ",") for c in k)
                komp_lbl.setText("Richtung (" + "; ".join(f"{c:+.4f}".replace(".", ",") for c in r)
                                 + f") → Kraft Fx = {fx}; Fy = {fy}; Fz = {fz} {UN.einheit('F')}")
            except (ValueError, TypeError) as e_:
                komp_lbl.setStyleSheet("color: #909090;")
                komp_lbl.setText(str(e_) if val_input.text().strip() else "Betrag und Richtung eingeben.")

        def on_type_change():
            idx = type_combo.currentIndex()
            is_vec = idx in FORCE_VECTOR_IDX
            u_ = UN.einheit(FORCE_ART[idx])
            betrag_lbl.setText(f"Betrag ({u_}):")
            vektor_lbl.setText(f"Vektor ({u_}):")
            zeile_zeigen(layout, val_input, not is_vec)
            zeile_zeigen(layout, vec_widget, is_vec)
            zeile_zeigen(layout, richtung_w, idx == FORCE_RICHTUNG_IDX)
            zeile_zeigen(layout, komp_lbl, idx == FORCE_RICHTUNG_IDX)
            zeile_zeigen(layout, remote_w, idx in FORCE_POINT_LIKE_IDX)
            zeile_zeigen(layout, anb_last, idx in FORCE_POINT_LIKE_IDX)
            for _e in (val_x, val_y, val_z):
                _e.setPlaceholderText("frei" if idx == 5 else "0")
                _e.setToolTip("Leer = diese Richtung bleibt frei (nicht vorgegeben)." if idx == 5 else "Leer = 0")
            prev = last.get(idx)
            if idx in (0, 2, 4, 6, FORCE_RICHTUNG_IDX):
                val_input.setText(prev if isinstance(prev, str) else "")
            elif isinstance(prev, (list, tuple)):
                val_x.setText(prev[0]); val_y.setText(prev[1]); val_z.setText(prev[2])
            else:
                val_x.clear(); val_y.clear(); val_z.clear()
        type_combo.currentIndexChanged.connect(on_type_change)
        on_type_change()

        hinweis_lbl = QLabel("")                            # UX1 (U61): Richtung und Vorzeichen in Worten
        hinweis_lbl.setWordWrap(True)
        hinweis_lbl.setMinimumWidth(380)
        hinweis_lbl.setStyleSheet("color: #909090;")

        def vorschau(*_):                                   # U4: Pfeil live beim Tippen
            idx_ = type_combo.currentIndex()
            if idx_ == FORCE_RICHTUNG_IDX:                  # VK1: Pfeil in der berechneten Richtung (negativer Betrag = Gegenrichtung)
                komp_zeigen()
                try:
                    k_ = LR.komponenten(UN.zahl_lesen(val_input.text(), "F"), richtung_w.richtung()[0])
                    self._lastpfeil_vorschau(1, "", tuple(repr(c) for c in k_))
                except (ValueError, TypeError):
                    self._lastpfeil_entfernen()
            else:
                self._lastpfeil_vorschau(idx_, val_input.text(), (val_x.text(), val_y.text(), val_z.text()))
            hinweis_lbl.setText(self._last_hinweis_text(idx_, val_input.text()))
            try:                                            # BF2: Kugel am Fernpunkt der Fernpunkt-Last
                self._fernpunkt_kugel([UN.zahl_lesen(e_.text(), "L") for e_ in remote_w.punkt_felder]
                                      if idx_ in FORCE_POINT_LIKE_IDX else None)
            except (ValueError, TypeError):
                self._fernpunkt_kugel(None)
        for _e in (val_input, val_x, val_y, val_z):
            _e.textChanged.connect(vorschau)
        richtung_w.geaendert.connect(vorschau)
        type_combo.currentIndexChanged.connect(vorschau)

        punkt_hand = {"ja": False}                            # Punkt von Hand eingegeben → nicht mehr aus der Auswahl vorbelegen
        for _e in remote_w.punkt_felder:
            _e.textEdited.connect(lambda *_: punkt_hand.update(ja=True))
            _e.textChanged.connect(vorschau)

        def auswahl_live():
            self._bf_auswahl_text(dialog)
            if not punkt_hand["ja"] and self.selected_faces:
                for _e, _v in zip(remote_w.punkt_felder, self._selection_center()):
                    _e.setText(_eingabe_text(_v, "L", True))
            vorschau()
        dialog.bei_auswahl = auswahl_live

        LastartAuswahl(type_combo, layout, range(len(FORCE_TYPES)))        # N64: sortierte Liste statt zwölf gemischter Einträge
        layout.addRow(hinweis_lbl)
        layout.addRow(betrag_lbl, val_input)
        layout.addRow("Richtung:", richtung_w)
        layout.addRow(komp_lbl)
        layout.addRow(vektor_lbl, vec_widget)
        layout.addRow("Kraftangriff:", remote_w)
        layout.addRow("Anbindung:", anb_last)
        on_type_change()      # Zeilen gibt es jetzt: unpassende samt Beschriftung ausblenden
        
        # U2: rotes Feld + Tooltip, OK/Anwenden gesperrt bei ungültiger Zahl oder ohne gewählte Fläche
        dialog.schutz(
                     [(val_input, lambda: "zahl_leer_ok" if type_combo.currentIndex() == 4 else "ungleich_null_leer_ok", "Betrag"), (val_x, "zahl_leer_ok", "X"),
                      (val_y, "zahl_leer_ok", "Y"), (val_z, "zahl_leer_ok", "Z")],
                     # UI3: Kraft Vektor / Lagerlast / Punktlast / Kantenlast mit 0;0;0 sofort rot (nicht erst beim OK)
                     gruppen=[([val_x, val_y, val_z], lambda: type_combo.currentIndex() in (1, 7, 9, 10), GRUPPE_NULL_TEXT)])
        dialog.flaechen_noetig(lambda: bool(self.selected_faces))
        
        type_combo.currentIndexChanged.connect(lambda *_: val_input.textChanged.emit(val_input.text()))   # OP3: Prüfung neu bei Artwechsel
        on_type_change()
        dialog.geschlossen.connect(self._last_fenster_zu)

        def uebernehmen():
            """OK/Anwenden/Enter: die Last auf die gewählten Flächen legen. False = ungültig, das Fenster bleibt offen."""
            if not self.selected_faces:
                dialog.melden("Bitte zuerst Flächen im 3D-Bild anklicken (orange).")
                return False
            idx = type_combo.currentIndex()
            bc_subtype = type_combo.currentData()
            if idx in [0, 2, 4, 6, FORCE_RICHTUNG_IDX] and not val_input.text().strip():
                QMessageBox.warning(self, "Wert fehlt", "Bitte einen Betrag eingeben.")
                return False
            if idx not in [0, 2, 4, 6, FORCE_RICHTUNG_IDX] and not any(t.text().strip() for t in (val_x, val_y, val_z)):
                QMessageBox.warning(self, "Wert fehlt", "Bitte mindestens eine Vektorkomponente eingeben (leer = "
                                    + ("frei, nicht gesperrt)." if idx == 5 else "0)."))
                return False
            herkunft_ = None
            try:
                art = FORCE_ART[idx]                               # F16: Eingabe in der gewählten Einheit → intern
                if idx == FORCE_RICHTUNG_IDX:                      # VK1 (N13): Betrag + Richtung → normale „Kraft Vektor“
                    betrag_ = UN.zahl_lesen(val_input.text(), art)
                    try:
                        meta_ = richtung_w.meta(betrag_)
                        bc_val = LR.komponenten(betrag_, meta_["richtung"])
                    except ValueError as e_:
                        QMessageBox.warning(self, "Richtung", str(e_))
                        return False
                    idx = 1                                        # ab hier wie jede Vektorkraft (Rapid, Exact, Lastfälle, Lastschritte)
                    bc_subtype = FORCE_TYPES[1]
                    last[FORCE_RICHTUNG_IDX] = val_input.text().strip()
                    last["richtung_meta"] = meta_
                    herkunft_ = meta_
                elif idx in [0, 2, 4, 6]:
                    bc_val = UN.zahl_lesen(val_input.text(), art)
                    last[idx] = val_input.text().strip()
                else:
                    leer = None if idx == 5 else 0.0               # Verschiebungsvektor: leer = Komponente frei
                    bc_val = [UN.zahl_lesen(t.text(), art) if t.text().strip() else leer for t in (val_x, val_y, val_z)]
                    last[idx] = [t.text().strip() for t in (val_x, val_y, val_z)]
                extra = {"kraft_richtung": herkunft_} if herkunft_ is not None else None
                if idx in FORCE_POINT_LIKE_IDX:
                    pt, mo = remote_read()
                    extra = {"remote_point": pt, "remote_moment": mo}
                    if anb_last.currentData() == "nachgiebig":
                        extra["rp_kopplung"] = "nachgiebig"
                elif idx in (FORCE_POINT_IDX, FORCE_EDGE_IDX):
                    try:
                        extra = self._point_load_extra(idx)
                    except ValueError as e_:
                        QMessageBox.warning(self, "Punkt-/Kantenlast", str(e_))
                        return False
            except ValueError:
                QMessageBox.warning(self, "Fehler", "Bitte gültige Zahlen eingeben!")
                return False

            bc_type = "displacement" if idx in [4, 5] else "force"
            if bc_type == "force":                              # U133: Kraft 0 hat keine Wirkung → nicht anlegen
                komp = [bc_val] if not isinstance(bc_val, list) else bc_val
                moment = [float(c) for c in ((extra or {}).get("remote_moment") or [])]
                if all(c is None or float(c) == 0.0 for c in komp) and not any(moment):   # Fernlast: Moment allein genügt
                    QMessageBox.warning(self, "Kraft 0", "Eine Kraft mit Betrag 0 hat keine Wirkung. Bitte einen Wert "
                                        "ungleich 0 eingeben – es wurde nichts angelegt.")
                    return False
            gemischt = self._last_art_gemischt(bc_type)
            if gemischt and QMessageBox.question(
                    self, "Kraft und Verschiebung auf derselben Fläche",
                    "Auf dieser Fläche liegt schon: " + "; ".join(gemischt) + ".\n\nEine Fläche mit Kraft UND vorgegebener "
                    "Verschiebung ergibt meist ein anderes Ergebnis als gedacht (die Verschiebung gewinnt, die Kraft wirkt nur "
                    "noch als Reaktion). Sinnvoll ist das nur, wenn die Verschiebung in einem späteren Lastschritt in dieser Richtung auf "
                    "„frei“ gesetzt wird (Knopf „Lastschritte“).\n\nTrotzdem anlegen?") != QMessageBox.Yes:
                return False
            self._punktwahl_beenden()                       # VK1: Punkt-/Kantenwahl endet mit dem Anlegen
            self._lastpfeil_entfernen()                     # Vorschau weg; danach zeichnet _apply_bc_to_selection den echten
            self._fernpunkt_kugel(None, render=False)
            self._apply_bc_to_selection(bc_type, bc_subtype, bc_val, bc_display_text(bc_type, bc_subtype, bc_val), extra=extra)
            return True

        dialog.uebernehmen_setzen(uebernehmen)
        return self._bf_zeigen(dialog)

    def _last_fenster_zu(self):
        """Lastfenster geschlossen (OK, Abbrechen, Esc, ×): Punktwahl beenden, Pfeil- und Kugel-Vorschau weg."""
        self._punktwahl_beenden()
        self._lastpfeil_entfernen()
        self._fernpunkt_kugel(None)

    def on_apply_support(self):
        """Lager anlegen als Bedienfenster (BF2): Fenster zuerst, Flächen danach im 3D-Bild; „Anwenden“ lässt es offen."""
        dialog = self._bf_oeffnen("lager", "Lagerung definieren", breite=470)
        layout = dialog.form
        
        type_combo = QComboBox()
        fuelle_typ_combo(type_combo, SUPPORT_TYPES)
        apply_support_tooltips(type_combo)
        layout.addRow("Typ:", type_combo)
        cyl_w, cyl_read = self._cyl_lock_widget()
        layout.addRow("Gesperrt:", cyl_w)
        zeile_zeigen(layout, cyl_w, False)
        type_combo.currentIndexChanged.connect(lambda i: zeile_zeigen(layout, cyl_w, i == SUPPORT_CYL_IDX))
        bed_w, bed_read, _bed_fields = self._bedding_widget(None, float(self.material.get("E", 210000.0)))
        layout.addRow("Bettung:", bed_w)
        zeile_zeigen(layout, bed_w, False)
        type_combo.currentIndexChanged.connect(lambda i: zeile_zeigen(layout, bed_w, i == SUPPORT_BED_IDX))
        rp_w, rp_read = self._fernpunkt_widget(None, self, dialog, lambda: self.selected_faces)      # RP1/LG2: Fernpunkt / Gelenk
        layout.addRow(rp_w)                                   # über die ganze Breite (Beschriftung steht in der Typ-Auswahl)
        zeile_zeigen(layout, rp_w, False)

        def on_type_changed(i):
            zeile_zeigen(layout, rp_w, i == SUPPORT_FERNPUNKT_IDX)
            dialog.adjustSize()
        type_combo.currentIndexChanged.connect(on_type_changed)

        def kugel_zeigen(*_):
            """BF2: Vorschau-Kugel am Fernpunkt (eingegebener Punkt, sonst Schwerpunkt der gewählten Flächen)."""
            if type_combo.currentIndex() != SUPPORT_FERNPUNKT_IDX:
                self._fernpunkt_kugel(None)
                return
            txt = [e_.text().strip() for e_ in rp_w.rp_punkt]
            try:
                if all(txt):
                    self._fernpunkt_kugel([UN.zahl_lesen(t_, "L") for t_ in txt])
                else:
                    self._fernpunkt_kugel(self._selection_center() if self.selected_faces else None)
            except (ValueError, TypeError):
                self._fernpunkt_kugel(None)
        type_combo.currentIndexChanged.connect(kugel_zeigen)
        for _e in rp_w.rp_punkt:
            _e.textChanged.connect(kugel_zeigen)

        def auswahl_live():
            self._bf_auswahl_text(dialog)
            rp_w.rp_flaechen_neu()
            kugel_zeigen()
        dialog.bei_auswahl = auswahl_live
        dialog.flaechen_noetig(lambda: bool(self.selected_faces))
        dialog.geschlossen.connect(lambda: self._fernpunkt_kugel(None))

        def uebernehmen():
            """OK/Anwenden/Enter: Lager auf die gewählten Flächen legen. False = ungültig, das Fenster bleibt offen."""
            if not self.selected_faces:
                dialog.melden("Bitte zuerst Flächen im 3D-Bild anklicken (orange).")
                return False
            bc_subtype = type_combo.currentData()
            extra = {"cyl_lock": cyl_read()} if type_combo.currentIndex() == SUPPORT_CYL_IDX else None
            if type_combo.currentIndex() == SUPPORT_BED_IDX:
                try:
                    extra = bed_read()
                except ValueError as e_:
                    QMessageBox.warning(self, "Bettung", str(e_) if str(e_) != "leer" else "Dicke bzw. Bettungsziffer eingeben.")
                    return False
            anzeige = bc_subtype
            if type_combo.currentIndex() == SUPPORT_FERNPUNKT_IDX:     # RP1
                try:
                    extra = rp_read()
                except ValueError as e_:
                    QMessageBox.warning(self, "Fernpunkt / Gelenk", str(e_) if "Fernpunkt" in str(e_) else "Bitte gültige Zahlen eingeben!")
                    return False
                anzeige = self._fernpunkt_anzeige(extra)
            if extra is not None and "cyl_lock" in extra and not extra["cyl_lock"]:
                QMessageBox.warning(self, "Zylinderlager", "Mindestens eine Richtung sperren (radial, tangential oder axial).")
                return False
            self._fernpunkt_kugel(None, render=False)
            self._apply_bc_to_selection("support", bc_subtype, "", anzeige, extra=extra or None)
            return True

        dialog.uebernehmen_setzen(uebernehmen)
        return self._bf_zeigen(dialog)

    @staticmethod
    def _fernpunkt_anzeige(extra):
        """Baumtext eines Fernpunkts (RP1, LG2): kurz – „Gelenk (Kugel)“, „Gelenk (Achse)“, „Fernpunkt“; die gesperrten
        Richtungen stehen im Tooltip des Baumeintrags (`bc_tooltip`)."""
        return fernpunkt_kurztext(extra)

    def _apply_bc_to_selection(self, bc_type, bc_subtype, bc_val, display_val, override_faces=None, existing_key=None, torque_center=None,
                               extra=None, art=None, key_vorgabe=None):
        faces_to_process = override_faces if override_faces is not None else self.selected_faces
        if not faces_to_process: return
        # A1/M1: feste Kennung – aus dem Text (alle Menüeinträge, Altprojekte); unbekannter Text → BCArtFehler vor jeder
        # Zeichnung. `art`: bereits geprüfte Kennung (Laden)
        if art is None:
            art = art_aus_text(bc_type, bc_subtype, (extra or {}).get("load_point"), (extra or {}).get("load_edge"))
        if art == Art.SCHARNIER:          # nicht mehr im Menü (A2): als „Fest“ anlegen – rechnet gleich, Text und Kennung Fest
            art = Art.FEST
            bc_subtype = display_val = ART_TEXTE[Art.FEST]
        elif art in ALTE_ARTEN_FERNPUNKT:
            # LG2: nicht mehr im Menü – wer sie über die Schnittstelle (Test, Altprojekt) anlegt, bekommt den Fernpunkt bzw. die
            # Fernpunkt-Last (dieselbe Rechnung, bc_arten.migriere)
            from src.bc_arten import migriere
            probe = migriere({"type": bc_type, "art": art.value, "subtype": bc_subtype, "display": display_val, "value": bc_val,
                              **{k: v for k, v in (extra or {}).items() if v is not None}})
            art, bc_subtype, display_val = Art(probe["art"]), probe["subtype"], probe["display"]
            extra = {k: v for k, v in probe.items() if k in EXTRA_BC_KEYS or k == "active"}
        if art == Art.FERNPUNKT:
            display_val = fernpunkt_kurztext(extra)
        if bc_type == "thermal":                           # TM1: Wärme-Randbedingung, Text aus Art, Wert und T∞
            from src.fenster.hilfen import waerme_display
            display_val = waerme_display(art, bc_val, (extra or {}).get("t_umgebung"))
        elif bc_type != "support" and bc_val is not None and not (isinstance(bc_val, str) and not bc_val):
            display_val = bc_display_text(bc_type, bc_subtype, bc_val, art)   # F16: immer in den aktuellen Einheiten

        # key_vorgabe: neue Randbedingung mit festem Schlüssel (Rückgängig/Wiederholen stellt den alten Schlüssel her)
        act_key = existing_key or key_vorgabe or self._next_bc_key(faces_to_process[0]['hash'])
        color = "red" if bc_type == "force" else (self.BC_FARBEN["thermal"] if bc_type == "thermal" else "green")   # TB2 (N56): Wärme violett
        
        combined_mesh = faces_to_process[0]["mesh"].copy()
        for f in faces_to_process[1:]:
            combined_mesh += f["mesh"]
            
        actor_face = self.plotter.add_mesh(combined_mesh, color=color, opacity=1.0, show_edges=True, line_width=4, edge_color=color, reset_camera=False)
        try:                                           # UB2 (N146): Fläche liegt genau auf der Voxel-/Netzoberfläche → ohne Vorzug Flecken
            actor_face.mapper.SetResolveCoincidentTopologyToPolygonOffset()
            actor_face.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-3.0, -3.0)
        except Exception:                              # noqa: BLE001 – nur Darstellung
            pass
        if self.clip_action_btn.isChecked():
            actor_face.mapper.AddClippingPlane(self.clip_plane)
            
        act_list = [actor_face]
        
        scale = self.cad_parts[0]["mesh"].length / 10.0 if self.cad_parts else 1.0
        import numpy as np
        import pyvista as pv
        
        center = np.array(combined_mesh.center_of_mass())          # Rahmen
        R_ = self._grid_R()                                          # Werte der Randbedingung: Modellsystem (F21)
        c0 = faces_to_process[0]["face"].center()
        normal0 = faces_to_process[0]["face"].normal_at(c0)
        
        if bc_type == "force":
            if art == Art.MOMENT:
                v = R_ @ np.array(bc_val, dtype=float)
                norm = np.linalg.norm(v)
                if norm > 1e-6:
                    v = v / norm
                    tc = R_ @ np.asarray(torque_center, dtype=float) if torque_center is not None else center
                    arrow_start = (tc[0] - v[0]*scale, tc[1] - v[1]*scale, tc[2] - v[2]*scale)
                    arrow = pv.Arrow(start=arrow_start, direction=(v[0], v[1], v[2]), scale=scale)
                    a1 = self.plotter.add_mesh(arrow, color="red", reset_camera=False)
                    act_list.append(a1)
                    
                    # Draw a curved arrow to represent torque rotation
                    try:
                        radius = scale * 0.4
                        tube_radius = scale * 0.05
                        theta = np.linspace(0, 1.5 * np.pi, 30)
                        x_pts = radius * np.cos(theta)
                        y_pts = radius * np.sin(theta)
                        z_pts = np.zeros_like(theta)
                        
                        points = np.column_stack((x_pts, y_pts, z_pts))
                        spline = pv.Spline(points)
                        tube = spline.tube(radius=tube_radius)
                        
                        dir_vec = np.array([-np.sin(theta[-1]), np.cos(theta[-1]), 0])
                        cone = pv.Cone(center=points[-1], direction=dir_vec, radius=tube_radius*2.5, height=tube_radius*6)
                        
                        curved_arrow = tube + cone
                        
                        vec_z = np.array([0,0,1])
                        rot_axis = np.cross(vec_z, v)
                        angle = np.degrees(np.arccos(np.clip(np.dot(vec_z, v), -1.0, 1.0)))
                        
                        if np.linalg.norm(rot_axis) > 1e-6:
                            curved_arrow.rotate_vector(rot_axis, angle, point=[0,0,0], inplace=True)
                        elif np.dot(vec_z, v) < 0:
                            curved_arrow.rotate_y(180, point=[0,0,0], inplace=True)
                            
                        curved_arrow.translate(tc, inplace=True)
                        a2 = self.plotter.add_mesh(curved_arrow, color="orange", reset_camera=False)
                        act_list.append(a2)
                    except Exception as e:
                        print("Curved arrow visual failed:", e)
            elif isinstance(bc_val, (list, tuple)) and art not in _VEKTOR_PRAEFIX:
                # Pfeil in Vektorrichtung bei Beschriftung „Vektor …“ (Kraft Vektor; bis A2 über den Text „Vektor“ der
                # Beschriftung); Lagerlast, Remote-Kraft, Kopplung, Punkt-/Kantenlast: Pfeil entlang der Normalen wie bisher
                v = R_ @ np.array(bc_val, dtype=float)
                norm = np.linalg.norm(v)
                if norm > 1e-6:
                    v = v / norm
                    zug_ = float(np.dot(v, [normal0.X, normal0.Y, normal0.Z])) > 0.05     # VK1: Kraft zeigt aus dem Bauteil heraus
                    arrow_start = tuple(center) if zug_ else (center[0] - v[0]*scale, center[1] - v[1]*scale, center[2] - v[2]*scale)
                    arrow = pv.Arrow(start=arrow_start, direction=(v[0], v[1], v[2]), scale=scale)   # Zug: Pfeil außen (nicht im Material versteckt)
                    a1 = self.plotter.add_mesh(arrow, color="red", reset_camera=False)
                    act_list.append(a1)
            else:
                # Kraft Normal/Druck: positiv = in die Fläche hinein (Pfeil von außen auf die Fläche), negativ = Zug/Sog aus der
                # Fläche heraus (Pfeil außen von der Fläche weg, nicht im Material versteckt – wie lastfaelle.py, VK1)
                zug_ = (not isinstance(bc_val, (list, tuple)) and art in (Art.KRAFT_NORMAL, Art.DRUCK)
                        and isinstance(bc_val, (int, float)) and float(bc_val) < 0.0)
                if zug_:
                    arrow_start = tuple(center)
                    arrow = pv.Arrow(start=arrow_start, direction=(normal0.X, normal0.Y, normal0.Z), scale=scale)
                else:
                    arrow_start = (center[0] + normal0.X*scale, center[1] + normal0.Y*scale, center[2] + normal0.Z*scale)
                    arrow = pv.Arrow(start=arrow_start, direction=(-normal0.X, -normal0.Y, -normal0.Z), scale=scale)
                a1 = self.plotter.add_mesh(arrow, color="red", reset_camera=False)
                act_list.append(a1)
        elif bc_type == "support" and art == Art.FERNPUNKT:
            # RP1: Fernpunkt als Kugel, dazu eine Linie zur Fläche (Punkt steht im Modellsystem → Rahmen)
            hp_ = (extra or {}).get("hinge_point")
            p_ = R_ @ np.asarray(hp_, dtype=float) if hp_ is not None else center
            act_list.append(self.plotter.add_mesh(pv.Sphere(radius=scale * 0.06, center=p_), color="green",
                                                  reset_camera=False))
            if np.linalg.norm(np.asarray(p_) - center) > 1e-9:
                act_list.append(self.plotter.add_mesh(pv.Line(center, p_), color="green", line_width=3, reset_camera=False))

        for act in act_list:
            if self.clip_action_btn.isChecked() and hasattr(act.mapper, 'AddClippingPlane'):
                act.mapper.AddClippingPlane(self.clip_plane)
                
        for act in act_list:                                  # Explosion im Setup: Randbedingung wandert mit ihrem Bauteil
            act.SetPosition(*self._versatz_teil(faces_to_process[0].get("part_idx")))
        self.actors[act_key] = act_list
        
        bc = {
            "type": bc_type,
            "art": art,
            "subtype": bc_subtype,
            "value": bc_val,
            "torque_center": torque_center if torque_center is not None else [float(x) for x in self._pt_modell(center)],
            "faces": [f["face"] for f in faces_to_process],
            "face_entries": list(faces_to_process),  # inkl. Mesh/Hash/Bauteil – für Bearbeiten & Speichern
            "hashes": [f.get("hash") for f in faces_to_process],
            "display": display_val,
            "face_mesh": combined_mesh,
            "key": act_key,
            "part_idx": faces_to_process[0].get("part_idx")
        }
        if extra:                                    # Zylinderlager / Remote-Kraft (EXTRA_BC_KEYS)
            bc.update({k: v for k, v in extra.items() if v is not None})
        if existing_key:                             # Lastfall/-tabelle bleibt beim Bearbeiten erhalten (v3.15.0)
            old = next((b for b in self.bcs if b.get("key") == existing_key), None)
            for k_ in ("load_case", "load_cases", "schritt", "schritte"):     # LS1: Lastschritt-Angaben bleiben beim Bearbeiten
                if k_ not in bc and old is not None and old.get(k_) is not None:
                    bc[k_] = old[k_]
            # WT1 (Doku 33): Wert im Eigenschaftenfeld geändert → Einträge der Lastfall-Tabelle, die noch den alten Wert tragen,
            # bekommen den neuen. Sonst zeigt die Anzeige −3 mm, gerechnet wird aber der alte Tabellenwert −5 mm (U104).
            tab_ = bc.get("load_cases")
            if old is not None and isinstance(tab_, dict) and old.get("value") != bc.get("value"):
                alt_, neu_ = old.get("value"), bc.get("value")
                gleich_ = lambda e_: (list(e_) == list(alt_)) if isinstance(e_, (list, tuple)) and isinstance(alt_, (list, tuple)) \
                    else (not isinstance(e_, (list, tuple)) and not isinstance(alt_, (list, tuple)) and e_ == alt_)   # noqa: E731
                bc["load_cases"] = {k2_: (list(neu_) if isinstance(neu_, (list, tuple)) else neu_) if gleich_(e2_) else e2_
                                    for k2_, e2_ in tab_.items()}
                from src.ui.load_case_table import bezugsfall, hat_wertfeld
                k0_ = bezugsfall(old) if hat_wertfeld(old) else None      # N49: das Feld ist der Wert des Bezugsfalls, die Tabelle folgt
                if k0_ is not None and str(k0_) in bc["load_cases"]:
                    bc["load_cases"][str(k0_)] = list(neu_) if isinstance(neu_, (list, tuple)) else neu_
            if old is not None and "active" not in bc:
                bc["active"] = bool(old.get("active", True))
        if not existing_key and isinstance(bc.get("load_cases"), dict):
            from src.ui.load_case_table import wert_aus_tabelle
            if wert_aus_tabelle(bc):                 # N49: Altprojekt mit Tabelle ≠ Wert – die Rechnung nutzte die Tabelle, jetzt zeigt es auch das Feld
                bc["display"] = bc_display_text(bc_type, bc_subtype, bc["value"], art)
        if extra and "active" in extra:
            bc["active"] = bool(extra["active"])
        bc.setdefault("active", True)
        if not bc["active"]:
            for act_ in act_list:
                act_.SetVisibility(False)

        if existing_key:
            # FIX: Bearbeiten ersetzt die Randbedingung an ihrer Position. Vorher wurde sie aus
            # self.bcs entfernt und NICHT wieder eingefügt → nach dem Bearbeiten war sie weg.
            pos = next((i for i, b in enumerate(self.bcs) if b.get("key") == existing_key), None)
            if pos is None:
                self.bcs.append(bc)
            else:
                self.bcs[pos] = bc
        else:
            self.bcs.append(bc)
            from PySide6.QtGui import QStandardItem
            from PySide6.QtCore import Qt
            item = QStandardItem(bc_tree_label(bc_type, display_val))
            item.setToolTip(bc_tooltip(bc))                  # LG2: Baumtext kurz, Einzelheiten im Tooltip
            item.setCheckable(True)
            item.setCheckState(Qt.Checked if bc["active"] else Qt.Unchecked)
            item.setData(act_key)
            self.setup_model.appendRow(item)
            if not bc["active"]:
                self._style_bc_item(item, False)

        if bc_type == "displacement":                # N78: Pfeil der vorgegebenen Verschiebung (Lastfall/Schritt der Ansicht)
            self._lastpfeile_aktualisieren(nur=act_key)
        self._mark_results_stale("Randbedingung geändert")
        self._refresh_load_case_labels()             # „[LF n]“ im Baum (v3.15.0)
        self._sync_load_case_columns()               # LS2: Spalten „LF n“ zeigen nach dem Bearbeiten den neuen Wert (T02-Nachtrag)
        if override_faces is None:
            self.clear_selection()
        self.plotter.render()

    def on_tree_context_menu(self, position):
        index = self.setup_tree.indexAt(position)
        if not index.isValid():
            return
        index = index.siblingAtColumn(0)
            
        item = index.model().itemFromIndex(index)
        actor_key = item.data()

        if actor_key == "topology" or (str(actor_key).startswith("part_")
                                       and getattr(self, "_topology_backup", None) is not None):
            from PySide6.QtWidgets import QMenu
            menu = QMenu()
            acts = {}
            if getattr(self, "topology_result", None) is not None:
                acts[menu.addAction("Form nachrechnen (als Bauteil übernehmen und rechnen)")] = self.adopt_topology_shape
                acts[menu.addAction("Form als STL speichern …")] = self.save_topology_stl
                acts[menu.addAction("Form als STEP speichern (facettiert) …")] = self.save_topology_step
            if getattr(self, "_topology_backup", None) is not None:
                acts[menu.addAction("Original-Modell wiederherstellen")] = self.restore_original_model
            action = menu.exec(self.setup_tree.viewport().mapToGlobal(position))
            if action in acts:
                acts[action]()
            return

        if actor_key == "gridframe":
            from PySide6.QtWidgets import QMenu
            menu = QMenu()
            acts = {menu.addAction("Automatisch ausrichten"): self.on_grid_frame_auto,
                    menu.addAction("An gewählter ebener Fläche ausrichten"): self.on_grid_frame_face,
                    menu.addAction("Wie CAD (nicht ausrichten)"): self.on_grid_frame_off}
            action = menu.exec(self.setup_tree.viewport().mapToGlobal(position))
            if action in acts:
                acts[action]()
            return

        if actor_key and (kontakt_nummer(actor_key) is not None or str(actor_key).startswith("part_")):
            from PySide6.QtWidgets import QMenu
            menu = QMenu()
            keys = self._baum_auswahl_schluessel(actor_key)       # KB2: Mehrfachauswahl – „Löschen“ gilt für alle gewählten
            if len(keys) > 1:
                del_action = menu.addAction(f"{len(keys)} gewählte Einträge löschen …")
            elif kontakt_nummer(actor_key) is not None:
                del_action = menu.addAction("Kontakt löschen")
            else:
                del_action = None                                  # Bauteil: „Bauteil löschen …“ steht unten, abgesetzt
            detect_action = menu.addAction("Kontakte neu erkennen") if len(self.cad_parts) > 1 else None
            iso_action = alle_action = temp_action = None
            if str(actor_key).startswith("part_"):                                  # W2: Wärmedehnung
                menu.addSeparator()
                temp_action = menu.addAction("Wärme im Bauteil definieren …")             # TB2: derselbe Ort wie das Band
            if str(actor_key).startswith("part_") and len(self.cad_parts) > 1:      # U11: isolieren
                menu.addSeparator()
                iso_action = menu.addAction("Nur dieses Bauteil zeigen (isolieren)")
                alle_action = menu.addAction("Alle Bauteile zeigen")
            if del_action is None and str(actor_key).startswith("part_"):          # KB2: Bauteil löschen (Anwenderwunsch)
                menu.addSeparator()
                del_action = menu.addAction("Bauteil löschen …")
            action = menu.exec(self.setup_tree.viewport().mapToGlobal(position))
            if action is not None and action == temp_action:
                self.on_apply_waerme(5, bauteil=int(str(actor_key).split("_")[1]))
            elif action is not None and action == iso_action:
                self.bauteil_isolieren(int(str(actor_key).split("_")[1]))
            elif action is not None and action == alle_action:
                self.bauteil_isolieren(None)
            elif action is not None and action == del_action:
                self._auswahl_loeschen(keys)
            elif action is not None and action == detect_action:
                self._detect_contacts(report=True)
            return

        if actor_key and str(actor_key).startswith("bc_"):
            from PySide6.QtWidgets import QMenu
            menu = QMenu()
            keys = self._baum_auswahl_schluessel(actor_key)       # KB2: Mehrfachauswahl
            delete_action = menu.addAction("Löschen" if len(keys) <= 1 else f"{len(keys)} gewählte Einträge löschen …")
            bc_schritt = next((b_ for b_ in self.bcs if b_.get("key") == actor_key), None)
            schritt_action = (menu.addAction("Lastschritte …")
                              if bc_schritt is not None and bc_schritt.get("type") in ("force", "displacement") else None)
            action = menu.exec(self.setup_tree.viewport().mapToGlobal(position))
            if schritt_action is not None and action == schritt_action:
                self.on_lastschritte(actor_key)
                return

            if action == delete_action and len(keys) > 1:
                self._auswahl_loeschen(keys)
                return
            if action == delete_action:
                # 1. Von PyVista entfernen
                if actor_key in self.actors:
                    for act in self.actors[actor_key]:
                        self.plotter.remove_actor(act)
                    del self.actors[actor_key]
                
                # 2. Aus Baum entfernen
                item.model().removeRow(item.row())
                
                # 3. Aus interner BC-Liste entfernen
                self.bcs = [b for b in self.bcs if b.get("key") != actor_key]
                
                self._mark_results_stale("Randbedingung gelöscht")
                self.plotter.render()
                self.statusBar().showMessage("Randbedingung gelöscht.")

    def on_item_changed(self, item):
        if item.model() is self.setup_model and item.column() > 0:
            self._on_load_case_cell_changed(item)
            return
        actor_key = item.data()
        if actor_key == "voxel":                                       # Haken am Voxelnetz: überschreibt den Standard des Reiters
            self._sicht_voxel = (item.checkState() == Qt.Checked)
            self._apply_voxel_visibility()
            self._voxel_haken_synchronisieren()
            self.plotter.render()
            return
        if str(actor_key).startswith("part_") and item.model() is self.setup_model:
            if item.checkState() == Qt.Checked and getattr(self, "_haken_klick", False):   # Klick des Nutzers (nicht programmatisch):
                self._sicht_cad = True                                  # Geometrie gewollt, der Standard (aus in Reiter 5–7) gilt nicht
            self._apply_cad_visibility()                  # Haken am Bauteil: Fläche und Kanten dieses Bauteils
            self.plotter.render()
            return
        if actor_key == "topology" and item.model() is self.setup_model:
            self.set_topology_visible(item.checkState() == Qt.Checked)
            return
        if str(actor_key).startswith("bc_") and item.model() is self.setup_model:
            # Haken = Randbedingung aktiv (H9): abgewählte werden nicht gerechnet, im Baum grau, ausgeblendet
            bc = next((b for b in self.bcs if b.get("key") == actor_key), None)
            if bc is not None:
                active = (item.checkState() == Qt.Checked)
                if bool(bc.get("active", True)) != active:
                    bc["active"] = active
                    self._style_bc_item(item, active)
                    self._mark_results_stale("Randbedingung " + ("aktiviert" if active else "deaktiviert"))
        if actor_key in self.actors:
            is_visible = (item.checkState() == Qt.Checked)
            for act in self.actors[actor_key]:
                act.SetVisibility(is_visible)
            if str(actor_key).startswith("submodell_"):          # Gesamtmodell blass, solange ein Submodell zu sehen ist (B2)
                self._submodell_blass()
            self.plotter.render()

    def _style_bc_item(self, item, active):
        """Baumeintrag einer Randbedingung: inaktive grau und mit Hinweis im Tooltip (H9)."""
        from PySide6.QtGui import QBrush, QColor
        if active:
            item.setData(None, Qt.ForegroundRole)
            item.setToolTip("")
        else:
            item.setForeground(QBrush(QColor("#9e9e9e")))
            item.setToolTip("Deaktiviert – wird nicht gerechnet (Haken setzen zum Aktivieren)")

    def _active_bcs(self):
        """Randbedingungen, die gerechnet werden (Haken im Modellbaum gesetzt, H9)."""
        return [b for b in self.bcs if b.get("active", True)]

    # ------------------------------------------------------------------ Ergebnis-Zustand (H3/U1, H8)
    def _next_bc_key(self, face_hash_):
        """Eindeutiger Schlüssel einer Randbedingung: fortlaufender Zähler, nie wiederverwendet (H6)."""
        self._bc_counter = int(getattr(self, "_bc_counter", 0)) + 1
        return f"bc_{self._bc_counter}_{face_hash_}"

    def _jump_to_bc_key(self, key):
        """Randbedingung mit diesem Schlüssel im Setup anzeigen (Tab Setup, Hervorhebung)."""
        if not key:
            return
        for bc in self.bcs:
            if bc.get("key") == key:
                self.tabs.setCurrentIndex(0)
                try:
                    self._highlight_bc(bc)
                except Exception:
                    pass
                return

    def _lager_auf_fest(self, bc):
        """TH1: Lager auf „Fest (XYZ gesperrt)“ umstellen (Handgriff der Prüfliste) – wie Typ wählen + „Anwenden“ im
        Eigenschaftsfeld: alte Darstellung weg, Baumtext neu, Randbedingung an ihrer Stelle ersetzt."""
        key = bc.get("key")
        fest = ART_TEXTE[Art.FEST]
        faces_ = bc.get("face_entries") or [
            {"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": bc.get("part_idx")}
            for f in bc.get("faces", [])]
        if not key or not faces_:
            return
        for act in self.actors.pop(key, []):
            self.plotter.remove_actor(act)
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == key:
                it.setText(bc_tree_label("support", fest))
        if (getattr(self, "_bc_offen", None) or {}).get("key") == key:
            self._bc_offen = None                     # offene Eingabe im Eigenschaftsfeld ist damit überholt
        self._apply_bc_to_selection("support", fest, 0, fest, override_faces=faces_, existing_key=key,
                                    torque_center=bc.get("torque_center"), art=Art.FEST)
        self.statusBar().showMessage(f"Lager auf „{fest}“ umgestellt.")

    def on_delete_bc(self):
        """Entf / Band „Löschen“ / Menü: gewählte Randbedingung, Schwerkraft, Kontakte und Bauteile löschen. KB2 (N28, Bauteile):
        Mehrfachauswahl (Strg/Umschalt) löscht alles Gewählte mit EINER Rückfrage; ein einzelner Kontakt oder eine einzelne
        Randbedingung wie bisher ohne Rückfrage, ein Bauteil immer mit Rückfrage."""
        keys = self._baum_auswahl_schluessel()
        if not keys:
            idx = self.setup_tree.currentIndex()
            if idx.isValid():
                keys = [str(self.setup_model.itemFromIndex(idx.siblingAtColumn(0)).data() or "")]
        if not keys:
            QMessageBox.warning(self, "Fehler", "Bitte wählen Sie einen Eintrag im Baum aus (Randbedingung, Kontakt oder Bauteil).")
            return
        self._auswahl_loeschen(keys)

    def _bc_entfernen(self, key):
        """Eine Randbedingung mit diesem Schlüssel entfernen (Baumzeile, Anzeige, Liste). Rückgabe: True, wenn sie da war."""
        bc = next((b for b in getattr(self, "bcs", []) if b.get("key") == key), None)
        if bc is None:
            return False
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == key:
                self.setup_model.removeRow(r)
                break
        self._bf_schliessen_fuer(key)                    # BF2: Fenster, das genau diese Randbedingung ändert, schließt mit
        self.bcs.remove(bc)
        for act in self.actors.pop(key, []):
            self.plotter.remove_actor(act)
        self._mark_results_stale("Randbedingung gelöscht")
        self._sync_load_case_columns()
        self.plotter.render()
        return True

    def _auswahl_loeschen(self, keys):
        """KB2: die Einträge mit diesen Baumschlüsseln löschen (Randbedingungen `bc_…`, Schwerkraft, Kontakte, Bauteile `part_i`).
        Kontakte und Randbedingungen einzeln ohne Rückfrage; mehrere Einträge oder ein Bauteil mit einer Rückfrage, die nennt,
        was alles mit verschwindet. Bei Bauteilen und Mehrfachauswahl ein Schritt in „Rückgängig“ (Strg + Z)."""
        keys = [str(k) for k in keys]
        teile = sorted({int(k.split("_")[1]) for k in keys if k.startswith("part_")})
        kontakte = sorted({kontakt_nummer(k) for k in keys} - {None})
        bc_keys = [k for k in keys if k.startswith("bc_") and any(b.get("key") == k for b in self.bcs)]
        schwerkraft = "gravity" in keys
        wteile = [k for k in keys if k.startswith("wteil_")]
        if wteile and not (teile or kontakte or bc_keys or schwerkraft):     # WB1 (N70): Wärmewert des Bauteils entfernen
            from src.fenster.modellbaum import wteil_zerlegen
            for k in wteile:
                art, pi = wteil_zerlegen(k)
                if art == "quelle":
                    self.setze_bauteil_quelle(pi, 0.0)
                elif art == "halten":
                    self.setze_bauteil_halten(pi, None)
                elif art == "t0":
                    self.setze_anfangstemperatur(pi, self._bezugstemperatur())
            self.statusBar().showMessage("Wärmewert entfernt.")
            return
        if not (teile or kontakte or bc_keys or schwerkraft):
            QMessageBox.warning(self, "Fehler", "Das ausgewählte Element lässt sich nicht löschen. Löschbar sind Randbedingungen, "
                                "die Schwerkraft, Kontakte und Bauteile.")
            return
        anzahl = len(kontakte) + len(bc_keys) + (1 if schwerkraft else 0) + len(teile)
        if anzahl == 1 and not teile:                          # einzelner Eintrag wie bisher, ohne Rückfrage
            if schwerkraft:                                     # Schwerkraft-Last (ab v3.8.0)
                self.gravity_checkbox.setChecked(False)         # _on_gravity_changed: veraltet + Lastfall-Spalten
                self.statusBar().showMessage("Schwerkraft entfernt.")
            elif kontakte:
                self._delete_contacts(kontakte)
            else:
                bc_data = next(b for b in self.bcs if b.get("key") == bc_keys[0])
                if bc_data.get("type") in ["force", "support", "displacement", "temperature", "thermal"]:   # U129: Temperatur auch
                    self._bc_entfernen(bc_keys[0])
                    self.statusBar().showMessage("Randbedingung gelöscht.")
                else:
                    QMessageBox.warning(self, "Fehler", "Das ausgewählte Element ist keine Randbedingung.")
            return
        namen = self._part_names()
        anhang = None
        if teile:
            if getattr(self, "_topology_backup", None) is not None:
                QMessageBox.information(self, "Bauteil löschen", "Die Topologie-Form ist als Bauteil übernommen. Bitte zuerst im "
                                        "Kontextmenü „Original-Modell wiederherstellen“ wählen, dann lässt sich löschen.")
                return
            if len(teile) >= len(self.cad_parts):
                QMessageBox.information(self, "Bauteil löschen", "Das letzte Bauteil lässt sich nicht löschen – ein Modell braucht "
                                        "mindestens ein Bauteil. Zum Neuanfang „Neues Projekt“ wählen.")
                return
            if self._ru_beschaeftigt():
                self.statusBar().showMessage("Während der Berechnung lässt sich kein Bauteil löschen.")
                return
            anhang = self._bauteil_anhang(teile)
        # --- eine Rückfrage, die nennt, was alles verschwindet
        zeilen = []
        if teile:
            zeilen.append("Bauteil: " + ", ".join(f"„{namen[i]}“" for i in teile[:6]) + (" …" if len(teile) > 6 else ""))
            mit = []
            frei_k = [i for i in anhang["kontakte"] if i not in kontakte]
            if frei_k:
                mit.append(f"{len(frei_k)} Kontakt(e)")
            frei_b = [b for b in anhang["bc_ganz"] if b.get("key") not in bc_keys]
            if frei_b:
                mit.append(f"{len(frei_b)} Randbedingung(en) (Lager, Lasten, Wärme) auf seinen Flächen")
            if anhang["bc_teil"]:
                mit.append(f"bei {len(anhang['bc_teil'])} Randbedingung(en) der Anteil auf seinen Flächen")
            if anhang["werkstoff"]:
                mit.append("die Werkstoffzuordnung")
            if mit:
                zeilen.append("Mit dem Bauteil verschwinden: " + ", ".join(mit) + ".")
        if kontakte:
            zeilen.append(f"{len(kontakte)} Kontakt(e) gewählt.")
        if bc_keys:
            zeilen.append(f"{len(bc_keys)} Randbedingung(en) gewählt.")
        if schwerkraft:
            zeilen.append("Schwerkraft gewählt.")
        zeilen.append("Das Ergebnis wird verworfen (danach neu rechnen)." if teile else "Das Ergebnis gilt danach als veraltet.")
        zeilen.append("Strg + Z nimmt es zurück.")
        if QMessageBox.question(self, "Löschen", "\n\n".join(zeilen), QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        titel = (f"Bauteil gelöscht: {', '.join(namen[i] for i in teile[:3])}" + (" …" if len(teile) > 3 else "")
                 if teile else f"{anzahl} Einträge gelöscht")
        with self._ru_geometrieschritt(titel):                  # ein Schritt für „Rückgängig“
            for k in bc_keys:
                self._bc_entfernen(k)
            if schwerkraft:
                self.gravity_checkbox.setChecked(False)
            if kontakte:
                self._delete_contacts(kontakte)
            if teile:
                self._bauteile_entfernen(teile)
        if not teile:
            self.statusBar().showMessage(f"{anzahl} Einträge gelöscht.")

    def _baum_scroll_halten(self):
        """KB2 (N23): Der Baum behält beim Neuaufbau des Eigenschaftsfelds seinen Scrollstand. Ursache des Springens nach oben
        (Prüfbaugruppe, 10 Kontakte): beim Leeren des Eigenschaftsfelds wird die Seite kurz kürzer, der Baum wächst auf die volle
        Höhe, sein Rollbereich fällt auf 0 – nach dem Neuaufbau ist der Stand weg. Der Baum bekommt für die Dauer des
        Neuaufbaus seine jetzige Höhe fest und danach den alten Stand zurück."""
        t = self.setup_tree
        sb = t.verticalScrollBar()
        stand, hoehe = sb.value(), t.height()
        if hoehe <= 0:
            return
        t.setFixedHeight(hoehe)

        def frei():
            t.setMinimumHeight(0)
            t.setMaximumHeight(16777215)
            sb.setValue(min(stand, sb.maximum()))
        QTimer.singleShot(0, frei)
        QTimer.singleShot(120, lambda: sb.setValue(min(stand, sb.maximum())))      # nach dem letzten Layoutlauf

    def _baum_auswahl_schluessel(self, bevorzugt=None):
        """Schlüssel (Spalte 0) der gewählten Baumzeilen, oben nach unten, ohne Doppelte. `bevorzugt`: Zeile, auf die
        gerechtsklickt wurde – gehört sie nicht zur Auswahl, gilt nur sie."""
        sm = self.setup_tree.selectionModel()
        zeilen = sorted(i.row() for i in sm.selectedRows(0)) if sm is not None else []
        keys = []
        for r in zeilen:
            it = self.setup_model.item(r, 0)
            k = str(it.data() or "") if it is not None else ""
            if k and k not in keys:
                keys.append(k)
        if bevorzugt is not None and str(bevorzugt) not in keys:
            return [str(bevorzugt)]
        return keys

    def on_tree_selection(self, selected, deselected):
        indexes = selected.indexes()
        if not indexes:
            # Clear properties
            while self.prop_layout.count():
                item = self.prop_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self.prop_label = QLabel("Klicken Sie auf ein Element im Baum, um seine Eigenschaften zu sehen.")
            self.prop_label.setWordWrap(True)
            self.prop_layout.addRow(self.prop_label)
            self._clear_contact_highlight()          # auch die Hervorhebung einer Randbedingung zurücksetzen
            return
        self._baum_scroll_halten()                   # KB2 (N23)

        gewaehlt = self.setup_tree.selectionModel().selectedRows(0)
        if len(gewaehlt) > 1:                        # KB2 (N28): Mehrfachauswahl – keine Eigenschaften, Löschen für alle
            while self.prop_layout.count():
                layout_item = self.prop_layout.takeAt(0)
                if layout_item.widget():
                    layout_item.widget().deleteLater()
            self._clear_contact_highlight()
            self._bc_offen = None
            lbl = QLabel(f"<b>{len(gewaehlt)} Einträge gewählt.</b><br>Entf oder Rechtsklick → „Löschen“ löscht alle "
                         "gewählten Kontakte, Randbedingungen und Bauteile auf einmal (eine Rückfrage, Strg + Z nimmt es zurück).")
            lbl.setWordWrap(True)
            self.prop_layout.addRow(lbl)
            return

        idx = indexes[0].siblingAtColumn(0)
        item = self.setup_model.itemFromIndex(idx)
        data = item.data()

        # Clear existing
        while self.prop_layout.count():
            layout_item = self.prop_layout.takeAt(0)
            if layout_item.widget():
                layout_item.widget().deleteLater()
        self._clear_contact_highlight()
        self._bc_offen = None                        # TH1: nicht übernommene Eingabe des vorigen Feldes verfällt

        if kontakt_nummer(data) is not None:         # KB2 (N22): `contact_<i>` und die zweite Zeile `kontaktref_<i>` = derselbe Kontakt
            self._show_contact_properties(kontakt_nummer(data), item)
        elif str(data).startswith("part_") or str(data).startswith("mat_"):       # mat_i: Zeile „Werkstoff“ des Bauteils i
            self._show_part_properties(int(str(data).split("_")[1]))
        elif str(data).startswith("wteil_"):                # WB1 (N70): Wärmewert eines Bauteils → Eigenschaften des Bauteils
            from src.fenster.modellbaum import wteil_zerlegen
            _art, pi = wteil_zerlegen(data)
            if pi is not None:
                self._show_part_properties(pi)
        elif str(data) == "gravity":
            self._show_gravity_properties()
        elif str(data) == "luft_standard":                  # TW1 (N17): Standard-Konvektion an Luft
            self._show_luft_properties()
        elif str(data) == "gridframe":
            self._show_grid_frame_properties()
        elif str(data).startswith("bc_"):
            self._show_bc_properties(data, item)
        else:
            lbl = QLabel("Auswahl hat keine spezifischen Eigenschaften.")
            self.prop_layout.addRow(lbl)

    def _show_bc_properties(self, data, item, ziel=None, fenster=None):
        """Eigenschaften einer Lager-/Lastrandbedingung. Ohne `ziel`: im Eigenschaftsfeld der Seitenleiste (`prop_layout`).
        Mit `ziel` (QFormLayout) und `fenster` (BF2): im Bedienfenster – OK/Anwenden dort übernehmen die Änderung."""
        pl = ziel if ziel is not None else self.prop_layout
        bc_data = next((bc for bc in getattr(self, 'bcs', []) if bc.get("key") == data), None)
        if not bc_data:
            return None
        self._highlight_bc(bc_data)
        if bc_data.get("type") == "thermal":         # TM1: Wärme-Randbedingung hat ein eigenes Eigenschaftsfeld
            return self._show_waerme_properties(bc_data, item, ziel, fenster)
        
        is_support = bc_data.get("type") == "support"
        type_combo = QComboBox()
        if is_support:
            options = list(SUPPORT_TYPES)
            fuelle_typ_combo(type_combo, options)
            apply_support_tooltips(type_combo)
        else:
            options = list(FORCE_TYPES[:FORCE_RICHTUNG_IDX])         # „Betrag + Richtung“ gibt es nur beim Anlegen (VK1)
            fuelle_typ_combo(type_combo, options)

        self._select_bc_subtype(type_combo, options, bc_data.get("subtype"))

        if is_support:
            pl.addRow("Typ:", type_combo)
        else:
            LastartAuswahl(type_combo, pl, range(FORCE_RICHTUNG_IDX), "Lastart:")      # N64: wie im Fenster „Last definieren“
        _herkunft = LR.beschreibung(bc_data.get("kraft_richtung")) if not is_support else ""
        if _herkunft and LR.passt_zum_wert(bc_data.get("kraft_richtung"), bc_data.get("value")):
            _hl = QLabel("Angelegt als Betrag + Richtung: " + _herkunft + ". Die Komponenten unten sind daraus berechnet; "
                         "ändert man sie, gilt die Herkunft nicht mehr.")
            _hl.setWordWrap(True)
            _hl.setStyleSheet("color: #909090;")
            pl.addRow(_hl)
        _idx0 = type_combo.currentIndex()
        art0 = FORCE_ART[_idx0] if (not is_support and 0 <= _idx0 < len(FORCE_ART)) else "F"   # F16: Größenart des Wertes
        wert_lbl, vektor_lbl = QLabel(f"Wert ({UN.einheit(art0)}):"), QLabel(f"Vektor ({UN.einheit(art0)}):")
        
        val_input = QLineEdit()
        vec_layout = QHBoxLayout()
        val_x = QLineEdit(); val_y = QLineEdit(); val_z = QLineEdit()
        vec_layout.addWidget(QLabel("X:")); vec_layout.addWidget(val_x)
        vec_layout.addWidget(QLabel("Y:")); vec_layout.addWidget(val_y)
        vec_layout.addWidget(QLabel("Z:")); vec_layout.addWidget(val_z)
        vec_widget = QWidget(); vec_widget.setLayout(vec_layout)
        
        val = bc_data.get("value")
        if isinstance(val, list):
            for e_, v_ in zip((val_x, val_y, val_z), val):
                e_.setText("" if v_ is None else _eingabe_text(v_, art0))      # None = frei
        else:
            val_input.setText(_eingabe_text(val, art0) if isinstance(val, (int, float)) else str(val))
        end_info = {"f": None, "text": None, "n": 1}          # LS2: bei mehreren Schritten zeigt das Feld den Endwert wie der Baum
        if not is_support and isinstance(val, (int, float)) and bc_data.get("active", True):
            try:
                from src.fenster.lastschritte import ist_wert_zeile
                from src.bc_arten import schritt_faktor
                n_s_ = self.schrittzahl_modell()
                if n_s_ > 1 and ist_wert_zeile(bc_data):
                    f_ = float(schritt_faktor(bc_data, n_s_, n_s_))
                    if f_ not in (0.0, 1.0):
                        end_info.update(f=f_, n=n_s_)
                        val_input.setText(_eingabe_text(float(f"{float(val) * f_:.12g}"), art0))
                        end_info["text"] = val_input.text()
            except (TypeError, ValueError, KeyError):
                pass
            
        from src.ui.input_check import attach_check            # U2: ungültige Zahl sofort rot
        for _e, _n in ((val_input, "Wert"), (val_x, "X"), (val_y, "Y"), (val_z, "Z")):
            attach_check(_e, "zahl_leer_ok", _n)
        cyl_w, cyl_read = self._cyl_lock_widget(bc_data.get("cyl_lock"))
        remote_w, remote_read = self._remote_widget(bc_data.get("remote_point"), bc_data.get("remote_moment"))
        anb_last = self._anbindung_combo(bc_data.get("rp_kopplung"))        # LG2: Anbindung der Fernpunkt-Last
        if not is_support:
            def on_combo_change():
                idx_sel = type_combo.currentIndex()
                is_vec = idx_sel in FORCE_VECTOR_IDX
                zeile_zeigen(pl, val_input, not is_vec)          # BR1/U3: Zeile samt Beschriftung
                zeile_zeigen(pl, vec_widget, is_vec)
                zeile_zeigen(pl, remote_w, idx_sel in FORCE_POINT_LIKE_IDX)
                zeile_zeigen(pl, anb_last, idx_sel in FORCE_POINT_LIKE_IDX)
                if 0 <= idx_sel < len(FORCE_ART):
                    wert_lbl.setText(f"Wert ({UN.einheit(FORCE_ART[idx_sel])}):")
                    vektor_lbl.setText(f"Vektor ({UN.einheit(FORCE_ART[idx_sel])}):")
            type_combo.currentIndexChanged.connect(on_combo_change)
            on_combo_change()
            if end_info["f"] is not None:
                wert_lbl.setText(wert_lbl.text()[:-1] + f", Endwert nach {end_info['n']} Schritten):")
                val_input.setToolTip("Mehrere Lastschritte: gezeigt wird der Wert im letzten Schritt (Basiswert × Faktor), wie im "
                                     "Modellbaum. Eine Änderung gilt für diesen Endwert; die Schrittfaktoren bleiben.")
            pl.addRow(wert_lbl, val_input)
            pl.addRow(vektor_lbl, vec_widget)
            pl.addRow("Kraftangriff:", remote_w)
            pl.addRow("Anbindung:", anb_last)
            lc_spin = QSpinBox()
            lc_spin.setRange(1, 99)
            lc_spin.setValue(int(bc_data.get("load_case") or 1))
            lc_spin.setToolTip("Lastfall dieser Last (Lager und Schwerkraft gelten in allen Lastfällen).\n"
                               "„Rechnen“ rechnet alle Lastfälle nacheinander; Umschalten in der Auswertung.")
            if bc_data.get("load_cases"):
                lc_spin.setEnabled(False)
                lc_spin.setToolTip("Über die Lastfall-Tabelle festgelegt (Kachel „Lastfälle“)")
            pl.addRow("Lastfall:", lc_spin)
            on_combo_change()                                    # BR1/U3: jetzt, wo die Zeilen existieren
        else:
            pl = pl                                # BR1/U3: ganze Zeile (Beschriftung + Feld) ein-/ausblenden
            pl.addRow("Gesperrt:", cyl_w)
            zeile_zeigen(pl, cyl_w, type_combo.currentIndex() == SUPPORT_CYL_IDX)
            type_combo.currentIndexChanged.connect(lambda i: zeile_zeigen(pl, cyl_w, i == SUPPORT_CYL_IDX))
            bed_w, bed_read, _bf = self._bedding_widget(bc_data, float(self.material.get("E", 210000.0)))
            pl.addRow("Bettung:", bed_w)
            zeile_zeigen(pl, bed_w, type_combo.currentIndex() == SUPPORT_BED_IDX)
            type_combo.currentIndexChanged.connect(lambda i: zeile_zeigen(pl, bed_w, i == SUPPORT_BED_IDX))
            rp_w, rp_read = self._fernpunkt_widget(bc_data, self, fenster, bc_data.get("face_entries"))      # RP1/LG2
            pl.addRow("Fernpunkt / Gelenk:", rp_w)
            zeile_zeigen(pl, rp_w, type_combo.currentIndex() == SUPPORT_FERNPUNKT_IDX)
            type_combo.currentIndexChanged.connect(lambda i: zeile_zeigen(pl, rp_w, i == SUPPORT_FERNPUNKT_IDX))

        apply_btn = QPushButton("Anwenden")
        apply_btn.setObjectName("SuccessButton")
        
        def apply_changes():
            self._bc_offen = None
            if type_combo.currentIndex() >= len(options):
                QMessageBox.warning(self, "Typ unbekannt", "Der Typ dieser Randbedingung ist unbekannt – "
                                    "bitte einen gültigen Typ wählen.")
                return False
            bc_subtype = type_combo.currentData() or type_combo.currentText()
            extra = None
            if is_support:
                bc_type = "support"
                bc_val = 0
                bc_display = bc_subtype
                if type_combo.currentIndex() == SUPPORT_CYL_IDX:
                    extra = {"cyl_lock": cyl_read()}
                elif type_combo.currentIndex() == SUPPORT_BED_IDX:      # c = E/t oder direkt
                    try:
                        extra = bed_read()
                    except ValueError as e_:
                        QMessageBox.warning(self, "Bettung", str(e_) if str(e_) != "leer" else "Dicke bzw. Bettungsziffer eingeben.")
                        return False
                elif type_combo.currentIndex() == SUPPORT_FERNPUNKT_IDX:      # RP1
                    try:
                        extra = rp_read()
                    except ValueError as e_:
                        QMessageBox.warning(self, "Fernpunkt / Gelenk", str(e_) if "Fernpunkt" in str(e_) else "Bitte gültige Zahlen eingeben!")
                        return False
                    bc_display = self._fernpunkt_anzeige(extra)
            else:
                idx_sel = type_combo.currentIndex()
                bc_type = "displacement" if idx_sel in [4, 5] else "force"
                try:
                    art_sel = FORCE_ART[idx_sel]                  # F16: Eingabe in gewählter Einheit → intern
                    if idx_sel in [0, 2, 4, 6]:
                        bc_val = UN.intern(parse_number(val_input.text()), art_sel)
                        if end_info["f"] is not None and bc_subtype == bc_data.get("subtype"):
                            if val_input.text() == end_info["text"] and isinstance(bc_data.get("value"), (int, float)):
                                bc_val = bc_data["value"]                 # Endwert unverändert → Basiswert unverändert
                            else:
                                bc_val = float(f"{bc_val / end_info['f']:.12g}")    # neuer Endwert → Basiswert = Endwert / Faktor
                    else:
                        leer = None if idx_sel == 5 else 0.0     # Verschiebungsvektor: leer = Komponente frei
                        bc_val = [UN.intern(parse_number(t.text()), art_sel) if t.text().strip() else leer
                                  for t in (val_x, val_y, val_z)]
                    if idx_sel in FORCE_POINT_LIKE_IDX:
                        pt, mo = remote_read()
                        extra = {"remote_point": pt, "remote_moment": mo}
                        if anb_last.currentData() == "nachgiebig":
                            extra["rp_kopplung"] = "nachgiebig"
                    elif idx_sel in (FORCE_POINT_IDX, FORCE_EDGE_IDX):      # Laststelle bleibt erhalten
                        extra = {k: bc_data.get(k) for k in ("load_point", "load_edge") if bc_data.get(k) is not None}
                        if not extra:
                            extra = self._point_load_extra(idx_sel, bc_data.get("face_entries"))
                except ValueError:
                    QMessageBox.warning(self, "Fehler", "Bitte gültige Zahlen eingeben!")
                    return False
                _kr = bc_data.get("kraft_richtung")          # VK1: Herkunft bleibt, solange die Komponenten unverändert sind
                if _kr and idx_sel == 1 and isinstance(bc_val, list) and LR.passt_zum_wert(_kr, bc_val):
                    extra = dict(extra or {}, kraft_richtung=_kr)
                extra = dict(extra or {}, load_case=int(lc_spin.value()))
                    
            # Re-apply
            if bc_data["key"] in self.actors:
                for act in self.actors[bc_data["key"]]:
                    self.plotter.remove_actor(act)
                del self.actors[bc_data["key"]]
                
            # FIX: "faces" enthält CAD-Face-Objekte, _apply_bc_to_selection erwartet Dicts (Absturz)
            override_faces = bc_data.get("face_entries") or [
                {"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": bc_data.get("part_idx")}
                for f in bc_data.get("faces", [])]

            if is_support and type_combo.currentIndex() == SUPPORT_FERNPUNKT_IDX:
                bc_display = self._fernpunkt_anzeige(extra)                     # RP1: gesperrte Richtungen im Baum
            else:
                bc_display = bc_display_text(bc_type, bc_subtype, bc_val)
            item.setText(bc_tree_label(bc_type, bc_display))
            self._apply_bc_to_selection(bc_type, bc_subtype, bc_val, bc_display, override_faces=override_faces, existing_key=bc_data["key"], torque_center=bc_data.get("torque_center"),
                                        extra=extra)
            new_bc = next((b_ for b_ in self.bcs if b_.get("key") == bc_data["key"]), None)
            if new_bc is not None:                       # neu gezeichnete Randbedingung bleibt hervorgehoben
                self._highlight_bc(new_bc)
                item.setToolTip(bc_tooltip(new_bc))      # LG2: Einzelheiten im Tooltip, Baumtext kurz
            return True

        if fenster is not None:                          # BF2: im Bedienfenster übernehmen OK/Anwenden
            fenster.uebernehmen_setzen(apply_changes)
            return fenster
        apply_btn.clicked.connect(apply_changes)
        pl.addRow(apply_btn)

        # TH1 (Nutzerprüfung T09): Typ oder Wert geändert, aber „Anwenden“ nicht gedrückt → die Prüfliste vor dem
        # Rechnen meldet es und bietet „Übernehmen“ an (sonst rechnet z. B. „Gleitend“, obwohl „Fest“ im Feld steht)
        def offen(*_):
            self._bc_offen = {"key": bc_data["key"], "combo": type_combo, "apply": apply_changes}
        type_combo.currentIndexChanged.connect(offen)
        for _e in (val_input, val_x, val_y, val_z):
            _e.textEdited.connect(offen)

    def _highlight_bc(self, bc):
        """
        Angeklickte Randbedingung (Setup-Baum) gelb mit dicken Kanten zeigen, alle anderen blass – z.B. bei drei
        Symmetrie-Lagern sieht man so sofort, welche gemeint ist. Die vorhandenen Actors werden umgefärbt (kein
        zweites, deckungsgleiches Netz → kein Flimmern); _clear_bc_highlight stellt den Originalzustand wieder her.
        """
        self._clear_bc_highlight()
        saved = []
        for key, acts in self.actors.items():
            if not key.startswith("bc_"):
                continue
            for act in acts:
                prop = act.GetProperty()
                saved.append((act, prop.GetColor(), prop.GetEdgeColor(), prop.GetLineWidth(), prop.GetOpacity()))
                if key == bc.get("key"):
                    prop.SetColor(*self.BC_HIGHLIGHT_COLOR)
                    prop.SetEdgeColor(*self.BC_HIGHLIGHT_COLOR)
                    prop.SetLineWidth(max(prop.GetLineWidth(), 6.0))
                    prop.SetOpacity(1.0)
                else:
                    prop.SetOpacity(min(prop.GetOpacity(), self.BC_DIM_OPACITY))
        self._bc_highlight = saved
        n = len(bc.get("faces") or [])
        self.statusBar().showMessage(f"Hervorgehoben: {bc_tree_label(bc.get('type'), bc.get('display'))} "
                                     f"({n} Fläche{'n' if n != 1 else ''}) – gelb; übrige Randbedingungen blass")
        self.plotter.render()

    def _clear_bc_highlight(self):
        for act, color, edge, width, opacity in getattr(self, "_bc_highlight", None) or []:
            prop = act.GetProperty()
            prop.SetColor(*color)
            prop.SetEdgeColor(*edge)
            prop.SetLineWidth(width)
            prop.SetOpacity(opacity)
        if getattr(self, "_bc_highlight", None):
            self.plotter.render()
        self._bc_highlight = []
