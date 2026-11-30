# 47 – Wärmedehnung (ΔT je Bauteil, ab v4.3.0, Pakete W1 und W2)

[← Hauptdokument](00_INDEX.md)

Temperaturänderung ΔT (K) gegenüber dem spannungsfreien Zustand, je Bauteil konstant, linear-elastisch (seit TR2, v5.3.29,
im Modus Rapid auch aus dem berechneten Temperaturfeld: Abschnitt „Temperaturfeld“). Kern im Solver
und in der Python-Schnittstelle (W1); Eingabe in der Oberfläche, Lastfalltabelle, Modellprüfung und die Validierungsfälle
W1–W4 (W2, v4.3.2) stehen im Abschnitt „Oberfläche“ weiter unten.

## Modell

* **Randbedingung** `{"type": "temperature", "art": "temperatur", "value": ΔT, "part_idx": Bauteil oder None}` – keine
  Flächen; `part_idx = None` gilt für alle Bauteile. Erzeugen, Speichern und Laden: `bc_arten.temperatur_bc`,
  `temperatur_speichern`, `temperatur_laden` (Felder `TEMPERATUR_FELDER`). Mehrere Angaben für dasselbe Bauteil im selben
  Lastfall addieren sich.
* **Werkstoff**: `alpha` (linearer Wärmeausdehnungskoeffizient, 1/K) im Werkstoff-Dict (`materials._FELDER`); die
  mitgelieferte Bibliothek `src/data/werkstoffe.json` hat für jeden Werkstoff `alpha` und `alpha_quelle`
  (Normen DIN EN 1993-1-1, DIN EN 1999-1-1, DIN EN 10088-1 bzw. Richtwerte aus Dubbel und Saechtling, 20–100 °C bzw. um
  23 °C). Fehlt α bei einem Bauteil mit ΔT ≠ 0 → `ValueError` „… kein Wärmeausdehnungskoeffizient α …“ (Rechnung stoppt).
* **Anfangsdehnung** ε0 = α·ΔT·[1, 1, 1, 0, 0, 0], Spannung **σ = C(ε − ε0)**. Für isotropen Werkstoff ist
  C ε0 = s·m mit **s = E·α·ΔT/(1 − 2ν)**, m = [1, 1, 1, 0, 0, 0]: die Wärmedehnung wirkt wie eine hydrostatische
  Anfangsspannung −s je Bauteil.
* **Ausgegebene Dehnungen** sind Gesamtdehnungen ε = B u (inkl. α·ΔT) – wie mit einem Dehnmessstreifen gemessen; die
  Spannungen enthalten den Abzug.
* **Lastfälle**: ohne Tabelle wirkt ΔT in allen Lastfällen. Mit Tabelle steht je Lastfall **ΔT in K** (wie bei Lasten,
  0 = aus): `load_cases = {"1": 0, "2": 100}` heißt ΔT nur in Lastfall 2 (`ui/load_case_table`: `case_value`/`bc_in_case`,
  Sonderfall `temperature`; fehlt ein Lastfall in der Tabelle, gilt `value`). ΔT je Lastfall verschieden: Zelle in der
  Spalte „LF k“ der Zeile „Temperatur“ (W2) oder `fem_api.setze_temperatur(…, lastfall=k)` (legt ΔT in k und 0 in den
  übrigen Lastfällen an; bis W1 stand dort 1/0 als Kästchen – ein Wert 1 bedeutet jetzt 1 K).

* **Lastschritte** (ab v4.3.1/v4.3.2, L2a/L2b, [48](48_lastschritte.md)): ΔT ist eine Last mit Faktor je Schritt
  (`bc["schritte"] = {"k": Faktor}`, `fem_api.setze_schritt`); ohne Angabe wirkt sie im letzten Schritt. Eine Schraube,
  die in einem früheren Schritt angezogen wurde, ist danach eingefroren – ihre Kraft ändert sich mit der Wärmedehnung
  (Stahlschraube in Aluminiumhülse: ΔF_S aus der Steifigkeit, Prüfung LS7). ΔT schon im Anziehschritt bedeutet „bei dieser
  Temperatur angezogen“ (F_S bleibt F_V). Mit nur einem Schritt gleicht die Kraftsteuerung der Schraube die
  Wärmedehnung weiter aus (`F_th`), wie bisher.

