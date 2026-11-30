# 44 – Augmented Lagrange an Lagern und Zeitbilanz (Untersuchung)

[← Hauptdokument](00_INDEX.md)

Stand: 13.10.2026, v4.0.4 – **Untersuchung, nichts im Programm geändert.** Auftrag des Nutzers: erklären, was
Augmented Lagrange ist; untersuchen, wie es mit möglichst wenig Rechenzeit eingebaut werden kann; die größten
Zeitfresser finden, damit die Mehrzeit durch Einsparungen an anderer Stelle ausgeglichen wird. Vorgeschichte:
[43](43_lager_spannungen_vorbereitung.md) (N1 verworfen), 35 § 8.

## 1. Was ist Augmented Lagrange? (einfach erklärt)

Ein Lager soll eine Fläche festhalten: Verschiebung u = 0. Dafür gibt es drei Wege:

1. **Hart festnageln** (heute bei geraden, gitterparallelen Flächen): Die Knoten auf der Fläche dürfen sich gar nicht
   bewegen. Exakt – aber nur möglich, wenn Knoten genau auf der Fläche liegen. Bei schrägen oder gekrümmten Flächen
   schneidet die Fläche die Voxel irgendwo; dann gibt es dort keine Knoten.
2. **Federn** (Penalty): Man hängt die echte Fläche über Federn an die Wand. Weiche Federn → die Fläche gibt etwas
   nach (Fehler). Steife Federn → genau, aber der Löser braucht viel mehr Iterationen (gemessen ×4,5).
   Heute: Hybrid-Lager = Knoten außerhalb hart festnageln + **weiche** Federn (α = 3) an der echten Fläche.
3. **Augmented Lagrange** = weiche Federn **plus Nachspannen**: Man rechnet mit weichen Federn, schaut, wie weit
   die Fläche noch nachgibt (Spalt g), und legt an jeder Feder eine zusätzliche feste Kraft λ an, die genau diesen
   Rest zurückdrückt. Dann rechnet man noch einmal. Nach wenigen Runden ist g ≈ 0 – als wären die Federn unendlich
   steif, obwohl der Löser nur weiche Federn gesehen hat. Bild: ein Zelt mit Gummi-Abspannleinen; nach dem ersten
   Aufstellen zieht man jede Leine so weit nach, wie der Hering noch gewandert ist.

Wichtig für die Rechenzeit: Beim Nachspannen ändert sich **nur die rechte Seite** (die Kräfte λ), nicht die
Steifigkeitsmatrix. Voxelnetz, Randzellen, Lager-Federn und Multigrid bleiben gleich – jede weitere Runde ist nur ein
PCG-Lauf, der von der vorigen Lösung aus startet (Warmstart).

## 1a. Messung: gibt die Lagerfläche heute nach?

Skript (nicht im Repository): Validierungsfall wie im GUI laden und lösen, Verschiebung |u| an den Punkten der
CAD-Fläche des festen Lagers (VoxelFieldMapper).

| Fall | Punkte | \|u\| Mittel | \|u\| max | u_max Modell | max / u_max |
|---|---|---|---|---|---|
| H4 (schräg, gekrümmt, Hybrid-Lager) | 66 | 4,9·10⁻⁵ mm | 9,7·10⁻⁵ mm | 2,18·10⁻² mm | **0,44 %** |
| T09 (achsparallel, gekrümmt, Hybrid-Lager) | 74 | 6,1·10⁻⁶ mm | 1,7·10⁻⁵ mm | 6,27·10⁻³ mm | 0,26 % |

Einordnung H4: Voxel 0,457 mm; ein Unterschied von ~5·10⁻⁵ mm über ein Voxel entspricht einer Dehnung von ~1·10⁻⁴ –
so groß wie die echte Dehnung an der Einspannung (σ ≈ 30 MPa). Das Nachgeben der „festen“ Fläche reicht also, um die
Spannungen dort um einige Prozent zu verfälschen → Augmented Lagrange setzt an der richtigen Stelle an.

Gegenprobe N1 (v4.0.4, erneut): Patch mit Zählung – 7 708 Randknoten bekamen die Bedingung „festes Lager“, 26 143
„Gleitlager“; H4-Messpunkte danach **unverändert** (−8,78 % / Mittel −1,70 %). Der erste Versuch (v4.0.3) ergab −8,54 % mit
demselben Code – der Unterschied zur Wiederholung ist ungeklärt; beide Läufe zeigen keinen Gewinn. Warum auch 7 708 geänderte Knotenwerte die Messpunkte nicht bewegen, ist offen (zu prüfen: welche Knoten die
Interpolation an den Messpunkten nutzt). N1 bleibt verworfen.

## 1b. Messung: steifere Lagerfedern (Grenzfall von Augmented Lagrange)

Augmented Lagrange konvergiert gegen das Ergebnis mit unendlich steifen Federn. Vorab gemessen, indem nur
`SUPPORT_ALPHA` erhöht wurde (Hybrid-Lager, Außenknoten weiter hart gesperrt), H4 Auflösung 120, `run_validation --case`:

| SUPPORT_ALPHA | PCG-Iterationen / Zeit | H4 innen Mittel / max | H4 Einspannung Mittel / max |
|---|---|---|---|
| **3 (heute)** | **43 / 0,7 s** | −0,21 / −0,96 % | **−1,70 / −8,78 %** |
| 10 | 90 / 1,5 s | −0,54 / −1,18 % | −2,91 / −7,95 % |
| 30 | 270 / 4,3 s | −0,68 / −1,26 % | −6,40 / −11,54 % |

(T09: 23 It. bei α = 10, 43 It. bei α = 30; Messwerte wegen eines Ausgabefehlers im Messskript nicht erfasst.)

**Befund – wichtig:** Steifere Federn machen H4 **schlechter** (Mittel −1,7 → −6,4 %) und kosten Iterationen. Mit hart
gesperrten Außenknoten **und** starrer Bedingung an der echten Fläche ist die angeschnittene Zelle überbestimmt (eine
trilineare Zelle erfüllt „Außenknoten fest“ und „u = 0 mitten in der Zelle“ nur, wenn sie fast starr wird) → Lager zu
steif, Spannung an der Einspannung zu klein. **Augmented Lagrange auf dem heutigen Hybrid-Lager würde genau diesen
Grenzfall erzwingen und H4 verschlechtern** → N4 aus [43](43_lager_spannungen_vorbereitung.md) § 5 verworfen.

Für eine Variante **ohne** harte Sperrung spricht: v3.3.0 „steife Federn je Flächenstück, α = 100, ohne Sperrung“ gab
T09 ±1–4 % (heute 5,2/6,6 % am Umfang), kostete aber ×4,5 Iterationen ([11](11_randbedingungen.md)). Augmented
Lagrange ist das Mittel, dieses Ergebnis **mit weichen Federn** zu erreichen → Vorschlag **N4b** (§ 4).

## 2. Gerade Flächen (Biegebalken) – was Augmented Lagrange dort bringt

Hinweis des Nutzers: Die Überhöhung gibt es auch an geraden Flächen, z. B. an der Einspannung eines Biegebalkens.
Richtig – aber mit anderer Ursache als die Streuung auf gekrümmten Flächen:

- Liegt die Einspannfläche **parallel zum Voxelgitter** (Stirnfläche eines achsparallelen Balkens), liegen Knoten genau
  auf der Fläche und werden **exakt** gesperrt (kein Hybrid-Lager, [11](11_randbedingungen.md)). u = 0 gilt dort schon
  exakt – **Augmented Lagrange ändert daran nichts.**
- Die Spitze sitzt an den **Rändern der Einspannfläche** (Kante fest → frei, Ecken):
  1. Singularität der Lagerkante (Problem A, 35 § 8): wächst mit jeder Verfeinerung
     (H1: 308 MPa an der Kante, 257,7 MPa außerhalb).
  2. Behinderte Querdehnung: eine starre Wand verhindert auch die Querkontraktion der Randfaser; die Spannung an der
     Einspannkante liegt deshalb auch physikalisch (für eine wirklich starre Wand) über σ = M/W.
- **Messung v4.0.6 (T02 Kragbalken, Einspannung gitterparallel, exakt gesperrt):** größte σ_vM im Querschnitt bei
  x = 0 / 0,1 L / 0,25 L für drei Netze:

  | Auflösung | x = 0 (Einspannung) | x = 0,1 L | x = 0,25 L |
  |---|---|---|---|
  | 100 | 144,4 MPa | 135,3 MPa | 112,5 MPa |
  | 200 | 172,0 MPa | 135,3 MPa | 112,5 MPa |
  | 300 | **194,6 MPa** | 135,3 MPa | 112,5 MPa |

  Balkentheorie (M linear, aus x = 0,25 L hochgerechnet): 150 MPa an der Einspannung, 135 MPa bei 0,1 L. Schon eine
  Querschnittsbreite von der Einspannung entfernt stimmt das Ergebnis netzunabhängig auf 0,1 %; direkt an der
  Einspannung steigt der Wert mit jeder Verfeinerung (144 → 172 → 195 MPa) – die Singularität der Lagerkante, keine
  Ungenauigkeit des Lösers. Augmented Lagrange hätte hier nichts zu tun (u = 0 ist bereits exakt).
- Abhilfe nur über das **Modell**: nachgiebiges Lager (N3, Bettung) bzw. Auswertung mit Abstand (Hinweis `lagerkante`).
  Bei einer **schrägen** geraden Fläche (nicht gitterparallel) gilt das Hybrid-Lager wie bei gekrümmten Flächen – dort
  wirkt zusätzlich dasselbe wie bei H4.

