# 48 – Lastschritte (Belastungsreihenfolge: erst Vorspannung, dann Betriebslast) (Entwurf v4.3.0 L1, Kern v4.3.1 L2a, Oberfläche v4.3.2 L3)

[← Hauptdokument](00_INDEX.md)

**Stand: umgesetzt** (L2a Kern v4.3.1, § 6; L2b Zwischenspeicher/Schnittstelle v4.3.2, § 7; L3 Oberfläche und Validierung
v4.3.2, § 8: Schritt-Tabelle, Auswahl „Schritt k von N“, Speichern/Laden, Fälle LS1/LS4/LS5/LS7/LS8/LS8G in der Suite).
Seit GL1 (v5.1.0, § 6.4) behoben: Gleiten über der Rutschgrenze (LS5/LS6/LS8G konvergiert) und LS3 Gleitfläche; LS7 erklärt
(Lager „Fest“ sperrte die Wärmedehnung der Mutter) und auf Entscheid auf ein radial freies Lager umgestellt (§ 6.4). §§ 1–5 sind
der Entwurf aus L1 (Ist-Stand vor L2a).
Messungen: `tests/messung_lastschritte.py`, Versuchsprotokoll [33](33_entscheidungen_messwerte.md) „L1“.

## 1. Ist-Stand: ein Lastschritt

Heute gibt es genau **einen** Lastschritt (proportionale Belastung, [25](25_kontakt.md) § 4 und § 11). Alle
Randbedingungen eines Lastfalls wirken gleichzeitig; die Kontaktschleife sucht nur den Kontaktzustand dazu.

| Baustein | Funktion (Datei) | Verhalten heute |
|---|---|---|
| Vorspannlast | `WarpSolver.solve`, Zweig `Art.SCHRAUBE` (`physics/solver.py`) | Anfangsspannung σ0 = F/A·(a⊗a) in allen Zellen des Schraubenbauteils, Last `f_pre = −∫Bᵀσ0 dV` (27 Gauß-Punkte, Füllanteile `_gp_gewichte`). Je Schraube ein Eintrag in `bolts` (`f_pre`, `Bint`, Mittelschnitt `sec_cells`). |
| Kraftsteuerung | `solve_linear` (in `solve`) | Je Lösung: `u_ext` (äußere Last + Kontaktkräfte) und je Schraube `u_pre` (nur `f_pre`); Skalierungen `scales` aus dem Gleichungssystem `Mx·scales = F − F_ext` so, dass die Axialkraft im Mittelschnitt (`axial_force`) **genau F** ist. Kosten: 1 + n_Schrauben PCG je Lösung. |
| Kontaktschleife | `solve`, Schleife `for it in range(max_it)` | Augmented Lagrange (Uzawa) um den PCG; je Runde `solve_linear(f + f_c)` → **die Vorspannung wird in jeder Kontaktiteration neu auf F skaliert** („Teilproblem dort linear“, Kommentar am Kopf von `axial_force`). |
| Haften/Gleiten | `ContactModel.update` (`physics/contact.py`) | Prüfkraft T = −k_t·S mit S = **Gesamtschlupf seit u = 0** (`g = g0 + s`, tangential `g0 = 0`); \|T\| ≤ μF_n → Haften, sonst Gleiten (Kraft μF_n, Richtung gedreht, konsistente Tangente). Keine Vorgeschichte. |
| Zustand | `ContactModel.reset`, `_init_state` | Jede Rechnung beginnt bei λ = 0, Status aus dem Anfangsspalt, alles haftend. |
| Lastfälle | `MainWindow._bcs_for_load_case`, `ui/load_case_table.bc_in_case`; `on_solve` → `make_solver(…, setup_cache)` | Jeder Lastfall ist eine **eigene, unabhängige Rechnung** mit allen Lagern und seinen Lasten (auch der Vorspannung). |
| Zwischenspeicher | `_setup_begin` (`setup_cache`), `scache["contact"]` (Z6), `scache["mg"]`, `scache["supports"]` | Kontaktgeometrie (`ContactModel`) wird je Netz **einmal** gebaut und je Rechnung mit `cm.reset()` zurückgesetzt; Multigrid und Lager ebenso wiederverwendet. Zustand (λ, Status) wird **nicht** übernommen. |
| Wärmedehnung (W1) | `_waermelast`, `b["F_th"]` | Anfangsspannung −s·m der Schraube geht in `F_ext` ein und wird von der Kraftsteuerung **ausgeglichen**: die Schraubenkraft bleibt F, auch wenn sich Schraube und Platten unterschiedlich dehnen. |
| Topologie | `topopt.check_supported` | Kontakt und Schraubenvorspannung werden abgewiesen – Lastschritte betreffen die Topologie nicht. |

**Folgen eines Schritts** (gemessen, § 2):

1. **Schraubenkraft unter Betriebslast falsch.** Die Kraftsteuerung hält F_S = F_V fest, egal welche Last angreift. Unter
   axialer Betriebskraft F_A müsste F_S = F_V + Φ·F_A sein, die Klemmkraft F_K = F_V − (1 − Φ)·F_A. Heute: F_S = F_V,
   F_K = F_V − F_A – die Fuge wird um Φ·F_A zu stark entlastet, die Schraube um Φ·F_A zu schwach belastet (Ermüdung!).
   Dasselbe bei ΔT: die Wärmedehnung ändert die Schraubenkraft heute nicht.
2. **Rutschgrenze**: unter reiner Querlast bleibt F_K = F_V, die Rutschgrenze μ·n·F_V stimmt im Mittel. Mit
   gleichzeitiger Axiallast liegt sie heute bei μ·n·(F_V − F_A) statt μ·n·(F_V − (1 − Φ)·F_A).
3. **Reibungsgeschichte fehlt.** Der Schlupf, den schon das Anziehen erzeugt (Querdehnung unter der Klemmkraft), und der
   Schlupf aus der Betriebslast werden zusammen gegen μF_n geprüft. Punkte, die beim Anziehen schon gleiten, und Punkte,
   deren Vorspann-Schlupf der Lastrichtung entgegen- oder gleichgerichtet ist, werden falsch eingestuft.

## 2. Messungen (heute, ein Schritt)

Stahl E = 210 000 MPa, ν = 0,3, F_V = 10 000 N, h = 0,5 mm, Rechenweg wie im GUI.

### 2.1 Schraube in Hülse, Axiallast (Kraftverhältnis)

Schraube (ein Körper) Mutter Ø 24 × 8, Schaft Ø 8 × 40 (A_S = 50,27 mm²), Kopf Ø 24 × 8; Hülse Ø 20/10 × 40
(A_P = 235,6 mm², Schaft frei); Kopf/Mutter–Hülse „Verbund“; Mutter unten fest, F_A = 5 000 N auf den Kopf.
Handrechnung (Kopf/Mutter starr, gleiche Länge): Φ = δ_P/(δ_S + δ_P) = A_S/(A_S + A_P) = **0,1758**.

| Lauf | Schaftkraft (aus σzz) | Hülsenkraft |
|---|---|---|
| (a) nur F_V | 10 004 N | −9 997 N |
| (b) nur F_A (ohne Vorspannung) | 853 N → **Φ_FE = 0,1706 (−3,0 %)**; h = 1 mm: 0,1711 | +4 149 N |
| (c) F_V und F_A **ein Schritt (heute)** | **10 004 N** | −4 996 N |
| (a) + (b) = **zwei Schritte** (eingefrorene Verkürzung, linear) | **10 857 N** (Hand F_V + Φ·F_A = 10 879) | −5 848 N (Hand −5 879) |

**Befund:** ein Schritt hält die Schraubenkraft fest (10 004 N statt 10 879 N, −8,0 %), die Klemmkraft ist um Φ·F_A zu
klein (4 996 statt 5 879 N, −15 %). Zwei Schritte mit eingefrorener Verkürzung treffen die Handrechnung auf −0,2 %
(Schraube) bzw. −0,5 % (Hülse). Φ_FE liegt unabhängig von Voxelgröße (h = 1: 0,1711; h = 0,5: 0,1706) und Kopfdicke
(8 / 12 / 16 mm: 0,1706 / 0,1713 / 0,1710) 2,6–3,0 % unter der Handrechnung – Nachgiebigkeit der Übergangszone
Schaft/Kopf und Kopf/Hülse, nicht Kopfbiegung und nicht Diskretisierung. Lauf je 4–5 s.

### 2.2 Überlappstoß mit Schraube, Querlast, Reibung (Rutschgrenze)

