# 31 – Ausbauplan Genauigkeit und Vertrauen (ab v3.5.0)

[← Hauptdokument](00_INDEX.md)

Zusammenführung zweier unabhängiger Analysen der Schwächen nach v3.4.0 (07.10.2026) mit Bewertung,
Kosten und Reihenfolge. Grundlage sind die Messungen aus [28](28_genauigkeit_ausbau.md) (Abschnitt 7: Ergebnisse,
Grenzen, Auslastung). Stand je Maßnahme in Abschnitt 6.

Was schon probiert wurde (mit Messwerten): [33 Versuchsprotokoll](33_entscheidungen_messwerte.md).

Leitlinie: **Bestehende Tests und Toleranzen werden nicht angepasst.** Neue, härtere Fälle kommen dazu; scheitern sie,
bleiben sie als Fehlschlag sichtbar und zeigen die Grenzen des Programms.

## 1. Verbleibende Schwächen (Ausgangslage v3.4.0)

| Schwäche | Größe | Ursache |
|---|---|---|
| Gekrümmte Flächen fast parallel zu einer Gitterebene (z. B. Kugel nahe den Achsen) | lokal ±5–8 %, wird beim Verfeinern nicht kleiner | Treppe der Randzellen (27 Innen/Außen-Proben), steckt in der Lösung selbst, nicht in der Auswertung |
| Feste Lager auf gekrümmten Flächen | Spannung direkt am Lager streut um 10–26 % | alle Knoten bis 0,6 Voxel gesperrt; Federlösung vorhanden, aber Referenzhalterung ×4 Rechenzeit (Standard aus) |
| Kleine Spannungskomponenten neben großen | ±2–3 % des Größtwerts | Rauschen der Randzellen |
| Kontaktspitzen (Hertz) | p₀ +6,6 %, Von-Mises-Maximum +9,8 % | Kontaktbreite nur wenige Voxel, keine lokale Verfeinerung |
| Validierung | zu „gitterfreundlich“ | viele Testflächen liegen genau auf Gitterebenen |
| Keine Aussage zur Verlässlichkeit | – | Spannungswerte an Singularitäten, Punktlasten, außerhalb der linearen Statik werden ohne Hinweis gezeigt |

## 2. Wo beide Analysen übereinstimmen

* Warnungen bei Singularitäten, Punktlasten, Lagerkanten und Gültigkeitswarnungen (Streckgrenze, große Verformung):
  billig, hoher Nutzen, zuerst.
* Härtere Validierungsfälle (gedrehte Kugel und Zylinder, kleine Kerbradien, Lagerbohrung, dünne Schale).
* Fehlerschätzer / Unsicherheitsfeld.
* Lager-Federn: Das Multigrid muss sie richtig behandeln.
* Snapping der Randknoten oder Ghost Penalty statt echter Schnittgeometrie prüfen.
* Lineares Beulen für dünne Wände (später).
* Die in v3.3.0 verworfenen Ideen (Unterzellen, Normalen-Glättung) bleiben draußen.

## 3. Bewertete und abgelehnte bzw. korrigierte Vorschläge

