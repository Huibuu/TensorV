# 28 – Genauigkeit: Fehlerquellen und Ausbaumöglichkeiten (Analyse)

[← Hauptdokument](00_INDEX.md)

Analyse vom 06.10.2026 (v3.2.0, Suite 205/205 grün), Umsetzung ab v3.3.0 – Stand je Maßnahme in Abschnitt 6.
Grundlage der Analyse:
- Validierungsbericht (21 Fälle, Theorie als Sollwert, [30](30_validierung_tests.md))
- Locking-Messung ([26](26_elementgenauigkeit_locking.md))
- Messungen aus der Geschwindigkeitsarbeit ([27](27_geschwindigkeit.md))
- Durchsicht von `solver.py`

Der Referenzhalterung-Vergleich (03.10.) ist älter und hat als Referenz lineare Tetraeder, die selbst zu steif rechnen. Er dient
hier nur als grobes Indiz.

## 1. Wo der Solver heute steht

| Bereich | typische Abweichung zur Theorie | Beispiele |
|---|---|---|
| Verschiebungen, Kräfte, Reaktionen | ≤ 0,5 % (Balken mit vielen Voxeln < 1 %) | T01, T05–T07, K2 u, T03 u, K3, K5 |
| Spannungen im Inneren | ≤ 1 % | T07, T08, K3 |
| Spannungen **an der Oberfläche** (freie Fläche) | **systematisch 1–4 % zu niedrig**, auch bei 20 Voxeln über die Höhe | T02 σ −2,8 %, C1 −1,5 … −1,8 %, T04 −1,2 %, T03 σθ außen −3,6 %, K2 außen −1,9 % |
| Normalspannung an einer **druckbelasteten** Fläche (σ = −p) | 9–13 % zu klein | T03 σr +9,8 %, K2 σr +13,3 % |
| gekrümmte Wände (treppenförmige Randvoxel) | bis ±5 % | C2 σz innen +4,7 % (v3.0.3: +5,0 %, voll auskonvergiert +5,05 %) |
| Biegung **dünner Wände** (2–4 Voxel über die Wandstärke) | Steifigkeit 4–12 % zu hoch, Spannung 16–37 % zu niedrig | Locking-Messung |
| Kunststoffe, Elastomere (ν ≥ 0,45) | zusätzlich zu steif (Volumen-Locking) | Locking-Messung |
| Kontakt-Spitzenwerte | +8 … +11 % | K4 Hertz p₀ +7,8 %, σv max +11 % |

**Kein Thema** (Messungen aus [27](27_geschwindigkeit.md)):
- PCG-Toleranz 1e-6 und Vorkonditionierer: Streuung ~0,01 %.
- fp32 im Multigrid: beeinflusst nur die Iterationszahl, nicht das Ergebnis.
- Neue Voxelisierung: Änderung < 0,01 %.
- Gesamtkraft, Schwerkraft und Drehmoment werden exakt aufgebracht.

## 2. Fehlerquellen im Code

### A – Oberflächenspannung aus der Spannungsrückgewinnung (größter Einzeleffekt bei feinen Netzen)

Die Knotenwerte entstehen in zwei Schritten:
1. L2-Projektion (Mittelung der Integrationspunkte).
2. Für Randknoten: eine **quadratische Ausgleichsfunktion durch die inneren Knoten** (±3 Voxel), ausgewertet am Randknoten (`boundary_extrapolation_kernel`).

Daraus entstehen zwei Schwächen:
- **Die Rückgewinnung kennt die Randbedingung an der Oberfläche nicht.** An einer freien Fläche gilt σ·n = 0, an einer Druckfläche σ·n = −p·n. Diese Bedingung wird heute nicht genutzt. Deshalb erreicht σr an Druckflächen nur 87–91 % von p.
- Es wird **am Voxelknoten** ausgewertet. Der Punkt auf der CAD-Fläche liegt bis zu einem halben Voxel daneben, die Anzeige interpoliert trilinear zwischen Knoten. Bei steilem Spannungsgradienten (Biegung, Kerbe) kommt dadurch ein systematischer Fehler nach unten hinzu.

### B – Element (Locking)

HEXA8 mit voller Integration ist in Biegung zu steif (Schub-Locking) und bei ν → 0,5 zu steif (Volumen-Locking).
Das betrifft nur Wände mit wenigen Voxeln über die Dicke, dort aber stark. Details in
[26](26_elementgenauigkeit_locking.md).

### C – Geometrie der Randzellen

