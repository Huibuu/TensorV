"""Auswahlliste „Farbstufen“ (ab v3.15.1, Wunsch Anwender: Dropdown statt Zahlenfeld; ab v5.2.0 (UA4, U45) wieder eine echte
Auswahlliste, nicht editierbar – die editierbare Liste sah wie ein Eingabefeld aus).

Vorschläge stufenlos, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32; der letzte Eintrag „eigene Zahl …“ fragt eine Zahl (2 … 32) ab,
die danach als eigener Eintrag in der Liste steht.
Schnittstelle wie QSpinBox (value, setValue, valueChanged, keyboardTracking), damit Programm und Tests unverändert
bleiben; 0 = stufenlos.
"""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QInputDialog

PRESETS = (0, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32)
MAX_STEPS = 32
TEXT_SMOOTH = "stufenlos"
TEXT_OWN = "eigene Zahl …"
EIGEN = -1                                  # Daten des Eintrags „eigene Zahl …“


class StepsCombo(QComboBox):
    valueChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(False)
        for n in PRESETS:
            self.addItem(TEXT_SMOOTH if n == 0 else str(n), n)
        self.addItem(TEXT_OWN, EIGEN)
        self._value = 0
        self.activated.connect(self._gewaehlt)

    @staticmethod
    def keyboardTracking():
        """Wie QSpinBox mit setKeyboardTracking(False): erst die Auswahl übernimmt die Zahl."""
        return False

    def value(self):
        return self._value

    def _gewaehlt(self, i):
        d = self.itemData(i)
        if d == EIGEN:
            n, ok = QInputDialog.getInt(self.window(), "Farbstufen", f"Anzahl der Farbstufen (2 … {MAX_STEPS}):",
                                        self._value if self._value >= 2 else 10, 2, MAX_STEPS)
            self.setValue(n if ok else self._value)               # Abbruch: alter Wert, die Auswahl springt zurück
        else:
            self.setValue(d)

    def _eigenen_eintrag_setzen(self, n):
        """Zahl, die nicht in den Vorschlägen steht, als eigenen Eintrag vor „eigene Zahl …“ führen (höchstens einer)."""
        for i in range(self.count() - 1, -1, -1):
            d = self.itemData(i)
            if d != EIGEN and d not in PRESETS:
                self.removeItem(i)
        if n not in PRESETS:
            self.insertItem(self.count() - 1, str(n), n)

    def setValue(self, n):
        n = int(n or 0)
        n = 0 if n < 2 else min(n, MAX_STEPS)
        self.blockSignals(True)
        self._eigenen_eintrag_setzen(n)
        self.setCurrentIndex(max(0, self.findData(n)))
        self.blockSignals(False)
        if n != self._value:
            self._value = n
            self.valueChanged.emit(n)
