# testart: cpu
"""Messwerkzeug und Pfad entlang der Oberfläche (v4.2.24, Doku 13). Aufruf: venv\\Scripts\\python.exe tests\\test_messen.py

A  Rechenmodul (postprocessing/measure.py) am Quader, Dreieckprisma, Zylinder, Kugel: Abstände, Winkel, Radien,
   Hüllquader – exakt (1e-9)
B  Pfad „gerade über die Fläche“ (surface_path.make_path) am Zylinder und am Quader mit Punkten, die nicht auf
   Netzpunkten liegen: Weg gegen die Sollbogenlänge, Anfang/Ende an den gewählten Punkten (bis v4.2.23 endete der
   Pfad nach wenigen mm, sobald die Normalen an den Punkten mehr als 90° auseinander lagen)
C  Oberfläche (offscreen): Messen per Rechtsklick (on_pick) in Setup an Platte mit Bohrung, Maßlinie im Bild,
   Hüllquader, Ausschluss gegen Pfad/Punkt-Inspektor
Kein Lösen, keine GPU.
"""
import os
import sys
import shutil
import tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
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


# ------------------------------------------------------------------------------------------------------ A: Rechenmodul
import src.postprocessing.measure as M                                  # noqa: E402
from build123d import Axis, Box, Cylinder, Sphere, Pos, Polygon, extrude, GeomType, Plane   # noqa: E402

box = Box(100, 30, 20)
fx, fy, fz = (box.faces().sort_by(Axis.X), box.faces().sort_by(Axis.Y), box.faces().sort_by(Axis.Z))
F = {n: M.beschreibe_flaeche(f) for n, f in
     [("x-", fx[0]), ("x+", fx[-1]), ("y-", fy[0]), ("y+", fy[-1]), ("z-", fz[0]), ("z+", fz[-1])]}
TOL = 1e-9

r = M.abstand_punkt_punkt([1.0, 2.0, 3.0], [4.0, 6.0, 15.0])
check("Punkt–Punkt: (3, 4, 12) → 13 mm, Komponenten", abs(r.wert - 13.0) < TOL and np.allclose(r.daten["delta"], [3, 4, 12])
      and len(r.linien) == 1 and np.allclose(r.ort, [2.5, 4.0, 9.0]), r.text())
check("Fläche–Fläche parallel: Quader 100 / 30 / 20 mm (Normalabstand)",
      abs(M.abstand_flaeche_flaeche(F["x-"], F["x+"]).wert - 100) < TOL
      and abs(M.abstand_flaeche_flaeche(F["y-"], F["y+"]).wert - 30) < TOL
      and abs(M.abstand_flaeche_flaeche(F["z-"], F["z+"]).wert - 20) < TOL)
r = M.abstand_flaeche_flaeche(F["x+"], F["z+"])
check("Fläche–Fläche nicht parallel, an der Kante: kleinster Abstand 0", abs(r.wert) < 1e-9, r.text())
r = M.abstand_punkt_flaeche([10.0, 5.0, 25.0], F["z+"])
check("Punkt–Fläche: Normalabstand 15 mm, Fußpunkt senkrecht darunter",
      abs(r.wert - 15) < TOL and np.allclose(r.daten["fusspunkt"], [10, 5, 10]), r.text())
r = M.abstand_punkt_flaeche([80.0, 5.0, 25.0], F["z+"])
check("Punkt–Fläche: Fußpunkt außerhalb der Fläche wird gemeldet, Wert bleibt Normalabstand",
      abs(r.wert - 15) < TOL and "außerhalb" in r.daten["verfahren"], r.text())
w90 = M.winkel_flaechen(F["x+"], F["z+"])
check("Winkel Fläche–Fläche: Quaderecke 90°, gegenüberliegende 0°",
      abs(w90.wert - 90.0) < TOL and abs(M.winkel_flaechen(F["x-"], F["x+"]).wert) < 1e-6,
      f"{w90.wert:.12f}° / {M.winkel_flaechen(F['x-'], F['x+']).wert:.2e}°")
check("Winkel: Maßlinie hat zwei Schenkel und den Bogen", len(w90.linien) == 3 and w90.linien[2].shape[0] > 3)
es = [M.beschreibe_kante(e) for e in box.edges()]
ex = [e for e in es if abs(e.richtung[0]) > .9]
ey = [e for e in es if abs(e.richtung[1]) > .9]


def teilen_ecke(a, b):
    return min(np.linalg.norm(p - q) for p in (a.start, a.ende) for q in (b.start, b.ende)) < 1e-9


paar = next((a, b) for a in ex for b in ey if teilen_ecke(a, b))
check("Winkel Kante–Kante: Quaderecke 90°, parallele 0°, windschiefe 90°",
      abs(M.winkel_kanten(*paar).wert - 90.0) < TOL and abs(M.winkel_kanten(ex[0], ex[1]).wert) < TOL
      and abs(M.winkel_kanten(ex[0], next(e for e in ey if abs(e.mitte[2] - ex[0].mitte[2]) > 1)).wert - 90.0) < TOL)
# gleichseitiges Dreieckprisma: Flächenwinkel und Kantenwinkel 60°
tri = extrude(Polygon((0, 0), (20, 0), (10, 10 * 3 ** 0.5), align=None), 30)
fl = [M.beschreibe_flaeche(f) for f in tri.faces() if str(f.geom_type).endswith("PLANE")]
seit = [f for f in fl if abs(f.richtung[2]) < 1e-9]
check("Winkel Fläche–Fläche am Dreieckprisma: 60° (Innenwinkel, Normalen 120° zueinander)",
      abs(M.winkel_flaechen(seit[0], seit[1]).wert - 60.0) < 1e-9 and abs(M.winkel_flaechen(seit[0], seit[1]).daten["normalenwinkel"] - 120.0) < 1e-9)
