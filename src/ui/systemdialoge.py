"""Systemprüfung und Fehlerbericht in der Oberfläche (PR9, Doku 40 „Startprüfung“, „Fehlerprotokoll“).

`installiere(fenster)` – einzige Anbindung an das Hauptfenster (eine Zeile in `main.py`, nach `window.show()`):
* trägt „Systemprüfung …“ und „Fehlerbericht speichern …“ im Einstellungsmenü ein,
* startet die Startprüfung in einem Hintergrundfaden (das Fenster bleibt sofort bedienbar); Ergebnis als Zeile in der
  Statusleiste, bei gesperrtem Modus zusätzlich ein Dialog mit Ursache und Abhilfe (nur einmal je Programmlauf),
* fragt nach einem Absturz des letzten Programmlaufs, ob ein Fehlerbericht gespeichert werden soll,
* leitet Qt-Meldungen (Warnungen, Fehler) ins Protokoll.
Ohne Bildschirm (Plattform „offscreen“, Tests) erscheinen keine Dialoge, die Ergebnisse stehen im Fenster-Attribut
`_systempruefung`."""
import os
import threading
from datetime import datetime
from html import escape

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QTextBrowser, QVBoxLayout)

from src import protokoll, startpruefung as SP

_FARBE = {SP.OK: "#2e9e4f", SP.WARNUNG: "#d9902b", SP.FEHLER: "#d64545"}
_MARKE = {SP.OK: "●", SP.WARNUNG: "▲", SP.FEHLER: "■"}


def _ohne_bildschirm():
    return QApplication.platformName() == "offscreen"


def pruefung_als_html(pruefung):
    z = []
    kopf = {SP.OK: "Alles in Ordnung.", SP.WARNUNG: "Es gibt Hinweise.", SP.FEHLER: "Es gibt Probleme."}[pruefung.status]
    z.append(f"<p><b>{kopf}</b></p>")
    modi = []
    modi.append("Rapid-Modus: " + ("nutzbar" if pruefung.schnellmodus else "<b>gesperrt</b>"))
    modi.append("Exact-Modus: " + ("nutzbar" if pruefung.praezisionsmodus else "<b>gesperrt</b>"))
    z.append("<p>" + " &nbsp;·&nbsp; ".join(modi) + "</p>")
    for p in pruefung.punkte:
        z.append(f"<p><span style='color:{_FARBE[p.status]}'>{_MARKE[p.status]}</span> <b>{escape(p.titel)}</b><br>"
                 f"{escape(p.text)}")
        if p.abhilfe and p.status != SP.OK:
            z.append(f"<br><i>Abhilfe:</i> {escape(p.abhilfe)}")
        z.append("</p>")
    return "".join(z)


def fehlerbericht_speichern(eltern):
    """Dialog „Fehlerbericht speichern“: Zielort wählen, ZIP schreiben, Ort melden. Rückgabe: Pfad oder None."""
    vorschlag_ordner = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(vorschlag_ordner):
        vorschlag_ordner = os.path.expanduser("~")
    vorschlag = os.path.join(vorschlag_ordner, f"FEM_Fehlerbericht_{datetime.now():%Y%m%d_%H%M%S}.zip")
    ziel, _ = QFileDialog.getSaveFileName(
        eltern, "Fehlerbericht speichern (Protokolle und Systemdaten, ohne Projekte und persönliche Angaben)",
        vorschlag, "ZIP-Datei (*.zip)")
    if not ziel:
        return None
    try:
        namen = protokoll.fehlerbericht_schreiben(ziel)
    except Exception as e:                                       # noqa: BLE001
        QMessageBox.critical(eltern, "Fehlerbericht", f"Der Fehlerbericht konnte nicht geschrieben werden:\n{e}")
        return None
    QMessageBox.information(
        eltern, "Fehlerbericht gespeichert",
        f"Gespeichert: {ziel}\n\nEnthalten sind {len(namen)} Dateien: Systemdaten und die Protokolle der letzten Programmläufe. "
        "Projekte und CAD-Modelle sind nicht dabei; Benutzername, Benutzerordner, Rechnername und E-Mail-Adressen sind "
        "entfernt. Bitte die ZIP-Datei dem Entwickler schicken.")
    return ziel


class SystemPruefDialog(QDialog):
    def __init__(self, eltern, pruefung, neu_pruefen=None):
        super().__init__(eltern)
        self.setWindowTitle("Systemprüfung")
        self.resize(640, 520)
        self._neu = neu_pruefen
        lay = QVBoxLayout(self)
        self.ansicht = QTextBrowser()
        self.ansicht.setOpenExternalLinks(False)
        lay.addWidget(self.ansicht, 1)
        self.zeit = QLabel()
        lay.addWidget(self.zeit)
        knoepfe = QHBoxLayout()
        self.b_neu = QPushButton("Erneut prüfen")
        self.b_neu.setEnabled(neu_pruefen is not None)
        self.b_neu.clicked.connect(self._neu_pruefen)
        self.b_bericht = QPushButton("Fehlerbericht speichern …")
        self.b_bericht.clicked.connect(lambda: fehlerbericht_speichern(self))
        b_zu = QPushButton("Schließen")
        b_zu.clicked.connect(self.accept)
        knoepfe.addWidget(self.b_neu)
        knoepfe.addWidget(self.b_bericht)
        knoepfe.addStretch(1)
        knoepfe.addWidget(b_zu)
        lay.addLayout(knoepfe)
        self.setze(pruefung)

    def setze(self, pruefung):
        self.pruefung = pruefung
        self.ansicht.setHtml(pruefung_als_html(pruefung))
        self.zeit.setText(f"Prüfdauer {pruefung.dauer_s:.1f} s".replace(".", ","))

    def _neu_pruefen(self):
        self.b_neu.setEnabled(False)
        self.b_neu.setText("Prüfung läuft …")
        QApplication.processEvents()
        try:
            self.setze(self._neu())
        finally:
            self.b_neu.setText("Erneut prüfen")
            self.b_neu.setEnabled(True)


