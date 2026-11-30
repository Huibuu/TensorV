# 12 – Projekt: Ordnerstruktur, Speichern, Laden, Neues Projekt

[← Hauptdokument](00_INDEX.md)

## Projektordner

Seit v2.3.1 ist jedes Projekt ein eigener Ordner mit allen Eingabedaten und Ergebnissen:

```
<Projekt>\
  <Projekt>.json            Aufbau (Randbedingungen, Material, Netz-/Solver-Einstellungen, Schwerkraft)
  <Projekt>_model.<ext>     Kopie des CAD-Modells (immer kopiert, keine Verlinkung)
  varianten\                gespeicherte Ergebnisse (siehe 15_varianten_vergleich.md)
    <JJJJMMTT_hhmmss>_<Name>\
      ergebnis.npz          Knotenfelder (Format 2, ab v3.3.0) bzw. Felder der Fläche (Format 1)
      aufbau.json           Aufbau zum Zeitpunkt des Speicherns (als Projekt ladbar)
      modell.<ext>
    _geometrie\vox_<hash>.npz, cad_<hash>.npz   (Format 1: geom_<hash>.npz), gemeinsam für gleiche Geometrie
  screenshots\              Vorschlagsordner für Screenshots
```

## Projekt-JSON (`_collect_project_data`)

`units` (ab v4.2.27, F16) ist das gewählte Anzeigesystem; **alle Werte in der Datei bleiben mm, N, MPa, Nm.** Fehlt der Schlüssel
(alte Projekte, Varianten), gilt mm, N, MPa, Nm; `load_project_file` setzt das System vor dem Wiederherstellen der Randbedingungen
(`MainWindow.set_units`). Der gespeicherte Text `display` der Randbedingungen steht in den Einheiten zur Speicherzeit und wird
beim Laden aus dem Wert neu gebildet.

```json
{
  "cad_path": "Halter_model.step",
  "material": {"E": 210000.0, "nu": 0.3, "rho": 7.85},
  "material_units": "MPa",
  "units": {"laenge": "mm", "kraft": "N", "spannung": "MPa", "moment": "Nm"},
  "pitch": 0.6250,
  "res_preset_index": 1,
  "resolution": 160,
  "cut_cells": true,
  "gravity": {"enabled": false, "vector": ["0", "0", "-9.81"]},
  "bcs": [
    {"type": "support", "art": "fest", "subtype": "Fest (XYZ gesperrt)", "value": "",
     "hashes": ["PLANE_600.000_-50.000_0.000_0.000"], "key": "bc_0_PLANE_...",
     "display": "Fest (XYZ gesperrt)", "torque_center": [-50.0, 0.0, 0.0]}
  ],
  "part_materials": {"1": {"E": 70000.0, "nu": 0.34, "rho": 2.7}},
  "contacts": [
    {"part_a": 0, "part_b": 1, "type": "bonded", "mu": 0.2, "search": 0.61, "close_gap": 0.02}
  ]
}
```

* `cad_path`: relativ zum Projektordner (beim Speichern immer die Kopie); ältere Projekte können absolute Pfade haben.
* `pitch`: wenn gesetzt, wird beim Laden **automatisch voxelisiert**.
* `resolution`: Kanten-Auflösung (Spinbox „Voxel anzahl“); wird **nach** dem Preset gesetzt, weil das Preset die Spinbox überschreibt.
* `gravity.vector`: Strings (Texte der Eingabefelder).
* `bcs[].art` (ab v4.3.0, A1/M1): feste Kennung der Randbedingung (`fest`, `gleitend`, `druck`, … Liste und Tabelle Text → Kennung
  in [11](11_randbedingungen.md) „Kennungen“), zusätzlich zu `subtype` und `display` (alle bisherigen Felder bleiben, ältere
  Programmstände ignorieren `art`). **Fehlt `art`** (Projekte bis v4.2.x), wird die Kennung beim Laden aus Typ und Text abgeleitet;
  widerspricht sie dem Text oder ist unbekannt, meldet das Programm es („Randbedingungen unvollständig“) und bildet sie aus
  dem Text; ein unbekannter Text wird nicht still übernommen.
