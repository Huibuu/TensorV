# 10 – Hauptfenster `MainWindow` (src/main.py)

[← Hauptdokument](00_INDEX.md)

`src/main.py` (3 983 Zeilen nach A5) enthält Modul-Hilfsfunktionen, die Qt-Stylesheets und die Klasse `MainWindow`,
die praktisch die gesamte Programmlogik orchestriert. Seit v4.3.0 (A3) wird `main.py` schrittweise aufgeteilt, siehe „Aufteilung in Mixins“. Zeilennummern sind Stand v2.4.x und verschieben sich; maßgeblich
sind die Funktionsnamen.

> **Dateiformat:** `main.py` und `src/fenster/*.py` haben seit v4.1.14 **LF**-Zeilenenden. Git meldet beim Anfassen „LF will be
> replaced by CRLF“ (Einstellung `core.autocrlf` des Rechners); das ist nur eine Warnung, die Dateien bleiben LF.

## Aufteilung in Mixins (N3, ab v4.3.0)

`class MainWindow(ReiterMixin, ProjektIOMixin, LastfaelleMixin, EinheitenMixin, RandbedingungenMixin, BauteileMixin, ErgebnisMixin, AuswertungMixin, TopologieMixin, SubmodellMixin, GeometrieMixin, QMainWindow)`. Die Methoden wurden **wörtlich** (keine Logik
geändert, keine Umbenennung) nach `src/fenster/` verschoben; `self`-Zugriffe und Aufrufe zwischen den Teilen laufen unverändert
über die gemeinsame Instanz. Die Methodenmenge von `MainWindow` ist gleich (Prüfung: `tests/messung_methoden.py`, Soll in
`tests/messung_methoden_soll.json`; `speichern` nach einer beabsichtigten Änderung, `vergleichen` danach).

