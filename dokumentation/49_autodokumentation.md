# 49 Autodokumentation – Rechenbericht (umgesetzt v4.3.2, Paket D2; Entwurf v4.3.0, D1)

Stand 25.10.2026. **Umgesetzt in D2** (Abschnitt 8); die Abschnitte 1–7 sind der Entwurf aus D1 und bleiben als Begründung stehen.
Bedienung: Menü **Exportieren → Rechenbericht (PDF) …** (Doku 03), Python: `Ergebnis.bericht(pfad)` (Doku 37).

## 1. Entscheidung des Nutzers (24.10.2026)

| Frage | Antwort |
|---|---|
| Umfang: (a) Rechenbericht im FEM-Programm, (b) Brücke zur Nachweis-App, (c) beides | **(a) nur Rechenbericht** |
| Früher abgelehnter PDF-Bericht (Doku 35 „Bericht-Export“) jetzt gewünscht? | **Ja, direkte PDF-Datei** (nicht nur „HTML, über den Druckdialog als PDF“) |

Folgen:
* Doku 35 „Bericht-Export → nicht umgesetzt (Nutzer will keinen PDF-Bericht)“ ist überholt; D2 setzt den Eintrag auf
  „umgesetzt in v4.3.0 (D2), siehe Doku 49“.
* Die Brücke (D3) ist **zurückgestellt**. Der Abgleich CSV-Export ↔ Import-Knoten (Abschnitt 6) bleibt als Vorarbeit
  stehen; der D3-Prompt ist fertig, wird aber nur nach Ansage des Nutzers gestartet.

## 2. Bestand im FEM-Programm (Datenquellen des Berichts)

| Inhalt | Quelle (Funktion / Attribut) | Bemerkung für den Bericht |
|---|---|---|
| Projektdaten (Modell, Bauteile, Werkstoffe, Randbedingungen, Auflösung, Gitterausrichtung) | `fenster/projekt_io.py` `_collect_project_data(cad_path)` → Dict mit `cad_path`, `material`, `part_materials`, `part_names`, `bcs` (`type`, `art`, `subtype`, `value`, `key`, `display`, `active`), `contacts`, `pitch`, `resolution`, `cut_cells`, `gravity`, `load_case_names`, `grid_frame`, `units` | Reiner Lesezugriff, kein Dateizugriff; Werte in mm, N, MPa, Nm (Projektformat), Anzeige über `units.py` umrechnen |
| Bilder der 3D-Ansicht | `src/screenshot.py` `save_view_screenshot(parent, plotter, dir, before=, after=, scale=2)` | Fragt per Dialog nach dem Namen → für den Bericht den Teil ohne Dialog (`plotter.render()`, `plotter.screenshot(pfad, scale=)`, `before/after`) als eigene Funktion herauslösen, `save_view_screenshot` ruft sie auf |
| Bild je Randbedingungsgruppe | `fenster/randbedingungen.py` `_highlight_bc(bc)` / `_clear_bc_highlight()` | Hervorheben → Bild → zurücksetzen |
| Ergebnisgrößen | `computed_results` (Schlüssel wie `postprocessing/export.py` `NODAL_NAMES`), Anzeigeauswahl `result_combo` | Für die Bilder Ergebnisart umschalten und danach zurückstellen |
| Maxima mit Ort | `postprocessing/minmax.py` `find_extremes(meshes, field)`; Python-Schnittstelle `fem_api.Ergebnis.maximum(name)` | `find_extremes` arbeitet auf den **verformten** angezeigten Flächen → Ort für den Bericht unverformt und in Modellkoordinaten (wie `fem_api.Ergebnis._ins_modell`, Gitterausrichtung F21) |
| Lagerreaktionen, Kräftebilanz | `fenster/ergebnis.py` `_show_support_reactions()`: `computed_results["support_reactions"]` (`force`, `moment`, `subtype`, `key`), `computed_results["applied_load"]` | Abweichung = ‖F_auf + ΣF_R‖ / ‖F_auf‖ – dieselbe Rechnung als Funktion herauslösen, nicht doppelt schreiben |
| Sicherheit, Auslastung, Ampel | `postprocessing/festigkeit_felder.py` (gemeinsame Rechnung, Q5); `fenster/ergebnis.py` `_add_safety_fields()` → `_safety_summary` je Bauteil (`part`, `re`, `vm_max`, `util`, `sf`, `brittle`, `kennwert`, `hyp`); `_update_yield_lamp()`; Kennwert aus `materials.werkstoff_festigkeit(mat)`; Kappung `SAFETY_CAP` = 10 | Spröde Werkstoffe: σ1 gegen Rm (`hyp` = „σ1“), sonst σ_vM gegen Re |
| Hinweise zum Ergebnis | `fenster/ergebnis.py` `_update_result_warnings()` → `result_warnings` (`kind`, `level`, `title`, `text`); `fem_api.Ergebnis.hinweise()` | Vollständig in den Bericht, nach Stufe sortiert |
| Modellprüfung | `src/preflight.py` `pruefe_modell(fenster)` → `[{level, title, text, bc_key}]` | Ergebnis der Prüfung vor der Rechnung |
| Spannungsunsicherheit | Felder `nodal_stress_err`, `nodal_stress_err_rel`; `_update_uncertainty_warning()` | Am Ort des Maximums mit angeben |
| Einheiten | `src/units.py` `aktuell`, `ist_standard`, `einheit(art)`, `anzeige(wert, art)`, `mit_einheit(wert, art, fmt)`, `feld_anzeigename(name)`, `feld_faktor(name)` | Alle Zahlen des Berichts durch diese Funktionen; Kopf nennt das Einheitensystem |
| Konvergenzstudie (C1) | `postprocessing/konvergenz.py` `studie(...)` → `Konvergenzstudie` (`stufen`, `groessen`, `empfehlung`, `schlechteste()`, `text()`, `to_dict()`) | Nur wenn eine Studie zum aktuellen Modell vorliegt (Oberfläche kommt mit C2); sonst „nicht durchgeführt“ – **nie** im Bericht eine Studie starten |
| Validierungsstand | `validation/history.jsonl`: letzte **volle** Suite (`n_all` ≥ 2000 Messgrößen; Teilläufe zählen nicht) – Datum, Programmversion (Branch ohne „v“, ohne Commit, ohne „lokal geändert“), Fälle, Messgrößen in/gesamt (BR1/R1) | Fehlt die Datei oder eine volle Suite (ausgeliefertes Programm), Satz „Validierung siehe Handbuch“ |
| Lastfälle | `load_case_names`, Kästchen-Tabelle (Doku 13) | Bericht für den angezeigten Lastfall; Kopf nennt ihn |

