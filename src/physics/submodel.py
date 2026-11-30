"""
Submodell (Detail-Zoom, ab v3.11.0, Roadmap I2.4 – dokumentation/38_submodell.md).

Ein Kasten um eine Kerbe wird aus dem CAD-Modell ausgeschnitten und fein neu vernetzt. An den Schnittflächen des
Kastens werden die Verschiebungen der Grobrechnung vorgegeben (interpoliert mit deren Ansatzfunktionen); Randbedingungen
des Gesamtmodells, deren Flächen im Kasten liegen, werden übernommen (Lager, Druck, Verschiebungen direkt; Kräfte nach
dem Flächenanteil). So erreicht man 8–20 Voxel über einen kleinen Radius mit einem Bruchteil der Voxel, die das ganze
Bauteil dafür bräuchte (H3: 5 Mio. Voxel reichen im Gesamtmodell nicht für ±5 %).

Grenze (wie in jedem Submodell): Die Grobrechnung muss am Kastenrand stimmen – der Kasten soll einige Kerbradien
groß sein und nicht durch Lasteinleitungen, Kontakte oder andere Kerben gehen.
"""
import numpy as np

from src.bc_arten import Art, TEXTE, art_von_bc, schrittzahl, schritt_faktor   # A2/M1: Lastarten über die Kennung; L2b: Schritte

SUBMODELL_LASTEN = frozenset({Art.DRUCK, Art.KRAFT_NORMAL, Art.KRAFT_VEKTOR})   # Flächenlasten, anteilig übertragbar

_FLAT_TOL = 1e-6


def _box_solid(box):
    from build123d import Box, Location
    b = np.asarray(box, dtype=np.float64).reshape(3, 2)
    size = b[:, 1] - b[:, 0]
    c = b.mean(axis=1)
    return Box(*size).moved(Location(tuple(c)))


def cut_parts(parts, box):
    """Bauteile ∩ Kasten → neue Bauteil-Dicts {'name', 'shape', 'mesh', 'source'} (nur nicht leere)."""
    try:
        from src.geometry.importer import part_from_solid
    except ImportError:
        from geometry.importer import part_from_solid
    bx = _box_solid(box)
    out = []
    for i, p in enumerate(parts):
        try:
            sub = p["shape"] & bx
        except Exception:                                      # noqa: BLE001
            continue
        solids = sub.solids() if hasattr(sub, "solids") else []
        for k, so in enumerate(solids):
            if so.volume <= 1e-12:
                continue
            d = part_from_solid(f"{p.get('name', 'Bauteil')}_sub{k + 1}", so)
            d["source"] = i
            out.append(d)
    if not out:
        raise ValueError("Der Kasten schneidet das Bauteil nicht.")
    return out


def _on_box_plane(face, box):
    """Achse/Seite, falls die (ebene) Fläche auf einer Kastenwand liegt, sonst None."""
    if "PLANE" not in str(face.geom_type).upper():
        return None
    b = np.asarray(box, dtype=np.float64).reshape(3, 2)
    bb = face.bounding_box()
    lo = np.array([bb.min.X, bb.min.Y, bb.min.Z]); hi = np.array([bb.max.X, bb.max.Y, bb.max.Z])
    for ax in range(3):
        for side in range(2):
            if abs(lo[ax] - b[ax, side]) < 1e-6 and abs(hi[ax] - b[ax, side]) < 1e-6:
                return ax, side
    return None


def _lies_on(sub_face, orig_face, tol=1e-5):
    """Teilfläche des Submodells liegt auf einer Fläche des Gesamtmodells (gleiche Geometrie)?"""
    from build123d import Vector
    try:
        c = sub_face.center()
        if orig_face.distance_to(Vector(c.X, c.Y, c.Z)) > tol:
            return False
        # zweite Probe: Mittelpunkt einer Kante der Teilfläche
        e = sub_face.edges()[0]
        q = e.position_at(0.5)
        return orig_face.distance_to(q) < tol * 10
    except Exception:                                          # noqa: BLE001
        return False


