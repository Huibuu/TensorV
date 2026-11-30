# 03 – Bedienung (Anwendersicht)

[← Hauptdokument](00_INDEX.md)

## Hilfe zu einzelnen Themen

Sie möchten …

* einen Bericht als PDF oder PowerPoint erstellen oder Daten und die Topologie-Form ausgeben: [Bericht und Export](04_bericht.md)
* dieselben Lasten mit mehreren Werkstoffen rechnen: [Materialstudie](05_materialstudie.md)
* Rückfragen, Dauer und Meldungen beim Rechnen verstehen: [Rechnen und Meldungen](06_exact_rechnen.md)
* Lagerreaktionen, Kontaktkräfte, Abspielen und Messen nutzen: [Ergebnisse](13_ergebnisanzeige.md)
* Lager und Lasten festlegen: [Randbedingungen](11_randbedingungen.md)
* Kontakt zwischen Bauteilen einstellen: [Kontakt](25_kontakt.md)
* eine Form durch Topologie-Optimierung finden: [Topologie](39_topologieoptimierung.md)

F1 öffnet die passende Seite, auch wenn die Maus über einem Knopf steht. Die geführte **Einführung** finden Sie im Menü Hilfe (?).

## Fensteraufbau

* **Kopfzeile und Band:** oben links der Schnellzugriff, daneben die sieben Reiter, rechts Modus, Einstellungen und Hilfe; darunter
  das Band mit den Knöpfen des gewählten Reiters, siehe unten.
* **Mitte:** die 3D-Ansicht. Während einer Berechnung erscheint hier das Fortschrittsfenster.
* **Rechts:** die Seitenleiste. In den Reitern 1–5 stehen hier Modellbaum und Eigenschaften, in den Reitern 6–7 die Auswahl
  „Ergebnis“, die Farbskala und die Ergebnisliste. Sie folgt dem Reiter oben.
* **Unten:** die Statusleiste mit der letzten Meldung; rechts Wert unter der Maus (nur Reiter Ergebnisse), Modus, Voxelzahl, letzte
  Rechnung, Grafikspeicher, Einheiten und Meldungsliste 🔔.

## Obere Leiste (ab v5.1.0 mit Reitern, Einzelheiten [34](34_ui.md) „Oberfläche v5“)

Der Ablauf steht als **sieben Reiter von links nach rechts**: 1 Geometrie › 2 Werkstoffe & Kontakte › 3 Lasten & Lager ›
4 Netz & Modus › 5 Rechnen › 6 Ergebnisse › 7 Bericht. ✓ = erledigt, der nächste sinnvolle Schritt ist hervorgehoben, der
gezeigte Reiter ist blau unterstrichen. Das Band darunter zeigt nur die Gruppen des gewählten Reiters (6–14 Knöpfe statt
20–22); Icon mit kurzem Text, der Tooltip erklärt „was – wann nötig“ und nennt das Kürzel.

**Reiter wechseln:** Klick auf den Reiter · **Pfeil links/rechts** (überall im Fenster, auch wenn die 3D-Ansicht den Fokus hat;
nicht in Eingabefeldern, Auswahllisten, Schiebern, Listen/Bäumen und offenen Menüs, dort gelten die Pfeile für das Element;
auf der Leiste zusätzlich Pos1/Ende = erster/letzter Reiter) · **Strg+1 … Strg+7** (direkt) · **Alt+Pfeil links/rechts** · **Strg+Tab / Strg+Umschalt+Tab**.
Ein Reiterwechsel ändert nichts am Modell; die Flächenauswahl bleibt (z. B. von „Lasten & Lager“ nach „Werkstoffe &
Kontakte“, um einen Kontakt zu den gewählten Flächen anzulegen).

| Reiter | Gruppen im Band | Dock rechts |
|---|---|---|
| 1 Geometrie | **Modell:** CAD importieren (Strg+I), Modell austauschen, Geometrie anpassen, Modell (STEP) · **Maße:** Messen (Pfeil: Art, Messungen löschen, Hüllquader) | Modellbaum, Eigenschaften |
| 2 Werkstoffe & Kontakte | **Werkstoff:** Werkstoff wählen, Temperatur (ΔT des im Baum gewählten Bauteils) · **Kontakte:** erkennen, anlegen, löschen | Modellbaum, Kurzinfo Werkstoff/Kontakte |
| 3 Lasten & Lager | **Randbedingungen:** Last, Lager, Schwerkraft, Löschen · **Wärme:** Wärme definieren, Umgebung (Luft) · **Lastfälle:** Lastfall hinzufügen/entfernen, Werkstoff je Lastfall, Materialstudie, Lastschritte | Modellbaum mit Lastfall-Spalten |
| 4 Netz & Modus | **Rapid:** Voreinstellung, Kante, Gesamt (Voxelzahl frei eintippen, z. B. „2,5 Mio“), Schätzung, **Voxelnetz generieren** (Strg+G), **Gitter ausrichten** · **Exact:** Einstellungen, Erweitert, Verfeinern aus Rapid, Vernetzen, Netz anzeigen, Größenfeld | Kurzinfo Netz |
| 5 Rechnen | **Rechnen** (Pfeil: ein Lastfall) · **Optimieren:** Topologie (nur Rapid) | Kurzinfo: Modellprüfung, letzte Rechnung, GPU |
| 6 Ergebnisse | **Anzeige:** Min / Max (M), Hauptspannungen, Animation (A), Netzlinien, Körper, GIF · **Auswerten:** Punkt-Inspektor, Pfad · **Exact:** Kraft-Weg, Rapid ↔ Exact · **Nachrechnen (Rapid):** Submodell, Konvergenzstudie · **Varianten:** Variante speichern, Vergleichen | Ergebnisart, Skala, Ergebnisliste |
| 7 Bericht | **Rechenbericht:** Bericht (PDF), Bericht anpassen, Bericht (PowerPoint) · **Daten:** Ergebnis (VTU), Knotenwerte (CSV), Messwerte (Excel), Modell (STEP) | wie 6 |

