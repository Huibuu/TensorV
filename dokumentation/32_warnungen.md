# 32 – Hinweise und Warnungen zum Ergebnis (Singularitäten, Gültigkeit, Kontakt)


*Einheiten (ab v4.2.28, R2):* Alle Werte in den Hinweistexten (MPa, mm, mm², N) stehen im gewählten Einheitensystem
(`result_warnings._v`; im Standardsystem Text unverändert). Die Modellprüfung (`preflight`) nennt Abstände und E ebenso.
[← Hauptdokument](00_INDEX.md)

Umsetzung der Punkte 1.3, 1.4 und 1.6 des Ausbauplans ([31](31_ausbauplan_genauigkeit.md), Phase 1 „Prüfen und
Vertrauen“), Branch v3.5.0-warn. Die Hinweise ändern **kein** Ergebnis; sie sagen, wo ein angezeigter Wert kein
belastbarer Festigkeitswert ist oder das Modell nicht mehr gilt.

Dateien:
- `src/geometry/singularities.py` – Innenkanten aus der B-Rep (neu);
- `src/postprocessing/result_warnings.py` – Bewertung und Texte (neu);
- `src/physics/contact.py` – roher Kontaktdruck, Breite der Kontaktzone;
- `src/physics/solver.py` – nur zwei Ausgabefelder;
- `src/physics/field_mapping.py` und `src/postprocessing/result_snapshot.py` – Kontaktdruck roh auf der CAD-Fläche bzw. in den Varianten;
- `src/main.py` – Werkstoffdialog, Anzeige.

## 1. Was gemeldet wird

| Art (`kind`) | Stufe | Bedingung | Text sinngemäß |
|---|---|---|---|
| `maximum_singular` | Warnung | Das Von-Mises-Maximum liegt näher als `NEAR_MAX_VOXELS` (3) Voxel an einer der folgenden Stellen | Wert ist netzabhängig; zusätzlich: größte Spannung außerhalb aller markierten Stellen (Abstand > `EXCLUDE_VOXELS` = 3 Voxel) |
| `innenkante` | Warnung, wenn das Maximum dort liegt, sonst Hinweis | scharfe Innenkante (Knick ≥ `SHARP_ANGLE_DEG` = 15°, einspringend) und σ_vM in 1,5 Voxeln ≥ `REL_STRESS` (50 %) des Maximums | Kerbe mit Radius 0, Wert steigt mit jeder Verfeinerung; Radius modellieren |
| `kleiner_radius` | wie oben | konkave Zylinder-/Torusfläche mit Radius < `SMALL_RADIUS_VOXELS` (1) Voxel | Radius vom Gitter nicht aufgelöst, wirkt wie scharf; ≥ 3–4 Voxel über den Radius |
| `lagerkante` | wie oben | Rand eines starren Lagers: „Fest“, „Scharnier“, **Gelenk Punkt/Achse** und **Zylindrisch** (ab zwei gesperrten Richtungen) am ganzen Rand; **Gleitend/Symmetrie** und Zylinderlager mit einer gesperrten Richtung (ab v4.2.13) nur an Rändern, an denen die Nachbarfläche nicht rechtwinklig steht (rechtwinklig = Symmetrieebene, die Fläche setzt sich gespiegelt fort, keine Singularität); elastisch gebettet nie | Sprung fest → frei ist eine Singularität; erste Voxel am Lagerrand nicht bewerten |
| `punktlast` | Warnung (immer) | Kraft-/Verschiebungsfläche < `SMALL_LOAD_VOXEL_FACES` (4) Voxelflächen; Schraubenvorspannung ausgenommen | wirkt fast wie eine Punktlast; in einigen Voxeln Abstand gilt das Ergebnis (Saint-Venant) |
| `streckgrenze` | Warnung | Werkstoff mit Streckgrenze Re und σ_vM **außerhalb** der singulären Stellen > Re (je Bauteil) | Werkstoff fließt, linear-elastische Rechnung gilt dort nicht |
| `streckgrenze_singular` | Hinweis | Re nur **an** singulären Stellen überschritten | örtliches Fließen an Kerben meist zulässig; Radius modellieren oder Kerbspannungskonzept |
| `grosse_verformung` | Warnung | u_max > `LARGE_DISP` (5 %) der Bauteilgröße (Raumdiagonale des Hüllquaders, je Bauteil) | geometrisch linear vorausgesetzt; Versteifung durch Zug, Beulen nicht erfasst |
| `kontakt_schmal` | Hinweis | geschlossene Kontaktzone schmaler als `CONTACT_MIN_VOXELS` (10) Voxel | Spitzendruck ungenau (Hertz +5 … +10 %), Kontaktkraft stimmt; geglättet und roh genannt |
| `stabilisierung` | Warnung (ab v3.9.0, Roadmap A4) | Bauteil ohne eigenes Lager (nur über Kontakt gehalten): Summe der Stabilisierungs-Federkräfte > `STAB_REL` (0,1 %) der Last (Summe der Beträge der Knotenlasten bzw. der Kontakt-Normalkräfte) | Kontakt hält das Bauteil nicht in allen Richtungen; Verschiebungen und Spannungen unzuverlässig; Lager ergänzen oder Verbund-/Reibkontakt |
| `lastverteilung` | Hinweis (ab v3.11.0) | Punkt- oder Kantenlast (`load_point`/`load_edge`) | über 2,5 Voxel verteilt; Spannungen im Umkreis und einige Voxel daneben nicht bewerten (Saint-Venant); Markierung an der Laststelle bzw. entlang der Kante |
| `lager_schraeg` | Hinweis (ab v3.10.0) | Lager auf gekrümmter Fläche (nicht eben). Ab v3.13.1 **jede** gekrümmte Fläche; v3.10.0–v3.13.0 nur, wenn die Achse (kleinster Eigenvektor von Σ a n nᵀ) mehr als 5° schräg zum Gitter lag | Einspannspannungen streuen von Punkt zu Punkt (Validierung H4: Mittel −1,7 %, Einzelpunkte bis −9 %), beim Verfeinern langsam besser; Mittelwerte zuverlässiger, Spitzen per Submodell. Bis v3.12.0 riet der Text zum achsparallelen Ausrichten – nach Messung v3.12.1 falsch: dasselbe Rohr achsparallel streut am Umfang sogar stärker (bis −14 %, [33](33_entscheidungen_messwerte.md)); deshalb meldet der Hinweis ab v3.13.1 auch achsparallele gekrümmte Lager (mit Zustimmung des Nutzers; Testerwartung „0°: kein Hinweis“ → „0°: Hinweis“). Geprüft: H4 und T09 gemeldet, H1, C1, C2, T03, T04 (ebene Lager) nicht; Test „Gekrümmtes Lager 0°/30° schräg“, „Ebenes Lager (auch schräg): kein Hinweis“ |
| `radius_grob` | Warnung, wenn das Maximum (ohne Singularitäten) dort liegt, sonst Hinweis (ab v3.7.1) | konkave Zylinder-/Torusfläche mit Radius zwischen 1 und `COARSE_RADIUS_VOXELS` (8) Voxeln und σ_vM dort ≥ 50 % des Maximums | keine Singularität, aber die Kerbspitze wird unterschätzt (Validierung: 4 Voxel −13 %, ab 8 Voxeln ±2 %; H3 mit 8 Voxeln +0,05 %); zählt **nicht** zu den singulären Stellen, das „Maximum ohne Singularitäten“ bleibt dort. Ab v4.2.8 nennt der Text als Abhilfe das **Submodell**; der Hinweis trägt `radius` und `center` (höchste Spannung am Radius), daraus schlägt der Submodell-Dialog Kasten und Auflösung vor ([38](38_submodell.md)) |