Platte 1 x = −40…20, Platte 2 x = −20…40 (je 30 × 8 mm, Bohrung Ø 9), Schraube M8 als ein Körper (Mutter/Kopf Ø 16 × 6,
Schaft Ø 8, Spiel 0,5 mm), Kopf/Mutter „Verbund“, Fuge „Reibung“ μ = 0,2 (n = 1); Platte 1 Stirnseite fest, Querlast F_Q
auf die Stirnseite von Platte 2. Erwartung: Haften bis **F_Q = μ·n·F_V = 2 000 N**.

250 944 Voxel. Schlupf = mittlere Relativverschiebung u_x (Platte 2 − Platte 1) an vier Punkten um die Schraube.

| F_Q | F_Q/(μF_V) | Reibkraft | Normalkraft F_K | Schraube | gleitend / geschlossen | Schlupf | Kontakt-It. | Zeit |
|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0,6 N | 9 998 N | 10 000 N | 44,8 / 693,5 mm² (6 %) | 0,008 µm | 9 | 16,8 s |
| 1 000 | 0,5 | 999,3 N | 9 998 N | 10 000 N | 282,8 / 597,1 mm² (47 %) | 0,67 µm | 12 | 19,1 s |
| 1 800 | 0,9 | 1 773,6 N | 9 997 N | 10 000 N | 486,9 / 556,5 mm² (87 %) | 1,75 µm | 21 | 29,6 s |
| 2 200 | 1,1 | **1 995,1 N** (μF_K = 1 999,4; −0,2 %) | 9 997 N | 10 000 N | 527,2 / 540,8 mm² (97 %) | 5,79 µm | 125 | 115,1 s |
| 3 000 | 1,5 | 1 998,8 N | 9 997 N | 10 000 N | 500,3 / 514,4 mm² (97 %) | 23,3 µm | 150, **nicht konvergiert** (Gleichgewicht 1,5 %) | 137,2 s |

![Ein Schritt heute: Rutschgrenze, Schlupf, Kraftverhältnis](bilder/48_ein_schritt_heute.png)

**Befund:** bei **reiner Querlast** stimmt die Rutschgrenze schon heute (Reibkraft begrenzt auf μ·F_K, F_K = F_V, weil
die Kraftsteuerung F_S = F_V hält und die Querlast die Klemmkraft nicht ändert). Darüber trägt die Schraube den Rest
über Biegung (F_Q − Reibkraft = 205 N bei 2 200 N), der Schlupf steigt steil. Unterhalb der Grenze gleitet schon ein großer Teil der Fuge
(Teilgleiten am Rand der Druckzone, 47 % bei halber Grenzlast); schon die Vorspannung allein lässt 6 % der Fuge gleiten
(Querdehnung unter dem Kopf). **Genau diese 6 % sind die Reibungsgeschichte**, die ein Schritt nicht abbildet: im
Einschritt-Modell wird der Vorspann-Schlupf zusammen mit dem Last-Schlupf gegen μF_n geprüft. Die Klemmkraft sinkt durch
das Kippmoment des einschnittigen Stoßes kaum (9 997 N), die geschlossene Fläche aber deutlich (694 → 514 mm²).
Unterschied ein/zwei Schritte bei reiner Querlast: erwartet klein (nur Geschichte); messbar erst mit L2a (LS4–LS6).
Groß wird der Unterschied, sobald die Betriebslast die Schraube axial belastet (§ 2.1): Rutschgrenze heute
μ·(F_V − F_A), richtig μ·(F_V − (1 − Φ)·F_A) – mit Φ = 0,176, F_A = 5 kN: 1 000 statt 1 176 N (−15 %). Gemessen
im Fall LS8 (§ 4, geteilte Hülse): F_Q = 1 100 N mit F_A gleitet heute ganz (Reibkraft 997,7 N = μ·4 994 N, nicht
konvergiert), richtig wäre Haften.

Die schlechte Konvergenz im Gleiten (1,5·μF_V hier, LS8 mit F_A) lösen Lastschritte nicht – offener Punkt in
42 „Reibung im Gleiten konvergiert nicht sicher“.

## 3. Entwurf

### 3.1 Begriffe

* **Lastschritt** k = 1…N: Teile **einer** Rechnung, nacheinander; der Zustand am Ende von Schritt k (Verschiebung,
  Kontaktstatus, Kontaktkräfte, Reibschlupf, Schraubenverkürzung) ist der Anfang von Schritt k + 1. Innerhalb eines
  Schritts gilt wie heute proportionale Belastung (keine Geschichte im Schritt).
* **Lastfall** (Spalte der Lastfalltabelle): weiterhin eine **eigene Rechnung** – jede mit ihrer ganzen Schrittfolge.
  Schritte und Lastfälle sind unabhängig: Wert einer Last in Lastfall c und Schritt k = Wert(c) × Faktor(k).

### 3.2 Datenmodell (Randbedingung)

* **Schraube**: `bc["schritt"]` = Anziehschritt j (Standard 1). In Schritt j kraftgesteuert (wie heute: genau F im
  Mittelschnitt), ab Schritt j + 1 **eingefrorene Verkürzung**: die Skalierung `scales[j]` vom Ende des Schritts j bleibt
  fest, die Vorspannlast wird zur gewöhnlichen Last `scale·f_pre`, die Schraubenkraft folgt aus der Steifigkeit
  (`axial_force(u) + scale·F + F_th`). Vor Schritt j: Schraube spannungslos (Skalierung 0). Mehrere Schrauben mit
  verschiedenen Schritten = Anziehreihenfolge.
* **Lasten, vorgegebene Verschiebungen, ΔT, Schwerkraft**: `bc["schritte"] = {"1": 0.0, "2": 1.0, …}` Faktor je Schritt
  (wie `load_cases`); fehlt die Angabe → **Standard: 0 in den Schritten vor dem letzten, 1 im letzten**. Damit genügt für
  den Normalfall eine Schraube mit Last: Schritt 1 Anziehen, Schritt 2 Betriebslast – ohne jede Eingabe.
* **Lager und Kontakte**: in allen Schritten (Lager je Schritt ein-/ausschalten gehört nicht zu L2).
* **Schrittzahl** N = größter vorkommender Schritt; ohne Schraube und ohne `schritte`-Angaben N = 1 (Rechnung **bitgleich**
  wie heute). Mit Schraube und weiteren Lasten wird N = 2 zum **neuen Standard** (Regel „eine Solvervariante“: kein
  Schalter „wie früher“; Altprojekte mit Schraube und Betriebslast rechnen danach richtig, Abweichung in Doku 41 nennen).
* Neue Schlüssel `schritt`/`schritte` gehören in `_CACHE_SKIP_KEYS` (Lager-Zwischenspeicher wie `load_cases`) und in die
  Kennungsprüfung von `bc_arten` (Ganzzahl ≥ 1, Faktoren endlich).

### 3.3 Ablauf in `WarpSolver.solve` (L2a)

```
Aufbau einmal: Netz, Randzellen, Lager, Multigrid, Kontaktgeometrie (cm, Zwischenspeicher Z6), Schrauben (f_pre, Bint),
               Lastvektor je Last getrennt (f_i), damit f_k = Σ Faktor_i(k)·f_i ohne neues Abbilden
Zustand Z = {u, cm (λ, Status, Gleiten, kfac, Zeilenrichtungen, Gewichte), S_p, Schrauben-Skalierungen, Warmstarts}
cm.reset() nur EINMAL vor Schritt 1
für k = 1…N:
    f_k  = Σ Faktor_i(k)·f_i + Σ_{eingefroren} scale_j·f_pre_j (+ Wärmelast der in k aktiven ΔT)
    kraftgesteuert in k: Schrauben mit schritt == k  →  solve_linear wie heute, aber nur für diese u_pre_j
    Kontaktschleife wie heute, Start im Zustand Z (Warmstart u, λ, Status) – kein reset
    Ende: Z übernehmen; S_p fortschreiben (§ 3.4); scales der in k angezogenen Schrauben einfrieren;
          Ergebnis des Schritts k (Spannungen, Kontakt, Schraubenkräfte, Lagerreaktionen)
```

* **Kosten:** eingefrorene Schrauben brauchen **keinen** eigenen PCG mehr (heute 1 + n_Schrauben PCG je
  Kontaktiteration) – Schritt 2 ist je Iteration billiger als der heutige Einzelschritt. Schritt 1 (nur Vorspannung)
  konvergiert schnell (Überlappstoß: 9 Kontaktiterationen, 16,8 s).
* **Kontaktgeometrie je Schritt:** dasselbe `cm`-Objekt für alle Schritte, nur ein `reset()` vor Schritt 1. Die
  Geometrie wird damit auch mit Schritten **einmal je Rechnung** gebaut (heute schon über `scache["contact"]` einmal je
  Netz). Prüfung in L2a: „Kontakt-Geometrie:“ erscheint je Rechnung genau einmal, Schritt 2 ruft weder
  `ContactModel(...)` noch `reset()`. Multigrid: Kontaktfedern über `mg.update_contact(rows_k())` fortschreiben (wie
  zwischen Kontaktiterationen), keine Neuberechnung der Hierarchie; `mg_state["kd"]`/`["dirty"]` wie heute setzen.