## 3. Zeitbilanz heute – die größten Zeitfresser

Gemessen v4.0.4 (H4, 105 503 Voxel, zweiter Lauf) und aus [27](27_geschwindigkeit.md) (Referenzhalterung, 2,6 Mio. Voxel):

| Phase | H4 (0,1 Mio.) | Referenzhalterung (2,6 Mio.) | Gerät | Bemerkung |
|---|---|---|---|---|
| Voxelisierung inkl. Wandstärken-Hinweis | 0,4 s | 4,3 s + **3,8 s** | CPU (einkernig) | Wandstärke: `distance_transform_edt` 2,7 s; nur bei neuem Netz |
| Vorbereitung, Cut-Cells | 0,4 s | 2,3 s | CPU/GPU | |
| Randbedingungen (inkl. Hybrid-Federzeilen) | 0,4 s | 0,8 s + ~1 s | CPU | |
| Multigrid-Aufbau | 0,4 s | 2,3 s | GPU | bei reiner Laständerung wiederverwendbar |
| **Solver (PCG)** | **0,7 s** | **4–6 s** | GPU | fp64-Produkt 22,5 ms, V-Zyklus fp32 ~41 ms |
| Spannungen, Rückgewinnung | 0,2 s | 1,5 s | GPU | |
| **Ergebnisanzeige aufbauen** | (Test ohne Anzeige) | **4,8–6,4 s** | CPU (VTK, numpy) | Verfeinerung 3,0 s, LOD 1,1 s, VTK-Filter ~1,8 s |
| Hinweise zum Ergebnis | 0,15 s | 0,4–0,5 s | CPU | |

**Größte Zeitfresser bei großen Modellen:** (1) Ergebnisanzeige auf der CPU 5–6 s, (2) PCG 4–6 s, (3) Voxelisierung +
Wandstärke ~8 s (nur bei neuem Netz), (4) Multigrid-Aufbau 2,3 s. Bei kleinen Modellen ist jede Phase < 1 s.

## 4. Augmented Lagrange mit möglichst wenig Mehrzeit (N4b)

1. Hybrid-Lager **ohne** harte Sperrung der Außenknoten: nur weiche Federn an der echten Fläche (α = 3).
   v3.5.0 „nur Außenknoten/zu weich“ gab ±30–40 % – das holt die Nachspann-Schleife auf:
2. λ ← λ + k·g je Federzeile (g = Verschiebung am Federpunkt); neue rechte Seite f − Σλ; PCG mit Warmstart.
   **Matrix und Multigrid bleiben gleich**, nur die rechte Seite ändert sich.
3. Abbruch, wenn max |g| < 10⁻³ · u_max. Rückgang je Runde etwa k/(k + K_lokal), K_lokal ~ E·h → bei α = 3 grob
   Faktor 4 je Runde → **3–4 Runden**.

Zeit sparen in der Schleife:
- **Lockere Toleranz in den Zwischenrunden** (PCG 10⁻³ statt 10⁻⁶), nur die letzte voll genau → Zwischenrunde ~⅓ Lauf.
  (Für die **Kontaktschleife** umgesetzt in v4.2.29, Paket Z6: 1e-5 statt 1e-8, solange der Zustand weit weg ist;
  K4 196 → 93 PCG-Iterationen; Endergebnis nicht bitgleich, aber näher am Fixpunkt – [25](25_kontakt.md) § 4.)
- **Warmstart** – kleine Änderung der rechten Seite → wenige Iterationen.
- **Mit der Kontaktschleife zusammenlegen** (Modelle mit Kontakt haben schon eine äußere Schleife, [25](25_kontakt.md)).
- **Nur bei Hybrid-Lagern**; gitterparallele Lager bleiben exakt, ohne Schleife.

Mehrzeit geschätzt: +1–1,5 PCG-Läufe → H4 +0,7–1 s, Referenzhalterung +4–8 s, nur Modelle mit Hybrid-Lager. Aussicht: mittel
(Beleg v3.3.0 α = 100 ohne Sperrung: T09 ±1–4 %). Risiko: erste Runde weich; konvergiert die Schleife nicht, ehrlich
„nicht konvergiert“ melden (keine Dämpfung/Hysterese, [33](33_entscheidungen_messwerte.md) § 5).

**Messschritt durchgeführt (v4.0.5):** H4 (Auflösung 120) mit festem Lager **nur über Federn**, ohne harte Sperrung der
Außenknoten (Gleitlager unverändert), temporärer Schalter, Code danach zurückgesetzt:

| Variante | PCG-It. | innen Mittel / max | Einspannung Mittel / max |
|---|---|---|---|
| heute (Hybrid, α = 3, Außenknoten gesperrt) | 43 | −0,21 / −0,96 % | −1,70 / −8,78 % |
| nur Federn, α = 3 | 37 | −0,16 / −0,94 % | −2,15 / −9,35 % |
| nur Federn, α = 100 (≈ Ergebnis von N4b) | 103 | −0,58 / −1,13 % | −2,67 / **−12,66 %** |

**Ergebnis: N4b verworfen.** Auch ohne harte Sperrung wird H4 schlechter, je genauer u = 0 an der echten Fläche
erzwungen wird. Die Hypothese „die Streuung kommt vom Nachgeben der Lagerfläche“ (§ 1a) ist damit **widerlegt**: Das
Nachgeben (0,44 % von u_max) ist nicht die Ursache, eine starrere Bedingung verschlechtert die Spannung an der
Einspannung. Wahrscheinliche Ursache: Eine trilineare Zelle, die von der Lagerfläche geschnitten wird, kann den
Verschiebungsverlauf „0 an der Fläche, linear wachsend dahinter“ nicht abbilden, wenn die Bedingung mitten in der Zelle
sitzt (Zwang sperrt die Zelle, „constraint locking“); weiche Federn lassen genau so viel Nachgeben zu, dass das wenig
schadet. **Augmented Lagrange ist für dieses Problem nicht der richtige Weg** – es erzwingt genau den starren Grenzfall.
Der Einbau samt Zeitausgleich (§ 5) ist damit für die Lager **nicht** nötig; die Einsparungen S1–S8 bleiben als
allgemeine Beschleunigung gültig.

Was bleibt für H4 (nur nach Zustimmung, nicht gemessen): Submodell an der Einspannung (fein), ein reicheres Element nur
in den Lager-Randzellen (inkompatible Moden gibt es schon im Inneren, [26](26_elementgenauigkeit_locking.md)), oder die
Grenze ehrlich als Hinweis stehen lassen (heute: `lager_schraeg`).

## 5. Einsparungen, um die Mehrzeit auszugleichen

Ziel des Nutzers: Augmented Lagrange ohne zusätzliche Gesamtzeit. Kandidaten (Zahlen [27](27_geschwindigkeit.md) § 3
und § 3 oben):

| # | Maßnahme | Einsparung (Referenzhalterung) | Aufwand | Risiko |
|---|---|---|---|---|
| S1 | **Ergebnisanzeige parallel vorbereiten**: wertunabhängige Teile (LOD-Netz, Flächenzerlegung) in einem Hintergrund-Thread, während die GPU rechnet (heute wartet die CPU) | 2–3 s | M | VTK im Thread nur mit Daten, nie mit Fenstern |
| S2 | **Gemischte Genauigkeit im äußeren PCG** (fp32-Produkt mit Element-Translation, Summe fp64, exaktes Residuum alle ~10 It.) – **umgesetzt v4.2.6, Referenzhalterung PCG −10 %** (§ 8.4) | ~20 % PCG ≈ 1 s je Lauf | M | Kontakt-Toleranz 1e-8 prüfen |
| S3 | **Wandstärken-Hinweis** auf die GPU bzw. nicht blockierend | 3,8 s je Voxelisierung | S–M | – |
| S4 | **Wiederverwenden bei reiner Laständerung / weiteren Lastfällen** (Voxel, Cut-Cells, Lager, Multigrid) | ~8 s im 2. Lauf | S–M | „nur Last geändert“ sicher erkennen |
| S5 | CUDA-Graph für den V-Zyklus – **verworfen v4.2.6, +0,4 %** (§ 8.4) | ~5 % PCG | S | – |
| S6 | Morton-Reihenfolge auf groben Multigrid-Ebenen – **verworfen v4.2.6, ±0** (§ 8.4) | ~5 % PCG | S | – |
| S7 | `refine_by_value` (Anzeige) auf der GPU – **umgesetzt v4.2.6, Referenzhalterung,8 → 1,2 s, bitgleich** ([33](33_entscheidungen_messwerte.md) SB) | ~2 s | M | bitgleich prüfen |
| S8 | `_build_cells` auf der GPU – **umgesetzt v4.2.6, Referenzhalterung,4 → 0,3 s, bitgleich** ([33](33_entscheidungen_messwerte.md) SB) | ~1 s je Voxelisierung | M | – |

**Bewertung:** Die Mehrzeit von N4b lässt sich mit S1 + S2 + S5 + S6 (zusammen ~4–5 s bei Referenzhalterung) im Lösedurchlauf etwa
ausgleichen; S3/S4 sparen zusätzlich beim Vernetzen bzw. bei weiteren Läufen. Parallelisieren lohnt dort, wo CPU und GPU
heute nacheinander warten (S1); CPU-Phasen mit Threads zu teilen bringt wenig (numpy/scipy/VTK einkernig,
[27](27_geschwindigkeit.md) § 2.7).


