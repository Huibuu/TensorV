"""Tooltip-Glossar (UX1, Plan A.7 Vorschlag 6): die Begriffe der Rechnung einheitlich in Alltagsworten erklärt.

`glossar_ergaenzen(widget)` hängt an jedes Bedienelement, dessen Beschriftung einen Begriff enthält, einen kurzen Satz an den
Tooltip (einmal je Element). „Begriffe …“ im Einstellungsmenü zeigt die ganze Liste."""
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

GLOSSAR = {
    "Lastfall": "Eine vollständige Belastungssituation (Kräfte, Lager, Temperatur), die für sich gerechnet und ausgewertet wird, "
                "z. B. „Betrieb“ und „Montage“.",
    "Lastschritt": "Ein Abschnitt innerhalb eines Lastfalls: die Last wird nicht auf einmal, sondern in Schritten aufgebracht "
                   "(z. B. erst anziehen, dann belasten, dann entlasten). Das Ergebnis gibt es je Lastschritt.",
    "Inkrement": "Ein kleiner Rechenschritt, in den die Exact-Rechnung einen Lastschritt zerlegt, damit die Lösung sicher "
                 "gefunden wird. Mehr Inkremente = langsamer, aber robuster.",
    "Iteration": "Ein Verbesserungsversuch der Rechnung: sie wiederholt sich, bis die Lösung genau genug ist. Viele Iterationen "
                 "pro Schritt deuten auf ein schwieriges Problem (Kontakt, große Verformung) hin.",
    "Durchlauf": "Eine komplette Rechnung mit allen Lastfällen. Bei Kontakt mit wahrem Abstand rechnet Exact mehrfach, bis "
                 "die Kontaktflächen stimmen – jede Wiederholung ist ein Durchlauf.",
    "Residuum": "Restfehler der Gleichungen: wie weit die gefundene Lösung noch von „genau“ entfernt ist. Je kleiner, desto "
                "besser; die Rechnung stoppt, wenn der Wert klein genug ist.",
}
_MARKE = "​"          # unsichtbar: Tooltip wurde schon ergänzt


def begriffe_text():
    return "\n\n".join(f"{k}\n  {v}" for k, v in GLOSSAR.items())


def glossar_ergaenzen(wurzel):
    """Tooltips aller Elemente unter `wurzel`, deren Text einen Glossar-Begriff enthält, um den Satz dazu ergänzen. Gibt die
    Zahl der ergänzten Elemente zurück."""
    n = 0
    for w in wurzel.findChildren(QWidget):
        text = getattr(w, "text", None)
        text = text() if callable(text) else ""
        if not isinstance(text, str) or not text:
            continue
        tip = w.toolTip()
        if tip.endswith(_MARKE):
            continue
        for begriff, erklaerung in GLOSSAR.items():
            if begriff.lower() in text.lower():
                w.setToolTip((tip + "\n\n" if tip else "") + f"{begriff}: {erklaerung}{_MARKE}")
                n += 1
                break
    return n


def begriffe_dialog(parent):
    d = QDialog(parent)
    d.setWindowTitle("Begriffe")
    d.resize(560, 460)
    lay = QVBoxLayout(d)
    lay.addWidget(QLabel("Diese Begriffe verwendet das Programm in Meldungen, Fortschrittsfenstern und Ergebnissen:"))
    t = QPlainTextEdit(begriffe_text())
    t.setReadOnly(True)
    lay.addWidget(t)
    d.exec()
    return d
