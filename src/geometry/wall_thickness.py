"""Wandstärke in Voxeln: Hinweis, wenn dünne Wände zu wenige Voxel über die Dicke haben (Genauigkeit, siehe
dokumentation/28_genauigkeit_ausbau.md)."""
import numpy as np

# Unter dieser Voxelzahl über die Wandstärke sind einzelne Oberflächenspannungen nicht mehr auf ±5 % genau
# (ab v4.2.8; vorher 3). Element mit inkompatiblen Moden: Durchbiegung schon ab 2 Voxeln gut, Mittelwerte über eine
# Wand ab 3 Voxeln ±1 %; Einzelpunkte am Umfang (Validierung H5, Doku 33 Paket G2): 3 Voxel +7,1 %, 3,6 Voxel −7,1 %,
# 4 Voxel −7,3 %, 5 Voxel −4,5 %.
MIN_VOXELS = 5.0
# Gemeldet ab diesem Anteil des Materials in dünnen Wänden. Volumenanteil statt Anteil der Mittelflächenpunkte (ab
# v4.2.8): an der Treppe schräger Flächen sind viele einzelne Ecken lokale Maxima des Abstands (Schein-Mittelfläche
# mit 1–2 Voxeln) – der schräge Würfel H8 hatte so „90 % der Wandbereiche dünn“ bei 40 Voxeln Kante.
MIN_SHARE = 0.05


def wall_thickness_voxels(ijk, fill=None):
    """
    Wandstärke je Wandbereich in Voxeln. ijk: (n, 3) Gitterindizes der Voxel, fill: Füllanteil je Voxel (Randvoxel
    < 1, zählen ab 0,5 als Material). Abstandstransformation des Belegungsfelds; auf der Mittelfläche einer Wand
    (lokale Maxima des Abstands) ist die Wandstärke 2·d − 1 Voxel (ungerade Voxelzahl) bzw. 2·d (gerade) – als
    Schätzung 2·d − 0,5 (± 0,5 Voxel).
    Rückgabe: (Wandstärken auf der Mittelfläche, zugehörige Gitterindizes).
    """
    from scipy import ndimage
    ijk = np.asarray(ijk, dtype=np.int64)
    if fill is not None:
        ijk = ijk[np.asarray(fill) >= 0.5]
    if len(ijk) == 0:
        return np.zeros(0), np.zeros((0, 3), dtype=np.int64)
    lo = ijk.min(axis=0) - 1
    dims = ijk.max(axis=0) - lo + 2
    try:
        from src.geometry import abstand_gpu
    except ImportError:
        from geometry import abstand_gpu
    r = abstand_gpu.mittelflaeche_gpu(ijk - lo, dims)          # Abstand + Mittelfläche auf der GPU (exakt, ab v4.2.29)
    if r is not None:
        d_r, lin = r
        return 2.0 * d_r - 0.5, np.stack(np.unravel_index(lin, tuple(dims)), axis=1) + lo
    occ = np.zeros(tuple(dims), dtype=bool)
    occ[tuple((ijk - lo).T)] = True
    d = ndimage.distance_transform_edt(occ).astype(np.float32)
    ridge = occ & (d >= ndimage.maximum_filter(d, size=3))
    t = 2.0 * d[ridge] - 0.5
    return t, np.argwhere(ridge) + lo


def thin_wall_hint(ijk, fill=None, pitch=None, min_voxels=MIN_VOXELS):
    """
    Text für die Statuszeile oder None. Bewertet den Volumenanteil des Materials in Wänden unter min_voxels: jeder
    Punkt der Mittelfläche steht für eine Säule von t Voxeln quer durch die Wand (Summe t / Voxelzahl, höchstens 1).
    """
    t, _ = wall_thickness_voxels(ijk, fill)
    if len(t) == 0:
        return None
    n_mat = int((np.asarray(fill) >= 0.5).sum()) if fill is not None else len(ijk)
    thin = t < min_voxels
    share = min(1.0, float(t[thin].sum()) / max(n_mat, 1))
    if share < MIN_SHARE:
        return None
    t_med = float(np.median(t[thin]))
    t_typ = max(t_med - 0.5, 1.0)          # Schätzer 2·d − 0,5 ± 0,5: Untergrenze für die empfohlene Kantenlänge
    txt = (f"Hinweis: {100 * share:.0f} % des Materials liegt in Wänden mit weniger als {min_voxels:g} Voxeln über "
           f"die Wandstärke (typisch {t_typ:.0f}–{t_med + 0.5:.0f}) – einzelne Oberflächenspannungen dort bis etwa ±7 % "
           "ungenau, Mittelwerte über die Wand ±1 % (Validierung H5)")
    if pitch:
        txt += f"; für {min_voxels:g} Voxel Kantenlänge ≤ {pitch * t_typ / min_voxels:.3g} mm wählen"
    return txt + "."
