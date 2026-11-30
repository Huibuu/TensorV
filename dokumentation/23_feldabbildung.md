# 23 – Feldabbildung und Flächenunterteilung (`src/physics/field_mapping.py`)

[← Hauptdokument](00_INDEX.md)

## `VoxelFieldMapper(voxel_mesh)`

Überträgt Knotenfelder des Voxelnetzes **exakt** auf beliebige Punkte (CAD-Oberfläche, Schnittflächen, Messpunkte):
ausgewertet werden die trilinearen FE-Ansatzfunktionen der Zelle, die den Punkt enthält – genau das Feld, das der
Solver berechnet hat (keine Glättung, keine Abstandsgewichtung).

* Konstruktor: VTK_VOXEL-Zellen (Ecke = x + 2y + 4z, über `cell_connectivity`), Kantenlänge `h` (Median einer
  Stichprobe), Ursprung (kleinste Voxelecke), Gitterindex je Zelle
* **GPU-Weg (ab v3.1.0, Standard)**: `field_mapping_gpu.GpuLocator` – je Bauteil eine dichte Index-Tabelle
  (Gitterzelle → Zellnummer) auf der GPU; `locate_kernel` (eigene Zelle, sonst die 26 Nachbarn in derselben
  Reihenfolge und mit derselben Toleranz wie der CPU-Weg) und `interp_kernel` (trilinear, float64). Knotenfelder
  werden je Mapper auf der GPU gepuffert (Schlüssel: Speicheradresse/Form, bis 1 GB) – die Verfeinerung fragt dieselben
  Felder 12× ab. Geprüft gegen den CPU-Weg: gleiche Zellen, gleiche NaN-Muster, Abweichung ≤ 2·10⁻¹².
  Referenzhalterung,6 Mio. Voxel: Interpolation 1,8 s → 0,05 s (500 000 Punkte), Ergebnisfläche 8,1 → 4,5 s.
  Zellnummern = Netzreihenfolge (`cell_ids` = Identität).
* **CPU-Weg** (Rückfall ohne Warp/GPU oder bei Tabellen > 300 Mio. Einträgen, `GpuLocator.MAX_GRID`): sortierte
  Schlüssel (`_keys`) → Zellsuche per `searchsorted` (`_locate_cpu`)
* `locate(query) → (cell, loc, dist)`: Zelle und lokale Koordinaten (0…1) je Punkt. Punkte außerhalb aller Voxel
  (die CAD-Fläche liegt am Rand teils zwischen den Voxeln) → Suche in den 26 Nachbarzellen nach dem nächstgelegenen
  Punkt des Voxelgebiets; `dist` = Abstand dorthin
* `interpolate(query, fields) → dict`: `fields` = {Name: (n,) oder (n, k) Knotenwerte}; Gewichte der 8 Ecken
  `w_c = (x | 1−x)(y | 1−y)(z | 1−z)` je Bit; nicht gefundene Punkte → NaN; zusätzlich `"_distance"`

Verwendet in: `_results_on_cad_surface` (main), `ResultStore._load_nodal` und `build_compare_surface` (Varianten),
`build_section_cap` (Schnitt), Validierung (Messpunkte).

### Baugruppen (ab v2.6.0)
`locate(query, part=None)` / `interpolate(query, fields, part=None)`: mit `part` (Zahl oder Array je Punkt) wird im
angegebenen Bauteil gesucht (Schlüssel je Bauteil verschoben, `D`). Ohne Angabe: Bauteil, dessen Voxel den Punkt
enthält; bei Überlagerung (Kontaktzone) der Voxel mit größerem Füllanteil (`fill`). `cell_ids`: sortierte Position →
Zellnummer im Netz (für die Kontaktgeometrie).

