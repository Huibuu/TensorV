# testart: gpu
"""
Topologieoptimierung für Baugruppen (TO2, ab v5.3.3, Doku 39 „Baugruppen (TO2)“) – Rechenweg wie im Programm
(Projektdatei → fem_api.Projekt.topologie → MainWindow.run_topology, Cut-Cells, Kontakt „Verbund“).

Modell: Block 40 × 20 × 10 mm mit Bohrung Ø 8 (fest, Stahl) und Quader 40 × 20 × 20 mm darauf (Bauraum, Aluminium);
Lager unten am Block, Last 1000 N in −Z oben auf dem Bauraum; Voxel 1,5 mm.
Geprüft:
  a) festes Teil überall Dichte 1, Bauraumvolumen = Ziel ± 0,5 %, Kontrollrechnung mit Form + festem Teil;
     „Form nachrechnen“ behält das feste Teil (Werkstoff, Verbund, Lager), „Original wiederherstellen“ (TO5)
  b) Stahl statt Aluminium im Bauraum → kleinere Nachgiebigkeit (Werkstoff je Teil wirkt)
  c) Wandstärke gemeinsamer Körper und getrennte Körper: Nachweis dünner/dicker 0 %
  d) Sperrbereich (Zylinder im Bauraum): dort kein Material, Teil nicht im Rechennetz
  e) Bauraum überlappt das feste Teil: Zuschnitt, Verbund angelegt, Kontrollrechnung konvergiert
  f) andere Kontaktart → Meldung „nur verbundene Bauteile“; kein Bauteil „optimieren“ → Meldung
  g) Speichern/Laden der Angaben
  h) Zeit je Iteration mit Kontakt gegen dasselbe Modell als ein Körper (Messwert)
Bild: screenshots/ergebnisse/TO2_baugruppe.png
"""
import os
import sys
import json
import shutil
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
NUR = set(sys.argv[sys.argv.index("--nur") + 1].split(",")) if "--nur" in sys.argv else None   # z. B. --nur a,b


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


import gui_like as G                                                    # noqa: E402
from src.physics import topopt as T                                     # noqa: E402
from src.geometry.importer import load_step_parts                       # noqa: E402
from build123d import Box, Cylinder, Pos, Compound, export_step         # noqa: E402
from PySide6.QtWidgets import QMessageBox                               # noqa: E402
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: None))
setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
from src.fem_api import Projekt                                         # noqa: E402

STAHL = {"name": "Stahl", "E": 210000.0, "nu": 0.3, "rho": 7.85}
ALU = {"name": "Aluminium", "E": 70000.0, "nu": 0.33, "rho": 2.7}
AUFL = 27                                                               # 40 mm / 27 ≈ 1,5 mm Voxel
work = tempfile.mkdtemp(prefix="fem_to2_")
BLOCK = Pos(20, 10, 5) * Box(40, 20, 10) - Pos(30, 10, 5) * Cylinder(4, 10)


def _hash(parts, k, z):
    for f in parts[k]["shape"].faces():
        if str(f.geom_type).split(".")[-1] == "PLANE" and abs(f.center().Z - z) < 1e-6 and abs(f.normal_at().Z) > 0.99:
            return G.face_hash(f)
    raise RuntimeError(f"Fläche z={z} an Teil {k} fehlt")


def projekt(name, koerper, unten, oben, contacts, mats, baugruppe=None):
    """Projektdatei wie nach Import und Randbedingungen im Programm: unten = (Teil, z) Lager, oben = (Teil, z) Last."""
    step = os.path.join(work, name + ".step")
    export_step(Compound(children=koerper) if len(koerper) > 1 else koerper[0], step)
    parts = load_step_parts(step)
    d = {"cad_path": step, "material": dict(STAHL), "material_units": "MPa", "pitch": 1.5, "resolution": AUFL,
         "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
         "bcs": [{"type": "support", "subtype": "Fest (XYZ gesperrt)", "value": "", "hashes": [_hash(parts, *unten)],
                  "display": "Fest (XYZ gesperrt)", "torque_center": None},
                 {"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)", "value": [0.0, 0.0, -1000.0],
                  "hashes": [_hash(parts, *oben)], "display": "Vektor [0, 0, -1000] N", "torque_center": None}],
         "contacts": contacts, "part_materials": {str(k): dict(m) for k, m in enumerate(mats)}}
    if baugruppe is not None:
        d["topologie_baugruppe"] = baugruppe
    pfad = os.path.join(work, name + ".json")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    return pfad


