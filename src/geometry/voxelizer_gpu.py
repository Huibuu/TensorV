"""
GPU-Teil der Voxelisierung (Warp): Füllanteil der Randschicht-Voxel. Eigenes Modul, damit Warp erst beim Voxelisieren
geladen wird (Programmstart).
"""
import numpy as np
import pyvista as pv
import warp as wp


@wp.kernel
def partial_fraction_kernel(mesh: wp.uint64, cand: wp.array(dtype=wp.vec3i), origin: wp.vec3d, h: wp.vec3d,
                            n_probe: int, count: wp.array(dtype=wp.int32)):
    """
    Anzahl der n_probe^3 Probepunkte eines Voxels, die im Bauteil liegen. Probepunkte wie bisher auf der CPU:
    origin + (ijk + (a + 0,5) / n) * h in float64, dann float32 (gleiche Rechenreihenfolge -> bitgleiche Punkte),
    Innen/Außen über die Windungszahl (wie check_inside_kernel).
    """
    tid = wp.tid()
    c = cand[tid]
    n = wp.float64(n_probe)
    cnt = int(0)
    for a in range(n_probe):
        for b in range(n_probe):
            for d in range(n_probe):
                px = origin[0] + (wp.float64(c[0]) + (wp.float64(a) + wp.float64(0.5)) / n) * h[0]
                py = origin[1] + (wp.float64(c[1]) + (wp.float64(b) + wp.float64(0.5)) / n) * h[1]
                pz = origin[2] + (wp.float64(c[2]) + (wp.float64(d) + wp.float64(0.5)) / n) * h[2]
                p = wp.vec3(wp.float32(px), wp.float32(py), wp.float32(pz))
                q = wp.mesh_query_point_sign_winding_number(mesh, p, 1.0e6)
                if q.sign < 0.0:
                    cnt += 1
    count[tid] = cnt


def surface_mesh(polydata):
    """Warp-Netz (geschlossene, triangulierte Oberfläche) für Innen/Außen-Abfragen."""
    surf = polydata.extract_surface() if not isinstance(polydata, pv.PolyData) else polydata
    surf = surf.triangulate()
    faces = surf.faces.reshape(-1, 4)[:, 1:]
    return wp.Mesh(points=wp.array(surf.points.astype(np.float32), dtype=wp.vec3),
                   indices=wp.array(faces.flatten().astype(np.int32), dtype=int))


def partial_fractions(polydata, cand, origin, h, n_probe):
    """Füllanteil (Anteil der Probepunkte im Bauteil) je Kandidaten-Voxel cand (K, 3)."""
    mesh = surface_mesh(polydata)
    out = np.zeros(len(cand))
    for s0 in range(0, len(cand), 4_000_000):
        cc = np.ascontiguousarray(cand[s0:s0 + 4_000_000], dtype=np.int32)
        cnt = wp.zeros(len(cc), dtype=wp.int32)
        wp.launch(partial_fraction_kernel, dim=len(cc),
                  inputs=[mesh.id, wp.array(cc, dtype=wp.vec3i), wp.vec3d(*[float(v) for v in origin]),
                          wp.vec3d(*[float(v) for v in h]), int(n_probe), cnt])
        out[s0:s0 + len(cc)] = cnt.numpy() / float(n_probe ** 3)
    return out


# ----------------------------------------------------------------------------------------------
# Knoten und Konnektivität (voxelizer._build_cells) auf der GPU
# ----------------------------------------------------------------------------------------------
@wp.func
def _spread3(v: wp.uint64):
    """Bits 0..19 von v auf jede dritte Stelle verteilen (Morton)."""
    v = v & wp.uint64(0xFFFFF)
    v = (v | (v << wp.uint64(32))) & wp.uint64(0x1F00000000FFFF)
    v = (v | (v << wp.uint64(16))) & wp.uint64(0x1F0000FF0000FF)
    v = (v | (v << wp.uint64(8))) & wp.uint64(0x100F00F00F00F00F)
    v = (v | (v << wp.uint64(4))) & wp.uint64(0x10C30C30C30C30C3)
    v = (v | (v << wp.uint64(2))) & wp.uint64(0x1249249249249249)
    return v



@wp.kernel
def _mark_nodes_kernel(rel: wp.array(dtype=wp.vec3i), ny: int, nz: int, occ: wp.array(dtype=wp.int32)):
    c = rel[wp.tid()]
    for e in range(8):
        i = c[0] + (e & 1)
        j = c[1] + ((e >> 1) & 1)
        k = c[2] + ((e >> 2) & 1)
        occ[(i * ny + j) * nz + k] = 1


