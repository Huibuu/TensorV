# 22 – Geometrisches Multigrid (`src/physics/multigrid.py`)

[← Hauptdokument](00_INDEX.md)

Vorkonditionierer für das PCG in `WarpSolver` ([21](21_solver.md)). Alles in **float32** (der äußere PCG rechnet
float64 und bestimmt die Endgenauigkeit). Der V-Zyklus ist symmetrisch (dasselbe Glätter-Polynom vor und nach der
Grobgitterkorrektur) und damit als PCG-Vorkonditionierer zulässig.

## Aufbau (`GeometricMultigrid.__init__`)

```python
GeometricMultigrid(elements, node_ijk, Ke_std, Ke_custom, custom_idx, proj, node_active,
                   omega=0.6, coarse_dofs=1500, max_levels=12, verbose=True)
```

| Parameter | Bedeutung |
|---|---|
| `elements` | (ne, 8) Knoten je Element in **HEXA8-Reihenfolge** (`CORNERS`) |
| `node_ijk` | (nn, 3) ganzzahlige Gitterkoordinaten der Knoten |
| `Ke_std`, `Ke_custom`, `custom_idx` | Standardmatrix, Cut-Cell-Matrizen, Zuordnung (−1 = Standard) |
| `proj` | (nn, 3, 3) Knoten-Projektoren P (I frei, 0 fest, I − nnᵀ gleitend) |
| `node_active` | Knoten mit P ≠ I (machen Grob-Elemente „nicht standard“) |

**Ebene 0** = feines Netz, Projektoren werden in Operator, Glätter und Prolongation angewandt (`use_proj = 1`).
Im Operator nur für Elemente mit gelagerten Knoten (`elem_proj`, ab v3.1.0): vorher las jedes Element 16 verstreute
3×3-Projektoren – ~40 % der Laufzeit des Produkts (Referenzhalterung,6 Mio. Voxel: 11,6 → 7,4 ms, V-Zyklus 62 → 41 ms).

**Gröbere Ebenen** (solange Freiheitsgrade > `coarse_dofs` und < `max_levels`):
* je 2×2×2 Elemente der feineren Ebene → ein Grob-Element (`parent_ijk = elem_ijk // 2`); Abbruch, wenn die Vergröberung < 10 % bringt
  Die Gruppierung (Grob-Elemente aus `parent_ijk`, Grob-Knoten aus den Ecken) ist `np.unique(..., return_inverse=True)` auf
  int64-Schlüsseln; ab v4.2.29 (Z3) ab 200 000 Einträgen auf der GPU (`_unique_inverse`: Radixsortierung `radix_sort_pairs` wie
  `voxelizer_gpu.build_cells`, Marke je Gruppenwechsel, Scan, Rückschreiben). Ergebnis (eindeutige Schlüssel aufsteigend,
  Gruppe je Eintrag) und damit Knoten-/Elementnummern, `P_ids`/`P_w`, Galerkin-Matrizen bitgleich (geprüft an Referenzhalterung, alle
  Ebenen); Referenzhalterung,6 Mio. Elemente 0,23 → 0,024 s je Aufruf.
* Oktant → Slot im Grob-Element (Bitreihenfolge x, y, z → HEXA8-Eckenindex über `[0,1,3,2,4,5,7,6]`)
* Prolongation: feiner Knoten (i, j, k) → Grob-Knoten `floor/ceil(i/2)` je Achse, Gewichte 1 bzw. 0,5 je Achse
  (= trilineare Interpolation, exakt die HEXA8-Formfunktionen); gespeichert als `P_ids` (nn_fein, 8) und `P_w`.
  Aufbau ab v3.1.0 auf der GPU (`mg_prolong_build_kernel`) über eine dichte Index-Tabelle der Grob-Knoten (vorher je
  Ecke Schlüssel + `searchsorted` auf der CPU, ~2 s bei 2,6 Mio. Voxeln). Hüllquader > 64 Mio. Zellen (Baugruppen mit
  weit verschobenem Indexraum): bisherige Suche. Ergebnis identisch (geprüft).
* **Galerkin-Grobgitteroperator elementweise**: `Ke_c = Σ_Kinder s T_sᵀ (P K_s P) T_s` mit `CHILD_W[s, m, a]`
  (Gewicht von Grob-Knoten a für Kind-Knoten m im Oktanten s, `_child_weights`). Dadurch fließen Cut-Cells,
  Teilfüllungen und Lager exakt in die groben Ebenen ein.
* Grob-Element ist **Standard** (gemeinsame Matrix `galerkin_standard(Ke_child)`), wenn alle 8 Kinder existieren und
  Standard sind; sonst eigene Matrix über `mg_galerkin_kernel` (ein Thread je Grob-Element × Knotenpaar a, b → 3×3-Block).
  Speicherbedarf ∝ Oberfläche statt Volumen.
* Grobe Ebenen haben keine Projektoren mehr (`use_proj = 0`) – die Lager stecken bereits in den Galerkin-Matrizen.