VERBUND = [{"part_a": 0, "part_b": 1, "type": "bonded", "mu": 0.2, "search": 0.2, "close_gap": 0.02}]
BAU = Pos(20, 10, 20) * Box(40, 20, 20)


def lauf(pfad, vf=0.4, **kw):
    p = Projekt(pfad)
    t0 = time.time()
    o = p.topologie(vf, aufloesung=AUFL, **kw)
    return p, o, time.time() - t0


def s_je_it(o):
    return float(np.mean([h_[4] for h_ in o["history"]]))


try:
    # ------------------------------------------------------------------ a) fest + Bauraum, zwei Werkstoffe
    if NUR is None or "a" in NUR:
        pa = projekt("a", [BLOCK, BAU], (0, 0.0), (1, 30.0), VERBUND, [STAHL, ALU],
                     {"rollen": ["fest", "optimieren"], "wand_modus": "gemeinsam"})
        p, oa, ta = lauf(pa)
        r_ = np.asarray(oa["rolle"])
        rho = np.asarray(oa["density"])
        check("a) festes Teil überall Dichte 1", bool(np.all(rho[r_ == T.ZELLE_FEST] == 1.0)) and (r_ == T.ZELLE_FEST).any(),
              f"{int((r_ == T.ZELLE_FEST).sum())} feste Zellen")
        check("a) Bauraumvolumen = Ziel 40 % ± 0,5 %", abs(oa["history"][-1][2] - 0.4) < 0.005,
              f"{100 * oa['history'][-1][2]:.2f} %, {len(oa['history'])} It., {ta:.0f} s")
        ca = oa["history"][-1][1]
        ck = oa["check"]["cases"][0]
        check("a) Kontrollrechnung Form + festes Teil konvergiert, Verschiebung endlich",
              ck["converged"] and np.isfinite(ck["max_u"]) and ck["max_u"] > 0, f"max u {ck['max_u']:.4g} mm, "
              f"max σ außerhalb {ck['max_vm_outside']:.4g} MPa, lose Stücke {oa['check'].get('loose_parts')}")
        try:                                                                # Bild: Form mit Von-Mises + festes Teil
            import pyvista as pv
            os.makedirs(os.path.join(ROOT, "screenshots", "ergebnisse"), exist_ok=True)
            pl = pv.Plotter(off_screen=True, window_size=(1200, 900))
            pl.add_mesh(oa["surface"], scalars="Von-Mises max. (MPa)", cmap="turbo",
                        scalar_bar_args={"title": "Von-Mises (MPa)"})
            pl.add_mesh(p._w.cad_parts[0]["mesh"], color="#9aa3ad", opacity=0.55)
            pl.add_text("TO2: Block fest (Stahl) + Bauraum (Aluminium), 40 %", font_size=11)
            pl.view_isometric()
            pl.screenshot(os.path.join(ROOT, "screenshots", "ergebnisse", "TO2_baugruppe.png"))
            pl.close()
        except Exception as e:                                              # noqa: BLE001
            print(f"Hinweis: Bild nicht erzeugt ({e})")
        # TO5 (TO3-Rest): „Form nachrechnen“ übernimmt die Form UND das feste Teil (Werkstoff, Verbund, Lager auf dem Block)
        w = p._w
        n_block = int(w.cad_parts[0]["mesh"].n_points)
        lager_vorher = [(b.get("key"), b.get("part_idx"), [fe.get("part_idx") for fe in b.get("face_entries") or []
                                                            if isinstance(fe, dict)]) for b in w.bcs]
        w.computed_results = None
        w.adopt_topology_shape(solve=True)
        r_ = w.computed_results or {}
        u_ = np.linalg.norm(np.asarray(r_.get("displacements", np.zeros(3))).reshape(-1, 3), axis=1)
        mats_ = {k: (v or {}).get("name") for k, v in w.part_materials.items()}
        check("a) Form übernehmen: Form + festes Teil (Block unverändert), Werkstoffe Aluminium/Stahl, Verbund",
              len(w.cad_parts) == 2 and w.cad_parts[0].get("topology") and int(w.cad_parts[1]["mesh"].n_points) == n_block
              and mats_.get(0) == "Aluminium" and mats_.get(1) == "Stahl" and len(w.contacts) == 1
              and w.contacts[0].get("type") == "bonded",
              f"{len(w.cad_parts)} Teile, Werkstoffe {mats_}, Kontakte {[(c['part_a'], c['part_b'], c['type']) for c in w.contacts]}")
        teile_lager = [fe.get("part_idx") for b in w.bcs if b.get("type") == "support"
                       for fe in b.get("face_entries") or [] if isinstance(fe, dict)]
        check("a) Form übernehmen: Lager liegt auf dem festen Teil (Teil 2), Rechnung konvergiert, Verschiebung wie "
              "Kontrollrechnung ± 5 %", r_.get("converged") and teile_lager and all(t_ == 1 for t_ in teile_lager)
              and abs(float(u_.max()) / ck["max_u"] - 1.0) <= 0.05,
              f"Lager auf Teil {teile_lager}, max u {float(u_.max()):.4g} mm gegen Kontrollrechnung {ck['max_u']:.4g} mm "
              f"({100 * (float(u_.max()) / ck['max_u'] - 1):+.2f} %)")
        w.restore_original_model(solve=False)
        lager_nachher = [(b.get("key"), b.get("part_idx"), [fe.get("part_idx") for fe in b.get("face_entries") or []
                                                             if isinstance(fe, dict)]) for b in w.bcs]
        check("a) Original wiederherstellen: zwei Originalteile, Teilnummern der Lager/Lasten wie vorher",
              len(w.cad_parts) == 2 and not w.cad_parts[0].get("topology") and lager_nachher == lager_vorher,
              f"vorher {lager_vorher}, nachher {lager_nachher}")
        p.schliessen()

    # ------------------------------------------------------------------ b) Stahl im Bauraum
    if NUR is None or "b" in NUR:
        pb = projekt("b", [BLOCK, BAU], (0, 0.0), (1, 30.0), VERBUND, [STAHL, STAHL],
                     {"rollen": ["fest", "optimieren"]})
        p, ob, tb = lauf(pb)
        cb = ob["history"][-1][1]
        check("b) Stahl statt Aluminium im Bauraum: kleinere Nachgiebigkeit", cb < ca,
              f"Alu {ca:.5g} Nmm, Stahl {cb:.5g} Nmm, Verhältnis {ca / cb:.2f}")
        p.schliessen()

    # ------------------------------------------------------------------ c) Wandstärke gemeinsam / getrennt
    if NUR is None or "c" in NUR:
        for modus in ("gemeinsam", "getrennt"):
            pc = projekt("c_" + modus, [BLOCK, BAU], (0, 0.0), (1, 30.0), VERBUND, [STAHL, ALU],
                         {"rollen": ["fest", "optimieren"], "wand_modus": modus})
            p, oc, tc = lauf(pc, strebenbreite=4.5, wand_garantiert=True, wand_max=7.5)
            w_ = oc.get("wand") or {}
            check(f"c) Wandstärke {modus}: min 4,5 / max 7,5 mm – dünner 0 %, dicker 0 %, Volumen ± 0,5 %",
                  w_.get("duenn") == 0.0 and w_.get("dick") == 0.0 and abs(oc["history"][-1][2] - 0.4) < 0.005,
                  f"dünner {100 * w_.get('duenn', 1):.2f} %, dicker {100 * w_.get('dick', 1):.2f} %, "
                  f"{100 * oc['history'][-1][2]:.2f} %, {len(oc['history'])} It., {tc:.0f} s, c {oc['history'][-1][1]:.5g}, "
                  f"G {w_.get('G')}, gmax {w_.get('gmax')}, bester {(oc.get('projektion') or {}).get('bester_entwurf')}, "
                  f"konvergiert {oc.get('converged')}")
            if NUR is not None and "c1" in NUR:
                break
            p.schliessen()

    # ------------------------------------------------------------------ d) Sperrbereich
    if NUR is None or "d" in NUR:
        SPERR = Pos(20, 10, 22) * Cylinder(5, 16)                           # z 14…30, im Bauraum
        pd_ = projekt("d", [BLOCK, BAU, SPERR], (0, 0.0), (1, 30.0), VERBUND, [STAHL, ALU, ALU],
                      {"rollen": ["fest", "optimieren", "sperr"]})
        p, od, td = lauf(pd_)
        vox = p._w.actors["voxel"][0].mapper.GetInput()
        from src.geometry.voxelizer import cell_parts, _inside_mask
        cpv = cell_parts(vox)
        dv = np.asarray(vox.cell_data["Dichte (Topologie)"])
        cen = np.asarray(vox.cell_centers().points)
        im = np.asarray(_inside_mask(p._w.cad_parts[2]["mesh"], cen), bool) & (cpv == 1)
        check("d) Sperrbereich: Bauraum-Zellen im Zylinder ohne Material, Sperrteil nicht im Rechennetz",
              im.any() and bool(np.all(dv[im] < 0.5)) and bool(np.all(dv[cpv == 2] == 0.0))
              and len(od["density"]) == int((cpv != 2).sum()),
              f"{int(im.sum())} Zellen im Sperrbereich, max Dichte {float(dv[im].max()):.2f}, {td:.0f} s")
        p.schliessen()

    # ------------------------------------------------------------------ e) Bauraum überlappt das feste Teil
    if NUR is None or "e" in NUR:
        BAU_E = Pos(20, 10, 15) * Box(40, 20, 30)                           # z 0…30, Block steckt darin
        pe = projekt("e", [BLOCK, BAU_E], (0, 0.0), (1, 30.0), [], [STAHL, ALU],
                     {"rollen": ["fest", "optimieren"]})
        # TR3: Seit dem Voxelnetz mit Überschneidung (BO1/PM1) hat der Bauraum auch im Block Zellen; das Programm schneidet ihn zu
        # (Bauraum − festes Teil, topopt.topologie_modell) und legt den Verbund selbst an – wie die Kopfzeile dieses Tests fordert.
        # (Vorher: Meldung „hat keine Voxel“, Doku 39 „Baugruppen“ nannte das als Grenze.)
        p = Projekt(pe)
        p._w.on_voxelize()
        vox_e = p._w.actors["voxel"][0].mapper.GetInput()
        try:
            mod_e = T.topologie_modell(p._w.cad_parts, ["fest", "optimieren"], [], [None, None], vox_e)
            me = ""
        except ValueError as e:
            mod_e, me = None, str(e)
        r_e = np.asarray(mod_e["rolle"]) if mod_e is not None else np.zeros(0)
        check("e) Bauraum überlappt das feste Teil: Zuschnitt – Zellen im Block leer, Verbund angelegt, keine Fehlmeldung",
              mod_e is not None and int((r_e == T.ZELLE_LEER).sum()) > 0 and len(mod_e["contacts"]) == 1
              and mod_e["contacts"][0]["type"] == T.KONTAKT_VERBUND and not mod_e["meldungen"],
              me[:90] or f"{int((r_e == T.ZELLE_LEER).sum())} leere Zellen, {mod_e['contacts'] if mod_e else None}, "
              f"{mod_e['meldungen'] if mod_e else None}")
        p.schliessen()
        p, oe, te = lauf(pe)
        cke = oe["check"]["cases"][0]
        re_ = np.asarray(oe["rolle"])
        check("e) Optimierung und Kontrollrechnung konvergieren, Volumen = Ziel ± 0,5 %, Block unverändert dicht",
              cke["converged"] and np.isfinite(cke["max_u"]) and abs(oe["history"][-1][2] - 0.4) < 0.005
              and bool(np.all(np.asarray(oe["density"])[re_ == T.ZELLE_FEST] == 1.0)),
              f"max u {cke['max_u']:.4g} mm, V {100 * oe['history'][-1][2]:.2f} %, {len(oe['history'])} It., {te:.0f} s")
        p.schliessen()

    # ------------------------------------------------------------------ f) Meldungen
    if NUR is None or "f" in NUR:
        m1 = T.check_supported([{"type": "support", "subtype": "Fest (XYZ gesperrt)"},
                                {"type": "force", "subtype": "Kraft Vektor X,Y,Z (N)"}],
                               [{"part_a": 0, "part_b": 1, "type": "frictional"}], ["fest", "optimieren"])
        m2 = T.check_supported([], [], ["fest", "sperr"])
        check("f) Reibkontakt → „nur verbundene Bauteile“; kein Bauraum → Meldung",
              bool(m1) and "nur verbundene Bauteile" in m1 and bool(m2) and "optimieren" in m2, f"{m1[:50]} / {m2[:50]}")
        pf = projekt("f", [BLOCK, BAU], (0, 0.0), (1, 30.0),
                     [dict(VERBUND[0], type="frictional")], [STAHL, ALU], {"rollen": ["fest", "optimieren"]})
        p = Projekt(pf)
        p._w.on_voxelize()
        check("f) Programm lehnt Reibkontakt ab (keine Rechnung)", p._w.run_topology(0.4) is None)

    # ------------------------------------------------------------------ g) Speichern / Laden
    if NUR is None or "g" in NUR:
        bg = {"rollen": ["fest", "optimieren"], "wand_modus": "getrennt",
              "wand_flaechen": [{"teil": 1, "flaechen": [3], "min": 4.5, "max": None}]}
        p._w.topologie_baugruppe = dict(bg)
        ps = os.path.join(work, "g.json")
        ps = p.speichern(ps) or ps
        p.schliessen()
        p2 = Projekt(ps)
        check("g) Speichern/Laden: topologie_baugruppe unverändert", getattr(p2._w, "topologie_baugruppe", None) == bg,
              str(getattr(p2._w, "topologie_baugruppe", None)))
        p2.schliessen()
        p3 = Projekt(projekt("g_alt", [BLOCK, BAU], (0, 0.0), (1, 30.0), VERBUND, [STAHL, ALU]))
        check("g) Altprojekt ohne Angabe: alle Bauteile „optimieren“",
              T.rollen_von(getattr(p3._w, "topologie_baugruppe", None), 2) == ["optimieren", "optimieren"])
        p3.schliessen()

    # ------------------------------------------------------------------ h) Zeit: mit Kontakt gegen ein Körper
    if NUR is None or "h" in NUR:
        ph = projekt("h", [Pos(20, 10, 15) * Box(40, 20, 30) - Pos(30, 10, 5) * Cylinder(4, 10)], (0, 0.0), (0, 30.0),
                     [], [ALU])
        p, oh, th = lauf(ph)
        print(f"MESSUNG h) Zeit je Iteration: Baugruppe mit Verbund {s_je_it(oa):.3f} s ({len(oa['history'])} It., "
              f"{ta:.0f} s gesamt), ein Körper {s_je_it(oh):.3f} s ({len(oh['history'])} It., {th:.0f} s), Verhältnis "
              f"{s_je_it(oa) / s_je_it(oh):.2f}", flush=True)
        check("h) Zeit je Iteration mit Verbund ≤ 1,5 × ein Körper", s_je_it(oa) <= 1.5 * s_je_it(oh),
              f"{s_je_it(oa):.3f} / {s_je_it(oh):.3f} s")
        p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)

print("ALLE TESTS BESTANDEN" if ok else "TESTS FEHLGESCHLAGEN", flush=True)
sys.exit(0 if ok else 1)
