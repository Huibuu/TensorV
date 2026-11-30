# testart: cpu
"""Kopplung je Knoten (Kontakt, v3.7.0) – reine CPU-Prüfungen der Zusammenfassung der Integrationspunkte auf die
Knoten der Kontaktebene (src/physics/contact.py, _node_groups). Aufruf:  venv/Scripts/python.exe tests/test_kontakt_knoten.py

Geprüft wird, was die Kopplung je Knoten ausmacht (dokumentation/25_kontakt.md § 13):
  * Gewichte je Punkt summieren sich zu 1 (Fläche bleibt erhalten),
  * Knotenflächen einer gleichmäßig abgetasteten Rechteckfläche: innen h², Rand h²/2, Ecke h²/4 (konsistente
    Knotenkräfte bei gleichmäßigem Druck – K3),
  * je Ort in der Ebene genau EIN Kopplungspunkt, auch wenn die Fläche schräg oder gekrümmt durch die Voxel läuft
    (keine zweite, fast gleiche Zeile für Knoten über und unter der Fläche → keine Überbestimmung),
  * gegenüberliegende Flächen (dünne Wand) und verschiedene Kontaktdefinitionen werden nicht vermischt.
"""
import os
import sys
import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
from src.physics.contact import _node_groups          # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def plane_points(nx, ny, h, z, spacing=0.5):
    """Punkte wie _sample_surface: Rasterzellen der Kante spacing·h auf der Fläche [0, nx·h] × [0, ny·h] in Höhe z."""
    s = spacing * h
    xs = (np.arange(int(round(nx * h / s))) + 0.5) * s
    ys = (np.arange(int(round(ny * h / s))) + 0.5) * s
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    x = np.stack([X.ravel(), Y.ravel(), np.full(X.size, z)], axis=1)
    return x, np.full(len(x), s * s)


h = np.array([0.4, 0.4, 0.4])
origin = np.zeros(3)

# 1) Ebene Rechteckfläche 10 × 6 Voxel, Normale +z
x, a = plane_points(10, 6, h[0], z=2.0)
n = np.tile([0.0, 0.0, 1.0], (len(x), 1))
grp, gw, key = _node_groups(x, n, np.zeros(len(x), np.int64), origin, h)
check("Gewichte je Punkt summieren sich zu 1", np.allclose(gw.sum(axis=1), 1.0), f"max. Abweichung {np.abs(gw.sum(1) - 1).max():.1e}")
A = np.bincount(grp.ravel(), weights=(gw * a[:, None]).ravel(), minlength=len(key))
check("Fläche bleibt erhalten", abs(A.sum() - a.sum()) < 1e-12 * a.sum(), f"{A.sum():.6f} / {a.sum():.6f} mm²")
check("ein Kopplungspunkt je Knoten (11 × 7)", len(key) == 11 * 7, f"{len(key)} Kopplungspunkte")
i1, i2 = key[:, 2], key[:, 3]                       # Achse z: Ebene (x, y) → Gitterindizes (y, x) bzw. (x, y)
edge1 = (i1 == i1.min()) | (i1 == i1.max())
edge2 = (i2 == i2.min()) | (i2 == i2.max())
h2 = h[0] * h[1]
check("Knotenfläche innen = h²", np.allclose(A[~edge1 & ~edge2], h2), f"{A[~edge1 & ~edge2].min():.5f}…{A[~edge1 & ~edge2].max():.5f} (h² = {h2:.5f})")
check("Knotenfläche Rand = h²/2", np.allclose(A[edge1 ^ edge2], h2 / 2), f"{A[edge1 ^ edge2].min():.5f}…{A[edge1 ^ edge2].max():.5f}")
check("Knotenfläche Ecke = h²/4", np.allclose(A[edge1 & edge2], h2 / 4), f"{A[edge1 & edge2].min():.5f}…{A[edge1 & edge2].max():.5f}")

# 2) Gekrümmte Fläche (Zylinder R = 20 mm um die y-Achse, Kontaktzone |x| < 6 mm), schneidet viele Voxelschichten:
#    je (x, y)-Knoten genau ein Kopplungspunkt
R = 20.0
xs = (np.arange(60) + 0.5) * 0.2 - 6.0
ys = (np.arange(20) + 0.5) * 0.2
X, Y = np.meshgrid(xs, ys, indexing="ij")
Z = R - np.sqrt(R ** 2 - X ** 2)
xc = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
nc = np.stack([-X.ravel() / R, np.zeros(X.size), (R - Z.ravel()) / R], axis=1)
grp, gw, key = _node_groups(xc, nc, np.zeros(len(xc), np.int64), origin, h)
k2 = key[:, 2:]
check("gekrümmte Fläche: keine zwei Kopplungspunkte am selben Ort", len(np.unique(k2, axis=0)) == len(k2),
      f"{len(k2)} Kopplungspunkte, {len(np.unique(k2, axis=0))} Orte, z-Schichten der Punkte {int(np.ptp(np.floor(Z / h[2]))) + 1}")

# 3) Dünne Wand: Ober- und Unterseite (Normale ±z) am selben Ort bleiben getrennt; zwei Kontaktdefinitionen ebenso
x1, a1 = plane_points(4, 4, h[0], z=1.0)
xw = np.vstack([x1, x1 - [0, 0, 0.2]])
nw = np.vstack([np.tile([0, 0, 1.0], (len(x1), 1)), np.tile([0, 0, -1.0], (len(x1), 1))])
grp, gw, key = _node_groups(xw, nw, np.zeros(len(xw), np.int64), origin, h)
check("dünne Wand: Ober- und Unterseite getrennt", len(key) == 2 * 25 and not np.intersect1d(grp[:len(x1)], grp[len(x1):]).size,
      f"{len(key)} Kopplungspunkte")
grp, gw, key = _node_groups(np.vstack([x1, x1]), np.tile([0, 0, 1.0], (2 * len(x1), 1)),
                            np.r_[np.zeros(len(x1), np.int64), np.ones(len(x1), np.int64)], origin, h)
check("zwei Kontaktdefinitionen getrennt", len(key) == 2 * 25, f"{len(key)} Kopplungspunkte")

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
