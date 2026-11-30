# 27 – Geschwindigkeit: Zeitbilanz, Engpässe, Beschleunigungen

[← Hauptdokument](00_INDEX.md)

Stand v3.1.0 / v3.2.0. Alle Messungen auf dem Entwicklungsrechner: **RTX 3070 Laptop (8 GB, sm_86)**, NVMe-SSD,
Python 3.12, Warp 1.17. Diese GPU rechnet float64 nur mit 1/64 der float32-Leistung – das bestimmt viele
Entscheidungen unten.

## 1. Zeitbilanz (Referenzhalterung, E = 113 800 MPa, ν = 0,342, 2,6 Mio. Voxel)

Die Berechnung meldet ihre Zeitbilanz im Fortschrittsfenster und in der Konsole („Zeitbilanz: …“).

| Phase | v3.0.3 | v3.1.0 | Maßnahme |
|---|---|---|---|
| Programmstart (Import `src.main`, warmer Cache) | 6,8 s | **2,0 s** | build123d erst bei Bedarf (§ 2.1) |
| Voxelisierung (beim Laden/Vernetzen) | 5,6 s | **4,3 s** | Maske statt Netz, GPU-Probe (§ 2.6) |
| Vorbereitung | 1,0 s | 0,9 s | – |
| Cut-Cells (Randzellen) | 1,7 s | 1,4 s | – |
| Randbedingungen | 1,0 s | 0,8 s | – |
| Multigrid-Aufbau | 5,1 s | **2,3 s** | Prolongation auf der GPU, Lanczos statt Potenzmethode (§ 2.4) |
| Solver (PCG) | 6,8 s (73 It.) | **3,9 s (42 It.)** | Chebyshev-Glätter, Projektoren nur an Lagern, Morton (§ 2.2, 2.3) |
| Spannungen und Dehnungen | 1,5 s | 1,5 s | – |
| Ergebnisanzeige aufbauen | 9,6 s | **4,8 s** | GPU-Interpolation (§ 2.5) |
| **Berechnen gesamt** | **26,3 s** | **15,6 s** | |

Auf das Modell mit 5,2 Mio. Voxeln (vorher 67 s Gesamt + 11,8 s Voxelisierung) skalieren die Phasen etwa linear.

Stand v3.3.0 (neues Element, Patch-Rückgewinnung): Referenzhalterung,0 s gesamt, GPU in den Rechenphasen zu 84 % ausgelastet,
2,3 GB GPU-Speicher; Speicher reicht bis etwa 10 Mio. Voxel – Messung und Spielraum für feinere Netze in
[28](28_genauigkeit_ausbau.md) Abschnitt 7 („Auslastung und Spielraum“). Varianten speichern/laden: [29](29_ergebnis_export.md) § 5.

Größere Validierungsfälle: K4 Hertz-Kontakt 1 152 → 635 PCG-Iterationen (48 → 40 s), T08 Schraube 41 → 37 s.
Konvergenz über die Querdehnzahl (Kragbalken): ν = 0,3 / 0,4 / 0,45 / 0,49 / 0,499 → 7 / 7 / 8 / 19 / 55 Iterationen
(v3.0.3: 9 / 12 / 16 / 34 / 100).

**Hinweis Messen:** Nach jeder Änderung an Warp-Kerneln kompiliert der erste Lauf neu (bis ~10 s, z. B. „Multigrid-Aufbau
16 s“). Immer den zweiten Lauf werten. Nicht zwei GPU-Läufe gleichzeitig (Zeiten und Speicher).

## 2. Umgesetzte Maßnahmen

### 2.1 Programmstart
* `importer.py`: `import_step`/`export_stl` als dünne Wrapper, build123d (zieht OCP, scipy.stats/optimize und sklearn
  nach, warm 3,4 s, kalt ein Vielfaches) wird erst beim ersten STEP-Import geladen.
* `main.py` (`if __name__ == '__main__'`): Hintergrund-Thread lädt nach dem Öffnen des Fensters build123d
  (`warmup_cad_import`) und den Solver (Warp) vor – das Fenster ist sofort bedienbar, der erste Import wartet nicht.
* `voxelizer.py`: ungenutzter `import trimesh` entfernt (0,9 s).
* Ergebnis: `import src.main` 6,8 → 2,0 s (warm). Der langsame **erste Start am Tag** kommt vom kalten Dateicache und dem
  Virenscanner (venv: ~30 000 Dateien, 2,1 GB). Empfehlung an den Anwender: Windows-Defender-Ausnahme für `<Programmordner>\venv`
  (Sicherheitseinstellung, nur vom Nutzer selbst zu setzen).

### 2.2 Chebyshev-Glätter statt gedämpftem Jacobi
Details [22](22_multigrid.md). Kern: Die Potenzmethode (15 Schritte) unterschätzte λ_max(D⁻¹A) bei Referenzhalterung um 25 %,
ω·λ_max lag bei 2,17 > 2 – der Jacobi-Glätter war für einige Eigenformen instabil, die Iterationszahl hing von der
Knotennummerierung ab (84–139). Lanczos (20 Schritte) × 1,1 + Chebyshev Grad 4 auf [λ/10, λ].

| Glätter (Referenzhalterung, offline gemessen) | Iterationen | Produkte Ebene 0 je V-Zyklus |
|---|---|---|
| Jacobi, ω aus 15 Schritten Potenzmethode | 84–139 (schwankend) | 4 |
| Jacobi, bestes ω bei genauem λ_max | 91 | 4 |
| Chebyshev Grad 3 / **4** / 5 | 58 / **49** / 40 | 6 / **8** / 10 |

Grad 4 ist der beste Kompromiss aus Iterationen und Arbeit je Iteration; er bleibt bei teurerem äußerem Produkt
(float64) im Vorteil.

### 2.3 Matrix-Vektor-Produkt: Projektoren und Speicherreihenfolge
Gemessen je Produkt bei 2,6 Mio. Elementen:

| Variante | heutige Nummerierung | Morton-Reihenfolge |
|---|---|---|
| float64 (äußerer PCG) | 22,5 ms | 24,7 ms |
| float32 (Multigrid) | 6,9 ms | **5,0 ms** |
| float32 mit Projektoren in jedem Element (bis v3.0.3) | 11,6 ms | – |
| gemischt (Rechnung fp32, Summe fp64) | 61 ms | 5,6 ms |
| knotenweise ohne Atomics | 216 ms | 69 ms → verworfen |

* **Projektoren nur an Elementen mit gelagerten Knoten** (`elem_proj` in `mg_apply_kernel`): 11,6 → 7,4 ms,
  V-Zyklus 62 → 41 ms.
* **Morton-Reihenfolge** der Voxel und Knoten (`voxelizer.morton_sort`, [20](20_geometrie_import_voxelisierung.md)):
  Knoten eines Elements lagen vorher im Median ~12 500 Nummern auseinander.
* float64 ist rechengebunden (1/64-Rate) und profitiert nicht von der Reihenfolge.

### 2.4 Multigrid-Aufbau
* Prolongation über eine dichte Index-Tabelle der Grob-Knoten auf der GPU (`mg_prolong_build_kernel`) statt je Ecke
  Schlüssel + `searchsorted` auf der CPU. Identisches Ergebnis (geprüft), 5,1 → 1,8 s (zusammen mit Lanczos).
* Rückfall auf die alte Suche bei Hüllquadern > 64 Mio. Zellen (Baugruppen mit weit verschobenem Indexraum).
* Vorsicht: `isinstance(x, wp.array)` nicht verwenden – Tests ersetzen `wp.array` durch einen Spion (Funktion), der
  Multigrid-Aufbau scheiterte dann und der Solver fiel unbemerkt auf Jacobi zurück (1 182 statt 5 Iterationen).

### 2.5 Ergebnisanzeige (`VoxelFieldMapper` auf der GPU)
* Dichte Index-Tabelle je Bauteil, `locate_kernel` + `interp_kernel` in float64 (`field_mapping_gpu.py`,
  [23](23_feldabbildung.md)); Knotenfelder je Mapper auf der GPU gepuffert.
* Gegen den CPU-Weg geprüft: gleiche Zellen, gleiche NaN-Muster, Abweichung ≤ 2·10⁻¹².
* Interpolation 500 000 Punkte: 1,8 → 0,05 s; Ergebnisfläche gesamt 8,1 → 4,5 s.

### 2.6 Voxelisierung
* Basisgitter direkt aus der PyVista-Binärmaske (`_base_grid`) statt `voxelize()` → `threshold()` → Netz →
  Indizes: 1,7 → 0,2 s, gleiche Voxel.
* Randschicht-Probepunkte direkt auf der GPU erzeugt und gezählt (`voxelizer_gpu.partial_fraction_kernel`),
  bitgleiche Füllanteile.
* Nur noch ein Netzaufbau, gleich in Morton-Reihenfolge.
* Kantenlänge h jetzt exakt statt aus float32-Punkten (~1e-6 relativ). Folge bei Referenzhalterung: Flächen liegen dort genau auf
  Probepunkt-Ebenen, 2 208 Randvoxel ändern ihren Füllanteil, 16 kommen hinzu; größte Verschiebung +0,003 %. Bei den
  übrigen geprüften Geometrien (K1, K4, T08, ohne Cut-Cells) bitgleich.

### 2.7 v3.5.0-cpu (Ausbauplan 4.2, [31](31_ausbauplan_genauigkeit.md))

Referenzhalterung vertikal (2,6 Mio. Voxel), erster Lösedurchlauf nach dem Laden: **55,0 s → 20,5 s**, zweiter 22,0 → ~21 s (Schwankung ±1 s, PCG 4,4–6,1 s).