* `bcs[].hashes`: `face_hash` je Fläche; daraus werden die Flächen beim Laden wiedergefunden. Faces/Netze werden nicht gespeichert.
* `part_materials` (ab v2.6.0): Werkstoff je Bauteil-Index (Reihenfolge der Solids im STEP); fehlt = `material`.
* Werkstoff-Dicts können ab v3.5.0 den optionalen Schlüssel `"Re"` (Streckgrenze in MPa) enthalten; fehlt er, wird
  nicht gegen die Streckgrenze geprüft ([32](32_warnungen.md)). Ältere Programmversionen ignorieren ihn.
* `contacts` (ab v2.6.0): Kontaktdefinitionen ([25](25_kontakt.md)). **Fehlt der Schlüssel** (ältere Projekte), gelten die
  beim Import erkannten Kontakte (Verbund) – ältere Baugruppen rechnen damit wie zuvor verbunden.
* Modell-Austausch: gleiche Bauteilanzahl → Kontakte und Werkstoffe werden übernommen, sonst neu erkannt.

## Speichern

`on_save_project()` (Knopf „Projekt Speichern“):
* kein CAD → Warnung
* kein Ergebnis (`_has_result()` falsch) → direkt `save_project_files()`
* sonst Dialog **Nur Projekt / Nur Ergebnis / Beides / Abbrechen** (Standard seit v5.3.24, SP1: **Nur Projekt**; der Text nennt die Zahl der
  schon vorhandenen Varianten). „Nur Ergebnis“ = `on_save_snapshot()`; „Beides“ = erst Projekt, dann Variante. Varianten entstehen nur auf diese
  ausdrückliche Wahl, über „Variante speichern“ oder die Python-Schnittstelle – nie nebenbei (auch „Alle vergleichen“ legt im Projekt nichts ab).
  Nach dem Ablegen nennt die Statusleiste die Zahl der Varianten im Ordner. Ist weniger als 1,5 GB Arbeitsspeicher frei, werden zuerst die
  Zwischenspeicher abgegeben (`_ram_freimachen_wenn_knapp`); reicht es dann nicht, kommt eine Warnung und die Variante wird nicht gespeichert.

