# 24 – Mathematik und Kennwerte

[← Hauptdokument](00_INDEX.md)

## Werkstoffgesetz (isotrop, linear-elastisch)

Voigt-Reihenfolge `[xx, yy, zz, xy, yz, xz]`, Dehnungen mit technischer Gleitung γ = 2ε_ij:

```
C = E/((1+ν)(1−2ν)) ·
    [1−ν  ν    ν    0        0        0      ]
    [ν    1−ν  ν    0        0        0      ]
    [ν    ν    1−ν  0        0        0      ]
    [0    0    0    (1−2ν)/2 0        0      ]
    [0    0    0    0        (1−2ν)/2 0      ]
    [0    0    0    0        0        (1−2ν)/2]
```
`get_material_C_matrix(E, nu)` (solver.py). Rückrichtung (Varianten): `strains_from_stresses` –
ε_xx = (σ_xx − ν(σ_yy + σ_zz))/E, γ = τ/G, G = E/(2(1+ν)).

**Wärmedehnung** (ab v4.3.0, W1, [47](47_waermedehnung.md)): σ = C(ε − ε0), ε0 = α·ΔT·[1,1,1,0,0,0]; isotrop
C ε0 = s·[1,1,1,0,0,0] mit s = E·α·ΔT/(1−2ν) (allseitig gesperrt: σ = −s; einachsig gesperrt, quer frei: σ = −E·α·ΔT).
Feste Lagerfläche (tangentiale Gesamtdehnung 0): σ_tt = ν/(1−ν)·σ_nn − E·α·ΔT/(1−ν). Ausgegebene Dehnungen sind
Gesamtdehnungen ε (inkl. α·ΔT).

## Element (HEXA8, Voxel)

> Lineare Hexaeder mit voller Integration sind bei Biegung mit wenigen Voxeln über die Wandstärke und bei ν → 0,5
> zu steif (Locking). Messwerte und Gegenmaßnahme: [26](26_elementgenauigkeit_locking.md).

Formfunktionen `N_i = 1/8 (1 + ξ ξ_i)(1 + η η_i)(1 + ζ ζ_i)`, Eckkoordinaten ξ_i, η_i, ζ_i = ±1 in HEXA8-Reihenfolge.
Achsenparallele Quader: `∂N/∂x = ∂N/∂ξ · 2/hx` (analog y, z), `detJ = hx·hy·hz/8`.
B-Matrix (6×24) je Knoten i (Spalten 3i…3i+2):
```
[∂x  0   0 ]
[0   ∂y  0 ]
[0   0   ∂z]
[∂y  ∂x  0 ]   (xy)
[0   ∂z  ∂y]   (yz)
[∂z  0   ∂x]   (xz)
```
`K_e = Σ_g Bᵀ C B · detJ · w_g` mit 2×2×2 Gauß-Punkten (±1/√3, Gewicht 1).
Cut-Cells: 3×3×3 Gauß-Punkte (0, ±√0,6; Gewichte 8/9, 5/9), Punkte außerhalb mit Gewicht 0, plus 1e-4·K_std.

## Vergleichsgrößen

| Größe | Formel | Code |
|---|---|---|
| Von-Mises (Spannung) | σ_v = √(½[(σx−σy)² + (σy−σz)² + (σz−σx)²] + 3(τxy² + τyz² + τxz²)) | `compute_von_mises`, `_von_mises` |
| Vergleichsdehnung (%) | ε_v = 1/(1+ν) · √(½[(εx−εy)² + …] + ¾(γxy² + γyz² + γxz²)) · 100 | `compute_von_mises(is_strain=True)` |
| Hauptwerte | Eigenwerte des symmetrischen Tensors, absteigend S1 ≥ S2 ≥ S3 (Dehnungen: Gleitungen × 0,5). `principal_values` (Varianten) ab v3.3.0 geschlossen: q = sp/3, p = √((‖A − qI‖²_F)/6), r = det((A − qI)/p)/2, φ = arccos(r)/3, S1 = q + 2p cos φ, S3 = q + 2p cos(φ + 2π/3), S2 = 3q − S1 − S3 | `principal_values_kernel`, `principal_values` |
| Worst Principal | betragsmäßig größter Hauptwert mit Vorzeichen | `worst_principal_kernel`, `_worst` |
| **GDH** (Hypothese der größten Dehnung) | σ_v = E·ε_i = σ_i − ν(σ_j + σ_k), betragsmäßig größter der drei Werte mit Vorzeichen | `compute_gdh`, `gdh_from_principal_stresses` |

GDH wird aus den **Hauptspannungen** berechnet (nicht aus den Dehnungen), damit die Anfangsspannung vorgespannter
Schrauben enthalten ist. Ohne Vorspannung gilt GDH = E·ε_worst (geprüft: Abweichung < 1e-5 MPa).
Kontrollwerte: einachsiger Zug 100 MPa → GDH 100 MPa; hydrostatisch 100 MPa → 40 MPa (= 100·(1 − 2ν), ν = 0,3).

## Gleichungssystem

`K u = f` mit Zwangsbedingungen über Knoten-Projektoren: `u = g + y`, `y ∈ Bild(P)`, gelöst `P K P y = P (f − K g)`.
PCG mit Multigrid-Vorkonditionierer, Abbruch bei relativem Residuum 1e-6. Details: [21](21_solver.md), [22](22_multigrid.md).

## Lasten (Zusammenfassung)

* Druck eben: F = p·A entlang −n; gekrümmt: je Dreieck −p·A_t·n_t → Resultierende = p·∫−n dA
* Drehmoment: Kräftepaar f_i = w_i (α × r_i), α = I⁻¹ T, r bezogen auf den gewichteten Knotenschwerpunkt → Σf = 0, Σ r×f = T
* Schwerkraft: Lumped Mass, m_Knoten = Σ ρ·V_Zelle·Füllanteil/8
* Schraubenvorspannung: Anfangsspannung σ₀ = F/A·a aᵀ, Last −∫Bᵀσ₀ dV, Skalierung auf die exakte Sollkraft (lineare Superposition)
* Wärmedehnung: Anfangsdehnung ε0 = α·ΔT·I je Bauteil, Last +∫Bᵀ C ε0 dV (Gauß-Gewichte und Füllanteile wie die
  Steifigkeit, Randzellen samt Stabilisierung 1e-4) – freie Dehnung exakt spannungsfrei; Referenzlösungen: Bimetall nach
  Timoshenko (1925) κ = 6 Δα ΔT (1+m)² / (h [3(1+m)² + (1+mn)(m² + 1/(mn))]), Schrumpfsitz nach Lamé
  p = E·α·ΔT (c²−b²)/(2(1−ν)c²) (gleicher Werkstoff, nur Bolzen erwärmt, ebener Verzerrungszustand)

Details und Einheitenumrechnungen: [11](11_randbedingungen.md), [01](01_ueberblick_architektur.md).
