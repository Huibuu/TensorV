# 60 – Temperaturanalyse (Wärmeleitung): Konzept (v5.3.24, TA1) und Abschluss (v5.3.32, TM7)

[← Hauptdokument](00_INDEX.md)

Wunsch aus der Nutzerprüfung NP1 (09.11.2026): Temperaturverteilung in einer Baugruppe berechnen und als Ergebnisgröße
„Temperatur“ zeigen; Temperatur auf einzelne Flächen geben, Anfangs-/Bezugstemperatur eingeben, Konvektion nach außen,
Wärmeübergang an Kontaktflächen und an frei gewählten Flächenpaaren, danach Wärmedehnung und Spannung aus der
berechneten Verteilung. Dieses Blatt ist Bestandsaufnahme, Empfehlung und Plan; **kein Code geändert**.
Entscheid: beide Modi (Rapid und Exact), zuerst stationär. Die Umsetzungspakete (TM1–TM7, TR1, TR2)
stehen am Ende (§ 8). Rapid: **kein Umbau des Voxel-Lösers** – ein zusätzlicher kleiner skalarer Löser daneben auf
demselben Gitter; am Mechanik-Löser ändert sich nur die Wärmedehnung (Wert je Knoten statt je Bauteil, § 2.2).

## 1. Bestand mit Beleg

| Baustein | Stand | Beleg |
|---|---|---|
| Wärmedehnung ΔT **je ganzes Bauteil** (Rapid und Exact) | vorhanden, validiert W1–W4 | Doku 47; `bc_arten.Art.TEMPERATUR`, `temperatur_bc`; `solver.WarpSolver._waermelast`; `inp_schreiben.InpSchreiber.schreibe` (`*TEMPERATURE` je Knotengruppe `NT<k>`) |
| Temperatur auf **einer Fläche** | **fehlt** (die Temperatur-Randbedingung hat Bauteilindex statt Flächen) | `bc_arten.TEMPERATUR_FELDER` (kein `faces`) |
| **Anfangs-/Bezugstemperatur** | nur intern: Exact schreibt `*INITIAL CONDITIONS` mit 0 (ohne Temperaturdaten) bzw. Werkstofftemperatur (Standard 23 °C, `T_STANDARD`, `Werkstoff.basistemperatur`); in der Oberfläche nicht eingebbar | `inp_schreiben.py` ~1200–1212, `auftrag.Werkstoff.temperatur` |
| Temperaturabhängige Werkstoffwerte (E, Kennlinie je T) | vorhanden (WD1), Exact wertet an der Knotentemperatur aus | `inp_schreiben.werkstoff_karten`, `temperaturabhaengig`; Doku 52 |
| Wärmeausdehnungskoeffizient α | vorhanden (22 Bibliothekswerkstoffe mit Quelle `alpha_quelle`) | `materials._FELDER`, `src/data/werkstoffe.json` |
| Wärmeleitfähigkeit λ, spezifische Wärme c | **fehlen** im Werkstoff, in der Bibliothek, im Dialog, im Projekt | `materials._FELDER = ("E","nu","rho","Re","Rm","sprod","alpha")`; Suche „conductiv/Wärmeleit“ 0 Treffer |
| Dichte ρ | vorhanden (g/cm³, Exact schreibt `*DENSITY ρ·1e-9` t/mm³) | `inp_schreiben.py:412/424` |
| Konvektion, Wärmestrom, Strahlung, Wärmequelle | **fehlen** | keine `Art`, kein `*FILM`/`*DFLUX`/`*RADIATE` |
| Wärmeübertragung an Kontakten | **fehlt**; Verbund-Bauteile teilen im Exact-Netz die Knoten (Wärme flösse dort automatisch), echte Kontakte sind getrennte Netze mit `*CONTACT PAIR` | `inp_schreiben.py` ~1120–1172, `netzsteuerung.py:1145` |
| Kontaktflächen frei wählen (Dialog) | vorhanden für Mechanik (UK2/UA6): `Kontaktpaar.kontaktflaechen_a/b` | `auftrag.py:264–268`, Kontaktdialog |
| Knotentemperatur **lesen** (Exact) | vorhanden: Block `NDTEMP` → `Zustand.temperatur`, wird zugeschnitten, aber **nicht** in die Programmfelder übernommen | `frd_lesen.zustaende` (Z. 254/272/286), `rechnung.py:745`, `frd_lesen.programm_felder` (kein Temperaturfeld) |
| Knotentemperatur schreiben (Exact) | `*NODE FILE … NT` wird schon geschrieben, sobald ΔT im Spiel ist | `inp_schreiben.py:1380` |
| Ergebnisanzeige: Feldnamen | erweiterbare Tabellen | `frd_lesen.FELDNAMEN` (~Z. 45–68), `fenster/ergebnis.EXTRA_NODAL_FIELDS` |
| Bericht | Abschnitt Temperatur (nur ΔT je Bauteil) | `postprocessing/bericht.py:495, 1414` |
| Einheit Temperatur | Größenart `T` (immer K) | `units.py` |
| Rapid-Löser | nur Mechanik (3 Freiheitsgrade je Knoten, Warp-PCG, Mehrgitter mit 3 × 3-Blöcken); keine skalare Wärmeleitung. Warp 1.17 bringt aber dünn besetzte Matrizen und CG-Löser mit (`warp.sparse`, `warp.optim.linear`) | `physics/solver.py`, `physics/multigrid.py` |

**Folgerung:** Der Nutzer hat recht, dass vieles da ist – auf der **Exact-Seite** fast alles (CalculiX kann
Wärmeleitung, das Lesen der Knotentemperatur und das Schreiben von Knotentemperaturen für die Wärmedehnung gibt es
schon); auf der **Rapid-Seite** Gitter, Füllanteile, Flächenpunkte und Kontakt-Kopplungspunkte, aber kein skalarer
Löser. Neu gebraucht werden: Werkstoffwerte λ/c, neue Flächen-Randbedingungen, Wärmeübergangspaare, eine Wärmerechnung
vor der Mechanik (Exact: ccx-Lauf; Rapid: neuer kleiner Löser), das Ergebnisfeld und die Weitergabe der Verteilung an
die Spannungsrechnung.

## 2. Empfehlung Rechenweg

**Entscheid: Temperaturanalyse in beiden Modi – Rapid (Voxel, GPU) und Exact (CalculiX), je eine
Variante; einseitig gekoppelt; zuerst nur eingeschwungener Zustand (stationär), zeitlicher Verlauf nach dem Release;
in Rapid kein temperaturabhängiger E-Modul.** Gleiche Eingaben, gleiche Ergebnisgrößen, gleiche Validierungsfälle in
beiden Modi (wie bei der Mechanik).

### 2.1 Exact (CalculiX)

1. **Wärmerechnung** (eigener ccx-Lauf, gleiche .inp-Netzdaten): `*STEP` / `*HEAT TRANSFER, STEADY STATE` mit
   `*BOUNDARY` Freiheitsgrad 11 (Temperatur auf Fläche), `*FILM` (Konvektion), `*DFLUX` (Wärmestrom je Fläche),
   `*CFLUX` (Heizleistung auf Fläche verteilt), optional `*RADIATE`; Werkstoffe mit `*CONDUCTIVITY`
   (`*SPECIFIC HEAT`/`*DENSITY` nur instationär). Ausgabe `*NODE FILE NT`.
2. **Mechanik** (wie heute): statt `*TEMPERATURE NT<k>, Wert` je Bauteil liest der Schritt die berechneten
   Knotentemperaturen: `*TEMPERATURE, FILE=<wärme>` (gleiches Netz, gleiche Knotennummern) oder – robuster gegen
   Hilfsknoten – Knotenliste `knoten, T` aus dem Wärmeergebnis. Bezugstemperatur = `*INITIAL CONDITIONS`.
3. **Nur Temperatur** (ohne Lager/Lasten): Mechanik entfällt, Ergebnis nur Temperatur und Wärmestrom.

### 2.2 Rapid (Voxel, GPU) – Befund TA1

* **Löser**: der Mechanik-Löser (`solve` → `run_pcg`, Mehrgitter `physics/multigrid.py` mit `mat33`-Blöcken) ist fest
  auf 3 Freiheitsgrade je Knoten gebaut – nicht wiederverwendbar. Wärmeleitung ist skalar (1 Freiheitsgrad, Poisson):
  neue Datei `physics/waerme.py` mit Leitmatrix je Zelle K_e = λ·h·K̂ (8 × 8, trilineares Hexaeder) mit denselben
  Füllanteilen der Randzellen (`_gp_gewichte`, `cell_gp_mask`, `cut_frac`) wie die Steifigkeit; Aufbau als dünn
  besetzte Matrix `warp.sparse.bsr_from_triplets`, Lösung `warp.optim.linear.cg` mit Diagonal-Vorkonditionierer –
  **beides in Warp 1.17 enthalten** (Apache-2.0, schon Abhängigkeit; geprüft TA1), keine neue Bibliothek.
  Speicher: 27 Einträge je Zeile, 1 Mio. Knoten ≈ 0,3 GB.
* **Temperatur auf Fläche**: Knoten der Flächenzellen festhalten (Auswahl wie bei Lager „Fest“, `_support_rows`).
* **Konvektion / Wärmestrom**: über die CAD-Flächendreiecke wie Flächenlasten (`_surface_traction_consistent`,
  Punkte mit Interpolationsgewichten w): Wärmestrom f += q·A_p·w; Konvektion K += h·A_p·w wᵀ, f += h·T∞·A_p·w – die
  Fläche ist die echte CAD-Fläche, nicht die Voxeltreppe.
* **Bauteil zu Bauteil**: alle Kontakte in Rapid (auch Verbund) sind Kopplungspunkte mit Gewichten beider Seiten
  (`contact.ContactModel`: `c_Ns`, `c_Nm`); Wärmeübergang je Punkt K += h_c·A_p·(N_s − N_m)(N_s − N_m)ᵀ, ideal mit
  großem Leitwert wie die Verbund-Steifigkeit. „Nur Wärme“-Paare: Kopplungspunkte ohne mechanische Zeilen.
* **Kopplung an die Wärmedehnung**: `_waermelast(dT_part, …)` rechnet heute s = E·α·ΔT/(1 − 2ν) **je Bauteil**; neu
  ΔT je Knoten → s an den 27 Integrationspunkten (trilinear interpoliert), f = Σ w_g s_g Bᵀ_g m; die 8 Spannungspfade
  der Doku 47 (Tabelle „Spannungspfade“) ziehen s je Knoten bzw. je Zelle statt je Bauteil ab. ΔT je Bauteil bleibt
  als Sonderfall (konstantes Feld). Ohne E(T) (Entscheid).
* **Ergebnis**: Knotenfeld `nodal_temperature` auf den Voxelknoten → vorhandene Abbildung auf die CAD-Oberfläche
  (`field_mapping`) wie jedes Knotenfeld.
* **Aufwand**: Löser + Flächen-Randbedingungen + Ergebnis mittel–groß (TR1), Kontakt-Wärme + Feld in der Wärmedehnung
  mittel–groß (TR2).

**Umgesetzt TR1 (v5.3.27, Rapid):** `src/physics/waerme.py` (`WaermeRapid`) wie oben geplant, Einhängepunkt in
`WarpSolver.solve` nach der Kontaktgeometrie (Doku 21 „Wärmerechnung im Modus Rapid“). Abweichungen vom Plan: die Matrix wird
nicht gespeichert (`bsr_from_triplets` wären bei 1 Mio. Zellen 64 Mio. Einträge), sondern matrixfrei angewendet (Zellen- und
Zeilen-Kernel) – gleiche Rechnung, wenige Felder je Knoten; Flächenpunkte je Zelle zusammengefasst wie die Lagerfedern. Nur
Wärme ohne Lager rechnet auch in Rapid; Ergebnis, Bilanz und Prüfliste wie TM2. Messwerte (Doku 33 „TR1“): TH1R–TH5R 22/22
(≤ 0,05 %), Rapid ↔ Exact Kühlrippe < 0,001 %, Verbund Stahl/Aluminium = Handrechnung; Rechenzeit Kragbalken 1,07 Mio.
Voxel 3,2 s gegen Mechanik 5,4 s (58 %, Ziel < 20 % **offen**; Jacobi-CG 650 Iterationen, Mehrgitter der Mechanik gemessen und
verworfen). Kontakte außer Verbund leiten noch keine Wärme, die Spannungen enthalten das Feld noch nicht (TR2).