## Last: äquivalente Knotenkräfte (`WarpSolver._waermelast`)

f = Σ_Zellen ∫ Bᵀ C ε0 dV = s·Σ_g w_g f_g Bᵀ_g m mit denselben 27 Gauß-Punkten und Füllanteilen (`_gp_gewichte`, Stufen
0…`CUT_LEVELS`) wie die Steifigkeit – dieselbe Technik wie die Schraubenvorspannung (dort −∫ Bᵀ σ0 dV). Randzellen
erhalten zusätzlich den Anteil `CUT_STAB`·(volle Zelle), weil ihre Matrix `+ 1e-4·K_std` enthält (`cut_cells_gpu.cc_ke_kernel`).
Damit gilt K·(α·ΔT·x) = f exakt: eine freie Wärmedehnung ist auch in Randzellen spannungsfrei (Messung unten). Die
Zusatzmoden (inkompatible Moden) erhalten keine Last, da ∫(G − Ḡ) dV = 0 je Zelle. Die Last ist in sich im Gleichgewicht
(Resultierende und Moment 0) und wird zu `f_cpu` addiert – sie geht daher wie eine äußere Last in Kontaktiteration,
Schraubenskalierung, Lastfälle und Lagerreaktionen ein. Zusammenbau mit `np.bincount` (volle Zellen: ein fester
24er-Vektor je Zelle, nur Randzellen mit eigenen Gewichten), Speicher ~200 Byte je Zelle mit ΔT.

## Spannungspfade mit Abzug der Anfangsdehnung

| Pfad | Funktion / Stelle | Umsetzung |
|---|---|---|
| Elementspannung (Zellmitte) | `compute_stresses_kernel` → `raw_stresses` in `solve()` | `raw_stresses[:, :3] −= s(Bauteil der Zelle)`, vor `compute_invariants` (σ_vM, Hauptspannungen der Zellen) |
| Knotenspannung innen (L2-Projektion) | `l2_recovery_kernel`, `l2_normalize_kernel` | `nodal_stresses_cpu[:, :3] −= s(Bauteil des Knotens)` (nur Knoten mit Zellen) |
| Randschicht (Patch-Rückgewinnung mit Randbedingung) | `boundary_spr_kernel`, Bedingungen aus `_surface_conditions` | Kernel setzt (C ε)_nn = sp; gefordert σ_nn = sp → **sp + s** an den Kernel übergeben (Kopie, kein neuer Kernel); danach Abzug wie innen |
| Kontaktflächen (σ_n = −p) | wie Randschicht (`_surface_conditions` mit `contact`) | dieselbe Verschiebung von sp |
| Lagerreaktions-Spannung an festen Lagern | `_support_reaction_stresses(…, e0_node=)` | tangentiale Gesamtdehnung 0 ⇒ σ_tt = ν/(1−ν)·σ_nn − E·α·ΔT/(1−ν); Dehnungen ε = C⁻¹σ + α·ΔT·m |
| Fehlerschätzer | `stress_error_kernel` | unverändert: vergleicht C ε (Knoten) mit C ε (Gauß-Punkte), s je Bauteil hebt sich auf |
| Knotenkräfte der Elemente (Schnittkräfte) | `compute_Ap_kernel` → `nodal_forces` | innere Kraft ∫ Bᵀ C(ε − ε0) dV = K_elem u − f_th |
| Lagerreaktionen | `_reaction` (K_eff u − f) | f enthält f_th (über `f_cpu`) |
| Schraubenkraft (kraftgesteuerte Vorspannung) | `axial_force`/`solve_linear` | Anteil −s·A der erwärmten Schraube (`b["F_th"]`) in Skalierung und Ausgabe; **nicht durch einen Test abgedeckt** |

Ausgabe `results["temperature"]` = {Bauteil: {dT, alpha, s}} (leer ohne ΔT); Konsolenzeile „Wärmedehnung: Bauteil …“.

**TR2 (v5.3.29):** alle Pfade nehmen s je Knoten bzw. je Zelle über `_th_knoten(th, node_part)` / `_th_zellen(th)` – beim
Temperaturfeld aus dem Feld, sonst wie oben je Bauteil (gleiche Zahlen). Randschicht/Kontaktflächen: die Bedingung gilt am
Oberflächenpunkt (bis 1–2 Voxel vom Knoten), daher dort s **am Oberflächenpunkt** (`_feld_am_flaechenpunkt`, trilinear aus
den Gitterecken) statt am Knoten – mit s des Knotens zeigte der freie Stab TH7R 3,3 MPa statt ≈ 0 an der Stirnfläche.
Fehlerschätzer unverändert (vergleicht C ε geglättet ↔ roh, s fällt heraus). Schraubenkraft `F_th`: s je Bauteil = Mittel
des Felds über die Zellen der Schraube (Näherung, nicht durch einen Test abgedeckt).