* **Ergebnis:** `out` = Ergebnis des letzten Schritts (alle Schlüssel wie heute, Aufrufer unverändert), dazu
  `out["schritte"] = [Ergebnis Schritt 1, …, N − 1]` (gleiche Schlüssel, ohne `schritte`) und `out["schritt"] = N`;
  `bolt_forces` je Schritt. Speicher: wie ein weiterer Lastfall je Schritt.

### 3.4 Reibungsgeschichte (`ContactModel`, L2a)

Heute ist die tangentiale Prüfkraft T = −k_t·S mit dem **Gesamtschlupf** S seit u = 0. Neu je Reibpunkt ein
bleibender (plastischer) Schlupf **S_p** (3D-Vektor in der Tangentialebene, Anfang 0):

* Prüfkraft T = −k_t·(S − S_p). Umsetzung über den Anfangsspalt der Tangentialzeilen: `g0[r] = −S_p·row_dir[r]`
  (heute `g0 = 0` tangential, `contact.py` Aufbau `self.g0 = np.where(kind == ROW_NORMAL, cg0[rp], 0.0)`), damit
  `g = g0 + s` in `update` unverändert gilt; in `rhs_coefficients` erhalten auch **haftende** Tangentialzeilen
  `coef = −k·g0` (heute 0). Nach jeder Drehung der Zeilenrichtungen `g0` aus S_p neu projizieren.
* **Fortschreiben nur am Schrittende** (nicht je Iteration): Haften → S_p unverändert; Gleiten → S_p ← S + T/k_t mit
  der projizierten Coulomb-Kraft T (\|T\| = μF_n). Innerhalb eines Schritts bleibt die Rechnung damit identisch zu heute
  (N = 1 bitgleich), zwischen Schritten wirkt die Vorgeschichte.
* Abheben (Normalzeile offen) → S_p des Punkts auf 0 (kein Gedächtnis ohne Kontakt).
* Normalzeilen: λ und Status werden übernommen (Warmstart, keine Geschichte nötig – reibungsfreier Kontakt ist
  wegunabhängig, solange kein Status wechselt).

### 3.5 Wechselwirkungen

| Thema | Entscheidung |
|---|---|
| Mehr als zwei Schritte | Kern allgemein N (Anziehreihenfolge mehrerer Schrauben; Anziehen → ΔT → Betriebslast; Belasten → Entlasten zeigt den bleibenden Versatz nach Gleiten). Oberfläche L3 zunächst Spalte „Schritt“ mit Faktor je Schritt wie die Lastfalltabelle. |
| Lastfälle | Jeder Lastfall rechnet seine Schrittfolge. Sind die Randbedingungen der Schritte 1…m in allen Lastfällen gleich (Prüfsumme wie `_support_key`), wird der Zustand Z nach Schritt m im `setup_cache` gehalten und für die weiteren Lastfälle übernommen (**L2b**; spart je weiterem Lastfall die Vorspannrechnung). |
| Wärmedehnung (W1) | ΔT ist eine Last mit Faktor je Schritt (Standard letzter Schritt = Betriebszustand). Schraube in Schritt 1 bei ΔT = 0 angezogen, danach eingefroren → die Wärmedehnung ändert die Schraubenkraft (heute gleicht die Kraftsteuerung `F_th` aus). ΔT im Anziehschritt bedeutet „bei dieser Temperatur angezogen“. |
| Topologie | Ausgeschlossen: `topopt.check_supported` weist Kontakt und Schraubenvorspannung schon ab; `schritte`-Angaben werden dort mit einer Meldung abgewiesen (L2b). |
| Submodell | Randverschiebungen aus dem **letzten** Schritt; das Submodell selbst rechnet einen Schritt (Grenze nennen). |
| Konvergenzstudie (C1) | Bewertet das Ergebnis des letzten Schritts (unverändert). |
| Lagerreaktion, Schnittkräfte | Je Schritt mit dem Lastvektor dieses Schritts inkl. `scale·f_pre` der eingefrorenen Schrauben (`_reaction`, `f_cpu` je Schritt). |

## 4. Validierungsfälle mit Handrechnung

Stahl E = 210 000 MPa, ν = 0,3, F_V = 10 000 N, h = 0,5 mm; Geometrien wie § 2 (`messung_lastschritte.py`
`geometrie_axial`, `geometrie_quer`). Toleranzen ≤ ±5 % (Regel), in Klammern der heute gemessene Abstand der
FE-Rechnung zur Handrechnung, soweit schon ohne Lastschritte messbar.

| Nr. | Fall | Schritte | Handrechnung | Sollwert | Toleranz |
|---|---|---|---|---|---|
| LS1 | Hülse, Kraftverhältnis (Verbund) | 1: F_V · 2: F_A = 5 000 N auf den Kopf | Φ = δ_P/(δ_S + δ_P) = A_S/(A_S + A_P) = 0,1758 | Schritt 1: F_S = 10 000 N; Schritt 2: **F_S = F_V + Φ·F_A = 10 879 N** (heute als (a)+(b): 10 857, −0,2 %), **Hülse −(F_V − (1 − Φ)F_A) = −5 879 N** (−5 848, −0,5 %), Zusatzkraft Φ·F_A = 879 N (853, −3,0 %) | F_S, Hülse 2 %; Zusatzkraft 5 % |
| LS2 | Superposition reibungsfrei | zwei Würfel wie `test_contact` Fall 1 (Reibungsfrei, Symmetrielager): 1: p/2 · 2: weitere p/2 | linear, Status bleibt geschlossen → zwei Schritte = ein Schritt mit p | σzz = −p, Kontaktkraft p·A; **u und σ zwei Schritte gegen ein Schritt ≤ 1e-5 relativ** (Eigenstreuung des Kontaktwegs ~1e-6…2e-5, Doku 25 § 4 „Z6“) | 1e-5 relativ, σ 3 % zur Hand |
| LS3 | Schritt 2 ohne Last | Überlappstoß, 1: F_V · 2: nichts | Zustand bleibt | u, Kontaktkräfte, Schraubenkraft Schritt 2 = Schritt 1 (≤ 1e-5 relativ); Gleitfläche gleich | 1e-5 |
| LS4 | Rutschgrenze, Haften | Überlappstoß μ = 0,2, 1: F_V · 2: F_Q = 0,8·μF_V = 1 600 N | μ·n·F_V = 2 000 N | Reibkraft = F_Q, F_K = F_V, Schraubenkraft in Schritt 2 = F_V (Querlast ändert die Klemmkraft nicht) | Reibkraft 3 %, F_K 2 % |
| LS5 | Rutschgrenze, Gleiten | wie LS4, 2: F_Q = 1,2·μF_V = 2 400 N | Reibkraft = μ·F_K | Reibkraft = μ·F_K (heute ein Schritt bei 1,1·μF_V: 1 995 vs 1 999 N, −0,2 %); Restkraft F_Q − μF_K über die Schraube (Lagerreaktion − Reibkraft); Schlupf ≫ Haft-Schlupf | 5 % |
| LS6 | Entlasten (Reibungsgeschichte) | wie LS5, 3: F_Q = 0 | nach Gleiten bleibt Versatz; Gleichgewicht der Platte 2: Reibkraft = Querkraft der Schraube ≤ μ·F_K | bleibender Schlupf > 0 (ein Schritt kann das nicht), \|Reibkraft\| ≤ μ·F_K, Reibkraft + Schraubenquerkraft = 0 | Gleichgewicht 2 % |
| LS8 | **Rutschgrenze mit Axiallast** (Sollwert „haftet“ ab L2a: Haftkern > 0, Reibkraft < μF_K, Schlupf < 1/5 des Gleitfalls, § 6.4) | Hülse wie LS1, aber in z = 20 geteilt (Fuge „Reibung“ μ = 0,2; Kopf/obere und Mutter/untere Hülse „Verbund“); 1: F_V · 2: F_A = 5 000 N auf den Kopf und F_Q = 1 100 N auf den Mantel der oberen Hülse | F_K = F_V − (1 − Φ)·F_A = 5 879 N → μ·F_K = **1 176 N** (ein Schritt: F_V − F_A → 1 000 N) | Schritt 2: **haftet** (Reibkraft = F_Q abzüglich Schraubenanteil, gleitend < 50 % der Fuge), Fugen-Normalkraft F_K = 5 879 N; Kontrolle F_Q = 1 300 N > μF_K: Reibkraft = μ·F_K. **Heute (ein Schritt, 159 872 Voxel):** F_Q = 1 100 N mit F_A: Fugen-Normalkraft 4 994 N, **gleitet ganz** (235,5/235,5 mm²), Reibkraft 997,7 N = μ·4 994, Schlupf 7,2 µm, 150 Kontaktiterationen **nicht konvergiert** (Gleichgewicht 2,2 %, 190 s); ohne F_A: haftet (23,1/235,5 mm² gleitend, Reibkraft 1 062 N, Rest 38 N über die Schraube, Schlupf 0,23 µm, 3 It., 14 s). Ein Schritt stuft die Verbindung also falsch als rutschend ein. | F_K 2 %, Reibkraft 5 % |
| LS7 | Wärmedehnung nach dem Anziehen (nach W2) | Schraube Stahl in Hülse Aluminium (E 70 000, α 23·10⁻⁶), 1: F_V · 2: ΔT = +100 K beide | ΔF_S = (α_P − α_S)·ΔT / (1/(E_S A_S) + 1/(E_P A_P)) = 1,1·10⁻³ / 1,553·10⁻⁷ = **7 083 N** (Kopf/Mutter starr) | F_S Schritt 2 = 17 083 N (heute: 10 000 N, Kraftsteuerung gleicht F_th aus) | 5 % |

