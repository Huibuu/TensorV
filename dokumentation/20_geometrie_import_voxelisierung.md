# 20 – Geometrie: Import, Auflösung, Voxelisierung

[← Hauptdokument](00_INDEX.md)

## STEP-Import (`src/geometry/importer.py`)

| Funktion | Zweck |
|---|---|
| `load_step_parts(path)` | `build123d.import_step` → `shape.solids()` (kein Solid → ganze Form). Je Solid: `export_stl(tolerance=0.01, angular_tolerance=0.1)` in eine Temp-Datei, `pv.read` → `{"name": "Bauteil_i", "shape": Solid, "mesh": PolyData}` |
| `part_from_solid(name, solid)` | Bauteil-Dict `{"name", "shape", "mesh"}` aus einem Solid (gleiche Tessellierung wie beim Import); genutzt von `load_step_parts` und „Geometrie anpassen“ ([18](18_geometrie_anpassen.md)) |
| `face_to_polydata(face)` | eine B-Rep-Fläche als PyVista-Netz (über Temp-STL) – für Auswahl/Hover/BC-Anzeige |

Die Bauteilnetze (`mesh`) dienen für Anzeige, Voxelisierung, Innen/Außen-Tests und Cut-Cells. Die B-Rep-Formen (`shape`)
für Flächenauswahl, Hashes, Normalen und den Modell-Austausch.

### `MainWindow.on_import_cad(file_path=None, parts=None)`
* ohne Pfad: Dateidialog; `parts` = bereits geladene Bauteile (Modell-Austausch, verhindert doppeltes Laden)
* **hängt an** (Baugruppe aus mehreren Importen möglich); ersetzt nicht – dafür „Neues Projekt“, „Modell austauschen“
  oder „Geometrie anpassen“
* je Bauteil: Solid-Actor (`#dcdcdc`, smooth shading) + Kanten-Actor (Merkmalskanten 30°), ggf. mit Schnittebene; Baumeintrag „Bauteil: …“
* Kamera zurücksetzen, `apply_resolution_preset()`, `update_voxel_estimate()`
* `CustomStyle` erzeugen und setzen ([10](10_main_window.md)), LOD-Observer, Flächenindex für Hover vorbereiten
* Baumeintrag mit Dateiname (Daten `"cad"`), CAD-Deckkraft 10

## Auflösung

* **Voxel anzahl** (`res_spinbox`, 8…3000) = Anzahl Voxel entlang der **längsten** Kante des Hüllquaders.
* **Preset** (`apply_resolution_preset`): Ziel-Gesamtzahl N aus `RESOLUTION_PRESETS` →
  Kante `pitch = (V_Bauteile / N)^(1/3)` → Auflösung `= round(längste Kante / pitch)`. Volumen aus `shape.volume`
  (Rückfall Netzvolumen). Ohne Bauteil: 48/80/128/200/300.
* `update_voxel_estimate`: geschätzte Voxelzahl `V / pitch³` und GPU-Bedarf (Label ist ausgeblendet).

## Voxelisierung (`src/geometry/voxelizer.py`)

