"""
Schnittansicht der Ergebnisfläche – glatt an der CAD-Kontur statt Voxeltreppe.

Der Schnitt wird in der UNVERFORMTEN Lage definiert (wie in FE-Postprozessoren üblich) und danach mit der
(skalierten) Verschiebung verformt. Dadurch passen Außenfläche und Schnittfläche auch bei starker
Überhöhung exakt zusammen.

  * Kontur: Schnitt der rohen, geschlossenen CAD-Triangulierung (die feine Anzeigefläche hat hängende Knoten
    aus der Unterteilung und liefert zerrissene Konturen). Löcher über die Verschachtelungstiefe
    (gerade = Material, ungerade = Loch), gefüllt mit vtkContourTriangulator.
  * Schnittfläche: auf ~Voxelgröße unterteilt, Felder mit den FE-Ansatzfunktionen des Voxelnetzes
    interpoliert (identisch zur Außenfläche), danach verformt.
  * Außenfläche: über den vorzeichenbehafteten Abstand der UNVERFORMTEN Punkte geschnitten.
Behalten wird – wie beim GPU-Clipping der übrigen Actors – die Seite, in die die Normale zeigt.
"""
import numpy as np
import pyvista as pv
import vtk


def plane_basis(normal):
    n = np.asarray(normal, dtype=np.float64)
    n = n / np.linalg.norm(n)
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(n, a)
    u /= np.linalg.norm(u)
    return n, u, np.cross(n, u)


def _safe_origin(points, n, o):
    """Punkte exakt in der Ebene (Symmetrieebenen, Netzpunkte) lassen den Schnitt entarten -> minimal verschieben."""
    P = np.asarray(points, dtype=np.float64)
    diag = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0
    eps = 1e-7 * diag
    if np.any(np.abs((P - o) @ n) < eps):
        o = o + n * (3.7 * eps)
    return o, diag


def _je_teil(surface):
    """GW2: Flächen je Bauteil (Zelldaten „_teil“ aus field_mapping.build_result_surface), sonst [surface]."""
    try:
        t = np.asarray(surface.cell_data["_teil"])
    except (KeyError, AttributeError):
        return [surface]
    teile = np.unique(t)
    if len(teile) <= 1:
        return [surface]
    return [surface.extract_cells(np.nonzero(t == k)[0]).extract_surface() for k in teile]


def section_cap_flaeche(surface, normal, origin):
    """Gefüllte Schnittfläche einer (Baugruppen-)Hülle: Konturen und Füllung je Bauteil, dann zusammengefügt (GW2) –
    sich berührende Bauteile stören sich so nicht. Rückgabe PolyData oder None."""
    caps = []
    for s in _je_teil(surface):
        loops = section_loops(s, normal, origin)
        c = triangulate_loops(loops, normal) if loops else None
        if c is not None:
            caps.append(c)
    if not caps:
        return None
    return caps[0] if len(caps) == 1 else caps[0].merge(caps[1:], merge_points=False)


def section_loops(surface, normal, origin):
    """Geschlossene Schnittkonturen (Liste von (k,3)-Arrays) einer geschlossenen Fläche (ein Bauteil; für Baugruppen
    section_cap_flaeche)."""
    n, _, _ = plane_basis(normal)
    o, diag = _safe_origin(surface.points, n, np.asarray(origin, dtype=np.float64))
    pl = vtk.vtkPlane()
    pl.SetNormal(*n)
    pl.SetOrigin(*o)
    cut = vtk.vtkCutter()
    cut.SetInputData(surface)
    cut.SetCutFunction(pl)
    clean = vtk.vtkCleanPolyData()
    clean.SetInputConnection(cut.GetOutputPort())
    clean.SetToleranceIsAbsolute(True)
    clean.SetAbsoluteTolerance(1e-6 * diag)
    strip = vtk.vtkStripper()
    strip.SetInputConnection(clean.GetOutputPort())
    strip.JoinContiguousSegmentsOn()
    strip.Update()
    out = strip.GetOutput()
    if out.GetNumberOfPoints() == 0:
        return []
    P = np.asarray(pv.wrap(out).points, dtype=np.float64)
    loops, ids = [], vtk.vtkIdList()
    lines = out.GetLines()
    lines.InitTraversal()
    while lines.GetNextCell(ids):
        c = [ids.GetId(i) for i in range(ids.GetNumberOfIds())]
        if len(c) >= 4 and (c[0] == c[-1] or np.linalg.norm(P[c[0]] - P[c[-1]]) < 1e-5 * diag):
            loops.append(P[c[:-1]] if c[0] == c[-1] else P[c])
    return loops


