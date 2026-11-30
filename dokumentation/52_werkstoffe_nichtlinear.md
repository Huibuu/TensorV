# 52 – Werkstoffe nichtlinear: Kennlinien, Kunststoffe, Elastomere, Kurvenanpassung (ab v5.1.0, Paket WD1)

[← Hauptdokument](00_INDEX.md)

Werkstoffdaten für den **Präzisionsmodus** ([51](51_praezisionsrechnung.md)). Der Schnellmodus (Voxel) rechnet
unverändert **linear mit E und ν**; der nichtlineare Teil wird gespeichert und weitergereicht, wirkt aber erst im
Präzisionsmodus (Plastizität PR4, Elastomere PR5). Code: `src/materials.py` (Datenmodell, Kennlinien, Datensätze),
`src/data/werkstoffe.json` (Bibliothek), `src/werkstoff_anpassung.py` (Hyperelastik, Kurvenanpassung, ohne Qt),
`src/fenster/werkstoff_dialog.py` (Dialog), Knopf im Materialdialog (`fenster/bauteile.py` `on_material`).
Prüfung: `tests/test_werkstoffe.py` (92 PASS, CPU).

## 1. Datenmodell (abwärtskompatibel)

Werkstoff-Dict wie bisher (`E`, `nu`, `rho`, `Re`, `Rm`, `sprod`, `alpha`) plus optional – Namen gleich wie
`praezise.auftrag.Werkstoff` (PR1), daher ohne Umsetzung übernommen:

| Schlüssel | Inhalt |
|---|---|
| `verhalten` | `linear` (fehlt = linear, alte Projekte unverändert) \| `elastisch_plastisch` \| `hyperelastisch` |
| `kennlinie` | `[[wahre Spannung MPa, plastische Dehnung], …]`, erste Zeile ε_pl = 0, ε_pl streng steigend (CalculiX `*PLASTIC`) |
| `verfestigung` | `isotrop` (Standard) \| `kinematisch` |
| `hyper_modell`, `hyper_parameter` | `neo_hooke` {C10, D1}, `mooney_rivlin` {C10, C01, D1}, `yeoh` {C10, C20, C30, D1, D2, D3}, `ogden` {MU1, ALPHA1, …, D1 …} |
| `temperatur_daten` | `[{"T": °C, "zustand": "trocken"/"konditioniert", "E", "nu", "Re", "sigma_y", "eps_y", "kennlinie", "quelle"}, …]` |
| `temperatur`, `zustand` | gewählter Datensatz; `E`, `nu`, `kennlinie` oben im Dict sind die Werte dieses Datensatzes |
| `shore_a`, `quelle`, `hinweis` | Härte (Elastomere), Herkunft der Zahlen, Hinweis für den Dialog |

`materials._bereinigt` prüft und übernimmt diese Schlüssel (eigene Bibliothek, Bibliothek laden); `nichtlinear_teil(m)`
liefert nur sie (`NL_FELDER`). Fehlt in einem Datensatz die Kennlinie, wird sie aus `sigma_y`/`eps_y` erzeugt (§ 2).
Projekte speichern das Werkstoff-Dict unverändert (`projekt_io`: `material`, `part_materials`) – Rundweg geprüft.

**Datensätze je Temperatur** (`datensatz(m, T, zustand)`): erst nach Zustand filtern (PA trocken/konditioniert), dann
linear zwischen den Nachbartemperaturen (E, ν, Kennlinie auf gemeinsamem ε_pl-Raster); außerhalb des Bereichs der nächste
Datensatz mit `ausserhalb = True` (Dialog zeigt es an). `datensatz_anwenden` schreibt die Werte nach oben ins Dict.

## 2. Kennlinien und Umrechnung

* **technisch ↔ wahr** (bis zur Einschnürung, Volumenkonstanz): ε_w = ln(1 + ε), σ_w = σ·(1 + ε); Umkehrung
  ε = e^(ε_w) − 1, σ = σ_w·e^(−ε_w) (`technisch_zu_wahr`, `wahr_zu_technisch`).
* **Kennlinie aus einer technischen Kurve** (`kennlinie_aus_technisch`): ε_pl = ε_w − σ_w/E; Fließbeginn bei
  ε_pl = 0,02 % (`EPS_OFFSET`, Proportionalitätsgrenze) oder bei einer vorgegebenen Dehnung (bilinear: Re/E).
