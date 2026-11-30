# 43 – Spannungen an Lagern: vorbereitete Umsetzung N1–N4

[← Hauptdokument](00_INDEX.md)

Wochenlimit). Herleitung und Abgleich mit dem Versuchsprotokoll: 35 § 8 (Analyse
13.10.2026). Vor dem Umsetzen [33](33_entscheidungen_messwerte.md) lesen, danach dort eintragen; Toleranzen nicht ändern.

## 0. Ausgangslage in Zahlen

| Fall | Messgröße | heute | Problem |
|---|---|---|---|
| H4 Rohr außen eingespannt, schräg | σ_vM an der Einspannung, Mittel / größte Abw. | −1,70 % / **−8,78 %** (fein: −11,6/−6,6/−9,5/−7,0 %) | B: Streuung, konvergiert nicht |
| T09 dasselbe achsparallel | σθ, σr an der Einspannung (ein Punkt) | −2,63 / −2,60 % | am Umfang bis −14 % ([33](33_entscheidungen_messwerte.md), I1.4-Messung) |
| H1 Rohr schräg, Innendruck | Maximum σ_vM | 308 MPa an der Lagerkante, 257,7 außerhalb | A: Singularität (Hinweis `lagerkante`) |

Ursache von B: `WarpSolver._surface_conditions` (`src/physics/solver.py` ~1608) lässt Dreiecke auf Lagerflächen
aus (`known &= ~on`). Randknoten an einer Einspannung bekommen `surf_mode = 0` → `boundary_spr_kernel` (~1004)
extrapoliert frei aus der Ausgleichsfunktion, deren Punkte in Randzellen nur mit `SPR_CUT_WEIGHT = 0,1` zählen.

## 1. Übersicht: Umfang, Aussicht, Probleme

| # | Maßnahme | Ziel | Umfang | Rechenzeit | Aussicht auf Gewinn | Hauptproblem |
|---|---|---|---|---|---|---|
| N1 | Lager als Randbedingung der Rückgewinnung | B | **S** (~60 Zeilen, 2 Stellen) | < 1 s Nachlauf | **hoch (~70 %)** für H4/T09 | Knoten an der Lagerkante (zwei Flächen) |
| N2 | Lagerreaktion als σ·n an der Lagerfläche | B (Rest) | M (~150 Zeilen) | +1–2 s | mittel (~50 %), nur falls N1 nicht reicht | rohe Reaktionen in Randzellen knotig |
| N3 | Nachgiebiges Lager (Bettung N/mm³) als Option | A | M (Solver ~40, Oberfläche ~80 Zeilen) | ≈ 0 bei weicher, bis ×4 bei sehr steifer Bettung | **hoch** – macht die Lagerkante endlich (Modelländerung, kein Rechentrick) | Ergebnis hängt von der Eingabe ab; Starrkörper bei fehlender Sperrung |
| N4 | Augmented Lagrange auf den Hybrid-Federn | B | M–L (~120 Zeilen) | +30–100 % (nur gekrümmte Lager) | mittel (~50 %) | Schleife kann pendeln (wie früher beim Verbund) |

Empfohlene Reihenfolge: N1 → Einzelfälle H4, T09, H1, C1, C2, T03, T04 → volle Suite → nur wenn H4 weiter rot: N2,
danach N4. N3 unabhängig davon als Bedienoption.

## 2. N1 – Lager als Randbedingung der Rückgewinnung

**Ergebnis v4.0.3: verworfen.** Code wie unten eingebaut und an H4 gemessen: größte Abweichung an der Einspannung
−8,78 → −8,54 %, Mittel −1,70 → −1,84 % – kein nennenswerter Gewinn. Die Streuung entsteht in der Lösung, nicht in
der Rückgewinnung ([33](33_entscheidungen_messwerte.md)). Damit rückt **N4** (bzw. die Ursache u ≠ 0 an der echten
Lagerfläche) nach vorn; N2 baut auf N1 auf und ist damit ebenfalls fraglich.

**Prinzip.** Auf einer festen Fläche ist u = 0 → alle tangentialen Ableitungen von u sind 0 → ε₁₁ = ε₂₂ = ε₁₂ = 0
(lokale Achsen t₁, t₂, n). Die Normalzeile (ε_nn, ε_n1, ε_n2) bleibt aus der Ausgleichsfunktion (vom Inneren gut
bestimmt). Gleitlager (reibungsfrei): σ_n1 = σ_n2 = 0 → ε_n1 = ε_n2 = 0, Rest bleibt. Das ist die Umkehrung der
heutigen Bedingung an Druckflächen (dort bleiben die Tangentialdehnungen und die Normalzeile wird gesetzt).
Beleg: T09 Theorie σθ = ν/(1−ν)·σr (−23,077 = 0,4286 · −53,846) folgt genau aus ε_θθ = ε_zz = 0.

