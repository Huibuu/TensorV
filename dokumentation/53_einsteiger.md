# 53 – Einsteigertutorial (EL1, v5.1.0)

[← Hauptdokument](00_INDEX.md)

Ziel: Ein Einsteiger ins Programm soll **Schritt für Schritt eine Rechnung durchführen** und jeden Reiter, beide Rechenarten, das
Vergleichsfenster und die beiden CAD-Fenster verstehen. Zielgruppe sind **Ingenieure** (Nutzerhinweis 30.10.2026): FEM-Grundlagen werden
vorausgesetzt. Erklärt wird das Programm – **wie es bedient wird** (Klickfolgen, Maus; Tastenkürzel nur Pfeiltasten und F5), was jeder Reiter tut, was die Rechenarten
leisten und wo ihre Grenzen sind – und **Best Practices** für belastbare Ergebnisse. Das Handbuch für Anwender (Nachschlagen) ist ein
eigenes Paket (DK1, `dokumentation/54_handbuch.md` bzw. `handbuch/`); die Einführung hier ist die geführte Tour im Programm selbst.

Code: `src/tutorial.py` · Test: `tests/test_tutorial.py` (Teil A ohne GPU, Teil B mit GPU) und Abschnitt „EL1“ in `tests/test_ui.py` ·
Beispiel: `beispiele/kragbalken/` · Bilder der Schritte: `screenshots/ergebnisse/EL1_<Schritt>.png` (nicht committen).

## 1. Bedienung

* **Erststart:** Beim ersten Programmstart öffnet sich die Einführung von selbst (nach dem Fensteraufbau und der Startprüfung; steht ein
  Dialog offen, wartet sie). Der Zustand „Einführung gesehen“ liegt **lokal in den Einstellungen des Programms** (`QSettings`, Schlüssel
  `einfuehrung/gesehen`), nie in einem Projekt – kein Projekt wird dadurch verändert. Er wird gesetzt, sobald der Erststart angezeigt wird
  (auch bei Abbruch; die Einführung kommt nicht bei jedem Start wieder).
* **Jederzeit wieder:** Einstellungen (⚙) → **Einführung anzeigen** ▸ mit sieben Einträgen (§ 2). Jeder Eintrag startet genau diesen Teil.
* **Bedienung der Führung:** Die Karte zeigt Titel, Text, ein gelbes Feld **„Tipp“** (Best Practice) und „Schritt k von n“. **Weiter**
  (Pfeil rechts, Eingabetaste, Leertaste), **Zurück** (Pfeil links, Rücktaste), **Beenden** (Esc). Der beschriebene Bereich bleibt hell und ist
  blau umrandet, der wichtigste Knopf zusätzlich orange; alles andere ist abgedunkelt. Mausklicks außerhalb der Karte tun nichts (damit niemand
  versehentlich „Rechnen“ auslöst); bedient wird nur über die Karte und die Tasten.
* Beim Ende oder Abbruch stellt das Programm **Reiter und Modus wie vor der Führung** wieder her (nur das Beispiel lässt das geladene
  Beispiel offen). Startet man einen anderen Teil, während einer läuft, ersetzt er die laufende Führung.
* Die Führung **rechnet nie**. Das Beispiel zeigt die gespeicherte Rechnung (§ 5).

## 2. Die Teile (Stand HT1, v5.3.113: 108 verschiedene Schritte)

Zahlen heute: Erststart 61, Reiter-Führung 34 (3–7 Schilder je Reiter), Vergleich 6, CAD-Fenster 12, Arbeitsweise 15; dazu die Teile
Temperatur (§ 5a), Kontakt mit Reibung (§ 5b) und Mitmachen (§ 6c). Die Tabelle beschreibt die Inhalte; ihre Schrittzahlen stammen
vom ersten Stand.