* **Bilinear** (`kennlinie_bilinear(E, Re, Rm, A)`): technisch linear von (Re/E, Re) bis (A, Rm), umgerechnet. A ist die
  Bruchdehnung und enthält die Einschnürung – die Verfestigung wird eher unterschätzt (Ag wäre genauer).
  Re, Rm und A sind **technische** Werte (Datenblatt), Tabelle und Diagramm des Dialogs zeigen **wahre** Werte; der
  letzte Punkt liegt deshalb bei σ_wahr = Rm·(1 + A), z. B. Rm 70 MPa technisch → 91 MPa wahr bei A 30 %. Der Dialog
  nennt das unter den Feldern mit der eingegebenen Zahl (WK1, N66; `WerkstoffDialog.bilinear_erklaerung`).
* **Thermoplaste aus dem Streckpunkt** (`kennlinie_aus_streckpunkt(E, σ_Y, ε_Y)`): Formansatz bis zum Streckpunkt
  σ(ε) = σ_Y·(1 − e^(−kε))/(1 − e^(−kε_Y)), k aus der Anfangssteigung E = σ_Y·k/(1 − e^(−kε_Y)) (Newton). Die Kurve
  beginnt mit Steigung E, steigt stetig und geht durch (ε_Y, σ_Y); sie braucht σ_Y < E·ε_Y (bei allen Einträgen erfüllt,
  σ_Y/(E·ε_Y) = 0,20 … 0,82). Danach **ideal-plastisch** (wahre Spannung konstant) bis ε_pl = 0,5. Nicht abgebildet:
  Entfestigung/Einschnürung nach dem Streckpunkt, Dehnratenabhängigkeit, Kriechen. Der Fließbeginn liegt beim Ansatz
  früh (PA6 trocken 12,8 MPa bei σ_Y 80 MPa): die Belastungskurve stimmt, Entlastung hinterlässt etwas zu viel bleibende
  Dehnung – für monotone Last ohne Belang.
* **Einlesen technisch oder wahr** (`werkstoff_anpassung.kurve_lesen(datei, art)`): Die Art gibt der Benutzer an
  („Daten: technisch / wahr“ neben „CSV laden“, Standard technisch) – keine Automatik, weil Kopfzeilen meist fehlen
  und der Kurvenverlauf die Art nicht sicher verrät. Sichtbare Erklärung im Dialog: technisch = F/A₀ und ΔL/L₀
  (Ausgabe der Prüfmaschine), wahr = F/A und ln(L/L₀). Intern werden wahre Daten zuerst in technische umgerechnet
  (ε = e^(ε_w) − 1, σ = σ_w·e^(−ε_w)), danach geht es für beide Arten denselben Weg (Kennlinie wahr/plastisch bzw.
  Nennspannung für die Elastomer-Anpassung, dort exakt P = σ/λ). Geprüft: beide Wege liefern dieselbe Kennlinie
  (≤ 1·10⁻¹⁰); wahre Daten fälschlich als technisch gelesen ergeben eine um mehr als 20 % zu hohe Endspannung.
* **Prüfung** (`kennlinie_pruefen`): erste Zeile ε_pl = 0, ε_pl streng steigend, Spannung positiv und nicht fallend
  (Entfestigung wäre im Präzisionsmodus instabil), Fließspannung < E; bei einer Versuchskurve zusätzlich
  **Anfangssteigung = E ±5 %** (Ursprungsgerade durch die ersten drei Punkte). Eigene Werkstoffe mit Befund werden
  nicht gespeichert.

## 3. Bibliothek (`src/data/werkstoffe.json`)

**Kunststoffe mit Kennlinie (8), 23 °C** – Richtwerte (Bandmitte typischer Werte, Zugversuch ISO 527-2) nach
Saechtling, *Kunststoff-Taschenbuch*, 31. Ausg., Hanser 2013, und Domininghaus, *Die Kunststoffe und ihre
Eigenschaften*, 6. Aufl., Springer 2005. **Vor Nutzung mit dem Datenblatt der Type prüfen** – die Zahlen sind
Bandmitten, nicht die Werte einer bestimmten Type; sie wurden in dieser Sitzung nicht gegen die gedruckten Tabellen
abgeglichen (Doku 33 § WD1).

| Werkstoff | Zustand | E (MPa) | σ_Y (MPa) | ε_Y |
|---|---|---|---|---|
| ABS | – | 2 200 | 45 | 2,5 % |
| PC | – | 2 300 | 63 | 6 % |
| POM | – | 3 000 | 65 | 9 % |
| PA6 | trocken / konditioniert (ISO 1110) | 3 000 / 1 000 | 80 / 40 | 4,5 % / 20 % |
| PA66 | trocken / konditioniert | 3 200 / 1 400 | 85 / 55 | 4,5 % / 20 % |
| PEEK | – | 3 600 | 100 | 5 % |
| PP (Homopolymer) | – | 1 300 | 32 | 9 % |
| PE-HD | – | 800 | 25 | 9 % |

