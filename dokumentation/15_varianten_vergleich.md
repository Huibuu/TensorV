# 15 – Varianten speichern und vergleichen

[← Hauptdokument](00_INDEX.md)

Dateien:
- `src/postprocessing/result_snapshot.py` (Ablage);
- `src/postprocessing/field_codec.py` (Kodierung, ab v3.3.0);
- `src/postprocessing/compare_window.py` (Fenster);
- Einstieg in `main.py` (`on_save_snapshot`, `on_compare_results`).

Begründung des Formats und Messwerte: [29](29_ergebnis_export.md).

## Ablage im Projektordner

```
<Projekt>\varianten\
  20261003_151200_Rippe 3mm\          <id> = Zeitstempel + bereinigter Name (_safe_name: Sonderzeichen → "_", max. 60 Zeichen)
    ergebnis.npz                      Format 2: kodierte Knotenfelder + Kontaktpunkte + Metadaten (Format 1: Felder der Fläche)
    aufbau.json                       Projektdaten zum Zeitpunkt des Speicherns, cad_path → "modell.<ext>"
    modell.<ext>                      Kopie des CAD-Modells
  _geometrie\
    vox_<hash16>.npz                  Format 2: Voxelbelegung je Bauteil, Füllanteile, Ursprung, Kantenlänge
    cad_<hash16>.npz                  Format 2: geschlossene CAD-Triangulierung je Bauteil
    geom_<hash16>.npz                 Format 1: Ergebnisfläche (Punkte + Dreiecke)
```

Dateien in `_geometrie` nutzen alle Varianten mit gleicher Geometrie gemeinsam; der Hash ist der Dateiname. `remove`
löscht eine Datei erst, wenn keine Variante sie mehr benutzt.

`project_store_dir(project_file)` → `<Projektordner>\varianten`. Ein Variantenordner ist für sich vollständig und kann
über „Variante als Projekt laden“ (oder „Projekt Laden“ auf `aufbau.json`) wieder geöffnet werden.

### Speicher und ungefragte Varianten (SP1, v5.3.24)

Varianten entstehen nur auf ausdrücklichen Wunsch (Speichern-Dialog „Nur Ergebnis“/„Beides“, „Variante speichern“). „Alle vergleichen“ schreibt in einen
temporären Ordner (`CompareWindow.temp_ordner`, wird in `closeEvent` gelöscht). Das Vergleichsfenster leert beim Schließen `_GRID_CACHE`; der Feld-Mapper
gibt seine gemerkten Knotenfelder nach dem Aufbau einer Ergebnisfläche frei (`MainWindow._mapper_feldcache_freigeben`). Messwerte: Doku 33 „## SP1“.

### Mehrere Variantenordner gleichzeitig (ST1, v5.3.15)

Das Vergleichsfenster hält seine Varianten in einem `MehrOrdnerSpeicher` (`result_snapshot.py`): derselbe Aufbau wie `ResultStore`
(`list`, `meta`, `load`, `rename`, `remove`, `setup_file`, `set_meta`, `disk_usage`, `dir`), aber über eine Liste von Ordnern.
„Weiteren Ordner hinzufügen…“ nimmt einen zweiten (dritten …) Ordner dazu, „Ordner aus der Liste nehmen…“ nimmt einen wieder heraus
(nur aus der Liste, nichts wird gelöscht), „Anderen Variantenordner öffnen…“ ersetzt wie bisher alle. Die Liste zeigt bei mehreren
Ordnern `[Ordnername]` hinter jeder Variante (Tooltip: voller Pfad), Lastfall-Gruppen werden mit dem Ordnernamen getrennt gehalten.
Gleiche Kennungen in zwei Ordnern (Kopien) bleiben als `<Ordnername>/<id>` getrennt; geschrieben (umbenennen, löschen) wird immer
im Ordner der Variante. Ablage für Bilder und Vorgabeordner der Dialoge ist der erste Ordner. Beispielordner
`beispiele/kragbalken/varianten` enthält seit ST1 drei Varianten (Kragbalken (Beispiel) 1000 N, 500 N, Aluminium), erzeugt mit
`tests/erzeuge_beispiel_st1.py`.
## Speichern (`MainWindow.on_save_snapshot`)