| Maßnahme | vorher | nachher |
|---|---|---|
| Kantenanalyse der Hinweise (`singularities.concave_features`): Mitte zuerst, höchstens 5 Prüfstellen, Normalen über die Parameterkurve ([32](32_warnungen.md) § 2) | 35 s (nur erster Lauf) | 0,09 s |
| Hinweise: Suchbaum über die Kandidaten statt über alle Flächenpunkte, Voxelkante vom Mapper statt `get_voxel_spacing` | 1,4 s | 0,4–0,5 s |
| `refine_by_value`: Kantenmittelpunkt je Kante genau einmal (Schlüssel min·N+max, sortiert, `searchsorted`), Punktspeicher mit Reserve, quadrierte Längen, Wertdifferenz nur an langen Kanten; Ergebnis identisch (gleiche Punkte, Dreiecke, Fläche – gegen v3.4.0 geprüft) | 3,8 s, 2,4 Mio. Wertabfragen | 3,0 s, 1,4 Mio. |

Echte Parallelisierung der CPU-Phasen (Threads) wurde geprüft und nicht umgesetzt: Die großen Blöcke sind numpy-,
scipy- und VTK-Aufrufe, die in diesem Programm einkernig laufen; Threads bringen dort wenig, gezielte Algorithmik mehr.
Größte verbleibende CPU-Blöcke (Referenzhalterung): Ergebnisfläche 6,4 s (davon Verfeinerung 3,0 s, LOD-Fläche 1,1 s, VTK-Filter
~1,8 s), Wandstärken-Hinweis beim Voxelisieren 3,8 s (scipy-Distanztransformation 2,7 s, einkernig), Netzaufbau
`_build_cells` 1,5 s.

## 3. Untersucht, (noch) nicht umgesetzt

| Idee | Ergebnis der Untersuchung | Aufwand | erwartete Einsparung |
|---|---|---|---|
| Gemischte Genauigkeit im äußeren PCG (Produkt in fp32, Summe fp64) | **umgesetzt v4.2.6, nur ab 2 Mio. Zellen, mit Rückfall auf float64** (Doku 44 § 8.4): Abzug der Element-Translation, exaktes fp64-Residuum alle 10 It. und vor jedem Abbruch; Referenzhalterung PCG 4,75–4,78 → 4,27–4,29 s (−10 %), K4 −3 %, Ergebnisse u ≤ 2·10⁻⁸ | – | – |
| Wertabhängige Verfeinerung `refine_by_value` weiter beschleunigen | **umgesetzt v4.2.6** (Paket SB, Doku 44 § 5 S7): Kantenprüfung und Aufteilen je Runde auf der GPU (`field_mapping_gpu.RefineGpu`), Mittelpunkte/Schlüssel bleiben auf der CPU; Referenzhalterung Mio. Dreiecke 2,75 → 1,04 s, Punkte und Dreiecke bitgleich ([33](33_entscheidungen_messwerte.md) SB) | – | – |
| Wandstärken-Hinweis beim Voxelisieren (v3.3.0) | 3,8 s bei Referenzhalterung, davon 2,7 s `scipy.ndimage.distance_transform_edt` (einkernig) | **umgesetzt v4.2.29** (Z8, § 5.8): Abstandstransformation und Mittelfläche auf der GPU, 3,3 → 0,5 s, bitgleich zu scipy | – |
| Netzaufbau `_build_cells` auf der GPU | **umgesetzt v4.2.6** (Paket SB, S8): dichtes Knotengitter, Scan + Radixsortierung nach Morton-Schlüssel (`voxelizer_gpu.build_cells`, darüber 150 Mio. Gitterplätze CPU-Weg); Referenzhalterung,36 → 0,31 s, Knotennummern bitgleich | – | – |
| Wiederverwenden bei reiner Laständerung | **umgesetzt v4.2.5** (Doku 44 § 8.3): Lager, Dreiecke, Gitterindizes, Mapper, Multigrid-Hierarchie je Lastfall-Schleife und Topologie einmal; Referenzhalterung. Lastfall 13,2 → 9,2 s, K4 31,5–34,5 → 28,9 s. Offen: Kontaktgeometrie je Lastfall (3,3 s K4) | – | – Ab v4.2.29 (Z1) auch über Rechnungen hinweg (Zwischenspeicher am Fenster, § 5.6): Referenzhalterung erneut lösen 18,4 → 11,2 s (Fenster). |
| PCG-Synchronisationen (N10) | **umgesetzt v4.2.5**: α, β, p·q, r·z auf der GPU, eine Synchronisation je Iteration; K4 (Kontakt) −12,7 %, Referenzhalterung und H4 neutral | – | – |
| Morton-Reihenfolge auch für die groben Multigrid-Ebenen | **verworfen v4.2.6**: Referenzhalterung PCG 4,27–4,29 → 4,29–4,31 s (±0) | – | – |
| CUDA-Graph für den V-Zyklus | **verworfen v4.2.6**: Referenzhalterung PCG 4,27–4,29 → 4,25–4,27 s (+0,4 %), GPU-gebunden | – | – |
| GPU-Speicher | **v4.2.6** (Doku 44 § 8.4): Spitze Referenzhalterung → 1663 MB, größte rechenbare Voxelzahl auf 8 GB 8,84 → ≥ 13,09 Mio. | – | – |
| VTK-Filter der Anzeige (13 Aufrufe, 1,1 s), LOD-Netz 0,7 s | noch nicht im Detail untersucht | ? | ~1 s |

## 4. Mess- und Prüfwerkzeuge

Die Skripte dieser Untersuchung lagen im Scratchpad der Sitzung (nicht im Repository); das Vorgehen zum Nachmachen:
* Pipeline mit `cProfile` um `MainWindow.on_solve()` (offscreen, Projekt per `QFileDialog`-Ersatz laden, wie
  `validation/run_validation.py`), Ausgabe nach `cumulative` und `tottime` sortiert. GPU-Zeit erscheint dort als
  Wartezeit in `wp.copy`/`array_inner` (Synchronisation) – Kernel-Zeiten getrennt mit `wp.synchronize()` und
  `time.perf_counter()` um 20 Wiederholungen messen.
* Multigrid-Eingaben eines echten Laufs abfangen (Spion auf `GeometricMultigrid.__init__`, `np.savez`) und offline
  benchmarken (Produkt je Ebene, V-Zyklus, Glätter-Varianten mit eigenem PCG).
* Gleichheit nach jedem Umbau: Voxel-Signatur (ijk, Bauteil, Füllanteil je Zelle), Mapper GPU gegen CPU, Prolongation
  Tabelle gegen Suche, danach die komplette Suite.

## 5. Zeitbilanz v4.2.x (Z0, 22.10.2026) und Referenzwerte

v4.2.28/Z9 (Commit 4255119 + R-Pakete), GPU allein, RTX 3070 Laptop. Gerechnet wie im GUI (`src/fem_api.Projekt` → `on_solve`, Zeiten
aus der Zeitbilanz des Fortschrittsfensters). **Abweichung von den Messregeln:** je Thema 1 verworfener Lauf + **1** gewerteter Lauf
(statt 2; Anwenderwunsch Dauer). Wo beide Läufe vorliegen (Referenzhalterung, Anzeige, Variante), unterscheiden sie sich um ≤ 0,3 s bzw. ≤ 1,5 s
(Variante speichern 13,7 / 15,2 s). STL-Messung mit eingeschaltetem cProfile (`--profil`), daher langsamer als im Betrieb.

### 5.1 Referenzhalterung (482, 2,62 Mio. Voxel, 33 PCG-Iterationen)

| Vorgang | Zeit | davon |
|---|---|---|
| Projekt öffnen (Fenster + Laden + Voxelisieren) | 7,5 s | Voxelisieren 4,7 s (im Laden; allein mit Profil 3,15 s) |
| Wandstärken-Hinweis (Hintergrund) | 3,06 s | scipy-EDT 2,6 s |
| **1. Lösen** (Fenster) | **18,8 s** (`on_solve` 21,0 s) | Vorbereitung 0,8 · Randzellen 3,6 · Randbedingungen 2,3 · Multigrid-Aufbau 2,5 · PCG 3,4 · Spannungen 2,6 · Anzeige 2,8 |
| **Erneut lösen nach Kraftänderung** | **18,4 s** (`on_solve` 20,6 s) | alle Phasen wie beim ersten Mal: Randzellen 4,1 · Randbedingungen 1,7 · Multigrid 2,7 – **keine Wiederverwendung** |
| 2 Lastfälle (Tabelle), eine Rechnung | 26,6 s (`on_solve` 28,8 s) | Lastfall 1 ≈ 15,2 s, **Lastfall 2 ≈ 8,1 s** (Randzellen 0,02 · Randbedingungen 0,8 · Multigrid 0,07 · PCG 3,5 · Spannungen 2,9) |

Folgerung: Ein erneutes „Lösen“ kostet rund 7,5 s mehr als ein weiterer Lastfall derselben Tabelle (Randzellen 4,1 + Randbedingungen 0,9 + Multigrid 2,6) – das ist
der Gewinn von Z1. Die CPU-/Aufbauphasen (Randzellen, Randbedingungen, Multigrid-Aufbau, Spannungen, Anzeige, Voxelisieren) machen ~17 s von 21 s aus; der PCG nur 3,4 s (16 %).

### 5.2 Weitere Fälle

