# 40 – Konventionen und bekannte Fallstricke

[← Hauptdokument](00_INDEX.md)

## Code-Konventionen

* Kommentare, Docstrings, Oberflächentexte und Meldungen **auf Deutsch**; Bezeichner meist englisch.
* Begründete Korrekturen werden im Code mit `# FIX: …` kommentiert (warum es vorher falsch war).
* Zeilenenden: `src/main.py` **CRLF**, neuere Module LF. Bei skriptgesteuerten Änderungen an `main.py` mit
  `newline="\r\n"` schreiben.
* Neue Module unter `src/…` werden als `src.<paket>.<modul>` importiert (keine `__init__.py`).
* GPU-Code: Warp-Kernel mit `@wp.kernel`; float64 nur im äußeren PCG, sonst float32.
* Versionen werden als Commit-Präfix geführt (`v2.4.0: …`).

## Lizenzen (seit v5.0.0, verbindlich – Grundlage [50](50_lizenzen.md) § 5.1)

Das Programm soll später ohne Probleme veröffentlicht werden können (Apache-2.0, Entscheid N1). Darum gilt für
**alles, was neu dazukommt**:

* **Vor jeder neuen Bibliothek die Lizenz prüfen** und in [50](50_lizenzen.md) sowie `THIRD_PARTY_NOTICES.md`
  eintragen (Paket, Version, Lizenz, wofür). Keine Bibliothek ohne klare Lizenzangabe.
* **Im selben Prozess erlaubt:** MIT, BSD, Apache-2.0, PSF, MPL-2.0 (Dateien unverändert) und LGPL – LGPL nur als
  austauschbare, dynamisch geladene Bibliothek.
* **GPL (auch „GPL mit Ausnahme“, AGPL) nur als eigenes Programm**, das über Dateien angesprochen wird (Gmsh,
  CalculiX). Kein `import` einer GPL-Bibliothek im Programmprozess.
* **Kein Qt-Modul, das es frei nur unter GPL gibt** (z. B. Qt Charts, Qt Data Visualization). Vor dem Einbau eines
  Qt-Moduls dessen Lizenz in der Qt-Dokumentation prüfen.
* **Fremde Dateien** (Geometrien, Daten, Werkstoffwerte, Icons, Schriften, Code-Schnipsel) nur mit geklärter
  Herkunft und Lizenz; Herkunft in der Datei oder in [50](50_lizenzen.md) vermerken. Referenzhalterung-Daten nicht neu einchecken.
* Ausnahme nur Entwicklungswerkzeuge, die nicht ausgeliefert werden (`requirements-dev.txt`), mit Vermerk in [50](50_lizenzen.md).
* **Qt nur aus PySide6_Essentials** (`requirements.txt`); PySide6_Addons nur für Tests (`requirements-dev.txt`). Fremde
  Pakete können Qt-Module von selbst laden (QtPy lud Qt Data Visualization, GPL-3): `src/qt_lizenz.py` sperrt diese
  Module beim Start; `tests/test_lizenzen.py` prüft die geladenen Module und DLLs ([50](50_lizenzen.md) § 7.3).
* **Haftungsausschluss** nur aus `src/haftung.py` holen (kein zweiter Text). Wer eine neue Ausgabe von Ergebnissen
  baut (Bericht, Export mit Freitext), setzt dort `haftung.kurz()` bzw. den vollen Text ein; Inhalt geändert →
  `haftung.STAND` erhöhen ([50](50_lizenzen.md) § 7.5).

## Fallstricke (aus behobenen Fehlern gelernt)