kt = [M.beschreibe_kante(e) for e in tri.edges() if str(e.geom_type).endswith("LINE")]
ebene = [k for k in kt if abs(k.richtung[2]) < 1e-9]
pa = next((a, b) for a in ebene for b in ebene if a is not b and teilen_ecke(a, b))
check("Winkel Kante–Kante am Dreieck: 60°", abs(M.winkel_kanten(*pa).wert - 60.0) < 1e-9, f"{M.winkel_kanten(*pa).wert:.10f}°")
zyl = Cylinder(5, 40)
fc = M.beschreibe_flaeche(next(f for f in zyl.faces() if str(f.geom_type).endswith("CYLINDER")))
r = M.radius_durchmesser(fc, [5.0, 0.0, 3.0])
check("Radius/Durchmesser Zylinderfläche: R 5, Ø 10; Maßlinie von der Achse zur Fläche",
      abs(r.daten["radius"] - 5) < TOL and np.allclose(r.linien[0], [[0, 0, 3], [5, 0, 3]]), r.text())
kreis = M.beschreibe_kante(next(e for e in zyl.edges() if str(e.geom_type).endswith("CIRCLE")))
check("Radius Kreiskante: 5 mm", abs(M.radius_durchmesser(kreis).daten["radius"] - 5) < TOL)
kug = M.beschreibe_flaeche(Sphere(7).faces()[0])
check("Radius Kugelfläche: 7 mm", abs(M.radius_durchmesser(kug, [0, 7, 0]).daten["radius"] - 7) < TOL)
h = M.huellquader([box])
check("Hüllquader Quader achsparallel: 100 × 30 × 20 mm, Volumen 60000", np.allclose(h["groesse"], [100, 30, 20], atol=TOL)
      and abs(h["volumen"] - 60000) < 1e-6, str(h["groesse"]))
check("Hüllquader Zylinder R 5, Länge 40: 10 × 10 × 40", np.allclose(M.huellquader([zyl])["groesse"], [10, 10, 40], atol=1e-6))
from src.geometry import grid_frame as GF                               # noqa: E402
th = np.radians(30.0)
Rz = np.array([[np.cos(th), -np.sin(th), 0], [np.sin(th), np.cos(th), 0], [0, 0, 1]])
bd = GF.drehe_shape(box, Rz)                                            # Quader im Rahmen um 30° gedreht
check("Hüllquader im Modellsystem (Achsen Rᵀ) 100 × 30 × 20, am Bauteil ausgerichtet: Länge/Breite/Höhe",
      np.allclose(M.huellquader([bd], achsen=Rz.T)["groesse"], [100, 30, 20], atol=1e-7)
      and np.allclose(M.huellquader([bd], ausgerichtet=True)["groesse"], [100, 30, 20], atol=1e-7)
      and not np.allclose(M.huellquader([bd])["groesse"], [100, 30, 20], atol=1e-3),
      f"achsparallel im Rahmen {np.round(M.huellquader([bd])['groesse'], 3)}")
two = M.huellquader([box, Pos(100, 0, 0) * Box(10, 10, 50)])
check("Hüllquader Baugruppe aus zwei Körpern", np.allclose(two["groesse"], [155, 30, 50], atol=1e-7), str(two["groesse"]))

# ------------------------------------------------------------------------------------------------------------ B: Pfad
import pyvista as pv                                                    # noqa: E402
from src.postprocessing.surface_path import make_path, SurfaceProjector, _triangles   # noqa: E402

RAD, LEN = 10.0, 60.0
cyl = pv.Cylinder(center=(0, 0, LEN / 2), direction=(0, 0, 1), radius=RAD, height=LEN, resolution=64,
                  capping=False).triangulate().subdivide(4)
X = np.asarray(cyl.points)
tri_c = _triangles(cyl)
proj = SurfaceProjector(X, tri_c)


def auf_zyl(phi_deg, z):
    p = np.radians(phi_deg)
    return np.array([RAD * np.cos(p), RAD * np.sin(p), z])


def soll_bogen(a, b):
    """Länge der Strecke a–b, entlang der mittleren Normale der Mantelnormalen an a und b auf den unendlichen Zylinder
    projiziert (Austritt des Strahls aus dem Körper, fein abgetastet)."""
    n_ = a[:2] / np.hypot(*a[:2]) + b[:2] / np.hypot(*b[:2])
    n_ = n_ / np.linalg.norm(n_)
    S = a[None, :] + np.linspace(0.0, 1.0, 200001)[:, None] * (b - a)[None, :]
    sn = S[:, 0] * n_[0] + S[:, 1] * n_[1]
    lam = -sn + np.sqrt(sn ** 2 - (S[:, 0] ** 2 + S[:, 1] ** 2) + RAD ** 2)
    Pq = np.stack([S[:, 0] + lam * n_[0], S[:, 1] + lam * n_[1], S[:, 2]], axis=1)
    return float(np.linalg.norm(np.diff(Pq, axis=0), axis=1).sum())


rng = np.random.default_rng(1)
worst_len, worst_end, hinweise, mit_ansicht = 0.0, 0.0, 0, 0
worst_mantel, worst_strecke = 0.0, 0.0
for k in range(30):
    phi0 = rng.uniform(0, 360)
    dphi = rng.uniform(5, 150) * rng.choice([-1, 1])           # beide Punkte auf der der Kamera zugewandten Seite
    a, b = auf_zyl(phi0, rng.uniform(5, 55)), auf_zyl(phi0 + dphi, rng.uniform(5, 55))
    mid = np.radians(phi0 + dphi / 2)
    sp = make_path(X, tri_c, a, b, mode="gerade", n=400, projector=proj, ansicht=[np.cos(mid), np.sin(mid), 0.0])
    soll = soll_bogen(a, b)
    worst_len = max(worst_len, abs(sp.s[-1] / soll - 1))
    worst_end = max(worst_end, np.linalg.norm(sp.points[0] - a), np.linalg.norm(sp.points[-1] - b))
    hinweise += getattr(sp, "hinweis", None) is not None
    worst_mantel = max(worst_mantel, float(np.abs(np.hypot(sp.points[:, 0], sp.points[:, 1]) - RAD).max()))
    worst_strecke = max(worst_strecke, abs(sp.laenge_strecke / np.linalg.norm(b - a) - 1))
