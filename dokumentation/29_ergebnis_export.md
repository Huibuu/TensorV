# 29 – Ergebnis-Export für den Variantenvergleich: Genauigkeit, Schnitte, Dateigröße

[← Hauptdokument](00_INDEX.md)

Untersuchung vom 06.10.2026 auf Stand v3.2.1, **umgesetzt in v3.3.0-export** (Variantenformat 2, Schnitt im
Vergleichsfenster). Abgestimmt mit der Genauigkeitsarbeit v3.3.0 ([28](28_genauigkeit_ausbau.md)).

Datengrundlage:
- ein echter Referenzhalterung-Lauf (Variante 7, 2,82 Mio. Knoten), dessen Knotenfelder offline ausgewertet wurden.

Bedienung und Dateiablage stehen in [15](15_varianten_vergleich.md). Dieses Dokument begründet das Format und hält die
Messwerte fest.

## 1. Befund: Warum die Spannungsverteilung im Vergleich schlechter aussah als in der Hauptansicht (bis v3.2)

| | Hauptansicht | gespeicherte Variante (Format 1) |
|---|---|---|
| Budget Grundunterteilung / Verfeinerung | 600 000 / 3 000 000 Dreiecke | 150 000 / 300 000 Dreiecke (`build_compare_surface`, `max_triangles=300_000`) |
| Referenzhalterung tatsächlich | ~2,7 Mio. Dreiecke, an Spannungsgradienten verfeinert | **360 976 Dreiecke = unveränderte CAD-Triangulierung** |
| Werte | trilinear aus dem Knotenfeld an jedem Flächenpunkt | dasselbe, aber nur an den CAD-Eckpunkten |

**Hauptursache:** Das CAD-Netz der Referenzhalterung hat schon 361 000 Dreiecke.
1. `subdivide_long_triangles` übersprang die Unterteilung (Netz ≥ 0,8 × Budget von 150 000).
2. `refine_by_value` brach in der ersten Runde ab, weil die Abfrage `len(tri) + split.sum() > max_triangles` (300 000) schon vor jeder Teilung zutraf.

Gespeichert wurde damit die nackte CAD-Triangulierung. Ihre langen, spitzen Dreiecke (Fächer an Bohrungen, große ebene Flächen) tragen nur an den Ecken Werte. Die Farbe wird über das ganze Dreieck linear gemittelt.

Im Bildvergleich (Referenzhalterung, Von-Mises) zeigt eine große ebene Seitenfläche des Lagerauges im Format 1 **~150 MPa statt ~250 MPa**: Ihre Dreiecke haben Ecken nur am Flächenrand, die hohe Biegespannung in der Flächenmitte fehlt ganz. Kerbspitzen zwischen den Ecken werden abgeflacht.

**Kein Problem** waren:
- **16-Bit-Quantisierung:** Bei Referenzhalterung ist der Schritt 0,002–0,012 MPa je Tensorkomponente (Spanne ±380 MPa).
- **Ableitung von Von-Mises und Hauptwerten aus dem gespeicherten Tensor:** Sie ist an jedem Punkt exakt.

## 2. Lösungswege (Untersuchung)

| | Inhalt | Fläche | Schnitt | Größe Referenzhalterung | Bewertung |
|---|---|---|---|---|---|
| Format 1 (bis v3.2) | Fläche, 16 Bit | unverfeinerte CAD-Triangulierung | nein | 5,0 MB + 2,7 MB Geometrie | – |
| D – Budget-Korrektur + bessere Kompression der Fläche | Fläche | ~700 000 Dreiecke | nein | ≈ heute | als Teil umgesetzt (§ 4.4) |
| **A – Knotenfeld statt Fläche** | Voxelbelegung + Verschiebung + Spannungstensor an allen Knoten | **wie Hauptansicht** | **ja** | **7,4 MB + 1,6 MB Geometrie** | **umgesetzt** (Format 2) |
| A – nur Randschicht-Knoten (28 %) | wie A, nur Knoten der Randelemente | wie Hauptansicht | nein | ~3 MB | verworfen: Schnitt wichtiger als 4 MB |
| B – feste Schnitte beim Speichern | Fläche + 1–4 Schnittflächen | wie D | nur diese Ebenen | +0,3–0,5 MB je Ebene | verworfen: unflexibel |
| C – nur Verschiebung, Spannungen beim Laden neu rechnen | Verschiebungsfeld | wie Hauptansicht | ja | ~2 MB | **verworfen** |

Zu C: Beim Laden müssten Voxelisierung, Cut-Cell-Daten, Randbedingungen (für die SPR mit σ·n = t aus v3.3.0), Vorspannung und GPU-Solverteile verfügbar sein. Außerdem hinge das Bild von der Programmversion ab: Eine alte Variante sähe nach einem Update der Rückgewinnung anders aus. Für einen Vergleichsspeicher ist das ungeeignet.

### Kernidee von A

Die Werte auf der Ergebnisfläche sind eine **deterministische Funktion des Voxel-Knotenfelds**: trilineare Interpolation im `VoxelFieldMapper` ([23](23_feldabbildung.md)). Wird das Knotenfeld gespeichert, folgt daraus:
* Die Fläche entsteht beim Laden mit `build_result_surface`, verfeinert an den Gradienten, **wie in der Hauptansicht**.
* Schnitte sind mit demselben Code möglich wie in der Hauptansicht (`build_section_cap`, [14](14_schnittansicht.md)).
* Alle Genauigkeitsverbesserungen der Spannungsrückgewinnung (v3.3.0: SPR an der Oberfläche) landen im Knotenfeld und wirken damit ohne Zusatzaufwand auch im Export.

