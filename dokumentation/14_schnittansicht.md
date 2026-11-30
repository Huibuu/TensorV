# 14 – Schnittansicht und Schnitt-Werkzeug

[← Hauptdokument](00_INDEX.md)

Beteiligte Dateien: `src/main.py` (Steuerung), `src/clip_gizmo.py` (Werkzeug), `src/postprocessing/section_cap.py` (Geometrie).

## Grundprinzip

* **Eine** globale Ebene `MainWindow.clip_plane` (`vtk.vtkPlane`). Behalten wird die Seite `n·(x − o) ≥ 0` (in Normalenrichtung).
* CAD, Voxelnetz, BC-Actors und Auswahl bekommen die Ebene als **GPU-Clipping-Plane** (`mapper.AddClippingPlane`) –
  sofort, ohne Neuberechnung. Neu angelegte Actors prüfen `clip_action_btn.isChecked()` und hängen die Ebene ebenfalls an.
* Die **Ergebnisfläche** wird zusätzlich exakt geschnitten, und eine **Schnittfläche** (Kappe) mit Ergebnisfarben wird erzeugt.
* Das **Vergleichsfenster** nutzt dieselben Funktionen (`clip_by_undeformed`, `build_section_cap`) über
  `VariantVolume.section` mit dem gespeicherten Knotenfeld der Variante ([15](15_varianten_vergleich.md)). Seit v3.7.1
  wird es genauso bedient (ab v3.8.0 Knöpfe „Schnitt“ / „Schnitt bearbeiten“ mit Icon), dasselbe Werkzeug in jeder Ansicht (eine
  gemeinsame Ebene), GPU-Vorschau beim Ziehen, exakter Schnitt beim Loslassen.

## Ergebnisse: zwei Ansichten

| Ansicht | Außenfläche | Schnittfläche |
|---|---|---|
| CAD-Ansicht (`result_cad_mode`) | `clip_by_undeformed`: CPU-Schnitt, entschieden über die **unverformte** Lage der Punkte | `build_section_cap` aus der Kontur der geschlossenen Roh-CAD-Fläche (`cache["cad_raw"]`), Felder exakt interpoliert, dann verformt |
| Voxelansicht | GPU-Clipping der Voxelhülle | `solid_result_mesh.slice(...)` (Voxeltreppe gewollt), minimal zum Betrachter versetzt |

**Schnitt in der verformten Lage (ab v4.2.13, G5).** Die Ebene steht dort, wo sie im Bild gezeichnet ist – auch bei großer
Überhöhung (vorher wurde in der unverformten Lage geschnitten und danach verformt; die Schnittkante lag dann neben der Ebene).
* Außenfläche (CAD-Ansicht): `clip_by_undeformed(surf, surf.points, …)` – entschieden über die **verformten** Punkte.
* Schnittfläche: `build_section_cap_deformed(cad_raw, raw_u, …)`: Kontur aus der mit `Überhöhung·u` verformten Roh-Fläche
  (`cache["raw_u"]` = Verschiebung an den Rohpunkten, einmal je Lösung per `VoxelFieldMapper`), Kappe in der Ebene triangulieren und
  unterteilen; die unverformte Stelle je Punkt folgt aus `x0 = x − Überhöhung·u(x0)` (Festpunkt-Iteration, ≤ 4 Schritte, bei
  Überhöhung × Dehnung ≪ 1 konvergent), dort werden die Felder interpoliert. Punkte der Kappe liegen exakt in der Ebene.
* Ändert sich der Faktor (Skalierung, Animation), baut `_set_deformation_factor` den Schnitt neu auf (wie bisher).
* Voxelansicht: schneidet schon immer das verformte Voxelnetz. Vergleichsfenster und Schnittkräfte (`section_forces`: Gleichgewicht
  an der **unverformten** Ebene, lineare Theorie) bleiben bei der unverformten Lage; bei Überhöhung ≠ 0 gehören die Schnittkräfte
  also zur Ebene in der unverformten Lage.