check("Pfad am Zylinder, 30 Punktpaare (5°…150° auseinander, nicht auf Netzpunkten): Weg = Sollwert (±1 %)",
      worst_len < 0.01, f"größte Abweichung {worst_len:.3%}")
check("Pfad am Zylinder: die Linie liegt auf der Mantelfläche (Sehne des 64-Eck-Netzes ≤ 0,0121 mm), Länge der Strecke = Abstand der Punkte",
      worst_mantel < RAD * (1 - np.cos(np.pi / 64)) + 1e-4 and worst_strecke < 0.01, f"Mantelabstand {worst_mantel:.5f} mm, Strecke {worst_strecke:.3%}")
check("Pfad am Zylinder: beginnt und endet an den gewählten Punkten (Netzsehne ≤ 0,05 mm), kein Rückfall",
      worst_end < 0.05 and hinweise == 0, f"größte Abweichung {worst_end:.4f} mm, Rückfälle {hinweise}")
a, b = auf_zyl(10, 20.0), auf_zyl(135, 40.0)                    # 125° auseinander: Normalen > 90° (Ursache, Doku 33)
sp_o = make_path(X, tri_c, a, b, mode="gerade", n=400, projector=proj)         # ohne Ansicht, nach Wicklung
sp_a = make_path(X, tri_c, a, b, mode="gerade", n=400, projector=proj, ansicht=[np.cos(np.radians(72.5)), np.sin(np.radians(72.5)), 0])
check("Pfad bei Normalen > 90° auseinander (125°): mit und ohne Ansichtsrichtung der Sollbogen, nicht der Mini-Abschnitt",
      abs(sp_o.s[-1] / soll_bogen(a, b) - 1) < 0.01 and abs(sp_a.s[-1] / soll_bogen(a, b) - 1) < 0.01,
      f"{sp_o.s[-1]:.2f} / {sp_a.s[-1]:.2f} mm, Soll {soll_bogen(a, b):.2f} mm")
# Quader: ebene Fläche, Punkte zwischen den Netzpunkten → Strecke exakt
bx = pv.Box(bounds=(-50, 50, -15, 15, -10, 10)).triangulate().subdivide(3)
Xb, tb = np.asarray(bx.points), _triangles(bx)
pb = SurfaceProjector(Xb, tb)
p0, p1 = np.array([-21.3, 7.7, 10.0]), np.array([35.9, -3.1, 10.0])
spb = make_path(Xb, tb, p0, p1, mode="gerade", n=400, projector=pb, ansicht=[0, 0, 1])
check("Pfad auf ebener Quaderfläche: genau die Strecke zwischen den gewählten Punkten",
      abs(spb.s[-1] - np.linalg.norm(p1 - p0)) < 1e-6 and np.linalg.norm(spb.points[0] - p0) < 1e-9
      and np.linalg.norm(spb.points[-1] - p1) < 1e-9, f"{spb.s[-1]:.6f} / {np.linalg.norm(p1 - p0):.6f} mm")
# über die Kante auf die Seitenfläche: kein Umweg entlang der Kante, Linie auf der Fläche, Weg zwischen Luftlinie und Abwicklung
p0, p1 = np.array([20.0, 4.0, 10.0]), np.array([50.0, -6.0, 3.0])
spk = make_path(Xb, tb, p0, p1, mode="gerade", n=400, projector=pb, ansicht=[1, 0, 1])
kante_abst = np.hypot(spk.points[:, 0] - 50.0, spk.points[:, 2] - 10.0)            # Abstand zur Quaderkante x = 50, z = 10
auf_flaeche = np.linalg.norm(pb.project(spk.points)[0] - spk.points, axis=1).max()
check("Pfad über die Quaderkante: Anfang und Ende genau, Linie auf der Fläche, Weg zwischen Luftlinie und Abwicklung",
      np.linalg.norm(spk.points[0] - p0) < 1e-9 and np.linalg.norm(spk.points[-1] - p1) < 1e-9 and auf_flaeche < 1e-9
      and np.linalg.norm(p1 - p0) <= spk.s[-1] <= 30.0 + 7.0 + 10.0 + 1e-6, f"{spk.s[-1]:.3f} mm")
nah_ = np.where(kante_abst < 0.3)[0]                                           # Punkte nahe der Kante: genau eine Querung
abw_k = float(np.hypot(30.0 + 7.0, 10.0))                                     # Abwicklung: 37 mm quer zur Kante, 10 mm entlang
check("Pfad über die Quaderkante: kein Umweg entlang der Kante (eine Querung: Punkte nahe der Kante zusammenhängend, Ausdehnung entlang der Kante ≤ 1 mm, Weg ≤ 1 % über der Abwicklung)",
      len(nah_) > 0 and np.all(np.diff(nah_) == 1) and np.ptp(spk.points[nah_, 1]) <= 1.0 and spk.s[-1] <= 1.01 * abw_k,
      f"{len(nah_)} Punkte nahe der Kante auf {np.ptp(spk.points[nah_, 1]):.2f} mm entlang, Weg {spk.s[-1]:.3f} / Abwicklung {abw_k:.3f} mm")
