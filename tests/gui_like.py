"""
Rechenweg wie im GUI für Tests direkt am Solver (ab v3.10.0, Vorgabe Anwender: „die Tests sollen immer so laufen, wie sie
auch im GUI laufen würden“, dokumentation/30_validierung_tests.md § GUI-gleiche Tests).

Nachgebildet wird genau, was `main.py` tut:
  * Import: Geometrie als STEP-Datei → `load_step_parts` (Bauteile, Anzeige-Tessellierung wie beim Import)
  * Flächenwahl: echte B-Rep-Flächen, je Fläche `{"face", "mesh": face_to_polydata, "hash", "part_idx"}`, die
    Randbedingung mit `faces`, `face_entries`, `face_mesh` (= vereinigte Flächennetze) und `part_idx` wie
    `MainWindow.add_bc`
  * Netz: `create_voxel_mesh(alle Bauteile, Auflösung, partial_cells=True, part_meshes=…)` (Cut-Cells an)
  * Lösen: `WarpSolver(..., use_cut_cells=True, cad_mesh=Bauteilnetze, cad_parts_meshes=Bauteilnetze, contacts,
    part_materials, contact_meshes=fein tessellierte Kontaktbauteile)`, Schwerkraft als
    `{"type": "gravity", "value": g}` wie `on_solve`
"""
import os
import sys
import tempfile

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from src.geometry.importer import load_step_parts, face_to_polydata, fine_part_mesh   # noqa: E402
from src.geometry import grid_frame as GF                                              # noqa: E402
from src.geometry.voxelizer import create_voxel_mesh                                  # noqa: E402
from src.physics import solver as S                                                   # noqa: E402


def face_hash(face):
    """wie main.face_hash (ohne main.py zu importieren – das lädt Qt)."""
    geom_type = str(face.geom_type).split('.')[-1]
    c = face.center()
    return f"{geom_type}_{face.area:.3f}_{c.X:.3f}_{c.Y:.3f}_{c.Z:.3f}"


def import_shapes(shapes, grid_frame=None, return_R=False):
    """build123d-Körper → Bauteile wie nach „CAD importieren“ (über eine STEP-Datei).

    grid_frame (F21, wie main._grid_frame_parts): None = Gitter wie CAD (R = I, alle Validierungsfälle), "auto" =
    beste Ausrichtung bestimmen, 3×3-Matrix = gegebenes R. Die Körper werden um den Ursprung gedreht (x' = R·x), die
    Bauteilnetze entstehen aus dem gedrehten Körper. return_R=True → (Bauteile, R)."""
    from build123d import Compound, export_step
    from src.geometry.importer import part_from_solid
    shapes = list(shapes) if isinstance(shapes, (list, tuple)) else [shapes]
    fd, path = tempfile.mkstemp(suffix=".step")
    os.close(fd)
    try:
        export_step(Compound(children=shapes) if len(shapes) > 1 else shapes[0], path)
        parts = load_step_parts(path)
    finally:
        os.remove(path)
    R = np.eye(3)
    if isinstance(grid_frame, str) and grid_frame == "auto":
        R, _ = GF.beste_ausrichtung([p["shape"] for p in parts])
    elif grid_frame is not None and not isinstance(grid_frame, str):
        R = np.asarray(grid_frame, dtype=float)
    if not np.allclose(R, np.eye(3), atol=1e-14):
        parts = [part_from_solid(p["name"], GF.drehe_shape(p["shape"], R)) for p in parts]
    return (parts, R) if return_R else parts


def faces(parts, sel, part=None):
    """Flächeneinträge wie bei der Auswahl per Rechtsklick: alle Flächen (eines Bauteils), für die sel(face) gilt."""
    out = []
    for i, p in enumerate(parts):
        if part is not None and i != part:
            continue
        for f in p["shape"].faces():
            if sel(f):
                out.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": i})
    if not out:
        raise ValueError("Keine Fläche gewählt")
    return out


def plane_at(axis, value, tol=1e-6):
    """Auswahl: ebene Fläche, deren Schwerpunkt auf der Koordinatenebene liegt (z. B. plane_at(0, 60.0) = x = 60)."""
    return lambda f: "PLANE" in str(f.geom_type).upper() and abs((f.center().X, f.center().Y, f.center().Z)[axis] - value) < tol


def cylinder_r(radius, tol=1e-3):
    return lambda f: "CYLINDER" in str(f.geom_type).upper() and abs(f.radius - radius) < tol


def bc(bc_type, subtype, value, entries, **extra):
    """Randbedingung wie MainWindow.add_bc (zusätzliche Schlüssel, z. B. cyl_lock, remote_point, über extra)."""
    fm = entries[0]["mesh"].copy()
    for e in entries[1:]:
        fm += e["mesh"]
    d = {"type": bc_type, "subtype": subtype, "value": value, "faces": [e["face"] for e in entries],
         "face_entries": list(entries), "hashes": [e["hash"] for e in entries], "display": subtype,
         "face_mesh": fm, "part_idx": entries[0].get("part_idx")}
    if bc_type == "force" and "Drehmoment" in subtype and "torque_center" not in extra:
        d["torque_center"] = list(fm.center)
    d.update(extra)
    return d


def voxelize(parts, resolution):
    """wie on_voxelize: Bauteilnetze (Anzeige-Tessellierung wie beim Import), Cut-Cells an."""
    comb = parts[0]["mesh"].copy()
    for p in parts[1:]:
        comb += p["mesh"]
    return create_voxel_mesh(comb, resolution, partial_cells=True, part_meshes=[p["mesh"] for p in parts])


def solve(parts, vox, pitch, bcs, material=None, contacts=None, part_materials=None, gravity=None, solver_module=None,
          waerme_bcs=None, bezug=23.0):
    """Lösen wie MainWindow.on_solve. Rückgabe: Ergebnis-Dict. waerme_bcs (TR2): Wärme-Randbedingungen (Typ "thermal")
    wie main.loese_fall (solver.waerme_bcs, solver.bezugstemperatur)."""
    mod = solver_module or S
    material = material or {"E": 210000.0, "nu": 0.3, "rho": 7.85}
    bcs = list(bcs)
    if gravity is not None:
        bcs.append({"type": "gravity", "value": list(gravity), "key": "global_gravity"})
    meshes = [p["mesh"] for p in parts]
    contacts = contacts or []
    cmeshes = None
    if len(parts) >= 2 and contacts:
        used = {c["part_a"] for c in contacts} | {c["part_b"] for c in contacts}
        cmeshes = [fine_part_mesh(p["shape"]) if i in used else p["mesh"] for i, p in enumerate(parts)]
    pm = part_materials if part_materials is not None else [None] * len(parts)
    s_ = mod.WarpSolver(vox, bcs, material, pitch, use_cut_cells=True, cad_mesh=meshes, cad_parts_meshes=meshes,
                        contacts=contacts, part_materials=pm, contact_meshes=cmeshes)
    if waerme_bcs:
        s_.waerme_bcs = list(waerme_bcs)
        s_.bezugstemperatur = float(bezug)
    return s_.solve()