Die Knoten **außerhalb** des Materials (Ecken der Randvoxel) müssen mitgespeichert werden. Ihre Werte sind konsistente Extrapolationen; ohne sie stimmt die trilineare Auswertung an der CAD-Fläche nicht.

## 3. Messungen am echten Referenzhalterung-Knotenfeld (2,82 Mio. Knoten)

### 3.1 Prädiktor und Quantisierungsschritt
Gemessen wurde die Größe nach lzma (Stufe 6) für Verschiebung (3 Spalten) + Spannungstensor (6 Spalten), Schritt relativ zur Spanne je Komponente.

| Schritt | 1D (i-1) | **2D-Lorenzo (i, j)** | 3D-Lorenzo | nur Randschicht (2D) | nur Von-Mises (2D) |
|---|---|---|---|---|---|
| 1·10⁻³ | 4,60 MB | 4,55 MB | 5,15 MB | 1,77 MB | 0,73 MB |
| **2·10⁻⁴** | 8,11 MB | **7,11 MB** | 7,19 MB | 2,94 MB | 1,13 MB |
| 5·10⁻⁵ | 12,7 MB | – | – | 5,0 MB | 2,2 MB |

* **2D statt 3D:** gleich klein, aber vektorisiert dekodierbar. Der Dekoder läuft in einer Schleife über die j-Ebenen (einige hundert); innerhalb einer Ebene genügt eine segmentierte Summe entlang i. Der 3D-Prädiktor bräuchte eine Schleife je Knoten.
* **2·10⁻⁴ der Spanne:** bei Referenzhalterung,15 MPa Schritt, also ±0,08 MPa Fehler. Das liegt zwei bis drei Größenordnungen unter dem Diskretisierungsfehler von 1–4 % ([28](28_genauigkeit_ausbau.md)).
* Eine frühere Schätzung mit einem Ersatzfeld war zu pessimistisch (10,3 MB). Das echte FE-Feld ist auf dem Gitter glatter.

### 3.2 Entropiekodierer (9 Spalten, Reste schon vorhergesagt)

| Kodierer | Größe | Zeit |
|---|---|---|
| lzma Stufe 6 | 7,05 MB | 80 s |
| lzma Stufe 6, Bytes nach Stelle getrennt | 7,02 MB | 25 s |
| lzma Stufe 2 | 8,79 MB | 7 s |
| zlib 9, getrennt | 7,88 MB | 35 s |
| **bz2 9, Bytes nach Stelle getrennt** | **7,79 MB** | **2,7 s** |

Gewählt wurde bz2: 10 % größer als lzma 6, aber 10–30× schneller. Speichern soll nicht spürbar warten lassen.

### 3.3 Ableitbarkeit der Anzeigefelder
Von-Mises, Hauptwerte, Worst Principal, GDH, Vergleichs- und Hauptdehnungen und der Dehnungstensor lassen sich an den Knoten aus Verschiebung + Spannungstensor nachrechnen (`derive_fields`):
- Abweichung zum Solver ≤ 1·10⁻⁴ der Spanne; das ist die float32-Genauigkeit der Hauptwerte.
- Dehnungstensor ≤ 1·10⁻⁷.

Gespeichert werden deshalb nur Verschiebung und Spannungstensor. **Ausnahmen** werden beim Speichern automatisch erkannt (§ 4.2).

## 4. Umsetzung (v3.3.0-export)

### 4.1 Dateien

```
<Projekt>\varianten\
  <id>\ergebnis.npz          Format 2: kodierte Knotenfelder je Bauteil + Kontaktpunkte + Metadaten (JSON)
  <id>\aufbau.json, modell.<ext>   wie bisher
  _geometrie\vox_<hash>.npz  Voxelbelegung je Bauteil (Bitmaske, lzma), Füllanteile (float16, exakt), Ursprung, h
  _geometrie\cad_<hash>.npz  geschlossene CAD-Triangulierung je Bauteil (16 Bit, Z-Kurve + Differenzen, lzma)
  _geometrie\geom_<hash>.npz Format 1 (alte Varianten)
```

Gleiche Geometrie wird nur einmal gespeichert. Der Hash wird vor dem Kodieren aus den Rohdaten gebildet; ist die Datei schon da, entfällt das Kodieren (Referenzhalterung ~4 s).

### 4.2 Speichern (`ResultStore.add(..., voxel_mesh=…)` → `_add_nodal`)
1. Spalten: `Verschiebung` (3) + `STRESS_TENSOR` (6).
2. **Ableitbarkeit prüfen:** Werkstoff je Knoten (`materials` je Bauteil, `_node_materials`), dann `derive_fields`.
   * Weicht der abgeleitete Dehnungstensor um mehr als `DERIVE_TOL` (1·10⁻³ der Spanne) ab, wird er mitgespeichert. Das ist z. B. bei Schraubenvorspannung der Fall: Die Anfangsspannung steckt in σ, nicht in ε.
   * Jedes weitere Feld des Voxelnetzes, das sich nicht ableiten lässt, wird ebenfalls gespeichert, z. B. die Kontaktfelder an den Knoten.
