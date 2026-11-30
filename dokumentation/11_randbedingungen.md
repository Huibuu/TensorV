# 11 – Randbedingungen (Datenmodell, GUI, Umsetzung im Solver)

[← Hauptdokument](00_INDEX.md)

## Datenmodell (`MainWindow.bcs`, Liste von Dicts)

Angelegt ausschließlich in `MainWindow._apply_bc_to_selection(...)` (main.py ~1692):

| Schlüssel | Typ | Inhalt |
|---|---|---|
| `type` | str | `"support"`, `"force"`, `"displacement"` (und temporär `"gravity"`, nur während `_run_solve`) |
| `art` | `Art` (str-Enum) | **feste Kennung** (ab v4.3.0, Paket A1/M1, s. Abschnitt „Kennungen“); wird beim Anlegen aus Typ und Text abgeleitet und mit dem Projekt gespeichert. **Ab A2 fragen Solver und Auswertungen nur die Kennung ab** |
| `subtype` | str | **exakter Text aus der Auswahlliste** (Anzeige und Altfeld; ab A2 wertet ihn der Solver nicht mehr aus, nur noch `art`) |
| `value` | float \| list[3] \| `""` | Betrag oder Vektor; Lager: `""` bzw. `0` |
| `display` | str | Anzeigetext (`bc_display_text`) |
| `torque_center` | list[3] | Schwerpunkt der Flächen beim Anlegen (nur Anzeige des Drehmoment-Pfeils; der Solver berechnet den Bezugspunkt neu) |
| `faces` | list[build123d Face] | B-Rep-Flächen |
| `face_entries` | list[dict] | je Fläche `{"face", "mesh" (pv.PolyData), "hash" (face_hash), "part_idx"}` – Grundlage für Bearbeiten, Speichern, Modell-Austausch |
| `hashes` | list[str] | `face_hash` je Fläche (wird gespeichert) |
| `face_mesh` | pv.PolyData | alle Flächen zu einem Netz vereinigt – **das benutzt der Solver** für die Knotensuche |
| `key` | str | Actor-Schlüssel `bc_<laufende Nr>_<hash der 1. Fläche>`; verbindet BC, Baumeintrag und Actors |
| `part_idx` | int | Bauteil der ersten Fläche (für Schraubenvorspannung) |