## 3. Berichtsaufbau (angelehnt an den Aufbau der Nachweis-App)

**Stand seit v5.3.111 (BF4): siehe § 12.** Die Tabelle unten beschreibt die frühere, ausführlichere Fassung
(Anhang, Zusammenfassung und Abschnitt 6 „Exact-Rechnung“ gibt es so nicht mehr).

Die Nachweis-App gliedert ihren Bericht in Systembeschreibung → Belastungen → Spannungen → Nachweis → Zusammenfassung
und zeigt Formeln erst allgemein, dann **mit eingesetzten Zahlen**, dann das Ergebnis fett. Das übernimmt der Bericht.

**Kopf:** Titel (Projektname), Datum/Uhrzeit, Programmversion, Einheitensystem, Lastfall, Zustand (gültig / veraltet –
ein veraltetes Ergebnis wird **nicht** berichtet, Meldung statt Bericht).

| Abschnitt | Inhalt | Quelle |
|---|---|---|
| **1 Systembeschreibung** | Modelldatei, Bild Gesamtansicht; Tabelle Bauteile (Name, Werkstoff, E, ν, Re bzw. Rm, spröde ja/nein, Dichte); Netz: Auflösung, Kantenlänge h, Voxelzahl, Randzellen an/aus; Gitterausrichtung (Rahmen R ≠ I: Achsen angeben); Kontakte (Art, Reibwert) | `_collect_project_data`, `cad_parts`, `pitch`, Voxelnetz |
| **2 Randbedingungen und Lasten** | Tabelle: Nr., Art (Kennung `art`), Bezeichnung, Wert mit Einheit, Flächenzahl, aktiv; Schwerkraft, ΔT je Bauteil; **ein Bild je Gruppe** (Lager / Lasten / Kontakte / Temperatur) mit hervorgehobenen Flächen | `bcs`, `_highlight_bc` |
| **3 Ergebnisse** | Bilder: Verschiebung, Von-Mises (bei spröden zusätzlich S1), Sicherheit; Tabelle Maxima mit Ort (x, y, z), Bauteil, Unsicherheit; Lagerreaktionen je Lager (F, M um den Flächenschwerpunkt); Kräftebilanz mit Abweichung; Schraubenkräfte, Kontaktkräfte falls vorhanden; Iterationen, konvergiert, Rechenzeit | `computed_results`, `fem_api.Ergebnis.zusammenfassung()` |
| **4 Nachweis** | Je Bauteil: Hypothese (σ_vM gegen Re; spröde σ1 gegen Rm), σ_max, Kennwert, Auslastung, Sicherheit, Ampelfarbe; Formel allgemein → eingesetzt → Ergebnis; Bauteile ohne Kennwert ausdrücklich „kein Nachweis“ | `_safety_summary` |
| **5 Verlässlichkeit** | Modellprüfung; Hinweise zum Ergebnis (Stufe, Titel, Text); Konvergenzstudie (Tabelle Stufen, Einstufung, Empfehlung) oder „nicht durchgeführt“; feste Liste der Grenzen (linear-elastisch, kleine Verformungen, Treppenrand der Voxel, Spannungsspitzen an Punktlasten/scharfen Kanten nicht konvergent, Kontakt als Näherung); Validierungsstand (letzte volle Suite: Datum, Version, Fälle, Messgrößen) | `pruefe_modell`, `result_warnings`, `Konvergenzstudie`, `history.jsonl` |
| **6 Anhang: Formeln** | Von-Mises aus dem Tensor, Hauptspannungen, Sicherheit/Auslastung, Kräftebilanz, Konvergenz (Ordnung, Richardson, GCI) – siehe Abschnitt 5 | fest |

**Zusammenfassung** (am Ende von 4, wie in der Nachweis-App): ein Satz je Bauteil, „Auslastung … %, Sicherheit …“ –
plus Verweis auf jeden Hinweis der Stufe „Warnung“. Keine Wertung „Nachweis erbracht“, solange Hinweise offen sind
oder die Konvergenz fehlt: dann „vorbehaltlich Abschnitt 5“.

## 4. Technik (keine neue schwere Abhängigkeit)

Geprüft im venv: `PySide6` 6.11.2 (enthält `QtGui.QTextDocument`, `QtGui.QPdfWriter`, `QtPdf.QPdfDocument`,
`QtWebEngineWidgets`); `matplotlib` nur in `requirements-dev.txt` (Laufzeit: nicht verfügbar).

| Weg | Bewertung |
|---|---|
| **HTML → `QTextDocument` → `QPdfWriter` (A4)** | **Gewählt.** Nur QtGui, läuft auch ohne Bildschirm (`offscreen`, Tests), keine GPU. Tabellen, `<img>`, `<sub>/<sup>`, `page-break-before` werden unterstützt; Bilder über `QTextDocument.addResource` oder Dateipfad. Kein MathML. |
| HTML → `QWebEngineView.page().printToPdf` | Volles CSS und MathML, aber Chromium-Prozess, asynchron, eigener GPU-Kontext – unnötig schwer, im Test unzuverlässig. Verworfen. |
| Formeln als Bild über matplotlib | Neue Laufzeitabhängigkeit. Verworfen. |

* **Formeln:** als HTML mit Unicode (σ, τ, √, ², ≤, ·) und `<sub>/<sup>`, eine Formel je Zeile, z. B.
  „σ<sub>vM</sub> = √(½[(σ<sub>1</sub>−σ<sub>2</sub>)² + (σ<sub>2</sub>−σ<sub>3</sub>)² + (σ<sub>3</sub>−σ<sub>1</sub>)²])“.
  Gleicher Text in PDF und HTML.
* **Ausgabe:** `bericht.pdf` (Hauptergebnis) und daneben `bericht.html` mit eingebetteten PNG (`data:image/png;base64`,
  für Bildschirm/Weitergabe). Bilder 1600 × 1000 Pixel (`scale=2`), weißer Hintergrund für den Druck (Hintergrund der
  Ansicht vorübergehend umschalten, danach zurück).
* **Prüfbarkeit:** `QPdfDocument` liest die erzeugte PDF wieder ein (Seitenzahl, `getAllText` je Seite) → der Test
  vergleicht Zahlen im PDF mit den Ergebniswerten.