**Gilt nur für:** „Fest“, „Scharnier/Pinned“ (Modus 2) und „Gleitend/Symmetrie“ (Modus 3). **Nicht** für
„Verschiebung Vektor/Normal“ (u ≠ 0, tangentiale Dehnung nur bei starrer Vorgabe 0) und Zylinderlager (gemischt) –
diese bleiben wie heute ausgelassen.

### 2.1 Vorbereiteter Code – Kernel (`boundary_spr_kernel`, nach dem Block `if surf_mode[tid] == 1:`)

```python
    if surf_mode[tid] == 2 or surf_mode[tid] == 3:   # Lagerfläche (ab vX): 2 = fest, 3 = gleitend
        nv = surf_n[tid]
        t1 = wp.vec3(1.0, 0.0, 0.0)
        if wp.abs(nv[0]) > 0.9:
            t1 = wp.vec3(0.0, 1.0, 0.0)
        t1 = wp.normalize(t1 - wp.dot(t1, nv) * nv)
        t2 = wp.cross(nv, t1)
        Q = wp.mat33(t1[0], t1[1], t1[2], t2[0], t2[1], t2[2], nv[0], nv[1], nv[2])
        Es = wp.mat33(eps_s[0], 0.5 * eps_s[3], 0.5 * eps_s[5],
                      0.5 * eps_s[3], eps_s[1], 0.5 * eps_s[4],
                      0.5 * eps_s[5], 0.5 * eps_s[4], eps_s[2])
        El = Q @ Es @ wp.transpose(Q)
        Ec = El
        if surf_mode[tid] == 2:                      # fest: tangentialer Block = 0, Normalzeile bleibt
            Ec = wp.mat33(0.0, 0.0, El[0, 2],
                          0.0, 0.0, El[1, 2],
                          El[2, 0], El[2, 1], El[2, 2])
        else:                                        # gleitend: kein Schub zur Normalen
            Ec = wp.mat33(El[0, 0], El[0, 1], 0.0,
                          El[1, 0], El[1, 1], 0.0,
                          0.0, 0.0, El[2, 2])
        D = wp.transpose(Q) @ (Ec - El) @ Q
        eps_n[0] = eps_n[0] + D[0, 0]
        eps_n[1] = eps_n[1] + D[1, 1]
        eps_n[2] = eps_n[2] + D[2, 2]
        eps_n[3] = eps_n[3] + 2.0 * D[0, 1]
        eps_n[4] = eps_n[4] + 2.0 * D[1, 2]
        eps_n[5] = eps_n[5] + 2.0 * D[0, 2]
```

Tipp: den gemeinsamen Teil (Tangentenbasis, `El`, Rückdrehung) mit Modus 1 zusammenlegen (eine `if`-Kette über
`surf_mode`), damit Modus 1 bitgleich bleibt – Prüfung: Suite ohne Lager-Fälle unverändert.

### 2.2 Vorbereiteter Code – `_surface_conditions`

In der Schleife über `bc_meshes` die Lagerflächen nicht nur ausblenden, sondern merken:

```python
        # vorher: bc_meshes.append((fm, p_val, parts))
        mode = 0
        if bc["type"] == "support":
            st = bc.get("subtype", "")
            if st.startswith("Fest") or st.startswith("Scharnier"):
                mode = 2
            elif st.startswith("Gleitend"):
                mode = 3
        bc_meshes.append((fm, p_val, parts, mode))
...
            tri_mode = np.ones(len(tri), dtype=np.int32)          # 1 = Spannungsvektor bekannt
            for fm, p_val, parts, mode in bc_meshes:
                ...
                on = points_distance_to_mesh(fm, ct) < tol
                if mode in (2, 3):
                    tri_mode[on] = mode                           # Lagerfläche: eigene Bedingung
                elif p_val is None:
                    known &= ~on
                else:
                    tri_p[on] = -p_val
...
            smode[sel] = tri_mode[kid[out_f.numpy()[ok]]]          # statt smode[sel] = 1
```

Zu prüfen: wie `bc["type"]` für Lager heißt (`"support"`?) und dass Lager mit `value` (vorgegebene Verschiebung)
ausgeschlossen bleiben. `known` bleibt für Lagerdreiecke wahr, die Suche findet also Lager- und freie Flächen; es
gilt die **nächste** Fläche. Kontaktteil darunter (`d_reg`) ist nur für `smode == 1` gedacht → dort
`smode[idx] >= 1` verwenden.

