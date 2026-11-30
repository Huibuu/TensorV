"""Qt-Anbindung des Hängerwächters (PR9, `src/haengerwaechter.py`): Wächterfaden + Zeile „Keine Meldung seit …“ im Fenster.

Gebrauch in einem Fortschrittsfenster:
    self._ueb = haenger_anzeige.Ueberwachung(self, "Berechnung", gpu=True)      # im Konstruktor
    layout.addWidget(self._ueb.label)
    self._ueb.melde()                                                           # bei jeder Meldung der Rechnung
    self._ueb.stop()                                                            # am Ende (finish/beenden/closeEvent)
Die Zeile wird von einem Zeitgeber im Fenster aktualisiert; sie bewegt sich nur, solange die Oberfläche läuft. Blockiert der
Hauptfaden (Rapid-Modus), meldet der Wächterfaden selbst: Protokoll, Taskleiste blinkt, Warnfenster (haengerwaechter.py)."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

from src import haengerwaechter as HW

_FARBE = {1: "#d9902b", 2: "#d9902b", 3: "#d64545"}


class Ueberwachung:
    def __init__(self, fenster, name, gpu=False, **wachter_args):
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setVisible(False)
        try:
            eltern = fenster.parent() or fenster
            hwnd = int(eltern.window().winId())
        except Exception:                                        # noqa: BLE001 – ohne Fenster kein Blinken
            hwnd = None
        self.waechter = HW.Haengerwaechter(name, gpu=gpu, hwnd=hwnd, **wachter_args)
        self.waechter.start()
        self._zeitgeber = QTimer(fenster)
        self._zeitgeber.setInterval(1000)
        self._zeitgeber.timeout.connect(self.aktualisieren)
        self._zeitgeber.start()
        self._aktiv = True

    def melde(self):
        if self._aktiv:
            self.waechter.melde()
            if not self.label.isHidden():
                self.label.setVisible(False)

    def aktualisieren(self):
        if not self._aktiv:
            return
        stufe, text = self.waechter.text()
        if not text:
            self.label.setVisible(False)
            return
        self.label.setStyleSheet(f"color: {_FARBE.get(stufe, '#d9902b')}; font-weight: bold;")
        self.label.setText(text)
        self.label.setVisible(True)

    def stop(self):
        self._aktiv = False
        self.waechter.stop()
        self._zeitgeber.stop()
        self.label.setVisible(False)