* **Aufteilung:** `src/postprocessing/bericht.py` ohne Bezug auf `main.py`:
  `sammle(fenster) → dict` (einziger Zugriff auf das Fenster, liefert nur Zahlen/Texte in internen Einheiten),
  `bilder(fenster, ordner) → dict` (Name → PNG-Pfad), `html(daten, bilder, einbetten) → str`,
  `schreibe_pdf(daten, bilder, pfad)`, `schreibe_html(...)`. Einhängepunkt: Menü „Export → Rechenbericht (PDF) …“
  (eine Zeile in `main.py` beim `export_menu`, Methode `on_export_bericht` in `fenster/auswertung.py`), dazu
  `fem_api.Ergebnis.bericht(pfad)` für Tests und Skripte.
* **Einheiten:** `sammle` gibt intern (mm, N, MPa, Nmm) zurück; erst `html` rechnet mit `units.py` um und schreibt die
  Einheit in jeden Tabellenkopf. Test mit einem zweiten Einheitensystem.

## 5. Anhang-Formeln (Inhalt Abschnitt 6 des Berichts)

| Größe | Formel |
|---|---|
| Von-Mises | σ_vM = √(σxx² + σyy² + σzz² − σxxσyy − σyyσzz − σzzσxx + 3(τxy² + τyz² + τxz²)) |
| Hauptspannungen | Eigenwerte σ1 ≥ σ2 ≥ σ3 des Spannungstensors |
| Sicherheit, zäh | S = Re / σ_vM,max (gekappt bei 10), Auslastung = 100 % · σ_vM,max / Re |
| Sicherheit, spröde | S = Rm / σ1,max, Auslastung = 100 % · σ1,max / Rm |
| Kräftebilanz | Abweichung = ‖F_aufgebracht + Σ F_Lager‖ / ‖F_aufgebracht‖ |
| Konvergenz (Doku 45) | r = h_grob / h_fein; p = ln((f3 − f2)/(f2 − f1)) / ln r; f_ext = f1 + (f1 − f2)/(r^p − 1); GCI = Fs · \|(f2 − f1)/f1\| / (r^p − 1), Fs = 1,25 (drei Stufen) bzw. 3 (zwei Stufen) |

Im Nachweis (Abschnitt 4) jede Formel mit eingesetzten Zahlen, z. B. „S = Re / σ_vM,max = 235 MPa / 120,3 MPa = **1,95**“.

## 6. Brücke zur Nachweis-App – Abgleich (Vorarbeit, zurückgestellt)

Gelesen (nur gelesen): Import-Knoten der Nachweis-App. Er erwartet die Spalten „Node ID, SXX, SYY, SZZ, SXY, SYZ,
SXZ“, ordnet Spaltenköpfe über eine Liste kleingeschriebener Kurznamen zu (z. B. `sxx`, `sigma_xx`, `s11`; `node id`,
`node_id`, `id`), erkennt „;“ (sobald irgendwo ein „;“ steht), sonst „,“, ersetzt in jedem Wert das **erste** „,“ durch
„.“ und rechnet aus der in der App eingestellten Druckeinheit nach MPa um. Fehlende Komponenten werden 0.

| Punkt | FEM-Programm heute (`export.export_csv`) | Import-Knoten erwartet | Folge |
|---|---|---|---|
| Spaltenköpfe | `x (mm)`, `y (mm)`, `z (mm)`, `Spannung XX (MPa)` … `Spannung XZ (MPa)` | `SXX` … `SXZ` (oder Kurznamen) | **keine** automatische Zuordnung, Nutzer muss 6 Spalten von Hand wählen |
| Knotennummer | keine | `Node ID` | Ersatz „N1, N2 …“ – kein Bezug zum Ort |
| Trennzeichen | „;“ | „;“ oder „,“ | passt |
| Dezimalzeichen | Punkt, `%.8g` (auch `1.2e-05`) | Punkt oder Komma | passt |
| Kodierung | UTF-8 **mit BOM** (für Tabellenprogramme) | Datei als UTF-8-Text gelesen | Lesen als UTF-8-Text entfernt das BOM – passt; Export für die Brücke trotzdem ohne BOM (andere Leser) |
| Spannungseinheit | gewähltes Einheitensystem (`units.py`) | Druckeinheit der App | Einheiten müssen übereinstimmen – Export für die Brücke immer in MPa |
| Zeilenmenge | ganze Fläche bzw. ganzes Netz (alle Felder) | wenige Nachweispunkte | zu groß und unübersichtlich |
| Schub | τ (nicht Gleitung) | τ | passt |

Vorschlag „Spannungen für Nachweis exportieren“ (D3): eigene Funktion `export_nachweis_csv(punkte, tensoren, pfad)`,
ohne BOM, Kopf `Node ID;X;Y;Z;SXX;SYY;SZZ;SXY;SYZ;SXZ`, Spannung immer MPa, Länge mm, Dezimalpunkt; Zeilen aus
**Hotspots** (die n größten Von-Mises-Orte mit Mindestabstand), **Messpunkten** (Doku 29) und einem **Pfad**
(`path_values`); `Node ID` = Kurzname „H1, M1, P1 …“.

## 7. Offen / für D2

* Bilder der Gruppen dauern je Bild ~0,2–0,5 s (Rendern) – bei vielen Randbedingungen zusammenfassen (je Art ein Bild).
* Projektname: aus `project_file`; ohne gespeichertes Projekt der Name der Modelldatei.
* Konvergenzstudie im Bericht erst sinnvoll, wenn C2 die Studie im Fenster speichert; D2 liest nur ein vorhandenes
  Attribut (z. B. `_konvergenz_studie`) und bleibt sonst bei „nicht durchgeführt“.

## 8. Umsetzung (v4.3.2, D2)

**Dateien:** `src/postprocessing/bericht.py` (ohne Import von `main.py`), `src/screenshot.py` (`ansicht_bild(plotter, pfad, before, after, scale)`
= Teil von `save_view_screenshot` ohne Dialog), `fenster/auswertung.py` (`on_export_bericht`: Dateidialog, Fortschrittsfenster,
Fehlermeldung), `main.py` (eine Menüzeile im `export_menu`), `fem_api.Ergebnis.bericht(pfad)`, Test `tests/test_bericht.py`.