**Glätter (ab v3.1.0): Chebyshev-Polynom** in D⁻¹A vom Grad `CHEB_DEGREE = 4` (`_chebyshev`, Kernel
`mg_cheb_init_kernel`, `mg_cheb_step_kernel`). D = 3×3-Knotenblöcke (`mg_diag_blocks_kernel`), pseudo-invertiert nach
Projektion (`mg_pinv_blocks_kernel`: `pinv(P D P)` über `wp.eig3`, Eigenwerte < 1e-5·max → 0, gesperrte/leere
Richtungen 0). Gedämpft wird das Intervall `[λ_max / CHEB_RATIO, λ_max]` mit `CHEB_RATIO = 10`.
* **λ_max(D⁻¹A) per Lanczos** (`_lambda_max_lanczos`, `LANCZOS_STEPS = 20`): Jacobi-vorkonditionierter CG auf einem
  Zufallsvektor, aus den CG-Koeffizienten die Tridiagonalmatrix, größter Ritz-Wert × `LAMBDA_SAFETY = 1,1`
  (Lanczos nähert von unten). Gespeichert in `L.cheb_lam` und `self.lambda_max`.
* Warum: Bis v3.0.3 gedämpftes Jacobi mit ω je Ebene aus 15 Schritten Potenzmethode. Die unterschätzten λ_max bei
  Referenzhalterung um 25 % (3,1 statt ≥ 3,98) → ω·λ_max = 2,17 > 2, der Glätter war für einige Eigenformen instabil; die
  Iterationszahl schwankte je nach Knotennummerierung zwischen 84 und 139. Mit genauem λ_max lag das beste Jacobi bei
  91–97 Iterationen, Chebyshev Grad 4 bei 49 (Grad 3: 58, Grad 5: 40 bei mehr Arbeit je Zyklus).
* Chebyshev braucht kein fein abgestimmtes ω und ist robust gegen eine Überschätzung von λ_max; eine Unterschätzung
  wäre gefährlich (Eigenformen oberhalb würden verstärkt) – deshalb Lanczos mit Sicherheitsfaktor, und
  `tests/test_solver_konvergenz.py` prüft Schätzung ≥ unabhängige Messung (60 Schritte Potenzmethode).
* Ergebnis: ν = 0,3 / 0,4 / 0,45 / 0,49 / 0,499: 7 / 7 / 8 / 19 / 55 Iterationen (v3.0.3: 9 / 12 / 16 / 34 / 100);
  Referenzhalterung,6 Mio. Voxel 73 → 42 Iterationen, PCG 6,8 → 3,8 s.
* Gedämpftes Jacobi bleibt nur für die gröbste Ebene ohne direkten Löser: `ω = min(0,6, OMEGA_LAMBDA / λ_max)`,
  `OMEGA_LAMBDA = 1,7` (`L.omega`, `self.omegas`). Der Parameter `n_smooth` wurde in v4.2.3 entfernt (ohne Wirkung seit v3.1.0).
