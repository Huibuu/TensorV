"""
Gemeinsame Diagramm-Hilfe (QC1, v5.0.0): ein einheitliches Aussehen für alle Diagramme des Programms – Fortschrittsfenster
(Live-Kurven), Pfaddiagramme, Submodell-Vergleich, Konvergenzstudie. Ersetzt Qt Charts (nur GPL-3, Doku 50 § 2.3) durch
pyqtgraph (MIT, Doku 50): Zeichnen auf Qt-Basis, ohne weitere Abhängigkeiten außer NumPy.

Bedienung: Linke Maustaste verschieben, Mausrad zoomen, rechte Maustaste ziehen = getrennt in x/y zoomen, Doppelklick =
Ansicht zurücksetzen, Mausbewegung über einer Kurve zeigt den nächsten Punkt (x, y). Rechtsklick: Bild speichern, in die
Zwischenablage, Kurvendaten als CSV, Ansicht zurücksetzen. Live-Diagramme (maus=False) behalten ihre feste Achsenführung.

Einheiten: Die Aufrufer rechnen die Werte selbst in die gewählten Einheiten um (src/units.py, intern mm, N, MPa); hier
stehen nur die Beschriftungshilfen `weg_titel` und `titel`.
"""
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

from src import units as UN

FARBEN = ("#1f77b4", "#d62728", "#2ca02c", "#ff7f0e")          # wie bisher im Pfaddiagramm
HINTERGRUND = "#ffffff"
ACHSE = "#444444"
SCHRIFT_PT = 9

pg.setConfigOptions(antialias=True, foreground=ACHSE, background=HINTERGRUND)


def farbe(k):
    """k-te Standardfarbe (zyklisch)."""
    return FARBEN[int(k) % len(FARBEN)]


def weg_titel():
    """Achsentitel „Weg (mm)“ im gewählten Längeneinheitensystem."""
    return f"Weg ({UN.einheit('L')})"


def titel(text, art):
    """Achsentitel „Text (Einheit)“ für die Größenart `art` (L, F, S, … siehe src/units.py)."""
    return f"{text} ({UN.einheit(art)})"


def polster(lo, hi, anteil=0.05):
    """Achsenbereich mit Rand um [lo, hi]; bei lo == hi ein Rand von 5 % des Betrags (mindestens 0,05)."""
    lo, hi = float(lo), float(hi)
    pad = anteil * (hi - lo) if hi > lo else max(abs(hi), 1.0) * anteil
    return lo - pad, hi + pad