Die Grenzwerte sind Konstanten am Anfang von `result_warnings.py`. Begründung für 3 Voxel bei „Maximum liegt an“: Am
Testwinkel (Voxel 1,33 mm) lag das Maximum 2,6 Voxel neben der scharfen Innenkante. Auf dem Voxelgitter sitzt die
Spitze einer singulären Stelle typischerweise 2–3 Voxel daneben, weil die Spannungsrückgewinnung über einige Voxel mittelt.

## 2. Erkennung der Innenkanten (`singularities.concave_features(shape, h)`)

Aus der B-Rep (OCP), nicht aus der Triangulierung. Die Triangulierung würde Radien in Stufen zerlegen und je nach
Tessellierung Fehlalarme liefern.

* Kanten mit genau zwei angrenzenden Flächen. Nähte geschlossener Flächen (beide Seiten dieselbe Fläche) und
  degenerierte Kanten werden übersprungen. Zuordnung Kante → Flächen über eine `IndexedMap` der Kanten; Python-Hashes
  der OCP-Objekte sind nicht stabil.
* Prüfung an höchstens 5 Stellen der Kante (`_CHECK`: Mitte zuerst, dann 20/80/35/65 % des Parameterbereichs). Ist
  die Kante in der Mitte tangential (Knick < 15°, der Normalfall bei verrundeten Bauteilen), wird sie sofort verworfen.
  Je Prüfstelle:
  - Außennormalen n_A, n_B der beiden Flächen an der Kante (`_normal_on_edge`: uv über die Parameterkurve der Kante in der Fläche, `BRepAdaptor_Curve2d`, keine Projektion; `BRepGProp_Face` je Fläche einmal angelegt; berücksichtigt die Flächenorientierung im Solid);
  - Knick = Winkel zwischen n_A und n_B;
  - Richtung ins Innere von Fläche A: d_A = n_A × t_A, mit t_A der Kantentangente in Laufrichtung der Kante in Fläche A (Material links);
  - **konkav ⇔ n_B · d_A > 0**: Fläche A läuft von der Kante weg auf die Außenseite von Fläche B.
* Kante = scharfe Innenkante, wenn der Median-Knick ≥ 15° ist und mehr als die Hälfte der Prüfstellen konkav sind.
  Erst dann wird die Kante für Markierung und Abstandssuche etwa alle h/2 abgetastet (2…400 Punkte).
* Zusätzlich konkave Zylinder- und Torusflächen (Material außen, Außennormale zur Achse bzw. zum Ringmittelpunkt) mit
  Radius < 1 Voxel.
* **Facettierte STEP-Dateien (ab v4.2.13):** `merge_edge_chains` fasst aneinanderstoßende Innenkanten zu einer Linie zusammen: am
  Knoten wird je Kante die geradeste Fortsetzung gesucht (Richtungswechsel ≤ 35°, `CHAIN_TURN_DEG`), Ecken und Querkanten bleiben
  getrennt. Die Linie trägt `n_edges`, `length` = Summe, `angle_deg` = längengewichtetes Mittel; Titel „… n Kanten zu einer Linie“.
  Test: 18-eckige Tasche → 18 Bodenkanten = 1 geschlossene Linie (50,0 mm), die 18 senkrechten Wandkanten bleiben einzeln (19 statt 36 Einträge).
  Grenze: parallele, nicht verbundene Kanten (die Wandkanten der Facetten) werden nicht gruppiert.
* Ergebnis: Liste `dict(kind, points (k,3), length, angle_deg | radius)`. Je Bauteil und Voxelgröße gepuffert
  (`MainWindow._singularity_cache`). Referenzhalterung (481 Flächen): **0,09 s**. Die erste Fassung (v3.5.0-warn) prüfte jede
  Kante an bis zu 400 Stellen mit Projektion auf die Fläche und brauchte beim ersten Lösen **35 s** – behoben in
  v3.5.0-cpu.

Geprüft (Test): Quader → nichts; Stufe → eine Kante 90°, 20 mm; Bohrung (konvexe Kanten) → nichts; Radius 2 mm bei
Voxel 1 mm → nichts; Radius 2 mm bei Voxel 4 mm → „kleiner Radius“.

## 3. Bewertung (`result_warnings.collect_warnings`)

Eingang:
- unverformte Ergebnisfläche: Punkte, Von-Mises, Verschiebungsvektor, Bauteil je Punkt. In der CAD-Ansicht aus `_cad_result_cache` (`base`, `surf`); sonst die Knoten des Voxelnetzes.
- CAD-Formen, Werkstoffe je Bauteil, Randbedingungen, Voxelkante h (`get_voxel_spacing`, nicht `pitch`), Kontaktergebnis.

1. **Kandidaten:**
   - Innenkanten und kleine Radien aller Bauteile;
   - Ränder fester Lager: Randlinien des vereinigten `face_mesh` der Randbedingung, `clean` + `extract_feature_edges(boundary_edges=True)`, auf h/2 verdichtet;
   - kleine Lastflächen (`face_mesh.area`).
