# testart: gpu
"""STL-Import mit Formerkennung (PX3, v4.2.19): STEP → STL → Import wie im GUI → Körper, Flächen, Volumen, Zylinder, Projekt, Rechnung.
Aufruf: venv/Scripts/python.exe tests/test_stl_import.py [--ohne-rechnung]

Wie im GUI (Doku 30 § GUI-gleiche Tests):
  * STL entsteht aus der STEP-Datei des Falls mit der Export-Tessellierung des Programms (part_from_solid: relativ 0,01,
    0,1 rad) und grob (0,05 / 0,5 rad), als Binär-STL geschrieben; Baugruppen als EINE Datei (berührende Körper)
  * Import über importer.load_parts (derselbe Weg wie „CAD importieren“: STL → „<Name>_aus_stl.step“ → load_step_parts)
  * Projekt: echtes MainWindow (offscreen) – on_import_cad(STL), Randbedingung auf der erkannten Bohrung, Projekt
    speichern, in einem neuen Fenster laden
  * Rechnung T03/C1: run_validation.run_case mit einer Projektkopie, deren cad_path die aus der STL erzeugte STEP-Datei
    ist (Sollwerte und Toleranzen unverändert aus <Fall>.probes.json)
Prüfungen je Fall: gültiger Körper (BRepCheck, nicht facettiert), gleiche Bauteil- und Flächenzahl, gleiche Flächentypen,
Volumen je Bauteil ±0,1 %, jeder Zylinder: Achse ±0,1°, Radius ±0,1 %. Testfile_Komplex (Freiform, Radienketten):
gültiger Körper geprüft, Trefferzahl nur berichtet.
Z10 (Kernel der Erkennung): Ausgleich (Warp, MINPACK lmder) gegen scipy leastsq auf 100 synthetischen Formen, Erkennung
mit und ohne Helferprozesse gleich (Komplex fein), verrauschtes Netz (Lochplatte, 5 Rauschfelder).
Z11 (B-Rep): Schale direkt aus den Flächen (Block mit Bohrung) bzw. Rückfall über Vernähen (mehrere Schalen), Volumen
positiv und gleich dem Sollkörper, Komplex grob ganzer Körper gültig.
"""
import os
import sys
import glob
import json
import shutil
import tempfile
import contextlib
import io

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np

from build123d import import_step, export_stl
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepAdaptor import BRepAdaptor_Surface
from src.geometry.importer import load_parts
from src.geometry import stl_import as SI

OHNE_RECHNUNG = "--ohne-rechnung" in sys.argv
ARBEIT = tempfile.mkdtemp(prefix="fem_stl_import_")
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def typ(f):
    return str(f.geom_type).split(".")[-1]


def typen(shape):
    out = {}
    for f in shape.faces():
        out[typ(f)] = out.get(typ(f), 0) + 1
    return out


def zylinder(shape):
    """[(Achse, Punkt, Radius)] aller Zylinderflächen."""
    out = []
    for f in shape.faces():
        if typ(f) == "CYLINDER":
            c = BRepAdaptor_Surface(f.wrapped).Cylinder()
            d, p = c.Axis().Direction(), c.Axis().Location()
            out.append((np.array([d.X(), d.Y(), d.Z()]), np.array([p.X(), p.Y(), p.Z()]), c.Radius()))
    return out


def schreibe_stl(step_pfad, name, fein):
    """STL wie der Programm-Export (fein) oder grob; ganze Datei (Baugruppe) in einem Netz."""
    tl, an = (0.01, 0.1) if fein == "fein" else (0.05, 0.5)
    d = os.path.join(ARBEIT, f"{name}_{fein}")
    os.makedirs(d, exist_ok=True)
    stl = os.path.join(d, f"{name}.stl")
    export_stl(import_step(step_pfad), stl, tolerance=tl, angular_tolerance=an)
    return stl


def vergleiche(name, step_pfad, fein):
    # TR3: Soll = Flächen des STEP ohne künstliche Teilung (gleiche Fläche in Stücken, z. B. TH13: Zylinder in 3 Stücken, Ebenen
    # in 2): aus einem Dreiecksnetz ist nur die zusammenhängende Fläche erkennbar; clean() fasst nur gleiche Grundflächen zusammen
    soll = [sl.clean() for sl in import_step(step_pfad).solids()]
    stl = schreibe_stl(step_pfad, name, fein)
    parts, step, bericht = load_parts(stl)
    ist = [p["shape"] for p in parts]
    gueltig = all(BRepCheck_Analyzer(s.wrapped).IsValid() for s in ist) and not bericht["facettiert"]
    ts, ti = {}, {}
    for s in soll:
        for k, v in typen(s).items():
            ts[k] = ts.get(k, 0) + v
    for s in ist:
        for k, v in typen(s).items():
            ti[k] = ti.get(k, 0) + v
    dv = [ist[i].volume / soll[i].volume - 1.0 for i in range(min(len(ist), len(soll)))]
    dv_max = max((abs(x) for x in dv), default=float("nan"))
    cond = (gueltig and len(ist) == len(soll) and ts == ti and np.isfinite(dv_max) and dv_max <= 1e-3
            and step.endswith("_aus_stl.step") and os.path.exists(step))
    check(f"STL {fein} {name}: gültig, Flächen, Typen, Volumen", cond,
          f"gültig {gueltig}, Bauteile {len(ist)}/{len(soll)}, Typen {ti} / Soll {ts}, Volumen max. {100 * dv_max:.4f} %, "
          f"{bericht['dreiecke']} Dreiecke, {bericht['zeit_s']:.2f} s")
    zs = [z for s in soll for z in zylinder(s)]
    if zs:
        zi = [z for s in ist for z in zylinder(s)]
        w_max, r_max, p_max = 0.0, 0.0, 0.0
        for a, p, r in zs:
            best = None
            for a2, p2, r2 in zi:
                w = np.degrees(np.arccos(min(1.0, abs(float(a @ a2)))))
                dr = abs(r2 / r - 1.0)
                q = p2 - p
                dp = float(np.linalg.norm(q - (q @ a) * a))
                if best is None or (w / 0.1 + dr / 1e-3 + dp / r) < best[3]:
                    best = (w, dr, dp, w / 0.1 + dr / 1e-3 + dp / r)
            if best is None:
                w_max = r_max = float("inf")
                break
            w_max, r_max, p_max = max(w_max, best[0]), max(r_max, best[1]), max(p_max, best[2])
        check(f"STL {fein} {name}: Zylinder Achse ±0,1°, Radius ±0,1 %", w_max <= 0.1 and r_max <= 1e-3,
              f"{len(zs)} Zylinder, Achse max. {w_max:.2e}°, Radius max. {100 * r_max:.2e} %, Achslage max. {p_max:.2e} mm")
    return stl