Zusätzlich in L2a (Tests, keine Suite-Fälle): N = 1 bitgleich zu heute (T08, T10, `test_contact`, K5/K6),
Anziehreihenfolge zweier Schrauben (Schraube 1 in Schritt 1, Schraube 2 in Schritt 2: Kraft von Schraube 1 sinkt um den
Anteil, den Schraube 2 die gemeinsamen Platten zusammendrückt – Vorzeichen und Gleichgewicht prüfen).

## 5. Grenzen und offene Punkte

* Weiter **kleine Verschiebungen und kleines Gleiten** (Kontaktpaare einmal bestimmt): ein Schritt mit großem Gleiten
  (Schlupf ≫ Voxel) bleibt außerhalb des Modells; die Schritte ändern daran nichts.
* **Keine Geschichte innerhalb eines Schritts** (proportional, wie heute). Wer Be- und Entlasten auflösen will, teilt in
  Schritte (LS6).
* **Gleiten konvergiert langsam** (Überlappstoß 1,1·μF_V: 125 Kontaktiterationen, 115 s; § 2.2). Schritt 2 startet zwar
  im Zustand von Schritt 1, die Zahl der Iterationen im Gleitschritt bleibt aber die eigentliche Laufzeitfrage
  (Hebel 1 im Zeitplan: Kontakt-Iterationen; semi-glattes Newton-Verfahren, Doku 31 § 4.5).
* Lager je Schritt ein-/ausschalten, Kontaktart je Schritt und Schritte im Submodell gehören nicht zu L2.
* Die Handrechnung des Kraftverhältnisses nimmt Kopf und Mutter starr an; die FE-Rechnung enthält ihre Nachgiebigkeit
  (Φ_FE 3 % kleiner, § 2.1) – deshalb ist die Zusatzkraft Φ·F_A mit 5 %, F_S und die Hülsenkraft mit 2 % geprüft.

## 6. Umsetzung L2a (v4.3.1): Schrittschleife, eingefrorene Schraube, Reibungsgeschichte

Versuche und Zwischenstände mit Zahlen: [33](33_entscheidungen_messwerte.md) „L2a“. Test: `tests/test_lastschritte.py`
(`--nur N1,LS1,LS2,LS3,LS5,LS8,REIHE`).

### 6.1 Datenmodell (`src/bc_arten.py`)

| Funktion | Inhalt |
|---|---|
| `anziehschritt(bc)` | `bc["schritt"]` der Schraube, Standard 1 (Ganzzahl ≥ 1, auch „2“/2.0) |
| `schritt_faktoren(bc)` | `bc["schritte"]` = {k: Faktor} einer Last (Schlüssel Ganzzahl ≥ 1, Faktor endlich), sonst None |
| `pruefe_schritte(bc)` | `SchrittFehler` (ValueError) mit Text: Angabe an einem Lager, `schritt` an einer Last, `schritte` an einer Schraube, ungültige Zahl |
| `schrittzahl(bcs)` | N = größter Anziehschritt bzw. Schritt einer Angabe; gibt es Schrauben **und** wirksame Lasten ohne Angabe (Wert ≠ 0), ist N mindestens letzter Anziehschritt + 1 (Schraube mit Betriebslast ohne Eingabe = 2 Schritte); sonst 1 |
| `schritt_faktor(bc, k, N)` | Faktor im Schritt k: aus der Angabe (fehlender Schritt → 0), ohne Angabe 0 vor dem letzten und 1 im letzten Schritt |

Lasten, vorgegebene Verschiebungen, Schwerkraft und Temperatur kennen `schritte`; eine vorgegebene Verschiebung wirkt in
**allen** Schritten als Zwangsbedingung (Faktor 0 = hält die Fläche bei u = 0 in der vorgegebenen Richtung). „schritt“
und „schritte“ stehen in `_CACHE_SKIP_KEYS`; `temperatur_speichern/laden` nehmen `schritte` mit.

### 6.2 Solver (`WarpSolver.solve`)

* **Abbilden einmal:** mit N > 1 wird nach jeder Randbedingung die Differenz von Knotenlast und Verschiebungsvorgabe
  abgelegt (`schritt_lasten`, `_schritt_last_ende`); `_schritt_last(k)` setzt `f_k = Σ Faktor·f_i` (+ Wärmelast des
  Schritts aus ΔT × Faktor, `th_schritte`) und `g_k = C⁺ Σ Faktor·b_i` (mit Starrkörperanteil `_g_heben`) zusammen.
  Starre Kopplung: Kraft/Moment × Faktor; Druckfläche in der Randschicht-Rückgewinnung: Druck × Faktor
  (`_surface_conditions(faktor=…)`).
* **Schrauben:** in ihrem Anziehschritt kraftgesteuert (`solve_linear` nur für `bolt_ctrl`), am Schrittende Skalierung
  eingefroren (`b["scale"]`); danach `scale·f_pre` als Last, Kraft = `axial_force(u) + scale·F + F_th`; vor dem
  Anziehschritt Skalierung 0 (spannungslos). Kraft je Schritt in `bolt_forces` des Schritts.
* **Kontakt:** dasselbe `ContactModel` für alle Schritte, `reset()` nur vor Schritt 1 (geprüft: „Kontakt-Geometrie:“
  und `reset()` je Rechnung genau einmal). Vor Schritt k > 1 werden Operator und Multigrid-Kontaktfedern auf den
  Zustand nach dem letzten Kontaktschritt nachgeführt (`set_contact` nur bei gedrehten Zeilen, `update_contact`; keine
  neue Hierarchie); die erste Runde ab Schritt 2 ist voll (nicht locker: der Start ist auskonvergiert, nicht geraten).
* **Reibungsgeschichte** (`ContactModel`): `S_p` je Kopplungspunkt, `g0` tangential = −S_p·Richtung (nach jeder Drehung
  neu projiziert), haftende Tangentialzeilen `coef = −k·g0`; `schritt_abschliessen()` am Schrittende (nicht je
  Iteration) mit der Kraft der Lösung λ_u; zwei Zusätze nur mit Vorgeschichte (`_sp_aktiv`): Richtungsumkehr eines
  gleitenden Punkts → Haften mit begrenzter Kraft (LS6), `GLEIT_HALTEN` = 1e-3 (LS3, § 6.3).
* **Ergebnis:** Phase 1 löst alle Schritte (je Schritt u, Schraubenkräfte, Lagerreaktion mit dem Lastvektor des Schritts
  inkl. eingefrorener Vorspannung, Knotenkräfte, Kontaktzustand als Kopie `cm.zustand()`), Phase 2 rechnet je Schritt
  die Spannungen. `out` = letzter Schritt (Schlüssel wie bisher), `out["schritte"]` = Schritte 1…N−1, `out["schritt"]` = N.

### 6.3 Prüfung (25.10.2026, RTX 3070 Laptop)

**N = 1 bitgleich:** über zwei Läufe nicht prüfbar – die GPU summiert mit `atomic_add` in wechselnder Reihenfolge, schon
der **alte Code gegen sich selbst** ist nicht bitgleich. Gemessen alt gegen alt / neu gegen alt (T08, T10, K3–K6, Lauf
wie `run_validation.py --case`): u ≤ 6,6e-10 / ≤ 6,5e-10, σ_vM ≤ 1,3e-6 / ≤ 1,2e-6, Kontaktdruck ≤ 1,2e-8 / ≤ 1,1e-8,
Kontaktstatus je Punkt identisch, Kontaktiterationen identisch, Schraubenkraft ≤ 3,6e-16; PCG-Iterationen gleich (K4
einmal 203 statt 212 in der ersten, lockeren Runde, zwei Wiederholungen 212 = alt). `test_contact` alt/neu je 23 PASS.
Im Test: N1 „gleich bis auf diese Streuung“ (u ≤ 1e-8, σ_vM ≤ 1e-5, Status und Iterationen identisch).