### 2.3 Tests (neu, `tests/test_lager_rueckgewinnung.py`, Rechenweg `tests/gui_like.py`)

| Test | Aufbau | Erwartung (exakt) | Grenze |
|---|---|---|---|
| a) einachsige Dehnung achsparallel | Würfel 40 mm, unten fest, 4 Seiten gleitend, oben Druck p = 100 MPa | überall σ_z = −p, σ_x = σ_y = −p·ν/(1−ν) = −42,86 MPa (ν 0,3); an der festen Fläche ausgewertet | ±1 % |
| b) dasselbe schräg | Würfel um 30° (z) und 20° (x) gedreht | wie a) im gedrehten System, an allen Oberflächenpunkten der festen Fläche: Mittel und größte Abweichung | Mittel ±1 %, Max ±3 % |
| c) Zylinderfläche fest | T09-Geometrie, Messung über den Umfang 0–90° (36 Punkte) statt nur x = 0 | σθ/σr = ν/(1−ν) an jedem Punkt, σr gegen Lamé | ±5 % je Punkt |
| d) Gleitlager | Quader auf gleitender Fläche, Querschub über die Last | σ_nt an der Gleitfläche = 0 | < 1 % von σ_max |
| e) keine Nebenwirkung | Suite-Fälle ohne Lager-Messung (K1–K6, H2, H3, H5) | bitgleich zu v4.0.x | 0 |

Validierung: H4 „größte Abweichung“ soll in ±5 % (heute −8,78 %); H1, C1, C2, T03, T04, T09 nicht schlechter.

### 2.4 Mögliche Probleme

- **Lagerkante:** Knoten, deren nächste Fläche zufällig die Lagerfläche ist, obwohl sie an der freien Kante sitzen,
  bekommen ε_t = 0 → an der Kante evtl. andere (nicht „richtigere“) Spitzenwerte. Die Kante bleibt singulär;
  Hinweis `lagerkante` bleibt. Ggf. Knoten mit beiden Flächen < 0,5 Voxel → Modus 0 (wie heute).
- **Hybrid-Lager:** u ist an der echten Fläche nur näherungsweise 0 (weiche Federn α = 3). Die Bedingung ist trotzdem
  die physikalisch richtige; falls die Verschiebungen dort spürbar ≠ 0 sind, ist das ein Fehler der Lösung, den N4 behebt.
- **Dünne Wand mit Lager auf beiden Seiten:** Normalorientierung wie bisher über die Innen/Außen-Probe (`ok`).
- Rechenzeit: eine zusätzliche Abstandsabfrage je Lagerfläche (wie bisher schon) – unverändert.

## 3. N2 – Lagerreaktion als σ·n an der Lagerfläche

**Prinzip.** Reaktionskräfte je Lagerknoten R = K·u − f (exakt, wie die Schnittkräfte seit v3.10.0,
[14](14_schnittansicht.md)). Flächenpressung t auf der Lagerfläche aus der konsistenten Verteilung rückwärts:
M_Γ t = R mit M_Γ,ij = ∫ N_i N_j dA über die feinen Dreiecke der Lagerfläche (dieselben Dreiecke und `locate` wie
`_surface_traction_consistent`). Mit N1 zusammen ist der ganze Tensor an der Fläche bestimmt:
ε_t = 0 (3 Größen) und σ·n = t (3 Größen) → keine Extrapolation mehr.

**Vorbereiteter Ablauf (Skizze):**

```python
def _support_traction(self, bc, u, f):
    R = self._apply_K(u) - f                          # wie section_forces: -Σ K_elem·u, nur Lagerknoten
    tris, area, cell, N = self._surface_triangles_located(bc)   # wie _surface_traction_consistent
    M = scipy.sparse.coo_matrix(...)                  # Σ_Dreiecke area · N_i N_j (nur Knoten der Lagerzellen)
    M_lump = M.sum(axis=1)                            # erst gelumpt testen, dann konsistent (CG, ~20 It.)
    t_node = R[nodes] / M_lump                        # N/mm² je Knoten
    return t_node                                     # -> surf_mode 4: σ·n = t (statt nur σ_nn = -p)
```

Kernel: Modus 4 wie Modus 1, aber mit vollem Vektor t (σ_nn = t·n, σ_n1 = t·t₁, σ_n2 = t·t₂) und tangentialem
Block 0 (N1). Dafür `surf_p` von Skalar auf `vec3` erweitern.

**Tests:** Summe t·A = Summe der Lagerkräfte = −Last (±1e-6 relativ); Test a)/b) aus 2.3: t = (0, 0, p) überall
(±1 %); T09: t·n = σr nach Lamé am Umfang (±5 %).

