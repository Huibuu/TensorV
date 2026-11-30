"""
Erweiterte Netzeinstellungen des Exact-Modus (UA2, U22; Doku 51 § 6.2): größte/kleinste Elementgröße, Elemente über
die Wanddicke und je Rundung, Übergang, Kontaktflächen, Verfeinerung an gewählten Flächen, Vorschau der Elementzahl.

Die Werte stehen als dict in `praezise_einst["netz_erweitert"]` (nur, was der Anwender von „automatisch“ abweicht) und
überschreiben die Grundfeinheit (netzsteuerung.feinheit_werte). Leeres dict = alles automatisch. Nur Oberfläche; die
Schätzung (Größenfeld ohne Gmsh) läuft in einem Hintergrundfaden.
"""
import threading

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

UEBERGAENGE = {"sanft": 1.3, "normal": 1.5, "rasch": 1.8}       # Wachstum der Elementgröße je Elementlänge
UEBERGANG_FLAECHE = {"sanft": 1.2, "normal": 1.5}
KONTAKT = ("automatisch", "von Hand", "aus")
FHG_JE_TET10 = 5.4            # gemessen UA2: Schnapphaken 5,46, Lochplatte 5,33 Freiheitsgrade je Tet10


def _auto_spin(maximum, nachkomma, suffix, schritt):
    """Zahlfeld mit 0 = „automatisch“."""
    s = QDoubleSpinBox() if nachkomma else QSpinBox()
    if nachkomma:
        s.setDecimals(nachkomma)
    s.setRange(0, maximum)
    s.setSingleStep(schritt)
    s.setSpecialValueText("automatisch")
    s.setSuffix(suffix)
    return s


def zusammenfassung(w):
    """Einzeiler für den Hauptdialog: „automatisch“ oder „Elementgröße 2 mm, 1 Flächenverfeinerung …“."""
    w = w or {}
    teile = []
    if w.get("h_max"):
        teile.append(f"größte Elementgröße {w['h_max']:g} mm")
    if w.get("h_min"):
        teile.append(f"kleinste {w['h_min']:g} mm")
    if w.get("elemente_dicke"):
        teile.append(f"{w['elemente_dicke']:g} Elemente über die Wand")
    if w.get("kruemmung"):
        teile.append(f"{w['kruemmung']:g} Elemente je Rundung")
    if w.get("wachstum"):
        teile.append("Übergang " + next((k for k, v in UEBERGAENGE.items() if v == w["wachstum"]), f"{w['wachstum']:g}"))
    if w.get("kontakt_teiler") == 0:
        teile.append("Kontaktflächen nicht verfeinert")
    elif w.get("kontakt_h"):
        teile.append(f"Kontaktflächen {w['kontakt_h']:g} mm")
    if w.get("flaechen"):
        teile.append(f"{len(w['flaechen'])} Flächenverfeinerung(en)")
    return ", ".join(teile).replace(".", ",") if teile else "alles automatisch (nach der Grundfeinheit)"


