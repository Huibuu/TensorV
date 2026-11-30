"""Bedienhilfen für den Ablauftest (Paket WT1, Doku 57 § 3.2 T7): Mausklick ins 3D-Bild, Dialoge ausfüllen und mit OK bestätigen,
Bilder des Fensters, Warten auf die Rechnung. Nichts davon ruft interne Setter auf: der Test klickt Knöpfe, tippt in Felder
und wählt Flächen mit dem Mauszeiger, wie es der Anwender tut. Nur die Dateidialoge des Betriebssystems (Öffnen/Speichern)
sind ersetzt, weil sie sich nicht von außen bedienen lassen; sie liefern den Pfad, den der Anwender dort eintippen würde."""
import os
import time

import vtk
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit, QMessageBox,
                               QInputDialog, QPushButton, QWidget)

from src.ui.formularfenster import FormularFenster                 # noqa: E402

app = QApplication.instance()

MELDUNGEN = []            # (Art, Titel, Text) aller Meldungsfenster, die das Programm gezeigt hat
UNERWARTET = []           # Dialoge, für die der Test keine Eingabe vorgesehen hat
PRUEFLISTEN = []          # Texte der Prüfliste vor dem Rechnen (nur sichtbar, wenn nicht offscreen)
_HANDLER = []             # Warteschlange: wie der nächste Dialog bedient wird
_DATEIEN = []             # Warteschlange: Pfade für den nächsten Dateidialog
_ANTWORT = {"frage": QMessageBox.Yes}


def verarbeite(n=3, pause=0.0):
    for _ in range(n):
        app.processEvents()
        if pause:
            time.sleep(pause)