| Fall | Ergebnis | Soll (Toleranz) | Stand |
|---|---|---|---|
| LS1 Schritt 1 | F_S 10 000,0 N | F_V (2 %) | PASS |
| LS1 Schritt 2 | F_S 10 852,9 N (σzz 10 857,1), Hülse −5 848,4 N, Zusatz 852,9 N (Φ_FE 0,1706) | 10 879 (2 %), −5 879 (2 %), 879 (5 %) | PASS (−0,24 / −0,52 / −3,0 %) |
| LS2 | zwei Schritte gegen einen: u 1,1e-8, σ_vM 9,9e-7; σzz −100,00 MPa | 1e-5; −p (3 %) | PASS |
| LS3 | u im Material 3,7e-7 (alle Knoten 5,9e-5: äußere Randzellenecken), Normalkraft 9e-10, Reibkraft 1,4e-7, Schraube 5,5e-10 | 1e-5 | PASS |
| LS3 Gleitfläche | 44,84 → 42,68 mm² (ohne `GLEIT_HALTEN` 39,5) | gleich | **FAIL** (Randpunkte auf der Haftgrenze, § 6.4) |
| LS4 | Reibkraft 1 586,6 N, F_K 9 928,7 N, Schraube 9 931,4 N | 1 600 (3 %), F_V (2 %) | PASS |
| LS5 | Reibkraft 1 977,4 N = μ·F_K 1 979,0 N; Lagerreaktion −2 399,5 N; Rest über die Schraube 422,1 N (F_Q − μF_K 421,0); Schlupf 10,64 µm (Haften 1,37 µm) | 5 %, 2 % | PASS; **Schritt 2 nicht konvergiert** (150 It., Gleichgewicht 0,66 %) |
| LS6 | bleibender Schlupf 8,62 µm; Reibkraft 397,9 N ≤ μF_K 1 999,6 N; Schraubenquerkraft 394,6 N; 34 It., Gleichgewicht 0,17 % | Gleichgewicht 2 % | PASS |
| LS8 F_Q = 1 100 N | F_K 5 847,0 N; Reibkraft 1 052,5 N = F_Q − Schraube 1 057,4 N; haftend 15,8 von 235,5 mm² (gleitend 219,7), Reibkraft < μ·F_K 1 169,4 N; Schlupf 0,96 µm (Gleitfall 1 300 N: 9,53 µm); 21 It. | 5 879 (2 %), 5 %; haftet: Haftkern > 0 und Reibkraft < μ·F_K, Schlupf < 1/5 des Gleitfalls (§ 6.4) | PASS |
| LS8 F_Q = 1 300 N | Reibkraft 1 168,3 N = μ·F_K 1 169,4 N, ganz gleitend | 5 % | PASS; **nicht konvergiert** (150 It., 2,6 %) |
| Reihenfolge | Schraube 1: 10 000 → 9 928,7 N (−71,3 N) beim Anziehen von Schraube 2 (14,0 N vorher, dann 10 000); Fugenkraft 10 006,8 / 19 913,9 N = Σ Schraubenkräfte (−0,07 %) | Vorzeichen, 2 % | PASS |

**Laufzeiten je Schritt** (s, Aufbau im ersten Schritt): Überlappstoß (250 944 Voxel) Anziehen 14,6 · leer 1,3 ·
F_Q = 0,8·μF_V 9,8 (16 It.); Gleiten 1,2·μF_V 97,0 (150 It., heute ein Schritt 1,1·μF_V: 115 s) · Entlasten 13,7 (34 It.);
Hülse LS1 (159 872 Voxel) 3,8 · 1,2; LS8 10,8 · 9,7 (F_Q 1 100) bzw. 11,0 · 71,6 (F_Q 1 300); zwei Schrauben (272 976
Voxel) 19,4 · 9,2. Der eingefrorene Schritt braucht keinen PCG je Schraube.

**Regression:** `test_contact` 23, `test_kontakt_knoten` 9, `test_kontaktbreite` 7, `test_waermedehnung` 26,
`test_lastfaelle` 14, `test_solver_physics` 51 PASS; T08, T10, K3, K5, K6 ok. K4 und `test_kontakt_oberflaeche` rot schon
ohne L2a (ab Commit cf7d634, [33](33_entscheidungen_messwerte.md) „L2a“).

### 6.4 Offene Punkte (rot, Sollwerte unverändert)

**Stand GL1 (v5.1.0, 27.10.2026, [33](33_entscheidungen_messwerte.md) „GL1“):**

* **Gleiten über der Rutschgrenze – behoben.** Ursache war die Restfeder `SLIP_PROX` = 1e-3·k der gleitenden Punkte in
  Gleitrichtung: zusammen ~58× steifer als die Schraube, die den Rest trägt; die Gleitlage kroch ~2 % je Iteration. Mit
  der Ableitung der Coulomb-Projektion (in Gleitrichtung 0, semi-glattes Newton-Verfahren, [25](25_kontakt.md) § 17;
  `SLIP_PROX` = 1e-6 nur gegen exakte Singularität): Messfall § 2.2 mit zwei Schritten 1,1·μF_V **121 → 12 Iterationen**
  (132,9 → 24,6 s), 1,5·μF_V **150 nicht konvergiert (1,5 %) → 10 Iterationen** (23,7 s), Reibkraft unverändert
  (1 977,3 → 1 977,6 N, 1 974,2 → 1 974,3 N; μF_K −0,17 / −0,02 %). LS5 Schritt 2 150 → 11, LS6 34 → 21, LS8 F_Q = 1 300 N
  → 11 Iterationen. Neue Prüfung „GL1“ in `test_lastschritte` (1,5·μF_V ≤ 30 Iterationen, Reibkraft μF_K ±0,5 %).
* **LS3 Gleitfläche – behoben** (50,77 / 50,77 mm²). Die wechselnden Punkte (75) lagen alle am Rand der Druckzone mit
  F_n/F_n,max < 3·10⁻³; ihre Haftgrenze μF_n ist kleiner als k_t mal das Rauschen der Lösung im Schlupf, der Merker
  „gleitet“ war dort Zufall. Der Status kommt jetzt aus den Kräften: gleitet, wenn die Haftreserve μF_n − |F_t| unter
  0,1 % der größten Reibgrenze eines Punkts der Kontaktdefinition liegt (`GLEIT_RESERVE`). `GLEIT_HALTEN` (siehe unten)
  brachte danach nichts mehr und ist entfernt; die Richtungsumkehr über Haften bleibt (ohne: LS6 150 It., 193 %).
* **LS7 – Ursache gefunden, Lager umgestellt (Entscheid), grün.** Das Lager „Fest (XYZ)“ auf der
  Mutter-Unterseite sperrt die radiale Wärmedehnung der Mutter – ein Zwang, den die Handrechnung nicht kennt. Beweis:
  gleiches α in Schraube und Hülse muss spannungsfrei bleiben, gerechnet ΔF = **−645 N**; mit einem Lager, das die
  Wärmedehnung frei lässt (Unterseite gleitend, Mutter-Mantel zylindrisch nur tangential), ΔF = 0,05 N und im echten Fall
  ΔF = 6 502,7 N gegen Soll Φ_FE·Δ/δ_P = 6 519,7 N (**−0,26 %**, vorher −5,54 %). Weitere Versuche (Aufl. 112: ΔF / Abw.):
  Kopf/Mutter 16 mm −1,36 %, 30 mm +0,73 % (Lager weiter weg); Kontakt „ohne Abheben“ statt Verbund −8,90 % (radiale
  Zwangskraft an der Kopffläche ist nicht die Ursache); ν = 0 −11,34 %; E_Hülse = E_Stahl −15,41 %; Netz 112/160/200:
  −5,54 / −5,78 / −6,19 % (keine Grenze des Gitters). **Umgestellt:** `test_ls7` und der Suite-Fall LS7
  (`generate_cases.bcs_axial(waerme_frei=True)`) rechnen mit dem radial freien Lager; Sollwerte und Toleranzen unverändert.
  `test_ls7` −0,26 % (dazu neu: gleiches α → ΔF = −0,05 N), Suite LS7 3/3: VDI 2230 +0,32 %, Kopf/Mutter starr −3,38 %
  (vorher −1,61 / −5,24 %). Gegenrechnung im Präzisionsmodus für PR10 vorgemerkt.