1. Ergebnis vorhanden? Projekt gespeichert? (sonst Rückfrage → `save_project_files()`)
2. Name abfragen (Vorschlag „Variante n“)
3. Felder im Voxelnetz sicherstellen (ggf. `update_results_visualization`); das Voxelnetz ist das **unverformte**
   Netz des Voxel-Actors mit allen Ergebnisfeldern als `point_data`
4. `ResultStore.add(None, name, E, nu, setup=_collect_project_data(...), model_file=cad_path, voxel_mesh=…,
   part_meshes=[p["mesh"] …], materials=[(E, ν) je Bauteil], pitch, contact=computed_results["contact"])`
   → Format 2. Die Statusleiste zeigt währenddessen „Variante wird gespeichert…“.

### Mehrere Lastfälle zusammen (ab v3.16.0, Wunsch Nutzer)
Sind mehrere Lastfälle gerechnet, fragt „Zwischenspeichern“ mit einem Dialog: Name und alle Lastfälle mit Kästchen
(alle angehakt, „Alle“/„Keine“). Je angehaktem Lastfall wird eine Variante „Name – LF k“ abgelegt, in den Metadaten
`group` (Name) und `group_label` (Lastfall) – `ResultStore.set_meta`. Im Vergleichsfenster erscheint die Gruppe als
Kopfzeile (Haken = alle Lastfälle an/aus, teilweise angehakt, wenn nur einige) und darunter je Lastfall eine eigene
Zeile: jeder Lastfall einzeln ein- und ausblendbar.

**Kein verschachtelter Neuaufbau (ab v3.16.1):** Beim Laden einer Variante verarbeitet das Fenster Ereignisse
(Fortschritt). Ein Klick auf weitere Kästchen startete bis dahin einen zweiten Aufbau mitten im ersten (zwei Plotter,
doppelte GPU-Last). Jetzt merkt sich `refresh_views` den Wunsch und holt ihn nach dem laufenden Aufbau einmal nach.
Anlass: Totalabsturz beim Nutzer (CLOCK_WATCHDOG_TIMEOUT) beim mehrfachen Ein-/Ausschalten von Lastfällen – ein
Bluescreen kommt aus Treiber/Hardware; ob das die Ursache war, ist nicht belegt.

## Format 2: Knotenfeld (ab v3.3.0, Standard)

Gespeichert wird das Knotenfeld des Voxelnetzes, nicht eine fertige Fläche. Beim Laden entstehen Netz, Felder und
Ergebnisfläche **wie in der Hauptansicht**, Schnitte sind möglich.

### Konstanten (`result_snapshot.py`)
| Name | Wert | Bedeutung |
|---|---|---|
| `FORMAT_VERSION` | 2 | neues Format; Format 1 bleibt lesbar |
| `REL_STEP` | 2·10⁻⁴ | Quantisierungsschritt relativ zur Spanne je Komponente (Fehler ≤ 1·10⁻⁴ der Spanne) |
| `DERIVE_TOL` | 1·10⁻³ | Feld gilt als ableitbar, wenn die Ableitung um höchstens so viel der Spanne abweicht |
| `COMPARE_SUB_BUDGET` / `COMPARE_REFINE_BUDGET` | 600 000 / 1 500 000 | Dreiecksbudget der Fläche beim Laden (Hauptansicht: 600 000 / 3 000 000) |

