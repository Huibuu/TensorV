"""Rückgängig/Wiederholen für die Ansicht (UX1, Plan A.7 Vorschlag 12): Kamera, gewählte Ergebnisgröße und Farbstufen –
getrennt vom Modellzustand (`RueckgaengigMixin`). Strg+Alt+Z / Strg+Alt+Y und die Einträge im Einstellungsmenü.

Jede Änderung der Ansicht wird nach kurzer Ruhe (400 ms) als Zustand gemerkt, damit ein Zoom mit dem Mausrad ein Schritt ist und
nicht dreißig."""
from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut

STAPEL_MAX = 60
RUHE_MS = 400


class AnsichtVerlaufMixin:
    def _ansicht_verlauf_init(self):
        self._ansicht_stapel, self._ansicht_pos = [], -1
        self._ansicht_ruhe = QTimer(self)
        self._ansicht_ruhe.setSingleShot(True)
        self._ansicht_ruhe.setInterval(RUHE_MS)
        self._ansicht_ruhe.timeout.connect(self._ansicht_merken)
        self._ansicht_sperre = False
        try:
            for ereignis in ("EndInteractionEvent", "MouseWheelForwardEvent", "MouseWheelBackwardEvent"):
                self.plotter.iren.add_observer(ereignis, lambda *_: self._ansicht_ruhe.start())
        except Exception as e:                                   # noqa: BLE001 – Zusatzfunktion, nie den Start verhindern
            print(f"Ansichtsverlauf: Kamera nicht überwacht ({e})")
        for sig in (self.result_combo.currentIndexChanged, self.color_steps_spin.valueChanged):
            sig.connect(lambda *_: self._ansicht_ruhe.start())
        for taste, fn in (("Ctrl+Alt+Z", self.ansicht_zurueck), ("Ctrl+Alt+Y", self.ansicht_wiederholen)):
            QShortcut(QKeySequence(taste), self, activated=fn)
        self._ansicht_merken()

    def _ansicht_zustand(self):
        try:
            kam = tuple(tuple(float(v) for v in t) for t in self.plotter.camera_position)
        except Exception:                                        # noqa: BLE001
            kam = None
        return {"kamera": kam, "groesse": self.result_combo.currentText(), "stufen": int(self.color_steps_spin.value())}

    def _ansicht_merken(self):
        if self._ansicht_sperre:
            return
        z = self._ansicht_zustand()
        if self._ansicht_pos >= 0 and self._ansicht_stapel[self._ansicht_pos] == z:
            return
        del self._ansicht_stapel[self._ansicht_pos + 1:]          # neuer Zustand nach „zurück“ verwirft das Wiederholen
        self._ansicht_stapel.append(z)
        del self._ansicht_stapel[:-STAPEL_MAX]
        self._ansicht_pos = len(self._ansicht_stapel) - 1

    def _ansicht_setzen(self, z):
        self._ansicht_sperre = True
        try:
            if z.get("groesse") and z["groesse"] != self.result_combo.currentText():
                i = self.result_combo.findText(z["groesse"])
                if i >= 0:
                    self.result_combo.setCurrentIndex(i)
            if int(z.get("stufen", 0)) != int(self.color_steps_spin.value()):
                self.color_steps_spin.setValue(int(z["stufen"]))
            if z.get("kamera"):
                self.plotter.camera_position = z["kamera"]
            self.plotter.render()
        finally:
            self._ansicht_sperre = False
            self._ansicht_ruhe.stop()

    def ansicht_zurueck(self):
        """Letzte Änderung von Kamera, Ergebnisgröße oder Farbstufen rückgängig (nicht das Modell). True bei Erfolg."""
        self._ansicht_ruhe.stop()
        self._ansicht_merken()                                   # laufende, noch nicht gemerkte Änderung festhalten
        if self._ansicht_pos <= 0:
            self.statusBar().showMessage("Ansicht: nichts mehr rückgängig zu machen")
            return False
        self._ansicht_pos -= 1
        self._ansicht_setzen(self._ansicht_stapel[self._ansicht_pos])
        self.statusBar().showMessage("Ansicht zurückgesetzt (Strg+Alt+Y stellt sie wieder her)")
        return True

    def ansicht_wiederholen(self):
        if self._ansicht_pos >= len(self._ansicht_stapel) - 1:
            self.statusBar().showMessage("Ansicht: nichts zu wiederholen")
            return False
        self._ansicht_pos += 1
        self._ansicht_setzen(self._ansicht_stapel[self._ansicht_pos])
        return True