**Stand vor GL1:**

* **LS3 Gleitfläche:** nach dem Fortschreiben liegen alle gleitenden Punkte genau auf der Haftgrenze; Punkte, deren
  Normalkraft sich zwischen den Runden noch ändert (Rand der Druckzone), wechseln den Status. Kräfte, Schraube und u im
  Material bleiben ≤ 1e-5; die Gleitfläche unterscheidet sich um 2,16 mm² (0,19 % der Fugenfläche). `GLEIT_HALTEN` halbiert
  die Abweichung (5,3 → 2,2 mm²). Ein Status je Punkt auf 1e-5 genau setzt eine Kontaktkonvergenz voraus, die das
  Kraftkriterium (5e-3) nicht verlangt.
* **LS5 Schritt 2 / LS8 F_Q = 1 300 N:** Gleiten über der Rutschgrenze konvergiert nicht – das bekannte Problem aus § 2.2
  (heute ein Schritt genauso), nicht durch die Schritte verursacht; Hebel: semi-glattes Newton-Verfahren (42).
* **LS8 „haftet“ – Sollwert ersetzt (Entscheid):** der L1-Sollwert „gleitend < 50 % der Fuge“ widerspricht
  der Teilgleit-Lösung – nach Mindlin (Kreisfläche) bleibt bei 90 % Ausnutzung nur ein Haftkern von etwa 22 % der Fläche;
  gemessen gleiten bei F_Q = 1 100 N (94 % von μF_K) 93 % teilweise. Neu: Haftkern vorhanden (haftende Fläche > 0; ein
  Schritt heute: 0), Reibkraft < μ·F_K und Schlupf < 1/5 des Gleitfalls F_Q = 1 300 N (gemessen 0,96 gegen 9,53 µm).

## 7. Umsetzung L2b (v4.3.2): Zwischenspeicher über Lastfälle, Topologie, Submodell, Schnittstelle

Versuche und Zahlen: [33](33_entscheidungen_messwerte.md) „L2b“. Tests: `tests/test_lastschritte.py` (`--nur ZW,ZWP,LS7,EINHEIT,API`).

### 7.1 Zustand nach Schritt m im Zwischenspeicher (`WarpSolver.solve`, `setup_cache["lastschritte"]`)

* **Prüfsumme statt Vergleich der Randbedingungen:** je Rechnung wird eine kumulative Prüfsumme der **tatsächlichen Eingaben**
  gebildet – Basis: `_support_key` aller Lager, Projektoren der gesperrten Knoten, Lagerzeilen, Schrauben (F, Anziehschritt,
  Bauteil, Querschnitt, Vorspannlastvektor), dann je Schritt k die Knotenlast f_k, die Verschiebungsvorgabe b_k und die
  Wärmelast des Schritts. Damit sind Faktoren je Schritt und Lastfall-Werte automatisch enthalten, gleichgültig wie die
  Oberfläche sie zuordnet. Gleiche Prüfsumme für die Schritte 1…m ⇒ gleicher Zustand.
* **Ablage:** am Ende jedes Schritts k < N (nach `schritt_abschliessen`) ein Eintrag: Prüfsumme, Ergebnisdaten des Schritts
  (u, Schraubenkräfte und -skalierungen, Knotenkräfte, Lagerreaktionen, Kontaktzustand – nur Verweise, nichts kopiert),
  Kontaktzustand **nach** dem Fortschreiben (λ, Status, Gleiten, kfac, Zeilenrichtungen und -gewichte, S_p, g0),
  Schraubenskalierungen und die Warmstarts (u und Vorspannlösungen, als CPU-Felder).
* **Übernahme:** der größte m < N, dessen Einträge 1…m zu den Prüfsummen passen. Der Kontaktzustand wird nach dem
  `reset()` der gehaltenen Geometrie eingesetzt (vor Aufbau/Nachführung des Multigrid; gedrehte Zeilenrichtungen →
  Hierarchie neu mit diesen Gewichten und `dirty` für die nächste Rechnung), Schraubenskalierungen und Warmstarts werden
  gesetzt, `schritt_daten` mit den Schritten 1…m vorbelegt, die Schleife rechnet ab m + 1. Die **Spannungen** werden je
  Lastfall wieder gerechnet (Lagerreaktionen werden auf die Lager dieses Lastfalls umgeschlüsselt) – sie hängen am
  Modell-Fenster-Zustand (Warnungen, Druckflächen) und kosten wenig gegenüber der Kontaktrechnung.
* **Nicht zwischengespeichert:** starre Kopplung (Zustand mit Faktor-Gedächtnis), Topologie (`elem_density`), Netze über
  `LASTSCHRITT_KEEP_CELLS` = 1 Mio. Voxel (CPU-Speicher: u und Kräfte je Schritt). Änderung am Netz, Werkstoff, Kontakt oder
  der Gitterausrichtung leert den ganzen `setup_cache` wie bisher; eine Änderung der Vorspannkraft, eines Lagers oder einer
  Last in einem Schritt ≤ m ändert die Prüfsumme (kein Treffer, Einträge ab dort werden ersetzt).

### 7.2 Topologie, Submodell

* `topopt.check_supported` weist jede Randbedingung mit Angaben für mehrere Schritte ab (`schrittzahl([bc]) > 1`; auch
  ungültige Angaben als Meldung): „Topologieoptimierung: Lastschritte werden nicht unterstützt …“. Schraubenvorspannung
  wurde schon vorher abgewiesen.
* `submodel.build_submodel_bcs`: Randverschiebung aus dem Ergebnis des **letzten** Schritts (`out` der Rechnung), übernommene
  Lasten, vorgegebene Verschiebungen und Schwerkraft mit dem Wert × Faktor des letzten Schritts, ohne `schritt`/`schritte`;
  Bericht-Zeile „Submodell rechnet einen Schritt: …“ ab N > 1. Das Submodell kennt weder Vorspannung noch
  Reibungsgeschichte der früheren Schritte (nur über den Rand).

### 7.3 Schnittstelle ([37](37_python_schnittstelle.md))

`Projekt.setze_schritt(wahl, schritt=…, faktoren={…})`, `Ergebnis.schritte`/`nummer`/`schritt(k)`/`schraubenkraefte`/`kontakt`,
`SchrittErgebnis` für Schritte < N. Das Ergebnis eines früheren Schritts wird mit `grid_frame.ergebnis_ins_modell` ins
Modellsystem gedreht (wie das Hauptergebnis). **Offen für L3:** `schritt`/`schritte` stehen noch nicht in `EXTRA_BC_KEYS`
(`fenster/hilfen.py`) – sie gehen beim Speichern/Laden eines Projekts und bei `setze_wert` (legt die Randbedingung neu an)
verloren, bis die Oberfläche (L3) sie führt.

### 7.4 Prüfung (25.10.2026, RTX 3070 Laptop)

| Prüfung | Messung | Soll (Toleranz) | Stand |
|---|---|---|---|
| ZW Überlappstoß, Anziehen + F_Q = 0,4/0,6/0,8·μF_V (3 Lastfälle, 250 944 Voxel) | Lastfall 1 30,5 s (allein 31,3 s); Lastfall 2: **8,4 s gegen 22,7 s allein**, Lastfall 3: **10,2 s gegen 24,5 s**; je weiterer Lastfall **9,3 s statt 23,6 s (Faktor 2,55)** | schneller als allein | PASS |
| ZW Lastfall k mit Zwischenspeicher gegen allein | u ≤ 6,4e-11, Schraube ≤ 3,3e-13, σ_vM ≤ 4,6e-7, Druck ≤ 2,4e-11, Kontaktstatus identisch, Kontakt-Iterationen gleich ([9, 10], [9, 12], [9, 16]) | u ≤ 1e-6 (σ_vM, Druck ≤ 1e-5: Streuung der GPU-Summation, § 6.3) | PASS |
| ZW geänderte Vorspannkraft | kein Treffer, Schritt 1 neu: F_S 9 000,0 N; danach 10 000 N wieder ohne Treffer | Eintrag geleert | PASS |
| ZWP Prüfsumme (zwei Würfel reibungsfrei, 3 Schritte, 6 Folgen) | nur Last 2 anders → Schritte 1…2 übernommen; Last 1, Lager anders → 0; Faktor Schritt 2 anders → 1; jede Folge gleich wie allein: u ≤ 1,2e-9, σ_vM ≤ 8,2e-7, Druck ≤ 5,5e-10 | Treffer wie erwartet, u ≤ 1e-6 | PASS |
| LS7 Stahlschraube (α 12·10⁻⁶) in Aluminiumhülse (α 23·10⁻⁶), ΔT = +100 K nach dem Anziehen (159 872 Voxel) | F_S 10 000,0 → 16 199,8 N, ΔF **6 199,8 N**; Soll aus dem mechanisch gemessenen Φ_FE = 0,3606 desselben Modells: ΔF = Φ·Δ/δ_P = **6 542,7 N (−5,24 %)**; starre Handrechnung 7 080,1 N (−12,4 %) | ΔF 5 % | **FAIL** (knapp, siehe unten) |
| LS7 ΔT schon im Anziehschritt | F_S 10 000,0 → 10 000,0 N | F_V (2 %) | PASS |
| EINHEIT Topologie/Submodell (ohne GPU) | Abweisung mit Meldung, Faktor des letzten Schritts, Hinweis im Bericht | – | 8 PASS |
| API (C1 Welle, H3 Lochplatte, T08) | Schritt 1 = halbe Last: u 1,2e-9, σ_vM 1,2e-6; Schritt 2 = Rechnung mit einem Schritt: u 2,4e-9; Submodell aus dem letzten Schritt (Kraft −500 N, Faktoren {1: 1, 2: 0,5}) gegen −250 N in einem Schritt: σxx am Scheitel 14,9261 / 14,9261 MPa (1,0e-6) | u ≤ 1e-6, Submodell ≤ 1e-4 | 22 PASS |

