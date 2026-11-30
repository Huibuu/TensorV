"""Eingabe der Richtung einer Kraft für die Lastart „Betrag + Richtung“ (Paket VK1, N13).

Drei Wege, eine Richtung festzulegen: (1) Punkt A → Punkt B (Punkte eintippen oder im 3D-Bild anklicken; Ecken, Kreismitten und
Kantenmitten rasten ein), (2) Richtung einer geraden Kante (anklicken, Anfang → Ende, umkehrbar), (3) x-, y-, z-Anteile.
Die Rechnung steht in `src/lastrichtung.py`; hier nur die Eingabefläche. Punkte und Richtungen sind im Modellsystem (mm).
Das Anklicken im 3D-Bild läuft über `MainWindow._punktwahl_starten` (auswahl.py): der Lastdialog wird dafür kurz durchsichtig
und nicht-modal, bis der Punkt gewählt ist.
"""
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QLabel, QLineEdit, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from src import lastrichtung as LR
from src import units as UN
from src.ui.input_check import parse_number


def _text(v):
    return UN.zahl_text(v, "L", 6) if v is not None else ""


class RichtungEingabe(QWidget):
    """Widget für die Richtung; `richtung()` liefert (Einheitsvektor, Herkunftsangaben) oder wirft ValueError mit Klartext."""
    geaendert = Signal()

    def __init__(self, fenster=None, dialog=None, parent=None):
        super().__init__(parent)
        self._f, self._dlg = fenster, dialog
        self._kante = None                        # (Anfang, Ende) im Modellsystem
        self._kante_text = "noch keine Kante gewählt"
        self._vorher = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.modus = QComboBox()
        for m in LR.MODI:
            self.modus.addItem(LR.MODUS_TEXTE[m], m)
        lay.addWidget(self.modus)
        self.seiten = QStackedWidget()
        lay.addWidget(self.seiten)

        # Seite 1: Punkt A → Punkt B
        s1 = QWidget()
        g = QGridLayout(s1)
        g.setContentsMargins(0, 0, 0, 0)
        self.a = [QLineEdit() for _ in range(3)]
        self.b = [QLineEdit() for _ in range(3)]
        self.a_btn, self.b_btn = QPushButton("A anklicken"), QPushButton("B anklicken")
        for zeile, (name, felder, btn) in enumerate((("A", self.a, self.a_btn), ("B", self.b, self.b_btn))):
            g.addWidget(QLabel(f"Punkt {name} ({UN.einheit('L')}):"), zeile, 0)
            for i, e in enumerate(felder):
                e.setPlaceholderText("xyz"[i])
                e.textChanged.connect(self._aenderung)
                g.addWidget(e, zeile, i + 1)
            g.addWidget(btn, zeile, 4)
        self.a_btn.clicked.connect(lambda: self._anklicken("A"))
        self.b_btn.clicked.connect(lambda: self._anklicken("B"))
        self.seiten.addWidget(s1)

        # Seite 2: gerade Kante
        s2 = QWidget()
        v2 = QVBoxLayout(s2)
        v2.setContentsMargins(0, 0, 0, 0)
        self.kante_lbl = QLabel(self._kante_text)
        self.kante_lbl.setWordWrap(True)
        self.kante_btn = QPushButton("Kante anklicken")
        self.kante_btn.clicked.connect(lambda: self._anklicken("kante"))
        self.umkehren = QCheckBox("Richtung umkehren (vom Ende zum Anfang der Kante)")
        self.umkehren.toggled.connect(self._aenderung)
        v2.addWidget(self.kante_btn)
        v2.addWidget(self.kante_lbl)
        v2.addWidget(self.umkehren)
        self.seiten.addWidget(s2)

        # Seite 3: x-, y-, z-Anteile
        s3 = QWidget()
        h3 = QGridLayout(s3)
        h3.setContentsMargins(0, 0, 0, 0)
        self.k = [QLineEdit() for _ in range(3)]
        h3.addWidget(QLabel("Richtung (Länge beliebig):"), 0, 0)
        for i, e in enumerate(self.k):
            e.setPlaceholderText("xyz"[i])
            e.textChanged.connect(self._aenderung)
            h3.addWidget(e, 0, i + 1)
        self.seiten.addWidget(s3)

        self.modus.currentIndexChanged.connect(self.seiten.setCurrentIndex)
        self.modus.currentIndexChanged.connect(self._aenderung)
        if fenster is None:                       # ohne Hauptfenster (Test) kein Anklicken
            for b_ in (self.a_btn, self.b_btn, self.kante_btn):
                b_.setEnabled(False)
        self.setToolTip("Richtung der Kraft: von Punkt A nach Punkt B (Ecken, Kreismitten und Kantenmitten rasten beim\n"
                        "Anklicken ein), entlang einer geraden Kante oder als x-, y-, z-Anteile. Der Betrag gilt in dieser Richtung;\n"
                        "ein negativer Betrag dreht sie um. Die Komponenten werden daraus berechnet und unten angezeigt.")

    # ------------------------------------------------------------------ Eingabe lesen / setzen
    def _aenderung(self, *_):
        self.geaendert.emit()

    def _punkt(self, felder, name):
        try:
            return [UN.zahl_lesen(e.text(), "L") for e in felder]
        except (ValueError, TypeError):
            raise ValueError(f"Punkt {name}: bitte alle drei Koordinaten als Zahl eingeben (oder den Punkt anklicken).")

    def richtung(self):
        """(Einheitsvektor, Angaben für `lastrichtung.meta_bauen` ohne Betrag) oder ValueError mit Klartext."""
        modus = self.modus.currentData()
        if modus == LR.MODUS_PUNKTE:
            a, b = self._punkt(self.a, "A"), self._punkt(self.b, "B")
            return LR.richtung_punkte(a, b), {"modus": modus, "a": a, "b": b}
        if modus == LR.MODUS_KANTE:
            if self._kante is None:
                raise ValueError("Bitte zuerst eine gerade Kante im 3D-Bild anklicken.")
            r = LR.richtung_kante(self._kante[0], self._kante[1], self.umkehren.isChecked())
            return r, {"modus": modus, "umkehren": self.umkehren.isChecked()}
        try:
            v = [parse_number(e.text()) if e.text().strip() else 0.0 for e in self.k]   # dimensionslos, keine Einheit
        except (ValueError, TypeError):
            raise ValueError("Richtung: bitte x, y, z als Zahlen eingeben (leer = 0).")
        return LR.einheitsvektor(v, "Richtung"), {"modus": modus}

    def meta(self, betrag):
        """Herkunftsangabe für bc["kraft_richtung"] (mit Betrag in N) oder ValueError."""
        r, kw = self.richtung()
        return LR.meta_bauen(kw["modus"], betrag, r, a=kw.get("a"), b=kw.get("b"), umkehren=kw.get("umkehren", False))

    def setze(self, meta):
        """Eingabefelder aus einer früheren Herkunftsangabe füllen (letzte Eingabe wiederverwenden)."""
        if not isinstance(meta, dict) or meta.get("modus") not in LR.MODI:
            return
        i = LR.MODI.index(meta["modus"])
        self.modus.setCurrentIndex(i)
        if meta["modus"] == LR.MODUS_PUNKTE:
            for felder, p in ((self.a, meta.get("a")), (self.b, meta.get("b"))):
                for e, c in zip(felder, p or [None] * 3):
                    e.setText(_text(c))
        elif meta["modus"] == LR.MODUS_KOMPONENTEN:
            for e, c in zip(self.k, meta.get("richtung") or [None] * 3):
                e.setText("" if c is None else f"{float(c):.6g}")

    # ------------------------------------------------------------------ Anklicken im 3D-Bild
    def _anklicken(self, ziel):
        f = self._f
        if f is None or not hasattr(f, "_punktwahl_starten"):
            return
        art = "kante" if ziel == "kante" else "punkt"
        text = {"A": "Punkt A", "B": "Punkt B", "kante": "Gerade Kante"}[ziel]

        def fertig(res):
            self._ruhe_wieder()
            if ziel == "kante":
                k = res["kante"]
                try:
                    if str(k.geom_type).split(".")[-1].upper() != "LINE":
                        raise ValueError
                    s, e = f._pt_modell([k.start_point().X, k.start_point().Y, k.start_point().Z]), \
                        f._pt_modell([k.end_point().X, k.end_point().Y, k.end_point().Z])
                except ValueError:
                    self.kante_lbl.setText("Diese Kante ist nicht gerade (Kreis oder Kurve) – bitte eine gerade Kante wählen.")
                    self._kante = None
                    self._aenderung()
                    return
                self._kante = ([float(c) for c in s], [float(c) for c in e])
                self.kante_lbl.setText("Kante gewählt: von (" + "; ".join(f"{UN.anzeige(c, 'L'):.4g}" for c in s) + ") nach ("
                                       + "; ".join(f"{UN.anzeige(c, 'L'):.4g}" for c in e) + ") " + UN.einheit("L"))
            else:
                p = f._pt_modell([float(c) for c in res["punkt"]])
                for e_, c in zip(self.a if ziel == "A" else self.b, p):
                    e_.setText(_text(float(c)))
            self._aenderung()
        self._unsichtbar_machen()
        f._punktwahl_starten(text, fertig, art)

    def _unsichtbar_machen(self):
        d = self._dlg
        if d is None:
            return
        self._vorher = (d.windowModality(), d.windowOpacity())
        d.setWindowModality(Qt.NonModal)           # sonst blockiert der Dialog Klicks ins 3D-Bild
        d.setWindowOpacity(0.35)

    def _ruhe_wieder(self):
        d = self._dlg
        if d is None or self._vorher is None:
            return
        d.setWindowModality(self._vorher[0])
        d.setWindowOpacity(1.0)
        self._vorher = None
        d.raise_()
        d.activateWindow()