* Hintergrund zur Stabilität bei großem ν: [26](26_elementgenauigkeit_locking.md#1-konvergenz-bei-großer-querdehnzahl-behoben-in-v303).

**Gröbste Ebene**: wenn ≤ 2·`coarse_dofs` Freiheitsgrade → dichte Matrix assemblieren (mit P), symmetrisieren,
`np.linalg.eigh`, Pseudo-Inverse (Eigenwerte > 1e-9·max) → `mg_dense_matvec_kernel`; sonst 30 Glättungsschritte.

## Werkstoff je Element und Kontakt (ab v2.6.0)

* `Ke_std` als `(n_mat, 24, 24)` mit `elem_mat` je Element; Grob-Elemente erben den Werkstoff (Bauteile sind über
  `virtual_ijk` getrennt, Kinder gehören immer zum selben Bauteil). `galerkin_standard` je Werkstoff.
* `set_contact(row_nodes, row_w, row_elems)` + `update_contact(k)`: Kontaktzeilen auf Ebene 0, Kontaktpaare (48×48)
  ab Ebene 1, Galerkin über die Oktanten; Glätter-Anteil der Zeilen ab v3.5.0 als **3×3-Block k·w·wᵀ** je Knoten mit
  neu geschätztem lambda_max nach jedem `update_contact` (seit v3.6.1 fest; bis v3.4 l1-Jacobi, in v3.6.1 entfernt);
  gröbste Ebene bei Änderung per Cholesky. Elementanteil der Diagonalen (`D_elem`) bleibt gespeichert.
  Details [25](25_kontakt.md#5-multigrid-mit-kontakt).

## V-Zyklus (`_vcycle(li)`, `precondition(r32, z32)`)

```
Ebene li:
  x = Cheb(b, x = 0)                   (Grad 4: 3 Operator-Anwendungen)
  r = b − A x;  b_grob = Rᵀ r          (mg_residual_kernel, mg_restrict_kernel)
  _vcycle(li + 1)
  x += P R x_grob                      (mg_prolong_add_kernel)
  x = Cheb(b, x)                       (Residuum + 3 Anwendungen)
gröbste Ebene: x = A⁺ b (dicht) bzw. 30 Jacobi-Glättungen

Cheb (θ = (λ+λ/10)/2, δ = (λ−λ/10)/2, σ = θ/δ, ρ = 1/σ):
  r = D⁻¹(b − A x);  d = r/θ
  3×: x += d;  r −= D⁻¹ A d;  ρ' = 1/(2σ − ρ);  d = ρ'ρ d + 2ρ'/δ r;  ρ = ρ'
  x += d
```

`A x` = `sammeln.mg_ap_kernel`: `q += P K P x`, je Knoten über den Sammelplan `L.plan` (Projektoren nur auf Ebene 0).

## Kernel

Seit RK2 (v5.3.58) summieren alle Kerne, deren Beiträge auf geteilte Knoten fallen, je Zielknoten in fester Reihenfolge
(`src/physics/sammeln.py`, Sammelplan je Ebene `L.plan`, Restriktion `C.r_plan`, Zeilen/Paare `rows["plan"]`/`pairs["plan"]`) statt
mit `atomic_add` – der Vorkonditionierer ist bei gleicher Eingabe bitgleich (Doku 27 § 5.16).

| Kernel | Zweck |
|---|---|
| `sammeln.mg_ap_kernel` | Operator q += P K P p (Projektoren nur für Elemente mit `elem_proj`; Normalfall ohne Projektor eigener Zweig) |
| `sammeln.mg_diag_kernel` | 3×3-Diagonalblöcke summieren |
| `sammeln.zeilen_s32_kernel` + `zeilen_sammeln32_kernel`, `zeilen_block32_kernel` | Kontaktzeilen Ebene 0 (Operator, Glätterblock) |
| `sammeln.paare_beitrag_kernel` + `paare_sammeln_kernel`, `paare_diag_kernel` | Kontaktpaare der groben Ebenen |
| `mg_pinv_blocks_kernel` | Pseudo-Inverse der projizierten Blöcke |
| `mg_cheb_init_kernel`, `mg_cheb_step_kernel`, `mg_axpy_kernel`, `mg_xpay_kernel` | Chebyshev-Glätter und Lanczos |
| `mg_first_smooth_kernel`, `mg_smooth_kernel` | Jacobi-Schritte (gröbste Ebene ohne direkten Löser; D⁻¹-Anwendung) |
| `mg_prolong_build_kernel` | Aufbau der Prolongation (Index-Tabelle) |
| `mg_residual_kernel` | r = b − q |
| `mg_scale_kernel` (Norm über `wp.utils.array_inner`) | Skalierung für die Potenzmethode (`_lambda_max`, nur noch Test-Kontrolle) |
| `sammeln.mg_restrict_kernel` | Restriktion Rᵀ, je Grob-Knoten gesammelt (Plan aus `P_ids`) |
| `mg_prolong_add_kernel` | Prolongation inkl. Projektion |
| `mg_dense_matvec_kernel` | direkte Lösung der gröbsten Ebene |
| `mg_galerkin_kernel` | Grob-Element-Matrizen (Parameter `n8 = 8` als Laufzeitwert, damit Warp die Schleifen nicht entrollt) |

Hilfen: `_key(ijk)` (int64-Gitterschlüssel), `_Level` (Datencontainer je Ebene: `elements`, `Ke_std`, `Ke_custom`,
`custom_idx`, `proj`, `use_proj`, `P_ids`, `P_w`, `Dinv`, Arbeitsvektoren `x`, `b`, `q`, `r`, ggf. `Ainv`).

Ausgabe (verbose): „Multigrid: n Ebenen (Elemente: a -> b -> …), gröbste Ebene direkt (k DOF), Aufbau t s“.

## Struktur und Zahlen getrennt (ab v4.2.29, Z7)

`GeometricMultigrid.__init__` baut nur die **Struktur**: Gitter der Ebenen, Grob-Elemente und -Knoten (`children`, `first_child`, `full`), Prolongation (`P_ids`/`P_w`), Projektoren, Arbeitsfelder. Die **Zahlen** (Werkstoff-Index je Element, `nonstd`/`custom_idx`, Galerkin-Matrizen, Glätter-Diagonalen, grobe Inverse, Chebyshev-Intervalle über Lanczos) setzt `_zahlen()`; `update_numbers(Ke_std, Ke_custom, custom_idx, elem_mat)` ruft sie bei gleicher Struktur noch einmal auf (Topologie: andere Dichtestufen; nicht mit Kontakt). Galerkin-Matrizen der Standardwerkstoffe werden behalten, solange die Matrizen der feineren Ebene gleich sind. Die grobe Eigenzerlegung läuft mit 4 BLAS-Threads (`_eigh_wenige_threads`). `solver.py` bildet dafür zwei Prüfsummen (`sdigest`: gesperrte Knoten, Projektoren, Lage der Randzellen, Punkt-/Zellzahl, Zeilenstruktur; `digest`: dazu Werkstoffklassen, Randzellen-Index/-Matrizen, Standardmatrizen). Ergebnis gleich einem Neuaufbau (`tests/test_topopt_hierarchie.py`), Zeiten Doku 27 § 5.11.
