"""Fenster „Baugruppe“ der Topologieoptimierung (TO3, ab v5.3.4, Doku 39 „Baugruppen“).

Je Bauteil eine Rolle (optimieren / fest / Sperrbereich), Wandmodus (gemeinsamer oder getrennte Körper) und eine Liste
„Wandstärke je Fläche“. Das Fenster ändert nichts am Modell, es liefert nur das Wörterbuch
projekt["topologie_baugruppe"] = {rollen, wand_modus, wand_flaechen} (Format aus TO2). Die Prüfliste ist eine reine
Funktion (`pruefliste`), damit Tests sie ohne Fenster aufrufen können."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QComboBox,
                               QDoubleSpinBox, QRadioButton, QPushButton, QDialogButtonBox, QGroupBox, QButtonGroup,
                               QHeaderView)
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen
from PySide6.QtCore import Qt

from src import units as UN

ROLLEN = ("optimieren", "fest", "sperr")
ROLLEN_TEXT = {"optimieren": "optimieren (Bauraum)", "fest": "fest (bleibt, trägt mit)", "sperr": "Sperrbereich (bleibt leer)"}
ROLLEN_FARBE = {"optimieren": "#2e86de", "fest": "#8a8f98", "sperr": "#c0392b"}
WAND_FARBE = "#e67e00"
# VR1: „Wandstärke je Fläche“ wird gespeichert, wirkt in der Rechnung aber noch nicht (Doku 39) – solange False, ist die
# Eingabe im Fenster ausgeblendet (statt eine Eingabe ohne Wirkung anzubieten). Erst True setzen, wenn die Rechnung sie nutzt.
WAND_JE_FLAECHE_WIRKSAM = False


def pruefliste(rollen, wand_modus, wand_flaechen, contacts, pitch):
    """Meldungen vor dem Start: Liste von (Stufe, Text), Stufe „fehler“ (Start gesperrt) oder „hinweis“."""
    m = []
    n = len(rollen)
    if "optimieren" not in rollen:
        m.append(("fehler", "Kein Bauteil gewählt: mindestens ein Bauteil muss die Rolle „optimieren“ haben – das ist der "
                  "Bauraum, in dem Material entsteht."))
    nicht_verbunden = [c for c in contacts or [] if c.get("type", "bonded") != "bonded"]
    if nicht_verbunden:
        m.append(("fehler", f"{len(nicht_verbunden)} Kontakt(e) sind nicht „Verbund“. In der Topologie sind die Bauteile fest "
                  "verbunden – bitte die Kontaktart auf „Verbund“ stellen."))
    if n > 1 and not (contacts or []) and "optimieren" in rollen:
        m.append(("hinweis", "Es gibt keinen Kontakt zwischen den Bauteilen. Ohne Verbund trägt der Bauraum die Last nicht "
                  "ins feste Teil – Kontakte im Modellbaum anlegen (oder berührende Bauteile erkennen lassen)."))
    if "fest" in rollen and "sperr" in rollen:
        m.append(("hinweis", "Sperrbereiche bleiben leer, auch wenn sie mit festen Teilen überlappen."))
    h = float(pitch or 0.0)
    for k, w in enumerate(wand_flaechen or [], start=1):
        lo, hi = float(w.get("min") or 0.0), float(w.get("max") or 0.0)
        if lo <= 0 and hi <= 0:
            m.append(("fehler", f"Wand je Fläche, Zeile {k}: weder kleinste noch größte Wandstärke eingetragen."))
            continue
        if lo > 0 and hi > 0 and lo > hi:
            m.append(("fehler", f"Wand je Fläche, Zeile {k}: die kleinste Wandstärke ist größer als die größte."))
        if h > 0 and ((0 < lo < 2 * h) or (0 < hi < 2 * h)):
            m.append(("fehler", f"Wand je Fläche, Zeile {k}: kleiner als zwei Voxel ({2 * h:.3g} mm bei Voxel {h:.3g} mm) – das "
                      "Netz kann das nicht auflösen. Wert größer wählen oder das Netz feiner stellen."))
        t = w.get("teil")
        if isinstance(t, int) and 0 <= t < n and rollen[t] != "optimieren":
            m.append(("hinweis", f"Wand je Fläche, Zeile {k}: das Bauteil hat nicht die Rolle „optimieren“ – die Wandstärke "
                      "wirkt nur im Bauraum."))
    if wand_flaechen:
        m.append(("hinweis", "Wandstärke je Fläche wird gespeichert, wirkt in der Rechnung dieser Version aber noch nicht "
                  "(es gilt die kleinste/größte Wandstärke des Optimierungsfensters)."))
    return m


def _bild(gemeinsam):
    """Kleines Erklärbild: gemeinsamer Körper (eine zusammenhängende Wand) / getrennte Körper (je Bauteil eine Wand)."""
    pm = QPixmap(120, 56)
    pm.fill(QColor("white"))
    p = QPainter(pm)
    p.setPen(QPen(QColor("#555"), 1))
    p.setBrush(QColor(ROLLEN_FARBE["fest"]))
    p.drawRect(6, 30, 108, 20)
    p.setBrush(QColor(ROLLEN_FARBE["optimieren"]))
    if gemeinsam:
        p.drawRect(30, 6, 60, 24)
        p.setPen(QPen(QColor(WAND_FARBE), 2))
        p.drawLine(30, 8, 30, 48)
        p.drawLine(90, 8, 90, 48)
    else:
        p.drawRect(30, 6, 60, 24)
        p.setPen(QPen(QColor(WAND_FARBE), 2))
        p.drawLine(30, 8, 30, 28)
        p.drawLine(90, 8, 90, 28)
        p.drawLine(6, 32, 6, 48)
        p.drawLine(114, 32, 114, 48)
    p.end()
    return pm


class BaugruppeFenster(QDialog):
    """Nicht-modales Fenster, damit Flächen im 3D-Bild gewählt werden können, solange es offen ist."""

    def __init__(self, parent, namen, werkstoffe, daten=None, contacts=None, pitch=0.0, auswahl=None, bild_neu=None):
        super().__init__(parent)
        self.setWindowTitle("Topologie – Baugruppe festlegen")
        self.setMaximumWidth(720)
        self._namen, self._contacts, self._pitch = list(namen), list(contacts or []), float(pitch or 0.0)
        self._auswahl, self._bild_neu = list(auswahl or []), bild_neu
        d = daten or {}
        lay = QVBoxLayout(self)
        intro = QLabel("Legen Sie für jedes Bauteil fest, was die Optimierung damit tut. Wählen Sie mindestens einen "
                       "Bauraum („optimieren“): nur dort entsteht oder verschwindet Material.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # --- Bauteile
        g = QGroupBox("Bauteile")
        gl = QVBoxLayout(g)
        self.tab = QTableWidget(len(self._namen), 3)
        self.tab.setHorizontalHeaderLabels(["Bauteil", "Rolle", "Werkstoff"])
        self.tab.verticalHeader().setVisible(False)
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tab.setMaximumHeight(34 + 30 * min(len(self._namen), 8))
        rollen = list(d.get("rollen") or [])
        self.rollen_box = []
        for i, nm in enumerate(self._namen):
            it = QTableWidgetItem(nm)
            it.setFlags(Qt.ItemIsEnabled)
            self.tab.setItem(i, 0, it)
            cb = QComboBox()
            for r in ROLLEN:
                cb.addItem(ROLLEN_TEXT[r], r)
            r0 = rollen[i] if i < len(rollen) and rollen[i] in ROLLEN else "optimieren"
            cb.setCurrentIndex(ROLLEN.index(r0))
            cb.setToolTip("optimieren: Bauraum, die Form entsteht hier.\nfest: bleibt unverändert, trägt aber mit.\n"
                          "Sperrbereich: bleibt leer (z. B. Platz für Schrauben oder Kabel).")
            cb.currentIndexChanged.connect(self._geaendert)
            self.tab.setCellWidget(i, 1, cb)
            self.rollen_box.append(cb)
            wk = QTableWidgetItem(werkstoffe[i] if i < len(werkstoffe) else "")
            wk.setFlags(Qt.ItemIsEnabled)
            wk.setToolTip("Werkstoff ändern: Bauteil im Modellbaum anklicken.")
            self.tab.setItem(i, 2, wk)
        gl.addWidget(self.tab)
        gl.addWidget(self._erkl("Farben im 3D-Bild: blau = optimieren, grau = fest, rot = Sperrbereich. Der Werkstoff "
                                "wird im Modellbaum je Bauteil geändert."))
        lay.addWidget(g)

        # --- Wandmodus
        g = QGroupBox("Wände")
        gl = QHBoxLayout(g)
        self.rb_gem = QRadioButton("gemeinsamer Körper")
        self.rb_get = QRadioButton("getrennte Körper")
        self.rb_gem.setToolTip("Bauraum und festes Teil zählen für die Wandstärke als ein Körper: die Wand darf an der "
                               "Berührstelle ins feste Teil übergehen.")
        self.rb_get.setToolTip("Jedes Bauteil für sich: auch am Verbund muss der Bauraum die Wandstärke selbst einhalten.")
        grp = QButtonGroup(self)
        grp.addButton(self.rb_gem)
        grp.addButton(self.rb_get)
        (self.rb_get if d.get("wand_modus") == "getrennt" else self.rb_gem).setChecked(True)
        for rb, gem in ((self.rb_gem, True), (self.rb_get, False)):
            col = QVBoxLayout()
            lb = QLabel()
            lb.setPixmap(_bild(gem))
            col.addWidget(lb)
            col.addWidget(rb)
            gl.addLayout(col)
            rb.toggled.connect(self._geaendert)
        gl.addWidget(self._erkl("Gemeinsam: die Mindestwand gilt über die Bauteilgrenze hinweg. Getrennt: jeder Bauraum "
                                "hält sie für sich ein."), 1)
        lay.addWidget(g)

        # --- Wand je Fläche
        g = QGroupBox("Wandstärke je Fläche (optional)")
        gl = QVBoxLayout(g)
        self.wand = QTableWidget(0, 3)
        self.wand.setHorizontalHeaderLabels(["Fläche(n)", f"kleinste ({UN.einheit('L')})", f"größte ({UN.einheit('L')})"])
        self.wand.verticalHeader().setVisible(False)
        self.wand.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.wand.setMaximumHeight(130)
        self.wand.itemSelectionChanged.connect(self._bild_aktualisieren)
        gl.addWidget(self.wand)
        hl = QHBoxLayout()
        self.dazu_btn = QPushButton("Gewählte Flächen hinzufügen (0)")
        self.dazu_btn.setToolTip("Zuerst im 3D-Bild eine oder mehrere Flächen anklicken (Strg + Klick für mehrere).")
        self.dazu_btn.clicked.connect(self._flaechen_dazu)
        self.weg_btn = QPushButton("Zeile entfernen")
        self.weg_btn.clicked.connect(self._flaechen_weg)
        hl.addWidget(self.dazu_btn)
        hl.addWidget(self.weg_btn)
        gl.addLayout(hl)
        gl.addWidget(self._erkl("Flächen im 3D-Bild anklicken, dann „hinzufügen“. Die Flächen der Liste erscheinen orange. "
                                "0 = keine Vorgabe für diese Seite."))
        lay.addWidget(g)
        self.wand_gruppe = g
        if not WAND_JE_FLAECHE_WIRKSAM:
            # VR1 (Eingabe ohne Wirkung): die Rechnung nutzt die Wandstärke je Fläche noch nicht – die Eingabe ist ausgeblendet,
            # statt Zahlen zu sammeln, die nichts bewirken. Stattdessen eine klare Zeile „noch nicht verfügbar“.
            g.setVisible(False)
            self.wand_spaeter = self._erkl("Wandstärke je Fläche (einzelne Flächen dünner oder dicker): noch nicht verfügbar, "
                                           "kommt in einer späteren Version. Es gilt die kleinste und größte Wandstärke aus dem "
                                           "Optimierungsfenster.")
            lay.insertWidget(lay.indexOf(g), self.wand_spaeter)
        for w in d.get("wand_flaechen") or []:
            self._zeile(w.get("teil"), list(w.get("flaechen") or []), float(w.get("min") or 0), float(w.get("max") or 0))

        # --- Prüfliste und Knöpfe
        self.liste = QLabel("")
        self.liste.setWordWrap(True)
        lay.addWidget(self.liste)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Weiter zur Optimierung")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.ok_btn = bb.button(QDialogButtonBox.Ok)
        lay.addWidget(bb)
        self.auswahl_aktualisieren(self._auswahl)
        self._geaendert()

    @staticmethod
    def _erkl(txt):
        lb = QLabel(txt)
        lb.setWordWrap(True)
        lb.setStyleSheet("color: gray; font-size: 9pt;")
        return lb

    # ------------------------------------------------------------------ Wandliste
    def _spin(self, wert):
        sp = QDoubleSpinBox()
        sp.setRange(0.0, UN.anzeige(1e5, "L"))
        sp.setDecimals(3)
        sp.setSpecialValueText("keine")
        sp.setValue(UN.anzeige(wert, "L") if wert > 0 else 0.0)
        sp.valueChanged.connect(self._geaendert)
        return sp

    def _zeile(self, teil, flaechen, lo, hi):
        r = self.wand.rowCount()
        self.wand.insertRow(r)
        nm = self._namen[teil] if isinstance(teil, int) and 0 <= teil < len(self._namen) else "?"
        it = QTableWidgetItem(f"{nm}: {len(flaechen)} Fläche(n)")
        it.setData(Qt.UserRole, {"teil": teil, "flaechen": list(flaechen)})
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        it.setToolTip("\n".join(flaechen[:12]))
        self.wand.setItem(r, 0, it)
        self.wand.setCellWidget(r, 1, self._spin(lo))
        self.wand.setCellWidget(r, 2, self._spin(hi))

    def auswahl_aktualisieren(self, auswahl):
        """auswahl = [(Bauteilnummer, Flächen-Hash)] – aus der Flächenwahl im 3D-Bild."""
        self._auswahl = list(auswahl)
        self.dazu_btn.setText(f"Gewählte Flächen hinzufügen ({len(self._auswahl)})")
        self.dazu_btn.setEnabled(bool(self._auswahl))

    def _flaechen_dazu(self):
        je_teil = {}
        for t, h in self._auswahl:
            je_teil.setdefault(t, []).append(h)
        for t, hs in je_teil.items():                       # eine Zeile je Bauteil
            self._zeile(t, hs, 0.0, 0.0)
        self._geaendert()

    def _flaechen_weg(self):
        r = self.wand.currentRow()
        if r >= 0:
            self.wand.removeRow(r)
            self._geaendert()

    # ------------------------------------------------------------------ Werte
    def werte(self):
        wf = []
        for r in range(self.wand.rowCount()):
            d = self.wand.item(r, 0).data(Qt.UserRole)
            wf.append({"teil": d["teil"], "flaechen": list(d["flaechen"]),
                       "min": UN.intern(self.wand.cellWidget(r, 1).value(), "L"),
                       "max": UN.intern(self.wand.cellWidget(r, 2).value(), "L")})
        return {"rollen": [cb.currentData() for cb in self.rollen_box],
                "wand_modus": "getrennt" if self.rb_get.isChecked() else "gemeinsam", "wand_flaechen": wf}

    def meldungen(self):
        w = self.werte()
        if not WAND_JE_FLAECHE_WIRKSAM:
            # VR1: Die Eingabe ist ausgeblendet, gespeicherte Zeilen aus älteren Projekten werden nicht geprüft (sie könnten
            # sonst den Start sperren, ohne dass man sie ändern kann) und nur gemeldet.
            m = pruefliste(w["rollen"], w["wand_modus"], [], self._contacts, self._pitch)
            if w["wand_flaechen"]:
                m.append(("hinweis", f"Im Projekt sind {len(w['wand_flaechen'])} Zeile(n) „Wandstärke je Fläche“ gespeichert. "
                          "Sie werden in dieser Version nicht angewendet (es gilt die kleinste/größte Wandstärke des "
                          "Optimierungsfensters)."))
            return m
        return pruefliste(w["rollen"], w["wand_modus"], w["wand_flaechen"], self._contacts, self._pitch)

    def _geaendert(self, *_):
        m = self.meldungen()
        zeilen = [("⛔ " if s == "fehler" else "ⓘ ") + t for s, t in m]
        self.liste.setText("\n".join(zeilen))
        self.liste.setStyleSheet("color: #b00020;" if any(s == "fehler" for s, _ in m) else "color: #b36b00;")
        self.ok_btn.setEnabled(not any(s == "fehler" for s, _ in m))
        self._bild_aktualisieren()

    def _bild_aktualisieren(self):
        if self._bild_neu is not None:
            w = self.werte()
            sel = self.wand.currentRow()
            self._bild_neu(w["rollen"], w["wand_flaechen"], sel)
