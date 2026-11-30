"""Bedienung des Berichts als PowerPoint (PP1): Knopf „Bericht (PowerPoint)“ und Einstellungen → „PowerPoint-Vorlage …“."""
import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressDialog,
                               QPushButton, QVBoxLayout)

from src import bericht_pptx as P

SCHLUESSEL = "bericht/pptx_vorlage"         # Einstellung: Pfad der eigenen Vorlage ("" = mitgelieferte)
TITEL = "Bericht als PowerPoint"


def _einstellungen(fenster):
    from src.tutorial import _einstellungen as e      # in Testläufen die Testdatei
    return e(fenster)


def eigene_vorlage(fenster):
    return str(_einstellungen(fenster).value(SCHLUESSEL, "") or "")


def setze_vorlage(fenster, pfad):
    s = _einstellungen(fenster)
    s.setValue(SCHLUESSEL, pfad or "")
    s.sync()


def exportieren(fenster):
    """Datei wählen, PowerPoint erstellen, Fortschritt und Meldungen zeigen. Rückgabe: Ergebnis-dict oder None."""
    from src.postprocessing import bericht as B
    if not fenster._bericht_bereit():
        return None
    try:
        P._pptx()
    except P.PptxFehlt as e:
        QMessageBox.warning(fenster, TITEL, str(e))
        return None
    base = os.path.splitext(fenster.project_file or fenster.cad_path or "ergebnis")[0] + "_Bericht.pptx"
    pfad, _ = QFileDialog.getSaveFileName(fenster, "Bericht als PowerPoint speichern", base, "PowerPoint (*.pptx)")
    if not pfad:
        return None
    if os.path.splitext(pfad)[1].lower() != ".pptx":
        pfad += ".pptx"
    dlg = QProgressDialog("PowerPoint wird erstellt …", None, 0, 0, fenster)
    dlg.setWindowTitle(TITEL)
    dlg.setMinimumDuration(0)
    dlg.setWindowModality(Qt.WindowModal)
    dlg.show()

    def fortschritt(text, i, n):
        dlg.setLabelText(f"PowerPoint: {text} ({i}/{n})")
        QApplication.processEvents()

    try:
        r = P.erstelle(fenster, pfad, vorlage=eigene_vorlage(fenster), fortschritt=fortschritt)
    except (B.BerichtFehler, P.VorlageFehler, P.PptxFehlt) as e:
        dlg.close()
        QMessageBox.warning(fenster, TITEL, str(e))
        return None
    except Exception as e:                                  # noqa: BLE001 – Fehler dem Nutzer zeigen, nicht abstürzen
        dlg.close()
        QMessageBox.critical(fenster, TITEL, f"Die PowerPoint-Datei konnte nicht erstellt werden:\n{e}")
        return None
    dlg.close()
    dauer = f"{r['dauer_s']:.1f}".replace(".", ",")
    fenster.statusBar().showMessage(f"PowerPoint gespeichert: {pfad} ({r['folien']} Folien, {dauer} s)")
    if r["meldung"]:
        QMessageBox.information(fenster, TITEL, r["meldung"])
    if QApplication.platformName() != "offscreen" and hasattr(os, "startfile"):
        try:
            os.startfile(pfad)
        except OSError as e:                                # kein Programm für .pptx: Datei liegt trotzdem vor
            fenster.statusBar().showMessage(f"PowerPoint gespeichert: {pfad} (automatisches Öffnen nicht möglich: {e})")
    return r


class VorlageDialog(QDialog):
    """Eigene PowerPoint-Vorlage wählen oder zur mitgelieferten zurückkehren."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster
        self.setWindowTitle("PowerPoint-Vorlage")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        info = QLabel("Vorlage für „Bericht (PowerPoint)“: Logo, Farben und Schrift kommen aus dieser Datei. Am einfachsten "
                      "eine Kopie der mitgelieferten Vorlage anpassen: Sie liegt im Ordner „vorlagen“ im Programmordner (Knopf „Vorlagen-Ordner "
                      "öffnen“, dort auch die Anleitung LIESMICH). Die Kopie am besten außerhalb des Programmordners speichern, "
                      "zum Beispiel unter „Dokumente“.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.aktuell = QLabel()
        self.aktuell.setWordWrap(True)
        self.aktuell.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.aktuell)
        reihe = QHBoxLayout()
        self.b_waehlen = QPushButton("Eigene Vorlage wählen …")
        self.b_waehlen.clicked.connect(lambda *_: self.waehlen())
        self.b_standard = QPushButton("Mitgelieferte verwenden")
        self.b_standard.clicked.connect(lambda *_: self.standard())
        self.b_ordner = QPushButton("Vorlagen-Ordner öffnen")
        self.b_ordner.clicked.connect(lambda *_: QDesktopServices.openUrl(QUrl.fromLocalFile(P.VORLAGEN_ORDNER)))
        zu = QPushButton("Schließen")
        zu.clicked.connect(self.accept)
        for b in (self.b_waehlen, self.b_standard, self.b_ordner):
            reihe.addWidget(b)
        reihe.addStretch(1)
        reihe.addWidget(zu)
        lay.addLayout(reihe)
        self.zeige()

    def zeige(self):
        pfad = eigene_vorlage(self.fenster)
        self.aktuell.setText(f"<b>Aktuell:</b> eigene Vorlage<br>{pfad}" if pfad else "<b>Aktuell:</b> mitgelieferte Vorlage")
        self.b_standard.setEnabled(bool(pfad))

    def waehlen(self):
        start = eigene_vorlage(self.fenster) or P.VORLAGEN_ORDNER
        pfad, _ = QFileDialog.getOpenFileName(self, "PowerPoint-Vorlage wählen", start, "PowerPoint (*.pptx *.potx)")
        if not pfad:
            return
        try:
            _datei, meldung = P.waehle_vorlage(pfad)
        except P.PptxFehlt as e:
            QMessageBox.warning(self, "PowerPoint-Vorlage", str(e))
            return
        if meldung:                                          # unbrauchbar: nicht übernehmen
            QMessageBox.warning(self, "PowerPoint-Vorlage",
                                meldung.replace("Es wurde die mitgelieferte Vorlage verwendet.", "Die Datei wurde nicht übernommen."))
            return
        setze_vorlage(self.fenster, pfad)
        self.zeige()

    def standard(self):
        setze_vorlage(self.fenster, "")
        self.zeige()


def vorlage_dialog(fenster):
    VorlageDialog(fenster).exec()
