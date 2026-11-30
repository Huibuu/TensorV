# 51 – Präzisionsrechnung (Tet10-Netz aus Gmsh, Rechenkern CalculiX `ccx`)

[← Hauptdokument](00_INDEX.md)

**Stand: lineare Präzisionsrechnung (PR2, v5.1.0)**, § 2–5. Paket `src/praezise/` (Auftrag, Geometrie, Vernetzer,
.inp, Prozess, Ablauf, .frd) mit `tests/test_praezise.py`, Aufruf ohne Fenster `fem_api.praezise_rechnen`, Suite-Fälle
P1–P4 (`"modus": "praezise"`); Anbindung an die Oberfläche folgt (PR7).
Machbarkeit (PR0, v5.0.0): § 1, Messskript `tests/messung_praezise_machbarkeit.py`, Ergebnisse je Teil in
`rechenkern/messung/<teil>.json` (lokal, nicht im Repository). Versuche mit allen Zahlen: Doku
[33](33_entscheidungen_messwerte.md) „PR0“, „PR1“. Lizenzlage: Doku [50](50_lizenzen.md).

Ziel laut Plan V5 § 1.3: zweiter Rechenmodus neben der Voxelrechnung. Das Voxelergebnis steuert die Netzfeinheit,
gerechnet wird auf einem Tet10-Netz der B-Rep-Geometrie mit CalculiX (eigener Prozess). Vollwertig heißt: Kontakt mit
Reibung, Plastizität mit Kennlinie, Hyperelastik, große Verformungen, Lastschritte.

## 1. Machbarkeit (PR0)

### 1.1 Ergebnis in Kürze – Pflichten für den Entscheid N2

| Nr | Pflicht | Grenze | gemessen | Ergebnis |
|---|---|---|---|---|
| 1 | Lamé σθ innen (T03) | ±1 % | 0,00 % am Messpunkt, alle 1 463 Innenknoten −0,5…+0,5 % (h = 1,5 mm, 114 000 FHG) | **bestanden** |
| 2 | H3 Kerbspannung σxx | ±5 % | +0,7 % (219 000 FHG); Gegenprobe ν = 0: −0,4 % | **bestanden** |
| 3 | Hertz p₀ (K4, Kontakt Fläche-zu-Fläche) | ±5 % | +1,31 % (Kontaktkraft +0,01 %) | **bestanden** (aber 868 s) |
| 4 | J2-Plastizität mit Kennlinie, Zugstab | ±2 % | +0,08 % (σ 367,33 gegen 367,04 MPa) | **bestanden** |
| 5 | Elastomer einachsig (Neo-Hooke, Mooney-Rivlin, λ = 2) | ±2 % | ≤ 0,01 % bei allen 8 Varianten (D₁ 0,2…0,0002) | **bestanden** |
| 6 | 200 000 FHG linear < 30 s (Netz + Rechnung + Lesen) | 30 s | H3 219 000 FHG **14,6 s**; Lochplatte 194 000 FHG 14,2 s (Delaunay) bzw. 167 000 FHG 10,5 s (HXT) | **bestanden** |
| 7 | Installation ohne conda | – | `pip install gmsh`; ccx = 1 exe + 9 DLLs (53 MB) aus conda-forge-Paketen, nur entpackt | **bestanden** |
| 8 | Flächenzuordnung eindeutig | – | 8 von 8 Geometrien (bis 481 Flächen), Abweichung ≤ 6·10⁻¹³ | **bestanden** |

**8 von 8 Pflichten bestanden.** Ein Rückfall (GetFEM über conda, NGSolve per pip) ist nicht nötig.
Offen bzw. Risiko für die folgenden Pakete: Reibkontakt mit Schraubenvorspannung (§ 1.5), Rechenzeit bei Kontakt
(§ 1.4 Hertz, § 1.6), gelegentlich flache Tetraeder aus HXT (§ 1.6), kein schneller direkter Löser außer SPOOLES (§ 1.2).

### 1.2 Bezug: Gmsh und CalculiX für Windows 64 bit

**Gmsh:** `pip install gmsh==4.15.2` (Rad `gmsh-4.15.2-py2.py3-none-win_amd64.whl`, 42,2 MB, enthält `gmsh-4.15.dll`,
GPL-2.0-or-later mit Ausnahme). Keine weitere Installation. Nach Doku 50 § 2.1 läuft Gmsh im fertigen Programm in einem
eigenen Python-Prozess; das Messskript lädt es zur Messung im selben Prozess.

**CalculiX `ccx` 2.23 – verglichene Bezugsquellen (26.10.2026):**

| Quelle | Dateien | Gleichungslöser | mehrkernig | Lizenz/Quelltext | Befund |
|---|---|---|---|---|---|
| **conda-forge** `calculix-2.23-pl5321h7abefab_8.conda` + 9 Laufzeitpakete, nur entpackt (kein conda) | `ccx.exe` + 9 DLLs, **53 MB** (OpenBLAS 28 MB, gfortran 14 MB) | SPOOLES (mehrkernig), eingebaute iterative Löser | ja (`OMP_NUM_THREADS`, `CCX_NPROC_*`), „Using up to 8 cpu(s)“ | GPL-2.0+ (ccx), BSD (ARPACK, OpenBLAS), GPL-3 mit Laufzeitausnahme (gcc-Laufzeit); Rezept mit **≈ 40 Fehlerkorrekturen** öffentlich, Quelle `dhondt.de` | **gewählt**. Einschränkung (PK2): mit Reibkontakt stürzt der mehrkernige Steifigkeitsaufbau in etwa jedem zweiten Lauf ab → Steifigkeits- und Ergebnisteil einkernig (§ 10.2); sonst 20 von 20 Läufen mehrkernig richtig |
| **MSYS2** `mingw-w64-ucrt-x86_64-calculix-ccx-2.23-1` + Abhängigkeiten (`rechenkern/msys2/`) | `ccx.exe` + **31 DLLs, 73 MB** (PaStiX, StarPU, HDF5, hwloc, Scotch …) | PaStiX 6.4 + SPOOLES | ja | GPL-2.0+, PKGBUILD öffentlich, DLL-Lizenzen Doku 50 § 2.2a | **PaStiX stürzt ab** (Speicherzugriffsfehler beim Faktorisieren, schon bei 8 176 Gleichungen, mit 1 und 8 Threads, alle Scheduler; ohne `SOLVER=SPOOLES` im `*STATIC` ist PaStiX der Standard). Mit SPOOLES: Reibkontakt 9 von 9 Läufen mehrkernig durch (160 s statt 198 s), **aber** Bimetall (Wärmedehnung) 2 von 20 Läufen mit 8 Threads **stillschweigend falsch** (Durchbiegung −171 % bzw. +670 % statt −2,5 %), mit 1 Thread 20 von 20 richtig → **PK2 verworfen** |
| Offizielles Windows-Paket `calculix_2.23_4win.zip` (dhondt.de, Binaries von R. Brzegowy, 62 MB) | `ccx_static.exe` 42 MB (SPOOLES + PaStiX statisch, keine DLL); `ccx_i4/ccx_dynamic` brauchen `mkl_rt.2.dll` (**MKL, nicht zulässig**) | SPOOLES, PaStiX | ja | GPL-2.0+ | `ccx_static`: Reibkontakt 2 von 3 Läufen durch (3. Lauf 0xC0000005, Iteration 33) → wie conda-forge nicht stabil |
| MSYS2 `ccx_i8.exe` (64-bit-Ganzzahlen) | + 7 DLLs, 57 MB | nur SPOOLES (`SOLVER=PASTIX` → Fehler 201) | ja | wie oben | nur für sehr große Modelle interessant |
| Windows-Installer 2.22 (TU Warschau), calculixforwin | Installer bzw. 168 MB-Paket | SPOOLES (MinGW-Build) | – | – | älter (2.22), Server nicht erreichbar bzw. Linux-Paket; nicht weiter verfolgt |
| eigener Build mit PARDISO (MKL) | – | PARDISO | ja | **MKL proprietär** → nach Doku 50 § 2 GPL-heikel | verworfen |
| eigener Build mit PaStiX4CalculiX (Dhondt-Variante) | – | PaStiX (schnell, gemischte Genauigkeit) | ja | frei | Option für später (braucht MinGW-Werkzeugkette), siehe § 1.7 |

Befehle (Ablage `<Programmordner>\rechenkern\`, in `.gitignore`):
```text
curl -LO https://conda.anaconda.org/conda-forge/win-64/<paket>.conda      (10 Pakete, Liste in Doku 33 „PR0“)
tar -xf <paket>.conda   und   tar -xf pkg-<paket>.tar.zst                 (Windows-tar kann zstd)
Library\bin\ccx.exe und *.dll  →  rechenkern\cf\bin\
```
Für Anwender: ein Ordner mit `ccx.exe` und 9 DLLs neben dem Programm, keine Installation, kein conda.
**Seit LZ3 (v5.3.65):** Anwender richten den Rechenkern auf Knopfdruck ein (Frage beim ersten Start, beim Rechnen in Exact,
Hilfe → „Rechenkern einrichten …“): `ccx_static.exe` wird vom Autor geladen, per Prüfsumme geprüft und nach
`%LOCALAPPDATA%\TensorV\rechenkern\bin` gelegt; `finde_ccx` sucht dort nach `rechenkern\bin` im Programmordner
(Doku 50 § 7.8).
(MSYS2-Pakete: `curl -LO https://mirror.msys2.org/mingw/ucrt64/<paket>.pkg.tar.zst`, mit `C:\Windows\System32\tar.exe`
entpacken – Git-Bash-`tar` kann kein zstd; Ablage `rechenkern\msys2\`, nicht verwendet.)

### 1.3 Kette Geometrie → Netz

1. B-Rep der Bauteile (build123d/OCP, wie im Programm geladen) als Verbund in eine `.brep`-Datei schreiben
   (`BRepTools.Write_s`), in Gmsh mit `gmsh.model.occ.importShapes` laden. Mehrere Bauteile bleiben getrennte Volumen
   (nicht verschmolzen) – richtig für Kontakt.
2. **Flächenzuordnung:** je Gmsh-Fläche Schwerpunkt und Inhalt (`occ.getCenterOfMass`, `occ.getMass`) gegen die
   Programmflächen (`ordered_faces` je Bauteil, Nummer wie `model_faces`), gleiches Bauteil über das Volumen.

| Geometrie | Flächen Programm / Gmsh | eindeutig | größte Abweichung (rel.) | Abstand zur zweitbesten | Reihenfolge gleich | Zeit |
|---|---|---|---|---|---|---|
| Lochplatte (`beispiele/lochplatte/Lochplatte_model.step`) | 7 / 7 | ja | 2·10⁻¹⁶ | 0,0071 | ja | 0,06 s |
| Komplex (`beispiele/komplex/Testfile_Komplex_model.stp`) | 95 / 95 | ja | 4·10⁻¹⁴ | 0,0023 | ja | 0,5 s |
| Komplex fein (STEP aus STL) | 185 / 185 | ja | 2·10⁻¹⁴ | 0,0060 | ja | 1,7 s |
| Referenzhalterung | 481 / 481 | ja | 6·10⁻¹³ | 0,0113 | ja | 5,4 s |
| T03, H3, K4 (2 Bauteile), LS4 (3 Bauteile) | 6 / 7 / 11 / 21 | ja | ≤ 5·10⁻¹⁵ | ≥ 0,014 | ja | < 0,04 s |

   Gmsh nummeriert die Flächen in derselben Reihenfolge wie das Programm (Gmsh-Fläche k = Programmfläche k − 1, je
   Bauteil fortlaufend). Die Zuordnung über Schwerpunkt/Inhalt bleibt trotzdem als Prüfung (Abweichung 10⁻¹³ statt
   Abstand 10⁻³ zur nächsten Fläche). Die 5,4 s bei Referenzhalterung sind der quadratische Vergleich in Python (481²), mit
   KD-Baum unter 0,1 s.
   Wird ein Volumen für einen Vorspannschnitt mit einer Ebene fragmentiert, teilt Gmsh die Mantelfläche; dann gilt
   die Zuordnung „Schwerpunkt liegt auf der Programmfläche“ (`BRepExtrema_DistShapeShape`, 1 : n).
3. **Tet10 mit gekrümmten Mittelknoten:** `Mesh.ElementOrder 2`, `Mesh.SecondOrderLinear 0`,
   `Mesh.HighOrderOptimize 2` (elastisch + Optimierung), 3D-Verfahren HXT (`Mesh.Algorithm3D 10`, mehrkernig),
   Krümmungsgröße `Mesh.MeshSizeFromCurvature` 12–24 Elemente je Vollkreis. Knotenreihenfolge Gmsh → ccx/VTK:
   die letzten beiden Mittelknoten tauschen (`[0…7, 9, 8]`).
4. **Größenfeld aus einem 3D-Gitter** (Ersatz für das Voxelergebnis: Kirsch-Lösung der Lochscheibe auf einem
   kartesischen Gitter, h = h_min + (h_max − h_min)·clamp(1 − σ_v/(0,8·σ_max), 0, 1)², Plan V5 § 1.3):

| H3, h 0,04…2 mm (gleiches Feld) | Elemente | FHG | Vernetzen | min. skal. Jacobi | Seitenverh. max / Mittel |
|---|---|---|---|---|---|
| Hintergrundnetz (Listenansicht „SH“ + Feld `PostView`), ohne / mit Optimierung hoher Ordnung | 36 351 / 36 348 | 221 000 | **0,86 s / 2,93 s** | 0,51 / **0,68** | 4,2 / 1,64 |
| Python-Callback (`setSizeCallback`, `RegularGridInterpolator`) | 36 356 | 221 000 | 12,9 s / 14,7 s | 0,51 / 0,59 | 4,3 / 1,64 |

   **Hintergrundnetz ist 5–15× schneller** als der Callback (gleiches Netz). Kein Element mit negativer Jacobi-
   Determinante in allen Netzen dieser Messung; die Optimierung hoher Ordnung hebt die kleinste skalierte Jacobi-
   Determinante von 0,51 auf 0,68.
   **Zeit je 100 000 Knoten** (Tet10, HXT, 8 Threads, mit Optimierung hoher Ordnung): 3,5–4,0 s (Lochplatte 103 000
   Knoten 3,7 s; H3 74 000 Knoten 2,9 s); ohne Optimierung 1,2 s. Gmsh vernetzt mit HXT nicht deterministisch
   (gleiche Eingabe: 8 724 bzw. 8 829 FHG) – für reproduzierbare Ergebnisse `General.NumThreads 1` oder Delaunay.
   Wichtig: Das Gitter muss so fein sein wie das gewünschte h (H3: 0,5-mm-Gitter um ein Loch r = 0,5 → zu grobes
   Netz am Loch; Gitter dort 0,05 mm → richtig, siehe § 1.4).

### 1.4 Kette Netz → ccx → Ergebnis, lineare Prüffälle

- **.inp schreiben** (`Netz.schreibe_inp`): `*NODE`, `*ELEMENT, TYPE=C3D10` je Bauteil (`ELSET=T<k>`), Knotengruppen
  `*NSET` und Elementflächen `*SURFACE, TYPE=ELEMENT` je Programmfläche (Dreieck → Element und Seite S1–S4 über
  sortierte Eckknoten, `np.searchsorted`), Lager `*BOUNDARY` (gleitend: Freiheitsgrad der Normalen), Druck `*DLOAD … Pn`,
  Kraft als gleichmäßige Flächenlast **konsistent** auf die Tri6-Knoten verteilt (6-Punkt-Gauß, Ecken erhalten bei
  ebenen Flächen 0) → `*CLOAD`. Lager und Lasten kommen aus der Projektdatei über den Flächen-Hash → Programmnummer
  → Gmsh-Fläche.
- **ccx im eigenen Prozess** (`subprocess.Popen`, `CREATE_NO_WINDOW`): Ausgabe zeilenweise in einem Lesefaden,
  Fortschritt aus „increment“/„iteration“, Speicher-Spitze über `psutil`, Abbruch durch `kill()`, Wächter für den
  freien Arbeitsspeicher. Threads über `OMP_NUM_THREADS`, `CCX_NPROC_STIFFNESS/RESULTS/EQUATION_SOLVER`.
- **.frd lesen** (`lese_frd`, eigener Leser, ≈ 60 Zeilen): ASCII-Blöcke `2C` (Knoten), `100C` je Ergebnisgröße und
  Inkrement (DISP, STRESS, TOSTRAIN, PE, CONTACT …), feste Spaltenbreiten vektoriell über `numpy`-Byte-Felder
  (`S12 → float`); 343 000 FHG in 0,54 s. → PyVista-Netz `QUADRATIC_TETRA` mit `u`, `S`, `E`, `mises`; Werte an Punkten
  über `sample` (quadratische Formfunktionen).

**Lamé – dickwandiges Rohr unter Innendruck (T03, r_i = 20, r_a = 40, p = 100 MPa), SPOOLES:**

| h [mm] | FHG | σθ innen am Messpunkt (Soll 166,67) | σθ an allen Innenknoten min…max | u_r innen | Netz + inp + ccx + lesen |
|---|---|---|---|---|---|
| 4,0 | 8 829 | 163,52 (−1,89 %) | 163,3…170,1 (−2,0…+2,1 %) | +0,17 % | 0,2 + 0,01 + 0,5 + 0,01 s |
| 2,5 | 29 964 | 166,61 (−0,03 %) | 165,0…168,5 (−1,0…+1,1 %) | +0,01 % | 0,6 + 0,04 + 1,7 + 0,05 s |
| **1,5** | 113 577 | **166,67 (0,00 %)** | **165,8…167,5 (−0,5…+0,5 %)** | +0,02 % | 3,4 + 0,2 + 14,7 + 0,2 s |
| 1,0 | 343 248 | 166,58 (−0,05 %) | 166,2…167,1 (−0,3…+0,2 %) | 0,00 % | 13,3 + 0,5 + 107,5 + 0,5 s (4,3 GB) |

Die Streuung der Knotenwerte (Extrapolation der 4 Integrationspunkte je Element, gemittelt) ist größer als der Fehler
des Mittelwerts (166,68 bei allen Netzen).

**H3 – Lochplatte mit kleinem Loch (Viertel 50 × 50 × 1, r = 0,5, σ₀ = 10 MPa), Größenfeld wie § 1.3, SPOOLES:**

| h_min / h_max | ν | FHG | σxx bei [0; 0,5; 0,5] (Soll 30,003) | Mittelebene z < 0,3 | Oberfläche z = 1 | ccx | gesamt |
|---|---|---|---|---|---|---|---|
| 0,05 / 2 | 0,3 | 218 733 | **30,21 (+0,7 %)** | 31,55 | 25,80 | 9,8 s (0,8 GB) | 14,6 s |
| 0,03 / 1,5 | 0,3 | 495 768 | 30,81 (+2,7 %) | 31,27 | 25,82 | 35,1 s (2,5 GB) | 49,8 s |
| 0,05 / 2 | 0 | 218 724 | 30,14 (+0,4 %) | 30,44 | 29,93 | 9,3 s | 14,2 s |
| 0,03 / 1,5 | 0 | 495 444 | 29,88 (−0,4 %) | 30,19 | 30,02 | 33,0 s | 47,4 s |

Fernfeld σxx = 10,000 MPa. Mit ν = 0.3 zeigt das Tet10-Netz den bekannten **räumlichen Effekt am Loch einer dicken
Platte** (Dicke 2 mm durch die Symmetrie z = 0, t/r = 4): in der Mittelebene ≈ +5 %, an der Oberfläche ≈ −14 % gegen
die ebene Lösung. Der Sollwert 30,003 (Heywood, eben) gilt streng nur für ν = 0 – dort trifft die Kette ihn auf
±0,4 % (Mittel über alle Scheitelknoten 30,04, Streuung 0,11). Am Messpunkt z = 0,5 liegt auch mit ν = 0,3 der Wert in
±5 %. Das Voxelmodell liegt hier bei −11,7 % (Suite).

**Hertz – Zylinder auf Block (K4), Kontakt Fläche-zu-Fläche, reibungsfrei, Halbmodell:** Netz 0,2 mm in der
Kontaktzone (±3 mm, b = 2 mm), sonst bis 2 mm; 123 936 FHG. Penalty-Kontakt `PRESSURE-OVERCLOSURE=LINEAR`,
Steifigkeit 50·E/mm. Schritt 1 Verschiebung −0,002 mm am Zylinder (Kontakt herstellen, sonst ist der Zylinder in z
frei), Schritt 2 Kraft −18 124,573 N (`*BOUNDARY, OP=NEW`).

| Größe | Soll | ccx | Abw. |
|---|---|---|---|
| Kontaktkraft (`*CONTACT PRINT` CF) | 18 125 N | 18 126,8 N | +0,01 % |
| p₀ = max. CPRESS | 5 769,2 MPa | **5 844,5 MPa** | **+1,31 %** |
| σzz in Tiefe b | −4 079,5 MPa | −4 048,6 MPa | −0,76 % |
| σzz in Tiefe 2b | −2 580,1 MPa | −2 577,8 MPa | −0,09 % |

Rechenzeit **868 s** (2 Schritte, 17 Inkremente, 71 Newton-Iterationen, je Iteration ≈ 12 s SPOOLES, 1,1 GB) – zu
langsam für den Alltag; Ansatzpunkte in § 1.7.

### 1.5 Nichtlinear (je ein Fall, nur Machbarkeit)

| Fall | Aufbau | Soll | ccx | Abw. | Rechnung |
|---|---|---|---|---|---|
| J2-Plastizität, Kennlinie (wahre σ / εp: 235/0, 300/0,01, 360/0,04, 420/0,10, 450/0,20) | Stab 10 × 10 × 100, Symmetrielager, Verlängerung 5 mm, `NLGEOM` | σ = 367,04 MPa (ε = ln 1,05 = σ/E + εp(σ)) | 367,33 MPa, PEEQ 0,0473 | +0,08 % | 3,9 s, 7 Inkremente, 15 Iterationen (PR1: laut `.sta`; der PR0-Zähler nahm auch die Zeilen „increment size=“ mit) |
| Große Verformung, Kragbalken 100 × 2 × 2, Einzellast fester Richtung, P·L²/(EI) = 3 | eingespannt, `NLGEOM`, h = 0,67 mm | w/L = 0,60325, u/L = 0,25442 (Mattiasson 1981) | 0,60379 / 0,25514 | +0,09 / +0,28 % | 33 s, 17 Inkremente, 31 Iterationen |
| Neo-Hooke C10 = 0,5, λ = 2 (Würfel 10 mm, homogen) | D₁ = 0,2 / 0,02 / 0,002 / 0,0002 | 2,9512 / 3,4287 / 3,4926 / 3,4993 MPa (kompressibel exakt; inkompressibel 3,5) | 2,9512 / 3,4288 / 3,4926 / 3,4992 | ≤ 0,003 % | je 15 Inkremente, 15–18 Iterationen |
| Mooney-Rivlin C10 = 0,4, C01 = 0,1, λ = 2 | D₁ wie oben | 2,7019 / 3,0932 / 3,1442 / 3,1494 (inkompressibel 3,15) | 2,7019 / 3,0933 / 3,1441 / 3,1494 | ≤ 0,003 % | wie oben |
| Reibkontakt mit Vorspannung (LS4: Überlappstoß, μ = 0,2, F_V = 10 000 N, dann Querlast 1 600 N) | `*PRE-TENSION SECTION` (Schnittebene im Schaft, Gmsh fragmentiert), Kopf/Mutter mit `*TIE`, Fuge f2f-Penalty mit `*FRICTION` | Klemmkraft 10 000 N ±2 %, Reibkraft 1 600 N ±3 % | **nicht gelöst** | – | ccx hängt in der MPC-Kaskade (13 Mio. Warnungen „zero coefficient on the dependent side“, „DOF not active“ in `gentiedmpc`) |

**Locking (Tet10 = C3D10, volle Integration, nahezu inkompressibel):** Kragbalken 60 × 10 × 10 aus Neo-Hooke
(C10 = 0,5), kleine Querlast, Netz 5 / 2,5 / 1,25 mm:

| D₁ | ν | w grob / mittel / fein [mm] | grob : fein |
|---|---|---|---|
| 0,2 | 0,452 | 1,4596 / 1,4719 / 1,4786 | 0,987 |
| 0,02 | 0,495 | 1,3871 / 1,4111 / 1,4245 | 0,974 |
| 0,002 | 0,4995 | 1,3610 / 1,3970 / 1,4160 | 0,961 |
| 0,0002 | 0,49995 | 1,3486 / 1,3857 / 1,4094 | 0,957 |
| 0,00002 | 0,499995 | 1,3571 / 1,3810 / 1,4033 | 0,967 |

Tet10 versteift bei ν → 0,5 um 3–4 % im groben Netz (bei ν = 0,45: 1,3 %), sperrt aber nicht hart. **Gegenmittel in
CalculiX:** (1) kleine Kompressibilität zulassen (ν ≈ 0,49–0,495; ccx hat **keine hybriden Elemente**, ohne D₁ setzt
ccx selbst ν = 0,475); (2) Netz an hochbelasteten Gummistellen feiner (Größenfeld); (3) Hexaeder C3D20R/C3D8I, wo Gmsh
sie erzeugen kann (einfache Gummiteile). Messung in PR5.

**Reibkontakt – Befund und Plan für PR6:** Bindung Kopf/Mutter ↔ Platte über `*TIE` und Vorspannschnitt erzeugen
widersprüchliche Mehrpunktbedingungen. Gegenmittel: gebundene Flächen **gemeinsam vernetzen** (Gmsh `fragment` je
Paar, ein Netz ohne `*TIE`), Vorspannschnitt nicht neben Kontakt- oder Bindungsflächen. Kein Ausschlussgrund.

**Abbruch:** ccx bei 433 000 FHG nach 3 s mit `kill()` beendet: Prozess nach 0,04 s weg, kein ccx-Prozess übrig.

### 1.6 Zeiten und Speicher (Lochplatte `beispiele/lochplatte/Lochplatte_model.step`, 8 Threads, i7-11800H, 15,7 GB)

Gesamt = Vernetzen (Tet10, HO-Optimierung) + .inp schreiben + ccx + .frd lesen; ohne STEP-Laden.

| FHG | Löser | Netz | ccx | gesamt | RAM ccx | Bemerkung |
|---|---|---|---|---|---|---|
| 68 808 | SPOOLES | 1,1 s | 2,8 s | **4,1 s** | 0,30 GB | |
| 68 808 | iterativ (Cholesky-CG) | 1,1 s | 10,0 s | 11,3 s | 0,15 GB | 572 CG-Iterationen |
| 167 487 | SPOOLES | 2,7 s | 7,1 s | **10,5 s** | 0,76 GB | HXT |
| 193 926 | SPOOLES | 5,2 s | 8,4 s | **14,2 s** | 0,88 GB | Delaunay + Netgen-Optimierung |
| 193 926 | iterativ | 5,2 s | 24,1 s | 30,0 s | 0,47 GB | 556 CG-Iterationen |
| 426 582 | SPOOLES | 6,7 s | 24,1 s | **32,2 s** | 2,0 GB | |
| 426 582 | iterativ | 6,7 s | 42,2 s | 50,5 s | 1,0 GB | |
| 868 188 | SPOOLES | 14,5 s | 60,8 s | **78,1 s** | 4,3 GB | |
| 868 188 | iterativ | 14,5 s | 171,8 s | 189,4 s | 2,3 GB | 918 CG-Iterationen |
| 68 808 | SPOOLES, `NLGEOM`, 10 Inkremente | 1,1 s | 29,0 s | 30,3 s | 0,33 GB | 20 Newton-Iterationen |
| 167 487 | SPOOLES, 10 Inkremente | 2,7 s | 92,2 s | 95,4 s | 0,80 GB | 20 Iterationen, ≈ 4,6 s je Iteration |
| 417 216 | SPOOLES, 10 Inkremente | 5,7 s | 302,3 s | 309,2 s | 2,0 GB | 20 Iterationen, ≈ 15 s je Iteration |
| 68 808 | iterativ, 10 Inkremente | 1,1 s | **917 s** | 918 s | 0,20 GB | 88 486 CG-Iterationen – unbrauchbar |

Lamé (kompakter Körper): 343 000 FHG SPOOLES 107,5 s / 4,3 GB, iterativ 24,6 s / 1,0 GB; H3 (dünne Platte) iterativ
ohne Konvergenz (NaN). **Die Laufzeit hängt stark von der Form ab:** dünne Platten faktorisieren schnell, kompakte
Körper langsam. Faustwert SPOOLES, 8 Threads: 200 000 FHG 5–25 s je Faktorisierung, 1 Mio. FHG 60–300 s und 4–8 GB.
Freier Arbeitsspeicher während der Messung 5,6–8,7 GB; über 1 Mio. FHG wird SPOOLES auf diesem Rechner knapp.

**Netzfehler:** HXT erzeugte in 2 von 4 Läufen bei 187 000 FHG (Lochplatte, 1 mm dick, h = 1,55–1,65) **ein flaches
Tetraeder** (vier Ecken in einer Ebene), das Gmsh als gut meldet (min. skal. Jacobi 0,59–0,81) und ccx ablehnt
(„nonpositive jacobian“). Delaunay (`Mesh.Algorithm3D 1`) mit `Mesh.OptimizeNetgen 1`: 0 ungültige, Vernetzen 2×
langsamer. Das Messskript prüft jedes Tet10 an Ecken und Integrationspunkten selbst (`tet10_ungueltig`).

### 1.7 Empfehlung für den Entscheid N2

**CalculiX 2.23 (conda-forge-Build, entpackt) + Gmsh 4.15.2 (pip) als Präzisionsrechnung übernehmen.** Alle 8
Pflichten bestanden, Bezug ohne conda, ein Ordner mit 10 Dateien. Festlegungen für PR1/PR2:
1. Löser **SPOOLES** als Standard (robust). Der iterative Löser ist nur bei kompakten, linearen Modellen schneller
   (Lamé 4×) und versagt bei dünnen Platten und in Newton-Schleifen → höchstens Option mit Rückfall auf SPOOLES.
2. Vernetzen mit **Delaunay + Netgen-Optimierung** (oder HXT mit eigener Prüfung und Neuvernetzung), Tet10 mit
   Optimierung hoher Ordnung, Größenfeld als **Hintergrundnetz** aus dem Voxelgitter (Gitter so fein wie h_min).
3. Kerben: Knotenwerte streuen ±0,5–1 % (Extrapolation der Integrationspunkte); für Nachweise Mittel benachbarter
   Knoten bzw. h ≤ r/10.
4. Kontakt ist teuer (Hertz 868 s für 124 000 FHG): in PR6 Steifigkeit, Inkremente und Kontaktzone optimieren;
   schnellerer direkter Löser (PaStiX in der ccx-Variante, eigener MinGW-Build) nur, wenn PR6 es verlangt.
   MKL/PARDISO nicht (Lizenz, Doku 50).
5. Reibkontakt mit Vorspannung: gebundene Flächen gemeinsam vernetzen statt `*TIE` – erster Schritt in PR6.

e32dbd1; Doku 33 „CX1“; Lizenz Doku 50 § 2.2b):
* Rechenkern ist das **offizielle Windows-Paket `ccx_static.exe`** (dhondt.de, unverändert, `rechenkern/bin/`), conda-forge
  `ccx.exe` nur noch Rückfall (bis RG2), falls `ccx_static.exe` fehlt.
* Löser **PaStiX** (`*STATIC, SOLVER=PASTIX`, Wärme `*HEAT TRANSFER, STEADY STATE, SOLVER=PASTIX`): `Rechnungssteuerung.loeser`
  = „AUTO“ → `ccx_lauf.loeser_fuer` wählt PaStiX, wenn das Programm ihn hat (`ccx_static*`), sonst SPOOLES. Ein ausdrücklich
  gesetzter Löser bleibt.
* **Threads** (`ccx_umgebung`): nur der PaStiX-Gleichungslöser mehrkernig (physische Kerne), **auch mit Kontakt** (Anwender); Steifigkeitsaufbau und Ergebnisse immer 1 Thread. **SPOOLES und jeder andere Löser ganz einkernig**, mit und
  ohne Kontakt: Steifigkeit + SPOOLES mehrkernig rechnete sporadisch **still falsch** (W3 Bimetall ohne Kontakt, bis Faktor
  1 800, auch im offiziellen Paket); PaStiX 240 von 240 richtig. `ccx_starten` liest Löser und Kontakt (`*CONTACT PAIR`)
  aus der Eingabedatei.
* **Rückfall:** endet eine PaStiX-Rechnung nicht regulär (Nichtkonvergenz, Fehler, Absturz; nicht Abbruch/Zeitlimit/Speicher),
  rechnet derselbe Lauf einmal mit `SOLVER=SPOOLES` ganz einkernig (`rechnung._rueckfall_spooles`, Hinweis im Ergebnis,
  `konvergenz["rueckfall_spooles"]`). Anlass: Beispiel load1 – das PaStiX des Pakets konvergiert dort nicht, SPOOLES schon.
* „Alles mehrkernig“ (Steifigkeit mehrkernig mit PaStiX, im Bericht P18 kurz 6,1× statt 5,1×) ist **nicht** eingeschaltet –
  erst nach einer Testphase und Entscheid des Nutzers.

**Hinweis (PR1):** Die Inkrementzahlen in § 1.4–1.6 stammen aus dem Zähler des Messskripts, der jede Zeile „increment …“
zählte – also auch „increment size=“ und „the increment size exceeds …“. Sie sind etwa doppelt so hoch wie die echten
Inkremente (Plastizität: 7 laut `.sta`, nicht 15). Die Zahl der Newton-Iterationen stimmt. `ccx_lauf.CcxZeilen` zählt nur
„increment <k> attempt <a>“ (Prüfung gegen die `.sta`, `test_praezise` Abschnitt 8).

## 2. Architektur (PR1)

### 2.1 Bausteine

```
Projekt (Oberfläche, bc-Dicts, Werkstoffe, Kontakte)           Voxelergebnis (PR3: Größenfeld)
        │ auftrag_aus_projekt / geometrie.auftrag_aus_projektdatei          │
        ▼                                                                  ▼
  Auftrag (auftrag.py, reine Daten, JSON) ──► Arbeitsordner (ccx_lauf.Arbeitsordner)
        │                                        auftrag.json, modell.brep
        ▼
  Vernetzer: eigener Python-Prozess (python -m src.praezise.vernetzer, PR2) ── "@@ {json}"-Fortschritt
        │  netz.npz (inp_schreiben.Netz: Knoten, Tet10, Bauteil je Element, Tri6 je Programmfläche)
        ▼
  inp_schreiben.InpSchreiber ──► lf<k>.inp je Lastfall (alle Lastschritte als *STEP)
        ▼
  ccx.exe: eigener Prozess je Lastfall (ccx_lauf.ccx_starten) ── Fortschritt: Schritt, Inkrement, Iteration, Residuum
        ▼
  frd_lesen: lf<k>.frd/.dat ──► Zustand je Lastfall × Schritt ──► programm_felder (computed_results-Schlüssel)
        ▼                                                     └► pyvista_netz + felder_anhaengen (Anzeigenamen)
  Ergebnisanzeige wie heute (PR7/PR8)
```

| Datei | Inhalt | ohne Qt | ohne Gmsh/ccx |
|---|---|---|---|
| `src/praezise/auftrag.py` | Datenmodell, JSON (`speichern`/`laden`), `pruefen`, `uebersetzbarkeit`, `auftrag_aus_projekt`, Übersetzungstabellen `UEBERSETZUNG`, `KONTAKT_UEBERSETZUNG` | ja | ja |
| `src/praezise/geometrie.py` | STEP → Bauteile, `programm_flaechen` (Nummer, Hash, Schwerpunkt, Inhalt wie `model_faces`/`face_hash`), `schreibe_brep`, `auftrag_aus_projektdatei` | ja (OCP/build123d) | ja |
| `src/praezise/inp_schreiben.py` | `Netz` (Austauschformat `.npz`), Elementseiten, Außennormalen, konsistente Flächenlasten, `werkstoff_karten`, `InpSchreiber`/`schreibe_inp` | ja | ja |
| `src/praezise/ccx_lauf.py` | `finde_ccx`, `Arbeitsordner`, `ProzessLauf` (Lese- und Wächterfaden), `CcxZeilen`, `ProtokollZeilen`/`melde`, `ccx_starten`, `python_starten`, `FEHLERBILDER`/`fehler_meldung` | ja | ja (startet sie nur) |
| `src/praezise/frd_lesen.py` | `lese_frd`, `lese_dat_summen`, `zustaende`, `programm_felder`, `pyvista_netz`, `felder_anhaengen`, `ANZEIGE` | ja | ja |
| `src/praezise/vernetzer.py` | (PR2) B-Rep → Gmsh → `netz.npz`, Flächenzuordnung, Netzgüte; nur dieser Prozess lädt Gmsh | – | – |

Regeln: kein Modul des Pakets importiert Qt, den GPU-Solver oder Gmsh; Gmsh und ccx laufen nur als eigene Prozesse über
Dateien (Lizenz, Doku 50 § 2.1; ein Absturz reißt das Programm nicht mit; Abbruch = Prozess beenden). Werte je Lastfall
und Schritt rechnet der Auftrag mit **denselben Funktionen wie der Schnellmodus** (`load_case_table.bc_in_case`,
`bc_arten.schritt_faktor`, `schrittzahl`, `case_numbers`) – dafür bringt `Randbedingung.als_bc()` eine Randbedingung
zurück in die Form des Programms.

### 2.2 Ablauf einer Rechnung (Phasen)

| Phase | wo | Ergebnis | Dauer (PR0/PR1) |
|---|---|---|---|
| 1 Auftrag bauen | Aufrufer (Oberfläche: Hauptfaden, schnell) | `Auftrag`; `pruefen()` und `uebersetzbarkeit()` → Meldung vor der Rechnung, was nicht übersetzbar ist | Kragbalken 3,7 s (mit STEP-Laden), Referenzhalterung 3,1 s |
| 2 Arbeitsordner | Steuerfaden | `%TEMP%\TensorV_praezise\<name>_<zeit>_<zufall>`; `auftrag.json`, `modell.brep` | < 0,1 s |
| 3 Vernetzen | eigener Python-Prozess (PR2) | `netz.npz`, Netzgüte; Fortschritt „@@ {json}“ | 200 000 FHG ≈ 3–5 s |
| 4 .inp schreiben | Steuerfaden | `lf<k>.inp` je Lastfall | 200 000 FHG ≈ 0,2 s |
| 5 Rechnen | `ccx.exe` je Lastfall, nacheinander | `.frd`, `.dat`, `.sta`, `.log` | 200 000 FHG linear 5–25 s |
| 6 Lesen | Steuerfaden | `Zustand` je Lastfall × Schritt, Felder des Programms | 343 000 FHG 0,5 s |
| 7 Aufräumen | – | Ordner gelöscht; bei Fehler oder `arbeitsordner_behalten` bleibt er; älter als 7 Tage → gelöscht | – |

**Lastfall = eigene Rechnung** (eigene `.inp`, eigener ccx-Lauf), wie im Schnellmodus (Doku 48 § 3.1): Lastfälle sind
unabhängig, nichtlineare Lastfälle dürfen sich nicht über die Schrittgeschichte beeinflussen. **Lastschritt = `*STEP`**
derselben Datei; der Zustand am Schrittende ist der Anfang des nächsten. Kosten: je Lastfall einmal Einlesen und
Faktorisieren. Ein gemeinsamer Vorspannschritt mehrerer Lastfälle (Doku 48 L2b) wäre in ccx ein `*RESTART` – erst, wenn
PR6/PR8 es braucht.

**Werkstoff je Lastfall (Materialstudie, MS2 v5.3.103, Doku 11 „Materialstudie“):** `Lastfall.werkstoffe` = `{"<Bauteil>":
Werkstoff-Dict des Programms}` aus `load_case_materials`. `rechnung._rechne` bildet je Lastfall mit `auftrag_fuer_lastfall` einen
Auftrag mit diesen Werkstoffen (flache Kopie, Bauteile kopiert; Ausgabe/Steuerung/Kontakte geteilt) und die Querdehnzahl je
Knoten neu; `lf<k>.inp` trägt dann die *MATERIAL-Karten dieses Lastfalls – **kein Werkstoffwechsel zwischen *STEP**. Der
UK2-Neustart aus einem früheren Lastfall ist mit Werkstoffen je Lastfall aus (andere Steifigkeit von Anfang an); die
Wärmerechnung erkennt gleiche Eingaben am Text der Eingabedatei (andere λ/c → eigener Lauf). Hat ein Lastfall einen Werkstoff
mit Kennlinie, rechnet der ganze Auftrag nichtlinear (Inkremente, PEEQ), wie bei einem solchen Grundwerkstoff. Gespeicherte
Ergebnisse: `praezise_auswertung.laden` und `bericht_daten` nehmen die Werkstoffe des jeweiligen Lastfalls.
Messung Kragbalken (test_ms2 E): Stahl +0,10 %, Alu −0,09 % gegen F·L³/(3EI); PA6 aus der Liste rechnet Exact mit seiner Kennlinie
(+15 % gegenüber linear, physikalisch richtig: der Kunststoff gibt nach), Rapid linear mit E.

**Keine Blockade der Oberfläche:** `ProzessLauf.start()` kehrt sofort zurück; der Lesefaden meldet jeden `Fortschritt`
an `rueckmeldung` (PR7 hängt dort ein Qt-Signal an), der Wächterfaden prüft alle 0,1 s Zeitlimit und freien
Arbeitsspeicher (`ram_reserve_gb`, Standard 1 GB). Die Phasen 1–7 laufen in PR7 in einem Hintergrundfaden (`QThread`)
der Oberfläche; `warte()` blockiert nur diesen.

### 2.3 Prozessmodell

* **ccx:** `ccx_static.exe -i <job>` im Arbeitsordner, `CREATE_NO_WINDOW`, Threads über `OMP_NUM_THREADS`,
  `CCX_NPROC_STIFFNESS/RESULTS/EQUATION_SOLVER` (CX1: nur der PaStiX-Löser mehrkernig, physische Kerne; Steifigkeit,
  Ergebnisse und SPOOLES immer 1 – § 1.7). Gefunden über `FEM_CCX`, dann `rechenkern/bin/ccx_static.exe` (offizielles Paket,
  Entwicklung und Installation), dasselbe im Benutzer-Datenordner (LZ3), `rechenkern/bin/ccx.exe`, dann `PATH`. Der conda-forge-
  Rückfall `rechenkern/cf/bin/ccx.exe` ist seit VR1 (v5.3.67) entfernt (eine Solvervariante; der Ordner `rechenkern/cf/` auf
  dem Entwicklungsrechner wird nicht mehr gelesen und kann vom Nutzer gelöscht werden, er ist nicht im Repository).
* **Vernetzer:** `python -u -m src.praezise.vernetzer <args>` mit `PYTHONPATH` = Programmordner. Fortschritt als Zeilen
  `@@ {"phase": "vernetzen", "schritt": 2, "text": "Volumen 2 von 3"}` (`ccx_lauf.melde`), Erfolg = Rückgabewert 0.
* **Fortschritt** (`Fortschritt`): `phase`, `schritt`, `inkrement`, `versuch`, `iteration`, `residuum` (= größte Restkraft /
  zeitgemittelte Kraft, Zeilen „largest residual force“ und „time avg. forc“), `schrittzeit`, `zeit_s`, `text`. Gemeldet
  wird bei neuem Schritt, neuem Inkrement, je Iteration (mit Residuum) und am Ende.
* **Abbruch** `abbrechen()` = `kill()` (PR0: 0,04 s; Test: 0,04 s). **Zeitlimit** `zeitlimit` (s) gilt für die ganze
  Rechnung (E10/OP2: `zeit_vorher` = schon verbrauchte Zeit aller Lastfälle, Durchläufe und Neustarts,
  `rechnung._zeit_bisher`), **Speicher** `ram_reserve_gb`. Protokoll der Ausgabe in `<job>.log`.

## 3. Schnittstellen

### 3.1 Auftrag (`auftrag.py`, Format 1)

| Baustein | Felder | Quelle im Programm |
|---|---|---|
| `Auftrag` | `name`, `version`, `einheiten`, `quelle`, `cad_datei`, Listen unten, `netz`, `ausgabe`, `rechnung`, `hinweise` | Projektdatei |
| `Bauteil` | `index`, `name`, `werkstoff`, `brep`, `cad_datei`, `flaechen_zahl` | `part_names`, STEP |
| `Werkstoff` | `E`, `nu`, `rho` (g/cm³), `alpha`, `Re`, `Rm`, `verhalten` (linear / elastisch_plastisch / hyperelastisch), `kennlinie` [[σ_wahr, ε_pl]], `verfestigung` (isotrop/kinematisch), `hyper_modell`, `hyper_parameter`, `temperatur_daten` (WD1), `quelle` | `material`, `part_materials` (WD1 ergänzt) |
| `Flaeche` | `nummer` (wie `model_faces`), `bauteil`, `hash` (`face_hash`), `schwerpunkt`, `inhalt`, `typ`, `gmsh_tag` (Vernetzer); Gruppe im .inp `F<nummer>` | `ordered_faces` je Bauteil |
| `Randbedingung` | `art` (bc["art"]), `typ`, `schluessel`, `anzeige`, `flaechen`, `hashes`, `wert`, `lastfall`, `lastfaelle`, `schritte`, `bauteil` (ΔT), `aktiv`, `optionen` (`cyl_lock`, `bedding`, `remote_point`, `hinge_axis`, `load_point` …) | `bcs` (ohne Schraube); Schwerkraft als Art `schwerkraft` |
| `Schraube` | `schluessel`, `bauteil`, `kraft`, `anziehschritt`, `flaechen`, `hashes`, `lastfall`, `lastfaelle`, `aktiv` | bc mit Art `schraube` |
| `Kontaktpaar` | `bauteil_a/b`, `art` (bonded / no_separation / frictionless / frictional), `mu`, `suchabstand`, `spalt_schliessen`, `flaechen_a/b` (PR6) | `contacts` |
| `Lastfall` / `Lastschritt` | Nummer, Name / Nummer, Name, `inkrement_start/min/max`, `inkremente_max` | `case_numbers`, `load_case_names` / `schrittzahl` |
| `Netzvorgaben` | `ordnung` (2 = Tet10), `h_max`, `h_min`, `kruemmung`, `groessenfeld` ({"datei"}), `fhg_max`, `verfahren_3d` (delaunay/hxt), `optimierung_hoch`, `threads` | Oberfläche PR7, Größenfeld PR3 |
| `Ausgabe` | `knotenfelder` (U, S, E, PEEQ, CONTACT), `reaktionskraefte`, `inkremente` (schrittende/alle) | – |
| `Rechnungssteuerung` | `loeser` (SPOOLES), `threads`, `zeitlimit_s`, `ram_reserve_gb`, `grosse_verformung`, `arbeitsordner_behalten` | – |

JSON mit `ensure_ascii=False`, ohne NaN; unbekannte Einträge oder ein neueres Format → `AuftragFehler` mit Text (kein
stilles Weglassen). Rundweg geprüft am vollständig belegten Auftrag, an allen 39 Projektdateien der Validierung und mit
Geometrie an T02 (6 Flächen), LS4 (3 Bauteile, 21 Flächen, Schraube, 3 Kontakte) und Referenzhalterung (481 Flächen).

### 3.2 Netz (`inp_schreiben.Netz`, Austausch Vernetzer → Steuerung)

`knoten` (n, 3) mm; `tets` (m, 10) in C3D10-/VTK-Reihenfolge (Ecken 1–4, Kanten 12, 23, 31, 14, 24, 34; Gmsh → ccx: die
letzten beiden Mittelknoten tauschen, `ORD_GMSH_CCX`); `tet_teil` (m,); `flaechen_tri` {Programmfläche: (k, 6) Tri6 –
Ecken a, b, c, Kanten ab, bc, ca}. Datei `netz.npz` (`speichern`/`laden`). Daraus: `elementseiten` (Element, Seite S1–S4
über die sortierten Ecken), `dreiecke_normalen`/`ebene_normale` (nach außen, vom Element weg), `knotenlasten`
(gleichmäßige Flächenlast konsistent auf Tri6, 6-Punkt-Gauß; Summe exakt, Ecken ebener Dreiecke 0).

### 3.3 Ergebnis (`frd_lesen.py`)

`Zustand` je Lastfall × Schritt (× Inkrement bei `nur_schrittende=False`): `u` (n, 3), `S` (n, 6), `E` (n, 6, Tensor-
Schub), `PEEQ`, `kontakt` (Komponenten von CONTACT), `reaktionen` {Gruppe: [Fx, Fy, Fz]}, `temperatur`. Schritt und
Inkrement aus „1PSTEP <Nr> <Inkrement> <Schritt>“; Reaktionskräfte aus `*NODE PRINT, TOTALS=ONLY` (.dat), über die
Gesamtzeit dem Schritt zugeordnet.

**Zuordnung zu den Größen des Programms** (`programm_felder` → Schlüssel von `computed_results`; `ANZEIGE` → Namen der
Ergebnisliste wie `EXTRA_NODAL_FIELDS`):

| Programm | aus ccx | Umrechnung |
|---|---|---|
| `displacements`, „Verschiebung (mm)“, „Verschiebung X/Y/Z (mm)“ | DISP | – |
| `nodal_stress_xx … _xz`, „Spannung XX … XZ (MPa)“ | STRESS (SXX SYY SZZ SXY SYZ SZX) | gleiche Reihenfolge |
| `nodal_stress_vm`, `_wp`, `_p1…p3`, `_gdh` | STRESS | Von Mises, Hauptwerte (`eigvalsh`), Worst Principal, GDH wie `solver.compute_gdh` |
| `nodal_strain_xx … _xz` (%) | TOSTRAIN | ×100; Schub: ccx schreibt **ε_xy (Tensor)** → γ = 2 ε_xy (geprüft: ε_xy/((1+ν)σ_xy/E) = 1,000000) |
| `nodal_strain_vm`, `_wp`, `_p1…p3` (%) | TOSTRAIN | wie `compute_invariants` (Von Mises · 1/(1+ν)) |
| neu `nodal_peeq` „Dehnung plastisch äquivalent (%)“ | PE | ×100 (Anzeige PR8) |
| `nodal_contact_pressure`, `_shear`, `_gap` | CONTACT (CPRESS, CSHEAR1/2, COPEN) | Schub = Betrag (PR6) |
| `support_reactions` [{key, force}] | .dat TOTALS je Knotengruppe | Gruppe ↔ Lager über den Schreiber (`lager_gruppen`) |

`pyvista_netz` liefert das Tet10-Netz als `QUADRATIC_TETRA` (unverformt), `felder_anhaengen` die Punktfelder unter den
Anzeigenamen. Werte an beliebigen Punkten (Sonde, Pfad) mit `pv.PolyData(punkte).sample(gitter)` – quadratische
Formfunktionen (Test: u bei x = 33,3 exakt).

**Genauigkeit der Knotenwerte:** ccx extrapoliert Spannungen und Dehnungen von den 4 Integrationspunkten des C3D10 auf
die Knoten mit Koeffizienten auf ≈ 5 Stellen: Zugstab 10,000000 MPa an den Integrationspunkten (`.dat`), 9,99990 MPa an
den Knoten (`.frd`), also −1·10⁻⁵. Für Nachweise belanglos (Toleranzen ±1–5 %), für Prüfungen auf Gleichheit 10⁻⁴.

**Lücken** (bis die Anzeige das Tet10-Ergebnis vollständig nutzt; Paket in Klammern):

| Funktion heute | Stand für Tet10 | Lücke / Plan |
|---|---|---|
| Ergebnisnetz (`actors["voxel"]`), Verformung, Farben | Punktfelder vorhanden | Tet10-Gitter statt Voxelnetz einsetzen, kein Gitterrahmen (`grid_frame`) nötig (PR7) |
| CAD-Fläche (`_results_on_cad_surface`, `field_mapping`) | Voxel-Formfunktionen | Werte über `sample` auf die CAD-Triangulierung oder Randfläche des Tet10-Netzes (Tri6) zeigen (PR7) |
| Sonde, Pfad (`_path_mapper`) | Voxel-Abbildung | `frd_lesen.Tet10Sonde` (PR2; `pv.sample` wählt an gekrümmten Rändern falsche Elemente, § 5.5), Anbindung PR7 |
| Schnitt | `clip` auf UnstructuredGrid | geht direkt (PR7 prüfen) |
| Schnittkräfte (`nodal_forces` = K·u je Knoten) | ccx gibt keine inneren Knotenkräfte aus | **erledigt (PR8, § 11.2):** Spannungsintegral über den Schnitt des Tet10-Netzes (`praezise_auswertung.schnittkraefte`) |
| Lagerreaktion | **erledigt (PR2):** Kraft und Moment je Lager (bc-Schlüssel, Reihenfolge der Lager) aus RF je Knoten (.frd) abzüglich der äußeren Knotenlasten, an Kanten nach Lagerrichtungen aufgeteilt; Gelenk aus der .dat (§ 5.4) | – |
| Spannungsunsicherheit (`nodal_stress_err`) | kein Gegenstück | Fehlerschätzer der Präzisionsrechnung (Spannungssprung, ccx `ERR`) mit PR3 |
| Kontaktstatus (offen/haftet/gleitet) | – | aus COPEN/CSLIP und μ·p (PR6) |
| Schraubenkräfte (`bolt_forces`) | – | aus dem Vorspannknoten (PR6) |
| „Verdrehung (°)“ (`_rotation_field`) | Voxelnetz | prüfen bzw. aus dem Verschiebungsgradienten (PR7) |
| Sicherheit/Auslastung (`festigkeit_felder`) | aus σ_vM und Werkstoff | geht mit den Punktfeldern (PR7 prüfen) |
| Schritt k von N, Lastfall-Auswahl | `zustaende` je Schritt | **erledigt (PR8, § 11.1):** Auswahl wie L3, Schritte abspielen |
| Bericht, Variante speichern, Vergleich | `computed_results`-Schlüssel teilweise | **erledigt (PR8, § 11.4–11.6):** Abschnitt Präzisionsrechnung im Bericht, Ergebnis im Projektordner, Vergleich Schnell ↔ Präzise; „Variante speichern“ (ResultStore) bleibt Schnell |
| Modellwarnungen, Stabilisierung, Konvergenzangaben | – | Meldungen von ccx (WARNING) übernehmen (PR9) |

## 4. Übersetzung und Fehlerfälle

### 4.1 Übersetzungstabelle bc["art"] → CalculiX (`auftrag.UEBERSETZUNG`)

**Übersetzbar 20 von 22 Kennungen** (später: Schraube PR6, Verschiebungsfeld ohne Paket; nicht möglich: keine).
„PR1“ = im Gerüst geschrieben und mit ccx geprüft (Zugstab, `test_praezise` Abschnitt 9) bzw. als Text geprüft
(Abschnitt 6: Fest, schräges Gleitlager, Schwerkraft).

| Kennung | Status | Paket | CalculiX | Bemerkung |
|---|---|---|---|---|
| `fest` | übersetzt | PR1 | `*BOUNDARY <F…>, 1, 3, 0` | alle Verschiebungen gesperrt |
| `scharnier` | übersetzt | PR1 | wie `fest` | Altprojekte (Doku 11) |
| `gleitend` | übersetzt | PR1/PR2 | je Knoten n·u = 0: achsparallel `*BOUNDARY`, sonst `*EQUATION` (eben: Flächennormale, gekrümmt: Knotennormale) | PR2: Stufenform je Knoten (§ 5.3), kein `*TRANSFORM` mehr |
| `zylinder` | übersetzt | PR2 | `*EQUATION` je Knoten radial / tangential / axial je `cyl_lock` | Achse aus den Netzknoten (Normalen + Kreisanpassung) |
| `elastisch` | übersetzt | PR2 | `SPRING1` je Flächenknoten und Richtung, k = Bettung · Knotenfläche (konsistenter Anteil) | wie Schnellmodus; Ecken ebener Tri6 tragen 0 |
| `gelenk_punkt` | übersetzt | PR2 | `*RIGID BODY, REF NODE, ROT NODE`; `*BOUNDARY` REF 1–3 | RBE2 wie Schnellmodus; Reaktion aus `*NODE PRINT` |
| `gelenk_achse` | übersetzt | PR2 | wie Punkt, Drehknoten quer zur Achse gesperrt (`*BOUNDARY`/`*EQUATION`) | Achse `hinge_axis` oder Zylinderachse |
| `verschiebung_normal` | übersetzt | PR2 | achsparallel `*BOUNDARY = −Wert`; sonst `*EQUATION` n·u + Wert·u_H = 0 mit Hilfsknoten H | positiv = in das Bauteil |
| `verschiebung_vektor` | übersetzt | PR1 | `*BOUNDARY <F…>, k, k, Wert` je gesetzter Komponente | `None` = frei |
| `verschiebungsfeld` | später | – | `*BOUNDARY` je Knoten | nur intern im Submodell des Schnellmodus (Funktion, nicht gespeichert) |
| `kraft_normal` | übersetzt | PR1/PR2 | eben: `*CLOAD` konsistent, F·(−n); gekrümmt: `*DLOAD` p = F/A | gekrümmt in PR2 |
| `kraft_vektor` | übersetzt | PR1 | `*CLOAD` konsistent (F/A gleichmäßig) | Resultierende exakt |
| `druck` | übersetzt | PR1 | `*DLOAD <Element>, P<Seite>, p` | folgt der Fläche bei NLGEOM |
| `moment` | übersetzt | PR2 | `*CLOAD` aus t(x) = α × (x − c) | statisch gleichwertig, Nm → N·mm |
| `schraube` | später | PR6 | `*PRE-TENSION SECTION`, Kraft im Anziehschritt, danach fest | Konflikt mit `*TIE` (§ 1.5) |
| `lagerlast` | übersetzt | PR2 | `*CLOAD` aus p₀ cos θ | |
| `fernlast` | übersetzt | PR2 | `*CLOAD` aus F/A + α × (x − c) | RBE3-artig |
| `punktlast`, `kantenlast` | übersetzt | PR2 | `*CLOAD` auf Flächenstücke im Umkreis r | r = 2,5 Elementkanten (Median) statt 2,5 Voxel (Hinweis) |
| `starre_kopplung` | übersetzt | PR2 | `*RIGID BODY`; F am Bezugs-, M am Drehknoten | RBE2 |
| `schwerkraft` | übersetzt | PR1 | `*DLOAD, EALL, GRAV, Betrag, Richtung`; `*DENSITY` ρ·10⁻⁹ | m/s² → mm/s² |
| `temperatur` | übersetzt | PR1 | `*INITIAL CONDITIONS, TYPE=TEMPERATURE` 0; `*TEMPERATURE NT<k>, ΔT` je Schritt; `*EXPANSION` α | ohne α → Meldung |

**Werte je Lastfall und Schritt:** in jedem `*STEP` alle Lasten mit ihrem Gesamtwert dieses Schritts (Wert im Lastfall ×
Faktor, `OP=MOD`); eine einmal wirkende Last steht in späteren Schritten mit Faktor 0 als 0 da (ccx rampt im Schritt vom
alten auf den neuen Wert). Lager wirken in allen Schritten. Vorgegebene Verschiebungen bleiben in allen Schritten als
Zwangsbedingung mit Wert × Faktor (Faktor 0 → festgehalten bei 0; mit dem Schnellmodus in PR4 abgleichen).
**Werkstoffe** (`werkstoff_karten`): `*ELASTIC`; `*PLASTIC` (Kennlinie, `HARDENING=KINEMATIC` wahlweise); `*HYPERELASTIC`
NEO HOOKE / MOONEY-RIVLIN / YEOH (Ogden mit PR5); immer `*DENSITY`, mit α `*EXPANSION`.

### 4.2 Kontaktarten (`auftrag.KONTAKT_UEBERSETZUNG`)

| Kontaktart | Status | Paket | CalculiX |
|---|---|---|---|
| `bonded` | übersetzt | PR2 | gemeinsames Netz der Fuge (Gmsh `fragment`), kein `*TIE` (§ 1.5, § 5.2); Flächen müssen aufeinanderliegen |
| `no_separation` | später | PR6 | `*CONTACT PAIR`, `PRESSURE-OVERCLOSURE=TIED` ohne Reibung (Verhalten beim Gleiten prüfen) |
| `frictionless` | später | PR6 | `*CONTACT PAIR, TYPE=SURFACE TO SURFACE`, `PRESSURE-OVERCLOSURE=LINEAR` |
| `frictional` | später | PR6 | wie oben + `*FRICTION` μ |

### 4.3 Fehlerfälle (Texte für Anwender: Titel, Ursache, Abhilfe)

| Fall | erkannt in | Meldung |
|---|---|---|
| ccx fehlt | `finde_ccx` → `RechenkernFehlt` | „Rechenkern CalculiX nicht gefunden“ – Ordner `rechenkern\bin` oder `FEM_CCX`; Schnellrechnung bleibt nutzbar |
| Randbedingung nicht übersetzbar | `Auftrag.uebersetzbarkeit` (vorher), `InpSchreiber` → `NichtUebersetzt` | Name, Kennung, „folgt mit PR…“ und Grund |
| Auftrag widersprüchlich | `Auftrag.pruefen`, `AuftragFehler` | Fläche fehlt, Kennung passt nicht zum Typ, Werkstoff ungültig, ΔT ohne α, Kennlinie ungültig |
| Fläche der Randbedingung nicht in der Geometrie | `flaeche_zu_hash` | „Fläche … gibt es in der Geometrie nicht (Abstand …)“ |
| Netz ungültig | ccx „nonpositive jacobian“ | „Netz ungültig“ – feiner/anders vernetzen, Geometrie bereinigen |
| keine Konvergenz | „too many cutbacks“, „increment size … smaller than …“ | Lastschritte, Lagerung, Kennlinie, Spalt |
| Gleichungssystem singulär | „singular“, „pivot“ | Starrkörperbewegung, freies Bauteil |
| Speicher | „not enough memory“/„alloc“ bzw. Wächter (`ram`) | gröber vernetzen, Programme schließen |
| Eingabedatei fehlerhaft | „*ERROR reading“ | Programmfehler – Arbeitsordner bleibt, an die Entwicklung |
| Absturz | Code ≠ 0 ohne „Job finished“ | „Rechnung fehlgeschlagen … (Absturz)“ |
| Abbruch / Zeitlimit | `abbrechen()` / Wächter | „Rechnung abgebrochen“ / „Zeitlimit erreicht“ |
| Vernetzer-Prozess scheitert | Code ≠ 0 (`python_meldung`) | „Vorbereitung fehlgeschlagen“ mit den letzten Zeilen |
| Vernetzen nicht möglich (PR2) | Vernetzer: Zeile „FEHLER …“, Code 2 (`NetzFehler`) | „Vernetzen nicht möglich“ mit Ursache und Abhilfe: Flächenzuordnung mehrdeutig/unvollständig, Verbund mit Spalt oder Überschneidung, Netz ungültig, Obergrenze der Freiheitsgrade, Größenfeld (PR3) |

Bei jedem Fehler bleibt der Arbeitsordner mit `auftrag.json`, Netz, `.inp` und Protokollen stehen (Fehlersuche).


## 5. Lineare Präzisionsrechnung (PR2)

### 5.1 Aufruf und Ablauf

```python
from src.fem_api import praezise_rechnen
e = praezise_rechnen("projekt.json", h_max=None, h_min=None, kruemmung=None, verfahren_3d=None, fhg_max=None,
                     lastfaelle=None, threads=None, zeitlimit_s=None, rueckmeldung=None, abbruch=None)
lf = e.lastfall(1)                    # LastfallErgebnis: felder (letzter Schritt), schritte (je Lastschritt)
lf.felder["nodal_stress_vm"]          # Schlüssel wie computed_results; support_reactions je Lager (Kraft, Moment)
e.werte_an([[0, 0.5, 0.5]], "nodal_stress_xx")   # Tet10-Sonde (quadratische Formfunktionen)
e.gitter()                            # pv.UnstructuredGrid QUADRATIC_TETRA mit den Anzeigenamen
```

`projekt`: Pfad der Projektdatei, Projektdaten (dict) oder ein geladenes `fem_api.Projekt` (aktuelle Werte). Ohne Fenster,
ohne GPU. `src/praezise/rechnung.py` (`rechne`) führt die Phasen aus § 2.2 aus: Vorabprüfung (nicht übersetzbare
Randbedingungen und Kontakte → `NichtUebersetzt` vor dem Vernetzen), Arbeitsordner, Vernetzer im eigenen Prozess,
je Lastfall `.inp` + ccx, Lesen. Fortschritt über `rueckmeldung(Fortschritt)` (Phasen vernetzen, schreiben, rechnen,
lesen), Abbruch über `abbruch()` → True (Prozess wird beendet). Fehler → `RechnungFehler` mit Meldung, Arbeitsordner
bleibt stehen.

Gitterausrichtung (F21): Die Präzisionsrechnung braucht keinen Rahmen und rechnet im Modellsystem. Werte der
Randbedingungen stehen im Projekt schon im Modellsystem, nur die Flächen-Hashes stehen im gedrehten Rahmen – deren
Schwerpunkt wird mit Rᵀ zurückgedreht (`auftrag.flaeche_zu_hash`; H6A und H8A bestehen damit).

Deckungsgleiche Flächen zweier Bauteile (XE1, v5.3.57): Zwei Bauteile, die Stirn an Stirn liegen, haben an der Fuge Flächen
mit demselben Hash. Die Projektdatei speichert deshalb je Randbedingung das Bauteil jeder Fläche (`"face_parts"`, gleich lang
wie `"hashes"`; `bc_arten.flaechen_teile`). Laden, Rückgängig, Gitter ausrichten und der Exact-Auftrag (`auftrag_aus_projekt`,
`nummern`) suchen die Fläche dann nur in diesem Bauteil (passt sie dort nicht mehr, wie früher in allen). Vorher nahm Exact das
erste, das Laden in Rapid das letzte Bauteil – ein Lager oder eine Last auf der Fuge konnte am falschen Bauteil sitzen
(Prüffall `tests/test_xe1.py` Teil A: Lager auf der Fuge von Bauteil B → Exact „Bauteil_2 kann sich frei bewegen“).
Ältere Projekte ohne `"face_parts"`: Exact wählt dasselbe Bauteil wie Rapid beim Laden (das letzte, `flaeche_zu_hash(…,
letzte=True)`) und meldet „Fläche liegt deckungsgleich auf zwei Bauteilen … Projekt neu speichern“.

### 5.2 Vernetzer (`vernetzer.py`, eigener Prozess)

`python -u -m src.praezise.vernetzer <Arbeitsordner>` liest `auftrag.json` + `modell.brep`, schreibt `netz.npz` und
`netz_info.json` (Zuordnung, Kennzahlen, Netzgüte, Zeiten). Gmsh wird nur in diesem Prozess geladen.

1. **Volumen → Bauteil** über Schwerpunkt und Volumen der Körper je Bauteil (OCP liest die `.brep`).
2. **Flächenzuordnung streng:** je Gmsh-Fläche Schwerpunkt/Diagonale + Inhalt relativ gegen die Programmflächen desselben
   Bauteils; zugeordnet bei Abweichung ≤ 10⁻⁶, **mehrdeutig**, wenn die zweitbeste ≤ 10⁻⁴ (Abbruch mit Flächen und
   Abweichungen), jede Programmfläche genau einmal (sonst Abbruch). H3: 7/7, Abweichung 5·10⁻¹⁷, Abstand zur
   zweitbesten 0,014, Reihenfolge wie im Programm.
   **Gleichstand (GW2, v5.3.88):** passen Schwerpunkt und Inhalt zu mehreren Flächen (Gewindeflanken: gleicher Inhalt,
   Schwerpunkt beide auf der Achse, Abstand 2·10⁻⁵ mm), entscheidet eine Punktprobe: ein Punkt im Inneren der Gmsh-Fläche
   muss auf genau einer Kandidatenfläche liegen (≤ 10⁻⁶·Diagonale), alle anderen ≥ 100-fach weiter weg; sonst weiter
   „mehrdeutig“. Ohne Gleichstand unverändert. Kennzahl `n_punktprobe` in der Zuordnung.
   **Starre Kopplung mit Kontakt (GW2, v5.3.94):** mit Kontakt reibungsfrei/Reibung und ohne große Verformungen schreibt
   `inp_schreiben` die starre Kopplung (Fernpunkt, Gelenk, starre Kopplung) als lineare *EQUATION u_i = U + θ × (x_i − X_r)
   (θ = Verschiebung des Drehknotens) statt *RIGID BODY. Mit *RIGID BODY verlor die Spindel je nach Lastfläche ±12 % des
   Drehmoments (10 344 / 13 171 N statt 11 781 N), Momente am Drehknoten ohne Gegenmoment; Fehler wächst mit der Drehung
   (test_gw2 Teil I: Würfel E = 200 MPa −2,10 statt −10 Nm). Linear: 11 774 N (−0,05 %), mit Reibung μ 0,1 5 480 N (Hand
   5 460, +0,4 %). Ohne Kontakt, starre Bauteile, große Verformungen: weiter *RIGID BODY.
   **Rollentausch (GW2):** `kontakt.verlaengerte_flaechen` zählt Druckknoten jenseits einer Kante nur, wenn der Kontakt dort QUER
   über die Kante rollt (Relativverschiebung in der Tangentialebene quer > Spaltgrenze und ≥ ½ längs, `_rollt_nicht`). Am Gewinde
   (Gleiten entlang der Zahnkante) und unter der Bohrungskante (nur Andrücken) tauschte die Regel vorher die Rollen – Spindel
   3 613 s, 0 N; jetzt ein Durchlauf, 57 s, 11 774 N. P18 (Schnapphaken, Rollen über die Kante) wie vorher (Teilvalidierung GW2: R_x/R_z −2,05 % statt −2,33 %, Toleranz ±2 %, rot wie zuvor).
   **Netz mit Rapid-Vorlauf (GW2):** `Steuerung.vorlauf_fhg_faktor` = 1,0 – höchstens so viele FHG wie das Netz ohne Vorlauf gleicher
   Feinheit (Spindel Grob 291 885 → 66 309 FHG); Rapid verteilt die Elemente.
   **Drehvorgabe in Lastschritten (GW2):** der Fernpunkt mit Weg/Drehung ≠ 0 hat einen Faktor je Lastschritt (Wert am
   Drehknoten × Faktor, `_werte`); die Prüfliste verlangt „große Verformungen“ ab 5° und je Lastschritt höchstens 170°
   Zuwachs (360° in ≥ 3 Lastschritten; geprüft in `test_gw2` Teil G mit 4 × 90°).
3. **Verbund** (`bonded`): die Volumen beider Bauteile werden mit `occ.fragment` gemeinsam vernetzt – an der Fuge
   gemeinsame Knoten, kein `*TIE` (§ 1.5). Überschneiden sich die Bauteile oder berühren sie sich nicht (Spalt), bricht
   der Vernetzer mit Meldung ab. Flächen, die das Fragmentieren teilt, werden über Punkte im Inneren der Gmsh-Fläche der
   Programmfläche zugeordnet, auf der sie liegen (OCP-Abstand ≤ 10⁻⁶·Diagonale); eine Fuge gehört zu beiden Bauteilen.
   W3 (Bimetall): 303 gemeinsame Knoten, alle Flächen unverändert zugeordnet (der Weg über geteilte Flächen ist dort
   nicht nötig und noch an keinem Fall geprüft).
   **PM1/XK1 (v5.3.47/v5.3.55):** je Paar wird `occ.fragment` zuerst an **Kopien** in beiden Reihenfolgen probiert und
   geprüft (Masse > 0, Volumensumme, keine Fläche vom Inhalt 0 – G2, Zapfen in passender Bohrung). Das eigentliche
   Fragmentieren läuft danach an den **Originalen** in der geprüften Reihenfolge (`_fragment_original`), die
   Bauteilzuordnung kommt aus der Probe (Masse + Schwerpunkt). Grund (XK1, RG-02): das Ergebnis der Kopien zu übernehmen
   trennte bei Verbund-Ketten (Schraube ↔ Mutter und Schraube ↔ Platte, Stapel aus drei Quadern) die Fuge des
   früheren Paars wieder (P29: 0 statt 132 gemeinsame Knoten Schraube ↔ Mutter, CalculiX konvergierte nicht). Nach
   jedem Paar prüft der Vernetzer alle bisherigen Verbund-Paare auf gemeinsame Flächen und bricht sonst mit Meldung ab.
   Scheitern beide Reihenfolgen, bleibt der Rückfall über OpenCASCADE (geteilte geschlossene Flächen). Er nimmt alle
   Volumen mit, die über frühere Verbund-Paare schon am Paar hängen (`_verbundene_nachbarn`, auch über mehrere Stufen),
   damit deren Fugen gemeinsam neu aufgebaut werden; die Nachbarn behalten ihr Bauteil (Masse + Schwerpunkt). Vor XK1
   blieb bei der korrigierten Prüfbaugruppe dadurch ablaufseite ↔ Grundplatte getrennt (Exact unsymmetrisch, u_z der beiden
   gleichen Stangen 0,418 / −0,008 mm; jetzt 0,354 / 0,341 mm).
4. **Netz:** Tet10 mit gekrümmten Mittelknoten, Delaunay + Netgen-Optimierung (Standard) oder HXT, Optimierung hoher
   Ordnung 2, Größe h_max mit Krümmungsanpassung (`kruemmung` Elemente je Vollkreis), h_min Untergrenze. Kanten und
   Flächen werden nacheinander vernetzt (`Mesh.MaxNumThreads1D/2D = 1`): mehrkernig war das Netz bei gleicher Eingabe
   verschieden (T03: 19 761 bzw. 20 133 FHG); jetzt bitgleich (Test). Größenfeld aus dem Voxelergebnis: PR3.
5. **Prüfung** jedes Tet10 an Ecken und den 4 Integrationspunkten (`tet10_ungueltig`, wie ccx); gekrümmte Elemente mit
   nicht positiver skalierter Jacobi-Determinante werden begradigt, bleibt eines ungültig: HXT → einmal Delaunay,
   sonst Abbruch. Obergrenze `fhg_max` (Standard 500 000) → Abbruch mit Abhilfe.

**Netzgüte** (`netz_info["guete"]`): Tetraeder, Knoten, FHG, Volumen, Kantenlänge min/mittel/max, kleinste skalierte
Jacobi-Determinante (min, 0,1-%-Quantil, Zahl < 0,1), Gamma min/mittel, Seitenverhältnis max/99 %/mittel, begradigt,
ungültig.

**Standardgröße** h_max = Diagonale/20, h_min = h_max/20, 12 Elemente je Kreis: für kompakte Körper gut (Lamé −0,20 %,
Kragbalken ≤ 0,87 % bei 4 500 FHG), für **dünne Wände zu grob** – H3 (1 mm dick, h_max 3,5 mm) traf den Messpunkt nur
zufällig (−1,45 %), das Dickenprofil war falsch (Symmetrieebene 23,5 statt ≈ 29,6 MPa). Bis das Größenfeld aus dem
Voxelergebnis kommt (PR3), tragen die Suite-Fälle ihre Netzvorgaben (`"netz"` in der .probes.json) wie die
Voxelfälle ihre Auflösung.

### 5.3 Lager und vorgegebene Verschiebungen: Stufenform je Knoten

Jede Randbedingung liefert je Knoten Zeilen a·u = c·w_h (a Richtung, w_h vorgegebener Wert der Randbedingung h im
Schritt). Je Knoten kommen alle Zeilen in die reduzierte Stufenform (volle Pivotsuche, `inp_schreiben.stufenform`):
Zeile mit einer Richtung → `*BOUNDARY` (Wert je Schritt, „n, 1, 3, 0“ zusammengefasst), mit mehreren → `*EQUATION`
(Pivot abhängig; inhomogen über einen Hilfsknoten je Randbedingung, Freiheitsgrad 1 = Faktor des Schritts). Abhängige
Freiheitsgrade erscheinen in keiner anderen Gleichung (keine MPC-Kaskade wie in PR0 § 1.5), Kanten zweier schräger
Gleitflächen und Fest + Gleit am selben Knoten sind ohne Sonderfall richtig; Widersprüche werden übergangen und als
Hinweis gemeldet. Gelenk und starre Kopplung: `*RIGID BODY` (Bezugs- und Drehknoten als Hilfsknoten); ein Knoten der
gekoppelten Fläche darf keine weitere Zwangsbedingung haben (Meldung).

### 5.4 Lasten und Lagerreaktionen

Verteilte Lasten (Moment, Fernlast, Lagerlast, Punkt-/Kantenlast) als Spannungsvektor t(x) wie im Schnellmodus,
konsistent auf die Tri6 integriert (6-Punkt-Gauß, `Netz.knotenlasten_feld`); Resultierende und Moment mit derselben
Quadratur exakt (Test: Moment, Fernlast, Punkt-/Kantenlast auf 10⁻¹⁰). Kraft normal auf gekrümmter Fläche: Druck F/A.

**Reaktionen** (`support_reactions` je Lager, Reihenfolge der Lager im Projekt, Kraft N, Moment N·mm um den
Flächenschwerpunkt bzw. Gelenkpunkt): ccx gibt als RF die **innere** Knotenkraft aus – eine Last direkt auf einem
Lagerknoten fehlt darin. Reaktion = RF − äußere Knotenlast (`InpSchreiber.aeussere_kraefte`: Einzelkräfte, Druck,
Schwerkraft konsistent). Ohne Abzug fehlten bei H9 17 N von 2 000 N (−0,8 %), mit Abzug Σ F_z = 2 000,002 N.
Ein Knoten mehrerer Lager (Kante) gibt jedem Lager den Anteil in dessen Richtungen (kleinste Norm,
`reaktions_aufteilung`); ohne Aufteilung trug das Gleitlager y = 0 der Lochplatte 5,6 N in x. Elastisches Lager: −k·u
je Feder. Gelenk: Bezugs-/Drehknoten über `*NODE PRINT` (die .frd enthält Knoten ohne Element nicht), abzüglich der
Lasten auf der gekoppelten Fläche. Genauigkeit: RF steht in der .frd mit 6 Stellen → Summen auf ≈ 10⁻⁵·|F|.

### 5.5 Werte an Punkten: `Tet10Sonde`

`pv.sample` wählte an gekrümmten Rändern von Tet10 falsche Elemente (H3, Punkt auf dem Lochrand: 16,9 statt
Knotenwert 30,7 MPa, mit `tolerance` je nach Wert richtig oder falsch). `frd_lesen.Tet10Sonde`: Kandidaten über die
Elementmittelpunkte (KD-Baum), je Kandidat Newton auf x(ξ) = Σ N_i(ξ)·X_i, gewählt wird das Element, in dem der Punkt am
tiefsten liegt; knapp außerhalb (Punkt auf dem exakten Rand) bis 2 % der Elementkoordinaten mit den Formfunktionen
fortgesetzt. Der Läufer und `PraeziseErgebnis.werte_an` nutzen sie.

### 5.6 Validierung P1–P4 und Vergleich mit der Voxelrechnung

Fälle `validation/cases/P*.json` (Projekt mit der STEP-Datei des Voxelfalls) + `.probes.json` mit `"modus": "praezise"`,
`"vergleich"` (Voxelfall) und `"netz"` (Vorgaben); gleiche Randbedingungen und Messgrößen wie der Voxelfall, Toleranzen
gleich bzw. bei P1 (Lamé) ±1 %. Läufer: `run_case_praezise` (kein Fenster, keine GPU, keine Nachrechnung).

| Fall | Messgröße | Soll | Voxel (Suite 26.10.) | **Präzise** |
|---|---|---|---|---|
| P1 ↔ T03 Lamé | σθ innen | 166,67 MPa | −1,93 % | **−0,20 %** |
| | σr innen | −100 MPa | +0,16 % | **+0,13 %** |
| | σθ außen | 66,67 MPa | +0,03 % | **+0,00 %** |
| | Von-Mises innen | 233,33 MPa | −1,16 % | **−0,17 %** |
| | u_r innen | 0,018730 mm | −0,04 % | **−0,01 %** |
| | Netz, Zeit | | 516 420 Voxel, 8,6 s | 19 950 FHG, 5,9 s (Rechnung 2,8 s) |
| P2 ↔ H3 Lochplatte | σxx Lochscheitel | 30,003 MPa | **−11,66 %** | **+3,05 %** |
| | Netz, Zeit | | 1 279 920 Voxel, 15,9 s | 126 423 FHG, 13,4 s (h_max 1, h_min 0,02, 48/Kreis) |
| P3 ↔ T02 Kragbalken | u_z Ende | −0,95981 mm | +0,71 % | **+0,87 %** |
| | σxx oben / unten L/2 | ±75 MPa | −0,01 / +0,01 % | **−0,05 / −0,07 %** |
| | Netz, Zeit | | 80 000 Voxel, 5,4 s | 4 452 FHG, 4,4 s |
| P4 ↔ H1 Rohr schräg | Von-Mises innen Mittel / größte Abw. | 233,33 MPa | −2,03 / −3,72 % | **−0,48 / −2,30 %** |
| | Von-Mises außen Mittel / größte Abw. | 66,67 MPa | +1,60 / +2,54 % | **−0,01 / −2,33 %** |
| | Netz, Zeit | | 455 380 Voxel, 26,4 s | 73 458 FHG, 11,5 s (30/Kreis) |

Zeiten: Fallprozess gesamt (Import, Vernetzen, ccx, Lesen; 8 Threads); Voxelzeiten aus `history.jsonl` (Suite mit 3
Fällen gleichzeitig). H3 präzise **+3,05 %** ist der räumliche Effekt der 2 mm dicken Platte bei ν = 0,3 (fein
konvergiert +3,3 %, PR0 +2,7 % bei 496 000 FHG; die Heywood-Lösung ist eben). Der Kragbalken liegt präzise wie im
Voxelmodell knapp über der Balkentheorie (Einspannung des 3D-Körpers; 117 000 FHG: +0,70 %). Alle übrigen Voxelfälle ohne
Kontakt und Schraube bestehen im Präzisionsmodus mit dem Standardnetz bis auf H1 (Standardnetz zu grob, größte
Abweichung −10,5 %) und K1 (dünne Lochplatte, −7,9 %; wie H3 ein Fall für feinere Vorgaben bzw. PR3), Doku 33 „PR2“.

### 5.7 Grenzen (PR2)

* Verbund nur bei aufeinanderliegenden Flächen (kein Spalt, keine Überschneidung) – Spalt schließen; `*TIE` als
  Ausweg erst, wenn ein Fall es verlangt (PR6).
* Kontakt mit Abheben/Reibung, Schraubenvorspannung: PR6; nichtlineare Werkstoffe/große Verformungen: PR4/PR5 (die
  Karten sind geschrieben, nicht validiert).
* Netzfeinheit ohne Voxelergebnis (PR3): dünne Wände brauchen Vorgaben (§ 5.2).
* ΔT verschieden je Bauteil an einer Verbundfuge: der Fugenknoten bekommt den Wert eines der beiden Bauteile.
* Reaktion eines Knotens mit vorgegebener Verschiebung zählt nicht zu einem Lager.

## 6. Netzsteuerung (PR3, PR3b)

**Idee:** Die Voxelrechnung (GPU, schnell) ist der grobe Vorlauf; aus ihrem Ergebnis entscheidet die Netzsteuerung, wo
das Tet10-Netz fein sein muss – dort, wo ein grobes Netz die Spannungsspitzen falsch rechnen würde (Krümmung des
Spannungsfelds), nicht dort, wo die Spannung nur hoch ist. Keine zusätzliche ccx-Rechnung.

**Ergebnis PR3b** (Doku 33 „PR3b“; Bezug = Konvergenzlösung desselben Modells, keine unabhängige Referenz):

| Fall | gleichmäßig | gesteuert | Einsparung |
|---|---|---|---|
| Kerbe (Bezug 623 622 FHG) | 262 824 FHG, 49 s, größte Abw. 2,89 % | Stufe 1: 98 253 FHG, 17 s (3,5 s Feld), 0,73 % | ≥ 63 % FHG, ≥ 65 % Zeit, genauer |
| Referenzhalterung (Bezug 639 642 FHG, ±0,3 %) | 435 372 FHG, 74 s, 2,85 %; 669 717 FHG, 124 s, 2,14 % | Stufe 3: 442 413 FHG, 66 s (10 s Feld), 0,80 % | ≥ 34 % FHG, ≥ 47 % Zeit (gleichmäßig erreicht 0,8 % erst bei geschätzt ~2,9 Mio. FHG, nicht rechenbar) |
| H3 (Bezug 293 490 FHG) | 126 423 FHG, 11 s: Scheitel −0,23, Oberfläche −6,2 % | Stufe 3: 155 910 FHG, 23 s: −0,42 / −0,08 / Flanke −2,34 % | Oberfläche genauer, nicht billiger |

**Regler** „nur Spitzen genau ↔ überall genau“ (`STUFEN`, `STUFE_STANDARD = 3`, `stufe_steuerung(stufe, **weitere)`,
`steuerung_aus({"stufe": n})`, `praezise_rechnen(…, steuerung={"stufe": n})`; Bedienung PR7): Stufe 1 Fehlerziel 0,04 /
Mindestbezug 0,7 · 2: 0,02/0,5 · 3: 0,01/0,3 (Standard) · 4: 0,005/0,3 · 5: 0,0025/0,15.
**Seit NZ1 (v5.2.4) neu:** 1: 0,16/0,7 · 2: 0,08/0,7 · 3: 0,04/0,7 (Standard) · 4: 0,02/0,5 · 5: 0,01/0,3 (Gründe und Messung Doku 33 „NZ1“); Elemente über die Kontaktbreite Grob/Mittel/Fein 2/3/5; Rapid-Kontaktterm im Feld = Hauptseitengröße; Vorprüfung des Arbeitsspeichers senkt die Obergrenze der Freiheitsgrade im Programm (`fhg_grenze_speicher`). Die hier genannten Zahlen davor gelten für die alten Stufen. Kerbe: 98 253 / 121 263 /
250 869 / 544 650 FHG; H3: Stufe 1 119 955 FHG (Flanke −6,75 %: spannungsarm, bewusst grob), Stufe 5 513 729 FHG (alle
≤ 0,36 %). Bei Referenzhalterung bestimmt die Obergrenze FHG die Größe (Stufe 1–3 ≈ 430 000–450 000 FHG).

`src/praezise/netzsteuerung.py` (ohne Qt/Gmsh/GPU): `groessenfeld(auftrag, shapes, voxel=None, steuerung=None)` →
`Groessenfeld` (kartesisches Gitter im Modellsystem, h und Ursache je Knoten, Materialmaske, Singularitätspunkte).
Voxelauswertung (`voxel_zellen`, PR3b) auf einem dichten Zellgitter: große Modelle fassen k³ Voxel zu einer Zelle
zusammen (Hüllquader ≤ `zellen_max` = 4 Mio. Zellen; Referenzhalterung k = 2), Differenzen als Feldverschiebungen, Teilzellen am
Rand mit Gradientenkorrektur auf die Zellmitte (lineares Feld exakt). Das Zusammenfassen glättet zugleich das Rauschen der
Voxeltreppe, das vorher Referenzhalterung überall fein machte.
Anforderungen (Minimum): Spannungshöhe (Plan 1.3, α = 0,8, p = 2, untere Grenze 0,5·h_max), Krümmung des
Spannungsfelds h = √(8·Ziel·σ_b/|∂²σ|) (zweite Differenz der Zellspannungen, σ_b örtlich ≥ Mindestbezug·σ_max*),
Verformung (|∇u| > 1 %), Kontakt (Breite/10), Wanddicke (2 Elemente bei Biegung, sonst 1; ohne Voxelergebnis 2),
konkave Radien (24 je Kreis; mit Voxelergebnis nur belastete), Rundungen als Randschicht (belastet `kruemmung` je Kreis, unbelastet 6 je Kreis – Gmsh-Krümmungsanpassung ist mit Feld aus), an Singularitäten (Innenkante, Lagerrand, Punktlast) nicht feiner als 0,5 Voxelkanten.
EX1 (E4): Bezug σ_max* der relativen Kriterien ist mit großem Gleiten der größte 99,5-%-Wert der Von-Mises-Spannung über
die Stellungen (`VoxelDaten.sigma_bezug`) – ein eingerastetes, fast entlastetes Endbild (Schnapphaken σ_max 1,4 statt
55 MPa) verfeinerte sonst Rauschen bis zur FHG-Obergrenze (P18 Grob: 491 000 statt 28 600 FHG, 88 statt 7 s). Kontaktzone
ohne Deckel auf die Voxelkante; Kontaktgrößen der Netzsteuerung ohne zweites Teilen in der Kontaktzone und mit dem
FHG-Faktor angehoben.
Danach Untergrenze, Übergang ≤ 1,5 je Element (1-Norm-Kegel, exakt), FHG-Obergrenze über den Voranschlag
15,01·∫dV/h³ + 20,86·∫dA/h² (geeicht an 20 Läufen: gemessen/Voranschlag 0,79…1,26; H3 darunter, Referenzhalterung darüber – mit zwei
Termen nicht enger). Überschreitet das Netz die Obergrenze des Vernetzers, skaliert der Vernetzer das Feld einmal auf 95 %
der Grenze nach und vernetzt neu statt abzubrechen (Kerbe 251 000 → 198 330 FHG bei Grenze 200 000; `netz_info
["groessenfeld"]["nachskaliert"]`). Vernetzer: Gmsh-Feld „Structured“ (Binärdatei `groesse.bin`),
`MeshSizeExtendFromBoundary 0`. Aufruf: `praezise_rechnen(projekt, groessenfeld=Ergebnis | "geometrie" | VoxelDaten |
Groessenfeld, steuerung={"stufe": 1–5, …})`; Vorschau für PR7: `Groessenfeld.pyvista()`, `fhg_schaetzung()`.
**Verworfen (PR3b):** Nachverfeinerung aus dem Präzisionsergebnis (Kerbe 98 253 → 49 686 FHG, Fehler 0,73 → 2,89 %;
Referenzhalterung → 138 s, 0,80 → 2,69 %), Randzellen ausblenden (Spitzen liegen an der Oberfläche: Referenzhalterung,30 statt 0,80 %),
Krümmung auf mehreren Längen (kaum Wirkung, +3 s).
**Feldzeit:** Referenzhalterung → 12 s (Voxel 10,6 → 5,7 s, Maske 3 s, Wanddicke 2 s), Kerbe 5,3 → 3,5 s, H3 8 → 7 s – Ziel
≤ 3 s bzw. ≤ 10 % von Netz+Rechnung noch nicht erreicht (offen: Maske, Wanddicke, Streuen auf das Gitter bei H3).
**Bezug für große Modelle:** ccx-Löser `ITERATIVE CHOLESKY` (Messskript `loeser=iterativ`) konvergiert bei Referenzhalterung (450 426
FHG: gleiche Werte wie SPOOLES, 138 statt 31 s); fein nur um die Messstellen (`fein_h`, `fein_r`), da der Speicher (≈ 7 GB
frei) für überall fein nicht reicht. Die Referenzlösung des Referenzhalterung-Datensatzes (lineare Tetraeder, andere Lager-/
Lastmodellierung) taugt für 1-%-Aussagen nicht.

### 6.1 Grundfeinheit Grob/Mittel/Fein wirksam (UA2, U05/U42)

**Befund (Doku 33 „UA2“):** Bis v5.2.0 änderte die Grundfeinheit nur h_max (Diagonale/10/20/40). Das Netz bestimmen aber
die Geometrieterme (Wanddicke, Rundungen, Innenkanten): Voranschlag ohne Schnellergebnis Lochplatte P2 Grob = Mittel = Fein
(roh 722 000 FHG, alle an der Obergrenze 500 000; 1-mm-Platte → 2 Elemente über die Dicke = 0,5 mm überall), Schnapphaken
Grob 25 447 / Mittel 30 121 (echtes Netz 32 100 / 36 705 FHG), Referenzhalterung roh 1,32 Mio. bei allen drei. Der Regler Stufe 1–5
ändert nur die Spannungsterme und wirkt **nur mit Schnellergebnis** (ohne: alle Stufen gleich).

**Jetzt** (`netzsteuerung.FEINHEITEN`, `feinheit_werte(feinheit, stufe, diagonale, **erweitert)`, `steuerung_aus({"feinheit":
…})`): die Feinheit setzt auch die Geometrieterme; „Mittel“ = die bisherigen Werte (Netze, Prüfungen und Suite unverändert).

| | Teiler h_max | Elemente über Wand (Biegung / Membran) | je Vollkreis Kerbe / Form | Innenkante | Kontakt-Teiler |
|---|---|---|---|---|---|
| Grob | 10 | 1 / 0,5 | 12 / 6 | 0,5·h_max | 2 |
| Mittel | 20 | 2 / 1 | 24 / 12 | 0,25·h_max | 3 |
| Fein | 40 | 3 / 1,5 | 36 / 18 | 0,15·h_max | 5 |

Gemessen (echte Netze, Stufe 3, ohne Schnellergebnis): Schnapphaken Grob 14 052 / Mittel 36 705 / Fein 97 047 FHG (Grob
0,38 × Mittel, vorher 0,87 ×); Lochplatte Grob 112 146 / Mittel 415 134 (0,27 ×); Referenzhalterung Grob 363 261 (Mittel an der
Obergrenze). Mit Schnellergebnis Lochplatte Stufe 3: Grob 81 903 / Mittel 155 847 FHG. „Fein“ wirkt nur, solange die
Obergrenze nicht greift (Lochplatte: roh 1,97 Mio. → auf 500 000 vergröbert, dann sogar etwas gröber als Mittel) – die
Schätzung im Dialog sagt es. Im Einstellungsdialog ist der Regler ohne aktuelles Schnellergebnis gesperrt (Text sagt warum).
Überschreitet das Netz die Obergrenze, vergröbert der Vernetzer jetzt bis zu zweimal (`NACHSKALIEREN_MAX`; Referenzhalterung Mittel
brach vorher mit 515 052 FHG ab) und nimmt die Kontaktgrößen mit.

### 6.2 Erweiterte Einstellungen (UA2, U22)

Knopf „Erweiterte Einstellungen …“ im Dialog „Präzise – Einstellungen“ (`src/ui/netz_einstellungen.py`,
`NetzEinstellungen`): größte/kleinste Elementgröße, Elemente über die Wanddicke, Elemente je Rundung, Übergang (sanft 1,3 /
normal 1,5 / rasch 1,8), Elementtyp (Tet10, fest), Kontaktflächen (automatisch / von Hand mm / aus), Verfeinerung an
gewählten Flächen (Flächen vorher im 3D-Bild wählen; je Eintrag Größe und Übergang sanft 1,2 / normal 1,5), Knopf
„Elementzahl schätzen“ (Größenfeld ohne Gmsh im Hintergrund, Elemente ≈ FHG/5,4, Warnung mit der Zahl ohne Obergrenze).
Gespeichert als `praezise_einst["netz_erweitert"]` (nur Abweichungen von „automatisch“), angewandt über `feinheit_werte`
(Vorrang vor der Feinheit). Flächenverfeinerung: `Steuerung.flaechen = [{"hashes", "h", "wachstum"}]` → `flaechen_vorgaben`
(Kegel h + (w − 1)·Abstand, Ursache 12 „Vorgabe von Hand“; Flächen über `face_hash`, fehlende werden gezählt).

### 6.3 Netz merken (UA2, U08)

`vernetze_gesteuert(auftrag, shapes, voxel, steuerung, …)` → `NetzVorrat(pruefsumme, netz, info, feld)` (Netzvorschau) und
`rechne_gesteuert(…, netz=None, merken=True)`: Prüfsumme `pruefsumme_netz` aus Geometrie (B-Rep ohne Anzeigenetz; Referenzhalterung
0,13 s), Programmflächen, Netzvorgaben, Steuerung, Kontakten (Verbund ja/nein, Bauteile, Suchabstand, Spalt, Flächen von
Hand, Nebenseite), Schrauben, Voxelergebnis und dem Programmstand von Vernetzer/Netzsteuerung. Lasten, Werkstoffe, Reibwerte
gehen nicht ein. Passt sie, rechnet `rechnung.rechne(…, netz_fertig=(Netz, info))` (UK2) ohne Vernetzer-Prozess
(`netz_info["wiederverwendet"] = True`). Gemerkt werden die letzten 2 Netze im Programmprozess. Gleiches Netz → gleiches
Ergebnis bis auf die Ausgaberundung (T02: 1·10⁻¹⁰ mm bei 0,95 mm). Zeitgewinn je Lösen: Doku 33 „UA2“.

## 7. Nichtlinear: Lastschritte, große Verformungen, Plastizität (PR4)

Aufruf wie linear (`fem_api.praezise_rechnen`, `rechnung.rechne`); neu `grosse_verformung` (None = wie im Projekt,
`"praezise": {"grosse_verformung": true}`) und `inkremente` (`"schrittende"` Standard, `"alle"`). Nichtlinear rechnet ccx
mit Newton-Iterationen, sobald ein Werkstoff plastisch/hyperelastisch ist, große Verformungen gewählt sind, Kontakt mit
Abheben/Gleiten vorliegt oder es mehr als einen Lastschritt gibt (`inp_schreiben.ist_nichtlinear`).

### 7.1 Lastschritte und Schrittweite

* **Schritte wie im Schnellmodus** (Doku 48 § 3.2): `bc["schritte"]` = Faktor je Schritt, `bc["schritt"]` = Anziehschritt
  der Schraube (PR6); fehlt die Angabe, wirkt die Last im letzten Schritt. Jeder Schritt ist ein `*STEP` derselben Datei,
  der Zustand am Schrittende ist der Anfang des nächsten; ccx rampt jede Last im Schritt linear vom alten auf den neuen
  Wert (Gesamtzeit: Schritt k endet bei k).
* **Wegvorgabe „frei“ je Schritt (OP2, Befund B3 aus WT1):** `bc["schritte"][k] = {"faktor": f, "frei": [x, y, z]}` wie
  im Rapid-Modus (Doku 48). `InpSchreiber._zwang(schritt)` bildet die Stufenform je Schritt ohne die freien Richtungen
  (`_frei_masken`, `_ohne_frei`); fällt dabei ein gesperrter Freiheitsgrad weg, beginnt der Schritt mit
  `*BOUNDARY, OP=NEW` und allen übrigen Sperren (Lager, Schrauben, Hilfsknoten). Ist eine Richtung später wieder gesperrt,
  gilt dort wieder der vorgegebene Wert. Grenzen (klare Meldung `NichtUebersetzt`, kein stilles Falschergebnis):
  einzelne Richtungen „frei“ an einer schrägen Fläche (Zeile mischt freie und gesperrte Richtungen) und „frei“ an Knoten,
  deren Gleichungen (`*EQUATION`, schräges Lager, Kopplung) sich dadurch änderten – CalculiX kennt Gleichungen nur im
  ganzen Modell. Die Option „ein Schritt“ (§ 7.8) lehnt „frei“ ab. Nachweis: Ablauftest c7 (Zugstab: Schritt 1 Weg
  −0,05 mm, Schritt 2 x/y/z frei + 2000 N → u = F·L/(E·A) ±0,00 %, Rapid −0,01 %), `test_praezise` „OP2/B3“.
* **Inkremente** (`auftrag.NL_INKREMENT`): Start 0,5, kleinstes 10⁻⁵, größtes 1,0 der Schrittlast, höchstens 100 je
  Schritt – gemessen an P5–P9 35 % schneller als 0,1/0,25 bei größter Abweichung 1,11 statt 1,05 % (Doku 33 „PR4“
  Versuch 5). Mit Kraft-Weg je Inkrement (`inkremente = "alle"`) 0,1/0,25 (`NL_INKREMENT_VERLAUF`), damit die Kurve
  genug Punkte hat. Ein Schritt mit Standardwerten bekommt in einer nichtlinearen Rechnung diese Werte.
  **Verlauf, ab Programmschritt 2 (UK3):** `inp_schreiben.VERLAUF_FOLGESTART` = 0,25 – der Schritt beginnt gleich mit dem größten
  Inkrement (4 statt 6 Inkremente: 0,25 je Schritt), ccx halbiert bei Problemen selbst. Schritt 1, der Vorschritt, Teilschritte
  nach einem Kontakt-Ereignis (Start t₀ > 0), eigene Inkremente des Anwenders und Gummi im Kontakt behalten ihre Werte. Die
  Restzeit-Schätzung (`inkremente_schaetzen`, `rechnung._folge_faktor`) nutzt den neuen Start.
  **Mit Kontakt (PK6, § 10.8):** `auftrag.KONTAKT_INKREMENT` = Start 1, größtes 1 (ein Inkrement je Schritt), ebenso der
  Vorschritt (`inp_schreiben.VORSCHRITT_INKREMENT`); bei Divergenz halbiert ccx wie oben. Gummi im Kontakt (§ 10.5b) und
  Kraft-Weg je Inkrement behalten ihre Werte.
* **Automatische Schrittweite mit Halbierung** (`inp_schreiben.STEUERUNG_INKREMENTE`, `*CONTROLS, PARAMETERS=TIME
  INCREMENTATION`): Divergenz bzw. zu langsame Konvergenz → Inkrement halbieren (ccx-Standard 0,25 bzw. 0,5), bis zu
  10 Wiederholungen je Inkrement (Standard 5; kleinste Schrittweite gleich, 2⁻¹⁰ ≈ 4⁻⁵), Wachstum 1,5 nach zwei
  leichten Inkrementen.
* **Fortschritt** je Schritt, Inkrement und Iteration (`ccx_lauf.CcxZeilen`): Schritt k von N, Inkrement, Versuch,
  Iteration, Residuum, **Anteil** der Gesamtlast (zuletzt konvergiert) und eine **Restzeit**; seit UK1 mit Programmschritten,
  Durchläufen, Restzeit aus Inkrementen bzw. Vordurchlauf, Dauer je Schritt und Zwischenständen (§ 7.7). Abbruch wie linear
  (Prozess beenden).
* **Zwischenergebnisse:** je Schritt alle Felder (`LastfallErgebnis.schritte`); mit `inkremente = "alle"` zusätzlich je
  Inkrement (`inkremente`). **Kraft-Weg** (`verlauf`, aus der `.dat`): je Ausgabezeitpunkt Lagerkräfte je Lager, je Last
  und vorgegebener Verschiebung der Weg am Messknoten (Flächenknoten nächst dem Schwerpunkt), die Kraft der Fläche (Summe
  RF, bei vorgegebener Verschiebung) und Vorgabe × Lastfaktor. **CalculiX hat eine gemeinsame Ausgabefrequenz für `.dat`
  und `.frd`** (gemessen, Doku 33 „PR4“): Kraft-Weg je Inkrement gibt es nur mit Feldern je Inkrement; Standard ist das
  Schrittende (das schreibt ccx immer).

### 7.2 Große Verformungen und Folgelasten

`grosse_verformung` → `*STEP, NLGEOM`. **Druck** (`*DLOAD … P`) folgt bei großen Verformungen der verformten Fläche (Richtung
und Inhalt); **Kraft normal** wird dann auch auf ebenen Flächen als Druck p = F/A geschrieben und folgt ebenso. Kraft
Vektor, Punkt-/Kantenlast, Fernlast, Moment, Lagerlast und Schwerkraft behalten ihre Richtung (`*CLOAD`). Ohne die Option
meldet das Ergebnis einen Hinweis, wenn die Verschiebung 5 % der Bauteildiagonale oder die Dehnung 5 % übersteigt
(`rechnung.verformung_pruefen`).

### 7.3 Plastizität (Metalle und Kunststoffe)

* **Kennlinie** `[[wahre Spannung, plastische Dehnung], …]` (WD1, Doku 52) → `*PLASTIC` (isotrop, wahlweise
  `HARDENING=KINEMATIC`), von Mises für Metalle und Kunststoffe gleich. Hinter dem letzten Punkt rechnet ccx
  **ideal-plastisch** (gemessen). Geprüft vor der Rechnung (`auftrag.werkstoff_befunde` mit `materials.kennlinie_pruefen`).
* **Datensätze je Temperatur** (WD1 `temperatur_daten`, Zustand trocken/konditioniert): `*ELASTIC` und `*PLASTIC` mit
  Temperaturspalte, alle Kurven auf einem gemeinsamen ε_pl-Raster (`kennlinien_raster`, hinter dem Kurvenende konstant)
  – ccx interpoliert dann zwischen den Temperaturen wie `materials.datensatz` (seit E10/OP2 wirklich dieselbe Regel:
  vorher endete die Rapid-Mischung an der kürzeren Kurve). **Temperatur je Lastfall:**
  Knotentemperatur = Basistemperatur des Werkstoffs (im Dialog gewählt, sonst 23 °C) + ΔT des Lastfalls und Schritts
  (W2); ohne Temperaturdaten bleibt die bisherige Form (ΔT ab 0). Die Wärmedehnung α·(T − T_Anfang) ist in beiden Fällen
  gleich. Temperatur außerhalb der Daten → Hinweis, Werte des nächsten Datensatzes.
* **Ergebnisgrößen:** `nodal_peeq` „Dehnung plastisch äquivalent (%)“ (PE); `nodal_plastic_strain_xx … _xz` „Dehnung
  plastisch XX … (%)“ aus den SDV2–7 von ccx (Tensor-Schub, Reihenfolge und Art im homogenen Zustand mit Schub geprüft:
  ε_pl/s je Komponente gleich, PEEQ = √(⅔ ε_pl:ε_pl) exakt; mit großen Verformungen speichert ccx ein
  Euler-Almansi-artiges Maß – Zugstab 5 %: 0,0448 statt 0,0472 –, umgerechnet in logarithmische Dehnung
  `frd_lesen.almansi_zu_log`, dann −0,6 %); `nodal_peeq_auslastung` „Auslastung plastische Dehnung (%)“ = PEEQ/ε_pl,B mit
  ε_pl,B = ln(1 + A) − σ_Ende/E, wenn der Werkstoff eine Bruchdehnung A hat (`bruchdehnung` bzw. `A`; die Bibliothek hat
  noch keine). Hinweise: plastische Dehnung über dem Ende der Kennlinie, Bruchdehnung überschritten (mit Ort).
* **Elastizität bei großen Verformungen:** ccx rechnet den elastischen Anteil hyperelastisch. Bei kleinen elastischen
  Dehnungen (Metalle, σ/E ≈ 0,1–0,2 %) ohne Bedeutung; bei weichen Kunststoffen mit σ/E ≈ 3 % liegt die Spannung im
  verfestigenden Teil der Kennlinie ≈ 1 % über der Rechnung mit ε_el = σ/E (gemessen, Doku 33 „PR4“ Versuch 2).

### 7.4 Meldungen bei Nichtkonvergenz

`rechnung.meldung_nichtkonvergenz` (statt der allgemeinen Meldung „Keine Konvergenz“):

```
Keine Konvergenz in Lastfall 1, Schritt 2 von 2: erreicht 50 % der Schrittlast (16 Inkremente konvergiert, 14 Wiederholungen)
Ort: Knoten 1355 bei (99; 2.242; 1.155) mm, Bauteil „…“, Fläche …, („Randbedingung“), Richtung x
Ursache: (vermutet) Traglast erreicht: der Werkstoff fließt großflächig …
Abhilfe: Last verringern oder als Verschiebung vorgeben …
Meldung von CalculiX: *ERROR: increment size smaller than minimum
```

* **Wo in der Last:** letztes konvergiertes Inkrement (Schritt, Anteil der Schrittlast), Zahl der Inkremente und
  Wiederholungen. **Ort:** Knoten der größten Restkraft der letzten Iteration (ccx „largest residual force … in node … and
  dof …“) mit Koordinaten, Bauteil, Flächen (gezählt ab 1) und den Randbedingungen dieser Flächen; Hilfsknoten werden als
  Bezugs-/Drehpunkt bzw. Hilfsknoten einer Gleichung benannt.
* **Vermutete Ursache** (der Reihe nach): plastischer Werkstoff → Traglast (am Lager nur, wenn das Modell vorher weicher
  wurde); Nachgiebigkeit (größter Verschiebungszuwachs je Lastanteil, letztes zu erstem Inkrement) mehr als 3-fach →
  Instabilität (Knicken/Beulen/Durchschlagen, ohne große Verformungen nicht abgebildet); Ort an einem Lager oder einer
  vorgegebenen Verschiebung → Lagerung; sonst zu große Laständerung bzw. stark verzerrte Elemente. Jede Ursache mit
  Abhilfe (weggesteuert rechnen, Lastschritte, große Verformungen einschalten, Lagerung, Netz).
* **Teilergebnis:** Das bis dahin konvergierte Ergebnis (Schrittenden bzw. Inkremente) steht in `RechnungFehler.teil`
  (LastfallErgebnis) – z. B. für die Kraft-Weg-Kurve bis zur Traglast. Neue Fehlerbilder: „Zu viele Inkremente“.

### 7.5 Validierung P5–P9 (`run_validation.py --case P5…P9`, Erzeugung `tests/erzeuge_faelle_pr4.py`)

| Fall | Aufbau | Sollwert (Quelle) | größte Abw. | FHG / Zeit |
|---|---|---|---|---|
| P5 Zugstab elastisch-plastisch | T01-Stab 100 × 10 × 10 (Symmetrie), Prüfkennlinie 235…450 MPa, Weg 5 mm in 3 Schritten, große Verformungen | ε = ln(1 + u/L) = σ/E + ε_pl(σ); F = σ·A₀·λ_q² | σ ≤ +0,07 %, PEEQ +0,58 %, F +0,08 % (5/5) | 4 629 / 2,5 s |
| P6 Rohr Teilplastizierung | T03-Viertelrohr 20/40, ideal-plastisch 300 MPa, ebene Dehnung, Schritt 1 elastisch, Schritt 2 p = 216,2 MPa (c = 30 mm) | Hill (1950), volumentreu; Gegenprobe 1D kompressibel ν = 0,3: ≤ 0,31 % Unterschied | σr(c) −0,91 %, σθ(b) +0,27 % (4/4) | 54 687 / 38 s |
| P7 Vier-Punkt-Biegung | Viertelbalken 150 × 5 × 20 mit Last-/Auflagerklotz, ideal-plastisch 240 MPa, Weg aus der Balkentheorie für κ = 0,8/3/10·κ_F | M(κ) = M_F·3/2·(1 − (κ_F/κ)²/3), M_pl = σ_F·b·h²/4 | M(3κ_F) −0,47 %, M_pl −0,44 % (3/3) | 37 779 / 55 s |
| P8 Kragbalken groß | 100 × 2 × 2, eingespannt, Endlast fester Richtung, P·L²/(EI) = 1/2/3 in 3 Schritten | Mattiasson (1981); eigene Elastica trifft alle 5 Stellen | u −0,41 %, w −0,15 % (6/6) | 55 563 / 32 s |
| P9 PA6 23/80 °C | T01-Stab, PA6 trocken (Bibliothek 23 °C, 80 °C Prüfdatensatz), Lastfälle ΔT 0/57/28,5 K, Weg 6 mm in 2 Schritten | ε_mech = σ/E(T) + ε_pl(σ, T), Datensatz wie materials.datensatz | +1,11 % bei 80 °C (6/6) | 4 629 / 3,8 s |

Bemerkungen: P9 liegt im verfestigenden Teil systematisch +0,4…+1,0 % über dem Sollwert – ccx rechnet die Elastizität bei
großen Verformungen hyperelastisch, PA6 hat σ/E ≈ 2–3 % (§ 7.3). P7 meldet „große Verformungen“ (Dehnung bis 13 % an den
Klotzkanten, Verschiebung 5 % der Diagonale) – Absicht: die Sollwerte sind Balkentheorie kleiner Verformungen. Der
80-°C-Datensatz von P9 ist eine Annahme zur Prüfung der Datensatzwahl, keine Werkstoffangabe.

![Rohr: plastische Vergleichsdehnung und Spannungen über dem Radius](bilder/pr4_rohr_peeq.png)
![Vier-Punkt-Biegung: Kraft-Weg bis zum plastischen Gelenk](bilder/pr4_biegung_kraft_weg.png)

### 7.6 Grenzen (PR4)

* Kraft-Weg je Inkrement nur mit Feldern je Inkrement (gemeinsame Ausgabefrequenz von ccx, § 7.1).
* Reaktion an Flächen mit schräger vorgegebener Verschiebung (`*EQUATION`) nicht als Kraft der Messstelle ausgewertet
  (nur achsparallele Vorgaben).
* Kinematische Verfestigung linear aus der Kennlinie (ccx); kombinierte Verfestigung (`*CYCLIC HARDENING`), Kriechen,
  Dehnrate, Entfestigung/Einschnürung von Kunststoffen nicht abgebildet.
* Bauteile mit Temperaturdaten im Verbund mit anderen: an gemeinsamen Knoten gilt die Temperatur des Bauteils mit
  Temperaturdaten (zuletzt geschrieben).
* Schraubenvorspannung und Kontakt mit Gleiten folgen mit PR6 (Lastschritte sind dafür vorbereitet).

### 7.7 Fortschritt, Restzeit, Zwischenstände (UK1)

Rückmeldung `rueckmeldung(Fortschritt)` von `rechnung.rechne` / `fem_api.praezise_rechnen` (Felder in `ccx_lauf.Fortschritt`;
Schnittstelle für die Oberfläche in koordination.md „UK1 → UA1“). Fragen und Antworten dazu: § 12.

* **Zähler im Programm, nicht in der Eingabedatei:** `schritt` / `schritte` = Lastschritt k von N des Programms. CalculiX
  rechnet mit Vorschritt (1 % Last, Kontakt schließen; `schritt` = 0) und Teilschritten (Kontakt nach wahrem Abstand teilt
  einen Schritt am Ereignis, § 10.5a) mehr Schritte; `CcxZeilen` rechnet sie über `InpSchreiber.teilschritte` um
  (`ccx_schritt` / `ccx_schritte` behalten die Zählung der Datei, ebenso `konvergiert` und `erreicht()` für die Meldung bei
  Nichtkonvergenz). `anteil` = Programmzeit / N des laufenden Durchlaufs. **Durchlauf** `durchlauf` von höchstens
  `durchlaeufe` (mit Kontakt ohne Verbund 4, sonst 1); ein neuer Durchlauf beginnt mit Phase „schreiben“ und `durchlauf` > 1.
* **Restzeit** `rest_s` nach jedem konvergierten Inkrement (`CcxZeilen._restzeit`, Grundlage in `rest_art`):
  1. `"vordurchlauf"` (ab Durchlauf 3, gleiche Inkremente wie der vorige): Restzeit des Vordurchlaufs ab derselben
     Programmzeit × Verhältnis der bisherigen Zeiten – Gleitphasen mit vielen Iterationen sind darin enthalten.
  2. `"inkremente"`: Rest des laufenden ccx-Schritts mit der aktuellen Inkrementgröße, jeder weitere ccx-Schritt mit den
     Inkrementen seiner Steuerung (`InpSchreiber.steuerung`, `ccx_lauf.inkremente_schaetzen`: zwei Inkremente Start, dann
     × 1,5 bis zum größten; berichtigt mit tatsächlich/geschätzt der fertigen Schritte) × Iterationen je Inkrement × Zeit
     je Iteration (beides bisher in diesem Durchlauf).
  3. `"anteil"` (ohne Steuerung): bisherige Zeit × (1 − Anteil)/Anteil wie PR4.
  **Seit EF2 (N165), nur mit Kontakt:** die Anzeige mischt diesen Verlaufswert mit dem Voranschlag der ccx-Zeit
  (`praezise_fenster.rest_gemischt`): Lastanteil a · Verlauf + (1 − a) · (Voranschlag − bisherige Laufzeit), nie unter dem
  Verlauf; mit Profil des Vordurchlaufs unverändert. Grund: Die ersten Inkremente sind leicht, der Verlauf allein zeigte
  zu wenig (Doku 33 „EF2“). In einem echten ccx-Lauf noch nicht nachgemessen.
  `rest_max_s` addiert **ab Durchlauf 2** die weiteren möglichen Durchläufe (je Dauer dieses Durchlaufs × `folge_faktor` =
  geschätzte Inkremente mit Verlaufsinkrementen 0,1/0,25 / jetzige; Durchlauf 1 → 2 beim Referenzlauf ≈ 6). In Durchlauf 1
  ist `rest_max_s` = `rest_s`: die meisten Rechnungen brauchen keinen zweiten (P16 hätte sonst „bis 43 min“ für 5 min gezeigt).
* **Dauer je Schritt** `schritt_dauer` = {k: s} der fertigen Programmschritte; nach dem Lauf je Durchlauf in
  `LastfallErgebnis.konvergenz["durchlaeufe"]` (Zeit, Inkremente, Iterationen, Wiederholungen, ccx-Schritte, Ausgabe,
  Dauer je Schritt) – gespeichert mit dem Ergebnis (diese Zahlen fehlten bei der Auswertung des Referenzlaufs).
* **Zwischenstände** (U37): ist Programmschritt k fertig und geschrieben, tragen alle folgenden Rechen-Meldungen
  `zwischenstand` = k und `zwischen_lesen` (`rechnung.Zwischenstand`); die Anzeige lädt, wenn k größer ist als der zuletzt
  gezeigte Schritt (ältere Anzeigen übergehen die Felder – keine eigene Phase, damit die Phasendauern im Fortschrittsfenster
  nicht zerfallen). Aufruf → Programmgrößen des Schritts wie im Endergebnis. CalculiX schreibt .frd und .dat je
  Ausgabezeitpunkt fort; gelesen wird eine Kopie bis zum letzten vollständigen Block (`_abschneiden`) in einem eigenen
  Unterordner, ausgewertet wie am Ende (`_lese_lastfall`, nur die Zeit am Schrittende). „Geschrieben“ gilt ab der ersten Zeile
  des nächsten ccx-Schritts bzw. „Job finished“. Gültig bis zum Ende der Rechnung (der Arbeitsordner wird danach gelöscht;
  dann Rückgabe None). Je Durchlauf beginnt k wieder bei 1 (frühere Durchläufe rechnen anders).
  **Gemessen** (`tests/messung_uk1.py`, Doku 33 „UK1“): P16 (2 Lastfälle × 2 Schritte, zwei Läufe) 8 Zwischenstände, Lesezeit
  0,21–0,51 s, alle **gleich dem Endergebnis** (Δu = 0, Δσ_vM = 0); P14 1,45 s; P5 (3 Schritte) im Test § 19. Zeit: obere
  Schranke ≈ 0,2 % (während ccx gelesen 0,6 s bei 300 s, eigener Faden auf einem freien Kern); ccx P16 300,0 s ohne, 311,8 /
  305,6 s mit (+3,9 / +1,9 %) – ebenso viel in Schritten ohne gleichzeitiges Lesen (Lastfall 1, Schritt 1: 74,4 → 78,9 /
  76,8 s), also Streuung; P14 133,46 → 133,48 s.
* **Mitschrift für Messungen:** Umgebungsvariable `FEM_FORTSCHRITT_PROTOKOLL=<Datei>` → jede Meldung als JSON-Zeile
  (`rechnung._protokoll_rueckmeldung`). Werkzeug `tests/messung_uk1.py FALL NAME [--zwischen]` (wie `run_validation.py --case`,
  mit Zwischenständen und Restzeit gegen die wahre Restzeit).
* **Restzeit gemessen** (ein Durchlauf; nach dem ersten von zwei Schritten bzw. nach dem Vorschritt; geschätzt / wahr):
  P16 Lastfall 1 64 / 65 s und 67 / 68 s (−1,5 / −1 %), Lastfall 2 68 / 83 s und 66 / 85 s (−19 / −22 %), P14 57 / 68 s
  (−17 %); vorher (Lastanteil) P16 74 / 77 s (+15 / −7 %), P14 65 s (−4 %, zufällig: der Vorschritt zählte als halbe Last).
  In einem Durchlauf bleibt die Schätzung grob (±20 %: spätere Schritte brauchen mit Kontakt oft mehr Iterationen je
  Inkrement); der Gewinn liegt beim richtigen Lastanteil mit Vorschritt/Teilschritten, ab Durchlauf 3 (Vordurchlauf, im
  Test § 19 exakt) und in der oberen Schätzung. Ein Fall mit mehreren Durchläufen (Schnapphaken, 42–67 min) wurde nicht
  gerechnet.

### 7.8 Option „ein Schritt“ (UK3)

Einstellung „Alle Lastschritte in einem Schritt rechnen (automatische Schrittweite)“ (Präzise-Einstellungen, Projektschlüssel
`praezise.ein_schritt`, `Rechnungssteuerung.ein_schritt`, `fem_api.praezise_rechnen(ein_schritt=…)`), standardmäßig **aus**.

* **Was sie tut:** alle Lastschritte laufen in einem ccx-Schritt, die Last rampt von 0 auf den Endwert; CalculiX wählt die
  Inkremente über den ganzen Lastweg selbst (Start 0,1, größtes 0,25, Wachstum 1,5, Halbieren bei Problemen) statt in jedem
  Schritt neu anzufangen. Ausgabe je Inkrement ist dabei an (`auftrag.ein_schritt_setzen`); die Ergebnisse der Lastschritte
  wählt `rechnung.ein_schritt_ergebnisse` aus den Inkrementen: das Inkrement, dessen Laststufe der Stufe am Ende des Schritts am
  nächsten liegt (ohne Interpolation), der letzte Schritt ist das Ende. Mit Vorschritt (Kontakt schließen) rampt der Schritt
  von 1 % auf 100 %, die Laststufe ist 1 % + 99 % · Zeit. Abweichungen über 0,5 Punkten stehen als Hinweis im Ergebnis
  (`laststufe`, `laststufe_soll` am Ergebnis des Schritts).
* **Wann sie gilt** (`auftrag.ein_schritt_stufen`): mindestens zwei Lastschritte, alle Lasten mit gleichem Verlauf (Faktor je Schritt =
  Endwert × gemeinsame, wachsende Stufe; verschiedene Endwerte sind erlaubt), keine Schraube mit Anziehschritt, keine Haltestufe
  oder Rückstellung, keine Last, die nur in einem Teil der Schritte wirkt. Sonst rechnet das Programm wie gewohnt und
  meldet (XS1, N96, vollständig und für den Anwender verständlich) „Die Einstellung ‚Alle Lastschritte in einem Schritt
  rechnen‘ wurde nicht verwendet, weil <Grund>. Gerechnet wurde mit den N Lastschritten wie eingestellt; das Ergebnis ist
  dadurch nicht ungenauer.“ Bei **einem** Lastschritt kommt kein Hinweis (vorher „… es gibt nur einen Lastschritt – gerechnet
  mit 1 Lastschritten“, in der Ergebnisliste abgeschnitten, Doku 59 N96).
* **Warum gleicher Verlauf nötig ist:** dann hängt der Zustand nur von der Laststufe ab, nicht vom Weg dahin (quasistatisch);
  bei verschiedenen Verläufen wären Ergebnis und Pfad ein anderes Problem.
* **Messung P18:** 3 495 → 2 298 s (−34 %), 3 Durchläufe 6 / 14 / 23 Inkremente; die Sollstellen der Lastschritte lassen sich nicht exakt
  auswerten (Doku 33 „UK3“ Nr. 6): CalculiX trifft feste Zeitpunkte (`*TIME POINTS`) nur ohne Ausgabe je Inkrement.
  **Tipp in der Oberfläche:** lohnt bei Kontakt mit Gleiten und Rastungen (Schnapphaken) und wenn nur der Kraft-Weg-Verlauf und
  der Endzustand zählen; nicht, wenn Ergebnisse genau an den Laststufen gebraucht werden.
* **Prüfung:** `test_praezise` Abschnitt 22 – Bedingung (6 Fälle), Umstellung und Rückstellung, Auswahl der Laststufen, mit ccx:
  Endzustand = Lastschritte (Verschiebung 4·10⁻⁵), Schritte 1/2 auf die Sollstufe umgerechnet ±5·10⁻⁵ (reibungsfreier Kontakt,
  Druck, u ∝ Last), 2 statt 4 ccx-Schritte; `test_ui` Schalter und Tipp.
* **Neustart ab Ereignis (bewertet, nicht gebaut):** ccx schreibt die Sicherung (`*RESTART, WRITE`) nur am Schrittende, nach 3
  Inkrementen in Schritt 2 gab es noch keine Datei, `INC=` bei `*RESTART, READ` wird nicht erkannt (Doku 33 „UK3“ Nr. 11). Ein
  Neustart mitten im Schritt – am Zeitpunkt der Kontaktkorrektur – ist damit nicht möglich; an Schrittgrenzen nur ≈ 5 %.
  **Stand UK4 (Doku 33 „UK4“):** ohne Eingriff in CalculiX (Vorgabe des Nutzers) bleibt nur der Ersatz „viele kurze Schritte, Sicherung je Schritt“.
  Gemessen an P18 (Durchlauf 3, 25 Scheiben von je 0,04 Programmzeit): Neustart ab Zeit 0,40 läuft (621 s für den Rest), Würfel bitgleich, P18 bis 1,1·10⁻⁶
  vom durchgehenden Lauf (8 Threads streuen untereinander um 4·10⁻¹⁰; strenger Beweis mit 1 Thread offen); die Scheiben selbst kosten +24 % (1 454 gegen 1 169 s),
  Hochrechnung für den ganzen Ablauf ≈ −30 % (2 284 → ≈ 1 600 s), nicht −48 %; gröbere Scheiben (0,12) ändern den Lastweg (verworfen). **Nicht eingebaut – Entscheid des Nutzers 01.11.2026: bisheriges Verfahren bleibt.**

## 8. Gummi: hyperelastisch, nahezu inkompressibel (PR5)

Werkstoffe mit `verhalten = "hyperelastisch"` (Daten und Kurvenanpassung: Doku [52](52_werkstoffe_nichtlinear.md)
§ 1, § 4, § 6). Der Anwender stellt nichts ein: Netz, Element und Rechnung sind dieselben wie bei Stahl.

### 8.1 Karten und Voreinstellungen (`inp_schreiben.hyper_parameter`, `hyper_karten`)

| Modell | Karte | Werte |
|---|---|---|
| Neo-Hooke | `*HYPERELASTIC, NEO HOOKE` | C10, D1 |
| Mooney-Rivlin | `*HYPERELASTIC, MOONEY-RIVLIN` | C10, C01, D1 |
| Yeoh | `*HYPERELASTIC, YEOH` | C10, C20, C30, D1, D2, D3 |
| Ogden (N = 1–6) | `*HYPERELASTIC, OGDEN, N=n` | MU1, ALPHA1, …, MUn, ALPHAn, D1 … Dn (8 Werte je Zeile) |

* **Große Verformungen immer an** (`hat_gummi` → `*STEP, NLGEOM`, auch ohne Option; Auftrag danach mit
  `grosse_verformung = True`, damit Ergebnis und Hinweise dazu passen).
* **D1 fehlt oder ist 0 → 2/K, K = 2 000 MPa** (`K_GUMMI`, gefüllte Mischungen; CalculiX setzt bei D1 = 0 selbst ν = 0,475
  – für eingespannten Gummi viel zu weich). **D2, D3 … = 0 → 10¹⁰** (`D_AUS`): CalculiX ersetzt 0 dort durch eigene Werte
  (gemessen: Yeoh D2 = 0,01, D3 = 0,001; Meldung „default value was used for compressibility coefficients“).
* Abgewiesen vor der Rechnung (Meldung mit Werkstoffname): μ0 ≤ 0, ALPHAi = 0, Ogden ohne Terme, unbekanntes Modell,
  negatives D.
* Werkstoffgesetz geprüft gegen die eigene Formel (Formänderungsenergie isochor/volumetrisch wie CalculiX,
  `hyperelastik.energie`, `hauptspannungen`, `spannung_homogen`): homogene Zustände mit allen Randknoten vorgegeben –
  einfache Scherung γ = 0,5/1, Zug λ = 1,5 – alle vier Modelle **≤ 0,0011 %** (6 Spannungskomponenten), ohne
  Wiederholungen (Doku 33 „PR5“ Versuch 4; `test_praezise` § 15).

### 8.2 Nahezu inkompressibel: Locking und Gegenmittel

CalculiX hat für Tetraeder nur C3D10 (kein hybrides Element; vorhanden C3D4, C3D10, C3D10T – geprüft in der ccx.exe).
PR0 (§ 1.5) maß am Kragbalken ein Versteifen von 3–4 % im groben Netz (2 Elemente über die Höhe) bei ν → 0,5, ohne hartes
Sperren. Gemessen am **verklebten Gummipuffer** (P13, Formfaktor S = 0,5, eingespannte Volumenänderung – der ungünstige
Fall), Kraft bei 15 % Stauchung, NR, K = 2 000 MPa (ν = 0,4997):

| Netz h (mm) | FHG | F 5 % (N) | F 10 % (N) | F 15 % (N) | Abw. 15 % | Zeit |
|---|---|---|---|---|---|---|
| 4 | 6 153 | 378,3 | 803,7 | 1 279,3 | +3,17 % | 21 s (4 Schritte bis 20 %) |
| 2,8 | 11 058 | 377,3 | 801,7 | 1 276,9 | +2,98 % | 47 s (bis 20 %) |
| 2 | 20 268 | 374,6 | 793,8 | 1 260,6 | +1,66 % | 132 s (bis 20 %) |
| **1,73 (Standard, Diagonale/20)** | 32 082 | 373,6 | 791,4 | 1 256,2 | **+1,31 %** | 178 s |
| 1,4 | 55 788 | 372,8 | 789,3 | 1 251,5 | +0,93 % | – |
| 1,0 | 125 373 | 371,8 | – | – | – | Arbeitsspeicher (parallele Rechnung) |
| **Extrapoliert** (Ordnung 1,62 aus 2 / 1,4 / 1,0 bei 5 %) | ∞ | **370,6** | **783,7** | **1 239,9** | | Spanne Ordnung 1 … 2: 1 230,4 … 1 242,8 N |

Die Konvergenz ist langsam (Ordnung ≈ 1,6 statt 4 für die Energie): an der Klebekante ist die Spannung singulär. Das
Versteifen des Tet10 bei ν = 0,4997 bleibt im Standardnetz bei **+0,8 … +1,3 %** (5–15 %), im groben Netz (h = 4, drei
Elemente über die halbe Höhe) +2,1 … +3,2 % – wie PR0 am Kragbalken (3–4 %). Zum Vergleich die Näherung kleiner
Stauchungen nach Gent/Lindley E_c = E0·(1 + 2kS²), k = 0,73: 309 N bei 5 % (−17 %; Formfaktorformel, nur Richtwert).

**Entscheid:** Tet10 mit dem Kompressionsmodul der Werkstoffdaten und dem Standardnetz (Diagonale/20) – kein eigenes
Gegenmittel nötig. Das Versteifen bleibt unter der Validierungstoleranz; ein feineres Standardnetz für Gummi kostet
das Mehrfache an Zeit für ≈ 1 %. Eine weichere Ersatz-Kompressibilität (ν = 0,49) würde den Werkstoff verfälschen, Hexaeder
gibt der Vernetzer für beliebige Geometrie nicht her.

### 8.3 Hinweise und Meldungen (`src/praezise/hyperelastik.py`)

* **Stabilitätsbereich überschritten:** Hauptstreckungen je Element (Deformationsgradient im Tet10-Schwerpunkt) gegen den
  Bereich um λ = 1, in dem die Parameter in allen drei Versuchsarten Drucker-stabil sind (`stabiler_bereich`, WD1
  `drucker_pruefen` über λ = 0,05 … 20). Text mit Ort, Streckung, Bereich und Abhilfe.
* **Elemente stark verzerrt:** λ_max/λ_min > 8 oder J ≤ 0 je Element (`GRENZE_VERZERRUNG`), mit Zahl und Ort.
  Gemessen: Puffer bei 15 % höchstens 2,1 (Standardnetz), bei 16,6 % (kurz vor dem Einfalten) 2,2 – die Grenze 8 meldet
  nur grobe Fälle; P10–P13 laufen ohne Hinweis.
* **Keine Konvergenz in einem Gummibauteil** (`ursache_nichtkonvergenz`, in `rechnung.meldung_nichtkonvergenz`): Ort an oder
  nahe (< 3 Kantenlängen) einer festen/verklebten bzw. verschobenen Fläche → „die freie Oberfläche faltet sich an der
  Klebekante ein; ohne Kontakt geht die Rechnung dort nicht weiter“, Abhilfe: Last verringern (Teilergebnis gültig), Kante
  verrunden, mit Kontakt rechnen (PR6); sonst örtliche Instabilität/Verzerrung mit Abhilfe Lastschritte, Netz,
  Stabilität der Parameter.

### 8.4 Validierung P10–P13 (`run_validation.py --case P10…P13`, Erzeugung `tests/erzeuge_faelle_pr5.py`)

Je Fall vier getrennte Körper (ein Modell je Körper, eine Rechnung): Neo-Hooke = NR der Bibliothek (C10 = 0,601),
Mooney-Rivlin (0,4/0,1), Yeoh (0,5/−0,02/0,002), Ogden N = 3 (Treloar-Satz nach Ogden 1972: μ = 0,63/0,0012/−0,01 MPa,
α = 1,3/5/−2), alle D1 = 0,001.

| Fall | Aufbau | Sollwert | größte Abw. | FHG / Zeit |
|---|---|---|---|---|
| P10 einachsig | 4 Würfel 10 mm, Symmetrie, Zug λ = 1,5/2 (Lastfall 1), Druck λ = 0,85/0,7 (Lastfall 2) | σ1 = λ1/J·∂W/∂λ1, σ2 = σ3 = 0, kompressibel exakt; Kraft F = σ1·A0·λ2·λ3 | 0,006 % (24/24) | 3 069 / 5,6 s |
| P11 einfache Scherung | 4 Schichten 100 × 5 × 2, unten fest, oben γ·5, Seiten eben, Enden u_y = 0; γ = 0,5/1 | τ = σxy aus σ = Σ σi·ni·niᵀ (B = F·Fᵀ); NH τ = 2C10γ, MR 2(C10 + C01)γ | 0,029 % (8/8) | 99 855 / 90 s |
| P12 zweiachsig | 4 Würfel, λ1 = λ2 = 1,5/2 | σ1 = σ2 aus σ3 = 0 | 0,004 % (20/20) | 3 069 / 4,8 s |
| P13 Gummipuffer | NR, D 40 × H 20 verklebt (Viertel), Stauchung 5/10/15 % in 3 Schritten, Standardnetz | Konvergenz in sich (§ 8.2) | +1,31 % (3/3, Toleranz 3 %) | 32 082 / 186 s |

![Gummipuffer verklebt, 15 % gestaucht: Von-Mises und Kraft-Weg](bilder/pr5_gummipuffer.png)

### 8.5 Grenzen (PR5)

* **O-Ring-Verpressung** braucht Kontakt zur Nut bzw. Platte – seit PK5 Fall P20 (§ 10.5b; P13 ist ein verklebter Puffer).
* **Einfalten an Klebekanten:** Bei starker Stauchung faltet sich die freie Oberfläche am Rand der verklebten Fläche ein
  (Puffer S = 0,5: ab ≈ 16,5 %, unabhängig vom Netz ab h ≤ 1,7 mm; das gröbere Netz h = 2 mm rechnet weiter, weil es die
  Kante nicht auflöst). Ohne Kontakt (Selbstkontakt) gibt es dahinter keinen Gleichgewichtszustand; die Meldung nennt das.
* **Beginn eines neuen Lastschritts:** CalculiX braucht bei Gummi am Anfang jedes weiteren Schritts mehrere Halbierungen
  (Restkraft der ersten Iteration unabhängig von der Inkrementgröße); die Rechnung läuft, kostet aber Zeit
  (Puffer: 13 Wiederholungen bei 28 Inkrementen). Frei liegende Enden einer Scherschicht kamen dadurch gar nicht über den
  Schrittwechsel (P11 mit freien Enden, Doku 33 „PR5“ Versuch 3).
* Kein Mullins-Effekt, keine Viskoelastizität, keine Temperaturabhängigkeit der Gummiwerte.

## 9. Präzisionsmodus in der Oberfläche (PR7)

Ablauf des Nutzers: ein paar schnelle Iterationen im Modus **Schnell** (Voxel, GPU), dann Wechsel auf **Präzise** und die
richtige Analyse. Alles, was eingegeben ist (Randbedingungen, Werkstoffe, Kontakte, Lastfälle, Lastschritte), gilt
unverändert; die Oberfläche baut daraus mit den Funktionen von `src/praezise/` den Auftrag und rechnet im Hintergrund.
Code: `src/fenster/praezise.py` (`PraeziseMixin`), Fenster `src/ui/praezise_fenster.py`; `src/praezise/` wird nur über die
Schnittstelle aufgerufen (`geometrie.auftrag_aus_daten`, `netzsteuerung.rechne_gesteuert` / `groessenfeld`,
`ccx_lauf.Fortschritt`, `rechnung.RechnungFehler.teil`), dort ist nichts geändert (UA1 ändert nichts in `src/praezise/`).

### 9.1 Bedienung

| Schritt | Bedienung | Umsetzung |
|---|---|---|
| Modus wechseln | Schalter „Modus: Schnell \| Präzise“ oben rechts; Violett als Akzent, Statuszeile „Modus: Präzise“, Reitertitel „· Präzise“, Fenstertitel „FEM Assistant – Präzise (Tetraeder)“. **Ein Klick auf „Präzise“ springt direkt in den Reiter 4 „Netz & Modus“** (UA1; nicht, wenn schon ein Präzise-Ergebnis vorliegt) | `_modus_knopf` → `set_modus` → `_praezise_modus_gewechselt`: Ergebnisfläche des anderen Modus weg (Daten bleiben), Ergebnisliste und Band „Ergebnis veraltet“ folgen dem Modus; `_praezise_voxel_ausblenden` gibt den GPU-Zwischenspeicher der Schnellrechnung frei (Multigrid), blendet Submodelle aus und verbirgt die Voxelzeilen der Bäume; die Voxeldaten selbst bleiben für „Verfeinern aus Schnell“ und den Rückweg (§ 9.4) |
| Nur im Modus Schnell | Submodell, Konvergenzstudie (Gruppe „Nachrechnen“) und Topologie (Gruppe „Optimieren“) sind im Modus Präzise weg, ebenso Voxelnetz-Gruppe, Voxelgitter, „Voxel Grid“ und „Ressourcen der Rechnung“ im Ergebnisbaum und die Voxelangaben der Statusleiste („x Mio. Voxel“, „Rechnung … NICHT konvergiert“ der Schnellrechnung, GPU-Angabe) | `rb.add_group(…, modus="schnell")`; `reiter._voxel_soll_sichtbar` ist im Modus Präzise immer falsch (U50); `_praezise_statusleiste` |
| Netz einstellen | Reiter 4 „Netz & Modus“, Gruppe **Präzises Netz**: Einstellungen · Verfeinern aus Schnell (Umschalter) · **Vernetzen** · Netz anzeigen · Größenfeld (die Gruppe „Voxelnetz“ gehört zu Schnell) | `PraeziseEinstellungen`: Grundfeinheit Grob/Mittel/Fein (h_max = Diagonale/10, /20, /40), Genauigkeit Stufe 1–5 (`netzsteuerung.STUFEN`), Obergrenze Freiheitsgrade, große Verformungen; Nichtlinearität steht als Text „automatisch aus Werkstoffen, Kontakten, Lastschritten“ (`ist_nichtlinear`), nicht als Schalter |
| Voranschlag | im Dialog bei jeder Änderung: „ca. N Freiheitsgrade · etwa t s (±Faktor 2) · etwa x GB“, rot bei zu wenig freiem Speicher | FHG ≈ 15,01·V/h³ + 20,86·A/h² (Doku 51 § 6), mit Verfeinern halbiert (mindestens 20 000), gedeckelt durch die Obergrenze; Zeit und RAM aus § 1.6 (ccx ≈ 8,4 s·(FHG/194 000)^1,3 + Netz 2,2·10⁻⁵ s/FHG, RAM ≈ 7 MB je 1 000 FHG, nichtlinear ×12); genauer nach dem Vernetzen. **EF2:** Voranschlag aus dem Größenfeld kalibriert (FHG = 16,0 · FHG_Feld^0,777, `fhg_aus_feld`); mit Kontakt je Newton-Iteration 0,5 s + 1,9 s·(FHG/80 000)², Iterationen max(29, 6 · Teilschritte) (`zeit_teile`); Genauigkeit und Grenzen Doku 33 „EF2“ |
| Vernetzen | Knopf **Vernetzen** (früher „Netzvorschau“): Größenfeld und Netz **ohne Rechnung**. **Keine Zusatzfenster:** Fortschritt im großen Fortschrittsfeld anstelle der 3D-Ansicht (EF2, N166); danach wandert das Feld unter die 3D-Ansicht, dort stehen und in der Meldungsleiste (🔔) Elementzahl, Freiheitsgrade, Kantenlängen, Netzgüte, Feldzeit und Voranschlag. Das Netz erscheint im Bild; **Netz anzeigen** (Umschalter, Kanten) und **Größenfeld** (Umschalter, Punktwolke der Elementgröße) sind normale Knöpfe der Gruppe; beide aus = normales Modell. Netz/Größenfeld stehen nur im Reiter 4, nie das Voxelgitter | `on_praezise_vernetzen` (Alias `on_praezise_vorschau`) → `vernetzen_nur` (Hintergrundfaden, gleiche Phasen wie `rechne`); Kennzahlen `praezise_fenster.vorschau_zeilen`; `_praezise_vorschau_wahl("netz" \| "feld" \| None)` |
| Netz wiederverwenden | Beim Rechnen wird das vernetzte Netz übernommen, wenn Modell, Netzeinstellungen und Schnellergebnis seit dem Vernetzen gleich geblieben sind; das Fortschrittsfeld sagt es („Netz aus der Vernetzung wird übernommen“) | Kennung `_praezise_netz_stempel_bilden` (Projektdaten, Einstellungen, Schnellergebnis); Übergabe `rechne_gesteuert(…, netz_fertig=(Netz, netz_info))` (UA2, `rechnung.rechne`); fehlt der Parameter, wird neu vernetzt |
| Rechnen | Knopf **Rechnen** / F5 wie im Schnellmodus (auch „Nur Lastfall k“) | `on_solve` → `on_solve_praezise`: Auftrag bauen, Vorabprüfung, `rechne_gesteuert` im `QThread` |
| Eingaben während der Rechnung | Assistent-Dock und obere Leiste (Reiter, Band, Modusschalter, Rechnen, Menü) sind **gesperrt**, wie beim Voxelmodus; die 3D-Ansicht bleibt drehbar, „Rechnung abbrechen“ ist bedienbar | `_praezise_sperren`; Grund siehe § 9.5 |
| Fortschritt | **Großes Feld im Hauptfenster anstelle der 3D-Ansicht** (kein eigenes Fenster; EF1/EF2, N166: Diagramm ohne Höhenbegrenzung, nach dem Ende unter der 3D-Ansicht): Phase (Netzgröße bestimmen · Netz erzeugen · Eingabe schreiben · Rechnen · Ergebnis lesen), Zeile „Lastfall · Lastschritt k von N · Durchlauf d von höchstens D · Inkrement/Iteration“, Balken, Text „Last zu x % aufgebracht · noch ca. … (bis ca. …, falls weitere Kontakt-Durchläufe nötig sind)“, **Residuum über alle Iterationen und Durchläufe** (log; gestrichelte Linien markieren Durchlauf/Lastfall), **Dauer je Abschnitt und je Lastschritt**, **Rechnung abbrechen** (jederzeit), „Verlauf ausblenden“ (Rechnung läuft weiter). Am Ende bleibt die Zusammenfassung mit „Schließen“ | `PraeziseFortschritt` (`ccx_lauf.Fortschritt`, UK1-Felder `durchlauf`, `rest_max_s`, `schritt_dauer`); Abbruch beendet den Prozess (0,04 s), kein halbes Ergebnis |
| Zwischenstände | Nach jedem fertigen Lastschritt erscheint die Von-Mises-Spannung (vorläufig, verformt) im 3D-Bild; die Rechnung läuft weiter, Abbrechen jederzeit | `_zwischen_starten` (Hintergrundfaden `Fortschritt.zwischen_lesen`, UK1), `_praezise_zwischen_zeigen`; am Ende entfernt |
| Ergebnis | Reiter „Ergebnisse“ in der bestehenden Anzeige: Größen, Verformungsfaktor, Schnitt, Min/Max, Pfad entlang der Fläche, Hover, Lagerreaktionen im Baum, Streckgrenzen-Ampel; Kennzeichnung „– Präzise“ im Titel der Farbskala, „Netz: N Elemente (Präzise)“ und „Rechnung … (Präzise)“ in der Statuszeile | `_praezise_visualisierung`: Tet10-Oberfläche mit gekrümmten Kanten (Mittelknoten, 16 Dreiecke je Fläche, bei großen Netzen 4), Schnitt durch das Tet10-Volumen; Geometrie und Verschiebung im Gitterrahmen (R), Tensorkomponenten im Modellsystem wie im Schnellmodus; schnelle Pfade für Farbwechsel und Verformung |

Das Schnellergebnis bleibt erhalten; zurück auf „Schnell“ erscheint es wieder, zurück auf „Präzise“ ohne neue Rechnung das
Präzise-Ergebnis. Eine Änderung am Modell lässt beide Ergebnisse veralten (gelbes Band).

**Feinheit aus dem Schnellergebnis:** Ist „Verfeinern aus Schnell“ an und liegt ein aktuelles Schnellergebnis vor, bildet
`netzsteuerung.voxel_aus_ergebnis` (über eine Hülle `_SchnellErgebnis` des Hauptfensters) die `VoxelDaten`. **Seit WK1
(v5.3.73, N68):** fehlt das aktuelle Rapid-Ergebnis (z. B. nach einem Werkstoffwechsel), rechnet Vernetzen/Rechnen erst Rapid
(`_rapid_vorlauf_fuer_netz`, Sekunden) – gleiche Eingabe ergibt so immer dasselbe Netz und Ergebnis; vorher nahm Exact still das
gleichmäßige Netz (Kragbalken PA6 eigene Kennlinie 700 N: Max 90,55 gegen 80,45 MPa je nach Vorgeschichte). Nur ohne mechanische
Lasten (reine Wärme) oder wenn Rapid scheitert, folgt die Feinheit der Geometrie (dünne Wände, Radien) und die Oberfläche sagt es
im Fortschrittsfeld. Die Einstellungen
stehen in der Projektdatei unter `"praezise"` (`feinheit`, `aus_voxel`, `stufe`, `fhg_max`, `grosse_verformung`; `auftrag_aus_projekt`
liest nur `grosse_verformung`).

### 9.2 Fehlerfälle für Anwender

| Fall | Meldung |
|---|---|
| ccx fehlt | „Rechenkern CalculiX nicht gefunden“ mit Ordner `rechenkern\bin` / `FEM_CCX`; beim Moduswechsel schon als Hinweis, beim Rechnen/Vorschau als Fehler; Schnellrechnung bleibt nutzbar |
| Gmsh fehlt | „Vernetzer Gmsh nicht gefunden“ mit Befehl `venv\Scripts\python.exe -m pip install gmsh` und Lizenzhinweis |
| nicht übersetzbar | vor dem Vernetzen Liste „Name: folgt mit PR… – Grund“ (`vorabpruefung`: `Auftrag.uebersetzbarkeit` + `KONTAKT_UEBERSETZUNG`) mit Hinweis, im Modus Schnell zu rechnen; entfällt von selbst, sobald PR6 Kontakt/Schraube übersetzt |
| CAD nicht für Präzise geeignet | z. B. STL/OBJ-Netz ohne B-Rep-Flächen: Erklärung, Abhilfe über den Netz-Import (STEP-Körper) |
| Netz scheitert | Meldung des Vernetzers mit Ursache/Abhilfe (Flächenzuordnung, Verbund mit Spalt, Obergrenze Freiheitsgrade, Netz ungültig); der Arbeitsordner bleibt zur Fehlersuche, sein Pfad steht in der Meldung |
| keine Konvergenz | Text aus `rechnung.meldung_nichtkonvergenz` (Lastanteil, Ort, vermutete Ursache, Abhilfe) plus Tipps (Last verringern oder Weg vorgeben, mehr Lastschritte, große Verformungen, Lagerung); ist ein **Teilergebnis** vorhanden (`RechnungFehler.teil` und `netz.npz`), fragt das Programm, ob es gezeigt werden soll (nur ein Teil der Last) |
| Abbruch | Statuszeile „abgebrochen – kein Ergebnis übernommen“, Fortschrittsfeld „Beendet ohne Ergebnis – abgebrochen“, kein Dialog |

### 9.3 Grenzen (PR7)

* Lastfall und Lastschritt sind seit PR8 wählbar, Kraft-Weg, Vergleich Schnell ↔ Präzise, Bericht und Speichern des Ergebnisses
  stehen in § 11.
* Die Hinweise zum Ergebnis (Singularitäten) gibt es nur im Schnellmodus; Sicherheit/Auslastung, Verdrehung und Unsicherheit
  zeigt Präzise seit UA3 (§ 11.10; Kontaktstatus und Schlupf seit PR8, § 11.2); die Ampel nutzt die größte Von-Mises-Spannung je Bauteil. Schnittkräfte der Schnittansicht gibt es seit
  PR8 (§ 11.2).
* Das Größenfeld nutzt das Schnellergebnis des **angezeigten** Lastfalls.
* Vernetzen und Rechnung teilen sich einen Hintergrundlauf: nacheinander, nicht gleichzeitig.
* Schließt der Nutzer das Hauptfenster während der Rechnung, fragt das Programm nicht nach Abbruch, sondern meldet
  „Berechnung läuft“ (`projekt_io.closeEvent`, nicht UA1-Besitz; Abbruch erst über „Rechnung abbrechen“).

### 9.4 Was im Modus Präzise vom Voxelmodus übrig bleibt (UA1)

Nichts davon ist sichtbar: Voxelgitter (auch nicht im Reiter Netz), Submodelle, „Voxel Grid“/„Ressourcen der Rechnung“ im
Ergebnisbaum, Voxelzahl/Rechenzeit/GPU in der Statusleiste, „Voxel“ im Fenstertitel. **Bewusst nicht verworfen** sind die
Voxeldaten selbst: sie sind die Grundlage für „Verfeinern aus Schnell“ (Netz fein an Spannungsspitzen) und für den Rückweg
in den Modus Schnell ohne neues Voxelisieren. Frei wird beim Wechsel der GPU-Zwischenspeicher der Schnellrechnung
(Multigrid-Hierarchie, der größte Posten); wer auch die Voxeldaten verwerfen will, schaltet „Verfeinern aus Schnell“ aus und
voxelisiert nach der Rückkehr neu (Vorschlag, nicht umgesetzt).

### 9.5 Was darf der Nutzer während der Rechnung ändern? (U40)

Belegt (Prüfung am 31.10.2026, `auftrag_aus_daten` an der Lochplatte): der Auftrag ist beim Start **vollständig kopiert**; ein
danach geänderter Werkstoff (E ×3), geänderte Randbedingungen oder Einstellungen verändern die laufende Rechnung nicht
(Auftrag E 210 000 bleibt, Projekt-E danach 630 000). Verfälschen lässt sich die Rechnung also nicht; das Ergebnis würde aber nicht
mehr zum Modell passen (das Band „Ergebnis veraltet“ erschiene). Deshalb sind die Eingaben wie im Voxelmodus **gesperrt** (Dock und
obere Leiste), statt einzelne Knöpfe auszusuchen; die 3D-Ansicht bleibt bedienbar. „Schließen“ gibt es während der Rechnung nicht:
es gibt nur **Rechnung abbrechen**; „Verlauf ausblenden“ klappt Diagramm und Zeiten ein, die Rechnung läuft weiter.

## 10. Kontakt, Reibung, Schraubenvorspannung (PR6)

Alle Kontaktarten des Programms (Doku 25 § 2) und die Schraubenvorspannung (Doku 48 § 3.2) werden übersetzt
(`auftrag.KONTAKT_UEBERSETZUNG`, `UEBERSETZUNG[schraube]`: Status „übersetzt“, Paket PR6; 21 von 22 Kennungen). Der
Anwender stellt nichts ein – Steifigkeiten, Haupt-/Nebenseite, Kontaktflächen und Netz an den Kontaktflächen folgen aus
Geometrie, Werkstoff und Netz. Neu `src/praezise/kontakt.py` (ohne Qt/Gmsh), Änderungen in `vernetzer.py`,
`inp_schreiben.py`, `rechnung.py`, `ccx_lauf.py`, `frd_lesen.py`.

### 10.1 Kontaktpaare und Netz

1. **Kandidaten (Vernetzer, OCP):** je Paar ohne Verbund die Programmflächen beider Bauteile, die näher als der
   Suchabstand an einer Fläche der Gegenseite liegen (`kontakt_kandidaten`, `BRepExtrema_DistShapeShape`, vorab
   Hüllquader). Suchabstand: Angabe des Projekts (`search`), sonst 0,5 % der Diagonale, ≥ 0,05 mm, nie kleiner als
   „Berührung bis“. Für **großes Gleiten** muss er den Gleitweg abdecken (Schnapphaken: 5 mm).
2. **Netz an den Kontaktflächen:** ohne Größenfeld aus dem Voxelergebnis (das die Kontaktbreite kennt, PR3: Breite/10)
   oder mit Vorgabe `kontakt_h` (Netzvorgabe, `praezise_rechnen(kontakt_h=)`) je Seite ein Gmsh-Feld „Distance“ zu den
   Kontaktflächen der Gegenseite → „Threshold“ (h_k bis 2·h_k Abstand, dann Zuwachs 0,3 mm/mm bis h_max) → „Restrict“
   auf die Volumen dieser Seite; mit Größenfeld als Minimum. Standard ohne Größenfeld h_k = h_max/3.
   **Mit Größenfeld ohne Vorgabe (Fenster, UA2/U35)** – bis v5.2.0 bekam die Kontaktzone dort gar keine Verfeinerung:
   `netzsteuerung.kontakt_groessen` wählt je Paar die Kontaktflächen – von Hand (`flaechen_a`/`flaechen_b` vor dem
   Vernetzen gefüllt, UA6) oder automatisch die einander **zugewandten** Kandidaten (Punkt mit Gegenpunkt im Suchabstand
   davor, n₁·n₂ < −0,3) – **ganz**, nicht nur die erste Berührstelle (beim Einschnappen kommen weitere Flächen in Kontakt).
   Nebenseite (Angabe `neben`, sonst kleinere Kontaktfläche) h = h_ort/Teiler (Mittel 3, Grob 2, Fein 5; h_ort = Median des
   Felds auf den Flächen), auf ihren eigenen Kontaktflächen; Hauptseite min(2·h, h_ort) nur im Suchabstand um die
   Nebenseite. Gemessen (nur Vernetzen): Schnapphaken 36 705 → 44 898 FHG (Kontaktflächen 0,34 mm, Suite-P18 mit
   kontakt_h 0,3: 52 791 FHG), Hertz P14 403 818 → 408 198 (Zylinder Kante 1,04 → 0,40 mm, Obergrenze), P16 111 738 →
   160 557 (2,0 → 1,45 mm). Ob die Ergebnisse damit genauer werden, ist ohne Rechnung nicht belegt (offen, Doku 33 „UA2“).
3. **Vernetzen je Volumen:** liegen Bauteile mit Kontakt flächig aufeinander, schneiden sich ihre getrennten
   Flächennetze im gemeinsamen Delaunay-Durchgang von Gmsh („PLC Error“). Mit Kontakt ohne Verbund: Flächen gemeinsam,
   dann jedes Volumen für sich (`MeshOnlyVisible`), danach Ordnung 2 und Optimierung hoher Ordnung (`_erzeuge_3d`).
4. **Flächen im Netz (`kontakt.paare`):** Kontaktfläche = Dreiecke der Kandidatenflächen, die einem Dreieck der
   Gegenseite **zugewandt** (n₁·n₂ < −0,3) näher als Suchabstand + 0,75·(Kante + Kante der Gegenseite) liegen
   (`_relevant`) – nicht ganze Flächen (§ 10.7, Versuch 9). Gegenüberliegende Dreiecke im Suchabstand (Normalabstand,
   in der Ebene ≤ 0,75·Kante) liefern Netzweite, Nebenseite und Anfangsspalt.
5. **Nebenseite (slave) = feineres Netz** (Median der Dreieckskanten in der Kontaktzone, ±5 % gleich), sonst die
   kleinere Kontaktfläche, sonst die stärker gekrümmte Seite; vorgebbar über `Kontaktpaar.neben` ("a"/"b").

### 10.2 Kontaktkarten (`InpSchreiber`)

`*SURFACE` (Elementseiten der gewählten Dreiecke) KN<i>/KH<i>, `*SURFACE INTERACTION`, `*CONTACT PAIR, TYPE=SURFACE TO
SURFACE` (Fläche zu Fläche, großes Gleiten, Abheben), Steifigkeit **K = 10·E_min/h_Nebenseite** (MPa/mm; Durchdringung
p·h/(10·E), Hertz 0,0006 mm; Gummi E₀ = 3·μ₀ und **K = 100·E₀/h** (PK5, § 10.5b)):

| Art | Karte |
|---|---|
| reibungsfrei | `PRESSURE-OVERCLOSURE=LINEAR`, K |
| Reibung μ | wie reibungsfrei + `*FRICTION` μ, λ = K/10 (Empfehlung CalculiX) – Haften/Gleiten mit Geschichte über die Schritte |
| ohne Abheben | `PRESSURE-OVERCLOSURE=TIED` (auch Zug); CalculiX verlangt eine Haftsteifigkeit → λ = K·10⁻⁵ (Gleiten nahezu frei), nur gegenüberliegende Dreiecke |
| Verbund | gemeinsames Netz (PR2, § 5.2) |

Kontakt macht die Rechnung nichtlinear (Inkremente § 7.1). **Seit CX1 (§ 1.7):** Löser PaStiX im offiziellen `ccx_static.exe`,
der Gleichungslöser mehrkernig **auch mit Kontakt**, Steifigkeit und Ergebnisse einkernig; SPOOLES nur einkernig als Rückfall.
Der folgende Absatz beschreibt den Stand bis CX1 (SPOOLES). **CalculiX 2.23 stürzte mit Reibkontakt mehrkernig ab**
(0xC0000005); mit Kontakt lief CalculiX seit EX1 **ganz einkernig**, auch der Gleichungslöser (`ccx_umgebung(kontakt=True)`;
der mehrkernige Löser allein stürzte beim plastischen Schnapphaken ohne Meldung ab, § 10.13). Preis: Überlappstoß 351 statt
198 s (Messung PR6) – Absturzsicherheit geht vor (Entscheid des Nutzers).
*PK2 (Doku 33 „PK2“):* Die Ursache ist ein Wettlauf der Threads im mehrkernigen Steifigkeitsaufbau (P16 `lf2.inp`, 8 Threads:
conda-forge 0 von 1 und 1 von 4 mit `OMP_STACKSIZE=512M`; offizielles Windows-Paket `ccx_static` 2 von 3) – **nicht** die
Stapelgröße (16/64/128/512 MB: 0 von 1, 1 von 1, 0 von 1, 2 von 4). Steifigkeitsaufbau einkernig ist nötig und genügt:
Ergebnisteil mit 1 oder 8 Threads, Löser 8 – je 3 von 3 Läufen, 198 s (der Ergebnisteil bringt keine Zeit); nur der
Ergebnisteil einkernig bei mehrkernigem Steifigkeitsaufbau stürzte schon in PR6 ab.
Der MSYS2-Build rechnet P16 9 von 9 mehrkernig durch (160 s), liefert aber im Bimetall-Fall (Wärmedehnung) 2 von 20 Läufen mit
8 Threads stillschweigend falsche Ergebnisse (§ 1.2) – verworfen. Es gibt keine neuere CalculiX-Version (2.23 ist die jüngste).
Die Notlösung bleibt; ein Fehlerbericht für CalculiX liegt zur Freigabe bereit (`rechenkern/messung/pk2/Fehlerbericht_CalculiX.md`,
nicht gesendet).

### 10.3 Ergebnisse

* Felder (Knoten der Nebenseite): `nodal_contact_pressure` „Kontaktdruck (MPa)“, `_shear` „Kontakt-Reibspannung“,
  `_gap` „Kontaktspalt“, neu `nodal_contact_slip` „Kontakt-Schlupf (mm)“ (|CSLIP|) und `nodal_contact_status`
  „Kontaktstatus“: 0 offen, 1 haftet, 2 gleitet (τ ≥ (1 − 10⁻³)·μ·p), 3 geschlossen (reibungsfrei/ohne Abheben).
* Je Paar `contact_summary` (Index wie `contacts`, Schlüssel wie im Schnellmodus): `normal_force` (mit einer ebenen Seite
  der Kraftvektor aus `*CONTACT PRINT CF` in Druckrichtung, sonst ∫p dA über die Tri6 der Nebenseite), `friction_force`
  (Schubanteil; reibungsfrei 0), `max_pressure` (Maximum des **über eine Elementlage geglätteten** Drucks – die
  Knotenwerte von CalculiX streuen um ±4 %, `druck_geglaettet`; roh als `max_pressure_knoten`), Knoten
  geschlossen/haftend/gleitend. **EX4 (N179):** nach einem Rollentausch an der Kante zählen ab dem Ereignis die Knoten der
  getauschten Flächen (Nebenseite des umgekehrten Paars) zum Paar – vorher nur die ursprüngliche Nebenseite, die dann drucklos
  ist (Schnapphaken: p_max 0 und 0 geschlossene Knoten bei 3,15 N, im Bild 119 MPa; jetzt 74,2 MPa geglättet, 79 Knoten;
  `rechnung._lese_lastfall`, `seiten`). Die Ergebnisliste nennt neben dem geglätteten Wert den Knotenwert wie im Bild
  („p_max 74,2 MPa (geglättet; Knotenwert bis 117 MPa)“), Bericht 3.5 auch die resultierende Kontaktkraft.
* **Kontakt unzuverlässig je Stellung (EX4, N185/N187):** trägt ein Ausgabezeitpunkt mehr als 5 % der Kontaktkraft über einem
  Spalt (Spaltprüfung der Nebenseite oder des umgekehrten Paars), zeigt die Wiedergabe „Kontakt in dieser Stellung unzuverlässig
  (Druck über bis … mm Spalt, Kraft hier nicht verlässlich)“ (`stellungen._kontakt_spalt`); der Hinweis „Kontakt unzuverlässig“
  nennt die Zeiten und, wenn das Ende ohne Spalt trägt, „Das Endergebnis ist davon nicht betroffen“. Trägt am Ende eine
  getauschte Fläche (die Kante trägt), meldet Exact „Kontakt an einer scharfen Kante … Kontaktdruck dort nicht aussagekräftig …
  Kante im CAD runden“. Ursache und offenes Paket: Doku 42 „Exact-Kontakt beim Gleiten über Kanten“.
* Schrauben: `bolt_forces` je Schraube und Schritt – im Anziehschritt die aufgebrachte Kraft, sonst die Reaktion am
  gehaltenen Vorspannknoten.
* **Starrer Körper grau (KP1, N113):** an Knoten, die nur zu starren Bauteilen gehören, schreibt CalculiX für Spannungen,
  Dehnungen und Kontaktwerte 0. Die Anzeige setzt dort alle Größen außer Verschiebung, Verdrehung und Temperatur auf
  „nicht gerechnet“ (NaN, grau; `_praezise_starr_grau`, `praezise_auswertung.knoten_nur_starr`, Verbundknoten bleiben).
  Vorher hatte der Block die Farbe „0 MPa“ wie die wenig belasteten Bereiche des Hakens, ohne Kante dazwischen; in
  Schrägansicht sah er aus, als sinke er in den Haken (Nutzerbefund N113, P18 Stellung 37). Gemessen an der angezeigten
  Fläche (Maßstab 1:1): Überschneidung nur 0,023 mm (Haken → Block, vordere Kante der Nase) bzw. 0,021 mm (Block → Haken),
  unter der Spaltgrenze 0,1·h = 0,027 mm; der Block steht rechts über die Rampe hinaus, darunter liegt ein keilförmiger
  Spalt. Min-/Max-Fähnchen stehen seither nicht mehr auf dem Block.
* **Eindringen beim Überschnappen (KP1, offen):** P18, Stellungen 54–55 (Zeit 0,897/0,912, Kontaktdruck 0): die Nasenkante
  steckt 0,100 bzw. 0,027 mm in der Rückseite des Blocks; der Haken ist ein Inkrement (Blockweg 0,147 mm) zu früh
  zurückgeschnellt, an der Blockkante (Radius 0,2 mm) fand die Paarung die Nase nicht. Ab Stellung 56 frei, Endergebnis
  unberührt. Abhilfe wäre eine kleinere Schrittweite nahe dem Überschnappen (Rechenzeit) – nicht umgesetzt.
* Läufer (`run_case_praezise`): Messgrößen `contact_force`, `friction_force`, `contact_pmax`, `friction_mu`
  (Reibkraft/Normalkraft), `bolt_force`, `reaction_ratio` (Verhältnis zweier Komponenten einer Lagerreaktion).

### 10.4 Schraubenvorspannung

Vorspannschnitt quer im Schaft in der Mitte der gewählten Zylinderfläche (Kreisscheibe, mit den Volumen der Schraube
fragmentiert, `schraube_schnitte`). **Nicht `*PRE-TENSION SECTION`:** CalculiX trennt dort nur Elemente mit einer Seite
auf der Fläche; im Tetraedernetz verbinden Elemente, die den Schnitt mit einer Kante oder Ecke berühren, die Hälften
weiter (P15: Hülse −1,45 statt −42,4 MPa). Stattdessen `Netz.schnitt_trennen`: alle Elemente oberhalb bekommen eigene
Knoten auf der Schnittfläche, je Knotenpaar oben = unten − v·n (`*EQUATION`, v = Freiheitsgrad 1 des Vorspannknotens).
Schritte wie im Schnellmodus: vor dem Anziehschritt v = 0 (Schraube ganz, spannungslos), im Anziehschritt `*CLOAD` F,
danach `*BOUNDARY, FIXED` (Verkürzung festgehalten, die Kraft folgt aus der Steifigkeit). Gebundene Kopf-/Mutterflächen
werden gemeinsam vernetzt (kein `*TIE`, der Konflikt aus PR0 § 1.5 entfällt).

### 10.5 Robustheit: Anfangsspalt, Durchdringung, Starrkörperbewegung

* **Anfangsdurchdringung** (negativer Spalt der Nebenseite unter −max(Berührung bis, 0,01·h)) → Hinweis „Übermaß, z. B.
  Presssitz – wird im ersten Schritt herausgedrückt“; **Anfangsspalt** → Hinweis „Kontakt schließt erst unter Last“;
  kein Gegenüber im Suchabstand → Hinweis „großes Gleiten, bis dahin frei“.
* **Starrkörperbewegung vor Kontaktschluss:** je Gruppe über Verbund verbundener Bauteile mit Kontakt werden die Lager
  gegen die sechs Starrkörperbewegungen geprüft (Rang). Bleiben welche frei, kommt ein **Vorschritt** vor Schritt 1: 1 %
  der Last von Schritt 1, weiche Federn (SPRING2, bis 200 Knoten) zu je einem eigenen Hilfsknoten am Federknoten
  (E10/OP2; vorher ein gemeinsamer Hilfsknoten – der hielt nach dem Loslassen die Drehungen weiter, Moment k·Σr²·θ),
  Gesamtsteifigkeit 0,01·F/(Spalt + 0,1·h); ab Schritt 1 sind die Hilfsknoten frei (`*BOUNDARY, OP=NEW`), die Federn
  tragen nichts mehr. Schritt 1 rampt von 1 % auf 100 % (auch die Lagerreaktion, `aeussere_kraefte`, E10).
  Der Vorschritt erscheint nicht im Ergebnis; der Hinweis nennt das Bauteil und die Zahl freier Bewegungen.
  **KT2:** zusätzlich halten in ALLEN Schritten sehr weiche Federn SPRING1 gegen Grund an denselben Eckknoten
  (`STAB_FEDER` = 1e-9, je Richtung k = 1e-9·E·h, wie Rapid) die Richtungen, die der Kontakt nicht hält – vorher war das Bauteil ab
  Schritt 1 quer frei, und CalculiX gab irgendeine Starrkörperlage aus (zwei Würfel reibungsfrei: 238 mm seitlich, jetzt 0,0019 mm).
  `rechnung.stabilisierung_hinweise` prüft nach der Rechnung Σ|k·u| je Gruppe gegen die Last (Σ|äußere Knotenkräfte| bzw.
  Kontakt-Normalkraft): > 0,1 % → „Bauteil nicht ausreichend gehalten – …“ (mit Ursache), sonst „seitlich nur durch Kontakt
  gehalten … Ergebnis nicht verfälscht“; Werte in `pf["stabilization"]` (force, reference, parts) wie Rapid.
* **KT2 – Gleichgewicht vor der Rechnung:** `rechnung.reibung_ursache` – Gruppe ohne jede eigene Lagerung (6 freie
  Bewegungen), alle Kontakte mit einer ebenen Druckrichtung n (Paar.normale, gleiche Richtung ±8°): N = −F·n, T = |F − (F·n)n| mit F =
  äußere Last der Gruppe (Netzknoten und Bezugsknoten starrer Fernpunkt-Lasten). T > μ·N (Reibung), T > 0,1 % |F| (reibungsfrei/ohne
  Abheben) oder N ≤ 0 → kein Gleichgewicht → `RechnungFehler` vor dem Start von CalculiX („Bauteil nicht ausreichend gehalten – „…“:
  Reibkraft reicht nicht (Querkraft 1200 N > μ·N = 0.2 · 4000 N = 800 N)“, Ursache, Abhilfe; 3 s statt > 12 min). Nicht bei „große
  Verformungen“ (Richtung kann sich drehen); gekrümmte/mehrere Kontaktrichtungen, teilweise gelagerte Gruppen und Lasten an anderen
  Hilfsknoten → keine Aussage. Dieselbe Ursache steht in der Meldung nach einer Nichtkonvergenz (`meldung_nichtkonvergenz`, erste
  Zeile) und in der Warnung der Hilfsfedern.
* **Meldungen** bei Nichtkonvergenz am Kontakt: Kontaktpaar, Art, Ursache (Kontaktstellen öffnen/schließen je Iteration,
  Bauteil ohne Kontakt nicht gehalten, Reibkraft reicht nicht) und Abhilfe; Kontakt mit sich selbst, keine zugewandten
  Flächen, Vorspannschnitt am Lager → Meldung vor der Rechnung.
* **Spaltprüfung (PK1, immer):** nach jedem Ausgabezeitpunkt (Schrittende bzw. Inkrement) wahrer Abstand jedes
  Druckknotens der Nebenseite (p > 0) zur **verformten** Gegenseite – alle Flächen des Hauptbauteils, Tri6 in 4² ebene
  Teildreiecke zerlegt, KD-Baum, genauer Punkt-Dreieck-Abstand, Vorzeichen über die Außennormale
  (`kontakt.wahrer_abstand`, `spalt_pruefen`; 4–5 ms je Ausgabezeitpunkt am Schnapphaken). Kraft je Knoten p·A/6.
  Trägt Druck über einem Spalt > **0,1·h_Neben** mehr als **5 %** der Kontaktkraft, folgt der Hinweis „Kontakt
  unzuverlässig“ mit Paar, Zahl der betroffenen Zeitpunkte, erstem und stärkstem Zeitpunkt, Kraftanteil, größtem Spalt,
  Knoten mit Ort und – wenn der Knoten in der Verlängerung einer Fläche der Gegenseite liegt – der scharfen Kante, über
  die er geglitten ist (`kontakt.scharfe_kante`, Knick der Außennormalen > 20°, konvex), sowie Abhilfe. Je
  Ausgabezeitpunkt stehen `spalt_anteil`, `spalt_max`, `spalt_kraft`, `spalt_knoten` in `contact_summary`.
  Grenze 5 % statt 1 %: richtige Kontakte erreichen 0,6–3,4 % (CalculiX extrapoliert den Druck von den Integrationspunkten
  auf alle Knoten der berührenden Tri6; die Nachbarknoten auf einer Rundung liegen r·(1 − cos φ) neben der Kontaktlinie),
  der Fehler „Kraft über einen Spalt“ 39–100 % (Doku 33 „PK1“).
  *PK5 – Rundung der Nebenseite:* ein Druckknoten über der Grenze zählt nicht als Kraft über Spalt, wenn ein Nachbar in
  einem gemeinsamen Tri6 anliegt (Spalt ≤ 0,1·h) und sein Spalt höchstens 0,1·h + 1,5·c·θ/2 ist (Kreisbogen zum Nachbarn:
  c Abstand, θ Winkel der Knotennormalen; `_rundung_erklaert`, Zahl als `spalt_n_rundung`). Abgehobene Knoten (kein
  anliegender Nachbar) und ebene Nebenseiten über einer Kante (θ = 0) bleiben gemeldet. Vorher meldete die Prüfung bei grobem
  Netz auf starker Rundung (h > ≈ 0,15·R) einzelne Zeitpunkte fälschlich (O-Ring P20, h = 0,34 mm, R = 2 mm: 5,7 % über
  0,038 mm bei der Grenze 0,032 mm). Gegenproben ohne Rechnung: P18 vor PK1 weiter 9 von 21 Zeitpunkten mit 100 %, die
  richtige Phase 0,6–2,9 % → 0 %; PK1-Lauf mit Rollentausch weiter 12 Zeitpunkte (100 % über bis 0,265 mm); P20 grob 1 → 0.

### 10.5a Kontakt nach wahrem Abstand: Rollentausch an Kanten (PK1)

**Ursache des Fehlers „Kraft über einen Spalt“:** Fläche zu Fläche ordnet jedem Integrationspunkt der Nebenseite eine
Fläche der Hauptseite zu – zu Beginn jedes Inkrements, und der Punkt löst sich erst von ihr, wenn fast das ganze Element
der Nebenseite über ihre Kante hinaus ist. Gleitet die Nebenseite über eine **konvexe Kante der Hauptseite** (Schnapphaken:
Rundung des Gegenstücks über die Kante Schräge ↔ Rastfläche, Unterseite über die hintere Nasenkante), misst CalculiX den
Abstand gegen die **Verlängerung** der Fläche vor der Kante: Restspalt ≈ (Gleitweg je Inkrement + Elementkante der
Nebenseite)·tan(Knick). Gemessen und verworfen (Doku 33 „PK1“): kleinere Inkremente (0,02: Spalt 0,04–0,10 mm, Fügekraft 5×
zu hoch), Knoten zu Fläche (CalculiX stürzt ab, auch einkernig), Radius 0,1 mm an den Kanten (Spalt 0,30 mm wie scharf),
Mortar (keine Konvergenz vor dem ersten Kontakt).

**Verfahren (Idee des Nutzers: Kraft nur, wo sich die Flächen wirklich berühren):**
1. Normale Rechnung mit einem Kontaktpaar je Bauteilpaar. Meldet die Spaltprüfung (§ 10.5) nichts, bleibt es dabei – Fälle
   ohne Befund kosten nichts zusätzlich.
2. Sonst bestimmt `kontakt.naechstes_ereignis` den ersten Ausgabezeitpunkt, an dem Druckknoten mehr als 5 % der Kraft über
   einem Spalt > 0,1·h tragen **und** in der Verlängerung einer Hauptfläche F jenseits einer scharfen konvexen Kante liegen
   (`verlaengerte_flaechen`: Ebenenabstand ≤ 0,2·Spalt, jenseits der Kante, Knick > 20°), und den letzten Zeitpunkt davor
   ohne Befund. Bei Ausgabe nur der Schrittenden wird zuerst mit Feldern je Inkrement wiederholt, damit der Zeitpunkt genau
   ist.
3. **Rollentausch an der Kante:** der Lastfall wird mit Kontaktpaaren je Hauptfläche wiederholt; der Lastschritt wird am
   letzten richtigen Zeitpunkt geteilt (Teilschritte τ0 … τ1, Lasten und Lager laufen linear wie im ungeteilten Schritt),
   und am Anfang des zweiten Teils wird das Paar „Nebenseite → F“ abgeschaltet und das **umgekehrte Paar „F (neben) →
   Gegenseite (haupt)“** eingeschaltet (`*MODEL CHANGE, TYPE=CONTACT PAIR, REMOVE/ADD`; umgekehrte Paare sind von Anfang
   an definiert und bis zu ihrem Ereignis aus). Die Kante liegt dann auf der Nebenseite, die Gegenfläche wird nicht über
   eine Kante verlängert. Hauptseite des umgekehrten Paars sind nur Dreiecke der Gegenseite, die F frontal gegenüberliegen
   (Normalen höchstens 45° von entgegengesetzt, `inp_schreiben.FRONTAL_COS`) – sonst messen die Punkte von F gegen die
   Verlängerung einer Seitenfläche (Schnapphaken: Stirnfläche des Gegenstücks). Nur Abschalten (ohne umgekehrtes Paar)
   an der flachen Kante Schräge ↔ Rastfläche (30°) wurde gemessen und verworfen: die Hakenkante drang ohne Kraft in die
   Rundung des Gegenstücks ein (R = 0 für s ≈ 1,5 … 2,3; eine Ecke der Hauptseite kann die Nebenseite unbemerkt
   durchdringen) – die Kante muss tragen, solange die Gegenseite über sie rollt (Doku 33 „PK1“ Nr. 13).
4. Dringt die Nebenseite tiefer als 0,1·h senkrecht in eine abgeschaltete Fläche ein, wird „Nebenseite → F“ ab dem letzten
   Zeitpunkt ohne Durchdringung wieder eingeschaltet (`durchdrungene_flaechen`). Schritt 2–4 höchstens 4 Durchläufe
   (`rechnung.KONTAKT_DURCHLAEUFE`), danach Hinweis.
5. Ergebnisse der Teilschritte werden beim Lesen auf die Programmschritte zurückgerechnet (wie der Vorschritt);
   Kontaktkräfte = Summe der Paare je Hauptfläche plus umgekehrte Paare mit umgekehrtem Vorzeichen; die umgekehrten Paare
   bekommen eine eigene Spaltprüfung (`spalt_umgekehrt` in `contact_summary`). Der Ablauf steht im Arbeitsordner
   (`kontakt_ablauf_lf<k>.json`), der Hinweis „Kontakt nach wahrem Abstand“ nennt Durchläufe, Flächen und Zeitpunkte.

**Gleitweg je Inkrement (EX5, v5.3.124):** CalculiX ordnet die Punkte der Nebenseite zu Beginn jedes Inkrements neu zu und
misst bis zu dessen Ende gegen die Ebene des zugeordneten Dreiecks. Gleitet die Nebenseite in einem Inkrement weit über das
Ende einer Fläche hinaus, entsteht Druck über einem Spalt (Prüfmodell Klotz über Plattenende, 10 mm in einem Inkrement: 7 790 N
statt 0 N; mit Rollentausch und Inkrementen bis 1,6 mm noch 1 591 N, wenn der Klotz schon ganz daneben steht). Gemessen und **nicht
übernommen:** Grenze „Gleitweg je Inkrement ≤ 0,5 Elementkanten der Nebenseite“ – am Prüfmodell Kraft hinter der Kante 0, am
Schnapphaken unverändert, aber P18 (h 0,107 mm, 5,5 mm Weg) über 1 924 s statt 608 s (34 statt ≈ 5 Iterationen je Inkrement).
Ebenfalls verworfen: kleinere Inkremente gegen die Spitze nach dem Rollentausch (Schnapphaken Zeit 0,536: 10–11 N statt ≈ 3,4 N),
zweiseitige Paare, Stirnseite in der Hauptseite, Knoten zu Fläche (Doku 33 „EX5“). Die Stellungen bleiben in der Wiedergabe
gekennzeichnet (EX4); test_ex5 K und S3 bleiben rot, bis eine Lösung gefunden ist.

CalculiX-Eigenheiten (Proben, Doku 33 „PK1“ Nr. 9): eine Nebenseite darf in mehreren Paaren stehen; für ein abgeschaltetes
Paar darf kein `*CONTACT PRINT` stehen; am Schrittwechsel mit Reibung setzt CalculiX den Reibzustand neu (bei weiterem
Gleiten stellt sich μ·N wieder ein).

### 10.5b Übermaß weicher Teile schrittweise herausdrücken, Gummi im Kontakt (PK5)

**Befund (Doku 33 „PK5“):** CalculiX baut eine Anfangsdurchdringung bei Fläche zu Fläche **selbst linear über den ersten
Schritt** ab – die Kontaktkraft wächst mit der Schrittzeit (Probe Gummiblock C3D8, 1 mm Übermaß je Seite: t = 0,1 → 1,79 N,
t = 1 → 22,17 N; O-Ring P20 ebenso). Das Ergebnis gleicht dem Einfahren der Platte per vorgegebener Verschiebung
(Endkraft ±0,004 %, Zwischenwerte +1,2 … +1,8 %). Der frühere Satz „im ersten Inkrement voll“ galt nur für die Standard-
Inkremente 0,5/1 (ein bis zwei Inkremente). Gemessen und verworfen: `*CLEARANCE` (nur vor allen Schritten erlaubt,
ein fester Wert für alle Punkte – für eine gekrümmte Durchdringung falsch), Wärmeschrumpfen (zwei Zusatzschritte, ändert
die Werkstoffkarte), Einfahren des Gegenstücks (Zusatzschritt, nur wenn das Gegenstück über Lager gehalten ist) – alle drei
ohne Vorteil gegenüber dem eingebauten Abbau.

**Verfahren (automatisch, kein Zusatzschritt):**
1. **Erkennung** (`kontakt.paare`, `uebermass_weich`): wahre Tiefe der Knoten jeder Kontaktseite im Gegenkörper
   (`_tiefe`, Abstand zur ganzen Oberfläche des Gegenkörpers, innen/außen über die Außennormale, gesucht bis 10 % der
   Modelldiagonale). Ist sie größer als der Suchabstand, wird der Suchabstand dieses Paars auf 1,25·Tiefe erweitert –
   vorher galt ein O-Ring mit 0,3 mm Übermaß beim Standard-Suchabstand (0,05 mm) als „kein Gegenüber“. Übermaß
   > max(Berührung bis, 0,01·h_Neben) an einem **weichen Teil** (Gummi oder E ≤ 5 % des Gegenstücks, `ist_weich`) →
   Hinweis „Übermaß bis … mm am weichen Teil … bei (x; y; z) – wird im ersten Rechenschritt schrittweise herausgedrückt
   (linear über die Schrittzeit, Kraft-Weg je Inkrement = Einpressen); Lasten dieses Schritts wirken gleichzeitig“.
   Metall auf Metall (Presssitz P17) bleibt wie bisher.
2. **Gummi im Kontakt** (`InpSchreiber.gummi_kontakt`, `GUMMI_KONTAKT_INKREMENT`): alle Schritte mit Standard-
   Inkrementen rechnen mit Start 0,02 / größtem Inkrement 0,05 der Schrittlast. Nahezu inkompressibler Gummi (D1 = 0,001,
   K = 2 000 MPa) mit Kontakt divergiert in CalculiX bei Inkrementen über ≈ 0,08 (Restkraft bis 10¹⁶ in Richtung der
   Scheibendicke, auch nach elf Halbierungen und am Schrittwechsel); mit 0,05 rechnet P20 ohne eine Wiederholung. Das
   Netz ist es nicht (feiner: gleicher Abbruch), die Kontaktsteifigkeit nicht (K/10: gleicher Abbruch); mit D1 = 0,005
   ginge es auch mit 0,1/0,25, aber das verfälschte den Werkstoff (−0,33 % Kraft). Eigene Inkremente des Anwenders bleiben.
3. **Robustheit:** am Ende von Schritt 1 wahre Restdurchdringung aller Knoten der Nebenseite (`uebermass_rest`, wie die
   Spaltprüfung) – mehr als max(25 % des Übermaßes, 0,1·h) → Hinweis „Übermaß nicht herausgedrückt“ mit Rest, Ort und
   Abhilfe. Bricht die Rechnung im ersten Schritt ab, nennt die Meldung (`uebermass_ursache`) Übermaß, weiches Teil, Ort,
   den schon herausgedrückten Anteil und den Rest; Abhilfe: Übermaß prüfen bzw. verkleinern (tiefer als die halbe
   Wanddicke lässt es sich nicht herausdrücken) oder das Gegenstück mit Spalt zeichnen und einfahren, Netz an der
   Kontaktfläche feiner, Lasten von Schritt 1 in einen späteren Schritt.
4. **Kontaktsteifigkeit Gummi** (`kontakt.ALPHA_K_GUMMI`): K = 100·E₀/h_Neben statt 10·E/h. Bei Gummi ist der Druck
   0,3 … 0,5·E₀ (Metall 10⁻³ … 10⁻²), mit α = 10 dringt die Nebenseite 0,04·h ein – am O-Ring 1,5 … 3 % der Verpressung, und die
   Kraft stieg beim Verfeinern (Netzfolge nicht auswertbar). Gemessen an P20 (Netz mittel, 9 087 FHG): α = 10 / 100 / 1 000 →
   0,78557 / 0,80644 / 0,80877 N bei 25 % (Fehler ∝ 1/α; α = 100: −0,32 % gegen α → ∞, α = 1 000 kostet 21 % mehr Zeit);
   mit α = 100 sind drei Netze auf ±0,15 % gleich, weiterhin ohne Wiederholung.

Grenzen: Braucht ein Bauteil weiche Federn (Vorschritt, § 10.5), baut CalculiX das Übermaß schon im Vorschritt ab – das
Einpressen erscheint dann nicht im Kraft-Weg. Gummi im Kontakt rechnet wegen der kleinen Inkremente länger (P20: 66
Inkremente). Der Fehlalarm der Spaltprüfung bei grobem Netz auf starker Rundung
(P20 mit h = 0,34 mm) ist behoben (§ 10.5, „Rundung der Nebenseite“); P20 rechnet trotzdem mit h = 0,24 mm (Sollwert und
Messung unverändert).

### 10.6 Validierung P14–P20 (`run_validation.py --case …`, Erzeugung `tests/erzeuge_faelle_pr6.py`)

| Fall | Aufbau | Ergebnis | FHG / Zeit |
|---|---|---|---|
| P14 Hertz (K4-Geometrie) | Zylinder R 20 auf Block 120 × 60 mm (30·b; bis PR6 40 × 20), reibungsfrei, Halbmodell, F' = 18 125 N/mm, Kontaktzone 0,2 mm | **6/6** (PK3): Kontaktkraft ±0,000 %, **p₀ +3,89 %** (Voxel K4 +2,1 %), σzz(b) +0,28 %, σzz(2b) +0,73 %, Von-Mises Oberfläche −2,54 %, **Von-Mises-Maximum (0,70·b) +3,25 %** (mit Block 40 × 20: +9,45 % rot, Ursache Halbraum-Annahme, Doku 33 „PK3“) | 131 532 / 154 s (PK6, vorher 224 s; p₀ +3,96, σzz(b) +0,91, σzz(2b) +1,12, V-M-Max +2,93, V-M-Oberfläche −1,68 %) |
| P15 Schraube in Hülse (LS1) | Vorspannung 10 kN in Schritt 1, Axiallast 5 kN in Schritt 2, Kopf/Mutter verbunden | **5/5**: Hülse nach Anziehen +0,04 %, Schraube unter Last −0,24 %, Φ·F_A −2,98 % (Kopf-/Mutternachgiebigkeit wie Voxel) | – / 13 s |
| P16 Rutschgrenze (LS4-Geometrie) | Überlappstoß μ = 0,2, F_V = 10 kN, Querlast 1,1 und 1,5·μF_V (2 Lastfälle) | **8/8 seit PK6** (vorher 7/8; Reibkraft 1,1 / 1,5·μF_V −1,03 / −1,10 %, F_K −0,85 / −1,06 %, ∫\|τ\|/∫p ±0,001 %); bis PK5 **7/8**: ∫\|τ\|/∫p = 0,2000 in beiden Lastfällen (alle geschlossenen Knoten gleiten), F_K −0,9/−1,2 %, Schraube ±0 %, Reibkraft (Vektorsumme) −1,6 %, **bei 1,5·μF_V −2,04 % rot** (Toleranz 2 %; PK4: nicht Drehung/Streuung der Gleitrichtungen (0,02 %), sondern F_K und Schraubenkraft im Schritt 2 −1,2 % plus Ft/Fn 0,1983; feineres Netz 2/1,5: −1,995 %, 2/1,0: −1,985 %, Zeit ×6,5/×20, Doku 33 „PK4“, 42 K4) | – / 231 s (UK2: Lastfall 2 ab Schritt 2, § 10.9; PK6 310 s, vorher 421 s) |
| P17 Presssitz | Welle in Nabe, Übermaß 0,02 mm, ebene Dehnung, μ = 0,2, Lamé | **7/7**: Fugendruck −0,20 %, Normalkraft −0,21 %, σθ −0,21/−0,28 %, σr +0,09/+0,37 %, u_r(c) −0,27 % | – / 34 s |
| P18 Schnapphaken | PA6-Kragarm mit Rastnase (α 30°, Hinterschnitt 0,8), Stahl-Gegenstück eingeschoben, μ = 0,2, große Verformungen, 3 Schritte, Kraft-Weg je Inkrement | **6/6** (PK1, Kontakt nach wahrem Abstand § 10.5a, 3 Durchläufe): Schräge W/P = (μ + tan α)/(1 − μ·tan α) +1,39 %, ∫\|τ\|/∫p = 0,2000, **Rastfläche W/P −0,78 %, P −1,93 %**, eingerastet u_z = 0 und R = 0 (Rückstellung, Kontakt offen); vorher (PR6) Rastfläche rot (W/P 1,04 statt μ, P +11,6 %) | 52 791 / 4 014 s (PR6 1 197 s) |
| P19 Wärme nach Anziehen (LS7) | Stahlschraube in Aluminiumhülse, +100 K nach dem Anziehen | **3/3**: +0,55 % gegen VDI mit Kopf-/Mutternachgiebigkeit (Schnellmodus +0,32 %), −3,16 % gegen „starr“ (−3,38 %) | – / 13 s |
| P20 O-Ring (PK5, `tests/erzeuge_faelle_pk5.py`) | Schnur d = 4 mm, NR (Neo-Hooke der Bibliothek) zwischen Stahlplatten, reibungsfrei, ebene Dehnung (Scheibe 0,5 mm), Viertelquerschnitt; Platte im Übermaß 15 % gezeichnet (0,3 mm), Schritt 1 drückt es heraus, Schritte 2/3 fahren auf 20/25 %; Kraft-Weg je Inkrement | **4/4**: Kraft bei 15 / 20 / 25 % −0,30 / −0,41 / −0,37 %, Kontaktkraft = Reaktion −0,37 %; Sollwert: feinstes Netz einer Netzfolge (±0,15 % gleich) + Kontaktsteifigkeit auf K → ∞ hochgerechnet (Doku 33 „PK5“); 66 Inkremente, 0 Wiederholungen; Lindley (Richtwert) 23–25 % darunter | 9 087 / 387 s |

![Hertz: Kontaktdruck auf dem Zylinder und Profil gegen Hertz](bilder/pr6_hertz_kontaktdruck.png)
![Überlappstoß: Haften/Gleiten in der Fuge](bilder/pr6_ueberlappstoss_status.png)
![Schnapphaken: Fügen, Gleiten, Einrasten](bilder/pr6_schnapphaken.gif)
![Schnapphaken nach PK1 (Kontakt nach wahrem Abstand): 6 Stellungen im echten Maßstab](bilder/pk1_schnapphaken_streifen.png)

### 10.8 Rechenzeit mit Kontakt (PK6)

Die Zeit hängt an der **Zahl der Iterationen** (je ≈ 4–5 s: Steifigkeitsaufbau einkernig, Löser mehrkernig, § 10.2). Gemessen an P14/P16
(Doku 33 „PK6“): **ein Inkrement je Schritt** (Start = größtes = 1) statt 0,5 / 1 und der Vorschritt (1 % der Last, nur zum
Schließen des Kontakts) in einem Inkrement – P14 46 → 30 Iterationen (ccx 219 → 142 s, −35 %), P16 66 → 49 (405 → 310 s, −24 %), P16 jetzt
8/8 (Reibkraft 1,5·μF_V −2,04 → −1,10 %). Der Vorschritt allein ist bitgleich (46 → 40). Kosten: bei P14 liegen drei Messgrößen
0,07 / 0,63 / 0,39 Punkte weiter vom Sollwert, zwei 0,31 / 0,86 näher (alle ≤ 3,96 % bei 5 %), weil ein Inkrement einen etwas anderen
Kontaktrand findet. **Verworfen** (gemessen): Kontaktsteifigkeit α 5 / 20 (ändert die Eindringung, α 20 langsamer), Abbruchschwelle
`delcon` 0,01 (P16 −8 %, Reibschub minimal schlechter), größtes Inkrement 0,5 bei P18 (keine Ersparnis: ccx vergrößert bei 16–30
Iterationen je Inkrement nicht). **P18** (4 014 s, drei Durchläufe) bleibt unverändert: die Zeit steckt in den zwei Gleitphasen mit
Rollentausch (≈ 20 Iterationen je Inkrement); offener Hebel ist ein Neustart (`*RESTART`) für die Durchläufe 2 und 3 (K6 in Doku 42).

**UK1 (Referenzlauf des Nutzers und Bewertung der Hebel, Doku 33 „UK1“):** Der Schnapphaken des Nutzers (10 Schritte, ohne
Reibung, 36 714 FHG) brauchte 2 499 s in **4 Durchläufen**: 1 grob (ein Inkrement je Schritt, Ausgabe nur Schrittende) findet
Kraft über einem Spalt; 2 rechnet **dasselbe** mit Verlaufsinkrementen 0,1/0,25, nur um die Zeitpunkte genau zu bestimmen;
3 und 4 mit je einem Rollentausch (11 bzw. 12 ccx-Schritte). Im letzten Durchlauf 76 Inkremente (6 je Schritt, 18 im
geteilten Schritt 3), 500 Iterationen (6,6 je Inkrement), 0 Wiederholungen. Je Durchlauf wurden Zeit und Iterationen damals
nicht gespeichert (seit UK1 in `konvergenz["durchlaeufe"]`); geschätzt ≈ 1 650–1 800 Iterationen insgesamt → **≈ 1,4–1,5 s je
Iteration** (nicht 5 s, wie die Planung aus 500 Iterationen und der Gesamtzeit schloss). Bewertung der Hebel:
* **`*RESTART` für die Durchläufe 3 und 4** (Neustart am Ende des letzten vollen Schritts vor dem Ereignis): Ereignisse bei Zeit 2,83
  und 2,47 → Schritte 1–2 entfallen = 12 von 76 Inkrementen je Durchlauf → **≈ 9 % der Gesamtzeit** (Suite-P18, Ereignisse bei
  1,35 und 1,77, nur Schritt 1 entfällt: ≈ 5–6 %). P14/P16 haben nur einen Durchlauf – dort bringt er nichts. Unter der Schwelle
  20 % → **nicht umgesetzt, keine P18-Rechnung** (Plan UK1 Nr. 5); Voraussetzung wäre außerdem, dass die Paare je Hauptfläche und
  die umgekehrten Paare schon in Durchlauf 2 definiert sind.
* **Schritte überspringen / größere Schritte:** P14/P16 rechnen schon ein Inkrement je Schritt (PK6) – nichts zu überspringen.
  Beim Referenzlauf liegt der Hebel in den **Verlaufsinkrementen je Schritt** (jeder Schritt beginnt wieder bei 0,1, höchstens 0,25):
  Gleitweg je Inkrement bei 10 Schritten 0,05–0,14 mm, bei Elementen der Kontaktzone von 0,3–0,5 mm. Bemessen nach dem Gleitweg
  (≤ halbe Elementkante) wären es ≈ 2 Inkremente je Schritt statt 6 (Schätzung 76 → 20–30 Inkremente) – Vorschlag für den
  Zeitschritt-Umbau des Nutzers (§ 12.4), nicht gemessen.
* **Mehrkernig mit Kontakt** bleibt der größte Einzelhebel (Steifigkeitsaufbau einkernig, § 10.2, Doku 42 K2).

### 10.9 Kontakt schneller: Zeitbilanz, Neustart ab gemeinsamem Schritt, Kontaktflächen (UK2)

**Zeitbilanz vorher** (Messwerte UK1/PK6, Doku 33 „UK1“; nicht neu gemessen). CalculiX nennt keine Zeiten je Teil einer
Iteration; der Anteil des Kontakts folgt aus dem Vergleich der Kosten je Freiheitsgrad und Iteration:

| Fall | FHG | Iterationen | s je Iteration | µs je FHG und Iteration | Kontaktfedern | Wiederholt durch Durchläufe | gleicher Anfang mehrerer Lastfälle |
|---|---|---|---|---|---|---|---|
| P14 Hertz (reibungsfrei) | 131 532 | 30 | 4,45 | 34 | 15 823 → 1 647 | 0 % (1 Durchlauf) | – (1 Lastfall) |
| P16 Überlappstoß (μ 0,2) | 52 143 | 23 + 26 | 6,1 | 117 | ≈ 110 000 | 0 % | **Schritt 1 (Anziehen) in beiden Lastfällen: 77 von 300 s = 26 %** |
| Schnapphaken des Nutzers (μ 0) | 36 714 | ≈ 1 700 | 1,45 | 39 | – | Durchlauf 2 rechnet alles fein neu; Durchläufe 3/4 die Schritte vor dem Ereignis ≈ 9–10 % | – (1 Lastfall) |

* P14 und der Schnapphaken kosten je FHG gleich viel – dort zählt das Netz, der Kontakt ist klein. Bei P16 kostet eine
  Iteration je FHG **3,4-mal so viel**: Reibung (unsymmetrisches Gleichungssystem) und ≈ 110 000 Kontaktfedern
  (Oberflächennetz P16, 98 457 FHG: 597 Dreiecke der Nebenseite → 133 721 Federn, **224 je Dreieck**, weil CalculiX jedes
  Dreieck der Nebenseite mit den Dreiecken der Hauptseite verschneidet). Diese Fuge liegt wirklich an (am Ende noch 75 %
  der Federn) – wegschneiden lässt sie sich nicht. Weniger Federn gäbe nur ein anderes Kontaktnetz (Hauptseite gröber als
  die Nebenseite: weniger Verschnitte je Dreieck) → Zahlen an UA2 (Kontaktnetz).
* **Reihenfolge der Hebel:** 1. Neustart ab gemeinsamem Schritt mehrerer Lastfälle (P16 −26 %, P14/Schnapphaken 0);
  2. Kontaktaufwand je Iteration (P16 ≈ 2/3 der Iteration, nur über das Kontaktnetz, UA2; Kontaktflächen eingrenzen bringt
  bei P14/P16 nichts – die Fläche ist seit PK1 auf zugewandte Dreiecke im Suchabstand beschränkt); 3. Neustart der
  Durchläufe 3/4 ab dem Ereignis (Schnapphaken ≈ 9–10 %, P18 5–6 %, P14/P16 0); 4. Schrittweite (P14/P16 schon ein Inkrement
  je Schritt, PK6; Schnapphaken siehe unten). **Mehrkernig mit Kontakt:** entschieden (Anwender) – Kontaktrechnungen
  laufen nur einkernig (Fehler in CalculiX, § 10.2), nicht erneut prüfen. **Überholt durch CX1 (14.11.2026, § 1.7):** PaStiX-Löser mehrkernig auch mit Kontakt.

**Neustart ab gemeinsamem Schritt** (`rechnung._neustart_plan`, `_neustart_inp`, `neustart_zusammensetzen`): vor dem ersten
Lastfall schreibt das Programm die Eingabe jedes Lastfalls und vergleicht sie (`inp_teile`: Modellteil ohne Kopfzeile, Schritte
als Text). Stimmen Modell und die ersten m ccx-Schritte eines späteren Lastfalls mit einem früheren **Zeichen für Zeichen**
überein (gleiche Lasten, Lager, Inkremente, Ausgaben – z. B. das Anziehen der Schraube vor verschiedenen Betriebslasten),
schreibt der frühere Lauf am Ende von Schritt m eine Sicherung (`*RESTART, WRITE`, im Schritt danach abgeschaltet) und der
spätere rechnet nur die Schritte ab m + 1 (`*RESTART, READ, STEP=m`, Sicherung als `.rin` verlinkt). Die Ergebnisse bis
Schritt m übernimmt er aus dem früheren Lauf (gleiche Eingabe → gleicher Zustand): `.frd` und `.dat` werden zusammengesetzt
und wie ein durchgehender Lauf gelesen – auch die Zwischenstände während der Rechnung. Quelle ist der früheste Lastfall mit
dem längsten gemeinsamen Anfang (er rechnet Schritt m selbst). Nur nichtlineare Rechnungen mit mehreren Lastfällen; ein
Lastfall mit eigenem Kontakt-Durchlauf 2+ (andere Eingabe) rechnet wie bisher von vorn. Misslingt das Weiterrechnen ohne
Konvergenzproblem (z. B. Sicherung nicht lesbar), rechnet derselbe Lauf von vorn (`konvergenz["durchlaeufe"][…]["neustart_fehler"]`);
sonst steht `"neustart": {"lastfall": q, "ccx_schritt": m}` dort. Sicherungen werden nach der Rechnung gelöscht.

**Gemessen** (`tests/messung_uk1.py`, wie `run_validation.py --case`, Messruhe; Doku 33 „UK2“):

| Fall | vorher (UK1) | nachher (UK2) | Messgrößen |
|---|---|---|---|
| P16 Überlappstoß, 2 Lastfälle | ccx 139,2 + 160,8 = **300,0 s**, gesamt 307,9 s; 23 + 26 Iterationen | ccx 143,0 + 82,5 = **225,5 s (−25 %)**, gesamt 231,0 s; 23 + 14 Iterationen (Lastfall 2 ab Schritt 2) | 8/8, alle acht Werte unverändert (−1,026 / −0,853 / −1,101 / −1,055 %, …) |
| P14 Hertz, 1 Lastfall | ccx 133,5 s, 30 Iterationen | ccx 135,1 s, 30 Iterationen (nichts gemeinsam – unverändert) | 6/6 unverändert |
| P15 / P17 | – | einzeln über `--case` | 5/5, 7/7 unverändert |

P14 + P16 zusammen 433,5 → 360,6 s ccx (−17 %) – unter der Schwelle von 20 % für eine Gegenprobe am Schnapphaken (Plan UK2
Nr. 5); der Schnapphaken hat einen Lastfall und gewinnt durch den Neustart nichts. Die Sicherung am Ende von Schritt 1 kostet
bei P16 ≈ 1–2 s (Lastfall 1: 139,2 → 143,0 s, im Rahmen der Streuung). **Restzeit** (U30) nach Schritt 1 von Lastfall 1:
geschätzt 66,2 s, wahr 66,9 s; Lastfall 2 rechnet nur einen Schritt mit einem Inkrement – eine Schätzung gibt es dort erst am Ende
(die Anzeige zeigt den Lastanteil ab 50 %).

**Kontaktflächen wählen** (U26, `Kontaktpaar.kontaktflaechen_a/b`, Standard leer = automatisch): mit einer Wahl sind nur diese
Programmflächen Kandidaten (`kontakt.paare`), davon wie bisher nur die zugewandten Dreiecke im Suchabstand. Die Auftragsprüfung
meldet Flächen, die nicht zum Bauteil der Seite gehören; liegen die gewählten Flächen sich nicht gegenüber, nennt die Meldung die
Wahl als Ursache. Die Wahl in der Oberfläche baut UA6; die Netzverfeinerung an den gewählten Flächen gehört in
`vernetzer.kontakt_kandidaten` (UA2). Der **Suchabstand** bleibt Angabe des Projekts bzw. 0,5 % der Diagonale: ein Suchabstand
aus der vorgegebenen Bewegung wäre beim Schnapphaken so groß wie die Angabe des Nutzers (5 mm, Gleitweg), ändert dort also
nichts, und vergrößerte ihn bei P18/P20 ohne Zeitgewinn – nicht umgesetzt.

### 10.10 Starrer Körper und Kontaktflächen wählen (UA6)

**Starrer Körper** (U25, Werkstoff-Dict `"starr": true` je Bauteil, Haken „Starrer Körper (verformt sich nicht)“ im
Werkstoffdialog, nur für ein einzelnes Bauteil einer Baugruppe; `Werkstoff.starr`):
* `InpSchreiber._starre_bauteile`: je Gruppe starrer Bauteile (untereinander über Verbund verbunden) ein
  `*RIGID BODY, NSET=ST<i>, REF NODE, ROT NODE` über **alle** Knoten; Bezugs- und Drehknoten im Knotenschwerpunkt. Ein mit
  Verbund angehängtes verformbares Bauteil hängt an den gemeinsamen Knoten. Lasten auf den Flächen gibt CalculiX über die
  Kopplung weiter (unverändert geschrieben).
* Lager und vorgegebene Verschiebungen auf seinen Flächen: jede Zeile a·u_k = c wird über u_k = u_r + θ × (x_k − x_r) zu
  a·u_r + ((x_k − x_r) × a)·θ = c und alle Zeilen des Körpers gemeinsam in die Stufenform gebracht (`_zwang_starr`, Drehspalten
  mit der Bauteilgröße skaliert) – höchstens sechs Zeilen, `*BOUNDARY` am Bezugs-/Drehknoten bzw. `*EQUATION` über beide.
  „Fest“ ergibt sechs Randwerte, Gleitlager je Ebene drei Zeilen. Lagerreaktion = Kraft am Bezugs-/Drehknoten (.dat) abzüglich
  der Lasten auf dem Körper (wie Gelenk); mehrere Lager eines starren Körpers zeigen die Summe (Hinweis). Kraft-Weg einer
  vorgegebenen Verschiebung: Kraft am Bezugsknoten.
* Kontakt: Nebenseite = das verformbare Bauteil, Kontaktsteifigkeit mit dessen E (`kontakt.paare`). Abgewiesen: beide
  Bauteile eines Kontakts starr, alle Bauteile starr, Schraube starr, Gelenk/starre Kopplung auf einer Fläche des starren
  Körpers (dort unnötig – Lager/Kraft direkt auf die Fläche).
* Messung P14 mit starrem Zylinder (Doku 33 „UA6“): 6/6 gegen Hertz mit E* = E/(1 − ν²), **ccx 73,6 s statt 132,6 s**
  (−44 %) bei gleichem Netz – die Knoten des starren Körpers sind abhängig, die Gleichungen kleiner.
* **Schnellmodus:** `WarpSolver` rechnet einen starren Körper mit E × `STARR_FAKTOR` (1000), ohne Wärmedehnung, mit
  Modellwarnung. K4: 6/6 gegen Hertz (zweite Seite 1000-fach steif), 54 statt 93 Iterationen.

**Kontaktflächen wählen und anzeigen** (U26/U31; Rechenteil § 10.9 UK2):
* Projekt: Kontakt-Dict `faces_a`/`faces_b` = Flächen-Hashes wie bei den Randbedingungen (fehlen = automatisch).
  `auftrag_aus_projekt` → `kontaktflaechen_a/b` (Rechnung nur auf ihnen, `kontakt.paare`) und, wenn beide Seiten gewählt sind,
  `flaechen_a/b` (Netzverfeinerung an der Wahl, `netzsteuerung.kontakt_groessen`, Prüfsumme „Netz merken“). Nur bei Kontakt
  ohne Verbund.
* Oberfläche (`fenster/bauteile.py`): **Kontakt anlegen** – erst Flächen von Körper A wählen, dann mit Strg + Klick Flächen von
  Körper B, Knopf „Kontakt anlegen“; nur A gewählt → Hinweis „Körper B dazuwählen“; ohne Auswahl wie bisher alle erkennen.
  Gibt es den Kontakt schon, bekommt er die gewählten Flächen. **Eigenschaftsfeld des Kontakts:** Zeile „Kontaktflächen“
  (Vorschlag oder von Hand, Anzahl je Bauteil), Anzeige im Modell: beide Bauteile durchscheinend, Flächen kräftig (A blau,
  B orange); Knöpfe „Gewählte Flächen hinzufügen“, „Gewählte Flächen entfernen“ (jede Seite behält mindestens eine),
  „Automatisch“.
* **Vorschlag** `kontakt.flaechen_vorschlag(form_a, form_b, such)`: Flächen beider Seiten im Suchabstand (Hüllquader,
  BRepExtrema), die sich an den nächsten Punkten zugewandt sind (Normalen ≤ −0,3) – Stirnflächen, die die Gegenseite nur an
  einer Kante berühren, fallen weg (Hertz: Mantel ↔ Oberseite, 1 + 1; Presssitz 1 + 1; Schnapphaken 7 + 7 statt 8 + 8
  Kandidaten). Dauer < 0,1 s.
* **Zeitgewinn:** an P14/P16 keiner (bitgleich, Doku 33 „UA6“) – die Automatik nimmt dieselben zugewandten Dreiecke. Die Wahl
  lohnt, wenn bewusst weniger Flächen gewählt werden als zugewandt sind, und sie macht sichtbar, wo gerechnet wird.

### 10.11 Vorschlag: Voxel-Vorlauf für den Kontakt nach wahrem Abstand (KS7; umgesetzt in PV1, § 10.12)

**Idee des Nutzers.** Der Schnellmodus kennt nach ≈ 1 min den Kontaktverlauf des großen Gleitens Teilschritt für Teilschritt
(Doku 25 § 19.10: `results["contact"]["teilschritte"]`, `["ereignisse"]`). Präzise findet dieselben Stellen heute erst im Nachhinein
über die Spaltprüfung (§ 10.5a) und braucht dafür weitere Durchläufe. Vorschlag: den Ablauf (`kontakt_ablauf`: Paare je Hauptfläche,
Ereignisse mit Zeitpunkt, Teilschritte) **vor dem ersten Durchlauf** aus dem Voxel-Lauf setzen; die Spaltprüfung bleibt als Sicherung.
Belege: Doku 33 „KS7“ (Voxel), „PK1“, „UK1“–„UK4“ (Präzise, Rohdaten `rechenkern/messung/uk1/P18_Schnapphaken_uk3_*.json`, Ergebnis des

**Heute (gemessen).**

| Fall | Durchläufe (Zeit je Durchlauf, ccx) | Ereignisse (Programmzeit, Präzise) | ccx gesamt |
|---|---|---|---|
| P18, 3 Lastschritte, μ 0,2 (UK3) | 753 / 1 200 / 1 523 s | 1,35 (UMKEHREN Schräge), 1,77 (UMKEHREN Rastfläche) | 3 476 s |
| P18 „ein Schritt“ (UK3 Nr. 6) | 399 / 708 / 1 177 s | 0,20, 0,44 | 2 284 s |
| Projekt des Nutzers, 10 Schritte, μ 0 (UK1) | 4 Durchläufe (Zeiten nicht gespeichert; ≈ 1 700 Iterationen à 1,45 s) | 2,47 (Fläche 9, Fehler bei 2,68), 2,83 (Fläche 8, Fehler bei 3,0); Durchdringung bei 8,1 nach 4 Durchläufen nicht behoben | 2 499 s |

Der letzte Durchlauf allein kostet bei P18 1 523 s (44 %), im Einschritt 1 177 s (52 %); die Durchläufe davor rechnen bis zum Ereignis
denselben Weg (UK3 Nr. 11: ≈ 48 % wiederverwendbar, ein Neustart mitten im Schritt geht mit ccx 2.23 nicht, UK4).

**Voxel-Ereignisse gegen Präzise-Ereignisse** (Gleitweg s des Gegenstücks in mm; Voxel h = 0,109 mm, Teilschritt ≈ 1 Voxel):

| Stelle | Präzise | Voxel (KS7) | Voxel − Präzise |
|---|---|---|---|
| P18: Rundung des Gegenstücks über die Kante Schräge → Rastfläche | 1,35 (s 1,44, letzter richtiger Zeitpunkt) | Kontaktpunkt am Haken erreicht die Kante (z = 1,0) bei 1,435–1,478 (s 1,64–1,75), Normale kippt 30° → 0° (Flächenwechsel 1,478, Sprung 0,54 mm) | +0,2 … +0,3 mm |
| P18: Unterseite des Gegenstücks über die hintere Nasenkante | 1,77 (s 2,45) | Kontaktpunkt am Haken bleibt ab 1,913 (s 2,79) bei x = 17,32 stehen, der auf dem Gegenstück wandert weiter (Rollenwechsel: die Kante des Hakens trägt) | +0,3 mm |
| Anwender: Kante Schräge → Rastfläche | 2,47 / 2,83 (s 1,36 / 1,56; Fehler bei s 1,47 / 1,65) | Kante erreicht bei 3,0–3,167 (s 1,65–1,74), Sprünge bis 3,667 | +0,1 … +0,4 mm |
| Anwender: hintere Nasenkante | nicht gefunden (Hinweis „Kraft über Spalt an 43 Ausgabezeitpunkten“) | Rollenwechsel ab 4,83–5,0 (s 2,66–2,75) | – |
| Anwender: Abschnappen (Durchdringung Rastfläche) | 8,1 (s 4,455) | Sprung + Normale −x bei 8,167 (s 4,49) | +0,04 mm |
| P18: Kontaktbeginn | Anfangsspalt (Hinweis) | 0,500 (s 0,30), Normale der Schräge | – |

Die Voxel-Ereignisse liegen **0,04–0,4 mm** (½–4 Voxel) später als die Präzise-Zeitpunkte. Präzise meldet den letzten Ausgabezeitpunkt
**vor** dem Befund, also systematisch früher; die Voxel-Zeit ist die erste Teilschrittlösung **mit** dem Ereignis. Der Übergang Schräge →
Rastfläche streut im Schnellmodus von Lauf zu Lauf um ≈ 1 Teilschritt (Doku 33 „KS7“ Nr. 7).

**Vorschlag (vier Teile).**
1. **Zeitpunkte und Schrittgrenzen.** Je Voxel-Ereignis `flaechenwechsel` (Kante überfahren) und `rollenwechsel` (Kontaktpunkt auf einer
   Seite steht, auf der anderen wandert – die stehende Seite trägt mit einer Kante; Erkennung siehe Doku 25 § 19.10) ein Präzise-Ereignis
   `UMKEHREN` für die Hauptfläche, die der Kontakt verlässt bzw. deren Kante trägt, bei **t_s = t_v − Reserve**. Reserve: 0,5 mm Gleitweg
   (≈ 4–5 Voxel, über der gemessenen Abweichung 0,4 mm), höchstens bis zum vorigen Ereignis bzw. zur vorigen Schrittgrenze, nie vor eine
   Lastschrittgrenze mit Messwerten (zu früher Rollentausch auf der Schräge verfälscht die Schräge: PR6 Nr. 13, W/P 13,6 im Voxel-Versuch
   KS3 Nr. 4). `sprung` mit Normale entgegen der Gleitrichtung (Abschnappen) → Fläche, in die die Nebenseite eindringen würde, ab t_s
   wieder `ADD` (heute das Ereignis bei 8,1).
2. **Schrittweite.** Die Teilschritte des Voxel-Laufs geben Abschnitte: ruhig (Normale konstant, kein Sprung, ≤ 6 Kontakt-Iterationen) →
   `KONTAKT_INKREMENT` bzw. Verlauf 0,25; **Ereignisfenster** [t_s, t_v + 0,2 mm] → eigener Teilschritt (Lastschritt teilen wie heute)
   mit Start- und größtem Inkrement so, dass der Gleitweg je Inkrement ≤ halbe Elementkante der Nebenseite (PK1 Nr. 8: Restspalt ≈
   (Gleitweg + Elementkante)·tan Knick). P18 Schritt 2: heute 20–40 Iterationen je Inkrement im Gleitschritt (UK3 Nr. 5).
3. **Kontaktaufbau.** Paare je Hauptfläche (`je_flaeche`) und die umgekehrten Paare von Anfang an; Zuordnung Voxel → Programmfläche über
   den Ort auf der Gegenseite (`ort_gegen`, Referenzlage) und die Normale: nächste Fläche des Hauptbauteils, deren Normale höchstens 20°
   von der Kontaktnormale abweicht (beim Flächenwechsel die Normale **vor** dem Ereignis). Damit sind auch die Voraussetzungen für einen
   Neustart ab gemeinsamem Schritt erfüllt (UK2 Nr. 6: alle Paare schon im ersten Durchlauf definiert).
4. **Startwerte, Vergleichswerte.** Ein statischer ccx-Schritt nimmt keinen Startwert der Verschiebung für das Newton-Verfahren;
   welche Typen von `*INITIAL CONDITIONS` ccx 2.23 in einem statischen Schritt auswertet (z. B. `TYPE=DISPLACEMENT`), ist mit einer
   Würfelprobe zu prüfen – der Vorschlag setzt es nicht voraus. Stattdessen **Vergleichswerte**: Normal-/Reibkraft und tragende Fläche
   des Voxel-Laufs je Programmschritt neben die Präzise-Werte; Abweichung > 15 % → Hinweis „Schnell und Präzise weichen ab“ (Voxel ±1,5–4 %
   Kraft, P18 +1,5 %, Nutzerprojekt +4 %). Der Anfangsspalt aus dem Voxel-Lauf (Kontaktbeginn) kann den Vorschritt ersetzen.

**Erwarteter Zeitgewinn** (aus den Messungen, Voxel-Lauf wie im Programm eingerechnet):

| Fall | heute | mit Vorlauf (Ereignisse richtig) | Gewinn |
|---|---|---|---|
| P18, 3 Lastschritte | 3 476 s | 58 s + ≈ 1 523 s = 1 581 s | **−55 %** |
| P18 „ein Schritt“ | 2 284 s | 58 s + ≈ 1 177 s = 1 235 s | **−46 %** |
| Projekt des Nutzers | 2 499 s | 54 s + ≈ 725 s (letzter Durchlauf, Schätzung 500 It. × 1,45 s) ≈ 780 s | ≈ **−69 %** |
| P14/P16 (kein Kantenereignis) | 135 / 226 s | unverändert (Vorlauf nur bei großem Gleiten) | 0 |

Wird ein Ereignis verfehlt, findet die Spaltprüfung es wie heute, und es folgt ein weiterer Durchlauf (Rückfall auf den heutigen Ablauf,
Mehrkosten ≈ der Voxel-Lauf). **Grenzen/Risiken:** andere Geometrie (Voxelstufen, Rundungen < 3 Voxel gelten als Kante), Netz-/Kantenunterschiede
Tet10 ↔ Voxel, Voxel-Kräfte ±1,5–4 %, Streuung am Übergang (± 1 Teilschritt), Reibung/Haften im Voxel weich; ein falscher Vorschlag darf nie
schlechter sein als heute (Spaltprüfung bleibt, `KONTAKT_DURCHLAEUFE` bleibt). Umsetzung: PV1, § 10.12.

### 10.12 Voxel-Vorlauf für den Kontakt nach wahrem Abstand (PV1)

Umsetzung des Vorschlags § 10.11 (`src/praezise/vorlauf.py`; Messungen Doku 33 „PV1“).

**Woher die Ereignisse kommen (`Auftrag.vorlauf`).**
* **Oberfläche:** liegt ein aktuelles Ergebnis des Modus Schnell vor (nicht veraltet), übernimmt `_praezise_vorbereiten` dessen
  Teilschritte und Ereignisse je Lastfall (`{"je_lastfall": {k: …}}`). Es wird **nicht noch einmal gerechnet**; ohne Schnellergebnis
  rechnet Präzise wie bisher (Spaltprüfung, weitere Durchläufe).
* **`fem_api.praezise_rechnen(…, vorlauf=None)`:** übernimmt ein vorhandenes Ergebnis (`groessenfeld` = Schnellergebnis, geladenes
  `Projekt` mit Ergebnis); sonst rechnet es den Schnellmodus einmal ohne Fenster (`vorlauf.rechne_vorlauf`, GPU, P18 ≈ 1 min) – aber nur,
  wenn eine **Wegvorgabe ein Bauteil eines Kontakts mit Abheben/Gleiten** bewegt (`vorlauf_noetig`; von 30 Präzise-Fällen nur P18 und der
  O-Ring P20) **und** – nach dem Vernetzen geprüft (`rechne(vorlauf_rechnen=…)`, `gleiten_moeglich`) – der Weg quer zur Druckrichtung
  einer ebenen Kontaktseite größer als die halbe Elementkante ist (O-Ring P20 wird senkrecht zusammengedrückt: kein Vorlauf; sind beide
  Seiten gekrümmt wie am Schnapphaken: Vorlauf). `vorlauf=False` schaltet ab (Vergleichsmessung), ein dict sind fertige Daten. Suite-Fall
  P18 rechnet den Vorlauf selbst.
* `vorlauf.aus_ergebnis`: Teilschritte (Kurzbild je Kontakt), Ereignisse, Vergleichswerte je Lastschritt; Orte und Normalen aus dem
  Rahmen des Lösers ins Modellsystem (x = Rᵀ·x′), JSON-fähig (NaN → None). Gleitweg über der Programmzeit (`gleitweg_tabelle`, aus der
  größten Wegvorgabe an einem Kontaktbauteil, Summe |Δ Faktor|·|v|) wird vor der Option „ein Schritt“ eingetragen.

**Übersetzung (`ablauf_aus_vorlauf`, vor dem ersten Durchlauf je Lastfall).** Je Präzise-Paar (gleiche Bauteile wie im Vorlauf; die
Normale des Vorlaufs ist die Außennormale der Gegenseite):
1. **UMKEHREN** für die Hauptfläche F, auf der der Kontakt **vor** dem Ereignis lag (Normale ≤ 20°, Ort ≤ 5 Voxel bzw. 2 Elemente),
   bei `flaechenwechsel` und `rollenwechsel` mit der Kante des **Hauptbauteils** als Träger. Pendelt die Normale am Übergang zurück
   (wieder ≤ 10° an F, `RUECKKEHR_GRAD`), zählt erst der letzte Wechsel; eine Normale „zwischen“ zwei Flächen (Abrollen über eine
   30°-Kante, ≈ 15° von beiden) ist keine Rückkehr. Die Fläche jenseits der Kante wird **nicht** mitgetauscht (P18: Rastfläche W/P
   +32,7 %, Doku 33 „PV1“ Nr. 9) – sie folgt mit ihrem eigenen Ereignis oder über die Spaltprüfung.
2. **Zeitpunkt:** der Flächenwechsel erscheint im Voxel erst, wenn die Normale kippt (Nutzerprojekt: s 2,02 mm statt 1,36 in Präzise).
   Maßgeblich ist deshalb der erste Teilschritt, in dem der kraftgewichtete Kontaktort von F bis auf **2 Voxel** an die Kante heranreicht
   (`KANTE_VOXEL`), **ohne Vorhalt** (`RESERVE_MM` = 0) – nie vor den Anfang des Lastschritts (dessen Ende hat Messwerte) und nie vor das
   vorige Ereignis. Begründung (gemessen, Doku 33 „PV1“ Nr. 14): **zu früh** getauscht misst die getauschte Fläche ihre Knoten gegen die
   Verlängerung der Gegenseite und verfälscht Werte, ohne dass die Spaltprüfung einen Durchlauf auslöst (Nutzerprojekt mit 0,5 mm Vorhalt:
   Seitenkraft beim Gleiten auf der Oberseite 0,87 statt ≈ 0 N); **zu spät** zeigt sich als Kraft über einem Spalt jenseits der Kante,
   die die Spaltprüfung findet und mit einem weiteren Durchlauf behebt.
3. **ADD** bei `sprung` mit kippender Normale (> 45°, Abschnappen): getauschte Flächen, deren Kante höchstens 3 Voxel vom Kontaktort
   nach dem Sprung liegt, ab dem letzten Teilschritt vor dem Sprung wieder ein.
4. **Schrittweite:** die Ereignisse sind feste Schrittgrenzen (Teilschritte wie in § 10.5a); der Durchlauf rechnet mit Ausgabe und
   Inkrementen **je Inkrement** (Verlauf 0,1/0,25) – genau wie heute jeder Durchlauf ab dem zweiten, also wie der Durchlauf, dessen
   Ergebnis heute gilt. Verworfen (gemessen): feine Inkremente um ein Ereignis (Gleitweg ≤ halbe Elementkante: 27–31 Iterationen je
   Inkrement wie grob, nur mehr Inkremente) und ein Inkrement je Schritt in ruhigen Abschnitten (Nutzerprojekt Schritt 1–2 −10 % gegen
   die Referenz, über eine Kante drang das Gegenstück in die Schräge ein).
5. Option „ein Schritt“: Zeiten über die Laststufen auf den einen Schritt umgerechnet.

Paare je Hauptfläche und umgekehrte Paare sind damit von Anfang an definiert. `kontakt_korrektur` (Spaltprüfung) bleibt als Sicherung:
findet sie trotzdem Kraft über einem Spalt, folgt wie bisher ein weiterer Durchlauf. Der Hinweis „Kontakt nach wahrem Abstand … Ereignisse
aus dem Schnellmodus übernommen“ nennt Flächen und Zeiten; `konvergenz["vorlauf"]` enthält Ereignisse und das Protokoll der Übersetzung.

**Mit PV1 behobene Schwächen der Spaltprüfung** (wirken auch ohne Vorlauf; Doku 33 „PV1“ Nr. 8, 11, 14):
* Rollentausch nur für **Hauptflächen des Paars** – für andere Flächen des Hauptbauteils (P18: Seitenfläche des Hakens) gibt es kein Paar
  zum Abschalten; das umgekehrte Paar allein verlangsamte die Rechnung (30–54 statt 2–13 Iterationen je Inkrement).
* `flaeche_aktiv`: ein Ereignis wirkt erst **nach** seinem Zeitpunkt (der Zustand zur Ereigniszeit ist noch mit dem alten Paar gerechnet;
  sonst galt der Kontakt auf der eben abgeschalteten Fläche als Durchdringung).
* `InpSchreiber` schreibt je Teilschritt nur den **Nettowechsel** (ADD und UMKEHREN derselben Fläche zur selben Zeit heben sich auf).
* Kehrt eine Korrektur ein Ereignis derselben Fläche zur selben Zeit um (Abschnappen: wieder einschalten → Kraft über Spalt → wieder
  tauschen), folgt **kein weiterer Durchlauf**; der Hinweis „Kontakt unzuverlässig“ bleibt.

**Vergleichswerte** (`vergleich`, `vergleich_hinweise`): **Betrag der Kontaktkraft** des Paars am Ende jedes Lastschritts – Präzise: Summe
der Kontaktkräfte von CalculiX (einschließlich umgekehrter Paare), Vorlauf: √(Normalkraft² + Reibkraft²) – in
`konvergenz["vergleich_schnell"]`; weicht sie über 5 % des größten Werts um mehr als **15 %** ab, Hinweis „Schnell und Präzise weichen beim
Kontakt ab“. Normal- und Reibkraft getrennt sowie die Kontaktfläche werden nicht verglichen: nach einem Rollentausch zerlegt die Normale des
Paars die Kraft nicht mehr in Druck und Schub (P18 Reibkraft +37 %), das Druckintegral über beide Seiten ist dann unbrauchbar
(Nutzerprojekt 3 592 statt ≈ 3 N), und die Kontaktfläche von CalculiX misst etwas anderes als die tragende Fläche des Vorlaufs (P18 0,046
gegen 0,948 mm²). **Startwerte** (`*INITIAL CONDITIONS, TYPE=DISPLACEMENT`): ccx 2.23 wertet die Karte im
statischen Schritt aus, am Würfel ohne Gewinn (Iterationen 4 / 4, Doku 33 „PV1“ Nr. 6) – nicht eingebaut.

**Gemessen** (Doku 33 „PV1“, `tests/messung_uk1.py`, `tests/messung_pv1.py`, ccx allein):

| Fall | vorher: Durchläufe, ccx (gesamt) | nachher: Durchläufe, ccx + Vorlauf (gesamt) | Messgrößen vorher → nachher |
|---|---|---|---|
| P18 Schnapphaken, 3 Lastschritte, μ 0,2 | 3: 753 / 1 200 / 1 523 s = **3 476 s** (3 495 s) | **1: 1 163 s** + 58 s (**1 232 s, −65 %**) | 6/6 → **6/6**; Schräge W/P +1,39 → +1,39 %, Rastfläche W/P −0,95 → **−1,91 %** (±2 %, knapp), P −1,93 → −1,95 %, eingerastet 0 → 0 |
| P18 Option „ein Schritt“ | 3: 399 / 708 / 1 177 s = **2 284 s** (2 298 s) | **1: 1 069 s** + 57 s (**1 137 s, −51 %**) | 5/6 → 5/6; Rastfläche W/P rot in beiden (+55,2 → −9,4 %; Zwischenstufe aus dem nächsten Inkrement), Schräge +0,36 → 0,00 %, P +0,92 → −2,16 % |
| Projekt des Nutzers (10 Schritte, μ 0, Referenznetz 36 714 FHG) | 4: **2 499 s** | **1: 520 s** (Schnellergebnis vorhanden, sonst + 52 s; **−79 %**) | Lagerkraft Schritte 1, 2, 5–7, 9, 10 wie die Referenz (≤ 0,6 %; Schritt 5 R_x 0,000 statt 0,080 N); Abrollen über die Kante Schritt 3/4: R_x 0,95 / 1,76 statt 0,72 / 1,25 N (R_z +1,1 / +3,6 %), Schritt 8 R_x 0,00 statt −0,50 N; „Kontakt unzuverlässig“ an 27 statt 43 Zeitpunkten, Spalt ≤ 0,053 mm |
| P14 Hertz (kein Kantenereignis) | 1: 135,1 s | 1: 131,6 s, kein Vorlauf | 6/6 → 6/6, alle Werte gleich |
| P16 Überlappstoß, 2 Lastfälle | 143,0 + 82,5 s | 141,3 + 83,5 s, kein Vorlauf | 8/8 → 8/8, alle Werte gleich |
| P20 O-Ring (Wegvorgabe senkrecht) | – | kein Vorlauf (`gleiten_moeglich` nein, ohne ccx geprüft) | Eingabe unverändert, nicht neu gerechnet |

Die Ereignisse des Schnellmodus streuen von Lauf zu Lauf um einen Teilschritt (Nutzerprojekt: einmal wurde der Wechsel an der Schräge als
Pendeln verworfen, Doku 33 „PV1“ Nr. 12); fehlt ein Ereignis oder kommt es zu spät, korrigiert die Spaltprüfung mit einem weiteren
Durchlauf. **Grenzen:** die Übergangsschritte (Rundung rollt über eine Kante) bleiben ungenau wie bisher (§ 10.7); ein Ereignis, das der
Schnellmodus nicht als Kante erkennt (Rundungen über 3 Voxel, flache Knicke), kommt weiter nur über die Spaltprüfung; ohne aktuelles
Schnellergebnis rechnet die Oberfläche keinen Vorlauf.

### 10.13 Kontakt robuster: Paarung beim Vernetzen, Kontakt-/Zielseite, plastischer Werkstoff (EX1)


* **Kontaktpaarung beim Vernetzen bricht nie ab** (`vernetzer.kontakt_kandidaten`): Flächen im Suchabstand; sonst der Reihe
  nach Kontaktorte des Rapid-Vorlaufs (Ort ≤ 2 Voxel bzw. 0,5 % der Diagonale von der Programmfläche), Suchabstand + Weg der
  Wegvorgabe, die nächstliegenden Flächen (≤ 10 % der Diagonale); sonst ohne Kontaktfeinheit. Jede Rückfallstufe meldet
  sich als Hinweis (`netz_info["kontakt_hinweise"]`, im Ergebnis). Die Kontaktsuche der Rechnung (`kontakt.paare`) bleibt
  davon unberührt.
* **Kontakt- und Zielseite einheitlich** (`kontakt.neben_regel`, für Rechnung und Netzsteuerung): Vorgabe des Anwenders;
  sonst ist ein starres Bauteil die Hauptseite (Zielseite), das verformbare die Nebenseite (Kontaktseite); sonst wie bisher
  nach dem Netz (feinere Seite). Die Nebenseite wird nie gröber vernetzt als die
  Gegenseite (`kontakt_groessen`). Liegt die Nebenseite so fest, gibt es keinen Rollentausch (`Paar.tausch_erlaubt`), weder
  aus dem Vorlauf noch aus der Spaltprüfung – sonst würde das steife Teil wieder Nebenseite.
* **Plastischer Werkstoff im Kontakt**: kleine Inkremente wie beim Gummi (`PLASTIK_KONTAKT_INKREMENT` Start 0,02, größtes
  0,05); mit Rapid-Vorlauf 1/Zahl der Rapid-Teilschritte je Lastschritt (0,005 … 0,05), in Teilschritten nach einem
  Kontakt-Ereignis auf dieselbe Weglänge umgerechnet. Grund: mit dem Kontakt-Standard (ein Inkrement je Schritt) halbiert
  CalculiX an einer fließenden Kante zu oft („too many cutbacks“).
* **Plastischer Werkstoff im Kontakt** zusätzlich: weicher Kontakt `ALPHA_K_PLASTIK` = 0,1 (K = 0,1·E/h statt 10·E/h; eine
  fließende Kante verzerrte sonst die Elemente) und CalculiX wie bei jedem Kontakt ganz einkernig (§ 10.7).
  Schnapphaken-Referenz plastisch, große Verformungen, starres Gegenstück: durch in 59 Inkrementen / 47 min. Eindringen
  p·h/(0,1·E) (Kunststoff E 2 200 MPa, p 46 MPa, h 0,38 mm: ≈ 0,08 mm). **Kräfte geprüft (OP2):** zwei Stahlwürfel,
  Weg −0,01 mm – Exact 7 874,9 N gegen Handrechnung (Reihenschaltung mit der Kontaktfeder K·A) 7 875,0 N; gegen starren
  Kontakt (10 500 N) aber −25 %. Bei vorgegebenem Weg werden Kräfte also kleiner; das Ergebnis nennt das als Hinweis am
  Kontaktpaar (`kontakt.paare`), Kraftvorgaben sind nicht betroffen. α selbst unverändert (offen).
* **Ohne Abheben** ist tangential reibungsfrei wie Rapid: Haftsteifigkeit K·10⁻⁹ (`TIED_SCHUB`, CalculiX verlangt eine).
* **Elastische Bettung nur in Flächennormale** (Entscheid 04.11.2026, wie Rapid seit RK1): SPRING1 im örtlichen System
  (`*ORIENTATION`, x = Außennormale), in der Fläche 10⁻⁶ der Bettung (`FEDER_TANGENTIAL`, Stabilisierung); Hinweis im Ergebnis.
* **`*MODEL CHANGE, TYPE=CONTACT PAIR`**: je Paar eine eigene Karte – CalculiX liest unter einer Karte nur die erste Zeile.
* Verworfen (Doku 33 „EX1“ Nr. 9): Knoten zu Fläche (ohne kleine Inkremente kein Kontakt, mit kleinen 50× langsamer),
  Kontaktsteifigkeit /10, Mindestschrittweite 10⁻⁸ allein.

### 10.14 Verbund nur auf gewählten Flächen (KT2)

Bis v5.3.45 vernetzte Exact jeden Verbund gemeinsam (`vernetzer.verbund_fragmentieren`, occ.fragment) – damit waren **alle**
Jetzt: Verbund mit Wahl auf beiden Seiten (`auftrag.verbund_gewaehlt`: `kontaktflaechen_a/b` aus `faces_a/faces_b`) bleibt beim
Vernetzen getrennt; `kontakt.verbund_tie_karten` schreibt je Paar `*SURFACE` (Elementseiten der gewählten Flächen, Nebenseite = die
kleinere Fläche) und `*TIE, POSITION TOLERANCE = Suchabstand, ADJUST=NO` (Knoten nicht verschieben: mit ADJUST=YES verdrehte
CalculiX an der Prüfbaugruppe Elemente, Versatz bis 2 mm) – in der Mechanik und in der Wärmerechnung (ideale Leitung). Verbund ohne
Wahl (auch Wahl nur auf einer Seite) bleibt gemeinsam vernetzt. `flaechen_a/b` (Reibkontakt-Auswertung) bleiben bei Verbund leer.
Gruppenbildung (Starrkörperprüfung, Wärme-Inseln) unverändert über die Art „bonded“. Grenze: `*TIE` neben einem Vorspannschnitt ist in
CalculiX widersprüchlich (PR0) – Schrauben im verbundenen Bereich daher ohne Flächenwahl verbinden.
Prüffall Winkel + Block (`tests/test_kt2.py`): Verbund nur Boden −0,000565 mm (Rapid −0,000571, vorher Exact −0,000514 = Wand mit
verbunden). Prüfbaugruppe-Kopie (Lager Fest): rechnet jetzt in Exact (87 s, max u 0,617 mm, Rapid 0,606 mm) – vorher Abbruch beim gemeinsamen
Vernetzen Grundplatte/Riemenseite.

### 10.15 Kontaktnetz aus Spiel, Krümmung und Flächenbreite; Kontaktkräfte (EX2, v5.3.98)

* **Kontakt-Netzgröße aus der Geometrie** (`netzsteuerung.kontakt_groessen` → `_kontakt_geometrie`, `flaeche_kennwerte`,
  `spiel_aus_geometrie`): je Paar Spiel s (kleinster Abstand > 0 der Kontaktflächen in der CAD-Geometrie, BRepExtrema; Flächen,
  die sich berühren, zählen nicht), kleinster Krümmungsradius r (5×5 Punkte je Fläche) und Breite b = 2·A/Umfang (nur Flächen ab 10 %
  der größten Kontaktfläche der Seite). Nebenseite h ≤ min(√(2·r·s), b/1,5), nie feiner als h_ort/8; die Hauptseite (2·h) hat dann
  den Sehnenfehler h²/(8r) = s/4 ihrer ebenen Teildreiecke. Die Regel greift **nur bei Spiel an gekrümmten Flächen** (Sehnenkriterium
  vorhanden; die Breite allein begrenzt nicht), und **Kantenrundungen zählen nicht** (`rundungsform`: Teilzylinder bzw. Torusstück
  bis 120° Öffnung mit Radius kleiner als die Breite der größten Fläche der Seite) – sonst setzten die Block-Rundungen r 0,2 mm des
  Schnapphakens P18 das Kontaktnetz auf 0,19 mm (72 477 statt 25 860 FHG, Doku 33 „EX2“ Nr. 17). Gilt in jeder Feinheit, nur ohne Größe von Hand. Exact Grob (Doku 33
  „EX2“ Nr. 4–9): Welle/Buchse μ 0,2 2,0505 → 2,011 Nm (Soll 2,0), Spindel Tr 16×4 17 347 → 11 792 N, lange Mutter 25 229 →
  11 860 N (Soll 11 781 N); Kolben und Zahnwelle wie vorher. Rechenzeit Grob dafür bis 4,5-fach (Kolben 27 → 120 s, Spindel
  103 → 229 s), immer noch unter „Mittel“ (Welle/Buchse 520 s).
* **Netz zu grob:** liegt die Größe der Nebenseite mehr als 25 % über dieser Grenze (Größe von Hand, Obergrenze der Freiheitsgrade),
  meldet der Vernetzer „Netz an der Kontaktfläche zu grob für das Spiel …“ mit Abhilfe (`vernetzer.kontakt_zu_grob`).
* **Anfangsdurchdringung:** der Spalt der Ecken-Ebenen (`kontakt.paare`) ist nach unten durch die Tiefe an den Knoten (wahre Fläche,
  `_tiefe`) begrenzt – an gekrümmten Flächen meldete er die Sehne als Übermaß (Welle/Buchse 0,207 mm bei 0,05 mm Spiel).
* **EX3 (24.11.2026, Entscheid) – Kontaktzeile „Normalkraft (Summe) … · resultierende Kontaktkraft …“:** Summe = ∫p dA ·
  F_N / |∫p·n dA| mit F_N = √(|F_CF|² − F_Reib²) bei gerichtetem Druckfeld (Druckbild gibt Verteilung und Richtungen, CalculiX den
  Betrag), ungerichtet (Presssitz) ∫p dA, ebene Seite F·n; Flächen der Nebenseite, deren Druck nur auf mit anderen Kontaktflächen
  geteilten Kanten liegt, zählen nicht (`kontakt.flaechen_mit_druck`, Spindel 14,5 % von ∫p dA auf Gewindespitze/-grund).
  Resultierend = |F_CF|. Verworfen: Knotenkräfte aus Gaußpunktspannungen (Kontaktkräfte je Knoten schräg zur Fläche, Doku 33 „EX3“).
  Der folgende Absatz beschreibt den Stand EX2.
* **Normalkraft der Kontaktzeile (EX2):** ∫p dA aus dem Knotendruck zählt Berührzonen, die schmaler als ein Element sind, mehrfach (Kolben
  ×3,9, Zahnwelle ×14, Zahnradpaar ×10…54 gegen die Kontaktkraft von CalculiX). Ist das Druckfeld gerichtet (|∫p·n dA| ≥ 0,2·∫p dA),
  wird `normal_force` mit |F_CF| / |∫p·n dA| zurückgeführt; angezeigt wird `normal_anzeige` = Betrag der Resultierenden der
  Kontaktkräfte auf die Nebenseite (wie die Lagerkräfte; Presssitz weiter ∫p dA). Zahnradpaar 886,4 … 892,8 N (Soll F_n 886,8 N),
  Spindel 11 792 N (= Axialkraft; die Summe der Beträge F_ax/(cos 15°·cos 5,2°) = 12 247 N gibt CalculiX nicht aus).
* **Kräftebilanz mit Drehmoment:** ein Drehmoment zählt nicht als Kraft; Momentenbilanz um den Ursprung (Drehmomente +
  Flächenschwerpunkt × Kraft gegen Σ M_Lager + c × F_Lager), gleiche Zeile in Rapid, Exact und Bericht („Kräfte: … · Momente: …“).
* **Rückfrage Referenzlauf:** ist „Aus dem Rapid-Ergebnis verfeinern“ aus und kein aktuelles Rapid-Ergebnis da, fragt das Programm
  beim Vernetzen/Rechnen „Referenzlauf (Rapid) zuerst rechnen?“ (Ja empfohlen / Nein / Abbrechen, Dauer aus der Voxelzahl);
  „Nicht mehr fragen“ als Programmeinstellung, im Exact-Einstellungsfenster wieder einschaltbar. Ohne Referenz und mit
  „Kontakt unzuverlässig“ steht ein deutlicher Hinweis an erster Stelle.
  Ritzelfuß unter dem Grundkreis (Eingriffsstörung), F_r hängt am Netz (S0 mit Referenz +11 … +17 %, ohne +46 %, S1 ±2 %); mit gerundeten
  Kopfkanten (0,3 mm) stabil 317 N (+4,6 %) mit und ohne Referenz, M und F_t immer ≤ 0,5 %. Kein Programmfehler.

### 10.16 Gleiten über kleine Rundungen: Kontaktrundung fein, Gleitstreifen, Inkremente (EX6, N198, v5.3.139)

**Geltende Regeln beim Gleiten im Kontakt (Exact, Stand v5.3.139) – Übersicht:**

| Nr | Regel | Wann sie greift | Wert / Ort im Code |
|---|---|---|---|
| 1 | Kontaktgröße der Flächen: Nebenseite h = örtliche Größe/Teiler, Hauptseite 2·h | jeder Kontakt mit Größenfeld | `kontakt_groessen`; Teiler Grob 2 / Mittel 3 / Fein 5, `kontakt_haupt_faktor` 2 |
| 2 | Kantenrundungen zählen nicht für die Kontaktgröße (sonst ganzes Kontaktnetz auf Rundungsfeinheit) | Rundung r < Breite der größten Fläche | `_kontakt_geometrie` „rundungen“ (EX2) |
| 3 | **Kontaktrundung fein:** Außenrundung unter den Kontaktflächen h_r = r/Teiler, Übergang 2,0 | Größenfeld, Außenrundung, h_r feiner als die Kontaktgröße der Seite | `kontakt_rundungen`, Code 13; Teiler Grob 3 / Mittel 4 / Fein 6 |
| 4 | **Gleitstreifen der Gegenseite** 2·h_r: nur wo die Rundung beim Weg der Wegvorgabe entlanggleitet | wie 3, Gegenfläche der Rundung zugewandt | `_gleitstreifen`, `_weg_relativ` |
| 5 | FHG-Obergrenze vergröbert Code 13 erst in der letzten Stufe (mit den Kontaktflächen) | Voranschlag > `fhg_max` | `groessenfeld`, Stufe „Feld ohne Kontakt“ |
| 6 | **Inkremente beim Gleiten:** Weg je Inkrement ≤ 0,6·h_gegen | Teilschritt, in dem eine Kontaktrundung (3) gegen ihre Gegenseite gleitet; mit Rapid-Vorlauf nur im Zeitfenster, in dem der Kontaktort an der Rundung liegt | `inp_schreiben._rundung_inkrement`, `RUNDUNG_GLEITANTEIL`, `_rundung_fenster` |
| 7 | Felder je Inkrement von Anfang an (Spaltprüfung je Inkrement schon im 1. Durchlauf) | Rapid-Vorlauf oder Kontaktrundung (3) | `rechnung` (`ausgabe.inkremente = "alle"`) |
| 8 | **Rollentausch aus dem Vorlauf** („Kante erreicht“: Kontaktort ≤ k Voxel vor der Kante) | Rapid-Vorlauf mit großem Gleiten | `vorlauf.KANTE_VOXEL` 2; mit Kontaktrundung (3) `KANTE_VOXEL_RUNDUNG` 1 |
| 9 | Kontakt nach wahrem Abstand: Spaltprüfung nach jedem Durchlauf, Ereignis (Rollentausch/Abschalten/Einschalten) am letzten Zeitpunkt ohne Verstoß, höchstens 4 Durchläufe | Kontakt mit Gleiten | `rechnung.kontakt_korrektur`, `KT.naechstes_ereignis`, `KONTAKT_DURCHLAEUFE` 4 |
| 10 | Hinweis „Kontakt unzuverlässig“: nach einem Rollentausch Druck über einem Spalt (nicht korrigiert) | Ergebnis | `rechnung` (`spalt_umgekehrt`), Kennzeichnung der Stellungen (N185) |

**Nicht gelöst (Folgepaket, Doku 42):** Gleiten über das Ende einer Fläche OHNE Rundung (gedachte Verlängerung der Fläche:
Prüfmodell test_ex5 K 1 591 N statt 0); Druck über Spalt nach einem Rollentausch wird nur gemeldet (Regel 10), nicht behoben.

* **Befund:** Schnapphaken (Stahlblock mit Kantenrundung r 0,2 mm gleitet über die Schräge des PA6-Hakens): die Rundung war mit
  ≈ 1 Element (Kante 0,20 mm) facettiert, der Kontakt folgte der Facettennormale (Reibverhältnis bis 0,73 statt µ 0,2), und der
  Haken war an der Kontaktstelle Hauptseite mit 0,84 mm – Von-Mises dort 1,2 MPa, das Maximum lag daneben. Gröberes Mitteln der
  Kontaktgröße (`kontakt_h` 0,15, Haupt-Faktor 1) half kaum und kostete × 20 Zeit; eine Flächenvorgabe auf die Rundung VOR
  `kontakt_groessen` senkte über den Median die ganze Kontaktgröße und vergröberte das Netz × 8 (Doku 33 „EX6“ Nr. 9–18).
* **Netz (`netzsteuerung.kontakt_rundungen`, Code 13 „Kontaktrundung“, NACH `kontakt_groessen`):** je Paar die Außenrundungen
  unter den zugewandten Kontaktflächen (`_kontakt_geometrie` „rundungen“: Teilzylinder/Torus ≤ 120°, Radius kleiner als die Breite der
  größten Fläche; `_rundung_aussen`: Krümmungsmittelpunkt im Material) bekommen h_r = r/`kontakt_rundung_teiler` (Feinheit Grob 3,
  Mittel 4, Fein 6; nur wenn feiner als die Kontaktgröße der Seite), Übergang 2,0 (`RUNDUNG_WACHSTUM`, Kegel
  nur 3 Gitterschritte, weiter außen `uebergang`). Die der Rundung
  zugewandten Kontaktflächen der Gegenseite (n₁·n₂ < −0,3 im Suchabstand) bekommen 2·h_r (Grob r/3 statt r/2: mit r/2 trug die
  Nasenkante nach dem Rollentausch Druck über 0,16 mm Spalt), aber nur im **Gleitstreifen**
  (`_gleitstreifen`): entlang des relativen Wegs aus den Wegvorgaben (`_weg_relativ`) von der Rundung bis Rundung + Weg, quer
  innerhalb der Rundungslänge, in der dritten Richtung (Ausbiegen des Gegenstücks) im Suchabstand, und die Rundung liegt irgendwo
  auf dem Weg vor der Fläche. Die Stufe „Feld ohne Kontakt“ der FHG-Obergrenze vergröbert Code 13 nicht. Die Kontaktgröße der
  übrigen Fläche bleibt unverändert (Schnapphaken 0,42/0,84 mm).
* **Inkremente (`inp_schreiben._rundung_inkrement`, `RUNDUNG_GLEITANTEIL` 0,6):** in Teilschritten, in denen eine solche Rundung
  gegenüber ihrer Gegenseite gleitet, höchstens 0,6·h_gegen Weg je Inkrement (Start = größtes Inkrement; gilt für die Standards
  `KONTAKT_INKREMENT` und – mit Zwischenschritten/Stellungen – `NL_INKREMENT_VERLAUF`; eigene Inkremente, Gummi, Plastik, Vorschritt
  bleiben). Schnapphaken Mittel 0,06 mm (Anteil 0,04 des 3-mm-Wegs). Ohne Rapid-Vorlauf gilt dasselbe (die Regel braucht nur Netz und
  Wegvorgabe); kleine Inkremente nur in Rapid-Gleitphasen brachten am Schnapphaken nichts (die Kontaktstelle wandert über die ganze
  Schräge, Doku 33 „EX6“ Nr. 15).
* **Felder je Inkrement von Anfang an** (`rechnung`): mit feiner Kontaktrundung prüft die Spaltprüfung schon im ersten Durchlauf
  je Inkrement (ohne Vorlauf sonst ein Durchlauf nur zur Feststellung). Mit Rapid-Vorlauf gelten die kleinen Inkremente nur in den
  Zeitfenstern, in denen der Kontaktort an der Rundung liegt (`InpSchreiber._rundung_fenster`; Schnapphaken ab 0,07 bis zum Ende).
* **Rollentausch aus dem Vorlauf später** (`vorlauf.KANTE_VOXEL_RUNDUNG` 1,0 statt `KANTE_VOXEL` 2,0, nur mit feiner
  Kontaktrundung): „Kante erreicht“ zwei Voxel vorher war für das feine Netz zu früh – Kraftspitze direkt nach dem Tausch (Lager Fx
  14,9 statt ≈ 3 N bei Zeit 0,54, Spannungsband durch den ganzen Haken). Am groben Suite-Netz P18 hätte 1 Voxel die Rechnung
  3,7-mal verlängert, dort bleibt 2.
* **Ergebnis Beispiel Schnapphaken (Programm, ohne Werte von Hand):** Mittel 2 h 04 min (131 670 FHG, 3 Durchläufe, parallel zu
  einer zweiten Rechnung), Grob ≈ 1 h 20 min parallel (83 829 FHG); beide ohne Kraftspitze, Spannung in allen Stellungen an der
  Kontaktstelle (Doku 33 „EX6“ Nr. 31–34).
* **Messung (Doku 33 „EX6“ Nr. 19–21):** V9 (ohne Rapid, gleiche Netz- und Schrittregel von Hand) Reibverhältnis 0,200–0,202,
  Haken-VM an der Kontaktstelle Stellung 4–8/Ende 3,8 / 6,3 / 9,9 / 18,1 / 10,3 / 42,3 MPa (vorher bis 1,2 … 15,9), Zeit 5,3 h bei
  102 360 FHG (Standard 262 s). Netz P18 (test_nz1, Entscheid „Grob etwas aufweichen“): Grob 1/3 / Mittel
  59 292 / 64 206 / 167 097 FHG (vorher 17 928 / 25 860 / 41 571).
* **Prüfung:** `tests/test_ex6.py` R (Beispiel neu gerechnet) / RB (gespeichertes Beispiel): Rundungskante ≤ 0,075 mm,
  Reibverhältnis µ ± 0,03, Haken-VM an der Kontaktstelle ≥ 6 MPa bei Zeit 0,5 und ≥ 30 MPa am Ende.

### 10.7 Grenzen (PR6)

* **Kante auf Fläche (PK1, § 10.5a):** gelöst durch Kontakt nach wahrem Abstand (Rollentausch an der Kante); ungenau bleiben die **Übergänge** im Kraft-Weg-Verlauf – solange die Rundung der Gegenseite über die Kante rollt (Schnapphaken s 1,44 … 2,45: W/P 0,70–0,74 statt ≈ 0,25) und beim Abschnappen (frei erst bei s 5,31 statt 4,4–4,6); die Spaltprüfung der umgekehrten Paare meldet dort. Jede Korrektur kostet einen weiteren Durchlauf (Schnapphaken 3 statt 1; mit Voxel-Vorlauf aus dem Schnellmodus 1, § 10.12).
* (PR6, vor PK1) **Kante auf Fläche, deren Seite wechselt** (Schnapphaken): Nebenseite ist eine Seite für das ganze Paar. Sitzt erst
  die Rundung des Gegenstücks auf der Schräge des Hakens und danach die Nasenkante auf der Unterseite des Gegenstücks,
  stimmt nur eine Phase (Nebenseite Gegenstück: Schräge W/P +1,4 %, Rastfläche W/P ≈ 1 statt μ; Nebenseite Haken
  umgekehrt). Zweiseitiger Kontakt (beide Seiten einmal Nebenseite) half nicht (Schräge +111 %) und brauchte die
  vierfache Zeit – verworfen. Abhilfe offen (Mortar-Kontakt, Kontaktpaare je Flächenpaar).
* **Kontakt ist teuer:** CalculiX läuft mit Kontakt **immer ganz einkernig** – Steifigkeit, Ergebnisse und seit EX1 auch der
  Gleichungslöser (mehrkernig Absturz; der Löser allein stürzte beim plastischen Schnapphaken bei 40,7 % ohne Meldung ab, § 10.13);
  Schnapphaken mit Kraft-Weg je Inkrement und Rollentausch 67 min (drei Durchläufe), Überlappstoß seit PK6 ca. 2,5 min je Lastfall
  (§ 10.8), seit UK2 der zweite Lastfall ab dem gemeinsamen Schritt 1,4 min (§ 10.9). Mehrkernig mit Kontakt: nicht möglich
  (Fehler in CalculiX; Entscheid des Nutzers 31.10.2026, nicht erneut prüfen). **Stand bis CX1** – seit CX1 (§ 1.7) PaStiX, Gleichungslöser mehrkernig auch mit Kontakt.
* Spitzendruck an Kanten und auf Linienkontakten hängt vom Netz ab; p_max ist über eine Elementlage geglättet.
* Großes Gleiten: Kontaktflächen für das Netz findet der Vernetzer seit EX1 auch bei kleinem Suchabstand (Rapid-Kontaktorte,
  Suchabstand + Weg, nächstliegende Flächen, § 10.13); die Kontaktsuche der Rechnung braucht weiter Suchabstand ≥ Gleitweg
  bzw. den Voxel-Vorlauf (§ 10.12).
* „Ohne Abheben“: Schubsteifigkeit seit EX1 K·10⁻⁹ (CalculiX verlangt eine Haftsteifigkeit) – Gleitversuch Block auf Block
  0,1 mm: Schub 0,004 N statt 44 N, reibungsfrei wie Rapid (§ 10.13).
* Übermaß/Anfangsdurchdringung baut CalculiX linear über den ersten Schritt ab (Metall: Presssitz 7/7, mit den
  Standard-Inkrementen in ein bis zwei Inkrementen); weiche Teile (O-Ring aus Gummi): § 10.5b, Fall P20.
* Selbstkontakt (ein Bauteil mit sich selbst) wird abgewiesen.
* **Option „alle Inkremente“ mit gleitendem Kontakt (KR4, v5.3.96):** CalculiX paart den Kontakt je Inkrement in der verformten Lage,
  die Bauteile rechnen linear – Spindel A −6,3 %, B M/F +10,8 % (Doku 33 GW2 Teil 14). Automatisch „große Verformungen“ (wie bei den
  Zwischenschritten) wurde gemessen und **verworfen**: Spindel A 3 298 s statt 212 s und 1 781 N statt 11 781 N (Rechnung im
  Gewindekontakt festgefahren; auch mit festen Viertelschritten). Jetzt **Hinweis im Ergebnis** mit Abhilfe „Zwischenschritte
  mitrechnen“ (`rechnung.rechne`); Endwert mit „Schrittende“ unberührt. Ohne Kontakt (P5/P6) unverändert.
* **Enges Spiel an gekrümmten Kontaktflächen (KR4, offen):** Welle r 10 in Buchse mit 0,05 mm Spiel, Feinheit Grob: der Sehnenfehler
  des Netzes (h²/8r ≈ 0,26 mm) ist größer als das Spiel → Meldung „Anfangsdurchdringung 0,207 mm (Übermaß)“, die Teile verspannen
  (Normalkraft-Betragssumme 13 259 N statt ≈ 1 000 N), Reibmoment 2,05 statt 2,0 Nm (+2,5 %). Mit „Mittel“ 2,007 Nm (Durchdringung
  0,051 mm), aber 520 statt 37 s. Faustregel: Kontaktnetz h ≤ √(8·r·Spiel) auf BEIDEN Seiten (Doku 33 „KR4“ Nr. 12–13).

## 11. Ergebnisse im Präzisionsmodus (PR8)

Code: `src/fenster/praezise_ergebnis.py` (`PraeziseErgebnisMixin`, in `MainWindow` eingemischt), reine Funktionen in
`src/postprocessing/praezise_auswertung.py` (ohne Qt: Kanäle, Kurven, Vergleich, Berichtsdaten, VTU, Speichern/Laden),
Kraft-Weg-Fenster `src/ui/praezise_ergebnis_fenster.py`, Vergleichsfenster `compare_window.SchnellPraeziseVergleich`,
Berichtsabschnitt `bericht.praezise_bloecke` / `erstelle_praezise`. `src/praezise/` ist unverändert; gelesen werden nur
`PraeziseErgebnis`, `LastfallErgebnis` (`schritte`, `inkremente`, `verlauf`, `konvergenz`) und die Programmgrößen je Schritt.

### 11.1 Lastfall und Schritt („Schritt k von N“)

Im Modus Präzise füllen sich dieselben Auswahlfelder wie im Schnellmodus (Reiter 6, „Lastfall“ und „Schritt“): der Lastfall
des Präzise-Ergebnisses, darunter „Schritt k von N“ (nur bei mehr als einem Schritt). Standard ist der letzte Schritt. Der
Wechsel baut die Ergebnisfläche aus dem Tet10-Ergebnis des gewählten Schritts neu (Farbe, Verformung, Min/Max, Reaktionen im
Baum, Kontakt- und Schraubenzeilen, Ampel). Beim Lastfallwechsel bleibt die Schrittnummer, soweit der Lastfall sie hat.
Schnittstelle: `zeige_praezise_schritt(s, lastfall=None)`. Zurück im Schnellmodus stellt `_praezise_auswahl_zuruecksetzen` die
Felder und die Baumzeilen des Schnellergebnisses wieder her.

**Schritte abspielen** (Knopf „▶ Schritte abspielen“ unter der Schrittwahl, auch im Schnellmodus): ein Zeitgeber (0,9 s) geht
Schritt 1 → N und hält am letzten. (Die vorhandene Animation der Verformung läuft getrennt davon über den Faktor.)

**Zwischenschritte als Stellungen (XS1, N96, Anwender):** Exact zeigt – auch bei **einem** Lastschritt – die
Zwischenstände der Rechnung über denselben Regler „Stellung“ und dasselbe Abspielfenster wie Rapid (ST1, Doku 13). Grundlage:
* **Rechnung** (`Ausgabe.stellungen`, Standard an): bei nichtlinearer Rechnung schreibt CalculiX die Felder **jedes**
  konvergierten Inkrements (`*NODE/EL/CONTACT FILE, FREQUENCY=1`, `*CONTACT PRINT` ebenso), die **Schrittweite bleibt** wie ohne
  Zwischenschritte (sie hängt nur an „Zwischenergebnisse: alle Inkremente“, `ausgabe.inkremente`, das feiner rechnet, 2,3×).
  Gelesen werden die Schrittenden und höchstens `rechnung.STELLUNGEN_MAX` = 60 Inkremente dazwischen, gleichmäßig über die Zeit
  (`_stellungen_waehlen`, `_stellungen_auswahl`), schlank: nur Verschiebung, Von-Mises, Dehnung Von-Mises, PEEQ und die
  Kontaktgrößen (`STELLUNG_FELDER`, float32) plus Kontaktsummen und Lagerkräfte. Alle Prüfungen (Spaltprüfung, Übermaß,
  Hilfsfedern, Kontaktkorrektur PK1, Plastizitätsprüfung) sehen weiter nur die Schrittenden – Schrittergebnis und Hinweise sind
  dieselben wie ohne Zwischenschritte. Die Inkremente stehen in `LastfallErgebnis.inkremente` (Kennung `stellung`) und werden mit
  dem Ergebnis gespeichert.
* **Anzeige** (`stellungen.exact_stellungen`, `PraeziseErgebnisMixin._praezise_wg_voll`): die Inkremente bilden eine Struktur wie
  die Stellungen eines Rapid-Ergebnisses (`exact_inkr` = Index des Inkrements, Normal-/Reibkraft aus `contact_summary`).
  `ErgebnisAnsichtMixin._wg_erfassen` baut je Stellung einmal die Ergebnisfläche mit den Feldern des Inkrements
  (`PraeziseErgebnis.gitter(…, inkrement=i)`); Farben sind **gerechnet** (Beschriftung „gerechnet (Exact, Zwischenschritt der
  Rechnung)“). Größen, die eine schlanke Stellung nicht trägt, zeigt der Regler ohne „Zwischenbilder“ nur an den Lastschritten.
  **SI1 (v5.3.84, Entscheid):** `STELLUNG_FELDER` enthält jetzt auch alle Spannungs-, Dehnungs- und plastischen
  Dehnungskomponenten samt Hauptwerten, GDH und Worst Principal (P18, 6 580 Knoten: +19 MB für 60 Zwischenschritte; beim Speichern
  fallen die ableitbaren wie am Schrittende weg) – damit sind in jedem Zwischenschritt alle Größen gerechnet, auch an der
  Schnittfläche (Innenwerte am Tet10-Netz, Doku 13 „Schnitt … beim Abspielen“). Ältere Ergebnisse ohne diese Felder zeigen sie
  in Zwischenschritten interpoliert und gekennzeichnet. Die U106-Einträge „Inkrement k.j“ in der Schrittwahl entfallen dann (der Regler ersetzt sie); mit
  „alle Inkremente“ bleiben sie.
* **Teilergebnis bei Abbruch (XS1-Zusatz, Anwender):** bricht die Rechnung ab – keine Konvergenz oder Abbruch durch den
  Anwender –, bietet das Programm IMMER (keine Schwelle) das bis dahin Gerechnete an: „Bisherige Zwischenschritte anzeigen?“
  mit Anteil der Last und Zahl der Zwischenschritte. Endet die Rechnung im ersten Lastschritt, ist der zuletzt konvergierte
  Stand das Teil-Ende (vollständige Felder) und die Inkremente davor die Stellungen; Hinweis „Teilergebnis bis p % von
  Lastschritt k …“ (`rechnung._lastfall_lauf`, Fehlerpfad). Vorher gab es dort kein Teilergebnis (es fehlte ein fertiger
  Lastschritt), und ein Abbruch durch den Anwender verwarf immer alles. Ohne konvergierten Zwischenschritt kommt keine Frage.
* Die frühere Meldung „Option ‚ein Schritt‘ nicht angewendet: es gibt nur einen Lastschritt …“ entfällt (bei einem Lastschritt
  gibt es nichts zusammenzufassen); bei mehreren Lastschritten steht der Grund ausgeschrieben (§ 7.8).

### 11.2 Ergebnisgrößen

| Größe (Ergebnisliste) | Quelle | Bemerkung |
|---|---|---|
| Dehnung plastisch äquivalent (%), Dehnung plastisch XX…XZ (%) | `PE`, Tensor aus SDV (PR4) | nur bei plastischem Werkstoff |
| Auslastung plastische Dehnung (%) | `nodal_peeq_auslastung` (PR4) | PEEQ / ε_pl,B aus der Bruchdehnung des Werkstoffs; fehlt sie, gibt es das Feld nicht |
| Kontaktdruck (MPa), Kontakt-Reibspannung (MPa) | `CONTACT` (PR6) | Knoten der Nebenseite |
| Kontaktspalt (mm) | wahrer Abstand (XS1, `kontakt.spalt_flaechen`), nicht COPEN | Außenknoten des Nebenbauteils mit gegenüberliegender Gegenfläche (§ 11.9) |
| Kontakt-Schlupf (mm) | `nodal_contact_slip` = \|CSLIP\| (PR6) | neu in der Liste |
| Kontaktstatus | `nodal_contact_status` (PR6: 0 offen, 1 haftet, 2 gleitet, 3 geschlossen) | Name und drei Farben wie im Schnellmodus; „3 geschlossen (reibungsfrei)“ erscheint als „1 geschlossen / haftet“ (gleiche Legende) |
| Reaktionskräfte je Lager | `support_reactions` | Baum „Lagerreaktionen“ des gewählten Schritts (wie Schnell) |
| Konvergenz, Rechenzeit, Netz | `konvergenz`, `zeit_s`, `ram_mb` | Baum „Präzisionsrechnung“ |
| Kontakt (Präzise) | `contact_summary` des Schritts | je Paar Normalkraft, Reibkraft, p_max, Knoten geschlossen/haftend/gleitend |
| Schraubenkräfte (Präzise) | `bolt_forces` | Zug positiv |
| Plastizität (Präzise) | PEEQ, Auslastung | größter Wert des Schritts |
| Schnittkräfte (Schnittansicht, Baum „Schnittkräfte (sichtbarer Teil)“) | Spannungsintegral | siehe unten |

**Schnittkräfte:** `praezise_auswertung.schnittkraefte(erg, Normale, Punkt, lastfall, schritt)` schneidet das Tet10-Netz mit der
Ebene der Schnittansicht (VTK zerlegt die quadratischen Elemente), integriert σ·n mit den Spannungstensoren an den Kantenmitten der
Schnittdreiecke (Gewicht Fläche/3, dasselbe Verfahren wie im Schnellmodus, Doku 14) und gibt Normalkraft, Querkraft, Biege- und
Torsionsmoment um den Schwerpunkt sowie F und M mit denselben Vorzeichen wie dort zurück (F wirkt vom weggeschnittenen auf den
sichtbaren Teil, N > 0 Zug). CalculiX liefert keine inneren Knotenkräfte, ein Gleichgewichtsnachweis wie im Schnellmodus (Σ K·u hinter
der Ebene) entfällt. **Bei großen Verformungen (NLGEOM) sind die Spannungen wahre Spannungen und die Ebene schneidet das verformte
Netz** (P5: Schnitt durch das verformte Netz N = 34 994,18 N gegen Lagerkraft 34 994,52 N, 1·10⁻⁵; durch das unverformte 36 718 N =
+4,9 %). Die Schnittkräfte folgen dem gewählten Schritt (P5 Schritt 1: 28 806,8 gegen Kraft 28 807,15 N).

Verdrehung, Sicherheit/Auslastung und Unsicherheit zeigt Präzise seit UA3 (§ 11.10); die Ampel der Streckgrenze
liest den **gewählten Schritt**.

### 11.3 Kraft-Weg-Diagramm

Knopf „Kraft-Weg“ (Reiter 6, Gruppe „Präzise-Ergebnis“, nur im Modus Präzise) öffnet `KraftWegFenster`. `praezise_auswertung.
kanaele(erg, lastfall)` liefert alle auftragbaren Größen als Kanäle über der Lastschritt-Zeit t (Schritt k endet bei t = k):

| Kanal | Inhalt |
|---|---|
| Lastschritt-Zeit | t (0 … Zahl der Schritte) |
| Weg X/Y/Z bei <Last oder Vorgabe> (mm), Weg Betrag | Verschiebung des Messknotens (Flächenknoten nächst dem Flächenschwerpunkt, PR4); die Komponente mit der größten Spannweite |
| Kraft … bei <Last oder Vorgabe> (N) | bei vorgegebener Verschiebung die Summe der Reaktionen der Fläche, bei einer Kraft Wert × Lastfaktor (CalculiX rampt linear im Schritt); sonst der Lastfaktor |
| Reaktion <Lager> … (N) | Summe der Reaktionskraft je Lager (Hauptkomponente) |
| Kontaktkraft / Reibkraft Paar i (N), Schraubenkraft j (N) | an den Schrittenden bzw. an jedem Inkrement |

`kurve(kanaele, x, y)` paart zwei Kanäle: der mit weniger Punkten gibt die Zeitpunkte vor, der andere wird linear gelesen
(z. B. Kontaktkraft nur an den Schrittenden über dem Weg der Inkremente). Der Ursprung (0, 0) ist ergänzt. Das Fenster hat
Auswahl für Lastfall, x und y; „Kurve hinzufügen“ beginnt eine weitere Kurve (die vorige bleibt, die neue folgt den
Auswahlfeldern), „Zurücksetzen“, **CSV** (`kurven_csv`: Semikolon, UTF-8 mit BOM, Spaltenköpfe mit Einheit im gewählten
System, kürzere Kurven leer aufgefüllt) und Bild (Rechtsklick im Diagramm: Zwischenablage, CSV der Kurven).

**Zwischenergebnisse (Einstellung „Zwischenergebnisse“ im Dialog Einstellungen, Schlüssel `inkremente` unter `"praezise"`):** Die
Kurve hat so viele Punkte wie CalculiX Ausgabepunkte schreibt. `*NODE PRINT` folgt in CalculiX der Ausgabehäufigkeit der
Felder: bei „nur Schrittenden“ (**Standard**, schnell) ein Punkt je Lastschritt, bei „alle Inkremente“ einer je Inkrement. Mit
„alle“ rechnet CalculiX mit den feineren Inkrementen 0,1/0,25 (`auftrag.NL_INKREMENT_VERLAUF`) statt 0,5/1 – **gemessen
(3 Threads, ccx-Zeit): P5 1,21 → 2,88 s (Inkremente 6 → 18, Iterationen 15 → 38), P6 8,3 → 18,7 s (4 → 12 Inkremente, 12 → 27
Iterationen), also 2,3-fache Rechenzeit.** Deshalb ist „alle“ nicht Voreinstellung; das Kraft-Weg-Fenster zeigt bei groben
Kurven (höchstens ein Punkt je Lastschritt) den Hinweis und den Knopf „Feinere Kurve rechnen …“, der die Einstellung auf „alle“
setzt und nach Rückfrage neu rechnet. Speicher mit „alle“ ≈ 120 Byte je Freiheitsgrad und Inkrement (12 MB je Inkrement bei
100 000 FHG; im gespeicherten Ergebnis komprimiert P5 mit 18 Inkrementen 1,65 MB).

### 11.4 Vergleich Schnell ↔ Präzise

Knopf „Schnell ↔ Präzise“ (gleiche Gruppe) öffnet `SchnellPraeziseVergleich`; er braucht ein aktuelles Schnellergebnis und das
Präzise-Ergebnis desselben Modells (sonst Meldung mit Abhilfe). `praezise_auswertung.Gegenueberstellung`:

* **Punkte:** die Randknoten des Tet10-Netzes (Ecken und Kantenmitten aller Programmflächen, Modellsystem, unverformt).
* **Präzise-Wert** = Knotenwert. **Schnellwert** = mit 1/Abstand gewichteter Mittelwert der drei nächsten Punkte der
  Schnell-Ergebnisfläche auf der CAD-Oberfläche (Doku 13; sie ist an Spannungsgradienten bis auf eine halbe Voxelkante
  verfeinert). Der größte Abstand steht im Fenster (Lochplatte: 0,77 mm bei Voxelkante 1,67 mm).
* **Größen:** Von-Mises, Verschiebung, Hauptspannung S1/S3, Worst Principal, Dehnung Von-Mises, Spannungskomponenten – die
  in beiden Ergebnissen vorkommen.
* **Darstellung:** Schnell, Präzise (gemeinsame Skala) oder **Differenz Präzise − Schnell** (Skala symmetrisch um 0, kühl =
  Präzise kleiner) auf der Oberfläche des Präzise-Netzes.
* **Tabelle der Abweichungen an den Spitzen:** größter und kleinster Wert beider Felder sowie die fünf größten Abweichungen
  (Ort, Schnell, Präzise, Differenz, relativ). Die Spitzen liegen mindestens 3 % der Modelldiagonale auseinander (sonst
  zählte eine Spitze fünfmal). **Prozentangaben beziehen sich auf den größten Betrag des Präzise-Felds** (nicht auf den lokalen
  Wert – dort ist die Prozentzahl bei kleinen Werten sinnlos). Klick auf eine Zeile setzt die Sonde auf diese Stelle.
* **Sonde und Pfad:** Werte beider Rechnungen an einem Punkt (Modellkoordinaten) und entlang einer Strecke durch das Bauteil
  (Schnell: trilineare Voxel-Ansatzfunktionen, Präzise: quadratische Tet10-Formfunktionen mit `Tet10Sonde`); beide Kurven im
  Pfaddiagramm (`path_chart`), außerhalb des Materials Lücke. Das vorgeschlagene Pfadende ist der entfernteste Randknoten, dessen
  Strecke zum Punkt ganz im Material liegt.
* CSV der Tabelle.

### 11.5 Rechenbericht (D2)

* **Modus Präzise:** „Bericht (PDF)“ erzeugt `bericht.erstelle_praezise`: Kopf, Abschnitt „Präzisionsrechnung“ mit Bildern. Der
  Knopf „Bericht anpassen“ führt im Modus Präzise zum selben Bericht (die Auswahl der Größen betrifft den Schnellbericht).
* **Modus Schnell mit gültigem Präzise-Ergebnis:** der Schnellbericht bekommt den Abschnitt „6 Präzisionsrechnung“; der Anhang
  „Formeln“ wird dann „7“. Ohne Präzise-Ergebnis ist der Bericht unverändert (Anhang 6).
* **Inhalt** (`praezise_auswertung.bericht_daten` → `bericht.praezise_bloecke`): *N.1 Netz* (Elemente, Knoten, FHG, Kantenlängen,
  Jacobi-Determinante, Seitenverhältnis, ungültige Elemente, Obergrenze), *N.2 Werkstoffgesetze* (Verhalten linear / elastisch-
  plastisch / hyperelastisch, E, ν, Re, Rm, Kennlinie als Tabelle und Diagramm, Hyperelastik-Parameter, Datensätze je
  Temperatur), *N.3 Lastschritte und Konvergenz* (Schrittparameter, Inkremente, Newton-Iterationen, Wiederholungen,
  Rechenzeit und Speicher), *N.4 Ergebnisse je Lastschritt* (u_max, σ_vM,max, ε_pl,max, Auslastung ε_pl, Reaktion; Bild der
  Von-Mises-Spannung auf der verformten Oberfläche, Kraft-Weg-Diagramm, Lagerreaktionen), *N.5 Kontakt und Schrauben*
  (Normal-/Reibkraft, p_max, Knoten geschlossen/haftend/gleitend je Paar; Schraubenkräfte je Schritt), *N.6 Vergleich mit der
  Schnellrechnung* (Tabelle der Spitzen für Von-Mises und Verschiebung, Differenzbild), *Hinweise der Rechnung*, *Grenzen*.
* Bilder entstehen in einer eigenen Offscreen-Ansicht (`praezise_bilder`), das Hauptfenster bleibt unverändert. Ein
  **veraltetes** Präzise-Ergebnis wird nicht berichtet (wie beim Schnellergebnis).

### 11.6 Speichern, Laden, Export

* **Speichern:** „Projekt speichern“ legt das Präzise-Ergebnis in `<Projekt>/<Name>_praezise/` neben die Projektdatei
  (`praezise_auswertung.speichern`): `ergebnis.json` (Auftrag, Zeiten, Hinweise, Verlauf, Konvergenz, Nicht-Zahlenfelder,
  Prüfsumme des Modells, Formatnummer), `netz.npz`, `felder_lf<k>_s<j>.npz` je Lastfall und Schritt (bei „alle Inkremente“
  zusätzlich `…_i<j>`). Zahlenfelder als float32 in `np.savez_compressed` (relativer Fehler 6·10⁻⁸). P5 (1 543 Knoten, 18
  Inkremente, 3 Schritte): 1,65 MB. Ohne Ergebnis wird ein altes Ergebnis desselben Projekts entfernt.
  **Kleiner (OP2):** ableitbare Spalten (Von-Mises, Hauptwerte, GDH, Dehnungs-Hauptwerte) werden nicht gespeichert
  (`_ohne_abgeleitete`, Eintrag `abgeleitet`) und beim Laden aus den Tensoren mit ν je Knoten neu gebildet
  (`_abgeleitete_bilden` über `frd_lesen.programm_felder`); ein Inkrement, das einem Schrittende gleicht, verweist auf dessen
  Datei. P18 vorher ≈ 40 MB (36 Ausgabezeitpunkte, der Kontakt-Vorlauf schaltet „alle Inkremente“ ein). Alte Dateien (ohne
  `abgeleitet`) laden unverändert.
* **Laden:** nach dem Projekt wird das Ergebnis wieder eingesetzt (`_praezise_ergebnis_nachladen`); Prüfsumme ungleich der des
  geladenen Modells → „veraltet“ (gelbes Band). Alte Projekte haben keinen Ordner und laden wie bisher; ein neueres Format wird
  mit Text abgelehnt, ein unlesbares Ergebnis ignoriert (Meldung), das Projekt lädt trotzdem. Die Einstellungen stehen wie in
  PR7 unter `"praezise"` in der Projektdatei (neu: `inkremente`).
* **Variante speichern im Modus Exact (OP2):** Knopf „Variante speichern“ (bzw. Speichern → „Beides“) ist in Exact frei,
  sobald ein Exact-Ergebnis vorliegt (`_praezise_variante_speichern`). Die Variante unter `<Projekt>/varianten/<id>/` enthält
  `aufbau.json` + Modell wie jede Variante, die **Ergebnisfläche** des angezeigten Lastfalls/Schritts mit allen
  Anzeigefeldern im Format 1 (`ResultStore.add(surf, …)`, Metadaten `"modus": "praezise"`, Lastfall, Schritt) für
  „Ergebnisse vergleichen“ und das **vollständige Exact-Ergebnis** in `aufbau_praezise/` (wie oben). „Als Projekt öffnen“
  setzt beim Laden der `aufbau.json` das Exact-Ergebnis wieder ein (dieselbe Nachlade-Regel, Prüfsumme). Nachweis:
  Ablauftest c8 (Variante abgelegt, Fläche lesbar, geöffnete Variante liefert Schritt 2 gleich ±1·10⁻⁶).
* **VTU** (Knopf „Ergebnis (VTU)“ im Modus Präzise): das Tet10-Netz als `QUADRATIC_TETRA` mit allen Knotenfeldern des
  gewählten Schritts (P5: 35 Felder, `Bauteil-ID` als Zellfeld), Koordinaten im Modellsystem. **CSV**: alle Knoten mit allen
  Feldern (`export.export_csv`). Beide in mm, N, MPa wie der Schnellexport.

### 11.7 Tests (`tests/test_praezise_ergebnis.py`, `--ohne-ccx`, `--mit-kontakt`)

Abschnitt 1 synthetisch (Spitzenwahl mit Mindestabstand, Bezug der Prozentangaben, NaN, Kurvenpaarung, CSV); 2 P5 mit ccx
(Kanäle, Kraft-Weg im Ursprung und bei 5 mm, Gleichgewicht Reaktion = −Last ≤ 0,1 %, Speichern/Laden, Formatprüfung, VTU);
3 P15 (Schraubenkraft); 2 und 4 enthalten die Schnittkräfte (Normalkraft = Lagerkraft, Schritt 1, Ebene außerhalb, Klick auf die Schnittansicht); 4 Oberfläche mit P5 (Schritte, Player, plastische Dehnung, Baum, Kraft-Weg-Fenster, Export, Projekt
speichern und laden, Bericht Präzise, veraltet); 5 Lochplatte Schnell + Präzise (Vergleichsfenster, Sonde, Pfad, Bericht mit
Abschnitt und ohne), dazu die Prüfung der Standardeinstellung „nur Schrittenden“ und des Knopfs „Feinere Kurve rechnen“; 6 mit
**in das P5-Ergebnis eingesetzten** Kontakt-, Schlupf-, Status- und Schraubenfeldern (die Felder selbst prüft PR6; hier die Anzeige:
Ergebnisliste, Statusfarben 0/1/2, Schlupf je Schritt, Baumzeilen, Kanäle Kontakt-/Reib-/Schraubenkraft, Bericht, Speichern/Laden);
7 (nur mit `--mit-kontakt`, P16 dauert > 15 min) dasselbe an einem echten Reibkontakt.

Bilder (`tests/bilder_pr8.py`): `bilder/pr8_1_schritt1.png`, `pr8_2_schritt3.png` (P5, plastische Dehnung Schritt 1 und 3),
`pr8_3_kraftweg.png` (Kraft und Lagerreaktion über dem Weg, 18 Inkremente), `pr8_4_vergleich.png`, `pr8_4b_vergleich_pfad.png`
(Lochplatte: Differenzbild Von-Mises, Tabelle der Spitzen, Pfad vom Lochrand ins Bauteil), `pr8_6_bericht_ergebnisse.png` (Berichtsseite).

![Kraft-Weg P5](bilder/pr8_3_kraftweg.png)

![Vergleich Schnell ↔ Präzise, Lochplatte](bilder/pr8_4_vergleich.png)

### 11.8 Grenzen (PR8)

* Die Auswahl gilt für Lastfälle und **Lastschritte**; einzelne Inkremente sind in der Kraft-Weg-Kurve, nicht in der Anzeige
  wählbar (die Felder je Inkrement liegen in `LastfallErgebnis.inkremente` und im gespeicherten Ergebnis).
* Schnittkräfte nur als Spannungsintegral (ohne Gleichgewichtsnachweis); die Spannungen sind auf den Knoten extrapoliert
  (Doku 51 § 3.3), bei grobem Netz gilt dasselbe wie im Schnellmodus (Querkraft eines Balkens schwankt mit der Auflösung).
* Der Vergleich nutzt die Randknoten und die Schnell-Ergebnisfläche; im Material (Pfad) gilt der Voxel-Ansatz. Bei einer
  Baugruppe zählen Randknoten auf Kontaktflächen mit; dort liegt die Schnell-Fläche je Bauteil, der nächste Punkt kann zum
  Nachbarbauteil gehören (Abstand in der Tabellenzeile prüfen).
* Das Speichern des Ergebnisses ist nicht Teil von „Variante speichern“ (ResultStore, Voxelformat); der Vergleich Schnell ↔
  Präzise arbeitet mit den beiden Ergebnissen im Speicher bzw. dem geladenen Projekt, nicht mit gespeicherten Varianten.
* P16 (Reibkontakt, Status/Schlupf) dauert mit CalculiX einkernig über 15 Minuten; die Anzeige von Status und Schlupf wird mit
  `--mit-kontakt` geprüft (Doku 33 „PR8“).

### 11.9 Mittelung Knoten / Element (UK1, U46)

Die Felder von CalculiX sind **Knotenwerte**: je Element von den Integrationspunkten auf die Ecken extrapoliert (im Element
linear), dann an jedem Knoten über die anliegenden Elemente gemittelt; die Anzeige interpoliert quadratisch. Wo sich eine
Größe auf kürzerer Strecke ändert als eine Elementkante – Linienkontakt an einer Kante, Kerbgrund –, wird daraus ein
**welliges Band mit Flecken im Abstand der Elemente** („fleckige Kontaktkante“).

* `PraeziseErgebnis.gitter(lastfall, schritt, mittelung="element")` liefert je Element einen Wert als **Zellfeld unter
  demselben Anzeigenamen** (`rechnung.elementfelder`): Spannungen/Dehnungen als Volumenmittel des Elements (Ecken −1/20,
  Kantenmitten 1/5 – bei den im Element linearen Spannungen von CalculiX das Mittel der vier Ecken), Kontaktgrößen als
  ∫w dA / A über die tragenden Außenseiten des Elements auf den Kontaktflächen (`kontakt.flaechen_element`).
  Verschiebung und Kontaktstatus bleiben Knotenfelder. `mittelung="knoten"` (Standard) ist die bisherige Anzeige.
* **Schalter in der Ergebnisanzeige** („Mittelung: Knoten / Element“): von UA4 gebaut, auf Anwenderwunsch wieder entfernt (Doku 33 § UA4
  Versuch 4) – die Anzeige bleibt bei Knotenwerten. Ursprünglich vorgesehen: die Anzeige muss das Feld dann als Zellfeld
  zeichnen (`preference="cell"`, keine Interpolation, Abfragen auf `point_data` auch für `cell_data`).
* **Was zeigt welche Mittelung?** Knoten: glatter Verlauf und die höchsten Werte (Spitze am Knoten). Element: je Element
  ein ehrlicher Mittelwert – man sieht, wie viele Elemente eine Spitze tragen. Unterscheiden sich beide stark, ist das Netz
  dort zu grob; **feiner wird das Ergebnis nur mit feinerem Netz an der Kante** (UA2, U35), nicht durch Mitteln.
* **Beleg Schnapphaken** (Referenzlauf des Nutzers, Schritt 5, ohne Rechnung, `tests/bild_uk1_mittelung.py`): der Kontakt läuft
  entlang der Hakennase in **einem Elementstreifen**; Von-Mises im Ausschnitt Knoten max 18,6 MPa, Element max 13,7 MPa;
  Kontaktdruck Knoten max 580 MPa, Element max 387 MPa (Bilder `bilder/uk1_mittelung_vm.png`, `bilder/uk1_mittelung_druck.png`).

![Mittelung Knoten / Element, Von-Mises, Schnapphaken Schritt 5](bilder/uk1_mittelung_vm.png)

![Mittelung Knoten / Element, Kontaktdruck, Schnapphaken Schritt 5](bilder/uk1_mittelung_druck.png)

**Facetten, Überschwingen (XS1, N97):** Die Ergebnisfläche unterteilt die Tet10-Seiten und interpoliert quadratisch. Hat nur
ein Knoten einen Wert und seine Nachbarn 0 (Schnapphaken am Ende: plastische Restspannung 0,295 MPa an der Nasenkante, 0,7 %
von Re), entstehen sternförmige Streifen über die Dreiecke („Facetten“) und Werte unter null (Von-Mises −5,1·10⁻⁴ MPa,
Kontaktdruck −2,57 MPa). Seit XS1 werden Größen, die nie negativ sind (Von-Mises, Vergleichsdehnung, PEEQ, Kontaktdruck,
Reibspannung, Schlupf), an der Fläche auf ≥ 0 begrenzt; der Kontaktstatus nimmt je Flächenpunkt den Wert des nächsten Knotens
(keine gerundeten Zwischenwerte). Die Streifen selbst sind das Bild eines groben Netzes: feiner vernetzen oder „je Element“
mitteln; das Programm ändert das Netz dafür nicht von sich aus.

**Restspannungen ohne Kontakt (KP1, N109):** Am Ende des Schnapphakens (kein Kontakt, Lagerkraft 1·10⁻⁸ N, ohne Schwerkraft)
bleiben Von-Mises bis 0,29 MPa stehen. Sie sind echt: beim Einschnappen erreicht der Haken 20,1 MPa, die Kennlinie PA6 fließt
ab 12,8 MPa; plastische Dehnung bleibt an der Wurzel (bis 0,018 %) und an der Nase (bis 0,026 %), geflossen sind 295 Knoten.
Die Restspannungen liegen genau dort (geflossene Knoten max 0,29 MPa, bis 1 mm daneben 0,12 MPa, mehr als 3 mm entfernt
≤ 0,0004 MPa) – Eigenspannungen aus der bleibenden Verformung, kein Rauschen, keine Wegvorgabe, kein Restkontakt
(Größenordnung: E · ε_pl = 2 200 MPa · 2,6·10⁻⁴ ≈ 0,56 MPa). Seit KP1 nennt das Ergebnis das als Hinweis („bleibende
Verformung … Eigenspannungen: echt, kein Rechenfehler“, `rechnung.eigenspannung_pruefen`, ab 0,002 % plastischer Dehnung,
`PLASTISCH_BLEIBEND`, über dem Unterschwingen der hochgerechneten Knotenwerte, P18 PEEQ min −0,00185 %). Das Feld
`nodal_peeq` steht in %.

**Kontaktspalt, Kontaktstatus (XS1, N99/N100):** CalculiX gibt den Spalt (COPEN) nur an berührenden Knoten an (sonst 0, auch
fern jeder Gegenfläche). Das Programm rechnet den Spalt deshalb selbst: wahrer Abstand jedes Außenknotens des Nebenbauteils zur
Oberfläche des Hauptbauteils, nur wo diese in Richtung der Außennormale gegenüberliegt (Lot innerhalb, ≤ Suchabstand) –
auch an Flächen, die erst unter Last gegenüberstehen (Rastfläche nach dem Überschnappen). Der Kontaktstatus steht nur auf den
Kontaktflächen mit Gegenüber; Knoten mit Kontaktdruck behalten ihn immer. Farben/Legende wie Rapid (offen/haftet/gleitet).

### 11.10 Gleichstand Schnell ↔ Präzise: Auswertung, Bedienelemente, Bericht (UA3, Nutzeraudit 30.10.2026, U15–U20, U54, U55)

Auftrag des Nutzers: Was der Schnellmodus auswertet, soll im Modus Präzise genauso da sein – oder es steht hier, warum nicht.
Stand nach UA3 (Code `src/fenster/praezise.py` `_praezise_abgeleitete_felder`, `src/postprocessing/praezise_auswertung.py`,
`src/postprocessing/bericht.py`; Test `tests/test_praezise_gleichstand.py`):

| Auswertung / Bedienelement im Schnellmodus | Präzise | Anmerkung |
|---|---|---|
| Ergebnisgrößen (Verschiebung, Spannungen, Hauptspannungen, GDH, Dehnungen) | vorhanden | PR8; zusätzlich nur Präzise: plastische Dehnung, Kontaktgrößen, Schlupf |
| Sicherheit gegen Fließen / Bruch, Auslastung (Gruppe „Festigkeit“) | **neu (UA3)** | Rechnung wie im Schnellmodus (`festigkeit_felder.felder`, Q5): je Bauteil mit dessen Re (spröde: Rm und S1), am Netzknoten **und** auf der Ergebnisfläche aus der dort vorhandenen Spannung (R/σ wird nie interpoliert). Feste Skala (Sicherheit 1 … 3, Auslastung 0 … 100 %), Rot = kritisch |
| Ergebnisbaum „Festigkeit (Sicherheit gegen Fließen)“ je Bauteil | **neu (UA3)** | gewählter Schritt; Bauteil ohne Kennwert: Zeile „keine Streckgrenze hinterlegt“ mit Hinweis, wo sie einzutragen ist |
| Unsicherheit (absolut, relativ) | **neu (UA3)**, als grober Schätzer | Tet10 hat keine „rohe“ Spannung wie das Voxelnetz: Schätzer = quadratisches Mittel (Gewicht Elementvolumen) der Abweichung der Elementmittelwerte der Von-Mises-Spannung vom Knotenwert (`spannungsunsicherheit`), relativ zur örtlichen Spannung, nach unten begrenzt auf 5 % der größten (wie Schnell). Gleiche Warnung (Banner, Tooltip): kein Fehlermaß |
| Verdrehung um eine Achse + Knopf „Drehachse …“ | **neu (UA3)** | gleiche Formel (`_rotation_field`), Mindestabstand zur Achse = mittlere Elementkante statt Voxelkante; Achse ändern baut die Anzeige neu auf |
| Pfad entlang der Fläche | vorhanden | arbeitet auf `result_surface` (PR7) |
| Messen, Min/Max, Schnittansicht, Hauptspannungskreuze, Hover/Sonde | vorhanden | PR7; Min/Max und Schnitt im Test geprüft |
| Schnittkräfte | vorhanden | PR8, Spannungsintegral (§ 11.2) |
| Lagerreaktionen, Kräftebilanz | vorhanden, **Bilanz verständlich (U55)** | s. u. |
| Hinweise zum Ergebnis (Singularitäten, Doku 32) | **fehlt**, offen | die Prüfungen sind auf Voxelauflösung geeicht (Schwellen, Randzellen); am Tet10-Netz brauchen sie eigene Sollwerte – nicht stillschweigend übernommen, Folgepaket |
| Bericht (PDF/HTML) | **gleicher Aufbau (U15)** | s. u. |
| Bericht anpassen | **geht (U16)** | s. u. |
| Export (VTU, CSV, STEP) | vorhanden | PR8 (Tet10-Netz mit allen Feldern; Sicherheit/Auslastung stehen nur in der Anzeige, nicht in der VTU) |
| Variante speichern, Mehr-Lastfall-Vergleich „Alle vergleichen“ | fehlt, begründet | gehören zum Voxelformat (ResultStore); Präzise vergleicht über „Schnell ↔ Präzise“ und das gespeicherte Projekt (§ 11.8), Variantenvergleich → UA4 |
| Submodell, Konvergenzstudie, Topologie | sinnlos in Präzise | Verfahren der Voxelrechnung (UA1: im Modus Präzise aus) |

**Warum Sicherheit/Auslastung „nicht sichtbar“ waren (U18).** Ursache war nicht der Modus, sondern der Werkstoff: das Standardmaterial
des Programms hatte kein Re (`main.py`: nur E, ν, ρ), obwohl der Dialog „Material definieren“ beim Öffnen Baustahl S235JR mit Re 235
MPa **anzeigt**. Wer den Dialog nie mit OK bestätigte, bekam kein Festigkeitsfeld und nur die Zeile „keine Streckgrenze hinterlegt“
(Befund U62, UX0). Jetzt gilt der Standardwerkstoff wirklich mit Re = 235 MPa (`main.py`, `projekt_io.on_new_project`); alte Projekte
ohne Re behalten ihre Angabe (dann weiter ohne Festigkeitsfeld, mit erklärender Zeile). In Präzise erscheinen die beiden Größen
nur, wenn mindestens ein Bauteil einen Kennwert hat; sonst steht die Ursache im Ergebnisbaum.

**Kräftebilanz (U55).** „aufgebracht 0,0 N / Reaktion 3,0 N / Abweichung –“ entstand, weil das Präzise-Ergebnis keine aufgebrachte
Kraft kannte (bei vorgegebener Verschiebung ist sie auch nicht 0, sondern die Reaktion an der Vorgabefläche). Jetzt
(`praezise_auswertung.aufgebrachte_last`, aus den Messstellen des letzten Ausgabepunkts des gewählten Schritts): Kraftvorgabe →
Summe der Vektoren × Lastfaktor, Text wie im Schnellmodus; Verschiebungsvorgabe → „Kraft an der Verschiebungsvorgabe … / Reaktion der
Lager … / Abweichung …“ (Gleichgewichtsprüfung); Druck, Schwerkraft, Temperatur → „Summe der Lagerreaktionen …, die aufgebrachte Kraft ist
hier nicht angegeben“ (keine Abweichung, keine falsche Null).

**Kontakt „Normalkraft 2 N, p_max 0,0 MPa“ (U54).** Zwei Ursachen. (1) Anzeige: p_max wurde auf eine Nachkommastelle gerundet (`.1f`), kleine Drücke erschienen als 0,0; jetzt drei gültige Stellen bei Werten unter 10 (Normalkraft, Reibkraft, p_max). (2) **Rechendaten:** im Referenzlauf des Schnapphakens (`X:
eferenzsim_schnapper\P18_Schnapphaken\P18_Schnapphaken_praezise\ergebnis.json`) steht im Schritt 3 `normal_force` = 2,689 N bei `max_pressure` = 0,0 (Schritt 1: 0,523 N / 13,7 MPa, Schritt 2: 1,753 N / 33,5 MPa) – das Druckfeld des Schritts ist also 0, obwohl die Kraft aus den Reaktionen positiv ist (Linienkontakt an der Kante, Druck nur an wenigen Knoten oder nicht ausgegeben). Das ist keine Rundung; die Anzeige schreibt dann „p_max nicht bestimmt (Druckfeld 0 bei Normalkraft > 0)“ statt 0,0 MPa. **Meldung an UK2/PK-Besitzer** (`kontakt.zusammenfassung`, `druck_geglaettet`): warum liefert die Glättung im Schritt 3 null, UA3 hat daran nichts geändert.

**Bericht im Modus Präzise (U15, U16, U20).** `bericht.sammle` liest im Modus Präzise aus dem Tet10-Ergebnis (`_praez`, `_res_praezise`,
`_netz_praezise`) und liefert dieselben Schlüssel wie im Schnellmodus; `erstelle`, `erstelle_benutzer` und `html` bauen damit **denselben
Bericht**: 1 Systembeschreibung (mit Netztabelle und **Netzbild**), 2 Randbedingungen, 3 Ergebnisse (Bilder mit Flaggen, Maxima mit
Unsicherheit, kritische Stellen mit Nahaufnahmen, Lagerreaktionen/Kräftebilanz, Kontaktkräfte), 4 Nachweis, 5 Verlässlichkeit, 6
Präzisionsrechnung (Abschnitt PR8), Anhang 7. Unterschiede: Netztabelle mit Tet10-Angaben statt Voxelangaben, Rechnung „Konvergenzprüfung
je Inkrement durch CalculiX“ statt Residuum, eigene Grenzen (Tet10 statt Treppe). `erstelle_praezise` ist nur noch ein Aufruf von
`erstelle` (der frühere Kurzbericht und `html_praezise` entfallen). „Bericht anpassen“ öffnet im Modus Präzise denselben Dialog
(Größen des Präzise-Ergebnisses, Lastfälle des Präzise-Ergebnisses, Nahaufnahmen, Verformung).

**Netzbild im Bericht.** Beide Modi: `netz.png` (Oberfläche mit Elementkanten; Präzise: Tet10-Elementflächen unverformt, Schnell:
Voxeloberfläche bis 3 Mio. Zellen) und, wenn das Netz ungleichmäßig ist (95-%-Wert der Dreiecksseite > 1,5 × 2-%-Wert), `netz_fein.png`:
Ausschnitt mit den Dreiecken im Umkreis von etwa 12 kleinsten Kanten um die feinste Stelle (Anwenderwunsch: Zoom auf die feineren Stellen).

## 12. Fragen und Antworten zum Präzisionsmodus (UK1, Nutzeraudit 30.10.2026)

Reibung, 42 min) und der Suite (P14, P16, P18). Rechnungen dazu: Doku 33 „UK1“.

### 12.1 Schritt, Inkrement, Iteration, Durchlauf – was ist was? (U38)

| Begriff | Wer legt es fest | Referenzlauf |
|---|---|---|
| **Lastschritt** (Schritt) | der Anwender: Last in Stufen, Ergebnis wird je Schritt gespeichert | 10 Schritte (0,109; 0,2; … 1,0 der Verschiebung 5,5 mm) |
| **Inkrement** | der Rechenkern: teilt jeden Schritt in kleinere Lastportionen | im letzten Durchlauf 76, je Schritt 6 (0,1 0,1 0,15 0,225 0,25 0,175 der Schrittlast) |
| **Iteration** | der Rechenkern: Rechenrunden je Inkrement, bis Kräfte im Gleichgewicht sind | 500 = 6,6 je Inkrement |
| **Durchlauf** | das Programm: rechnet den ganzen Lastfall noch einmal, wenn die Kontaktprüfung an einer scharfen Kante Kraft über einem Spalt findet (§ 10.5a, höchstens 4) | 4 |

**Die vier Durchläufe des Referenzlaufs:** 1 grob (ein Inkrement je Schritt) – Prüfung findet Kraft über einem Spalt;
2 dasselbe mit feinen Inkrementen, um den Zeitpunkt genau zu bestimmen; 3 mit Rollentausch an Fläche 8 ab Zeit 2,83 (Schritt
3 wird dafür in zwei Teilschritte geteilt → 11 Schritte in der Eingabedatei); 4 zusätzlich Fläche 9 ab Zeit 2,47 (12). Danach
meldete die Prüfung noch eine Durchdringung bei Zeit 8,1 – nach 4 Durchläufen ist Schluss.

**„Schritt 10 von 10, dann 1 von 11“** war der Beginn von Durchlauf 3 mit einem geteilten Schritt: der Zähler zählte die
Schritte der Eingabedatei. Seit UK1 zählt er die Schritte des Programms und den Durchlauf: „Durchlauf 3 von höchstens 4 ·
Schritt 3 von 10“ (§ 7.7; Anzeige UA1).

### 12.2 Warum springt das Residuum so stark? (U29)

Jedes neue Inkrement bringt neue Last → die Restkraft springt hoch (≥ 1) und fällt in den Iterationen wieder – ein
**Sägezahn, ein Zahn je Inkrement**. Mit Kontakt kann sie in den ersten Iterationen sogar steigen, solange sich die
Kontaktzone einpendelt: Überlappstoß P16, Schritt 1, Inkrement 1: Kontaktfedern 112 175 → 45 499 in 11 Iterationen, Restkraft
relativ 0,96 → 6,5 → … → 1·10⁻⁵, konvergiert in Iteration 12. Das ist normal. **Ein Problem** zeigen: viele Wiederholungen
(„Versuch 2, 3 …“, das Inkrement wird halbiert) oder Zähne, die nicht mehr nach unten gehen. Im Referenzlauf: 0 Wiederholungen.

### 12.3 Warum fällt das Residuum bei Kontakt nicht unter 10⁻⁴? (U38)

Muss es nicht. Der Rechenkern nennt ein Inkrement **konvergiert**, wenn die größte Restkraft höchstens 0,5 % der mittleren
Kraft ist (Standard von CalculiX, 5·10⁻³), die letzte Korrektur der Verschiebung höchstens 1 % ihres Zuwachses und sich die
Kontaktzone nicht mehr ändert. Dann geht er sofort zum nächsten Inkrement. Werte um 10⁻⁴ … 10⁻³ heißen also „10- bis 50-mal
besser als verlangt“. Tiefer kommen nur Inkremente, in denen die Kontaktzone noch eine Iteration länger braucht
(P16: 1·10⁻⁵ war schon erreicht, ein Kontaktelement änderte sich noch → eine Iteration mehr → 0).

### 12.4 Wie entsteht die Inkrementgröße – gibt es eine automatische Schrittweite? (U29, U32)

**Ja.** Start und größtes Inkrement (Anteil der Schrittlast) stellt das Programm ein (§ 7.1): ohne Kontakt 0,5 / 1; mit
Kontakt 1 / 1 (ein Inkrement je Schritt, PK6); wenn Ergebnisse je Inkrement verlangt sind **oder die Kontaktprüfung genaue
Zeitpunkte braucht (ab Durchlauf 2)** 0,1 / 0,25 im ersten Schritt, **ab dem zweiten Schritt 0,25 / 0,25 (UK3)**. Danach regelt der Rechenkern selbst: nach zwei leichten Inkrementen
(≤ 4 Iterationen) wird das nächste 1,5-mal so groß, bei Divergenz oder zu langsamer Konvergenz wird es halbiert und wiederholt
(bis 10-mal).

**Die Idee des Nutzers** („nach ähnlichen Schritten zwei, drei auslassen, prüfen, sonst zurück“) ist genau dieses Wachsen
und Halbieren. Ein eigener Neustart zusätzlich bringt nichts: ein Fehlversuch kostet dann einen ganzen Rechenlauf statt eines
Inkrements. **Was im Referenzlauf Zeit kostet,** ist etwas anderes: jeder Schritt beginnt wieder bei 0,1 und wächst höchstens
bis 0,25 – mit 10 Schritten werden es 6 Inkremente je Schritt, 60 + 16 für die Teilschritte = 76, obwohl der Anwender die Last
schon fein gestuft hat. Hebel für den Zeitschritt-Umbau (Nutzer plant ihn): Start und größtes Inkrement nach dem Gleitweg je
Inkrement bemessen (z. B. höchstens eine halbe Elementkante, Schnapphaken ≈ 0,15–0,25 mm) statt fest 0,1/0,25 der Schrittlast;
Schätzung für den Referenzlauf 76 → etwa 20–30 Inkremente (nicht gemessen; je Inkrement können es dann mehr Iterationen werden).
**Umgesetzt (UK3) ist der einfache Teil:** ab Schritt 2 Start 0,25 (4 statt 6 Inkremente je Schritt, § 7.1); am Suite-Fall P18 gemessen
(−12,9 %). Die Bemessung nach dem Gleitweg je Inkrement steht weiter aus: bei P18 liegen 86 % der Zeit des letzten Durchlaufs im
Gleitschritt (Schritt 2, 20–40 Iterationen je Inkrement), den der Start nicht verkürzt (Doku 33 „UK3“).
**Ein Schritt statt drei (Versuch, nicht Standard):** P18 mit einem Lastschritt und automatischen Inkrementen 2 298 statt 3 495 s (−34 %); die Sollstellen
der Lastschritte sind dann nicht mehr exakt auswertbar (ccx trifft feste Zeitpunkte nur ohne Ausgabe je Inkrement), deshalb höchstens als Option (Doku 33 „UK3“ Nr. 6).

### 12.5 Macht der Rechner Zwischenschritte? Kann man sie während der Rechnung sehen? (U33, U37)

Ja: die Inkremente (§ 12.1). Gespeichert wird je Lastschritt, mit „alle Inkremente“ je Inkrement. **Neu (UK1, § 7.7):** nach
jedem fertigen Lastschritt meldet die Rechnung „Schritt k fertig – Zwischenergebnis lesbar“; die Felder (Verschiebung,
Von-Mises, Kontaktstatus, -druck …) lassen sich dann schon lesen, ohne dass die Rechnung langsamer wird. Die Anzeige im
Hauptfenster baut UA1; damit sieht man früh, ob der Kontakt arbeitet, und kann abbrechen.

### 12.6 Warum lag die Restzeit „voll daneben“? (U30)

Zwei Gründe: (1) Sie galt nur für den **laufenden Durchlauf** – im Referenzlauf folgten danach noch ein bis zwei weitere,
jeder etwa so lang wie der laufende. (2) Sie rechnete „bisherige Zeit je Lastanteil“: Abschnitte ohne Kontakt sind schnell,
Gleitphasen langsam. **Neu (§ 7.7):** ab dem dritten Durchlauf aus dem Zeitverlauf des vorigen Durchlaufs (gleiche
Inkremente), sonst aus den noch zu erwartenden Inkrementen × Iterationen je Inkrement × Zeit je Iteration; dazu eine **obere
Schätzung**, falls alle weiteren möglichen Durchläufe nötig werden.

### 12.7 Gibt es Remeshing (Neuvernetzen während der Rechnung)? Bringt es etwas? (U39)

Nein, im Präzisionsmodus nicht (nur die Topologieoptimierung vernetzt neu). Remeshing hilft, wenn Elemente während der
Rechnung so stark verzerren, dass die Rechnung nicht mehr konvergiert (Gummi, Umformen). Beim Schnapphaken ist das nicht der
Fall: Netzgüte minSJ ≥ 0,85, Dehnungen wenige Prozent, 0 Wiederholungen. Die fleckige Kontaktkante (§ 11.9) behebt ein
**von Anfang an feineres Netz an der Kontaktkante** (UA2), nicht Remeshing. CalculiX hat kein Remeshing; selbst gebaut wäre
es ein großes Vorhaben (Felder auf das neue Netz übertragen) – nicht empfohlen.

### 12.8 Stellt das Programm Kontakt- und Gegenfläche selbst ein? (U31)

Ja (§ 10.1): (1) Kandidaten sind alle Flächen der beiden Bauteile, die näher als der Suchabstand an der Gegenseite liegen –
im Referenzlauf mit Suchabstand 5 mm **alle**: Flächen 1–8 gegen 9–16; (2) davon nur die Dreiecke, die einem Dreieck der
Gegenseite zugewandt und nahe sind; (3) Nebenseite („contact face“) ist die Seite mit dem feineren Netz, sonst die kleinere,
sonst die stärker gekrümmte; (4) an scharfen Kanten tauscht die Kontaktprüfung die Rollen während der Rechnung (Durchläufe).
Sehen und ändern kann der Anwender die Auswahl noch nicht – das baut UA6 (Flächen wählen, Körper A dann B).

### 12.9 Referenzrechnung 42 min, Suite-Test 67 min – warum, und ist das Ergebnis besser? (U48)

| | Referenzlauf (Nutzer) | Suite P18 (PK1/PK6) |
|---|---|---|
| Reibung | **keine** (μ 0) | μ 0,2 |
| Freiheitsgrade | 36 714 (6 730 Tet10) | 52 791 |
| Lastschritte | 10 | 3 (0,109 / 0,545 / 1,0) |
| Durchläufe | 4 | 3 |
| letzter Durchlauf: Inkremente / Iterationen | 76 / 500 = **6,6 je Inkrement** | 38 / 453 = **11,9 je Inkrement** |
| CalculiX | 2 499 s | 4 014 s |

Kürzer, **weil ohne Reibung** (Gleichungssystem symmetrisch, halb so viele Iterationen je Inkrement; in den Gleitphasen der
Suite 16–30) und weil das Netz 30 % weniger Freiheitsgrade hat – trotz doppelt so vieler Inkremente und eines Durchlaufs mehr.
Die Zahl der Lastschritte selbst macht es nicht schneller (jeder Schritt kostet hier 6 Inkremente, § 12.4).
**„Gefühlt besser“ ist formal nicht abgesichert:** die Hinweise des Laufs melden Kontaktdruck über einem Spalt an
43 Ausgabezeitpunkten (bis 100 % über 0,026 mm, Zeit 3,35) und nach 4 Durchläufen eine nicht behobene Durchdringung (Zeit 8,1:
535 Knoten bis 0,81 mm in Fläche 9). Ab etwa Zeit 8 ist das Ergebnis daher nicht verlässlich; die Messgrößen der Suite (6/6)
gelten nur für P18 mit Reibung.

### 12.10 Fleckige Kontaktkanten, Linienauswertung, Knoten- oder Elementmittelung (U46)

Siehe § 11.9: die Flecken haben den Abstand der Elemente, weil der Kontakt entlang der Hakennase nur einen Elementstreifen
breit ist (Bilder). Die neue Wahl „Element“ zeigt das ehrlich (je Element ein Mittelwert, Spitze 13,7 statt 18,6 MPa
Von-Mises), „Knoten“ glatt mit höheren Spitzen. Eine Linienauswertung entlang der Kante zeigt mit Knotenmittelung genau dieses
Wellenmuster (Bild des Nutzers: 7,6–12 MPa auf 4 mm); verlässlich wird sie mit feinerem Netz an der Kante (UA2).

### 12.11 Dynamik: Schnapphaken in 1 s oder 0,01 s einschieben? (U51, Entscheid N6)

Heute rechnet der Präzisionsmodus **quasistatisch** (`*STATIC`): „Zeit“ ist nur der Lastparameter, Trägheit und Dehnrate
fehlen. Abschätzung (nicht gerechnet): erste Eigenfrequenz des Hakens (20 mm lang, 2 mm dick, PA6, E 2 500 MPa,
ρ 1,13 g/cm³) ≈ **1 kHz**, Periode ≈ 1 ms. Einschieben in 1 s ist 1 000 Perioden, in 0,01 s noch 10 – beides praktisch
statisch; Trägheit zählt erst unter etwa 5–10 ms und beim **Zurückschnappen** (Schwingung, Aufprall, Geräusch).
Machbar wäre implizite Dynamik (`*DYNAMIC`, Dichte steht schon in den Karten, t/mm³): sie braucht Zeitschritte von ≈ 1/20
Periode (0,05 ms) → für 0,01 s ≈ 200 Inkremente mit Kontakt statt 38–76, also grob **3–5 × die heutige Zeit** (3–5 h für den
Schnapphaken). Dehnratenabhängige Kunststoffe (Fließgrenze PA6 etwa +5–10 % je Zehnerpotenz Dehnrate) kennt CalculiX nicht als
fertiges Werkstoffgesetz (nur Kriechen); das wäre ein eigenes Werkstoffmodell. **Empfehlung N6: nicht umsetzen**; bei Bedarf
(Aufprall, Geräusch beim Einrasten) später als eigenes Paket „Dynamik“ mit explizitem Verfahren.

### 12.12 Rechnet der Kontakt auf dem ganzen Bauteil? Was wurde schneller? (U26, U32, UK2)

**Nicht auf dem ganzen Bauteil:** gerechnet wird nur auf den Dreiecken, die der Gegenseite zugewandt im Suchabstand liegen (§ 12.8).
Beim Überlappstoß ist das genau die Fuge – und die liegt wirklich an: dort entstehen je Iteration rund 110 000 kleine Kontaktfedern
(etwa 224 je Dreieck), sie machen dort etwa zwei Drittel der Rechenzeit aus. Weniger wird es nur mit einem passenderen Netz an der
Fuge (Paket UA2), nicht durch Wegschneiden. **Neu:** man kann die Kontaktflächen je Bauteil selbst festlegen (im Auftrag; die Wahl in
der Oberfläche kommt mit UA6) – dann rechnet das Programm nur dort.

**Schneller (UK2):** haben mehrere Lastfälle denselben Anfang (z. B. erst die Schraube anziehen, dann verschiedene Betriebslasten),
rechnet jeder weitere Lastfall ab dem ersten unterschiedlichen Schritt weiter, statt wieder von vorn: Überlappstoß 300 → 226 s,
Ergebnis gleich. **Schrittweite** („nach ähnlichen Schritten größer, sonst zurück“): bei Kontakt ohne Kraft-Weg-Verlauf rechnet jeder
Schritt schon in einem einzigen Inkrement (das größtmögliche, PK6); kleiner wird es nur bei Problemen (Halbieren). Mit Kraft-Weg-Verlauf
begann jeder Schritt wieder klein (0,1 der Schrittlast); **seit UK3 beginnt jeder weitere Schritt mit dem größten Inkrement 0,25**
(§ 7.1) – Schnapphaken P18 4 014 → 3 495 s (−12,9 %) bei gleichen Messgrößen (Doku 33 „UK3“).

## 13. Wärmerechnung (TM2, v5.3.26; Konzept Doku 60)

**Ablauf.** Hat der Auftrag aktive Wärme-Randbedingungen (`auftrag.waerme`, Typ `thermal`), rechnet `rechnung._rechne` je Lastfall
zuerst `_waerme_lauf`: `waerme.WaermeSchreiber.schreibe` → `waerme_lf<k>.inp` im Arbeitsordner, eigener ccx-Lauf (gleiches Netz,
gleiche Knotennummern, kein Kontakt, Kerne wie die Mechanik), `WaermeSchreiber.lese` (.frd NDTEMP und FLUX, .dat RFL). Gleiche
Eingabedatei wie ein früherer Lastfall (ohne Überschrift) → dessen Ergebnis. Ohne Mechanik (`waerme.hat_mechanik`: keine
Randbedingung, keine Schraube) endet der Lastfall dort: `felder` = Verschiebung 0, `nur_waerme`, Wärmefelder; sonst folgt die
Mechanik wie bisher, und die Wärmefelder werden in jeden Schritt/jedes Inkrement übernommen; das berechnete Feld wirkt seit TM4
als Wärmedehnung in der Mechanik (§ 13.2).

**Karten.**

| Eingabe | Karte | Einheit intern |
|---|---|---|
| Werkstoff | `*MATERIAL, NAME=M<t>` / `*CONDUCTIVITY` λ | mW/(mm·K) = W/(m·K) |
| Temperatur auf Fläche | `*NSET NW<i>` (Knoten der Flächen) + `*BOUNDARY NW<i>, 11, 11, T` | °C |
| Konvektion | `*FILM` `<Element>, F<Seite>, T∞, h` je Elementseite | h mW/(mm²·K) |
| Heizleistung P | `*DFLUX` `<Element>, S<Seite>, P/A` (A = Tri6-Gauß-Inhalt) | mW/mm² |
| Wärmestromdichte | `*DFLUX` `<Element>, S<Seite>, q` | mW/mm² |
| Anfang | `*INITIAL CONDITIONS, TYPE=TEMPERATURE` NALL = Bezugstemperatur | °C |
| Ausgabe | `*NODE FILE NT`, `*EL FILE HFL`, `*NODE PRINT, NSET=NW<i>, TOTALS=ONLY` RFL | – |

Lastfalltabelle wie Lasten (`bc_in_case`; ohne Tabelle nur Lastfall 1, 0 = aus), Lastschritte: Faktor f des letzten Schritts,
T bzw. T∞ = T_Bezug + f·(Wert − T_Bezug), Wärmestrom f·Wert. Vorspannschnitt einer Schraube: Elemente nehmen im Wärmelauf die
Originalknoten (keine Sperre der Wärme), die Kopien erhalten nach dem Lesen deren Temperatur. Hilfsknoten der Mechanik kommen im
Wärmelauf nicht vor.

**Ergebnis** (`frd_lesen.ANZEIGE`, `WAERME_ANZEIGE`): `nodal_temperature`, `nodal_delta_t` (T − T_Bezug), `nodal_heat_flux`
und `_x/_y/_z` (HFL ·1000 → W/m²), `nodal_temp_gradient` (|q|/λ in K/mm; an Fugen das kleinere λ), `waermebilanz`
(`postprocessing/waermebilanz.bilanz`: Wärmestrom je Fläche in W, + = zugeführt; Temperaturfläche aus RFL, Konvektion
−∫h(T − T∞)dA mit Tri6-Gauß, Heizleistung/Wärmestromdichte q·A; Summen, Abweichung |Σ|/max; Warnung ab 1 %).

**Prüfungen** (`waerme.befunde`, vor dem Vernetzen in `vorab_pruefen`, in der Oberfläche in `_praezise_vorbereiten` und als
Prüfliste): jedes Bauteil braucht λ; jede Gruppe im Verbund verbundener Bauteile braucht eine Temperatur- oder Konvektionsfläche
(sonst ist T unbestimmt; seit TM3 verbinden auch Kontakte mit „überträgt Wärme“ und Paare „nur Wärme“, § 13.1).

**Oberfläche.** Exact mit nur Wärme startet ohne „Keine Lagerung/Keine Last“; Ergebnisliste Gruppe „Temperatur“, reine
Wärmerechnung zeigt sofort „Temperatur (°C)“; Ampel nur mit Spannung; Ergebnisbaum „Wärmebilanz (Exact, + = zugeführt)“.

**Validierung** (Gruppe Präzise, `tests/erzeuge_faelle_tm2.py`, Bilder `tests/bilder_tm2.py`): TH1–TH5 22/22 (Doku 30, Doku 33
„TM2“). **Rechenzeit:** Balken 30 077 Tet10: Wärme 6,4 s (ccx 5,9 s) gegen Mechanik 18,0 s = 36 % – Ziel < 20 % offen.

### 13.1 Wärme zwischen Bauteilen (TM3, v5.3.28; Doku 60 § 4.3 und § 7)

**Arten.** Verbund leitet ideal über die gemeinsamen Knoten (keine Karte). Kontakte ohne Verbund (`auftrag.kontakte`) haben
`waerme` (überträgt Wärme, Standard an) und `h_c` (mW/(mm²·K), `None` = ideal). Paare „nur Wärme“ (Projekt `type`
`"thermal"`, `physics.contact.NUR_WAERME`) stehen im Auftrag getrennt in `auftrag.waerme_paare` (`Kontaktpaar`, Art
`"thermal"`) – Mechanik, Vernetzer und Kontaktsuche der Mechanik sehen sie nie (wie `auftrag.waerme`). `waerme.waerme_kontakte`
liefert die Paare der Wärmerechnung (erst Kontakte mit Wärme, dann Paare „nur Wärme“; Index = Nummer i der Fuge).

**Karten** (`WaermeSchreiber._fugen_karten`, vor `*INITIAL CONDITIONS`). Flächen und Neben-/Hauptseite wie die Mechanik
(`kontakt.paare` auf einer Kopie des Auftrags mit `kontakte = waerme_kontakte`):

| Wärmeübergang | Karten | belegt |
|---|---|---|
| endlich h_c | `*SURFACE WN<i>` (Nebenseite, `wahl_neben`), `*SURFACE WH<i>` (Hauptseite, `wahl_haupt`), `*SURFACE INTERACTION WI<i>` + `*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR` 1e6 + `*GAP CONDUCTANCE` (h_c, 0., T_Bezug / h_c, 1000., T_Bezug), `*CONTACT PAIR, INTERACTION=WI<i>, TYPE=SURFACE TO SURFACE, ADJUST=<Suchabstand>` | TA1 P2/P7b, TH6 |
| ideal | `*TIE, NAME=WT<i>, POSITION TOLERANCE=<Suchabstand>` WN<i>, WH<i> | TA1 P3/P7, TH6c |

Ohne ADJUST bzw. POSITION TOLERANCE fließt über einen Spalt keine Wärme (TA1 P6); mit ihnen gibt ein Spalt 0,05 mm dasselbe
Ergebnis wie ohne (test_tm3 § 1e: 75,006/25,019 °C). ADJUST verschiebt Knoten nur im Wärmelauf. Die Warnung „no
conductivity“ ist ohne Wirkung. Suchabstand = `kontakt.such_abstand` (wie die Mechanik, ggf. vergrößert bei Übermaß).

**Fugenauswertung** (`_fugen_werte`, `waermebilanz["fugen"]`, Anzeige `waermebilanz.fugen_zeilen` nach der Abweichung im
Ergebnisbaum): je Paar mittlere Temperatur beider Seiten über die Dreiecke, die sich im Suchabstand gegenüberliegen
(Tri6-Gauß), Sprung ΔT_Fuge = T_A − T_B, Wärmestrom A → B in W. Wärmestrom: hat eine Seite (Bauteil bzw. Verbundgruppe) nur
diese Fuge, ist er die Summe der Ströme über ihre Außenflächen (`methode` „Bilanz“, exakt); sonst ∫ q·n dA beider Seiten
gemittelt (`methode` „Wärmestromdichte“; an einer scharfen Ecke mit Temperaturfläche bis ~10 % ungenau, Doku 33 „TM3“ Nr. 4).
Der Fugenstrom ist innerer Strom und zählt nicht zur Summe der Bilanz. Liegen sich die Flächen nirgends gegenüber, Hinweis
„über diese Fuge fließt keine Wärme“.

**Kontaktflächen je Bauteil.** `flaeche_zu_hash(…, teil=…)`: gewählte Kontaktflächen (`faces_a/faces_b`) werden nur unter den
Flächen des eigenen Bauteils gesucht – deckungsgleiche Flächen zweier Bauteile haben denselben Hash (vorher erhielt Seite B die
Fläche von Bauteil A, Prüfung „gehören nicht zu Bauteil 2“). Gilt für Kontakte und Paare „nur Wärme“.

**Prüfungen.** `waerme.inseln` verbindet über Verbund, Kontakte mit Wärme und Paare „nur Wärme“; `befunde` meldet h_c ≤ 0 und
nennt bei einer Gruppe ohne Temperatur/Konvektion als Abhilfe auch „überträgt Wärme“/„nur Wärme“. `Auftrag.pruefen` prüft
Art und h_c der Paare, `uebersetzbarkeit` nennt sie (Paket TM3).

**Validierung** (`tests/erzeuge_faelle_tm3.py`, Bilder `tests/bilder_tm3.py`): TH6 Kontakt h_c 500, TH6b „nur Wärme“, TH6c ideal
(Doku 30, Doku 33 „TM3“).

### 13.2 Spannung aus dem berechneten Temperaturfeld (TM4, v5.3.30; Doku 47 „Temperaturfeld aus der Wärmerechnung im Modus Exact“)

Nach `_waerme_lauf` liest die Mechanik das Feld: `rechnung._waerme_dt` liefert je Lastschritt ΔT = T − T_Bezug je Netzknoten
(`felder["nodal_delta_t"]` des Wärmelaufs; Schritte vor dem letzten als Vielfaches, wenn die Faktoren der Wärme-Randbedingungen im
gleichen Verhältnis stehen, sonst eigener Wärmelauf `waerme_lf<k>_s<j>`), `InpSchreiber.waerme_dt`/`waerme_bezug` schreibt daraus in
jeden ccx-Schritt `*TEMPERATURE` (absolute Knotentemperatur T_Bezug + ΔT je Netzknoten, Hilfsknoten T_Bezug) und `*INITIAL CONDITIONS`
(T_Bezug überall); `*NODE FILE` gibt `NT` mit aus. Gewählt: Knotenliste statt `*TEMPERATURE, FILE=….frd` (ccx-Probe P5, Doku 60 § 7), weil
Hilfsknoten der Federn und die Knotenkopien des Vorspannschnitts sonst fehlen. ΔT je Bauteil (`*TEMPERATURE NT<k>`) entfällt, wenn ein
berechnetes Feld vorliegt (`InpSchreiber.dt_ignoriert` → Hinweis im Ergebnis). Fehlt α bei ΔT ≠ 0 → `AuftragFehler`. Ergebnis und
Hinweis: `rechnung._waerme_dehnung_hinweise`. Validierung TH7/TH8 (Doku 30), Tests `tests/test_tm4.py`, `tests/test_tm4_bericht.py`.

### 13.3 Strahlung, Wärmequelle im Bauteil, Werkstoffgrenze (TM6, v5.3.31; Doku 60 § 4.7)

`WaermeSchreiber.schreibe` (praezise/waerme.py) erweitert die Eingabedatei der Wärmerechnung:
* **Strahlung** (Art `strahlung`, Wert ε, T∞): `*RADIATE` mit `<Element>, R<Seite>, T∞, ε` je Elementseite der Fläche und – einmal vor dem Schritt –
  `*PHYSICAL CONSTANTS, ABSOLUTE ZERO=-273.15, STEFAN BOLTZMANN=5.670e-11` (mW/(mm²·K⁴), Temperaturen in °C). Das Etikett `R<Seite>CR` aus dem
  Konzept (Doku 60 § 4.2) liefert ohne Hohlraumdefinition dasselbe Feld (Probe: 242,541 °C in beiden Fällen); gewählt ist `R<Seite>`, weil `CR` für die
  Hohlraumstrahlung steht, die das Programm nicht rechnet. Die Handrechnung trifft es auf 2·10⁻⁶ (TH10).
  CalculiX iteriert die Nichtlinearität selbst, der Schritt bleibt `1., 1.`. Bilanz: `waermebilanz.strahlung_strom` = −ε·σ·∫(T_K⁴ − T∞_K⁴)dA.
  Strahlung bestimmt die Temperatur (Befund „Temperatur oder Konvektion (oder Strahlung)“), das Feld ist nichtlinear
  (`feld_massstab(…, linear=False)`: Lastschritte mit anderen Faktoren rechnen ein eigenes Feld).
* **Wärmequelle** (`auftrag.waerme_quellen` [[Bauteil, mW]], `quellen_im_lastfall`: nur im letzten Lastschritt): `*DFLUX` mit `T<Bauteil>, BF, P/V`
  auf der Elementgruppe des Bauteils, V aus den Eckknoten der Tet10 (`_volumen`). Bilanzzeile „Wärmequelle …“ (+ = zugeführt, `teil`).
  **CalculiX liefert die Reaktion (`RFL`) der festgehaltenen Knoten ohne deren Quellanteil**; `_quellast` berechnet ∫N·q dV je Knoten (Ecke −V/20,
  Kantenmitte V/5) und die Bilanz der Temperaturflächen zieht ihn ab (`korr_mw`) – vorher 3,3 % Abweichung bei TH11, jetzt 1·10⁻⁵ %.
* **Werkstoffgrenze** (`Werkstoff.t_max`): nach dem Lesen `grenz_pruefung` (größte Knotentemperatur je Bauteil gegen T_max, Ort in Modellkoordinaten,
  Anteil der Knoten darüber) → `waermebilanz["grenzen"]` und ein Hinweis je Bauteil in `waermebilanz["hinweise"]` (Meldungen des Ergebnisses).
Validierung TH10/TH11 (Doku 30), Tests `tests/test_tm6.py`.

**EF1 (v5.3.99) Voranschläge:** FHG = gleichmäßiges Netz × Verfeinerungsfaktor (Kontakt 20, sonst 5), Zeit mit Kontakt = Netz 3,5·10⁻⁴ s/FHG + 26 Iterationen × 2,2 s·(FHG/80 000)^1,75; gemessen Spindel Exact Grob 291 732 FHG, 46 Iterationen à 22 s (ccx 1 015 s); Grenze: Grob bei Gewinden/Kontakt Faktor 3 zu klein. Details Doku 33 „## EF1“.