* E oben im Dict = Datensatz 23 °C (bei PA trocken); geändert gegenüber v5.0: nur PA6 2 800 → 3 000 MPa.
  `Re` (Ampel des Schnellmodus) bleibt der bisherige vorsichtige Festigkeitskennwert.
* **60/80 °C fehlen**: keine Quelle mit belastbaren Zahlen zur Hand – nach der Regel „sonst weglassen“ nicht
  eingetragen. Das Datenmodell und der Dialog (Temperaturwahl, Interpolation) sind fertig; Datensätze lassen sich als
  eigener Werkstoff ergänzen.
* **Eigene Werkstoffe mit Kategorie (WS2, v5.3.21):** Beim Speichern („Als eigenen Werkstoff speichern …“) fragt das Programm die
  Kategorie (Metalle, Kunststoffe, Elastomere oder „Nur unter Eigene“; Vorschlag = gerade gewählte Gruppe). Der Werkstoff steht
  immer unter „Eigene“ und zusätzlich in der gewählten Gruppe; Löschen (aus beiden Gruppen heraus) entfernt beide Einträge. In der
  Benutzerdatei steht er einmal unter „Eigene“ mit dem Feld `kategorie`. Alte Einträge ohne Feld bleiben nur unter „Eigene“, alte
  Einträge unter einem anderen Gruppenschlüssel erscheinen in dieser Gruppe und unter „Eigene“. „Manuell“/„Starrer Körper“ sind keine
  Kategorien (abgelehnt). Umbenennen = unter neuem Namen speichern und den alten löschen.
* **PA66-GF30** (neu): nur linear-isotrop, trocken E 10 000 / konditioniert 7 200 MPa, Re = Bruchspannung 190 / 130 MPa,
  mit Hinweis (Faserorientierung, quer deutlich weicher; orthotrop später). α seit BR1 (v5.3.48): 3·10⁻⁵ 1/K (Richtwert längs zur Faser, quer ≈ 8·10⁻⁵ – richtungsabhängig, Hinweis in der Quelle).
* **PMMA**: bei 23 °C spröde, keine Fließkennlinie (Hinweis im Eintrag). PET, PTFE, PVC, Epoxid: unverändert linear.

**Elastomere (5)**, Neo-Hooke aus der Shore-A-Härte:

| Werkstoff | Shore A (Nennhärte) | E (MPa) | C10 (MPa) | ρ (g/cm³) |
|---|---|---|---|---|
| NR | 60 | 3,61 | 0,601 | 1,10 |
| EPDM | 70 | 5,52 | 0,920 | 1,15 |
| NBR | 70 | 5,52 | 0,920 | 1,25 |
| FKM | 75 | 7,05 | 1,175 | 1,90 |
| VMQ | 60 | 3,61 | 0,601 | 1,20 |

* E nach **Gent** (A. N. Gent, *On the relation between indentation hardness and Young's modulus*, Trans. Inst. Rubber
  Ind. 34 (1958) 46–57): E = 0,0981·(56 + 7,62336·S)/(0,137505·(254 − 2,54·S)) MPa; Genauigkeit etwa ±20 %.
* C10 = E/6 (inkompressibel, G = E/3); **D1 = 2/K** mit K ≈ 2 000 MPa (gefüllte Mischungen; Gent (Hrsg.),
  *Engineering with Rubber*, 3. Aufl., Hanser 2012, Kap. 3). Dichte: Richtwert der gefüllten Mischung nach
  Röthemeyer/Sommer, *Kautschuktechnologie*, 3. Aufl., Hanser 2013.
* Die Shore-Härte ist eine **gewählte Nennhärte** (übliche Dichtungsqualität), keine Stoffeigenschaft – für andere
  Härten „Neo-Hooke aus Shore A“ im Dialog. Für genaue Rechnungen Versuchsdaten der Mischung anpassen (§ 4).
* Schnellmodus: E = Anfangsmodul, ν = 0,49 – nur kleine Verformungen; der Voxelsolver konvergiert bei ν → 0,5 langsamer.

## 4. Kurvenanpassung (`src/werkstoff_anpassung.py`)