| Fall | Zeit (Fenster) | Aufteilung |
|---|---|---|
| K4 Hertz-Kontakt (0,94 Mio. Voxel, 196 PCG-It., 8 Kontaktrunden) | **17,4 s** (früher 31 s) | Randbedingungen 1,9 · Kontakt-Geometrie 0,9 · Multigrid 1,2 · **PCG je Runde 1,2 / 1,9 / 1,7 / 1,25 / 1,1 / 1,0 / 0,7 / 0,25 = 9,1 s (52 %)** · Spannungen 0,9 · Anzeige 1,6 |
| H4 Rohr schräg (46 000 Voxel) | 1,7 s | unauffällig |
| T08 Schraube (46 It.) | 20,5 s | **Kontakt-Geometrie 7,3 s (36 %)** · Randzellen 1,25 · Multigrid 1,4 · PCG 2,6 · Spannungen 1,6 · Anzeige 3,7 |
| Topologie Kragträger (`beispiele/kragtraeger_topologie/Topologie_Kragtraeger.json`, 8 000 Voxel, 65 It., Endnachgiebigkeit 51,397 Nmm) | 23,7 s, **350 ms je Iteration** | Löser 20,1 s (88 %): **Multigrid-Hierarchie-Aufbau 11,4 s (50 %)**, WarpSolver-Aufbau 0,4, PCG und Rest ≈ 8,3 s (1 155 PCG-It. in 65 Rechnungen, 17,8 je Rechnung); Dichtefilter 1,07 s (5 %); **EDT 0,001 s** (im Standardfall ohne Wandstärke nicht im Einsatz); Rest (OC, Projektion) 1,3 s; Kontrollrechnung 0,7 s |
| Voxelisieren (Referenzhalterung, Profil) | 3,15 s | `partial_fractions` (Probepunkte, GPU) 1,19 s · `_partial_ijk` gesamt 1,66 · `_build_cells` 0,29 · `morton_sort` 0,26 · `_base_grid` 0,38 · **VTK-Maske `voxelize_binary_mask` nur 0,20 s** |
| Ergebnisanzeige (Referenzhalterung) | 3,0 s beim Lösen | Ergebnisfläche (`build_result_surface`) 1,7 s · LOD-Netz 0,6 s · Rest 0,7 s; alle `vtkAlgorithm.Update` zusammen **0,66 s** (8 Aufrufe, darin die LOD-Verdichtung); erneute Anzeige (andere Ergebnisart/Skalierung) 0,05 s |
| Variante (Referenzhalterung, 2,8 Mio. Knoten, 14 Spalten) | **speichern 15,2 s**; laden 8,3 s (1. Mal), 5,1 s (Geometrie im Zwischenspeicher) | laden: `decode_block` 2,9 s (davon bz2 1,08 s, lzma 0,08 s) · Ergebnisfläche 1,15 s · abgeleitete Felder 0,58 s · Rest (Voxelnetz, CAD) ≈ 3,6 s |
| STL Komplex fein (mit Profil) | 81,8 s Skript | Erkennung 58,4 s · B-Rep (`baue_koerper`) 13,0 s · STEP-Rundreise 2,4 s (Z9 ohne Profil: 45,7 / 13,9 s) |

### 5.3 PCG-Iteration zerlegen (Referenzhalterung, 33 Iterationen, Lauf ohne Messhilfen: 3,40 s = **103 ms je Iteration**)

Drei Messarten im selben Programmlauf (`messung_zeitbilanz.py pcg`): normale Zeit; GPU-Zeit aller Kernel mit CUPTI-Ereignissen (`wp.timing_begin`);
Zeit je Aufruf mit Synchronisation davor/danach, geordnet nach V-Zyklus-Ebene und Teil. Je Messart ein Lauf (Streuung der normalen Zeit aus drei Läufen in
Vorversuchen: 103,1 / 104,8 / 106,2 / 110,7 ms je Iteration). Ergebnis:

* **GPU-Auslastung:** Summe der GPU-Aktivitäten 95,1 ms je Iteration von 103 ms – nur ~8 % Leerlauf (Startlatenz, Host-Lesen des Residuums, Python). Die Messung mit
  Synchronisation summiert sich auf 100,8 ms (Messaufwand ~6 %). 256 Aufrufe je Iteration (`wp.launch`, `zero_`, `copy`, `array_inner`).
  CUDA-Graph (verworfen v4.2.6) könnte also höchstens ~8 % holen – bestätigt.
* **Die „~45 ms ohne Zuordnung“ (Tabelle 1.3) sind der V-Zyklus selbst:** er kostet heute **~88 ms** (Plan: 40 ms). Das Produkt der Glätter (`mg_apply_kernel`,
  8 Produkte je Ebene: 3 Vor-, 1 Residuum, 4 Nachglättung) allein ist **70 ms**; äußeres Produkt (fp32-Element 5,2 ms + fp64-Auffrischung im Mittel 3,5 ms), Kopien 2,1,
  Vektoren/Reduktionen/Typumwandlung ≈ 4 ms.
* **Nach Ebene (ms je Iteration):** Ebene 0 (2,62 Mio. Elemente) **48,8**; Ebene 1 (352 000) 16,8; Ebene 2: 8,2; Ebene 3: 4,5; Ebene 4: 3,9; Ebene 5: 3,0; Ebene 6: 0,1; äußerer PCG: 15,5.
* **Auffälligkeit grobe Ebenen:** Auf den Ebenen 1–5 läuft zusätzlich `mg_pairs_apply_kernel` (Lagerfedern der echten Fläche, 22 167 Zeilen, grob zu „Paaren“ zusammengefasst):
  **13,8 ms je Iteration (13 %)** bei nur 13–2 048 Threads – fast seriell, ~0,5 ms je Aufruf, 8 Aufrufe je Ebene. Ebene 1 kostet 3,8 ns je Element gegen 1,7 ns
  auf Ebene 0 (`mg_apply_kernel` L1 10,7 ms für 352 000 Elemente).
* **Bandbreite (kompulsorische Bytes ÷ gemessene Zeit, Soll ~450 GB/s):** Vektorkernel (`cheb_step`, `cheb_init`, `axpy`, `residual`, `array_inner`, Nullsetzen) erreichen **310–375 GB/s
  (70–83 %)** – dort ist nichts zu holen. Restriktion/Prolongation 155–250 GB/s. **Die Produktkernel liegen weit darunter:** `mg_apply_kernel` Ebene 0 **46 GB/s (10 %)**, äußeres
  `compute_Ap_mixed_kernel` 58 GB/s, fp64-Produkt 16 GB/s. Sie sind nicht bandbreiten-, sondern L1/L2- bzw. rechengebunden (je Element eine 24×24-Matrix ≈ 2,3 KB aus dem Cache, 8 Knoten mit
  Atomics): 2,62 Mio. × 2,3 KB × 8 Produkte ≈ 48 GB Cache-Verkehr je V-Zyklus nur auf Ebene 0. (Annahme der Byte-Schätzung: jedes Datum einmal gelesen/geschrieben, Cache nicht gezählt – Untergrenze.)
* **Folgerung:** Gewinnbar sind (a) weniger Produkte je Zyklus (Chebyshev-Grad, Zyklusform – Z4), (b) ein besserer Produktkernel (Matrixzugriffe, Blockung – eigenes Paket, in Runde Z nicht
  geplant), (c) der Lager-Paare-Kernel auf den groben Ebenen (≈ 14 ms von 103). Den PCG bremst nichts Verborgenes; er ist mit 3,4 s aber nur 16 % der Referenzhalterung-Rechnung.
  Die CUPTI-Zuordnung Kernel → Ebene gelang nicht (Kernelnamen mit Präfix „forward kernel“, Zuordnung 0); die Ebenenwerte stammen aus der Messung mit Synchronisation. CUPTI-Summen nach Kernel:
  `mg_apply` 1 777 ms (53,8 ms je It.), `mg_pairs_apply` 424 (12,8), `mg_cheb_step` 234 (7,1), `compute_Ap_mixed` 176 (5,3), `compute_Ap` fp64 119 (3,6 ms bei 6 Aufrufen), memset 56, `vec_axpy` 56.

### 5.4 Tabelle 1.3 des Umsetzungsplans gegen die Messung

| Eintrag in Tabelle 1.3 | Z0-Messung | Urteil |
|---|---|---|
| Voxelisierung 2,7 s, „Maske VTK einkernig“ | 3,15 s; Maske nur 0,20 s, Probepunkte (GPU) 1,19 s, Zellenbau 0,55 s | Ursache falsch (Z8 Punkt 1 entfällt) |
| Wandstärken-Hinweis 3,8 s (EDT 2,7 s) | 3,06 s (EDT 2,6 s), Hintergrund | stimmt |
| Randzellen 1,5 s | **3,6–4,1 s** (Matrix-Zusammenbau 1,66 s numpy, 343 408 Randzellen, 44 329 Muster) | zu niedrig → Z3 wichtiger |
| Randbedingungen 2,3 s | 2,3 s (1,7 s beim erneuten Lösen) | stimmt |
| Multigrid-Aufbau 2,4 s | 2,5 s | stimmt |
| PCG 4,3 s (47 It. × 91 ms, 45 ms ohne Zuordnung) | 3,4 s (33 It. × 103 ms); Zuordnung vollständig (5.3) | erklärt |
| Spannungen 2,5 s | 2,6 s | stimmt |
| 2. Lastfall 8,4 s; Neu-Lösen 13,5 s | 8,1 s; Neu-Lösen **15,7 s** (reine Rechnung ohne Anzeige) | stimmt, Abstand 7,6 s |
| Anzeige 2,2 + 0,65 s, VTK-Filter ~1,8 s (13 Aufrufe) | 3,0 s; VTK-Updates **0,66 s** | VTK ist nicht der Engpass |
| Variante laden ~4 s (bz2 ~3 s) | 8,3 s; bz2 nur 1,1 s | bz2-Threads bringen ≤ 0,8 s; Speichern (15 s) ist größer |
| K4 31 s | **17,4 s** | schon besser als Zielwert 20 s |
| Topologie Kragträger 108 s | dieser Test (40×20×10, 65 It.) 23,7 s; EDT je Iteration entfällt | Zahl 108 s nicht reproduziert (anderer Test); EDT kein Hebel |
| STL Komplex fein 104–110 s | 81,8 s mit Profil (Z9: 62,9 s); Erkennung 58,4 s | stimmt nach Z9 |