| Funktion | Aufgabe |
|---|---|
| `sammle(fenster)` | einziger Lesezugriff auf das Fenster; Zahlen in mm, N, MPa, Nmm. Kein Ergebnis oder `_results_stale` → `BerichtFehler` mit Klartext (**kein** Bericht, keine Datei). Maxima mit Ort **unverformt im Modellsystem** (wie `fem_api.Ergebnis.maximum`, `_ins_modell`), Unsicherheit am nächsten Voxelknoten (`nodal_stress_err`, `_rel`), Bauteil des Maximums. Werkstoffname aus der Bibliothek, wenn alle Kennwerte übereinstimmen, sonst „benutzerdefiniert“. Konvergenzstudie nur aus dem Attribut `_konvergenz_studie` (sonst „nicht durchgeführt“, **nie** gestartet). Validierungsstand aus `validation/history.jsonl` (letzte volle Suite; fehlt → „Validierung siehe Handbuch“). Programmversion: Git-Zweig und Commit, ohne Git „nicht ermittelbar“. |
| `kraeftebilanz(res)` | Kräftebilanz ‖F_auf + ΣF_Lager‖ / ‖F_auf‖ – **dieselbe Funktion** für den Auswertungsbaum (`_show_support_reactions`) und den Bericht |
| `bilder(fenster, ordner, hot=None)` | PNG 2000 × 1250 (Anwenderwunsch „etwas größer“, ab Erweiterung 25.10.): Gesamtansicht, je Randbedingungsart (Kennung `art`) ein Bild mit gelb hervorgehobenen, übrigen blassen Randbedingungen **und den roten Lastpfeilen (Lastrichtung, nicht verdünnt)**, Verschiebung, Von-Mises (spröde zusätzlich S1), Sicherheit **mit Min/Max-Flaggen** (Wert und Einheit am größten und kleinsten Wert der angezeigten Fläche, Rauschen unter 10⁻⁶ des Größten als 0), **Koordinatenkreuz** in allen Bildern, in den Ergebnisbildern **keine Pfeile** (Anwenderwunsch); dazu die Übersicht `krit_uebersicht` und je kritischer Stelle eine Nahaufnahme `krit_<n>` (1000 × 750) – siehe unten. Gezeichnet in einem **eigenen Offscreen-Plotter**, in den die Zeichenobjekte des Hauptfensters nur für die Dauer des Berichts gehängt werden (wie `tests/foto_hilfe.py`): Kamera und Hintergrund des Hauptfensters bleiben unberührt. Weißer Hintergrund, schwarze Beschriftungen (Bildtitel, Farbskalenwerte), Isometrie. Das CAD ist im Ergebnis ausgehakt bzw. durchsichtig und wird nur für die Randbedingungsbilder halbdurchsichtig gezeigt; danach stellt `bilder` Ergebnisart, Sichtbarkeit, Deckkraft, Hervorhebung und Farbskalen exakt zurück. |
| `html(daten, bilder, einbetten, bildbreite, skala)` | Abschnitte 1–6 nach § 3; Zahlen über `units.py`, Einheit in jedem Tabellenkopf; Nachweis: Formel allgemein → eingesetzt → Ergebnis fett |
| `schreibe_pdf(text, bilder, pfad)` | `QTextDocument` + `QPdfWriter` (A4, 150 dpi, Ränder 20/22/18/20 mm), Seitenumbrüche geplant (`_seiten_planen`), Kopfzeile, „Seite n von N“ |
| `erstelle(fenster, pfad_pdf)` | Gesamtablauf; schreibt `<Name>.pdf` und daneben `<Name>.html` mit eingebetteten PNG (`data:image/png;base64`); Bilder nur in einem temporären Ordner |

**Kritische Stellen und Nahaufnahmen (Anwenderwunsch):** `_hotspots(fenster)` – Zahl **dynamisch (0 bis 4)**, Rangfolge nach der
**Von-Mises-Spannung** (Anwenderwunsch; Auslastung steht als zweite Spalte daneben; ohne Von-Mises-Feld ersatzweise Auslastung). Gesucht werden die *Gipfel* des
**geglätteten** Feldes (`_glaetten`: zwei Durchgänge Nachbarmittelung auf dem Netzgraphen – Einzelknoten-Spitzen verschwinden) auf dem Dreiecksnetz der Ergebnisfläche
(`_gipfel`: 0-dimensionale Persistenz – Knoten werden absteigend eingefügt, trifft ein Knoten zwei Gebiete, stirbt das niedrigere mit der Prominenz
Gipfelwert − Sattelwert; Suche bis 0,1 · Maximum, damit auch tiefe Täler gesehen werden). Eine Stelle zählt, wenn ihr Gipfel ≥ 40 % des (geglätteten) Maximums erreicht,
sie sich um ≥ 25 % ihres Wertes (mindestens 10 % des Maximums) von einem höheren Gipfel durch ein Tal abhebt und ≥ 0,8 × Ausschnittsbreite von den gewählten Stellen
entfernt ist (Rahmen überdecken sich nicht). Ausschnittsbreite = max(0,16 · Modelldiagonale, 14 · Voxelkante). Gezeigt wird der Rohwert des größten Knotens im Umkreis
von 2 Voxelkanten um den Gipfel. Ein gleichmäßig hoch beanspruchtes Gebiet ergibt **eine** Stelle (Balken: eine Stelle am Einspannende); Referenzhalterung: vier getrennte Stellen.
Je Stelle: σ_vM, σ1, Auslastung, Ort (Modellsystem, unverformt), Bauteil. Die Übersicht zeichnet je Stelle einen Rahmen in der Größe des Ausschnitts (Bildschirmraum:
Weltpunkt → Pixel über die Kamera, Breite über Pixel je Längeneinheit in der Tiefe der Stelle), die Nummer am Punkt und die Min/Max-Flaggen der ganzen Fläche.
**Nahaufnahme:** 30° Öffnung, Abstand so, dass die Bildbreite dem Ausschnitt entspricht. **Blickrichtung = Flächennormale nach außen** (Dreiecke um die Stelle, Umlaufsinn
des CAD-Netzes, nach Fläche gewichtet; 0,3 zur Übersichtskamera geneigt, damit Kanten und Relief zu erkennen sind), mit **Sichtprüfung** (`_blickrichtung`: Strecke
von der Kamera bis kurz über die Fläche gegen die Dreiecke der Ergebnisfläche, NumPy-Möller-Trumbore in `_strahl_frei` – `vtkOBBTree` stürzte am Referenzhalterung ab – Fehler im Suchbaum selbst (VTK 9.7.1), nicht in der Fläche; NumPy-Prüfung stimmt mit `vtkModifiedBSPTree` in 1 500 von 1 500 Strecken überein, siehe 33 § Q4; ist die Sicht verdeckt, werden gegen die Normale geneigte Richtungen 35° und 60° (je 8 Seiten)
probiert, die erste freie gilt). Je Nahaufnahme: Flagge „n: Max …“ am Punkt, „Min …“ am kleinsten Wert im Bildausschnitt (entfällt bei Überdeckung), Farbskala wie in der
Übersicht. Bericht: Abschnitt 3.2 mit Übersicht, Tabelle und Nahaufnahmen (Zeilen zu je 2); die folgenden Abschnitte rücken auf 3.3–3.6.