2. **Spannung je Kandidat:** größtes σ_vM der Flächenpunkte im Abstand 1,5 h. „Maximum liegt dort“, wenn das globale Maximum näher als 3 h liegt.
   Suche (`_near_points`): KD-Baum über die wenigen Kandidatenpunkte, Flächenpunkte vorher auf den erweiterten
   Hüllquader der Kandidaten beschränkt; ein Flächenpunkt zählt für die nächste Stelle (v3.5.0-cpu; vorher Baum über
   alle Flächenpunkte, Referenzhalterung,6 s nur für den Aufbau).
3. **Relevant:** Punktlast immer; sonst wenn das Maximum dort liegt oder σ ≥ 50 % des Maximums. Nicht relevante Innenkanten (z. B. eine Kante weit weg von jeder Last) werden nicht gemeldet.
4. **Maximum ohne Singularitäten:** alle Flächenpunkte näher als 3 h an einer relevanten Stelle ausgeblendet. Dieser Wert wird bei „Maximum an Singularität“ genannt und für die Streckgrenzen-Prüfung verwendet.
5. **Gültigkeit je Bauteil:** Re (falls angegeben) gegen das Maximum mit und ohne Singularitäten; u_max gegen 5 % der Bauteilgröße.
6. **Kontakt:** je Kontaktdefinition `summary[i]["width"]` gegen 10 h.

Rückgabe: `(Liste der Hinweise, features)`; jeder Hinweis
`dict(kind, level "warnung"|"hinweis", title, text, lines [(k,3) …], points (k,3))`.

## 4. Streckgrenze (1.4)

* Werkstoffdialog: Feld „Streckgrenze Re/Rp0,2 (MPa)“, optional (leer = keine Prüfung). Die Werkstoffliste füllt typische Mindestwerte vor; der Tooltip weist auf das Datenblatt hin. Spröde Werkstoffe (v4.2.25): Rm statt Re, Bewertung nach S1 (Ampel, Festigkeitsauswertung); die Von-Mises-Warnung „Streckgrenze“ entfällt dort; stattdessen (v4.2.28, O5) prüft `collect_warnings` die größte Hauptspannung S1 gegen Rm: Warnung „Zugfestigkeit überschritten“ (auch abseits singulärer Stellen) bzw. Hinweis „Rm nur an singulären Stellen überschritten“ (Art `zugfestigkeit`, `zugfestigkeit_singular`; S1 je Punkt über den Parameter `s1`, `MainWindow._warning_s1`).

  | Werkstoffgruppe | Re (MPa) |
  |---|---|
  | S235 | 235 |
  | Werkzeugstahl | 700 |
  | Edelstahl | 210 |
  | Aluminium Standard / 7075 | 160 / 430 |
  | Ti-6Al-4V | 830 |
  | Kupfer / Messing | 60 / 200 |
  | Grauguss | 150 (Festigkeitskennwert, spröde) |
  | Kunststoffe | 10–95 (Streck- bzw. Zugfestigkeit) |

* Gespeichert als Schlüssel `"Re"` im Werkstoff-Dict (`material`, `part_materials[i]`) und damit automatisch im Projekt
  (`_collect_project_data`), in der `aufbau.json` der Varianten und beim Laden. Ein leeres Feld entfernt `"Re"`.
  Ältere Projekte haben kein `"Re"` – dann gibt es keine Prüfung.
* Geprüft wird Von-Mises gegen Re. Für spröde Werkstoffe (Grauguss, PMMA) ist das nur ein grober Anhalt; dort ist die
  Vergleichsspannung GDH bzw. die größte Hauptspannung aussagekräftiger.

## 5. Kontaktdruck roh und geglättet (1.6)

* `ContactModel.raw_pressure()`: ab v3.7.0 der Knotendruck (Normalkraft / Knotenfläche der Kopplung je Knoten), mit
  den Kopplungsgewichten an die Punkte gebracht – identisch mit dem angezeigten Kontaktdruck, weil seit der Kopplung je
  Knoten nichts mehr geglättet wird ([25](25_kontakt.md) § 7, § 13). Bis v3.6: Normalanteil der Punktkraft /
  Punktfläche ohne L2-Glättung; zeigte das Schachbrett der überbestimmten Punkt-Kopplung (Spitzen bis +870 %). Die
  Kraftsumme ist identisch (Test: 10 000,00 N = Normalkraft). Die Umschaltung roh/geglättet bleibt für alte Varianten
  und zum Vergleich erhalten.
* `ContactModel._closed_width(m, press)`: Breite der geschlossenen Zone je Kontaktdefinition.
  - Punkte mit geglättetem Druck > 1e-3·Maximum;
  - in die mittlere Tangentialebene projiziert, kurze Hauptachse (SVD);
  - Ausdehnung zwischen den 0,5-%- und 99,5-%-Quantilen plus ein Punktabstand (√ mittlere Punktfläche).
  - Linien-/Hertz-Kontakt: Breite 2b; Kreisfläche: Durchmesser. Test: Block 10 × 10 mm → 10,1 mm bei Voxel 1 mm.
* `summary()` je Kontakt zusätzlich: `max_pressure_raw`, `width` [mm].
* Solver-Ausgabe (nur diese zwei Zeilen in `solver.py`, im Block `if cm is not None:`):
  - `out["contact"]["pressure_raw"]`;
  - `out["nodal_contact_pressure_raw"]` (Knotenfeld wie beim geglätteten Druck).
* Anzeige: Ergebnisart **„Kontaktdruck roh (MPa)“** (in `EXTRA_NODAL_FIELDS` und `CONTACT_RESULT_NAMES`, erscheint nur
  mit Kontakt). Damit lässt sich in der Ergebnisliste zwischen roh und geglättet umschalten. Auf der CAD-Fläche kommen
  die Werte direkt von den Kontaktpunkten (`field_mapping.CONTACT_FIELDS["pressure_raw"]`).
* Auswertungsbaum je Kontakt: „p_max … MPa (roh …), Breite … mm = … Voxel“.
* Varianten (Format 2) speichern `pressure_raw` mit (`result_snapshot._CONTACT_KEYS`). Das Knotenfeld wird ohnehin
  automatisch als nicht ableitbares Feld gespeichert ([15](15_varianten_vergleich.md)).
* Wichtig ([31](31_ausbauplan_genauigkeit.md) § 3): Roh ist **ehrlicher, nicht genauer**. Beim Hertz-Fall liegt p₀
  schon interpoliert etwas zu hoch, roh etwas höher (v3.7.0, K4/300: +2,4 % bzw. +3,6 %; bis v3.6: +6,6 % bzw. bis
  +870 %; Test Blöcke bis v3.6: roh 108,1, geglättet 101,2, Soll 100 MPa).