1. ~~Messschritt aus § 4~~ – erledigt v4.0.5: N4b lohnt nicht (H4 −12,66 % statt −8,78 %).
2. ~~N4b~~ verworfen. S2, S5, S6 bleiben als allgemeine PCG-Beschleunigung sinnvoll.
3. S1 (Anzeige parallel vorbereiten) – größter Einzelgewinn bei großen Modellen, unabhängig von N4b.
4. Gegen die Lagerkante (auch gerade Flächen, Biegebalken): N3 nachgiebiges Lager – Augmented Lagrange hilft dort nicht.

## 7. Ideen für die Punkte direkt an der Einspannung (Untersuchung ab v4.0.7)

Auftrag des Nutzers: Ideen für die Werte direkt an der Einspannung untersuchen und testen, sauber mitschreiben.
Ausgangspunkt H4: Einspannung Mittel −1,70 %, größte Abweichung −8,78 % (Sollwert σ_vM = 30,769 MPa; ebenso T09:
σr = −53,846, σθ = σz = −23,077 MPa).

Bereits ausgeschlossen: Netzverfeinerung (konvergiert nicht, § 0 in [43](43_lager_spannungen_vorbereitung.md)),
Submodell (entspricht lokaler Verfeinerung – gleiche Grenze), N1, N4, N4b.

### 7.1 Idee R: Spannung an der festen Einspannung aus den Lagerreaktionen (Weiterentwicklung von N2)

**Prinzip.** Die Reaktionskräfte sind exakt (Gleichgewicht K·u, Ergebnisfeld `nodal_forces`, [14](14_schnittansicht.md)),
auch wenn die Spannungen der angeschnittenen Randzellen streuen. An einem Punkt x der festen Lagerfläche mit
Außennormale n:
1. Spannungsvektor t = Σ wᵢ Fᵢ / Σ wⱼ Aⱼ – Knotenkräfte Fᵢ (alle Knoten bis 2 Voxel neben der Fläche; im Inneren
   ist K·u = 0, dort tragen sie nichts bei) und feine Flächenstücke Aⱼ der Lagerfläche (Kanten ≤ ¼ Voxel), beide mit
   demselben Gauß-Kern über den **Abstand entlang der Fläche** (Normalenanteil abgezogen).
2. σ_nn = t·n, Schub τ = t − σ_nn n.
3. Festes Lager: tangentiale Dehnungen 0 → σ₁₁ = σ₂₂ = ν/(1−ν)·σ_nn, σ₁₂ = 0 (Idee aus N1).
4. Voller Tensor → σ_vM. Keine Extrapolation aus Randzellen.

**Messung (Skript `tests/messung_lager_reaktion.py`, Offline-Auswertung, Programm unverändert), H4 Auflösung 120,
36 Punkte 10°–80°, Soll 30,769 MPa:**

| Auswertung | Mittel | größte Abweichung |
|---|---|---|
| heute (Patch-Rückgewinnung) | −1,70 % | −8,78 % |
| Reaktion, Kern über den 3D-Abstand, 3 Voxel | −1,66 % | −2,13 % |
| Reaktion, Kern über den 3D-Abstand, 1 Voxel | −9,03 % | −11,78 % (Knoten neben der Fläche zu schwach gewichtet) |
| **Reaktion, Kern entlang der Fläche, 1,0 Voxel** | +0,01 % | +2,68 % |
| **Reaktion, Kern entlang der Fläche, 1,5 Voxel** | +0,32 % | **+1,17 %** |
| **Reaktion, Kern entlang der Fläche, 2,0 Voxel** | +0,40 % | **+1,01 %** |
| Reaktion, Kern entlang der Fläche, 3,0 Voxel | +0,33 % | +0,69 % |

σ_nn im Mittel −53,85 … −54,06 MPa (Lamé −53,846). Erste grobe Dreiecke der CAD-Fläche (ohne Unterteilung) gaben
unbrauchbare Flächengewichte (±200 %) – Unterteilung ist nötig.

**Netzunabhängigkeit (H4, Kern entlang der Fläche):**

| Auflösung (Voxel) | heute Mittel / max | Reaktion 1,5 Voxel | **Reaktion 2,0 Voxel** | Reaktion 3,0 Voxel |
|---|---|---|---|---|
| 120 (h 0,457 mm) | −1,70 / −8,78 % | +0,32 / +1,17 % | **+0,40 / +1,01 %** | +0,33 / +0,69 % |
| 170 (h 0,323 mm) | −2,32 / −11,55 % | +0,32 / +1,16 % | **+0,42 / +0,82 %** | +0,38 / +0,61 % |
| 255 (h 0,215 mm) | −1,26 / −6,55 % | +0,79 / +2,00 % | **+0,76 / +1,36 %** | +0,66 / +0,86 % |

Ergebnis: Die Streuung an der Einspannung verschwindet (größte Abweichung ≤ 1,4 % statt bis −11,6 %) und das in allen
drei Netzen; leichte Überschätzung +0,4 … +0,8 % im Mittel. Kern 2 Voxel ist ein guter Kompromiss (kleiner Kern
streut, großer Kern verschmiert echte Gradienten). Rechenzeit: ein Kern über die Lagerflächenpunkte – Bruchteile einer
Sekunde (Offline-Skript in Python ohne Optimierung < 1 s für 36 Punkte; für alle Oberflächenpunkte der Anzeige als
GPU-Kernel wie die Feldabbildung).

### 7.2 Prototyp im Solver (v4.0.8, Entwicklungsschalter `FEM_LAGER_REAKTION`, Standard aus)

`WarpSolver._support_reaction_stresses` (nach der Patch-Rückgewinnung): für alle Knoten bis 1 Voxel an der Fläche eines
festen Lagers („Fest“, „Pinned“) Fußpunkt und Außennormale auf der fein unterteilten Lagerfläche, Spannungsvektor aus den
Knotenkräften K·u (Kern 2 Voxel entlang der Fläche), Tensor mit σ_tt = ν/(1−ν)·σ_nn – überschreibt die Knotenspannung.
Prototyp in Python (Schleife je Knoten).

| Fall | heute | mit Prototyp | Zeit „Spannungen und Dehnungen“ |
|---|---|---|---|
| H4 (120), Einspannung Mittel / größte | −1,70 / −8,78 % ❌ | **+0,49 / +1,01 % ✅** | 0,2 → **18,9 s** (6 451 Knoten, Python-Schleife) |
| H4 innen Mittel / größte | −0,21 / −0,96 % | −0,21 / −0,96 % (unverändert) | |

Die Rechenzeit des Prototyps ist für den Einbau unbrauchbar – die Schleife muss als GPU-Kernel laufen (wie
`closest_surface_point_kernel` + eine Summe je Knoten über die Nachbarknoten im Gitter; die Knoten liegen auf einem
regelmäßigen Gitter, Nachbarn über Indizes statt Suchbaum). Erwartet: < 0,1 s.

**Nebenwirkungen (alle Fälle mit festem Lager, Prototyp an):**

| Fall | heute | Prototyp v1 (ganze Lagerfläche) | **Prototyp v2 (Rand der Lagerfläche ausgenommen)** |
|---|---|---|---|
| T09 σr / σθ an der Einspannung (Punkt an der Symmetrieebene) | −2,60 / −2,63 % | −5,08 % ❌ / +1,35 % | **−2,60 / −2,63 %** (Punkt liegt am Rand → unverändert) |
| H4 Einspannung Mittel / größte | −1,70 / −8,78 % ❌ | +0,49 / +1,01 % | **+0,49 / +1,01 % ✅** |
| T02, C1, C2, T04, H1 (alle Messgrößen) | – | unverändert (gleiche Werte wie REPORT) | (v1 geprüft; v2 ändert noch weniger Knoten) |

Prototyp v2: Knoten, deren Fußpunkt näher als 2 Kernbreiten (4 Voxel) am Rand der Lagerfläche liegt, behalten die
heutige Rückgewinnung. Dort ist der Kern einseitig (T09: Übergang zur Symmetrieebene) bzw. die Spannung an der Lagerkante
ohnehin singulär (Hinweis `lagerkante` unverändert). Nachteil: Punkte nahe am Lagerrand profitieren nicht. Besser später:
lokal lineare Kernschätzung (korrigiert den einseitigen Kern) oder Spiegeln an Symmetrieebenen.

**Stand / offen für den Einbau (nach Zustimmung):**
1. GPU-Kernel statt Python-Schleife (heute 19–30 s „Spannungen und Dehnungen“ statt 0,2 s – so nicht einbaubar).
2. Dehnungen konsistent setzen (ε = C⁻¹σ), heute nur Spannungen überschrieben.
3. Baugruppen: Knotenkräfte je Bauteil trennen (Kontakt-/Verbundkräfte sind in K·u nicht enthalten, aber Knoten
   mehrerer Bauteile liegen übereinander).
4. Gleitlager analog (dort nur σ_nn aus der Reaktion, Schub 0, Tangentialdehnungen aus der Lösung).
5. Volle Suite; Schalter danach entfernen (eine Variante).

### 7.3 Eingebaut in v4.1.0 – volle Suite

Idee R ohne Schalter im Programm (`WarpSolver._support_reaction_stresses`, nach der Patch-Rückgewinnung). Für die
Rechenzeit vektorisiert (Paare über Suchbäume, Summen per `bincount`, Blöcke à 4 000 Knoten) und die feinen Dreiecke aus
`_surface_triangles` (≤ 0,5 Voxel, Außennormale) statt einer eigenen Unterteilung auf ¼ Voxel: H4 18,9 → **1,4 s**,
T09 30 → **3,5 s**, Ergebnisse gleich.