- Eine Randzelle wird über **27 Ja/Nein-Proben** (3×3×3) integriert. Die Kontur ist damit eine Treppe mit Stufen von 1/3 Voxel; Volumen, Steifigkeit und Schwerpunkt der Randzelle stimmen nur ungefähr.
- Der Weg über mehr Unterzellen (`n_sub > 3`) ist im Code schon angelegt, wird aber nicht genutzt.
- Ebene Flächen, die genau auf einer Probenebene liegen, machen die Füllanteile empfindlich: 10⁻⁶ Änderung von h ändert 2 208 Randvoxel bei Referenzhalterung um bis zu 1/8. Das erzeugt Rauschen in der Größenordnung von Zehntelprozent.
  **Nachmessung v4.2.7 (Paket G1):** heute ≤ 0,05 % (12 Fälle, h × (1 ± 10⁻⁶), Gitter um ±10⁻⁴ h verschoben; größte
  Änderung H5 0,046 %, K2 0,025 %, sonst ≤ 0,017 %). Fläche auf Probenebene innen ↔ außen ändert höchstens 0,027 %.
  Ein Proben-Versatz bringt daher nichts Messbares und wurde nicht eingebaut ([33](33_entscheidungen_messwerte.md)).
- Dasselbe gilt für die Füllanteile der Voxelisierung (Probe-Zählung mit 4³ Punkten, Schwelle 5 %). Von v3.0.3 auf v3.2.0
  (h exakt statt aus float32-Punkten) änderten sich 155 von 178 Messgrößen um weniger als 0,01 %. Die größten Änderungen
  (0,1–0,4 %) lagen alle an gekrümmten Flächen (T03, C2, K2).

### D – Aufbringen der Lasten

- **Ebene Flächen:** Die Kraft wird mit „Zellenzahl × Gauß-Gewicht nach Abstand“ auf die Knoten verteilt. Das ist kein konsistenter Lastvektor (∫ N·t dA).
- **Gekrümmte Flächen:** Jede Dreieckskraft geht auf den **nächsten** Knoten.
- Die Resultierende ist exakt. Die Verteilung ist es nicht, das wirkt lokal (bis etwa 2 Voxel tief) unter der Lastfläche.

### E – Lager

- Gesperrt werden **alle Knoten bis 0,6 Voxel** von der Lagerfläche, also auch Knoten außerhalb des Materials.
- Das Lager sitzt damit bis zu einem halben Voxel neben der echten Fläche und ist etwas zu steif.
- Folge: lokal unter dem Lager falsche Spannungen. Global wirkt das wenig (T02-Einspannung ok).

### F – Auflösung allgemein

Kerben und Kontaktzonen mit wenigen Voxeln (K4: Kontakt-Halbbreite ~15 Voxel, Gradient sehr steil) brauchen lokal
feinere Voxel. Heute lässt sich nur das ganze Modell verfeinern.

## 3. Möglichkeiten

Aufwand: S = Tage, M = 1–2 Wochen, L = mehrere Wochen, XL = Umbau des Kerns.
Rechenzeit: bezogen auf einen heutigen Lauf mit gleicher Voxelzahl.