## 6. Anzeige (`main.py`)

| Element | Zweck |
|---|---|
| `_run_solve` | ruft vor dem Solver `_clear_result_warnings()` und nach `update_results_visualization` (Phase „Hinweise zum Ergebnis“ in der Zeitbilanz) `_update_result_warnings()` auf; die Statuszeile nennt die Anzahl der Hinweise |
| `_update_result_warnings()` | Fläche (`_warning_surface`), Voxelkante, Merkmale aus dem Puffer, `collect_warnings`; Baum: „⚠ Hinweise zum Ergebnis (n, davon k Warnungen)“ mit je einem Eintrag (⚠ Warnung / ℹ Hinweis, Tooltip = Text, Daten `result_warnings_<i>`); Fehler in der Auswertung werden nur gemeldet, nie das Ergebnis verhindert |
| `_draw_result_warnings(highlight)` | Markierungen in der **unverformten** Lage: Linien als orange Röhren (`WARNING_COLOR`), Punkte als orange Kugeln; der angeklickte Hinweis gelb und dicker. Actor-Schlüssel `"warnings"`, nur im Tab Auswertung sichtbar, Schnittebene wird übernommen |
| `_on_eval_selection` | Klick auf einen Hinweis im Auswertungsbaum → hervorheben, Text in die Statuszeile |
| Checkbox „Hinweise zum Ergebnis in der Ansicht markieren“ | Markierungen ein/aus (Standard an) |
| `_clear_result_warnings()` | Baum und Markierungen leeren; auch bei „Neu“ (`result_warnings = []`, `_singularity_cache = None`) |
| `_re_text(mat)` | Streckgrenze als Text für den Dialog |
| `kontakt_unwirksam_text()` / `_kontakt_unwirksam_pruefen()` (KT3, N91) | Kontaktgröße gewählt, aber nichts zu zeigen: ohne Kontaktpunkte „Kein Kontakt wirksam – … keine Kontaktfläche gefunden“ (alle Kontaktgrößen); Kontakt im Schritt offen (Druck/Reibspannung < `KONTAKT_NULL_MPA` = 1 Pa, kein Punkt geschlossen) „Kein Kontakt wirksam in diesem Schritt“ (Druck, Reibspannung, Status; der Spalt bleibt ein Bild). Text oben im Bild, Skala fest 0…1 mit Titel „kein Kontakt wirksam“ statt Rauschen (vorher Max 4,0e−105 MPa) |

**Verformte Lage (ab v4.2.13):** Die Markierungen werden um `Überhöhung · u` verschoben (Verschiebung einmal je Zeichnen an den Punkten interpoliert, `_warning_displacement`; Liste `_warn_marker`); `_set_deformation_factor` setzt sie bei jeder Änderung der Skalierung/Animation neu (`_move_warning_markers`, nur Punktverschiebung). Überhöhung 0 = unverformte Lage.

## 7. Tests (`tests/test_warnungen.py`)

* **Geometrie:** Quader, Stufe, Bohrung, Radius 2 mm bei Voxel 1 und 4 mm (siehe § 2).
* **Echte GUI** (offscreen): Winkel 80 × 20 × 40 mm mit scharfer Innenkante, festem Lager an der Rückseite, 200 N am
  Ende und einem Zapfen r = 0,6 mm mit 5 N (Voxel 1,33 mm). Erwartet und geprüft:
  - Innenkante am Winkel, Lagerrand, kleine Lastfläche;
  - Maximum an Singularität mit Wert außerhalb;
  - keine Streckgrenzen-Warnung bei Re = 235 MPa;
  - genau ein Baumeintrag mit allen Hinweisen;
  - Markierungen gezeichnet und abschaltbar;
  - Klick zeigt den Text;
  - Re im Projekt gespeichert.
* **Streckgrenze und Verformung:** Re = 1 MPa → Streckgrenze überschritten, neue Rechnung ersetzt die alten Hinweise;
  E = 10 MPa → große Verformung; ohne Re keine Prüfung.
* **Kontakt** (Solver direkt, zwei Blöcke reibungsfrei unter 10 kN):
  - Kraftsumme roh = Normalkraft;
  - Knotenfeld roh vorhanden;
  - Maximum roh ≥ geglättet;
  - Breite 10 mm ± 1 Voxel;
  - kein Hinweis bei breiter Zone; bei 3 Voxeln Breite Hinweis mit roh/geglättet.
* **Stabilisierung** (ab v3.9.0): Block B ohne eigenes Lager reibungsfrei auf A. Nur senkrechte Last → Federkraft
  0,002 N von 10 kN, kein Hinweis; zusätzlich 100 N quer → die Federn tragen 100 N (1 %), Warnung „Bauteil nicht
  ausreichend gehalten – B“.

## 8. Grenzen und offene Punkte

* Erkennung aus CAD-Kanten ist nicht perfekt:
  - Innenkanten zwischen Freiformflächen mit wechselnder Konkavität werden nach Mehrheit der Abtastpunkte bewertet;
  - Kerben aus vielen kleinen Facetten (STL-artige STEP-Dateien) liefern viele kurze Kanten.
* Lagerkanten: siehe Tabelle (fest, Gelenk, Zylinder; Gleit-/Symmetrielager nur an nicht rechtwinkligen Rändern, dafür braucht der Hinweis die B-Rep des Bauteils). Ein starres „Verschiebung Vektor“-Lager wird als Lastfläche
  behandelt (Punktlast-Prüfung), nicht als Lagerrand.
* Die Relevanz hängt am Von-Mises-Feld. Bei Bauteilen mit sehr kleiner Spannung überall wird trotzdem nach der
  50-%-Regel gemeldet; der Text nennt die Spannung.
* Kontaktbreite (`ContactModel._closed_width`): ebene Zonen wie bisher (kurze Hauptachse in der Tangentialebene). Ab v4.2.13 für um eine Achse gekrümmte Zonen (Mittel der Einheitsnormalen < 0,95, `RING_CURVED_NORMAL`; Bolzen in Bohrung, Halb- oder ganzer Ring) `_ring_width`: Achse = Richtung kleinster Streuung der Normalen, Breite = kleinere von axialer Ausdehnung und Bogenlänge (Kreisanpassung, größte Winkellücke abgezogen) + ein Punktabstand. `tests/test_kontaktbreite.py`: Halbzylinder axial 6 mm → 6,5 mm; Bogen 180° axial 40 mm → 31,5 mm (vorher 20,5 mm = Sehne 2R); Ring axial 5 mm → 5,5 mm; Halbzylinder um schräge Achse → 7,5 mm (je + ein Punktabstand 0,5 mm). Nur an synthetischen Zonen geprüft, nicht an einem Bolzenfall der Suite.

