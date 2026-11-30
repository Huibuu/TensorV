# 18 – Geometrie anpassen (kleine CAD-Änderungen im Programm)

[← Hauptdokument](00_INDEX.md)

Mit dem Fenster **Geometrie anpassen** lassen sich kleine Änderungen am CAD-Modell machen, ohne das CAD-Programm zu
öffnen: aufdicken/abtragen, Bohrung verschieben, Durchmesser ändern, Flächen löschen, Radien und Fasen hinzufügen,
Offset, **Flächen teilen** (damit eine Last oder ein Lager nur auf einem Teil einer Fläche wirkt), **Flächen einer
Randbedingung zuordnen** (mehrere Flächen zusammenfügen, ohne die Geometrie zu ändern), **Fläche drehen** (Neigung um
eine Kante), **Radien mit Verlauf** (R1 → R2 entlang einer Kante) und **Bauteil abziehen** (Bauteil A von Bauteil B
abziehen, z. B. für vergessene Bohrungen, siehe unten). Jede Änderung lässt sich vor dem Ausführen als
**Vorschau** ansehen, und eine Bohrung lässt sich mit **Pfeilen** im 3D-Fenster ziehen.
Die Randbedingungen werden dabei **mitgeführt**.

Nach dem Übernehmen werden Voxelnetz und Ergebnisse verworfen. Neu vernetzen und lösen startet der Anwender selbst
mit „Voxelnetz generieren“ und „Lösen“. Es gibt bewusst keine automatische Neuberechnung.

Dateien:

| Datei | Inhalt |
|---|---|
| `src/geometry/geometry_edit.py` | Geometriekern: Operationen, Flächenhistorie, Arbeitsprozess `GeometryWorker` |
| `src/geometry_edit_dialog.py` | Fenster `GeometryEditDialog` (Auswahl, Werkzeuge, Änderungsliste, Anzeige der Randbedingungen, Vorschau), `MoveGizmo` (Pfeile zum Ziehen), `_EditStyle` (Maussteuerung: Pfeil ziehen oder Ansicht drehen) |
| `src/clip_gizmo.py` | `ClipGizmo` des Schnitt-Werkzeugs; `MoveGizmo` verwendet dessen Pfeile (unverändert, nur Unterklasse) |
| `src/main.py` | Knopf „Geometrie anpassen“, `on_edit_geometry`, `_apply_geometry_edit` |
| `src/geometry/face_matching.py` | `part_faces` (Flächenliste in fester Reihenfolge, optional nur geänderte Flächen neu), `FaceInfo.samples` (Abtastpunkte erst bei Bedarf), `match_face` (Vorschläge für verlorene Flächen) |
| `src/model_swap_dialog.py` | `faces_along_ray` (Strahlschnitt, gemeinsam genutzt), Prüfdialog für unklare Randbedingungen |
| `src/geometry/importer.py` | `part_from_solid` (Bauteil-Dict aus einem Solid) |
| `tests/test_geometry_edit.py` | Test der Operationen und des GUI-Ablaufs (inkl. Fläche teilen, Zuordnen, Handrechnung Lager/Last auf halber Fläche); `--pw3` rechnet nur Paket PW3 (Vorschau, Drehen, Pfeile, Radienverlauf) ohne GPU, `--v2c` nur die Skizze bei „Fläche teilen“ (Doku 33 V2c) |

## Bedienung

1. Setup-Tab: **Geometrie anpassen** (neben „Modell austauschen“). Liegt schon ein Ergebnis vor, fragt das Programm
   nach, weil es beim Übernehmen verworfen wird. Vorher ggf. eine Variante speichern ([15](15_varianten_vergleich.md)).
