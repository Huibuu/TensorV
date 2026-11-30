"""Bedienfenster (BF1): gemeinsamer Rahmen für schwebende, nicht-modale Werkzeugfenster über der 3D-Ansicht.

Aufbau (von oben nach unten)
* Titelleiste (Ziehen verschiebt das Fenster, „×“ schließt)
* Auswahlzeile: „Flächen: 2 gewählt“ + Knopf „ändern“ (Klick im 3D-Bild wählt weiter; Drehen und Zoomen geht immer)
* Inhalt (`inhalt`: QVBoxLayout) und darunter der Bereich „Erweitert ▸“ (`erweitert`: QVBoxLayout, eingeklappt)
* Knopfleiste: OK (übernehmen + schließen) · Anwenden (übernehmen, offen lassen) · Abbrechen (verwerfen + schließen)
  Enter = Anwenden, Esc = Abbrechen.

Das Fenster ist ein Qt.Tool-Fenster ohne Rahmen, dessen Eltern das Hauptfenster ist: es liegt immer über dem Hauptfenster,
blockiert nichts (nicht modal) und wandert mit dem Hauptfenster mit. Die Lage wird als Abstand zur rechten oberen Ecke der
3D-Ansicht in den Einstellungen gemerkt (Schlüssel `bedienfenster/<name>`); in Testläufen (offscreen) gibt es keine
Einstellungen und die Lage bleibt nur im Speicher.

Benutzung
    class MeinFenster(Bedienfenster):
        def __init__(self, mw):
            super().__init__(mw, "mein", "Titel", ansicht=mw.plotter)
            self.inhalt.addWidget(...)
        def anwenden(self): ...          # Anwenden/Enter (Rückgabe False = Eingabe ungültig, Fenster bleibt)
        def abbrechen(self): ...         # Abbrechen/Esc/„×“ (wird vor dem Schließen gerufen)
"""
import os

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget)

RAND = 12                      # Abstand zur Ecke der 3D-Ansicht beim ersten Öffnen (Pixel)
MIN_SICHTBAR = 60              # so viele Pixel des Fensters bleiben beim Ziehen mindestens im Hauptfenster