## 9. Prüfung der Hinweise an den Validierungsfällen (v3.7.1)

Die Suite (`validation/run_validation.py`) ruft nach jeder Rechnung dieselbe Auswertung wie die App auf und schreibt die
Hinweise je Fall in `REPORT.md` („Hinweise der App je Fall“), außerdem je Spannungs-Messgröße den Fehlerschätzer.
Abgleich mit den Abweichungen (Toleranz ±5 %, Suite vom 08.10.2026, 319/324):

| Fall | Abweichung | Hinweis | Bewertung |
|---|---|---|---|
| H3 kleines Loch (Radius 4 Voxel) | −12,9 % | `radius_grob` (Warnung, Maximum dort) | richtig gemeldet |
| H5 Dünnwandrohr (Wand 3 Voxel) | +7,1 / +6,1 % | `wandstaerke` | richtig gemeldet (ab v4.2.8 auch mit 4 Voxeln, Empfehlung 5 Voxel) |
| H4 schräge feste Einspannung | −8,8 % | `lager_schraeg` (ab v3.10.0; vorher keiner) | richtig gemeldet (bis v3.9.0 **nicht erkannt**) |
| K4 Hertz, Maximum unter der Fläche | +9,8 % | keiner | richtig: Grenze des Testfalls (Block zu klein), nicht des Netzes – Nachrechnung mit 5 Mio. Voxeln +9,3 %; Block 80 × 40 / 120 × 60 bei gleicher Voxelkante +5,2 / +3,6 % (v4.2.8) |
| C1, H1, K5, K6, T02, T06, T08 (in Toleranz) | – | `maximum_singular` + `lagerkante` | richtig: das Maximum liegt dort wirklich an einer festen Einspannkante; die Messpunkte liegen abseits |
| übrige 15 Fälle | in Toleranz | keiner | richtig |

Fazit: `radius_grob` und `wandstaerke` treffen genau die Fälle mit echtem Auflösungsfehler, ohne Fehlalarm in den
übrigen Fällen. (Die später hinzugekommenen schrägen Fälle H6/H8 lösten `wandstaerke` bis v4.2.7 fälschlich aus –
Treppenecken als Schein-Mittelfläche; seit v4.2.8 zählt der Volumenanteil, Schwelle 5 Voxel, kein Fehlalarm unter den
28 Fällen, [33](33_entscheidungen_messwerte.md) Paket G2.) Das Lager auf einer schrägen gekrümmten Fläche (H4) wurde bis v3.9.0 nicht erkannt; seit v3.10.0 meldet
es `lager_schraeg`; ab v3.13.1 auch T09 (gleiches Rohr achsparallel – dort streut die Einspannung am Umfang bis −14 %,
der Validierungsfall misst nur bei 90° und liegt bei −2,6 %).

**Verworfen – Hinweis aus dem Fehlerschätzer am Maximum** (> 10 %): Am Spannungsmaximum (ohne Singularitäten) zeigt der
Schätzer in fast allen Fällen 10–71 %, auch dort, wo das Ergebnis auf 1 % stimmt (T03 41 %, T04 51 %, C2 41 %). Echte
und falsche Meldungen sind nicht zu trennen (H3 echt 15 % – T09 Fehlalarm 15 %; H4 echt 71 % – K5 Fehlalarm 65 %).
Gemeldet hätte er in 12 von 22 Fällen, davon 10 Fehlalarme. Der Schätzer misst den Unterschied zwischen geglätteter und
roher Spannung; an Oberflächen mit Randzellen und an Lagern ist dieser groß, ohne dass die geglättete Spannung falsch
ist. Als Ergebnisfeld („Spannungsunsicherheit“) bleibt er, die Suite notiert ihn weiter je Messgröße.

## 10. Modellprüfung vor dem Lösen („Preflight“, v4.2.1, P3B)

Datei `src/preflight.py`, `pruefe_modell(window)` → Liste `{level, title, text, bc_key}` (Format wie
`results["model_warnings"]`, zusätzlich Stufe `fehler`). Rein lesend, ohne Qt-Aufrufe, ohne Rechnung; läuft **vor** dem
Lösen und ergänzt die Modellwarnungen des Solvers (gleiche Titel bei „Bauteil ohne Voxel“).

| Titel | Stufe | Bedingung |
|---|---|---|
| Kein Modell / Keine Randbedingung | fehler | kein CAD / weder aktives Lager noch Last noch Schwerkraft |
| Nicht voxelisiert | hinweis | Netzprüfungen entfallen |
| Bauteil ohne Voxel | warnung | `field_data["empty_parts"]` oder kein Voxel im Bauteil |
| Randbedingung ohne Fläche / auf leerem Bauteil | warnung | `bc_key` gesetzt |
| Randbedingung außerhalb des Netzes | warnung | Hüllquader der Fläche schneidet den Hüllquader der Voxel des Bauteils nicht (Toleranz 1 Voxel) |
| Bauteil ohne Lager (Starrkörper) | warnung | Bauteil weder gelagert (Lager/Verschiebung) noch über einen Kontakt mit einem gelagerten Bauteil verbunden |
| Bauteil nur über reibungsfreien Kontakt gehalten | hinweis | Verbindung nur über „Reibungsfrei (Abheben möglich)“ |
| Nur gleitende Lager | hinweis | Flächennormalen aller gleitenden Lager spannen keinen 3D-Raum auf |
| Kontakt ohne Partner / auf leerem Bauteil / ohne Berührung | warnung / warnung / hinweis | Bauteilindex fehlt, Bauteil ohne Voxel, Hüllquader > 3 Voxel auseinander |
| Prüfliste: keine Kontaktfläche im Suchabstand (KT3) | warnung + Knopf „Auf … mm setzen“ | ohne Flächenwahl: kein Vorschlag im Suchabstand; mit Wahl: gewählte Flächen zu Beginn weiter weg als der wirksame Suchabstand (fehlt der Wert: Standard 0,5 % der Baugruppe). Text nennt Suchabstand und gemessenen Abstand; Knopf setzt 3 × Abstand (`suchabstand_vorschlag`) |
| Prüfliste: Suchabstand sehr groß (KT3) | warnung | nur OHNE Flächenwahl und nur > 25 % des kleineren Bauteils; nennt den gemessenen Abstand und den genügenden Wert (Knopf „Auf … mm setzen“) oder rät zur Flächenwahl. Mit gewählten Flächen keine Meldung (P18-Referenz 4 mm). Früherer Knopf „Automatisch“ (machte den Kontakt wirkungslos, N89) entfällt |
| Prüfliste: Exact, Suchabstand kleiner als der Gleitweg (KT3) | hinweis + Knopf | Modus Exact, Reibung/reibungsfrei, Suchabstand kleiner als die halbe vorgegebene Verschiebung an einem der beiden Bauteile (`_kontakt_gleitweg`): Exact nimmt nur Flächen, die zu Beginn im Suchabstand liegen (Doku 25 § 18); Knopf setzt Weg + Startabstand |
| Ungültiger Werkstoff | warnung | E ≤ 0 oder ν ∉ [0; 0,5) |
| Keine Streckgrenze hinterlegt | hinweis | Re fehlt für ein Bauteil |
| GPU-Speicher knapp / fast voll | warnung / hinweis | ab v4.2.24 durch § 11 ersetzt (freier Speicher, neu gemessene Byte/Voxel; zusätzlich Fehler, CUDA, Arbeitsspeicher, Dauer) |