def warte(bedingung, timeout=60.0, takt=0.05):
    """Wartet (Ereignisschleife läuft), bis `bedingung()` wahr wird. True, wenn sie wahr wurde."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if bedingung():
            return True
        time.sleep(takt)
    return bool(bedingung())


# ------------------------------------------------------------------------------------------------------ Dialoge
def dialog_bedienen(handler):
    """Der nächste Dialog wird mit `handler(dialog)` bedient; Rückgabe "abbruch" bricht ab, sonst wird OK geklickt."""
    _HANDLER.append(handler)


def datei_vorgeben(pfad):
    _DATEIEN.append(pfad)


def knopf_klicken(dlg, text):
    for b in dlg.findChildren(QPushButton):
        if b.text().replace("&", "").strip() == text and b.isVisibleTo(dlg):
            b.click()
            return True
    return False


def _ok_klicken(dlg):
    for bb in dlg.findChildren(QDialogButtonBox):
        ok = bb.button(QDialogButtonBox.Ok) or bb.button(QDialogButtonBox.Yes) or bb.button(QDialogButtonBox.Save)
        if ok is not None:
            if ok.isEnabled():
                ok.click()
            return
    dlg.accept()


def _exec(self):
    h = _HANDLER.pop(0) if _HANDLER else None
    self.show()
    verarbeite(3)
    if hasattr(self, "rechnen_btn") and hasattr(self, "punkte"):       # Prüfliste vor dem Rechnen
        PRUEFLISTEN.append([f"{p.stufe}: {p.text}" for p in self.punkte])
        print("PRUEFLISTE " + " | ".join(PRUEFLISTEN[-1])[:300], flush=True)
        if h is not None:
            h(self)
        self.rechnen_btn.click()
        verarbeite(2)
        return QDialog.Accepted if self.result() else QDialog.Rejected
    if h is None:
        UNERWARTET.append(self.windowTitle())
        if isinstance(self, QMessageBox):
            for b in self.buttons():
                if self.buttonRole(b) in (QMessageBox.AcceptRole, QMessageBox.YesRole):
                    b.click()
                    break
            else:
                self.close()
        else:
            self.reject()
        verarbeite(2)
        return self.result()
    antwort = h(self)
    verarbeite(2)
    if self.isVisible():
        if antwort == "abbruch":
            self.reject()
        elif not isinstance(self, QMessageBox):
            _ok_klicken(self)
    verarbeite(2)
    return self.result()


def _zeigen_bedienfenster(self):
    """BF2: Lager, Last, Wärme, Kontakt und Werkstoff sind schwebende Bedienfenster (nicht modal). Wie früher beim Dialog füllt der
    nächste Handler das Formular (`handler(formular)`); danach klickt der Test den Knopf „OK“ des Fensters (oder „Abbrechen“)."""
    original = FormularFenster._zeigen_vor_test
    original(self)
    verarbeite(3)
    if self.name == "kontakt" and self.bearbeitet is None:           # „Kontakt anlegen“ hatte keinen Dialog: sofort anlegen
        (self.ok_knopf if self.ok_knopf.isEnabled() else self.abbrechen_knopf).click()
        verarbeite(2)
        return self
    h = _HANDLER.pop(0) if _HANDLER else None
    if h is None:
        UNERWARTET.append(self.windowTitle() or self.formular.windowTitle())
        self.abbrechen_knopf.click()
        verarbeite(2)
        return self
    antwort = h(self.formular)
    verarbeite(2)
    if self.isVisible():
        if antwort != "abbruch" and self.ok_knopf.isEnabled():
            self.ok_knopf.click()
        else:
            self.abbrechen_knopf.click()
    verarbeite(2)
    return self


def installiere():
    """Ersetzt die blockierenden Aufrufe: Dialoge werden gezeigt, bedient und geschlossen; Meldungen werden gesammelt."""
    QDialog.exec = _exec
    QMessageBox.exec = _exec
    if not hasattr(FormularFenster, "_zeigen_vor_test"):
        FormularFenster._zeigen_vor_test = FormularFenster.zeigen
    FormularFenster.zeigen = _zeigen_bedienfenster

    def melde(art):
        def f(*a, **k):
            titel = a[1] if len(a) > 1 else ""
            text = a[2] if len(a) > 2 else ""
            MELDUNGEN.append((art, str(titel), str(text)))
            print(f"MELDUNG [{art}] {titel}: {str(text)[:160]!r}", flush=True)
            return QMessageBox.Ok
        return staticmethod(f)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, melde(n))

    def frage(*a, **k):
        MELDUNGEN.append(("question", str(a[1]) if len(a) > 1 else "", str(a[2]) if len(a) > 2 else ""))
        return _ANTWORT["frage"]
    QMessageBox.question = staticmethod(frage)

    def oeffnen(*a, **k):
        return (_DATEIEN.pop(0) if _DATEIEN else ""), ""
    def eingabe(*a, **k):                                      # Namensfeld (z. B. „Name der Variante“): Vorschlag übernehmen
        MELDUNGEN.append(("eingabe", str(a[1]) if len(a) > 1 else "", str(a[2]) if len(a) > 2 else ""))
        return str(k.get("text", "")) or "Test", True
    QInputDialog.getText = staticmethod(eingabe)
    QFileDialog.getOpenFileName = staticmethod(oeffnen)
    QFileDialog.getSaveFileName = staticmethod(oeffnen)


def meldungen_seit(n):
    return MELDUNGEN[n:]


# ------------------------------------------------------------------------------------------------------ Formularfelder
def zeilen(dlg):
    """Alle (Beschriftung, Feld-Widget) der QFormLayouts eines Dialogs (auch verschachtelt) oder eines QFormLayouts."""
    aus = []
    if isinstance(dlg, QFormLayout):
        layouts = [dlg]
    else:
        layouts = dlg.findChildren(QFormLayout) + ([dlg.layout()] if isinstance(dlg.layout(), QFormLayout) else [])
    for fl in layouts:
        for r in range(fl.rowCount()):
            lab = fl.itemAt(r, QFormLayout.LabelRole)
            fld = fl.itemAt(r, QFormLayout.FieldRole)
            if lab is not None and lab.widget() is not None and fld is not None:
                w = fld.widget()
                if w is None and fld.layout() is not None:               # Zeile mit eigenem Layout (z. B. Suche)
                    w = fld.layout()
                aus.append((lab.widget().text(), w))
    return aus


def feld(dlg, beschriftung):
    """Eingabefeld zu einer Beschriftung (Anfang des Textes), auch wenn das Formular mehrere Layouts hat."""
    for t, w in zeilen(dlg):
        if t.replace("&", "").strip().startswith(beschriftung):
            return w
    raise KeyError(f"{beschriftung!r} nicht im Formular: " + "; ".join(t for t, _ in zeilen(dlg)))


def tippe(edit, text):
    """Wie der Anwender: Feld anklicken, alles markieren, Text tippen, Tab."""
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key_Tab)                 # Tab statt Enter: Enter würde in einem Dialog schon „OK“ auslösen
    verarbeite(2)


def tippe_spin(spin, text):
    le = spin.lineEdit()
    le.setFocus()
    le.selectAll()
    QTest.keyClicks(le, text)
    QTest.keyClick(le, Qt.Key_Return)
    verarbeite(2)


# ------------------------------------------------------------------------------------------------------ Bild und Maus
def bildpunkt(w, pkt):
    """Weltpunkt → Qt-Position im Bildfeld (Pixel des Interaktors, Ursprung oben links)."""
    ren = w.plotter.renderer
    wid0 = w.plotter.interactor
    if w.plotter.ren_win.GetSize()[0] < 1:        # TR3: Offscreen hat das VTK-Fenster sonst die Größe 0 × 0 (Bildpunkte wären 0/0)
        w.plotter.ren_win.SetSize(max(wid0.width(), 1), max(wid0.height(), 1))
        verarbeite(2)
    c = vtk.vtkCoordinate()
    c.SetCoordinateSystemToWorld()
    c.SetValue(float(pkt[0]), float(pkt[1]), float(pkt[2]))
    x, y = c.GetComputedDoubleDisplayValue(ren)
    gr = w.plotter.ren_win.GetSize()
    wid = w.plotter.interactor
    dpr = max(gr[0] / max(wid.width(), 1), 1e-6)
    return QPoint(int(round(x / dpr)), int(round((gr[1] - y) / dpr)))


def klick_punkt(w, pkt, strg=False):
    """Linksklick (ohne Ziehen) auf den Weltpunkt `pkt` im 3D-Bild. Rückgabe: Bildposition."""
    pos = bildpunkt(w, pkt)
    wid = w.plotter.interactor
    mod = Qt.ControlModifier if strg else Qt.NoModifier
    QTest.mouseMove(wid, pos)
    QTest.mouseClick(wid, Qt.LeftButton, mod, pos)
    verarbeite(2)
    time.sleep(0.12)                            # die Auswahl läuft über einen 50-ms-Zeitgeber
    verarbeite(3)
    return pos


def kamera(w, richtung, hoch=(0, 0, 1)):
    w.plotter.view_vector(richtung, viewup=hoch)
    w.plotter.reset_camera()
    w.plotter.render()
    verarbeite(3)


def bild(w, pfad):
    """Fensterbild speichern (ganzes Hauptfenster). Rückgabe: Pfad."""
    verarbeite(4)
    try:
        w.plotter.render()
    except Exception:                                            # noqa: BLE001 – Bild ist Zusatz
        pass
    verarbeite(2)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    w.grab().save(pfad)
    return pfad


def bild_dialog(dlg, pfad):
    verarbeite(2)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    dlg.grab().save(pfad)
