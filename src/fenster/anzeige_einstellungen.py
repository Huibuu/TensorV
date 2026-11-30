"""Anzeige-Einstellungen: Farbskala (auch farbenblind-tauglich) (UX1, Plan A.7 Vorschlag 8; der Schriftgrößenregler entfiel mit N51).

Sie steht im Einstellungsmenü, wird in den Programmeinstellungen gemerkt (nicht im Projekt) und gilt für alle Ergebnisbilder
einschließlich Bericht (Farbkarte zentral in `festigkeit_felder.farbkarte`)."""
from PySide6.QtGui import QActionGroup

from src.postprocessing import festigkeit_felder as FF

FARBSKALEN = (("standard", "Standard (bunt)"), ("viridis", "Viridis (farbenblind-tauglich)"),
              ("cividis", "Cividis (Rot-Grün-Schwäche)"), ("plasma", "Plasma"))


class AnzeigeEinstellungenMixin:
    def _anzeige_menue_bauen(self, menu):
        """Untermenü „Farbskala“ an das Einstellungsmenü hängen und den gemerkten Wert anwenden (N51: der Schriftgrößenregler ist entfernt)."""
        self._anzeige_laden()
        sub = menu.addMenu("Farbskala der Ergebnisse")
        gruppe = QActionGroup(sub)
        self._farbskala_aktionen = {}
        for key, text in FARBSKALEN:
            a = sub.addAction(text)
            a.setCheckable(True)
            a.setChecked(key == FF.FARBSKALA)
            a.setActionGroup(gruppe)
            a.triggered.connect(lambda _=False, k=key: self.set_farbskala(k))
            self._farbskala_aktionen[key] = a

    def _anzeige_laden(self):
        st = self._recent_settings()
        key = str(st.value("farbskala", "standard") or "standard")
        FF.FARBSKALA = key if key in dict(FARBSKALEN) else "standard"

    def set_farbskala(self, key):
        if key not in dict(FARBSKALEN):
            return
        FF.FARBSKALA = key
        self._recent_settings().setValue("farbskala", key)
        a = getattr(self, "_farbskala_aktionen", {}).get(key)
        if a is not None and not a.isChecked():
            a.setChecked(True)
        if getattr(self, "computed_results", None) is not None or getattr(self, "praezise_ergebnis", None) is not None:
            self._result_version = getattr(self, "_result_version", 0) + 1       # Darstellungs-Zwischenspeicher ungültig
            self.update_results_visualization()
        self.statusBar().showMessage("Farbskala: " + dict(FARBSKALEN)[key])
