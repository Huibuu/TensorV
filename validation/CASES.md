# Validierungsfälle

Alle Fälle: Baustahl **E = 210 000 MPa, ν = 0.3, ρ = 7.85 g/cm³** (linear-elastisch, isotrop). Einheiten mm, N, MPa.
Jeder Fall liegt in `validation/cases/` als Geometrie (`.stp`) und als in der App ladbares Projekt (`.json`).
Symmetrien sind als reibungsfreie Lagerung (Gleitend) modelliert – in anderen FEM-Programmen identisch nachbaubar.
**Testen mit einem Klick:** `Solver_Validierung.bat` im Projektordner doppelklicken → „Alle Tests starten“.
Ergebnis: `validation/REPORT.md` (aktueller Lauf mit Trend zum vorherigen) und `validation/HISTORY.md` (Protokoll aller Läufe).
Konsole: `venv\Scripts\python.exe validation\run_validation.py` (optional `--only FALL1 FALL2`, `--list` zeigt alle IDs).
Neue Fälle: in `validation/generate_cases.py` ergänzen und `python validation/generate_cases.py FALL_ID` ausführen
(ohne Argument werden alle Fälle neu erzeugt). Der Testlauf findet neue Fälle automatisch.

## Was der 1-Klick-Test prüft

1. **43 Validierungsfälle** (dieses Dokument): Projekt laden → voxelisieren → lösen → Messgrößen mit Sollwert
   vergleichen. Messgrößen-Typen: Verschiebung `ux/uy/uz`, Spannung `sxx/syy/szz`, Von-Mises `svm` (am Punkt,
   trilinear aus den Voxelknoten), Differenz zweier Punkte `<feld>_diff`, Schraubenkraft `bolt_force`, Kontakt:
   Normalkraft `contact_force`, resultierende Reibkraft `friction_force`, max. Kontaktdruck `contact_pmax`.
   Lastschritte (Doku 48): der Schlüssel `schritt` liest die Messgröße aus dem Ergebnis dieses Schritts (Standard: der
   letzte), `schritt_diff` = [k1, k2] bildet Wert(k1) − Wert(k2).
2. **Regressionstests** `tests/test_*.py` (Fall-ID `TEST_<Datei>`), jede Prüfung als eigene Zeile:
   * `test_solver_physics.py` – Solver direkt: Schwerkraftsumme, Drehmoment (keine Resultierende, Mx = T),
     Schraubenvorspannung, ungelagertes Modell (darf nicht als konvergiert gelten), Zugstab, Gleitlager, vorgegebene
     Verschiebungen, Lochplatte (keine Kerbspitzen, schnelle Konvergenz).
   * `test_contact.py` – Kontakt am Solver, analytisch: reibungsfrei unter Druck/Zug, Verbund, Spalt schließt sich,
     Reibung Haften und Gleiten.
   * `test_saveload_gui.py` – echte Oberfläche (offscreen): Baugruppe mit Kontakt, alle Ergebnisgrößen,
     Speichern/Laden/Varianten/Vergleich, identisches Ergebnis nach dem Laden.

| Gruppe | Fälle |
|---|---|
| Lastarten (T) | T01_Zugstab_Kraft, T02_Kragbalken_KraftVektor, T03_Rohr_Innendruck, T09_Rohr_Aussen_Eingespannt, T04_Welle_Torsion, T05_Zugstab_VerschiebungNormal, T06_Balken_VerschiebungVektor, T07_Stab_Schwerkraft, T08_Schraube_Vorspannung, T10_Schraube_Kopf_Vorspannung |
| Kombiniert (C) | C1_Welle_Biegung_Torsion, C2_Rohr_Druck_Axialzug |
| Kerben/komplex (K1–K2) | K1_Lochplatte, K2_Hohlkugel_Innendruck |
| Kontakt (K3–K6, W3–W4) | K3_Kontakt_Bloecke_Druck, K4_Hertz_Zylinder, K5_Reibung_Gleiten, K6_Reibung_Haften, W3_Waermedehnung_Bimetall, W4_Waermedehnung_Huelse_Bolzen |
| Lastschritte (LS) | LS1_Kraftverhaeltnis_Huelse, LS7_Waermedehnung_nach_Anziehen, LS4_Rutschgrenze_Haften, LS5_Rutschgrenze_Gleiten, LS8_Rutschgrenze_Axiallast_Haften, LS8G_Rutschgrenze_Axiallast_Gleiten |

Ein Fall ist **bestanden**, wenn alle Messgrößen in der Toleranz liegen und der Solver konvergiert ist.

## T01_Zugstab_Kraft – Zugstab – Kraft normal (Normalkraft)

**Geometrie:** Quader 100 × 10 × 10 mm, x = 0…100, y = 0…10, z = 0…10  
**Datei:** `cases/T01_Zugstab_Kraft.stp`, Projekt `cases/T01_Zugstab_Kraft.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche z = 0 | – |
| Kraft Normal (N) | Stirnfläche x = 100 (−10 000 N = Zug) | -10000.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σxx in Stabmitte | [50, 5, 5] | 100 MPa | σ = F / A = 10 000 / 100 | ±3 % |
| Verlängerung u_x am Ende | [100, 5, 5] | 0.047619 mm | Δl = F·l / (E·A) | ±3 % |
| Querkontraktion u_y an y = 10 | [50, 10, 5] | -0.0014286 mm | u_y = −ν·σ/E · b | ±5 % |

*Referenz:* Elementare Festigkeitslehre (Hooke), exakt für diese Lagerung (statisch bestimmt, keine Querdehnungsbehinderung).

*Literatur:*

- [1] Gross, Hauger, Schröder, Wall: Technische Mechanik 2 – Elastostatik, Kap. 1 (Zug und Druck in Stäben)
- [2] Hibbeler: Mechanics of Materials, Kap. 3–4 (Axial Load)

## T02_Kragbalken_KraftVektor – Kragbalken – Kraft als Vektor (Querkraft am Ende)

**Geometrie:** Quader 200 × 20 × 20 mm, x = 0…200, y = −10…10, z = −10…10  
**Datei:** `cases/T02_Kragbalken_KraftVektor.stp`, Projekt `cases/T02_Kragbalken_KraftVektor.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche x = 0 | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche x = 200, F = (0, 0, −1000) N | [0.0, 0.0, -1000.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z am Ende | [200, 0, 0] | -0.95981 mm | w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko) | ±3 % |
| Biegespannung σxx oben bei L/2 | [100, 0, 10] | 75 MPa | σ = M·c/I, M = F·L/2 | ±5 % |
| Biegespannung σxx unten bei L/2 | [100, 0, -10] | -75 MPa | σ = −M·c/I | ±5 % |

*Referenz:* Timoshenko-Balkentheorie. Im 3D-Volumenmodell ist die Durchbiegung durch die Einspannung ~0.5 % größer.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)
- [4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Balken, Tabelle Kragträger mit Einzellast)
- [5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)

## T03_Rohr_Innendruck – Dickwandiges Rohr – Innendruck (Druck auf gekrümmter Fläche)