`save_project_files()` → `True/False`:
1. `QFileDialog.getSaveFileName` (vorbelegt mit `project_file`)
2. Projektname = Dateiname ohne Endung. **Liegt die gewählte Datei bereits in einem gleichnamigen Ordner**
   (erneutes Speichern), wird kein weiterer Unterordner angelegt; sonst `<Elternordner>\<Name>\`.
3. CAD-Datei als `<Name>_model<ext>` kopieren (übersprungen, wenn Quelle = Ziel; Schutz vor WinError 32)
4. JSON über Temp-Datei + `os.replace` schreiben (bei Fehlern bleibt das alte Projekt intakt)
5. `project_file` = neue JSON, `cad_path` = Modellkopie

## Laden

`on_load_project()` → Dateidialog → `load_project_file(path)` (getrennt, damit das Vergleichsfenster Varianten laden kann):

1. JSON lesen, `cad_path` (relativ → zum JSON-Ordner) prüfen
2. `on_new_project()` (alles verwerfen – verhindert doppeltes Anhängen)
3. `project_file` setzen; **Ausnahme:** Datei `aufbau.json` in einem Ordner unter `varianten\` → `project_file = None`
   (Variante ist ein Archivstand; neue Varianten sollen nicht darin verschachtelt werden)
4. `on_import_cad(cad_path)`
5. Material (alte Projekte ohne `material_units` → E·1000, GPa→MPa), `pitch`, Preset, Auflösung, Cut-Cells, Schwerkraft
6. Randbedingungen: alle Flächen aller Bauteile hashen; je gespeichertem Hash exakte Suche, sonst tolerant
   (gleicher Typ, max. Abweichung von Fläche/X/Y/Z ≤ 1e-2). Gefundene Flächen →
   `_apply_bc_to_selection(..., override_faces=[{"face", "mesh", "hash", "part_idx"}])`.
   Fehlende Flächen → Meldung „Randbedingungen unvollständig“ mit Liste.
7. Wenn `pitch` gesetzt → `on_voxelize()`

Grenze: Hat sich die STEP-Datei eines Projekts außerhalb des Programms geändert, findet der Hash-Abgleich verschobene
Flächen nicht. Für bewusste Modelländerungen sind „Modell austauschen“ ([16](16_modell_austausch.md)) und
„Geometrie anpassen“ ([18](18_geometrie_anpassen.md)) gedacht. Ein mit „Geometrie anpassen“ geändertes Modell liegt
bis zum Speichern in `%TEMP%\fem_geometrie_anpassung` und wird beim Speichern als `<Name>_model.stp` in den
Projektordner kopiert.

## Neues Projekt (`on_new_project`)

Setzt **alles** zurück: Schnittansicht beenden (inkl. Werkzeug), Auswahl, Bauteile, BCs, CAD-Pfad, LOD, Hover-Caches,
`plotter.clear()` (danach Lichter neu: `remove_all_lights()` + `enable_lightkit()`, sonst unbeleuchtete Ergebnisse),
Textfarbe, Orientierungswidget, `actors`, Ergebnisse und Caches, `project_file = None`, `pitch = None`, Material Baustahl,
Preset „Grob“, Auflösung 64, Cut-Cells an, Schwerkraft aus (0/0/−9.81), beide Bäume leeren, Messungen löschen.

**Rückfrage (UA5, v5.2.0, U23):** der Knopf „Neues Projekt“ (Strg+N) ruft `on_new_project_fragen`: bei ungespeicherten Änderungen
erscheint „Speichern / Verwerfen / Abbrechen“ (wie beim Schließen, gemeinsam `_ungespeichert_fragen`); Abbrechen oder ein
fehlgeschlagenes Speichern lassen das Projekt unverändert. `on_new_project` bleibt der Rücksetzer ohne Rückfrage.

**Vorschaubild (UA5, U50):** `<Projekt>_vorschau.png` zeigt immer die isometrische Gesamtansicht (eigene Kamera, Kamera des Nutzers
bleibt), nicht die Ansicht beim Speichern; gilt auch für Präzise-Projekte. Nach dem Laden eines Projekts mit (Präzise-)Ergebnis sind
Rechnen, Ergebnisse und Bericht abgehakt (`_update_steps`).

Wird intern auch von `load_project_file` und `_apply_model_swap` (Modell-Austausch und Geometrie anpassen) benutzt (Einstellungen werden dort vorher gesichert und danach zurückgesetzt).

## Werkstoff je Lastfall `load_case_materials` (MS2, v5.3.103)
* `load_case_materials`: `{"2": {"0": {Werkstoff-Dict}}}` – eigener Werkstoff von Bauteil 0 in Lastfall 2 (Materialstudie,
  [11](11_randbedingungen.md) „Materialstudie“). **Nur geschrieben, wenn vorhanden** – Projekte ohne Materialstudie bleiben Schlüssel
  für Schlüssel gleich; fehlt der Schlüssel (Altprojekte), gilt in jedem Lastfall der Grundwerkstoff.
* **Projektformat bleibt 2** (Entscheid MS2): Eine ältere Programmversion ignoriert den Schlüssel und würde die Lastfälle der Studie
  mit dem Grundwerkstoff rechnen. Ein Formatsprung auf 3 hätte jedes neu gespeicherte Projekt für ältere Versionen gesperrt und
  bei jedem Altprojekt eine Sicherungskopie erzeugt; vor dem Release gibt es keine älteren Versionen im Umlauf.
* Rückgängig: Teil des Zustands (`rueckgaengig._ru_zustand`) und der Prüfsumme „Ergebnis wieder gültig“.
