"""Meldungsfläche der Statuszeile (UB1, N103): eine Meldung zur Zeit, lesbar, nie unter den festen Feldern.

Vorher zeichnete Qt die Meldung (`showMessage`) über die ganze Leiste, die festen Felder rechts (Wert unter der Maus, Modus,
Voxel, Rechnung, GPU, Einheiten, Meldungsverlauf) lagen darüber: bei vollen Feldern deckten sie die Meldung ganz zu (796 px
Leiste: 0 px Platz, „Lastschritt 1 von 1, Stellung 53 von 61 – Kontakt: …“ unlesbar). Jetzt:
* die Meldung steht in einem eigenen Feld links, das den restlichen Platz nimmt und mindestens 40 % der Leistenbreite behält;
  ist sie länger, wird sie mit „…“ gekürzt (Volltext im Tooltip und im Meldungsverlauf);
* die veränderlichen Felder (`KuerzLabel`: Wert unter der Maus, Voxel, Rechnung, GPU) geben dafür Breite her: sie werden mit „…“
  gekürzt, ihr Text (`text()`) bleibt vollständig;
* `showMessage`, `clearMessage` und `currentMessage` der Statusleiste verhalten sich für Programm und Tests wie vorher.
"""
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtWidgets import QLabel, QSizePolicy

MELDUNG_ANTEIL = 0.4            # Mindestanteil der Leistenbreite für die Meldung


class KuerzLabel(QLabel):
    """Beschriftung, die bei Platzmangel mit „…“ kürzt; `text()` liefert immer den ganzen Text, die Wunschbreite ist die des
    ganzen Textes (darum schrumpft die Leiste die Felder erst, wenn der Platz fehlt), die Mindestbreite klein."""

    def __init__(self, text="", parent=None, fest=False):
        super().__init__("", parent)
        self._voll = ""
        self._fest = bool(fest)                 # fest: nie kürzen (Wert unter der Maus), die anderen Felder geben zuerst nach
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setText(text)

    def text(self):
        return self._voll

    def setText(self, text):
        self._voll = str(text or "")
        self._kuerzen()
        self.updateGeometry()

    def _kuerzen(self):
        fm = self.fontMetrics()
        rand = max(0, QLabel.sizeHint(self).width() - fm.horizontalAdvance(QLabel.text(self)))   # Auffüllung laut Stil
        t = fm.elidedText(self._voll, Qt.ElideRight, max(10, self.width() - rand)) if self._voll else ""
        if t != QLabel.text(self):
            QLabel.setText(self, t)

    def sizeHint(self):
        fm = self.fontMetrics()
        s = QLabel.sizeHint(self)
        rand = max(0, s.width() - fm.horizontalAdvance(QLabel.text(self)))
        return QSize(rand + fm.horizontalAdvance(self._voll), s.height())

    def minimumSizeHint(self):
        if self._fest:
            return self.sizeHint()
        return QSize(24, QLabel.minimumSizeHint(self).height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._kuerzen()


class MeldungsFlaeche(QLabel):
    """Linkes Feld der Statuszeile: zeigt eine Meldung, gekürzt auf die verfügbare Breite (Volltext im Tooltip)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SbMeldung")
        self._voll = ""
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setContentsMargins(6, 0, 6, 0)
        self.setTextInteractionFlags(Qt.NoTextInteraction)

    def voll(self):
        return self._voll

    def setze(self, text):
        self._voll = str(text or "")
        self.setToolTip(self._voll if self._voll else "")
        self._kuerzen()

    def _kuerzen(self):
        breite = max(10, self.width() - 12)
        t = self.fontMetrics().elidedText(self._voll.replace("\n", " "), Qt.ElideRight, breite)
        if t != self.text():
            QLabel.setText(self, t)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._kuerzen()


class _LeistenWaechter(QObject):
    """Hält die Mindestbreite der Meldungsfläche bei 40 % der Leistenbreite."""

    def __init__(self, leiste, feld):
        super().__init__(leiste)
        self._feld = feld
        leiste.installEventFilter(self)
        self._anpassen(leiste.width())

    def _anpassen(self, breite):
        self._feld.setMinimumWidth(max(40, int(MELDUNG_ANTEIL * breite)))

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            self._anpassen(obj.width())
        return False


def meldungsflaeche_einbauen(window):
    """Statusleiste von `window`: Meldungsfläche links einbauen und `showMessage`/`clearMessage`/`currentMessage` darauf
    umleiten (mit Zeitablauf wie bei Qt). Gibt das Feld zurück (`window.sb_meldung`)."""
    sb = window.statusBar()
    feld = MeldungsFlaeche()
    sb.addWidget(feld, 1)
    feld.show()                                    # Qt blendet neue Felder aus, solange noch eine eigene Meldung steht
    window.sb_meldung = feld
    window._sb_waechter = _LeistenWaechter(sb, feld)
    orig_zeigen, orig_leeren, orig_aktuell = sb.showMessage, sb.clearMessage, sb.currentMessage
    zaehler = [0]

    def zeigen(text, timeout=0):
        zaehler[0] += 1
        nr = zaehler[0]
        orig_leeren()                              # eine Meldung von Qt selbst (z. B. Statustipp) nicht daneben stehen lassen
        feld.show()
        feld.setze(text)
        if timeout and int(timeout) > 0:
            QTimer.singleShot(int(timeout), lambda: feld.setze("") if zaehler[0] == nr else None)

    def leeren():
        zaehler[0] += 1
        feld.setze("")
        orig_leeren()

    def aktuell():
        return feld.voll() or orig_aktuell()

    sb.showMessage, sb.clearMessage, sb.currentMessage = zeigen, leeren, aktuell
    sb._orig_showMessage = orig_zeigen
    return feld
