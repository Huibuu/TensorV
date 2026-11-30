"""
Werkzeugleiste im Ribbon-Stil (ab v3.8.0, dokumentation/34_ui.md § 3) und Reiterleiste des Arbeitsablaufs (v5, § „Oberfläche v5“).

* Gruppen mit Knöpfen (Icon über kurzem Text, Tooltip mit Erklärung und Tastenkürzel) und einer kleinen Beschriftung
  darunter. Gruppen lassen sich je Reiter (und Modus Rapid / Exact) ein- und ausblenden.
* Reiterleiste: 1 Geometrie › 2 Werkstoffe & Kontakte › 3 Lasten & Lager › 4 Netz & Modus › 5 Rechnen › 6 Ergebnisse › 7 Bericht,
  mit Haken für erledigte Schritte und Hervorhebung des nächsten sinnvollen. Ein Klick wechselt den Reiter; mit dem Fokus auf
  der Leiste wechseln auch Pfeil links/rechts, Pos1/Ende.
"""
from PySide6.QtCore import Qt, Signal, QSize, QObject, QEvent, QTimer
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QToolButton, QFrame, QSizePolicy, QPushButton)

try:
    from src.ui.icons import icon
except ImportError:
    from ui.icons import icon

ICON_SIZE = 26


def tool_button(name, text, tip="", checkable=False, shortcut=None, primary=None, popup=None, nur_symbol=False):
    """
    Knopf mit Icon über Text. name: Icon-Name (icons.py); primary: None | "primary" | "success" (farbige Hauptknöpfe
    „Voxelnetz generieren“ / „Rechnen“); popup: QMenu (Knopf mit Ausklapp-Pfeil);
    nur_symbol: nur das Symbol (Schnellzugriff), der Text erscheint im Tooltip.
    """
    b = QToolButton()
    b.setText(text)
    b.setProperty("icon_name", name)
    b.setToolButtonStyle(Qt.ToolButtonIconOnly if nur_symbol else Qt.ToolButtonTextUnderIcon)
    b.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.NoFocus)                 # kein Fokusrahmen am ersten Knopf
    b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
    if shortcut:
        b.setShortcut(shortcut)
        tip = (tip + "\n" if tip else "") + f"Tastenkürzel: {shortcut}"
    if tip:
        b.setToolTip(f"<b>{text.replace(chr(10), ' ')}</b><br>{tip.replace(chr(10), '<br>')}")
    if primary:
        b.setObjectName("RibbonPrimary" if primary == "primary" else "RibbonSuccess")
    if popup is not None:
        b.setMenu(popup)
        b.setPopupMode(QToolButton.MenuButtonPopup)
    return b


class _HoverMenu(QObject):
    """Öffnet das Menü eines Knopfes, sobald die Maus kurz darauf steht (ab v4.2.22, Wunsch Anwender: Untermenü
    „Deckkraft“ beim Darüberfahren). Es öffnet nur beim Eintreten der Maus in den Knopf, nicht ständig neu."""
    DELAY_MS = 150

    def __init__(self, button):
        super().__init__(button)
        self.button = button
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DELAY_MS)
        self._timer.timeout.connect(self._open)
        button.installEventFilter(self)

    def _open(self):
        b = self.button
        if not b.isVisible() or not b.isEnabled() or not b.underMouse() or (b.menu() and b.menu().isVisible()):
            return
        b.showMenu()                                  # kehrt zurück, wenn das Menü geschlossen ist

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.Enter:
            self._timer.start()
        elif t == QEvent.Leave:
            self._timer.stop()
        return False


def hover_open_menu(button):
    """Menü des Knopfes beim Darüberfahren öffnen (zusätzlich zum Klick)."""
    return _HoverMenu(button)


