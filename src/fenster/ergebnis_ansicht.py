"""Ergebnisanzeige (UA4/KS6, Doku 13 § „Schritte abspielen, Stellungen, GIF, Netzlinien, Körper“): Schritte zurück/vor,
Regler „Stellung“ (echte Teilschritte des großen Gleitens), Abspielen mit Tempo und interpolierten Zwischenbildern
(nur dort, wo keine Stellungen gerechnet sind), GIF-Aufnahme, Netzlinien, Körper ein-/ausblenden, Ergebniskarte, großes
Ergebnisfenster. Gilt für Rapid und Exact; die Daten kommen aus der angezeigten Ergebnisfläche (`result_surface`),
die Stellungen aus `ergebnis["stellungen"]` (`postprocessing/stellungen.py`)."""
import math
import os

import numpy as np
import pyvista as pv
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from src import units as UN
from src.fenster.hilfen import ue
from src.postprocessing import festigkeit_felder as FF
from src.postprocessing import stellungen as ST

SCHRITT_MS = 900                      # Anzeigedauer eines Lastschritts bei Tempo 1×
ZWISCHENBILDER = 8                    # Bilder je Übergang beim Abspielen (inkl. dem Schrittbild selbst)
GIF_ZWISCHENBILDER = 6                # dasselbe in der GIF-Aufnahme (kleinere Datei)
GIF_BREITE = 720                      # px, breitere Bilder werden verkleinert
GIF_MAX_BILDER = 240                  # mehr Bilder: Stellungen gleichmäßig ausdünnen (Lastschritte bleiben alle)
GIF_ANIMATION_BILDER = 30             # Bilder einer Schwingung (Verformung animieren)
NETZ_MAX_ZELLEN = 400_000             # darüber werden die Netzlinien der Exact-Ansicht nicht gebaut
TEMPOS = (("0,5×", 0.5), ("1×", 1.0), ("2×", 2.0), ("4×", 4.0))
# SI1 (Entscheid): Spannungen in den Zwischenstellungen werden immer gerechnet – die frühere Option
# „Spannungen in Zwischenstellungen“ (ST1, N86) und ihre Rückfrage entfallen


