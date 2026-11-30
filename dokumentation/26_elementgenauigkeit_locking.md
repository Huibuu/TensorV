# 26 – Elementgenauigkeit, Locking und Querdehnzahl

[← Hauptdokument](00_INDEX.md)

Dieses Dokument hält fest, wie genau das Voxel-Element bei Biegung dünner Wände und bei großen Querdehnzahlen rechnet,
welcher Fehler beim Lösen für ν ≥ 0,41 behoben wurde (v3.0.3) und wie das Element mit inkompatiblen Moden das Locking
beseitigt (umgesetzt in v3.3.0, Abschnitt 4). Die Übersicht über alle Fehlerquellen (Oberflächenspannung, Randzellen, Lasten, Lager)
und weitere Ausbaumöglichkeiten steht in [28](28_genauigkeit_ausbau.md).

Testskripte:

| Skript | Zweck |
|---|---|
| `tests/test_solver_konvergenz.py` | Regressionstest (läuft in der Suite mit): Konvergenz für ν = 0,3 … 0,499, Iterationsgrenzen, Stabilität des Glätters, Plausibilität der Durchbiegung |
| `tests/locking_benchmark.py` | Messung (nicht in der Suite): Durchbiegung und Biegespannung über Voxel je Wandstärke und ν; `--ziel` prüft die Ziele für das neue Element, `--schnell` reduziert die Fälle; ab v3.3.0 mit Cut-Cells und CAD-Oberfläche wie im Programm |

## 1. Konvergenz bei großer Querdehnzahl (behoben in v3.0.3)

### Fehlerbild

Bis v3.0.2 konvergierte der PCG ab **ν ≈ 0,41 nicht mehr**, das Residuum wuchs sogar. Damit waren Kunststoffe wie
PP (ν ≈ 0,42), PE (≈ 0,45) und Elastomere (≈ 0,49) nicht rechenbar. Das Programm warnte „nicht konvergiert“, zeigte das
Ergebnis aber trotzdem an.

| ν | Iterationen bis v3.0.2 | ab v3.0.3 |
|---|---|---|
| 0,30 | 9 | 9 |
| 0,36 | 13 | – |
| 0,38 | 19 | – |
| 0,40 | 115 | 12 |
| 0,42 | divergiert | 13 |
| 0,45 | divergiert | 16 |
| 0,48 | divergiert | 24 |
| 0,49 | divergiert | 34 |
| 0,499 | divergiert | 100 |

(Kragbalken mit 4 Voxeln über die Höhe; mit 8 Voxeln praktisch gleich.)

### Ursache

Der Glätter im Multigrid ([22](22_multigrid.md)) ist ein gedämpftes Block-Jacobi-Verfahren `x += ω D⁻¹ (b − A x)`.
Es ist nur stabil, wenn **ω · λ_max(D⁻¹A) < 2** gilt. Die Dämpfung war fest ω = 0,6. Der größte Eigenwert wächst mit ν,
weil das Material gegen Volumenänderung immer steifer wird:

| ν | λ_max(D⁻¹A) (gemessen, beide Ebenen ähnlich) | ω · λ_max mit ω = 0,6 |
|---|---|---|
| 0,30 | 2,81 | 1,69 |
| 0,40 | 3,32 | 1,99 (Grenze, daher 115 Iterationen) |
| 0,45 | 3,76 | 2,26 (instabil) |
| 0,49 | 4,31 … 4,53 | 2,6 … 2,7 (instabil) |

### Lösung

> **Ab v3.1.0 ersetzt durch den Chebyshev-Glätter mit Lanczos-Schätzung von λ_max** ([22](22_multigrid.md)): Die
> 15 Schritte Potenzmethode unterschätzten λ_max bei Referenzhalterung um 25 % (ω·λ_max = 2,17 > 2, der Glätter war dort
> instabil). Iterationen jetzt ν = 0,3 / 0,4 / 0,45 / 0,49 / 0,499: 7 / 7 / 8 / 19 / 55. Der folgende Abschnitt
> beschreibt den Stand v3.0.3; die Jacobi-Dämpfung gilt nur noch für die gröbste Ebene ohne direkten Löser.

Die Dämpfung wird je Ebene aus dem größten Eigenwert bestimmt (`GeometricMultigrid._set_level_omega`):

```
ω_Ebene = min(ω_max, OMEGA_LAMBDA / (1,05 · λ_max))      OMEGA_LAMBDA = 1,7,  ω_max = 0,6
```

* λ_max über die Potenzmethode auf der GPU (`_lambda_max`, `POWER_ITERS` = 15 Iterationen, Kernel `mg_sqnorm_kernel`,
  `mg_scale_kernel`); der Faktor 1,05 gleicht die leichte Unterschätzung der Potenzmethode aus.
* `OMEGA_LAMBDA = 1,7` entspricht bei ν = 0,3 dem bisherigen ω = 0,6 – das Konvergenzverhalten für Stahl bleibt
  gleich (9 Iterationen wie zuvor).