class RibbonGroup(QWidget):
    """Gruppe: Inhalt (Knöpfe/Felder) in einer Zeile, darunter die Gruppenbeschriftung."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonGroup")
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 2, 4, 0)
        v.setSpacing(0)
        self.row = QHBoxLayout()
        self.row.setSpacing(2)
        v.addLayout(self.row, 1)
        self.caption = QLabel(title)
        self.caption.setObjectName("RibbonCaption")
        self.caption.setAlignment(Qt.AlignCenter)
        v.addWidget(self.caption)

    def add(self, w, stretch=0):
        self.row.addWidget(w, stretch)
        return w


def vline():
    f = QFrame()
    f.setFrameShape(QFrame.VLine)
    f.setObjectName("VLine")
    return f


class Ribbon(QWidget):
    """Obere Leiste: Gruppen nebeneinander, getrennt durch senkrechte Linien; Gruppen je Reiter (0…6) und Modus sichtbar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(4, 3, 4, 2)
        self.lay.setSpacing(2)
        self._groups = []                  # (Gruppe, Trennlinie, Reiter oder None = immer, Modus oder None = beide)

    def add_group(self, group, tabs=None, modus=None):
        line = vline() if self._groups else None
        if line is not None:
            self.lay.addWidget(line)
        self.lay.addWidget(group)
        self._groups.append((group, line, tabs, modus))
        return group

    def add_stretch(self):
        self.lay.addStretch(1)

    def hoehe_angleichen(self):
        """Feste Höhe = die der höchsten Gruppe (auch der gerade verborgenen): das Band hat in jedem Reiter dieselbe Höhe."""
        m = self.lay.contentsMargins()
        self.ensurePolished()
        for g, *_ in self._groups:                       # verborgene Gruppen sind noch nicht gestaltet: erst dann stimmt die Höhe
            g.ensurePolished()
            for c in g.findChildren(QWidget):
                c.ensurePolished()
            g.layout().activate()
        h = max(g.sizeHint().height() for g, *_ in self._groups) + m.top() + m.bottom()
        if h != self.height() or self.minimumHeight() != h:
            self.setFixedHeight(h)

    def show_for_tab(self, tab, modus="schnell"):
        """Nur die Gruppen des Reiters zeigen; die Trennlinie vor der ersten sichtbaren Gruppe entfällt."""
        erste = True
        for g, line, tabs, m in self._groups:
            on = (tabs is None or tab in tabs) and (m is None or m == modus)
            g.setVisible(on)
            if line is not None:
                line.setVisible(on and not erste)
            if on:
                erste = False
        self.hoehe_angleichen()

    def recolor(self, color, disabled):
        """Icons in der Farbe des Themes neu zeichnen (hell/dunkel)."""
        for b in self.findChildren(QToolButton):
            n = b.property("icon_name")
            if n:
                # Hauptknöpfe haben farbigen Hintergrund: Icon immer weiß
                c = "#ffffff" if b.objectName() in ("RibbonPrimary", "RibbonSuccess") else color
                b.setIcon(icon(n, c, disabled))


# ----------------------------------------------------------------------------------------------- Reiterleiste
# (Schlüssel, Beschriftung); die Schlüssel stammen aus der Schrittleiste bis v5.0 und bleiben (Tests, _update_steps)
STEPS = [("import", "Geometrie"), ("material", "Werkstoffe & Kontakte"), ("bcs", "Lasten & Lager"),
         ("mesh", "Netz & Modus"), ("solve", "Rechnen"), ("eval", "Ergebnisse"), ("report", "Bericht")]
SCHLUESSEL = [k for k, _ in STEPS]


class ReiterLeiste(QWidget):
    """Reiterleiste des Arbeitsablaufs von links nach rechts. clicked(Schlüssel) beim Klick; gewechselt(Delta) bei
    Pfeil links/rechts (±1), Pos1/Ende (∓99) mit dem Fokus auf der Leiste. Zustand je Reiter: done / current / todo
    (Haken, nächster Schritt) und unabhängig davon aktiv (der gezeigte Reiter)."""
    clicked = Signal(str)
    gewechselt = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StepBar")
        self.setFocusPolicy(Qt.StrongFocus)          # Fokus nach Klick auf einen Reiter → Pfeiltasten wechseln den Reiter
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.buttons = {}
        for i, (key, text) in enumerate(STEPS):
            b = QPushButton(f"{i + 1}  {text}".replace("&", "&&"))
            b.setObjectName("Step")
            b.setFlat(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("aktiv", "false")
            b.clicked.connect(lambda _=False, k=key: self._geklickt(k))
            h.addWidget(b)
            self.buttons[key] = b
        # Meldung der Modellprüfung (früher am rechten Ende der Schrittleiste); der Besitzer der Leiste setzt sie ins Layout
        self.info = QLabel("")
        self.info.setObjectName("StepInfo")

    def _geklickt(self, key):
        self.setFocus(Qt.MouseFocusReason)
        self.clicked.emit(key)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Left, Qt.Key_Up):
            self.gewechselt.emit(-1)
        elif k in (Qt.Key_Right, Qt.Key_Down):
            self.gewechselt.emit(1)
        elif k == Qt.Key_Home:
            self.gewechselt.emit(-99)
        elif k == Qt.Key_End:
            self.gewechselt.emit(99)
        else:
            super().keyPressEvent(e)

    def set_aktiv(self, index):
        for i, key in enumerate(SCHLUESSEL):
            b = self.buttons[key]
            an = "true" if i == index else "false"
            if b.property("aktiv") != an:
                b.setProperty("aktiv", an)
                b.style().unpolish(b)
                b.style().polish(b)

    def set_state(self, done, current, tips=None):
        """done: Menge erledigter Schritte; current: nächster sinnvoller Schritt; tips: Tooltip je Schritt."""
        for i, (key, text) in enumerate(STEPS):
            b = self.buttons[key]
            mark = "✓" if key in done else str(i + 1)
            b.setText(f"{mark}  {text}".replace("&", "&&"))
            b.setProperty("state", "done" if key in done else ("current" if key == current else "todo"))
            b.style().unpolish(b)
            b.style().polish(b)
            if tips and key in tips:
                b.setToolTip(tips[key])


StepBar = ReiterLeiste                               # alter Name (bis v5.0)
