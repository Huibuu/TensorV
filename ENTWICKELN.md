# Weiterentwickeln in der eigenen Kopie

TensorV steht unter der Apache License 2.0. Sie dürfen das Programm kopieren, ändern und weitergeben, wenn Sie die Lizenz und
den Haftungsausschluss beibehalten. Diese Seite erklärt, wie Sie in **Ihrer eigenen Kopie** (Fork) arbeiten und wie Sie
Fehler melden oder Änderungen vorschlagen.

> **Was gilt hier?** Der Hauptzweig dieses Repositorys gehört dem Inhaber; nur er schreibt dorthin. Ihre Arbeit bleibt in Ihrer
> Kopie. Fehlermeldungen (Issues) und Änderungsvorschläge (Pull Requests) sind **erwünscht**: der Inhaber schaut sie sich an und
> übernimmt nur, was er freigibt.

## 1. Einrichten

Voraussetzungen: Windows 10/11, Python 3.12 oder neuer, für Rapid eine NVIDIA-Grafikkarte mit aktuellem Treiber.

```bat
git clone https://github.com/<Ihr-Konto>/TensorV.git
cd TensorV
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements-dev.txt
venv\Scripts\python.exe src\main.py
```

`requirements-dev.txt` enthält zusätzlich pytest und ruff. Für einen exakt reproduzierbaren Aufbau gibt es
`requirements-lock.txt` (alle Pakete samt Unterpaketen). Der Rechenkern für Exact (CalculiX, Gmsh) wird **nicht** mitgeliefert:
im Programm unter Einstellungen → **Rechenkern einrichten** (Einzelheiten und Lizenzen:
[dokumentation/51_praezisionsrechnung.md](dokumentation/51_praezisionsrechnung.md), [dokumentation/50_lizenzen.md](dokumentation/50_lizenzen.md)).

## 2. Aufbau des Codes

| Ordner / Datei | Inhalt |
|---|---|
| `src/main.py` | Hauptfenster (`MainWindow`), Start des Programms |
| `src/fenster/` | Teile des Hauptfensters nach Themen (Randbedingungen, Bauteile, Ergebnisanzeige, Exact, Bericht …) |
| `src/ui/` | wiederverwendbare Bedienelemente (Band, Reiter, Bedienfenster, Diagramme, Hilfe, Startseite) |
| `src/geometry/` | CAD-Import, Voxelisierung, Geometrie ändern |
| `src/physics/` | Rapid-Löser auf der Grafikkarte (Warp): Löser, Multigrid, Cut-Cells, Kontakt, Wärme, Topologie |
| `src/praezise/` | Exact: Auftrag, Vernetzung (Gmsh), CalculiX-Eingabe und -Lauf, Ergebnisse lesen |
| `src/postprocessing/` | Auswertung, Bericht (PDF), Export, Messen, Konvergenzstudie |
| `src/fem_api.py` | Python-Schnittstelle: Projekte ohne Fenster laden, rechnen, auswerten |
| `tests/` | Regressionstests (`test_*.py`), Hilfsmittel (`gui_like.py`, `testhelfer.py`) |
| `validation/` | Validierungsfälle gegen analytische Lösungen und Literaturwerte, Läufer `run_validation.py`, Bericht `REPORT.md` |
| `beispiele/` | Beispielmodelle (Lochplatte, Kragbalken, Schnapphaken, Kühlkörper, Topologie) |
| `dokumentation/` | Beschreibung aller Teile; Einstieg [dokumentation/00_INDEX.md](dokumentation/00_INDEX.md) |
| `vorlagen/` | PowerPoint-Vorlage für den Bericht |

Die Dokumentation ist größer als der Code. **Lesen Sie nicht alles:** im Inhaltsverzeichnis den passenden Abschnitt suchen und
nur ihn lesen. Maßgeblich sind Datei- und Funktionsnamen, Zeilenangaben sind nur Orientierung.

## 3. Tests

Jedes `tests/test_*.py` ist ein eigenes Skript und rechnet **wie die Oberfläche** (`tests/gui_like.py`), ohne Abkürzungen.
Die Testart steht im Skriptkopf (`# testart: cpu|gpu|ccx|schwer`).

```bat
venv\Scripts\python.exe -m pytest -m "not gpu"            :: ohne Grafikkarte
venv\Scripts\python.exe -m pytest -k test_gh1 -s          :: ein Skript mit Ausgabe
venv\Scripts\python.exe tests\testhelfer.py tests\test_gh1.py   :: wie die pytest-Hülle, ein Skript direkt
venv\Scripts\python.exe validation\run_validation.py --list     :: alle Validierungsfälle
venv\Scripts\python.exe validation\run_validation.py --only T01_Zugstab_Kraft K4_Hertz_Zylinder
```