def _signed_area(q):
    return 0.5 * np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1])


def _point_in_poly(pt, q):
    x, y = pt
    xs, ys = q[:, 0], q[:, 1]
    xn, yn = np.roll(xs, -1), np.roll(ys, -1)
    dy = np.where(yn - ys == 0, 1e-300, yn - ys)
    c = ((ys > y) != (yn > y)) & (x < (xn - xs) * (y - ys) / dy + xs)
    return np.count_nonzero(c) % 2 == 1


def triangulate_loops(loops, normal):
    """Konturen -> gefüllte ebene Fläche; Löcher über die Verschachtelungstiefe."""
    n, u, v = plane_basis(normal)
    uv = [np.c_[l @ u, l @ v] for l in loops]
    pts, cells, off = [], [], 0
    for i, (l, q) in enumerate(zip(loops, uv)):
        probe = 0.5 * (q[0] + q[1])          # Kantenmitte: robuster als ein Eckpunkt
        depth = sum(_point_in_poly(probe, uv[j]) for j in range(len(uv)) if j != i)
        if (depth % 2 == 0) != (_signed_area(q) > 0):
            l = l[::-1]
        k = len(l)
        pts.append(l)
        cells.append(np.r_[k + 1, np.arange(off, off + k), off])
        off += k
    if not pts:
        return None
    tri = vtk.vtkContourTriangulator()
    tri.SetInputData(pv.PolyData(np.vstack(pts), lines=np.concatenate(cells)))
    tri.Update()
    out = pv.wrap(tri.GetOutput())
    return out if out.n_cells else None


def build_section_cap(cad_surface, normal, origin, pitch, mapper=None, voxel_mesh=None, scale=0.0,
                      field_names=None, max_triangles=250_000, part_meshes=None):
    """
    cad_surface: geschlossene, UNVERFORMTE CAD-Triangulierung. Rückgabe: verformte Schnittfläche mit den Feldern
    aus voxel_mesh.point_data (bzw. field_names) oder None, falls die Ebene das Bauteil nicht schneidet.
    part_meshes: Bauteilnetze einer Baugruppe – jeder Schnittpunkt wird mit den Ansatzfunktionen SEINES Bauteils
    interpoliert (Bauteil über den Innen/Außen-Test).
    """
    try:
        from src.physics.field_mapping import subdivide_long_triangles
    except ImportError:
        from physics.field_mapping import subdivide_long_triangles
    cap = section_cap_flaeche(cad_surface, normal, origin)
    if cap is None:
        return None
    cap = subdivide_long_triangles(cap, float(pitch), max_triangles=max_triangles)
    if mapper is None or voxel_mesh is None:
        return cap
    X = np.asarray(cap.points, dtype=np.float64)
    names = list(field_names or voxel_mesh.point_data.keys())
    if "Verschiebung" in voxel_mesh.point_data and "Verschiebung" not in names:
        names.append("Verschiebung")
    part = None
    if part_meshes is not None and len(part_meshes) > 1 and getattr(mapper, "n_parts", 1) > 1:
        try:
            from src.physics.solver import points_inside_cad
        except ImportError:
            from physics.solver import points_inside_cad
        part = np.full(len(X), -1, dtype=np.int64)
        for p_i, pm in enumerate(part_meshes):
            free = part < 0
            if free.any():
                ins = points_inside_cad(pm, X[free])
                idx = np.where(free)[0][ins]
                part[idx] = p_i
        part[part < 0] = 0
        cap.point_data["_part"] = part.astype(np.float64)
    vals = mapper.interpolate(X, {nm: np.asarray(voxel_mesh.point_data[nm]) for nm in names}, part=part)
    for nm in names:
        cap.point_data[nm] = vals[nm]
    if scale and "Verschiebung" in cap.point_data:
        cap.points = X + scale * np.nan_to_num(np.asarray(cap.point_data["Verschiebung"]))
    return cap