## Temperaturfeld (TR2, v5.3.29, Rapid; Exact siehe nächster Abschnitt, TM4)

Mit Wärme-Randbedingungen (Typ `"thermal"`, Doku 60) rechnet Rapid zuerst die Temperatur (`physics/waerme.py`) und nimmt das
Feld als Wärmedehnung in die Mechanik (einseitige Kopplung, kein E(T), Entscheid):

* **ΔT je Knoten** = T − T_Bezug (Bezugstemperatur projektweit, Standard 23 °C). Je Bauteil c = E·α/(1 − 2ν).
* **Last** `WarpSolver._waermelast_feld`: s_g = c·Σ N_i(g)·ΔT_i an den 27 Gauß-Punkten (trilinear), f = Σ_g w_g s_g Bᵀ_g m mit
  denselben Gewichten wie `_waermelast` (Füllanteile der Randzellen + `CUT_STAB`); in Blöcken zu 200 000 Zellen. Für
  konstantes Feld gleich `_waermelast` (Prüfung: Δu 4·10⁻¹² mm, Δσ 6·10⁻⁵ MPa).
* **Spannung** σ = C ε − s·m mit s je Knoten (`s_node`), je Zellmitte (`s_cell` = Mittel der 8 Knoten) – Pfade siehe oben.
* **ΔT je Bauteil** bleibt als einfache Eingabe ohne Wärme-Randbedingungen. Sind beide da, **gilt nur das berechnete Feld** (seit TM4, v5.3.30;
  vorher überlagert): `WarpSolver.solve` nimmt die ΔT-Randbedingungen aus der Rechnung und meldet „Temperaturänderung ΔT je Bauteil nicht
  berücksichtigt“ (Modellwarnung); die Prüfliste warnt vorher in beiden Modi (Handgriff „ΔT je Bauteil entfernen“).
* **Lastschritte**: je Schritt die Faktoren der Wärme-Randbedingungen (`waerme.schritt_faktoren`); alle 0 → keine
  Wärmedehnung in diesem Schritt (Standard ohne Angabe: nur im letzten Schritt, wie ΔT), gleiche Faktoren wie im letzten
  Schritt → dasselbe Feld, sonst eine eigene Wärmerechnung für den Schritt (`WaermeRapid.rechne(…, schritt=k)`).
* **Fehlt α** bei einem Bauteil mit ΔT ≠ 0 im Feld → `ValueError` wie bei ΔT je Bauteil; Topologieoptimierung → Fehler.
* **Ausgabe** `results["temperatur_feld"]` = {Bauteil: {dT_min, dT_mittel, dT_max, alpha}} (Zellmittel; leer ohne Feld),
  Konsolenzeile „Wärmedehnung aus dem Temperaturfeld: Bauteil …“. `results["temperature"]` bleibt ΔT je Bauteil.

Prüfung `tests/test_tr2.py` (28 Prüfungen) und Fälle TH7R/TH8R (Doku 30): freier Stab mit ΔT(x) linear spannungsfrei
(Verlängerung α·∫ΔT dx exakt), längs gesperrter Stab mit Gefälle über die Höhe σ_xx(y) = −E·α·ΔT(y) (±0,5 %). Ein längs
veränderliches ΔT in einem nur an den Enden gesperrten Stab gibt dagegen eine konstante Normalkraft (Gleichgewicht),
σ_xx = −E·α·ΔT_mittel – deshalb prüft TH8R das Gefälle über die Höhe (Doku 33 „TR2“).

## Temperaturfeld aus der Wärmerechnung im Modus Exact (TM4, v5.3.30)

Im Modus Exact rechnet CalculiX zuerst die Temperatur (eigener Lauf, Doku 51 § 13) und liest sie danach in der Mechanik als
Anfangsdehnung (einseitige Kopplung Temperatur → Spannung, Doku 60 § 4.4). Ergebnis eines Laufs: Verformung, Dehnung und Spannung
**mit** der Wärmedehnung α·(T − T_Bezug) – kein zweiter Rechenauftrag nötig.

