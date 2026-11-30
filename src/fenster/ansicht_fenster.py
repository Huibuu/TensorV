"""Bedienfenster für Schnitt, Explosion und Gitter ausrichten (UI3, Rest aus BF2).

Dieselben schwebenden, nicht modalen Fenster wie bei Lager/Last (FormularFenster, Rahmen aus BF1): Eingaben mit Zahlen,
Wirkung sofort im 3D-Bild (Schnitt, Explosion), „Abbrechen“ stellt den alten Zustand wieder her. Die Knöpfe und
Tastenkürzel der Bedienleiste bleiben; das Fenster ist ein Zusatz (kein Bedienweg geht verloren)."""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QRadioButton,
                               QSlider, QWidget)

ACHSEN = (("X", (1.0, 0.0, 0.0)), ("Y", (0.0, 1.0, 0.0)), ("Z", (0.0, 0.0, 1.0)))


def _achse_von(normal):
    """Index der Koordinatenachse, zu der `normal` (bis aufs Vorzeichen) gehört, sonst -1 (schräge Ebene)."""
    n = np.asarray(normal, dtype=float)
    n = n / (np.linalg.norm(n) or 1.0)
    for i in range(3):
        if abs(abs(n[i]) - 1.0) < 1e-6:
            return i
    return -1


