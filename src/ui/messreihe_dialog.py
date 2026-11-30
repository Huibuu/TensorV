"""Fenster „Messwerte exportieren“ (ME1, N110): Auswahl von Messpunkten, Messlinien und Größen, alle Stellungen oder eine,
Excel (.xlsx) oder CSV, Vorschau der Diagramme (Punkte: Größe über Weg bzw. Kraft aus den Lastbedingungen; Linien: gewählte
Stellungen übereinander, Knopf „Gleichmäßig verteilen + Max/Min“). Die Rechnung steht in `postprocessing/messreihe.py`."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QTabWidget, QVBoxLayout, QWidget)

from src.postprocessing import messreihe as MR
from src.ui.diagramm import Diagramm, polster


def _liste(eintraege, vorgewaehlt=()):
    lw = QListWidget()
    lw.setMaximumHeight(62)
    for text, daten in eintraege:
        it = QListWidgetItem(text)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if daten in vorgewaehlt or not vorgewaehlt else Qt.Unchecked)
        it.setData(Qt.UserRole, daten)
        lw.addItem(it)
    return lw


def _gewaehlt(lw):
    return [lw.item(i).data(Qt.UserRole) for i in range(lw.count()) if lw.item(i).checkState() == Qt.Checked]


class MessreiheDialog(QDialog):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setWindowTitle("Messwerte exportieren")
        self.setModal(False)
        self.resize(1240, 720)
        self.D = None
        self._schluessel = None
        wurzel = QHBoxLayout(self)

        links_w = QWidget()
        links_w.setFixedWidth(360)
        links = QVBoxLayout(links_w)
        links.setContentsMargins(0, 0, 0, 0)
        wurzel.addWidget(links_w, 0)
        gb = QGroupBox("Messpunkte")
        l = QVBoxLayout(gb)
        self.punkt_liste = _liste([(f"{p['name']} – {p['text']}", p["name"]) for p in mw.messpunkte()])
        l.addWidget(self.punkt_liste)
        links.addWidget(gb)
        gb = QGroupBox("Messlinien")
        l = QVBoxLayout(gb)
        self.linien_liste = _liste([(f"{pf['name']}", pf["name"]) for pf in getattr(mw, "pfade", [])])
        l.addWidget(self.linien_liste)
        links.addWidget(gb)
        gb = QGroupBox("Größen")
        l = QVBoxLayout(gb)
        aktiv = mw.result_combo.currentText()
        self.groessen_liste = _liste([(t, t) for t in mw.messreihe_groessen()], vorgewaehlt=(aktiv,))
        self.groessen_liste.setMaximumHeight(110)
        l.addWidget(self.groessen_liste)
        links.addWidget(gb)

        gb = QGroupBox("Welche Stellungen in die Datei")
        l = QVBoxLayout(gb)
        self.alle_rb = QRadioButton("Alle Stellungen und Lastschritte")
        self.eine_rb = QRadioButton("Nur eine Stellung:")
        self.alle_rb.setChecked(True)
        self.stell_combo = QComboBox()
        self.stell_combo.setEnabled(False)
        self.eine_rb.toggled.connect(self.stell_combo.setEnabled)
        l.addWidget(self.alle_rb)
        l.addWidget(self.eine_rb)
        l.addWidget(self.stell_combo)
        links.addWidget(gb)
        self.stell_keys, self.stell_info = mw.messreihe_stellungen()
        for s in self.stell_keys:
            self.stell_combo.addItem(MR.stellungstext(s, self.stell_info), s)
        if self.stell_keys:
            self.stell_combo.setCurrentIndex(len(self.stell_keys) - 1)

        zeile = QHBoxLayout()
        zeile.addWidget(QLabel("Format:"))
        self.format_combo = QComboBox()
        if MR.xlsx_verfuegbar():
            self.format_combo.addItem("Excel-Datei (.xlsx)", "xlsx")
        self.format_combo.addItem("CSV (öffnet in Excel, eine Datei je Punkt/Linie)", "csv")
        zeile.addWidget(self.format_combo, 1)
        links.addLayout(zeile)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        links.addWidget(self.info)
        links.addStretch(1)
        knoepfe = QHBoxLayout()
        self.export_knopf = QPushButton("Exportieren …")
        self.export_knopf.setDefault(True)
        self.export_knopf.clicked.connect(lambda _checked=False: self.exportieren())
        zu = QPushButton("Schließen")
        zu.clicked.connect(self.close)
        knoepfe.addWidget(self.export_knopf)
        knoepfe.addWidget(zu)
        links.addLayout(knoepfe)

        rechts = QVBoxLayout()
        wurzel.addLayout(rechts, 1)
        kopf = QHBoxLayout()
        kopf.addWidget(QLabel("Vorschau – Größe:"))
        self.vorschau_groesse = QComboBox()
        kopf.addWidget(self.vorschau_groesse, 1)
        self.vorschau_knopf = QPushButton("Vorschau berechnen")
        self.vorschau_knopf.setToolTip("Rechnet die Werte aller gewählten Punkte, Linien und Größen über alle Stellungen "
                                       "(einige Sekunden, bei großen Netzen länger) und zeigt sie hier.")
        self.vorschau_knopf.clicked.connect(self.vorschau)
        kopf.addWidget(self.vorschau_knopf)
        rechts.addLayout(kopf)
        self.reiter = QTabWidget()
        rechts.addWidget(self.reiter, 1)

        self.punkt_seite = QWidget()
        ps = QVBoxLayout(self.punkt_seite)
        z = QHBoxLayout()
        z.addWidget(QLabel("x-Achse:"))
        self.x_combo = QComboBox()
        self.x_combo.currentIndexChanged.connect(lambda *_: self._punkt_zeichnen())
        z.addWidget(self.x_combo, 1)
        ps.addLayout(z)
        self.punkt_platz = QVBoxLayout()
        ps.addLayout(self.punkt_platz, 1)
        self.punkt_hinweis = QLabel("")
        ps.addWidget(self.punkt_hinweis)
        self.reiter.addTab(self.punkt_seite, "Messpunkte")

        self.linien_seite = QWidget()
        ls = QVBoxLayout(self.linien_seite)
        z = QHBoxLayout()
        z.addWidget(QLabel("Linie:"))
        self.linie_combo = QComboBox()
        self.linie_combo.currentIndexChanged.connect(lambda *_: self._linie_zeichnen())
        z.addWidget(self.linie_combo, 1)
        self.verteilen_knopf = QPushButton("Gleichmäßig verteilen + Max/Min")
        self.verteilen_knopf.setToolTip("Wählt bis zu 5 gleichmäßig über alle Stellungen verteilte sowie die Stellungen mit dem "
                                        "kleinsten und größten Wert der Linie.")
        self.verteilen_knopf.clicked.connect(self.verteilen)
        z.addWidget(self.verteilen_knopf)
        ls.addLayout(z)
        mitte = QHBoxLayout()
        self.linien_stellungen = _liste([(MR.stellungstext(s, self.stell_info), s) for s in self.stell_keys],
                                        vorgewaehlt=(self.stell_keys[-1:] or [None]))
        self.linien_stellungen.setMaximumHeight(16777215)
        self.linien_stellungen.setMaximumWidth(230)
        self.linien_stellungen.itemChanged.connect(lambda *_: self._linie_zeichnen())
        mitte.addWidget(self.linien_stellungen)
        self.linien_platz = QVBoxLayout()
        mitte.addLayout(self.linien_platz, 1)
        ls.addLayout(mitte, 1)
        self.reiter.addTab(self.linien_seite, "Messlinien")
        self.reiter.setTabEnabled(0, self.punkt_liste.count() > 0)
        self.reiter.setTabEnabled(1, self.linien_liste.count() > 0)
        if self.punkt_liste.count() == 0:
            self.reiter.setCurrentIndex(1)
        self._info_text()

    # ------------------------------------------------------------------ Daten
    def _auswahl(self):
        punkte = [p for p in self.mw.messpunkte() if p["name"] in _gewaehlt(self.punkt_liste)]
        linien = [{"name": pf["name"], "p0": pf["p0"], "p1": pf["p1"], "art": pf.get("art")}
                  for pf in getattr(self.mw, "pfade", []) if pf["name"] in _gewaehlt(self.linien_liste)]
        groessen = _gewaehlt(self.groessen_liste)
        return punkte, linien, groessen

    def _info_text(self, text=None):
        self.info.setText(text or "Der Export enthält alle gewählten Punkte und Linien. Die Linien stehen vollständig in der "
                                  "Datei, auch wenn das Diagramm nur einige Stellungen zeigt.")

    def daten(self):
        """Gesamtdaten für die aktuelle Auswahl (zwischengespeichert, solange die Auswahl gleich bleibt)."""
        punkte, linien, groessen = self._auswahl()
        if not (punkte or linien):
            raise ValueError("Bitte mindestens einen Messpunkt oder eine Messlinie wählen.")
        if not groessen:
            raise ValueError("Bitte mindestens eine Größe wählen.")
        schl = (tuple(p["name"] for p in punkte), tuple(l["name"] for l in linien), tuple(groessen),
                getattr(self.mw, "_result_version", 0))
        if self.D is None or self._schluessel != schl:
            def fortschritt(i, n, g):
                self._info_text(f"Rechne Größe {i + 1} von {n}: {g} …")
                QApplication.processEvents()
            self.D = self.mw.messreihe_sammeln(groessen, punkte, linien, fortschritt=fortschritt)
            self._schluessel = schl
            self._info_text()
        return self.D

    # ------------------------------------------------------------------ Vorschau
    def vorschau(self):
        try:
            D = self.daten()
        except ValueError as e:
            QMessageBox.information(self, "Messwerte exportieren", str(e))
            return None
        alt = self.vorschau_groesse.currentText()
        self.vorschau_groesse.blockSignals(True)
        self.vorschau_groesse.clear()
        for g in D["groessen"]:
            self.vorschau_groesse.addItem(MR._kopf(*g), g[0])
        i = self.vorschau_groesse.findText(alt)
        self.vorschau_groesse.setCurrentIndex(max(0, i))
        self.vorschau_groesse.blockSignals(False)
        try:
            self.vorschau_groesse.currentIndexChanged.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.vorschau_groesse.currentIndexChanged.connect(lambda *_: (self._punkt_zeichnen(), self._linie_zeichnen()))
        self.x_combo.blockSignals(True)
        self.x_combo.clear()
        for l in D["lasten"]:
            self.x_combo.addItem(MR._kopf(l[0], l[1]), l[0])
        self.x_combo.addItem("Stellung (laufende Nummer)", "Stellung")
        self.x_combo.blockSignals(False)
        self.linie_combo.blockSignals(True)
        self.linie_combo.clear()
        for ln in D["linien"]:
            self.linie_combo.addItem(ln["name"], ln["name"])
        self.linie_combo.blockSignals(False)
        # Stellungen der Linienauswahl nach den tatsächlich gerechneten Schlüsseln der Größe neu aufbauen
        self.linien_stellungen.blockSignals(True)
        sel = set(_gewaehlt(self.linien_stellungen))
        self.linien_stellungen.clear()
        for s in D["stellungen"]:
            it = QListWidgetItem(MR.stellungstext(s, D["info"]))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if s in sel else Qt.Unchecked)
            it.setData(Qt.UserRole, s)
            self.linien_stellungen.addItem(it)
        if not sel and D["stellungen"]:
            self.linien_stellungen.item(self.linien_stellungen.count() - 1).setCheckState(Qt.Checked)
        self.linien_stellungen.blockSignals(False)
        self.reiter.setTabEnabled(0, bool(D["punkte"]))
        self.reiter.setTabEnabled(1, bool(D["linien"]))
        if D["linien"] and not D["punkte"]:
            self.reiter.setCurrentIndex(1)
        elif D["punkte"]:
            self.reiter.setCurrentIndex(0)
        self._punkt_zeichnen()
        self._linie_zeichnen()
        return D

    @staticmethod
    def _leeren(layout):
        while layout.count():
            w = layout.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _punkt_zeichnen(self):
        D = self.D
        self._leeren(self.punkt_platz)
        self.punkt_hinweis.setText("")
        if not D or not D["punkte"] or not D["groessen"]:
            return
        g = self.vorschau_groesse.currentData() or D["groessen"][0][0]
        einh = next((e for n, e in D["groessen"] if n == g), "")
        x_name = self.x_combo.currentData()
        dia = None
        for i, p in enumerate(D["punkte"]):
            x, y, x_titel, hinweis = MR.punkt_diagramm(D, p["name"], g, x_name)
            if dia is None:
                dia = Diagramm(x_titel, MR._kopf(g, einh), legende=True, dateiname="messpunkte")
                self.punkt_hinweis.setText(hinweis)
            k = dia.linie(p["name"], breite=2.0, marker="o", groesse=5)
            ok = np.isfinite(x) & np.isfinite(y)
            k.setze(x[ok], y[ok])
        self.punkt_platz.addWidget(dia)

    def _linie_zeichnen(self):
        D = self.D
        self._leeren(self.linien_platz)
        if not D or not D["linien"] or not D["groessen"]:
            return
        g = self.vorschau_groesse.currentData() or D["groessen"][0][0]
        einh = next((e for n, e in D["groessen"] if n == g), "")
        name = self.linie_combo.currentData() or D["linien"][0]["name"]
        keys = _gewaehlt(self.linien_stellungen)
        dia = Diagramm(f"Weg [{D['einheit_weg']}]", MR._kopf(g, einh), legende=True, dateiname="messlinie")
        lo, hi = np.inf, -np.inf
        for beschr, weg, w in MR.linien_diagramm(D, name, g, keys):
            ok = np.isfinite(w)
            if not ok.any():
                continue
            dia.linie(beschr, breite=2.0).setze(np.asarray(weg)[ok], np.asarray(w)[ok])
            lo, hi = min(lo, float(np.nanmin(w))), max(hi, float(np.nanmax(w)))
        if np.isfinite(lo):
            dia.bereich(y=polster(lo, hi))
        self.linien_platz.addWidget(dia)

    def verteilen(self):
        """Knopf „Gleichmäßig verteilen + Max/Min“: Auswahl der Stellungen für die angezeigte Linie."""
        if self.D is None:
            if self.vorschau() is None:
                return
        D = self.D
        if not D["linien"]:
            return
        g = self.vorschau_groesse.currentData() or D["groessen"][0][0]
        name = self.linie_combo.currentData() or D["linien"][0]["name"]
        keys, maxima = MR.linien_extrema(D, name, g)
        wahl = set(MR.gleichmaessig_mit_extrema(keys, maxima, 5))
        self.linien_stellungen.blockSignals(True)
        for i in range(self.linien_stellungen.count()):
            it = self.linien_stellungen.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in wahl else Qt.Unchecked)
        self.linien_stellungen.blockSignals(False)
        self._linie_zeichnen()

    # ------------------------------------------------------------------ Export
    def tabellen(self):
        D = self.daten()
        nur = self.stell_combo.currentData() if self.eine_rb.isChecked() else None
        return MR.bauen_tabellen(D, nur)

    def exportieren(self, pfad=None):
        try:
            tabellen, diagramme = self.tabellen()
        except ValueError as e:
            QMessageBox.information(self, "Messwerte exportieren", str(e))
            return None
        art = self.format_combo.currentData()
        if pfad is None:
            filt = "Excel-Datei (*.xlsx)" if art == "xlsx" else "CSV (*.csv)"
            pfad, _ = QFileDialog.getSaveFileName(self, "Messwerte speichern", "messwerte." + art, filt)
        if not pfad:
            return None
        try:
            dateien = MR.tabellen_schreiben(pfad, tabellen, diagramme if art == "xlsx" else None)
        except Exception as e:                                                       # noqa: BLE001
            QMessageBox.warning(self, "Messwerte exportieren", f"Die Datei konnte nicht geschrieben werden:\n{e}")
            return None
        self.mw.statusBar().showMessage("Messwerte gespeichert: " + "; ".join(dateien))
        return dateien