**Volle Suite (13.10.2026 19:34, `8c7d271`): 477 / 482 in Toleranz, 32 / 36 Fälle; gegenüber dem letzten Lauf 2 besser,
0 schlechter, 470 unverändert, 10 neu** (neue Prüfungen aus v3.15.1–v4.0.0, erstmals in der Suite).
- besser: H4 Einspannung Mittel −1,70 → +0,49 %, größte Abweichung −8,78 → **+1,01 %** – H4 erstmals grün.
- rot (alle unverändert, bekannte Grenzen): H3 Kerbspannung −12,93 % (Nachrechnung bis −7,63 %), H5 größte Abweichung
  innen +7,09 % / außen +6,09 % (Nachrechnung +3,66 / +2,79 %), K4 σvM unter der Oberfläche +9,78 %, Lochplatten-Prüfung
  in `test_solver_physics`.

Offen: Dehnungen an den gesetzten Knoten konsistent machen (ε = C⁻¹σ), Gleitlager, Baugruppen (Knotenkräfte je Bauteil),
Rand der Lagerfläche (lokal lineare Kernschätzung statt Ausnehmen), GPU-Kernel (heute 1–4 s auf der CPU).

## 8. Nächste Schritte (Stand v4.1.1, nur nach Zustimmung des Nutzers)

Reihenfolge nach Nutzen/Aufwand; je Schritt Einzelfälle, am Ende volle Suite; Versuche in [33](33_entscheidungen_messwerte.md).

| # | Schritt | Warum | Aufwand | Prüfung |
|---|---|---|---|---|
| 1 | **Dehnungen konsistent** an den von Idee R gesetzten Knoten (ε = C⁻¹σ je Werkstoff) | heute zeigen Dehnungen/Vergleichsdehnung an der Einspannung noch die alte Rückgewinnung | S | H4/T09 Dehnung = σ/E-Beziehung; Suite |
| 2 | **Rand der Lagerfläche**: lokal lineare Kernschätzung (Gewichte mit Ausgleich eines linearen Anteils) statt 4 Voxel ausnehmen; an Symmetrieebenen spiegeln | Punkte nahe am Lagerrand profitieren heute nicht (T09-Messpunkt liegt dort) | M | T09 σr/σθ an der Symmetrie-Kante, H4 0°–10° |
| 3 | **Gleitlager**: σ_nn aus der Reaktion, Schub 0, Tangentialdehnungen aus der Lösung | gleiche Streuung wie bei festen Lagern zu erwarten | M | neuer Test: Quader auf schräger Gleitfläche, σ_nn = Last/Fläche |
| 4 | **Baugruppen**: Knotenkräfte je Bauteil (Knoten mehrerer Bauteile liegen übereinander), Kontakt-/Verbundkräfte nicht mitzählen | heute nur geprüft an Einzelbauteilen | M | T08 (Schraube), K-Fälle mit Lager |
| 5 | **GPU-Kernel** statt CPU (Paarsuche über Gitterindizes) | heute 1–4 s je Modell, bei Referenzhalterung mehr | M | Referenzhalterung Zeitbilanz, Ergebnisse bitgleich zur CPU-Fassung |
| 6 | **Neuer Validierungsfall**: schräg eingespannter Kragbalken (gerade, nicht gitterparallele Einspannung) mit Messpunkten im Abstand vom Lagerrand | Hybrid-Lager an ebener schräger Fläche bisher ohne Messung | S | Sollwert Balkentheorie ab 0,1 L |
| 7 | **Nachgiebiges Lager (N3, Bettung N/mm³)** als neue Lagerart | einziger Weg, die Lagerkante (auch beim geraden Biegebalken) endlich zu machen | M | Block auf Bettung: u = p/c; Lagerkante konvergiert |
| 8 | **Einsparungen S1–S8** (§ 5), zuerst S1 (Anzeige parallel vorbereiten) und S4 (Wiederverwenden bei Laständerung) | allgemeine Beschleunigung, unabhängig von den Lagern | M | Zeitbilanz Referenzhalterung |

Weiter offen aus der Suite (rot, unverändert): H3 (kleiner Kerbradius; Submodell vorhanden), H5 (dünne Wand), K4 σvM unter
der Oberfläche (Grenze des Testfalls), Lochplatten-Prüfung im Physiktest.

### 8.1 Umsetzung der nächsten Schritte (v4.1.2)

| # | Ergebnis |
|---|---|
| 1 Dehnungen | **umgesetzt**: an den gesetzten Knoten ε = ((1+ν)σ − ν·tr σ)/E, Gleitungen 2(1+ν)τ/E (Werkstoff je Knoten) |
| 2 Lagerrand | **lokal lineare Kernschätzung verworfen**: T09 an der Kante zur Symmetrieebene σr/σθ −7,32 / +10,54 % (Rand nicht ausgenommen) statt −2,60 / −2,63 %; im Inneren identisch (H4 +0,49 / +1,01 %), aber langsamer (T09 14,7 statt 8,8 s). Vermutliche Ursache: Knoten auf der Symmetrieebene tragen in K·u auch die Reaktion des Gleitlagers. Rand bleibt ausgenommen (`RAND_AUS = 2` Kernbreiten). Möglicher nächster Versuch: an Knoten anderer Lager deren Reaktionsrichtung (Normale des Gleitlagers) aus F entfernen |
| 4 Baugruppen | **umgesetzt**: Knoten und Knotenkräfte nur der Bauteile des Lagers (`node_part`, `_bc_parts`); T08 (Schraube, Baugruppe) unverändert −0,13 / +0,04 / 0,00 % |
| 6 schräger Kragbalken | **umgesetzt** (v4.1.3, Fall H6, grün) |
| 7 nachgiebiges Lager | **umgesetzt** (v4.1.4, Fall H7, grün) |
| 3 Gleitlager | **verworfen** (v4.1.9): σ_nn aus der Reaktion, Schub 0, P σ P aus der Rückgewinnung, nur Hybrid-Gleitlager. Neuer Fall H8 (Würfel schräg auf drei Gleitflächen, 10 MPa): Gleitfläche σ_vM **+2,18 / +2,62 %** statt **−0,12 / −1,44 %** ohne; H2/H4 unverändert, aber Laufzeit H2 11 → 32 s, H4 7,6 → 17 s (CPU-Fassung). Die Rückgewinnung mit σ·n-Bedingung reicht an Gleitflächen; Code entfernt, H8 bleibt als Fall |
| 5 GPU | **umgesetzt** (v4.1.9): `reaction_traction_gpu` (Warp-Hash-Gitter, Summen in fp64) statt Suchbaum-Paaren; Abweichung zur CPU-Fassung relativ 3·10⁻¹⁵ (H4, T09). Zeit der Lagerreaktion H4 1,55 → **0,19 s**, T09 ~3,5 → **0,36 s**. Vorher-Profil H4: Paarsuche 1,17 s, Rechnung über die Paare 1,39 s, Dreiecke 0,22 s. H4/T09/H6/H8 unverändert |
| 5b Lagerreaktion Referenzhalterung | **umgesetzt** (v4.1.10): auf Referenzhalterung kostete die Lagerreaktion nach v4.1.9 noch 2,23 s, davon 1,32 s für die feinen Dreiecke (`_surface_triangles`, 0,5 Voxel, mit Außenprobe). Jetzt 1-Voxel-Dreiecke ohne Orientierung (σ hängt nur von n nᵀ, \|Normalabstand\| und Fußpunkt ab) und Zwischenspeicher je Rechnung (dieselben Dreiecke wie für die Lagerfedern); unbenutzte Zusammenführung der CAD-Fläche entfernt. Referenzhalterung Lagerreaktion **2,23 → 0,27 s**, Rechnung gesamt **26,3 → 20,7 s**. H4 Einspannung +0,49 / +1,01 → +0,48 / +1,00 %, T09/H6/H8/T08 unverändert |
| 8 Einsparungen | S3 (Wandstärken-Hinweis) war schon nicht blockierend (Hintergrund-Thread, `main._start_thin_wall_check`); Randzellen werden bei gleichem Netz schon wiederverwendet (`cut_cache`). **S1 umgesetzt (v4.1.11):** `field_mapping.prepare_result_surface` (Roh-Fläche + Grundunterteilung, werteunabhängig) läuft in einem Hintergrund-Thread auf Kopien der Bauteilnetze, während die GPU rechnet (`main._start_result_surface_prep`); `build_result_surface(..., mapper=, prepared=)` nutzt sie, passt sie nicht → neu unterteilt. Feld-Mapper wird zwischen Solver (`_load_mapper`) und Anzeige geteilt (`main._shared_mapper`, gleiches Netzobjekt). Referenzhalterung: Ergebnisfläche 4,64 → **3,4–3,6 s** (erste Rechnung), **2,81 s** bei weiterer Rechnung auf demselben Netz (Mapper wiederverwendet); PCG unverändert 4,8 s (Thread bremst nicht); Dreiecke gleich (2 028 028 mit/ohne Vorbereitung). test_ui, test_result_export grün. Offen: S2, S4 (Multigrid/Lager bei reiner Laständerung), S5–S8 |

