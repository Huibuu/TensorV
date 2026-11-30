# testart: gpu
"""Topologie-Zusatzfunktionen (ab v5.3.5, TO4 – dokumentation/39_topologieoptimierung.md § Fertigungsbedingungen).
Aufruf: venv\\Scripts\\python.exe tests\\test_topopt_to4.py

Rechenweg wie im GUI (Projekt T02 Kragbalken über die Python-Schnittstelle = Knopf „Topologie“). Geprüft:
  1. Ableitung der neuen Bedingungen gegen finite Differenzen (Gitter mit Lücke): Drucken ohne Stützen (+Z 45°, −Y 30°,
     +X 70°), Drehmuster 4-/6-fach, lineares Muster, Kombinationen; Überhang bei jeder Schwelle 0; Widersprüche gemeldet
  2. T02 ohne Bedingung: Anteil Überhang (Aufbau +Z, 45°) im Ergebnis gemessen (Bezug)
  3. T02 mit 3D-Druck ohne Stützen, Aufbau +Z: Überhang 0 %, Volumen 50 % (±0,5 %), Kontrollrechnung brauchbar
  4. T02 mit Drehmuster 2-fach um X und mit linearem Muster 2× entlang X: Abweichung vom Muster 0, Volumen 50 %
Bilder: screenshots/ergebnisse/TO4_<Fall>.png (Form mit Von-Mises der Kontrollrechnung).
"""
import os
import sys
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
import pyvista as pv                                                    # noqa: E402
from src.physics import topopt as T                                     # noqa: E402

FAILS = []


def check(name, ok, info=""):
    print(f"[{'OK ' if ok else 'FAIL'}] {name}" + (f"  ({info})" if info != "" else ""), flush=True)
    if not ok:
        FAILS.append(name)


# ---------------------------------------------------------------------- 1) Ableitung, Nachweis, Meldungen
g = pv.ImageData(dimensions=(9, 8, 7)).cast_to_unstructured_grid()
cc = np.asarray(g.cell_centers().points)
g = g.extract_cells(np.flatnonzero(~((abs(cc[:, 0] - 4) < 1) & (abs(cc[:, 2] - 1.5) < 1)))).cast_to_unstructured_grid()
rng = np.random.default_rng(1)
err, ue, mu = 0.0, 0.0, 0.0
for kw in (dict(druck=(0, 0, 1)), dict(druck=(0, -1, 0), ueberhang=30), dict(druck=(1, 0, 0), ueberhang=70),
           dict(drehung=((0, 0, 1), 4)), dict(drehung=((0, 0, 1), 6)), dict(muster=((1, 0, 0), 2)),
           dict(druck=(0, 0, 1), drehung=((0, 0, 1), 3), extrusion=(0, 0, 1)),
           dict(symmetrie=(0,), muster=((0, 1, 0), 3))):
    F = T.Fertigung(g, **kw)
    r, w = rng.random(g.n_cells), rng.random(g.n_cells)
    p = F.anwenden(r)
    gr = F.ableitung(w)
    fd = np.array([(w @ F.anwenden(r + 1e-7 * np.eye(g.n_cells)[i]) - w @ p) / 1e-7 for i in range(g.n_cells)])
    err = max(err, float(np.max(np.abs(fd - gr))))
    ue = max(ue, max(F.ueberhang_anteil(p, t) for t in np.linspace(0.05, 0.95, 19)))
    if "druck" not in kw and "symmetrie" not in kw:
        mu = max(mu, F.musterabweichung(p))
check("Druck/Muster (Gitter mit Lücke): Ableitung = finite Differenzen, Überhang bei jeder Schwelle 0, Muster exakt",
      err < 1e-5 and ue == 0.0 and mu < 1e-12, f"Abweichung {err:.1e}, Überhang {ue}, Muster {mu:.1e}")
n_err = 0
for bad in (dict(druck=(0, 0, 1), entformung=(0, 0, 1)), dict(druck=(0, 0, 1), symmetrie=(2,)),
            dict(druck=(0, 0, 1), drehung=((1, 0, 0), 4)), dict(druck=(0, 0, 1), muster=((0, 0, 1), 2)),
            dict(muster=((1, 0, 0), 9)), dict(drehung=((0, 0, 1), 4), extrusion=(1, 0, 0)), dict(druck=(0, 0, 1), ueberhang=5)):
    try:
        T.Fertigung(g, **bad)
    except ValueError:
        n_err += 1
check("Widersprüchliche Bedingungen (Druck + Entformung, Spiegel quer, Drehachse quer, Muster zu fein …) gemeldet",
      n_err == 7, f"{n_err} von 7")

# ---------------------------------------------------------------------- 2–4) über das Programm (Projekt T02)
import json, shutil, tempfile                                           # noqa: E401,E402
from src.fem_api import Projekt                                         # noqa: E402
BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)


