"""
Hauptspannungs-Kreuze auf der Ergebnisfläche (ab v3.13.2, Roadmap I3.9, dokumentation/13_ergebnisanzeige.md).

An gleichmäßig verteilten Punkten der angezeigten Fläche je zwei Striche entlang der Hauptspannungsrichtungen in der
Fläche (die dritte Hauptrichtung steht an einer freien Oberfläche senkrecht und ist dort ~0): rot = Zug, blau = Druck,
Länge ∝ Betrag (größter Betrag = 0,9 Punktabstände). Zeigt den Lastfluss (Zug-/Druckpfade), z. B. in Fachwerken,
an Kerben oder Bohrungen.
"""
import numpy as np

try:
    from src.postprocessing.result_snapshot import STRESS_TENSOR
except ImportError:
    from postprocessing.result_snapshot import STRESS_TENSOR
MAX_CROSSES = 1500
MIN_FRACTION = 0.03       # kürzere Striche (|σ| < 3 % des Größten) weglassen
COLOR_TENSION = (214, 39, 40)
COLOR_COMPRESSION = (31, 119, 180)


def sample_points(points, n_max=MAX_CROSSES):
    """Gleichmäßig verteilte Auswahl (je Würfel eines groben Rasters ein Punkt). Rückgabe: (Indizes, Abstand)."""
    P = np.asarray(points, dtype=np.float64)
    if len(P) == 0:
        return np.zeros(0, dtype=np.int64), 1.0
    lo = P.min(axis=0)
    diag = float(np.linalg.norm(np.ptp(P, axis=0))) or 1.0
    spacing = diag / 30.0
    for _ in range(12):
        key = np.floor((P - lo) / spacing).astype(np.int64)
        # je Rasterwürfel der Punkt nächst der Würfelmitte (ruhigeres Bild als der erste Punkt)
        d = np.linalg.norm(P - (lo + (key + 0.5) * spacing), axis=1)
        _, inv = np.unique(key, axis=0, return_inverse=True)
        inv = inv.ravel()
        order = np.lexsort((d, inv))
        first = np.ones(len(order), dtype=bool)
        first[1:] = inv[order][1:] != inv[order][:-1]
        idx = order[first]
        if len(idx) <= n_max:
            return np.sort(idx), spacing
        spacing *= 1.25
    return np.sort(idx[:n_max]), spacing


def principal_crosses(mesh, n_max=MAX_CROSSES, length=None, R=None):
    """Striche der Hauptspannungen in der Fläche als PolyData (Linien, Zellfeld 'rgb'), oder None ohne
    Spannungstensor. Positionen = angezeigte (ggf. verformte) Punkte der Fläche.

    R (F21, Gitterausrichtung): Die Komponenten des Spannungstensors stehen im Modellsystem, Punkte und Normalen im
    Rahmen. Die Hauptrichtungen werden im Modellsystem bestimmt und für die Striche mit R in den Rahmen gedreht."""
    import pyvista as pv
    pd = mesh.point_data
    if mesh.n_points == 0 or any(n not in pd for n in STRESS_TENSOR):
        return None
    idx, spacing = sample_points(mesh.points, n_max)
    s = np.stack([np.asarray(pd[n], dtype=np.float64)[idx] for n in STRESS_TENSOR], axis=1)
    ok = np.all(np.isfinite(s), axis=1)
    idx, s = idx[ok], s[ok]
    if len(idx) == 0:
        return None
    T = np.empty((len(idx), 3, 3))
    T[:, 0, 0], T[:, 1, 1], T[:, 2, 2] = s[:, 0], s[:, 1], s[:, 2]
    T[:, 0, 1] = T[:, 1, 0] = s[:, 3]
    T[:, 1, 2] = T[:, 2, 1] = s[:, 4]
    T[:, 0, 2] = T[:, 2, 0] = s[:, 5]
    val, vec = np.linalg.eigh(T)                                  # (n, 3), Spalten = Richtungen
    if "Normals" not in pd:
        mesh = mesh.compute_normals(cell_normals=False, point_normals=True, split_vertices=False,
                                    auto_orient_normals=False)
    nrm = np.asarray(mesh.point_data["Normals"], dtype=np.float64)[idx]
    Rm = None if R is None or np.allclose(R, np.eye(3), atol=1e-14) else np.asarray(R, dtype=np.float64)
    if Rm is not None:
        nrm = nrm @ Rm                                                # Rᵀ·n (Zeilenvektoren): Normale im Modellsystem
    # die Hauptrichtung, die am meisten entlang der Flächennormale liegt, weglassen (an der freien Fläche ~0)
    align = np.abs(np.einsum("nk,nkj->nj", nrm, vec))
    drop = np.argmax(align, axis=1)
    keep = np.ones((len(idx), 3), dtype=bool)
    keep[np.arange(len(idx)), drop] = False
    ref = float(np.max(np.abs(val[keep]))) if keep.any() else 0.0
    if ref <= 0:
        return None
    L = float(length if length is not None else 0.9 * spacing)
    P = np.asarray(mesh.points, dtype=np.float64)[idx]
    starts, ends, cols = [], [], []
    for j in range(3):
        sel = keep[:, j] & (np.abs(val[:, j]) >= MIN_FRACTION * ref)
        if not sel.any():
            continue
        d_ = vec[sel, :, j]
        if Rm is not None:
            d_ = d_ @ Rm.T                                            # R·d: Richtung im Rahmen
        half = (0.5 * L * np.abs(val[sel, j]) / ref)[:, None] * d_
        starts.append(P[sel] - half)
        ends.append(P[sel] + half)
        cols.append(np.where((val[sel, j] >= 0)[:, None], COLOR_TENSION, COLOR_COMPRESSION))
    if not starts:
        return None
    a, b = np.concatenate(starts), np.concatenate(ends)
    m = len(a)
    pts = np.empty((2 * m, 3))
    pts[0::2], pts[1::2] = a, b
    lines = np.c_[np.full(m, 2), np.arange(0, 2 * m, 2), np.arange(1, 2 * m, 2)].ravel()
    out = pv.PolyData(pts, lines=lines)
    out.cell_data["rgb"] = np.concatenate(cols).astype(np.uint8)
    out.cell_data["Hauptspannung (MPa)"] = np.concatenate(
        [val[keep[:, j] & (np.abs(val[:, j]) >= MIN_FRACTION * ref), j] for j in range(3)])
    return out
