"""
GPU-Kernel für VoxelFieldMapper (field_mapping.py): Zellsuche über eine dichte Index-Tabelle je Bauteil und trilineare
Interpolation der Knotenfelder. Gleiche Regeln wie der CPU-Weg (_locate_cpu): Zelle, in der der Punkt liegt; sonst die
nächste der 26 Nachbarzellen (Durchsuchung in derselben Reihenfolge, gleiche Toleranz) – Rechnung in float64.

Eigenes Modul, damit Warp erst geladen wird, wenn wirklich interpoliert wird (Programmstart).
"""
import numpy as np
import warp as wp


@wp.kernel
def locate_kernel(q: wp.array(dtype=wp.vec3d), grid: wp.array(dtype=wp.int32), lo: wp.vec3i, dims: wp.vec3i,
                  origin: wp.vec3d, h: wp.vec3d, cell: wp.array(dtype=wp.int32), loc: wp.array(dtype=wp.vec3d),
                  dist: wp.array(dtype=wp.float64)):
    tid = wp.tid()
    p = q[tid]
    f = wp.vec3d((p[0] - origin[0]) / h[0], (p[1] - origin[1]) / h[1], (p[2] - origin[2]) / h[2])
    bx = int(wp.floor(f[0]))
    by = int(wp.floor(f[1]))
    bz = int(wp.floor(f[2]))
    best = int(-1)
    bd = wp.float64(1.0e300)
    bl = wp.vec3d()
    # Reihenfolge wie CPU: zuerst die eigene Zelle, dann dz, dy, dx in (0, -1, 1)
    for oz in range(3):
        dz = 0
        if oz == 1:
            dz = -1
        if oz == 2:
            dz = 1
        for oy in range(3):
            dy = 0
            if oy == 1:
                dy = -1
            if oy == 2:
                dy = 1
            for ox in range(3):
                dx = 0
                if ox == 1:
                    dx = -1
                if ox == 2:
                    dx = 1
                own = dx == 0 and dy == 0 and dz == 0
                if best >= 0 and bd == wp.float64(0.0):
                    continue
                cx = bx + dx
                cy = by + dy
                cz = bz + dz
                ix = cx - lo[0]
                iy = cy - lo[1]
                iz = cz - lo[2]
                if ix < 0 or iy < 0 or iz < 0 or ix >= dims[0] or iy >= dims[1] or iz >= dims[2]:
                    continue
                c = int(grid[(ix * dims[1] + iy) * dims[2] + iz])
                if c < 0:
                    continue
                lx = wp.clamp(f[0] - wp.float64(cx), wp.float64(0.0), wp.float64(1.0))
                ly = wp.clamp(f[1] - wp.float64(cy), wp.float64(0.0), wp.float64(1.0))
                lz = wp.clamp(f[2] - wp.float64(cz), wp.float64(0.0), wp.float64(1.0))
                if own:
                    best = c
                    bd = wp.float64(0.0)
                    bl = wp.vec3d(lx, ly, lz)
                else:
                    ex = (f[0] - wp.float64(cx) - lx) * h[0]
                    ey = (f[1] - wp.float64(cy) - ly) * h[1]
                    ez = (f[2] - wp.float64(cz) - lz) * h[2]
                    d = wp.sqrt(ex * ex + ey * ey + ez * ez)
                    if d < bd - wp.float64(1.0e-12):
                        best = c
                        bd = d
                        bl = wp.vec3d(lx, ly, lz)
    cell[tid] = best
    loc[tid] = bl
    dist[tid] = bd


@wp.kernel
def interp_kernel(cells: wp.array(dtype=wp.int32, ndim=2), cell: wp.array(dtype=wp.int32),
                  loc: wp.array(dtype=wp.vec3d), vals: wp.array(dtype=wp.float64, ndim=2),
                  out: wp.array(dtype=wp.float64, ndim=2)):
    """out[n, k] = Σ_c w_c(loc) vals[cells[cell[n], c], k] (VTK_VOXEL-Ecken: Bit 0 = x, Bit 1 = y, Bit 2 = z)."""
    n, k = wp.tid()
    c = cell[n]
    if c < 0:
        return
    l = loc[n]
    s = wp.float64(0.0)
    for e in range(8):
        wx = wp.float64(1.0) - l[0]
        if e & 1:
            wx = l[0]
        wy = wp.float64(1.0) - l[1]
        if e & 2:
            wy = l[1]
        wz = wp.float64(1.0) - l[2]
        if e & 4:
            wz = l[2]
        s += wx * wy * wz * vals[cells[c, e], k]
    out[n, k] = s