### Speichern (`_add_nodal`)
1. **Spalten:** `Verschiebung` (3 Komponenten) + Spannungstensor `STRESS_TENSOR` (6).
2. **Ableitbarkeit** (`derive_fields` mit E, ν je Knoten aus `_node_materials`):
   * Der Dehnungstensor wird nur gespeichert, wenn er sich nicht aus σ ergibt. Das ist bei Schraubenvorspannung der Fall, weil die Anfangsspannung in σ steckt, nicht in ε.
   * Jedes andere Feld des Netzes wird gespeichert, wenn `_close(abgeleitet, original)` falsch ist, z. B. die Kontaktfelder an den Knoten.
   * Von-Mises, Hauptwerte, GDH usw. werden nie gespeichert.
3. **Kodierung** je Bauteil mit eigenem Knotensatz (`_voxel_structure`): `field_codec.GridLayout(Knoten-ijk)`, dann `encode_block(Werte, Schritte)`.
4. **Geometrie:**
   * Hash aus den Rohdaten (`_voxel_key`, `_sha` der quantisierten CAD-Netze).
   * Kodiert wird nur, wenn die Datei fehlt (`_write_shared(prefix, hash, build)`).
5. **Kontakt:** `slave_points`, `master_points`, `slave_part`, `master_part`, `pressure`, `shear`, `gap`, `has_normal`
   als `contact_<Schlüssel>` im npz (`_CONTACT_KEYS`).
6. **Metadaten** (JSON als uint8 unter `meta`):
   - `format`, `name`, `created`, `voxels`, `cad` (Hashes);
   - `columns` (`name`, `comp`);
   - `encoding[Bauteil][Spalte]` (`dtype`, `lo`, `step`, `nan`);
   - `field_order` (Reihenfolge der Ergebnisarten);
   - `strain_stored`, `E`, `nu`, `materials`, `pitch`, `rel_step`, `n_nodes`, `n_cells`, `contact`, `model`, `source_model`.
   - Die npz-Schlüssel der Daten sind `p<Bauteil>_c<Spalte>` und ggf. `p<Bauteil>_c<Spalte>_nan`.

### Laden (`_load_nodal`)
1. `_rebuild_voxel_mesh`: Belegung dekodieren und je Bauteil `voxelizer.morton_sort` + `_build_cells` + `_make_grid` aufrufen, also dieselben Funktionen wie die Voxelisierung. Füllanteile werden mitsortiert, Knotenbereiche je Bauteil gemerkt.
2. `decode_block` je Bauteil; die Zuordnung läuft über die Gitterindizes, die Knotennummern dürfen abweichen.
3. `derive_fields` liefert alle Anzeigefelder, das Netz bekommt sie in der gespeicherten Reihenfolge (`field_order`).
4. `field_mapping.build_result_surface(CAD-Netze, Netz, pitch, Budgets, contact)` → Fläche mit allen Feldern, `_part` (Baugruppe) und Kontaktgrößen.
5. Im Netz bleiben nur die Grundfelder. `meta["volume"] = VariantVolume(...)` (nur im Arbeitsspeicher).
6. Optional `progress(text)` (Vergleichsfenster: Statuszeile).

### `VariantVolume`
| Element | Zweck |
|---|---|
| `grid`, `part_meshes`, `cad_raw`, `mapper`, `pitch`, `E`, `nu`, `strain_stored` | Voxelnetz mit Grundfeldern, CAD-Netze, geschlossene Roh-Triangulierung, Mapper aus `build_result_surface` |
| `_ensure(names)` | leitet die angeforderten Ergebnisarten an den Knoten ab (`derive_fields(only=…)`, Hauptwerte nur wenn nötig); hält nur die zuletzt angeforderten |
| `section(surf, normal, origin, scale, field)` | → (Außenfläche geschnitten, **unverformt**, mit `field` und `Verschiebung`; Schnittfläche **um scale verformt** oder `None`). Wie die Hauptansicht: `clip_by_undeformed` + `build_section_cap` ([14](14_schnittansicht.md)) |