class ErgebnisAnsichtMixin:

    # ------------------------------------------------------------------ Bedienelemente unter „Schritt k von N“
    def _baue_wiedergabe(self, eval_form):
        """Knöpfe „Schritt zurück/vor“, Regler „Stellung“, Tempo und Zwischenbilder unter der Schrittauswahl (nur bei mehr
        als einem Bild: mehrere Lastschritte oder gerechnete Stellungen)."""
        # ST1 (N95): Regler und Abspielsteuerung stehen im eigenen Abspielfenster (Knopf „Schritte abspielen“ öffnet es);
        # die Bedienelemente behalten ihre Namen am Hauptfenster
        from src.ui.abspiel_fenster import AbspielFenster
        af = self.abspiel_fenster = AbspielFenster(self)
        self.schritt_zurueck_btn = af.zurueck_btn
        self.schritt_vor_btn = af.vor_btn
        self.wiedergabe_zeile = af.knopf_zeile
        self._st_tipps()
        self.stellung_slider = af.regler
        self.stellung_info = af.regler_info
        self.stellung_label = af.regler_label
        self.stellung_zeile = af.regler_zeile
        self.schritt_tempo_combo = af.tempo
        self.tempo_zeile = self.schritt_tempo_combo
        self.tempo_label = af.tempo_label
        self.zwischenbilder_check = af.zwischen
        self.wiedergabe_check_zeile = self.zwischenbilder_check
        for w_ in (self.wiedergabe_zeile, self.tempo_zeile, self.tempo_label, self.zwischenbilder_check, self.stellung_label,
                   self.stellung_zeile):
            w_.hide()
        self.schritt_zurueck_btn.clicked.connect(lambda *_: self._schritt_relativ(-1))
        self.schritt_vor_btn.clicked.connect(lambda *_: self._schritt_relativ(+1))
        self.schritt_tempo_combo.currentIndexChanged.connect(self._wg_tempo_geaendert)
        self.stellung_slider.valueChanged.connect(self._st_slider_geaendert)
        self.zwischenbilder_check.toggled.connect(self._zwischenbilder_geaendert)
        af.spiel_btn.clicked.connect(lambda *_: self._wg_spiel_pause())
        af.stopp_btn.clicked.connect(lambda *_: self.schritt_abspiel_btn.setChecked(False))
        af.spiel_zustand("aus")
        self._wg_pausiert = False
        if getattr(self, "result_combo", None) is not None:          # ST1: andere Größe → Regler (gerechnete Bilder) neu
            self.result_combo.currentIndexChanged.connect(lambda *_: self._feld_gewechselt())
        self._wg = None
        self._wg_cache = None
        self._st_w = None                     # Wiedergabe-Zustand, solange eine Stellung im Bild steht (Kopie im Mapper)
        self._st_intern = False               # Regler/Auswahl werden vom Programm nachgeführt (keine Rückwirkung)
        self._st_folgen = {}

    def _st_tipps(self, mit_stellungen=False):
        if mit_stellungen:
            self.schritt_zurueck_btn.setToolTip("Eine Stellung zurück (Teilschritt oder Lastschritt; hält das Abspielen an)")
            self.schritt_vor_btn.setToolTip("Eine Stellung vor (Teilschritt oder Lastschritt; hält das Abspielen an)")
        else:
            self.schritt_zurueck_btn.setToolTip("Einen Lastschritt zurück (hält das Abspielen an)")
            self.schritt_vor_btn.setToolTip("Einen Lastschritt vor (hält das Abspielen an)")

    def _wg_voll(self):
        """Gesamtergebnis des angezeigten Lastfalls (Rapid) bzw. in der Exact-Ansicht die Inkremente als Stellungen (XS1, N96,
        `_praezise_wg_voll`); None ohne Ergebnis bzw. Exact ohne Inkremente."""
        if self._praezise_anzeige_aktiv():
            return self._praezise_wg_voll() if hasattr(self, "_praezise_wg_voll") else None
        voll = self._voll_ergebnis(getattr(self, "computed_results", None))
        return voll if isinstance(voll, dict) else None

    def _st_filter(self):
        """ST1 (N86): Schalter „Zwischenbilder“ aus → nur Stellungen, deren Farbe für die gewählte Größe gerechnet ist
        (Name der Größe); an → alle Stellungen (nicht gerechnete Farben interpoliert und so beschriftet): None."""
        zb = getattr(self, "zwischenbilder_check", None)
        if zb is None or zb.isChecked():
            return None
        return str(getattr(self, "active_scalar", "") or "")

    def _st_folge0(self, voll):
        """Bilder des Reglers (Lastschritte + Stellungen, ohne Zwischenbilder), je Ergebnis und Filter einmal gebaut."""
        filt = self._st_filter()
        schl = (id(voll), filt)
        f = self._st_folgen.get(schl)
        if f is None or f[0] is not voll:
            self._st_folgen = {schl: (voll, ST.wiedergabefolge(voll, 0, nur_gerechnet=filt))}
            f = self._st_folgen[schl]
        return f[1]

    @staticmethod
    def _st_position(folge, b):
        """Index des Bildes b (voll/stellung) in der Folge ohne Zwischenbilder, sonst None."""
        for i, x in enumerate(folge):
            if x["art"] == b["art"] and x["k"] == b["k"] and (b["art"] == "voll" or x["j"] == b["j"]):
                return i
        return None

    def _st_k_von_position(self, folge, pos):
        """Nächster Lastschritt (1 … N) zur Reglerstellung pos: Stellung im ersten Teil → vorheriger, im zweiten → dieser."""
        b = folge[max(0, min(pos, len(folge) - 1))]
        if b["art"] == "voll":
            return b["k"]
        return b["k"] if b["e"]["anteil"] >= 0.5 else max(1, b["k"] - 1)

    def _schritt_abspiel_sync(self):
        """Knöpfe zum Abspielen nur bei mehr als einem Bild zeigen; „Animation“ heißt dann wie sie wirkt."""
        n = self._schritt_anzahl()
        b = getattr(self, "schritt_abspiel_btn", None)
        if b is None:
            return
        mehr = self._wg_mehrere_schritte()
        b.setVisible(mehr)
        if hasattr(self, "wiedergabe_zeile"):
            self.wiedergabe_zeile.setVisible(mehr)
            self.tempo_zeile.setVisible(mehr)
            self.tempo_label.setVisible(mehr)
            self.zwischenbilder_check.setVisible(mehr)
            k = self.schritt_combo.currentIndex()
            self.schritt_zurueck_btn.setEnabled(k > 0)
            self.schritt_vor_btn.setEnabled(k < n - 1)
            self._st_sync()
        if not mehr and b.isChecked():
            b.setChecked(False)
        af = getattr(self, "abspiel_fenster", None)
        if af is not None and not mehr and af.isVisible():
            af.schliessen()                                          # ST1: nichts mehr abzuspielen
        am = getattr(self, "anim_btn", None)
        if am is not None:
            if mehr:
                am.setText("Animation")
                am.setToolTip("<b>Animation</b><br>Die Lastschritte und gerechneten Stellungen nacheinander abspielen (wo "
                              "keine Stellungen gerechnet sind, mit interpolierten Zwischenbildern; Tempo einstellbar).<br>"
                              "Tastenkürzel: A")
            else:
                am.setText("Verformung\nanimieren")
                am.setToolTip("<b>Verformung animieren</b><br>Der Faktor läuft periodisch 0 → eingestellte Skalierung → 0 "
                              "(Biegung, Torsion sofort erkennbar)<br>Tastenkürzel: A")

    def _schritt_anzahl(self):
        """Zahl der Lastschritte in der Auswahl. Im Exact-Modus stehen hinter den Schritten (Daten 1…n) bei „alle Inkremente“
        auch die Inkremente (Daten ab 1000, U106) – die zählen nicht als Schritte (TR3: Abspielen lief sonst über den letzten
        Schritt hinaus und hielt nicht an)."""
        sc = getattr(self, "schritt_combo", None)
        if sc is None:
            return 0
        n = 0
        for i in range(sc.count()):
            d = sc.itemData(i)
            if not (isinstance(d, int) and d >= 1000):
                n += 1
        return n

    def _wg_mehrere_schritte(self):
        """Mehr als ein Bild zum Abspielen: mehrere Lastschritte oder gerechnete Stellungen (großes Gleiten)."""
        return ((getattr(self, "schritt_combo", None) is not None and self._schritt_anzahl() > 1)
                or ST.gesamtzahl(self._wg_voll()) > 0)

    def _st_sync(self):
        """Regler „Stellung“ nachführen: sichtbar nur, wenn der Lastfall Stellungen hat; steht keine Stellung im Bild, zeigt er
        den angezeigten Lastschritt."""
        voll = self._wg_voll()
        n_st = ST.gesamtzahl(voll)
        # ST1 (N95): der Regler im Abspielfenster gilt für alle Bilder – auch nur Lastschritte (ohne Stellungen)
        folge = self._st_folge0(voll) if voll is not None else []
        sichtbar = len(folge) > 1
        self._st_tipps(n_st > 0)
        self.stellung_label.setVisible(sichtbar)
        self.stellung_zeile.setVisible(sichtbar)
        if not self._st_intern:
            self._st_w = None                      # Auswahl wurde von Hand geändert: die Anzeige ist neu aufgebaut
        af = getattr(self, "abspiel_fenster", None)
        if not sichtbar:
            if af is not None:
                af.bilder_setzen(max(1, self._schritt_anzahl()))
                af.bild_text.setText(f"Lastschritt {self.schritt_combo.currentIndex() + 1} von {self._schritt_anzahl()}")
            return
        if af is not None:
            af.bilder_setzen(len(folge))
        self._st_intern = True
        try:
            self.stellung_slider.setRange(0, len(folge) - 1)
            if self._st_w is None:
                pos = self._st_position(folge, {"art": "voll", "k": self.schritt_combo.currentIndex() + 1})
                self.stellung_slider.setValue(0 if pos is None else pos)
            self._st_info(folge, self.stellung_slider.value())
            k = self.stellung_slider.value()
            self.schritt_zurueck_btn.setEnabled(k > 0)
            self.schritt_vor_btn.setEnabled(k < len(folge) - 1)
        finally:
            self._st_intern = False

    def _st_info(self, folge, pos):
        if not 0 <= pos < len(folge):
            return
        n = self._schritt_anzahl()
        self.stellung_info.setText(f"{pos + 1} von {len(folge)}")
        self.stellung_info.setToolTip(ST.bildtext(folge[pos], n))
        af = getattr(self, "abspiel_fenster", None)
        if af is not None:
            af.bild_text.setText(ST.bildtext(folge[pos], n))

    def _st_aktiv(self):
        """Steht gerade eine Stellung (Kopie) im Bild? Sonst Zustand verwerfen (Anzeige wurde inzwischen neu aufgebaut)."""
        w = self._st_w
        if w is None:
            return None
        try:
            if w["mapper"].GetInput() is w["spiel"]:
                return w
        except Exception:                                            # noqa: BLE001 – Fenster/Actor schon weg
            pass
        self._st_w = None
        return None

    def _st_beenden(self):
        """Eine angezeigte Stellung verlassen: Originaldaten zurück, Lastschritt der Auswahl voll anzeigen."""
        w = self._st_aktiv()
        self._st_w = None
        if w is not None:
            self._st_intern = True
            try:
                self._wg_ende(w, w["k0"])
            finally:
                self._st_intern = False

    def _st_slider_geaendert(self, pos):
        """Regler bewegt: Lastschritt voll anzeigen, Stellung als Verformung (Kopie der Ergebnisfläche im Mapper)."""
        if self._st_intern:
            return
        voll = self._wg_voll()
        if voll is None:
            return
        folge = self._st_folge0(voll)
        if not 0 <= pos < len(folge) or len(folge) < 2:
            return
        if self.schritt_abspiel_btn.isChecked():
            self.schritt_abspiel_btn.setChecked(False)
        b = folge[pos]
        w = self._st_aktiv()
        self._st_intern = True
        try:
            self._st_info(folge, pos)
            self.schritt_zurueck_btn.setEnabled(pos > 0)
            self.schritt_vor_btn.setEnabled(pos < len(folge) - 1)
            if b["art"] == "voll":
                self._st_w = None
                if w is not None:
                    self._wg_ende(w, b["k"])
                else:
                    self._wg_zeige(b["k"])                           # XS1: auch in der Exact-Ansicht
                return
            c = self._wg_erfassen() if self.actors.get("results") else None
            if self.stellung_slider.value() != pos:                  # AB1 (N127): Erfassen (Exact) setzte den Regler zurück
                self.stellung_slider.setValue(pos)
                self._st_info(folge, pos)
            if c is None or c.get("gew") is None:
                self.statusBar().showMessage("Stellungen lassen sich auf dieser Fläche nicht zeigen – nächster Lastschritt.")
                self._st_w = None
                self._wg_zeige(self._st_k_von_position(folge, pos))
                return
            if w is None or w["c"] is not c:
                if w is not None:
                    self._wg_ende(w, w["k0"])
                w = self._wg_beginn(c)
                w["k0"] = self.schritt_combo.currentIndex() + 1
                self._st_w = w
            self._wg_bild(w, b)
            self._st_minmax(w)
            self.statusBar().showMessage(ST.bildtext(b, self._schritt_anzahl()))
        finally:
            self._st_intern = False

    def _st_minmax(self, w):
        """Min/Max-Fähnchen einer stehenden Stellung (ER1, N2): Werte und Orte aus dem Feld, das die Stellung gerade zeigt
        (Kopie der Ergebnisfläche mit dem Teilschritt-Feld und den verformten Punkten), nicht aus dem vollen Lastschritt –
        sonst blieben veraltete oder leere Schilder („0.00“) stehen. Beim Abspielen und im GIF bleiben sie ausgeblendet."""
        for act in self.actors.pop("minmax", []):
            self.plotter.remove_actor(act, render=False)
        from src.fenster.ergebnis import CONTACT_STATUS_NAME
        name = w["c"]["anz"]
        if not self.minmax_btn.isChecked() or name == CONTACT_STATUS_NAME or name not in w["spiel"].point_data:
            return
        if w.get("teile"):                           # EX6: Explosion – wie im Lastschritt ohne Fähnchen (Ort ohne Versatz)
            return
        from src.postprocessing.minmax import find_extremes, make_markers
        ext = find_extremes([w["spiel"]], name)
        diag = max(self._diagonale_unverformt([w["spiel"]]), 1e-9)       # N6 (ER2): ohne Überhöhung, Kugel bleibt gleich groß
        acts = make_markers(ext, name, self._marker_radius(0.45, diag, 0.006),
                            dark_background=not getattr(self, "_bg_is_white", False))
        show = self.tabs.currentIndex() == 1
        for a in acts:
            self.plotter.renderer.AddActor(a)
            a.SetVisibility(show)
        self.actors["minmax"] = acts
        self.minmax_values = ext
        self.plotter.render()

    def _st_neu_zeichnen(self):
        """Überhöhung geändert, während eine Stellung im Bild steht: dieselbe Stellung mit neuem Faktor."""
        w = self._st_aktiv()
        if w is not None and w.get("b") is not None:
            self._wg_bild(w, w["b"])
            self._st_minmax(w)

    def _wg_tempo(self):
        return float(self.schritt_tempo_combo.currentData() or 1.0)

    def _wg_anim_knopf(self, an):
        """Knopf „Animation“ nachführen, ohne die Animation auszulösen."""
        b = getattr(self, "anim_btn", None)
        if b is not None and b.isChecked() != bool(an):
            b.blockSignals(True)
            b.setChecked(bool(an))
            b.blockSignals(False)

    def _wg_zeige(self, k):
        """Lastschritt k (1 … N) vollständig anzeigen (Rapid oder Exact)."""
        if self._praezise_anzeige_aktiv():
            self.zeige_praezise_schritt(k)
        else:
            self.zeige_schritt(k)

    def _schritt_relativ(self, d):
        """Knöpfe „Schritt zurück/vor“: ein Bild weiter (mit Stellungen jede Stellung, sonst jeder Lastschritt), Abspielen
        hält an."""
        p0 = self.stellung_slider.value()                       # AB1 (N127): angezeigtes Bild vor dem Anhalten merken
        if self.schritt_abspiel_btn.isChecked():
            self.schritt_abspiel_btn.setChecked(False)
        voll = self._wg_voll()
        if voll is not None and len(self._st_folge0(voll)) > 1:
            v = p0 + int(d)
            if 0 <= v <= self.stellung_slider.maximum():
                self._st_intern = True
                try:
                    self.stellung_slider.setValue(v)
                finally:
                    self._st_intern = False
                self._st_slider_geaendert(v)                    # auch wenn der Regler schon dort steht: Bild neu zeigen
            return
        i = self.schritt_combo.currentIndex() + int(d)
        if 0 <= i < self.schritt_combo.count():
            self.schritt_combo.setCurrentIndex(i)
        self._schritt_abspiel_sync()

    # ------------------------------------------------------------------ Felder aller Schritte erfassen
    def _wg_schluessel(self):
        pe = getattr(self, "praezise_ergebnis", None)
        if self._praezise_anzeige_aktiv() and pe is not None:
            quelle = (id(pe), self._praezise_version, self._praezise_lf)
        else:
            quelle = (id(self._voll_ergebnis(getattr(self, "computed_results", None))),)
        return quelle + (self.active_scalar, self.schritt_combo.count(), self.cad_result_checkbox.isChecked(),
                         id(getattr(self, "result_surface", None)), UN.feld_anzeigename(self.active_scalar))

    def _wg_gewichte(self, surf, base):
        """Flächenzuordnung der Stellungen: Knoten und Gewichte je Punkt der Ergebnisfläche, einmal je Wiedergabe."""
        cc = getattr(self, "_cad_result_cache", None)
        if getattr(self, "result_cad_mode", False) and cc is not None and cc.get("surf") is surf:
            part = (np.asarray(surf.point_data["_part"]).astype(np.int64) if "_part" in surf.point_data else None)
            return ST.gewichte(cc["mapper"], base, part)
        ids = surf.point_data.get("vtkOriginalPointIds")             # Voxelhülle: Punkte sind Knoten des Voxelnetzes
        if ids is None:
            return None
        nodes = np.repeat(np.asarray(ids, dtype=np.int64)[:, None], 8, axis=1)
        w = np.zeros((len(nodes), 8), dtype=np.float32)
        w[:, 0] = 1.0
        return nodes, w

    def _wg_erfassen(self):
        """Skalarfeld und Verschiebung der angezeigten Ergebnisfläche für alle Lastschritte (einmal je Ergebnis und Größe),
        dazu die Flächenzuordnung für die Stellungen. Rückgabe None, wenn die Fläche zwischen den Schritten nicht dieselbe
        ist (dann keine Zwischenbilder)."""
        n = self._schritt_anzahl()
        schl = self._wg_schluessel()
        c = getattr(self, "_wg_cache", None)
        if c is not None and c["schl"] == schl:
            return c
        k0 = min(self.schritt_combo.currentIndex() + 1, max(1, n))    # U106: gewähltes Inkrement → letzter Lastschritt
        name = self.active_scalar
        anz = UN.feld_anzeigename(name)
        diskret = str(name).startswith("Kontaktstatus")
        daten, basen, n_pkt = [], [], None
        alt_darst = None
        voll = self._wg_voll()
        alle_st = [x["e"] for x in ST.wiedergabefolge(voll, 0) if x["art"] == "stellung"] if voll is not None else []
        exact = bool(voll and voll.get("exact"))
        st_daten = {}                                                 # XS1: Exact-Inkrement → (Feld, Verschiebung) an der Fläche
        vol_ger, vol_daten, vol_st = [], [], {}                       # SI1: Volumengerüst, Innenwerte je Lastschritt / Inkrement
        self._wg_anim_knopf(False)
        gewaehlt = self.result_combo.currentText()                    # AN1 (N106): siehe finally
        QApplication.setOverrideCursor(Qt.WaitCursor)
        # RW1 (MP1-Rest): das Durchschalten der Schritte/Inkremente zum Erfassen darf die Messungen des Nutzers nicht löschen
        # (Exact: jeder Inkrementwechsel der Anzeige leerte vorher die Liste, schon beim ersten Zug des Reglers)
        schutz_alt = getattr(self, "_mess_schutz", False)
        self._mess_schutz = True
        self.statusBar().showMessage(f"Zwischenbilder werden vorbereitet ({n} Schritte"
                                     + (f", {len(alle_st)} Stellungen" if exact else "") + ") …")
        try:
            for k in range(1, n + 1):
                self._wg_zeige(k)
                surf = self.result_surface
                pd = surf.point_data
                if anz not in pd or "Verschiebung" not in pd or (n_pkt is not None and surf.n_points != n_pkt):
                    return None
                n_pkt = surf.n_points
                u = np.array(pd["Verschiebung"], dtype=np.float64)
                daten.append((np.array(pd[anz], dtype=np.float64), u))
                basen.append(np.asarray(surf.points, dtype=np.float64) - float(self._deform_factor) * u)
                vol_daten.append(self._si_volumen_holen(name, vol_ger))             # SI1: Innenwerte je Lastschritt
            if exact:
                # XS1 (N96): jede Exact-Stellung ist ein gerechnetes Inkrement – dieselbe Fläche mit dessen Feldern; eine Größe,
                # die im Inkrement fehlt, bleibt für diese Stellung ungerechnet (Zwischenbild)
                # EF2 (N121): ohne Zeichnen – nur die Anzeigedaten je Inkrement (`_praezise_daten_anzeige`, Fläche aus der Vorlage);
                # vorher je Inkrement die ganze Darstellung (Aktoren, Skala, Überlagerungen): 61 Stellungen 2,95 s, davon 1,4 s Zeichnen
                schnell = bool(getattr(self, "_wg_schnell", True))
                alt_darst = (getattr(self, "solid_result_mesh", None), getattr(self, "result_surface", None), getattr(self, "warped_cad", None))
                for e in alle_st:
                    self._praezise_inkr = int(e["exact_inkr"])
                    if schnell:
                        c_ = self._praezise_daten_anzeige()
                        surf, g_ = c_["surf"], c_["grid"]
                        if "Verschiebung" in surf.point_data:
                            f_ = float(self._deform_factor)
                            surf.points = c_["base_surf"] + f_ * np.asarray(surf.point_data["Verschiebung"])
                            g_.points = c_["base_grid"] + f_ * np.asarray(g_.point_data["Verschiebung"])
                        self.solid_result_mesh = g_              # für `_si_volumen_holen`
                    else:
                        self.update_results_visualization()
                        surf = self.result_surface
                    pd = surf.point_data
                    if surf.n_points != n_pkt or "Verschiebung" not in pd:
                        return None
                    u = np.array(pd["Verschiebung"], dtype=np.float64)
                    if float(np.abs(np.asarray(surf.points, dtype=np.float64) - float(self._deform_factor) * u
                                    - basen[0]).max()) > 1e-6 * max(self._modell_diagonale(), 1e-9):
                        return None
                    st_daten[int(e["exact_inkr"])] = (np.array(pd[anz], dtype=np.float64) if anz in pd else None, u)
                    vol_st[int(e["exact_inkr"])] = self._si_volumen_holen(name, vol_ger)   # SI1: Innenwerte je Inkrement
        except Exception as e:                                       # noqa: BLE001 – dann Anzeige Schritt für Schritt
            print(f"Zwischenbilder nicht möglich: {e}")
            return None
        finally:
            try:
                if exact:
                    self._praezise_inkr = None
                    if getattr(self, "_wg_schnell", True) and alt_darst is not None:
                        self.solid_result_mesh, self.result_surface, self.warped_cad = alt_darst   # EF2: Darstellung wie vor dem Erfassen
                # AN1 (N106): fehlt die gewählte Größe in einem Exact-Inkrement, setzt die Anzeige die Auswahl still auf
                # Von-Mises (praezise.py) – dann blieb nach dem Vorbereiten nur noch Von-Mises sichtbar, mit der Skala der
                # vorigen Größe (Von-Mises min −0,02 MPa). Die Auswahl des Nutzers zurückstellen.
                if self.result_combo.currentText() != gewaehlt:
                    self.result_combo.blockSignals(True)
                    self.result_combo.setCurrentText(gewaehlt)
                    self.result_combo.blockSignals(False)
                    if hasattr(self, "_sync_result_selectors"):
                        self._sync_result_selectors()
                self._wg_zeige(k0)                       # (weiter mit Schutz: der Zustand vor dem Erfassen ist wieder da)
            finally:
                self._mess_schutz = schutz_alt
                QApplication.restoreOverrideCursor()
        diag = max(self._modell_diagonale(), 1e-9)
        if max(float(np.abs(b - basen[0]).max()) for b in basen) > 1e-6 * diag:
            return None                                               # Geometrie ändert sich zwischen den Schritten
        if exact:
            alles = [d[0] for d in daten] + [v[0] for v in st_daten.values() if v[0] is not None]
            alles = np.concatenate([a[np.isfinite(a)] for a in alles]) if alles else np.zeros(0)
            bereich = None
            if len(alles) and not self.use_custom_clim.isChecked() and FF.farbbereich(name) is None and not diskret:
                bereich = FF.robuster_bereich(alles)[0]                   # AB1: ohne Einzelspitze
            self._wg_cache = {"schl": self._wg_schluessel(), "daten": daten, "base": basen[0], "anz": anz, "diskret": diskret,
                              "bereich": bereich, "n": n, "gew": "exact", "fn": None, "faktor": float(UN.feld_faktor(name)),
                              "vm_feld": False, "null_start": ST.beginnt_bei_null(name), "name": str(name), "kvorb": None,
                              "exact": st_daten, "vol": self._si_vol_bauen(vol_ger, vol_daten, vol_st)}
            return self._wg_cache
        R = np.asarray(self._grid_R(), dtype=np.float64)
        fn = None
        if ST.verschiebungsfeld(name, np.zeros((1, 3), dtype=np.float32), R) is not None:
            fn = lambda un, _n=name, _R=R: ST.verschiebungsfeld(_n, un, _R)        # noqa: E731
        faktor = float(UN.feld_faktor(name))
        vm_feld = str(name) == "Spannung Von-Mises (MPa)" or str(name) in ST.TENSOR_GROESSEN   # SI1: alle gerechnet
        werkstoff = (voll or {}).get("stellungen_werkstoff")
        gew = None
        if alle_st:
            try:
                gew = self._wg_gewichte(self.result_surface, basen[0])
            except Exception as e:                                   # noqa: BLE001 – dann ohne Stellungen
                print(f"Stellungen nicht zuordenbar: {e}")
        kvorb = None
        if gew is not None and str(name) in ST.KONTAKT_GROESSEN and any(e.get("kontakt") is not None for e in alle_st):
            # ST1 (N92): Kontaktgrößen je Stellung – Zuordnung zu den Flächenpunkten einmal je Wiedergabe
            try:
                kvorb = ST.kontakt_vorbereiten(basen[0], self._wg_teil_je_punkt(self.result_surface),
                                               (voll or {}).get("contact"), alle_st, float(getattr(self, "pitch", 1.0) or 1.0))
            except Exception as e:                                   # noqa: BLE001 – dann interpoliert wie bisher
                print(f"Kontakt der Stellungen nicht zuordenbar: {e}")
        alle = np.concatenate([d[0][np.isfinite(d[0])] for d in daten]) if daten else np.zeros(0)
        bereich = None
        if (len(alle) and not self.use_custom_clim.isChecked() and FF.farbbereich(name) is None and not diskret):
            (lo, hi), _spitze = FF.robuster_bereich(alle)               # AB1: Einzelspitze kappt die Skala aller Bilder
            if fn is not None and gew is not None:                   # Verschiebungsgrößen: auch die Stellungen im Bereich
                for e in alle_st:
                    v = fn(e["u"]) * faktor
                    lo, hi = min(lo, float(v.min())), max(hi, float(v.max()))
            elif kvorb is not None:                                  # ST1 (N92): Kontaktdruck/-reibung der Stellungen
                # Obergrenze: Mittelwert (Median) der Spitzen aller Stellungen mit Kontakt – Druckspitzen an Kanten und
                # beim Einschnappen (P18, 3 Lastschritte: 90-%-Wert 58 MPa gegen 6 MPa in Stellung 13) machten die Skala
                # sonst so breit, dass der Kontakt kaum zu sehen war; größere Werte zeigt die oberste Farbe
                schl = ST.KONTAKT_GROESSEN[str(name)]
                spitzen = [float(np.max(e["kontakt"][schl])) * faktor for e in alle_st
                           if e.get("kontakt") is not None and len(e["kontakt"]["i"])]
                if spitzen:
                    hi = max(hi, float(np.median(spitzen)))
                    lo = min(lo, 0.0)
            elif vm_feld and gew is not None:                        # gerechnete Von-Mises der Stellungen
                # Obergrenze: 90-%-Wert der 99,9-%-Werte aller Stellungen statt des Maximums – einzelne Bilder beim Überschnappen
                # (P18: Kontaktkraft 28 N gegen 3,3 N, Spitzen bis 104 MPa gegen 24 MPa) verdürben sonst die Skala (Nutzerhinweis
                # 02.11.: Von-Mises im GIF kaum zu sehen); größere Werte werden mit der obersten Farbe gezeigt
                # SI1: alle Spannungs-/Dehnungsgrößen der Stellungen; Unter-/Obergrenze aus jedem 7. Knoten (Hauptwerte für
                # 0,3 Mio. Knoten × 67 Stellungen sonst einige Sekunden), 0,1-/99,9-%-Werte
                felder = [ST.stellung_feld({k_: (v_[::7] if isinstance(v_, np.ndarray) and len(v_) == len(e["u"]) else v_)
                                            for k_, v_ in e.items()}, name,
                                           None if werkstoff is None else {k_: np.asarray(v_)[::7] for k_, v_ in werkstoff.items()},
                                           R) for e in alle_st]
                felder = [f_[np.isfinite(f_)] * faktor for f_ in felder if f_ is not None and len(f_)]
                if felder:
                    spitzen = [float(np.percentile(f_, 99.9)) for f_ in felder]
                    unten = [float(np.percentile(f_, 0.1)) for f_ in felder]
                    lo = min(lo, float(np.percentile(unten, 10)) if min(unten) < 0 else min(float(f_.min()) for f_ in felder))
                    hi = max(hi, float(np.percentile(spitzen, 90)))
            bereich = (lo, hi)
        self._wg_cache = {"schl": self._wg_schluessel(), "daten": daten, "base": basen[0], "anz": anz, "diskret": diskret,
                          "bereich": bereich, "n": n, "gew": gew, "fn": fn, "faktor": faktor, "vm_feld": vm_feld,
                          "null_start": ST.beginnt_bei_null(name), "name": str(name), "kvorb": kvorb,
                          "werkstoff": werkstoff, "R": R,
                          "vol": self._si_vol_bauen(vol_ger, vol_daten, None)}
        return self._wg_cache

    def _wg_teil_je_punkt(self, surf):
        """Bauteil je Punkt der Ergebnisfläche (ST1, N92): CAD-Fläche „_part“; Voxelhülle über die Knoten des Voxelnetzes;
        sonst None (ein Bauteil)."""
        if "_part" in surf.point_data:
            return np.asarray(surf.point_data["_part"])
        ids = surf.point_data.get("vtkOriginalPointIds")
        if ids is not None and len(getattr(self, "cad_parts", []) or []) > 1 and self.actors.get("voxel"):
            from src.geometry.voxelizer import node_parts
            vm_ = self.actors["voxel"][0].mapper.GetInput()
            return node_parts(vm_)[np.asarray(ids, dtype=np.int64)]
        return None

    # ------------------------------------------------------------------ SI1: Schnittfläche mit Innenwerten je Bild
    def _si_volumen_holen(self, name, vol_ger):
        """Innenwerte des gerade angezeigten Lastschritts/Inkrements: (Feld an den Knoten des Volumennetzes, Verschiebung) oder
        None. Beim ersten Aufruf wird das Gerüst (Volumennetz in unverformter Lage) in `vol_ger` abgelegt."""
        from src.postprocessing import schnitt_innen as SI
        solid = getattr(self, "solid_result_mesh", None)
        if solid is None or "Verschiebung" not in solid.point_data:
            return None
        pd = solid.point_data
        anz = UN.feld_anzeigename(name)
        u = np.asarray(pd["Verschiebung"], dtype=np.float64)
        if anz in pd:
            feld = np.asarray(pd[anz], dtype=np.float32)
        elif name in pd:
            feld = (np.asarray(pd[name], dtype=np.float64) * float(UN.feld_faktor(name))).astype(np.float32)
        else:
            feld = None
        if not vol_ger:
            vol_ger.append(SI.geruest(solid, u, float(self._deform_factor)))
        elif vol_ger[0].n_points != solid.n_points:
            return None
        return (feld, u.astype(np.float32))

    @staticmethod
    def _si_vol_bauen(vol_ger, daten, st):
        if not vol_ger or not daten or any(d is None for d in daten):
            return None
        return {"ger": vol_ger[0], "daten": daten, "exact": dict(st or {})}

    @staticmethod
    def _si_mischen(f0, f1, a, diskret):
        if f0 is None or f1 is None:
            return None
        return (f0 if a < 0.5 else f1) if diskret else ((1.0 - a) * np.asarray(f0, np.float64) + a * np.asarray(f1, np.float64))

    def _si_volumen_bild(self, c, b):
        """Innenwerte eines Bildes der Wiedergabe: (Feld, Verschiebung, Quelle) an den Knoten des Volumennetzes oder None.
        Quelle „gerechnet“ (Lastschritt, Exact-Inkrement, Rapid-Stellung mit gerechnetem Feld) bzw. „interp“ (zwischen den
        Lastschritten gemischt, nicht gerechnet) – wie an der Oberfläche (`_wg_stellung`)."""
        v = c.get("vol")
        if v is None:
            return None
        d, n, dis = v["daten"], len(v["daten"]), c["diskret"]
        if b["art"] == "voll":
            f, u = d[b["k"] - 1]
            return f, u, "gerechnet"
        if b["art"] == "zwischen":
            t = float(b["t"])
            a, bb = d[b["k"] - 1], d[min(b["k"], n - 1)]
            return self._si_mischen(a[0], bb[0], t, dis), (1.0 - t) * a[1] + t * bb[1], "interp"
        e, k = b["e"], b["k"]
        a = float(e["anteil"])
        f1, u1 = d[k - 1]
        f0 = d[k - 2][0] if k >= 2 else (None if f1 is None else (np.zeros_like(f1) if c["null_start"] else f1))
        interp = self._si_mischen(f0, f1, a, dis)
        if e.get("exact_inkr") is not None:
            fv, uv = (v["exact"].get(int(e["exact_inkr"])) or (None, None))
            if uv is None:
                uv = u1 * a
            return (fv, uv, "gerechnet") if fv is not None else (interp, uv, "interp")
        u = np.asarray(e["u"], dtype=np.float32)
        if len(u) != v["ger"].n_points:
            return None
        if c.get("fn") is not None:
            return np.asarray(c["fn"](u), np.float64) * c["faktor"], u, "gerechnet"
        werte = ST.stellung_feld(e, c["name"], c.get("werkstoff"), c.get("R")) if c.get("vm_feld") else None
        if werte is not None and len(werte) == len(u):
            return np.asarray(werte, np.float64) * c["faktor"], u, "gerechnet"
        return interp, u, "interp"

    def _si_deckel(self, c, b, flaeche=None):
        """Schnittfläche des Bildes b (PolyData mit dem Feld der Anzeige) und Quelle, oder (None, None). Zwischengespeichert je
        Bild, Ebene und Überhöhung (Abspielen und GIF ohne Neuberechnung)."""
        from src.postprocessing import schnitt_innen as SI
        n = np.array(self.clip_plane.GetNormal(), dtype=np.float64)
        o = np.array(self.clip_plane.GetOrigin(), dtype=np.float64)
        f = float(self.scale_spinbox.value())
        schl = (id(c), b["art"], b.get("k"), b.get("t"), id(b.get("e")), tuple(np.round(n, 9)), tuple(np.round(o, 9)), f)
        sp = getattr(self, "_si_speicher", None)
        if sp is None or sp.get("_c") is not c:
            sp = self._si_speicher = {"_c": c}
        if schl in sp:
            return sp[schl]
        r = self._si_volumen_bild(c, b)
        if r is None or r[0] is None:
            sp[schl] = (None, None)
            return sp[schl]
        feld, u, quelle = r
        anz = c["anz"]
        ger = c["vol"]["ger"]
        # Schnitt des verformten Volumennetzes in allen Ansichten. Die CAD-Kontur des Endbilds (build_section_cap_deformed) lag in
        # Rapid-Stellungen neben der Wiedergabefläche (P18 Stellung 34: Rand Median 0,13 mm, max 0,16 mm gegen 0,086 mm Voxel);
        # der Volumenschnitt trifft sie bis 0,007 mm und ist schneller (Doku 33 „## SI1“)
        # DA1 (N119): Rand der Schnittfläche aus der glatten Fläche des Bildes (wie das übrige Bauteil), Werte aus dem Volumen
        pitch = float(getattr(self, "pitch", 1.0) or 1.0)
        cap = SI.schnitt(ger, u, f, {anz: np.asarray(feld)}, n, o, versatz=0.02 * pitch, kontur=flaeche, pitch=pitch)
        if cap is None or not cap.n_cells or anz not in cap.point_data:
            sp[schl] = (None, None)
            return sp[schl]
        from src.fenster.praezise import NIE_NEGATIV
        if str(c["name"]).startswith(NIE_NEGATIV):                    # wie an der Fläche (XS1, N97): nie unter 0
            w_ = np.asarray(cap.point_data[anz], dtype=np.float64)
            cap.point_data[anz] = np.where(w_ < 0.0, 0.0, w_)
        cap.set_active_scalars(anz, preference="point")
        cap.point_data.active_normals = np.tile(-n / max(float(np.linalg.norm(n)), 1e-300), (cap.n_points, 1))
        if len(sp) > 400:                                            # Speicher begrenzen (Ebene oft verschoben)
            for k_ in [k_ for k_ in sp if k_ != "_c"][:200]:
                del sp[k_]
        sp[schl] = (cap, quelle)
        return sp[schl]

    def _si_deckel_zeigen(self, w, b):
        """Schnittfläche des Bildes b im 3D-Bild zeigen (eigener Bildteil, gleiche Farbtabelle und Skala wie die Fläche).
        Rückgabe: Quelle („gerechnet“/„interp“) oder None (keine Schnittfläche)."""
        akt = getattr(self, "_si_akt", None)
        try:
            cap, quelle = self._si_deckel(w["c"], b, flaeche=w.get("spiel"))
        except Exception as e_:                                      # noqa: BLE001 – Anzeigehilfe, Bild bleibt
            print(f"Schnittfläche der Stellung nicht möglich: {e_}")
            cap, quelle = None, None
        if cap is None:
            if akt is not None:
                akt.SetVisibility(False)
            self._si_deckel_mesh = None
            return None
        if akt is None:
            kw = dict(getattr(self, "mesh_kwargs", {}) or {})
            for k_ in ("annotations", "clim", "scalars"):
                kw.pop(k_, None)
            kw.update(smooth_shading=False, show_scalar_bar=False, reset_camera=False)
            akt = self._si_akt = self.plotter.add_mesh(cap, scalars=w["c"]["anz"], name="si_schnittflaeche", **kw)
        else:
            akt.mapper.SetInputData(cap)
        akt.mapper.lookup_table = w["mapper"].lookup_table
        akt.mapper.scalar_range = tuple(w["mapper"].scalar_range)
        akt.SetVisibility(self.tabs.currentIndex() == 1)
        self._si_deckel_mesh = cap
        return quelle

    def _si_deckel_weg(self):
        akt = getattr(self, "_si_akt", None)
        self._si_akt = None
        self._si_deckel_mesh = None
        if akt is not None:
            try:
                self.plotter.remove_actor(akt, render=False)
            except Exception:                                        # noqa: BLE001 – schon entfernt
                pass

    def _si_schnitt_geaendert(self):
        """Schnitt ein/aus oder Ebene verschoben, während eine Stellung im Bild steht oder abgespielt wird: der Schnitt des
        Endbilds hat dabei die Eingabe des Mappers ersetzt – Stellung bzw. Wiedergabe mit der neuen Ebene neu zeigen."""
        w = getattr(self, "_wg", None)
        if w is not None and w.get("spiel") is not None:              # Abspielen läuft
            schnitt = bool(self.clip_action_btn.isChecked())
            w["mapper"].SetInputData(w["spiel"])
            if schnitt and w["mapper"].GetNumberOfClippingPlanes() == 0:
                w["mapper"].AddClippingPlane(self.clip_plane)
                w["ebene_neu"] = True
            cap = getattr(self, "slice_clip_actor", None)
            if cap is not None:
                cap.SetVisibility(False)
            w["schnitt"] = schnitt
            if not schnitt:
                self._si_deckel_weg()
            return
        if self._st_intern or getattr(self, "_wg_voll", None) is None:
            return
        voll = self._wg_voll()
        if voll is None:
            self._si_deckel_weg()
            return
        folge = self._st_folge0(voll)
        pos = self.stellung_slider.value()
        if 0 <= pos < len(folge) and folge[pos]["art"] != "voll" and self.stellung_slider.isVisibleTo(self.abspiel_fenster):
            self._st_w = None                                        # die Anzeige wurde vom Schnitt neu aufgebaut
            self._si_deckel_weg()
            self._st_slider_geaendert(pos)
        elif not self.clip_action_btn.isChecked():
            self._si_deckel_weg()

    # ------------------------------------------------------------------ SI1: Messpunkte im Inneren
    def _si_bild_aktiv(self):
        """Wiedergabe-Zustand, wenn eine Stellung/ein Zwischenbild im Bild steht oder abgespielt wird, sonst None."""
        w = self._st_aktiv()
        if w is None:
            w = getattr(self, "_wg", None)
            if not w or w.get("spiel") is None or w.get("b") is None:
                return None
        return w if w.get("b") is not None else None

    def _si_end_volumen(self):
        """(Gerüst, Verschiebung) des angezeigten Lastschritts (Volumennetz), zwischengespeichert je Netz."""
        from src.postprocessing import schnitt_innen as SI
        solid = getattr(self, "solid_result_mesh", None)
        if solid is None or "Verschiebung" not in solid.point_data:
            return None
        f = float(getattr(self, "_deform_factor", 0.0))
        sp = getattr(self, "_si_end", None)
        if sp is None or sp[0] is not solid or sp[1] != f:
            u = np.asarray(solid.point_data["Verschiebung"], dtype=np.float64)
            sp = self._si_end = (solid, f, SI.geruest(solid, u, f), u)
        return sp[2], sp[3]

    def _si_schnitt_wert(self, punkt, d_flaeche):
        """Wert der Schnittfläche an `punkt`, wenn der Klick auf ihr liegt (Ebene, innerhalb der Fläche), sonst None. In
        einer Stellung die Schnittfläche des Bildes, sonst die des Endbilds. Einheit wie die Farbe (Anzeigeeinheit)."""
        if not self.clip_action_btn.isChecked():
            return None
        cap = getattr(self, "_si_deckel_mesh", None) if self._si_bild_aktiv() is not None else getattr(self, "_section_cap_mesh", None)
        anz = UN.feld_anzeigename(getattr(self, "active_scalar", None) or "")
        if cap is None or not cap.n_points or anz not in cap.point_data:
            return None
        p = np.asarray(punkt, dtype=np.float64)
        n = np.array(self.clip_plane.GetNormal(), dtype=np.float64)
        n = n / max(float(np.linalg.norm(n)), 1e-300)
        o = np.array(self.clip_plane.GetOrigin(), dtype=np.float64)
        h = float(getattr(self, "pitch", 1.0) or 1.0)
        if abs(float((p - o) @ n)) > 0.1 * h:                      # nicht in der Ebene: Außenhaut
            return None
        X = np.asarray(cap.points, dtype=np.float64)
        d = np.linalg.norm(X - p, axis=1)
        i = int(np.argmin(d))
        if float(d[i]) > 2.0 * h:
            return None
        try:                                                        # in der Zelle interpolieren (wie die Farbe)
            q = pv.PolyData(p.reshape(1, 3)).sample(cap, tolerance=0.05 * h)
            if bool(np.asarray(q.point_data["vtkValidPointMask"])[0]):
                v = float(np.asarray(q.point_data[anz])[0])
                if np.isfinite(v):
                    return v
        except Exception:                                           # noqa: BLE001 – dann nächster Punkt
            pass
        v = float(np.asarray(cap.point_data[anz])[i])
        return v if np.isfinite(v) else None

    def _si_materialpunkt(self, punkt):
        """Unverformte Lage eines Punkts im Inneren (auf der Schnittfläche) – aus dem Volumen des angezeigten Bildes."""
        from src.postprocessing import schnitt_innen as SI
        f = float(getattr(self, "_deform_factor", 0.0))
        # die gezeigte Schnittfläche liegt um 0,02 Voxel zum Betrachter versetzt (Flimmern) – der Materialpunkt liegt IN der Ebene
        n = np.array(self.clip_plane.GetNormal(), dtype=np.float64)
        n = n / max(float(np.linalg.norm(n)), 1e-300)
        o = np.array(self.clip_plane.GetOrigin(), dtype=np.float64)
        punkt = np.asarray(punkt, dtype=np.float64)
        punkt = punkt - float((punkt - o) @ n) * n
        w = self._si_bild_aktiv()
        x0 = None
        if w is not None and w["c"].get("vol") is not None:
            r = self._si_volumen_bild(w["c"], w["b"])
            if r is not None:
                x0 = SI.materialpunkt(w["c"]["vol"]["ger"], r[1], float(self.scale_spinbox.value()), punkt)
        else:
            ev = self._si_end_volumen()
            if ev is not None:
                x0 = SI.materialpunkt(ev[0], ev[1], f, punkt)
        return x0 if x0 is not None else self._undeformed_point(punkt)

    def _si_innenwerte(self, c, b, punkte):
        """(Werte (n,), Verschiebungen (n, 3)) an den Materialpunkten `punkte` (unverformt) im Bild b – Innenwerte aus dem
        Volumen; ohne Wiedergabedaten aus dem angezeigten Lastschritt; NaN außerhalb des Bauteils, (None, None) ohne Daten."""
        from src.postprocessing import schnitt_innen as SI
        P = np.atleast_2d(np.asarray(punkte, dtype=np.float64))
        if c is not None and c.get("vol") is not None and b is not None:
            r = self._si_volumen_bild(c, b)
            if r is None or r[0] is None:
                return None, None
            res = SI.sonde(c["vol"]["ger"], P, {"f": np.asarray(r[0], np.float64), "u": np.asarray(r[1], np.float64)})
        else:
            ev = self._si_end_volumen()
            solid = getattr(self, "solid_result_mesh", None)
            anz = UN.feld_anzeigename(getattr(self, "active_scalar", None) or "")
            if ev is None or solid is None or anz not in solid.point_data:
                return None, None
            res = SI.sonde(ev[0], P, {"f": np.asarray(solid.point_data[anz], np.float64), "u": ev[1]})
        return np.asarray(res["f"], np.float64), res["u"].reshape(-1, 3)

    def _si_innenwert(self, c, b, p0):
        """(Wert, Verschiebung) am Materialpunkt p0 (unverformt) im Bild b; (nan, None), wenn p0 nicht im Bauteil liegt."""
        f_, u_ = self._si_innenwerte(c, b, p0)
        if f_ is None:
            return float("nan"), None
        u = u_[0]
        return float(f_[0]), (u if np.all(np.isfinite(u)) else None)

    def _si_messpunkte_bild(self, w, b):
        """Messpunkte im Bild b der Wiedergabe: Ort am Materialpunkt (Verformung des Bildes) und Wert des Bildes – im Inneren
        aus dem Volumen (gleich der Farbe der Schnittfläche), an der Außenhaut aus der Fläche."""
        eintraege = [e for e in getattr(self, "_mess_eintraege", []) if e.get("punkt") and e["punkt"].get("p0") is not None]
        if not eintraege:
            return
        c = w["c"]
        f = float(self.scale_spinbox.value())
        for e in eintraege:
            pk = e["punkt"]
            p0 = np.asarray(pk["p0"], dtype=np.float64)
            try:
                if pk.get("innen"):
                    wert, u = self._si_innenwert(c, b, p0)
                    if u is None:
                        continue
                    ort = p0 + f * u
                else:
                    sp = w["spiel"]
                    proj = w.get("_proj")
                    if proj is None:
                        from src.postprocessing.surface_path import SurfaceProjector, _triangles
                        tri = _triangles(sp)
                        proj = w["_proj"] = (tri, SurfaceProjector(np.asarray(c["base"], dtype=np.float64), tri))
                    _, cell, bary = proj[1].project(p0)
                    t3 = proj[0][cell[0]]
                    ort = bary[0] @ np.asarray(sp.points, dtype=np.float64)[t3]
                    wert = float(bary[0] @ np.asarray(sp.point_data[c["anz"]], dtype=np.float64)[t3])
            except Exception as e_:                                  # noqa: BLE001 – Messpunkt bleibt stehen
                print(f"Messpunkt im Bild nicht nachgeführt: {e_}")
                continue
            self._si_messpunkt_setzen(e, ort, f"{wert:.2f}" if np.isfinite(wert) else "–")

    def _si_messpunkt_setzen(self, e, ort, text):
        self._mp_aktoren_ersetzen(e, ort, text)
        e["punkt"]["text_bild"] = text

    def _si_messpunkte_zurueck(self):
        """Nach der Wiedergabe: Messpunkte wieder mit dem Wert und Ort des Lastschritts."""
        for e in getattr(self, "_mess_eintraege", []):
            pk = e.get("punkt")
            if pk and pk.pop("text_bild", None) is not None:
                pk["ort"] = None
        if hasattr(self, "_messpunkte_nachfuehren"):
            self._messpunkte_nachfuehren()

    # ------------------------------------------------------------------ Abspielen
    def _wg_beginn(self, c):
        """Zeichenobjekte für das Abspielen vorbereiten: Kopie der Ergebnisfläche im Mapper des Ergebnisses (die
        Anzeigedaten und ihr Zwischenspeicher bleiben unberührt), Markierungen weg."""
        act = self.actors["results"][0]
        mapper = act.mapper
        # GetInput() ist nach dem Wechsel zwischen Schritten leer (Pipeline noch nicht ausgeführt, 0 Punkte): die Daten des Mappers
        # stehen in `dataset`
        orig = mapper.dataset if getattr(mapper, "dataset", None) is not None and mapper.dataset.n_points else mapper.GetInput()
        # AN1 (N104): mit eingeschaltetem Schnitt steht im Mapper (CAD-Ansicht) die in der unverformten Lage geschnittene Fläche –
        # ihre Punkte passen nicht zu den Grundpunkten der Wiedergabe, und der Schnitt ginge in jedem Bild verloren. Darum die
        # volle Ergebnisfläche kopieren und mit der Schnittebene im Mapper schneiden (wie in der Voxel-/Exact-Ansicht).
        schnitt = bool(getattr(self, "clip_action_btn", None) is not None and self.clip_action_btn.isChecked())
        voll_fl = getattr(self, "result_surface", None)
        if schnitt and voll_fl is not None and voll_fl.n_points == len(c["base"]):
            quelle = voll_fl
        else:
            schnitt, quelle = False, orig
        spiel = pv.wrap(quelle).copy(deep=True)
        w = {"c": c, "act": act, "mapper": mapper, "orig": orig, "spiel": spiel,
             "bereich_alt": tuple(mapper.scalar_range), "sichtbar_alt": bool(act.GetVisibility()), "pos": 0,
             "ebene_neu": False, "schnitt": schnitt}
        self._si_deckel_weg()                        # SI1: Schnittfläche gehört zum Bild, nicht zum vorigen Zustand
        mapper.SetInputData(spiel)
        if schnitt and mapper.GetNumberOfClippingPlanes() == 0:
            mapper.AddClippingPlane(self.clip_plane)
            w["ebene_neu"] = True
        act.SetVisibility(True)
        # Markierungen gehören zum vollen Ergebnis (Lage, Werte) und bleiben in Stellungen/Zwischenbildern stehen: ausblenden
        # (Warnmarken, Min/Max, Hauptspannungen, Explosion, Netzlinien), `_wg_ende` stellt sie wieder her
        w["verdeckt"] = [(a, bool(a.GetVisibility())) for a in (
            self.actors.get("minmax", []) + self.actors.get("principal", []) + self.actors.get("explode", [])
            + self.actors.get("netzkanten", []) + self.actors.get("warnings", [])
            + ([self.slice_clip_actor] if getattr(self, "slice_clip_actor", None) is not None else []))]   # AN1: Deckel bliebe im Endzustand stehen
        for a, _ in w["verdeckt"]:
            a.SetVisibility(False)
        try:                                     # ST1: „kein Kontakt wirksam“ gilt für den vollen Lastschritt, nicht für Stellungen
            from src.fenster.ergebnis import KONTAKT_UNWIRKSAM_TEXT
            self.plotter.remove_actor(KONTAKT_UNWIRKSAM_TEXT, render=False)
        except Exception:                                            # noqa: BLE001 – Text war nicht da
            pass
        w["skalen_titel"] = []
        for bar in getattr(self.plotter, "scalar_bars", {}).values():
            try:
                t_ = bar.GetTitle()
                if t_ == "kein Kontakt wirksam":
                    w["skalen_titel"].append((bar, t_))
                    bar.SetTitle(c["anz"])
            except Exception:                                        # noqa: BLE001
                pass
        b_ = self._wg_bereich_von(c)
        if self.use_custom_clim.isChecked():         # AB1 (N114): die manuelle Skala bleibt, auch bei jedem neuen Start
            mapper.scalar_range = (self.clim_min.value(), self.clim_max.value())
        elif b_ is not None:
            mapper.scalar_range = b_
            self._sync_clim_fields(b_)               # AN1 (N111): „Manuelle Skala“ startet mit den Grenzen, die man sieht
        self._wg_teile_neu(w)
        return w

    def _wg_teile_neu(self, w):
        """EX6 (N198): Explosion und ausgeblendete Körper auch in Stellungen und beim Abspielen. Vorher zeigte eine Stellung die
        zusammengesetzte Fläche ohne Versatz (die Explosionskopien des Lastschritts waren verdeckt), und wurde die Explosion in
        einer Stellung eingeschaltet, blieben ihre Kopien beim Weiterblättern auf dieser Stellung stehen. Jetzt je Bauteil eine
        Kopie der Wiedergabefläche mit Versatz; `_wg_bild` überträgt Farbe und Punkte jedes Bildes (`_wg_teile_bild`)."""
        for a, _sub, _ids in w.pop("teile", []):
            self.plotter.remove_actor(a, render=False)
        sp = w["spiel"]
        on = self._exploding()
        aus = self._koerper_aus() if len(self.cad_parts) > 1 else set()
        anz = w["c"]["anz"]
        if not (on or aus) or "_part" not in sp.point_data or anz not in sp.point_data:
            return
        off = self._explode_offsets() if on else None
        part = np.rint(np.asarray(sp.point_data["_part"])).astype(np.int64)
        m = sp.copy(deep=False)                      # nur das angezeigte Feld mitnehmen (SP2: Speicher)
        for fn in list(m.point_data.keys()):
            if fn != anz:
                m.point_data.remove(fn)
        for fn in list(m.cell_data.keys()):
            m.cell_data.remove(fn)
        teile = []
        show = self.tabs.currentIndex() == 1
        for p in np.unique(part):
            if p < 0 or int(p) in aus or (on and p >= len(off)):
                continue
            sub = m.extract_points(part == p, adjacent_cells=False)
            if sub.n_cells == 0:
                continue
            ids = np.asarray(sub.point_data["vtkOriginalPointIds"], dtype=np.int64)
            a = self.plotter.add_mesh(sub, scalars=anz, show_scalar_bar=False, pickable=False, reset_camera=False,
                                      interpolate_before_map=True, render=False)
            a.mapper.SetLookupTable(w["mapper"].GetLookupTable())      # gleiche Farben, Grenzfelder, NaN-Farbe
            a.mapper.SetScalarRange(*w["mapper"].scalar_range)
            a.SetPosition(*(off[p] if on else (0.0, 0.0, 0.0)))
            a.SetVisibility(show)
            teile.append((a, sub, ids))
        if teile:
            w["teile"] = teile
            w["act"].SetVisibility(False)

    def _wg_teile_bild(self, w):
        """EX6: Farbe, Punkte und Skala des aktuellen Bildes auf die Bauteilkopien (Explosion) übertragen."""
        sp = w["spiel"]
        anz = w["c"]["anz"]
        s = np.asarray(sp.point_data[anz])
        P = np.asarray(sp.points)
        for a, sub, ids in w.get("teile", []):
            sub.point_data[anz] = s[ids]
            sub.set_active_scalars(anz, preference="point")
            sub.points = P[ids]
            a.mapper.SetScalarRange(*w["mapper"].scalar_range)

    @staticmethod
    def _wg_bereich_von(c):
        """Farbbereich einer Wiedergabe (alle Bilder gemeinsam) oder None; AN1 (N106): Von-Mises u. a. nie unter 0."""
        if c is None or c.get("bereich") is None:
            return None
        lo, hi = c["bereich"]
        from src.fenster.praezise import NIE_NEGATIV
        if lo < 0.0 and str(c["name"]).startswith(NIE_NEGATIV):
            lo = 0.0
        return (lo, max(hi, lo))

    def _wg_bereich(self):
        """AN1 (N107/N111): Farbbereich der gerade laufenden oder stehenden Wiedergabe (Stellung im Bild, Abspielen), sonst None.
        Die automatische Skala gilt dann für alle Bilder – nicht der Bereich des einen Bildes."""
        w = self._st_aktiv() or getattr(self, "_wg", None)
        if not w or w.get("c") is None:
            return None
        return self._wg_bereich_von(w["c"])

    def _wg_stellung(self, c, b, nur=None):
        """Skalar (Anzeigeeinheit) und Verschiebung einer Stellung an den Punkten der Ergebnisfläche. Verformung gerechnet;
        Verschiebungsgrößen exakt aus u, andere Größen linear zwischen dem vorigen und diesem Lastschritt (Anteil des Teilschritts).
        MP1 (N121): `nur` = Indizes der Flächenpunkte, an denen gebraucht wird (Messreihe der Punkte); bei den gerechneten Stellungen
        (Quelle „u“/„vm“) sind die Rückgabefelder dann nur so lang wie `nur`, sonst unverändert (volle Länge)."""
        e, k = b["e"], b["k"]
        if c.get("exact") is not None and e.get("exact_inkr") is not None:   # XS1 (N96): gerechnetes Exact-Inkrement
            s, u = c["exact"].get(int(e["exact_inkr"]), (None, None))
            if u is not None and s is not None:
                return s, u, "exact"
            if u is None:
                u = c["daten"][k - 1][1] * float(e["anteil"])
            s1 = c["daten"][k - 1][0]
            s0 = c["daten"][k - 2][0] if k >= 2 else (np.zeros_like(s1) if c["null_start"] else s1)
            a = float(e["anteil"])
            return (s0 if a < 0.5 else s1) if c["diskret"] else (1.0 - a) * s0 + a * s1, u, "interp"
        un = e["u"]
        gew = c["gew"] if nur is None else (c["gew"][0][nur], c["gew"][1][nur])
        u = ST.auf_punkte(gew, un)
        if c["fn"] is not None:
            return ST.auf_punkte(gew, c["fn"](un)) * c["faktor"], u, "u"
        if c.get("vm_feld"):                                          # SI1: Spannungs-/Dehnungsgrößen der Stellung (gerechnet)
            werte = ST.stellung_feld(e, c["name"], c.get("werkstoff"), c.get("R"))
            if werte is not None:
                return ST.auf_punkte(gew, werte) * c["faktor"], u, "vm"
        if c.get("kvorb") is not None and e.get("kontakt") is not None:     # ST1 (N92): Kontakt dieser Stellung
            v = ST.kontakt_auf_punkte(c["kvorb"], e, c["name"])
            return (v if c["diskret"] else v * c["faktor"]), u, "kontakt"
        s1 = c["daten"][k - 1][0]
        s0 = c["daten"][k - 2][0] if k >= 2 else (np.zeros_like(s1) if c["null_start"] else s1)
        a = float(e["anteil"])
        return (s0 if a < 0.5 else s1) if c["diskret"] else (1.0 - a) * s0 + a * s1, u, "interp"

    def _wg_bild(self, w, b, render=True):
        """Bild b der Wiedergabe (`ST.wiedergabefolge`): Lastschritt, gerechnete Stellung oder interpoliertes Zwischenbild;
        Skalar und Verschiebung auf die Kopie der Ergebnisfläche, Punkte = Grundpunkte + Überhöhung · Verschiebung."""
        c = w["c"]
        n = len(c["daten"])
        if b["art"] == "voll":
            s, u = c["daten"][b["k"] - 1]
        elif b["art"] == "zwischen":
            t = b["t"]
            a, bb = c["daten"][b["k"] - 1], c["daten"][min(b["k"], n - 1)]
            s = (a[0] if t < 0.5 else bb[0]) if c["diskret"] else (1.0 - t) * a[0] + t * bb[0]
            u = (1.0 - t) * a[1] + t * bb[1]
        else:
            s, u, quelle = self._wg_stellung(c, b)
        f = float(self.scale_spinbox.value())
        pd = w["spiel"].point_data
        pd[c["anz"]] = s
        pd["Verschiebung"] = u
        # Der Mapper färbt im Modus „Punktdaten“ nach dem AKTIVEN Feld des Datensatzes; nach der Zuweisung von „Verschiebung“ ist
        # das der Vektor (Betrag) – die Wiedergabe war so seit UA4 nach der Verschiebung statt nach dem gewählten Feld gefärbt
        # (Nutzerhinweis 02.11.: kein Von-Mises im GIF)
        w["spiel"].set_active_scalars(c["anz"], preference="point")
        w["spiel"].points = c["base"] + f * u
        if w.get("teile"):                           # EX6 (N198): Explosion folgt dem Bild
            self._wg_teile_bild(w)
        w["b"] = b
        text = ST.bildtext(b, n)
        if w.get("schnitt"):                         # SI1: Schnittfläche mit den Innenwerten dieses Bildes
            q_ = self._si_deckel_zeigen(w, b)
            if q_ == "interp":
                text += "\nSchnittfläche: interpoliert, nicht gerechnet"
            elif q_ is None and w["c"].get("vol") is None:
                text += "\nSchnittfläche: Innenwerte nicht verfügbar"
        self._si_messpunkte_bild(w, b)               # SI1: Messpunkte mit Ort und Wert dieses Bildes
        if b["art"] == "stellung":                  # Herkunft der Farben nennen
            if quelle == "kontakt":                 # XS1: nur hier gibt es b["e"]["kontakt"] (Rapid)
                text += "\n" + ("Farbe: Kontakt dieses Teilschritts (gerechnet)" if len(b["e"]["kontakt"]["i"]) else
                                "Kein Kontakt wirksam in dieser Stellung (Kontaktdruck 0)")
            else:
                text += "\n" + {"exact": "Farbe: gerechnet (Exact, Zwischenschritt der Rechnung)",
                                "u": "Farbe: aus der gerechneten Verschiebung",
                                "vm": "Farbe: aus der Spannung dieses Teilschritts (gerechnet, ungeglättet)",
                                "interp": "Farbe: ZWISCHENBILD – zwischen den Lastschritten interpoliert, NICHT gerechnet"}[quelle]
        self.plotter.add_text(text, position="upper_left", font_size=11, name="wiedergabe_text", render=False,
                              color="black" if getattr(self, "_bg_is_white", False) else "white")
        if render:
            self.plotter.render()

    def _wg_ende(self, w, k_ziel):
        """Abspielen beenden: Originaldaten zurück, danach Schritt k_ziel vollständig anzeigen."""
        for a, _sub, _ids in w.pop("teile", []):                     # EX6: Bauteilkopien der Explosion
            self.plotter.remove_actor(a, render=False)
        w["mapper"].SetInputData(w["orig"])
        self._si_deckel_weg()                                        # SI1
        self._si_messpunkte_zurueck()
        if w.get("ebene_neu"):
            try:
                w["mapper"].RemoveClippingPlane(self.clip_plane)
            except Exception:                                        # noqa: BLE001
                pass
        if self.use_custom_clim.isChecked():                         # AB1 (N114): manuelle Skala nie durch die alte automatische ersetzen
            w["mapper"].scalar_range = (self.clim_min.value(), self.clim_max.value())
        else:
            w["mapper"].scalar_range = w["bereich_alt"]
        self._sync_clim_fields(w["bereich_alt"])                   # AN1 (N111): Felder zeigen wieder den Bereich des Bildes
        for bar, t_ in w.get("skalen_titel", []):
            try:
                bar.SetTitle(t_)
            except Exception:                                        # noqa: BLE001
                pass
        w["act"].SetVisibility(w["sichtbar_alt"])
        for a, sicht in w.get("verdeckt", []):
            try:
                a.SetVisibility(sicht)
            except Exception:                                        # noqa: BLE001 – Actor inzwischen entfernt
                pass
        try:
            self.plotter.remove_actor("wiedergabe_text", render=False)
        except Exception:                                            # noqa: BLE001 – Text schon weg
            pass
        k0 = w.get("k0")
        if k0 is not None:
            self.schritt_combo.blockSignals(True)
            self.schritt_combo.setCurrentIndex(k0 - 1)
            self.schritt_combo.blockSignals(False)
        if k_ziel is not None and k0 is not None and k_ziel != k0:
            self._wg_zeige(k_ziel)
        else:
            self._update_minmax()
            if hasattr(self, "_kontakt_unwirksam_pruefen"):
                self._kontakt_unwirksam_pruefen()                     # ST1: Hinweis des Lastschritts wieder zeigen
        self._schritt_abspiel_sync()

    def _wg_folge_bauen(self, c, mit_zwischen, z):
        """Bilder der Wiedergabe (Lastschritte, Stellungen, wo nötig Zwischenbilder) für den angezeigten Lastfall."""
        voll = self._wg_voll()
        return ST.wiedergabefolge(voll, z if mit_zwischen else 0, n=c["n"], stellungen=c.get("gew") is not None,
                                  nur_gerechnet=None if mit_zwischen else c.get("name"))

    @staticmethod
    def _wg_index(folge, b):
        """Index des Bildes b (aus der Reglerfolge) in der Abspielfolge; eine dort fehlende Stellung → ihr Lastschritt."""
        for i, x in enumerate(folge):
            if x["art"] == b["art"] and x["k"] == b["k"] and (b["art"] == "voll" or x.get("e") is b.get("e")):
                return i
        return next((i for i, x in enumerate(folge) if x["art"] == "voll" and x["k"] == b["k"]), None)

    def _on_schritt_abspielen(self, an):
        t = self._schritt_timer
        af = getattr(self, "abspiel_fenster", None)
        if an:
            # ST1 (N95): Abspielfenster öffnen; abgespielt wird ab dem angezeigten Bild (Regler) im eingestellten Bereich
            voll = self._wg_voll()
            folge0 = self._st_folge0(voll) if voll is not None else []
            pos0 = int(self.stellung_slider.value()) if len(folge0) > 1 else None
            self._wg_pausiert = False
            if af is not None and not af.isVisible():
                if getattr(self, "plotter", None) is not None:
                    af.ansicht = self.plotter
                af.zeigen()
            self._st_beenden()
            n = self._schritt_anzahl()
            k0 = self.schritt_combo.currentIndex() + 1
            c = self._wg_erfassen() if self.actors.get("results") else None
            if c is None:                                            # Rückfall: Schritt für Schritt vollständig anzeigen
                self._wg = {"voll": True}
                if self.zwischenbilder_check.isChecked():          # U121: ehrlich sagen, warum keine Zwischenbilder kommen
                    self.statusBar().showMessage("Zwischenbilder hier nicht möglich (die Ergebnisfläche ändert sich zwischen "
                                                 "den Schritten) – die Lastschritte werden einzeln gezeigt.")
                t.setInterval(int(SCHRITT_MS / self._wg_tempo()))
            else:
                if self.schritt_combo.currentIndex() >= n - 1:
                    k0 = n
                folge = self._wg_folge_bauen(c, self.zwischenbilder_check.isChecked(), ZWISCHENBILDER)
                z = ZWISCHENBILDER if any(x["art"] != "voll" for x in folge) else 1
                w = self._wg_beginn(c)
                anfang, ende, ende0 = 0, len(folge) - 1, None
                start = next((i for i, x in enumerate(folge) if x["art"] == "voll" and x["k"] == k0), 0)
                start = 0 if k0 >= n else start
                if len(folge0) > 1 and af is not None:
                    a0, b0 = af.bereich()
                    a0, b0 = max(0, min(a0, len(folge0) - 1)), max(0, min(b0, len(folge0) - 1))
                    ia, ib = self._wg_index(folge, folge0[a0]), self._wg_index(folge, folge0[b0])
                    anfang = ia if ia is not None else 0
                    ende = ib if ib is not None else len(folge) - 1
                    ende = max(ende, anfang)
                    ende0 = b0
                    start = anfang                                    # am Ende des Bereichs: von vorn
                    if pos0 is not None and a0 <= pos0 < b0:
                        ip = self._wg_index(folge, folge0[pos0])
                        start = ip if ip is not None and anfang <= ip <= ende else anfang
                w.update(folge=folge, z=z, k0=self.schritt_combo.currentIndex() + 1, n=n, pos=start, anfang=anfang,
                         ende=ende, ende0=ende0)
                self._wg = w
                t.setInterval(self._wg_intervall(z))
            self.schritt_abspiel_btn.setText("■ Anhalten")
            self._wg_anim_knopf(True)
            if af is not None:
                af.spiel_zustand("laeuft")
            if c is None and self.schritt_combo.currentIndex() >= n - 1:
                self.schritt_combo.setCurrentIndex(0)
            t.start()
        else:
            t.stop()
            self._wg_pausiert = False
            self.schritt_abspiel_btn.setText("▶ Schritte abspielen")
            self._wg_anim_knopf(False)
            if af is not None:
                af.spiel_zustand("aus")
            w, self._wg = getattr(self, "_wg", None), None
            if w is not None and not w.get("voll"):
                n = w["n"]
                ende = w.get("ende", len(w["folge"]) - 1)
                b = w["folge"][max(0, min(w["pos"] - 1, ende))]
                if b["art"] == "voll":
                    k = b["k"]
                elif b["art"] == "stellung":
                    k = b["k"] if b["e"]["anteil"] >= 0.5 else max(1, b["k"] - 1)
                else:
                    k = min(n, b["k"] + (1 if b["t"] >= 0.5 else 0))
                self._wg_ende(w, k)

    def _wg_spiel_pause(self):
        """ST1 (N95): Knopf im Abspielfenster – Abspielen starten, anhalten (Pause: das Bild bleibt stehen) oder weiter."""
        af = self.abspiel_fenster
        if not self.schritt_abspiel_btn.isChecked():
            self.schritt_abspiel_btn.setChecked(True)
            return
        t = self._schritt_timer
        if t.isActive():
            t.stop()
            self._wg_pausiert = True
            af.spiel_zustand("pause")
        else:
            self._wg_pausiert = False
            af.spiel_zustand("laeuft")
            t.start()

    def _zwischenbilder_geaendert(self, *_):
        """ST1 (N86): Schalter „Zwischenbilder“ ändert, welche Bilder es gibt – Abspielen beenden, Regler neu aufbauen."""
        if self.schritt_abspiel_btn.isChecked():
            self.schritt_abspiel_btn.setChecked(False)
        self._st_beenden()
        self._st_folgen = {}
        self._schritt_abspiel_sync()

    def _feld_gewechselt(self):
        """ST1: andere Ergebnisgröße – ohne „Zwischenbilder“ hängt die Zahl der Bilder von der Größe ab (gerechnete Stellungen)."""
        if not self._st_intern and hasattr(self, "schritt_combo"):
            if self.use_custom_clim.isChecked() and self._clim_gemerkt_setzen():     # AB1 (N115): Grenzen der neuen Größe
                self.update_clim_only()
            try:
                self._schritt_abspiel_sync()
            except Exception as e:                                   # noqa: BLE001 – Anzeigehilfe
                print(f"Regler nicht nachgeführt: {e}")

    def _wg_intervall(self, z):
        return max(30, int(SCHRITT_MS / self._wg_tempo() / max(1, z)))

    def _wg_tempo_geaendert(self, *_):
        w = getattr(self, "_wg", None)
        if w is not None and self._schritt_timer.isActive():
            self._schritt_timer.setInterval(self._wg_intervall(w.get("z", 1)) if not w.get("voll")
                                            else int(SCHRITT_MS / self._wg_tempo()))

    def _schritt_abspiel_tick(self):
        w = getattr(self, "_wg", None)
        n = self._schritt_anzahl()
        if (n <= 1 and not self._wg_mehrere_schritte()) or w is None:
            self.schritt_abspiel_btn.setChecked(False)
            return
        if w.get("voll"):                                           # Rückfall ohne Zwischenbilder
            i = self.schritt_combo.currentIndex() + 1
            if i >= n:
                self.schritt_abspiel_btn.setChecked(False)
                return
            self.schritt_combo.setCurrentIndex(i)
            return
        ende = w.get("ende", len(w["folge"]) - 1)
        if w["pos"] > ende:
            af = getattr(self, "abspiel_fenster", None)
            if af is not None and af.schleife.isChecked() and ende > w.get("anfang", 0):
                w["pos"] = w.get("anfang", 0)                          # ST1 (N95): Endlosschleife – wieder von vorn
            else:
                # am Ende anhalten: das letzte Bild des Bereichs bleibt stehen (eine Stellung über den Regler)
                ende0 = w.get("ende0")
                self.schritt_abspiel_btn.setChecked(False)
                voll = self._wg_voll()
                folge0 = self._st_folge0(voll) if voll is not None else []
                if ende0 is not None and 0 <= ende0 < len(folge0) and folge0[ende0]["art"] == "stellung":
                    self.stellung_slider.setValue(ende0)
                return
        b = w["folge"][w["pos"]]
        self._wg_bild(w, b)
        w["pos"] += 1
        self._st_intern = True
        try:
            if b["art"] == "voll" and self.schritt_combo.currentIndex() != b["k"] - 1:
                self.schritt_combo.blockSignals(True)
                self.schritt_combo.setCurrentIndex(b["k"] - 1)
                self.schritt_combo.blockSignals(False)
            voll = self._wg_voll()
            folge0 = self._st_folge0(voll) if voll is not None else []
            if b["art"] != "zwischen" and len(folge0) > 1:
                pos = self._st_position(folge0, b)
                if pos is not None:
                    self.stellung_slider.setValue(pos)
                    self._st_info(folge0, pos)
            af = getattr(self, "abspiel_fenster", None)
            if af is not None and b["art"] == "zwischen":
                af.bild_text.setText(ST.bildtext(b, n) + " – nicht gerechnet")
            if len(folge0) > 1:                                      # AB1 (N127): Pfeile nach Stellung, nicht nach Lastschritt
                p = self.stellung_slider.value()
                self.schritt_zurueck_btn.setEnabled(p > 0)
                self.schritt_vor_btn.setEnabled(p < len(folge0) - 1)
            else:
                k = b["k"] - 1 if b["art"] == "voll" else self.schritt_combo.currentIndex()
                self.schritt_zurueck_btn.setEnabled(k > 0)
                self.schritt_vor_btn.setEnabled(k < n - 1)
        finally:
            self._st_intern = False

    # ------------------------------------------------------------------ GIF-Aufnahme
    def gif_aufnehmen(self, pfad=None, bild_fn=None):
        """Aufnahme als GIF: bei mehreren Lastschritten oder gerechneten Stellungen alle Bilder der Wiedergabe in echter
        Verformung mit der eingestellten Überhöhung (Stellungen und Lastschritte, mit Zwischenbildern, wenn eingeschaltet),
        sonst eine Schwingung der Verformung. `pfad` None → Dateidialog; `bild_fn` liefert ein Bild (RGB-Feld), Standard:
        3D-Ansicht. Rückgabe: Pfad oder None."""
        if not self.actors.get("results") or getattr(self, "result_surface", None) is None:
            self.statusBar().showMessage("Aufnahme: kein Ergebnis angezeigt.")
            return None
        mehrere = self._wg_mehrere_schritte()
        if pfad is None:
            vorschlag = os.path.splitext(self.project_file or "ergebnis")[0] + ("_schritte.gif" if mehrere else "_animation.gif")
            pfad, _ = QFileDialog.getSaveFileName(self, "Aufnahme als GIF speichern", vorschlag, "GIF (*.gif)")
            if not pfad:
                return None
        if not str(pfad).lower().endswith(".gif"):
            pfad = str(pfad) + ".gif"
        bild = bild_fn or (lambda: self.plotter.screenshot(return_img=True))
        if self.schritt_abspiel_btn.isChecked():
            self.schritt_abspiel_btn.setChecked(False)
        if self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)
        self._st_beenden()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            bilder, dauern = (self._gif_schritte(bild) if mehrere else (None, None))
            if bilder is None:
                bilder, dauern = self._gif_animation(bild)
            n, groesse = self._gif_schreiben(pfad, bilder, dauern)
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"GIF gespeichert: {pfad} ({n} Bilder, {groesse / 1e6:.1f} MB)".replace(".", ","))
        return pfad

    @staticmethod
    def _gif_ausduennen(folge, maximal=GIF_MAX_BILDER):
        """Mehr als `maximal` Bilder: alle Lastschritte behalten, die anderen Bilder gleichmäßig ausdünnen."""
        if len(folge) <= maximal:
            return folge
        andere = [i for i, b in enumerate(folge) if b["art"] != "voll"]
        frei = max(0, maximal - (len(folge) - len(andere)))
        keep = set(np.unique(np.round(np.linspace(0, len(andere) - 1, frei)).astype(int))) if frei and andere else set()
        waehlen = {andere[j] for j in keep}
        return [b for i, b in enumerate(folge) if b["art"] == "voll" or i in waehlen]

    def _gif_schritte(self, bild):
        """Bilder aller Lastschritte und Stellungen (mit Zwischenbildern); (None, None), wenn die Fläche nicht gemeinsam ist."""
        c = self._wg_erfassen()
        if c is None:
            return None, None
        n = c["n"]
        mit = self.zwischenbilder_check.isChecked()
        folge = self._gif_ausduennen(self._wg_folge_bauen(c, mit, GIF_ZWISCHENBILDER))
        k0 = self.schritt_combo.currentIndex() + 1
        w = self._wg_beginn(c)
        w["k0"] = k0
        bilder, dauern = [], []
        schritt_ms = int(SCHRITT_MS / self._wg_tempo())
        mit_st = any(b["art"] == "stellung" for b in folge)
        kurz = max(40, int(schritt_ms / (GIF_ZWISCHENBILDER if (mit or mit_st) else 1)))
        try:
            for b in folge:
                self._wg_bild(w, b, render=False)
                self.plotter.render()
                bilder.append(np.array(bild()))
                dauern.append(2 * kurz if (b["art"] == "voll" and mit_st) else kurz)
            dauern[-1] += 1500                                      # letztes Bild bleibt kurz stehen
        finally:
            self._wg_ende(w, k0)
        return bilder, dauern

    def _gif_animation(self, bild):
        """Eine Schwingung der Verformung (0 → Skalierung → 0) wie der Knopf „Verformung animieren“."""
        f0 = float(self.scale_spinbox.value())
        for a in self.actors.get("minmax", []) + self.actors.get("principal", []):
            a.SetVisibility(False)
        bilder = []
        try:
            for k in range(GIF_ANIMATION_BILDER):
                f = f0 * 0.5 * (1.0 - math.cos(2.0 * math.pi * k / GIF_ANIMATION_BILDER))
                self._set_deformation_factor(f, normals=False)
                self.plotter.render()
                bilder.append(np.array(bild()))
        finally:
            self._set_deformation_factor(f0)
            self._refresh_result_overlays()
            self.plotter.render()
        return bilder, [int(1000 * self.ANIM_PERIOD_S / GIF_ANIMATION_BILDER)] * len(bilder)

    @staticmethod
    def _gif_schreiben(pfad, bilder, dauern):
        """GIF schreiben (Pillow, adaptive 256-Farben-Palette je Bild); Bilder über GIF_BREITE werden verkleinert."""
        from PIL import Image
        bs = []
        for a in bilder:
            im = Image.fromarray(np.asarray(a)[:, :, :3].astype(np.uint8))
            if im.width > GIF_BREITE:
                im = im.resize((GIF_BREITE, max(1, round(im.height * GIF_BREITE / im.width))), Image.LANCZOS)
            bs.append(im.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
        bs[0].save(pfad, save_all=True, append_images=bs[1:], duration=list(dauern), loop=0, optimize=False)
        return len(bs), os.path.getsize(pfad)

    # ------------------------------------------------------------------ Netzlinien
    def _netzlinien_gewuenscht(self):
        b = getattr(self, "edges_btn", None)
        return b is not None and b.isChecked()

    def _netzlinien_aktualisieren(self):
        """Linien des Netzes zeigen oder verbergen. Exact: Kanten der Tet10-Elemente an der Oberfläche (eigenes Objekt, folgt
        der Verformung); Rapid: Kanten der Darstellungsfläche (Voxelhülle, bei „Ergebnis auf CAD-Oberfläche“ die Dreiecke
        der CAD-Fläche, nicht das Rechennetz). Bei Explosion und ausgeblendeten Körpern ohne Linien."""
        for a in self.actors.pop("netzkanten", []):
            self.plotter.remove_actor(a)
        self._netz_kanten = None
        res = self.actors.get("results")
        an = self._netzlinien_gewuenscht() and bool(res) and self.tabs.currentIndex() == 1
        praez = self._praezise_anzeige_aktiv()
        if res:
            p = res[0].GetProperty()
            p.SetEdgeVisibility(False)                 # UI3: Rapid zeigt das Voxelnetz (eigenes Objekt), nicht die CAD-Dreiecke
            p.SetEdgeColor(0.12, 0.12, 0.12)
            p.SetLineWidth(1.0)
        if not an or self._exploding() or self._koerper_wirksam():
            return
        solid = getattr(self, "solid_result_mesh", None)
        if solid is None:
            return
        if not praez:
            self._voxel_netzlinien(solid)
            return
        if solid.n_cells > NETZ_MAX_ZELLEN:
            self.statusBar().showMessage(f"Netzlinien: {solid.n_cells:,} Elemente sind zu viele für die Anzeige.".replace(",", " "))
            return
        key = (id(solid), solid.n_points, solid.n_cells)
        c = getattr(self, "_netz_kanten_cache", None)
        if c is None or c[0] != key:
            c = self._netz_kanten_cache = (key, self._kanten_aus_netz(solid))
        e = c[1]
        if e is None:
            return
        self._netz_kanten = e
        self._netzlinien_punkte()
        act = self.plotter.add_mesh(e, color="#1c1c1c", line_width=1.0, pickable=False, reset_camera=False,
                                    show_scalar_bar=False)
        self.actors["netzkanten"] = [act]

    def _voxel_netzlinien(self, solid):
        """UI3 (Anwenderwunsch): Netzlinien in der Rapid-Ansicht = Kanten des Voxelnetzes an der Oberfläche (die Zellen, mit
        denen gerechnet wurde), verformt mit der Überhöhung wie das Ergebnis."""
        key = ("voxel", getattr(self, "_result_version", 0), solid.n_points, solid.n_cells)
        c = getattr(self, "_voxel_kanten_cache", None)
        if c is None or c[0] != key:
            try:
                surf = solid.extract_surface(pass_pointid=True)
                ids = np.asarray(surf.point_data["vtkOriginalPointIds"], dtype=np.int64)
                quads = np.asarray(surf.regular_faces) if surf.is_all_triangles is False else None
                if quads is None or quads.ndim != 2:
                    c = (key, None)
                elif len(quads) > 1_500_000:
                    self.statusBar().showMessage("Netzlinien: das Voxelnetz ist zu groß für die Anzeige der Linien.")
                    c = (key, None)
                else:
                    paare = np.concatenate([quads[:, [0, 1]], quads[:, [1, 2]], quads[:, [2, 3]], quads[:, [3, 0]]])
                    paare = np.unique(np.sort(paare, axis=1), axis=0)
                    lin = np.column_stack([np.full(len(paare), 2, dtype=np.int64), paare]).ravel()
                    e = pv.PolyData(np.asarray(surf.points, dtype=np.float64), lines=lin)
                    c = (key, (e, ids))
            except Exception as ex:                    # noqa: BLE001 – Netzlinien sind nur eine Anzeigehilfe
                print(f"Voxel-Netzlinien nicht möglich ({ex})")
                c = (key, None)
            self._voxel_kanten_cache = c
        if c[1] is None:
            return
        e, ids = c[1]
        e.points = np.asarray(solid.points, dtype=np.float64)[ids]          # folgt der Verformung
        act = self.plotter.add_mesh(e, color="#1c1c1c", line_width=1.0, pickable=False, reset_camera=False,
                                    show_scalar_bar=False)
        act.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        self.actors["netzkanten"] = [act]
        self._netz_kanten = None                       # Exact-Aktualisierung der Punkte gilt hier nicht

    @staticmethod
    def _kanten_aus_netz(solid):
        """Linienobjekt der Oberflächenkanten eines Tetraedernetzes (Tet10 oder Tet4): Randflächen = Dreiecke, die nur zu einem
        Element gehören; Linien zwischen den Eckknoten. Die Punkte sind die des Netzes (gleiche Nummern), so folgt das Objekt
        der Verformung mit `e.points = solid.points`. (Die Punktnummern aus `extract_surface` waren nicht verlässlich.)"""
        cd = solid.cells_dict
        tets = None
        for typ in (pv.CellType.QUADRATIC_TETRA, pv.CellType.TETRA):
            if typ in cd:
                tets = np.asarray(cd[typ])[:, :4]
                break
        if tets is None:
            return None
        f = np.concatenate([tets[:, [0, 1, 2]], tets[:, [0, 1, 3]], tets[:, [0, 2, 3]], tets[:, [1, 2, 3]]])
        f = np.sort(f, axis=1)
        _, idx, cnt = np.unique(f, axis=0, return_index=True, return_counts=True)
        rand = f[idx[cnt == 1]]
        paare = np.unique(np.sort(np.concatenate([rand[:, [0, 1]], rand[:, [1, 2]], rand[:, [0, 2]]]), axis=1), axis=0)
        linien = np.column_stack([np.full(len(paare), 2, dtype=np.int64), paare]).ravel()
        e = pv.PolyData()
        e.points = np.asarray(solid.points, dtype=np.float64)
        e.lines = linien
        return e

    def _netzlinien_punkte(self):
        """Punkte der Netzlinien der Exact-Ansicht auf die aktuelle Verformung setzen."""
        e = getattr(self, "_netz_kanten", None)
        solid = getattr(self, "solid_result_mesh", None)
        if e is None or solid is None or e.n_points != solid.n_points:
            return
        e.points = np.asarray(solid.points, dtype=np.float64)

    # ------------------------------------------------------------------ Körper im Ergebnis ein-/ausblenden
    def _koerper_aus(self):
        s = getattr(self, "_koerper_aus_menge", None)
        if s is None:
            s = self._koerper_aus_menge = set()
        return s

    def _koerper_wirksam(self):
        return bool(self._koerper_aus()) and len(self.cad_parts) > 1

    def _koerper_menue_fuellen(self):
        m = self.koerper_menu
        m.clear()
        namen = self._part_names() or []
        aus = self._koerper_aus()
        aus &= set(range(len(namen)))
        if len(namen) < 2:
            a = m.addAction("Das Modell hat nur einen Körper")
            a.setEnabled(False)
            return
        for i, nm in enumerate(namen):
            a = m.addAction(nm)
            a.setCheckable(True)
            a.setChecked(i not in aus)
            a.toggled.connect(lambda an, i=i: self.koerper_zeigen(i, an))
        m.addSeparator()
        m.addAction("Alle zeigen", lambda: self.koerper_alle_zeigen())

    def koerper_zeigen(self, i, an):
        """Körper i (0 …) im Ergebnis zeigen oder ausblenden (Schnittstelle, Tests)."""
        aus = self._koerper_aus()
        (aus.discard if an else aus.add)(int(i))
        if len(aus) >= len(self.cad_parts) > 0:                       # alles ausgeblendet gäbe ein leeres Bild
            aus.discard(int(i))
            self.statusBar().showMessage("Mindestens ein Körper muss sichtbar bleiben.")
        self._update_minmax()

    def koerper_alle_zeigen(self):
        self._koerper_aus().clear()
        self._update_minmax()

    # UB1 (N98): der frühere Knopf „Kontaktergebnis“ (zeige_kontakt_ergebnis) ist entfallen; die Kontaktgrößen wählt man
    # in der Ergebnisauswahl (Gruppe „Kontakt“).

    # ------------------------------------------------------------------ Voxel und Tet nebeneinander (U41)
    def on_nebeneinander(self):
        """Rapid- (Voxel) und Exact-Ergebnis (Tet10) in zwei Ansichten mit verbundener Kamera und gemeinsamer Skala."""
        if getattr(self, "praezise_ergebnis", None) is None:
            QMessageBox.information(self, "Voxel und Tet nebeneinander",
                                    "Es liegt kein Ergebnis der Exact-Rechnung vor.\n\nBeide Ergebnisse zum selben Modell "
                                    "werden gebraucht: erst im Modus „Rapid“, dann im Modus „Exact“ rechnen.")
            return None
        fl, grund = self._schnell_flaeche()
        if fl is None:
            QMessageBox.information(self, "Voxel und Tet nebeneinander",
                                    grund + "\n\nBeide Ergebnisse zum selben Modell werden gebraucht: erst im Modus „Rapid“, "
                                    "dann im Modus „Exact“ rechnen.")
            return None
        f = float(self.scale_spinbox.value())
        cache = self._cad_result_cache
        sv = cache["surf"].copy(deep=True)
        if "Verschiebung" in sv.point_data:
            sv.points = np.asarray(cache["base"], float) + f * np.asarray(sv.point_data["Verschiebung"], float)
        c = self._praezise_daten_anzeige()
        sp = c["surf"].copy(deep=True)
        sp.points = np.asarray(c["base_surf"], float) + f * np.asarray(sp.point_data["Verschiebung"], float)
        from src.postprocessing.compare_window import NebeneinanderAnsicht
        alt = getattr(self, "_nebeneinander_fenster", None)
        if alt is not None:
            alt.close()
        w = NebeneinanderAnsicht(self, [("Rapid (Voxel)", sv), ("Exact (Tet10)", sp)],
                                 name=getattr(self, "active_scalar", None) or "Spannung Von-Mises (MPa)",
                                 style_sheet=self.styleSheet(), bg_white=getattr(self, "_bg_is_white", False))
        self._nebeneinander_fenster = w
        w.show()
        return w

    # ------------------------------------------------------------------ Ergebniskarte
    def _ergebnis_karte_daten(self):
        """Zahlen für die Ergebniskarte aus der angezeigten Rechnung (Rapid oder Exact)."""
        praez = self._praezise_anzeige_aktiv()
        if praez:
            f = self._praezise_felder()
            if f.get("nodal_stress_vm") is None or f.get("displacements") is None:
                # RR2: gewählte Stellung ohne volle Felder → Schrittende des angezeigten Lastfalls
                from src.postprocessing import praezise_auswertung as PA
                f = PA.felder_schritt(self.praezise_ergebnis, self._praezise_lf, self._praezise_schritt)
            vm, u = f.get("nodal_stress_vm"), f.get("displacements")
        else:
            cr = getattr(self, "computed_results", None) or {}
            vm = cr.get("nodal_stress_vm", cr.get("stress_vm"))
            u = cr.get("displacements", getattr(self, "computed_displacements", None))
        # RR2: fehlende Felder (None) ergeben keine Zahl statt „cannot reshape array of size 1“
        vm = np.asarray([] if vm is None else vm, dtype=float)
        u = np.asarray([] if u is None else u, dtype=float)
        vmax = float(np.nanmax(vm)) if vm.size else None
        umax = float(np.nanmax(np.linalg.norm(u.reshape(-1, 3), axis=1))) if u.size else None
        sf, bauteil = None, ""
        for r in getattr(self, "_safety_summary", None) or []:
            if r.get("re") is not None and (sf is None or r["sf"] < sf):
                sf, bauteil = float(r["sf"]), r.get("part", "")
        return vmax, sf, bauteil, umax

    def _ergebnis_karte_urteil(self):
        """EA1 (N76): (überschrittene Werkstoff-Temperaturgrenzen, Bauteile ohne Streckgrenze) der angezeigten Rechnung."""
        if self._praezise_anzeige_aktiv():
            wb = self._praezise_felder().get("waermebilanz")
        else:
            wb = (getattr(self, "computed_results", None) or {}).get("waermebilanz")
        grenzen = list((wb or {}).get("grenzen") or [])
        nb = [r.get("part", "") for r in getattr(self, "_safety_summary", None) or [] if r.get("re") is None]
        return grenzen, nb

    def ergebnis_karte_zeigen(self, dauer_s=None, details="", teilweise=False):
        """Kurzfassung (Ampel, 3 Zeilen, Hinweise) als aufgeklappter Eintrag oben in der Ergebnisliste – kein Popup
        (Anwenderwunsch: ein Meldungsfenster „ausreichend sicher“ trügt, wenn Hinweise zur Auflösung offen sind).
        Gibt den Baumeintrag zurück (None ohne Ergebnis)."""
        from PySide6.QtGui import QBrush, QColor
        from src.ui.ergebnis_karte import AMPEL_FARBE, gesamturteil as KARTE_URTEIL, karte_zeilen
        self._karte_args = (dauer_s, details, teilweise)             # MS2: beim Lastfallwechsel mit denselben Angaben neu
        try:
            vmax, sf, bauteil, umax = self._ergebnis_karte_daten()
        except Exception as e:                                       # noqa: BLE001 – Zusatzanzeige, kein Rechenfehler
            print(f"Ergebniskarte nicht möglich: {e}")
            return None
        if vmax is None:
            return None
        ampel = FF.ampel(sf) if sf is not None else None
        grenzen, nicht_bewertet = self._ergebnis_karte_urteil()
        stufe, _kopf = KARTE_URTEIL(ampel, grenzen, nicht_bewertet)      # Farbe des Gesamturteils
        vm_t = ue(vmax, "S", ".1f") if vmax >= 100 or not UN.ist_standard() else ue(vmax, "S", ".2f")
        kopf, zeilen = karte_zeilen(vm_t.replace(".", ","), sf, bauteil,
                                    ue(umax, "L", ".3g").replace(".", ",") if umax is not None else "–", dauer_s, ampel,
                                    teilweise=teilweise, grenzen=grenzen, nicht_bewertet=nicht_bewertet)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if str(self.eval_model.item(row).data()) == "ergebnis_karte":
                self.eval_model.removeRow(row)
        unfertig = teilweise or (self._praezise_anzeige_aktiv()
                                 and any("Teilergebnis" in str(h) for h in self.praezise_ergebnis.hinweise))
        if unfertig:                                                 # BF4/N195: steht fett als Erstes in den Ergebnissen
            kopf = "TEILERGEBNIS (nicht bis zur vollen Last) – " + kopf.replace(" – Teilergebnis", "")
        wurzel = QStandardItem("● " + kopf)
        wurzel.setEditable(False)
        if unfertig:
            schrift = wurzel.font()
            schrift.setBold(True)
            wurzel.setFont(schrift)
            wurzel.setToolTip(kopf)
        wurzel.setData("ergebnis_karte")
        wurzel.setForeground(QBrush(QColor(AMPEL_FARBE.get(stufe, AMPEL_FARBE[None]))))
        try:                                                         # MS2: Lastfall und Werkstoff im Kopf der Karte
            if self._lastfall_hat_eigene_werkstoffe() and self.load_case_combo.count() > 1:
                from src import materialstudie as _MS
                k_ = self._angezeigter_lastfall()
                teile_ = range(max(len(self.cad_parts), 1))
                namen_ = self._part_names() if self.cad_parts else ["Modell"]
                wk_ = [_MS.name(self._lastfall_werkstoff(k_, i)) for i in teile_]
                zeilen = [f"{self._load_case_title(k_).split(':')[0]} – Werkstoff: "
                          + (wk_[0] if len(wk_) == 1 else "; ".join(f"{namen_[i]}: {w}" for i, w in enumerate(wk_)))] + list(zeilen)
        except Exception:                                            # noqa: BLE001 – nur Anzeige
            pass
        for z in zeilen:
            it = QStandardItem(z)
            it.setEditable(False)
            wurzel.appendRow(it)
        absaetze = [h.strip() for h in self._namen_lesbar(details).split("\n\n") if h.strip()]     # N58: Namen aus dem Modellbaum
        if absaetze:
            hw = QStandardItem(f"Hinweise ({len(absaetze)})")
            hw.setEditable(False)
            for h in absaetze:
                it = QStandardItem(h.splitlines()[0])
                it.setEditable(False)
                it.setToolTip(h)
                hw.appendRow(it)
            wurzel.appendRow(hw)
        empfehlung = self.exact_empfehlung()                        # UX1: nach der Rapid-Rechnung auf Exact hinweisen
        if empfehlung:
            em = QStandardItem("→ " + empfehlung)
            em.setEditable(False)
            em.setToolTip("Umschalten oben rechts auf „Exact“, dann „Vernetzen“ und „Rechnen“.")
            wurzel.appendRow(em)
        self.eval_model.insertRow(0, wurzel)
        self.eval_tree.expand(wurzel.index())
        self._karte_lagerkraft_ergaenzen({"support_reactions": getattr(self, "_lager_recs", None) or []})     # N65: Lagerkraft in der Karte
        if absaetze:
            self.eval_tree.expand(hw.index())
        self.eval_tree.scrollToTop()
        return wurzel

    # ------------------------------------------------------------------ Ergebnisfenster groß
    def ergebnis_fenster_gross(self):
        """Ergebnisliste (Auswertungsbaum) als lesbarer Text in einem Fenster, das sich vergrößern lässt (U44)."""
        zeilen = []

        def rekursiv(item, tiefe):
            zeilen.append("    " * tiefe + str(item.text()))
            for r in range(item.rowCount()):
                rekursiv(item.child(r), tiefe + 1)
        for r in range(self.eval_model.rowCount()):
            rekursiv(self.eval_model.item(r), 0)
        d = QDialog(self)
        d.setWindowTitle("Ergebnisse")
        d.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        d.resize(900, 650)
        lay = QVBoxLayout(d)
        t = QPlainTextEdit("\n".join(zeilen) if zeilen else "Noch kein Ergebnis.")
        t.setReadOnly(True)
        lay.addWidget(t)
        kn = QHBoxLayout()
        kn.addStretch(1)
        kop = QPushButton("Kopieren")
        kop.clicked.connect(lambda *_: QApplication.clipboard().setText(t.toPlainText()))
        zu = QPushButton("Schließen")
        zu.clicked.connect(d.close)
        kn.addWidget(kop)
        kn.addWidget(zu)
        lay.addLayout(kn)
        d.setAttribute(Qt.WA_DeleteOnClose, True)
        self._ergebnis_fenster = d
        d.show()
        return d
