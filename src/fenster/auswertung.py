"""Auswertung des Hauptfensters (N3, A5): Schnitt, Pfad, Messen, Hüllquader, Drehpunkt und Momentachsen, gespeicherte
Ansichten. Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
import numpy as np
import pyvista as pv
import vtk

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt

from src import units as UN
from src.bc_arten import Art
from src.geometry import grid_frame as GF
from src.fenster.hilfen import _art_oder_none, ue


class AuswertungMixin:

    def clear_measurements(self):
        if getattr(self, "_mess_schutz", False):                    # ME1: das Sammeln der Messreihe schaltet Schritte um,
            return                                                  # die Messungen des Nutzers sollen dabei stehen bleiben
        # AN1 (N105): die gelben Zwischenmarken angefangener Messungen („Punkte ohne Maß“) mit entfernen – vorher wurde nur die
        # Liste geleert, die Marken blieben im Bild stehen
        for an in list(getattr(self, "_mess_vorlaeufig", [])):
            try:
                self._anzeige_entfernen(an)
            except Exception:                                      # noqa: BLE001 – Marke schon weg
                pass
        self._measure_sel, self.measure_results = [], []
        self._mess_eintraege = []
        self._mess_vorlaeufig = []
        if hasattr(self, 'measurements_list'):
            self.measurements_list.clear()
        if hasattr(self, 'measurement_actors'):
            for act in self.measurement_actors:
                try:
                    self.plotter.remove_actor(act)
                except Exception:                                  # noqa: BLE001 – Textfeld im Bildschirmraum
                    self.plotter.renderer.RemoveViewProp(act)
            self.measurement_actors.clear()
        for an in getattr(self, "_mess_anzeigen", []):
            an.entfernen()
        self._mess_anzeigen = []
        self.plotter.render()
        if getattr(self, "mess_fenster", None) is not None:
            self.mess_fenster.liste_geaendert()

    # ------------------------------------------------------------------ Mess-Bedienfenster (BF1)
    def _mess_fenster_umschalten(self, an):
        """Knopf „Messen“ im Menüband: öffnet das Mess-Bedienfenster bzw. schließt es (Messen aus)."""
        mf = getattr(self, "mess_fenster", None)
        if mf is None:
            return
        if an:
            mf.zeigen()
        elif mf.isVisible():
            mf.schliessen()

    def _mess_fenster_aktualisieren(self, oeffnen=False, pfade=False):
        """Fenster dem Stand von Messen / Hüllquader / Punktwert / Pfad anpassen (kein Öffnen ohne `oeffnen`)."""
        mf = getattr(self, "mess_fenster", None)
        if mf is None:
            return
        if oeffnen and not mf.isVisible():
            mf.zeigen()
        mf.synchronisieren()
        if pfade:
            mf.pfade_sichtbarkeit()

    def _anzeige_entfernen(self, an):
        """Eine Bildschirmzeichnung (messmarken.Anzeige2D) ganz aus dem Bild nehmen."""
        for a in list(an.aktoren):
            try:
                self.plotter.remove_actor(a)
            except Exception:                                      # noqa: BLE001 – Textfeld im Bildschirmraum
                self.plotter.renderer.RemoveViewProp(a)
            if a in getattr(self, "measurement_actors", []):
                self.measurement_actors.remove(a)
        an.entfernen()
        if an in getattr(self, "_mess_anzeigen", []):
            self._mess_anzeigen.remove(an)

    def _measure_vorlaeufig_loeschen(self):
        """Gelbe Zwischenmarken der angefangenen Auswahl entfernen."""
        for an in getattr(self, "_mess_vorlaeufig", []):
            self._anzeige_entfernen(an)
        self._mess_vorlaeufig = []
        self.plotter.render()

    def _mess_eintrag_neu(self, text, anzeige=None, aktoren=(), res=None):
        """Zeile der Messliste samt den zugehörigen Bildteilen vermerken (zum einzelnen Löschen)."""
        self._mess_eintraege.append({"text": text, "anzeige": anzeige, "aktoren": list(aktoren), "res": res})
        self.measurements_list.addItem(text)
        if getattr(self, "mess_fenster", None) is not None:
            self.mess_fenster.liste_geaendert()

    def mess_eintrag_loeschen(self, zeilen):
        """Messungen mit den Zeilennummern `zeilen` aus Liste und Bild löschen."""
        for z in sorted({int(z) for z in zeilen}, reverse=True):
            if not (0 <= z < len(self._mess_eintraege)):
                continue
            e = self._mess_eintraege.pop(z)
            self.measurements_list.takeItem(z)
            if e["anzeige"] is not None:
                self._anzeige_entfernen(e["anzeige"])
            for a in e["aktoren"]:
                try:
                    self.plotter.remove_actor(a)
                except Exception:                                  # noqa: BLE001
                    self.plotter.renderer.RemoveViewProp(a)
                if a in getattr(self, "measurement_actors", []):
                    self.measurement_actors.remove(a)
            if e["res"] is not None and e["res"] in self.measure_results:
                self.measure_results.remove(e["res"])
        self.plotter.render()
        if getattr(self, "mess_fenster", None) is not None:
            self.mess_fenster.liste_geaendert()

    # ------------------------------------------------------------------ Schnittansicht
    def _model_bounds(self):
        """Hüllquader des Modells (CAD, sonst Voxel) für die Startlage und Größe des Schnitt-Werkzeugs."""
        meshes = [p["mesh"] for p in self.cad_parts] if self.cad_parts else []
        if not meshes and self.actors.get("voxel"):
            meshes = [self.actors["voxel"][0].mapper.GetInput()]
        if not meshes:
            return None
        b = np.array([m.bounds for m in meshes]).reshape(-1, 3, 2)
        return np.c_[b[:, :, 0].min(axis=0), b[:, :, 1].max(axis=0)].ravel()

    def on_clip_edit_toggled(self, checked):
        """'Schnittansicht bearbeiten': Werkzeug (Pfeile/Bögen) ein- oder ausblenden."""
        gz = getattr(self, "clip_gizmo", None)
        if gz is not None:
            gz.set_visible(checked)
            self.plotter.render()

    def on_clip_toggled(self, checked):
        self.clip_edit_btn.setEnabled(checked)
        if checked:
            bounds = self._model_bounds()
            if bounds is None:
                self.clip_action_btn.setChecked(False)
                self.clip_edit_btn.setEnabled(False)
                self.statusBar().showMessage("Schnittansicht: zuerst ein Modell laden.")
                return
            b = np.asarray(bounds).reshape(3, 2)
            center = b.mean(axis=1)
            o = np.array(self.clip_plane.GetOrigin())
            margin = 0.02 * (b[:, 1] - b[:, 0])
            if np.any(o <= b[:, 0] + margin) or np.any(o >= b[:, 1] - margin):
                # Ebene außerhalb oder auf dem Modellrand (z.B. Symmetriefläche bei 0) -> mittig setzen
                self.clip_plane.SetOrigin(*center)
            from src.clip_gizmo import ClipGizmo
            self._remove_clip_gizmo()
            self.clip_gizmo = ClipGizmo(self.plotter, bounds, self.clip_plane.GetNormal(), self.clip_plane.GetOrigin(),
                                        self._on_clip_plane_changed)
            self.clip_gizmo.set_visible(self.clip_edit_btn.isChecked())
            # GPU-Schnitt für CAD und Voxel (Setup)
            for key in ("cad", "voxel"):
                for act in self.actors.get(key, []):
                    if act.mapper.GetNumberOfClippingPlanes() == 0:
                        act.mapper.AddClippingPlane(self.clip_plane)
            for key, grp in self.actors.items():              # Submodell-Ergebnisflächen: der Schnitt geht auch durch sie
                if key.startswith("submodell_") and grp and grp[0].mapper.GetNumberOfClippingPlanes() == 0:
                    grp[0].mapper.AddClippingPlane(self.clip_plane)
            bc_keys = {b.get("key") for b in getattr(self, "bcs", [])}
            for key, grp in self.actors.items():              # UI3: Lager und Lasten (Flächen, Pfeile) werden mitgeschnitten
                if key in bc_keys:
                    for act in grp:
                        try:
                            if act.mapper.GetNumberOfClippingPlanes() == 0:
                                act.mapper.AddClippingPlane(self.clip_plane)
                        except AttributeError:
                            pass
            self._apply_section_view()
            self.statusBar().showMessage("Schnittansicht: Pfeile ziehen = verschieben, Bögen ziehen = drehen, "
                                         "Strg = Raster (15° bzw. runde Schritte).")
        else:
            self._remove_clip_gizmo()
            self._remove_section_cap()
            acts = self.actors.get("results")
            if acts and getattr(self, "result_surface", None) is not None:
                self._set_result_input(self.result_surface)      # volle (ungeschnittene) Fläche
            for group in self.actors.values():
                for act in group:
                    try:
                        if act.mapper.GetNumberOfClippingPlanes() > 0:
                            act.mapper.RemoveClippingPlane(self.clip_plane)
                    except Exception:
                        pass
            if acts:
                acts[0].SetVisibility(self.tabs.currentIndex() == 1)
            self._refresh_result_overlays()
            self._update_section_forces()                    # Eintrag „Schnittkräfte“ entfernen
            self._path_neu_bestimmen()                       # Pfad wieder entlang der Oberfläche (v4.2.17)
        if hasattr(self, "_si_schnitt_geaendert"):          # SI1: Stellung/Wiedergabe mit/ohne Schnitt neu zeigen
            self._si_schnitt_geaendert()
        self.plotter.render()

        if hasattr(self, 'tabs') and self.tabs.currentIndex() == 0 and hasattr(self, 'custom_style'):
            self.plotter.iren.style = self.custom_style   # über PyVista: bleibt auch nach Doppelklick (v4.0.0)

    def _set_result_input(self, ds):
        """
        Netz des Ergebnis-Actors tauschen (volle/geschnittene Fläche). Der Mapper färbt nach dem AKTIVEN Feld
        des Netzes (UsePointData) -> vorher die gewählte Ergebnisart aktivieren, sonst erscheinen beim Ziehen
        der Schnittebene die Farben eines anderen Feldes.
        """
        acts = self.actors.get("results")
        if not acts or ds is None:
            return
        name = UN.feld_anzeigename(getattr(self, "active_scalar", None) or self.result_combo.currentText())   # F16
        if name in ds.point_data:
            ds.set_active_scalars(name, preference="point")
        acts[0].mapper.SetInputData(ds)

    def _remove_clip_gizmo(self):
        gz = getattr(self, "clip_gizmo", None)
        if gz is not None:
            gz.remove()
        self.clip_gizmo = None

    def _on_clip_plane_changed(self, normal, origin, final):
        """Vom Schnitt-Werkzeug: während des Ziehens nur GPU-Vorschau, beim Loslassen exakte Schnittansicht."""
        self.clip_plane.SetNormal(*normal)
        self.clip_plane.SetOrigin(*origin)
        sf_ = self._bf_offen("schnitt")                   # UI3: offenes Schnitt-Fenster zeigt die neue Lage
        if sf_ is not None and hasattr(sf_, "felder_lesen"):
            sf_.felder_lesen()
        if final:
            self._apply_section_view()
        else:
            acts = self.actors.get("results")
            if acts and getattr(self, "result_surface", None) is not None:
                m = acts[0].mapper
                if m.GetInput() is not self.result_surface:
                    self._set_result_input(self.result_surface)
                if m.GetNumberOfClippingPlanes() == 0:
                    m.AddClippingPlane(self.clip_plane)
            cap = getattr(self, "slice_clip_actor", None)
            if cap is not None:
                cap.SetVisibility(False)
            for act in self.actors.get("minmax", []) + self.actors.get("principal", []):
                act.SetVisibility(False)
        if hasattr(self, "_si_schnitt_geaendert"):      # SI1: Stellung/Wiedergabe mit der neuen Ebene neu zeigen
            self._si_schnitt_geaendert()
        self.plotter.render()

    def _remove_section_cap(self):
        cap = getattr(self, "slice_clip_actor", None)
        if cap is not None:
            self.plotter.remove_actor(cap)
        self.slice_clip_actor = None
        self._section_cap_mesh = None

    def _apply_section_view(self):
        """
        Exakte Schnittansicht der Ergebnisse.
        CAD-Ansicht: Außenfläche und Schnittfläche werden in der UNVERFORMTEN Lage geschnitten und dann verformt
        (glatte CAD-Kontur, passt auch bei Überhöhung). Voxelansicht: Schnitt des verformten Voxelnetzes.
        """
        self._remove_section_cap()
        acts = self.actors.get("results")
        surf = getattr(self, "result_surface", None)
        if not self.clip_action_btn.isChecked() or not acts or surf is None:
            return
        import time
        t0 = time.time()
        normal = np.array(self.clip_plane.GetNormal())
        origin = np.array(self.clip_plane.GetOrigin())
        mapper = acts[0].mapper
        cap = None
        cache = getattr(self, "_cad_result_cache", None)
        if getattr(self, "result_cad_mode", False) and cache is not None:
            from src.postprocessing.section_cap import build_section_cap_deformed, clip_by_undeformed
            try:
                # Schnitt in der VERFORMTEN Lage: die gezeichnete Ebene liegt auf der Schnittkante (auch bei großer Überhöhung)
                clipped = clip_by_undeformed(surf, np.asarray(surf.points), normal, origin)
                mapper.RemoveAllClippingPlanes()
                self._set_result_input(clipped)
                if cache.get("raw_u") is None:                  # Verschiebung an den Punkten der Roh-Fläche, einmal je Lösung
                    vm = cache["voxel_mesh"]
                    cache["raw_u"] = np.nan_to_num(np.asarray(cache["mapper"].interpolate(
                        np.asarray(cache["cad_raw"].points, dtype=np.float64),
                        {"Verschiebung": np.asarray(vm.point_data["Verschiebung"])})["Verschiebung"]))
                cap = build_section_cap_deformed(cache["cad_raw"], cache["raw_u"], normal, origin, float(self.pitch or 1.0),
                                                 mapper=cache["mapper"], voxel_mesh=cache["voxel_mesh"], scale=cache["scale"],
                                                 field_names=[n for n in surf.point_data.keys() if n in cache["voxel_mesh"].point_data],
                                                 part_meshes=[p["mesh"] for p in self.cad_parts])
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.statusBar().showMessage(f"Schnittfläche nicht möglich ({e}) – nur Außenfläche geschnitten.")
                self._set_result_input(surf)
                if mapper.GetNumberOfClippingPlanes() == 0:
                    mapper.AddClippingPlane(self.clip_plane)
        else:
            self._set_result_input(surf)
            if mapper.GetNumberOfClippingPlanes() == 0:
                mapper.AddClippingPlane(self.clip_plane)
            solid = getattr(self, "solid_result_mesh", None)
            if solid is not None:
                from src.postprocessing.section_cap import _safe_origin
                n_unit = normal / np.linalg.norm(normal)
                o_safe, _ = _safe_origin(solid.points, n_unit, origin)   # Ebene genau auf Voxelknoten -> entarteter Schnitt
                cap = solid.slice(normal=n_unit, origin=o_safe)
                if cap.n_points:
                    # minimal zum Betrachter versetzen: liegt die Ebene auf einer Voxelfläche der Hülle, flimmert es sonst
                    cap.points = np.asarray(cap.points) - n_unit * 0.02 * float(self.pitch or 1.0)
        acts[0].SetVisibility(self.tabs.currentIndex() == 1)
        if cap is not None and cap.n_cells and UN.feld_anzeigename(self.active_scalar) in cap.point_data:
            cap.set_active_scalars(UN.feld_anzeigename(self.active_scalar))
            # einheitliche Normalen zur weggeschnittenen Seite (Voxelschnitt hat gemischt orientierte Flächen
            # -> ein Teil wurde als Rückseite dunkel beleuchtet, gesprenkeltes Bild)
            cap.point_data.active_normals = np.tile(-normal / np.linalg.norm(normal), (cap.n_points, 1))
            kwargs = dict(getattr(self, "mesh_kwargs", {}))
            kwargs["clim"] = mapper.GetScalarRange()
            kwargs["smooth_shading"] = False
            kwargs.pop("annotations", None)
            self.slice_clip_actor = self.plotter.add_mesh(cap, show_scalar_bar=False, reset_camera=False, **kwargs)
            self._section_cap_mesh = cap                     # Schnittfläche mit Feldern (für den Pfad, v4.2.17)
            self._sync_section_colors()
            self.slice_clip_actor.SetVisibility(self.tabs.currentIndex() == 1)
        self._refresh_result_overlays()
        self._update_section_forces()
        self._path_neu_bestimmen()                           # Pfad folgt der neuen Schnittfläche (v4.2.17)
        print(f"Schnittansicht aufgebaut in {time.time() - t0:.2f}s")

    # ------------------------------------------------------------------ Schnittkräfte (Roadmap I2.2, Doku 14)
    def _remove_section_forces_item(self):
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "section_forces":
                self.eval_model.removeRow(row)

    def _update_section_forces(self):
        """Kraft und Moment über die Schnittebene (aus dem Gleichgewicht der FE-Lösung, postprocessing/section_forces):
        Eintrag „Schnittkräfte“ im Auswertungsbaum und Statuszeile. Angegeben für den SICHTBAREN Teil (Seite der
        Normale): Kraft/Moment, die der weggeschnittene Teil auf ihn ausübt, Moment um den Flächenschwerpunkt."""
        res = getattr(self, "computed_results", None)
        praez = self._praezise_anzeige_aktiv()          # PR8: im Modus Exact aus dem Tet10-Ergebnis (Spannungsintegral)
        if (not self.clip_action_btn.isChecked() or not self.actors.get("results")
                or (not praez and (not res or "nodal_forces" not in res or not self.actors.get("voxel")))):
            self._remove_section_forces_item()
            self.section_forces = None
            self._sf_key = None
            return
        normal = np.array(self.clip_plane.GetNormal(), dtype=np.float64)
        origin = np.array(self.clip_plane.GetOrigin(), dtype=np.float64)
        version = (("praezise", self._praezise_version, self._praezise_lf, self._praezise_schritt) if praez
                   else getattr(self, "_result_version", 0))
        key = (version, tuple(np.round(normal, 9)), tuple(np.round(origin, 9)))
        if getattr(self, "_sf_key", None) == key:
            return                                           # gleiche Ebene (z. B. Animation): nichts neu rechnen
        self._sf_key = key
        try:
            if praez:
                sf = self._praezise_schnittkraefte(normal, origin)
            else:
                from src.postprocessing.section_forces import section_forces
                vox = self.actors["voxel"][0].mapper.GetInput()
                cache = getattr(self, "_cad_result_cache", None)
                if cache is not None and cache.get("mapper") is not None:
                    mapper, surf_raw = cache["mapper"], cache["cad_raw"]
                else:
                    mc = getattr(self, "_sf_mapper", None)
                    if mc is None or mc[0] != getattr(self, "_result_version", 0):
                        from src.physics.field_mapping import VoxelFieldMapper
                        surf_raw = self.cad_parts[0]["mesh"].copy()
                        for p_ in self.cad_parts[1:]:
                            surf_raw += p_["mesh"]
                        mc = (getattr(self, "_result_version", 0), VoxelFieldMapper(vox), surf_raw)
                        self._sf_mapper = mc
                    mapper, surf_raw = mc[1], mc[2]
                # Ebene, Netz und Knotenkräfte/Spannungen im Rahmen rechnen, Vektoren danach ins Modellsystem (F21)
                sf = section_forces(surf_raw, normal, origin, float(self.pitch or 1.0), mapper, GF.ergebnis_im_rahmen(res),
                                    part_meshes=[p_["mesh"] for p_ in self.cad_parts], voxel_points=np.asarray(vox.points))
                sf = GF.schnittkraefte_ins_modell(sf, self._grid_R())
        except Exception as e:                               # noqa: BLE001 – Auswertung darf die Ansicht nie stoppen
            import traceback
            traceback.print_exc()
            sf = None
            self.statusBar().showMessage(f"Schnittkräfte nicht möglich ({e})")
        self.section_forces = sf
        self._remove_section_forces_item()
        root = QStandardItem("Schnittkräfte (sichtbarer Teil)")
        root.setData("section_forces")
        root.setEditable(False)
        if sf is None:
            root.appendRow(QStandardItem("Die Schnittebene schneidet das Bauteil nicht."))
        else:
            n = sf["normal"]
            F, M = sf["F"], sf["M"] / 1000.0                  # Wirkung des weggeschnittenen Teils auf den sichtbaren (v4.2.17: schon so)
            cz = [UN.anzeige(c_, "L") for c_ in sf['centroid']]                 # F16: Anzeige in den gewählten Einheiten
            Fa, Ma = [UN.anzeige(x, "F") for x in F], [UN.anzeige(x, "M") for x in M]
            lines = [f"Schnittfläche {ue(sf['area'], 'A', '.2f')}, Schwerpunkt ({cz[0]:.2f}, {cz[1]:.2f}, "
                     f"{cz[2]:.2f}) {UN.einheit('L')}",
                     f"Normalkraft N = {ue(sf['N'], 'F', '.2f')} ({'Zug' if sf['N'] >= 0 else 'Druck'})",
                     f"Querkraft Q = {ue(sf['Q'], 'F', '.2f')}",
                     f"Biegemoment M_b = {ue(sf['M_b'] / 1000.0, 'M', '.4f')}",
                     f"Torsionsmoment M_t = {ue(sf['M_t'] / 1000.0, 'M', '.4f')}",
                     f"Kraft F = ({Fa[0]:.2f}, {Fa[1]:.2f}, {Fa[2]:.2f}) {UN.einheit('F')}",
                     f"Moment M = ({Ma[0]:.4f}, {Ma[1]:.4f}, {Ma[2]:.4f}) {UN.einheit('M')} um den Schwerpunkt",
                     f"Normale der Ebene ({n[0]:.3f}, {n[1]:.3f}, {n[2]:.3f}) – zeigt zum sichtbaren Teil"]
            if sf.get("method") == "spannungsintegral" and praez:
                lines.append("Aus dem Spannungsintegral des Tet10-Ergebnisses (CalculiX liefert keine inneren Knotenkräfte"
                             + ("; Ebene schneidet das verformte Netz, große Verformungen)" if self.praezise_ergebnis.auftrag.rechnung.grosse_verformung else ")"))
            if sf.get("method") == "gleichgewicht":
                Fs = np.asarray(sf["F_stress"])
                lines.append(f"Kontrolle aus den Spannungen: |F| = {ue(np.linalg.norm(Fs), 'F', '.2f')} "
                             f"(Abweichung zeigt, wie fein das Spannungsfeld aufgelöst ist)")
            if sf.get("bolts"):
                lines.append("Hinweis: Vorspannung von Schrauben ist in den Schnittkräften nicht enthalten.")
            for t in lines:
                it = QStandardItem(t)
                it.setEditable(False)
                root.appendRow(it)
            self.statusBar().showMessage(f"Schnittkräfte: N = {ue(sf['N'], 'F', '.1f')}, Q = {ue(sf['Q'], 'F', '.1f')}, "
                                         f"M_b = {ue(sf['M_b'] / 1000.0, 'M', '.3f')}, M_t = {ue(sf['M_t'] / 1000.0, 'M', '.3f')}")
        self.eval_model.appendRow(root)
        try:
            self.eval_tree.expand(root.index())
        except Exception:
            pass

    def _sync_section_colors(self):
        """Schnittfläche: gleiche Ergebnisart, Farbtabelle und Skala wie die Außenfläche."""
        cap = getattr(self, "slice_clip_actor", None)
        acts = self.actors.get("results")
        if cap is None or not acts:
            return
        sm, cm = acts[0].GetMapper(), cap.GetMapper()
        name = sm.GetArrayName()
        ds = cm.GetInput()
        if name and ds is not None and ds.GetPointData().HasArray(name):
            cm.SetScalarModeToUsePointFieldData()
            cm.SelectColorArray(name)
            cm.SetLookupTable(sm.GetLookupTable())
            cm.SetUseLookupTableScalarRange(sm.GetUseLookupTableScalarRange())
            cm.SetScalarRange(sm.GetScalarRange())
            cm.SetInterpolateScalarsBeforeMapping(sm.GetInterpolateScalarsBeforeMapping())
            cm.ScalarVisibilityOn()
            cap.SetVisibility(self.tabs.currentIndex() == 1)
        else:
            cap.SetVisibility(False)

    # ------------------------------------------------------------------ Pfadauswertung (Roadmap I3.6, Doku 13)
    PATH_SAMPLES = 400

    def _on_path_toggled(self, on):
        self._path_points = []
        self._path_line = None
        for a in self.actors.pop("path", []):
            self.plotter.remove_actor(a)
        if on:
            if getattr(self, "point_inspector_btn", None) is not None:
                self.point_inspector_btn.setChecked(False)
            if getattr(self, "measure_btn", None) is not None:
                self.measure_btn.setChecked(False)
            self.statusBar().showMessage("Pfad: Anfangspunkt per Rechtsklick auf die Ergebnisfläche wählen.")
        self.plotter.render()

    def _undeformed_point(self, point):
        """Punkt der (verformt angezeigten) Ergebnisfläche → Lage im unverformten Bauteil (nächster Flächenpunkt).
        Bei aktivem Schnitt ist die Fläche die Schnittfläche (v4.2.17)."""
        surf, is_cap = self._path_mesh()
        if surf is None or surf.n_points == 0 or surf.n_cells == 0:
            return np.asarray(point, dtype=np.float64)
        # Bis v4.2.23 der nächste Netzpunkt: der gewählte Punkt rastete auf einen Knoten der Ergebnisfläche ein (bei
        # groben Dreiecken um viele mm daneben). Jetzt der genaue Punkt auf dem angezeigten Dreieck, die unverformte Lage
        # baryzentrisch aus den Eckpunkten.
        from src.postprocessing.surface_path import SurfaceProjector
        base, tri, _ = self._path_surface()
        f = float(getattr(self, "_deform_factor", 0.0))
        key = (self._path_surf_key(), f, id(surf), surf.n_points)
        c = getattr(self, "_pick_proj_cache", None)
        if c is None or c[0] != key:
            c = (key, SurfaceProjector(np.asarray(surf.points, dtype=np.float64), tri))   # angezeigte (verformte) Lage
            self._pick_proj_cache = c
        _, cell, bary = c[1].project(np.asarray(point, dtype=np.float64))
        return bary[0] @ base[tri[cell[0]]]

    def _path_add_point(self, point):
        p = self._undeformed_point(point)
        if not getattr(self, "_path_points", []):          # neuer Pfad: alte Linie und Punkte weg
            self._path_line = None
            self._pfad_aktiv = None
            for a in self.actors.pop("path", []):
                self.plotter.remove_actor(a)
            self._pfade_zeichnen()
        self._path_points = (getattr(self, "_path_points", []) + [p])[-2:]
        cam = self.plotter.camera                           # Blickrichtung zur Orientierung der Flächennormalen
        v_ = np.asarray(cam.position, dtype=np.float64) - np.asarray(cam.focal_point, dtype=np.float64)
        self._path_view = v_ / np.linalg.norm(v_) if np.linalg.norm(v_) > 0 else None
        sph = pv.Sphere(radius=self._marker_radius(0.4), center=np.asarray(point, dtype=np.float64))
        a = self.plotter.add_mesh(sph, color="#ffcc00", pickable=False, reset_camera=False)
        self.actors.setdefault("path", []).append(a)
        if len(self._path_points) == 2:
            self._path_line = (np.asarray(self._path_points[0]), np.asarray(self._path_points[1]))
            self._path_sp = None
            try:
                s_, v_, name, sp = self.surface_path_values(self._path_points[0], self._path_points[1])
                self._path_sp = sp
                self.pfad_speichern(self._path_points[0], self._path_points[1], getattr(self, "path_mode", "gerade"))
                self._update_path_line()
                self._show_path_dialog(s_, v_, name, self._path_points[0], self._path_points[1], sp.points, sp)
                if getattr(sp, "hinweis", None):
                    self.statusBar().showMessage(sp.hinweis)
                elif getattr(sp, "laenge_strecke", None):
                    self.statusBar().showMessage(f"Pfad: projizierte Linie {ue(sp.s[-1], 'L', '.2f')}, "
                                                 f"gerade Strecke {ue(sp.laenge_strecke, 'L', '.2f')}")
            except Exception as e:                       # noqa: BLE001
                import traceback
                traceback.print_exc()
                self.statusBar().showMessage(f"Pfadauswertung nicht möglich ({e})")
            self._path_points = []
        else:
            self.statusBar().showMessage("Pfad: Endpunkt per Rechtsklick wählen.")
        self.plotter.render()

    def path_line_points(self, p0, p1, n=None):
        """Strecke p0 → p1 (unverformt) als Punkte in der angezeigten Lage: Punkt + Skalierung · Verschiebung (FE-
        Ansatzfunktionen), außerhalb des Materials unverschoben – so liegt die Linie im verformten Bauteil."""
        q = np.asarray(p0, dtype=np.float64)[None, :] + np.linspace(0.0, 1.0, int(n or self.PATH_SAMPLES))[:, None]             * (np.asarray(p1, dtype=np.float64) - np.asarray(p0, dtype=np.float64))[None, :]
        f = float(getattr(self, "_deform_factor", 0.0))
        vox = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        if f and vox is not None and "Verschiebung" in vox.point_data:
            self.path_values(p0, p1, n=2)                   # Abbilder (Mapper) für dieses Ergebnis bereitstellen
            u = self._path_mapper[1].interpolate(q, {"u": np.asarray(vox.point_data["Verschiebung"])})["u"]
            u = np.nan_to_num(np.asarray(u, dtype=np.float64).reshape(-1, 3))
            q = q + f * u
        return q

    def _update_path_line(self):
        """Aktiven Pfad (rot) und alle weiteren gespeicherten, sichtbaren Pfade (je eigene Farbe) zeichnen (ER1, N3)."""
        self._update_path_line_aktiv()
        self._pfade_zeichnen()

    def _update_path_line_aktiv(self):
        """Pfadlinie (rot, immer sichtbar – auch durch das Material) und Endpunkte in der aktuellen Verformung zeichnen
        (bis v3.15.0 nur die Klickpunkte, ohne Linie; Wunsch Nutzer)."""
        for a in self.actors.pop("path", []):
            self.plotter.remove_actor(a)
        if self._path_line is None or not self.actors.get("voxel") or not self._pfad_aktiv_sichtbar():
            return
        try:
            sp = getattr(self, "_path_sp", None)
            surf = self._path_mesh()[0]                      # Schnittfläche bei aktivem Schnitt, sonst Ergebnisfläche
            if sp is not None and surf is not None and getattr(sp, "key", None) != self._path_surf_key():
                sp = self._path_sp = self.surface_path_values(*self._path_line, n=len(sp.s))[3]   # neues Ergebnis
            if sp is not None and surf is not None:
                q = sp.at(np.asarray(surf.points))           # auf der angezeigten (verformten) Fläche
            else:
                q = self.path_line_points(*self._path_line)
        except Exception:                                    # noqa: BLE001
            return
        line = pv.lines_from_points(q)
        coord = vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        m2 = vtk.vtkPolyDataMapper2D()
        m2.SetInputData(line)
        m2.SetTransformCoordinate(coord)
        a2 = vtk.vtkActor2D()
        a2.SetMapper(m2)
        a2.GetProperty().SetColor(1.0, 0.1, 0.1)
        a2.GetProperty().SetLineWidth(3)
        a2.PickableOff()
        self.plotter.renderer.AddActor(a2)
        acts = [a2]
        r = self._marker_radius(0.4)
        for c in (q[0], q[-1]):
            acts.append(self.plotter.add_mesh(pv.Sphere(radius=r, center=c), color="#ffcc00", pickable=False,
                                              reset_camera=False))
        if sp is not None and getattr(sp, "strecke", None) is not None and surf is not None and len(q) > 1:
            # gerade Strecke zwischen den Endpunkten (Art „gerade“, ab v4.3.0): gelb, dünn, neben der projizierten Linie
            m3 = vtk.vtkPolyDataMapper2D()
            m3.SetInputData(pv.lines_from_points(np.vstack([q[0], q[-1]])))
            m3.SetTransformCoordinate(coord)
            a3 = vtk.vtkActor2D()
            a3.SetMapper(m3)
            a3.GetProperty().SetColor(1.0, 0.8, 0.0)
            a3.GetProperty().SetLineWidth(1.5)
            a3.PickableOff()
            self.plotter.renderer.AddActor(a3)
            acts.append(a3)
        self.actors["path"] = acts
        self._messungen_sichtbarkeit()
        self.plotter.render()

    def path_values(self, p0, p1, n=None, name=None):
        """Werte der Ergebnisart entlang der Strecke p0 → p1 (unverformt), mit den FE-Ansatzfunktionen des Voxelnetzes.
        Rückgabe (Weg in mm, Werte, Name); außerhalb des Materials NaN."""
        from src.physics.field_mapping import VoxelFieldMapper
        name = name or self.active_scalar
        vox = self.actors["voxel"][0].mapper.GetInput()
        if name not in vox.point_data:
            raise ValueError(f"Ergebnisart {name} liegt nicht als Knotenfeld vor")
        mc = getattr(self, "_path_mapper", None)
        if mc is None or mc[0] != getattr(self, "_result_version", 0):
            cache = getattr(self, "_cad_result_cache", None)
            m = cache["mapper"] if cache is not None and cache.get("mapper") is not None else VoxelFieldMapper(vox)
            mc = (getattr(self, "_result_version", 0), m)
            self._path_mapper = mc
        n = int(n or self.PATH_SAMPLES)
        p0, p1 = np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
        t = np.linspace(0.0, 1.0, n)
        q = p0[None, :] + t[:, None] * (p1 - p0)[None, :]
        v = mc[1].interpolate(q, {"v": np.asarray(vox.point_data[name])})["v"]
        return t * float(np.linalg.norm(p1 - p0)), np.asarray(v, dtype=np.float64), name

    # ------------------------------------------------------------------ Gespeicherte Pfade (ER1, Nutzerprüfung N3)
    PFAD_FARBEN = [(0.95, 0.45, 0.0), (0.15, 0.65, 0.15), (0.2, 0.45, 0.95), (0.7, 0.2, 0.8), (0.0, 0.65, 0.65),
                   (0.55, 0.45, 0.0)]

    def _pfad_aktiv_sichtbar(self):
        i = getattr(self, "_pfad_aktiv", None)
        pf = getattr(self, "pfade", [])
        return i is None or not (0 <= i < len(pf)) or bool(pf[i].get("sichtbar", True))

    def _pfade_liste_neu(self):
        """Liste „Pfade“ in der Seitenleiste aus `self.pfade` neu aufbauen (Haken = sichtbar)."""
        lw = getattr(self, "pfade_list", None)
        if lw is None:
            return
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtWidgets import QListWidgetItem
        from src.postprocessing.surface_path import PATH_MODES
        arten = dict(PATH_MODES)
        lw.blockSignals(True)
        lw.clear()
        for pf in self.pfade:
            it = QListWidgetItem(f"{pf['name']} – {arten.get(pf.get('art'), pf.get('art', ''))}")
            it.setFlags(it.flags() | _Qt.ItemIsUserCheckable)
            it.setCheckState(_Qt.Checked if pf.get("sichtbar", True) else _Qt.Unchecked)
            lw.addItem(it)
        i = getattr(self, "_pfad_aktiv", None)
        if i is not None and 0 <= i < lw.count():
            lw.setCurrentRow(i)
        lw.blockSignals(False)
        if getattr(self, "pfad_loeschen_btn", None) is not None:
            self.pfad_loeschen_btn.setEnabled(bool(self.pfade))
        if getattr(self, "mess_fenster", None) is not None:
            self.mess_fenster.pfade_sichtbarkeit()

    def pfad_speichern(self, p0, p1, art):
        """Fertigen Pfad (unverformte Endpunkte) in die Liste aufnehmen; er wird der aktive. Rückgabe: Index."""
        nummern = [int(str(pf["name"]).split()[-1]) for pf in self.pfade if str(pf["name"]).split()[-1].isdigit()]
        self.pfade.append({"name": f"Pfad {1 + max(nummern or [0])}", "p0": [float(x) for x in p0],
                           "p1": [float(x) for x in p1], "art": str(art), "sichtbar": True})
        self._pfad_aktiv = len(self.pfade) - 1
        self._pfade_liste_neu()
        if hasattr(self, "_mark_modified"):
            self._mark_modified("Pfad")
        return self._pfad_aktiv

    def _pfad_zeile_gewaehlt(self, row):
        """Zeile in der Pfadliste gewählt: dieser Pfad wird der aktive (rote) Pfad."""
        if row is None or not (0 <= row < len(self.pfade)):
            return
        self._pfad_aktiv = int(row)
        pf = self.pfade[row]
        self.path_mode = pf["art"]
        if getattr(self, "path_menu", None) is not None:
            for a in self.path_menu.actions():
                a.setChecked(a.data() == pf["art"])
        if not self.actors.get("voxel"):
            return
        self._path_line = (np.asarray(pf["p0"], dtype=np.float64), np.asarray(pf["p1"], dtype=np.float64))
        try:
            self._path_sp = self.surface_path_values(*self._path_line, art=pf["art"])[3]
        except Exception:                                        # noqa: BLE001 – keine Ergebnisfläche
            self._path_sp = None
        self._update_path_line()

    def _pfad_haken(self, item):
        """Haken in der Pfadliste: Pfad ein-/ausblenden."""
        row = self.pfade_list.row(item)
        if not (0 <= row < len(self.pfade)):
            return
        from PySide6.QtCore import Qt as _Qt
        self.pfade[row]["sichtbar"] = item.checkState() == _Qt.Checked
        if hasattr(self, "_mark_modified"):
            self._mark_modified("Pfad")
        self._update_path_line()

    def pfad_diagramm(self, row):
        """Diagramm des gespeicherten Pfads `row` (Doppelklick in der Liste)."""
        if not (0 <= row < len(self.pfade)) or not self.actors.get("voxel"):
            return None
        pf = self.pfade[row]
        s_, v_, name, sp = self.surface_path_values(pf["p0"], pf["p1"], art=pf["art"])
        return self._show_path_dialog(s_, v_, name, np.asarray(pf["p0"]), np.asarray(pf["p1"]), sp.points, sp)

    def pfad_loeschen(self, row=None):
        """Pfad `row` (sonst der in der Liste gewählte) löschen."""
        if row is None:
            row = self.pfade_list.currentRow() if getattr(self, "pfade_list", None) is not None else -1
        if not (0 <= row < len(self.pfade)):
            return False
        del self.pfade[row]
        self._pfad_aktiv = None
        self._path_line = None
        self._path_sp = None
        for a in self.actors.pop("path", []):
            self.plotter.remove_actor(a)
        self._pfade_liste_neu()
        if hasattr(self, "_mark_modified"):
            self._mark_modified("Pfad")
        self._pfade_zeichnen()
        return True

    def pfade_zuruecksetzen(self, pfade=None):
        """Pfadliste leeren bzw. aus dem Projekt setzen (Neu, Laden)."""
        self.pfade = []
        for pf in pfade or []:
            try:
                self.pfade.append({"name": str(pf.get("name") or f"Pfad {len(self.pfade) + 1}"),
                                   "p0": [float(x) for x in pf["p0"]][:3], "p1": [float(x) for x in pf["p1"]][:3],
                                   "art": str(pf.get("art", "gerade")), "sichtbar": bool(pf.get("sichtbar", True))})
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        self._pfad_aktiv = None
        self._pfade_liste_neu()

    def _pfade_zeichnen(self):
        """Alle sichtbaren gespeicherten Pfade außer dem aktiven (der wird rot gezeichnet) auf der angezeigten Fläche:
        Linie und Endpunkte in der Farbe des Pfads."""
        for a in self.actors.pop("pfade", []):
            self.plotter.remove_actor(a)
        pf_alle = getattr(self, "pfade", [])
        if not pf_alle or not self.actors.get("voxel") or not self.actors.get("results"):
            return
        surf = self._path_mesh()[0]
        if surf is None or surf.n_points == 0:
            return
        acts = []
        r = self._marker_radius(0.4)
        coord = vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        aktiv = getattr(self, "_pfad_aktiv", None) if getattr(self, "_path_line", None) is not None else None
        for i, pf in enumerate(pf_alle):
            if i == aktiv or not pf.get("sichtbar", True):
                continue
            # MS1: Linie je Pfad zwischenspeichern – früher wurden bei jedem neuen Pfad ALLE gespeicherten Pfade neu auf die
            # Fläche gelegt (je eine Interpolation über alle Flächenpunkte, Prüfbaugruppe 1 Mio. Punkte: 15 s → 146 s bei 14 Pfaden)
            zk = (self._path_surf_key(), id(surf), float(getattr(self, "_deform_factor", 0.0)), tuple(pf["p0"]), tuple(pf["p1"]),
                  pf["art"])
            zc = self.__dict__.setdefault("_pfad_linien_cache", {})
            q = zc.get(zk)
            if q is None:
                try:
                    sp = self.surface_path_values(pf["p0"], pf["p1"], art=pf["art"])[3]
                    q = sp.at(np.asarray(surf.points))
                except Exception:                                # noqa: BLE001 – Pfad liegt nicht auf dieser Fläche
                    continue
                if len(zc) > 64:
                    zc.clear()
                zc[zk] = q
            farbe = self.PFAD_FARBEN[i % len(self.PFAD_FARBEN)]
            m2 = vtk.vtkPolyDataMapper2D()
            m2.SetInputData(pv.lines_from_points(q))
            m2.SetTransformCoordinate(coord)
            a2 = vtk.vtkActor2D()
            a2.SetMapper(m2)
            a2.GetProperty().SetColor(*farbe)
            a2.GetProperty().SetLineWidth(3)
            a2.PickableOff()
            self.plotter.renderer.AddActor(a2)
            acts.append(a2)
            for c in (q[0], q[-1]):
                acts.append(self.plotter.add_mesh(pv.Sphere(radius=r, center=c), color=farbe, pickable=False,
                                                  reset_camera=False))
        self.actors["pfade"] = acts
        self._messungen_sichtbarkeit()
        self.plotter.render()

    # ------------------------------------------------------------------ Verdrehung um eine Achse (ab v3.16.0)
    def _moment_axes(self):
        """Achsen der Drehmomente im Modell: [(Beschriftung, Punkt, Richtung)] – Drehmoment (Vektor = Achse, Punkt =
        Bezugspunkt der Fläche), Remote-Kraft/starre Kopplung mit Zusatzmoment (Punkt = Kraftangriffspunkt).
        Punkt und Richtung im RAHMEN (rechnen mit dem Netz); die Randbedingungen stehen im Modellsystem."""
        out = []
        R_ = self._grid_R()
        for b0 in self.bcs:
            try:
                b = GF.bc_in_rahmen(b0, R_)
            except ValueError:                               # freie Komponenten bei gedrehtem Gitter: keine Achse
                continue
            if b.get("type") != "force":
                continue
            vec, pt = None, None
            if _art_oder_none(b.get("type"), b.get("subtype"), b.get("art")) == Art.MOMENT:
                try:
                    vec = np.asarray(b.get("value"), dtype=np.float64).reshape(3)
                except Exception:                            # noqa: BLE001
                    vec = None
                pt = b.get("torque_center")
            elif b.get("remote_moment") is not None and b.get("remote_point") is not None:
                vec = np.asarray(b["remote_moment"], dtype=np.float64).reshape(3)
                pt = b["remote_point"]
            if vec is None or not np.linalg.norm(vec) > 0:
                continue
            if pt is None:
                pt = self._model_center()
            out.append((f"Drehmoment {b.get('name', '')}".strip(), np.asarray(pt, dtype=np.float64),
                        vec / np.linalg.norm(vec)))
        return out

    def _model_center(self):
        vox = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        if vox is not None and vox.n_points:
            b = np.asarray(vox.bounds, dtype=np.float64)
            return 0.5 * (b[0::2] + b[1::2])
        pe = getattr(self, "praezise_ergebnis", None)             # Modus Exact: Mitte des Tet10-Netzes im Rahmen
        if pe is not None and len(pe.netz.knoten):
            p = np.asarray(pe.netz.knoten, dtype=np.float64) @ self._grid_R().T
            return 0.5 * (p.min(axis=0) + p.max(axis=0))
        return np.zeros(3)

    def rotation_reference(self):
        """Bezug der Verdrehung: dict point, axis (Einheitsvektor), label. Standard: Achse des ersten Drehmoments,
        sonst Z-Achse durch die Mitte des Modells."""
        ref = getattr(self, "_rotation_ref", None)
        if ref is None:
            m = self._moment_axes()
            if m:
                ref = {"label": m[0][0], "point": m[0][1], "axis": m[0][2]}
            else:
                ref = {"label": "Z", "point": self._model_center(), "axis": self._grid_R() @ np.array([0.0, 0.0, 1.0])}
        return ref

    def set_rotation_reference(self, point, axis, label="frei"):
        """Achse der Verdrehung setzen und die Anzeige neu aufbauen (auch für Tests / Schnittstelle)."""
        a = np.asarray(axis, dtype=np.float64).reshape(3)
        if not np.linalg.norm(a) > 0:
            raise ValueError("Achse ohne Richtung")
        # Punkt und Achse kommen vom Nutzer im Modellsystem; intern im Rahmen (F21)
        a = self._pt_rahmen(a)
        self._rotation_ref = {"label": str(label), "point": self._pt_rahmen(np.asarray(point, dtype=np.float64).reshape(3)),
                              "axis": a / np.linalg.norm(a)}
        self._update_rotation_label()
        if getattr(self, "modus", "schnell") == "praezise" and getattr(self, "praezise_ergebnis", None) is not None:
            self._praezise_cache = None                                      # UA3: Verdrehung neu am Tet10-Netz
            self._praezise_anz_key = None
            self.update_results_visualization()
        elif getattr(self, "computed_displacements", None) is not None and self.actors.get("voxel"):
            self._result_version = getattr(self, "_result_version", 0) + 1   # Anzeige-Caches neu (CAD-Fläche)
            self.update_results_visualization()
        self._ru_buchen("Drehachse der Verdrehung geändert")                 # U1: Bezug gehört zum Rückgängig-Zustand

    def _update_rotation_label(self):
        ref = self.rotation_reference()
        p, a = self._pt_modell(ref["point"]), self._pt_modell(ref["axis"])      # Anzeige im Modellsystem
        if getattr(self, "rot_axis_label", None) is not None:
            pa_ = [UN.anzeige(float(x), "L") for x in p]
            self.rot_axis_label.setText(f"{ref['label']}: Achse ({a[0]:.3g}, {a[1]:.3g}, {a[2]:.3g}) durch "
                                        f"({pa_[0]:.2f}, {pa_[1]:.2f}, {pa_[2]:.2f}) {UN.einheit('L')}")

    def _rotation_field(self, voxel_mesh, disp, h=None):
        """Verdrehung jedes Knotens um die Bezugsachse in Grad (rechte Hand um die Achse positiv): Winkel zwischen
        dem Abstandsvektor zur Achse vorher (r) und nachher (r + u), beide senkrecht zur Achse. Näher als ein
        Voxelabstand (Exact: mittlere Elementkante `h`) an der Achse ist der Winkel nicht bestimmt (NaN)."""
        ref = self.rotation_reference()
        self._update_rotation_label()
        a, c = ref["axis"], ref["point"]                 # Rahmen, wie Netz und Verschiebung (disp im Rahmen)
        P = np.asarray(voxel_mesh.points, dtype=np.float64)
        U = np.asarray(disp, dtype=np.float64)
        h = float(h if h else (self.pitch or 0.0)) or 1e-9

        def block(ab):                                   # elementweise je Knoten: Blöcke auf Threads, gleiches Ergebnis
            X = P[ab[0]:ab[1]] - c[None, :]
            r = X - np.outer(X @ a, a)
            Ub = U[ab[0]:ab[1]]
            r2 = r + Ub - np.outer(Ub @ a, a)
            phi_b = np.degrees(np.arctan2(np.cross(r, r2) @ a, np.einsum("ij,ij->i", r, r2)))
            phi_b[np.linalg.norm(r, axis=1) < h] = np.nan
            return phi_b
        n = len(P)
        if n < 400_000:
            return block((0, n))
        from src.postprocessing import field_codec as fc
        cuts = np.linspace(0, n, fc.THREADS + 1).astype(int)
        return np.concatenate(fc.parallel(block, list(zip(cuts[:-1], cuts[1:]))))

    def edit_rotation_reference(self):
        """Dialog: Achse (X, Y, Z, frei oder Drehmoment) und Bezugspunkt der Verdrehung (Modellsystem)."""
        ref = dict(self.rotation_reference())
        ref["point"], ref["axis"] = self._pt_modell(ref["point"]), self._pt_modell(ref["axis"])   # Rahmen → Modell
        dlg = QDialog(self)
        dlg.setWindowTitle("Drehachse der Verdrehung")
        lay = QFormLayout(dlg)
        info = QLabel("Verdrehung = Drehwinkel jedes Punkts um diese Achse (rechte Hand, Daumen in Achsrichtung "
                      "positiv). Näher als ein Voxel an der Achse: kein Wert.")
        info.setWordWrap(True)
        lay.addRow(info)
        combo = QComboBox()
        moments = [(lb, self._pt_modell(pt_), self._pt_modell(ax__)) for lb, pt_, ax__ in self._moment_axes()]
        choices = [("X", None, np.array([1.0, 0, 0])), ("Y", None, np.array([0, 1.0, 0])),
                   ("Z", None, np.array([0, 0, 1.0])), ("frei", None, None)] + moments
        combo.addItems([c[0] for c in choices])
        lay.addRow("Achse:", combo)

        def trio(vals, art=None):                               # art: Größenart des Wertes (F16), None = ohne Einheit
            row, eds = QHBoxLayout(), []
            for v in vals:
                e = QLineEdit(f"{(UN.anzeige(float(v), art) if art else float(v)):.6g}")
                e.setMaximumWidth(90)
                row.addWidget(e)
                eds.append(e)
            w_ = QWidget()
            w_.setLayout(row)
            return w_, eds
        pw, pe = trio(ref["point"], "L")
        aw, ae = trio(ref["axis"])
        lay.addRow(f"Bezugspunkt ({UN.einheit('L')}):", pw)
        lay.addRow("Richtung (frei):", aw)
        center_btn = QPushButton("Mitte des Modells")
        lay.addRow("", center_btn)

        def put(eds, v, art=None):
            for e, x in zip(eds, v):
                e.setText(f"{(UN.anzeige(float(x), art) if art else float(x)):.6g}")
        center_btn.clicked.connect(lambda *_: put(pe, self._pt_modell(self._model_center()), "L"))

        def on_choice(i):
            lbl, pt, ax_ = choices[i]
            for e in ae:
                e.setEnabled(lbl == "frei")
            if ax_ is not None:
                put(ae, ax_)
            if pt is not None:
                put(pe, pt, "L")
        i0 = next((i for i, c in enumerate(choices) if c[0] == ref["label"]), 3)
        combo.setCurrentIndex(i0)
        on_choice(i0)
        combo.currentIndexChanged.connect(on_choice)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        try:
            pt = [UN.zahl_lesen(e.text(), "L") for e in pe]
            ax_ = [float(e.text().replace(",", ".")) for e in ae]
            self.set_rotation_reference(pt, ax_, combo.currentText())
        except ValueError as e:
            QMessageBox.warning(self, "Drehachse", f"Ungültige Eingabe: {e}")
            return None
        return self._rotation_ref

    def set_path_mode(self, mode):
        """Art des Pfads (surface_path.PATH_MODES); ein vorhandener Pfad wird neu bestimmt."""
        from src.postprocessing.surface_path import PATH_MODES
        if mode not in dict(PATH_MODES):
            raise ValueError(f"unbekannte Pfad-Art {mode}")
        self.path_mode = mode
        for a in self.path_menu.actions():
            a.setChecked(a.data() == mode)
        self._path_neu_bestimmen(diagramm_zeigen=True)           # ausdrücklicher Wunsch: Pfad-Art gewählt
        return mode

    def _path_neu_bestimmen(self, diagramm_zeigen=False):
        """Vorhandenen Pfad (gleiche Endpunkte, unverformt) auf der aktuellen Fläche – Ergebnisfläche oder, bei aktivem
        Schnitt, Schnittfläche – neu bestimmen, Linie erneuern. UB2 (N139): das Diagramm wird nur erneuert, wenn es gerade offen
        ist (an gleicher Stelle, das alte Fenster schließt), und nur auf ausdrücklichen Wunsch (diagramm_zeigen, z. B. Wahl der
        Pfad-Art) neu geöffnet – nicht mehr bei jedem Klick im Schnittmenü. Ohne Pfad: nichts."""
        if getattr(self, "_path_line", None) is None or getattr(self, "_path_sp", None) is None:
            return False
        i_ = getattr(self, "_pfad_aktiv", None)
        if i_ is not None and 0 <= i_ < len(self.pfade):
            self.pfade[i_]["art"] = getattr(self, "path_mode", "gerade")
            self._pfade_liste_neu()
        try:
            s_, v_, name, sp = self.surface_path_values(*self._path_line)
            self._path_sp = sp
            self._update_path_line()
            alt = getattr(self, "_path_dialog", None)
            try:
                offen = alt is not None and alt.isVisible()
            except RuntimeError:                         # Fenster schon zerstört
                offen = False
            if offen or diagramm_zeigen:
                geo = alt.geometry() if offen else None
                dlg = self._show_path_dialog(s_, v_, name, self._path_line[0], self._path_line[1], sp.points, sp)
                if offen:
                    alt.close()
                    dlg.setGeometry(geo)
        except Exception as e:                           # noqa: BLE001
            self.statusBar().showMessage(f"Pfad nicht möglich ({e})")
            return False
        return True

    def _path_mesh(self):
        """(Fläche, ist_Schnittfläche): der Pfad folgt bei aktivem Schnitt der Schnittfläche (v4.2.17, Wunsch Nutzer),
        sonst der Ergebnisfläche. Die Schnittfläche trägt dieselben Felder (CAD: aus dem Voxelnetz interpoliert,
        Voxelansicht: Schnitt des verformten Voxelnetzes) und die Verschiebung zum Zurückrechnen in die unverformte Lage."""
        m = getattr(self, "_section_cap_mesh", None)
        if m is not None and getattr(self, "slice_clip_actor", None) is not None and self.clip_action_btn.isChecked():
            if m.n_cells and m.n_points:
                return m, True
        return getattr(self, "result_surface", None), False

    def _path_surf_key(self):
        surf, is_cap = self._path_mesh()
        plane = (tuple(np.round(self.clip_plane.GetNormal(), 9)), tuple(np.round(self.clip_plane.GetOrigin(), 9)),
                 float(getattr(self, "_deform_factor", 0.0))) if is_cap else None
        return (getattr(self, "_result_version", 0), bool(getattr(self, "result_cad_mode", False)),
                0 if surf is None else surf.n_points, 0 if surf is None else surf.n_cells, is_cap, plane)

    def _path_surface(self):
        """Ergebnisfläche (bei aktivem Schnitt die Schnittfläche) in unverformter Lage + Projektor für den Pfad (je
        Ergebnis, Darstellung und Schnittebene zwischengespeichert)."""
        from src.postprocessing.surface_path import SurfaceProjector, _triangles
        surf, is_cap = self._path_mesh()
        if surf is None or surf.n_points == 0:
            raise ValueError("keine Ergebnisfläche")
        cad = bool(getattr(self, "result_cad_mode", False))
        key = self._path_surf_key()
        c = getattr(self, "_path_surf_cache", None)
        if c is not None and c[0] == key:
            return c[1], c[2], c[3]
        cache = getattr(self, "_cad_result_cache", None)
        if not is_cap and cad and cache is not None and cache.get("surf") is surf:
            base = np.asarray(cache["base"], dtype=np.float64)
        else:
            f = float(getattr(self, "_deform_factor", 0.0))
            u = np.asarray(surf.point_data["Verschiebung"], dtype=np.float64) if "Verschiebung" in surf.point_data else 0.0
            base = np.asarray(surf.points, dtype=np.float64) - f * u
        tri = _triangles(surf)
        proj = SurfaceProjector(base, tri)
        self._path_surf_cache = (key, base, tri, proj)
        return base, tri, proj

    def surface_path_values(self, p0, p1, n=None, name=None, art=None):
        """Pfad entlang der Ergebnisfläche von p0 nach p1 (unverformt, ab v3.16.0) und die Werte der Ergebnisart darauf:
        Knotenwerte der angezeigten Fläche, baryzentrisch – genau die Farben, die man sieht. Rückgabe (Weg in mm, Werte,
        Name, SurfacePath)."""
        from src.postprocessing.surface_path import make_path
        name = name or self.active_scalar
        base, tri, proj = self._path_surface()
        sp = make_path(base, tri, p0, p1, mode=art or getattr(self, "path_mode", "gerade"), n=int(n or self.PATH_SAMPLES),
                       projector=proj, ansicht=getattr(self, "_path_view", None))
        sp.key = self._path_surf_key()
        surf = self._path_mesh()[0]
        if name in surf.point_data:
            v = sp.at(np.asarray(surf.point_data[name], dtype=np.float64))
        else:                                                # Feld nicht auf der Fläche: FE-Ansatzfunktionen
            vox = self.actors["voxel"][0].mapper.GetInput()
            if name not in vox.point_data:
                raise ValueError(f"Ergebnisart {name} liegt nicht als Knotenfeld vor")
            self.path_values(p0, p1, n=2, name=name)
            v = self._path_mapper[1].interpolate(sp.points, {"v": np.asarray(vox.point_data[name])})["v"]
        return sp.s, np.asarray(v, dtype=np.float64), name, sp

    def _show_path_dialog(self, s_, v_, name, p0, p1, pts=None, sp_=None):
        """Diagramm Wert über Weg (nicht modal), CSV-Export."""
        from src.ui.diagramm import Diagramm, polster, weg_titel
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Pfad: {UN.feld_anzeigename(name)}")
        dlg.resize(720, 460)
        lay = QVBoxLayout(dlg)
        ok_ = np.isfinite(v_)
        p0m, p1m = self._pt_modell(p0), self._pt_modell(p1)           # angezeigt im Modellsystem (F21)
        ptsm = None if pts is None else self._pt_modell(np.asarray(pts, dtype=float))
        p0a, p1a = [UN.anzeige(float(x), "L") for x in p0m], [UN.anzeige(float(x), "L") for x in p1m]
        fl_, fv_ = UN.faktor("L"), UN.feld_faktor(name)              # F16: Diagramm in den gewählten Einheiten
        name_a = UN.feld_anzeigename(name)
        s_a, v_a = np.asarray(s_) * fl_, np.asarray(v_) * fv_
        lay.addWidget(QLabel(f"von ({p0a[0]:.2f}, {p0a[1]:.2f}, {p0a[2]:.2f}) bis ({p1a[0]:.2f}, {p1a[1]:.2f}, {p1a[2]:.2f}) "
                             f"{UN.einheit('L')}, Länge {ue(s_[-1], 'L', '.2f')}"
                         + (f" (gerade Strecke {ue(sp_.laenge_strecke, 'L', '.2f')}, projiziert auf die Fläche)" if getattr(sp_, "laenge_strecke", None) else "")
                         + " – " + ("entlang der Oberfläche" if pts is not None else "Werte durch das Material")
                             + " (unverformte Lage); "
                             + (f"min {np.nanmin(v_a):.4g}, max {np.nanmax(v_a):.4g}" if ok_.any() else "kein Material")))
        dia = Diagramm(weg_titel(), name_a, legende=False, dateiname="pfad")
        dia.linie(name_a, breite=2.0).setze(s_a[ok_], v_a[ok_])
        dia.bereich(x=(0.0, float(s_a[-1]) or 1.0), y=polster(np.nanmin(v_a), np.nanmax(v_a)) if ok_.any() else None)
        lay.addWidget(dia, 1)
        btn = QPushButton("Als CSV speichern …")

        def save_csv():
            path, _ = QFileDialog.getSaveFileName(dlg, "Pfad als CSV", "pfad.csv", "CSV (*.csv)")
            if path:
                self.save_path_csv(path, s_, v_, name, p0m, p1m, ptsm)
        btn.clicked.connect(save_csv)
        lay.addWidget(btn)
        dlg.setModal(False)
        dlg.diagramm = dia
        dlg.show()
        self._path_dialog = dlg
        self._path_last = (s_, v_, name, p0, p1, pts)
        return dlg

    @staticmethod
    def save_path_csv(path, s_, v_, name, p0, p1, pts=None):
        """pts: Punkte des Pfads (entlang der Oberfläche); ohne: gerade Strecke p0 → p1.
        Eingabe intern (mm, Feldeinheit intern); geschrieben im gewählten Einheitensystem (F16), im Standard wie bisher."""
        p0, p1 = np.asarray(p0), np.asarray(p1)
        fl, fv, el = UN.faktor("L"), UN.feld_faktor(name), UN.einheit("L")
        std = UN.ist_standard()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# Pfad von {list(np.round(p0 * fl, 4))} bis {list(np.round(p1 * fl, 4))} {el}; "
                     f"Ergebnisart {UN.feld_anzeigename(name)}\n")
            fh.write(f"weg_{el};x_{el};y_{el};z_{el};" + ("wert" if std else f"wert_{UN.feld_einheit(name)}") + "\n")
            L = float(s_[-1]) or 1.0
            for i, (a, b) in enumerate(zip(s_, v_)):
                q = (np.asarray(pts[i]) if pts is not None else p0 + (a / L) * (p1 - p0)) * fl
                fh.write(f"{a * fl:.6g};{q[0]:.6g};{q[1]:.6g};{q[2]:.6g};"
                         f"{'' if not np.isfinite(b) else f'{b * fv:.8g}'}\n")
        return path

    # ------------------------------------------------------------------ Messwerkzeug (v4.2.24, Doku 13)
    def _on_measure_toggled(self, on):
        self._measure_sel = []
        self._measure_vorlaeufig_loeschen()
        if on:
            for b_ in ("path_btn", "point_inspector_btn"):
                if getattr(self, b_, None) is not None:
                    getattr(self, b_).setChecked(False)
            self._measure_hinweis()
        else:
            self.statusBar().showMessage("Messen aus.")
        self._mess_fenster_aktualisieren()
        if on:
            self._measure_hinweis()

    def set_measure_mode(self, mode):
        """Messart (measure.ARTEN) wählen und das Werkzeug einschalten; eine angefangene Auswahl wird verworfen."""
        from src.postprocessing.measure import ARTEN
        if mode not in {a[0] for a in ARTEN}:
            raise ValueError(f"unbekannte Messart {mode}")
        self.measure_mode = mode
        for a in self.measure_menu.actions():
            if a.data() is not None:
                a.setChecked(a.data() == mode)
        self._measure_sel = []
        self._measure_vorlaeufig_loeschen()
        if not self.measure_btn.isChecked():
            self.measure_btn.setChecked(True)
        self._mess_fenster_aktualisieren()
        self._measure_hinweis()
        return mode

    def _measure_hinweis(self, status=True):
        from src.postprocessing.measure import ARTEN
        text = {a[0]: a[1] for a in ARTEN}[self.measure_mode]
        folge = dict((a[0], a[2]) for a in ARTEN)[self.measure_mode]
        wort = {"punkt": "Punkt", "flaeche": "Fläche", "kante": "Kante", "rund": "runde Fläche oder Kreiskante"}
        n = len(self._measure_sel)
        if status:
            self.statusBar().showMessage(f"Messen – {text}: {wort[folge[n]]} per Rechtsklick wählen ({n + 1}/{len(folge)}).")
        mf = getattr(self, "mess_fenster", None)
        if mf is not None:
            mf.hinweis(f"{text}: {wort[folge[n]]} im 3D-Bild anklicken ({n + 1} von {len(folge)})")

    def _measure_diag(self):
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for p in self.cad_parts:
            if p.get("shape") is not None:
                bb = p["shape"].bounding_box()
                lo = np.minimum(lo, [bb.min.X, bb.min.Y, bb.min.Z])
                hi = np.maximum(hi, [bb.max.X, bb.max.Y, bb.max.Z])
        return float(np.linalg.norm(hi - lo)) if np.all(np.isfinite(lo)) else 1.0

    def _measure_objekt(self, kind, p):
        """Gewähltes Ding am Punkt p (Rahmen, unverformt): Punkt (rastet an CAD-Ecken ein, sonst genau auf der nächsten
        Fläche), Fläche, Kante oder rundes Element."""
        import src.postprocessing.measure as M
        from build123d import Vector
        shapes = [q["shape"] for q in self.cad_parts if q.get("shape") is not None]
        faces = [f for sh in shapes for f in sh.faces()]
        if not faces:
            raise ValueError("kein CAD-Modell")

        def nearest(objs):
            return min(objs, key=lambda o: o.distance_to(Vector(*[float(c) for c in p])))
        if kind == "punkt":
            fg = self._fang_suche(p)
            q = fg.punkt if fg is not None else M.punkt_auf_flaeche(p, nearest(faces))
            return {"kind": "punkt", "punkt": q, "fang": fg.art if fg is not None else "flaeche"}
        if kind == "flaeche":
            f = nearest(faces)
            return {"kind": "flaeche", "flaeche": M.beschreibe_flaeche(f), "punkt": M.punkt_auf_flaeche(p, f)}
        if kind == "kante":
            k_ = self._fang_suche(p, nur_kante=True)
            e = k_.kante if k_ is not None else nearest([e for sh in shapes for e in sh.edges()])
            return {"kind": "kante", "kante": M.beschreibe_kante(e), "punkt": np.asarray(p, dtype=np.float64)}
        f = nearest(faces)                                                  # "rund"
        fl = M.beschreibe_flaeche(f)
        if fl.art in ("zylinder", "kugel", "kegel"):
            return {"kind": "rund", "obj": fl, "punkt": M.punkt_auf_flaeche(p, f)}
        kreise = [e for e in f.edges() if str(e.geom_type).split(".")[-1].upper() == "CIRCLE"]
        if kreise:                                                          # Bohrung/Rand einer ebenen Fläche
            return {"kind": "rund", "obj": M.beschreibe_kante(nearest(kreise)), "punkt": np.asarray(p, dtype=np.float64)}
        raise ValueError("Hier ist keine Zylinder-, Kugel-, Kegelfläche oder Kreiskante")

    def _fangpunkte(self):
        """Fangpunkte (Ecken, Mitten, Kanten) aller Körper, einmal je Modell."""
        import src.postprocessing.measure as M
        shapes = [q["shape"] for q in self.cad_parts if q.get("shape") is not None]
        key = tuple(id(sh) for sh in shapes)
        c = getattr(self, "_fang_cache", None)
        if c is None or c[0] != key:
            c = (key, M.Fangpunkte(shapes))
            self._fang_cache = c
        return c[1]

    def _fang_suche(self, p, nur_kante=False):
        """Fangpunkt (measure.Fang) zum Flächenpunkt p: Fangradius 12 Pixel, an der Stelle p in Modelllänge umgerechnet,
        quer zur Blickrichtung. Rückgabe None: es gilt der Flächenpunkt."""
        import src.postprocessing.measure as M
        cam = self.plotter.renderer.GetActiveCamera()
        par = cam.GetParallelScale() if cam.GetParallelProjection() else None
        p = np.asarray(p, dtype=np.float64)
        r = M.FANG_RADIUS_PX * M.welt_je_pixel(cam.GetPosition(), cam.GetFocalPoint(), p, self._ansicht_hoehe(),
                                               cam.GetViewAngle(), par)
        d = np.array(cam.GetDirectionOfProjection(), dtype=np.float64)
        fp = self._fangpunkte()
        if nur_kante:
            k = fp.fange_kante(p, d, r)
            return None if k is None else M.Fang("kante", k[0], k[1])
        return fp.fange(p, d, r)

    def _ansicht_hoehe(self):
        """Höhe der 3D-Ansicht in Pixeln (vor dem ersten Zeichnen ist der Renderer noch 0 hoch)."""
        h = self.plotter.renderer.GetSize()[1]
        return h if h > 1 else max(self.plotter.height(), 600)

    def _mess_skala(self):
        try:
            return float(self.plotter.devicePixelRatioF())
        except Exception:                                          # noqa: BLE001
            return 1.0

    def _measure_pick(self, point):
        """Rechtsklick im Messmodus: Auswahl sammeln, bei vollständiger Auswahl messen und die Maßlinie zeichnen."""
        import src.postprocessing.measure as M
        folge = dict((a[0], a[2]) for a in M.ARTEN)[self.measure_mode]
        if not self.cad_parts:
            return None
        p = self._undeformed_point(point) if self.tabs.currentIndex() == 1 else np.asarray(point, dtype=np.float64)
        try:
            item = self._measure_objekt(folge[len(self._measure_sel)], p)
        except Exception as e:                           # noqa: BLE001
            self.statusBar().showMessage(f"Messen: {e}")
            return None
        self._measure_sel.append(item)
        diag = self._measure_diag()
        if not hasattr(self, "_mess_vorlaeufig"):
            self._mess_vorlaeufig = []
        self._mess_vorlaeufig.append(self._measure_zeichne([], [item["punkt"]], None, diag, farbe=(1.0, 0.8, 0.0)))
        if len(self._measure_sel) < len(folge):
            self._measure_hinweis()
            self.plotter.render()
            return None
        sel, self._measure_sel = self._measure_sel, []
        try:
            res = self._measure_rechne(sel, diag)
        except Exception as e:                           # noqa: BLE001
            self._measure_vorlaeufig_loeschen()
            self._measure_hinweis()
            self.statusBar().showMessage(f"Messen nicht möglich: {e}")
            return None
        self._measure_vorlaeufig_loeschen()
        self._measure_zeige(res, diag)
        self._measure_hinweis()
        self.statusBar().showMessage(res.text(ins_modell=self._pt_modell))
        return res

    def _measure_rechne(self, sel, diag):
        import src.postprocessing.measure as M
        a = self.measure_mode
        if a == "punkt_punkt":
            return M.abstand_punkt_punkt(sel[0]["punkt"], sel[1]["punkt"])
        if a == "punkt_flaeche":
            return M.abstand_punkt_flaeche(sel[0]["punkt"], sel[1]["flaeche"])
        if a == "flaeche_flaeche":
            return M.abstand_flaeche_flaeche(sel[0]["flaeche"], sel[1]["flaeche"])
        if a == "winkel_flaechen":
            return M.winkel_flaechen(sel[0]["flaeche"], sel[1]["flaeche"], laenge=0.08 * diag)
        if a == "winkel_kanten":
            return M.winkel_kanten(sel[0]["kante"], sel[1]["kante"])
        return M.radius_durchmesser(sel[0]["obj"], sel[0]["punkt"])

    def _overlay_linien(self, polydata, farbe, breite):
        """Linien, die immer sichtbar sind (auch durch das Material) – wie die Pfadlinie."""
        coord = vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        m2 = vtk.vtkPolyDataMapper2D()
        m2.SetInputData(polydata)
        m2.SetTransformCoordinate(coord)
        a2 = vtk.vtkActor2D()
        a2.SetMapper(m2)
        a2.GetProperty().SetColor(*farbe)
        a2.GetProperty().SetLineWidth(breite)
        a2.PickableOff()
        self.plotter.renderer.AddActor(a2)
        return a2

    def _measure_zeichne(self, linien, marken, text, diag, farbe=(1.0, 0.45, 0.0), ort=None, pfeile=()):
        """Maßlinien, Pfeile (Spitze, Punkt dahinter), runde Marken an den Punkten und den Wert mit Hintergrund zeichnen –
        im Bildschirmraum, Größen in Pixeln (messmarken.Anzeige2D); Akteure zum Löschen merken."""
        from src.fenster.messmarken import Anzeige2D
        if not hasattr(self, "measurement_actors"):
            self.measurement_actors = []
        if not hasattr(self, "_mess_anzeigen"):
            self._mess_anzeigen = []
        an = Anzeige2D(self.plotter.renderer, skala=self._mess_skala())
        for pl in linien:
            an.linie(pl, farbe)
        for sp, da in pfeile:
            an.pfeil(sp, da, farbe)
        for m in marken:
            an.punkt(m, farbe)
        if text is not None and ort is not None:
            an.text(ort, text, farbe=farbe)
        an.neu()
        for a in an.aktoren:
            self.plotter.renderer.AddViewProp(a)
        self.measurement_actors.extend(an.aktoren)
        self._mess_anzeigen.append(an)
        self.plotter.render()
        return an

    def _measure_zeige(self, res, diag):
        """Ergebnis anzeigen: Maßlinie + Wert im Bild, Zeile in der Messliste, Statusleiste."""
        text = res.text(ins_modell=self._pt_modell)
        beschr = ue(res.wert, "L", ".3f").replace(".", ",") if res.einheit == "mm" else \
            f"{res.wert:.2f} {res.einheit}".replace(".", ",")
        if res.art == "radius":
            beschr = (f"R {UN.anzeige(res.daten['radius'], 'L'):.3f} / Ø {ue(2 * res.daten['radius'], 'L', '.3f')}"
                      ).replace(".", ",")
        an = self._measure_zeichne(res.linien, res.marken, beschr, diag, ort=res.ort, pfeile=res.pfeile())
        self.measure_results.append(res)
        self._mess_eintrag_neu(text, anzeige=an, res=res)
        self.statusBar().showMessage(text)
        return text

    # ------------------------------------------------------------------ Hüllquader (v4.2.24)
    def set_bbox_mode(self, mode):
        if mode not in ("achsen", "bauteil"):
            raise ValueError(f"unbekannte Art {mode}")
        self.bbox_mode = mode
        for a in self.bbox_menu.actions():
            a.setChecked(a.data() == mode)
        if not self.bbox_btn.isChecked():
            self.bbox_btn.setChecked(True)
        else:
            self._update_bbox()
        return mode

    def _update_bbox(self):
        """Hüllquader zeichnen (Drahtquader + Maße an den drei Kanten der Ecke 0) bzw. entfernen."""
        for a in self.actors.pop("bbox", []):
            self.plotter.remove_actor(a)
        self.bbox_info = None
        shapes = [q["shape"] for q in self.cad_parts if q.get("shape") is not None]
        if not self.bbox_btn.isChecked() or not shapes:
            self.plotter.render()
            return None
        import src.postprocessing.measure as M
        h = M.huellquader(shapes, achsen=self._grid_R().T, ausgerichtet=(self.bbox_mode == "bauteil"))
        E, g = h["ecken"], h["groesse"]
        kanten = [(0, 4), (1, 5), (2, 6), (3, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 1), (2, 3), (4, 5), (6, 7)]
        lines = pv.PolyData(E, lines=np.hstack([[2, a, b] for a, b in kanten]))
        acts = [self._overlay_linien(lines, (0.1, 0.45, 0.95), 2)]
        namen = ("X", "Y", "Z") if self.bbox_mode == "achsen" else ("Länge", "Breite", "Höhe")
        pos = [0.5 * (E[0] + E[4]), 0.5 * (E[0] + E[2]), 0.5 * (E[0] + E[1])]
        txt = [f"{namen[i]} {ue(g[i], 'L', '.3f')}".replace(".", ",") for i in range(3)]
        cam_pos = self.plotter.camera_position
        acts.append(self.plotter.add_point_labels(pos, txt, point_size=0, font_size=14, text_color="black",
                                                  shape_color="#cfe3ff", shape_opacity=0.85, always_visible=True,
                                                  show_points=False, reset_camera=False))
        self.plotter.camera_position = cam_pos
        self.actors["bbox"] = acts
        self.bbox_info = {"groesse": [float(x) for x in g], "namen": namen, "art": self.bbox_mode,
                          "volumen": float(h["volumen"]), "ecken": E}
        nk_ = 3 if UN.faktor("L") == 1.0 else 6
        self.statusBar().showMessage("Hüllquader " + " × ".join(f"{UN.anzeige(x, 'L'):.{nk_}f}".replace(".", ",") for x in g)
                                     + f" {UN.einheit('L')} ({'X × Y × Z im Modellsystem' if self.bbox_mode == 'achsen' else 'am Bauteil ausgerichtet'})")
        self.plotter.render()
        return self.bbox_info

    # ------------------------------------------------------------------ Gespeicherte Ansichten (Roadmap I3.7)
    def _fill_views_menu(self):
        m = self.views_menu
        m.clear()
        a = m.addAction("Aktuelle Ansicht speichern …")
        a.triggered.connect(lambda *_: self._ask_save_view())
        if self.saved_views:
            m.addSeparator()
            for v in self.saved_views:
                act = m.addAction(v["name"])
                act.triggered.connect(lambda *_, n=v["name"]: self.restore_view(n))
            m.addSeparator()
            d = m.addAction("Alle gespeicherten Ansichten löschen")
            d.triggered.connect(lambda *_: (self.saved_views.clear(), self.statusBar().showMessage("Ansichten gelöscht.")))

    def _ask_save_view(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Ansicht speichern", "Name der Ansicht:",
                                        text=f"Ansicht {len(self.saved_views) + 1}")
        if ok and name.strip():
            self.save_view(name.strip())

    def save_view(self, name):
        """Kamera (Position, Blickpunkt, Oben-Richtung, Öffnungswinkel/Parallelskala) unter einem Namen merken."""
        cam = self.plotter.renderer.GetActiveCamera()
        v = {"name": str(name), "position": list(cam.GetPosition()), "focal_point": list(cam.GetFocalPoint()),
             "view_up": list(cam.GetViewUp()), "view_angle": float(cam.GetViewAngle()),
             "parallel": bool(cam.GetParallelProjection()), "parallel_scale": float(cam.GetParallelScale())}
        self.saved_views = [x for x in self.saved_views if x["name"] != v["name"]] + [v]
        self.statusBar().showMessage(f"Ansicht „{name}“ gespeichert (wird mit dem Projekt gespeichert).")
        return v

    def restore_view(self, name):
        v = next((x for x in self.saved_views if x["name"] == name), None)
        if v is None:
            return False
        cam = self.plotter.renderer.GetActiveCamera()
        cam.SetPosition(*v["position"])
        cam.SetFocalPoint(*v["focal_point"])
        cam.SetViewUp(*v["view_up"])
        cam.SetViewAngle(v.get("view_angle", 30.0))
        cam.SetParallelProjection(bool(v.get("parallel", False)))
        cam.SetParallelScale(v.get("parallel_scale", 1.0))
        btn = getattr(self, "parallel_btn", None)
        if btn is not None and btn.isChecked() != bool(v.get("parallel", False)):     # Knopf folgt der Ansicht (UI2)
            btn.blockSignals(True)
            btn.setChecked(bool(v.get("parallel", False)))
            btn.blockSignals(False)
        self.plotter.renderer.ResetCameraClippingRange()
        self.plotter.render()
        self.statusBar().showMessage(f"Ansicht „{name}“")
        return True

    # ------------------------------------------------------------------ Rechenbericht (D2, Doku 49)
    def on_export_bericht(self):
        """Export → Rechenbericht (PDF) …: Standardbericht für den angezeigten Lastfall."""
        self._bericht_lauf(None)

    def on_export_bericht_anpassen(self):
        """Export → Rechenbericht anpassen …: Größen, Lastfälle, Nahaufnahmen und Verformung wählen, dann wie der Standardbericht."""
        if not self._bericht_bereit():
            return
        from src.fenster.berichtdialog import BerichtDialog
        dlg = BerichtDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        self._bericht_lauf(dlg.optionen())

    def _bericht_bereit(self):
        if self._praezise_anzeige_aktiv():                      # PR8: Bericht über die Exact-Rechnung
            if getattr(self, "_praezise_stale", False):
                QMessageBox.warning(self, "Rechenbericht", "Das Ergebnis der Exact-Rechnung ist veraltet (Modell, Werkstoff, "
                                    "Randbedingung oder Kontakt wurden nach der Rechnung geändert). Bitte neu rechnen – ein "
                                    "veraltetes Ergebnis wird nicht berichtet.")
                return False
            return True
        if not self.computed_results:
            QMessageBox.information(self, "Rechenbericht", "Es liegt kein Ergebnis vor – erst rechnen.")
            return False
        if getattr(self, "_results_stale", False):
            QMessageBox.warning(self, "Rechenbericht", "Das Ergebnis ist veraltet (Modell, Werkstoff, Randbedingung oder "
                                "Kontakt wurden nach der Rechnung geändert). Bitte neu rechnen – ein veraltetes Ergebnis "
                                "wird nicht berichtet.")
            return False
        return True

    def _bericht_lauf(self, optionen):
        """Datei wählen, Bericht erstellen (Standard bei optionen=None, sonst angepasst), Fortschritt und Fehlermeldung."""
        import os
        from PySide6.QtWidgets import QApplication, QProgressDialog
        from src.postprocessing import bericht as B
        if not self._bericht_bereit():
            return
        zusatz = "_Rechenbericht.pdf" if optionen is None else "_Rechenbericht_angepasst.pdf"
        base = os.path.splitext(self.project_file or self.cad_path or "ergebnis")[0] + zusatz
        pfad, _ = QFileDialog.getSaveFileName(self, "Rechenbericht speichern", base, "PDF (*.pdf)")
        if not pfad:
            return
        if not os.path.splitext(pfad)[1]:
            pfad += ".pdf"
        dlg = QProgressDialog("Rechenbericht wird erstellt …", None, 0, 0, self)
        dlg.setWindowTitle("Rechenbericht")
        dlg.setMinimumDuration(0)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.show()

        def fortschritt(text, i, n):
            dlg.setLabelText(f"Rechenbericht: {text} ({i}/{n})")
            QApplication.processEvents()

        try:
            # UA3: gleicher Bericht in beiden Modi (im Modus Exact aus dem Tet10-Ergebnis, mit Abschnitt „Exact-Rechnung“)
            r = B.erstelle(self, pfad, fortschritt) if optionen is None else B.erstelle_benutzer(self, pfad, fortschritt=fortschritt, **optionen)
        except B.BerichtFehler as e:
            dlg.close()
            QMessageBox.warning(self, "Rechenbericht", str(e))
            return
        except Exception as e:                                  # noqa: BLE001 – Fehler dem Nutzer zeigen, nicht abstürzen
            dlg.close()
            QMessageBox.critical(self, "Rechenbericht", f"Der Bericht konnte nicht erstellt werden:\n{e}")
            return
        dlg.close()
        self.statusBar().showMessage(f"Rechenbericht gespeichert: {pfad} ({r['seiten']} Seiten, {r['dauer_s']:.1f} s)")
        if QApplication.platformName() != "offscreen" and hasattr(os, "startfile"):   # UX1: fertigen Bericht gleich öffnen
            try:
                os.startfile(pfad)
            except OSError as e:                                # kein PDF-Programm o. Ä.: Bericht liegt trotzdem vor
                self.statusBar().showMessage(f"Rechenbericht gespeichert: {pfad} (automatisches Öffnen nicht möglich: {e})")
