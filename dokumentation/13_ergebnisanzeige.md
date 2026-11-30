# 13 – Ergebnisanzeige (Auswertung)

[← Hauptdokument](00_INDEX.md)

## Kurz für Anwender

**Größe wählen.** Rechts unter „Ergebnis“ stehen zwei Felder: links die Gruppe (Verschiebung, Spannung, Dehnung, Kontakt,
Lagerreaktionen …), rechts die einzelne Größe. Mit Kontakt gibt es in Rapid und Exact die Gruppe „Kontakt“.

**Lagerreaktionen im Bild.** Gruppe „Lagerreaktionen“ wählen, dann „Alle Lager“ oder ein einzelnes Lager. An jedem Lager erscheint ein
Fenster mit den Kräften Fx, Fy, Fz und den Momenten Mx, My, Mz (der Bezugspunkt steht im Fenster). Die Fenster lassen sich mit der
Maus verschieben und mit × ausblenden; die Farben im Bild bleiben unverändert. Dieselben Werte stehen in der Ergebnisliste und im
Bericht. Bei einem Gelenk steht „Achse frei drehbar“.

**Kontaktkräfte.** Die Ergebnisliste nennt je Kontakt:
* **Normalkraft (Summe):** alle senkrecht auf die Fläche wirkenden Anteile zusammengezählt (maßgebend für Reibung und Presssitz).
* **resultierende Kontaktkraft:** die Gesamtkraft zwischen den beiden Teilen, mit Richtung zusammengefasst (Reibung eingeschlossen).

Bei runden Flächen (Welle in Buchse, Gewinde) heben sich Anteile in der Richtung auf; die Summe ist dort deutlich größer als die
resultierende Kraft.

**Kräftebilanz.** Bei Drehmoment-Lasten prüft die Bilanz Kräfte und Momente.

**Abspielen.** **▶ Schritte abspielen** öffnet das Abspielfenster: ◀ ▶ gehen ein Bild zurück oder vor, dazu Tempo, Bereich (von/bis)
und Schleife. Eine von Hand gesetzte Farbskala bleibt beim Abspielen erhalten, Messpunkte bleiben stehen.

**Messen und ausgeben.** „Punkt-Inspektor“ liest Werte an einer Stelle, „Pfad“ entlang einer Linie. **Messwerte (Excel)** im Reiter
„Bericht“ gibt Punkte und Linien über alle Schritte aus ([Bericht und Export](04_bericht.md)).

**Farbskala.** Steht an der Skala „über …“, liegen einzelne Stellen über dem oberen Skalenwert.

Weiter: [Bericht und Export](04_bericht.md) · [Materialstudie](05_materialstudie.md) · [Rechnen und Meldungen](06_exact_rechnen.md)

---

*Ab hier technische Einzelheiten.*

> **Code:** seit v4.3.0 (A5) in `src/fenster/ergebnis.py` (Ergebnisanzeige) und `src/fenster/auswertung.py` (Schnitt, Pfad, Messen, Ansichten), siehe [10](10_main_window.md); die Methodennamen sind unverändert.

## Ergebnisgrößen