**Umgesetzt TR2 (v5.3.29, Rapid):** Kontakte mit „überträgt Wärme“ und Paare „nur Wärme“ leiten über die Kopplungspunkte
(K += h_c·A_p·(N_s − N_m)(N_s − N_m)ᵀ, leer = ideal; „nur Wärme“ als Kontaktmodell nur mit Kopplungspunkten, keine mechanischen
Zeilen; Spalt bis Suchabstand überbrückt; Fugenauswertung wie TM3). Das Temperaturfeld wirkt als Wärmedehnung: ΔT = T − T_Bezug
je Knoten, s an den 27 Integrationspunkten trilinear, alle Spannungspfade je Knoten bzw. Zelle (Doku 47 „Temperaturfeld“); ΔT je
Bauteil bleibt Sonderfall und überlagert sich; Lastschritte mit dem Feld des jeweiligen Schritts. Kein E(T). Messwerte (Doku 33
„TR2“): TH6R/TH6bR/TH6cR/TH6dR (Spalt 0,05 mm) 27/27 (Fuge 75,000/25,000 °C, Spalt 75,007/24,993 °C), TH7R freier Stab
spannungsfrei (innen 0,01 MPa, Stirnkante 0,77 MPa = 0,3 %), TH8R σ_xx(y) = −E·α·ΔT(y) ±0,5 %; W1–W4 unverändert.

### 2.3 Begründung

* **Aufwand Exact**: Netz, Flächenzuordnung (`Flaeche`, `elementseiten`), `*SURFACE`-Karten, ccx-Lauf, Fortschritt,
  Ergebnisleser sind vorhanden; der Wärmeschritt ist dieselbe Datei mit anderen Karten.
* **Aufwand Rapid**: neuer, aber einfacher skalarer Löser aus vorhandenen Warp-Bausteinen; Flächen- und Kontaktgewichte
  vorhanden. „Eine Solvervariante“ bleibt gewahrt: je Modus genau ein Wärmeweg.
* **Rechenzeit**: Wärmeleitung ist linear, ein Freiheitsgrad je Knoten statt drei, keine Kontaktiteration → deutlich
  unter der Zeit der Mechanik desselben Netzes (Messung kommt mit TM2/TR1; erwartet Sekunden).
* **Idiotensicher**: stationär braucht nur λ (keine Zeit, kein c, kein ρ); der Anwender gibt Temperaturen und
  Konvektion ein, sieht die Verteilung und – wenn Lager da sind – automatisch die Spannungen daraus.
* **Lizenz**: CalculiX bleibt eigener Prozess über Dateien; keine neue Bibliothek.
* **Einseitig gekoppelt** (Temperatur → Mechanik, nicht zurück) reicht für Bauteile im Maschinenbau; die Wärmerechnung
  braucht dann keine Lager, und Wärmeübergangspaare stören die mechanischen Kontakte nicht (getrennte Läufe).
  Vollkopplung (Kontaktdruck ändert den Wärmeübergang) erst auf ausdrücklichen Wunsch.
* **Beide Modi gleich bedienen**: dieselben Eingaben und Ergebnisse; der Vergleich Rapid ↔ Exact (Vergleichsfenster)
  zeigt die Temperatur nebeneinander.

## 3. Einheiten (mm, N, s → Leistung in mW)

Konsistentes System des Programms: Länge mm, Kraft N, Zeit s ⇒ Energie N·mm = mJ, Leistung mW, Temperatur K/°C.
Der Anwender gibt **gewohnte SI-Werte** ein, das Programm rechnet um (Einheitentabelle in `units.py`, neue Größenarten):

| Größe | Eingabe (Anzeige) | intern (ccx) | Faktor |
|---|---|---|---|
| Wärmeleitfähigkeit λ | W/(m·K) | mW/(mm·K) | 1 (Zahl bleibt gleich) |
| Wärmeübergangskoeffizient h, Kontaktleitwert h_c | W/(m²·K) | mW/(mm²·K) | 1e-3 |
| Wärmestromdichte q | W/m² | mW/mm² | 1e-3 |
| Heizleistung P | W | mW | 1e3 |
| Wärmequelle im Volumen | W/m³ | mW/mm³ | 1e-6 |
| spezifische Wärme c | J/(kg·K) | mm²/(s²·K) | 1e6 |
| Dichte ρ | g/cm³ | t/mm³ | 1e-9 (wie heute) |
| Stefan-Boltzmann | – | 5,670e-11 mW/(mm²·K⁴) | `*PHYSICAL CONSTANTS, ABSOLUTE ZERO=-273.15, STEFAN BOLTZMANN=5.670e-11` |

Temperaturen absolut in °C (Strahlung braucht `ABSOLUTE ZERO`). Fallstrick: h in W/(m²K) ohne Faktor 1e-3 ergibt
tausendfache Konvektion – Test mit Handrechnung V2 deckt das ab.

## 4. Neue Eingaben (Oberfläche, Datenmodell)

### 4.1 Werkstoff
`lam` (Wärmeleitfähigkeit, W/(m·K)) und `c` (spezifische Wärme, J/(kg·K)) in `materials._FELDER`, Werkstoffdialog,
Bibliothek mit Quelle (`lam_quelle`, wie `alpha_quelle`): Stähle DIN EN 1993-1-2 (λ 54, c 440 bei 20 °C),
Aluminium DIN EN 1999-1-2, nichtrostend DIN EN 10088-1 (Anhang), übrige Metalle und Kunststoffe Richtwerte aus
Handbüchern (wie bei α). Fehlt λ an einem Bauteil der Wärmerechnung → Fehler in der Prüfliste mit Handgriff
„Werkstoff öffnen“.

**Umgesetzt TM1 (v5.3.25):** `lam`/`c` in `materials._FELDER` (Prüfung `waerme_befund`: 0 < λ < 2000, 0 < c < 1e5; eigener
Werkstoff mit ungültigem Wert wird beim Speichern abgelehnt), alle 28 mitgelieferten Werkstoffe mit `lam`, `c`, `lam_quelle`
(S235 54/440 und Aluminium 190/910 nach DIN EN 1993-1-2 bzw. 1999-1-2 bei 20 °C, nichtrostend 15/500 nach DIN EN 10088-1, übrige
Richtwerte Dubbel bzw. Saechtling). Werkstoffdialog: zwei Felder „Wärmeleitfähigkeit λ (W/(m·K))“ und „Spezifische
Wärmekapazität c (J/(kg·K))“, leer = nicht angegeben; „Als eigenen Werkstoff speichern“ übernimmt sie; Projekt speichern/laden
über das Werkstoffdict. Der Standardwerkstoff eines neuen Projekts hat (wie bei α) noch kein λ/c – die Prüfliste von TM2 meldet
das mit Handgriff.

### 4.2 Neue Randbedingungsart „Wärme“ (Flächen, Typ `"thermal"`)
| Kennung (`Art`) | Anzeige | Wert(e) | ccx |
|---|---|---|---|
| `TEMP_FLAECHE` | Temperatur auf Fläche (°C) | T | `*BOUNDARY` NSET, 11, 11, T |
| `KONVEKTION` | Konvektion (h W/(m²K), Umgebung °C) | h, T∞ | `*FILM` je Elementseite `F<s>` |
| `WAERMESTROM` | Wärmestrom auf Fläche (W) **oder** (W/m²) | P bzw. q | `*DFLUX S<s>` (P gleichmäßig auf die Fläche verteilt: q = P/A) |
| `STRAHLUNG` (TM6, umgesetzt) | Strahlung an Umgebung (ε, °C) | ε, T∞ | `*RADIATE <Element>, R<s>, T∞, ε` (Probe TM6: `R<s>` und `R<s>CR` liefern ohne Hohlraumdefinition dasselbe Feld; gewählt `R<s>` – `CR` steht für Hohlraumstrahlung, die nicht gerechnet wird) |
| `WAERMEQUELLE` (TM6, umgesetzt als **Bauteileigenschaft**, nicht als Flächen-Randbedingung) | Wärmeleistung im Bauteil (W) | P | `*DFLUX T<Bauteil>, BF, P/V` |

Bezugstemperatur: projektweit eine Zahl (Standard 23 °C wie `T_STANDARD`), Eingabe im Reiter Randbedingungen bei
„Temperatur“ – „spannungsfreier Zustand“. Nicht berührte Flächen sind wärmedicht (adiabat) – das sagt der Hilfetext.

**Umgesetzt TM1 (v5.3.25):** Typ `thermal` mit Kennungen `temp_flaeche`, `konvektion`, `waermestrom` (Heizleistung W),
`waermestromdichte` (`bc_arten.py`, `Art`, `WAERMEARTEN`). Eingabe über die Band-Gruppe „Wärme“ im Reiter Lasten & Lager (vier
Knöpfe), das Flächenmenü „Wärme hier …“ und den Dialog „Wärme definieren“ (Art, Wert, bei Konvektion Richtwerte Luft frei 5–10,
Gebläse 25–100, Wasser 500–10 000 W/(m²·K) und Umgebungstemperatur T∞); Baumzeile „Wärme [T = 80 °C]“ mit Symbol, Eigenschaftsfeld
(Art, Wert, T∞, Lastfall, Anwenden), Löschen, Rückgängig, Speichern/Laden (`EXTRA_BC_KEYS` + `t_umgebung`), Lastfalltabelle
(Wert je Lastfall, 0 = aus; Zellen in °C/W/(m²·K)/W/W/m²), Lastschritte (Faktor wie Lasten). Bezugstemperatur projektweit
(Standard 23 °C, Knopf „Bezug“ im Reiter Werkstoffe & Kontakte, Projektschlüssel `waerme`, rückgängig machbar), Anfangstemperatur
je Bauteil (Eigenschaftsfeld des Bauteils, Standard = Bezugstemperatur, nur gespeichert, wirkt erst in TM5). Die Mechanik sieht die
Wärme nie; die Prüfliste meldet im Modus Rapid „Temperaturverteilung in Rapid folgt – Wärme-Randbedingungen werden noch nicht
gerechnet“ mit Handgriff „Zu Exact wechseln“ (TR1 entfernt den Hinweis), im Modus Exact entsprechend (TM2 entfernt ihn).
Grenze: Wert 0 gilt in der Lastfalltabelle als „aus“ – eine Fläche auf genau 0 °C legt man mit z. B. 0,001 °C.

### 4.3 Wärmeübergang zwischen Bauteilen
* **Verbund** (bonded): gemeinsame Knoten → ideale Wärmeleitung ohne weitere Angabe.
* **Mechanischer Kontakt** (no_separation, frictionless, frictional): im Kontaktdialog Kästchen „überträgt Wärme“ (an)
  und Feld „Wärmeübergang h_c (W/(m²K))“ (leer = ideal). Fläche = die gewählten Kontaktflächen (`kontaktflaechen_a/b`)
  bzw. automatisch.
* **Nur Wärme** (neu): Paar „Wärmeübergang“ mit frei gewählten Flächen je Bauteil, ohne mechanische Wirkung – gleicher
  Dialog, Kontaktart „nur Wärme“; wirkt nur in der Wärmerechnung.