# ---------------------------------------------------------------------------------------------------------------
# 1) alle Validierungsfälle + Lochplatte/Topologie_Kragtraeger, fein und grob
# ---------------------------------------------------------------------------------------------------------------
dateien = sorted(glob.glob(os.path.join(ROOT, "validation", "cases", "*.stp")))
dateien += [os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step"), os.path.join(ROOT, "beispiele", "kragtraeger_topologie", "Topologie_Kragtraeger_model.step")]
stl_fein = {}
for d in dateien:
    name = os.path.splitext(os.path.basename(d))[0]
    for fein in ("fein", "grob"):
        try:
            s = vergleiche(name, d, fein)
            if fein == "fein":
                stl_fein[name] = s
        except Exception as e:                                   # noqa: BLE001
            check(f"STL {fein} {name}: gültig, Flächen, Typen, Volumen", False, repr(e)[:300])

# ---------------------------------------------------------------------------------------------------------------
# 2) Testfile_Komplex (Radienketten, Gewindeflanken als Freiform): Körper gültig, Treffer berichten
# ---------------------------------------------------------------------------------------------------------------
komplex = os.path.join(ROOT, "beispiele", "komplex", "Testfile_Komplex_model.stp")
soll_k = import_step(komplex).solids()[0]
diag_k = soll_k.bounding_box().diagonal
for fein in ("fein", "grob"):
    try:
        parts, step, b = load_parts(schreibe_stl(komplex, "Testfile_Komplex", fein))
        ist = parts[0]["shape"]
        gueltig = BRepCheck_Analyzer(ist.wrapped).IsValid() and not b["facettiert"]
        # Treffer: Sollfläche mit gleichem Typ, Flächeninhalt ±1 %, Schwerpunkt ≤ 1e-3 · Diagonale
        fi = [(typ(f), f.area, np.array(tuple(f.center()))) for f in ist.faces()]
        treffer = 0
        for f in soll_k.faces():
            c = np.array(tuple(f.center()))
            if any(t == typ(f) and abs(a / f.area - 1) <= 0.01 and np.linalg.norm(c2 - c) <= 1e-3 * diag_k
                   for t, a, c2 in fi):
                treffer += 1
        dv = ist.volume / soll_k.volume - 1.0
        check(f"STL {fein} Testfile_Komplex: gültiger Körper (nicht facettiert)", gueltig,
              f"Treffer {treffer}/{len(soll_k.faces())} (PX2 fein 45/95), Flächen {len(fi)}, Typen {typen(ist)}, "
              f"Restbereiche {b['restflaechen']}, Volumen {100 * dv:+.3f} %, {b['dreiecke']} Dreiecke, {b['zeit_s']:.1f} s")
    except Exception as e:                                       # noqa: BLE001
        check(f"STL {fein} Testfile_Komplex: gültiger Körper (nicht facettiert)", False, repr(e)[:300])

# ---------------------------------------------------------------------------------------------------------------
# 3) Grenzfälle: offenes Netz, Abbruch, ASCII-STL, OBJ, Zielordner nicht schreibbar
# ---------------------------------------------------------------------------------------------------------------
import pyvista as pv
loch = stl_fein.get("Lochplatte_model")
m = pv.read(loch)
offen = os.path.join(ARBEIT, "offen.stl")
m.remove_cells([0]).extract_surface().save(offen)
try:
    load_parts(offen)
    check("Offenes Netz wird abgelehnt (Meldung mit freien Kanten)", False, "keine Fehlermeldung")
except ValueError as e:
    check("Offenes Netz wird abgelehnt (Meldung mit freien Kanten)", "freie Kanten" in str(e), str(e).splitlines()[0])
try:
    SI.stl_to_step(loch, ziel=os.path.join(ARBEIT, "abbruch.step"), fortschritt=lambda a, t: a < 0.3)
    check("Abbruch über den Fortschritt", False, "kein Abbruch")
except SI.ImportAbbruch:
    check("Abbruch über den Fortschritt", not os.path.exists(os.path.join(ARBEIT, "abbruch.step")))
# kleine Netzfehler (PX4): umgeklapptes Doppeldreieck an einer Kante → Kante mit 4 Dreiecken; muss geflickt werden
pk = np.asarray(m.points, dtype=np.float64)
fk = np.asarray(m.faces).reshape(-1, 4)[:, 1:]
a_, b_, c_ = fk[0]
q = pk[a_] + 1e-4 * (pk[b_] - pk[a_]) + 1e-4 * (pk[c_] - pk[a_])      # Punkt im ersten Dreieck, 0,01 % neben der Ecke
pk2 = np.vstack([pk, q])
fk2 = np.vstack([fk, [[a_, b_, len(pk)], [b_, a_, len(pk)]]])
fehl = os.path.join(ARBEIT, "fehler", "Lochplatte.stl")
os.makedirs(os.path.dirname(fehl))
pv.PolyData(pk2, np.c_[np.full(len(fk2), 3), fk2].ravel()).save(fehl)
try:
    parts, step, b = load_parts(fehl)
    check("Kleiner Netzfehler (Splitter an einer Kante) geflickt: Lochplatte 6 Ebenen + 1 Zylinder",
          b.get("geflickt", 0) >= 1 and typen(parts[0]["shape"]) == {"PLANE": 6, "CYLINDER": 1},
          f"geflickt {b.get('geflickt')}, {typen(parts[0]['shape'])}")
except Exception as e:                                           # noqa: BLE001
    check("Kleiner Netzfehler (Splitter an einer Kante) geflickt: Lochplatte 6 Ebenen + 1 Zylinder", False, repr(e)[:200])
asc = os.path.join(ARBEIT, "ascii", "Lochplatte.stl")
os.makedirs(os.path.dirname(asc))
m.save(asc, binary=False)
parts, step, b = load_parts(asc)
check("ASCII-STL: Lochplatte 6 Ebenen + 1 Zylinder", typen(parts[0]["shape"]) == {"PLANE": 6, "CYLINDER": 1},
      str(typen(parts[0]["shape"])))
obj = os.path.join(ARBEIT, "obj", "Lochplatte.obj")
os.makedirs(os.path.dirname(obj))
try:
    m.save(obj)
    parts, step, b = load_parts(obj)
    check("OBJ: Lochplatte 6 Ebenen + 1 Zylinder", typen(parts[0]["shape"]) == {"PLANE": 6, "CYLINDER": 1},
          f"{typen(parts[0]['shape'])}, {os.path.basename(step)}")
except Exception as e:                                           # noqa: BLE001
    check("OBJ: Lochplatte 6 Ebenen + 1 Zylinder", False, repr(e)[:200])
ziel = SI.step_ziel(os.path.join(ARBEIT, "gibt_es_nicht", "x.stl"))
check("Zielordner nicht schreibbar → Temp-Ordner", os.path.dirname(ziel) == tempfile.gettempdir(), ziel)

# ---------------------------------------------------------------------------------------------------------------
# 3b) Z10: Kernel der Erkennung – Ausgleich gegen scipy, Helferprozesse, verrauschtes Netz
# ---------------------------------------------------------------------------------------------------------------
from scipy.optimize import leastsq
rng = np.random.default_rng(7)


def _achse(th, ph):
    return np.array([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)])