### Kodierung (`field_codec.py`)
| Funktion | Zweck |
|---|---|
| `GridLayout(node_ijk)` | Reihenfolge j → k → i; je Knoten der Vorgänger in der Zeile (`left`) und die Nachbarn (i, j−1) und (i−1, j−1) (`up`, `diag`) |
| `residuals(q)` / `reconstruct(r)` | 2D-Lorenzo-Vorhersage (vektorisiert) / exakte Umkehrung (Schleife über j-Ebenen, segmentierte Summe entlang i); (n,) oder (n, Spalten) |
| `encode_block(layout, V, steps)` / `decode_block(layout, encs)` | quantisieren (`round((v − min)/step)`), Reste, Zickzack, Bytes nach Stelle getrennt, **bz2**; NaN als Bitmaske |
| `encode_occupancy` / `decode_occupancy` / `occupancy_order` | Voxelbelegung als Bitmaske im Hüllquader (lzma); Reihenfolge = C-Reihenfolge |
| `encode_mesh` / `decode_mesh` | Dreiecksnetz: Punkte entlang der Z-Kurve, Differenzen modulo 2¹⁶; Dreiecke nach kleinstem Index sortiert, spaltenweise Differenzen (lzma) |
| `pack_bytes` / `unpack_bytes` | lzma-Hilfen |

Größen und Zeiten Referenzhalterung (2,82 Mio. Knoten):
- Variante 7,4 MB, Geometrie 1,6 MB (einmal je Geometrie).
- Speichern ~14 s, Laden ~12 s, Schnitt 0,6–3,5 s.
- Kleine Modelle: Bruchteile von Sekunden.

## Format 1: Fläche (bis v3.2, weiterhin lesbar)

`ResultStore.add(surf, …)` ohne `voxel_mesh` schreibt weiterhin Format 1 (`meta["format"] = 1`). `build_compare_surface`
ist nur noch für diesen Weg und für Tests da.

* **Quantisierung** `_quantize`: je Feld/Spalte min, max und uint16-Codes (0…65534; 65535 = NaN). Auflösung ~1,5e-5 der Spanne.
  `_dequantize` liefert float32. Gilt auch für die Punktkoordinaten (relativ zum Hüllquader; ca. 3 µm bei 200 mm).
* **Felder** `_pack_fields`: Sind Spannungs- **und** Dehnungstensor vollständig vorhanden (`STRESS_TENSOR`,
  `STRAIN_TENSOR`), werden nur `Verschiebung` + beide Tensoren gespeichert (`derived = True`). Alles in `DERIVED`
  (Von-Mises, Hauptwerte, GDH, Verschiebungsbetrag, Worst Principal) wird beim Laden neu berechnet (`derive_fields`).
  Sonst werden alle Felder einzeln gespeichert.
* **Geometrie** `_pack_geometry`: quantisierte Punkte + Dreiecke (uint16/uint32), Hash (SHA1 der Daten, 16 Zeichen) als Dateiname.
* **Metadaten**: `format`, `name`, `created`, `geometry`, `fields`, `derived`, `E`, `nu`, `model`, `source_model`, `n_points`, `n_triangles`.
* **Schwäche** (Grund für Format 2, [29](29_ergebnis_export.md)): Das Dreiecksbudget von 300 000 lag bei großen CAD-Netzen unter der CAD-Triangulierung (Referenzhalterung 000). Gespeichert wurde dann die unverfeinerte CAD-Fläche, mit Werten nur an den Ecken langer Dreiecke.

## Gemeinsame Teile