**Der Modellbaum zeigt je Reiter nur das Relevante (ab v5.2.0):** Geometrie nur die Bauteile; Werkstoffe & Kontakte je Bauteil seinen
Werkstoff und danach die Kontakte; Lasten & Lager je Bauteil Werkstoff, Lager und Lasten, danach Schwerkraft und Kontakte; Netz & Modus
Bauteile, Gitter und Voxelnetz; Rechnen alles. Statt Kästchen zeigt jeder Eintrag ein **Icon seiner Art** (Bauteil, Werkstoff, Lager,
Kraft, Druck, Moment, Kontakt …): farbig = sichtbar bzw. aktiv, **grau und durchgestrichen = aus**; ein Klick auf das Icon schaltet
um. „Neues Projekt“ fragt bei ungespeicherten Änderungen, ob gespeichert werden soll (Doku 12).

**Immer sichtbar:** der grüne Knopf **Rechnen** (F5; Pfeil: ein Lastfall) oben rechts – die Berechnung startet aus jedem Reiter; Schnellzugriff links oben (Neu Strg+N, Öffnen Strg+O mit Pfeil „zuletzt geöffnet“, Speichern Strg+S,
**Rückgängig** Strg+Z, **Wiederholen** Strg+Y oder Strg+Umschalt+Z, beide mit Pfeil = Verlauf); rechts der **Modus
„Rapid | Exact“**, Einstellungen (Theme hell/dunkel – die Wahl bleibt nach einem Neustart –, Hintergrund, Einheiten,
Tastenkürzel, Farbskala, PowerPoint-Vorlage), Hilfe (Menü mit Anleitung F1, Einführung, Begriffe, Systemprüfung, Fehlerbericht,
Protokoll, Rechenkern einrichten, Über); am rechten Bandende die Gruppe **Ansicht**: Deckkraft (Menü), Messen, Schnitt (S),
Schnitt bearbeiten (Esc blendet das Werkzeug aus), Parallelansicht, Explosion, Bild speichern (Strg+P).

Die Schwerkraft ist ab v3.8.0 eine Last im Modellbaum (Knopf „Schwerkraft“, ohne Flächenwahl), nicht mehr in der
Leiste.

### Rückgängig und Wiederholen (ab v4.3.1, U1)

Jede Änderung am Modell lässt sich zurücknehmen und wiederholen: Randbedingungen anlegen, ändern, löschen, aktivieren
und deaktivieren (Haken im Baum), Kontakte, Werkstoffe (alle Bauteile und je Bauteil), Schwerkraft, die Lastfall-Tabelle
(Werte, Spalten, Namen), Bauteilfarbe und -name und die Drehachse der Verdrehung. Der Knopf zeigt im Tooltip, was
rückgängig gemacht würde („Randbedingung geändert: Kraft [Vektor …]“); der Pfeil daneben öffnet den **Verlauf** mit den
letzten 15 Schritten – ein Klick macht diesen und alle jüngeren Schritte rückgängig. Es gibt höchstens 50 Schritte.

* **Strg+Z / Strg+Y** (zusätzlich Strg+Umschalt+Z) wirken nicht in Eingabefeldern; dort gilt das Rückgängig des Feldes.
* Ein vorhandenes **Ergebnis bleibt erhalten** und trägt das gelbe Band „Ergebnis veraltet“, weil das Modell wieder ein
  anderes ist als beim Rechnen. Geht man bis zu dem Modellzustand zurück (oder vor), für den gerechnet wurde, verschwindet das
  Band wieder: das Ergebnis gilt dann ohne neue Rechnung (ab v4.3.2, U2).
* **Geometrieschritte** (ab v4.3.2, U2): Geometrie anpassen, Modell austauschen, Gitter ausrichten, Topologie-Form übernehmen
  und Original-Modell wiederherstellen sind je ein Schritt im Verlauf. Rückgängig stellt Bauteile, Flächen, Randbedingungen und
  Gitterausrichtung wieder her; war ein Voxelnetz da, wird es neu erzeugt, ein Ergebnis zur anderen Geometrie ist verworfen –
  beides steht in der Statuszeile. Es werden höchstens 10 Geometrieschritte gehalten (Speicher); ältere verfallen mit Hinweis.
* Das Sternchen im Fenstertitel verschwindet, wenn man bis zum gespeicherten Stand zurückgeht. Speichern nach dem
  Rückgängig ergibt dieselbe Projektdatei wie vor der Änderung.
* **Grenzen:** Laden, „Neu“ und CAD-Import leeren den Verlauf. Während einer Berechnung ist Rückgängig gesperrt.

### Rechenbericht als PDF (ab v4.3.2, D2)

