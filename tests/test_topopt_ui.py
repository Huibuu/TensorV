# testart: gpu
"""
Oberfläche der Topologie für Baugruppen (TO3, ab v5.3.4, Doku 39 „Bedienung“) – Fenster „Baugruppe festlegen“,
Prüfliste, Speichern/Laden, Ergebnisanzeige (feste Teile grau) und Export vereinigt / nur optimiertes Teil.
Modell wie test_topopt_baugruppe: Block mit Bohrung (fest, Stahl) + Quader darauf (Bauraum, Aluminium).
  a) Prüfliste (reine Funktion): kein Bauteil „optimieren“, Kontakt nicht Verbund, Wand < 2 Voxel, min > max, Hinweise
  b) Fenster direkt: Rollen/Wandmodus/Wandzeile → werte(), OK gesperrt bei Fehler, Flächenwahl-Zähler
  c) Ablauf im Hauptfenster: Fenster „Weiter“ übernimmt die Angaben (mit Projektdatei-Eintrag), „Abbrechen“ ändert nichts
  d) kurze Rechnung: Ergebnis zeigt feste Teile grau, Bericht nennt Rollen, STL vereinigt größer als nur optimiert
Bild: screenshots/ergebnisse/TO3_fenster.png (Fenster) und TO3_ergebnis.png
"""
import os
import sys
import json
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


import gui_like as G                                                    # noqa: E402
from src.geometry.importer import load_step_parts                       # noqa: E402
from build123d import Box, Cylinder, Pos, Compound, export_step         # noqa: E402
from PySide6.QtWidgets import QMessageBox, QApplication                 # noqa: E402
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: None))
setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
from src.fem_api import Projekt                                         # noqa: E402
from src.ui import topologie_baugruppe as TB                            # noqa: E402

STAHL = {"name": "Stahl", "E": 210000.0, "nu": 0.3, "rho": 7.85}
ALU = {"name": "Aluminium", "E": 70000.0, "nu": 0.33, "rho": 2.7}
AUFL = 16
work = tempfile.mkdtemp(prefix="fem_to3_")
BLOCK = Pos(20, 10, 5) * Box(40, 20, 10) - Pos(30, 10, 5) * Cylinder(4, 10)
BAU = Pos(20, 10, 20) * Box(40, 20, 20)
VERBUND = [{"part_a": 0, "part_b": 1, "type": "bonded", "mu": 0.2, "search": 0.2, "close_gap": 0.02}]


def _hash(parts, k, z):
    for f in parts[k]["shape"].faces():
        if str(f.geom_type).split(".")[-1] == "PLANE" and abs(f.center().Z - z) < 1e-6 and abs(f.normal_at().Z) > 0.99:
            return G.face_hash(f)
    raise RuntimeError(f"Fläche z={z} an Teil {k} fehlt")


step = os.path.join(work, "to3.step")
export_step(Compound(children=[BLOCK, BAU]), step)
parts = load_step_parts(step)
daten = {"cad_path": step, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.5, "resolution": AUFL,
         "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
         "bcs": [{"type": "support", "subtype": "Fest (XYZ gesperrt)", "value": "", "hashes": [_hash(parts, 0, 0.0)],
                  "display": "Fest (XYZ gesperrt)", "torque_center": None},
                 {"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)", "value": [0.0, 0.0, -1000.0],
                  "hashes": [_hash(parts, 1, 30.0)], "display": "Vektor [0, 0, -1000] N", "torque_center": None}],
         "contacts": VERBUND, "part_materials": {"0": dict(STAHL), "1": dict(ALU)},
         "topologie_baugruppe": {"rollen": ["fest", "optimieren"], "wand_modus": "gemeinsam"}}
pfad = os.path.join(work, "to3.json")
json.dump(daten, open(pfad, "w", encoding="utf-8"))
bild_dir = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(bild_dir, exist_ok=True)

