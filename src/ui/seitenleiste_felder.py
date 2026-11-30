"""Felder der Seitenleiste „Auswertung“ (UB1, N101): Auswahllisten immer so breit, dass ihr Text ganz lesbar ist.

Vorher: Beschriftung und Felder teilten sich eine Formularzeile; die lange Beschriftung „Spannungen in Zwischenstellungen:“
machte die Beschriftungsspalte 191 px breit, die beiden Ergebnisfelder (Gruppe, Größe) bekamen zusammen 144 px statt der
nötigen 295 px und zeigten „Spann▾“, „Konta▾“ (Nutzerbild 35).

* `combo_lesbar(box)`: die Mindestbreite einer Auswahlliste folgt ihrem längsten Eintrag (auch wenn Einträge nachher
  kommen oder gehen) – das Formular bricht dann die Zeile um, statt das Feld zusammenzudrücken.
* `UmbrechendeZeile`: mehrere Felder nebeneinander, solange sie mit ihrer Mindestbreite passen, sonst untereinander.
"""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QBoxLayout, QComboBox, QWidget


def combo_lesbar(box):
    """Mindestbreite von `box` = Wunschbreite (längster Eintrag, Pfeil, Rand); folgt dem Inhalt der Liste."""
    box.setSizeAdjustPolicy(QComboBox.AdjustToContents)

    def nachziehen(*_):
        QTimer.singleShot(0, lambda: _setze(box))

    def _setze(b):
        try:
            b.setMinimumWidth(0)
            b.setMinimumWidth(b.sizeHint().width())
        except RuntimeError:                       # Feld schon gelöscht
            pass

    m = box.model()
    for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.dataChanged, m.layoutChanged):
        sig.connect(nachziehen)
    _setze(box)


class UmbrechendeZeile(QWidget):
    """Felder in einer Zeile; reicht die Breite für alle Mindestbreiten nicht, stehen sie untereinander."""

    def __init__(self, felder, stretch=None, parent=None):
        super().__init__(parent)
        self._lay = QBoxLayout(QBoxLayout.LeftToRight, self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self._felder = list(felder)
        for i, f in enumerate(self._felder):
            self._lay.addWidget(f, (stretch or [1] * len(self._felder))[i])
        self._neben = True

    def _noetig(self):
        return sum(max(f.minimumWidth(), f.minimumSizeHint().width()) for f in self._felder) + self._lay.spacing() * (len(self._felder) - 1)

    def _richtung(self):
        neben = self.width() >= self._noetig()
        if neben != self._neben:
            self._neben = neben
            self._lay.setDirection(QBoxLayout.LeftToRight if neben else QBoxLayout.TopToBottom)
            self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._richtung()

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        s.setWidth(max((max(f.minimumWidth(), f.minimumSizeHint().width()) for f in self._felder), default=0))   # untereinander braucht es nur das breiteste
        return s
