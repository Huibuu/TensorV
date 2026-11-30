# 38 – Submodell (Detail-Zoom, `src/physics/submodel.py`, ab v3.11.0)

[← Hauptdokument](00_INDEX.md)

Kleine Kerben treiben das Netz auf das ganze Bauteil: Im Validierungsfall H3 (Bohrung Ø 1 mm in einer Platte
100 × 100 × 1 mm) liegen bei 1,3 Mio. Voxeln nur 4 Voxel über den Kerbradius (−12,9 %), auch 5 Mio. Voxel reichen
nicht für ±5 % (−7,6 %). Das Submodell rechnet nur einen Kasten um die Kerbe fein neu (Roadmap I2.4).

## Ablauf (`solve_submodel`)

1. **Geometrie:** jedes Bauteil ∩ Kasten (build123d, `cut_parts`), Anzeige-Tessellierung wie beim Import.
2. **Netz:** `create_voxel_mesh` mit Randzellen, Auflösung = Voxel entlang der längsten Kastenkante.
3. **Schnittflächen:** ebene Flächen des Ausschnitts auf einer Kastenwand, die **nicht** auf einer Fläche des
   Originalbauteils liegen (sonst z. B. die freie Plattenoberseite, die zufällig auf der Kastenwand liegt), bekommen
   die Verschiebungen der Grobrechnung vorgegeben: Randbedingung `displacement` mit `u_field` (Funktion der
   Knotenlage) – interpoliert mit den Ansatzfunktionen des Grobnetzes (`VoxelFieldMapper`), knapp außerhalb vom
   nächsten Knoten. Im Solver: `constr_C += 1`, `constr_b += u(x)` je Knoten.
4. **Randbedingungen des Gesamtmodells:** Teilflächen, die auf einer Fläche einer Randbedingung liegen
   (`_lies_on`: Abstand von Mittelpunkt und Kantenmitte < 1e-5 mm), übernehmen sie – Lager, Verschiebungen und Druck
   direkt, Kräfte (Vektor/Normal) nach dem Flächenanteil im Kasten. Nicht übertragen (Bericht): Drehmoment,
   Remote-Last, Lagerlast, Schraubenvorspannung, Punkt-/Kantenlast – der Kasten soll sie nicht schneiden.
   Schwerkraft wird übernommen.
5. **Lösen** wie im GUI (`WarpSolver` mit Randzellen und CAD-Netz der Ausschnitte).

Grenze (wie in jedem Submodell): Die Grobrechnung muss am Kastenrand stimmen – der Kasten soll einige Kerbradien groß
sein und nicht durch Lasteinleitungen, Kontakte oder andere Kerben gehen.

## Bedienung

**Seit v4.3.0 (B2, Nutzertest 24.10.: „unklar, was und wo gerechnet wird, keine grafische Anzeige, nur eine kryptische
Meldung“):** Knopf **Submodell** (Reiter Ergebnisse, Gruppe Nachrechnen, nach dem Rechnen; Pfeil: Submodelle ein-/ausblenden, löschen) öffnet seit v5.1.0 ein **kleines, nicht modales Werkzeugfenster** unten links (nur Voxelzahl, Speicherbedarf, Rechnen/Abbrechen; Kastenmaße als Zahlen eingeklappt, Erklärung hinter „?“) und zeigt den
Kasten **als 3D-Objekt im Hauptfenster** (`_Kasten3D`, `fenster/submodell.py`):
* *Kasten mit Griffen:* blauer Rahmen (`vtkBoxWidget`): Kugel an einer Seite ziehen = Seite verschieben (Größe ändern),
  Mittelkugel oder Rahmen ziehen = ganzen Kasten verschieben. Die Zahlenfelder (von/bis je Achse) folgen dem Griff
  und umgekehrt (`_griff`, `setze`); vorbelegt aus `_submodel_proposal` (Vorschlag unten). Im **gedrehten Gitter** gibt es keine
  Griffe (der gerechnete Kasten ist dort der achsparallele Kasten im Rahmen, `_kasten_im_rahmen`): nur die Umrandung, Eingabe per Zahlen.