* **Schreiben** (`praezise/inp_schreiben.py`, `InpSchreiber.waerme_dt`): als absolute Knotentemperatur T = T_Bezug + ΔT in einem
  `*TEMPERATURE`-Block je Knoten (Netzknoten 1…n; die Hilfsknoten der Federn bekommen T_Bezug); Anfangstemperatur `*INITIAL CONDITIONS`
  überall T_Bezug (Bezugstemperatur des Projekts, Standard 23 °C). Gewählt wurde die Knotenliste statt `FILE=….frd`: robust gegen
  Hilfsknoten und die Knotenkopien des Vorspannschnitts (Schraube), die in der Wärmerechnung dieselbe Temperatur wie ihr Original
  haben (Doku 51 § 13). Die Wärmedehnung ist α·(T − T_Bezug); temperaturabhängige Werkstoffe (WD1, Doku 52) werten die Datensätze an der
  **berechneten** Temperatur aus (Hinweis, wenn sie außerhalb der Daten liegt: `rechnung.temperaturen_pruefen`, kleinste und größte Temperatur je Bauteil).
* **Lastschritte** (`rechnung._waerme_dt`): Die Wärmerechnung gilt mit den Faktoren des letzten Schritts. Für frühere Schritte steht ein
  Vielfaches davon, wenn alle Faktoren der Wärme-Randbedingungen im gleichen Verhältnis stehen (die Wärmeleitung ist linear; Standard:
  Faktor 0 vor dem letzten Schritt → dort keine Wärmedehnung); sonst gibt es für diesen Schritt eine **eigene Wärmerechnung**
  (`waerme_lf<k>_s<j>`). Das Feld wächst im Schritt wie die Lasten linear vom Feld des vorigen Schritts zum Feld dieses Schritts
  (Vorschritt: kleiner Anteil); unveränderte Felder werden nicht noch einmal geschrieben. Option „ein Schritt“: Feld wächst mit der Last.
* **ΔT je Bauteil neben Wärme-Randbedingungen** gilt nicht (nur das berechnete Feld, Hinweis im Ergebnis, Prüfliste warnt).
* **Fehlt α** bei einem Bauteil mit ΔT ≠ 0 im Feld: `AuftragFehler` mit Bauteilname, kein stilles Nullergebnis. Die Prüfliste warnt vor der
  Rechnung (Wärme-Randbedingungen und Lager/Lasten, Werkstoff ohne α; Handgriff „Werkstoff öffnen“), in beiden Modi.
* **Ergebnis**: Temperatur, ΔT, Wärmestromdichte, Gefälle und Wärmebilanz stehen im selben Ergebnis wie Verformung und Spannung; Hinweis
  „Wärmedehnung aus der berechneten Temperatur berücksichtigt“ (mit ΔT-Bereich).

Validierung (Doku 60 § 6, Fälle in `validation/cases/`, Gruppe Präzise): **TH7** freier Stab 100 mm, T 123/23 °C an den Enden → linear
ΔT(x) = 100·(1 − x/100) K: u_x(100) = α·(5000 − 25/3) = 0,0599 mm (Abweichung 7·10⁻⁷ relativ), σ_vM ≈ 0 (5·10⁻⁵ MPa); **TH8** längs
gesperrter Stab, T 123/23 °C über die Höhe: σ_xx(y) = −E·α·ΔT(y) bei y = 2/5/8 mm (Abweichung ≤ 8·10⁻⁵ relativ), σ_yy ≈ 0. Gleiche
Geometrie und Sollwerte wie TH7R/TH8R (Rapid). `tests/test_tm4.py` (20 Prüfungen, ~26 s: mehrere Lastfälle, Lastschritte, ΔT-Konflikt, Bezugstemperatur, α fehlt,
Option „ein Schritt“, Rapid-Regel), `tests/test_tm4_bericht.py` (Bericht, Export, Vergleich, Prüfliste; Rapid und Exact).

## Schnittstelle

`Projekt.setze_temperatur(bauteil, dT, lastfall=None)` (Index, Name oder None = alle Bauteile; dT = 0 entfernt die
Angabe; `lastfall=k` legt die Kästchen-Tabelle 1 in k, 0 in den übrigen derzeit vorhandenen Lastfällen an).
α über `setze_material(alpha=1.2e-5)` bzw. `setze_material(bauteil, alpha=…)`. Siehe [37](37_python_schnittstelle.md).