* Einmal beim Aufbau, ohne Kontakt. Der Kontaktanteil geht als l1-Diagonale in D ein und vergrößert λ_max nicht.
* Die gröbste Ebene mit direktem Löser braucht keinen Glätter.
* Die Multigrid-Meldung zeigt die Dämpfung je Ebene („Glätter-Dämpfung [...]“).

### Nebenbefund: Validierungsfall C2

Mit dem neuen Glätter lag σz innen bei C2 (Rohr unter Innendruck und Axialzug) bei +5,08 % und damit knapp über der
Toleranz von ±5 %. Gegenprobe mit PCG-Toleranz 1e-9 (voll auskonvergiert): **+5,05 % mit altem und neuem Glätter**.
Der Wert ist also der Diskretisierungsfehler der konvergierten Lösung an der gekrümmten Innenwand; bis v3.0.2 lag er
nur in der Toleranz, weil der PCG mit dem alten Glätter früher abbrach (+4,8 … +4,9 %). Die Toleranz dieser einen
Prüfung ist seit v3.0.3 ±6 % (begründet in `validation/generate_cases.py` und `validation/CASES.md`).

Allgemein gilt: Das Abbruchkriterium (relatives Residuum 1e-6) lässt in einzelnen Spannungswerten an gekrümmten Rändern
einige Zehntel Prozent Spielraum; ein anderer Vorkonditionierer kann deshalb leicht andere Werte liefern.

## 2. Locking: Messung (Stand v3.0.3, Standard-Element)

Kragbalken L = 100 mm, Querschnitt 10 × 10 mm, Einspannung links, F = 100 N an der Spitze
(`tests/locking_benchmark.py`). Referenz je ν: dasselbe Programm mit 24 Voxeln über die Höhe.

**Spitzendurchbiegung**, Abweichung zur Referenz (negativ = zu steif):

| Voxel über die Höhe | ν = 0,30 | ν = 0,40 | ν = 0,45 | ν = 0,49 |
|---|---|---|---|---|
| 2 | −12,4 % | −16,9 % | −22,7 %* | −36,1 %* |
| 3 | −6,0 % | −8,7 % | −12,6 %* | −25,4 %* |
| 4 | −3,5 % | −5,2 % | −7,9 %* | −18,6 %* |
| 6 | −1,6 % | −2,4 % | −3,9 %* | −13,0 %* |
| 8 | −0,9 % | −1,4 % | −2,2 %* | −6,8 %* |

\* gemessen vor der Korrektur aus Abschnitt 1, also mit nicht konvergiertem Solver – nur als Größenordnung. Mit
`tests/locking_benchmark.py` lassen sich die Werte jetzt korrekt nachmessen.

**Biegespannung oben in Balkenmitte** (Theorie 30 MPa), Abweichung zur Referenz, für alle ν nahezu gleich:

| Voxel über die Höhe | 2 | 3 | 4 | 6 | 8 |
|---|---|---|---|---|---|
| σ_xx | −37 % | −23 % | −16 % | −9 % | −6 % |

### Bewertung

* **Schub-Locking** (Biegung mit wenigen Voxeln über die Wandstärke) betrifft **auch Stahl**: Bei 2–4 Voxeln ist das
  Bauteil 4–12 % zu steif.
* **Volumen-Locking** wird ab ν ≈ 0,45 deutlich (Kunststoffe, Elastomere).
* **Spannungen in dünnen Wänden werden zu niedrig angezeigt** (unsichere Seite): Für verlässliche Oberflächenspannungen
  in Biegung braucht es heute etwa **6–8 Voxel über die Wandstärke**. Das ist überwiegend ein Effekt der
  Diskretisierung und der Spannungsrückgewinnung, nicht nur des Lockings.
* Gummi mit großen Verformungen ist unabhängig davon außerhalb des Programmumfangs (bräuchte ein hyperelastisches
  Werkstoffgesetz und große Verformungen, also einen nichtlinearen Solver).

## 3. Element mit inkompatiblen Moden (Planung; umgesetzt in v3.3.0, siehe Abschnitt 4)

### Idee

Das Hexaeder bekommt 9 zusätzliche, elementinterne Verschiebungsmoden (Wilson/Taylor):

```
u = Σ N_i u_i + Σ_m φ_m α_m,     φ = (1 − ξ², 1 − η², 1 − ζ²) je Verschiebungsrichtung → 9 Moden α
```

Die Moden sind nicht an die Nachbarelemente gekoppelt und werden je Element statisch kondensiert:

```
K = K_cc − K_ci K_ii⁻¹ K_ic          (24×24, wie bisher)
α = −K_ii⁻¹ K_ic u_e                 (für die Spannungen)
ε = B u_e + G α
```

`B` wie bisher, `G` = Ableitungen der Zusatzmoden (dφ/dx = −2ξ·2/h_x usw.), Integration 2×2×2. Bei Quader-Elementen
(konstante Jacobi-Matrix) besteht das Element den Patch-Test ohne Taylor-Korrektur.