* *Schnittflächen farbig:* die Wandstücke des Kastens, hinter denen Material liegt, **orange** (`_kasten_schnittflaechen`: je
  Wand ein Raster, Mittelpunkte ein Viertel Voxel in den Kasten hinein gegen die Belegung des Voxelnetzes des Gesamtmodells
  geprüft, `_voxel_belegung`; nach dem Loslassen des Griffs 150 ms später neu). Das sind die Flächen, auf denen das Submodell
  die Verschiebungen der Gesamtrechnung vorgibt (Vorschau: die Belegung stammt vom groben Netz, die tatsächlichen
  Schnittflächen bestimmt der Verschnitt mit dem CAD beim Rechnen).
* *Erklärung im Dialog:* „… rechnet den Kasten feiner nach – am Kastenrand mit den Verschiebungen der Gesamtrechnung“, Farblegende,
  Hinweis zur Größe (einige Kerbradien, nicht durch Lasteinleitungen oder Kontakte), darunter Voxelkante und Kastenmaße
  (`pruefen`); „Rechnen“ ist gesperrt, solange „bis“ ≤ „von“.
* *Fortschritt:* „Rechnen“ schließt den Dialog und zeigt das Fortschrittsfenster wie bei der Gesamtrechnung
  (`_submodell_rechnen_gui`: `SolveProgress` „Submodell“, Phase „Kasten ausschneiden und vernetzen“, dann die Phasen und das
  Konvergenzdiagramm des Solvers; „Rechnung abbrechen“ möglich, Fehler als Meldung). `run_submodel(..., progress=None)` – die
  Python-Schnittstelle rechnet unverändert ohne Fenster.
* *Ergebnis im 3D-Fenster* (`_submodell_zeigen`): Oberfläche des feinen Netzes mit **eigener Farbskala** (Von-Mises, Balken unten
  in der Mitte „Submodell n: Von-Mises (MPa)“, Skala 0 … Maximum des Submodells, Anzeigeeinheit), blauer Kastenrahmen, das **Gesamtmodell
  blass** (Deckkraft 0,15, `_submodell_blass`; Haken aus → wieder wie am Schieber). Seit v5.1.0 wird das Ergebnis auf der **geschnittenen CAD-Fläche** gezeigt (nicht als Voxeltreppe), die Max/Min-Fähnchen gehören zum sichtbaren Submodell, die Schnittebene schneidet auch das Submodell, und vor dem Rechnen warnt eine Prüfung des freien GPU-/Arbeitsspeichers (rot = „Rechnen“ gesperrt, mit Angabe der höchsten sinnvollen Voxelzahl).
* *Gemeinsame Skala und Legende (UA3, Nutzeraudit U02):* Zeigt das Gesamtmodell Von-Mises, teilen Gesamtmodell und alle sichtbaren
  Submodelle **eine** Farbskala und **eine** Legende (`_submodell_skala`): unten wie das Gesamtmodell, oben das größere der
  beiden Maxima (das feine Netz hat an Kerben höhere Spitzen als das grobe; sonst würden sie am oberen Rand abgeschnitten). Die
  Legende des Gesamtmodells gilt dann auch für das Submodell, die eigene Submodell-Legende entfällt. Die Zahlenfelder der Skala
  folgen dem gemeinsamen Bereich; ein eigener Bereich des Nutzers („Skala fest“) gilt für beide. Zeigt das Gesamtmodell eine andere
  Größe (Verschiebung, Sicherheit …) oder ist kein Submodell sichtbar, gilt wieder die eigene Skala des Submodells (0 … Maximum) mit
  eigener Legende; das Submodell rechnet nur Von-Mises.
