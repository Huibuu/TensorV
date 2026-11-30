# 21 – Solver (`src/physics/solver.py`, `WarpSolver`)

[← Hauptdokument](00_INDEX.md)

Linear-elastische Statik auf dem Voxelnetz: 8-Knoten-Hexaeder mit inkompatiblen Moden (ab v3.3.0, kondensiert,
weiterhin 24×24), Randzellen per Finite-Cell-Prinzip („Cut-Cells“), exakte Zwangsbedingungen über Knoten-Projektoren,
matrixfreies PCG auf der GPU mit geometrischem Multigrid ([22](22_multigrid.md)), konsistente Flächenlasten,
Spannungsrückgewinnung per L2-Projektion im Inneren und Patch-Rückgewinnung mit Randbedingung an der Oberfläche.
Genauigkeit und Messungen: [26](26_elementgenauigkeit_locking.md), [28](28_genauigkeit_ausbau.md).

Import von `solver.py` ruft `wp.init()` auf (Modulebene).

## Aufruf

```python
solver = WarpSolver(voxel_mesh, bcs, material, pitch, use_cut_cells=True,
                    cad_mesh=[p["mesh"] for p in cad_parts], cad_parts_meshes=[p["mesh"] for p in cad_parts],
                    contacts=contacts, part_materials=[…je Bauteil oder None…], contact_meshes=[…fein…])
solver.progress = SolveProgress(...)   # optional
results = solver.solve()
```

* `voxel_mesh`: `pv.UnstructuredGrid` mit VTK_VOXEL-Zellen (aus `create_voxel_mesh`)
* `bcs`: Liste wie in [11](11_randbedingungen.md) (benötigt `type`, `art` oder `subtype`, `value`, `face_mesh`, `faces`, ggf. `part_idx`);
  die Lastart entscheidet ab v4.3.0 (A2) nur die Kennung `bc["art"]` (`WarpSolver._art`, s. u. „Lastart über die Kennung“)
* `material`: `{"E" [MPa], "nu", "rho" [g/cm³]}`
* `cad_mesh`: Liste der Bauteilnetze (alle Bauteile – wichtig für Baugruppen) für Cut-Cells und Normalenorientierung
* `cad_parts_meshes`: dieselbe Liste, für die Schraubenvorspannung (Zellen im Schraubenbauteil)

### `__init__`
`h = get_voxel_spacing(voxel_mesh)` (tatsächliche Kanten hx, hy, hz), `L = max(h)` (nur Suchtoleranzen),
`cell_volume = hx·hy·hz`; Hinweis, falls Quader statt Würfel. Element-Steifigkeit `Ke` (float64 auf GPU),
`C` und Zentrums-`B` (float32), `B_nodes` (float32, **ungenutzt**).