def bild(o_, name):
    """Zwei Ansichten (schräg, von der Seite), dunkle Schrift, beschriftete Farbskala, Lager (blau) und Last (roter Pfeil)."""
    s_ = o_["surface"]
    f_ = "Von-Mises max. (MPa)"
    b_ = s_.bounds
    L_ = b_[1] - b_[0]
    pl = pv.Plotter(off_screen=True, window_size=(1400, 650), shape=(1, 2))
    for k_, (titel_, ansicht_) in enumerate((("schräg", "iso"), ("Seite (X-Z)", "xz"))):
        pl.subplot(0, k_)
        pl.set_background("white")
        pl.add_mesh(s_, scalars=f_ if f_ in s_.point_data else None, cmap="jet", color="lightgray",
                    scalar_bar_args={"title": "Von-Mises (MPa)", "color": "black", "vertical": False,
                                     "position_x": 0.2, "position_y": 0.04, "width": 0.6, "fmt": "%.0f"})
        for bc_ in p._w._active_bcs():                   # Lager- und Lastfläche aus dem Modell (nicht geraten)
            fm_ = bc_.get("face_mesh")
            if fm_ is None:
                continue
            if bc_.get("type") == "support":
                pl.add_mesh(fm_, color="blue")
            elif bc_.get("type") == "force":
                pl.add_mesh(fm_, color="red")
                c_ = np.asarray(fm_.center)
                pl.add_mesh(pv.Arrow(start=c_ + (0, 0, 0.25 * L_), direction=(0, 0, -1), scale=0.22 * L_), color="red")
        pl.add_text(f"{name} – {titel_}\nT02 Kragbalken 200×20×20 mm, Lagerfläche fest (blau), Lastfläche 1000 N "
                    f"nach −Z (rot), 50 % Volumen", font_size=9, color="black")
        pl.view_isometric() if ansicht_ == "iso" else pl.view_xz()
    pl.screenshot(os.path.join(BILD, f"TO4_{name}.png"))
    pl.close()


def zusammenhang(o_, vox_):
    """Materialvoxel (ρ ≥ 0,5) in Teile zerlegen (Flächennachbarn): (Anzahl Teile, Lagerende und Lastende im selben Teil).
    Nachgetragen nach Rückmeldung des Nutzers (Bilder: Form nicht mit der Lagerseite verbunden)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ijk, n = T.gitter_index(vox_)
    idx = np.flatnonzero(np.asarray(o_["density"]) >= 0.5)
    G = -np.ones(int(np.prod(n)), np.int64)
    G[np.ravel_multi_index(tuple(ijk[idx].T), tuple(n))] = np.arange(len(idx))
    G = G.reshape(tuple(n))
    r, c = [], []
    for a in range(3):
        A = np.moveaxis(G, a, 0)
        u, v = A[:-1].ravel(), A[1:].ravel()
        k = (u >= 0) & (v >= 0)
        r.append(u[k]); c.append(v[k])
    r, c = np.concatenate(r), np.concatenate(c)
    nc, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(len(idx),) * 2), directed=False)
    x = ijk[idx, 0]
    enden = set(lab[x == x.min()]) | set(lab[x == x.max()])
    return int(nc), len(enden) == 1


work = tempfile.mkdtemp(prefix="fem_to4_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T02_Kragbalken_KraftVektor.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "t02.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    p = Projekt(proj)
    w = p._w
    t0 = time.time()
    o0 = p.topologie(0.5, aufloesung=50)
    t_0 = time.time() - t0
    vox = w.actors["voxel"][0].mapper.GetInput()
    F0 = T.Fertigung(vox, druck=(0, 0, 1))
    from src.physics.solver import get_voxel_spacing                    # noqa: E402
    F0.fix_abschluss(T.fixed_cells(vox, w._bcs_im_rahmen(w._active_bcs()), get_voxel_spacing(vox)))   # wie optimize
    ue0 = F0.ueberhang_anteil(o0["density"])
    u0 = max(c_["max_u"] for c_ in o0["check"]["cases"]) if o0.get("check") else float("nan")
    bild(o0, "T02_ohne")
    nt0, vb0 = zusammenhang(o0, vox)
    check("T02 ohne Bedingung: Bezug (Überhang bei Aufbau +Z / 45° gemessen), Form ein Teil, Lager und Last verbunden",
          np.isfinite(u0) and nt0 == 1 and vb0,
          f"Überhang {100 * ue0:.1f} % der Materialvoxel, u {u0:.4g} mm, {len(o0['history'])} Iterationen, {t_0:.0f} s, "
          f"{nt0} Teile, Lager–Last verbunden {vb0}")
    for name, kw, art in (("T02_Druck_+Z", dict(druck=(0, 0, 1)), "druck"),
                          ("T02_Drehmuster_2X", dict(drehung=((1, 0, 0), 2)), "muster"),
                          ("T02_Muster_2xX", dict(muster=((1, 0, 0), 2)), "muster")):
        t0 = time.time()
        o_ = p.topologie(0.5, aufloesung=50, **kw)
        t_ = time.time() - t0
        fe, h_ = o_["fertigung"], o_["history"]
        u_ = max(c_["max_u"] for c_ in o_["check"]["cases"]) if o_.get("check") else float("nan")
        txt = w._topology_report(o_)
        bild(o_, name)
        nt_, vb_ = zusammenhang(o_, w.actors["voxel"][0].mapper.GetInput())
        ok = abs(h_[-1][2] - 0.5) < 0.005 and np.isfinite(u_) and u_ < 10.0 * u0 and nt_ == 1 and vb_
        ok = ok and (fe["ueberhang"] == 0.0 and "Überhang ohne Stütze 0.0 %" in txt if art == "druck"
                     else fe["muster"] < 1e-12 and "Abweichung vom Muster" in txt)
        check(f"{name}: {fe['text']} – Nachweis in der Meldung, Volumen 50 % (±0,5 %), Kontrollrechnung brauchbar, "
              f"Form ein Teil mit Lager und Last verbunden", ok,
              f"{nt_} Teile, Lager–Last verbunden {vb_}, Überhang {100 * fe['ueberhang']:.2f} %, Muster {fe['muster']:.1e}, u {u_:.4g} mm ({100 * (u_ / u0 - 1):+.1f} % "
              f"gegen ohne), {100 * h_[-1][2]:.1f} %, Grau {100 * h_[-1][5]:.0f} %, {len(h_)} Iterationen, {t_:.0f} s")
    p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)

print(f"\n{len(FAILS)} FAIL" + (": " + "; ".join(FAILS) if FAILS else ""), flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(1 if FAILS else 0)
