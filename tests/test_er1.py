# testart: gpu
# ruff: noqa: F821  (Namen kommen per exec aus test_stellungen_anzeige.py)
"""Paket ER1 (Runde P, Nutzerprüfung NP1 N2/N3): Min/Max-Fähnchen in Stellungen, gespeicherte Pfade. Aufruf:
    venv\\Scripts\\python.exe tests\\test_er1.py        (~1 min, GPU, Hauptfenster ohne Bildschirm)

Rechnet den Schnapphaken P18 (nur Lastschritt 1, mehrere Stellungen) wie im Programm:
  A  Fähnchen: in jeder Stellung zeigen sie Max/Min des angezeigten Feldes (±1 %), sichtbar, nie leer/0
  B  Pfade: drei Pfade bleiben nebeneinander in der Liste, Haken blendet aus, Löschen, Speichern und Laden (3 Pfade)
Bilder: screenshots/ergebnisse/ER1_faehnchen_vorher.png, ER1_faehnchen_nachher.png, ER1_pfade.png
"""
import json
import os
import re
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402
import foto_hilfe                                                                            # noqa: E402

# Kopf (Fenster, Meldungen, Rechnung) aus dem Stellungstest übernehmen
_src = open(os.path.join(ROOT, "tests", "test_stellungen_anzeige.py"), encoding="utf-8").read()
_kopf = _src.split("# ------------------------------------------------------------------------------------------------ Teil A")[0]
exec(compile(_kopf, "test_stellungen_anzeige_kopf", "exec"))        # noqa: S102 – check, rechne, pump, meld, work, QFileDialog …

BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)


def faehnchen(w):
    """{'max': Wert, 'min': Wert} aus den Schildern der Fähnchen (Zahl mit deutschem Komma)."""
    out = {}
    for a in w.actors.get("minmax", []):
        if hasattr(a, "GetCaption"):
            m = re.match(r"(Max|Min): (-?[\d,]+(?:e[+-]\d+)?)", a.GetCaption())
            if m:
                out[m.group(1).lower()] = float(m.group(2).replace(",", "."))
    return out


def feld_extrema(w):
    name = w.active_scalar
    v = np.asarray(w.actors["results"][0].mapper.GetInput().point_data[name], dtype=float)
    v = v[np.isfinite(v)]
    return float(v.max()), float(v.min())


def nah(a, b, rel=0.01):
    return abs(a - b) <= rel * max(abs(b), 1e-12) + 1e-12


print("== A  Fähnchen in Stellungen", flush=True)
w = rechne(nur_schritt1)
n = w.stellung_slider.maximum()
check("Stellungen vorhanden", n >= 3, f"{n + 1} Bilder")
alle_ok, info = True, []
for pos in range(0, n):                                               # n = voller Lastschritt, davor die Stellungen
    w.stellung_slider.setValue(pos)
    pump(10)
    f, (mx, mn) = faehnchen(w), feld_extrema(w)
    sicht = all(a.GetVisibility() for a in w.actors.get("minmax", []))
    ok_ = ("max" in f and "min" in f and nah(f["max"], mx) and nah(f["min"], mn) and sicht)
    alle_ok &= ok_
    info.append(f"{pos}: Max {f.get('max')} / Feld {mx:.4g}")
    if pos == n // 2:
        foto_hilfe.foto(w, os.path.join(BILD, "ER1_faehnchen_nachher.png"), groesse=(1100, 700))