Die **volle Validierung** (`validation\run_validation.py` oder `Solver_Validierung.bat`) rechnet alle Fälle auf der Grafikkarte
und dauert etwa eine halbe Stunde; der Bericht steht danach in `validation/REPORT.md`. Starten Sie nie zwei Rechnungen oder
Suiten gleichzeitig auf derselben Grafikkarte (Zeiten und Speicher verfälschen sich). Die Gruppe „Präzise“ (Exact) braucht den
Rechenkern und läuft auf dem Prozessor.

## 4. Regeln, die sich bewährt haben

* **Toleranzen, Sollwerte und Tests nie lockern.** Ein roter Test bleibt rot und wird ehrlich berichtet. Die Toleranz der
  Validierung ist höchstens ±5 %.
* **Erst analysieren und mit Zahlen belegen, dann ändern.** Jeder Versuch – auch ein verworfener – gehört mit Messwerten in die
  Dokumentation, damit niemand ihn wiederholt.
* **Eine Solvervariante.** Schalter für Varianten sind nur während der Entwicklung erlaubt; was nichts bringt, fliegt wieder raus.
* **CalculiX:** der Rechenkern wird nicht verändert (kein Patch, kein eigener Build), nur Eingabe und Schrittaufbau. Nur der
  PaStiX-Gleichungslöser läuft mehrkernig (auch mit Kontakt); SPOOLES immer einkernig (mehrkernig stürzte mit Kontakt ab und lieferte
  ohne Kontakt sporadisch falsche Ergebnisse). `src/praezise/ccx_lauf.py` regelt das, bitte nicht umgehen.
* **Lizenzen:** vor jeder neuen Bibliothek die Lizenz prüfen und in `dokumentation/50_lizenzen.md` und `THIRD_PARTY_NOTICES.md`
  eintragen. Im Programmprozess nur MIT, BSD, Apache-2.0, PSF, MPL-2.0 und LGPL (austauschbare Bibliothek). GPL nur als eigenes
  Programm, das über Dateien angesprochen wird (so laufen Gmsh und CalculiX). Kein GPL-Qt-Modul (zum Beispiel Qt Charts). Fremde
  Daten, Geometrien und Icons nur mit geklärter Herkunft.
* **Sprache:** Kommentare, Dokumentation, Oberflächentexte und Meldungen sind deutsch, Bezeichner meist englisch.
* **Dokumentation pflegen:** Änderungen am Verhalten gehören in den passenden Abschnitt unter `dokumentation/`.
* **Eigene Bilder und Berichte:** zu jeder Rechnung am besten ein Bild (zum Beispiel Von-Mises-Schnitt), damit man das Ergebnis
  ansehen kann, nicht nur lesen.
* Keine vertraulichen Modelle als Beispiel oder in Fehlermeldungen anhängen.

## 5. Fehler melden

Auf GitHub unter **Issues → New issue → „Fehler melden“**. Bitte angeben: Programmversion (Einstellungen → Über TensorV), Rapid
oder Exact, die Schritte zum Nachstellen, was Sie erwartet haben und was passiert ist, ein Bild, und wenn möglich ein
Beispielmodell **ohne vertrauliche Daten**. Im Programm erzeugt Einstellungen → **Fehlerbericht speichern** eine Datei, die Sie
anhängen können (persönliche Angaben darin werden entfernt, bitte trotzdem kurz prüfen).

## 6. Vorschlag einreichen

1. Fork anlegen, in einem eigenen Zweig arbeiten (`git switch -c mein-vorschlag`).
2. Änderung klein halten und eine Sache pro Vorschlag.
3. Passende Tests ergänzen oder anpassen; `pytest -m "not gpu"` und die betroffenen Validierungsfälle müssen grün sein. **Keine
   Toleranz und keinen Sollwert lockern.**
4. Dokumentation anpassen, neue Bibliotheken mit Lizenz eintragen.
5. Pull Request öffnen und beschreiben: was, warum, womit getestet (Zahlen, Bild).

Der Inhaber prüft jeden Vorschlag und übernimmt nur, was er freigibt. Mit dem Einreichen stimmen Sie zu, dass Ihr Beitrag unter
der Apache License 2.0 steht (Abschnitt 5 der Lizenz).