def _rest(ftyp, x, p, u, v):
    """Residuen wie im Kernel (stl_gpu._lm_f) – unabhängige numpy-Fassung für den Vergleich mit scipy."""
    if ftyp == "SPHERE":
        return np.linalg.norm(p - x[:3], axis=1) - x[3]
    if ftyp == "CYLINDER":
        a = _achse(x[0], x[1])
        q = p - (x[2] * u + x[3] * v)
        return np.linalg.norm(q - np.outer(q @ a, a), axis=1) - x[4]
    a = _achse(x[3], x[4])
    q = p - x[:3]
    h = q @ a
    rho = np.linalg.norm(q - np.outer(h, a), axis=1)
    if ftyp == "CONE":
        return rho * np.cos(x[5]) - h * np.sin(x[5])
    return np.sqrt((rho - x[5]) ** 2 + h * h) - x[6]


lm = SI._kerne()["lm"]
abw, kosten_ok, n_lm = 0.0, True, 0
for ftyp in ("CYLINDER", "SPHERE", "CONE", "TORUS"):
    for _ in range(25):
        a = SI._einheit(rng.normal(size=3))
        c = rng.normal(size=3)
        u, v = SI._basis(a)
        t1, t2 = rng.uniform(0, 2 * np.pi, 200), rng.uniform(0, 1.5, 200)
        e = np.cos(t1)[:, None] * u + np.sin(t1)[:, None] * v
        if ftyp == "CYLINDER":
            p = c + 4.0 * e + (3 * t2)[:, None] * a
            th, ph = SI._winkel_aus_achse(a + rng.normal(scale=0.02, size=3))
            c0 = c - (c @ a) * a + 0.05
            x0 = np.r_[th, ph, c0 @ u, c0 @ v, 4.2]
        elif ftyp == "SPHERE":
            p = c + 5.0 * (np.cos(t2)[:, None] * e + np.sin(t2)[:, None] * a)
            x0 = np.r_[c + 0.1, 5.3]
        elif ftyp == "CONE":
            h = 1.0 + 2 * t2
            p = c + h[:, None] * a + (h * np.tan(0.4))[:, None] * e
            th, ph = SI._winkel_aus_achse(a + rng.normal(scale=0.02, size=3))
            x0 = np.r_[c + 0.05, th, ph, 0.43]
        else:
            p = c + (8.0 + 2.0 * np.cos(2 * t2))[:, None] * e + (2.0 * np.sin(2 * t2))[:, None] * a
            th, ph = SI._winkel_aus_achse(a + rng.normal(scale=0.02, size=3))
            x0 = np.r_[c + 0.05, th, ph, 8.2, 1.9]
        p = p + rng.normal(scale=1e-3, size=p.shape)
        xk = lm.loese(ftyp, p, x0, 300, u, v)[0]
        xs = leastsq(lambda x: _rest(ftyp, x, p, u, v), x0, full_output=True, ftol=1e-10, xtol=1e-10, maxfev=5000)[0]
        fk, fs = _rest(ftyp, xk, p, u, v), _rest(ftyp, xs, p, u, v)
        kosten_ok &= bool(fk @ fk <= (fs @ fs) * (1 + 1e-6) + 1e-20)
        abw = max(abw, float(np.abs(xk - xs).max() / np.abs(xs).max()))
        n_lm += 1
check("Z10 Ausgleich (Warp-Kernel, MINPACK lmder) gegen scipy leastsq: gleiches Minimum (Zylinder/Kugel/Kegel/Torus)",
      kosten_ok and abw <= 1e-6, f"{n_lm} Ausgleiche, Parameter rel. max {abw:.1e} (Grenze 1e-6), Kosten nie schlechter: {kosten_ok}")

# Helferprozesse: gleiches Ergebnis wie ohne (Komplex fein, 58 280 Dreiecke ≥ Schwelle der Helfer)
P_k, T_k = SI.lese_netz(os.path.join(ARBEIT, "Testfile_Komplex_fein", "Testfile_Komplex.stl"))


def _erkenne(helfer):
    alt = os.environ.get("FEM_STL_HELFER")
    os.environ["FEM_STL_HELFER"] = str(helfer)
    try:
        nz = SI.Netz(P_k, T_k)
        nz.orientiere()
        e = SI.Erkenner(nz)
        e.erkenne()
        return e.label, [g["typ"] for g in e.gebiete]
    finally:
        if alt is None:
            os.environ.pop("FEM_STL_HELFER")
        else:
            os.environ["FEM_STL_HELFER"] = alt


l0, t0 = _erkenne(0)
l6, t6 = _erkenne(max(SI._helfer_anzahl(), 2))
check("Z10 Helferprozesse: Erkennung Komplex fein mit und ohne Helfer gleich (Gebiete je Dreieck, Typen)",
      np.array_equal(l0, l6) and t0 == t6, f"{len(t0)} Gebiete ohne, {len(t6)} mit Helfern")

# verrauschtes Netz (Scan-ähnlich, σ = 2e-4·Diagonale): Rauschschätzung aus Ebenen (Pfad vor der ersten Toleranz);
# fünf feste Rauschfelder – auf 20 Feldern erkannten alter und neuer Weg je 19 vollständig, alle 20 gleich (Doku 33 § Z10)
P_l = np.asarray(m.points, dtype=np.float64)
T_l = np.asarray(m.faces).reshape(-1, 4)[:, 1:]
d_r = float(np.linalg.norm(P_l.max(axis=0) - P_l.min(axis=0)))
erg_r = []
for saat in range(5):
    nz = SI.Netz(P_l + np.random.default_rng(saat).normal(scale=2e-4 * d_r, size=P_l.shape), T_l)
    nz.orientiere()
    e_r = SI.Erkenner(nz)
    g_r = e_r.erkenne()
    a_r = float(nz.A.sum())
    gross = {}
    for g in g_r:
        if g["flaeche"] > 0.001 * a_r:                    # Seitenflächen 0,5 %, Bohrung 0,16 % der Fläche
            gross[g["typ"]] = gross.get(g["typ"], 0) + 1
    erg_r.append(gross)
check("Z10 verrauschtes Netz (Lochplatte, σ = 2e-4·Diag., 5 Rauschfelder): je 6 Ebenen + 1 Zylinder erkannt",
      all(g == {"PLANE": 6, "CYLINDER": 1} for g in erg_r), f"Gebiete > 0,1 % der Fläche: {erg_r}")