**Schritt 6 (v4.1.3): neuer Validierungsfall `H6_Kragbalken_schraeg`** – T02-Balken um (17°, 23°, 11°) gedreht, ebene
schräge Einspannung (Hybrid-Lager), Messung σ_vM auf der Oberseite über 9 Punkte bei x = 0,1 L und L/2 (Balkentheorie,
±5 %): **−0,59 / −1,01 %** bzw. **−0,60 / −1,06 %** (Mittel / größte), 33 PCG-Iterationen, 4,5 s; Hinweise
`maximum_singular`, `lagerkante` (Maximum an der Einspannkante, richtig gemeldet). Direkt an der Einspannkante wird nicht
gemessen (singulär).

**Schritt 7 (v4.1.4): Lagerart „Elastisch gebettet (Bettung N/mm³)“** – `SUPPORT_TYPES[4]` (hinten angehängt), Feld
„Bettung (N/mm³)“ im Lagerdialog, Projekt-Schlüssel `bedding` (`EXTRA_BC_KEYS`). Solver: nur Federzeilen an der echten
Fläche (`_support_rows(..., bedding=c)`, k = c·A je Punkt, alle drei Richtungen), keine Sperrung. Neuer Validierungsfall
`H7_Block_Bettung` (Quader 40 × 40 × 20, Unterseite c = 100 N/mm³, oben 10 MPa): u_z oben −0,100950 mm (Soll
−0,100952, **0,00 %**), σzz −10,009 MPa (**−0,09 %**), 14 PCG-Iterationen. `test_ui` grün.
Offen: Nachweis, dass die Lagerkante damit netzunabhängig wird (Kragbalken mit gebetteter Einspannung, drei Netze);
Hinweis `lagerkante` wird für gebettete Lager nicht gemeldet (nur „Fest“/„Scharnier“).

**Nachweis Lagerkante mit Bettung (v4.1.5):** T02-Kragbalken, Einspannung als „Elastisch gebettet“ c = 1000 N/mm³ statt
„Fest“, größte σ_vM im Querschnitt (Messskript wie § 2):

| Auflösung | x = 0, **starr** (§ 2) | x = 0, **gebettet** | x = 0,1 L gebettet | x = 0,25 L gebettet |
|---|---|---|---|---|
| 100 | 144,4 MPa | 146,7 MPa | 135,0 MPa | 112,5 MPa |
| 200 | 172,0 MPa | 146,2 MPa | 135,0 MPa | 112,5 MPa |
| 300 | 194,6 MPa | **145,9 MPa** | 135,0 MPa | 112,5 MPa |

Mit nachgiebigem Lager ist der Wert an der Einspannung **netzunabhängig** (Änderung 100 → 300: −0,5 %) und liegt nahe der
Balkentheorie (150 MPa); starr wächst er mit jeder Verfeinerung (+35 %). Abseits der Einspannung gleich wie starr. Damit
ist die Spitze an der Lagerkante – auch beim geraden Biegebalken – über das Modell lösbar, wenn die Nachgiebigkeit des
Gegenstücks bekannt ist.

**Messreihe Bettungsziffer (v4.2.1, Skript `tests/messung_bettung_c.py`):** T02-Kragbalken (200 × 20 × 20 mm,
F = 1000 N, E = 210 000 MPa), Einspannung „Elastisch gebettet“, größte σ_vM im Querschnitt und Spitzenverschiebung.
c = 1000 in v4.1.5 war ein runder Testwert ohne physikalische Begründung – für ein Stahl-Gegenstück viel zu weich
(Faustregel c ≈ E_Gegenstück / Dicke: 10 mm Stahl → c ≈ 21 000 N/mm³).

| c (N/mm³) | σ(x = 0) Netz 100 / 200 / 300 | σ(0,1 L) | u_z Spitze (Netz 300) | Zusatzdurchbiegung Δw (Netz 300) / Theorie |
|---|---|---|---|---|
| fest | 144,4 / 172,0 / **194,6** | 135,3 | −0,953 mm | – |
| 100 | 147,9 / 147,5 / 147,4 | 135,0 | −31,02 mm | −30,07 / −30,03 |
| 1 000 | 146,7 / 146,2 / 145,9 | 135,0 | −3,966 mm | −3,013 / −3,003 |
| 10 000 | 140,3 / 139,7 / 141,4 | 135,1 | −1,258 mm | −0,305 / −0,300 |
| 21 000 | 137,6 / 137,7 / 140,5 | 135,2 | −1,100 mm | −0,147 / −0,143 |
| 100 000 | 137,1 / 143,5 / 146,6 | 135,3 | −0,985 mm | −0,032 / −0,030 |

Theorie Winkler-Einspannung: Δw = F/(c·A) + F·L²/(c·I) (Absenken + Verdrehen der Einspannfläche); Abweichung 0,2–6 %
(fällt mit feinerem Netz). Befunde:
- Abseits der Einspannung (ab 0,1 L) hängt die Spannung praktisch nicht von c ab.
- Die **Verformung** hängt stark von c ab (c = 1000: Spitze 4-mal so weit wie starr). Ein falsch geschätztes c
  verfälscht vor allem die Durchbiegung → c nicht frei raten lassen (Dialog-Umbau unten).
- An der Einspannung bleibt σ für c ≤ 21 000 innerhalb ±2 % netzunabhängig (137–141 MPa). Bei sehr steifer Bettung
  (c = 100 000, E/c = 2,1 mm ≈ 3 Voxel bei Netz 300) wächst der Wert wieder mit dem Netz (137 → 147 MPa): Sobald die
  Voxel kleiner als etwa E/c werden, nähert sich das Lager dem starren Fall. Die Grenze ist endlich, aber für steife
  Gegenstücke ist der Wert direkt an der Kante weiterhin netzabhängig – Hinweis `lagerkante` sinngemäß auch für
  gebettete Lager mit großem c prüfen (offen).

**Geplanter Dialog-Umbau (Wunsch des Nutzers, Paket P3C, `main.py`):** Statt einer Bettungsziffer wählt man das
**Material des Gegenstücks aus der Materialtabelle** und gibt seine **Dicke t** ein; das Programm setzt c = E/t
(angezeigt, Projekt-Schlüssel `bedding` bleibt, dazu `bed_material`, `bed_thickness`). Direkte Eingabe von c nur als
Ausnahme (z. B. Elastomer-/Bodenwerte aus einem Datenblatt).

**Volle Suite Stand v4.1.2–v4.1.6 (14.10.2026 18:01, Lauf Nr. 42, Branch v4.1.7):** 483 / 488 in Toleranz, gegenüber
v4.1.0 **0 besser, 0 schlechter**; die neuen Fälle H6 und H7 grün. Rot unverändert: H3, H5 (2), K4, Lochplatten-Prüfung
im Physiktest. Laufzeit 586 s.

**Volle Suite v4.1.11 (14.10.2026 18:43, Lauf Nr. 43):** 487 / 492 in Toleranz, **0 besser, 0 schlechter**; neuer Fall H8
grün. Rot unverändert: H3, H5 (2), K4, Lochplatten-Prüfung. Laufzeit 621 s.

**Offen aus Schritt 8 (Bewertung v4.1.12):** S4 (Lager, Multigrid, Randzellen bei reiner Laständerung wiederverwenden,
Referenzhalterung ~5–7 s je weiterer Rechnung) braucht einen Umbau von `WarpSolver.solve`: Lager und Lasten werden heute in
derselben Randbedingungs-Schleife verarbeitet; Lager-/Multigrid-Teil müsste abgetrennt und über Solver-Instanzen
hinweg gespeichert werden (Schlüssel: Netzobjekt, Lager, Werkstoffe, Kontakte). Aufwand M–L, Risiko „nur Last
geändert“ sicher erkennen. S2 (gemischte Genauigkeit im äußeren PCG, ~1 s), S5/S6 (je ~5 % PCG), S7 (~1,7 s
`refine_by_value` auf der GPU), S8 (`_build_cells`) unverändert offen.

### 8.2 Lagerreaktion als K_eff·u − f je Lager (v4.2.0, Rest von Lager-Schritt 4)

**Vorher** zählte Idee R die Elementknotenkräfte `K_elem·u` aller Knoten bis 2 Voxel neben der Lagerfläche (Schwelle
1e-9·F_max). Knoten mit eigener Last (Schwerkraft, Druck auf einer angrenzenden Fläche, Vorspannung, Kontakt) gingen mit
dieser Last in den Spannungsvektor ein, ebenso Reaktionen anderer Lager und das PCG-Rauschen innerer Knoten.

**Jetzt** (`WarpSolver.solve`, nach dem Lösen; `_support_reaction_stresses(…, bc_forces)`): je festem Lager
r = K_eff·u − f (Hilfsfunktion `_reaction`; f = äußere Lasten + Kontakt-Lastvektor der letzten Kontakt-Iteration +
Σ Skalierung·Vorspannlast) **nur in den gesperrten Richtungen (I − P) der Knoten dieses Lagers**, dazu die Kräfte
seiner eigenen Federzeilen (Hybrid-Lager, −k·(cᵀu)·c). Gespeichert je Lager als (Knoten, Kräfte); das Schwellen-Kriterium
entfällt. Kontakt-/Verbundkräfte, Starrkopplung, Verschiebungsvorgaben und andere Lager zählen nicht mehr mit.

Dazu im Kern (`reaction_traction_kernel`): die Knotenkräfte werden wie die Flächenstücke bei **3σ entlang der Fläche**
abgeschnitten. Vorher Kräfte bis 3σ + 2h (= 4σ bei Kern 2 Voxel), Flächen bis 3σ → σ systematisch um
1/(1 − e^−4,5) = **+1,1 %** zu groß (erklärt auch das leichte Überschätzen von H4 in § 7.1).

