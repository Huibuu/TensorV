# 33 – Wichtige Entscheidungen und Messwerte

[← Inhaltsverzeichnis](00_INDEX.md)

Kurzfassung der Entwicklung für alle, die weiterarbeiten. Das Protokoll aller Versuche ist hier bewusst nicht enthalten; die
Fachdokumente (20–32, 39, 51, 52, 60) nennen die jeweiligen Messwerte an Ort und Stelle.

## 1. Aufbau und Grundentscheidungen

* **Zwei Rechenarten.** Rapid: Voxelnetz mit Cut-Cells (Finite-Cell-Methode) auf der NVIDIA-Grafikkarte (Warp), PCG-Löser mit
  geometrischem Multigrid. Exact: Tetraedernetz (Tet10) aus Gmsh, Rechenkern CalculiX als **eigener Prozess über Dateien**.
  Rapid ist die schnelle Näherung für Entwürfe und Varianten, Exact die Referenz.
* **Eine Solvervariante.** Schalter gab es nur während der Entwicklung; was nichts brachte, wurde entfernt.
* **Einheiten** mm, N, MPa. Kräfte, Spannungen und Zeiten werden im Programm in diesen Einheiten gehalten.
* **Cut-Cells statt Treppenstufen:** Randzellen werden anteilig gefüllt. Das beseitigte Kerbspitzen an Voxeltreppen (v2.2.3).
* **Exakte Lager** über Projektoren statt Strafsteifigkeit; reibungsfreie Lager als Projektion der Normalen.
* **Kontakt:** Verbund, ohne Abheben, reibungsfrei und Reibung (Coulomb) in beiden Rechenarten mit denselben Begriffen.
* **Lizenzen:** Apache-2.0 für das Programm; Gmsh und CalculiX (GPL) laufen nur als eigene Programme über Dateien, kein GPL-Import im
  Programmprozess, kein GPL-Qt-Modul. Einzelheiten [50](50_lizenzen.md).

## 2. CalculiX (Exact)

* Der offizielle Rechenkern wird **nicht verändert** (kein Patch, kein eigener Build); nur Eingabe und Schrittaufbau.
* **Nur der PaStiX-Gleichungslöser läuft mehrkernig**, auch mit Kontakt; Steifigkeit und Ergebnisse laufen mit einem Kern. **SPOOLES
  nie mehrkernig:** mehrkernig stürzte es mit Kontakt ab und lieferte ohne Kontakt sporadisch falsche Ergebnisse.
* Der Rechenkern wird auf Knopfdruck eingerichtet (nicht im Repository), Zusammenhang mit den Lizenzen in [50](50_lizenzen.md).

## 3. Messwerte (Stand der letzten vollständigen Validierung)

* **7171 von 7192** Messgrößen und Prüfungen innerhalb der Toleranz (höchstens ±5 %), 257 von 266 Fällen bestanden, in der Gruppe
  Exact 47 von 48 Fällen ([Validierungsbericht](../validation/REPORT.md)).
* **Typische Abweichungen Rapid gegen Theorie:** Rohr nach Lamé innen −1,9 % (σθ) und −1,1 % (Von-Mises), Kragbalken im
  Hundertstel-Prozentbereich, Hohlkugel −1,2 %, dünnwandiges Rohr bis ±4 % an einzelnen Punkten.
* **Kerben:** ein Radius von 4 Voxeln liegt rund 12 % unter dem Sollwert, ab etwa 8 Voxeln innerhalb ±2 %. Der Validierungsfall
  „Lochplatte mit kleinem Loch“ liegt bei −14,2 % und bleibt rot. Ein **Submodell** (Detailzoom, [38](38_submodell.md)) brachte diesen
  Fall von −12,9 % auf −0,04 %.
* **Kleine Zapfen in Verbundkontakten** werden zu weich (1,8 Voxel Radius: −59 %, 3,6: −6 %, ab 7,2 Voxeln innerhalb ±5 %); die
  Modellprüfung warnt unterhalb von 7 Voxeln.
* **Geschwindigkeit (Stand v3.1, 2,6 Mio. Voxel):** Berechnen gesamt 15,6 s statt 26,3 s; Multigrid-Aufbau 2,3 s; PCG 42 statt
  73 Iterationen. Die Grafikkarte der Entwicklung rechnet doppelte Genauigkeit nur mit 1/64 der Einfachleistung, deshalb läuft
  nur der äußere Löser in float64 ([27](27_geschwindigkeit.md)).
* **Kontakt:** Hertzscher Linienkontakt, Reibung (F_R = μ·F_N), Schraubenvorspannung und Zahnradpaar sind als Fälle hinterlegt;
  in Exact ist der Kontakt noch im Betastadium (Netz „Grob“ reicht für Kontaktspannungen nicht, „Mittel“ ist deutlich besser).

## 4. Bewusst verworfen

Versuche, die nichts gebracht haben und nicht wiederholt werden sollten (Zahlen in [31](31_ausbauplan_genauigkeit.md)):

* **Snapping** der Voxelknoten an die Kante: an der Lochplatte schlechter als die Cut-Cells.
* **Ghost Penalty:** an der Lochplatte kein Gewinn, der Löser konvergierte schlechter.
* Zweiter Lösungsweg neben dem gewählten: gestrichen („eine Solvervariante“).

## 5. Bekannte offene Punkte

* Rapid und kleine Kerben (Abschnitt 3); Spannungsspitzen an scharfen Kanten sind netzabhängig.
* Exact-Kontakt: Beta, einige Prüfungen zu Zwischenstellungen und Gleitweg sind im Bericht rot.
* Plastische Traglast eines ideal-plastischen Balkens lag im Test 12 % über dem Sollwert.
* Englische Oberfläche und Dokumentation fehlen noch.

## 6. Arbeitsweise, die sich bewährt hat

Erst messen und mit Zahlen belegen, dann ändern; jeden Versuch mit Messwerten festhalten; Toleranzen und Sollwerte nie lockern;
Tests rechnen wie die Oberfläche; zu jeder Rechnung ein Bild ansehen. Siehe [ENTWICKELN.md](../ENTWICKELN.md).
