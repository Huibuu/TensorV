# 01 – Überblick und Architektur

[← Hauptdokument](00_INDEX.md)

## Zweck des Programms

„Voxel-based FEM Assistant“ ist ein Desktop-Programm für **linear-elastische Strukturmechanik direkt auf CAD-Geometrie**
ohne klassische Vernetzung. Ablauf aus Sicht des Anwenders:

1. STEP-Datei importieren (auch Baugruppen mit mehreren Solids; berührende Bauteile werden als Kontakt erkannt)
2. Randbedingungen auf CAD-Flächen setzen (Lager, Kräfte, Druck, Drehmoment, vorgegebene Verschiebung, Schraubenvorspannung, Schwerkraft),
   Kontaktart je Bauteilpaar (Verbund, ohne Abheben, reibungsfrei, Reibung) und Werkstoff je Bauteil
3. Voxelnetz erzeugen (regelmäßiges Hexaedergitter, Randzellen als „Cut-Cells“ an die CAD-Kontur angepasst)
4. Lösen auf der GPU (NVIDIA Warp, matrixfreies PCG mit geometrischem Multigrid)
5. Ergebnisse glatt auf der CAD-Oberfläche anzeigen, schneiden, messen, als Variante speichern und vergleichen
6. Modellversionen austauschen, wobei die Randbedingungen automatisch übertragen werden

## Technologie-Stack (installierte Versionen, Stand 04.10.2026)

| Bereich | Bibliothek | Version | Verwendung |
|---|---|---|---|
| Sprache | Python | 3.12.10 | `venv/` im Projektordner |
| GUI | PySide6 (Qt 6) | 6.11.2 | Hauptfenster, Dialoge |
| Diagramme | pyqtgraph (MIT) | 0.14.0 | alle Diagramme über `src/ui/diagramm.py` (seit v5.0.0, QC1; vorher Qt Charts, nur GPL-3) |
| 3D-Anzeige | pyvista / pyvistaqt / vtk | 0.49.0 / 0.13.1 / 9.7.1 | Rendering, Netze, Picking, Schnitte |
| CAD | build123d + cadquery-ocp-novtk (OpenCASCADE) | 0.13.0 / 8.0.1 | STEP-Import, B-Rep-Flächen, Tessellierung |
| GPU | warp-lang (NVIDIA Warp) | 1.17.0 | alle Rechenkernel (Solver, Innen/Außen-Test, Hauptwerte) |
| Numerik | numpy / scipy | 2.5.3 / 1.18.1 | Vektorisierung, KD-Bäume (`cKDTree`), `ndimage` |
| sonstiges | psutil / vtk | 7.2.2 / 9.7.1 | Speicherüberwachung / VTK-Unterbau von PyVista; `trimesh` ist seit v4.1.14 aus `requirements.txt` entfernt (im Programm seit v3.1.0 nicht mehr importiert) |

> **Hinweis:** `scipy` wird verwendet (Solver, Voxelizer, Modell-Austausch, Geometrie anpassen) und steht seit v4.1.14 mit fester Version in `requirements.txt`. Entwicklungswerkzeuge (z. B. `matplotlib`) stehen in `requirements-dev.txt`.

Zielhardware: NVIDIA-GPU mit CUDA (entwickelt auf RTX 3070 Laptop, 8 GB). Ohne CUDA läuft Warp auf der CPU (sehr langsam).

## Verzeichnisstruktur