Reiter **Bericht → Bericht (PDF)** (nach einer gültigen Rechnung): Dateiname wählen, ein Fortschrittsfenster zeigt die Bilder, am Ende
steht „Rechenbericht gespeichert … (n Seiten, t s)“ in der Statuszeile. Neben der PDF liegt `<Name>.html` mit eingebetteten Bildern. Inhalt
(Abschnitte 1–5): Systembeschreibung (Bauteile, Werkstoffe, Netz, Kontakte), Randbedingungen mit je einem Bild je Art, Ergebnisse (Bilder,
Maxima mit Ort, Lagerreaktionen, Kräftebilanz), Nachweis (Auslastung und Sicherheit je Bauteil, Formel mit eingesetzten Zahlen),
Verlässlichkeit (Hinweise, Konvergenzstudie, Grenzen, Validierungsstand, Formeln, Haftungsausschluss). Alle Zahlen im gewählten
Einheitensystem. Ist das Ergebnis veraltet (gelbes Band) oder fehlt es, erscheint eine Meldung und es wird nichts geschrieben. Die
3D-Ansicht bleibt dabei unverändert. Bei **mehreren Lastfällen** gilt der Bericht für den angezeigten Lastfall (Tabelle mit „Lastfall“ und „wirkt hier“, Bilder nur mit den wirkenden Lasten); für jeden Lastfall umschalten und erneut exportieren. Dieselben Inhalte gibt es als
PowerPoint. Näheres: [Bericht und Export](04_bericht.md).

## Einheiten (ab v4.2.27, F16)

Seit v4.3.0 (B1) unter **Einstellungen → Einheiten …** (der Knopf in der Gruppe Projekt entfällt; die Statuszeile zeigt rechts das aktive System): je eine Auswahl für Länge (mm | m), Kraft (N | kN), Spannung (MPa | GPa) und Moment
(Nm | Nmm), dazu die Vorgaben „Standard (mm, N, MPa, Nm)“ und „Meter-System (m, kN, GPa, Nm)“. Gerechnet und gespeichert wird immer in
mm, N, MPa; das gewählte System wird mit dem Projekt gespeichert (alte Projekte = Standard).

* **Eingaben** zeigen ihre Einheit im Namen und rechnen in die interne Einheit um: Lastdialog und Eigenschaftsformular (Kraft,
  Druck, Drehmoment, Verschiebung; die Lastart-Liste zeigt „Kraft Normal (kN)“, gespeichert wird der unveränderte Typtext),
  Kraftangriffspunkt und Moment, Bettung (Dicke, c, E der Werkstoffe), Fernpunkt/Gelenkpunkt, Lastfalltabelle (Zellen und Tooltip), Material
  (E, Re, Rm, Dichte), Topologie (zulässige Spannung, kleinste/größte Wandstärke), Kontakt (Suchabstand, Berührung bis),
  Submodell-Kasten, Bezugspunkt der Verdrehung.
* **Anzeigen**: Beschriftung der Randbedingungen im Baum, Ergebnisart (Gruppe „Spannung (GPa)“), **Farbskala** und Skalenfelder,
  Min/Max-Fähnchen, Mausanzeige und Punkt-Inspektor, Pfaddiagramm (Achsen), Ampel zur Streckgrenze, Schnittkräfte,
  Lagerreaktionen und Kräftebilanz, Topologie- und Kontaktzusammenfassung, Statuszeile.
* **Ab v4.2.28 (R2, O6) ebenfalls im gewählten System:** CSV-Export (Spaltenköpfe mit Einheit, Werte umgerechnet), Pfad-CSV
  (Hauptfenster und Vergleich), Vergleichsfenster (Auswahl „Spannung Von-Mises (GPa)“, Farbskala, Differenzbild, Schnitt, Pfad),
  Messliste im Setup und Hüllquader (m mit sechs statt drei Nachkommastellen), Hinweise zum Ergebnis und Modellprüfung.
* **Nicht umgerechnet (bleiben in mm, N, MPa):** die **VTU** (Koordinaten tragen dort keine Einheit; die Feldnamen nennen
  sie, z. B. „Spannung Von-Mises (MPa)“), das Protokoll und die Python-Schnittstelle (`fem_api`, Kommandozeile). Das
  Fortschrittsfenster zeigt nur einheitenlose Größen (rel. Residuum, relative Nachgiebigkeit) und Zeiten – nichts zu
  übersetzen. Im Standardsystem sind alle Dateien und Texte unverändert.
* Beim Wechsel mit geöffnetem Ergebnis wird nur die Darstellung neu aufgebaut (die Ergebnisfläche bleibt im Cache). Eine
  manuelle Skala wird dabei ausgeschaltet, ihre Zahlen gälten sonst in der alten Einheit.

## Typischer Ablauf