**Probleme:** Reaktionen der Randzellen sind knotig (Schachbrett wie früher der rohe Kontaktdruck, bis +870 %,
[25](25_kontakt.md) § 12); Gegenmittel aus v3.7.0: Gewichte je Knoten der Kopplung. Lager mit Federzeilen: R muss
die Federkräfte enthalten (Federanteil `rows_apply_kernel`). Aufwand M; nur angehen, wenn N1 nicht reicht.

## 4. N3 – Nachgiebiges Lager (Bettung)

**Prinzip.** Neue Lagerart „Elastisch gebettet“ mit Bettungsziffer c in N/mm³ (je Richtung oder nur normal).
Energie ½ c ∫ |u|² dA über die echte Lagerfläche – dieselben Federzeilen wie das Hybrid-Lager (`_support_rows`),
nur mit k = c·A statt `SUPPORT_ALPHA·E·A/h` und **ohne** exakte Sperrung der Außenknoten. Physikalisch: Gegenstück
gibt nach → Lagerkante endlich und netzunabhängig.

**Vorbereiteter Code (Skizze):**

```python
# main.py: SUPPORT_TYPES nur hinten anhängen (Doku 11)
SUPPORT_TYPES.append("Elastisch gebettet (Bettung N/mm³)")
# Zusatzwert: bc["bedding"] = c  (EXTRA_BC_KEYS ergänzen, gespeichert im Projekt)

# solver.py, beim Aufbau der Lager:
if "gebettet" in bc.get("subtype", ""):
    nodes, w, elems, k = self._support_rows(bc, cells, sliding=False)
    k = k / (SUPPORT_ALPHA * E / h) * bc["bedding"]     # k = c·A je Federpunkt
    rows.append((nodes, w, elems, k))                   # keine Projektoren für diese BC
```

Lagerzeilen müssen dann auch **ohne** gesperrte Knoten die Starrkörperbewegung verhindern → Warnung
„Starrkörperbewegung“ prüfen (Federn zählen als Lager) und die Stabilisierungswarnung (`stabilisierung`) nicht
auslösen.

**Tests:** (a) Block 40×40×20 mm auf gebetteter Unterseite, Druck p oben: Setzung u = p/c (±1 %), σ_z = −p
überall (±1 %); (b) c → sehr groß (10⁶ N/mm³) ≈ fest (σ wie „Fest“ ±2 %), Iterationen protokollieren;
(c) Kragbalken auf gebetteter Stirnfläche: Maximum an der Lagerkante beim Verfeinern (3 Netze) konvergent
(Änderung < 3 %), mit „Fest“ zum Vergleich steigend.

**Probleme:** Ergebnis hängt von c ab (Entscheid, im Hinweistext nennen); sehr steife Bettung →
Kondition wie α = 100 (Referenzhalterung ×4,5 Iterationen, [33](33_entscheidungen_messwerte.md)) → ab c > ~E/h Hinweis „Bettung
praktisch starr – Lager ‚Fest‘ nehmen“. Hinweis `lagerkante` für gebettete Lager nicht melden.

## 5. N4 – Augmented Lagrange auf den Hybrid-Federn

**Prinzip.** Weiche Federn (α = 3, gute Kondition) + Multiplikator λ je Federzeile, der nachgeführt wird, bis
u an der echten Fläche 0 ist: Kraft der Zeile = k·g + λ, Update λ ← λ + k·g (g = Verschiebung am Federpunkt).
Wirkt im Ergebnis wie α → ∞ (α = 100 gab T09 ±1–4 %), ohne steife Matrix. Die Schleife gibt es beim Kontakt schon
(Augmented Lagrange je Knoten, [25](25_kontakt.md)); die Lagerzeilen laufen bereits im selben Zeilenformat.

**Skizze:** in der Lösung nach dem ersten PCG: `for it in range(4): g = rows_eval(u); if max|g| < 1e-3·u_max: break;
lam += k*g; rhs = f - rows_force(lam); u = pcg(rhs, x0=u)` (Warmstart).

**Tests:** H4 größte Abweichung in ±5 %; T09 am Umfang ±5 %; Iterationen gesamt ≤ 2× heute (Referenzhalterung messen);
`max|g|` sinkt monoton (sonst als nicht konvergiert melden – keine Dämpfung/Hysterese, [33](33_entscheidungen_messwerte.md)
§ 5: verdeckt Fehler).

**Probleme:** Rechenzeit +30–100 % für Modelle mit gekrümmten Lagern; mit Kontakt zusammen zwei verschachtelte
Schleifen (gemeinsam führen). Nur angehen, wenn N1 (+ N2) H4 nicht in die Toleranz bringt.