Nicht umgesetzt: dünne Wände vor dem Lösen (das Ergebnis meldet `wandstaerke` nach der Rechnung). Test:
`tests/test_export_preflight.py` (echtes Fenster offscreen: Baugruppe mit/ohne Lager, drei Kontaktarten, verschobene
Last, Re, leeres Bauteil; Modell bleibt unverändert).

## 11. Reicht der PC? Geschätzte Rechendauer (v4.2.24, V3b)

Zusatz zur Modellprüfung (§ 10), gleiche Datei `src/preflight.py`; Zahlen und Schätzfunktionen in `src/ui/resources.py`.

**Speicher** (Messung `tests/messung_grundlast.py` und Umsetzungsplan Anhang C1; Einzelwerte Doku 33 „V3b“):
Spitze des Warp-Speicherpools = `GPU_BYTES_BASE` (250 MB) + `GPU_BYTES_PER_VOXEL` (580 Byte, mit Kontakt
`GPU_BYTES_PER_VOXEL_KONTAKT` 620 Byte) · Voxelzahl (vorher pauschal 1000 Byte/Voxel und 600 MB in `main.py`). Verglichen wird mit dem
**tatsächlich freien** GPU-Speicher (`gpu_status()`: `free_memory`), nicht mit der Gesamtgröße: CUDA-Kontext und Bildschirm
belegen auf der 8-GB-Karte ~1,1 GB außerhalb des Pools.

| Titel | Stufe | Bedingung |
|---|---|---|
| Keine CUDA-Grafikkarte | fehler | `wp.is_cuda_available()` falsch (auch ohne Voxelnetz) |
| GPU-Speicher reicht nicht | fehler | Bedarf > freier GPU-Speicher; Text nennt Bedarf, frei/gesamt, Kartenname und die größte Voxelzahl, die passt |
| GPU-Speicher knapp | warnung | Bedarf > 85 % des freien Speichers |
| GPU-Speicher fast voll | hinweis | Bedarf > 65 % des freien Speichers |
| Arbeitsspeicher reicht nicht / knapp | fehler / warnung | `ram_bedarf` (1,5 GB + 400 Byte/Voxel, **grobe Annahme**, nicht als Spitze gemessen) > freier / > 80 % des freien Arbeitsspeichers (`psutil`) |
| Geschätzte Rechendauer | hinweis | immer, sobald voxelisiert; „Lange Rechendauer“ als **warnung**, wenn über 30 min |

Lässt sich die GPU nicht abfragen (Rückgabe `None`), entfallen die Speicherprüfungen, die Rechnung wird nicht gesperrt.

**Rechendauer** (`zeit_modell`): `t = 0,8 s · Lastfälle + 3,0·10⁻⁶ s · n · (1 + 0,62 · (Lastfälle − 1)) · (1 + Kontaktzuschlag)`;
Kontaktzuschlag je Kontakt: verbunden / nicht trennen 1,0, reibungsfrei 1,5, mit Reibung 2,0 (Annahme), jeder weitere Kontakt zählt
halb. Gemessen sind nur ein Lastfall und ein Kontakt (verbunden ×2,0, reibungsfrei ×2,5); die übrigen Faktoren sind Annahmen und im Text
der Schätzung als „Erfahrungswert“ gekennzeichnet, solange keine Rechnung dieses PCs gespeichert ist.

**Ausgleich mit früheren Rechnungen:** `zeit_merken(n, Sekunden, Lastfälle, Kontaktarten, Gerät)` hängt die gemessene Zeit an
`%LOCALAPPDATA%\TensorV\rechenzeiten.json` an (letzte 50; Pfad für Tests über `FEM_RECHENZEITEN`). `zeit_ausgleich` bildet den Median von
gemessen/Modell über die letzten 10 Rechnungen **desselben Grafikkartennamens**, begrenzt auf 0,3 … 3. Die Schätzung ist Modell × Ausgleich;
im Text steht, nach wie vielen früheren Rechnungen. Gespeichert werden Rohdaten, nicht der Faktor – ändert sich das Modell, rechnet sich
der Ausgleich neu.

**Einhängepunkte für `main.py`** (nicht von V3b gebaut, Meldung an V3a in `koordination.md`):
1. nach erfolgreicher, konvergierter Rechnung (in `_evaluate_resources`): `resources.zeit_merken(n_voxels, solve_time, Anzahl Lastfälle,
   [c["type"] for c in self.contacts], Kartenname)`;
2. Statuszeile/Voxel-Schätzlabel (`update_voxel_estimate`) und Meldung beim Klick auf „Lösen“:
   `resources.statuszeile_schaetzung(n_voxel, Lastfälle, Kontaktarten, Kartenname)`;
3. der alte Block „Sehr großes Voxelnetz“ in `on_solve` (`GPU_BYTES_BASE`/`GPU_BYTES_PER_VOXEL` = 600 MB / 1000 Byte aus `main.py`) ist
   durch die Modellprüfung überholt und fragt zu früh; `update_voxel_estimate` sollte `resources.gpu_bedarf` nutzen.