| Vorschlag | Bewertung |
|---|---|
| Kontaktdruck aus der Eindringung über Hertz-Formeln („Gap-Recovery“) | **abgelehnt**: schreibt die Theorie in das Ergebnis, mit dem sie verglichen wird (zirkulär); für Bauteile ohne Hertz-Geometrie gibt es keine Formel |
| KI-Filter für die Spannungen | **abgelehnt als Hauptweg**: braucht Trainingsdaten, keine Garantie bei neuen Geometrien, kann Fehler verstecken statt sie zu zeigen |
| „Space Warping“ | unscharf; die sinnvolle Form ist das Snapping (5.3.1) |
| Roher statt geglätteter Kontaktdruck „senkt den Hertz-Fehler“ | **korrigiert**: p₀ liegt schon zu hoch, ohne Glättung eher höher; roh anzeigen ist ehrlicher, nicht genauer |
| Randbewusste Rückgewinnung „löst die ±5–8 %“ | **korrigiert**: seit v3.3.0 eingebaut; die Restfehler stecken in der Lösung (Steifigkeit der Treppe). Gleichgewicht im Patch nur als Feinschliff (5.3.4) |
| „Multigrid muss die Federn in Restriktion/Prolongation aufnehmen“ | **korrigiert**: tut es schon (Paare auf allen Ebenen, Galerkin); Engpass ist der Glätter (l1-Jacobi bei Zeilen über 8 Knoten) zusammen mit sehr steifen Federn |
| Snapping „zerstört die Deduplizierung nicht“ | **korrigiert**: jedes verschobene Randelement hat eine eigene Matrix (Speicher wie Cut-Cells ohne Muster) |
| `Ke_custom` in float32 → „20 Mio. Voxel“ | **korrigiert**: Multigrid rechnet schon float32; fp32 im äußeren PCG gibt ohne Zusatzmaßnahmen 1,4·10⁻³ Fehler ([27](27_geschwindigkeit.md)); realistisch 10–20 % Speicher |
| Ghost Penalty „glättet die Treppe“ | **eingeschränkt**: dämpft Rauschen und stabilisiert fast leere Zellen, die Treppengeometrie bleibt |
| Beulen „schnell adaptiert“ | **eingeschränkt**: braucht die geometrische Steifigkeit je Element (spannungsabhängig, keine Muster-Deduplizierung) |

## 4. Kostenbasis

Bezug: Referenzhalterung vertikal (2,6 Mio. Voxel, RTX 3070 Laptop 8 GB) – 14,0 s gesamt, PCG 47 Iterationen, GPU-Speicher
2,3 GB, GPU in Rechenphasen 84 %, CPU im Mittel 21 %. Aufwand: S = Tage, M = 1–2 Wochen, L = mehrere Wochen.

## 5. Umsetzungsplan

### 5.1 Phase 1 – Prüfen und Vertrauen (ohne Eingriff in den Solver-Kern)

| # | Maßnahme | Stärken / Vorteile | Schwächen / Nachteile | Aufwand | Rechenzeit | Speicher |
|---|---|---|---|---|---|---|
| 1.1 | Härtere Validierungsfälle: Hohlkugel und Rohr um schiefe Winkel gedreht, Kerbe mit kleinem Radius, Bauteil mit Lagerbohrung, dünne Schale | zeigt die echten Grenzen; Grundlage für alle weiteren Bewertungen | Suite wird „röter“ (gewollt) | S | Suite +2–4 min | – |
| 1.2 | Statistische Messgrößen (Mittel, Streuung, Maximum über viele Oberflächenpunkte) | robuster als Einzelpunkte | mehr Auswertungscode | S | +Sekunden | – |
| 1.3 | Warnungen bei Singularitäten und Punktlasten (Innenecke ohne Radius, kleine Lastfläche, Lagerkante) | verhindert die häufigste Fehldeutung | Erkennung aus CAD-Kanten nicht perfekt, Fehlalarme möglich | S–M | < 1 s | – |
| 1.4 | Gültigkeitswarnungen (Streckgrenze als optionale Werkstoffangabe, Verschiebung > 5 % der Bauteilgröße) | trivial, nützlich bei Kunststoffen | Streckgrenze muss eingegeben werden | S | 0 | – |
| 1.5 | Fehlerschätzer / Unsicherheitsfeld (Differenz geglättete Spannung ↔ Integrationspunkte, an den Validierungsfällen geeicht) | zeigt, wo das Netz nicht reicht | Schätzer, keine exakte Fehlergrenze | M | +1–3 s (Nachlauf) | +1 Knotenfeld (Referenzhalterung ~+50 MB) |
| 1.6 | Kontaktdruck roh und geglättet umschaltbar, Warnung bei Kontaktbreite < 10 Voxel | Transparenz | Hertz wird dadurch nicht genauer | S | 0 | – |

