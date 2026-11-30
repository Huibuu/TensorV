# 39 – Topologieoptimierung (`src/physics/topopt.py`, ab v3.13.0)

[← Hauptdokument](00_INDEX.md)

Roadmap I1.7 (35 § 5). Das CAD-Modell ist der Bauraum, Lager und Lasten wie bei einer
normalen Rechnung, Ergebnis ist eine Dichte je Voxel und daraus eine geschlossene Fläche (STL). Zwei Ziele:
**Steifigkeit** (bei vorgegebenem Volumen die steifste Form) und – ab v3.14.0 – **Spannung** (kleinstes Volumen, bei dem
die zulässige Spannung eingehalten wird); ab v3.14.0 mit **mehreren Lastfällen** und **Kontrollrechnung** der fertigen
Form (Von-Mises und Verschiebung auf der Form).

![Kragträger 60 × 20 × 4 mm, links eingespannt, rechts Last nach unten, Zielvolumen 40 %](bilder/v3130_topologie_kragtraeger.png)

![Bauraum 40 × 20 × 20 mm, gleiche Lagerung, Zielvolumen 15 %](bilder/v3130_topologie_3d.png)

## Ab v3.14.0: Lastfälle, Ziel Spannung, Kontrollrechnung

![Zwei Lastfälle (Last nach unten / Zug nach außen), 40 %: Von-Mises der Kontrollrechnung, größter Wert über beide Fälle](bilder/v3140_topologie_lastfaelle.png)

![Ziel Spannung ≤ 300 MPa: kleinstes Volumen 62 % (größte Spannung 296 MPa ab 3 Voxeln Abstand zu Lagern/Lasten; rot an der Einspannkante: Singularität, nicht bewertet)](bilder/v3140_topologie_spannung.png)

**Lastfälle** (`load_cases_from`, `case_of_load`): Lager gelten in allen Lastfällen, jede Last gehört zu ihrem Lastfall
(Nummer je Last im Dialog). Je Iteration eine Rechnung je Lastfall; Ziel = Summe der Nachgiebigkeiten, Empfindlichkeit
= Summe. Ohne Lastfälle würden sich z. B. zwei entgegengesetzte Lasten auf derselben Fläche aufheben.

**Kontrollrechnung** (`verify`): Die Form (Isofläche ρ = 0,5) wird als CAD-Netz behandelt, mit derselben Voxelgröße neu
voxelisiert (Randzellen an der Formoberfläche) und je Lastfall normal gerechnet – Lager und Lasten auf denselben
Flächen (sie liegen in den festen Bereichen, also auf der Form). Ergebnis auf der Form: „Von-Mises (MPa) LF k“,
„Verschiebung (mm) LF k“ und das Maximum über alle Lastfälle; angezeigt mit Farbskala und Min/Max-Fähnchen
(`MainWindow.show_topology_field`), Meldung je Lastfall mit größter Spannung und Verschiebung. Die Spannungen der
Optimierung selbst (Zwischendichten) sind keine Nachweiswerte – die Kontrollrechnung ist es.
**Spannungsnachweis erst ab 3 Voxeln Abstand zu Lager- und Lastflächen** (`STRESS_EXCLUDE`): an Einspannkanten ist die
Spannung theoretisch unendlich und wächst mit jeder Netzverfeinerung; dort eine Ausrundung vorsehen bzw. ein Submodell
rechnen ([38](38_submodell.md)). Der Wert direkt dort wird zusätzlich gemeldet.

**Ziel Spannung** (`optimize_stress`): kleinstes Zielvolumen, dessen steifste Form (Ziel Steifigkeit, alle Lastfälle)
in der Kontrollrechnung Von-Mises ≤ σ_zul einhält. Bisektion über das Zielvolumen: Start 40 %, dann mehr bzw. weniger,
höchstens 6 Läufe, bis „eingehalten“ und „überschritten“ höchstens 5 %-Punkte auseinander liegen; jeder Lauf startet
vom vorigen Entwurf. Wird σ_zul auch mit 95 % nicht erreicht, meldet das Programm „nicht erreicht“ (z. B. weil schon der
volle Querschnitt die Spannung überschreitet). Vorschlag im Dialog: σ_zul = Re / 1,5.
*Einordnung:* Die Form ist die steifste für das gefundene Volumen; die Spannung steuert das Volumen, nicht die
Feinform (z. B. Ausrundungen an Kerben). Eine Optimierung mit der Spannung jedes Voxels als Nebenbedingung (p-Norm,
Gegenrechnung je Iteration, anderes Update-Verfahren) wäre der nächste, größere Schritt.

**Isofläche ab v3.14.0 auf den Voxelmitten:** bis v3.13.3 war der Wert je Gitterpunkt das Mittel der 8 Nachbarvoxel –
das trug dünne Streben ab (Kragträger: Kontrollrechnung 9,9 mm statt 0,31 mm, Form zerfiel in Gelenke). Jetzt liegt die
Dichte im Voxelmittelpunkt, die Fläche zwischen vollem und leerem Voxel.

| Prüfung (v3.14.0) | Ergebnis |
|---|---|
| Kontrollrechnung, volle Dichte (Form = Bauraum) gegen direkte Rechnung | 0,1440 / 0,1385 mm (+4 %, Kanten der Isofläche gebrochen) |
| Kragträger 40 %: Kontrollrechnung gegen Schwarz-Weiß-Rechnung im Bauraum | 0,309 / 0,282 mm |
| zwei Lastfälle ±y auf derselben Endfläche, 40 % | symmetrisch (Abweichung 0,0000), Verschiebung je Fall 0,3085 / 0,3085 mm |
| Ziel Spannung, Zugstab 40 × 10 × 10 mm, 2000 N (σ voll 20 MPa), σ_zul 40 MPa | Läufe 40 % → 66 MPa, 70 % → 36, 55 % → 45, 62 % → 39,7, 59 % → 39,7 MPa: **58,8 %**, 32 s |
| Ziel Spannung, Kragträger (Bild), σ_zul 300 MPa, 38 400 Voxel | 40 % → 380, 70 % → 296, 55 % → 306, 62 % → 296, 59 % → 301 MPa: **62,5 %**, 73 s |
| zwei Lastfälle (Bild), 38 400 Voxel | 60 Iterationen, 86 s; LF 1: 445 MPa / 0,246 mm, LF 2: 115 MPa / 0,015 mm |

## Beispiel Referenzhalterung – vier Lastfälle des GE-Wettbewerbs (v3.14.0, auf Wunsch des Nutzers)

Bauraum = Bauteil 148 (Ti-6Al-4V), Lager an den Schraubenlöchern, vier Lastfälle wie im Wettbewerb (vertikal 35,6 kN,
horizontal 37,8 kN, diagonal 42,3 kN, Torsion 565 Nm), Ziel Steifigkeit mit 60 % Zielvolumen, 648 000 Voxel (0,6 mm),
27 Iterationen, 13 min (RTX 3070 Laptop). Die Isofläche umschließt 65 % des Bauteilvolumens.

| Lastfall | Original: max. Verschiebung | Form: max. Verschiebung | Original: Von-Mises max.¹ | Form: Von-Mises max.² |
|---|---|---|---|---|
| vertikal | 2,61 mm | 2,59 mm | 1472 MPa | 1656 MPa |
| horizontal | 1,98 mm | 1,99 mm | 1008 MPa | 1120 MPa |
| diagonal | 0,92 mm | 0,91 mm | 817 MPa | 826 MPa |
| Torsion | 0,29 mm | 0,35 mm | 350 MPa | 375 MPa |

² Kontrollrechnung der Form (0,6 mm, ab 3 Voxeln von Lagern/Lasten). Mit 35 % weniger Material in drei Lastfällen
praktisch gleich steif, Torsion 19 % weicher, Spannungen +1 … +12 %. Skript: Python-Schnittstelle, Lasten der vier



## Ab v4.2.14: Strebenbreite, Verlauf, Glättung, Benchmark

**Kleinste Strebenbreite / Mindestwandstärke** (Feld im Topologie-Dialog, `strut_filter_radius`, Python `strebenbreite=`):
Filterradius r = b/2, mindestens 1,5 Voxel; „automatisch“ (0) = 1,5 Voxel wie bisher. Ist b kleiner als 3 Voxel, kann das
Netz die Breite nicht auflösen – der Dialog zeigt einen Hinweis, der Filter wirkt dann mit dem Mindestradius, und der
Hinweis steht auch in der Meldung nach der Optimierung. **Ehrlich:** Der Dichtefilter ist nur eine *ungefähre*
Mindestbreite für Material (er glättet die Dichte über den Radius und unterdrückt schmale Streben, garantiert aber weder
eine Mindestbreite noch einen Mindestabstand; einzelne dünnere Stellen und Grauzonen am Rand sind möglich). Eine robuste
Formulierung mit Garantie gibt es ab v4.2.15 als Option (Haken „Mindestwandstärke garantieren“, siehe
§ „Garantierte Mindest- und Maximalwandstärke“).

**Verlauf je Iteration** (`SolveProgress.verlauf`): im Fortschrittsfenster erscheint ein zweites Diagramm mit der
Nachgiebigkeit (bezogen auf die erste Iteration), der größten Dichteänderung und dem Grauanteil (Anteil der Entwurfszellen mit
Dichte zwischen 0,1 und 0,9, `GRAU_LO/GRAU_HI`); `history` hat dafür als sechstes Element den Grauanteil, `progress`
meldet ihn als fünftes Argument.

