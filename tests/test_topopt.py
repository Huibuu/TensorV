# testart: gpu
"""Topologieoptimierung (ab v3.13.0, Roadmap I1.7 – dokumentation/39_topologieoptimierung.md).
Aufruf: venv\\Scripts\\python.exe tests\\test_topopt.py      (läuft in der Validierungs-Suite mit, GPU)

Rechenweg wie im GUI (tests/gui_like.py: STEP-Import, Cut-Cells, CAD-Netz). Geprüft:
  1. Dichte als Werkstoffklasse: Zugstab (Zylinder, Randzellen) mit Dichte 0,5 überall → Verschiebung 1/ρ³ = 8-fach
     (±0,1 %: Lagerfedern bleiben voll); Dichte 1 überall → gleich wie ohne Dichte
  2. Kragträger 60 × 20 × 4 mm, Ende belastet, Zielvolumen 40 %: konvergiert, Volumen ±0,5 %, Lager- und Lastzone
     bleiben Material, Ergebnis symmetrisch zur neutralen Faser (Last quer, Biegung), Form als geschlossene Fläche
  3. Nutzen: die optimierte Form (Schwarz-Weiß, ρ ≥ 0,5) ist bei gleichem Volumen steifer als die gleichmäßig
     dünnere Platte (Nachgiebigkeit < c_voll / 0,4) – Kontrollrechnung mit 0/1-Dichte
  4. Nicht unterstützte Fälle werden gemeldet (Schwerkraft, ohne Last)
  5. über das Programm (Projekt T02, Python-Schnittstelle = Knopf „Topologie“), STL
  6. (v3.14.0) Kontrollrechnung: volle Dichte → Form = Bauraum, Verschiebung wie die direkte Rechnung (±5 %, Kanten der
     Isofläche gebrochen); zwei Lastfälle ±y auf derselben Endfläche → symmetrische Form, gleiche Verschiebung je Fall;
     Ziel Spannung am Zugstab (σ_voll = 20 MPa, σ_zul = 40 MPa): eingehalten, nächstkleineres Volumen überschritten
  8. (v4.2.15) Fertigungsbedingungen: Projektion gegen finite Differenzen; Kragträger mit Entformung +Y und ±Y,
     Symmetrie ⊥ Y/Z, Extrusion Z – Hinterschnitte 0, Abweichungen 0, Volumen 40 %, Nachgiebigkeit gegen ohne Bedingung
     ausgegeben; schräge Richtung und Entformung zur Lastfläche hin werden gemeldet
  9. (v4.2.15) Wandstärken am Kragträger 40 × 20 × 10 mm: Dehnung der Keime (Ableitung, eine Kugel), MMA an einer
     Spielaufgabe, min 5 / max 6 mm mit Entformung ±Z und Symmetrie (0 % außerhalb), max 4 mm bei 60 %
 10. (v4.2.16) Fläche darf schrumpfen: halbe Lastfläche leer → volle Last auf dem Rest; Ableitungen der Lagerfedern
     und der umverteilten Last gegen Differenzen; Kragträger mit schrumpfendem Lager und Last: Kontrollrechnung volle
     Last, steifer als mit voller Lager-/Lastzone; nicht sinnvolle Lastarten gemeldet
 11. (v4.2.21) Bedienung: Dialog nur einmal; Abbrechen/Fortsetzen/Beenden/Leeren per Mausklick auf die Knöpfe des
     Fortschrittsfensters; Dauerschätzung; Restzeit, Geisterlinien, Anordnung der Diagramme
 12. (v4.2.28) NaN-Schutz: nicht endliche Nachgiebigkeit/Dichteänderung → Abbruch mit Meldung, letzte gültige Lösung bleibt
 Ab v4.2.21 zählt die Mindestwandstärke (Abschnitt 9) auch an Lager-/Lastflächen (kein Ausnahmebereich mehr im Nachweis)
"""
import os
import sys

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
from src.physics import solver as S                                     # noqa: E402
from src.physics import topopt as T                                     # noqa: E402
from build123d import Box, Cylinder, Pos                                # noqa: E402

MAT = {"E": 210000.0, "nu": 0.3, "rho": 7.85}


def make_factory(parts, vox, pitch, bcs):
    meshes = [p["mesh"] for p in parts]

    def make(rho, cache, bcs_k=None):
        return S.WarpSolver(vox, bcs_k if bcs_k is not None else bcs, MAT, pitch, use_cut_cells=True, cad_mesh=meshes, cad_parts_meshes=meshes,
                            contacts=[], part_materials=[None], elem_density=rho, cut_cache=cache)
    return make


# ---------------------------------------------------------------------- 1) Dichte als Werkstoffklasse
cyl = G.import_shapes(Pos(0, 0, 20) * Cylinder(5, 40))
vc, pc = G.voxelize(cyl, 40)
bc_c = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(cyl, G.plane_at(2, 0.0))),
        G.bc("force", "Kraft Normal (N)", -1000.0, G.faces(cyl, G.plane_at(2, 40.0)))]
mk = make_factory(cyl, vc, pc, bc_c)
u0 = np.asarray(G.solve(cyl, vc, pc, bc_c)["displacements"])
s1 = mk(np.ones(vc.n_cells), None)
u1 = np.asarray(s1.solve()["displacements"])
d1 = float(np.max(np.abs(u1 - u0)) / np.max(np.abs(u0)))
check("Dichte 1 überall = Rechnung ohne Dichte", d1 < 1e-9, f"{d1:.1e}")
u5 = np.asarray(mk(np.full(vc.n_cells, 0.5), s1.cut_result).solve()["displacements"])
ratio = float(np.max(np.abs(u5[:, 2])) / np.max(np.abs(u0[:, 2])))
s05 = S.TOPO_EMIN + (1 - S.TOPO_EMIN) * 0.5 ** S.TOPO_PENALTY
# ±0,1 %: die Federzeilen der Hybrid-Lager an der echten Lagerfläche (k = 3·E·A/h) hängen am Werkstoff des Bauteils,
# nicht an der Dichte – in der Optimierung ist die Lagerzone immer voll (Dichte 1), dort stimmt es exakt
check("Dichte 0,5 überall (mit Randzellen): Verschiebung × 1/ρ³ = 8 (±0,1 %, Lagerfedern voll)", abs(ratio * s05 - 1) < 1e-3,
      f"{ratio:.6f}")