Tests: `tests/test_export_preflight.py` Abschnitt 4 (69 PASS): Modell gegen die gemessenen Zeiten ±25 %, Speicherbedarf gegen die
Messungen (nicht darunter, höchstens +15 %), Ausgleich aus gespeicherten Rechnungen, kaputte Datei, Warnung/Fehler bei zu großem Netz
und zu wenig Arbeitsspeicher (vorgetäuschte Hardware), fehlendes CUDA, Warnung über 30 min.

### Hinweis „Flächenorientierung korrigiert“ (Q3, 27.10.2026)

Die Normalen einer festen Lagerfläche (Spannungen an der Lagerfläche) stammen aus der Triangulierung; eine Stichprobe von 12 Dreiecken prüft sie beidseitig gegen das Bauteil (`_checked_outward`). Zeigt eine Normale ins Material, steht der Hinweis im Ergebnis und alle Dreiecke werden geprüft. Die Normalen liegen im Zwischenspeicher mehrerer Rechnungen (Schlüssel: Prüfsumme des Flächennetzes, `_face_digest`). Bis Q3 gingen nur Punkte und Zellenzahl in die Prüfsumme ein: eine umgedrehte Lagerfläche (gleiche Punkte, anderer Umlaufsinn) bekam die Normalen der ersten Rechnung und damit keinen Hinweis. Seit Q3 gehört die Zellenfolge zur Prüfsumme (`test_lagerreaktion`, 16/16 PASS).

## 12. Frei bewegliches Bauteil – Starrkörperprüfung (SK1, v5.3.43)

Gemeinsamer Kern `src/starrkoerper.py` für Rapid, Exact, Prüfliste und Modellprüfung. Ein Bauteil (bzw. eine Gruppe über
**Verbund** verbundener Bauteile) wird gegen seine sechs Starrkörperbewegungen geprüft: drei Verschiebungen, drei Drehungen.
Gesperrt wird durch Lager (Fest, Gleitend, Zylinderlager je Richtung, Verschiebung je Richtung, elastische Bettung nur
senkrecht), Gelenk/Fernpunkt (Bezugs- und Drehknoten) und nachgiebige Fernpunkte. Kontakte ohne Verbund halten erst in der
Rechnung – solche Gruppen prüft die Rechnung wie bisher (Federn, Warnung „nicht ausreichend gehalten“ danach).

| Lage | Rapid | Exact | Meldung |
|---|---|---|---|
| alles gehalten | – | – | – |
| frei, die Last treibt die Bewegung an (Arbeit an der freien Mode > 1e-6·Σ\|f\|) | Abbruch vor dem Löser | Abbruch vor CalculiX | „<Bauteil> ist nicht ausreichend gehalten und kann sich frei bewegen: <was>. Die Last treibt diese Bewegung an … Abhilfe: die freie Richtung sperren … oder ein weiteres Lager setzen (Prüfliste → „Lager zeigen“).“ |
| frei, die Last treibt sie nicht an | schwache Federn nur in dieser Bewegung (κ = 1e-10·E·h je Knoten) | *EQUATION „Starrkörperanteil = 0“ | Hinweis „Frei beweglich: <Bauteil> ist frei beweglich: <was> – die Last treibt das nicht an“ |
| Gelenk/Fernpunkt mit freier Richtung, nichts sonst hält | angetrieben: Abbruch; unbelastet: Bewegung = 0 + Hinweis | wie Rapid | wie oben |
| Gruppe an einem Kontakt ohne Verbund | Federn nur in den freien Bewegungen; Warnung „nicht ausreichend gehalten“, wenn sie > 0,1 % der Last tragen | Vorschritt mit weichen Federn (PR6) | wie bisher |

„<was>“ in Worten: „Verschiebung in y“, „Drehung um die Achse von „Lager [Zylindrisch …]“ (x = 20, y = 20 mm)“ (liegt
die Achse auf einem Zylinderlager, wird es genannt), „alle sechs Bewegungen … – kein Lager hält es“.

**Prüfliste vor dem Rechnen / Modellprüfung:** dieselbe Prüfung ohne Netz aus den Lagerflächen (Bauteile ohne Kontakt; Lager
Fest/Gleitend/Zylinder/Verschiebung/Bettung). Kraft-Vektor und Moment werden bewertet: treibt die Last an → **Warnung**
„… kann sich frei bewegen … die Rechnung bricht ab“, sonst **Hinweis**; Knopf „Lager zeigen“ wählt das Lager im Baum. Gelenk,
Fernpunkt und Kopplungen bewertet nur der Löser (eigene Rangprüfung). Tests: `tests/test_sk1.py`.

**SF1 (v5.3.54) – Vorprüfung ohne Fehlalarm, gleiche Bewertung wie der Löser:**
- **Stützpunkte der Lagerfläche** (`starrkoerper._flaechen_punkte`): Dreiecksmittelpunkte **und** alle Dreiecksecken (Gewicht 0,
  nur für den Rang; der Lastangriffspunkt bleibt flächengewichtet), zusammenfallende Ecken (relativ 1e-7 der Flächengröße) zählen
  einmal. Vorher nur die Mittelpunkte: eine ebene Rechteckfläche hat im Anzeigenetz 2 Dreiecke, ihre 2 Mittelpunkte liegen auf
  einer Geraden – die Drehung um diese Gerade galt als frei (RG-01: 24 von 27 Meldungen in den Projekten falsch).
- **Gelenk Punkt/Achse und Fernpunkt (starr)** werden bewertet wie im Löser (`bc_arten.migriere`, `fernpunkt_sperre`,
  `fernpunkt_achsen`; Bezugspunkt `hinge_point`, Achse aus der Zylinderfläche, sonst Flächenschwerpunkt): gesperrte
  Verschiebungen und Drehungen des Bezugspunkts sind Sperrzeilen. Nachgiebiger Fernpunkt oder Achse nicht erkennbar → nicht bewertet.
- **Lasten:** Kraft Vektor und Moment wie bisher, neu **Druck** (−p·A·n je Dreieck), **Kraft Normal** (−F·A/ΣA·n) und der
  **Drehanteil der Schwerkraft** (Gewichtskraft im CAD-Schwerpunkt, `preflight.schwerpunkte_der_bauteile`).
- **Wortlaut:** „… die Rechnung bricht mit einer Meldung ab“ steht nur noch bei der Warnung (Last treibt an); der Hinweis sagt: sonst
  wird mit schwacher Stabilisierung gerechnet.