**Glättung der Isofläche mit Kontrollrechnung** (`smooth_surface`, `smoothed_check`): Taubin-Glättung (10 Durchgänge,
Durchlassband 0,1; nahezu volumenerhaltend, danach Rest-Volumen entlang der Normalen ausgeglichen; Punkte bis eine
Voxeldiagonale an Lager-/Lastflächen bleiben stehen). Die geglättete Form wird wie die ungeglättete nachgerechnet
(Kontrollrechnung) und **nur übernommen, wenn sie nicht schlechter ist** (Steifigkeit: Summe der größten Verschiebungen
über die Lastfälle nicht größer; Spannung: größte Spannung nicht größer und, wo vorher eingehalten, weiter eingehalten;
bei Ziel Spannung nur für die gewählte Form). Die Meldung nach der Optimierung nennt Werte vor/nach und das Ergebnis.
Messungen in [33](33_entscheidungen_messwerte.md) (v4.2.14): Kragträger wird *verworfen*, Kragscheibe *übernommen* – die
Glättung hilft also nicht in jedem Fall; Unterschiede liegen im Bereich von 1 % (Rauschen der Neuvoxelisierung).

**Benchmark Kragscheibe** (`tests/test_topopt_benchmark.py`, Suite-Fall `TEST_test_topopt_benchmark`): 2000 × 1000 × 10 mm,
links fest, 86 000 N nach unten auf 100 mm Mitte der freien Stirnseite (die Stirnfläche ist per Booleschem Verschmelzen
ohne Flächenvereinigung in drei Flächen geteilt), E 211 000 MPa, ν 0,29, Zielvolumen 50 %, Voxel 5 mm (400 × 200 × 2 =
160 000), Strebenbreite 50 mm (Filterradius 5 Voxel). Sollwert Formänderungsenergie ½·F·u = ½·c = **114,7 J ±5 %**
(Ochoa, Valdez, Botello, Cardoso: „Topology Optimization Benchmark I“, CIMAT 2016). Ergebnis: **114,96 J (+0,23 %)**, 51
Iterationen, 250 s, Volumen 50,00 %, Grauanteil 13,6 %, Form symmetrisch (0,0000). Gemessen wird die Nachgiebigkeit der
letzten Iteration (Dichte mit Zwischenwerten), nicht die Kontrollrechnung der Isofläche. Der Fall liegt als Regressionstest
unter `tests/` (nicht als Messgrößen-Fall in `generate_cases.py`), weil die Suite für Messgrößen-Fälle nur lineare Einzelrechnungen
kennt.

## Ab v4.2.15: Fertigungsbedingungen (Entformung, Symmetrie, Extrusion)

Im Topologie-Dialog (Python: `topologie(entformung=…, zweiseitig=…, symmetrie=…, extrusion=…)`, `topopt.Fertigung`):

| Bedingung | Bedeutung | Umsetzung (Projektion ρ = P(ρ̃), ρ̃ = H x) |
|---|---|---|
| **Entformung, eine Richtung** (Guss/Spritzguss, Form zieht in +d) | die Dichte nimmt entlang +d nie zu – jede Leerstelle ist von +d her erreichbar, keine Hinterschnitte | kumulatives Maximum gegen d: ρ_i = max ρ̃_j über alle Zellen j derselben Gitterlinie mit s_j ≥ s_i |
| **Entformung, zwei Richtungen** (Teilungsfläche, ±d) | entlang d keine Leerstelle zwischen zwei Materialstellen | ρ = min(kumulatives Maximum von unten, von oben) – kleinste eingipflige Hülle; die Teilungsfläche liegt je Gitterlinie frei am Maximum |
| **Symmetrie** (1–3 Ebenen ⊥ X/Y/Z durch die Mitte des Bauraums) | Form spiegelgleich | ρ = ½(ρ̃ + ρ̃_Spiegel), je Ebene nacheinander |
| **Extrusion** entlang X/Y/Z | konstanter Querschnitt (Strangpressprofil) | ρ = Mittel von ρ̃ über die Gitterlinie |

* **Ableitung:** Symmetrie und Extrusion sind linear (Jᵀ = J); das Maximum gibt die Empfindlichkeit an die Zelle weiter,
  von der es stammt (Subgradient; gegen finite Differenzen geprüft, Abweichung 1·10⁻⁷). Lineare Teile zuerst, Entformung
  zuletzt – das kumulative Maximum erhält Symmetrie und Extrusion. P ist monoton, die Bisektion des OC-Schritts bleibt gültig.
* **Entformung immer mit Projektion:** danach Schwelle ρ = H_β(·, 0,5) (glatte Stufe, β = 1 → 32, verdoppelt bei
  Stillstand oder spätestens alle 15 Iterationen (bis v4.2.15 erste Fassung 25), Ende erst auf der letzten Stufe, höchstens 300 Iterationen). Ohne sie trägt das kumulative Maximum graue
  Werte über ganze Gitterlinien (Kragträger Entformung +Y: Grauanteil 64 %, Schwarz-Weiß-Form 524 Nmm bei nur 36,5 %
  Volumen); mit ihr 0 % Grau und 476 Nmm bei 40 % (Doku 33, PT2).
* **Feste Zellen** (Lager-/Lastzonen) werden abgeschlossen: gespiegelte Zone, ganze Extrusionslinie und alles, was das
  Maximum aus ihnen erzwingt, bleibt Material. Erzwingt die Bedingung damit schon das Zielvolumen (z. B. Entformung +X am
  Kragträger: die Lastfläche bei x = L macht alles davor voll; Extrusion entlang X: die Einspannung geht durch die ganze
  Länge), kommt vor dem Start eine Meldung statt eines vollen Bauraums.
* **Richtungen** sind Gitterachsen. Mit Gitterausrichtung (F21, [20](20_geometrie_import_voxelisierung.md)) sind das die
  Achsen des gedrehten Gitters; der Dialog zeigt sie im CAD-System an. Eine Richtung mehr als 1° neben einer Gitterachse
  (`gitter_achse`) wird abgewiesen mit dem Hinweis, das Gitter an einer Fläche senkrecht zur Richtung auszurichten – auf
  schrägen Linien ließe die Treppung Hinterschnitte von Voxelgröße stehen.
* Symmetrie senkrecht zu einer einseitigen Entformungsrichtung widerspricht sich (Meldung); mit zwei Richtungen geht es.
  Zellen ohne Spiegelbild (Bauraum selbst nicht symmetrisch) bleiben unverändert und werden in der Meldung gezählt.
* **Nachweis am Ergebnis** (Meldung nach der Optimierung, `out["fertigung"]`): Hinterschnitte = Leerzellen (ρ < 0,5), die
  die Form nicht erreicht (eine Richtung: Material weiter in +d auf der Gitterlinie; zwei: Material auf beiden Seiten);
  größte Symmetrieabweichung |ρ − ρ_Spiegel|; größte Abweichung vom Querschnitt.

Kragträger 60 × 20 × 4 mm (4 800 Voxel), 40 %, Nachgiebigkeit der Schwarz-Weiß-Form (ρ ≥ 0,5, nachgerechnet) gegen ohne
Bedingung 281,8 Nmm (Messungen Doku 33, PT2):

| Bedingung | Hinterschnitte / Abweichung | Schwarz-Weiß | gegen ohne | Iterationen / Zeit |
|---|---|---|---|---|
| ohne | Hinterschnitte +Y 2 686, ±Y 2 492, ±Z 480 | 281,8 Nmm | – | 70 / 21 s |
| Entformung ±Z (durch die Dicke) | 0 | 286,4 Nmm | +1,6 % | 79 / 26 s |
| Entformung ±Y (Teilungsebene in der Trägerebene) | 0 | 379,9 Nmm | +35 % | 88 / 34 s |
| Entformung +Y (eine Richtung) | 0 | 476,1 Nmm | +69 % | 99 / 43 s |
| Symmetrie ⊥ Y | 0,0 | 281,0 Nmm | −0,3 % | 55 / 18 s |
| Symmetrie ⊥ X, Y, Z (Einspannung auf beide Enden gespiegelt) | 0,0 | 332,1 Nmm | +18 % | 47 / 16 s |
| Extrusion entlang Z | 0,0 | 291,7 Nmm | +3,5 % | 50 / 15 s |

Die Last wirkt in −Y: Ein Biegeträger mit Fachwerk braucht Löcher quer zur Lastebene, die eine Entformung in Y verbietet
– daher der deutliche Steifigkeitsverlust, bei ±Z (Entformung durch die Dicke, wie ein gegossenes Blech) dagegen fast keiner.

**Streuung:** Die Entformung ist numerisch empfindlich – gleichwertige Rechenwege (Filter als Matrix oder als Faltung,
Unterschied 10⁻¹⁵) enden in verschiedenen, gleich zulässigen Stufenformen: Kragträger +Y 472,4 bzw. 523,6 Nmm (±5 %).
Die Werte der Tabelle sind je ein Lauf; ohne Bedingung sind die Läufe bitgleich. Ab v4.2.15 verdoppelt sich β bei der
Entformung spätestens alle 15 Iterationen (vorher 25; −14 bis −23 % Iterationen bei gleicher Güte, Doku 33).

### Laufzeit und Speicher (ab v4.2.15)