# ---------------------------------------------------------------------- 2) Kragträger
L_, H_, W_ = 60.0, 20.0, 4.0
parts = G.import_shapes(Pos(L_ / 2, H_ / 2, W_ / 2) * Box(L_, H_, W_))
vox, pitch = G.voxelize(parts, 60)
bcs = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts, G.plane_at(0, 0.0))),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(parts, G.plane_at(0, L_)))]
check("Unterstützt: Kragträger ohne Meldung", T.check_supported(bcs, []) is None)
check("Nicht unterstützt: Schwerkraft gemeldet",
      "Schwerkraft" in (T.check_supported(bcs + [{"type": "gravity", "value": [0, 0, -9.81]}], []) or ""))
check("Nicht unterstützt: ohne Last gemeldet", "Last" in (T.check_supported(bcs[:1], []) or ""))
make = make_factory(parts, vox, pitch, bcs)
h = S.get_voxel_spacing(vox)
out = T.optimize(make, vox, bcs, h, 0.4, log=lambda s: None)
rho, fix, hist = out["density"], out["fixed"], out["history"]
vol = hist[-1][2]
check("Kragträger: konvergiert", out["converged"], f"{len(hist)} Iterationen, {sum(x[4] for x in hist):.1f} s")
check("Kragträger: Zielvolumen 40 % (±0,5 %)", abs(vol - 0.4) < 0.005, f"{100 * vol:.2f} %")
check("Kragträger: Nachgiebigkeit sinkt (Ende < ½ Anfang)", hist[-1][1] < 0.5 * hist[0][1],
      f"{hist[0][1]:.1f} → {hist[-1][1]:.1f} Nmm")
check("Kragträger: Zielvolumen mit festen Zellen bei ρ = 1 gezählt (±0,1 %; bis v4.2.13 40,29 %)", abs(vol - 0.4) < 0.001,
      f"{100 * vol:.3f} %")
check("Verlauf: history mit Grauanteil (0…1) je Iteration, am Ende unter 50 %",
      all(len(x_) == 6 and 0.0 <= x_[5] <= 1.0 for x_ in hist) and hist[-1][5] < 0.5, f"Grauanteil {100 * hist[-1][5]:.1f} % am Ende")
_r0, _n0 = T.strut_filter_radius(None, h)
_r1, _n1 = T.strut_filter_radius(2.0 * 3 * pitch, h)
_r2, _n2 = T.strut_filter_radius(1.0 * pitch, h)
check("Strebenbreite: keine Angabe 1,5 Voxel; 6 Voxel → 3 Voxel ohne Hinweis; 1 Voxel → 1,5 Voxel mit Hinweis",
      _r0 == 1.5 and _n0 is None and abs(_r1 - 3.0) < 1e-12 and _n1 is None and _r2 == 1.5 and _n2 and "3 Voxel" in _n2,
      f"{_r0}, {_r1}, {_r2}")
c = np.asarray(vox.cell_centers().points)
check("Kragträger: Lager- und Lastzone bleiben Material",
      fix.sum() > 0 and np.all(rho[fix] == 1.0) and np.all(fix[c[:, 0] < pitch]) and np.all(fix[c[:, 0] > L_ - pitch]),
      f"{int(fix.sum())} Voxel fest")
# Symmetrie zur neutralen Faser y = H/2: Voxel (x, y, z) ↔ (x, H − y, z)
key = lambda P: np.round(P / pitch * 2).astype(np.int64)                # noqa: E731
idx = {tuple(k): i for i, k in enumerate(key(c))}
mir = np.array([idx.get(tuple(k), -1) for k in key(c * [1, -1, 1] + [0, H_, 0])])
asym = float(np.mean(np.abs(rho - rho[mir]))) if np.all(mir >= 0) else np.inf
check("Kragträger: symmetrisch zur neutralen Faser (mittlere Abweichung < 0,02)", asym < 0.02, f"{asym:.4f}")
# 8) (v4.2.15, PT2) Fertigungsbedingungen am selben Kragträger: Entformung, Symmetrie, Extrusion
import pyvista as _pv                                                    # noqa: E402
_g = _pv.ImageData(dimensions=(9, 7, 5)).cast_to_unstructured_grid()
_cc = np.asarray(_g.cell_centers().points)
_g = _g.extract_cells(np.flatnonzero(~((abs(_cc[:, 0] - 4) < 1) & (abs(_cc[:, 1] - 3) < 1)))).cast_to_unstructured_grid()
_rng = np.random.default_rng(1)
_err, _hs = 0.0, 0
for _kw in (dict(entformung=(0, 1, 0)), dict(entformung=(0, -1, 0)), dict(entformung=(0, 1, 0), zweiseitig=True),
            dict(entformung=(0, 0, 1), zweiseitig=True, symmetrie=(0, 2), extrusion=(1, 0, 0))):
    _F = T.Fertigung(_g, **_kw)
    _r, _w = _rng.random(_g.n_cells), _rng.random(_g.n_cells)
    _p = _F.anwenden(_r)
    _gr = _F.ableitung(_w)
    _fd = np.array([(_w @ _F.anwenden(_r + 1e-7 * np.eye(_g.n_cells)[i]) - _w @ _p) / 1e-7 for i in range(_g.n_cells)])
    _err = max(_err, float(np.max(np.abs(_fd - _gr))))
    _hs += sum(_F.hinterschnitte(_p, t_) for t_ in np.linspace(0.05, 0.95, 19))
check("Fertigung (Gitter mit Lücke): Ableitung = finite Differenzen, Hinterschnitte bei jeder Schwelle 0",
      _err < 1e-5 and _hs == 0, f"Abweichung {_err:.1e}, Hinterschnitte {_hs}")
_ok_err = False
try:
    T.gitter_achse((1.0, 0.05, 0.0))
except ValueError as e_:
    _ok_err = "Gitter" in str(e_)
check("Fertigung: schräge Richtung (2,9° neben X) → Hinweis auf Gitterausrichtung", _ok_err)
_end0 = np.isclose(np.asarray(vox.points)[:, 0], L_)


def _csw(o_):                                                            # Schwarz-Weiß-Form (ρ ≥ 0,5) nachgerechnet
    u_ = np.asarray(make((o_["density"] >= 0.5).astype(float), o_["cut_cache"]).solve()["displacements"])
    return 1000.0 * float(-u_[_end0, 1].mean())


