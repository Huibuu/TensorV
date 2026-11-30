# 37 – Python-Schnittstelle (`src/fem_api.py`, ab v3.11.0)

[← Hauptdokument](00_INDEX.md)

Projekte ohne Fenster rechnen, z. B. Variantenrechnungen über Nacht (Roadmap I5.1). Gerechnet wird über das echte
Programm (`MainWindow`, unsichtbar, Qt „offscreen“) – die Ergebnisse sind dieselben wie im GUI und wie in der
Validierungs-Suite. Ein Makrorekorder für alle Klicks wurde bewusst nicht gebaut (Aufwand, Pflege).

## Beispiel

```python
import sys; sys.path.insert(0, r"<Programmordner>")
from src.fem_api import Projekt

p = Projekt(r"X:\Projekte\halter\halter.json")
print(p.randbedingungen)                       # Index, Typ, Subtyp, Wert, Anzeige
for F in (500, 1000, 2000):
    p.setze_wert("Kraft", [0, 0, -F])          # Randbedingung über einen eindeutigen Textteil oder den Index
    e = p.loese(voxel=2_000_000)               # gewünschte Voxelzahl – oder loese(aufloesung=Kante)
    print(F, e.maximum("Spannung Von-Mises (MPa)"), e.zusammenfassung())
    e.speichere_variante(f"F = {F} N")         # wie „Zwischenspeichern“ (Projektordner/varianten)
p.speichern()
```

Aufruf mit der Programmumgebung: `venv\Scripts\python.exe mein_skript.py`.

## `Projekt(pfad, erlaube_grosses_netz=False)`

`erlaube_grosses_netz=False`: die GPU-Speicherwarnung („Trotzdem rechnen?“) wird mit Nein beantwortet, `loese` meldet dann `RuntimeError` statt „out of memory“. Die Dialog-Ersetzungen (QMessageBox, Dateidialog) laufen als Kontextmanager und werden in `schliessen` zurückgebaut (v4.1.15).

| Methode / Eigenschaft | Wirkung |
|---|---|
| `randbedingungen` | Liste der Randbedingungen (`index`, `type`, `art`, `subtype`, `value`, `anzeige`, `key`; `art` = feste Kennung, ab v4.3.0, [11](11_randbedingungen.md)) |
| `setze_wert(wahl, wert, **zusatz)` | Wert ändern (Betrag oder Vektor); `wahl` = Index, Kennung (z. B. `"druck"`, nur bei genau einer Randbedingung dieser Art) oder eindeutiger Textteil von Subtyp/Anzeige; `zusatz` z. B. `remote_point=[…]`, `cyl_lock=[…]` |
| `setze_material(bauteil=None, E=…, nu=…, rho=…, Re=…)` | Werkstoff ändern: `bauteil=None` = Standardwerkstoff und alle Bauteile mit eigenem Werkstoff, sonst nur ein Bauteil (Index oder Name; legt dessen eigenen Werkstoff an, `part_materials`) (v4.1.15, M4) |
| `setze_temperatur(bauteil, dT, lastfall=None)` | Temperaturänderung ΔT (K) für ein Bauteil (Index, Name, `None` = alle), 0 entfernt sie; `lastfall=k`: ΔT nur in Lastfall k (Tabelle: ΔT in k, 0 in den übrigen). Der Werkstoff braucht α (`setze_material(alpha=1.2e-5)`). Siehe [47](47_waermedehnung.md) (v4.3.0, W1; Lastfalltabelle mit Werten seit W2) |
| `loese(aufloesung=None, voxel=None, streng=True)` | Netz erzeugen und lösen → `Ergebnis`. Das alte Ergebnis wird vorher verworfen (kein Ergebnis des vorigen Durchlaufs mehr). `streng=True`: `RuntimeError` mit den letzten Meldungen bei Fehlschlag **oder Nicht-Konvergenz** (v4.1.15, H3) |
| `topologie(volumen=None, aufloesung=None, voxel=None, lastfaelle=None, ziel="steifigkeit", sigma_zul=None)` | Topologieoptimierung (ab v3.13.0, [39](39_topologieoptimierung.md)): Zielvolumen als Anteil bzw. (ab v3.14.0) `ziel="spannung"` mit `sigma_zul`; `lastfaelle` = Nummer je Last → dict `density`, `history`, `converged`, `check` (je Lastfall), `surface` (Form mit Feldern, `.save("form.stl")`) |
| `setze_schritt(wahl, schritt=None, faktoren=None)` | Lastschritte (ab v4.3.2, L2b, [48](48_lastschritte.md)): **Schraube** `schritt=k` = Anziehschritt (ganze Zahl ≥ 1, Standard 1; danach eingefrorene Verkürzung); **Last, vorgegebene Verschiebung, Schwerkraft, ΔT** `faktoren={Schritt: Faktor}` (Wert × Faktor im Schritt, fehlender Schritt = 0), `schritt=k` = Kurzform für `{k: 1.0}`; ohne Angabe wird die Angabe entfernt (Standard: 0 vor dem letzten, 1 im letzten Schritt). Lager nehmen keine Angabe an. Ungültig → `bc_arten.SchrittFehler` (ein `ValueError`), die Randbedingung bleibt unverändert. Schrauben mit Last ohne Angabe rechnen von selbst zwei Schritte |
| `setze_lastfall(wahl, nummer)` | Last einem Lastfall zuordnen (ab v3.15.0, [11](11_randbedingungen.md)); `loese()` rechnet dann alle Lastfälle |
| `lastfaelle` | Nummern der Lastfälle |
| `zeige_lastfall(nummer)` | nach `loese()`: Lastfall anzeigen → `Ergebnis` dieses Lastfalls |
| `speichern(pfad=None)` | Projekt mit den geänderten Werten speichern – ohne Dialog in die Projektdatei bzw. nach `pfad`; Rückgabe: Pfad (bis v3.14.0 öffnete sie den Speichern-Dialog und wartete ohne Fenster unbegrenzt) |
| `meldungen` | Dialogtexte (Warnungen), die ohne Fenster nicht angezeigt werden |
| `schliessen()` | Fenster schließen |