* Umsetzung in ccx: h_c endlich → `*CONTACT PAIR` + `*GAP CONDUCTANCE`; ideal → `*TIE` (nur in der Wärmerechnung);
  bei Spalt `ADJUST` bzw. `POSITION TOLERANCE` = Suchabstand. Im reinen `*HEAT TRANSFER` belegt (§ 7).

**Umgesetzt TM3 (v5.3.28, Exact + Dialog; Doku 51 § 13.1):** Kontaktdialog mit „Überträgt Wärme“ (Standard an; Verbund:
an und gesperrt) und „h_c (W/(m²·K))“ (leer = ideal) samt Richtwerten (Metall trocken 2 000–10 000, Wärmeleitpaste
10 000–50 000, Luftspalt 0,1 mm ≈ 260); neue Kontaktart „Nur Wärme (keine mechanische Wirkung)“ (Projekt `type` `"thermal"`,
Flächen wie beim Kontakt gewählt oder automatisch). Projekt: `h_c` intern mW/(mm²·K), `waerme: false` nur wenn aus. Die
Mechanik sieht Paare „nur Wärme“ nie (Exact: `auftrag.waerme_paare`; Rapid: `solver.contacts` ohne sie, `solver.waerme_kontakte`
für TR2; Prüfliste, Voranschlag und Zeitschätzung zählen sie nicht als Kontakt). Ergebnis je Fuge in der Wärmebilanz:
Temperatur beider Seiten, Sprung, Wärmestrom A → B. Rapid rechnet Kontakt-Wärme noch nicht (Hinweis im Ergebnis, TR2).
**TR2 (v5.3.29):** Rapid rechnet alle drei Arten ebenso (Kopplungspunkte, Doku 21 „Wärmerechnung im Modus Rapid“), gleiche
Fugenauswertung; der Hinweis entfällt.
Messwerte (Doku 33 „TM3“): TH6/TH6b/TH6c 20/20 (≤ 0,011 %), Spalt 0,05 mm wie ohne Spalt, Bilanz 0,00 %.
**WG1 (v5.3.62, Anwender):** Jede Kontaktart sagt im Kontaktfenster sichtbar unter der Auswahl, was sie mechanisch und
thermisch macht (`hilfen.KONTAKT_WIRKUNG`, `kontakt_wirkung_text`): Verbund – fest verbunden, Wärme immer vollständig (ideal);
Ohne Abheben / Reibungsfrei / Reibung – Wärme über die Berührflächen bzw. die Flächen im Suchabstand, ideal oder mit h_c,
abschaltbar („wärmedicht“); Nur Wärme – keine mechanische Wirkung (Bauteile halten sich nicht, können sich durchdringen), Wärme
über die gewählten Flächen. „Verbund“ und „Nur Wärme ideal“ sind thermisch gleich und mechanisch verschieden – bewusst nicht
zusammengelegt. Prüffall zwei Blöcke je Art (Rapid, Exact, Hand ≤ 0,02 %): `tests/test_wg1.py`, Doku 33 „## WG1“.

### 4.4 Rechnung und Ergebnis
* Wärmerechnung startet automatisch vor der Mechanik, wenn mindestens eine Wärme-Randbedingung aktiv ist; Fortschritt
  „Temperatur berechnen …“; Lastfälle: Wärme-Randbedingungen haben je Lastfall einen Wert wie Lasten (Tabelle);
  Lastschritte: Temperaturfeld im letzten Schritt (wie ΔT heute), Faktor je Schritt skaliert (T − T_Bezug).
* Ergebnisfelder: „Temperatur (°C)“ (`nodal_temperature`), „Wärmestromdichte (W/m²)“ (`*EL FILE HFL`, Betrag),
  optional „Temperaturänderung ΔT (K)“. Bericht: Abschnitt Temperatur mit Bild, min/max, Wärmebilanz (zugeführte =
  abgeführte Leistung, Summe der Reaktions-Wärmeströme `RFL` an Temperaturflächen + Konvektion; Abweichung < 1 %).
* ΔT je Bauteil (Doku 47) bleibt als einfache Eingabe; liegt auf einem Bauteil beides, gilt die berechnete Verteilung
  und die Prüfliste meldet den Konflikt.

**Umgesetzt TM2 (v5.3.26, Exact):** `src/praezise/waerme.py` (WaermeSchreiber: Eingabedatei, Ergebnis lesen; Prüfungen
`befunde`), Einhängepunkt `rechnung._waerme_lauf` vor der Mechanik je Lastfall (gleiche Wärmeeingabe → Ergebnis übernommen),
Bilanz `src/postprocessing/waermebilanz.py`. Der Auftrag führt die Wärme getrennt (`auftrag.waerme`, `auftrag.bezugstemperatur`),
die Mechanik sieht sie nie. Nur Wärme (keine Lager/Lasten/Schwerkraft): keine Mechanik, Verschiebung 0, Anzeige Temperatur.
Lastschritte: das Feld gilt im letzten Schritt (Faktor dort skaliert T − T_Bezug bzw. den Wärmestrom). Ergebnisgruppe
„Temperatur“: Temperatur (°C), Änderung ΔT (K), Gefälle (K/mm), Wärmestromdichte Betrag/X/Y/Z (W/m²); Ergebnisbaum
„Wärmebilanz (Exact, + = zugeführt)“ mit min/max-Temperatur, Wärmestrom je Fläche, Summen, Abweichung, Warnung ab 1 %;
Punkt-Inspektor/Pfade über `werte_an`, Speichern/Laden des Exact-Ergebnisses. Kontakte ohne Verbund leiten noch keine Wärme
(seit TM3: ja, § 4.3); die Prüfung nennt Bauteile ohne Temperatur/Konvektion. Wärme + Mechanik: beide Felder im selben Ergebnis, die
Spannungen enthalten die Wärmedehnung aus dem Feld seit TM4 (v5.3.30, siehe unten).
Messwerte (Doku 33 „TM2“): TH1–TH5 22/22 (Abweichung ≤ 0,04 %, Wärmestrom Kühlrippe −0,64 %); Rechenzeit Balken 30 077 Tet10
Wärme 6,4 s gegen Mechanik 18,0 s = 36 % (Ziel < 20 % **offen**, ccx-Zeit selbst).

**Umgesetzt TM4 (v5.3.30, beide Modi):** Exact: Mechanik liest das berechnete Feld als Knotentemperatur (`*TEMPERATURE` je Knoten, Anfangstemperatur
= Bezugstemperatur), Wärmedehnung α·(T − T_Bezug), temperaturabhängige Werkstoffe an der berechneten Temperatur, Lastschritte (Vielfaches des
Endfeldes bei gleichem Verhältnis der Faktoren, sonst eigene Wärmerechnung je Schritt); Rapid wie TR2. **ΔT je Bauteil neben Wärme-Randbedingungen:**
nur das berechnete Feld gilt (in beiden Modi; vorher überlagerte Rapid), Prüfliste-Warnung mit Handgriff „ΔT je Bauteil entfernen“. Bericht
(beide Modi): Abschnitt „3.7 Temperatur“; Export VTU/CSV mit Temperatur, ΔT, Wärmestromdichte (Rapid und Exact); Vergleichsfenster
Rapid ↔ Exact kann Temperatur, ΔT, Wärmestromdichte und Gefälle vergleichen. Messwerte Doku 33 „## TM4“, Doku 47 „Temperaturfeld … Exact“,
Doku 49 § 10.

### 4.5 Instationär (zeitlicher Verlauf) – **nach dem Release** (Entscheid), Entwurf
`*HEAT TRANSFER` mit Zeitraum und Zeitschritt (Anfang/Ende in s, automatische Schrittweite mit Grenze `DELTMX` für die
Temperaturänderung je Inkrement), `*SPECIFIC HEAT`, `*DENSITY`, **Anfangstemperatur je Bauteil** (`*INITIAL
CONDITIONS` je `NT<k>`, Standard = Bezugstemperatur). Randbedingungen zeitabhängig über eine Zeitkurve (`*AMPLITUDE`:
Tabelle Zeit → Faktor, z. B. „Heizung 60 s an, dann aus“). Ergebnis zu Ausgabezeitpunkten wie Lastschritte (Auswahl
„Zeit t = … s“), Verlaufskurve an Punkten. Spannungen aus dem Feld zu gewählten Zeitpunkten (je Zeitpunkt ein
Mechanikschritt mit `*TEMPERATURE` dieses Zeitpunkts) – Zeitpunkt der größten Spannung ist oft nicht das Ende.

### 4.6 Ergebnisse: was zum sinnvollen Auswerten nötig ist

| Ergebnis | Zweck | Quelle |
|---|---|---|
| **Temperatur (°C)** je Knoten, Farbbild, Min/Max-Fähnchen | Hauptgröße | ccx `NT` |
| **Temperaturänderung ΔT (K)** gegenüber Bezugstemperatur | Ursache der Wärmedehnung | T − T_Bezug |
| **Wärmestromdichte** Betrag und X/Y/Z (W/m²), Pfeildarstellung (Richtung des Wärmeflusses) | wo die Wärme fließt, Engstellen | `*EL FILE HFL` (Gauß → Knoten wie Spannungen) |
| **Temperaturgefälle** Betrag (K/mm) | Spannungsgefahr, Netzgüte | aus HFL/λ |
| **Wärmestrom je Fläche (W)**: an jeder Temperaturfläche, Konvektionsfläche, Strahlungsfläche, Kontaktfuge | „Wie viel Watt gehen über die Kühlfläche / die Fuge?“ | `*NODE PRINT RFL` (Temperaturflächen), Integral h(T − T∞)·A (Konvektion), Integral h_c·ΔT über die Fuge |
| **Wärmebilanz** (zugeführt = abgeführt, Abweichung %) | Plausibilität, Vertrauen | Summe der Flächenströme + Quellen; Warnung ab 1 % |
| **Wärmeübergang an Kontakten**: Fugentemperatur beider Seiten, Sprung ΔT_Fuge, Wärmestrom je Paar | Kontaktwiderstand prüfen | Kontaktpaare |
| **Temperatur an Punkt / entlang Pfad** (vorhandene Messpunkte und Pfade) | Messstellen nachbilden | vorhandene Werkzeuge mit neuem Feld |
| **Verlauf über die Zeit** an Punkten, Max-T über Zeit, Zeit bis Beharrung (instationär) | Aufheizzeit, Spitzenwerte | Ausgabezeitpunkte |
| **Wärmedehnung und Spannung aus dem Feld** (Verschiebung, Von-Mises, Auslastung) | eigentlicher Festigkeitsnachweis | Mechanik mit `*TEMPERATURE` |
| **Werkstoffgrenze**: Hinweis, wenn T die Gültigkeit des Werkstoffs überschreitet (z. B. Kunststoff > Dauergebrauchstemperatur, Datensätze je T) | Ergebnis nicht blind glauben | neues Feld `T_max` in der Bibliothek |
| **Bericht**: Randbedingungen Wärme (Tabelle), Bild Temperatur und Wärmestrom, Bilanz-Tabelle, Kontaktfugen, Verlaufskurve | Dokumentation | `bericht.py` |
| **Export** CSV/VTU mit T, ΔT, HFL | Weitergabe | `export.py` |
| **Vergleichsfenster**: Temperatur zweier Varianten | Variantenvergleich | vorhandenes Vergleichsfenster |

### 4.7 Weitere Eingaben des vollen Moduls
* **Wärmequelle im Bauteil** (W je Bauteil oder W/m³), z. B. Elektronik, Spule – `*DFLUX` Typ `BF`.
* **Strahlung** an Umgebung (Emissionsgrad ε, Umgebungstemperatur) – `*RADIATE`, absolute Temperatur.
* **Heizleistung auf Fläche** (W) und **Wärmestromdichte** (W/m²).
* **Konvektion mit Richtwerten**: Auswahl „freie Konvektion Luft ≈ 5–10 W/m²K“, „Gebläse ≈ 25–100“, „Wasser ≈ 500–
  10 000“ als Vorschlag mit Erklärung (Anwender muss h nicht kennen).