check("Fähnchenwerte = Max/Min des angezeigten Feldes (±1 %) und sichtbar in jeder Stellung", alle_ok, "; ".join(info))
# Vorher-Bild: Fähnchen des Vollbilds in einer Stellung stehen lassen (alter Stand)
w.stellung_slider.setValue(n)
pump(10)
w._st_minmax = lambda *_a: None                                      # früherer Stand: Fähnchen nicht nachführen
w.stellung_slider.setValue(n // 2)
pump(10)
foto_hilfe.foto(w, os.path.join(BILD, "ER1_faehnchen_vorher.png"), groesse=(1100, 700))
del w._st_minmax
w.stellung_slider.setValue(n)
pump(10)
f, (mx, mn) = faehnchen(w), feld_extrema(w)
check("Zurück im vollen Lastschritt: Fähnchen = Max/Min des Lastschritts", nah(f.get("max", -1), mx) and nah(f.get("min", -1), mn),
      f"{f} vs {mx:.4g}/{mn:.4g}")

print("== B  Pfade", flush=True)
surf = w.result_surface
P = np.asarray(surf.points)
if "_part" in surf.point_data:                                        # Pfade nur auf einem Körper (zusammenhängende Fläche)
    P = P[np.asarray(surf.point_data["_part"]) == int(np.bincount(np.asarray(surf.point_data["_part"]).astype(int)).argmax())]
bb = P.max(axis=0) - P.min(axis=0)
idx = np.argsort(P[:, int(np.argmax(bb))])
paare = [(idx[int(len(idx) * a)], idx[int(len(idx) * b)]) for a, b in ((0.1, 0.4), (0.3, 0.7), (0.5, 0.9))]
w.path_btn.setChecked(True)
for i0, i1 in paare:
    w._path_add_point(P[i0])
    w._path_add_point(P[i1])
    pump(5)
check("3 Pfade in der Liste, Haken gesetzt", len(w.pfade) == 3 and w.pfade_list.count() == 3
      and all(w.pfade_list.item(i).checkState() == Qt.Checked for i in range(3)), str([p["name"] for p in w.pfade]))
check("Alle drei gleichzeitig im Bild (aktiver rot + 2 weitere)", len(w.actors.get("path", [])) >= 1
      and len(w.actors.get("pfade", [])) >= 4, f"aktiv {len(w.actors.get('path', []))}, weitere {len(w.actors.get('pfade', []))}")
foto_hilfe.foto(w, os.path.join(BILD, "ER1_pfade.png"), groesse=(1100, 700))
w.pfade_list.item(0).setCheckState(Qt.Unchecked)
pump(5)
check("Haken aus: Pfad 1 ausgeblendet (Pfad bleibt gespeichert)", w.pfade[0]["sichtbar"] is False and len(w.pfade) == 3)
w.pfade_list.item(0).setCheckState(Qt.Checked)
pump(5)
w.pfade_list.setCurrentRow(1)
pump(5)
check("Zeile wählen macht den Pfad aktiv", w._pfad_aktiv == 1 and w._path_line is not None)
dlg = w.pfad_diagramm(2)
check("Doppelklick/Diagramm für gespeicherten Pfad", dlg is not None)
pfad_json = os.path.join(work, "er1_projekt", "er1_projekt.json")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (pfad_json, ""))
w.save_project_files()
d = json.load(open(pfad_json, encoding="utf-8"))
check("Projektdatei enthält 3 Pfade", len(d.get("pfade", [])) == 3, str(d.get("pfade", [])[:1]))
# Laden in neuem Fenster
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (pfad_json, ""))
w2 = M.MainWindow()
w2.resize(1500, 900)
w2.show()
pump(10)
w2.on_load_project()
pump(20)
check("Nach dem Laden: 3 Pfade in Liste, gleiche Endpunkte und Arten",
      len(w2.pfade) == 3 and w2.pfade_list.count() == 3
      and all(np.allclose(a["p0"], b["p0"]) and np.allclose(a["p1"], b["p1"]) and a["art"] == b["art"]
              for a, b in zip(w.pfade, w2.pfade)), str([p["name"] for p in w2.pfade]))
# Löschen
w.pfade_list.setCurrentRow(1)
w.pfad_loeschen()
pump(5)
check("Löschen entfernt genau einen Pfad", len(w.pfade) == 2 and w.pfade_list.count() == 2 and w.pfade[1]["name"] == "Pfad 3")
w.on_new_project()
pump(5)
check("Neues Projekt leert die Pfadliste", w.pfade == [] and w.pfade_list.count() == 0)
check("Keine Fehlermeldung", not [m for m in meld if m[0] == "critical"], str(meld[:2]))
print("ALLE BESTANDEN" if ok else "FEHLER", flush=True)
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