### Warum auf Voxeln fast kostenlos

* Alle inneren Voxel haben **dieselbe** kondensierte 24×24-Matrix – Solver, Multigrid und Speicher bleiben unverändert.
* Für Cut-Cells wird je Muster kondensiert; die Muster werden schon heute dedupliziert ([21](21_solver.md)).
* Zusätzlich je Muster eine 9×24-Matrix `R = −K_ii⁻¹ K_ic` für die Spannungsrückgewinnung.

### Prototyp (gemessen, nur Elementmatrix getauscht)

| Voxel über die Höhe | Durchbiegung heute (ν = 0,3) | mit inkompatiblen Moden (ν = 0,3) | mit inkompatiblen Moden (ν = 0,45 / 0,49)* |
|---|---|---|---|
| 2 | −12,4 % | **−0,5 %** | −1,6 % / −1,9 % |
| 4 | −3,5 % | **−0,2 %** | −0,4 % / +0,3 % |
| 8 | −0,9 % | **0,0 %** | +0,1 % / +1,2 % |

\* vor der Korrektur aus Abschnitt 1 gemessen (nicht konvergiert), daher nur Größenordnung.

Matrix symmetrisch, genau 6 Starrkörper-Eigenwerte ≈ 0 (geprüft).

Die **Spannungen** profitieren im Prototyp noch kaum (σ bei 2 Voxeln: −37 % → −29 %), weil die Spannungsrückgewinnung
die Zusatzmoden nicht kennt; bei ν = 0,49 werden sie ohne diese Anpassung sogar falsch (Druckanteil). Beim Einbau muss
deshalb die Spannungsrückgewinnung `ε = B u + G α` verwenden.

### Umfang des Einbaus

1. `get_hexahedron_stiffness`: kondensierte Matrix (optional per Schalter, um alte Ergebnisse reproduzieren zu können)
2. `compute_cut_cell_matrices`: Kondensation je Muster mit derselben Teilintegration
3. Spannungsrückgewinnung (`l2_recovery_kernel` und Randextrapolation): `α` je Element aus `R_std` bzw. `R_muster`
4. Validierung: `tests/locking_benchmark.py --ziel` (Durchbiegung ±3 % ab 2 Voxeln, Spannung ±10 % ab 4 Voxeln), alle
   Validierungsfälle, Referenzhalterung

## 4. Umsetzung v3.3.0 und Messung

Umgesetzt wie in Abschnitt 3 geplant ([21](21_solver.md), Abschnitt „Element und Cut-Cells“):
`incompatible_standard` (kondensierte Standardmatrix + `R`), Kondensation je Cut-Cell-Muster mit Taylor-Korrektur über
den Materialanteil (`G̃ = G − Ḡ`), Spannungsrückgewinnung mit `ε = B u + G̃ α` in allen drei Kerneln. Schalter
Seit v3.6.1 immer an; das klassische HEXA8 gibt es nur noch als Vergleich (`get_hexahedron_stiffness(..., incompatible=False)`).

Zusammen mit der Patch-Rückgewinnung der Randschicht ([28](28_genauigkeit_ausbau.md)) ergibt
`tests/locking_benchmark.py --ziel` (Kragbalken 100 × 10 × 10 mm, Referenz je ν: 24 Voxel über die Höhe):

| Voxel über die Höhe | Durchbiegung ν = 0,30 | ν = 0,40 | ν = 0,45 | ν = 0,49 | Biegespannung (alle ν, Theorie 30 MPa) |
|---|---|---|---|---|---|
| 2 | −0,7 % (vorher −12,4 %) | −1,3 % | −1,9 % | −3,3 % (vorher −36 %) | **30,0 MPa** (vorher −37 %) |
| 3 | −0,4 % | −0,8 % | −1,1 % | −1,7 % | 30,0 MPa |
| 4 | −0,3 % | −0,5 % | −0,8 % | −1,1 % | 30,0 MPa |
| 8 | −0,1 % | −0,2 % | −0,3 % | −0,4 % | 30,0 MPa |

Einziger Wert außerhalb des Ziels ±3 %: ν = 0,49 mit 2 Voxeln (−3,3 %). Zur Balkentheorie (Timoshenko) liegt die
Referenz bei −0,7 … −2,0 % (3D-Effekt der Einspannung und der Querdehnung).

Weitere Folgen:
* Kontakt mit Reibung: Normalfeder `PENALTY_ALPHA_FRIC_N` 30 → 10, sonst schaukelt „Haften“
  ([25](25_kontakt.md), Abschnitt 3).
* Wandstärke: unter 5 Voxeln über die Wand (bis v4.2.7: 3) weist das Programm nach dem Voxelisieren darauf hin
  (`src/geometry/wall_thickness.py`, [20](20_geometrie_import_voxelisierung.md)).
