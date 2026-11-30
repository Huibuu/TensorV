"""Werkstoffverhalten für den Exact-Modus (WD1, v5.1.0, Doku 52 § 5): linear | elastisch-plastisch (Kennlinie) |
hyperelastisch (Elastomer), Temperatur/Zustand aus den Datensätzen, Kennlinie und Parameter als Tabelle und Diagramm,
CSV laden, Kurvenanpassung mit Diagramm Versuch vs. Modell und Drucker-Prüfung. Aufruf aus dem Materialdialog
(`BauteileMixin.on_material`, Knopf „Verhalten …“). Werte in MPa (intern), unabhängig vom gewählten Einheitensystem."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from src import materials as MT
from src import werkstoff_anpassung as WA
from src.ui.diagramm import Diagramm, farbe

HINWEIS = "Nur im Exact-Modus wirksam; der Rapid-Modus rechnet linear mit E."


def _zahl(text):
    return float(str(text).strip().replace(",", "."))


class WerkstoffDialog(QDialog):
    """`mat`: Werkstoff-Dict (E, ν … und nichtlinearer Teil). Nach „OK“ liefert `ergebnis()` den nichtlinearen Teil
    (`materials.NL_FELDER`) und `e_vorschlag()` den Anfangsmodul eines hyperelastischen Werkstoffs (für den Rapid-Modus)."""

    def __init__(self, parent=None, mat=None, name=""):
        super().__init__(parent)
        self.setWindowTitle("Werkstoffverhalten" + (f" – {name}" if name else ""))
        self.resize(940, 620)
        self.mat = dict(mat or {})
        self.mat.update(MT.nichtlinear_teil(mat))
        self.E = float(self.mat.get("E", 210000.0))
        self.versuche = {}                              # {Art: (ε, P)} geladene Versuchsdaten (hyperelastisch)
        self._fuellt = False
        self._eigen = False                             # PL1 (N46): Kennlinie von Hand/Bilinear/CSV – ersetzt die Datensätze

        haupt = QVBoxLayout(self)
        kopf = QFormLayout()
        self.verhalten = QComboBox()
        for v in MT.VERHALTEN:
            self.verhalten.addItem(MT.VERHALTEN_TEXT[v], v)
        kopf.addRow("Verhalten:", self.verhalten)
        tz = QHBoxLayout()
        self.temp = QDoubleSpinBox()
        self.temp.setRange(-60.0, 300.0)
        self.temp.setDecimals(1)
        self.temp.setSuffix(" °C")
        self.zustand = QComboBox()
        self.temp_info = QLabel("")
        tz.addWidget(self.temp)
        tz.addWidget(self.zustand)
        tz.addWidget(self.temp_info, 1)
        kopf.addRow("Temperatur / Zustand:", tz)
        haupt.addLayout(kopf)
        hinweis = QLabel("Hinweis: " + HINWEIS)
        hinweis.setStyleSheet("color:#8a5a00;")
        haupt.addWidget(hinweis)
        self.quelle = QLabel("")                        # eine Zeile, voller Text als Tooltip
        self.quelle.setStyleSheet("color:#555; font-size:8pt;")
        self.quelle.setMaximumWidth(900)
        haupt.addWidget(self.quelle)

        self.seiten = QStackedWidget()
        self.seiten.addWidget(self._seite_linear())
        self.seiten.addWidget(self._seite_plastisch())
        self.seiten.addWidget(self._seite_hyper())
        haupt.addWidget(self.seiten, 1)
        self.knoepfe = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.knoepfe.accepted.connect(self._ok)
        self.knoepfe.rejected.connect(self.reject)
        haupt.addWidget(self.knoepfe)

        self._laden()
        self._anfang = self._stand()                    # WK1 (N69): geändert? (Materialdialog → „Manuell“)
        self.verhalten.currentIndexChanged.connect(self._verhalten_geaendert)
        self.temp.valueChanged.connect(self._temperatur_geaendert)
        self.zustand.currentIndexChanged.connect(self._temperatur_geaendert)

    # ------------------------------------------------------------------------------------------- Seiten
    def _seite_linear(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Linear-elastisch mit E und ν aus dem Materialdialog (in beiden Modi)."))
        lay.addStretch(1)
        return w

    def _seite_plastisch(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        links = QVBoxLayout()
        links.addWidget(QLabel("Kennlinie (isotrope Verfestigung): wahre Spannung – plastische Dehnung"))
        self.tab_pl = QTableWidget(0, 2)
        self.tab_pl.setHorizontalHeaderLabels(["wahre Spannung (MPa)", "plastische Dehnung (–)"])
        self.tab_pl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_pl.itemChanged.connect(lambda *_: (self._von_hand(), self._plastisch_aktualisieren()))
        self.tab_pl.setMinimumHeight(150)               # PL1 (N42): Punkte der Kurve immer sichtbar (nicht zusammengedrückt)
        links.addWidget(self.tab_pl, 1)
        zeilen = QHBoxLayout()
        plus, minus = QPushButton("Zeile +"), QPushButton("Zeile −")
        plus.clicked.connect(self._zeile_plus)
        minus.clicked.connect(self._zeile_minus)
        csv_ = QPushButton("CSV laden …")
        csv_.setToolTip("Zwei Spalten: Dehnung (–, oder % in der Kopfzeile) und Spannung (MPa), technisch oder wahr\n"
                        "(Auswahl daneben).\n"
                        "Wird in wahre Spannung und plastische Dehnung umgerechnet; die Anfangssteigung muss E treffen.")
        csv_.clicked.connect(self._csv_plastisch)
        self.kurve_pl = self._kurvenart_auswahl()
        for b in (plus, minus, csv_, self.kurve_pl):
            zeilen.addWidget(b)
        links.addLayout(zeilen)
        links.addWidget(self._kurvenart_info())
        self.info_pl = QLabel("")
        self.info_pl.setWordWrap(True)
        links.addWidget(self.info_pl)
        # PL1 (N41): feste Beschriftungen mit Einheit neben den Feldern (der Platzhalter verschwindet beim Tippen),
        # Beispielwerte als Platzhalter; A ausgeschrieben als Bruchdehnung in Prozent
        bil = QGridLayout()
        self.ed_re, self.ed_rm, self.ed_a = QLineEdit(), QLineEdit(), QLineEdit()
        self.ed_re.setObjectName("bilinear_re")
        self.ed_rm.setObjectName("bilinear_rm")
        self.ed_a.setObjectName("bilinear_a")
        for sp, (ed, txt, bsp, tipp) in enumerate((
                (self.ed_re, "Streckgrenze Re (MPa)", "z. B. 235", "Streckgrenze Re bzw. Rp0,2 in MPa (Datenblatt)."),
                (self.ed_rm, "Zugfestigkeit Rm (MPa)", "z. B. 360", "Zugfestigkeit Rm in MPa (Datenblatt)."),
                (self.ed_a, "Bruchdehnung A (%)", "z. B. 26",
                 "Bruchdehnung A in Prozent (Datenblatt), z. B. 26 für 26 % – nicht als Anteil (0,26)."))):
            lb = QLabel(txt)
            lb.setStyleSheet("font-size:8pt;")
            ed.setPlaceholderText(bsp)
            ed.setToolTip(tipp)
            ed.setMaximumWidth(110)
            bil.addWidget(lb, 0, sp)
            bil.addWidget(ed, 1, sp)
        for k, v in (("Re", self.ed_re), ("Rm", self.ed_rm)):
            if self.mat.get(k):
                v.setText(f"{float(self.mat[k]):g}")
        knopf = QPushButton("Bilinear aus Re, Rm, A")
        knopf.setToolTip("Kurzform vor allem für Metalle: technisch linear von Re bis Rm bei der Bruchdehnung A, in wahre\n"
                         "Werte umgerechnet (A enthält die Einschnürung – Verfestigung eher unterschätzt).\n"
                         "Kunststoffe: besser die Kennlinie der Werkstoffliste oder einen Zugversuch (CSV laden).\n"
                         "Die eigene Kennlinie ersetzt die Kennlinie der Werkstoffliste (auch bei anderen Temperaturen).")
        knopf.clicked.connect(self._bilinear)
        bil.addWidget(knopf, 1, 3)
        links.addLayout(bil)
        # WK1 (N66): Re, Rm, A sind technische Werte (Datenblatt), Tabelle und Diagramm wahre – mit der Zahl erklärt
        self.bil_erklaerung = QLabel("")
        self.bil_erklaerung.setObjectName("bilinear_erklaerung")
        self.bil_erklaerung.setWordWrap(True)
        self.bil_erklaerung.setStyleSheet("color:#555; font-size:8pt;")
        links.addWidget(self.bil_erklaerung)
        for ed in (self.ed_re, self.ed_rm, self.ed_a):
            ed.textChanged.connect(self._bilinear_erklaeren)
        self._bilinear_erklaeren()
        self.befund_pl = QLabel("")
        self.befund_pl.setWordWrap(True)
        links.addWidget(self.befund_pl)
        lay.addLayout(links, 2)
        self.dia_pl = Diagramm("wahre Dehnung (–)", "wahre Spannung (MPa)", legende=True, dateiname="kennlinie")
        self.k_pl = self.dia_pl.linie("Kennlinie", farbe(0), marker="o", groesse=5)
        self.k_csv = self.dia_pl.linie("Versuch (wahr)", farbe(1), strich=True, breite=1.5, legende=False)
        lay.addWidget(self.dia_pl, 3)
        return w

    def _seite_hyper(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        links = QVBoxLayout()
        form = QFormLayout()
        self.modell = QComboBox()
        for m in WA.MODELLE:
            self.modell.addItem(WA.MODELLE_TEXT[m], m)
        self.ogden_n = QSpinBox()
        self.ogden_n.setRange(1, 3)
        self.ed_k = QLineEdit(f"{WA.K_STANDARD:g}")
        self.ed_k.setToolTip("Kompressionsmodul K (MPa) für D1 = 2/K; gefüllte Gummimischungen ≈ 2000 MPa.")
        self.ed_shore = QLineEdit(f"{self.mat['shore_a']:g}" if self.mat.get("shore_a") else "")
        self.ed_shore.setPlaceholderText("Shore A")
        shore_k = QPushButton("Neo-Hooke aus Shore A")
        shore_k.setToolTip("E nach Gent (1958) aus der Shore-A-Härte, C10 = E/6 (Richtwert, etwa ±20 %).")
        shore_k.clicked.connect(self._aus_shore)
        sz = QHBoxLayout()
        sz.addWidget(self.ed_shore)
        sz.addWidget(shore_k)
        form.addRow("Modell:", self.modell)
        form.addRow("Ogden-Terme N:", self.ogden_n)
        form.addRow("Kompressionsmodul K (MPa):", self.ed_k)
        form.addRow("Härte:", sz)
        links.addLayout(form)
        self.tab_hy = QTableWidget(0, 2)
        self.tab_hy.setHorizontalHeaderLabels(["Parameter", "Wert (MPa bzw. –)"])
        self.tab_hy.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab_hy.itemChanged.connect(lambda *_: self._hyper_aktualisieren())
        links.addWidget(self.tab_hy, 1)
        lade = QHBoxLayout()
        for art in WA.ARTEN:
            b = QPushButton(f"{WA.ARTEN_TEXT[art]} …")
            b.setToolTip("CSV: Dehnung (–, oder % in der Kopfzeile) und Spannung (MPa), technisch (Nennspannung) oder\n"
                         "wahr – Auswahl daneben; angepasst wird an technische Werte (wahre werden umgerechnet).")
            b.clicked.connect(lambda _=False, a=art: self._csv_hyper(a))
            lade.addWidget(b)
        self.kurve_hy = self._kurvenart_auswahl()
        lade.addWidget(self.kurve_hy)
        links.addLayout(lade)
        links.addWidget(self._kurvenart_info())
        self.info_hy = QLabel("")
        self.info_hy.setWordWrap(True)
        links.addWidget(self.info_hy)
        self.knopf_anpassen = QPushButton("Anpassen (kleinste Quadrate)")
        self.knopf_anpassen.clicked.connect(self.anpassen)
        links.addWidget(self.knopf_anpassen)
        self.befund_hy = QLabel("")
        self.befund_hy.setWordWrap(True)
        links.addWidget(self.befund_hy)
        lay.addLayout(links, 2)
        self.dia_hy = Diagramm("technische Dehnung (–)", "Nennspannung (MPa)", legende=True, dateiname="hyperelastisch")
        self.k_hy = {}
        for i, art in enumerate(WA.ARTEN):                 # Punkte = Versuch, Linie = Modell (Legende nur die Linien)
            self.k_hy[art] = (self.dia_hy.linie(f"Versuch {WA.ARTEN_TEXT[art]}", farbe(i), marker="o", groesse=6,
                                                linie=False, legende=False),
                              self.dia_hy.linie(WA.ARTEN_TEXT[art], farbe(i), breite=2.0))
        lay.addWidget(self.dia_hy, 3)
        self.modell.currentIndexChanged.connect(self._modell_geaendert)
        self.ogden_n.valueChanged.connect(self._modell_geaendert)
        return w

    # ------------------------------------------------------------------------------------------- Laden/Anzeigen
    def _laden(self):
        self._fuellt = True
        v = MT.verhalten(self.mat)
        self.verhalten.setCurrentIndex(MT.VERHALTEN.index(v))
        self.seiten.setCurrentIndex(MT.VERHALTEN.index(v))
        Ts, zs = MT.temperaturen(self.mat)
        hat = bool(Ts)
        self.temp.setEnabled(hat)
        self.zustand.clear()
        self.zustand.addItems(zs)
        self.zustand.setEnabled(len(zs) > 1)
        self.temp.setValue(float(self.mat.get("temperatur", 23.0 if 23.0 in Ts or not Ts else Ts[0])))
        if self.mat.get("zustand") in zs:
            self.zustand.setCurrentText(self.mat["zustand"])
        self.temp_info.setText(("Daten bei " + ", ".join(f"{t:g}" for t in Ts) + " °C") if hat else "keine Datensätze")
        hm = self.mat.get("hyper_modell") or "neo_hooke"
        self.modell.setCurrentIndex(WA.MODELLE.index(hm))
        p = self.mat.get("hyper_parameter") or {}
        if hm == "ogden" and p:
            self.ogden_n.setValue(max(1, WA.ogden_n(p)))
        if p.get("D1"):
            self.ed_k.setText(f"{2.0 / p['D1']:g}")
        self._fuellt = False
        if hat:
            self._temperatur_geaendert()
        self._tabelle_pl_setzen(self.mat.get("kennlinie") or [])
        self._tabelle_hy_setzen(p)
        self._quelle_zeigen()

    def _stand(self):
        """Vom Anwender änderbare Angaben (Verhalten, Temperatur/Zustand, Kennlinie, hyperelastische Parameter)."""
        try:
            hyper = (self._modell_name(), sorted(self._parameter_tabelle().items()))
        except (KeyError, ValueError, AttributeError):
            hyper = None
        return (self.verhalten.currentIndex(), round(float(self.temp.value()), 6), self.zustand.currentText(),
                [[round(float(a), 9), round(float(b), 12)] for a, b in self._kennlinie_tabelle()], hyper, self._eigen)

    def geaendert(self):
        """WK1 (N69): Hat der Anwender seit dem Öffnen etwas geändert? (Sonst bleibt der Werkstoff der Liste gewählt.)"""
        return self._stand() != self._anfang

    def _quelle_zeigen(self):
        teile = []
        ds = MT.datensatz(self.mat, self.mat.get("temperatur"), self.mat.get("zustand")) \
            if self.mat.get("temperatur_daten") else {}
        if ds.get("quelle") or self.mat.get("quelle"):
            teile.append("Quelle: " + (ds.get("quelle") or self.mat.get("quelle")))
        if self.mat.get("hinweis"):
            teile.append("Hinweis: " + self.mat["hinweis"])
        kurz = " · ".join(t if len(t) <= 110 else t[:107] + " …" for t in teile)
        self.quelle.setText(kurz + ("  (Maus darüber: voller Text)" if kurz != " · ".join(teile) else ""))
        self.quelle.setToolTip("\n\n".join(teile))

    def _verhalten_geaendert(self):
        i = self.verhalten.currentIndex()
        self.seiten.setCurrentIndex(i)
        v = MT.VERHALTEN[i]
        if v == "elastisch_plastisch" and not self._kennlinie_tabelle() and self.mat.get("Re"):
            self.ed_re.setText(f"{float(self.mat['Re']):g}")
        if v == "hyperelastisch" and self.tab_hy.rowCount() == 0:
            self._modell_geaendert()

    def _temperatur_geaendert(self):
        if self._fuellt or not self.mat.get("temperatur_daten") or self._eigen:
            return
        neu = MT.datensatz_anwenden(self.mat, self.temp.value(), self.zustand.currentText() or None)
        ds = MT.datensatz(neu, self.temp.value(), self.zustand.currentText() or None)
        self.mat = neu
        self.E = float(neu.get("E", self.E))
        info = f"E = {self.E:.4g} MPa"
        if ds.get("ausserhalb"):
            info += " – außerhalb der Daten: nächster Datensatz verwendet"
        self.temp_info.setText(info)
        self._tabelle_pl_setzen(neu.get("kennlinie") or [])
        self._quelle_zeigen()

    # ------------------------------------------------------------------------------------------- elastisch-plastisch
    def _tabelle_pl_setzen(self, k):
        self.tab_pl.blockSignals(True)
        self.tab_pl.setRowCount(0)
        for s, e in k:
            r = self.tab_pl.rowCount()
            self.tab_pl.insertRow(r)
            self.tab_pl.setItem(r, 0, QTableWidgetItem(f"{s:.6g}"))
            self.tab_pl.setItem(r, 1, QTableWidgetItem(f"{e:.6g}"))
        self.tab_pl.blockSignals(False)
        self._plastisch_aktualisieren()

    def _kennlinie_tabelle(self):
        out = []
        for r in range(self.tab_pl.rowCount()):
            a, b = self.tab_pl.item(r, 0), self.tab_pl.item(r, 1)
            try:
                out.append([_zahl(a.text()), _zahl(b.text())])
            except (AttributeError, ValueError):
                continue
        return out

    def _zeile_plus(self):
        k = self._kennlinie_tabelle()
        k.append([k[-1][0] * 1.05, k[-1][1] + 0.01] if k else [float(self.mat.get("Re") or 100.0), 0.0])
        self._von_hand()
        self._tabelle_pl_setzen(k)

    def _zeile_minus(self):
        if self.tab_pl.rowCount():
            self._von_hand()
            self.tab_pl.removeRow(self.tab_pl.rowCount() - 1)
            self._plastisch_aktualisieren()

    def _von_hand(self):
        """PL1 (N46): Die Kennlinie wurde im Dialog erzeugt oder geändert (Bilinear, CSV, Tabelle). Sie ist ab jetzt die
        Kennlinie des Werkstoffs und ersetzt die Datensätze der Werkstoffliste (`ergebnis` lässt sie weg) – vorher
        überschrieb beim nächsten Öffnen und beim Rechnen im Modus Exact der Datensatz die eigene Kurve wieder."""
        if self._fuellt or self._eigen:
            return
        self._eigen = True
        if self.mat.get("temperatur_daten"):
            self.temp.setEnabled(False)
            self.zustand.setEnabled(False)
            self.temp_info.setText("eigene Kennlinie – ersetzt die Kennlinie der Werkstoffliste (für alle Temperaturen)")

    def _plastisch_aktualisieren(self):
        k = self._kennlinie_tabelle()
        befunde = MT.kennlinie_pruefen(k, self.E) if k else ["Kennlinie leer – Bilinear, CSV oder Tabelle füllen."]
        self.befund_pl.setText("In Ordnung: Kennlinie (monoton, Fließbeginn bei ε_pl = 0)." if not befunde
                               else "Problem: " + " ".join(befunde))
        self.befund_pl.setStyleSheet("color:#1a7f37;" if not befunde else "color:#b42318;")
        if k:
            a = np.asarray(k, float)
            ew = np.concatenate([[0.0], a[:, 1] + a[:, 0] / self.E])     # wahre Gesamtdehnung = ε_pl + σ/E
            sw = np.concatenate([[0.0], a[:, 0]])
            self.k_pl.setze(ew, sw)
            # Ausschnitt: bis zum Dreifachen des vorletzten Punkts (der ideal-plastische Rest bis ε_pl 0,5 staucht sonst
            # die Kurve an die y-Achse)
            x_hi = float(ew[-1]) if len(ew) < 3 else min(float(ew[-1]), max(3.0 * float(ew[-2]), 0.02))
            self.dia_pl.bereich(x=(0.0, x_hi * 1.02), y=(0.0, float(sw.max()) * 1.08 or 1.0))
        else:
            self.k_pl.clear()
            self.dia_pl.getPlotItem().enableAutoRange()

    def bilinear_befund(self):
        """PL1 (N41): verständliche Meldung zu den Feldern der Kurzform (None = in Ordnung) – mit eingegebenem Wert und
        Einheit; A in Prozent."""
        werte = {}
        for k, ed, txt in (("Re", self.ed_re, "Streckgrenze Re (MPa)"), ("Rm", self.ed_rm, "Zugfestigkeit Rm (MPa)"),
                           ("A", self.ed_a, "Bruchdehnung A (%)")):
            try:
                werte[k] = _zahl(ed.text())
            except ValueError:
                return f"Bitte {txt} als Zahl eingeben (z. B. Re 235, Rm 360, A 26)."
        re_, rm, a = werte["Re"], werte["Rm"], werte["A"]

        def z(x, f="g"):
            return format(x, f).replace(".", ",")
        if re_ <= 0:
            return f"Streckgrenze Re = {z(re_)} MPa: erwartet größer als 0."
        if rm < re_:
            return (f"Zugfestigkeit Rm = {z(rm)} MPa ist kleiner als die Streckgrenze Re = {z(re_)} MPa – "
                    "erwartet Rm ≥ Re.")
        el = 100.0 * re_ / self.E
        if a <= el:
            hinweis = (f" Haben Sie A als Anteil eingegeben? Dann {z(100 * a)} eintragen (= {z(100 * a)} %)."
                       if 0 < a < 1 and 100 * a > el else "")
            return (f"Bruchdehnung A = {z(a)} % ist nicht größer als die elastische Dehnung bei Re "
                    f"(Re/E = {z(re_)}/{z(self.E)} = {z(el, '.3g')} %). A bitte in Prozent eingeben, z. B. 26 für 26 %."
                    + hinweis)
        return None

    def bilinear_erklaerung(self):
        """WK1 (N66): Satz unter der Kurzform – Re, Rm, A technisch (Datenblatt), Tabelle/Diagramm wahr, mit Zahl
        (σ_wahr = Rm·(1 + A)); ohne gültige Eingabe mit einem Beispiel."""
        def z(x):
            return f"{x:.4g}".replace(".", ",")
        try:
            rm, a = _zahl(self.ed_rm.text()), _zahl(self.ed_a.text())
            ok = rm > 0 and a > 0
        except ValueError:
            ok = False
        if not ok:
            rm, a = 360.0, 26.0
        bsp = (f"Rm {z(rm)} MPa technisch → {z(rm * (1.0 + a / 100.0))} MPa wahr bei A {z(a)} %"
               + ("" if ok else " (Beispiel)"))
        return ("Re, Rm und A sind technische Werte (Datenblatt: Kraft/Ausgangsquerschnitt). Tabelle und Diagramm zeigen "
                f"wahre Werte (Kraft/aktueller Querschnitt, σ_wahr = σ·(1 + ε)): {bsp}.")

    def _bilinear_erklaeren(self, *_):
        self.bil_erklaerung.setText(self.bilinear_erklaerung())

    def _bilinear(self):
        befund = self.bilinear_befund()
        if befund:
            QMessageBox.warning(self, "Bilinear aus Re, Rm, A", befund)
            return
        try:
            k = MT.kennlinie_bilinear(self.E, _zahl(self.ed_re.text()), _zahl(self.ed_rm.text()),
                                      _zahl(self.ed_a.text()) / 100.0)
        except ValueError as e:
            QMessageBox.warning(self, "Bilinear aus Re, Rm, A", str(e) or "Bitte Re, Rm und A eingeben.")
            return
        self._von_hand()
        self._tabelle_pl_setzen(k)

    def lade_plastisch_technisch(self, eps, sig):
        """Technische Versuchskurve übernehmen (Prüfung der Anfangssteigung, Umrechnung in die Kennlinie)."""
        befunde = MT.kennlinie_pruefen(None, self.E, technisch=(eps, sig))
        k = MT.kennlinie_aus_technisch(eps, sig, self.E)
        ew, sw = MT.technisch_zu_wahr(eps, sig)
        self.k_csv.setze(ew, sw)
        self._von_hand()
        self._tabelle_pl_setzen(k)
        if befunde:
            self.befund_pl.setText("Problem: " + " ".join(befunde + MT.kennlinie_pruefen(k, self.E)))
            self.befund_pl.setStyleSheet("color:#b42318;")
        return befunde

    @staticmethod
    def _kurvenart_auswahl():
        c = QComboBox()
        for a, t in (("technisch", "Daten: technisch"), ("wahr", "Daten: wahr")):
            c.addItem(t, a)
        c.setToolTip("Art der Werte in der CSV-Datei – bitte angeben, sie lässt sich aus den Zahlen nicht sicher erkennen.\n"
                     "technisch: Kraft/Ausgangsquerschnitt, Längenänderung/Ausgangslänge (Ausgabe der Prüfmaschine).\n"
                     "wahr: Kraft/aktueller Querschnitt, logarithmische Dehnung ln(1 + ε).\n"
                     "Das Programm rechnet selbst um (ε_w = ln(1 + ε), σ_w = σ·(1 + ε), Volumenkonstanz).")
        return c

    @staticmethod
    def _kurvenart_info():
        lb = QLabel("Daten: technisch = Kraft/Ausgangsquerschnitt F/A₀ und ΔL/L₀ (Ausgabe der Prüfmaschine) · "
                    "wahr = Kraft/aktueller Querschnitt F/A und ln(L/L₀). Umrechnung macht das Programm.")
        lb.setWordWrap(True)
        lb.setStyleSheet("color:#555; font-size:8pt;")
        return lb

    @staticmethod
    def _art_text(r):
        return ("Eingelesen als wahre Werte – vom Programm umgerechnet (ε = e^ε_w − 1, σ = σ_w·e^−ε_w)."
                if r["art"] == "wahr" else "Eingelesen als technische Werte – vom Programm umgerechnet "
                "(ε_w = ln(1 + ε), σ_w = σ·(1 + ε)).")

    def lade_plastisch_datei(self, pfad_oder_text):
        """Zugversuch aus CSV (technisch oder wahr nach Auswahl „Daten: …“) als Kennlinie übernehmen."""
        r = WA.kurve_lesen(pfad_oder_text, self.kurve_pl.currentData())
        eps, sig = r["eps"], r["sig"]
        if eps[0] > 0:
            eps, sig = np.concatenate([[0.0], eps]), np.concatenate([[0.0], sig])
        befunde = self.lade_plastisch_technisch(eps, sig)
        self.info_pl.setText(self._art_text(r))
        return r, befunde

    def _csv_plastisch(self):
        pfad, _ = QFileDialog.getOpenFileName(self, "Zugversuch laden", "", "CSV (*.csv *.txt);;Alle Dateien (*)")
        if not pfad:
            return
        try:
            self.lade_plastisch_datei(pfad)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "CSV laden", str(e))

    # ------------------------------------------------------------------------------------------- hyperelastisch
    def _modell_name(self):
        return WA.MODELLE[self.modell.currentIndex()]

    def _modell_geaendert(self):
        if self._fuellt:
            return
        m = self._modell_name()
        self.ogden_n.setEnabled(m == "ogden")
        alt = self._parameter_tabelle()
        namen = WA.parameter_namen(m, self.ogden_n.value()) + WA.d_namen(m, self.ogden_n.value())
        std = {"C10": 0.5, "MU1": 1.0, "ALPHA1": 2.0}
        p = {k: alt.get(k, std.get(k, 0.0)) for k in namen}
        d = self._d_aus_k(m)
        for k in WA.d_namen(m, self.ogden_n.value()):
            p[k] = d.get(k, 0.0)
        self._tabelle_hy_setzen(p)

    def _d_aus_k(self, m=None):
        try:
            K = _zahl(self.ed_k.text())
        except ValueError:
            K = WA.K_STANDARD
        return WA.kompressibilitaet(m or self._modell_name(), K if K > 0 else WA.K_STANDARD, self.ogden_n.value())

    def _tabelle_hy_setzen(self, p):
        self.tab_hy.blockSignals(True)
        self.tab_hy.setRowCount(0)
        for k, v in p.items():
            r = self.tab_hy.rowCount()
            self.tab_hy.insertRow(r)
            it = QTableWidgetItem(k)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            self.tab_hy.setItem(r, 0, it)
            self.tab_hy.setItem(r, 1, QTableWidgetItem(f"{float(v):.6g}"))
        self.tab_hy.blockSignals(False)
        self._hyper_aktualisieren()

    def _parameter_tabelle(self):
        p = {}
        for r in range(self.tab_hy.rowCount()):
            try:
                p[self.tab_hy.item(r, 0).text()] = _zahl(self.tab_hy.item(r, 1).text())
            except (AttributeError, ValueError):
                continue
        return p

    def _hyper_aktualisieren(self, guete=None):
        m, p = self._modell_name(), self._parameter_tabelle()
        texte = []
        try:
            mu0 = WA.anfangs_schubmodul(m, p)
            texte.append(f"Anfangsschubmodul μ0 = {mu0:.4g} MPa, E0 = 3·μ0 = {3 * mu0:.4g} MPa (Rapid-Modus).")
            st = WA.drucker_pruefen(m, p)
            texte.append(WA.stabilitaet_text(st))
            ok = st["stabil"] and mu0 > 0
        except (KeyError, ValueError, ZeroDivisionError, FloatingPointError):
            texte.append("Problem: Parameter unvollständig.")
            ok = False
        for art, g in (guete or {}).items():
            texte.append(f"Güte {WA.ARTEN_TEXT[art]}: R² = {g['r2']:.4f}, mittlere Abweichung "
                         f"{g['abw_mittel_proz']:.2f} %, größte {g['abw_max_proz']:.2f} %")
        self.befund_hy.setText("\n".join(texte))
        self.befund_hy.setStyleSheet("color:#1a7f37;" if ok else "color:#b42318;")
        for art, (k_v, k_m) in self.k_hy.items():
            if art in self.versuche:
                eps, P = self.versuche[art]
                k_v.setze(eps, P)
                hi = float(np.max(eps))
            else:
                k_v.clear()
                hi = None
            if hi is None and self.versuche:
                k_m.clear()
                continue
            x = np.linspace(0.0, hi if hi else 1.0, 120)
            try:
                with np.errstate(all="ignore"):
                    k_m.setze(x, WA.nennspannung(m, p, art, x))
            except (KeyError, ValueError):
                k_m.clear()
        self.dia_hy.getPlotItem().enableAutoRange()

    def lade_versuch(self, art, eps, P):
        """Versuchsdaten einer Art übernehmen (auch für Prüfungen ohne Dateidialog)."""
        self.versuche[art] = (np.asarray(eps, float), np.asarray(P, float))
        self._hyper_aktualisieren()

    def _csv_hyper(self, art):
        pfad, _ = QFileDialog.getOpenFileName(self, f"Versuch {WA.ARTEN_TEXT[art]} laden", "",
                                              "CSV (*.csv *.txt);;Alle Dateien (*)")
        if not pfad:
            return
        try:
            self.lade_versuch_datei(art, pfad)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "CSV laden", str(e))

    def lade_versuch_datei(self, art, pfad_oder_text):
        """Versuch einer Art aus CSV (technisch oder wahr nach Auswahl „Daten: …“); angepasst wird an Nennspannungen."""
        r = WA.kurve_lesen(pfad_oder_text, self.kurve_hy.currentData())
        self.lade_versuch(art, r["eps"], r["sig"])
        self.info_hy.setText(f"{WA.ARTEN_TEXT[art]}: " + self._art_text(r))
        return r

    def anpassen(self):
        """Parameter des gewählten Modells an die geladenen Versuche anpassen."""
        if not self.versuche:
            QMessageBox.information(self, "Anpassen", "Bitte zuerst Versuchsdaten (CSV) laden.")
            return None
        m = self._modell_name()
        try:
            K = _zahl(self.ed_k.text())
            r = WA.anpassen(m, self.versuche, n=self.ogden_n.value(), K=K if K > 0 else WA.K_STANDARD)
        except ValueError as e:
            QMessageBox.warning(self, "Anpassen", str(e))
            return None
        self._tabelle_hy_setzen(r["parameter"])
        self._hyper_aktualisieren(r["guete"])
        return r

    def _aus_shore(self):
        try:
            E = WA.e_aus_shore_a(_zahl(self.ed_shore.text()))
        except ValueError as e:
            QMessageBox.warning(self, "Shore A", str(e) or "Bitte Shore-A-Härte eingeben.")
            return
        self.modell.setCurrentIndex(WA.MODELLE.index("neo_hooke"))
        p = {"C10": E / 6.0}
        p.update(self._d_aus_k("neo_hooke"))
        self._tabelle_hy_setzen(p)

    # ------------------------------------------------------------------------------------------- Ergebnis
    def ergebnis(self):
        """Nichtlinearer Teil des Werkstoffs (Schlüssel `materials.NL_FELDER`)."""
        v = MT.VERHALTEN[self.verhalten.currentIndex()]
        out = {k: self.mat[k] for k in ("temperatur_daten", "quelle", "hinweis", "shore_a") if self.mat.get(k)}
        if self._eigen and v == "elastisch_plastisch" and self.mat.get("temperatur_daten"):
            # PL1 (N46): eigene Kennlinie ersetzt die Datensätze der Werkstoffliste; Quelle und Hinweis der Liste gelten
            # für sie nicht mehr. E/ν des gewählten Datensatzes übernimmt der Materialdialog (`e_vorschlag`).
            for k in ("temperatur_daten", "quelle", "hinweis"):
                out.pop(k, None)
            out["quelle"] = "eigene Kennlinie (ersetzt die Kennlinie der Werkstoffliste)"
        if out.get("temperatur_daten"):
            out["temperatur"] = float(self.temp.value())
            if self.zustand.currentText():
                out["zustand"] = self.zustand.currentText()
        if v != "linear":
            out["verhalten"] = v
        k = self._kennlinie_tabelle()
        if k:
            out["kennlinie"] = k
        if v == "hyperelastisch":
            out["hyper_modell"] = self._modell_name()
            out["hyper_parameter"] = self._parameter_tabelle()
            try:
                out["shore_a"] = _zahl(self.ed_shore.text())
            except ValueError:
                pass
        return MT._nl_bereinigt(out, self.E)

    def e_vorschlag(self):
        """(E, ν) für den Rapid-Modus: bei hyperelastisch 3·μ0 und 0,49, bei Temperaturdaten E/ν des Datensatzes,
        sonst None."""
        v = MT.VERHALTEN[self.verhalten.currentIndex()]
        if v == "hyperelastisch":
            try:
                return 3.0 * WA.anfangs_schubmodul(self._modell_name(), self._parameter_tabelle()), 0.49
            except (KeyError, ValueError):
                return None
        if self.mat.get("temperatur_daten"):
            return float(self.mat.get("E", self.E)), float(self.mat.get("nu", 0.3))
        return None

    def _ok(self):
        v = MT.VERHALTEN[self.verhalten.currentIndex()]
        if v == "elastisch_plastisch":
            befunde = MT.kennlinie_pruefen(self._kennlinie_tabelle(), self.E)
            if befunde:
                QMessageBox.warning(self, "Kennlinie", " ".join(befunde))
                return
        if v == "hyperelastisch":
            try:
                st = WA.drucker_pruefen(self._modell_name(), self._parameter_tabelle())
                mu0 = WA.anfangs_schubmodul(self._modell_name(), self._parameter_tabelle())
            except (KeyError, ValueError):
                QMessageBox.warning(self, "Hyperelastisch", "Parameter unvollständig.")
                return
            if mu0 <= 0:
                QMessageBox.warning(self, "Hyperelastisch", "Anfangsschubmodul ≤ 0 – Parameter prüfen.")
                return
            if not st["stabil"]:
                antwort = QMessageBox.question(self, "Hyperelastisch", WA.stabilitaet_text(st) +
                                               "\n\nTrotzdem übernehmen?")
                if antwort != QMessageBox.Yes:
                    return
        self.accept()
