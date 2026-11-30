# 45 – Konvergenzstudie (Kern, ab v4.3.0, Paket C1)

[← Hauptdokument](00_INDEX.md)

Beantwortet „ist das Netz fein genug?“: dieselbe Aufgabe wird mit 2–3 Auflösungen gerechnet (über die Python-Schnittstelle,
Doku [37](37_python_schnittstelle.md), also wie im GUI), je Größe ausgewertet und eingestuft. Der Kern ist `src/postprocessing/konvergenz.py`;
die Oberfläche (Dialog, Diagramm, Auswertungsbaum, Empfehlung per Klick) steht seit C2 im Abschnitt „Oberfläche“.

## Schnittstelle (`konvergenz.py`)

```python
from src.fem_api import Projekt
from src.postprocessing import konvergenz as KV
p = Projekt("halter.json")
print(KV.plan(p, stufen=3, faktor=1.5))              # Voranschlag: Auflösung, Voxel, GPU-Bedarf, Dauer, passt
S = KV.studie(p, stufen=3, faktor=1.5, groessen=[KV.maximum(), KV.punkt([0, 0.5, 0.5], "Spannung XX (MPa)")],
              abbruch=lambda: False, melde=print)
print(S.text()); S.empfehlung; S.to_dict()           # to_dict: JSON (Auswertungsbaum, Projekt)
```

| Funktion | Wirkung |
|---|---|
| `studie(projekt, stufen=3, faktor=1.5, groessen=None, aufloesung=None, abbruch=None, melde=None, pruefen=True, p_annahme=None, gci_tol=0.05)` | rechnet grob → fein; die **feinste** Stufe ist die eingestellte Auflösung (`projekt.aufloesung`) bzw. `aufloesung`, die gröberen sind `aufloesung / faktor^k`. Das Fenster steht danach auf der feinsten Stufe. → `Konvergenzstudie` |
| `plan(projekt, stufen, faktor, aufloesung)` | Voranschlag je Stufe aus der Modellprüfung (`Projekt.vorschau`: `gpu_bedarf`, `zeit_schaetzen`); `passt` = feinste Stufe ≤ freier GPU-Speicher (darüber lehnt `src/preflight.py` ab), `knapp` = über 85 % (dort warnt sie) |
| `maximum(feld)`, `punkt(ort, feld)`, `max_verschiebung()`, `reaktionen()` | Größen: Maximum mit **Ort** (je Stufe in `orte`, `ort_wanderung_mm`), Wert an einem Punkt (Modellsystem), größte Verschiebung, Summe der Beträge der Lagerreaktionen (nur feste Lager melden Reaktionen, sonst „nicht auswertbar“, zählt nicht) |
| `auswerten_reihe(h, f, …)` | die Auswertung einer Wertereihe allein (testbar ohne GPU) |
| `empfehlung(projekt, S)` | `art` = `keine`, `aufloesung` (Auflösung, Voxel, `gpu_bedarf`, `gpu_frei`, `dauer_s`, `passt`), `submodell` (`kasten` im Modellsystem, `submodell_aufloesung`; aus `MainWindow._submodel_proposal`) oder `singularitaet` |

**Abbruch (K1):** `abbruch()` wird bei jeder Fortschrittsmeldung des Solvers gefragt (`Projekt.loese(abbruch=…)` hängt sich in
`SolveProgress._abbruch_pruefen`); True beendet die laufende Rechnung wie „Rechnung abbrechen“ → `fem_api.Abgebrochen` →
`StudieAbgebrochen` (`.studie` = Teilstudie, kein halbes Ergebnis im Fenster).

**Zusätze in `fem_api.py`:** `Projekt.aufloesung`, `Projekt.vorschau(aufloesung)`, `loese(abbruch=…)`, `Abgebrochen`.

## Auswertung je Größe (`auswerten_reihe`)

Voxelgrößen h₁ < h₂ < h₃ (tatsächliche Kanten `w.pitch`), Werte f₁ (fein) … f₃ (grob), ε₂₁ = f₂ − f₁, ε₃₂ = f₃ − f₂.