```
<Programmordner>\
├── src\
│   ├── main.py                     Hauptfenster (MainWindow): Zusammenbau, `__init__`, `setup_ui`, Rechnen (`on_solve`/`_run_solve`), Theme, Auswahl/Pick, Export, 1 984 Zeilen (Aufteilung N3 abgeschlossen, A6)
│   ├── fenster\                    Teile des Hauptfensters als Mixin-Klassen, wörtlich aus main.py verschoben (N3, ab v4.3.0)
│   │   ├── hilfen.py               gemeinsame Modul-Hilfen: face_hash, bc_display_text, bc_art, bc_anzeige, Einheiten-Zahlen (kein Import von main)
│   │   ├── projekt_io.py           ProjektIOMixin: Speichern/Laden/Neu, Autosave, zuletzt geöffnet, Startseite, closeEvent
│   │   ├── lastfaelle.py           LastfaelleMixin: Lastfall-Tabelle, Auswahl, Schnappschüsse, Vergleich, Rechnen-Menü
│   │   ├── einheiten.py            EinheitenMixin: Einheitensystem wählen, Beschriftungen und Anzeige umstellen
│   │   ├── randbedingungen.py      RandbedingungenMixin: Kräfte/Lager anlegen, Eingabeformulare, Lastpfeil, Baum-Kontextmenü, Schwerkraft, Baumauswahl
│   │   ├── bauteile.py             BauteileMixin: Bauteilnamen/-farben/-legende, Kontakte, Eigenschaftsformulare, Werkstoffdialog
│   │   ├── ergebnis.py             ErgebnisMixin: Ergebnisart/Farbskala, Ergebnis-Darstellung, LOD, Hover, Verformung/Animation, Min/Max, Ampel, Sicherheitsfelder, Hinweise zum Ergebnis; Ergebnis-Konstanten (EXTRA_NODAL_FIELDS, SAFETY_*, …)
│   │   ├── auswahl.py              AuswahlMixin: Auswahl per Linksklick, Fang-Vorschau (B1)
│   │   ├── rueckgaengig.py         RueckgaengigMixin: Rückgängig/Wiederholen des Modellzustands (Schnappschuss ohne Geometrie, Stapel, Anwenden) (U1)
│   │   ├── messmarken.py           Anzeige2D: Messmarken, Pfeile, Wert im Bildschirmraum (B1)
│   │   ├── auswertung.py           AuswertungMixin: Schnitt, Pfad, Messen, Hüllquader, Drehpunkt/Momentachsen, gespeicherte Ansichten
│   │   ├── topologie.py            TopologieMixin: Dialog, Lauf, Zwischenstand, Ergebnisfelder, STL/STEP-Ausgabe, Ergebnisform übernehmen/zurück
│   │   ├── submodell.py            SubmodellMixin: Kasten-Vorschlag an der Spannungsspitze, Dialog, Submodell-Lauf (`SUBMODEL_*`)
│   │   └── geometrie.py            GeometrieMixin: CAD-/STL-Import, Modell austauschen, Geometrie anpassen, Gitterausrichtung, STEP-Export, Voxelisieren (`RESOLUTION_PRESETS`)
│   ├── clip_gizmo.py               Schnitt-Werkzeug (Pfeile/Bögen) für die Schnittansicht
│   ├── model_swap_dialog.py        Prüfdialog beim Modell-Austausch (auch für „Geometrie anpassen“)
│   ├── geometry_edit_dialog.py     Fenster „Geometrie anpassen“
│   ├── progress_window.py          Fortschrittsanzeige (Phasen, Konvergenzdiagramm, Zeitbilanz)
│   ├── screenshot.py               Screenshot speichern + Zwischenablage
│   ├── units.py                    Einheitensystem der Oberfläche (Umrechnung nach mm, N, MPa, Nm; F16)
│   ├── bc_arten.py                 feste Kennungen der Randbedingungen bc["art"] (A1/A2, Doku 11 „Kennungen“)
│   ├── geometry\
│   │   ├── importer.py             STEP → Bauteile (build123d Shape + PyVista-Netz)
│   │   ├── voxelizer.py            CAD-Netz → Voxelnetz (+ Cut-Cell-Randschicht; Baugruppe: je Bauteil)
│   │   ├── face_matching.py        Flächenabgleich altes/neues Modell (Modell-Austausch)
│   │   ├── geometry_edit.py        Geometrieoperationen mit Flächenhistorie, Geometrieprozess
│   │   ├── singularities.py        scharfe Innenkanten / zu kleine Innenradien aus der B-Rep (Hinweise zum Ergebnis)
│   │   └── stl_import.py           STL/OBJ → echtes B-Rep (Formerkennung, Ketten zu Kanten; „CAD importieren“)
│   ├── physics\
│   │   ├── solver.py               WarpSolver: Steifigkeit, Cut-Cells, Randbedingungen, PCG, Spannungen (3 728 Zeilen)
│   │   ├── multigrid.py            Geometrisches Multigrid (Vorkonditionierer, inkl. Kontakt)
│   │   ├── contact.py              Kontakt: Erkennung, Kontaktgeometrie, Zeilen, Augmented Lagrange, Reibung
│   │   └── field_mapping.py        Voxel-Felder → beliebige Punkte; Flächenunterteilung; Ergebnisfläche je Bauteil
│   ├── data\
│   │   └── werkstoffe.json         Werkstoffbibliothek (eigene Werkstoffe im Benutzerordner, Doku 03)
│   ├── ui\
│   │   ├── startseite.py           Startseite: Vorschaubild, Speichern, Beispielbilder
│   │   └── hilfe.py                F1-Hilfe und Hilfstexte der Leisten
│   └── postprocessing\
│       ├── measure.py              Messwerkzeug (Abstand, Winkel, Radius, Hüllquader; Doku 13)
│       ├── result_snapshot.py      Varianten speichern/laden (Format 2: Knotenfeld; Format 1: Fläche), ResultStore
│       ├── field_codec.py          verlustbegrenzte Kodierung von Knotenfeldern, Voxelbelegung, Dreiecksnetzen
│       ├── result_warnings.py      Hinweise zum Ergebnis: Singularitäten, Streckgrenze, große Verformung, Kontaktbreite
│       ├── compare_window.py       Vergleichsfenster (bis 4 Varianten, Legende, Schnitt, Screenshot)
│       └── section_cap.py          Schnittfläche aus CAD-Kontur, exakter Schnitt der Außenfläche
├── tests\                          GUI- und Physik-Regressionstests + Beispielprojekte
├── validation\                     Validierungs-Suite (16 Fälle inkl. Kontakt, Bericht, Verlauf)
├── dokumentation\                  DIESE Dokumentation
├── Solver_Validierung.bat          1-Klick-Start der Validierungs-Suite (GUI)
├── Referenzhalterung_Validierung.bat          1-Klick-Start Referenzhalterung (~20 min)
├── requirements.txt
└── venv\                           Python-Umgebung (nicht im Git)
```