| Teil (Menüeintrag) | Schritte | Inhalt |
|---|---|---|
| **Erststart** („Erststart (komplette Einführung)“) | 53 | **alles in einem Durchgang:** Willkommen · Bedienung auf einen Blick · 7 Reiter · 3 Modus-Schritte · STL-Import (6) · Geometrie anpassen (4) · Vergleich (5) · Schluss; die Teile Vergleich, CAD-Fenster, Modus und Reiter sind dieselben Schritte und lassen sich einzeln wiederholen |
| **Reiter-Führung** | 30 (seit EW1 viele kleine Schilder, 3–6 je Reiter) | Geometrie › Werkstoffe & Kontakte › Lasten & Lager › Netz & Modus › Rechnen › Ergebnisse › Bericht: je Reiter 3–5 Sätze **mit der Klickfolge** (was anklicken, was erscheint) und dem wichtigsten Knopf, dazu ein **Tipp**; hell: der Reiter, die Gruppen des Bandes und (Reiter 1–3, 6, 7) das Dock rechts |
| **Modus-Erklärung** | 3 | Schnell (Voxel) und Präzise (Netz, CalculiX) mit Vor- und Nachteilen, Zeiten und Grenzen; der **Moduswechsel wird ausdrücklich gezeigt** (die Führung schaltet auf Präzise, zeigt die Gruppe „Präzises Netz“ und schaltet zurück) |
| **Vergleich** | 5 | Vergleichsfenster „Ergebnisse vergleichen“: Liste der gespeicherten Rechnungen · Ergebnisart und Farbskala · Differenzbild · Pfad, Min/Max, Schnitt; zuletzt das Fenster „Schnell ↔ Präzise“ (Abweichungstabelle, Sonde, Pfad) |
| **CAD-Fenster** | 10 | **Netz importieren** (STL-Import): wozu, Erkennung einstellen, erkannte Gebiete, Zusammenfügen, Vorschläge, Übernehmen · **Geometrie anpassen**: wozu, Flächen wählen, Vorschau/Ausführen/Rückgängig, Übernehmen |
| **Beispiel** (Kragbalken) | 8 | Beispiel laden, dann Reiter für Reiter mit den echten Werten des Beispiels, am Ende die gespeicherte Rechnung |
| **Bedienung und Arbeitsweise** (Best Practices) | 7 | Bedienung auf einen Blick (Maus, Reiterwechsel per Pfeiltasten, Rechnen mit F5, Rückgängig) · von grob nach fein · Modell aufbauen (Radien, Lasten, Lager, Lastschritte) · Warnungen lesen · Ist das Netz fein genug (Konvergenzstudie, Submodell) · kritische Stelle präzise nachrechnen · nachvollziehbar arbeiten (Varianten, Speichern, Einheiten, Bericht) |

„CAD-Fenster“ meint hier (Nutzerklarstellung 30.10.2026) die beiden eigenen Fenster für Geometrie: das **STL-Import-Fenster**
(`StlImportDialog`, nur beim Import einer STL-Datei) und das Fenster **Geometrie anpassen** (`GeometryEditDialog`). Für die Führung werden
beide wie im Programm geöffnet (nicht modal) – das STL-Fenster mit einer aus dem Beispielbalken erzeugten STL-Datei im Arbeitsordner, das
Geometrie-Fenster am Beispielbalken – und beim Weitergehen oder Beenden wieder geschlossen, ohne etwas zu übernehmen.

**Tastenkürzel stehen nicht im Tutorial** (Anwenderwunsch), ausgenommen die Pfeiltasten zum Reiterwechsel und F5 zum Rechnen; der Test
sucht in allen Texten nach „Strg+…“, „Alt+…“, F-Tasten außer F5, „(M)“, „(S)“, „Esc“.