| Modul | Klasse | Inhalt |
|---|---|---|
| `fenster/reiter.py` | `ReiterMixin` | (UI1, v5.1.0) sieben Reiter und Modus: `set_reiter(k)`, `_reiter_delta(d)`, `_reiter_an_seite_anpassen`, `_reiter_anzeigen` (Band, Hervorhebung, Dock-Titel), `_reiter_info_aktualisieren` (Kurzinfo über dem Dock), `set_modus`; Band-Knöpfe, die es früher nur im Rechtsklickmenü gab: `on_temperatur_band`, `on_detect_contacts_band`, `on_delete_contact_band`. Konstanten `DOCK_SEITE`, `REITER_NAMEN`; `ReiterPfeilFilter`, `_reiter_pfeiltasten_einrichten` |
| `fenster/projekt_io.py` | `ProjektIOMixin` | `_collect_project_data`, `on_save_project`, `save_project_files`, `_vorschau_speichern`, `on_load_project`, `load_project_file`, `on_new_project`; Autosave (`AUTOSAVE_INTERVAL_MS`, `_autosave_*`, `_offer_autosave_restore`, `restore_autosave`); zuletzt geöffnet (`_recent_*`, `_add_recent`, `_fill_recent_menu`); Startseite (`_startseite_zeigen`, `_startseite_pruefen`); `closeEvent` |
| `fenster/lastfaelle.py` | `LastfaelleMixin` | `LOAD_TYPES`, `_load_case_*`, `_bcs_for_load_case`, `_fill_solve_menu`, `_sync_load_case_columns`, `add/remove_load_case_column`, `set_load_case_table`, `set_load_case_name`, `show_load_case`, `load_case_snapshot_dialog`, `_save_load_case_snapshots`, `on_compare_load_cases` |
| `fenster/einheiten.py` | `EinheitenMixin` | `_units_beschriften`, `on_units`, `set_units`, `_units_geaendert`, `_results_units_geaendert` |
| `fenster/randbedingungen.py` | `RandbedingungenMixin` | `on_apply_force`, `on_apply_support`, `_apply_bc_to_selection`; Widget-Fabriken `_cyl_lock_widget`, `_hinge_widget`, `_bedding_widget`, `_remote_widget`, `_point_load_extra`; Lastpfeil (`_lastpfeil_vorschau`, `_lastpfeil_entfernen`), `_lastart_dialog`, `_flaechenmenue`; Baum (`on_tree_context_menu`, `on_item_changed`, `_style_bc_item`, `on_delete_bc`, `on_tree_selection`); `_next_bc_key`, `_active_bcs`, `_highlight_bc`, `_clear_bc_highlight`, `_jump_to_bc_key`; Schwerkraft (`_gravity_text`, `_gravity_row`, `_sync_gravity_item`, `_on_gravity_changed`, `on_add_gravity`, `_show_gravity_properties`) |
| `fenster/bauteile.py` | `BauteileMixin` | Bauteilnamen/-farben/-legende (`_eindeutiger_bauteilname`, `_apply_part_names`, `_part_item`, `_part_color`, `_apply_part_colors`, `_bauteil_legende_aktualisieren`, `bauteil_isolieren`, `_apply_cad_visibility`, `_part_names`, `_part_material`), `_add_part_display`, `_replace_parts`; Kontakte (`_contact_meshes`, `_refresh_contact_items`, `_detect_contacts`, `on_add_contact`, `_delete_contact`, `_delete_contacts`, `_kontakt_zeilen_text`, `_bauteil_anhang`, `_bauteile_entfernen` (KB2), `_clear_contact_highlight`, `_highlight_parts`, `_show_contact_properties`, `_show_contact_summary`); Eigenschaften (`_show_part_properties`, `_show_part_properties_refresh`, `_choose_part_color`); Werkstoff (`on_material`, `_material_aus_feldern`) |
| `fenster/ergebnis.py` | `ErgebnisMixin` | Ergebnisart-Auswahl (`_rebuild_result_selectors`, `_sync_result_selectors`, `_fill_item_combo`, `_on_result_group_changed`, `_on_result_item_changed`, `_sync_result_combo`); Farbskala (`update_clim_only`, `_sync_clim_fields`, `edit_color_range`, `_scalar_bar_hit`, `_scalar_bar_box`, `_cmap_for`, `_apply_color_steps`); `update_results_visualization`, `_switch_result_scalar`, `_anzeige_felder`, `_results_on_cad_surface`, `_start_result_surface_prep`; LOD (`_make_lod_mesh`, `_remove_lod_actor`, `_build_lod_actor`, `_lod_begin`, `_lod_end`, `_lod_restore`, `LOD_*`); Hover (`_schedule_hover`, `_face_index`, `_do_hover`, `_schedule_hover_value`, `_hover_value`, `HOVER_INTERVAL_MS`, `_install_interaction_observers`); Verformung/Animation (`_set_deformation_factor`, `_on_animation_toggled`, `_animation_step`, `ANIM_*`); Explosion (`_exploding`, `_explode_offsets`, `_apply_explosion`); Min/Max, Ampel, Hauptspannungskreuze, Kontaktstatus (`_update_minmax*`, `_update_yield_lamp`, `_update_principal_crosses`, `_add_contact_status`); Sicherheitsfelder, Festigkeit, Lagerreaktionen (`_add_safety_fields`, `_show_strength_summary`, `_show_support_reactions`); Hinweise zum Ergebnis (`_update_result_warnings` … `_draw_result_warnings`, `_on_eval_selection`); Deckkraft (`on_cad/voxel/results_opacity_changed`). Modulebene (von `main` wieder importiert, `M.SAFETY_NAME` usw. bleiben): `EXTRA_NODAL_FIELDS`, `CONTACT_RESULT_NAMES`, `UNCERTAINTY_WARNING`, `_is_uncertainty`, `bar_title`, `SAFETY_*`, `UTIL_NAME`, `CONTACT_STATUS_*`, `WARNING_*`, `ROTATION_NAME` |
| `fenster/auswahl.py` | `AuswahlMixin` | (B1) Linksklick-Auswahl: `_linksklick_einrichten`, `_lk_druck/_lk_los/_lk_bewegt`, `_pick_punkt`, `klick_links`, Vorschau-Marke `_fang_vorschau_zeigen/_aus` |
| `fenster/rueckgaengig.py` | `RueckgaengigMixin` | (U1) Rückgängig/Wiederholen: `_ru_zustand` (Schnappschuss), `_ru_buchen` (von `_mark_modified` gerufen), `ru_rueckgaengig`/`ru_wiederholen`, `_ru_anwenden`, `_ru_basis`, `beschriftung`; Beschreibung [34](34_ui.md) § Rückgängig |
| `fenster/messmarken.py` | `Anzeige2D` | (B1) Messmarken im Bildschirmraum (Linien, Pfeile, runde und Fangmarken, Wert mit Rahmen), `welt_zu_anzeige` |
| `fenster/auswertung.py` | `AuswertungMixin` | Schnitt (`on_clip_edit_toggled`, `on_clip_toggled`, `_set_result_input`, `_remove_clip_gizmo`, `_on_clip_plane_changed`, `_remove_section_cap`, `_apply_section_view`, `_update_section_forces`, `_sync_section_colors`, `_model_bounds`); Pfad (`_on_path_toggled`, `_path_add_point`, `path_line_points`, `_update_path_line`, `path_values`, `set_path_mode`, `_path_*`, `surface_path_values`, `_show_path_dialog`, `save_path_csv`, `PATH_SAMPLES`); Messen (`_on_measure_toggled`, `set_measure_mode`, `_measure_*`, `_fangpunkte`, `_fang_suche`, `_overlay_linien`, `clear_measurements`); Hüllquader (`set_bbox_mode`, `_update_bbox`); Drehpunkt/Momentachsen (`_moment_axes`, `_model_center`, `rotation_reference`, `set_rotation_reference`, `_rotation_field`, `edit_rotation_reference`); gespeicherte Ansichten (`_fill_views_menu`, `_ask_save_view`, `save_view`, `restore_view`) |
| `fenster/topologie.py` | `TopologieMixin` | `on_topology`, `_on_topology_dialog` (Dialog Zielart/Volumen/Lastfall/Optionen), `run_topology`, `_topology_nach_lauf`, `topology_fortsetzen`, `topology_leeren`, `_topology_report`, `_topology_bcs`, `_topology_cases`, Zeitschätzung (`TOPO_T0`, `TOPO_S_JE_VOXEL`, `TOPO_ITER`, `_topo_kalibrierung`, `_topo_merke_zeiten`, `_topo_dauer_text`), Ergebnisfelder (`show_topology_field`, `_fill_topology_menu`, `_topology_tree_item`, `set_topology_visible`), `save_topology_stl`, `save_topology_step`, `_modell_diagonale`, `adopt_topology_shape`, `restore_original_model` |
| `fenster/submodell.py` | `SubmodellMixin` | `_submodel_default_box`, `_submodel_proposal`, `on_submodel`, `run_submodel`; Konstanten `SUBMODEL_HALF_RADII`, `SUBMODEL_VOXELS_PER_RADIUS`, `SUBMODEL_MAX_RESOLUTION` |
| `fenster/geometrie.py` | `GeometrieMixin` | CAD-/STL-Import (`on_import_cad`, `_stl_zu_step`, `_stl_bauteil_zusatz`, `_stl_bericht_zeigen`); Modell austauschen (`on_swap_model`, `_apply_model_swap`, `_bewegung_auf_bc`); Geometrie anpassen (`on_edit_geometry`, `_apply_geometry_edit`); Gitterausrichtung (`GRID_FRAME_DEFAULT_MODE`, `_default_grid_frame`, `_grid_*`, `_pt_modell`, `_pt_rahmen`, `_disp_frame`, `_results_to_model`, `_bcs_im_rahmen`, `_parts_drehen`, `_install_axes_widget`, `_set_camera_frame`, `standardansicht`, `on_grid_frame_auto/face/off`, `_set_grid_frame`); `on_export_step`; Voxelisieren (`_cad_volume_and_extent`, `apply_resolution_preset`, `_gpu_name`, `update_voxel_estimate`, `_on_voxel_count_entered`, `on_voxelize`, `_start_thin_wall_check`, `wait_thin_wall_check`); Konstanten `RESOLUTION_PRESETS`, `_BEWEGUNG_VEKTOR` |
| `fenster/hilfen.py` | (Funktionen) | Modulebene aus `main.py`, die mehrere Teile brauchen: `MATERIAL_UNITS`, `EXTRA_BC_KEYS`, `face_hash`, `flaechen_toleranzen`, `flaechen_abstand`, `parse_face_hash`, `_anz_zahl`, `_art_oder_none`, `bc_display_text`, `bc_art`, `bc_anzeige`, `bc_tree_label`, `_WerteListe`, `_VEKTOR_PRAEFIX`. Importiert nichts aus `main` (kein Zyklus); `main.py` importiert die Namen wieder, `M.face_hash` usw. bleiben für Tests und Aufrufer verfügbar. Seit A4 zusätzlich: Auswahllisten der Randbedingungen (`FORCE_*`, `SUPPORT_*`, `CYL_LOCK_DEFAULT`, `SUPPORT_TOOLTIPS`), `CONTACT_TYPES`, `CONTACT_HELP`, `contact_label`, `MATERIAL_DB`, `apply_support_tooltips`, `ue`, `_eingabe_text`, `typ_anzeigename`, `fuelle_typ_combo` |

