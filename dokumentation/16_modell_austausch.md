# 16 – Modell-Austausch (STEP-Update mit Übertragung der Randbedingungen)

[← Hauptdokument](00_INDEX.md)

Dateien: `src/geometry/face_matching.py` (Abgleich), `src/model_swap_dialog.py` (Prüfdialog), `main.py`
(`on_swap_model`, `_apply_model_swap`, Knopf „Modell austauschen“ im Setup).

## Ablauf

1. `on_swap_model(file_path=None)`: Modell vorhanden? → neue STEP wählen
2. `load_step_parts(neu)`, `plan_bc_transfer(self.bcs, self.cad_parts, new_parts)` (Wartecursor)
3. alle BCs `auto` → direkt übernehmen; sonst `ModelSwapDialog` (Abbrechen = **nichts ändern**)
4. `_apply_model_swap(...)`:
   * neue BC-Beschreibungen erzeugen, **solange die alten noch existieren**; Flächennetze direkt aus der
     OCP-Tessellierung (`FaceInfo.tri_points/tri_faces`, keine STL-Umwege)
   * Drehmoment: `torque_center += Schwerpunkt(neue Flächen) − Schwerpunkt(alte Flächen)` (flächengewichtet)
   * Einstellungen sichern (Material, pitch, project_file, Preset, Auflösung, Cut-Cells, Schwerkraft)
   * `on_new_project()` → `project_file` zurück → `on_import_cad(file_path, parts=new_parts)` (kein zweites Laden)
     → Einstellungen zurück → BCs mit `_apply_bc_to_selection(..., override_faces=...)` anlegen (Bauteilindex für
     Schraubenvorspannung kommt aus `part_idx` der neuen Fläche)
   * wenn pitch gesetzt → `on_voxelize()`; Zusammenfassung in Statusleiste, bei Änderungen/Löschungen als Meldung
   * Parameter `voxelize=False` (von „Geometrie anpassen“ genutzt): nicht neu voxelisieren, `pitch = None`;
     `title` = Anfang der Meldung. Siehe [18](18_geometrie_anpassen.md#übernehmen-mainwindow_apply_geometry_edit).

## Abgleich (`face_matching.py`)

### Merkmale (`FaceInfo`, `face_info`, `model_faces`, `part_faces`)
Flächenreihenfolge je Bauteil: `geometry_edit.ordered_faces` (feste Reihenfolge einer IndexedMap) – dieselbe wie bei
„Geometrie anpassen“ ([18](18_geometrie_anpassen.md#flächenindizes)). `part_faces(shape, part_idx, start_index,
lin_tol)` liefert die FaceInfos eines Bauteils.
Je Fläche: Typ (`PLANE`, `CYLINDER`, `CONE`, `SPHERE`, `TORUS`, `OTHER` über `BRepAdaptor_Surface`), Flächeninhalt,
**Flächenschwerpunkt aus der Tessellierung** (`face.center()` liegt bei Zylindern auf dem Mantel – unbrauchbar),
Außennormale (Ebene), Achsrichtung/-punkt + Radius (Zylinder/Kegel), Radius (Kugel), Tessellierung
(`BRepMesh_IncrementalMesh`, Toleranz 1e-3·Modelldiagonale; Orientierung REVERSED berücksichtigt) und
**flächengleichmäßige Abtastpunkte** (`N_SAMPLES` = 500 Zufallspunkte, Seed fest, + alle Eckpunkte).
`sample_spacing = sqrt(Fläche / Anzahl Punkte)`.

### Überdeckung
`_coverage(punkte, kdtree, tol)` = Anteil der Punkte, deren nächster Nachbar im KD-Baum näher als `tol` liegt.
Toleranzen: `tol_geo = 2e-3·Diagonale`, je Fläche `max(2.5·sample_spacing, tol_geo)`.
`_same_surface(a, b, tol)`: gleiche Trägerfläche – Ebene: Normalen parallel (> 0.999) und gleicher Abstand;
Zylinder/Kegel: Achsen parallel, gleicher Radius, Achsabstand < tol.

### Entscheidung je alter Fläche (`match_face`)
Kandidaten: gleicher Typ, Schwerpunktabstand ≤ Suchradius + sqrt(A_alt + A_neu); Suchradius Standard 0,15·Diagonale.

1. **Neue Flächen auf der alten** (gleiche Trägerfläche und ≥ 90 % (`COVER_ON`) der neuen Fläche liegt auf der alten):
   Überdeckung der alten durch ihre Vereinigung ≥ 97 % (`COVER_AUTO`) → **auto** („unverändert“ bzw. „in n Flächen geteilt“);
   ≥ 50 % (`COVER_SUGGEST`) → **suggest** („beschnitten“)
2. **Eine neue Fläche enthält die alte** (gleiche Trägerfläche, alte zu ≥ 97 % überdeckt) → **suggest** („vergrößert“)
3. **Ähnlichste Fläche** (`_similarity_cost`, nur gleicher Typ, Abstand ≤ Suchradius, Flächenverhältnis 1/3…3,
   Radiusverhältnis 0,5…2, Normalen/Achsen ausgerichtet > 0.9): Kosten = Abstand/Suchradius + |ln Flächenverhältnis|
   (+ |ln Radiusverhältnis|) + 5·(1 − Ausrichtung) → **suggest** mit Begründung („verschoben um x mm“, „Radius a → b mm“, „Fläche n %“)
4. nichts → **delete**

### Je Randbedingung (`plan_bc_transfer` → `list[BCTransfer]`, `new_faces`)
* alle Flächen auto → `auto`; alle delete → `delete`; sonst `suggest`. Neue Flächen = Vereinigung der Vorschläge.
* Dieselbe neue Fläche bei mehreren automatisch übertragenen BCs → alle betroffenen auf `suggest`
* `BCTransfer`: `bc_index`, `status`, `old_faces` (FaceInfo), `new_indices`, `reasons`
* `area_centroid(infos)`: flächengewichteter Schwerpunkt

### Geprüfte Fälle (synthetische Varianten, ~20 ms je Abgleich)
identisch → auto · Fläche geteilt → auto · Bohrung verschoben → suggest „verschoben um 5 mm“ ·
Radius geändert → suggest „Radius 8 → 10 mm“ · Bohrung entfernt → delete · ganzes Modell verschoben → suggest.

## Prüfdialog (`ModelSwapDialog`)

`ModelSwapDialog(plans, new_faces, bcs, old_parts, new_parts, auto_names, parent, style_sheet, bg_white, title,
finish_text)` (`title`/`finish_text` für „Geometrie anpassen“ umbenannt);
Ergebnis in `dlg.decisions = {bc_index: [neue Flächenindizes]}` (leer = löschen).

* links: Liste der zu prüfenden BCs mit Status (● offen + Begründung / ✔ übernommen / ✖ wird gelöscht),
  Kopfzeile mit den automatisch übertragenen; Knöpfe „Auswahl übernehmen“ (ohne Auswahl = löschen),
  „Randbedingung löschen“, „Vorschlag wiederherstellen“, „Fertig – Modell austauschen“, „Abbrechen (nichts ändern)“.
  Nach jeder Entscheidung springt die Auswahl zum nächsten offenen Punkt. Offene Punkte beim Fertigstellen →
  Rückfrage, dann aktuelle Auswahl übernehmen.
* Mitte: `QtInteractor(shape=(1, 2))`, Kameras gekoppelt. Links altes Modell (halbtransparent) mit der BC-Fläche
  (rot = Kraft, grün = Lager), rechts neues Modell (halbtransparent, Zellfeld `face_id`), Vorschlag/Auswahl orange,
  alte Lage als halbtransparenter „Geist“.
* **Bedienung wie im Setup** (Interaktionsstil `PickStyle`, auch von „Geometrie anpassen“ genutzt): linke Taste
  dreht, **Rechtsklick** wählt, die rechte Taste zoomt nicht (eigene Beobachter für RightButtonPress/-Release
  ersetzen die Standardbehandlung). **Hover**: Die Fläche unter der Maus im rechten Fenster wird orange
  halbtransparent hervorgehoben (`_schedule_hover` → `_do_hover`, 40 ms gedrosselt; Timer wird beim Schließen
  gestoppt).
* **Rechtsklick im rechten Renderer** (`_on_right_click`, `FindPokedRenderer`) → `toggle_at(x, y)` (hier immer
  additiv an/ab, auch ohne Strg):
  Sichtstrahl durch den Bildpunkt (`DisplayToWorld` bei z = 0 und 1), **eigener Möller-Trumbore-Schnitt** gegen alle
  Dreiecke (vtkOBBTree lieferte nicht alle Treffer) → Flächen entlang des Strahls, vorne zuerst. Der Schnitt ist die
  Modulfunktion `faces_along_ray(ren, x, y, v0, e1, e2, tri_face)`, die auch „Geometrie anpassen“ verwendet.
  Erster Klick: vorderste Fläche an/ab. **Erneuter Klick an derselben Stelle**: vorige Änderung zurücknehmen und die
  dahinterliegende Fläche wählen (Bohrungen hinter der transparenten Hülle erreichbar).
* Theme wie Hauptfenster.
* Nach dem Übernehmen (Modell-Austausch und Geometrie anpassen) wechselt das Hauptfenster in den Setup-Tab – die
  Ergebnisse sind verworfen, und im Auswertungs-Tab wählt ein Rechtsklick keine Flächen.

## Gesamtverschiebung / -drehung (ab v4.2.13, G5)
`estimate_rigid_transform(old_faces, new_faces, diag)` sucht eine starre Bewegung `x_neu = R·x_alt + t` (`RigidTransform`):
* Paare gleicher Flächen unter den 80 größten (`N_BIG`): gleicher Typ, Flächeninhalt ±2 % (`AREA_TOL`), Radius ±2 %.
* Zuerst reine Verschiebung (Abstimmung über die Differenzvektoren der Schwerpunkte), sonst Drehung + Verschiebung per
  RANSAC über je drei Paare (Kabsch, 500 Versuche, Ebenen-Normalen/Zylinderachsen müssen nach der Drehung passen), danach
  Verfeinern über alle Treffer. Bewertung = flächengewichteter Anteil der alten Flächen, die in der neuen Lage wiederkehren
  (Schwerpunkt ≤ 3·10⁻³·Diagonale, gleicher Typ und Fläche). Angenommen nur bei ≥ 40 % (`TRANS_ACCEPT`) **und** ≥ 25 Prozentpunkten
  mehr als ohne Bewegung (`TRANS_GAIN`); sonst wie bisher (keine Bewegung).
* Der Flächenabgleich (`match_face`) läuft danach mit den bewegten alten Flächen (`transform_face_info`). `BCTransfer.transform`
  trägt die Bewegung; die Begründung beginnt mit „Gesamtmodell verschoben um … / gedreht um …“. Bleibt nach der Bewegung alles
  eindeutig, ist die Randbedingung `auto` (kein Dialog); die Statusmeldung nennt die Bewegung.
* `MainWindow._bewegung_auf_bc`: Drehmoment-Bezugspunkt, Vektorwerte (Kraft/Verschiebung/Drehmoment …), `hinge_point`,
  `hinge_axis`, `remote_point`, `remote_moment`, `load_point`, `load_edge` werden mitbewegt bzw. mitgedreht (Modellsystem ↔ Rahmen
  über `_pt_rahmen`/`_pt_modell`). Der Geist im Prüfdialog steht in der bewegten Lage.
* Schalter `detect_transform=False` in `plan_bc_transfer` (Test des alten Wegs). Zeit ~0,03 s je Abgleich (Testmodell).
* Test: `tests/test_modell_austausch.py` (CPU): unverändert; Verschiebung (30, −12, 5) → t exakt, alles auto; Drehung 35° um
  schräge Achse + Verschiebung → 35,00°, Lager auf der bewegten Fläche (Abstand 0), Normale mitgedreht; Bewegung + Bohrung
  10 → 12 mm → Lager/Kraft auto, Druck Vorschlag („Radius 5 → 6 mm“); nur Bohrung verschoben → keine Gesamtbewegung.
* Grenzen: nur starre Bewegung (kein Maßstab); bei sehr symmetrischen Modellen gibt es mehrere gleichwertige Lösungen (es gilt
  die kleinere Drehung); `_apply_model_swap` mit einer echten Drehung ist nicht durch das Hauptfenster getestet, nur der Abgleich
  und die Funktionen.

## Grenzen
* Freiformflächen (`OTHER`) werden nur über Überdeckung und Ähnlichkeit (Fläche, Abstand) verglichen.
* Beim normalen „Projekt Laden“ greift der Abgleich nicht (es sind keine alten Flächendaten gespeichert).