* **Alle Stufen gleich** (Spanne ≤ 0,5 %, `GLEICH_TOL`; Rauschen der Randschicht): „konvergiert“, Extrapolation = Wert.
* **Vorzeichenwechsel** (ε₂₁·ε₃₂ ≤ 0): „nicht monoton“, nur Spanne.
* **Quotient q = |ε₂₁/ε₃₂| ≥ 1** (Änderungen werden nicht kleiner): wächst der Wert, ist die Größe ein Spannungsmaximum und meldet die
  Ergebnisanalyse das Maximum an einer Singularität (`maximum_singular`, oder `innenkante`/`kleiner_radius`/`lagerkante`/`punktlast` als
  Warnung, `result_warnings`) → **„Singularität, nicht konvergiert“** (Band nach oben offen). Sonst „nicht konvergiert“, mit Text
  „Kerbradius grob aufgelöst, vor dem asymptotischen Bereich“, wenn `radius_grob` gemeldet wurde, sonst mit dem Hinweis auf eine
  vermutete Singularität. Keine Extrapolation.
* **q < 1:** beobachtete Ordnung p nach Celik et al. (Fixpunktiteration, auch bei ungleichen Verhältnissen r₂₁ ≠ r₃₂);
  p < 0,5 → „monoton, aber langsam“ ohne Extrapolation; sonst p_eff = min(p, 4), Richardson f_ext = f₁ + (f₁ − f₂)/(r₂₁^p − 1)
  und GCI nach Roache (Fs = 1,25): GCI = Fs·|(f₂ − f₁)/f₁|/(r₂₁^p − 1), Band f₁·(1 ± GCI). GCI ≤ 5 % → „konvergiert“, sonst
  „monoton, aber langsam“ (mit Extrapolation und Band).
* **Zwei Stufen:** „nur zwei Stufen“ (Richtung, Differenz), keine Ordnung; mit `p_annahme` Extrapolation und GCI mit Fs = 3.
* NaN (Punkt außerhalb des Materials) oder Verhältnis h₂/h₁ < 1,05 → „nicht auswertbar“.

Literatur: Roache, *Perspective: A Method for Uniform Reporting of Grid Refinement Studies*, J. Fluids Eng. 116 (1994);
Celik et al., *Procedure for Estimation and Reporting of Uncertainty Due to Discretization in CFD Applications*, J. Fluids Eng. 130 (2008).

## Empfehlung

* alle Größen konvergiert → „Auflösung ausreichend“ (GCI-Höchstwert).
* Singularität → „Keine Verfeinerung hilft“ (Kante ausrunden / Wert in einigen Voxeln Abstand lesen).
* sonst: nötige Auflösung N = N₁·(GCI/5 %)^(1/p), ohne belastbares p N₁·1,5, mindestens N₁·1,25; `Projekt.vorschau(N)` liefert Voxel,
  GPU-Bedarf und Dauer. **„Submodell hier“** (Kasten und Auflösung aus `_submodel_proposal`), wenn ein Kerbradius grob aufgelöst ist
  (`radius_grob`) oder N nicht in den GPU-Speicher passt (> 85 % des freien); sonst „Auflösung auf N erhöhen“.

## Oberfläche (ab v4.3.2, Paket C2)

Ribbon **Auswertung → Konvergenzstudie** (`src/fenster/konvergenz_dialog.py`, `KonvergenzMixin.on_konvergenz`):

1. **Dialog:** Anzahl der Stufen (3 oder 2), feinste Auflösung (Vorschlag: die eingestellte, sonst die größte, die in GPU- und
   Arbeitsspeicher passt), Verhältnis der Stufen. Die Tabelle zeigt je Stufe Auflösung, Voxel, Kante (Anzeigeeinheit), GPU- und
   Arbeitsspeicher, Dauer (`plan`/`Projekt.vorschau`, jetzt auch mit `ram_bedarf`/`ram_frei`); zu teure Stufen stehen rot und werden
   **mit Hinweis übersprungen** (`studie(..., ueberspringen=True)`), nicht stillschweigend abgebrochen. Der freie Speicher wird vor
   jeder Stufe neu geprüft (er sinkt während des Laufs, andere Programme). Größen: Maximum Von-Mises, größte Verschiebung,
   Lagerkräfte, Messpunkte (Pfad Anfang/Mitte/Ende, letzter Sondenpunkt, eigene Punkte mit Feld; Modellsystem, Anzeigeeinheit).
   Option **„Früh beenden“** (Vorgabe an): ändern sich nach der zweiten Stufe alle Größen höchstens um 0,5 %
   (`GLEICH_TOL`), wird die feinere Stufe nicht gerechnet (`frueh_ende=True`, `Konvergenzstudie.frueh_beendet`); das Fenster steht dann
   auf der letzten gerechneten Stufe.
2. **Lauf:** je Stufe das vorhandene Fortschrittsfenster mit „Rechnung abbrechen“ (K1); die Kopfzeile nennt „Konvergenzstudie –
   Stufe i von n: Auflösung …“ (`SolveProgress.studie_info`). Abbruch beendet die Studie ohne Eintrag. `projekt_aus_fenster`
   legt ein `Projekt` um das laufende Hauptfenster (kein zweites Fenster).