Was in `main.py` bleibt (Abschluss N3, A6; 1 984 Zeilen): `MainWindow.__init__`, `setup_ui` und seine Hilfen (`_recolor_icons`, `_update_steps`, `_on_step_clicked`, `on_tab_changed`, `_scroll_seite`, `_dock_mindestbreite`), Auswahl (`on_pick`, `_process_pick`, `clear_selection`), Ergebnis-Gültigkeit (`_mark_*`, `_invalidate_results`), Schnappschüsse und Varianten, Exporte (VTU/CSV), Rechnen (`on_solve`, `_run_solve`, Zwischenspeicher), Theme/Einstellungen und der Startcode. `setup_ui` (~600 Zeilen) bleibt ungeteilt: die Abschnitte teilen viele lokale Widgets, ein Teilen wäre ein Umbau; das Ziel ≤ 2 500 Zeilen ist ohne `oberflaeche.py` erreicht.

Regel für die weiteren Pakete (A4–A6): neue Teile als Mixin in `src/fenster/`; was mehrere Teile als Modulfunktion brauchen, kommt
nach `hilfen.py`, nicht als Import aus `main` (beim Programmstart ist `main` das Modul `__main__`; ein `import src.main` aus einem Teil
würde es ein zweites Mal laden).

## Modulebene

