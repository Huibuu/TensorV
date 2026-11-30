# 02 – Installation, Start, Tests

[← Hauptdokument](00_INDEX.md)

## Installation

Voraussetzung: **Python 3.12 oder neuer** (`pyproject.toml` `requires-python`, `startpruefung.PYTHON_MIN`, `FEM_starten.bat`
sind seit v5.2.7 einheitlich; die Startprüfung meldet eine ältere Version als Fehler).

```bat
cd <Programmordner>
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` fixiert die direkten Pakete (PySide6, pyvista, pyvistaqt, build123d, numpy, scipy, warp-lang, psutil, vtk,
pyqtgraph, gmsh; Lizenzen in `THIRD_PARTY_NOTICES.md`). build123d zieht `cadquery-ocp-novtk` (OpenCASCADE) nach.
**`requirements-lock.txt`** (`pip freeze`, Stand v5.2.7) hält alle Pakete samt Unterpaketen fest – für einen
reproduzierbaren Aufbau (z. B. Installer): `pip install -r requirements-lock.txt`. `trimesh` und `PyPDF2` werden nicht benutzt
und sind nicht mehr installiert. Entwicklung: zusätzlich `requirements-dev.txt` (pytest, ruff).

**Version:** eine Quelle, `src/version.py` (`PROGRAMM_VERSION`); `pyproject.toml` liest sie beim Bauen (`[build-system]`,
`[tool.setuptools.dynamic]`). Bei jedem Upload mit der Branch-Nummer mitziehen.