2. Werkzeug wählen, Werte eintragen, im 3D-Fenster Flächen bzw. Kanten per **Rechtsklick** wählen und dann
   **Ausführen** drücken – oder zuerst **Vorschau** (siehe [unten](#vorschau-vor-dem-ausführen)).
3. Die Änderung erscheint in der Liste **Änderungen** mit der Volumenänderung ΔV. Mit **Letzte Änderung rückgängig**
   lässt sie sich zurücknehmen; mehrere Änderungen hintereinander sind möglich.
4. **Übernehmen** übernimmt das geänderte Modell ins Setup. **Abbrechen** ändert nichts.

### Auswahl im 3D-Fenster

Bedienung wie im Setup bei der Definition der Lagerungen (Interaktionsstil `PickStyle` aus `model_swap_dialog.py`,
gemeinsam mit dem Prüfdialog):

| Maus | Wirkung |
|---|---|
| linke Taste ziehen | Ansicht drehen (mittlere Taste: verschieben, Mausrad: zoomen) |
| **Rechtsklick** | vorderste Fläche bzw. Kante wählen (ersetzt die Auswahl) |
| **Strg + Rechtsklick** | Fläche bzw. Kante hinzufügen oder abwählen (mehrere) |
| erneuter Rechtsklick an derselben Stelle | wählt die dahinterliegende Fläche (Durchklicken, z. B. Bohrung hinter der Deckfläche) |
| **Alt + Rechtsklick** | nur diese eine Teilfläche bzw. Kante (ohne die automatische Erweiterung, siehe unten) |
| Maus ohne gedrückte Taste bewegen | **Hover**: Fläche bzw. Kante unter der Maus orange halbtransparent hervorgehoben (wie im Setup) |

Die rechte Taste zoomt in diesem Fenster **nicht**: Der Stil fängt `RightButtonPressEvent`/`RightButtonReleaseEvent`
mit eigenen Beobachtern ab, dadurch entfällt die Standardbehandlung (Zoom) der Trackball-Kamera. Das Hovern läuft
gedrosselt (40 ms nach der letzten Mausbewegung, `schedule_hover` → `_do_hover`) und nur, wenn keine Taste gedrückt ist.

* Die Auswahl ist auf **ein Bauteil** beschränkt. Eine Fläche eines anderen Bauteils beginnt eine neue Auswahl.
* **Teilflächen werden automatisch mitgewählt** (alle Flächenwerkzeuge, `same_surface_faces`): STEP-Dateien teilen
  Zylinder, Kegel (Fasen), Tori (Radien) usw. oft in zwei oder vier Hälften. Ein Rechtsklick wählt alle über Kanten
  zusammenhängenden Flächen derselben Trägerfläche. Vergleich je Typ (`_same_surface`): Ebene (Normale, Lage),
  Zylinder (Achse, Radius), Kegel (Achse, Spitze, Öffnungswinkel), Kugel (Mittelpunkt, Radius), Torus (Achse,
  Mittelpunkt, beide Radien), Freiform (5 Punkte der einen Fläche auf die andere projiziert). Getrennte Flächen, die
  nur zufällig in derselben Ebene liegen, werden nicht zusammengelegt. Toleranz 1e-5 · Modelldiagonale.
* **Bohrung verschieben** wählt die **ganze Bohrung** (`hole_feature_faces`): alle zusammenhängenden, zur
  angeklickten Fläche koaxialen Rotationsflächen (Zylinder, Kegel = Fase/Senkung/Bohrspitze, Torus = Radius) sowie
  Böden von Stufen- und Sackbohrungen (Ebenen senkrecht zur Achse, deren Randkanten alle koaxiale Kreise sind).
* **Durchmesser ändern** wählt die koaxialen Zylinder gleichen Radius (`coaxial_faces`).
* **Treffer nur auf Rotationsflächen** (v4.2.21, V1b; `_ray_faces`, Konstante `HOLE_TOOLS`): Bei „Bohrung verschieben“ und
  „Durchmesser ändern“ zählen Zylinder, Kegel und Tori (Fläche mit Rotationsachse, `_axis_of`) als Treffer, die Ebenen des
  Bauteils nicht. Vorher lagen Deck- und Bodenfläche des Quaders auf dem Sichtstrahl durch die Bohrung: Der erneute Klick an
  derselben Stelle („Durchklicken“) wählte die Ebene dahinter, „Bohrung verschieben“ meldete „keine Bohrung“ (bzw. das
  Entfernen einer Außenfläche zerlegte den Körper). Trifft der Klick keine Rotationsfläche, bleibt die Auswahl und das
  Fenster nennt den Grund; **Alt + Rechtsklick** wählt weiter beliebige Flächen (z. B. Taschenwände). Der Hover folgt
  derselben Regel.
* **Kantenwerkzeuge** (Radius, Fase): Alle wählbaren B-Rep-Kanten werden als Linien gezeigt. Ein Rechtsklick wählt die
  Kante mit dem kleinsten Bildschirmabstand (bis 8 px; bei Gleichstand die vordere; `_edge_at`, alle Kantensegmente
  vektorisiert, einmal je Zustand in `_segments` gesammelt) **samt Tangentenkette** (`edge_chain`: die Kanten, die
  OCCT beim Verrunden/Fasen ohnehin mitnimmt, z. B. beide Hälften eines Bohrungsrands).
  **Rechtsklick auf eine Fläche** statt auf eine Kante wählt ihre Randkanten (`face_boundary_edges`, inklusive der
  Teilflächen, ohne Naht- und Trennlinien) – z. B. oberer und unterer Rand einer Bohrung; einzelne lassen sich mit
  Strg wieder abwählen. Naht-, entartete Kanten und Trennlinien zwischen Teilflächen werden gar nicht erst angezeigt
  (`_edge_polylines`), dort gibt es nichts zu verrunden.

### Farben

| Farbe | Bedeutung |
|---|---|
| grau | Bauteil |
| orange | aktuelle Auswahl (alle Hervorhebungen sind minimal vor die Bauteilfläche versetzt, siehe unten) |
| orange, halbtransparent | Fläche/Kante unter der Maus (Hover) |
| türkis (halbtransparent) | durch die letzte Änderung neu entstandene oder geänderte Flächen |
| rot / grün | Flächen der Randbedingungen (Last / Lager) auf der **aktuellen** Geometrie |
| violett (transparent), türkis | **Vorschau**: Ergebnisform (violett) und darin die geänderten Flächen (türkis), das bisherige Modell ist abgeblendet |
| gelb mit Pfeilspitze | Drehachse beim Werkzeug „Fläche drehen“ (Pfeil = Richtung für das Vorzeichen des Winkels) |
| grün „R1“, rot „R2“ | Anfang und Ende der gewählten Kante bzw. Kantenkette beim Radienverlauf |
| rot/grün/blau, Pfeile | Pfeil-Werkzeug beim Verschieben einer Bohrung (X/Y/Z des Modellsystems) |

**Hervorhebungen gegen Z-Fighting** (v4.2.21, V1b; `GeometryEditDialog._lift`): Liegt ein Hervorhebungsnetz (Auswahl, Hover,
Änderung, Lager/Last, Vorschau) exakt auf der Bauteilfläche, flimmerte es und verschwand teilweise im Bauteil – am
deutlichsten bei „Fläche drehen“. Jetzt sind die Netze entlang der Außennormalen um `LIFT_REL` (2·10⁻⁴) · Modelldiagonale · Stufe
versetzt (Stufe 1 Lager/Last und Vorschau, 2 Änderung, 3 Auswahl, 4 Hover; die Dreiecke der Flächen sind nach außen
orientiert, `face_matching`). Beim 75-mm-Testquader sind das 0,015 … 0,06 mm, am Rand nicht sichtbar. Dasselbe Vorgehen wie bei der
Schnittkappe ([40](40_konventionen_fallstricke.md)). Test: `v1b()` in `tests/test_geometry_edit.py` (Deckfläche liegt
0,045 mm über der Bauteilfläche, nie darunter). Am Bildschirm geprüft (echtes Fenster, Werkzeug „Fläche drehen“, Deckfläche eines 100×40×10-Quaders gewählt, Aufnahme vor/nach): ohne Versatz graue Streifen und Moiré auf der orangen Auswahl, mit Versatz einheitlich orange. Offscreen (`QT_QPA_PLATFORM=offscreen`) liefert VTK nur ein schwarzes Bild, dafür ein echtes Fenster nötig.

Verliert eine Randbedingung ihre Fläche (z. B. weil die Bohrung gelöscht wurde), erscheint unter der Änderungsliste
der Hinweis „⚠ … Fläche entfernt – wird beim Übernehmen zur Prüfung vorgelegt“.

## Werkzeuge

| Werkzeug | Operation | Eingabe | Umsetzung |
|---|---|---|---|
| Aufdicken / Abtragen | `thicken` | Flächen, Dicke t (mm) | Flächen um \|t\| zu einem Körper aufdicken (`BRepOffset_MakeOffset` mit *Thickening*), bei t > 0 mit dem Bauteil vereinigen, bei t < 0 abziehen. Mehrere Flächen werden als Schale gemeinsam aufgedickt (saubere Übergänge); klappt das nicht, einzeln. |
| Bohrung verschieben | `move_hole` | Flächen der Bohrung/Tasche, Vektor (ΔX, ΔY, ΔZ) | siehe [unten](#bohrung-verschieben) |
| Durchmesser ändern | `hole_diameter` | Zylinderfläche(n), neuer Durchmesser | `thicken` auf der Zylinderfläche mit t = r_alt − r_neu (Bohrung) bzw. r_neu − r_alt (Zapfen). Ob Bohrung oder Zapfen, entscheidet die Außennormale (zeigt sie zur Achse → Bohrung). |
| Flächen löschen | `remove_faces` | Flächen eines Merkmals | `BRepAlgoAPI_Defeaturing`: Die Nachbarflächen werden verlängert und schließen die Lücke. Geeignet für Radien, Fasen, Bohrungen, Taschen, Rippen. |
| Radius hinzufügen | `add_fillet` | Kanten, Radius; optional Radienverlauf: Radius am Ende, „Enden tauschen“ | `BRepFilletAPI_MakeFillet`; Kanten, die schon über die Tangentenkette einer anderen enthalten sind, werden übersprungen (`Contour(e) != 0`). Mit Verlauf `Add(R1, R2, e)`, siehe [unten](#radien-mit-verlauf) |
| Fläche drehen | `tilt_face` | ebene Flächen, Drehachse (Kante der Fläche oder Punkt + Richtung), Winkel | `BRepOffsetAPI_DraftAngle` mit Neutralebene durch die Achse, siehe [unten](#fläche-drehen-neigung-um-eine-kante) |
| Fase hinzufügen | `add_chamfer` | Kanten; Art: gleicher Abstand d · zwei Abstände d1/d2 · Abstand d + Winkel α; „Seiten tauschen“ | `BRepFilletAPI_MakeChamfer`: `Add(d, e)` bzw. `Add(d1, d2, e, f)` bzw. `AddDA(d, α, e, f)`; f = erste angrenzende Fläche der Kante (mit „Seiten tauschen“ die zweite), auf ihr gilt d1 bzw. d. Tangentenkette wie beim Radius |
| Offset (experimentell) | `offset` | Flächen oder ganzes Bauteil, Abstand | `BRepOffset_MakeOffset` mit `SetOffsetOnFace` bzw. globalem Abstand |
| Fläche teilen | `split_face` | Flächen, Art: Ebene · Linie · Rechteck · Kreis; Linie/Rechteck/Kreis als **Skizze** auf der Fläche | siehe [unten](#fläche-teilen) und [Skizze](#skizze-auf-der-fläche-fläche-teilen) |
| Flächen einer Randbedingung zuordnen | (kein Geometrieprozess) | Flächen, Randbedingung, Aktion | siehe [unten](#flächen-einer-randbedingung-zuordnen-zusammenfügen) |

### Bohrung verschieben

Drei Wege, der schnellste passende wird genommen (`op_move_hole`):

* **Rotationssymmetrische Bohrung mit planen, senkrechten Rändern** (Zylinder, Fasen, Senkungen, Radien, Stufen,
  Böden – also auch die ganze Bohrung aus `hole_feature_faces`):
  1. Profil in der (r, z)-Halbebene (`_rotational_profile`): Jede Fläche liefert ein Segment zwischen ihren koaxialen
     Randkreisen – Zylinder/Kegel/Kreisring als Gerade, Torus als Kreisbogen (über einen Flächenmittelpunkt),
     Kreisfläche bzw. Kegelspitze als Segment bis zur Achse. Ist ein Rand kein koaxialer Kreis (schräg oder gekrümmt
     auslaufend), ist dieser Weg nicht möglich.
  2. Hohlraum exakt als Drehkörper (`_profile_solid`, 360° um die Achse), mit dem Bauteil vereinigen – mit
     „Glue Full“, zulässig, weil der Körper genau im Hohlraum liegt.
  3. Neu bohren: derselbe Drehkörper an der Zielstelle, offene Enden axial um 0,5·r_max **plus den Betrag der
     Verschiebung entlang der Achse** verlängert (v4.2.21: sonst blieb beim Verschieben einer Durchgangsbohrung längs ihrer
     Achse das eine Ende zugefüllt; gemessen am Quader 60×40×20 mit x-Bohrung, Ø 10, Δx = 8: Volumen vorher +196 mm³,
     jetzt gleich).
  Fase, Senkung und Radien wandern so mit. Am Testteil (Bohrung mit Fase und Radius) 0,05 s, ΔV = 0.
* **Reine Zylinderbohrung mit schräg/gekrümmt auslaufenden Rändern** (`_cylindrical_hole`):
  1. Füllen: Die Bohrungswand wird bis knapp vor die Achse (0,95·r) aufgedickt; das folgt dem Bohrungsrand exakt,
     auch bei schräg oder gekrümmt auslaufenden Bohrungen. Dazu kommt ein dünner Kernzylinder (0,1·r) über den
     axialen Bereich der Bohrung. Beides wird vorab vereinigt (`_union`) und dann mit dem Bauteil vereinigt.
  2. Neu bohren: Zylinder an der verschobenen Stelle, an beiden Enden um 0,5·r (plus Achsverschiebung) verlängert, damit er
     sicher durchgeht.
* **Andere Merkmale** (Taschen, nicht rotationssymmetrische Merkmale): Merkmal entfernen (Defeaturing), der aufgefüllte Bereich
  (aufgefülltes Bauteil minus Original) wird verschoben und wieder abgezogen. Findet sich kein Hohlraum, kommt die
  Meldung „Die Auswahl ist keine Bohrung oder Tasche“.

Warum mehrere Wege: Am Referenzhalterung hing das Defeaturing bei einer großen, in Freiformflächen auslaufenden Bohrung
(r = 9,55 mm) länger als 2 Minuten. Der Zylinderweg braucht dort wenige Sekunden, der Drehkörperweg bei planen
Rändern Bruchteile einer Sekunde.

### Fläche teilen

`op_split_face` ändert **weder Form noch Volumen**: Die gewählte Fläche bekommt nur Trennkanten und zerfällt in
mehrere Flächen. Damit lässt sich eine Randbedingung auf einen Teil der Fläche beschränken
(→ [Zuordnen](#flächen-einer-randbedingung-zuordnen-zusammenfügen)).

| Art | Eingabe (Modellsystem, wie im CAD-Programm) | Trennkanten |
|---|---|---|
| Ebene | Punkt, Normale | Schnitt der Ebene mit den gewählten Flächen (`BRepAlgoAPI_Section`), auch bei gekrümmten Flächen |
| Linie auf der Fläche | Punkt, Richtung | Ebene durch die Linie, senkrecht zur (ebenen) Fläche, dann wie „Ebene“ |
| Rechteck | Mittelpunkt, Breite, Höhe, Drehung | Randkanten von „Rechteck ∩ Fläche“ (`BRepAlgoAPI_Common`); Breite in Richtung der X-Achse, gedreht um die Flächennormale; ragt das Rechteck über den Rand, entsteht der Teil innerhalb der Fläche |
| Kreis | Mittelpunkt, Radius | wie Rechteck |

Der Mittelpunkt wird in die Ebene der Fläche projiziert; das Fenster belegt den Punkt beim Wählen mit dem
Flächenschwerpunkt vor. Die Trennkanten werden vorab auf die **gewählten** Flächen beschnitten, andere Flächen in
derselben Ebene bleiben ungeteilt.

Umsetzung: `BRepAlgoAPI_Splitter` mit dem Bauteil als Argument und den Kanten als Werkzeug. Kanten auf einer Fläche
teilen nur die Fläche, nicht den Körper (eine Werkzeug-*Fläche* würde den Körper zerschneiden). Die Zuordnung alt → neu
kommt aus `Modified` des Splitters; die geteilte Fläche hat danach mehrere Bilder, alle Randbedingungen auf ihr gehen
auf alle Teile über (sie werden erst mit „Zuordnen“ beschränkt). Meldungen: „Die Trennlinie schneidet die gewählte
Fläche nicht“, „Die Fläche wurde nicht geteilt (… überdeckt die ganze Fläche)“, „Rechteck und Kreis gehen nur auf ebenen
Flächen“, „Teilen entlang einer Linie geht nur auf ebenen Flächen“.

Messung am Testteil (Platte 100 × 40 × 10 mit Bohrung, Deckfläche 3921,46 mm²; Doku 33 „PW1“): Ebene, Linie, Kreis
und Rechteck liefern die Teilflächen exakt (Kreis π·r², Rechteck 20 × 10 = 200,0 mm²), ΔV = 0 (≤ 1·10⁻¹¹ mm³),
Ergebnis gültig, genau eine Fläche mehr.

#### Skizze auf der Fläche (Fläche teilen)

Seit v4.2.22 (V2c) werden **Linie, Rechteck und Kreis in einem lokalen Koordinatensystem der Fläche** angegeben, nicht
mehr als Modellkoordinaten (Doku 33 V2c Nr. 1: bei einer um 30° gedrehten Platte lag das Rechteck 20 × 10 an der Kante mit
Vorgabe-Drehung 0 bei 178,35 statt 200,0 mm², weil Mittelpunkt und Drehung von Hand ausgerechnet werden mussten). „Ebene“
bleibt in Modellkoordinaten (Punkt, Normale; auch für gekrümmte Flächen).

* **Bezugskante** (Auswahlliste, längste gerade Randkante zuerst; zusätzlich „Achsen des Modellsystems“ für Flächen ohne
  gerade Kante). Ursprung = Kantenanfang (mit „Maße vom Kantenende“ das andere Ende), **a** läuft entlang der Kante,
  **b** senkrecht dazu **in die Fläche hinein** (`geometry_edit.sketch_frame`; Rahmen aus Ursprung, Kantenrichtung,
  Flächennormale, Seite zum Flächenschwerpunkt).
* **Maße**: Rechteck – Ecke (a, b), Breite entlang der Kante, Höhe von ihr weg; Kreis – Mittelpunkt (a, b), Radius; Linie –
  Punkt (a, b) und Winkel zur Kante (0° = parallel im Abstand b, 90° = senkrecht bei a). Beim Wählen der Fläche ist die
  Skizze in der Flächenmitte vorbelegt (Rechteck 10 × 10, Kreis R 5, Winkel 0°). `sketch_split_params` rechnet die Maße
  für `op_split_face` um: Die Kantenrichtung geht als `u_hint` ein, die Drehung bleibt 0 – das Rechteck liegt exakt an der
  Kante (keine Sliver durch gerundete Winkel).
* **Punkte per Linksklick** (nur bei Skizze; Klick ohne Ziehen, ≤ 4 Bildpunkte Bewegung – Ziehen dreht weiter die Ansicht):
  rastet auf **Ecken**, **Kantenmitten**, **Kreismittelpunkte** (Bohrungen) und den **Flächenschwerpunkt** ein (Fangradius
  12 Bildpunkte), sonst auf die nächste **Kante** (8 Bildpunkte), sonst frei auf die Flächenebene (auf 0,01 mm gerundet).
  Rechteck: zwei Gegenecken; Kreis: Mittelpunkt, dann ein Punkt auf dem Kreis; Linie: zwei Punkte; der dritte Klick beginnt
  neu. Die Statuszeile nennt Art und Koordinaten des Punkts. Nach dem Klicken lassen sich alle Maße im Feld ändern; ein
  geklickter Wert bleibt **exakt** (das Feld rundet nur die Anzeige auf 3 Stellen, `_skv`) – sonst blieben bei Klicks auf
  beliebige Ecken Sliver von 10⁻⁴ mm.
* **Live-Vorschau** ohne Rechnung im Geometrieprozess: gelbe Skizze, rote/grüne Achsen a/b, gesetzte Punkte (rosa),
  die entstehende **Teilfläche türkis** und darunter im Feld „Teilfläche x mm² von y mm² (z %), Rest …“ (Schnitt der
  Skizze mit der Fläche im Fenster selbst, `BRepAlgoAPI_Common`, Millisekunden); bei Ebene/Linie die Schnittlinie mit
  Länge. Meldungen im Feld: „liegt außerhalb der Fläche“, „überdeckt die ganze Fläche“, „schneidet die Fläche nicht“.
* **Vorschau** (Knopf) zeigt das genaue Ergebnis: jede Teilfläche der geteilten Fläche in eigener Farbe (kleinste türkis)
  mit heller Randlinie, die Trennkante ist sichtbar; Skizze und Auswahl sind währenddessen ausgeblendet. „Ausführen“
  übernimmt die Vorschau ohne neue Rechnung.
* Ohne ebene, in einer Ebene liegende Auswahl gibt es keine Skizze („Skizze nur auf ebenen Flächen …“); Ausführen meldet
  dann wie bisher „Rechteck und Kreis gehen nur auf ebenen Flächen“. Je Ausführen eine Skizzenform; mehrere nacheinander
  (je ein Eintrag mit Rückgängig).

Tests (`tests/test_geometry_edit.py --v2c`, ohne GPU): Kern (Rechteck/Kreis/Linie relativ zur Kante und vom anderen
Kantenende, Fläche und Ort der Teilfläche) und Fenster mit echtem Mausweg (Rechteck an der Kante bemaßt → Vorschau →
Ausführen mit Sollfläche 200 mm² und Ort 20 mm entlang / 5 mm Abstand; Linksklicks auf Ecke und Bohrungsmitte,
Kreis um die Bohrung, Linie Ecke → Kantenmitte; Ziehen setzt keinen Punkt; gekrümmte Fläche ohne Skizze).

### Flächen einer Randbedingung zuordnen (zusammenfügen)

Reines Randbedingungs-Werkzeug, die Geometrie bleibt unverändert (kein Geometrieprozess, ein neuer Eintrag in der
Änderungsliste mit Rückgängig). Gewählt wird hier **jede Fläche einzeln** (keine automatische Erweiterung auf
Teilflächen derselben Trägerfläche, sonst ließe sich eine geteilte Fläche nicht mehr in Teilen wählen); mehrere mit
Strg + Rechtsklick. Aktion für die gewählte Randbedingung:

* **Auswahl zur Randbedingung hinzufügen** – mehrere Flächen zu einer Randbedingung zusammenfügen
* **Auswahl aus der Randbedingung entfernen**
* **Randbedingung auf die Auswahl beschränken** – z. B. nach „Fläche teilen“ nur auf die eine Hälfte

Die Zuordnung steht je Zustand in `state["bc_over"]` (`{Randbedingung: (aktuelle globale Flächenindizes, Fläche
verloren?)}`); `_bc_current` liefert sie anstelle der aus der Ausgangsfläche abgeleiteten Liste. Spätere Operationen
führen sie über das `mapping` mit (`_apply_result`). Beim Übernehmen geht die Liste als „aktuelle Flächen“ an
`_apply_geometry_edit` (Status `auto`, keine Änderung in `main.py` nötig). Grenze: Auswahl und Randbedingung müssen im
selben Bauteil liegen (die Auswahl ist auf ein Bauteil beschränkt).

### Bauteil abziehen (BO1, v5.3.42)

Werkzeug **„Bauteil abziehen (Bohrung/Aussparung)“** (Anwenderwunsch, Boolesche Operation): Bauteil
**A (Werkzeug, bleibt unverändert)** wird von Bauteil **B** abgezogen, B bekommt dort eine Aussparung, wo A in B
hineinragt. Typisch: der Bolzen einer Baugruppe steckt in einer Platte, die Bohrung wurde im CAD vergessen – A = Bolzen,
B = Platte, danach hat die Platte die Bohrung und der Bolzen sitzt darin.

* **Bedienung:** zwei Auswahllisten „Werkzeug A (bleibt)“ und „abziehen von B“ (statt einer Flächenwahl); ein
  **Rechtsklick auf ein Bauteil** im 3D-Fenster trägt es als B ein. Die Zeile unter der Seite sagt, was passiert („A wird
  von B abgezogen“), bei A = B oder nur einem Bauteil bleiben die Knöpfe gesperrt. **Vorschau** (B transparent, die neue
  Bohrungswand türkis), **Ausführen**, **Letzte Änderung rückgängig** wie bei allen Werkzeugen. Die Änderung steht in der Liste
  mit der Volumenänderung (Bolzen Ø8 durch Platte 10 mm: ΔV = −502,7 mm³ = π·r²·t).
* **„von allen anderen abziehen“ (Haken):** A wird nacheinander von jedem anderen Bauteil
  abgezogen; Bauteile ohne Schnitt werden übersprungen und in der Meldung genannt (Prüfbaugruppe: antriebsstange von „stange“ und
  „Baugr: stange“, je ΔV = −2729,6 mm³, die übrigen vier übersprungen). Je Bauteil ein Eintrag in der Änderungsliste, jeder
  einzeln rückgängig. Eine Vorschau gibt es in dieser Betriebsart nicht (Knopf gesperrt).
* **Aufruf aus der Prüfliste (PM1, v5.3.47):** erkennt die Prüfliste vor dem Rechnen zwei sich durchdringende Bauteile (Volumen und Ort in der Meldung), öffnet der Knopf „Bauteil abziehen …“ dieses Fenster mit dem Werkzeug und vorgewählten Bauteilen (`on_edit_geometry(abziehen=(A, B))`, `GeometryEditDialog(abziehen=…)`): das größere Bauteil bleibt (A), das kleinere bekommt die Aussparung (B) – beides im Fenster umstellbar. Siehe Doku 32 § 13.
* **Fehlermeldungen (nichts wird geändert):** „Die beiden Bauteile schneiden sich nicht (sie liegen getrennt oder berühren
  sich nur)“ (Volumen bleibt gleich) und „Das Werkzeug-Bauteil füllt das ganze Bauteil aus“ (es bliebe nichts übrig).
* **Randbedingungen, Werkstoffe, Kontakte von B bleiben:** Kern `geometry_edit.op_subtract` (Boolesche Differenz
  `BRepAlgoAPI_Cut` mit `_boolean`, Flächenhistorie `_History` aus dem Schnitt, ganz entfernte Flächen als `removed`, danach
  `_finish`): Flächen, die der Schnitt nur beschneidet oder teilt, behalten ihre Randbedingung (Platte oben/unten mit Bohrung,
  Rand-Kerbe teilt die Stirnfläche in zwei Teile), die Bohrungswand ist neu und gilt als geändert (türkis). Der Werkzeugkörper
  geht als Datei an den Geometrieprozess (`params["tool_brep"]`, Datei im Arbeitsordner des `GeometryWorker`).
  Werkstoff und Kontakte kommen über den üblichen Weg beim Übernehmen (`_apply_model_swap`, Kontaktflächen KR1 siehe unten).
  Nach dem Abziehen sitzt A in der Bohrung: die automatische Kontakterkennung findet den neuen Kontakt B ↔ A (Verbund),
  vorhandene Kontakte bleiben mit ihren Flächen, soweit diese erhalten sind (sonst Meldung „nicht zuordenbar“).
* **Wirkung auf die Rechnung:** Durchdringen sich Bauteile nicht mehr, entfallen die Überschneidungsgebiete (Rapid: keine
  ergänzten Voxel nötig, Exact: Vernetzen bricht bei „die Bauteile überschneiden sich“ nicht mehr ab). Test: `tests/test_bo1.py`
  (Kern, Fenster, Rechnung Rapid und Exact gegen ein von vornherein gebohrtes Modell gleich auf 1 %), Vorführung
  `tests/bilder_bo1.py` (Prüfbaugruppe-Kopie).

### Vorschau vor dem Ausführen

Knopf **Vorschau** neben „Ausführen“ (nicht beim Werkzeug „Flächen zuordnen“, das keine Geometrie ändert). Er rechnet
die Operation im Geometrieprozess wie „Ausführen“, nimmt das Ergebnis aber **nicht** in die Änderungsliste auf:

* Das bisherige Modell wird auf 25 % Deckkraft abgeblendet, darüber erscheint die **Ergebnisform** des Bauteils
  transparent (violett, 55 %); die durch die Operation geänderten Flächen sind türkis. Die Statuszeile nennt ΔV.
* Das Ergebnis (`_build_state`) liegt als fertiger Zustand bereit (`self._preview = {key, state, part, op}`). **Ausführen**
  mit unveränderten Eingaben übernimmt ihn **sofort ohne neue Rechnung** (`_commit_preview`); der Schlüssel `key` besteht
  aus Zustandszahl, Werkzeug, Bauteil und allen Parametern (JSON).
* Jede Änderung eines Werts (Eingabefelder, Auswahllisten, Haken), der Auswahl, des Werkzeugs sowie Rückgängig
  **verwirft** die Vorschau (`_clear_preview`); „Ausführen“ rechnet dann neu. Es gibt keine stille Alt-Vorschau.
* Fehlschläge erscheinen wie bei „Ausführen“ als „Nicht möglich: …“, ohne Änderung am Modell.

### Fläche drehen (Neigung um eine Kante)

`op_tilt_face(solid, face_ids, axis_point, axis_dir, angle)`: ebene Fläche(n) werden **starr** um eine Achse in der
Flächenebene gedreht, die Nachbarflächen werden verlängert bzw. gekürzt, die Zahl der Flächen bleibt gleich. Dreht die
Fläche nach außen, kommt ein Keil Material dazu, sonst fällt er weg.

* Umsetzung: `BRepOffsetAPI_DraftAngle`. Für die Fläche mit Normale n und Achsrichtung a ist d = n × a eine Richtung in der
  Fläche senkrecht zur Achse; Neutralebene = Ebene durch die Achse mit Normale d, Richtung = d, Schrägungswinkel = −Winkel.
  (Gemessen: die Höhe der neuen über der alten Fläche ist s·tan(Winkel) mit s = Abstand längs d – unabhängig davon, auf
  welcher Seite der Achse die Fläche liegt. Positiver Winkel = Rechtsschraubensinn um a.)
* Zuordnung: die Nachbarflächen liefert `Modified` des Algorithmus; die gedrehte Fläche selbst hat kein Bild und wird an
  ihrer erwarteten Lage gesucht (Ankerpunkt um die Achse gedreht, `_rot_about`, `expected` in `_finish`).
* Im Fenster: Fläche(n) wählen → Auswahlliste „Drehachse“ enthält alle **geraden Randkanten** der Auswahl
  (`straight_boundary_edges`; innere Trennlinien zwischen gewählten Flächen entfallen) plus „frei“. Die Wahl schreibt Punkt
  und Richtung (Modellsystem, editierbar) in die Felder und zeigt die Achse gelb mit Pfeilspitze; der Winkel gilt im
  Rechtsschraubensinn um diese Richtung.
* Prüfungen mit Meldung: nur ebene Flächen, alle gewählten Flächen in einer Ebene, Achse in der Flächenebene
  (Winkel zur Normalen < 1·10⁻⁴), Achse darf die Fläche nicht durchschneiden (Randpunkte der Fläche auf beiden Seiten),
  Winkelbetrag 0° < |α| < 89°, Ergebnis gültig (sonst „lässt sich so nicht neigen“ bzw. „geometrisch ungültig“).

### Bohrung ziehen (Pfeile)

Beim Werkzeug „Bohrung verschieben“ erscheinen nach der Wahl der Bohrung **drei Pfeile** an ihrem Schwerpunkt, ausgerichtet
an X, Y, Z des **Modellsystems** (nicht des Gitterrahmens). Linke Taste auf einem Pfeil zieht, Strg = runde Schritte;
Klick daneben dreht wie bisher die Ansicht.

* `MoveGizmo` ist eine Unterklasse des `ClipGizmo` des Schnitt-Werkzeugs ([14](14_schnittansicht.md)): dieselben Pfeile
  und dieselbe Trefferprüfung in Bildschirmkoordinaten, ohne Drehbögen und Ebene. `_EditStyle` (Unterklasse von
  `PickStyle`) leitet Drücken/Bewegen/Loslassen der linken Taste an die Pfeile weiter, sonst an die Kamera.
* Beim Ziehen werden **ΔX, ΔY, ΔZ** laufend nachgeführt und die gewählten Flächen als violetter „Geist“ mitbewegt
  (`SetPosition`, keine Neuberechnung). Umgekehrt führt eine Eingabe von Hand Pfeile und Geist nach.
* Die Rechnung startet erst mit **Vorschau** bzw. **Ausführen** (kein Rechnen bei jedem Ziehschritt); der Pfeil-Ursprung
  ist der Schwerpunkt der Auswahl plus der aktuelle Versatz.
* Das Pfeil-Werkzeug liegt in einer eigenen Renderer-Ebene (`plotter.clear()` erfasst sie nicht): `_rebuild_scene`
  entfernt es vorher (`_remove_gizmo`).

### Radien mit Verlauf

`op_add_fillet(solid, edge_ids, radius, radius2=None, swap=False)`: mit `radius2` ändert sich der Radius **linear** vom
Anfang (R1) zum Ende (R2) der Kante bzw. Kantenkette (`BRepFilletAPI_MakeFillet.Add(R1, R2, e)`); Haken „Radienverlauf“
im Fenster, „Enden tauschen“ vertauscht R1 und R2.

* **Anfang/Ende** sind die Eckpunkte der Kette aus Sicht des Algorithmus (`fillet_ends`: `FirstVertex`/`LastVertex` der
  Kontur). Das Fenster markiert sie nach der Kantenwahl grün „R1“ und rot „R2“. Gemessen: am Quader (Kante x = 50, z = 5)
  liegt der Anfang bei y = −20 – nicht bei der Kantenrichtung der Anzeige; deshalb die Markierung über den Algorithmus.
* **Geschlossene Ketten** (Bohrungsrand: Anfang = Ende) lassen keinen Verlauf zu → Meldung „Eine geschlossene Kantenkette …
  hat keinen Anfang und kein Ende – dort ist nur ein konstanter Radius möglich.“ Mit R1 = R2 ist es der bisherige
  konstante Radius.

### Robustheit (gemessen)

Einfaches Testteil (Quader mit Bohrung und Radien): alle Operationen korrekt, Volumenänderungen exakt
(z. B. Aufdicken +3 mm → ΔV = 3 · Fläche, Durchmesser 10 → 6 mm → ΔV = π·(25 − 9)·10).

Referenzhalterung (481 Flächen, davon 275 Freiformflächen):

| Operation | Ergebnis |
|---|---|
| Aufdicken/Abtragen einer Ebene | gültig, ΔV = Fläche × Dicke |
| Aufdicken von Freiformflächen | 4 von 6 gültig; sonst Meldung „ließ sich nicht aufdicken“ |
| Aufdicken von Zylinderflächen | 4 von 4 gültig |
| Radien/Zylinderflächen löschen | 12 von 12 gültig (einzelne kleine Flächen); ein Merkmal, das nicht erkannt wird, wird gemeldet statt still ignoriert |
| Durchmesser ändern | gültig |
| Bohrung verschieben (Zylinderweg) | gültig, wenige Sekunden |
| Radius hinzufügen | gültig (Reparatur nötig, Historie bleibt erhalten) |
| Offset einer Fläche / rundum | **nicht möglich** (OCCT-Offset scheitert, sobald Freiformflächen angrenzen) |

Das Offset bleibt bewusst im Programm (für einfache Teile mit Ebenen und Zylindern) und ist als „experimentell“
gekennzeichnet. Für Freiformflächen ist „Aufdicken / Abtragen“ der robuste Weg.

## Flächenhistorie – so wandern die Randbedingungen mit

### Flächenindizes

Alle Indizes beziehen sich auf `ordered_faces(shape)` bzw. `ordered_edges(shape)`: Flächen/Kanten in der
Reihenfolge einer `TopTools_IndexedMapOfShape` (`TopExp.MapShapes`), ohne Duplikate. `face_matching.model_faces`
und `part_faces` verwenden dieselbe Reihenfolge, damit `FaceInfo.index` und die Indizes der Operationen
zusammenpassen.

### Je Operation (`geometry_edit.py`)

Jede Operation liefert `(neues Solid, mapping, changed, Volumen)` (`run_operation_full`; `run_operation` liefert
die ersten drei):

* `mapping = {alter lokaler Index: [neue lokale Indizes]}` (leer = Fläche entfällt)
* `changed` = neue Flächen, die sich geändert haben (für die türkise Hervorhebung)

Aufbau in `_History` und `_finish`:

1. `_History.apply(alg)`: Für jede verfolgte Fläche `IsDeleted` → entfällt, sonst `Modified` (Bildflächen) bzw. die
   Fläche selbst. Mehrere Schritte (z. B. Füllen und Bohren) werden nacheinander angewendet.
2. Ist das Ergebnis ungültig (`BRepCheck_Analyzer`), repariert `ShapeFix_Shape`. Die Ersetzungen der Reparatur
   übernimmt `_History.apply_reshape(fix.Context())` über `Context().Value(face)`. (`Context().History()` lieferte
   keine brauchbare Zuordnung; ohne diesen Schritt gingen bei der Verrundung am Referenzhalterung-Teil viele Flächen verloren.)
3. `expected`: Flächen, die eine Operation **bewusst ersetzt**, werden an ihrer erwarteten neuen Lage gesucht:
   * Aufdicken/Abtragen: Ankerpunkt + t · Außennormale
   * Bohrung verschieben: Ankerpunkt + Verschiebung
   * Offset: Ankerpunkt + Abstand · Normale

   `face_anchor(face)` liefert einen Punkt auf der Fläche nahe dem Flächenschwerpunkt (Dreiecksmitte der
   Tessellierung) und die Außennormale dort (`BRepGProp_Face.Normal`, Orientierung im Solid berücksichtigt).
   `_locate_face` sucht die Fläche gleichen Typs mit dem kleinsten Abstand (`BRepExtrema_DistShapeShape`) unter einer
   Toleranz von 1e-3 · Modelldiagonale.
4. **Sicherheitsnetz:** Eine Fläche ohne Bild, die weder bewusst ersetzt noch bewusst gelöscht wurde (`removed`), wird
   an ihrer alten Lage gesucht.
5. `changed`: alle bewusst ersetzten Flächen, außerdem jede neue Fläche, die nicht unverändert (gleiche TShape) aus
   dem Ausgangsmodell stammt. Ohne `UnifySameDomain` behalten unveränderte Flächen ihre Topologie, der Vergleich ist
   exakt und kostet keine Flächenberechnung (früher über Flächeninhalte, ~0,5 s bei Referenzhalterung). Das Fenster bereitet nur
   diese Flächen neu auf.
6. Das Volumen wird genau einmal berechnet (~0,4 s bei Referenzhalterung) und als `volume_new` zurückgegeben.

**Bewusst kein Zusammenfassen gleichartiger Flächen** (`ShapeUpgrade_UnifySameDomain`): Das wirkt auf das ganze
Bauteil und würde auch weit entfernte, im Original getrennte Flächen verschmelzen; eine Randbedingung würde dann
ungewollt größer. Folge: Nach dem Aufdicken bleibt z. B. an einer Seitenfläche eine Naht, wo der neue Körper anliegt.
Für Voxelisierung und Lösung spielt das keine Rolle.

**Weitere Prüfungen in `_finish`:** Das Ergebnis muss genau einen Volumenkörper haben (Splitter unter 1e-6 des
Volumens werden verworfen), sonst kommt „Das Ergebnis zerfällt in n getrennte Körper – Wert zu groß?“. Außerdem muss
das Volumen positiv sein.

### Im Fenster (`GeometryEditDialog`)

* Zustand je Schritt (`self.states`, Rückgängig = letzten Zustand verwerfen):
  `parts` (Bauteil-Dicts), `faces` (FaceInfo, global nummeriert), `offsets` (erster globaler Flächenindex je Bauteil),
  `edges` (Kanten-Polylinien je Bauteil), `orig_map`, `changed`, `label`.
* `orig_map = {Index im Ausgangsmodell: [aktuelle globale Indizes]}`. Nach jeder Operation wird es über das `mapping`
  des geänderten Bauteils fortgeschrieben; Flächen anderer Bauteile behalten ihren lokalen Index, ihr globaler Index
  verschiebt sich nur um die geänderte Flächenzahl.
* `bc_orig`: je Randbedingung die Flächen im Ausgangsmodell (über `IsSame` der B-Rep-Flächen aus `face_entries`).
  `_bc_current(b)` liefert die aktuellen Flächen und ob eine davon verloren ging.
* Nur das geänderte Bauteil wird neu aufbereitet (`_make_state`), und darin **nur die geänderten Flächen**
  (`info["changed"]`). Unveränderte Flächen übernehmen Tessellierung und Kennwerte ihrer Vorgängerfläche
  (`part_faces(..., only=…, reuse=…)`). Abtastpunkte für den Flächenabgleich entstehen erst bei Bedarf
  (`FaceInfo.samples`, nur beim Übernehmen, wenn eine Randbedingung ihre Fläche verloren hat).
* Während des Bearbeitens hat das geänderte Bauteil kein Anzeige-Netz (`mesh = None`); das Fenster zeichnet aus den
  Flächen-Tessellierungen und den B-Rep-Kanten. Erst `_accept` erzeugt das Netz wie beim Import (`part_from_solid`).
* `state["volume"]`: Volumen des aktuellen Bauteils (vom Geometrieprozess); wird bei jeder Operation als
  `volume_old` mitgeschickt und am Ende als `p["volume"]` ans Hauptfenster übergeben
  (`MainWindow._cad_volume_and_extent` rechnet es dann nicht erneut).

### Übernehmen (`MainWindow._apply_geometry_edit`)

1. Je Randbedingung ein `BCTransfer`:
   * alle Flächen über die Historie gefunden → `auto`
   * Fläche verloren → Vorschlag über `match_face` aus dem Flächenabgleich ([16](16_modell_austausch.md)); mit
     Vorschlag `suggest`, ohne `delete`. Begründung „Fläche durch die Geometrieänderung entfernt“.
2. Gibt es nicht-automatische Fälle, erscheint der Prüfdialog `ModelSwapDialog` (Titel „Geometrie anpassen –
   Randbedingungen prüfen“, Knopf „Fertig – Geometrie übernehmen“). Abbrechen = nichts ändern.
3. Das geänderte Modell wird als STEP gespeichert:
   `%TEMP%\fem_geometrie_anpassung\<Modellname>_angepasst_<Datum_Uhrzeit>.stp` (mehrere Bauteile als Compound in
   unveränderter Reihenfolge). Beim nächsten „Projekt speichern“ wird es wie jedes Modell als `<Name>_model.stp` in den
   Projektordner kopiert ([12](12_projekt_speichern_laden.md)). Auch Varianten speichern ihre eigene Modellkopie.
4. Übernahme über `_apply_model_swap(..., voxelize=False, title="Geometrie angepasst")`: derselbe Weg wie beim
   Modell-Austausch (Einstellungen, Material, Kontakte und Werkstoffe je Bauteil bleiben erhalten; die Bauteilzahl ist
   unverändert). Mit `voxelize=False` wird **nicht** neu voxelisiert, `pitch` wird auf `None` gesetzt.
   Die Statusmeldung endet mit „Bitte 'Voxelnetz generieren' und neu lösen.“
5. **Rückgängig (ab v4.3.2, U2):** `_apply_model_swap` ist als Ganzes ein Schritt „Geometrie angepasst“ im Verlauf des
   Hauptfensters (Dekorator `geometrieschritt`, [34](34_ui.md) § Geometrieschritte). Der Zustand davor hält die alten
   B-Rep-Formen als Verweise (keine Datei je Schritt); Rückgängig stellt Bauteile, Flächen, Flächen-Hashes und
   Randbedingungszuordnung exakt wieder her (dieselben Objekte, keine Neusuche). Das Ergebnis wird verworfen, ein Voxelnetz nur
   neu erzeugt, wenn vorher eines da war; die Statuszeile sagt es. Höchstens 10 Geometrieschritte werden gehalten.

### Kontaktflächen wandern mit (KR1, v5.3.10)

Die von Hand gewählten Kontaktflächen (`contacts[i]["faces_a"/"faces_b"]`, Hashes) gehen durch dieselbe Zuordnung wie die
Randbedingungen. `MainWindow._kontakt_plaene` macht aus jeder Kontaktseite einen Pseudo-Plan (`BCTransfer.kontakt = (Kontakt, Seite)`,
`face_matching.kontakt_plaene_abgleich`): bei **Geometrie anpassen** über die Flächenhistorie (`result["orig_faces"]`, `result["orig_map"]`;
unversehrte Fläche → automatisch, verlorene → Vorschlag aus `match_face`), bei **Modell austauschen** über den Flächenabgleich (mit der
Gesamtbewegung). Unklare Seiten erscheinen im selben Zuordnungsdialog („Kontakt 1 (A ↔ B), Fläche an B“). Danach schreibt
`_kontaktflaechen_uebernehmen` die neuen Hashes. Ohne Zuordnung bleibt die Seite leer, `c["flaechen_fehlen"]` wird gesetzt und die
Prüfliste meldet „Fläche nach Geometrieänderung nicht gefunden – bitte neu wählen“ als Fehler. Ändert sich beim Austausch die
Bauteilzahl, gelten wie bisher die neu erkannten Kontakte. Rückgängig geht mit dem Geometrieschritt (Kontakte sind Teil des Schritts).

## Arbeitsprozess (`GeometryWorker`)

OCCT-Algorithmen können bei ungünstiger Geometrie sehr lange rechnen oder hängen und lassen sich im selben Prozess
nicht unterbrechen. Deshalb laufen alle Operationen in einem **eigenen Prozess**:

* `multiprocessing` mit `spawn`, ein dauerhafter Prozess (OCCT wird nur einmal geladen), Austausch über zwei Queues.
  Das Fenster startet ihn schon beim Öffnen (`start()`), damit die erste Operation nicht auf das Laden von OCCT wartet.
* Ein- und Ausgabe des Solids als **binäre** BRep-Datei ohne Triangulierung in einem temporären Ordner
  (`BinTools.Write_s/Read_s`; am Referenzhalterung-Teil 0,03 s statt 0,8 s für das Text-BRep mit Triangulierung). Dadurch rechnet
  jede Operation auf einer frischen Kopie; OCCT-Algorithmen verändern teilweise ihr Eingangsmodell (Toleranzen,
  Kurven), was bei wiederholten Operationen auf demselben Objekt falsche Ergebnisse gab.
* `submit(solid, op, params)` → `poll()` (nicht blockierend; das Fenster fragt alle 150 ms ab und zeigt die Laufzeit)
* Zeitlimit `TIMEOUT_S` = 120 s, danach wird der Prozess beendet („Abgebrochen: die Operation dauerte länger als
  120 s“). Knopf **Operation abbrechen** beendet ihn sofort. Der nächste Auftrag startet automatisch einen neuen
  Prozess.
* `shutdown()` beim Schließen des Fensters (Prozess beenden, temporären Ordner löschen)
* Fehler der Operationen sind `GeometryEditError` mit verständlicher Meldung; sie erscheinen im Fenster als
  „Nicht möglich: …“.

Für Tests und Skripte gibt es `run_operation(solid, op, params)` (direkt, ohne Prozess).

## Geschwindigkeit

Gemessen am Referenzhalterung-Teil (481 Flächen), offscreen ohne GPU:

| Schritt | v3.0.3 | v3.1 (CAD) | Maßnahme |
|---|---|---|---|
| Eine Operation (Aufdicken einer Ebene), gesamt | ~8–10 s | **2,2 s** | alles unten |
| davon Geometrieprozess | 4,8–6,8 s | 1,6 s | Boolesche Operation parallel (0,9 → 0,5 s), Glue beim Füllen von Bohrungen (→ 0,3 s); binärer Datenaustausch (0,8 → 0,03 s); Volumen einmal statt dreimal; `changed` ohne Flächeninhalte (−0,5 s) |
| davon Aktualisierung im Fenster | 2,2 s | 0,36 s | nur geänderte Flächen neu aufbereiten, Abtastpunkte bei Bedarf, kein STL-Netz während des Bearbeitens |
| Erste Operation zusätzlich | +3 s | ~0 s | Geometrieprozess beim Öffnen starten |
| Fenster öffnen | 2,0–2,4 s | 1,6–1,9 s | keine Abtastpunkte |
| Übernehmen ins Hauptfenster | 2,2–2,4 s | **0,6 s** | Bauteilvolumen nicht viermal neu berechnen (`p["volume"]`) |
| Defeaturing (Flächen löschen) | 4,4 s | 3,0 s | parallel |

Boolesche Operationen (`_boolean`): immer `SetRunParallel(True)`, Fuzzy 1e-5. **Glue Full** nur, wenn sich die
Körper garantiert nicht durchdringen (Füllkörper im Hohlraum einer Bohrung). Beim Aufdicken bewusst nicht: der
aufgedickte Körper kann Nachbarbereiche durchdringen (z. B. Boden einer Tasche), Glue lieferte dann falsche Ergebnisse.

## Erweitern

* **Neues Werkzeug:** Funktion `op_<name>(solid, …)` in `geometry_edit.py`, die `_finish(...)` aufruft (mit `expected`
  für bewusst ersetzte und `removed` für bewusst gelöschte Flächen), Eintrag in `OPERATIONS` und `OP_LABELS`; im
  Fenster einen Eintrag in `TOOLS`, eine Seite im `QStackedWidget` (`_build_ui`) und den Zweig in `_params`.
* Operationen bekommen nur das Solid eines Bauteils und lokale Indizes; Baugruppen behandelt das Fenster.
* Test ergänzen in `tests/test_geometry_edit.py`.

## Grenzen

* Aufdicken geht senkrecht zur Fläche; am Rand der Fläche entsteht eine Stufe (keine weiche Verrundung). Bei Bedarf
  danach mit „Radius hinzufügen“ verrunden.
* Mehrere nicht zusammenhängende Flächen werden einzeln aufgedickt; an konvexen gemeinsamen Kanten kann ein Spalt
  bleiben.
* Offset scheitert bei angrenzenden Freiformflächen (siehe Robustheit).
* Fläche teilen: Rechteck und Kreis nur auf ebenen Flächen; Linie ebenfalls (auf gekrümmten Flächen die Art „Ebene“
  wählen). Skizze: Rechteck liegt immer parallel zur Bezugskante (keine freie Drehung); Einrasten nur auf Ecken, Mitten,
  Kreismittelpunkte, Schwerpunkt und Kanten der **gewählten** Fläche (nicht auf Punkte fremder Flächen); Skizzenpunkte
  per Linksklick müssen auf der Flächenebene liegen (Sichtstrahl wird mit der Ebene geschnitten, verdeckende Teile
  zählen nicht). Eine Teilung wird nicht wieder zusammengeführt (kein `UnifySameDomain`, siehe oben); „Zuordnen“ fasst nur
  die Randbedingung zusammen, die Trennkanten bleiben im Modell und im Voxelnetz folgenlos.
* Defeaturing kann bei großen Merkmalen in Freiformflächen sehr lange rechnen (Zeitlimit greift).
* Beim Zylinderweg der Bohrungsverschiebung kann an schräg auslaufenden Enden ein kleiner Rest bleiben, weil die neue
  Bohrung um 0,5·r verlängert wird. Der Drehkörperweg setzt plane, zur Achse senkrechte Ränder voraus.
* Fasen und Radien: zu große Werte (größer als die angrenzenden Flächen) meldet OCCT als „nicht möglich“.
* Bauteile hinzufügen oder entfernen ist nicht vorgesehen (dafür „Modell austauschen“).
* Fläche drehen: nur ebene Flächen, Achse am Rand oder außerhalb der Fläche (nicht durch sie hindurch). Der Abtrag darf
  nicht tiefer gehen als das Bauteil (z. B. −20° an einer 100 mm langen, 10 mm dicken Platte → Meldung). Mit **Löchern in
  der gedrehten Fläche** scheitert OCCT bei größeren Winkeln und langen Hebeln mit „geometrisch ungültig“ (Platte
  100 × 40 × 10 mit Bohrung bei x = 20, Achse am linken Rand 70 mm entfernt: −10° geht, −15° nicht; ohne Loch bis −30°
  gerechnet; Achse am rechten Rand, 30 mm entfernt: +20° geht). Dann in kleineren Schritten drehen oder die Bohrung
  vorher löschen und danach neu bohren.
* Radienverlauf: nur linear zwischen zwei Werten; kein Verlauf auf geschlossenen Ketten; bei Ketten aus mehreren Kanten
  gilt R1/R2 für die Enden der ganzen Kette (nicht je Kante).
* Vorschau: kostet dieselbe Rechenzeit wie „Ausführen“ (Geometrieprozess und Aufbereitung des Zustands, siehe
  [Geschwindigkeit](#geschwindigkeit)); wird sie übernommen, entfällt die zweite Rechnung. Die Ergebnisform ist die
  Tessellierung der Flächen, kein STL-Netz.

Das angepasste Modell lässt sich über Exportieren → „Modell als STEP (CAD)“ jederzeit als STEP ausgeben (siehe [29 § 10](29_ergebnis_export.md)).