check("Pfad: Länge der Strecke und der projizierten Linie getrennt (Strecke = Luftlinie der Punkte, Linie >= Strecke)",
      abs(spk.laenge_strecke - np.linalg.norm(p1 - p0)) < 1e-9 and spk.s[-1] >= spk.laenge_strecke - 1e-9,
      f"Strecke {spk.laenge_strecke:.3f} mm, Linie {spk.s[-1]:.3f} mm")


def knickstellen(P, grad=3.0):
    """Anzahl der Stellen (zusammenhängende Abschnitte), an denen die Linie um mehr als `grad` abknickt."""
    d = np.diff(P, axis=0)
    d = d / np.linalg.norm(d, axis=1)[:, None]
    w = np.degrees(np.arccos(np.clip((d[1:] * d[:-1]).sum(axis=1), -1.0, 1.0)))
    idx = np.where(w > grad)[0]
    return 0 if len(idx) == 0 else 1 + int((np.diff(idx) > 2).sum())


# Würfel 40 mm, Strecke von der Oberseite zur Seitenfläche (läuft durch das Bauteil): der nächste Flächenpunkt springt dort, wo
# die Strecke von einer Fläche zur anderen wechselt – die Linie darf die Kante nicht als Sehne abschneiden (Nutzertest
# 25.10.: zwei Knicke, 12-mm-Schritt)
wf = pv.Box(bounds=(0, 40, 0, 40, 0, 40)).triangulate().subdivide(3)
Xw, tw = np.asarray(wf.points), _triangles(wf)
pw = SurfaceProjector(Xw, tw)
for (a_, b_, abw) in [((12, 20, 40), (40, 14, 28), float(np.hypot(40, 6))), ((12, 20, 40), (40, 20, 10), 58.0),
                      ((30, 20, 40), (40, 20, 30), 20.0)]:
    a_, b_ = np.array(a_, float), np.array(b_, float)
    spw = make_path(Xw, tw, a_, b_, mode="gerade", n=400, projector=pw, ansicht=[0.9, -1.1, 0.8])
    schr = np.linalg.norm(np.diff(spw.points, axis=0), axis=1)
    check(f"Pfad Würfel {a_.astype(int).tolist()} → {b_.astype(int).tolist()}: kein Sprung über die Kante, ein Knick an der Kante, "
          f"Weg nahe der Abwicklung ({abw:.2f} mm, ±1 %)",
          schr.max() <= 4.0 * spw.s[-1] / 399 and knickstellen(spw.points) == 1 and abs(spw.s[-1] / abw - 1) < 0.01
          and np.linalg.norm(spw.points[0] - a_) < 1e-9 and np.linalg.norm(spw.points[-1] - b_) < 1e-9
          and abs(spw.laenge_strecke - np.linalg.norm(b_ - a_)) < 1e-9,
          f"größter Schritt {schr.max():.3f} mm (Mittel {spw.s[-1] / 399:.3f}), Knicke {knickstellen(spw.points)}, Weg {spw.s[-1]:.3f} mm")
# Kürzester Weg über die Fläche (exakt im abgewickelten Dreiecksstreifen, Trichter-Verfahren): Weg gegen die Abwicklung ±1 %
for (a_, b_, abw) in [((12, 20, 40), (40, 14, 28), float(np.hypot(40, 6))), ((12, 20, 40), (40, 20, 10), 58.0),
                      ((30, 20, 40), (40, 20, 30), 20.0)]:
    a_, b_ = np.array(a_, float), np.array(b_, float)
    spg = make_path(Xw, tw, a_, b_, mode="kuerzester", n=400, projector=pw)
    schr = np.linalg.norm(np.diff(spg.points, axis=0), axis=1)
    check(f"Kürzester Weg Würfel {a_.astype(int).tolist()} → {b_.astype(int).tolist()}: Weg gegen die Abwicklung ({abw:.2f} mm, ±1 %), "
          f"Linie auf der Fläche, kein Sprung",
          abs(spg.s[-1] / abw - 1) < 0.01 and np.linalg.norm(pw.project(spg.points)[0] - spg.points, axis=1).max() < 1e-6
          and schr.max() <= 2.0 * spg.s[-1] / 399 and np.linalg.norm(spg.points[0] - a_) < 1e-9
          and np.linalg.norm(spg.points[-1] - b_) < 1e-9,
          f"Weg {spg.s[-1]:.3f} mm ({spg.s[-1] / abw - 1:+.2%}), größter Schritt {schr.max():.3f} mm")
spw = make_path(Xw, tw, np.array([5.0, 5.0, 40.0]), np.array([35.0, 35.0, 40.0]), mode="gerade", n=400, projector=pw, ansicht=[0, 0, 1])
check("Pfad Würfel, beide Punkte auf der Oberseite: gerade, kein Knick, Weg = Strecke",
      knickstellen(spw.points) == 0 and abs(spw.s[-1] - spw.laenge_strecke) < 1e-6 and spw.hinweis is None,
      f"{spw.s[-1]:.4f} / {spw.laenge_strecke:.4f} mm")
# Hohlkehle (innere Ecke, Strecke durch die Luft): Projektion entlang der mittleren Normale, beide Flächen, Linie auf der Fläche
Lpts = np.array([[0, 0, -10], [60, 0, -10], [60, 0, 30], [40, 0, 30], [40, 0, 0], [0, 0, 0]], dtype=float)
Lm = pv.PolyData(Lpts, faces=np.array([6, 0, 1, 2, 3, 4, 5])).triangulate().extrude((0, 30, 0), capping=True).triangulate().subdivide(3)
XL, tL = np.asarray(Lm.points), _triangles(Lm)
pL = SurfaceProjector(XL, tL)
l0, l1 = np.array([10.0, 10.0, 0.0]), np.array([40.0, 10.0, 20.0])
spl = make_path(XL, tL, l0, l1, mode="gerade", n=400, projector=pL, ansicht=[-1, 0, 1])
auf_l = np.linalg.norm(pL.project(spl.points)[0] - spl.points, axis=1).max()
check("Pfad über eine Hohlkehle (Strecke durch die Luft): Linie liegt auf Boden und Wand, Weg = Boden 30 + Wand 20 mm",
      auf_l < 1e-6 and abs(spl.s[-1] - 50.0) < 0.5 and np.linalg.norm(spl.points[0] - l0) < 1e-9
      and np.linalg.norm(spl.points[-1] - l1) < 1e-9, f"Linie {spl.s[-1]:.3f} mm, Abstand zur Fläche {auf_l:.2e} mm")