* **Kontaktleitwert mit Richtwerten**: „Metall auf Metall trocken ≈ 2 000–10 000 W/m²K“, „mit Wärmeleitpaste ≈
  10 000–50 000“, „Spalt Luft 0,1 mm ≈ 260“.
* **Nicht**: temperaturabhängige λ und E-Modul-Abnahme durch Temperatur in Rapid (Entscheid); damit beide Modi
  dasselbe rechnen, λ konstant auch in Exact (E(T) aus WD1 bleibt in Exact wie bisher).

**Umgesetzt TM6 (v5.3.31, beide Modi):**
* **Strahlung an die Umgebung** (Art `strahlung`, Wert = Emissionsgrad ε, `t_umgebung`): fünfter Knopf in der Band-Gruppe „Wärme“, fünfte
  Art im Dialog „Wärme definieren“ und im Eigenschaftsfeld, Richtwerte für ε (blank 0,08, roh 0,3, oxidiert 0,7, Lack/Kunststoff 0,9;
  `hilfen.STRAHLUNG_RICHTWERTE`), Größenart `Eps` (dimensionslos). ε muss 0 < ε ≤ 1 sein (Dialog und `waerme_anlegen`). **Strahlung bestimmt die
  Temperatur wie Temperatur/Konvektion** (Prüfliste, Exact-Befunde, Rapid-Prüfung: „Temperatur oder Konvektion (oder Strahlung)“).
  Exact: `*PHYSICAL CONSTANTS, ABSOLUTE ZERO=-273.15, STEFAN BOLTZMANN=5.670e-11` und `*RADIATE` je Elementseite (ccx iteriert selbst,
  Schritt `1., 1.`); Bilanz −ε·σ·∫(T_K⁴ − T∞_K⁴)dA. Rapid: wie die Konvektion an den CAD-Flächenpunkten mit **linearisiertem Leitwert**
  h_r = ε·σ·(T² + T∞²)·(T + T∞) (Kelvin; `physics/waerme.strahl_leitwert`), die Rechnung wird wiederholt (Warmstart der CG), bis sich
  die Wandtemperaturen um weniger als 0,1 K ändern, höchstens 20 Runden (Startschätzung aus der Energiebilanz, Aitken-Dämpfung), sonst
  Warnung „Strahlung nicht konvergiert“ mit Abhilfe. Das Feld ist nichtlinear: Lastschritte nutzen nur bei gleichen Faktoren dasselbe
  Feld (`feld_massstab(..., linear=False)`), sonst eine eigene Wärmerechnung je Schritt. Strahlung zwischen zwei Flächen bleibt
  ausgeschlossen (Entscheid).
* **Wärmequelle im Bauteil** (W je Bauteil → W/m³ über das Volumen): Eingabe im Eigenschaftsfeld des Bauteils („Wärmequelle im Bauteil (W)“,
  0 = keine, negativ = Senke), gespeichert im Projekt unter `waerme.quellen` (`{"Bauteilindex": mW}`, nur abweichende), Auftrag
  `waerme_quellen` ([[Bauteil, mW]]). **Entscheid:** Bauteileigenschaft wie die Anfangstemperatur, nicht Lastfalltabelle/Randbedingung –
  in allen Lastfällen gleich, wirkt wie eine Wärme-Randbedingung ohne Faktorangabe nur im letzten Lastschritt; wer Lastfälle mit und ohne
  Heizleistung braucht, nimmt „Heizleistung auf Fläche“ (Lastfalltabelle). Exact: `*DFLUX T<Bauteil>, BF, P/V` (V aus den Eckknoten der Tet10);
  Rapid: f += q·∫N dV mit V = Σ Füllanteil·Zellvolumen (gleiche Füllanteile wie die Leitmatrix), die Knotenlasten summieren sich genau
  auf P. Bilanz: eigene Zeile „Wärmequelle …“ (+ = zugeführt). **Fund Exact:** CalculiX liefert die Reaktion der festgehaltenen Knoten
  ohne den Quellanteil an diesen Knoten (Bilanz TH11 zuerst −2,4167 W je Fläche, Abweichung 3,3 %); der Anteil ∫N·q dV (Tet10: Ecke
  −V/20, Kantenmitte V/5) wird je Temperaturfläche abgezogen → −2,5000 W, Abweichung 1,3·10⁻⁵ %.
* **Richtwerte:** Konvektion h (3 Stufen, TM1), Emissionsgrad ε (4 Stufen, neu), Kontaktleitwert h_c (Metall trocken 5 000, mit Paste
  20 000, Luftspalt 0,1 mm 260 W/(m²·K)): Auswahlfeld „Richtwerte“ im Kontaktdialog setzt den Wert (vorher nur Text).
* **Werkstoffgrenze T_max** (`materials._FELDER` `t_max`, `t_max_quelle` in `werkstoffe.json` für alle 28 Werkstoffe; Kunststoffe/Elastomere
  = Dauergebrauchstemperatur nach Saechtling bzw. Datenblattrichtwert, Metalle = Richtwert, bis zu dem die 20-°C-Kennwerte näherungsweise
  gelten; Prüfung −273 < T_max < 5000 °C; Werkstoffdialog: Feld „Werkstoffgrenze T_max (°C)“). Liegt die berechnete Temperatur irgendwo über
  der Grenze, erscheint der Hinweis „Werkstoffgrenze überschritten“ (Bauteil, Temperatur, Ort x/y/z im Modellsystem, Anteil der Knoten darüber,
  Abhilfe) in den Meldungen des Ergebnisses, im Ergebnisbaum „Wärmebilanz“ (Zeile mit ⚠) und im Bericht 3.7; `waermebilanz["grenzen"]`.
  Rapid: größte Knotentemperatur im Material je Bauteil (Ort im Rahmen des Gitters, Anzeige · R).
Validierung TH10/TH11 (Exact, Rapid): siehe § 6 und Doku 30. Messwerte Doku 33 „## TM6“.

### 4.8 Üblicher Funktionsumfang eines Temperaturmoduls (Abgleich, Anwenderwunsch)

Was ein Temperaturmodul in gängiger FEM-Software für Bauteile üblicherweise bietet, und wie TensorV es abdeckt
(geplant = Paket, nein = bewusst weggelassen mit Grund):

| Bereich | Übliche Funktion | TensorV |
|---|---|---|
| Analysearten | stationär | TM2 |
| | instationär (Zeitverlauf, Anfangstemperatur, Zeitkurven) | TM5, nach dem Release |
| | einseitige Kopplung Temperatur → Spannung (Feld als Last) | TM4 |
| | Vollkopplung (Verformung/Kontaktdruck ändert Wärmefluss) | nein (selten nötig; später per Wunsch) |
| | Temperaturfeld aus Datei übernehmen (gemessen/aus anderer Rechnung) | später (TM4 könnte CSV lesen) |
| Werkstoff | Wärmeleitfähigkeit, spezifische Wärme, Dichte, Wärmedehnung | TM1 |
| | temperaturabhängige Werte | nein für λ und Rapid (Entscheid); E(T) in Exact vorhanden (WD1) |
| | richtungsabhängige Leitfähigkeit (Faserverbund, Bleche) | nein (selten; ccx könnte es) |
| | Phasenwechsel (Schmelzen, latente Wärme) | nein (Gießen/Schweißen außerhalb des Zwecks) |
| Eingaben Fläche | feste Temperatur | TM1/TM2 |
| | Konvektion (h, Umgebungstemperatur), h temperaturabhängig | TM1/TM2 (h konstant, Richtwerte) |
| | Wärmestrom (W) und Wärmestromdichte (W/m²) | TM1/TM2 |
| | vollkommene Isolierung | Standard (alle übrigen Flächen) – im Hilfetext |
| | Strahlung an Umgebung | TM6 |
| | Strahlung Fläche ↔ Fläche (Hohlräume, Sichtfaktoren) | nein (aufwendig, selten bei Bauteilen) |
| Eingaben Volumen | Wärmequelle je Bauteil (Elektronik, Spule) | TM6 |
| | elektrisch erzeugte Wärme (Stromfluss) | nein (eigenes Fachgebiet) |
| Verbindungen | verbundene Bauteile leiten ideal | TM3 (automatisch) |
| | Kontaktleitwert an Kontakten | TM3 |
| | Wärmeübergang an frei gewählten Flächenpaaren | TM3 („nur Wärme“) |
| | Spalt mit Luft/Strahlung | Richtwert h_c (TM3) |
| Strömung | Kühlmittel in Kanälen (Fluid-Netzwerk), Strömungsrechnung | nein (über h und Umgebungstemperatur angenähert) |
| Ergebnisse | Temperatur, Min/Max | TM2 |
| | Wärmestromdichte Betrag/Richtung, Pfeile | TM2 |
| | Temperaturgefälle | TM2 |
| | Wärmestrom je Randbedingung („Wärmereaktion“) | TM2 |
| | Wärmebilanz/Plausibilität | TM2 |
| | Fugentemperatur und Wärmestrom je Kontakt | TM3 |
| | Messpunkte, Pfade, Zeitverlauf an Punkten | TM2/TM5 |
| | Spannung, Verformung aus Temperatur | TM4 |
| | Fehlerschätzer/Netzgüte Temperatur | später (Netzverfeinerung wie Mechanik) |
| Ausgabe | Bericht, Export, Variantenvergleich | TM4 |
| Bedienung | Richtwerte für h, h_c; Prüfung vor dem Start; Beispiel, Einführung | TM1, TM3, TM2, TM7 |

### 4.9 Wärmeabfuhr an Luft als Standard (TW1, v5.3.36; Entscheid, Befund N17)
**Anlass.** Prüfbaugruppe: alle Teile 23 °C, ein Block mit vier Flächen auf 70 °C, Teile im Verbund ohne h_c → Ergebnis überall 70 °C
(min 70,00 / max 70,01). Das war **richtig gerechnet**: stationär ohne jede Wärmesenke gibt es nur einen Endzustand, und der liegt
bei der einzigen festgehaltenen Temperatur (Energiebilanz: zugeführte Wärme = 0, weil nichts abfließen kann). Für ein Bauteil in
Luft erwartet der Anwender aber ein Gefälle.

**Entscheid (Anwender): Wärmeabfuhr an Luft ist immer Standard.** Jede Wärmerechnung (Rapid und Exact, beides stationär)
hat auf allen **freien Außenflächen** ohne eigene Wärme-Randbedingung automatisch Konvektion an ruhender Luft:
* **h = 7,5 W/(m²·K)** (Mitte des Bereichs 5–10 W/(m²·K) für freie Konvektion an Luft; Literatur: VDI-Wärmeatlas „Wärmeübergang bei
  freier Konvektion“, Incropera/DeWitt Tab. „typische Wärmeübergangszahlen: freie Konvektion, Gase 2–25“; derselbe Wert wie der Richtwert
  „Luft frei (ruhend)“ der Konvektionseingabe; ohne die Strahlung, die man ausdrücklich zuschaltet).
* **T∞ = Bezugstemperatur** des Projekts (Standard 23 °C; „Umgebung = Anfangstemperatur“).
* **frei** heißt: keine eigene Wärme-Randbedingung (Temperatur, Konvektion, Heizleistung, Wärmestromdichte, Strahlung – gleich in
  welchem Lastfall) auf der Fläche, nicht als „wärmedicht“ markiert und nicht im Kontakt. Als Kontakt gilt der Teil einer Fläche,
  dessen Dreieck näher als der Suchabstand des Kontaktpaars an der Gegenseite liegt (Verbund, Kontakt und Paare „nur Wärme“; im
  Exact-Netz dazu jedes Dreieck, das zwei Tetraeder teilt = Fuge des gemeinsamen Netzes). Flächen mit nur teilweiser Berührung (große Platte
  unter kleinem Block) behalten die Luft auf dem freien Teil.
