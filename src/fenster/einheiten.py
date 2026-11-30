"""Einheiten des Hauptfensters (N3, A3, F16): Einheitensystem wählen, Beschriftungen und Anzeige umstellen.
Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

from src import units as UN
from src.fenster.hilfen import bc_anzeige


class EinheitenMixin:
    # ------------------------------------------------------------------ Einheiten (F16)
    def _units_beschriften(self):
        """Einheiten stehen unter Einstellungen → Einheiten …; die Statuszeile zeigt das aktive System (B1)."""
        s = UN.aktuell()
        text = f"{s['laenge']}, {s['kraft']}, {s['spannung']}, {s['moment']}"
        tip = ("<b>Einheiten</b><br>Einheitensystem der Eingaben und Anzeigen (Länge, Kraft, Spannung, Moment).<br>"
               f"Aktuell: {text}<br>Gerechnet und gespeichert wird immer in mm, N, MPa – nur die Oberfläche rechnet um.<br>"
               "Ändern: Einstellungen → Einheiten …")
        self.units_action.setToolTip(tip)
        if getattr(self, "units_label", None) is None:
            self.units_label = QLabel()
            self.statusBar().addPermanentWidget(self.units_label)
        self.units_label.setText(f"Einheiten: {text}")
        self.units_label.setToolTip(tip)

    def on_units(self):
        """Dialog Einheiten: je Größenart eine Auswahl, dazu zwei Vorgaben."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Einheiten")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Einheiten der Eingaben und Anzeigen. Intern wird immer in mm, N, MPa gerechnet und gespeichert;\n"
                             "das gewählte System wird mit dem Projekt gespeichert. Schwerkraft bleibt in m/s²."))
        form = QFormLayout()
        combos = {}
        for key, (titel, wahl) in UN.WAHL.items():
            cb = QComboBox()
            cb.addItems(wahl)
            cb.setCurrentText(UN.aktuell()[key])
            combos[key] = cb
            form.addRow(titel + ":", cb)
        lay.addLayout(form)
        vorgaben = QHBoxLayout()
        for text, sys_ in (("Standard (mm, N, MPa, Nm)", UN.STANDARD),
                           ("Meter-System (m, kN, GPa, Nm)", {"laenge": "m", "kraft": "kN", "spannung": "GPa", "moment": "Nm"})):
            b = QPushButton(text)
            b.clicked.connect(lambda *_, s=sys_: [combos[k].setCurrentText(v) for k, v in s.items()])
            vorgaben.addWidget(b)
        lay.addLayout(vorgaben)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QDialog.Accepted:
            self.set_units({k: cb.currentText() for k, cb in combos.items()})

    def set_units(self, system):
        """Einheitensystem setzen (Dict {'laenge','kraft','spannung','moment'}, None = Standard) und die Oberfläche
        anpassen. Rückgabe: True, wenn sich das System geändert hat. Solver, Projektwerte und Python-Schnittstelle
        bleiben in mm, N, MPa."""
        if not UN.setze(system):
            return False
        self._units_geaendert()
        return True

    def _units_geaendert(self):
        """Beschriftungen, Felder und Anzeigen nach einem Wechsel des Einheitensystems neu aufbauen."""
        self._last_load_values = {}
        for bc in self.bcs:
            if bc.get("type") != "support":
                bc["display"] = bc_anzeige(bc)
        self._units_beschriften()
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        try:
            self.update_voxel_estimate()
        except Exception:                                        # noqa: BLE001 – ohne Modell nichts zu schätzen
            pass
        idx = self.setup_tree.currentIndex()
        if idx.isValid():                                        # geöffnetes Eigenschaftsformular neu aufbauen
            self.on_tree_selection(self.setup_tree.selectionModel().selection(), None)
        self._results_units_geaendert()
        self.setWindowModified(True)
        s = UN.aktuell()
        self.statusBar().showMessage(f"Einheiten: {s['laenge']}, {s['kraft']}, {s['spannung']}, {s['moment']}")

    def _results_units_geaendert(self):
        """Ergebnisanzeige im neuen System (Farbskala, Ergebnisart, Marken) neu aufbauen – nur die Darstellung."""
        if getattr(self, "computed_displacements", None) is None or not self.actors.get("voxel"):
            return
        self._geom_key = None                                    # volle Darstellung neu, Ergebnisfläche bleibt im Cache
        if self.use_custom_clim.isChecked():                     # Min/Max der manuellen Skala gelten nur in der alten Einheit
            self.use_custom_clim.blockSignals(True)
            self.use_custom_clim.setChecked(False)
            self.use_custom_clim.blockSignals(False)
        self._rebuild_result_selectors()
        self.update_results_visualization()
        self._update_result_warnings()                          # RR2: Warntexte (auch im Bericht) in der neuen Einheit
