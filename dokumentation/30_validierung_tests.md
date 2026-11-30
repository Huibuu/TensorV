# 30 – Validierung und Tests

[← Hauptdokument](00_INDEX.md)

## Validierungs-Suite (`validation/`)

16 Fälle gegen analytische Lösungen bzw. Literaturwerte (davon 4 mit Kontakt); alle Baustahl (E = 210 000 MPa, ν = 0,3, ρ = 7,85 g/cm³).
Letzter Stand (v2.6.1, 1-Klick-Test komplett): **123 / 123 in Toleranz** – 55 Messgrößen der 16 Validierungsfälle
und 68 Prüfungen der 3 Regressionstests (Kontakt 18, GUI 31, Physik 19; GUI ab v3.0.0: 36); Gesamtzeit ~10 min (`validation/REPORT.md`).
T08 (Schraube in Hülse) rechnet jetzt mit getrennten Bauteilen und automatisch erkanntem Verbund: 41 s statt 18 s
(Kontaktgeometrie + steifere Kopplung im PCG), Ergebnisse unverändert in Toleranz.

| Fall | Inhalt | geprüft u. a. |
|---|---|---|
| T01_Zugstab_Kraft | Zugstab, Kraft normal | σ = F/A, Δl, Querkontraktion |
| T02_Kragbalken_KraftVektor | Kragbalken, Querkraft als Vektor | Durchbiegung (Timoshenko), Biegespannung |
| T03_Rohr_Innendruck | dickwandiges Rohr, Druck auf gekrümmter Fläche | Lamé σθ, σr, Von-Mises |
| T04_Welle_Torsion | Rundwelle, Drehmoment | τ = M·r/Ip, Verdrehung |
| T05_Zugstab_VerschiebungNormal | vorgegebene Normalverschiebung | σ aus Δl |
| T06_Balken_VerschiebungVektor | Ende per Verschiebungsvektor geführt | Kraft/Spannung |
| T07_Stab_Schwerkraft | hängender Stab, Eigengewicht | σ(x), Verlängerung |
| T08_Schraube_Vorspannung | Schraube in Hülse | Schraubenkraft = Sollkraft, Spannungen |
| T10_Schraube_Kopf_Vorspannung | Schraube mit Kopf und Mutter (ein Körper) in Hülse | Schaft-/Hülsenspannung = ±F/A (Querschnitt im Mittelschnitt, H4) |
| C1_Welle_Biegung_Torsion | kombiniert Querkraft + Drehmoment | Von-Mises, Biegespannung |
| C2_Rohr_Druck_Axialzug | Innendruck + Axialzug | σθ, σz (Toleranz ±6 %, siehe [26](26_elementgenauigkeit_locking.md#nebenbefund-validierungsfall-c2)), Von-Mises, Radialverschiebung |
| K1_Lochplatte | Lochplatte unter Zug | Kerbspannung (Kt), Nennspannung |
| K2_Hohlkugel_Innendruck | dickwandige Hohlkugel (Achtelmodell) | Lamé für Kugeln, Verschiebungen |
| K3_Kontakt_Bloecke_Druck | zwei Würfel, reibungsfreier Kontakt | Kontaktkraft, Kontaktdruck, σ, Stauchung |
| K4_Hertz_Zylinder | Hertzscher Linienkontakt Zylinder/Ebene (Halbmodell, ebener Verzerrungszustand) | Kontaktkraft, p₀, σz unter der Oberfläche, Von-Mises an der Oberfläche (0,40 p₀) und Maximum in 0,70·b Tiefe (0,56 p₀, Toleranz ±5 % seit v3.7.1; bis v5.1.0 rot +9,8 % wegen Blocktiefe 10·b, seit PK3 Block 120 × 60 mm: grün +3,5 %) |
| K5_Reibung_Gleiten | Würfel gleitet auf Würfel (μ = 0,2) | F_R = μ·F_N |
| K6_Reibung_Haften | Querkraft unter der Haftgrenze (μ = 0,6) | Reibkraft = Querkraft |
| W1_Waermedehnung_Wuerfel_frei | freier Würfel, ΔT 100 K (Wärmedehnung, [47](47_waermedehnung.md)) | u = α·ΔT·x, σ = 0 |
| W2_Waermedehnung_Stab_gesperrt | beidseitig gesperrter Stab, ΔT 100 K | σ = −E·α·ΔT = −252 MPa, Querspannung 0 |
| W3_Waermedehnung_Bimetall | Bimetallstreifen Stahl/Alu, eingespannt | Endverschiebung aus der Krümmung nach Timoshenko (1925) |
| W4_Waermedehnung_Huelse_Bolzen | erwärmter Bolzen in kalter Hülse (reibungsfreier Kontakt) | Lamé: Fugendruck, σ_z, σθ der Hülse |

**Lastschritte (ab v4.3.2, L3, [48](48_lastschritte.md) § 4):** sechs Fälle, Messgrößen mit Schlüssel `schritt` (Wert aus dem Ergebnis
dieses Lastschritts; `schritt_diff` = [k1, k2] bildet die Differenz zweier Schritte; `run_validation.py` `waehle_schritt`/`messwert`):

| Fall | Inhalt | geprüft u. a. |
|---|---|---|
| LS1_Kraftverhaeltnis_Huelse | Schraube in Hülse, Schritt 1 Anziehen, Schritt 2 Axiallast 5 000 N (ohne Angabe = Standard) | F_S = F_V + Φ·F_A (VDI 2230 Blatt 1), Hülsenkraft, Zusatzkraft Φ·F_A |
| LS4_Rutschgrenze_Haften | Überlappstoß μ = 0,2, Querlast 0,8·μ·F_V | Reibkraft = F_Q, Klemmkraft = F_V |
| LS5_Rutschgrenze_Gleiten | wie LS4, Querlast 1,2·μ·F_V | Reibkraft = μ·F_K (**rot**: Gleiten konvergiert nicht) |
| LS7_Waermedehnung_nach_Anziehen | Stahlschraube in Aluminiumhülse, ΔT +100 K nach dem Anziehen | F_S = F_V + ΔF mit Kopf-/Mutternnachgiebigkeit (VDI 2230); zusätzlich die starre Handrechnung. Lager seit GL1 (v5.1.0): Mutter-Unterseite gleitend + Mantel zylindrisch nur tangential (Wärmedehnung frei; „Fest“ sperrte sie radial, −5,24 % rot) → +0,32 / −3,38 % |
| LS8_Rutschgrenze_Axiallast_Haften | geteilte Hülse, Axial- und Querlast 1 100 N | Klemmkraft F_V − (1 − Φ)·F_A = 5 879 N, Schraubenkraft |
| LS8G_Rutschgrenze_Axiallast_Gleiten | wie LS8, Querlast 1 300 N | Reibkraft = μ·F_K (**rot**: Gleiten konvergiert nicht) |

**Gitterausrichtung (F21, ab v4.2.2, P3E-3):** zwei Fälle laufen mit automatisch ausgerichtetem Gitter – Projektschlüssel
`grid_frame` (`{"mode": "auto", "R": …}`, R bestimmt `generate_cases.py` mit demselben `GF.beste_ausrichtung` wie der
Import der App; Randbedingungs-Hashes von den gedrehten Flächen, wie sie die App speichert). Geometrie, Lasten, Messpunkte
(Modellsystem), Sollwerte und Toleranzen sind die der Vorbilder; H1–H8 bleiben ohne `grid_frame` und prüfen weiter das schräge Gitter.

| Fall | Vorbild | Zusätzliche Messgröße |
|---|---|---|
| H6A_Kragbalken_schraeg_ausgerichtet | H6 (Kragbalken um (17°, 23°, 11°)) | Biegespannung n·σ·n entlang der gedrehten Balkenachse im Modellsystem (Tensor-Projektion), bei 0,1 L und L/2 |
| H8A_Wuerfel_Gleitlager_schraeg_ausgerichtet | H8 (Würfel auf drei Gleitflächen) | σ entlang der gedrehten Druckrichtung im Modellsystem = −p, Unterseite und Inneres |

**Fernpunkt-Lagerung (ab v5.3.41, Paket RP1, [11](11_randbedingungen.md) „Fernpunkt“):** vier Fälle, je im Modus Rapid und – als
Kreuzprüfung mit denselben Sollwerten – im Modus Exact (P31–P34, erzeugt mit `tests/erzeuge_faelle_rp1.py`). Projektschlüssel
`hinge_point`, `rp_gesperrt` (6 × ja/nein), `rp_wert` (mm, rad), `rp_kopplung` (nachgiebig). Messgrößen `reaction_force`/`reaction_moment` beziehen sich am
Fernpunkt auf den Punkt selbst.

| Fall (Rapid / Exact) | Inhalt | geprüft u. a. | Stand v5.3.41 (Rapid / Exact) |
|---|---|---|---|
| RP1_Kragbalken_Fernpunkt_eingespannt / P31 | Kragbalken wie T02, Stirnfläche starr an den Punkt (−50, 0, 0) außerhalb, alle sechs Richtungen gesperrt | Durchbiegung (Timoshenko), Biegespannung, Lagerkraft 1 000 N, Lagermoment um den Fernpunkt −F·(L + 50) | 5/5, max +0,71 % / 5/5, max +0,87 % |
| RP2_Balken_Fernpunkt_Gelenkachse / P32 | Balken wie H9, rechts Fernpunkt (200, 5, 5) mit nur „Drehung um y“ frei | Durchbiegung an 4 Stellen, Lager-/Einspannkraft, Einspannmoment, Moment am Fernpunkt = 0, Biegespannung | 11/11, max +1,25 % / 11/11, max −2,17 % |
| RP3_Kragbalken_Fernpunkt_Absenkung / P33 | Kragbalken wie T02, Ende an Fernpunkt (200, 0, 0), nur u_z = −1 mm gesperrt, Rest frei | vorgegebene Absenkung, Kraft F = w₀/(L³/3EI + L/κGA), Moment am Fernpunkt = 0, Biegespannung | 6/6, max −0,71 % / 6/6, max −0,95 % |
| RP4_Kragbalken_Fernpunkt_nachgiebig / P34 | wie RP1, Anbindung **nachgiebig** (Fläche verformt sich, nur die mittlere Bewegung folgt dem Punkt) | wie RP1 | 5/5, max 0,04 % / 5/5, max 0,07 % |

Rechenzeit je Fall 4–6 s. Rapid ↔ Exact bei den Lagerkräften ≤ 0,2 % auseinander. Größte Vergleichsspannung in RP3 (180 MPa)
an der Kante der starren Endfläche – Kopplungsspitze, nicht die Biegespannung (Grenze in Doku 11).

Messgröße `sproj` (nur mit `points`, Feld `dir` = Richtung im Modellsystem): n·σ·n aus den Spannungskomponenten
(`nodal_stress_xx…xz`, die nach dem Lösen im Modellsystem stehen). `run_validation.py` rechnet Messpunkte mit `R = w._grid_R()`
in den Rahmen des Voxelnetzes um (ohne `grid_frame`: R = I, unverändert).

Kontakt-Messgrößen im Validierungslauf: `contact_force` (Normalkraft), `friction_force` (resultierende Reibkraft),
`contact_pmax` (max. Kontaktdruck, geglättet) – je Kontakt aus `results["contact"]["summary"]`.
Neue Fälle einzeln erzeugen: `python validation/generate_cases.py FALL1 FALL2` (ohne Argumente: alle).

Vollständige Beschreibung mit Randbedingungen, Formeln, Toleranzen und Literatur: `validation/CASES.md`.

### Rote Fälle und Grenzen (Stand v4.2.8, Paket G2)

Sollwerte und Toleranzen bleiben, die Zeilen bleiben rot. Begründung mit Messwerten: [33](33_entscheidungen_messwerte.md) Paket G2.

| Fall | Abweichung | Ursache (Zahlen) | Einordnung | Abhilfe im Programm |
|---|---|---|---|---|
| H3 Kerbspannung | −12,9 % | Auflösung: 4 Voxel über den Kerbradius; 5 / 6,3 / 8 Voxel: −8,2 / −7,6 / **+0,05 %** (8 Voxel = 10,2 Mio. Voxel) | Grenze des Verfahrens bei 4 Voxeln/R | Warnung `radius_grob` mit Submodell-Vorschlag: +0,01 % in 1,9 s ([38](38_submodell.md)) |
| H5 Einzelpunkte innen/außen | +7,1 / +6,1 % | Auflösung: Wand 3 Voxel; Randzellen streuen am Umfang bis 4 Voxel ±7 % (4 Voxel +6,2 / −7,3 %), ab 5 Voxeln −3,3 / −4,5 %; Mittel über den Umfang ≤ 0,7 % | Grenze des Verfahrens bei 3–4 Voxeln über die Wand | Hinweis `wandstaerke` ab < 5 Voxeln mit Kantenlänge für 5 Voxel ([20](20_geometrie_import_voxelisierung.md)) |
| K4 σ_vM,max in 0,70·b | +9,8 % (bis v5.1.0) | Referenzgeometrie: Hertz gilt für den Halbraum, der Block war 10·b tief; Block 80 × 40 / 120 × 60 bei gleicher Voxelkante +5,2 / +3,6 %, hochgerechnet +0,6 % | Grenze der Referenz, nicht des Verfahrens | **behoben (Entscheid des Nutzers 30.10.2026, PK3):** Fall K4 und P14 mit Block 120 × 60 mm (30·b), Auflösung 900 (gleiche Voxelkante), Sollwert und Toleranz unverändert: K4 +3,51 %, P14 (Präzise) +3,25 %, alle Messgrößen grün; Doku 33 „PK3“ |
| `test_solver_physics` Lochplatte max σxx | 31,08 > 31,0 MPa | Maximum glatt am Scheitel auf der Symmetrieebene (Plattenmitte, über die Dicke 31,08 → 30,45), keine Treppenspitze; bei 20 Voxeln/R +2,5 % über Heywood, feiner Scheitel ≈ 30,4, dafür Randzellen-Spitze 1,5° daneben (31,5 MPa bei 40 Voxeln/R) | Grenze (Randzellen an Flächen fast parallel zur Gitterebene, Paket G1) | – |

### Dateien
| Datei | Inhalt |
|---|---|
| `validation/generate_cases.py` | erzeugt je Fall `.stp` (build123d), ladbares Projekt `.json` und `.probes.json`; schreibt `CASES.md`. Neue Fälle hier ergänzen (Liste `CASES`, Hilfen `sel(shape, pred)` für Flächen, `bc(...)`) |
| `validation/cases/<Fall>.json` | normales Projektformat ([12](12_projekt_speichern_laden.md)), Flächen über `face_hash` |
| `validation/cases/<Fall>.probes.json` | `{"id", "title", "probes": [{"name", "field", "point", ("point2"), "expected", "tol", "formula"}], "parts"}` |
| `validation/run_validation.py` | Läufer (Konsole / `--gui` / `--case` / `--list` / `--jobs N`, Standard 3 gleichzeitig); findet Validierungsfälle (`cases/*.probes.json`) und Regressionstests (`tests/test_*.py`) automatisch |
| `validation/REPORT.md` | aktueller Lauf mit Abweichung, Trend zum vorherigen Wert, Toleranz (Gruppe Präzise als eigener Abschnitt; Teilläufe `REPORT_Praezise.md`/`REPORT_Auswahl.md`) |
| `validation/HISTORY.md`, `history.jsonl` | Protokoll aller Läufe (Branch, Commit, Kennzahlen je Messgröße) |

Messgrößen (`field`): `sxx`, `syy`, `szz`, `svm` (Knotenspannungen), `ux`, `uy`, `uz`, `<feld>_diff` (Differenz
zweier Punkte), `bolt_force`. Auswertung über `VoxelFieldMapper` an den Messpunkten.

### Ablauf `run_validation.py`
* jeder Fall in **eigenem Prozess** (`--case <id>`, GPU-Speicher wird danach frei): offscreen-App, Dialoge gemockt,
  `on_load_project()` (lädt + voxelisiert), `on_solve()` (Anzeige deaktiviert), Messpunkte auswerten, Ergebnis als
  JSON-Zeile mit Präfix `@@RESULT@@` auf stdout
* Hauptprozess sammelt, schreibt `REPORT.md`, ergänzt `history.jsonl` und erneuert `HISTORY.md` (letzte 8 Läufe); die Tabelle je Messgröße ist ab v3.7.0 nach dem Betrag der letzten Abweichung sortiert (größte oben, 0 % am Schluss), und ein Wert steht nur im letzten Lauf einer Folge gleicher Werte (aus 5 %, 5 %, 4 %, 4 %, 4 % wird leer, 5 %, leer, leer, 4 %)
* Trend: Änderung des Betrags der Abweichung < 0,1 Prozentpunkte = „gleich“; Wechsel aus der Toleranz wird hervorgehoben
* `--gui`: Fenster mit „Alle Tests starten“, Tabelle füllt sich live
* **Hänger und Zeitlimit (ab v5.0.0, Q4):** im Fallprozess werden modale Dialoge (`_show_error_dialog`, `QDialog.exec`)
  als Meldung festgehalten statt angezeigt – ohne Bildschirm hätte der Prozess ewig gewartet (H3-Nachrechnung „Fein“,
  L3). Lehnt die Modellprüfung die Rechnung ab, meldet der Fall „keine Lösung – …“; wegen Speicher neben parallelen
  Fällen (`speicher_knapp`) rechnet der Planer ihn einmal allein nach. Jeder Fallprozess hat ein Zeitlimit
  (4 × bisherige Wanduhrzeit des Falls bzw. der Nachrechnungsstufe, mindestens 900 s, ohne Protokoll 3 600 s); danach
  wird der Prozessbaum beendet und der Fall meldet „Zeitlimit: nach … s abgebrochen, kein Ergebnis“ (Konsole; `--gui`
  unverändert).
* **Parallel (ab v4.2.9): `--jobs N`, Standard 3** (Konsole und `--gui`, `Solver_Validierung.bat`); `--jobs 1` = alter
  Ablauf (nacheinander, Nachrechnung sofort). Vorab lädt ein Prozess einmal alle Warp-Kernel (`--warmup`,
  `wp.force_load`), damit nicht mehrere Prozesse gleichzeitig in den Kernel-Cache schreiben. Der Planer `SuitePlanner`
  startet die längsten Fälle zuerst (Zeiten aus dem letzten Lauf mit jobs = 1, Nachrechnungen nach ihrer Restkette),
  solange GPU-Speicher (Gesamt − 0,7 GB) und Arbeitsspeicher (RAM − 2 GB) reichen; Speicher je Fall aus `history.jsonl`
  (`gpu_mb`, `ram_mb`), sonst Modell (GPU 250 MB + 800 Byte/Voxel, RAM 950 MB + 1100 Byte/Voxel). Nachrechnungen,
  REPORT.md, HISTORY.md und die Reihenfolge der Einträge sind unverändert; `history.jsonl` hat je Lauf `jobs`,
  `wall_time`, `gpu_peak_mb` und je Fall `wall`, `start`, `gpu_mb`/`gpu_util` (nur wenn allein gerechnet),
  `gpu_pool_mb`, `ram_mb`, `phases` (import, load, voxelize, solve, post). **Zeiten nur zwischen Läufen mit gleichem
  `jobs` vergleichen** (Läufe ohne Feld: 1). Laufzeit (RTX 3070 Laptop, v4.2.9): jobs 1 / 2 / 3 / 4 = 1078 / 756 / **645**
  / 760 s; die Messwerte liegen bei jedem jobs in der Lauf-zu-Lauf-Streuung des alten Ablaufs (die Rechnung ist durch
  `atomic_add` auf der GPU nicht bitgleich reproduzierbar, Abweichungen ≤ 1e-6 relativ), siehe [33](33_entscheidungen_messwerte.md)
  „Paket SUITE“.

### Gruppe Präzise, Kreuzprüfung, Zwischenspeicher, Herunterfahren (ab PR10, v5.1.0)
* **Gruppe „Präzise“:** Fälle mit `"modus": "praezise"` in der `.probes.json` (P1 … P30; Tet10 + CalculiX über `fem_api.praezise_rechnen`,
  keine GPU). **Läuferregel:** sie laufen (wie die ccx-Testskripte `test_praezise`, `test_praezise_ergebnis`) **allein, nacheinander und nach allen
  GPU-Fällen**; sonst verfälschen sich die Zeitmessungen gegenseitig und der Arbeitsspeicher reicht nicht (Doku 33 „PR10“). Zeitlimit ohne
  Protokoll 3 h. REPORT.md: eigener Abschnitt mit Messgrößen, Rechenzeit je Fall und Vergleich Schnell ↔ Präzise; HISTORY.md: Rechenzeit
  der Gruppe aus dem letzten Lauf. Teilläufe: `--only … --bericht <Datei>` lässt REPORT.md unberührt.
* **Kreuzprüfung = Kennzahl der Voxelgenauigkeit:** P21–P30 (und P1–P4, P14–P16, P19) rechnen dieselben Projekte, Messgrößen, Sollwerte und
  Toleranzen im Präzisionsmodus; `"vergleich"` nennt den Voxelfall. Δ = (Voxel − Präzise) / Präzise je Messgröße. Stand 30.10.2026
  (60 Messgrößen, H1–H8, C1, C2, K4, LS1, LS7, LS8, T02, T03): mittlere |Δ| 1,06 % (ohne H3 0,84 %, Median 0,33 %), 58 von 59 ≤ 5 %;
  H3 −14,27 % (Voxel −11,66 %, Präzise +3,05 %). Neue Fälle erzeugt `tests/erzeuge_faelle_pr10.py`.
* **Zwischenspeicher** `validation/lauf_zwischen.json`: jedes Ergebnis wird sofort gesichert (nicht committen). `--weiter` setzt einen
  abgebrochenen Lauf fort, `--bericht-aus-zwischen` schreibt Bericht und Protokoll ohne Rechnung.
* **Ende der Suite:** Zusammenfassung „X Ergebnisse rot (letztes Mal Y), Z grün (letztes Mal ZZ)“ mit allen roten Messgrößen (Abweichung jetzt
  und letztes Mal). **Herunterfahren:** Frage beim Start (Fenster; Konsole bei vollem Lauf im Terminal), `--herunterfahren` /
  `--nicht-herunterfahren`; am Ende `shutdown /s /t 1800` und Fenster mit Restzeit; Abbruch über Knopf, `shutdown /a` oder
  `run_validation.py --herunterfahren-abbrechen`.
* **Fallauswahl** im Fenster (`Solver_Validierung.bat`): Gruppen und Fälle mit Häkchen, Zeit und Stand des letzten Laufs, „Nur rote“,
  „Ohne Tests“; eine Teilauswahl schreibt `REPORT_Auswahl.md`.
* **Läuferregel GPU allein (TN1, v5.3.56):** `GPU_ALLEIN_TESTS` in `run_validation.py` (`test_kontakt_zwischenspeicher`, `test_kr2`) laufen als einzige Fälle gleichzeitig, weil ihre Zeitgrenzen im Parallelbetrieb reißen; Zeitgrenzen bleiben. **Schlusszeilen:** `tests/testauswertung.py` erkennt zusätzlich „ALLE BESTANDEN/ALLE TESTS OK/ALLE PASS: n/n …“, „ALLES OK“, „n PASS / m FAIL“, „n/n bestanden“, „NAME: n/n ALLE PASS“ (Zeile muss damit beginnen); „FEHLER: …“ zählt als Fehler.
* **Laufzeit (gemessen):** bisherige Suite ≈ 29 min (`--jobs 3`); Gruppe Präzise ohne P18 ≈ 22 min, ccx-Tests 2,5 min, P18 ≈ 67 min →
  mit Gruppe ohne P18 ≈ 53 min, mit P18 ≈ 120 min. N5 (Aufnahme in die Standardsuite) ist Entscheid.
* **Wärme (TM2, v5.3.26):** TH1_Stab_Waermeleitung, TH2_Stab_Konvektion, TH3_Waermestrom_Konvektion, TH4_Hohlzylinder, TH5_Kuehlrippe
  (Gruppe Präzise, stationäre Wärmeleitung, Handrechnungen Doku 60 § 6 V1/V2/V6/V4/V5, Toleranz ±1 %). Neue Messgrößen in
  `run_case_praezise`: `temp` (°C), `hfl` (W/m²), `waermestrom` (W einer Bilanzzeile, `"zeile"`), `bilanz` (abgeführt/zugeführt).
* **Wärme Rapid (TR1, v5.3.27):** TH1R_Stab_Waermeleitung, TH2R_Stab_Konvektion, TH3R_Waermestrom_Konvektion, TH4R_Hohlzylinder,
  TH5R_Kuehlrippe (Rapid-Gruppe, gleiche Modelle und Sollwerte wie TH1–TH5, Toleranz ±2 %; Auflösung 200, Hohlzylinder 80;
  erzeugt mit `tests/erzeuge_faelle_tr1.py`, Bilder `tests/bilder_tr1.py`). Dieselben Messgrößen `temp`, `hfl`, `waermestrom`,
  `bilanz` jetzt auch in `run_case`. Erster Lauf 22/22, je Fall 5–6 s Wanduhr (Wärme selbst 0,1–0,5 s).
  Erzeugt von `tests/erzeuge_faelle_tm2.py`, Bilder `tests/bilder_tm2.py`. Erster Lauf 10.11.2026: 22/22, 39 s für alle fünf.
  Test `tests/test_tm2.py` (ccx, gui_like, ~55 s).
* **Wärme zwischen Bauteilen (TM3, v5.3.28):** TH6_Zweikoerper_Kontakt_Waermeuebergang (Kontakt reibungsfrei, h_c 500 W/(m²·K)),
  TH6b_Zweikoerper_nur_Waerme (Paar „nur Wärme“), TH6c_Zweikoerper_ideal (Kontakt, h_c leer) – Gruppe Präzise, zwei Stahlblöcke
  2 × 50 mm, 100/0 °C, Handrechnung Doku 60 V3 (Fuge 75/25 °C, Sprung 50 K, 2,5 W) bzw. ideal wie ein Körper (5 W), Toleranz
  ±1 %. Neue Messgrößen `fuge_ta`, `fuge_tb`, `fuge_sprung`, `fuge_watt` (`"fuge"`: Nummer des Paars). Erzeugt von
  `tests/erzeuge_faelle_tm3.py`, Bilder `tests/bilder_tm3.py`. Erster Lauf 10.11.2026 (`--case`): 20/20, je Fall ~5 s.
  Test `tests/test_tm3.py` (ccx, gui_like, ~25 s).
* **Spannung aus dem berechneten Temperaturfeld, Exact (TM4, v5.3.30):** TH7_Stab_frei_Temperaturfeld (freier Stab 100 × 10 × 10 mm,
  123 °C an x = 0 und 23 °C an x = 100 → ΔT(x) = 100·(1 − x/100) K, gleitend y/z = 0, Bettung 10 N/mm³ auf x = 0: T(50) = 73 °C,
  u_x(100) = α·(5000 − 25/3) = 0,0599 mm, σ_vM ≈ 0 innen und an der Stirnkante ≤ 0,5 % von E·α·ΔT) und
  TH8_Stab_gesperrt_Temperaturgefaelle (längs gesperrt, ΔT(y) = 100·(1 − y/10) K: σ_xx(y) = −E·α·ΔT(y) bei y = 2/5/8 mm, σ_yy = 0) –
  Gruppe Präzise, `"netz": {"h_max": 5.0}`, Toleranz ±1 % (σ_vM/σ_yy auf E·α·ΔT bezogen ±0,5 %), gleiche Sollwerte wie TH7R/TH8R. Erzeugt von
  `tests/erzeuge_faelle_tm4.py`, Bilder `tests/bilder_tm4.py`. Erster Lauf 10.11.2026 (`--case`): 4/4 und 4/4, je Fall ~4 s.
  Tests `tests/test_tm4.py` (ccx, gui_like, ~25 s) und `tests/test_tm4_bericht.py` (GUI offscreen, Bericht/Export/Vergleich/Prüfliste).
* **Rapid: Wärme an Kontakten, Temperaturfeld in der Wärmedehnung (TR2, v5.3.29):** TH6R/TH6bR/TH6cR (wie TH6/TH6b/TH6c,
  Rapid-Gruppe, Auflösung 100), TH6dR_Zweikoerper_Spalt (Spalt 0,05 mm, Kontakt h_c 500 – Fuge wie ohne Spalt),
  TH7R_Stab_frei_Temperaturfeld (Stab 100 mm, ΔT(x) = 100·(1 − x/100) K, gleitend y/z = 0, Bettung 10 N/mm³ auf x = 0:
  T(50) = 73 °C, u_x(100) = α·(5000 − 25/3) = 0,0599 mm, σ_vM ≈ 0 innen und an der Stirnkante ≤ 0,5 % von E·α·ΔT; Auflösung 200),
  TH8R_Stab_gesperrt_Temperaturgefaelle (längs gesperrt, ΔT(y) = 100·(1 − y/10) K: σ_xx(y) = −E·α·ΔT(y) bei y = 2/5/8 mm,
  σ_yy = 0; Auflösung 100). Toleranz ±1 % (σ_vM/σ_yy auf E·α·ΔT bezogen). Messgrößen `fuge_*` jetzt auch in `run_case`.
  Erzeugt von `tests/erzeuge_faelle_tr2.py`, Bilder `tests/bilder_tr2.py` (Temperatur + Spannung). Erster Lauf 10.11.2026
  (`--case`): 35/35, je Fall 7–8 s; W1–W4 unverändert 13/13. Test `tests/test_tr2.py` (gui_like, 28 Prüfungen, ~12 s).

* **Strahlung und Wärmequelle (TM6, v5.3.31):** TH10_Stab_Strahlung (Stab 100 × 10 × 10 mm, λ 5 W/(m·K), 300 °C an x = 0, Strahlung ε 0,8 an
  die Umgebung 20 °C bei x = L: Bilanz λ(T₁ − T₂)/L = ε·σ·(T₂,K⁴ − T∞,K⁴) → T₂ = 242,5405 °C, q = 2,873 kW/m², Handrechnung als Nullstelle,
  σ = 5,670·10⁻¹¹ mW/(mm²·K⁴), Doku 60 V9) und TH11_Stab_Waermequelle (λ 50, beide Enden 20 °C, Quelle 5 W im Bauteil: q_v = 0,5 mW/mm³,
  T_max = T_s + q_v·L²/(8λ) = 32,5 °C, T(25) = 29,375 °C, je Fläche −2,5 W, Quelle +5 W, Doku 60 V11) – Exact (Gruppe Präzise, `"netz": {"h_max": 5.0}`,
  Toleranz ±1 %) und Rapid `TH10R_Stab_Strahlung`, `TH11R_Stab_Waermequelle` (Auflösung 200, Toleranz ±2 %). Projektdatei der Quelle: `"waerme": {"quellen": {"0": 5000.0}}` (mW).
  Erzeugt von `tests/erzeuge_faelle_tm6.py`, Bilder `tests/bilder_tm2.py`/`tests/bilder_tr1.py` mit der Fall-ID (Oberfläche: `tests/bilder_tm6.py`).
  Erster Lauf 10.11.2026 (`--case`): 5/5, 5/5, 5/5, 5/5, größte Abweichung Exact 0,0008 %, Rapid 0,006 %; je Fall 5 s (Exact) bzw. 8 s (Rapid).
  Test `tests/test_tm6.py` (ccx + gui_like, 79 Prüfungen, ~15 s).

* **Wärmeabfuhr an Luft als Standard (TW1, v5.3.36):** alle Literaturfälle TH1–TH13 (Exact und Rapid) stehen mit `"waerme": {"luft": {"aktiv": false}}` ausdrücklich
  wärmedicht in der Falldefinition (Handrechnungen ohne Luft); Sollwerte und Toleranzen unverändert, einzeln mit `--case`: 143/143 Messgrößen in beiden Modi (233 s). Neuer Test
  `tests/test_tw1.py` (45 Prüfungen, ~26 s; ccx + gui_like + GUI offscreen): Standardwerkstoff, Datenmodell und Auswahl der freien Flächen, Modellbaum, Speichern/Laden,
  Kühlrippe mit Luft gegen Handrechnung in Rapid und Exact (≤ 0,03 % von θ_b), Baugruppe Rapid gegen Exact (0,7 %), „wärmedicht“ = überall 70 °C, ein Knopf „Temperatur“, Rapid ohne E(T)
  (−41 %). Erzeuger der Falldateien setzen die Luft aus (`tests/erzeuge_faelle_tm*.py`, `tr2`).

* **Referenzfälle aus der Literatur (TM7, v5.3.32):** `TH12_NAFEMS_T4` / `TH12R_NAFEMS_T4` (NAFEMS T4: Platte 0,6 × 1,0 m, λ 52, 100 °C an y = 0, x = 0 wärmedicht,
  Konvektion h 750 an 0 °C an x = 0,6 und y = 1,0; veröffentlicht 18,3 °C am Punkt E, Reihenlösung 18,2538 °C; Messgrößen: E, Isolierkante,
  Plattenmitte, Wärmestrom 102,87 W, Bilanz; Exact `"netz": {"h_max": 10.0}` Toleranz ±1 %, Rapid Auflösung 200 Toleranz ±2 %) und
  `TH13_NAFEMS_Hohlzylinder` / `TH13R_NAFEMS_Hohlzylinder` (NAFEMS BMTTA(S) Nr. 15 (iii): r 20 … 100, Höhe 140 mm, 0,5 MW/m² auf der Innenfläche z 40 … 100,
  Rest 0 °C, 90°-Ausschnitt; veröffentlicht 59,82 °C bei r = 40, z = 40; Messgrößen G, Wärmestrom 942,48 W, Bilanz; Exact `h_max` 5, Rapid Auflösung 140).
  Erzeugt von `tests/erzeuge_faelle_tm7.py`. Messwerte: Doku 60 § 6.1. Abschluss: alle 29 TH-Fälle einzeln mit `--case`, 143/143 grün.


(640 197 lineare Tetraeder). 4 Lastfälle (vertikal, horizontal, diagonal, Torsion), je 2,5 Mio. Voxel, ~20 min.
Letzter Stand: **20 / 20 Kennwerte innerhalb der Toleranz** (Verschiebungen +3…+6 %, Von-Mises-Feld r ≥ 0,995).

| Datei | Inhalt |
|---|---|
| `README.md` | Hintergrund, Modell, Nachbau in einem anderen Programm, Bewertungskriterien, Quellen, Lizenz |
| `export_reference_vtu.py` | Referenzergebnisse als VTU für ParaView |

Spannungen werden erst > 5 mm von den Bohrungen verglichen (dort ist die Referenz durch starre RBE2-Spinnen singulär).

### Regressionstests im 1-Klick-Test
`run_validation.py` führt zusätzlich jedes `tests/test_*.py` als Fall `TEST_<Datei>` aus (eigener Prozess) und übernimmt
jede Zeile `PASS|FAIL Name | Info` als Prüfung (Soll „bestanden“, Ist = Info-Text). Der Name vor ` | ` bleibt von Lauf zu
Lauf gleich (Verlauf/Trend in `HISTORY.md`), der Info-Text enthält die Messwerte. Ein Testskript gilt als vollständig,
wenn es mit `ALLE TESTS OK` (oder `FEHLER`) endet. **Nachrechnen mit feinerem Netz (ab v3.7.1):** Liegt eine Messgröße eines Validierungsfalls
außerhalb der Toleranz, rechnet die Suite den Fall eine Stufe feiner nach (Stufen der App: 0,1 / 0,3 / 1 / 2,5 / 5 Mio.
Voxel, je mindestens 1,3× mehr Voxel; `--case ID --res N`), bis alles in der Toleranz liegt oder die feinste Stufe
gerechnet ist. Gezählt und bewertet wird nur der Originallauf; in REPORT.md und HISTORY.md stehen die Abweichungen als
„Original (1. Nachrechnung) (2. Nachrechnung) …“, dazu eine Tabelle der Netze und Zeiten. Außerdem notiert die Suite je
Fall die **Hinweise der App** und je Spannungs-Messgröße den **Fehlerschätzer** (`est` in history.jsonl) – zur
Bewertung der Warnungen ([32](32_warnungen.md) § 9). Bricht es vorher ab, kommt ab v3.7.0 die Prüfung „Testskript
vollständig durchgelaufen“ als **Fehlschlag** hinzu (Info: letzte Fehlerzeile) – vorher sank in diesem Fall nur die Zahl
der Messgrößen (z. B. 274 statt 300), und der Abbruch fiel in der Summe nicht auf. **Neue Prüfungen** in den Testskripten immer über `check(name, bedingung, info)`
ausgeben; neue Testskripte `tests/test_<name>.py` werden automatisch aufgenommen. **Abschlusszeile (Q3):** der Läufer erkennt das Ende eines Testskripts an der *letzten* Zeile aus einer festen Liste (`run_test_script` in `validation/run_validation.py`: `ALLE TESTS OK`, `ALLES BESTANDEN`, `ALLE PASS`, `ERGEBNIS: ALLE BESTANDEN`, `GESAMT: BESTANDEN/PASS/ALLE PASS/FEHLER/FAIL`, `Gesamt: OK`, `FEHLER`); jede andere Abschlusszeile gilt als „nicht vollständig durchgelaufen“ (so waren `test_step_export` und `test_darstellung` nur in der Suite rot, obwohl alle Prüfungen bestanden). Neues Testskript → eine dieser Zeilen verwenden.

## Tests (`tests/`)

**Rechenweg wie im GUI (ab v3.10.0, Vorgabe Anwender: „die Tests sollen immer so laufen, wie sie auch im GUI laufen
würden, müssten also die gleichen Ergebnisse liefern“).** Die Validierungs-Suite und die GUI-Tests (`test_ui`,
`test_saveload_gui`, `test_geometry_edit`, `test_kontakt_oberflaeche`, GUI-Teil von `test_warnungen`) rechnen über
`MainWindow`. Alle Tests, die direkt am Solver rechnen, nutzen `tests/gui_like.py`, das den Aufruf des Programms
nachbildet: Geometrie als STEP → `load_step_parts`; Flächen = echte B-Rep-Flächen (`face_to_polydata`, `face_entries`,
`part_idx` wie `MainWindow.add_bc`); `create_voxel_mesh(partial_cells=True,
part_meshes=…)`; `WarpSolver(use_cut_cells=True, cad_mesh=…, cad_parts_meshes=…, contact_meshes=…)`. Vorher rechneten
sie teils ohne Randzellen, ohne CAD-Netz, mit PyVista-Quadern als Bauteil und dünnen Hilfsquadern als Flächen.
Bei der Umstellung fielen zwei Programmfehler auf, die nur auf dem GUI-Weg auftreten (behoben), und eine Prüfung, die
nur mit der Abkürzung bestand ([33](33_entscheidungen_messwerte.md)):

| Prüfung | alter Test (Abkürzung) | GUI-Weg vorher | GUI-Weg nach der Korrektur |
|---|---|---|---|
| freie Schraube, Vorspannung 10 kN | −0,0364 mm (kürzer) | **+2,04 mm (länger)**, Skalierung −55 | −0,0377 mm (exakt σ₀L/E = −0,0379) |
| Modell ohne Lager | „nicht konvergiert“ | **„konvergiert“** nach 267 It., u = 3,5·10¹⁰ mm | „nicht konvergiert“ + Fehlermeldung |
| Lochplatte r = 20 Voxel, Maximum am Bogen | 30,95 MPa (feine STL-Tessellierung) | 31,08 MPa > Grenze 31,0 | **bleibt rot** (31,08 MPa): Ursache ist die gröbere Anzeige-Tessellierung des Programms; ein feineres Rechennetz wurde versucht und verworfen ([20](20_geometrie_import_voxelisierung.md)). v4.2.8: Maximum liegt glatt am Scheitel auf der Symmetrieebene, keine Kerbspitze – Grenze, siehe „Rote Fälle und Grenzen“ |

Übrige Werte gleich oder besser (Kragbalken 2 Voxel σ 29,98 → 30,00 MPa, 20 Voxel 29,983 → 29,998 MPa; Kontakt σzz in B
−99,84 → −100,00 MPa; ν = 0,49: 19 → 20 Iterationen). Interne Größen (z. B. Lastvektor einer Randbedingung) werden über
Wrapper um Solver-Methoden bzw. die neuen Ergebnisfelder `applied_load`, `applied_moment`, `nodal_forces` gelesen –
nicht über einen anderen Rechenweg.

| Datei | Inhalt |
|---|---|
| `test_saveload_gui.py` | End-to-End über die echte GUI (offscreen, temporärer Ordner): Baugruppe Platte + Bolzen (getrennte Bauteile, automatisch erkannter Verbund-Kontakt), Fest, Kraftvektor, Druck auf Bohrung, Schraubenvorspannung; Lösen; alle 24 Ergebnisgrößen anzeigbar; S1 ≥ S2 ≥ S3; Speichern (Projektordner, Modellkopie, Variante, Hashes); Bearbeiten; Hervorhebung der angeklickten Randbedingung (gelb, übrige blass, Wechsel/Auswahl aufheben/Tabwechsel stellen zurück); Laden (Material, Auflösung, Schwerkraft, Cut-Cells, part_idx, identisches Ergebnis); erneutes Speichern; nur Ergebnis; Vergleich; doppelt laden; verschobener Ordner; Variante laden; Löschen; Neu. Ausgabe `PASS …` je Prüfung, am Ende `ALLE TESTS OK` |
| `test_bc_arten.py` | (v4.3.0, A1/M1) Feste Kennungen `bc["art"]` ([11](11_randbedingungen.md) „Kennungen“): jeder Menüeintrag von Last- und Lagerdialog → genau eine Kennung (mit und ohne Punkt-/Kantenangabe), Menütexte = Tabelle `TEXTE`, `anzeige_text` in drei Einheitensystemen, unbekannter Text → Ausnahme mit Text, alle 36 Projektdateien, Anlegen → Speichern → Laden (alle Arten), Altprojekt ohne `art`, unbekannter Text/Kennung/Widerspruch → Meldung, Bearbeiten, 8 Projekte über die Oberfläche geladen (40 Prüfungen, ohne GPU-Rechnung) |
| `test_gelenk.py` | Gelenk (Paket G4, [11](11_randbedingungen.md)): Balken eingespannt – Gelenk (Durchbiegung, Gelenkkraft 3qL/8, Gelenkmoment 0, Kräftegleichgewicht), Referenzpunkt automatisch, Achse y = Punktgelenk, Achse z = beidseitig eingespannt, Achse aus der Bohrung, Lastfall-Zwischenspeicher, Altprojekt Pinned = Fest, zwei Gelenke ohne weiteres Lager (17 Prüfungen) |
| `test_rp1.py` | Fernpunkt (RP1, [11](11_randbedingungen.md)): Kennung und Prüfung der Sperrung, echter Lagerdialog (Häkchen, Werte, Punkt, Fehlermeldungen, Kugel im 3D-Bild), Prüfliste (Wert zählt als Last), Eigenschaftsfeld, Rückgängig, Speichern/Laden, Rapid: alle sechs gesperrt = Fest, nur Drehung y frei = Gelenk Achse, Absenkung mit zwei Lastschritten, frei bewegliches Bauteil → Meldung, gedrehtes Gitter; nachgiebige Anbindung (Rapid und Exact gegen Handrechnung, weicher als starr, Meldung frei beweglich, Absenkung); Exact: *RIGID BODY, Fernpunkt = Gelenk Achse (40 Prüfungen, 24 s) |
| `bilder_rp1.py` | Vorführung im sichtbaren Fenster (RP1): echter Dialog, Rechnung aus dem Fenster gegen Handrechnung, Anbindung nachgiebig, RP1–RP4 im Fenster und P31–P34 Exact mit Bild je Fall-ID (7 Prüfungen, 52 s) |
| `test_warnungen.py` | Hinweise zum Ergebnis ([32](32_warnungen.md)): Innenkanten-Erkennung (Quader, Stufe, Bohrung, Radius 2 mm bei Voxel 1/4 mm); über die echte GUI (offscreen) Winkel mit scharfer Innenkante, festem Lager und Zapfen → Innenkante, Lagerrand, Punktlast, Maximum an Singularität, Baum, Markierungen, Hervorhebung, Re im Projekt; Re = 1 MPa → Streckgrenze; E = 10 MPa → große Verformung; Kontakt (Solver): Kraftsumme roh = Normalkraft, Knotenfeld roh, roh ≥ geglättet, Breite 10 mm ± 1 Voxel, Hinweis bei schmaler Zone. `ALLE TESTS OK` |
| `test_ui.py` | (v3.8.0) Bedienoberfläche über die echte GUI (offscreen) am Fall K3 ([34](34_ui.md) § 8): Leiste je Tab, Icons, Tastenkürzel; Schrittleiste; zuletzt geöffnet (temporäre INI-Datei); Voxelzahl eintippen; Schwerkraft als Last ohne Fläche (Baum, Eigenschaften, Entf); Ressourcen und Statusleiste; Ergebnisart zweistufig; Min/Max (Wert und Lage = Extrem der Fläche, mit Schnitt, aus, nur in der Auswertung); Kontaktstatus; Warnung bei der Spannungsunsicherheit; Streckgrenzen-Ampel; Einstellungsmenü, Theme. `ALLE TESTS OK` |
| `test_units.py` | (v4.2.27, F16) Einheitensystem der Oberfläche ([03](03_bedienung.md#einheiten-ab-v4227-f16)): Modul `src/units.py` (Faktoren, Rundung 5 kN = 5000 N, Beschriftung, Ergebnisnamen), Eingabewege im Meter-System (Kraftangriff, Bettung, Gelenk, Material, Lastfalltabelle, Eigenschaftsformular) mit Rundlauf nach mm, N, MPa, Baumbeschriftung, Projekt speichern → laden in beiden Systemen, altes Projekt ohne `units`, und ein kleines gerechnetes Ergebnis (Farbskala GPa/m, Spiegelfelder, Ampel, Min/Max-Schild, Rückkehr in den Standard). `GESAMT: ALLE PASS` |
| `test_result_export.py` |Variantenablage Format 2 ([29](29_ergebnis_export.md)), ohne Solver (Felder synthetisch auf echten Voxelnetzen mit Cut-Cell-Randschicht): Kodierung (Fehler ≤ ½ Schritt, NaN, 64-Bit, leer), Belegung und Dreiecksnetz exakt, Hauptwerte (Formel = eigvalsh); Speichern nur Verschiebung + Spannungstensor, Laden (Netzgröße, Knotenwerte, Maxima wie Fläche aus dem Original), Schnitt (auch verformt), geteilte Geometrie und Aufräumen; Vorspannung → Dehnung mitgespeichert; Baugruppe mit zwei Werkstoffen und Kontakt; Format 1 lesbar; Verfeinerungsbudget; (v3.7.1) Schnitt im Vergleichsfenster über die echte GUI (offscreen) mit Format 2 und Format 1: Knöpfe wie im Hauptfenster, Werkzeug in jeder Ansicht, Ebene mittig, Blickrichtung bleibt, Pfeil mit echten Mausereignissen greifen und ziehen (Kamera dreht nicht), GPU-Vorschau beim Ziehen und zweites Werkzeug folgt, exakter Neuschnitt beim Loslassen, schräge Ebene, „bearbeiten“ aus, Schnitt aus. Ab v4.2.13 zusätzlich: facettierte Tasche (Kantenkette), Markierungen und Schnitt in der verformten Lage (Überhöhung 40), Lagerrand bei Fest/Gelenk/Zylinder/Gleitend/gebettet an Quader und Keil. `ALLE TESTS OK` (Stand G5: eine Zeile rot, „Rand des festen Lagers“, offen seit G3) |
| `test_modell_austausch.py` | (v4.2.13) Flächenabgleich mit Gesamtbewegung ([16](16_modell_austausch.md)), CPU: unverändert, Verschiebung, Drehung 35° + Verschiebung, Bewegung + geänderte Bohrung, nur Bohrung verschoben, Schalter. `GESAMT: PASS` |
| `test_kontaktbreite.py` | (v4.2.13) Breite der Kontaktzone ([32](32_warnungen.md) § 8), CPU: Streifen, Kreis, Halbzylinder, Ring, Ring um schräge Achse. `GESAMT: PASS` |
| `test_kontakt_knoten.py` | (v3.7.0) Kontakt-Kopplung je Knoten ([25](25_kontakt.md) § 13), CPU ohne Solver: Gewichte je Punkt summieren sich zu 1, Fläche erhalten, Knotenflächen innen/Rand/Ecke = h², h²/2, h²/4 (Rechteck 10 × 6 Voxel), gekrümmte Fläche (Zylinder, 3 Voxelschichten) ohne zwei Kopplungspunkte am selben Ort, dünne Wand (Ober-/Unterseite) und zwei Kontaktdefinitionen getrennt. `ALLE TESTS OK` |
| `test_submodell.py` | (v3.11.0) Python-Schnittstelle und Submodell am Fall H3 über das echte Programm ([37](37_python_schnittstelle.md), [38](38_submodell.md)): laden, lösen, Wert am Punkt (−12,93 % wie die Validierung), Maximum an der Bohrung, Schnittkraft 500 N, Submodell ±5 % (−0,04 %), 2 Schnittflächen/3 Lager, Variante gespeichert, doppelte Kraft → doppelte Spannung. `ALLE TESTS OK` |
| `test_contact.py` | Kontakt am Solver, Rechenweg wie im GUI (`gui_like`, Würfel als STEP-Baugruppe), analytisch: zwei Würfel reibungsfrei unter Druck (Kraft, σ, Stauchung, Druck, Konvergenz), Zug (Kontakt öffnet), Verbund unter Zug, Spalt 0,05 mm schließt sich, Reibung Haften (Reibkraft = Querkraft) und Gleiten (μ·N). `ALLE TESTS OK` |
| `test_geometry_edit.py` | Geometrie anpassen ([18](18_geometrie_anpassen.md)): alle sechs Operationen direkt (Volumen exakt, Flächenzuordnung, z. B. Deckfläche wandert auf z = 8, verschobene Bohrung an der Zielstelle, Fehlermeldung bei zu tiefem Abtragen); Ablauf über die GUI (offscreen): Hover-Hervorhebung, Rechtsklick ohne Zoom, Bohrung per Rechtsklick (alle Teilflächen) wählen und verschieben, Strg+Rechtsklick (mehrere), Stirnfläche aufdicken, Kante per Rechtsklick verrunden (echte Mausereignisse über den Interaktor), Rückgängig, Randbedingungen folgen der Geometrie, Übernehmen (3 BCs auf den richtigen Flächen, Voxelnetz/Ergebnis verworfen, STEP abgelegt, Volumen), neu vernetzen und lösen; Testteil mit in Hälften geteilten Flächen (`ShapeUpgrade_ShapeDivideClosed`): Teilflächen von Fase und Radius, Bohrungsmerkmal, Bohrung samt Fase verschieben (Drehkörper), drei Fasenarten (Volumen exakt), Randkanten, Tangentenkette, im Fenster Rechtsklick auf Fasenhälfte/Bohrung/Bohrungswand und Fase über das Werkzeug; Bohrung mit Druck-BC löschen → Prüfdialog, per Maus bedient (Hover, Rechtsklick ändert Auswahl, kein Zoom); danach Setup-Tab und Flächenwahl per Rechtsklick im Hauptfenster. `ALLE TESTS OK` |
| `test_solver_konvergenz.py` | Konvergenz für ν = 0,3 / 0,4 / 0,45 / 0,49 / 0,499 (Iterationsgrenzen 20 / 30 / 40 / 80 / 250, gemessen v3.0.3: 9 / 12 / 16 / 34 / 100, v3.1.0: 7 / 7 / 8 / 19 / 55), Chebyshev-Intervall: geschätztes λ_max ≥ unabhängige Messung (60 Schritte Potenzmethode), Jacobi-Dämpfung der gröbsten Ebene stabil (ω·λ_max < 2), Kragbalken mit 8 Voxeln über die Höhe ±3 % zur Balkentheorie ([26](26_elementgenauigkeit_locking.md)). `ALLE TESTS OK` |
| `test_genauigkeit.py` | (v3.3.0) Element mit inkompatiblen Moden: symmetrisch, 6 Starrkörpermoden, Patch-Test (auch in angeschnittenen Cut-Cells, Taylor-Korrektur), weicher in Biegung als HEXA8; Kragbalken mit 2 Voxeln über die Höhe: Durchbiegung ±3 %, Biegespannung ±2 %; mit 20 Voxeln Biegespannung ±0,5 %; Wandstärken-Hinweis bei 2, keiner bei 6 Voxeln ([26](26_elementgenauigkeit_locking.md), [28](28_genauigkeit_ausbau.md)). `ALLE TESTS OK` |
| `locking_benchmark.py` | **kein** Regressionstest (Name beginnt nicht mit `test_`, läuft nicht in der Suite): Locking-Messung, `--ziel` prüft die Ziele für das Element (seit v3.3.0 bis auf ν = 0,49 / 2 Voxel erfüllt) |
| `genauigkeit_konvergenz.py` | **kein** Regressionstest: Validierungsfälle mit 0,5× / 1× / 2× Auflösung (`--faelle`, `--faktoren`), `--root` rechnet einen anderen Programmstand zum Vergleich (alt gegen neu); Ausgabe Tabelle + JSON ([28](28_genauigkeit_ausbau.md)) |
| `test_solver_physics.py` | Solver, Rechenweg wie im GUI (`gui_like`): Schwerkraft-Summe, Drehmoment (keine Resultierende, Mx = T), Schraubenvorspannung (freie Schraube wird um σ₀L/E kürzer), Baugruppe mit Verbund = ein Bauteil (±1 %), ungelagert → nicht konvergiert, Lagerarten, Verschiebungsvorgaben, Starrkörperverschiebung 100 mm (Spannungen gleich), Lochplatte; ab v3.10.0 Zylinderlager (Rohr ohne Symmetrieebenen gegen Lamé und gegen Symmetrieebenen), Lagerlast (Resultierende, belastete Hälfte, cos-Verteilung), Remote-Last (Resultierende, Moment, Biegespannung), Schnittkräfte (N, Q, M_b, M_t ±1 % an drei Schnitten) |
| `Lochplatte.json`, `Testfile_Komplex.json` + STEP | Beispielprojekte zum manuellen Testen (fein aufgelöst; für schnelle Tests Kopie mit kleinerer Auflösung verwenden) |

`src/test_beam.py` wurde in v4.2.3 entfernt (veralteter früher Test, alte API).

### pytest und Linter (M12, ab v4.2.3)
* `tests/conftest.py` sammelt jedes `tests/test_*.py` als **einen** pytest-Fall ein und startet das Skript unverändert in
  einem Unterprozess (offscreen). Fehlschlag bei Exit-Code ≠ 0, einer Ausgabezeile mit `FAIL` am Anfang (auch eingerückt, `[FAIL]`), der Zeile
  `FEHLER` oder wenn das Skript keine einzige `PASS`-Zeile ausgibt (v4.2.4); Skripte,
  Sollwerte und Toleranzen sind unangetastet. `locking_benchmark.py` und `messung_*.py` sind Messungen und gehören nicht dazu.
* Marker: `gpu` (Standard), `cpu` für `CPU_SKRIPTE` in `conftest.py`. `pytest -m "not gpu"` läuft ohne GPU
  (Stand 18.10.2026, v4.2.10: 3 Fälle `test_kontakt_knoten`, `test_p3c`, `test_result_export`, alle grün, 11 s).
  `test_lastfaelle.py` und `test_submodell.py` rechnen über `fem_api.Projekt.loese()` mit dem GPU-Solver und sind
  seit v4.2.10 als `gpu` markiert (vorher fälschlich `cpu`). Die GPU-Fälle (16) wurden nicht neu gelaufen – die Suite
  `validation\run_validation.py` bleibt maßgeblich und schreibt das Protokoll.
* Testgeometrie: `.gitignore` nimmt `tests/*.step` und `tests/*.stp` aus (v4.2.10), damit `beispiele/lochplatte/Lochplatte.json`
  (verweist auf `Lochplatte_model.step`) im frischen Klon funktioniert.
* **Automatische Tests auf GitHub (CI1, 04.11.2026):** `.github/workflows/tests.yml` läuft bei jedem Push und jeder
  Pull-Request (nicht bei reinen Doku-Änderungen) auf einem Windows-Läufer. Ablauf: Python 3.12 + `requirements-dev.txt`,
  CalculiX 2.23 aus conda-forge (nur für den Lauf, `FEM_CCX` zeigt darauf), dann
  1. `ruff … --select E722,F821` (bricht bei Fund ab; Stand 0 Funde),
  2. `ruff` mit den Projektregeln nur als Bericht (F401/F841-Altlast, Stand 04.11.2026: 149 + 33 Funde, bewusst nicht
     blockierend, bis sie bereinigt ist),
  3. `pytest -ra`: Marker `cpu` (22 Skripte seit TS1) und `ccx` (`test_praezise`, `test_netz_praezise`: Exact mit ccx/Gmsh, ohne GPU).
  **GPU-Fälle (Marker `gpu`) laufen auf GitHub nicht** (kein GPU-Läufer): `conftest.py` überspringt sie, wenn `nvidia-smi`
  keine GPU findet (oder `FEM_KEINE_GPU=1`), mit dem Grund „übersprungen: keine GPU“; die Zusammenfassung im Lauf
  (`.github/ci_zusammenfassung.py`) nennt ihre Zahl ausdrücklich. Das ist kein Lockern: auf dem Rechner mit GPU laufen sie
  **Erster vollständiger Lauf (04.11.2026, Windows-Läufer, ganzer Auftrag 8 min, pytest 303 s):** 9 bestanden, 49 übersprungen
  (keine GPU), **1 rot: `test_startpruefung`** – `FAIL Prozess ohne Endmarke (os._exit): 'unerwartetes Ende'` (66 PASS, 1 FAIL);
  lokal grün. Vermutung (nicht belegt): `protokoll.fruehere_abstuerze` übergeht die Sitzung, weil `psutil.pid_exists` für die
  schon beendete Prüf-PID auf dem Läufer wahr ist (PID-Wiederverwendung). Test nicht gelockert, bleibt rot bis zur Klärung.
  `test_praezise` und `test_netz_praezise` bestehen mit CalculiX aus conda-forge.
  unverändert, und die Suite `validation
un_validation.py` bleibt maßgeblich. Lokal derselbe Umfang:
  `venv\Scripts\python.exe -m pytest -m "cpu or ccx"`. Zeitlimit je Skript auf GitHub 900 s, Auftrag 25 min.
* **Testart und gemeinsamer Leser (TS1, 06.11.2026):** Jedes `tests/test_*.py` nennt im Kopf (erste 15 Zeilen) `# testart: cpu|gpu|ccx|schwer`; fehlt die Zeile, bricht `pytest` beim Einsammeln ab. cpu = läuft ohne CUDA und ohne ccx (GitHub rechnet es), ccx = braucht CalculiX/Gmsh, gpu = braucht die NVIDIA-Karte, schwer = GPU und sehr lang (zusätzlich gpu). pytest-Hülle und Suite starten jedes Skript über `tests/testhelfer.py` und lesen die Ausgabe mit `tests/testauswertung.py`: rot bei FAIL (auch eingerückt), Exit-Code ≠ 0, „Traceback“ auf stderr (der Helfer macht Ausnahmen in Qt-Slots/Threads zur FAIL-Zeile), fehlender Schlussmarke oder weniger Prüfungen als in `validation/testzahlen.json` (letzter voller Lauf). Auslassungen melden Skripte als `SKIP <Name> | <Grund>`; sie zählen nicht als bestanden und stehen in der CI-Zusammenfassung und im Suite-Bericht. Auf GitHub gilt `FEM_CCX_PFLICHT=1`: ein fehlender Rechenkern ist ein FAIL. Ein Absturz beim Beenden nach vollständiger, grüner Ausgabe wird einmal wiederholt und vermerkt. Teilläufe der Suite (`--only`) schreiben `validation/REPORT_teil.md`; `REPORT.md` bleibt der letzte volle Lauf. Selbsttest: `tests/test_testauswertung.py`.
* `ruff` (Konfiguration in `pyproject.toml`) prüft nur: nacktes `except` (E722), unbenutzte Importe (F401) und Variablen
  Stand 15.10.2026: E722 0, F821 0, F401 50, F841 12 (nur berichtet, nicht massenhaft geändert; in v4.2.3 stand
  irrtümlich 13).

## Empfehlung bei Änderungen
* GUI/Speichern/Anzeige geändert → `tests/test_saveload_gui.py`
* Varianten, Vergleichsfenster, `field_mapping` (Fläche/Verfeinerung), `derive_fields` geändert → `tests/test_result_export.py`, `tests/test_saveload_gui.py`
* Hinweise zum Ergebnis, Werkstoffdialog, Kontakt-Ausgabe geändert → `tests/test_warnungen.py`, `tests/test_contact.py`
* Solver/Randbedingungen geändert → `tests/test_solver_physics.py` und `Solver_Validierung.bat`
* Bedienung, Lastdialog, Lastschritte, Moduswechsel, Speichern/Laden geändert → `tests/test_ablauf_anwender.py` (WT1, Standard a,c,d,f ≈ 2 min, sichtbares Fenster, Bilder in `screenshots/ablauf/`); mit `--voll` zusätzlich Schnapphaken P18 und Kleiderhaken in beiden Modi (≈ 84 min), Testart `schwer`
* Geometrie anpassen / Flächenabgleich / Modell-Austausch geändert → `tests/test_geometry_edit.py`, `tests/test_saveload_gui.py`
* Element, Multigrid-Glätter oder Werkstoffgesetz geändert → `tests/test_solver_konvergenz.py`, `tests/test_genauigkeit.py`, `tests/locking_benchmark.py`
* Spannungsrückgewinnung, Lastaufbringung oder Lager geändert → `tests/genauigkeit_konvergenz.py --root <alter Stand>` (alt gegen neu, mehrere Auflösungen)
* Kontakt/Multigrid/Baugruppen geändert → `tests/test_contact.py`, `tests/test_saveload_gui.py`, Fälle K3–K6 und T08
* größere Solver-Umbauten → zusätzlich Referenzhalterung