| Name | Zeile | Inhalt |
|---|---|---|
| `RESOLUTION_PRESETS` (jetzt `fenster/geometrie.py`, von `main` importiert) | ~24 | Liste (Name, Ziel-Voxelzahl): Sehr Grob 0,1 Mio., Grob 0,3, Mittel 1, Fein 2,5, Sehr Fein 5 |
| `GPU_BYTES_PER_VOXEL`, `GPU_BYTES_BASE` | ~31 | 1000 B/Voxel, 600 MB Grundbedarf (Speicherwarnung vor dem Lösen) |
| `MATERIAL_UNITS = "MPa"` (jetzt `fenster/hilfen.py`, von `main` importiert) | ~35 | wird ins Projekt geschrieben; ältere Projekte ohne diesen Wert hatten E in GPa → beim Laden ×1000 |
| `EXTRA_NODAL_FIELDS` (jetzt `fenster/ergebnis.py`, von `main` importiert) | ~38 | Zuordnung Solver-Schlüssel → Anzeigename für Schub, Hauptwerte, GDH (siehe [13](13_ergebnisanzeige.md)) |
| `face_hash(face)` | ~46 | stabile Flächen-ID `"TYP_Fläche_X_Y_Z"` (3 Nachkommastellen, Schwerpunkt aus `face.center()`) |
| `parse_face_hash(h)` | ~54 | → `(Typ, np.array([Fläche, X, Y, Z]))` für tolerante Suche beim Laden |
| `bc_display_text(type, subtype, value)` | ~63 | einheitliche Beschriftung („1000.0 N“, „2.0 MPa“, „Drehmoment [..] Nm“, …) |
| `bc_tree_label(type, display)` | ~86 | Baumtext „Lager [..]“ / „Kraft [..]“ / „Verschiebung [..]“ |
| `LIGHT_QSS`, `DARK_QSS` | ~90 / ~175 | komplette Qt-Stylesheets der beiden Themes (Objektnamen `PrimaryButton`, `SuccessButton`, `WarningButton`) |
| `if __name__ == '__main__'` | Ende | `QApplication`, Fusion-Style, `MainWindow().show()`; danach Hintergrund-Thread `_warmup` lädt build123d (`importer.warmup_cad_import`) und den Solver (Warp) vor ([27](27_geschwindigkeit.md)) |

## Zustand (Instanzattribute)

### Modell und Setup
| Attribut | Typ | Bedeutung |
|---|---|---|
| `cad_parts` | `list[dict]` | je Bauteil `{"name": <Name aus der STEP-Datei, sonst Dateiname bzw. "Bauteil_i", eindeutig>, "shape": build123d Solid, "mesh": pv.PolyData}` (aus `load_step_parts`); `mesh_contact` = fein tesselliertes Netz für die Kontaktgeometrie (bei Bedarf) |
| `cad_path` | `str` | Pfad der aktuell geladenen STEP-Datei (nach dem Speichern: Kopie im Projektordner) |
| `project_file` | `str \| None` | Pfad der Projekt-JSON im Projektordner; `None` = ungespeichert oder geladene Variante |
| `bcs` | `list[dict]` | Randbedingungen, Struktur siehe [11](11_randbedingungen.md) |
| `material` | `dict` | `{"E": MPa, "nu": -, "rho": g/cm³}`, Standard Baustahl 210000/0.3/7.85 |
| `part_materials` | `dict[int, dict]` | Werkstoff je Bauteil-Index (fehlt = `material`) – [25](25_kontakt.md) |
| `part_colors` | `dict[int, str]` | vom Nutzer gewählte Farbe je Bauteil-Index „#rrggbb“ (fehlt = automatisch: Baugruppe Palette, ein Bauteil Hellgrau); im Projekt gespeichert (V2b) |
| `cad_dateien` | `list[str]` | je Import eine Datei; mehr als eine → beim Speichern wird eine gemeinsame STEP-Datei mit den Bauteilnamen geschrieben (V2b) |
| `contacts` | `list[dict]` | Kontaktdefinitionen `{part_a, part_b, type, mu, search, close_gap}` – [25](25_kontakt.md) |
| `pitch` | `float \| None` | angefragte Voxelkante [mm] (aus `create_voxel_mesh`); `None` = noch nicht voxelisiert |
| `voxel_partial_cells` | `bool` | ob das aktuelle Voxelnetz mit Cut-Cell-Randschicht erzeugt wurde |
| `selected_faces` | `list[dict]` | aktuelle Flächenauswahl `{"face", "hash", "mesh", "part_idx"}` |
| `selected_actors` | `list` | orange Hervorhebungen der Auswahl |
| `clip_plane` | `vtk.vtkPlane` | **eine** globale Schnittebene, wird allen geschnittenen Mappern als Clipping-Plane übergeben |
| `clip_gizmo` | `ClipGizmo \| None` | Schnitt-Werkzeug (nur bei aktiver Schnittansicht) |
| `custom_style` | `CustomStyle` | VTK-Interaktionsstil (nach dem ersten CAD-Import gesetzt) |