**Geometrie:** Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 20 mm (z = 0…20), Quadrant x ≥ 0, y ≥ 0  
**Datei:** `cases/T03_Rohr_Innendruck.stp`, Projekt `cases/T03_Rohr_Innendruck.json`  
**Voxel-Auflösung (längste Kante):** 120

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 0 | – |
| Druck (MPa) | Innenfläche r = 20 (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Tangentialspannung σθ innen (= σxx bei x = 0) | [0, 20.0, 10] | 166.67 MPa | σθ(r_i) = p·(r_a² + r_i²)/(r_a² − r_i²) | ±5 % |
| Radialspannung σr innen (= σyy bei x = 0) ¹ | [0, 20.0, 10] | -100 MPa | σr(r_i) = −p | ±5 % |
| Tangentialspannung σθ außen | [0, 40.0, 10] | 66.667 MPa | σθ(r_a) = 2·p·r_i²/(r_a² − r_i²) | ±5 % |
| Von-Mises innen | [0, 20.0, 10] | 233.33 MPa | √(σθ² + σr² − σθ·σr), σz = 0 (offenes Rohr) | ±5 % |
| Radialverschiebung innen (u_y bei x = 0) | [0, 20.0, 10] | 0.01873 mm | u = r_i·p·r_i²/(E(r_a² − r_i²))·[(1−ν) + (1+ν)·r_a²/r_i²] (ebener Spannungszustand) | ±3 % |

*Referenz:* Lamé-Gleichungen, dickwandiges Rohr mit offenen Enden (σz = 0).

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (Rotationssymmetrische Spannungsverteilung – dickwandiges Rohr)
- [3] Dubbel, Festigkeitslehre (dickwandige Rohre)
- [4] Roark's Formulas for Stress and Strain, Kap. 13 (dickwandige Druckbehälter)

## T09_Rohr_Aussen_Eingespannt – Dickwandiges Rohr – Innendruck, Außenfläche fest eingespannt (Spannung an der Lagerung)

**Geometrie:** Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 10 mm (z = 0…10), Quadrant x ≥ 0, y ≥ 0  
**Datei:** `cases/T09_Rohr_Aussen_Eingespannt.stp`, Projekt `cases/T09_Rohr_Aussen_Eingespannt.json`  
**Voxel-Auflösung (längste Kante):** 120

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 0 (ebener Verzerrungszustand) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 10 (ebener Verzerrungszustand) | – |
| Fest (XYZ gesperrt) | Außenfläche r = 40 fest | – |
| Druck (MPa) | Innenfläche r = 20 (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Radialspannung σr an der Einspannung (= σyy bei x = 0, r = 40) | [0, 40.0, 5] | -53.846 MPa | σr(r_a) = 2(λ+2μ)·A, A = −p/(2(λ+μ) + 2μ·r_a²/r_i²) | ±5 % |
| Tangentialspannung σθ an der Einspannung (= σxx bei x = 0, r = 40) | [0, 40.0, 5] | -23.077 MPa | σθ(r_a) = 2λ·A | ±5 % |
| Tangentialspannung σθ innen | [0, 20.0, 5] | 23.077 MPa | σθ(r_i) = 2(λ+μ)A + 2μB/r_i², B = −A·r_a² | ±5 % |
| Radialspannung σr innen | [0, 20.0, 5] | -100 MPa | σr(r_i) = −p | ±5 % |
| Radialverschiebung innen (u_y bei x = 0) | [0, 20.0, 5] | 0.0057143 mm | u_r(r_i) = A·r_i + B/r_i (nach außen positiv) | ±3 % |

*Referenz:* Lamé, ebener Verzerrungszustand (Stirnflächen gleitend gelagert), Außenfläche u = 0: u_r = A·r + B/r.

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (Rotationssymmetrische Spannungsverteilung)
- [1] Gross et al.: Technische Mechanik 2 (dickwandige Rohre)

## T04_Welle_Torsion – Rundwelle – Drehmoment (Torsion)

**Geometrie:** Zylinder Ø 20 mm, Länge 200 mm (z = 0…200)  
**Datei:** `cases/T04_Welle_Torsion.stp`, Projekt `cases/T04_Welle_Torsion.json`  
**Voxel-Auflösung (längste Kante):** 300

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche z = 0 | – |
| Drehmoment Vektor (Nm) | Stirnfläche z = 200, M = (0, 0, 100) Nm | [0.0, 0.0, 100.0] Nm |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises an der Oberfläche (z = 100) | [10.0, 0, 100] | 110.27 MPa | τ = T·r/J, σv = √3·τ | ±5 % |
| Verdrehung: u_y(z=150) − u_y(z=50) bei r = 10 | [10.0, 0, 150] − [10.0, 0, 50] | 0.07882 mm | Δφ = T·Δl/(G·J), u = r·Δφ | ±3 % |

*Referenz:* Torsion des Kreisquerschnitts (Saint-Venant), J = π·d⁴/32.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 5 (Torsion)
- [4] Roark's Formulas for Stress and Strain, Kap. 10 (Torsion, Vollkreisquerschnitt)

## T05_Zugstab_VerschiebungNormal – Zugstab – vorgegebene Verschiebung normal

**Geometrie:** Quader 100 × 10 × 10 mm, x = 0…100, y = 0…10, z = 0…10  
**Datei:** `cases/T05_Zugstab_VerschiebungNormal.stp`, Projekt `cases/T05_Zugstab_VerschiebungNormal.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche z = 0 | – |
| Verschiebung Normal (mm) | Stirnfläche x = 100: −0.05 mm (= 0.05 mm nach außen) | -0.05 mm |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σxx in Stabmitte | [50, 5, 5] | 105 MPa | σ = E·Δl/l | ±3 % |
| u_x am Ende | [100, 5, 5] | 0.05 mm | Vorgabe | ±1 % |
| u_x in Stabmitte | [50, 5, 5] | 0.025 mm | linear | ±2 % |

*Referenz:* Hooke, exakt (statisch bestimmt).

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 1 (Hookesches Gesetz)

## T06_Balken_VerschiebungVektor – Balken – Ende per Verschiebungsvektor geführt

**Geometrie:** Quader 200 × 20 × 20 mm, x = 0…200, y = −10…10, z = −10…10  
**Datei:** `cases/T06_Balken_VerschiebungVektor.stp`, Projekt `cases/T06_Balken_VerschiebungVektor.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche x = 0 | – |
| Verschiebung Vektor (mm) | Stirnfläche x = 200: (0, 0, −0.5) mm | [0.0, 0.0, -0.5] mm |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σxx oben bei L/4 | [50, 0, 10] | 76.367 MPa | M(x) = F·(L/2 − x), F = δ / (L³/(12EI) + L/(κGA)) | ±5 % |
| σxx oben bei 3L/4 | [150, 0, 10] | -76.367 MPa | Wendepunkt in Balkenmitte | ±5 % |
| u_z in Balkenmitte | [100, 0, 0] | -0.25 mm | Symmetrie: δ/2 | ±3 % |

*Referenz:* Beidseitig eingespannter Balken mit Endverschiebung (Timoshenko).

*Literatur:*

- [4] Roark's Formulas for Stress and Strain, Kap. 8 (Balken: Einspannung / geführtes Ende)
- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (statisch unbestimmte Balken)

## T07_Stab_Schwerkraft – Hängender Stab – Eigengewicht (Schwerkraft)

**Geometrie:** Quader 20 × 20 × 1000 mm, z = 0…1000, oben (z = 1000) aufgehängt  
**Datei:** `cases/T07_Stab_Schwerkraft.stp`, Projekt `cases/T07_Stab_Schwerkraft.json`  
**Voxel-Auflösung (längste Kante):** 500

**Schwerkraft:** [0.0, 0.0, -9.81] m/s²

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Oberseite z = 1000 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche y = 0 | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σzz bei halber Höhe | [10, 10, 500] | 0.038504 MPa | σ(z) = ρ·g·z | ±3 % |
| σzz knapp unter der Aufhängung (z = 900) | [10, 10, 900] | 0.069308 MPa | σ(z) = ρ·g·z | ±3 % |
| Absenkung des unteren Endes | [10, 10, 0] | -0.00018335 mm | w = ρ·g·L²/(2E) | ±3 % |

*Referenz:* Stab unter Eigengewicht, exakt. Erdbeschleunigung 9.81 m/s² in −Z, Dichte 7850 kg/m³.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 1 (Stab unter Eigengewicht)

## T08_Schraube_Vorspannung – Schraube in Hülse – Schraubenvorspannung

**Geometrie:** Baugruppe: Schraube Ø 8 × 60 mm (z = 0…60) und Hülse (Rohr Ø 20/12, z = 6…54) mit zwei Scheiben Ø 24 × 6 mm (Bohrung Ø 8) an den Enden. Schraube und Scheiben sind in den Bohrungen verbunden (verklebt), zwischen Schaft und Hülse 2 mm Spalt.  
**Datei:** `cases/T08_Schraube_Vorspannung.stp`, Projekt `cases/T08_Schraube_Vorspannung.json`  
**Voxel-Auflösung (längste Kante):** 240

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Unterseite der unteren Scheibe (z = 0) | – |
| Schraubenvorspannung (N) | Mantelfläche der Schraube, 10 000 N | 10000.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σzz in der Hülse (Mitte) | [8, 0, 30] | -49.736 MPa | Hülse trägt −F: σ = −F/A_Hülse (Gleichgewicht) | ±5 % |
| σzz im Schraubenschaft (Mitte) | [0, 0, 30] | 198.94 MPa | σ = F/A_Schaft (inkl. Vorspannung) | ±5 % |
| erreichte Schraubenkraft | [0, 0, 30] | 10000 N | Vorgabe (kraftgesteuerte Vorspannung) | ±2 % |

*Referenz:* Gleichgewicht im verspannten System. Vorspannkraft 10 000 N auf den Schaft, Kontakt Schraube/Scheiben 'Verbund'.

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kräfte im verspannten System)

## T10_Schraube_Kopf_Vorspannung – Schraube mit Kopf und Mutter in Hülse – Schraubenvorspannung (Querschnitt im Mittelschnitt)

**Geometrie:** Wie T08, aber der Schraubenkörper ist ein Bauteil aus Schaft Ø 8 × 60 mm (z = 0…60), Kopf Ø 16 × 6 mm (z = 60…66) und Mutter Ø 16 × 6 mm (z = −6…0). Volumen/Länge des ganzen Körpers wäre 75 mm² statt 50,3 mm² Schaftquerschnitt.  
**Datei:** `cases/T10_Schraube_Kopf_Vorspannung.stp`, Projekt `cases/T10_Schraube_Kopf_Vorspannung.json`  
**Voxel-Auflösung (längste Kante):** 240

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Unterseite der unteren Scheibe (z = 0) | – |
| Schraubenvorspannung (N) | Schaftmantel der Schraube, 10 000 N | 10000.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σzz in der Hülse (Mitte) | [8, 0, 30] | -49.736 MPa | Hülse trägt −F: σ = −F/A_Hülse (Gleichgewicht) | ±5 % |
| σzz im Schraubenschaft (Mitte) | [0, 0, 30] | 198.94 MPa | σ = F/A_Schaft (inkl. Vorspannung) | ±5 % |
| erreichte Schraubenkraft | [0, 0, 30] | 10000 N | Vorgabe (kraftgesteuert) | ±2 % |

*Referenz:* Gleichgewicht im verspannten System; Schnitt in Schaftmitte: Schaft +F, Hülse −F (statisch bestimmt, unabhängig von Kopf und Mutter).

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kräfte im verspannten System)

## C1_Welle_Biegung_Torsion – Kombiniert: Rundwelle mit Querkraft und Drehmoment

**Geometrie:** Zylinder Ø 20 mm, Länge 200 mm (z = 0…200)  
**Datei:** `cases/C1_Welle_Biegung_Torsion.stp`, Projekt `cases/C1_Welle_Biegung_Torsion.json`  
**Voxel-Auflösung (längste Kante):** 300

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche z = 0 | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche z = 200, F = (1000, 0, 0) N | [1000.0, 0.0, 0.0] N |
| Drehmoment Vektor (Nm) | Stirnfläche z = 200, M = (0, 0, 100) Nm | [0.0, 0.0, 100.0] Nm |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises bei z = 100, x = +10 (Druckseite) | [10.0, 0, 100] | 168.43 MPa | σv = √(σb² + 3τ²), σb = F·(L−z)·r/I, τ = T·r/J | ±5 % |
| Von-Mises bei z = 100, x = −10 (Zugseite) | [-10.0, 0, 100] | 168.43 MPa | wie oben | ±5 % |
| Biegespannung σzz bei z = 100, x = −10 | [-10.0, 0, 100] | 127.32 MPa | Kraft in +x biegt die Welle nach +x → Zug auf der Seite x = −10 | ±5 % |

*Referenz:* Superposition Biegung (Euler-Bernoulli) und Torsion, Gestaltänderungsenergiehypothese.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4, 5 und 9 (Biegung, Torsion, Festigkeitshypothesen)
- [9] Roloff/Matek: Maschinenelemente, Kap. Achsen und Wellen (Vergleichsspannung)

## C2_Rohr_Druck_Axialzug – Kombiniert: dickwandiges Rohr mit Innendruck und Axialzug

**Geometrie:** wie T03: Viertel-Rohr r_i = 20, r_a = 40 mm, Länge 20 mm  
**Datei:** `cases/C2_Rohr_Druck_Axialzug.stp`, Projekt `cases/C2_Rohr_Druck_Axialzug.json`  
**Voxel-Auflösung (längste Kante):** 120

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 0 | – |
| Druck (MPa) | Innenfläche r = 20 (100 MPa) | 100.0 MPa |
| Kraft Normal (N) | Stirnfläche z = 20: −47123.9 N (Zug, σz = 50 MPa) | -47123.89 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σθ innen (σxx bei x = 0) | [0, 20.0, 10] | 166.67 MPa | Lamé | ±5 % |
| σz (σzz) innen | [0, 20.0, 10] | 50 MPa | σz = F/A | ±5 % |
| Von-Mises innen | [0, 20.0, 10] | 231.54 MPa | σv aus σθ, σr, σz | ±5 % |
| Radialverschiebung innen (u_y) | [0, 20.0, 10] | 0.017302 mm | Lamé + Querkontraktion −ν·σz·r/E | ±4 % |

*Referenz:* Lamé + Superposition Axialspannung. Toleranz ±5 % (ab v3.7.1 einheitlich, Vorgabe Nutzer; bis v3.7.0 ±6 %): Die voll auskonvergierte Lösung (PCG 1e-9) lag bei +5,05 % – Diskretisierungsfehler der Voxel an der gekrümmten Innenwand. Bis v3.0.2 lag der Wert nur deshalb in ±5 %, weil der PCG mit dem damaligen Glätter früher abbrach (+4,8 … +4,9 %).

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4 (dickwandiges Rohr)
- [4] Roark's Formulas for Stress and Strain, Kap. 13

## K1_Lochplatte – Komplex: Lochplatte unter Zug (Kerbspannung)

**Geometrie:** Viertel der Platte 100 × 100 × 1 mm mit Bohrung Ø 10 mm (Mitte im Ursprung): x = 0…50, y = 0…50, z = 0…1  
**Datei:** `cases/K1_Lochplatte.stp`, Projekt `cases/K1_Lochplatte.json`  
**Voxel-Auflösung (längste Kante):** 400

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Unterseite z = 0 | – |
| Kraft Normal (N) | Stirnfläche x = 50: −500 N (σ0 = 10 MPa Zug) | -500.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kerbspannung σxx am Lochscheitel | [0, 5, 0.5] | 30.322 MPa | Heywood: Kt,net = 2 + (1 − d/W)³, σmax = Kt,net·σ0/(1 − d/W) | ±4 % |
| Nennspannung σxx weit weg | [45, 45, 0.5] | 10 MPa | σ0 = F/A | ±3 % |

*Referenz:* Heywood (1952) bzw. Peterson's Stress Concentration Factors, Chart 4.1 (d/W = 0.1 → Kt,g ≈ 3.03).