* Test: `test_warnungen` (Überhöhung 40, Ebene x = 30: Schnittfläche 463 Punkte, Abstand zur Ebene < 10⁻¹⁴ mm; Außenfläche
  auf der behaltenen Seite). Nicht gemessen: Rechenzeit bei der Animation mit Schnitt (Iteration kommt je Bild hinzu).

## Ablauf

### Einschalten (`on_clip_toggled(True)`)
1. Modell-Hüllquader (`_model_bounds`: CAD, sonst Voxel). Liegt die Ebene außerhalb oder **innerhalb 2 % am Rand**
   (z. B. auf einer Symmetriefläche bei 0) → Ursprung in die Modellmitte
2. altes Werkzeug entfernen, `ClipGizmo` erzeugen, Sichtbarkeit nach „Schnittansicht bearbeiten“
3. GPU-Clipping für CAD- und Voxel-Actors
4. `_apply_section_view()`
5. Statustext mit Bedienhinweis

### Ziehen am Werkzeug (`_on_clip_plane_changed(n, o, final=False)`)
* Ebene setzen; Ergebnis-Actor auf die **volle** Fläche zurück (`_set_result_input`) mit GPU-Clipping → sofortige Vorschau
* Schnittfläche ausblenden

### Loslassen (`final=True`) → `_apply_section_view()`
1. alte Schnittfläche entfernen
2. CAD-Ansicht: `clip_by_undeformed(surf, cache["base"], n, o)` → `_set_result_input(clipped)`, GPU-Planes vom Ergebnis entfernen;
   `build_section_cap(cache["cad_raw"], n, o, pitch, mapper, voxel_mesh, scale, field_names)`.
   Fehler → Meldung, Rückfall auf GPU-Clipping ohne Kappe.
3. Voxelansicht: volle Hülle + GPU-Clipping; Kappe = Voxelschnitt (Ebene über `_safe_origin` minimal verschoben, falls sie
   auf Voxelknoten liegt; Kappe um 0.02·pitch zum Betrachter versetzt gegen Flimmern auf Hüllflächen)
4. Kappe: einheitliche Normalen `−n` (Voxelschnitt hat gemischt orientierte Polygone → sonst gesprenkelt),
   `add_mesh` mit `mesh_kwargs` und dem Skalenbereich der Außenfläche, `_sync_section_colors()`
5. Dauer in der Konsole („Schnittansicht aufgebaut in …“): ca. 0,2–0,9 s bei 1–3 Mio. Dreiecken

### Ausschalten (`on_clip_toggled(False)`)
Werkzeug und Kappe entfernen, volle Ergebnisfläche zurück, `clip_plane` aus allen Mappern entfernen.

### Farben
`_set_result_input(ds)` aktiviert vor jedem Netztausch die gewählte Ergebnisart (`ds.set_active_scalars`): Der Mapper
färbt nach dem **aktiven** Feld seines Netzes (UsePointData). Ohne das zeigte das Ziehen Farben eines anderen Feldes (Fix v2.4.0).
`_sync_section_colors()` gibt der Kappe dieselbe Farbtabelle, denselben Bereich und dasselbe Feld wie der Außenfläche.

### Zusammenspiel mit LOD
Beim Drehen zeigt `_lod_begin` die grobe Fläche mit `clip_plane` als GPU-Clipping (die volle Fläche ist schon CPU-geschnitten).