### Ergebnisse
| Attribut | Bedeutung |
|---|---|
| `computed_results` | Ausgabe-Dict von `WarpSolver.solve()` (alle Schlüssel: [21](21_solver.md#ausgabe)) |
| `computed_displacements` | `(n_knoten, 3)` Verschiebungen am Voxelnetz |
| `_result_version` | Zähler, bei jeder Lösung +1; macht Anzeige-Caches ungültig |
| `result_surface` | aktuell angezeigte (verformte) Ergebnisfläche: CAD-Fläche oder Voxelhülle |
| `result_cad_mode` | `True`, wenn `result_surface` die CAD-Ergebnisfläche ist |
| `solid_result_mesh` | verformtes Voxelnetz (für den Schnitt in der Voxelansicht) |
| `warped_cad` | Alias auf `result_surface` (historischer Name, von `update_clim_only` benutzt) |
| `active_scalar`, `cmap_name`, `mesh_kwargs` | aktuelle Ergebnisart, Farbtabelle ("jet" für Verschiebung, sonst "turbo"), add_mesh-Parameter |
| `_cad_result_cache` | Cache der CAD-Ergebnisfläche: `{"key", "surf", "base", "scale", "lod", "cad_raw", "mapper", "voxel_mesh"}` ([13](13_ergebnisanzeige.md)) |
| `_geom_key` | (Version, Skalierung, CAD-Modus, Schnitt) der zuletzt gebauten Anzeige → schneller Pfad beim Ergebnisartwechsel |
| `slice_clip_actor` | Actor der Schnittfläche (Schnittansicht) |
| `measurement_actors` | Kugeln + Beschriftungen des Punkt-Inspektors |
| `_lod_actor`, `_lod_active`, `_lod_timer` | grobe Ersatzfläche beim Drehen ([13](13_ergebnisanzeige.md)) |
| `_compare_window` | offenes Vergleichsfenster (für Theme-Nachführung) |
| `_progress` | `SolveProgress` während einer Berechnung, sonst `None` |
| `result_warnings` | Hinweise zum aktuellen Ergebnis (Liste von dicts, [32](32_warnungen.md)) |
| `_singularity_cache` | `(Schlüssel aus Formen + Voxelkante, Innenkanten je Bauteil)` – Kantenanalyse nur einmal je Geometrie |
| `_bg_is_white`, `is_dark` | 3D-Hintergrund / Qt-Theme |

### Sonstiges
`hover_actor`, `last_hovered_face`, `_hover_timer`, `_hover_pos`, `_face_idx_cache`, `_hover_mesh_cache` (Hover);
`current_mesh`, `picking_mode`, `solid_clip_actor` sind seit v4.2.28 entfernt.

## `self.actors` – Registry aller VTK-Actors

Dict `Schlüssel → Liste von Actors`. Sichtbarkeit (Baum-Häkchen `on_item_changed`, Tab-Wechsel) arbeitet über diese Schlüssel.

| Schlüssel | Inhalt | angelegt in |
|---|---|---|
| `"cad"` | je Bauteil Solid-Actor + Kanten-Actor (Bauteil i = Einträge 2i, 2i+1; `add_part_actors`: Normalen je CAD-Fläche, Tiefenversatz) | `_add_part_display` |
| `"voxel"` | **ein** Actor; dessen Mapper-Input **ist das Voxelnetz**, das der Solver bekommt | `on_voxelize` |
| `"results"` | **ein** Actor der Ergebnisfläche | `update_results_visualization` |
| `"bc_<n>_<hash>"` | Fläche(n) + Pfeile einer Randbedingung | `_apply_bc_to_selection` |
| `"warnings"` | Markierungen der Hinweise zum Ergebnis (orange Linien/Kugeln, nur Tab Auswertung) | `_draw_result_warnings` |

Wichtig: Das Voxelnetz wird **nicht** separat gespeichert, sondern immer über `self.actors["voxel"][0].mapper.GetInput()`
geholt (Solver, Ergebnisanzeige, Varianten). Die Ergebnisfelder werden als `point_data` in genau dieses Netz geschrieben.

## Baum-Modelle

* `setup_model` (Setup-Tab, `setup_tree`): **ein Eintrag je Bauteil** (Daten `part_<i>`, Name, Farbfeld, Haken = ein-/ausblenden, Auswahl = Eigenschaften mit Farbe und Werkstoff; seit v4.2.23 kein Eintrag je Datei mehr), Randbedingungen
  (Daten = Actor-Schlüssel `bc_…`), „Ergebnisse (Verformung)“ (Daten `"results"`). `item.data()` = Actor-Schlüssel.
* `eval_model` (Auswertung, `eval_tree`): „Voxel Grid (n^3)“ (Daten `"voxel"`), Kontaktkräfte (`"contact_result"`),
  „⚠ Hinweise zum Ergebnis“ (`"result_warnings"`, Kinder `"result_warnings_<i>"`; Auswahl → `_on_eval_selection`).
* `itemChanged` → `on_item_changed` (Häkchen schaltet Sichtbarkeit der Actors mit diesem Schlüssel; `part_<i>` → `_apply_cad_visibility`: Haken des Bauteils UND Deckkraft > 0).
* Auswahl im Setup-Baum → `on_tree_selection` (Eigenschaften-Formular), Rechtsklick → `on_tree_context_menu` (Löschen).
  KB2: Mehrfachauswahl (`ExtendedSelection`; bei mehr als einer Zeile zeigt das Feld nur die Zahl, Löschen gilt für alle);
  Kontakte stehen unter beiden Bauteilen (`contact_<i>` unter A, `kontaktref_<i>` unter B, `modellbaum.kontakt_nummer`);
  `_baum_scroll_halten` hält den Scrollstand des Baums beim Neuaufbau des Eigenschaftsfelds.

## Signal → Methode

| Bedienelement | Signal | Methode |
|---|---|---|
| Einstellungen (Menü) | Aktionen | `toggle_theme`, `change_bg_color`, `_show_shortcuts` (`show_settings` öffnet das Menü) |
| Neu | clicked | `on_new_project` |
| CAD importieren | clicked | `on_import_cad(None)` |
| Öffnen / Speichern | clicked | `on_load_project` / `on_save_project`; Pfeil an Öffnen: `recent_menu` (`_fill_recent_menu`) |
| Schnitt | clicked(bool) | `on_clip_toggled` |
| Schnitt bearbeiten (Menü am Schnitt-Knopf, Zustandshalter `clip_edit_btn`) | clicked(bool) | `on_clip_edit_toggled` |
| Werkstoff wählen (Reiter 2) | clicked | `on_material` |
| Modell austauschen | clicked | `on_swap_model(None)` |
| Geometrie anpassen | clicked | `on_edit_geometry` |
| Deckkraft-Menü (CAD, Voxelnetz, Ergebnis) | valueChanged | `on_cad_opacity_changed` / `on_voxel_opacity_changed` / `on_results_opacity_changed` |
| Netz-Voreinstellung | currentIndexChanged | `apply_resolution_preset` |
| Kante (`res_spinbox`) | valueChanged | `update_voxel_estimate` |
| Gesamt (`voxel_count_edit`) | editingFinished | `_on_voxel_count_entered` |
| Voxelnetz generieren (Reiter 4) / Rechnen (Kopfzeile, jeder Reiter, F5) | clicked | `on_voxelize` / `on_solve` |
| Screenshot | clicked | `on_screenshot` |
| Min / Max | toggled | `_update_minmax` |
| Reiterleiste `step_bar` (7 Reiter; Schlüssel `import, material, bcs, mesh, solve, eval, report`) | clicked(Schlüssel) / gewechselt(±1, ±99) | `_on_step_clicked` → `set_reiter` / `_reiter_delta` (Zustand ✓ und „nächster Schritt“: `_update_steps`, Zeitgeber 0,4 s) |
| Strg+1…7, Alt+Pfeil links/rechts, Strg+(Umschalt+)Tab | activated (`QShortcut`) | `set_reiter(i)` / `_reiter_delta(±1)` |
| Pfeil links/rechts ohne Modifikator (Anwendungsfilter `ReiterPfeilFilter`, nicht in Eingabefeldern/Listen/Menüs) | KeyPress | `_reiter_delta(±1)` |
| Modus Schnell / Präzise (`modus_schnell_btn`, `modus_praezise_btn`; Präzise bis PR7 gesperrt) | clicked | `set_modus` |
| Temperatur / Kontakte erkennen / Kontakt löschen (Reiter 2) | clicked | `on_temperatur_band` / `on_detect_contacts_band` / `on_delete_contact_band` |
| Gitter ausrichten (Menü, Reiter 4) | triggered | `on_grid_frame_auto` / `_face` / `_off` |
| Bericht (PDF), Bericht anpassen, VTU, CSV, STEP (Reiter 7) | clicked | `on_export_bericht`, `on_export_bericht_anpassen`, `on_export_vtu`, `on_export_csv`, `on_export_step` |
| Band Last / Lager / Kontakt anlegen / Schwerkraft (Reiter 2–3; früher Kacheln im Dock) | clicked | `on_apply_force` / `on_apply_support` / `on_add_contact` / `on_add_gravity` |
| Band „Löschen“ (Reiter 3), Entf im Baum | clicked / activated | `on_delete_bc` |
| Lastfall hinzufügen / entfernen, Lastschritte (Band, Reiter 3) | clicked | `add_load_case_column` / `remove_load_case_column` / `on_lastschritte` |
| Dock-Seiten (`tabs`, Reiterleiste verborgen; Reiter 1–5 = Seite 0, 6–7 = Seite 1) | currentChanged | `on_tab_changed` |
| Ergebnisart (unsichtbare Gesamtliste `result_combo`) | currentIndexChanged | `update_results_visualization`, `_sync_result_selectors` |
| Gruppe / Größe (`result_group_combo`, `result_item_combo`) | currentIndexChanged | `_on_result_group_changed` / `_on_result_item_changed` |
| Verformung Skalierung | valueChanged | `update_results_visualization` |
| Ergebnis auf CAD-Oberfläche | stateChanged | `update_results_visualization` |
| Variante speichern / Vergleichen (Reiter 6) | clicked | `on_save_snapshot` / `on_compare_results` |
| Manuelle Skala, Min, Max | stateChanged / editingFinished | `update_clim_only` |
| Messungen löschen | clicked | `clear_measurements` |
| Hintergrundfarbe / Theme / Zurück | clicked | `change_bg_color` / `toggle_theme` / zurück zur 3D-Ansicht |

`cut_cell_checkbox` („True Cut-Cells“) ist **ausgeblendet** und standardmäßig an; wird im Projekt gespeichert.
`voxel_estimate_label` ist ebenfalls ausgeblendet (Schätzung nur intern).

## Methoden nach Themen

### Oberfläche und Darstellung
| Methode | Zeile | Zweck |
|---|---|---|
| `__init__` | ~285 | Modelle, Zustand, `setup_ui()`, Darkmode |
| `setup_ui` | ~340 | baut Kopfzeile (Schnellzugriff, Reiterleiste, Modus, Einstellungen, Hilfe), Band (Gruppen je Reiter und Modus über `Ribbon.add_group(..., tabs=, modus=)`), Dock mit Titel/Kurzinfo und zwei Seiten, Statuszeile (siehe [03](03_bedienung.md)) |
| `_sync_clim_fields(rng)` | ~714 | belegt Min/Max der manuellen Skala mit dem aktuellen Bereich (nur wenn manuelle Skala aus), ~4 signifikante Stellen |
| `on_cad/voxel/results_opacity_changed` | ~731 | Deckkraft setzen; CAD bei 0 unsichtbar (spart Transparenz-Durchlauf) |
| `clear_measurements` | ~763 | Messpunkte und Liste löschen |
| `update_clim_only` | ~772 | Farbskala ändern ohne Neuaufbau; manuelle Skala mit Unter-/Überlauffarben (blau/dunkelrot) |
| `on_tab_changed(index)` | ~1280 | Dock-Seite gewechselt: Setup (Seite 0): CAD, Voxel, BCs sichtbar; Ergebnisse (Seite 1): Ergebnis + Schnittfläche; Reiter an die Seite angleichen und Band umschalten (`_reiter_anzeigen`) |
| `show_settings`, `change_bg_color`, `_set_plot_background`, `_apply_plot_text_color`, `toggle_theme` | ~3086 | Einstellungen, siehe [17](17_screenshot_fortschritt_einstellungen.md) |

### Auswahl und Hover
| Methode | Zweck |
|---|---|
| `on_pick(point)` | aus `CustomStyle.right_press`. Auswertung: nur Punkt-Inspektor. Setup: Flächenauswahl nach 50 ms (`QTimer.singleShot`), Strg = Mehrfach |
| `_process_pick(point, ctrl, inspect_only)` | nächste B-Rep-Fläche zum Pickpunkt (`face.distance_to`), Toggle-Logik, Messpunkt (cKDTree auf Ergebnisfläche) |
| `clear_selection`, `update_selection_visuals` | orange Auswahl neu zeichnen (mit Schnittebene, falls aktiv) |
| `_schedule_hover(pos)` | Hover erst nach 40 ms Mausruhe |
| `_face_index()` | einmal je Modell: Flächenliste + Hüllquader + `vtkStaticCellLocator` je CAD-Actor (schnelles Picking) |
| `_do_hover()` | Pick → Vorauswahl über Hüllquader → nächste Fläche → halbtransparent orange; Netze je Fläche gecacht |

### Randbedingungen → [11](11_randbedingungen.md)
`on_apply_force`, `on_apply_support`, `_apply_bc_to_selection`, `on_tree_context_menu`, `on_item_changed`,
`on_delete_bc`, `on_tree_selection`, `on_edit_bc` (**ungenutzt**, durch das Eigenschaften-Formular ersetzt),
`_highlight_bc` / `_clear_bc_highlight` (angeklickte Randbedingung gelb, übrige blass; Konstanten `BC_HIGHLIGHT_COLOR`,
`BC_DIM_OPACITY`).

### Baugruppe: Kontakte und Werkstoffe → [25](25_kontakt.md)
`_part_names`, `_part_material`, `_contact_meshes`, `_refresh_contact_items` (Baumeinträge `contact_<i>`),
`_detect_contacts`, `on_add_contact` (Knopf „Kontakt“), `_delete_contact`, `_highlight_parts`/`_clear_contact_highlight`,
`_show_contact_properties` (Eigenschaften-Formular), `_show_part_properties` (Baumeinträge `part_<i>`),
`_show_contact_summary` (Kontaktkräfte im Auswertungsbaum), `_sync_result_combo` (Kontaktgrößen in der Ergebnisliste),
`on_material(part=None)` (Werkstoff für alle oder ein Bauteil; Bibliothek `src/materials.py`, spröde Werkstoffe,
eigene Werkstoffe speichern – [34](34_ui.md) „Paket K1“).

### Projekt → [12](12_projekt_speichern_laden.md) (Code in `fenster/projekt_io.py`)
`_collect_project_data`, `_has_result`, `on_save_project`, `save_project_files`, `on_load_project`,
`load_project_file`, `on_new_project`.

### Geometrie und Netz → [20](20_geometrie_import_voxelisierung.md) (Code in `fenster/geometrie.py`)
`on_import_cad(file_path, parts=None)`, `_cad_volume_and_extent`, `apply_resolution_preset`, `update_voxel_estimate`,
`on_voxelize`, `on_material`.

### Lösen
| Methode | Zweck |
|---|---|
| `on_solve` | Prüfungen (Voxelnetz vorhanden, mind. eine BC oder Schwerkraft), Speicherwarnung (vor dem Fortschrittsfenster!), Fortschrittsfenster in den Stapel, Dock + Top-Leiste sperren, `_run_solve()`, danach alles zurück |
| `_run_solve` | ggf. neu voxelisieren (Cut-Cell-Schalter geändert), alte Hinweise entfernen, Schwerkraft als temporäre BC `{"type": "gravity", ...}` anhängen, `WarpSolver(...).solve()`, BC wieder entfernen, Ergebnisse übernehmen, `_result_version += 1`, `update_results_visualization`, `_update_result_warnings` (Phase „Hinweise zum Ergebnis“), Tab Auswertung, Warnung bei Nicht-Konvergenz |
| `_update_result_warnings`, `_warning_surface`, `_draw_result_warnings`, `_on_eval_selection`, `_clear_result_warnings`, `_re_text` | Hinweise zum Ergebnis ([32](32_warnungen.md)) |

### Ergebnisanzeige → [13](13_ergebnisanzeige.md) (Code in `fenster/ergebnis.py`)
`_results_on_cad_surface`, `_make_lod_mesh`, `_remove_lod_actor`, `_build_lod_actor`, `_lod_begin`, `_lod_end`,
`_lod_restore`, `_install_interaction_observers`, `_switch_result_scalar`, `update_results_visualization`.

### Schnittansicht → [14](14_schnittansicht.md) (Code in `fenster/auswertung.py`)
`_model_bounds`, `on_clip_edit_toggled`, `on_clip_toggled`, `_set_result_input`, `_remove_clip_gizmo`,
`_on_clip_plane_changed`, `_remove_section_cap`, `_apply_section_view`, `_sync_section_colors`.

### Varianten, Screenshot, Modell-Austausch (Austausch in `fenster/geometrie.py`)
`on_save_snapshot`, `on_compare_results` → [15](15_varianten_vergleich.md); `on_screenshot` → [17](17_screenshot_fortschritt_einstellungen.md);
`on_swap_model`, `_apply_model_swap` → [16](16_modell_austausch.md).

### Geometrie anpassen (Code in `fenster/geometrie.py`)
`on_edit_geometry` (Rückfrage, wenn ein Ergebnis vorliegt; öffnet `GeometryEditDialog`), `_apply_geometry_edit`
(Randbedingungen aus der Flächenhistorie, ggf. Prüfdialog, STEP in `%TEMP%\fem_geometrie_anpassung`, Übernahme über
`_apply_model_swap(..., voxelize=False)`) → [18](18_geometrie_anpassen.md). Die Knöpfe „Modell austauschen“ und
„Geometrie anpassen“ liegen gemeinsam im Widget `w_model` (Spalte 7, Zeile 1; in `setup_only_widgets`).
`on_voxelize` startet den Wandstärken-Hinweis im Hintergrund (`_start_thin_wall_check`, Ergebnis in `self.thin_wall_hint`
sobald fertig, `wait_thin_wall_check()` für Tests) – früher direkt (Text oder None, Wandstärken-Hinweis aus `src/geometry/wall_thickness.py`,
[20](20_geometrie_import_voxelisierung.md)) und zeigt ihn in der Statuszeile.
`_cad_volume_and_extent` merkt sich das Bauteilvolumen am Bauteil (`p["volume"]`, einmal je Bauteil berechnet;
„Geometrie anpassen“ liefert es gleich mit).

## `CustomStyle` – VTK-Interaktionsstil

Definiert **innerhalb** von `on_import_cad` (bei jedem Import neu erzeugt), Unterklasse von
`vtkInteractorStyleTrackballCamera`. Observer auf dem Stil ersetzen die Standardbehandlung, deshalb wird
`OnLeftButtonDown()` usw. explizit aufgerufen, wenn das Ereignis normal weiterlaufen soll.

| Ereignis | Handler | Verhalten |
|---|---|---|
| RightButtonPress | `right_press` | **kein Zoom**; vtkCellPicker auf CAD (Setup) bzw. Ergebnis + Schnittfläche (Auswertung) → `on_pick(point)` |
| MouseMove | `mouse_move` | zieht gerade ein Werkzeug-Griff → `clip_gizmo.drag(x, y, snap=Strg)`, sonst `OnMouseMove()`; Griff-Hervorhebung (`gizmo.hover`); Setup: Hover planen (nur wenn Stil-Zustand 0 = keine Kamerabewegung) |
| LeftButtonPress | `left_press` | Griff getroffen → `gizmo.press` (Kamera dreht **nicht**), sonst `OnLeftButtonDown()` |
| LeftButtonRelease | `left_release` | Griff wird gezogen → `gizmo.release()`, sonst `OnLeftButtonUp()` |

Zusätzlich: `_install_interaction_observers(style)` hängt `StartInteractionEvent`/`EndInteractionEvent` an `_lod_begin`/`_lod_end`.

Im Rumpf von `mouse_move` steht nach einem `return` noch alter, nicht erreichbarer Hover-Code (Altlast).
