# 17 – Screenshot, Fortschrittsfenster, Einstellungen/Themes

[← Hauptdokument](00_INDEX.md)

## Screenshot (`src/screenshot.py`)

| Funktion | Zweck |
|---|---|
| `default_screenshot_dir(project_file)` | `<Projektordner>\screenshots`, sonst `~\Pictures` (falls vorhanden), sonst Benutzerordner |
| `save_view_screenshot(parent, plotter, default_dir, base_name, before=None, after=None, scale=2)` | Dateidialog (Vorschlag `<base>_<JJJJMMTT_hhmmss>.png`, PNG/JPEG), `before()`, `plotter.screenshot(path, scale=2)`, `after()`, Bild in die Zwischenablage (`QApplication.clipboard().setImage`). Rückgabe: Pfad oder `None` |

Aufrufer:
* `MainWindow.on_screenshot`: Basisname = Projekt- bzw. CAD-Dateiname; blendet das Schnitt-Werkzeug für das Bild aus
  (`before`/`after` über `clip_gizmo.set_visible`). Knopf „📷 Screenshot“ ganz rechts in der Top-Leiste (beide Tabs).
* `CompareWindow._screenshot`: Basis „vergleich“, Ordner `<Projekt>\screenshots` (aus dem Variantenordner abgeleitet).

## Diagramme (`src/ui/diagramm.py`, seit v5.0.0 / QC1)

Alle fünf Diagramme des Programms (Fortschrittsfenster: PCG live und Topologie-Verlauf mit Geisterlinien; Pfad im
Hauptfenster; Pfad im Vergleichsfenster `postprocessing/path_chart.py`; Submodell-Vergleich; Konvergenzstudie) laufen über
eine Hilfe: `Diagramm(x_titel, y_titel, y_log, legende, maus, hover, dateiname)` (Widget auf pyqtgraph, MIT; Qt Charts
gibt es nur unter GPL-3, Doku 50 § 2.3). Einheitliches Aussehen: weißer Grund, graue Achsen, Standardfarben, nur
Hauptteilstriche, keine SI-Vorsätze („x0.001“) an den Achsen.
* `d.linie(name, farbe, breite, strich, alpha, marker, groesse, linie, legende, hover)` → `Kurve` mit `append(x, y)`, `setze(x, y)`
  (NaN = Lücke), `clear()`, `count()`, `daten()`, `entfernen()`. `append` zeichnet gesammelt (höchstens alle 40 ms).
* `d.bereich(x=(lo, hi), y=(lo, hi))` setzt die Achsen und merkt sie als „Home“; `d.x_ganzzahl()` nur ganze Teilstriche;
  `weg_titel()`, `titel(text, art)` beschriften mit der Einheit aus `src/units.py` (die Werte rechnen die Aufrufer um).
* Bedienung: linke Maustaste verschieben, Mausrad zoomen, rechte Maustaste ziehen = x/y getrennt zoomen, Doppelklick =
  Ansicht zurücksetzen, Mausbewegung zeigt den nächsten Punkt (x, y). Rechtsklick: **Als Bild speichern** (PNG),
  **In die Zwischenablage**, **Kurvendaten als CSV** (Semikolon), Ansicht zurücksetzen. Live-Diagramme (`maus=False`,
  Fortschrittsfenster) behalten die feste Achsenführung des Fensters. Die Knöpfe „Als CSV speichern …“ der Pfaddialoge
  (mit x/y/z je Punkt) bleiben.
* Test: `tests/test_diagramm.py` (kein Qt-Charts-Name in `src/` und `tests/`; Kurven, log. Achse, Hover, Export, die fünf
  Stellen); Bilder `tests/foto_diagramme.py` (vorher/nachher in `tests/screenshots/qc1/`); Messung
  `tests/messung_diagramme.py` (Doku 33 „QC1“).

## Fortschrittsfenster (`src/progress_window.py`, `SolveProgress(QWidget)`)

Wird während `on_solve` **in den zentralen Stapel** eingehängt (ersetzt die 3D-Ansicht), Dock und Top-Leiste sind gesperrt.

* Kopf: aktuelle Phase + Gesamtzeit; Fortschrittsbalken (unbestimmt, bis eine Phase `step(done, total)` meldet)
* Diagramm (`ui/diagramm.py`, pyqtgraph): relatives Residuum über die PCG-Iterationen (log. Achse) + Zielgenauigkeit (rote Strichlinie)
* Tabelle „Zeitbilanz“ je Phase, am Ende „GESAMT“

API: `stage(name)` (neue Phase, vorige wird abgeschlossen), `step(done, total, text)`, `iteration(it, rel_residual, tol)`,
`finish(ok, message) → Zusammenfassung`, `summary()`.
`_pump()` ruft höchstens alle 0,2 s (`UPDATE_INTERVAL`) `QApplication.processEvents()` auf → Oberfläche reagiert, ohne die Rechnung zu bremsen.