| # | Maßnahme | behebt | erwartete Wirkung | Aufwand | Rechenzeit |
|---|---|---|---|---|---|
| 1 | **Randbewusste Spannungsrückgewinnung**: Ausgleichsfunktion mit Nebenbedingung σ·n = t (frei: 0, Druck: −p) und Auswertung **am CAD-Oberflächenpunkt** statt am Voxelknoten | A | σr an Druckflächen 9–13 % → ~1–3 %; Oberflächenspannungen −1…−4 % → voraussichtlich < 1 % | S–M | + < 1 s (nur Nachlauf) |
| 2 | **Element mit inkompatiblen Moden** (schon geplant, Prototyp gemessen) | B | Durchbiegung dünner Wände ±2 % ab 2 Voxeln; Volumen-Locking weg; Spannungen nur zusammen mit 1 und angepasster Rückgewinnung | M | PCG unverändert; Aufbau + Spannungen etwa +5 % |
| 3 | **Bessere Randzellen-Integration**: `n_sub = 5…6` (vorhanden) oder Momentenanpassung mit exaktem Volumen und Schwerpunkt; Proben leicht versetzt gegen das Ebenenrauschen | C | gekrümmte Wände (C2 +4,7 %, T03 außen −3,6 %) um etwa die Hälfte besser; Rauschen an ebenen Flächen weg | S (n_sub) / M (Momente) | Randzellen-Aufbau ×5–8 (Referenzhalterung einige Sekunden); mehr verschiedene Muster → etwas mehr Speicher, PCG etwa gleich |
| 4 | **Konsistente Lasten**: Druck und Kraft je Dreieck über die Ansatzfunktionen der Zelle verteilen, die den Flächenpunkt enthält | D | lokale Spannungen unter Lastflächen glatter und richtig; global keine Änderung | S | vernachlässigbar |
| 5 | **Lager auf der echten Fläche**: Lager über Flächenpunkte koppeln (Mehrpunkt-Zwang) oder schwach über Nitsche statt „alle Knoten in 0,6 Voxel“ | E | Spannungen an Einspannungen und Lagerkanten; etwas weichere Lager | M (Mehrpunkt) / L (Nitsche, berührt Multigrid) | gering bis +10 % Iterationen |
| 6 | **Hinweis bei dünnen Wänden**: Wandstärke in Voxeln prüfen und warnen bzw. eine Auflösung vorschlagen | B, F | keine Rechenänderung, verhindert unbemerkte Fehler | S | ~0 |
| 7 | **Lokale Verfeinerung** (Octree, z. B. halbe Voxel in Kerben und Kontaktzonen, vom Nutzer gewählt) | F | Kerben und Kontaktspitzen (K4 +8/+11 %) deutlich besser bei kleinem Mehraufwand gegenüber globalem Verfeinern | XL (Solver, Multigrid, Feldabbildung, Kontakt setzen ein gleichmäßiges Gitter voraus) | lokal: etwa +20–50 % statt ×8 |
| 8 | **Quadratische Elemente** (HEXA20/27, „p-FCM“) | A, B, C | sehr gute Spannungen auch bei groben Voxeln, kein Locking | XL | je Element 3–8× teurer, Multigrid neu; dafür reichen gröbere Voxel |
| 9 | **Globales Verfeinern** (heute schon möglich) | alles | Fehler sinkt etwa linear (Spannungen) bzw. quadratisch (Verschiebungen) mit h | – | halbe Voxelgröße = 8× Voxel ≈ 8–10× Zeit und Speicher |
| 10 | PCG-Toleranz verschärfen (1e-8) | – | ≤ 0,3 % an einzelnen Randwerten | S | +30–50 % PCG |

## 4. Empfehlung und Reihenfolge

1. **Maßnahme 1** (randbewusste Rückgewinnung). Sie trifft den größten heute sichtbaren Fehler bei normalen Netzen: Spannungen an der Oberfläche, also dort, wo der Nutzer hinschaut. Der Eingriff liegt nur im Nachlauf und kostet keine Rechenzeit.
2. **Maßnahme 2** (inkompatible Moden). Sie beseitigt das Locking in dünnen Wänden. Am besten zusammen mit 1, weil die Rückgewinnung ohnehin angepasst werden muss.
3. **Maßnahmen 3 und 4**: kleine, lokale Eingriffe für gekrümmte Wände und Lastflächen.
4. **Maßnahme 6** als Sicherheitsnetz.
5. 5, 7 und 8 erst, wenn danach noch Bedarf besteht. Sie sind deutlich größere Umbauten.

**Erwartung nach 1–4:** Oberflächenspannungen in den Validierungsfällen etwa ±1–2 % statt −4 … +5 %, Druckflächen
±3 % statt 9–13 %, dünne Wände ab 2–3 Voxeln brauchbar. Kontaktspitzen (K4) bleiben ohne lokale Verfeinerung bei
+5 … +10 %.

## 5. Vorschlag für die Messung vor dem Umbau

- Netzkonvergenz-Studie für T02, T03, C2, K2 und K4 mit 0,5×, 1× und 2× Voxelgröße. Sie zeigt, welcher Anteil Diskretisierung und welcher Rückgewinnung ist: Ein Fehler, der beim Verfeinern nicht kleiner wird, liegt in der Rückgewinnung.
- Wie bei [26](26_elementgenauigkeit_locking.md) zuerst als Testskript (`tests/genauigkeit_konvergenz.py`), danach umbauen.
- GPU-Läufe nur nach Absprache, solange parallel gearbeitet wird.

## 6. Umsetzungsplan (ab v3.3.0)

Reihenfolge nach Nutzen und Aufwand. Nach jedem Schritt: Konvergenzstudie (alt gegen neu), Validierungs-Suite,
Dokumentation, Commit und Push auf einen eigenen Branch.