@wp.kernel
def interp_kernel32(cells: wp.array(dtype=wp.int32, ndim=2), cell: wp.array(dtype=wp.int32),
                    loc: wp.array(dtype=wp.vec3d), vals: wp.array(dtype=wp.float32, ndim=2),
                    out: wp.array(dtype=wp.float64, ndim=2)):
    """Wie interp_kernel, Knotenfeld in float32 (halber Transfer; die Umwandlung nach float64 ist exakt)."""
    n, k = wp.tid()
    c = cell[n]
    if c < 0:
        return
    l = loc[n]
    s = wp.float64(0.0)
    for e in range(8):
        wx = wp.float64(1.0) - l[0]
        if e & 1:
            wx = l[0]
        wy = wp.float64(1.0) - l[1]
        if e & 2:
            wy = l[1]
        wz = wp.float64(1.0) - l[2]
        if e & 4:
            wz = l[2]
        s += wx * wy * wz * wp.float64(vals[cells[c, e], k])
    out[n, k] = s


class GpuLocator:
    """Dichte Index-Tabellen (Gitterzelle -> Zellnummer) je Bauteil auf der GPU."""
    MAX_GRID = 300_000_000            # Summe der Tabellengrößen (int32), darüber CPU-Weg

    def __init__(self, cells, ijk, parts, n_parts, origin, h):
        self.origin = wp.vec3d(*[float(v) for v in origin])
        self.h = wp.vec3d(*[float(v) for v in h])
        self.tables = []
        for p in range(n_parts):
            sel = np.where(parts == p)[0]
            if len(sel) == 0:
                self.tables.append(None)
                continue
            lo = ijk[sel].min(axis=0)
            dims = ijk[sel].max(axis=0) - lo + 1
            g = np.full(int(np.prod(dims)), -1, dtype=np.int32)
            rel = ijk[sel] - lo
            g[(rel[:, 0] * dims[1] + rel[:, 1]) * dims[2] + rel[:, 2]] = sel.astype(np.int32)
            self.tables.append((wp.array(g, dtype=wp.int32), wp.vec3i(*[int(v) for v in lo]),
                                wp.vec3i(*[int(v) for v in dims])))
        self.cells = wp.array(np.ascontiguousarray(cells, dtype=np.int32), dtype=wp.int32)

    @staticmethod
    def table_size(ijk, parts, n_parts):
        total = 0
        for p in range(n_parts):
            sel = parts == p
            if sel.any():
                total += int(np.prod(ijk[sel].max(axis=0) - ijk[sel].min(axis=0) + 1))
        return total

    def locate(self, q, part):
        """Zelle (-1 = keine), lokale Koordinaten, Abstand – alle Punkte im Bauteil `part`."""
        n = len(q)
        cell = np.full(n, -1, dtype=np.int64)
        loc = np.zeros((n, 3))
        dist = np.full(n, np.inf)
        t = self.tables[part]
        if t is None or n == 0:
            return cell, loc, dist
        qg = wp.array(np.ascontiguousarray(q, dtype=np.float64), dtype=wp.vec3d)
        cg = wp.zeros(n, dtype=wp.int32)
        lg = wp.zeros(n, dtype=wp.vec3d)
        dg = wp.zeros(n, dtype=wp.float64)
        wp.launch(locate_kernel, dim=n, inputs=[qg, t[0], t[1], t[2], self.origin, self.h, cg, lg, dg])
        cell = cg.numpy().astype(np.int64)
        loc = lg.numpy().astype(np.float64)
        dist = dg.numpy()
        dist[cell < 0] = np.inf
        return cell, loc, dist

    CACHE_BYTES = 1 << 30            # Knotenfelder auf der GPU merken (Verfeinerung fragt dieselben Felder 12x ab)

    def release_cache(self):
        """Gemerkte Knotenfelder (GPU-Kopien und Host-Verweise) freigeben."""
        self._cache, self._cache_refs, self._cache_bytes = {}, [], 0

    def _device_vals(self, v):
        """Knotenfeld (n_nodes, k) auf der GPU; gleiche numpy-Daten (Adresse, Form) werden nur einmal kopiert."""
        key = (v.__array_interface__["data"][0], v.shape, v.dtype.str, v.strides)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        if v.dtype == np.float32:                  # float32-Felder (Ergebnisfelder) unverändert hochladen
            dev = wp.array(np.ascontiguousarray(v), dtype=wp.float32, ndim=2)
            size = v.shape[0] * v.shape[1] * 4
        else:
            dev = wp.array(np.ascontiguousarray(v, dtype=np.float64), dtype=wp.float64, ndim=2)
            size = v.shape[0] * v.shape[1] * 8
        if self._cache_bytes + size <= self.CACHE_BYTES:
            self._cache[key] = dev
            self._cache_refs.append(v)            # Daten am Leben halten, sonst könnte die Adresse neu vergeben werden
            self._cache_bytes += size
        return dev

    def interpolate(self, cell, loc, fields):
        """fields: Liste (n_nodes, k)-Arrays -> Liste (N, k) an den Punkten (cell < 0 -> 0, Aufrufer setzt NaN)."""
        if not hasattr(self, "_cache"):
            self._cache, self._cache_refs, self._cache_bytes = {}, [], 0
        N = len(cell)
        outs = []
        if N == 0:
            return [np.zeros((0, v.shape[1])) for v in fields]
        cg = wp.array(cell.astype(np.int32), dtype=wp.int32)
        lg = wp.array(np.ascontiguousarray(loc, dtype=np.float64), dtype=wp.vec3d)
        for v in fields:
            out = wp.zeros((N, v.shape[1]), dtype=wp.float64)
            dv = self._device_vals(v)
            wp.launch(interp_kernel32 if dv.dtype == wp.float32 else interp_kernel, dim=(N, v.shape[1]),
                      inputs=[self.cells, cg, lg, dv, out])
            outs.append(out)
        return [o.numpy() for o in outs]