1. **CAD importieren** → STEP wählen. Jedes Solid wird ein Bauteil (`Bauteil_1`, …), grau mit Kanten dargestellt.
   **STL/OBJ** (ab v4.2.19): Ebenen, Zylinder, Kugeln, Kegel und Tori werden im Dreiecksnetz erkannt und als echte
   CAD-Flächen übernommen (Bohrung = ein Zylinder, wählbar wie bei STEP). Das Ergebnis wird als
   „`<Name>_aus_stl.step`“ neben der Netzdatei gespeichert und ab dann wie eine STEP-Datei benutzt (Projekt, Modell
   austauschen). Große Netze brauchen Minuten (Fortschrittsfenster mit „Abbrechen“). Danach zeigt ein Bericht die
   Flächen je Typ; nicht erkannte Bereiche (Freiform) bestehen aus ebenen Facetten. Erkannte Flächen lassen sich in
   „Geometrie anpassen“ teilen und zusammenfügen. Das Netz muss geschlossen sein (sonst Meldung mit der Zahl der
   **Vorschau (ab v4.2.20):** vor der Übernahme öffnet sich ein Fenster mit den erkannten Flächen (Farbe je Typ, schwarze
   Grenzlinien, rot = Restfläche, gelb = gewählt). Klick in die Ansicht oder in die Liste wählt ein Gebiet (Strg/Umschalt
   für mehrere). „Zusammenfügen“ vereint aneinandergrenzende Gebiete (gleicher Typ: neu angepasst, sonst Restfläche),
   „Als Restfläche“ baut ein Gebiet aus ebenen Facetten, „Rückgängig“ nimmt zurück. Toleranz (automatisch oder in mm),
   Normalenwinkel und „Netz ist verrauscht“ (für Scans) werden mit „Neu erkennen“ angewandt. „Übernehmen“ baut das Bauteil,
   „Abbrechen“ lädt nichts. Im Modellbaum steht danach „aus STL, n Flächen erkannt, m Restflächen“.
   freien Kanten); mehrere Körper in einer Datei werden mehrere Bauteile. Details:
   [20](20_geometrie_import_voxelisierung.md) § Umsetzung (PX3).
2. **Flächen wählen** (seit v4.3.0): **Linksklick** auf eine Fläche (ohne Ziehen); ein zweiter Klick auf eine gewählte Fläche wählt sie ab,
   Strg+Klick erweitert die Auswahl (liegen an der Klickstelle Flächen zweier Bauteile übereinander, z. B. Stange in Bohrung, wählt ein
   zweiter Klick an derselben Stelle die andere Fläche dazu, ein dritter nimmt beide heraus; die Statuszeile sagt es), **Doppelklick** wählt die Flächenkette (tangentiale Rundungen gleichen Radius). Rechtsklick öffnet
   das Menü „Lager/Kraft/Druck hier“. Gewählte Flächen sind orange. Beim Überfahren werden Flächen hervorgehoben (Hover, gedrosselt auf 40 ms Ruhe).
3. **Last** oder **Lager** (Reiter „Lasten & Lager“, Band) → schwebendes Bedienfenster (seit v5.3.52/BF2, nicht modal; Doku 34 „Formular-Bedienfenster“): das Fenster
   öffnet zuerst, die Flächen werden danach im 3D-Bild angeklickt (Auswahlzeile „Flächen: 2 gewählt“, Pfeil-/Kugel-Vorschau), „OK“ legt an und schließt, „Anwenden“
   legt an und lässt das Fenster für die nächste Fläche offen → Randbedingung erscheint farbig (rot = Kraft/Verschiebung, grün = Lager)
   und im Baum. Doppelklick (oder Enter) auf den Baumeintrag öffnet sein Fenster zum Ändern; ein Klick zeigt die Eigenschaften unter dem Baum (ebenfalls mit „Anwenden“); Rechtsklick → Löschen.
   Die **angeklickte Randbedingung wird gelb** (Flächen und Pfeile, dicke Kanten), alle übrigen werden blass – so sind
   z.B. mehrere Symmetrie-Lager eindeutig zuzuordnen. Andere Auswahl, Auswahl aufheben oder Wechsel zwischen Setup und Ergebnissen stellt die
   normalen Farben wieder her. Ebenso werden beim Anklicken eines Kontakts bzw. Bauteils die Bauteile farbig gezeigt.
4. **Werkstoff wählen** (Reiter „Werkstoffe & Kontakte“; Datenbank Metalle/Kunststoffe oder manuell: E [MPa], ν, ρ [g/cm³], optional Streckgrenze
   Re/Rp0,2 [MPa] – die Liste füllt typische Mindestwerte vor, leer = keine Prüfung; spröde Werkstoffe wie Grauguss:
   Haken „Spröder Werkstoff“, Zugfestigkeit Rm, Bewertung nach der größten Hauptspannung; „Als eigenen Werkstoff
   speichern …“ legt ihn in der Benutzerbibliothek ab; **Wärmeausdehnung α** [10⁻⁶/K], nur für die Wärmedehnung nötig,
   die Liste füllt sie vor). Baugruppe: „Gilt für“
   alle Bauteile oder ein einzelnes Bauteil (auch über den Bauteil-Eintrag im Baum).
4b. **Temperaturänderung ΔT** (Wärmedehnung, ab v4.3.2, [47](47_waermedehnung.md)): Bauteil im Baum anklicken → Feld
   „Temperaturänderung ΔT (K)“ (Enter übernimmt, 0 entfernt) oder Rechtsklick auf das Bauteil → **Temperatur ändern …** oder Band „Temperatur“ (Bauteil vorher im Baum anklicken).
   Im Baum erscheint die Zeile „Temperatur [ΔT = … K (Bauteil)]“ (Haken = aktiv, Rechtsklick → Löschen, Rückgängig geht);
   in der Lastfalltabelle steht ΔT je Lastfall als Zahl in K (0 = aus). Das Bauteil dehnt sich um α·ΔT; behinderte Dehnung
   macht Spannung. Ohne α im Werkstoff meldet die Modellprüfung einen Fehler, ohne Lager einen Hinweis (freie Dehnung).