**Messung** (Entwicklungsschalter, danach entfernt). Neuer Messfall (nur Skript): Block 40 × 40 × 10 mm, Unterseite fest,
alle Seiten gleitend, Schwerkraft – exakt σ_nn = −ρgH, σ_tt = ν/(1−ν)·σ_nn an der Einspannung; 9 × 9 Punkte ≥ 6 mm vom
Rand, Auflösung 80 (h = 0,5 mm, H = 20 Voxel); gedreht um (17°, 23°, 11°) mit Hybrid-Lagern:

| Fall (Mittel / größte Abweichung) | vorher K_elem·u | r = K_eff·u − f je Lager | **+ Kern 3σ** |
|---|---|---|---|
| Schwerkraft, achsparallel, σ_nn | +11,56 / +11,57 % | −1,07 / −1,13 % | **+0,03 / +0,05 %** |
| Schwerkraft, gedreht (Hybrid), σ_nn | +11,76 / +12,22 % | −1,00 / −1,44 % | **+0,01 / −0,45 %** |
| H4 Einspannung, Auflösung 120 | +0,49 / +1,00 % | +0,49 / +1,00 % (Δ 10⁻⁸) | −0,63 / −1,23 % |
| H4 Einspannung, Auflösung 170 | – | +0,51 / +0,92 % | −0,60 / −1,21 % |
| H4 Einspannung, Auflösung 255 | – | +0,82 / +1,29 % | −0,28 / −1,10 % |
| T09 (Punkte am Rand ausgenommen), T08, K5, K6 (Fest + Kontakt), H6, T02, C1 | – | unverändert | unverändert |

Die Summe der Reaktion ist exakt das Gewicht (12 321,36 N). Variante „alle gesperrten Freiheitsgrade + alle
Lager-Federzeilen zusammen“ gab in allen Fällen dieselben Werte (Messpunkte ≥ 4 Voxel vom Lagerrand) – genommen wurde
„je Lager“, weil es Starrkopplung, Verschiebungsvorgaben und Nachbarlager sauber ausschließt.

**Befund Normale:** Der Kommentar „Normale unorientiert – Vorzeichen egal“ (v4.1.10) stimmte nicht: σ wechselt mit n das
Vorzeichen (σ_nn = t·n, S = σ_tt(I − nnᵀ) + σ_nn nnᵀ + τnᵀ + nτᵀ). Geprüft gegen die Außenprobe: in H4, T09, T08, K6, H6
und dem gedrehten Block zeigen 100 % der Dreiecke schon nach außen (die Flächen eines Körpers werden nach außen
trianguliert); nur der Kommentar wurde korrigiert.

**Volle Suite v4.2.0 (14.10.2026 20:18, Lauf Nr. 44):** 519 / 524 in Toleranz, 0 besser, **2 schlechter** – H4 Einspannung
Mittel +0,48 → −0,62 %, größte Abweichung +1,00 → −1,23 % (Betrag +0,14 / +0,23 %-Punkte, grün; Folge des einheitlichen
Abschneidens bei 3σ, das an ebenen Einspannungen einen Fehler von 1,1 % beseitigt), 490 unverändert, 32 neu (Fälle und
Prüfungen aus P1A–P2A). Rot unverändert: H3, H5 (2), K4, Lochplatten-Prüfung im Physiktest. Laufzeit 636 s.
Offen: Messfall „Schwerkraft an der Einspannung“ gibt es nur als Skript, nicht als Validierungsfall.

### 8.3 Lastfälle und Topologie: Aufbau einmal, nur rechte Seiten neu (v4.2.5, Paket P5; S4)

**Zeitbilanz vorher** (v4.2.4, `tests/messung_lastfaelle.py`, Projekt mit zwei Lastfällen, zweiter = halbe Last, zwei Läufe):

| Fall | Randbedingungen | Multigrid | PCG | Spannungen | Rechnung gesamt |
|---|---|---|---|---|---|
| Referenzhalterung (2,6 Mio. Voxel), 1. Lastfall | 2,3 s | 2,6 s | 5,1 s | 3,1 s | 15,0–15,3 s |
| Referenzhalterung, 2. Lastfall | 2,3 s | 2,4 s | 5,0 s | 3,0–3,2 s | **13,2 s** |
| K4 (Kontakt), 1. Lastfall | 2,6 s | 1,7–2,0 s | 4,1–4,2 s (+ 7 Kontakt-Iterationen ≈ 25 s) | 1,0–1,7 s | **39,2–39,4 s** |
| K4, 2. Lastfall | 2,0 s | 1,8–2,0 s | 2,7–4,2 s (+ Kontakt-Iterationen) | 1,0 s | **31,5–34,5 s** |

**Umsetzung** (`WarpSolver.solve`, `main._run_solve`, `topopt.optimize`): neuer Konstruktor-Parameter `setup_cache` (dict).
Er wird nur von der Lastfall-Schleife (`main._run_solve`, ≥ 2 Lastfälle) und der Topologieoptimierung gesetzt; ohne
ihn läuft alles wie zuvor.

* **Gültigkeit:** `_setup_begin` bildet eine Prüfsumme aus Netzobjekt, Punkt-/Zellzahl, Werkstoffen je Bauteil,
  Voxelgrößen, Bauteilnetzen, Kontaktdefinitionen und Cut-Cell-Schalter; ändert sich eine davon, wird der Speicher geleert.
* **Lager** (`_support_key`: alle Eigenschaften außer CAD-Objekten/Lastfall-Angaben + Prüfsumme des Flächennetzes):
  beim ersten Mal wird mitgeschrieben, was die Verarbeitung bewirkt (Federzeilen, gesperrte Knoten, Beiträge zu
  `constr_C` in Reihenfolge, Warnungen), danach wiedergegeben – an derselben Stelle der Schleife, mit denselben
  Zahlen. Nicht vollständig verarbeitete Lager (Fehler) werden nicht wiedergegeben.
* **Flächendreiecke** (`_surface_triangles`) je Flächennetz statt je Randbedingungs-Objekt; **Gitterindizes**
  (`node_ijk`) einmal je Netz (und in der Randschicht-Rückgewinnung nicht noch einmal berechnet – das gilt auch ohne
  Zwischenspeicher); **Feld-Mapper** bleibt bis `MAPPER_KEEP_CELLS` = 6 Mio. Voxel erhalten und wird der Anzeige
  übergeben.
* **Multigrid-Hierarchie:** wiederverwendet, wenn die MD5-Prüfsumme über gesperrte Knoten + Projektoren, Werkstoff je
  Element, Randzellen-Index/-Matrizen, Elementmatrizen und Federzeilen gleich ist. Sonst Neuaufbau, die alte
  Hierarchie wird vorher freigegeben (GPU-Speicher). Kontakt: Zeilenstruktur nur neu, wenn die Reibung die
  Richtungen geändert hat; `update_contact` nur, wenn die Steifigkeiten vom Zustand der Hierarchie abweichen.
* **Topologie (N14):** Lager, Dreiecke, Indizes, Mapper je Iteration wiederverwendet; die Hierarchie
  bei geänderten Dichtestufen mit **nur neuen Zahlen** (ab v4.2.29, Z7: `GeometricMultigrid.update_numbers`, Struktur-
  und Zahlen-Prüfsumme getrennt, Doku 27 § 5.11).
* **N10 (PCG):** α, β, p·q, r·z liegen auf der GPU (`pcg_alpha_kernel`, `pcg_beta_kernel`, `vec_axpy_dev_kernel`);
  je Iteration eine Synchronisation (Residuum r·r) statt drei. Abbruch und Zusammenbruch-Erkennung wie zuvor
  (bei p·q ≤ 0 oder NaN ist α = 0, x und r bleiben unverändert, Meldung „PCG-Zusammenbruch“).

**Messung nachher** (gleiche Skripte, zwei Läufe):

| Fall | vorher | nachher |
|---|---|---|
| Referenzhalterung, 2. Lastfall (Rechnung) | 13,2 s | **9,2 s** (−30 %; Randbedingungen 2,3 → 0,7 s, Multigrid 2,4 → 0,1 s, Spannungen 3,1 → 2,5 s) |
| Referenzhalterung, 1. Lastfall | 15,0–15,3 s | 14,2–14,4 s (Spannungen −0,5 s durch `node_ijk`) |
| Referenzhalterung, PCG (N10) | 4,71–4,75 s | 4,78–4,91 s (kein Gewinn: GPU-gebunden, 47 Iterationen) |
| H4 (0,1 Mio. Voxel, 1 Lastfall), PCG (N10) | 0,81–0,83 s | 0,82–0,83 s (kein Gewinn) |
| K4, 1. Lastfall (N10 allein, kein Zwischenspeicher wirksam) | 39,2–39,4 s | **34,3 s** (−12,7 %; PCG 4,1 → 3,4 s, Kontakt-Iteration 2: 6,6 → 5,1 s) |
| K4, 2. Lastfall | 31,5–34,5 s | **28,8–29,0 s** (Randbedingungen 2,0 → 0,35 s, Multigrid 1,8–2,0 → 1,0 s) |
| Test Kragträger Topologie (67 It.) | 19,1 s | 18,0 s |