def _letzter_schritt(b, n):
    """Randbedingung des Gesamtmodells für das Submodell (L2b, Doku 48 § 3.5): das Submodell rechnet EINEN Schritt – Kopie ohne
    „schritt“/„schritte“, Wert × Faktor des letzten Lastschritts n (ohne Angabe 1)."""
    nb = {k: v for k, v in b.items() if k not in ("schritt", "schritte")}
    fac = schritt_faktor(b, n, n)
    v = nb.get("value")
    if fac != 1.0 and v is not None and not callable(nb.get("u_field")):
        nb["value"] = [None if c is None else float(c) * fac for c in v] if isinstance(v, (list, tuple)) else float(v) * fac
    return nb


def build_submodel_bcs(sub_parts, box, bcs, coarse_mapper, coarse_disp, face_to_polydata, face_hash, parts=None):
    """Randbedingungen des Submodells: Schnittflächen → Verschiebungsfeld der Grobrechnung; übertragbare Randbedingungen
    des Gesamtmodells auf den Teilflächen, die auf ihren Flächen liegen. Rückgabe (bcs, Bericht-Zeilen).
    Lastschritte (L2b): die Randverschiebung stammt aus dem letzten Schritt der Grobrechnung (coarse_disp = Ergebnis des
    letzten Schritts), die übernommenen Lasten gelten mit dem Faktor des letzten Schritts; das Submodell rechnet einen Schritt."""
    report = []
    n_schritte = schrittzahl(bcs)
    if n_schritte > 1:
        report.append(f"Submodell rechnet einen Schritt: Randverschiebung und Lasten aus dem letzten von {n_schritte} "
                      "Lastschritten (Vorspannung und Reibungsgeschichte der früheren Schritte nur über die Randverschiebung)")
    cut_entries = []
    used = set()
    for pi, p in enumerate(sub_parts):
        for f in p["shape"].faces():
            if _on_box_plane(f, box) is None:
                continue
            # Kastenwand – außer sie liegt zugleich auf einer Fläche des Originalbauteils (Bauteil endet genau am
            # Kasten, z. B. Ober-/Unterseite einer Platte): die bleibt frei bzw. behält ihre Randbedingung
            orig_faces = parts[p["source"]]["shape"].faces() if parts is not None else                 [fe["face"] for b in bcs for fe in (b.get("face_entries") or []) if fe.get("part_idx") == p["source"]]
            on_orig = any(_lies_on(f, of) for of in orig_faces)
            if not on_orig:
                cut_entries.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": pi})
                used.add((pi, face_hash(f)))
    U = np.asarray(coarse_disp, dtype=np.float64).reshape(-1, 3)

    def u_field(points):
        P = np.asarray(points, dtype=np.float64)
        v = coarse_mapper.interpolate(P, {"u": U})["u"]
        bad = ~np.all(np.isfinite(v), axis=1)
        if bad.any():                                          # knapp außerhalb des Grobnetzes: nächster Knoten
            from scipy.spatial import cKDTree
            pts = getattr(coarse_mapper, "_pts_cache", None)
            if pts is None:
                pts = coarse_mapper._pts_cache = np.asarray(coarse_mapper.points_all, dtype=np.float64)
            _, j = cKDTree(pts).query(P[bad])
            v[bad] = U[j]
        return v

    out = []
    if cut_entries:
        fm = cut_entries[0]["mesh"].copy()
        for e in cut_entries[1:]:
            fm += e["mesh"]
        out.append({"type": "displacement", "art": Art.VERSCHIEBUNGSFELD, "subtype": TEXTE[Art.VERSCHIEBUNGSFELD],
                    "value": [0.0, 0.0, 0.0],
                    "faces": [e["face"] for e in cut_entries], "face_entries": cut_entries, "face_mesh": fm,
                    "part_idx": cut_entries[0]["part_idx"], "u_field": u_field, "display": "Schnittrand Submodell"})
        report.append(f"{len(cut_entries)} Schnittflächen am Kasten: Verschiebungen aus der Grobrechnung")
    for b in bcs:
        if b.get("type") == "gravity":
            out.append(_letzter_schritt(b, n_schritte))
            continue
        st = str(b.get("subtype", ""))
        entries = []
        area_orig, area_sub = 0.0, 0.0
        for fe in b.get("face_entries") or []:
            area_orig += float(fe["face"].area)
            for pi, p in enumerate(sub_parts):
                if p["source"] != fe.get("part_idx", 0):
                    continue
                for f in p["shape"].faces():
                    if (pi, face_hash(f)) in used:
                        continue
                    if _lies_on(f, fe["face"]):
                        entries.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": pi})
                        area_sub += float(f.area)
        if not entries:
            continue
        nb = {k: v for k, v in _letzter_schritt(b, n_schritte).items()
              if k not in ("faces", "face_entries", "face_mesh", "hashes", "key", "part_idx")}
        # A2/M1: übertragbar sind Lager, Verschiebungen und die Flächenlasten Druck, Kraft Normal, Kraft Vektor (vorher
        # Teilstrings „Druck“ bzw. „Kraft“ ohne Remote/Lagerlast/Drehmoment/Schraube/Punkt/Kante – dieselbe Menge)
        transfer = b["type"] in ("support", "displacement") or art_von_bc(b) in SUBMODELL_LASTEN
        if not transfer:
            report.append(f"nicht übertragen: {b.get('display') or st} (liegt im Kasten – Submodell kleiner wählen)")
            continue
        if b["type"] == "force" and art_von_bc(b) != Art.DRUCK and area_orig > 0:
            ratio = area_sub / area_orig
            v = nb["value"]                                    # schon mit dem Faktor des letzten Schritts
            nb["value"] = [float(x) * ratio for x in v] if isinstance(v, (list, tuple)) else float(v) * ratio
            report.append(f"{b.get('display') or st}: {100 * ratio:.1f} % der Kraft (Flächenanteil im Kasten)")
        else:
            report.append(f"übernommen: {b.get('display') or st}")
        fm = entries[0]["mesh"].copy()
        for e in entries[1:]:
            fm += e["mesh"]
        nb.update({"faces": [e["face"] for e in entries], "face_entries": entries, "face_mesh": fm,
                   "part_idx": entries[0]["part_idx"], "hashes": [e["hash"] for e in entries]})
        out.append(nb)
    return out, report


