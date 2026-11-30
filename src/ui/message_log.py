"""Meldungsliste: Verlauf aller Statuszeilen-Meldungen, die sonst überschrieben werden.

`install_message_log(window)` fängt `statusBar().showMessage` ab (Aufrufe aus dem Programm), sammelt Zeit + Text und
hängt rechts in die Statusleiste einen Knopf „🔔 n“, der die Liste öffnet. Rein ergänzend: die Statuszeile selbst
verhält sich unverändert.
"""
import time

from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
                               QToolButton, QLabel)
from PySide6.QtGui import QColor

MAX_ENTRIES = 300
_BAD = ("fehler", "nicht möglich", "nicht gestartet", "ungültig", "abgebrochen", "nicht konvergiert", "⚠")
_IGNORE = ("", "Ready", "Bereit")


def is_problem(text):
    t = text.lower()
    return any(k in t for k in _BAD)


class MessageLog:
    def __init__(self, window):
        self.window = window
        self.entries = []              # (Zeit, Text, Problem?)
        self.unseen = 0
        self.button = QToolButton()
        self.button.setObjectName("SbItem")
        self.button.setAutoRaise(True)
        self.button.setToolTip("Meldungsverlauf – alle Hinweise der Statuszeile")
        self.button.clicked.connect(self.show_dialog)
        window.statusBar().addPermanentWidget(self.button)
        self._update_button()

    def add(self, text):
        text = str(text).strip()
        if text in _IGNORE:
            return
        if self.entries and self.entries[-1][1] == text:
            return
        self.entries.append((time.strftime("%H:%M:%S"), text, is_problem(text)))
        del self.entries[:-MAX_ENTRIES]
        self.unseen += 1
        self._update_button()

    def _update_button(self):
        bad = sum(1 for e in self.entries[-self.unseen:] if e[2]) if self.unseen else 0
        # U74: nur Probleme zählen – die Zahl aller Statuszeilen sagt dem Einsteiger nichts (Tooltip nennt sie)
        self.button.setText("🔔" + (f" ⚠ {bad}" if bad else ""))
        self.button.setToolTip("Meldungsverlauf – alle Hinweise der Statuszeile" + (f" ({self.unseen} neu)" if self.unseen else ""))

    def show_dialog(self):
        d = QDialog(self.window)
        d.setWindowTitle("Meldungsverlauf")
        d.resize(760, 420)
        lay = QVBoxLayout(d)
        lst = QListWidget()
        for t, text, bad in reversed(self.entries):          # neueste oben
            it = QListWidgetItem(f"{t}   {text}")
            if bad:
                it.setForeground(QColor("#c62828"))
            lst.addItem(it)
        lay.addWidget(lst if self.entries else QLabel("Noch keine Meldungen."))
        row = QHBoxLayout()
        clear = QPushButton("Liste leeren")
        close = QPushButton("Schließen")
        row.addStretch(1)
        row.addWidget(clear)
        row.addWidget(close)
        lay.addLayout(row)

        def do_clear():
            self.entries.clear()
            lst.clear()
            self.unseen = 0
            self._update_button()
        clear.clicked.connect(do_clear)
        close.clicked.connect(d.accept)
        self.unseen = 0
        self._update_button()
        d.exec()


def install_message_log(window):
    log = MessageLog(window)
    sb = window.statusBar()
    orig = sb.showMessage

    def show_message(text, timeout=0):
        try:
            log.add(text)
        except Exception:
            pass
        return orig(text, timeout)
    sb.showMessage = show_message
    return log