for _name, _kw in (("Entformung +Y (eine Richtung)", dict(entformung=(0, 1, 0))),
                   ("Entformung ±Y (zwei Richtungen)", dict(entformung=(0, 1, 0), zweiseitig=True)),
                   ("Symmetrie Ebenen ⊥ Y und ⊥ Z", dict(symmetrie=(1, 2))),
                   ("Extrusion entlang Z", dict(extrusion=(0, 0, 1)))):
    _F = T.Fertigung(vox, **_kw)
    _o = T.optimize(make, vox, bcs, h, 0.4, log=lambda s: None, cut_cache=out["cut_cache"], fertigung=_F)
    _fe, _h = _o["fertigung"], _o["history"]
    check(f"Fertigung Kragträger, {_name}: Hinterschnitte 0, Symmetrie-/Extrusionsabweichung 0, Volumen 40 % (±0,5 %)",
          _fe["hinterschnitte"] == 0 and _fe["symmetrie"] == 0.0 and _fe["extrusion"] < 1e-12
          and abs(_h[-1][2] - 0.4) < 0.005 and _o["converged"],
          f"Nachgiebigkeit Schwarz-Weiß {_csw(_o):.1f} Nmm ({100 * (_csw(_o) / _csw(out) - 1):+.1f} % gegen ohne Bedingung "
          f"{_csw(out):.1f}), {len(_h)} Iterationen, Grauanteil {100 * _h[-1][5]:.0f} %, Hinterschnitte ohne Bedingung "
          f"{_F.hinterschnitte(rho)}")
_ok_err = False
try:                                                                     # Lastfläche bei x = L: alles davor voll
    T.optimize(make, vox, bcs, h, 0.4, log=lambda s: None, cut_cache=out["cut_cache"],
               fertigung=T.Fertigung(vox, entformung=(1, 0, 0)))
except ValueError as e_:
    _ok_err = "Zielvolumen" in str(e_)
check("Fertigung: Entformung +X (Lastzone erzwingt den ganzen Bauraum) → Meldung statt 100 % Volumen", _ok_err)
surf = T.density_surface(vox, rho)
check("Form: geschlossene Fläche (STL-tauglich)", surf.n_cells > 0 and surf.n_open_edges == 0,
      f"{surf.n_cells} Dreiecke, {surf.n_open_edges} offene Kanten")
# 3) Kontrollrechnung Schwarz-Weiß gegen gleichmäßig dünnere Platte (gleiches Volumen)
bw = (rho >= 0.5).astype(np.float64)
vol_bw = float(bw.mean())
r_bw = make(bw, None).solve()
u_bw = np.asarray(r_bw["displacements"])
# Nachgiebigkeit über die Arbeit der Last: f·u (Endfläche gleichmäßig belastet → mittlere Durchbiegung der Endknoten)
pts = np.asarray(vox.points)
end = np.isclose(pts[:, 0], L_)
u0_full = np.asarray(G.solve(parts, vox, pitch, bcs)["displacements"])
c_full = 1000.0 * float(-u0_full[end, 1].mean())
c_bw = 1000.0 * float(-u_bw[end, 1].mean())
check("Nutzen: Schwarz-Weiß-Form steifer als gleich schwere dünnere Platte (c < c_voll / Volumen)",
      c_bw < c_full / vol_bw, f"c_opt {c_bw:.1f} Nmm, c_voll {c_full:.1f} Nmm, Platte {c_full / vol_bw:.1f} Nmm, "
      f"Volumen {100 * vol_bw:.1f} %")

# 7) (v4.2.14) Glättung mit Kontrollrechnung: geschlossene Fläche, Volumen erhalten, nur übernommen, wenn nicht schlechter
chk_g = T.verify(surf, vox, [bcs], MAT, h)
_, shape_g, info_g = T.smoothed_check(surf, chk_g, vox, [bcs], MAT, h, log=lambda s_: None)
check("Glättung: Fläche geschlossen, Volumen ±1 %, übernommen genau dann, wenn Kontrollrechnung nicht schlechter",
      info_g["fehler"] is None and abs(info_g["volumen_nachher"] / info_g["volumen_vorher"] - 1) < 0.01
      and info_g["accepted"] == (info_g["nachher"] <= info_g["vorher"]) and shape_g.n_open_edges == 0,
      f"u {info_g['vorher']:.4f} → {info_g['nachher']:.4f} mm, übernommen {info_g['accepted']}, Volumen "
      f"{info_g['volumen_vorher']:.1f} → {info_g['volumen_nachher']:.1f} mm³")
from src.progress_window import SolveProgress                           # noqa: E402
from PySide6.QtWidgets import QApplication                              # noqa: E402
_app = QApplication.instance() or QApplication([])
_pw = SolveProgress(None, "Test")
for _it, _x in enumerate(hist, start=1):
    _pw.verlauf(_it, _x[1], _x[3], _x[5])
check("Fortschrittsfenster: Verlauf-Diagramm mit je Iteration drei Kurven",
      all(_pw.topo_series[k_].count() == len(hist) for k_ in ("c", "change", "grau")) and not _pw.topo_view.isHidden(),
      f"{_pw.topo_series['c'].count()} Punkte")