class _Bote(QObject):
    fertig = Signal(object)


def qt_meldungen_protokollieren():
    """Qt-Meldungen (Warnung, Kritisch, Fatal) ins Protokoll statt nur auf den (unsichtbaren) Konsolenkanal."""
    import logging
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    log = logging.getLogger("fem")
    stufe = {QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
             QtMsgType.QtFatalMsg: logging.CRITICAL}

    def handler(art, kontext, text):
        s = stufe.get(art)
        if s is not None and text:
            log.log(s, "Qt: %s", text)

    qInstallMessageHandler(handler)


def installiere(fenster, pruefen=True, nachfragen=None):
    """Systemprüfung und Fehlerbericht an das Hauptfenster hängen (siehe Modulkopf). `pruefen=False`: nur Menü
    (Tests). `nachfragen`: Dialoge zulassen (Standard: nicht ohne Bildschirm)."""
    nachfragen = (not _ohne_bildschirm()) if nachfragen is None else nachfragen
    fenster._systempruefung = None
    try:
        qt_meldungen_protokollieren()
    except Exception as e:                                       # noqa: BLE001
        print(f"Qt-Meldungen nicht im Protokoll: {e}")
    menue = getattr(fenster, "hilfe_menu", None) or getattr(fenster, "settings_menu", None)   # EW1: Menü Hilfe
    if menue is not None:
        vor = next((a for a in menue.actions() if a.text() == "Protokoll öffnen"), None)       # EW1: vor „Protokoll öffnen“
        for text, fkt in (("Systemprüfung …", lambda *_: zeige_pruefung(fenster)),
                          ("Fehlerbericht speichern …", lambda *_: fehlerbericht_speichern(fenster))):
            a = QAction(text, menue)
            a.triggered.connect(fkt)
            if vor is not None:
                menue.insertAction(vor, a)
            else:
                menue.addAction(a)
    if not pruefen:
        return
    bote = _Bote(fenster)
    fenster._systempruefung_bote = bote

    def angekommen(erg):
        fenster._systempruefung = erg
        print("Startprüfung:\n" + erg.text())
        try:
            fenster.statusBar().showMessage(erg.kurz(), 20000)
        except Exception:                                         # noqa: BLE001
            pass
        if nachfragen and (erg.gesperrt_schnell or erg.gesperrt_praezise):
            zeige_pruefung(fenster)
    bote.fertig.connect(angekommen)

    def arbeit():
        try:
            erg = SP.pruefe_system()
        except Exception as e:                                    # noqa: BLE001
            print(f"Startprüfung fehlgeschlagen: {e}")
            return
        bote.fertig.emit(erg)
    threading.Thread(target=arbeit, name="startpruefung", daemon=True).start()
    if nachfragen:
        QTimer.singleShot(1500, lambda: _nach_absturz_fragen(fenster))


def zeige_pruefung(fenster):
    erg = getattr(fenster, "_systempruefung", None) or SP.pruefe_system()
    fenster._systempruefung = erg
    dlg = SystemPruefDialog(fenster, erg, neu_pruefen=lambda: _neu(fenster))
    dlg.exec()


def _neu(fenster):
    fenster._systempruefung = SP.pruefe_system()
    return fenster._systempruefung


def _nach_absturz_fragen(fenster):
    """Hat der letzte Programmlauf nicht sauber geendet, einmal anbieten, einen Fehlerbericht zu speichern."""
    try:
        fruehere = protokoll.fruehere_abstuerze()
    except Exception as e:                                        # noqa: BLE001
        print(f"Absturzsuche nicht möglich: {e}")
        return
    if not fruehere:
        return
    neueste = fruehere[0]
    antwort = QMessageBox.question(
        fenster, "Letzter Programmlauf nicht sauber beendet",
        f"Der Programmlauf vom {neueste['zeit']:%d.%m.%Y %H:%M} ist abgestürzt oder unerwartet beendet worden "
        f"({neueste['grund']}).\n\nEin Fehlerbericht (Protokolle und Systemdaten, ohne Projekte und persönliche Angaben) hilft, "
        "die Ursache zu finden. Jetzt speichern?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
    for f in fruehere:
        protokoll.absturz_gemeldet(f["pfad"])
    if antwort == QMessageBox.Yes:
        fehlerbericht_speichern(fenster)
