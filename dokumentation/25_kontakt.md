# 25 – Baugruppen: getrennte Bauteile, Kontakt, Werkstoff je Bauteil

[← Hauptdokument](00_INDEX.md)

Seit v2.6.0 werden die Bauteile einer Baugruppe **getrennt** gerechnet und über **Kontakte** gekoppelt.
Vorher wurde die Baugruppe als ein Körper voxelisiert: jede Berührung war verklebt und Spalte unter einer Voxelkante
verschwanden. Ein einzelnes Bauteil rechnet exakt wie zuvor (bitgenau gleiches Voxelnetz).

Module: `src/geometry/voxelizer.py` (Bauteile im gemeinsamen Gitter), `src/physics/contact.py` (Erkennung, Geometrie,
Kontaktzeilen, Augmented Lagrange), `src/physics/solver.py` (Kontaktschleife), `src/physics/multigrid.py`
(Kontakt im Vorkonditionierer), `src/main.py` (Baum, Eigenschaften, Speichern).

## Überblick (Ablauf)

```
STEP mit n Solids
 → Import: Kontakterkennung (berührende Bauteilpaare, Standard „Verbund“)          main._detect_contacts
 → Voxelisierung: jedes Bauteil eigene Voxel/Knoten im gemeinsamen Gitter          voxelizer._voxelize_parts
 → Lösen:  Randbedingungen nur auf Knoten ihres Bauteils                            solver.solve
           Kontaktgeometrie auf der echten (fein tessellierten) CAD-Fläche (GPU)    contact.ContactModel
           lineare Lösung → Kontaktstatus/-kräfte aktualisieren → … (keine Zeitschritte)
 → Ergebnis: Kontaktdruck, Reibschubspannung, Spalt; Kräfte je Kontakt im Auswertungsbaum
```

## 1. Bauteile trennen (Voxelizer)

`create_voxel_mesh(polydata, resolution, partial_cells, part_meshes=[…])`:
* Gitter (Ursprung, Kanten hx/hy/hz) wie bisher aus `polydata.voxelize` der **vereinigten** Baugruppe.
* Je Voxel: Mittelpunkt-Innen-Test gegen **jedes** Bauteil (GPU, Windungszahl). Überlappende Bauteile (Presspassung)
  bekommen beide einen Voxel. Voxel ohne Bauteil → nächstes Bauteil.
* Randschicht (Cut-Cells) **je Bauteil** gegen das eigene CAD-Netz.
* Knoten je Bauteil getrennt (Nummern fortlaufend). Zell-Arrays: `part_id` (Bauteil-Index wie `MainWindow.cad_parts`),
  `fill` (Füllanteil; 1 = Mittelpunkt im Material).
* **Wichtig:** an Kontaktflächen liegen Voxel und Knoten **mehrerer Bauteile übereinander** (gleiche Koordinaten).

### Gitterschlüssel je Bauteil (`virtual_ijk`)
Multigrid, Randextrapolation und Feldabbildung suchen Knoten/Zellen über ganzzahlige Gitterschlüssel. Damit sich die
Bauteile dort nicht vermischen, wird der Index je Bauteil verschoben: `i' = i + Bauteil · D`, D ein Vielfaches von 4096
(`part_stride`) – so bleibt auch die Vergröberung `i // 2` (bis 12 Ebenen) für alle Bauteile im selben Raster.
Bis zu 256 Bauteile (21-Bit-Schlüssel).

## 2. Kontakterkennung (GUI)

`detect_contact_pairs(part_meshes, search)`: für jedes Bauteilpaar mit überlappenden Hüllquadern werden Punkte der einen
Oberfläche (zugeschnitten auf den Hüllquader der anderen) gegen die andere abgefragt (GPU `mesh_query_point_sign_winding_number`).
Paar = Kontakt, wenn Punkte näher als der Suchabstand liegen **und die Normalen einander zugewandt sind** (n₁·n₂ < −0,3).
Standard-Suchabstand: 0,5 % der Baugruppen-Diagonale, mind. 0,05 mm (`default_search_distance`).