*Literatur:*

- [10] Pilkey, Pilkey: Peterson's Stress Concentration Factors, 3. Aufl., Kap. 4 (Platte endlicher Breite mit zentraler Bohrung unter Zug)
- [11] Heywood: Designing by Photoelasticity, Chapman & Hall, 1952 (Näherungsformel Kt,net = 2 + (1 − d/W)³)
- [12] Kirsch: Die Theorie der Elastizität und die Bedürfnisse der Festigkeitslehre, Zeitschrift des VDI 42 (1898), S. 797–807

## K2_Hohlkugel_Innendruck – Komplex: dickwandige Hohlkugel unter Innendruck

**Geometrie:** Achtel einer Hohlkugel r_i = 20, r_a = 40 mm (Mittelpunkt im Ursprung), x, y, z ≥ 0  
**Datei:** `cases/K2_Hohlkugel_Innendruck.stp`, Projekt `cases/K2_Hohlkugel_Innendruck.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche z = 0 | – |
| Druck (MPa) | innere Kugelfläche (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises innen (Raumdiagonale) | [11.547005383792516, 11.547005383792516, 11.547005383792516] | 171.43 MPa | σv = σt − σr, σt(r_i) = p·(r_a³ + 2r_i³)/(2(r_a³ − r_i³)), σr = −p | ±5 % |
| Von-Mises außen (Raumdiagonale) | [23.094010767585033, 23.094010767585033, 23.094010767585033] | 21.429 MPa | σv(r_a) = σt(r_a) = 3·p·r_i³/(2(r_a³ − r_i³)) | ±5 % |
| Tangentialspannung innen (σyy auf der x-Achse) | [20.0, 0, 0] | 71.429 MPa | σt(r_i) = p·(r_a³ + 2r_i³)/(2(r_a³ − r_i³)) | ±5 % |
| Radialspannung innen (σxx auf der x-Achse) ¹ | [20.0, 0, 0] | -100 MPa | σr(r_i) = −p | ±5 % |
| Radialverschiebung innen (u_x auf der x-Achse) | [20.0, 0, 0] | 0.007619 mm | u = p·r_i/(E(r_a³ − r_i³))·[(1−2ν)r_i³ + (1+ν)r_a³/2] | ±3 % |
| Radialverschiebung innen, Diagonale (u_x = u/√3) | [11.547005383792516, 11.547005383792516, 11.547005383792516] | 0.0043989 mm | u_x = u(r_i)/√3 | ±3 % |

*Referenz:* Lamé-Lösung der dickwandigen Hohlkugel (z.B. Timoshenko/Goodier, Theory of Elasticity, §141).

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. zur rotationssymmetrischen Spannungsverteilung in der Kugel (dickwandige Hohlkugel unter Innendruck)
- [4] Roark's Formulas for Stress and Strain, Kap. 13 (dickwandige Kugelbehälter)

## H9_Balken_Gelenk – Balken eingespannt und am anderen Ende mit Gelenk (Drehung frei) – Gleichstreckenlast

**Geometrie:** Quader 200 × 10 × 10 mm, x = 0…200; links fest, rechts Gelenk am Schwerpunkt (200, 5, 5); 1 MPa auf die Oberseite (q = 10 N/mm)  
**Datei:** `cases/H9_Balken_Gelenk.stp`, Projekt `cases/H9_Balken_Gelenk.json`  
**Voxel-Auflösung (längste Kante):** 400

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche x = 0 fest | – |
| Gelenk Punkt (Translation gesperrt, Drehung frei) | Stirnfläche x = 200: Gelenk am Punkt (200, 5, 5) | – |
| Druck (MPa) | Oberseite (1 MPa → q = 10 N/mm) | 1.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z bei x = 40 (Schwerachse) | [40.0, 5.0, 5.0] | -0.1643 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 (Euler-Bernoulli: q x² (L − x)(3L − 2x)/(48EI)) | ±5 % |
| Durchbiegung u_z bei x = 84.3 (Schwerachse) | [84.3, 5.0, 5.0] | -0.43094 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 (Euler-Bernoulli: q x² (L − x)(3L − 2x)/(48EI)) | ±5 % |
| Durchbiegung u_z bei x = 120 (Schwerachse) | [120.0, 5.0, 5.0] | -0.50209 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 (Euler-Bernoulli: q x² (L − x)(3L − 2x)/(48EI)) | ±5 % |
| Durchbiegung u_z bei x = 160 (Schwerachse) | [160.0, 5.0, 5.0] | -0.3468 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 (Euler-Bernoulli: q x² (L − x)(3L − 2x)/(48EI)) | ±5 % |
| Gelenkkraft F_z (Auflagerkraft) | Lager 1 in Richtung [0, 0, 1] | 750.49 N | F = 3 q L / 8 · (κGAL² + 4EI)/(κGAL² + 3EI) | ±5 % |
| Einspannkraft F_z | Lager 0 in Richtung [0, 0, 1] | 1249.5 N | F = q L − R | ±5 % |
| Einspannmoment M_y | Lager 0 in Richtung [0, 1, 0] | -49903 Nmm | M = q L²/2 − R L (≈ q L² / 8; Reaktion auf den Balken, um den Flächenschwerpunkt) | ±5 % |
| Biegemoment am Gelenk = 0 (M_y, bezogen auf das Einspannmoment q L²/8) | Lager 1 in Richtung [0, 1, 0] | 0 Nmm | M(L) = 0 | ±1 % |
| Biegespannung σxx unten bei x = 60 | [60.0, 5.0, 0.0] | 42.409 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |
| Biegespannung σxx unten bei x = 120 | [120.0, 5.0, 0.0] | 168.23 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |
| Biegespannung σxx unten bei x = 180 | [180.0, 5.0, 0.0] | 78.058 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |

*Referenz:* Einseitig eingespannter, am anderen Ende gelenkig gelagerter Balken unter Gleichstreckenlast (Timoshenko-Balkentheorie mit Schubanteil, κ = 5/6; bei L/h = 20 +1,6 … +3,7 % gegenüber Euler-Bernoulli); Einspanneffekte (Querdehnung) bleiben unter 3 %. Das Gelenk koppelt die Endfläche starr an den Schwerpunkt (Translation gesperrt, Drehung frei) und überträgt kein Moment.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, statisch unbestimmte Systeme)

## RP1_Kragbalken_Fernpunkt_eingespannt – Kragbalken eingespannt über einen Fernpunkt außerhalb des Bauteils (alle sechs Richtungen gesperrt)

**Geometrie:** Quader 200 × 20 × 20 mm, x = 0…200; Stirnfläche x = 0 starr an den Fernpunkt (−50, 0, 0), alle sechs Richtungen gesperrt; Stirnfläche x = 200 F = (0, 0, −1000) N  
**Datei:** `cases/RP1_Kragbalken_Fernpunkt_eingespannt.stp`, Projekt `cases/RP1_Kragbalken_Fernpunkt_eingespannt.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fernpunkt (Verschiebung/Drehung je Richtung wählbar) | Stirnfläche x = 0: Fernpunkt (−50, 0, 0), alles gesperrt | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche x = 200, F = (0, 0, −1000) N | [0.0, 0.0, -1000.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z am Ende | [200, 0, 0] | -0.95981 mm | w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko) | ±3 % |
| Biegespannung σxx oben bei L/2 | [100, 0, 10] | 75 MPa | σ = M·c/I, M = F·L/2 | ±5 % |
| Biegespannung σxx unten bei L/2 | [100, 0, -10] | -75 MPa | σ = −M·c/I | ±5 % |
| Lagerkraft F_z am Fernpunkt | Lager 0 in Richtung [0, 0, 1] | 1000 N | F = 1000 N (Gleichgewicht) | ±5 % |
| Lagermoment M_y um den Fernpunkt (−50, 0, 0) | Lager 0 in Richtung [0, 1, 0] | -2.5e+05 Nmm | M = −F · (L + 50 mm) (Reaktion auf den Balken, Hebelarm bis zum Fernpunkt) | ±5 % |

*Referenz:* Timoshenko-Balkentheorie wie T02. Alle sechs Richtungen des Fernpunkts gesperrt halten die starre Stirnfläche vollständig fest (wie „Fest“); das Lagermoment bezieht sich auf den Fernpunkt außerhalb des Bauteils.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)
- [5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)

## RP2_Balken_Fernpunkt_Gelenkachse – Balken eingespannt, am anderen Ende Fernpunkt mit nur der Drehung um y frei (Gelenk um eine Achse) – Gleichstreckenlast

**Geometrie:** Quader 200 × 10 × 10 mm, x = 0…200; links fest, rechts Fernpunkt (200, 5, 5): u_x, u_y, u_z, Drehung x, z gesperrt, Drehung y frei; 1 MPa auf die Oberseite (q = 10 N/mm)  
**Datei:** `cases/RP2_Balken_Fernpunkt_Gelenkachse.stp`, Projekt `cases/RP2_Balken_Fernpunkt_Gelenkachse.json`  
**Voxel-Auflösung (längste Kante):** 400

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche x = 0 fest | – |
| Fernpunkt (Verschiebung/Drehung je Richtung wählbar) | Stirnfläche x = 200: Fernpunkt (200, 5, 5), nur Drehung um y frei | – |
| Druck (MPa) | Oberseite (1 MPa → q = 10 N/mm) | 1.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z bei x = 40 (Schwerachse) | [40.0, 5.0, 5.0] | -0.1643 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 | ±5 % |
| Durchbiegung u_z bei x = 84.3 (Schwerachse) | [84.3, 5.0, 5.0] | -0.43094 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 | ±5 % |
| Durchbiegung u_z bei x = 120 (Schwerachse) | [120.0, 5.0, 5.0] | -0.50209 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 | ±5 % |
| Durchbiegung u_z bei x = 160 (Schwerachse) | [160.0, 5.0, 5.0] | -0.3468 mm | Timoshenko (κ = 5/6): w = w_Biegung + w_Schub, Gelenkkraft R aus w(L) = 0 | ±5 % |
| Lagerkraft F_z am Fernpunkt | Lager 1 in Richtung [0, 0, 1] | 750.49 N | F = 3 q L / 8 · (κGAL² + 4EI)/(κGAL² + 3EI) | ±5 % |
| Einspannkraft F_z | Lager 0 in Richtung [0, 0, 1] | 1249.5 N | F = q L − R | ±5 % |
| Einspannmoment M_y | Lager 0 in Richtung [0, 1, 0] | -49903 Nmm | M = q L²/2 − R L (Reaktion auf den Balken, um den Flächenschwerpunkt) | ±5 % |
| Moment M_y am Fernpunkt = 0 (freie Drehung, bezogen auf q L²/8) | Lager 1 in Richtung [0, 1, 0] | 0 Nmm | M(L) = 0 | ±1 % |
| Biegespannung σxx unten bei x = 60 | [60.0, 5.0, 0.0] | 42.409 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |
| Biegespannung σxx unten bei x = 120 | [120.0, 5.0, 0.0] | 168.23 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |
| Biegespannung σxx unten bei x = 180 | [180.0, 5.0, 0.0] | 78.058 MPa | σ = M(x)·c/I, M(x) = R·(L − x) − q (L − x)²/2 | ±5 % |

*Referenz:* Wie H9 (einseitig eingespannter, am anderen Ende gelenkig gelagerter Balken, Timoshenko mit Schubanteil κ = 5/6). Der Fernpunkt mit nur „Drehung um y“ frei ist ein Gelenk um die y-Achse durch (200, 5, 5).

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, statisch unbestimmte Systeme)