* Die Modellprüfung der Schrittleiste lief bis v4.2.15 alle 400 ms auch während der Optimierung mit (~0,5 s je Aufruf);
  jetzt nicht während einer Rechnung und nur bei geändertem Modell. Bracket des Nutzers (328 000 Voxel, 3 Lastfälle,
  Entformung): **12 s je Iteration statt 24–25 s**.
* Bisektion des OC-Schritts: Projektion ohne Quellen der Maxima, Bisektion im Logarithmus mit Warmstart (halb so viele
  Auswertungen, gleiches Ergebnis).
* Filter (Dichtefilter, Kugeln der Wandstärken) als Faltung auf dem Voxelgitter (`GitterFaltung`) statt dünnbesetzter
  Matrizen: 1 Mio. Voxel mit Mindest- und Maximalwandstärke braucht 2,45 GB (vorher Absturz „Unable to allocate“).
* Geprüft und verworfen: grobe Voroptimierung als Startwert (Kragträger 96 000 Voxel: 79 s statt 50 s, Form 1,9 %
  weicher – die meiste Zeit steckt in der Feinarbeit am Ende); höherer β-Start (Form reißt).
* Vorschläge außerhalb von topopt.py ([33](33_entscheidungen_messwerte.md) Nr. 30/31): Löser-Toleranz in frühen Iterationen
  lockern; Multigrid-Hierarchie für die Lastfälle derselben Iteration wiederverwenden.
* **Ab v4.2.29 (Z7):** Die Hierarchie bleibt über die Iterationen erhalten, nur ihre Zahlen (Werkstoffklassen, Galerkin-
  Matrizen, Diagonalen, grobe Inverse) werden bei geänderten Dichtestufen neu berechnet; Galerkin-Matrizen der
  Standardwerkstoffe und R-Matrizen der Zusatzmoden (101 Stufen) bleiben im Zwischenspeicher. Kragträger 8 000 Voxel
  409 → 261 ms je Iteration, Ergebnis unverändert (Doku 27 § 5.11, 33 „Z7“). Löser-Toleranz je Iteration geprüft und
  verworfen (kein Zeitgewinn, andere Iterationszahl); veraltete Hierarchie verworfen.

### Garantierte Mindest- und Maximalwandstärke (ab v4.2.15)

Dialog: Haken **„Mindestwandstärke garantieren“** (Wert = „Kleinste Strebenbreite“, ohne Angabe 3 Voxel) und Feld
**„Größte Wandstärke“**; Python `topologie(wand_garantiert=True, wand_max=…)`, `optimize(mindestbreite=…, maximalbreite=…)`.
„Wandstärke“ heißt hier die kleinste Abmessung des Materials an einer Stelle: dünner als b_min heißt, keine Kugel mit
Durchmesser b_min passt dort ins Material; dicker als b_max heißt, eine Kugel mit größerem Durchmesser passt hinein. Der Rand
des Bauraums ist freie Oberfläche (außen leer).

* **Mindestwandstärke b_min – exakt nach Konstruktion.** Der Entwurf x wird zu „Keimen“ (Schwelle 0,5, Steilheit höchstens
  β = 8), die Keime werden mit der Kugel |g| < R, R = b_min/2 + ½ Voxel, gedehnt (glattes p-Mittel, `dehnung`; ein einzelner
  voller Keim gibt ≥ 0,7), danach Schwelle 0,5 (β bis 32). Keime nur ab R Abstand vom Bauraumrand, damit jede Kugel ganz im
  Bauraum liegt; die festen Zellen an Lager-/Lastflächen sind Material, aber keine Keime. **Abschluss**
  (`_abschluss_mindest`): Keime = {x ≥ t}, Form = genaue Dehnung (jede Zelle mit einem Keim in der Kugel), t per Bisektion
  auf das Zielvolumen – die Form ist damit eine Vereinigung ganzer Kugeln, Wände ≥ 2⌈R⌉ − 1 ≥ b_min Voxel (auf ganze Voxel
  aufgerundet, also eher etwas dicker). Mit Fertigungsbedingungen werden Spiegelbild, Extrusionslinie und das Erzwungene der
  Entformung als „irgendeine Zelle“ hinzugenommen (bleibt eine Vereinigung ganzer Kugeln).
* **Maximalwandstärke b_max – lokale Volumenbedingung.** In jeder Kugel mit Achsdurchmesser = kleinste unzulässige
  Voxelzahl (gerade Zahl: ein Voxel mehr) muss mindestens ein Voxel leer sein: (Mittel der Dichte in der Kugel)/α ≤ 1,
  α = 1 − 1/N_Kugel. Die Einzelbedingungen werden per p-Norm (p = 12, skaliert auf das echte Maximum der Vor-Iteration)
  zusammengefasst. Optimiert wird dann mit **MMA** (Methode der bewegten Asymptoten, Svanberg 1987; `_mma_schritt`,
  duales Teilproblem mit L-BFGS-B) mit drei Bedingungen: Volumen ≤ Ziel, Volumen ≥ Ziel − 0,5 % (sonst rutscht das
  Volumen bei steiler Schwelle ab), Maximalbreite. Ohne Maximalbreite bleibt alles beim Optimalitätskriterium (OC).
* **Bester zulässiger Entwurf:** Mit Wandstärken kippt ein Lauf gelegentlich in der letzten β-Stufe (Rauschen der
  GPU-Summation, Läufe nicht bitgleich; Doku 33). Abgeschlossen wird deshalb mit dem steifsten Entwurf der Stufen ab β = 16,
  der Volumen (±0,5 %) und Maximalbreite einhält (`out["projektion"]["bester_entwurf"]`). Drei Läufe min 5 / max 6 mm:
  49,4 / 51,6 / 53,5 Nmm.
* **Maximalwand am fertigen Ergebnis (ab v5.3.121, TO6):** Die glatte Bedingung (Toleranz G ≤ 0,01) und der genaue
  Abschluss unterscheiden sich um einzelne Voxel je Kugel; am Ergebnis lagen dadurch je nach Rechenweg 0, 26 oder 43 % des
  Materials in zu dicken Klötzen (Störungen von 1e-9 im Gleichungslöser reichten, Doku 33 „TO6“). Nach dem genauen Abschluss
  bekommt jede noch ganz gefüllte Maximal-Kugel eine Delle (`_abschluss_maximal`): die Zelle der Kugel mit der geringsten
  Bedeckung durch Keime (Oberfläche) wird gesucht und alle Keime, deren Mindest-Kugel sie bedeckt, fallen weg. Die Form bleibt
  eine Vereinigung ganzer Mindest-Kugeln (Mindestwand bleibt garantiert), Lager/Lasten bleiben verbunden (sonst Form ohne
  Dellen). Kosten im Testfall 9–25 Keime, 0,2–0,7 %-Punkte Volumen (nicht nachgeregelt). Nur ohne Fertigungsbedingung (eine
  Delle verletzte Entformung/Symmetrie/Extrusion); Kugeln nur aus festen Zellen (festes Teil, Lagerzonen) bleiben und zählen
  im Nachweis nicht. Ein einzelnes geleertes Voxel statt der Delle wurde verworfen (bis 5,5 % zu dünn daneben).
* **Nachweis** nach jeder Optimierung (`wandstaerke_pruefen`, Meldung und `out["wand"]`): Anteil des Materials, den eine
  Öffnung mit der Mindest-Kugel entfernt (dünner), und Anteil in einer ganz gefüllten Maximal-Kugel (dicker) – ohne die
  Umgebung der Lager-/Lastzonen (R + 1 Voxel), wo die feste Schicht selbst ein Voxel dünn ist.
* **Zusammenhang:** Liegen nach dem Abschluss nicht alle Lager-/Lastzonen in einem Stück (Keime knapp unter der Schwelle
  fielen weg – einmal 1,7·10⁸ Nmm, Doku 33 Nr. 22), wird die Keimschwelle gesenkt, bis die Form verbunden ist
  (`out["projektion"]["abschluss"]["verbunden"]`); das Volumen kann dann etwas über dem Ziel liegen.
* **Grenzen:** Der Bauraum muss dicker als b_min sein (sonst Meldung). b_max allein kann geschlossene Hohlräume erzeugen
  (Hohlkasten, Bild unten) – mit Entformung nicht. b_max ≥ b_min + 1 Voxel. Unter 3 Voxeln kann das Netz die größte
  Wandstärke nicht auflösen (T02 mit 4-mm-Voxeln und 6 mm: 41 % Grau, Kontrollrechnung singulär) – Hinweis in Dialog und
  Meldung (`wand_max_hinweis`), feineres Netz wählen.

Kragträger 40 × 20 × 10 mm (8 000 Voxel, Voxel 1 mm), links fest, rechts 1000 N in −Y; Nachgiebigkeit der
Schwarz-Weiß-Form, Nachweis wie oben (Doku 33, PT2). Zum Nachspielen im Programm: Projekt
`beispiele/kragtraeger_topologie/Topologie_Kragtraeger.json` (STEP `beispiele/kragtraeger_topologie/Topologie_Kragtraeger_model.step`, Lager und Last gesetzt, Auflösung 40);
Prüfung in `tests/test_topopt.py` Abschnitt 9.