_pw.close()
# ---------------------------------------------------------------------- 5) über das Programm (Knopf „Topologie“)
# Validierungsfall T02 (Kragbalken) über die Python-Schnittstelle – derselbe Weg wie der Knopf im Hauptfenster
import json, shutil, tempfile                                           # noqa: E401,E402
from src.fem_api import Projekt                                         # noqa: E402
work = tempfile.mkdtemp(prefix="fem_topopt_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T02_Kragbalken_KraftVektor.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    proj = os.path.join(work, "t02.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    p = Projekt(proj)
    o = p.topologie(0.5, aufloesung=50)
    w = p._w
    hv = o["history"]
    check("Programm: Topologie über Projekt T02 – Volumen 50 % (±0,5 %), Form angezeigt, Voxel/Ergebnis ausgeblendet",
          abs(hv[-1][2] - 0.5) < 0.005 and w.actors.get("topology") and o["surface"].n_open_edges == 0
          and not any(a.GetVisibility() for a in w.actors.get("voxel", [])),
          f"{len(hv)} Iterationen, {100 * hv[-1][2]:.2f} %, {sum(x[4] for x in hv):.1f} s")
    stl = os.path.join(work, "form.stl")
    o["surface"].save(stl)
    import pyvista as pv                                                # noqa: E402
    back = pv.read(stl)
    check("Programm: Form als STL gespeichert und wieder lesbar", back.n_cells == o["surface"].n_cells, back.n_cells)
    ck = o.get("check") or {}
    check("Programm: Kontrollrechnung der Form – Von-Mises/Verschiebung auf der Form, Werte endlich",
          "Von-Mises max. (MPa)" in o["surface"].point_data and len(ck.get("cases", [])) == 1
          and np.isfinite(ck["cases"][0]["max_vm_outside"]) and ck["cases"][0]["max_u"] > 0,
          ck.get("cases"))
    # (v4.2.15) Fertigungsbedingungen und Wandstärke über das Programm (gleicher Weg wie der Dialog)
    # größte Wandstärke 16 mm = 4 Voxel (Auflösung 50: Voxel 4 mm); bis v4.2.15 (erste Fassung) hier 6 mm = 1,5 Voxel –
    # das Netz löst das nicht auf (41 % Grau, Kontrollrechnung singulär, Test sah es nicht): jetzt Hinweis, eigene Prüfung
    o_f = p.topologie(0.5, aufloesung=50, entformung=(0, 0, 1), zweiseitig=True, symmetrie=(2,), wand_max=16.0)
    txt_f = w._topology_report(o_f)
    u_f = max(c_["max_u"] for c_ in o_f["check"]["cases"])
    check("Programm: Topologie T02 mit Entformung ±Z, Symmetrie ⊥ Z und größter Wandstärke 16 mm – Nachweis in der Meldung, "
          "Kontrollrechnung brauchbar (Verschiebung < 10 × ohne Bedingung)",
          o_f["fertigung"]["hinterschnitte"] == 0 and o_f["fertigung"]["symmetrie"] == 0.0 and o_f["wand"]["dick"] == 0.0
          and "Hinterschnitte 0" in txt_f and "größte Wandstärke" in txt_f and np.isfinite(u_f)
          and u_f < 10.0 * ck["cases"][0]["max_u"],
          f"{len(o_f['history'])} Iterationen, {100 * o_f['history'][-1][2]:.1f} %, u {u_f:.4g} mm gegen "
          f"{ck['cases'][0]['max_u']:.4g} mm ohne Bedingung, Grauanteil {100 * o_f['history'][-1][5]:.0f} %")
    _hw = T.wand_max_hinweis(6.0, S.get_voxel_spacing(w.actors["voxel"][0].mapper.GetInput()))
    check("Programm: größte Wandstärke 6 mm bei Voxel 4 mm (< 3 Voxel) → Hinweis „nicht auflösen“",
          bool(_hw) and "nicht auflösen" in _hw, _hw)
    p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)
# ---------------------------------------------------------------------- 6) Kontrollrechnung, Lastfälle, Spannung
# a) volle Dichte: Form = Bauraum, Kontrollrechnung = direkte Rechnung
u_dir = float(np.max(np.abs(u0_full)))
chk_full = T.verify(T.density_surface(vox, np.ones(vox.n_cells)), vox, [bcs], MAT, h)
check("Kontrollrechnung: volle Dichte → Verschiebung wie direkt (±5 %, Kanten der Isofläche gebrochen)",
      abs(chk_full["cases"][0]["max_u"] / u_dir - 1) < 0.05, f"{chk_full['cases'][0]['max_u']:.4f} / {u_dir:.4f} mm")
# b) zwei Lastfälle ±y auf derselben Endfläche (in einem Lastfall höben sie sich auf)
end_face = G.faces(parts, G.plane_at(0, L_))
bcs2 = [bcs[0], G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], end_face),
        G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, 1000.0, 0], end_face)]
make2 = make_factory(parts, vox, pitch, bcs2)
o2 = T.optimize(make2, vox, bcs2, h, 0.4, case_of_load=[1, 2], log=lambda s: None)
r2 = o2["density"]
asym2 = float(np.mean(np.abs(r2 - r2[mir])))
chk2 = T.verify(T.density_surface(vox, r2), vox, o2["cases"], MAT, h)
uu = [c_["max_u"] for c_ in chk2["cases"]]
check("Lastfälle: zwei Fälle ±y → symmetrische Form, gleiche Verschiebung je Fall (±3 %)",
      len(o2["cases"]) == 2 and asym2 < 0.02 and abs(uu[0] / uu[1] - 1) < 0.03 and abs(o2["history"][-1][2] - 0.4) < 0.005,
      f"Asymmetrie {asym2:.4f}, u {uu[0]:.4f} / {uu[1]:.4f} mm, {len(o2['history'])} Iterationen")
# c) Ziel Spannung am Zugstab 40 × 10 × 10 mm, 2000 N → σ_voll = 20 MPa, zulässig 40 MPa
bar = G.import_shapes(Pos(20, 5, 5) * Box(40, 10, 10))
vb, pb = G.voxelize(bar, 40)
bcs3 = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(bar, G.plane_at(0, 0.0))),
        G.bc("force", "Kraft Vektor X,Y,Z (N)", [2000.0, 0, 0], G.faces(bar, G.plane_at(0, 40.0)))]
o3 = T.optimize_stress(make_factory(bar, vb, pb, bcs3), vb, bcs3, S.get_voxel_spacing(vb), 40.0, MAT, log=lambda s: None)
sr = o3["search"]
chosen = o3["volume_fraction"]
smaller = [v for v, sm, okk in sr if v < chosen and not okk]
smax3 = max(c_["max_vm_outside"] for c_ in o3["check"]["cases"])
check("Spannung: Zugstab σ_zul 40 MPa eingehalten, nächstkleineres Volumen (≤ 5 %-Punkte) überschritten",
      o3["reached"] and smax3 <= 40.0 and smaller and chosen - max(smaller) <= 0.05 + 1e-9 and 0.45 < chosen < 0.75,
      f"Volumen {100 * chosen:.1f} %, größte Spannung {smax3:.2f} MPa, Läufe {[(round(v, 3), round(sm, 1)) for v, sm, _ in sr]}")