## `build_result_surface(part_meshes, voxel_mesh, pitch, sub_budget, refine_budget, contact, progress)`
Ergebnisfläche je Bauteil (Unterteilen, Verfeinern, Interpolieren mit `part`), Kontaktgrößen über
`contact_fields_on_points` (nächster Kontaktpunkt ≤ 0,6 Voxel), zusammengeführt; Rückgabe `(surf, cad_raw, mapper)`.
Genutzt von `MainWindow._results_on_cad_surface`, `ResultStore._load_nodal` (Variantenformat 2, Budget 600 000 /
1 500 000) und `result_snapshot.build_compare_surface` (Format 1).

**Ab v3.5.0:** jeder Kantenmittelpunkt entsteht genau einmal (Kantenschlüssel min·N + max, sortiert gehalten,
`searchsorted`), Eingabe-Duplikate werden am Anfang zusammengeführt; dadurch halb so viele Wertabfragen und keine
Duplikatsuche am Ende. Ergebnis identisch zur früheren Fassung ([27](27_geschwindigkeit.md) § 2.7).

**Budget von `refine_by_value` (ab v3.3.0):** Reicht `max_triangles` nicht mehr für alle Teilungen einer Runde, werden
nur die Kanten mit der größten Wertänderung geteilt (bis zum Budget), danach endet die Verfeinerung. Bis v3.2 brach
sie dann sofort ab – lag das CAD-Netz schon nahe am Budget (Referenzhalterung 000 Dreiecke, Variantenablage 300 000), wurde
gar nicht verfeinert ([29](29_ergebnis_export.md)).

## `subdivide_long_triangles(surf, max_edge, max_triangles=1_000_000)`

Unterteilung mit Dreiecksbudget: Kantenlänge vorab so wählen, dass **ein** Durchlauf reicht.
* Schätzung der Dreieckszahl je Kantenlänge e: ungeteilte Dreiecke zählen 1, geteilte ~2,9·2·(L/e)·(H/e)
  (L = längste Kante, H = Höhe darauf; Faktor 2,9 an realen CAD-Triangulierungen gemessen)
* hat das Netz schon ≥ 80 % des Budgets → unverändert zurück (Fix: früher Endlosschleife bei der Suche)
* Budget überschritten → Kantenlänge per Verdopplung + Bisektion (max. 60 + 30 Schritte) anpassen
* dann `_subdivide_long_triangles(surf, e, 1e12)`

### `_subdivide_long_triangles(surf, max_edge, max_triangles)`
Vektorisierte Längste-Kante-Bisektion (ersetzt VTKs `subdivide_adaptive`, das bei Millionen Dreiecken minutenlang
rechnete): bis zu 64 Runden; je Runde alle Dreiecke mit längster Kante > max_edge an dieser Kante halbieren.
Danach doppelte Kantenmittelpunkte über gerundete Koordinaten (Toleranz 1e-7·Ausdehnung) zusammenführen und entartete
Dreiecke entfernen.

> **Hängende Knoten:** Ein Nachbardreieck wird nicht mitgeteilt, wenn eines halbiert wird → T-Knoten. Für die Anzeige
> egal, für Schnitte/Konturen entlang der unterteilten Fläche aber relevant (zerrissene Linien). Siehe [14](14_schnittansicht.md).

## `refine_by_value(surf, value_fn, min_edge, tol, max_triangles=3_000_000, max_iter=12)`

Wertabhängige Verfeinerung: halbiert die längste Kante eines Dreiecks, solange sich das Feld entlang dieser Kante um
mehr als `tol` ändert (Felder vorher auf ihre Spanne normiert) und die Kante länger als `min_edge` ist. Neue
Mittelpunkte werden über `value_fn(points) → (N, k)` ausgewertet (in der Praxis: `VoxelFieldMapper.interpolate`).
Ergebnis: fein in Kerben und an Gradienten, grob auf ruhigen Flächen; keine sichtbaren „Strahlen“ entlang langer,
spitzer CAD-Dreiecke. Abbruch, wenn das Budget erreicht würde.