Inkompressibel, Hauptstreckungen je Versuchsart: einachsig (λ, λ^−½, λ^−½), zweiachsig (λ, λ, λ^−2), ebene Scherung
(λ, 1, λ^−1); Daten = technische Dehnung und **Nennspannung** P (CSV: zwei Spalten, `;`/`,`/Tab, Dezimalkomma, technisch oder wahr nach Auswahl, Kopfzeile
mit „%“ → Prozent; `csv_lesen`). Nennspannungen der Invariantenmodelle: P = 2·g(λ)·(∂W/∂I1 + h(λ)·∂W/∂I2) mit
einachsig g = λ − λ^−2, h = 1/λ; zweiachsig g = λ − λ^−5, h = λ²; eben g = λ − λ^−3, h = 1. Ogden:
P = Σ (2μ_i/α_i)(λ^(α_i−1) − λ_3^(α_i)/λ) (einachsig λ_3 = λ^−½ usw.).

* **Kleinste Quadrate**, relativ gewichtet (jede Spannung mit ihrem Anteil). Neo-Hooke, Mooney-Rivlin, Yeoh sind linear
  in den Parametern → ein Ausgleichsproblem. Ogden (N = 1–3): bei festen α_i linear in μ_i (exakt gelöst), die α_i über
  `scipy.optimize.least_squares` mit Startwerten aus {−6 … 8} (Variablenprojektion). Dauer: N = 1 0,02 s, N = 2 0,26 s.
* **Güte** je Versuchsart: R², mittlere und größte relative Abweichung.
* **Drucker-Stabilität** (`drucker_pruefen`): dσ/d(ln λ) > 0 in allen drei Versuchsarten für λ = 0,2 … 5 (Zug und
  Druck); instabile Bereiche werden genannt. Der Dialog fragt vor dem Übernehmen instabiler Parameter nach.
* Anfangsschubmodul μ0: 2C10 (NH, Yeoh), 2(C10 + C01), Σ μ_i; E0 = 3μ0 wird als E für den Schnellmodus vorgeschlagen.
* Kompressibilität nicht angepasst (keine Volumenversuche): D aus K (Feld im Dialog, Standard 2 000 MPa).

## 5. Dialog „Werkstoffverhalten“

![Werkstoffdialog PA6](bilder/wd1_werkstoffdialog_pa6.png)
![Kurvenanpassung Elastomer](bilder/wd1_werkstoffdialog_elastomer.png)
![CSV als wahre Werte geladen](bilder/wd1_werkstoffdialog_csv_wahr.png)

Im Materialdialog (Hauptfenster → Material) Zeile **„Verhalten (nur Präzisionsmodus)“** mit Knopf
„<Verhalten> …“; die Bibliotheksauswahl übernimmt den nichtlinearen Teil des Eintrags (PA6 → elastisch-plastisch).
Der Dialog: Verhalten wählen, Temperatur (°C) und Zustand (nur mit Datensätzen; E des Datensatzes, „außerhalb der
Daten“), Hinweis „Nur im Präzisionsmodus wirksam; der Schnellmodus rechnet linear mit E.“, Quelle/Hinweis (eine Zeile,
voller Text als Tooltip).
* **elastisch-plastisch**: Tabelle wahre Spannung – plastische Dehnung (bearbeitbar, Zeile +/−), Diagramm wahre
  Spannung über wahrer Gesamtdehnung (ε_pl + σ/E), „CSV laden“ mit Auswahl „Daten: technisch / wahr“ und Prüfung der Anfangssteigung,
  „Bilinear aus Re, Rm, A“, Befund der Prüfung.
* **hyperelastisch**: Modell, Ogden-N, Kompressionsmodul K, „Neo-Hooke aus Shore A“, Parametertabelle, CSV je
  Versuchsart, **„Anpassen (kleinste Quadrate)“**, Diagramm Versuch (Punkte) vs. Modell (Linien), μ0/E0, Stabilität,
  Güte je Versuchsart.
* „OK“ prüft die Kennlinie bzw. μ0 > 0 und Stabilität; bei hyperelastisch und bei Temperaturdaten werden E/ν im
  Materialdialog auf den Schnellmodus-Wert gesetzt (3μ0 und 0,49 bzw. E/ν des Datensatzes).
* Werte im Dialog in MPa (intern), unabhängig vom gewählten Einheitensystem.

**Befund (nicht WD1, Besitzer `src/fenster/`):** Der Materialdialog füllt beim Öffnen die Felder mit dem **ersten
Bibliothekswerkstoff** (Kategorie „Metalle“ → Baustahl), weil `update_mat_combo()` beim Aufbau `update_values` auslöst –
„OK“ ohne Auswahl überschreibt den aktuellen Werkstoff. Bestand vor WD1; der nichtlineare Teil folgt derselben Regel.