Die veralteten Dokumente `docs/FEM_Math_Documentation.md` und `docs/AUDIT_SOLVER.md` (Penalty-Lager,
Jacobi-Vorkonditionierer, Hourglass-Stabilisierung) wurden in v4.0.2 auf Wunsch des Nutzers entfernt (Git-Historie bis
v4.0.1). Für den aktuellen Stand gilt diese Dokumentation.

## Modulabhängigkeiten

```mermaid
graph TD
    main[src/main.py<br/>MainWindow] --> importer[geometry/importer.py]
    main --> voxelizer[geometry/voxelizer.py]
    main --> solver[physics/solver.py]
    main --> arten[bc_arten.py]
    solver --> arten
    main --> fm[physics/field_mapping.py]
    main --> prog[progress_window.py]
    main --> gizmo[clip_gizmo.py]
    main --> cap[postprocessing/section_cap.py]
    main --> snap[postprocessing/result_snapshot.py]
    main --> cmp[postprocessing/compare_window.py]
    main --> match[geometry/face_matching.py]
    main --> swapdlg[model_swap_dialog.py]
    main --> geodlg[geometry_edit_dialog.py]
    main --> shot[screenshot.py]
    solver --> mg[physics/multigrid.py]
    solver --> fm
    voxelizer --> solver
    cap --> fm
    snap --> fm
    cmp --> snap
    cmp --> shot
    swapdlg --> match
    geodlg --> gedit[geometry/geometry_edit.py]
    geodlg --> match
    geodlg --> swapdlg
    geodlg --> importer
    match --> gedit
```

`bc_arten.py` (ab v4.3.0) hält die festen Kennungen der Randbedingungen (`Art`, Mengen, Text → Kennung); Solver, Topologie,
Submodell, Ergebnis- und Modellprüfung fragen die Lastart nur darüber ab ([11](11_randbedingungen.md) „Kennungen“).
`voxelizer.py` importiert `check_inside_kernel` aus `solver.py` (Innen/Außen-Test auf der GPU). Ein Import von
`solver.py` initialisiert Warp (`wp.init()` auf Modulebene).