3. **Ergebnis:** Fenster mit Diagramm „Wert über Voxelkante“ (Stufen, Extrapolation bei Kante 0, Band nur mit Extrapolation), Werten
   in der Anzeigeeinheit, Einstufung in Worten und Empfehlung mit **einem Klick**: „Auflösung auf N erhöhen“ setzt die Auflösung
   im Hauptfenster; „Submodell hier …“ öffnet den Submodell-Dialog mit dem Kasten und der Auflösung der Empfehlung
   (`on_submodel(vorgabe=(kasten, auflösung))`, Kasten im Modellsystem, Felder in der Anzeigeeinheit). Bei Singularität steht nur die
   Empfehlung, kein Knopf.
4. **Auswertungsbaum:** Zeile „Konvergenzstudie N: Einstufung“ mit Größen, Empfehlung und Doppelklick auf das Diagramm. Die Studien
   stehen als `konvergenzstudien` in der Projektdatei (`_collect_project_data`, Laden baut den Baum neu).

Prüfung (GUI-Teil von `tests/test_konvergenz.py`, echte Mausklicks mit QTest): Dialog mit Voranschlag und Messpunkt, Studie H3
178/267/400 über den Knopf, Baumzeile, Diagramm, „Submodell hier“ (mm und m/GPa), „Auflösung erhöhen“, Doppelklick im Baum, Speichern
und Laden, Abbruch über „Rechnung abbrechen“ am T01-Zugstab; dazu „Früh beenden“ (T01 89/133, 200 nicht gerechnet).

## Fehler, die beim Bau auftraten (alle behoben)

1. **Hänger ohne Bildschirm:** lehnt die Modellprüfung eine Stufe ab (GPU-Speicher), öffnete `_show_error_dialog` ein modales Fenster – die
   Python-Schnittstelle wartete endlos (Stack-Dump mit `faulthandler`: `_show_error_dialog` ← `_preflight_check` ← `on_solve`).
   `Projekt` fängt den Dialog jetzt ab (Meldung, `loese` meldet `RuntimeError` mit dem Text).
2. **Speicher der Vorstufe:** nach der Stufe 533 (3,1 Mio. Voxel) waren nur 5,7 GB frei, die Stufe 800 brauchte 5,8 GB → abgelehnt.
   Vor jeder Stufe gibt `studie` Zwischenspeicher, Ergebnis, Feld-Mapper und Ergebnisfläche der Vorstufe frei und setzt die
   Warp-Pool-Schwelle auf 0; danach läuft 800 (10,24 Mio. Voxel, 54–56 s).
3. **Speicher je Stufe (Q4, v5.0.0):** im Testablauf (T01, dann H3 im selben Prozess) wurde die Stufe 800 trotzdem übersprungen
   (SKIP, „Arbeitsspeicher: ~5,3 GB nötig, frei 5,1 GB“). Ursache: `_speicher_freigeben` setzte nur `computed_results` zurück; das
   Fenster hielt Ergebnisfläche (`solid_result_mesh`), verformte CAD-Fläche (`warped_cad`), `computed_displacements` und das
   Voxelnetz der Vorstufe, `studie` dazu das `Ergebnis`-Objekt der Vorstufe (`e`, `letztes`, mit Feldern und Voxelnetz). Jetzt:
   `_invalidate_results` (wie beim Neu-Voxelisieren), altes Voxelnetz aus der Anzeige, `e = letztes = None` vor jeder Stufe.
   Ist die letzte Stufe zu teuer und wird übersprungen, steht das Fenster danach ohne Netz und Ergebnis (vorher: Netz der Vorstufe
   ohne Ergebnis).

### Speicher je Stufe (Q4, `tests/messung_konvergenz_speicher.py`)

Working Set des Prozesses vor der Rechnung der Stufe (nach der Freigabe der Vorstufe), freier Arbeitsspeicher des PCs dabei
(15,7 GB gesamt, beim Start 7,9 GB frei), Warp-Pool:

| Stelle | vorher | nachher |
|---|---|---|
| vor H3 400 (1,28 Mio.) | 1,17 GB, frei 6,82 GB | 1,08 GB, frei 6,90 GB |
| vor H3 566 (3,52 Mio.) | 1,81 GB, frei 6,19 GB | 1,03 GB, frei 6,96 GB |
| **vor H3 800 (10,24 Mio.)** | **2,93 GB, frei 5,06 GB → übersprungen** | **1,04 GB, frei 6,95 GB → gerechnet** |
| Spitze des Prozesses | 5,96 GB (ohne Stufe 800) | 8,94 GB (mit Stufe 800, 60 s) |