# 9) (v4.2.15) Wandstärken: Kragträger 40 × 20 × 10 mm (8 000 Voxel), Nachweis per Kugel-Öffnung/-Erosion am Ergebnis
_g = _pv.ImageData(dimensions=(9, 8, 7)).cast_to_unstructured_grid()
_Hm, _N = T._kugel_matrix(_g, [1.0, 1.0, 1.0], 3.0 - 1e-6)
_xs = _rng.random(_g.n_cells) * 0.5 + 0.25
_w = _rng.random(_g.n_cells)
_f = lambda x_: _w @ T.dehnung(T.heaviside(x_, 0.5, 4.0), _Hm, 16.0)          # noqa: E731
_xh = T.heaviside(_xs, 0.5, 4.0)
_gr = T.heaviside_ableitung(_xs, 0.5, 4.0) * T.dehnung_transponiert(_w, _xh, T.dehnung(_xh, _Hm, 16.0), _Hm, 16.0)
_fd = np.array([(_f(_xs + 1e-6 * np.eye(_g.n_cells)[i]) - _f(_xs - 1e-6 * np.eye(_g.n_cells)[i])) / 2e-6 for i in range(40)])
_seed = np.zeros(_g.n_cells)
_seed[np.argmin(np.sum((np.asarray(_g.cell_centers().points) - [4.5, 3.5, 3.5]) ** 2, axis=1))] = 1.0
_ball = T.heaviside(T.dehnung(_seed, _Hm, 16.0), 0.5, 32.0) >= 0.5
check("Wandstärke: Dehnung der Keime – Ableitung = finite Differenzen, ein Keim ergibt genau eine Kugel (93 Voxel)",
      np.max(np.abs(_fd - _gr[:40])) / np.max(np.abs(_fd)) < 1e-6 and int(_ball.sum()) == _N == 93,
      f"rel. Abweichung {np.max(np.abs(_fd - _gr[:40])) / np.max(np.abs(_fd)):.1e}, Kugel {int(_ball.sum())} Voxel")
_ok_mma = True
_x, _st, _t = np.full(50, 0.3), {}, np.linspace(0.2, 1.0, 50)
for _k in range(60):
    _x = T._mma_schritt(_st, _x, 2 * (_x - _t), np.array([_x.mean() / 0.5 - 1, _x[:10].sum() - 1]),
                        np.vstack([np.full(50, 1 / 25.0), np.r_[np.ones(10), np.zeros(40)]]))
check("MMA (Maximalwandstärke): zwei Bedingungen an einer Spielaufgabe eingehalten (Mittel 0,5, Summe 1)",
      abs(_x.mean() - 0.5) < 1e-3 and abs(_x[:10].sum() - 1) < 1e-3, f"{_x.mean():.4f}, {_x[:10].sum():.4f}")
cb = G.import_shapes(Pos(20, 10, 5) * Box(40, 20, 10))
vbk, pbk = G.voxelize(cb, 40)
bck = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(cb, G.plane_at(0, 0.0))),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(cb, G.plane_at(0, 40.0)))]
mkk = make_factory(cb, vbk, pbk, bck)
hk = S.get_voxel_spacing(vbk)
_endk = np.isclose(np.asarray(vbk.points)[:, 0], 40.0)


def _c_sw(o_):                                                           # Schwarz-Weiß-Form nachgerechnet
    u_ = np.asarray(mkk((o_["density"] >= 0.5).astype(float), o_["cut_cache"]).solve()["displacements"])
    return 1000.0 * float(-u_[_endk, 1].mean())


_o0 = T.optimize(mkk, vbk, bck, hk, 0.4, log=lambda s: None)
_c0 = _c_sw(_o0)
_aus = T._nahe(vbk, hk, _o0["fixed"], 4.0)
_w0 = T.wandstaerke_pruefen(vbk, _o0["density"], r_min=T.wand_radien(5.0, None, hk)[0], ausnahme=_aus)
_ok = T.optimize(mkk, vbk, bck, hk, 0.4, log=lambda s: None, cut_cache=_o0["cut_cache"], mindestbreite=5.0,
                 maximalbreite=6.0, fertigung=T.Fertigung(vbk, entformung=(0, 0, 1), zweiseitig=True, symmetrie=(1,)))
_wk, _fk = _ok["wand"], _ok["fertigung"]
_vk = float(np.mean(_ok["density"] >= 0.5))
_ck = _c_sw(_ok)
# Steifigkeit < 2 × ohne Bedingung: fängt eine zerrissene Form (v4.2.15 PT2: einmal 1,7·10⁸ Nmm bei formal 0 % / 0 %)
check("Wandstärke min 5 / max 6 mm + Entformung ±Z + Symmetrie ⊥ Y: 0 % dünner, 0 % dicker, Hinterschnitte 0, "
      "Symmetrie 0, Volumen 40 % (±0,5 %), Form verbunden und steifer als 2 × ohne Bedingung",
      _wk["duenn"] == 0.0 and _wk["dick"] == 0.0 and _fk["hinterschnitte"] == 0 and _fk["symmetrie"] == 0.0
      and abs(_vk - 0.4) < 0.005 and _ok["projektion"]["abschluss"]["verbunden"] and _ck < 2.0 * _c0,
      f"Nachgiebigkeit (Schwarz-Weiß) {_ck:.1f} Nmm gegen {_c0:.1f} ohne Bedingung, Volumen {100 * _vk:.2f} %, "
      f"Abschluss {_ok['projektion']['abschluss']}; ohne Bedingung dünner als 5 mm "
      f"{100 * _w0['duenn']:.1f} %; {len(_ok['history'])} Iterationen, {sum(x_[4] for x_ in _ok['history']):.0f} s")
_o6 = T.optimize(mkk, vbk, bck, hk, 0.6, log=lambda s: None, cut_cache=_o0["cut_cache"], maximalbreite=4.0)
_d6 = T.wandstaerke_pruefen(vbk, T.optimize(mkk, vbk, bck, hk, 0.6, log=lambda s: None,
                                            cut_cache=_o0["cut_cache"])["density"],
                            r_max=T.wand_radien(None, 4.0, hk)[1], ausnahme=_aus)["dick"]
check("Wandstärke max 4 mm bei 60 %: 0 % dicker als 4 mm (ohne Bedingung > 0), Volumen 60 % (±0,5 %)",
      _o6["wand"]["dick"] == 0.0 and _d6 > 0 and abs(float(np.mean(_o6["density"] >= 0.5)) - 0.6) < 0.005,
      f"ohne Bedingung dicker als 4 mm {100 * _d6:.1f} %, {len(_o6['history'])} Iterationen")
# ---------------------------------------------------------------------- 10) (v4.2.16) Fläche darf schrumpfen
# Option je Randbedingung (Standard aus): Last auf die verbliebene Fläche umverteilt (Resultierende bleibt), Lagerfedern
# mit ρ^p, Empfindlichkeiten der dichteabhängigen Last und Lager (Doku 39)
check("Fläche darf schrumpfen: bei Drehmoment / starrer Kopplung gemeldet",
      "schrumpfen" in (T.check_supported([bcs[0], dict(bcs[1], subtype="Drehmoment (Nm)", schrumpfen=True)], []) or ""))