## RP3_Kragbalken_Fernpunkt_Absenkung – Kragbalken, am freien Ende Fernpunkt mit vorgegebener Absenkung u_z = −1 mm (übrige Richtungen frei)

**Geometrie:** Quader 200 × 20 × 20 mm, x = 0…200; x = 0 fest; Stirnfläche x = 200 starr an den Fernpunkt (200, 0, 0): u_z = −1 mm vorgegeben, u_x, u_y und alle Drehungen frei  
**Datei:** `cases/RP3_Kragbalken_Fernpunkt_Absenkung.stp`, Projekt `cases/RP3_Kragbalken_Fernpunkt_Absenkung.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche x = 0 fest | – |
| Fernpunkt (Verschiebung/Drehung je Richtung wählbar) | Stirnfläche x = 200: Fernpunkt (200, 0, 0), u_z = −1 mm, Rest frei | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Absenkung u_z am Ende (vorgegeben) | [200, 0, 0] | -1 mm | u_z = w0 = −1 mm | ±3 % |
| Lagerkraft F_z am Fernpunkt | Lager 1 in Richtung [0, 0, 1] | -1041.9 N | F = w0 / (L³/(3EI) + L/(κ·G·A)), κ = 5/6 (Timoshenko) | ±5 % |
| Einspannkraft F_z | Lager 0 in Richtung [0, 0, 1] | 1041.9 N | Gleichgewicht: −F am Fernpunkt | ±5 % |
| Moment M_y am Fernpunkt = 0 (Drehung frei, bezogen auf F·L) | Lager 1 in Richtung [0, 1, 0] | 0 Nmm | M(L) = 0 | ±1 % |
| Biegespannung σxx oben bei L/2 | [100, 0, 10] | 78.141 MPa | σ = M·c/I, M = F·L/2 | ±5 % |
| Biegespannung σxx unten bei L/2 | [100, 0, -10] | -78.141 MPa | σ = −M·c/I | ±5 % |

*Referenz:* Timoshenko-Kragträger mit Einzellast am Ende (wie T02), hier weggesteuert: die Absenkung w0 am Fernpunkt ist vorgegeben, Längsverschiebung und Drehungen sind frei (kein Moment, keine Längskraft am Ende).

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)
- [4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Kragträger mit Einzellast)

## RP4_Kragbalken_Fernpunkt_nachgiebig – Kragbalken eingespannt über einen Fernpunkt außerhalb, Anbindung nachgiebig (Fläche verformt sich)

**Geometrie:** Quader 200 × 20 × 20 mm, x = 0…200; Stirnfläche x = 0 nachgiebig an den Fernpunkt (−50, 0, 0), alle sechs Richtungen gesperrt; Stirnfläche x = 200 F = (0, 0, −1000) N  
**Datei:** `cases/RP4_Kragbalken_Fernpunkt_nachgiebig.stp`, Projekt `cases/RP4_Kragbalken_Fernpunkt_nachgiebig.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fernpunkt (Verschiebung/Drehung je Richtung wählbar) | Stirnfläche x = 0: Fernpunkt (−50, 0, 0) nachgiebig, alles gesperrt | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche x = 200, F = (0, 0, −1000) N | [0.0, 0.0, -1000.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z am Ende | [200, 0, 0] | -0.95981 mm | w = F·L³/(3EI) + F·L/(κ·G·A), κ = 5/6 (Timoshenko) | ±3 % |
| Biegespannung σxx oben bei L/2 | [100, 0, 10] | 75 MPa | σ = M·c/I, M = F·L/2 | ±5 % |
| Biegespannung σxx unten bei L/2 | [100, 0, -10] | -75 MPa | σ = −M·c/I | ±5 % |
| Lagerkraft F_z am Fernpunkt | Lager 0 in Richtung [0, 0, 1] | 1000 N | F = 1000 N (Gleichgewicht) | ±5 % |
| Lagermoment M_y um den Fernpunkt (−50, 0, 0) | Lager 0 in Richtung [0, 1, 0] | -2.5e+05 Nmm | M = −F · (L + 50 mm) | ±5 % |

*Referenz:* Timoshenko-Balkentheorie wie T02/RP1. Nachgiebige Anbindung: die Kopplungskraft ist statisch gleichwertig wie eine Remote-Kraft über die Fläche verteilt, die Fläche wird nicht versteift; gehalten wird das Bauteil allein über die mittlere Bewegung der Fläche.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung, Biegelinie)
- [5] Timoshenko, Gere: Mechanics of Materials (Schubverformung, Timoshenko-Balken)

## K3_Kontakt_Bloecke_Druck – Kontakt reibungsfrei – zwei Würfel unter Druck

**Geometrie:** Baugruppe: Würfel A 20 × 20 × 20 mm (z = 0…20) und Würfel B darauf (z = 20…40), getrennte Bauteile  
**Datei:** `cases/K3_Kontakt_Bloecke_Druck.stp`, Projekt `cases/K3_Kontakt_Bloecke_Druck.json`  
**Voxel-Auflösung (längste Kante):** 80

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Reibungsfrei | Suchabstand 0.5 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | A: Unterseite z = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | A: Symmetrie x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | A: Symmetrie y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | B: Symmetrie x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | B: Symmetrie y = 0 | – |
| Kraft Vektor X,Y,Z (N) | B: Oberseite z = 40, F = 40 000 N | [0.0, 0.0, -40000.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kontakt-Normalkraft | [10, 10, 20] | 40000 N | Gleichgewicht: F | ±1 % |
| Kontaktdruck (Maximum) | [10, 10, 20] | 100 MPa | p = F / A (gleichmäßig) | ±5 % |
| σzz in A | [10, 10, 10] | -100 MPa | σ = −F/A | ±2 % |
| σzz in B | [10, 10, 30] | -100 MPa | σ = −F/A | ±2 % |
| Stauchung u_z oben | [10, 10, 40] | -0.019048 mm | Δl = σ·(l_A + l_B)/E | ±2 % |

*Referenz:* Exakt (einachsiger Druck, Querdehnung frei, reibungsfrei).

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 1
- [13] Wriggers: Computational Contact Mechanics, Kap. 2

## K4_Hertz_Zylinder – Hertzscher Linienkontakt – Zylinder auf Ebene

**Geometrie:** Baugruppe, Halbmodell (Symmetrie x = 0), ebener Verzerrungszustand (Dicke 2 mm, y-Flächen gleitend): Block 120 × 2 × 60 mm (z = −60…0) und Viertelzylinder R = 20 mm (Achse in y bei z = 20), der den Block in der Linie x = 0, z = 0 berührt  
**Datei:** `cases/K4_Hertz_Zylinder.stp`, Projekt `cases/K4_Hertz_Zylinder.json`  
**Voxel-Auflösung (längste Kante):** 900

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Reibungsfrei | Suchabstand 0.5 mm, Berührung bis 0.001 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Block: Unterseite z = −60 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Block: Symmetrie x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Block: y = 0 und y = 2 (ebener Verzerrungszustand) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Zylinder: Symmetrie x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Zylinder: y = 0 und y = 2 | – |
| Kraft Vektor X,Y,Z (N) | Zylinder: Schnittfläche z = 20 (Last F' / 2 · L) | [0.0, 0.0, -18124.573] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kontakt-Normalkraft | [0, 1, 0] | 18125 N | Gleichgewicht | ±1 % |
| Hertz-Pressung p₀ (Maximum) | [0, 1, 0] | 5769.2 MPa | p₀ = 2F'/(π b), b = √(4F'R/(π E*)), E* = E/(2(1−ν²)) | ±5 % |
| σzz unter der Mitte, Tiefe b | [0, 1, -2.0] | -4079.5 MPa | σz = −p₀ / √(1 + z²/b²) | ±5 % |
| σzz unter der Mitte, Tiefe 2b | [0, 1, -4.0] | -2580.1 MPa | σz = −p₀ / √(1 + z²/b²) | ±5 % |
| Von-Mises-Maximum unter der Oberfläche (Tiefe 0,70·b) | [0, 1, -1.408] | 3216.3 MPa | σv,max = 0,557·p₀ bei z = 0,704·b (ν = 0,3, ebener Verzerrungszustand; σx, σz nach McEwen, σy = ν(σx+σz)) | ±5 % |
| Von-Mises an der Oberfläche (Kontaktmitte) | [0, 1, -0.05] | 2307.7 MPa | σx = σz = −p₀, σy = −2ν·p₀ → σv = (1−2ν)·p₀ = 0,40·p₀ (kleiner als das Maximum darunter) | ±5 % |

*Referenz:* Hertz (Linienkontakt, gleiche Werkstoffe): b = 2 mm, p₀ = 5769 MPa bei F' = 18125 N/mm. Halbraum-Annahme: Block 30·b tief (120 × 60 mm), Zylinderradius 10·b. Halbmodell + ebener Verzerrungszustand über reibungsfreie Lager. **Von-Mises ist im Kontakt NICHT am größten**: an der Kontaktmitte herrscht fast allseitiger Druck (σx = σz = −p₀, σy = −0,6 p₀ → σv = 0,40 p₀); das Maximum 0,56 p₀ liegt in 0,70·b Tiefe in beiden Körpern (Ursache der Grübchenbildung). Blocktiefe: bis v5.1.0 war der Block nur 10·b tief (40 × 20 mm) und das Maximum lag ~10 % zu hoch – Ursache ist der endliche Block, nicht das Netz (Doku 33 Paket G2 und PK3: Block 80 × 40 / 120 × 60 mm +5,2 / +3,6 % im Voxelmodell, Präzise +5,7 / +4,7 %); seit PK3 (Entscheid) 120 × 60 mm bei gleicher Voxelkante, Sollwert und Toleranz unverändert. Toleranz ab v3.7.1 einheitlich ±5 % (Vorgabe Nutzer; bis v3.7.0 ±15 %).

*Literatur:*

- [14] K. L. Johnson: Contact Mechanics, Cambridge University Press 1985, Kap. 4 (Zylinderkontakt)
- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 13 (Hertz)
- [4] Roark's Formulas for Stress and Strain, Kap. 14 (Bearing and Contact Stress)

## K5_Reibung_Gleiten – Kontakt mit Reibung – Gleiten (Coulomb)

**Geometrie:** Baugruppe: Würfel A 10 × 10 × 10 mm (z = 0…10), Würfel B darauf (z = 10…20)  
**Datei:** `cases/K5_Reibung_Gleiten.stp`, Projekt `cases/K5_Reibung_Gleiten.json`  
**Voxel-Auflösung (längste Kante):** 40

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.5 mm, μ = 0.2 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | A: Unterseite z = 0 (fest) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | B: y = 0 (gleitend) | – |
| Kraft Vektor X,Y,Z (N) | B: Oberseite z = 20, Normalkraft 10 000 N | [0.0, 0.0, -10000.0] N |
| Verschiebung Normal (mm) | B: Seitenfläche x = 10, 0,05 mm nach außen (B gleitet) | -0.05 mm |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kontakt-Normalkraft | [5, 5, 10] | 10000 N | Gleichgewicht | ±1 % |
| Reibkraft beim Gleiten | [5, 5, 10] | 2000 N | F_R = μ·F_N, μ = 0,2 | ±2 % |

*Referenz:* Coulomb-Reibung, ganze Fläche gleitet.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)
- [13] Wriggers: Computational Contact Mechanics, Kap. 5

## K6_Reibung_Haften – Kontakt mit Reibung – Haften (Querkraft unter der Haftgrenze)