### 5.5 Referenzwerte (`tests/messung_referenz.py`, `validation/referenz_ergebnisse.json`)

35 Fälle (29 Validierungsfälle, `PROJ_Lochplatte`, `PROJ_Testfile_Komplex`, Referenzhalterung vertikal/horizontal/zwei Lastfälle, `TOPO_Kragtraeger`), je max |u| und
max σ_vM mit Ort, L2-Normen, SHA-1 der Felder, Reaktionen je Lager, Iterationen, Residuum, Kontakt-/Schraubenkräfte, Messpunktwerte, Skalen. Felder (≈ 1 GB) lokal in
`validation/referenz_felder/` (nicht eingecheckt). **Dreimal gerechnet** (Referenz, Vergleich 1, Vergleich 2; GPU allein) – Eigenstreuung des Programms gegen sich selbst:
**1 Fall bitgleich** (Topologie), **24 Atomics-Streuung**, **10 darüber**, alle nur durch σ_vM (> 2e-6 relativ zu max σ_vM; Spanne 2,06e-6 … 8,3e-6; T04 Welle Torsion 8,3e-6,
K2 Hohlkugel 8,0e-6, `PROJ_Lochplatte` 6,6e-6 mit 95 Iterationen und auch u 1,07e-5). Verschiebungen sonst ≤ 1,1e-7. Abgeleitete Größen
(Reaktionen, Messpunkte, Kontakt, Schrauben, Endnachgiebigkeit): ≤ 2,4e-6. **Iterationen: in keinem Lauf mehr als in der Referenz** (K4 196 → 195 → 196). Die Schwellen (u ≤ 1e-7, σ_vM ≤ 2e-6)
bleiben unverändert; `eigenstreuung` je Fall steht in der Referenzdatei, `--vergleich` nennt sie neben jeder Abweichung. **Wichtig für Z1–Z7:** ein Fall, der schon ohne Codeänderung „Abweichung“ ist,
darf nicht als Folge einer Änderung gelesen werden – dort zählt, ob die Abweichung die Eigenstreuung merklich übersteigt (Urteil durch den Paketbearbeiter, in Doku 33 zu belegen).
Reaktionen, die physikalisch 0 sind (Druckbehälter, Gelenkmoment), werden gegen 1e-3·E·u_max·L bzw. ·L² bewertet, nicht gegen sich selbst.

Aufruf: `venv\Scripts\python.exe tests\messung_referenz.py --vergleich` (alle Fälle, ~17 min, GPU allein) bzw. `--faelle ID …`; Referenz neu schreiben: ohne `--vergleich`.
Beobachtungen am Rande: (1) Wiederholte Läufe im selben Prozess (Projekt öffnen/schließen) lassen den Arbeitsspeicher um ~1 GB je Lauf wachsen (3,2 → 5,3 GB nach drei Läufen) – nicht untersucht.
(2) Das Messskript hing zweimal im zweiten Durchgang desselben Prozesses (beim zweiten `wp.timing_begin`, Warp 1.17, bzw. unerklärt im Modus „sync“); darum läuft die PCG-Zerlegung mit einem Durchgang je Prozess.

### 5.6 Z1 – Zwischenspeicher über Rechnungen (v4.2.29), Messung nachher

Prozess verfälschen die Zeit, weil das zweite Projekt im selben Prozess Arbeitsspeicher anhäuft und langsamer wird: dort erneut 15,9 s, zwei Lastfälle 31,5 s – Messartefakt,
Beobachtung (1) aus § 5.5). Gerechnet wird mit `on_solve` wie im GUI; Änderungen am Zwischenspeicher: Doku 44 § 8.3.

| Vorgang | vorher (Z0) | nachher (Z1, 3 Prozesse) |
|---|---|---|
| 1. Lösen, Fenster | 18,8 s (`on_solve` 21,0) | 19,2 s (`on_solve` 21,6 / 21,6 / 21,6) – Zwischenspeicher leer, unverändert |
| **Erneut lösen nach Kraftänderung, Fenster** | **18,4 s** (`on_solve` 20,6) | **11,2 s** (`on_solve` 13,5 / 13,6 / 13,5) |
| davon Randzellen | 4,1 s | 0,1 s |
| davon Randbedingungen | 1,7 s | 0,9 s |
| davon Multigrid-Aufbau | 2,7 s | 0,1 s |
| davon Anzeige | 2,8 s | 2,3 s (nicht verändert, Punkt 2 verworfen) |
| 2 Lastfälle (Tabelle), `on_solve` | 28,8 s | 21,9 / 21,9 / 22,1 s (Lastfall 1 jetzt auch ohne Randzellen/Multigrid-Aufbau) |

Gewinn beim erneuten Lösen **−7,2 s (−39 %)** im Fenster, erreicht damit das Ziel (≈ 11 s). Ergebnisse gegen eine frische Rechnung im neuen Prozess:
`tests/test_wiederverwenden.py` (Stufe Atomics-Streuung in allen Szenarien: max |Δu|/max |u| ≤ 2,8e-10, max |Δσ_vM|/max σ_vM ≤ 8,3e-7, Iterationen gleich).

### 5.7 Z2 – Randbedingungen und Spannungen (v4.2.29), Messung nachher

`messung_zeitbilanz.py`-Zeitmarken (temporär im Solver, danach entfernt) zerlegen die beiden Phasen; Referenzhalterung, GPU allein, Lastfall 2/3 (Zwischenspeicher gefüllt) bzw. 1. Lösen.
**Befund:** Die Randbedingungen sind bei Wiederholung nur noch 0,83 s, davon 0,47 s dichte numpy-Rechnung über alle 2,8 Mio. Knoten (Projektor-Feld anlegen und Eigenzerlegung der gesperrten Knoten 0,13 + Prüfungen `node_active`/`proj_act` 0,34; die Eigenzerlegung selbst betrifft nur ~8 000 Knoten). Die Spannungen (2,65–2,79 s) sind zu
gut einem Drittel reine GPU-Rechnung: Randschicht-Kernel `boundary_spr_kernel` 0,83 s und die Kernel für Zell-/Knotenwerte 0,13 s; CPU-seitig standen 0,28 s Randknoten-Bestimmung (`surf_cell`, Schlüssel, Sortierung) +
0,27 s `_surface_conditions` (lastunabhängige Flächensuche) + 0,37 s Knoten-Invarianten (sechs Durchgänge) + 0,19 s Zellwerte + 0,19 s Lagerreaktion.

| Teil | vorher | nachher | Maßnahme |
|---|---|---|---|
| Randbedingungen: `node_active`, `n_locked_dofs`, `proj_act` | 0,17 + 0,17 s | 0,03 + 0,07 s | nur Knoten mit P ≠ I (gesperrt oder verwaist) prüfen statt des dichten (n,3,3)-Feldes; Werte bitgleich |
| Spannungen: Randknoten, Zellschlüssel, Sortierung, GPU-Felder | 0,28 s je Rechnung | 0,014 s (Treffer) | im Zwischenspeicher je Netz und Musterzuordnung (`scache["surf"]`) |
| Spannungen: `_surface_conditions` | 0,27 s | 0,03 s | lastunabhängige Suche (nächster Oberflächenpunkt, Normale, Flächenmasken) je Netz und Randbedingungsflächen gemerkt (`scache["sc"]`), nur Druckwerte/Kontaktzustand neu |
| Spannungen: Von Mises + Hauptwerte, Zellwerte und Knoten | 0,19 + 0,37 s | 0,075 + 0,215 s | ein Kernel `tensor_invariants_kernel` (`compute_invariants`) statt CPU-numpy + vier GPU-Durchgänge mit je Hin-/Rückweg |

| Vorgang (Fenster) | vorher (Z1) | nachher (Z2, 3 Prozesse) |
|---|---|---|
| 1. Lösen | 19,2 s (Z0: 18,8) | 17,9 / 17,9 / 18,0 s |
| Randbedingungen, 1. Lösen | 2,3–2,7 s | 2,16–2,17 s |
| Spannungen und Dehnungen, 1. Lösen | 2,6–2,8 s | 2,32–2,38 s |
| **Erneut lösen (Zwischenspeicher gefüllt)** | **11,2 s** | **9,8–10,2 s** (Mittel 10,0) |
| Randbedingungen, erneut | 0,83–0,90 s | 0,58–0,60 s |
| Spannungen und Dehnungen, erneut | 2,65–2,79 s | 1,80–1,97 s |

Gewinn beim Neu-Lösen **−1,2 s (−11 %)**, in der Spannungsphase **−0,85 s (−32 %)**, in den Randbedingungen **−0,3 s (−33 %)**; erstes Lösen **−1,3 s**.
**Nicht übernommen / offen:** Randschicht-Kernel `boundary_spr_kernel` 0,83 s (GPU-Rechnung, 780 000 Knoten; kein CPU-Anteil mehr, eigenes Paket), Lagerreaktion 0,19 s (läuft schon auf der GPU, Kräfte lastabhängig),
Lastverteilung `np.add.at` 0,29 s, dichtes Projektor-Feld 0,13 s (geht als Ganzes an `multigrid.py`, nicht in Z2), Lagerzeilen im 1. Lösen 1,0 s (Mapper-Aufbau 0,6 s und Unterteilung der Dreiecke 0,4 s liegen in `field_mapping.py`, nicht in Z2).
Belege: Doku 33 „Z2“.

