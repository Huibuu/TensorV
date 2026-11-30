"""Schnittfläche mit den echten Werten im Inneren für jedes Bild der Wiedergabe (SI1, Doku 13 „Schnitt, Skala und Auswahl
beim Abspielen“): Endbild, Stellungen, Zwischenbilder, Animation und GIF.

Schnittlage wie im Endbild (`auswertung._apply_section_view`): die Ebene bleibt im Raum, geschnitten wird das VERFORMTE
Bauteil (Punkte = unverformte Lage + Überhöhung · Verschiebung des Bildes). Die Farben kommen aus dem Volumenfeld des Bildes
(Rapid: Knoten des Voxelnetzes, Exact: Knoten des Tet10-Netzes), nicht aus der Außenhaut.

Dieses Modul kennt kein Qt und keine Anzeige; es arbeitet auf einem „Gerüst“: dem Volumennetz in unverformter Lage ohne
Felder (Zellen geteilt mit dem Ergebnis, keine Kopie der Felder)."""
import numpy as np
import pyvista as pv

from src.postprocessing.section_cap import _safe_origin


def geruest(volumen, verschiebung, faktor):
    """Volumennetz in unverformter Lage ohne Felder. `volumen`: angezeigtes (verformtes) Volumennetz, `verschiebung`: (n, 3)
    seine Verschiebung, `faktor`: Überhöhung, mit der es verformt ist."""
    g = pv.UnstructuredGrid()
    g.ShallowCopy(volumen)
    g.point_data.clear()
    g.cell_data.clear()
    basis = np.asarray(volumen.points, dtype=np.float64) - float(faktor) * np.asarray(verschiebung, dtype=np.float64)
    g.SetPoints(pv.vtk_points(basis, deep=True))
    return g


def _verformt(ger, u, faktor, felder):
    g = pv.UnstructuredGrid()
    g.ShallowCopy(ger)
    g.SetPoints(pv.vtk_points(np.asarray(ger.points, dtype=np.float64) + float(faktor) * np.nan_to_num(
        np.asarray(u, dtype=np.float64)), deep=True))
    for name, w in felder.items():
        g.point_data[name] = np.asarray(w)
    return g


def ist_voxelnetz(ger):
    """True, wenn das Gerüst aus Voxeln/Hexaedern besteht (Rapid), False bei Tetraedern (Exact)."""
    try:
        t = np.unique(np.asarray(ger.celltypes))
    except Exception:                                                # noqa: BLE001 – unbekanntes Netz: wie bisher
        return False
    return bool(len(t)) and bool(np.isin(t, (11, 12)).all())         # VTK_VOXEL, VTK_HEXAHEDRON


def _als_hexaeder(g):
    """Verformtes Voxelnetz für die Punktabfrage: VTK_VOXEL setzt achsparallele Würfel voraus – verformt liefert die Abfrage
    damit falsche Werte (P18 Stellung 34: Spitze 1,37 statt 6,21 MPa). Darum als VTK_HEXAHEDRON (Knotenfolge 0,1,3,2,4,5,7,6)."""
    t = np.asarray(g.celltypes)
    if not (t == 11).any():
        return g
    if not (t == 11).all():
        return None
    z = np.asarray(g.cell_connectivity).reshape(-1, 8)[:, [0, 1, 3, 2, 4, 5, 7, 6]]
    zellen = np.hstack([np.full((len(z), 1), 8, dtype=np.int64), z.astype(np.int64)]).ravel()
    h = pv.UnstructuredGrid(zellen, np.full(len(z), 12, dtype=np.uint8), np.asarray(g.points))
    for name in g.point_data.keys():
        h.point_data[name] = g.point_data[name]
    return h