bcs_s = [dict(b_, schrumpfen=True) for b_ in bcs]
make_s = make_factory(parts, vox, pitch, bcs_s)
_cen = np.asarray(vox.cell_centers().points)
_rh = np.ones(vox.n_cells)
_rh[(_cen[:, 0] > 50.0) & (_cen[:, 1] < 10.0)] = 0.0                 # untere Hälfte der Lastfläche leer
_sh = make_s(_rh, out["cut_cache"])
_sh.solve()
_ld = _sh.topo_lasten[0]
_fh = _ld["s"] * _ld["w"][:, None] * _ld["F0"]
_unten = np.asarray(vox.points)[_ld["idx"], 1] < 10.0 - 1e-6
check("Fläche darf schrumpfen: untere Hälfte der Lastfläche leer → volle Last 1000 N auf der oberen Hälfte, unten 0",
      np.allclose(_sh.f_resultierende, [0.0, -1000.0, 0.0], atol=1e-6) and float(np.abs(_fh[_unten]).sum()) < 1e-9,
      f"Resultierende {np.round(_sh.f_resultierende, 6)} N, unten {float(np.abs(_fh[_unten]).sum()):.1e} N, Faktor {_ld['s']:.3f}")


def _nachgiebigkeit(mk_, vx_, rho_, cache_):                             # c = fᵀu und dc/dρ wie in optimize
    cl_ = T.hexa8_cells(vx_)
    so_ = mk_(rho_, cache_)
    u_ = np.asarray(so_.solve()["displacements"], dtype=np.float64)
    cc_ = getattr(so_, "cut_result", None) or cache_
    L_l = so_.n_levels
    Kf_ = so_.Ke_std_np.reshape(len(so_.Ke_std_np) // L_l, L_l, 24, 24)[:, L_l - 1]
    ce_ = T._strain_energy(u_, cl_, Kf_, so_.mat_of_part[so_.cell_part], cc_[0], np.asarray(cc_[1]))
    rq_ = T.quantize(rho_)
    ca_, dca_ = T._schrumpf_anteile(so_, u_, rq_, cl_, len(cl_), S.TOPO_PENALTY)
    s_ = S.TOPO_EMIN + (1 - S.TOPO_EMIN) * rq_ ** S.TOPO_PENALTY
    return (float(np.sum(s_ * ce_)) + ca_, -S.TOPO_PENALTY * rq_ ** (S.TOPO_PENALTY - 1) * (1 - S.TOPO_EMIN) * ce_ + dca_,
            cc_)


# Ableitungen gegen zentrale Differenzen (±0,03): Lasche mit Bohrung, Lager an der Bohrung (Federzeilen an der echten
# Fläche) und Last am Ende, beide schrumpfend; Zellen an der Bohrung und an der Lastfläche
lb = G.import_shapes(Pos(20, 10, 2) * Box(40, 20, 4) - Pos(8, 10, 2) * Cylinder(4, 4))
vlb, plb = G.voxelize(lb, 30)
bcl = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(lb, G.cylinder_r(4.0)), schrumpfen=True),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(lb, G.plane_at(0, 40.0)), schrumpfen=True)]
mkl = make_factory(lb, vlb, plb, bcl)
_rl = T.quantize(np.random.default_rng(2).uniform(0.3, 1.0, vlb.n_cells))
_c, _dc, _ccl = _nachgiebigkeit(mkl, vlb, _rl, None)
_cl = np.asarray(vlb.cell_centers().points)
_sel = list(np.argsort(np.abs(np.hypot(_cl[:, 0] - 8, _cl[:, 1] - 10) - 4))[:4]) + list(np.argsort(-_cl[:, 0])[:4])
_fd = []
for _e in _sel:
    _r1, _r2 = _rl.copy(), _rl.copy()
    _r1[_e] += 0.03
    _r2[_e] -= 0.03
    _fd.append((_nachgiebigkeit(mkl, vlb, _r1, _ccl)[0] - _nachgiebigkeit(mkl, vlb, _r2, _ccl)[0]) / 0.06)
_fd = np.array(_fd)
_err = float(np.linalg.norm(_dc[_sel] - _fd) / np.linalg.norm(_fd))
check("Fläche darf schrumpfen: Ableitungen (Lagerfedern ρ^p, umverteilte Last) gegen Differenzen (< 1 %)", _err < 0.01,
      f"relativer Fehler {100 * _err:.2f} %, analytisch {np.round(_dc[_sel], 4)}, Differenzen {np.round(_fd, 4)}")

# Kragträger, Lager und Last schrumpfen: konvergiert, Volumen 40 %, keine festen Zellen, Kontrollrechnung mit voller Last
# auf dem Teil der Flächen, der auf der Form liegt, und steifer als mit voller Lager-/Lastzone
_os = T.optimize(make_s, vox, bcs_s, h, 0.4, log=lambda s: None, cut_cache=out["cut_cache"])
_chs = T.verify(T.density_surface(vox, _os["density"]), vox, _os["cases"], MAT, h)["cases"][0]
_u0 = chk_g["cases"][0]["max_u"]
check("Fläche darf schrumpfen, Kragträger 40 %: konvergiert, Volumen ±0,5 %, keine festen Zellen, Kontrollrechnung "
      "volle Last 1000 N und steifer als mit voller Lager-/Lastzone",
      _os["converged"] and abs(_os["history"][-1][2] - 0.4) < 0.005 and int(_os["fixed"].sum()) == 0
      and np.allclose(_chs["F_res"], [0.0, -1000.0, 0.0], atol=1e-6) and _chs["max_u"] < _u0,
      f"{len(_os['history'])} Iterationen, Volumen {100 * _os['history'][-1][2]:.2f} %, Kontrollrechnung u_max "
      f"{_chs['max_u']:.4f} mm gegen {_u0:.4f} mm ({100 * (_chs['max_u'] / _u0 - 1):+.1f} %), Resultierende "
      f"{np.round(_chs['F_res'], 6)} N")