**LS7 – Sollwert korrigiert (25.10.2026), Ergebnis weiter knapp rot.** Der Sollwert „F_S = 17 083 N“ aus der starren
Handrechnung (Kopf und Mutter starr, § 5) war für dieses Modell zu hoch: schon die mechanische Messung im selben Modell
(Schritt 1 F_V, Schritt 2 F_A = 5 000 N, Aluminiumhülse) liefert Φ_FE = 0,3606 und damit ΔF = Φ·Δ/δ_P = 6 543 N statt
7 080 N (Φ enthält die Nachgiebigkeit von Kopf und Mutter). Der Test rechnet jetzt diese Messung mit und prüft ΔF gegen
Φ_FE·Δ/δ_P mit unveränderter Toleranz 5 %. Gemessen ΔF = 6 199,8 N → **−5,24 %, knapp rot, nicht gelockert.**
Kontrolle mit dem Messskript (Kopf/Mutter 30 mm statt 8 mm): Φ_FE 0,3656 → ΔF 6 632 N, thermisch 6 681 N (**+0,7 %**) –
der ΔT-Pfad stimmt mit dem mechanischen also bei dickem Kopf auf 1 % überein; bei 8 mm Kopf bleiben −5 %. Der Rest ist
nicht bewiesen; plausibel ist die thermische Querdehnung des Stahlkopfs (Ø 24) gegen die Aluminiumhülse an der Kopffläche
(radiale Zwangsspannung, im 1D-Modell nicht enthalten). Netzunabhängig (Aufl. 160: ΔF 6 192,4 N).

**Regression (nacheinander, GPU-Sperre L2b):** N1, LS1, LS2, LS3/LS4, Reihenfolge ziffernweise wie L2a (LS3 Gleitfläche
44,84 / 42,68 mm² bleibt rot); `test_lastfaelle` 14, `test_waermedehnung` 26, `test_submodell` 26, `test_topopt` 50 (330 s),
`test_contact` 23 PASS.

## 8. Umsetzung L3 (v4.3.2): Oberfläche, Auswahl im Ergebnis, Validierungsfälle

Versuche und Zahlen: [33](33_entscheidungen_messwerte.md) „L3“. Dateien: `src/fenster/lastschritte.py` (neu), `lastfaelle.py`,
`randbedingungen.py`, `projekt_io.py`, `rueckgaengig.py`, `hilfen.py` (`EXTRA_BC_KEYS`), `validation/generate_cases.py`,
`validation/run_validation.py`; Tests `tests/test_ui.py` (16 Prüfungen „Lastschritte …“, „Schrittauswahl …“, „Lastfall × Schritt …“),
`tests/test_saveload_gui.py` (6d/6e).

### 8.1 Eingabe: Schritt-Tabelle (`LastschrittDialog`)

* **LS2 (v5.3.17, eine Quelle für alle Anzeigen):** Baumzeile, Spalten „LF n“, Eigenschaftsfeld, Lastschrittfenster und Rechnung lesen denselben Wert
  (`bc["value"]`, Lastfall-Tabelle über `case_value`/`bc_in_case`). Bei **einem Schritt** wird der Faktor auch in die Lastfall-Tabelle eingerechnet;
  nach „Anwenden“ und „Übernehmen“ werden die Spalten neu gefüllt. Bei **mehreren Schritten** zeigt das Wertfeld den Endwert („Endwert nach n Schritten“);
  ein neuer Endwert setzt den Basiswert (Endwert / Endfaktor). Test `test_ls2_anzeige`.

* Knopf **Lastschritte …** über dem Modellbaum und Rechtsklick auf eine Last (*Lastschritte …*). Zeile = Randbedingung (Last,
  vorgegebene Verschiebung, Temperaturänderung, Schwerkraft, Schraubenvorspannung; Lager haben keine Zeile), Spalte = Schritt.
* **Lasten:** Faktor je Schritt (Zelle tippen). Eine Zeile ohne Eingabe zeigt den **Standard** grau und kursiv (0 vor dem
  letzten, 1 im letzten Schritt); die erste Eingabe macht aus allen Spalten der Tabelle feste Faktoren (`schritte` = {k: Faktor},
  Schlüssel 1 … Spaltenzahl), danach folgt die Schrittzahl N = größter Schlüssel. **Schraube:** Klick auf die Spalte des Anziehschritts
  („● Anziehen“, davor „–“, danach „eingefroren“); Schritt 1 ist der Standard und wird nicht gespeichert.
* **+ Schritt / − Schritt** (die letzte Spalte entfällt nur, wenn weder ein Faktor noch ein Anziehschritt noch der Standard „Last
  nach dem Anziehen“ sie braucht), **Zeile auf Standard / Alle auf Standard**; Übernehmen prüft mit `pruefe_schritte` (Fehlertext
  im Meldungsfenster, nichts wird übernommen). Der Dialog arbeitet auf Kopien; **ein** Schritt im Verlauf *Rückgängig*
  („Lastschritte geändert: …“, `rueckgaengig.beschriftung`), Ergebnis veraltet.
* Baumzeilen tragen ab N > 1 den Zusatz „[Anziehen in Schritt k]“ bzw. „[Schritte 0,5 → 1]“ (mit „(Standard)“, wenn nichts
  eingegeben ist, `lastschritte.schritt_kurztext`). Schwerkraft: `MainWindow.gravity_schritte` (Projekt `gravity.schritte`, im
  Rückgängig-Zustand und bei Geometrieschritten gehalten, in `grav_bc["schritte"]` beim Lösen).
* **`setze_wert` und Speichern/Laden:** `schritt`/`schritte` stehen in `EXTRA_BC_KEYS` (offener Punkt aus L2b erledigt); Altprojekte
  ohne Angaben schreiben und laden keinen der Schlüssel. Schrittzahl N bei Schraube und Last ohne Angabe = 2 (Standard, § 3.2).

* **Ein Wert, eine Quelle (LS1, v5.3.9):** Bei **einem** Schritt wird ein eingegebener Faktor beim „Übernehmen“ in den Wert der Last
  eingerechnet (`bc["value"]` = Wert × Faktor, Faktor 1, `schritte` entfällt; Vektoren je Komponente, „frei“ bleibt). Lastschrittfenster, Baum,
  Eigenschaftsfeld und Rechnung nennen dieselbe Zahl; der Löser rechnet bei N = 1 ebenfalls Wert × Faktor (`mit_einzelfaktor`). Bei mehr als einem
  Schritt zeigt der Baum den Endwert mit „(n Schritte)“; Bearbeiten im Eigenschaftsfeld behält die Schritt-Angaben.