def _einstellungen():
    """QSettings des Programms; None in Testläufen (offscreen) oder wenn nicht verfügbar."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return None
    try:
        from src import appdaten
        return appdaten.einstellungen()
    except Exception:                                            # noqa: BLE001 – ohne Einstellungen geht es auch
        return None


class _Titel(QLabel):
    """Titelzeile: Ziehen mit der linken Maustaste verschiebt das ganze Fenster."""

    def __init__(self, text, fenster):
        super().__init__(text)
        self._fenster = fenster
        self._start = None
        self.setCursor(Qt.SizeAllCursor)
        self.setStyleSheet("font-weight: bold; padding: 2px 4px;")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._start = ev.globalPosition().toPoint() - self._fenster.pos()
            ev.accept()

    def mouseMoveEvent(self, ev):
        if self._start is not None:
            self._fenster.verschieben(ev.globalPosition().toPoint() - self._start)
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if self._start is not None:
            self._start = None
            self._fenster.lage_merken()
            ev.accept()


class Bedienfenster(QFrame):
    """Schwebendes Werkzeugfenster; Näheres im Modulkopf."""

    geschlossen = Signal()             # nach dem Schließen (egal wie)
    angewendet = Signal()              # nach erfolgreichem „Anwenden“/„OK“

    def __init__(self, hauptfenster, name, titel, ansicht=None, knoepfe=("ok", "anwenden", "abbrechen"),
                 breite=340):
        super().__init__(hauptfenster, Qt.Tool | Qt.FramelessWindowHint)
        self.setObjectName(f"bedienfenster_{name}")
        self.name = name
        self.hauptfenster = hauptfenster
        self.ansicht = ansicht if ansicht is not None else hauptfenster
        self._versatz = None                                    # (dx von rechts, dy von oben) relativ zur 3D-Ansicht
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.setFrameShape(QFrame.StyledPanel)
        # Hintergrund bestimmt das Stylesheet des Programms (dunkel/hell); nur ein feiner Rand – kein eigener heller Hintergrund
        self.setStyleSheet(f"QFrame#{self.objectName()} {{ border: 1px solid #5b6b7a; }}")
        self.setFixedWidth(breite)

        wurzel = QVBoxLayout(self)
        wurzel.setContentsMargins(6, 4, 6, 6)
        wurzel.setSpacing(5)

        kopf = QHBoxLayout()
        self.titel = _Titel(titel, self)
        kopf.addWidget(self.titel, 1)
        self.schliessen_knopf = QToolButton()
        self.schliessen_knopf.setText("×")
        self.schliessen_knopf.setAutoRaise(True)
        self.schliessen_knopf.setToolTip("Schließen (Esc)")
        self.schliessen_knopf.clicked.connect(lambda *_: self.abbrechen_und_schliessen())
        kopf.addWidget(self.schliessen_knopf)
        wurzel.addLayout(kopf)

        zeile = QHBoxLayout()
        self.auswahl_text = QLabel("")
        self.auswahl_text.setWordWrap(True)
        zeile.addWidget(self.auswahl_text, 1)
        self.auswahl_knopf = QPushButton("ändern")
        self.auswahl_knopf.setVisible(False)
        self._auswahl_aktion = None
        self.auswahl_knopf.clicked.connect(lambda *_: self._auswahl_aktion() if self._auswahl_aktion else None)
        zeile.addWidget(self.auswahl_knopf)
        self._auswahl_zeile = QWidget()
        self._auswahl_zeile.setLayout(zeile)
        zeile.setContentsMargins(0, 0, 0, 0)
        self._auswahl_zeile.setVisible(False)
        wurzel.addWidget(self._auswahl_zeile)

        self.inhalt_widget = QWidget()
        self.inhalt = QVBoxLayout(self.inhalt_widget)
        self.inhalt.setContentsMargins(0, 0, 0, 0)
        self.inhalt.setSpacing(5)
        wurzel.addWidget(self.inhalt_widget)

        self.erweitert_knopf = QToolButton()
        self.erweitert_knopf.setText("Erweitert")
        self.erweitert_knopf.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.erweitert_knopf.setArrowType(Qt.RightArrow)
        self.erweitert_knopf.setCheckable(True)
        self.erweitert_knopf.setAutoRaise(True)
        self.erweitert_knopf.toggled.connect(self._erweitert_umschalten)
        self.erweitert_widget = QWidget()
        self.erweitert = QVBoxLayout(self.erweitert_widget)
        self.erweitert.setContentsMargins(12, 0, 0, 0)
        self.erweitert_widget.setVisible(False)
        self.erweitert_knopf.setVisible(False)
        wurzel.addWidget(self.erweitert_knopf, 0, Qt.AlignLeft)
        wurzel.addWidget(self.erweitert_widget)

        self.knopfleiste = QWidget()
        kl = QHBoxLayout(self.knopfleiste)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addStretch(1)
        self.ok_knopf = self.anwenden_knopf = self.abbrechen_knopf = None
        if "ok" in knoepfe:
            self.ok_knopf = QPushButton("OK")
            self.ok_knopf.setToolTip("Übernehmen und schließen")
            self.ok_knopf.clicked.connect(lambda *_: self.ok())
            kl.addWidget(self.ok_knopf)
        if "anwenden" in knoepfe:
            self.anwenden_knopf = QPushButton("Anwenden")
            self.anwenden_knopf.setToolTip("Übernehmen, das Fenster bleibt offen (Enter)")
            self.anwenden_knopf.clicked.connect(lambda *_: self.anwenden_gedrueckt())
            kl.addWidget(self.anwenden_knopf)
        if "abbrechen" in knoepfe:
            self.abbrechen_knopf = QPushButton("Abbrechen")
            self.abbrechen_knopf.setToolTip("Verwerfen und schließen (Esc)")
            self.abbrechen_knopf.clicked.connect(lambda *_: self.abbrechen_und_schliessen())
            kl.addWidget(self.abbrechen_knopf)
        if "schliessen" in knoepfe:
            self.schliessen_unten = QPushButton("Schließen")
            self.schliessen_unten.setToolTip("Fenster schließen (Esc); Messungen bleiben im Bild")
            self.schliessen_unten.clicked.connect(lambda *_: self.abbrechen_und_schliessen())
            kl.addWidget(self.schliessen_unten)
        for k_ in (self.ok_knopf, self.anwenden_knopf, self.abbrechen_knopf, getattr(self, "schliessen_unten", None)):
            if k_ is not None:
                k_.setMinimumWidth(92)                       # alle Knöpfe gleich breit (OK war schmaler als Anwenden/Abbrechen)
        wurzel.addWidget(self.knopfleiste)
        self.knopfleiste.setVisible(bool(knoepfe))

        hauptfenster.installEventFilter(self)                   # mitwandern, wenn das Hauptfenster bewegt/vergrößert wird
        self.hide()

    # ------------------------------------------------------------------ Auswahlzeile / Erweitert
    def set_auswahl(self, text, knopf=None, aktion=None):
        """Auswahlzeile füllen. `text` leer: Zeile ausblenden. `knopf`: Beschriftung des Knopfes rechts („ändern“),
        `aktion`: Funktion ohne Argumente; ohne Knopftext kein Knopf."""
        self.auswahl_text.setText(text or "")
        self._auswahl_zeile.setVisible(bool(text))
        self._auswahl_aktion = aktion                           # eine feste Verbindung, Aktion austauschbar
        self.auswahl_knopf.setVisible(bool(knopf))
        if knopf:
            self.auswahl_knopf.setText(knopf)

    def erweitert_zeigen(self, ja=True):
        """Bereich „Erweitert ▸“ überhaupt anbieten (nur wenn Eingaben darin liegen)."""
        self.erweitert_knopf.setVisible(bool(ja))
        if not ja:
            self.erweitert_knopf.setChecked(False)

    def _erweitert_umschalten(self, an):
        self.erweitert_knopf.setArrowType(Qt.DownArrow if an else Qt.RightArrow)
        self.erweitert_widget.setVisible(bool(an))
        self.adjustSize()

    # ------------------------------------------------------------------ Schalter für Unterklassen
    def anwenden(self):
        """Eingaben übernehmen; Rückgabe False = ungültig (Fenster bleibt offen)."""
        return True

    def abbrechen(self):
        """Eingaben verwerfen (vor dem Schließen)."""

    def ok(self):
        if self.anwenden() is not False:
            self.schliessen()

    def anwenden_gedrueckt(self):
        if self.anwenden() is not False:
            self.angewendet.emit()

    def abbrechen_und_schliessen(self):
        self.abbrechen()
        self.schliessen()

    def schliessen(self):
        if self.isVisible():
            self.hide()
        self.geschlossen.emit()

    # ------------------------------------------------------------------ Tasten
    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.anwenden_knopf is not None or self.ok_knopf is not None:
                self.anwenden_gedrueckt()
            ev.accept()
            return
        if ev.key() == Qt.Key_Escape:
            self.abbrechen_und_schliessen()
            ev.accept()
            return
        super().keyPressEvent(ev)

    # ------------------------------------------------------------------ Lage
    def _ansicht_rechteck_global(self):
        """Rechteck der 3D-Ansicht in Bildschirmkoordinaten (sonst das Hauptfenster)."""
        a = self.ansicht
        try:
            if a is not None and a.isVisible() and a.width() > 50 and a.height() > 50:
                o = a.mapToGlobal(QPoint(0, 0))
                return o.x(), o.y(), a.width(), a.height()
        except Exception:                                        # noqa: BLE001
            pass
        h = self.hauptfenster
        o = h.mapToGlobal(QPoint(0, 0))
        return o.x(), o.y(), h.width(), h.height()

    def _lage_laden(self):
        st = _einstellungen()
        if st is None:
            return None
        try:
            v = st.value(f"bedienfenster/{self.name}")
            if v:
                dx, dy = (int(float(x)) for x in str(v).split(","))
                return dx, dy
        except Exception:                                        # noqa: BLE001
            pass
        return None

    def lage_merken(self):
        """Lage als Abstand zur rechten oberen Ecke der 3D-Ansicht speichern."""
        x0, y0, b, h = self._ansicht_rechteck_global()
        self._versatz = (x0 + b - (self.x() + self.width()), self.y() - y0)
        st = _einstellungen()
        if st is not None:
            try:
                st.setValue(f"bedienfenster/{self.name}", f"{self._versatz[0]},{self._versatz[1]}")
                st.sync()
            except Exception:                                    # noqa: BLE001
                pass

    def verschieben(self, ziel):
        """Fenster nach `ziel` (obere linke Ecke, global) setzen, im Hauptfenster gehalten."""
        hf = self.hauptfenster
        o = hf.mapToGlobal(QPoint(0, 0))
        x = min(max(ziel.x(), o.x() - self.width() + MIN_SICHTBAR), o.x() + hf.width() - MIN_SICHTBAR)
        y = min(max(ziel.y(), o.y()), o.y() + hf.height() - MIN_SICHTBAR)
        self.move(x, y)

    def an_lage_setzen(self):
        """Fenster an gemerkte Lage setzen (erstes Öffnen: oben rechts in der 3D-Ansicht)."""
        if self._versatz is None:
            self._versatz = self._lage_laden() or (RAND, RAND)
        x0, y0, b, h = self._ansicht_rechteck_global()
        self.adjustSize()
        self.verschieben(QPoint(x0 + b - self.width() - self._versatz[0], y0 + self._versatz[1]))

    def zeigen(self):
        """Fenster öffnen (an gemerkter Lage) und nach vorn bringen, ohne dem Hauptfenster das Bedienen zu nehmen."""
        self.an_lage_setzen()
        self.show()
        self.raise_()
        return self

    def eventFilter(self, obj, ev):
        if obj is self.hauptfenster and self.isVisible() and ev.type() in (QEvent.Move, QEvent.Resize):
            self.an_lage_setzen()
        return False