class _Achse(pg.AxisItem):
    """Achse mit Schrift in der Programmgröße; optional nur ganze Zahlen als Teilstriche (Iterationen)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ganzzahl = False
        self.enableAutoSIPrefix(False)                           # keine „(x0.001)“-Zusätze: Einheiten stehen im Titel
        self.setPen(pg.mkPen(ACHSE))
        self.setTextPen(pg.mkPen(ACHSE))
        f = QFont()
        f.setPointSize(SCHRIFT_PT)
        self.setStyle(tickFont=f, tickTextOffset=4)

    def tickValues(self, minVal, maxVal, size):
        if self.logMode:                                         # volle Dekaden, bei kleiner Höhe jede zweite, dritte …
            lo, hi = int(np.ceil(minVal - 1e-9)), int(np.floor(maxVal + 1e-9))
            schritt = max(1, int(np.ceil((maxVal - minVal) / max(size / 28.0, 1.0))))
            return [(float(schritt), [float(e) for e in range(lo, hi + 1) if e % schritt == 0])]
        ebenen = super().tickValues(minVal, maxVal, size * 1.6)[:1]     # nur Hauptteilstriche, etwas dichter als Standard
        if not self.ganzzahl:
            return ebenen
        neu = [(s, [v for v in vs if abs(v - round(v)) < 1e-9]) for s, vs in ebenen if s >= 1.0 - 1e-12]
        return neu or ebenen


    def logTickStrings(self, values, scale, spacing):
        return [f"1e{int(round(v)):+03d}" if abs(v - round(v)) < 1e-9 else "" for v in values]       # wie „%.0e“


class _Ansicht(pg.ViewBox):
    """ViewBox, deren Rechtsklickmenü das Diagramm selbst (deutsch) zeigt."""

    def __init__(self, menue):
        super().__init__()
        self._menue = menue

    def raiseContextMenu(self, ev):
        self._menue(ev.screenPos())


class Kurve:
    """Eine Kurve (Linie und/oder Punkte). Schnittstelle wie eine Datenreihe: append, clear, count, setze, daten.
    Die Zeichnung wird gesammelt aktualisiert (höchstens alle 40 ms), damit viele append() billig bleiben."""

    def __init__(self, diagramm, name="", farbe_="#1f77b4", breite=2.0, strich=False, alpha=255, marker=None,
                 groesse=9, linie=True, legende=True, hover=True):
        self._d = diagramm
        self.hover = bool(hover)
        self.name = name
        self.farbe = farbe_
        self._x = np.empty(64)
        self._y = np.empty(64)
        self._n = 0
        self._offen = False
        c = QColor(farbe_)
        c.setAlpha(int(alpha))
        pen = pg.mkPen(c, width=breite, style=Qt.DashLine if strich else Qt.SolidLine) if linie else None
        kw = {}
        if marker:
            kw = dict(symbol=marker, symbolSize=groesse, symbolBrush=pg.mkBrush(c), symbolPen=pg.mkPen(c))
        self.item = pg.PlotDataItem(pen=pen, connect="finite", name=(name if (legende and name) else None), **kw)
        diagramm.getPlotItem().addItem(self.item)

    # --- Daten
    def count(self):
        return self._n

    def daten(self):
        return self._x[:self._n].copy(), self._y[:self._n].copy()

    def clear(self):
        self._n = 0
        self._markieren()

    def append(self, x, y):
        if self._n >= len(self._x):
            self._x = np.resize(self._x, 2 * len(self._x))
            self._y = np.resize(self._y, 2 * len(self._y))
        self._x[self._n], self._y[self._n] = x, y
        self._n += 1
        self._markieren()

    def setze(self, x, y):
        """Alle Daten ersetzen (NaN = Lücke)."""
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        self._x, self._y, self._n = x.copy(), y.copy(), len(x)
        self.aktualisieren()

    def entfernen(self):
        self._d.getPlotItem().removeItem(self.item)
        self._d._kurven.remove(self)

    # --- Zeichnen
    def _markieren(self):
        if not self._offen:
            self._offen = True
            QTimer.singleShot(40, self.aktualisieren)

    def aktualisieren(self):
        self._offen = False
        x, y = self._x[:self._n].copy(), self._y[:self._n].copy()
        if self._d.y_log:
            y[y <= 0] = np.nan                                   # log-Achse: nicht darstellbar → Lücke
        try:
            self.item.setData(x, y)
        except RuntimeError:                                     # Diagramm schon gelöscht
            pass


class Diagramm(pg.PlotWidget):
    """Diagramm-Widget. `linie()` legt Kurven an, `bereich()` setzt die Achsen (und merkt sie für „Ansicht zurücksetzen“)."""

    def __init__(self, x_titel="", y_titel="", y_log=False, legende=False, maus=True, hover=True, dateiname="diagramm",
                 parent=None):
        self._kurven = []
        self.y_log = bool(y_log)
        self.dateiname = dateiname
        self._home = {"x": None, "y": None}
        self._hover = bool(hover)
        vb = _Ansicht(self._menue_zeigen)
        super().__init__(parent=parent, background=HINTERGRUND, viewBox=vb,
                         axisItems={"bottom": _Achse("bottom"), "left": _Achse("left")})
        pi = self.getPlotItem()
        pi.showGrid(x=True, y=True, alpha=0.18)
        pi.setMenuEnabled(True)
        pi.hideButtons()
        pi.layout.setContentsMargins(2, 2, 2, 2)
        if self.y_log:
            pi.setLogMode(x=False, y=True)
        stil = {"color": ACHSE, "font-size": f"{SCHRIFT_PT}pt"}
        if x_titel:
            pi.setLabel("bottom", x_titel, **stil)
        if y_titel:
            pi.setLabel("left", y_titel, **stil)
        self._legende = pi.addLegend(offset=(-8, 8), labelTextSize=f"{SCHRIFT_PT}pt", labelTextColor=ACHSE,
                                     brush=pg.mkBrush(255, 255, 255, 200), pen=pg.mkPen("#bbbbbb")) if legende else None
        vb.setMouseEnabled(x=bool(maus), y=bool(maus))
        self.setMinimumSize(160, 120)
        self._marke = pg.ScatterPlotItem(size=9, brush=None, pen=pg.mkPen("#222222", width=2))
        self._text = pg.TextItem(color="#222222", fill=pg.mkBrush(255, 255, 255, 220), border=pg.mkPen("#999999"))
        for it in (self._marke, self._text):
            vb.addItem(it, ignoreBounds=True)
            it.setVisible(False)
        self._text.setZValue(100)
        self.scene().sigMouseMoved.connect(self._maus)

    def sizeHint(self):
        return QSize(420, 260)

    # --- Aufbau
    def linie(self, name="", farbe_=None, breite=2.0, strich=False, alpha=255, marker=None, groesse=9, linie=True,
              legende=True, hover=True):
        """Neue Kurve. marker: None | 'o' (Kreis) | 's' (Quadrat) | 'd' (Raute); linie=False: nur Punkte;
        hover=False: bei Mausbewegung nicht als nächster Punkt anbieten (Hilfslinien, frühere Rechnungen)."""
        k = Kurve(self, name, farbe_ or farbe(len(self._kurven)), breite, strich, alpha, marker, groesse, linie, legende,
                  hover)
        self._kurven.append(k)
        return k

    def kurven(self):
        return list(self._kurven)

    def bereich(self, x=None, y=None):
        """Achsenbereiche (x: (lo, hi), y: (lo, hi) in Datenwerten; None = unverändert). Wird als „Home“ gemerkt."""
        if x is not None:
            self._home["x"] = (float(x[0]), float(x[1]))
        if y is not None:
            self._home["y"] = (float(y[0]), float(y[1]))
        self._home_setzen()

    def x_ganzzahl(self, an=True):
        """Teilstriche der x-Achse nur bei ganzen Zahlen (Iterationen)."""
        self.getPlotItem().getAxis("bottom").ganzzahl = bool(an)

    def achsentitel(self, richtung):
        """Achsentitel: 'x' oder 'y'."""
        return self.getPlotItem().getAxis("bottom" if richtung == "x" else "left").labelText

    def _home_setzen(self):
        vb = self.getPlotItem().vb
        if self._home["x"] is not None:
            vb.setXRange(*self._home["x"], padding=0)
        if self._home["y"] is not None:
            lo, hi = self._home["y"]
            if self.y_log:
                lo, hi = np.log10(max(lo, 1e-300)), np.log10(max(hi, 1e-300))
            vb.setYRange(lo, hi, padding=0)

    def ansicht_zuruecksetzen(self):
        if self._home["x"] is None and self._home["y"] is None:
            self.getPlotItem().autoRange()
        else:
            self._home_setzen()

    def aktualisieren(self):
        """Alle Kurven sofort zeichnen (sonst gesammelt nach höchstens 40 ms)."""
        for k in self._kurven:
            k.aktualisieren()

    # --- Mausbewegung: nächster Punkt
    def _maus(self, pos):
        if not self._hover:
            return
        vb = self.getPlotItem().vb
        if not vb.sceneBoundingRect().contains(pos):
            self._marke.setVisible(False)
            self._text.setVisible(False)
            return
        p = vb.mapSceneToView(pos)
        (x0, x1), (y0, y1) = vb.viewRange()
        bx, by = max(x1 - x0, 1e-300), max(y1 - y0, 1e-300)
        best = None
        for k in self._kurven:
            x, y = k.daten()
            if not k.hover or not len(x):
                continue
            yv = np.log10(np.where(y > 0, y, np.nan)) if self.y_log else y
            with np.errstate(invalid="ignore"):
                d = np.hypot((x - p.x()) / bx, (yv - p.y()) / by)
            if not np.isfinite(d).any():
                continue
            i = int(np.nanargmin(d))
            if best is None or d[i] < best[0]:
                best = (float(d[i]), k, float(x[i]), float(y[i]), float(yv[i]))
        if best is None or best[0] > 0.06:
            self._marke.setVisible(False)
            self._text.setVisible(False)
            return
        _, k, xv, yr, yv = best
        mehrere = len([q for q in self._kurven if q.count()]) > 1 and k.name
        self._text.setText((f"{k.name}\n" if mehrere else "") + f"x = {xv:.5g}\ny = {yr:.5g}")
        rechts = xv > 0.5 * (x0 + x1)
        self._text.setAnchor((1.0 if rechts else 0.0, 1.0))
        self._text.setPos(xv, yv)
        self._marke.setData([xv], [yv])
        self._marke.setVisible(True)
        self._text.setVisible(True)

    def mouseDoubleClickEvent(self, ev):
        super().mouseDoubleClickEvent(ev)
        if ev.button() == Qt.LeftButton and self.getPlotItem().vb.mouseEnabled()[0]:
            self.ansicht_zuruecksetzen()

    # --- Export
    def bild_speichern(self, pfad=None):
        """Diagramm als PNG speichern. Ohne Pfad: Dateidialog. Rückgabe: Pfad oder None."""
        if pfad is None:
            pfad, _ = QFileDialog.getSaveFileName(self, "Diagramm als Bild", f"{self.dateiname}.png", "PNG (*.png)")
            if not pfad:
                return None
        self._marke.setVisible(False)
        self._text.setVisible(False)
        self.grab().save(pfad)
        return pfad

    def csv_speichern(self, pfad=None):
        """Kurvendaten als CSV (Semikolon). Gleiche x-Werte aller Kurven: eine x-Spalte; sonst x/y-Paar je Kurve."""
        if pfad is None:
            pfad, _ = QFileDialog.getSaveFileName(self, "Kurvendaten als CSV", f"{self.dateiname}.csv", "CSV (*.csv)")
            if not pfad:
                return None
        with open(pfad, "w", encoding="utf-8") as fh:
            fh.write(self.csv_text())
        return pfad

    def csv_text(self):
        ks = [k for k in self._kurven if k.count()]
        xt, yt = self.achsentitel("x") or "x", self.achsentitel("y") or "y"
        kopf = f"# x: {xt}; y: {yt}\n"
        daten = [k.daten() for k in ks]
        namen = [(k.name or f"kurve{i + 1}").replace(";", ",") for i, k in enumerate(ks)]

        def z(v):
            return "" if not np.isfinite(v) else f"{v:.8g}"
        if daten and all(len(d[0]) == len(daten[0][0]) and np.array_equal(d[0], daten[0][0]) for d in daten):
            zeilen = ["x;" + ";".join(namen)]
            for i, a in enumerate(daten[0][0]):
                zeilen.append(z(a) + ";" + ";".join(z(d[1][i]) for d in daten))
        else:
            zeilen = [";".join(f"x_{n};{n}" for n in namen)]
            for i in range(max((len(d[0]) for d in daten), default=0)):
                zeilen.append(";".join((z(d[0][i]) + ";" + z(d[1][i])) if i < len(d[0]) else ";" for d in daten))
        return kopf + "\n".join(zeilen) + "\n"

    def _menue_zeigen(self, pos):
        m = QMenu(self)
        m.addAction("Als Bild speichern …", self.bild_speichern)
        m.addAction("In die Zwischenablage kopieren", lambda: QApplication.clipboard().setPixmap(self.grab()))
        m.addAction("Kurvendaten als CSV speichern …", self.csv_speichern)
        m.addSeparator()
        m.addAction("Ansicht zurücksetzen (Doppelklick)", self.ansicht_zuruecksetzen)
        m.exec(pos.toPoint())
