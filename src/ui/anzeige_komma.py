"""UB3 (N141/N151-Reste): Dezimalkomma in allen Anzeigetexten des Programms an einer Stelle.

Alle Texte, die das Programm in Beschriftungen, Meldungsfenstern, Hinweisen, Statuszeile, Baum- und Listeneinträgen
anzeigt, laufen über `src.zahlformat.komma` (Punkt → Komma bei freistehenden Dezimalzahlen; Versionsnummern wie 5.3.94,
Dateinamen und schon deutsche Zahlen bleiben unverändert). Eingabefelder bleiben unberührt (dort gilt `zahl_lesen`).
Intern (Dateien, Rechnung, Eingabe) bleibt alles mit Punkt. `installieren()` ist idempotent."""
import re

from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QLabel, QMessageBox, QStatusBar, QTreeWidgetItem, QWidget

from src.zahlformat import komma as _komma

_FERTIG = False
# Zahlenliste in eckigen Klammern („[0.0, -1000.0, 0.0]“, auch mit „frei“): mit Dezimalkomma wäre das Komma zugleich
# Trennzeichen („[0,0, -1000,0, 0,0]“) und unlesbar.
_WERT = r"(?:[-+−]?\d+(?:\.\d+)?|frei)"
_LISTE = re.compile(r"\[\s*" + _WERT + r"(?:\s*,\s+" + _WERT + r")+\s*\]")


def _liste(m):
    if "." not in m.group(0):
        return m.group(0)
    return "[" + "; ".join(re.sub(r"\.0$", "", t.strip()) for t in m.group(0)[1:-1].split(",")) + "]"


def komma(text):
    """Dezimalkomma wie `zahlformat.komma`; Zahlenlisten bekommen zusätzlich „;“ als Trennzeichen, ohne „.0“."""
    return _komma(_LISTE.sub(_liste, str(text)))


def _text_arg(orig, index=1):
    """Ersetzt in `orig` das Textargument (Position `index`, bei Methoden ohne self gezählt ab 1) durch die Komma-Fassung."""
    def neu(self, *a, **kw):
        a = list(a)
        if len(a) > index - 1 and isinstance(a[index - 1], str):
            a[index - 1] = komma(a[index - 1])
        return orig(self, *a, **kw)
    neu.__wrapped_ub3__ = True
    return neu


def _statisch(orig):
    """QMessageBox.question/information/warning/critical(parent, titel, text, …): Titel und Text umsetzen."""
    def neu(parent, titel="", text="", *a, **kw):
        return orig(parent, komma(titel) if isinstance(titel, str) else titel,
                    komma(text) if isinstance(text, str) else text, *a, **kw)
    neu.__wrapped_ub3__ = True
    return neu


def installieren():
    global _FERTIG
    if _FERTIG:
        return
    _FERTIG = True
    QLabel.setText = _text_arg(QLabel.setText)
    QWidget.setToolTip = _text_arg(QWidget.setToolTip)
    QStatusBar.showMessage = _text_arg(QStatusBar.showMessage)
    QMessageBox.setText = _text_arg(QMessageBox.setText)
    QMessageBox.setInformativeText = _text_arg(QMessageBox.setInformativeText)
    QMessageBox.setDetailedText = _text_arg(QMessageBox.setDetailedText)
    QStandardItem.setText = _text_arg(QStandardItem.setText)
    QTreeWidgetItem.setText = _text_arg(QTreeWidgetItem.setText, 2)
    for name in ("question", "information", "warning", "critical"):
        setattr(QMessageBox, name, staticmethod(_statisch(getattr(QMessageBox, name))))
    QLabel.__init__ = _init_text(QLabel.__init__)
    QStandardItem.__init__ = _init_text(QStandardItem.__init__)


def _init_text(orig):
    """Konstruktor mit Text als erstem Argument (QLabel("…"), QStandardItem("…")): Text umsetzen."""
    def neu(self, *a, **kw):
        if a and isinstance(a[0], str):
            a = (komma(a[0]),) + tuple(a[1:])
        return orig(self, *a, **kw)
    neu.__wrapped_ub3__ = True
    return neu


_UEBERSETZER = []


def deutsche_standardknoepfe(app):
    """UB3 (N188): Standardknöpfe von Qt („Yes“/„No“/„Cancel“) auf Deutsch (Qt-Übersetzung qtbase_de aus PySide6)."""
    if _UEBERSETZER:
        return True
    import os
    import PySide6
    from PySide6.QtCore import QTranslator
    ordner = os.path.join(os.path.dirname(PySide6.__file__), "translations")
    for name in ("qtbase_de", "qt_de"):
        t = QTranslator(app)
        if t.load(name, ordner) and app.installTranslator(t):
            _UEBERSETZER.append(t)
    return bool(_UEBERSETZER)