Die Texte stehen im Code (`REITER_TEXTE`, `schritte_*`). Jeder Reitertext hat 3–5 Sätze, nennt die Bedienung und den wichtigsten Knopf und erklärt das
Programm, nicht die FEM-Theorie (keine Abkürzungen im Satz, damit die Sätze zählbar bleiben). Der Tipp je Reiter und die Schritte des Teils
„Arbeitsweise“ sind **Best Practices, jede Aussage mit Quelle in der Doku**: Singularitäten an scharfen Innenkanten (Knick ab 15°), Radien mit
3–4 Voxeln aufgelöst (4 Voxel: −13 % der Spitze), Wände ab 3 Voxeln, Lasten auf mindestens 4 Voxelflächen, Kontaktzone mindestens 10 Voxel breit,
Verschiebung höchstens 5 % der Bauteilgröße ([32](32_warnungen.md)); Konvergenzstudie ([45](45_konvergenzstudie.md)); Submodell
([38](38_submodell.md)); Lastschritte „erst Anziehen, dann Betriebslast“ ([48](48_lastschritte.md)); Schnell → Präzise ([51](51_praezisionsrechnung.md) § 9).
Zahlen der Modus-Erklärung: Lochplatte Präzise 4–80 s je nach Netzfeinheit (Doku 51 § 1.6), Kontakt mit Reibung Minuten bis über eine Stunde
(P14 142 s, P16 310 s, P18 etwa 67 min, Doku 51 § 10.8), Schnell an kleinen Kerben mehr als 10 % zu niedrig (Fall H3, Doku 30).

## 3. Aufbau im Code

| Baustein | Aufgabe |
|---|---|
| `Schritt` | Titel, Text, `tipp`, `ziele` (hell), `haupt` (orange), `fenster` (über welchem Fenster das Overlay liegt), `vorher` (Reiter/Modus/Fenster herstellen) |
| `Overlay` | eigenes durchscheinendes Fenster (`Qt.Tool`, ohne Rahmen, Besitzer = erklärtes Fenster) deckungsgleich über dem Fenster; ein eigenes Fenster statt eines Kind-Widgets, weil die 3D-Ansicht (VTK) ein natives Fenster ist und ein Kind-Widget dort nicht sicher darüber zeichnet (nicht gegengemessen, offscreen lässt sich die Stapelfolge nicht prüfen); folgt Verschieben/Größe; abgedunkelt wird mit einem Pfad „Fenster minus Ziele“, die Ziele selbst haben Alpha 1/255 (unsichtbar, fangen aber Klicks ab); die Karte sitzt dort, wo sie am wenigsten Ziele verdeckt |
| `Fuehrung` | Ablauf eines Teils (`start`, `weiter`, `zurueck`, `abbrechen`, `bild`); merkt Reiter/Modus; `eigenes()` baut Zusatzfenster (Vergleich, STL, Geometrie) und schließt sie wieder; Fehler in einem Schritt beenden die Führung (nie das Programm), Meldung im Protokoll |
| `erststart_pruefen(win)` | Aufruf in `main.py` nach `window.show()` und Startprüfung; plant den Erststart ein, wenn der Zustand leer ist |
| `menue_einhaengen(win)` | Menü Hilfe → Einführung anzeigen (seit EW1; vorher Einstellungen) |
| `starte(win, teil)` | startet einen Teil (Tests, Menü) |

Eigene Schritte ergänzen: in `src/tutorial.py` ein `Schritt(...)` in die Liste des Teils; `ziele`/`haupt` sind Funktionen, die Widgets des Fensters liefern
(`_alle("solve_btn")`), `vorher` stellt den Reiter her. `tests/test_tutorial.py` prüft, dass jedes Ziel sichtbar ist.

## 4. Eingriffe außerhalb von `tutorial.py`

* `src/main.py`: Menü Hilfe (`hilfe_menu`, am Knopf „Hilfe“; EW1) mit Einführung, Aufruf `menue_einhaengen`, Aufruf `erststart_pruefen` (1 Zeile nach der Startprüfung).
* `src/main.py` `MainWindow.__init__`: **`self.computed_results = None`**. Vorher entstand das Attribut erst nach „Neu“ oder Laden; ein Klick auf
  „Präzise“ im frischen Fenster (genau der Weg der Modus-Erklärung) warf einen `AttributeError` in `_sync_result_combo`. Der Fehler bestand schon
  vorher (jeder Moduswechsel vor dem ersten Projekt), gefunden vom Tutorialtest.

## 5. Beispiel Kragbalken