## Schnittkräfte (ab v3.10.0, Roadmap I2.2, `postprocessing/section_forces.py`)
Bei aktiver Schnittansicht berechnet `_update_section_forces` die über die Ebene übertragenen Kräfte und zeigt sie im
Auswertungsbaum („Schnittkräfte (sichtbarer Teil)“) und in der Statuszeile: Fläche und Schwerpunkt der Schnittfläche,
Normalkraft N (Zug/Druck), Querkraft Q, Biegemoment M_b, Torsionsmoment M_t, Kraft- und Momentvektor um den
Schwerpunkt – als Wirkung des weggeschnittenen auf den sichtbaren Teil (Seite der Normale).
* **Eine Vorzeichenkonvention (ab v4.2.17):** `section_forces`, Hauptfenster (Baum und Statuszeile), `format_section_forces`
  und `Ergebnis.schnittkraefte` (Python-Schnittstelle, [37](37_python_schnittstelle.md)) liefern dieselben Zahlen:
  **F, M = Wirkung des weggeschnittenen Teils (hinter der Ebene) auf den sichtbaren Teil (Seite der Normale n)**, M um den
  Flächenschwerpunkt. Mit der Außennormale des sichtbaren Teils (−n): N = −F·n (> 0 Zug, der weggeschnittene Teil zieht
  den sichtbaren zu sich), Q = |F + N n|, M_t = −M·n, M_b = |M + M_t n|. Die Skalare N, Q, M_t, M_b haben sich
  gegenüber v4.2.16 nicht geändert; verdreht hatten sich nur die Vektoren F, M (und `F_stress`, `M_stress`, `Q_vec`,
  `M_b_vec`) in `section_forces` und `schnittkraefte`, die bis v4.2.16 die Gegenkraft lieferten, während das
  Hauptfenster sie negierte (und M_t nicht, sodass M_t neben dem M-Vektor mit falschem Vorzeichen stand).
  Tests: `test_ui` (K3: F_z = +40 000 N, Baumtext = Rückgabewert), `test_submodell` (Zug: F·n < 0, N = −F·n, Text),
  `test_solver_physics` (Kragbalken, Querkraft des Wurzelteils auf den Endteil F_y > 0).
* **Berechnung aus dem Gleichgewicht:** Der Solver liefert `nodal_forces` = K_elem·u je Knoten (ohne Kontakt-, Lager-,
  Stabilisierungsfedern). F = +Σ K_elem·u über die Knoten hinter der Ebene (v4.2.16 und früher: −Σ, Gegenkraft), M entsprechend um den Schwerpunkt. Innere
  Knoten tragen nur ihre äußere Last bei – das Ergebnis ist im Gleichgewicht der FE-Lösung exakt und netzunabhängig
  (Kragbalken: Q = 100,000 N, M_b auf 0,0 % bei drei Schnitten; K3: N = −40 000,0 N).
* **Kontrollwert:** Integral σ·n über die CAD-Schnittfläche (Kantenmitten-Regel je Dreieck). Weicht dort ab, wo das
  Spannungsfeld grob aufgelöst ist (Querkraft Kragbalken mit 10/20/40 Voxeln über die Höhe −4,7/−1,1/−0,3 %); wird im
  Baum als „Kontrolle aus den Spannungen“ angezeigt.
* **Grenzen:** Kräfte über eine Kontaktfuge zählen nicht (nur Material); die Anfangsspannung vorgespannter Schrauben
  ist nicht enthalten (Hinweis im Baum).
* Zwischenspeicher je (Lösung, Ebene) – die Animation baut den Schnitt neu, rechnet die Kräfte aber nicht neu.

## `section_cap.py`