| Fall | dünner als b_min | dicker als b_max | Schwarz-Weiß | Iterationen / Zeit |
|---|---|---|---|---|
| 40 %, ohne Bedingung | 100 % (< 5 mm) | 0 % (> 6 mm) | 41,6 Nmm | 65 / 24 s |
| 40 %, min 5 mm | **0,0 %** | – | 55,7 Nmm (+34 %) | 84 / 40 s |
| 40 %, min 5 / max 6 mm | **0,0 %** | **0,0 %** | 50,9 Nmm (+22 %) | 125 / 44 s |
| 40 %, min 5 / max 6 mm + Entformung ±Z + Symmetrie ⊥ Y | **0,0 %** | **0,0 %** | 48,8 Nmm (+17 %), Hinterschnitte 0, Symmetrie 0 | 100 / 35 s |
| 60 %, ohne Bedingung | – | 14,9 % (> 4 mm) | 26,0 Nmm | 37 / 14 s |
| 60 %, max 4 mm | – | **0,0 %** | 25,1 Nmm | 78 / 26 s |

![Mindest- und Maximalwandstärke, vorher/nachher, Farbe = lokale Wandstärke](bilder/v4215_topologie_wandstaerke.png)

![Maximalwandstärke 4 mm bei 60 %, Schnitt in Bauteilmitte (Hohlkasten)](bilder/v4215_topologie_maximalwand.png)

![Alle Bedingungen kombiniert](bilder/v4215_topologie_kombination.png)

## Ab v4.2.16: Lager- und Lastflächen dürfen schrumpfen (PT3)

Wunsch Anwender: Lager- und Lastzonen müssen nicht volles Material bleiben. **Option je Randbedingung, Standard aus** – ohne
Haken bleiben die Voxel an der Fläche fest Material wie bisher (`fixed_cells`, `FIX_DISTANCE`).

Bedienung: Topologie-Dialog, Gruppe **„Lager- und Lastflächen (optional)“** – je Lager und Last ein Haken „Fläche darf
schrumpfen“; der Haken wird an der Randbedingung gespeichert (`bc["schrumpfen"]`, mit dem Projekt). Python:
`topologie(..., schrumpfen=[0, "Kraft"])` (Index oder Text wie `setze_wert`; `()` = bei keiner, `None` = wie im Modell).
Nicht möglich (Meldung vor dem Start): Drehmoment (keine Resultierende), starre Kopplung, Gelenk, Punkt-/Kantenlast.

| Teil | Umsetzung |
|---|---|
| feste Zellen | Flächen mit Haken zählen in `fixed_cells` nicht – die Voxel dort sind Entwurfszellen |
| Last | Knotenkräfte F0 der Randbedingung (wie beim normalen Lösen verteilt) mit dem Knotengewicht w = Mittel von ρ^p der Nachbarzellen gewichtet und auf die **volle Resultierende** skaliert: f = s·w·F0, s = \|R0\|² / Σ w (R0·F0) (`WarpSolver._topo_schrumpfen`). Ist die halbe Fläche leer, trägt die andere Hälfte die ganze Last (Wunsch Nutzer, Test). Das Moment der Last um ihren Schwerpunkt ändert sich mit der Fläche – sie greift dort an, wo Material ist |
| Lager | gesperrte Knoten wirken ohnehin nur über die Nachbarzellen (Steifigkeit ρ^p); die Federzeilen der Hybrid-Lager an der echten Fläche werden mit der Dichte ihrer Zelle skaliert: k = k0 (E_MIN + (1 − E_MIN) ρ^p) |
| Empfindlichkeit | c = fᵀu mit f(ρ): dc/dρ = 2 (∂f/∂ρ)ᵀu − uᵀ(∂K/∂ρ)u (`_schrumpf_anteile`): Federn −p ρ^(p−1)(1 − E_MIN) k0 (cᵀu)², Last ∂c/∂w_k = 2 s [F0_k·u_k − (R0·F0_k)/D · Σ w_i F0_i·u_i] über w nach ρ. Gegen zentrale Differenzen < 0,5 % (Rundung der Dichtestufen); die Nachgiebigkeit enthält die Energie der skalierten Federn |
| Kontrollrechnung, Nachrechnen | Lager/Last nur auf dem Teil der Fläche, der auf der Form liegt (`form_faelle`: Flächenstücke ≤ ½ Voxel, nächste Zelle ρ ≥ 0,5); Kräfte verteilen ohnehin F/A auf die belastete Fläche, Druck auf ebener Fläche mit A der ganzen Fläche, auf gekrümmter Fläche auf die Resultierende der ganzen Fläche skaliert – **volle Last**; „Form nachrechnen“ nimmt dieselben Flächen, „Original wiederherstellen“ wieder die ganzen |

**Gewicht ρ^p statt ρ:** mit linearem Gewicht trugen graue Zellen an der Lastfläche (ρ 0,4 … 0,7) zu viel Last; an der
Form blieben dünne belastete Splitter (Kragträger: Kontrollrechnung 3,75 mm, mit Zuschnitt 1,32 mm statt 0,28 mm).
Mit ρ^p (wie die Steifigkeit) sammelt sich die Last auf vollen Zellen (Doku 33, PT3).

Kragträger 60 × 20 × 4 mm (4 800 Voxel, 1 mm), links fest, rechts 1000 N in −Y, 40 %; „SW“ = Schwarz-Weiß-Form
(ρ ≥ 0,5) nachgerechnet (bei schrumpfender Last mit umverteilter Last), Kontrollrechnung mit voller Last 1000 N:

| Fall | Iterationen / Zeit | SW | Kontrollrechnung u_max | Lastfläche / Lagerfläche (mittlere Dichte) |
|---|---|---|---|---|
| ohne (Standard) | 70 / 21 s | 281,7 Nmm | 0,309 mm | 1,00 / 1,00 |
| Last schrumpft | 41 / 12 s | 265,1 Nmm (−5,9 %) | 0,276 mm (−11 %) | 0,16 / 1,00 |
| Lager schrumpft | 54 / 16 s | 259,6 Nmm (−7,8 %) | 0,284 mm (−8 %) | 1,00 / 0,21 |
| beide | 45 / 14 s | 240,8 Nmm (−14,5 %) | 0,252 mm (−18 %) | 0,16 / 0,23 |

![Kragträger: Lager- und Lastfläche schrumpfen (Dichte in der Mittelebene)](bilder/v4216_topologie_schrumpfen.png)

Referenzhalterung (Lager an den 8 Schraubenlöchern, Hybrid-Lager mit Federzeilen), je ein Lastfall, 60 %, 136 532 Voxel,
über die Python-Schnittstelle (`topologie(volumen=0.6, voxel=120000)`, Rechenweg wie Knopf „Topologie“); Kontrollrechnung
mit voller Last (Resultierende 35 586 bzw. 37 810 N):

| Lastfall | Lagerlöcher | feste Zellen | Iterationen / Zeit | Kontrollrechnung u_max | Von-Mises ab 3 Voxeln |
|---|---|---|---|---|---|
| vertikal | voll (Standard) | 5 004 | 22 / 105 s | 2,248 mm | 1 074 MPa |
| vertikal | dürfen schrumpfen | 2 308 | 22 / 103 s | 2,282 mm (+1,5 %) | 1 087 MPa |
| horizontal | voll (Standard) | 5 004 | 23 / 100 s | 1,793 mm | 755 MPa |
| horizontal | dürfen schrumpfen | 2 308 | 23 / 100 s | 1,786 mm (−0,4 %) | 748 MPa |

An den Schraubenaugen bringt die Option nichts (±1,5 %, Streuung lokaler Optima): fast das ganze Material um die Bohrungen
trägt, nur einzelne Ringe werden dünner. Sie lohnt sich bei großen Lager-/Lastflächen, von denen nur ein Teil gebraucht wird
(Kragträger oben: Einspann- und Endfläche).


**Einordnung:** Die Last sammelt sich in einem kleinen Bereich (Kragträger: in der Spitze des Fachwerks) – dort entstehen
hohe örtliche Spannungen (Kraft auf kleiner Fläche). Die Spannung der Kontrollrechnung gilt erst ab 3 Voxeln Abstand zu
Lager- und Lastflächen (`STRESS_EXCLUDE`); konstruktiv muss die verbliebene Fläche die Kraft übertragen können.

## Ab v4.2.21: Bedienung – Abbrechen, Zwischenstand, Dauer, Mindestwand an Lagern (V1a)

**Doppelte OK/Abbrechen-Knöpfe.** Ein einzelner Dialog hat genau eine `QDialogButtonBox` (nachgestellt: eine Knopfleiste,
`tests/test_topopt.py` Abschnitt 11). Zwei Leisten entstehen nur, wenn `on_topology` ein zweites Mal läuft, während der
erste Dialog noch offen ist – dann liegen zwei Dialoge übereinander (belegt: zweiter Aufruf bei offenem Dialog → zwei
sichtbare Dialoge mit je einer Leiste). Einen konkreten Auslöser im Betrieb (Doppelklick, Pfeilmenü, Tastenkürzel) konnte
der Test mit echten Mausklicks nicht erzeugen. Behoben ist die **Bedingung**: `on_topology` hat eine Sperre
(`_topology_dialog_offen`), der Dialog (`_on_topology_dialog`) wird nach dem Schließen mit `deleteLater()` entfernt.