GPU vor jeder Stufe 175–240 MB (Pool 0–65 MB) – schon vorher freigegeben. Große NumPy-Arrays lagen nicht herum (< 0,1 GB); was blieb,
waren VTK-Netze (vor Stufe 3 einer 1,28-Mio.-Vorstufe: 2 × 464 MB `UnstructuredGrid`, 151 MB `PolyData`).
`test_konvergenz` danach 55 PASS (vorher 50 + SKIP), H3 −11,66 / −6,46 / −0,10 %; über den Läufer 126 s, RAM-Spitze 10,0 GB.
**Befund (nicht behoben, nicht Q4):** `resources.ram_bedarf` schätzt für 10,24 Mio. Voxel 5,3 GB, die Stufe braucht über dem Grundbedarf
des Prozesses rund 7,9 GB (≈ 770 Byte je Voxel statt 400) – die Modellprüfung lässt auf einem PC mit weniger freiem Speicher eine Stufe zu,
die dann auslagert.

## Messungen (RTX 3070 Laptop; Einzelheiten Doku [33](33_entscheidungen_messwerte.md))

| Fall | Stufen | Werte | Einstufung |
|---|---|---|---|
| T01 σxx Stabmitte (Soll 100 MPa) | 89 / 133 / 200 (7 050 … 80 000 Voxel, 2 s) | 99,9961 / 99,9972 / 99,9981 | konvergiert, Extrapolation 99,998 |
| T01 u_x am Ende (Soll 0,047619 mm) | dito | 0,047614 / 0,047617 / 0,047615 | konvergiert, Extrapolation 0,047615 |
| H3 Kerbspannung (Soll 30,003 MPa) | 400 / 566 / 800 (1,28 / 3,52 / 10,24 Mio.; 85 s) | 26,505 / 28,064 / 29,974 (−11,7 / −6,5 / −0,1 %) | **nicht konvergiert** (Änderungen 5,6 % → 6,4 %), keine Extrapolation, Empfehlung Submodell |
| H3 | 356 / 533 / 800 | 22,228 / 25,611 / 29,974 | nicht konvergiert (13,2 % → 14,6 %) |
| L-Winkel max σ_vM | 60 / 90 / 135 (23 625 … 272 816 Voxel, 5 s) | 214,45 / 233,59 / 262,94 | **Singularität** (Hinweise `innenkante`, `maximum_singular`), keine Zahl |
| L-Winkel max \|u\| | dito | 0,08854 / 0,08803 / 0,08895 | nicht monoton, Spanne 1,03 % |
| H3 | 200 / 400 / 800 (Faktor 2) | 18,524 / 26,505 / 29,974 | „monoton, aber langsam“: p = 1,20, Extrapolation 32,64 (**+8,9 %** gegen Heywood), GCI 11,1 %, Band 26,64 … 33,31 (enthält den Sollwert) |

**Befund H3:** Bei höchstens 8 Voxeln über den Kerbradius liegen alle Stufen vor dem asymptotischen Bereich (Fehler −39 … −0,1 %, nicht ∝ hᵖ);
die Richardson-Extrapolation überschießt (+8,9 %) oder wird verweigert. Die ursprünglich erwartete „Extrapolation innerhalb ±5 % des
Sollwerts“ ist ehrlich **nicht** erreichbar, ohne eine Konvergenz vorzutäuschen. Die Studie sagt hier, was stimmt: nicht konvergiert →
Submodell. Der Test prüft entsprechend (Abschnitt Prüfung). Der Sollwert −0,1 % der feinsten Stufe ist ein Treffer, kein Konvergenznachweis.

## Prüfung

`tests/test_konvergenz.py` (in der Suite): Auswertung an synthetischen Reihen (p = 2 und 1,5, ungleiche Verhältnisse, langsam, nicht monoton,
Singularität mit und ohne Hinweis, fallend, gleich, zwei Stufen, NaN, zu ähnliche h); T01 (σxx, u_x, größte Verschiebung, Maximum, Empfehlung
„ausreichend“); Abbruch über das Flag; H3 (feinste Stufe ±5 %, nicht „konvergiert“, keine Extrapolation außerhalb ±5 %, Empfehlung Submodell);
L-Winkel mit scharfer Innenkante (Maximum wächst, Einstufung „Singularität“, keine Zahl, Verschiebung konvergiert, Empfehlung
„Singularität“).
