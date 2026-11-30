"""Seitenleiste (UI1, T03): Inhalt passt sich der Leistenbreite an, keine waagrechte Rollleiste.

Die Mindestbreite eines Seitenmenüs ergibt sich aus der Mindestbreite seiner Bedienelemente. Lange Beschriftungen
(Knöpfe, Haken, Texte) machten sie je nach Auswahl (Lager, Kraft, Kontakt …) mal breiter, mal schmaler und schoben einen
waagrechten Rollbereich auf. `anpassen` nimmt solchen Elementen die Mindestbreite: Texte brechen um, Knöpfe/Haken werden
gekürzt (der volle Text steht im Tooltip). Der Filter wendet das bei jeder Neuordnung des Layouts erneut an, auch für
später eingefügte Eigenschaftsfelder."""
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QGroupBox, QLabel, QScrollArea, QTabBar, QWidget)


def anpassen(wurzel):
    """Mindestbreiten der Elemente unter `wurzel` aufheben (idempotent)."""
    for c in wurzel.findChildren(QWidget):
        if isinstance(c, QLabel):
            if c.pixmap() is None and c.movie() is None and not c.wordWrap():
                c.setWordWrap(True)
            c.setMinimumWidth(1)
        elif isinstance(c, QAbstractButton):
            if not c.toolTip() and c.text():
                c.setToolTip(c.text().replace("\n", " "))
            c.setMinimumWidth(1)
        elif isinstance(c, QComboBox):
            c.setMinimumWidth(1)
        elif isinstance(c, QGroupBox):
            c.setMinimumWidth(1)


class LeistenFilter(QObject):
    """Wendet `anpassen` nach jeder Layout-Neuordnung des beobachteten Widgets an (zusammengefasst, ein Aufruf je Runde)."""

    def __init__(self, wurzel):
        super().__init__(wurzel)
        self.wurzel = wurzel
        self._geplant = False

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.LayoutRequest, QEvent.ChildAdded) and not self._geplant:
            self._geplant = True
            QTimer.singleShot(0, self._los)
        return False

    def _los(self):
        self._geplant = False
        anpassen(self.wurzel)


def seite_ohne_waagrechte_leiste(sa, seite):
    """QScrollArea `sa` um `seite`: keine waagrechte Rollleiste, Inhalt auf Leistenbreite begrenzt."""
    from PySide6.QtCore import Qt
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    f = LeistenFilter(seite)
    for w in [seite] + seite.findChildren(QGroupBox):
        w.installEventFilter(f)
    seite._leisten_filter = f
    anpassen(seite)