### 5.8 Z8 – Wandstärke, Variante speichern/laden, Anzeige (v4.2.29), Messung nachher

Einzelheiten und Messreihen: [33](33_entscheidungen_messwerte.md) „Z8“. Referenzhalterung, GPU allein, mindestens 2 Läufe, alt und neu im selben Prozess.

| Vorgang | vorher | nachher | Maßnahme |
|---|---|---|---|
| Wandstärken-Hinweis (Hintergrund-Thread) | 3,2–3,5 s (scipy-EDT 2,6 s + Lokalmaximum-Filter) | **0,5–0,6 s** | `abstand_gpu`: exakte Abstandstransformation je Achse parallel (Felzenszwalb/Huttenlocher), Mittelfläche auf der GPU; bitgleich zu scipy |
| Variante speichern | 11,0 s (Lauf 1 alt 9,2; Z0 13,7–15,2) | **6,3 s** | Spalten in Threads (bz2, Quantisieren, Vorhersage), Ableitung in Blöcken, `_close` parallel, einfacherer Sortierschlüssel; Dateien bitgleich |
| Variante laden (frisch / Geometrie gemerkt) | 7,8 / 4,6 s | **6,6 / 3,3 s** | Dekodieren je Spalte in Threads, gemerkte Bausteine der j-Ebenen (`GridLayout._planes`), Grundfelder parallel umgewandelt; Felder bitgleich |
| Ergebnisanzeige neu aufbauen | 3,1–3,2 s | **2,5–2,8 s** | Knotenfelder als float32 auf die GPU (`interp_kernel32`), Verdrehungsfeld in Blöcken |

Nicht verändert: Voxelisieren (2,7–3,0 s), LOD-Netz (VTK, 0,6 s), Verfeinerung (0,7 s), Unterteilung (0,4 s, im Hauptweg im Hintergrund).


### 5.9 Z3 – Randzellen und Multigrid-Aufbau auf der GPU (v4.2.29), Messung nachher

Referenzhalterung (482, 2,62 Mio. Voxel), GPU allein, 1. Lösen wie im GUI (`tests/messung_z3.py`: ein Projekt je Prozess, 1 verworfener + 3 gewertete Prozesse). **Alt und neu im selben Zustand des Rechners** (alter Stand: `solver.py`/`multigrid.py` aus HEAD zurückgestellt).

**Zerlegung vorher** (`compute_cut_cell_matrices` 2,9 s in 3,5–4,1 s Phase): Punkte 0,22–0,33 s, GPU-Netzabfrage 0,17–0,3 s, Matrix-Zusammenbau 1,65–1,8 s (davon `einsum` 1,0 s, Rest Produkte/`solve`/Mustersuche), Rest der Funktion (Füllstufen, Schlüssel, Mustersuche, Kopien; numpy auf 9,3 Mio. Punkten) ≈ 0,8 s, Oberfläche extrahieren 0,35 s, Eckentest 0,15 s. Multigrid-Konstruktor 1,7–2,1 s: `np.unique` der Grob-Elemente (2,6 Mio. Schlüssel) 0,23 s und der Grob-Knoten (2,8 Mio.) ≈ 0,25 s, Glätter-Diagonalen/Lanczos 0,32 s, Rest numpy und Host-Kopien.

| Phase / Teil (Mittel aus 3 Prozessen) | alt | neu | Maßnahme |
|---|---|---|---|
| **Randzellen (Phase „Cut-Cells“)** | **3,45 s** [3,40 … 3,54] | **1,33 s** [1,31 … 1,36] | siehe unten |
| davon `compute_cut_cell_matrices` | 2,69 s | 0,61 s | Zellmittelpunkte, Prüfpunkte, Innen/Außen, Füllstufen, Musterschlüssel (`cell_levels`, 3 Kernel) und Matrizen je Muster (`pattern_matrices`, 5 Kernel, float64) in `src/physics/cut_cells_gpu.py`; im Rechner allein 2,9 → 0,47 s |
| Multigrid-Phase | 2,49 s [2,45 … 2,51] | 2,44 s [2,41 … 2,45] | Gruppierung per Radixsortierung (`_unique_inverse`) |
| davon `GeometricMultigrid.__init__` | 1,71 s | 1,63 s | −0,08 s im Lösen (−5 %); im Rechner allein mit Hierarchie aus Datei 1,45 → 1,27 s (−12 %, 3 Wiederholungen); `np.unique` 2,6 Mio. Schlüssel 0,23 → 0,024 s |
| 1. Lösen, `on_solve` | 19,66 s [19,56 … 19,79] | **17,49 s** [17,44 … 17,54] | −2,2 s (−11 %) |
| Fenster-Zeitbilanz GESAMT | 17,19 s | 15,03 s | −2,2 s |

Randzellen + Multigrid zusammen (die „Aufbau“-Phasen): **5,94 → 3,77 s (−2,2 s, −37 %)**. Iterationen 33 wie vorher.
**Genauigkeit:** Muster (44 329), Füllanteile, Innen/Außen, Volumenanteil bitgleich; Ke relativ zum größten Eintrag 6e-16, Ḡ 4e-16, R (durch Kii⁻¹, Konditionszahl bis 1e6) bis 1,4e-10 relativ zum größten R. Multigrid-Hierarchie (Elemente, `P_ids`/`P_w`, Galerkin-Matrizen, `custom_idx`) bitgleich, Glätter-Diagonalen nur Atomics-Streuung (alt gegen alt gleich groß). Prüfung: `tests/test_cut_cells_gpu.py`.
**Offen:** Multigrid-Phase hat 0,8 s außerhalb des Konstruktors (Gitterindizes `node_ijk` aus den Punkten mit `virtual_ijk`, Prüfsumme für den Zwischenspeicher, `set_contact`/`update_contact`) und der Konstruktor selbst 0,43 s numpy (Hilfsfelder auf 2,6 Mio. Zeilen) + 0,29 s Host-Kopien; Oberflächen-Extraktion `extract_surface` 0,35 s (VTK) in `_cut_cells`. Matrizen werden float64 zum Host kopiert (280 MB) und dann für die GPU wieder nach float32 gewandelt (Direktweg möglich). Nicht umgesetzt: „je ν normiert merken“ (Auftragspunkt 2): ν gleich bei Werkstoffwechsel kommt im Programm praktisch nicht vor und die Kernelzeit der Matrizen ist jetzt 0,15 s.
Belege: Doku 33 „Z3“.

### 5.10 Z6 – Kontakt schneller (v4.2.29), Messung nachher

K4 (Hertz, reibungsfrei, 300) und T08 (Schraube, Verbund, 240), wie im GUI (`tests/messung_kontakt.py`: Projekt laden → `on_solve`, 1 verworfener + 2 gewertete Läufe je Prozess). **Alt und neu im selben Zustand des Rechners** (alter Stand: Arbeitskopie von HEAD a3ba585, gleiches Messskript).

| Fall / Teil | alt | neu | Maßnahme |
|---|---|---|---|
| T08 Kontakt-Geometrie | 8,31 / 8,79 s | **3,74 / 3,78 s** | Abtastung `_bisect_triangles` (ohne Zusammenführen doppelter Kantenmittelpunkte, vererbte Kantenlängen), Gruppennummer über dichtes Feld; Punkte **bitgleich** |
| T08 `on_solve` | 23,36 / 24,32 s | **17,25 / 17,22 s** | −6,6 s (−28 %); Ergebnisanzeige 4,4 → 3,5 s (Zellsuche aus dem Kontakt geteilt) |
| K4 Kontakt-Geometrie | 0,81 / 0,83 s | 0,31 / 0,34 s | Zellsuche des Solvers wiederverwendet |
| K4 PCG (Summe aller Runden) | 7,49 / 7,74 s, 196 It. | **3,67 / 3,63 s, 93 It.** | Zwischenrunden auf 1e-5 (`CONTACT_TOL_LOOSE`), 9 statt 8 Runden |
| K4 `on_solve` | 17,70 / 19,19 s | **14,67 / 14,02 s** | −3,6 s (−20 %); Ziel „≈ 14 s“ erreicht |
| erneut lösen mit Kontakt (Kraft geändert) | Geometrie wie oben | **0 s** (Zwischenspeicher) | `ContactModel.reset()`, `scache["contact"]` |

Die alten Läufe streuen hier stärker (K4 17,7 / 19,2 s; früher am Tag mit nur der neuen Geometrie 17,0–17,2 s, Z0: 17,4 s).
**Genauigkeit:** Kontaktpunkte bitgleich (T08, K4 und Testflächen). Zwischenrunden: Kontaktstatus je Punkt in K3–K6 identisch; die Werte weichen um den Abbruchrest der Kontaktiteration ab (K4 u 5,4e-7, σ_vM 2,1e-5; der alte Weg liegt 3,8e-7 / 2,2e-5 vom Fixpunkt, der neue 1,75e-7 / 9,5e-6), Doku 25 § 4. Referenzvergleich (35 Fälle): K3–K6 „Abweichung“ aus diesem Grund (K6 u 3,9e-5 – alt 4,3e-5, neu 4,0e-6 vom Fixpunkt), T08 Atomics-Streuung, alle übrigen Fälle wie vorher (Z0-Eigenstreuung). Prüfung `tests/test_kontakt_zwischenspeicher.py` (14 PASS).
**Offen:** Die Abtastung erzeugt bei T08 3,8 Mio. Teildreiecke statt der budgetierten 1,5 Mio. (die Schätzung unterschätzt schmale Dreiecke) – kleiner wäre schneller, ändert aber die Kontaktpunkte (nicht bitgleich). Rest der Halbierung 1,5 s in numpy. Semi-glattes Newton-Verfahren (Auftragspunkt 3) nicht gemessen.
Belege: Doku 33 „Z6“.