**Suchabstand beim Anlegen (KT3, v5.3.74):** Ein Kontakt aus gewählten Flächen bekommt
`suchabstand_vorschlag(Abstand, Standard)` = max(Standard, 3 × kleinster Abstand der gewählten Flächen zu Beginn (OCC, exakt)),
auf zwei Stellen aufgerundet (Schnapphaken: 0,173 mm → 0,52 mm; der Standard 0,114 mm fand dort keine Fläche). Rapid braucht
den Gleitweg nicht (§ 19: Zuschnitt um den Weg, Gegenpunkte je Teilschritt neu): 0,5 / 1,0 / 4 mm rechneten alle 67 Stellungen
gleich, 0,26 mm gab beim Einschnappen eine größere Kraftspitze (Doku 33 „## KT3“). **Exact** nimmt nur Flächen, die zu Beginn im
Suchabstand liegen – bei großem Gleiten muss er dort den Weg abdecken (§ 18; Prüfliste meldet das). Ältere Projekte behalten
ihren Wert; ein fehlender Wert wird im Dialog als der gerechnete Standard angezeigt (nicht mehr 0,100 mm). Der Knopf
„Automatisch“ (Kontaktflächen bzw. Suchabstand verwerfen) und „Erweitert“ entfallen (Anwenderwunsch).

Neue Paare bekommen Typ **Verbund** (verhält sich wie früher). Bestehende Kontakte bleiben bei erneuter Erkennung erhalten.

### Datenmodell `MainWindow.contacts` (Liste von Dicts, wird im Projekt gespeichert)

| Schlüssel | Inhalt |
|---|---|
| `part_a`, `part_b` | Bauteil-Indizes (Reihenfolge der Solids im STEP) |
| `type` | `bonded` (Verbund), `no_separation` (Ohne Abheben), `frictionless` (Reibungsfrei), `frictional` (Reibung) |
| `mu` | Reibwert (nur `frictional`) |
| `search` | Suchabstand [mm] – Flächenpunkte näher als dieser Abstand gehören zum Kontakt |
| `close_gap` | „Berührung bis“ [mm] – Spalte/Überdeckungen darunter gelten als 0 (gleicht die Tessellierung aus; Standard 0,02) |
| `faces_a`, `faces_b` | von Hand gewählte Kontaktflächen (Flächenkennungen `face_hash` wie bei den Randbedingungen); fehlen sie, gilt der Vorschlag. Bei Geometrie anpassen / Modell austauschen werden sie wie Randbedingungen mitgeführt (KR1, Doku 18) |
| `flaechen_fehlen` | KR1: Liste `"a"`/`"b"` der Seiten, deren Fläche nach einer Geometrieänderung nicht zuordenbar war; die Prüfliste meldet einen Fehler (sperrt Rechnen), bis der Anwender die Flächen neu wählt (oder „Automatisch“) |

## 3. Kontaktgeometrie (`ContactModel.__init__`)

* **Fein tessellierte** Bauteilnetze (`importer.fine_part_mesh`, Sehnenfehler 0,002 mm, Winkel 0,02 rad; einmal je
  Bauteil in `cad_parts[i]["mesh_contact"]` zwischengespeichert). Die Anzeige-Tessellierung (0,01 mm) war für gekrümmte
  Kontakte zu grob (Hertz: Spalt über die Kontaktbreite nur ~0,1 mm).
* **Kontaktseite (Slave)** = Bauteil mit der kleineren Fläche in der Kontaktzone, Gegenseite = Master. Ab v4.2.8:
  unterscheiden sich die Flächen um weniger als `SLAVE_AREA_TIE` = 5 %, wird die stärker gekrümmte Seite Kontaktseite
  (95-%-Quantil der Normalenwinkel zur mittleren Normale, mindestens `SLAVE_SPREAD_DEG` = 1° mehr) – K4: Zylinder
  9,010 mm² gegen Block 8,97 mm² (0,45 % Unterschied); mit dem Block als Kontaktseite σzz(b) +1,1 statt −0,4 %,
  σ_vM Oberfläche +2,4 statt −0,4 %. Eben auf eben (K3, K5, K6): Regel greift nicht. Die Konsole nennt beide Flächen.
* Zuschnitt (`_crop`): nur Dreiecke im erweiterten Hüllquader der Gegenseite. Ab v4.2.8 (`refine=True`) werden
  Dreiecke, die über den Quader hinausragen, vorab auf 1/10 der Quaderdiagonale unterteilt und neu zugeschnitten.
  Vorher zählte eine große ebene CAD-Fläche (wenige lange Dreiecke) ganz ins Dreiecksbudget der Abtastung, und die
  Kontaktzone wurde gröber abgetastet: K4 mit Block 120 × 60 mm 580 statt 2211 Punkte, p₀ +43 %
  ([33](33_entscheidungen_messwerte.md) Paket G2). Nebenbei: Punkte der Blockseite K4 378 684 → 30 983, Kontaktgeometrie 3,6 → 0,9 s.
* Integrationspunkte: Slave-Dreiecke auf ≤ h/2 unterteilt, dann je Rasterzelle (Kante h/2) und Normalenrichtung
  **zusammengefasst** (flächengewichtet). Ohne das Zusammenfassen erzeugten lange CAD-Dreiecke (Zylinder) 20× zu viele Punkte.
  Ab v4.2.29 (Paket Z6) teilt `_bisect_triangles` die Dreiecke selbst – gleiche Kantenwahl mit Dreiecksbudget, gleiche
  Halbierung, gleiche Reihenfolge wie `field_mapping.subdivide_long_triangles`, aber ohne das Zusammenführen doppelter
  Kantenmittelpunkte (für die Abtastung unnötig, die Ecken sind dieselben Zahlen) und mit vererbten Kantenlängen; die
  Gruppennummer je Rasterzelle kommt aus einem dichten Feld statt aus einer Sortierung. Ergebnis **bitgleich**, T08
  (Gewinde: 9 932 schmale Dreiecke → 3,8 Mio. Teildreiecke) Abtastung 5,7 → 2,5 s, Kontakt-Geometrie 7,5 → 4,1 s
  ([33](33_entscheidungen_messwerte.md) „Z6“).
* **Geometrie und Zustand getrennt (ab v4.2.29, Z6):** alles bis zu den Zeilen und Steifigkeiten hängt nur von Netz,
  Bauteilnetzen, Kontaktdefinitionen und Werkstoffen ab. Der Solver legt das Modell in seinen Zwischenspeicher
  (`scache["contact"]`, mit dem Fenster-Zwischenspeicher aus Z1 über Rechnungen hinweg, [44](44_augmented_lagrange_geschwindigkeit.md) § 8.3);
  jede Rechnung beginnt mit `ContactModel.reset()` (λ = 0, Status aus dem Anfangsspalt, Haften, Zeilenrichtungen wie
  nach dem Aufbau – Gleiten dreht sie sonst) und damit im selben Zustand wie mit einem neu gebauten Modell. Erneut lösen
  nach Laständerung: Konsole „Kontakt-Geometrie aus dem Zwischenspeicher“, Geometrie 0 s. Die Zellsuche
  (`VoxelFieldMapper`) teilt das Modell mit dem Solver und der Ergebnisanzeige (Parameter `mapper`).
* Je Punkt: nächster Master-Punkt `x_m`, Master-Normale `n` (außen, zeigt zum Slave), Anfangsspalt `g0` (Vorzeichen über
  die Windungszahl, negativ = Überdeckung), Fläche `a`. Filter: |g0| ≤ Suchabstand und Normalen zugewandt.
* Je Seite der Voxel (Element), der den Punkt enthält (`VoxelFieldMapper.locate(..., part)`), und die trilinearen
  Ansatzfunktionen N (HEXA8-Reihenfolge).
* **Kopplungspunkte je Knoten (ab v3.7.0, § 13):** Die Integrationspunkte werden nicht mehr einzeln gekoppelt, sondern
  mit bilinearen Gewichten auf die Knoten eines Gitters in ihrer Kontaktebene zusammengefasst (`_node_groups`; Ebene ⟂
  zur Hauptachse der Normale, Gitter = Voxelknoten, Schlüssel Kontaktdefinition / Achse und Vorzeichen der Normale /
  2 Gitterindizes). Je Knoten ein Kopplungspunkt: Fläche = Σ Gewicht·a, Normale, Spalt g0 und Höhe in
  Normalenrichtung = gewichtete Mittel, in der Ebene **genau auf dem Knoten** (Masterpunkt um denselben Betrag
  verschoben). Die Integrationspunkte bleiben für Anzeige und Ausgabe erhalten (Felder `xs`, `area`, …), die Zeilen
  gehören zu den Kopplungspunkten (`c_*`).

### Kontaktzeilen
Zeilen je **Kopplungspunkt** (ab v3.7.0; vorher je Integrationspunkt). Eine Zeile r koppelt 16 Knoten (8 Slave, 8 Master): Gewichte `w = [N_s·d, −N_m·d]`, d = Richtung. Linearisierte
Relativverschiebung `s = wᵀu`, Spalt `g = g0 + s` (kleine Verschiebungen, kleines Gleiten).

| Kontaktart | Zeilen je Punkt | Verfahren |
|---|---|---|
| Verbund | 3 (x, y, z), Gleichheit s = 0 | **Penalty**, α = 30 – eine lineare Lösung |
| Ohne Abheben | 1 (Normale), s = 0 | Penalty, α = 30 – eine Lösung |
| Reibungsfrei | 1 (Normale), g ≥ 0, p ≥ 0 | **Augmented Lagrange**, α = 100 |
| Reibung | 1 Normale + 2 tangential | Normal ALM (α = 3; v3.3–v3.6: 10, bis v3.2: 30), tangential Penalty (α = 10) mit Coulomb-Projektion |

Steifigkeit `k = α · E_min · a / h_min` (E_min = kleinerer E-Modul der beiden Bauteile).

`PENALTY_ALPHA_FRIC_N` (Normalrichtung bei Reibung) ist seit v3.3.0 10 statt 30: Mit dem weicheren Element
(inkompatible Moden, [26](26_elementgenauigkeit_locking.md)) schaukelte „Haften“ im Test mit 30 zwischen offen und
geschlossen (150 Iterationen ohne Konvergenz), mit 10 konvergiert es in 14 Iterationen bei gleichem Ergebnis.
Seit v3.7.0 ist es **3**: Mit der Kopplung je Knoten (§ 13) trägt eine Zeile die Steifigkeit von etwa 4 früheren
Punktzeilen, die Randknoten schalten als Ganzes um – „Haften“ lief mit 10 in einen Zweierzyklus (121 ↔ 114 geschlossene
Knoten, 150 Iterationen, Reibkraft 2153 statt 2000 N), mit 30 noch schlechter (auch „Gleiten“ falsch). Mit 3: Haften
15 Iterationen, 1979 N; K5 −0,15 %, K6 +0,62 % wie zuvor. Die Normalrichtung ist Augmented Lagrange – die weichere
Feder ändert das Ergebnis nicht, nur den Weg dorthin.

**Warum Penalty bei Verbund?** Bis v3.6 waren die Punkte gegenüber den Voxelknoten überbestimmt (z.B. 20 000 Punkte auf
~1 000 Knoten). Augmented Lagrange konvergierte dort kaum – die Kräfte in den redundanten Richtungen drifteten. Penalty
mit α = 30: Versatzfehler σ·h/(α·E) ≈ 1e-6 mm, im Zugtest 0,15 % (übliche Standardwahl bei Verbund). Mit der Kopplung je
Knoten (v3.7.0) ist die Überbestimmung beseitigt; Verbund bleibt bei Penalty (bewährt, eine lineare Lösung).

## 4. Lösung: Kontaktschleife (`WarpSolver.solve`)

```
k_eff, coef = ContactModel.k_effective(), rhs_coefficients()
wiederholen (max. 60, mit Reibung 150):
    Zwischenrunde, wenn Startzustand oder vorige Runde weit weg (Status gewechselt UND Kraftänderung oder
                   Gleichgewicht > 10·Ziel): PCG nur auf 1e-5, sonst voll auf 1e-8 (ab v4.2.29, Z6)
    f_c = Σ coef_r w_r                         (GPU sammeln.zeilen_verteilen64, je Knoten in fester Reihenfolge, RK2)
    löse (K + Σ k_eff w wᵀ + Federn) u = f + f_c   (PCG + Multigrid, Warmstart; inkl. Schraubenvorspannung)
    s = wᵀu                                    (GPU rows_dot_kernel)
    ContactModel.update(s):
        Normal:     λ ← max(0, λ − k g); geschlossen, wenn λ − k g > 0
        Gleichheit: λ = −k g (Penalty)
        Reibung:    Prüfkraft T = −k_t s_t; |T| ≤ μ F_n → Haften, sonst Gleiten (Kraft −μ F_n in Gleitrichtung)
    Federn/Multigrid nur neu, wenn sich der Status/die Tangente deutlich ändert
    konvergiert: Eindringung ≤ max(min(1e-3·|u|max, 1e-3 h), 1e-7 h) UND Änderung der Kontakt-KNOTENkräfte (normal und
                 tangential getrennt) ≤ 1e-3 (Reibung 5e-3) UND Gleichgewicht ≤ 1e-3 (Reibung 5e-3, ab v4.2.11, § 15)
                 UND die Runde war voll gerechnet (keine Zwischenrunde)
```

* **Keine Zeitschritte**: Statik mit kleinen Verschiebungen; die Iteration bestimmt nur, wo Kontakt besteht.
  **Lastschritte** (ab v4.3.1, L2a, [48](48_lastschritte.md)): eine Rechnung kann in Schritte k = 1…N geteilt sein
  (erst Vorspannung, dann Betriebslast; Schraube mit Last ohne weitere Angabe = 2 Schritte). Innerhalb eines Schritts
  proportionale Belastung wie bisher; die Kontaktschleife läuft je Schritt und startet im Zustand am Ende des
  Vorschritts (λ, Status, Gleiten, kfac, Zeilenrichtungen, Gewichte, Warmstarts; `reset()` nur vor Schritt 1, die erste
  Runde ab Schritt 2 ist voll, nicht locker). Reibungsgeschichte: bleibender Schlupf S_p je Kopplungspunkt als
  Anfangsspalt der Tangentialzeilen `g0 = −S_p·Richtung`, haftende Tangentialzeilen dann `coef = −k·g0`; fortgeschrieben
  am Schrittende (`schritt_abschliessen`: Gleiten S_p ← S + T/k_t mit der Kraft der Lösung λ_u, offen S_p = 0). Mit
  Vorgeschichte zusätzlich: Richtungsumkehr eines gleitenden Punkts geht über Haften (Kraft auf die Grenze begrenzt;
  sonst pendelte das Entlasten zwischen ±Gleiten, LS6). Die Halteregel `GLEIT_HALTEN` (L2a) ist seit GL1 (v5.1.0)
  entfernt – der Status „gleitet“ kommt aus den Kräften (§ 17). Ohne Schritte (N = 1) ist g0 tangential 0 und alles wie zuvor.
* **Konvergenz über Knotenkräfte** statt über die Kraft je Punkt: mehrere Punkte teilen sich dieselben Voxelknoten –
  wie sich die Kraft auf sie verteilt, ist für die Lösung gleichgültig, wandert aber endlos.
* **Reibung – konsistente Tangente**: gleitende Punkte richten ihre beiden Tangentialzeilen neu aus (t₁ = Gleitrichtung,
  t₂ ⟂). In t₁ ist die Kraft fest (μF_n), die Ableitung dort 0 (semi-glattes Newton-Verfahren, § 17; nur eine
  Restfeder `SLIP_PROX` = 1e-6·k gegen exakte Singularität – bis v4.2.10 5 %, bis v5.0.0 0,1 %, beides zu steif), in t₂ die
  Steifigkeit k·μF_n/|T| (Ableitung der Coulomb-Projektion). Nach einer Drehung werden Gewichte und Multigrid-Kontakt neu
  aufgebaut (`mg.set_contact`). Ohne konsistente Tangente: Haften 65 statt 17 Iterationen, teils Divergenz.
* **Schraubenvorspannung** wird in **jeder** Kontaktiteration neu überlagert (Teilproblem dort linear) – im
  Anziehschritt der Schraube; danach ist sie eingefroren (Skalierung fest, Kraft aus der Steifigkeit, [48](48_lastschritte.md)).
* **Eindringungs-Toleranz** (ab v3.9.0, Roadmap A2): relativ zur größten Verschiebung, aber höchstens 1e-3 Voxel. Bis
  v3.8.0 nur `1e-3·|u|max`: biegt sich ein langer Arm um 50 mm oder wird die Baugruppe verschoben, durfte ein Kontakt
  an anderer Stelle 0,05 mm (bei h = 0,5 mm ein Zehntel Voxel) eindringen. Test „Verschoben 50 mm“ in
  `tests/test_contact.py`: zwei Würfel unter Druck (Test 1) zusätzlich um 50 mm verschoben, Toleranz jetzt 9,6·10⁻⁶ statt 5·10⁻² mm; Kraft,
  Druck (Δ 4·10⁻⁸ MPa), σzz und Stauchung gleich. In diesem Fall entscheidet ohnehin das Kraftkriterium (Gegenprobe
  mit der alten Toleranz: gleiches Ergebnis) – die Änderung ist eine Absicherung für Fälle, in denen der Druck erst nach
  mehreren Iterationen stimmt.
* **Stabilisierungsfedern**: Bauteile ohne eigene Lagerung (nur über Kontakt gehalten) bekommen 1e-9·E·h je Knoten
  (verhindert eine singuläre Matrix, solange der Kontakt offen ist). Die Summe der Federkräfte wird ausgegeben und im
  Ergebnis als `stabilization` = {force, reference, parts} abgelegt; tragen die Federn mehr als 0,1 % der Last, warnt
  die App ([32](32_warnungen.md), `stabilisierung`, ab v3.9.0).
* PCG-Toleranz mit Kontakt 1e-8 (statt 1e-6): λ wird aus k·g aktualisiert, Lösungsrauschen ginge direkt ein.
* **Zwischenrunden mit lockerer Toleranz (ab v4.2.29, Paket Z6, `CONTACT_TOL_LOOSE` = 1e-5):** solange der
  Kontaktzustand noch weit weg ist (Startzustand geraten; Status gewechselt und Kontakt-Knotenkräfte oder Gleichgewicht
  über `CONTACT_LOOSE_FAR`·Ziel), wird nur auf 1e-5 gelöst – λ wird in der nächsten Runde ohnehin neu bestimmt. Die
  Statuszahl allein entscheidet nicht (Randpunkte mit p ≈ 0 wechseln endlos, § 15). Beenden darf die Iteration nur eine
  volle Runde (1e-8); das ausgegebene Residuum stammt nur aus vollen Runden. K4: 196 → 93 PCG-Iterationen,
  Rechnung 17,1 → 13,7 s; Kontaktstatus je Punkt in K3–K6 identisch.
  **Das Endergebnis ist nicht bitgleich:** die Iteration endet bei Kraftänderung ≤ 1e-3, der Rest bis zum Fixpunkt
  (g = 0 auf den geschlossenen Zeilen) hängt vom Weg ab. Gegen eine bis zum Stillstand gerechnete Lösung (Ziel 1e-9,
  60 Runden) liegt der alte Weg bei K4 3,8e-7 (u) / 2,2e-5 (σ_vM) daneben, der neue 1,75e-7 / 9,5e-6; alt gegen neu
  5,4e-7 / 2,1e-5 – kleiner als der Abstand des alten Wegs zum Fixpunkt. K5 (Reibung): beide 4,7e-4 vom Fixpunkt, alt
  gegen neu 1,7e-6; K6 (Haften): alt 4,3e-5, neu 4,0e-6 vom Fixpunkt (alt endete in Runde 2 knapp unter dem
  Kraftziel, neu ist Runde 2 eine Zwischenrunde) ([33](33_entscheidungen_messwerte.md) „Z6“).
* **Frühabbruch ohne Fortschritt (ab v5.3.11, Paket KR2, Befund N4c):** `KontaktStillstand` (Unterart von `NumerikFehler`),
  wenn in den letzten `STILL_FENSTER` = 10 vollen Runden max(Kraftänderung, Gleichgewicht) überall über `STILL_GRENZE` = 10 % liegt
  und (a) seit dem letzten Neusuchen der Gegenpunkte (Sprung) mindestens `STILL_RUNDEN` = 20 Runden vergangen sind und sich das
  Beste dieser 10 Runden gegenüber den Runden davor nicht wenigstens halbiert hat (`STILL_BESSER`), oder (b) der Teilschritt
  `STILL_HART` = 60 Runden erreicht (ab v5.3.18, KR3: auch unter 10 % Änderung – ein Versuch hing bei 9 % ohne Statuswechsel 150 Runden fest). „Pendeln“ (3 Sprünge) wird ebenfalls als `KontaktStillstand` mit Ort gemeldet. Folge wie bei
  NaN: zurücksetzen, halbieren. Im kleinsten Teilschritt (alle `TEIL_HALBIERUNG_MAX` Halbierungen) wird ein Stillstand wie früher
  nach `max_it` als „nicht konvergiert“ übernommen – aber schon nach ~20 Runden. Abbruch mit **Teilergebnis**, wenn an einer
  Stelle mehr als `TEIL_FEHL_MAX` = 12 Fehlschläge oder mehr als `TEIL_TIEF_MAX` = 4 in den beiden kleinsten Teilschrittgrößen
  auftreten (beide Zähler beginnen neu, sobald der Teilschritt wieder seine volle Größe hat) bzw. ein Fehler im kleinsten
  Teilschritt nicht übernommen werden kann (NaN). Teilergebnis: Verschiebung und Kontaktzustand des letzten gültigen
  Teilschritts, Last/Wegvorgabe auf dessen Anteil, weitere Lastschritte entfallen; `ergebnis["abbruch"]` = {schritt, anteil, text,
  ort}, Meldung „Rechnung vorzeitig beendet – Teilergebnis bis n %“ (main `konvergenz_meldung`) mit Ort (Kopplungspunkt mit dem
  größten Sprung bzw. kleinsten Spalt), häufiger Ursache und Abhilfe. Ohne gültigen Teilschritt wie bisher Fehlermeldung ohne
  Ergebnis. P18 mit höherer Rastnase, neue Flächen nicht im Kontakt: vorher 150 Runden je Teilschritt ohne Ende, jetzt
  Teilergebnis nach 1,5–3 min; mit den neuen Flächen rechnet die Form durch ([33](33_entscheidungen_messwerte.md) „KR2“, `test_kr2`).
* **Neue Nachbarflächen (ab v5.3.11, KR2):** Nach „Geometrie anpassen“ und „Modell austauschen“ kommen neue Flächen (ohne
  Vorgänger in der Flächenhistorie bzw. mit einer Kennung, die es im alten Modell nicht gab), die eine Kante mit einer
  Kontaktfläche teilen, automatisch zur selben Kontaktseite (`fenster/geometrie.py` `_neue_nachbarflaechen`).
* **Anfangsüberschneidung (ab v5.3.11, KR2):** Beim Aufbau des großen Gleitens misst `ContactModel` die tiefste Überschneidung
  der Kontaktseite in die Gegenseite (`anfang_ueberschneidung`: Tiefe, Ort, Kontakt). Mehr als ein Voxel → Modellwarnung
  „Bauteile überschneiden sich am Anfang“ (Dialog). Hintergrund: Die Paarsuche verwirft tief eingedrungene Punkte (Richtung
  passt nicht), die Kontaktrunden finden dann keinen Zustand (P18 nach Offset +0,5 mm: 0,22 mm = 2,6 Voxel).

## 5. Multigrid mit Kontakt

* Ebene 0: Kontaktzeilen (Rang 1, Gewichte mit den Lager-Projektoren P multipliziert).
* Ebene 1: **Kontaktpaare** = (Grob-Element Slave, Grob-Element Master) mit voller 48×48-Matrix
  `Σ k ŵ ŵᵀ`, ŵ = auf die Grob-Elemente übertragene Gewichte (CHILD_W des Oktanten).
* Ebene ≥ 2: Galerkin `Σ Tᵀ K T` über die feinen Paare (Kernel `mg_pairs_coarsen_kernel`). Geprüft: Abweichung zu
  Rᵀ A R < 2e-7.
* **Glätter** (ab v3.5.0, seit v3.6.1 fest eingebaut): für den Kontaktanteil der **3×3-Block k·w_a·w_aᵀ** je Knoten
  (`mg_rows_block_kernel`); nach jedem `update_contact` wird lambda_max(D⁻¹A) per Lanczos neu geschätzt (seit v5.3.1 mit
  `LANCZOS_STEPS_KONTAKT` = 10 statt 20 Schritten, Startvektor einmal je Ebene; P18 19 → 9 s, R_z +0,035 %), der
  Chebyshev-Glätter passt sein Intervall an. PCG-Iterationen gesamt: K4 Hertz 741 → 444 (60 → 38 s), K5 387 → 273,
  K6 49 → 31, K3 28 → 23, T08 135 → 45; Ergebnisse unverändert.
  Bis v3.4 **l1-Jacobi** (Diagonale je Freiheitsgrad Σ_j |A_ij|): Mit dem 3×3-Block hatte D⁻¹A Eigenwerte bis 16 – der
  damalige gedämpfte Jacobi mit festem ω schaukelte diese Anteile auf; seit dem Chebyshev-Glätter mit geschätztem
  lambda_max ist das kein Problem mehr.
* Gröbste Ebene: bei Kontaktänderung Cholesky (0,25 s bei 3000 DOF) statt Eigenzerlegung, falls regulär.

## 6. Werkstoff je Bauteil

`MainWindow.part_materials = {Bauteil-Index: {"E", "nu", "rho"}}` (fehlt = `self.material`). Material-Dialog: „Gilt für“
(Alle Bauteile / einzelnes Bauteil, „Eigenen Werkstoff entfernen“); im Baum Bauteil anklicken → Werkstoff anzeigen/ändern.
Solver: Standardmatrix und C-Matrix je Werkstoff (`elem_mat`, `node_mat`), Cut-Cells mit dem Werkstoff ihres Bauteils,
Schwerkraft mit der Dichte des Bauteils, Vergleichsdehnung/GDH mit ν je Knoten. Varianten speichern ν je Punkt (`_nu`).

## 7. Ergebnisse

| Größe | Quelle |
|---|---|
| `Kontaktdruck (MPa)` | ab v3.7.0: Kraft/Fläche je Kopplungspunkt (Knoten), **bilinear** an die Integrationspunkte interpoliert (bis v3.6: L2-Glättung der Punktwerte); Verbund: Normalanteil der Bindungskraft (Zug < 0) |
| `Kontakt-Reibspannung (MPa)` | Betrag der tangentialen Kontaktspannung (wie der Druck interpoliert) |
| `Kontaktspalt (mm)` | Spalt g an Punkten mit Normalzeile (außerhalb der Kontaktzone: leer/NaN) |
| `Kontaktdruck roh (MPa)` | ab v3.5.0, **ohne** Glättung (`ContactModel.raw_pressure`): ab v3.7.0 der Knotendruck Normalkraft/Knotenfläche, mit den Kopplungsgewichten an die Punkte gebracht – **identisch** mit `Kontaktdruck`, weil nichts mehr geglättet wird; Σ Druck·Fläche = Normalkraft exakt. Bis v3.6 Punktkraft / Punktfläche mit Schachbrett ([32](32_warnungen.md)) |

* Bis v3.6 wurde geglättet, weil die Punktkräfte der überbestimmten Punkt-Kopplung von Punkt zu Punkt oszillierten
  (Schachbrett, Spitzen bis +870 %). Mit der Kopplung je Knoten (§ 13) gibt es kein Schachbrett mehr; der Druck je
  Knoten wird nur noch interpoliert. Gesamtkräfte werden aus den Kopplungskräften summiert (exakt).
* Anzeige auf der CAD-Fläche: Werte der nächsten Kontaktpunkte (≤ 0,6 Voxel, `field_mapping.contact_fields_on_points`);
  Voxelansicht: Knotenfeld (`ContactModel.nodal_field`).
* Ergebnisliste: die Kontaktgrößen erscheinen nur, wenn das Ergebnis Kontakt enthält (`_sync_result_combo`).
* Auswertungsbaum: je Kontakt „Normalkraft (Summe) … · resultierende Kontaktkraft …“ (EX3, Entscheid; Summe =
  Σ der senkrechten Anteile der Kopplungskräfte `normal_force`, resultierend = Betrag ihrer Vektorsumme `resultant_force`; gleich
  in Exact und Bericht, `hilfen.kontakt_kraft_text`), Reibkraft (Resultierende), geschlossene Fläche, p_max geglättet und roh,
  Breite der geschlossenen Zone in mm und Voxeln (`_show_contact_summary`). Unter 10 Voxeln Breite erscheint ein Hinweis
  „Schmale Kontaktzone“ ([32](32_warnungen.md)).
* `summary()` je Kontakt ab v3.5.0 zusätzlich `max_pressure_raw` und `width` (Breite der geschlossenen Zone, kurze
  Hauptachse in der Tangentialebene, `_closed_width`).
* Solver-Rückgabe `results["contact"]`: Punkte (Slave/Master), Normalen, Fläche, Druck, Schub, Spalt, Status
  (0 offen, 1 haftet/geschlossen, 2 gleitet), `summary` je Kontakt, `converged`, `iterations`; ab v3.5.0 `pressure_raw`
  (dazu Knotenfeld `nodal_contact_pressure_raw`).

## 8. Ergebnisfläche je Bauteil

`field_mapping.build_result_surface(part_meshes, voxel_mesh, pitch, …)` baut die CAD-Ergebnisfläche **je Bauteil**
(Unterteilung, Verfeinerung, Interpolation mit den Ansatzfunktionen DES Bauteils) und führt sie zusammen. Punktfeld
`_part` (intern, „_“ = nicht anzeigen). Genutzt von Hauptansicht und Variantenablage. Schnittfläche: Bauteil je
Schnittpunkt über den Innen/Außen-Test (`section_cap.build_section_cap(..., part_meshes)`).

## 9. Bedienung (Kurz)

* **Kontakt**-Knopf (Setup): Flächen zweier Bauteile gewählt → Kontakt anlegen; nichts gewählt → automatisch erkennen.
* Kontakt im Baum anklicken: Bauteile farbig (blau/orange), Art, μ, Suchabstand, „Berührung bis“ → *Anwenden*,
  *Kontakt löschen*. Kontextmenü: „Kontakte neu erkennen“.
* **KB2 (v5.3.38):** Jeder Kontakt steht im Baum unter **beiden** Bauteilen (Zeilen `contact_<i>` unter A und `kontaktref_<i>` unter B,
  doppelte Anzeige gewollt; Klick auf eine der beiden Zeilen zeigt denselben Kontakt). „Kontakt anlegen“ zwischen zwei Bauteilen, die schon
  einen Kontakt haben, legt keinen zweiten an, sondern nimmt die gewählten Flächen zum bestehenden dazu (ist dessen Art nicht Verbund,
  kommt eine Rückfrage; die Art bleibt). Mehrfachauswahl im Baum (Strg/Umschalt) und **ein** „Löschen“ für viele Kontakte (eine
  Rückfrage, ein Schritt für Strg + Z). Der Scrollstand des Baums bleibt beim Klick (N23).
* „Berührung bis“ bei **nicht anschmiegenden** gekrümmten Kontakten (Kugel/Zylinder auf Ebene) klein wählen
  (z.B. 0,001 mm), sonst wird der echte Spalt in Kontaktnähe als Berührung behandelt.

## 10. Validierung

| Fall | Ergebnis (v2.6.0) |
|---|---|
| `tests/test_contact.py` | 18 analytische Prüfungen (Druck, Zug/Abheben, Verbund, Spaltschluss, Haften, Gleiten) |
| K3 zwei Würfel reibungsfrei | Kraft exakt, σ exakt, p_max +1,2 % |
| K4 Hertz Zylinder/Ebene | Kraft exakt, σz in Tiefe b −1,4 %, 2b −1,2 %, p₀ +7,8 % (Toleranz 10 %), Von-Mises Oberfläche +1,5 %, Von-Mises-Maximum unter der Oberfläche +11 % (Toleranz 15 %) – Stand v2.6.0; **seit v5.1.0 (PK3) Block 120 × 60 mm: alle sechs Messgrößen in ±5 %, Von-Mises-Maximum +3,5 %** |
| K5 Reibung Gleiten | F_R = μN −0,15 % |
| K6 Reibung Haften | F_R +0,6 % |
| T08 Schraube in Hülse (Verbund, automatisch erkannt) | wie zuvor in Toleranz |

**Von-Mises beim Hertz-Kontakt:** im Kontakt selbst nur 0,40 p₀ (fast allseitiger Druck), Maximum 0,56 p₀ in 0,70·b
Tiefe in beiden Körpern – das Bild „höchste Vergleichsspannung unter der Oberfläche“ ist physikalisch richtig
(Johnson, Contact Mechanics, Kap. 4).

## 11. Grenzen

* Kleine Verschiebungen; kleines Gleiten (Kontaktpaare einmal bestimmt) – ab KS3 (v5.2.0) großes Gleiten mit Teilschritten und neu gesuchten Gegenpunkten, sobald Wegvorgaben die Partner um mehr als 0,5 Voxel gegeneinander verschieben (§ 19).
* Lastschritte (ab v4.3.1): Reihenfolge über Schritte, innerhalb eines Schritts proportional. Gleiten über der
  Rutschgrenze konvergiert seit GL1 (v5.1.0, § 17; LS5 Schritt 2 150 → 11 Iterationen). Kontaktpaare werden einmal bestimmt (kleines Gleiten auch über alle Schritte).
  **Stand L3 (v4.3.2):** Eingabe in der Schritt-Tabelle, Auswahl „Schritt k von N“ im Ergebnis, Fälle LS1/LS4/LS5/LS7/LS8/LS8G
  in der Suite. Seit GL1 behoben: Gleiten über der Rutschgrenze (LS5, LS8G konvergiert), LS3 Gleitfläche (50,77 / 50,77 mm²).
  Bekannte Grenzen: ein Schritt rechnet proportional (kein Be-/Entlasten innerhalb eines Schritts);
  Lager nicht je Schritt schaltbar; Topologie weist Schritte ab; das Submodell rechnet einen Schritt (aus dem letzten).
* Reibung nahe der Haftgrenze (großflächiges Gleiten mit Kippmoment): bis v5.0.0 bis 150 Iterationen, seit GL1 10–21
  (§ 17). Seit v4.2.11 wird das Gleichgewicht der Kontaktkräfte geprüft (§ 15) – ohne Konvergenz nennt die Warnung, wie
  weit die angezeigten Kontaktkräfte von den Kräften der Verschiebungslösung abweichen.
* Kontaktdruck an Kanten/Singularitäten und Spitzenwerte (Hertz p₀ +8 %) hängen von der Voxelgröße ab; die Kontaktbreite
  sollte mehrere Voxel umfassen.
* Selbstkontakt eines Bauteils wird nicht erkannt.

## 12. Genauigkeit und Grenzen am Hertz-Fall K4 (Untersuchung v3.6.0)

Gemessen mit eigenem Auswerteskript (Druckprofil, Spannungen entlang der Mittelachse), Versuche im Einzelnen:
[33](33_entscheidungen_messwerte.md) § 5.

* **Lösung stimmt:** σzz unter der Kontaktmitte +0,7 % (Tiefe b und 2b), angepasste Kontaktbreite −0,5 %, über die Breite
  gemittelter Druck in der Mitte −2 % – unabhängig von der Auflösung (300/400).
* **σvM,max +10 % ist ein Geometrieeffekt** (PK3, v5.1.0: im Fall K4 behoben, Block seitdem 120 × 60 mm = 30·b, +3,5 %; Präzise-Rechnung bestätigt dieselbe Ursache, Doku 33 „PK3“): Hertz setzt einen Halbraum voraus, der Block war 10·b tief. Der Unterschied
  zeigt sich als über die ganze Tiefe konstanter σxx-Versatz (≈ 0,07·p₀). Doppelter Block (80 × 40 mm) → Versatz und
  Abweichung halbiert (+9,4 → +4,8 %), σzz unverändert +0,1 %. Kein Rechenfehler.
* **p₀ (Messgröße) +6…+10 % ist Streuung:** gemessen wird das Maximum der geglätteten Punktwerte; diese streuen im Zentrum
  um ±6 %. Ursache ist die Überbestimmung der Punkt-Kopplung (Abtastung alle 0,5 Voxel ≈ 4 Punkte je Voxelfläche bei ~1
  Knoten je Fläche) – der rohe Druck bildet ein Schachbrett (Spitzen bis +870 %). Das Ergebnis hängt außerdem davon ab,
  welche Seite Kontaktseite ist (Block als Slave: Profilmitte +9,5 % statt −2 %).
* **Konvergenzgrenze:** bei 11 Voxeln über die halbe Kontaktbreite (K4, Auflösung 225) läuft die Augmented-Lagrange-
  Iteration in einen Grenzzyklus und endet nach 60 Iterationen mit falscher Kontaktkraft (21 533 statt 18 125 N). Das
  Programm meldet das korrekt („Kontaktiteration nicht vollständig konvergiert“). Gröbere Abtastung (1 Punkt je
  Voxelfläche) behebt den Zyklus, verschlechtert aber den Spitzendruck in K3 (+5,05 %, Toleranz 5 %) – nicht übernommen.
  Dämpfung und Hysterese des Kontaktstatus „konvergieren“ mit falschen Kräften – verworfen, weil sie den Fehler verdecken.
* **Empfehlung:** Kopplung je Slave-Knoten (Mortar-artig) statt je Abtastpunkt; behebt Überbestimmung, Streuung und den
  Zyklus an der Wurzel. Dazu die Konvergenzprüfung um das Gleichgewicht der Kontaktkräfte ergänzen. Aufwand M–L (Zeilen
  mit variabler Knotenzahl in den GPU-Kerneln). → **Umgesetzt in v3.7.0 (§ 13)**, ohne variable Zeilen.

## 13. Kopplung je Knoten (v3.7.0)

**Idee.** Bis v3.6 hatte jeder Integrationspunkt (Abstand 0,5 Voxel, ≈ 4 je Voxelfläche) eigene Kontaktzeilen, obwohl
je Voxelfläche nur etwa ein Knoten die Bewegung trägt. Diese Überbestimmung erzeugte das Schachbrett im rohen Druck, die
±6 % Streuung im geglätteten Druck und den Grenzzyklus bei schmalen Zonen (§ 12). Ab v3.7.0 gibt es **eine Kopplung je
Knoten der Kontaktfläche** – so viele Zeilen wie Freiheitsgrade, nicht mehr.

**Umsetzung** (`contact._node_groups`, `ContactModel.__init__`):
1. Jeder Integrationspunkt verteilt seine Fläche mit **bilinearen Gewichten** auf die 4 Knoten eines Gitters in seiner
   Kontaktebene. Ebene = senkrecht zur Hauptachse der Normale, Gitter = Voxelknoten (Ursprung und Kante vom
   `VoxelFieldMapper`). In Normalenrichtung wird bewusst **nicht** unterschieden: Eine schräge oder gekrümmte Fläche
   läuft durch Voxel; ohne diese Regel bekämen die Knoten über und unter der Fläche je eine fast gleiche Zeile, und die
   Kopplung wäre wieder überbestimmt.
2. Getrennt bleiben: verschiedene Kontaktdefinitionen und Flächen mit anderer Hauptachse oder anderem Vorzeichen der
   Normale (Ober-/Unterseite einer dünnen Wand, Flächen an Kanten).
3. Je Knoten ein **Kopplungspunkt**: Fläche A = Σ w·a, Normale, Spalt g0 und Lage = flächengewichtete Mittel.
4. Der Kopplungspunkt liegt **in der Ebene genau auf dem Knoten**; nur die Höhe in Normalenrichtung kommt aus dem Mittel.
   Der Masterpunkt wird um denselben Betrag verschoben. So wirkt die Zeile nur auf die Knotensäule – eine konzentrierte
   Kopplung wie beim Dual-Mortar-Verfahren. Erster Versuch ohne diesen Schritt: Der Punkt eines Randknotens lag im
   Mittel der Punkte 0,375 Voxel innen, die Zeile gab nur 62,5 % ihrer Kraft an den Randknoten. Ergebnis: K3 Randdruck
   +66 %, Ecken +138 % (p_max 190,6 statt 100 MPa), K4 p₀ +95 % (Rand der Symmetrieebene).
5. Zeilen, Steifigkeit k = α·E·A/h, Augmented Lagrange, Reibung und Multigrid sind unverändert und arbeiten jetzt auf
   den Kopplungspunkten. Das 16-Knoten-Zeilenformat bleibt, `solver.py` und die GPU-Kernel brauchen keine Änderung.
6. Ergebnisse: Normaldruck und Schub je Knoten = Kraft/A, mit denselben bilinearen Gewichten an die
   Integrationspunkte zurück (`_to_points`). Damit ist Σ Druck·Fläche exakt die Normalkraft. „Roh“ ist derselbe
   Wert (keine Glättung mehr). Spalt interpoliert, Status vom Knoten mit dem größten Gewicht. Kräfte in `summary()`
   aus den Kopplungskräften.
7. Kopplungspunkte außerhalb des Suchbereichs von `locate` (grobe Voxel, kleine Bauteile – Bolzen in
   `test_saveload_gui` mit 1,8-mm-Voxeln: 9 von 217): Voxel des Integrationspunkts mit dem größten Gewicht für diesen
   Knoten, lokale Koordinaten des Knotens auf [0, 1] begrenzt. Vorher brach die Rechnung mit „Kopplungspunkte ohne
   Voxel“ ab.

**Verworfen beim rohen Druck:** (a) Wert des Knotens mit dem größten Gewicht – Σ Druck·Fläche weicht ab (Test 10 005,65
statt 10 000 N); (b) Knotenkraft / Fläche der Punkte mit diesem stärksten Knoten – Kraftsumme exakt, aber die Punkte
liegen nicht auf einem Raster, die zugeordnete Fläche schwankt 0,77…1,15 der Knotenfläche → im gleichmäßigen Fall
Scheinspitzen +28 % (128 statt 101 MPa). Beides wäre „roh“, aber nicht ehrlich.

**Ergebnisse** (Einzelläufe vor der Suite, Auswerteskript wie § 12):

| Fall | v3.6 (je Punkt) | v3.7.0 (je Knoten) |
|---|---|---|
| K3 Blöcke, p_max (Soll 100 MPa) | 101,19 | 101,19 |
| K3 Kontaktiterationen | 2 | 2 |
| K4 / 225 (b = 11 Voxel): Konvergenz | **Grenzzyklus**, 60 It., Kraft 21 533 statt 18 125 N | **8 It.**, Kraft exakt |
| K4 / 225: p₀ max (geglättet bzw. interpoliert / roh) | – | +4,3 % / +5,6 % |
| K4 / 300: Kontaktiterationen | 20 | **8** |
| K4 / 300: p₀ max / roh | +6,6 % / bis +870 % | **+2,4 % / +3,6 %** |
| K4 / 400: p₀ max / roh | +6…+10 % / bis +870 % | **+4,5 % / +6,2 %** |
| K4: Druckprofil Mitte (225/300/400) | −2 % | −0,6 / +0,8 / +0,2 % |
| K4: angepasste Breite b | −0,5 % | 0,0 / −0,5 / −0,5 % |
| K4: σzz unter der Mitte (b, 2b) | +0,7 % | 0,0…+0,8 % |
| K4: σvM,max (Halbraumeffekt, § 12) | +9,8 % | +8,6 / +9,8 / +9,7 % |

Der verbleibende Überschuss des Maximums (+2…+5 %) wurde bis v4.2.10 dem Rand der Symmetrieebene x = 0 zugeschrieben
(halbe Knotenfläche, Einzelknoten). **Nachmessung v4.2.11 (§ 15): falsch** – das Maximum liegt bei 300 Voxeln bei
x = 0,1 mm (x = 0: +1,5 %), längs der Achse gleichmäßig; Ursache ist eine Welle im Druckprofil aus den Randzellen. Die Ergebnisse der vollen Suite stehen in [30](30_validierung_tests.md) bzw. `validation/REPORT.md`.

**Volle Suite** (v3.7.0-kontakt, drei Läufe, alle im Validierungsprotokoll):
1. 270/274 – Reibung Haften Zweierzyklus, Kraftsumme roh 0,06 %, `test_saveload_gui` abgebrochen (nur 1 von 36
   Prüfungen; zählte damals nur als „weniger Messgrößen“, seit v3.7.0 als Fehlschlag);
2. 273/274 – nach α_fric_N = 3 und rohem Druck = Knotendruck; `test_saveload_gui` weiter abgebrochen;
3. **308/309** (nur H3, wie v3.7.0) nach dem Ausweichen für Kopplungspunkte außerhalb. Gegen v3.7.0 (ae3d515) je Messgröße:
   besser K4 p₀ (+6,61 → +2,36 %) und σvM an der Oberfläche (+2,03 → +0,71 %), **keine schlechter** (> 0,5 Prozentpunkte),
   alle übrigen innerhalb 0,05 Punkte gleich. K4 35 → 22 s (443 → 195 PCG-Iterationen), K5 12,7 → 14,9 s.

**Test:** `tests/test_kontakt_knoten.py` (CPU, ohne Solver): Gewichte summieren sich zu 1, Fläche bleibt erhalten,
Knotenflächen innen/Rand/Ecke = h², h²/2, h²/4, gekrümmte Fläche über 3 Voxelschichten ohne doppelte Orte, dünne Wand
und zwei Kontaktdefinitionen getrennt.

## 14. Spannungen an der Kontaktfläche – Treppenstufen behoben (v3.7.1)

**Befund** (Nutzerbild K4, Hauptspannung S1): ein Streifen S1 ≈ 0 entlang der Kontaktlinie im Block und Stufen im
Zylinder, die den Voxelschichten folgen. Gemessen an der Oberfläche (300 Voxel, b/h = 15):

| x (mm) | Hertz σzz = −p | Block σzz bis v3.7.0 | Zylinder σzz bis v3.7.0 |
|---|---|---|---|
| 0,0 | −5769 | **0** | −5843 |
| 1,0 | −4996 | **0** | −5312 |
| 1,5 | −3816 | **1** | **−32** |

**Ursache:** nicht der Kontakt (Kraft exakt, p_max +2,4 %, Breite 2,0 mm), sondern die Randbedingung der
Spannungsrückgewinnung (`_surface_conditions`, [21](21_solver.md)). Kontaktflächen wurden nur nach dem *unverformten*
Abstand der Dreiecksmitte zum anderen Bauteil (< 0,5 Voxel) ausgelassen, alles andere galt als frei (σ·n = 0):
1. Die ebene Blockoberseite besteht aus 2 großen CAD-Dreiecken, deren Mitten weit vom Zylinder liegen → die ganze
   Oberseite „frei“, auch in der Kontaktzone → σzz = 0 statt −p, S1 = 0 statt −2νp.
2. Am Zylinder ist der unverformte Spalt ab x ≈ 1,3 mm größer als 0,5 Voxel, der Kontakt reicht aber bis b = 2 mm → dort
   „frei“; wo genau der Wechsel liegt, bestimmen die Voxelschichten → Treppenstufen.

**Lösung:** Kontaktflächen nach dem **Zustand der Kontaktlösung** (`WarpSolver._contact_surface_points`, Ende von
`_surface_conditions`): Für jeden Randknoten wird der nächste Kontaktpunkt des eigenen Bauteils gesucht (Slave x_s mit
Außennormale −n, Master x_m mit n; KD-Baum). Liegt er höchstens 0,5 Voxel weiter weg als die sonst gefundene Oberfläche
(Suchradius 1,5 Voxel), gilt seine Bedingung:
- geschlossen und ohne Schub (reibungsfrei, ohne Abheben): σ·n = −p·n, p = Kontaktdruck (Mittel der 4 nächsten Punkte,
  Gewicht 1/Abstand);
- offen: freie Fläche (σ·n = 0);
- geschlossen mit unbekanntem Schub (Verbund, Reibung): keine Bedingung (wie bisher ausgelassen).

Verworfen: alle CAD-Dreiecke auf ≤ 1 Voxel unterteilen und je Dreieck einteilen – gleiches Ergebnis, aber die
Randschicht dauerte bei K4 91 s statt 0,5 s.

**Ergebnis** (K4, 300 Voxel): σzz an beiden Oberflächen −p auf ±3 % von p₀ (x = 0: Block −5851, Zylinder −5858 gegen
−5769), S1 = −2νp auf ±4 % von p₀, Randschicht 0,6 s. Bilder vorher/nachher: `dokumentation/bilder/k4/`
(`tests/k4_bilder.py AUSGABE PRÄFIX [AUFLÖSUNG]` erzeugt S1, σzz, Von Mises und das Profil gegen Hertz).
Test: `tests/test_kontakt_oberflaeche.py` (σzz und S1 an Block und Zylinder bei x = 0…1,5 mm, ±5 % p₀; bis v3.7.0:
alle 4 Prüfungen rot).

![K4 S1 vorher](bilder/k4/vorher_S1.png)
![K4 S1 nachher](bilder/k4/nachher_S1.png)
![K4 Profil nachher](bilder/k4/nachher_profil.png)

## 15. Gleichgewicht der Kontaktkräfte, Gleiten, Verbund, Spitzendruck (v4.2.11, Paket G3)

Einzelmessungen und verworfene Versuche: [33](33_entscheidungen_messwerte.md) Paket G3.

**Gleichgewichtsprüfung** (`WarpSolver.solve`, Kontaktschleife). Nach jeder linearen Lösung wirkt in u je Zeile die Kraft
λ_u = coef − k_eff·s (Rechte Seite + Feder dieser Lösung; K u = f + F(λ_u) gilt bis auf die PCG-Toleranz exakt). Der
Augmented-Lagrange-Schritt liefert danach die ausgegebenen Kräfte λ (p ≥ 0, Coulomb). Gleichgewichtsmaß =
‖F(λ) − F(λ_u)‖ / ‖F(λ)‖ der Knotenkräfte, normal und tangential getrennt (F(λ) mit den Zeilenrichtungen nach dem
Schritt, F(λ_u) mit denen der Lösung). Konvergenz verlangt zusätzlich Gleichgewicht ≤ 1e-3 (Reibung 5e-3). Es
erfasst Statuswechsel, die die Kräfte ändern, und die Reibprojektion; eine eigene Bedingung für die Zahl der
Statuswechsel gibt es bewusst nicht (Punkte an Kanten mit p ≈ 0 wechseln endlos, ohne die Lösung zu ändern). Ohne
Konvergenz: Konsole und Meldung im GUI nennen die Abweichung in %, Ergebnis `contact["equilibrium"]`.

**Befund K5 (Gleiten, Verschiebung vorgegeben):** bis v4.2.10 „konvergiert“ nach 38 Iterationen (Knotenkraftänderung
4,8e-3), die Lösung übertrug aber **7992 N** Reibkraft statt μN = 2000 N (Lagerreaktion des festen Lagers); ausgegeben
und geprüft wurde λ = μF_n = 1997 N (per Konstruktion richtig). Ursache: die Restfeder gleitender Punkte in
Gleitrichtung `SLIP_PROX` = 5 % k – über alle Punkte viel steifer als das Bauteil, die Gleitlage kroch nur ~1 % je
Iteration. **`SLIP_PROX` = 1e-3:** K5 17 Iterationen, Lagerreaktion 2007 N (+0,37 %), p_max 165 → 117 MPa (das
falsche Kippmoment der zu großen Reibkraft fällt weg); `test_contact` Haften 1979 N / 15 It. → 2001 N / 6 It.
1e-4 (K5 8 It., 2004 N) gleich gut, aber näher an der Singularität – nicht gewählt. Neue Messgröße K5 „Reibkraft aus
der Lagerreaktion“ (`reaction_force`, Toleranz 2 %): alter Stand +300 % rot, neu +0,37 %.

**Ausgegebene Kräfte und Verschiebung (Zweitprüfung 18.10.):** Nach dem letzten Schritt ohne Konvergenz werden λ und k
noch aktualisiert; die ausgegebenen Kräfte passen dann nur bis auf das Gleichgewichtsmaß zur Verschiebung und den
Spannungen (alter K5-Stand nach 150 Iterationen: 43 %, Resultierende 2000 statt 3485 N). Bei Konvergenz ≤ 0,1 %
(Reibung 0,5 %). Ausgegeben werden weiter die Kräfte nach dem Schritt (sie erfüllen die Kontaktbedingungen), mit der
Abweichung in der Warnung.

**Verbund mit Augmented Lagrange (statt Penalty):** trotz Kopplung je Knoten verworfen – T08 60 Iterationen ohne
Konvergenz (Versatz bleibt bei 4,6e-5 mm, Toleranz 2,1e-5), 311 statt 37 s; T10 216 statt 24 s; Spannungen und
Schraubenkraft gleich (≤ 0,01 %). Penalty-Versatz T08 5,6e-5 mm, T10 8,8e-4 mm.

**Außenorientierung der Lagerflächen** (`_support_reaction_stresses`, ohne Probe seit v4.2.0): Stichprobe von 12 über
die Fläche verteilten Dreiecken (`_checked_outward`, beidseitige Innen/Außen-Probe wie `_surface_triangles`); zeigt
eines eindeutig ins Material → Hinweis „Flächenorientierung korrigiert“ und Probe für alle Dreiecke. Test
`test_lagerreaktion` (Lagerfläche mit umgedrehter Triangulierung): Spannungen gleich (0,0001 MPa); ohne Stichprobe
160 MPa falsch bei σxx,max 197 MPa.

## 16. Welle im Kontaktdruck durch die Randzellen (v4.2.11, Paket G3)

**Befund** (K4, 300 Voxel, Mittel je x-Band gegen Hertz): Das Druckprofil quer zur Kontaktlinie war gewellt –
+0,8 / +2,0 / 0,0 / +0,7 / +2,8 / −0,2 / **−3,8** / −2,3 / −0,9 % bei x = 0 … 1,0 mm (Wellenlänge ~1 mm, wandert mit
der Auflösung). Längs der Zylinderachse gleichmäßig; das Maximum p₀ (+2,36 %) war der Gipfel dieser Welle bei
x = 0,1 mm, nicht der Rand der Symmetrieebene. Bild: `bilder/k4/druckwelle_cutcells.png`.

**Ursache:** die Steifigkeit der Randzellen aus 27 Gauß-Punkten mit Ja/Nein-Probe. Die Zylinderfläche läuft schräg
durch die unterste Voxelschicht; kreuzt sie eine Punktebene (z. B. die unterste bei 0,015 mm über dem Zellboden, also
bei x ≈ 0,77 mm), fällt eine ganze Punktreihe weg, die Zelle wird an der Kontaktfläche sprunghaft weicher und der
Druck darüber fällt. Gegenproben: ohne Cut-Cells keine Welle (dafür Treppengeometrie, +4,6 % am Rand); 10× feinere
Kontakt-Tessellierung ändert die Welle nicht (p₀ +2,36 → +1,86 %).

![Druckwelle K4](bilder/k4/druckwelle_cutcells.png)

**Lösung (übernommen, gilt für alle Randzellen):** Füllanteil je Gauß-Punkt statt 0/1 – Anteil des Teilquaders, den
der Punkt vertritt (Gewichte 5/9, 8/9, 5/9), auf der Materialseite der Fläche; Ebene durch den nächsten Flächenpunkt,
linear über `CUT_RAMP` = 0,5 × halbe Ausdehnung des Quaders entlang der Normalen, gerundet auf Viertel
(`CUT_LEVELS` = 4) (`compute_cut_cell_matrices`, `signed_distance_kernel`). Flächen genau auf einer Zellgrenze bleiben
exakt voll/leer. Vorspannlast der Schrauben und Schwerkraft mit denselben Anteilen. K4: Bandmittel bei
x = 0,25 … 0,875 mm −0,3 … −0,1 % (vorher −3,8 … +2,8 %), p₀ +2,36 → +2,19 %; der Gipfel +1,9 % bei x = 0,125 mm
(zweite Knotenreihe) bleibt – er ist auch ohne Cut-Cells da (+1,3 %). Auswirkung auf alle Fälle: [33](33_entscheidungen_messwerte.md)
Paket G3.

## 17. Gleiten über der Rutschgrenze: semi-glattes Newton-Verfahren (v5.1.0, Paket GL1)

Einzelmessungen und verworfene Versuche: [33](33_entscheidungen_messwerte.md) Paket GL1.

**Befund.** Überlappstoß mit Schraube ([48](48_lastschritte.md) § 2.2, Messfall `tests/messung_lastschritte.py --teil quer`),
Lastschritt 2 bei F_Q = 1,1·μF_V: ab Iteration ~24 gleiten alle 2 204 geschlossenen Kopplungspunkte, kein Statuswechsel,
die Normalkräfte ändern sich nicht mehr (Anteil μ·ΔF_n an der Abweichung ≤ 1e-5) – trotzdem fällt das Gleichgewichtsmaß
nur um ~2 % je Runde (5,8e-2 → 2,4e-2 in 36 Runden, 130 Iterationen). Die ganze Abweichung sitzt in den Gleitzeilen in
Gleitrichtung: dort wirkt im linearen Teilproblem die Restfeder `SLIP_PROX`·k gegen jede Änderung des Schlupfs. Über alle
Punkte (k ≈ 1,05·10⁶ N/mm je Punkt, 1e-3) sind das ~2,3·10⁶ N/mm, die Schraube, die den Rest über Biegung trägt, hat
~4·10⁴ N/mm – die Gleitlage bewegt sich je Runde nur um k_Schraube/(k_Schraube + Σk') ≈ 2 % des fehlenden Wegs. Das ist
derselbe Mechanismus wie bei K5 bis v4.2.10 (§ 15), nur mit einer weicheren Haltestruktur.

**Verfahren.** Die Reibung ist eine Projektion der Prüfkraft T = −k_t·S auf den Coulomb-Kegel. Ihre verallgemeinerte
Ableitung (semi-glattes Newton-Verfahren) ist beim Haften k_t·I, beim Gleiten k_t·μF_n/|T|·(I − t₁t₁ᵀ): senkrecht zur
Gleitrichtung die schon vorhandene Tangente, **in Gleitrichtung 0**. Die Restfeder ist also kein Teil des Verfahrens,
sondern nur ein Schutz gegen eine exakt singuläre Matrix (ein Bauteil, das in einer Runde ganz gleitet und sonst nicht
gehalten ist). Neu `SLIP_PROX` = 1e-6 (Ergebnisse gleich wie 0, siehe Tabelle). Haften/Gleiten wird weiter aus der
Prüfkraft bestimmt (aktive Menge), die Richtungsumkehr über Haften (L2a) bleibt nötig (ohne: LS6 150 Iterationen,
Gleichgewicht 193 %). Der unsymmetrische Anteil der Ableitung (Reibkraft folgt der Normalkraft in derselben Lösung,
μ·k_n·t₁·nᵀ) bleibt weg – er trägt hier ≤ 1e-5 bei, und der PCG braucht eine symmetrische Matrix.

| Messfall (250 944 Voxel) | vorher (`SLIP_PROX` = 1e-3) | 1e-5 | **1e-6 (übernommen)** | 0 |
|---|---|---|---|---|
| 1,1·μF_V: Iterationen Schritt 2 / Zeit | 121 / 132,9 s | 12 / 26,4 s | **12 / 24,6 s** | 12 / 25,3 s |
| 1,1·μF_V: Reibkraft (μF_K = 1 980,9 N) / Schlupf | 1 977,3 N / 6,225 µm | 1 977,6 N / 6,464 µm | **1 977,6 N / 6,544 µm** | 1 977,7 N / 6,544 µm |
| 1,5·μF_V: Iterationen / Gleichgewicht | **150, nicht konvergiert** / 1,5 % | 10 / 4,8e-3 | **10 / 5,3e-4** | 10 / 6,2e-4 |
| 1,5·μF_V: Reibkraft (μF_K = 1 974,7 N) / Schlupf | 1 974,2 N / 23,90 µm | 1 974,2 N / 24,57 µm | **1 974,3 N / 24,89 µm** | 1 974,3 N / 24,89 µm |

Die Reibkraft ändert sich um ≤ 0,02 % (Ziel ±0,5 %); der Schlupf war vorher um 4 % zu klein (die Iteration brach beim
Kraftkriterium ab, bevor die Gleitlage angekommen war). Lastschritte: LS5 Schritt 2 150 (0,66 %) → 11 Iterationen,
LS6 34 → 21, LS8 F_Q = 1 300 N nicht konvergiert → 11; K5 Reibkraft aus der Lagerreaktion +0,37 → −0,003 %, LS4
Reibkraft −0,83 → −0,41 %. Test: `test_lastschritte` „GL1“ (1,5·μF_V ≤ 30 Iterationen, Reibkraft μF_K ±0,5 %).

**Status „gleitet“ aus den Kräften (`point_results`).** Bis v5.0.0 kam der Status aus dem Merker der Iteration. Am Rand
der Druckzone tragen Kopplungspunkte nur F_n/F_n,max ≈ 4·10⁻⁵ … 3·10⁻³; ihre Haftgrenze μF_n (z. B. 1 mN) ist kleiner als
k_t mal das Rauschen der Lösung im Schlupf (~10⁻⁹ mm) – ob sie gleiten, war Zufall (LS3: Schritt 2 ohne Last 44,2 → 26,6 mm²
bei gleichen Kräften ≤ 1e-8, 75 Punkte gewechselt, alle mit F_n/F_n,max < 3·10⁻³). Neu: **gleitet, wenn die Haftreserve
μF_n − |F_t| ≤ `GLEIT_RESERVE` (1e-3) × größte Reibgrenze eines Punkts derselben Kontaktdefinition**. Damit zählen Punkte
ohne nennenswerte Haftreserve als gleitend, unabhängig vom Weg der Iteration (LS3 50,77 / 50,77 mm²). Die Halteregel
`GLEIT_HALTEN` aus L2a (am Schrittende gleitende Punkte gleiten weiter) bringt danach nichts mehr (Iterationen, u, Kräfte
gleich) und ist entfernt.

## 18. Kontakt im Präzisionsmodus (v5.1.0, Paket PR6)

Im Präzisionsmodus (Tet10, CalculiX; Doku [51](51_praezisionsrechnung.md) § 10) gelten dieselben Kontaktdefinitionen
(`contacts`: Bauteilpaar, Art, μ, Suchabstand, „Berührung bis“), gerechnet wird aber **Fläche zu Fläche mit großem
Gleiten und Abheben** und in echten Lastschritten (Newton je Inkrement, Haften/Gleiten mit Geschichte):

| Art | Schnellmodus (dieses Dokument) | Präzisionsmodus |
|---|---|---|
| Verbund | Penalty-Zeilen je Kopplungspunkt | gemeinsames Netz der Fuge (kein Kontakt, keine Karte) |
| ohne Abheben | Penalty, Normalzeile | `PRESSURE-OVERCLOSURE=TIED`, Schub sehr weich (K·10⁻⁵) |
| reibungsfrei | Augmented Lagrange | Penalty `LINEAR`, K = 10·E_min/h_Nebenseite, Abheben |
| Reibung μ | ALM normal, Penalty tangential, kleines Gleiten | wie reibungsfrei + `*FRICTION` μ, λ = K/10, großes Gleiten |

Kontaktflächen: alle Dreiecke der Kandidatenflächen (OCP-Abstand ≤ Suchabstand), die einem Dreieck der Gegenseite
zugewandt im Suchabstand gegenüberliegen; **Nebenseite = feineres Netz** (bei gleicher Netzweite die kleinere Fläche,
dann die stärker gekrümmte – wie § 3). Für großes Gleiten (Schnapphaken) muss der Suchabstand den Gleitweg abdecken.
Ergebnisse: Kontaktdruck, Reibschub, Spalt, Schlupf, **Status offen/haftet/gleitet** je Knoten und Kräfte je Paar
(`contact_summary` wie im Schnellmodus). Hertz (K4-Geometrie) im Präzisionsmodus: Doku 51 § 10.6.

**Kontaktflächen und starrer Körper (v5.2.0, UA6, Doku 51 § 10.10):** Kontakt anlegen „erst Körper A, dann Körper B“
(Flächen wählen, dann „Kontakt anlegen“); die gewählten Flächen sind die Kontaktflächen (Projekt `faces_a`/`faces_b`),
im Eigenschaftsfeld farbig angezeigt und änderbar; ohne Wahl schlägt das Programm die einander zugewandten Flächen im
Suchabstand vor. Im Schnellmodus wirkt die Wahl ab KS3 (v5.2.0) für Kontakte reibungsfrei/Reibung ebenfalls (§ 19, `kontakte_mit_flaechen`), sonst sucht er die Kontaktzone selbst (§ 3).
Ab KT2 (v5.3.46) gilt die Wahl in **allen** Kontaktarten, auch Verbund und „ohne Abheben“, in Rapid und Exact (Abschnitt „Gewählte
Kontaktflächen in allen Kontaktarten“ am Ende).
Werkstoff „starr“: im Schnellmodus E × 1000 (`solver.STARR_FAKTOR`, K4 6/6, schneller), im Präzisionsmodus `*RIGID BODY`.

## 19. Großes Gleiten im Schnellmodus (v5.2.0, Paket KS3)

Messungen, verworfene Versuche und Vorgeschichte: [33](33_entscheidungen_messwerte.md) „KS1“, „KS2“, „KS3“; Plan 42 „KS“.

**Vorher (KS2).** Kontaktpaare und Gegenpunkte wurden einmal am Anfang bestimmt; jeder Kopplungspunkt blieb an seinem
Materialpunkt der Gegenseite (Spalt `g = g0 + n·(u_s − u_m)`, feste Normale). Schnapphaken P18 im Schnellmodus: mit
großem Suchabstand Aufschaukeln bis NaN (Reibung) bzw. Mitschleppen des Hakens (reibungsfrei), mit kleinem Suchabstand
Gleiten auf der unendlich verlängerten Schräge. Die Voxelstufen spielen keine Rolle (KS1: Kontakt schräg im Gitter exakt).

**Wann.** Der Solver bestimmt den größten Weg der Kontaktpartner ZUEINANDER aus den Wegvorgaben (`_gleitweg_kontakt`:
je Bauteil die größte Verschiebungsvorgabe als Vektor × größter Schrittfaktor, „normal“ über die Flächennormale;
Differenz der beiden Partner). Über `GROSS_SCHWELLE` = 0,5 Voxel ist großes Gleiten für die Kontakte reibungsfrei/Reibung
an (`ContactModel(..., gleitweg=)`), sonst bleibt alles wie bisher. Eine gemeinsame Starrkörperverschiebung beider
Partner zählt nicht (test_contact „Verschoben 50 mm“). Nur Kraftvorgaben (kein Weg) werden nicht erkannt – dafür die Kontakt-Option „großes Gleiten möglich“ (§ 19.9).

**Kontaktpunkte.** Die Kontaktseite nimmt ALLE Punkte, die auf dem Weg berühren können (Zuschnitt um Suchabstand +
Gleitweg), offene mit großem Anfangsspalt. Gruppierung je Knoten mit der Normale der Kontaktseite. Der Gegenpunkt wird je
**Kopplungspunkt** gesucht (`_paare`), und zwar vom Flächenpunkt aus (Kopplungspunkt − Versatz in der Ebene,
`c_versatz`): der Kopplungspunkt liegt auf dem Gitterknoten und bei schräger Fläche bis ≈ 0,5·h·tan(Neigung) neben der
Fläche (ohne diese Korrektur Spalte −0,15 … +0,16 mm, 22 statt 552 tragende Punkte, KS3 Nr. 2). Gepaart: Spalt ≤
Suchabstand, Flächen zugewandt, Gegenpunkt höchstens 45° neben der eigenen Normale (`RICHTUNG_COS`).

**Kontaktrichtung (Hinweis des Nutzers).** Von der jeweils EBENEN Seite: liegt der Punkt der Kontaktseite auf ebener
Fläche, ihre Außennormale; liegt er an einer scharfen konvexen Kante (Knick > 30°) oder einer Rundung mit Radius < 3 Voxel
(`_konvexe_kanten`, `KANTE_WINKEL`, `KANTE_RADIUS`, ≤ 1 Voxel entfernt), die glatte Normale der Gegenseite
(`_eckennormalen`: Mittel der Nachbardreiecke unter 30°, gleich gewichtet, baryzentrisch interpoliert). So ist die
Richtung bei „Kante auf Fläche“ eindeutig, gleich welches Bauteil Kontaktseite ist (P18: Rundung r = 0,2 mm des
Gegenstücks auf der Schräge).

**Teilschritte.** Jeder Lastschritt wird in `n = ⌈Weg / (GROSS_TEILWEG · h)⌉` Teilschritte geteilt (1 Voxel, höchstens
400; Last und Weg linear vom Ende des Vorschritts). Vor jedem Teilschritt (außer dem allerersten) `neu_paaren(u)`:
Gegenfläche verformen (Punkte + u, `wp.Mesh.refit`), Gegenpunkt je Kopplungspunkt auf der verformten Fläche (Dreieck,
Lage → derselbe Materialpunkt in der Referenzlage), Zeilen neu (Gegenseite, Richtungen, Gewichte), Linearisierung an der
aktuellen Lage (`g0 = Spalt(u) − w_neuᵀu`), Operator und Multigrid neu (`set_contact`, `update_contact`). **Sprung im
Teilschritt:** bewegt sich eine Kontaktstelle in einer Lösung um mehr als 1 Voxel gegenüber der letzten Paarung (Abschnappen:
der Arm federt in einer Lösung 0,75 mm zurück), werden die Gegenpunkte sofort neu gesucht und der Teilschritt weiter
gerechnet (höchstens 10-mal). Gemessen wird die Relativbewegung der Partner (`ContactModel.relativ`), Schwelle
`GROSS_SPRUNG` = 3 Voxel (mit 1 Voxel und mit absoluten Verschiebungen schlug sie schon beim regulären Gleiten an).

**Weicher Kontakt und weiche Reibung (Idee des Nutzers: „minimales Abheben zulassen“).** Normal statt hart offen/
geschlossen: `F(g) = k·δ·ln(1 + e^(−g/δ))`, δ = `WEICH_BREITE`·h = 0,05 Voxel (Tangente −F'(g), kein Umschalten; die
Eindringung gehört zum Gesetz und zählt nicht zum Konvergenzkriterium). Der Spalt unter der Zeilenkraft F ist
≈ δ·ln(k·δ/F) – der Ausläufer trägt auch bei positivem Spalt; daher Paarung bis Suchabstand + 10·δ. Zielkonflikt
(Doku 33 „KS3“ Nr. 18–21): 0,1 Voxel ruhig, aber +10 % Kraft am Schnapphaken und Stahlblock 0,38 mm „schwebend“;
0,02 Voxel genau, Schnapphaken flackert wieder; ein Übergang ohne Ausläufer verlor den Kontakt. 0,05 als Kompromiss. Reibung statt Haften/Gleiten-Projektion:
`T = −μ·F_n·S/√(|S|² + ε²)`, ε = `GLEIT_BREITE`·h = 0,01 Voxel, S = Schlupf zum Anker; Tangente in Schlupfrichtung
μF_n·ε²/ρ³, quer μF_n/ρ (je höchstens die Penalty-Feder), Tangentialrichtungen drehen mit dem Schlupf. Anker beim Neusuchen:
der Schlupf, der die Kraft der letzten Lösung wieder ergibt (`|e| = ε·q/√(1 − q²)`, q = |T|/μF_n ≤ 0,999) – der Gleitweg
selbst steckt im neuen Gegenpunkt. Beides nur für Kontakte mit großem Gleiten; ohne bleibt Augmented Lagrange mit
Coulomb-Projektion (unverändert). Die harte Coulomb-Projektion schaukelte am Schnapphaken (150 Iterationen je Teilschritt),
die Sekanten-Form der weichen Reibung konvergierte zu langsam (KS3 Nr. 10/11).

**Gewählte Kontaktflächen.** Ein Kontakt (ab KT2 jeder Art) mit `faces_a`/`faces_b` (UA6, „Kontakt anlegen“ mit gewählten
Flächen) rechnet nur dort: `kontakte_mit_flaechen(contacts, cad_parts)` gibt die fein vernetzten Flächen (Kopien,
Toleranzen wie `fine_part_mesh`) als `_netz_a`/`_netz_b` mit; Vorzeichen über die Dreiecksnormale (offenes Netz). Ohne
Wahl automatische Suche (wie bisher). Prüfsumme des Zwischenspeichers über `kontakte_signatur`. Aufruf in
`main.on_solve` (UA5).

**Ergebnisse.** Zustand je Lastschritt wie bisher (zusätzlich `c_n` im Zustand); `results["contact"]["grosses_gleiten"]`.
Die Teilschritte stehen als Stellungen im Ergebnis (§ 19.8). Der Zwischenspeicher der Lastschritte über
Lastfälle (L2b) ist bei großem Gleiten aus.

**Prüfung.** `tests/test_grosses_gleiten.py` (16 Prüfungen: 25° schräges Gitter, 8 Voxel Gleitweg, gewählte Flächen,
Haften über große Verschiebung, Reibkraft ±1 %); P18 (Messung `tests/messung_p18_schnell.py`, Doku 33 „KS3“): Schräge
W/P 0,878 (Soll 0,879), Coulomb 0,200, Rastfläche W/P 0,196 (0,200), P 3,266 N (3,219 N, +1,5 %), eingerastet u_z 0,000;
106 s statt 38–58 min (Präzise). Projekt des Nutzers reibungsfrei (10 Schritte, 72 s): Rastfläche 3,23 N gegen Präzise
3,08–3,10 N (Handrechnung 3,11 N, +4 %), Einrasten bei 4,95 mm wie Präzise.

**Grenzen.** Die Verformung bleibt linear (kleine Dehnungen/Drehungen). Bei Wegvorgabe und kleinen Kontaktkräften trägt
der weiche Kontakt etwas früh (Schnapphaken reibungsfrei +4 %, mit Reibung +1,5 %); einzelne Teilschritte melden
„nicht konvergiert“ (Warnung), die Endwerte stimmen. Selbstkontakt nicht.


### 19.8 Stellungen im Ergebnis (KS6)

Jeder Teilschritt außer dem letzten (= Lastschritt) wird als **Stellung** im Ergebnis des Lastschritts abgelegt
(`ergebnis["stellungen"]`, `src/postprocessing/stellungen.py`): `schritt`, `teil`, `n_teil`, `anteil`, `u` (float32, Knoten × 3, Rahmen des
Lösers), `normalkraft`, `reibkraft`, `konvergiert`, optional `vm` (Von-Mises je Knoten). Gespeichert mit dem Lastschritt (Zwischenspeicher der
Lastschritte, L2b, übernimmt sie mit). Speicher: ≈ 2,0 MB je Stellung bei 170 000 Knoten (Nutzerprojekt 49 Stellungen, 99 MB);
Obergrenze `STELLUNGEN_MAX_BYTES` = 600 MB je Ergebnis, darüber gleichmäßiges Ausdünnen. Spannungen gibt es nur an den Lastschritten.
Option **„Von-Mises in den Stellungen“** (`WarpSolver(stellungen_vm=)`, „auto“ = nur bei einem Lastschritt, „ja“, „nein“): Elementspannung aus u
(`compute_stresses_kernel`), auf die Knoten gemittelt, ungeglättet, ohne Schraubenvorspannung, +0,6 MB je Stellung. Anzeige: Doku 13 „Stellungen“.

**Seit ST1 (v5.3.75):**
* **Kontakt je Stellung (N92).** Jede Stellung trägt `kontakt` (`stellungen.kontakt_kompakt`): für die tragenden Integrationspunkte
  (Druck oder Reibspannung > 1 Pa oder Status geschlossen/gleitet) Index `i`, Druck `p`, Reibspannung `t` (float32), Status `s` (int8)
  und Gegenpunkt `xm` nach der aktuellen Paarung (`punkte_gegenseite`, float32), dazu `n` (Zahl der Integrationspunkte). Offene Punkte
  sind nicht gespeichert (Druck 0, Status offen). Vorher gab es je Stellung nur die Summen Normal-/Reibkraft; Druck und Status wurden
  zwischen den Lastschritten gemischt – am Schnapphaken nach dem Überschnappen (Lastschrittende ohne Kontakt) also nie Kontakt.
  Messung P18-Referenz, 1 Lastschritt, 67 Stellungen (Doku 33 „## ST1 (v5.3.75)“): Stellung 34 Σ Druck × Fläche = 2,8735 N =
  Normalkraft (Abweichung 0,00 %), 2 425 geschlossene Punkte, Druck bis 6,18 MPa; Speicher 34 kB je Stellung (2,26 MB gesamt gegen
  257 MB Verschiebungen, < 1 %), Rechenzeit 10 ms je Stellung (0,67 s bei 110 s). Der Kontaktspalt bleibt zwischen den Lastschritten
  interpoliert. Die Obergrenze `STELLUNGEN_MAX_BYTES` zählt die Kontaktdaten mit.
* **Teilschrittzahl (N87).** `n_teil` jeder Stellung (und `teilschritte[].n_teil`) ist nach dem Lastschritt die endgültige Zahl
  (`StellungsSpeicher.n_teil_setzen`); während der Rechnung änderte sie sich mit jeder Halbierung/Verdopplung (gemessen P18,
  1 Lastschritt: die Stellungen trugen 9 verschiedene Gesamtzahlen zwischen 59 und 115, endgültig 68; 3 Lastschritte, Schritt 3:
  20 → 28 → 44 → 76 → … → endgültig 25 – die vom Nutzer gesehenen „75, dann ca. 32, zum Schluss 25“). Fortschrittsanzeige: „Teilschritt j von n“, bis zur ersten Halbierung im
  Lastschritt; danach „Teilschritt j – 58 % des Lastschritts (Teilschritte verkleinert)“ (Anteil wächst stetig, keine springende Zahl).
* **Spannungen in den Zwischenstellungen (N86).** „auto“ heißt jetzt: ein Lastschritt → ja; mehrere Lastschritte und ein Kontakt mit
  Reibung oder reibungsfrei → das Programm fragt vor der Rechnung einmal („Spannungen auch in den Zwischenstellungen rechnen?
  (dauert länger)“) und setzt die Option auf „Immer“/„Nie“ (im Projekt gespeichert). Gemessene Mehrzeit P18, 3 Lastschritte,
  62 Stellungen: 1,30 s bei 104 s (≈ 1 %, 21 ms je Stellung), Speicher +1,3 MB je Stellung (+79 MB).

### 19.9 Kontakt-Option „großes Gleiten möglich“ (KS6)

Bei reinen Kraftvorgaben erkennt `_gleitweg_kontakt` keinen Weg. Der Kontakt-Schlüssel `gleit_gross` (Kästchen im Kontakt-Dialog, im Projekt
gespeichert) schaltet das große Gleiten trotzdem ein: Zuschnitt der Kandidatenpunkte um den Suchabstand + `GROSS_KRAFT_RESERVE` (30 Voxel),
jeder Lastschritt mit geänderter Last in `GROSS_KRAFT_TEILE` (10) gleiche Lastanteile, Gegenpunkte je Teilschritt neu (Sprünge > 3 Voxel
fängt `GROSS_SPRUNG` ab). Geprüft nur am Haften unter Kraft (Reibkraft 1997,6 N gegen 2000 N, ±1 %); die Werte 10 und 30 sind **nicht** an einem
Fall mit großem Weg validiert. **Grenze:** unter reiner Kraftsteuerung hat das Überschnappen (Durchschlagen) und jede Bewegung ohne
Widerstand keine statische Lösung (Schnapphaken: Gegenstück läuft in x weg, 5,7·10⁷ mm) – dort Wegvorgabe verwenden. Kräfte unter
`KRAFT_NORMAL` = 1e-9 N gelten im Konvergenzmaß als null (ganz offener Kontakt konvergiert jetzt sofort, vorher 150 Iterationen je Teilschritt).

**Startfrage „Zwischenschritte“ (GW2, v5.3.88, Entscheid):** bei jeder Rechnung mit gleitendem Kontakt fragt
das Programm „Zwischenschritte mitrechnen?“. Ja → `main._kontakte_fuer_rechnung` setzt an allen Kontakten reibungsfrei/Reibung
das Kennzeichen `zwischenschritte`; der Löser rechnet großes Gleiten mit dem echten Weg der Partner (Wegvorgaben UND Bewegung am
Fernpunkt: |U0| + |θ|·Abstand von der Achse, `_fernpunkt_wege`), ohne jede Bewegung mit der Reserve von „großes Gleiten möglich“,
und jeden Lastschritt in mindestens `GROSS_KRAFT_TEILE` (10) Teilschritten; die Stellungen lassen sich abspielen. Nein → wie bisher
(Teilschritte nur bei erkanntem großem Gleiten). Auch der Rapid-Vorlauf für Exact rechnet mit Zwischenschritten, wenn „Ja“ gilt
(Kontaktereignisse für Exact). Die Antwort steht im Projekt (`zwischenschritte_rechnen`). `_gleitweg_kontakt` ohne Startfrage
zählt weiter nur Wegvorgaben (bestehende Fernpunkt-Rechnungen unverändert).

**Großes Gleiten an engen, dünnen Geometrien (GW2, Gewinde Tr 16×4):**
- Kopplungspunkt = gewichtetes Mittel seiner Integrationspunkte; an dünnen Formen (Zahnspitze ≈ 5 Voxel) lag es NEBEN der eigenen
  Oberfläche (CAD: in der Spindel) → Gegenpunktsuche fand 1,19 mm „Durchdringung“. Jetzt wird der Punkt bei großem Gleiten auf die
  eigene (geschlossene) Oberfläche gelegt (Suchradius 10 Voxel), `shift` entsprechend.
- Gewählte Kontaktflächen bei großem Gleiten: Gegenfläche = geschlossene Bauteiloberfläche (Vorzeichen über die Windungszahl
  sicher), Gegenpunkte nur auf Dreiecken der gewählten Flächen (Maske `gewaehlt`).
- Am Anfang berührende Punkte (Spalt ≤ 0 nach dem Schließspalt) rechnen HART (das weiche Gesetz trägt schon bei Spalt 0 k·δ·ln 2).
- Das weiche Gesetz „berührt“ schon im Abstand ≈ δ·ln(k·δ/F) ≈ 9·δ (0,12 mm bei δ = 0,05 Voxel) – Flächen mit kleinem Spiel
  (Gewinde 0,1 mm) wurden zusammengedrückt. Übergangsbreite je Zeile: bei 0 < Anfangsspalt < `SPIEL_TEILER`·δ (20) gilt
  δ_Zeile = Anfangsspalt/20; sonst δ (Schnapphaken unverändert; überall kleineres δ verlor dort das Einrasten).
- Stand 21.11.2026 (Doku 33 „## GW2“ Teil 9–14; die frühere Abweichung −10/−18 % ist behoben):
  - **Lagen je Gittersäule** (`_node_groups`, `LAGEN_LUECKE` = 2 Voxel): gleich orientierte Flächen übereinander (Gewindegänge) werden
    nicht mehr zu einem Kopplungspunkt gemittelt.
  - **Flächenpunkt-Verschiebung** in `_flaechenpunkte`: die Kontaktseite wird mit der Verschiebung AM Flächenpunkt verformt (nicht am
    Gitterknoten), Spalt beim Neupaaren stetig fortgeschrieben (`SPALT_TREU`), Projektion auf die eigene Fläche ≤ 1,5 Voxel und nur auf
    gleich ausgerichtete Fläche.
  - **Drehkorrektur der Kontaktkraft** (`w_korr`, `kraft_korrektur`): nach dem Neupaaren wirkt die Kraft in der Richtung der verformten
    Lage, zurückgedreht mit der örtlichen Starrkörperdrehung (Gradient des trilinearen Felds der Voxelzelle, `_drehung_zelle`); der
    Operator behält die Richtung der Ausgangslage (Momentarm-Fehler θ·r·n_r vorher +12 %).
  - Neu gepaarte, fast berührende Punkte (−δ < Spalt < δ): weiches Gesetz um `WEICH_VERSCHIEBUNG`·δ verschoben.
  - **Eindringungskriterium nach Flächenanteil** (`update`): Eindringung × min(k/k_Median, 1) – Splitterpunkte am Rand (k ≈ 10⁻⁵ des
    Medians) hielten die Iteration sonst endlos fest.
  - **Reibung:** Reibgrenze gedämpft, wenn die Normalkraft einer Zeile pendelt (`_reib_fn`), Sekante statt konsistenter Tangente beim
    weichen Reibgesetz; „Gleiten zuerst“ (Reibzeilen starten gleitend ohne Kraft) NUR als Rückfall, wenn der erste Teilschritt mit Haften
    auseinanderläuft (`ReibStartFehler` → `gleiten_zuerst`) – als Standard rutschten nur über Haftreibung gehaltene Teile weg (K6).
  - Ergebnis Spindel (Soll F = 2π·T/P bzw. Reibwinkel φ+ρ′): Rapid A 1 Lastschritt −0,46 %, 10 Teilschritte −1,3 %; B mit Teilschritten
    −0,45 % gegen Exact; μ 0,1: A −1,4 / −0,9 %, B Reibwinkel +0,8 / +0,4 %. Grenzen: Drehung ≈ 0,3 rad (Last ×10) läuft auseinander
    (lineare Kinematik, r·θ²/2); Fernpunkt-Bauteil nur über Kontakt mit Anfangsspiel gehalten wird vor dem Rechnen abgewiesen (Doku 42).

### 19.10 Rechenzeit, Teilschritte und Ereignisse (KS7)

**Rechenzeit.** Nach jeder Kontakt-Iteration mit geänderten Steifigkeiten oder Richtungen führt der Löser die Kontaktzeilen im Multigrid
nach (`set_contact`, `update_contact`: Paare der groben Ebenen, Glätter-Diagonale, λ_max je Ebene über Lanczos, direkte Inverse der gröbsten
Ebene). Die Inverse der gröbsten Ebene (P18: 576 FHG) rechnet NumPy mit höchstens 4 BLAS-Threads (`multigrid._wenige_threads`, Controller
einmal gebaut) – mit allen 16 Threads dauerte sie 0,76 s statt 0,02 s und machte das große Gleiten im Programm dreimal so langsam wie im
Messskript (Doku 33 „KS7“ Nr. 2). Die Lanczos-Schätzung hält ihre Skalare auf der GPU und liest einmal am Ende. Das Multigrid ist nur
Vorkonditionierer; es wird weiterhin nach jeder Änderung nachgeführt (seltener nachführen änderte den Kontaktpfad und war langsamer, Nr. 6).
Die Teilschrittweite bleibt 1 Voxel: 2 Voxel liefen auf der Rastfläche in NaN, größere Schritte ohne Kontakt in Reichweite ergaben sich am
Schnapphaken nie (Abstand nach dem Einrasten 0,2 mm, Doku 33 „KS7“ Nr. 11). Kleine Fälle K3/K5/K6: Rechenphase 1,6–3,2-mal schneller, K4/T08 gleich.

| Fall (wie im Programm) | vorher | nachher |
|---|---|---|
| P18 Schnapphaken, Reibung, 3 Lastschritte | 195,9 s | 57,6 s |
| Projekt des Nutzers, reibungsfrei, 10 Lastschritte | 228,9 s | 54,2 s |

**Teilschritte und Ereignisse im Ergebnis.** Je Lastschritt `results["contact"]["teilschritte"]`: je Teilschritt `schritt`, `teil`, `n_teil`,
`zeit` (Programmzeit k − 1 + Lastanteil, wie die Zeit der Präzisionsrechnung), `kontakt_it`, `konvergiert`, `sprung` (größter Sprung in mm)
und `kontakte` = `ContactModel.teilschritt_bild()` je Kontakt mit großem Gleiten: tragende Punkte (Spalt ≤ `EREIGNIS_SPALT`·δ = 10δ), ihre
Fläche, Normal- und Reibkraft, kraftgewichteter Ort auf Kontakt- und Gegenseite (Referenzlage), mittlere Kontaktnormale, Bauteile.
`results["contact"]["ereignisse"]` (`contact.kontakt_ereignisse`): `beginn` (erste tragende Punkte), `flaechenwechsel` (mittlere Normale weicht
mehr als `EREIGNIS_WINKEL` = 15° von der beim letzten Ereignis ab – Kante überfahren), `sprung` (Abschnappen), `rollenwechsel` (der
kraftgewichtete Kontaktort einer Seite steht – höchstens `EREIGNIS_STEHT` = ¼ des Wegs der anderen –, vorher stand der der anderen: jetzt trägt
eine Kante/Rundung des Bauteils `traeger`; P18: hintere Nasenkante des Hakens ab 1,957), `ende`; je Ereignis `zeit` und
`zeit_vorher` (letzter Teilschritt ohne das Ereignis), Ort, Normale, Kräfte. Die Konsole druckt die Ereignisse („Kontakt-Ereignis: …“).
Grundlage für einen Voxel-Vorlauf der Präzisionsrechnung (Vorschlag Doku 51 § 10.11).

### 19.11 Teilschritt zurücksetzen und halbieren, NaN-Schutz (RK1, 04.11.2026)

**Befund (Doku 33 „RK1“).** P18 (5,5 mm, Auflösung wie Prüffall, 4 842 Kopplungspunkte) mit Lastschritten 0,33/0,66/1 bzw.
0,25/0,5/0,75/1 pendelte ab dem Teilschritt, in dem die Hakennase die Kante des Gegenstücks überfährt (1,8 mm bzw. 2,9 mm Weg). Ursache:
innerhalb eines Teilschritts gleitet die Nase bis zu ~1 Voxel auf der Verlängerung der Tangentialebene über die Kante hinaus; die nächste
Neusuche findet dort einen Spalt von 0,13 mm, der Arm federt (Sprung 0,4–1,3 mm > `GROSS_SPRUNG`·h), jede Sprung-Neusuche geschieht an einer
nicht auskonvergierten Zwischenlösung und erzeugt die nächste – bis zu 3 420 Statuswechsel je Runde, dann versagt der Vorkonditionierer
(p^T K p = NaN), und bis v5.2.0 lief die Rechnung mit NaN weiter (150 Runden je Teilschritt). Kein Übergabefehler zwischen Lastschritten: mit
1/3, 2/3, 1 lief derselbe Fall; ausschlaggebend ist die Lage der Teilschritte zur Kante (Teilschritt 0,98 statt 0,86 Voxel).

**Abhilfe.** Die Teilschrittschleife läuft über den Lastanteil a des Schritts. Vor jedem Teilschritt sichert `ContactModel.sichern()`
Zustand und Paarung (Gegenseite, Gewichte, Normalen, Spalt), dazu Warmstart, letzte Lösung und Statistik. Ein Teilschritt gilt als
gescheitert bei
* NaN/unendlich in der Lastseite oder im Residuum des PCG, in p^T K p, in den Kontaktgrößen (`NumerikFehler`),
* `TEIL_SPRUNG_MAX` = 3 Sprung-Neusuchen in einem Teilschritt (echtes Abschnappen: 1 je Teilschritt) oder Iterationsgrenze ohne Konvergenz
  (nur großes Gleiten).
Dann `wiederherstellen()`, Operator und Multigrid nachführen, Teilschritt halbieren (höchstens `TEIL_HALBIERUNG_MAX` = 6 ineinander, 1/64);
nach zwei gelungenen Teilschritten wieder verdoppeln (höchstens bis zur Anfangsweite). NaN bei Halbierung 6 → Abbruch mit Meldung (was, wo:
Lastschritt und Anteil, Abhilfe: feineres Netz, mehr Lastschritte, Suchabstand, reibungsfrei). Hinweis „Teilschritt verkleinert“ einmal je
Rechnung in den Modellwarnungen. Gilt auch ohne großes Gleiten (NaN), dann ab dem Anfang des Lastschritts.

| P18, Prüffall-Auflösung, 154 105 Voxel | vorher | RK1 |
|---|---|---|
| 1 Schritt | 49–53 s | 52,7 s (1 Halbierung) |
| 3 Schritte 0,33/0,66/1 | NaN, Abbruch durch Nutzer | 81,7 s (1,55×) |
| 4 Schritte 0,25/…/1 | NaN | 91,2 s (1,73×) |
| Gleitkraft auf der Rastfläche (3,6 mm) | – | 3,28 / 3,26 / 3,26 N (≤ 0,9 %) |

Ziel „≤ 1,5× der Zeit von einem Schritt“ ist nicht erreicht (Anwender: „lieber etwas langsamer als gar nicht“, Halbierung nur bei
Problemen). Verworfen: Sprung-Neusuchen je Teilschritt auf 2 begrenzen und ohne Halbierung zu Ende iterieren – 124 s/107 s und trotzdem NaN.

### 19.11a Kontaktdruck der Gegenseite an der aktuellen Paarung (KT3, v5.3.74, Befund N85)

Die Neusuche ändert die Gegenpunkte je **Kopplungspunkt** (`c_xm`, `c_em`, `c_Nm`, `c_n`). Gegenpunkt, Gegenelement und Normale je
**Integrationspunkt** (`xm`, `elem_m`, `Nm`, `n`) blieben bis v5.3.73 auf der Anfangspaarung – die Anzeige zeichnete den Druck der
Gegenseite dort (Schnapphaken: am unteren Radius der Hakenspitze, 180 Knoten bis 0,58 MPa, obwohl die Berührung 1,7 mm weiter auf
der Schräge lag). Seit KT3: `punkte_gegenseite()` liefert `master_points`/`normals` aus den Kopplungspunkten (eigener Punkt +
gewichteter Abstandsvektor), `nodal_field` verteilt die Gegenseite über `c_em`/`c_Nm` wie die Zeilen der Rechnung, und der Solver
setzt je Lastschritt dessen Paarung (`cm_paar`) für die Ausgabe (vorher die des letzten Schritts). Kräfte unverändert.

### 19.12 Zwischenstellungen ohne Durchdringung: Strahl-Gegenpunkt, Überdeckungsprüfung, Sprungbegrenzung (KR3, 08.11.2026)

**Befund N7 (Nutzer):** Zwischenstellungen ohne Kontakt oder mit Durchdringung (Projekt „Schnapphaken modifiziert“, 298 034 Voxel). Gemessen an den
echten CAD-Flächen (nicht den Voxelwürfeln): bis 8,1 Voxel Durchdringung, bis 14 Stellungen ohne Kraft bei Berührung, Kraft bis 3 379 N (Spitze
mitgerissen), Verlauf von Lauf zu Lauf verschieden ([33](33_entscheidungen_messwerte.md) „KR3“). Drei Bausteine:

* **Gegenpunkt entlang der Normale (`_paare`, `_strahl_kernel`):** ein Punkt auf ebener Kontaktseite, dessen nächster Gegenpunkt mehr als 45° neben
  der eigenen Normale liegt (`RICHTUNG_COS`, z. B. Schräge vor einer Rundung der Gegenseite), wurde bisher aussortiert und blieb den ganzen
  Teilschritt ohne Kontakt (bis 3,9 Voxel unbemerkt eingedrungen). Jetzt Strahl entlang der Normale (eingedrungen: rückwärts) bis Suchabstand + 10δ;
  Treffer → Gegenpunkt dort. Punkte auf Kanten (`kantig`) unverändert. Eingedrungene Punkte bleiben bis `EINDRING_PAAR` = 5 Voxel Tiefe gepaart
  (mindestens wie bisher bis zum Suchabstand) und werden herausgedrückt.
* **Überdeckungsprüfung (`ContactModel.eindringung`, Idee des Nutzers):** nach jedem Teilschritt mit großem Gleiten die Gegenpunkte aller Punkte der
  Kontaktseite an der Lösung neu suchen (ohne den Zustand zu ändern) und die echte Eindringung mit der vergleichen, die der Löser kennt (weicher
  Kontakt unter Last zählt nicht). Ist sie **in diesem Teilschritt** um mehr als `EINDRING_MAX` = 0,5 Voxel gewachsen → `KontaktDurchdringung`:
  zurücksetzen und halbieren (zählt nicht als Fehlschlag), im kleinsten Teilschritt übernehmen und melden. Gewertet werden nur Punkte bis 5 Voxel
  Tiefe mit verlässlichem Vorzeichen (geschlossene Gegenfläche oder Lot im Inneren eines Dreiecks; neben dem Rand offener, gewählter Flächen ist
  „innen“ oft falsch – P18 sonst Fehlalarm 4–37 Voxel). Ergebnis je Teilschritt in `teilschritte[…]["eindringung"]` (mm).
* **Sprung in die Gegenseite:** springt eine Lösung (Sprung > `GROSS_SPRUNG`) tiefer als 0,5 Voxel über den Stand bei der letzten Paarung hinaus
  in die Gegenseite (Arm federt ohne Kontakt ganz zurück), wird der Teilschritt zuerst zurückgesetzt und halbiert (`KontaktDurchdringung`,
  höchstens bis zur 3. Halbierung, `SPRUNG_HALBIERUNG`; tiefer schaukelte das Einrasten im kleinsten Teilschritt auf); danach wird nur bis zur
  Berührung gegangen (Halbierungssuche, `SPRUNG_SUCHE` = 8) und dort neu gepaart. Vorher wurden die
  Gegenpunkte am Sprungziel gesucht und die Nase zur falschen Seite herausgedrückt (Kraftspitze beim Einrasten 104–155 N, Befund N2). Nur zu
  begrenzen ohne Halbieren verfälschte den groben P18-Fall (test_op1 STARR, R_x/R_z 0,27 statt 0,20).

| Schnapphaken modifiziert (Rapid) | vorher (3 Läufe) | KR3 (4 Läufe) |
|---|---|---|
| Stellungen > 0,5 Voxel Durchdringung | 2 / 61 / 66 (max 8,1) | 0 (max 0,29) |
| Stellungen ohne Kraft bei Berührung | 0 / 14 / 2 | 0 |
| größte Normalkraft | 33 N … 3 379 N | 16–34 N |
| Rechenzeit | 102–124 s | 109–149 s |
| P18-Referenz −3 mm R_z | 2,8352 N, 55,7 s | 2,8352 N, 47,3 s |

**Kantenpunkte (v5.3.22, KR3 Runde 2):** Punkte an einer **scharfen** Kante der Kontaktseite (rechnen mit der Normale der Gegenseite) dürfen
bis 75° neben ihrer eigenen Flächennormale gepaart werden (`KANTE_COS` = 0,2588), Flächenpunkte und Punkte an engen Rundungen weiter 45°
(`RICHTUNG_COS`). Vorher verlor die Hinterkante der Hakenoberseite unter der Blockrundung ab 45° den Kontakt, der Haken sprang in den Block und
rastete je nach Lauf falsch ein (17 … 149 N); jetzt in allen Läufen gleich (Einrasten ≤ 10 N, Keilwirkung mit Reibung). Ohne Grenze bzw. auch an
Rundungen fing der grobe P18 den Haken ein (test_op1 STARR 2 663 N); Normalenkegel der Kante, „Kontakt nur halten“ und eine Kantenschwelle mit
Abstand wurden verworfen ([33](33_entscheidungen_messwerte.md) „KR3 Runde 2“).
**Grenzen (offen):** am Übergang Schräge → Oberseite (stumpfe 30°-Kante, gilt durch Rundungsrauschen als Kante) 2–3 Stellungen mit 13–16 N statt
~6 N; der grobe P18 (test_op1 STARR) landet je nach Lauf in einer von zwei Lösungen (R_x 0,663 / 0,673 N).
**Anzeige (N8):** Fortschrittsfenster und Statusleiste zeigen „Lastschritt a von n · Teilschritt b von c · Kontaktrunde k von höchstens 60“.
**Anteil der Stellung** ist der echte Lastanteil (vorher teil/n_teil, nach Halbierungen falsch).

### 19.13 Kontakt mit Anfangsspiel, Kraftrichtung je Seite, fehlende Kontaktfläche (KR4, v5.3.96, 24.11.2026)
**Nur über Kontakt mit Spiel gehalten** (Welle in Buchse, Kolben mit Querkraft, Zahnwelle mit Flankenspiel): die RP1-Prüfung
(`solver._beweglich_pruefen`) wies ein Bauteil ab, das am Fernpunkt/Gelenk eine freie Richtung hat, in der die Last treibt – auch wenn es an
einem Kontakt hängt, der erst nach Schließen des Spiels trägt. Jetzt: Bauteil an einem Kontakt (`kontakt_teile`) → statt Abbruch eine
**Hilfsfeder** in dieser Bewegung (`warm["kstab"]`, Steifigkeit = treibende Last / (`KOPPEL_STAB_WEG` · Voxel), also 1 Voxel Weg). In
`rigid_couple` wird je Runde aus den Einheitslösungen die Steifigkeit des Systems gegen die Bewegung bestimmt (sie enthält die Kontaktfedern);
ist sie mindestens so groß wie die Feder, entfällt die Feder (Ergebnis ohne Feder), sonst halbiert sie sich je Runde (höchstens
`KOPPEL_STAB_HALB` = 12-mal, dann die alte Meldung „hält nichts“). Ohne jeden Kontakt bleibt die Meldung wie bisher.
**Kraftrichtung je Seite:** die Drehkorrektur der Kontaktkraft (GW2, `neu_paaren`, nur `w_korr`) dreht jetzt jede Seite mit der Drehung
IHRES Lagers zurück (vorher eine gemeinsame Richtung, die der stärker drehenden Seite): die feste Buchse bekam sonst die um 3° gedrehte Kraft
der Welle (M_z 0,46 Nm statt 0). Der Operator (Spalt, Steifigkeit) bleibt bei einer Richtung. Spindel A/B unverändert (Doku 33 „KR4“).
**Kontaktfläche fehlt** (`_fremd_eindringung`, nach jedem übernommenen Teilschritt): Randknoten beider Bauteile eines Kontaktpaars, die
tiefer als `FREMD_TIEFE` = 1,5 Voxel im Voxelgebiet des Gegenbauteils liegen (Prüfung Mittelpunkt und 6 Nachbarn, zurückgerechnet um die
Verschiebung des Gegenbauteils), obwohl sie am Anfang weiter als 1,5 Voxel davon entfernt waren → Abbruch mit Teilergebnis dieser Stellung
und Meldung „Kontaktfläche fehlt: Bauteil i dringt bei x, y, z … in Bauteil j ein … bitte die Fläche an dieser Stelle in den Kontakt
aufnehmen“. Gewählte Flächen halten die Teile auseinander (weicher Kontakt: Bruchteile eines Voxels). Prüfung tests/test_kr4.py F.
**Geschärft in KR4b (v5.3.100):** abgebrochen wird erst ab `FREMD_MIN_PUNKTE` = 4 solchen Randknoten (eine Fläche dringt ein:
test_kr2 D2 43, test_kr4 F 1 924) oder bei einem einzelnen Knoten tiefer als `FREMD_TIEFE_EINZEL` = 3 Voxel im **voll gefüllten**
Inneren des Gegenbauteils (Füllanteil ≥ `FREMD_VOLL` 0,999, Randzellen zählen nicht). Grund: Spindel_kurz (Drehung 7,2°, Exact-Referenzlauf)
meldete NACH dem konvergierten Ergebnis 1 Randknoten, der am Anfang 0,29 mm außerhalb der Spindel-CAD-Fläche lag (Randzelle) und durch die
Drehung 0,31 mm in die Mutter kam – echte Eindringung ≈ 0,02 mm (Voxeltreppe beider Bauteile). Einzelne Knoten stehen nur als „Hinweis“
im Protokoll. Die Meldung im Programm nennt zusätzlich die nicht gewählten CAD-Flächen am Ort (Art, Größe, Mitte, Bauteilname).
**Entscheid:** abgebrochen wird nur bei einer großen Stelle, ab `FREMD_ABBRUCH_PUNKTE` = 20 Randknoten (Schnapphaken
43, Klotz 1 924); bei 4 … 19 Randknoten (oder einem sehr tiefen Einzelknoten) rechnet Rapid weiter und meldet am Ergebnis
„Kontaktfläche fehlt (kleine Stelle)“ mit Ort und Abhilfe; wächst die Stelle später über 20, folgt der Abbruch.
**Exact nach abgebrochenem Referenzlauf (KR4b):** bricht der Rapid-Referenzlauf ab (Teilergebnis, z. B. Kontaktfläche fehlt), rechnet
Exact nicht mehr still: Rückfrage „Der Referenzlauf (Rapid) ist abgebrochen – Exact ohne Referenz rechnen?“ mit Grund; Empfehlung
„Abbrechen und Modell prüfen“, wenn eine Kontaktfläche fehlt (dann rechnet auch Exact dort falsch), sonst „Ohne Referenz rechnen“.
Ohne Referenz: Netz nach der Geometrie (nie aus dem Teilergebnis), Hinweis am Ergebnis an erster Stelle. Prüfung tests/test_kr4b.py.

### 19.14 Kräftebilanz mit Drehmoment, Exact-Kontaktnetz (EX2, v5.3.98, 24.11.2026)

**Kräftebilanz:** Ist eine Last „Drehmoment Vektor (Nm)“ aktiv, zeigen Ergebnisliste und Bericht in Rapid und Exact dieselbe Zeile
„Kräftebilanz: Kräfte: aufgebracht … / Reaktion … · Momente: aufgebracht … Nm / Reaktion … Nm (Abweichung … %)“ (Momente um den
Ursprung; Rapid: `applied_moment` = Σ x × f der Lastknoten, Exact: Drehmomente + Flächenschwerpunkt × Kraft; Reaktion Σ M_Lager +
c × F_Lager; `bericht.kraeftebilanz`, `momentenbilanz_text`). Vorher zählte Exact das Drehmoment als Kraft („aufgebracht 10.0 N /
Reaktion 0.0 N / Abweichung 100 %“, N172), Rapid zeigte „keine mechanische Last“. Exact-Kontaktnetz, Kontaktzeile und Rückfrage
Referenzlauf: Doku 51 § 10.15.

### 19.15 Exact-Kontaktanzeige: Druck nach dem Rollentausch, Gruppe „Kontakt“, Randmarke (EX4, v5.3.114, 25.11.2026)

* **Größter Kontaktdruck / geschlossene Knoten (N179):** nach einem Rollentausch an der Kante zählen die getauschten Flächen mit
  (vorher 0 in Ergebnisliste und Bericht 3.5/6.5, obwohl das Bild 119 MPa zeigte); Liste „p_max … (geglättet; Knotenwert bis …)“,
  Bericht 3.5 mit resultierender Kontaktkraft. Einzelheiten Doku 51 § 10 (`contact_summary`).
* **Gruppe „Kontakt“ in Exact (N169):** der nur im Rapid-Modus vorhandene Eintrag „Kontaktdruck roh“ wird beim Wechsel nach Exact aus
  der Liste genommen (`fenster/praezise.RAPID_NUR`); vorher wurde er erster Eintrag der Gruppe und die Anzeige sprang auf Von-Mises.
* **Randmarke „über …“ (N181):** wechselt die Skala auf „von Hand“, schaltet die Legende das Feld „über …“/„unter …“ ein
  (`_legende_grenzen_neu`); vorher fehlte es beim Kontaktdruck ganz, beim schnellen Größenwechsel stand „über“ ohne Wert.
* **Stellungen mit Druck über einem Spalt (N185/N187)** sind in der Wiedergabe als unzuverlässig gekennzeichnet; Hinweis „Kontakt
  an einer scharfen Kante“ – Doku 51 § 10, offenes Paket Doku 42 „Exact-Kontakt beim Gleiten über Kanten“.
* **Gleiten über das Ende einer Fläche (EX5, v5.3.124, offen):** gleitet ein Teil in einem Rechenschritt weit über das Ende einer
  Gegenfläche, trägt es in Exact weiter Kraft (Prüfmodell Klotz über Plattenende: 1 591 N statt 0). Eine Grenze des Gleitwegs je
  Schritt behebt das, macht feine Netze aber über dreimal langsamer (P18) und wurde nicht übernommen; die Spitze direkt nach einem
  Rollentausch (Schnapphaken Stellung 7) bleibt ebenfalls – Doku 51 § 10.5a, Doku 42.

## 20. Kräftebilanz je Bauteil im Gleichungslöser (v5.2.10, Paket OP1, 06.11.2026)

**Befund (WT1 B4/B5/B6, Doku 33 „OP1“).** Schnapphaken-Projekt des Nutzers (Gegenstück „starr“, Rapid rechnet es mit E × 1000 =
2,1·10⁸ MPa, Wegvorgabe 3 mm): Wurzelkraft R_x 20,7 N, R_z 6,26 N bei einer Kontaktkraft von nur (1,49 / 0 / 7,48) N – das Hakenbauteil
war nicht im Gleichgewicht. Ursache: der PCG bricht ab bei ‖r‖ < tol·‖P(f − K g)‖. Die Wegvorgabe am sehr steifen Bauteil macht
‖K g‖ ≈ 1e9 N; tol = 1e-8 erlaubte damit eine Restkraft von ~20 N, mehr als die übertragene Kraft (3 N). Kontaktänderungen lagen
unter dieser Schwelle (Protokoll: „PCG nach 0 Iterationen“). Folgen: falsche Kräfte, Abhängigkeit von der Zahl der Lastschritte, und
gleiche Eingabe gab verschiedene Ergebnisse (Gegenprobe: zwei Läufe 5,07 N bzw. −3,00 N in x, einmal NaN-Abbruch), weil die Lösung
im Rauschen der GPU-Summen (Reihenfolge der atomaren Additionen) lag. Ohne „starr“ (Stahl, E-Verhältnis 95) rechnete derselbe Fall
richtig.

**Abhilfe (`run_pcg`, `bilanz`).** Erfüllt das relative Residuum die Toleranz, prüft der Löser zusätzlich je Bauteil die Summe der
Restkräfte P(f − K u) gegen die größte übertragene Kraft F_ref: einseitige Summen der Lagerkräfte (I − P)(K u − f) je Bauteil
und Richtung (Druck- und Zugseite getrennt – beim Zugstab mit Wurzel und Wegvorgabe am selben Bauteil wäre die Summe 0) und die
Summe der Lasten P f je Bauteil. Ist der Rest größer als `PCG_BILANZ_TOL` = 1e-4·F_ref (und größer als die Rundungsgrenze
1e-13·‖P(f − K g)‖), wird die Toleranz verschärft (Faktor 0,3·Soll/Ist, 1e-4…0,5) und weiter iteriert; höchstens
`PCG_BILANZ_MAX` = 4 Prüfungen je Lösung, nicht unter `PCG_BILANZ_TOL_MIN` = 1e-13. Die Prüfung läuft auch, wenn
schon der Warmstart die Toleranz erfüllt. Kosten: ein Matrix-Vektor-Produkt je Prüfung; die Summen je Bauteil rechnet seit
v5.3.1 (SP1) die GPU (`_bauteil_summen`: Bereiche zusammenhängender Knoten, gesperrter Anteil (I − P) t an den projizierten
Knoten, Last f dünn besetzt), zur CPU gehen nur 4·3·n_Bauteile Zahlen (vorher Kopie des ganzen Vektors, K4 0,8 s je Prüfung).
Kein zusätzlicher GPU-Speicher (z und q sind an dieser Stelle frei). Modelle mit ausgeglichener Bilanz rechnen unverändert.

**Fixpunkt der Kontaktiteration (v5.3.1, SP1 M1).** Eine volle Runde ohne Statuswechsel, ohne Eindringung und mit relativ
< `CONTACT_STATIONAER` = 1e-10 geänderten Kontakt-Knotenkräften gilt als konvergiert – jede weitere Runde ergäbe dieselbe rechte
Seite und dieselbe Lösung. Vorher blieb bei offenem Kontakt (Kräfte ~10⁻⁵ N) das relative Gleichgewichtsmaß bei 1,1·10⁻³ > 10⁻³
stehen, 60 Runden ohne Fortschritt, Teilschritt halbiert (P18 reibungsfrei 822 s statt 32 s, Doku 27 § 5.14/5.15).

| Schnapphaken des Nutzers (297 804 Voxel, Reibung μ = 0,2, Weg −3 mm) | vorher | OP1 |
|---|---|---|
| 1 Lastschritt, R_x / R_z | 20,745 / 6,259 N, 38 s | 0,5545 / 2,8343 N, 76 s |
| 4 Lastschritte, R_z (3 Läufe) | 1,870 N bzw. NaN-Abbruch | 2,8358 N, dreimal gleich, 68–71 s |
| Weg −5 mm (eingerastet), R_z | −0,396 N | 0,0000 N |
| Sollwert R_z (Handrechnung P18, E = 2200 MPa) | 2,833 N | +0,05 % (1 Schritt), +0,10 % (4 Schritte) |

Der Sollwert 3,219 N des Prüffalls gilt für E = 2500 MPa; die Formel ist linear in E (Ablauftest b bezieht ihn jetzt auf das E des
Projekts).
**Lockere Zwischenrunden begrenzt (OP1).** K4 mit 15 000 N pendelte: die Regel „locker rechnen, solange die Kontaktkräfte sich
um mehr als 10·tol_f ändern“ hielt die Iteration in den ungenauen Zwischenrunden (PCG 1e-5, zuletzt 1 PCG-Iteration je Runde); 2–4
Randpunkte kippten im Dreiertakt, 59 von 60 Runden locker, „nicht konvergiert“ (552 s). Jetzt: nach der ersten vollen Runde nur noch volle
Runden, höchstens `CONTACT_LOOSE_MAX` = 12 lockere Runden je Teilschritt. K4 15 000 N: 15 Runden, konvergiert, 91 s; Lastreihe 10–25 kN je
8–9 Runden, 72–75 s, p_max +1,9…+2,6 % gegen Hertz (Doku 33 „OP1“ Nr. 13).
**Teile, die nur über Kontakt gehalten werden (OP1, R9).** Schwache Stabilisierungsfedern (1e-9·E·h je Knoten) bekommt jetzt jedes Bauteil,
dessen Sperrungen und Lagerfedern nicht alle sechs Starrkörperbewegungen halten (Eigenwerte der 6×6-Matrix Σ Φᵀ C Φ, Φ = Starrkörpermoden
um den Schwerpunkt, Schwelle 1e-9 des größten); bis v5.2.9 nur Bauteile ganz ohne Lager. Kleiderhaken mit Kraft statt Weg: kein
Gleichgewicht ohne große Drehung (Lastmoment 282 Nmm um die Stange, Reibung hält ≤ 48 Nmm) – die Rechnung bricht nach 4 Runden mit
Meldung und Abhilfe ab (Weg vorgeben, Symmetrie/gleitend an einer Seitenfläche). Spalt der tragenden Punkte bei kleinen Kräften:
≈ δ·ln(k·δ/F), am Kleiderhaken 0,19 mm gerechnet, 0,27 mm gemessen (R10; Kompromiss § 19, nicht geändert).

## Kontaktflächen wählen: deckungsgleiche Flächen (KT1, v5.3.23, N9)
Liegen Flächen zweier Bauteile genau übereinander (Stirnfläche der Stange auf dem Bohrungsgrund), nahm `_process_pick` über
`min(distance_to)` immer das Bauteil mit der kleineren Nummer; die Fläche des anderen war ohne Explosion nie wählbar, Strg + Klick
wählte die erste wieder ab. Jetzt `MainWindow._deckungsgleiche_flaeche`: je Bauteil die nächste Fläche, liegen mehrere gleich nah
(≤ 1e-4 mm; ab FW1 ≤ 0,02 mm, siehe unten), wählt der Klick die erste davon, die noch nicht gewählt ist. Strg + Klick an derselben Stelle nimmt so die Fläche des
anderen Bauteils dazu; sind alle dort gewählt, wählt Strg + Klick sie gemeinsam ab. Die Statusleiste weist darauf hin. Je Kontakt beliebig
viele Flächen je Seite („Kontakt anlegen“, „Gewählte Flächen hinzufügen/entfernen“, unverändert). „Kontakte neu erkennen“ und der
Flächenvorschlag fanden Stirnkontakte schon vorher (Prüfung in `tests/test_kt1_stirnkontakt.py`, Rapid und Exact lesen dieselben Flächenlisten).

### Flächenwahl nachgebessert (FW1, v5.3.39, N14)
* **Picker ohne große Toleranz:** `AuswahlMixin._cad_picker` (auswahl.py) trifft zuerst nur die Fläche genau unter dem Zeiger
  (Toleranz 0); erst wenn der Strahl nichts trifft, kommt 0,002 (~3 Pixel) als Spielraum. Vorher 0,005 (~7 Pixel): der Strahl nahm
  die NÄHERE Fläche im Umkreis, kleine Bohrungswände waren kaum zu treffen. Der Hover (`_do_hover`) nutzt denselben Picker.
* **Getroffene Fläche aus dem Anzeigenetz:** `_pick_punkt` merkt (Punkt, Bauteil, Fläche) aus `FlaechenNetz.flaeche_an` (`_pick_treffer`);
  `_deckungsgleiche_flaeche` nimmt für das getroffene Bauteil diese Fläche (wie die Hover-Hervorhebung), für die übrigen Bauteile den OCC-Abstand.
* **Gleichstand ≤ 0,02 mm** (vorher 1e-4): Rundflächen liegen im Netz um die Sehnenabweichung neben der echten Fläche; aufeinanderliegende
  Zylinder (Bolzen in Bohrung) galten sonst nicht als Stapel.
* **Auswahlschlüssel (Hash, Bauteil):** zwei gleich große Flächen gleicher Lage in verschiedenen Bauteilen (Stange Ø12 auf Bohrungsgrund Ø12
  der Prüfbaugruppe) haben denselben `face_hash`; vorher galt mit der einen auch die andere als gewählt („sobald ich die andere anwähle, ist die eine
  wieder weg“).
* **Klick ohne Strg auf einen Stapel:** ist eine der Flächen dort schon gewählt, wählt der Klick die nächste dazu (Strg wie bisher);
  sind alle gewählt, nimmt er alle heraus. Die Statuszeile nennt die Bauteile und diese Bedienung (der Hinweis ging bei Klicks ohne Strg
  verloren, weil `clear_selection` ihn schon verbrauchte).
* Prüfung: `tests/test_fw1.py`, Vorführung `tests/bilder_fw1.py`, Messung `tests/fw1_nachstellen.py`.

## Gewählte Kontaktflächen in allen Kontaktarten, nur über Kontakt gehaltene Teile (KT2, v5.3.46)
* **K3 – Wahl gilt immer:** `kontakte_mit_flaechen` gibt die gewählten Flächen (`faces_a`/`faces_b`) für jede Kontaktart als
  `_netz_a`/`_netz_b` weiter – vorher nur reibungsfrei/Reibung/nur Wärme; Verbund und „ohne Abheben“ suchten auf den ganzen Oberflächen
  und verbanden auch Flächen, die der Anwender nicht gewählt hatte (Prüfbaugruppe: Verbunddruck 610/417 MPa an ungewählten Stellen). Verbund auf
  gewählten Flächen bekommt die KB1-Zweitsuche (Versatz bis 3 Voxel, `verbund_zweit`); das Verbinden eingesteckter Flächen bleibt der
  automatischen Suche vorbehalten. Ohne Wahl wie bisher (alle berührenden Flächen). Exact: Verbund mit Wahl auf beiden Seiten wird
  getrennt vernetzt und über `*TIE` nur auf den gewählten Flächen verbunden (Doku 51 § 10.14). Im Eigenschaftsfeld eines Verbunds lassen
  sich die Flächen jetzt wählen („Gewählte Flächen hinzufügen/entfernen“, „Automatisch“).
  Prüffall Winkel + Block (`tests/test_kt2.py`): Verbund nur Boden Rapid −0,000571 / Exact −0,000565 mm (0,9 %), keine Kraft an der
  ungewählten Wand; automatisch beide −0,000516 / −0,000514 mm.
* **K1 – Exact wie Rapid:** ein Bauteil, das nur über Kontakt gehalten ist, hält Exact jetzt wie Rapid mit sehr weichen Hilfsfedern in
  allen Schritten (Doku 51 § 10.5); vorher trieb der obere Würfel bei reibungsfreiem Kontakt um 238 mm seitlich weg. Die Kraft der
  Federn wird geprüft: > 0,1 % der Last → „Bauteil nicht ausreichend gehalten“, sonst Hinweis „seitlich nur durch Kontakt gehalten“.
* **K2 – Reibkraft reicht nicht:** Exact prüft vor dem Rechnen, ob der Kontakt die Last eines Bauteils ohne eigene Lagerung überhaupt
  halten kann (ebene Kontaktfläche: Querkraft ≤ μ·N; reibungsfrei: keine Querkraft; Last drückt auf den Kontakt). Sonst Abbruch in
  wenigen Sekunden mit „Bauteil nicht ausreichend gehalten – „…“: Reibkraft reicht nicht (Querkraft … N > μ·N = … N)“ (vorher rechnete
  CalculiX über 12 min und meldete „Keine Konvergenz … 0 %“). Rapid meldet in diesem Fall weiter nach der Rechnung „nicht ausreichend
  gehalten“ (Hilfsfedern tragen die Querkraft).