* Im Modellbaum steht der Eintrag **„Konvektion an Luft (Standard)“** (nur wenn es Wärme-Randbedingungen oder Wärmequellen gibt;
  Menü „Temperatur“ → „Konvektion an Luft (Standard) …“ zeigt ihn immer). Eigenschaftsfeld: ein/aus („wärmedicht“), h, T∞
  (leer = Bezug), „Gewählte Flächen wärmedicht setzen“, „Wärmedichte Flächen zurücksetzen“. Die Prüfliste nennt die Standardwerte.
* Projektdatei: `waerme.luft = {"aktiv", "h" (W/(m²·K)), "t_umgebung" (°C oder null = Bezug), "ausnahmen" [[Bauteil, Flächen-Hash], …]}`;
  fehlt der Schlüssel (Altprojekt), gilt der Standard (also **an** – auch alte Projekte, die bisher adiabat rechneten, bekommen die Luft;
  Hinweis in der Prüfliste vor jeder Wärmerechnung). Nur Abweichungen vom Standard werden gespeichert.
* Die **Literatur-Validierungsfälle TH\*** sind wärmedicht gerechnet (Handrechnung ohne Luft): ihre Falldefinition enthält ausdrücklich
  `"luft": {"aktiv": false}`; Sollwerte und Toleranzen unverändert.

**Umsetzung.** `src/waerme_luft.py` (Daten, Auswahl der freien Flächen), Rapid: je Bauteil eine virtuelle Konvektions-Randbedingung
mit dem Flächennetz der freien Außenflächen (`bcs_rapid`, in `main.loese_fall` an die Wärme-Randbedingungen angehängt; Wärme-Löser
unverändert); Exact: je Bauteil eine Sammelfläche (virtuelle Nummer ab 10 000 000 in `Netz.flaechen_tri`, nach dem Lesen wieder entfernt),
`*FILM`-Zeilen und ein Bilanzeintrag „Konvektion an Luft (Standard), <Bauteil>“ (`WaermeSchreiber._luft_zeilen`). Die Prüfung
„mindestens eine Fläche braucht Temperatur oder Konvektion“ entfällt, solange die Luft an ist.

**Belege (Handrechnung, `tests/test_tw1.py`).** Kühlrippe: Stab 100 × 10 × 10 mm, Stahl λ 54 (neuer Standardwerkstoff), 70 °C an der
Stirnfläche, Luft 7,5 W/(m²·K) / 23 °C an Mantel **und** Spitze: m = √(hP/(λA)) = 7,454 1/m, θ(L)/θ_b = 1/(cosh mL + (h/mλ)·sinh mL) →
T(Spitze) = 58,985 °C, Wärmestrom an der 70-°C-Fläche Q = 1,2172 W. Rapid (Voxel 40): 58,972 °C (0,03 % von θ_b), Q 1,2170 W,
Wärmebilanz 0,00 %; Exact (Gmsh h 4 mm): 58,971 °C (0,03 % von θ_b), Bilanz 0,52 %; Rapid gegen Exact 0,001 K Unterschied. Ohne Luft („wärmedicht“): überall 70 °C (min 70,000) – der Befund N17.
Baugruppe (Platte Kunststoff λ 0,2 40 × 40 × 10 mm, Stahlblock 20 × 20 × 10 mm darauf im Verbund, Block-Oberseite 70 °C): freie Fläche
Platte 4 400 mm² (Rapid 4 375), Block 800 mm² (Rapid 787), Wärmestrom an der 70-°C-Fläche Rapid 0,7958 W (Voxel 45), Exact 0,7901 W (h 2 mm), Unterschied 0,7 %, Bilanz Exact 0,97 %, Rapid 0,00 %. Nutzerfall Prüfbaugruppe (Kopie, nur Wärme, 4 Flächen des Motorblocks auf 70 °C, Alu λ 190, Rapid 0,51 Mio. Voxel): ohne Luft überall 70,00 °C (Wärmestrom 0,001 W – der Befund N17), mit Luft 37,8 … 70,2 °C, zugeführt 40,29 W = abgeführt 40,29 W (Bilanz 0,003 %, 7 Luftzeilen je Bauteil), 36 s (Wärme selbst 5,8 s).

**Grenzen.** Die Luft rechnet nur Konvektion (keine Strahlung, keine Strömung); bei ≫ 100 °C Strahlung zusätzlich anlegen. Instationär
(TM5) und lokale Unterschiede von h (Kamineffekt, Gebläse) gibt es nicht; dafür h je Fläche über eine eigene Konvektions-Randbedingung.

### 4.10 Rapid ohne E(T) – Größenordnung (TW1, Befund N18)
Rapid rechnet mit **einem** E je Bauteil (Datensatz der gewählten Werkstofftemperatur, Standard 23 °C); Exact nimmt E(T) je Element aus den
Datensätzen je Temperatur (Entscheid, § 2). Der Unterschied folgt daher unmittelbar aus den Werkstoffdaten: Verformung
∝ 1/E. Die Bibliothek enthält nur Datensätze bei 23 °C (ABS 2 200 MPa …), dort gibt es keinen Unterschied; **mit eigenen Datensätzen** (z. B.
ABS 23 °C: 2 200 MPa, 70 °C: 1 300 MPa) liegt Rapid bei 70 °C um den Faktor E(23)/E(70) zu steif (Messung: Doku 33 „TW1“). Rapid zeigt deshalb
eine Modellwarnung („Rapid ohne E(T)“ mit Bauteil, mittlerer Temperatur und Abweichung), sobald die berechnete mittlere Bauteiltemperatur
einen Datensatz mit mehr als 5 % anderem E ergibt, und die Prüfliste weist vor der Rechnung auf Exact hin. Umgebaut wurde nichts.

### 4.11 Wärme-Reste WR1 (v5.3.59, 13.11.2026; Messwerte Doku 33 „## WR1“)
- **Kein Zeitziel für die Wärmerechnung** (Entscheid für Rapid, 12.11.2026 für Exact/TR3): die frühere Vorgabe
  „Wärme < 20 % der Mechanik“ war ohne Auftrag des Nutzers gesetzt; `test_tr1`/`test_tm2` geben die Zeiten nur noch aus. Rapid wurde
  ohne Umbau des Lösers etwas schneller (Flächenunterteilung nur noch als Eckpunkte je Teildreieck, Kragbalken 1,07 Mio. Voxel 3,7 → 3,5 s).
  Das eigene skalare Mehrgitter (TR1 Nr. 5) bleibt ungebaut.
- **Anzeige am Rand (TW1-Rest):** Die CAD-Ergebnisfläche interpoliert an Punkten im Material und bleibt beim Randwert (Prüfbaugruppe, Motor
  70 °C: höchstens 70,001 °C). Die **Voxelansicht und der Schnitt** zeigen die Knoten selbst; Knoten außerhalb des Materials (Randzellen)
  setzen das Feld nur rechnerisch fort (bis 76,9 °C). Dort wird die Temperatur (und ΔT) für die Anzeige auf den Bereich begrenzt, den der
  Löser im Material ermittelt (Knoten voller Zellen, feste Knoten, CAD-Flächenpunkte). Das Rechenfeld (Wärmedehnung, Messung, CAD-Fläche)
  bleibt unverändert.
- **Lastschritte mit Schraube und Wärme (Rapid):** Wärme-Randbedingungen zählen bei der Schrittzahl mit wie die Temperaturänderung ΔT:
  Schraube + Wärme ohne Schrittangabe = Schritt 1 Anziehen, Schritt 2 Wärme (wie Exact, Doku 48 § 3.2). Vorher wirkte die Wärme in Rapid
  schon beim Anziehen (die kraftgesteuerte Schraube hielt dann genau F_V).
- **Schraubenkraft aus dem Temperaturfeld (Rapid):** Anteil der Wärmedehnung −s·A mit s im Messquerschnitt der Schraube statt im Mittel
  über das ganze Schraubenbauteil (Kopf und Mutter). Prüffall `test_tr2` Teil 7 (Stahlschraube in Aluminiumhülse, 100/23 °C): ΔF Rapid
  2 461 N, Exact 2 481 N (−0,8 %).
- **Exact Wärme mit Schraube:** Die Kopien des Vorspannschnitts hängen im Wärmelauf an keinem Element und fehlen in der .frd – das Lesen
  brach mit „die Ergebnisdatei enthält keine Temperaturen“ ab; jetzt bekommen sie die Temperatur ihres Originals.
- **Werkstoffgrenze T_max in Rapid (TM6-Rest 6):** geprüft werden die Knoten im Material **und** die Punkte der CAD-Flächen aller
  Wärme-Randbedingungen (mit Standard-Luft alle freien Außenflächen). Gemessener Unterschied klein (Zylinder mit Heizleistung auf dem
  Mantel: Fläche 0,011 K über dem wärmsten Knoten bei Auflösung 30, 0,003 K bei 60; Erwärmung 6 K).

## 5. Lücken und Aufwand

| Teilfunktion | Aufwand | Dateien |
|---|---|---|
| λ, c im Werkstoff, Bibliothek mit Quellen, Dialog, Projekt | klein–mittel | `materials.py`, `data/werkstoffe.json`, `fenster/werkstoff_dialog.py`, `fenster/bauteile.py`, `praezise/auftrag.py` (`Werkstoff`) |
| Einheiten W/(m·K), W/(m²K), W, W/m² | klein | `units.py` |
| Neue Arten Temperatur auf Fläche, Konvektion, Wärmestrom (Strahlung optional) | mittel | `bc_arten.py`, `fenster/hilfen.py` (Auswahlliste), `fenster/randbedingungen.py`, `fenster/modellbaum.py`, `fenster/projekt_io.py`, `fenster/rueckgaengig.py`, `ui/load_case_table.py` |
| Bezugstemperatur projektweit | klein | Projektdaten, `inp_schreiben` (`*INITIAL CONDITIONS`) |
| Wärme-.inp und ccx-Lauf | mittel | `praezise/inp_schreiben.py` (neue Methode `schreibe_waerme`), `praezise/rechnung.py`, `praezise/auftrag.py` (`Randbedingung` thermisch, `uebersetzbarkeit`) |
| Ergebnis Temperatur, Wärmestrom, Bilanz | klein–mittel | `praezise/frd_lesen.py` (`programm_felder`, `FELDNAMEN`, Block `FLUX`), `fenster/ergebnis.py`, `ui/result_fields.py`, `postprocessing/export.py` |
| Kontakt-/Flächenwärmeübergang (Dialog + ccx) | mittel | Kontaktdialog (`fenster/` Kontakt), `auftrag.Kontaktpaar` (`waerme`, `h_c`, Art `nur_waerme`), `inp_schreiben` |
| Kopplung Feld → Wärmedehnung Exact | klein–mittel | `inp_schreiben` (`*TEMPERATURE` aus Feld), Doku 47 |
| Prüfliste/Meldungen (λ fehlt, keine Temperatur-/Konvektionsfläche → Feld unbestimmt, Rapid-Hinweis, Konflikt ΔT) | klein | `fenster/pruefliste.py`, `preflight.py` |
| Bericht Temperatur | klein | `postprocessing/bericht.py` |
| Einführung/Hilfe: kurzer Teil „Temperatur“ | klein | `tutorial.py`, Hilfetexte |
| Wärmestromdichte (HFL) als Knotenfeld + Pfeile, Temperaturgefälle | klein–mittel | `frd_lesen.py` (Block `FLUX`), Pfeildarstellung wie Verschiebungsvektoren |
| Wärmestrom je Fläche, Wärmebilanz, Fugenauswertung | mittel | neu `postprocessing/waermebilanz.py`, `*NODE PRINT RFL` in `inp_schreiben` |
| Punkt/Pfad/Vergleich/Export mit T | klein (Feld durchreichen) | vorhandene Werkzeuge, `export.py` |
| Instationär (Zeitraum, Anfangstemperatur je Bauteil, Zeitkurven, Ergebnis über Zeit) – nach dem Release | mittel–groß | wie Wärme-.inp + `*AMPLITUDE`, Zeitauswahl, Diagramm |
| Strahlung, Wärmequelle im Bauteil, Richtwerte h/h_c, T_max je Werkstoff | klein–mittel | `bc_arten`, `inp_schreiben`, `physics/waerme.py`, `werkstoffe.json` |
| Rapid-Wärmeleitung auf der GPU (Löser, Flächen, Verbund, Ergebnis) | mittel–groß (TR1) | neu `physics/waerme.py` |
| Rapid: Kontakt-Wärmeübergang, Feld in der Wärmedehnung (8 Spannungspfade) | mittel–groß (TR2) | `physics/contact.py`, `physics/solver.py` |