@wp.kernel
def _node_list_kernel(occ: wp.array(dtype=wp.int32), pos: wp.array(dtype=wp.int32), ny: int, nz: int,
                      lin: wp.array(dtype=wp.int32), code: wp.array(dtype=wp.uint64)):
    t = wp.tid()
    if occ[t] != 0:
        j = pos[t]
        k = t % nz
        r = t // nz
        y = r % ny
        x = r // ny
        lin[j] = t
        code[j] = _spread3(wp.uint64(x)) | (_spread3(wp.uint64(y)) << wp.uint64(1)) | (_spread3(wp.uint64(k)) << wp.uint64(2))


@wp.kernel
def _rank_kernel(lin_sorted: wp.array(dtype=wp.int32), node_id: wp.array(dtype=wp.int32)):
    r = wp.tid()
    node_id[lin_sorted[r]] = r


@wp.kernel
def _conn_kernel(rel: wp.array(dtype=wp.vec3i), node_id: wp.array(dtype=wp.int32), ny: int, nz: int,
                 conn: wp.array(dtype=wp.int32, ndim=2)):
    t = wp.tid()
    c = rel[t]
    for e in range(8):
        i = c[0] + (e & 1)
        j = c[1] + ((e >> 1) & 1)
        k = c[2] + ((e >> 2) & 1)
        conn[t, e] = node_id[(i * ny + j) * nz + k]


@wp.kernel
def _node_ijk_kernel(lin_sorted: wp.array(dtype=wp.int32), ny: int, nz: int, out: wp.array(dtype=wp.vec3i)):
    r = wp.tid()
    t = lin_sorted[r]
    k = t % nz
    q = t // nz
    out[r] = wp.vec3i(q // ny, q % ny, k)


MAX_NODE_TABLE = 150_000_000          # Größe des dichten Knotengitters (je 2 int32-Tabellen), darüber CPU-Weg


def build_cells(rel, nshape):
    """
    Knoten und Konnektivität für Voxel mit Indizes rel >= 0 (nshape = Knotengitter). Gleiche Knotennummerierung wie
    der CPU-Weg: Knoten entlang der Z-Kurve (Morton) des Knotengitters, Zellreihenfolge bleibt erhalten.
    Rückgabe: (Knotenindizes (n, 3) int64 relativ zu lo, Konnektivität (N, 8) int64) oder None, wenn das
    Knotengitter für den GPU-Weg zu groß ist.
    """
    ny, nz = int(nshape[1]), int(nshape[2])
    size = int(nshape[0]) * ny * nz
    if size > MAX_NODE_TABLE or size >= 2 ** 31:
        return None
    n_cells = len(rel)
    rel_d = wp.array(np.ascontiguousarray(rel, dtype=np.int32), dtype=wp.vec3i)
    occ = wp.zeros(size, dtype=wp.int32)
    wp.launch(_mark_nodes_kernel, dim=n_cells, inputs=[rel_d, ny, nz, occ])
    pos = wp.zeros(size, dtype=wp.int32)
    wp.utils.array_scan(occ, pos, inclusive=False)
    n_nodes = int(pos.numpy()[size - 1]) + int(occ.numpy()[size - 1])
    lin = wp.zeros(2 * n_nodes, dtype=wp.int32)                   # Sortierpuffer: doppelte Länge
    code = wp.zeros(2 * n_nodes, dtype=wp.uint64)
    wp.launch(_node_list_kernel, dim=size, inputs=[occ, pos, ny, nz, lin, code])
    del occ
    wp.utils.radix_sort_pairs(code, lin, n_nodes)
    node_id = pos                                                 # pos wird nicht mehr gebraucht
    wp.launch(_rank_kernel, dim=n_nodes, inputs=[lin, node_id])
    conn = wp.zeros((n_cells, 8), dtype=wp.int32)
    wp.launch(_conn_kernel, dim=n_cells, inputs=[rel_d, node_id, ny, nz, conn])
    nijk = wp.zeros(n_nodes, dtype=wp.vec3i)
    wp.launch(_node_ijk_kernel, dim=n_nodes, inputs=[lin, ny, nz, nijk])
    return nijk.numpy().astype(np.int64), conn.numpy().astype(np.int64)