## Prüfung (`tests/test_waermedehnung.py`, 37 Prüfungen, Stahl E 210 000, ν 0,3, α 12·10⁻⁶, ΔT 100 K; Fall 10 ABS)

| Fall | Soll (Handrechnung) | Ergebnis |
|---|---|---|
| Freier Würfel 20 mm, 3 Symmetrieebenen, Auflösung 20 | σ = 0, u = α·ΔT·x | max σ_vM 0,016 MPa (Bezug E·α·ΔT = 252 MPa), Abweichung u 1·10⁻⁸ mm |
| Freier Viertelzylinder R 10 (Randzellen), 24 | σ = 0, u = α·ΔT·x | max σ_vM 0,038 MPa, Abweichung u 6·10⁻¹⁰ mm |
| Stab 100 × 10 × 10, beide Stirnflächen gleitend, 50 | σ_xx = −E·α·ΔT = −252 MPa | −252,016 … −251,977 MPa an allen Knoten, Querspannungen ≤ 0,027 MPa |
| Würfel, alle Flächen fest, 20 | σ = −E·α·ΔT/(1−2ν) = −630 MPa | innen ±0,017 MPa, an den Lagerflächen (Lagerreaktions-Spannung) ±0,27 MPa |
| Bimetall Stahl/„Al“ (E 70 000, α 23·10⁻⁶, gleiches ν), 2 + 2 mm, L 80, verbunden, 160 | Timoshenko (1925): κ = 3,8077·10⁻⁴ 1/mm | 3,8076·10⁻⁴ (−0,00 %) |
| Bolzen R 10 in Hülse R 20 (reibungsfrei, EVZ), nur Bolzen erwärmt, 64 | Lamé: p = E·α·ΔT(c²−b²)/(2(1−ν)c²) = 135 MPa; σθ innen 225, außen 90; Bolzen σ_r = −135, σ_z = −333 MPa | p +0,07 %, σθ innen −3,63 %, außen +0,45 %, σ_r −0,17 %, σ_z −0,04 % |
| Fehlt α | Meldung | „… kein Wärmeausdehnungskoeffizient α …“ |
| T01-Zugstab über fem_api, ΔT nur in Lastfall 2 | LF 1 unverändert, LF 2 Δl = α·ΔT·L = 0,12 mm | LF 1 ±4·10⁻¹², LF 2 0,120000 mm, σ_vM ≤ 0,016 MPa; Kraft + ΔT = Überlagerung (2·10⁻⁹) |
| Stab 100 × 10 × 10, nur Stirnfläche x = 0 **fest** (TH1), 50 | u_x(L) = α·ΔT·L = 0,12 mm (±5 %), Lagerfläche u = 0, fern der Einspannung σ = 0 | 0,12141 mm (+1,17 %, Querdehnungsbehinderung an der Einspannung), 36 Lagerknoten |u| = 0, σ_vM (x ≥ 50) 0,016 MPa, an der Einspannung bis 369 MPa |
| Lochplatte (Beispiel) ABS, E 2200, α 90·10⁻⁶, ΔT 50 K, Lager an x = +50 (TH1), 200 | Prüfliste warnt bei gleitendem Lager; nach „Lager auf Fest stellen“ Lagerfläche u = 0, σ an der Einspannung ≈ E·α·ΔT = 9,9 MPa | Warnung + Handgriffe ok; 603 Lagerknoten |u| = 0, Median σ_vM 13,8 MPa (max 35 MPa an den Ecken) |

## Oberfläche (W2, v4.3.2)

*Ab v5.3.25 (TM1) gibt es zusätzlich die Wärme-Randbedingungen auf Flächen, Bezug- und Anfangstemperatur und λ/c im Werkstoff
(Temperaturanalyse, Doku 60 § 4, Doku 11 „Kennungen“). Das ΔT je Bauteil unten bleibt unverändert; sein Feld heißt jetzt
„Temperaturänderung ΔT (ganzes Bauteil) (K)“. Die Bezugstemperatur (Standard 23 °C) ist der spannungsfreie Zustand der Wärmedehnung
im Sinne von Doku 60.*