class AnsichtFensterMixin:
    # ------------------------------------------------------------------ Schnitt
    def schnitt_fenster_oeffnen(self):
        """Schnitt mit Zahlen: Richtung (X/Y/Z), Lage in mm, Seite umkehren, Werkzeug zeigen. Wirkt sofort."""
        bounds = self._model_bounds()
        if bounds is None:
            self.statusBar().showMessage("Schnittansicht: zuerst ein Modell laden.")
            return None
        b = np.asarray(bounds, dtype=float).reshape(3, 2)
        f = self._bf_oeffnen("schnitt", "Schnitt", breite=380, knoepfe=("ok", "abbrechen"))
        alt = (tuple(self.clip_plane.GetNormal()), tuple(self.clip_plane.GetOrigin()))
        f.set_auswahl("Die Schnittebene wirkt sofort im 3D-Bild; Pfeile im Bild ziehen geht weiter.")
        an = QCheckBox("Schnitt anzeigen")
        an.setChecked(self.clip_action_btn.isChecked())
        richtung = QComboBox()
        for name, _n in ACHSEN:
            richtung.addItem(f"senkrecht zur {name}-Achse")
        richtung.addItem("schräg (mit dem Werkzeug im Bild)")
        pos = QDoubleSpinBox()
        pos.setDecimals(2)
        pos.setSuffix(" mm")
        regler = QSlider(Qt.Horizontal)
        regler.setRange(0, 1000)
        umkehren = QPushButton("Seite umkehren")
        umkehren.setToolTip("Zeigt die andere Hälfte des Modells")
        werkzeug = QCheckBox("Pfeile und Bögen im Bild zeigen")
        werkzeug.setChecked(self.clip_edit_btn.isChecked())
        f.form.addRow(an)
        f.form.addRow("Richtung:", richtung)
        f.form.addRow("Lage:", pos)
        f.form.addRow("", regler)
        f.form.addRow(umkehren)
        f.form.addRow(werkzeug)
        sperre = {"an": False}

        def achse():
            return richtung.currentIndex()

        def lese():
            """Felder aus der Schnittebene füllen (ohne Rückwirkung)."""
            sperre["an"] = True
            try:
                n = np.asarray(self.clip_plane.GetNormal(), dtype=float)
                o = np.asarray(self.clip_plane.GetOrigin(), dtype=float)
                i = _achse_von(n)
                richtung.setCurrentIndex(i if i >= 0 else 3)
                if i >= 0:
                    lo, hi = b[i]
                    pos.setRange(float(lo), float(hi))
                    pos.setValue(float(o[i]))
                    regler.setValue(int(round(1000 * (o[i] - lo) / max(hi - lo, 1e-12))))
                pos.setEnabled(i >= 0)
                regler.setEnabled(i >= 0)
            finally:
                sperre["an"] = False

        def setze(normal, origin):
            if not self.clip_action_btn.isChecked():
                return
            self.clip_plane.SetNormal(*normal)
            self.clip_plane.SetOrigin(*origin)
            gz = getattr(self, "clip_gizmo", None)
            if gz is not None:
                gz.set_plane(normal, origin)
            self._on_clip_plane_changed(normal, origin, True)

        def richtung_geaendert(*_):
            if sperre["an"] or achse() > 2:
                return
            i = achse()
            vorz = 1.0 if np.dot(self.clip_plane.GetNormal(), ACHSEN[i][1]) >= 0 else -1.0
            o = np.asarray(self.clip_plane.GetOrigin(), dtype=float)
            o[i] = float(b[i].mean())
            setze(tuple(vorz * np.asarray(ACHSEN[i][1])), tuple(o))
            lese()

        def pos_geaendert(*_):
            if sperre["an"] or achse() > 2:
                return
            i = achse()
            o = np.asarray(self.clip_plane.GetOrigin(), dtype=float)
            o[i] = pos.value()
            setze(tuple(self.clip_plane.GetNormal()), tuple(o))
            lese()

        def regler_geaendert(wert):
            if sperre["an"] or achse() > 2:
                return
            i = achse()
            pos.setValue(float(b[i][0] + (b[i][1] - b[i][0]) * wert / 1000.0))

        def umkehren_klick(*_):
            n = -np.asarray(self.clip_plane.GetNormal(), dtype=float)
            setze(tuple(n), tuple(self.clip_plane.GetOrigin()))

        def an_geaendert(ja):
            if ja != self.clip_action_btn.isChecked():
                self.clip_action_btn.setChecked(ja)
                self.on_clip_toggled(ja)
            lese()

        def werkzeug_geaendert(ja):
            if ja != self.clip_edit_btn.isChecked():
                self.clip_edit_btn.setChecked(ja)
                self.on_clip_edit_toggled(ja)

        richtung.activated.connect(richtung_geaendert)
        pos.valueChanged.connect(pos_geaendert)
        regler.valueChanged.connect(regler_geaendert)
        umkehren.clicked.connect(umkehren_klick)
        an.toggled.connect(an_geaendert)
        werkzeug.toggled.connect(werkzeug_geaendert)

        def abbruch():
            if self.clip_action_btn.isChecked():
                setze(alt[0], alt[1])

        f.uebernehmen_setzen(lambda: True, abbruch)
        f.felder_lesen = lese                          # Ziehen am Werkzeug im Bild aktualisiert die Felder
        f.felder = {"an": an, "richtung": richtung, "pos": pos, "regler": regler, "umkehren": umkehren, "werkzeug": werkzeug}
        lese()
        return self._bf_zeigen(f)

    # ------------------------------------------------------------------ Explosion
    def explosion_fenster_oeffnen(self):
        """Explosion mit Regler: Abstand der Bauteile in Prozent (Standard 60 %)."""
        f = self._bf_oeffnen("explosion", "Explosion", breite=360, knoepfe=("ok", "abbrechen"))
        alt = (self.explode_btn.isChecked(), float(self.EXPLODE_FACTOR))
        f.set_auswahl("Baugruppe auseinandergezogen zeigen (nur Ansicht, nichts am Modell ändert sich).")
        an = QCheckBox("Explosion anzeigen")
        an.setChecked(self.explode_btn.isChecked())
        abstand = QSlider(Qt.Horizontal)
        abstand.setRange(0, 200)
        abstand.setValue(int(round(100 * self.EXPLODE_FACTOR)))
        wert = QLabel(f"{abstand.value()} %")
        zeile = QWidget()
        zl = QHBoxLayout(zeile)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.addWidget(abstand, 1)
        zl.addWidget(wert)
        f.form.addRow(an)
        f.form.addRow("Abstand:", zeile)
        if len(self.cad_parts) < 2:
            f.melden("Die Explosion wirkt erst bei mehr als einem Bauteil.")

        def an_geaendert(ja):
            if ja != self.explode_btn.isChecked():
                self.explode_btn.setChecked(ja)             # ruft _update_minmax über den Knopf

        def abstand_geaendert(v):
            wert.setText(f"{v} %")
            self.EXPLODE_FACTOR = v / 100.0
            if self.explode_btn.isChecked():
                self._update_minmax()

        an.toggled.connect(an_geaendert)
        abstand.valueChanged.connect(abstand_geaendert)

        def abbruch():
            self.EXPLODE_FACTOR = alt[1]
            if self.explode_btn.isChecked() != alt[0]:
                self.explode_btn.setChecked(alt[0])
            else:
                self._update_minmax()

        f.uebernehmen_setzen(lambda: True, abbruch)
        f.felder = {"an": an, "abstand": abstand}
        return self._bf_zeigen(f)

    # ------------------------------------------------------------------ Gitter ausrichten
    def gitter_fenster_oeffnen(self):
        """Gitter ausrichten: Art wählen (automatisch / an gewählter ebener Fläche / wie CAD), „Anwenden“ richtet aus."""
        if not self.cad_parts:
            self.statusBar().showMessage("Gitter ausrichten: Zuerst ein Modell laden.")
            return None
        f = self._bf_oeffnen("gitter", "Gitter ausrichten", breite=440, knoepfe=("ok", "anwenden", "abbrechen"))
        hinweis = QLabel("Das Rechengitter wird so gedreht, dass die Hauptflächen parallel zum Gitter liegen (weniger "
                         "Treppenstufen an schrägen ebenen Flächen). Angezeigt wird weiter im CAD-System.")
        hinweis.setWordWrap(True)
        f.form.addRow(hinweis)
        arten = [("auto", "Automatisch ausrichten"), ("face", "An gewählter ebener Fläche ausrichten"),
                 ("aus", "Wie CAD (nicht ausrichten)")]
        radios = {}
        aktuell = (getattr(self, "grid_frame", {}) or {}).get("mode", "aus")
        for key, text in arten:
            r = QRadioButton(text)
            r.setChecked(key == (aktuell if aktuell in ("face", "auto") else "aus"))
            f.form.addRow(r)
            radios[key] = r

        def ebene_flaechen():
            return [x for x in self.selected_faces if "PLANE" in str(x["face"].geom_type).upper()]

        def auswahl_live():
            n = len(ebene_flaechen())
            if radios["face"].isChecked():
                f.set_auswahl("Ebene Fläche: 1 gewählt" if n == 1 else
                              f"Ebene Fläche: {n} gewählt – es wird genau eine gebraucht (im 3D-Bild anklicken)", None, None)
            else:
                f.set_auswahl("Die gewählte Art wirkt beim Anwenden auf das ganze Modell.")
            f.knoepfe_pruefen()

        f.bei_auswahl = auswahl_live
        f.flaechen_noetig(lambda: (not radios["face"].isChecked()) or len(ebene_flaechen()) == 1)
        for r in radios.values():
            r.toggled.connect(lambda *_: auswahl_live())

        def anwenden():
            for key, fn in (("auto", self.on_grid_frame_auto), ("face", self.on_grid_frame_face),
                            ("aus", self.on_grid_frame_off)):
                if radios[key].isChecked():
                    fn()
                    break
            return True

        f.uebernehmen_setzen(anwenden)
        f.felder = radios
        return self._bf_zeigen(f)