Der Solver liefert Knotenwerte am Voxelnetz ([21](21_solver.md#ausgabe)). `update_results_visualization` schreibt sie als
`point_data` in das Voxelnetz (`self.actors["voxel"][0].mapper.GetInput()`):

| Anzeigename (`result_combo`) | Quelle in `computed_results` |
|---|---|
| `Verschiebung (mm)` | Betrag von `displacements` (zusätzlich Vektor `Verschiebung`, für die Verformung) |
| `Spannung Von-Mises (MPa)` | `nodal_stress_vm` |
| `Vergleichsspannung GDH (MPa)` | `nodal_stress_gdh` |
| `Spannung Worst Principal (MPa)` | `nodal_stress_wp` (betragsmäßig größter Hauptwert mit Vorzeichen) |
| `Hauptspannung S1/S2/S3 (MPa)` | `nodal_stress_p1/p2/p3` (S1 ≥ S2 ≥ S3) |
| `Spannung XX/YY/ZZ (MPa)` | `nodal_stress_xx/yy/zz` |
| `Spannung XY/YZ/XZ (MPa)` | `nodal_stress_xy/yz/xz` |
| `Dehnung Von-Mises (%)` | `nodal_strain_vm` |
| `Dehnung Worst Principal (%)` | `nodal_strain_wp` |
| `Hauptdehnung E1/E2/E3 (%)` | `nodal_strain_p1/p2/p3` |
| `Dehnung XX/YY/ZZ (%)` | `nodal_strain_xx/yy/zz` |
| `Dehnung XY/YZ/XZ (%)` | `nodal_strain_xy/yz/xz` (technische Gleitung γ) |
| `Kontaktdruck (MPa)` | `nodal_contact_pressure` – nur mit Kontakt; auf der CAD-Fläche direkt aus den Kontaktpunkten ([25](25_kontakt.md#7-ergebnisse)) |
| `Kontaktstatus` | ab v3.8.0: 0 offen (grau), 1 geschlossen/haftet (grün), 2 gleitet (orange), außerhalb ohne Wert – vom nächsten Kontaktpunkt (≤ 0,6 Voxel), feste Farbtabelle ([34](34_ui.md) § 4) |
| `Kontaktdruck roh (MPa)` |`nodal_contact_pressure_raw` – ohne Glättung (ab v3.7.0 Knotendruck der Kopplung je Knoten, gleich dem Kontaktdruck; bis v3.6 Kraft/Fläche je Punkt mit Schachbrett), zum Vergleich mit dem interpolierten Druck ([32](32_warnungen.md), [25](25_kontakt.md) § 13) |
| `Kontakt-Reibspannung (MPa)` | `nodal_contact_shear` – nur mit Reibung/Verbund-Schub |
| `Kontaktspalt (mm)` | `nodal_contact_gap` – nur reibungsfrei/Reibung |

Die zusätzlichen Größen (Schub, Hauptwerte, GDH) laufen über die Tabelle `EXTRA_NODAL_FIELDS` in `fenster/ergebnis.py` (von `main.py` importiert).
Fehlt eine gewählte Größe im Ergebnis (älteres Ergebnis), springt die Auswahl auf Von-Mises zurück.
Die Kontaktgrößen werden nur angeboten, wenn das Ergebnis sie enthält (`_sync_result_combo`); ebenso ab v3.5.0
**„Spannungsunsicherheit (MPa)“ und „(%)“** – der Fehlerschätzer ([21](21_solver.md)): hohe Werte zeigen Stellen, an
denen die Auflösung für die Spannung nicht reicht (Kerben, Lager, dünne Wände); er überschätzt eher (sichere Seite).
Rückfall ohne Knotenwerte (`nodal_stress_vm` fehlt): Zellwerte → `cell_data_to_point_data()` (nur noch historisch relevant).

Formeln: [24](24_mathematik_kennwerte.md).

**Hinweise zum Ergebnis** (ab v3.5.0): nach jeder Rechnung prüft `_update_result_warnings` Singularitäten, Streckgrenze,
große Verformung und schmale Kontaktzonen; Liste im Auswertungsbaum, orange Markierungen in der Ansicht (abschaltbar).
Ausführlich: [32](32_warnungen.md).

## `update_results_visualization()` – Ablauf

Aufgerufen nach dem Lösen sowie bei Änderung von Ergebnisart, Skalierung oder CAD-Checkbox.

1. Abbruch, wenn kein Ergebnis oder kein Voxelnetz vorhanden ist
2. `geom_key = (_result_version, Skalierung, cad_mode, Schnitt an)`. **Schneller Pfad:** Kommt der Aufruf von der
   Ergebnisart-Combobox und `geom_key` ist unverändert → `_switch_result_scalar()` (nur Farbfeld tauschen, keine Geometrie).
   **Zweiter schneller Pfad (ab v3.9.0, Roadmap A6):** Unterscheidet sich `geom_key` nur in der Skalierung →
   `_set_deformation_factor(scale)`: Punkte der vorhandenen Ergebnisfläche, der LOD-Fläche und des verformten
   Voxelvolumens werden nur verschoben (`Punkte += (f_neu − f_alt) · Verschiebung`, CAD-Fläche wie bisher
   `base + f · u`), in der Voxelansicht Normalen neu; danach Schnitt, Fähnchen, rendern. Kein `warp_by_vector` des
   ganzen Volumens, kein `extract_surface`, kein neuer Actor. Gemessen Referenzhalterung (2,6 Mio. Voxel): CAD-Fläche
   0,27 → 0,10 s, Voxelfläche 0,93 → 0,23 s je Änderung. Das Skalierungsfeld zeichnet erst nach Enter/Verlassen neu
   (`setKeyboardTracking(False)`; vorher bei jeder Ziffer, „100“ = drei Neuaufbauten), die Pfeile sofort.
3. Messpunkte löschen
4. Ergebnisfelder in das Voxelnetz schreiben (Tabelle oben)
5. `warped_mesh = voxel_mesh.warp_by_vector("Verschiebung", factor=scale)`
6. Anzeige-Oberfläche:
   * `cad_mode` (Checkbox an und CAD vorhanden): `_results_on_cad_surface(voxel_mesh, scale)` – glatte CAD-Fläche
   * sonst bzw. bei Fehler: Hülle des verformten Voxelnetzes (`extract_surface` + Normalen)
7. alten Ergebnis-Actor, LOD-Actor und Schnittfläche entfernen
8. Zustand setzen: `solid_result_mesh`, `result_surface`, `result_cad_mode`, `warped_cad`, `active_scalar`, `cmap_name`
9. `add_mesh` mit `mesh_kwargs` (scalars, cmap, `smooth_shading = not cad_mode`, `interpolate_before_map`), manuelle Skala
   mit Unter-/Überlauffarben; Farbbalken; Skalenfelder vorbelegen; Textfarbe passend zum Hintergrund
10. LOD-Actor vorbereiten (`_build_lod_actor`)
11. bei aktiver Schnittansicht `_apply_section_view()` ([14](14_schnittansicht.md))
12. Baumeintrag „Ergebnisse (Verformung)“ anlegen (einmalig); CAD-Deckkraft auf 0, Voxel-Deckkraft 0.2; rendern

`_switch_result_scalar()`: aktive Skalare des Netzes, `array_name`, Farbtabelle ("jet" für Verschiebung, sonst "turbo"),
Bereich (manuell oder Datenbereich) setzen, Farbbalken neu, Schnittfläche mitziehen (`_sync_section_colors`).

## Ergebnis auf der CAD-Oberfläche (`_results_on_cad_surface`)

Ziel: Spannungen auf der echten, glatten Bauteiloberfläche statt auf der Voxeltreppe zeigen.

Pro Lösung **einmal** aufgebaut (Cache-Schlüssel `(_result_version, Anzahl Bauteile)`), über
`field_mapping.build_result_surface` **je Bauteil** (Baugruppe: Felder mit den Ansatzfunktionen des eigenen Bauteils,
Budget anteilig nach Fläche, Kontaktgrößen aus den Kontaktpunkten, Punktfeld `_part`), danach zusammengeführt:
1. Bauteilnetz `extract_surface().triangulate()` → `cad_raw` (geschlossene Roh-Triangulierung, wird für die Schnittkonturen aufbewahrt)
2. `VoxelFieldMapper(voxel_mesh)` ([23](23_feldabbildung.md)) – Suche und Interpolation ab v3.1.0 auf der GPU
   (Referenzhalterung,6 Mio. Voxel: Ergebnisfläche 8,1 → 4,5 s, [27](27_geschwindigkeit.md))
3. `subdivide_long_triangles(surf, pitch, max_triangles=600_000)` – lange CAD-Dreiecke halbieren (Budget)
   Ab v4.1.11 laufen Schritt 1 und 3 (werteunabhängig) schon während der GPU-Rechnung in einem Hintergrund-Thread
   (`main._start_result_surface_prep` → `field_mapping.prepare_result_surface`, auf Kopien der Bauteilnetze); der
   Mapper aus Schritt 2 wird zwischen Solver und Anzeige geteilt (`main._shared_mapper`, nur bei gleichem Netzobjekt)
4. `refine_by_value(surf, ..., min_edge=0.5·pitch, tol=0.01)` – dort weiter verfeinern, wo sich Von-Mises, σxx/yy/zz
   oder die Verschiebung entlang einer Kante um mehr als 1 % der Spanne ändern (Kerben), bis 3 Mio. Dreiecke
5. alle Felder des Voxelnetzes an den Punkten interpolieren (trilineare Ansatzfunktionen der Zelle, die den Punkt enthält)
6. Cache: `{"key", "surf", "base" (unverformte Punkte), "scale", "lod", "cad_raw", "mapper", "voxel_mesh"}`

Bei anderer Skalierung werden nur die Punkte verschoben: `surf.points = base + scale·Verschiebung` (auch der LOD).
Keine Normalenberechnung (flache Schattierung; `compute_normals` kostete Sekunden).

> **Bekannte Eigenschaft:** Die Unterteilung erzeugt hängende Knoten (Nachbardreiecke werden nicht mitgeteilt). Für die
> Anzeige egal; Schnitte entlang der Anzeigefläche liefern aber zerrissene Konturen → Schnittkonturen daher aus `cad_raw`.

## LOD – grobe Fläche beim Drehen

Für große Ergebnisflächen (≥ `LOD_MIN_CELLS` = 400 000 Dreiecke) wird beim Drehen/Zoomen eine vereinfachte Fläche gezeigt:
* `_make_lod_mesh`: `vtkQuadricClustering` mit `LOD_DIVISIONS` = 300 Rasterzellen entlang der längsten Achse,
  `UseInputPointsOn` und Punktfeld `_pid` (Index in der vollen Fläche) → alle Ergebnisfelder bleiben erhalten,
  Skalierung bleibt synchron. Nur verwendet, wenn < 70 % der Dreiecke.
* `_build_lod_actor`: unsichtbarer Actor im Renderer (nicht anwählbar)
* `_lod_begin` (StartInteractionEvent): übernimmt Farbtabelle, Bereich, **Feldname explizit** (der Haupt-Mapper färbt
  nach dem aktiven Feld, auf der LOD-Fläche wäre sonst nichts aktiv → grau; Fix v2.3.4), Clipping-Planes
  (bei Schnittansicht zusätzlich `clip_plane`, weil die volle Fläche dann bereits per CPU geschnitten ist), Property;
  blendet LOD ein und die volle Fläche aus
* `_lod_end` (EndInteractionEvent): Rückschalten erst nach 150 ms (`_lod_timer`), damit Mausrad-Schritte nicht jedes Mal voll zeichnen
* `_lod_restore`: LOD aus, volle Fläche wieder ein (nur im Auswertungs-Tab)

## Farbskala

* automatisch: Datenbereich der sichtbaren Fläche
* „Manuelle Skala“: Min/Max-Felder; `update_clim_only` setzt nur den Bereich (blaue Unterlauf-, dunkelrote Überlauffarbe)
* solange die manuelle Skala aus ist, werden die Felder mit dem aktuellen Bereich vorbelegt (`_sync_clim_fields`)
* **Farbstufen** (ab v3.9.0, Roadmap I3.2): Feld „Farbstufen“ (0 = stufenlos, 2–32). `_apply_color_steps` setzt
  `lookup_table.n_values` (stufenlos = 256) und baut die Farbtabelle neu; Schnittfläche und LOD nutzen dieselbe
  Tabelle, der Farbbalken zeigt die Stufen. Bleibt beim Wechsel der Ergebnisart (auch im schnellen Pfad); der

## Animation der Verformung (ab v3.9.0, Roadmap I2.3)

Knopf **Animation** (Taste A, Gruppe Ergebnis): `QTimer` mit 25 Bildern/s, Faktor
`f = Skalierung · ½ (1 − cos 2πt/2 s)` (0 → eingestellte Skalierung → 0), je Bild `_set_deformation_factor(f)` ohne
Normalen. Fähnchen und Messpunkte sind während der Animation aus; beim Beenden steht wieder die eingestellte
Skalierung, die Fähnchen werden neu gesetzt. Endet von selbst bei neuer Lösung, neuem Netz, Wechsel in den
Setup-Tab. Gemessen: K3 3 ms, Referenzhalterung (2,6 Mio. Voxel, CAD-Fläche) 51 ms je Bild (~20 Bilder/s). Mit Schnitt wird die
Schnittfläche je Bild neu aufgebaut (langsamer).

**Unverformte Form:** keine eigene Kontur (Roadmap I3.5 verworfen) – das CAD-Modell über „Deckkraft“ halbtransparent
einblenden zeigt sie bereits (Hinweis Nutzer).

## Wert unter der Maus (ab v3.10.0, Roadmap I3.8)
Im Auswertungs-Tab zeigt die Statusleiste dauerhaft „Ergebnisart: Wert Einheit bei (x, y, z)“ für den Punkt unter der
Maus (`_schedule_hover_value` → `_hover_value`): höchstens 20 Abfragen je Sekunde (Timer 50 ms), `vtkCellPicker` auf
Ergebnis- und Schnittfläche, Wert des nächstgelegenen Eckpunkts der getroffenen Zelle (kein KD-Baum je Abfrage). Nicht
während Kamerabewegung und Animation; Kontaktstatus als Text.

## Hauptspannungs-Kreuze (ab v3.13.2, Roadmap I3.9)
Knopf **Hauptspannungen** (Gruppe Ergebnis, umschaltbar): an gleichmäßig verteilten Punkten der sichtbaren
Ergebnisfläche (inkl. Schnittfläche) je zwei Striche entlang der Hauptspannungsrichtungen **in der Fläche** – die
Hauptrichtung, die am meisten entlang der Flächennormale liegt, wird weggelassen (an einer freien Oberfläche ~0).
Rot = Zug, blau = Druck, Länge ∝ Betrag (größter Betrag = 0,9 Punktabstände), Striche unter 3 % des größten Betrags
entfallen. Auswahl der Punkte: Raster mit Würfeln von ~1/30 der Modelldiagonale (vergrößert, bis höchstens 1 500
Punkte), je Würfel der Punkt nächst der Würfelmitte. Hauptwerte und -richtungen aus dem Knotenspannungstensor
(`np.linalg.eigh`), `src/postprocessing/principal_glyphs.py`. Aktualisiert mit den Min/Max-Fähnchen
(Ergebnisart, Skalierung, Schnitt), nur in der Auswertung sichtbar, bei der Animation ausgeblendet. Zeigt den
Lastfluss (Zug-/Druckpfade).

![Lochplatte K1, Zug in x: Hauptspannungs-Kreuze lenken um die Bohrung](bilder/v3132_hauptspannungen_k1.png)

Test (`test_ui`, K3 einachsiger Druck σzz = −100 MPa): alle langen Striche blau und senkrecht (z).

## Explosionsdarstellung (ab v3.13.3, Roadmap I3.10; im Setup ab v4.3.0, B2)
Knopf **Explosion** (Gruppe Ansicht, umschaltbar, in Setup und Auswertung, nur bei Baugruppen): jedes Bauteil um 60 % seines
Abstands zur Modellmitte verschoben (`EXPLODE_FACTOR`, Mitte = Mitte des gemeinsamen Hüllquaders) – Kontaktflächen und fast
verdeckte Flächen werden sichtbar und anklickbar. **Nur Ansicht**, die Werte bleiben unberührt (Rechnen und Speichern
unabhängig von der Explosion): CAD-Bauteile per Actor-Position (je Bauteil Fläche + Kanten). `_apply_explosion`, aufgerufen
mit Min/Max (Ergebnisart, Skalierung, Schnitt) und beim Tabwechsel.

*KT1 (v5.3.23, N12):* auch die **Kontakt-Hervorhebung** (blaue/rote Kontaktflächen, Hervorhebung eines Bauteils im Baum, Wandflächen
der Topologie) folgt dem Versatz ihres Bauteils: `_markierung_merken` (bauteile.py) setzt die Position beim Anlegen und merkt das
Bauteil in `_markierung_teil`, `_apply_explosion` setzt sie beim Ein-/Ausschalten neu. Ohne Explosion Versatz 0 (unverändert).
Test: `tests/test_kt1_stirnkontakt.py`, Bilder `screenshots/ergebnisse/KT1_*.png`.

*Auswertung:* die Ergebnisfläche als Kopie je Bauteil (Punktfeld `_part`) mit derselben Farbskala; die zusammenhängende
Ergebnisfläche, Min/Max-Fähnchen und Hauptspannungs-Kreuze sind währenddessen ausgeblendet, die Kopien nicht anklickbar.

*Setup (ab v4.3.0, Nutzertest 24.10.: „fast verdeckte Flächen auswählen“):* Auswahl-Hervorhebung, Hover-Markierung und
Randbedingungen (Fläche, Pfeile; Bauteil = `bc["part_idx"]`, bei Randbedingungen über mehrere Bauteile das der ersten
Fläche) tragen denselben Versatz wie ihr Bauteil (`_versatz_teil`, beim Anlegen und in `_apply_explosion`). Ein Klick (links,
rechts, Hover) rechnet den Pickpunkt um den Versatz zurück (`_ohne_versatz`: Bauteil = getroffener Actor, `i // 2` in
`actors["cad"]`) und sucht die Fläche nur unter den Flächen **dieses** Bauteils (`_pick_teil` in `_process_pick`) – sonst
träfe bei Kontaktflächen, die in der Ruhelage genau übereinanderliegen, die erste der beiden Flächen. Das Voxelnetz ist ein
Stück und im Setup während der Explosion ausgeblendet; **Messen ist gesperrt** (gemessen wird am Original), ein laufendes
Messen wird beim Einschalten beendet. Test: `tests/test_messen.py` („Explosion im Setup“: zwei gestapelte Blöcke, die
Oberseite des unteren ist nur in der Explosion anklickbar; Auswahl, Hover, Kraft landen auf dieser Fläche, Pfeil und
Hervorhebung wandern mit, aus → alles am Platz).

![K3 auseinandergezogen: Kontaktdruck ~100 MPa auf der Kontaktfläche des unteren Blocks](bilder/v3132_explosion_k3.png)

Test (`test_ui`, K3): zwei Teile, Versatz ±6 mm in z, CAD verschoben, Ergebnisfläche und Min/Max aus; im Setup ebenfalls
verschoben (bis v4.2.x blieb dort alles am Platz), Voxelnetz aus; aus → alles wieder am Platz.

## Pfadauswertung (ab v3.10.0, Roadmap I3.6)
Knopf **Pfad** (Gruppe Ergebnis): zwei Punkte per Rechtsklick auf die Ergebnisfläche. Die Punkte werden auf die
unverformte Lage zurückgerechnet (`_undeformed_point`: seit v4.2.24 genauer Punkt auf dem angezeigten Dreieck,
baryzentrisch – bis v4.2.23 nächster Flächenpunkt; CAD-Fläche `base`, Voxelfläche `Punkt − f·u`). `path_values(p0, p1)` tastet die Strecke mit 400 Punkten ab und interpoliert die aktive Ergebnisart mit
den FE-Ansatzfunktionen (`VoxelFieldMapper`) – durch das Material, außerhalb NaN. Nicht modales Fenster mit Diagramm
(Weg in mm, Wert), Min/Max, „Als CSV speichern …“ (`save_path_csv`: Weg, x, y, z, Wert; Semikolon). Test (K3): Pfad
senkrecht durch beide Würfel σzz −100,08 … −99,40 MPa. Überlagerung mehrerer Varianten: ab v3.12.0 im Vergleichsfenster ([15](15_varianten_vergleich.md), Knopf „Pfad“).

**Gespeicherte Pfade (ab v5.3.14, ER1, Wunsch N3):** Jeder fertige Pfad kommt in die Liste „Pfade“ (Seitenleiste, Auswertung): mehrere gleichzeitig,
Haken = sichtbar, Zeile wählen = Pfad rot, Doppelklick = Diagramm, „Pfad löschen“. Gespeichert werden unverformte Endpunkte, Art und Sichtbarkeit im
Projekt (Schlüssel `pfade`); die Linie wird in jeder Darstellung neu auf die Fläche gelegt (`_pfade_zeichnen`, `pfad_speichern`, `pfad_loeschen`).
Im Vergleichsfenster werden Pfade nicht gespeichert.

**Ab v3.16.0 entlang der Oberfläche** (Wunsch Nutzer; bis v3.15.1 gerade Strecke durch das Material – bei Formen mit
Löchern lief sie durch Luft, die Linie sprang zwischen verformt und unverformt): `src/postprocessing/surface_path.py`.
Kürzester Weg über die Kanten der unverformten Ergebnisfläche (Dijkstra, doppelte Punkte verschweißt), gleichmäßig
nachgetastet, grob → fein geglättet und auf die Fläche zurückprojiziert (Schritte, die weiter als ein Punktabstand
springen – andere Seite einer dünnen Wand –, entfallen). Je Pfadpunkt Dreieck + baryzentrische Gewichte: Linie in jeder
Verformung genau auf der angezeigten Fläche, Werte = Knotenwerte der Fläche (die sichtbaren Farben). Weg: Würfel
über eine Kante +2,4 %, Quader 100 × 30 × 30 +1 % gegenüber dem kürzesten Weg, halber Zylinderumfang −0,006 %; unter
1 s bei 137 000 Flächenpunkten. `MainWindow.surface_path_values(p0, p1)`; `path_values(p0, p1)` (gerade Strecke durch
das Material) bleibt für die Python-Schnittstelle. CSV mit den Punkten des Pfads. Punkte auf getrennten Teilen: kein
Weg (Meldung).

**Bei aktivem Schnitt entlang der Schnittfläche (ab v4.2.17, Wunsch Nutzer):** `_path_mesh()` liefert dann statt der
Ergebnisfläche die Schnittfläche (`slice_clip_actor`, CAD-Ansicht: aus dem Voxelnetz interpoliert, Voxelansicht: Schnitt
des verformten Voxelnetzes); `_path_surface` bildet ihre unverformte Lage (Punkte − Skalierung · Verschiebung) und den
Projektor, `_undeformed_point`, `surface_path_values` und `_update_path_line` arbeiten auf derselben Fläche, der
Zwischenspeicher-Schlüssel (`_path_surf_key`) enthält Schnittebene und Skalierung. Ein vorhandener Pfad (gleiche
Endpunkte) wird beim Ein-/Ausschalten und nach jedem exakten Neuschnitt neu bestimmt (`_path_neu_bestimmen`, auch bei
„Art des Pfads“) – Linie und Diagramm folgen der Schnittfläche bzw. wieder der Oberfläche. Test: `tests/test_ui.py`
(K3: Linie in der Ebene z = 10, σzz ≈ −100 MPa auf der Schnittfläche).

**Art des Pfads (ab v3.16.1, Rückmeldung Anwender: der kürzeste Weg bog auf der Balkenoberseite ab):** Pfeil am Knopf
„Pfad“ bzw. Auswahlliste im Vergleichsfenster (`surface_path.PATH_MODES`, `make_path`): **gerade** (Standard, seit v4.3.0
neu, siehe unten); **kürzester Weg**; **Ebene x/y/z = konstant** durch den Anfangspunkt bis zum Punkt der Schnittlinie,
der dem Endpunkt am nächsten liegt (`plane_path`: Schnittpunkte auf den Dreieckskanten, Anfang/Ende als eigene Knoten
an ihrem Segment, kürzerer Weg auf der Schnittlinie). Ebene x = konst. am Zylinder halber Umfang −0,006 %.
`set_path_mode(art)`.

**„Gerade“ = Strecke, auf den Körper projiziert (ab v4.3.0, B2; Nutzertest 24.10.: der Pfad machte Kurven bzw. lief an
Kanten entlang).** Bis v4.2.x war „gerade“ die Schnittlinie der Fläche mit der Ebene durch beide Punkte und die gemittelte
Flächennormale – an einer Kante lief sie bei flachen Winkeln an der Kante entlang, an Zylindern wurde sie ein Ellipsenbogen.
Jetzt (`make_path`, Art „gerade“):
1. Beide Klickpunkte werden auf die Fläche gelegt (`SurfaceProjector.project`), dazwischen liegt die **gerade Strecke im
   Raum**, abgetastet mit 400 Punkten.
2. Jeder Abtastpunkt wird **entlang der mittleren Normale** der beiden Endpunkte auf die Fläche gebracht (Sichtseite wie
   bisher, `_normale_zur_ansicht`; `_strahlen`, VTK-Strahlschnitt, alle Treffer je Strahl): liegt der Punkt **im Körper**
   (ungerade Zahl Schnitte des Strahls nach außen), geht er nach außen bis zur Austrittsstelle; liegt er **außerhalb** (z. B. die
   Strecke quer über eine Hohlkehle) oder auf der Fläche, geht er entgegen der Normale in die Fläche hinein; trifft der
   Strahl nichts oder ist er länger als das 2,5-Fache des Abstands zum nächsten Flächenpunkt (+ 1 % Bauteilgröße: ferne Wand bei verwinkelten Bauteilen), gilt der nächste Flächenpunkt. Das ist **stetig**: über eine Kante läuft die Linie auf jeder Fläche gerade
   und knickt nur an der Kante. (Erste Fassung: nächster Flächenpunkt je Abtastpunkt – der springt an der Mittelebene zweier
   Flächen und schnitt die Kante als Sehne ab: Nutzertest 25.10., zwei Knicke, ein 12-mm-Schritt bei 0,1 mm Normalschritt.)
3. Springt die Projektion trotzdem (Strahlen streifen eine Kante: ein weiter Schritt, dessen Mitte weit neben der Fläche
   liegt), gilt der kürzeste Weg über die Fläche; `hinweis` sagt es (Statusleiste).

Ergebnis (`SurfacePath`): `points`/`s` = projizierte Linie, `strecke` = (Anfang, Ende) der geraden Strecke,
`laenge_strecke` = ihre Länge. **Anzeige:** rote projizierte Linie wie bisher, dazu die gerade Strecke gelb, dünn
(`_update_path_line`, Endpunkte in der verformten Lage); das Diagrammfenster und die Statusleiste nennen beide Längen
(„Länge … (gerade Strecke …, projiziert auf die Fläche)“). Bei aktivem Schnitt weiter auf der Schnittfläche (PW2,
unverändert). Gestrichen: der frühere Rückfall „keine gerade Schnittlinie – kürzester Weg“ und `plane_path(require_end=...)`. Versuch und Zahlen: [33](33_entscheidungen_messwerte.md) „B2“. Tests: `tests/test_messen.py` B – zwei Punkte auf einer ebenen Quaderfläche: genau die Strecke (1e-6 mm); Würfel 40 mm, drei Strecken von der Oberseite zur Seitenfläche: kein Sprung, genau ein Knick an der Kante, Weg gegen die Abwicklung ≤ 1 % (gemessen 0,06 / 0,07 / 0,08 %); über die Quaderkante: eine Querung ohne Umweg entlang der Kante; Zylinder R 10, 30 Paare 5°…150°: Linie auf dem Mantel (≤ Sehne des 64-Ecks 0,0121 mm), Weg gegen die entlang der mittleren Normale projizierte Strecke ≤ 1 % (gemessen 0,86 %); Hohlkehle: Weg = Boden 30 + Wand 20 mm (49,97).

**Korrektur der Pfadmessung (v4.2.24; die Art „gerade“ ist seit v4.3.0 ersetzt, Punkt 1 gilt weiter, Punkt 2 und der Rückfall nicht mehr, Rückmeldung Anwender: der zweite Punkt war nicht der gewählte, es kam nur ein
kurzer Abschnitt; Punktmessung traf richtig).** Zwei Ursachen, am Zylinder (R 10, Länge 60, Netz ≈ Rasterweite, 30
Punktpaare, Punkte nicht auf Netzpunkten) belegt – Versuch und Zahlen in [33](33_entscheidungen_messwerte.md) „V3a“:
1. *Punkt rastete auf den nächsten Netzknoten ein* (`_undeformed_point`: `cKDTree.query` auf die Flächenpunkte). Die
   Punktmessung nimmt dagegen den Wert an der Mausposition. Jetzt: genauer Punkt auf dem angezeigten (verformten)
   Dreieck (`SurfaceProjector.project`), die unverformte Lage daraus baryzentrisch aus den Eckpunkten von `base`.
   Alt: 0,94 mm mittlere, 1,85 mm größte Abweichung bei Rasterweite ≈ 1–3,7 mm; bei groben Dreiecken (ebene CAD-Flächen) mehr.
2. *Mittlere Normale falsch gebildet* (`make_path`, Art „gerade“): `nm = n₀ + (n₁ falls n₀·n₁ ≥ 0 sonst −n₁)` drehte die
   zweite Normale um, sobald beide Normalen mehr als 90° auseinander lagen (Zylinder, Punkte weit auseinander). Die
   „mittlere Normale“ war dann die Sehnenrichtung, die Ebene entartete, die Schnittlinie zerfiel in zwei Stücke, und der
   Pfad endete am nächstgelegenen erreichbaren Punkt (bis 19 mm vom Ziel, Weg bis −94 % zu kurz). Alt: 13 von 15 Paaren mit
   > 90° kaputt, 0 von 15 bis 90°. Jetzt: die Normalen werden nach der **Blickrichtung** (Kamera beim Anklicken,
   `_path_view`) auf die sichtbare Seite gedreht und dann gemittelt (`_normale_zur_ansicht`); ohne Blickrichtung
   (Python-Schnittstelle) nur bei fast entgegengesetzten Normalen (|n₀+n₁| < 0,35).
Zusätzlich endet „gerade“ **genau im zweiten Punkt** (`plane_path(..., require_end=True)`; liegt der Punkt nicht auf der
durchgehenden Schnittlinie, folgt der kürzeste Weg über die Fläche und die Statusleiste sagt es: `sp.hinweis`). Wenn die
Ebene ein Dreieck nur streift (Punkt auf einer Netzkante), hängt der Anfangs-/Endpunkt an den drei nächsten
Schnittknoten. Neu: 30 Paare, 5°…150° auseinander, Weg gegen die Sollbogenlänge ≤ 0,85 %, Anfang/Ende ≤ 0,014 mm
(Sehne zwischen Netz und echtem Zylinder), kein Rückfall (`tests/test_messen.py` B); `tests/test_ui.py`: gewählter Punkt =
Dreiecksmitte, nicht der nächste Knoten.

## Messwerkzeug und Hüllquader (ab v4.2.24, Wunsch Nutzer)
**Mess-Bedienfenster (ab v5.3.51, BF1):** Der Knopf „Messen“ im Band öffnet ein schwebendes Fenster über der 3D-Ansicht (`src/ui/messfenster.py`,
Rahmen `src/ui/bedienfenster.py`, Doku 34 „Bedienfenster“): Knopfreihe **Abstand · Winkel · Radius · Hüllquader · Punktwert**, bei Abstand/Winkel die Auswahl
der Art, darunter die **Messliste** (Löschen einzelner Messungen samt Maßlinie, Alle löschen, Kopieren) und – nur mit Pfaden – die **Pfadliste**. Messliste und
Pfadliste stehen nicht mehr in der Seitenleiste. Fenster schließen beendet das Messen; die Messungen bleiben im Bild, bis man sie löscht. Programm-Schnittstelle
unverändert (`set_measure_mode`, `measure_results`, `measurements_list` = Liste im Fenster, `mess_eintrag_loeschen(zeilen)`, `clear_measurements`).
Einheiten (ab v4.2.28): Die Zeilen der Messliste und die Statusleiste nennen Länge im gewählten System
(`Messergebnis.text` über `units.py`; mm mit drei, m mit sechs Nachkommastellen); intern bleibt alles mm.
Gruppe **Messen** (Setup und Auswertung), Modul `src/postprocessing/measure.py` (ohne Oberfläche, Tests rechnen
exakt), Bedienung in `fenster/auswertung.py` (`_measure_pick`, `_measure_objekt`, `_measure_zeige`, `_overlay_linien`).
* **Messen** (Knopf, Pfeil = Art; `set_measure_mode`): Linksklick (seit v4.3.0, B1; Rechtsklick wirkt weiter) auf das Modell wählt nacheinander, was die Art
  verlangt (Statusleiste „1/2“); sobald alles gewählt ist, erscheinen **Maßlinie mit Pfeilen, runde Marken an den Punkten und der Wert mit
  Hintergrund im Bild** (Bildschirmraum, `fenster/messmarken.py` `Anzeige2D`: Größen in Pixeln, immer sichtbar, auch durch das Material), eine Zeile in der Messliste und die Statusleiste.
  „Messungen löschen“ im Pfeilmenü (und beim Tabwechsel/neuen Modell). Schließt sich mit **Pfad** und **Punkt-Inspektor**
  aus. Gemessen wird immer am **unverformten CAD-Modell**: in der Auswertung wird der Klick auf der (verformten)
  Ergebnisfläche mit `_undeformed_point` zurückgerechnet.
* Arten: **Punkt–Punkt** (Abstand, Δx/Δy/Δz im Modellsystem; Punkte rasten ein, sonst liegen sie genau auf der
  nächsten Fläche – siehe „Fangen“); **Punkt–Fläche** (Ebene: Normalabstand zur
  Ebene, der Text sagt, wenn der Fußpunkt außerhalb der Fläche liegt; sonst kleinster Abstand zur Fläche);
  **Fläche–Fläche** (beide eben und parallel: Normalabstand der Ebenen; sonst kleinster Abstand der Flächen, an der
  gemeinsamen Kante 0); **Winkel Fläche–Fläche** (Flächenwinkel = 180° − Winkel der Außennormalen: Quaderecke 90°,
  Dreieckprisma 60°; Ebene gegen Zylinder-/Kegelachse und Achse gegen Achse: spitzer Winkel; Zeichnung: zwei Schenkel
  senkrecht zur Schnittkante und Bogen); **Winkel Kante–Kante** (gerade Kanten; schneiden sie sich: Winkel zwischen den
  Strecken vom Schnittpunkt aus, windschief/parallel: spitzer Winkel der Richtungen); **Radius/Durchmesser**
  (Zylinder-, Kugel-, Kegelfläche oder Kreiskante – auch Klick auf die ebene Fläche, die die Kreiskante trägt).
* **Fangen** (v4.3.0, B1; `measure.Fangpunkte`, `AuswertungMixin._fang_suche`): Vorrang **Ecke > Mittelpunkt (Kantenmitte, Kreismitte) >
  Kante > Fläche**. Fangradius 12 Pixel (`FANG_RADIUS_PX`), über Kameraabstand/Sichtwinkel in Modelllänge umgerechnet und quer
  zur Blickrichtung gemessen; Punkte weiter als 6 Fangradien vor/hinter dem gewählten Flächenpunkt gelten als verdeckt. Der Punkt
  liegt exakt auf der B-Rep-Kante (nicht auf dem Streckenzug). Beim Darüberfahren zeigt eine **Vorschau-Marke** die Art
  (Quadrat Ecke, Dreieck Kantenmitte, Kreis Kreismitte, Raute Kante/Fläche) mit Beschriftung; nur wenn die nächste Wahl ein Punkt
  oder eine Kante ist. Die Kantenwahl der Winkelmessung nimmt ebenfalls die Kante im Fangradius.
* **Hüllquader** (seit v4.3.0 Eintrag „Hüllquader zeigen“ im Messen-Menü, Untermenü „Art des Hüllquaders“; `set_bbox_mode`, `_update_bbox`, `bbox_info`): Drahtquader mit Maßen an drei
  Kanten. *Achsparallel*: Maße X/Y/Z im **Modellsystem** (die Körper liegen im Rechenrahmen, der Quader wird längs der
  Achsen Rᵀ vermessen, genau über die OCC-Hülle; bei gedrehtem Rahmen ist er im Bild gegen die Achsen gedreht).
  *Am Bauteil ausgerichtet*: kleinstes Volumen unter den Modellachsen und den rechtwinkligen Paaren der fünf größten
  Flächenrichtungen (`grid_frame.richtungen/buendeln`), Maße als Länge ≥ Breite ≥ Höhe. Alle Bauteile zusammen.
* Tests: `tests/test_messen.py` (A Quader 100/30/20: Abstände, Winkel 90°/0°/60°, Radius, Hüllquader exakt auf 1e-9;
  B Pfad; C Oberfläche mit Platte und Bohrung: alle Arten per `on_pick`, Maßlinien, Hüllquader, Ausschluss),
  `tests/test_ui.py` (Auswertung: Fläche–Fläche der Würfel 40 mm, Punktwahl).

## Verschiebungskomponenten und Verdrehung (ab v3.16.0, Wunsch Nutzer)
Gruppe „Verschiebung“: Betrag, **X-, Y-, Z-Richtung** (vorzeichenbehaftet) und **Verdrehung um Achse (°)**
(`ROTATION_NAME`). Verdrehung = Winkel zwischen dem Abstandsvektor zur Achse vorher und nachher (beide senkrecht zur
Achse), rechte Hand um die Achse positiv; näher als ein Voxel an der Achse kein Wert (NaN). Knopf **Drehachse …** (nur
bei dieser Ergebnisart sichtbar): Achse X / Y / Z / frei oder die Achse eines Drehmoments (Vektor des Moments, Punkt
= Bezugspunkt; Remote-Kraft/starre Kopplung mit Zusatzmoment: Kraftangriffspunkt), Bezugspunkt, „Mitte des Modells“.
Standard: erstes Drehmoment, sonst Z durch die Modellmitte. `set_rotation_reference(punkt, achse)`. Test: starre
Drehung 0,5° → überall 0,500000000°. Die Komponenten werden in Varianten abgeleitet (nicht gespeichert); die
Verdrehung hängt von der Achse ab und gibt es nur im Hauptfenster.


## Skalenränder und Parallelansicht (UI2, v5.3.34)
* **Beschriftung unter/über der Skala (N31):** Festigkeitsfelder („Sicherheit gegen Fließen“, „Ausnutzung“) färben Werte außerhalb
  der festen Skala in der Randfarbe (magenta). PyVista beschriftete den Rand englisch („Below“/„Above“). Jetzt setzt
  `festigkeit_felder.grenz_beschriftung(unten, oben, lo, hi)` deutsche Texte („unter 1“, „über 100 %“-Grenze je Feld,
  bei eigener Skala „unter“/„über“); eingebaut in `ergebnis.py` (beide Wege), `praezise.py` und `bericht.py`.
* **Manuelle Skala (Nutzerfund 11.11.):** `festigkeit_felder.manuelle_grenzfarben(name)` – Sicherheit: unten magenta (kritisch), oben keine Sonderfarbe (sonst wäre „über" wieder Rot); Ausnutzung: oben magenta; übrige Felder blau/dunkelrot.
* **Perspektive / Parallelansicht:** Knopf „Parallelansicht“ in der Gruppe „Ansicht“ (Kürzel V). `set_parallel_ansicht(an)`
  (`geometrie.py`): beim Umschalten bleibt der Bildausschnitt gleich (Parallelskala = Abstand · tan(Öffnungswinkel/2), zurück
  umgekehrt). Mausrad-Zoom und Anklicken kennen beide Arten (`kamera_zoom_zur_maus`, `punkt_unter_maus`). Die Einstellung steht
  im Projekt (`"parallel_ansicht"`), in gespeicherten Ansichten (`"parallel"`, der Knopf folgt `restore_view`) und wird im
  Rechenbericht übernommen (`bericht._einpassen(parallel=…)`, Nahaufnahme, Rahmen der Übersicht mit Parallelmaßstab).

## Gespeicherte Ansichten (ab v3.10.0, Roadmap I3.7)
Menü „Deckkraft“ → „Gespeicherte Ansichten“: „Aktuelle Ansicht speichern …“ (Name), Liste zum Wiederherstellen, „Alle
löschen“. Gespeichert werden Kameraposition, Blickpunkt, Oben-Richtung, Öffnungswinkel, Parallelprojektion/-skala
(`save_view`, `restore_view`); sie stehen im Projekt (`"views"`) und werden beim Laden übernommen.

## Farbskala anklicken (ab v3.10.0, Roadmap I3.1)
Ein Linksklick auf die Farbskala (Auswertungs-Tab) öffnet „Farbskala“ mit Minimum/Maximum (vorbelegt) und
„Automatisch (Datenbereich)“; Übernehmen schaltet die manuelle Skala ein (`edit_color_range`). Die Trefferprüfung
(`_scalar_bar_hit`) nutzt die normierte Lage der Skala und die Fenstergröße.

## Punkt-Inspektor und Messungen

„Punkt-Inspektor aktiv“ (Auswertung) + Rechtsklick → `_process_pick(..., inspect_only=True)`: nächster Punkt der
Ergebnisfläche (cKDTree), Wert der aktiven Größe; Kugel (Radius 0.15·pitch) + Beschriftung, Eintrag in „Punktmessungen“.
Messpunkte werden bei jedem Neuaufbau der Anzeige und beim Tab-Wechsel gelöscht.

## Deckkraft und Sichtbarkeit

* Ergebnisse nur im Tab Auswertung, Voxel und BCs nur im Setup, CAD in beiden (außer Deckkraft 0)
* CAD-Deckkraft 0 → Actor unsichtbar (spart Transparenz-Durchlauf)
* „Deformierte Deckkraft“ wirkt auf den Ergebnis-Actor

## Ab v3.8.0: Auswahl in zwei Stufen, Min/Max-Fähnchen, Warnung, Ampel

* Ergebnisart: Gruppe (Verschiebung, Spannung, Dehnung, Kontakt, Unsicherheit) und Größe; die vollständige Liste `result_combo` bleibt die Quelle (unsichtbar).
* Min/Max-Fähnchen am absolut größten/kleinsten Wert der sichtbaren Fläche (mit Schnitt inkl. Schnittfläche), Knopf „Min / Max“ (M).
* Spannungsunsicherheit: deutliche Warnung (Hinweisfeld, Titel der Farbskala, Statuszeile, Tooltip) – nur ein grober Schätzer ([21](21_solver.md)).
* Streckgrenzen-Ampel unter der Ergebnisart.
Einzelheiten: [34](34_ui.md).

## Ergebnis-Zustand: verwerfen und „veraltet“ (ab v4.1.15, Paket P1B)

* `_invalidate_results(reason)` verwirft das Ergebnis vollständig (`computed_results`, `computed_displacements`,
  `load_case_results`, `result_surface`, `_geom_key`, Zwischenspeicher, Ergebnis-/Min-Max-/Hinweis-Actors, Auswahl der
  Ergebnisart, Ampel). Aufgerufen von `on_voxelize` (neues Netz: Knotenzahl passt nicht mehr – früher `ValueError`
  beim Setzen von „Verschiebung“ bzw. weiter die alte Fläche) und nach einer fehlgeschlagenen Rechnung (kein
  Ergebnis des vorigen Laufs).
* `_mark_results_stale(reason)`: Änderung von Randbedingung (anlegen, bearbeiten, löschen, aktiv/inaktiv,
  Lastfall-Tabelle), Werkstoff oder Kontakt nach der Rechnung → gelbes Band „Ergebnis veraltet – … neu lösen“ über der
  3D-Ansicht (`stale_band`). Das Ergebnis bleibt sichtbar. Eine neue Rechnung blendet das Band aus.
* **Modellwarnungen** (H2): `results["model_warnings"]` aus dem Solver (`[{"level","title","text","bc_key"}]`) werden mit
  den Hinweisen zum Ergebnis im Auswertungsbaum gelistet (über alle Lastfälle zusammengeführt); Stufe „warnung“
  zusätzlich als Dialog (`_popup_model_warnings`; unter Plattform „offscreen“ nur Text in `_last_model_warning_popup`).
  Ungültige Schwerkraftfelder brechen die Rechnung mit Fehlermeldung ab (statt die Last still wegzulassen).

## Lagerreaktionen und Festigkeitsfelder (ab v4.2.1, Paket P3A)
**Lagerreaktionen (F1).** Der Solver liefert `results["support_reactions"]` = je festem Lager `{key, subtype, center, force,
moment, n_nodes}`: Reaktion r = K_eff·u − f (wie Idee R seit v4.2.0, nur gesperrte Richtungen dieses Lagers + eigene
Federzeilen), Kraft = Summe, Moment (Nmm) um den Flächenschwerpunkt der Lagerfläche. Im Auswertungsbaum (`_show_support_reactions`)
Gruppe „Lagerreaktionen“ mit einer Zeile je Lager und der Zeile „Kräftebilanz: aufgebracht / Reaktion / Abweichung %“
(aufgebracht = `applied_load`; Abweichung = |Last + ΣReaktion| / |Last|). Gezählt werden nur feste Lager („Fest“/„Pinned“);
bei weiteren Lagerarten (gleitend, Feder) fehlt deren Anteil in der Bilanz.
Test: `tests/test_lagerreaktion.py` (T02: Fz = 1000,000 N, Abweichung 0,0000 %, My = −F·L exakt).

**Sicherheit gegen Fließen / Auslastung (F4, Q5 ab v5.0.0).** Zwei Punktfelder aus der Vergleichsspannung σ (zäh σ_vM, spröde σ1) und dem
Kennwert R (Re bzw. Rm) je Bauteil: „Auslastung (%)“ = 100·max(σ,0)/R, „Sicherheit gegen Fließen (-)“ = R/σ, gekappt bei 10 (`SAFETY_CAP`).
Bauteile ohne Kennwert haben NaN (ohne jeden Kennwert werden die Felder nicht angeboten). **Eine** Rechnung für Fenster und Bericht:
`postprocessing/festigkeit_felder.py` (`felder`, `nachweis`, `ampel`, `farbkarte`, `farbbereich`). Gruppe „Festigkeit“ in der Ergebnisart
(`result_fields.GROUPS`); je Bauteil eine Zeile „Auslastung x % …“ im Baum (`_show_strength_summary`).
* **Rot = kritisch in beiden Feldern:** Auslastung `turbo` (hoch = rot), Sicherheit `turbo_r` (niedrig = rot). Vorher liefen beide in `turbo`; bei der
  Sicherheit war Rot der *sichere* Bereich. **Feste Skalen** (nicht Min…Max der Daten, sonst wäre schon eine unkritische Auslastung von 20 % rot):
  Auslastung 0 … 100 %, Sicherheit 1 … 3; jenseits der Skala auf der kritischen Seite **magenta** (Auslastung > 100 %, Sicherheit < 1), die
  Legende nennt das. Eine eigene Skala (Häkchen „Eigene Skala“) bleibt möglich.
* **Auf der CAD-Fläche wird aus der dort interpolierten Spannung neu gerechnet** (`_safety_on_surface`), die Sicherheit wird nie von den Voxelknoten
  interpoliert (R/σ ist nicht linear: zwischen σ = 100 und 1000 MPa bei Re = 250 läge die Mitte der interpolierten Sicherheit bei 1,375, obwohl
  σ dort 550 MPa und S = 0,45 ist). Dadurch gilt an jedem Punkt Sicherheit · Auslastung = 100.
* **Ampel** (Fenster und Bericht gleich, `ampel`): grün S ≥ 1,5 (Auslastung ≤ 67 %), gelb 1 ≤ S < 1,5, rot S < 1. Spröde Werkstoffe: σ1 gegen Rm
  (Zeile nennt „Zugfestigkeit“). Spitzen an Singularitäten (Lagerkante) zählen mit – Hinweise beachten.

## Gitterausrichtung: Koordinaten und Komponenten (P3E-2, v4.2.2)

Ist das Rechengitter gegen das CAD gedreht (Modellbaum „Gitter: automatisch (…°)“), liegen Netz, Verformung, Schnitt
und Pfade im Rahmen, **angezeigt und eingegeben wird im CAD-System**: Hover („bei (x, y, z) mm“), Messpunktliste,
Pfaddialog und Pfad-CSV, Schnittkräfte (Schwerpunkt, Normale, Kraft, Moment), Drehachse der Verdrehung, Min/Max-Werte
und die Komponenten (Verschiebung X/Y/Z, Spannung/Dehnung XX…XZ) stehen im Modellsystem; Von-Mises, Hauptwerte und
Verschiebungsbetrag sind unabhängig vom System. Details und Tabelle der Berührpunkte: [20](20_geometrie_import_voxelisierung.md)
§ Stand der Umsetzung (P3E-2).

## Ergebnisse im Modus Präzise (v5.1.0, PR8)

Die Ergebnisansicht gilt im Modus Präzise für das Tet10-Ergebnis (Doku 51 § 9, § 11): dieselbe Ergebnisfläche, Farbskala, Verformung,
Schnitt, Min/Max, Pfad entlang der Fläche, Hover und Auswertungsbaum; die Skala trägt „– Präzise“.

* **Lastfall und Schritt:** die Felder „Lastfall“ und „Schritt k von N“ (Reiter 6) gelten für das Präzise-Ergebnis (`_on_load_case_changed`
  und `_on_schritt_changed` leiten im Modus Präzise an `PraeziseErgebnisMixin` weiter); Standard ist der letzte Schritt. „▶ Schritte
  abspielen“ zeigt die Schritte nacheinander (0,9 s) und hält am letzten.
* **Neue Größen:** Dehnung plastisch äquivalent und je Komponente, Auslastung plastische Dehnung (Bruchdehnung), Kontaktdruck,
  Kontakt-Reibspannung, Kontaktspalt, **Kontakt-Schlupf**, **Kontaktstatus** (drei Farben wie im Schnellmodus, ganzzahlig auf der Fläche).
  Ein (fast) gleichmäßiges Feld bekommt eine aufgespannte Skala (sonst Rauschen und lauter gleiche Beschriftungen).
* **Auswertungsbaum:** Lagerreaktionen des Schritts, „Präzisionsrechnung“ (Netz, Newton-Inkremente/-Iterationen, Rechenzeit), „Kontakt
  (Präzise)“ je Paar, „Schraubenkräfte (Präzise)“, „Plastizität (Präzise)“; die Zeilen folgen dem gewählten Schritt.
* **Ribbon (Reiter 6, Gruppe „Präzise-Ergebnis“, nur im Modus Präzise):** „Kraft-Weg“ (Diagramm, CSV) und „Schnell ↔ Präzise“
  (Differenzbild, Tabelle der größten Abweichungen, Sonde, Pfad). Details: Doku 51 § 11.3 und § 11.4.
* **Schnittkräfte** der Schnittansicht aus dem Spannungsintegral des Tet10-Ergebnisses (bei NLGEOM über das verformte Netz), folgend dem Schritt.
* **Gleichstand mit dem Schnellmodus (UA3, v5.2.0):** Sicherheit gegen Fließen/Bruch und Auslastung (Gruppe „Festigkeit“, je Bauteil mit dessen
  Re/Rm, feste Skala, Rot = kritisch), Spannungsunsicherheit (grober Schätzer, gleiche Warnung) und Verdrehung um eine Achse (Knopf
  „Drehachse …“) sind im Modus Präzise im Auswahlfeld; Ergebnisbaum „Festigkeit (Sicherheit gegen Fließen)“. Kräftebilanz bei vorgegebener
  Verschiebung: „Kraft an der Verschiebungsvorgabe …“. Tabelle und Begründungen: Doku 51 § 11.10. Der Standardwerkstoff trägt Re = 235 MPa
  (wie der Dialog „Material definieren“ ihn zeigt); alte Projekte mit dem Standard ohne Re bekommen Re beim Laden.
* Zurück im Schnellmodus stellen sich Lastfall-/Schrittauswahl und die Baumzeilen des Schnellergebnisses wieder her.


## Ergebnisanzeige v5.2.0 (UA4, Nutzeraudit 30.10.2026: U11, U36, U41, U43–U47, U49, U52)

Neuer Baustein `src/fenster/ergebnis_ansicht.py` (`ErgebnisAnsichtMixin`), dazu `src/ui/ergebnis_karte.py`,
`NebeneinanderAnsicht` in `src/postprocessing/compare_window.py`. Alles gilt für Schnell **und** Präzise, soweit nicht anders

* **Explosion (U43).** Das Verschwinden des Modells im Ergebnis Präzise hatte seine Ursache im fehlenden Bauteilfeld `_part` der
  Präzise-Fläche (`_apply_explosion` baut die Kopien je Bauteil aus diesem Feld); seit UA3 trägt die Fläche `_part`, die Explosion
  zeigt beide Bauteile (Test: 2 Teilbilder, Versatz 0,86 und 5,99 mm am Schnapphaken). Die **bleibende Kugel** war die gelbe
  Pfadkugel (Pfadwerkzeug): Pfadpunkte und Messungen liegen an der unverschobenen Stelle und werden bei Explosion jetzt
  ausgeblendet (`_messungen_sichtbarkeit`), danach wieder gezeigt.
* **Kugelgröße Min/Max und Pfad (U11).** `_marker_radius`: Schnell wie bisher (Vielfaches der Voxelweite, bei Min/Max mindestens
  0,6 % der Diagonale). Präzise gibt es kein Voxelraster – `self.pitch` stammt aus einer früheren Schnellrechnung oder ist 1,0
  (Kugel 0,45 mm bei 21 mm Diagonale); jetzt 0,25 · mittlere Elementkante, begrenzt auf 0,2 … 0,5 % der Diagonale
  (Schnapphaken: 0,105 mm). Pfadkugeln im Modus Präzise ebenso (vorher 0,4 · Voxelabstand).
* **Körper ein-/ausblenden (U44).** Knopf **Körper** (Reiter Ergebnisse, Menü mit Haken je Körper, „Alle zeigen“). Ausgeblendete
  Körper fehlen in den Teilbildern der Ergebnisfläche (dasselbe Verfahren wie die Explosion, `_koerper_aus`); der letzte
  sichtbare Körper lässt sich nicht ausblenden; Min/Max und Hauptspannungs-Kreuze sind dann aus. Zurückgesetzt bei neuem Projekt.
* **Netzlinien (U47).** Knopf **Netzlinien**. Präzise: Oberflächenkanten der Tet10-Elemente als eigenes Linienobjekt
  (`_kanten_aus_netz`: Randflächen = Dreiecke, die nur zu einem Element gehören, Linien zwischen den Eckknoten; die Punkte
  haben die Nummern des Netzes, so folgt das Objekt der Verformung mit `e.points = solid.points`; bei mehr als 400 000
  Elementen nicht gebaut, bei Explosion/ausgeblendeten Körpern aus; Schnapphaken 4 512 Linien). Erster Versuch mit
  `extract_surface(pass_pointid=True)` + `extract_all_edges` verworfen: die Punktnummern der Fläche passten nicht zum Netz
  (Linien quer durchs Bild, Abweichung 21,9 mm bei 21,9 mm Länge). Schnell: Kantenanzeige der Darstellungsfläche –
  Voxelhülle, bei „Ergebnis auf CAD-Oberfläche“ die Dreiecke der CAD-Fläche, **nicht** das Rechennetz (Hinweis im Tooltip).
* **Farbstufen (U45).** Wieder eine nicht editierbare Auswahlliste (stufenlos, 4 … 32); der letzte Eintrag „eigene Zahl …“ fragt
  2 … 32 und führt sie als eigenen Eintrag (`src/ui/steps_combo.py`, Schnittstelle wie QSpinBox).
* **Schritte (U44, U49).** Unter „Schritt k von N“: **◀ Schritt zurück**, **Schritt vor ▶**, Tempo (0,5×, 1×, 2×, 4×;
  Grundtakt 900 ms je Schritt), „Zwischenbilder (interpoliert)“. **Animation** spielt bei mehreren Lastschritten die Schritte ab
  (Taste A); bei einem Schritt heißt der Knopf „Verformung animieren“ und tut wie bisher die Schwingung.
  Ablauf (`_wg_erfassen`, `_wg_beginn`, `_wg_bild`, `_wg_ende`): beim Start werden Skalarfeld und Verschiebung der Ergebnisfläche
  für alle Schritte einmal erfasst (Schnapphaken: 10 Schritte, 24 068 Punkte, ≈ 0,6 s); die Wiedergabe arbeitet auf einer
  **Kopie** der Fläche im Mapper (Anzeigedaten und Zwischenspeicher bleiben unberührt) mit fester Skala über alle Schritte
  (außer manuelle Skala, Festigkeitsfelder, Kontaktstatus). Zwischenbilder: Feld und Verschiebung **linear** zwischen zwei
  Schritten gemischt (Kontaktstatus: nächster Schritt, nicht gemittelt) – **kein Rechenergebnis**; im Bild steht „Zwischenbild
  (interpoliert) – zwischen Schritt 3 und 4, 40 %“. Ändert sich die Fläche zwischen den Schritten (Punktzahl oder Lage), gibt
  es keine Zwischenbilder, das Abspielen zeigt die Schritte wie früher einzeln. Am Ende hält die Anzeige beim letzten
  Schritt (voll aufgebaut).
* **GIF (U52).** Knopf **GIF-Aufnahme** (Gruppe „Ergebnis“): bei mehreren Schritten die Schritte (mit 6 Zwischenbildern je
  Übergang, wenn eingeschaltet; letztes Bild bleibt 1,5 s stehen), sonst eine Schwingung der Verformung (30 Bilder à 67 ms).
  Pillow (schon im Programm, Doku 50), adaptive 256 Farben je Bild, Breite höchstens 720 px, Endlosschleife.
  Schnapphaken: 55 Bilder, 0,99 MB.
* **Mittelung Knoten / Element (U46): nicht umgesetzt.** Ein Schalter für die Elementmittelung wurde gebaut und auf
  Anwenderwunsch wieder entfernt (Darstellung als bunte Elementdreiecke, auch mit Elementkanten „schlecht“; Doku 33 § UA4
  Versuch 4). Die Option `gitter(mittelung="element")` der Rechnung (UK1, Doku 51 § 11.9) bleibt; die Anzeige zeigt
  immer die Knotenwerte.
* **Ergebniskarte (U47).** Nach jeder Rechnung (Schnell, Präzise) ein kleines Fenster ohne Sperre: Ampel mit Wort, größte
  Vergleichsspannung, kleinste Sicherheit gegen Fließen (Bauteil), größte Verschiebung und Rechenzeit – **drei Zeilen**; die
  langen Hinweise der Präzisionsrechnung stehen hinter **Details**. Knopf „Ergebniskarte“ zeigt sie erneut. Ohne Streckgrenze:
  „nicht bestimmt (Streckgrenze im Werkstoff eintragen)“.
* **Ergebnisse groß (U44).** Die Ergebnisliste (Auswertungsbaum) als Text in einem Fenster, das sich vergrößern lässt (Kopieren).
* **Kontaktergebnis (U36).** Knopf „Kontaktergebnis“ wählt die Ergebnisart-Gruppe „Kontakt“ (Status, Druck, Druck roh, Spalt,
  Reibspannung – seit PR8 vorhanden, aber nur in der Auswahlliste); ohne Kontakt im Modell eine Erklärung.
* **Voxel und Tet nebeneinander (U41).** Knopf „Voxel | Tet“: zwei Ansichten (`NebeneinanderAnsicht`, ein `QtInteractor` mit
  zwei Teilbildern, `link_views`) mit verbundener Kamera und **gemeinsamer Skala** über beide Ergebnisse, Größe wählbar.
  Braucht ein Schnell- und ein Präzise-Ergebnis zum selben Modell; sonst klare Meldung.


## Stellungen, schnellere Schrittanzeige, GIF (v5.2.0, KS6)

Gilt für das Ergebnis Schnell mit großem Gleiten (Doku 25 § 19.8). Test: `tests/test_stellungen_anzeige.py`.

* **Regler „Stellung“** (Reiter Ergebnisse, unter „Schritt k von N“; sichtbar nur, wenn der Lastfall Stellungen hat): alle Bilder der Rechnung
  nacheinander, Lastschritte (volles Ergebnis, wie die Auswahl) und die Teilschritte dazwischen (Stellungen: echte Verformung). ◀ / ▶ gehen
  Stellung für Stellung, Beschriftung im Bild: „Lastschritt k von N, Stellung j von n – Kontakt: Normalkraft …“ und eine Zeile zur Herkunft der Farbe.
* **Farben der Stellungen.** Verschiebungsgrößen (Betrag, X/Y/Z) exakt aus u; Von-Mises aus der Verschiebung des Teilschritts (ungeglättet), wenn die
  Option „Von-Mises in Stellungen“ gewirkt hat (Automatisch: bei einem Lastschritt); alle anderen Größen linear zwischen dem vorigen und diesem
  Lastschritt (vor Lastschritt 1 von null) und als „interpoliert (nicht gerechnet)“ gekennzeichnet.
* **Zwischenbilder (interpoliert)** gibt es nur noch in Lücken ohne Stellungen; wo Teilschritte gerechnet wurden, zeigt die Wiedergabe immer diese.
  *(Seit ST1, v5.3.75, siehe unten „Abspielfenster und gerechnete Bilder“: der Schalter entscheidet auch über die Stellungen.)*
* **Abspielen / Animation** spielt Lastschritte und Stellungen (auch bei einem Lastschritt mit Stellungen). **GIF**: dieselben Bilder in echter
  Verformung mit der eingestellten Überhöhung (höchstens 240 Bilder: Stellungen gleichmäßig ausgedünnt, Lastschritte bleiben alle).
* **Schneller Schrittwechsel:** die CAD-Ergebnisfläche behält beim Wechsel zwischen Lastschritten desselben Lastfalls ihre Dreiecke
  (0,42 s statt ≈ 1,0 s je Schritt, Doku 33 „KS6“). Die Ansicht (Zoom, Ausschnitt) bleibt beim Schrittwechsel stehen. Während einer
  Stellung sind Warnmarken, Min/Max, Hauptspannungs-Kreuze, Explosion und Netzlinien ausgeblendet.

## Abspielfenster und gerechnete Bilder (v5.3.75, ST1: N86, N92, N95)

Test: `tests/test_st1_stellungen.py`; Messung `tests/messung_st1.py`; Bilder `screenshots/ergebnisse/ST1_N92_*`.

* **Abspielfenster (N95, `src/ui/abspiel_fenster.py`).** Der Knopf **„Schritte abspielen“** bleibt im Reiter Ergebnisse unter „Schritt“;
  er öffnet ein schwebendes Fenster (Bedienfenster wie „Messen“, Lage gemerkt) und spielt ab. Im Fenster: Bildzeile (was gerade zu
  sehen ist), **Regler „Bild i von N“** über alle Bilder (Lastschritte und Stellungen; auch nur Lastschritte, wenn es keine Stellungen
  gibt), Knöpfe **◀ · ▶ Abspielen / ❚❚ Pause / ▶ Weiter · ▶ · ■ Stopp**, **Tempo** (0,5×–4×), **Bereich „von Bild … bis …“** (Knopf
  „alle“), **Endlosschleife**, **Zwischenbilder**. Abspielen beginnt beim angezeigten Bild, wenn es im Bereich liegt, sonst am
  Bereichsanfang; am Bereichsende bleibt das letzte Bild stehen (auch eine Stellung), mit Endlosschleife geht es von vorn weiter.
  Pause hält das Bild an (Zeitgeber steht), Weiter spielt von dort weiter; Stopp, ◀/▶, der Regler oder Schließen des Fensters
  beenden das Abspielen. Im Reiter bleiben nur „Schritt“, „Schritte abspielen“ und die Rechenoption „Spannungen in
  Zwischenstellungen“. Die Bedienelemente heißen am Hauptfenster wie bisher (`stellung_slider`, `schritt_vor_btn`, …).
* **Nur gerechnete Bilder (N86).** Der Schalter **„Zwischenbilder (interpoliert, nicht gerechnet)“** ist standardmäßig **aus**. Aus:
  Regler, Abspielen und GIF zeigen die Lastschritte und nur die Stellungen, deren Farbe für die gewählte Größe gerechnet ist
  (`stellungen.quelle`: Verschiebungsgrößen immer, Kontaktdruck/-reibspannung/-status mit Kontaktdaten, Von-Mises mit der Option);
  bei anderen Größen (z. B. Spannung XX, Kontaktspalt) also nur die Lastschritte. An: alle Stellungen, nicht gerechnete Farben
  linear gemischt und im Bild als **„ZWISCHENBILD – zwischen den Lastschritten interpoliert, NICHT gerechnet“** beschriftet, dazu
  die interpolierten Bilder in Lücken ohne Stellungen. Beim Wechsel der Größe passt sich der Regler an.
* **Kontakt je Stellung (N92).** Kontaktdruck (auch „roh“), Kontakt-Reibspannung und Kontaktstatus einer Stellung kommen aus den
  gespeicherten Kontaktdaten der Stellung (Doku 25 § 19.8): wie beim Lastschritt der nächste Kontakt- bzw. Gegenpunkt innerhalb
  0,6 Voxel (`stellungen.kontakt_auf_punkte`, gesucht nur im Quader um alle Kontaktpunkte), Gegenpunkte nach der Paarung DIESER
  Stellung. Bildtext „Farbe: Kontakt dieses Teilschritts (gerechnet)“ bzw. „Kein Kontakt wirksam in dieser Stellung“. Skala über
  alle Bilder fest: größter Lastschrittwert, mindestens der Median der Stellungsspitzen (Kanten-/Einschnappspitzen zeigt die
  oberste Farbe). Der Hinweis „kein Kontakt wirksam“ eines Lastschritts (KT3) verschwindet, solange eine Stellung im Bild steht.
* **Rückfrage beim Rechnen (N86).** Rapid mit mehreren Lastschritten und einem Kontakt mit Reibung/reibungsfrei, Option
  „Spannungen in Zwischenstellungen“ auf „Automatisch“: einmal „Spannungen auch in den Zwischenstellungen rechnen? (dauert länger)“
  mit der gemessenen Mehrzeit (Schnapphaken ≈ 1 %, 1,3 MB je Zwischenstellung). Die Antwort setzt die Option auf „Immer“/„Nie“ und
  steht im Projekt; danach keine Frage mehr.

## Schnitt, Skala und Auswahl beim Abspielen (AN1, v5.3.82)
- **Schnitt in Stellungen, Zwischenbildern und Animation (N104):** `_wg_beginn` kopiert bei eingeschaltetem Schnitt die volle
  Ergebnisfläche (`result_surface`, gleiche Punkte wie die Grundpunkte der Wiedergabe) und schneidet sie mit der Schnittebene im
  Mapper. Der Deckel des Endzustands (`slice_clip_actor`) ist während der Wiedergabe ausgeblendet (seine Lage gehört zum
  Endschritt) und kommt mit `_wg_ende` zurück. Vorher: Deckel im Endzustand über der verformten Fläche (Exact, Stellung 20:
  Deckel z −2…0 mm, Fläche bis −2,91 mm), in Rapid/CAD-Ansicht ging der Schnitt in der Stellung ganz verloren.
- **Schnittfläche mit Innenwerten in jedem Bild (SI1, v5.3.84, Entscheid):** Endbild, Stellungen, Zwischenbilder,
  Animation und GIF zeigen eine gefärbte Schnittfläche mit den echten Werten im Inneren (`postprocessing/schnitt_innen.py`).
  Schnittlage wie im Endbild: die Ebene bleibt im Raum, geschnitten wird das verformte Bauteil. `_wg_erfassen` hält dafür das
  Volumennetz einmal als Gerüst (unverformt, ohne Felder) und je Lastschritt/Exact-Inkrement Feld und Verschiebung an seinen
  Knoten (`c["vol"]`); `_si_volumen_bild` liefert sie je Bild (Rapid-Stellung: `e["u"]` und `stellungen.stellung_feld` aus dem
  Spannungstensor `e["s"]`; Zwischenbild: zwischen den Lastschritten gemischt, im Bild „Schnittfläche: interpoliert, nicht
  gerechnet“). `_si_deckel` schneidet: CAD-Ansicht wie im Endbild mit `build_section_cap_deformed` (Kontur der verformten
  CAD-Fläche), sonst `schnitt_innen.schnitt` des verformten Volumennetzes; je Bild, Ebene und Überhöhung zwischengespeichert.
  Eigener Bildteil `_si_akt` mit Farbtabelle und Skala der Fläche (auto/manuell wie AN1). Schnitt an/aus und Ebene verschieben
  während der Wiedergabe: `_si_schnitt_geaendert` (aus `on_clip_toggled`/`_on_clip_plane_changed`). Gemessen P18: Exact 20 ms je
  Bild (zweiter Durchlauf 9 ms), Rapid/CAD 96 ms (62 ms).
- **Glatter Rand der Rapid-Schnittfläche (DA1, N119, v5.3.93):** Beim Voxelnetz (`schnitt_innen.ist_voxelnetz`) folgt der Rand
  der Schnittfläche einer Stellung der glatten angezeigten Fläche des Bildes (`w["spiel"]`, an `_si_deckel(…, flaeche=…)`)
  statt der Voxeltreppe: `glatte_schnittflaeche` schneidet die Fläche (`section_cap.section_cap_flaeche`, je Bauteil),
  unterteilt auf halbe Voxelgröße und übernimmt die Werte aus dem Voxelschnitt derselben Ebene (Punkte zwischen glattem Rand
  und Treppe: nächster gültiger Wert). Exact (Tet10) unverändert. Gemessen P18 Stellung 34 (`tests/test_da1.py`): Randabstand
  zur Außenfläche (95 %) 0,0068 → 0,0001 mm, Spitzenwert unverändert, 0,2–0,3 s je neuem Bild.
- **Messpunkte im Inneren (SI1):** ein Klick auf die Schnittfläche misst den Innenwert (`_si_schnitt_wert`, gleich der Farbe) und
  merkt den Materialpunkt im Volumen (`schnitt_innen.materialpunkt`, Festpunkt x0 = x − f·u(x0)); `punkt["innen"]`. In jedem Bild
  der Wiedergabe zeigen alle Messpunkte Ort und Wert dieses Bildes (`_si_messpunkte_bild`; innen aus dem Volumen, außen aus der
  Fläche), danach wieder die des Lastschritts. Die Messreihe (ME1) nimmt für Punkte im Inneren den Innenwert der Stellung
  (`_si_innenwert`) und ordnet Punkte der Außenhaut immer der Ergebnisfläche zu (vorher bei eingeschaltetem Schnitt der
  Schnittfläche – deren Dreiecke passten nicht zu den Werten).
- **Spannungen in Rapid-Stellungen immer (SI1):** Option „Spannungen in Zwischenstellungen“ und Rückfrage (ST1, N86) entfallen;
  jede Stellung speichert Von-Mises und den Spannungstensor je Knoten (Elementmittel), Dehnungen über das Hookesche Gesetz je
  Knoten (`stellungen_werkstoff` E, ν; Wärmedehnung `e["e0"]`). Obergrenze aller Stellungen 1 GB (vorher 600 MB). Alte Projekte
  mit dem Schlüssel `stellungen_vm` laden ohne Fehler (Schlüssel wird ignoriert).
- **Ergebnisauswahl (N106):** `_wg_erfassen` stellt die vom Nutzer gewählte Größe nach dem Vorbereiten der Exact-Inkremente zurück
  (fehlt die Größe in einem Inkrement, setzte die Anzeige still auf Von-Mises). Farbbereich der Wiedergabe: Größen, die nie negativ
  sind (`NIE_NEGATIV`), beginnen bei 0.
- **Manuelle Skala (N107/N111):** `_wg_bereich()` liefert den Farbbereich aller Bilder; „Manuelle Skala“ aus stellt ihn wieder
  her (nicht den Bereich des Endschritts), die Felder „Skala min/max“ zeigen die sichtbaren Grenzen, sind nur bei „an“
  bedienbar, beim Einschalten springt der Cursor in „Skala min“.
- **Punkte löschen (N105):** `clear_measurements` entfernt auch die gelben Zwischenmarken angefangener Messungen.
- **Schnitt und Explosion (N108):** Öffnet man ein anderes Bedienfenster, bleiben die Einstellungen von Schnitt und Explosion
  stehen (vorher: Abbruch, Explosion sprang auf den alten Stand).

## Messpunkte am Materialpunkt (ME1, v5.3.83, N110 a)
Der Punkt-Inspektor (Reiter Auswertung) speichert je Messpunkt die **unverformte Lage** (`_mess_eintraege[i]["punkt"]["p0"]`, über die
Dreiecke der Ergebnisfläche wie bei den Pfaden) und den Wert. Ändert man nur die Überhöhung (schneller Pfad in
`update_results_visualization` bzw. `praezise`), löscht `_messungen_bei_skalierung_loeschen` nur noch Abstands-/Winkelmessungen;
die Messpunkte bleiben und `_messpunkte_nachfuehren` setzt Kugel und Beschriftung an `p0 + f · u` (Test: Abweichung zum
Flächenknoten 0,00 mm, Weg beim Wechsel Überhöhung 1 → 5: 0,006 mm im Exact-Projekt P18). Bei neuem Ergebnis, Schrittwechsel oder
Animation werden Messungen wie bisher gelöscht (`clear_measurements`). Das Sammeln der Messreihe (Fenster „Messwerte exportieren“,
Doku 29) schaltet Schritte um und sperrt dazu das Löschen (`_mess_schutz`). Die Messlinien liegen schon in der unverformten Lage.

* **Messpunkte in der Explosion (MP1, N129).** Messpunkte des Punkt-Inspektors (Kugel + Wert) bleiben in der Explosion sichtbar und folgen ihrem Bauteil
  (`_pk_versatz`, `_mp_aktoren_ersetzen`, `_messpunkte_versatz` in `fenster/messreihe_ui.py`; Aufruf aus `_messungen_sichtbarkeit`). Die Beschriftung ist ein
  Bildschirmobjekt und wird deshalb an Ort + Versatz neu gesetzt. Messlinien und Pfade bleiben ausgeblendet. `_messpunkt_aktoren` gibt alle neuen Bildteile zurück
  (das Punktgitter von `add_point_labels` blieb sonst als Spur stehen).

## Abspielfenster: Pfeile, manuelle Skala, Einzelspitze (AB1, v5.3.90)
- **Pfeilknöpfe „ein Bild vor/zurück“ (N127):** zwei Ursachen. (1) Beim Abspielen und in der Pause setzte `_schritt_abspiel_tick` die Pfeile
  nach dem Lastschritt (bei einem Lastschritt beide gesperrt) – jetzt nach der Reglerstellung. (2) Im Exact-Modus setzte
  `_wg_erfassen` (über `_praezise_auswahl_fuellen` → `_st_sync`) den Regler beim ersten Stellungsbild auf den Lastschritt zurück,
  der erste Klick blieb wirkungslos – `_st_slider_geaendert` stellt den Regler nach dem Erfassen zurück. `_schritt_relativ` merkt
  das angezeigte Bild vor dem Anhalten und zeigt es auch dann neu, wenn der Regler schon dort steht.
- **Manuelle Skala beim Abspielen (N114):** `_wg_beginn` setzte beim Start immer die automatische Skala aller Bilder, `_wg_ende`
  stellte die alte automatische zurück. Bei eingeschalteter manueller Skala gelten jetzt in beiden Fällen die Felder „Skala min/max“.
- **Grenzen merken (N115):** `skala_grenzen` {Größe: [min, max]} – gemerkt beim Eingeben (Felder, Dialog „Farbskala“), eingesetzt beim
  Einschalten der manuellen Skala und beim Wechsel der Größe, im Projekt unter `skala_grenzen` gespeichert, bei „Neu“ geleert.
- **Einzelspitze (GW1-Wunsch):** `festigkeit_felder.robuster_bereich`: liegt das Maximum mehr als das 5-fache über dem 99,5-%-Wert
  (mindestens 200 Werte), reicht die Standardskala nur bis zum 99,5-%-Wert; die Spitze steht in der Statusleiste und in der Legende
  („Spitze bis …“, Farbe magenta über der Skala). Gilt für Rapid- und Exact-Ansicht und die Skala aller Bilder der Wiedergabe.
  Manuelle Skala und feste Skalen (Auslastung, Sicherheit) bleiben unberührt.

## Auslastung und Teilergebnis im Bericht (RE1, v5.3.91)
Auslastung und σ werden unter 10 mit 2 gültigen Stellen gezeigt (`_klein_zahl`, `fenster/ergebnis.py`). Der Bericht eines Exact-Teilergebnisses zeigt keine Rechenzeit, Kontakt- und Lagerkräfte (stammen nicht aus dem Teilergebnis). Reibkraft unter 1e-6 · Normalkraft gilt als Rauschen (0).

## Legende „über …“ und Messpunkte beim Inkrementwechsel (RW1, v5.3.95)
* **Legende Kontaktdruck „über 200“ (AB1-Rest).** Beim Ändern der Skalagrenzen (`update_clim_only`) blieb die Beschriftung der Felder
  über/unter der Skala vom Aufbau stehen: Skala 0 … 200 aufgebaut, danach manuell 0 … 100 → Leiste bis 100, Marke „über 200“ (Exact,
  Kontaktdruck, nachgestellt in `tests/test_rw1.py` Teil C). `_legende_grenzen_neu` (`fenster/ergebnis.py`) setzt „über <Max>“, „unter <Min>“
  bzw. „Spitze bis …“ (Einzelspitze, Standardskala) nach jeder Änderung neu.
* **Messpunkte bleiben beim Wechsel des Inkrements/Schritts auf derselben Fläche (MP1-Rest).** Das Erfassen der Zwischenbilder
  (`_wg_erfassen`, beim ersten Zug des Reglers) schaltet alle Inkremente durch und leerte dabei die Messliste. Jetzt läuft es mit `_mess_schutz`;
  beim Wechsel des Inkrements der Anzeige (`_praezise_visualisierung`, gleiches Ergebnis und Lastfall) löscht nur noch die
  Abstands-/Winkelmessungen, die Messpunkte bleiben und `_messpunkte_werte_neu` liest ihren Wert aus der neuen Fläche (Test: Werte = Messreihe).
  Ein Klick direkt nach dem Durchschalten tat still nichts (Mapper-Eingabe leer): `_process_pick` nimmt dann die Daten des Mappers.

**EF1 (v5.3.99):** Exact-Fortschritt im großen Fenster wie Rapid (anstelle der 3D-Ansicht, danach Zusammenfassung unter der Ansicht); Residuum-Achse nimmt Werte über 1 mit; Restzeit läuft herunter bzw. „unbekannt“; Hängerwächter nennt den Prozessor als Anteil aller Kerne. Details Doku 33 „## EF1“.

## Pfad-Diagramm, Kontaktzeile, Netz-Auswahlfeld (UB2, v5.3.101, N139, N140, N146)
- **Pfad-Diagramm:** öffnet sich nur beim Zeichnen eines Pfads, beim Wählen der Pfad-Art und per Doppelklick in der Pfadliste. Ändert sich der Schnitt (ein, aus, verschoben), wird ein **gerade offenes** Diagramm an gleicher Stelle ersetzt; ein geschlossenes bleibt zu (`_path_neu_bestimmen(diagramm_zeigen=False)`).
- **Kontaktzeile der Zusammenfassung (Rapid und Exact):** Kräfte ab 10 ganzzahlig, darunter 3 gültige Stellen (`fenster/hilfen.stellen_fmt`): „Normalkraft 3.28 N, Reibkraft 0.655 N“.
- **Netz-Auswahlfeld:** letzter Eintrag „Benutzerdefiniert (Kante von Hand)“; das Feld zeigt immer ein Preset, das zur Kante passt, sonst Benutzerdefiniert (`_res_preset_abgleichen`). Randbedingungsflächen (Lager grün, Last rot) liegen mit Polygon-Offset vor der Voxeloberfläche (kein Flackern/Flecken).

## Lagerreaktionen als fliegende Fenster im Bild (LR1, v5.3.102, N170, N65)
- **Auswahl im vorhandenen Ergebnis-Dropdown (LR1-Zusatz, v5.3.104, Anwenderwunsch):** kein eigenes Auswahlfeld. Im Gruppenfeld der Ergebnisart (Verschiebung, Spannung, Dehnung, …) steht als letzte Gruppe **„Lagerreaktionen“**, solange das Ergebnis Lagerreaktionen hat; im Größenfeld daneben **„Alle Lager“** und je Lager/Last ein Eintrag mit dem **Anzeigenamen aus dem Modellbaum** („Lager [Fest (XYZ gesperrt)]“, bei gleichen Namen „… – 2“; nie die interne Kennung `bc_…`). Die Fenster stehen **nur bei gewählter Gruppe**; jede andere Gruppe blendet sie aus. Die **Farbdarstellung bleibt unverändert** (kein Wechsel von Von-Mises usw.), und die Gruppe bleibt nach einer neuen Rechnung, Lastfall- oder Schrittwechsel gewählt (`result_group_combo` / `result_item_combo`, Mixin `LagerfensterMixin`: `_lager_gruppe_pflegen`, `_lager_fuelle_groessen`; Haken in `ErgebnisMixin._rebuild_result_selectors`, `_sync_result_selectors`, `_on_result_group_changed`, `_on_result_item_changed`). Bei vorgegebener Verschiebung (Rapid) steht zusätzlich die Kraft an der Vorgabefläche („Verschiebung […]“, nur Fx, Fy, Fz). Dieselbe Wahl noch einmal klicken holt einzeln geschlossene Fenster zurück. (Erste Fassung LR1 v5.3.102: eigenes Feld „Lagerreaktionen im Bild“ mit Aus/Alle/je Lager – ersetzt.)
- **Fenster** (`src/fenster/lagerfenster.py`, Mixin `LagerfensterMixin`, Kinder der 3D-Bildfläche): Titel = Anzeigename, Fx, Fy, Fz (Krafteinheit) und Mx, My, Mz (Standardsystem in **Nm**, sonst Momenteneinheit), **drei gültige Stellen** (`drei_stellen`: 449,6 → „450“, 20,012 → „20,0“), Werte unter 1e-6 des größten Betrags der Gruppe = 0, Zeile „Bezugspunkt: Flächenschwerpunkt (x; y; z mm)“ bzw. „Gelenkpunkt“ (Gelenk/Fernpunkt). Reaktion **auf das Bauteil**. Linie (`LagerLinien`, für die Maus durchsichtig) vom Fenster zum Bezugspunkt mit Punkt. Mit der Maus verschiebbar (der Platz wird **relativ zum Bezugspunkt** gemerkt, das Fenster wandert beim Drehen/Zoomen mit), × blendet ein Fenster aus. Nur im Reiter „Ergebnisse“.
- **Nachführung:** Bezugspunkt in Weltkoordinaten = Lage vor der Verformung + Verschiebung des nächsten Punktes der angezeigten Fläche (`_lager_anker_neu`, aus `_update_minmax`: folgt Überhöhung, Stellung, Schritt, Lastfall); Bildschirmlage bei jeder Kameraänderung und jedem Zeichnen (`_lager_nachfuehren`). Die **Werte** gelten je Lastfall und Schritt (`_show_support_reactions` → `_lager_aktualisieren`); für Zwischenstellungen gibt es keine eigenen Reaktionen (nicht gerechnet), dort wandert nur die Position. Rapid und Exact gleich (gleiche Satzform `{key, force, moment, center|bezug}`; bei Exact ist `computed_results` leer, deshalb hängt die Sichtbarkeit nur an `_lager_recs`).
- **Ergebnisliste:** je Lager eine aufgeklappte Zeile mit dem Anzeigenamen, darunter **eine Größe je Zeile** („Fx = 450 N“ … „Mz = 0 Nm“) und „Bezugspunkt: …“; Kräftebilanz wie bisher.
- **Bericht:** Abschnitt 3.3 enthält ein Bild „Lagerreaktionen“ – bei gewählter Gruppe „Lagerreaktionen“ mit der dortigen Wahl (ein Lager oder alle), sonst mit allen Lagern (der Bericht hat ein Kapitel dazu); einzeln geschlossene Fenster fehlen auch im Bericht. Das Bild zeigt die Von-Mises-Ansicht mit je einem Fenster samt Leitlinie am Bezugspunkt, Lage in der Berichtsverformung (`bericht._lager_eintraege`, `_flaggen_setzen` mit Platzwahl zur Bildmitte). Sind alle Fenster geschlossen, entfällt das Bild.
- Prüfung: `tests/test_lr1.py` (K Kragbalken Rapid, Z Zahnrad S0 Exact, B Bericht), Bilder `tests/bilder_lr1.py`.