* **ΔT je Bauteil**: im Eigenschaftsfeld eines Bauteils (Modellbaum → Bauteil) das Feld „Temperaturänderung ΔT (K)“ (Enter
  übernimmt, 0 entfernt) oder Rechtsklick auf das Bauteil → **Temperatur ändern …**. Code: `bauteile.py`
  `setze_bauteil_temperatur`, `on_temperatur_aendern`; die Angabe ist eine Randbedingung `bc_temperatur_<Bauteil>` mit
  Zeile „Temperatur [ΔT = … K (Bauteil)]“ im Baum (Haken = aktiv, Löschen und Rückgängig wie bei den übrigen
  Randbedingungen). Die Zeilen werden in `_temperatur_zeilen_sync` aus `self.bcs` hergestellt (nach Laden, Rückgängig,
  Eingabe); Schlüssel aus der Schnittstelle (`temperatur_k`) werden dabei auf `bc_…` umbenannt.
* **α im Werkstoff**: Werkstoffdialog, Feld „Wärmeausdehnung α (10⁻⁶/K)“ (leer = keine Wärmedehnung, gültig 0 ≤ α < 1000·10⁻⁶);
  die Werkstoffliste füllt α aus der Bibliothek (`werkstoffe.json`), „Als eigenen Werkstoff speichern“ übernimmt es.
  Intern 1/K (`_material_aus_feldern(…, input_alpha)`). Das Eigenschaftsfeld des Bauteils zeigt α oder „nicht angegeben“.
* **Einheit**: Größenart `T` in `units.py` (immer K, Temperaturdifferenz = °C-Differenz; wird von keinem Einheitensystem
  umgerechnet).
* **Lastfalltabelle**: die Zeile „Temperatur …“ hat in jeder Spalte „LF k“ eine Zahlenzelle (ΔT in K, 0 = aus); neue
  Lastfall-Spalten übernehmen ΔT des Bauteils (wie ein Lager). Der Baumtext erhält „[LF …]“ nur, wenn ΔT nicht in allen
  Lastfällen wirkt.
* **Modellprüfung** (`preflight.py`): ΔT ≠ 0 bei einem Bauteil, dessen Werkstoff kein α hat → **Fehler** „Wärmeausdehnungskoeffizient
  fehlt“ (Rechnung wird gar nicht erst gestartet); ΔT ohne jedes Lager/jede Verschiebung → **Hinweis** „Temperaturänderung
  ohne Lager“ (freie Dehnung ist zulässig und spannungsfrei, das Bauteil bewegt sich aber als Starrkörper). Die Temperatur
  meldet kein „Randbedingung ohne Fläche“ mehr.
* **Prüfliste vor dem Rechnen** (TH1, v5.3.16, `fenster/pruefliste.py`): ΔT an einem Bauteil, das **nur gleitend** gelagert
  ist und dabei nicht in drei Richtungen gehalten wird (Rang der Lagernormalen < 3, kein festes Lager, keine Verbindung zu
  einem fest gelagerten Bauteil) → **Warnung** „… dehnt sich frei aus: Verschiebung auch an der Lagerfläche, praktisch
  keine Spannungen“ mit „Zeigen“ und Handgriff **„Lager auf Fest stellen“** (`_lager_auf_fest`). Symmetriemodelle mit drei
  gleitenden Ebenen (W1) melden nichts. Anlass Nutzerprüfung T09: das Beispiel Lochplatte hat ein Loslager; mit ΔT kam
  genau die freie Dehnung heraus (u_x −0,45 … 0, u_y an der Lagerfläche bis 0,23 mm, σ_vM ≤ 0,025 MPa), erwartet war „fest“.
  Zweiter Punkt: Typ oder Wert einer Randbedingung im Eigenschaftsfeld geändert, „Anwenden“ nicht gedrückt
  (`_bc_offen`) → Warnung mit Handgriff **„Übernehmen“** (sonst rechnet der alte Stand).
* **Speichern/Laden und Rückgängig**: die Temperatur steht in der Projektdatei (`bcs`, Kennung `temperatur`); Rückgängig
  stellt sie samt Baumzeile her.
* **Test** `tests/test_waermedehnung.py` Abschnitt 8 (GUI-Weg): Eingabe über `setze_bauteil_temperatur` = Rechnung über die
  Schnittstelle (relative Abweichung der Verschiebungen 1,4·10⁻¹¹), Baumzeile, Rückgängig/Wiederholen, Werkstoffdialog
  (α-Feld), Lastfalltabelle (Zellen LF 1/LF 2), Projektdaten, Laden, Modellprüfung.