def glatte_schnittflaeche(roh, kontur, normal, origin, pitch=None, volumen=None):
    """DA1 (N119): Schnittfläche mit dem Rand der GLATTEN angezeigten Fläche `kontur` (verformt wie das Bild) statt der
    Voxeltreppe. Punkte: die Punkte des Voxelschnitts `roh` innerhalb der glatten Kontur (ihre Werte unverändert – Messwerte
    und Spitzen bleiben) plus die Punkte der glatten Kontur; dazwischen neu trianguliert (Delaunay mit der Kontur als
    Zwangskanten, Dreiecke außerhalb der Kontur entfernt). Werte der Konturpunkte trilinear aus `volumen` (verformtes Voxelnetz
    als Hexaeder), außerhalb der Voxel vom nächsten Punkt des Voxelschnitts. None, wenn die Kontur nicht auswertbar ist (dann
    bleibt der Voxelschnitt).
    Verworfen (Doku 33 „## DA1“): Kontur-Füllung auf halbe Voxelgröße unterteilt und Werte interpoliert – Innenwert bis 1,8 %,
    Spitze im Längsschnitt −2,4 % daneben, weil die neuen Punkte die Wertpunkte des Voxelschnitts nicht treffen."""
    import vtk
    from scipy.spatial import cKDTree
    from src.postprocessing.section_cap import _je_teil, section_loops, section_cap_flaeche
    try:
        cap = section_cap_flaeche(kontur, normal, origin)
        loops = [l for s_ in _je_teil(kontur) for l in section_loops(s_, normal, origin)]
    except Exception:                                                # noqa: BLE001 – Kontur nicht auswertbar
        return None
    if cap is None or not cap.n_cells or not loops:
        return None
    n = np.asarray(normal, dtype=np.float64)
    n = n / max(float(np.linalg.norm(n)), 1e-300)
    R = np.asarray(roh.points, dtype=np.float64)
    h = float(pitch) if pitch else float(np.sqrt(max(roh.area, 1e-30) / max(roh.n_cells, 1)))
    # Punkte des Voxelschnitts innerhalb der glatten Kontur, nicht zu nah am Rand (sonst Splitterdreiecke)
    innen = np.asarray(pv.PolyData(R).sample(cap, tolerance=1e-3 * h).point_data["vtkValidPointMask"]).astype(bool)
    K = np.vstack(loops)
    d_rand, _ = cKDTree(K).query(R)
    behalten = np.where(innen & (d_rand > 0.15 * h))[0]
    P = np.vstack([R[behalten], K])
    linien, off = [], len(behalten)
    for l in loops:
        k = len(l)
        linien.append(np.r_[k + 1, np.arange(off, off + k), off])
        off += k
    eingabe = pv.PolyData(P)
    quelle = pv.PolyData(P, lines=np.concatenate(linien))
    dl = vtk.vtkDelaunay2D()
    dl.SetInputData(eingabe)
    dl.SetSourceData(quelle)
    dl.SetProjectionPlaneMode(2)                                     # VTK_BEST_FITTING_PLANE
    dl.SetTolerance(1e-9)
    dl.Update()
    tri = pv.wrap(dl.GetOutput())
    if not tri.n_cells:
        return None
    # Dreiecke außerhalb der Kontur (konkave Stellen, Löcher) entfernen
    mitte = np.asarray(tri.cell_centers().points)
    drin = np.asarray(pv.PolyData(mitte).sample(cap, tolerance=1e-3 * h).point_data["vtkValidPointMask"]).astype(bool)
    tri = tri.extract_cells(np.nonzero(drin)[0]).extract_surface()
    if not tri.n_cells:
        return None
    X = np.asarray(tri.points, dtype=np.float64)
    namen = [k for k in roh.point_data.keys() if not k.startswith("vtk")]
    felder = {nm: np.full((len(X),) + np.asarray(roh.point_data[nm]).shape[1:], np.nan) for nm in namen}
    # Punkte des Voxelschnitts: Werte unverändert übernehmen
    d0, i0 = cKDTree(R).query(X)
    gleich = d0 <= 1e-9 * max(h, 1e-12) + 1e-12
    for nm in namen:
        felder[nm][gleich] = np.asarray(roh.point_data[nm], dtype=np.float64)[i0[gleich]]
    rest = np.where(~gleich)[0]
    if len(rest):
        if volumen is not None:
            q = pv.PolyData(X[rest]).sample(volumen)
            ok = np.asarray(q.point_data["vtkValidPointMask"]).astype(bool)
            for nm in namen:
                felder[nm][rest[ok]] = np.asarray(q.point_data[nm], dtype=np.float64)[ok]
        offen = np.where(~np.isfinite(felder[namen[0]].reshape(len(X), -1)).all(axis=1))[0] if namen else []
        if len(offen):                                              # außerhalb der Voxel: nächster Punkt des Voxelschnitts
            for nm in namen:
                felder[nm][offen] = np.asarray(roh.point_data[nm], dtype=np.float64)[i0[offen]]
    out = pv.PolyData(X, faces=tri.faces)
    for nm, w in felder.items():
        out.point_data[nm] = np.asarray(w, dtype=np.asarray(roh.point_data[nm]).dtype)
    return out