3. Schritt je Spalte = `REL_STEP` (2·10⁻⁴) × Spanne über alle Bauteile.
4. **Kodierung je Bauteil** (`field_codec`, eigene Knoten je Bauteil): `GridLayout(Knoten-ijk)` → `encode_block`.
5. **Geometrie:**
   * Belegung + Füllanteile (`_voxel_structure`, `_pack_voxels`);
   * CAD-Netze (`_cad_quantized`, `_pack_cad`).
6. **Metadaten:** `format` 2, `voxels`, `cad`, `columns` (Name + Komponente), `encoding` (je Bauteil und Spalte: dtype, lo, step, nan), `field_order` (Reihenfolge der Ergebnisarten), `strain_stored`, `E`, `nu`, `materials`, `pitch`, `rel_step`, `n_nodes`, `n_cells`, `contact`.

### 4.3 Laden (`ResultStore.load` → `_load_nodal`)
1. `_rebuild_voxel_mesh`: Belegung dekodieren und je Bauteil `morton_sort` + `_build_cells` aufrufen, also dieselben Funktionen wie die Voxelisierung. Zellen, Knoten und Bauteil-Arrays entsprechen damit dem Rechennetz; die Knotennummern dürfen abweichen, weil die Zuordnung über die Gitterindizes läuft.
2. Knotenfelder dekodieren (`GridLayout` aus den Knoten-ijk des neuen Netzes) und abgeleitete Felder berechnen.
3. `build_result_surface(CAD-Netze, Netz, pitch, COMPARE_SUB_BUDGET = 600 000, COMPARE_REFINE_BUDGET = 1 500 000, contact)`:
   * halbes Verfeinerungsbudget der Hauptansicht, weil im 2×2-Vergleich 3 Mio. Dreiecke nicht sichtbar sind und der Speicher halbiert wird;
   * Kontaktgrößen aus den gespeicherten Kontaktpunkten, wie in der Hauptansicht.
4. Danach bleiben im Voxelnetz nur die Grundfelder. `meta["volume"]` = `VariantVolume` (nur im Arbeitsspeicher, nicht in JSON).

**Ladezeit (ab v3.10.0, Roadmap A7).** Gemessen Referenzhalterung-Varianten: 2,82 Mio. Knoten 11,7 s, 5,53 Mio. Knoten 17,7 s
(Voxelnetz 4,1 s, Felder dekodieren 5,9 s, abgeleitete Felder 4,3 s, Ergebnisfläche 5,1 s). Zwei Änderungen ohne
Einfluss auf das Ergebnis (geladene Fläche bitgleich, alle 25 Felder):
* `_cached_voxel_mesh`: die zuletzt rekonstruierten zwei Voxelnetze (je `vox_*.npz`, Schlüssel Pfad + Änderungszeit)
  bleiben im Speicher; jede Variante bekommt eine flache Kopie (`copy(deep=False)`) mit eigenen Feldern.
* abgeleitete Felder (Von-Mises, Hauptwerte, GDH, Dehnungen) nur an den Knoten der Randschicht
  (`_surface_layer_nodes`: Zellen mit Teilfüllung oder Knoten mit < 8 Zellen) – nur dort liest die Ergebnisfläche, und
  das Netz behält danach ohnehin nur die Grundfelder (Schnitte leiten bei Bedarf ab).

Ergebnis: 2,82 Mio. Knoten 11,7 → 10,4 s, erneut bzw. weitere Variante derselben Geometrie 6,4 s; 5,53 Mio. Knoten
17,7 → 14,9 s.

**Geteilte Geometrie (v4.2.6, Paket SB).** `_cached_voxel_mesh` liefert eine `_Geometrie` (je `vox_*.npz`, die zuletzt
benutzten zwei): sie hält das Voxelnetz und berechnet **einmal** und teilt unter allen Varianten gleicher Geometrie
* `GridLayout` je Bauteil (Knotenreihenfolge der Dekodierung, 0,8 s),
* die Randschicht (`_surface_layer_nodes`),
* den `VoxelFieldMapper` samt GPU-Index-Tabellen (0,7 s, ~0,8 GB GPU-Speicher je Variante vorher),
* die CAD-Bauteile der cad-Datei (`cad_*.npz`) und deren Grundunterteilung (`prepare_result_surface`, 0,5 s; je
  Voxelgröße und Budget). `build_result_surface` kopiert die vorbereitete Unterteilung flach (`copy(deep=False)`), damit die
  Felder einer Variante nicht am gemeinsamen Netz landen.

Je Variante bleiben nur Knotenfelder dekodieren, abgeleitete Felder und die wertabhängige Verfeinerung. Der Feld-Cache
des Mappers (GPU-Kopien der Knotenfelder samt Host-Verweisen – der größte Teil des alten Mehrbedarfs, die abgeleiteten
Felder blieben dadurch im Arbeitsspeicher) wird nach dem Aufbau der Fläche freigegeben (`mapper.release_cache()`); bei
Schnitten gehört er der zuletzt benutzten Variante (`claim_cache`). Messung Referenzhalterung (2,82 Mio. Knoten, 3 Varianten gleicher
Geometrie, Stand 1 500 000 Dreiecke je Fläche, hintereinander gemessen): weitere Variante **6,9–7,0 → 3,9–4,3 s**,
Arbeitsspeicher **+585 → +337 MB**, GPU-Speicher **+768 → 0 MB** (erste Variante unverändert 1,1 GB GPU).
Mit `refine_by_value` auf der GPU ([27](27_geschwindigkeit.md) § 3) im Nachher-Wert. Test: `test_result_export`
(Feldabbildung geteilt, Felder je Variante eigen, B = 2 × A).