### `ResultStore(directory)`
| Methode | Zweck |
|---|---|
| `add(surf, name, E, nu, setup, model_file, extra_meta, voxel_mesh, part_meshes, materials, pitch, contact)` | Variante anlegen → id (mit `voxel_mesh`: Format 2) |
| `list()` | Metadaten aller Varianten (älteste zuerst; unlesbare werden übersprungen) |
| `load(id, progress=None)` | → `(pv.PolyData mit allen Anzeigefeldern, meta)`; Format 2 zusätzlich `meta["volume"]` |
| `meta(id)`, `setup_file(id)` | Metadaten / Pfad der `aufbau.json` |
| `rename(id, neuer_name)` | Metadaten + Ordner umbenennen (Zeitstempel bleibt) → neue id |
| `remove(id)` | Ordner löschen, nicht mehr benutzte Dateien in `_geometrie` aufräumen (`_shared_files`) |
| `disk_usage()` | Bytes inkl. Modellkopien |

Schreiben atomar über `*.tmp.npz` + `os.replace`.

### Ableitungen (`derive_fields(disp, stress, E, nu, strain_pct=None, only=None)`)
* Von-Mises (Spannung und Vergleichsdehnung wie im Solver), Hauptwerte, Worst Principal, GDH aus Hauptspannungen (`gdh_from_principal_stresses`), Dehnungen aus dem Dehnungstensor; fehlt dieser, `strains_from_stresses` (linear-elastisch).
* `E` und `ν` dürfen Zahlen oder Arrays je Punkt sein (Baugruppe).
* `only`: nur diese Felder; Hauptwerte werden dann nur berechnet, wenn eines davon sie braucht.
* `principal_values` nutzt ab v3.3.0 die geschlossene Formel für symmetrische 3×3-Matrizen statt `eigvalsh` (Abweichung ≤ 3·10⁻¹³ der Spanne, etwa 2× schneller).
* Formeln: [24](24_mathematik_kennwerte.md).

## Vergleichsfenster (`CompareWindow`)
Einheiten (ab v4.2.28, F16/O6): Die Auswahlfelder der Ergebnisart zeigen den Namen mit der Einheit des gewählten Systems,
der **Schlüssel** (`itemData`, z. B. „Spannung Von-Mises (MPa)“) bleibt intern und wird für Netze, Differenz, Schnitt und
Pfad verwendet (`_feld`, `_fuelle`, `_waehle`). Gefärbt wird über ein Spiegelfeld in der Anzeigeeinheit (nur im
Nicht-Standardsystem, auf Fläche, Schnittfläche und Vorschaufläche); Skala, Skalenfelder, Differenzskala, Farbbalken und
Pfaddiagramm sind in der Anzeigeeinheit, die Min/Max-Schilder rechneten schon über `units.py`.

`CompareWindow(store_dir, parent, load_setup_callback, style_sheet, bg_white)`:

* **Liste** der Varianten mit Häkchen (max. `MAX_VIEWS` = 4; Doppelklick hakt an/ab), Umbenennen, Löschen,
  „Variante als Projekt laden“ (ruft `load_setup_callback(aufbau.json)` = `MainWindow.load_project_file`),
  „Anderen Variantenordner öffnen…“
* **Laden** (`_get`): Wartecursor, Fortschritt in der Statuszeile („Lade „Name“: Ergebnisfläche aufbauen …“).
  Format 2 braucht bei großen Modellen ~10 s je Variante.
* **Ergebnisart** (Schnittmenge der Felder aller angezeigten Varianten), **Verformungsskalierung**,
  **Gemeinsame Farbskala** (Standard an), **Manuelle Skala** (Min/Max, vorbelegt), Speicherbelegung, **📷 Screenshot**
