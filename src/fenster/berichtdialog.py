"""Dialog „Rechenbericht anpassen“ (D2, Doku 49 § 8): Ergebnisgrößen, Lastfälle, Nahaufnahmen und Verformung für den angepassten Bericht wählen."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from src import units as UN
from src.postprocessing.bericht import SAFETY_NAME, VERSCHIEBUNG, VM

_GRUPPEN = (("Verschiebung", "Verschiebung"), ("Verdrehung", "Verschiebung"), ("Hauptspannung", "Hauptspannungen"),
            ("Spannung", "Spannungen"), ("Hauptdehnung", "Hauptdehnungen"), ("Dehnung", "Dehnungen"),
            ("Sicherheit", "Festigkeit"), ("Auslastung", "Festigkeit"), ("Kontakt", "Kontakt"))


def gruppe_von(name):
    """Gruppe einer Ergebnisgröße für die Auswahlliste (nach dem Namensanfang)."""
    for anfang, gr in _GRUPPEN:
        if str(name).startswith(anfang):
            return gr
    return "Weitere"


class BerichtDialog(QDialog):
    """Auswahl für `bericht.erstelle_benutzer`. `optionen()` liefert groessen, lastfaelle, nahaufnahmen und verformung."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.setWindowTitle("Rechenbericht anpassen")
        self.setMinimumWidth(460)
        self._fenster = fenster
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Gewählte Größen werden im Bericht mit Bild, Min/Max-Flaggen und den Nahaufnahmen der schlimmsten Stellen "
                             "gezeigt – zusätzlich oder statt Von-Mises. Die Verschiebung (Verformung) ist immer dabei."))

        box = QGroupBox("Ergebnisgrößen")
        bl = QVBoxLayout(box)
        self.baum = QTreeWidget()
        self.baum.setHeaderHidden(True)
        self.baum.setMinimumHeight(260)
        gruppen = {}
        vorhanden = [fenster.result_combo.itemText(i) for i in range(fenster.result_combo.count())]
        for name in vorhanden:
            gn = gruppe_von(name)
            if gn not in gruppen:
                gruppen[gn] = QTreeWidgetItem(self.baum, [gn])
                gruppen[gn].setFlags(Qt.ItemIsEnabled)
                gruppen[gn].setExpanded(gn in ("Verschiebung", "Spannungen", "Festigkeit"))
            it = QTreeWidgetItem(gruppen[gn], [UN.feld_anzeigename(name)])
            it.setData(0, Qt.UserRole, name)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            standard = name in (VERSCHIEBUNG, VM, SAFETY_NAME)
            it.setCheckState(0, Qt.Checked if standard else Qt.Unchecked)
            if name == VERSCHIEBUNG:
                it.setFlags(Qt.ItemIsEnabled)                       # Verformung ist immer im Bericht
                it.setToolTip(0, "Die Verformung ist immer im Bericht")
        bl.addWidget(self.baum)
        zeile = QHBoxLayout()
        for text, fn in (("Alle", self._alle), ("Keine", self._keine), ("Wie Standardbericht", self._standard)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            zeile.addWidget(b)
        zeile.addStretch(1)
        bl.addLayout(zeile)
        lay.addWidget(box)

        self.lastfaelle = QListWidget()
        res = (dict.fromkeys(fenster.praezise_ergebnis.lastfaelle) if fenster._praezise_anzeige_aktiv()
               else getattr(fenster, "load_case_results", None) or {})
        if len(res) > 1:
            gb = QGroupBox("Lastfälle")
            gl = QVBoxLayout(gb)
            for k in sorted(res):
                it = QListWidgetItem(fenster._load_case_title(k))
                it.setData(Qt.UserRole, int(k))
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked)
                self.lastfaelle.addItem(it)
            self.lastfaelle.setMaximumHeight(110)
            gl.addWidget(self.lastfaelle)
            lay.addWidget(gb)

        self.nah = QCheckBox("Nahaufnahmen der schlimmsten Stellen je Größe (bis zu 4, Rahmen in der Übersicht)")
        self.nah.setChecked(True)
        lay.addWidget(self.nah)

        zv = QHBoxLayout()
        zv.addWidget(QLabel("Verformung in den Bildern:"))
        self.verf = QComboBox()
        self.verf.addItem("wahre Verformung, nicht überhöht (empfohlen)", "wahr")
        self.verf.addItem("automatisch überhöht (Faktor steht im Bericht)", "auto")
        self.verf.addItem(f"wie im Fenster (Faktor {fenster.scale_spinbox.value()})", "fenster")
        self.verf.addItem("Faktor:", "faktor")
        zv.addWidget(self.verf)
        self.faktor = QSpinBox()
        self.faktor.setRange(1, 100000)
        self.faktor.setValue(max(int(fenster.scale_spinbox.value()), 10))
        self.faktor.setEnabled(False)
        self.verf.currentIndexChanged.connect(lambda _i: self.faktor.setEnabled(self.verf.currentData() == "faktor"))
        zv.addWidget(self.faktor)
        zv.addStretch(1)
        lay.addLayout(zv)

        tasten = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        tasten.button(QDialogButtonBox.Ok).setText("Bericht erstellen …")
        tasten.accepted.connect(self.accept)
        tasten.rejected.connect(self.reject)
        lay.addWidget(tasten)

    # ---------------------------------------------------------------- Auswahl
    def _items(self):
        for i in range(self.baum.topLevelItemCount()):
            g = self.baum.topLevelItem(i)
            for j in range(g.childCount()):
                yield g.child(j)

    def _setze(self, wahl):
        for it in self._items():
            if it.data(0, Qt.UserRole) != VERSCHIEBUNG:
                it.setCheckState(0, Qt.Checked if wahl(it.data(0, Qt.UserRole)) else Qt.Unchecked)

    def _alle(self):
        self._setze(lambda n: True)

    def _keine(self):
        self._setze(lambda n: False)

    def _standard(self):
        self._setze(lambda n: n in (VM, SAFETY_NAME))

    def waehle(self, namen):
        """Genau diese Größen anhaken (Verschiebung bleibt immer an)."""
        self._setze(lambda n: n in set(namen))

    def optionen(self):
        gr = [it.data(0, Qt.UserRole) for it in self._items() if it.checkState(0) == Qt.Checked or it.data(0, Qt.UserRole) == VERSCHIEBUNG]
        lf = [self.lastfaelle.item(i).data(Qt.UserRole) for i in range(self.lastfaelle.count())
              if self.lastfaelle.item(i).checkState() == Qt.Checked] or None
        v = self.verf.currentData()
        return {"groessen": gr, "lastfaelle": lf, "nahaufnahmen": self.nah.isChecked(),
                "verformung": int(self.faktor.value()) if v == "faktor" else v}