Baugruppe/Kontakt: Werkstoff je Bauteil (`mat_of_part`, `Ke_std_np` und `C_np` je Werkstoff, `elem_mat`/`node_mat`),
Randbedingungen nur auf Knoten ihres Bauteils (`_bc_parts`), Cut-Cells je Bauteil (`_cut_cells`), Kontaktschleife
(Augmented Lagrange) mit Schraubenvorspannung je Iteration, PCG mit Warmstart – siehe [25](25_kontakt.md#4-lösung-kontaktschleife-warpsolversolve).

## `solve()` – Ablauf

1. **Zellen** `(ne, 8)` aus `voxel_mesh.cells`, Spalten 2↔3 und 6↔7 getauscht (VTK_VOXEL → HEXA8, siehe [20](20_geometrie_import_voxelisierung.md))
2. **Cut-Cells** (Phase „Cut-Cells (Randzellen)“), wenn `use_cut_cells` und CAD vorhanden:
   * Randzellen = Zellen an der Oberfläche des Voxelnetzes (`extract_surface(pass_cellid=True)`) **plus** jede Zelle mit
     mindestens einem Eckknoten außerhalb der CAD-Geometrie (`points_inside_cad` auf alle Knoten)
   * `compute_cut_cell_matrices(E, nu, h, voxel_mesh, ids, cad_mesh)` → `Ke_custom` (je **Innen/Außen-Muster** eine Matrix),
     `pattern_idx` (Zelle → Matrix), `volume_fraction`, `inside_flags` (27 Bits)
   * `cell_to_custom_idx` (−1 = Standardmatrix), `cell_volume_fraction`, `cell_gp_mask` (27-Bit-Maske je Zelle, Standard alle Bits)
3. **Randbedingungen** (Phase „Randbedingungen“) → Kraftvektor `f`, Zwangsbedingungen `constr_C`, `constr_b`,
   Schraubenliste `bolts` (Details: [11](11_randbedingungen.md)); Temperaturänderungen je Bauteil werden gesammelt und
   nach der Schleife als Wärmelast `_waermelast` zu `f` addiert ([47](47_waermedehnung.md), ab v4.3.0 W1)
4. **Projektor** `P` je Knoten und Vorgabe `g` aus `constr_C`/`constr_b` (Eigenzerlegung, gesperrte Richtungen = Eigenwert
   > 1e-6·max, `g = C⁺b`); unbenutzte Knoten `P = 0`; in allen drei Richtungen gesperrte Knoten exakt `P = 0` (ab v5.3.44
   LG1, vorher Rundungsreste ~1e-16 bei Sperre über drei Einzelrichtungen); `node_active` = Knoten mit `P ≠ I` (ab Z2 nur über die gesperrten und verwaisten Knoten bestimmt, nicht über das dichte Feld); ohne Sperrung Warnung
5. **Vorkonditionierer** (Phase „Multigrid-Aufbau“): `GeometricMultigrid(cells, node_ijk, Ke_std, Ke_custom, cell_to_custom_idx, P, node_active)`;
   bei Fehler Rückfall auf Jacobi mit Projektion (`compute_diag_kernel` + `jacobi_proj_kernel`)
6. **PCG** (`run_pcg`, Phase „Solver (PCG)“): löst `P K P y = P (f − K g)`, `u = y + g`
   * float64-Vektoren; Vorkonditionierer float32 (Umwandlungskernel)
   * Abbruch: relatives Residuum `‖r‖/‖r₀‖ < 1e-6` (mit Multigrid) bzw. `1e-4` (Jacobi); max. 5 000 bzw. 30 000 Iterationen
   * `pᵀKp ≤ 0` oder NaN → Abbruch „PCG-Zusammenbruch“ (meist fehlende Lagerung)
   * ab v4.2.5 (N10): α, β, pᵀKp, rᵀz bleiben auf der GPU (`pcg_alpha_kernel`, `pcg_beta_kernel`, `vec_axpy_dev_kernel`);
     eine Synchronisation je Iteration (rᵀr) statt drei; bei Zusammenbruch ist α = 0 (x, r unverändert)
   * ab v4.2.5 (S4): mit `setup_cache` (Lastfall-Schleife, Topologie) werden Lagerzeilen, Flächendreiecke, Gitterindizes,
     Feld-Mapper und die Multigrid-Hierarchie wiederverwendet – siehe [44](44_augmented_lagrange_geschwindigkeit.md) § 8.3
   * jede Iteration an `progress.iteration(...)`; Last = 0 → sofort konvergiert
7. **Schraubenvorspannung**: zusätzliche PCG-Läufe je Schraube und Skalierung auf die Sollkraft ([11](11_randbedingungen.md))
   – nur für die Schrauben, die im laufenden Lastschritt angezogen werden (`bolt_ctrl`); früher angezogene sind
   eingefroren (Skalierung fest, `scale·f_pre` als Last, kein eigener PCG)
   * **Lastschritte** (ab v4.3.1, L2a, [48](48_lastschritte.md) § 6): Schritte k = 1…N laufen in **einer** Rechnung
     nacheinander (`for k_s in range(1, n_schritte + 1)`): Last des Schritts `f_k = Σ Faktor·f_i` aus den beim Abbilden
     je Last getrennt abgelegten Beiträgen (`schritt_lasten`, `_schritt_last`), Vorgabe `g_k` ebenso, Wärmelast je
     Schritt (`th_schritte`); Kontaktzustand, Warmstarts und Multigrid-Kontaktfedern werden übernommen, `cm.reset()`
     nur vor Schritt 1; am Schrittende `cm.schritt_abschliessen()` (Reibungsgeschichte). Ergebnis je Schritt in
     `schritt_daten`, Spannungen danach je Schritt (Phase 2). N = 1 rechnet wie ohne Schritte.
8. **Spannungen** (Phase „Spannungen und Dehnungen“):
   * Zellwerte: `compute_stresses_kernel` mit der Zentrums-B-Matrix (ε = B u + G̃ α, σ = C ε; in der Zellmitte ist
     G = 0, in Cut-Cells bleibt −Ḡ α)
   * Knotenwerte: `l2_recovery_kernel` + `l2_normalize_kernel` (siehe unten), danach für die Randschicht (Knoten an
     Cut-Cells und an der Oberfläche des Voxelnetzes) `boundary_spr_kernel`
   * Vorspannung zu den Spannungen der Schraubenzellen/-knoten addieren
   * Wärmedehnung (ab v4.3.0, W1): σ = C(ε − ε0) in allen Spannungspfaden – Zell- und Knotenwerte −s je Bauteil,
     Randschicht über die verschobene Normalspannung `sp + s`, Lagerreaktions-Spannung mit `e0_node`, Knotenkräfte
     `K_elem u − f_th`; Liste der Pfade in [47](47_waermedehnung.md)
   * Von-Mises, Worst Principal und Hauptwerte der Zell- und Knotenwerte in einem GPU-Durchgang (`compute_invariants`,
     `tensor_invariants_kernel`, ab v4.2.29 Z2; dieselben Formeln und derselbe `wp.eig3`-Aufruf wie `compute_von_mises`,
     `compute_principals`, `compute_principal_values`, Von Mises bis auf Float32-Rundung ≤ 1,2e-7 gleich), GDH (`compute_gdh`)
   * Lastunabhängige Teile der Randschicht-Rückgewinnung (Randknoten, Zellschlüssel samt GPU-Feldern, nächster
     Oberflächenpunkt und Normale je Randknoten in `_surface_conditions`) liegen im Zwischenspeicher der Rechnung
     (`scache["surf"]`, `scache["sc"]`; Zwischenspeicher allgemein Doku 44 § 8.3, Messung Doku 27 § 5.7) und werden bei weiteren Rechnungen am selben Netz nur neu
     eingesetzt (Druckwerte, Kontaktzustand)
9. Ausgabe-Dict

## Ausgabe

| Schlüssel | Form | Einheit | Inhalt |
|---|---|---|---|
| `displacements` | (n_knoten, 3) | mm | Verschiebung |
| `stress_vm`, `stress_wp` | (n_zellen,) | MPa | Zellwerte (Zentrum) |
| `strain_vm`, `strain_wp` | (n_zellen,) | % | Zellwerte |
| `stress_xx/yy/zz` | (n_zellen,) | MPa | Zellwerte |
| `nodal_stress_vm`, `nodal_stress_wp` | (n_knoten,) | MPa | Knotenwerte |
| `nodal_stress_xx/yy/zz/xy/yz/xz` | (n_knoten,) | MPa | Spannungstensor |
| `nodal_stress_p1/p2/p3` | (n_knoten,) | MPa | Hauptspannungen, absteigend |
| `nodal_stress_gdh` | (n_knoten,) | MPa | Vergleichsspannung GDH |
| `nodal_strain_vm`, `nodal_strain_wp` | (n_knoten,) | % | |
| `nodal_strain_xx/yy/zz` | (n_knoten,) | % | Normaldehnungen |
| `nodal_strain_xy/yz/xz` | (n_knoten,) | % | technische Gleitung γ |
| `nodal_strain_p1/p2/p3` | (n_knoten,) | % | Hauptdehnungen |
| `nodal_counts` | (n_knoten,) | – | Anzahl angrenzender Zellen |
| `cell_volume_fraction` | (n_zellen,) | – | gefüllter Anteil (1 = voll) |
| `bolt_forces` | list | N | erreichte Schraubenkräfte (je Schritt: kraftgesteuert = Sollkraft, eingefroren aus der Steifigkeit) |
| `schritt`, `schritte` | int, list | – | Lastschritte ([48](48_lastschritte.md)): Nummer dieses Schritts (= N im Hauptergebnis) und Ergebnisse der Schritte 1…N−1 (gleiche Schlüssel); N = 1: `schritte` leer |
| `temperature` | dict | K, 1/K, MPa | Wärmedehnung je Bauteil `{p: {dT, alpha, s}}`, leer ohne ΔT ([47](47_waermedehnung.md)) |
| `converged`, `iterations`, `relative_residual` | | | Konvergenzinfo (mit Kontakt: Summe aller PCG-Iterationen des Schritts; `converged` im Hauptergebnis nur, wenn alle Schritte konvergiert sind) |
| `node_part` | (n_knoten,) | – | Bauteil je Knoten |
| `contact` | dict | | nur mit Kontakt: Punkte, Druck, Schub, Spalt, Status, `summary` je Kontakt ([25](25_kontakt.md#7-ergebnisse)) |
| `nodal_contact_pressure/shear/gap` | (n_knoten,) | MPa/mm | Kontaktgrößen als Knotenfeld |

Knotenwerte an Knoten außerhalb des Materials (Ecken teilgefüllter Randzellen) sind extrapoliert/geglättet; die Anzeige
wertet sie über die Ansatzfunktionen an Punkten **auf** der CAD-Oberfläche aus ([23](23_feldabbildung.md)).

## Element und Cut-Cells

### `get_hexahedron_stiffness(E, nu, L, incompatible=None)`

> Genauigkeit bei Biegung dünner Wände und großem ν (Locking): [26](26_elementgenauigkeit_locking.md).

24×24-Matrix, 2×2×2-Gauß-Integration. `L` = Skalar oder (hx, hy, hz); Jacobi-Matrix diagonal (`invJ = 2/h`,
`detJ = hx·hy·hz/8`).

**Inkompatible Moden (ab v3.3.0, seit v3.6.1 immer an)**: `incompatible_standard(E, nu, L)` ergänzt
9 elementinterne Moden φ = (1−ξ², 1−η², 1−ζ²) je Verschiebungsrichtung (Wilson/Taylor) und kondensiert sie statisch:
`K = K_cc − K_ci K_ii⁻¹ K_ic`, Rückrechnung `α = R u_e` mit `R = −K_ii⁻¹ K_ic` (9×24). Hilfen `_B_matrix`, `_G_matrix`
(Reihenfolge `α[3·m + d]`, Mode m, Richtung d). Matrix symmetrisch, genau 6 Starrkörpermoden, Patch-Test erfüllt
(lineares Feld → α = 0). Biegesteifigkeit eines Elements 63 % des klassischen HEXA8 – kein Schub- und kein
Volumen-Locking. Solver, Multigrid und Kontakt bleiben unverändert (gleiche Matrixgröße). `incompatible=False` liefert
das klassische HEXA8 (alte Ergebnisse reproduzieren).

### `compute_cut_cell_matrices(E, nu, L, voxel_mesh, boundary_cell_ids, cad_mesh, n_sub=3)`
1. 27 Gauß-Punkte (3×3×3, Gewichte 5/9, 8/9) je Randzelle, Innen/Außen per GPU (`check_inside_kernel`, Maske für Spannungen).
   **Ab v4.2.11 Füllanteil je Punkt** statt 0/1: Anteil des Teilquaders (Intervalle [−1, −4/9], [−4/9, 4/9], [4/9, 1]) auf der
   Materialseite, Ebene durch den nächsten Flächenpunkt (`signed_distance_kernel`), linear über `CUT_RAMP` = 0,5 × halbe Ausdehnung
   des Quaders entlang der Normalen, gerundet auf Viertel (`CUT_LEVELS` = 4). Muster = gerundete Anteile. Vorspannlast
   (`cut_frac`) und Volumenanteil mit denselben Anteilen. Grund und Messreihe: [25](25_kontakt.md) § 16, [33](33_entscheidungen_messwerte.md) Paket G3
2. (`n_sub > 3`: Mittelpunktregel auf n_sub³ Unterzellen – aktuell nicht genutzt)
3. `K_int[g] = Bᵍᵀ C Bᵍ · detJ · w_g` je Integrationspunkt einmal vorberechnet
4. **Deduplizierung**: Die Matrix einer Randzelle hängt nur von ihrem Füllmuster ab → Musterschlüssel (27 Stufen als Ziffern
   zur Basis 5, `cc_key_kernel`), `np.unique` → je Muster `Ke = Σ_g f_g · K_int[g]`. Bei realen Bauteilen teilen sich
   Tausende Zellen dasselbe Muster (spart GB und Bandbreite). **Ab v4.2.29 (Z3) auf der GPU** (`src/physics/cut_cells_gpu.py`):
   Zellmittelpunkt, Prüfpunkte, Innen/Außen, Füllstufen und Schlüssel in `cell_levels` (3 Kernel über Zellen × 27 Punkte),
   die Matrizen je Muster (Ke, R, Ḡ) in `pattern_matrices` (float64, 5 Kernel); GPU-Netzabfrage unverändert.
   Muster, Füllanteile, Innen/Außen bitgleich zum früheren numpy-Weg; Ke relativ 6e-16, Ḡ 4e-16, R durch Kii⁻¹ bis 1e-10
   (Konditionszahl ≤ 1e6, `tests/test_cut_cells_gpu.py`)
5. Inkompatible Moden je Muster kondensieren, mit **Taylor-Korrektur über den Materialanteil**:
   `G̃ = G − Ḡ`, `Ḡ` = Mittel von G über die Integrationspunkte im Material → konstante Dehnungen auch in
   teilgefüllten Zellen exakt. Alle Summen sind linear in den Innen/Außen-Bits (`A_BG`, `A_GG`, `S_B`, `S_G` je
   Integrationspunkt vorberechnet), `K_ii += 1e-6 · K_ii,voll` gegen Singularität fast leerer Zellen. Rückgabe zusätzlich
   `R_custom` (9×24) und `Gbar_custom` (6×9) je Muster
6. Stabilisierung `Ke += 1e-4 · K_std` (FCM-α; 1e-2…1e-4 ohne Einfluss auf die Spannungen getestet)
7. Volumenanteil `Σ Anteil·w / 8`

### Momentenanpassung der Randzellen (v3.5.0–v4.2.6 Option, **entfernt in v4.2.7**, [31](31_ausbauplan_genauigkeit.md) Maßnahme 3.3)
Die Option `CUT_MOMENTS` gab jedem der 27 Gauß-Punkte einer Randzelle das Gewicht ∫_Material L_g dV (aus 216 Unterproben,
gestuft auf 1/64) statt der Ja/Nein-Probe; ab v3.6.1 behielten Kantenzellen (Normalen streuen > 25°) die Ja/Nein-Proben.
Nachmessung Paket G1 (16.10.2026, 14 Fälle, gleicher Stand ohne/mit): an glatten Flächen besser (C2 σθ innen −1,07 →
−0,50 %, T04 −1,74 → −0,65 %, H2 innen max −2,29 → −1,62 %, H5 innen max +7,09 → −4,44 %), aber schlechter an Kerben
und einzelnen Punkten (Lochplatte im Physiktest 31,08 → 31,56 MPa; T03 σθ außen −0,77 → −3,84 %; T09 σθ −2,63 →
−3,62 %; K1 −0,22 → +0,57 %), und die Schraubenvorspannung im Physiktest rechnete falsch (u_z −0,038 → +3,78 mm).
Mittel |Abweichung| über 46 Messgrößen 1,79 → 1,68 %, Fehlschläge 5 → 6. Die Überschätzung an der Kerbe hängt nicht
an der Symmetrieebene (Halbmodell, Scheitel im Inneren: 30,74 → 31,27 MPa). Kerbe (Loch) und Bohrung (Rohr innen) sind
beide glatt und konkav – eine Wahl je Zelle nach der Geometrie kann sie nicht trennen. Nach der Regel „eine
Solvervariante“ wurden Schalter und Code entfernt (`_moment_ratios`, `_edge_cells`, `MOMENT_*`); Randzellen haben
genau eine Integration (bis v4.2.10 27 Ja/Nein-Proben, ab v4.2.11 gerundeter Füllanteil je Teilquader – siehe oben). Messwerte: [33](33_entscheidungen_messwerte.md).

### Innen/Außen-Test
`check_inside_kernel(mesh, points, is_inside)`: `wp.mesh_query_point_sign_winding_number` (generalisierte Windungszahl)
statt Vorzeichen der nächsten Normale (scheiterte an dünnen Platten mit spitzen Dreiecken).
Hilfen: `_merged_cad_surface` (Baugruppe → eine Oberfläche), `points_inside_cad(cad_mesh, points)`.
`closest_distance_kernel` + `points_distance_to_mesh(surface, points)`: ungerichteter Abstand (BC-Knotensuche).

### `get_voxel_spacing(voxel_mesh)`
Echte Kanten (hx, hy, hz): Median der Zellausdehnung (Stichprobe) → Gesamtausdehnung / Anzahl Schichten (mittelt
float32-Rauschen heraus). Unterschiedliche Zellgrößen → `RuntimeError` (nur reguläre Gitter unterstützt).

## Spannungsrückgewinnung

### `l2_recovery_kernel` + `l2_normalize_kernel` (lumped L2-Projektion)
`ε_i = Σ_e Σ_g N_i(g)·w_g·ε(g) / Σ_e Σ_g N_i(g)·w_g`, **nur über Integrationspunkte im Material** (`cell_gp_mask`).
Ersetzt die frühere Extrapolation zu den Voxelecken (Knoten an Treppenstufen bekamen Werte aus fast leeren Randvoxeln → künstliche Kerbspitzen).
Daten: `get_gauss27_data(h)` → B (27,6,24), N (27,8), W (27) in derselben Reihenfolge wie die Cut-Cell-Bits.

### `boundary_spr_kernel` (Randschicht, ab v3.3.0)
Randschicht = Knoten an Cut-Cells und an der Oberfläche des Voxelnetzes (Knoten mit weniger als 8 Zellen).

1. **Patch-Rückgewinnung (SPR)**: je Randknoten eine Ausgleichsfunktion (10 Terme: 1, x, y, z, x², y², z², xy, yz, xz;
   Koordinaten in Voxeln relativ zum Knoten) je Dehnungskomponente **direkt durch die Integrationspunkte im Material**
   (27 je Zelle, `cell_gp_mask`) der 4×4×4 Zellen um den Knoten (`SPR_RADIUS = 2`), Dehnung dort `B u + G̃ α`.
   Die Integrationspunkte reichen bis 0,11 Voxel an die Oberfläche → kurze Extrapolation.
   Abgestimmt (K2-Statistik über 3000 Oberflächenpunkte, T02, T03, C1, C2, K1): Punkte aus geschnittenen Zellen mit
   Gewicht `SPR_CUT_WEIGHT = 0,1` (Dehnungen dort gitterabhängig verrauscht), quadratische Terme mit
   `SPR_QUAD_RIDGE = 1,0·M₀₀` gedämpft (stabile, fast lineare Extrapolation), keine Abstandsgewichtung
   (in v3.6.1 entfernt). Cholesky mit Untergrenze; < 10 Stützpunkte → L2-Wert bleibt.
2. **Randbedingung an der Oberfläche** (`surf_mode = 1`): am nächsten Punkt einer Fläche mit bekanntem Spannungsvektor
   gilt σ_nn = −p (Druckfläche) bzw. 0 (freie Fläche) und σ_nt = 0. Die tangentialen Dehnungen (gut bestimmt) bleiben,
   Normaldehnung und Schub zur Normalen werden aus dem Werkstoffgesetz gesetzt
   (`ε_nn = (σ_nn − λ(ε₁₁ + ε₂₂)) / (λ + 2μ)`, `ε_nt = 0`). Die Korrektur wird am Oberflächenpunkt bestimmt und als
   Verschiebung der ganzen Ausgleichsfunktion übernommen (der Gradient bleibt).

`_surface_conditions(bnodes, node_part, pts64)` liefert je Randknoten den nächsten Oberflächenpunkt (relativ, in
Voxeln), die Außennormale (Probe beidseits, `points_inside_cad`) und σ_nn. Gesucht wird nur auf Flächen mit bekannter
Randbedingung: Dreiecke des Bauteilnetzes auf Lager-, Verschiebungs-, Kraft- oder Schraubenflächen (Abstand zur
BC-Fläche < 0,25 Voxel) und an Kontaktzonen (< 0,5 Voxel zu einem anderen Bauteil) werden ausgelassen. Ab v3.7.1 gilt an Kontaktflächen der **Zustand der Kontaktlösung** (`contact=cm`, `_contact_surface_points`): geschlossen ohne Schub σ·n = −p·n, offen frei, mit Schub keine Bedingung ([25](25_kontakt.md) § 14) – so bekommt
ein Knoten an der Kante zwischen Druckfläche und Symmetrieebene die Bedingung der Druckfläche. Suchradius 1,5 Voxel
(`closest_surface_point_kernel`, `wp.mesh_query_point_no_sign`). Ohne CAD-Oberfläche nur Schritt 1.

Ersetzt `boundary_extrapolation_kernel` (bis v3.2: Ausgleichsfunktion durch die inneren **Knoten** ±3 Voxel; unter
ebenen Flächen nur 2 Stützebenen, Extrapolation über 2 Voxel → Oberflächenspannung in Biegung 1–4 % zu niedrig,
Normalspannung an Druckflächen 9–13 % zu klein, an gekrümmten Flächen beim Verfeinern sogar schlechter).

**Gleichgewicht im Patch geprüft und verworfen (v4.2.7, Paket G1):** div(C ε) + f = 0 als Nebenbedingung der
Ausgleichsrechnung (alle 6 Komponenten gekoppelt, Lagrange-Multiplikatoren, Schwerkraft als f), einmal nur am Knoten
(3 Gleichungen), einmal linear im Patch (12 Gleichungen). 19 Fälle: Mittel |Abweichung| 1,416 → 1,457 % bzw.
1,469 %, H3 −12,9 → −14,7 bzw. −15,4 %, Zylinderlager-Rohr im Physiktest −2,45 → −3,76 bzw. −4,02 % (neu rot);
besser nur K1, T09 innen, C2. Die Restfehler stecken in der Lösung der Randzellen, nicht im fehlenden Gleichgewicht
der Ausgleichsfunktion. Code entfernt ([33](33_entscheidungen_messwerte.md)).

### `stress_error_kernel` – Fehlerschätzer (ab v3.5.0, [31](31_ausbauplan_genauigkeit.md) Maßnahme 1.5)
Zienkiewicz-Zhu: an jedem Integrationspunkt im Material die Differenz zwischen geglätteter Spannung (Knotenwerte nach
L2 und Patch-Rückgewinnung, mit den Ansatzfunktionen interpoliert) und roher Elementspannung `C (B u + G̃ α)`; der
Von-Mises-Betrag der Differenz wird quadratisch, gewichtet mit Ansatzfunktion × Gauß-Gewicht (geschnittene Zellen ×
`SPR_CUT_WEIGHT`), auf die Knoten verteilt. Ausgabe `nodal_stress_err` = √(gewichtetes Mittel) in MPa und
`nodal_stress_err_rel` in % der örtlichen Von-Mises-Spannung (Untergrenze 5 % der größten).

Gemessen (tatsächlicher Fehler → Schätzer): H3 kleines Loch 12,9 → 14,4 %; Kragbalken 0,01 → 0,5 %; T03 0,2–1,1 →
2,4–3,9 %; K1 0,2 → 3,9 %; Dünnwandrohr H5 ⌀ 2,5 → ⌀ 10–11 %; Einspannung H4 ⌀ 3,5 → ⌀ 52 %. Er zeigt die kritischen
Stellen richtig an und liegt auf der sicheren Seite (überschätzt an Randzellen und Lagern um das 3- bis 15-Fache) –
ein **Hinweis**, wo Werte unsicher sind, keine exakte Fehlerangabe.

**Grenze (Prüfung v3.7.1, [32](32_warnungen.md) § 9):** Am Spannungsmaximum zeigt der Schätzer in fast allen
Validierungsfällen 10–71 %, auch dort, wo das Ergebnis auf etwa 1 % stimmt (T03 41 %, T04 51 %, C2 41 %). Echte und
scheinbare Fehler sind nicht zu trennen (H3 echt 15 % – T09 scheinbar 15 %). Ursache: Er misst den Unterschied zwischen
geglätteter und roher Spannung, und der ist an Oberflächen mit Randzellen und an Lagern groß, auch wenn die geglättete
Spannung stimmt. Deshalb: kein Hinweis und keine Schraffur daraus (beide verworfen), das Ergebnisfeld bleibt, aber die
App zeigt bei seiner Auswahl eine deutliche Warnung (ab v3.8.0, Vorgabe Nutzer). Genauigkeit stattdessen mit einem
feineren Netz prüfen (die Validierungs-Suite tut das automatisch, [30](30_validierung_tests.md)).

### Spannungen aus float64-Verschiebungen relativ zu Knoten 0 (ab v3.9.0, Roadmap A1)
Der PCG rechnet in float64. Bis v3.8.0 wurde die Verschiebung vor den Spannungs-Kerneln (`compute_stresses_kernel`,
`l2_recovery_kernel`, `boundary_spr_kernel`, `stress_error_kernel`) als Ganzes auf float32 gekürzt (`x_gpu_f32`).
float32 hat ~7 Stellen: bei 100 mm Starrkörperverschiebung bleibt von der Differenz benachbarter Knoten nur
~6·10⁻⁶ mm übrig, die Dehnung ist dann um ~3·10⁻⁶ falsch (Stahl ≈ 0,6 MPa). Jetzt lesen die Kernel `x` in float64 und
bilden je Element zuerst `u_n − u_0` (Knoten 0 des Elements), erst diese kleine Differenz wird auf float32 gekürzt.
Die Dehnung ist translationsunabhängig (B·1 = 0), die Zusatzmoden auch (α = −K_aa⁻¹ K_au u, K_au·Translation = 0).
Kein zusätzlicher Speicher (die float32-Kopie entfällt), Rechenzeit der Spannungsphase unverändert.

### Starrkörperanteil vorgegebener Verschiebungen (ab v3.9.0)
Vorgegebene Verschiebungen werden über u = g + y gelöst, g sitzt nur auf den gesperrten Knoten. Haben alle Vorgaben
einen gemeinsamen Anteil t (Beispiel: beide Enden eines Stabs um 100 mm verschoben), springt g über eine Voxelschicht
von t auf 0: K g ist riesig, und das Abbruchkriterium ‖r‖ < tol·‖P(f − K g)‖ lässt in der eigentlichen Verformung nur
~10⁻³ Genauigkeit übrig. Abhilfe: t (Ausgleich über alle gesperrten Richtungen, (Σ P_c) t = Σ g) auf **alle** Knoten
legen, an den gesperrten Richtungen weiter genau g. Das ist mathematisch dieselbe Aufgabe (K t = 0 bis auf Federn, die
exakt mitgerechnet werden). Das Programm wählt automatisch die Variante mit der kleineren rechten Seite
‖P(f − K g)‖ (zwei Matrix-Vektor-Produkte, < 0,1 s) und meldet es in der Konsole
(„Starrkörperanteil … auf alle Knoten gelegt“). Kein Schalter.

Gemessen (Stab 60 × 10 × 10 mm, 2 mm Voxel, Ende um (0,01; −0,02; 0) mm verschoben; Test „Starrkörperverschiebung
100 mm“ in `tests/test_solver_physics.py`: dasselbe zusätzlich um 100 mm in x, y, z verschoben):

| Stand | rechte Seite | max. Abweichung der Spannungen gegenüber unverschoben (σ_max 63,2 MPa) |
|---|---|---|
| v3.8.0 (float32-Kürzung, g nur auf Lagern) | 3,98·10⁸ | Knoten 0,71 MPa, Zelle 1,49 MPa |
| nur A1 (float64 relativ) | 3,98·10⁸ | Knoten 0,41 MPa, Zelle 0,38 MPa (Rest = Lösungsgenauigkeit, Δu 2·10⁻⁵ mm) |
| A1 + Starrkörperanteil | 2,13·10⁴ | 6,5·10⁻⁵ MPa (Δu 3,6·10⁻¹¹ mm) |

Nebenwirkung: Auch ohne Verschiebung des Ganzen wird der Anteil genommen, wenn er die rechte Seite verkleinert (Kontakttests
„Verbund Zug“, „Spalt schließt“: 5,4·10⁴ → 3,8·10⁴); die Lösung ist dieselbe Aufgabe, Ergebnisse dort unverändert.

### Modell ohne Lagerung (ab v3.10.0)
Gibt es keine gesperrten Freiheitsgrade, keine Lager-Federzeilen und keine Stabilisierungsfedern, ist die Aufgabe nur
lösbar, wenn die Lasten im Gleichgewicht sind. Resultierende > 1e-6 · Σ|f| oder Moment (um den Schwerpunkt der Knoten)
> 1e-6 · Σ|f| · Diagonale → „FEHLER: Modell ohne Lagerung mit nicht ausgeglichenen Lasten“, Ergebnis „nicht
konvergiert“. Mit Randzellen „konvergierte“ der PCG sonst nach ~270 Iterationen, während die Verschiebung auf
3,5·10¹⁰ mm wuchs (ohne Randzellen brach er ab). Neue Ergebnisfelder: `applied_load`, `applied_moment` (Resultierende
und Moment der äußeren Lasten um den Ursprung), `nodal_forces` (K_elem·u je Knoten, für Schnittkräfte), `has_bolts`.

### PCG-Projektion der Suchrichtung (ab v3.5.0)
`precondition()` projiziert die Multigrid-Ausgabe zusätzlich in float64 auf das Bild von P (`project_nodes_kernel`).
Bei schrägen Gleitlagern (P nicht diagonal) lag sie sonst nicht exakt darin, p^T P K p war kein Energiemaß und der PCG
brach ab (Härtefall H4 schon in Iteration 1, auch in v3.2). Eine Projektion im Glätter (`Dinv = P·inv·P` in
`mg_pinv_blocks_kernel`) wurde getestet und verschlechterte H4 (keine Konvergenz) – verworfen.

### Entfernte Altlasten (v4.2.3)
`compute_nodal_stresses_kernel`, `average_and_compute_stress_kernel` (früheres Mitteln von Eckwerten) und
`get_hexahedron_B_nodes` sind entfernt. Die C-Matrix kommt überall aus `get_material_C_matrix`, die B-Matrix aus `_B_matrix`;
die Gauß-Stützstellen der 3-Punkt-Regel stehen exakt in `GP3`/`GW3` (√0,6, 5/9, 8/9).

### Randbedingungswerte und Modellwarnungen (ab v4.1.15)

* **Ungültige Werte** (`bc["value"]`, `remote_point`, `remote_moment`): kein Standardwert mehr; `WarpSolver._bc_float` /
  `_bc_vec3` werfen `ValueError` mit Art, Untertyp und Name der Randbedingung (auch NaN/inf, falsche Länge).
* **`results["model_warnings"]`**: Liste `{"level": "warnung"|"hinweis", "title", "text", "bc_key"}` (bc_key = `bc.get("key")`),
  je Randbedingung und Titel einmal. Gesammelt für: Last/Lager ignoriert (Fläche nicht am Netz, keine Knoten, Punkt/Kante
  nicht auf der Fläche, Drehmoment bei kollinearen Knoten), Vorspannung ignoriert, keine Lagerung (auch mit nicht
  ausgeglichenen Lasten), Baugruppe ohne Kontakt, Zylinderlager auf Nicht-Zylinder, Cut-Cells ohne CAD-Netz, Bauteil ohne
  Voxel (aus `voxel_mesh.field_data["empty_parts"]`, gesetzt in `_voxelize_parts`). Die Konsolenausgabe bleibt.
* **Gitterschlüssel**: `virtual_ijk` (voxelizer) wirft `ValueError`, wenn Index + Bauteilversatz 2²⁰ je Achse überschreitet
  (vorher stille Schlüsselkollision); der Aufruf liegt vor dem Multigrid-`try`, damit kein Jacobi-Fallback das verdeckt.
* **Normalkraft auf gekrümmten Flächen**: Kraft/Fläche mit der Fläche der tatsächlich verteilten Dreiecke (wie die übrigen
  Lastarten), Resultierende = Eingabe.

### Lastart über die Kennung (ab v4.3.0, Paket A2)

`WarpSolver._art(bc)` liefert die Kennung (`bc["art"]`, ohne Kennung aus dem Text über `bc_arten.art_von_bc`; passt sie nicht zum
Typ → `ValueError`). Alle Zweige fragen die Kennung bzw. die Mengen `LAGER_FEST` (Fest, Scharnier) und `LAGER_GELENK` ab, nicht mehr
Teilstrings des Menütexts; jede Kennung trifft genau einen Zweig, die frühere Abhängigkeit von der `elif`-Reihenfolge entfällt.
Innerhalb einer Art entscheiden weiter Geometrie (eben / gekrümmt) und Wertform (Liste / Zahl, Verschiebungsfeld). Folgen: „Scharnier/
Pinned (… kein Gelenk)“ rechnet wie Fest (vorher Gelenk-Zweig, Fund A1); Punkt-/Kantenlast über die Art, fehlende Laststelle →
`ValueError`. Referenzvergleich und Messwerte: [33](33_entscheidungen_messwerte.md) „A2“, Tabelle der Kennungen: [11](11_randbedingungen.md).

### Lager und Wegvorgaben: ein Sperrweg (ab v5.3.44, Paket LG1 L2–L4)
* `_weg_mischverfahren`: Verschiebung Vektor/Normal an schräger/gekrümmter Fläche wie Fest/Gleitend (Federzeilen an der
  echten Fläche mit Sollwert, Kraft k·s·w in f, exakte Sperre außerhalb des Materials); Liste `weg_soll`, Sollkräfte je
  Schritt `_weg_soll_kraft(k)` (nicht in `f_resultierende` und im Bezug der Stabilisierungsfedern).
* `_voll_gesperrt(bc)`: Spannung aus der Lagerreaktion (`_support_reaction_stresses`) für Fest, Scharnier, Zylinder mit
  allen drei Richtungen und Verschiebung Vektor ohne freie Komponente.
* Gelenk → Fernpunkt (`_hinge_setup` über `_migriert` = `bc_arten.migriere`, je Rechnung zwischengespeichert),
  `_fernpunkt_punkt`, `_fernpunkt_basis` (rp_basis · rp_achsenᵀ), `_fernpunkt_zylinderachse` (Grenze
  `bc_arten.ZYLINDER_STREUUNG_MAX`, Meldung „Achse angeben“).
* `_art` liefert `bc_arten.rechenart`: Fernpunkt-Last → Zweig Starre Kopplung bzw. Remote-Kraft.
* Lager ohne Rechenpunkt: Meldung `bc_arten.lager_ohne_knoten_text` (L4). Einzelheiten [11](11_randbedingungen.md).

### Wärmedehnung (ab v4.3.0, Paket W1)

Randbedingung `type "temperature"` (Kennung `temperatur`, Bauteilindex `part_idx`, None = alle) mit ΔT; Werkstoff `alpha`
(1/K, in `part_mats`; fehlt α bei ΔT ≠ 0 → `ValueError`). `_waermelast(dT_part, cells, cell_gp_mask, n_dof)` bildet
f = ∫ Bᵀ C ε0 dV mit den Gauß-Gewichten der Steifigkeit (`_gp_gewichte`, auch von der Schraubenvorspannung genutzt) und
dem Anteil `CUT_STAB` = 1e-4 der Randzellen-Stabilisierung; Rückgabe `{"f", "s", "e0", "dT"}`. Topologie mit ΔT →
`ValueError`. Modell, Pfade, Messwerte und Grenzen: [47](47_waermedehnung.md).

### Lastpfade (ab v4.1.16, Paket P2A)

* **Schraubenvorspannung – Querschnitt**: `plane_section_area(cad_mesh, achse, s)` schneidet die geschlossene Bauteiloberfläche
  mit der Ebene `x·a = s` im Mittelschnitt der Schraubenzellen (`b["mid"]`, derselbe Schnitt wie für die Axialkraft). Die
  vorzeichenbehaftete Polygonfläche wird je Dreieck aus dem Schnittsegment gebildet (Orientierung über die Dreiecksnormale;
  Außenkonturen positiv, Bohrungen negativ), ohne Konturen zusammenzusetzen. `σ₀ = F/A` und die Axialkraft verwenden diese
  Fläche; Rückfall `V/Länge` mit Hinweis „Schraubenquerschnitt genähert“. Ergebnis gegen OCCT-Schnitt −0,04 % (Sehnenfehler).
* **Drehmoment**: `t(x) = α × (x − c)` über `_surface_traction_consistent(bc, fn, orient=False, with_points=True)`;
  `fn(n, a, schwerpunkte)`. Resultierende 0, Moment exakt `T` (Konsolenausgabe „Drehmoment angewendet“ zeigt beides).
  Kollineare Flächenpunkte → Warnung „Drehmoment ignoriert“.
* **Tessellierung**: `export_stl(tolerance=…)` ist in build123d relativ; Bauteilnetze werden durch `angular_tolerance` = 0,1 rad
  bestimmt – eine Bauteildiagonalen-abhängige Toleranz ändert nichts (gemessen, [33](33_entscheidungen_messwerte.md)).

## Wärmerechnung im Modus Rapid (v5.3.27, Paket TR1)

Stationäre Wärmeleitung −∇·(λ∇T) = 0 auf demselben Voxelnetz, **eigener skalarer Löser** `src/physics/waerme.py`
(`WaermeRapid`), der Mechanik-Löser bleibt unverändert (Doku 60 § 2.2, Entscheid).

* **Einhängepunkt** `WarpSolver.solve`: nach Randzellen, Randbedingungen und Kontaktgeometrie (vor Lastschritt-Zwischenspeicher
  und Multigrid). Eingabe vom Hauptfenster: `solver.waerme_bcs` (Typ `"thermal"` des Lastfalls, `_waerme_bcs_fuer_lastfall`)
  und `solver.bezugstemperatur`. Ohne mechanische Randbedingung (`self.bcs` leer) = **nur Wärme**: `_nur_waerme_ergebnis`
  (Mechanikfelder null, `nur_waerme` = True), sonst `out.update(waerme_felder)` im Ergebnis des letzten Lastschritts.
  **Seit TR2 (v5.3.29)** wirkt das Feld als Wärmedehnung in der Mechanik (`_waermelast_feld`, Doku 47 „Temperaturfeld“); der
  Hinweis „Spannungen ohne Wärmedehnung“ entfällt. `part_mats[p]["lam"]` aus dem Werkstoff.
* **Leitmatrix** je Zelle λ·K̂ (8 × 8, `punkt_matrizen`: 27 Gauß-Punkte, Summe exakt); Randzellen mit den Füllanteilen der
  Steifigkeit (`_gp_gewichte`, Muster über Basis-5-Schlüssel der 27 Stufen) + `CUT_STAB`·K̂.
* **Temperatur auf Fläche**: Knoten in 0,6 Voxel Abstand (eigene Bauteile); liegen ≥ 90 % auf der Fläche → festgehalten
  (exakt, Reaktion r = A·T − f = zugeführte Wärme), sonst großer Leitwert k = 100·λ·A/h an den CAD-Flächenpunkten
  (Schicht h/100, TH4 Hohlzylinder −0,04 %).
* **Konvektion / Wärmestrom**: CAD-Flächenstücke ≤ 1 Voxel (`_surface_triangles`, gleicher Zwischenspeicher wie die Lager),
  je Zelle zusammengefasst (Fläche, flächengewichtete Gewichte w): Zeile k = h·A, Ziel T∞; Wärmestrom f += q·A·w.
* **Wärme zwischen Bauteilen** (`WaermeRapid._kopplungen`): Kopplungspunkte `ContactModel` als 16-Knoten-Zeilen
  w = (N_s, −N_m), k = h·A. Verbund ideal (h = 100·λ_harm/h_Voxel). **TR2:** Kontakte mit „überträgt Wärme“ (`waerme` nicht
  False) und Paare „nur Wärme“ (eigenes `ContactModel(…, nur_kopplung=True)` ohne mechanische Zeilen, Zwischenspeicher
  `scache["waerme_kontakt"]`, gewählte Flächen wie beim Kontakt über `kontakte_mit_flaechen`) mit h = h_c (höchstens ideal),
  leer = ideal; nur Punkte mit Gegenpunkt im Suchabstand (Spalt überbrückt wie ADJUST in Exact), offene Punkte des großen
  Gleitens nicht; Anfangsgeometrie (einseitige Kopplung). Fugenauswertung `waermebilanz["fugen"]` wie TM3 (T beider Seiten
  flächengewichtet an den Kopplungspunkten, Wärmestrom = Σ k·(T_s − T_m), `methode` „Kopplungspunkte“). Paar ohne
  gegenüberliegende Punkte → Hinweis. Bauteilgruppe ohne Temperatur/Konvektion → `WaermeFehler` mit Abhilfe.
* **Lösung**: CG float64 matrixfrei (`_zellen_kernel`, `_zeilen_kernel`, Projektion feste Knoten), Jacobi, `warp.optim.linear.cg`
  mit CUDA-Graph, relativ 1e-8. Das Mehrgitter der Mechanik als Vorkonditionierer (K̂ ⊗ I₃) wurde gemessen und verworfen
  (Doku 33 „TR1“ Nr. 4).
* **Ergebnis**: Schlüssel wie TM2 (`nodal_temperature`, `nodal_delta_t`, `nodal_heat_flux` + `_x/_y/_z`, `nodal_temp_gradient`,
  `waermebilanz`, dazu `waerme_info` mit Iterationen, Zeiten, t_min/t_max ohne die Randknoten außerhalb des Materials).
  Wärmestromdichte = −λ∇T in der Zellmitte, auf die Knoten gemittelt (Gewicht Füllanteil). Gitterausrichtung: X/Y/Z
  werden in `grid_frame.ergebnis_ins_modell` mitgedreht. Anzeige: Ergebnisgruppe „Temperatur“, Baum „Wärmebilanz (Rapid,
  + = zugeführt)“ (`fenster/ergebnis._show_waermebilanz`).
* **Zeit** (RTX 3070 Laptop): Kragbalken 1,07 Mio. Voxel Wärme 2,2–3,2 s (CG 650 Iterationen 1,2–1,4 s, Flächen 0,3 s
  bzw. 1,2 s beim ersten Mal) gegen Mechanik 4–6 s; TH-Fälle (0,08–0,15 Mio. Voxel) 0,1–0,5 s.

### Strahlung, Wärmequelle, Werkstoffgrenze (TM6, v5.3.31)

* **Strahlung an die Umgebung** (Art `strahlung`, ε, T∞): Zeilen wie die Konvektion an den CAD-Flächenpunkten, Leitwert je Zeile
  k = h_r·A mit **h_r = ε·σ·(T² + T∞²)·(T + T∞)** (Kelvin, σ = 5,670e-11 mW/(mm²·K⁴), `strahl_leitwert`), Ziel T∞. Startschätzung der Wandtemperatur
  aus der Energiebilanz (zugeführte Wärme Q → T⁴ = Q/(σ·Σε·A) + T∞⁴; mit festen Temperaturen bis zur Mitte zwischen T∞ und der heißesten), dann wird die
  Lösung (CG mit Warmstart, Zeilen/Jacobi-Diagonale neu) wiederholt, bis die größte Änderung der Wandtemperaturen unter `STRAHL_TOL` = 0,1 K liegt,
  höchstens `STRAHL_MAXRUNDEN` = 20 Runden; die Wiederholung wird nach Aitken gedämpft (ω aus dem Verhältnis der letzten beiden Reste, 0,05 … 1 – ohne
  Dämpfung pendelt eine reine Wärmestromdichte + Strahlung auseinander: 20 Runden, 4,9 K Rest); sonst Warnung „Strahlung nicht konvergiert“.
  `waerme_info`: `strahl_runden`, `strahl_diff`, `strahl_konvergiert`. Bilanz: −ε·σ·ΣA·(T_K⁴ − T∞_K⁴) an den Wandpunkten (nichtlinear exakt).
  Gemessen TH10R: 4 Runden, 0,16 s, T(L) +0,01 % gegen die Handrechnung (Auflösung 100); Wärmestromdichte 50 kW/m² + Strahlung ohne feste
  Temperatur (724 °C): 1 Runde, +0,007 %. `schritt_faktoren(…, quellen)`: Strahlung macht das Feld nichtlinear.
* **Wärmequelle** (`solver.waerme_quellen` {Bauteil: mW}, gesetzt vom Hauptfenster aus `part_quelle`): `f += q·∫N dV` mit q = P/V,
  V = Σ Füllanteil·Zellvolumen der Zellen des Bauteils (`self.vf`), je Knoten ein Achtel; Summe der Knotenlasten = P. Nur im letzten Lastschritt.
  Bilanzzeile „Wärmequelle …“ (+ = zugeführt).
* **Werkstoffgrenze**: `part_mats[p]["t_max"]`; größte Temperatur der Knoten im Material (Knoten voller Zellen und feste Knoten) je Bauteil über
  T_max → `waermebilanz["grenzen"]` (Ort im Rahmen des Gitters, `rahmen` = True; das Hauptfenster rechnet mit R ins Modellsystem) und eine
  Modellwarnung „Werkstoffgrenze überschritten“.

## Kernel-Übersicht

| Kernel | Zweck |
|---|---|
| `sammeln.ap64_kernel`, `sammeln.ap_mixed_kernel` | q += K·u (Standard- oder Cut-Cell-Matrix), je Knoten über den Sammelplan in fester Reihenfolge (seit RK2 v5.3.58; vorher `compute_Ap_kernel` je Element mit `atomic_add` – Ergebnis streute von Lauf zu Lauf); gemischt: Elementprodukt float32, Summe float64 |
| `sammeln.zeilen_anwenden64`, `sammeln.zeilen_verteilen64` | Federzeilen (Kontakt, Lager an der echten Fläche): Skalar je Zeile, dann je Knoten gesammelt (vorher `rows_apply_kernel`/`rows_scatter_kernel`) |
| `sammeln.BauteilSummen` | Kräftebilanz je Bauteil als Segmentsummen (vorher `bereich_summe_kernel`/`bauteil_summe_kernel`/`bauteil_lager_kernel`) |
| `project_nodes_kernel` | v_i = P_i v_i |
| `vec_add_kernel` | out = a + α·b |
| `f64_to_f32_kernel`, `f32_to_f64_kernel` | Genauigkeitswechsel zum Multigrid |
| `sammeln.diag64_kernel`, `jacobi_proj_kernel` | Jacobi-Rückfall |
| `compute_stresses_kernel` | Zellspannungen im Zentrum |
| `l2_recovery_kernel`, `l2_normalize_kernel`, `boundary_spr_kernel` | Knotenwerte (mit Zusatzmoden `_modes_alpha`, `_modes_strain`) |
| `closest_surface_point_kernel` | nächster Oberflächenpunkt und Normale für die Randbedingung der Rückgewinnung |
| `worst_principal_kernel`, `principal_values_kernel` | Hauptwerte (`wp.eig3`); Dehnungen mit Faktor 0,5 auf die Gleitungen |
| `check_inside_kernel`, `closest_distance_kernel` | Geometrie |

## Python-Hilfsfunktionen
`_spacing(L)`, `get_material_C_matrix(E, nu)`, `get_hexahedron_B_center(L)`, `compute_von_mises(t, is_strain, nu)`,
`compute_principals(t, is_strain)`, `compute_principal_values(t, is_strain)`, `compute_gdh(p, nu)` – Formeln in [24](24_mathematik_kennwerte.md).

## Leistung (RTX 3070 Laptop)
Richtwerte: 2,5 Mio. Voxel ≈ 12 s, 5 Mio. ≈ 40 s Gesamtzeit; typische Lochplatte (50 000 Voxel) 0,1 s PCG (38 Iterationen).
Multigrid hält die Iterationszahl weitgehend netzunabhängig.