**Geometrie:** Baugruppe: Würfel A 10 × 10 × 10 mm (z = 0…10), Würfel B darauf (z = 10…20)  
**Datei:** `cases/K6_Reibung_Haften.stp`, Projekt `cases/K6_Reibung_Haften.json`  
**Voxel-Auflösung (längste Kante):** 40

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.5 mm, μ = 0.6 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | A: Unterseite z = 0 (fest) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | B: y = 0 (gleitend) | – |
| Kraft Vektor X,Y,Z (N) | B: Oberseite z = 20, Normalkraft 10 000 N | [0.0, 0.0, -10000.0] N |
| Kraft Vektor X,Y,Z (N) | B: Seitenfläche x = 0, Querkraft 2 000 N | [2000.0, 0.0, 0.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kontakt-Normalkraft | [5, 5, 10] | 10000 N | Gleichgewicht | ±1 % |
| Reibkraft (Haften) | [5, 5, 10] | 2000 N | Gleichgewicht: F_R = Querkraft < μ·F_N = 6 000 N | ±3 % |

*Referenz:* Gleichgewicht; Haftgrenze μ·F_N = 6 000 N wird nicht erreicht. Am Rand gleitet ein Teil der Fläche (Schubspannungsspitze, Teilgleiten nach Cattaneo/Mindlin).

*Literatur:*

- [14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten)

## H1_Rohr_schraeg_Innendruck – Härtefall: dickwandiges Rohr schräg im Raum (keine Fläche auf Gitterebenen), Innendruck

**Geometrie:** Rohr r_i = 20, r_a = 40 mm, Länge 160 mm, Achse um (17°, 23°, 0°) gedreht  
**Datei:** `cases/H1_Rohr_schraeg_Innendruck.stp`, Projekt `cases/H1_Rohr_schraeg_Innendruck.json`  
**Voxel-Auflösung (längste Kante):** 160

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche lokal z = 0 fest | – |
| Druck (MPa) | Innenfläche (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises innen (Rohrmitte, Umfang): Mittel über 72 Punkte | 72 Punkte (Mittel) | 233.33 MPa | Lamé, offenes Rohr: √(σθ² + σr² − σθσr), σθ = p(r_a²+r_i²)/(r_a²−r_i²), σr = −p | ±5 % |
| Von-Mises innen (Rohrmitte, Umfang): größte Abweichung | 72 Punkte (größte Abweichung) | 233.33 MPa | Lamé, offenes Rohr: √(σθ² + σr² − σθσr), σθ = p(r_a²+r_i²)/(r_a²−r_i²), σr = −p | ±5 % |
| Von-Mises außen (Rohrmitte, Umfang): Mittel über 72 Punkte | 72 Punkte (Mittel) | 66.667 MPa | Lamé, offenes Rohr: σθ(r_a) = 2p·r_i²/(r_a²−r_i²) | ±5 % |
| Von-Mises außen (Rohrmitte, Umfang): größte Abweichung | 72 Punkte (größte Abweichung) | 66.667 MPa | Lamé, offenes Rohr: σθ(r_a) = 2p·r_i²/(r_a²−r_i²) | ±5 % |

*Referenz:* Lamé-Gleichungen, offenes Rohr (σz = 0) – in Rohrmitte, zwei Durchmesser von der Einspannung.

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4

## H2_Hohlkugel_schraeg_Innendruck – Härtefall: Hohlkugel-Achtel schräg im Raum (Symmetrieebenen schräg zum Gitter), Innendruck

**Geometrie:** Achtel einer Hohlkugel r_i = 20, r_a = 40 mm, um (11°, 29°, 7°) gedreht  
**Datei:** `cases/H2_Hohlkugel_schraeg_Innendruck.stp`, Projekt `cases/H2_Hohlkugel_schraeg_Innendruck.json`  
**Voxel-Auflösung (längste Kante):** 160

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche lokal x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche lokal y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche lokal z = 0 | – |
| Druck (MPa) | Innenfläche (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises innen (Kugelfläche): Mittel über 120 Punkte | 120 Punkte (Mittel) | 171.43 MPa | Lamé Kugel: σt = p(r_a³+2r_i³)/(2(r_a³−r_i³)), σr = −p, σv = σt − σr | ±5 % |
| Von-Mises innen (Kugelfläche): größte Abweichung | 120 Punkte (größte Abweichung) | 171.43 MPa | Lamé Kugel: σt = p(r_a³+2r_i³)/(2(r_a³−r_i³)), σr = −p, σv = σt − σr | ±5 % |
| Von-Mises außen (Kugelfläche): Mittel über 120 Punkte | 120 Punkte (Mittel) | 21.429 MPa | Lamé Kugel: σv(r_a) = 1,5·p·r_i³/(r_a³−r_i³) | ±5 % |
| Von-Mises außen (Kugelfläche): größte Abweichung | 120 Punkte (größte Abweichung) | 21.429 MPa | Lamé Kugel: σv(r_a) = 1,5·p·r_i³/(r_a³−r_i³) | ±5 % |

*Referenz:* Lamé, dickwandige Kugel unter Innendruck; Punkte mit Abstand zu den Symmetrieebenen.

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4

## H3_Lochplatte_kleines_Loch – Härtefall: Lochplatte mit kleinem Loch (Kerbradius nur 4 Voxel)

**Geometrie:** Viertel der Platte 100 × 100 × 1 mm mit Bohrung Ø 1 mm (Mitte im Ursprung)  
**Datei:** `cases/H3_Lochplatte_kleines_Loch.stp`, Projekt `cases/H3_Lochplatte_kleines_Loch.json`  
**Voxel-Auflösung (längste Kante):** 400

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche x = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche y = 0 (Symmetrie) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Unterseite z = 0 | – |
| Kraft Normal (N) | Stirnfläche x = 50: −500 N (σ0 = 10 MPa Zug) | -500.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Kerbspannung σxx am Lochscheitel | [0, 0.5, 0.5] | 30.903 MPa | Heywood 2D: Kt,net = 2 + (1 − d/W)³, σmax = Kt,net·σ0/(1 − d/W), × 1,03 (3D in Plattenmitte, t/r = 2) | ±5 % |

*Referenz:* Heywood bzw. Peterson, d/W = 0,01 → Kt ≈ 3,0. Kerbradius 0,5 mm bei Voxelkante 0,125 mm (4 Voxel).

*Literatur:*

- Peterson's Stress Concentration Factors, Chart 4.1

## H4_Rohr_Aussen_Eingespannt_schraeg – Härtefall: Rohr-Viertel, Außenfläche fest eingespannt, schräg im Raum (Spannung an der Lagerung)

**Geometrie:** wie T09 (r_i = 20, r_a = 40, Länge 10), um (13°, 0°, 31°) gedreht  
**Datei:** `cases/H4_Rohr_Aussen_Eingespannt_schraeg.stp`, Projekt `cases/H4_Rohr_Aussen_Eingespannt_schraeg.json`  
**Voxel-Auflösung (längste Kante):** 120

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche lokal x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Schnittfläche lokal y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche lokal z = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche lokal z = 10 | – |
| Fest (XYZ gesperrt) | Außenfläche fest | – |
| Druck (MPa) | Innenfläche (100 MPa) | 100.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises innen (Umfang 10°–80°): Mittel über 36 Punkte | 36 Punkte (Mittel) | 107.69 MPa | Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ) | ±5 % |
| Von-Mises innen (Umfang 10°–80°): größte Abweichung | 36 Punkte (größte Abweichung) | 107.69 MPa | Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ) | ±5 % |
| Von-Mises an der Einspannung (Umfang 10°–80°): Mittel über 36 Punkte | 36 Punkte (Mittel) | 30.769 MPa | Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ) | ±5 % |
| Von-Mises an der Einspannung (Umfang 10°–80°): größte Abweichung | 36 Punkte (größte Abweichung) | 30.769 MPa | Lamé, ebener Verzerrungszustand, u(r_a) = 0 (wie T09), σz = ν(σr + σθ) | ±5 % |

*Referenz:* Wie T09; prüft die Spannung direkt an einer festen Lagerung auf einer schrägen, gekrümmten Fläche.

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4

## H5_Duennwandrohr_Innendruck – Härtefall: dünnwandiges Rohr (Wand 2 mm = 3 Voxel), Innendruck

**Geometrie:** Rohr r_i = 50, r_a = 52 mm, Länge 200 mm (z = 0…200), einseitig eingespannt  
**Datei:** `cases/H5_Duennwandrohr_Innendruck.stp`, Projekt `cases/H5_Duennwandrohr_Innendruck.json`  
**Voxel-Auflösung (längste Kante):** 300

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche z = 0 fest | – |
| Druck (MPa) | Innenfläche (10 MPa) | 10.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises innen (Rohrmitte, Umfang): Mittel über 72 Punkte | 72 Punkte (Mittel) | 260.24 MPa | Lamé, offenes Rohr | ±5 % |
| Von-Mises innen (Rohrmitte, Umfang): größte Abweichung | 72 Punkte (größte Abweichung) | 260.24 MPa | Lamé, offenes Rohr | ±5 % |
| Von-Mises außen (Rohrmitte, Umfang): Mittel über 72 Punkte | 72 Punkte (Mittel) | 245.1 MPa | Lamé, offenes Rohr | ±5 % |
| Von-Mises außen (Rohrmitte, Umfang): größte Abweichung | 72 Punkte (größte Abweichung) | 245.1 MPa | Lamé, offenes Rohr | ±5 % |

*Referenz:* Lamé (dickwandige Formel, gilt auch für dünne Wand), offenes Rohr; Wand 2 mm bei Voxelkante 0,67 mm.

*Literatur:*

- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 4
- [3] Dubbel, Festigkeitslehre (Kesselformel)

## H6_Kragbalken_schraeg – Härtefall: Kragbalken schräg im Raum (ebene Einspannung nicht parallel zum Gitter)