def clip_by_undeformed(surf, base_points, normal, origin, field_names=None):
    """
    Angezeigte (verformte) Fläche an der Ebene schneiden – entschieden über die UNVERFORMTE Lage der Punkte.
    Nur die Dreiecke an der Ebene werden exakt geschnitten (vtkClipPolyData), alle übrigen per Maske
    übernommen bzw. verworfen (Millionen Dreiecke in Bruchteilen einer Sekunde).
    field_names: zu übernehmende Punktfelder (Standard: alle).
    """
    n, _, _ = plane_basis(normal)
    base = np.asarray(base_points, dtype=np.float64)
    o, _ = _safe_origin(base, n, np.asarray(origin, dtype=np.float64))
    d = (base - o) @ n
    tri = surf.faces.reshape(-1, 4)[:, 1:]
    pos = d[tri] >= 0.0
    keep = pos.all(axis=1)
    band = pos.any(axis=1) & ~keep
    names = [nm for nm in (field_names or surf.point_data.keys()) if nm in surf.point_data]
    P = np.asarray(surf.points)

    # Randstreifen kompakt herauslösen und exakt schneiden
    bt = tri[band]
    vids, inv = np.unique(bt.ravel(), return_inverse=True)
    bpd = pv.PolyData(P[vids], np.hstack([np.full((len(bt), 1), 3), inv.reshape(-1, 3)]).ravel())
    for nm in names:
        bpd.point_data[nm] = np.asarray(surf.point_data[nm])[vids]
    bpd.point_data["_d"] = d[vids]
    bpd.set_active_scalars("_d")
    clip = vtk.vtkClipPolyData()
    clip.SetInputData(bpd)
    clip.SetValue(0.0)            # behält _d >= 0 (Seite der Normalen), wie das GPU-Clipping
    clip.Update()
    bc = pv.wrap(clip.GetOutput())
    if bc.n_cells and not bc.is_all_triangles:
        bc = bc.triangulate()

    # Zusammensetzen: alle Originalpunkte + neue Schnittpunkte (Punktindizes der Originalfläche bleiben gültig)
    kt = tri[keep]
    nb = bc.n_points
    out_pts = np.vstack([P, np.asarray(bc.points)]) if nb else P.copy()
    faces = [kt]
    if bc.n_cells:
        faces.append(bc.faces.reshape(-1, 4)[:, 1:] + len(P))
    f = np.vstack(faces) if faces else np.zeros((0, 3), dtype=np.int64)
    out = pv.PolyData(out_pts, np.hstack([np.full((len(f), 1), 3), f]).ravel())
    for nm in names:
        a = np.asarray(surf.point_data[nm])
        out.point_data[nm] = np.concatenate([a, np.asarray(bc.point_data[nm], dtype=a.dtype)]) if nb else a
    return out


def nan_vom_nachbarn_fuellen(punkte, felder, part=None):
    """Felder an Punkten ohne gültigen Wert (NaN: Punkt liegt außerhalb der Voxel, z. B. am Rand der Schnittfläche oder bei großer
    Überhöhung) vom nächsten gültigen Punkt DESSELBEN Bauteils übernehmen (`part`; ohne Bauteilzuordnung alle Punkte). Eine
    Zeile gilt als ungültig, sobald ein Feld dort NaN ist. Gibt ein neues Dict zurück; die Eingabe bleibt unverändert."""
    from scipy.spatial import cKDTree
    punkte = np.asarray(punkte, dtype=np.float64)
    schlecht = np.zeros(len(punkte), dtype=bool)
    for v in felder.values():
        v = np.asarray(v)
        if v.dtype.kind == "f" and len(v) == len(punkte):
            zeile_schlecht = ~np.isfinite(v.reshape(len(v), -1)).all(axis=1)
            if not zeile_schlecht.all():                     # ein Feld, das nirgends gültig ist (z. B. Temperatur ohne Wärmerechnung), zählt nicht
                schlecht |= zeile_schlecht
    if not schlecht.any() or schlecht.all():
        return dict(felder)
    gruppen = [np.arange(len(punkte))] if part is None else [np.where(np.asarray(part) == k)[0] for k in np.unique(part)]
    quelle = np.arange(len(punkte))
    for idx in gruppen:
        gut = idx[~schlecht[idx]]
        bad = idx[schlecht[idx]]
        if not len(bad):
            continue
        if not len(gut):                                    # Bauteil ohne einen gültigen Punkt: nächster gültiger überhaupt
            gut = np.where(~schlecht)[0]
        quelle[bad] = gut[cKDTree(punkte[gut]).query(punkte[bad])[1]]
    return {nm: (np.asarray(v)[quelle] if (np.asarray(v).dtype.kind == "f" and len(v) == len(punkte)) else v)
            for nm, v in felder.items()}