**Seitenumbrüche:** `html(..., als_liste=True)` liefert die Blöcke; `_seiten_planen` misst jeden Block (eigenes `QTextDocument`, gleiche Breite und Schrift) und setzt eine
Umbruchmarke vor einen Block, der nicht mehr auf die Seite passt (Reserve 3 %). Überschriften bleiben beim folgenden Block, ein Bild bei seiner Unterschrift, die
Bild-Zeilen der Nahaufnahmen sind je eine eigene Tabelle, Hauptabschnitte (h1) beginnen nur dann eine neue Seite, wenn weniger als ⅓ Seite frei ist (`_H1_UMBRUCH_REST`, BR1/R2); Blöcke höher als eine Seite fließen wie sonst. Ergebnis- und Netzbilder stehen verkleinert (Gesamtansicht 70 %, Netz 55 %, Randbedingungen 50 %, Ergebnisse 72 %): Kragbalken 6 statt 11 Seiten.

**Bildausschnitt:** `_einpassen` – Zoom nach dem Bildumriss des Hüllquaders (höchstens 1,6; lange, schlanke Modelle wie die Welle C1 wurden bei festem Zoom oben abgeschnitten),
Mitte etwas über der Bildmitte (unten die Farbskala).

**Mehrere Lastfälle:** der Bericht gilt für den **angezeigten** Lastfall (Kopf: „Lastfall k von n; der Bericht gilt für diesen Lastfall“). Die Tabelle der Randbedingungen hat
dann die Spalten „Lastfall“ (alle / Nummer / Tabelle) und „wirkt hier“; die Randbedingungsbilder zeigen nur die im Lastfall wirkenden Randbedingungen (Lager und die Lasten
dieses Lastfalls). Für jeden Lastfall einen Bericht: den Lastfall im Fenster umschalten und erneut exportieren (API: `zeige_lastfall(k).bericht(pfad)`). Ein gemeinsamer Bericht
aller Lastfälle mit Vergleichstabelle ist **nicht** umgesetzt.

**Angepasster Bericht (Anwenderwunsch, „Rechenbericht anpassen …“):** Der **Standardbericht bleibt wie beschrieben** (Menü „Rechenbericht (PDF) …“). Daneben
Menü **Exportieren → Rechenbericht anpassen …** (`berichtdialog.BerichtDialog`, `auswertung.on_export_bericht_anpassen`, Python
`Ergebnis.bericht(pfad, groessen=…, lastfaelle=…, nahaufnahmen=True, verformung="auto")`, `bericht.erstelle_benutzer`):
* **Größen:** beliebige Einträge der Ergebnisart-Auswahl (alle 28 und die Kontakt-/Festigkeitsgrößen, gruppiert: Verschiebung, Spannungen, Hauptspannungen,
  Dehnungen, Hauptdehnungen, Festigkeit, Kontakt), zusätzlich zu oder statt Von-Mises; vorbelegt Verschiebung, Von-Mises, Sicherheit; Schaltflächen Alle / Keine / Wie Standardbericht.
  **Verschiebung (Verformung) ist immer dabei.**
* **Lastfälle:** Auswahl, wenn mehrere gerechnet wurden (vorbelegt alle). Je Lastfall ein eigenes Kapitel „3A Ergebnisse – Lastfall 1: …“, „4A Nachweis – …“, „3B …“; die Kapitel
  1, 2, 5, 6 stehen einmal; die Randbedingungsbilder des Lastfalls (nur wirkende Lasten) stehen am Anfang seines Kapitels 3. Der Bericht schaltet den Lastfall im Fenster um und
  stellt ihn danach zurück (samt Min/Max-Fähnchen: `_refresh_result_overlays`).
* **Je Größe:** Überschrift 3A.n, größter und kleinster Wert mit Ort und Bauteil, Übersicht mit Rahmen und Min/Max-Flaggen, Tabelle der schlimmsten Stellen (Nr., Wert, Ort, Bauteil) und
  **Nahaufnahmen der schlimmsten Stellen** (Ausschalter „Nahaufnahmen“; dann ein Bild mit Flaggen). „Schlimm“ je Größe (`_modus`): **max** (größter Wert, z. B. Von-Mises), **abs** (größter Betrag, wenn
  nennenswerte negative Werte vorkommen: Druckspannungen S3, Dehnungskomponenten, Verschiebungsrichtungen), **min** (kleinster Wert: Sicherheit gegen Fließen). Die Zahl der Stellen ist wie im Standard dynamisch (0–4). **Die Stellen der Sicherheit sind die Gipfel der Auslastung** (Q5: linear in σ, dieselben Orte wie bei Von-Mises; Gipfel von „10 − S“ hätten wegen der Nichtlinearität gestauchte Täler und überlastete Stellen würden verschluckt); angezeigt wird die Sicherheit. Farbe und Skala der Sicherheits-/Auslastungsbilder wie im Fenster (`festigkeit_felder.farbkarte`/`farbbereich`: Rot = kritisch, feste Skala, magenta = überschritten); die Ampel im Nachweis (4) nutzt `festigkeit_felder.ampel`.
  Eine Stelle → ein Bild (zentriert, 60 % Breite).
* **Verformung immer in den Bildern:** `verformung="auto"` (Vorgabe) überhöht so, dass die größte Verschiebung ≈ 5 % der Modelldiagonale ist (`_auto_faktor`, 1 … 5000, ganzzahlig); alternativ „wie im Fenster“
  oder ein Faktor. Der Faktor steht im Berichtskopf („n-fach überhöht dargestellt“); die Skalierung des Fensters wird danach zurückgestellt.
* **Ergebnisbilder aus eigenem Netz (ab Rückmeldung 25.10.):** Der Bericht zeichnet die Ergebnisse nicht mehr mit den Actors des Hauptfensters, sondern aus einem eigenen Netz der Ergebnisfläche
  (`_ergebnis_zeigen`: Lage unverformt + Faktor · Verschiebung, eigene Farbskala, Farbkarte wie im Fenster); CAD und Randbedingungen werden als Kopien gezeichnet (`_spiegeln`). Das Hauptfenster wird nicht umgeschaltet. Grund: Im echten Programm
  fehlte das Modell in allen Ergebnisbildern, siehe 33.
* Implementierung: `bilder(..., groessen=, nahaufnahmen=, praefix=, hots_out=, verformung=, basis=)` (gemeinsame `_krit_aufnahmen` mit dem Standardbericht), `html_benutzer` setzt den Bericht
  aus dem Standard-HTML (Kapitel 1, 2, 5, 6 und – je Lastfall – 3 und 4 ohne Standardbilder) und den Blöcken je Größe zusammen, `erstelle_benutzer` steuert Lastfälle, Bilder und PDF.