## 6. Validierung (Handrechnungen, Toleranz ≤ ±5 %, Ziel ≤ ±1 %)

| Fall | Modell | Sollwert |
|---|---|---|
| TH-V1 Stab stationär | Stab L 100, λ 50, T 100 °C / 20 °C an den Enden | linear, q = λ·ΔT/L = 40 mW/mm² (40 kW/m²), Mitte 60 °C |
| TH-V2 Stab mit Konvektion am Ende | wie V1, Ende Konvektion h 50 W/m²K, T∞ 20 | q = (T0 − T∞)/(L/λ + 1/h) = 80/22 = 3,636 mW/mm²; T(L) = 92,73 °C |
| TH-V3 Zweikörper mit Übergang | 2 × 50 mm Stahl, h_c 500 W/m²K, 100/0 °C | q = 100/(1 + 2 + 1) = 25 mW/mm²; Sprung 50 K an der Fuge (75 → 25 °C) |
| TH-V4 Hohlzylinder | r_i 10, r_a 20, T_i 100, T_a 20 | T(r) = T_i − (T_i − T_a)·ln(r/r_i)/ln(r_a/r_i); Wärmestrom je Länge 2πλΔT/ln 2 |
| TH-V5 Kühlrippe | Rechteckrippe, Mantel mit Konvektion, Spitze adiabat | θ/θ_b = cosh(m(L−x))/cosh(mL), m = √(hP/(λA)) |
| TH-V6 Wärmestrom | Stab, q = 0,5 mW/mm² an einem Ende, Konvektion h 50 am anderen | T(L) = T∞ + q/h = 30 °C, T(0) = 31 °C |
| TH-V7 Kopplung frei | Stab mit linearem Feld (aus V2), statisch bestimmt gelagert | Verlängerung α·∫(T − T_Bezug)dx; Spannung ≈ 0 (lineares Feld im freien Körper) |
| TH-V8 Kopplung gesperrt | Stab, Stirnflächen gleitend, Feld linear | σ_xx(x) = −E·α·(T(x) − T_Bezug) |
| TH-V9 Strahlung (optional) | Platte, eine Seite T, andere Strahlung ε | Bilanz λ(T_1 − T_2)/d = εσ(T_2⁴ − T∞⁴) (Kelvin), iterativ |
| TH-V11 Wärmequelle im Volumen | Platte Dicke L, Quelle q, beide Seiten T_s | T_max = T_s + q·L²/(8λ) (Mitte) |
| TH-V10 instationär (nach dem Release) | kleiner Körper, Biot < 0,1 | T(t) = T∞ + (T_0 − T∞)·exp(−hA t/(ρcV)) |

**TM6 (v5.3.31):** TH10 (V9, Strahlung: T(L) = 242,5405 °C, Handrechnung als Nullstelle der Bilanz in Kelvin) und TH11 (V11, Quelle 5 W:
T_max = 32,5 °C) in beiden Modi (`TH10`, `TH11` Exact; `TH10R`, `TH11R` Rapid): größte Abweichung 0,006 % (Rapid) bzw. 0,0008 % (Exact),
Toleranz 1 % / 2 % (Doku 30).

### 6.1 Abschluss-Validierung TM7 (v5.3.32, 10.11.2026): alle Fälle einzeln mit `--case`, beide Modi

Jeder Fall einzeln (`venv\Scripts\python.exe validation\run_validation.py --case <ID>`, ein Prozess je Fall); Zeit = Wanduhr einschließlich
Prozessstart. Abweichung = größte Abweichung aller Messgrößen des Falls vom Sollwert. **Alle 29 Fälle grün (14 Exact, 15 Rapid), 143 von 143 Messgrößen.**

| V | Aufgabe | Exact | Abw. Exact | Zeit | Rapid | Abw. Rapid | Zeit |
|---|---|---|---|---|---|---|---|
| V1 | Stab, Leitung | TH1 6/6 | 0,0010 % | 5 s | TH1R 6/6 | 0,0020 % | 9 s |
| V2 | Stab, Konvektion am Ende | TH2 4/4 | 0,0009 % | 5 s | TH2R 4/4 | 0,0019 % | 8 s |
| V6 | Wärmestrom + Konvektion | TH3 3/3 | 0,0000 % | 5 s | TH3R 3/3 | 0,0008 % | 8 s |
| V4 | Hohlzylinder (ln-Profil) | TH4 5/5 | 0,043 % | 6 s | TH4R 5/5 | 0,051 % | 9 s |
| V5 | Kühlrippe (cosh) | TH5 4/4 | 0,64 % | 6 s | TH5R 4/4 | 0,038 % | 9 s |
| V3 | Zweikörper, Kontakt h_c | TH6 7/7 | 0,011 % | 6 s | TH6R 7/7 | 0,0021 % | 8 s |
| V3 | Paar „nur Wärme“ | TH6b 7/7 | 0,0011 % | 6 s | TH6bR 7/7 | 0,0021 % | 7 s |
| V3 | ideal (Verbund-Wärme) | TH6c 6/6 | 0,0019 % | 6 s | TH6cR 6/6 | 0,010 % | 8 s |
| V3 | Spalt 0,05 mm | – (Spalt in TM3 geprüft) | – | – | TH6dR 7/7 | 0,026 % | 8 s |
| V7 | Kopplung frei (Dehnung) | TH7 4/4 | 0,0001 % | 5 s | TH7R 4/4 | 0,31 % | 9 s |
| V8 | Kopplung gesperrt (σ = −E·α·ΔT) | TH8 4/4 | 0,0079 % | 5 s | TH8R 4/4 | 0,49 % | 9 s |
| V9 | Strahlung | TH10 5/5 | 0,0008 % | 5 s | TH10R 5/5 | 0,0058 % | 9 s |
| V11 | Wärmequelle im Volumen | TH11 5/5 | 0,0001 % | 5 s | TH11R 5/5 | 0,0008 % | 8 s |
| Literatur | NAFEMS T4 (Platte, Konvektion) | TH12 5/5 | 0,62 % | 24 s | TH12R 5/5 | 0,044 % | 18 s |
| Literatur | NAFEMS-Hohlzylinder mit Wärmestrom | TH13 3/3 | 0,033 % | 24 s | TH13R 3/3 | 0,010 % | 13 s |

(V10 instationär gehört zu TM5 und ist nicht Teil des Abschlusses.)

**Referenzfälle aus der Literatur (Anwenderwunsch: mit Fällen aus dem Netz vergleichen).** Beide sind Prüfaufgaben der NAFEMS
die Werte werden unabhängig nachgerechnet:

* **TH12 / TH12R – NAFEMS T4** „Zweidimensionale Wärmeübertragung mit Konvektion“: Platte 0,6 × 1,0 m (3D mit 10 mm Dicke, Seitenflächen
  wärmedicht), λ 52 W/(m·K), Kante y = 0 auf 100 °C, Kante x = 0 wärmedicht, Kanten x = 0,6 m und y = 1,0 m Konvektion h 750 W/(m²·K) an 0 °C.
  **Veröffentlicht: 18,3 °C am Punkt E (x = 0,6, y = 0,2).** Die Reihenlösung (Separation, 100 Glieder, Eigenwerte λ·tan(λa) = h/λ) ergibt
  18,2538 °C – sie bestätigt, dass 18,3 der gerundete Wert ist; sie dient als Soll (auch für Isolierkante 70,06 °C, Plattenmitte 28,32 °C und
  den Wärmestrom 102,87 W). Gemessen: Exact 18,2538 °C (h_max 10 mm; mit 20 mm war der Wärmestrom 1,17 % und die Bilanz 1,26 % daneben –
  **rot**, Ursache: grobes Netz an der Ecke Temperatur/Konvektion, behoben durch das feinere Netz, nicht durch Toleranz), Rapid 18,2594 °C (+0,03 %,
  Auflösung 200 = 5 mm). Gegen den veröffentlichten Wert 18,3: −0,25 % bzw. −0,22 %.
* **TH13 / TH13R – NAFEMS-Hohlzylinder mit Wärmestrom** (BMTTA(S) Nr. 15 (iii)): r 20 … 100 mm, Höhe 140 mm, λ 52, Innenfläche z 40 … 100 mm
  mit 0,5 MW/m² (Rest der Innenfläche wärmedicht), Boden, Deckel und Außenfläche 0 °C; 90°-Ausschnitt (Schnittebenen wärmedicht = Symmetrie).
  **Veröffentlicht: 59,82 °C bei r = 40 mm, z = 40 mm.** Gemessen: Exact 59,800 °C (−0,033 %), Rapid 59,823 °C (+0,005 %); Wärmestrom
  942,48 W (Q = q·A) auf 0,0001 % bzw. 0,002 %.
Erzeugung: `tests/erzeuge_faelle_tm7.py` (Geometrie, Reihenlösung, Sollwerte).

Tests je Paket (`tests/test_tm*.py`, `tests/test_tr*.py`, gui_like, über die Oberfläche angelegt); Fälle TH1–TH11
in `validation/` **in beiden Modi** (Rapid-Gruppe und Gruppe „Präzise“), Bild je Fall wie `tests/bilder_pr6.py`
(Temperaturfeld).

## 7. Probeläufe CalculiX 2.23 (TA1)

Kleine Quadermodelle (C3D8, Stahl λ 50 W/(m·K)), ein Kern, Rechenzeit aller 11 Läufe zusammen < 1 s. Eingaben
erzeugt ein Skript (Notizordner des Koordinators, `TA1_ccx_probe_erzeuge.py`); für TM2/TM3 nachstellbar.

| Probe | Karten | Ergebnis | Soll (Handrechnung) |
|---|---|---|---|
| P1 Stab 100 mm, T 100 °C unten, Konvektion h 50 W/m²K, T∞ 20 °C oben | `*HEAT TRANSFER, STEADY STATE`, `*BOUNDARY …,11,11`, `*FILM F2` | T(50) 96,364, T(100) 92,727 °C | 96,364 / 92,727 (0,00 %) |
| P1b Wärmestrom 0,5 mW/mm² unten, Konvektion oben | `*DFLUX S1` | 31,000 / 30,000 °C | 31 / 30 |
| P2 zwei Quader, nicht passende Netze, Kontaktleitwert 500 W/m²K | `*CONTACT PAIR` (Fläche zu Fläche) + `*GAP CONDUCTANCE` im **reinen** Wärmeschritt | Fuge 75,000 / 25,000 °C | 75 / 25 |
| P3 wie P2, ideal | `*TIE` | Fuge 49,64–50,39 °C | 50 (Abweichung ±0,4 K aus nicht passenden Netzen) |
| P4/P4b wie P2 mit Mechanik | `*UNCOUPLED` bzw. `*COUPLED TEMPERATURE-DISPLACEMENT` | gleich P2 | – |
| P5 Mechanik liest Feld aus P1 | `*TEMPERATURE, FILE=p1_stab.frd` (Endung `.frd` nötig, sonst Abbruch „could not be opened“) | Verlängerung 0,09164 mm | α·∫ΔT dz = 0,09164 mm |
| P6 wie P2/P3, Spalt 0,05 mm | Kontakt bzw. `*TIE` ohne Zusatz | **keine Wärme über die Fuge** (A überall 100 °C) | – |
| P7 Spalt 0,05 mm | `*TIE, POSITION TOLERANCE=0.1` | Fuge 49,67–50,42 °C | 50 |
| P7b Spalt 0,05 mm | `*CONTACT PAIR …, ADJUST=0.1` + `*GAP CONDUCTANCE` | Fuge 75,006 °C | 75 |