* *Warum Gesamtmodell und Submodell verschiedene Werte zeigen (U02):* (1) Das Submodell ist feiner vernetzt – Spannungsspitzen an
  Kerben, Rundungen und Lagerrändern werden erst dort aufgelöst, das grobe Gesamtmodell unterschätzt sie (Messung H3: Kerbscheitel
  Submodell ±5 %, Gesamtmodell darunter, siehe „Messungen“). (2) An der Kastenwand gibt das Submodell die **Verschiebungen** des
  Gesamtmodells vor, nicht die Spannungen: abseits der Kerbe stimmen beide überein (Test: ±5 %), nahe der Wand kann das gröbere
  Verschiebungsfeld kleine Unterschiede erzwingen (Kasten mindestens einige Kerbradien groß wählen). (3) Früher hatte jedes Submodell
  eine eigene Skala 0 … eigenes Maximum – gleiche Farben bedeuteten dann verschiedene Spannungen; das ist mit (a) behoben.
  Quantitativ vergleicht das Fenster „Vergleich Grob/Fein …“ Maximum und Pfad.
* *Netz des Submodells (UA3, U03):* im Ergebnisbaum unter „Submodell n“ die Zeile **„Netz des Submodells zeigen“** (Haken, zunächst aus):
  Voxelnetz des Submodells als Kantenbild (`sm_netz_<n>`), nur in der Auswertung und solange das Submodell sichtbar ist; Voxelkante steht
  in der Zeile darüber.
* *Eintrag im Auswertungsbaum* statt Meldungsfenster: „Submodell n: max. Von-Mises …“ mit Haken (zeigen/verbergen) und Unterzeilen
  (Kasten, Voxelzahl und Kante, Bericht der übertragenen Randbedingungen, ggf. Variante). Doppelklick auf den Eintrag oder auf
  „Vergleich Grob/Fein …“ öffnet das Vergleichsfenster; ein neues Gesamtergebnis (anderes Netz/neue Rechnung) verwirft alle
  Submodell-Einträge (`_submodell_alle_entfernen`, aus `_invalidate_results`).
* *Vergleich Grob/Fein* (`_submodell_vergleich`, nicht modal): größte Von-Mises-Spannung im Kasten – Gesamtmodell (Knoten innerhalb
  des Kastens) gegen Submodell, Abweichung in % – und ein Diagramm beider Kurven auf einem Pfad vom Ort des Submodell-Maximums durch
  die Kastenmitte zur gegenüberliegenden Kastenwand (`_submodell_vergleichswerte`; fein: `VoxelFieldMapper` des Submodells, grob:
  `path_values`; außerhalb des Materials ohne Werte). Die Vergleichswerte liegen als `dialog.vergleich` vor.

Der **Rechenweg ist unverändert** (`solve_submodel`, Doku oben); `tests/test_submodell.py` rechnet wie bisher (H3 ±5 %, Variante,
Vergleichsfenster), dazu neu die Prüfungen der Oberfläche (Dialog, Griff ↔ Zahlenfeld, Schnittflächen, Fortschritt zu, Eintrag im Baum,
Deckkraft, Haken, Vergleich, Verwerfen). Bilder: `tests/screenshots/b2_submodell_kasten.png`, `…_ergebnis.png` (nicht im Repository).