### `create_voxel_mesh(polydata, resolution, partial_cells=False, part_meshes=None) → (voxel_mesh, pitch)`
Baugruppe (`part_meshes` mit ≥ 2 Netzen): jedes Bauteil eigene Voxel/Knoten im gemeinsamen Gitter
(`_voxelize_parts`, Zell-Arrays `part_id` und `fill`) – Details [25](25_kontakt.md#1-bauteile-trennen-voxelizer).
Ein Bauteil: `_single_part` (zusätzlich `part_id` = 0, `fill`).

1. `pitch = max_extent / resolution`
2. `_base_grid(polydata, pitch)`: Binärmaske `polydata.voxelize_binary_mask(spacing=pitch)` (PyVista-Stencil,
   dieselbe Maske, die `polydata.voxelize` intern nutzt) → alle Voxel, deren **Mittelpunkt innen** liegt, direkt als
   Gitterindizes `ijk ≥ 0` mit Ursprung (kleinste Ecke) und Kantenlängen `h`. PyVista rundet die Zellanzahl je Achse →
   **Voxel sind i. A. Quader**, nicht Würfel (der Solver liest die echten Kanten mit `get_voxel_spacing`).
   Bis v3.0.3: `polydata.voxelize()` → `threshold()` → UnstructuredGrid → wieder in Indizes zurückgerechnet
   (`_grid_of`, h aus float32-Punkten). Gleiche Voxel, gleicher Ursprung; h jetzt exakt (Unterschied ~1e-6 relativ –
   bei Flächen genau auf Probepunkt-Ebenen kann das einzelne Randvoxel-Füllanteile verschieben, Referenzhalterung: 16 von 2,6 Mio.
   Randvoxeln mehr). Referenzhalterung,6 Mio. Voxel: 1,7 s → 0,2 s.
3. leer → `ValueError`
4. `partial_cells=True` (Cut-Cells, Standard) → Randschicht (`_partial_ijk`), danach **ein** Netzaufbau
   (`_build_cells`) in Morton-Reihenfolge

### Sich durchdringende Bauteile und Verbund mit Versatz (KB1, v5.3.35)
- **Loch im Ergebnis (Doku 59 N19):** `_base_grid` voxelisiert die vereinigte Oberfläche aller Bauteile; deren Innen/Außen-Maske
  zählt Durchstoßpunkte. Wo zwei Bauteile sich durchdringen (Stange ohne Bohrung im Block), liegt ein Mittelpunkt in zwei
  geschlossenen Flächen → „außen“, keines der Bauteile bekam dort Voxel (Prüfbaugruppe: 1144 Flächenpunkte ohne Ergebnis).
  `_ueberschneidung_ergaenzen` prüft je Paar überlappender Bauteilquader die Gitterpunkte im Überlappungsquader gegen beide
  Bauteile (GPU, `_inside_mask`) und ergänzt Mittelpunkte in ≥ 2 Bauteilen; beide Bauteile bekommen dort Voxel. Ohne
  Durchdringung bleibt das Gitter bitgleich. Ausnahme: Bauteilpaare mit Gleit-Kontakt (reibungsfrei, Reibung, ohne Abheben;
  `create_voxel_mesh(…, ueberschneidung_ohne=…)` aus `on_voxelize`) – dort bleibt eine anfängliche Überschneidung wie bisher
  ein Fall für den Frühabbruch mit Meldung (KR2, test_kr2 B); die Modellprüfung warnt vor der Rechnung. Die Paare stehen in `field_data["ueberschneidung"]` (Zeilen a, b, Voxel, Mitte);
  `ueberschneidung_texte` macht daraus Meldungen (Modellprüfung mit Namen, Hinweise zum Ergebnis): mit Verbund-Kontakt Hinweis,
  sonst Warnung (doppelt Werkstoff; Kontakt mit Abheben kann eine tiefe Überschneidung nicht auflösen).
- **Verbund mit Versatz (contact.py `ContactModel`, nur Verbund ohne großes Gleiten):** findet der Standard-Suchabstand
  (0,5 % der Baugruppen-Diagonale) keine Fläche, sucht der Verbund bis `VERBUND_SUCH_VOXEL` = 3 Voxel (Spalt oder Überdeckung);
  Punkte der Kontaktseite, die mehr als `VERBUND_TIEF_VOXEL` = 0,1 Voxel IM anderen Bauteil liegen, werden an Ort und Stelle
  verbunden (Gegenpunkt = Punkt, „eingesteckt“). Überwiegt die eingesteckte Fläche, ist die eingesteckte Seite Kontaktseite.
  Vorher blieb ein solcher Verbund mit 0 Punkten still im Modell (Testbaugruppe: Bauteil hing an den Stabilisierungsfedern,
  3000 mm Verschiebung). Messung Doku 33 „KB1“: σ_vM max −1,8 … −0,3 % gegen passende Flächen bei −2 … +2 Voxel.
- **Vor der Rechnung:** `preflight._kontakt_flaeche_pruefen` (über `contact.kontakt_vorpruefung`, ohne Voxelnetz): Kontakt
  ohne gegenüberliegende Flächen → Warnung mit Bauteilnamen; Verbund mit Versatz → Hinweis; Kontakt mit Abheben/Gleiten bei
  sich durchdringenden Bauteilen → Warnung. Nach der Rechnung zusätzlich `contact.kontakt_texte` (je Kontakt).
- **Kontakt gelöscht (N27):** `contact.kontaktergebnis_filtern` nimmt Kontaktpunkte und Knotenfelder gelöschter Bauteilpaare
  aus dem (veralteten) Ergebnis; automatisch erkannte Kontakte (Bauteil hinzugefügt) stehen mit Namen in der Statuszeile.
  Gelöschte Kontakte bleiben gelöscht (Anwender): das Bauteilpaar steht in `_geloeschte_kontakte` (Projekt:
  „geloeschte_kontakte“), die automatische Erkennung legt es nicht wieder an; „Kontakt anlegen“ von Hand gibt es frei.

### Randschicht `_partial_ijk(polydata, ijk, origin, h, n_probe=4, min_fraction=0.05)`
Ergänzt Nachbarvoxel, die das Bauteil nur **teilweise** berühren (deren Mittelpunkt außen liegt). Ohne diese Schicht
bliebe die Kontur eine Treppe mit einspringenden Ecken (künstliche Kerben).
* 3D-Belegungsfeld mit 1 Voxel Rand; Kandidaten = `binary_dilation(occ, 3×3×3) & ~occ` (scipy.ndimage)
* je Kandidat 4³ = 64 Probepunkte, **direkt auf der GPU erzeugt und gezählt** (`voxelizer_gpu.partial_fractions` →
  `partial_fraction_kernel`, Innen/Außen über die generalisierte Windungszahl wie `check_inside_kernel`). Punkte in
  derselben Rechenreihenfolge wie früher auf der CPU (float64, dann float32) → bitgleiche Füllanteile. Vorher wurden
  K × 64 × 3 float64-Werte auf der CPU erzeugt und kopiert.
* aufnehmen, wenn Füllanteil > 0 und ≥ 5 % (kleinere Splitter verschlechtern nur die Kondition; 25 % getestet → Treppenkerben kehren zurück)

### Netzaufbau `_build_cells(all_ijk, origin, h)` und Morton-Reihenfolge (ab v3.1.0)
* Knoten über Belegungsfeld der Ecken (direkte int32-Indextabelle, bei > 400 Mio. Feldzellen Suche)
* **Zellen und Knoten entlang der Z-Kurve** (`morton_sort`, `morton_codes` – Tabellen-Kodierung, 20 Bit je Achse):
  benachbarte Voxel liegen auch im Speicher beieinander. Die GPU-Kernel (Matrix-Vektor-Produkt mit Gather und
  Atomics) treffen dadurch den Cache: fp32-Produkt 6,9 → 5,0 ms bei 2,6 Mio. Voxeln. Vorher lagen die Knoten eines
  Elements im Median ~12 500 Nummern auseinander, die Randschicht hing gesammelt hinten an.
* Baugruppe: je Bauteil sortiert, Bauteile nacheinander.
* Ergebnisse hängen nicht von der Nummerierung ab (Mapper, Messpunkte, Varianten arbeiten über Koordinaten).

### `_inside_mask(polydata, points)`
Warp-Mesh aus der triangulierten Oberfläche, `check_inside_kernel` (in `solver.py`): Vorzeichen über
`mesh_query_point_sign_winding_number` (robust auch bei dünnen Platten mit langen, spitzen Dreiecken).
Genutzt für die Bauteilzuordnung der Baugruppe (`_voxelize_parts`); die Randschicht nutzt `voxelizer_gpu`.

### Rechennetz feiner als die Anzeige – versucht und verworfen (v3.10.0)
Versuch: Voxelisierung, Randzellen und Innen/Außen-Tests auf einer eigenen Tessellierung je Bauteil (Sehnenfehler
`min(0,01 mm, 2 % der Voxelkante)`, Winkel 0,05 rad statt der Anzeige 0,01 mm / 0,1 rad). Lochplatte (r = 20 Voxel)
Scheitel 30,90 → 30,74 MPa, K2 Hohlkugel innen σt +3,90 → −0,59 %, aber T09 σθ innen +1,34 → **+9,10 %** (außerhalb
±5 %), C2/T03 σθ innen −1,07 → −1,53 %. Über alle 369 Messgrößen mittlere Abweichung 0,273 → 0,277 % (20 besser,
15 schlechter). Ursache ist allein die Winkeltoleranz (0,1 rad: T09 +1,34 %, 0,05 rad: +9,10 %, Sehnenfehler ohne
Wirkung): eine andere Facettierung verschiebt das Randzellen-Muster an den Messpunkten – Rauschen der Randzellen in
beide Richtungen, kein systematischer Gewinn. Verworfen (Code entfernt); die Rechnung nutzt weiter die
Anzeige-Tessellierung. Eine feste feine Toleranz (0,002 mm, 0,02 rad wie für Kontakte) wäre ohnehin für Referenzhalterung
unbrauchbar (10,7 Mio. Dreiecke in 62 s). Siehe [33](33_entscheidungen_messwerte.md).

### Tessellierungstoleranz ist relativ (Befund v4.1.16, M9)
`export_stl(shape, …, tolerance=0.01, angular_tolerance=0.1)` ruft in build123d `BRepMesh_IncrementalMesh(shape, tolerance,
True, angular_tolerance, True)` – `isRelative=True`: `tolerance` ist ein Bruchteil der Kanten-/Flächengröße, **kein
Absolutwert in mm** (die Angabe „0,01 mm“ in älteren Texten ist so zu lesen). Die Dreieckszahl wird für Zylinder und Kugeln
von der Winkeltoleranz 0,1 rad bestimmt: 0,001 … 0,05 liefert dieselben Netze (C1 500, T03 260, H5 1008, K2 2360 Dreiecke,
wurde eingebaut, an 16 Fällen gemessen (alle Messgrößen gleich) und verworfen. Wirksam wäre nur die Winkeltoleranz – die
ist empfindlich (T09 σθ +1,34 → +9,10 % bei 0,05 rad, siehe oben) und bleibt 0,1 rad. Kontaktnetz (`fine_part_mesh`):
0,002 relativ / 0,02 rad.

### `MainWindow.on_voxelize()`
Bauteilnetze vereinigen → `create_voxel_mesh(..., partial_cells=cut_cell_checkbox)` → `pitch`, `voxel_partial_cells`
setzen; Voxel-Actor (blau mit Kanten) ersetzt den alten; Schnittebene falls aktiv; CAD ausblenden (Baumhäkchen aus);
Baumeintrag „Voxel Grid (n^3)“ im Auswertungsbaum; Statusmeldung mit Anzahl, Kante, Dauer.
Danach **Wandstärken-Hinweis** (ab v3.3.0; ab v3.5.0 im Hintergrund-Thread `_start_thin_wall_check`, Abfrage per
QTimer alle 0,2 s, für Tests `wait_thin_wall_check()` – Referenzhalterung,8 s blockierten vorher die Oberfläche): `thin_wall_hint(ijk, fill, pitch)` aus `src/geometry/wall_thickness.py`
schätzt die Wandstärke in Voxeln (Abstandstransformation des Belegungsfelds, Randvoxel ab Füllanteil 0,5; auf der
Mittelfläche Wandstärke ≈ 2·d − 0,5 ± 0,5 Voxel). Liegen ≥ `MIN_SHARE` = 5 % des **Materials** in Wänden unter
`MIN_VOXELS = 5` (jeder Mittelflächenpunkt zählt für eine Säule von t Voxeln), zeigt die Statuszeile einen Hinweis mit
empfohlener Kantenlänge für 5 Voxel; gespeichert in `self.thin_wall_hint` und auf der Konsole.
Ab v4.2.29 (Z8) rechnet `wall_thickness_voxels` die Abstandstransformation und die Mittelfläche auf der GPU
(`src/geometry/abstand_gpu.py`, Felzenszwalb/Huttenlocher 2012: je Achse unabhängige 1D-Durchläufe, eine Zeile je Thread;
`mittelflaeche_gpu`; Rückfall scipy ohne GPU oder bei knappem Speicher). Ergebnis bitgleich zu `scipy.ndimage.distance_transform_edt`
bei Gitterabstand 1; mit `sampling` je Achse (ungleiche Kantenlängen) bis auf Rundung 1e-15 gleich. Referenzhalterung,3 → 0,5 s.
Grund: Durchbiegung ist ab 2 Voxeln gut, Mittelwerte über eine Wand ab 3 Voxeln (±1 %), einzelne Oberflächenwerte
streuen bis 4 Voxel um ±7 % und liegen erst ab 5 Voxeln in ±5 % (Validierung H5, [33](33_entscheidungen_messwerte.md) Paket G2;
[26](26_elementgenauigkeit_locking.md)). Bis v4.2.7: Schwelle 3 Voxel und Anteil der Mittelflächenpunkte – an der
Treppe schräger Flächen sind viele Ecken Schein-Mittelfläche, deshalb Fehlalarme bei H6/H8 (27 / 90 %); H5 mit 4 Voxeln
(rot) wurde nicht gemeldet.
Innerhalb einer Berechnung (`_progress` gesetzt) als eigene Phase gemeldet.

## Knotenreihenfolge VTK_VOXEL vs. FEM-HEXA8 (wichtig!)

| lokale Ecke | VTK_VOXEL (Bit x + 2y + 4z) | FEM-HEXA8 (Solver, Multigrid) |
|---|---|---|
| 0 | (0,0,0) | (0,0,0) |
| 1 | (1,0,0) | (1,0,0) |
| 2 | (0,1,0) | (1,1,0) |
| 3 | (1,1,0) | (0,1,0) |
| 4–7 | wie 0–3 mit z = 1 | wie 0–3 mit z = 1 |

Der Solver tauscht beim Einlesen die Spalten 2↔3 und 6↔7 (`cells`). `field_mapping.py` arbeitet dagegen direkt mit der
VTK_VOXEL-Reihenfolge (Gewicht der Ecke c: Bit 0 = x, Bit 1 = y, Bit 2 = z). **Nicht vermischen.**

## Gitterindizes und Schlüssel

Baugruppen: Indizes je Bauteil verschoben (`virtual_ijk`, `part_stride`), damit Bauteile in den Schlüsseln getrennt bleiben
([25](25_kontakt.md#gitterschlüssel-je-bauteil-virtual_ijk)).


Mehrere Module (voxelizer, multigrid, field_mapping, solver) rechnen Punkte/Zellen in ganzzahlige Gitterindizes um:
`ijk = round((p − origin) / h)`, Schlüssel `key = (i+2²⁰)<<42 | (j+2²⁰)<<21 | (k+2²⁰)` (je 21 Bit, Offset gegen
negative Indizes) → schnelle Suche über sortierte Schlüssel (`searchsorted`).

## Gitterausrichtung (F21) – Messung und Entwurf (P3D, v4.2.1) · Kern (P3E-1) und Grenzen zum Nutzer (P3E-2) umgesetzt, v4.2.2

**Problem:** Das Voxelgitter liegt immer parallel zu den Modellachsen. Ein schräg liegender Quader wird als Treppe
voxelisiert; die Randzellen (Cut-Cells) gleichen das im Mittel aus, aber Spitzenwerte und Streuung an der Oberfläche und
an schrägen ebenen Lagern bleiben. Ziel: das Gitter an den maßgebenden Flächen ausrichten (automatisch oder per Wahl
einer Fläche). Messwerte und verworfene Fassungen: [33](33_entscheidungen_messwerte.md) § P3D.

### Nutzen (gleiche Voxelzahl, Rechnung wie im GUI, `tests/messung_ausrichtung.py`)

| Fall | größte Abw. Messpunkte schräg → parallel | Streuung (Std.) schräg → parallel | PCG-Iterationen |
|---|---|---|---|
| H8 Würfel, schräge Gleitlager | −1,44 → −0,01 % | Gleitfläche 0,79 → 0,00 %, freie Seiten 0,75 → 0,01 % | 13 → 5 |
| H6 Kragbalken, schräge ebene Einspannung | 0,1 L −1,01 → +0,22 %, L/2 −1,06 → 0,00 % | Oberfläche 0,49 → 0,04 %, Lagernähe 0,56 → 0,43 % | 33 → 7 |
| H4 Rohr, gekrümmte Einspannung | innen −0,96 → −2,30 %, Einspannung −1,27 → −1,62 % | Einspannung 0,28 → 1,12 % (schlechter) | 42 → 13 |

Bei gleichem Raster braucht die gitterparallele Lage 4–7 % weniger Voxel. **Ebene Flächen: klarer Nutzen** (Fehler und
Streuung fast null, 3–5× weniger Iterationen). **Gekrümmte Flächen: kein Nutzen** – eine Zylinderfläche schneidet jedes
Gitter schräg; achsparallel ist das Schnittmuster sogar regelmäßiger und die Streuung größer (wie I1.4, v3.12.1).

### Verfahren für die beste Ausrichtung (`tests/messung_ausrichtung_verfahren.py`, Vorlage für den Code)

* Richtungen: Normale je ebener Fläche, Achse je Zylinderfläche (Vorzeichen egal), Gewicht = Flächeninhalt; auf 0,5°
  gebündelt. Kegel, Torus, Freiform werden nicht gewertet.
* Auswahl: zuerst **gitterparallele Fläche P(R)** (Winkel zur nächsten Gitterachse θ < 0,5°) maximal, bei Gleichstand
  **J(R) = Σ A·sin θ** minimal. Das zunächst geplante Maß Σ A·(1 − cos θ) ist bei kleinen Winkeln quadratisch und
  übersieht fast parallele Flächen (Referenzhalterung: 1,74° kostet 0,05 %) – gerade diese erzeugen die längsten Treppen.
* Kandidaten (exakt, keine Feinsuche): heutige Lage; Rahmen aus je zwei der 8 schwersten Richtungen (d₁, d₂ ⊥ d₁,
  d₁ × d₂); je Richtung ein Dreh-Scan um sie (0…90°, 0,5°). Ergebnis auf die kleinste der 24 gleichwertigen Drehungen
  (Würfelsymmetrie) zurückgeführt. **Wechsel nur, wenn P um mehr als 1 % der gewerteten Fläche steigt** – achsparallel
  konstruierte Modelle bleiben exakt unverändert (alle T/K/C-Fälle, Testfile_Komplex: R = I).
* Baugruppen: alle Bauteile zusammen (ein Gitter, Kompromiss über die Flächengewichte).
* Manuell „Gitter an Fläche ausrichten“: gewählte ebene Fläche → Gitterachse z = Normale, Drehung um z per Scan nach
  demselben Maß. (Referenzhalterung, größte einzelne schräge Fläche: P 54 → 28 % – manuell nur auf ausdrücklichen Wunsch.)
* Ergebnis: H1/H2/H4/H6/H8 werden exakt zurückgedreht (28,5–33,6°, P 0 → 100 %), Rechenzeit < 0,05 s.
  **Referenzhalterung:** beste Lage nur **1,74° um z** von heute, gitterparallel 54,4 → 77,4 % der ebenen/zylindrischen Fläche
  (der Rest ist Freiform bzw. bewusst schräg), 0,34 s.

### Architektur: Rechenrahmen R (Kern P3E-1, Grenzen zum Nutzer P3E-2)

R = Drehmatrix, Zeilen = Gitterachsen in Modellkoordinaten; Rahmenkoordinaten x′ = R·x (Drehung um den Ursprung, keine
Verschiebung). **Grundsatz: intern ist alles im Rahmen** – die CAD-Körper werden direkt nach dem Import einmal gedreht
(build123d-`Location` aus R), danach entstehen Flächen, Hashes, Flächennetze, Bauteilnetze, Voxelnetz, Solver,
Feldabbildung, Schnitte, Pfade, Picking und Submodell unverändert im Rahmen. Umgerechnet wird nur an den **Grenzen zum
Nutzer** (Zahlen, die er eingibt oder abliest) und zur **Anzeige**:

* **Anzeige über die Kamera, nicht über Actor-Transforms:** Statt jeden Actor mit Rᵀ zurückzudrehen, wird die Kamera
  mit R gedreht (Position, Brennpunkt, view-up). Das Bild ist dasselbe, aber Weltkoordinaten = Rahmenkoordinaten →
  Picking, Hover, Schnitt-Gizmo, Pfade, Min/Max-Marken bleiben ohne Änderung richtig. Anzupassen: Ansichtsknöpfe und
  Standardansicht (Blickrichtung R·v), Achsenkreuz (`add_camera_orientation_widget` zeigt Weltachsen → Achsenkreuz der
  Modellachsen Rᵀ·e_k), Vergleichsfenster (gleiche Kamera).
* **Eingaben (Modell → Rahmen, v′ = R·v):** Kraft-/Verschiebungsvektor, Schwerkraft, Fernpunkt/Drehmoment-Mittelpunkt
  aus Zahlenfeldern, Achsrichtungen (Zylinderlager, Momentachsen), Schnittebene aus Zahlen, Messpunkte aus
  `fem_api.werte_an`. Die Submodell-Box ist achsparallel im Rahmen. Flächenlasten (Druck, Normalkraft) brauchen nichts.
* **Ausgaben (Rahmen → Modell):** Verschiebung u = Rᵀ·u′, Spannungs-/Dehnungstensor σ = Rᵀ·σ′·R (Komponenten xx…xz;
  Vergleichs- und Hauptspannungen sind invariant), Hauptrichtungen, Lagerreaktionen (Kraft und Moment), aufgebrachte
  Last, Knoten-/Schnittkräfte, Koordinaten in Hover/Pfad/Min-Max/Export (x = Rᵀ·x′). Für die verformte Anzeige bleibt
  u′ (die Kamera dreht mit). Einfachste sichere Form: eine Funktion `ergebnis_ins_modell(results, R)` direkt nach dem
  Lösen, die die Komponentenfelder ins Modellsystem dreht und `displacements_frame` für die Verformung behält.
* **Export:** VTU/CSV in Modellkoordinaten (Punkte und Komponenten zurückdrehen), STL der Topologieoptimierung und
  geänderte Geometrie (Geometrie-Bearbeitung, Modelltausch) mit Rᵀ zurück, damit sie zum CAD passen.
* **Speichern:** Projekt `grid_frame = {"mode": "auto"|"face"|"aus", "R": 3×3, "face": hash}`; fehlt der Schlüssel
  (alte Projekte, Validierungsfälle), gilt R = I – **alte Projekte und alle Validierungsfälle rechnen unverändert**.
  Hashes werden im Rahmen gebildet; beim Laden erst R anwenden, dann Flächen suchen. Varianten erben R vom Projekt
  (Submodell übernimmt R; im Vergleich werden verschiedene R über die Modellkoordinaten abgebildet, siehe P3E-2;
  Modelltausch behält R, Neubestimmung nur auf Wunsch).

**Berührpunkte** (Grep `VoxelFieldMapper`, `create_voxel_mesh`, `get_voxel_spacing`, `_grid_of`, `voxel_mesh.points`,
Kamera, Vektor-Eingaben; Stand v4.2.1):

| Bereich | Stellen | Änderung im Rahmen-Ansatz |
|---|---|---|
| Import / Laden / Speichern | `main.on_import_cad`, `load_project_file`, `_collect_project_data`, `find_face`, `parse_face_hash` | R bestimmen, Körper drehen, R speichern/laden (Kern) |
| Voxelisierung, Gitterfunktionen | `on_voxelize`, `voxelizer.create_voxel_mesh`, `_grid_of`, `get_voxel_spacing`, `multigrid`, `field_mapping(_gpu)` | **keine** (laufen im Rahmen) |
| Solver, Kontakt, Bettung, Schrauben | `solver.py`, `contact.py` | keine; Eingabevektoren kommen gedreht an |
| Eingabe Vektoren/Punkte | `_apply_bc_to_selection`, `_point_load_extra`, `on_add_gravity`/`_sync_gravity_item`, `_moment_axes`, Eigenschaftenfeld | R·v beim Übernehmen, Rᵀ·v beim Anzeigen |
| Ergebnisse | `_run_solve` (nach dem Lösen), `update_results_visualization`, `_set_deformation_factor`, `_rotation_field`, `principal_glyphs` | Komponenten zurückdrehen; Verformung im Rahmen |
| Anzeige, Kamera, Achsenkreuz | `setup_ui` (Achsenkreuz), Ansichtsknöpfe, `compare_window.__init__` | Kamera mit R, Achsenkreuz der Modellachsen |
| Picking, Hover, Schnitt, Pfad, Messen, Min/Max | `_process_pick`, `_hover_value`, `_apply_section_view`, `section_cap`, `clip_gizmo`, `path_values`, `surface_path`, `minmax` | Geometrie unverändert; nur **angezeigte Koordinaten** Rᵀ·x |
| Schnittkräfte, Lagerreaktionen | `_update_section_forces`, `section_forces.py`, `support_reactions` | Kraft/Moment Rᵀ·F (Ausgabe) |
| Vergleich, Schnappschuss, Varianten | `result_snapshot.py`, `compare_window.py`, `field_codec` | R im Schnappschuss; Vergleich nur bei gleichem R (sonst Hinweis) |
| Submodell, Topologie | `run_submodel`/`submodel.py`, `run_topology`/`topopt.py` | Box im Rahmen; STL-Ausgabe mit Rᵀ |
| Geometrie ändern / tauschen | `_apply_geometry_edit`, `_apply_model_swap`, `geometry_edit_dialog`, `model_swap_dialog` | neue Körper mit R drehen, gespeicherte STEP mit Rᵀ |
| Skript-Schnittstelle, Export, Modellprüfung | `fem_api.werte_an`/`schnittkraefte`/`maximum`, `export.py`, `preflight.py` | Punkte R·x hinein, Werte Rᵀ hinaus; Hinweis „schräge Hauptflächen“ |

### Stand der Umsetzung (P3E-1, v4.2.2): Kern

Umgesetzt (`src/geometry/grid_frame.py`, `main.py`, `preflight.py`, `tests/gui_like.py`, Test `tests/test_grid_frame.py`):

* **Modul `grid_frame.py`** (ohne Qt): `beste_ausrichtung(shapes) → (R, info)` genau nach dem Messskript, `an_flaeche_ausrichten`,
  `drehe_shape(shape, R)` (Drehung um den Ursprung, Geometrie kopiert – keine Location bleibt hängen),
  `vek_in_rahmen` / `vek_ins_modell` / `tensor_ins_modell` (xx yy zz xy yz xz), `info_im_rahmen`, `modus_text`,
  `rahmen_aus_projekt` / `rahmen_fuer_projekt`.
* **Rahmen am Projekt:** `MainWindow.grid_frame = {"mode": "aus"|"auto"|"face", "R", "face", "info"}`. Beim Import
  (`_grid_frame_parts`) und beim Laden werden die Körper einmal gedreht, die Bauteilnetze entstehen per `part_from_solid`
  aus dem gedrehten Körper. Projektschlüssel `grid_frame` (immer geschrieben); fehlt er → `aus`, R = I (alle Validierungsfälle
  und alte Projekte rechnen unverändert). Varianten erben R über `_collect_project_data`. **Standard bei neuem Import
  vorerst „aus“** (`GRID_FRAME_DEFAULT_MODE`; seit P3E-2 „auto“).
* **Kamera und Achsenkreuz:** `_set_camera_frame(R)` dreht Position, Blickpunkt und Oben-Richtung (und die gespeicherten
  Ansichten) um Q = R_neu·R_altᵀ; `standardansicht(v, up)` blickt in Richtung R·v. Das Achsenkreuz ist bei R = I das
  Kamera-Widget (anklickbar), sonst ein eigenes Achsenkreuz der **Modellachsen**: Modellachse e_k liegt im Rahmen bei **R·e_k**
  (nicht Rᵀ·e_k – der Entwurf oben meinte dieselbe Abbildung, aber in der Gegenrichtung gelesen). Das Anklicken der Achsen
  zum Ansichtwechsel entfällt, solange R ≠ I (das Widget kennt nur Weltachsen).
* **Modellbaum:** Eintrag „Gitter: wie CAD | automatisch (31,7°, gitterparallel 0 → 100 %) | an Fläche (…)“, Kontextmenü und
  Eigenschaften mit Knöpfen Automatisch / An gewählter ebener Fläche / Wie CAD.
* **Wechsel im offenen Projekt** (`_set_grid_frame`): Körper und Netze neu im Rahmen, Randbedingungsflächen über die
  umgerechneten Hash-Mittelpunkte (R_neu·R_altᵀ·c) wiedergefunden, sonst Rückfrage; Vektorwerte stehen seit P3E-2 im Modellsystem und bleiben beim Wechsel
  unverändert (P3E-1 drehte sie mit Q mit); Voxelnetz neu, Ergebnis verworfen. Ein-/Ausgabe der Zahlen, Ergebnis-
  komponenten, Export, Modelltausch und „Geometrie anpassen“: siehe P3E-2 unten.
* **Modellprüfung:** Hinweis „Hauptflächen schräg zum Gitter“ im Modus „aus“, wenn die Ausrichtung die gitterparallele
  Fläche um mehr als 10 Prozentpunkte erhöhen würde (Winkel, P vorher → nachher, Rat „Gitter ausrichten“).
* **Tests rechnen wie im GUI:** `gui_like.import_shapes(shapes, grid_frame=None|"auto"|R, return_R=False)`.

Prüfung (Werte: [33](33_entscheidungen_messwerte.md) § P3E-1): H1/H2/H4/H6/H8 → 0 → 100 %, T/K/C, H3/H5/H7, Testfile_Komplex → R = I,
Referenzhalterung 1,74° / 54,4 → 77,4 %; Speichern/Laden mit R trifft alle Hashes; Modellachsen erscheinen nach der Ausrichtung in
derselben Bildrichtung wie vorher; T02 und H6 (kein `grid_frame` im Projekt) unverändert.

### Stand der Umsetzung (P3E-2, v4.2.2): Grenzen zum Nutzer

Grundsatz: **intern alles im Rahmen, der Nutzer gibt und liest alles im Modellsystem.** Umgesetzt in `grid_frame.py`
(`bc_in_rahmen`, `ergebnis_ins_modell`, `ergebnis_im_rahmen`, `schnittkraefte_ins_modell`, `felder_ins_modell`), `main.py`,
`fem_api.py`, `postprocessing/{export,principal_glyphs,result_snapshot,compare_window}.py`, `geometry_edit_dialog.py`.

| Grenze | Umsetzung |
|---|---|
| **Eingaben, gespeichert im Modellsystem** | Kraft-/Verschiebungs-/Momentvektor, Fernpunkt, Fernmoment, Drehmomentmittelpunkt, Punkt-/Kantenlast und Lastfalltabelle stehen in `bc[...]` und im Projekt **im Modellsystem** (Projekt bleibt lesbar, Dialoge, Lastfallspalten und Baumtexte zeigen die eingegebenen Zahlen unverändert). Umgerechnet wird erst beim Lösen: `MainWindow._bcs_im_rahmen` (`bc_in_rahmen`: R·v bzw. R·x) im Solveraufruf, Submodell, Topologie und bei den Hinweisen zum Ergebnis. Schwerkraft: die Felder X/Y/Z gelten im Modellsystem, die Randbedingung wird mit umgerechnet. Der Rahmenwechsel im offenen Projekt ändert die Werte nicht mehr (P3E-1 hatte sie mit Q mitgedreht). |
| Picks (Punkt-/Kantenlast, Drehmomentmittelpunkt, Auswahlmitte) | Klickpunkte liegen im Rahmen (Welt = Rahmen) und werden mit Rᵀ ins Modellsystem übernommen; Pfeile und Marken in der 3D-Ansicht werden mit R wieder in den Rahmen gesetzt. |
| Drehachse der Verdrehung | Dialog und Beschriftung im Modellsystem, `set_rotation_reference(punkt, achse)` nimmt Modellwerte; intern im Rahmen. |
| **Ergebnisse** | Direkt nach dem Lösen `ergebnis_ins_modell(results, R)`: Verschiebung, Spannungs-/Dehnungskomponenten xx…xz (Dehnung mit Tensorschub γ/2), Lagerreaktionen (Kraft, Moment, Mittelpunkt), `applied_load`/`applied_moment`, Knotenkräfte, starre Kopplungen im Modellsystem. Invariante Felder (σ_vM, Hauptwerte, GDH, Fehlerschätzer) bleiben. Erhalten: `displacements_frame` (verformte Anzeige, Vektor „Verschiebung“ am Netz), `_rahmen` (Originale für Schnittkräfte), `grid_R`. Die Zellspannungen `stress_xx/yy/zz` haben keine Schubanteile und entfallen bei R ≠ I (die Anzeige nutzt die Knotenspannungen). |
| Anzeige-Koordinaten | Hover, Messpunktliste, Pfaddialog und Pfad-CSV, Schnittkräfte (Schwerpunkt, Normale, Kraft, Moment) und Drehachse zeigen **Rᵀ·x**; Picking, Gizmo, Schnittebene und Pfade rechnen im Rahmen (Kamera dreht mit). |
| Hauptspannungs-Kreuze | Hauptrichtungen aus dem Tensor im Modellsystem, für die Striche mit R in den Rahmen gedreht (`principal_crosses(mesh, R=…)`). |
| Export | VTU/CSV: Punkte mit Rᵀ im Modellsystem, Komponenten (Ergebnis liegt dort), Verschiebung und Knotenkräfte im Modellsystem; Topologie-STL mit Rᵀ; „Geometrie anpassen“ legt die geänderten Körper mit Rᵀ als STEP ab (Bohrung verschieben: Vektor im Modellsystem), Modelltausch dreht die neuen Körper mit R und behält den Rahmen. |
| Schnappschuss, Vergleich | Die Variante speichert Geometrie, Verschiebung und Tensoren **im Rahmen** und R in der Meta-Datei (`grid_R`; ohne den Schlüssel R = I). Beim Laden stehen die Komponenten (Verschiebung X/Y/Z, Spannung/Dehnung XX…XZ, auch in Schnittflächen) im Modellsystem. Haben die angezeigten Varianten verschiedenes R, wird jede Ansicht mit Q = R₁·R_kᵀ in den Rahmen der ersten gedreht und ein Hinweis angezeigt; **Schnitt und Pfad sind dann nicht möglich**. |
| Submodell | Kasten im Modellsystem eingegeben/angezeigt, gerechnet wird mit dem kleinsten achsparallelen Kasten im Rahmen, der den gedrehten Kasten umschließt (bei R ≠ I größer als der eingegebene); Randbedingungen mit R, Ergebnis ins Modellsystem. |
| Python-Schnittstelle | `werte_an`, `maximum`/`minimum`, `schnittkraefte(ursprung, normale)`, `submodell(kasten)`: Punkte im Modellsystem hinein und heraus; `feld("Verschiebung")` im Modellsystem. |

**Grenze:** Eine vorgegebene Verschiebung mit freier Komponente (`None`) lässt sich nur umrechnen, wenn R die Achsen auf
Achsen abbildet; sonst bricht das Lösen mit einer Meldung ab („Gitter wie CAD wählen“). Standard bei neuem Import ist
ab P3E-2 **„automatisch“** (Schwelle 1 %); der Modellbaum zeigt „Gitter: automatisch (…°, gitterparallel … → … %)“, die
Statusleiste weist beim Import darauf hin.

Prüfung: `tests/test_grid_frame.py` (Messwerte: [33](33_entscheidungen_messwerte.md) § P3E-2).

### Bewertete Alternativen

| Variante | Aufwand | Nutzen | Bewertung |
|---|---|---|---|
| A Rechenrahmen R, Anzeige über die Kamera (oben) | 2–3 Tage, ~25 Stellen, meist nur Ausgabe | voll; Nutzer sieht und gibt alles im Modellsystem | **empfohlen** |
| A′ wie A, Anzeige über Actor-Transform Rᵀ | 3–4 Tage | gleich | verworfen: jedes Picking/Hover/Gizmo muss Welt → Rahmen umrechnen (> 50 Stellen in `main.py`) |
| B Ausrichtung nur beim Import als gedrehte Kopie (kein R im Programm) | 0,5 Tage | Rechnung gleich gut, aber Modell erscheint gedreht, alle Zahlen im gedrehten System, Export passt nicht zum CAD | nur als erster Schritt von A (= A ohne Grenzen) |
| C nur Hinweis in der Modellprüfung („Hauptflächen 31,7° schräg zum Gitter …“) | 0,5 Tage | kein Rechengewinn | als Teil von A übernehmen, allein zu wenig (Nutzen > 1 % belegt) |

**Empfehlung:** Umsetzen als Variante A. Nutzen an ebenen Flächen > 1 % an den Messpunkten (H8 1,43, H6 1,04
Prozentpunkte), Streuung um 90–100 % kleiner, 3–5× weniger PCG-Iterationen, 4–7 % weniger Voxel. Standard
„automatisch“ mit der 1-%-Schwelle (achsparallele Modelle bleiben unverändert), Ausrichtung im Modellbaum angezeigt,
abschaltbar („Gitter wie CAD“) und manuell an einer Fläche. Gekrümmte Lager werden dadurch nicht besser (H4) – dort
bleibt der Hinweis `lager_schraeg`. Validierung: H1–H8 behalten das schräge Gitter (kein `grid_frame` = aus) und prüfen
weiter den schrägen Fall; neue Fälle H6A/H8A rechnen dieselbe Geometrie mit `grid_frame: auto` und prüfen den
Rahmen-Weg (Sollwerte und Toleranzen wie H6/H8, zusätzlich Komponenten im Modellsystem). Umsetzungs-Prompts:
`Umsetzungsplan_Audit.md` § P3E.

## STL-Import mit Formerkennung – Analyse und Entwurf (PX2, v4.2.18)

Wunsch: STL-Dateien (Scan, Topologie-Ergebnis, Austausch ohne CAD) importieren und Randbedingungen auf Flächen setzen
wie bei STEP. Ein Dreiecksnetz kennt keine Flächen – sie müssen erkannt werden. PX2 ändert nichts unter `src/`;
Prototypen und Messung liegen in `tests/` (Zahlen: [33](33_entscheidungen_messwerte.md) § PX2).

| Datei | Inhalt |
|---|---|
| `tests/messung_stl_erkennung.py` | Prototyp der Formerkennung (`erkenne_flaechen(punkte, dreiecke)`), Vorlage für PX3 |
| `tests/messung_stl.py` | Messung: STEP → STL (fein/grob/verrauscht) mit bekannten Sollflächen, Referenzhalterung.obj gegen 148.stp |
| `tests/messung_stl_brep.py` | Machbarkeit Variante (a): erkannte Flächen → OCCT-B-Rep, vernähen, prüfen |

### Verfahren (Prototyp)

1. **Netz aufbereiten:** doppelte Punkte zusammenfassen (STL hat keine Verbindung), Dreiecksnormalen, Nachbarschaft über
   gemeinsame Kanten, Knickwinkel je Kante.
2. **Toleranzen aus dem Netz:** Abstand `tol_d = max(2e-5 · Diagonale, 4 σ)`. CAD-Netze erkennt man daran, dass
   ≥ 25 % der flachen Kantenpaare exakt eben sind (Ecken liegen exakt auf der Fläche) → σ ≈ 0. Sonst σ aus der
   Streuung der größten Ebenen (Toleranzleiter 1e-5/1e-4/1e-3 · Diagonale, 1,4826 · MAD). Normalenwinkel α = 15° plus
   Rauschzuschlag je Dreieck (`atan(3σ / Dreieckshöhe)`).
3. **Keime und Wachsen:** ebene Inseln (Knick < 0,5°) nach Fläche absteigend. Je Keim Kandidaten:
   * Ebene: Ausgleich über Insel/Umgebung;
   * Zylinder, Kugel, Kegel: **minimale Stichproben** (Keimdreieck + Partnerdreieck; Zylinderachse = n₁ × n₂, Kreis durch
     die projizierten Ecken; Kegel aus drei Tangentialebenen), Bewertung mit 10-facher Toleranz, dann Ausgleich;
   * Torus: Seelenkreis aus `C − r·N` für 80 Probe-Nebenradien gleichzeitig (vektorisiert), feiner um das beste r.

   Ein Dreieck kommt zum Gebiet, wenn alle drei Ecken näher als `tol_d` an der Form liegen und die Normale passt.
   Danach geometrischer Ausgleich (Levenberg-Marquardt) und neues Wachsen, solange das Gebiet nicht schrumpft. Gewinner
   ist das größte Gebiet; eine komplexere Form (Ebene < Zylinder < Kugel < Kegel < Torus) muss die einfachere um > 10 %
   übertreffen; Formen mit Krümmungsradius > 20 × Gebietsgröße gelten als eben.
4. **Zusammenfassen:** getrennt gewachsene Gebiete derselben Fläche → eins; Ketten aus ≥ 3 tangential verbundenen
   Gebieten gleichen Typs mit verschiedenen Parametern, deren Rand zu ≥ 60 % aus solchen Nachbarn besteht
   (Freiform, stückweise durch Kegel/Tori angenähert) → eine Restfläche.
5. **Rest:** übrige Dreiecke → Komponenten über Kanten mit Knick < 30° → eben oder Restfläche; Kleinstreste an die
   passende Nachbarfläche.

Was nicht ging (Zahlen in 33): Ausgleich über die ganze Umgebung (neben fein vernetzten Radien bestand die Umgebung eines
groben Zylinderstreifens zu 85 % aus fremden Dreiecken → Zylinder 1/38); feste Toleranz 2e-6 · Diagonale (Ausgleich nicht
genau genug, Tori zerfallen); Rauschschätzung nur aus Kantenpaaren (bei groben Netzen bis 80 % zu niedrig) oder aus Ebenen
mit fester Toleranz 1e-3 (wächst bei CAD-Netzen in tangentiale Radien → σ 0,03 mm statt 0, Komplex 5/95).

### Ergebnis der Messung (33 Teile, 317 Sollflächen; Referenzhalterung siehe 33)

| Typ | fein (Export wie Programm) | grob (0,05 / 0,5 rad) | verrauscht (σ = 2e-4 · Diag.) |
|---|---|---|---|
| Ebene | 198/200 (99 %) | 196/200 | 184/200 |
| Zylinder | 59/72 (82 %, **99,4 % der Fläche**) | 58/72 | 33/72 |
| Kugel | 4/4 | 4/4 | 4/4 |
| Kegel | 1/1 | 1/1 | 0/1 |
| Torus (Radien) | 5/26 | 0/26 | 0/26 |
| Freiform | 0/14 | 0/14 | 0/14 |

Alle einfachen Teile (Validierungsfälle, Lochplatte, Kragträger) fein und grob **100 %**; Fehler fast nur am
Testfile_Komplex (Radienketten, Gewinde). Erkannte Zylinder: Radiusfehler Median 5·10⁻⁸, max. 0,34 %, Achse max. 0,06°
– für Zylinderlager-Achse und Bohrungsauswahl ausreichend. Zeit: einfache Teile < 1 s, Komplex (58 280 Dreiecke) 39 s.

**Referenzhalterung** (481 Flächen, davon 275 Freiform): fein 81/481, grob 99/481, FE-Originalnetz 148.obj 146/481 (Zylinder
114/121); **alle 12 Flächen mit Randbedingungen der vier Lastfälle (Lagerbohrungen, Bolzen) in allen drei Netzen richtig
als Zylinder erkannt**. Freiform zerfällt in viele Stücke (2 200–2 600 Gebiete), 3–4 min je Netz.

![Komplex fein](bilder/v4218_stl_komplex_fein.png)
![Komplex verrauscht](bilder/v4218_stl_komplex_rauschen.png)

Einordnung: Ziel sind **aus CAD exportierte STL** (Varianten fein/grob) – deren Ecken liegen exakt auf den Flächen.
Die Variante „verrauscht“ bildet Scan-Netze nach und ist ein Robustheitstest, nicht der Normalfall.

Grenzen: Torusflächen in tangentialen Ketten (Komplex) zerfallen oder werden Restfläche; Freiform (Gewindeflanken)
zerfällt in Kegelstücke; grob tesselliert (29°) sind Radien nicht erkennbar; Rauschen in der Größe von 3 % des Radius
(H3, Loch r = 0,5 mm) oder an fein vernetzten Radien zerstört Zylinder und Tori. Nutzer können erkannte Flächen in
„Geometrie anpassen“ teilen/zusammenfügen ([18](18_geometrie_anpassen.md), PW1).

### Wie kommen die Flächen ins Programm? Berührpunkte (Grep in `src/`, 20.10.2026)

| Zugriff | Stellen | Dateien |
|---|---|---|
| `face_hash` | 28 | `main.py`, `physics/submodel.py` |
| `face_to_polydata` | 20 | `geometry/importer.py`, `main.py`, `physics/submodel.py` |
| `geom_type` | 11 | `grid_frame.py`, `main.py`, `solver.py` (`_bc_is_single_plane`), `submodel.py`, `result_warnings.py` |
| `.faces()` | 9 | `grid_frame.py`, `main.py` (Hover-Index, Projekt laden, Modell-Austausch), `submodel.py` |
| `normal_at`/`center()` | 15 | `face_matching.py`, `grid_frame.py`, `main.py`, `solver.py` (Normalen, Druck), `submodel.py` |
| `.edges()`/`position_at`/`bounding_box()` | 6 | `main.py` (BC-Kanten, Picking), `submodel.py` |
| `.wrapped` + OCP (`BRepAdaptor`, `BRep_Tool`, `TopExp`) | 19 + 48 | `face_matching.py` (Modell-Austausch, Zylinderachse/Radius), `singularities.py` (Kerben/Innenradien), `grid_frame.py`, `geometry_edit*.py` (Geometrie anpassen), `importer.py` |

Projekt speichern kopiert die CAD-Datei ins Projekt und lädt sie mit `load_step_parts` neu (`main.py`, `cad_path`).

| Variante | Weg | Aufwand | Bewertung |
|---|---|---|---|
| **(a) echtes B-Rep** | Gebiet → Trägerfläche (Geom_Plane/Cylindrical/Spherical/Conical/Toroidal) + Drähte aus den Grenzkanten → ShapeFix_Face → Vernähen → Volumenkörper; als STEP neben die STL schreiben und mit `load_step_parts` laden | PX3 groß (neue Datei `stl_import.py`, `importer.py`, Importdialog), PX4 mittel–groß (Qualität) | **empfohlen**: alle Stellen oben bleiben unverändert, auch Geometrie anpassen, Submodell, Kerbhinweise, Modell-Austausch; eine Bedienung |
| (b) „Netzflächen“ als eigener Flächentyp | Klasse mit `geom_type`, `area`, `center()`, `normal_at()`, `edges()` … neben build123d-Faces | jede der 12 Dateien braucht einen Netzzweig; `.wrapped`-Zugriffe (OCP) gehen nicht | verworfen: zwei Wege durch das ganze Programm; Geometrie anpassen und Submodell (B-Rep-Schnitt) unmöglich; Projekt bräuchte ein eigenes Format für Flächen |

**Machbarkeit (a)** (`tests/messung_stl_brep.py`, Prototyp mit geraden Kantenstücken je Netzkante): 24 von 24 einfachen
Teilen ergeben einen **gültigen Volumenkörper** (BRepCheck) mit gleicher Flächenzahl und gleichen Typen wie das STEP,
Volumen −0,016 … 0 % (Sehnen statt Kreisbögen), 0,01–1 s. Offener Punkt: H5 gültig, aber eine Vollzylinderfläche hat den
3-fachen Flächeninhalt (Naht; in PX3 behoben, Ursache war der Kreisring der Stirnfläche, § Umsetzung). Testfile_Komplex: ungültig (497 Flächen statt 95, Restflächen als Einzeldreiecke),
Volumen −0,04 %. Auf dieser Grundlage:

* **PX3 Kern:** Erkennung + B-Rep als `src/geometry/stl_import.py`; Ketten zwischen Knoten mit ≥ 3 Flächen als eine
  Kante (Gerade/Kreis oder Polygonzug); `importer.load_parts` wandelt .stl/.obj in „`<Name>_aus_stl.step`“ und lädt
  diese – Speichern/Laden/Austausch unverändert; ungültiger Körper → facettierter Körper (PX1) mit Meldung.
* **PX4 Qualität** (Vorrang: aus CAD exportierte STL, Anwender): Radien/Tori in tangentialen Ketten,
  Freiform-Bruchstücke und Restflächen als B-Spline-Fläche, Grenzen sauber schneiden (Schnittkurven GeomAPI_IntSS,
  Ecken als Dreifachschnitt, FE-Netze entlang der Schnittkurve teilen); Rauschen (Scan) optional zuletzt.
* **PX5 Bedienung:** Vorschau der erkannten Flächen, Einstellungen, Gebiete zusammenfügen vor der Übernahme.

Prompts: `Umsetzungsplan_Audit.md` § Runde T4 (PX3–PX5).

### Umsetzung (PX3, v4.2.19): STL/OBJ importieren

**Bedienung:** „CAD importieren“ nimmt STEP, STL (binär/ASCII) und OBJ (Filter „CAD/Netz“). Ein Netz wird mit Fortschritt
und Abbruch in **„`<Name>_aus_stl.step`“ neben der Netzdatei** gewandelt (Ordner nicht schreibbar → Temp-Ordner) und diese
STEP-Datei geladen; danach Bericht (Flächen je Typ, Restbereiche, Zeit, Hinweis auf „Geometrie anpassen“). `cad_path`
ist die STEP-Datei – Projekt speichern/laden, Modell-Austausch, `face_hash`, Geometrie anpassen, Submodell bleiben
unverändert (Variante (a)). Bedienung: [03](03_bedienung.md).

| Datei | Inhalt |
|---|---|
| `src/geometry/stl_import.py` | `lese_netz`, `verschmelze`, `zerlege_koerper`, `Netz` (Prüfung geschlossen, `orientiere`), Formen und `Erkenner` (aus dem Prototyp, ohne Protokoll/Messcode), `baue_koerper` (B-Rep), `stl_to_step`, `bericht_text` |
| `src/geometry/importer.py` | `load_parts(pfad, fortschritt)`: .step/.stp → `load_step_parts`; .stl/.obj → `stl_to_step` → `load_step_parts`; Rückgabe (Bauteile, STEP-Pfad, Bericht) |
| `src/main.py` | Importdialog-Filter, `_stl_zu_step` (QProgressDialog mit Abbruch), `_stl_bericht_zeigen` |
| `tests/test_stl_import.py` | alle Validierungsfälle + Lochplatte/Kragträger fein und grob, Komplex, Grenzfälle, Projekt im GUI, T03/C1 gerechnet |

**Ablauf `stl_to_step`:**

1. **Netz:** `pv.read`, Vielecke → Dreiecke, gleiche Punkte zusammenfassen (1e-7 · Diagonale), entartete Dreiecke weg.
2. **Körper trennen** (`zerlege_koerper`): Baugruppen in einer Datei teilen Kanten berührender Körper (4, 6 … Dreiecke je
   Kante). Um jede solche Kante werden die Dreiecke nach dem Winkel sortiert; ein Dreieck mit der Kante v→u öffnet einen
   Materialkeil in Drehrichtung, das nächste mit u→v schließt ihn. Deckungsgleiche Flächen zweier Körper (gleicher
   Winkel): erst schließen, dann öffnen; der Winkelsprung ±π liegt in der größten Lücke. Zusammenhangskomponenten über
   die gepaarten Kanten = Schalen; Schalen in einer anderen (Windungszahl > 0,75) sind Hohlräume des umgebenden Körpers.
   Reihenfolge der Körper wie in der Datei (= Bauteilreihenfolge des STEP, aus dem die STL stammt).
3. **Je Körper:** offene Kanten oder > 2 Dreiecke je Kante → Ablehnung mit Anzahl („3 freie Kanten (Netz offen)“).
   Umlaufsinn angleichen (Breitensuche über die Kanten, außen positives Volumen, Hohlräume negativ).
4. **Formerkennung** wie der Prototyp (§ Verfahren); gleiche Ergebnisse (Testfile_Komplex fein 45/95, grob 37/95 im
   PX2-Maß).
5. **B-Rep** (`baue_koerper`):
   * Grenzen zwischen Gebieten als **Ketten von Knoten zu Knoten** (Knoten = Netzpunkt mit ≥ 3 Gebieten oder ≠ 2
     Grenzkanten eines Gebietspaars; geschlossene Ränder ohne Knoten = eine geschlossene Kante). Je Kette **eine Kante**,
     von beiden Nachbarflächen benutzt (gemeinsame `TopoDS_Edge`/`TopoDS_Vertex`).
   * Kurve der Kette: **Gerade** oder **Kreis**, wenn alle Punkte ≤ tol (= tol_d der Erkennung) darauf liegen **und
     Zwischenpunkte der Kurve ≤ tol auf beiden Nachbarflächen** – drei Punkte liegen immer auf einem Kreis, ohne diese
     Prüfung wird jede Knickecke aus zwei Netzkanten ein Bogen; sonst Polygonzug als B-Spline Grad 1. Kreise machen die
     Körper exakt: Volumen ±0,0000 % statt −0,016 % (Sehnen) im Prototyp.
   * Trägerfläche `Geom_Plane/CylindricalSurface/SphericalSurface/ConicalSurface/ToroidalSurface`; Naht (u = 0)
     gegenüber dem Gebiet (Torus: gegenüber der mittleren Radialrichtung, Z11b), Kugelpole quer zur mittleren Normalen.
   * Fläche: Drähte so, dass das Material links liegt (aus dem Umlaufsinn der Dreiecke); zeigt die Flächennormale
     nach innen (Bohrung, Hohlkugel), Drähte umdrehen und die Fläche wenden. `BRepBuilderAPI_MakeFace(…, Inside=False)`:
     mit `Inside=True` dreht OCCT den ersten Draht um, wenn er wie ein Loch umläuft – **das war der H5-Fehler aus PX2**
     (nicht der Vollzylinder, sondern der Kreisring der Stirnfläche: Flächeninhalt −1 × statt +1 × → „3-fach“).
     `ShapeFix_Face`, danach Flächeninhalt gegen Gebiet; > 2 % → anderen Umlaufsinn probieren.
   * **Vorbereitete Flächen (Z11b, `src/geometry/brep_vorbereitung.py`):** Für jedes erkannte Gebiet werden die
     Parameterkurven aller Randkanten vorab mit numpy berechnet: Kantenpunkte (Knoten der 3D-Kurve: Netzpunkte, bei Kreisen
     der Winkel) in (u, v) der Form abgebildet (geschlossene Formeln im gp_Ax3 der Trägerfläche), periodische Richtungen
     an einer Lücke aufgeschnitten, über die keine Dreieckskante des Gebiets läuft, Intervalle mit Abweichung > tol
     halbiert; Enden = Abbildung der Ecken. Kantentoleranz = gemessene Abweichung 3D-Kurve ↔ Fläche(Parameterkurve) (bis
     max(100 tol, 1e-3) wie bei ShapeFix), Eckentoleranz = nur der Abstand der Ecke zur Fläche. Umlaufsinn und
     Flächeninhalt aus dem Randintegral ∮ J(v)·u dv (Abweichung nach Abzug des Bands Randlänge × Kantentoleranz ≤ 5 %).
     Läuft ein Gebiet ganz herum (voller Zylinder, Torusring): **Nahtkante** von einer Ecke der einen zu einer Ecke der
     anderen Randschleife, Parameterkurven C und C + 2π. Fläche mit `BRep_Builder` (MakeFace, UpdateEdge mit
     Parameterkurve) **ohne ShapeFix**; auf Ebenen keine eigenen Parameterkurven (OCCT projiziert dort exakt). Die
     Flächen werden gesammelt mit `BRepCheck_Analyzer` (parallel) geprüft.
   * **Rückfall je Gebiet mit denselben Kanten (Z11b):** `ShapeFix_Face` mit eigenem Kontext (nur übernommen, wenn die
     Fläche nur die gemeinsamen Kanten benutzt – ein gemeinsamer `ShapeBuild_ReShape` nahm den Nachbarn die
     Parameterkurven), dann eine **B-Spline-Ausgleichsfläche** (Grad 3, Parameter = (u, v) der Form, dünnbesetzte
     Normalgleichungen mit Glättung, Kontrollnetz verfeinert bis alle Netzecken ≤ tol), erst danach Dreiecke im nächsten
     Lauf. Freiform-Gebiete (OTHER, ≥ 10 Dreiecke, über ihrer Ausgleichsebene eindeutig) werden ebenso eine
     B-Spline-Fläche statt je Dreieck einer Ebene. Kappen um Kegelspitze/Kugelpol (eine geschlossene Randkante bzw.
     Netzecken auf der Achse) gleich aus Dreiecken (nach dem STEP-Lesen sonst eine leere Fläche, eigene Schale).
     Splitterdreiecke ohne Form (Höhe < tol) gehören zum Nachbargebiet. Kreiskanten nur bei Winkelschritt ≤ 60° je
     Netzkante (sonst umrundete ein „Kreis“ durch eine Zickzack-Kette den Rohrquerschnitt eines Torus – Hauptursache der
     gescheiterten Gebiete bei Referenzhalterung).
   * **Schale direkt (Z11):** Die Flächen teilen Ecken und Kanten schon. Hängen alle Flächen über Kanten zusammen
     (eine Schale, keine fehlende Fläche) und ist der Körper nach `BRepCheck_Analyzer` (parallel) gültig, ist er fertig; das
     Vorzeichen des Volumens kommt aus dem Netz. **Nur sonst** (mehrere Schalen = Hohlraum, fehlende Fläche, ungültig):
     Rückfall Vernähen (`BRepBuilderAPI_Sewing`, Toleranz min(1e-3 · Diag., max(10 tol, 1e-4))), `ShapeFix_Shell`, Schalen mit
     positivem Volumen = Körper, negative = Hohlräume, `ShapeFix_Solid`, `BRepCheck_Analyzer`.
   * **Runden:** Weicht schon beim Bauen der Flächen eine um > 5 % ab, bricht die Runde nach den Flächen ab
     (`bei_schlecht_abbrechen`), die STEP-Rundreise der gekrümmten Flächen läuft gleich mit (spart eine Runde).
   * **Restflächen** (OTHER) je Dreieck eine ebene Fläche, danach (nur wenn Restdreiecke wirklich koplanar sind: Paare mit
     Winkel < 1e-4, Abstand < tol ≥ 5 % der Restdreiecke) `ShapeUpgrade_UnifySameDomain` – erst mit tol, wird
     der Körper dabei ungültig mit Standardtoleranz, sonst ohne (gemessen Komplex: tol → 231 ungültige Ebenen).
   * **Lokaler Rückfall:** Gebiete, deren Fläche ungültig ist oder deren Flächeninhalt > 5 % vom Gebiet abweicht (meist
     Bruchstücke mit unsinnigen Parametern, z. B. Zylinder r = 319 mm auf 1 mm²), werden aus ebenen Dreiecken gebaut
     und der Körper neu zusammengesetzt (≤ 6 Runden; Komplex fein 24, grob 35 Gebiete).
6. **Prüfung:** gültig, Volumen ± 5 % und jeder Flächeninhalt ± 5 % wie das Netz. Sonst **Rückfall** auf den
   facettierten Körper (`importer.mesh_to_solid`, PX1) mit Meldung im Bericht.

**Ergebnis** (`tests/test_stl_import.py`, Zahlen [33](33_entscheidungen_messwerte.md) § PX3): alle 29 Validierungsfälle,
Lochplatte und Kragträger **fein und grob gültig, gleiche Bauteil-/Flächenzahl und Typen wie das STEP, Volumen
±0,0000 %, Zylinderachse ≤ 5·10⁻⁶°, Radius ≤ 6·10⁻⁸**; Baugruppen (K3–K6, T08, T10) als eine STL mit berührenden
Körpern richtig getrennt. T03 und C1 aus der STL gerechnet: alle Messgrößen in der Toleranz, praktisch gleich der
STEP-Rechnung. Testfile_Komplex: fein und grob **gültiger Körper mit Regelflächen** (nicht facettiert), aber zerstückelt
(fein 1 731 Flächen statt 95, grob 862; Volumen fein +0,03 %, grob +1,0 %) – Qualität ist PX4.

![Testfile_Komplex nach dem Import](bilder/v4219_stl_komplex_brep.png)

Grenzen (→ PX4/PX5): Radienketten und Freiform zerfallen in viele Flächen (Erkennung unverändert), Kanten zwischen
nicht koaxialen Flächen sind Polygonzüge (keine Schnittkurven), Restflächen bleiben Dreiecksfacetten; keine Vorschau
und keine Einstellungen vor der Übernahme; Modell-Austausch nimmt weiter nur STEP. **Referenzhalterung** (Freiform, ~2 000
Gebiete): grob nur facettiert (B-Rep-Schale nicht geschlossen, 486 s), fein abgelehnt (selbstberührende Kanten
fälschlich als zwei Körper getrennt) – Zahlen und offene Punkte [33](33_entscheidungen_messwerte.md) § PX3.

### Qualität (PX4, v4.2.20, Zwischenstand)

Ergänzungen im `Erkenner` (Zahlen [33](33_entscheidungen_messwerte.md) § PX4, Messung `tests/messung_stl_px4.py`):

* **Grenzbereinigung** (`_grenzen_bereinigen`): Dreiecke an Gebietsgrenzen gehen an das Nachbargebiet, dessen Form sie
  passend und mit halb so großem mittlerem Eckenabstand trifft – die zuerst gewachsene Ebene nahm sonst die erste Reihe
  einer tangentialen Rundung mit (Tori 75–90 % statt ≥ 90 % überdeckt).
* **Zusammenlegen über eine gemeinsame Form** (`_vereinige_angepasst`): benachbarte gekrümmte Gebiete mit glattem Rand
  werden eins, wenn eine Form (Zylinder/Kugel/Kegel/Torus) alle Dreiecke trägt und jedes Teil so gut trifft wie dessen
  eigene Form – grob vernetzte Tori (Ringbänder) werden wieder ein Torus, echte Radienketten bleiben getrennt.
* Unzusammenhängende Gebiete werden getrennt (`_zusammenhang`); Spindeltori (R < r) gelten als entartet.
* Ebenen-Kandidat aus der Keiminsel selbst schon ab 2 Dreiecken (schmale Ebenen zwischen tangentialen Zylindern).

**Kleine Netzfehler** werden geflickt (`flicke_kleinstfehler`, beim Zusammenfassen der Punkte): Splitterdreiecke an Kanten mit
mehr als zwei Dreiecken entfernen bzw. die Fehlstelle ausschneiden und mit einem Dreiecksfächer schließen – nur bis 0,1 % der
Oberfläche und flächengleich; der Bericht nennt die Zahl. Fehlen ganze Flächen, wird das Netz weiter abgelehnt. Referenzhalterung fein
(zwei Splitterknäuel) ist damit ein geschlossener Körper.

Im B-Rep (`baue_koerper`, `_koerper_aus_netz`): Ränder, die sich in einem Knoten berühren, als **ein** Draht (sonst zwei
Außendrähte, ShapeFix behielt ein Stückchen); lokaler Rückfall auch für Gebiete an offenen Kanten, an ungültigen Flächen und
an Flächen, die **nach STEP schreiben/lesen** ungültig sind; Splitterschalen ohne Volumen entfallen.

Stand Testfile_Komplex: Erkennung fein 70/95 (PX3 45; Ebenen 16/16), grob 60/95 (PX3 37); B-Rep-Treffer fein 39/95 (12), grob 46/95 (29),
gültig auch nach dem Laden. Einfache Teile unverändert 100 %. Grenzen: Zylinder an CAD-Kanten mit großer Kantentoleranz
(Netzpunkte bis 5·10⁻³ mm neben der Fläche) zerfallen; kurze Zylinder in Radienketten gehen im Torus auf; schmale Ebenen aus
Freiform bleibt aus ebenen Facetten.

**Laufzeit (Z9, v4.2.28, Zahlen [33](33_entscheidungen_messwerte.md) § Z9):** Der Ausgleich der Formparameter (`verfeinere` je Form) benutzt
scipy `least_squares` (Levenberg-Marquardt, MINPACK) jetzt mit **analytischer Jacobi-Matrix** (`_ausgleich`, `_achse_ableitung`) und
300 Iterationen statt numerischer Ableitung mit 60–100 Auswertungen: je Aufruf 1,3–2× schneller bei gleicher oder besserer Anpassung. In
`_gemeinsame_form` prüft ein kurzer Ausgleich (20 Iterationen) zuerst, ob der Kandidat überhaupt in die Nähe von tol_d kommt (Grenze
30 tol_d). Die **STEP-Rundreise** (Prüfung, ob der Körper nach Schreiben/Lesen gültig bleibt) läuft standardmäßig nur über die nicht ebenen
Flächen (`_nur_gekruemmte_flaechen`, gleiche Fehlermenge, 4,0 → 1,4 s); `stl_to_step(…, gruendlich=True)` prüft den ganzen Körper. Die
Prüfungen im Speicher (BRepCheck, Volumen, Flächeninhalt) ersetzen die Rundreise nicht: der einzige gefundene Fehler (Torus an der Naht der
periodischen Fläche) ist im Speicher gültig. Testfile_Komplex fein 110,3 → 62,9 s (Erkennung 66,4 → 45,7, B-Rep 30,0 → 13,9, Rundreise 13,3 → 2,9),
grob 34,5 → 24,1 s; Erkennung fein 69/95, grob 62/95, B-Rep-Treffer 40/95 bzw. 48/95; Referenzhalterung grob 12/12 BC-Flächen, 199,5 s. Der Import rechnet
auf der CPU; die Kandidatensuche (nächster Engpass, Referenzhalterung fein) ist Z10.

**Laufzeit (Z10, v4.2.29, Zahlen [33](33_entscheidungen_messwerte.md) § Z10):** Der Ablauf des `Erkenner` ist unverändert, die teuren Schritte
laufen als Warp-Kernel (`src/geometry/stl_gpu.py`) und große Netze verteilen unabhängige Aufgaben auf Helferprozesse.

| Schritt | vorher | jetzt |
|---|---|---|
| Wachsen (`wachse`) | Breitensuche mit numpy, `passt` je Schicht | Kernel `Bewerter.wachse` (CPU, ein Faden, Stempel statt Feldlöschung), gleiche Gebiete, 22× |
| Umgebungen (`umgebungen`) | `union1d`/`setdiff1d` je Ring | Kernel `Bewerter.ringe`, gleich, 10× |
| Stichproben (`_stichprobe`) | je Partner Form bauen und bewerten | alle Partner als Formmatrix, eine Bewertung `Bewerter.passt_stapel` (GPU ab K·M ≥ 200 000) |
| Ausgleich (`_ausgleich`) | scipy (MINPACK) mit Python-Aufruf je Iteration | Kernel `Ausgleich`: treue Übertragung von MINPACK lmder (qrfac, lmpar, qrsolv, enorm), gleiche Iterationszahl in 4 967 / 4 978 Fällen, 12× |
| Torus-Startwert (`Torus.passe`) | SVD je Probe-Nebenradius | Kernel `Seele` (ein Faden je r, Jacobi-Eigenzerlegung 3×3), gleiche Wahl, 6,9× |
| Grenzbereinigung (`_fehler`) | Schleife je Gebiet | Kernel `Bewerter.paare` über (Gebiet, Dreieck) |
| Zusammenlegen (`_vereinige_angepasst`) | ein Paar nach dem anderen | Helfer rechnen die Paare vorab in einem gleitenden Fenster (8 × Helferzahl), Übernahme in alter Reihenfolge und mit alter Regel |
| Kandidaten je Keim (`_keim`) | Typ nach Typ | Zylinder/Kugel/Kegel/Torus gleichzeitig in Helfern, Abbruchregel und Auswahl danach wie vorher |

**Helferprozesse** (`_Helfer`, ab 20 000 Dreiecken, Anzahl = logische Kerne / 2 − 2, höchstens 6; Umgebungsvariable `FEM_STL_HELFER`
setzt die Zahl, 0 = keine): `multiprocessing.Pool` mit spawn, das Hauptmodul wird beim Start ausgeblendet (sonst lädt jeder Helfer
`main.py` mit Qt/VTK); jeder Helfer baut das Netz aus Punkten und Dreiecken nach, `frei` liegt im gemeinsamen Speicher. Das Ergebnis hängt nicht
von der Helferzahl ab (Test). Gerät: die Kernel laufen auf der **CPU** – die Suchen und Ausgleiche sind klein und der Reihe nach (Gebiete
im Mittel < 100 Dreiecke); auf der GPU kostete schon der Start mehr, gebündelte Ausgleiche (ein Faden je Ausgleich) waren auf der Laptop-GPU
(float64 = 1/64) 9× langsamer als die Helfer. Die Zeit hängt daher an Takt und Kernzahl des Prozessors. Nach einer Änderung an
`stl_gpu.py` übersetzt Warp die Kernel beim ersten Import einmal (~15 s). Ohne Warp lehnt der Import mit Meldung ab (es gibt keinen
numpy-Rückfall mehr – eine Variante).

Erkennung Komplex fein 41,1 → 5,5 s, grob 20,6 → 3,0 s (69/95 und 62/95, je Typ gleich), Referenzhalterung fein **361 → 33,9 s** (112/481 statt
109, BC-Flächen 12/12), grob 193 → 25,5 s (127/481, BC 12/12); einfache Teile 222/222. B-Rep-Treffer Komplex fein 39/95 statt 40 (ein Torus
1,04 % statt 0,29 % Flächenabweichung bei 1 % Grenze, Rundungsverzweigung des Ausgleichs), grob 48/95. Das B-Rep selbst (Komplex fein 11,9 s)
ist Z11.

**Laufzeit B-Rep (Z11b, v4.2.29, Zahlen [33](33_entscheidungen_messwerte.md) § Z11b):** Referenzhalterung fein ganzer Import im Programm
(`on_import_cad`, STL → STEP → laden) **> 60 min (vor Runde Z, abgebrochen) → 178 s** (Erkennung 38 s, B-Rep 3 Läufe 56 s, STEP-Rundreise-Prüfungen
35 s, STEP schreiben 2 s, laden 13 s); Flächen aus Dreiecken **114 613 → 6 389**, 8 413 Flächen, auch nach der Drehung in den Modellrahmen gültig (entartete Formen mit Radius > 100 · Diagonale werden als Ebene gebaut), jede Fläche vernetzt sich wie das Anzeige-/Voxelnetz (Netzprobe im Bau und in der STEP-Rundreise, Flächen ohne Dreiecke → Rückfall). Facettierter Rückfall
`importer.mesh_to_solid`: bei sauber geschlossenem Netz direkte Schale (gemeinsame Kanten, `BRep_Builder`) statt Vernähen.

### Zweiter Durchgang, Vorschläge, Flächenkette (B-STL, v4.3.0)

Rückmeldung des Nutzers: nach dem Import viele kleine Flächen, die zusammengehören. Zahlen [33](33_entscheidungen_messwerte.md) § B-STL.

* **Zweiter Durchgang** (`Erkenner._zweiter_durchgang`, am Ende von `erkenne`, also schon im ersten Stand des STL-Fensters):
  Nachbarpaare (`gebietsnachbarn`) mit Vorfilter q = größter Eckenabstand des einen Gebiets an der Form des anderen (≤ 3 tol_d
  für große Gebiete, ≤ 30 tol_d für Kleingebiete und Restflächen); Bewertung (`_paar_bewerten`, je Gebietspaar zwischengespeichert):
  (b) Kleingebiet (< `KLEIN_DREIECKE` = 10 Dreiecke oder < `KLEIN_ANTEIL` = 0,1 % der Fläche) an der unveränderten Form des
  Nachbarn, (a/c) gemeinsamer Ausgleich (`_paarform`, kurzer Ausgleich zuerst) für gleiche Form bzw. Restfläche mit Nachbar.
  **Sicher** und übernommen nur, wenn alle Ecken ≤ tol_d, alle Normalen passen, jedes Teil so gut wie einzeln (Radienketten),
  der Ergebnistyp den größeren Flächenanteil trägt, kein Teil ab 10 Dreiecken mit exakter eigener Form (RMS < 0,05 tol_d) den
  Typ wechselt, nicht zwei Gebiete unter 10 Dreiecken verschiedenen Typs, und an einer Ebene mit anderem Typ nur ≤ 0,5 tol_d
  (`TYPWECHSEL_ABW`, Ebenen haben Vorrang). Je Runde jedes Gebiet einmal, Güte aufsteigend, bis nichts mehr dazukommt. Kleingebiete
  werden nicht als Rest gebaut (Z11 Nr. 9 machte den Körper ungültig), sondern in Nachbarn aufgenommen.
* **Vorschläge** (`Erkenner.vorschlaege`, STL-Fenster): nicht sichere Paare mit gemeinsamer Form bis 10 tol_d sowie „Freiform“:
  zwei gekrümmte Gebiete über eine fast tangentiale Grenze (< 5°, `FREIFORM_KNICK`), keine Radienkette und kein Teil mit exakter
  eigener Form, als eine Restfläche, wenn eine B-Spline-Fläche über der Ausgleichsebene (`brep_vorbereitung.BSplineAbbildung`) die
  Vereinigung trägt. Güte = Abweichung/tol_d + Knick/5° + nicht geteilter Randanteil des kleineren Gebiets (+ 1 für Freiform).
  Freiformflächen zerfallen beim Erkennen in viele Kegel-/Torusstücke (Komplex fein: 13 Freiformflächen → 230 Gebiete); sie
  automatisch zusammenzulegen mischte echte Rundungen hinein, daher nur als Vorschlag.
* **Flächenkette** (`flaechenkette`): Rundungen mit gleichem Querschnittsradius (`querschnittsradius`: Zylinder r, Torus-Nebenradius
  r, Kugel r), die über tangentiale Grenzen zusammenhängen – im STL-Fenster `gebietskette` (Knick < 2° auf ≥ 80 % der Grenze,
  Radius 1 % relativ), auf dem B-Rep `tangentiale_flaechenpaare(shape)` (Normalenwinkel ≤ 2° an drei inneren Punkten jeder
  gemeinsamen Kante, Flächennummern wie `Shape.faces()`) bzw. `flaechenkette_shape(shape, index)` – Einhängepunkt für das
  Hauptfenster (B1).
* Messung: `tests/messung_stl_px4.py --zaehlen` (Gebiete je CAD-Fläche, gemischte Gebiete, Nachbarpaare, Kleingebiete),
  `--ohne-zweiten` (Stand vorher).

### Kanten zuerst (B-STL-2a, v4.3.0)

Anlass: die Gebietsgrenzen liefen als Treppe entlang der Netzdreiecke; daraus entstanden Polygonkanten im Zickzack, an
denen keine Fläche sauber anlag (Flächen zerfielen in Einzeldreiecke). Zahlen [33](33_entscheidungen_messwerte.md) § B-STL-2a.
Code `src/geometry/kanten_aufbau.py`; Grundlage ist der Vorzeichenabstand s(x) jeder Form (`vabstand`, Gradient
`form.normale`).

* **Grenzen glätten** (`Erkenner._grenzen_glaetten`, letzter Schritt von `erkenne`): erst `streifen_aufloesen` – Gebiete
  unter 1 % der Netzfläche, deren Dreiecke ganz (alle Ecken ≤ tol_d) von den Formen der Nachbarn getragen werden (Streifen
  einer Verrundung, als eigene „Ebene“ erkannt), werden schichtweise an die Nachbarn mit dem kleinsten Normalenwinkel
  vergeben; dann `grenzen_glaetten` – Grenzdreiecke zweier Formgebiete gehen an das Gebiet mit den kleinsten Kosten
  Normalenwinkel [°] + `GLATT` (2,0) · Zahl der Nachbarn mit anderem Gebiet, zulässig nur bei allen Ecken ≤ tol_d auf der
  Form; 12 Runden, abgetrennte Stücke gehen zurück (`_ohne_splitter`).
* **Kantenplan** (`Kantenplan`, in `baue_koerper` nach `_ketten`): je Grenzkette zwischen zwei Gebieten mit Form
  (`kette_kurve`):
  * scharf (Normalenwinkel der Formen ≥ `SCHARF_GRAD` = 3°): Punkte per Gauß-Newton auf die Schnittkurve {s₁ = s₂ = 0}
    (`auf_schnitt`);
  * tangential: Punkte auf die Berührlinie (`auf_beruehrung`: auf der Form mit Vorrang Ebene > Zylinder > Kegel > Kugel >
    Torus, dort wo die Normale der anderen Form quer zur Kette keine Komponente hat);
  * an Freiform (eine Seite ohne Regelform bzw. mit Ausgleichsfläche): Punkte auf die Regelform projiziert.
  Ist die Berührlinie unbestimmt (zwei fast gleiche Formen, Torus/Torus oder Zylinder/Torus unter 2°), gilt die
  geglättete Kette auf der Vorrangform, wenn sie die andere Form so gut trifft wie die Netzpunkte (+ tol_d), höchstens
  1,5 Netzkanten wandert und netto kaum Fläche verschiebt (siehe unten).
  Durch die gezogenen Punkte Gerade bzw. Kreis, wenn alle ≤ tol_d und die Kurve dazwischen auf beiden Formen liegt; sonst
  Polygonzug durch die gezogenen Punkte (bereinigt, Mitten nachgezogen); scheitert das Ziehen, bleiben die Netzpunkte
  (bisheriger Weg `_kanten_geometrie`). Ketten an Restdreiecken bleiben unverändert.
* **Zickzack erkennen und glätten** (Idee des Nutzers: unklare Kanten finden; `zacken_maske`, `_entzacken`): ein Punkt
  ist eine Zacke, wenn der Zug an ihm und am Nachbarn um je ≥ `ZACKE_GRAD` (20°) abwechselnd nach links und rechts
  umlenkt (Seite bezogen auf die Flächennormale) – die Treppe der Netzdreiecke. Ein Polygonzug mit Zacken wird geglättet
  (Taubin λ/μ, Enden fest; schrumpft gekrümmte Kanten nicht) und wieder auf die Kante gezogen (Schnittkurve bzw.
  Vorrangform). Angenommen, wenn er auf den Formen liegt (Vorrangform ≤ tol_d, andere ≤ Spalt + tol_d), höchstens 1,5
  mittlere Stücklängen wandert und die **Flächenbilanz** stimmt: die vorzeichenbehaftete Verschiebung quer zur Kante
  ∫δ ds je Kantenlänge ≤ `ECKE_TOL` · tol_d (`_nettoschub`; Zacken wechseln die Seite und heben sich auf – eine Grenze
  auf den Betrag der Verschiebung lehnte fast alle geglätteten Kanten ab).
* **Ecken** (`Kantenplan._ecken`): je Knoten Kandidaten Newton-Eckpunkt aller Formen (`ecke`, nur wenn gut bestimmt),
  Fußpunkte auf den Kurven, Schnittpunkte der Kurven; gewählt wird der Punkt, den die meisten Kurven bis
  `ECKE_TOL` (3) · tol_d treffen, höchstens `ECKE_SCHUB` (10) · tol_d bzw. 2 % der kürzesten Kette vom Netzpunkt entfernt;
  an Restdreiecken bleibt die Ecke im Netzpunkt. Die Toleranz der Ecke deckt die Lücke zu den Kurven.
* **Flächenbau**: `_Baukasten.ecke/kante` nehmen Eckpunkte und Kurven aus dem Plan (`_kante_geplant`); die Verschiebung
  Kante ↔ Netzkette (`schub`) geht in das Band der Flächeninhaltsprüfung (`flaeche_vorbereitet(…, schub=…)`).
* **Stufe ohne Plan** (`_koerper_aus_netz`, `baue_koerper(…, ohne_plan=…)`, `Kantenplan(…, gesperrt=…)`): scheitert die
  Fläche eines Gebiets mit den geplanten Kanten, bekommt es im nächsten Durchgang wieder Netzkanten und -ecken; erst wenn
  es dann noch scheitert, wird es aus Dreiecken gebaut. Ohne diese Stufe ließ der Kantenplan mehr Flächen scheitern
  (Referenzhalterung grob 3 653 → 4 033 Flächen), mit ihr 3 637.

**Schnittstelle für den Flächenbau (B-STL-2b):** `baue_koerper` legt `info["kantenplan_daten"] = {"plan", "ketten",
"formen"}` ab.
* `ketten[i] = (idx, g, h)`: Netzpunkte der Kette (Knoten zu Knoten, geschlossen wenn `idx[0] == idx[-1]`), Gebiet links/rechts.
* `formen[g]`: Regelform des Gebiets, `None` bei Freiform mit Ausgleichsfläche; Gebiete ohne Eintrag sind Restdreiecke.
* `plan.kurven[i]`: `None` (Netzpunkte bleiben) oder dict mit `art` („linie“/„kreis“/„polygon“), `kurve`
  (`("linie", p0, e)` bzw. `("kreis", m, n, x, r)`, Polygon `None`), `t` (Parameter je Kettenpunkt, streng steigend, 0 im
  Anfangseckpunkt), `Y` (Punkte der Kante; Polygon: die Stützpunkte), `grenze` („scharf“/„tangential“/„freiform“),
  `formen` (Formen, auf denen die Kante liegt), `schub` (größter Abstand Kante ↔ Netzkette), `spalt`.
* `plan.ecken[v] = (Punkt, Toleranz)` je Netzknoten v; alle Kanten enden genau dort.
* `plan.n_typ`: Zahl der Kanten je Art (dazu „netz“).

### Flächen auf sauberen Rändern (B-STL-2b, v4.3.0)

Anlass: im STL-Fenster zusammengelegte Gebiete zerfielen im B-Rep wieder in Einzeldreiecke (Komplex fein „alle bis
Güte 40“: 188 Gebiete → 804 Flächen; Referenzhalterung grob ohne Übernahmen 395 zerfallene Gebiete). Zahlen und verworfene Wege:
[33](33_entscheidungen_messwerte.md) § B-STL-2b. Code `brep_vorbereitung.py` (`BSplineAbbildung`, `innen_stuetzen`,
`rand_stuetzen`, `Netzabbildung`, `Ebenenabbildung`) und `stl_import.baue_koerper`.

* **Ausgleichsfläche mit Stützpunkten:** `BSplineAbbildung` gleicht nicht mehr nur die Netzecken aus, sondern dazu Punkte
  im Inneren der Netzdreiecke (baryzentrisches Gitter, Abstand Gebietsausdehnung / `STUETZ_TEILUNG` = 40, auf den
  Dreieckskanten dreimal dichter; Gesamtgewicht
  0,1 · Zahl der Ecken) – ohne sie hatte die Fläche zwischen den Ecken langer, dünner Dreiecke keine Daten und bog sich bis
  4 000 tol_d weg. Geprüft wird weiter: alle Netzecken ≤ tol_d. Knotenzahl je Richtung nach der Ausdehnung in mm (kurze
  Richtung ≥ n/3), höchstens 40, bei Seitenverhältnis ≥ 4 längs 96 (64 überall: Referenzhalterung grob 1 899 statt 1 931 Flächen,
  aber 193 statt 141 s).
* **An den Rand gebunden:** im Flächenbau zuerst ein Ausgleich mit Punkten auf den Randkanten aus dem Kantenplan (Gewicht
  wie eine Netzecke, Variante „rand“), sonst die Fläche nur über Ecken und Dreiecke („netz“); ist eine Fläche im Verbund
  ungültig, die andere Variante. Flächeninhalt ±1 % (genaue Integration `SurfaceProperties(…, 1e-6)` – die
  Standardintegration lag bei Flächen mit vielen Knoten bis 23 % daneben). Kantentoleranz bis 1,5 × größte Abweichung der
  Stützpunkte + tol_d: die geraden Netzkanten am Gebietsrand sind Sehnen der wahren Fläche, die Kante ist so genau wie das
  Netz. Parameterkurven auf Ausgleichsflächen vorab in Stücke einer Knotenweite geteilt und nie auf zwei Pole gekürzt
  (eine 64 mm lange Gerade lag sonst bis 57 tol neben der Fläche).
* **Parameter:** Ausgleichsebene; ist das Gebiet über der Hauptachse nicht eindeutig (Normalen > 75° geneigt), die
  Richtung mit dem kleinsten größten Winkel zu allen Dreiecksnormalen; sonst die **Netzabwicklung** (`Netzabbildung`:
  Rand nach Bogenlänge auf den Einheitskreis, innen Mittelwert-Koordinaten nach Floater 2003; Ring: Ränder nach dem
  Winkel um die Ringachse).
* **Wer bekommt eine Ausgleichsfläche:** Freiform ab 2 Dreiecken (vorher 10) und Formgebiete ohne Trägerfläche (Kegelspitze,
  Kugelpol, Kegel fast eben) bzw. Kappe mit einer Randkante; im Rückfall eines Formgebiets nach ShapeFix zuerst die
  Ausgleichsfläche über (u, v) der Form, dann über der Ebene/Netzabwicklung – erst wenn alles scheitert, Dreiecke. Diese
  Gebiete nennt der Bericht (`aus_dreiecken`, Nummer wie im STL-Fenster).
* **Kreisbögen im Flächeninhalt:** die Fläche zwischen Bogen und Sehnen r²/2 · (Δφ − sin Δφ) gehört zum Toleranzband
  (grobe Netze: ein Bogen aus 3 Netzpunkten, kleine Ebenen bis 97 % „daneben“).
* **Probebau** (`probebau`): dieselbe Trägerfläche bzw. Ausgleichsfläche ohne Ränder – Schutz im STL-Fenster
  ([34](34_ui.md)).
* Ausgleichsflächen werden über die Runden von `_koerper_aus_netz` zwischengespeichert (`netz._frei_speicher`).
* **Teilen statt Dreiecke** (`_freiform_teilen`, Vorstufe von `baue_koerper`): ein Freiformgebiet, das keine
  Ausgleichsfläche mit ≤ 40 Knoten je Richtung trägt, wird entlang kurzer Schnitte in zwei (höchstens wenige) Teile
  geteilt – Vorzeichen des Fiedler-Vektors des Dreiecksgraphen, Splitter zur anderen Seite (`_halbieren`); ein Gebiet,
  dessen Rand zweimal durch dieselbe Ecke läuft (eingeschnürt; der Draht berührt sich dort selbst), an dieser Engstelle
  (`_an_engstelle`: die Dreiecksfächer um die Ecke sind Keime, jedes Dreieck zum näheren Keim im Dreiecksgraphen). Eine
  einzige Fläche mit bis zu 96 Knoten hätte den Referenzhalterung-Ring auch getragen, aber mit 4 224 Polen (Vernetzen 10 s je Fläche).
  In `_koerper_aus_netz` wird eine Freiform, die mit und ohne Kantenplan scheiterte, erst geteilt (`teilen`), dann aus
  Dreiecken gebaut; die Teile sind neue Gebiete (Kantenplan, Variante „rand“ zuerst).
* **Rundenablauf:** ein Freiformgebiet, das in einer Runde scheiterte, versucht in der nächsten die andere Variante
  zuerst (STEP-Lesen: mal „rand“, mal „netz“ gültig); ab Runde 5 gehen Gebiete ohne Zwischenstufe in die Dreiecke (sonst
  reichten die 7 Runden nicht und der ganze Körper wurde facettiert).
* **Enden in (u, v):** auf Ausgleichsflächen werden Kurvenenden, deren Bildpunkte ≤ tol auseinander liegen, auf denselben
  Parameterpunkt gezogen (Kurvenenden treffen die Ecke nur bis ~1e-4 mm).

**Nachbesserung v4.3.1 (Rückmeldung des Nutzers, SSBAP02):**
* **Knicke** (`_an_knicken`, Vorstufe in `_freiform_teilen`): ein Gebiet mit scharfen inneren Kanten wird an diesen
  getrennt, ebene Teile werden Ebenen – Freiform ab einem inneren Knick ≥ `KNICK_TEILEN` (45°), ein Formgebiet nur, wenn
  Dreiecke mit Normale > `FREMD_WINKEL` (60°) neben der Formnormalen ≥ `FREMD_ANTEIL` (10 %) seiner Fläche haben. Anlass:
  6 Seiten und Boden einer Sechskanttasche als „Zylinder“ erkannt (alle Ecken auf dem Umkreis), die Ausgleichsfläche lief
  glatt über die Kanten – jetzt 7 Ebenen, einzeln wählbar.
* **Löcher:** nach der Rundreise der gekrümmten Flächen eine Rundreise des ganzen Körpers (`_step_rundreise_fehler(…,
  True)`); Flächen, die im ganzen Körper kein Anzeigenetz bekommen, gehen in die nächste Runde (SSBAP: 2 Löcher → 0).
* **Stützpunkte an der Knotenweite** (`BSplineAbbildung(…, dreiecke=…)`): die Stützpunkte werden bei jeder Verfeinerung mit
  halber Knotenweite neu gesetzt (mindestens Ausdehnung / 400). Mit festem Abstand lagen sie in großen Dreiecken neben
  vielen kleinen gröber als die Knoten – die Fläche traf alle Netzecken, schlug dazwischen aber aus (Flächeninhalt +20 %,
  Flächenelement bis 19-fach).
* **Teilen tiefer:** `_halbieren` bis 5 Ebenen, ab 3 000 Dreiecken über Graphabstände zu zwei entfernten Keimen.
* **Automatisch zusammenfügen** (`glatt_zusammenfuegen`, Knopf im STL-Fenster): Nachbarpaare mit mittlerem Knick ≤
  `GLATT_KNICK` (10°) werden zu einer Freiform vereint, wenn keine scharfe Kante darin liegt und das Ergebnis über einer
  Ebene eindeutig oder eine Scheibe/ein Ring ist. Regelformen bleiben, außer Bruchstücken: Fläche ≤ `GLATT_KLEIN` (0,5 %
  der Bauteiloberfläche) und – gekrümmt – Normalen über < `GLATT_SPANNE` (15°; Schalenstücke SSBAP Median 7–10°, echte
  Bohrungen/Rundungen 26–80°) bzw. – eben – ringsum glatt angeschlossen. Ohne diese Schutzregeln verschluckte die
  wachsende Freiform Rundungen (Komplex fein 188 → 14 Gebiete, Referenzhalterung → 97 Zylinder).
  Q2 (v5.0.0): Verfahren unverändert; `glatt_zusammenfuegen(…, melder)` meldet jetzt auch innerhalb einer Runde (Abbruch,
  Fortschritt im STL-Fenster); die Anzeige der Änderungen (Farbe je Gebiet, Hervorhebung) steht in [34](34_ui.md) § Auswahl, Flächenkette
  und Vorschläge.
* **Bericht:** Gebiete ohne Trägerfläche (still aus Dreiecken) zählen zu `aus_dreiecken`.

### Protokoll und Klickzeit im STL-Fenster (ST1, v5.3.15)

Jede Aktion im STL-Fenster steht im Protokoll (`protokoll.aktion`, Dekorator `_protokolliert` in `stl_import_dialog.py`): Zeile „… …“ beim
Beginn, danach „…: x.xx s“ (ab 2 s als Warnung „(langsam)“). Betroffen: Laden/Erkennen, Neu erkennen, Zusammenfügen, Automatisch,
Als Restfläche, Rückgängig, Vorschläge (übernehmen/ablehnen/bis Güte), Übernehmen, Klick im Bild, Flächenkette. Der gesamte Import
mit/ohne Vorschaufenster (`_stl_zu_step`) wird ebenfalls protokolliert. Dauert eine Aktion länger als 15–600 s (je nach Aktion), schreibt
`faulthandler` den Python-Stapel aller Fäden in die Absturzdatei der Sitzung – ein Hänger ist dann im Fehlerbericht erkennbar.
Der Klick selbst war nie langsam (Nachstellung unten); eine Beschränkung des Pickers auf das Netz wurde versucht und verworfen (test_ui: nur noch 1 statt ≥2 Gebiete getroffen). Messung Slider.stl: Klick max 0,22 s, Zeilenwahl 1 ms, Kette 2 ms.