N10 wird übernommen: ≥ 5 % bei Kontaktfällen (viele kurze PCG-Läufe), sonst neutral. Die Ergebnisse unterscheiden sich
vom Stand vorher bei Referenzhalterung um u ≤ 3·10⁻⁸ und σ_vM ≤ 1,1·10⁻⁶ relativ (Maximum über 2,6 Mio. Voxel); derselbe Code
gegen sich selbst (zwei Läufe) weicht um 6·10⁻⁷ ab (Atomics der GPU), bitgleich war es auch vorher nicht. K4: |u|max
0,388297458 / 0,211684952 mm in beiden Ständen, 195–196 / 167–168 Iterationen.

**Offen (Rest von S4):** ~~Kontaktgeometrie (`ContactModel`, K4 3,3 s je Lastfall) wird je Lastfall neu gebaut – das
Objekt trägt den Kontaktzustand und braucht dafür eine saubere Trennung in Geometrie und Zustand.~~ **Erledigt in v4.2.29
(Paket Z6):** `ContactModel.reset()` stellt den Zustand zurück, das Modell liegt als `scache["contact"]` im Zwischenspeicher
(Schlüssel: Kennung, Punkt-/Zellzahl der Kontakt-Bauteilnetze und E je Bauteil; Netz, Werkstoffe, Voxelgröße und
Kontaktdefinitionen prüft schon `_setup_begin`); mit dem Fenster-Zwischenspeicher aus Z1 gilt das auch für erneutes Lösen
([25](25_kontakt.md) § 3). Ebenfalls je Lastfall
gleich, aber noch nicht gemerkt: die Knotensuche je Last-Fläche (`cand`, ~0,1 s je Fläche bei Referenzhalterung) und
`_surface_conditions` der Randschicht-Rückgewinnung (Teil der 2,5 s „Spannungen“).

**Erweiterung v4.2.29 (Paket Z1): Zwischenspeicher am Fenster, über Rechnungen hinweg.** Bis v4.2.28 legte nur die Lastfall-Schleife
(≥ 2 Lastfälle) und die Topologie einen `setup_cache` an; ein erneutes „Lösen“ nach einer Laständerung baute Randzellen, Lager,
Multigrid und Mapper neu (Referenzhalterung: Fenster 18,4 s statt 8,1 s für einen weiteren Lastfall der Tabelle, Doku 27 § 5.1). Jetzt hält
`MainWindow._solve_cache` (dict: `mesh`, `key`, `cut` = Randzellen, `setup` = `setup_cache` des Solvers, `gpu_base`) beides, solange das
Voxelnetz gilt – auch für ein einzelnes „Lösen“.

* **Schlüssel** (`_solve_cache_schluessel`): Punkt-/Zellzahl, Werkstoff und Bauteilwerkstoffe, Cut-Cells an/aus, Kantenlänge, Kontakte
  (`repr`), Gitterausrichtung, MD5 über Punkte und Zellen der CAD-Netze (ein im Fenster geändertes CAD-Netz trifft nie einen alten Eintrag);
  dazu muss es dasselbe Netzobjekt sein (`wc["mesh"] is voxel_mesh`). Lasten sind nicht im Schlüssel (nur rechte Seite); Lager prüft der Solver
  wie bisher je Lager (`_support_key`, Fläche per Inhalt) – ändert man ein Lager, werden nur dessen Zeilen und die Hierarchie neu aufgebaut,
  Randzellen und die übrigen Lager bleiben. Im Solver hing `_setup_begin` an `id(cad_mesh)`; `cad_mesh` ist eine je Aufruf neu angelegte Liste –
  die Kennung ist jetzt die der Listeneinträge (sonst hätte der Zwischenspeicher nie getroffen).
* **Freigabe** (`_solve_cache_leeren`, inkl. `gc.collect`, GPU-Speicher der Hierarchie): `_invalidate_results` (neues Voxelnetz, Abbruch,
  Fehler), Projekt neu/laden (`on_new_project`), Fenster schließen (`closeEvent`; ohne das hielt ein geschlossenes Fenster 3,5 GB und das nächste
  Projekt scheiterte an der Speicherprüfung), Beginn der Topologie, jede Ausnahme in der Rechnung (halbfertiger Eintrag), Schlüsseländerung.
  Hierarchie nur bis `MG_KEEP_CELLS` (6 Mio. Voxel, unverändert im Solver), Mapper bis `MAPPER_KEEP_CELLS`.
* **GPU-Speicher vor der Modellprüfung** (`_solve_cache_vor_pruefung` in `on_solve`): reicht der freie Speicher nicht für `gpu_bedarf` (Schwelle
  wie die erste Warnstufe, 65 % des freien), wird zuerst der Zwischenspeicher freigegeben – die Rechnung verliert nur die Wiederverwendung.
  Die Speichermessung der Rechnung (`GpuMemorySampler.base`) übernimmt den Ausgangswert der Rechnung, die den Zwischenspeicher gefüllt hat,
  damit die Schätzung „Byte je Voxel“ nicht mit der gehaltenen Hierarchie zu klein ausfällt.
* **Test** `tests/test_wiederverwenden.py` (39 Prüfungen, `--nur <Szenario>` zur Fehlersuche): Kraft, Lager, Werkstoff, Netz (Auflösung), Kontaktart
  ändern → erneut lösen im Fenster gegen eine frische Rechnung in einem NEUEN Prozess (Stufen wie `messung_referenz.py`); Treffer bzw. Neuaufbau
  der Randzellen, Lagerzeilen und Hierarchie; Freigabe (Voxelisieren, Neu, Schließen, Fehler, knapper Speicher).
* **Anzeige (Punkt 2) verworfen:** die wertunabhängige Grundunterteilung der Ergebnisfläche läuft schon im Hintergrund parallel zur GPU
  (`_start_result_surface_prep`), der Mapper wird geteilt, das LOD-Netz entsteht aus der wertabhängig verfeinerten Fläche (also nicht
  wertunabhängig). „Ergebnisanzeige aufbauen“ blieb 2,4 s (vorher 2,7 s, innerhalb der Streuung). Messung Doku 27 § 5.6, Versuche Doku 33 „Z1“.

### 8.4 Solver schneller und weniger Speicher (v4.2.6, Paket SA; S2, S5, S6, Ausbauplan 31 § 4.1)

Messung mit `tests/messung_lastfaelle.py` (Referenzhalterung vertikal, K4) und neu `tests/messung_speicher.py` (GPU-Speicher je
Phase und Voxelgrenze); RTX 3070 Laptop, je Variante hintereinander im selben Zustand der GPU (Entwicklungsschalter
`FEM_PCG_FP64=1` = alter Weg, `FEM_MG_GRAPH=0`), je 3 Läufe in 2 Prozessen. Ausgangsstand = v4.2.5 (HEAD).
Übernommen wird ein Schritt nur bei ≥ 3 % Gewinn in der Phase, die er trifft.

| # | Schritt | Messung | Ergebnis |
|---|---|---|---|
| S2 | Gemischte Genauigkeit im äußeren PCG (**nur ab 2 Mio. Zellen**, mit Rückfall auf float64, s. Korrektur unten) | Referenzhalterung PCG **4,75–4,78 → 4,27–4,29 s (−10 %)**, Rechnung 13,8–14,1 → 13,3–13,5 s, 47 It. wie vorher, \|u\|max identisch. K4 (Toleranz 1e-8): Solver + Kontakt-Iterationen 23,3 → 22,7 s (−2,9 %), 196 → 198 It., u relativ 1,7·10⁻¹¹, σ_vM 1,0·10⁻⁶ | **übernommen** |
| S5 | CUDA-Graph für den V-Zyklus | Referenzhalterung PCG 4,27–4,29 → 4,25–4,27 s (+0,4 %; ohne S2 4,75–4,77 → 4,74–4,79 s) – GPU-gebunden, die Kernel-Starts sind nicht der Engpass | **verworfen**, Code entfernt |
| S6 | Grobe Multigrid-Ebenen in Morton-Reihenfolge (Eltern/Knoten nach erstem Auftreten statt nach Schlüssel) | Referenzhalterung PCG 4,27–4,29 → 4,29–4,31 s (±0), \|u\|max identisch | **verworfen**, Code entfernt |
| Speicher | 4 Maßnahmen unten | Referenzhalterung (2,62 Mio. Voxel) Spitze **2215 → 1663 MB** (844 → 634 Byte/Voxel, −25 %); größte rechenbare Voxelzahl auf 8 GB **8,84 → ≥ 13,09 Mio.** | **übernommen** |

**S2 (Umsetzung):** `compute_Ap_mixed_kernel` (`solver.py`) rechnet das Elementprodukt in float32 mit den
float32-Matrizen des Multigrids (`mg.levels[0].Ke_std/Ke_custom`, keine zusätzlichen Matrizen im Speicher), zieht je
Element die Starrkörper-Translation (Mittel der acht Knoten, K·t = 0) in float64 ab, bevor auf float32 gerundet wird,
und summiert in float64 (Atomics). Kontaktzeilen und Knotenfedern bleiben float64. In `run_pcg`: das mitgeführte
Residuum wird alle `PCG_REFRESH` = 10 Iterationen und **vor jedem Abbruch** durch das exakte float64-Residuum
r = P(f − K g) − P K x ersetzt (`b_gpu`, ein zusätzlicher Vektor); abgebrochen wird nur auf dem exakten Residuum, die
Toleranzen (1e-6, Kontakt 1e-8) bleiben. Rückfall Jacobi (`mg is None`) rechnet float64. Ohne den Abzug der Translation
war der Fehler des Produkts 1,4·10⁻³ (Doku 27 § 3), mit Abzug 8·10⁻⁶; der Abbruch auf dem exakten Residuum macht das
unschädlich. Der Gewinn bei K4 ist klein, weil dort viele kurze PCG-Läufe mit Neustart und Kontakt-Zeilen (float64)
dominieren.