* **LS3 (v5.3.76, Befunde N81–N83):** Ändert der Nutzer einen Schritt (Zelle oder Vektor-Dialog), fragt das Fenster **einmal**: „Übrige
  Schritte wieder gleichmäßig verteilen?“ – *Ja*: die Schritte davor steigen gleichmäßig von 0 bis zum geänderten Wert, die danach laufen
  gleichmäßig weiter bis zum Endwert (letzter Schritt, bleibt); ist der letzte Schritt geändert, steigen alle davor gleichmäßig bis zu ihm
  (`verteile_faktoren`); *Nein*: die übrigen Schritte bleiben. Keine Frage, wenn beide Wege dieselben Zahlen ergäben
  (`verteilung_aendert`). „Gleichmäßig k/n“ rechnet k/n × **Endwert** (Faktor im letzten Schritt, Standard 1; steht dort 0, gilt 1) – ein
  geänderter Endwert geht nicht mehr verloren. **„Zeile auf Standard“** setzt nur die gewählte Zeile zurück; würde die Schrittzahl sonst
  sinken (keine andere Zeile hält sie), steht der Standard (0 … 0, 1) ausdrücklich in der Zeile, die Schrittzahl bleibt. Ohne
  gewählte Zeile passiert nichts (früher: alle Zeilen). **„Alle auf Standard“** fragt zuerst, wenn Schritte wegfallen. „Standard“ ist im
  Fenster in einem Satz erklärt. **„frei“ lesbar (N83):** ist in einem Schritt eine Richtung frei, steht die Zelle als
  „x -1,67 mm · y frei · z frei“ (gesperrte und freie Richtungen beschriftet, in jedem Schritt gleiche Form), sonst kurz „-5;0;0 mm“.
  Spalten 215 px breit, das Fenster wächst mit der Schrittzahl. Test `tests/test_ls3.py`.

### 8.2 Ergebnis: Auswahl „Schritt k von N“

* Unter der Lastfall-Auswahl erscheint **Schritt k von N** (nur ab N > 1, Standard der letzte). Der letzte Schritt ist das Ergebnis
  des Lastfalls selbst; ein früherer Schritt wird als flache Kopie des Schritt-Wörterbuchs bereitgestellt (`schritte` = Liste der
  früheren, `_voll` = Gesamtergebnis; Identität gehalten, `_schritt_ansicht`) und mit `_ergebnis_anzeigen` angezeigt: Felder, Kontaktstatus,
  Schraubenkräfte, Lagerreaktionen, Hinweise, Ampel, Kontaktzusammenfassung. Die Anzeige rechnet nichts neu.
* **Stellungen (KS6):** rechnet der Löser einen Lastschritt in Teilschritten (großes Gleiten, Doku 25 § 19), erscheinen sie im
  Regler „Stellung“ unter der Auswahl (Doku 13 „Stellungen“); die Schrittauswahl selbst bleibt bei den Lastschritten.
* **Lastfall × Schritt:** Wechsel des Lastfalls behält den gewählten Schritt (sonst letzter). Die Python-Schnittstelle liefert
  immer den Gesamtstand (`Ergebnis` nimmt `_voll_ergebnis`), frühere Schritte über `Ergebnis.schritt(k)`; Rechenbericht und
  Varianten gelten für das angezeigte Ergebnis. `zeige_schritt(k)` (Fenster) zeigt Schritt k.

### 8.3 Validierungsfälle in der Suite (`generate_cases.py`, Messgrößen mit Schlüssel `schritt`/`schritt_diff`)

Gemessen am 26.10.2026 (RTX 3070 Laptop, einzeln mit `run_validation.py --case`), Toleranzen aus § 4 unverändert:

| Fall | Voxel | Messgröße (Schritt) | Soll | Ist | Abweichung | Tol. | Stand |
|---|---|---|---|---|---|---|---|
| LS1 | 159 872 | Schraubenkraft (1) | 10 000 N | 10 000,0 N | 0,0 % | 2 % | PASS |
| LS1 | | Hülse σzz (1) | −42,441 MPa | −42,428 MPa | +0,03 % | 2 % | PASS |
| LS1 | | Schraubenkraft (2) = F_V + Φ·F_A | 10 879 N | 10 852,9 N | −0,24 % | 2 % | PASS |
| LS1 | | Hülse σzz (2) | −24,952 MPa | −24,820 MPa | +0,53 % | 2 % | PASS |
| LS1 | | Zusatzkraft Φ·F_A (2 − 1) | 879,1 N | 852,9 N | −2,99 % | 5 % | PASS |
| LS4 | 250 944 | Klemmkraft / Reibkraft / Schraube (2) | 10 000 / 1 600 / 10 000 N | 9 928,7 / 1 586,7 / 9 931,4 N | −0,71 / −0,83 / −0,69 % | 2 / 3 / 2 % | PASS |
| LS5 | 250 944 | Klemmkraft / Reibkraft = μ·F_K (2) | 10 000 / 2 000 N | 9 894,9 / 1 977,4 N | −1,05 / −1,13 % | 2 / 5 % | Werte PASS, **Fall rot: Kontakt nicht konvergiert** (Gleichgewicht 0,7 %) |
| LS7 | 159 872 | Schraubenkraft (1) | 10 000 N | 10 000,0 N | 0,0 % | 2 % | PASS |
| LS7 | | Schraubenkraft (2), mit Kopf-/Mutternnachgiebigkeit (VDI 2230: δ_SK = 2·0,4·d/(E·A_N)) | 16 451 N | 16 200 N | −1,53 % | 5 % | PASS |
| LS7 | | Schraubenkraft (2), Kopf und Mutter starr | 17 080 N | 16 200 N | **−5,15 %** | 5 % | **rot** (nicht gelockert) |
| LS8 | 159 872 | Klemmkraft F_K / Schraubenkraft (2) | 5 879 / 10 879 N | 5 847,0 / 10 852,9 N | −0,55 / −0,24 % | 2 % | PASS |
| LS8G | 159 872 | Klemmkraft / Reibkraft = μ·F_K (2) | 5 879 / 1 176 N | 5 846,9 / 1 168,3 N | −0,55 / −0,64 % | 2 / 5 % | Werte PASS, **Fall rot: nicht konvergiert** (2,6 %) |

* **LS7** (Stand L3; seit GL1 mit radial freiem Lager grün, § 6.4)**:** der Sollwert „starr“ (17 080 N, Doku 48 § 4) bleibt als Messgröße stehen und bleibt rot. Daneben steht der Sollwert mit
  der Nachgiebigkeit von Kopf und Mutter nach VDI 2230 Blatt 1 (δ_SK = 0,4·d/(E_S·A_N) je Kopf bzw. Mutter, ΔF = Δ/(δ_S + δ_SK +
  δ_P) = 6 451 N): er ist aus der Literatur gerechnet, nicht aus der FE-Rechnung abgeleitet, und liegt −1,53 % neben dem Ergebnis.
  Damit ist der in § 7.4 gefundene „Rest“ von −5 % die Kopf-/Mutternnachgiebigkeit; die Vermutung der thermischen Querdehnung des Kopfes
  wird dadurch nicht gebraucht (offener Punkt in 42 bleibt zur Entscheidung des Nutzers, Fall bleibt rot).
* **LS5 / LS8G** stehen für „Gleiten über der Rutschgrenze“: die Werte stimmen, der Kontaktlöser konvergiert aber nicht (bekannt,
  § 6.4) – der Fall bleibt rot, bis das Gleiten sicher konvergiert. LS8 (Querlast 1 100 N, Haften) ist grün; der Sollwert „haftet“
  (Haftkern, Reibkraft < μ·F_K, § 6.4) bleibt im Test `test_lastschritte` (ohne Entsprechung als Messgröße).
* `run_validation.py`: `waehle_schritt(k)` stellt das Ergebnis des Schritts k ein (`GF.ergebnis_ins_modell` für frühere Schritte),
  `messwert(pr)` liest daraus; `schritt_diff = [k1, k2]` bildet Wert(k1) − Wert(k2); ohne Schlüssel gilt wie bisher der letzte Schritt.

## 9. RK1 (v5.2.0, 04.11.2026): Entlastungsschritt, Wegvorgabe „frei“ je Schritt

* **Last 0:** ist die rechte Seite eines Schritts exakt 0, ist die Lösung y = 0; der PCG gibt nicht mehr den Warmstart des
  Vorschritts zurück (bis v5.2.0 zeigte ein Entlastungsschritt ohne Kontakt die Verformung des Vorschritts). Test `test_rk1` R4.
* **Wegvorgabe frei (Anwenderwunsch):** `bc["schritte"][k]` darf statt des Faktors `{"faktor": f, "frei": [x, y, z]}`
  enthalten (nur Verschiebung als Vektor oder Verschiebungsfeld; senkrecht zur Fläche + frei → Fehlermeldung). `bc_arten.schritt_frei(bc, k)`.
  Ändern sich die freien Richtungen von einem Schritt zum nächsten, baut der Solver Sperrmatrix, Projektor, Pseudoinverse und Multigrid neu
  (`_projektion`), der Warmstart wird verworfen; die Lastschritt-Zwischenspeicherung über Lastfälle ist dann aus. Beispiel des Nutzers:
  Schritt 1 −5/0/0 mm, Schritt 2 frei + Kraft. Test `test_rk1` R5 (Zugstab: Schritt 1 Weg −0,05 mm exakt, Schritt 2 u = F·L/(E·A) −0,01 %).
  Die Eingabe in der Schritt-Tabelle macht UA9 (Format in `koordination.md`).