class NetzEinstellungen(QDialog):
    """Dialog „Erweiterte Einstellungen“. werte: dict wie `werte()`. auswahl: [(hash, Text)] der im 3D-Bild gewählten
    Flächen. schaetzen(werte) läuft im Hauptfaden und gibt eine Funktion zurück, die im Hintergrundfaden (Text, Warnung)
    liefert (None: kein Knopf); siehe `schaetzer`."""

    def __init__(self, parent, werte, auswahl=(), schaetzen=None):
        super().__init__(parent)
        self.setWindowTitle("Exact – Netz: erweiterte Einstellungen")
        self.setMinimumWidth(560)
        self._auswahl = list(auswahl)
        self._schaetzen = schaetzen
        self._faden = None
        w = dict(werte or {})
        lay = QVBoxLayout(self)
        hinweis = QLabel("Netz erweitert: Hier legen Sie fest, wo und wie fein das Netz wird – für das ganze Bauteil, an "
                         "Kontaktflächen und an Flächen, die Sie im Bild gewählt haben. Leer bzw. „automatisch“ heißt: wie die "
                         "Grundfeinheit (Grob/Mittel/Fein). Eingaben hier gelten zusätzlich und haben Vorrang.")
        hinweis.setWordWrap(True)
        hinweis.setStyleSheet("color: gray;")
        lay.addWidget(hinweis)

        g1 = QGroupBox("Ganzes Bauteil")
        f1 = QFormLayout(g1)
        self.h_max = _auto_spin(10_000, 3, " mm", 0.5)
        self.h_max.setToolTip("Größte Elementkante. Automatisch: Bauteildiagonale / 10 (Grob), / 20 (Mittel), / 40 (Fein).")
        self.h_min = _auto_spin(1_000, 3, " mm", 0.05)
        self.h_min.setToolTip("Kleinste Elementkante – darunter wird nirgends verfeinert (Kerben, Kontakt, Ihre Flächen).")
        self.dicke = _auto_spin(10, 1, " Elemente", 0.5)
        self.dicke.setToolTip("Elemente über die Dicke dünner Wände. Automatisch: 1 (Grob), 2 (Mittel), 3 (Fein).")
        self.kreis = _auto_spin(96, 0, " je Vollkreis", 6)
        self.kreis.setToolTip("Elemente entlang einer Rundung (Bohrung, Radius) – bildet die Form ab.\n"
                              "Automatisch: 6 (Grob), 12 (Mittel), 18 (Fein); belastete Kerben feiner.")
        self.uebergang = QComboBox()
        self.uebergang.addItem("automatisch (normal)", None)
        for k, v in UEBERGAENGE.items():
            self.uebergang.addItem(f"{k} (Elemente wachsen je Lage um {round(100 * (v - 1))} %)", v)
        self.uebergang.setToolTip("Wie schnell das Netz von fein nach grob übergeht. Sanft: genauer, mehr Elemente.")
        ordnung = QLabel("quadratische Tetraeder (10 Knoten, gekrümmte Kanten) – fest")
        ordnung.setToolTip("Lineare Tetraeder sind für Spannungen zu steif und ungenau; sie werden nicht angeboten.")
        f1.addRow("Größte Elementgröße:", self.h_max)
        f1.addRow("Kleinste Elementgröße:", self.h_min)
        f1.addRow("Über die Wanddicke:", self.dicke)
        f1.addRow("An Rundungen:", self.kreis)
        f1.addRow("Übergang fein → grob:", self.uebergang)
        f1.addRow("Elementtyp:", ordnung)
        lay.addWidget(g1)

        g2 = QGroupBox("Kontaktflächen")
        h2 = QHBoxLayout(g2)
        self.kontakt = QComboBox()
        for k in KONTAKT:
            self.kontakt.addItem(k)
        self.kontakt.setToolTip("Automatisch: die kleinere Seite jedes Kontaktpaars (Nebenseite) wird fein vernetzt,\n"
                                "die Gegenseite halb so fein – genauer Kontaktdruck, ohne unnötig viele Kontaktelemente.")
        self.kontakt_h = _auto_spin(1_000, 3, " mm", 0.05)
        self.kontakt_h.setSpecialValueText("–")
        h2.addWidget(self.kontakt)
        h2.addWidget(QLabel("Elementgröße:"))
        h2.addWidget(self.kontakt_h)
        h2.addStretch(1)
        lay.addWidget(g2)

        g3 = QGroupBox("Verfeinerung an gewählten Flächen")
        v3 = QVBoxLayout(g3)
        self.tabelle = QTableWidget(0, 3)
        self.tabelle.setHorizontalHeaderLabels(["Flächen", "Elementgröße (mm)", "Übergang"])
        self.tabelle.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tabelle.setMinimumHeight(110)
        v3.addWidget(self.tabelle)
        h3 = QHBoxLayout()
        self.dazu_btn = QPushButton(f"Gewählte Flächen hinzufügen ({len(self._auswahl)})")
        self.dazu_btn.setEnabled(bool(self._auswahl))
        self.dazu_btn.setToolTip("Flächen vorher im 3D-Bild anklicken (Strg für mehrere), dann diesen Dialog öffnen.")
        self.weg_btn = QPushButton("Entfernen")
        h3.addWidget(self.dazu_btn)
        h3.addWidget(self.weg_btn)
        h3.addStretch(1)
        v3.addLayout(h3)
        if not self._auswahl:
            leer = QLabel("Keine Fläche gewählt: Flächen im 3D-Bild anklicken und den Dialog erneut öffnen.")
            leer.setStyleSheet("color: gray;")
            leer.setWordWrap(True)
            v3.addWidget(leer)
        lay.addWidget(g3)

        h4 = QHBoxLayout()
        self.schaetz_btn = QPushButton("Elementzahl schätzen")
        self.schaetz_btn.setVisible(schaetzen is not None)
        self.schaetz_label = QLabel("")
        self.schaetz_label.setWordWrap(True)
        h4.addWidget(self.schaetz_btn)
        h4.addWidget(self.schaetz_label, 1)
        lay.addLayout(h4)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        bb.button(QDialogButtonBox.Ok).setText("Übernehmen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.button(QDialogButtonBox.RestoreDefaults).setText("Alles automatisch")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.RestoreDefaults).clicked.connect(lambda: self.setzen({}))
        self.bb = bb
        lay.addWidget(bb)

        self.dazu_btn.clicked.connect(self._flaechen_dazu)
        self.weg_btn.clicked.connect(self._flaechen_weg)
        self.kontakt.currentIndexChanged.connect(self._kontakt_wechsel)
        self.schaetz_btn.clicked.connect(self._schaetzung_starten)
        self._uhr = QTimer(self)
        self._uhr.setInterval(150)
        self._uhr.timeout.connect(self._schaetzung_pruefen)
        self.setzen(w)

    # ------------------------------------------------------------------------------------------------ Werte
    def setzen(self, w):
        self.h_max.setValue(float(w.get("h_max") or 0))
        self.h_min.setValue(float(w.get("h_min") or 0))
        self.dicke.setValue(float(w.get("elemente_dicke") or 0))
        self.kreis.setValue(int(w.get("kruemmung") or 0))
        self.uebergang.setCurrentIndex(max(0, self.uebergang.findData(w.get("wachstum"))))
        art = "aus" if w.get("kontakt_teiler") == 0 else ("von Hand" if w.get("kontakt_h") else "automatisch")
        self.kontakt.setCurrentText(art)
        self.kontakt_h.setValue(float(w.get("kontakt_h") or 0))
        self.tabelle.setRowCount(0)
        for vg in w.get("flaechen") or []:
            self._zeile(vg.get("hashes") or [], float(vg.get("h") or 0), vg.get("wachstum"))
        self._kontakt_wechsel()

    def werte(self):
        """Nur die von „automatisch“ abweichenden Einstellungen (Schlüssel von netzsteuerung.Steuerung)."""
        w = {}
        if self.h_max.value() > 0:
            w["h_max"] = float(self.h_max.value())
        if self.h_min.value() > 0:
            w["h_min"] = float(self.h_min.value())
        if self.dicke.value() > 0:
            w["elemente_dicke"] = float(self.dicke.value())
            w["elemente_dicke_membran"] = float(self.dicke.value()) / 2.0
        if self.kreis.value() > 0:
            w["kruemmung"] = float(self.kreis.value())
            w["elemente_kreis"] = 2.0 * float(self.kreis.value())
        if self.uebergang.currentData() is not None:
            w["wachstum"] = float(self.uebergang.currentData())
        if self.kontakt.currentText() == "aus":
            w["kontakt_teiler"] = 0
        elif self.kontakt.currentText() == "von Hand" and self.kontakt_h.value() > 0:
            w["kontakt_h"] = float(self.kontakt_h.value())
        flaechen = []
        for r in range(self.tabelle.rowCount()):
            hashes = self.tabelle.item(r, 0).data(256)
            h = self.tabelle.cellWidget(r, 1).value()
            if hashes and h > 0:
                flaechen.append({"hashes": list(hashes), "h": float(h),
                                 "wachstum": float(self.tabelle.cellWidget(r, 2).currentData())})
        if flaechen:
            w["flaechen"] = flaechen
        return w

    # ------------------------------------------------------------------------------------------------ Flächen
    def _zeile(self, hashes, h, wachstum):
        r = self.tabelle.rowCount()
        self.tabelle.insertRow(r)
        it = QTableWidgetItem(f"{len(hashes)} Fläche(n)")
        it.setData(256, list(hashes))                          # Qt.UserRole
        it.setToolTip("\n".join(hashes[:12]))
        self.tabelle.setItem(r, 0, it)
        sp = QDoubleSpinBox()
        sp.setDecimals(3)
        sp.setRange(0.001, 10_000)
        sp.setSingleStep(0.1)
        sp.setValue(h if h > 0 else 1.0)
        sp.setSuffix(" mm")
        self.tabelle.setCellWidget(r, 1, sp)
        cb = QComboBox()
        for k, v in UEBERGANG_FLAECHE.items():
            cb.addItem(k, v)
        cb.setCurrentIndex(max(0, cb.findData(wachstum)))
        cb.setToolTip("sanft: die feine Zone reicht weiter in das Bauteil (genauer, mehr Elemente)")
        self.tabelle.setCellWidget(r, 2, cb)

    def _flaechen_dazu(self):
        self._zeile([h for h, _ in self._auswahl], 0.0, UEBERGANG_FLAECHE["sanft"])

    def auswahl_aktualisieren(self, auswahl):
        """U115 (UA8): Flächen im 3D-Bild während der Dialog offen ist – Zähler und Knopf „Gewählte Flächen“ nachführen."""
        self._auswahl = list(auswahl)
        self.dazu_btn.setText(f"Gewählte Flächen hinzufügen ({len(self._auswahl)})")
        self.dazu_btn.setEnabled(bool(self._auswahl))

    def _flaechen_weg(self):
        r = self.tabelle.currentRow()
        if r >= 0:
            self.tabelle.removeRow(r)

    def _kontakt_wechsel(self, *_):
        self.kontakt_h.setEnabled(self.kontakt.currentText() == "von Hand")

    # ------------------------------------------------------------------------------------------------ Schätzung
    def _schaetzung_starten(self):
        if self._faden is not None or self._schaetzen is None:
            return
        self._ergebnis = None
        self.schaetz_label.setText("Netzgröße wird bestimmt …")
        self.schaetz_label.setStyleSheet("")
        try:
            rechnen = self._schaetzen(self.werte())          # Vorarbeit im Hauptfaden (Modell lesen)
        except Exception as e:                               # noqa: BLE001 – Meldung im Dialog
            self.schaetz_label.setText(f"Schätzung nicht möglich: {e}")
            return
        self.schaetz_btn.setEnabled(False)

        def arbeit():
            try:
                self._ergebnis = rechnen()
            except Exception as e:                           # noqa: BLE001 – Meldung im Dialog
                self._ergebnis = (f"Schätzung nicht möglich: {e}", True)
        self._faden = threading.Thread(target=arbeit, daemon=True)
        self._faden.start()
        self._uhr.start()

    def _schaetzung_pruefen(self):
        if self._faden is None or self._faden.is_alive():
            return
        self._uhr.stop()
        self._faden = None
        self.schaetz_btn.setEnabled(True)
        text, warn = self._ergebnis or ("", False)
        self.schaetz_label.setText(text)
        self.schaetz_label.setStyleSheet("color: #c62828;" if warn else "")


def schaetzer(fenster, einst_holen):
    """Schätzfunktion für NetzEinstellungen am Hauptfenster (PraeziseMixin): Modell und Rapid-Ergebnis werden im
    Hauptfaden gelesen, das Größenfeld (wie beim Vernetzen, ohne Gmsh) im Hintergrundfaden bestimmt.
    einst_holen() → aktuelle Exact-Einstellungen (Grundfeinheit, Stufe, Obergrenze, aus_voxel)."""
    from src.praezise import netzsteuerung as NS

    def vorbereiten(erweitert):
        einst = einst_holen()
        auftrag, shapes = fenster._praezise_auftrag()
        voxel = fenster._voxel_daten()[0] if einst.get("aus_voxel") else None
        fmax = int(einst.get("fhg_max", 500_000))
        werte = NS.feinheit_werte(einst.get("feinheit", NS.FEINHEIT_STANDARD), einst.get("stufe", NS.STUFE_STANDARD),
                                  fenster._praezise_diagonale(), fhg_max=fmax, **erweitert)
        auftrag.netz.h_max, auftrag.netz.fhg_max = werte["h_max"], fmax

        def rechnen():
            feld = NS.groessenfeld(auftrag, shapes, voxel=voxel, steuerung=NS.steuerung_aus(werte))
            return schaetzung_text(feld, fmax)
        return rechnen
    return vorbereiten


def schaetzung_text(feld, fhg_max):
    """(Text, Warnung) aus einem Größenfeld (netzsteuerung.Groessenfeld) für den Dialog."""
    fhg = float(feld.info.get("fhg_schaetzung") or 0)
    roh = float(feld.info.get("fhg_schaetzung_roh") or fhg)
    t = (f"ca. {int(round(fhg / FHG_JE_TET10, -2)):,} Elemente, {int(round(fhg, -3)):,} Freiheitsgrade "
         f"(Netz ±25 %)").replace(",", " ")
    if roh > 1.02 * fhg:
        return (t + f" – die Obergrenze von {int(fhg_max):,} Freiheitsgraden ist erreicht: ohne sie wären es "
                f"{int(round(roh, -3)):,}; das Netz wird gleichmäßig vergröbert, feinere Einstellungen wirken erst mit "
                "höherer Obergrenze.").replace(",", " "), True
    return t, False
