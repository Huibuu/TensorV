"""Reiter und Modus des Hauptfensters (UI1, v5, dokumentation/34_ui.md „Oberfläche v5“).

Sieben sichtbare Reiter von links nach rechts: 1 Geometrie › 2 Werkstoffe & Kontakte › 3 Lasten & Lager › 4 Netz & Modus ›
5 Rechnen › 6 Ergebnisse › 7 Bericht. Intern bleibt das Dock mit den zwei Seiten (0 = Setup, 1 = Auswertung); Reiter 1–5 zeigen
Seite 0, Reiter 6–7 Seite 1. `tabs.currentIndex()` (Tests, Code) gilt unverändert. Wechsel: Klick auf den Reiter, Pfeiltasten
auf der Reiterleiste, Strg+1…7, Alt+Pfeil links/rechts, Strg+(Umschalt+)Tab.
Wörtlich neu in v5; die Klasse wird in `MainWindow` eingemischt."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLineEdit,
                               QMessageBox, QPlainTextEdit, QTabBar, QTextEdit)

from src.ui.ribbon import STEPS

REITER_ANZAHL = len(STEPS)
DOCK_SEITE = (0, 0, 0, 0, 1, 1, 1)          # Dock-Seite je Reiter (Rechnen, Ergebnisse, Bericht zeigen das Ergebnis)
REITER_NAMEN = [t for _, t in STEPS]
GRUND_REITER_SETUP = 2                       # Reiter, auf den ein Wechsel „zurück ins Setup“ von Rechnen/Ergebnisse/Bericht führt
GRUND_REITER_ERGEBNIS = 5
REITER_NETZ = 3                              # Reiter „Netz & Modus“: nur hier zeigt der Standard das Voxelnetz


class ReiterPfeilFilter(QObject):
    """Pfeil links/rechts wechselt den Reiter, egal wo der Tastaturfokus gerade liegt (3D-Ansicht, Leiste, Knöpfe) – außer
    dort, wo die Pfeile selbst gebraucht werden: Eingabefelder, Auswahllisten, Schieber, Listen und Bäume, offene Menüs.
    Das Programm startet mit dem Fokus auf der 3D-Ansicht, und die Maus verschiebt ihn dorthin; ein reiner Fokus auf der
    Leiste (nur nach einem Klick auf einen Reiter) genügte darum nicht."""
    BRAUCHEN_PFEILE = (QLineEdit, QAbstractSpinBox, QComboBox, QAbstractSlider, QAbstractItemView, QTextEdit, QPlainTextEdit,
                       QTabBar)

    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape and not ev.modifiers():
            return self._esc_schnittwerkzeug()
        if ev.type() != QEvent.KeyPress or ev.key() not in (Qt.Key_Left, Qt.Key_Right):
            return False
        if ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier):
            return False
        w = self.fenster
        if QApplication.activeWindow() is not w or QApplication.activePopupWidget() is not None or not w.main_dock.isEnabled():
            return False
        fokus = QApplication.focusWidget()
        if fokus is not None and (isinstance(fokus, self.BRAUCHEN_PFEILE) or not w.isAncestorOf(fokus) and fokus is not w):
            return False
        w._reiter_delta(1 if ev.key() == Qt.Key_Right else -1)
        return True


def _esc_schnittwerkzeug_impl(self):
    """Esc blendet das Werkzeug „Schnitt bearbeiten“ (Pfeile/Bögen im Bild) aus; der Schnitt selbst bleibt (Knopf oder S).
    Sonst geht Esc an das Widget (Eingabefelder, Dialoge, Menüs). Rückgabe True, wenn die Taste verbraucht wurde."""
    w = self.fenster
    if QApplication.activeWindow() is not w or QApplication.activePopupWidget() is not None:
        return False
    fokus = QApplication.focusWidget()
    baeume = tuple(b for b in (getattr(w, "setup_tree", None), getattr(w, "eval_tree", None)) if b is not None)
    if fokus is not None and isinstance(fokus, ReiterPfeilFilter.BRAUCHEN_PFEILE) and fokus not in baeume:
        return False
    edit = getattr(w, "clip_edit_btn", None)
    if edit is not None and edit.isEnabled() and edit.isChecked():
        edit.click()                                    # Werkzeug aus (on_clip_edit_toggled wie beim Knopf)
        return True
    # UI1 (T04): Esc hebt jede Auswahl auf – gewählte Flächen im 3D-Bild und Auswahl im Baum (sonst bleiben alte Farben stehen)
    getan = False
    if getattr(w, "selected_faces", None):
        w.clear_selection()
        getan = True
    for b in baeume:
        if b.selectionModel() is not None and b.selectionModel().hasSelection():
            b.clearSelection()
            getan = True
    return getan


ReiterPfeilFilter._esc_schnittwerkzeug = _esc_schnittwerkzeug_impl


SEITENLEISTE_START_BREITE = 360                                    # Pixel (Mindestbreite der Seitenleiste 320)


SCHRIFT_FEST_PX = 12                                               # Schrift der Seitenleiste: fest wie unter den Symbolen im Band
                                                                   # (Anwenderwunsch: keine automatische Skalierung mit der Breite)


def schrift_px_fuer_breite(breite=None):
    """Schriftgröße (Pixel) der Seitenleiste: fest, unabhängig von der Breite (UI3; SL1 hatte sie mit der Breite skaliert)."""
    return SCHRIFT_FEST_PX


class _DockGroessenFilter(QObject):
    """Meldet jede Größenänderung des Docks (Entprellung macht das Fenster)."""
    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            self.fenster._dock_schrift_spaeter()
        return False


class ReiterMixin:
    def _dock_schrift_einrichten(self):
        """Schrift der Seitenleiste: fest 12 px wie unter den Symbolen im Band (UI3, Anwenderwunsch; die Skalierung mit der
        Breite aus SL1 ist entfallen – bei breiter Leiste wurde die Schrift viel zu groß)."""
        from PySide6.QtCore import QTimer
        self._dock_schrift_px = None
        self._dock_schrift_timer = QTimer(self)
        self._dock_schrift_timer.setSingleShot(True)
        self._dock_schrift_timer.timeout.connect(self._dock_schrift_anwenden)
        self._dock_groessen_filter = _DockGroessenFilter(self)
        self.main_dock.installEventFilter(self._dock_groessen_filter)
        self._dock_schrift_anwenden()

    def _dock_schrift_spaeter(self):
        t = getattr(self, "_dock_schrift_timer", None)
        if t is not None:
            t.start(120)

    def _dock_schrift_anwenden(self):
        px = schrift_px_fuer_breite(self.main_dock.width())
        if px == getattr(self, "_dock_schrift_px", None):
            return
        self._dock_schrift_px = px
        self.main_dock.setStyleSheet(
            f"QDockWidget QWidget {{ font-size: {px}px; }}"
            f"QDockWidget QLabel#DockInfo {{ font-size: {max(8, px - 2)}px; }}"
            f"QDockWidget QToolButton {{ font-size: {px}px; }}")

    def _reiter_pfeiltasten_einrichten(self):
        """Pfeil links/rechts als Reiterwechsel (anwendungsweit, siehe `ReiterPfeilFilter`)."""
        self._reiter_pfeilfilter = ReiterPfeilFilter(self)
        QApplication.instance().installEventFilter(self._reiter_pfeilfilter)

    def _an_bildschirm_anpassen(self, anteil=0.92):
        """Fenstergröße und -lage dem nutzbaren Bildschirmbereich anpassen (höchstens `anteil` davon, nie größer als der
        Bereich, mittig). Beim Programmstart; die Mindestgröße des Fensters ist klein (Startseite, 3D-Ansicht), es passt auch auf
        kleine Bildschirme."""
        from PySide6.QtGui import QGuiApplication
        bild = (self.screen() if self.windowHandle() is not None else None) or QGuiApplication.primaryScreen()
        if bild is None:
            return
        g = bild.availableGeometry()
        b = min(g.width(), max(900, int(g.width() * anteil)))
        h = min(g.height(), max(600, int(g.height() * anteil)))
        self.resize(b, h)
        self.move(g.x() + (g.width() - b) // 2, g.y() + (g.height() - h) // 2)
        # UI2 (N32): Startbreite der Seitenleiste. Ohne Vorgabe nimmt Qt die Wunschbreite der Rollbereiche (hier 36 Schrifthöhen
        # = 453 px), obwohl die Seitenleiste ab 320 px bedienbar ist; so bleibt mehr Platz für die 3D-Ansicht.
        try:
            # UI3 (TR3-Befund): bei kleinem Fenster (800 px) höchstens 44 % der Breite für die Seitenleiste, die 3D-Ansicht
            # behält mindestens 400 px
            self.resizeDocks([self.main_dock], [min(SEITENLEISTE_START_BREITE, int(0.44 * self.width()))], Qt.Horizontal)
        except Exception:                                           # noqa: BLE001 – nur Optik
            pass

    def _bild_pruefen_spaeter(self):
        """U100/U65: nach jeder Größen-/Lageänderung (Dock verbreitert, Fenster verschoben) kurz warten, dann prüfen, ob das
        Fenster noch ganz im Bild liegt."""
        from PySide6.QtCore import QTimer
        t = getattr(self, "_bild_timer", None)
        if t is None:
            t = self._bild_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._im_bild_halten)
        t.start(400)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._bild_pruefen_spaeter()

    def moveEvent(self, e):
        super().moveEvent(e)
        self._bild_pruefen_spaeter()

    def meldung_kurz_setzen(self, text, max_px=340):
        """U63: Meldung der Modellprüfung in der Kopfzeile auf feste Breite kürzen (…), der volle Text steht im Tooltip –
        eine lange Meldung quetscht sonst die Reiternamen."""
        lab = self.step_bar.info
        lab.setToolTip(text)
        lab.setMaximumWidth(max_px)
        lab.setText(lab.fontMetrics().elidedText(text, Qt.ElideRight, max_px - 8))

    def _im_bild_halten(self):
        """Ragt das Fenster rechts, unten oder links über den nutzbaren Bildschirm hinaus (Seitenmenü wuchs, Fenster wurde
        verschoben), wird es verkleinert und zurückgeschoben (UX1, Nutzerbefund 02.11.: Seitenmenü fiel rechts aus dem Bild)."""
        from PySide6.QtGui import QGuiApplication
        if self.isMaximized() or self.isFullScreen() or not self.isVisible():
            return
        bild = (self.screen() if self.windowHandle() is not None else None) or QGuiApplication.primaryScreen()
        if bild is None:
            return
        g, f = bild.availableGeometry(), self.frameGeometry()
        if g.contains(f):
            return
        rahmen_b, rahmen_h = f.width() - self.width(), f.height() - self.height()
        b, h = min(self.width(), g.width() - rahmen_b), min(self.height(), g.height() - rahmen_h)
        x = min(max(f.x(), g.x()), g.right() - (b + rahmen_b) + 1)
        y = min(max(f.y(), g.y()), g.bottom() - (h + rahmen_h) + 1)
        self.resize(b, h)
        self.move(x, y)

    # ------------------------------------------------------------------ Reiter
    def set_reiter(self, k):
        """Reiter k (0…6) zeigen: Dock-Seite, Gruppen des Bandes, Szene (Voxel/Ergebnis) und Kurzinfo folgen."""
        k = max(0, min(REITER_ANZAHL - 1, int(k)))
        if k != getattr(self, "_reiter", None):
            # RE1 (N128): bei jedem Reiterwechsel gilt wieder die Standardanzeige des neuen Reiters; Haken des Nutzers
            # (Bauteil/Voxelnetz im Modellbaum) gelten nur bis zum nächsten Wechsel.
            self._sicht_cad = None
            self._sicht_voxel = None
        self._reiter = k
        seite = DOCK_SEITE[k]
        if self.tabs.currentIndex() != seite:
            self.tabs.setCurrentIndex(seite)             # on_tab_changed → _reiter_anzeigen
        else:
            self._reiter_anzeigen()

    def _reiter_delta(self, d):
        """Reiter relativ wechseln (±1; ±99 = erster/letzter), ohne Umlauf."""
        self.set_reiter(0 if d <= -REITER_ANZAHL else REITER_ANZAHL - 1 if d >= REITER_ANZAHL else self._reiter + d)

    def _reiter_an_seite_anpassen(self, seite):
        """Wurde die Dock-Seite direkt gesetzt (z. B. nach dem Rechnen, Projekt laden), passt der Reiter dazu."""
        if DOCK_SEITE[self._reiter] != seite:
            self._reiter = GRUND_REITER_ERGEBNIS if seite == 1 else GRUND_REITER_SETUP

    def _reiter_anzeigen(self):
        """Band, Hervorhebung, Titel und Kurzinfo des Dock für den gezeigten Reiter und Modus."""
        if not all(hasattr(self, a) for a in ("step_bar", "ribbon", "reiter_titel", "sb_voxels")):   # noch im Aufbau
            return
        self.ribbon.show_for_tab(self._reiter, self.modus)
        self.step_bar.set_aktiv(self._reiter)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._im_bild_halten)          # UX1: Fenster nie aus dem Bild
        self._sichtbarkeit_anwenden()
        if hasattr(self, "baum_alles_cb"):
            self.baum_alles_cb.setVisible(self._reiter == 2)      # SL1: Schalter „alles zeigen“ nur im Reiter „Lasten & Lager“
        self._baum_pflegen()                              # UA5: Modellbaum zeigt je Reiter nur das Relevante
        self.reiter_titel.setText(f"{self._reiter + 1}  {REITER_NAMEN[self._reiter]}"
                                  + ("  ·  Exact" if self.modus == "praezise" and self._reiter in (3, 4, 5) else ""))
        self._reiter_info_aktualisieren()

    def _reiter_info_aktualisieren(self):
        """Kurzinfo über dem Dock: das Wichtigste zum Reiter (nur Zustandsabfragen, billig)."""
        if not hasattr(self, "reiter_info"):
            return
        k = self._reiter
        m = self.material or {}
        zeilen = []
        if k == 0:
            zeilen.append(f"{len(self.cad_parts)} Bauteil(e) – Klick im Modellbaum zeigt die Maße." if self.cad_parts
                          else "Noch kein Modell – „CAD importieren“ im Band oder die Startseite.")
        elif k == 1:
            if self.cad_parts:
                # PL1 (N44): ein Bauteil – dessen wirksamer Werkstoff (wie die Baumzeile), nicht der verdeckte Standard
                from src import units as UN
                from src.fenster.hilfen import _anz_zahl
                einzeln = len(self.cad_parts) == 1
                if einzeln:
                    m = self._part_material(0) or {}
                re_ = m.get("Re")
                zeilen.append(f"Werkstoff: E = {_anz_zahl(m['E'], 'S'):g} {UN.einheit('S')}, ν = {m.get('nu', '?')}"
                              if m.get("E") is not None else "Werkstoff: ?")
                zeilen[-1] += ((f", Re = {_anz_zahl(float(re_), 'S'):g} {UN.einheit('S')}" if re_ not in (None, "")
                                else ", keine Streckgrenze")
                               + (f"; {len(self.part_materials)} Bauteil(e) mit eigenem Werkstoff"
                                  if self.part_materials and not einzeln else ""))
                zeilen.append(f"Kontakte: {len(self.contacts or [])}" if len(self.cad_parts) > 1
                              else "Kontakte gibt es nur in Baugruppen.")
        elif k == 2:
            n = len(self.bcs)
            zeilen.append(f"{n} Randbedingung(en)" + (", Schwerkraft" if self.gravity_checkbox.isChecked() else "")
                          + f" · {len(self._load_case_numbers())} Lastfall/Lastfälle")
            zeilen.append("Fläche mit Rechtsklick wählen, dann Last oder Lager im Band.")
        elif k == 3:
            zeilen.append("Modus: " + ("Rapid (Voxel, GPU)" if self.modus == "schnell" else "Exact (Tetraeder, CalculiX)"))
            if self.modus == "praezise":
                e = self.praezise_einst
                zeilen.append(f"Feinheit {e.get('feinheit')}, Genauigkeit Stufe {e.get('stufe')}, höchstens "
                              f"{int(e.get('fhg_max', 0)):,} Freiheitsgrade".replace(",", " ")
                              + (", verfeinert aus dem Rapid-Ergebnis" if e.get("aus_voxel") else ""))
                zeilen.append("„Vernetzen“ erzeugt das Netz (Elementzahl, Netzgüte); „Rechnen“ nutzt es danach weiter.")
            elif self.sb_voxels.text().strip():
                zeilen.append(self.sb_voxels.text().strip() + " erzeugt")
            if self.voxel_estimate_label.text():
                zeilen.append(self.voxel_estimate_label.text())
        elif k == 4:
            zeilen.append(self.step_bar.info.toolTip() or self.step_bar.info.text() or "Die Modellprüfung läuft beim Start der Rechnung.")
            if self.sb_solve.text().strip():
                zeilen.append("Letzte " + self.sb_solve.text().strip().replace("Rechnung", "Rechnung:", 1))
            if self.sb_gpu.text().strip() and self.modus != "praezise":
                zeilen.append(self.sb_gpu.text().strip())
        elif k == 6:
            zeilen.append("Rechenbericht und Datenausgabe stehen im Band. Ergebnisart und Skala unter „Ergebnisse“ einstellen.")
        text = "<br>".join(z.replace("&", "&amp;").replace("<", "&lt;") for z in zeilen if z)
        if text != getattr(self, "_reiter_info_text", None):
            self._reiter_info_text = text
            for lab in (self.reiter_info, getattr(self, "reiter_info_erg", None)):     # SL1: unter dem Baum bzw. über der Ergebnisliste
                if lab is not None:
                    lab.setText(text)
                    lab.setVisible(bool(text))

    # ------------------------------------------------------------------ Sichtbarkeit von Geometrie und Voxelnetz
    # Standard je Reiter: Reiter 1–3 Geometrie, Reiter 4 (Netz & Modus) das Voxelnetz, Reiter 5–7 das Ergebnis. Die Haken im
    # Modellbaum ändern sich nie von selbst; ein Haken des Nutzers überschreibt den Standard (_sicht_cad / _sicht_voxel).
    def _voxel_soll_sichtbar(self):
        if self.modus == "praezise":                       # UA1: im Modus Exact nie das Voxelgitter (U50)
            return False
        wunsch = getattr(self, "_sicht_voxel", None)
        return self._reiter == REITER_NETZ if wunsch is None else bool(wunsch)

    def _cad_soll_sichtbar(self):
        wunsch = getattr(self, "_sicht_cad", None)
        if wunsch is not None:
            return bool(wunsch)
        if self.actors.get("praezise_zwischen") or (self.modus == "praezise" and self._praezise_netz_sichtbar()):
            return False                                   # Zwischenstand bzw. Netz/Größenfeld statt des CAD-Modells
        return not (DOCK_SEITE[self._reiter] == 1 and bool(self.actors.get("results")))

    def _apply_voxel_visibility(self):
        an = self._voxel_soll_sichtbar() and not self._exploding()
        for act in self.actors.get("voxel", []):
            act.SetVisibility(an)

    def _sichtbarkeit_anwenden(self):
        """Geometrie und Voxelnetz nach dem Standard des Reiters bzw. dem Haken des Nutzers zeigen (Haken im Baum bleiben)."""
        if not hasattr(self, "setup_model") or not hasattr(self, "actors"):
            return
        self._apply_cad_visibility()
        self._apply_voxel_visibility()
        if hasattr(self, "_praezise_netz_sichtbar"):         # Netz/Größenfeld (Modus Exact) nur im Reiter „Netz & Modus“
            an = self._praezise_netz_sichtbar()
            for act in self.actors.get("praezise_netz", []):
                act.SetVisibility(an)
            self._bc_zeichen_netzansicht(an)                 # UA8/U114: Lager-/Lastzeichen nicht über dem Netz
            if an:
                for act in self.actors.get("results", []):
                    act.SetVisibility(False)
        self._ergebnis_je_reiter(rendern=False)
        self._voxel_haken_synchronisieren()
        try:
            self.plotter.render()
        except Exception:                                  # noqa: BLE001 – im Aufbau
            pass

    ERGEBNIS_ACTOR_SCHLUESSEL = ("results", "minmax", "principal", "path", "pfade", "warnings")

    def _ergebnis_je_reiter(self, rendern=True):
        """TB2 (N54): Ergebnisbild, Farbskala, Min/Max-Marken und Hinweis-Marken stehen nur in den Reitern Rechnen, Ergebnisse und
        Bericht (DOCK_SEITE 1). In Geometrie, Werkstoffe, Lasten & Lager und Netz bleibt das Modell mit seinen Randbedingungen
        sichtbar, ohne darüberliegendes Temperaturbild (Anwender). Was hier ausgeblendet wird, kommt beim Zurückwechseln
        wieder (nur Sichtbarkeit, die Ergebnisse bleiben erhalten)."""
        if not hasattr(self, "actors") or not hasattr(self, "plotter"):
            return
        versteckt = getattr(self, "_ergebnis_versteckt", None)
        if versteckt is None:
            versteckt = self._ergebnis_versteckt = []
        try:
            if DOCK_SEITE[self._reiter] == 1:
                while versteckt:
                    a = versteckt.pop()
                    a.SetVisibility(True)
            else:
                akteure = [a for k in self.ERGEBNIS_ACTOR_SCHLUESSEL for a in self.actors.get(k, []) or []]
                akteure += list(getattr(self.plotter, "scalar_bars", {}).values())
                for a in akteure:
                    if a.GetVisibility():
                        a.SetVisibility(False)
                        if a not in versteckt:
                            versteckt.append(a)
            if rendern:
                self.plotter.render()
        except Exception:                                  # noqa: BLE001 – Anzeigehilfe darf nie stören
            pass

    def _voxel_haken_synchronisieren(self):
        """Haken der Voxelnetz-Einträge (Modellbaum, Ergebnisbaum) auf den wirksamen Zustand setzen – ohne Signale."""
        an = Qt.Checked if self._voxel_soll_sichtbar() else Qt.Unchecked
        for modell in (self.setup_model, getattr(self, "eval_model", None)):
            if modell is None:
                continue
            modell.blockSignals(True)
            try:
                for row in range(modell.rowCount()):
                    it = modell.item(row, 0)
                    if it is not None and it.data() == "voxel" and it.checkState() != an:
                        it.setCheckState(an)
            finally:
                modell.blockSignals(False)

    def _voxel_baumeintrag_setup(self):
        """Eintrag „Voxelnetz“ mit Haken im Modellbaum (nach den Bauteilen und dem Gitter)."""
        for row in range(self.setup_model.rowCount() - 1, -1, -1):
            if self.setup_model.item(row, 0) is not None and self.setup_model.item(row, 0).data() == "voxel":
                self.setup_model.removeRow(row)
        it = QStandardItem("Voxelnetz")
        it.setCheckable(True)
        it.setEditable(False)
        it.setData("voxel")
        it.setToolTip("Voxelnetz ein-/ausblenden. Standard: nur im Reiter „Netz & Modus“ sichtbar.")
        letzte = -1
        for row in range(self.setup_model.rowCount()):
            e = self.setup_model.item(row, 0)
            k = str(e.data() or "") if e is not None else ""
            if k.startswith("part_") or k == "gridframe":
                letzte = row
        if letzte >= 0:
            self.setup_model.insertRow(letzte + 1, it)
        else:
            self.setup_model.appendRow(it)
        self._voxel_haken_synchronisieren()

    # ------------------------------------------------------------------ Modus Rapid | Exact (PR7 füllt „Exact“)
    def set_modus(self, modus):
        """Rechenmodus umschalten: Gruppen von Netz & Modus, Statuszeile und Kurzinfo folgen."""
        modus = "praezise" if modus == "praezise" else "schnell"
        self.modus = modus
        self.modus_schnell_btn.setChecked(modus == "schnell")
        self.modus_praezise_btn.setChecked(modus == "praezise")
        self.sb_modus.setText("  Modus: " + ("Rapid" if modus == "schnell" else "Exact") + "  ")
        self._ribbon_stil()
        self._reiter_anzeigen()
        if hasattr(self, "_praezise_modus_gewechselt"):         # PR7: Ergebnisanzeige, Ergebnisliste und Band folgen dem Modus
            self._praezise_modus_gewechselt(modus)

    # ------------------------------------------------------------------ Knöpfe der Reiter, die es früher nur im Rechtsklickmenü gab
    def on_temperatur_band(self):
        """Band „Temperatur“: ΔT des im Modellbaum gewählten Bauteils (bei einem Bauteil dieses)."""
        if not self.cad_parts:
            QMessageBox.information(self, "Temperatur", "Zuerst ein Modell importieren.")
            return
        pi = None
        idx = self.setup_tree.currentIndex()
        if idx.isValid():
            key = str(self.setup_model.itemFromIndex(idx.siblingAtColumn(0)).data() or "")
            if key.startswith("part_"):
                pi = int(key.split("_")[1])
        if pi is None and len(self.cad_parts) == 1:
            pi = 0
        if pi is None:
            QMessageBox.information(self, "Temperatur", "Bitte zuerst das Bauteil im Modellbaum anklicken.")
            return
        self.on_temperatur_aendern(pi)

    def on_detect_contacts_band(self):
        """Band „Kontakte erkennen“: berührende Bauteile einer Baugruppe als Verbund-Kontakt anlegen."""
        if len(self.cad_parts) < 2:
            QMessageBox.information(self, "Kontakte", "Kontakte gibt es nur in Baugruppen (mindestens zwei Bauteile).")
            return
        self._detect_contacts(report=True)

    def on_delete_contact_band(self):
        """Band „Kontakt löschen“: den im Modellbaum gewählten Kontakt löschen. KB2 (N28): bei Mehrfachauswahl (Strg/Umschalt)
        alle gewählten Kontakte mit einer Rückfrage."""
        from src.fenster.modellbaum import kontakt_nummer
        keys = [k for k in self._baum_auswahl_schluessel() if kontakt_nummer(k) is not None]
        if not keys:
            QMessageBox.information(self, "Kontakt", "Bitte zuerst den Kontakt im Modellbaum anklicken "
                                    "(mehrere mit Strg oder Umschalt).")
            return
        self._auswahl_loeschen(keys)