### 5.11 Z7 – Topologie schneller (v4.2.29), Messung nachher

Kragträger (`beispiele/kragtraeger_topologie/Topologie_Kragtraeger.json`, 8 000 Voxel, 40 %, 65 Iterationen; `tests/messung_zeitbilanz.py topologie`, 1 verworfener + 2 gewertete Läufe), Bezug im selben Zustand des Rechners (Arbeitskopie von HEAD):

| Teil | alt | neu | Maßnahme |
|---|---|---|---|
| Zeit je Iteration | 408 / 410 ms | **256 / 262 / 261 ms** (−36 %) | siehe unten |
| optimize gesamt | 26,6 / 26,8 s | 17,1 s | |
| Multigrid-Aufbau (Summe 65 Rechnungen) | 14,0 s (52 %) | ≈ 6 s („Zahlen neu“) | Hierarchie behalten, Galerkin-Matrizen der Standardwerkstoffe behalten, `eigh` mit 4 Threads |
| R-Matrizen der Zusatzmoden (101 Stufen) | ≈ 2 s | 0 | `scache["R_std"]` |
| Endnachgiebigkeit, Iterationen | 51,3970 Nmm, 65 | 51,3970 Nmm, 65 | unverändert |

Zerlegung der Zahlen je Rechnung (cProfile): `eigh` der groben Matrix (792 DOF) 0,10 s (jetzt 0,06 s), `galerkin_standard` 101 Stufen × 2 Ebenen 0,07 s (jetzt 0), Lanczos je Ebene ≈ 0,03 s. Die Struktur (Gitter, Prolongation, Indizes) auf Dauer zu behalten allein brachte nichts (Neuaufbau und „Zahlen neu“ je 0,30 s). Verworfen: veraltete Hierarchie (PCG-Iterationen 3 572 statt 1 155) und gröbere PCG-Toleranz je Iteration (67 statt 65 Iterationen, kein Zeitgewinn).
Benchmark Kragscheibe (160 000 Voxel, 51 It.): 1 494 → 1 468 s, 114,96 J gleich – der Aufbau ist dort nur 0,64 s von ≈ 29 s je Iteration; der Engpass der großen Topologien liegt in PCG/Filter/Spannungen/Randschicht (offen).
**Genauigkeit:** Hierarchie mit „Zahlen neu“ gleich einem Neuaufbau (Verschiebung 8e-15, Iterationen gleich, `tests/test_topopt_hierarchie.py`).
Belege: Doku 33 „Z7“.

### 5.5 Zeitbilanz nachher (Z12, 24.10.2026, Stand 38855d0) gegen Z0

`tests/messung_zeitbilanz.py <Thema> --laeufe 1` (1 verworfener + 1 gewerteter Lauf wie Z0), GPU allein. **Referenzhalterung:** der Prozess hing nach
dem verworfenen Lauf 0 (CPU-Zeit stand > 5 min, beendet) – die Referenzhalterung-Werte sind daher aus dem **kalten Lauf 0** (Kernel laden,
Zwischenspeicher leer) und mit Z0 (gewerteter Lauf) nur bedingt vergleichbar; warme Werte von Z1/Z2 in Klammern.

| Vorgang | Z0 (vorher) | Z12 (nachher) | Paket |
|---|---|---|---|
| Referenzhalterung Projekt öffnen (Fenster + Laden + Voxelisieren) | 7,5 s | 11,6 s (kalt) | – |
| Referenzhalterung. Lösen (Fenster) | 18,8 s | 17,4 s (kalt; Z2 warm 17,9 s) | Z2, Z3 |
| Referenzhalterung erneut lösen nach Kraftänderung | 18,4 s | 11,9 s (kalt; Z2 warm 10,0 s) | Z1, Z2 |
| Referenzhalterung Lastfälle (Tabelle) | 26,6 s | 18,9 s (kalt) | Z1–Z3 |
| K4 Hertz-Kontakt lösen | 17,4 s | **12,7 s** (93 statt 196 PCG-It.) | Z6 |
| Topologie Kragträger je Iteration | 350 ms (23,7 s) | **265 ms** (17,3 s, Endnachgiebigkeit 51,3970) | Z7 |
| Voxelisieren Referenzhalterung (Profil) | 3,15 s | 2,82 s | Z8 |
| Wandstärken-Hinweis (Hintergrund) | 3,06 s | **0,32 s** | Z8 |
| Ergebnisanzeige beim Lösen (Referenzhalterung) | 3,0 s | **1,84 s** (neu aufbauen 2,35 s) | Z8 |
| Variante speichern / laden / 2. Mal laden | 15,2 / 8,3 / 5,1 s | **9,7 / 6,3 / 3,2 s** | Z8 |
| STL Komplex fein (Skript mit Profil) | 81,8 s (Erkennung 58,4 · B-Rep 13,0 · Rundreise 2,4) | **26,7 s** (9,7 · 7,6 · 4,3) | Z10, Z11, Z11b |
| STL Referenzhalterung fein, ganzer Import im Programm | > 13 min (Z11, nicht fertig gemessen) | **149 s** (Z11b, nicht neu gerechnet) | Z10, Z11, Z11b |
| Volle Suite (Wanduhr, `--jobs 3`) | 1880 s (R4) | **1709 s** | alle |

Referenzvergleich (`tests/messung_referenz.py --vergleich`, 35 Fälle): **1 bitgleich / 22 Atomics-Streuung / 12 Abweichung** (Z7: 1 / 23 /
11); Abweichung = K3–K6 (Abbruchrest der Kontaktiteration, Z6) und C1, C2, K2, T04, T05, PROJ_Lochplatte, PROJ_Testfile_Komplex,

### 5.12 B3 – Darstellung von STL-Modellen und Hover (v4.3.0, 24.10.2026)

Messung `tests/messung_darstellung.py` (Hauptfenster, echtes OpenGL, RTX 3070 Laptop): Drehen 92–141 Bilder/s bei allen
Modellen (Komplex fein/grob, Referenzhalterung grob als STL-Import, Referenzhalterung STEP) – die Bildrate war nie der Engpass, die Anzeige ist
EIN Netz und EIN Kantenobjekt je Bauteil. Der Engpass war die Hover-Suche (Hüllquader + `distance_to` je Kandidat): 66–129 ms
im Mittel, bis 328 ms. Nachher (`FlaechenNetz`, Zellfeld `face_id` + Locator): 5–8 ms im Mittel (Picker + Hervorhebung + Bild),
Höchstwert 18–45 ms; die Flächenzuordnung selbst 0,02 ms. Einzelheiten und Zahlen: [33](33_entscheidungen_messwerte.md) § B3,
Umsetzung: [34](34_ui.md) § Hover-Hervorhebung.

### 5.13 UA7 – Arbeitsspeicher im Ablauf Schnell ↔ Präzise (v5.2.0, 01.11.2026)

Nutzerbefund U01: „Arbeitsspeicher wächst bei Voxel rechnen, vernetzen, nochmal vernetzen …“. Messung
`tests/messung_speicher_ablauf.py` (Hauptfenster offscreen, Lochplatte, Auflösung 100, wie im GUI über die Knöpfe): je Schritt
RSS (vor/nach `gc.collect`), Warp-Speicherpool, belegter GPU-Speicher, Akteure, lebende VTK-Datensätze, Inventur der
Fensterattribute, des Plotters und der Modul-Zwischenspeicher, lebende Objekte (VoxelDaten, Größenfelder, Netzvorräte,
Qt-Kinder des Fensters). Ablauf je Durchgang: Schnell rechnen → Modus Präzise → vernetzen (Mittel) → nochmal (gleich, wird
wiederverwendet) → vernetzen (Fein) → Präzise rechnen. `--nur schnell|vernetzen|praezise` wiederholt einen Schritt.
Die Messung bildet die Ereignisschleife nach (`deleteLater` wirkt erst bei der Rückkehr in `app.exec()`).

**Ursachen (beide behoben):**
1. **Fortschrittsfeld jeder Rechnung blieb liegen** (`SolveProgress` in `on_solve`, Submodell, Topologie): nur
   `removeWidget`, nie gelöscht – je Schnellrechnung **+119 Qt-Objekte** (Felder, Diagramm, Textdokumente), **≈ 6–7 MB**.
   Jetzt `deleteLater()` nach `removeWidget`.
2. **Hintergrundlauf jedes Vernetzens/Präzise-Rechnens blieb liegen** (`_Lauf(…, self)` in `fenster/praezise.py`, Kind des
   Fensters, nie gelöscht) und hielt seine Arbeitsfunktion fest – damit Auftrag, Formen und die **Voxeldaten des
   Schnellergebnisses** (`VoxelDaten`: Punkte, Spannungen, Verschiebungen). Lochplatte ≈ 1 MB je Lauf; die Größe wächst mit
   der Voxelzahl (Größenordnung 100 B je Voxelknoten, also ≈ 100 MB je Lauf bei 1 Mio. Knoten – geschätzt, nicht gemessen).
   Jetzt `finished → deleteLater` und die Arbeitsfunktion wird nach dem Lauf freigegeben (ebenso `_ZwischenLauf`).

**Zahlen (RSS nach gc, MB):**