**Abbrechen / Beenden / Fortsetzen / Leeren.** Im Fortschrittsfenster zwei Knöpfe; beide wirken nach der laufenden Iteration
(`optimize(cancelled=prog.abbruch_modus)`, vorher gab es keinen Abbruch):
* **Abbrechen**: die Schleife endet, die Form der letzten Iteration (Isofläche, **ohne** Kontrollrechnung) wird angezeigt,
  der **Zwischenstand** (`out["zustand"]`: x, β-Stufen, Verlauf, Zustand von OC/MMA, bester Entwurf) bleibt in
  `MainWindow.topology_zwischenstand` zusammen mit den Einstellungen. Meldung mit **Fortsetzen** / **Leeren** /
  Zwischenstand behalten; Fortsetzen geht auch später im Menü am Knopf „Topologie“ („Zwischenstand fortsetzen“,
  „Zwischenstand leeren“). Fortsetzen (`optimize(fortsetzen=zustand)`) zählt die Iterationen weiter und spielt den bisherigen
  Verlauf wieder ins Diagramm; der Zwischenstand gilt nur bei unverändertem Netz (sonst Meldung und verworfen).
* **Beenden und letzte Lösung übernehmen**: wie das reguläre Ende (Form, Kontrollrechnung, Glättung); der Bericht nennt
  „vorzeitig beendet nach Iteration n“. Sinnvoll, wenn sich in den letzten Iterationen kaum noch etwas ändert.
* **Leeren** (`topology_leeren`): verwirft Zwischenstand, angezeigte Zwischenform und den Baumeintrag.
* Ziel **Spannung**: Abbrechen und Beenden beenden die Suche mit dem laufenden Lauf (wie Beenden, `abgebrochen` gesetzt);
  **Fortsetzen gibt es nur für das Ziel Steifigkeit**.

**Dauer schätzen.** Im Dialog unter den Gruppen: „Geschätzte Dauer: … (je Iteration = Lastfälle × (T0 + b · Voxel) ×
erwartete Iterationen; Spannung × 3,5)“. T0 = 0,43 s ist der größenunabhängige Aufbau je Rechnung (Multigrid, Lager),
b die Zeit je Voxel (Richtwert 6·10⁻⁶ s); erwartete Iterationen 60 (150 mit Entformung/garantierter Wandstärke).
Nach jeder fertigen Steifigkeitsrechnung ersetzt eine Messung b und die Iterationszahl (`QSettings`
„topologie/…“). Während der Rechnung: Restzeit aus der mittleren Iterationsdauer (Doku 17). Ohne Kontrollrechnung und
Glättung. Eine erste Fassung rechnete linear mit der Voxelzahl – bei kleinen Netzen falsch (Doku 33, V1a).

**Mindestwandstärke gilt auch an Lager-/Lastflächen (PT1).** Der Nachweis (`out["wand"]`) zählt jetzt auch die Umgebung der
Lager-/Lastflächen mit (bis v4.2.20 war alles bis R + 1 Voxel Abstand zur festen Schicht ausgenommen); ausgenommen sind nur
die festen Auflageschichten selbst (2 Voxel) und die Umgebung von Flächen mit **„Fläche darf schrumpfen“** (`schrumpf_zone`).
Die Optimierung erzwingt die Breite dort schon (Dehnung der Keime überall außer in den festen Zellen). Eine erste Fassung
machte die feste Schicht so dick wie die Mindestbreite – das kostete am Kragträger (min 5 mm) etwa ein Viertel des Bauraums
(Volumen 46,6 % statt 40 %) und widersprach der früheren Rückmeldung zu vollen Platten (Doku 33 Versuch 14): verworfen
(Doku 33, V1a Nr. 7).

## Verfahren

SIMP (Bendsøe/Sigmund), Ziel: Nachgiebigkeit c = fᵀu minimal (= Steifigkeit maximal) bei Volumenanteil V*.

| Schritt | Umsetzung |
|---|---|
| Entwurfsgröße | x je Voxel (0…1), Start x = V* |
| Dichtefilter | ρ = H x, H mit linearen Gewichten max(0, r − d), r = 1,5 Voxel (`FILTER_RADIUS`) bzw. ab v4.2.14 aus der kleinsten Strebenbreite b: r = b/2, mindestens 1,5 Voxel (`strut_filter_radius`); nur innerhalb eines Bauteils (`density_filter`, dünnbesetzt über `cKDTree`) – verhindert Schachbrettmuster und Streben dünner als das Netz |
| Steifigkeit | E(ρ) = E_MIN·E0 + ρ³·(1 − E_MIN)·E0, E_MIN = 1e-9 (`TOPO_PENALTY`, `TOPO_EMIN` in `solver.py`) |
| Rechnung | **derselbe Solver wie „Lösen“**: `WarpSolver(elem_density=ρ)`; ρ auf 101 Stufen gerundet (`TOPO_LEVELS`), jede Stufe ist eine eigene Werkstoffklasse (Ke, C) – PCG, Multigrid, Randzellen und Spannungen laufen über den Werkstoff-Index je Element (`_density_classes`) |
| Empfindlichkeit | ∂c/∂ρ_e = −3 ρ_e² (1 − E_MIN) u_eᵀ K0_e u_e (K0_e: volle Elementmatrix bzw. Randzellen-Matrix), über den Filter auf x (Hᵀ) |
| Volumen | Σ ρ_e · Füllgrad_e (Randzellen nur mit ihrem Materialanteil); feste Zellen zählen mit ρ = 1 – auch in der Bisektion des OC-Schritts (`_oc_volume`, ab v4.2.14; vorher dort mit H·x < 1, das Zielvolumen wurde um die Randdämpfung der festen Zellen zu klein gezählt: Kragträger 40,29 % statt 40 %) |
| Aktualisierung | Optimalitätskriterium (OC), Schrittweite 0,2 (`MOVE`), Lagrange-Multiplikator per Bisektion auf das Zielvolumen |
| Feste Bereiche | Voxel bis ~1 Voxel an Flächen mit Lagern und Lasten bleiben Material (`fixed_cells`, `FIX_DISTANCE`) – dort sitzen Lager und Lasten; ab v4.2.16 nicht bei Flächen mit Haken „Fläche darf schrumpfen“ (Abschnitt oben) |
| Ende | Änderung von x < 0,01, oder Nachgiebigkeit über 5 Iterationen < 0,1 % geändert bei Volumen am Ziel (`STALL`), höchstens 80 Iterationen |
| Form | Isofläche ρ = 0,5 (`density_surface`): Knotenwerte = Mittel der 8 Nachbarvoxel auf einem um eine leere Schicht erweiterten Gitter → geschlossene Fläche, schließt am Rand des Bauraums an dessen Außenfläche an |

Randzellen-Matrizen werden einmal berechnet (`cut_cache` / `WarpSolver.cut_result`) und in allen Iterationen
wiederverwendet; je Iteration ~0,3 s bei 5 000 Voxeln, ~0,6 s bei 38 000, ~0,7 s bei 54 000 (RTX 3070 Laptop).
Ab v4.2.5 (N14) auch Lagerzeilen, Flächendreiecke, Gitterindizes und Feld-Mapper über `setup_cache` (je `optimize`-Aufruf);
die Multigrid-Hierarchie nur bei unveränderten Dichtestufen (Prüfsumme), sonst Neuaufbau. Kragträger-Test 19,1 → 18,0 s
(Doku 44 § 8.3).

**Solver-Änderungen (ohne Dichte bitgleich):** `WarpSolver(elem_density=None, cut_cache=None)`, `_density_classes`,
`n_levels` (Schraubenvorspannung greift auf die volle Klasse zu). Multigrid: eine grobe Zelle, deren Kinder verschiedene
Werkstoffklassen haben, wird je Kind assembliert (Galerkin) statt mit der Matrix des ersten Kindes – ohne Dichte kommt
das nie vor (Kinder gehören immer zum selben Bauteil). Nachgerechnet: T02, K3, K4, T08, C2 gleich wie in der Suite
(größte relative Änderung 2·10⁻⁷, Rauschen der GPU-Summation).

**Grenze:** Die Federzeilen der Hybrid-Lager ([11](11_randbedingungen.md)) haben die Steifigkeit des Werkstoffs, nicht
der Dichte. In der Optimierung ist die Lagerzone fest auf Dichte 1, dort stimmt es exakt; bei Dichte 0,5 überall
(nur im Test) weicht die Verschiebung deshalb um 0,05 % vom Faktor 8 ab. Ab v4.2.16 werden die Federzeilen eines Lagers
mit „Fläche darf schrumpfen“ mit der Dichte skaliert (dort liegt die Zone nicht mehr fest auf 1).

**Nicht unterstützt** (Meldung vor dem Start, `check_supported`): Baugruppen mit Kontakt, Schwerkraft (Last hängt von
der Dichte ab), Schraubenvorspannung, vorgegebene Verschiebungen; mindestens ein Lager und eine Last nötig.

## Bedienung

Knopf **Topologie** (Gruppe Berechnung, neben „Lösen“): Dialog mit Ziel (Steifigkeit / Spannung), Zielvolumen in %
(5…95, Standard 40) bzw. zulässiger Spannung (Vorschlag Re / 1,5); Lastfälle wie im Modellbaum (bis v3.15.0: Lastfall-Nummer je Last im Dialog). Das Netz wird wie beim
Lösen erzeugt (Auflösung/Voxelzahl aus der Gruppe Netz). Ab v4.2.15 ist der Dialog in drei Gruppen geteilt (Rückmeldung
Nutzer): **Ziel** (Ziel, Zielvolumen bzw. zulässige Spannung, Lastfälle), **Wandstärke** (kleinste Wandstärke in mm,
vorbelegt mit 3 Voxeln; Haken „garantieren“; größte Wandstärke – untereinander) und **Fertigung (optional)**
(**Entformung** keine / eine Richtung / zwei Richtungen mit Richtung ±X/±Y/±Z, **Symmetrie** Ebene ⊥ X, Y, Z, **Extrusion**
entlang X/Y/Z, Lage der Gitterachsen im CAD-System); unter jeder Bedingung ein Satz Erklärung, längere Erklärung beim
Darüberfahren. Ein Klick in ein Zahlenfeld markiert den Inhalt, Tippen ersetzt ihn (vorher ließ sich in „automatisch“
nichts eintippen). Fortschrittsfenster mit Iteration, Nachgiebigkeit und Volumen.
Danach (ab v3.14.0): Form mit Von-Mises der Kontrollrechnung (größter Wert über alle Lastfälle) und Min/Max-Fähnchen,
Voxel, CAD und Ergebnis ausgeblendet (im Baum wieder einblendbar); Meldung mit Ziel, Volumen, Iterationen bzw. Läufen und
je Lastfall größter Spannung und Verschiebung, Frage „Form als STL speichern?“. Die Dichte je Voxel liegt danach
im Voxelnetz als Zellfeld „Dichte (Topologie)“.