`beispiele/kragbalken/` (Quelle: Validierungsfall **T02_Kragbalken_KraftVektor**, Kopie von `validation/cases/T02_*`, Modell `Kragbalken_model.stp` =
`T02_Kragbalken_KraftVektor.stp`, Projekt `Kragbalken.json` = `T02_….json` mit geändertem `cad_path`): Stahlbalken 200 × 20 × 20 mm, links fest
eingespannt, am rechten Ende 1000 N nach unten (−z); E = 210 000 MPa, ν = 0,3. Sollwerte der Balkentheorie (Timoshenko, κ = 5/6): Durchbiegung am
Ende −0,95981 mm; Biegespannung σxx bei L/2 ±75 MPa (aus `T02_….probes.json`). Die erwarteten und die gerechneten Werte stehen in `beispiel.json`.

* Beim Start des Beispiels kopiert die Führung den Beispielordner in einen Arbeitsordner und lädt von dort (die Vorlage bleibt unverändert, Speichern
  oder Rechnen verändert nie die Vorlage; die Kopie erscheint nicht unter „zuletzt geöffnet“). Hat das aktuelle Projekt ungespeicherte Änderungen,
  fragt die Führung vorher.
* **Ergebnisse aus der gespeicherten Rechnung:** In `varianten/` liegt die einmal gerechnete Variante (`ergebnis.npz`). Der Ergebnisschritt öffnet das
  Vergleichsfenster auf einer Kopie dieser Variante und zeigt die Spannung; gerechnet wird nichts.
* Erzeugt wird die gespeicherte Rechnung mit `tests/erzeuge_beispiel_el1.py` (GUI-gleich: Projekt laden, Rechnen, Variante speichern, Werte mit demselben
  Messweg wie die Suite lesen, `beispiel.json` schreiben). Alternative laut Auftrag wäre die Lochplatte (`beispiele/lochplatte/Lochplatte.json`, Fall K1); sie ist
  nicht eingebaut, der Kragbalken genügt für die Führung.

## 5a. Teil „Temperatur“ und Beispiel Kühlkörper (TM7, v5.3.32)

Achter Teil im Menü Hilfe → Einführung anzeigen: **„Temperatur (Beispiel Kühlkörper mit Leistungsbaustein)“** (bis v5.3.61 „mit Platine“, WG1) (`tutorial.schritte_temperatur`, Teil
`temperatur`, nach „Beispiel (Kragbalken)“; Erststart unverändert). Er lädt `beispiele/kuehlkoerper/` (Arbeitskopie wie beim Kragbalken, `beispiel_laden(c, quelle,
projekt)`, Ordner `varianten/` wird mitkopiert) und führt in neun Schildern durch: Werkstoff λ, Wärme auf Flächen (Gruppe „Wärme“), Wärmequelle im
Bauteil, Wärmeübergang h_c am Kontakt, Rechnen in Rapid oder Exact, Ergebnisse (Temperatur, Wärmestromdichte, Wärmebilanz), **Vergleichsfenster mit den beiden
gespeicherten Rechnungen (Rapid und Exact)**, Einstieg. Die Führung rechnet nie. Das Beispiel erscheint zusätzlich als Kachel auf der Startseite
(`beispiel.json`). Inhalt und Messwerte des Beispiels: Doku 60 § 9a. Neu in `test_tutorial`: neun Schilder mit Zielen, Beispiel geladen (2 Bauteile,
Wärme, Quelle 10 W, Wärmekontakt), zwei gespeicherte Rechnungen, keine Rechnung ausgelöst.