**Baugruppen (ab v2.6.0):** der Solver sucht die Knoten einer Randbedingung nur im Bauteil ihrer Flächen
(`face_entries[].part_idx`, `WarpSolver._bc_parts`). An Kontaktflächen liegen Knoten mehrerer Bauteile übereinander –
sonst würde z.B. ein Lager auch das Nachbarbauteil festhalten. Die Schraubenvorspannung wirkt auf die Voxel des
Schraubenbauteils (`part_id`, ab v3.10.0 einschließlich der Randvoxel, Last nur über deren Materialanteil). Bauteile ohne eigene Lagerung bekommen schwache
Stabilisierungsfedern ([25](25_kontakt.md#4-lösung-kontaktschleife-warpsolversolve)).

Schwerkraft ist **keine** gespeicherte BC: `_run_solve` hängt `{"type": "gravity", "value": [gx, gy, gz], "key": "global_gravity"}`
nur für die Dauer der Rechnung an `self.bcs` an.

## Kennungen (ab v4.3.0, Paket A1)

Bisher hing die Physik am deutschen Menütext: der Solver fragt Teilstrings ab, die erste passende `elif`-Zeile gilt, und
ein umbenannter Menütext änderte die Rechnung. Ab v4.3.0 trägt jede Randbedingung eine feste Kennung `bc["art"]`
(`src/bc_arten.py`, `Art`, str-basiert, deutsche Werte). **Stand A1:** die Kennung wird gesetzt und gespeichert (Referenzwerte
`validation/referenz_bc_arten.json`, [33](33_entscheidungen_messwerte.md) „A1“). **Stand A2:** Solver und alle Auswertungen fragen nur
noch die Kennung ab (`bc["art"]`, ohne Kennung – Aufrufe ohne Oberfläche, Tests – über `art_von_bc` aus dem Text); ein
umbenannter Menü- oder Anzeigetext ändert die Rechnung nicht mehr (Prüfung `test_bc_arten` Abschnitt 8). Einzige beabsichtigte
Änderung der Rechnung: „Scharnier/Pinned“ rechnet wie Fest (Fund A1, s. u.; [33](33_entscheidungen_messwerte.md) „A2“).

**Funktionen** (`src/bc_arten.py`): `art_aus_text(typ, untertyp, load_point=None, load_edge=None)` bildet die Abfrage-
reihenfolge des Solvers nach (unbekannter Text → `BCArtFehler` mit dem Text, nie ein stiller Standardwert); `art_von_bc(bc)`
(Kennung, sonst aus dem Text); `typ_von_art(art)`; `anzeige_text(art)` (Auswahltext aus der Tabelle `TEXTE`, Einheit über
`units.py`); Mengen `LAGERARTEN`, `LASTARTEN`, `VERSCHIEBUNGSARTEN`, `LAGER_FEST` (Fest, Scharnier), `LAGER_GELENK`.

**Setzen:** zentral in `MainWindow._apply_bc_to_selection` (alle Wege laufen dort durch: Lager-/Lastdialog, Bearbeiten,
Laden, Lastfall-/Bewegungs-Kopien, Python-Schnittstelle); die Schwerkraft-Einträge in `_run_solve` & Co. tragen
`Art.SCHWERKRAFT`. **Speichern:** `"art": "<wert>"` zusätzlich zu `subtype`, `display` und allen bisherigen Feldern –
Projekte bleiben mit älteren Ständen lesbar. **Laden:** fehlt `"art"` (Altprojekt) → aus dem Text; steht eine Kennung im
Projekt, die dem Text widerspricht oder unbekannt ist → Meldung „Randbedingungen unvollständig“, die Kennung wird aus dem
Text gebildet (in A1 gilt der Text); ein Text ohne Kennung → Meldung, die Randbedingung wird **nicht** still übernommen.

**Tabelle Text → Kennung**, in der Reihenfolge, in der `WarpSolver.solve` heute abfragt (erste passende Zeile gilt; „Teilstring“ =
`teil in bc["subtype"]`):

| Typ | Reihenfolge | Teilstring im Text | Kennung | Menütext (Schlüssel, `FORCE_TYPES`/`SUPPORT_TYPES`) | Solver heute |
|---|---|---|---|---|---|
| support | 0 | `Pinned` | `scharnier` | `Scharnier/Pinned (wirkt wie Fest – kein Gelenk)`; früher `… (XYZ gesperrt, Rot frei)` | **Ausnahme**, s. u. |
| support | 1 | `gebettet` | `elastisch` | `Elastisch gebettet (Bettung N/mm³)` | nur Federn, keine Sperrung (`bedding`) |
| support | 2 | `Fernpunkt` | `fernpunkt` | `Fernpunkt (Verschiebung/Drehung je Richtung wählbar)` | `_fernpunkt_setup` (RP1), je Richtung `rp_gesperrt`/`rp_wert` |
| support | 3 | `Gelenk` + `Achse` | `gelenk_achse` | `Gelenk Achse (Translation gesperrt, Drehung um Achse frei)` | `_hinge_setup`, Drehung um `hinge_axis` frei |
| support | 4 | `Gelenk` | `gelenk_punkt` | `Gelenk Punkt (Translation gesperrt, Drehung frei)` | `_hinge_setup`, alle Drehungen frei |
| support | 5 | `Fest` | `fest` | `Fest (XYZ gesperrt)` | `C += I` (Solver: `Fest` oder `Pinned`) |
| support | 6 | `Zylind` | `zylinder` | `Zylindrisch (radial/tangential/axial)` | `cyl_lock`, `_cylinder_dirs` |
| support | 7 | `Gleitend` | `gleitend` | `Gleitend/Symmetrie (nur Normal gesperrt)` | Solver: **jeder andere Text** gilt als gleitend |
| force | 0 | `Fernpunkt-Last` | `fernpunkt_last` | `Fernpunkt-Last Vektor X,Y,Z (N)` (ab v5.3.44 LG1; im Menü ab v5.3.45 LG2) | `rechenart`: `rp_kopplung` fehlt/starr → Zweig Starre Kopplung, „nachgiebig“ → Zweig Remote-Kraft (Rapid und Exact) |
| force | 1 | `Starre Kopplung` | `starre_kopplung` | `Starre Kopplung Vektor X,Y,Z (N)` | RBE2, `rigid_couple` |
| force | 2 | `Schraubenvorspannung` | `schraube` | `Schraubenvorspannung (N)` | eigener Ablauf |
| force | 3 | Schlüssel `load_point` / `load_edge` (Solver), sonst `Punktlast` / `Kantenlast` | `punktlast` / `kantenlast` | `Punktlast Vektor X,Y,Z (N)` / `Kantenlast …` | Umkreis `LOAD_SPREAD_VOXELS`; **vor** „Remote“ |
| force | 4 | `Remote` | `fernlast` | `Remote-Kraft Vektor X,Y,Z (N)` | RBE3-artig |
| force | 5 | `Lagerlast` | `lagerlast` | `Lagerlast Vektor X,Y,Z (N)` | p₀ cos θ |
| force | 6 | `Drehmoment` | `moment` | `Drehmoment Vektor (Nm)` | Flächenlast α × (x − c) |
| force | 7 | `Druck` | `druck` | `Druck (MPa)` | eben / gekrümmt je Geometrie |
| force | 8 | `Normal` | `kraft_normal` | `Kraft Normal (N)` | eben / gekrümmt je Geometrie |
| force | 9 | `Kraft Vektor` | `kraft_vektor` | `Kraft Vektor X,Y,Z (N)` | Solver: sonst-Zweig, Liste → Vektor, Zahl → Normale |
| displacement | 1 | `Verschiebungsfeld` | `verschiebungsfeld` | (nur intern: Submodell-Schnittrand, `u_field`) | `u_field(x)` je Knoten |
| displacement | 2 | `Normal` | `verschiebung_normal` | `Verschiebung Normal (mm)` | `C += n nᵀ` |
| displacement | 3 | `Vektor` | `verschiebung_vektor` | `Verschiebung Vektor (mm)` | `C += I`, freie Komponenten |
| gravity | – | (kein Text) | `schwerkraft` | – | Lumped Mass |
| thermal | 1 | `Temperatur auf` | `temp_flaeche` | `Temperatur auf Fläche (°C)` | TM1: nur Eingabe; die Mechanik sieht sie nie (Wärmerechnung TM2/TR1) |
| thermal | 2 | `Konvektion` | `konvektion` | `Konvektion (h, Umgebungstemperatur)` | wie oben; Wert h, zusätzlich `bc["t_umgebung"]` (°C) |
| thermal | 3 | `Heizleistung` | `waermestrom` | `Heizleistung auf Fläche (W)` | wie oben; Leistung gleichmäßig auf die Fläche verteilt |
| thermal | 4 | `Wärmestromdichte` | `waermestromdichte` | `Wärmestromdichte (W/m²)` | wie oben |
| thermal | 5 | `Strahlung` | `strahlung` | `Strahlung (Emissionsgrad, Umgebungstemperatur)` | TM6: Wert = Emissionsgrad ε (0 < ε ≤ 1, dimensionslos, Größenart `Eps`), zusätzlich `bc["t_umgebung"]` (°C); Wärmerechnung Exact `*RADIATE`, Rapid linearisierter Leitwert |

**Wärme-Randbedingungen (TM1, v5.3.25, Doku 60 § 4.2):** Typ `thermal` (Flächen, wie Lasten). Werte intern im mW-System
(`units.py`, Größenarten `Tc`, `H`, `P`, `Q`: 80 °C → 80, 10 W/(m²·K) → 0,01, 25 W → 25 000, 1000 W/m² → 1),
Anzeige und Eingabe in °C, W/(m²·K), W, W/m². `Konvektion` trägt `t_umgebung` (°C, in `EXTRA_BC_KEYS`). Lastfalltabelle
und Lastschritte wie bei Lasten (0 = aus; bei Konvektion gilt der Wert h je Lastfall). `_bcs_for_load_case`, `_mechanik_bcs()`
und der Exact-Auftrag (`_praezise_daten`) lassen sie aus; die Wärmerechnung holt `_waerme_bcs_fuer_lastfall(k)`.
Eingabe und Anzeige: `src/fenster/waerme.py` (`WaermeMixin`).

Die Zeilen „eben / gekrümmt“ und „Liste / Zahl“ sind keine Arten, sondern Entscheidungen nach Geometrie bzw. Wertform; sie
bleiben im Solver.

**Fund A1 – „Scharnier/Pinned“ im Solver:** der seit v4.1.16 angezeigte Text `Scharnier/Pinned (wirkt wie Fest – kein
Gelenk)` enthält das Wort „Gelenk“. Die Gelenk-Abfrage steht im Solver **vor** Fest/Pinned; der Text würde dort als
Gelenk Punkt behandelt statt – wie in Doku und Tooltip zugesagt – wie Fest (die Validierung und `test_gelenk` prüfen nur den
früheren Text mit „Rot frei“, der kein „Gelenk“ enthält). Die Kennung folgt der Zusage (`scharnier`, Zeile 0), nicht der
Reihenfolge; Messung [33](33_entscheidungen_messwerte.md) „A1“. **Behoben in A2:** der Solver fragt `art in LAGER_FEST` bzw.
`art in LAGER_GELENK` ab – „Scharnier/Pinned“ rechnet wie Fest (Balken: Mitte 0,24292 mm wie Fest statt 0,48183 mm, Prüfung
`test_bc_arten` „Scharnier = Fest“). Projekte, die den Eintrag seit v4.2.12 verwenden, rechnen damit anders als vorher (jetzt
so, wie Tooltip und Doku es zusagen). Dieselbe Falle beim Teilstring „Normal“ entfällt mit der Kennung.

**Umgestellte Stellen (A2):** jede Abfrage einer Lastart läuft über `bc["art"]` und die Mengen aus `bc_arten.py`:
* `solver.py`: `WarpSolver._art(bc)` (Kennung, sonst `art_von_bc`; Kennung passt nicht zum Typ → `ValueError`). Hauptschleife der
  Randbedingungen (Bettung, Gelenk, Fest/Scharnier, Zylinder, Gleitend; Starre Kopplung, Schraube, Punkt-/Kantenlast, Remote,
  Lagerlast, Drehmoment, Druck eben/gekrümmt, Kraft Normal gekrümmt, sonst Vektor bzw. Normale nach Wertform), Gelenk-Achse
  (`_hinge_setup`), Zylinderlager (`_is_cylindrical`), Lagerreaktionen und Lagerspannungen (`LAGER_FEST`), Druckflächen der Cut-Cells.
  **Punkt-/Kantenlast** jetzt über die Art (vorher: „`load_point`/`load_edge` gesetzt“, die Oberfläche setzt beide nur bei diesen
  Arten); fehlt die Laststelle → `ValueError` statt stiller Verteilung über die ganze Fläche. Verschiebungen entscheiden wie bisher
  nach der Wertform (Feld / Liste / Zahl).
* `topopt.check_supported` (Schraube, Verschiebungen, „Fläche darf schrumpfen“ bei Kopplung/Gelenk/Drehmoment/Punkt/Kante;
  Scharnier fällt nicht mehr unter „Gelenk“; unbekannter Text → Meldung), `submodel.py` (übertragbar: Lager, Verschiebungen,
  `SUBMODELL_LASTEN` = Druck, Kraft Normal, Kraft Vektor – dieselbe Menge wie die früheren Teilstrings; der Schnittrand trägt
  `Art.VERSCHIEBUNGSFELD`), `result_warnings.py` (Lagerrand: `LAGER_FEST`/`LAGER_GELENK`/Gleitend/Zylinder; kleine Lastfläche ohne
  Schraube; Punkt-/Kantenlast-Hinweis), `preflight.py` (Gleitend), `main.py` (`bc_display_text(…, art)`, `bc_art`, Pfeil Drehmoment
  bzw. Vektor, `_bewegung_auf_bc` mit `_BEWEGUNG_VEKTOR`, Drehmoment-Bezugspunkt beim Modell-Austausch, `_moment_axes`).
* Ohne Lastart-Abfrage (nur Anzeige von `display`/`subtype`): `ui/result_fields.py`, `measure.py`, `stl_import.py`,
  `geometry_edit_dialog.py`, `model_swap_dialog.py`, `fem_api.py`; `geometry/grid_frame.py` dreht Werte nach ihrer Form.
  Text → Kennung nur noch in `bc_arten.art_aus_text` (Anlegen, Laden, Aufrufe ohne Kennung). `tests/gui_like.py` setzt keine
  Kennung (der Solver leitet sie wie bei Aufrufen ohne Oberfläche aus dem Text ab).

Test: `tests/test_bc_arten.py` (jede Auswahl der Oberfläche → genau eine Kennung, alle Projektdateien, Rundlauf).

**Migration und Fernpunkt-Last (ab v5.3.44, Paket LG1):** `bc_arten.migriere(bc)` liefert die neue Form
(Kopie; andere Arten unverändert): Gelenk Punkt → Fernpunkt (u gesperrt, Drehungen frei, starr); Gelenk Achse → Fernpunkt
mit Richtung 1 = Achse (`rp_achsen` aus hinge_axis, sonst `rp_achse_aus = "zylinder"`), nur Drehung 1 frei; Starre
Kopplung → Fernpunkt-Last starr; Remote-Kraft → Fernpunkt-Last nachgiebig (`rp_kopplung`); Scharnier → Fest. Werte, Punkt,
Lastfälle, Lastschritte, Schlüssel bleiben. Rapid und Exact rechnen Gelenke schon über die migrierte Form; die Projekte
behalten ihre Kennung (alte Kennungen bleiben lesbar); das Umstellen beim Laden und die Menüs (Lager 5 statt 7, Kraftmenü
mit „Fernpunkt-Last“ statt Starre Kopplung/Remote-Kraft) sind seit v5.3.45 (LG2) umgesetzt, siehe „Menüs ab v5.3.45“ unten. `rechenart(bc)`: Fernpunkt-Last → Zweig der
Starren Kopplung bzw. Remote-Kraft (keine neue Mathematik). Neue Zusatzschlüssel `rp_achsen`, `rp_achse_aus` in
`EXTRA_BC_KEYS`. Zylinder-Erkennung beider Modi: eine Grenze `ZYLINDER_STREUUNG_MAX` = 5 % mit demselben Maß
(`zylinder_abweichung`: größerer Wert aus Radiusstreuung = Standardabweichung/mittlerer Radius und Normalenabweichung
1 − mittleres |n·e_r|; bis v5.3.43 Rapid nur Radiusstreuung > 5 %, Exact (max − min)/r > 1 %). Die Normalen machen den
Unterschied bei getrennten Bohrungen auf einem Kreis: Prüfbaugruppe, „Gelenk Achse“ ohne Achse auf vier Schraubenlöchern r = 2,5 mm
 – Radius 145 mm, Streuung nur 1,2 % (Rapid rechnete bis v5.3.43 damit ein Gelenk um die Plattenmitte), mit
Normalen 36 % → beide Modi Abbruch „Achse angeben“. Test: `tests/test_lg1.py`.

## Auswahllisten (Subtypen)

Kraft-Dialog (`on_apply_force`, Index → Typ):

| Idx | Text (= `subtype`) | `type` | Wert |
|---|---|---|---|
| 0 | `Kraft Normal (N)` | force | float; **positiv drückt in das Bauteil**, negativ zieht |
| 1 | `Kraft Vektor X,Y,Z (N)` | force | [Fx, Fy, Fz] |
| 2 | `Druck (MPa)` | force | float (positiv = Druck auf die Fläche) |
| 3 | `Drehmoment Vektor (Nm)` | force | [Mx, My, Mz] in Nm |
| 4 | `Verschiebung Normal (mm)` | displacement | float; positiv = in das Bauteil hinein |
| 5 | `Verschiebung Vektor (mm)` | displacement | [ux, uy, uz] |
| 6 | `Schraubenvorspannung (N)` | force | Sollkraft in der Schraube |
| 7 | `Lagerlast Vektor X,Y,Z (N)` | force | Bolzenlast, siehe unten |
| 8 | `Fernpunkt-Last Vektor X,Y,Z (N)` | force | **ab v5.3.45 (LG2)** statt Remote-Kraft/Starre Kopplung: Kraft [Fx, Fy, Fz] und Moment `remote_moment` an `remote_point`, Anbindung `rp_kopplung` (fehlt = starr, „nachgiebig“) |
| 9 | `Punktlast Vektor X,Y,Z (N)` | force | am Klickpunkt (`load_point`) |
| 10 | `Kantenlast Vektor X,Y,Z (N)` | force | an der Kante (`load_edge`) |
| 11 | `Kraft Betrag + Richtung (N)` | force | **Eingabehilfe (VK1, v5.3.40):** Betrag und Richtung (Punkt A → B, gerade Kante, x/y/z) → [Fx, Fy, Fz]; gespeichert wird `Kraft Vektor X,Y,Z (N)` (Index 1) mit `bc["kraft_richtung"]` = {modus, betrag, richtung, a, b …} als Herkunft; Rechnung wie jede Vektorkraft (`src/lastrichtung.py`, `src/fenster/richtung_widget.py`) |

Lager-Dialog (`on_apply_support`, `SUPPORT_TYPES`, ab v4.3.0/A2; seit v5.3.45/LG2 fünf Einträge): 0 `Fest (XYZ gesperrt)`,
1 `Gleitend/Symmetrie (nur Normal gesperrt)`, 2 `Zylindrisch (radial/tangential/axial)` (`SUPPORT_CYL_IDX`), 3 `Elastisch
gebettet (Bettung N/mm³)` (`SUPPORT_BED_IDX`), 4 `Fernpunkt (Verschiebung/Drehung je Richtung wählbar)` (`SUPPORT_FERNPUNKT_IDX`,
im Menü „Fernpunkt / Gelenk“; Gelenk Punkt/Achse sind keine eigenen Einträge mehr, siehe „Menüs ab v5.3.45“ und „Gelenk“ unten).
Die Index-Konstanten werden aus der Liste bestimmt (`SUPPORT_TYPES.index`).

**„Scharnier/Pinned“ entfällt (A2, Entscheid):** der Eintrag `Scharnier/Pinned (wirkt wie Fest – kein
haben keine Drehfreiheitsgrade, damit ist auch die Drehung gehalten, das Verhalten ist das von „Fest“. Als eigener Eintrag
brachte er nichts und verleitete zur Annahme eines Gelenks. Alte Projekte: beide früheren Texte (Kennung `scharnier`) werden in
`_apply_bc_to_selection` als `Fest (XYZ gesperrt)` mit Kennung `fest` angelegt (gleiche Rechnung), beim Laden erscheint ein
Hinweis „Lager „Scharnier/Pinned“ als „Fest“ geladen“ mit der Anzahl; beim nächsten Speichern steht dort „Fest“. Das
Bearbeiten-Formular ordnet beide Texte „Fest“ zu (`SUPPORT_LEGACY_SUBTYPES`, kein „(unbekannt)“). `Art.SCHARNIER` bleibt in
`bc_arten.py` nur zum Einlesen (Solver: `LAGER_FEST`). Für ein Gelenk: Fernpunkt / Gelenk (Vorlage Kugelgelenk bzw. Scharnier um Achse).

Ab v3.10.0 im Solver (Oberfläche siehe [34](34_ui.md)):

| `subtype` enthält | Art | Schlüssel | Umsetzung |
|---|---|---|---|
| `Zylindrisch` | Lager (Roadmap I4.2) | `cyl_lock`: Teilmenge von `radial`, `tangential`, `axial` (Standard radial + axial: Welle dreht frei); optional `axis_point`, `axis_dir` | Achse aus der Fläche (`_cylinder_axis`: Richtung = kleinster Eigenvektor von Σ a n nᵀ, Punkt aus (Σ a Q) x = Σ a Q c mit Q = 1 − a aᵀ − n nᵀ; Streuung des Radius > 5 % → Warnung „kein Zylinder“); je Knoten Richtungen e_r, e_θ = a × e_r, a; exakte Sperrung `constr_C += e eᵀ`, im Hybrid-Lager dieselben Richtungen je Federpunkt (`_support_rows(dirs_fn=…)`) |
| `Lagerlast` | Last (I4.3) | `value` = Kraftvektor [Fx, Fy, Fz] (N) | Bolzen im Loch / Welle im Lager: p(θ) = p₀ cos θ auf der belasteten Hälfte, cos θ = (−n)·F̂ ≥ 0, Richtung −n (in das Material); p₀ = \|F\| / Σ a cos²θ → Resultierende exakt F; Anteil entlang der Achse gleichmäßig (Hinweis) |
| `Remote` | Last (I4.5, RBE3-artig) | `value` = F (N), `remote_point` = [x, y, z], optional `remote_moment` = M (Nm) | statisch gleichwertig auf die Fläche: t(x) = F/A + α × (x − c), α = I⁻¹ M_c, M_c = M + (X_r − c) × F, I = Σ a (\|r\|² 1 − r rᵀ) → Resultierende und Moment exakt; ohne Versteifung der Fläche |

| `Punktlast` / `Kantenlast` | Last (ab v3.11.0, I4.1) | `value` = F (N); `load_point` = Klickpunkt bzw. `load_edge` = Punkte der Kante der ersten gewählten Fläche, die dem Klickpunkt am nächsten liegt | gleichmäßig F/A auf die Flächenstücke im Umkreis `LOAD_SPREAD_VOXELS` = 2,5 Voxel um Punkt bzw. Kante (Kante dicht abgetastet, ≤ h/4); Resultierende exakt; Hinweis `lastverteilung` ([32](32_warnungen.md)). Test: Platte 60 × 60 × 10, belastete Fläche 19,34 mm² (π R² = 19,63) bzw. 147,7 mm² (L·R = 150) |
| `Starre Kopplung` | Last (ab v3.11.0, RBE2) | `value` = F (N), `remote_point` = Referenzpunkt, `remote_moment` = M (Nm) | Knoten der Fläche bewegen sich starr: u = U + Θ × (x − X_r). Gesperrt; nach der Lösung mit festgehaltener Fläche sechs Lösungen mit je einer Einheits-Starrkörperbewegung (3 Verschiebungen, 3 Drehungen um X_r), aus den Lagerkräften K u − f ein 6×6-System: übertragene Kraft und Moment = F, M (`rigid_couple`, wie die Schraubenvorspannung). Ausgabe `rigid_couplings` (U, Θ). Test: Kragbalken, Endfläche starr (Abweichung von der Starrkörperbewegung 6·10⁻¹⁷ mm), übertragen F = 100 N und M = 0, Biegespannung 59,99 MPa. Kosten: 6 zusätzliche PCG-Läufe je Kopplung (Kragbalken 29 statt 5 Iterationen) |
| `Gelenk Punkt` / `Gelenk Achse` | Lager (ab v4.2.12, G4/H5) | `hinge_point` = Referenzpunkt X_r [x, y, z] (leer: Flächenschwerpunkt, bei „Achse“ der Achspunkt der zylindrischen Fläche), nur „Achse“: `hinge_axis` = Drehachse (leer: Achse der zylindrischen Fläche, `_cylinder_axis`) | **Echtes Gelenk**: die Knoten der Fläche bewegen sich starr (RBE2, wie die starre Kopplung), die Translation von X_r ist gesperrt (U = 0), die Drehung frei. „Punkt“: alle drei Drehungen um X_r frei; „Achse“: nur die Drehung um `hinge_axis` frei, die beiden anderen gesperrt (Scharnier, Bolzen). „Frei“ heißt: die Kopplung überträgt in den freien Drehrichtungen kein Moment. Umsetzung `WarpSolver._hinge_setup` + `rigid_couple`: Knoten gesperrt (`constr_C += 1`), je freier Drehung ein PCG-Lauf mit der Einheits-Starrkörperdrehung (Punkt 3, Achse 1), 3×3- bzw. 1×1-System „Moment um X_r in der freien Richtung = 0“; die Kraft ergibt sich als Reaktion. Ausgabe: `rigid_couplings` (U = 0, θ) und `support_reactions` (Kraft, Moment um X_r, Moment ≈ 0 in den freien Richtungen). Fläche selbst bleibt starr (Querdehnung dort behindert, siehe Grenzen). Funktioniert mit dem Lastfall-Zwischenspeicher (`sup_rec["rigid"]`) |
| `displacement` mit `u_field` | Verschiebungsfeld (ab v3.11.0, nur intern) | Funktion Knotenlage → Verschiebung | Submodell-Schnittrand ([38](38_submodell.md)): `constr_C += 1`, `constr_b += u(x)` je Knoten |

Messungen und Tests: [33](33_entscheidungen_messwerte.md), `tests/test_solver_physics.py`.

### Gelenk (ab v4.2.12, Paket G4 / Bedienung seit v5.3.45 über Fernpunkt / Gelenk)
* **Bedienung (bis v5.3.44):** Lager-Dialog → Typ „Gelenk Punkt (Translation gesperrt, Drehung frei)“ bzw. „Gelenk Achse (Translation gesperrt,
  Drehung um Achse frei)“; **seit v5.3.45 (LG2)** gibt es diese Einträge nicht mehr: ein Gelenk ist ein Fernpunkt mit der Vorlage „Kugelgelenk“
  bzw. „Scharnier um Achse“, alte Projekte laden als Fernpunkt (siehe „Menüs ab v5.3.45“). Das frühere Feld „Gelenk“ (`_hinge_widget`, entfernt) nahm Punkt und – bei Achse – Achsrichtung auf;
  leer ist automatisch (Flächenschwerpunkt, Achse der Bohrung/Welle). Beides wird mit dem Projekt gespeichert (`EXTRA_BC_KEYS`
  `hinge_point`, `hinge_axis`) und bei ausgerichtetem Gitter wie `remote_point` umgerechnet (`grid_frame._BC_PUNKTE/_RICHTUNGEN`).
* **Wahl der Variante (Messung, [33](33_entscheidungen_messwerte.md) Paket G4):** starre Kopplung (RBE2) gegen verteilende Kopplung
  (RBE3-artig, unbekannte Kraft als Remote-Last, Bedingung „mittlere Verschiebung der Fläche = 0“). Am Balken mit Gelenk sind
  Durchbiegung (Unterschied < 0,01 %), Gelenkkraft (749,86 gegen 749,82 N) und Biegespannung gleich; die Vergleichsspannung
  unmittelbar an der Gelenkfläche weicht bis 15 % ab (RBE2 Spitze 18,4 gegen 21,2 MPa bei 1,5 mm Abstand), ab 6 mm (0,6 Höhen)
  gleich. **RBE2 gewählt:** gleiche Rechenkosten, baut auf dem vorhandenen `rigid_couple` auf, und – entscheidend – die Fläche ist
  gesperrt, das System also auch dann lösbar, wenn das Gelenk das einzige Lager an einer Seite ist (zwei Gelenke an einem Balken).
  Die RBE3-Variante braucht ein ohne Gelenk lösbares Restsystem.
* **Grenzen:** (1) Die Gelenkfläche ist starr: Querdehnung und Wölbung der Fläche sind behindert (Spannungsspitze am Flächenrand
  bis ca. 15 % über der verteilenden Variante, nur innerhalb ≈ 0,5 Höhen). Für eine nachgiebige Lagerung „Elastisch gebettet“
  oder Zylinderlager verwenden. (2) Das Gelenk sperrt die Translation im Referenzpunkt und überträgt dafür Kraft in alle
  Richtungen (Kugelgelenk, kein Lager mit Gleitfreiheit). (3) Wie bei „Starre Kopplung“ gehören die Knoten bis 0,6 Voxel an der
  Fläche zur starren Platte; keine Lagerreaktions-Spannungskorrektur an der Fläche (die gilt nur für „Fest“). (4) Mit
  Schraubenvorspannung zusammen halten die Vorspannlösungen die Gelenkfläche fest (Näherung, wie bei der starren Kopplung).
* **Tests:** Validierungsfall `H9_Balken_Gelenk` (eingespannt – Gelenk, Gleichstreckenlast, Balkentheorie ±5 %, Gelenkmoment 0)
  und `tests/test_gelenk.py` (Achse y = Punktgelenk, Achse z = beidseitig eingespannt, Achse aus der Bohrung, Zwischenspeicher,
  Altprojekt Pinned = Fest, zwei Gelenke).

### Menüs ab v5.3.45 (Paket LG2)
* **Lagermenü 5 Einträge:** Fest · Gleitend/Symmetrie · Zylindrisch · Elastisch gebettet · **Fernpunkt / Gelenk**. **Kraftmenü 12:**
  Kraft senkrecht · Kraft Vektor · Druck · Drehmoment · Verschiebung senkrecht · Verschiebung Vektor · Schraubenvorspannung ·
  Lagerlast · **Fernpunkt-Last** · Punktlast · Kantenlast · Kraft Betrag + Richtung. Zusammen 17 statt 20 Einträge; „Gelenk Punkt“,
  „Gelenk Achse“, „Remote-Kraft“, „Starre Kopplung“ sind keine Menüeinträge mehr, keine Lagerung und keine Last ist auf zwei Wegen anlegbar.
  **Entscheid:** „Verschiebung senkrecht/Vektor“ bleiben im Kraftmenü (wirken wie ein Lager, werden aber je Lastfall/Lastschritt
  geändert). Indizes: `FORCE_TYPES` 0–10 wie bisher (8 = Fernpunkt-Last statt Remote-Kraft, `FORCE_FERNLAST_IDX`), „Betrag + Richtung“
  jetzt 11 (`FORCE_RICHTUNG_IDX`); `FORCE_ART` 12 Einträge. Die Schlüsseltexte (Projektdatei, Kennung) bleiben die langen Texte; die Menüs
  zeigen die kurzen Namen aus `bc_arten.ANZEIGE_NAMEN` („Fernpunkt / Gelenk“, „Fernpunkt-Last (Kraft, Moment an einem Punkt)“).
* **Fernpunkt-Fenster** (`_fernpunkt_widget(current, fenster, dialog, flaechen)`): oben die Vorlage – **Kugelgelenk** (Punkt gesperrt,
  Drehungen frei), **Scharnier um Achse** (nur die Drehung um die Achse frei; Achse „aus der gewählten Bohrung/Zylinderfläche“
  (`rp_achse_aus = "zylinder"`, vorgewählt, wenn die Fläche ein Zylinder ist) oder „Richtung angeben“ über `RichtungEingabe`: gerade Kante,
  zwei Punkte oder x/y/z → `rp_achsen = achsen_aus_richtung(r, 0)`), **frei wählen** (sechs Häkchen mit Wert wie in RP1; Vorgabe, alle sechs
  gesperrt). Darunter immer Punkt (leer = Flächenschwerpunkt) und Anbindung starr/nachgiebig. Die Vorlage setzt nur die Sperren; wer
  bearbeitet, bekommt die passende Vorlage vorgewählt (Kugel: Sperren u, Drehungen frei; Scharnier: nur Drehung 1 frei; sonst „frei wählen“,
  eigene Achsen bleiben erhalten). Tooltips mit Skizze an den Vorlagen.
* **Fernpunkt-Last** im Kraftdialog: Kraft (X, Y, Z), Kraftangriff (Punkt, Moment) und **Anbindung** (starr = frühere Starre Kopplung,
  nachgiebig = frühere Remote-Kraft); gespeichert `remote_point`, `remote_moment`, `rp_kopplung`. Rechenweg unverändert (`rechenart`).
* **Baumtexte kurz** (`hilfen.fernpunkt_kurztext`, `bc_display_text`): „Gelenk (Kugel)“, „Gelenk (Achse)“, „Fernpunkt“ (je mit „(nachgiebig)“
  bei nachgiebiger Anbindung), „Fernpunkt-Last 2000 N“; der lange Text (gesperrte Richtungen, Achse, Punkt, Anbindung, Kraft, Moment) steht im
  **Tooltip** des Baumeintrags (`hilfen.bc_tooltip`, gesetzt beim Anlegen und nach „Anwenden“).
* **Alte Projekte:** `projekt_io._load_project_file` stellt Gelenk Punkt/Achse, Starre Kopplung und Remote-Kraft über `bc_arten.migriere` um
  (`ALTE_ARTEN_FERNPUNKT`), zeigt **einmal** die Meldung „Projekt aus einer älteren Version: Gelenk/Starre Kopplung/Remote-Kraft als Fernpunkt
  übernommen – Ergebnis unverändert“ (nicht blockierend, zusätzlich Statuszeile) und speichert beim nächsten Speichern in der neuen Form.
  Wer die alten Texte über die Python-Schnittstelle anlegt (`_apply_bc_to_selection`), bekommt ebenfalls Fernpunkt bzw. Fernpunkt-Last.
  Rechnung vorher = nachher: ≤ 1e-6 relativ (Rapid, `tests/test_lg2.py` E, vier Projekte).

### Fernpunkt (ab v5.3.41, Paket RP1, Doku 59 N20)
* **Was es ist:** Die gewählte Fläche wird starr an einen Punkt im Raum gekoppelt (RBE2 wie das Gelenk; der Punkt darf außerhalb
  des Bauteils liegen, z. B. Achsmitte einer Welle). Für den Punkt wird jeder der sechs Freiheitsgrade einzeln gewählt:
  Verschiebung x, y, z und Drehung um x, y, z – **gesperrt** (Häkchen, Wert vorgebbar, Standard 0) oder **frei** (dort überträgt
  das Lager weder Kraft noch Moment). Alle sechs gesperrt = Einspannung über eine starre Fläche; nur „Drehung um y“ frei = Gelenk
  um die y-Achse durch den Punkt; nur eine Verschiebung gesperrt mit Wert = weggesteuerte Last ohne Moment.
* **Bedienung:** Lager-Dialog → Typ „Fernpunkt / Gelenk“ (seit v5.3.45 mit Vorlagen, siehe „Menüs ab v5.3.45“); Feld „Fernpunkt / Gelenk“
  (`_fernpunkt_widget`): Punkt (leer = Flächenschwerpunkt), in „frei wählen“ sechs Häkchen „… gesperrt“ mit Wertfeld (mm bzw. Grad; ohne Häkchen
  grau), Auswahl „Anbindung“ starr/nachgiebig. Mindestens eine Richtung muss gesperrt sein. Im 3D-Bild eine grüne Kugel am Punkt mit Linie zur Fläche; der Baum nennt kurz „Fernpunkt“ bzw. „Gelenk (Kugel/Achse)“, die
  gesperrten Richtungen („gesperrt ux uy uz φx φz“) stehen seit v5.3.45 im Tooltip. Eigenschaftsfeld, Rückgängig, Speichern/Laden wie bei allen Lagern.
* **Daten:** `art` = `fernpunkt`, `hinge_point` (Punkt, Modellsystem), `rp_gesperrt` (6 × bool, Reihenfolge
  `bc_arten.FERNPUNKT_FHG`), `rp_wert` (6 Zahlen, mm und rad, nur wenn ≠ 0), `rp_kopplung` = „nachgiebig“ (fehlt = starr). Lesen und Prüfen: `bc_arten.fernpunkt_sperre`.
  Die Richtungen sind die Modellachsen; bei ausgerichtetem Gitter gibt `grid_frame.bc_in_rahmen` die Basis `rp_basis` = R mit.
* **Rapid:** `_fernpunkt_setup` → Kopplungsdaten wie `_hinge_setup` (`free` = Zeilen der freien Richtungen im 6er-Raum), alle
  Flächenknoten gesperrt (`C += I`); vorgegebene Werte als Starrkörperbewegung g = U0 + θ0 × (x − X_r) in `constr_b` (auch im
  Zwischenspeicher der Lager). Die freien Richtungen löst `rigid_couple` (Kraft/Moment in der freien Richtung = 0). Werte folgen bei
  Lastschritten dem Faktor wie eine Wegvorgabe (ohne Angabe: im letzten Schritt). Reaktion: Kraft und Moment um den Punkt
  (`support_reactions`, wie Gelenk).
* **Exact:** `*RIGID BODY` der Fläche (Bezugs- und Drehknoten); je gesperrter Richtung `*BOUNDARY` am Bezugsknoten (u_x, u_y,
  u_z) bzw. am Drehknoten (Drehwinkel), Wert × Faktor des Schritts (`InpSchreiber._lager_zeilen`).
* **Frei bewegliches Bauteil:** Hält außer den gesperrten Richtungen nichts das Bauteil, war die Lösung vorher 10⁸ mm (die
  Kopplungsmatrix bleibt gut konditioniert). `_beweglich_pruefen` misst den kleinsten Abstand der Lösungen der freien Richtungen
  zur Starrkörperbewegung des ganzen Bauteils (gehalten 0,10–0,91, lose 1e−10 … 6e−13) und meldet unter 1e−3 „frei beweglich –
  mehr Richtungen sperren oder ein weiteres Lager setzen“. Gilt auch für Gelenk und starre Kopplung.
* **Anbindung starr oder nachgiebig (Entscheid „als Auswahl“, `rp_kopplung`):** *starr* (Standard, ohne
  Schlüssel) wie oben – die Fläche bewegt sich als starre Platte (versteift sie, Spannungsspitze am Flächenrand). *nachgiebig*
  (RBE3-artig): die Fläche verformt sich frei, nur ihre mittlere Bewegung folgt dem Punkt. Mathematisch je gesperrter Richtung
  k die Bedingung t_kᵀ u = Wert_k mit t_k = Knotenkräfte einer Einheitskraft bzw. eines Einheitsmoments am Punkt, statisch
  gleichwertig verteilt wie die Remote-Kraft (`_fernpunkt_verteilung`); die Kopplungskraft ist λ_k t_k. Gemessen am Kragbalken
  (eingespannt nur über den Fernpunkt, Doku 33 RP1): Durchbiegung starr −0,77 %, nachgiebig −0,04 % zur Timoshenko-Lösung;
  größte Vergleichsspannung starr 172 MPa (Kante der Fläche), nachgiebig 148 MPa (Handrechnung Einspannung 150 MPa).
  * **Rapid:** `_fernpunkt_nachgiebig_setup`; in `rigid_couple` je gesperrter Richtung eine zusätzliche Lösung zur Last t_k
    (Unbekannte λ_k) mit der Bedingung t_kᵀ u = Wert. Hält sonst nichts das Bauteil, wäre K singulär: Hilfslagerung 3-2-1 an
    drei weit auseinanderliegenden freien Knoten (statisch bestimmt, Liste `eich`), deren Reaktion über vorgegebene
    Hilfsverschiebungen η im selben Gleichungssystem auf 0 gesetzt wird (gemessen Restreaktion 2e−11 N). Vorab Rangprüfung:
    übrige Lager + gesperrte Richtungen müssen alle sechs Starrkörperbewegungen halten, sonst Meldung „frei beweglich“.
    Kosten: je gesperrter Richtung und je Hilfsrichtung eine PCG-Lösung (Kragbalken 1,2 → 3,1 s).
  * **Exact:** eigene Gleichungen (`_fernpunkt_nachgiebig`, `_zwang_nachgiebig`): Σ t_k·u − u_R = Wert·Faktor je gesperrter
    Richtung, alle Gleichungen gemeinsam in reduzierter Stufenform (`stufenform`, je Gleichung ein eigener abhängiger
    Freiheitsgrad, keine Kaskaden). Kopplungskraft über eine Messfeder SPRING2 sehr hoher Steifigkeit (1e6·E·L, Drehung ·L²)
    zwischen R und einem festen Hilfsknoten G, abgelesen als RF an G (Satz RBN<i>_<k>). *COUPLING/*DISTRIBUTING von
    CalculiX 2.23 hielt mit Drehungen nichts (7e11 mm) und wird nicht verwendet.
* **Eigenes Achsensystem (ab v5.3.44, Paket LG1):** `bc["rp_achsen"]` (3×3, Zeilen = Richtungen 1–3 im
  Modellsystem, Rechtssystem, Länge 1, rechtwinklig – sonst Meldung; fehlt = x, y, z). Die sechs Freiheitsgrade
  (`FERNPUNKT_FHG`) gelten entlang dieser Richtungen: „Drehung 1 frei“ = Scharnier um eine beliebige (auch schräge) Achse.
  `bc["rp_achse_aus"] = "zylinder"`: Richtung 1 = Achse der Zylinderfläche, beim Rechnen bestimmt (folgt Geometrieänderungen),
  Bezugspunkt dann auf der Achse; keine Zylinderfläche → Abbruch „Achse angeben“ (Rapid und Exact gleich). Hilfen in
  `bc_arten`: `achsen_aus_richtung(richtung, als)` (Achse aus Bohrung/Kante/zwei Punkten: Richtung über
  `lastrichtung.richtung_kante`/`richtung_punkte` bzw. die Zylinderachse), `fernpunkt_achsen(bc)` (Prüfung).
  Rapid: Basis `rp_basis · rp_achsenᵀ` (`_fernpunkt_basis`; bei ausgerichtetem Gitter dreht `rp_basis` die Modellrichtungen
  in den Rahmen, `rp_achsen` selbst wird nicht gedreht). Exact: Richtungen der `*BOUNDARY`/`*EQUATION` am Bezugs- bzw.
  Drehknoten = Zeilen von `rp_achsen` (alle drei einer Gruppe gesperrt → Modellachsen, gleiche Bedingung), nachgiebig
  Einheitskraft/-moment entlang der Zeilen. Beim Drehen/Verschieben von Bauteilen dreht `rp_achsen` mit
  (`_bewegung_auf_bc`). Gemessen (Doku 33 LG1): Fernpunkt mit Achse (0,1,0) = Gelenk Achse y (Rapid 0,00892381,
  Exact 0,0089241 mm, gleich); schräge Achse 30° (0, cos 30°, sin 30°) Rapid = Exact u_y −0,0067666 mm, u_z 0,0089238 /
  0,0089241 mm (starr), nachgiebig ebenso ±0,01 %.
* **Gelenk Punkt/Achse rechnen als Fernpunkt (ab v5.3.44, LG1):** `bc_arten.migriere` (Gelenk Punkt → u gesperrt,
  Drehungen frei; Gelenk Achse → Richtung 1 = hinge_axis bzw. Zylinderachse, nur Drehung 1 frei), in Rapid
  (`_hinge_setup` → `_fernpunkt_setup`) und Exact (`_lager_zeilen`) – ein Rechenweg, Werte wie v5.3.43 (Doku 33 LG1).
  Gelenk Achse ohne Achse auf einer Fläche, die kein Zylinder ist: beide Modi Abbruch „Achse angeben“ (bis v5.3.43 rechnete
  Rapid still als Punktgelenk, Exact brach ab).
* **Grenzen:** Starr: Spannungsspitze am Flächenrand (wie Gelenk). Nachgiebig: zusammen mit Schraubenvorspannung gilt dieselbe
  Näherung wie bei der starren Kopplung (Vorspannlösungen ohne Kopplungsbedingung).
* **Tests:** Validierungsfälle RP1–RP4 (Rapid, RP4 nachgiebig) und P31–P34 (Exact, `tests/erzeuge_faelle_rp1.py`), `tests/test_rp1.py`,
  Vorführung im sichtbaren Fenster `tests/bilder_rp1.py`.

Dieselben Listen stehen in `on_tree_selection` (Eigenschaften-Formular) und im ungenutzten `on_edit_bc`. **Bei Änderung
der Texte alle drei Stellen und die Teilstring-Abfragen im Solver anpassen.**

## Ablauf in der GUI

1. Flächen wählen (Linksklick, `_process_pick`) → `selected_faces`; seit v5.3.52 (BF2) darf das Fenster schon offen sein und folgt der Auswahl live
2. `on_apply_force` / `on_apply_support` / `on_apply_waerme` → **Bedienfenster** (`src/ui/formularfenster.py`, nicht modal, Doku 34 „Formular-Bedienfenster“) →
   `_apply_bc_to_selection(type, subtype, value, display)`; Ändern eines Eintrags: Doppelklick im Baum → `bedienfenster_aendern` (gleiche Bausteine wie das Eigenschaftsfeld, `_show_bc_properties`)
3. `_apply_bc_to_selection`:
   * vereinigt die Flächennetze → `face_mesh`; farbiger Actor: rot für `force`, grün für alles andere
     (`color = "red" if bc_type == "force" else "green"`, d. h. Lager **und** vorgegebene Verschiebungen sind grün)
   * Pfeile: Drehmoment = gerader Pfeil + gebogener Pfeil um den Vektor; Vektor-Kraft = Pfeil in Vektorrichtung;
     sonst Pfeil entgegen der Normalen der 1. Fläche. Pfeillänge = Länge des 1. Bauteilnetzes / 10.
   * mit Schnittebene, falls aktiv
   * neue BC anhängen oder bei `existing_key` an derselben Position ersetzen; Baumeintrag nur bei neuer BC
4. **Ändern**: Baumeintrag anklicken → `on_tree_selection` baut ein Formular (Typ, Wert, Vektor, „Anwenden“) →
   alte Actors entfernen → `_apply_bc_to_selection(..., override_faces=face_entries, existing_key=key)`
   * **Hervorhebung** (ab v3.0.0): `on_tree_selection` → `_highlight_bc(bc)`: alle Actors der angeklickten Randbedingung
     (Flächen, Pfeile) werden gelb (`BC_HIGHLIGHT_COLOR` = (1, 0.83, 0)) mit Kantenbreite ≥ 6, alle übrigen BC-Actors
     auf Deckkraft `BC_DIM_OPACITY` = 0,3. Die vorhandenen Actors werden umgefärbt (kein zweites, deckungsgleiches Netz →
     kein Flimmern); Originalfarbe/-kante/-breite/-deckkraft je Actor in `_bc_highlight` gemerkt.
   * Zurückgesetzt durch `_clear_bc_highlight()` – aufgerufen über `_clear_contact_highlight()` bei jeder neuen Auswahl im
     Baum, bei leerer Auswahl und beim Tabwechsel; nach „Anwenden“ wird die neu gezeichnete Randbedingung erneut
     hervorgehoben. `on_new_project` leert die Liste (Actors sind danach weg).
   * Statuszeile: „Hervorgehoben: Lager [Gleitend/Symmetrie …] (1 Fläche) – gelb; übrige Randbedingungen blass“.
5. **Löschen**: Rechtsklick im Baum → `on_tree_context_menu`, oder Knopf / Entf → `on_delete_bc` (Actors, Baumzeile, Listeneintrag).
   KB2: `on_delete_bc` → `_auswahl_loeschen(keys)` löscht alles Gewählte (Mehrfachauswahl Strg/Umschalt): Randbedingungen, Schwerkraft,
   Kontakte und **Bauteile** (`_bauteile_entfernen`, `src/fenster/bauteile.py`). Einzelne Kontakte/Randbedingungen ohne Rückfrage, mehrere oder
   ein Bauteil mit einer Rückfrage, die nennt, was mit verschwindet (Kontakte, Randbedingungen auf den Flächen, Werkstoff). Ein Schritt für
   „Rückgängig“ (Geometrieschritt). Das Ergebnis wird verworfen, ein vorhandenes Voxelnetz neu erzeugt; das Modell wird als STEP ohne das
   Bauteil abgelegt (`cad_path`), Speichern/Laden und Exact lesen diese Datei. Das letzte Bauteil und die übernommene Topologie-Form
   lassen sich nicht löschen (Hinweis).

## Lastfälle (ab v3.15.0, Wunsch Nutzer)

Mehrere Lastfälle mit einem Klick rechnen und vergleichen – ohne Varianten von Hand:

* **Zuordnen:** Im Eigenschaftsfeld jeder Last (Kraft, Druck, Moment, Verschiebung …) das Feld **Lastfall** (Standard 1).
  Lager und Schwerkraft gelten in **allen** Lastfällen. Sobald es mehr als einen Lastfall gibt, zeigt der Modellbaum
  hinter jeder Last „[LF n]“. Die Nummer wird mit dem Projekt gespeichert (`load_case` in `EXTRA_BC_KEYS`).
* **Lösen:** rechnet alle Lastfälle nacheinander (`_load_case_numbers`, `_bcs_for_load_case`) mit demselben Netz; die
  Randzellen-Matrizen werden nur einmal berechnet (`WarpSolver(cut_cache=…)`, wie bei der Topologie); ab v4.2.5
  auch Lagerzeilen, Flächendreiecke, Gitterindizes, Feld-Mapper und Multigrid-Hierarchie (`setup_cache`, Doku 44 § 8.3;
  Referenzhalterung zweiter Lastfall 13,2 → 9,2 s). Ohne
  Lastfall-Angaben rechnet das Programm genau wie bisher (ein Lastfall) – die Validierung ist unberührt.
* **Auswerten:** Zeile **Lastfall** in der Auswertung (nur bei mehreren Lastfällen sichtbar): Auswahl „Lastfall k: Lasten“
  tauscht das Ergebnis ohne neue Rechnung (`_on_load_case_changed`: Ergebnis, Anzeige, Hinweise, Ampel); Min/Max, Pfad,
  Schnitt, Schnittkräfte, Submodell usw. gelten für den gewählten Lastfall.
* **Vergleichen:** Knopf **Alle vergleichen** legt je Lastfall „Lastfall k: …“ in einem **temporären Ordner** ab (`on_save_snapshot(name, ziel_ordner)`;
  seit v5.3.24 / SP1 nichts im Variantenordner des Projekts, der Ordner wird beim Schließen des Fensters gelöscht; Behalten über „Variante speichern“)
  und öffnet das Vergleichsfenster damit (höchstens 4 Ansichten, gemeinsame Farbskala, Pfad über alle).
* **Topologie:** übernimmt die Lastfälle ([39](39_topologieoptimierung.md)).

**Ab v3.15.1 – Lastfälle als Spalten im Modellbaum** (Wunsch Nutzer): Der Modellbaum hat je Lastfall eine Spalte „LF 1 … LF n“; „+ Lastfall“ / „− Lastfall“ über dem Baum hängen eine Spalte an bzw. entfernen die letzte.
Lager und Schwerkraft: Kästchen (an/aus je Lastfall). Lasten: Wert je Lastfall, 0 = aus; die Richtung bleibt die der Last, der Wert skaliert sie – bei einem Vektor mit genau einer Komponente ≠ 0 (z. B. [0, 0, −1000]) ist es diese Komponente mit Vorzeichen, bei mehreren der Betrag, bei Druck/Kraft normal der Zahlenwert. Ablage `bc["load_cases"] = {"1": Wert, …}` (gespeichert, `EXTRA_BC_KEYS`), Schwerkraft im Projekt unter `gravity.load_cases`; Logik in `src/ui/load_case_table.py` (`bc_in_case`). Ohne Spalten-Eingaben gilt wie bisher das Feld „Lastfall“ der Last (es ist bei Lasten mit Spalten-Werten gesperrt).
„Lösen“ rechnet alle Lastfälle; der Pfeil am Knopf rechnet einen einzelnen. Test: T02 −1000/300/500 N → Verschiebungen −0,3- bzw. −0,5-fach (2·10⁻¹³).
* **Temperaturänderung** (ab v4.3.2, W2, [47](47_waermedehnung.md)): die Randbedingung „Temperatur [ΔT = … K (Bauteil)]“ hat
  keine Flächen (`type "temperature"`, `part_idx`); ihre Zelle in „LF k“ ist eine Zahl in K wie bei Lasten (0 = aus, fehlt
  der Lastfall in `load_cases`: `value`); neue Spalten übernehmen ΔT (`add_load_case_column`).
* **Lastschritte** (ab v4.3.2, L3, [48](48_lastschritte.md)): Randbedingungen kennen zusätzlich den **Schritt**. Schraube:
  `bc["schritt"]` = Anziehschritt (Ganzzahl ≥ 1, Standard 1, danach eingefrorene Verkürzung). Lasten, vorgegebene Verschiebungen,
  Temperaturänderung: `bc["schritte"] = {"k": Faktor}` (Wert im Lastfall × Faktor; fehlender Schritt = 0; ohne Angabe 0 vor dem
  letzten, 1 im letzten Schritt). Schwerkraft: Projekt `gravity.schritte`. Lager: keine Angabe (wirken in allen Schritten).
  Beide Schlüssel stehen in `EXTRA_BC_KEYS` (gehen beim Speichern/Laden, Rückgängig, `setze_wert` und Geometrieschritten nicht
  mehr verloren); Altprojekte ohne Angaben laden unverändert (Schraube + Last = zwei Standardschritte, Abweichung gegenüber
  v4.3.0 und früher: Betriebslast wirkt nun nach dem Anziehen). Eingabe: Schritt-Tabelle `fenster/lastschritte.py`
  (`LastschrittDialog`, Knopf *Lastschritte …*, Rechtsklick auf eine Last), Prüfung `bc_arten.pruefe_schritte`.
* **Python** ([37](37_python_schnittstelle.md)): `setze_lastfall(wahl, nummer)`, `lastfaelle`, `zeige_lastfall(nummer)`,
  `setze_schritt(wahl, schritt=…, faktoren={…})`.

Test `tests/test_lastfaelle.py` (C1 Welle, Torsion in Lastfall 2): Superposition u(LF 1) + u(LF 2) = u(beide Lasten in
einem Lastfall), Umschalten, Speichern/Laden, „Alle vergleichen“ (2 Varianten im Vergleichsfenster).

## Umsetzung im Solver (`WarpSolver.solve`, „Mappe Randbedingungen auf Voxel-Knoten“)

Einheiten: siehe [01](01_ueberblick_architektur.md). `L = max(hx, hy, hz)` (größte Voxelkante).

### Knotensuche (alle Flächen-BCs)
* Kandidaten: Voxelknoten im um `0.6·L` erweiterten Hüllquader von `face_mesh`
* Abstand zur Fläche per GPU (`points_distance_to_mesh`, Warp `mesh_query_point_no_sign`)
* BC-Knoten: Abstand `< 0.6·L`. Keine Knoten → bei Lagern `RuntimeError` mit Text „Lager „…“: An der gewählten Fläche
  liegt kein Rechenpunkt – Auflösung erhöhen oder Fläche prüfen.“ (`bc_arten.lager_ohne_knoten_text`, ab v5.3.44 LG1/L4;
  vorher „Kritisch: Keine Einspannungsknoten gefunden! Toleranz zu eng?“), bei Lasten Warnung und überspringen.

### Lager und Verschiebungen → Zwangsbedingungen
Je Knoten werden `constr_C (3×3)` und `constr_b (3)` aufsummiert:

| BC | Beitrag |
|---|---|
| Fest / Pinned | `C += I` |
| Gelenk (Punkt/Achse) | `C += I` auf allen Knoten der Fläche (wie fest), dazu Starrkörper-Kopplung mit freier Drehung (`rigid_couple`, s. Abschnitt „Gelenk“) |
| Gleitend, eine ebene Fläche | `C += n nᵀ` (n = CAD-Normale der Fläche) |
| Gleitend, gekrümmt oder mehrere Flächen | `C += nᵢ nᵢᵀ` mit Normale **je Knoten** (`_per_node_normals`: nächstes Dreieck der fein unterteilten Fläche, Außenorientierung über Innen/Außen-Proben) |
| Verschiebung Vektor | `C += I` (freie Komponenten nicht), `b += u`; schräg/gekrümmt ab v5.3.44 Mischverfahren wie Fest (s. u.) |
| Verschiebung Normal | `C += n nᵀ`, `b += −d·n` (eben: eine Normale; gekrümmt: je Knoten); schräg/gekrümmt ab v5.3.44 Mischverfahren wie Gleitend |

**Ab v5.3.44 (LG1):** Ist ein Knoten in allen drei Richtungen gesperrt (auch über drei einzelne Richtungen, z. B. Zylinder
radial + tangential + axial oder zwei Lager an einer Kante), ist sein Projektor exakt `P = 0` – vorher blieben Rundungsreste
~1e-16, der Knoten galt dem Multigrid nicht als ganz gesperrt (Lasche: Zylinder mit allen drei Richtungen u −0,100981 statt
−0,100921 mm wie Fest, σ_max 115,0 statt 111,6 MPa, 39 statt 10 Iterationen).

Danach (Abschnitt „Zwangsbedingungen -> Knoten-Projektor“): Eigenzerlegung von C je Knoten; Richtungen mit
Eigenwert > 1e-6·max gelten als gesperrt. Projektor `P = I − Σ v vᵀ` (gesperrte Eigenvektoren), Vorgabe
`g = C⁺ b` (Pseudo-Inverse → bei mehreren Vorgaben für dieselbe Richtung der Mittelwert). Knoten ohne Element: `P = 0`.
Gelöst wird `P K P y = P (f − K g)`, `u = y + g` → **exakte Elimination**, keine Penalty-Federn. Ohne gesperrte
Freiheitsgrade: Warnung „Starrkörperbewegung“.

### Hybrid-Lager an der echten Fläche (ab v3.6.1, einzige Variante für nicht gitterparallele Lager)
Liegen weniger als 90 % der Lagerknoten (Abstand < 0,6 Voxel) auf der Lagerfläche selbst (< 0,05 Voxel) – gekrümmte,
schräge oder gegenüber dem Gitter versetzte Flächen – und ist eine CAD-Oberfläche vorhanden, gilt das **Hybrid-Lager**:

1. Knoten des 0,6-Voxel-Bandes, die **außerhalb** des Materials liegen (`points_inside_cad`) **oder auf der
   Bauteiloberfläche** (Abstand < 0,001 Voxel, ab v3.7.0), werden exakt gesperrt (Projektoren wie bisher – fest: alle
   Richtungen, gleitend: Normale). Für Knoten genau auf der Oberfläche ist der Innen/Außen-Test zufällig; bis v3.6.2
   wurde dort nur ein Teil gesperrt (Lochplatte mit 40 Voxeln über den Lochradius: Kerbspannung schwankte über die
   Dicke 29,6…33,8 MPa, 34 statt 5 Iterationen; Test in `tests/test_genauigkeit.py`). Die Toleranz ist bewusst eng:
   Mit 0,05 Voxel wurden auch Knoten knapp im Material gesperrt (Lager rückt ins Material) – H4 −8,8 → −10,1 %.
2. `_support_rows(bc, cells, sliding)`: je Randzelle **ein** schwacher Federpunkt an der echten Fläche – Flächenstücke
   der BC-Fläche (≤ 0,5 Voxel) je Zelle zusammengefasst (flächengewichteter Schwerpunkt, Summe der Fläche, mittlere
   Normale), über die Ansatzfunktionen der Zelle: Energie ½ k (Σ N_i u_i · d)², `k = SUPPORT_ALPHA · E · A / h`,
   `SUPPORT_ALPHA = 3`. Fest: 3 Zeilen je Punkt, gleitend: 1 Zeile entlang der Normale.

Die Zeilen haben das Format der Kontaktzeilen und laufen durch Operator (`rows_apply_kernel`) und Multigrid
(`set_contact` / `update_contact`, Block-Glätter); bei Kontakt werden beide Sätze zusammengeführt (`rows_struct`,
`rows_k`). Gitterparallele Ebenen (Einspannung einer Stirnfläche, Symmetrieebenen) und Modelle ohne CAD-Oberfläche
behalten die exakte Sperrung aller Bandknoten.

**Ein Sperrweg für alle „Weg = Wert“-Bedingungen (ab v5.3.44, Paket LG1):** Dasselbe Mischverfahren gilt
für die vorgegebenen Verschiebungen (`_weg_mischverfahren`): Verschiebung Vektor wie Fest (Zeilen in den gesperrten
Achsen), Verschiebung Normal wie Gleitend (eine Zeile entlang der Normale; bei Wert ≠ 0 die Außennormale,
`_support_rows(orient=True)`). Der Sollwert s geht als Kraft k·s·w in f ein (Energie ½k(wᵀu − s)²) und folgt dem Faktor
je Lastschritt wie die übrige Last; die Kraft der Wegvorgabe (Ergebnis „weg_kraefte“) enthält die Federzeilen
−k(wᵀu − Faktor·s)w, die Summe der äußeren Lasten (`f_resultierende`, Bezug der Stabilisierungsfedern) nicht. Nicht bei
„frei“ in einem Lastschritt (dort wechselt die Sperrung je Schritt; Knoten bis 0,6 Voxel wie bisher). Spannung aus der
Lagerreaktion (Idee R) für jede Bedingung, die alle drei Verschiebungen sperrt (`_voll_gesperrt`: Fest, Scharnier,
Zylinder radial+tangential+axial, Verschiebung Vektor ohne freie Komponente) – nicht für Gleitend/Normal (dort ist die
tangentiale Dehnung nicht 0, σ_tt ist aus der Reaktion nicht bestimmbar).
Gemessen (Lasche Bohrung Ø 16, F_z −500 N, Doku 33 LG1): Fest −0,10021 mm / 111,62 MPa; Verschiebung (0,0,0) vorher
−0,09955 / 105,23, jetzt −0,10021 / 111,62 (gleich). Grenze: bei einer Wegvorgabe ≠ 0 geben die schwachen Federn
(α = 3) etwas nach – Bohrung radial −0,01 mm: Rapid −1,6 % (Auflösung 200) bzw. −0,9 % (400) gegen Exact, vorher +0,9 /
+0,4 % (Sperre bis 0,6 Voxel im Material); Verschiebung Vektor an der Bohrung −0,15 / −0,11 % (vorher +0,14 / +0,04 %).

Warum: Bisher wurden alle Knoten bis 0,6 Voxel gesperrt – das Lager saß je nach Lage der Fläche im Gitter bis
0,6 Voxel im Material, die Spannung an der Einspannung streute um 10–26 % und wurde beim Verfeinern nicht besser.

| Variante | T09 Einspannung σθ / σr max | H4 Einspannung max | Referenzhalterung Iterationen / Gesamtzeit |
|---|---|---|---|
| alle Bandknoten sperren (bis v3.6.0) | 12,8 / 15,4 % | +12,6 % | 47 / 14 s |
| steife Federn je Flächenstück, α = 100 (v3.3.0, verworfen) | ±1–4 % | – | 285 / 70 s |
| nur Knoten außerhalb sperren (v3.5.0, verworfen) | ±30–40 % | – | – |
| Hybrid je Flächenstück, α = 3 (verworfen) | 10,2 / 7,7 % | +4,1 % | 47 / 55 s (2,2 Mio. Zeilen) |
| **Hybrid je Zelle, α = 3 (ab v3.6.1)** | **5,2 / 6,6 %** | **−8,8 %** | **47 / 15 s** (Flächenstücke ≤ 1 Voxel; mit ≤ 0,5 Voxel 19 s) |
| Hybrid je Zelle, α = 1 (verworfen) | – | −14,9 % | – |

Erkenntnis: Die vielen Iterationen kamen von **steifen** Federn ohne exakte Sperrung. Sind die Außenknoten exakt
gesperrt, reichen schwache Federn, und das Multigrid konvergiert wie ohne Federn. Restliche Mehrkosten bei Referenzhalterung
(+5 s): Aufbau der Federzeilen (Flächenstücke, Zellsuche) und deren Anwendung im Operator. Alle Versuche:
[33](33_entscheidungen_messwerte.md).

### Lasten → Kraftvektor f
| BC (Teilstring im `subtype`) | Umsetzung |
|---|---|
| `Druck`, eine ebene Fläche | Gesamtkraft `p·A` (A = Fläche des Netzes) entlang −n, als Flächenlast verteilt (s. u.) |
| `Druck`, gekrümmt/mehrere Flächen | je feinem Dreieck `−p·A·n` – Resultierende z. B. 0 für eine volle Bohrung |
| `Normal` (Betrag), gekrümmt/mehrere | `−(F/A_ges)·A·n` je Dreieck |
| Kraft Normal, eben | `F·(−n)` |
| Kraft Vektor | Vektor wie angegeben |
| `Drehmoment` | reines Kräftepaar als konsistente Flächenlast (ab v4.1.16, M7): `t(x) = α × (x − c)`, c = Flächenschwerpunkt der Dreiecke, `I = Σ a (|r|²·1 − r rᵀ)`, `α = I⁻¹·T`, verteilt wie jede Flächenlast über `_surface_traction_consistent(…, with_points=True)` → Resultierende 0, Moment exakt T (Konsolenzeile „Drehmoment angewendet“ gibt Resultierende und das Moment der Knotenkräfte aus). Vorher: Knotenkräfte auf alle Knoten bis 0,6 Voxel an der Fläche, gewichtet mit der Zellenzahl. **`torque_center` aus der BC wird hier nicht verwendet.** |
| `Schraubenvorspannung` | eigener Ablauf, s. u. |

**Verteilung auf die Knoten – konsistente Flächenlast (ab v3.3.0, seit v3.6.1 einziges Verfahren)**:
`_surface_traction_consistent(bc, traction_fn)` zerlegt die BC-Fläche in feine Dreiecke (`_surface_triangles`, Kanten
≤ 0,5 Voxel), sucht je Dreiecksschwerpunkt die Zelle des Voxelnetzes (`VoxelFieldMapper.locate`, je Bauteil) und
verteilt die Dreieckskraft über die trilinearen Ansatzfunktionen an diesem Punkt auf deren 8 Knoten:
`f_i = Σ N_i(x_Dreieck) · t · A_Dreieck` – das ist der konsistente Lastvektor ∫ N_i t dA. Ebene Flächen (Kraft als
Vektor, Kraft normal, Druck) bekommen die Flächenlast `F/A`, gekrümmte `−p·n` bzw. `−(F/A)·n` je Dreieck. Nur
Flächenpunkte bis 0,6 Voxel vom Voxelnetz zählen; die Last wird auf diese verteilt (Resultierende exakt).
Wirkung: die Spannungen direkt unter der Lastfläche sind glatt und richtig, z. B. C2 σz innen +2,5 % → −0,8 %.

Bis v3.2 (in v3.6.1 entfernt): ebene Flächen über Gewichte „Anzahl angrenzender Zellen ×
`exp(−(d/(0.5 L))²)`“ auf die BC-Knoten, gekrümmte Flächen je Dreieck auf den nächsten BC-Knoten
(`_surface_traction_to_nodes`).

**Schwerkraft**: Knotenmasse = Σ (Zellvolumen · ρ · gefüllter Volumenanteil der Zelle)/8, Kraft = m·g (Lumped Mass).

### Schraubenvorspannung (kraftgesteuert, wie ein Vorspannelement)
1. Schraubenachse aus den Flächennormalen der gewählten (zylindrischen) Fläche (Kreuzprodukt zweier nicht paralleler Normalen); keine → Warnung, ignoriert
2. Schraubenzellen: **alle** Zellen des Bauteils `part_idx`, auch Randzellen (ab v3.10.0; vorher Zellmittelpunkt im
   Bauteil bzw. nur volle Zellen – Randzellen hatten Steifigkeit, aber keine Vorspannlast)
3. Querschnitt `A` = **Schnittfläche der Bauteiloberfläche mit der Ebene senkrecht zur Achse im Mittelschnitt**
   (ab v4.1.16, H4; `plane_section_area` in `solver.py`: vorzeichenbehaftete Polygonfläche der Schnittsegmente, Bohrungen
   zählen negativ; Abweichung zum exakten OCCT-Schnitt −0,04 % = Sehnenfehler). Vorher `A = V_Schraube / Länge` – mit Kopf,
   Mutter oder abgesetztem Schaft zu groß, die Schaftkraft um denselben Anteil zu klein (Fall T10: A 75,4 statt 50,3 mm²,
   Schaftspannung −33,3 %, gemeldete Kraft trotzdem „erreicht F“). Rückfall bei nicht bestimmbarem Schnitt: `V/Länge`
   mit Hinweis „Schraubenquerschnitt genähert“.
4. Anfangsspannung `σ₀ = F/A · a aᵀ` → Last `f = −∫ Bᵀ σ₀ dV` über die 27 Integrationspunkte im Material jeder Zelle
   (wie die Steifigkeit der Randzellen; für volle Zellen gleich der Zentrums-B-Matrix). Achskraft in Schraubenmitte als
   volumengewichtetes Mittel der Axialspannung über dieselben Punkte × A. Ohne diese Konsistenz wurde eine freie
   Schraube mit Randzellen 2 mm länger statt kürzer (Skalierung −55); T08 −0,34/−0,92 % → +0,13/+0,04 %.
5. Nach dem Hauptlauf: je Schraube eigener PCG-Lauf mit dieser Last; Achskraft im Mittelquerschnitt
   (Zellen mit |Abstand zur Mitte| < 0.75 L) aus allen Lösungen → lineares System für Skalierungsfaktoren, sodass
   jede Schraube **genau** F trägt (gegenseitige Beeinflussung mehrerer Schrauben berücksichtigt). Schraube ohne
   verspannte Teile (Diagonale ≈ 0) → Warnung, Skalierung 1.
6. Ausgabe: `σ₀·Skalierung` wird zu den Spannungen in der Schraube addiert (Zell- und Knotenwerte); erreichte Kräfte in
   `results["bolt_forces"]`. Dehnungen bleiben kinematisch (ohne σ₀) – deshalb wird GDH aus Spannungen berechnet.

## Wiederfinden beim Laden, Modell-Austausch und Geometrie anpassen

* **Laden** (`load_project_file`): exakter `face_hash`-Vergleich, sonst tolerant (gleicher Typ, Fläche und
  Schwerpunkt innerhalb 1e-2). Nicht gefundene Flächen → Warnung „Randbedingungen unvollständig“. Siehe [12](12_projekt_speichern_laden.md).
* **Modell-Austausch**: geometrischer Abgleich über Flächenüberdeckung, siehe [16](16_modell_austausch.md).
* **Geometrie anpassen**: exakt über die Flächenhistorie der Geometrieoperationen; nur für gelöschte Flächen ein
  Vorschlag aus dem Flächenabgleich und der Prüfdialog, siehe [18](18_geometrie_anpassen.md#flächenhistorie--so-wandern-die-randbedingungen-mit).

## Lastfall-Spalten ab v3.16.1 (Rückmeldungen Nutzer)
* **Vektor je Lastfall:** Bei Lasten mit Vektor steht in der Zelle „x; y; z“ – alle drei Komponenten frei je
  Lastfall (Trennzeichen „;“ oder Leerzeichen, „1, 2, 3“ geht auch; leere Komponente „–“). Eine einzelne Zahl skaliert
  weiter die definierte Richtung. Ablage `bc["load_cases"]["k"] = [x, y, z]` (`load_case_table.case_entry`,
  `case_vector`, `parse_entry`). Remote-Kraft/starre Kopplung mit Vektor je Lastfall: Zusatzmoment bleibt wie definiert.
* **Namen:** Doppelklick auf den Spaltenkopf „LF k“ → Name (`set_load_case_name`); Kopf „LF k: Name“, Lösen-Menü und
  Lastfall-Auswahl „Lastfall k: Name“; im Projekt `load_case_names`.
* **Beschriftung behoben:** Lösen-Menü/Auswahl zeigten den definierten Wert der Last statt des Werts im Lastfall (LF 3
  mit 1 mm stand als 0,5 mm da, gerechnet wurde richtig mit 1 mm) – die skalierte Kopie trug den alten Text.

**Ab v4.2.22 – Eingabe je Komponente:** Vektor-Zellen der Lastfall-Tabelle bearbeitet man mit drei Feldern X / Y / Z
(Doppelklick); ein leeres Feld zählt als 0, ebenso im Dialog „Last definieren“ und im Eigenschaftenfeld (Details
[34](34_ui.md) § Eingaben und Menüs). Eine freie Komponente (`None`) rechnet der Löser nicht.


## Verschiebungspfeil und Lastfall entfernen (LS3, v5.3.76)
* **Pfeil der vorgegebenen Verschiebung (N78):** Eine vorgegebene Verschiebung (Vektor oder Normal, nicht das Verschiebungsfeld) bekommt wie
  die Kraft einen Pfeil in der Randbedingungsfläche. Er zeigt die **Bewegungsrichtung** im Lastfall und Schritt der Ansicht (Liste „Lastfall ·
  Schritt“, Weiter/Zurück), „frei“ gesperrte Richtungen und Weg 0 = kein Pfeil. Länge 0,4–1,5 × Bauteillänge/10, wächst mit dem Betrag
  (größter Weg aller Lastfälle und Schritte = längster Pfeil); Farbe hellgrün; Normal: positiv = in das Bauteil hinein. Umsetzung
  `lastfaelle._weg_pfeil` / `_lastpfeile_aktualisieren`, beim Anlegen `_apply_bc_to_selection`.
* **Lastfall entfernen (N80/N79):** Der Knopf öffnet eine Auswahl aller Lastfälle (Kästchen, Vorgabe: der aktive Lastfall der Ansicht).
  „Keine“ wählt alle ab; „Entfernen“ ist nur frei, wenn mindestens ein Lastfall bleibt. Die höheren Lastfälle rücken nach
  (Tabellen, Namen, Schwerkraft, Ansicht); ein vorhandenes Ergebnis wird veraltet. `remove_load_case_column(k)` (ohne Angabe: der letzte).

## Materialstudie: Werkstoff je Lastfall (MS2, v5.3.103, Anwenderwunsch)
Derselbe Lastfall mit verschiedenen Werkstoffen in **einem** Projekt (Konzept „Variante A“, Entscheid W6 23.11.2026).
* **Datenmodell:** `MainWindow.load_case_materials` = `{"<Lastfall>": {"<Bauteil-Index>": Werkstoff-Dict}}` (reine Datenlogik
  `src/materialstudie.py`). Fehlt ein Eintrag, gilt im Lastfall der **Grundwerkstoff** aus dem Reiter Werkstoffe
  (`material` / `part_materials`). Werkstoffe aus der Liste tragen `bib_gruppe`/`bib_name` wie im Werkstoffe-Reiter (WK1).
  Lastfall entfernen → Einträge rücken nach (`ohne_lastfall`); Bauteil löschen → umnummeriert (`bauteile_umnummern`); Geometrie
  tauschen → Einträge ohne Bauteil fallen weg (`_lf_werkstoffe_bereinigen`).
* **Bedienung** (`src/fenster/materialstudie.py`, `MaterialstudieMixin`):
  * Modellbaum: Bei mehreren Lastfällen (oder einem eigenen Werkstoff) zeigen die Zeilen „Werkstoff: …“ in den Spalten „LF k“
    den Werkstoff dieses Lastfalls – „wie Grund“ grau, eigener Werkstoff fett orange (Kurzname, z. B. „PA6“, „Baustahl S235JR“).
    **Doppelklick** auf die Zelle: Menü „wie Grundwerkstoff“ / Liste nach Gruppen / Tabelle / Materialstudie.
  * Band „Lastfälle“: **„Werkstoff je Lastfall“** – Tabelle Bauteile × Lastfälle, je Zelle ein Auswahlfeld („wie Grundwerkstoff (…)“
    und die Werkstoffliste), „Übernehmen“ = ein Rückgängig-Schritt. **„Materialstudie …“** – Lastfall, Bauteil und mehrere
    Werkstoffe (Kästchen) wählen → je Werkstoff eine **Kopie des Lastfalls** (alle Randbedingungen, Schwerkraft, übrige Werkstoffe
    gleich) mit dem Namen „LF 1 – PA6“ (eindeutig, sonst „… (2)“). Ein Werkstoff gleich dem des Ausgangslastfalls wird übersprungen.
    Die ganze Studie ist **ein** Rückgängig-Schritt („Materialstudie angelegt (n Lastfälle)“).
  * Lastfall-Titel (`_load_case_title`): mit „(Werkstoff: …)“, wenn der Lastfall einen eigenen Werkstoff hat und der Name ihn nicht
    schon nennt – damit tragen Ergebnisauswahl, Bericht und Vergleich den Werkstoff.
  * Prüfliste: Hinweis „Materialstudie: n von m Lastfällen … etwa m-mal so lange“; ungültige Werkstoffe je Lastfall als Fehler.
* **Rechnung Rapid** (`main._run_solve`): `make_solver(..., werkstoffe=_werkstoffe_fuer_lastfall(k))`. Die Randzellen-Matrizen enthalten
  das E des Bauteils → **je Werkstoffsatz ein eigener Randzellen-Speicher** (`_solve_cache["cut_je"]`, Grundsatz wie bisher in
  `["cut"]`); den Multigrid-Zwischenspeicher leert der Löser selbst, wenn sich die Werkstoffe ändern (`_setup_begin`, Signatur
  der Werkstoffe). Lastfälle mit gleichem Werkstoffsatz rechnen nacheinander (ohne Studie unveränderte Reihenfolge).
* **Rechnung Exact** (Doku 51 § 12): je Lastfall eine eigene CalculiX-Rechnung `lf<k>.inp` mit den *MATERIAL-Karten seiner Werkstoffe
  (`auftrag.Lastfall.werkstoffe`, `auftrag_fuer_lastfall`); kein Werkstoffwechsel zwischen *STEP.
* **Ergebnis:** Ampel, Sicherheit, Warnungen und Bericht nehmen den Werkstoff des **angezeigten** Lastfalls (`_ergebnis_werkstoff`).
  Knopf **„Materialstudie (Tabelle)“** unter der Lastfall-Auswahl (nur bei eigenem Werkstoff): je Lastfall Werkstoff, max. Verschiebung,
  max. σ_vM, kleinste Sicherheit (Bauteil), Masse (Volumen × ρ des Lastfalls), Temperatur max (bei Wärme) – Werte wie in der
  Anzeige des Lastfalls (`materialstudie_zeilen` schaltet kurz um). Bericht: Abschnitt **„1.4 Materialstudie“** mit derselben Tabelle.
* Prüfung: `tests/test_ms2.py` (D Datenmodell/Bedienung, R Rapid, E Exact, B Bericht).