Gegenprobe: 124 Projektdateien (`beispiele/`, `validation/cases/`, Referenzen, Prüfbaugruppe) 27 Meldungen → 3 (die berechtigten:
Lochplatte, H7, P25).

## 13. Modellfehler vor der Rechnung melden (PM1, v5.3.47)

Leitgedanke (Anwenderwunsch): das Programm soll Modellfehler **erkennen und erklären**, nicht um sie herumrechnen.
Die Prüfungen laufen in der Prüfliste vor dem Rechnen (`fenster/pruefliste._pruefpunkte_modellfehler`, Kern ohne Qt in
`src/modellfehler.py`), in Rapid und Exact gleich, jede mit Handgriff:

| Prüfung | Meldung (Stufe) | Handgriff |
|---|---|---|
| Gelenk/Fernpunkt mit „Achse aus der Fläche“ liegt auf mehreren getrennten Flächen, die zusammen keinen Zylinder bilden (Maß `bc_arten.zylinder_abweichung` > 5 %) – Prüfbaugruppe P1: vier Schraubenlöcher | Fehler „… liegt auf 4 getrennten Flächen (z. B. 4 Bohrungen), die keinen gemeinsamen Zylinder bilden … Ist das Bauteil verschraubt, gehört hier „Fest“ hin.“ (eine Fläche, die kein Zylinder ist: „Achse angeben“) | „Lager auf Fest stellen“ (`_lager_auf_fest`, TH1) bzw. „Lager zeigen“ |
| zwei Bauteile durchdringen sich (OpenCASCADE-Schnitt, geschlossene Flächen vorher geteilt): Volumen, Ort, Bauteilnamen – Prüfbaugruppe P2/P3 | Warnung „… überschneiden sich (gemeinsames Volumen 44,6 mm³ bei x = …) … Exact kann so nicht rechnen, Rapid klebt die Stelle fest zusammen“ | „Bauteil abziehen …“ öffnet das Geometriefenster mit Werkzeug „Bauteil abziehen“ und vorgewählten Bauteilen (das größere bleibt, das kleinere bekommt die Aussparung; im Fenster umstellbar) |
| gewählte Kontaktfläche gibt es im Modell nicht mehr (tolerante Suche `src/flaechenwahl.py`) – Prüfbaugruppe P4 | Warnung „Kontakt n (A ↔ B): k der gewählten Kontaktflächen gibt es im Modell nicht mehr … neu wählen“ | Reiter Kontakte |
| Summe der äußeren Lasten (Kraft Vektor, Kraft Normal, Druck, Drehmoment Vektor) | Hinweis „Äußere Lasten zusammen: Kraft (…) N, Moment (…) Nm um (…) – das nehmen die Lager auf“ – Prüfbaugruppe P5: Restmoment 20 Nm | – |

**Flächenkennung „-0.000“ ↔ „0.000“:** nach Booleschen Operationen kippt das Vorzeichen einer gerundeten Null. Randbedingungen
beim Laden (`projekt_io.find_face`) und die Exact-Zuordnung (`auftrag.flaeche_zu_hash`) suchten schon tolerant; die **Kontaktflächen**
verglichen die Zeichenketten (Fenster `_kontaktflaechen`, Rapid `contact.kontakte_mit_flaechen`) und ließen die Fläche still weg –
jetzt überall `flaechenwahl.aufloesen`.

**Exact-Vernetzer, bündig anliegende Bauteile (G2):** `vernetzer.verbund_fragmentieren` prüft das Ergebnis von `occ.fragment`
(Massen, Nullflächen) an Kopien, probiert beide Reihenfolgen und fällt sonst auf OpenCASCADE mit vorher geteilten geschlossenen
Zylinderflächen zurück (`_fragment_ocp_ersatz`); eine echte Überschneidung meldet Volumen und Ort mit dem Handgriff „Bauteil
abziehen“. Tests: `tests/test_pm1.py`.

## 14. Kleine Zapfen im Verbund, sehr grobe Bohrungen, Verbund über Luft (RX1, v5.3.66)

Belege in Doku 33 „## RX1“ (Prüfbaugruppe Rapid −16…−21 % gegen Exact; Exact ist richtig). Entscheid: Hinweise jetzt,
Umbau der Rapid-Verbundkopplung später.

| Meldung | Wo | Bedingung | Beleg |
|---|---|---|---|
| Warnung „Kleiner Zapfen im Verbund“ | vor dem Rechnen (`preflight.verbund_zapfen`) | Verbund-Kontakt, in dem ein Zapfen/Bolzen in einer Bohrung des anderen Bauteils steckt (koaxiale gleich große Zylinder) oder ohne Bohrung im anderen Bauteil steckt; Radius < `VERBUND_ZAPFEN_VOXEL` = 7 Voxel; eine Meldung für alle Stellen | Prüfmodell 1,8 / 3,6 / 5,4 / 7,2 / 9,1 Voxel: −59 / −6 / −8 / −4 / +1,5 %; Prüfbaugruppe ohne Zapfen ±0,5 % |
| Hinweis „Bohrungen mit sehr wenigen Voxeln“ | vor dem Rechnen (`preflight.grobe_bohrungen`) | konkave Zylinderfläche mit Radius < 4 Voxel (genau 4 nicht) | H3 4 Voxel −14 %; nach der Rechnung zusätzlich `radius_grob` (§ 9) |
| Warnung „Verbund auch über Luft gekoppelt“ | nach dem Aufbau der Kontakte (`contact.kontakt_texte`, `verbund_luft`) | neben aufliegender Fläche ≥ 5 % der gekoppelten Fläche und ≥ 2 Voxelflächen mit Spalt > 0,1 Voxel (Linienberührung neben der Auflage) | Prüfmodell Zunge: 89 mm² über Luft bis 0,97 mm, Rapid −28…−54 % |

Keine Meldung an den Beispielen und den Suite-Fällen mit Kontakt (geprüft ohne Rechnung bzw. mit `--case`). Test: `tests/test_rx1.py`.

**Werkstoffgrenze – Ort und Gesamturteil (EA1, N72/N76):** Der Hinweis „Werkstoffgrenze überschritten“ der Rapid-Wärmerechnung nennt
den Ort am Bauteil („am Bauteil „X“, heißeste Stelle im Temperaturbild – Fähnchen „Max““) statt „Ergebnisbaum, Wärmebilanz“; Exact nennt
weiter die Koordinaten. Die Ergebniskarte wird bei überschrittener Grenze rot (nie „ausreichend sicher“), Details Doku 34.
