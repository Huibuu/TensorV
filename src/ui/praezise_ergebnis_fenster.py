"""
Fenster zum Ergebnis der Exact-Rechnung (PR8, Doku 51 § 11): Kraft-Weg-Diagramm mit CSV-Export.

Die Zahlen kommen aus `src/postprocessing/praezise_auswertung.py` (Kanäle über der Lastschritt-Zeit); das Diagramm ist das
gemeinsame `src/ui/diagramm.py` (pyqtgraph, MIT). Werte und Achsentitel stehen im gewählten Einheitensystem.
"""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

from src.postprocessing import praezise_auswertung as PA
from src.ui.diagramm import Diagramm, farbe, polster


class KraftWegFenster(QDialog):
    """Frei bewegliches Fenster: Größe auf der x- und der y-Achse wählen (Weg, Kraft, Lagerreaktion, Kontakt-, Schrauben-
    kraft, Lastschritt-Zeit), mehrere Kurven übereinander, CSV und Bild speichern. `lastfaelle`: {Nummer: Titel};
    `erg_holen()` liefert das aktuelle PraeziseErgebnis (ändert es sich, wird neu gelesen)."""

    def __init__(self, parent, erg, lastfaelle, lastfall=None, titel="Kraft-Weg (Exact)", fein_callback=None):
        super().__init__(parent)
        self.setWindowTitle(titel)
        self.setWindowFlag(Qt.Tool, True)
        self.resize(760, 560)
        self.erg = erg
        self._titel = dict(lastfaelle)
        self._kan = {}
        self._fein = fein_callback
        self._kurven = []                                  # [(x_name, y_name, lastfall)]
        lay = QVBoxLayout(self)
        zeile = QHBoxLayout()
        self.lf_combo = QComboBox()
        for k, t in sorted(self._titel.items()):
            self.lf_combo.addItem(t, k)
        if lastfall is not None and self.lf_combo.findData(lastfall) >= 0:
            self.lf_combo.setCurrentIndex(self.lf_combo.findData(lastfall))
        self.x_combo, self.y_combo = QComboBox(), QComboBox()
        for lbl, w in (("Lastfall:", self.lf_combo), ("x:", self.x_combo), ("y:", self.y_combo)):
            zeile.addWidget(QLabel(lbl))
            zeile.addWidget(w, 1)
        lay.addLayout(zeile)
        self.lf_combo.setVisible(len(self._titel) > 1)
        zeile.itemAt(0).widget().setVisible(len(self._titel) > 1)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.dia = Diagramm("", "", legende=True, dateiname="kraft_weg")
        lay.addWidget(self.dia, 1)
        knoepfe = QHBoxLayout()
        self.add_btn = QPushButton("Kurve hinzufügen")
        self.add_btn.setToolTip("Eine weitere Kurve beginnen (z. B. Lagerkraft und Lastkraft übereinander): sie startet als Kopie\n"
                                "der Auswahl und folgt danach den Auswahlfeldern; frühere Kurven bleiben stehen")
        self.reset_btn = QPushButton("Zurücksetzen")
        self.csv_btn = QPushButton("Als CSV speichern …")
        self.bild_btn = QPushButton("Als Bild speichern …")
        self.fein_btn = QPushButton("Feinere Kurve rechnen …")
        self.fein_btn.setToolTip("Neu rechnen mit allen Inkrementen (ein Punkt je Inkrement); Rechenzeit etwa 2–3-fach")
        self.fein_btn.setVisible(False)
        for b in (self.add_btn, self.reset_btn, self.csv_btn, self.bild_btn, self.fein_btn):
            knoepfe.addWidget(b)
        self.fein_btn.clicked.connect(lambda *_: self._fein() if self._fein is not None else None)
        lay.addLayout(knoepfe)
        self.lf_combo.currentIndexChanged.connect(lambda *_: self._lastfall_gewechselt())
        self.x_combo.currentIndexChanged.connect(lambda *_: self._ersetzen())
        self.y_combo.currentIndexChanged.connect(lambda *_: self._ersetzen())
        self.add_btn.clicked.connect(lambda *_: self._hinzufuegen())
        self.reset_btn.clicked.connect(lambda *_: self._zuruecksetzen())
        self.csv_btn.clicked.connect(lambda *_: self.csv_speichern())
        self.bild_btn.clicked.connect(lambda *_: self.dia.bild_speichern())
        self._lastfall_gewechselt()

    # ------------------------------------------------------------------ Kanäle
    def lastfall(self):
        return self.lf_combo.currentData()

    def _lastfall_gewechselt(self):
        self._kan = PA.kanaele(self.erg, self.lastfall())
        namen = list(self._kan)
        for c in (self.x_combo, self.y_combo):
            c.blockSignals(True)
            c.clear()
            c.addItems(namen)
            c.blockSignals(False)
        wege = [n for n in namen if self._kan[n]["art"] == "weg" and "Betrag" not in n]
        kraefte = [n for n in namen if self._kan[n]["art"] in ("kraft", "lager", "kontakt", "schraube")]
        if wege and kraefte:
            x, y = wege[0], kraefte[0]
        else:
            x, y = PA.ZEIT, (kraefte[0] if kraefte else namen[-1])
        self.x_combo.setCurrentText(x)
        self.y_combo.setCurrentText(y)
        self._ersetzen()

    # ------------------------------------------------------------------ Kurven
    def _auswahl(self):
        return (self.x_combo.currentText(), self.y_combo.currentText(), self.lastfall())

    def _ersetzen(self):
        """Auswahl geändert: die zuletzt hinzugefügte Kurve folgt der Auswahl (frühere bleiben stehen)."""
        if self._kurven:
            self._kurven[-1] = self._auswahl()
        else:
            self._kurven = [self._auswahl()]
        self._zeichnen()

    def _zuruecksetzen(self):
        self._kurven = [self._auswahl()]
        self._zeichnen()

    def _hinzufuegen(self):
        """Neue Kurve beginnen: sie startet als Kopie der Auswahl; danach Größen ändern."""
        self._kurven.append(self._auswahl())
        self._zeichnen()

    def _zeichnen(self):
        for k in self.dia.kurven():
            k.entfernen()
        if not self._kurven:
            return
        xs, ys, fl = [], [], []
        einheiten = set()
        for i, (xn, yn, lf) in enumerate(self._kurven):
            kan = self._kan if lf == self.lastfall() else PA.kanaele(self.erg, lf)
            if xn not in kan or yn not in kan:
                continue
            x, y = PA.kurve(kan, xn, yn)
            fx, fy = PA._einheit_faktor(kan[xn]["einheit"])[0], PA._einheit_faktor(kan[yn]["einheit"])[0]
            x, y = x * fx, y * fy
            name = yn + (f" – {self._titel[lf]}" if len(self._titel) > 1 else "")
            self.dia.linie(name, farbe(i), breite=2.0, marker="o", groesse=5).setze(x, y)
            xs.append(x)
            ys.append(y)
            einheiten.add((xn, yn))
        x0, y0 = self._kurven[0][0], self._kurven[0][1]
        kan0 = self._kan
        pi = self.dia.getPlotItem()
        stil = {"color": "#444444", "font-size": "9pt"}
        pi.setLabel("bottom", PA.achsenbeschriftung(x0, kan0[x0]["einheit"]), **stil)
        mehr = len({yn for _, yn, _ in self._kurven}) > 1
        einh_y = {kan0[yn]["einheit"] for _, yn, _ in self._kurven if yn in kan0}
        if mehr and len(einh_y) == 1:
            kopf = "Kraft" if "N" in einh_y else "Wert"
            pi.setLabel("left", PA.achsenbeschriftung(kopf, einh_y.pop()), **stil)
        else:
            pi.setLabel("left", PA.achsenbeschriftung(y0, kan0[y0]["einheit"]), **stil)
        allx = np.concatenate(xs) if xs else np.zeros(0)
        ally = np.concatenate(ys) if ys else np.zeros(0)
        if len(allx) and np.isfinite(allx).any():
            self.dia.bereich(x=polster(float(np.nanmin(allx)), float(np.nanmax(allx))),
                             y=polster(float(np.nanmin(ally)), float(np.nanmax(ally))))
        lf = self.lastfall()
        lfk = self.erg.lastfall(lf)
        n = len(lfk.verlauf or [])
        grob = n <= len(lfk.schritte) and len(lfk.schritte) < 6
        self.info.setText(f"{self._titel.get(lf, '')}: {len(lfk.schritte)} Lastschritt(e), {n} Ausgabepunkte im Verlauf"
                          + (" – die Kraft einer vorgegebenen Last folgt aus Wert × Lastfaktor" if n else " – kein Verlauf gespeichert")
                          + (". Die Kurve hat nur einen Punkt je Lastschritt („Zwischenergebnisse: nur Schrittenden“)." if grob else ""))
        self.fein_btn.setVisible(bool(grob and self._fein is not None))

    # ------------------------------------------------------------------ Ausgabe
    def csv_speichern(self, pfad=None):
        if pfad is None:
            pfad, _ = QFileDialog.getSaveFileName(self, "Kraft-Weg als CSV", "kraft_weg.csv", "CSV (*.csv)")
            if not pfad:
                return None
        gruppen = {}
        for xn, yn, lf in self._kurven:
            gruppen.setdefault(lf, []).append((xn, yn))
        if len(gruppen) == 1:
            lf, paare = next(iter(gruppen.items()))
            PA.kurven_csv(PA.kanaele(self.erg, lf), paare, pfad)
        else:                                              # mehrere Lastfälle: Kanalnamen mit Lastfallnummer
            kan = {}
            paare = []
            for lf, ps in gruppen.items():
                k = PA.kanaele(self.erg, lf)
                for xn, yn in ps:
                    kan[f"LF{lf} {xn}"] = dict(k[xn], name=f"LF{lf} {xn}")
                    kan[f"LF{lf} {yn}"] = dict(k[yn], name=f"LF{lf} {yn}")
                    paare.append((f"LF{lf} {xn}", f"LF{lf} {yn}"))
            PA.kurven_csv(kan, paare, pfad)
        return pfad