### 4.4 Schnitt (`VariantVolume.section`, Vergleichsfenster)
* Außenfläche: `clip_by_undeformed`.
* Schnittfläche: `build_section_cap` mit dem Mapper und dem Voxelnetz der Variante.
* Die gewählte Ergebnisart wird bei Bedarf an den Knoten abgeleitet (`derive_fields(only=…)`): Hauptwerte nur, wenn die Ergebnisart sie braucht.
* Varianten im Format 1 werden nur aufgeschnitten, ohne Schnittfläche; das steht als Hinweis in der Ansicht.

### 4.5 Nebenänderungen
* **`refine_by_value`** ([23](23_feldabbildung.md)): Wird das Budget knapp, werden nur die Kanten mit der größten Wertänderung geteilt, statt die Verfeinerung abzubrechen. Betrifft auch die Hauptansicht, aber nur, wenn das Budget erreicht wird (sehr große CAD-Netze).
* **`principal_values`**: geschlossene Formel für symmetrische 3×3-Matrizen statt `np.linalg.eigvalsh`. Abweichung ≤ 3·10⁻¹³ der Spanne, etwa 2× schneller (Referenzhalterung,7 → 0,8 s).

## 5. Ergebnisse (Referenzhalterung, 2,82 Mio. Knoten, RTX 3070 Laptop)

| | Format 1 (bis v3.2) | Format 2 |
|---|---|---|
| Größe je Variante | 5,0 MB | **7,4 MB** |
| Geometrie (einmal je Geometrie) | 2,7 MB | **1,6 MB** (Voxel 0,2 + CAD 1,4) |
| Fläche im Vergleich | 361 000 Dreiecke, unverfeinert | **1,5 Mio. Dreiecke, verfeinert wie die Hauptansicht** |
| Max. Von-Mises Fläche | 408,4 MPa* | 411,01 MPa (Hauptansicht aus dem Original: 411,00 MPa) |
| Schnitt | – | **ja**, Schnittfläche max. 174,00 MPa (Original: 173,98 MPa) |
| Speichern | ~1,5 s | ~14 s (davon Kodieren ~5 s, Ableitbarkeit ~4 s); neue Geometrie +4 s |
| Laden je Variante | < 1 s | ~12 s (davon Fläche aufbauen ~6 s) |
| Schnitt erzeugen / Ergebnisart wechseln mit Schnitt | – | 0,6–3,5 s / 1–4,5 s |

\* Format-1-Variante aus einem älteren Lauf (Solver v3.0.3), daher nicht exakt vergleichbar.

Kleines Modell (Test `test_saveload_gui`, 12 648 Knoten): Speichern 0,1 s, 0,1 MB, Laden 0,8 s.

## 6. Grenzen und mögliche Verbesserungen
* **Threads (v4.2.29, Z8):** `encode_block`/`decode_block` verarbeiten die Spalten in Threads (`field_codec.parallel`, `THREADS` = halbe Kernzahl, höchstens 8; bz2 gibt den GIL frei), `GridLayout` sortiert mit einem zusammengesetzten Schlüssel (gleiche Reihenfolge wie `lexsort`) und merkt die wertunabhängigen Bausteine der j-Ebenen (`_planes`, Nullzeile statt Masken). `derive_fields` rechnet große Felder (ab 800 000 Knoten) in Blöcken. **Dateiformat und Dateiinhalt unverändert** (Bytes und geladene Felder gegen den Stand davor bitgleich). Referenzhalterung: speichern 11,0 → 6,3 s, laden 7,8 → 6,6 s (weitere Variante derselben Geometrie 4,6 → 3,3 s), [27](27_geschwindigkeit.md) § 5.8.
* **Ladezeit** (seit v4.2.6, Paket SB): erste Variante einer Geometrie ~8 s (Referenzhalterung,82 Mio. Knoten), jede weitere
  Variante derselben Geometrie ~4 s (vorher ~7 s). Das Dekodieren der Knotenfelder (~3 s) und die abgeleiteten Felder
  (~1 s) sind je Variante nötig. Verbesserungsmöglichkeiten:
  - fertige Fläche zusätzlich im Arbeitsspeicher puffern (heute: solange die Variante angehakt ist);
  - kleineres Budget für 2×2.
* **Speicher:** je weiterer Variante gleicher Geometrie ~0,34 GB Arbeitsspeicher (vorher ~0,59 GB) und kein zusätzlicher
  GPU-Speicher (vorher ~0,77 GB); die erste Variante belegt ~0,94 GB bzw. ~1,1 GB GPU (Voxelnetz, Feldabbildung,
  CAD-Bauteile), die geteilt werden (§ 4.3).