**Ab v4.2.21 (V1a, Rückmeldung Nutzer)** – Diagramme und Topologie-Steuerung:
* Je Diagramm eine Kopfzeile mit **Titel und Legende nebeneinander** (`_Kopf`; die Legende des Diagramms selbst ist aus),
  „Iteration“ als eigene Beschriftung **direkt unter der Achse** (`_kasten`; der Achsentitel des früheren Diagrammwerkzeugs hatte einen
  festen großen Abstand), Ränder des Diagramms 0. Die Diagramme sind nicht mehr ein dünner Streifen: Tabelle der
  Zeitbilanz höchstens 130 px, die Diagramme teilen sich den Rest (Mindesthöhe 170 px).
* Haken **„Diagramme nebeneinander“** (erscheint mit dem Topologie-Verlauf; `QBoxLayout`-Richtung wird umgeschaltet, Wahl
  in `QSettings` „progress/nebeneinander“ gemerkt; nebeneinander wird das Fenster auf mindestens 1100 px verbreitert).
* **Geisterlinien**: der Verlauf jeder fertigen Topologierechnung (Nachgiebigkeit/Start, größte Dichteänderung,
  Grauanteil) wird in `progress_window._VERLAEUFE` (je Programmsitzung, nicht gespeichert) abgelegt; ein neues Fenster
  zeichnet die letzten `GEISTER_MAX` = 10 Rechnungen als blasse Linien (Alpha 55, Breite 1) hinter die laufende.
  Eine fortgesetzte Rechnung ersetzt die Geisterlinie ihres abgebrochenen Teils (`fortsetzung()`).
* **Restzeit**: `erwartet(n)` + mittlere Dauer der Iterationen (`_it_zeiten`, ab der 2. Iteration) → „Restzeit ca. … (bei n
  erwarteten Iterationen, x s je Iteration)“ unter dem Balken; `zeit_text(s)` formatiert Sekunden/Minuten/Stunden.
* **Steuerung** (`steuerung(True)`, nur Topologie): Knöpfe **Abbrechen** und **Beenden und letzte Lösung übernehmen**;
  `abbruch_modus()` liefert None / „abbrechen“ / „beenden“ und wird von `topopt.optimize(cancelled=…)` nach jeder
  Iteration abgefragt (Doku [39](39_topologieoptimierung.md) § Ab v4.2.21).

Phasen beim Lösen: „Vorbereitung“ (main) → „Cut-Cells (Randzellen)“ → „Randbedingungen“ → „Multigrid-Aufbau“ →
„Solver (PCG)“ → „Spannungen und Dehnungen“ (Solver, über `WarpSolver.progress` / `_stage`) → „Ergebnisanzeige aufbauen“
(main; `_results_on_cad_surface` meldet Unterschritte über `step(text=...)`). Wird innerhalb einer Berechnung neu
voxelisiert, meldet `on_voxelize` eine eigene Phase.

Das Fenster ist bewusst **nicht** „immer im Vordergrund“: Es verdeckte früher Rückfragen (deshalb kommt die
Speicherwarnung in `on_solve` **vor** dem Einblenden).

## Einstellungen und Themes

Einstellungsseite (⚙) im zentralen Stapel: „Hintergrundfarbe (Weiß / Dunkel)“, „Theme (Hell / Dunkel)“, „Zurück“.

| Methode | Wirkung |
|---|---|
| `toggle_theme()` | wechselt `LIGHT_QSS`/`DARK_QSS` (auf das Hauptfenster), setzt passenden 3D-Hintergrund (hell → weiß, dunkel → schwarz) und eigenes Stylesheet der Top-Leiste |
| `change_bg_color()` | nur 3D-Hintergrund umschalten |
| `_set_plot_background(white)` | Hintergrund setzen, Textfarbe anpassen, **offenes Vergleichsfenster mitziehen** (`apply_theme`) |
| `_apply_plot_text_color()` | Farbbalken- und Textfarbe schwarz auf weiß bzw. weiß auf schwarz (auch `plotter.theme.font.color` für künftige Balken) |

Start: Darkmode mit schwarzem Hintergrund. Das Zahnrad hat ein eigenes Stylesheet (40 px), weil das globale QSS
(14 px) die Schriftgröße sonst überschreibt.

**Ab v4.2.25 (K1, M13): „Rechnung abbrechen“.** `abbrechbar(an)` zeigt den Knopf und schaltet den Abbruch scharf
(`hart_scharf`); der Klick setzt `hart_angefordert`, `_pump()` prüft es bei jedem Aufruf (nicht nur im 0,2-s-Takt) und wirft
`RechnungAbgebrochen(BaseException)`. `MainWindow._run_solve` fängt sie (kein Ergebnis, Meldung, Modell unverändert); `finish()`
schaltet den Knopf ab. Die Topologie behält ihre eigenen Knöpfe (`steuerung()`). Details: [34](34_ui.md) „Paket K1“.