| Schritt | Maßnahme (Abschnitt 3) | Inhalt | Stand |
|---|---|---|---|
| 0 | – | `tests/genauigkeit_konvergenz.py`: Validierungsfälle mit 0,5× / 1× / 2× Auflösung, `--root` rechnet einen anderen Programmstand zum Vergleich | erledigt |
| 1 | 1 | Patch-Rückgewinnung (SPR) der Randschicht aus den Integrationspunkten + Randbedingung an der Oberfläche (frei / Druck) | erledigt ([21](21_solver.md)) |
| 2 | 2 | Element mit inkompatiblen Moden inkl. Spannungsrückgewinnung `ε = B u + G α` | erledigt ([26](26_elementgenauigkeit_locking.md)) |
| 3 | 3 | Randzellen-Integration ohne Probenpunkte auf Gitterebenen; Proben-Versatz in der Voxelisierung | gemessen, nicht übernommen (`CUT_SUBCELLS = 1`, Abschnitt 7) |
| 4 | 4 | konsistente Lasten (Ansatzfunktionen am Flächenpunkt) | erledigt ([11](11_randbedingungen.md)) |
| 5 | 5 | Lager über Punkte auf der echten Fläche (Federn über Ansatzfunktionen); Testfall T09 | als Option umgesetzt, **Standard aus** (Referenzhalterung ×4 Rechenzeit, Abschnitt 7, [11](11_randbedingungen.md)) |
| 6 | 6 | Hinweis bei dünnen Wänden (Voxel über die Wandstärke) | erledigt ([20](20_geometrie_import_voxelisierung.md)) |

Weiterer Ausbau (ab v3.5.0): [31](31_ausbauplan_genauigkeit.md).

## 7. Ergebnis v3.3.0 (gemessen)

### Validierungs-Suite

222 / 222 Prüfungen in Toleranz (neu: Fall T09, `tests/test_genauigkeit.py`); mittlere Abweichung zur Theorie
0,46 % (v3.0.2) → 0,22 %. Bestehende Tests und Toleranzen unverändert gegenüber v3.2.1.

| Messgröße | v3.0.2 / v3.2.0 | v3.3.0 |
|---|---|---|
| T02 Kragbalken, Biegespannung | −2,8 % | 0,0 % |
| T03 Rohr, σr an der Druckfläche | +9,5 % | +0,2 % |
| T03 Rohr, σθ außen | −3,9 % | −0,8 % |
| K2 Hohlkugel, σr innen | +13,4 % | +0,2 % |
| C2 Rohr mit Axialzug, σz innen | +4,7 % | −0,8 % |
| C1 Welle, Biegespannung | −1,8 % | 0,0 % |
| Kragbalken mit 2 Voxeln über die Höhe, Durchbiegung / Spannung | −12 % / −37 % | −0,7 % / 0,0 % |
| K2 Hohlkugel, Von-Mises außen (Raumdiagonale) | −1,9 % | −3,6 % (schlechter) |
| K2 Hohlkugel, σθ innen auf der x-Achse | −0,6 % | +3,9 % (schlechter) |
| K4 Hertz, p₀ / Von-Mises-Maximum | +7,8 % / +11,3 % | +6,6 % / +9,8 % |

### Konvergenz (`tests/genauigkeit_konvergenz.py`, 0,5× / 1× / 2× Auflösung)

| Messgröße | alt | neu |
|---|---|---|
| T02 Biegespannung oben | −5,5 / −2,8 / −1,3 % | −0,01 / −0,01 / 0,00 % |
| T03 σr innen | +5,0 / +9,9 / −4,3 % | +0,16 / +0,16 / +0,16 % |
| T03 σθ außen | −1,8 / −3,7 / −6,0 % | −2,4 / −0,8 / −3,3 % |
| C1 Von-Mises | −3,0 / −1,6 / −1,1 % | +0,5 / −0,8 / −0,2 % |
| K1 Kerbspannung | −0,3 / −0,2 / +2,7 % | +1,9 / −0,2 / −0,5 % |
| K2 σθ innen auf der x-Achse (×1,5 statt ×2) | −5,1 / −0,4 / +4,3 % | +1,8 / +3,9 / +7,5 % |
| T09 σr innen | – | +0,08 / +0,07 / +0,07 % |

Normalspannungen an Druckflächen und ebene Oberflächen konvergieren jetzt sauber. An gekrümmten Flächen bleiben
Schwankungen von 1–3 %, die beim Verfeinern nicht gleichmäßig kleiner werden.