### 5.2 Phase 2 – Lager ohne Faktor 4 bei der Rechenzeit

| # | Maßnahme | Stärken / Vorteile | Schwächen / Nachteile | Aufwand | Rechenzeit | Speicher |
|---|---|---|---|---|---|---|
| 2.1 | Glätter, der die Lagerfedern kennt (Block-Glätter je Lagerzelle statt l1-Jacobi; Federsteifigkeit an die Elementsteifigkeit gekoppelt) | baut auf vorhandenem Code auf (Federn wirken: T09 ±1–4 %) | Ursache der vielen Iterationen ist eine Hypothese | M | Ziel Referenzhalterung ≤ 1,3× | + Federzeilen (Referenzhalterung ~+300 MB) |
| 2.2 | Nitsche statt Federn (falls 2.1 nicht reicht) | mathematisch sauber, keine beliebige Steifigkeit | braucht Stabilisierung in Randzellen (→ 3.2), neue Integrale über die Lagerfläche | L | ähnlich 2.1 | ähnlich 2.1 |

### 5.3 Phase 3 – Treppe der Randzellen (zuerst Prototyp an den Fällen aus 1.1)

| # | Maßnahme | Stärken / Vorteile | Schwächen / Nachteile | Aufwand | Rechenzeit | Speicher |
|---|---|---|---|---|---|---|
| 3.1 | Node Snapping: Randknoten auf die CAD-Fläche ziehen | behebt Treppe und Lagerproblem an der Wurzel | eigene Matrix je Randelement; Elemente können an dünnen Stellen umklappen (Rückfall nötig); Feldabbildung/Multigrid setzen das reguläre Gitter voraus | L | PCG +20–40 % | Referenzhalterung ~0,8 Mio. Randzellen × 4,6 KB ≈ +3,5 GB (float64) – auf 8 GB knapp |
| 3.2 | Ghost Penalty: Gradientensprünge zwischen Randzellen bestrafen | stabilisiert fast leere Zellen, dämpft Rauschen; Speicher klein | behebt die Treppengeometrie nicht; Kopplungsterme in Operator und Multigrid | M–L | PCG +10–20 % | +10–20 % |
| 3.3 | Quantisierte Schnittgewichte (27 Punkte mit Gewichtsstufen statt Ja/Nein) | Volumen der Randzelle viel genauer, teilweise deduplizierbar | Zahl der Muster steigt stark; Unterzellen-Variante brachte nichts | M | Aufbau +Sekunden | im Prototyp messen |
| 3.4 | Gleichgewicht im Patch der Rückgewinnung | Feinschliff | behebt die Treppe nicht | S–M | +< 1 s | – |

### 5.4 Phase 4 – später

| # | Maßnahme | Stärken | Schwächen | Aufwand | Kosten |
|---|---|---|---|---|---|
| 4.1 | Speicher sparen (Randmatrizen einmal halten, Felder blockweise übertragen) – **erledigt v4.2.6** (Doku 44 § 8.4): +48 % rechenbare Voxel | ~10–20 % mehr Voxel | keine Verdopplung | S–M | – |
| 4.2 | CPU-Phasen parallelisieren (Voxelisierung, Randbedingungen) | große Modelle 20–40 % schneller | Python-Parallelisierung aufwendig | M | – |
| 4.3 | Lineares Beulen | wichtig für dünne Wände unter Druck | geometrische Steifigkeit je Element, Eigenwertlöser | L | je Eigenwert 5–20 Lösungen |
| 4.4 | Lokale Verfeinerung / Extrapolation aus zwei Auflösungen | Kontaktspitzen, Kerben | großer Umbau (Mehrgitter-Kern betroffen) | L | lokal +20–50 % |
| 4.5 | Kontakt: semi-glattes Newton-Verfahren | weniger Kontakt-Iterationen | anspruchsvoll | M–L | Kontakt schneller |