### Validierungsfälle (`validation/generate_cases.py`, Fälle W1–W4, alle ±1…5 %)

Stahl E 210 000, ν 0,3, α 12·10⁻⁶, ΔT 100 K (E·α·ΔT = 252 MPa); die Projektdateien tragen α (`material`), den Werkstoff je
Bauteil (`part_materials`) und die Temperatur (`bcs`, ohne Flächen).

| Fall | Modell | Sollwert (Handrechnung / Literatur) | Ergebnis |
|---|---|---|---|
| W1_Waermedehnung_Wuerfel_frei | Würfel 20, drei Gleitflächen, Auflösung 40 | u = α·ΔT·x = 0,024 mm (±1 %); σ_vM = 0 (±0,5 % von E·α·ΔT) | 0,000 % / 0,000 % / ≈ 0 |
| W2_Waermedehnung_Stab_gesperrt | Stab 100 × 10 × 10, Stirnflächen gleitend, 100 | σ_xx = −E·α·ΔT = −252 MPa (±2 %), σ_yy = 0 | −252,000 / −252,001 MPa, σ_yy 0,0002 MPa |
| W3_Waermedehnung_Bimetall | Stahl/Alu 2 + 2 mm, L 80, verbunden, Einspannung, 160 | u_z(Ende) = −κ L²/2 = −1,2185 mm, κ nach Timoshenko (1925) (±5 %) | −1,2476 mm (−2,40 %) |
| W4_Waermedehnung_Huelse_Bolzen | Viertel, Bolzen R 10 in Hülse R 20, reibungsfrei, nur Bolzen erwärmt, 64 | Lamé: p = 135 MPa; σ_r Bolzen −135, σ_z −333, σθ Hülse r 10,5: 208,3 / r 19,5: 92,3 MPa (±5 %) | +0,17 % / +0,04 % / −2,08 % / +0,59 % |

W3 liegt mit −2,4 % schlechter als die Krümmungsanpassung im Test (−0,00 %): die Endverschiebung enthält den Einfluss der
Einspannung (Endquerschnitt), nicht nur die Krümmung.

## Grenzen (Stand W2, ergänzt TH1)

* „Fest“ sperrt x, y, z an allen Knoten der gewählten Fläche (TH1 gemessen: Lochplatte 2005 Lagerknoten bei Auflösung 400,
  |u| = 0; Exact-Gegenrechnung gleiche Verschiebungen u_x −0,4767, u_y ±0,2327 mm). Die Spannungsspitze an den Ecken
  der Einspannung ist singulär und netzabhängig (Rapid 47 MPa bei 0,25 mm Voxeln, Exact 34 MPa bei h 2 mm) – zum Ablesen
  den Wert etwas abseits der Ecke nehmen.

* ΔT je Bauteil konstant; kein Temperaturfeld, keine temperaturabhängigen Werkstoffwerte.
* **Topologieoptimierung**: ΔT → `ValueError` (Last müsste mit der Dichte skaliert werden).
* **Submodell** ([38](38_submodell.md)): die Wärmelast im Submodell ist nicht eingebaut (nur der Schnittrand aus der
  Grobrechnung) – mit ΔT nicht verwenden. Mit Lastschritten kommt der Schnittrand aus dem **letzten** Schritt, das Submodell
  rechnet einen Schritt (Hinweis im Bericht, [48](48_lastschritte.md) § 7).
* **Lastschritte und Topologie**: Angaben für mehrere Schritte weist `topopt.check_supported` mit Meldung ab.
* „Modell austauschen“ und „Gitter ausrichten“ übernehmen nur Randbedingungen mit Flächen – eine Temperatur bleibt dabei
  nicht erhalten und ist danach neu einzugeben (Bauteilindizes können sich ändern).
* Oberflächenspannung an gekrümmten Bohrungen: σθ an der Hülseninnenseite −5,05 % bei Auflösung 48 (rein mechanisch
  mit Innendruck −3,8 %), −3,6 % bei 64 – Eigenschaft der Randschicht-Rückgewinnung, nicht der Wärmedehnung
  ([33](33_entscheidungen_messwerte.md) „W1“).