* Test: `test_bericht` (61 PASS) – Größen und beide Lastfälle im PDF (Kapitel 3A/4A/3B/4B, größte Werte je Größe und Lastfall gleich den Ergebniswerten), Überhöhung > 1, Nahaufnahmen je Größe,
  S3 nach Betrag, nur ein Lastfall, ohne Nahaufnahmen, Dialog (Vorgabe, Auswahl ersetzt Von-Mises, Faktor, Gruppen), Menüpunkt, Ansicht danach unverändert (ohne die Min/Max-Fähnchen der Testsitzung).
* **Grenzen:** je Größe und Lastfall bis zu 5 Bilder – 4 Größen × 2 Lastfälle sind rund 40 Bilder und 25–40 Seiten (Prüflauf C1: 3 Größen + Verschiebung, 2 Lastfälle, 21 Seiten, 2,5 MB, 22 s). Der Nachweis (Kapitel 4) bleibt auf
  Von-Mises bzw. S1 gestützt (unabhängig von der Größenwahl). Kontaktgrößen erscheinen nur, wenn das Ergebnis sie enthält.

**Zahlenformat:** `fmt_zahl(x, stellen=4)` – gültige Stellen, Dezimalkomma, kein Exponent, keine Tausendertrennung; Prozent mit 3
Stellen, unter 0,001 % „< 0,001 %“ (Rundungsrauschen der Kräftebilanz). Lagerkräfte und -momente unter 10⁻⁶ des Größten werden als 0 gedruckt.

**Fallstricke (bei der Umsetzung gefunden):**
* Ohne Bildschirm (Qt `offscreen`, Skripte, Tests) kennt Qt **keine Systemschriften** – das PDF enthielte nur Kästchen und keinen
  lesbaren Text. `_schrift()` lädt dann Arial aus dem Windows-Schriftordner (sonst DejaVu).
* `QTextDocument` rechnet `<img width>` in 96-dpi-Pixeln, unabhängig von der Auflösung des `QPdfWriter` (150 dpi).
* `plotter.screenshot` am Hauptfenster scheitert offscreen („Render window is not current“); darum der eigene Offscreen-Plotter.
* Nach dem Voxeln sind die Bauteile im Modellbaum ausgehakt, im Ergebnis hat das CAD Deckkraft 0.
* Hell gesetzte Farbskalentexte sind auf Weiß unsichtbar (Nutzerhinweis: „in den Bildern sieht man keinen Text“) – für die Bilder schwarz gesetzt,
  Skalenschrift größer, Skalentitel weg (steht im Bildtitel), danach alles zurück.

**Test:** `tests/test_bericht.py` – Rechnung wie im GUI (`fem_api.Projekt` = echtes `MainWindow`), Kragbalken T02 zäh (Re 235 MPa) und spröde
(Rm 300 MPa, S1). Das PDF wird mit `QtPdf.QPdfDocument` wieder eingelesen: Seitenzahl ≥ 3 und gleich der gemeldeten, Titel 1–6,
σ_vM,max, max. Verschiebung, Ort, Lagerkraft/-moment, Kräftebilanz, Auslastung, Sicherheit und Kennwert im Text gleich den
Ergebniswerten (gerundet wie gedruckt); zweites Einheitensystem (m, kN, GPa: Zahlen umgerechnet, Einheiten im Kopf und in den
Tabellenköpfen, keine MPa mehr); Ansicht danach unverändert (Kamera, Hintergrund, Ergebnisart, Sichtbarkeit, Deckkraft, Farben,
Hervorhebung); veraltetes und fehlendes Ergebnis → Meldung, keine Datei; Dialog `on_export_bericht`; Bilder 1600 px breit, weißer Hintergrund.

**Messwerte** (RTX 3070 Laptop): Kragbalken (Auflösung 48) 9 Seiten, 0,5 MB, 1,1 s; K5 (Kontakt, Reibung) 10 Seiten, 0,76 MB, 1,2 s;
T08 (Schraube) 9 Seiten, 0,56 MB, 0,8 s; Referenzhalterung (1 060 269 Voxel) 9 Seiten, 1,0 MB, 2,9 s. Die Zeit liegt fast ganz im Rendern der
5–6 Bilder (je ~0,2 s). Beispielseiten: `bilder/d2_bericht_ergebnisse.png` (kritische Stellen mit Rahmen, Referenzhalterung), `bilder/d2_bericht_flaggen.png` (Min/Max-Flaggen).

**Grenzen / offen:** Die Kräftebilanz nennt bei vorgegebenen Verschiebungen oder Kontakt die Abweichung der Lagerreaktion vom aufgebrachten
Kraftanteil, wie sie ist (K5: 20,1 % – die vorgegebene Verschiebung trägt Kraft, die in `applied_load` fehlt). Die Bilder zeigen die
eingestellte Schnittebene und Explosion nicht gesondert. Kontakte und Temperatur haben kein eigenes Hervorhebungsbild (Tabellen 1.3 und 2.1).
Die Konvergenzstudie erscheint erst, wenn C2 sie als `_konvergenz_studie` im Fenster ablegt. Die Verschiebung der Maxima ist die größte
Betragsverschiebung der Ergebnisfläche; Dehnungen stehen nicht im Bericht.

## 9. Abschnitt „Präzisionsrechnung“ im Bericht (v5.1.0, PR8)

* **Mit Schnellbericht:** liegt ein gültiges (nicht veraltetes) Präzise-Ergebnis vor, enthält `sammle` den Schlüssel `praezise`
  (`praezise_auswertung.bericht_daten`, interne Einheiten) und `html` fügt vor dem Anhang den Abschnitt **6 Präzisionsrechnung**
  ein; der Anhang „Formeln“ heißt dann **7**. Ohne Präzise-Ergebnis ist der Bericht unverändert (Anhang 6).
* **Im Modus Präzise (seit UA3, v5.2.0)** haben „Bericht (PDF)“ und „Bericht anpassen“ **denselben Aufbau wie der Voxelbericht**
  (1 Systembeschreibung, 2 Randbedingungen, 3 Ergebnisse, 4 Nachweis, 5 Verlässlichkeit, 6 Präzisionsrechnung, 7 Anhang): `sammle` liest aus
  dem Tet10-Ergebnis (`_praez`, `_res_praezise`, `_netz_praezise`), `bilder` zeichnet die Ergebnisfläche des Präzise-Modus, `erstelle` und
  `erstelle_benutzer` sind für beide Modi dieselben (`erstelle_praezise` ruft nur `erstelle`; der frühere Kurzbericht und `html_praezise`
  entfielen). Netz: Tabelle mit Tet10-Angaben (Elemente, Knoten, FHG, Elementkante, Güte) statt Voxelangaben, Rechnung „Konvergenzprüfung
  je Inkrement durch CalculiX“, eigene Grenzen. Ein veraltetes Ergebnis ergibt die Meldung wie beim Schnellbericht. Einzelheiten Doku 51 § 11.10.