**Ab v3.15.1** (Rückmeldungen Nutzer):
* Lastfälle kommen aus den Spalten „LF“ im Modellbaum ([11](11_randbedingungen.md)) statt aus eigenen Feldern im Dialog.
* Die Form ist ein Eintrag „Topologie-Form“ im Modellbaum: Haken = zeigen / ausblenden (Ergebnis und dessen Legende kommen
  zurück; bis v3.15.0 blieb die Form immer sichtbar und die Legenden stapelten sich).
* Dialog: ab v3.16.1 nur das Feld des gewählten Ziels (Steifigkeit: Zielvolumen, Spannung: zulässige Spannung;
  Wunsch Nutzer, vorher beide sichtbar, eines gesperrt).
* Meldung nach der Optimierung mit **Form nachrechnen** / Schließen (ab v3.16.0 ohne STL – Wunsch Nutzer, stiftete
  Verwirrung); **Form als STL speichern**, nachrechnen und Original wiederherstellen im Menü am Knopf „Topologie“ (Pfeil)
  und im Kontextmenü des Baum-Eintrags. Ab v3.16.0 zeigt das Fortschrittsfenster das Residuum jeder Rechnung (bis
  v3.15.1 leer: die Rechnungen der Optimierung meldeten nichts an das Fenster; die Phasen des Solvers erscheinen
  bewusst nicht in der Zeitbilanz). Ab v4.0.0 je Iteration eine eingerückte Zeile in „Phase / Dauer“ (Nachgiebigkeit,
  Volumen, Dauer; `SolveProgress.detail_row`, zählt nicht doppelt in die Zeitbilanz) – vorher blieb die Tabelle bis
  zum Ende leer, weil die Optimierung eine einzige Phase ist. „Form nachrechnen“ übernimmt die Form als Bauteil (gleiche Lager, Lasten, Lastfälle,
  Werkstoff), vernetzt neu und löst normal – Verformung, Pfad, Schnitt, Lastfall-Auswahl, Varianten wie bei jedem Modell
  (T02 50 %: 9,649 mm gegen 9,648 mm der Kontrollrechnung). Flächen der Form sind nicht wählbar; **Original-Modell
  wiederherstellen** im Kontextmenü am Bauteil. Gespeichert wird immer das Original-Projekt.
* Vor der Kontrollrechnung werden lose Stücke der Form (ohne Berührung mit einer Lagerfläche) entfernt – sonst singulär
  (T02 mit 640 Voxeln und 10 Iterationen: 1,5·10⁸ MPa). Hängt eine Last an einem losen Stück, warnt die Meldung: die Form
  trägt die Last nicht (graue Verbindung bei ρ = 0,5 weggeschnitten – feineres Netz, mehr Volumen oder Iterationen).

Python ([37](37_python_schnittstelle.md)): `Projekt.topologie(volumen=None, aufloesung=None, voxel=None,
lastfaelle=None, ziel="steifigkeit", sigma_zul=None)` → dict mit `density`, `history`, `converged`, `check`
(Kontrollrechnung je Lastfall), `surface` (Form mit Feldern, z. B. `surface.save("form.stl")`).

Die Form ist ein Vorschlag für die Konstruktion: nachkonstruieren (oder STL glätten) und das neue CAD-Modell normal
rechnen – die Spannungen der Optimierung selbst sind keine Nachweiswerte (Zwischendichten).

## Messungen und Tests

`tests/test_topopt.py` (läuft in der Suite mit, Rechenweg wie im GUI):

| Prüfung | Ergebnis |
|---|---|
| Dichte 1 überall = Rechnung ohne Dichte | Abweichung 1·10⁻¹¹ |
| Dichte 0,5 überall (Zylinder, Randzellen): Verschiebung × 1/ρ³ = 8 | 7,9962 (±0,1 %, Lagerfedern voll, siehe Grenze) |
| Kragträger 60 × 20 × 4 mm (4 800 Voxel), 40 % | konvergiert in 67 Iterationen / 19 s, Volumen 40,29 %, Nachgiebigkeit 1969 → 354 Nmm |
| Symmetrie zur neutralen Faser (Querlast) | mittlere Abweichung 0,0000 |
| Lager-/Lastzone bleiben Material | 320 Voxel fest, alle Dichte 1 |
| Form geschlossen | 3 984 Dreiecke, 0 offene Kanten |
| Nutzen (Kontrollrechnung Schwarz-Weiß, ρ ≥ 0,5 → 1, sonst leer) | Nachgiebigkeit 280 Nmm gegen 342 Nmm der gleichmäßig dünneren Platte gleichen Volumens (40,4 %) – 18 % steifer; volles Material 138 Nmm |
| über das Programm: Projekt T02 (Kragbalken), 50 % | 46 Iterationen / 21 s, 50,33 %, Form angezeigt, STL gespeichert und gelesen |
| (v4.2.16) Fläche darf schrumpfen, Abschnitt 10 | halbe Lastfläche leer → 1000 N auf der anderen Hälfte; Ableitungen gegen Differenzen 0,14 %; Kragträger Lager + Last: Kontrollrechnung 0,252 statt 0,309 mm, volle Last |

Bilder oben (`v3130_topologie_*.png`): Kragträger 38 400 Voxel, 45 Iterationen, 29 s, 40,1 %, 2065 → 276 Nmm;
3D-Bauraum 54 000 Voxel, 66 Iterationen, 46 s, 15,4 %, 2369 → 111 Nmm.


**Form als STEP (v4.2.18):** Menü „Topologie“ → „Form als STEP speichern (facettiert) …“. Die Form wird als
Volumenkörper aus ebenen Dreiecksflächen geschrieben (vernäht, mit BRepCheck geprüft) und lässt sich in CAD öffnen; sie ist
facettiert, keine Regelgeometrie, also nur Vorlage zum Nachkonstruieren. Details: [29 § 10](29_ergebnis_export.md).

## Ab v4.2.28: NaN-Schutz (O3)

`optimize` prüft je Iteration, ob Nachgiebigkeit, Empfindlichkeit, Dichteänderung und neuer Entwurf endlich sind. Sonst endet
die Schleife mit der Meldung „Iteration k … nicht endlich … letzte gültige Lösung bleibt“ (`out["nan_abbruch"]`, Log,
Ergebnistext „ABGEBROCHEN“); Dichte und Ergebnisse stammen aus der letzten gültigen Iteration. Schon die 1. Lösung nicht endlich:
`ValueError`. Belege: [33](33_entscheidungen_messwerte.md) „R1 (v4.2.28)“, Test `test_topopt` Abschnitt 12.

## Ab v5.3.3: Baugruppen (TO2)

Stand 07.11.2026 (Phase B umgesetzt, Rechenkern; Fenster baut TO3). **Umgesetzt:** Rollen optimieren/fest/Sperrbereich,
nur Kontakt „Verbund“, Zielvolumen = Anteil des Bauraums, Werkstoff je Teil in Optimierung, Kontroll- und Formrechnung
(Form + feste Teile verbunden), Wandmodus gemeinsam/getrennt (Mindestwand hält), Speichern/Laden. **Offen / Grenzen**
(Doku 33 „TO2“): Maximalwand in Baugruppen nicht eingehalten (Nachweis ~50 % zu dick, Optimierer meldet die Bedingung als
erfüllt); überlappender Bauraum/festes Teil: seit dem Voxelnetz mit Überschneidung (BO1) wird der Bauraum zugeschnitten und der
Verbund selbst angelegt (TR3: `test_topopt_baugruppe` e) grün, 2 478 leere Zellen, Doku 33 „TR3“ Nr. 9); mit Verbund 5,3 × langsamer je Iteration als
ein Körper (PCG ~155 statt ~12 Iterationen); Wandstärke je Fläche nicht umgesetzt; „Form übernehmen“ ersetzt noch alle
Teile durch die Form (feste Teile gehen verloren – TO3/Folgepaket). Die Kopplungsfeder des Verbunds wird je Iteration mit
dem SIMP-Faktor der angrenzenden Zellen skaliert (`_kontakt_skalieren`, sonst PCG nicht konvergent).

Ursprünglicher Entwurf (Phase A): Anwenderwunsch: Topologie auch mit zwei oder mehr
Bauteilen, Kontakt nur „verbunden“, nur ausgewählte Bauteile werden optimiert, Werkstoff je Bauteil. Beispiel: Ventil
(Durchflusskanal, Gewinde) als festes Teil, ein Würfel als Bauraum, aus dem Rippen entstehen. Befund und Zahlen:
[33](33_entscheidungen_messwerte.md) „TO2“.