### 5.5 Reihenfolge

1. Phase 1 (darin 1.1 zuerst – alle weiteren Entscheidungen werden an den härteren Fällen gemessen),
2. 2.1 Lager mit passendem Glätter,
3. Prototyp-Vergleich 3.1 gegen 3.2 an den Fällen aus 1.1, danach Entscheidung,
4. Phase 4 nach Bedarf.

## 6. Stand

| # | Stand | Zuständig |
|---|---|---|
| 3.3 Momentenanpassung | **verworfen, Code entfernt v4.2.7** (Paket G1): an glatten Flächen besser (C2, T04, H2, H5 innen +7,1 → −4,4 %), an Kerben überschätzt sie die Spitze auch ohne Symmetrieebene (Lochplatte 30,74 → 31,27 MPa), T03 außen −0,8 → −3,8 %, Schraubenvorspannung falsch; Kerbe und Bohrung sind beide glatt und konkav – keine Wahl je Zelle möglich ([21](21_solver.md), [33](33_entscheidungen_messwerte.md)) | Paket G1 |
| 3.4 Gleichgewicht im Patch | **verworfen v4.2.7** (Paket G1, Prototyp): am Knoten bzw. linear im Patch Mittel 1,416 → 1,457/1,469 %, H3 −12,9 → −14,7/−15,4 %, Zylinderlager im Physiktest neu rot | Paket G1 |
| Proben-Versatz (Doku 28 C) | **nicht nötig** (Paket G1): Rauschen heute ≤ 0,05 %, Fläche auf Probenebene ≤ 0,027 % | Paket G1 |
| 4.1 Speicher sparen | erledigt v4.2.6: Spitze Referenzhalterung −25 %, größte Voxelzahl auf 8 GB 8,84 → ≥ 13,09 Mio. (+48 %), Doku 44 § 8.4 | Paket SA |

## 7. Entwicklungsschalter (zu entscheiden)

Vorgabe des Nutzers: Im fertigen Programm gibt es keine Solver-Optionen (Ausnahme denkbar: eine Option speziell für
Kerbspannungen). Akzeptabel ist auch eine dokumentierte Grenze der Form „Kerbspannungen werden bei weniger als n Voxeln
über den Kerbradius um x–y % unterschätzt“, wenn alle anderen Fälle sauber laufen. Heute: ab ~8 Voxeln über den
Kerbradius ±2 % (K1 −0,2 %), bei 4 Voxeln −13 % (H3); der Fehlerschätzer zeigt solche Stellen an. Entweder wählt das Programm selbst, wann welche
Variante greift, oder es gibt genau eine Variante. Vorerst wird nichts entfernt, was noch Verbesserungen bringen könnte (Nutzer, 07.10.2026). Die Schalter in `solver.py` sind keine Nutzereinstellungen (keine GUI),
das Programm läuft heute mit genau einer festen Kombination. Offen:

| Schalter | heute | zu entscheiden |
|---|---|---|
| `CUT_MOMENTS` (Momentenanpassung) | – | **entfernt in v4.2.7** (Paket G1): automatische Wahl je Zelle gemessen, Kerbe und Bohrung nicht trennbar ([21](21_solver.md)) |
| `SUPPORT_ROWS` (Lager an der echten Fläche) | – | **gelöst in v3.6.1**: Hybrid-Lager ist die einzige Variante, Schalter entfernt ([11](11_randbedingungen.md)) |
| `CUT_SUBCELLS` (Unterzellen) | – | **entfernt in v3.6.1** (gemessen: kein Gewinn) |
| `INCOMPATIBLE_MODES`, `CONSISTENT_LOADS`, `ROWS_BLOCK_DIAG`, `SPR_WEIGHT_LEN` | – | **Schalter und Altvarianten entfernt in v3.6.1** (Vorgabe Anwender: was keinen Gewinn bringt, fliegt raus); klassisches HEXA8 nur noch als Vergleichsfunktion für Tests |