| Thema | Problem | Lösung / Regel |
|---|---|---|
| **CalculiX mit Kontakt** | stürzt mehrkernig ab (0xC0000005 bzw. Ende ohne Meldung) – Steifigkeit/Ergebnis (PR6) und auch nur der Gleichungslöser (EX1: Schnapphaken plastisch bei 40,7 %) | **Immer ganz einkernig**: `ccx_lauf.ccx_umgebung(kontakt=True)` setzt OMP, Steifigkeit, Ergebnisse und Löser auf 1; kein Schalter, nicht erneut testen (Entscheid Anwender; Doku 51 § 10.7, Doku 33 „PR6“, „EX1“) |
| Knotenreihenfolge | VTK_VOXEL ≠ HEXA8 (Ecken 2↔3, 6↔7) | Solver tauscht; `field_mapping` arbeitet in VTK-Reihenfolge – nicht mischen ([20](20_geometrie_import_voxelisierung.md)) |
| Voxelgröße | PyVista rundet die Zellanzahl → Voxel sind Quader | immer `get_voxel_spacing()` statt `pitch` verwenden |
| Aktive Skalare | VTK-Mapper mit `UsePointData` färben nach dem **aktiven** Feld des Netzes. Beim Tausch des Netzes (LOD, Schnitt) erscheinen sonst Farben eines anderen Feldes oder grau | vor jedem `SetInputData` die Ergebnisart aktivieren (`_set_result_input`, `_lod_begin`) oder `SelectColorArray` + `UsePointFieldData` |
| PyVista-Farbbalken | gleiche Titel werden zusammengelegt | Titel je Ansicht eindeutig machen (angehängte Leerzeichen) |
| Ebene genau auf Netzpunkten | Schnitte entarten (fast leere Schnittfläche) | `_safe_origin` (minimaler Versatz) |
| Koplanare Flächen | Z-Fighting (Flimmern/Sprenkel) | Kappe/Ebene minimal versetzen; Kappe mit einheitlichen Normalen |
| Hängende Knoten | `subdivide_long_triangles`/`refine_by_value` erzeugen T-Knoten → Konturen zerrissen | Konturen aus der geschlossenen Roh-Triangulierung `cad_raw` |
| `face.center()` | liegt bei Zylinderflächen auf dem Mantel, nicht auf der Achse | Flächenschwerpunkt aus der Tessellierung ([16](16_modell_austausch.md)) |
| VTK-Picker auf dünnen Griffen | unzuverlässige Treffer | eigene Trefferprüfung in Bildschirmkoordinaten ([14](14_schnittansicht.md)) |
| vtkOBBTree.IntersectWithLine | lieferte nicht alle Schnittpunkte | eigener Möller-Trumbore-Strahlschnitt ([16](16_modell_austausch.md)) |
| OCCT-Boolesche Operation mit mehreren Werkzeugen | Werkzeuge werden **untereinander nicht** verschnitten → überlappende Werkzeuge bleiben getrennte Körper | Werkzeuge vorab vereinigen (`geometry_edit._union`) |
| OCCT-Algorithmen verändern ihr Eingangsmodell | wiederholte Operationen auf demselben Solid lieferten falsche Ergebnisse/Historien | jede Operation auf einer frischen Kopie (BRep-Datei im Geometrieprozess) |
| `ShapeFix_Shape` nach Booleschen Operationen | Flächenhistorie geht verloren | Ersetzungen über `fix.Context().Value(face)` übernehmen (`_History.apply_reshape`) |
| `ShapeUpgrade_UnifySameDomain` | verschmilzt im ganzen Bauteil gleichartige Flächen, auch weit weg von der Änderung → Randbedingungen würden größer | bei „Geometrie anpassen“ nicht verwenden |
| OCCT-Offset (`BRepOffset_MakeOffset` ohne Thickening) | scheitert, sobald Freiformflächen angrenzen | Aufdicken (Thickening) + Boolesche Operation ([18](18_geometrie_anpassen.md)) |
| OCCT „Glue“ bei Booleschen Operationen | sehr schnell, aber nur korrekt, wenn sich die Körper nicht durchdringen | nur für Füllkörper im Hohlraum einer Bohrung; beim Aufdicken nicht ([18](18_geometrie_anpassen.md#geschwindigkeit)) |
| Flächen aus `TopExp.MapShapesAndAncestors` | kommen als `TopoDS_Shape`, nicht als `TopoDS_Face` – `BRepAdaptor_Surface` lehnt sie ab | `TopoDS.Face(f)` |
| Testteile ohne geteilte Flächen | build123d schreibt Bohrungen als eine Fläche mit Naht; viele CAD-Programme teilen sie in Hälften | im Test mit `ShapeUpgrade_ShapeDivideClosed` teilen (`tests/test_geometry_edit.py`) |
| OCCT-Algorithmen hängen | Defeaturing großer Merkmale in Freiformflächen > 2 min, nicht unterbrechbar | eigener Prozess mit Zeitlimit (`GeometryWorker`) |
| OCP-Namen | `TopoDS.Face` (nicht `Face_s`), `IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher` aus `OCP.collections` (kein `TopTools_IndexedMapOfShape`), `Bnd_Box.Get()` nicht nutzbar → `CornerMin/CornerMax` | siehe `geometry_edit.py` |
| Offscreen-Tests mit Klicks | VTK-Fenster hat die Größe 0×0 → Klickkoordinaten bedeutungslos | `plotter.ren_win.SetSize(...)` aus der Widgetgröße setzen (`tests/test_geometry_edit.py`) |
| Tests rufen Auswahlfunktionen direkt auf | der echte Mausweg (Interaktionsstil, Kamera-Drehen mit derselben Taste) bleibt ungetestet – so blieb die Auswahl in „Geometrie anpassen“ anfangs wirkungslos | Mausereignisse über `iren.SetEventInformation` + `iren.InvokeEvent(...)` simulieren |
| Fest eingestellte Glätter-Dämpfung (ω = 0,6) | gedämpftes Jacobi nur stabil für ω·λ_max < 2; λ_max wächst mit ν → PCG divergierte ab ν ≈ 0,41 | Dämpfung je Ebene aus λ_max ([26](26_elementgenauigkeit_locking.md)) |
| λ_max per Potenzmethode mit wenigen Schritten | unterschätzt (Referenzhalterung: 3,1 statt ≥ 3,98) → ω·λ_max > 2, Iterationszahl hing von der Knotennummerierung ab (84–139) | Lanczos (20 Schritte) × 1,1, Chebyshev-Glätter ([22](22_multigrid.md)) |
| Zeitmessung direkt nach Code-Änderung an Warp-Kerneln | erster Lauf kompiliert die Kernel (bis ~10 s, z. B. „Multigrid-Aufbau 16 s“) | zweiten Lauf werten; Kernel-Cache unter `%LOCALAPPDATA%\NVIDIA\warp\Cache` |
| Mehrere Prozesse gleichzeitig nach einer Kernel-Änderung (Suite mit `--jobs`) | jeder Prozess kompiliert die Kernel selbst und schreibt in denselben Warp-Kernel-Cache | vorab einmal `run_validation.py --warmup` (`wp.force_load`), macht die Suite bei jobs > 1 selbst |
| Ergebnisse zweier Läufe „bitgleich“ vergleichen | nicht reproduzierbar: `atomic_add` in solver/multigrid/contact summiert in wechselnder Reihenfolge – Werte schwanken ~1e-7 relativ, Fehlerschätzer nahe 0 bis 30 %, Iterationen ±1 (auch nacheinander, jobs = 1) | gegen die Lauf-zu-Lauf-Streuung vergleichen (Doku 33 Paket SUITE) |
| Mehrere GPU-Prozesse gleichzeitig | die GPU teilt die Zeit zwischen Prozessen; Fälle mit vielen kleinen Kerneln und Synchronisation werden stark gebremst (K5 21 s allein, 343 s bei 4 gleichzeitig) | Suite höchstens `--jobs 3` |
| Speicher eines Kindprozesses über `venv\Scripts\python.exe` messen | der venv-Starter startet den eigentlichen Interpreter als weiteren Prozess – das Popen-Handle zeigt auf den Starter (4 MB) | Prozessbaum abfragen (psutil, `RamWatch` in `run_validation.py`) |
| GPU-Interpolation mit Konstanten `1.0` in float64-Ausdrücken | Warp: „Input types must be the same (float32, float64)“ | `wp.float64(1.0)` schreiben |
| Dreiecksbudget kleiner als das CAD-Netz | `refine_by_value` brach ab, Variante = unverfeinerte CAD-Fläche (Referenzhalterung) | Budget teilweise ausnutzen (größte Wertänderung zuerst); Varianten speichern das Knotenfeld ([29](29_ergebnis_export.md)) |
| lzma für große Ganzzahl-Ströme | Stufe 6: 80 s für 9 Spalten Referenzhalterung | bz2 mit nach Stelle getrennten Bytes (2,7 s, +10 % Größe) |
| Screenshot eines `QtInteractor` offscreen | „Render window is not current“ | Bildprüfung im Test mit eigenem `pv.Plotter(off_screen=True)` |
| Normale einer B-Rep-Fläche über `ShapeAnalysis_Surface(...).ValueOfUV` je Punkt | teure Projektion je Aufruf; mit hunderten Punkten je Kante bei Referenzhalterung s | uv über die Parameterkurve der Kante (`BRepAdaptor_Curve2d(edge, face).Value(t)`), `BRepGProp_Face` je Fläche einmal; wenige Prüfstellen, tangentiale Kanten früh verwerfen |
| Python-Hash von OCP-Objekten (`TShape().__hash__`) | nicht stabil – dieselbe Kante bekommt verschiedene Schlüssel, Kanten werden doppelt/gar nicht den Flächen zugeordnet | `IndexedMap` der Kanten (`TopExp.MapShapes_s`) und deren Index als Schlüssel (`singularities._edges_with_faces`) |
| Spannungsspitze an scharfer Innenkante | liegt auf dem Voxelgitter 2–3 Voxel neben der Kante, nicht auf ihr | Abstandsgrenzen der Hinweise ≥ 3 Voxel (`result_warnings.NEAR_MAX_VOXELS`) |
| `pitch` als Voxelkante | PyVista rundet die Zellanzahl, die echte Kante weicht ab | für Abstände in Voxeln `get_voxel_spacing(voxel_mesh)` verwenden (auch in `_update_result_warnings`) |
| Validierung in der Konsole mit Umleitung in eine Datei | Ausgabe scheitert an „−“ (Windows-Codepage cp1252) | `PYTHONIOENCODING=utf-8` setzen |
| `plotter.clear()` | entfernt auch alle Lichter → Ergebnisse blass | `remove_all_lights()` + `enable_lightkit()` danach |
| Rückfragen während der Rechnung | Fortschrittsfenster verdeckte den Dialog | Rückfragen **vor** dem Einblenden stellen |
| Endlosschleife Flächenunterteilung | Budget-Suche fiel nie unter das Budget | früher Abbruch + Schleifenbegrenzung |
| Innen/Außen-Test | Vorzeichen der nächsten Normale versagt bei dünnen Wänden | generalisierte Windungszahl |
| Baugruppen | nur das erste Bauteil an den Solver übergeben → Randzellen der übrigen „außen“ | immer alle Bauteilnetze übergeben |
| Laden in offenes Projekt | Bauteile/BCs doppelt | `load_project_file` ruft zuerst `on_new_project` |
| E-Modul-Einheit | alte Projekte in GPa | `material_units` prüfen, sonst ×1000 |
| Speichern in denselben Ordner | Quelle = Ziel beim Kopieren (WinError 32) | Gleichheit prüfen, nicht kopieren |
| Baugruppe/Knotensuche | an Kontaktflächen liegen Knoten mehrerer Bauteile übereinander | Suche immer mit Bauteil (`part`, `_bc_parts`, `virtual_ijk`) |
| Kontakt überbestimmt | viele Kontaktpunkte je Voxelknoten → Kraft je Punkt oszilliert/driftet, Grenzzyklus bei schmalen Zonen | ab v3.7.0 Kopplung je Knoten ([25](25_kontakt.md) § 13); vorher Verbund per Penalty, Konvergenz über Knotenkräfte, Anzeige geglättet |
| Eigener VTK-Interaktorstil (Unterklasse mit Python-Attributen) nur an `SetInteractorStyle` übergeben | Python entfernt den Wrapper, VTK ruft danach ein leeres Objekt auf (`'_ClipStyle' object has no attribute 'win'`), Klicks auf das Schnitt-Werkzeug wirken nicht | Stil-Objekt am Fenster festhalten (`self._clip_style`, im Hauptfenster `self.custom_style`) |
| GUI-Test mit Mausereignissen offscreen | VTK-Fenster hat die Größe 0 × 0, alle Bildschirmkoordinaten sind 0 – nichts wird getroffen | Fenster `resize`, `processEvents`, dann `ren_win.SetSize(interactor.size())` (wie `test_geometry_edit.py`) |
| Konsolenausgabe der Suite in eine Datei umgeleitet | Python schreibt dann cp1252, „−“ in Messgrößennamen → `UnicodeEncodeError`, Suite bricht nach dem ersten Fall ab | `PYTHONIOENCODING=utf-8` setzen |
| Testskript bricht ab | bis v3.6 nur „weniger Messgrößen“ in der Zusammenfassung (z.B. 274 statt 300) | seit v3.7.0 zählt der Abbruch als Fehlschlag; Messgrößenzahl je Fall mit dem Vorlauf vergleichen |
| Kopplungspunkt im Mittel der Punkte statt auf dem Knoten | am Rand der Kontaktfläche liegt das Mittel 0,375 Voxel innen → Zeile gibt nur 62,5 % ihrer Kraft an den Randknoten, Randdruck +66 %, Ecken +138 % | Kopplungspunkt in der Ebene genau auf den Gitterknoten legen, nur die Höhe mitteln ([25](25_kontakt.md) § 13) |
| Multigrid-Glätter mit Kontakt | Block-Jacobi divergiert (eine Zeile koppelt 16 Knoten) | l1-Jacobi-Anteil für Kontakt |
| Reibung | reines Fixpunktverfahren schaukelt/kriecht | konsistente Tangente (Tangentialzeilen auf Gleitrichtung drehen) |
| Steife Normalfeder + Reibung | 2er-Zyklus über das Kippmoment der Reibkraft | Normal bei Reibung α = 30 statt 100 |
| „Berührung bis“ bei Hertz-artigen Kontakten | echter kleiner Spalt in Kontaktnähe würde als Berührung gelten | klein wählen (0,001 mm) |
| Sonderzeichen in `print` | Windows-Konsole (cp1252) bricht bei z.B. `→`, `↔`, `σ` ab | in Konsolen-Ausgaben vermeiden; Tests stellen stdout auf UTF-8 |
| Tests mit gemocktem `exec` | Dialog unsichtbar → Fenstergröße 0×0, Display-Umrechnungen falsch | `show()` + `processEvents()` vor Maus-Simulation |
| Qt-Objekt mit Eltern nur ausblenden (UA7) | `removeWidget`/`hide` löscht nicht: Fortschrittsfelder und `QThread(…, self)` blieben als Kinder des Fensters liegen (+6 MB je Rechnung, Voxeldaten je Präzise-Lauf) | nach Gebrauch `deleteLater()`, Fäden `finished.connect(deleteLater)`; Zählung `w.findChildren(QObject)` vor/nach |
| `deleteLater` in Tests (UA7) | `app.processEvents()` allein löscht nichts – erst die Rückkehr in `app.exec()` | in Messungen `QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)` nach `processEvents` |
| Tiefenpuffer offscreen (UA7) | `renderer.GetZ`, `vtkWorldPointPicker` hängen im Offscreen-Betrieb; das 3D-Fenster meldet offscreen die Größe 0×0 | Punkt unter der Maus per `vtkCellPicker`; im Test `render_window.SetSize(...)` wie das Widget |
| Fensterlayout in Tests | Layout setzt sich nach Statusmeldungen → Bildschirmkoordinaten verschoben | vor dem Berechnen von Klickpositionen rendern/`processEvents()` |

## Startprüfung, Fehlerprotokoll, Projektformat (PR9, v5.1.0)

Credo: einfach zu installieren und zu benutzen – das Programm sagt selbst, was fehlt, und wie man es behebt.

**Startprüfung** (`src/startpruefung.py`, Oberfläche `src/ui/systemdialoge.py`). Läuft nach dem Öffnen des Fensters in einem
Hintergrundfaden (Fenster sofort bedienbar); Ergebnis als Zeile in der Statusleiste, bei gesperrtem Modus zusätzlich ein Dialog.
Erneut aufrufbar unter *Einstellungen → Systemprüfung …* (mit Knopf „Erneut prüfen“). Sieben Prüfpunkte, jeder mit Status
(ok | Hinweis | Fehler), Klartext und Abhilfe:

| Punkt | Was | bei Mangel |
|---|---|---|
| Python | Version ≥ 3.10 | Fehler |
| Python-Pakete | PySide6, pyvista, pyvistaqt, build123d, numpy, scipy, vtk, psutil, pyqtgraph (nur Vorhandensein, über `importlib.metadata`) | Fehler, Abhilfe `pip install -r requirements.txt` |
| Grafikkarte (CUDA) | `nvidia-smi` (Name, Treiber, Speicher gesamt/frei), `warp-lang` vorhanden, `wp.is_cuda_available()` | **Schnellmodus gesperrt** (Fehler); wenig freier Speicher (< 2 GB): Hinweis |
| Arbeitsspeicher | frei < 4 GB Hinweis, < 1,5 GB Fehler | Fehler sperrt beide Modi |
| Speicherplatz | freier Platz im Ordner für Zwischendateien (< 2 GB Hinweis) | Hinweis |
| Gmsh | `import gmsh`, Version | **Präzisionsmodus gesperrt** (Hinweis) |
| CalculiX | `finde_ccx()` und `ccx -v` (Version, DLLs lauffähig) | **Präzisionsmodus gesperrt** (Hinweis) |

Ohne NVIDIA-Karte ist der Schnellmodus gesperrt (die Modellprüfung `preflight.py` meldet den Fehler „Keine CUDA-Grafikkarte“
mit dem Zusatz „Schnellmodus gesperrt“ und dem Hinweis auf den Präzisionsmodus); der Präzisionsmodus (CalculiX, CPU) bleibt
nutzbar. Jede Prüfung fängt ihre Ausnahmen selbst – die Startprüfung kann den Start nie verhindern. Dauer auf dem Entwicklungs-PC:
ohne GPU-Teil < 0,3 s, GPU-Teil 3–4 s (Import von warp, läuft im Hintergrund).
Neue Abhängigkeiten: keine (nur `nvidia-smi` und `ccx -v` als eigene Prozesse mit Zeitlimit).

**Fehlerprotokoll** (`src/protokoll.py`). Eine Protokolldatei je Programmlauf `%LOCALAPPDATA%\TensorV\logs\fem_<Datum>_<Zeit>_p<PID>.log`
(5 MB, dann eine Rotationsdatei `.log.1`); die letzten 10 Läufe bleiben, ältere werden beim Start gelöscht. Mitgeschrieben: alle
Ausgaben (stdout/stderr), unbehandelte Ausnahmen im Hauptfaden **und in Nebenfäden** (`threading.excepthook`), nicht auslösbare
Ausnahmen, Qt-Meldungen (Warnung/Kritisch/Fatal), Programmversion und Python-Version im Kopf. **Harte Abstürze** (Zugriffsfehler in
VTK/Qt/CUDA, z. B. der `vtkOBBTree`-Fall in Doku 36 § 6) schreibt `faulthandler` mit dem Python-Stapel aller Fäden in
`…_absturz.txt` (leer = gelöscht beim normalen Ende). Ein sauberes Ende steht als Zeile „=== Programmende ===“; fehlt sie und
läuft der Prozess nicht mehr, fragt das Programm beim nächsten Start einmal nach einem Fehlerbericht (danach „Absturz gemeldet“,
kein erneutes Fragen). *Einstellungen → Fehlerbericht speichern …* packt Systemdaten (Programmversion, Betriebssystem, Python- und
Paketversionen, GPU/Treiber, RAM, Startprüfung) und die Protokolle der letzten 3 Läufe samt Absturzdateien in eine ZIP-Datei auf
den Schreibtisch (frei wählbar). Nicht enthalten: Projekte, CAD, Ergebnisse. Entfernt (`protokoll.bereinigen`): Benutzername,
Benutzerordner (`%USERPROFILE%`, `%LOCALAPPDATA%`), Rechnername, E-Mail-Adressen. Projekt-/Dateinamen können im Text vorkommen;
die `LIESMICH.txt` im Bericht sagt das. `FEM_starten.bat` meldet fehlende `venv` mit Abhilfe und verweist nach einem Fehler auf
Protokollordner und Fehlerbericht.

**Hängerwächter** (`src/haengerwaechter.py`, Anbindung `src/ui/haenger_anzeige.py`; Anwenderwunsch: „wenn er wirklich hängt, soll es auffallen“).
Der Schnellmodus rechnet im Hauptfaden und meldet sich nur über `SolveProgress._pump`; bleibt ein Aufruf hängen, steht auch die
Oberfläche (ein Zeitgeber im Fenster feuert dann nie). Darum prüft ein **eigener Faden** die Zeit seit der letzten Meldung
(`melde()` aus `SolveProgress._pump`, `PraeziseFortschritt.fortschritt`) und die Auslastung von Prozess und Kindprozessen (ccx, Gmsh;
psutil, in % eines Kerns) sowie der GPU (`nvidia-smi`, nur im Schnellmodus). Stufen: ab 25 s steht im Fortschrittsfenster
„Keine Meldung seit m:ss min · Prozessor x %, Grafikkarte y %“ (orange; „… arbeitet aber“ bei hoher Auslastung);
**Stillstand und keine Auslastung** (unter 5 %, drei Messungen im Abstand 5 s) **seit 120 s: hängt vermutlich** – Eintrag im
Protokoll mit dem Python-Stapel aller Fäden (zeigt, wo der Hauptfaden steht), Taskleiste blinkt (`FlashWindowEx`), Warnfenster
(Win32-`MessageBox` im Wächterfaden, deshalb auch bei blockiertem Hauptfaden sichtbar) mit Abhilfe (warten, Task-Manager,
Sicherung, Fehlerbericht). Hohe Auslastung ohne Meldung ist kein Hänger (große Netze, Kontaktmatrix): Protokoll + Blinken nach
10 min, Warnfenster erst nach 30 min. Hohe GPU-Last bei leerer CPU gilt nicht als Hänger; ist die Auslastung nicht messbar,
gibt es nur die Anzeige. Jede Warnung erscheint je Stillstand einmal; eine neue Meldung steht als „Meldungen kommen wieder“ im
Protokoll. Der Wächter hört mit `finish()`/`beenden()`/Schließen auf. Grenzwerte als Modulkonstanten (`ANZEIGE_S`, `LEERLAUF_S`,
`BELEGT_HINWEIS_S`, `BELEGT_DIALOG_S`). Nicht erfasst: ein Hänger, bei dem die Rechnung weiter Meldungen schickt, aber nicht
vorankommt (Zähler steht, z. B. Residuum ohne Fortschritt) – dafür gibt es das Zeitlimit der Läufer, nicht der Oberfläche.

**Projektformat** (`src/projektformat.py`, `src/version.py`, `fenster/projekt_io.py`). Jede Projektdatei trägt
`"projekt_format"` (Ganzzahl, jetzt **2**) und `"programm_version"` (Text). Format 1 = Projekt ohne den Schlüssel (alle Stände bis
v5.0). Beim Laden stellt `migriere()` im Speicher auf das aktuelle Format um (heute: E-Modul GPa → MPa bei Projekten ohne
`material_units: "MPa"`, vorher in der Ladefunktion; alles andere ergänzt die Ladefunktion wie bisher – Kennung `art`, `units`,
`grid_frame`, `contacts`), die Datei auf der Platte bleibt unverändert. Beim Speichern über ein Projekt älteren Formats entsteht
die Sicherungskopie `<Datei>.format<N>.bak` (die älteste Fassung bleibt, wird nie überschrieben). Ein Projekt mit **höherer**
Nummer lädt diese Version nicht (`ProjektZuNeu`: Meldung mit Format, Programmversion der Datei und Abhilfe „Programm
aktualisieren“) – sonst gingen Einstellungen still verloren. **Regel für spätere Änderungen:** `FORMAT_AKTUELL` nur erhöhen,
wenn sich die Struktur so ändert, dass eine ältere Version das Projekt falsch läse; dann einen Schritt in `_SCHRITTE`
ergänzen und `tests/test_startpruefung.py` (Migration über alle Projekte in `tests/` und `validation/cases/`) laufen lassen.
`PROGRAMM_VERSION` in `src/version.py` bei jedem Upload mit der Branch-Nummer mitziehen.

## Leistungsrichtwerte (RTX 3070 Laptop, 8 GB)

| Vorgang | Wert |
|---|---|
| Lösen 2,5 Mio. / 5 Mio. Voxel | ~12 s / ~40 s |
| GPU-Speicher | ~1 KB/Voxel + 600 MB |
| CAD-Ergebnisfläche aufbauen | 1–2,5 s (0,5–3 Mio. Dreiecke) |
| Schnittansicht beim Loslassen | 0,2–0,9 s |
| Flächenabgleich Modell-Austausch | ~20 ms (kleine Teile) |
| Geometrie anpassen (eine Operation) | < 0,1 s (einfache Teile); ~2,2 s am Referenzhalterung-Teil (481 Flächen) inkl. Aktualisierung; Geometrieprozess startet beim Öffnen des Fensters |
| Geometrie anpassen: Übernehmen | ~0,6 s (Referenzhalterung) |
| Variante speichern (Format 2) | kleine Modelle < 1 s; Referenzhalterung ~14 s, 7,4 MB + 1,6 MB Geometrie (einmal) + Modell |
| Hinweise zum Ergebnis | 0,1–0,3 s kleine Modelle; Referenzhalterung ~0,4 s (Kantenanalyse beim ersten Mal 0,09 s) |
| Variante laden (Format 2) | kleine Modelle < 1 s; Referenzhalterung ~12 s (Fläche wird wie in der Hauptansicht aufgebaut) |
| Kontaktgeometrie | ~0,1–5 s (2 000–20 000 Punkte) |
| Kontaktiteration | reibungsfrei 2–25, Reibung 5–40 Iterationen (je eine PCG-Lösung mit Warmstart) |
| Hertz-Fall K4 (0,94 Mio. Voxel) | ~50 s |