def schnitt(ger, u, faktor, felder, normal, origin, versatz=0.0, kontur=None, pitch=None):
    """Schnittfläche (PolyData) des mit `u` verformten Gerüsts an der Ebene (normal, origin) im Raum; Felder `felder`
    (Name → Knotenwerte) und „Verschiebung“ an den Schnittpunkten. `versatz`: Schnittfläche um diesen Betrag zum Betrachter
    (gegen die Normale) schieben, wie im Endbild (Flimmern auf Voxelflächen). `kontur` (DA1, N119): angezeigte glatte Fläche
    des Bildes – beim Voxelnetz folgt der Rand ihr statt der Voxeltreppe (`glatte_schnittflaeche`). Leeres PolyData, wenn
    die Ebene das Bauteil nicht trifft."""
    alle = dict(felder)
    alle["Verschiebung"] = np.asarray(u, dtype=np.float32)
    g = _verformt(ger, u, faktor, alle)
    n = np.asarray(normal, dtype=np.float64)
    n = n / max(float(np.linalg.norm(n)), 1e-300)
    o, _ = _safe_origin(g.points, n, np.asarray(origin, dtype=np.float64))
    s = g.slice(normal=n, origin=o)
    if s.n_points and kontur is not None and ist_voxelnetz(ger):
        glatt = glatte_schnittflaeche(s, kontur, n, o, pitch, volumen=_als_hexaeder(g))
        if glatt is not None:
            s = glatt
    if s.n_points and versatz:
        s.points = np.asarray(s.points) - n * float(versatz)
    return s


def sonde(ger, punkte, felder):
    """Werte der Knotenfelder `felder` (Name → Werte an den Knoten des Gerüsts) an den Punkten `punkte` (unverformte Lage),
    mit den Formfunktionen der Zellen (vtkProbeFilter; Tet10 quadratisch, Voxel trilinear). Außerhalb des Netzes NaN."""
    P = np.atleast_2d(np.asarray(punkte, dtype=np.float64))
    g = pv.UnstructuredGrid()
    g.ShallowCopy(ger)
    for name, w in felder.items():
        g.point_data[name] = np.asarray(w)
    out = pv.PolyData(P).sample(g)
    ok = np.asarray(out.point_data["vtkValidPointMask"]).astype(bool)
    res = {}
    for name in felder:
        w = np.asarray(out.point_data[name], dtype=np.float64)
        w = w.copy()
        w[~ok] = np.nan
        res[name] = w
    return res


def materialpunkt(ger, u, faktor, x, schritte=8):
    """Unverformte Lage x0 des angezeigten Punkts x (verformt mit `faktor` · u): Festpunkt x0 = x − faktor · u(x0), wie
    `section_cap.build_section_cap_deformed`. Rückgabe x0 (3,) oder None, wenn x nicht im Bauteil liegt."""
    x = np.asarray(x, dtype=np.float64).reshape(3)
    x0 = x.copy()
    for _ in range(max(1, schritte)):
        uu = sonde(ger, x0, {"u": np.asarray(u, dtype=np.float64)})["u"].reshape(-1, 3)[0]
        if not np.all(np.isfinite(uu)):
            return None
        x1 = x - float(faktor) * uu
        if float(np.linalg.norm(x1 - x0)) < 1e-9 * max(1.0, float(np.linalg.norm(x))):
            x0 = x1
            break
        x0 = x1
    return x0