## 5b. Teil „Kontakt mit Reibung“ und Beispiel Schnapphaken (RW1, v5.3.95)
Neunter Teil im Menü Hilfe → Einführung anzeigen: **„Kontakt mit Reibung (Beispiel Schnapphaken)“** (`tutorial.schritte_schnapphaken`, Teil `schnapphaken`, nach
„Temperatur“; Erststart unverändert). Er lädt `beispiele/schnapphaken/` (Arbeitskopie, `beispiel_laden(c, SH_ORDNER, SH_PROJEKT)`) und führt in sechs Schildern
(je höchstens 40 Wörter) durch: Beispiel (Kunststoffhaken über Stahlstück) · Kontakt (Reibwert μ = 0,2) · Last (Wurzel fest, Weg 3 mm am Stahlstück) · Rechnen
(Rapid etwa eine halbe Minute, Exact einige Minuten, beide gespeichert) · Ergebnisse (Kontaktdruck, Normalkraft, Reibkraft; Reibkraft geteilt durch
Normalkraft = Reibwert, der gespeicherte Wert 0,200 steht aus `beispiel.json`) · Einstieg. Die Führung rechnet nie. Das Beispiel erscheint auch als Kachel
auf der Startseite. Gespeichert sind Rapid (Variante) und Exact (`Schnapphaken_praezise`, 25 Inkremente, 18 MB): Exact rechnete 245 s (Rapid-Vorlauf +
CalculiX), R_z 3,149 N (Soll 3,219 N, −2,2 %), F_R/F_n 0,1992 (Soll 0,2, −0,4 %), σ_vM max 22,7 MPa; Rapid R_z 3,276 N (+1,8 %), F_R/F_n 0,1999.
Die Exact-Variante der Vergleichsliste (19 MB) liegt bewusst nicht im Repository (Größe). Die Prüfsumme des gespeicherten Exact-Ergebnisses
enthält seit v5.3.95 nur den Dateinamen der CAD-Datei, nicht den Ordner – vorher galt jedes gespeicherte Exact-Ergebnis in einer Kopie des Projekts
(Beispiele, anderer Rechner) sofort als „veraltet“ (alte Ergebnisse werden weiter mit dem alten Wert erkannt: `_praezise_pruefsumme(mit_pfad=True)`).
Test: `tests/test_tutorial.py` (sechs Schilder, Beispiel geladen, Reibwert 0,2, Text nennt den Wert, keine Rechnung); sichtbares Fenster `tests/onscreen_rw1.py`.

## 6. Tests und Stand

Siehe Doku 33 „EL1“ (Messwerte, Versuche) und Doku 41 (Zeile). Stand 30.10.2026: `test_tutorial` 54 PASS, `test_ui` 197 PASS, `test_saveload_gui` 52 PASS;
Beispielrechnung 1,4 s mit Durchbiegung +0,71 % und Spannungen ∓0,01 % gegen die Balkentheorie. Geprüft wird: Erststart-Flag (leer → öffnet sich, danach nie automatisch wieder),
Wiederaufruf aus dem Menü, Reihenfolge der Schritte, Zurück/Weiter per Taste, Abbruch (Esc und Knopf), **Erststart enthält alle Teile (STL-Import, Geometrie anpassen = „CAD bearbeiten“, Vergleich)**, keine Tastenkürzel im Text, Overlay schließt sich und stellt Reiter und
Modus wieder her, Abdunklung (Pixel im Ziel durchsichtig, außerhalb dunkel), Klicks werden abgefangen, jedes Ziel sichtbar, Reitertexte 3–5 Sätze
mit dem Namen des Hauptknopfs und einem Tipp, Moduswechsel Schnell → Präzise → Schnell, Vergleichsfenster, Arbeitsweise, Beispiel (Teil B, GPU),
CAD-Fenster (Teil B, GPU).

## 6a. EW1 (v5.3.12, Runde P): Schwarzbild-Fehler und Menü Hilfe

* **Fehler A (Schwarzbild nach der Einführung), Ursache gemessen:** `Fuehrung._eigene_schliessen` rief nach dem Schließen eines Zusatzfensters
  `deleteLater()` auf. Wird ein Vergleichsfenster mit eigener 3D-Ansicht (VTK) zerstört, liest die 3D-Ansicht des Hauptfensters danach
  nur noch Einfarbiges: Bildmittel vorher 15,7 (Streuung 46,7), nachher 0,0 bzw. 255,0 (Streuung 0). Mit nur `reject()` bleibt es 15,7. Das
  Programm selbst lässt geschlossene Vergleichsfenster ebenfalls stehen. Behoben: kein `deleteLater` mehr (die Fenster werden nur
  ausgeblendet). Offscreen lässt sich die 3D-Ansicht nicht auslesen („Render window is not current“); `tests/test_ew1.py` öffnet deshalb ein
  echtes, kleines Fenster (ca. 20 s) und vergleicht das 3D-Bild vor und nach der ganzen Einführung (Gegenprobe ohne Fix: rot).