* **Schnitt** (ab v3.3.0; ab v3.7.1 **bedient wie im Hauptfenster**, [14](14_schnittansicht.md)):
  * Knöpfe **„Schnitt“** (`clip_action_btn`) und **„Schnitt bearbeiten“** (`clip_edit_btn`, ab v3.8.0 mit Icon; blendet
    das Werkzeug ein/aus, der Schnitt bleibt). Bis v3.7.0: Häkchen „Schnitt“, Achse X/Y/Z, „umkehren“, Schieberegler.
  * **Schnitt-Werkzeug** (`src/clip_gizmo.py`, dasselbe wie im Hauptfenster) in **jeder Ansicht**: Pfeile ziehen =
    verschieben, Bögen ziehen = drehen (beliebig schräge Ebene), Strg = Raster (15° bzw. runde Schritte). Alle Ansichten
    teilen eine Ebene (`clip_plane`, `vtkPlane`); zieht man in einer Ansicht, folgen die Werkzeuge der anderen
    (`set_plane`, außer dem gerade gezogenen).
  * Maus: `_ClipStyle` (Trackball-Kamera wie bisher; Klick auf Pfeil/Bogen in der Ansicht unter der Maus –
    `FindPokedRenderer` – bewegt die Ebene statt der Kamera; Hervorhebung beim Überfahren) wie die `CustomStyle` des
    Hauptfensters.
  * **Beim Ziehen** nur GPU-Vorschau: volle (verformte) Fläche mit Clipping-Ebene, Schnittfläche ausgeblendet
    (`_on_clip_plane_changed(final=False)`). **Beim Loslassen** exakter Schnitt aller Ansichten (`refresh_views`, per
    `QTimer.singleShot(0)` – nicht im Mausereignis des Plotters, der dabei ersetzt wird).
  * Erste Lage: Mitte des gemeinsamen Hüllquaders aller angezeigten Varianten; liegt die Ebene außerhalb oder auf dem
    Rand (andere Varianten), wird sie wie im Hauptfenster mittig gesetzt (`_section_plane`). Normale zu Beginn +X.
  * Je Variante `_sectioned` → `VariantVolume.section` (Format 2) bzw. nur `clip_by_undeformed` (Format 1, Hinweis „älteres Format: ohne Schnittfläche“).
  * Das letzte Ergebnis je Ansicht bleibt in `_sec_cache` (Schlüssel: (Variante, Ergebnisart); Wert: Ebene, Skalierung, Flächen).
  * Die Farbskala bezieht die Schnittfläche ein. Die Schnittfläche wird mit derselben Skala, aber ohne eigenen Farbbalken gezeichnet.
* **Min / Max** (ab v3.8.0, Knopf `minmax_btn`, Standard an): Fähnchen am absolut größten und kleinsten Wert je Ansicht
  (Außenfläche und – mit Schnitt – Schnittfläche dieser Ansicht), wie im Hauptfenster ([34](34_ui.md) § 2); beim Ziehen
  der Schnittebene ausgeblendet. `_views[k]["markers"]`, `["extremes"]`.
* **Ansichten** (`refresh_views`):Layout 1×1, 1×2, 1×3, 2×2. Bei jedem Neuaufbau wird ein neuer `QtInteractor` erzeugt.
  Ab v3.7.1 bleibt die **Blickrichtung** erhalten, solange dieselben Varianten angezeigt werden (Schnitt, Ergebnisart,
  Skalierung, Skala); nur beim Wechsel der Varianten wird die Kamera neu eingepasst.
  * gemeinsame oder manuelle Skala: zusätzliche, schmale **Legendenzeile über die volle Breite**
    (`shape=(rows+1, cols)`, `groups=[(rows, np.s_[:])]`, `row_weights=[1,…,0.16]`), ein horizontaler Farbbalken
  * eigene Skala je Ansicht: je Ansicht ein Farbbalken; Titel je Ansicht mit angehängten Leerzeichen eindeutig gemacht
    (PyVista legt Farbbalken mit gleichem Titel zusammen)
  * nur die Ergebnisansichten werden gekoppelt (`link_views` mit Renderer-Indizes über `renderers.loc_to_index`)
  * Variantenname als Text, Farbe passend zum Hintergrund; NaN hellgrau
  * nur angezeigte Varianten bleiben im RAM (`_cache`, `_sec_cache`). Format 2 hält je Variante das Voxelnetz mit Grundfeldern (Referenzhalterung ~0,4 GB) und die Fläche (~0,15 GB).