def build_section_cap_deformed(cad_surface, raw_u, normal, origin, pitch, mapper, voxel_mesh, scale,
                               field_names=None, max_triangles=250_000, part_meshes=None, iterations=4):
    """
    Schnittfläche in der VERFORMTEN Lage: die Ebene (normal, origin) liegt dort, wo sie im Bild steht, auch bei großer
    Überhöhung. cad_surface: geschlossene UNVERFORMTE CAD-Triangulierung, raw_u: Verschiebung an ihren Punkten (n, 3).
    Die Kontur entsteht aus der verformten Roh-Fläche (liegt exakt in der Ebene), die Felder werden an der zugehörigen
    unverformten Stelle interpoliert; diese folgt je Punkt aus x0 = x − scale·u(x0) (Festpunkt-Iteration, bei der
    Überhöhung × Dehnung klein gegen 1 konvergiert). Rückgabe wie build_section_cap (Punkte in der Ebene) oder None.
    """
    try:
        from src.physics.field_mapping import subdivide_long_triangles
    except ImportError:
        from physics.field_mapping import subdivide_long_triangles
    # UI3: eigene Punkte für die verformte Kopie. `copy(deep=False)` teilt das Punktfeld mit `cad_surface`; die Zuweisung von
    # `.points` verschob dann die gemeinsame Roh-Fläche (cad_raw) bei JEDEM Aufbau erneut: Überhöhung wechseln → Schnittfläche
    # mit Bruchstücken, die mit der Überhöhung wuchsen (Anwender, N26).
    deformed = cad_surface.copy(deep=False)
    deformed.SetPoints(pv.vtk_points(np.asarray(cad_surface.points, dtype=np.float64)
                                     + scale * np.nan_to_num(np.asarray(raw_u)), deep=True))
    cap = section_cap_flaeche(deformed, normal, origin)
    if cap is None:
        return None
    cap = subdivide_long_triangles(cap, float(pitch), max_triangles=max_triangles)
    Xdef = np.asarray(cap.points, dtype=np.float64)
    names = list(field_names or voxel_mesh.point_data.keys())
    if "Verschiebung" in voxel_mesh.point_data and "Verschiebung" not in names:
        names.append("Verschiebung")
    disp = {"Verschiebung": np.asarray(voxel_mesh.point_data["Verschiebung"])}

    def assign_parts(X):
        if not (part_meshes is not None and len(part_meshes) > 1 and getattr(mapper, "n_parts", 1) > 1):
            return None
        try:
            from src.physics.solver import points_inside_cad
        except ImportError:
            from physics.solver import points_inside_cad
        part = np.full(len(X), -1, dtype=np.int64)
        for p_i, pm in enumerate(part_meshes):
            free = part < 0
            if free.any():
                ins = points_inside_cad(pm, X[free])
                part[np.where(free)[0][ins]] = p_i
        part[part < 0] = 0
        return part

    X0 = Xdef.copy()
    part = assign_parts(X0)
    for it in range(max(1, iterations)):
        u = np.nan_to_num(mapper.interpolate(X0, disp, part=part)["Verschiebung"])
        X1 = Xdef - scale * u
        step = float(np.max(np.linalg.norm(X1 - X0, axis=1))) if len(X0) else 0.0
        X0 = X1
        if step < 1e-4 * float(pitch):
            break
        if it == 0 and part is not None:
            part = assign_parts(X0)                      # Bauteilzuordnung an der besseren Schätzung wiederholen
    vals = mapper.interpolate(X0, {nm: np.asarray(voxel_mesh.point_data[nm]) for nm in names}, part=part)
    vals = nan_vom_nachbarn_fuellen(X0, vals, part)          # UI3: keine grauen Ränder (Punkte ohne Voxel)
    for nm in names:
        cap.point_data[nm] = vals[nm]
    if part is not None:
        cap.point_data["_part"] = part.astype(np.float64)
    return cap