* **Menü Hilfe:** `main.py` `hilfe_menu` (Knopf „Hilfe“ öffnet das Menü; F1 öffnet weiter die Anleitung zum Reiter): Bedienungsanleitung, Einführung
  anzeigen ▸, Begriffe, Systemprüfung, Fehlerbericht speichern, Protokoll öffnen, Über. Einstellungen: Theme, Hintergrund, Einheiten,
  Tastenkürzel, Ansicht zurück/wiederholen, Farbskala, Schriftgröße.

## 6b. EW1 Teil 1: kleine Schilder (v5.3.12)

* **Schilder statt Textblöcke:** `REITER_SCHILDER` (je Reiter 3–6 Schilder, Reihenfolge = Ablauf): je Schild 1–2 Funktionen, höchstens
  `MAX_WOERTER` = 40 Wörter und 3 Sätze (größtes Schild der Einführung: 30 Wörter). Der **helle Rahmen liegt auf allen im Text genannten Knöpfen**,
  der orange auf dem wichtigsten; `tests/test_tutorial.py` prüft, dass jeder Knopf im hellen Rahmen mit seinem Namen im Text steht. Tipps sind
  nur noch in „Arbeitsweise“ (Best Practices); die Tipps je Reiter entfielen mit den Textblöcken.
* **Bedienung am Kragbalken:** `schritte_bedienung()` lädt zuerst den Kragbalken (ein schon geladenes Projekt bleibt), dann: 3D-Ansicht, Reiter und
  Rechnen, **blaue Statusleiste** (Rückmeldungen wie „gespeichert“).
* **Netz je einmal in Rapid und Exact** (Schilder „Netz im Modus Rapid“ / „Netz im Modus Exact“, die Führung schaltet den Modus vor dem Zeigen).
* **Rechnen-Reiter:** `main.py` `solve_band_btn` – derselbe grüne Knopf (mit Pfeilmenü) im Band der Gruppe „Rechnen“ statt des Platzhaltertexts.
* Texte: Lastschritte gelten für alle Lasten (nicht nur Schrauben), „Beide können Kontakt“ (Rapid und Exact). **Ausnahme von den 40 Wörtern:**
  Teil „Arbeitsweise“ und „Beispiel“ (längere Best-Practice-Seiten; Teil 2 Punkt 8 überarbeitet die Bedienungsanleitung).

## 6c. EW1 Teil 2: Mitmach-Führung, Exact ohne NVIDIA, Hilfe-Fenster (v5.3.12)

* **Mitmach-Führung** (vier neue Menüpunkte unter Hilfe → Einführung anzeigen: komplett, „1 Werkstoff und Lasten“, „2 Netz und Rechnen“, „3 Ergebnisse,
  Geometrie, Bericht“; `schritte_mitmachen`): Der Nutzer führt die Schritte am Kragbalken **selbst** aus. `Schritt` hat dafür `aufgabe`, `merke`, `bedingung`;
  `Fuehrung._pruefe` fragt alle 250 ms den Programmzustand ab, „Weiter“ ist bis dahin gesperrt, „Überspringen“ geht immer. Im Mitmach-Schritt wird **nicht
  abgedunkelt**; das Overlay fängt nur die Karte und einen schmalen Ring um die Ziele ab (`Overlay._maske`), alles andere erreicht das Programm. Erkennung:
  Werkstoff (`repr(w.material)` ändert sich), Last (`w.bcs`/Schwerkraft ändert sich, auch beim Ändern im Modellbaum), Netz (Klick auf „Voxelnetz generieren“
  bzw. „Vernetzen“), Rechnen (neues `computed_results`/`praezise_ergebnis`), Reiter (`_reiter`), Fenster „Geometrie anpassen“ (geöffnet und wieder geschlossen).
  **Nicht interaktiv** (bleiben eigene Teile): STL-Import (Dateiwahl), Vergleichsfenster, Kontakt (Baugruppe) – siehe Doku 59 T01/offene Punkte.
