"""Abspielfenster (ST1, Anwenderwunsch, Doku 13 „Abspielfenster“): schwebendes Fenster über der 3D-Ansicht, das der Knopf
„Schritte abspielen“ im Reiter Ergebnisse öffnet (der Knopf bleibt an seinem Ort).

Inhalt (von oben nach unten)
* Bildzeile: was gerade zu sehen ist („Lastschritt 2 von 3, Stellung 12 von 20 – Kontakt: Normalkraft …“)
* Regler über alle Bilder (Lastschritte und gerechnete Stellungen) mit „Bild i von N“
* Knöpfe ◀ (ein Bild zurück) · ▶ Abspielen / ❚❚ Pause / ▶ Weiter · ▶ (ein Bild vor) · ■ Stopp
* Tempo (0,5× … 4×), Bereich „von Bild … bis …“, Endlosschleife
* Zwischenbilder (interpoliert, nicht gerechnet)

Das Fenster hält nur die Bedienelemente; Ablauf und Zeichnen liegen im Hauptfenster (`fenster/ergebnis_ansicht.py`,
`ErgebnisAnsichtMixin`). Die Elemente sind dort unter den bisherigen Namen erreichbar (stellung_slider, schritt_vor_btn,
schritt_zurueck_btn, schritt_tempo_combo, zwischenbilder_check)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
                               QSpinBox, QWidget)

from src.ui.bedienfenster import Bedienfenster

TEMPOS = (("0,5×", 0.5), ("1×", 1.0), ("2×", 2.0), ("4×", 4.0))


class AbspielFenster(Bedienfenster):
    """Bedienelemente der Wiedergabe; `mw` = Hauptfenster (ErgebnisAnsichtMixin)."""

    def __init__(self, mw):
        super().__init__(mw, "abspielen", "Schritte abspielen", ansicht=getattr(mw, "plotter", None),
                         knoepfe=("schliessen",), breite=400)
        self.mw = mw
        self.bild_text = QLabel("")
        self.bild_text.setWordWrap(True)
        self.bild_text.setMinimumHeight(34)
        self.inhalt.addWidget(self.bild_text)

        # Regler über alle Bilder
        self.regler = QSlider(Qt.Horizontal)
        self.regler.setSingleStep(1)
        self.regler.setToolTip("Alle Bilder nacheinander: die Lastschritte (volles Ergebnis) und dazwischen die gerechneten "
                               "Stellungen (Teilschritte des großen Gleitens). Ziehen zeigt das Bild sofort.")
        self.regler_info = QLabel("")
        self.regler_zeile = QWidget()
        h = QHBoxLayout(self.regler_zeile)
        h.setContentsMargins(0, 0, 0, 0)
        self.regler_label = QLabel("Bild:")
        h.addWidget(self.regler_label)
        h.addWidget(self.regler, 1)
        h.addWidget(self.regler_info)
        self.inhalt.addWidget(self.regler_zeile)

        # Knöpfe
        self.knopf_zeile = QWidget()
        k = QHBoxLayout(self.knopf_zeile)
        k.setContentsMargins(0, 0, 0, 0)
        self.zurueck_btn = QPushButton("◀")
        self.spiel_btn = QPushButton("▶ Abspielen")
        self.vor_btn = QPushButton("▶")
        self.stopp_btn = QPushButton("■ Stopp")
        self.zurueck_btn.setToolTip("Ein Bild zurück (hält das Abspielen an)")
        self.vor_btn.setToolTip("Ein Bild vor (hält das Abspielen an)")
        self.spiel_btn.setToolTip("Abspielen ab dem angezeigten Bild (im eingestellten Bereich); während des Abspielens: "
                                  "Pause – das Bild bleibt stehen, „Weiter“ spielt von dort weiter")
        self.stopp_btn.setToolTip("Abspielen beenden; die Anzeige springt auf den nächsten Lastschritt")
        for b_ in (self.zurueck_btn, self.vor_btn):
            b_.setFixedWidth(36)
        self.spiel_btn.setMinimumWidth(110)
        for b_ in (self.zurueck_btn, self.spiel_btn, self.vor_btn, self.stopp_btn):
            b_.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            k.addWidget(b_)
        k.addStretch(1)
        self.inhalt.addWidget(self.knopf_zeile)

        # Tempo, Bereich, Schleife
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        self.tempo_label = QLabel("Tempo:")
        self.tempo = QComboBox()
        for text, faktor in TEMPOS:
            self.tempo.addItem(text, faktor)
        self.tempo.setCurrentIndex(1)
        self.tempo.setToolTip("Abspielgeschwindigkeit (1× = 0,9 s je Lastschritt)")
        g.addWidget(self.tempo_label, 0, 0)
        g.addWidget(self.tempo, 0, 1, 1, 3)
        self.von = QSpinBox()
        self.bis = QSpinBox()
        for s_ in (self.von, self.bis):
            s_.setMinimum(1)
            s_.setMaximum(1)
            s_.setKeyboardTracking(False)
        self.von.setToolTip("Abspielen ab diesem Bild (Nummer wie am Regler)")
        self.bis.setToolTip("Abspielen bis zu diesem Bild (Nummer wie am Regler)")
        g.addWidget(QLabel("Bereich: von Bild"), 1, 0)
        g.addWidget(self.von, 1, 1)
        g.addWidget(QLabel("bis"), 1, 2)
        g.addWidget(self.bis, 1, 3)
        self.alles_btn = QPushButton("alle")
        self.alles_btn.setToolTip("Bereich auf alle Bilder setzen")
        g.addWidget(self.alles_btn, 1, 4)
        self.schleife = QCheckBox("Endlosschleife")
        self.schleife.setToolTip("Am Ende des Bereichs wieder von vorn beginnen (bis Pause oder Stopp)")
        g.addWidget(self.schleife, 2, 0, 1, 5)
        self.zwischen = QCheckBox("Zwischenbilder (interpoliert, nicht gerechnet)")
        self.zwischen.setChecked(False)
        self.zwischen.setToolTip(
            "Aus: nur gerechnete Bilder – die Lastschritte und die Stellungen, für die die gewählte Größe gerechnet ist "
            "(Verschiebung, Spannungen, Kontaktdruck/-status; je Stellung gerechnet)."
            "\nAn: zusätzlich Bilder, deren Farben zwischen zwei Lastschritten linear gemischt sind – kein "
            "Rechenergebnis, im Bild als ZWISCHENBILD beschriftet.")
        g.addWidget(self.zwischen, 3, 0, 1, 5)
        w_ = QWidget()
        w_.setLayout(g)
        self.inhalt.addWidget(w_)

        self.alles_btn.clicked.connect(lambda *_: self.bereich_alles())
        self.von.valueChanged.connect(lambda v: self.bis.setValue(max(self.bis.value(), v)))
        self.bis.valueChanged.connect(lambda v: self.von.setValue(min(self.von.value(), v)))
        self._n = 1

    # ------------------------------------------------------------------ Bereich
    def bilder_setzen(self, n):
        """Zahl der Bilder am Regler; bei geänderter Zahl wird der Bereich auf alle Bilder gesetzt."""
        n = max(1, int(n))
        if n == self._n and self.von.maximum() == n:
            return
        self._n = n
        for s_ in (self.von, self.bis):
            s_.blockSignals(True)
            s_.setMaximum(n)
            s_.blockSignals(False)
        self.bereich_alles()

    def bereich_alles(self):
        for s_, v in ((self.von, 1), (self.bis, self._n)):
            s_.blockSignals(True)
            s_.setValue(v)
            s_.blockSignals(False)

    def bereich(self):
        """(von, bis) als Index 0 … N−1 (einschließlich)."""
        a, b = int(self.von.value()) - 1, int(self.bis.value()) - 1
        return min(a, b), max(a, b)

    # ------------------------------------------------------------------ Zustand der Knöpfe
    def spiel_zustand(self, zustand):
        """„aus“ (▶ Abspielen), „laeuft“ (❚❚ Pause) oder „pause“ (▶ Weiter)."""
        self.spiel_btn.setText({"aus": "▶ Abspielen", "laeuft": "❚❚ Pause", "pause": "▶ Weiter"}[zustand])
        self.stopp_btn.setEnabled(zustand != "aus")

    def schliessen(self):
        """Fenster zu: ein laufendes oder angehaltenes Abspielen endet (die Bedienelemente sind dann nicht mehr da)."""
        b = getattr(self.mw, "schritt_abspiel_btn", None)
        if b is not None and b.isChecked():
            b.setChecked(False)
        super().schliessen()
