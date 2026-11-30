"""Ergebnisanzeige des Hauptfensters (N3, A5): Ergebnisart-Auswahl, Farbskala, Ergebnis-Darstellung samt grober Darstellung
beim Drehen (LOD), Wert unter der Maus, Verformung und Animation, Farbstufen, Explosion, Min/Max, Ampel,
Hauptspannungskreuze, Kontaktstatus, Sicherheitsfelder, Hinweise zum Ergebnis, Reaktionen und Festigkeit.
Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
import numpy as np
import pyvista as pv
import vtk

from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QMessageBox, QPushButton
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer

from src import units as UN
from src.materials import festigkeit as werkstoff_festigkeit
from src.fenster.hilfen import _eingabe_text, ue
from src.postprocessing.bericht import hat_drehmoment, kraeftebilanz, momentenbilanz_text
from src.postprocessing import festigkeit_felder as FF
from src.postprocessing.festigkeit_felder import SAFETY_NAME, UTIL_NAME, SAFETY_NAMES, SAFETY_CAP   # noqa: F401  (F4, Q5: eine Rechnung für Fenster und Bericht)


# Zusätzliche Knotenergebnisse des Solvers -> Anzeigename
EXTRA_NODAL_FIELDS = [
    ("nodal_stress_xy", "Spannung XY (MPa)"), ("nodal_stress_yz", "Spannung YZ (MPa)"), ("nodal_stress_xz", "Spannung XZ (MPa)"),
    ("nodal_stress_p1", "Hauptspannung S1 (MPa)"), ("nodal_stress_p2", "Hauptspannung S2 (MPa)"), ("nodal_stress_p3", "Hauptspannung S3 (MPa)"),
    ("nodal_stress_gdh", "Vergleichsspannung GDH (MPa)"),
    ("nodal_strain_xy", "Dehnung XY (%)"), ("nodal_strain_yz", "Dehnung YZ (%)"), ("nodal_strain_xz", "Dehnung XZ (%)"),
    ("nodal_strain_p1", "Hauptdehnung E1 (%)"), ("nodal_strain_p2", "Hauptdehnung E2 (%)"), ("nodal_strain_p3", "Hauptdehnung E3 (%)"),
    # Kontakt (nur Baugruppen mit Kontakt; auf der CAD-Fläche direkt aus den Kontaktpunkten, siehe field_mapping)
    ("nodal_contact_pressure", "Kontaktdruck (MPa)"), ("nodal_contact_shear", "Kontakt-Reibspannung (MPa)"),
    ("nodal_contact_gap", "Kontaktspalt (mm)"),
    # Fehlerschätzer (ab v3.5.0): Unterschied geglättete <-> rohe Spannung, Hinweis auf zu grobe Auflösung
    ("nodal_stress_err", "Spannungsunsicherheit (MPa)"), ("nodal_stress_err_rel", "Spannungsunsicherheit (%)"),
    # ungeglätteter Kontaktdruck (Ausbauplan 1.6) – zum Umschalten roh/geglättet in der Ergebnisliste
    ("nodal_contact_pressure_raw", "Kontaktdruck roh (MPa)"),
    # Wärmerechnung (TM2 Exact, TR1 Rapid; Doku 60 § 4.6) – nur, wenn das Ergebnis sie enthält
    ("nodal_temperature", "Temperatur (°C)"), ("nodal_delta_t", "Temperaturänderung ΔT (K)"),
    ("nodal_heat_flux", "Wärmestromdichte (W/m²)"), ("nodal_heat_flux_x", "Wärmestromdichte X (W/m²)"),
    ("nodal_heat_flux_y", "Wärmestromdichte Y (W/m²)"), ("nodal_heat_flux_z", "Wärmestromdichte Z (W/m²)"),
    ("nodal_temp_gradient", "Temperaturgefälle (K/mm)"),
]
WAERME_RESULT_NAMES = ["Temperatur (°C)", "Temperaturänderung ΔT (K)", "Wärmestromdichte (W/m²)", "Wärmestromdichte X (W/m²)",
                       "Wärmestromdichte Y (W/m²)", "Wärmestromdichte Z (W/m²)", "Temperaturgefälle (K/mm)"]
# nur anbieten, wenn das Ergebnis sie enthält (Kontakt; Fehlerschätzer fehlt in älteren gespeicherten Ergebnissen)
CONTACT_RESULT_NAMES = ["Kontaktdruck (MPa)", "Kontaktdruck roh (MPa)", "Kontakt-Reibspannung (MPa)", "Kontaktspalt (mm)",
                        "Spannungsunsicherheit (MPa)", "Spannungsunsicherheit (%)"]
UNCERTAINTY_WARNING = (
    "Achtung: Die Spannungsunsicherheit ist nur ein grober Schätzer (Unterschied zwischen geglätteter und roher "
    "Spannung). An Oberflächen mit Randzellen und an Lagern zeigt er oft 10–70 %, obwohl die Spannung dort auf etwa "
    "1–2 % stimmt (Validierung, Doku 32 § 9). Nicht als Fehlerangabe verwenden – höchstens als Hinweis auf Stellen mit "
    "starkem Spannungsgefälle. Genauigkeit prüfen: mit feinerem Netz nachrechnen.")


def _klein_zahl(x):
    """RE1 (N118): Zahl ab 10 ganzzahlig, darunter mit 2 gültigen Stellen (Dezimalkomma) – 0,4 MPa wird nicht zu „0“, 0,9 % nicht zu „1 %“."""
    x = float(x)
    return f"{x:.0f}" if abs(x) >= 10 else f"{x:.2g}".replace(".", ",")


def _is_uncertainty(name):
    return str(name).startswith("Spannungsunsicherheit")


def bar_title(name):
    """Titel der Farbskala; bei der Spannungsunsicherheit mit deutlichem Zusatz (Vorgabe Nutzer, v3.8.0)."""
    if name == UTIL_NAME:
        return f"{name} – 100 % = Grenze, magenta: überschritten"
    if name == SAFETY_NAME:
        return f"{name} – Rot = kritisch, magenta: unter 1"
    return f"{name} – grober Schätzer, siehe Hinweis" if _is_uncertainty(name) else name


CONTACT_STATUS_NAME = "Kontaktstatus"   # ab v3.8.0: offen / haftet / gleitet (Doku 34 § 4)
CONTACT_STATUS_COLORS = ["#9e9e9e", "#43a047", "#fb8c00"]
CONTACT_STATUS_LABELS = {0: "offen", 1: "geschlossen / haftet", 2: "gleitet"}
KONSTANT_SPANNE_K = 0.05            # TB2 (N62): Temperaturspanne unter 0,05 K gilt als „überall gleich“
KONTAKT_NULL_MPA = 1e-6            # KT3 (N91): Kontaktdruck/Reibspannung unter 1 Pa = kein Kontakt (Rauschen 1e−18 … 1e−105 MPa)
KONTAKT_UNWIRKSAM_TEXT = "kontakt_unwirksam"
WARNING_COLOR = "#ff8c00"           # Markierung der Hinweise zum Ergebnis (Doku 32)
WARNING_HIGHLIGHT_COLOR = (1.0, 0.83, 0.0)
ROTATION_NAME = "Verdrehung (°)"                # Drehwinkel um eine wählbare Achse (ab v3.16.0)


class ErgebnisMixin:

    # ------------------------------------------------------------------ Ergebnisart in zwei Stufen
    def _rebuild_result_selectors(self):
        from src.ui.result_fields import structure
        names = [self.result_combo.itemText(i) for i in range(self.result_combo.count())]
        self._result_struct = structure(names)
        lager_war = self._lager_ist_aktiv() if hasattr(self, "_lager_ist_aktiv") else False        # LR1: Gruppe „Lagerreaktionen“ bleibt gewählt
        lager_wahl = self._lager_auswahl() if lager_war else None
        self.result_group_combo.blockSignals(True)
        self.result_group_combo.clear()
        for g, label, items in self._result_struct:
            self.result_group_combo.addItem(label, g)
            if g == "Unsicherheit":
                self.result_group_combo.setItemData(self.result_group_combo.count() - 1, UNCERTAINTY_WARNING,
                                                    Qt.ToolTipRole)
        self.result_group_combo.blockSignals(False)
        self._sync_result_selectors()
        if hasattr(self, "_lager_gruppe_pflegen"):
            self._lager_gruppe_pflegen(lager_war, lager_wahl)

    def _sync_result_selectors(self):
        """Gruppe/Größe passend zur aktuellen Ergebnisart (auch wenn sie im Programm gesetzt wurde)."""
        if hasattr(self, "_lager_ist_aktiv") and self._lager_ist_aktiv():
            return                                    # LR1: Gruppe „Lagerreaktionen“ bleibt stehen, die Farbdarstellung ändert sich nicht mit
        cur = self.result_combo.currentText()
        for gi, (g, label, items) in enumerate(getattr(self, "_result_struct", [])):
            for ii, (short, full) in enumerate(items):
                if full == cur:
                    self.result_group_combo.blockSignals(True)
                    self.result_group_combo.setCurrentIndex(gi)
                    self.result_group_combo.blockSignals(False)
                    self._fill_item_combo(gi, ii)
                    return

    def _fill_item_combo(self, gi, select=0):
        self.result_item_combo.blockSignals(True)
        self.result_item_combo.clear()
        if 0 <= gi < len(self._result_struct):
            for short, full in self._result_struct[gi][2]:
                self.result_item_combo.addItem(short, full)
                if _is_uncertainty(full):
                    self.result_item_combo.setItemData(self.result_item_combo.count() - 1, UNCERTAINTY_WARNING,
                                                       Qt.ToolTipRole)
            self.result_item_combo.setCurrentIndex(select)
        self.result_item_combo.blockSignals(False)

    def _on_result_group_changed(self, gi):
        if hasattr(self, "_lager_gruppe_gewechselt") and self._lager_gruppe_gewechselt(self.result_group_combo.itemData(gi)):
            return                                    # LR1: Lagerreaktionen – nur Fenster, Farbdarstellung unverändert
        self._fill_item_combo(gi, 0)
        self._on_result_item_changed(0)

    def _on_result_item_changed(self, ii):
        if hasattr(self, "_lager_ist_aktiv") and self._lager_ist_aktiv():
            self._lager_auswahl_geaendert()           # LR1: anderes Lager gewählt
            return
        full = self.result_item_combo.itemData(ii) if ii >= 0 else None
        if full and full != self.result_combo.currentText():
            self.result_combo.setCurrentText(full)

    # ------------------------------------------------------------------ Kontaktstatus
    @staticmethod
    def _cmap_for(name):
        if name == CONTACT_STATUS_NAME:
            return list(CONTACT_STATUS_COLORS)
        return FF.farbkarte(name)                 # Q5: Sicherheit umgekehrt (Rot = kritisch wie bei der Auslastung)

    def _add_contact_status(self, voxel_mesh):
        """Kontaktstatus (0 offen, 1 geschlossen/haftet, 2 gleitet) an den Voxelknoten: nächster Kontaktpunkt des
        eigenen Bauteils im Abstand ≤ 0,6 Voxel, sonst NaN (wie die übrigen Kontaktgrößen auf der CAD-Fläche)."""
        c = (self.computed_results or {}).get("contact")
        if c is None or not len(c.get("status", [])):
            if CONTACT_STATUS_NAME in voxel_mesh.point_data:
                voxel_mesh.point_data.remove(CONTACT_STATUS_NAME)
            return
        from src.physics.field_mapping import contact_fields_on_points
        from src.geometry.voxelizer import node_parts
        pts = np.asarray(voxel_mesh.points)
        part = node_parts(voxel_mesh) if len(self.cad_parts) > 1 else np.zeros(len(pts), dtype=np.int64)
        out = np.full(len(pts), np.nan)
        for p in np.unique(part):
            m = part == p
            out[m] = contact_fields_on_points(pts[m], int(p), c, float(self.pitch or 1.0))[CONTACT_STATUS_NAME]
        voxel_mesh.point_data[CONTACT_STATUS_NAME] = out

    # ------------------------------------------------------------------ Min/Max-Fähnchen
    def _refresh_result_overlays(self):
        self._update_minmax()
        self._pfade_zeichnen()                                        # ER1 (N3): gespeicherte Pfade auf der neuen Darstellung
        self._update_uncertainty_warning()
        if getattr(self, "submodelle", None):
            self._submodell_skala()                                   # UA3 (U02): gemeinsame Skala mit den Submodellen

    def _update_uncertainty_warning(self):
        """Ergebnisart „Spannungsunsicherheit“: Banner, Statuszeile und Tooltip mit der Warnung (kein Dialog)."""
        on = _is_uncertainty(getattr(self, "active_scalar", "")) and bool(self.actors.get("results"))
        self.uncertainty_banner.setVisible(on)
        self.result_item_combo.setToolTip(UNCERTAINTY_WARNING if on else "Größe innerhalb der Gruppe")
        if on:
            self.statusBar().showMessage("⚠ Spannungsunsicherheit: nur ein grober Schätzer – nicht als Fehlerangabe "
                                         "verwenden (Hinweis im Auswertung-Tab).")

    def _visible_result_meshes(self):
        acts = self.actors.get("results")
        if not acts:
            return []
        meshes = [acts[0].mapper.GetInput()]
        cap = getattr(self, "slice_clip_actor", None)
        if cap is not None and self.clip_action_btn.isChecked():
            meshes.append(cap.mapper.GetInput())
        import pyvista as pv
        return [pv.wrap(m) for m in meshes if m is not None]

    def _update_principal_crosses(self):
        """Hauptspannungs-Kreuze auf der sichtbaren Ergebnisfläche (Roadmap I3.9, Doku 13); mit Min/Max aktualisiert."""
        for act in self.actors.pop("principal", []):
            self.plotter.remove_actor(act)
        if not getattr(self, "principal_btn", None) or not self.principal_btn.isChecked() or not self.actors.get("results"):
            return
        from src.postprocessing.principal_glyphs import principal_crosses
        show = self.tabs.currentIndex() == 1
        acts = []
        for m in self._visible_result_meshes():
            g = principal_crosses(m, R=self._grid_R())
            if g is None:
                continue
            a = self.plotter.add_mesh(g, scalars="rgb", rgb=True, line_width=2, lighting=False, pickable=False,
                                      reset_camera=False, show_scalar_bar=False)
            a.SetVisibility(show)
            acts.append(a)
        self.actors["principal"] = acts
        if not acts:
            self.statusBar().showMessage("Hauptspannungen: kein Spannungstensor auf der angezeigten Fläche.")

    # ------------------------------------------------------------------ Explosionsdarstellung (Roadmap I3.10, Doku 13)
    EXPLODE_FACTOR = 0.6

    def _exploding(self):
        return getattr(self, "explode_btn", None) is not None and self.explode_btn.isChecked() and len(self.cad_parts) > 1

    def _explode_offsets(self):
        """Versatz je Bauteil: EXPLODE_FACTOR · (Mitte des Bauteils − Mitte des Modells)."""
        c = np.array([np.asarray(p["mesh"].center, dtype=np.float64) for p in self.cad_parts])
        b = np.array([p["mesh"].bounds for p in self.cad_parts], dtype=np.float64).reshape(-1, 3, 2)
        mid = 0.5 * (b[:, :, 0].min(axis=0) + b[:, :, 1].max(axis=0))
        return self.EXPLODE_FACTOR * (c - mid)

    def _versatz_teil(self, teil):
        """Versatz der Explosionsdarstellung für Bauteil `teil` (Nullvektor, wenn die Explosion aus ist) – für Actors, die
        zu einem Bauteil gehören (Auswahl, Hover, Randbedingungen)."""
        if teil is None or not self._exploding():
            return np.zeros(3)
        off = self._explode_offsets()
        return off[int(teil)] if 0 <= int(teil) < len(off) else np.zeros(3)

    def _teil_des_actors(self, akt):
        """Bauteilnummer eines CAD-Actors (zwei Actors je Bauteil: Fläche, Kanten) oder None."""
        return next((i // 2 for i, a in enumerate(self.actors.get("cad", [])) if a is akt), None)

    def _ohne_versatz(self, punkt, akt):
        """Pickpunkt auf einem (verschobenen) Bauteil → Punkt am Original (Versatz abziehen). Merkt das getroffene Bauteil
        für `_process_pick` (bei Kontaktflächen liegen zwei Flächen genau übereinander). Ohne Explosion: unverändert."""
        teil = self._teil_des_actors(akt) if self._exploding() else None
        self._pick_teil = teil
        if teil is None:
            return tuple(punkt)
        return tuple(np.asarray(punkt, dtype=np.float64) - self._versatz_teil(teil))

    def _apply_explosion(self):
        """Nur Ansicht: CAD-Bauteile per Actor-Position verschoben. Im Setup (ab v4.3.0) wandern Auswahl, Hover-Markierung und
        Randbedingungen (Flächen, Pfeile) mit ihrem Bauteil, das Voxelnetz ist ausgeblendet; Klicks rechnen den Versatz
        zurück (`_ohne_versatz`). In der Auswertung die Ergebnisfläche als Kopie je Bauteil (Feld _part) mit demselben
        Versatz; die zusammenhängende Ergebnisfläche, Min/Max und Kreuze sind dabei ausgeblendet."""
        for act in self.actors.pop("explode", []):
            self.plotter.remove_actor(act)
        show = self.tabs.currentIndex() == 1
        on = self._exploding()
        off = self._explode_offsets() if on else None
        self._submodell_sichtbarkeit()                                 # Submodell-Ergebnisse nur in der Auswertung (B2)

        def versatz(p):
            return off[p] if on and p is not None and 0 <= int(p) < len(off) else (0.0, 0.0, 0.0)
        for i, act in enumerate(self.actors.get("cad", [])):          # je Bauteil: Fläche + Kanten
            act.SetPosition(*versatz(i // 2))
        for f, act in zip(getattr(self, "selected_faces", []), getattr(self, "selected_actors", [])):
            act.SetPosition(*versatz(f.get("part_idx")))
        for b in getattr(self, "bcs", []):
            for act in self.actors.get(b.get("key"), []):
                act.SetPosition(*versatz(b.get("part_idx")))
        for act in getattr(self, "_contact_highlight", []) or []:     # KT1 (N12): Kontaktflächen/Bauteil-Hervorhebung folgen ihrem Bauteil
            teil = getattr(self, "_markierung_teil", {}).get(id(act))
            if teil is not None:
                act.SetPosition(*versatz(teil))
        if getattr(self, "hover_actor", None) is not None:             # Hover-Markierung gehört zum alten Versatz
            self.plotter.remove_actor(self.hover_actor)
            self.hover_actor = None
            self.last_hovered_face = None
        self._apply_voxel_visibility()                                 # das Voxelnetz ist ein Stück: bei Explosion aus
        mb = getattr(self, "measure_btn", None)
        if mb is not None:                                             # gemessen wird am Original
            if on and mb.isChecked():
                mb.setChecked(False)
            mb.setEnabled(not on)
        self._messungen_sichtbarkeit()
        aus = self._koerper_aus() if len(self.cad_parts) > 1 else set()      # UA4 (U44): Körper im Ergebnis ausblenden
        zerlegt = on or bool(aus)
        res = self.actors.get("results", [])
        # EX6 (N198): steht eine Stellung im Bild oder läuft die Wiedergabe, gehört die Explosion zu deren Fläche (Kopien je
        # Bauteil, die jedem Bild folgen) – sonst entstünden hier Kopien der gerade gezeigten Stellung, die beim Weiterblättern
        # stehen blieben (Nutzerbild N198: Farbe am falschen Ort, nur ein Fleck)
        w_ = self._st_aktiv() if getattr(self, "_st_w", None) is not None else None
        if w_ is None and isinstance(getattr(self, "_wg", None), dict) and "spiel" in self._wg:
            w_ = self._wg
        if w_ is not None and res:
            self._wg_teile_neu(w_)
            if w_.get("teile"):
                self._wg_teile_bild(w_)
            else:
                w_["act"].SetVisibility(show)
            if w_ is getattr(self, "_st_w", None) and w_.get("b") is not None:
                self._st_minmax(w_)                  # Fähnchen der Stellung, nicht des vollen Lastschritts
            if zerlegt:                              # wie im Lastschritt: bei Explosion ohne Fähnchen und Kreuze
                for act in self.actors.get("minmax", []) + self.actors.get("principal", []):
                    act.SetVisibility(False)
            return
        if res:
            res[0].SetVisibility(show and not zerlegt)
        if not (zerlegt and show) or not res:
            return
        for act in self.actors.get("minmax", []) + self.actors.get("principal", []):
            act.SetVisibility(False)
        name = getattr(self, "active_scalar", None)
        acts = []
        kanten = self._netzlinien_gewuenscht() and not self._praezise_anzeige_aktiv()
        for m in self._visible_result_meshes():
            if "_part" not in m.point_data or not name or name not in m.point_data:
                continue
            part = np.rint(np.asarray(m.point_data["_part"])).astype(np.int64)
            # SP2 (N24): nur das angezeigte Feld mitnehmen. Die Ergebnisfläche trägt ~46 Punktfelder (Spannungen, Dehnungen,
            # Verschiebung, Sicherheiten …); extract_points kopierte sie für jedes Bauteil mit (Prüfbaugruppe, 1 Mio. Punkte:
            # +550 MB Arbeitsspeicher beim Einschalten der Explosion). Flache Kopie ohne die übrigen Felder, dann extrahieren.
            m = m.copy(deep=False)
            for fn in list(m.point_data.keys()):
                if fn != name:
                    m.point_data.remove(fn)
            for fn in list(m.cell_data.keys()):
                m.cell_data.remove(fn)
            for p in np.unique(part):
                if p < 0 or (on and p >= len(off)) or int(p) in aus:
                    continue
                sub = m.extract_points(part == p, adjacent_cells=False)
                if sub.n_cells == 0:
                    continue
                a = self.plotter.add_mesh(sub, scalars=name, cmap=getattr(self, "cmap_name", "turbo"),
                                          clim=res[0].mapper.scalar_range, show_scalar_bar=False, pickable=False,
                                          reset_camera=False, interpolate_before_map=True)
                a.SetPosition(*(off[p] if on else (0.0, 0.0, 0.0)))
                a.SetVisibility(show)
                if kanten:
                    a.GetProperty().SetEdgeVisibility(True)
                    a.GetProperty().SetEdgeColor(0.12, 0.12, 0.12)
                acts.append(a)
        self.actors["explode"] = acts

    def _messungen_sichtbarkeit(self):
        """Pfadpunkte und Messungen liegen an der unverschobenen Stelle des Modells: bei Explosion ausblenden (U43: die gelbe
        Kugel blieb stehen, während das Modell auseinanderfuhr), danach wieder zeigen."""
        sichtbar = not (self._exploding() and self.tabs.currentIndex() == 1)
        if hasattr(self, "_messpunkte_versatz"):
            self._messpunkte_versatz()                    # MP1 (N129): Messpunkte (Punkt-Inspektor) folgen ihrem Bauteil
        punkt_akt = {id(a) for e in getattr(self, "_mess_eintraege", []) if e.get("punkt") for a in e["aktoren"]}
        for a in list(self.actors.get("path", [])) + list(self.actors.get("pfade", [])) + list(getattr(self, "measurement_actors", [])):
            a.SetVisibility(sichtbar or id(a) in punkt_akt)

    def _update_minmax(self):
        """Fähnchen am absolut größten und kleinsten Wert der sichtbaren Ergebnisfläche (Doku 34 § 2)."""
        self._update_principal_crosses()
        self._update_minmax_markers()
        self._apply_explosion()
        self._netzlinien_aktualisieren()
        self._lager_anker_neu()                       # LR1: Bezugspunkte der Lagerfenster folgen der angezeigten Verformung
        self.plotter.render()

    def _diagonale_unverformt(self, meshes):
        """Größte Diagonale der angezeigten Flächen OHNE Überhöhung (Punkte minus Überhöhung · Verschiebung). N6 (ER2): mit der
        verformten Diagonale wuchs die Min/Max-Kugel bei Überhöhung 100 mit (Bild: großer weißer Ball)."""
        f = float(self.scale_spinbox.value()) if getattr(self, "scale_spinbox", None) is not None else 0.0
        d = []
        for m in meshes:
            if m is None or not getattr(m, "n_points", 0):
                continue
            P = np.asarray(m.points, dtype=np.float64)
            if f and "Verschiebung" in m.point_data:
                u = np.asarray(m.point_data["Verschiebung"], dtype=np.float64)
                if u.shape == P.shape:
                    P = P - f * u
            d.append(float(np.linalg.norm(np.ptp(P, axis=0))))
        return max(d) if d else 1.0

    def _modell_diagonale(self):
        """Diagonale des angezeigten Ergebnisses (sonst des Modells) in mm – Maß für die Größe von Markierungen."""
        surf = getattr(self, "result_surface", None)
        if surf is not None and getattr(surf, "n_points", 0):
            b = np.asarray(surf.bounds, dtype=np.float64).reshape(3, 2)
        elif getattr(self, "cad_parts", None):
            b = np.array([p["mesh"].bounds for p in self.cad_parts], dtype=np.float64).reshape(-1, 3, 2)
            b = np.stack([b[:, :, 0].min(axis=0), b[:, :, 1].max(axis=0)], axis=1)
        else:
            return 1.0
        return max(float(np.linalg.norm(b[:, 1] - b[:, 0])), 1e-9)

    def _marker_radius(self, pitch_faktor, diag=None, diag_anteil=0.0):
        """Radius der Kugeln um Min/Max und Pfadpunkte (U11). Rapid: `pitch_faktor` · Voxelweite, mindestens `diag_anteil`
        der Modelldiagonale. Exact gibt es kein Voxelraster (`self.pitch` stammt aus einer früheren Rapid-Rechnung oder
        ist 1,0 – die Kugeln waren zu groß): 0,25 · mittlere Elementkante des Netzes, begrenzt auf 0,2 … 0,5 % der Diagonale."""
        diag = float(diag) if diag else self._modell_diagonale()
        pe = getattr(self, "praezise_ergebnis", None)
        if pe is not None and self._praezise_anzeige_aktiv():
            c = getattr(self, "_marker_h_cache", None)
            if c is None or c[0] is not pe:
                from src.postprocessing import praezise_auswertung as PA
                c = self._marker_h_cache = (pe, PA.mittlere_kante(pe.netz))
            return float(np.clip(0.25 * c[1], 0.002 * diag, 0.005 * diag))
        return max(pitch_faktor * float(self.pitch or 1.0), diag_anteil * diag)

    def _update_minmax_markers(self):
        for act in self.actors.pop("minmax", []):
            self.plotter.remove_actor(act)
        name = getattr(self, "active_scalar", None)
        if not self.minmax_btn.isChecked() or not self.actors.get("results") or not name or name == CONTACT_STATUS_NAME:
            self.plotter.render()
            return
        from src.postprocessing.minmax import find_extremes, make_markers
        meshes = self._visible_result_meshes()
        sm = [s_["surf"] for s_ in self._submodell_sichtbar() if s_.get("surf") is not None] \
            if name == getattr(self, "SM_NAME", None) and self.tabs.currentIndex() == 1 else []
        if sm:                                                       # Submodell sichtbar: dessen Maximum/Minimum, nicht das des
            meshes = sm                                              # blassen Gesamtmodells (Nutzerbefund 28.10.)
        ext = find_extremes(meshes, name)
        diag = self._diagonale_unverformt(meshes)
        acts = make_markers(ext, name, self._marker_radius(0.45, diag, 0.006),                 # sichtbar bei jeder Modellgröße
                            dark_background=not getattr(self, "_bg_is_white", False))
        show = self.tabs.currentIndex() == 1
        for a in acts:
            self.plotter.renderer.AddActor(a)
            a.SetVisibility(show)
        self.actors["minmax"] = acts
        if not sm:
            self.minmax_values = ext
        self.plotter.render()

    # ------------------------------------------------------------------ Streckgrenzen-Ampel
    def _update_yield_lamp(self):
        lamp = getattr(self, "yield_lamp", None)
        if lamp is None:
            return
        if not self.computed_results:
            lamp.hide()
            return
        data = self._warning_surface()
        if data is None:
            lamp.hide()
            return
        pts, vm, disp, part = data
        part = np.zeros(len(vm), dtype=np.int64) if part is None else np.asarray(part).astype(np.int64)
        names = self._part_names() or ["Modell"]
        worst, any_re = None, False
        by_part = {r.get("pi"): r for r in getattr(self, "_safety_summary", [])}
        for pi in np.unique(part):
            mat = self._ergebnis_werkstoff(int(pi))           # MS2: Werkstoff des angezeigten Lastfalls
            re, brittle, kennwert = werkstoff_festigkeit(mat)
            if re is None:
                continue
            any_re = True
            nm = names[int(pi)] if int(pi) < len(names) else f"Bauteil {pi + 1}"
            if brittle:                                  # spröde: größte Hauptspannung S1 (aus den Sicherheitsfeldern)
                r = by_part.get(int(pi))
                if r is None or r.get("re") is None:
                    continue
                vmax, hyp = float(r["vm_max"]), "σ1"
            else:
                v = vm[part == pi]
                v = v[np.isfinite(v)]
                if not len(v):
                    continue
                vmax, hyp = float(v.max()), "σ_vM"
            ratio = vmax / float(re)
            if worst is None or ratio > worst[0]:
                worst = (ratio, vmax, float(re), nm, kennwert, hyp)
        _us = UN.einheit("S")
        de = (lambda x: f"{x:.0f}" if abs(x) >= 100 else f"{x:.1f}".replace(".", ",")) if UN.ist_standard() else \
            (lambda x: f"{UN.anzeige(x, 'S'):.4g}".replace(".", ","))                        # noqa: E731  (F16)
        if not any_re:
            lamp.setText("<span style='color:#9e9e9e'>●</span> Keine Streckgrenze hinterlegt (Material → Re; "
                         "spröde Werkstoffe: Rm)")
        elif worst is None:
            lamp.hide()
            return
        elif worst[0] > 1.0:
            if worst[4] == "Rm":
                lamp.setText(f"<span style='color:#e53935'>●</span> <b>Zugfestigkeit überschritten</b> – {worst[3]}: "
                             f"σ1 {de(worst[1])} {_us} &gt; Rm {de(worst[2])} {_us}. Spröder Werkstoff: Bruch zu erwarten.")
            else:
                lamp.setText(f"<span style='color:#e53935'>●</span> <b>Streckgrenze überschritten</b> – {worst[3]}: "
                             f"σ_vM {de(worst[1])} {_us} &gt; Re {de(worst[2])} {_us}. Lineare Rechnung dort ungültig "
                             f"(plastisch).")
        else:
            gelb = FF.ampel(1.0 / max(worst[0], 1e-12)) == "gelb"          # Q5: gleiche drei Stufen wie im Bericht
            lamp.setText(f"<span style='color:{'#f9a825' if gelb else '#43a047'}'>●</span> "
                         + ("Zugfestigkeit eingehalten" if worst[4] == "Rm" else "Streckgrenze eingehalten")
                         + (", aber geringe Reserve (Sicherheit unter 1,5)" if gelb else "")
                         + f" – größte Auslastung {_klein_zahl(100 * worst[0])} % ({worst[3]}: {worst[5]} {de(worst[1])} von "
                         f"{worst[4]} {de(worst[2])} {_us})")
        lamp.setToolTip("Größte Von-Mises-Spannung auf der Ergebnisfläche je Bauteil gegen die Streckgrenze Re des "
                        "Werkstoffs; bei spröden Werkstoffen die größte Hauptspannung S1 gegen die Zugfestigkeit Rm. "
                        "Spitzen an Singularitäten (scharfe Innenkanten) siehe Hinweise.")
        lamp.show()

    def _auto_bereich(self, ds, dn):
        """AB1: Standardskala eines Feldes (Datenbereich) ohne Einzelspitze; merkt die gekappte Spitze für Legende und Hinweis."""
        rng = ds.get_data_range(dn)
        self._skala_spitze = None
        if dn == CONTACT_STATUS_NAME or dn not in ds.point_data:
            return rng
        r, spitze = FF.robuster_bereich(ds.point_data[dn], *rng)
        if spitze is not None:
            self._skala_spitze = spitze
            self.statusBar().showMessage(f"Skala bis {r[1]:.4g} (99,5-%-Wert); Einzelspitze {spitze:.4g} außerhalb der Skala, "
                                         "gezeigt in der obersten Farbe (Skala von Hand: „Manuelle Skala“).")
        return r

    def _legende_grenzen_neu(self, bereich):
        """RW1 (AB1-Rest): Beschriftung der Felder unter/über der Skala („unter 0“, „über 100“, „Spitze bis …“) an die Skala
        `bereich` anpassen. Beim Ändern der Skalagrenzen blieb die Marke vom Aufbau stehen (Farbleiste bis 100 MPa, Marke „über 200“,
        z. B. Kontaktdruck: Aufbau mit 0 … 200, danach manuell 0 … 100)."""
        try:
            name = self.result_combo.currentText()
            if name == CONTACT_STATUS_NAME:                          # feste Klassen, keine Grenzfelder
                return
            eigen = self.use_custom_clim.isChecked()
            unten, oben = FF.manuelle_grenzfarben(name) if eigen else FF.farbgrenzen_farben(name)
            gr = FF.grenz_beschriftung(unten, oben, *bereich)
            # EX2 (N174): die Marke gilt für jede Größe mit gekappter Einzelspitze (vorher nur mit Grenzfarbe der Größe –
            # Kontaktdruck hat keine, die Marke fehlte nach dem Anpassen der Legende)
            if (not eigen and getattr(self, "_skala_spitze", None) is not None and FF.farbbereich(name) is None):
                gr["above_label"] = f"Spitze bis {self._skala_spitze:.4g}"
            for bar in list(getattr(self.plotter.scalar_bars, "_scalar_bar_actors", {}).values()):
                # EX4 (N181): eine Leiste, die ohne Grenzfarben aufgebaut wurde (Kontaktdruck mit Standardskala), hatte kein
                # Feld „über …“ – nach dem Umschalten auf die eigene Skala waren Werte darüber magenta, aber ohne Marke.
                # Jetzt das Feld einschalten, sobald die Skala eine Grenzfarbe hat, und ausschalten, wenn nicht mehr.
                if "below_label" in gr:
                    bar.SetDrawBelowRangeSwatch(True)
                    bar.SetBelowRangeAnnotation(gr["below_label"])
                elif eigen or unten is None:
                    bar.SetDrawBelowRangeSwatch(False)
                if "above_label" in gr:
                    bar.SetDrawAboveRangeSwatch(True)
                    bar.SetAboveRangeAnnotation(gr["above_label"])
                elif eigen or oben is None:
                    bar.SetDrawAboveRangeSwatch(False)
        except Exception as e:                                       # noqa: BLE001 – nur Beschriftung
            print(f"Legende nicht angepasst: {e}")

    def _sync_clim_fields(self, rng):
        """Felder der manuellen Skala mit Min/Max der aktuellen Ansicht vorbelegen (nur solange sie aus ist)."""
        if rng is None or self.use_custom_clim.isChecked():
            return
        lo, hi = float(rng[0]), float(rng[1])
        if not (np.isfinite(lo) and np.isfinite(hi)):
            return
        span = max(abs(lo), abs(hi), 1e-12)
        dec = int(min(6, max(1, 3 - np.floor(np.log10(span)))))      # ~4 signifikante Stellen
        f = 10.0 ** dec
        for sb, v in ((self.clim_min, np.floor(lo * f) / f), (self.clim_max, np.ceil(hi * f) / f)):
            sb.blockSignals(True)
            sb.setDecimals(dec)
            sb.setSingleStep(10.0 ** (np.floor(np.log10(span)) - 1))
            sb.setValue(v)
            sb.blockSignals(False)

    def on_cad_opacity_changed(self, value):
        if hasattr(self, 'slider_cad'):
            self.slider_cad.blockSignals(True)
            self.slider_cad.setValue(value)
            self.slider_cad.blockSignals(False)
        if hasattr(self, 'slider_cad_eval'):
            self.slider_cad_eval.blockSignals(True)
            self.slider_cad_eval.setValue(value)
            self.slider_cad_eval.blockSignals(False)
            
        opacity = value / 10.0
        alt_ = getattr(self, "_cad_deckkraft_alt", 10)
        self._cad_deckkraft_alt = value
        if value > 0 and alt_ == 0 and self.actors.get("results"):
            self._sicht_cad = True            # N43: wer die Ausgangsform wieder aufdreht, will sie auch in der Auswertung sehen
        if "cad" in self.actors:
            for act in self.actors["cad"]:
                act.GetProperty().SetOpacity(opacity)
            # Deckkraft 0: ausblenden statt unsichtbar im Transparenz-Durchlauf mitzuzeichnen (kostet Bildrate);
            # im Baum abgehakte Bauteile bleiben aus
            self._apply_cad_visibility()
        self.plotter.render()

    def on_voxel_opacity_changed(self, value):
        opacity = value / 10.0
        if "voxel" in self.actors:
            for act in self.actors["voxel"]:
                act.GetProperty().SetOpacity(opacity)
        self.plotter.render()
        
    def on_results_opacity_changed(self, value):
        opacity = value / 10.0
        if "results" in self.actors:
            for act in self.actors["results"]:
                act.GetProperty().SetOpacity(opacity)
        self.plotter.render()

    def update_clim_only(self, val=None):
        if not hasattr(self, 'warped_cad'):
            return
        self._lod_restore()                       # UI3: grobe Zwischenansicht (Drehen) nie stehen lassen, wenn sich Skala/Ergebnis ändert
            
        try:
            # Ignoriere Änderungen an den Zahlenfeldern, wenn die Checkbox aus ist
            sender = self.sender()
            if sender in [getattr(self, 'clim_min', None), getattr(self, 'clim_max', None)] and not self.use_custom_clim.isChecked():
                return
                
            active_scalar = UN.feld_anzeigename(self.result_combo.currentText())     # F16: Feld in Anzeigeeinheiten
            if self.use_custom_clim.isChecked():
                new_range = (self.clim_min.value(), self.clim_max.value())
            else:
                new_range = self.warped_cad.get_data_range(active_scalar)
                acts = self.actors.get("results")
                if acts and active_scalar in acts[0].mapper.dataset.point_data:      # Bereich der sichtbaren Fläche
                    new_range = self._auto_bereich(acts[0].mapper.dataset, active_scalar)
                new_range = FF.farbbereich(self.result_combo.currentText()) or new_range     # Q5: feste Skala der Festigkeitsfelder
                wb = self._wg_bereich() if hasattr(self, "_wg_bereich") else None            # AN1: Skala über alle Bilder der Wiedergabe
                if wb is not None and FF.farbbereich(self.result_combo.currentText()) is None:
                    new_range = wb
                self._sync_clim_fields(new_range)
                
            # Update main result actor
            if "results" in self.actors and len(self.actors["results"]) > 0:
                mapper = self.actors["results"][0].mapper
                mapper.scalar_range = new_range
                if self.use_custom_clim.isChecked():
                    unten, oben = FF.manuelle_grenzfarben(self.result_combo.currentText())
                    mapper.lookup_table.below_range_color = unten
                    mapper.lookup_table.above_range_color = oben
                else:
                    unten, oben = FF.farbgrenzen_farben(self.result_combo.currentText())
                    mapper.lookup_table.below_range_color = unten
                    mapper.lookup_table.above_range_color = oben
                    
            self._legende_grenzen_neu(new_range)                    # RW1: „über …“ der Legende passend zur neuen Skala
            # Update clip actors
            if hasattr(self, 'slice_clip_actor') and self.slice_clip_actor:
                self.slice_clip_actor.mapper.scalar_range = new_range
            if getattr(self, "_si_akt", None) is not None:          # SI1: Schnittfläche der Stellung
                self._si_akt.mapper.scalar_range = new_range
                
            self.plotter.render()
        except Exception as e:
            print(f"Skalengrenzen konnten nicht aktualisiert werden: {e}")   # OP3 (U137): deutsch

    def _results_on_cad_surface(self, voxel_mesh, scale):
        """Ergebnisfelder exakt (trilineare FE-Ansatzfunktionen) auf die CAD-Oberfläche übertragen.

        Wird pro Lösung nur EINMAL aufgebaut (Unterteilung, Interpolation, Normalen). Danach kostet eine
        andere Skalierung nur eine Punktverschiebung, eine andere Ergebnisart nur ein Farbwechsel.
        """
        key = (getattr(self, "_result_version", 0), len(self.cad_parts))
        cache = getattr(self, "_cad_result_cache", None)
        voll = self._voll_ergebnis(getattr(self, "computed_results", None))
        if (cache is not None and cache["key"] != key and getattr(self, "_cad_schritt_wechsel", False)
                and cache.get("voll") is voll and cache["voxel_mesh"] is voxel_mesh and cache["key"][1] == key[1]):
            # Wechsel zwischen Lastschritten DESSELBEN Lastfalls (KS6): Dreiecke der Fläche bleiben (sonst Aufbau je Schritt
            # ~0,7 s und von Schritt zu Schritt andere Dreiecke → keine Zwischenbilder), nur die Felder werden neu eingesetzt
            from src.physics.field_mapping import felder_neu_auf_flaeche
            surf = cache["surf"]
            surf.points = cache["base"]
            felder_neu_auf_flaeche(surf, voxel_mesh, cache["mapper"], float(self.pitch or 1.0),
                                   contact=(self.computed_results or {}).get("contact"))
            self._mapper_feldcache_freigeben()                  # SP1 (N10): alte Ergebnisfelder nicht festhalten
            self._safety_on_surface(surf)
            lod = cache.get("lod")
            if lod is not None and "_pid" in lod.point_data:
                pid = np.asarray(lod.point_data["_pid"])
                for n in list(surf.point_data.keys()):
                    lod.point_data[n] = np.asarray(surf.point_data[n])[pid]
            cache["key"], cache["scale"] = key, 0.0
        if cache is None or cache["key"] != key:
            import time
            t0 = time.time()
            from src.physics.field_mapping import build_result_surface
            # Je Bauteil: 1) grobe Grundunterteilung mit Budget, 2) wertabhängig dort verfeinern, wo sich die
            # Spannungen stark ändern (Kerben) – verhindert "Strahlen" entlang langer CAD-Dreiecke, 3) Felder mit den
            # Ansatzfunktionen DES Bauteils (Baugruppe: an Kontaktflächen liegen Voxel beider Bauteile übereinander),
            # Kontaktgrößen direkt aus den Kontaktpunkten. cad_raw = geschlossene Roh-Triangulierung (Schnittkonturen).
            prog = getattr(self, "_progress", None)
            prep, fut = None, getattr(self, "_prep_future", None)
            self._prep_future = None
            if fut is not None:
                try:
                    prep = fut.result()
                except Exception as e:  # noqa: BLE001 – nur Zeitersparnis, sonst neu unterteilen
                    print(f"Vorbereitete Ergebnisfläche nicht nutzbar ({e}) – wird neu unterteilt")
            sm = getattr(self, "_shared_mapper", None)
            surf, cad_raw, mapper = build_result_surface(
                [p["mesh"] for p in self.cad_parts], voxel_mesh, float(self.pitch or 1.0), sub_budget=600_000,
                contact=(self.computed_results or {}).get("contact"),
                progress=(lambda t: prog.step(text=t)) if prog is not None else None,
                mapper=sm[1] if sm is not None and sm[0] is voxel_mesh else None, prepared=prep)
            self._shared_mapper = (voxel_mesh, mapper)          # nächste Rechnung auf demselben Netz nutzt ihn mit
            self._mapper_feldcache_freigeben()                  # SP1 (N10): gemerkte Knotenfelder (GPU + Host) frei
            self._safety_on_surface(surf)                       # Q5: Sicherheit/Auslastung aus der interpolierten Spannung, nicht interpolieren
            # Keine Normalenberechnung: die CAD-Fläche wird flach schattiert (ebene Flächen identisch,
            # Farbverläufe bleiben weich). compute_normals(split_vertices) kostete mehrere Sekunden.
            cache = {"key": key, "surf": surf, "base": np.array(surf.points, copy=True), "scale": 0.0,
                     "lod": self._make_lod_mesh(surf), "cad_raw": cad_raw, "mapper": mapper, "voxel_mesh": voxel_mesh,
                     "voll": voll}
            self._cad_result_cache = cache
            print(f"CAD-Ergebnisfläche aufgebaut: {surf.n_cells} Dreiecke in {time.time() - t0:.2f}s")
        surf = cache["surf"]
        if cache["scale"] != scale:
            surf.points = cache["base"] + scale * np.asarray(surf.point_data["Verschiebung"])
            cache["scale"] = scale
            if cache.get("lod") is not None:
                cache["lod"].points = surf.points[cache["lod"].point_data["_pid"]]
        return surf

    def _temperatur_anzeige_begrenzen(self, mesh):
        """WR1 (TW1-Rest): Rapid rechnet die Temperatur an allen Knoten der Randzellen; Knoten AUSSERHALB des Materials setzen das
        Feld nur rechnerisch fort (Prüfbaugruppe, Motor 70 °C: Knoten bis 76,9 °C, Löser im Material 70,000 °C). Die CAD-Ergebnisfläche
        interpoliert an Punkten im Material und bleibt richtig (70,001 °C); die Voxelansicht und der Schnitt zeigen aber die
        Knoten selbst. Dort werden Temperatur und ΔT auf den Bereich begrenzt, den der Löser im Material ermittelt hat (Knoten
        voller Zellen, feste Knoten, Punkte der CAD-Flächen: waerme_info t_min … t_max). Nur Anzeigekopie – das Knotenfeld der
        Rechnung (Wärmedehnung, CAD-Fläche, Messung) bleibt unverändert."""
        wi = (getattr(self, "computed_results", None) or {}).get("waerme_info") or {}
        lo, hi = wi.get("t_min"), wi.get("t_max")
        if mesh is None or lo is None or hi is None:
            return
        bezug = 0.0
        if "Temperaturänderung ΔT (K)" in mesh.point_data and "Temperatur (°C)" in mesh.point_data:
            T_ = np.asarray(mesh.point_data["Temperatur (°C)"], dtype=np.float64)
            d_ = np.asarray(mesh.point_data["Temperaturänderung ΔT (K)"], dtype=np.float64)
            ok = np.isfinite(T_) & np.isfinite(d_)
            if ok.any():
                bezug = float(np.median(T_[ok] - d_[ok]))                 # Bezugstemperatur der Rechnung
        for name, versatz in (("Temperatur (°C)", 0.0), ("Temperaturänderung ΔT (K)", -bezug)):
            if name in mesh.point_data:
                v = np.asarray(mesh.point_data[name], dtype=np.float64)
                mesh.point_data[name] = np.clip(v, float(lo) + versatz, float(hi) + versatz)   # neues Feld, kein Schreiben in die Quelle

    def _mapper_feldcache_freigeben(self):
        """SP1 (N10): Der Feld-Mapper merkt sich beim Übertragen die Knotenfelder (GPU-Kopie + Verweis auf das Host-Feld,
        bis 1 GiB). Der Verweis hielt die Felder früherer Rechnungen und Lastfälle am Leben (Messung Kragbalken 1,25 Mio.
        Voxel: Feldspeicher 364 → 1060 MB nach dem Ablegen von 3 Lastfällen). Nach dem Aufbau der Ergebnisfläche braucht
        sie niemand mehr; Schnitte füllen den Speicher bei Bedarf wieder."""
        sm = getattr(self, "_shared_mapper", None)
        cache = getattr(self, "_cad_result_cache", None) or {}
        for m in (sm[1] if sm else None, cache.get("mapper")):
            if m is not None:
                try:
                    m.release_cache()
                except Exception:                           # noqa: BLE001 – Aufräumen darf nie stören
                    pass

    def _start_result_surface_prep(self, meshes):
        """Roh-Fläche und Grundunterteilung der Ergebnisfläche im Hintergrund (hängen nicht von den Ergebnissen ab,
        Messhalterung ~2 s). Eigene Kopien der Bauteilnetze: VTK im Thread nur mit eigenen Daten, nie mit Fenstern."""
        self._prep_future = None
        if not meshes:
            return
        try:
            import concurrent.futures
            from src.physics.field_mapping import prepare_result_surface
            copies = [m.copy(deep=True) for m in meshes]
            if getattr(self, "_prep_pool", None) is None:
                self._prep_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            self._prep_future = self._prep_pool.submit(prepare_result_surface, copies, float(self.pitch or 1.0), 600_000)
        except Exception as e:  # noqa: BLE001 – nur Zeitersparnis
            print(f"Ergebnisfläche nicht vorbereitet ({e})")

    # ------------------------------------------------------------------ Grobe Darstellung beim Drehen (LOD)
    LOD_MIN_CELLS = 400_000          # darunter ist die volle Fläche flüssig genug
    LOD_DIVISIONS = 300              # Rasterzellen entlang der längsten Achse (~10x weniger Dreiecke)

    def _make_lod_mesh(self, surf):
        """Vereinfachte Ergebnisfläche (Quadric Clustering, ~1 s) für flüssiges Drehen/Schieben großer Netze.
        Nutzt Punkte der vollen Fläche (_pid) → alle Ergebnisfelder bleiben erhalten, Skalierung bleibt synchron."""
        if surf is None or surf.n_cells < self.LOD_MIN_CELLS:
            return None
        try:
            src = surf.copy(deep=False)
            if not src.is_all_triangles:
                src = src.triangulate()
            src.point_data["_pid"] = np.arange(src.n_points, dtype=np.int64)
            b = np.array(src.bounds).reshape(3, 2)
            ext = np.maximum(b[:, 1] - b[:, 0], 1e-12)
            div = np.maximum(1, np.round(self.LOD_DIVISIONS * ext / ext.max())).astype(int)
            qc = vtk.vtkQuadricClustering()
            qc.SetInputData(src)
            qc.SetAutoAdjustNumberOfDivisions(False)
            qc.SetNumberOfDivisions(*[int(d) for d in div])
            qc.UseInputPointsOn()
            qc.CopyCellDataOff()
            qc.Update()
            lod = pv.wrap(qc.GetOutput())
            return lod if 0 < lod.n_cells < 0.7 * surf.n_cells and "_pid" in lod.point_data else None
        except Exception as e:
            print(f"LOD nicht möglich: {e}")
            return None

    def _remove_lod_actor(self):
        t = getattr(self, "_lod_timer", None)
        if t is not None:
            t.stop()
        la = getattr(self, "_lod_actor", None)
        if la is not None:
            self.plotter.renderer.RemoveActor(la)
        self._lod_actor = None
        self._lod_active = False

    def _build_lod_actor(self, surf, cad_mode):
        self._remove_lod_actor()
        if cad_mode:
            cache = getattr(self, "_cad_result_cache", None)
            lod = cache.get("lod") if cache and cache.get("surf") is surf else None
        else:
            lod = self._make_lod_mesh(surf)
        if lod is None:
            return
        m = vtk.vtkPolyDataMapper()
        m.SetInputData(lod)
        la = vtk.vtkActor()
        la.SetMapper(m)
        la.SetPickable(False)
        la.SetVisibility(False)
        self.plotter.renderer.AddActor(la)
        self._lod_actor = la

    def _lod_begin(self, *args):
        t = getattr(self, "_lod_timer", None)
        if t is not None:
            t.stop()
        if getattr(self, "_lod_active", False):
            return
        la = getattr(self, "_lod_actor", None)
        acts = self.actors.get("results")
        if la is None or not acts or not acts[0].GetVisibility():
            return
        src = acts[0]
        sm, lm = src.GetMapper(), la.GetMapper()
        # Darstellung exakt übernehmen (Ergebnisart, Skala, Farbtabelle, Deckkraft, Schnittebenen)
        lm.SetLookupTable(sm.GetLookupTable())
        lm.SetScalarRange(sm.GetScalarRange())
        # FIX: der Haupt-Mapper färbt nach dem AKTIVEN Feld seines Netzes (UsePointData); auf der groben
        # Fläche war keines aktiv → grau. Daher das Feld explizit per Namen wählen.
        name = getattr(self, "active_scalar", None) or sm.GetArrayName()      # aktuell gewählte Ergebnisart
        lod_ds = lm.GetInput()
        if name and lod_ds is not None and lod_ds.GetPointData().HasArray(name):
            lod_ds.GetPointData().SetActiveScalars(name)
        lm.SetScalarModeToUsePointFieldData()
        lm.SelectColorArray(name)
        lm.SetColorMode(sm.GetColorMode())
        lm.SetScalarVisibility(sm.GetScalarVisibility())
        lm.SetInterpolateScalarsBeforeMapping(sm.GetInterpolateScalarsBeforeMapping())
        lm.RemoveAllClippingPlanes()
        planes = sm.GetClippingPlanes()
        if planes is not None:
            for i in range(planes.GetNumberOfItems()):
                lm.AddClippingPlane(planes.GetItem(i))
        if self.clip_action_btn.isChecked() and lm.GetNumberOfClippingPlanes() == 0:
            # Schnittansicht: die volle Fläche ist bereits exakt (CPU) geschnitten, die grobe Fläche nicht
            lm.AddClippingPlane(self.clip_plane)
        la.SetProperty(src.GetProperty())
        la.SetVisibility(True)
        src.SetVisibility(False)
        self._lod_active = True

    def _lod_end(self, *args):
        if not getattr(self, "_lod_active", False):
            return
        if getattr(self, "_lod_timer", None) is None:
            self._lod_timer = QTimer(self)
            self._lod_timer.setSingleShot(True)
            self._lod_timer.timeout.connect(self._lod_restore)
        self._lod_timer.start(150)        # kurz warten: Mausrad-Schritte nicht jedes Mal voll zeichnen

    def _lod_restore(self):
        if not getattr(self, "_lod_active", False):
            return
        self._lod_active = False
        la = getattr(self, "_lod_actor", None)
        if la is not None:
            la.SetVisibility(False)
        acts = self.actors.get("results")
        if acts and self.tabs.currentIndex() == 1:
            acts[0].SetVisibility(True)
        self.plotter.render()

    def _install_interaction_observers(self, style):
        style.AddObserver("StartInteractionEvent", self._lod_begin)
        style.AddObserver("EndInteractionEvent", self._lod_end)
        self._linksklick_einrichten(style)                        # B1: Auswahl per Linksklick (fenster/auswahl.py)

    # ------------------------------------------------------------------ Hover-Hervorhebung (Setup)
    def _schedule_hover(self, pos):
        """Flächensuche erst, wenn die Maus kurz ruht (vorher bei JEDER Mausbewegung: ~180 ms bei 480 Flächen)."""
        self._hover_pos = pos
        if getattr(self, "_hover_timer", None) is None:
            self._hover_timer = QTimer(self)
            self._hover_timer.setSingleShot(True)
            self._hover_timer.timeout.connect(self._do_hover)
        self._hover_timer.start(40)

    def _face_index(self):
        """B3: Flächennetz je Bauteil (Zellfeld „face_id“ + Zell-Locator, `geometry.flaechennetz`), einmal je Modell.
        Rückgabe: (Liste der FlaechenNetz je Bauteil, Zell-Locator je Anzeige-Netz für den Picker)."""
        from src.geometry.flaechennetz import FlaechenNetz
        key = tuple(id(p["shape"]) for p in self.cad_parts)
        idx = getattr(self, "_face_idx_cache", None)
        if idx is None or idx[0] != key:
            netze = [FlaechenNetz(p["shape"]) if p.get("shape") is not None else None for p in self.cad_parts]
            # Zell-Locator je Anzeige-Netz: der Picker testet sonst JEDES Dreieck (~50 ms bei 360 Tsd.)
            locators = []
            for act in self.actors.get("cad", []):
                ds = act.GetMapper().GetInput()
                if ds is not None and ds.GetNumberOfPolys() > 0:
                    loc = vtk.vtkStaticCellLocator()
                    loc.SetDataSet(ds)
                    loc.BuildLocator()
                    locators.append(loc)
            idx = (key, netze, locators)
            self._face_idx_cache = idx
        return idx[1:]

    def _do_hover(self):
        if not self.cad_parts or self.tabs.currentIndex() == 1:
            return
        pos = self._hover_pos
        netze, locators = self._face_index()
        cad = self.actors.get("cad", [])
        picker = self._cad_picker(pos[0], pos[1])               # FW1: gleicher Pick wie der Klick (Hervorhebung = Treffer)
        if picker is None:
            return
        point = picker.GetPickPosition()
        try:
            # getroffenes Bauteil (zwei Akteure je Bauteil: Fläche, Kanten); nur dessen Flächennetz durchsuchen
            akt = picker.GetActor()
            teil = next((i // 2 for i, a in enumerate(cad) if a is akt), None)
            if teil is None or teil >= len(netze) or netze[teil] is None:
                return
            fn = netze[teil]
            face_i = fn.flaeche_an(self._ohne_versatz(point, akt))      # Explosion im Setup: Versatz zurückrechnen
            if face_i is None:
                return
            marke = (teil, face_i)
            if getattr(self, "last_hovered_face", None) != marke:
                self.last_hovered_face = marke
                if getattr(self, 'hover_actor', None):
                    self.plotter.remove_actor(self.hover_actor)
                self.hover_actor = self.plotter.add_mesh(
                    fn.auszug(face_i), color="orange", opacity=0.4, show_edges=True, line_width=4,
                    edge_color="orange", pickable=False, reset_camera=False)
                self.hover_actor.SetPosition(*self._versatz_teil(teil))
                self.plotter.render()
        except Exception:
            pass

    @staticmethod
    def _anzeige_felder(ds):
        """F16: Ergebnisfelder mit Einheit im Namen (Spannung MPa, Verschiebung mm) als Spiegelfelder in der Anzeigeeinheit
        ergänzen („Spannung Von-Mises (GPa)“). Die Felder mit dem internen Namen bleiben unverändert – alles, was mit
        ihnen rechnet (Sicherheit, Schnittkräfte, Export, Vergleich), sieht weiter mm, N, MPa. Im Standardsystem: nichts."""
        if ds is None or UN.ist_standard():
            return
        for name in list(ds.point_data.keys()):
            art = UN.feld_art(name)
            if art is None:
                continue
            arr = np.asarray(ds.point_data[name])
            if arr.ndim == 1 and arr.dtype.kind == "f":
                ds.point_data[UN.feld_anzeigename(name)] = (arr * UN.faktor(art)).astype(arr.dtype, copy=False)

    def _switch_result_scalar(self):
        """Nur die Ergebnisart wechseln: Farben/Skala am bestehenden Actor setzen, keine Geometrie neu bauen."""
        self._lod_restore()                              # UI3: sonst bliebe die grobe Zwischenansicht mit der alten Ergebnisart stehen
        name = self.result_combo.currentText()
        actor = self.actors["results"][0]
        mapper = actor.mapper
        ds = mapper.dataset
        dn = UN.feld_anzeigename(name)                   # F16: gefärbt wird das Feld in Anzeigeeinheiten
        if dn not in ds.point_data:
            return False
        ds.set_active_scalars(dn)
        mapper.array_name = dn
        mapper.scalar_map_mode = "point"
        cmap_name = self._cmap_for(name)
        if name == CONTACT_STATUS_NAME or getattr(self, "active_scalar", None) == CONTACT_STATUS_NAME:
            # drei feste Farben statt Farbverlauf (Doku 34 § 4) → voller Neuaufbau mit eigener Legende; XS1: auch beim Wechsel
            # VOM Status weg, sonst behielt die nächste Größe die drei Stufen (Exact: Kontaktspalt in 3 Farben)
            return False
        mapper.lookup_table.cmap = cmap_name
        self.cmap_name = cmap_name
        self._apply_color_steps()
        if self.use_custom_clim.isChecked():
            mapper.scalar_range = (self.clim_min.value(), self.clim_max.value())
        else:
            mapper.scalar_range = FF.farbbereich(name) or self._auto_bereich(ds, dn)
            self._sync_clim_fields(mapper.scalar_range)
        if self.use_custom_clim.isChecked():
            unten, oben = FF.manuelle_grenzfarben(name)
        else:
            unten, oben = FF.farbgrenzen_farben(name)              # Q5: Festigkeitsfelder, kritische Seite magenta
        lut = mapper.lookup_table
        lut.below_range_color, lut.above_range_color = unten, oben
        self._remove_result_scalar_bars()
        # EX4 (N181): auch bei eigener Skala mit Grenzwert („über 10“ statt nur „über“, gleiche Regel wie RW1/AB1)
        gr = FF.grenz_beschriftung(unten, oben, *mapper.scalar_range)
        self.plotter.add_scalar_bar(title=self._bar_titel(dn), mapper=mapper, **gr)
        self._apply_plot_text_color()
        self._sync_section_colors()
        self.active_scalar = name
        self.cmap_name = cmap_name
        if getattr(self, "mesh_kwargs", None):
            self.mesh_kwargs["scalars"] = dn
            self.mesh_kwargs["cmap"] = cmap_name
        self._refresh_result_overlays()
        self.plotter.render()
        return True

    def _remove_result_scalar_bars(self):
        """Alle Farbbalken außer dem der Topologie-Form entfernen. (Bis v3.15.0: remove_scalar_bar() ohne Titel – bei
        zwei Balken wirft PyVista einen Fehler, der verschluckt wurde → die Legenden stapelten sich.)"""
        for t in list(getattr(self.plotter, "scalar_bars", {}).keys()):
            if not t.startswith("Topologie:"):
                try:
                    self.plotter.remove_scalar_bar(t, render=False)
                except Exception:                        # noqa: BLE001
                    pass

    def update_results_visualization(self, val=None):
        """Ergebnisanzeige aktualisieren; U120: eine eingeschaltete Explosion (Kopien je Bauteil) folgt dem aktuellen Schritt/Feld,
        nicht dem beim Einschalten."""
        r = self._update_results_visualization_innen(val)
        if self._exploding() or self.actors.get("explode"):
            self._apply_explosion()
        self._temperatur_konstant_pruefen()
        self._kontakt_unwirksam_pruefen()             # KT3 (N91)
        if (not getattr(self, "_st_intern", False) and hasattr(self, "_schritt_abspiel_sync")
                and getattr(self, "_wg", None) is None and self._st_aktiv() is None):   # steht eine Stellung im Bild: bleibt
            # ST1 (N86): ohne „Zwischenbilder“ hängen die Bilder des Reglers von der angezeigten Größe ab – nachführen, auch
            # wenn die Größe ohne Signal gesetzt wurde (nach der Rechnung)
            try:
                self._schritt_abspiel_sync()
            except Exception as e:                     # noqa: BLE001 – Anzeigehilfe
                print(f"Regler nicht nachgeführt: {e}")
        self._ergebnis_je_reiter()                     # TB2 (N54): Ergebnisbild und Skala nur in Rechnen/Ergebnisse/Bericht
        return r

    def kontakt_unwirksam_text(self):
        """KT3 (N91): Text, wenn die gewählte Kontaktgröße im angezeigten Schritt nichts zu zeigen hat, sonst None.
        Kein Kontaktpunkt (Kontakt fand im Suchabstand keine Fläche) → alle Kontaktgrößen; Kontakt offen (Druck und
        Reibspannung überall < 1 Pa, kein Punkt geschlossen) → Druck, Reibspannung und Status (der Spalt bleibt
        aussagekräftig). Vorher zeigte das Bild Rauschen über die ganze Skala (Max 4,0e−105 MPa, B7-Vorlauf)."""
        name = self.result_combo.currentText() if getattr(self, "result_combo", None) is not None else ""
        if name not in CONTACT_RESULT_NAMES and name != CONTACT_STATUS_NAME:
            return None
        if self._praezise_anzeige_aktiv():
            return None
        c = (getattr(self, "computed_results", None) or {}).get("contact") or {}
        p = np.asarray(c.get("pressure", []), dtype=np.float64)
        if not len(p):
            return ("Kein Kontakt wirksam – der Kontakt hat im Suchabstand keine Kontaktfläche gefunden "
                    "(Meldung „Kontakt ohne Kontaktfläche“). Suchabstand im Kontakt prüfen.")
        if name.startswith("Kontaktspalt"):
            return None
        sh = np.asarray(c.get("shear", np.zeros(0)), dtype=np.float64)
        st = np.asarray(c.get("status", np.zeros(0)))
        if (np.any(np.abs(p) > KONTAKT_NULL_MPA) or (len(sh) and np.any(np.abs(sh) > KONTAKT_NULL_MPA))
                or (len(st) and np.any(st > 0))):
            return None
        return "Kein Kontakt wirksam in diesem Schritt – die Kontaktflächen berühren sich nicht (Kontaktdruck 0)."

    def _kontakt_unwirksam_pruefen(self):
        """KT3 (N91): bei unwirksamem Kontakt Hinweis ins Bild und feste Skala 0 … 1 (eine ruhige Farbe) statt Rauschen."""
        try:
            text = self.kontakt_unwirksam_text()
            try:
                self.plotter.remove_actor(KONTAKT_UNWIRKSAM_TEXT, render=False)
            except Exception:                          # noqa: BLE001 – Text war nicht da
                pass
            if text is None:
                return False
            acts = self.actors.get("results") or []
            if not self.use_custom_clim.isChecked():
                for a in acts:
                    a.mapper.scalar_range = (0.0, 1.0)
                for bar in getattr(self.plotter, "scalar_bars", {}).values():
                    bar.SetTitle("kein Kontakt wirksam")
            for a in self.actors.get("minmax", []):          # „Max 2,1e−18 MPa“ wäre Rauschen (Marken entstehen je Bild neu)
                a.SetVisibility(False)
            self.plotter.add_text(text, position="upper_edge", font_size=11, name=KONTAKT_UNWIRKSAM_TEXT, render=False,
                                  color="black" if getattr(self, "_bg_is_white", False) else "white")
            self.plotter.render()
            return True
        except Exception:                              # noqa: BLE001 – Anzeigehilfe darf nie stören
            return False

    def _temperatur_konstant_pruefen(self):
        """TB2 (N62): Ist die Temperatur überall (fast) gleich, steht in der Skala nur Rauschen unter 0,01 K, das die ganze Farbskala
        füllt (bunte Fläche bei „23,00 … 23,00“). Dann feste Spanne ±0,5 K um den Wert (eine ruhige Mittelfarbe) und der Hinweis
        „Temperatur überall 23,0 °C“ im Titel der Skala. Gilt für Rapid und Exact; eine vom Nutzer gesetzte Skala bleibt."""
        try:
            acts = self.actors.get("results")
            if not acts or self.use_custom_clim.isChecked() or not self.result_combo.currentText().startswith("Temperatur (°C)"):
                return False
            lo, hi = acts[0].mapper.scalar_range
            if not (hi - lo < KONSTANT_SPANNE_K):
                return False
            mitte = 0.5 * (lo + hi)
            for a in acts:
                a.mapper.scalar_range = (mitte - 0.5, mitte + 0.5)
            mitte_text = f"{mitte:.1f}".replace(".", ",")
            for bar in getattr(self.plotter, "scalar_bars", {}).values():
                bar.SetTitle(f"Temperatur überall {mitte_text} °C" + (" – Exact" if self._praezise_anzeige_aktiv() else ""))
            self._sync_clim_fields((mitte - 0.5, mitte + 0.5))
            self.plotter.render()
            return True
        except Exception:                              # noqa: BLE001 – Anzeigehilfe darf nie stören
            return False

    def _update_results_visualization_innen(self, val=None):
        if self._praezise_anzeige_aktiv():             # PR7: Modus Exact zeigt das Tet10-Ergebnis (fenster/praezise.py)
            return self._praezise_visualisierung(val)
        # FIX: nach "Neues Projekt" ist computed_displacements None und es gibt kein Voxelnetz → Absturz
        if getattr(self, "computed_displacements", None) is None or not self.actors.get("voxel"):
            return
        if self.actors.get("topology"):                # Topologie-Vorschau weg, Ergebnis zeigen (v3.15.1)
            self.set_topology_visible(False)

        scale = self.scale_spinbox.value()
        cad_mode = getattr(self, "cad_result_checkbox", None) is not None and self.cad_result_checkbox.isChecked() and bool(self.cad_parts)
        geom_key = (getattr(self, "_result_version", 0), scale, cad_mode, self.clip_action_btn.isChecked())

        # Schneller Pfad: nur die Ergebnisart hat sich geändert → nur Farben tauschen (vorher: komplette
        # Neuberechnung inkl. CAD-Abbildung, ~60 s bei 1 Mio. Voxeln)
        if (self.sender() is self.result_combo and getattr(self, "_geom_key", None) == geom_key
                and self.actors.get("results") and getattr(self, "active_scalar", None) != CONTACT_STATUS_NAME):
            if self._switch_result_scalar():
                return

        # Schneller Pfad: nur die Skalierung hat sich geändert → Punkte der Ergebnisfläche verschieben (Roadmap A6).
        # Vorher wurde jedes Mal das ganze Voxelvolumen verformt und die Oberfläche neu herausgelöst.
        prev_key = getattr(self, "_geom_key", None)
        if (prev_key is not None and prev_key[0] == geom_key[0] and prev_key[2:] == geom_key[2:]
                and self.actors.get("results") and getattr(self, "result_surface", None) is not None
                and getattr(self, "active_scalar", None) == self.result_combo.currentText()):
            self._messungen_bei_skalierung_loeschen()          # ME1 (N110 a): Messpunkte bleiben
            self._set_deformation_factor(scale)
            self._geom_key = geom_key
            self._refresh_result_overlays()
            self.plotter.render()
            return
        if getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)              # neue Geometrie/Lösung: Animation beenden

        # Messpunkte löschen, da sich das Netz/Skalierung ändert und sie sonst schweben
        self.clear_measurements()
        
        # Voxel Mesh holen (die un-verformte Version)
        voxel_mesh = self.actors["voxel"][0].mapper.GetInput()
        
        # Verschiebungen anwenden (NUR als Daten, mesh bleibt im Originalzustand)
        # F21: "Verschiebung" (Vektor) liegt im Rahmen wie das Netz (Verformung, Schnitt, Pfad); die Komponenten X/Y/Z
        # der Anzeige im Modellsystem (computed_displacements, GF.ergebnis_ins_modell)
        disp_vectors = np.asarray(self._disp_frame()).reshape(-1, 3)
        disp_model = np.asarray(self.computed_displacements).reshape(-1, 3)
        voxel_mesh.point_data["Verschiebung"] = disp_vectors
        
        # Betrag (Magnitude) berechnen für Farbkarte (ECHTE, UNSKALIERTE Werte!)
        disp_mag = np.linalg.norm(disp_vectors, axis=1)
        voxel_mesh.point_data["Verschiebung (mm)"] = disp_mag
        for k, ax_ in enumerate("XYZ"):                     # Richtungskomponenten (ab v3.16.0)
            voxel_mesh.point_data[f"Verschiebung {ax_} (mm)"] = disp_model[:, k]
        voxel_mesh.point_data[ROTATION_NAME] = self._rotation_field(voxel_mesh, disp_vectors)
        
        # Zuweisung der genauen extrapolierten Knoten-Spannungen direkt auf die Point-Data!
        if "nodal_stress_vm" in self.computed_results:
            voxel_mesh.point_data["Spannung Von-Mises (MPa)"] = self.computed_results["nodal_stress_vm"]
            voxel_mesh.point_data["Spannung Worst Principal (MPa)"] = self.computed_results["nodal_stress_wp"]
            voxel_mesh.point_data["Spannung XX (MPa)"] = self.computed_results["nodal_stress_xx"]
            voxel_mesh.point_data["Spannung YY (MPa)"] = self.computed_results["nodal_stress_yy"]
            voxel_mesh.point_data["Spannung ZZ (MPa)"] = self.computed_results["nodal_stress_zz"]
            voxel_mesh.point_data["Dehnung Von-Mises (%)"] = self.computed_results["nodal_strain_vm"]
            voxel_mesh.point_data["Dehnung Worst Principal (%)"] = self.computed_results["nodal_strain_wp"]
            voxel_mesh.point_data["Dehnung XX (%)"] = self.computed_results["nodal_strain_xx"]
            voxel_mesh.point_data["Dehnung YY (%)"] = self.computed_results["nodal_strain_yy"]
            voxel_mesh.point_data["Dehnung ZZ (%)"] = self.computed_results["nodal_strain_zz"]
            for key, name in EXTRA_NODAL_FIELDS:
                if key in self.computed_results:
                    voxel_mesh.point_data[name] = self.computed_results[key]
                elif name in voxel_mesh.point_data:          # z.B. Kontaktfelder einer früheren Rechnung
                    voxel_mesh.point_data.remove(name)
            self._add_contact_status(voxel_mesh)
            self._add_safety_fields(voxel_mesh)
            self._sync_result_combo()
        else:
            voxel_mesh.cell_data["Spannung Von-Mises (MPa)"] = self.computed_results["stress_vm"]
            voxel_mesh.cell_data["Spannung Worst Principal (MPa)"] = self.computed_results["stress_wp"]
            voxel_mesh.cell_data["Spannung XX (MPa)"] = self.computed_results.get("stress_xx", self.computed_results["stress_vm"])
            voxel_mesh.cell_data["Spannung YY (MPa)"] = self.computed_results.get("stress_yy", self.computed_results["stress_vm"])
            voxel_mesh.cell_data["Spannung ZZ (MPa)"] = self.computed_results.get("stress_zz", self.computed_results["stress_vm"])
            voxel_mesh.cell_data["Dehnung Von-Mises (%)"] = self.computed_results["strain_vm"]
            voxel_mesh.cell_data["Dehnung Worst Principal (%)"] = self.computed_results["strain_wp"]
            voxel_mesh = voxel_mesh.cell_data_to_point_data()
        
        self._anzeige_felder(voxel_mesh)                 # F16: Spiegelfelder in den gewählten Einheiten (Standard: keine)

        # Welches Resultat wollen wir anzeigen?
        active_scalar = self.result_combo.currentText()
        if active_scalar not in voxel_mesh.point_data:
            # z.B. neue Ergebnisgröße, die dieses Ergebnis (ältere Berechnung) nicht enthält
            self.result_combo.blockSignals(True)
            self.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
            self.result_combo.blockSignals(False)
            active_scalar = self.result_combo.currentText()

        # Auf Wunsch des Users: CAD-Netz ignorieren und das pure Voxel-Netz anzeigen!
        # Kein Smoothing, kein Mapping -> 100% korrekte, nicht-gedämpfte physikalische Resultate.
        
        # Das Voxel-Netz verformen
        warped_mesh = voxel_mesh.warp_by_vector("Verschiebung", factor=scale)
        
        import pyvista as pv
        warped_surface = None
        # Darstellung auf der echten CAD-Oberfläche: keine künstlichen Treppenstufen-Kerben
        if cad_mode:
            try:
                warped_surface = self._results_on_cad_surface(voxel_mesh, scale)
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.statusBar().showMessage(f"CAD-Darstellung nicht möglich ({e}) – zeige Voxel-Oberfläche.")
        if warped_surface is not None and cad_mode:
            self._safety_on_surface(warped_surface)      # Q5: Festigkeitsfelder passend zum aktuellen Werkstoff (Cache enthält sie vom Aufbau)
        self._temperatur_anzeige_begrenzen(warped_mesh)  # WR1: Schnitt zeigt die Knoten außerhalb des Materials nicht über/unter
        if warped_surface is None:
            # Voxel-Oberfläche extrahieren (nur in der Voxel-Ansicht nötig)
            warped_surface = warped_mesh.extract_surface(algorithm='dataset_surface')
            warped_surface = warped_surface.compute_normals(auto_orient_normals=True, split_vertices=False)
            self._temperatur_anzeige_begrenzen(warped_surface)
        self._anzeige_felder(warped_surface)             # F16 (CAD-Fläche stammt aus dem Cache und hat die Felder nur intern)

        # Altes Resultat löschen. Stand schon ein Ergebnis im Bild, bleibt der Ausschnitt des Nutzers (KS6): nach dem Laden eines
        # Projekts steht pyvista-seitig camera_set auf False, add_mesh(reset_camera=None) stellte dann bei JEDEM Schrittwechsel
        # die ganze Ansicht neu ein
        hatte_ergebnis = bool(self.actors.get("results"))
        if "results" in self.actors:
            for act in self.actors["results"]:
                self.plotter.remove_actor(act)
        self._remove_lod_actor()
                
        # Alte Schnittfläche löschen (wird mit den neuen Farben/Skalierung neu aufgebaut)
        self._remove_section_cap()
                
        # cmap auswählen (Jet für Verschiebung, Turbo für Spannungen, drei Farben für den Kontaktstatus)
        cmap_name = self._cmap_for(active_scalar)
        
        # State für Clipping speichern (die Felder liegen bereits als Punktdaten vor)
        self.solid_result_mesh = warped_mesh      # verformtes Voxelnetz (Schnitt in der Voxelansicht)
        self.result_surface = warped_surface      # angezeigte Ergebnisfläche (CAD-Oberfläche oder Voxelhülle)
        self.result_cad_mode = bool(cad_mode and getattr(self, "_cad_result_cache", None) is not None
                                    and self._cad_result_cache.get("surf") is warped_surface)
        self.warped_cad = warped_surface
        self.active_scalar = active_scalar
        self.cmap_name = cmap_name
                
        # Neues Resultat hinzufügen (ohne Kanten/Dreiecke, nur glatte Farben)
        anz_name = UN.feld_anzeigename(active_scalar)    # F16: Feld in Anzeigeeinheiten färben, Schlüssel bleibt intern
        mesh_kwargs = {
            "scalars": anz_name,
            "cmap": cmap_name,
            "show_edges": False,
            "smooth_shading": not cad_mode,   # CAD-Fläche: flach schattiert (keine teure Normalenberechnung)
            "interpolate_before_map": True
        }
        
        if self.use_custom_clim.isChecked() and active_scalar != CONTACT_STATUS_NAME:
            mesh_kwargs["clim"] = (self.clim_min.value(), self.clim_max.value())
            for k, c in zip(("below_color", "above_color"), FF.manuelle_grenzfarben(active_scalar)):
                if c:
                    mesh_kwargs[k] = c
        elif FF.farbbereich(active_scalar) is not None:        # Q5: Festigkeitsfelder mit fester Skala (Rot = kritisch)
            mesh_kwargs["clim"] = FF.farbbereich(active_scalar)
            for k, c in zip(("below_color", "above_color"), FF.farbgrenzen_farben(active_scalar)):
                if c:
                    mesh_kwargs[k] = c
        elif active_scalar != CONTACT_STATUS_NAME and anz_name in warped_surface.point_data:
            r_ = self._auto_bereich(warped_surface, anz_name)          # AB1: Einzelspitze kappt die Standardskala
            if self._skala_spitze is not None:
                mesh_kwargs["clim"] = r_
                mesh_kwargs["above_color"] = FF.UEBERSCHRITTEN
        if active_scalar == CONTACT_STATUS_NAME:
            mesh_kwargs.update(clim=(-0.5, 2.5), n_colors=3, interpolate_before_map=False, nan_color="#5a5a5a",
                               annotations=CONTACT_STATUS_LABELS)

        self.mesh_kwargs = mesh_kwargs # Für den Clipper speichern
        

        
        sb_args = {"title": bar_title(anz_name)}
        if "below_color" in mesh_kwargs or "above_color" in mesh_kwargs:
            _cl = mesh_kwargs.get("clim")
            sb_args.update(FF.grenz_beschriftung(mesh_kwargs.get("below_color"), mesh_kwargs.get("above_color"),
                                                 *(_cl if _cl else (None, None))))
        if (self.use_custom_clim.isChecked() is False and getattr(self, "_skala_spitze", None) is not None
                and "above_color" in mesh_kwargs and FF.farbbereich(active_scalar) is None):
            sb_args["above_label"] = f"Spitze bis {self._skala_spitze:.4g}"     # AB1: Einzelspitze außerhalb der Skala
        if active_scalar == CONTACT_STATUS_NAME:
            sb_args.update(n_labels=0)                     # nur die Beschriftungen offen / haftet / gleitet
        actor_warped = self.plotter.add_mesh(
            warped_surface,
            show_scalar_bar=True,
            scalar_bar_args=sb_args,
            **({"reset_camera": False} if hatte_ergebnis else {}),
            **{k: v for k, v in mesh_kwargs.items() if k != "annotations"},
            **({"annotations": mesh_kwargs["annotations"]} if "annotations" in mesh_kwargs else {})
        )
        try:
            actor_warped.mapper.Update()         # ohne Zurücksetzen der Kamera wird nicht sofort gezeichnet: GetInput() sonst leer
        except Exception:                        # noqa: BLE001 – nur Absicherung für Zugriffe auf die Mapper-Eingabe
            pass
        self.actors["results"] = [actor_warped]
        self._deform_factor = float(scale)              # Faktor, mit dem result_surface/solid_result_mesh verformt sind
        self._apply_color_steps()
        if not self.use_custom_clim.isChecked():
            self._sync_clim_fields(FF.farbbereich(active_scalar) or mesh_kwargs.get("clim") or warped_surface.get_data_range(anz_name))
        self._apply_plot_text_color()
        self._build_lod_actor(warped_surface, cad_mode)
        
        if self.clip_action_btn.isChecked():
            self._apply_section_view()

        # Baum aktualisieren
        found = False
        for row in range(self.setup_model.rowCount()):
            if self.setup_model.item(row).data() == "results":
                found = True
                break
        if not found:
            item = QStandardItem("Ergebnisse (Verformung)")
            item.setCheckable(True)
            item.setCheckState(Qt.Checked)
            item.setData("results")
            self.setup_model.appendRow(item)
            
        # Transparenz umschalten zur besseren Sicht – nur beim ersten Ergebnis eines Modells: bis v3.15.1 bei jedem
        # Lösen, das überschrieb die Deckkraft des Nutzers (Voxelnetz wieder 0,2 → graue Haut nach „Form nachrechnen“)
        # (bis v5.0: beim ersten Ergebnis Deckkraft Geometrie 0 und Voxelnetz 0,2 – seit v5.1.0 bestimmt der Reiter, was zu
        # sehen ist (Geometrie 1–4, Voxelnetz 4, Ergebnis 5–7); die Regler bleiben, wie der Nutzer sie stellt)
        self._opacity_defaults_done = True

        self._geom_key = geom_key
        self._refresh_result_overlays()
        self._update_yield_lamp()
        self.plotter.render()

    def _set_deformation_factor(self, f, section=True, normals=True):
        """Dargestellte Verformung auf den Faktor f setzen: Punkte = unverformt + f · u (Roadmap A6). Ergebnisfläche,
        grobe Drehfläche (LOD) und verformtes Voxelvolumen (Schnitt in der Voxelansicht) werden nur verschoben."""
        f = float(f)
        old = float(getattr(self, "_deform_factor", f))
        surf = self.result_surface
        if getattr(self, "result_cad_mode", False) and getattr(self, "_cad_result_cache", None) is not None:
            self._results_on_cad_surface(self._cad_result_cache["voxel_mesh"], f)     # Fläche + LOD
        elif f != old and "Verschiebung" in surf.point_data:
            surf.points = np.asarray(surf.points) + (f - old) * np.asarray(surf.point_data["Verschiebung"])
            if normals and "Normals" in surf.point_data:
                surf.point_data["Normals"] = surf.compute_normals(auto_orient_normals=True, split_vertices=False,
                                                                  cell_normals=False).point_data["Normals"]
            la = getattr(self, "_lod_actor", None)
            if la is not None:
                lod = pv.wrap(la.GetMapper().GetInput())
                if "_pid" in lod.point_data:
                    lod.points = np.asarray(surf.points)[np.asarray(lod.point_data["_pid"])]
        solid = getattr(self, "solid_result_mesh", None)
        if solid is not None and f != old and "Verschiebung" in solid.point_data:
            solid.points = np.asarray(solid.points) + (f - old) * np.asarray(solid.point_data["Verschiebung"])
        self._deform_factor = f
        self._netzlinien_punkte()
        self._move_warning_markers(render=False)
        if section and self.clip_action_btn.isChecked():
            self._apply_section_view()
        if getattr(self, "_path_line", None) is not None or getattr(self, "pfade", None):
            self._update_path_line()
        self._messpunkte_nachfuehren()                          # ME1 (N110 a): Messpunkte fahren mit der Verformung
        if getattr(self, "_st_w", None) is not None:           # KS6: steht eine Stellung im Bild, mit neuer Überhöhung neu
            self._st_neu_zeichnen()

    # ------------------------------------------------------------------ Animation der Verformung (Roadmap I2.3)
    ANIM_PERIOD_S = 2.0          # eine Schwingung 0 → Skalierung → 0
    ANIM_FPS = 25

    def _on_animation_toggled(self, on):
        import time as _t
        timer = getattr(self, "_anim_timer", None)
        if on:
            if not self.actors.get("results"):
                self.anim_btn.blockSignals(True)
                self.anim_btn.setChecked(False)
                self.anim_btn.blockSignals(False)
                return
            if self._wg_mehrere_schritte():                  # UA4 (U49): bei mehreren Lastschritten die Schritte abspielen
                self.schritt_abspiel_btn.setChecked(True)
                if not self.schritt_abspiel_btn.isChecked():
                    self.anim_btn.blockSignals(True)
                    self.anim_btn.setChecked(False)
                    self.anim_btn.blockSignals(False)
                return
            if timer is None:
                timer = self._anim_timer = QTimer(self)
                timer.timeout.connect(self._animation_step)
            self.clear_measurements()
            for a in self.actors.get("minmax", []) + self.actors.get("principal", []):   # gelten für die stehende Darstellung
                a.SetVisibility(False)
            self._anim_t0 = _t.time()
            self._anim_frames, self._anim_time = 0, 0.0
            timer.start(int(1000 / self.ANIM_FPS))
        else:
            if self._wg_mehrere_schritte() and self.schritt_abspiel_btn.isChecked():
                self.schritt_abspiel_btn.setChecked(False)
                return
            if timer is not None:
                timer.stop()
            n = getattr(self, "_anim_frames", 0)
            if n:
                print(f"Animation: {n} Bilder, im Mittel {1000 * self._anim_time / n:.0f} ms je Bild")
            if self.actors.get("results") and getattr(self, "result_surface", None) is not None:
                self._set_deformation_factor(self.scale_spinbox.value())
                self._refresh_result_overlays()
                self.plotter.render()

    def _animation_step(self):
        import math
        import time as _t
        if not self.actors.get("results") or self.tabs.currentIndex() != 1:
            self.anim_btn.setChecked(False)
            return
        t0 = _t.time()
        phase = ((t0 - self._anim_t0) / self.ANIM_PERIOD_S) % 1.0
        f = self.scale_spinbox.value() * 0.5 * (1.0 - math.cos(2.0 * math.pi * phase))
        self._set_deformation_factor(f, normals=False)
        self.plotter.render()
        self._anim_frames += 1
        self._anim_time += _t.time() - t0

    # ------------------------------------------------------------------ Farbstufen (Roadmap I3.2)
    def _apply_color_steps(self, render=False):
        """Farbtabelle der Ergebnisfläche in n gleich breite Stufen teilen (0/1 = stufenlos, 256 Farben). Schnittfläche
        und LOD nutzen dieselbe Farbtabelle; der Kontaktstatus hat eigene drei Farben."""
        acts = self.actors.get("results")
        spin = getattr(self, "color_steps_spin", None)
        if not acts or spin is None or getattr(self, "active_scalar", None) == CONTACT_STATUS_NAME:
            return
        n = int(spin.value())
        lut = acts[0].mapper.lookup_table
        want = n if n >= 2 else 256
        if lut.n_values != want:
            lut.n_values = want
            lut.cmap = getattr(self, "cmap_name", None) or self._cmap_for(self.active_scalar)
        if render:
            self.plotter.render()

    # ------------------------------------------------------------------ Wert unter der Maus (Roadmap I3.8, Doku 13)
    HOVER_INTERVAL_MS = 50          # höchstens 20 Abfragen je Sekunde

    def _schedule_hover_value(self, x, y):
        if not hasattr(self, "tabs") or self.tabs.currentIndex() != 1 or not self.actors.get("results"):
            return
        self._hover_xy = (x, y)
        t = getattr(self, "_hover_timer", None)
        if t is None:
            t = self._hover_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._hover_value)
        if not t.isActive():
            t.start(self.HOVER_INTERVAL_MS)

    def _hover_value(self):
        """Ergebniswert am Punkt unter der Maus in der Statusleiste: Zellpicker auf Ergebnis- und Schnittfläche, Wert
        des nächstgelegenen Eckpunkts der getroffenen Zelle (kein KD-Baum je Abfrage)."""
        lab = getattr(self, "sb_hover", None)
        name = getattr(self, "active_scalar", None)
        if (lab is None or self.tabs.currentIndex() != 1 or not self.actors.get("results") or not name
                or (getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked())):
            if lab is not None:
                lab.hide()
            return
        picker = getattr(self, "_hover_picker", None)
        if picker is None:
            picker = self._hover_picker = vtk.vtkCellPicker()
            picker.SetTolerance(0.002)
            picker.PickFromListOn()
        picker.InitializePickList()
        for act in self.actors.get("results", []):
            if act.GetVisibility():
                picker.AddPickList(act)
        cap = getattr(self, "slice_clip_actor", None)
        if cap is not None and self.clip_action_btn.isChecked() and cap.GetVisibility():
            picker.AddPickList(cap)
        x, y = getattr(self, "_hover_xy", (0, 0))
        if not picker.Pick(x, y, 0, self.plotter.renderer) or picker.GetDataSet() is None:
            lab.hide()
            return
        arr = picker.GetDataSet().GetPointData().GetArray(name)
        pid = picker.GetPointId()
        if arr is None or pid < 0:
            lab.hide()
            return
        val = arr.GetTuple1(pid)
        p = picker.GetPickPosition()
        unit = UN.feld_einheit(name)                                  # F16: Wert und Einheit im gewählten System
        val = val * UN.feld_faktor(name)
        short = name[:name.rfind("(")].strip() if "(" in name else name
        if name == CONTACT_STATUS_NAME:
            txt = {0: "offen", 1: "geschlossen/haftet", 2: "gleitet"}.get(int(round(val)), "–") if np.isfinite(val) else "–"
            lab.setText(f"  {short}: {txt}  ")
        else:
            p = self._pt_modell(p)                                   # angezeigt im Modellsystem (F21)
            lab.setText(f"  {short}: {val:.4g} {unit}  bei ({UN.anzeige(float(p[0]), 'L'):.2f}, "
                        f"{UN.anzeige(float(p[1]), 'L'):.2f}, {UN.anzeige(float(p[2]), 'L'):.2f}) {UN.einheit('L')}  ")
        lab.show()

    # ------------------------------------------------------------------ Farbskala anklicken (Roadmap I3.1)
    def _scalar_bar_hit(self, x, y):
        """True, wenn die Bildschirmposition (Pixel) auf der Farbskala des Ergebnisses liegt."""
        try:
            bars = list(getattr(self.plotter, "scalar_bars", {}).values())
        except Exception:
            bars = []
        if not bars or self.tabs.currentIndex() != 1 or not self.actors.get("results"):
            return False
        for bar in bars:
            x0, y0, x1, y1 = self._scalar_bar_box(bar)
            if x0 - 5 <= x <= x1 + 5 and y0 - 5 <= y <= y1 + 5:
                return True
        return False

    def _scalar_bar_box(self, bar):
        """Lage der Farbskala in Pixeln (x0, y0, x1, y1) aus Position/Position2 (normierte Viewport-Koordinaten)."""
        W, H = self.plotter.ren_win.GetSize()
        if not W or not H:                                # ohne Bildschirm (offscreen) meldet VTK 0 x 0
            W, H = self.plotter.width(), self.plotter.height()
        px, py = bar.GetPosition()
        pw, ph = bar.GetPosition2()                       # Breite/Höhe relativ zu Position
        return px * W, py * H, (px + pw) * W, (py + ph) * H

    def edit_color_range(self, vmin=None, vmax=None):
        """Farbskala von Hand setzen (Dialog oder direkt mit Werten): manuelle Skala an, Min/Max-Felder übernehmen."""
        if vmin is None or vmax is None:
            from PySide6.QtWidgets import QDialog, QFormLayout, QDialogButtonBox
            dlg = QDialog(self)
            dlg.setWindowTitle("Farbskala")
            lay = QFormLayout(dlg)
            e_min = QDoubleSpinBox(); e_max = QDoubleSpinBox()
            for e, v in ((e_min, self.clim_min.value()), (e_max, self.clim_max.value())):
                e.setRange(-1e12, 1e12); e.setDecimals(4); e.setValue(v)
            lay.addRow("Minimum:", e_min)
            lay.addRow("Maximum:", e_max)
            auto = QPushButton("Automatisch (Datenbereich)")
            lay.addRow(auto)
            bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
            lay.addRow(bb)
            res = {"auto": False}
            auto.clicked.connect(lambda *_: (res.update(auto=True), dlg.accept()))
            if dlg.exec() != QDialog.Accepted:
                return False
            if res["auto"]:
                self.use_custom_clim.setChecked(False)
                self.update_clim_only()
                self.plotter.render()
                return True
            vmin, vmax = e_min.value(), e_max.value()
        if vmax <= vmin:
            self.statusBar().showMessage("Farbskala: Maximum muss größer als Minimum sein.")
            return False
        self.use_custom_clim.setChecked(True)
        self.clim_min.setValue(float(vmin))
        self.clim_max.setValue(float(vmax))
        self._clim_merken()                                          # AB1 (N115)
        self.update_clim_only()
        self.plotter.render()
        return True

    def _safety_kennwerte(self, n_part):
        """Kennwerte je Bauteil {Index: (R oder None, spröde)} und Anzeigenamen für die Festigkeitsfelder."""
        kenn = {}
        for pi in range(n_part):
            mat = self._ergebnis_werkstoff(pi)                # MS2: Werkstoff des angezeigten Lastfalls
            re, brittle, _kw = werkstoff_festigkeit(mat)
            kenn[pi] = (None if re is None else float(re), bool(brittle))
        return kenn

    def _add_safety_fields(self, voxel_mesh):
        """Festigkeitsfelder (F4): Sicherheit gegen Fließen Re/σ_vM (gekappt bei SAFETY_CAP) und Auslastung σ_vM/Re in %.
        Je Bauteil mit dessen Re; Bauteile ohne Re bleiben NaN (kein Feld). Spröde Werkstoffe (N13): Rm statt Re und die
        größte Hauptspannung S1 statt Von-Mises (Sicherheit gegen Bruch). Rechnung in `festigkeit_felder` (gemeinsam mit
        CAD-Fläche und Bericht)."""
        for n in SAFETY_NAMES:
            if n in voxel_mesh.point_data:
                voxel_mesh.point_data.remove(n)
        self._safety_summary = []
        vm = np.asarray(voxel_mesh.point_data["Spannung Von-Mises (MPa)"], dtype=np.float64)
        s1 = (np.asarray(voxel_mesh.point_data["Hauptspannung S1 (MPa)"], dtype=np.float64)
              if "Hauptspannung S1 (MPa)" in voxel_mesh.point_data else None)
        if len(self.cad_parts) > 1:
            from src.geometry.voxelizer import node_parts
            part = node_parts(voxel_mesh)
            n_part = len(self.cad_parts)
        else:
            part = np.zeros(len(vm), dtype=np.int64)
            n_part = 1
        names = self._part_names() if self.cad_parts else ["Modell"]
        kenn = self._safety_kennwerte(n_part)
        self._safety_summary = FF.nachweis(vm, s1, part, kenn, names)
        for r in self._safety_summary:
            if r["re"] is not None:
                r["kennwert"] = "Rm" if r["brittle"] else "Re"
        f = FF.felder(vm, s1, part, kenn)
        if f is not None:
            voxel_mesh.point_data[SAFETY_NAME], voxel_mesh.point_data[UTIL_NAME] = f

    def _safety_on_surface(self, surf):
        """Festigkeitsfelder auf der CAD-Ergebnisfläche neu aus der dort interpolierten Spannung rechnen. Die Sicherheit R/σ
        darf nicht von den Voxelknoten interpoliert werden (nichtlinear: zwischen S = 2,5 und S = 0,25 läge die Mitte bei
        1,4, obwohl die Spannung dort schon über Re liegt); Auslastung und Sicherheit müssen an jedem Punkt zusammenpassen."""
        if surf is None or "Spannung Von-Mises (MPa)" not in surf.point_data:
            return
        vm = np.asarray(surf.point_data["Spannung Von-Mises (MPa)"], dtype=np.float64)
        s1 = (np.asarray(surf.point_data["Hauptspannung S1 (MPa)"], dtype=np.float64)
              if "Hauptspannung S1 (MPa)" in surf.point_data else None)
        part = (np.asarray(surf.point_data["_part"]).astype(np.int64) if "_part" in surf.point_data
                else np.zeros(len(vm), dtype=np.int64))
        f = FF.felder(vm, s1, part, self._safety_kennwerte(max(len(self.cad_parts), 1)))
        if f is None:                                    # kein Bauteil mit Kennwert: Felder weg wie am Voxelnetz
            for nm in SAFETY_NAMES:
                if nm in surf.point_data:
                    surf.point_data.remove(nm)
        else:
            surf.point_data[SAFETY_NAME], surf.point_data[UTIL_NAME] = f
            self._safety_summary_aus_flaeche(surf, vm, s1, part)
            cache = getattr(self, "_cad_result_cache", None)
            lod = cache.get("lod") if cache is not None and cache.get("surf") is surf else None
            if lod is not None and "_pid" in lod.point_data:         # grobe Darstellung beim Drehen: gleiche Werte
                pid = np.asarray(lod.point_data["_pid"])
                for n in SAFETY_NAMES:
                    lod.point_data[n] = np.asarray(surf.point_data[n])[pid]

    def _safety_summary_aus_flaeche(self, surf, vm, s1, part):
        """G2: σ_max in Ampel, Baum „Festigkeit“ und Bericht aus **einer** Quelle – der angezeigten CAD-Fläche (wie die Ampel und die
        Maxima im Bericht). Ersetzt die Voxelknoten-Zusammenfassung, wenn die Fläche vorliegt; Baum nur bei geänderten Werten neu."""
        try:
            names = self._part_names() if self.cad_parts else ["Modell"]
            neu = FF.nachweis(vm, s1, part, self._safety_kennwerte(max(len(self.cad_parts), 1)), names)
        except Exception:
            return
        for r in neu:
            r["quelle"] = "CAD-Fläche"
            if r["re"] is not None:
                r["kennwert"] = "Rm" if r["brittle"] else "Re"
        alt = getattr(self, "_safety_summary", [])
        def _k(L):
            return [(r.get("pi"), round(float(r.get("vm_max", 0.0)), 6), r.get("quelle")) for r in L]
        self._safety_summary = neu
        if _k(alt) != _k(neu):
            self._show_strength_summary()

    def on_eval_context_menu(self, position):
        """U127: Rechtsklick in der Ergebnisliste – eigenes Menü (Zeile/Liste kopieren, Liste groß); nicht das Menü des
        Modellbaums (dessen Einträge gelten nur im Aufbau)."""
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QGuiApplication
        index = self.eval_tree.indexAt(position)
        menu = QMenu(self)
        a_zeile = menu.addAction("Zeile kopieren") if index.isValid() else None
        a_alle = menu.addAction("Ganze Liste kopieren")
        menu.addSeparator()
        a_gross = menu.addAction("Liste groß …")
        action = menu.exec(self.eval_tree.viewport().mapToGlobal(position))
        if action is None:
            return
        if action == a_gross:
            self.ergebnis_fenster_gross()
        elif action == a_zeile:
            QGuiApplication.clipboard().setText(str(index.siblingAtColumn(0).data() or ""))
        elif action == a_alle:
            zeilen = []

            def rekursiv(item, tiefe):
                zeilen.append("  " * tiefe + item.text())
                for r in range(item.rowCount()):
                    rekursiv(item.child(r), tiefe + 1)
            for r in range(self.eval_model.rowCount()):
                rekursiv(self.eval_model.item(r), 0)
            QGuiApplication.clipboard().setText("\n".join(zeilen))

    def _show_strength_summary(self):
        """Auslastung je Bauteil (F4) im Auswertungsbaum."""
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "strength_result":
                self.eval_model.removeRow(row)
        if not self.computed_results and not (getattr(self, "modus", "schnell") == "praezise"
                                              and getattr(self, "praezise_ergebnis", None) is not None):
            return
        de = lambda x: f"{x:.1f}".replace(".", ",")     # noqa: E731
        lines = []
        for r in getattr(self, "_safety_summary", []):
            if r["re"] is None:
                lines.append(f"{r['part']}: keine " + ("Zugfestigkeit" if r["brittle"] else "Streckgrenze")
                             + " hinterlegt – keine Sicherheit/Auslastung (Kennwert unter „Material“ eintragen)")
                continue
            if r["brittle"]:
                t = (f"{r['part']}: Auslastung {_klein_zahl(r['util'])} % (σ1 {_klein_zahl(r['vm_max'])} von Rm {r['re']:g} MPa), "
                     f"Sicherheit gegen Bruch {de(r['sf'])}" + (" (gekappt)" if r["sf"] >= SAFETY_CAP else "")
                     + " – spröder Werkstoff: größte Hauptspannung gegen Zugfestigkeit")
            else:
                t = (f"{r['part']}: Auslastung {_klein_zahl(r['util'])} % (σ_vM {_klein_zahl(r['vm_max'])} von Re {r['re']:g} MPa), "
                     f"Sicherheit gegen Fließen {de(r['sf'])}" + (" (gekappt)" if r["sf"] >= SAFETY_CAP else ""))
            lines.append(t)
        if not lines:
            return
        quelle = {r.get("quelle") or "Voxelknoten" for r in getattr(self, "_safety_summary", []) if r.get("re") is not None}
        if len(quelle) == 1:                                    # G2: Quelle des größten σ sichtbar (gleich wie Ampel/Bericht)
            lines.append("Quelle der größten Spannung: " + next(iter(quelle)))
        root = QStandardItem("Festigkeit (Sicherheit gegen Fließen)")
        root.setEditable(False)
        root.setData("strength_result")
        for t in lines:
            it = QStandardItem(t)
            it.setEditable(False)
            it.setData("strength_result")
            root.appendRow(it)
        self.eval_model.appendRow(root)

    def _show_waermebilanz(self):
        """TR1: Wärmebilanz der Rapid-Wärmerechnung im Auswertungsbaum (gleiche Darstellung wie Exact, TM2): min/max-
        Temperatur, Wärmestrom je Fläche (+ = zugeführt), Summen, Abweichung, Warnung ab 1 %."""
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "waerme_result":
                self.eval_model.removeRow(row)
        if getattr(self, "modus", "schnell") == "praezise":
            return
        res = self.computed_results or {}
        wb = res.get("waermebilanz")
        if not wb:
            return
        from src.postprocessing.waermebilanz import WARN_PROZENT, grenz_zeilen, text_zeilen
        info = res.get("waerme_info") or {}
        de = lambda x: f"{x:.2f}".replace(".", ",")     # noqa: E731
        zeilen = []
        if info.get("t_min") is not None:
            zeilen.append(f"Temperatur: min {de(info['t_min'])} °C, max {de(info['t_max'])} °C")
        zeilen += [f"{t}: {w}" for t, w in text_zeilen(wb)]
        if wb.get("abweichung_prozent", 0.0) >= WARN_PROZENT:
            zeilen.append("⚠ Bilanz auffällig – Netz an den Wärmeflächen feiner einstellen")
        zeilen += [f"{t}: {w}" for t, w in grenz_zeilen(wb, lambda o: np.asarray(o, float) @ np.asarray(self._grid_R(), float))]  # TM6
        if info.get("strahl_runden"):
            zeilen.append(f"Strahlung: {info['strahl_runden']} Runden, Wandtemperatur ±{float(info.get('strahl_diff', 0.0)):.2g} K")
        if info.get("iterationen") is not None:
            zeilen.append(f"Rechnung: {info.get('iterationen')} Iterationen, {de(float(info.get('zeit_s', 0.0)))} s")
        root = QStandardItem("Wärmebilanz (Rapid, + = zugeführt)")
        root.setEditable(False)
        root.setData("waerme_result")
        for t in zeilen:
            it = QStandardItem(t)
            it.setEditable(False)
            it.setData("waerme_result")
            root.appendRow(it)
        self.eval_model.appendRow(root)

    def _show_support_reactions(self):
        """Lagerreaktionen je Lager und Kräftebilanz (F1) im Auswertungsbaum; LR1: danach die Fenster im Bild."""
        try:
            self._support_reactions_baum()
        finally:
            self._lager_aktualisieren()

    def _support_reactions_baum(self):
        self._show_waermebilanz()                    # TR1: Wärmebilanz der Rapid-Wärmerechnung (gleiche Aufrufer)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "support_reaction":
                self.eval_model.removeRow(row)
        res = self.computed_results or {}
        recs = res.get("support_reactions") or []
        self._lager_recs = recs                      # N65: auch die später entstehende Ergebniskarte zeigt die Lagerkraft
        self._karte_lagerkraft_ergaenzen(res)
        # R11/U108: Lager, für die der Rechenkern keine Reaktion liefert (gleitend, Symmetrie, Zylinder, Bettung, Verschiebung),
        # sind in der Liste benannt, statt still zu fehlen – die Kräftebilanz gilt dann nur für die aufgeführten Lager
        mit = {r.get("key") for r in recs}
        ohne = []
        for b in (getattr(self, "bcs", None) or []):
            if b.get("type") == "support" and b.get("key") not in mit:
                nm = str(b.get("subtype") or getattr(b.get("art"), "value", b.get("art")) or "Lager")
                if nm not in ohne:
                    ohne.append(nm)
        if not recs and not (ohne and res):
            return
        root = QStandardItem("Lagerreaktionen")
        root.setEditable(False)
        root.setData("support_reaction")
        if ohne:
            n_ = QStandardItem("Ohne ausgewiesene Reaktion: " + ", ".join(ohne)
                               + " – für diese Lagerart gibt der Rechenkern keine Reaktionskraft aus; die Kräftebilanz "
                                 "unten enthält sie nicht.")
            n_.setEditable(False)
            n_.setData("support_reaction")
            root.appendRow(n_)
        if not recs:
            self.eval_model.appendRow(root)
            self.eval_tree.expand(root.index())
            return
        # LR1 (N170/N65): je Lager eine Zeile mit dem Namen aus dem Modellbaum (nie die Kennung), darunter eine Größe je Zeile
        from src.fenster.lagerfenster import lager_namen, lager_zeilen, bezug_text
        for r, (nm, gelenk) in zip(recs, lager_namen(recs, getattr(self, "bcs", None))):
            kopf = QStandardItem(nm)
            kopf.setEditable(False)
            kopf.setData("support_reaction")
            kopf.setToolTip("Reaktion auf das Bauteil; im Bild als Fenster am Lager (unter „Ergebnis“ die Gruppe „Lagerreaktionen“).")
            for gr, t in lager_zeilen(r):
                z = QStandardItem(f"{gr} = {t}")
                z.setEditable(False)
                z.setData("support_reaction")
                kopf.appendRow(z)
            bz = QStandardItem(bezug_text(r, gelenk))
            bz.setEditable(False)
            bz.setData("support_reaction")
            kopf.appendRow(bz)
            root.appendRow(kopf)
        bil = kraeftebilanz(res)                                         # dieselbe Rechnung wie im Rechenbericht
        pct = bil["abweichung_pct"]
        mtxt = momentenbilanz_text(bil, ue) if hat_drehmoment(getattr(self, "bcs", None)) else None
        if mtxt is not None and "applied_load" in res:                   # EX2 (N172): Drehmoment-Last → Kräfte und Momente
            txt = "Kräftebilanz: " + mtxt
        elif "applied_load" not in res and res.get("nodal_stress_vm") is not None:     # Exact: Last nicht bestimmbar (UA3, U55)
            txt = (f"Kräftebilanz: Summe der Lagerreaktionen {ue(bil['nr'], 'F', '.1f')} – die aufgebrachte Kraft ist hier "
                   "nicht angegeben (Last als Druck, Schwerkraft oder Temperatur)")
        elif bil["keine_last"]:                                          # EA1 (N75/N93): 0 N gegen 0 N, keine Prozentzahl
            txt = "Kräftebilanz: keine mechanische Last (aufgebrachte Kraft und Reaktionen 0 N)"
        elif res.get("applied_load_art") == "verschiebung":              # Last = vorgegebener Weg: Kraft an der Vorgabefläche
            txt = (f"Kräftebilanz: Kraft an der Verschiebungsvorgabe {ue(bil['na'], 'F', '.1f')} / Reaktion der Lager "
                   f"{ue(bil['nr'], 'F', '.1f')} / Abweichung " + ("–" if not np.isfinite(pct) else f"{pct:.2f} %".replace(".", ",")))
        else:
            txt = (f"Kräftebilanz: aufgebracht {ue(bil['na'], 'F', '.1f')} / Reaktion {ue(bil['nr'], 'F', '.1f')} / "
                   f"Abweichung " + ("–" if not np.isfinite(pct) else f"{pct:.2f} %".replace(".", ",")))
        bal = QStandardItem(txt)
        bal.setEditable(False)
        bal.setData("support_reaction")
        root.appendRow(bal)
        self.eval_model.appendRow(root)
        self.eval_tree.expand(root.index())                              # N65: Lagerkraft steht offen da, nicht hinter einem Pfeil
        for i in range(root.rowCount()):                                 # LR1: auch die einzelnen Lager sind offen (eine Größe je Zeile)
            self.eval_tree.expand(root.child(i).index())

    def _karte_lagerkraft_ergaenzen(self, res):
        """Lagerkraft (Summe aller Lager) als Zeile in der Ergebniskarte oben in der Ergebnisliste (N65); ohne Lager keine Zeile."""
        recs = (res or {}).get("support_reactions") or []
        for row in range(self.eval_model.rowCount()):
            karte = self.eval_model.item(row)
            if karte is None or str(karte.data()) != "ergebnis_karte":
                continue
            for r in range(karte.rowCount() - 1, -1, -1):
                if str(karte.child(r).data()) == "lagerkraft":
                    karte.removeRow(r)
            if recs:
                f = np.sum([np.asarray(x["force"], dtype=float) for x in recs], axis=0)
                gross = float(np.max(np.abs(f)))
                teile = [f"{n} {ue(v, 'F', '.1f')}" for n, v in zip(("Fx", "Fy", "Fz"), f) if abs(v) > 0.01 * gross]
                it = QStandardItem(f"Lagerkraft (alle Lager zusammen): {ue(float(np.linalg.norm(f)), 'F', '.1f')}"
                                   + (f" ({', '.join(teile)})" if teile else ""))
                it.setEditable(False)
                it.setData("lagerkraft")
                it.setToolTip("Summe der Reaktionskräfte aller festen Lager; Einzelwerte und Kräftebilanz unter „Lagerreaktionen“.")
                karte.insertRow(min(3, karte.rowCount()), [it])         # Liste: Eigentum geht an das Modell über
            return

    def _sync_result_combo(self):
        """Kontakt-Ergebnisgrößen nur anbieten, wenn das Ergebnis sie enthält."""
        res = self.computed_results or {}
        have = {name for key, name in EXTRA_NODAL_FIELDS if key in res}
        vmesh = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        if vmesh is not None:
            have |= {n for n in SAFETY_NAMES if n in vmesh.point_data}
        if len((res.get("contact") or {}).get("status", [])):
            have.add(CONTACT_STATUS_NAME)
        self.result_combo.blockSignals(True)
        cur = self.result_combo.currentText()
        neu = set()
        for name in CONTACT_RESULT_NAMES + SAFETY_NAMES + [CONTACT_STATUS_NAME] + WAERME_RESULT_NAMES:   # TR1: Temperatur
            i = self.result_combo.findText(name)
            if name in have and i < 0:
                self.result_combo.addItem(name)
                neu.add(name)
            elif name not in have and i >= 0:
                self.result_combo.removeItem(i)
        if res.get("nur_waerme") and cur not in WAERME_RESULT_NAMES:       # TR1: reine Wärmerechnung → Temperatur zeigen
            cur = "Temperatur (°C)"
        elif "Temperatur (°C)" in neu and cur not in WAERME_RESULT_NAMES:
            # WG1: erstes Ergebnis mit Temperatur (Wärme + Mechanik) – zuerst die Temperatur zeigen statt der Spannung
            # aus der Wärmedehnung (Nutzer sah am Kühlkörper die Biegespannung der Platine und hielt sie für die Temperatur)
            cur = "Temperatur (°C)"
        if self.result_combo.findText(cur) >= 0:
            self.result_combo.setCurrentText(cur)
        self.result_combo.blockSignals(False)

    # ------------------------------------------------------------------ Hinweise zum Ergebnis (Doku 32)
    @staticmethod
    def _re_text(mat):
        re = (mat or {}).get("Re")
        return "" if re in (None, "") else _eingabe_text(float(re), "S", True)

    def _clear_result_warnings(self):
        """Hinweise aus Baum und Ansicht entfernen (neue Rechnung, neues Projekt)."""
        self.result_warnings = []
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if str(self.eval_model.item(row).data()).startswith("result_warnings"):
                self.eval_model.removeRow(row)
        for act in self.actors.pop("warnings", []):
            self.plotter.remove_actor(act)

    def _warning_surface(self):
        """Unverformte Ergebnisfläche für die Auswertung: (Punkte, Von-Mises, Verschiebung, Bauteil je Punkt)."""
        cache = getattr(self, "_cad_result_cache", None)
        if cache is not None and cache.get("surf") is not None and "Spannung Von-Mises (MPa)" in cache["surf"].point_data:
            s = cache["surf"]
            part = np.asarray(s.point_data["_part"]) if "_part" in s.point_data else None
            disp = np.asarray(s.point_data["Verschiebung"]) if "Verschiebung" in s.point_data else None
            return np.asarray(cache["base"]), np.asarray(s.point_data["Spannung Von-Mises (MPa)"]), disp, part
        vm = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        if vm is None or "Spannung Von-Mises (MPa)" not in vm.point_data:
            return None
        from src.geometry.voxelizer import node_parts
        disp = np.asarray(vm.point_data["Verschiebung"]) if "Verschiebung" in vm.point_data else None
        return (np.asarray(vm.points), np.asarray(vm.point_data["Spannung Von-Mises (MPa)"]), disp,
                node_parts(vm) if len(self.cad_parts) > 1 else None)

    def _warning_s1(self, n):
        """Größte Hauptspannung je Punkt der Warnfläche (wie _warning_surface), None wenn nicht vorhanden (O5)."""
        name = "Hauptspannung S1 (MPa)"
        cache = getattr(self, "_cad_result_cache", None)
        if cache is not None and cache.get("surf") is not None and "Spannung Von-Mises (MPa)" in cache["surf"].point_data:
            pd = cache["surf"].point_data
        else:
            vm = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
            pd = vm.point_data if vm is not None else None
        if pd is None or name not in pd:
            return None
        a = np.asarray(pd[name], dtype=np.float64)
        return a if len(a) == n else None

    def _update_result_warnings(self):
        """Singularitäten, Gültigkeit, schmale Kontaktzonen prüfen (result_warnings) und anzeigen."""
        self._clear_result_warnings()
        if not self.computed_results:
            return
        # Modellwarnungen des Solvers (ignorierte Lasten/Lager …, H2): Vertrag [{"level","title","text","bc_key"}]
        model_warns = self._model_warnings_from_results()
        self.result_warnings = list(model_warns)
        self._show_result_warning_items()
        if not self.pitch:
            return
        try:
            import time
            from src.postprocessing.result_warnings import collect_warnings
            t0 = time.time()
            data = self._warning_surface()
            if data is None:
                return
            pts, vm, disp, part = data
            h = float(self.pitch)
            try:                                       # tatsächliche Voxelkante (PyVista rundet die Zellanzahl)
                cad_cache = getattr(self, "_cad_result_cache", None)
                if cad_cache is not None and cad_cache.get("mapper") is not None:
                    h = float(np.max(cad_cache["mapper"].h))        # schon bekannt (get_voxel_spacing: 0,6 s Messhalterung)
                else:
                    from src.physics.solver import get_voxel_spacing
                    h = float(np.max(get_voxel_spacing(self.actors["voxel"][0].mapper.GetInput())))
            except Exception:
                pass
            key = (tuple(id(p.get("shape")) for p in self.cad_parts), round(h, 9))
            cache = getattr(self, "_singularity_cache", None)
            feats = cache[1] if cache and cache[0] == key else None
            warns, feats = collect_warnings(
                [p.get("shape") for p in self.cad_parts], self._part_names(),
                [self._ergebnis_werkstoff(i) for i in range(len(self.cad_parts))] or [self._ergebnis_werkstoff(0)],
                self._bcs_im_rahmen([b for b in self._mechanik_bcs() if b.get("type") != "gravity"], streng=False),
                h, pts, vm, disp, part,
                contact=self.computed_results.get("contact"), features=feats,
                stabilization=self.computed_results.get("stabilization"), s1=self._warning_s1(len(vm)))
            self._singularity_cache = (key, feats)
            self.result_warnings = list(model_warns) + list(warns)
            print(f"Hinweise zum Ergebnis: {len(warns)} in {time.time() - t0:.2f}s")
        except Exception as e:                       # noqa: BLE001 – Hinweise dürfen das Ergebnis nie verhindern
            import traceback
            traceback.print_exc()
            self.statusBar().showMessage(f"Hinweise zum Ergebnis nicht möglich: {e}")
            return
        self._show_result_warning_items()
        self._mapper_feldcache_freigeben()               # SP1 (N10): die Hinweis-Marken haben das Verschiebungsfeld gemerkt

    def _model_warnings_from_results(self):
        """results["model_warnings"] (aus dem Solver, ggf. je Lastfall dasselbe Format) → gültige Einträge."""
        srcs = [self.computed_results or {}] + [r for r in (getattr(self, "load_case_results", None) or {}).values()
                                                  if isinstance(r, dict)]
        out, seen = [], set()
        for w in [w_ for r in srcs for w_ in (r.get("model_warnings") or [])]:
            if not isinstance(w, dict):
                continue
            lvl = w.get("level") if w.get("level") in ("warnung", "hinweis") else "warnung"
            e = {"kind": "modell", "level": lvl, "title": self._namen_lesbar(w.get("title") or "Hinweis zum Modell"),
                 "text": self._namen_lesbar(w.get("text") or ""), "bc_key": w.get("bc_key")}
            k = (e["level"], e["title"], e["text"], e["bc_key"])
            if k not in seen:
                seen.add(k)
                out.append(e)
        return out

    def _popup_model_warnings(self, model_warns):
        """Stufe „warnung“ zusätzlich als Dialog (ignorierte Last/Lagerung wäre sonst leicht zu übersehen)."""
        hard = [w for w in model_warns if w["level"] == "warnung"]
        if not hard:
            return
        text = "\n\n".join(f"• {w['title']}\n  {w['text']}" if w["text"] else f"• {w['title']}" for w in hard)
        self._last_model_warning_popup = text            # auch für Tests lesbar
        if QApplication.platformName() == "offscreen":   # ohne Bildschirm kein blockierender Dialog
            return
        QMessageBox.warning(self, "Warnung zum Modell",
                            "Beim Rechnen wurde etwas nicht wie vorgesehen berücksichtigt – das Ergebnis passt "
                            "möglicherweise nicht zum Modell:\n\n" + text)

    def _show_result_warning_items(self):
        """Hinweise (self.result_warnings) als Baumeintrag „Hinweise zum Ergebnis“ anzeigen."""
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if str(self.eval_model.item(row).data()) == "result_warnings":
                self.eval_model.removeRow(row)
        warns = self.result_warnings
        if not warns:
            return
        n_warn = sum(1 for w in warns if w["level"] == "warnung")
        root = QStandardItem(f"⚠ Hinweise zum Ergebnis ({len(warns)}, davon {n_warn} Warnungen)")
        root.setEditable(False)
        root.setData("result_warnings")
        for i, w in enumerate(warns):
            it = QStandardItem(("⚠ " if w["level"] == "warnung" else "ℹ ") + w["title"])
            it.setEditable(False)
            it.setData(f"result_warnings_{i}")
            it.setToolTip(w["text"])
            root.appendRow(it)
        self.eval_model.appendRow(root)
        self.eval_tree.expand(root.index())
        self._draw_result_warnings()

    def _warning_displacement(self, P):
        """Verschiebung (Rahmen, unskaliert) an unverformten Punkten P für die Markierungen; Nullen, wenn nicht verfügbar."""
        P = np.asarray(P, dtype=np.float64)
        try:
            cache = getattr(self, "_cad_result_cache", None)
            if cache is not None and cache.get("mapper") is not None:
                vm, mapper = cache["voxel_mesh"], cache["mapper"]
            elif self.actors.get("voxel"):
                vm = self.actors["voxel"][0].mapper.GetInput()
                mc = getattr(self, "_warn_mapper", None)
                if mc is None or mc[0] is not vm:
                    from src.physics.field_mapping import VoxelFieldMapper
                    mc = (vm, VoxelFieldMapper(vm))
                    self._warn_mapper = mc
                mapper = mc[1]
            else:
                return np.zeros_like(P)
            if "Verschiebung" not in vm.point_data or not len(P):
                return np.zeros_like(P)
            u = mapper.interpolate(P, {"Verschiebung": np.asarray(vm.point_data["Verschiebung"])})["Verschiebung"]
            return np.nan_to_num(np.asarray(u, dtype=np.float64))
        except Exception as e:                     # noqa: BLE001 – Markierung bleibt dann in der unverformten Lage
            print(f"Markierungen: Verschiebung nicht verfügbar ({e})")
            return np.zeros_like(P)

    def _move_warning_markers(self, render=True):
        """Markierungen in die verformte Lage setzen: unverformter Punkt + Überhöhung · Verschiebung."""
        f = float(getattr(self, "_deform_factor", 0.0) or 0.0)
        for mesh, base, u in getattr(self, "_warn_marker", []):
            mesh.points = base + f * u
        if render and getattr(self, "_warn_marker", None):
            self.plotter.render()

    def _draw_result_warnings(self, highlight=None):
        """Markierungen (orange Linien/Punkte) in der verformten Lage (Überhöhung wie die Ergebnisfläche);
        highlight = Index des hervorgehobenen Hinweises."""
        import pyvista as pv
        for act in self.actors.pop("warnings", []):
            self.plotter.remove_actor(act)
        self._warn_marker = []
        warns = getattr(self, "result_warnings", None)
        if not warns or not self.warnings_checkbox.isChecked():
            self.plotter.render()
            return
        h = float(self.pitch or 1.0)
        acts = []
        self._warn_marker = []           # (Netz, unverformte Punkte, Verschiebung je Punkt) – Markierungen folgen der Überhöhung
        for i, w in enumerate(warns):
            hi = highlight == i
            color = WARNING_HIGHLIGHT_COLOR if hi else WARNING_COLOR
            segs = [np.asarray(l) for l in w.get("lines", []) if len(l) >= 2]
            if segs:
                pts = np.vstack(segs)
                lines, off = [], 0
                for s in segs:
                    lines.append(np.r_[len(s), np.arange(off, off + len(s))])
                    off += len(s)
                poly = pv.PolyData(pts, lines=np.concatenate(lines))
                self._warn_marker.append((poly, pts.copy(), self._warning_displacement(pts)))
                acts.append(self.plotter.add_mesh(poly, color=color, line_width=8 if hi else 4, render_lines_as_tubes=True,
                                                  reset_camera=False, pickable=False))
            P = np.asarray(w.get("points", np.zeros((0, 3))))
            if len(P):
                pm = pv.PolyData(P.copy())
                self._warn_marker.append((pm, P.copy(), self._warning_displacement(P)))
                acts.append(self.plotter.add_mesh(pm, color=color, point_size=18 if hi else 12,
                                                  render_points_as_spheres=True, reset_camera=False, pickable=False))
        self._move_warning_markers(render=False)
        show = self.tabs.currentIndex() == 1
        for a in acts:
            a.SetVisibility(show)
            if self.clip_action_btn.isChecked() and hasattr(a.mapper, "AddClippingPlane"):
                a.mapper.AddClippingPlane(self.clip_plane)
        self.actors["warnings"] = acts
        self.plotter.render()

    def _ort_zeigen_loeschen(self):
        for a in self.actors.pop("ort_zeigen", []):
            self.plotter.remove_actor(a, render=False)

    def _ort_zeigen(self, text):
        """UI3 (TM6-Rest 7): Zeile „⚠ Werkstoffgrenze … bei x = …, y = …, z = … mm“ im Ergebnisbaum angeklickt → rote Kugel an
        dieser Stelle im 3D-Bild (Koordinaten stehen im Modellsystem; im Bild gilt der Gitterrahmen R). Rückgabe: True, wenn
        die Zeile einen Ort hatte."""
        import re
        import pyvista as pv
        self._ort_zeigen_loeschen()
        m = re.search(r"x = (-?[\d,.]+), y = (-?[\d,.]+), z = (-?[\d,.]+) mm", text)
        if "Werkstoffgrenze" not in text or m is None:
            return False
        ort = np.array([float(g.replace(",", ".")) for g in m.groups()], dtype=float)
        ort = np.asarray(self._grid_R(), float) @ ort
        r = 0.012 * float(self._modell_diagonale() or 100.0)
        akt = self.plotter.add_mesh(pv.Sphere(radius=r, center=ort), color="#e53935", pickable=False, reset_camera=False)
        self.actors["ort_zeigen"] = [akt]
        akt.SetVisibility(self.tabs.currentIndex() == 1)
        self.statusBar().showMessage("Werkstoffgrenze: die Stelle ist im 3D-Bild rot markiert.")
        self.plotter.render()
        return True

    def _on_eval_selection(self, selected, deselected):
        """Hinweis im Auswertungsbaum angeklickt: Markierung gelb hervorheben, Text in der Statuszeile."""
        idx = selected.indexes()
        data = str(self.eval_model.itemFromIndex(idx[0]).data()) if idx else ""
        try:
            self._ort_zeigen(self.eval_model.itemFromIndex(idx[0]).text() if idx else "")     # UI3: Ort der Werkstoffgrenze
        except Exception:                                    # noqa: BLE001 – nur eine Anzeigehilfe
            pass
        if data.startswith("result_warnings_"):
            i = int(data.rsplit("_", 1)[1])
            w = self.result_warnings[i]
            self._draw_result_warnings(highlight=i)
            self.statusBar().showMessage(f"{w['title']}: {w['text']}")
        elif getattr(self, "result_warnings", None):
            self._draw_result_warnings()