# ---------------------------------------------------------------------- 11) (v4.2.21, V1a) Bedienung der Topologie
# Echter Mausweg (QTest-Klick auf die Knöpfe des Fortschrittsfensters) am Kragbalken T02 (Auflösung 50, 1 250 Voxel):
# Abbrechen behält den Zwischenstand und zeigt die letzte Form, Fortsetzen rechnet weiter (gleiche Iterationszählung,
# Ergebnis wie ohne Unterbrechung), „Beenden und übernehmen“ wie reguläres Ende, Leeren verwirft; Dialog nur einmal
# (zweiter Aufruf bei offenem Dialog); Schätzung der Dauer; Diagramme (Anordnung, Geisterlinien, Restzeit)
import json, shutil, tempfile                                           # noqa: E401,E402
from PySide6.QtCore import QTimer, Qt                                   # noqa: E402
from PySide6.QtTest import QTest                                        # noqa: E402
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox, QLabel, QBoxLayout   # noqa: E402
from src.fem_api import Projekt                                         # noqa: E402
import src.progress_window as PW                                        # noqa: E402
for _n in ("warning", "critical", "information"):
    setattr(QMessageBox, _n, staticmethod(lambda *a, **k: None))
QMessageBox.exec = lambda self: 0                                      # Ergebnis-/Abbruchmeldung nicht modal blockieren lassen
work11 = tempfile.mkdtemp(prefix="fem_topopt_v1a_")
try:
    cases = os.path.join(ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cases, "T02_Kragbalken_KraftVektor.json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work11)
    d["cad_path"] = os.path.join(work11, os.path.basename(d["cad_path"]))
    proj = os.path.join(work11, "t02.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    p = Projekt(proj)
    w = p._w
    w.resize(1500, 900)
    w.show()
    w.res_spinbox.setValue(50)
    w.on_voxelize()

    def _fenster():
        return [w.central_stack.widget(i) for i in range(w.central_stack.count())
                if isinstance(w.central_stack.widget(i), PW.SolveProgress)]

    def _klick_nach(n_it, knopf):                                        # echter Mausklick, sobald n_it Iterationen da sind
        def poll():
            pw_ = _fenster()
            if pw_ and pw_[0].topo_series["c"].count() >= n_it and getattr(pw_[0], knopf).isEnabled():
                QTest.mouseClick(getattr(pw_[0], knopf), Qt.LeftButton)
            else:
                QTimer.singleShot(50, poll)
        QTimer.singleShot(50, poll)

    # (1) Dialog nur einmal: zweiter Aufruf bei offenem Dialog (Nachstellung der doppelten OK/Abbrechen-Knöpfe)
    dl_info = {}

    def _im_dialog():
        def offen():
            return [x_ for x_ in QApplication.topLevelWidgets() if isinstance(x_, QDialog) and x_.isVisible()
                    and x_.windowTitle() == "Topologieoptimierung"]
        dl_info["vor"] = len(offen())
        w.on_topology()
        dl_ = offen()
        dl_info["nach"] = len(dl_)
        dl_info["leisten"] = [len(x_.findChildren(QDialogButtonBox)) for x_ in dl_]
        dl_info["dauer"] = [l_.text() for l_ in dl_[0].findChildren(QLabel) if "Geschätzte Dauer" in l_.text()]
        dl_[0].reject()
    QTimer.singleShot(400, _im_dialog)
    w.on_topology()
    check("Topologie-Dialog: zweiter Aufruf bei offenem Dialog öffnet keinen zweiten (eine Knopfleiste), Sperre danach frei, "
          "Dauerschätzung im Dialog",
          dl_info.get("vor") == 1 and dl_info.get("nach") == 1 and dl_info.get("leisten") == [1]
          and not w._topology_dialog_offen and len(dl_info.get("dauer", [])) == 1, dl_info)

    # (2) Abbrechen → Zwischenstand und letzte Form; Fortsetzen; gleiche Güte wie ohne Unterbrechung
    t_ref = w.run_topology(0.5)
    _klick_nach(4, "abbrechen_btn")
    o_a = w.run_topology(0.5)
    n_a = len(o_a["history"])
    check("Abbrechen (Mausklick): Zwischenstand behalten, letzte Form angezeigt (ohne Kontrollrechnung), Verlauf bis dahin "
          "wie ohne Abbruch",
          o_a["abgebrochen"] == "abbrechen" and "check" not in o_a and o_a["surface"].n_cells > 0
          and w.topology_zwischenstand is not None and w.topology_result is o_a and w.actors.get("topology")
          and 4 <= n_a < len(t_ref["history"])
          and all(abs(a_[1] - b_[1]) < 1e-5 * a_[1] for a_, b_ in zip(t_ref["history"][:4], o_a["history"][:4])),
          f"{n_a} Iterationen, Referenz {len(t_ref['history'])}")
    o_f = w.topology_fortsetzen()
    its_ = [x_[0] for x_ in o_f["history"]]
    check("Fortsetzen: Iterationen zählen weiter (1…n ohne Lücke), konvergiert, Volumen 50 % (±0,5 %), Kontrollrechnung da, "
          "Zwischenstand verbraucht, Nachgiebigkeit wie ohne Unterbrechung (±3 %)",
          its_ == list(range(1, len(its_) + 1)) and len(its_) > n_a and o_f["converged"] and "check" in o_f
          and abs(o_f["history"][-1][2] - 0.5) < 0.005 and w.topology_zwischenstand is None
          and abs(o_f["history"][-1][1] / t_ref["history"][-1][1] - 1) < 0.03,
          f"{len(its_)} Iterationen (Referenz {len(t_ref['history'])}), c {o_f['history'][-1][1]:.1f} gegen "
          f"{t_ref['history'][-1][1]:.1f} Nmm")

    # (3) Beenden und letzte Lösung übernehmen; (4) Leeren
    _klick_nach(3, "beenden_btn")
    o_b = w.run_topology(0.5)
    check("Beenden und letzte Lösung übernehmen (Mausklick): vorzeitig beendet, Kontrollrechnung und Glättung wie beim "
          "regulären Ende, kein Zwischenstand, Meldung nennt es",
          o_b["abgebrochen"] == "beenden" and w.topology_zwischenstand is None
          and "vorzeitig beendet" in w._topology_report(o_b)
          # ab v5.3.5 (TO4, Entscheid „Rechnung auf zerfallener Form ist wertlos“): wie beim regulären Ende –
          # zusammenhängende Form: Kontrollrechnung mit Feldern; zerfallene Form: keine Kontrollrechnung, Warnung
          and (("check" in o_b and o_b["check"] is not None and "Von-Mises max. (MPa)" in o_b["surface"].point_data)
               if not (o_b.get("zusammenhang") or {}).get("zerfallen")
               else (o_b.get("check") is None and "ACHTUNG: Die Form zerfällt" in w._topology_report(o_b)))
          and len(o_b["history"]) < len(t_ref["history"]),
          f"{len(o_b['history'])} Iterationen, Form zerfallen {(o_b.get('zusammenhang') or {}).get('zerfallen')}")
    _klick_nach(3, "abbrechen_btn")
    w.run_topology(0.5)
    w.topology_leeren()
    check("Leeren: Zwischenstand und angezeigte Zwischenform verworfen", w.topology_zwischenstand is None
          and w.topology_result is None and not w.actors.get("topology"))

    # (5) Fortschrittsfenster: Anordnung, Geisterlinien, Restzeit, Legende neben dem Titel
    rest_txt = []

    def _lies_rest():
        pw_ = _fenster()
        if pw_ and pw_[0].topo_series["c"].count() >= 8:
            rest_txt.append(pw_[0].rest_label.text())
            rest_txt.append(pw_[0].topo_ghosts and len(pw_[0].topo_ghosts))
            pw_[0].neben_cb.setChecked(True)
            rest_txt.append(pw_[0].chart_lay.direction() == QBoxLayout.LeftToRight)
            rest_txt.append(pw_[0].topo_box.isVisibleTo(pw_[0]) and pw_[0].pcg_box.isVisibleTo(pw_[0]))
            rest_txt.append(pw_[0].topo_view.height() >= 150)
            pw_[0].neben_cb.setChecked(False)
            QTest.mouseClick(pw_[0].abbrechen_btn, Qt.LeftButton)
        else:
            QTimer.singleShot(50, _lies_rest)
    QTimer.singleShot(50, _lies_rest)
    n_geist = len(PW._VERLAEUFE)                                        # Geisterlinien entstehen beim Anlegen des Fensters
    w.run_topology(0.5)
    w.topology_leeren()
    check("Fortschrittsfenster: Restzeit aus mittlerer Iterationsdauer, Geisterlinien früherer Rechnungen (3 je Rechnung, "
          "höchstens 10), Diagramme wahlweise über-/nebeneinander, beide sichtbar und nicht nur ein Streifen",
          len(rest_txt) == 5 and "Restzeit" in rest_txt[0] and rest_txt[1] == 3 * min(n_geist, PW.GEISTER_MAX)
          and rest_txt[2] and rest_txt[3] and rest_txt[4] and 2 <= len(PW._VERLAEUFE) <= PW.GEISTER_MAX,
          f"{rest_txt}, Verläufe {len(PW._VERLAEUFE)}")
    for _ in range(PW.GEISTER_MAX + 2):                                  # nie mehr als 10 Geisterläufe
        PW._VERLAEUFE.append({"titel": "x", "c": [(1, 1.0)], "change": [(1, 0.1)], "grau": [(1, 0.5)]})
    _pw = PW.SolveProgress(None, "Test")
    check("Geisterlinien: höchstens die letzten 10 Rechnungen", len(_pw.topo_ghosts) == 3 * PW.GEISTER_MAX,
          len(_pw.topo_ghosts))
    _pw.close()

    # (6) Schätzung: wächst mit Lastfällen und Projektion; bei Spannung länger
    t1 = w._topo_dauer_text(False, False, 1)
    check("Dauerschätzung: Text mit Dauer; mehr Lastfälle, Projektion und Ziel Spannung ergeben längere Schätzung",
          "Geschätzte Dauer" in t1 and w._topo_dauer_text(False, False, 4) != t1 and w._topo_dauer_text(True, False, 1) != t1
          and w._topo_dauer_text(False, True, 1) != t1, t1)
    p.schliessen()
finally:
    shutil.rmtree(work11, ignore_errors=True)
# ---------------------------------------------------------------------- 12) (v4.2.28, O3) NaN-Schutz
# Rechnung liefert ab der 4. Lösung NaN (Form zerrissen, Doku 33 V1a Nr. 8): sauberer Abbruch mit Meldung, letzte gültige
# Lösung bleibt (endlich, Ergebnisse der Iteration 3), kein IndexError; schon die 1. Lösung NaN → ValueError mit Meldung
parts12 = G.import_shapes(Pos(30.0, 10.0, 2.0) * Box(60.0, 20.0, 4.0))
vox12, pitch12 = G.voxelize(parts12, 60)
bcs12 = [G.bc("support", "Fest (XYZ gesperrt)", 0, G.faces(parts12, G.plane_at(0, 0.0))),
         G.bc("force", "Kraft Vektor X,Y,Z (N)", [0, -1000.0, 0], G.faces(parts12, G.plane_at(0, 60.0)))]
make12 = make_factory(parts12, vox12, pitch12, bcs12)
h12 = S.get_voxel_spacing(vox12)


def _mit_nan(ab):
    zaehler = {"n": 0}

    def mk(rho, cache, bcs_k=None):
        sv = make12(rho, cache, bcs_k)
        orig = sv.solve

        def solve():
            res = orig()
            zaehler["n"] += 1
            if zaehler["n"] >= ab:
                res["displacements"] = np.asarray(res["displacements"], dtype=np.float64) * np.nan
            return res
        sv.solve = solve
        return sv
    return mk


log12 = []
try:
    o12 = T.optimize(_mit_nan(4), vox12, bcs12, h12, 0.4, log=log12.append)
    err12 = None
except Exception as e_:                                                 # noqa: BLE001
    o12, err12 = None, e_
check("NaN-Schutz: ab Iteration 4 keine endliche Lösung → Abbruch mit Meldung, 3 gültige Iterationen, Dichte endlich, "
      "Ergebnisse endlich, nicht konvergiert",
      err12 is None and o12["nan_abbruch"] and "Iteration 4" in o12["nan_abbruch"] and len(o12["history"]) == 3
      and np.all(np.isfinite(o12["density"])) and np.all(np.isfinite(o12["x"])) and not o12["converged"]
      and all(np.all(np.isfinite(r_["displacements"])) for r_ in o12["results"])
      and any("abgebrochen" in z_ for z_ in log12),
      err12 if err12 else f"{len(o12['history'])} Iterationen, {o12['nan_abbruch']}")
try:
    T.optimize(_mit_nan(1), vox12, bcs12, h12, 0.4, log=lambda s: None)
    err12b = None
except ValueError as e_:
    err12b = str(e_)
check("NaN-Schutz: schon die 1. Lösung nicht endlich → ValueError mit Meldung (keine leere history)",
      bool(err12b) and "nicht endlich" in err12b, err12b)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