# 3c) Z11: B-Rep – Schale direkt aus den Flächen (ohne Vernähen), Rückfall bei mehreren Schalen
from build123d import Box, Cylinder
for name_z, solid_z, direkt_soll in (("Block mit Bohrung", Box(30, 20, 10) - Cylinder(4, 10), True),
                                     ("Quader mit Hohlraum und durchgehender Bohrung", (Box(30, 30, 30) - Box(14, 14, 14)) - Cylinder(3, 30), True),
                                     ("Hohlquader (geschlossener Hohlraum, zwei Schalen)", Box(20, 20, 20) - Box(10, 10, 10), False)):
    stl_z = os.path.join(ARBEIT, f"z11_{name_z.replace(' ', '_')}.stl")
    export_stl(solid_z, stl_z, tolerance=0.01, angular_tolerance=0.1)
    P_z, T_z = SI.lese_netz(stl_z)
    nz = SI.Netz(P_z, T_z)
    nz.pruefe_geschlossen()
    nz.orientiere()
    k_z, b_z = SI._koerper_aus_netz(nz, lambda *a, **kw: None, gruendlich=True)
    v_z = SI._volumen(k_z)
    check(f"Z11 B-Rep {name_z}: gültig, Volumen positiv und gleich dem Sollkörper (1e-6), Weg {'direkt' if direkt_soll else 'Rückfall'}",
          b_z["brep"].get("gueltig") and not b_z["facettiert"] and v_z > 0 and abs(v_z / solid_z.volume - 1) < 1e-6
          and b_z["brep"].get("direkt") == direkt_soll,
          f"direkt {b_z['brep'].get('direkt')}, Volumen {v_z:.4f} / {solid_z.volume:.4f}, Typen {b_z['typen']}")

# Komplex grob (Fall mit Rückfall-Gebieten): Volumen positiv, ganzer Körper gültig, STEP-Rundreise über alle Flächen
P_g, T_g = SI.lese_netz(os.path.join(ARBEIT, "Testfile_Komplex_grob", "Testfile_Komplex.stl"))
nz = SI.Netz(P_g, T_g)
nz.pruefe_geschlossen()
nz.orientiere()
k_g, b_g = SI._koerper_aus_netz(nz, lambda *a, **kw: None, gruendlich=True)
check("Z11 B-Rep Komplex grob: gültig (seriell geprüft), Volumen positiv, nicht facettiert",
      b_g["brep"].get("gueltig") and BRepCheck_Analyzer(k_g).IsValid() and SI._volumen(k_g) > 0 and not b_g["facettiert"],
      f"Flächen {sum(b_g['typen'].values())}, Volumen {SI._volumen(k_g):.2f}, Weg direkt {b_g['brep'].get('direkt')}")

# ---------------------------------------------------------------------------------------------------------------
# 4) GUI: STL importieren, Druck auf der erkannten Bohrung, Projekt speichern und neu laden
# ---------------------------------------------------------------------------------------------------------------
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M
from src.geometry.importer import face_to_polydata
meldungen = []
antwort = {}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (antwort["save"], ""))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))

gui_dir = os.path.join(ARBEIT, "gui")
os.makedirs(gui_dir)
gui_stl = os.path.join(gui_dir, "Lochplatte.stl")
shutil.copy2(loch, gui_stl)
w = M.MainWindow()
w.on_import_cad(gui_stl)
bericht = [x for x in meldungen if x[1] == "Netz importiert"]
check("GUI: STL importiert, cad_path = erzeugte STEP-Datei",
      len(w.cad_parts) == 1 and w.cad_path == os.path.join(gui_dir, "Lochplatte_aus_stl.step"), str(w.cad_path))
check("GUI: Bericht nach dem Import (Flächen je Typ, Hinweis Geometrie anpassen)",
      len(bericht) == 1 and "1 Zylinder" in bericht[0][2] and "Geometrie anpassen" in bericht[0][2],
      bericht[0][2].splitlines()[0] if bericht else str(meldungen))
fl = w.cad_parts[0]["shape"].faces()
bohrung = [f for f in fl if typ(f) == "CYLINDER"]
ebene = min([f for f in fl if typ(f) == "PLANE"], key=lambda f: f.center().X)


def eintrag(f):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}