### Heute (v5.3.2)

* `check_supported` lehnt **jeden** Kontakt ab, auch „verbunden“. Eine Baugruppe **ohne** Kontakt läuft durch: dann werden
  alle Bauteile optimiert, sie sind aber nicht miteinander verbunden (Solver-Warnung „Baugruppe ohne Kontakt“).
* Optimierung: Werkstoff je Bauteil wirkt schon (`elem_base = mat_of_part[cell_part]`, `make` übergibt alle Netze und
  Werkstoffe), der Filter mischt Bauteile nicht (`density_filter_gitter(part=cell_part)`).
* Kontroll- und Formrechnung: `make_shape` nur mit **einer** Fläche und dem **ersten** Werkstoff, `verify`/`smoothed_check`
  mit `self.material` – bei zwei Werkstoffen falsch.
* Volumen und Zielvolumen zählen alle Zellen (auch die eines festen Teils).

### Rollen je Bauteil

| Rolle | Rechnung | Dichte | Zielvolumen |
|---|---|---|---|
| optimieren (Bauraum) | ja | Entwurf | zählt (Zielvolumen = Anteil **des Bauraums**) |
| fest | ja, trägt mit | immer 1 | zählt nicht |
| Sperrbereich | nein (Voxel des Teils fallen aus dem Topologie-Netz) | – | zählt nicht; Bauraum-Zellen darin Dichte 0 |

Mindestens ein Teil „optimieren“; Lager/Lasten dürfen auf festen Teilen liegen (die Lagerzone `fixed_cells` gilt wie
bisher, auf festen Teilen ist sie ohnehin 1). Altprojekte: ohne Angabe sind alle Teile „optimieren“ (Verhalten wie heute).

### Kopplung

* Kontakt „verbunden“ (Penalty, linear, eine Lösung je Iteration) wird zugelassen und an `make`/`make_shape` übergeben
  (heute `contacts=[]`). Andere Kontaktarten: Meldung „Topologie: nur verbundene Bauteile“ (reibungsfrei, Reibung: nicht
  linear, Kontaktzustand wechselt zwischen Iterationen → Empfindlichkeit unstetig, je Iteration mehrere Kontaktrunden;
  später). „Ohne Abheben“ ist im Rapid-Kern ebenfalls eine reine Penalty-Kopplung – möglich, aber nicht verlangt; später.
* **Überlappung Bauraum/festes Teil/Sperrbereich:** Der Kontakt sucht Gegenpunkte auf den Oberflächen. Steckt das Ventil
  im Würfel, liegt die Ventiloberfläche im Würfel-Inneren, weit weg von der Würfeloberfläche → keine Kopplung. Deshalb baut
  ein „Topologie-Modell“ vor der Rechnung den Bauraum neu: **Bauraum − feste Teile − Sperrbereiche** (Boolesche Differenz,
  `geometry_edit._boolean`), danach berühren sich die Teile flächig und der verbundene Kontakt wird für die Berührflächen
  automatisch angelegt (`detect_contact_pairs`, wie beim Anlegen einer Baugruppe). STL-Teile ohne CAD-Körper: Zellen im
  festen Teil/Sperrbereich werden im Voxelnetz ausgeblendet (Dichte 0, kein Entwurf), Meldung, dass die Kopplung dann nur
  an sich berührenden Oberflächen wirkt.

### Wandstärke: gemeinsamer oder getrennter Körper (Schalter)

* **gemeinsamer Körper (Standard):** Mindest- und Maximalwand gelten für Bauraum ∪ feste Teile. Filter/Dehnung laufen über
  die Bauteilgrenze (`GitterFaltung` ohne `teile`, feste Zellen mit Wert 1, aber keine Keime – sonst wüchse das Ventil
  dicker). `_randnah` arbeitet schon heute auf allen Zellen des Gitters, also darf ein Keim direkt am festen Teil liegen
  (Rippen setzen an). Maximalwand: Kugeln nur um Entwurfszellen; die Wand des festen Teils selbst wird nicht begrenzt
  (Nachweis ohne feste Zellen, `wandstaerke_pruefen(ausnahme=fest)`), eine Rippe längs einer dicken Ventilwand zählt mit.
* **getrennte Körper:** wie heute je Teil (Filter, Dehnung, Randabstand je Teil); am Übergang darf Bauraum-Wand +
  Ventilwand zusammen bis zur doppelten Maximalwand dick sein.
* Doppelte Zellen (gleicher Gitterplatz in zwei Teilen) sind nach der Differenz selten; für „gemeinsam“ gilt: feste Zelle
  gewinnt. Zahl wird im Test gemessen.

### Wandstärke je Fläche (Machbarkeit zuerst)

Ausgewählte Flächen bekommen eigene min/max in einer Zone (Abstand ≤ eigener Radius + 1 Voxel). Mindestwand: Dehnung mit
zwei Kugeln, je Zelle die der Zone (`rt = wo(zone, D_lokal, D_global)`); Maximalwand: Kugelbedingung je Zone eigener
Radius. Am Zonenrand gilt nur der kleinere Wert sicher – Nachweis je Zone (`out["wand"]["zonen"]`); hält die Garantie in
der Zone nicht (Anteil dünner/dicker > 0), wird das ehrlich gemeldet und auf „nur Mindestwand je Fläche“ begrenzt.

### Datenformat (für TO3 und Projektdatei)

```
projekt["topologie_baugruppe"] = {
    "rollen": ["optimieren" | "fest" | "sperr", …],       # je Bauteil in Reihenfolge cad_parts
    "wand_modus": "gemeinsam" | "getrennt",                  # Standard "gemeinsam"
    "wand_flaechen": [{"teil": i, "flaechen": [Flächen-Ids], "min": mm | None, "max": mm | None}, …]
}
```

`run_topology(…, baugruppe=dict)` nimmt dasselbe dict (ohne Angabe: `self.topologie_baugruppe`, Projektschlüssel
`topologie_baugruppe`); Python `Projekt.topologie(…, baugruppe=dict)`. `optimize`/`optimize_stress` bekommen
`rolle=np.array je Zelle` (`ZELLE_OPT` 0, `ZELLE_FEST` 1, `ZELLE_LEER` 2) und `wand_gemeinsam=bool`; `verify`/
`smoothed_check`/`optimize_stress` `feste=[(Netz, Werkstoff)]`. Rechenmodell: `topologie_modell(cad_parts, rollen,
contacts, mats, vox)` (Netz ohne Sperrbereich-Teile, Bauteilnummern `a2n`, Verbund Bauraum–fest automatisch, Bauraum-Zellen
in festen Teilen/Sperrbereichen leer). `wand_flaechen` wird gespeichert, aber noch nicht ausgewertet. Ergebnis:
`out["rolle"]`, `out["volumen_bauraum"]`, `out["baugruppe"]` (rollen, meldungen). Fehlt der Schlüssel und gibt es keinen
Kontakt, ist alles wie bisher (Einzelteil bitgleich: `rolle=None`). Test `tests/test_topopt_baugruppe.py`.

## Ab v5.3.4: Bedienung für Baugruppen (TO3)

Hat das Modell mehr als ein Bauteil, öffnet „Topologie“ zuerst das Fenster **„Baugruppe festlegen“**
(`src/ui/topologie_baugruppe.py`, Klasse `BaugruppeFenster`), danach das gewohnte Optimierungsfenster. „Abbrechen“ beendet den
Ablauf ohne Änderung; „Weiter zur Optimierung“ speichert die Angaben in `topologie_baugruppe` (mit dem Projekt, Änderungsmarke).

* **Bauteile:** Tabelle mit Bauteilname, Rolle (optimieren = Bauraum, fest = bleibt und trägt mit, Sperrbereich = bleibt leer)
  und Werkstoff (nur Anzeige; ändern im Modellbaum). Im 3D-Bild blau = optimieren, grau = fest, rot = Sperrbereich.
* **Wände:** Schalter „gemeinsamer Körper“ / „getrennte Körper“ mit zwei kleinen Erklärbildern.
* **Wandstärke je Fläche:** Flächen im 3D-Bild anklicken (Strg + Klick für mehrere), „Gewählte Flächen hinzufügen“ legt eine
  Zeile je Bauteil an, kleinste und größte Wandstärke eintragen (0 = keine Vorgabe), „Zeile entfernen“. Die Flächen der Liste
  erscheinen orange. **Stand v5.3.4: wird gespeichert, wirkt in der Rechnung noch nicht** (TO2 offen); die Prüfliste sagt das.
* **Prüfliste** (`pruefliste`, reine Funktion, laufend sichtbar): Fehler sperren „Weiter“ – kein Bauteil „optimieren“; Kontakt
  nicht „Verbund“; Wand je Fläche leer, kleinste > größte oder kleiner als zwei Voxel. Hinweise – keine Kontakte; Wand an
  Bauteil ohne Rolle „optimieren“; Wand je Fläche noch ohne Wirkung.
* **Ergebnis:** feste Bauteile grau neben der farbigen Form des Bauraums; der Bericht nennt die Rollen und die Meldungen aus
  `out["baugruppe"]`. **Export** STL/STEP: bei festen Teilen fragt das Programm „Vereinigt (Form + feste Bauteile)“ oder „Nur das
  optimierte Teil“ (Python: `save_topology_stl(pfad, umfang="vereinigt"|"optimiert")`).