try:
    # ------------------------------------------------------------------ a) Prüfliste
    def stufen(m):
        return [s for s, _ in m]
    m = TB.pruefliste(["fest", "sperr"], "gemeinsam", [], VERBUND, 1.5)
    check("a1 kein Bauteil „optimieren“ → Fehler mit Erklärung", "fehler" in stufen(m) and any("Bauraum" in t for _, t in m), m)
    m = TB.pruefliste(["fest", "optimieren"], "gemeinsam", [], [dict(VERBUND[0], type="frictionless")], 1.5)
    check("a2 Kontakt nicht Verbund → Fehler", "fehler" in stufen(m) and any("Verbund" in t for _, t in m), m)
    m = TB.pruefliste(["fest", "optimieren"], "gemeinsam", [{"teil": 1, "flaechen": ["h"], "min": 2.0, "max": 0.0}], VERBUND, 1.5)
    check("a3 Wand kleiner als zwei Voxel → Fehler", any(s == "fehler" and "zwei Voxel" in t for s, t in m), m)
    m = TB.pruefliste(["fest", "optimieren"], "gemeinsam", [{"teil": 1, "flaechen": ["h"], "min": 6.0, "max": 4.0}], VERBUND, 1.5)
    check("a4 min größer als max → Fehler", any(s == "fehler" and "größer als die größte" in t for s, t in m), m)
    m = TB.pruefliste(["fest", "optimieren"], "gemeinsam", [{"teil": 0, "flaechen": ["h"], "min": 4.0, "max": 0.0}], VERBUND, 1.5)
    check("a5 gültige Wand: kein Fehler, Hinweis „Bauteil nicht optimieren“ und „wirkt noch nicht“",
          "fehler" not in stufen(m) and sum(t.startswith("Wand je Fläche") or "wirkt" in t for _, t in m) >= 2, m)
    m = TB.pruefliste(["fest", "optimieren"], "gemeinsam", [], [], 1.5)
    check("a6 keine Kontakte → Hinweis (kein Fehler)", stufen(m) == ["hinweis"], m)
    check("a7 sauberer Fall: keine Meldung", TB.pruefliste(["fest", "optimieren"], "getrennt", [], VERBUND, 1.5) == [])

    # ------------------------------------------------------------------ b) Fenster direkt
    app = QApplication.instance() or QApplication([])
    fw = TB.BaugruppeFenster(None, ["Block", "Bauraum"], ["Stahl", "Aluminium"], daten["topologie_baugruppe"], VERBUND, 1.5)
    check("b1 Rollen aus den Daten übernommen", fw.werte()["rollen"] == ["fest", "optimieren"], fw.werte())
    fw.rollen_box[1].setCurrentIndex(TB.ROLLEN.index("fest"))
    check("b2 kein Bauteil optimieren → Weiter gesperrt, Meldung sichtbar",
          not fw.ok_btn.isEnabled() and "Bauraum" in fw.liste.text(), fw.liste.text())
    fw.rollen_box[1].setCurrentIndex(TB.ROLLEN.index("optimieren"))
    check("b3 wieder gültig → Weiter frei", fw.ok_btn.isEnabled())
    fw.rb_get.setChecked(True)
    check("b4 Wandmodus getrennt", fw.werte()["wand_modus"] == "getrennt")
    fw.auswahl_aktualisieren([(1, "h1"), (1, "h2"), (0, "h3")])
    check("b5 Knopf zeigt Zahl der gewählten Flächen", "(3)" in fw.dazu_btn.text() and fw.dazu_btn.isEnabled(), fw.dazu_btn.text())
    fw._flaechen_dazu()
    wf = fw.werte()["wand_flaechen"]
    check("b6 eine Zeile je Bauteil mit Hashes", len(wf) == 2 and wf[0]["flaechen"] == ["h1", "h2"] and wf[1]["teil"] == 0, wf)
    fw.wand.cellWidget(0, 1).setValue(4.0)
    check("b7 Wert min im Datenformat (intern mm)", abs(fw.werte()["wand_flaechen"][0]["min"] - 4.0) < 1e-9)
    fw.wand.setCurrentCell(1, 0)
    fw._flaechen_weg()
    check("b8 Zeile entfernen", len(fw.werte()["wand_flaechen"]) == 1)
    # VR1 (Eingabe ohne Wirkung): die Wandstärke je Fläche ist ausgeblendet, eine Zeile „noch nicht verfügbar“ steht da; eine
    # aus einem älteren Projekt gespeicherte Zeile ohne Werte sperrt den Start nicht, wird aber gemeldet
    check("b9 Wandstärke je Fläche ausgeblendet, Zeile „noch nicht verfügbar“ sichtbar",
          not TB.WAND_JE_FLAECHE_WIRKSAM and fw.wand_gruppe.isHidden() and not fw.wand_spaeter.isHidden()
          and "noch nicht verfügbar" in fw.wand_spaeter.text(), fw.wand_spaeter.text())
    fw.wand.cellWidget(0, 1).setValue(0.0)
    mm = fw.meldungen()
    check("b10 gespeicherte Zeile ohne Werte: kein Fehler, Hinweis „nicht angewendet“, Weiter frei",
          not any(s == "fehler" for s, _ in mm) and any("nicht angewendet" in t for _, t in mm) and fw.ok_btn.isEnabled(), mm)
    fw.grab().save(os.path.join(bild_dir, "TO3_fenster.png"))
    fw.deleteLater()

    # ------------------------------------------------------------------ c) Ablauf im Hauptfenster
    p = Projekt(pfad)
    w = p._w
    w.on_voxelize()

    def weiter(fw_):
        fw_.rollen_box[0].setCurrentIndex(TB.ROLLEN.index("fest"))
        fw_.rb_get.setChecked(True)
        fw_.accept()
    erg = w._baugruppe_fenster(weiter)
    check("c1 Weiter übernimmt die Angaben", erg is True and w.topologie_baugruppe["wand_modus"] == "getrennt"
          and w.topologie_baugruppe["rollen"] == ["fest", "optimieren"], w.topologie_baugruppe)
    erg = w._baugruppe_fenster(lambda fw_: (fw_.rb_gem.setChecked(True), fw_.reject()))
    check("c2 Abbrechen ändert nichts", erg is False and w.topologie_baugruppe["wand_modus"] == "getrennt")
    from src.fenster.projekt_io import ProjektIOMixin                    # noqa: E402,F401
    gesp = w._collect_project_data(step)
    if gesp is not None:
        check("c3 Projektdaten enthalten die Angaben", gesp.get("topologie_baugruppe", {}).get("wand_modus") == "getrennt")
    w.topologie_baugruppe = dict(daten["topologie_baugruppe"])

    # ------------------------------------------------------------------ d) kurze Rechnung, Anzeige, Export
    t0 = time.time()
    o = p.topologie(0.4, aufloesung=AUFL, max_iter=4)
    print(f"Rechnung {time.time() - t0:.0f} s", flush=True)
    bg = o.get("baugruppe") or {}
    check("d1 Ergebnis nennt Rollen", bg.get("rollen") == ["fest", "optimieren"], bg.get("rollen"))
    rep = w._topology_report(w.topology_result)
    check("d2 Bericht nennt die Baugruppe", "Baugruppe: 1 fest, 2 optimieren" in rep, rep.split("\n")[-3:])
    n_akt = len(w.actors.get("topology", []))
    check("d3 feste Bauteile grau im Ergebnis (zusätzliches Bild neben der Form)", n_akt >= 2, n_akt)
    s_v = os.path.join(work, "vereint.stl")
    s_o = os.path.join(work, "opt.stl")
    w.save_topology_stl(s_v, umfang="vereinigt")
    w.save_topology_stl(s_o, umfang="optimiert")
    import pyvista as pv
    mv, mo = pv.read(s_v), pv.read(s_o)
    check("d4 STL vereinigt enthält das feste Teil (größere Hülle, mehr Dreiecke)",
          mv.n_cells > mo.n_cells and mv.bounds[4] < 1.0 and mo.bounds[4] > 5.0,
          f"{mv.n_cells}/{mo.n_cells} Dreiecke, z-min {mv.bounds[4]:.1f}/{mo.bounds[4]:.1f}")
    try:
        w.plotter.screenshot(os.path.join(bild_dir, "TO3_ergebnis.png"))
    except Exception as e:                                               # noqa: BLE001
        print("Bild nicht erzeugt:", e)
except Exception:
    import traceback
    traceback.print_exc()
    ok = False

print("\nALLES BESTANDEN" if ok else "\nFEHLER")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