4c. **Lastschritte** (ab v4.3.2, L3, [48](48_lastschritte.md)): erst Anziehen, dann Betriebslast. Ohne Eingabe rechnet das
   Programm **eine** Rechnung in einem Schritt; sobald es eine Schraubenvorspannung **und** eine Last gibt, sind es von selbst
   zwei Schritte (Schraube Schritt 1, Last im letzten Schritt) – das gilt auch für alte Projekte. Band-Knopf **Lastschritte**
   im Reiter „Lasten & Lager“ (oder Rechtsklick auf eine Last → *Lastschritte …*) öffnet die **Schritt-Tabelle**: Zeile =
   Randbedingung (Last, vorgegebene Verschiebung, Temperaturänderung, Schwerkraft, Schraubenvorspannung), Spalte = Schritt.
   *Lasten:* Faktor je Schritt (Wert im Lastfall × Faktor, 0 = aus); eine Zahl tippen macht die Zeile zur Eingabe, **graue
   Kursivschrift** zeigt den Standard (0 vor dem letzten, 1 im letzten Schritt). *Schraube:* Klick auf die Spalte, in der sie
   angezogen wird („● Anziehen“; davor „–“ spannungslos, danach „eingefroren“: die Kraft folgt der Steifigkeit). **+ Schritt /
   − Schritt** hängen eine Spalte an bzw. nehmen die letzte weg (nur wenn nichts sie braucht), **Zeile auf Standard / Alle auf
   Standard** verwerfen Eingaben (*Zeile auf Standard* nur die gewählte Zeile, die Schrittzahl bleibt; *Alle auf Standard* fragt vorher;
   Standard = Last wirkt erst im letzten Schritt voll, davor 0), ändert man einen Schritt, fragt das Fenster, ob die übrigen
   Schritte gleichmäßig verteilt werden sollen, **Übernehmen** schreibt sie (Ergebnis veraltet, ein Schritt im Verlauf *Rückgängig*; im Baum
   steht z. B. „[Anziehen in Schritt 1]“ bzw. „[Schritte 0,5 → 1]“). Lager gelten in allen Schritten. Jeder Lastfall rechnet
   seine ganze Schrittfolge. Topologie-Optimierung weist Schritte ab, das Submodell rechnet einen Schritt (aus dem letzten).
4a. **Kontakte** (Baugruppe): werden beim Import erkannt (Standard „Verbund“) und stehen im Baum. Anklicken → Bauteile
   farbig, Art (Verbund / Ohne Abheben / Reibungsfrei / Reibung), μ, Suchabstand, „Berührung bis“. Reiter „Werkstoffe & Kontakte“: **Kontakte erkennen**, **Kontakt anlegen**
   (mit Flächen zweier Bauteile; ohne Auswahl wird automatisch erkannt), **Kontakt löschen** (im Baum gewählt; mehrere mit Strg/Umschalt). Jeder Kontakt steht im Baum unter beiden Bauteilen. **Bauteil löschen:** Bauteil im Baum
   wählen → Entf oder Rechtsklick „Bauteil löschen …“ (mehrere mit Strg/Umschalt); eine Rückfrage nennt, was mit verschwindet; Strg + Z nimmt es zurück. Details [25](25_kontakt.md).
5. **Auflösung**: Preset (Ziel-Voxelzahl 0,1/0,3/1/2,5/5 Mio.) setzt die Kanten-Auflösung; manuell änderbar.
6. Reiter „Netz & Modus“: **Voxelnetz generieren** → blaues Voxelnetz, CAD wird ausgeblendet. Haben Wände weniger als 3 Voxel über die
   Dicke, nennt die Statuszeile den Anteil und eine Kantenlänge, ab der die Spannungen dort verlässlich sind.
7. Reiter „Rechnen“: **Rechnen** (F5) → Fortschrittsfenster (Phasen, Konvergenzdiagramm, Knopf „Rechnung abbrechen“ – danach bleibt kein
   Ergebnis zurück), danach automatisch der Reiter **Ergebnisse**.
8. **Ergebnisse**: Ergebnisart wählen (28 Größen, mit Kontakt zusätzlich die Gruppe „Kontakt“, dazu „Lagerreaktionen“; Kontaktkräfte
   im Auswertungsbaum), Verformungsskalierung (0 = unverformt), Deckkraft, „Ergebnis auf
   CAD-Oberfläche“ (glatt; aus = Voxelhülle), manuelle Farbskala, **Punkt-Inspektor** (Rechtsklick setzt Messpunkt mit Wert).
   **Hinweise zum Ergebnis** im Auswertungsbaum (⚠ Warnung / ℹ Hinweis): Maximum an einer scharfen Innenkante, an einem
   Lagerrand oder unter einer Punktlast (mit dem Maximum außerhalb dieser Stellen), Streckgrenze überschritten, große
   Verformung, schmale Kontaktzone. Die Stellen sind in der Ansicht orange markiert; Anklicken hebt sie gelb hervor und
   zeigt den Text in der Statuszeile. Kontaktdruck zusätzlich **roh** (ungeglättet) wählbar. Details [32](32_warnungen.md).
   **Lastschritte** (ab v4.3.2, L3): hat die Rechnung mehr als einen Schritt, erscheint unter „Lastfall“ die Auswahl
   **Schritt k von N** (Standard der letzte). Sie schaltet Felder, Kontaktstatus, Schraubenkräfte und Lagerreaktionen auf
   das Ergebnis dieses Schritts um (ohne neu zu rechnen); zusammen mit der Lastfall-Auswahl ergibt sich *Lastfall × Schritt*
   (der gewählte Schritt bleibt beim Wechsel des Lastfalls). Berichte und Varianten gelten für das angezeigte Ergebnis; die
   Python-Schnittstelle liefert immer den letzten Schritt, frühere über `Ergebnis.schritt(k)`.