* **Differenzbilder** (Variante B − A) wären bei gleicher Geometrie (gleicher `vox`-Hash) knotenweise exakt möglich. Das ist noch nicht umgesetzt.
* **Offscreen-Screenshot** des Vergleichsfensters (`QtInteractor`) gelingt im Test nicht („Render window is not current“). Die Bildprüfung lief deshalb über einen eigenen `pv.Plotter(off_screen=True)`.

## 7. Tests
`tests/test_result_export.py` (ohne Solver, Felder synthetisch auf echten Voxelnetzen) prüft:
- Codec: Fehler ≤ ½ Schritt, NaN, 64-Bit, leeres Gitter;
- Belegung und Dreiecksnetz exakt;
- Hauptwerte gegen `eigvalsh`;
- Speichern/Laden: Knotenwerte, Maxima gegen die Fläche aus dem Original, Schnitt (auch verformt);
- geteilte Geometrie und Aufräumen beim Löschen;
- Vorspannung (Dehnung wird mitgespeichert);
- Baugruppe mit zwei Werkstoffen und Kontakt (Schnitt durch beide Bauteile);
- Format 1 bleibt lesbar;
- Budget der Verfeinerung.

`tests/test_saveload_gui.py` speichert und vergleicht über die echte GUI im Format 2: Baugruppe, Vorspannung, Kontakt.

Validierungs-Suite auf v3.3.0-export (07.10.2026): **235 / 235** Messgrößen bzw. Prüfungen in Toleranz
(16 Validierungsfälle + 6 Regressionstests einschließlich `test_result_export`).

## 8. VTU- und CSV-Export für die Weiterverarbeitung (v4.2.1, P3B)

Datei `src/postprocessing/export.py` (reine Funktionen, kein Qt; Einhängen in die Oberfläche durch P3A/P3C).

| Funktion | Inhalt |
|---|---|
| `export_vtu(voxel_mesh, results, pfad)` | Voxelnetz (VTK_VOXEL, unverändert) als `.vtu` mit **allen** Knotenfeldern aus dem Ergebnis-Dict: Verschiebung (Vektor, Betrag, X/Y/Z), alle Spannungs-/Dehnungskomponenten, Hauptwerte, GDH, Kontaktfelder, Fehlerschätzer, Knotenkraft K·u; je Knoten und Zelle `Bauteil-ID` (1-basiert); Zellgrößen Von-Mises und Volumenanteil. Feldnamen wie in der Ergebnisart-Auswahl. Rückgabe: Liste der Namen. Passt die Länge der Verschiebungen nicht zum Netz → `ValueError` (veraltetes Ergebnis). Unbekannte `nodal_*`-Felder werden unter ihrem Schlüssel mitgeschrieben. |
| `export_csv(flaeche, felder, pfad)` | Punkte x, y, z plus gewählte Felder (`None` = alle Punktfelder) als CSV: Trennzeichen „;“, Dezimalpunkt, UTF-8 mit BOM (Excel); Vektorfelder in `_x/_y/_z`. Unbekanntes Feld → `KeyError` mit Liste der vorhandenen. Rückgabe: Zeilenzahl. `flaeche` = jedes PyVista-Netz mit `points`/`point_data` (Voxelnetz oder Ergebnisfläche). |

**Einheiten (ab v4.2.28, R2):** `export_csv` schreibt Spaltenköpfe mit der Einheit des gewählten Systems (`x (m)`,
`Spannung Von-Mises (GPa)`, `Knotenkraft K·u (kN)_x`) und rechnet die Werte darin um (`units.feld_anzeigename`/`feld_faktor`,
Kraft gesondert); im Standardsystem ist die Datei **bitgleich** zu vor v4.2.28. `export_vtu` bleibt **immer intern** (mm, N, MPa):
die Koordinaten sind in der VTU nicht beschriftet, ein Umrechnen würde Punkte und Felder ohne Hinweis verschieben; die
Feldnamen tragen die Einheit. Der Pfad-CSV (`weg_m;x_m;…;wert_GPa`) folgt dem System wie das Diagramm.

Die Tabelle `NODAL_NAMES` dupliziert die Namen aus `main.EXTRA_NODAL_FIELDS`/`update_results_visualization`; bei neuen
Ergebnisgrößen beide pflegen (der Export verliert unbekannte Felder nicht, nennt sie aber nach dem Schlüssel).

Test `tests/test_export_preflight.py` (Quader 40×20×20, Zug 1000 N, Rechnung wie im GUI): VTU wird mit ParaView-fähigem
Leser (`pyvista.read`) gelesen; Knoten-/Zellzahl, Zelltyp, Felder, σxx = 2,4973 MPa (Soll 2,5), Δu = 4,69·10⁻⁴ mm
(Soll 4,76·10⁻⁴, −1,6 %); CSV-Kopf, Werte und Zeilenzahl.

## 9. Gitterausrichtung (P3E-2, v4.2.2)

Bei gedrehtem Rechengitter (`results["grid_R"]`, Modellbaum „Gitter: automatisch“) schreibt `build_result_grid` die Punkte
mit Rᵀ zurück ins CAD-System; Verschiebung, Knotenkräfte und die Komponenten XX…XZ stehen schon im Modellsystem
(`grid_frame.ergebnis_ins_modell`). Die VTU liegt damit auf dem CAD-Modell (Test: 300 zufällige Knoten, Abstand zur
gedrehten Geometrie 0,000 mm, Hüllquader = CAD ± h). `export_csv` schreibt die Punkte des übergebenen Netzes unverändert –
für Knotenfelder also im Modellsystem. Die Topologie-STL wird ebenfalls mit Rᵀ zurückgedreht.

