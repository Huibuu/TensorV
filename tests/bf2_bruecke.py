"""BF2-Brücke für Tests: Lager, Last, Wärme, Kontakt und Werkstoff sind Bedienfenster (nicht modal) statt modaler Dialoge.

Frühere Tests bedienten den Dialog, indem sie `QDialog.exec` durch eine Funktion ersetzten, die die Felder füllte und
„angenommen“ zurückgab. Diese Brücke macht dasselbe mit dem Bedienfenster: Wird `QDialog.exec` ersetzt, ruft `zeigen()` die
Ersatzfunktion mit dem Formular des Fensters auf und drückt danach „OK“ (angenommen) bzw. „Abbrechen“ – also derselbe Weg wie
mit der Maus. Ohne ersetztes `exec` öffnet das Fenster ganz normal (nicht blockierend). Das Fenster „Kontakt anlegen“ drückt
ohne Ersatzfunktion selbst „OK“ (früher legte `on_add_contact` ohne Dialog sofort an).

Benutzung: `import bf2_bruecke  # noqa` am Anfang des Tests (tests/ liegt im Suchpfad)."""
from PySide6.QtWidgets import QDialog

from src.ui.formularfenster import FormularFenster

_EXEC_ORIGINAL = QDialog.exec
_ZEIGEN_ORIGINAL = FormularFenster.zeigen


def _zeigen(self):
    if self.name == "kontakt" and self.bearbeitet is None:      # früher ohne Dialog: sofort anlegen
        if self.bei_auswahl is not None:
            self.auswahl_geaendert()
        self.ok()
        return self
    if QDialog.exec is not _EXEC_ORIGINAL:                      # der Test bedient den "Dialog" selbst
        if self.bei_auswahl is not None:
            self.auswahl_geaendert()
        ergebnis = QDialog.exec(self.formular)
        if ergebnis == QDialog.Accepted or ergebnis == int(QDialog.Accepted):
            self.ok()
        else:
            self.abbrechen_und_schliessen()
        return self
    return _ZEIGEN_ORIGINAL(self)


FormularFenster.zeigen = _zeigen