| Funktion | Zweck |
|---|---|
| `plane_basis(normal)` | Orthonormalbasis (n, u, v) |
| `_safe_origin(points, n, o)` | liegen Punkte (fast) exakt in der Ebene (|d| < 1e-7·Diagonale), Ursprung um 3,7e-7·Diagonale verschieben – sonst entartete Schnitte (Symmetrieebenen, Voxelknoten, Unterteilungs-Mittelpunkte) |
| `section_loops(surface, n, o)` | `vtkCutter` → `vtkCleanPolyData` (Toleranz 1e-6·Diagonale) → `vtkStripper` → geschlossene Konturen als Punktarrays |
| `triangulate_loops(loops, n)` | 2D-Projektion; **Verschachtelungstiefe** je Kontur (Punkt-in-Polygon mit Kantenmitte) → gerade = Material (gegen den Uhrzeigersinn), ungerade = Loch (im Uhrzeigersinn) → `vtkContourTriangulator` |
| `build_section_cap(cad_surface, n, o, pitch, mapper, voxel_mesh, scale, field_names, max_triangles=250000)` | Konturen → Fläche → `subdivide_long_triangles(pitch)` → Felder per `VoxelFieldMapper` an den unverformten Punkten → Punkte um `scale·Verschiebung` verschieben |
| `clip_by_undeformed(surf, base_points, n, o, field_names=None)` | Abstand d der unverformten Punkte; Dreiecke komplett d ≥ 0 behalten, komplett < 0 verwerfen; nur der Randstreifen wird kompakt herausgelöst und mit `vtkClipPolyData` (Skalar d) exakt geschnitten; Zusammensetzen mit allen Punktfeldern. ~0,5 s für 2,8 Mio. Dreiecke / 31 Felder |

Verifiziert: Kappenflächen stimmen mit dem Schnitt der geschlossenen Referenzfläche überein (z. B. Lochplatte 90,000 mm²).

## `clip_gizmo.py` – Werkzeug

`ClipGizmo(plotter, bounds, normal, origin, on_change)`:

* **Darstellung**: eigener `vtkRenderer` auf Ebene 1 (`ren_win.SetNumberOfLayers(2)`, nicht interaktiv) → immer im
  Vordergrund. Kamera wird bei jedem Rendern aus dem Hauptrenderer kopiert (`StartEvent` → `_sync_camera`).
* **Geometrie** im lokalen System (x = u, y = v, z = n), Größe `size = 0.16·Modelldiagonale`:
  3 Pfeile (rot/grün/blau = u/v/n) und 3 Halbkreisbögen (Radius 0.72·size) mit Pfeilspitzen an beiden Enden,
  graue Mittelkugel. Lage über eine gemeinsame `UserMatrix` (R | o) – Ziehen ändert nur die Matrix.
* **Ebene**: halbtransparentes Quadrat (Kante 0.76·Diagonale, Deckkraft 0.07) mit Rahmen im **Hauptrenderer**
  (tiefenrichtig, nicht anwählbar), um 2e-3·Diagonale in Normalenrichtung versetzt (sonst Z-Fighting mit der Kappe).
* **Trefferprüfung** `_pick(x, y)` in Bildschirmkoordinaten: Abstand der Maus zu den projizierten Pfeilachsen bzw.
  Bögen (`PICK_PIXELS = 10`). Bewusst ohne VTK-Picker – dieser traf die dünnen Griffe unzuverlässig.
* **Verschieben** (Pfeil i): Mausweg projiziert auf die Bildschirmrichtung der Achse → Weltverschiebung;
  Strg rastet auf `10^round(log10(Diagonale/100))`. Rot/Grün verschieben nur das Werkzeug in der Ebene, Blau die Ebene.
* **Drehen** (Bogen i): Tangente des Bogens am Greifpunkt; Mausweg entlang der Tangente / Radius = Winkel;
  Strg rastet auf 15°; `R = Rot(Achse, Winkel) · R0`, Drehpunkt = Werkzeugmitte.
* **Hervorhebung**: Griff unter der Maus gelb (`hover`).
* API: `press(x, y) → bool`, `drag(x, y, snap)`, `release()`, `hover(x, y) → bool` (neu zeichnen?), `set_visible`,
  `set_plane`, `remove`, Eigenschaften `normal`, `origin`, `dragging`, `visible`.
  `on_change(normal, origin, final)`: `final=False` während des Ziehens, `True` beim Loslassen.

Die Maus-Ereignisse kommen aus `CustomStyle` (main.py): `left_press` → `press`; Treffer → keine Kameradrehung.