**Folgerungen für TM2–TM4:**
* Wärmeleitung, Konvektion, Wärmestrom, Kontaktleitwert und ideale Kopplung funktionieren im reinen Wärmeschritt
  (keine Lager nötig) – der empfohlene Weg (eigener Wärmelauf, dann Mechanik mit `*TEMPERATURE, FILE=….frd`) ist belegt.
* Kontaktleitwert endlich → `*CONTACT PAIR` + `*GAP CONDUCTANCE` (Wert konstant: zwei Zeilen für Druck 0 und groß);
  ideal → `*TIE`.
* **Spalt**: ohne Zusatz fließt keine Wärme. Paare „nur Wärme“ und Kontakte mit Spalt brauchen `ADJUST=<Suchabstand>`
  (Kontakt) bzw. `POSITION TOLERANCE=<Suchabstand>` (ideal); Suchabstand = vorhandenes Feld `Kontaktpaar.suchabstand`
  bzw. eigener Wert. ADJUST verschiebt Knoten nur im Wärmelauf; die Mechanik behält das Originalnetz.
* Warnung „no conductivity“ von ccx bei Kontaktpaaren ist ohne Wirkung (Ergebnis exakt) – nicht als Fehler melden.
* Ein Spalt mit echtem Luftwiderstand wird als Kontaktleitwert h_c ≈ λ_Luft/Spalt angegeben (Richtwert im Dialog).

## 8. Umsetzungspakete

Reihenfolge: TM1 → TM2 → TR1 → TM3 → TR2 → TM4 → TM6 → TM7 (Release); TM5 nach dem Release.

| Paket | Inhalt | Aufwand | Besitz |
|---|---|---|---|
| TM1 | Werkstoff λ/c + Bibliothek + Einheiten + neue Randbedingungsarten (Eingabe, Baum, Speichern, Rückgängig, Lastfalltabelle) + Bezugstemperatur | mittel | `materials.py`, `werkstoffe.json`, `werkstoff_dialog.py`, `bauteile.py` (Werkstoffteil), `units.py`, `bc_arten.py`, `fenster/hilfen.py`, `fenster/randbedingungen.py`, `fenster/modellbaum.py`, `fenster/projekt_io.py`, `fenster/rueckgaengig.py`, `ui/load_case_table.py` |
| TM2 | Wärmerechnung Exact (stationär) + Ergebnis Temperatur/Wärmestrom/Bilanz + Prüfliste + Validierung TH1–TH5 | mittel | `praezise/auftrag.py`, `praezise/inp_schreiben.py`, `praezise/rechnung.py`, `praezise/frd_lesen.py`, `fenster/ergebnis.py`, `ui/result_fields.py`, `fenster/pruefliste.py`, `validation/` (neue Fälle) |
| TM3 | Wärmeübergang an Kontakten und an frei gewählten Flächenpaaren (Dialog, ccx) + TH-V3 | mittel | Kontaktdialog, `auftrag.Kontaktpaar`, `inp_schreiben` (Kontaktteil Wärme) |
| TR1 | Wärmeleitung Rapid (GPU): skalarer Löser `physics/waerme.py` (Warp sparse + cg), Temperatur auf Fläche, Konvektion, Wärmestrom, Verbund über Kopplungspunkte, Ergebnisfelder und Bilanz wie TM2, TH1–TH5 auch in Rapid, Vergleich Rapid ↔ Exact | mittel–groß | neu `physics/waerme.py`, Aufruf in `physics/solver.py` bzw. Rechenablauf Rapid, `physics/field_mapping.py` (nur Feld durchreichen), neu `tests/test_tr1.py` |
| TM4 | Kopplung Feld → Wärmedehnung/Spannung (Exact) + Bericht + Export (beide Modi) + TH-V7/V8 | klein–mittel | `inp_schreiben` (`*TEMPERATURE`), `postprocessing/bericht.py`, `postprocessing/export.py`, Doku 47 |
| TR2 | Rapid: Wärmeübergang an Kontakten und „nur Wärme“-Paaren (Kopplungspunkte `contact.py`), Temperaturfeld in der Wärmedehnung (`_waermelast` und 8 Spannungspfade je Knoten statt je Bauteil), TH6–TH8 in Rapid | mittel–groß | `physics/waerme.py`, `physics/contact.py` (nur Wärmezeilen/Kopplungspunkte „nur Wärme“), `physics/solver.py` (`_waermelast`, Spannungspfade), Doku 47 |
| TM6 | Strahlung, Wärmequelle im Bauteil, Richtwert-Auswahl h/h_c, Werkstoffgrenze T_max + TH-V9 (beide Modi; Strahlung in Rapid durch Wiederholung mit linearisiertem Leitwert) | klein–mittel | `bc_arten`, `inp_schreiben`, `physics/waerme.py`, `werkstoffe.json` |
| TM7 | Einführung/Hilfe, Beispielprojekt „Kühlkörper mit Platine“ (Rapid und Exact), Abschluss-Validierung aller TH-Fälle in beiden Modi | klein | `tutorial.py`, Hilfetexte, `beispiele/` |
| TM5 | **nach dem Release**: Instationär (Zeitraum, Anfangstemperatur je Bauteil, Zeitkurven, Ergebnis über Zeit, Spannung zu gewählten Zeitpunkten) + TH-V10, beide Modi | mittel–groß | später festlegen |

Prompts: Pakete_Temperatur.md (Notizordner des Koordinators).

## 9. Entscheide des Nutzers (09.11.2026)

* Volles Modul in vernünftigem Rahmen – Einbringen, Leiten, Übertragen, Abführen, Strahlung an Umgebung, Wärmequellen,
  ausführliche Ergebnisse; bewusst weggelassen (§ 4.8 „nein“, u. a. Flüssigkeiten/Strömung, Schmelzen) bestätigt.
* **Beide Modi** (Rapid und Exact), in Rapid ohne E-Modul-Abnahme durch Temperatur.
* Zuerst eingeschwungener Zustand; **zeitlicher Verlauf nach dem Release** (TM5).
* Keine weiteren fehlenden Funktionen bekannt.
* Selbst entschieden (TA1): λ konstant in beiden Modi; einseitige Kopplung; Bezugstemperatur 23 °C; Eingabe in
  W/(m·K), W/(m²K), W, W/m².

## 9a. Umgesetzt TM7 (v5.3.32): Einführung, Beispiel, Abschluss-Validierung

* **Beispiel „Kühlkörper mit Platine“** (`beispiele/kuehlkoerper/`, erscheint als Kachel auf der Startseite; gebaut über die Oberfläche
  mit `tests/beispiel_kuehlkoerper_bauen.py`): Aluminium-Kühlkörper (70 × 40 mm, Grundplatte 5 mm, 7 Rippen 2 × 20 mm, λ 190), Platine
  40 × 30 × 1,6 mm aus Epoxidharz (λ 0,2) mit **10 W Wärmequelle**; Wärmeübergang Platine ↔ Kühlkörper über Wärmeleitpaste
  (Paar „nur Wärme“, h_c 20 000 W/(m²·K)); **Konvektion** h 10 W/(m²·K) (freie Luft, 23 °C) an allen 33 freien Flächen des Kühlkörpers;
  eine **Schraubbefestigung** (Bohrung Ø 4 mm fest) am Kühlkörper, die Platine an der Kante x = 15 mm gehalten; Strahlung ist nicht
  angelegt (Anwender kann sie ergänzen, Schild „Ihr Einstieg“); übrige Flächen wärmedicht. Der Kontakt ist bewusst „nur Wärme“ und nicht
  reibungsfrei: der erste Versuch mit reibungsfreiem Kontakt (Platine nur durch Kontakt gehalten) konvergierte in Rapid nicht (3 % der Last, 214 s,
  Exact 772 s) – verworfen, Messwerte Doku 33 „## TM7“.
* **Ergebnis** (beide gespeichert im Beispielordner unter `varianten/` und als Exact-Ergebnis neben dem Projekt; Vergleichsfenster
  „Rapid ↔ Exact“ nutzbar): Rapid 8,2 s (229 312 Voxel, GPU), Exact 37,8 s (Tet-Netz Mittel). Wärmebilanz 10,000 W zugeführt = abgeführt
  (Abweichung 2·10⁻⁹ % Rapid, 1·10⁻⁶ % Exact). Temperatur: Rapid min 85,85 / max 120,66 °C (Platine), Exact min 85,86 / max 121,72 °C – die
  größte Abweichung ist 1,1 K (0,9 %) an der heißesten Stelle. Fuge: Sprung 0,42 K (Rapid) bzw. 0,44 K (Exact), Soll q/h_c = 0,417 K.
  Spannung Von-Mises (aus der Wärmedehnung): Rapid max 196 MPa, Exact max 257 MPa – beides Spitzen an der festen Bohrung und am Halter
  (Randeinspannung bei Wärmedehnung, nicht belastbar, Abweichung der Spitze 31 %: Kerbstelle, gröberes Voxelnetz); ein Nachweis braucht dort
  Verfeinerung. **Werkstoffgrenze:** die Platine überschreitet 120 °C (Epoxidharz): der Hinweis erscheint im Ergebnis (18,9 % der Knoten darüber, Exact).
* **Umbau WG1 (v5.3.62, Entscheid):** Die Platine (Quelle im ganzen Epoxid, λ 0,2, Paar „nur Wärme“) war richtig
  gerechnet, zeigte aber fast den ganzen Temperaturunterschied in der 1,6 mm dünnen Platine (Kühlkörper einfarbig), lag über der
  Werkstoffgrenze und bog sich frei in den Kühlkörper; die Anzeige begann mit der Spannung. Jetzt: **Leistungsbaustein**
  25 × 20 × 3 mm, Kupfer, 10 W, Kontakt „Ohne Abheben“ mit Wärmeleitpaste h_c 20 000 W/(m²·K), an zwei Seiten gleitend gehalten,
  Bohrung als Zylinderlager (radial frei). Rapid 77,6 … 81,1 °C (10 s), Exact 77,7 … 81,1 °C (65 s), Fuge 0,969 K (Hand 0,967 K),
  Erwärmung Kühlkörper 55,7 K (Hand 55,6 K), Bilanz 10,000 W. Nach der Rechnung zeigt das Programm zuerst die Temperatur, die
  Vorschau ebenfalls; Hinweise „Wärmequelle in schlecht leitendem Bauteil“ und „Keine Wärmezufuhr“ (statt „Bilanz 100 %“);
  Exact-Fugensprung an den Gegenpunkten (vorher +4 … +8 %). Doku 33 „## WG1“.
* **Einführung:** neuer Teil „Temperatur (Beispiel Kühlkörper mit Platine, seit WG1 mit Leistungsbaustein)“ (Hilfe → Einführung anzeigen, `tutorial.schritte_temperatur`): neun
  Schilder (Beispiel laden, Werkstoff λ, Wärme auf Flächen, Wärmequelle, Wärme zwischen Bauteilen h_c, Rechnen in Rapid oder Exact,
  Ergebnisse Temperatur/Wärmestromdichte/Bilanz, Vergleich Rapid ↔ Exact, Einstieg); jedes höchstens 40 Wörter und 3 Sätze (EW2); die Führung rechnet nie.