def solve_submodel(parts, box, resolution, bcs, material, coarse_vox, coarse_disp, part_materials=None,
                   solver_cls=None, face_to_polydata=None, face_hash=None, progress=None):
    """Submodell rechnen. parts: Bauteil-Dicts des Gesamtmodells (mit 'shape'); box: (xmin, xmax, ymin, ymax, zmin,
    zmax); resolution: Voxel entlang der längsten Kastenkante. Rückgabe dict(parts, voxel_mesh, pitch, results, report)."""
    try:
        from src.geometry.voxelizer import create_voxel_mesh
        from src.physics.field_mapping import VoxelFieldMapper
        from src.physics.solver import WarpSolver
        from src.geometry.importer import face_to_polydata as _f2p
    except ImportError:
        from geometry.voxelizer import create_voxel_mesh
        from physics.field_mapping import VoxelFieldMapper
        from physics.solver import WarpSolver
        from geometry.importer import face_to_polydata as _f2p
    face_to_polydata = face_to_polydata or _f2p
    if face_hash is None:
        def face_hash(face):
            c = face.center()
            return f"{str(face.geom_type).split('.')[-1]}_{face.area:.3f}_{c.X:.3f}_{c.Y:.3f}_{c.Z:.3f}"
    sub = cut_parts(parts, box)
    cm = VoxelFieldMapper(coarse_vox)
    cm.points_all = np.asarray(coarse_vox.points)
    sbcs, report = build_submodel_bcs(sub, box, bcs, cm, coarse_disp, face_to_polydata, face_hash, parts=parts)
    comb = sub[0]["mesh"].copy()
    for p in sub[1:]:
        comb += p["mesh"]
    vox, pitch = create_voxel_mesh(comb, int(resolution), partial_cells=True, part_meshes=[p["mesh"] for p in sub])
    meshes = [p["mesh"] for p in sub]
    pm = [(part_materials or {}).get(p["source"]) if isinstance(part_materials, dict) else None for p in sub]
    solver = (solver_cls or WarpSolver)(vox, sbcs, material, pitch, use_cut_cells=True, cad_mesh=meshes,
                                         cad_parts_meshes=meshes, contacts=[], part_materials=pm)
    solver.progress = progress
    res = solver.solve()
    return {"parts": sub, "voxel_mesh": vox, "pitch": pitch, "results": res, "report": report, "bcs": sbcs}
