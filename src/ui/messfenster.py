"""Mess-Bedienfenster (BF1 U7/§ 5.2): Messen, Punktwert, Hüllquader und Pfade in einem schwebenden Fenster.

Oben die Knopfreihe der Messarten (Abstand · Winkel · Radius · Hüllquader · Punktwert), darunter die Messliste (Löschen,
Kopieren) und – nur wenn es Pfade gibt oder die Pfadmessung läuft – die Pfadliste. Die Listen liegen nicht mehr in der
Seitenleiste. Schließt man das Fenster, endet das Messen; die Messungen bleiben im Bild, bis man sie löscht.

Die Rechnung selbst steht unverändert in `fenster/auswertung.py` (Mixin des Hauptfensters); dieses Fenster stellt nur ein,
was dort schon geht: `set_measure_mode`, `bbox_btn`, `point_inspector_btn`, `clear_measurements`, `mess_eintrag_loeschen`.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout,
                               QWidget)

from src.ui.bedienfenster import Bedienfenster

# Knopf -> (Beschriftung, Tooltip, zugehörige Messarten (Schlüssel aus measure.ARTEN) oder None)
KNOEPFE = [("abstand", "Abstand", "Abstand zwischen Punkten und Flächen messen", ("punkt_punkt", "punkt_flaeche", "flaeche_flaeche")),
           ("winkel", "Winkel", "Winkel zwischen zwei Flächen oder zwei Kanten", ("winkel_flaechen", "winkel_kanten")),
           ("radius", "Radius", "Radius und Durchmesser von Bohrung, Zylinder, Kugel, Kegel oder Kreiskante", ("radius",)),
           ("huell", "Hüllquader", "Kleinster Quader um das Modell mit Maßen", None),
           ("punkt", "Punktwert", "Ergebniswert an einer Stelle der Ergebnisfläche ablesen (Reiter Auswertung)", None)]

ART_TEXT = {"punkt_punkt": "Punkt – Punkt", "punkt_flaeche": "Punkt – Fläche", "flaeche_flaeche": "Fläche – Fläche",
            "winkel_flaechen": "Fläche – Fläche", "winkel_kanten": "Kante – Kante", "radius": "Radius / Durchmesser"}


def knopf_zu_art(art):
    """Messart (Schlüssel) -> Knopf der Reihe."""
    for k, _, _, arten in KNOEPFE:
        if arten and art in arten:
            return k
    return None


class MessFenster(Bedienfenster):
    def __init__(self, mw):
        super().__init__(mw, "messen", "Messen", ansicht=getattr(mw, "plotter", None), knoepfe=("schliessen",), breite=440)
        self.mw = mw
        self._sync_laeuft = False

        reihe = QHBoxLayout()
        reihe.setSpacing(3)
        self.knoepfe = {}
        for key, text, tip, _ in KNOEPFE:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setStyleSheet("QPushButton:checked { background: palette(highlight); color: palette(highlighted-text); }")
            b.clicked.connect(lambda an, k=key: self._knopf(k, an))
            reihe.addWidget(b)
            self.knoepfe[key] = b
        self.inhalt.addLayout(reihe)

        zeile = QHBoxLayout()
        self.art_label = QLabel("Art:")
        self.art_box = QComboBox()
        self.art_box.activated.connect(self._art_gewaehlt)
        zeile.addWidget(self.art_label)
        zeile.addWidget(self.art_box, 1)
        self._art_zeile = QWidget()
        self._art_zeile.setLayout(zeile)
        zeile.setContentsMargins(0, 0, 0, 0)
        self.inhalt.addWidget(self._art_zeile)

        self.hinweis_label = QLabel("")
        self.hinweis_label.setWordWrap(True)
        self.hinweis_label.setStyleSheet("color: palette(mid);")
        self.inhalt.addWidget(self.hinweis_label)

        # UI3 (Anwenderwunsch): Messliste und Pfadliste stehen wieder in der Seitenleiste (Reiter Auswertung, bei den
        # Ergebnissen); das Fenster bleibt für die Messwerkzeuge (Abstand, Winkel, Radius, Hüllquader). Die Hauptfenster-Seite
        # setzt `liste_box` und `pfade_box` ein.
        self.liste_box = QWidget()
        lb = QVBoxLayout(self.liste_box)
        lb.setContentsMargins(0, 0, 0, 0)
        lb.addWidget(QLabel("Messungen:"))
        self.messliste = QListWidget()
        self.messliste.setSelectionMode(QListWidget.ExtendedSelection)
        self.messliste.setWordWrap(True)
        self.messliste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.messliste.setTextElideMode(Qt.ElideNone)
        self.messliste.setMinimumHeight(90)
        self.messliste.setMaximumHeight(160)
        self.messliste.setToolTip("Alle Messungen im Bild. Zeile(n) wählen und löschen oder kopieren.")
        lb.addWidget(self.messliste)
        liste_knoepfe = QHBoxLayout()
        self.loeschen_knopf = QPushButton("Löschen")
        self.loeschen_knopf.setToolTip("Gewählte Messung(en) aus Liste und Bild löschen (Entf)")
        self.loeschen_knopf.clicked.connect(lambda *_: self.loeschen())
        self.alle_loeschen_knopf = QPushButton("Alle löschen")
        self.alle_loeschen_knopf.setToolTip("Alle Messungen löschen")
        self.alle_loeschen_knopf.clicked.connect(lambda *_: self.mw.clear_measurements())
        self.kopieren_knopf = QPushButton("Kopieren")
        self.kopieren_knopf.setToolTip("Gewählte Zeilen (ohne Auswahl alle) in die Zwischenablage kopieren")
        self.kopieren_knopf.clicked.connect(lambda *_: self.kopieren())
        for b in (self.loeschen_knopf, self.alle_loeschen_knopf, self.kopieren_knopf):
            liste_knoepfe.addWidget(b)
        lb.addLayout(liste_knoepfe)
        self.liste_box.setVisible(False)                                 # nur sichtbar, solange es Messungen gibt

        # Pfade (ER1, N3) – früher in der Seitenleiste
        self.pfade_box = QWidget()
        pl = QVBoxLayout(self.pfade_box)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(QLabel("Pfade:"))
        self.pfade_list = QListWidget()
        self.pfade_list.setMaximumHeight(110)
        self.pfade_list.setToolTip("Gespeicherte Pfade (Linienmessungen). Haken: ein-/ausblenden. Zeile wählen: Pfad rot "
                                   "hervorheben. Doppelklick: Diagramm. Werden mit dem Projekt gespeichert.")
        pl.addWidget(self.pfade_list)
        self.pfad_loeschen_btn = QPushButton("Pfad löschen")
        self.pfad_loeschen_btn.setEnabled(False)
        pl.addWidget(self.pfad_loeschen_btn)
        self.pfade_box.setVisible(False)

        self.erweitert_zeigen(True)
        self.erweitert_knopf.setText("Erweitert")
        self.ex_label = QLabel("Hüllquader-Art:")
        self.huell_box = QComboBox()
        self.huell_box.addItem("Achsparallel im Modellsystem (X, Y, Z)", "achsen")
        self.huell_box.addItem("Am Bauteil ausgerichtet (kleinster Quader)", "bauteil")
        self.huell_box.activated.connect(lambda *_: self.mw.set_bbox_mode(self.huell_box.currentData()))
        self.erweitert.addWidget(self.ex_label)
        self.erweitert.addWidget(self.huell_box)

        self.geschlossen.connect(self._beim_schliessen)
        self.messliste.itemSelectionChanged.connect(self._knoepfe_freigeben)
        self._knoepfe_freigeben()

    # ------------------------------------------------------------------ Bedienung
    def _knopf(self, key, an):
        """Knopf der Reihe gedrückt."""
        mw = self.mw
        if self._sync_laeuft:
            return
        if key in ("abstand", "winkel", "radius"):
            arten = next(a for k, _, _, a in KNOEPFE if k == key)
            if not an:                                                   # nochmal drücken: Messen aus
                mw.measure_btn.setChecked(False)
            else:
                art = mw.measure_mode if mw.measure_mode in arten else arten[0]
                mw.set_measure_mode(art)
        elif key == "huell":
            mw.bbox_btn.setChecked(bool(an))
        elif key == "punkt":
            mw.point_inspector_btn.setChecked(bool(an))
        self.synchronisieren()

    def _art_gewaehlt(self, *_):
        art = self.art_box.currentData()
        if art:
            self.mw.set_measure_mode(art)
        self.synchronisieren()

    def loeschen(self):
        zeilen = sorted({self.messliste.row(i) for i in self.messliste.selectedItems()})
        if zeilen:
            self.mw.mess_eintrag_loeschen(zeilen)

    def kopieren(self):
        items = self.messliste.selectedItems() or [self.messliste.item(i) for i in range(self.messliste.count())]
        text = "\n".join(i.text() for i in items)
        if text:
            QApplication.clipboard().setText(text)
            self.mw.statusBar().showMessage(f"{len(items)} Messung(en) in die Zwischenablage kopiert.")

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Delete and self.messliste.hasFocus():
            self.loeschen()
            ev.accept()
            return
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):                    # nichts anzuwenden: Enter tut nichts
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _knoepfe_freigeben(self):
        n = self.messliste.count()
        self.loeschen_knopf.setEnabled(bool(self.messliste.selectedItems()))
        self.alle_loeschen_knopf.setEnabled(n > 0)
        self.kopieren_knopf.setEnabled(n > 0)

    def _beim_schliessen(self):
        """Fenster zu = Messen und Punktwert aus (die Messungen bleiben im Bild)."""
        mw = self.mw
        self._sync_laeuft = True
        try:
            if mw.measure_btn.isChecked():
                mw.measure_btn.setChecked(False)
            if getattr(mw, "point_inspector_btn", None) is not None and mw.point_inspector_btn.isChecked():
                mw.point_inspector_btn.setChecked(False)
        finally:
            self._sync_laeuft = False
        self.synchronisieren()

    # ------------------------------------------------------------------ Stand des Hauptfensters spiegeln
    def synchronisieren(self):
        """Knöpfe, Artenliste und Hinweiszeile nach dem Stand des Hauptfensters (Messen an/aus, Messart, Hüllquader,
        Punktwert) setzen. Ruft nichts im Hauptfenster auf."""
        mw = self.mw
        self._sync_laeuft = True
        try:
            messen = mw.measure_btn.isChecked()
            punkt = getattr(mw, "point_inspector_btn", None) is not None and mw.point_inspector_btn.isChecked()
            huell = mw.bbox_btn.isChecked()
            aktiv = knopf_zu_art(mw.measure_mode) if messen else None
            for k, b in self.knoepfe.items():
                b.setChecked(k == aktiv or (k == "punkt" and punkt) or (k == "huell" and huell))
            self.art_box.clear()
            if aktiv in ("abstand", "winkel"):
                arten = next(a for k, _, _, a in KNOEPFE if k == aktiv)
                for a in arten:
                    self.art_box.addItem(ART_TEXT[a], a)
                self.art_box.setCurrentIndex(arten.index(mw.measure_mode))
                self.art_label.setText("Abstand zwischen:" if aktiv == "abstand" else "Winkel zwischen:")
            self._art_zeile.setVisible(aktiv in ("abstand", "winkel"))
            self.huell_box.setCurrentIndex(max(0, self.huell_box.findData(getattr(mw, "bbox_mode", "achsen"))))
            self.erweitert_zeigen(True)
            if aktiv is not None:
                mw._measure_hinweis(status=False)
            elif not punkt:
                self.hinweis_label.setText("Messart oben wählen, dann im 3D-Bild klicken (Drehen und Zoomen geht weiter).")
                self.set_auswahl("")
            else:
                self.hinweis_label.setText("Auf die Ergebnisfläche klicken: der Wert an dieser Stelle erscheint im Bild "
                                           "und in der Liste. Ergebnisse stehen im Reiter Auswertung.")
                self.set_auswahl("")
        finally:
            self._sync_laeuft = False

    def hinweis(self, text, neu_knopf=True):
        """Auswahlzeile während des Messens: z. B. „Fläche 1 von 2 wählen“; Knopf „neu“ verwirft eine angefangene Auswahl."""
        self.hinweis_label.setText("")
        self.set_auswahl(text, "neu" if neu_knopf else None, self._auswahl_neu)

    def _auswahl_neu(self):
        self.mw._measure_sel = []
        self.mw._measure_vorlaeufig_loeschen()
        self.mw._measure_hinweis()

    def pfade_sichtbarkeit(self):
        """Pfadliste nur zeigen, wenn es Pfade gibt oder die Pfadmessung läuft."""
        mw = self.mw
        an = bool(getattr(mw, "pfade", [])) or (getattr(mw, "path_btn", None) is not None and mw.path_btn.isChecked())
        self.pfade_box.setVisible(an)
        if self.isVisible():
            self.adjustSize()

    def liste_geaendert(self):
        self._knoepfe_freigeben()
        self.liste_box.setVisible(self.messliste.count() > 0)
        if self.isVisible():
            self.adjustSize()

    def zeigen(self):
        self.synchronisieren()
        self.pfade_sichtbarkeit()
        return super().zeigen()