Voreinstellung (bis v4.2.x der einzige Dialog): Kasten (von/bis je Achse, vorbelegt mit einem Würfel von 10 %
der Modelldiagonale um das Von-Mises-Maximum) und Voxel entlang der längsten Kastenkante (Standard 64).
**Vorschlag am grob aufgelösten Kerbradius (ab v4.2.8, `_submodel_proposal`):** Meldet die Auswertung den Hinweis
`radius_grob` (Radius unter 8 Voxeln, [32](32_warnungen.md)), liegt der Kasten um die höchste Spannung an diesem Radius
(halbe Kante `SUBMODEL_HALF_RADII` = 4 Radien, im Modell beschnitten) und die Auflösung ergibt
`SUBMODEL_VOXELS_PER_RADIUS` = 16 Voxel über den Radius (64 … `SUBMODEL_MAX_RESOLUTION` = 400). H3: Kasten
0…2 × 0…2,5 × 0…1 mm, Auflösung 80, 157 728 Voxel, Scheitel **+0,01 %** in 1,9 s (Gesamtmodell −12,93 %; dasselbe
Gesamtmodell mit 8 Voxeln/R bräuchte 10,2 Mio. Voxel, 68 s). Der Hinweistext nennt das Submodell als Abhilfe. Das Ergebnis
wird – bei gespeichertem Projekt – als Variante „Submodell n“ abgelegt (Aufbau mit `submodel: {box, resolution,
report}`) und lässt sich im Vergleichsfenster neben dem Gesamtmodell ansehen; Voxel, Maximum und
den Bericht der übertragenen Randbedingungen nennt der Eintrag im Auswertungsbaum (bis v4.2.x ein Meldungsfenster). Python: `Ergebnis.submodell(kasten, aufloesung)` ([37](37_python_schnittstelle.md)).

**Gedrehtes Gitter (ab v4.2.17):** `run_submodel` legt die Variante im Rahmen ab (Meta `grid_R`), gibt das Ergebnis aber im
Modellsystem zurück – die Solver-Schlüssel (`nodal_stress_xx` …, `displacements`) per `GF.ergebnis_ins_modell`, die Anzeigenamen im
Voxelnetz (`Spannung XX (MPa)` …, Dehnungen) per `komponenten_ins_modell` *nach* der Ablage. Bis v4.2.16 standen die
Anzeigenamen im Rahmen neben Modellwerten der Solver-Schlüssel, `SubmodellErgebnis.werte_an` lieferte je nach Name verschiedene
Systeme. Jetzt liefert es für beide Namensarten dieselben Werte (Modellsystem; auch der Verformungsvektor „Verschiebung“ des
Netzes wird in `werte_an` gedreht). Test: `tests/test_grid_frame.py` (gedrehter Balken, Submodell um die Balkenmitte).

**Gesamtmodell und Submodell auf einem Pfad (ab v3.12.0):** Gesamtmodell ebenfalls als Variante speichern, beide im
Vergleichsfenster anhaken, Knopf „Pfad“, zwei Punkte per Rechtsklick ([15](15_varianten_vergleich.md)). Das Submodell
hat nur im Kasten Werte. H3, Pfad vom Kerbscheitel (0; 0,5; 0,5) nach (0; 5; 0,5): Scheitel Submodell −0,03 %,
Gesamtmodell −12,93 %; bei y = 2…2,8 mm stimmen beide auf 0,04 % überein – der Kasten war groß genug.

![H3: Gesamtmodell gegen Submodell](bilder/v3120_pfad_vergleich_h3.png)

## Messungen (H3, Soll 30,003 MPa nach Heywood)

| Rechnung | Voxel | Voxel über den Kerbradius | σxx am Scheitel | Abweichung | Zeit |
|---|---|---|---|---|---|
| Gesamtmodell (Validierung) | 1 279 920 | 4 | 26,124 MPa | −12,93 % | 8,6 s |
| Gesamtmodell nachgerechnet | 5 Mio. | 8 | – | −7,63 % | – |
| Submodell Kasten 0…3 × 0…3 mm, 48 Voxel | 36 144 | 8 | 30,047 MPa | +0,15 % | 0,6 s |
| Submodell Kasten 0…3 × 0…3 mm, 96 Voxel | 288 800 | 16 | 29,992 MPa | −0,04 % | 1,9 s |
| Submodell Kasten 0…2 × 0…2 mm, 64 Voxel | 124 960 | 16 | 30,003 MPa | ±0,00 % | 1,4 s |
| erster Versuch (Oberseite fälschlich als Schnittfläche festgehalten) | 288 800 | 16 | 30,015 MPa | +0,04 % | – |

Test: `tests/test_submodell.py` (Kasten 0…3 mm, 96 Voxel, ±5 %; 2 Schnittflächen, 3 Lager übernommen, Variante).