* **Abschluss-Validierung:** § 6.1. Funktionsumfang § 4.8 vollständig umgesetzt bis auf TM5 (instationär, nach dem Release).

## 10. Risiken

* Wärmeübergang an nicht verbundenen Kontakten: in § 7 belegt; Fallstrick Spalt (ohne ADJUST/Toleranz keine Wärme).
* Einheitenfehler (Faktor 1000 bei h, q) – durch V2/V6 abgedeckt.
* Gemeinsame Knoten bei Verbund ⇒ kein Übergangswiderstand an Klebefugen möglich (Hinweis im Dialog).
* Viele Hilfsknoten (Schrauben, starre Kopplungen) brauchen Temperaturen → `*TEMPERATURE` als Knotenliste mit
  Hilfsknoten wie heute `t_hilf`.
* Lastschritte/Lastfälle mit Wärme: je Lastfall eine Wärmerechnung (Sekunden) – im Fortschritt sichtbar machen.

## 9b. Bedienkonzept Temperatur (v5.3.72, TB2; Entscheid)

Anlass: NP1 B3/B4, Urteil des Nutzers „das Temperaturbedienkonzept ist schlecht und muss deutlich nachgeschärft werden (Auswahl,
Namen, Orte, Ergebnisanzeige)“ (N16, N54, N55, N56, N60, N61, N62). Bestand vorher: Wärme an vier Orten – Band „Werkstoff“ (Knopf
„Temperatur“ = ΔT und „Bezug“), Band „Wärme“ (ein Knopf „Temperatur“ mit acht Menüeinträgen), Eigenschaftsfeld des Bauteils (ΔT,
Anfangstemperatur, Wärmequelle), Rechtsklick „Temperatur ändern …“ am Bauteil. Heizleistung ließ sich nur auf eine Fläche legen.

**Neu (ein Ort):**
* **Band Lasten & Lager → Gruppe „Wärme“:** Knopf **„Wärme definieren“** (öffnet das Fenster, kein Menü) und Knopf **„Umgebung (Luft)“**
  (Standard-Wärmeabgabe an Luft, vorher Menüeintrag). Der Knopf „Temperatur“ im Band „Werkstoff“ und das Menü sind weg.
* **Bezugstemperatur nur im Band „Werkstoff“** (Knopf „Bezug 23 °C“), nicht mehr im Wärme-Menü.
* **Fenster „Wärme definieren“:** Zeile **„Wirkt auf“** = *Fläche (im 3D-Bild gewählt)* oder *Ganzes Bauteil (im Modellbaum gewählt)*; ohne
  Angabe entscheidet die Auswahl (nur ein Bauteil gewählt, keine Fläche → ganzes Bauteil, sonst Fläche; Aufruf `on_apply_waerme(0..4)`
  öffnet wie bisher auf „Fläche“, `5` = Wärmequelle, `6` = ΔT).
  * Fläche: *Fläche auf Temperatur halten (°C)*, *Wärmeabgabe an Luft/Wasser (Konvektion)*, *Heizleistung auf der Fläche (W)*,
    *Wärmestrom auf der Fläche (W/m²)*, *Wärmeabstrahlung (Emissionsgrad, Umgebungstemperatur)* (nur Anzeigenamen in
    `bc_arten.ANZEIGE_NAMEN`; Schlüsseltexte, Projektdateien und Tests unverändert).
  * Ganzes Bauteil (Bauteil-Auswahl im Fenster, zeigt den aktuellen Wert): *Wärmequelle im Bauteil (W)* (N60, vorher nur im
    Eigenschaftsfeld) und *Temperaturänderung ΔT des Bauteils (nur Wärmedehnung)* (N55); der Hilfetext erklärt, dass ΔT nicht mehr
    gilt, sobald Wärme gerechnet wird (Prüfliste TM4).
* **Eigenschaftsfeld Bauteil:** Zeilen bleiben (α, ΔT, λ/c, Anfangstemperatur, Wärmequelle im Bauteil), ΔT heißt jetzt
  „Temperaturänderung ΔT des Bauteils, nur Wärmedehnung“.
* **Farben (N56):** Wärmeflächen **violett** `#b44bf0` (vorher dunkelorange, sah wie die orange Auswahl aus); Lager grün, Last rot,
  Auswahl orange. **Legende** der vorkommenden Randbedingungsarten unten links neben den Bauteilfarben (`bauteile._bc_legende_zeilen`).
* **Anzeige (N54):** Ergebnisbild, Farbskala, Min/Max-Marken und Hinweis-Marken stehen nur in den Reitern Rechnen, Ergebnisse und
  Bericht (`reiter._ergebnis_je_reiter`, `DOCK_SEITE == 1`); in Geometrie, Werkstoffe & Kontakte, Lasten & Lager und Netz bleibt das
  Modell mit seinen Randbedingungen frei. Das Ergebnis bleibt erhalten, beim Zurückwechseln erscheint es wieder.
* **Konstantes Feld (N62):** Spanne der Temperatur < 0,05 K → feste Skala Wert ± 0,5 K (ruhige Mittelfarbe) und Skalentitel
  „Temperatur überall 23,0 °C“ (`ergebnis._temperatur_konstant_pruefen`, beide Modi; eine selbst gesetzte Skala bleibt).
* **Hinweis „Keine Wärmezufuhr“ (N61):** schon in der **Prüfliste vor der Rechnung** (`waerme._waerme_zufuhr`): keine Wärmequelle, keine
  Heizleistung/Wärmestromdichte, keine Fläche mit Temperatur ≠ Umgebung (Bezug bzw. T∞ von Luft, Konvektion, Strahlung); Konvektion und
  Strahlung bei Umgebung = Bezug zählen nicht. Der Hinweis nach der Rechnung (WG1) bestand schon und kommt in Rapid und Exact. „Keine
  Last“ erscheint nicht mehr, wenn Wärme zugeführt wird (Wärmedehnung ist dann die Last).
* **Migration:** Projektformat unverändert (`waerme`, `part_quelle`, ΔT-Randbedingung, Wärme-Randbedingungen); Altprojekte und das Beispiel
  Kühlkörper laden unverändert. Einführung (Teile „Werkstoffe“ und „Temperatur“) auf die neuen Namen und Farben umgeschrieben.

### 9b.1 Nachtrag WB1 (v5.3.77; NP1 N70, N71, N73, N74, N77; Entscheid Welle 2 Frage 1 = (a))
* **Bauteil auf Temperatur halten (N71):** Fenster „Wärme definieren“ → *Ganzes Bauteil* → dritte Art **„Bauteil auf Temperatur halten (°C)“**
  (Aufruf `on_apply_waerme(7)`); leeres Feld = nicht mehr festgehalten. Ebenso im Eigenschaftsfeld des Bauteils („Temperatur halten (°C)“).
  Stationär: alle Knoten des Bauteils fest auf dem Wert, die übrigen Bauteile stellen sich im Gleichgewicht ein (Beispiel A 23 °C,
  B 50 °C). Nicht die Anfangstemperatur (TM5, zeitlicher Verlauf nach dem Release).
  * Daten: `MainWindow.part_halten` {Bauteil: °C}, Projekt `waerme.halten` {"i": °C} (nur wenn gesetzt; ältere Versionen ignorieren
    den Eintrag, Projektformat unverändert). Exact: `Auftrag.waerme_halten`, Rapid: `WarpSolver.waerme_halten`.
  * Rapid (`physics/waerme.py`): Knoten aller Zellen des Bauteils in `fest` (wie „Temperatur auf Fläche“ mit Knoten auf der Fläche), Reaktion
    = Bilanzzeile. Exact (`praezise/waerme.py`): Knotengruppe `NB<i>` aller Tet10-Knoten des Bauteils, `*BOUNDARY 11` und `RFL` (Knoten,
    die schon eine Temperaturfläche hält, bleiben dort). Lastschritte: wie die Wärmequelle – im letzten Schritt der Wert, davor die
    Bezugstemperatur. **Exact-Bilanz:** RFL an festen Knoten enthält die Abgabe über *FILM/*RADIATE dieser Knoten nicht (gemessen: Block
    50 °C im Verbund, RFL 0,178 W gegen Abgabe 0,363 W); `WaermeSchreiber._halten_film_korrektur` rechnet ∫ N_i·q dA der Konvektions- und
    Strahlungsflächen an den gehaltenen Knoten nach und schlägt sie der Zeile zu (danach 0,3628 W, Bilanz 5·10⁻⁶ %). Bei Verbund auf gewählten
    Flächen (*TIE) und idealer Fuge führt das gehaltene Bauteil die Kopplung (nie abhängige Knoten).
  * Wärmebilanz: Zeile **„Bauteil „B“ auf 50 °C gehalten“** (Art `temp_bauteil`) mit der Leistung, die dafür zu- (+) oder abgeführt
    werden muss. Prüfliste und Modellprüfung: ein gehaltenes Bauteil (oder eine Wärmequelle) reicht für eine reine Temperaturrechnung
    (vorher „Keine Randbedingung“ / „mindestens ein Lager und eine Kraft“), es hält seine Bauteilgruppe (kein „braucht eine Temperatur“).
  * Prüfung `tests/test_wb1.py`: zwei Stahlblöcke, Paar „nur Wärme“ h_c 100 W/(m²·K): beide gehalten → Q = h_c·A·27 K = 0,27 W
    (Rapid 0,27000, Exact 0,27000 W); nur B gehalten, A an Luft → Hand 0,1088 W / T_A 39,12 °C, Rapid 0,1075 W / 39,25 °C, Exact
    0,1082 W / 39,18 °C; Verbund, A 50 °C, Luft überall → Hand 0,3645 W, Rapid 0,3590 W, Exact 0,3628 W. Kühlkörper (Baustein 50 °C
    gehalten): Rapid 4,6573 W, Exact 4,6578 W (Doku 33 „## WB1“).
* **Modellbaum (N70):** je Bauteil Zeilen `wteil_quelle_<i>` „Wärme [Wärmequelle 10 W]“, `wteil_halten_<i>` „Wärme [ganzes Bauteil auf 50 °C
  gehalten]“ und – nur wenn gesetzt – `wteil_t0_<i>` „Wärme [Anfangstemperatur … – wirkt erst bei zeitlichem Verlauf (später) …]“, unter dem
  Bauteil nach seinen Lagern/Lasten, sichtbar in Lasten & Lager und Rechnen/Ergebnisse/Bericht. Doppelklick öffnet „Wärme definieren“ mit
  Bauteil und Art, Klick zeigt die Bauteileigenschaften, Entf entfernt den Wert. ΔT steht wie bisher als Randbedingung „Temperatur [ΔT …]“.
* **Eigenschaftsfeld (N73):** Beschriftungen brechen um (nicht mehr abgeschnitten), λ und c in eigenen Zeilen, neues Feld „Temperatur halten
  (°C)“; **Anfangstemperatur** nur, wenn eine gesetzt ist – dann als Hinweis „wirkt erst bei zeitlichem Verlauf (später), nicht in dieser
  Rechnung“ mit Knopf „Anfangstemperatur entfernen“.
* **Wärmebilanz-Namen (N74, N77):** jede Zeile einer Wärme-Randbedingung auf Flächen nennt das Bauteil („Konvektion an „Kühlkörper“ (h = 10
  W/(m²·K), T∞ = 23 °C)“), Rapid und Exact gleich (`waermebilanz.flaechen_anzeige`). Fugen in Rapid mit den Namen aus dem Modellbaum statt
  „Bauteil 1/2“, Richtung und Temperaturen „Leistungsbaustein → Kühlkörper“, „T Leistungsbaustein“ statt „A → B“, „T_A“ (`name_a`/`name_b`
  in `fugen`, `waermebilanz.fugen_zeilen`).