### Grenzen und Schwächen (bewusst nicht geschönt)

* **Gekrümmte Flächen fast parallel zu einer Gitterebene** (z. B. Kugel nahe den Achsen): Die Randzellen bilden dort
  breite Treppenstufen (Breite ≈ √(2R/h) Voxel, wächst beim Verfeinern). Lokal ±5–8 % in der Tangentialspannung,
  alt wie neu, wird beim Verfeinern nicht kleiner (K2 x-Achse). Abhilfe wäre eine echte Schnittgeometrie der Randzellen
  statt 27 Innen/Außen-Proben (großer Umbau); die feinere Integration mit Unterzellen half nicht.
* **Kleine Spannungskomponenten neben großen** (T09: σθ = 23 MPa neben p = 100 MPa): ±2–3 % des Größtwerts.
* **Feste Lager auf gekrümmten Flächen**: Spannungen direkt am Lager streuen um 10–26 %; die Lösung mit Federn an der
  echten Fläche ist vorhanden, aber zu teuer (Referenzhalterung ×4) und deshalb aus ([11](11_randbedingungen.md)).
* **Kontaktspitzen** (Hertz): +6,6 % / +9,8 %; bräuchte lokale Verfeinerung.

### Geprüft und nicht übernommen

| Idee | Ergebnis |
|---|---|
| Randzellen mit 2³ Unterzellen à 2×2×2 Gauß-Punkten (`CUT_SUBCELLS`) | Hohlkugel außen und Wellen besser, Rohre schlechter, in Summe kein Gewinn; 7× so viele Cut-Cell-Muster |
| Stützpunkte der Rückgewinnung an Symmetrieebenen spiegeln | kein messbarer Gewinn |
| Abstandsgewichtung der Stützpunkte (`SPR_WEIGHT_LEN`) | kein Gewinn |
| Geglättete Normalen (Knotennormalen) für die Randbedingung | an der Hohlkugel kein Gewinn, bei T03 an der Kante Druckfläche/Symmetrieebene falsch (σr +15 %, σθ −6,7 %, Suite 220/222) → verworfen |
| Momentenanpassung der Randzellen (`CUT_MOMENTS`, Option v3.5.0–v4.2.6) | an glatten Flächen besser, an Kerben Spitze zu hoch (Lochplatte 31,08 → 31,56 MPa), T03 außen −0,8 → −3,8 %; keine geometrische Wahl je Zelle trennt Kerbe und Bohrung – entfernt v4.2.7 ([21](21_solver.md)) |
| Gleichgewicht ∇σ + f = 0 im Patch der Rückgewinnung | Mittel 1,416 → 1,457/1,469 %, H3 und Zylinderlager schlechter – verworfen v4.2.7 ([21](21_solver.md)) |
| Lager-Federn je Zelle zusammengefasst | langsamer statt schneller (2025 PCG-Iterationen) |

### Auslastung und Spielraum für feinere Netze (RTX 3070 Laptop, 8 GB)

| Fall | Voxel | Gesamtzeit | GPU in Rechenphasen | GPU-Speicher max. | CPU Mittel / max. |
|---|---|---|---|---|---|
| Referenzhalterung vertikal | 2,6 Mio. | 14,0 s (v3.2: 15,6 s) | 84 % | 2,3 GB | 21 % / 42 % |
| K4 Hertz (Kontakt, 24 Iterationen) | 0,94 Mio. | ~45 s | 78 % | 1,0 GB | 18 % / 44 % |
| K1 Lochplatte 2× | 10,2 Mio. | 73 s | 76–94 % | an der Grenze | 28 % / 68 % |
| K2 Hohlkugel 1,5× | 12,4 Mio. | 66 s | – | an der Grenze (lief erst nach Freigabe der Lastverteilungs-Zellsuche) | – |

Die GPU ist beim Rechnen weitgehend ausgelastet; feinere Netze kosten direkt Rechenzeit (etwa linear in der Voxelzahl).
Der Speicher reicht bis etwa 10 Mio. Voxel; Referenzhalterung ließe sich etwa mit der doppelten bis dreifachen Voxelzahl rechnen.
Die CPU ist nur in Vorbereitung und Nachlauf beschäftigt (meist ein Kern). Beim Kontakt bestimmt die Zahl der
Kontakt-Iterationen die Zeit, nicht die Rechenleistung.

Nach Kernel-Änderungen kompiliert der erste Lauf neu (+~10 s); Zeiten gelten ab dem zweiten Lauf.