# --------------------------------------------------------------------------------------------------------- C: Oberfläche
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as MAIN                                                 # noqa: E402
from build123d import export_step, Compound                            # noqa: E402

work = tempfile.mkdtemp(prefix="fem_messen_")
msgs = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: msgs.append((_n, title, text))))
try:
    platte = Box(100, 60, 10) - Pos(30, 0, 0) * Cylinder(6, 10)
    step = os.path.join(work, "platte.step")
    export_step(Compound([platte]), step)
    w = MAIN.MainWindow()
    w.resize(1400, 850)
    w.show()
    app.processEvents()
    w.on_import_cad(step)
    app.processEvents()
    sh = w.cad_parts[0]["shape"]
    bb = sh.bounding_box()
    lo, hi = np.array([bb.min.X, bb.min.Y, bb.min.Z]), np.array([bb.max.X, bb.max.Y, bb.max.Z])
    mitte = 0.5 * (lo + hi)
    check("GUI: Messen-Gruppe in Setup und Auswertung sichtbar",
          w.measure_btn.isVisibleTo(w) and w.bbox_btn in w.measure_menu.actions() and w.tabs.currentIndex() == 0
          and not w.measure_btn.isChecked())

    w.plotter.render_window.SetSize(1000, 700)                           # offscreen sonst 0 × 0: Drehen/Projektion rechnen mit der Größe
    w.plotter.render()
    app.processEvents()

    def rechtsklick(p):
        w.on_pick(np.asarray(p, dtype=float))
        app.processEvents()
    # Abstand Fläche–Fläche: Oberseite gegen Unterseite = Dicke 10
    w.set_measure_mode("flaeche_flaeche")
    n0 = len(getattr(w, "measurement_actors", []))
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    check("Messen: erste Wahl wird markiert, noch kein Ergebnis", len(w._measure_sel) == 1 and not w.measure_results)
    rechtsklick([lo[0] + 20, lo[1] + 15, lo[2]])
    r = w.measure_results[-1] if w.measure_results else None
    check("Messen Fläche–Fläche: Oberseite–Unterseite 10 mm, Maßlinie und Beschriftung im Bild",
          r is not None and abs(r.wert - 10.0) < 1e-9 and len(w.measurement_actors) >= n0 + 3
          and w.measurements_list.count() == 1 and "10,000 mm" in w.statusBar().currentMessage(),
          "" if r is None else r.text())
    # Punkt–Punkt (Punkte werden auf die Fläche gelegt)
    w.set_measure_mode("punkt_punkt")
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 80, lo[1] + 45, hi[2] - 1e-3])
    r = w.measure_results[-1]
    soll = float(np.linalg.norm([60.0, 30.0]))
    check("Messen Punkt–Punkt auf der Oberseite: √(60² + 30²) mm; Komponenten im Modellsystem im Text",
          abs(r.wert - soll) < 1e-6 and "Δx" in r.text(ins_modell=w._pt_modell), f"{r.wert:.6f} / {soll:.6f}")
    # Punkt–Fläche
    w.set_measure_mode("punkt_flaeche")
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 50, lo[1] + 15, lo[2]])
    check("Messen Punkt–Fläche: Punkt oben, Unterseite → 10 mm", abs(w.measure_results[-1].wert - 10.0) < 1e-9,
          w.measure_results[-1].text())
    # Winkel Fläche–Fläche: Oberseite gegen Seitenfläche x = max
    w.set_measure_mode("winkel_flaechen")
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    rechtsklick([hi[0], lo[1] + 30, mitte[2]])
    check("Messen Winkel Fläche–Fläche: Oberseite–Stirnfläche 90°", abs(w.measure_results[-1].wert - 90.0) < 1e-9,
          w.measure_results[-1].text())
    # Winkel Kante–Kante: zwei Plattenkanten der Oberseite an einer Ecke
    w.set_measure_mode("winkel_kanten")
    rechtsklick([hi[0], lo[1] + 15, hi[2]])
    rechtsklick([lo[0] + 20, hi[1], hi[2]])
    check("Messen Winkel Kante–Kante: Plattenecke 90°", abs(w.measure_results[-1].wert - 90.0) < 1e-9,
          w.measure_results[-1].text())
    # Radius der Bohrung
    w.set_measure_mode("radius")
    cx = mitte[0] + (30.0 - 0.0)                                        # Bohrung bei x = 30 (Platte mittig)
    rechtsklick([cx + 6.0, mitte[1], mitte[2]])
    r = w.measure_results[-1]
    check("Messen Radius/Durchmesser der Bohrung: R 6, Ø 12 mm", abs(r.daten["radius"] - 6.0) < 1e-9
          and "Durchmesser 12,000" in r.text(), r.text())
    # Radius an einer ebenen Fläche mit Bohrung: Kreiskante der Fläche
    rechtsklick([cx + 6.0, mitte[1] + 1.0, hi[2]])
    check("Messen Radius an der Kreiskante der Bohrung (Klick auf die Oberseite am Rand)",
          abs(w.measure_results[-1].daten["radius"] - 6.0) < 1e-9, w.measure_results[-1].text())
    n_res = len(w.measure_results)
    w.clear_measurements()
    check("Messungen löschen: Liste, Ergebnisse und Maßlinien weg", not w.measure_results and w.measurements_list.count() == 0
          and not w.measurement_actors and n_res >= 6)
    # Hüllquader
    w.bbox_btn.setChecked(True)
    app.processEvents()
    bi = w.bbox_info
    check("Hüllquader (Standard achsparallel): 100 × 60 × 10 mm mit Drahtquader und Maßen im Bild",
          bi is not None and np.allclose(bi["groesse"], [100, 60, 10], atol=1e-9) and len(w.actors.get("bbox", [])) == 2
          and "100,000 × 60,000 × 10,000" in w.statusBar().currentMessage(), "" if bi is None else str(bi["groesse"]))
    w.set_bbox_mode("bauteil")
    check("Hüllquader am Bauteil ausgerichtet: Länge 100, Breite 60, Höhe 10",
          np.allclose(w.bbox_info["groesse"], [100, 60, 10], atol=1e-9) and w.bbox_info["namen"][0] == "Länge")
    w.bbox_btn.setChecked(False)
    check("Hüllquader aus: Akteure entfernt", not w.actors.get("bbox") and w.bbox_info is None)
    check("Hüllquader steht im Messen-Menü (kein eigener Knopf), Art als Untermenü",
          w.bbox_btn in w.measure_menu.actions() and w.bbox_btn.isCheckable() and len(w.bbox_menu.actions()) == 2)

    # ---------------------------------------------------------------------- Fangen (B1): Ecke > Mitte > Kante > Fläche
    from src.fenster.messmarken import welt_zu_anzeige
    w.plotter.render()
    app.processEvents()
    cam = w.plotter.renderer.GetActiveCamera()
    wpp = M.welt_je_pixel(cam.GetPosition(), cam.GetFocalPoint(), mitte, w._ansicht_hoehe(), cam.GetViewAngle(), None)
    w.set_measure_mode("punkt_punkt")
    ecke = np.array([hi[0], hi[1], hi[2]])
    rechtsklick(ecke + [-3 * wpp, -3 * wpp, 0])                          # 3 Pixel neben der Ecke, auf der Oberseite
    it = w._measure_sel[0]
    check("Fangen: Punkt 3 Pixel neben der Ecke rastet an der Ecke ein", it["fang"] == "ecke"
          and np.allclose(it["punkt"], ecke, atol=1e-9), f"{it['fang']} {np.round(it['punkt'], 3)}")
    w._measure_sel = []
    kmitte = np.array([mitte[0], hi[1], hi[2]])
    rechtsklick(kmitte + [0.0, -3 * wpp, 0])
    it = w._measure_sel[0]
    check("Fangen: Punkt neben der Kantenmitte rastet an der Kantenmitte ein", it["fang"] == "kantenmitte"
          and np.allclose(it["punkt"], kmitte, atol=1e-9), f"{it['fang']} {np.round(it['punkt'], 3)}")
    w._measure_sel = []
    kante = np.array([lo[0] + 20.0, hi[1], hi[2]])
    rechtsklick(kante + [0.0, -4 * wpp, 0])
    it = w._measure_sel[0]
    check("Fangen: Punkt neben der Kante rastet auf der Kante ein (genau auf der B-Rep-Kante)", it["fang"] == "kante"
          and abs(it["punkt"][1] - hi[1]) < 1e-9 and abs(it["punkt"][2] - hi[2]) < 1e-9, f"{it['fang']} {np.round(it['punkt'], 3)}")
    w._measure_sel = []
    rechtsklick([lo[0] + 20, lo[1] + 15, hi[2]])
    check("Fangen: weit weg von allem bleibt der Punkt auf der Fläche", w._measure_sel[0]["fang"] == "flaeche"
          and np.allclose(w._measure_sel[0]["punkt"], [lo[0] + 20, lo[1] + 15, hi[2]], atol=1e-9))
    w._measure_sel = []
    winkel0 = cam.GetViewAngle()
    for _ in range(12):                                                   # Fangradius auf 7,5 … 11 mm bringen (Bohrung R 6)
        r_ = M.FANG_RADIUS_PX * M.welt_je_pixel(cam.GetPosition(), cam.GetFocalPoint(), mitte, w._ansicht_hoehe(),
                                                cam.GetViewAngle(), None)
        if 7.5 <= r_ <= 11.0:
            break
        w.plotter.camera.zoom(0.7 if r_ < 7.5 else 1.3)
    w.plotter.render()
    app.processEvents()
    zc = np.array([30.0, 0.0, hi[2]])
    rechtsklick(zc + [-7.0, 0.0, 0.0])
    it = w._measure_sel[0]
    check("Fangen: Punkt neben der Bohrung rastet an der Kreismitte ein", it["fang"] == "kreismitte"
          and np.allclose(it["punkt"], zc, atol=1e-9), f"{it['fang']} {np.round(it['punkt'], 3)}")
    w._measure_sel = []
    cam.SetViewAngle(winkel0)
    w.plotter.render()
    w.clear_measurements()
    w.measure_btn.setChecked(False)
    # Vorschau-Marke: Art des Fangpunkts
    w.set_measure_mode("punkt_punkt")
    px = welt_zu_anzeige(w.plotter.renderer, [ecke])[0][0]
    w._fang_pos = (int(round(px[0])) - 3, int(round(px[1])) - 3)
    w._fang_vorschau_zeigen()
    check("Vorschau-Marke beim Darüberfahren nennt die Art des Fangpunkts (Ecke)",
          getattr(w, "_fang_art", None) == "ecke" and len(w._fang_anzeige.fangmarken) == 1
          and w._fang_anzeige.texte[0][1].GetInput() == "Ecke", str(getattr(w, "_fang_art", None)))
    w.measure_btn.setChecked(False)
    check("Vorschau-Marke weg, wenn Messen aus", not w._fang_anzeige.fangmarken)

    # ------------------------------------------------- Auswahl per Linksklick (B1) mit echten Mauswegen am Interaktionsstil
    iren = w.plotter.iren.interactor
    stil = w.custom_style

    def maus(ereignis, xy, strg=False, wdh=0):
        iren.SetEventInformation(int(round(xy[0])), int(round(xy[1])), int(strg), 0)
        iren.SetRepeatCount(wdh)
        stil.InvokeEvent(ereignis)

    def klick(xy, strg=False, wdh=0):
        maus("LeftButtonPressEvent", xy, strg, wdh)
        maus("LeftButtonReleaseEvent", xy, strg, wdh)
        app.processEvents()
    w.plotter.render()
    p_oben = welt_zu_anzeige(w.plotter.renderer, [[lo[0] + 20, lo[1] + 15, hi[2]]])[0][0]
    p_seite = welt_zu_anzeige(w.plotter.renderer, [[hi[0], mitte[1], mitte[2]]])[0][0]
    klick(p_oben)
    check("Linksklick ohne Ziehen wählt die Fläche unter dem Zeiger", len(w.selected_faces) == 1, f"{len(w.selected_faces)} gewählt")
    klick(p_oben)
    check("Zweiter Klick auf die gewählte Fläche wählt sie ab", len(w.selected_faces) == 0)
    klick(p_oben)
    klick(p_seite, strg=True)
    check("Strg-Klick erweitert die Auswahl", len(w.selected_faces) == 2, f"{len(w.selected_faces)} gewählt")
    klick(p_seite)
    check("Klick auf eine gewählte Fläche (ohne Strg) wählt nur diese ab", len(w.selected_faces) == 1)
    klick(p_oben)                                                          # abwählen, dann Ziehen
    pos0 = np.array(cam.GetPosition())
    maus("LeftButtonPressEvent", p_seite)
    for dx in (10, 25, 40):
        maus("MouseMoveEvent", (p_seite[0] + dx, p_seite[1]))
    maus("LeftButtonReleaseEvent", (p_seite[0] + 40, p_seite[1]))
    app.processEvents()
    check("Ziehen mit der linken Taste dreht die Kamera und ändert die Auswahl nicht",
          np.linalg.norm(np.array(cam.GetPosition()) - pos0) > 1e-6 and len(w.selected_faces) == 0,
          f"Kamera um {np.linalg.norm(np.array(cam.GetPosition()) - pos0):.2f} bewegt, {len(w.selected_faces)} gewählt")
    w.measure_btn.setChecked(True)
    w.set_measure_mode("punkt_punkt")
    w.plotter.render()
    klick(welt_zu_anzeige(w.plotter.renderer, [[lo[0] + 20, lo[1] + 15, hi[2]]])[0][0])
    check("Messmodus hat Vorrang: Linksklick misst statt eine Fläche zu wählen", len(w._measure_sel) == 1
          and len(w.selected_faces) == 0)
    w.measure_btn.setChecked(False)
    w.clear_measurements()
    # Doppelklick: Flächenkette (Quader mit allen Kanten verrundet r 4: Zylinder und Kugelecken an der Oberseite)
    from build123d import fillet
    rb_ = Box(60, 40, 20)
    rb_ = fillet([e for e in rb_.edges() if not e.center().Z < -9], 4)    # alle Kanten außer denen der Unterseite
    step2 = os.path.join(work, "rund.step")
    export_step(Compound([rb_]), step2)
    w2 = MAIN.MainWindow()
    w2.resize(1400, 850)
    w2.show()
    app.processEvents()
    w2.on_import_cad(step2)
    w2.plotter.render_window.SetSize(1000, 700)
    w2.plotter.render()
    app.processEvents()
    from src.geometry import stl_import as SI
    fl2 = list(w2.cad_parts[0]["shape"].faces())
    zyl = [i for i, f in enumerate(fl2) if str(f.geom_type).endswith("CYLINDER") and f.center().Z > 5]
    zyl = sorted(zyl, key=lambda i: -(fl2[i].center().X + fl2[i].center().Y))[:1]    # die der Kamera zugewandte Verrundung
    kette = SI.flaechenkette_shape(w2.cad_parts[0]["shape"].wrapped, zyl[0]) if zyl else []
    iren = w2.plotter.iren.interactor
    stil = w2.custom_style
    pz = welt_zu_anzeige(w2.plotter.renderer, [[fl2[zyl[0]].center().X, fl2[zyl[0]].center().Y, fl2[zyl[0]].center().Z]])[0][0] if zyl else (0, 0)
    klick(pz)
    n1 = len(w2.selected_faces)
    klick(pz, wdh=1)                                                      # zweiter Teil des Doppelklicks (Wiederholzähler 1)
    check("Doppelklick wählt die Flächenkette (Zylinder + Kugelecken der Verrundung)", len(kette) >= 3 and n1 == 1
          and len(w2.selected_faces) == len(kette), f"einzeln {n1}, Kette {len(w2.selected_faces)} / erwartet {len(kette)}")
    w2.close()

    # ------------------------------------------------- Explosion im Setup (B2): verdeckte Fläche nur in der Explosion anklickbar
    unten = Pos(0, 0, 10) * Box(40, 40, 20)
    oben = Pos(0, 0, 30) * Box(30, 30, 20)                            # sitzt auf dem unteren Block, verdeckt dessen Oberseite
    step3 = os.path.join(work, "stapel.step")
    export_step(Compound([unten, oben]), step3)
    w3 = MAIN.MainWindow()
    w3.resize(1400, 850)
    w3.show()
    app.processEvents()
    w3.on_import_cad(step3)
    w3.plotter.render_window.SetSize(1000, 700)
    w3.plotter.camera_position = [(90.0, -120.0, 110.0), (0.0, 0.0, 20.0), (0.0, 0.0, 1.0)]
    w3.plotter.render()
    app.processEvents()
    iren3, stil3 = w3.plotter.iren.interactor, w3.custom_style

    def klick3(xy):
        for ev in ("LeftButtonPressEvent", "LeftButtonReleaseEvent"):
            iren3.SetEventInformation(int(round(xy[0])), int(round(xy[1])), 0, 0)
            iren3.SetRepeatCount(0)
            stil3.InvokeEvent(ev)
        app.processEvents()

    nt = [i for i, pt_ in enumerate(w3.cad_parts)]
    zmitte = [float(np.asarray(pt_["mesh"].center)[2]) for pt_ in w3.cad_parts]
    u_i, o_i = (int(np.argmin(zmitte)), int(np.argmax(zmitte)))        # unterer / oberer Block
    ziel = np.array([5.0, -5.0, 20.0])                                 # unter dem oberen Block: Oberseite des unteren Blocks
    check("Explosion Setup: Baugruppe aus zwei Bauteilen, Knopf frei", len(nt) == 2 and w3.explode_btn.isEnabled())
    p0_ = welt_zu_anzeige(w3.plotter.renderer, [ziel])[0][0]
    klick3(p0_)
    ohne = [(f["part_idx"], tuple(np.round([f["face"].center().X, f["face"].center().Y, f["face"].center().Z], 3)))
            for f in w3.selected_faces]
    check("Ohne Explosion trifft der Klick die verdeckte Oberseite des unteren Blocks nicht",
          not any(pi == u_i and abs(c_[2] - 20.0) < 1e-6 and abs(c_[0]) < 1e-6 for pi, c_ in ohne), str(ohne))
    w3.clear_selection()
    w3.explode_btn.setChecked(True)
    app.processEvents()
    w3.plotter.render()
    off3 = w3._explode_offsets()
    pos_cad = [np.array(a.GetPosition()) for a in w3.actors["cad"]]
    check("Explosion Setup: Bauteile verschoben (±6 mm in z), Voxelanzeige aus, Messen gesperrt",
          abs(off3[u_i][2] + 6.0) < 1e-6 and abs(off3[o_i][2] - 6.0) < 1e-6
          and all(np.allclose(pos_cad[2 * i], off3[i]) and np.allclose(pos_cad[2 * i + 1], off3[i]) for i in range(2))
          and not w3.measure_btn.isEnabled(), f"{[np.round(o_, 2).tolist() for o_ in off3]}")
    p1_ = welt_zu_anzeige(w3.plotter.renderer, [ziel + off3[u_i]])[0][0]      # dieselbe Fläche, verschoben angezeigt
    klick3(p1_)
    mit = [(f["part_idx"], f["face"].center().Z, f["face"].normal_at().Z) for f in w3.selected_faces]
    check("Explosion Setup: Klick auf die verschobene Oberseite trifft genau diese Fläche des unteren Blocks (Original-Lage)",
          len(mit) == 1 and mit[0][0] == u_i and abs(mit[0][1] - 20.0) < 1e-6 and mit[0][2] > 0.99, str(mit))
    w3._hover_pos = tuple(int(round(v_)) for v_ in p1_)
    w3._do_hover()
    ha = getattr(w3, "hover_actor", None)
    check("Explosion Setup: Hover markiert die verschobene Fläche (Originalfläche des unteren Blocks, Markierung verschoben)",
          ha is not None and w3.last_hovered_face is not None and w3.last_hovered_face[0] == u_i
          and abs(ha.GetMapper().GetInput().center[2] - 20.0) < 1e-6 and np.allclose(ha.GetPosition(), off3[u_i]),
          f"{getattr(w3, 'last_hovered_face', None)}")
    sel_pos = np.array(w3.selected_actors[0].GetPosition())
    check("Explosion Setup: Hervorhebung der Fläche wandert mit ihrem Bauteil", np.allclose(sel_pos, off3[u_i]), str(sel_pos))
    w3._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -100.0], "Vektor [0.0, 0.0, -100.0] N")
    bc3 = w3.bcs[-1]
    fe3 = bc3["face_entries"][0]
    check("Explosion Setup: Randbedingung landet auf der richtigen Fläche, Pfeil und Fläche wandern mit",
          fe3["part_idx"] == u_i and abs(fe3["face"].center().Z - 20.0) < 1e-6
          and all(np.allclose(a.GetPosition(), off3[u_i]) for a in w3.actors[bc3["key"]]),
          f"Bauteil {fe3['part_idx']}, Höhe {fe3['face'].center().Z:.3f}")
    # Rechnen und Speichern unabhängig von der Explosion: Modell und Randbedingung bleiben am Original
    check("Explosion Setup: Modell unverändert (Bauteilnetze am Original, Randbedingung mit Originalfläche)",
          abs(float(np.asarray(w3.cad_parts[u_i]["mesh"].center)[2]) - 10.0) < 1e-6
          and abs(float(fe3["mesh"].center[2]) - 20.0) < 1e-6)
    w3.explode_btn.setChecked(False)
    app.processEvents()
    check("Explosion aus: Bauteile, Auswahl und Randbedingung wieder am Platz, Messen frei",
          all(np.allclose(a.GetPosition(), 0) for a in w3.actors["cad"] + w3.actors[bc3["key"]] + w3.selected_actors)
          and w3.measure_btn.isEnabled())
    w3.close()

    # Ausschluss
    w.measure_btn.setChecked(True)
    w.path_btn.setChecked(True)
    check("Pfad und Messen schließen sich aus", not w.measure_btn.isChecked() and w.path_btn.isChecked())
    w.path_btn.setChecked(False)
    w.measure_btn.setChecked(True)
    w.point_inspector_btn.setChecked(True)
    check("Punkt-Inspektor und Messen schließen sich aus", not w.measure_btn.isChecked())
    w.close()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