# ----------------------------------------------------------------------------------------------
# Wertabhängige Verfeinerung (field_mapping.refine_by_value): Kantenprüfung und Umsortieren je Runde auf der GPU
# ----------------------------------------------------------------------------------------------
@wp.kernel
def refine_eval_kernel(tri: wp.array(dtype=wp.vec3i), pts: wp.array(dtype=wp.vec3d),
                       vals: wp.array(dtype=wp.float64, ndim=2), min_edge2: wp.float64, tol: wp.float64,
                       kmax: wp.array(dtype=wp.int32), dv: wp.array(dtype=wp.float64), flag: wp.array(dtype=wp.int32)):
    """Je Dreieck: längste Kante (erste bei Gleichheit wie numpy.argmax), Wertänderung an ihr (NaN ignoriert),
    Teilungsmarke = Kante länger als min_edge und Wertänderung > tol."""
    i = wp.tid()
    t = tri[i]
    p0 = pts[t[0]]
    p1 = pts[t[1]]
    p2 = pts[t[2]]
    d = p1 - p0
    e0 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
    d = p2 - p1
    e1 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
    d = p0 - p2
    e2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
    k = int(0)
    em = e0
    if e1 > em:
        k = 1
        em = e1
    if e2 > em:
        k = 2
        em = e2
    kmax[i] = k
    m = wp.float64(0.0)
    f = int(0)
    if em > min_edge2:
        a = t[k]
        b = t[(k + 1) % 3]
        for j in range(vals.shape[1]):
            x = wp.abs(vals[a, j] - vals[b, j])
            if x == x and x > m:
                m = x
        if m > tol:
            f = 1
    dv[i] = m
    flag[i] = f


@wp.kernel
def refine_compact_kernel(tri: wp.array(dtype=wp.vec3i), flag: wp.array(dtype=wp.int32), pos: wp.array(dtype=wp.int32),
                          kmax: wp.array(dtype=wp.int32), big: wp.int64, done: wp.array(dtype=wp.vec3i),
                          out_a: wp.array(dtype=wp.int32), out_b: wp.array(dtype=wp.int32),
                          out_c: wp.array(dtype=wp.int32), out_key: wp.array(dtype=wp.int64)):
    """Zu teilende Dreiecke (a, b = längste Kante, c gegenüber, Kantenschlüssel) und fertige Dreiecke, jeweils in
    der Reihenfolge der Eingabe."""
    i = wp.tid()
    t = tri[i]
    if flag[i] != 0:
        j = pos[i]
        k = kmax[i]
        a = t[k]
        b = t[(k + 1) % 3]
        out_a[j] = a
        out_b[j] = b
        out_c[j] = t[(k + 2) % 3]
        out_key[j] = wp.int64(wp.min(a, b)) * big + wp.int64(wp.max(a, b))
    else:
        done[i - pos[i]] = t


@wp.kernel
def refine_append_kernel(src_p: wp.array(dtype=wp.vec3d), src_v: wp.array(dtype=wp.float64, ndim=2), off: int,
                         pts: wp.array(dtype=wp.vec3d), vals: wp.array(dtype=wp.float64, ndim=2)):
    i, j = wp.tid()
    if j == 0:
        pts[off + i] = src_p[i]
    vals[off + i, j] = src_v[i, j]