**Einheiten (ab v4.2.27, F16):** Die Schnittstelle rechnet und liefert immer in **mm, N, MPa, Nm** (Werte in `setze_wert`,
`setze_material`, `randbedingungen[…]["value"]`, `Ergebnis`). Das im Projekt gespeicherte Anzeigesystem (`"units"`) wirkt nur auf
Texte: die Beschriftung `anzeige` einer Randbedingung steht in den Einheiten des Projekts (z. B. „… kN“), der Wert daneben bleibt
in N. Projekte ohne Eintrag = mm, N, MPa, Nm (Stand bis v4.2.26).

## `Ergebnis`

| Methode | Wirkung |
|---|---|
| `felder` | Namen der Knotenfelder (wie die Ergebnisart-Auswahl) |
| `feld(name)` | Knotenwerte |
| `werte_an(punkte, name)` | Werte an beliebigen Punkten (n, 3) mit den FE-Ansatzfunktionen, außerhalb NaN |
| `maximum(name)` / `minimum(name)` | (Wert, Punkt) auf der Ergebnisfläche (unverformte Lage) |
| `schnittkraefte(ursprung, normale)` | Schnittkräfte wie im GUI ([14](14_schnittansicht.md)): `N`, `Q`, `M_b`, `M_t`, `F`, `M`; Vorzeichen seit v4.2.17 wie im Hauptfenster: F, M = Wirkung des weggeschnittenen auf den sichtbaren Teil (Seite der Normale), N > 0 Zug |
| `hinweise()` | Hinweise zum Ergebnis wie im Auswertungsbaum ([32](32_warnungen.md)) |
| `zusammenfassung()` | konvergiert, Iterationen, Voxel, Dauer, max. Von-Mises, max. Verschiebung, Kontakt-/Schraubenkräfte |
| `schritte` / `nummer` | Zahl der Lastschritte N der Rechnung (1 ohne Schritte) bzw. Nummer des Schritts, zu dem dieses Ergebnis gehört (bei der Rechnung selbst N); `zusammenfassung()` trägt bei N > 1 `schritte` und `schritt` ein |
| `schritt(k)` | Ergebnis des Lastschritts k = 1…N (ab v4.3.2, L2b): Schritt N ist das Ergebnis selbst; ein früherer Schritt ist ein `SchrittErgebnis` mit denselben Methoden `felder`, `feld`, `werte_an`, `maximum`/`minimum` (an den Knoten), `schnittkraefte`, `zusammenfassung`, `schraubenkraefte`, `kontakt`, `daten`. Die Anzeigefelder werden beim ersten Zugriff aufgebaut (das Fenster zeigt den Schritt kurz an und danach wieder den letzten); Solver-Namen wie `nodal_stress_vm` gehen ohne Umweg. `bericht`, `hinweise`, `submodell`, `speichere_variante` gelten nur für den letzten Schritt (`NotImplementedError`); `k` außerhalb 1…N → `IndexError` |
| `schraubenkraefte` / `kontakt` | Kraft je Schraube (N) bzw. Kontaktzusammenfassung je Kontaktdefinition in diesem Schritt |
| `speichere_variante(name)` | als Variante ablegen (Vergleichsfenster) |
| `bericht(pfad, groessen=None, lastfaelle=None, nahaufnahmen=True, verformung="auto")` | Rechenbericht als PDF (ab v4.3.2, D2, [49](49_autodokumentation.md)) mit `<Name>.html` daneben; ohne `groessen`/`lastfaelle` der Standardbericht für den angezeigten Lastfall, sonst der angepasste Bericht (Größen wie in der Ergebnisart-Auswahl, Verschiebung immer dabei; Lastfallnummern; Nahaufnahmen der schlimmsten Stellen je Größe; Verformung "auto", "fenster" oder Faktor); Rückgabe dict `pdf`, `html`, `seiten`, `dauer_s`, `groesse_b`, `bilder`; veraltetes Ergebnis → `postprocessing.bericht.BerichtFehler` |
| `submodell(kasten, aufloesung=64, name=None, als_variante=False)` | Submodell ([38](38_submodell.md)) → `SubmodellErgebnis` mit `werte_an(punkte, name)`, `maximum(name)`, `bericht`, `variante` |

## Kommandozeile (`src/fem_cli.py`, ab v4.1.15, F20)

```
venv\Scripts\python.exe -m src.fem_cli projekt.json --voxel 2e6 [--wert "Kraft=0,0,-1000"] [--variante NAME]
```

Druckt `zusammenfassung()` als JSON (Exit-Code 1 und `{"fehler": …}` auf stderr bei Fehlschlag/Nicht-Konvergenz). `--wert` mehrfach möglich (Name oder Index `=` Betrag bzw. Vektor), `--aufloesung N` statt `--voxel`, `--grosses-netz` beantwortet die Speicherwarnung mit Ja. Getestet: `beispiele/lochplatte/Lochplatte.json`, 2·10⁵ Voxel → konvergiert nach 91 Iterationen, max. Von-Mises 35,19 MPa, 6 s.

## Test

`tests/test_submodell.py` (in der Suite): H3 laden, lösen, Wert am Punkt = Validierung (−12,93 %), Maximum an der
Bohrung, Schnittkraft 500,00 N, Submodell, doppelte Kraft über `setze_wert` → doppelte Spannung (52,247 / 52,247 MPa).