* **Netzbild (beide Modi, U16):** Abschnitt 1.2 zeigt `netz` (Oberfläche mit Elementkanten) und bei ungleichmäßigem Netz `netz_fein` (Ausschnitt um
  die feinste Stelle, Anwenderwunsch „Zoom auf die feineren Stellen“).
* **Inhalt:** N.1 Netz (Elemente, Knoten, FHG, Kantenlängen, Jacobi, Seitenverhältnis), N.2 Werkstoffgesetze (Verhalten, E, ν, Re,
  Rm, Kennlinie als Tabelle und Diagramm, Hyperelastik-Parameter), N.3 Lastschritte und Konvergenz, N.4 Ergebnisse je Lastschritt (u_max,
  σ_vM,max, ε_pl,max, Auslastung, Reaktion; Bild, Kraft-Weg, Lagerreaktionen), N.5 Kontakt und Schrauben, N.6 Vergleich mit der
  Schnellrechnung (Von-Mises und Verschiebung: Maximum, Minimum, fünf größte Abweichungen, Differenzbild), Hinweise, Grenzen.
* **Bilder** (`praezise_bilder`): eigene Offscreen-Ansicht (`pv.Plotter(off_screen=True)`) der Tet10-Oberfläche, verformt (bis
  200-fach überhöht, nur wenn die Verformung unter 10 % der Diagonale bleibt), Skala mit 5 Stellen; Diagramme über pyqtgraph
  (`Diagramm.grab`). Das Hauptfenster wird nicht berührt.
* Tests: `tests/test_praezise_ergebnis.py` (Abschnitte 4–6), Beispielseiten `tests/screenshots/pr8_5_bericht_netz_werkstoff.png`,
  `pr8_6_bericht_ergebnisse.png` (`tests/bilder_pr8.py`).

## 10. Abschnitt „3.7 Temperatur“ (TM4, v5.3.30; beide Modi)

Enthält das angezeigte Ergebnis eine Temperatur aus der Wärmerechnung (Rapid TR1, Exact TM2), bekommt der Bericht in Abschnitt 3 einen
Unterabschnitt **3.7 Temperatur** (`bericht._html_temperatur`, Daten `sammle` → `daten["waerme"]`, `_waerme_daten`):

* Text: stationäre Wärmeleitung, Bezugstemperatur, einseitige Kopplung (Wärmedehnung α·(T − T_Bezug) steckt in Verformung und Spannung) bzw.
  „nur Temperatur“.
* Tabelle der **Wärme-Randbedingungen** (Nr., Art im Klartext, Bezeichnung/Wert, Flächen, aktiv); die Randbedingungstabelle in Abschnitt 2
  nennt sie als Typ „Wärme“ (ΔT je Bauteil: „Temperaturänderung“).
* Bilder **Temperatur (°C)** und **Wärmestromdichte (Betrag, W/m²)** (`erg_temp`, `erg_waerme`, mit Flaggen für den größten und kleinsten Wert,
  nur bei Ergebnissen mit Temperatur), Tabelle **größte/kleinste Temperatur und größte Wärmestromdichte** mit Ort und Bauteil.
* **Wärmebilanz** (Wärmestrom je Randbedingung, Summe zugeführt/abgeführt, Abweichung, Hinweis ab 1 %) und bei Wärmeübergang zwischen
  Bauteilen die **Fugen** (T beider Seiten, Sprung, Wärmestrom) – dieselben Zahlen wie im Ergebnisbaum (`waermebilanz.text_zeilen`,
  `fugen_zeilen`).
* **Reine Temperaturrechnung** (keine Lager und Lasten, `nur_waerme`): keine Maxima, keine kritischen Stellen, keine Bilder von
  Verschiebung/Von-Mises/Sicherheit, 3.3–3.5 entfallen, Abschnitt 4 nennt „kein Festigkeitsnachweis“ mit dem Weg dorthin.
* Gilt für den Standardbericht beider Modi (`erstelle`, `erstelle_praezise`); im angepassten Bericht stehen Temperaturgrößen wie jede
  andere Größe in der Auswahl.

Tests: `tests/test_tm4_bericht.py` (Rapid und Exact, Text im PDF, Bilder, Berichtsdaten).


## 11. Bericht als PowerPoint (PP1, v5.3.112)

Zusätzlich zum PDF-Bericht, der unverändert bleibt. Reiter „Bericht“ → **Bericht (PowerPoint)**; eigene Vorlage unter
Einstellungen → **PowerPoint-Vorlage …** (Schlüssel `bericht/pptx_vorlage`).

**Folien (PP1 Schritt 5, 26.11.2026: Gliederung wie der schlanke PDF-Bericht, § 12):**
1. Titel (Projekt, Datum, Programmversion, Rapid/Exact, Einheiten) → Modell → Materialstudie (wenn vorhanden).
2. Je Lastfall: Abschnitt (nur bei mehreren), Lasten und Lager, „hervorgehoben“ (Bilder je Randbedingungsart
   nebeneinander), Verschiebung, Von-Mises (Übersicht mit Rahmen und bis zu vier Nahaufnahmen), ggf. S1 – jeweils mit Ort,
   Bauteil, Unsicherheit –, Sicherheit, Lagerreaktionen (Tabelle mit Kräftebilanz, Bild mit den Fenstern am Lager),
   Schraubenkräfte, Kontaktdruck und Kontaktkräfte, Temperatur, Wärmestrom, Wärmebilanz, Exact-Rechnung (Kraft-Weg,
   Werkstoffgesetze, Lastschritte, Kontaktzustand; Tabellen je Lastschritt, Kennlinien, Vergleich mit Rapid), Bewertung
   (Nachweis mit Ampel, Tabelle, Formel).
3. Hinweise (alle, wie `bericht.alle_hinweise`, nur wenn es welche gibt) → Konvergenzstudie (wenn vorhanden) →
   Verlässlichkeit (Rechnung, Konvergenzstudie, Grenzen, Validierungsstand, Formeln, voller Haftungsausschluss).
Lange Listen und Tabellen gehen auf Folgefolien; Folien ohne Inhalt entstehen nicht.