## 10. STEP-Export (PX1, v4.2.18)

* **Exportieren → „Modell als STEP (CAD) …“** (`MainWindow.on_export_step`, `importer.export_step_parts`): aktuelle Geometrie
  (auch nach „Geometrie anpassen“ oder Modell-Austausch), eine Baugruppe als Compound mit dem Bauteilnamen als Label je
  Körper. Bei gedrehtem Rechengitter (F21) werden die Körper mit Rᵀ ins CAD-System zurückgedreht, wie in
  `_apply_geometry_edit`. Die Datei enthält B-Rep-Flächen (Zylinder bleiben Zylinder). Beim erneuten Import heißen die
  Bauteile wieder `Bauteil_1 …` (der Import vergibt die Namen nach der Reihenfolge).
* **Topologie → „Form als STEP speichern (facettiert) …“** (auch im Kontextmenü des Baumeintrags, `save_topology_step`,
  `importer.export_step_mesh`/`mesh_to_solid`): die Form der Optimierung (dieselbe Fläche wie die STL, bei Gitterdrehung mit
  Rᵀ) wird Dreieck für Dreieck eine ebene OCCT-Fläche, mit `BRepBuilderAPI_Sewing` vernäht, zur Schale und zum
  Volumenkörper gefasst und mit `BRepCheck_Analyzer` geprüft. Ist die Form nicht geschlossen (freie Kanten), wird mit
  Meldung abgelehnt.
* **Grenze:** der Körper ist **facettiert** – jede Dreiecksfläche ist eine eigene Ebene, keine Regelgeometrie (kein
  Zylinder, keine Bohrung als Bohrung); ein Würfel aus 12 Dreiecken hat 12 Flächen. Die Datei und die Umwandlung wachsen
  mit der Dreieckszahl (Messung: 28 000 Dreiecke ≈ 19 s, 73 MB); ab 150 000 Dreiecken fragt das Programm vorher.
  Zum Weiterkonstruieren ist die Form eine Vorlage, kein bearbeitbares Modell.
* **Prüfung V1b (v4.2.21): „Zylinder kommt im Slicer als ~20-Eck an“.** Der Modell-Export (`export_step_parts`) schreibt die
  B-Rep des build123d-Körpers (`part["shape"]`), nicht das Anzeigenetz (`part["mesh"]`). Beleg über das Hauptfenster:
  Zylinder Ø 20 × 40 → `on_export_step` → `load_step_parts`: Flächen `CYLINDER` + 2 `PLANE`, Volumen 12566,370614 mm³ =
  π·r²·h (ein 20-Eck läge 1,6 % darunter), die Datei enthält `CYLINDRICAL_SURFACE` und für die Baugruppe 10 `ADVANCED_FACE`
  (keine Facetten). Auch nach „Geometrie anpassen“ (`_apply_geometry_edit` schreibt mit `export_step`) bleibt die Form
  exakt. Ein ~20-Eck stammt daher **nicht** aus dem Modell-Export, sondern aus (a) „Form als STEP speichern (facettiert)“
  der Topologie – dort ist jede Dreiecksfläche eine Ebene, die Form ist die Isofläche der Dichte mit Voxelgröße h –,
  (b) einem Modell, das aus einer Netzdatei (STL/OBJ) geladen wurde und dessen Zylinder nicht erkannt wurden, oder (c)
  dem Slicer selbst (er zerlegt gekrümmte Flächen grob, wenn seine Tessellierungs-Toleranz groß ist). **Offen:** eine
  einstellbare Feinheit der facettierten Topologie-Form; Unterteilung des Netzes (Butterfly/Loop, an einem 20-Eck-Zylinder
  gemessen) verfälscht die Form (Überschwinger bis 11 mm bzw. Schrumpfen auf 8 973 mm³), echte Feinheit gäbe nur die
  Isofläche auf feinerem Gitter – Sache der Topologie (`density_surface`), nicht des Exports.
* Test `tests/test_step_export.py` (offscreen, ohne GPU): Baugruppe Quader + Platte mit Bohrung → Export → Import:
  2 Bauteile, Volumen gleich, Flächenzahl 6 und 7; gedrehtes Gitter: Hüllquader 1,6·10⁻¹¹ mm; Würfel 8000 mm³ (12
  Facetten), Kugel und Dichtefeld-Form: Volumen = Netzvolumen; offene Form wird abgelehnt.

## 11. Rechenbericht als PDF (v4.3.2, D2)

Menü **Exportieren → Rechenbericht (PDF) …** (`on_export_bericht`), Python `Ergebnis.bericht(pfad)`: Systembeschreibung, Randbedingungen mit Bildern,
Ergebnisse (Bilder, Maxima mit Ort, Lagerreaktionen, Kräftebilanz), Nachweis, Verlässlichkeit, Formelanhang – in den gewählten Einheiten
(`units.py`, Einheit in jedem Tabellenkopf). Daneben liegt `<Name>.html` mit eingebetteten Bildern. Ein veraltetes oder fehlendes Ergebnis
ergibt eine Meldung statt eines Berichts. Aufbau, Technik und Fallstricke: [49](49_autodokumentation.md) § 8. **Rechenbericht anpassen …** (Größen, Lastfälle, Nahaufnahmen, Verformung wählbar): ebenda.