**Geometrie:** wie T02 (200 × 20 × 20 mm), um (17°, 23°, 11°) gedreht  
**Datei:** `cases/H6_Kragbalken_schraeg.stp`, Projekt `cases/H6_Kragbalken_schraeg.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche lokal x = 0 | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche lokal x = 200, F = 1000 N lokal −z | [-390.731128, 269.129573, -880.283169] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises Oberseite bei x = 0,1 L (eine Balkenhöhe vor der Einspannung): Mittel über 9 Punkte | 9 Punkte (Mittel) | 135 MPa | σ = M·c/I, M = F·(L − x); an der Oberfläche τ = 0 | ±5 % |
| Von-Mises Oberseite bei x = 0,1 L (eine Balkenhöhe vor der Einspannung): größte Abweichung | 9 Punkte (größte Abweichung) | 135 MPa | σ = M·c/I, M = F·(L − x); an der Oberfläche τ = 0 | ±5 % |
| Von-Mises Oberseite bei L/2: Mittel über 9 Punkte | 9 Punkte (Mittel) | 75 MPa | σ = M·c/I | ±5 % |
| Von-Mises Oberseite bei L/2: größte Abweichung | 9 Punkte (größte Abweichung) | 75 MPa | σ = M·c/I | ±5 % |

*Referenz:* Balkentheorie wie T02; prüft das Hybrid-Lager an einer ebenen, schrägen Einspannung. Direkt an der Einspannkante singulär (nicht gemessen).

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung)

## H7_Block_Bettung – Block auf elastischer Bettung – Druck oben (Lagerart „Elastisch gebettet“)

**Geometrie:** Quader 40 × 40 × 20 mm, z = 0…20, Unterseite gebettet c = 100 N/mm³  
**Datei:** `cases/H7_Block_Bettung.stp`, Projekt `cases/H7_Block_Bettung.json`  
**Voxel-Auflösung (längste Kante):** 80

| Randbedingung | Fläche | Wert |
|---|---|---|
| Elastisch gebettet (Bettung N/mm³) | Unterseite z = 0, c = 100 N/mm³ | – |
| Druck (MPa) | Oberseite (10 MPa) | 10.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Setzung + Stauchung u_z oben (Mitte) | [0, 0, 20.0] | -0.10095 mm | u = p/c + p·t/E (Winkler-Bettung + einachsige Stauchung) | ±3 % |
| σzz in der Mitte | [0, 0, 10.0] | -10 MPa | σ = −p | ±3 % |

*Referenz:* Winkler-Bettung: Pressung = c·u; seitliche Federkräfte aus der Querdehnung < 0,5 % von p.

*Literatur:*

- [4] Young, Budynas, Sadegh: Roark's Formulas for Stress and Strain, Kap. 8 (Balken auf elastischer Bettung)

## H8_Wuerfel_Gleitlager_schraeg – Härtefall: Würfel schräg im Raum auf drei Gleitflächen (schräges Gleitlager)

**Geometrie:** Würfel 20 mm, lokal 0…20, um (17°, 23°, 11°) gedreht  
**Datei:** `cases/H8_Wuerfel_Gleitlager_schraeg.stp`, Projekt `cases/H8_Wuerfel_Gleitlager_schraeg.json`  
**Voxel-Auflösung (längste Kante):** 60

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Unterseite lokal z = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seite lokal x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seite lokal y = 0 | – |
| Druck (MPa) | Oberseite lokal z = 20 (10 MPa) | 10.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises auf der schrägen Gleitfläche (Unterseite): Mittel über 9 Punkte | 9 Punkte (Mittel) | 10 MPa | einachsiger Druck: σ_vM = p | ±5 % |
| Von-Mises auf der schrägen Gleitfläche (Unterseite): größte Abweichung | 9 Punkte (größte Abweichung) | 10 MPa | einachsiger Druck: σ_vM = p | ±5 % |
| Von-Mises im Inneren (Mitte): Mittel über 3 Punkte | 3 Punkte (Mittel) | 10 MPa | σ_vM = p | ±5 % |
| Von-Mises im Inneren (Mitte): größte Abweichung | 3 Punkte (größte Abweichung) | 10 MPa | σ_vM = p | ±5 % |

*Referenz:* Einachsiger Druck: drei reibungsfreie Gleitflächen lassen die Querdehnung frei, Spannung überall σ = −p in lokal z.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 1 (Zug und Druck)

## H6A_Kragbalken_schraeg_ausgerichtet – Härtefall: Kragbalken schräg im Raum, Gitter automatisch ausgerichtet (wie H6)

**Geometrie:** wie T02 (200 × 20 × 20 mm), um (17°, 23°, 11°) gedreht  
**Datei:** `cases/H6A_Kragbalken_schraeg_ausgerichtet.stp`, Projekt `cases/H6A_Kragbalken_schraeg_ausgerichtet.json`  
**Voxel-Auflösung (längste Kante):** 200

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Stirnfläche lokal x = 0 | – |
| Kraft Vektor X,Y,Z (N) | Stirnfläche lokal x = 200, F = 1000 N lokal −z | [-390.731128, 269.129573, -880.283169] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises Oberseite bei x = 0,1 L (eine Balkenhöhe vor der Einspannung): Mittel über 9 Punkte | 9 Punkte (Mittel) | 135 MPa | σ = M·c/I, M = F·(L − x); an der Oberfläche τ = 0 | ±5 % |
| Von-Mises Oberseite bei x = 0,1 L (eine Balkenhöhe vor der Einspannung): größte Abweichung | 9 Punkte (größte Abweichung) | 135 MPa | σ = M·c/I, M = F·(L − x); an der Oberfläche τ = 0 | ±5 % |
| Von-Mises Oberseite bei L/2: Mittel über 9 Punkte | 9 Punkte (Mittel) | 75 MPa | σ = M·c/I | ±5 % |
| Von-Mises Oberseite bei L/2: größte Abweichung | 9 Punkte (größte Abweichung) | 75 MPa | σ = M·c/I | ±5 % |
| Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei x = 0,1 L: Mittel über 9 Punkte | 9 Punkte (Mittel) | 135 MPa | σ = M·c/I, M = F·(L − x); Tensor-Projektion n·σ·n mit n = R_H6·e_x | ±5 % |
| Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei x = 0,1 L: größte Abweichung | 9 Punkte (größte Abweichung) | 135 MPa | σ = M·c/I, M = F·(L − x); Tensor-Projektion n·σ·n mit n = R_H6·e_x | ±5 % |
| Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei L/2: Mittel über 9 Punkte | 9 Punkte (Mittel) | 75 MPa | σ = M·c/I; Tensor-Projektion n·σ·n | ±5 % |
| Biegespannung n·σ·n entlang der gedrehten Balkenachse (Modellsystem) bei L/2: größte Abweichung | 9 Punkte (größte Abweichung) | 75 MPa | σ = M·c/I; Tensor-Projektion n·σ·n | ±5 % |

*Referenz:* Wie H6 (Balkentheorie wie T02), aber das Gitter wird beim Import ans Bauteil ausgerichtet (grid_frame "auto"): die Einspannung liegt gitterparallel, Ein- und Ausgaben bleiben im CAD-System. Die Komponenten-Messgröße prüft die Rückdrehung des Spannungstensors ins Modellsystem.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 4 (Balkenbiegung)

## H8A_Wuerfel_Gleitlager_schraeg_ausgerichtet – Härtefall: Würfel schräg im Raum auf drei Gleitflächen, Gitter automatisch ausgerichtet (wie H8)

**Geometrie:** Würfel 20 mm, lokal 0…20, um (17°, 23°, 11°) gedreht  
**Datei:** `cases/H8A_Wuerfel_Gleitlager_schraeg_ausgerichtet.stp`, Projekt `cases/H8A_Wuerfel_Gleitlager_schraeg_ausgerichtet.json`  
**Voxel-Auflösung (längste Kante):** 60

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Unterseite lokal z = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seite lokal x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seite lokal y = 0 | – |
| Druck (MPa) | Oberseite lokal z = 20 (10 MPa) | 10.0 MPa |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Von-Mises auf der schrägen Gleitfläche (Unterseite): Mittel über 9 Punkte | 9 Punkte (Mittel) | 10 MPa | einachsiger Druck: σ_vM = p | ±5 % |
| Von-Mises auf der schrägen Gleitfläche (Unterseite): größte Abweichung | 9 Punkte (größte Abweichung) | 10 MPa | einachsiger Druck: σ_vM = p | ±5 % |
| Von-Mises im Inneren (Mitte): Mittel über 3 Punkte | 3 Punkte (Mittel) | 10 MPa | σ_vM = p | ±5 % |
| Von-Mises im Inneren (Mitte): größte Abweichung | 3 Punkte (größte Abweichung) | 10 MPa | σ_vM = p | ±5 % |
| Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Unterseite: Mittel über 9 Punkte | 9 Punkte (Mittel) | -10 MPa | einachsiger Druck: n·σ·n = −p mit n = R_H6·e_z | ±5 % |
| Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Unterseite: größte Abweichung | 9 Punkte (größte Abweichung) | -10 MPa | einachsiger Druck: n·σ·n = −p mit n = R_H6·e_z | ±5 % |
| Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Inneres: Mittel über 3 Punkte | 3 Punkte (Mittel) | -10 MPa | n·σ·n = −p | ±5 % |
| Normalspannung n·σ·n entlang der gedrehten Druckrichtung (Modellsystem), Inneres: größte Abweichung | 3 Punkte (größte Abweichung) | -10 MPa | n·σ·n = −p | ±5 % |

*Referenz:* Wie H8 (einachsiger Druck, drei Gleitflächen), aber mit automatisch ausgerichtetem Gitter (grid_frame "auto"): die Würfelflächen liegen gitterparallel. Die Komponenten-Messgröße prüft σ entlang der gedrehten Druckrichtung im Modellsystem.

*Literatur:*

- [1] Gross et al.: Technische Mechanik 2, Kap. 1 (Zug und Druck)

## W1_Waermedehnung_Wuerfel_frei – Wärmedehnung – freier Würfel (ΔT 100 K): Dehnung ohne Spannung

**Geometrie:** Würfel 20 × 20 × 20 mm, drei Gleitflächen an x = 0, y = 0, z = 0 (statisch bestimmt), ΔT = 100 K im ganzen Bauteil  
**Datei:** `cases/W1_Waermedehnung_Wuerfel_frei.stp`, Projekt `cases/W1_Waermedehnung_Wuerfel_frei.json`  
**Voxel-Auflösung (längste Kante):** 40

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Fläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Fläche y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Fläche z = 0 | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| u_x an der freien Fläche x = 20 | [20, 10, 10] | 0.024 mm | u = α·ΔT·x = 1,2·10⁻³ · 20 mm | ±1 % |
| u_z an der freien Fläche z = 20 | [10, 10, 20] | 0.024 mm | u = α·ΔT·z | ±1 % |
| Von-Mises in der Mitte (Sollwert 0, bezogen auf E·α·ΔT) | [10, 10, 10] | 0 MPa | freie Dehnung: σ = 0 (Bezug E·α·ΔT = 252 MPa) | ±0 % |

*Referenz:* Freie Wärmedehnung eines statisch bestimmt gelagerten Körpers: ε = α·ΔT, σ = 0 (Anfangsdehnungs-Methode, σ = C(ε − ε0)).

*Literatur:*

- [5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)
- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 14 (Thermal Stress; Lamé-Lösung des dickwandigen Rohrs)

## W2_Waermedehnung_Stab_gesperrt – Wärmedehnung – beidseitig gesperrter Stab (ΔT 100 K): σ = −E·α·ΔT

**Geometrie:** Quader 100 × 10 × 10 mm, beide Stirnflächen (x = 0 und x = 100) gleitend gesperrt, Seitenflächen y = 0 und z = 0 gleitend (Querdehnung frei), ΔT = 100 K  
**Datei:** `cases/W2_Waermedehnung_Stab_gesperrt.stp`, Projekt `cases/W2_Waermedehnung_Stab_gesperrt.json`  
**Voxel-Auflösung (längste Kante):** 100

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche x = 100 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Seitenfläche z = 0 | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σxx in Stabmitte | [50, 5, 5] | -252 MPa | σ = −E·α·ΔT = −252 MPa (Druck) | ±2 % |
| σxx nahe der Stirnfläche | [10, 5, 5] | -252 MPa | σ = −E·α·ΔT | ±2 % |
| Querspannung σyy (Sollwert 0, bezogen auf E·α·ΔT) | [50, 5, 5] | 0 MPa | Querdehnung frei: σyy = 0 | ±0 % |

*Referenz:* Behinderte Längsdehnung: ε_x = 0 ⇒ σ_x = −E·α·ΔT (einachsig, Querdehnung frei).

*Literatur:*

- [5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)
- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 14 (Thermal Stress; Lamé-Lösung des dickwandigen Rohrs)

## W3_Waermedehnung_Bimetall – Wärmedehnung – Bimetallstreifen Stahl/Aluminium, einseitig eingespannt (ΔT 100 K)

**Geometrie:** Zwei verbundene Streifen 80 × 10 × 2 mm: unten Stahl (E 210 000, α 12·10⁻⁶), oben Aluminium (E 70 000, α 23·10⁻⁶, gleiches ν 0,3), Einspannung an x = 0, ΔT = 100 K in beiden  
**Datei:** `cases/W3_Waermedehnung_Bimetall.stp`, Projekt `cases/W3_Waermedehnung_Bimetall.json`  
**Voxel-Auflösung (längste Kante):** 160

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Einspannung x = 0, unterer Streifen | – |
| Fest (XYZ gesperrt) | Einspannung x = 0, oberer Streifen | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Durchbiegung u_z am freien Ende (Grenzfläche) | [80.0, 5, 2.0] | -1.2185 mm | u = −κ L²/2, κ nach Timoshenko (1925) = 3,8077·10⁻⁴ 1/mm (Biegung zur Seite des kleineren α) | ±5 % |

*Referenz:* Timoshenko (1925): κ = 6 (α2−α1) ΔT (1+m)² / (h [3 (1+m)² + (1+m n)(m² + 1/(m n))]), m = t1/t2, n = E1/E2, h = t1+t2.

*Literatur:*

- [5] Timoshenko, Gere: Mechanics of Materials
- [6] Timoshenko, Goodier: Theory of Elasticity
- Timoshenko, S.: Analysis of Bi-Metal Thermostats. J. Opt. Soc. Am. 11 (1925), S. 233–255

## W4_Waermedehnung_Huelse_Bolzen – Wärmedehnung – erwärmter Bolzen in kalter Hülse (reibungsfreier Kontakt, Lamé)

**Geometrie:** Viertelmodell: Bolzen R 10 in Hülse R 10…20, Länge 10 mm, Symmetrieebenen x = 0, y = 0, Stirnflächen gleitend (ebener Verzerrungszustand), kein Übermaß, reibungsfreier Kontakt; nur der Bolzen um ΔT = 100 K erwärmt  
**Datei:** `cases/W4_Waermedehnung_Huelse_Bolzen.stp`, Projekt `cases/W4_Waermedehnung_Huelse_Bolzen.json`  
**Voxel-Auflösung (längste Kante):** 64

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Reibungsfrei | Suchabstand 0.2 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Symmetrieebene x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Symmetrieebene y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 0 (ebener Verzerrungszustand) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 10 (ebener Verzerrungszustand) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Symmetrieebene x = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Symmetrieebene y = 0 | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 0 (ebener Verzerrungszustand) | – |
| Gleitend/Symmetrie (nur Normal gesperrt) | Stirnfläche z = 10 (ebener Verzerrungszustand) | – |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| σ_r im Bolzen (= −Fugendruck) | [3, 3, 5.0] | -135 MPa | p = E·α·ΔT (c²−b²) / (2 (1−ν) c²) = 135 MPa; im Bolzen hydrostatisch in der Ebene: σ_r = σ_θ = −p | ±5 % |
| σ_z im Bolzen | [3, 3, 5.0] | -333 MPa | σ_z = ν (σ_r + σ_θ) − E·α·ΔT = −333 MPa (ebener Verzerrungszustand) | ±5 % |
| σθ in der Hülse innen (r = 10,5, 45°): Mittel über 3 Punkte | 3 Punkte (Mittel) | 208.27 MPa | Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²) | ±5 % |
| σθ in der Hülse innen (r = 10,5, 45°): größte Abweichung | 3 Punkte (größte Abweichung) | 208.27 MPa | Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²) | ±5 % |
| σθ in der Hülse außen (r = 19,5, 45°): Mittel über 3 Punkte | 3 Punkte (Mittel) | 92.337 MPa | Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²) | ±5 % |
| σθ in der Hülse außen (r = 19,5, 45°): größte Abweichung | 3 Punkte (größte Abweichung) | 92.337 MPa | Lamé: σθ(r) = p b²/(c²−b²) (1 + c²/r²) | ±5 % |

*Referenz:* Freie Radialdehnung des Bolzens im ebenen Verzerrungszustand (1+ν)·α·ΔT·b; Verträglichkeit an der Fuge (Lamé) → p = E·α·ΔT (c²−b²) / (2 (1−ν) c²).

*Literatur:*

- [5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)
- [6] Timoshenko, Goodier: Theory of Elasticity, Kap. 14 (Thermal Stress; Lamé-Lösung des dickwandigen Rohrs)

## LS1_Kraftverhaeltnis_Huelse – Lastschritte – Schraube in Hülse: erst Anziehen, dann Axiallast (Kraftverhältnis nach VDI 2230)

**Geometrie:** Schraube als ein Körper: Mutter Ø 24 × 8 (z = −8…0), Schaft Ø 8 × 40 (z = 0…40), Kopf Ø 24 × 8 (z = 40…48); Hülse Rohr Ø 20/10, z = 0…40 (Schaft frei, Spiel 1 mm); Kopf/Hülse und Mutter/Hülse verbunden. Mutter unten fest.  
**Datei:** `cases/LS1_Kraftverhaeltnis_Huelse.stp`, Projekt `cases/LS1_Kraftverhaeltnis_Huelse.json`  
**Voxel-Auflösung (längste Kante):** 112

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Mutter unten (z = −8) fest | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |
| Kraft Vektor X,Y,Z (N) | Kopf oben (z = 48), F_A = 5 000 N, ohne Schrittangabe = letzter Schritt (Standard) | [0.0, 0.0, 5000.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Schraubenkraft nach dem Anziehen (Schritt 1) | [0, 0, 20], Schritt 1 | 10000 N | kraftgesteuert: F_S = F_V | ±2 % |
| Hülsenkraft nach dem Anziehen (Schritt 1), σzz | 96 Punkte (Mittel), Schritt 1 | -42.441 MPa | Gleichgewicht: Hülse trägt −F_V | ±2 % |
| Schraubenkraft unter Betriebslast (Schritt 2) | [0, 0, 20], Schritt 2 | 10879 N | F_S = F_V + Φ·F_A, Φ = A_S/(A_S + A_P) = 0,1758 | ±2 % |
| Hülsenkraft unter Betriebslast (Schritt 2), σzz | 96 Punkte (Mittel), Schritt 2 | -24.952 MPa | F_P = −(F_V − (1 − Φ)·F_A) | ±2 % |
| Zusatzkraft der Schraube Φ·F_A (Schritt 2 − Schritt 1) | Schritt 2 − Schritt 1 | 879.12 N | ΔF_S = Φ·F_A (Kopf/Mutter starr angenommen; die FE-Rechnung enthält ihre Nachgiebigkeit, Φ_FE ≈ 3 % kleiner) | ±5 % |

*Referenz:* Verspannungsschaubild: nach dem Anziehen trägt die Schraube F_V; die Betriebslast F_A verteilt sich nach den Nachgiebigkeiten, die Schraube erhält Φ·F_A, die Hülse wird um (1 − Φ)·F_A entlastet. Die Schraubenverkürzung bleibt nach dem Anziehen eingefroren (Doku 48).

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, Verspannungsschaubild)

## LS7_Waermedehnung_nach_Anziehen – Lastschritte – Stahlschraube in Aluminiumhülse: Erwärmung um 100 K nach dem Anziehen

**Geometrie:** Wie LS1; die Hülse aus Aluminium (E 70 000 MPa, α 23·10⁻⁶ 1/K), Schraube aus Stahl (α 12·10⁻⁶ 1/K). Schritt 1: Anziehen mit 10 000 N bei der Anfangstemperatur, Schritt 2: ΔT = +100 K in beiden Bauteilen (ohne Schrittangabe = letzter Schritt). Lager: Mutter-Unterseite gleitend, Mutter-Mantel zylindrisch nur tangential gesperrt (die Wärmedehnung der Mutter ist frei; „Fest“ auf der Unterseite sperrte sie radial – Zwang −645 N bei gleichem α, Doku 48 § 6.4).  
**Datei:** `cases/LS7_Waermedehnung_nach_Anziehen.stp`, Projekt `cases/LS7_Waermedehnung_nach_Anziehen.json`  
**Voxel-Auflösung (längste Kante):** 112

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Gleitend/Symmetrie (nur Normal gesperrt) | Mutter unten (z = −8) gleitend | – |
| Zylindrisch (radial/tangential/axial) | Mutter-Mantel zylindrisch, nur tangential gesperrt (radial und axial frei) | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Schraubenkraft nach dem Anziehen (Schritt 1) | [0, 0, 20], Schritt 1 | 10000 N | kraftgesteuert: F_S = F_V (ΔT wirkt erst in Schritt 2) | ±2 % |
| Schraubenkraft nach der Erwärmung (Schritt 2), mit Kopf-/Mutternnachgiebigkeit | [0, 0, 20], Schritt 2 | 16451 N | ΔF_S = (α_P − α_S)·ΔT·L / (δ_S + δ_SK + δ_P), δ_SK = 2·0,4·d/(E_S·A_N) nach VDI 2230 (Kopf + Mutter), ΔF_S = 6451 N | ±5 % |
| Schraubenkraft nach der Erwärmung (Schritt 2), Kopf/Mutter starr | [0, 0, 20], Schritt 2 | 17080 N | ΔF_S = (α_P − α_S)·ΔT·L / (δ_S + δ_P) = 7080 N (Kopf/Mutter starr; die FE-Rechnung enthält ihre Nachgiebigkeit, Doku 48 § 7.4) | ±5 % |

*Referenz:* Die Aluminiumhülse dehnt sich stärker als die Stahlschraube; bei fest eingespannter Länge (Schraubenkopf und Mutter) wächst die Schraubenkraft um ΔF_S = Δ/(δ_S + δ_SK + δ_P). Weil die Schraube in Schritt 1 bei ΔT = 0 angezogen wird und ihre Verkürzung danach eingefroren bleibt, ändert die Wärmedehnung die Schraubenkraft; ein Schritt mit Kraftsteuerung würde sie ausgleichen (F_S bliebe 10 000 N).

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Nachgiebigkeiten von Schaft, Kopf und Mutter, Temperatureinfluss)
- [5] Timoshenko, Gere: Mechanics of Materials (Wärmespannungen, behinderte Dehnung)

## LS4_Rutschgrenze_Haften – Lastschritte – Überlappstoß unter der Rutschgrenze (Querlast 0,8·μ·F_V, Haften)

**Geometrie:** Überlappstoß: Platte 1 x = −40…20, y = ±15, z = 0…8 (Bohrung Ø 9), Platte 2 x = −20…40, z = 8…16 (Bohrung Ø 9); Schraube als ein Körper (Mutter Ø 16 × 6 unten, Schaft Ø 8 z = 0…16, Kopf Ø 16 × 6 oben), Spiel zur Bohrung 0,5 mm; Kopf/Platte 2 und Mutter/Platte 1 verbunden, Fuge Platte 1/Platte 2 mit Reibung μ = 0,2. Schritt 1: Vorspannung 10 000 N, Schritt 2: Querlast.  
**Datei:** `cases/LS4_Rutschgrenze_Haften.stp`, Projekt `cases/LS4_Rutschgrenze_Haften.json`  
**Voxel-Auflösung (längste Kante):** 160

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.2 mm, μ = 0.2 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Platte 1: Stirnfläche x = −40 fest | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |
| Kraft Vektor X,Y,Z (N) | Platte 2: Stirnfläche x = 40, Querlast 1600 N nur in Schritt 2 – Faktor je Schritt 1: 0, 2: 1 | [1600.0000000000002, 0.0, 0.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Klemmkraft in der Fuge (Schritt 2) | [0, 0, 8], Schritt 2 | 10000 N | F_K = F_V (Querlast ändert die Klemmkraft nicht) | ±2 % |
| Reibkraft in der Fuge (Schritt 2) | [0, 0, 8], Schritt 2 | 1600 N | Haften: Reibkraft = F_Q = 0,8·μ·F_V = 1 600 N | ±3 % |
| Schraubenkraft (Schritt 2) | [0, 0, 8], Schritt 2 | 10000 N | Querlast ändert die Schraubenzugkraft nicht | ±2 % |

*Referenz:* Rutschgrenze einer Reibverbindung: Haften, solange die Querlast unter μ·n·F_K bleibt (F_K = Klemmkraft = Vorspannkraft, n = 1 Reibfläche); darüber gleitet die Fuge mit der Coulomb-Kraft μ·F_K, die Schraube trägt den Rest. Die Klemmkraft ändert sich durch die Querlast nicht.

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, Kopf-/Mutternnachgiebigkeit, Klemmkraft)
- [1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)
- [14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten, Rutschgrenze)

## LS5_Rutschgrenze_Gleiten – Lastschritte – Überlappstoß über der Rutschgrenze (Querlast 1,2·μ·F_V, Gleiten)

**Geometrie:** Überlappstoß: Platte 1 x = −40…20, y = ±15, z = 0…8 (Bohrung Ø 9), Platte 2 x = −20…40, z = 8…16 (Bohrung Ø 9); Schraube als ein Körper (Mutter Ø 16 × 6 unten, Schaft Ø 8 z = 0…16, Kopf Ø 16 × 6 oben), Spiel zur Bohrung 0,5 mm; Kopf/Platte 2 und Mutter/Platte 1 verbunden, Fuge Platte 1/Platte 2 mit Reibung μ = 0,2. Schritt 1: Vorspannung 10 000 N, Schritt 2: Querlast.  
**Datei:** `cases/LS5_Rutschgrenze_Gleiten.stp`, Projekt `cases/LS5_Rutschgrenze_Gleiten.json`  
**Voxel-Auflösung (längste Kante):** 160

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.2 mm, μ = 0.2 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Platte 1: Stirnfläche x = −40 fest | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |
| Kraft Vektor X,Y,Z (N) | Platte 2: Stirnfläche x = 40, Querlast 2400 N nur in Schritt 2 – Faktor je Schritt 1: 0, 2: 1 | [2400.0, 0.0, 0.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Klemmkraft in der Fuge (Schritt 2) | [0, 0, 8], Schritt 2 | 10000 N | F_K = F_V | ±2 % |
| Reibkraft in der Fuge (Schritt 2) | [0, 0, 8], Schritt 2 | 2000 N | Gleiten: Reibkraft = μ·F_K = 2 000 N (die Schraube trägt den Rest, 400 N) | ±5 % |

*Referenz:* Rutschgrenze einer Reibverbindung: Haften, solange die Querlast unter μ·n·F_K bleibt (F_K = Klemmkraft = Vorspannkraft, n = 1 Reibfläche); darüber gleitet die Fuge mit der Coulomb-Kraft μ·F_K, die Schraube trägt den Rest. Die Klemmkraft ändert sich durch die Querlast nicht.

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, Kopf-/Mutternnachgiebigkeit, Klemmkraft)
- [1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)
- [14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten, Rutschgrenze)

## LS8_Rutschgrenze_Axiallast_Haften – Lastschritte – Rutschgrenze mit Axiallast: Querlast 1 100 N unter μ·F_K (haftet)

**Geometrie:** Wie LS1, die Hülse aber in z = 20 geteilt (untere Hülse z = 0…20, obere z = 20…40); Kopf/obere Hülse und Mutter/untere Hülse verbunden, Fuge z = 20 mit Reibung μ = 0,2. Schritt 1: Vorspannung 10 000 N, Schritt 2: Axiallast F_A = 5 000 N auf den Kopf und Querlast 1100 N auf den Mantel der oberen Hülse.  
**Datei:** `cases/LS8_Rutschgrenze_Axiallast_Haften.stp`, Projekt `cases/LS8_Rutschgrenze_Axiallast_Haften.json`  
**Voxel-Auflösung (längste Kante):** 112

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.2 mm, μ = 0.2 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Mutter unten (z = −8) fest | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |
| Kraft Vektor X,Y,Z (N) | Kopf oben (z = 48), F_A = 5 000 N (Schritt 2) – Faktor je Schritt 1: 0, 2: 1 | [0.0, 0.0, 5000.0] N |
| Kraft Vektor X,Y,Z (N) | Mantel der oberen Hülse, Querlast 1100 N (Schritt 2) – Faktor je Schritt 1: 0, 2: 1 | [1100.0, 0.0, 0.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Klemmkraft in der Fuge (Schritt 2) | [0, 0, 20], Schritt 2 | 5879.1 N | F_K = F_V − (1 − Φ)·F_A = 5 879 N | ±2 % |
| Schraubenkraft (Schritt 2) | [0, 0, 20], Schritt 2 | 10879 N | F_S = F_V + Φ·F_A = 10 879 N | ±2 % |
| Reibkraft in der Fuge = Querlast (Haften, Schritt 2) | [0, 0, 20], Schritt 2 | 1100 N | Haften: Reibkraft ≈ F_Q = 1 100 N (Gleichgewicht der oberen Hülse; die Schraube trägt über den Kopf einen kleinen Rest, gemessen 3,9 %); Gleiten gäbe μ·F_K = 1 176 N (+6,9 %) | ±5 % |

*Referenz:* Unter Axiallast sinkt die Klemmkraft auf F_K = F_V − (1 − Φ)·F_A = 5 879 N, die Rutschgrenze auf μ·F_K = 1 176 N. Ein Schritt mit F_V − F_A (1 000 N) stuft die Verbindung dagegen falsch ein (Doku 48 § 2).

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, Kopf-/Mutternnachgiebigkeit, Klemmkraft)
- [1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)
- [14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten, Rutschgrenze)

## LS8G_Rutschgrenze_Axiallast_Gleiten – Lastschritte – Rutschgrenze mit Axiallast: Querlast 1 300 N über μ·F_K (gleitet)

**Geometrie:** Wie LS1, die Hülse aber in z = 20 geteilt (untere Hülse z = 0…20, obere z = 20…40); Kopf/obere Hülse und Mutter/untere Hülse verbunden, Fuge z = 20 mit Reibung μ = 0,2. Schritt 1: Vorspannung 10 000 N, Schritt 2: Axiallast F_A = 5 000 N auf den Kopf und Querlast 1300 N auf den Mantel der oberen Hülse.  
**Datei:** `cases/LS8G_Rutschgrenze_Axiallast_Gleiten.stp`, Projekt `cases/LS8G_Rutschgrenze_Axiallast_Gleiten.json`  
**Voxel-Auflösung (längste Kante):** 112

| Kontakt | Art | Parameter |
|---|---|---|
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Verbund | Suchabstand 0.2 mm |
| Bauteil A ↔ B | Reibung (Coulomb) | Suchabstand 0.2 mm, μ = 0.2 |

| Randbedingung | Fläche | Wert |
|---|---|---|
| Fest (XYZ gesperrt) | Mutter unten (z = −8) fest | – |
| Schraubenvorspannung (N) | Schaftmantel, 10 000 N (Schritt 1) | 10000.0 N |
| Kraft Vektor X,Y,Z (N) | Kopf oben (z = 48), F_A = 5 000 N (Schritt 2) – Faktor je Schritt 1: 0, 2: 1 | [0.0, 0.0, 5000.0] N |
| Kraft Vektor X,Y,Z (N) | Mantel der oberen Hülse, Querlast 1300 N (Schritt 2) – Faktor je Schritt 1: 0, 2: 1 | [1300.0, 0.0, 0.0] N |

| Messgröße | Punkt [mm] | Sollwert | Formel | Toleranz |
|---|---|---|---|---|
| Klemmkraft in der Fuge (Schritt 2) | [0, 0, 20], Schritt 2 | 5879.1 N | F_K = F_V − (1 − Φ)·F_A = 5 879 N | ±2 % |
| Reibkraft in der Fuge (Schritt 2) | [0, 0, 20], Schritt 2 | 1175.8 N | Gleiten: Reibkraft = μ·F_K = 1 176 N | ±5 % |

*Referenz:* Unter Axiallast sinkt die Klemmkraft auf F_K = F_V − (1 − Φ)·F_A = 5 879 N, die Rutschgrenze auf μ·F_K = 1 176 N. Ein Schritt mit F_V − F_A (1 000 N) stuft die Verbindung dagegen falsch ein (Doku 48 § 2).

*Literatur:*

- [7] VDI 2230 Blatt 1: Systematische Berechnung hochbeanspruchter Schraubenverbindungen (Kraftverhältnis Φ, Kopf-/Mutternnachgiebigkeit, Klemmkraft)
- [1] Gross et al.: Technische Mechanik 1, Kap. 9 (Haftung und Reibung)
- [14] Johnson: Contact Mechanics, Kap. 7 (Teilgleiten, Rutschgrenze)

---

¹ **Normalspannung direkt an einer druckbelasteten Fläche** (σr = −p): Sie ist eine Randbedingung, die
Finite Elemente nur schwach (im Mittel) erfüllen. Im Voxel-Verfahren liegt sie typischerweise 9–15 % unter p
und konvergiert langsam; auch andere FE-Netze erreichen −p an der Fläche nur sehr fein. Verschiebungen,
Tangential- und Vergleichsspannungen sind davon kaum betroffen. Bis v3.7.0 deshalb eigene Toleranz ±15 %, ab v3.7.1 einheitlich ±5 % (Vorgabe Nutzer).

## Literatur

1. D. Gross, W. Hauger, J. Schröder, W. A. Wall: *Technische Mechanik 2 – Elastostatik.* Springer Vieweg (aktuelle Auflage).
2. R. C. Hibbeler: *Mechanics of Materials.* Pearson.
3. K.-H. Grote, B. Bender, D. Göhlich (Hrsg.): *Dubbel – Taschenbuch für den Maschinenbau.* Springer Vieweg (Festigkeitslehre: dickwandige Behälter, Kerbwirkung).
4. W. C. Young, R. G. Budynas, A. M. Sadegh: *Roark's Formulas for Stress and Strain*, 8th ed. McGraw-Hill, 2012.
5. S. P. Timoshenko, J. M. Gere: *Mechanics of Materials.* Van Nostrand Reinhold.
6. S. P. Timoshenko, J. N. Goodier: *Theory of Elasticity*, 3rd ed. McGraw-Hill, 1970.
7. VDI 2230 Blatt 1: *Systematische Berechnung hochbeanspruchter Schraubenverbindungen – Zylindrische Einschraubenverbindungen.* Beuth, 2015.
9. H. Wittel, C. Spura, D. Jannasch: *Roloff/Matek Maschinenelemente.* Springer Vieweg.
10. W. D. Pilkey, D. F. Pilkey: *Peterson's Stress Concentration Factors*, 3rd ed. Wiley, 2008.
11. R. B. Heywood: *Designing by Photoelasticity.* Chapman & Hall, London, 1952.
12. G. Kirsch: Die Theorie der Elastizität und die Bedürfnisse der Festigkeitslehre. *Zeitschrift des VDI* 42 (1898), S. 797–807.
13. P. Wriggers: *Computational Contact Mechanics*, 2nd ed. Springer, 2006.
14. K. L. Johnson: *Contact Mechanics.* Cambridge University Press, 1985.

Kapitel-/Tabellenangaben beziehen sich auf die genannten Auflagen und können in anderen Auflagen abweichen.