**Nahaufnahmen auch für Sicherheit und Kontaktdruck (v5.3.129, Anwenderwunsch):** Sicherheit über
`bericht.bilder(groessen=[SAFETY_NAME])` wie im angepassten PDF-Bericht (`_sicherheit_nahaufnahmen`); Kontaktdruck mit
Stellen aus `bericht._hotspots`, Rahmen auf der Übersicht und `_kontakt_nahaufnahme`, die nur das Bauteil an der Stelle
zeigt (Fläche sonst verdeckt), Beschriftung „Einzelwert“. Nahaufnahmen werden nicht beschnitten (gemeinsames Format).

**Teilergebnis (N195):** Titelfolie mit fetter roter Zeile „TEILERGEBNIS – …“, jede Ergebnis- und Bewertungsfolie des
Lastfalls mit fettem rotem „TEILERGEBNIS · “ vor dem Titel; ebenso „NICHT KONVERGIERT“ (`unvollstaendig`).

**Technik:** `src/bericht_pptx.py` – `sammle_faelle` (nutzt `bericht.sammle` und `bericht.bilder` des PDF-Berichts nur
lesend; eigenes `kontaktbild`), `folien_plan` (reine Daten), `schreibe` (python-pptx). Bedienung in
`fenster/bericht_pptx_ui.py`. python-pptx wird erst beim Erstellen geladen; fehlt es, kommt eine Meldung mit dem
Installationsbefehl.

**Vorlage:** `vorlagen/TensorV_Bericht.pptx`, erzeugt von `vorlagen/erzeuge_vorlage.py` (16:9, Calibri, Designfarben,
acht Layouts mit benannten Platzhaltern); Anleitung `vorlagen/LIESMICH.md`. Angesprochen wird allein über Layout- und
Platzhalternamen (`LAYOUTS`; Groß-/Kleinschreibung und „ß/ss“ egal). Fehlt etwas oder die Datei, gilt die mitgelieferte
Vorlage und eine Meldung nennt das Fehlende. `.potx` geht; Beispielfolien der eigenen Vorlage werden entfernt.

**Abweichungen vom PDF-Bericht (bewusst):**
* Die Bilder kommen ohne die eingezeichnete Überschrift (steht im Folientitel) und ohne weißen Rand.
* Mehrere Lastfälle: Die Lastenfolie nennt den Wert des Lastfalls aus der Lastfall-Tabelle (`_wert_text`), nicht den
  Grundwert.
* Kontakt wie die Kontaktzeile im Programm: resultierende Kraft aus dem Ergebnis (`kontakt_zusatz`); „nicht bestimmt“
  statt 0, wenn das Druckfeld trotz Normalkraft 0 ist – dann auch kein „max.“ im Folientitel.

**Grenzen:** Farbskalen in den Bildern kommen aus dem PDF-Bericht (Dezimalpunkt, N158 → BF4). Tabellen- und Textfarben
folgen dem Design der Vorlage, die Ampelfarben sind fest.

**Für das Release (GH1):** Ordner `vorlagen/` (Vorlage und LIESMICH) mit ausliefern; `requirements.txt` nennt
python-pptx und lxml.

Test: `tests/test_pp1.py` (`--nur A`: ohne Rechnung; `--behalten <Ordner>`: Beispiel-.pptx aufheben).

## 12. Schlanker Rechenbericht (BF4, v5.3.111)

Entscheid: gleiche Inhalte, keine Erklär- und Fülltexte, keine fast leeren Seiten, Abschnitt „4 Nachweis“ wie
bisher, alles nach dem Nachweis höchstens eine halbe Seite. Aufbau (`bericht.html`):

- **1 bis 3** wie bisher; Unterabschnitte werden lückenlos nummeriert (Platzhalter „3.#“, Ersetzung am Ende von `html`).
  1.1 fasst Festigkeit, Kennwert und „spröde“ in einer Spalte zusammen; 3.x „Rechnung“ ist eine Zeile.
- **Exact-Angaben** (`praezise_bloecke`) stehen als Unterabschnitt „3.x Exact-Rechnung“ vor dem Nachweis, ohne Doppeltes:
  im Exact-Bericht entfallen Netztabelle, Ergebnisbild, Lager- und Kontaktkräfte (stehen in 1.2 und 3), im Rapid-Bericht mit
  Exact-Ergebnis stehen sie dort. Es bleiben Werkstoffgesetze, Kennlinie, Lastschritte, Ergebnisse je Lastschritt,
  Kraft-Weg-Bild, Kontaktzustand, Vergleich mit Rapid.
- **5 Verlässlichkeit** ohne Unterüberschriften: alle Hinweise an einer Stelle (`alle_hinweise`: Rechnung, Modellprüfung,
  Exact; je höchstens zwei Sätze; im Exact-Bericht ohne Voxelangaben), Konvergenzstudie, Grenzen, Validierungsstand,
  Formeln, Haftungsausschluss (voller Text aus `src/haftung.py`, klein). Den früheren Formelanhang gibt es nicht mehr.
- **Teilergebnis / nicht konvergiert** steht fett im Kopf, am Anfang von 3 und von 4; im Programm beginnt die oberste Zeile
  der Ergebnisliste fett mit „TEILERGEBNIS“.
- **Zahlen:** Momente in Nm wie die Eingabe; Farbleiste der Bilder mit Dezimalkomma ohne Exponent (`_skala_zahlen`, die
  VTK-Leiste kann nur „%g“); winzige Lagerwerte mit zwei Stellen. Ein Satz unter den Maxima erklärt Oberflächen- und Knotenwert.
- **Mehrere Lastfälle:** Lastfall (mit Werkstoff) in jeder Ergebnis-Bildunterschrift. Bei einer **Materialstudie** erzeugt
  auch der Standardbericht je Lastfall Bilder und Nachweis (`erstelle` → `erstelle_benutzer`, Verschiebung und Von-Mises,
  ohne Nahaufnahmen).
- **Nahaufnahmen für Sicherheit und Kontaktdruck (v5.3.128, Anwenderwunsch):** wie bei von Mises Übersicht mit Rahmen
  und je Stelle eine Nahaufnahme. Sicherheit steht in 3.2 (ersetzt dort das einzelne Sicherheitsbild), Kontaktdruck unter
  der Tabelle der Kontaktkräfte; das Bauteil der Stelle wird allein gezeigt, die übrigen durchsichtig. Gemeinsame Datei
  `src/postprocessing/nahaufnahmen.py` (`stellen`, `erzeuge`, `trennen`); `bericht.bilder` erzeugt die Bilder
  `sf_krit_*` und `kd_krit_*` (auch für den PowerPoint-Aufruf), Stellen in `daten["kritisch_zusatz"]` bzw. `hots_out`.
  Nicht im Bericht der Materialstudie (dort auch bei von Mises keine Nahaufnahmen).