| Messung | vorher | nachher |
|---|---|---|
| Voller Ablauf, „Präzise gerechnet“ Durchgang 1–4 | 1051 / 1118 / 1167 / 1221 | 1038 / 1046 / 1050 / 1064 |
| Zuwachs je Durchgang (Präzise, D2→D4) | **+52** | **+9** |
| Voller Ablauf, „Schnell gerechnet“ D1–D4, Ende | 1128 / 1282 / 1343 / 1394 / 1446 | 1128 / 1236 / 1245 / 1247 / 1286 |
| Zuwachs je Durchgang (Schnell, D2→Ende) | **+55** | **+17** |
| nur Schnell rechnen, 6× (je Lauf) | +7,0, Qt-Kinder +119 je Lauf | **+1,1**, Qt-Kinder konstant 697 |
| nur vernetzen (Mittel/Fein abwechselnd), 6× | +1,8, VoxelDaten/Läufe 6/6 | **0,0**, 0/0 |
| nur Präzise rechnen, 6× | +4,9, VoxelDaten/Läufe 7/7 | +4,1 (± 1 bis zur 5., die 6. +15), 0/0 |

„vorher“ für die Einzelschritte: derselbe Messablauf mit nachgebildetem alten Zustand (Löschen abgeschaltet; der Schalter
war nur im Messskript und ist wieder entfernt, Anwenderwunsch). Der volle Ablauf „vorher“ ist der Lauf vor der Änderung.

**Geprüft und kein Leck:** GPU – Warp-Pool 25 MB nach Schnell (Zwischenspeicher Z1 `_solve_cache`), 6 MB im Modus Präzise
(beim Moduswechsel geleert), belegter Gerätespeicher in allen Läufen konstant 1230 MB. Netz-Merkspeicher
(`netzsteuerung._netz_speicher`, höchstens 2 Netze samt Größenfeld) – begrenzt, ein einmaliger Anstieg ≈ 20 MB. Akteure im
3D-Bild konstant (9–11), lebende VTK-Datensätze konstant, Ergebnisse alter Läufe werden ersetzt (Inventur: `result_surface`,
`_praezise_cache`, `praezise_ergebnis` gleich groß). „Projekt geladen“ 1535 MB ist die gespeicherte Voxelansicht der
Lochplatte (5,03 Mio. Voxel, Kante 0,126 mm), nach dem Neuvoxelisieren frei – kein Leck.

**Rest:** ≈ 9–17 MB je vollem Durchgang ohne wachsende Objektzahl (Qt-Kinder konstant, Python-Objekte +300 je Durchgang) –
vermutlich Speicherverwaltung von VTK/Qt (Fragmentierung); nicht weiter verfolgt. Einzelheiten: [33](33_entscheidungen_messwerte.md) § UA7.

### 5.14 SP1 Zeitbilanz Kontakt (Phase A, 06.11.2026, Stand v5.3.0 = OP1 d1a876f)

Werkzeug `tests/messung_sp1.py`: rechnet wie im Programm (Hauptfenster ohne Bildschirm, Projekt laden, `on_solve`; P18 und
Kleiderhaken über `tests/messung_op1_p18.py`) und zerlegt die Lösezeit mit einem eigenen Zeitnehmer (`sys.setprofile`, nur
im Rechenfaden – cProfile misst ab Python 3.12 alle Fäden zugleich, die Speicheranzeige verfälscht dann die Summen),
dazu je PCG-Aufruf Iterationen und Toleranz (Fortschrittsfenster), Phasen der Zeitbilanz und GPU-Speicher (nvidia-smi).
Ein Lauf je Fall (erste Rechnung im Prozess, wie beim Anwender). Aufschlag des Zeitnehmers: P18 mit Reibung 89,7 s gegen
75,8 s ohne (+18 %, viele kleine Kernelstarts), K4 72,5 gegen 73,4 s (±0). Anteile unten sind „einschließlich“ (verschachtelt).

| Fall | Lösen | PCG Aufrufe / It. | davon It. nach Verschärfung durch die Kräftebilanz | Kontakt-Runden / Teilschritte | GPU max |
|---|---|---|---|---|---|
| Referenzhalterung (ohne Kontakt) | 18,9 s | 1 / 33 | 0 | – | 2 659 MiB |
| LS8G | 23,7 s | 16 / 349 | 0 | 11 / – | 515 MiB |
| K4 (6,34 Mio. Voxel) | 72,5 s | 9 / 93 | 0 | 9 / – | 4 577 MiB |
| P18 Rapid, Reibung, 1 Schritt | 89,7 s (**75,8 s** ohne Zeitnehmer) | 193 / 727 | 233 (32 %) | 221 / 35 | 737 MiB |
| P18 Rapid, Reibung, 4 Schritte | 89,7 s | 194 / 722 | 229 | 54 / – | 739 MiB |
| P18 Rapid, reibungsfrei, 1 Schritt | **821,8 s** | 1 772 / 7 742 | 5 286 (68 %) | 5 523 / **102** (35 geplant, 33 Halbierungen) | 1 217 MiB |
| P18 Rapid, reibungsfrei, 4 Schritte | **827,1 s** | 1 587 / 7 045 | 4 751 (67 %) | – / 107 | 1 251 MiB |
| Kleiderhaken (Projekt, Weg 5 mm) | 1 267,7 s | 168 / **35 206** | 12 566 (36 %) | 168 / 11 | 737 MiB |

Zeitanteile (einschließlich, s):

| Teil | K4 | LS8G | P18 Reibung 1 | P18 reibungsfrei 1 | Kleiderhaken |
|---|---|---|---|---|---|
| PCG gesamt (`run_pcg`) | 25,2 | 8,0 | 33,3 | 621,6 | 1 137,0 |
| – Vorkonditionierer (V-Zyklus) | 2,5 | 6,7 | 14,2 | 219,6 | 847,5 |
| – Kräftebilanz (`bilanz`, Kopie GPU→CPU + numpy je Bauteil) | **7,4** | – | **14,0** | **316,3** | 16,2 |
| Multigrid Kontaktzeilen nachziehen (`update_contact`) | 5,7 | 1,6 | **28,3** | 51,3 | 40,3 |
| – davon Spektrum neu schätzen (Lanczos, alle Ebenen) | 5,2 | 1,3 | **19,0** | 34,8 | 21,5 |
| Kontakt-Neusuche (Solver `_neu_paaren`) | – | – | 8,4 | 26,0 | 3,1 |
| Kontaktmodell aufbauen / Paarsuche | 2,2 | 5,3 | 3,1 | 3,1 | 29,6 |
| Multigrid-Neuaufbau | 3,5 | 0,5 | – | – | 0,9 |
| warp: Kernelstarts (Python-Seite) | 3,3 | 7,4 | 28,3 | 246,8 | 817,4 |
| warp: GPU→CPU (`array.numpy`, enthält Warten auf die GPU) | 19,6 | 0,9 | 6,4 | 100,3 | 216,4 |
| Fenster: Vorbereitung + Kontaktgeometrie (Phasen) | 6,3 | 5,8 | 3,6 | 3,7 | **73,9** |

**Befunde:**
1. **P18 reibungsfrei ist ~10× langsamer als früher** (KS-Messungen Doku 33: Nutzerprojekt reibungsfrei 50–72 s; jetzt 822 s,
   Ergebnis R_z 2,82 N plausibel, keine Meldung). Vor dem Berühren (Normalkraft 0 N) pendelt die Kontaktiteration: 56
   Teilschritte laufen die vollen 60 Runden ohne Konvergenz, 33 werden halbiert (bis 1/2199 der Last). 1 546 PCG-Aufrufe
   beginnen schon mit 2…5·10⁻¹² (Kräftebilanz hat bis an die Rundungsgrenze 10⁻¹³ verschärft), 6 607 Bilanz-Meldungen.
   Die OP1-Kräftebilanz greift also gerade dann, wenn nichts übertragen wird (Maßstab F_ref ≈ 0). Mit Reibung tritt das
   nicht auf (OP1 hat nur diesen Fall gemessen).
2. **Kräftebilanz kostet auch ohne Verschärfung**: je PCG-Aufruf eine Kopie des ganzen Kraftvektors auf die CPU und
   Summen je Bauteil in numpy (K4: 0,8 s je Aufruf, 7,4 s = 10 % der Lösezeit, ohne eine einzige Verschärfung).
3. **Multigrid nachziehen bei jedem Kontaktwechsel** schätzt das Spektrum auf allen Ebenen neu (Lanczos): P18 mit Reibung
   28 s (19 s Lanczos) von 90 s.
4. **P18 ist ein kleines Modell** (737 MiB) mit 193 PCG-Aufrufen zu je ~4 Iterationen: die Zeit liegt in festen Kosten je
   Aufruf und in Kernelstarts (28 s Python-Seite), nicht in der GPU-Rechnung. Der CUDA-Graph für den V-Zyklus war bei Referenzhalterung
   (GPU-gebunden) verworfen (§ 3) – bei kleinen Kontaktmodellen ist die Lage anders.
5. **Kleiderhaken**: 35 206 PCG-Iterationen (≈ 246 je Runde bei 10⁻⁸; Konditionierung durch die „starre“ Stange E×1000),
   davon 36 % nach Bilanz-Verschärfung; V-Zyklus 848 s. Dazu 74 s Vorbereitung + Kontaktgeometrie.
6. **Fenster**: jede Kontakt-Runde erzeugt eine eigene Zeile der Zeitbilanz und erzwingt ein Neuzeichnen
   (`SolveProgress.stage` → `_pump(force=True)`, die PCG-Iterationen sind auf 5 Bilder/s begrenzt). P18 reibungsfrei:
   5 530 Zeilen. Ohne Bildschirm nicht getrennt messbar (steckt im nicht zugeordneten Rest), am Bildschirm eher teurer.

**Ansatzpunkte, geordnet nach erwartetem Nutzen** (Schätzung aus der Zerlegung, Umsetzung und Messung in Phase B; Bedingung:
Sollgrößen < 0,1 % Abweichung, gleiche Eingabe = gleiches Ergebnis wie nach OP1, GPU-Speicher nicht höher):