**Daten des Benutzers (seit v5.2.7, Name „TensorV“):** `%LOCALAPPDATA%\TensorV` (Protokolle `logs\`, Startprüfung-Zwischenspeicher,
`rechenzeiten.json`, `autosave.json`), `%APPDATA%\TensorV\werkstoffe_eigene.json` (eigene Werkstoffe), Einstellungen
`QSettings("TensorV","TensorV")`, Arbeitsordner `%TEMP%\TensorV_praezise`. Beim ersten Start werden Daten aus den früheren
Orten (`%LOCALAPPDATA%\FEM`, `\VoxelFEM`, `%APPDATA%\VoxelFEM`, `~/.voxelfem`, QSettings „Huibuu/VoxelFEM“) einmal kopiert
(nie überschrieben, alte Daten bleiben). Code: `src/appdaten.py`; Test `tests/test_appdaten.py`.

**Beispiele** liegen in `beispiele/<Name>/` (Lochplatte, Komplex, Kragträger Topologie, Kragbalken mit gespeicherter Rechnung für die
Einführung); die Startseite (`src/ui/startseite.py`) verweist dorthin. Bilder (`screenshots/`, `tests/screenshots/`),
Suite-Protokolle (`validation/suite_*.log`) und `*.docx` stehen in `.gitignore`.

## Programm starten

```bat
venv\Scripts\python.exe src\main.py
```

oder per Doppelklick auf **`FEM_starten.bat`** im Projektordner (ab v3.7.1; macht dasselbe, das Konsolenfenster mit
den Statusmeldungen bleibt offen und hält bei einem Fehler an, damit die Meldung lesbar ist). Verknüpfung auf dem
Desktop: Rechtsklick → „Senden an“ → „Desktop (Verknüpfung erstellen)“.

**Ohne Konsolenfenster (U14):** `FEM_starten.bat leise` startet mit `pythonw` (keine Konsole, kein `pause` bei Fehlern).
Alle Ausgaben stehen dann in der Protokolldatei.

**Protokolldatei (N5):** `src/protokoll.py` leitet beim Start `stdout`/`stderr` zusätzlich nach
`%LOCALAPPDATA%\TensorV\logs\fem_<Datum>_<Zeit>_p<PID>.log` (eine Datei je Programmlauf, die letzten 10 bleiben, UTF-8, mit
Zeitstempel; nicht abgefangene Ausnahmen mit Traceback; vor v5.2.7 unter `...\FEM\logs`, damals rotierend als `fem.log`). Im Programm: **Einstellungen → „Protokoll öffnen“**. Die Datei lässt sich bei Problemen
weitergeben. Nur im Programmstart (`__main__` von `main.py`) aktiv, und zwar **vor** den schweren Imports (v4.2.4);
Tests und Skripte bleiben unverändert. Eine zweite Programminstanz kann die Rotation blockieren (Windows sperrt die
Datei): dann wird ohne Rotation weitergeschrieben und die Rotation nach 60 s erneut versucht (v4.2.4, vorher
Programmabsturz durch Endlosrekursion).

`main.py` fügt den Projektordner zu `sys.path` hinzu und importiert alles als `src.<modul>`. Beim Start:
`QApplication` → `app.setStyle("Fusion")` → `MainWindow()` → Darkmode mit schwarzem 3D-Hintergrund
(`toggle_theme()` im Konstruktor, Ausgangszustand `is_dark = False` → schaltet auf dunkel). Nach dem Öffnen des
Fensters lädt ein Hintergrund-Thread build123d und den Solver vor (ab v3.1.0; Import `src.main` 6,8 → 2,0 s).
**Erster Start am Tag langsam?** Kalter Dateicache und Virenscanner prüfen die ~30 000 Dateien der venv – eine
Windows-Defender-Ausnahme für den venv-Ordner hilft (vom Nutzer selbst zu setzen), siehe [27](27_geschwindigkeit.md).

## Import-Konvention

Alle Module unter `src/` werden als Namespace-Paket importiert (es gibt **keine** `__init__.py`):

```python
from src.physics.solver import WarpSolver
```

Einige Module haben einen Rückfall `except ImportError: from physics.solver import ...` für den Fall, dass `src/`
selbst im Pfad liegt (z. B. `tests/test_solver_physics.py`).

## Tests

| Aufruf | Inhalt | Dauer |
|---|---|---|
| `venv\Scripts\python.exe tests\test_saveload_gui.py` | End-to-End über die echte GUI (offscreen, Dialoge gemockt): Import einer Baugruppe, 4 Randbedingungen (inkl. Druck auf Bohrung, Schraubenvorspannung), Lösen, alle 24 Ergebnisgrößen, Speichern im Projektordner, Varianten, Vergleich, Laden (identisches Ergebnis), Projektordner verschieben, Variante laden, Löschen. Gibt `ALLE TESTS OK` aus. | 2–4 min |
| `venv\Scripts\python.exe tests\test_warnungen.py` | Hinweise zum Ergebnis ([32](32_warnungen.md)): Innenkanten-Erkennung, Winkel über die GUI (Innenkante, Lagerrand, Punktlast, Maximum an Singularität, Streckgrenze, große Verformung), Kontakt roh/geglättet und Breite. Gibt `ALLE TESTS OK` aus. | ~1 min |
| `venv\Scripts\python.exe tests\test_ui.py` | Bedienoberfläche ab v3.8.0 über die echte GUI ([34](34_ui.md)). Gibt `ALLE TESTS OK` aus. | ~1 min |
| `venv\Scripts\python.exe tests\test_result_export.py` |Variantenablage Format 2 ([29](29_ergebnis_export.md)): Kodierung (Fehlergrenze), Speichern/Laden ein Bauteil, Vorspannung, Baugruppe mit Kontakt, Schnitt, Format 1 lesbar, Verfeinerungsbudget, Schnitt im Vergleichsfenster (GUI). Gibt `ALLE TESTS OK` aus. | ~1 min |
| `venv\Scripts\python.exe tests\test_kontakt_knoten.py` | Kontakt-Kopplung je Knoten (CPU, ohne Solver; [25](25_kontakt.md) § 13). Gibt `ALLE TESTS OK` aus. | ~2 s |
| `venv\Scripts\python.exe tests\test_contact.py` | Kontakt-Regression am Solver (18 analytische Prüfungen: reibungsfrei Druck/Zug, Verbund, Spaltschluss, Haften, Gleiten) | ~1 min |
| `venv\Scripts\python.exe tests\test_geometry_edit.py` | Geometrie anpassen: alle Operationen mit Volumen- und Flächenprüfung, Ablauf über die GUI (Auswahl per Klick, Änderungen, Rückgängig, Randbedingungen folgen, Übernehmen, neu lösen, Prüfdialog bei gelöschter BC-Fläche). Gibt `ALLE TESTS OK` aus. | ~1 min |
| `venv\Scripts\python.exe tests\test_solver_konvergenz.py` | Konvergenz über die Querdehnzahl ν = 0,3 … 0,499 (Iterationsgrenzen, Stabilität des Glätters), Durchbiegung Kragbalken. Gibt `ALLE TESTS OK` aus. | ~1 min |
| `venv\Scripts\python.exe tests\locking_benchmark.py [--ziel] [--schnell]` | Messung, kein Regressionstest: Durchbiegung und Biegespannung über Voxel je Wandstärke und ν ([26](26_elementgenauigkeit_locking.md)) | 2–5 min |
| `venv\Scripts\python.exe tests\test_solver_physics.py` | Physik-Regression: Schwerkraft-Summe = m·g, Drehmoment ohne Resultierende und mit Mx = T, Schraubenvorspannung (Verkürzung, Sollkraft), Lagerarten, Cut-Cell-Fälle | ~1 min |
| `Solver_Validierung.bat` | **1-Klick-Test über alles**: Fenster („Alle Tests starten“) mit allen Validierungsfällen (Stand v5.2.7: 69 Fälle, `run_validation.py --list`; Gruppe „Präzise“ P1–P30 läuft allein und zuletzt) **und** allen Regressionstests aus `tests/` (`tests/test_*.py`, automatisch gefunden) (je Prüfung eine Zeile); schreibt `validation/REPORT.md` und `validation/HISTORY.md` | ~15 min |
| `venv\Scripts\python.exe validation\run_validation.py [--only FALL ...] [--list]` | dieselbe Suite in der Konsole; `--list` zeigt alle Fall-IDs (Regressionstests: `TEST_<Datei>`) | |

**pytest-Hülle (M12):** `venv\Scripts\python.exe -m pytest` führt jedes `tests/test_*.py` unverändert als eigenen
Prozess aus (`tests/conftest.py`, Konfiguration in `pyproject.toml`). Fehlschlag = Exit-Code ≠ 0 oder eine Ausgabezeile
„FAIL …“. Marker `gpu` (Standard) und `cpu`; ohne GPU: `-m "not gpu"` (aktuell `test_kontakt_knoten`, `test_lastfaelle`,
`test_result_export`, `test_p3c`, `test_submodell`; ~2 min). Ein Skript: `-k test_ui`, live mit `-s`.
**Nie parallel zu einer Suite oder einer anderen GPU-Rechnung** (GPU-Sperre). Installation: `pip install pytest ruff`.

Details zu Validierung und Tests: [30](30_validierung_tests.md).

> **Achtung:** Validierungsläufe schreiben versionierte Dateien fort (`validation/REPORT.md`, `HISTORY.md`,
> `history.jsonl`). Das ist gewollt (Protokoll), erzeugt aber Git-Änderungen.

## Offscreen-Betrieb (für Skripte/Tests)

```python
import os; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
app = QApplication([])
import src.main as M
w = M.MainWindow()
```

Dialoge werden in Tests durch Ersetzen der statischen Qt-Methoden gemockt (`QFileDialog.getSaveFileName`,
`QMessageBox.question`, `QInputDialog.getText`, …). Muster: `tests/test_saveload_gui.py`.

Hinweis für eigene Tests mit Maus-Events: Ein Dialog, dessen `exec` ersetzt wurde, ist nicht sichtbar
(Fenstergröße 0×0). Erst `dlg.show()` und `processEvents()`, sonst liefern Display/World-Umrechnungen Unsinn.