* **Pfad** (ab v3.12.0, Knopf `path_btn`, Roadmap I3.6): zwei Punkte per Rechtsklick in einer beliebigen Ansicht
  (`_ClipStyle._right_press` → `vtkCellPicker` im Renderer unter der Maus → `_path_pick`). Der Punkt wird auf die
  unverformte Lage zurückgerechnet (`_undeformed_point`: Punkt − Skalierung · Verschiebung am nächsten Flächenpunkt,
  exakt bei Skalierung 0) und in **jeder** Ansicht gelb markiert. `path_values(p0, p1, field)` tastet die Strecke mit 400
  Punkten ab und interpoliert die Ergebnisart **je angezeigter Variante** aus ihrem Voxelnetz (`VariantVolume.mapper`,
  FE-Ansatzfunktionen, abgeleitete Felder über `_ensure`) – derselbe Weg wie im Hauptfenster. Außerhalb des Materials
  einer Variante NaN (z. B. Submodell außerhalb seines Kastens) – im Diagramm eine Lücke. Format 1 (nur Fläche) hat
  kein Knotenfeld: Hinweis statt Kurve. Diagramm mit einer Kurve je Variante und CSV mit einer Spalte je Variante:
  `src/postprocessing/path_chart.py` (`show_path_chart`, `save_path_csv`). Ein dritter Rechtsklick beginnt einen neuen
  Pfad; Markierungen verschwinden beim Neuaufbau der Ansichten oder beim Ausschalten.
  **Bei aktivem Schnitt entlang der Schnittfläche (ab v4.2.17):** `_view_projector` projiziert dann auf die Schnittfläche
  der angeklickten Ansicht (unverformte Lage = Punkte − Skalierung · Verschiebung), `_draw_path_lines` legt die Linie in
  jeder Ansicht auf deren verformte Schnittfläche, `path_values` füllt Lücken der Ansatzfunktionen mit den Werten der
  Schnittfläche. `path_values` ohne `field` nimmt je Ansicht deren eigene Ergebnisart (s. unten).
  **Gedrehtes Gitter (ab v4.2.17):** Komponenten (Verschiebung X/Y/Z, Spannung/Dehnung XX…XZ) liefert `path_values` über
  `VariantVolume._model_grid` im **Modellsystem** – wie die angezeigte Fläche und das Hauptfenster (bis v4.2.16 standen
  dort Rahmenwerte). Die Verformungslinie (`_draw_path_lines`) addiert die „Verschiebung“ des Netzes ohne Drehung: sie
  steht wie die Geometrie im Rahmen (Doku 33 PW2, `test_grid_frame`: Netz-Verschiebung = Flächen-Verschiebung im Rahmen
  < 2 %, ins Modellsystem gedreht > 20 % daneben). Eine Drehung dort, wie die Zweitprüfung vorschlug, würde die Linie verziehen.
  Anwendung: Gesamtmodell und Submodell übereinander ([38](38_submodell.md), Bild unten), Netzstudien.
  Tests: `tests/test_result_export.py` § 8 (Werte ±0,15 MPa gegen ein vorgegebenes Feld, Lücke außerhalb des Netzes,
  CSV, echter Rechtsklick), `tests/test_submodell.py` (H3: Gesamtmodell und Submodell auf einem Pfad).

  ![Pfad im Vergleichsfenster: H3 Gesamtmodell gegen Submodell](bilder/v3120_pfad_vergleich_h3.png)