## 12. Präzise-Ergebnis: VTU, CSV, Speichern im Projekt (v5.1.0, PR8)

* **VTU** (`on_export_vtu`, im Modus Präzise): das Tet10-Netz als `QUADRATIC_TETRA` (VTK-Zelltyp 24) mit **allen Knotenfeldern** des
  gewählten Lastfalls und Schritts unter den Namen der Ergebnisliste (Verschiebung als Vektor und Komponenten, Spannungen,
  Dehnungen, plastische Dehnung, Kontaktgrößen), Zellfeld `Bauteil-ID`, Koordinaten im Modellsystem, immer mm, N, MPa
  (`praezise_auswertung.export_vtu`). P5: 35 Felder. ParaView zeigt die gekrümmten Elemente und die Mittelknoten.
* **CSV** (`on_export_csv`): alle Knoten des Netzes mit allen Feldern, Trennzeichen „;“, Einheiten des gewählten Systems
  (`export.export_csv`).
* **Kraft-Weg als CSV:** `praezise_auswertung.kurven_csv`, Spalten je gewähltem Kanalpaar (Doku 51 § 11.3).
* **Speichern im Projekt:** `<Projekt>/<Name>_praezise/` (`ergebnis.json`, `netz.npz`, `felder_lf<k>_s<j>.npz`, ggf. `…_i<j>`),
  Zahlenfelder float32 komprimiert (P5 1,65 MB, relativer Fehler 5·10⁻⁸); Laden prüft Format und Modell-Prüfsumme (veraltet →
  gelbes Band); alte Projekte ohne diesen Ordner laden unverändert (Doku 51 § 11.6). Das Voxel-Schnappschussformat
  (`result_snapshot.py`, Format 2) bleibt dem Schnellmodus vorbehalten.

## 11. Aufnahme als GIF (v5.2.0, UA4, U52)
Knopf „GIF-Aufnahme“ (Reiter Ergebnisse, Gruppe „Ergebnis“; `gif_aufnehmen`, Doku 13 „Ergebnisanzeige v5.2.0“): bei mehreren
Lastschritten die Schritte (wahlweise mit interpolierten Zwischenbildern, im Bild gekennzeichnet), sonst eine Schwingung der
Verformung. Bild = aktuelle 3D-Ansicht (Kamera, Skala, Farbbalken), Breite höchstens 720 px, Pillow (MIT-CMU, schon im Programm,
Doku 50), 256 Farben je Bild. Beispiel Schnapphaken (10 Schritte, 55 Bilder): 0,99 MB. Keine neue Abhängigkeit.

## Wärmefelder im Export (TM4, v5.3.30)

VTU und CSV enthalten – wenn das Ergebnis eine Wärmerechnung enthält – in **beiden Modi** mit denselben Anzeigenamen: *Temperatur (°C)*,
*Temperaturänderung ΔT (K)*, *Wärmestromdichte (W/m²)* (Betrag) sowie *Wärmestromdichte X/Y/Z (W/m²)* und *Temperaturgefälle (K/mm)*.
Rapid: `export.NODAL_NAMES` (vorher nur die Rohschlüssel `nodal_temperature` …); Exact: `frd_lesen.ANZEIGE` (schon seit TM2). Die Temperatur
wird nicht in andere Einheiten umgerechnet (°C, K, W/m² sind kein Größenart des Einheitensystems). Der Variantenvergleich Rapid ↔ Exact
(`praezise_auswertung.VERGLEICH_GROESSEN`) führt Temperatur, ΔT, Wärmestromdichte und Gefälle auf, wenn beide Ergebnisse sie haben.
Test: `tests/test_tm4_bericht.py`.


## Messwerte über alle Stellungen: Excel/CSV (ME1, v5.3.83, NP1 N110)

Reiter **Bericht → Daten → „Messwerte (Excel)“** öffnet das Fenster „Messwerte exportieren“ (`src/ui/messreihe_dialog.py`).
- **Auswahl:** Messpunkte (Punkt-Inspektor), Messlinien (Pfade), eine oder mehrere Größen (Liste der Ergebnisarten),
  „Alle Stellungen und Lastschritte“ oder „Nur eine Stellung“, Format Excel (.xlsx) oder CSV.
- **Excel (.xlsx):** je Messpunkt und je Messlinie ein Blatt. Punktblatt: eine Zeile je Stellung/Lastschritt mit Lastschritt, Stellung
  („5 von 59“), Anteil im Lastschritt, **Weg bzw. Kraft aus den Lastbedingungen** (je Wegvorgabe/Kraft eine Spalte) und je Größe eine
  Spalte, Köpfe mit Einheit („Spannung Von-Mises [MPa]“); dazu ein eingebautes Excel-Diagramm. Linienblatt: Spalte Weg, je Größe und
  Stellung eine Spalte – **alle** Linien-Stellungen stehen in der Datei, auch wenn das Diagramm im Programm nur einige zeigt.
  Nicht gerechnete Zellen (Größe in dieser Stellung nicht gerechnet, z. B. Spannung in einer Rapid-Stellung ohne „Von-Mises in den
  Stellungen“) bleiben **leer**, nie 0.