* **Ohne NVIDIA-Karte** (`rapid_gesperrt`: `win._systempruefung.gesperrt_schnell` nicht leer): die Einführung läuft im Modus Exact (`_m()` bildet
  „schnell“ auf „praezise“ ab), nach „Willkommen“ erklärt ein Schild den Grund, Schilder nur für Rapid (`NUR_RAPID`) entfallen. Geprüft mit gesetzter Sperre in
  `test_ew1`; auf einem Rechner ohne NVIDIA-Karte nicht gegengeprüft (Laden des Beispiels dort unbekannt).
* **Hilfe-Fenster** (`src/ui/hilfe.py`): Kopfleiste mit „Zurück“, „Vor“, „Bedienung (Übersicht)“ und Seitentitel, gestaltete Seiten (Schriftgrößen, Überschriften in
  Akzentfarbe, Tabellenrahmen, Textrand). Die Markdown-Seiten selbst sind unverändert (Bilder und kürzere Absätze noch offen).

## 6d. EW2 (v5.3.19): Nacharbeit nach der Nutzerprüfung

* **Kartenlage:** `Overlay._grenze` (gesetzt von `Fuehrung._grenze_fuer`): im Hauptfenster steht jede Karte unter der Leiste (`top_bar`); die 7 Reiter-Schilder
  (`KOPF_SCHILDER`) direkt unter den Reitern. Zusatzfenster ohne Grenze. Schritte ohne Ziele werden mittig unter der Leiste platziert.
* **Neue Schritte:** `bedienung_modus` (Rapid/Exact am Anfang), `reiter_netz_exact_erweitert`, `reiter_ergebnisse_deckkraft`, `vergleich_aufruf`,
  `cad_stl_aufruf`, `cad_geo_aufruf`; Arbeitsweise in 15 und Beispiel in 10 Schilder (je höchstens 40 Wörter); Mitmachen `mitmachen_kontakt`,
  `mitmachen_vergleich`, `mitmachen_stl`.
* **Statusleiste:** `main.py` `_ribbon_stil` färbt sie im Modus Exact in der Akzentfarbe. Test: `tests/test_ew2.py`.

## 6e. HT1 (v5.3.113): Einführung und Hilfe auf dem Stand des Programms

* **Neue Schilder:** `reiter_lasten_materialstudie` („Materialstudie …“, „Werkstoff je Lastfall“) und `reiter_bericht_pptx`
  („Bericht (PowerPoint)“, Vorlage). Reiter Lasten und Lager und Reiter Ergebnisse haben damit sieben Schilder (bisher höchstens
  sechs vorgesehen).
* **Ergänzte Texte:** Ergebnisart (Gruppen „Lagerreaktionen“ und „Kontakt“ statt „rund 24 Größen“), Exact-Netz (Frage nach dem
  Referenzlauf), Rechnen (Frage nach Zwischenschritten), Daten exportieren (Topologie-Form, STL), Schnapphaken („Normalkraft
  (Summe)“), Arbeitsweise und Mitmachen (PowerPoint).
* Was nur wenige brauchen, steht nicht in der Führung, sondern in der Hilfe (F1): Abspielfenster, Messwerte, Netzhinweise,
  Kontakt mit Spiel, Meldung „Kontaktfläche fehlt“.
* **STL-Übung (v5.3.131, Entscheid):** Der Mitmach-Schritt „STL-Import“ benutzt die mitgelieferte
  `beispiele/lochplatte/Lochplatte_STL.stl` (`tutorial.STL_UEBUNG`, erzeugt mit `tests/erzeuge_beispiel_stl.py` aus der eigenen
  Lochplatte). Vorher zeigte er auf eine lokale Datei ohne eigene Urheberschaft, die in keiner frischen Kopie vorhanden war.

## 7. Lizenzen

Keine neue Abhängigkeit (nur Qt/PySide6 wie bisher, kein Qt-Modul mit GPL-Zwang). Keine fremden Icons, Schriften oder Bilder: das Overlay zeichnet
selbst, alle Bilder der Schritte entstehen aus der eigenen Programmoberfläche. Das Beispiel ist ein Fall der eigenen Validierung (eigene Geometrie,
kein Referenzhalterung-Datum).