class RefineGpu:
    """Punkt-/Wertspeicher der Verfeinerung auf der GPU (spiegelt die Host-Arrays) und je Runde: Kantenprüfung,
    Umsortieren in „teilen“/„fertig“ (Reihenfolge wie bei numpy-Indizierung -> gleiche Dreiecke)."""

    def __init__(self, pts, vals):
        self.n = 0
        self.cap = 0
        self._alloc(max(2 * len(pts), 1024), vals.shape[1])
        self.append(pts, vals)
        self.done = []
        self._tri = None

    def _alloc(self, cap, nk):
        pts = wp.zeros(cap, dtype=wp.vec3d)
        vals = wp.zeros((cap, nk), dtype=wp.float64)
        if self.n:
            wp.copy(pts, self.pts, count=self.n)
            wp.launch(_copy2d_kernel, dim=(self.n, nk), inputs=[self.vals, vals])
        self.pts, self.vals, self.cap = pts, vals, cap

    def append(self, pts, vals):
        """Neue Punkte (Mittelpunkte) und ihre Werte hinten anhängen (gleiche Reihenfolge wie im Host-Speicher)."""
        m = len(pts)
        if m == 0:
            return
        if self.n + m > self.cap:
            self._alloc(max(2 * self.cap, self.n + m), self.vals.shape[1])
        sp = wp.array(np.ascontiguousarray(pts, dtype=np.float64), dtype=wp.vec3d)
        sv = wp.array(np.ascontiguousarray(vals, dtype=np.float64), dtype=wp.float64, ndim=2)
        wp.launch(refine_append_kernel, dim=(m, vals.shape[1]), inputs=[sp, sv, self.n, self.pts, self.vals])
        self.n += m

    def evaluate(self, tri, min_edge2, tol):
        """Kanten aller Dreiecke prüfen (tri: (N, 3) Host-Array). Rückgabe: Anzahl der zu teilenden Dreiecke."""
        n = len(tri)
        self._tri = wp.array(np.ascontiguousarray(tri, dtype=np.int32), dtype=wp.vec3i)
        self._k = wp.zeros(n, dtype=wp.int32)
        self._dv = wp.zeros(n, dtype=wp.float64)
        self._flag = wp.zeros(n, dtype=wp.int32)
        wp.launch(refine_eval_kernel, dim=n, inputs=[self._tri, self.pts, self.vals, wp.float64(min_edge2),
                                                      wp.float64(tol), self._k, self._dv, self._flag])
        return self._scan()

    def _scan(self):
        """Position je Teilungsmarke (exklusive Summe) und Anzahl der Teilungen."""
        n = len(self._flag)
        self._pos = wp.zeros(n, dtype=wp.int32)
        wp.utils.array_scan(self._flag, self._pos, inclusive=False)
        return int(self._pos.numpy()[n - 1]) + int(self._flag.numpy()[n - 1])

    def host_dv_flag(self):
        return self._dv.numpy(), self._flag.numpy()

    def set_flag(self, flag):
        self._flag = wp.array(np.ascontiguousarray(flag, dtype=np.int32), dtype=wp.int32)
        self._scan()

    def compact(self, n_split, big):
        """Aufteilen: Rückgabe (a, b, c, Kantenschlüssel) der zu teilenden Dreiecke als Host-Arrays; fertige
        Dreiecke bleiben auf der GPU (done_triangles)."""
        n = len(self._flag)
        pos = self._pos
        done = wp.zeros(max(n - n_split, 1), dtype=wp.vec3i)
        a = wp.zeros(max(n_split, 1), dtype=wp.int32)
        b = wp.zeros(max(n_split, 1), dtype=wp.int32)
        c = wp.zeros(max(n_split, 1), dtype=wp.int32)
        key = wp.zeros(max(n_split, 1), dtype=wp.int64)
        wp.launch(refine_compact_kernel, dim=n, inputs=[self._tri, self._flag, pos, self._k, wp.int64(big), done,
                                                         a, b, c, key])
        if n - n_split > 0:
            self.done.append((done, n - n_split))
        return (a.numpy()[:n_split].astype(np.int64), b.numpy()[:n_split].astype(np.int64),
                c.numpy()[:n_split].astype(np.int64), key.numpy()[:n_split])

    def done_triangles(self):
        """Alle bisher fertigen Dreiecke (Host, int64) in der Reihenfolge der Runden."""
        parts = [d.numpy()[:m].astype(np.int64) for d, m in self.done]
        return parts


@wp.kernel
def _copy2d_kernel(src: wp.array(dtype=wp.float64, ndim=2), dst: wp.array(dtype=wp.float64, ndim=2)):
    i, j = wp.tid()
    dst[i, j] = src[i, j]