* Offen aus TO2 (nur berücksichtigt, nicht Besitz von TO3): Wandstärke je Fläche in der Rechnung, Maximalwand in Baugruppen,
  Zeit je Iteration mit Verbund, „Form nachrechnen“ verliert feste Teile.

Test: `tests/test_topopt_ui.py` (Prüfliste, Fenster, Ablauf, Anzeige, Export).

## Ab v5.3.5: 3D-Druck ohne Stützen, Drehmuster, lineares Muster (TO4)

Neue Fertigungsbedingungen in `topopt.Fertigung` (Argumente `druck`, `ueberhang`, `drehung`, `muster`), im Fenster in der
Gruppe „Fertigung“ (Felder „Muster“ und „3D-Druck ohne Stützen“), Python `p.topologie(…, druck=(0, 0, 1), ueberhang=45,
drehung=((0, 0, 1), 6), muster=((1, 0, 0), 4))`. Nur Voxel/GPU, kein CalculiX.

* **3D-Druck ohne Stützen:** Aufbaurichtung (gitterparallel) und flachster Überhang α von der Platte aus (Standard 45°).
  Schicht für Schicht von der Platte aus ρ_i = min(ρ̃_i, max ρ_j über die tragenden Zellen der Schicht darunter); tragend sind
  Zellen mit Querabstand ≤ Schichthöhe / tan α (45°: die Zelle darunter und ihre vier Kantennachbarn). Getragen gelten: unterste
  Schicht, Zellen ohne Bauraum darunter (Bauraumrand = gegebene Geometrie) und feste Zellen (Lager/Lasten). Wie die Entformung
  ist ρ_i gleich einem ρ̃_j (Quelle gemerkt, Ableitung als Subgradient), monoton, mit Projektion gegen Grau. Nachweis
  `out["fertigung"]["ueberhang"]` = Anteil Materialvoxel ohne tragende Materialzelle darunter; die Meldung nennt ihn.
  Nicht zusammen mit Entformung, Symmetrieebene quer zur Druckrichtung, Drehachse quer oder Muster entlang der Druckrichtung
  (klare Meldung).
* **Drehmuster:** n-fach (2…360) um eine Gitterachse durch die Bauraummitte. Jede Zelle wird in den ersten Sektor gedreht; Zellen,
  die dort auf dieselbe Zelle fallen, bilden eine Gruppe und bekommen ihr Mittel (linear, symmetrisch, wie die Extrusion).
  Bei n ≠ 2, 4 rundet das Gitter (Abweichung ≤ ½ Voxel); Zellen ohne gedrehtes Gegenstück im Bauraum zählt die Meldung.
* **Lineares Muster:** n gleiche Abschnitte entlang einer Gitterachse (Abschnittslänge = Bauraumlänge / n, gerundet auf
  Voxel, mindestens 2 Voxel); Gruppe = gleiche Lage im Abschnitt. Lager/Lasten werden in alle Abschnitte übertragen
  (fix_abschluss), wie bei Symmetrie.

Messung T02 (Kragbalken, Auflösung 50, Zielvolumen 50 %, `tests/test_topopt_to4.py`, 97 s gesamt):

| Bedingung | Überhang (Aufbau +Z, 45°) | u Kontrollrechnung | Iterationen | Zeit |
|---|---|---|---|---|
| keine | 12,8 % der Materialvoxel | 1,933 mm | 48 | 18 s |
| 3D-Druck +Z, 45° | 0 % | 1,413 mm (Schwarz-Weiß dank Projektion) | 87 | 34 s |
| Drehmuster 2-fach um X | – | 2,096 mm (+8,4 %), Abweichung vom Muster 0 | 47 | 18 s |
| lineares Muster 2× entlang X | – | 1,620 mm, Abweichung 0 | 39 | 15 s |

Bei den Mustern ohne Wandstärke bleibt der Grauanteil hoch (71–75 %, wie bei Symmetrie/Extrusion ohne Projektion).

**Zusammenhang der Form (ab v5.3.5, Befund des Nutzers):** Ohne Projektion blieb das Ergebnis grau; die Form (Schwelle 0,5)
zerfiel dann – T02 in zwei Teile, Lager und Last nicht verbunden, die Kontrollrechnung meldete trotzdem Zahlen. Seitdem:
**immer Projektion** (Schwarz-Weiß, Grau ~1 %; Zeit etwa ×1,5–1,7: T02 30 s statt 18 s, dafür 31 % steifer) und
`form_zusammenhang` am Ende von `optimize`: lose Teile ohne Lager/Last werden entfernt (Meldung nennt die Voxel); liegen Lager
und Lasten in getrennten Teilen, meldet das Programm „ACHTUNG: Die Form zerfällt …“ mit Abhilfe und rechnet keine
Kontrollrechnung. Baugruppen (Rollen) vorerst ohne diese Prüfung. Die Tabelle oben ist der Stand vor dieser Änderung;
danach: ohne 1,327 mm / Druck 1,417 mm / Drehmuster 1,327 mm / Muster 1,495 mm, alle ein Teil, Grau 1 %.

**Später (TO4, ehrlich zurückgestellt, Wochenlimit des Nutzers):**
* Verformungsgrenze (höchstens x mm an einer Fläche): braucht je Iteration eine zweite Rechnung (Gegenlast an der Messstelle) und
  das vorhandene MMA mit Nebenbedingung; Zeit je Iteration etwa ×2; Aufwand mittel bis hoch.
* Gewicht-Steifigkeit-Reihe (mehrere Zielvolumen mit Warmstart): Rechenkern kann `x0` schon; offen ist die Ablage jeder Stufe
  als wählbare Variante und die Tabelle im Fenster.
* Außenhaut fester Dicke am Bauraumrand: über `fix` aus `_randnah` billig im Kern, Fenster und Wechselwirkung mit
  Mindestwand (Rand wird dort leer gesetzt) noch nicht geklärt.

## Ab v5.3.60: Benchmark, Geschwindigkeit, Baugruppen-Reste (TO5)

* **Benchmark Kragscheibe (RG-07):** Seit v5.3.5 projiziert die Steifigkeitsoptimierung immer schwarz-weiß (Form hängt
  zusammen). Die schwarz-weiße Form ist bei 50 % Volumen steifer als die graue Form des Literaturverfahrens: 107,56 J
  (−6,22 %) statt 114,96 J (+0,23 %, ohne Projektion, Zahl für Zahl wie v4.2.14). `tests/test_topopt_benchmark.py` rechnet
  deshalb zwei Läufe: Literaturverfahren (`optimize(projektion=False)`) gegen 114,7 J ±5 %, Programmweg höchstens +5 % und
  zusammenhängend (Entscheid, Variante A). Das Programm rechnet unverändert mit Projektion.
* **Dichtefilter per FFT:** `GitterFaltung(fft=True)` für `density_filter_gitter` (Kugeln der Wandstärken bleiben direkt, die
  Dehnung braucht exakte Nullen). Gleiche Werte (relativ 1,4·10⁻¹⁵), Filteraufruf 0,43 → 0,064 s bei 160 000 Voxeln. Die
  Volumensuche ruft den Filter ~25–54-mal je Iteration auf: Benchmark mit Projektion 1385 → 392 s (20 → 5,7 s je Iteration),
  Ergebnis gleich (107,56 J, 69 It.). Kleine Modelle (< 10 000 Voxel) merken kaum etwas.
* **Baugruppen, Zellen am selben Gitterplatz:** An der Grenzfläche liegen Randzellen des festen Teils und des Bauraums am selben
  Platz. Zusammenhangsprüfung des Abschlusses (`_abschluss_mindest`) und Maximalwand-Bedingung zählen den Platz jetzt als Material,
  wenn das feste Teil dort ist (vorher überschrieb die leere Bauraum-Zelle den Block: Schwelle t fiel bis 0,05, Form 42–63 % zu
  dick). Getrennte Körper: Nachweis dicker 0 %; gemeinsamer Körper: 10,7 % (offen, am festen Teil).
* **Baugruppen mit Verbund schneller:** die Multigrid-Hierarchie wird bei gleicher Struktur nur mit neuen Zahlen erneuert, auch mit
  Kontaktzeilen (`GeometricMultigrid.update_numbers`, danach `update_contact`): 0,79 → 0,56 s je Iteration (ein Körper 0,24 s);
  der Rest ist der PCG (39 statt ~12 Schritte mit Verbund), offen.
* **„Form nachrechnen“ bei Baugruppen:** übernimmt Form (Werkstoff des Bauraums) und die festen Teile unverändert, legt den
  Verbund Form–festes Teil an und nummeriert Lager/Lasten um (`form_abbild`); „Original wiederherstellen“ und Rückgängig stellen
  die Teilnummern zurück. Prüfung `test_topopt_baugruppe` a (Verschiebung +2,33 % gegen die Kontrollrechnung).
* Offen: Wandstärke je Fläche wirkt in der Rechnung noch nicht (Daten werden gespeichert, das Fenster meldet es).

## Form exportieren (UB2, v5.3.101, N147)
Außer dem Pfeilmenü am Knopf „Topologie“ gibt es „Form exportieren …“ im Ergebnisfenster nach der Optimierung (STEP facettiert oder STL, Dateityp nach Dateiname; danach wieder die Auswahl Nachrechnen/Schließen) und den allgemeinen Knopf „Modell (STEP)“, der bei vorhandener Form nachfragt. Funktion `topologie_form_exportieren` (fenster/topologie.py).