r_soll = zylinder(import_step(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step")))[0][2]
if len(bohrung) == 1:
    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[eintrag(ebene)])
    w._apply_bc_to_selection("force", "Druck (MPa)", 5.0, "5.0 MPa", override_faces=[eintrag(bohrung[0])])
    antwort["save"] = os.path.join(gui_dir, "projekt", "stl_test.json")
    w.on_save_project()
    pj = os.path.join(gui_dir, "projekt", "stl_test", "stl_test.json")
    data = json.load(open(pj, encoding="utf-8")) if os.path.exists(pj) else {}
    check("GUI: Projekt gespeichert mit STEP-Modellkopie",
          data.get("cad_path") == "stl_test_model.step" and os.path.exists(os.path.join(os.path.dirname(pj), "stl_test_model.step")),
          str(data.get("cad_path")))
    w2 = M.MainWindow()
    w2.load_project_file(pj)
    druck = [b_ for b_ in w2.bcs if b_.get("subtype") == "Druck (MPa)"]
    zyl = [e for b_ in druck for e in b_.get("face_entries", []) if typ(e["face"]) == "CYLINDER"]
    r_ist = zylinder(zyl[0]["face"])[0][2] if zyl else float("nan")
    check("GUI: Projekt geladen, Druck liegt auf der erkannten Bohrung",
          len(w2.bcs) == 2 and len(zyl) == 1 and abs(r_ist / r_soll - 1) <= 1e-3,
          f"{len(w2.bcs)} Randbedingungen, Bohrung r = {r_ist:.6f} (Soll {r_soll:.6f})")
else:
    check("GUI: Projekt geladen, Druck liegt auf der erkannten Bohrung", False, f"{len(bohrung)} Zylinder erkannt")

# ---------------------------------------------------------------------------------------------------------------
# 4b) B-STL (v4.3.0): zweiter Durchgang (a–c), Vorschläge, Flächenkette, Abwählen per Mausklick
# ---------------------------------------------------------------------------------------------------------------
sys.path.insert(0, os.path.join(ROOT, "tests"))
from messung_stl import tesselliere, stl_rundreise
from scipy.spatial import cKDTree


def _bstl_netz(solid, rel=0.01, ang=0.1):
    """Netz wie ein STL-Import plus CAD-Fläche je Dreieck (Wahrheit)."""
    P_, T_, L_, soll_ = tesselliere(solid.wrapped, rel, ang)
    P2, T2, idx = stl_rundreise(P_, T_)
    nz_ = SI.Netz(P2, T2)
    nz_.orientiere()
    return nz_, L_[idx][cKDTree(P2[T2].mean(axis=1)).query(nz_.C)[1]], soll_


def _cad_zahlen(nz_, gebiete, ls):
    """(Gebiete, Gebiete mit zwei CAD-Flächen: fremder Anteil > 10 %)."""
    gem = 0
    for g in gebiete:
        a = np.bincount(ls[g["dreiecke"]], weights=nz_.A[g["dreiecke"]])
        gem += a.max() < 0.9 * a.sum()
    return len(gebiete), gem


def _neu_label(e_):
    e_.label[:] = -1
    for i_, g_ in enumerate(e_.gebiete):
        e_.label[g_["dreiecke"]] = i_


# (a)–(c) am Block mit Bohrung: das Bohrungsgebiet künstlich zerlegt, der zweite Durchgang setzt es wieder zusammen
blk = Box(30, 20, 10) - Cylinder(4, 10)
nz_b, ls_b, soll_b = _bstl_netz(blk)
e_b = SI.Erkenner(nz_b)
e_b.erkenne()
z0 = _cad_zahlen(nz_b, e_b.gebiete, ls_b)
zi = next(i_ for i_, g_ in enumerate(e_b.gebiete) if g_["typ"] == "CYLINDER")
zyl_g = e_b.gebiete[zi]
zt = zyl_g["dreiecke"]
ach = zyl_g["form"].a
hoehe = (nz_b.C[zt] - zyl_g["form"].x0) @ ach
fall = {}
for art_, teil in (("a", hoehe > np.median(hoehe)),                         # halbe Bohrung, gleiche Form
                   ("b", np.argsort(np.argsort(hoehe)) < 6),                          # 6 Dreiecke als Ebene (Kleingebiet)
                   ("c", np.argsort(np.argsort(hoehe)) < max(12, len(zt) // 4))):     # Viertel als Restfläche
    e_b2 = SI.Erkenner(nz_b)
    e_b2.gebiete = [dict(g_) for g_ in e_b.gebiete]
    t1, t2 = zt[~teil], zt[teil]
    e_b2.gebiete[zi] = dict(zyl_g, dreiecke=t1, flaeche=float(nz_b.A[t1].sum()))
    if art_ == "a":
        stueck = dict(zyl_g, dreiecke=t2, flaeche=float(nz_b.A[t2].sum()))
    elif art_ == "b":
        stueck = {"typ": "PLANE", "form": e_b2._passe("PLANE", t2), "dreiecke": t2, "flaeche": float(nz_b.A[t2].sum())}
    else:
        stueck = {"typ": "OTHER", "form": None, "dreiecke": t2, "flaeche": float(nz_b.A[t2].sum())}
    e_b2.gebiete.append(stueck)
    e_b2.label = -np.ones(len(nz_b.T), dtype=np.int64)
    _neu_label(e_b2)
    vor = len(e_b2.gebiete)
    zahl_ = e_b2._zweiter_durchgang()
    zyls = [g_ for g_ in e_b2.gebiete if g_["typ"] == "CYLINDER"]
    fall[art_] = (vor, len(e_b2.gebiete), zahl_, len(zyls) == 1 and len(zyls[0]["dreiecke"]) == len(zt),
                  _cad_zahlen(nz_b, e_b2.gebiete, ls_b)[1])
for art_, text_ in (("a", "gleiche Form (halbe Bohrung)"), ("b", "Kleingebiet (6 Dreiecke als Ebene) in den Zylinder"),
                    ("c", "Restfläche mit Nachbar neu erkannt")):
    vor, nach, zahl_, ganz, gem = fall[art_]
    check(f"B-STL 2{art_}: {text_} – wieder eine Bohrung, keine zwei CAD-Flächen in einem Gebiet",
          nach == vor - 1 and zahl_ >= 1 and ganz and gem == 0, f"Gebiete {vor} → {nach}, zusammengelegt {zahl_}, "
          f"Bohrung ganz {ganz}, gemischt {gem}")
check("B-STL: Block mit Bohrung nach der Erkennung – 7 Flächen wie das CAD, keine gemischten Gebiete",
      z0 == (len(soll_b), 0), f"{z0}, CAD {len(soll_b)} Flächen")

# Komplex fein gegen die CAD-Wahrheit: weniger Gebiete, „zwei CAD-Flächen in einem Gebiet“ nicht mehr als vorher
nz_k, ls_k, soll_k2 = _bstl_netz(soll_k)
e_k = SI.Erkenner(nz_k)
e_k.erkenne()
nach_k = _cad_zahlen(nz_k, e_k.gebiete, ls_k)
alt_zd = SI.Erkenner._zweiter_durchgang
SI.Erkenner._zweiter_durchgang = lambda self: 0
try:
    e_k0 = SI.Erkenner(nz_k)
    e_k0.erkenne()
finally:
    SI.Erkenner._zweiter_durchgang = alt_zd
vor_k = _cad_zahlen(nz_k, e_k0.gebiete, ls_k)
check("B-STL Komplex fein: zweiter Durchgang – weniger Gebiete, zwei CAD-Flächen in einem Gebiet nicht mehr",
      nach_k[0] < vor_k[0] and nach_k[1] <= vor_k[1], f"Gebiete {vor_k[0]} → {nach_k[0]}, gemischt {vor_k[1]} → {nach_k[1]}")

# Flächenkette auf dem B-Rep (Einhängepunkt B1): Radienkette gleichen Querschnittsradius, Ebene allein
paare_k, rad_k = SI.tangentiale_flaechenpaare(soll_k.wrapped)
fl_k = soll_k.faces()
ketten = {tuple(SI.flaechenkette(i_, paare_k, rad_k)) for i_ in range(len(fl_k))}
lang = max(ketten, key=len)
eben = next(i_ for i_, f_ in enumerate(fl_k) if typ(f_) == "PLANE")
check("B-STL Flächenkette (B-Rep): längste Kette Zylinder/Torus mit gleichem Radius, Ebene bleibt allein, "
      "Reihenfolge wie Shape.faces()",
      len(lang) >= 5 and {typ(fl_k[i_]) for i_ in lang} == {"CYLINDER", "TORUS"}
      and len({round(rad_k[i_], 6) for i_ in lang}) == 1 and SI.flaechenkette_shape(soll_k.wrapped, eben) == [eben],
      f"{len(lang)} Flächen, Radius {rad_k[lang[0]]:.4g} mm, Ketten > 1: {sum(len(k_) > 1 for k_ in ketten)}")

# STL-Fenster (offscreen): Vorschläge, Abwählen und Kette per Mausweg (Ereignisse am Interaktor wie ein Klick)
import src.stl_import_dialog as SD


def _maus(d_, xy, strg=False, doppel=False):
    it_ = d_.plotter.iren.interactor
    for wdh in ((0, 1) if doppel else (0,)):
        it_.SetEventInformation(int(xy[0]), int(xy[1]), int(strg), 0, "\0", wdh, None)
        it_.InvokeEvent("LeftButtonPressEvent")
        it_.InvokeEvent("LeftButtonReleaseEvent")


def _bildpunkt(d_, k_, gi_):
    """Bildpunkt des größten Dreiecks des Gebiets (sichtbar wird angenommen; Prüfung über den Pick)."""
    r_ = d_.plotter.renderer
    for t_ in k_.gebiete[gi_]["dreiecke"][np.argsort(-k_.netz.A[k_.gebiete[gi_]["dreiecke"]])][:40]:
        p_ = k_.netz.C[t_]
        r_.SetWorldPoint(*p_, 1.0)
        r_.WorldToDisplay()
        x_, y_, _ = r_.GetDisplayPoint()
        if d_.waehle_bei(int(x_), int(y_)) == d_.zeilen.index((0, gi_)):
            d_.tabelle.clearSelection()
            return x_, y_
    return None


dlg = SD.StlImportDialog(loch)
dlg.plotter.window_size = (800, 600)
dlg.laden()
dlg.plotter.render()
k_l = dlg.koerper[0]
gi_z = next(i_ for i_, g_ in enumerate(k_l.gebiete) if g_["typ"] == "CYLINDER")
xy_z = _bildpunkt(dlg, k_l, gi_z)
gi_e, xy_e = None, None
for i_ in sorted((i_ for i_, g_ in enumerate(k_l.gebiete) if g_["typ"] == "PLANE"), key=lambda i_: -k_l.gebiete[i_]["flaeche"]):
    xy_e = _bildpunkt(dlg, k_l, i_)                            # größte sichtbare Ebene (in der Isoansicht liegen einige hinten)
    if xy_e is not None:
        gi_e = i_
        break
schritte = []
if xy_e is not None and xy_z is not None:
    r_e, r_z = dlg.zeilen.index((0, gi_e)), dlg.zeilen.index((0, gi_z))
    _maus(dlg, xy_e)
    schritte.append(dlg._gewaehlt() == [r_e])
    _maus(dlg, xy_e)                                            # zweiter Klick: abwählen
    schritte.append(dlg._gewaehlt() == [])
    _maus(dlg, xy_e)
    _maus(dlg, xy_z, strg=True)                                 # Strg-Klick erweitert
    schritte.append(dlg._gewaehlt() == sorted([r_e, r_z]))
    _maus(dlg, xy_z, strg=True)                                 # Strg-Klick auf gewähltes: abwählen
    schritte.append(dlg._gewaehlt() == [r_e])
    _maus(dlg, xy_z)                                            # Klick ohne Strg ersetzt die Auswahl
    schritte.append(dlg._gewaehlt() == [r_z])
    _maus(dlg, xy_e, doppel=True)                               # Doppelklick auf eine Ebene: nur sie (Kette = 1)
    schritte.append(dlg._gewaehlt() == [r_e] and "Flächenkette: 1" in dlg.meldung.text())
check("B-STL STL-Fenster per Mausweg: Klick wählt, zweiter Klick wählt ab, Strg-Klick erweitert/wählt ab, "
      "Doppelklick wählt die Kette", len(schritte) == 6 and all(schritte),
      f"Bildpunkte {xy_e is not None}/{xy_z is not None}, Schritte {schritte}")
check("B-STL STL-Fenster Lochplatte: 7 Flächen, keine Vorschläge (nichts gehört zusammen)",
      len(dlg.zeilen) == 7 and not dlg.vorschlaege, f"{len(dlg.zeilen)} Flächen, {len(dlg.vorschlaege)} Vorschläge")
# Esc/Abbrechen nach Änderungen: erst Rückfrage (Nein → Fenster bleibt, Ja → verworfen); ohne Änderungen sofort
from PySide6.QtGui import QKeyEvent
from PySide6.QtCore import QEvent, Qt as _Qt
from PySide6.QtWidgets import QMessageBox as _QMB
verworfen = []
alt_reject, alt_frage = dlg.reject, SD.QMessageBox.question
dlg.reject = lambda: verworfen.append(True)
esc = QKeyEvent(QEvent.KeyPress, _Qt.Key_Escape, _Qt.NoModifier)
try:
    dlg.keyPressEvent(esc)
    ohne_aenderung = len(verworfen) == 1
    dlg.waehle_zeile(0)
    dlg.als_restflaeche()
    SD.QMessageBox.question = staticmethod(lambda *a_, **k_: _QMB.No)
    dlg.keyPressEvent(esc)
    nein_bleibt = len(verworfen) == 1
    SD.QMessageBox.question = staticmethod(lambda *a_, **k_: _QMB.Yes)
    ja_weg = dlg.abbrechen() and len(verworfen) == 2
finally:
    SD.QMessageBox.question = alt_frage
    dlg.reject = alt_reject
check("B-STL-2b STL-Fenster: Esc/Abbrechen ohne Änderung schließt, nach Änderung erst Rückfrage (Nein bleibt, Ja verwirft)",
      ohne_aenderung and nein_bleibt and ja_weg, f"ohne Änderung {ohne_aenderung}, Nein bleibt {nein_bleibt}, Ja {ja_weg}")
dlg.reject()

stl_kg = os.path.join(ARBEIT, "Testfile_Komplex_grob", "Testfile_Komplex.stl")
dlg = SD.StlImportDialog(stl_kg)
dlg.plotter.window_size = (800, 600)
dlg.laden()
vs = dlg.vorschlaege
n0 = len(dlg.zeilen)
sortiert = all(a_["guete"] <= b_["guete"] for a_, b_ in zip(vs, vs[1:]))
farbe_ok = uebern = abgel = bis = zurueck = False
info = f"{len(vs)} Vorschläge"
if vs:
    v0 = dlg.waehle_vorschlag(0)
    rgb = np.asarray(dlg._poly.cell_data["rgb"])
    k0 = dlg.koerper[0]
    farbe_ok = (all((rgb[k0.gebiete[v0["g"]]["dreiecke"]] == SD._rgb(SD.FARBE_PAAR[0])).all(axis=1))
                and all((rgb[k0.gebiete[v0["h"]]["dreiecke"]] == SD._rgb(SD.FARBE_PAAR[1])).all(axis=1)))
    uebern = dlg.vorschlag_uebernehmen() and len(dlg.zeilen) == n0 - 1 and f"{n0 - 1 - sum(g_['typ'] == 'OTHER' for g_ in k0.gebiete)} Flächen" in dlg.info.text()
    if dlg.vorschlaege:
        n1, nv = len(dlg.zeilen), len(dlg.vorschlaege)
        dlg.waehle_vorschlag(0)
        abgel = dlg.vorschlag_ablehnen() and len(dlg.zeilen) == n1 and len(dlg.vorschlaege) == nv - 1
    n2 = len(dlg.zeilen)
    grenze = max(v_["guete"] for v_ in dlg.vorschlaege) if dlg.vorschlaege else 0.0
    zahl_bis = dlg.vorschlaege_bis(grenze)
    bis = zahl_bis >= 1 and len(dlg.zeilen) == n2 - zahl_bis
    for _ in range(zahl_bis + 1):
        dlg.rueckgaengig()
    zurueck = len(dlg.zeilen) == n0
    info += f", Flächen {n0} → {n2} → {len(dlg.zeilen)} (bis Güte {grenze:.2f}: {zahl_bis}), Rückgängig {zurueck}"
check("B-STL STL-Fenster Komplex grob: Vorschläge nach Güte sortiert, Paar farbig, Übernehmen/Ablehnen/alle bis Güte, "
      "Zähler live, Rückgängig", bool(vs) and sortiert and farbe_ok and uebern and abgel and bis and zurueck,
      f"{info}; sortiert {sortiert}, Farbe {farbe_ok}, übernommen {uebern}, abgelehnt {abgel}, bis {bis}")
# Kette im STL-Fenster: Doppelklick-Weg über die Zeile (Gebiet einer Rundung mit Nachbarn gleichen Radius)
kett = []
for gi_ in range(len(dlg.koerper[0].gebiete)):
    z_ = dlg.waehle_kette(dlg.zeilen.index((0, gi_)))
    if len(z_) > 1:
        kett = z_
        break
rads = {round(SI.querschnittsradius(dlg.koerper[0].gebiete[dlg.zeilen[r_][1]]["typ"],
                                    dlg.koerper[0].gebiete[dlg.zeilen[r_][1]]["form"]) or -1, 2) for r_ in kett}
check("B-STL STL-Fenster: Flächenkette wählt mehrere Rundungen gleichen Querschnittsradius",
      len(kett) > 1 and len(rads) == 1 and -1 not in rads and dlg._gewaehlt() == sorted(kett), f"{len(kett)} Gebiete, Radien {rads}")
k_kg = dlg.koerper[0]
n_a = len(dlg.zeilen)
zyl_vor = sum(g_["typ"] in ("PLANE", "CYLINDER") for g_ in k_kg.gebiete)
z_auto = dlg.automatisch_zusammenfuegen()
n_b = len(dlg.zeilen)
zyl_nach = sum(g_["typ"] in ("PLANE", "CYLINDER") for g_ in k_kg.gebiete)
frei_ok = all(SI._an_knicken(k_kg.netz, g_, k_kg.erk.tol_d) is None for g_ in k_kg.gebiete if g_["typ"] == "OTHER")
dlg.rueckgaengig()
check("B-STL-2b STL-Fenster: Automatisch zusammenfügen vereint Bruchstücke (keine scharfe Kante in einer Freiform), "
      "Ebenen/Zylinder bleiben zu ≥ 90 %, Rückgängig stellt her",
      z_auto >= 1 and n_b < n_a and zyl_nach >= 0.9 * zyl_vor and frei_ok and len(dlg.zeilen) == n_a,
      f"{n_a} → {n_b} Gebiete ({z_auto} Zusammenlegungen), Ebenen+Zylinder {zyl_vor} → {zyl_nach}, nach Rückgängig "
      f"{len(dlg.zeilen)}")
# Q2: Zusammenfügen sichtbar – neue Gebiete grün (Umriss, Naht), Zahl vorher → nachher, Rückgängig orange, Abbruch ändert nichts
n_q = len(dlg.zeilen)
z_q = dlg.automatisch_zusammenfuegen()
n_q2 = len(dlg.zeilen)
bl_q = dlg._blitz
neu_tri = np.concatenate([k_kg.gebiete[g_]["dreiecke"] for g_ in range(len(k_kg.gebiete)) if dlg._key(0, k_kg, g_) in bl_q["keys"]])
rgb_blitz = np.asarray(dlg._poly.cell_data["rgb"]).copy()
umriss_q = "umriss_neu" in dlg.plotter.renderer.actors
text_q = dlg.meldung.text()
dlg._blitz_ende()                                              # nach der Hervorhebung: normale Färbung, Umriss weg
rgb_ruhe = np.asarray(dlg._poly.cell_data["rgb"])
ruhe_q = ("umriss_neu" not in dlg.plotter.renderer.actors) and dlg._blitz is None
check("Q2 STL-Fenster: Automatisch zusammenfügen – neue Gebiete anders gefärbt (grün) und umrandet, danach normale Färbung, "
      "Meldung mit Zahl vorher → nachher",
      z_q >= 1 and len(bl_q["keys"]) >= 1 and bl_q["farbe"] == SD.FARBE_NEU and umriss_q and ruhe_q
      and (rgb_blitz[neu_tri] != rgb_ruhe[neu_tri]).any(axis=1).all() and f"{n_q} → {n_q2}" in text_q,
      f"{n_q} → {n_q2} Gebiete, {len(bl_q['keys'])} neue, Meldung: {text_q}")
dlg.rueckgaengig()
rgb_zu = np.asarray(dlg._poly.cell_data["rgb"])
check("Q2 STL-Fenster: Rückgängig – alter Stand orange hervorgehoben, Zahl nachher → vorher in der Meldung",
      dlg._blitz is not None and dlg._blitz["farbe"] == SD.FARBE_ZURUECK and len(dlg.zeilen) == n_q
      and f"{n_q2} → {n_q}" in dlg.meldung.text(), dlg.meldung.text())
dlg._blitz_ende()


class _Abbr:
    """Fortschrittsfenster, bei dem sofort „Abbrechen“ gedrückt wird; merkt sich die Mindestdauer bis zur Anzeige."""
    ab_ms = None
    gerufen = 0

    def __init__(self, parent, titel, text, ab_ms=0):
        _Abbr.ab_ms = ab_ms

    def __call__(self, anteil, text):
        _Abbr.gerufen += 1
        return False

    def schliessen(self):
        pass


alt_fort = SD._Fortschritt
SD._Fortschritt = _Abbr
try:
    verlauf_q = sum(len(k_.verlauf) for k_ in dlg.koerper)
    z_ab = dlg.automatisch_zusammenfuegen()
    text_ab = dlg.meldung.text()
    ab_ms_auto = _Abbr.ab_ms
    ab_ok = False
    if dlg.vorschlaege:
        v_q = dlg.vorschlaege[0]
        dlg.waehle_zeile(dlg.zeilen.index((v_q["k"], v_q["g"])))
        dlg.waehle_zeile(dlg.zeilen.index((v_q["k"], v_q["h"])), True)
        ab_ok = dlg.zusammenfuegen() is False and "abgebrochen" in dlg.meldung.text()
finally:
    SD._Fortschritt = alt_fort
check("Q2 STL-Fenster: Fortschrittsfenster erst nach 1 s, Abbrechen (Automatisch und Zusammenfügen) ändert nichts",
      z_ab == 0 and "abgebrochen" in text_ab and ab_ms_auto == 1000 and ab_ok and len(dlg.zeilen) == n_q
      and sum(len(k_.verlauf) for k_ in dlg.koerper) == verlauf_q and _Abbr.gerufen >= 2,
      f"Auto: {text_ab}, Zusammenfügen abgebrochen {ab_ok}, Anzeige ab {ab_ms_auto} ms, Gebiete {len(dlg.zeilen)} (vorher {n_q})")
check("B-STL-2b STL-Fenster: Vorschläge nur mit Probebau als eine Fläche (Zähler der ausgeblendeten vorhanden)",
      hasattr(dlg, "ausgeblendet") and all(dlg._probebau(dlg.koerper[v_["k"]], v_)[0] for v_ in dlg.vorschlaege),
      f"{len(dlg.vorschlaege)} Vorschläge, {getattr(dlg, 'ausgeblendet', '?')} ausgeblendet")
dlg.reject()

# B-STL-2b: Komplex fein, alle Vorschläge bis Güte 40 übernommen (wie „Alle bis Güte übernehmen“ im Fenster) → im B-Rep
# je Gebiet genau EINE Fläche (vorher zerfielen 7 Freiformgebiete in 623 Dreiecke, 188 Gebiete → 804 Flächen)
e_40 = SI.Erkenner(nz_k)
e_40.erkenne()
for _ in range(20):
    vs_ = [v_ for v_ in e_40.vorschlaege() if v_["guete"] <= 40.0]
    for v_ in vs_:
        v_["s"] = (int(e_40.gebiete[v_["g"]]["dreiecke"].min()), int(e_40.gebiete[v_["h"]]["dreiecke"].min()))
    neu_ = 0
    for v_ in vs_:
        g_, h_ = int(e_40.label[v_["s"][0]]), int(e_40.label[v_["s"][1]])
        if (g_ == h_ or int(e_40.gebiete[g_]["dreiecke"].min()) != v_["s"][0] or int(e_40.gebiete[h_]["dreiecke"].min()) != v_["s"][1]
                or len(e_40.gebiete[g_]["dreiecke"]) != v_["n_g"] or len(e_40.gebiete[h_]["dreiecke"]) != v_["n_h"]):
            continue
        tr_ = np.r_[e_40.gebiete[g_]["dreiecke"], e_40.gebiete[h_]["dreiecke"]]
        e_40.gebiete = [x_ for i_, x_ in enumerate(e_40.gebiete) if i_ not in (g_, h_)] + [
            {"typ": v_["typ"], "form": v_["form"], "dreiecke": tr_, "flaeche": float(nz_k.A[tr_].sum())}]
        _neu_label(e_40)
        neu_ += 1
    if not neu_:
        break
probe_ = [SI.probebau(nz_k, g_["dreiecke"], g_["typ"], g_["form"], e_40.tol_d)[0] for g_ in e_40.gebiete]
alt_ef = SI.erkenne_flaechen
SI.erkenne_flaechen = lambda n_, melder=None: (e_40.gebiete, e_40.label, e_40)
try:
    k_40, b_40 = SI._koerper_aus_netz(nz_k, SI._Melder(None))
finally:
    SI.erkenne_flaechen = alt_ef
n_fl = sum(b_40["typen"].values())
check("B-STL-2b Komplex fein bis Güte 40: je Gebiet eine B-Rep-Fläche, keine aus Dreiecken, gültig, Volumen wie das Netz, "
      "Probebau aller Gebiete eine Fläche",
      abs(n_fl - len(e_40.gebiete)) <= 2 and b_40["als_rest"] == 0 and not b_40["facettiert"]
      and BRepCheck_Analyzer(k_40).IsValid() and abs(b_40["volumen"] / b_40["volumen_netz"] - 1.0) <= 1e-3 and all(probe_),
      f"{len(e_40.gebiete)} Gebiete → {n_fl} Flächen {b_40['typen']}, aus Dreiecken {b_40['als_rest']}, Volumen "
      f"{b_40['volumen'] / b_40['volumen_netz'] - 1.0:+.2e}, Probebau {sum(probe_)}/{len(probe_)}")

# ---------------------------------------------------------------------------------------------------------------
# 5) T03 und C1 aus der STL rechnen (GPU) – Ablauf und Sollwerte wie die Validierung
# ---------------------------------------------------------------------------------------------------------------
if not OHNE_RECHNUNG:
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_validation", os.path.join(ROOT, "validation", "run_validation.py"))
    V = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(V)
    faelle = os.path.join(ARBEIT, "faelle")
    os.makedirs(faelle)
    for fall in ("T03_Rohr_Innendruck", "C1_Welle_Biegung_Torsion"):
        try:
            stl = os.path.join(faelle, fall + ".stl")
            shutil.copy2(stl_fein[fall], stl)
            _, step, _ = load_parts(stl)
            d = json.load(open(os.path.join(V.CASES_DIR, fall + ".json"), encoding="utf-8"))
            d["cad_path"] = os.path.basename(step)
            json.dump(d, open(os.path.join(faelle, fall + ".json"), "w", encoding="utf-8"), indent=4)
            shutil.copy2(os.path.join(V.CASES_DIR, fall + ".probes.json"), faelle)
            alt = V.CASES_DIR
            V.CASES_DIR = faelle
            puffer = io.StringIO()
            try:
                with contextlib.redirect_stdout(puffer):
                    V.run_case(fall)
            finally:
                V.CASES_DIR = alt
            zeile = [z for z in puffer.getvalue().splitlines() if z.startswith(V.RESULT_TAG)]
            r = json.loads(zeile[-1][len(V.RESULT_TAG):])
            check(f"Rechnung {fall} aus STL: alle Randbedingungen gefunden", r["bcs"] == len(d["bcs"]),
                  f"{r['bcs']}/{len(d['bcs'])}, {r['voxels']} Voxel, {r['iterations']} Iterationen")
            for p in r["probes"]:
                check(f"Rechnung {fall} aus STL: {p['name']}", p["ok"],
                      f"{p['value']:.5g} (Soll {p['expected']:.5g}, {100 * p['deviation']:+.2f} %, Toleranz ±{100 * p['tol']:.1f} %)")
        except Exception as e:                                   # noqa: BLE001
            check(f"Rechnung {fall} aus STL", False, repr(e)[:300])

# Q3/B1: Quader mit ALLEN 12 Kanten verrundet (glatt, keine Kante über 30°): extract_feature_edges liefert ein leeres Netz,
# plotter.add_mesh meldete „Empty meshes“, der Import brach vor dem Interaktor-Stil ab (nur die Statuszeile zeigte den Fehler)
from build123d import Box, Compound, fillet, export_step
rund_dir = os.path.join(ARBEIT, "rund")
os.makedirs(rund_dir)
for bez, bau in (("Quader 60×40×20, 12 Kanten r 4", lambda: Compound([fillet(Box(60, 40, 20).edges(), 4)])),
                 ("Quader 40×30×20, 12 Kanten r 9,9 (fast Linse)", lambda: fillet(Box(40, 30, 20).edges(), 9.9))):
    pfad = os.path.join(rund_dir, "rund.step")
    export_step(bau(), pfad)
    w3 = M.MainWindow()
    w3.on_import_cad(pfad)
    status = w3.statusBar().currentMessage()
    check(f"Verrundeter {bez}: Import erfolgreich", len(w3.cad_parts) == 1 and status.startswith("Import erfolgreich"), status)
    check(f"Verrundeter {bez}: 26 Flächen (6 eben, 12 Zylinder, 8 Kugel), Anzeige und Interaktor-Stil stehen",
          len(w3.cad_parts[0]["shape"].faces()) == 26 and hasattr(w3, "custom_style")
          and len(w3.actors.get("cad", [])) == 2, f"{len(w3.cad_parts[0]['shape'].faces())} Flächen, {len(w3.actors.get('cad', []))} Actors")
    w3.close()

shutil.rmtree(ARBEIT, ignore_errors=True)
print("ALLE TESTS OK" if ok else "GESAMT: FEHLER", flush=True)