9. **Speichern**: Speichern (Strg+S) fragt bei vorhandenem Ergebnis: Nur Projekt / Nur Ergebnis / Beides.
10. **Vergleichen**: Knopf „Vergleichen“ → bis zu 4 Varianten nebeneinander, so genau wie die Hauptansicht;
    „Schnitt“ und „Schnitt bearbeiten“ wie im Hauptfenster, Min/Max-Fähnchen je Ansicht: das Werkzeug erscheint in jeder
    Ansicht (Pfeile = verschieben, Bögen = drehen, Strg = Raster) und schneidet alle Ansichten an derselben Ebene
    ([15](15_varianten_vergleich.md)).

## Maus und Tastatur in der 3D-Ansicht

| Aktion | Wirkung |
|---|---|
| Linksklick (Setup) | Fläche wählen; zweiter Klick wählt ab, Strg erweitert, Doppelklick = Flächenkette |
| Linke Maustaste ziehen | Drehen (Trackball-Kamera); auf einem Griff des Schnitt-Werkzeugs: Ebene verschieben/drehen |
| Mittlere Maustaste / Shift+Links | Verschieben |
| Mausrad | Zoom |
| Rechtsklick (Setup) | Fläche wählen und Menü „Lager/Kraft/Druck hier“ (Strg = Mehrfachauswahl) |
| Klick (Auswertung, Punkt-Inspektor an) | Messpunkt mit Wert der aktuellen Ergebnisart (links wie rechts) |
| Klick bei aktivem Messen/Pfad | Punkt wählen (rastet an Ecken, Mitten, Kanten ein; links wie rechts) |
| Strg beim Ziehen eines Werkzeug-Griffs | Raster: 15° bzw. runde Verschiebeschritte |
| Entf (im Modellbaum) | ausgewählte Randbedingung bzw. Schwerkraft löschen |
| Strg+N/O/S/I/G/P, F5, S, M | Neu, Öffnen, Speichern, Import, Netz, Screenshot, Lösen, Schnitt, Min/Max ([34](34_ui.md) § 7) |
| Strg+Z, Strg+Y (Strg+Umschalt+Z) | Rückgängig, Wiederholen am Modell (nicht in Eingabefeldern) |

Der Rechtsklick-Zoom von VTK ist absichtlich deaktiviert (`CustomStyle`, siehe [10](10_main_window.md)).

## Schnittansicht

**Schnitt** (Taste S) schneidet CAD, Voxelnetz, Randbedingungen und Ergebnisse an einer Ebene. Das Werkzeug
(3 Pfeile = verschieben, 3 Bögen = drehen) erscheint in der Modellmitte. „Schnitt bearbeiten“ blendet das
Werkzeug aus/ein, ohne den Schnitt aufzuheben. Behalten wird die Seite, in die der blaue Pfeil (Normale) zeigt.
Details: [14](14_schnittansicht.md).

## Varianten, Modell-Austausch, Geometrie anpassen