| Nr. | Maßnahme | betroffen | erwarteter Nutzen |
|---|---|---|---|
| M1 | Kräftebilanz nicht verschärfen, wenn kaum Kraft übertragen wird (Maßstab F_ref ≈ 0 bzw. Rest an der Rundungsgrenze), Pendeln bei 0 N beheben | P18 reibungsfrei | 822 → ~60–90 s (**−90 %**) |
| M2 | Bilanz-Verschärfung nur in der abschließenden vollen Runde je Teilschritt, Zwischenrunden mit der normalen Toleranz | Kleiderhaken, P18 Reibung | Kleiderhaken bis −30 % (12 566 von 35 206 It.), P18 −10…15 % |
| M3 | Kräftebilanz auf der GPU (Summen je Bauteil per Kernel, nur 6 Zahlen je Bauteil zur CPU) | alle Kontaktfälle | K4 −8…10 %, P18 Reibung −12…15 % |
| M4 | Spektrum beim Kontaktwechsel nicht auf allen Ebenen neu schätzen (Schätzung weiterverwenden, nur bei großer Änderung neu, warm gestartetes Lanczos mit wenigen Schritten) | alle Kontaktfälle | P18 Reibung −15…20 %, K4 −5 % |
| M5 | Feste Kosten je PCG-Aufruf und Kernelstarts senken (rechte Seite auf der GPU halten, Kernel zusammenfassen, CUDA-Graph für den V-Zyklus bei kleinen Modellen erneut prüfen) | P18, LS8G (kleine Modelle, viele Aufrufe) | P18 −5…15 % (unsicher) |
| M6 | Kontakt-Neusuche nur bei Bewegung über einer Schwelle | P18 (großes Gleiten) | P18 Reibung −5…9 % |
| M7 | Fenster: Kontakt-Runden in der Zeitbilanz bündeln und auf 5 Bilder/s begrenzen | alle Kontaktfälle, am Bildschirm | wenige s; am Bildschirm messen |
| M8 | Kleiderhaken: PCG-Iterationen je Runde (Vorkonditionierer bei Steifigkeitssprung „starr“), Vorbereitung + Kontaktgeometrie 74 s | Fälle mit „starr“ | groß, aber Forschungsaufwand – nach M1–M7 |

Erwartung Phase B: P18 mit Reibung (M2–M6) ≈ −30…40 %, P18 reibungsfrei (M1) ≈ −90 %, K4 (M3, M4) ≈ −15 %, Kleiderhaken
(M2, M4) ≈ −30 %. Belege: [33](33_entscheidungen_messwerte.md) „SP1“.

### 5.15 SP1 Phase B – umgesetzt, Messung nachher (07.11.2026)

**Einzelmessung je Maßnahme** (P18 Rapid mit Reibung, 1 Lastschritt, mit Zeitnehmer; Ergebnis R_z):

| Schritt | Lösen | R_z | Teil vorher → nachher |
|---|---|---|---|
| Ausgang (v5.3.0) | 87,9 s | 2,8342 N | – |
| M1 Fixpunkt der Kontaktiteration | 87,9 s | 2,8342 N (gleich) | wirkt nur reibungsfrei: **821,8 → 46,8 s** |
| M3 Kräftebilanz auf der GPU | 75,7 s | 2,8342 N (Iterationen gleich) | Bilanz 14,0 → 2,1 s |
| M4a Spektrum nach Kontaktwechsel mit 10 statt 20 Lanczos-Schritten, Startvektor nicht neu erzeugt | 64,9 s | 2,8352 N (+0,035 %) | Lanczos 19,2 → 9,0 s, PCG-It. 727 → 712 |
| M4b Gewichte der groben Kontaktpaare per Stapel-Matrixprodukt statt einsum | 59,2 s | 2,8352 N (bitgleich) | Kontaktzeilen setzen 10,0 → 3,8 s |
| M4c Inverse der gröbsten Ebene aus potrf/potri statt inv(L) + Produkt | 56,2 s | 2,8352 N | gröbste Ebene 7,5 → 5,0 s |
| **Verworfen:** Paarstruktur bei gleichen Kontaktzeilen wiederverwenden | ±0,6 s | bitgleich | nicht der teure Teil – entfernt |
| **Verworfen:** gröbste Ebene `np.add.at` statt Schleife | ±0 | bitgleich | Schleife war nicht teuer – entfernt |

**Vorher/nachher alle Fälle** (je ein Lauf, mit Zeitnehmer; P18 Reibung zusätzlich ohne):

| Fall | vorher | nachher | Änderung | Ergebnis |
|---|---|---|---|---|
| P18 Reibung, 1 Schritt, **ohne Zeitnehmer** | 75,8 s | **47,7 s** (test_sp1: 47,3 s) | **−37 %** | R_z 2,8342 → 2,8352 N (+0,035 %), R_x/R_z 0,196 |
| P18 Reibung, 1 Schritt | 89,7 s | 57,3 s | −36 % | |
| P18 Reibung, 4 Schritte | 89,7 s | 56,6 s | −37 % | R_z 2,8358 → 2,8367 N; 1 = 4 Schritte 0,05 % |
| P18 reibungsfrei, 1 Schritt | 821,8 s | **32,4 s** (test_sp1 ohne: 26,8 s) | **−96 %** | 2,8210 → 2,8039 N (vorher durch 33 Halbierungen verfälscht; 4 Schritte vorher 2,8031) |
| P18 reibungsfrei, 4 Schritte | 827,1 s | 34,0 s | −96 % | 2,8031 → 2,8045 N; 1 = 4 Schritte 0,02 % |
| K4 | 72,5 s | 64,3 s | −11 % | Normalkraft 18 121,7 N gleich, 93 PCG-It. gleich |
| LS8G | 23,7 s | 21,8 s | −8 % | Kräfte gleich |
| Referenzhalterung (ohne Kontakt) | 18,9 s | 18,7 s | ±0 | |
| Kleiderhaken | 1 267,7 s | 1 205,2 s | −5 % | \|R\| 5,49 N gleich (R_x −1,5741 → −1,5763) |

**GPU-Speicher** (K4, Höchststand des warp-Speicherpools): 4 428,6 MiB vorher (Stand d1a876f im selben Messskript) und nachher,
nvidia-smi 4 577 MiB beide. Zwischenstand mit Startvektor und Bauteilfeld auf der GPU war +3,3 MiB Pool / +64 MiB nvidia-smi
(Blockgröße des Pools) – beides entfernt: Startvektor im Arbeitsspeicher, Bauteil eines Knotens aus den Bereichsgrenzen.

**Nicht umgesetzt:** M2 (Bilanz-Verschärfung nur in der Schlussrunde – greift in die OP1-Korrektheit bei „starr“ ein, jeder
Versuch am Kleiderhaken 20 min; Kleiderhaken bleibt PCG-gebunden: 34 576 It., V-Zyklus ~1 000 s, offen mit M8), M5 (CUDA-Graph,
Kernelstarts; Strukturen wechseln je Kontaktrunde), M6 (Neusuche nur bei Bewegung – Teilschritte sind ≤ 1 Voxel, Bewegung
also immer da; 5 s), M7 (Fenster: ohne Bildschirm gemessen 0,7 s für 224 Tabellenzeilen und 712 Iterationsmeldungen; nach M1
auch reibungsfrei nur noch ~150 Zeilen – am Bildschirm nicht gemessen).
Prüfung: `tests/test_sp1.py` (12 schnell + 6 mit `--voll`), Doku 33 „SP1“ Phase B.

### 5.16 RK2 – Summen in fester Reihenfolge (v5.3.58, 13.11.2026)

**Ziel:** gleiche Eingabe – bitgleiches Ergebnis. Bis v5.3.57 addierten Element-, Zeilen-, Paar- und Restriktionskerne mit
`wp.atomic_add`; die Reihenfolge (GPU-Ablaufplanung) streute die letzten Stellen (Balken 0,58 Mio. Knoten Δu 3,5e-7), Kontakt und
Abbruchgrenzen machten daraus verschiedene Ergebnisse (P18 starr R_x 0,6633/0,6725 N, test_bc_arten 10/11 Iterationen).
**Lösung:** `src/physics/sammeln.py` – je Zielknoten ein Faden, der seine Beiträge in aufsteigender Reihenfolge der Quellen sammelt
(Sammelplan CSR, einmal je Struktur). Verworfen: Warp `DeterministicMode.RUN_TO_RUN` (×3 Rechenzeit), 8 Farbgruppen (×3,4 je Produkt).

| Messung (Balken 200 × 10 × 10, Fest/Gleitend/Druck/Kraft, 0,58 Mio. Knoten, je 3 Läufe) | v5.3.57 | v5.3.58 |
|---|---|---|
| Gesamt (Lösen) | 2,84 s | 3,2–3,3 s (+13 %) |
| Solver-Setup (Lager, Multigrid, Sammelpläne) | 0,58 s | 0,74 s |
| PCG (18 Iterationen) | 0,30 s | 0,46 s |
| Multigrid-Produkt (GPU, 656 Aufrufe) | 269 ms | 384 ms |
| Element-Produkt float64 (21 Aufrufe) | 102 ms | 127 ms |
| Lauf-zu-Lauf-Abweichung Δu | 1,5e-7 … 3,5e-7 | 0 (bitgleich) |

Kontaktfälle (P18 über test_sp1 --voll): Reibung 1 Schritt 65,5 s (SP1: 47,7–57,3 s; Messung ohne Zeitnehmer, Nebenlast nicht
ausgeschlossen), reibungsfrei 35,2 s (SP1 32,4 s). Sammelplan bauen: 0,035 s (0,54 Mio. Elemente), 0,2 s (2,9 Mio.).
Entscheid: Zeitvorgaben zählen nur bei Überschreitung um Faktoren – die +13 % bleiben.