**Speicher – Aufschlüsselung Referenzhalterung vorher** (Warp-Speicherpool): Multigrid-Aufbau und PCG-Setup zusammen +1,5 GB (~0,56 KB/Voxel),
Spitze in der Spannungsberechnung (Hierarchie und PCG-Felder blieben dort noch belegt: aktuell 1874 MB). Maßnahmen:

1. **Hierarchie vor der Spannungsberechnung freigeben**, wenn sie nicht für den nächsten Lastfall gebraucht wird
   (ohne Zwischenspeicher immer; mit Zwischenspeicher nur über `MG_KEEP_CELLS` = 6 Mio. Voxel, größere Netze rechnen
   den Aufbau je Lastfall neu). Dazu `q_gpu`, `r32`, `z32`, Federzeilen und Projektoren. Phase „Spannungen“ aktuell
   1874 → 397 MB.
2. **Projektoren nur an Knoten mit P ≠ I** (`project_active_kernel`, Indexliste + Matrizen): vorher dichtes
   `mat33d`-Feld mit 72 Byte je Knoten (Referenzhalterung MB) und Lesezugriffe auf alle Knoten je Operatoranwendung; das
   dichte Feld gibt es nur noch im Jacobi-Rückfall.
3. **Elementfeld mit dem Multigrid teilen** (`GeometricMultigrid(..., elements_gpu=)`): eine Kopie (32 Byte/Zelle) weniger.
4. **Kein g-Feld ohne vorgegebene Verschiebung**; u = y wird als dasselbe Feld zurückgegeben (nur gelesen: `numpy()`).

**Voxelgrenze** (Referenzhalterung, Auflösung → Voxel, je ein Prozess, GPU 8 GB):

| Auflösung | Voxel | vorher (v4.2.5) | nachher (v4.2.6) |
|---|---|---|---|
| 482 | 2,62 Mio. | Spitze 2215 MB | Spitze 1663 MB |
| 700 | 7,91 Mio. | 6221 MB, 63 s | – |
| 727 | 8,84 Mio. | 6912 MB, 70 s (größte gelaufene) | – |
| 753 | 9,80 Mio. | **CUDA-Speicherfehler** | 5616 MB, 78 s |
| 776 | 10,72 Mio. | – | 6113 MB, 83 s |
| 800 | 11,76 Mio. | – | 6665 MB, 90 s |
| 830 | 13,09 Mio. | – | 7383 MB, 109 s (größte gelaufene; Grenze nicht weiter gesucht) |

→ **+48 % rechenbare Voxel** (mindestens), 570 statt ~785 Byte/Voxel bei großen Netzen. Die Schätzung der Speicherwarnung
in `main.py` (`GPU_BYTES_PER_VOXEL` = 1000, Grundlast 600 MB) ist damit konservativ; Anpassung ist Sache von `main.py`/
`resources.py` (nicht in diesem Paket geändert).

**Vergleich Ergebnisse vorher/nachher (S2 + Speicher, 2 Lastfälle):** Referenzhalterung u relativ ≤ 2,2·10⁻⁸, σ_vM ≤ 1,4·10⁻⁶,
47/47 It.; K4 u ≤ 2,6·10⁻¹¹, σ_vM ≤ 1,0·10⁻⁶, 195/168 → 196/170 It.; die Abweichungen liegen in der Größe der
Atomics-Streuung der GPU. Zeiten: Referenzhalterung./2. Lastfall 13,87/8,70 → 13,42/8,16 s, K4 34,3/28,0 → 32,6/25,7 s.

**Offen:** Kontaktgeometrie je Lastfall (K4 3,3 s, Rest S4, § 8.3); im Multigrid dichte fp32-Projektoren (36 Byte/Knoten)
und `D_elem` (36 Byte/Knoten) – zusammen noch ~70 Byte/Voxel; PCG-Hauptzeit bleibt GPU-bandbreitengebunden (V-Zyklus
~40 ms je Iteration, Doku 27 § 2.3). **Hinweis Messen:** die erste Rechnung nach einer Kernel-Änderung am
`solver`-Modul kompilierte auf dem Entwicklungsrechner ~8 min (CPU), danach aus dem Cache.

**Korrektur nach der vollen Suite (Lauf Nr. 47, 15.10.2026 23:18):** Mit S2 für **alle** Modellgrößen zeigte die Suite
zwei Rückschritte (2 schlechter, 667 / 674 in Toleranz) und eine Mehrzeit (843 s statt 789 s, davon +90 s in
`test_topopt`):

* `test_solver_konvergenz` ν = 0,49: **738** statt 19 Iterationen (Grenze 80). Ursache: der fp32-Boden des
  Produkts liegt bei fast inkompressiblem Werkstoff (und bei der Welle C1 unter Torsion, ‖K‖‖u‖ ≫ ‖f‖) über der
  Toleranz; das Ersetzen des Residuums bei inkonsistenter Suchrichtung ließ das Verfahren stagnieren (C1: 5000 It.,
  σ_vM 2,3·10⁵ statt 168 MPa, in der ersten Suite abgebrochen). Der Operator selbst war richtig (A32 gegen A64
  4·10⁻⁷ … 2·10⁻⁵, p·A·p positiv) – es war ein Fehler im Verfahren.
* `test_topopt` „Dichte 1 überall = Rechnung ohne Dichte“: 2,7·10⁻⁷ statt < 1e-9. Zwei Rechnungen mit fp32-Produkt
  unterscheiden sich um die Rundung der Atomics (1e-7), der fp64-Weg um 1e-11. Test und Grenze bleiben.

Korrektur in `run_pcg` (`solver.py`):

1. **Rückfall auf float64 mit sauberem Neustart** (r exakt, z = M⁻¹r, p = z), sobald (a) das mitgeführte Residuum
   Konvergenz meldet, das exakte aber nicht, (b) das exakte Residuum bei einer Auffrischung mehr als das 3-fache des
   mitgeführten beträgt (`PCG_STAGNATION`) oder (c) das exakte Residuum innerhalb von `PCG_REFRESH` Iterationen nicht
   mindestens auf die Hälfte fällt (`PCG_MIN_PROGRESS`). Danach rechnen alle weiteren PCG-Läufe der Rechnung float64.
2. **Gemischte Genauigkeit nur ab `PCG_MIXED_MIN_CELLS` = 2 Mio. Zellen.** Darunter ist die GPU nicht
   bandbreitengebunden (kein Gewinn), und die Ergebnisse bleiben wie vor SA (kleine Fälle, Tests mit 1e-9).
   Entwicklungsschalter `FEM_PCG_MIXED_MIN` (Zellenzahl), `FEM_PCG_FP64=1`.

Gezielte Nachprüfung (volle Suite auf Wunsch des Nutzers nicht wiederholt): `test_solver_konvergenz` Standard
ν = 0,49 **20** Iterationen, alle PASS; mit erzwungenem Mischmodus (`FEM_PCG_MIXED_MIN=0`) alle PASS (ν = 0,49: 32 It.,
mehrere Rückfälle auf float64 in den kleinen Modellen); `test_topopt` alle PASS, „Dichte 1 überall“
9,7·10⁻¹², Dauer **109 s** (v4.2.5: 108 s, mit S2 für alle Größen: 198 s); C1 7 Iterationen (Messpunkte −0,75 / −0,75 /
−0,04 % wie vorher); Referenzhalterung Lastfälle mit Mischmodus ohne Rückfall, 47 It., PCG 4,2–4,4 s, Rechnung 13,5–13,6 /
8,4–8,5 s. K4 (0,94 Mio. Zellen) rechnet jetzt float64 wie vor SA (Gewinn dort war ~3 %). Zeit je Fall im Lauf Nr. 47 gegen
v4.2.5: Rechenfälle gleich (Summe 365 s gegen 372 s); die Mehrzeit stammte aus `test_topopt` (+90 s) und H5 (+8 s bei
gleicher Iterationszahl, nicht aufgeklärt, Schwankung möglich).

### 8.5 Stillstand des Gleichungslösers in der Endrunde (v5.3.87, GW1, Nutzerauftrag 19.11.2026)

Befund (Nutzer, Testprojekt Spindel Tr 16×4, Rapid): Endrunde des Kontakts (Ziel rel. Residuum 1e-8) sinkt wellenförmig auf
≈ 1,2e-7 und steht ab ≈ 2 000 Iterationen; abgebrochen bei 4 000 (Höchstzahl 5 000). Ursache offen (PCG in float64; Vermutung:
Kondition der reibungsfreien Gewindeflanken mit Flankenspiel 0 und starrer Fernpunkt-Kopplung).
Regel (`solver.py`, `PCG_STILLSTAND_*`): Sinkt das beste Residuum 500 Iterationen lang nicht um Faktor 2 und liegt es unter 1e-6
(nur bei Toleranz < 1e-6, also Endrunde Kontakt), prüft die Kräftebilanz je Bauteil (`bilanz`, Rest ≤ 1e-4 der übertragenen
Kraft). Erfüllt → Schritt abgeschlossen mit Hinweis „Gleichungslöser steht still …“; nicht erfüllt → nächstes Fenster, weiter
wie bisher. Bei Mischgenauigkeit nur auf exakt nachgerechnetem Residuum. Normale Fälle unberührt (test_kontakt_oberflaeche
4/4, kein Stillstand ausgelöst). Messung Spindel siehe Doku 33 „## GW1“.