* **Variante speichern** (Reiter „Ergebnisse“) legt das aktuelle Ergebnis samt Modell und Aufbau als Variante unter
  `<Projekt>\varianten\` ab (Projekt muss gespeichert sein, sonst Rückfrage). Siehe [15](15_varianten_vergleich.md).
* **Modell austauschen** (Setup) lädt eine neue STEP-Version und überträgt die Randbedingungen; unklare Fälle werden
  in einem Prüfdialog nebeneinander gezeigt. Siehe [16](16_modell_austausch.md).
* **Geometrie anpassen** (Setup) öffnet ein Fenster für kleine CAD-Änderungen: aufdicken/abtragen, Bohrung
  verschieben, Durchmesser ändern, Flächen löschen, Radien und Fasen hinzufügen, Offset. Teilflächen (z. B. Hälften
  einer Bohrung oder Fase) werden automatisch mitgewählt, „Bohrung verschieben“ nimmt Fasen und Senkungen mit.
  Die Randbedingungen wandern mit.
  Nach „Übernehmen“ sind Voxelnetz und Ergebnisse verworfen; danach „Voxelnetz generieren“ und „Rechnen“.
  Siehe [18](18_geometrie_anpassen.md).

## Einstellungen (⚙)

Hintergrundfarbe (weiß/schwarz) und Theme (hell/dunkel). Theme hell schaltet automatisch weißen Hintergrund, dunkel
schwarzen. Das Vergleichsfenster übernimmt beides. Siehe [17](17_screenshot_fortschritt_einstellungen.md).

Seit v5.3.12 (EW1) gibt es ein eigenes Menü **Hilfe (?)** neben den Einstellungen: Bedienungsanleitung (F1), **Einführung anzeigen** ▸ (siehe unten „Einführung für Einsteiger“), Begriffe, Systemprüfung, Fehlerbericht speichern, Protokoll öffnen, Rechenkern einrichten, Über TensorV und Lizenzen. Die Einstellungen behalten Theme, Hintergrund, Einheiten, Tastenkürzel, Ansicht zurück/wiederholen, Farbskala und PowerPoint-Vorlage.

## Einführung für Einsteiger (ab v5.1.0, EL1)

Beim **ersten Programmstart** öffnet sich eine geführte Einführung: Der beschriebene Bereich bleibt hell, alles andere ist abgedunkelt,
dazu ein kurzer Text. „Weiter“ (Pfeil rechts), „Zurück“ (Pfeil links), „Beenden“ (Esc). Sie läuft durch die sieben Reiter und erklärt
die beiden Rechenarten Schnell und Präzise samt Moduswechsel, den STL-Import, „Geometrie anpassen“ und das Vergleichsfenster. Danach erscheint sie nicht mehr von selbst; der Zustand liegt in den
Einstellungen des Programms, nicht im Projekt.

Jederzeit erneut: **Hilfe (?) → Einführung anzeigen**:

* *Erststart (komplette Einführung)*, *Reiter-Führung*, *Modus-Erklärung*, *Vergleich* (Vergleichsfenster, Rapid ↔ Exact),
  *CAD-Fenster* (STL-Import und Geometrie anpassen)
* *Beispiel (Kragbalken)*, *Temperatur* (Kühlkörper) und *Kontakt mit Reibung* (Schnapphaken): fertige Beispiele mit gespeicherter
  Rechnung, es wird nichts neu gerechnet
* *Bedienung und Arbeitsweise*: Maus, Vorgehen von grob nach fein, Warnungen, Netzgüte, Dokumentation
* *Mitmach-Führung am Kragbalken* (komplett oder in drei Teilen): Sie führen die Aufgaben selbst aus, „Weiter“ wird frei, sobald das
  Programm sie erkennt; „Überspringen“ geht immer

## Modus Exact (ab v5.1.0, PR7)

Oben rechts wählt „Rapid | Exact“ die Rechenart. **Rapid** ist die Voxelrechnung auf der GPU (für Entwürfe und
Vergleiche), **Exact** rechnet auf einem Tetraedernetz mit CalculiX (genaue Spannungen an Kerben, Plastizität, große Verformungen).
Typischer Ablauf: im Modus Rapid ein paar Varianten rechnen, dann auf **Exact** wechseln (das Programm springt direkt zum
Reiter „Netz & Modus“; Submodell, Konvergenzstudie und Topologie gibt es nur im Modus Rapid). Alle Eingaben (Lasten, Lager,
Werkstoffe, Kontakte, Lastfälle, Lastschritte) gelten unverändert. Rückfragen und Meldungen: [Rechnen und Meldungen](06_exact_rechnen.md).

1. Reiter 4 „Netz & Modus“ → **Einstellungen**: Feinheit Grob/Mittel/Fein, Genauigkeit (Regler „nur Spitzen genau … überall genau“),
   Obergrenze, große Verformungen. Der Voranschlag zeigt Freiheitsgrade, Zeit und Speicher.
2. **Verfeinern aus Rapid** (an): das Netz wird dort fein, wo das Rapid-Ergebnis Spitzen zeigt, sonst grob – das spart Rechenzeit.
3. **Vernetzen**: das Netz wird erzeugt (ohne zu rechnen); Elementzahl und Netzgüte erscheinen unter dem Bild und in der
   Meldungsleiste (🔔). **Netz anzeigen** und **Größenfeld** zeigen es im Bild, beide aus = normales Modell. Das Netz wird beim
   Rechnen wiederverwendet, solange sich nichts geändert hat.
4. **Rechnen** (F5): das große Fortschrittsfenster zeigt Phase, Lastschritt, Restzeit, Residuum und Dauer je Schritt. Während der
   Rechnung sind die Eingaben gesperrt; **Rechnung abbrechen** beendet sofort.
5. Das Ergebnis steht im Reiter „Ergebnisse“; ein Klick auf „Rapid“ zeigt wieder das Voxelergebnis.

Fehlt CalculiX oder Gmsh, nennt das Programm die Installation; was im Präzisionsmodus noch nicht geht, steht vor der Rechnung in einer Liste.
Einzelheiten: [51](51_praezisionsrechnung.md) § 9, [34](34_ui.md) § 7.


## TensorV: Name, Rapid und Exact, neue Bedienhilfen (UX1, ab 02.11.2026)

* **Name:** Das Programm heißt **TensorV**. Die beiden Rechenarten heißen **Rapid** (früher „Schnell“: Voxel, GPU) und **Exact** (früher
  „Präzise“: Tetraeder, CalculiX). Ältere Abschnitte dieser Anleitung sagen noch Schnell / Präzise – gleichbedeutend.
* **Startbild und Symbol:** Beim Start erscheint das Logo, bis das Hauptfenster steht; es ist auch das Fenstersymbol und steht auf der Startseite.
* **Vor dem Rechnen** erscheint eine **Prüfliste**, wenn etwas fehlt oder auffällt (keine Lager, keine Last, Kontakt ohne Fläche, zu großer
  Suchabstand, Netz zu fein). „Zeigen“ springt an die Stelle, „Beheben“ erledigt den sicheren Handgriff, „Trotzdem rechnen“ rechnet.
  Gibt es noch kein Voxelnetz, entsteht es beim Rechnen von selbst.
* **Ergebnis:** Nach der Rechnung steht oben in der Ergebnisliste (rechts) eine Zusammenfassung mit Ampel, größter Spannung, kleinster Sicherheit,
  größter Verschiebung und Rechenzeit sowie den Hinweisen; bei Kontakt oder Kerbe auch „Exact lohnt sich hier“. „Liste groß“ steht über der Liste.
  Es gibt kein Meldungsfenster „ausreichend sicher“ mehr.
* **Lastdialog:** Unter der Lastart steht die Richtung der Last in Worten; „Kraft Normal“ wirkt senkrecht zur Fläche (Zug/Druck), für eine
  Last quer zum Bauteil „Kraftkomponenten“ wählen (bis v5.3.67 „Kraft Vektor“). Kraft und Verschiebung auf derselben Fläche: Rückfrage.
* **Menüs Lager und Last (ab v5.3.45, LG2):** Das Lagermenü hat fünf Einträge – Fest · Gleitend/Symmetrie · Zylindrisch · Elastisch gebettet ·
  **Fernpunkt / Gelenk**; das Kraftmenü zwölf – Kraft senkrecht · Kraft Vektor · Druck · Drehmoment · Verschiebung senkrecht ·
  Verschiebung Vektor · Schraubenvorspannung · Lagerlast · **Fernpunkt-Last** · Punktlast · Kantenlast · Kraft Betrag + Richtung (zusammen 17
  statt 20; keine Lagerung ist auf zwei Wegen anlegbar). Ein Gelenk ist ein **Fernpunkt** mit der Vorlage oben im Fenster: **Kugelgelenk**
  (Punkt fest, Drehung frei), **Scharnier um Achse** (z. B. Bolzen in einer Bohrung; Achse aus der Bohrung, einer geraden Kante, zwei Punkten oder
  als x/y/z) oder **frei wählen** (sechs Richtungen einzeln). Die **Fernpunkt-Last** ersetzt „Starre Kopplung“ und „Remote-Kraft“ (Kraft und
  Moment an einem Punkt, Anbindung starr oder nachgiebig). Baumtexte sind kurz („Gelenk (Achse)“, „Fernpunkt-Last 2000 N“); die Einzelheiten
  zeigt der Hinweis beim Überfahren des Baumeintrags. **Alte Projekte** mit Gelenk, Starrer Kopplung oder Remote-Kraft laden als Fernpunkt bzw.
  Fernpunkt-Last mit einer einmaligen Meldung („Ergebnis unverändert“); beim nächsten Speichern steht dort die neue Form. Einzelheiten: [11](11_randbedingungen.md).
* **Werkstoff:** „Schnellwahl“ mit Suche, ★ Favoriten und ⟲ zuletzt benutzt.
* **Einstellungen (⚙):** Farbskala der Ergebnisse (auch farbenblind-tauglich: Viridis, Cividis; der Schriftgrößenregler ist seit v5.3.68 entfernt, N51), „Ansicht zurück/wiederholen“
  (Strg+Alt+Z / Strg+Alt+Y für Kamera, Größe und Farbstufen), „Begriffe …“ (Lastfall, Lastschritt, Inkrement, Iteration, Durchlauf, Residuum).
* **Exact-Netz:** Knopf „Erweitert“ öffnet die erweiterten Netzeinstellungen direkt. Rechtsklick auf eine gewählte Fläche: auch „Kontaktfläche …“ und
  „Netz hier feiner …“.
* **Bericht:** öffnet sich nach dem Erstellen von selbst.

## Seitenleiste, Titel, Auswahl (ab v5.3.13, UI1)
* **Seitenleiste:** Der Inhalt passt sich der Leistenbreite an, es gibt keine waagrechte Rollleiste mehr; lange Texte brechen um, lange Knopftexte werden gekürzt (voller Text im Tooltip).
* **Fensterüberschrift:** „<Projekt> – TensorV“ (Exact: „… – TensorV – Exact (Tetraeder)“), neues Projekt „Unbenannt“, `*` bei ungespeicherten Änderungen. Nach dem Speichern erscheint zusätzlich ca. 2 s lang eine grüne Meldung unten im Bild.
* **Bauteil anklicken** zeigt Außenmaße x/y/z, Volumen und Masse. **Esc** hebt jede Auswahl auf (3D-Bild und Baum).
* **Modell (STEP)** gibt es jetzt auch im Reiter 1 Geometrie (Gruppe Modell), nicht nur im Reiter Bericht.
* **Kontakt gewählt:** nur die Kontaktflächen leuchten (Seite A kräftig blau, Seite B kräftig rot), die Bauteile sind grau. Ausgewählter Körper: Umriss weiß (dunkler Hintergrund) bzw. schwarz (heller Hintergrund).
* **Geometrie anpassen:** Flächen/Kanten wählt man mit Links- oder Rechtsklick (Drehen mit gedrückter Taste bleibt möglich).

**Prüfliste (ab v5.3.61):** Die Liste „Vor dem Rechnen prüfen“ blockiert nichts mehr. Klicken Sie auf einen Punkt, dann springt das Programm zur Stelle; „i“ erklärt den Punkt und sagt, was zu tun ist. Ändern Sie etwas im Programm, verschwindet der Punkt nach etwa 1,5 Sekunden von selbst. Schnitt, Explosion und Gitter ausrichten haben je ein kleines Fenster; Messen finden Sie oben rechts neben „Deckkraft“.

* **Anzeige (UB3, v5.3.116):** Beispielkacheln zeigen ihre Beschreibung vollständig; Zahlen in allen Fenstern mit Dezimalkomma; Standardknöpfe deutsch; Lagerfenster im Ergebnisbild liegen nicht auf dem Max-Fähnchen, Rundungsrauschen steht als 0, am Gelenk steht „Achse frei drehbar“ (Doku 34 „UB3“).