## Datenfluss einer Berechnung

```mermaid
flowchart LR
    STEP[STEP-Datei] -->|load_step_parts| PARTS["cad_parts<br/>[{name, shape, mesh}]"]
    PARTS -->|create_voxel_mesh| VOX["Voxelnetz<br/>pv.UnstructuredGrid (VTK_VOXEL)"]
    PARTS --> BC["bcs<br/>Liste von Dicts"]
    VOX --> S[WarpSolver.solve]
    BC --> S
    MAT[material E, ν, ρ] --> S
    S --> RES["computed_results<br/>Dict mit Knoten-/Zellfeldern"]
    RES -->|update_results_visualization| VIEW["Voxel-Punktfelder<br/>→ CAD-Ergebnisfläche"]
    VIEW --> CLIP[Schnittansicht]
    VIEW --> SNAP[Variante speichern]
```

## Einheiten und Konventionen

| Größe | Einheit | Bemerkung |
|---|---|---|
| Länge | mm | CAD-Koordinaten |
| Kraft | N | |
| Spannung, E-Modul | MPa = N/mm² | `MATERIAL_UNITS = "MPa"`, im Projekt gespeichert |
| Dichte | Eingabe g/cm³ | Solver rechnet `rho * 1e-9` → t/mm³ |
| Schwerkraft | Eingabe m/s² | Solver rechnet ×1000 → mm/s² |
| Drehmoment | Eingabe Nm | Solver rechnet ×1000 → Nmm |
| Dehnungen | Anzeige in % | Solver intern dimensionslos, Ausgabe ×100 |
| Schubdehnung | technische Gleitung γ = 2·ε_ij | Voigt-Reihenfolge [xx, yy, zz, xy, yz, xz] |

**Wählbares Einheitensystem der Oberfläche (ab v4.2.27, F16, `src/units.py`).** Länge mm | m, Kraft N | kN, Spannung
MPa | GPa, Moment Nm | Nmm (Knopf „Einheiten“ in der Gruppe Projekt). Abgeleitet: Fläche, Volumen, Bettung (Kraft/Länge³),
Energie/Nachgiebigkeit (Kraft·Länge), Dichte (g/cm³ im mm-System, kg/m³ im Meter-System). **Intern bleibt alles mm, N, MPa,
Nm** (Solver, Randbedingungswerte im Projekt, Materialwerte, Ergebnisfelder, `fem_api`); nur Eingabefelder, Beschriftungen und
Anzeigen rechnen um. Das Standardsystem (mm, N, MPa, Nm) ist der Stand bis v4.2.26 – dort sind alle Faktoren 1 und die Oberfläche
ist unverändert. Das gewählte System steht im Projekt (`"units"`), fehlt der Eintrag (altes Projekt), gilt der Standard;
„Neues Projekt“ behält die gewählte Einheit der Sitzung. Schwerkraft bleibt in m/s² (in beiden Systemen). Einzelheiten: [03](03_bedienung.md#einheiten-ab-v4227-f16).

**Voigt-Reihenfolge** überall: `[xx, yy, zz, xy, yz, xz]` (auch in Warp-Kernels und gespeicherten Varianten).

## Laufzeitmodell

* **Ein Thread**: Die GPU-Rechnung läuft im GUI-Thread. Das Fortschrittsfenster ruft höchstens ~5× pro Sekunde
  `QApplication.processEvents()` auf, damit die Oberfläche reagiert (siehe [17](17_screenshot_fortschritt_einstellungen.md)).
* **Warp-Kernel** werden beim ersten Aufruf JIT-kompiliert und im Cache `%LOCALAPPDATA%\NVIDIA\warp\Cache\1.17.0` abgelegt.
* **Speicher**: ca. 1–1,3 KB GPU-Speicher pro Voxel, Grundbedarf ~600 MB (`GPU_BYTES_PER_VOXEL`, `GPU_BYTES_BASE` in
  `main.py`). Vor dem Lösen wird gewarnt, wenn der Bedarf 90 % des GPU-Speichers übersteigt.