* **Ergebnisart je Ansicht** (ab v4.2.17, Roadmap I3.4, Häkchen `per_view`): dieselbe Rechnung mehrfach nebeneinander,
  jede Ansicht mit eigener Ergebnisart. Zahl „Ansichten je Variante“ (`dup_spin`, wegen `MAX_VIEWS` begrenzt auf 4 geteilt
  durch die Zahl der angehakten Varianten), je Ansicht eine Auswahl (`view_fields`, Vorbelegung Von-Mises, Verschiebung,
  Hauptspannung S1, Dehnung). Zeigen die Ansichten verschiedene Ergebnisarten, hat jede ihren Farbbalken und ihre Skala
  (keine gemeinsame Legende); Schnitt, Fähnchen und Pfad arbeiten je Ansicht in deren Ergebnisart (Pfad: eine Kurve je
  Ansicht, Bezeichnung „Variante · Ergebnisart“). Die Ansichten werden als Liste von Definitionen
  (`_make_specs`: Datenkennung, Ergebnisart, Differenz-Kennzeichen, Daten) aufgebaut; dieselbe Variante mehrfach bekommt
  flache Kopien der Fläche (eigene aktive Felder).
* **Differenzbild** (ab v4.2.17, F10, Häkchen `diff_cb`): bei genau zwei angehakten Varianten **gleicher Geometrie**
  (gleicher `voxels`-Hash der Meta-Datei, gleiche Gitterausrichtung, ein Bauteil, beide Format 2) eine weitere Ansicht
  „Differenz zweite − erste“ in der gewählten Ergebnisart. Gerechnet wird **knotenweise exakt** auf dem gemeinsamen
  Voxelnetz (Komponenten im Modellsystem), auf die Ergebnisfläche der ersten Variante nur abgebildet
  (`_build_diff`; lineare Ansatzfunktionen, Differenz der Flächenwerte = Fläche der Knotendifferenz). Verformung
  (Überhöhung) wie die erste Variante; Farbskala symmetrisch um 0 (`coolwarm`), eigener Farbbalken „Δ …“. Das
  Differenzfeld ist ein eigenes `VariantVolume`, daher gehen Schnitt, Min/Max-Fähnchen und Pfad wie bei jeder Ansicht. Nicht
  möglich (mit Hinweis in der Statuszeile): anderer Hash, Format 1, verschiedene Gitterausrichtung, Baugruppe.
  Tests: `tests/test_result_export.py` § 9 (Ergebnisart je Ansicht, Differenz B = 2·A → A auf 2·10⁻³, Pfad mit Schnitt).
* **Theme**: `style_sheet` des Hauptfensters (`QMainWindow` → `QDialog` ersetzt) und 3D-Hintergrund;
  `apply_theme(style_sheet, bg_white)` wird vom Hauptfenster aufgerufen, wenn Theme/Hintergrund bei offenem Fenster wechseln
* **Screenshot**: `save_view_screenshot` → Vorschlag `<Projekt>\screenshots\vergleich_<Zeitstempel>.png`, alle Ansichten samt Legende; das Schnitt-Werkzeug wird für das Bild ausgeblendet (wie im Hauptfenster)

## Gitterausrichtung (P3E-2, v4.2.2)

* Eine Variante legt Geometrie, Verschiebung und Spannungs-/Dehnungstensor im Rechenrahmen ab; die Gitterausrichtung R
  steht in `ergebnis.npz` (Meta `grid_R`, 3×3; fehlt sie: Einheitsmatrix) und im Aufbau (`grid_frame`).
* Beim Laden werden die Komponentenfelder ins Modellsystem gedreht (`result_snapshot.komponenten_ins_modell`, Schnittflächen
  über `VariantVolume._model_grid`); Von-Mises, Hauptwerte und Verschiebungsbetrag sind unabhängig vom System.
* Varianten mit **verschiedenem R** lassen sich nebeneinander ansehen: jede Ansicht wird mit Q = R₁·R_kᵀ in den Rahmen der
  ersten Variante gedreht, die Komponenten sind über das Modellsystem vergleichbar. Das Fenster zeigt einen Hinweis;
  **Schnittansicht und Pfad sind dann nicht möglich** (verschiedene Netze, eine gemeinsame Ebene wäre mehrdeutig).