- **CSV:** Semikolon, UTF-8 mit BOM, Dezimalkomma (öffnet in Excel), eine Datei je Punkt/Linie: `<Name>_<Blatt>.csv`.
- **Bibliothek:** XlsxWriter 3.3.1 (BSD-2-Clause, reines Python, nur Schreiben), eingetragen in Doku 50, `THIRD_PARTY_NOTICES.md`,
  `requirements*.txt`. Fehlt sie, bietet das Fenster nur CSV an.
- **Lastgrößen je Stellung:** Wert der Last im Lastschritt k aus `bc_arten.schritt_faktor`; in einer Stellung linear zwischen den
  Lastschritten k − 1 und k nach dem Anteil des Teilschritts (Vektor: Betrag der gesperrten Komponenten).
- **Messpunkte am Materialpunkt (N110 a):** Der Punkt-Inspektor merkt die **unverformte Lage** (`p0`, über die Dreiecke der Ergebnisfläche
  wie bei den Pfaden) statt der Raumposition; Kugel und Wert fahren bei neuer Überhöhung mit (`MessreiheMixin._messpunkte_nachfuehren`).
  Die Linien lagen schon in der unverformten Lage und fahren mit. In der Animation bleiben Kugel und Wert stehen (die Tabelle rechnet
  trotzdem am Materialpunkt).
- **Diagramme in der Vorschau (c, d):** Punkte: x = Weg der Wegvorgabe bzw. Kraft (Auswahl, mehrere Lasten möglich), y = Messgröße;
  ohne Last: x = Stellung mit Hinweis. Linien: gewählte Stellungen übereinander (Liste mit Haken), Knopf **„Gleichmäßig verteilen +
  Max/Min“** wählt bis zu 5 gleichmäßig verteilte plus die Stellung mit kleinstem und größtem Linienmaximum.
- Rechenkern: `src/postprocessing/messreihe.py` (ohne Qt), Sammeln über alle Stellungen `src/fenster/messreihe_ui.py` (nutzt
  `_wg_erfassen`/`_wg_stellung` der Wiedergabe, also dieselben Werte wie das Bild). Test: `tests/test_me1.py`.

## Messwerte exportieren: Knopf und Vorschauzeit (MP1, v5.3.89)
Der Knopf „Exportieren …“ ruft `exportieren()` ohne den `checked`-Wert von `clicked` auf (vorher Pfad `False` → stilles Ende). Die Vorschau der Messreihe
wertet bei Rapid ohne Messlinien nur die Flächenpunkte der Messpunkte aus (`_wg_stellung(c, b, nur)`): 4 Punkte × 68 Stellungen 6,3 → 1,2 s. Test `tests/test_mp1.py`.

## Exact: Anzeigeaufbau je Inkrement 2,7 → 1,2 s (RW1, v5.3.95, N121)
Die Vorschau der Messreihe baut bei Exact je Inkrement und Größe die Anzeige neu auf (`_wg_erfassen`, 61 Stellungen): 2,7 s CPU je Größe
(Profil: 53 ms je Inkrement, davon `extract_surface` 13 ms, Normalen 10 ms, übrige Felder/Zeichnen). Das Tet10-Netz ist in allen Inkrementen
gleich; die Fläche interpoliert die Knotenfelder mit festen Gewichten. `fenster/praezise_flaeche.py` ermittelt die Gewichte einmal je Netz
(Färbung der Oberflächenknoten, je Farbe ein Gewichts- und ein Nummernfeld durch `extract_surface`, negative Gewichte der quadratischen
Formfunktionen beachtet) und wendet sie danach als dünn besetzte Matrix an; Normalen, Geometrie und die Zuordnung Kontaktstatus → nächster
Knoten werden einmal aufgebaut. Sicherung: beim Aufbau werden alle Knoten- und Zellfelder gegen den bisherigen Weg verglichen (≤ 1e-9, VTK
verbreitet NaN auch über Knoten mit Gewicht 0, die Vorlage nur über Knoten mit Gewicht; erlaubt höchstens 2 % NaN nur im bisherigen Weg),
sonst gilt der bisherige Weg. Gemessen (CPU-Zeit, P18 Exact, 4 Punkte): 2,75 → 1,19 s, 122 Felder, größte Abweichung 0,0. `tests/test_rw1.py` Teil A.

## Modell exportieren: STEP oder STL, Topologie-Form (UB2, v5.3.101, N147)
„Modell (STEP)“ (Reiter Geometrie und Bericht) fragt den Dateityp (STEP oder STL). Bauteile ohne CAD-Körper (Topologie-Form nach „Form nachrechnen“) werden als **facettierter** STEP-Körper geschrieben (`importer.form_netz_zu_solid`, Rahmen mit Rᵀ zurück) oder als Dreiecksnetz-STL (`teil_netz_im_modell`); über 150 000 Dreiecke fragt das Programm vor dem Umwandeln. Liegt eine optimierte Form vor, die noch nicht Bauteil ist, fragt der Knopf „Die optimierte Form / Das Modell (ohne Form) / Abbrechen“. Fehler erscheinen als verständlicher Satz mit Hinweis, der Python-Text nur unter „Details“. Eine nicht geschlossene Form lässt sich nicht als STEP-Körper speichern (Hinweis auf STL). Bericht: Programmversion aus `src/version.py` (Seite 1 und Abschnitt 5.5).