## 6. Präzisionsmodus

`praezise.auftrag.Werkstoff.aus_programm` liest die Schlüssel direkt; `inp_schreiben.werkstoff_karten` schreibt
`*PLASTIC` (Kennlinie) bzw. `*HYPERELASTIC, NEO HOOKE / MOONEY-RIVLIN / YEOH / OGDEN, N=n` (geprüft in
`test_werkstoffe` § 6 und `test_praezise` § 15). Temperaturabhängige Kennlinien je Lastfall: Doku 51 § 7.3 (PR4).

**Starrer Körper (v5.2.0, UA6):** Schlüssel `"starr": true` im Werkstoff eines Bauteils (Haken im Werkstoffdialog, nur
einzelnes Bauteil). Präzise `*RIGID BODY` (Doku 51 § 10.10), Schnell E × 1000 ohne Wärmedehnung. E, ν und ρ bleiben stehen
(Kontaktsteifigkeit der Gegenseite, Masse).

**Gummi im Präzisionsmodus (PR5, Doku 51 § 8):** Der Anwender stellt nichts ein – große Verformungen sind immer an;
fehlt D1 oder ist es 0, gilt D1 = 2/K mit K = 2 000 MPa (wie der Dialog); D2/D3 = 0 bedeuten „kein Term“ (das Programm
schreibt dafür 10¹⁰, weil CalculiX bei 0 eigene Werte einsetzt). Werte mit μ0 ≤ 0, ALPHA = 0 oder negativem D werden vor
der Rechnung abgewiesen. **Hinweise nach der Rechnung** (`src/praezise/hyperelastik.py`):
* *Stabilitätsbereich überschritten:* Hauptstreckung eines Elements außerhalb des Bereichs um λ = 1, in dem die Parameter
  in allen drei Versuchsarten Drucker-stabil sind (`drucker_pruefen` über λ = 0,05 … 20). Beispiel Ogden-Treloar-Satz:
  stabil für λ = 0,063 … 3,99.
* *Elemente stark verzerrt:* größte/kleinste Hauptstreckung eines Elements > 8 oder Volumenverhältnis ≤ 0 – Netz an der
  genannten Stelle feiner oder Kante verrunden.

## 8. Werkstoffgrenze T_max (TM6, v5.3.31; Doku 60 § 4.7)

Jeder mitgelieferte Werkstoff (28) trägt `t_max` (°C) und `t_max_quelle` in `src/data/werkstoffe.json`; eigene Werkstoffe haben das optionale Feld
„Werkstoffgrenze T_max (°C)“ im Werkstoffdialog (leer = keine Grenze; Prüfung −273 < T_max < 5000 °C in `materials.waerme_befund`).

* **Kunststoffe** (14): Dauergebrauchstemperatur nach Saechtling, *Kunststoff-Taschenbuch* (Richtwert, je Typ und Belastung abweichend): ABS 80, PC 120,
  POM 100, PA6 100, PA66 100, PEEK 250, PET 100, PTFE 260, PVC hart 60, PP 100, PE-HD 80, PMMA 80, Epoxidharz 120, PA66-GF30 120 °C.
* **Elastomere** (5, Datenblattrichtwert): NR 70, EPDM 120, NBR 100, FKM 200, VMQ 200 °C.
* **Metalle** (9): Temperatur, bis zu der die in der Bibliothek hinterlegten 20-°C-Kennwerte näherungsweise gelten (darüber fallen Festigkeit und E-Modul ab):
  Baustahl 400 °C (DIN EN 1993-1-2, Streckgrenze fällt ab 400 °C), Aluminium Standard 150 °C (DIN EN 1999-1-2, Richtwert Dauerbetrieb), Edelstahl 400,
  Werkzeugstahl 300, Titan 300, Grauguss 300, Kupfer 200, Messing 200, Aluminium 7075 120 °C (Richtwerte, Dubbel).
  **Alle Werte sind Richtwerte und vor der Nutzung mit dem Datenblatt der Type zu prüfen** (wie die übrigen Bibliothekswerte).
* **Wirkung:** nur ein Hinweis im Ergebnis (kein Abbruch, keine Änderung der Mechanik): „Werkstoffgrenze überschritten“ mit Bauteil, größter Temperatur,
  Ort x/y/z, Anteil der Knoten darüber und Abhilfe; Ergebnisbaum „Wärmebilanz“ (Zeile ⚠) und Bericht 3.7. E-Modul und Festigkeit bei hoher Temperatur
  bleiben Sache der temperaturabhängigen Werkstoffdaten (WD1, Exact).
