"""
RK2 (Runde W Teil 2): Summen in fester Reihenfolge auf der GPU – gleiche Eingabe, bitgleiches Ergebnis.

Bis v5.3.57 addierten die Element-, Zeilen- und Paar-Kerne ihre Beiträge mit wp.atomic_add in die Knotenvektoren. Die
Reihenfolge der Additionen hängt dort vom Zufall der GPU-Ablaufplanung ab; Gleitkomma-Addition ist nicht assoziativ, also
wichen zwei Läufe mit derselben Eingabe in den letzten Stellen ab (Balken 0,58 Mio. Knoten: Δu bis 3,5e-7 relativ).
Kontakt (Zustandswechsel offen/haftend/gleitend) und Abbruchgrenzen vergrößern das bis zu verschiedenen Ergebnissen:
Schnapphaken P18 starr R_x 0,6633 / 0,6725 N je nach Programmstart, test_bc_arten 10 / 11 Iterationen (Doku 33 „## RK2“).

Hier: jeder Zielknoten sammelt seine Beiträge selbst, in aufsteigender Reihenfolge der Quellen (Element, Platz) – ein
Faden je Ziel, keine Atomics. Der Sammelplan (CSR: Ziel → Einträge Quelle·k + Platz) hängt nur von der Struktur ab und wird
einmal gebaut. Gemessen (RTX 3070, 1 Mio. Voxel, float32-Elementprodukt): atomar 0,93 ms, Sammeln 1,13 ms, 8 Farbgruppen
3,2 ms; bei kleinen Gittern ist Sammeln schneller als atomar.

Summen über viele Knoten in wenige Ziele (Kräftebilanz je Bauteil, Starrkörper-Moden) laufen über Segmente: Teilsummen
je Block fester Länge, danach die Blöcke je Segment der Reihe nach (Segmente).
"""
import numpy as np
import warp as wp

SORT_GPU_MIN = 2_000_000          # ab so vielen Einträgen wird der Sammelplan auf der GPU sortiert (Radix, stabil)

vec24f = wp.types.vector(length=24, dtype=wp.float32)


class Plan:
    """Sammelplan: Ziele mit Einträgen (aufsteigend), Zeiger ptr und Einträge ent = Quelle·k + Platz (je Ziel aufsteigend)."""

    def __init__(self, ziele, k=None):
        z = np.asarray(ziele)
        if z.ndim == 1:
            z = z.reshape(-1, 1 if k is None else k)
        self.k = z.shape[1]
        if z.size >= 2 ** 31:
            raise ValueError("Sammelplan: zu viele Einträge (≥ 2³¹)")
        flat = z.ravel()
        gueltig = flat >= 0
        if gueltig.all():
            keys = flat.astype(np.int32)
            vals = np.arange(len(flat), dtype=np.int32)
        else:
            keys = flat[gueltig].astype(np.int32)
            vals = np.flatnonzero(gueltig).astype(np.int32)
        n = len(keys)
        self.n_ent = n
        if n == 0:
            self.n = 0
            self.ziel = wp.zeros(1, dtype=wp.int32)
            self.ptr = wp.zeros(2, dtype=wp.int32)
            self.ent = wp.zeros(1, dtype=wp.int32)
            return
        if n >= SORT_GPU_MIN:
            kg = wp.zeros(2 * n, dtype=wp.int32)
            vg = wp.zeros(2 * n, dtype=wp.int32)
            wp.copy(kg, wp.array(keys, dtype=wp.int32), count=n)
            wp.copy(vg, wp.array(vals, dtype=wp.int32), count=n)
            wp.utils.radix_sort_pairs(kg, vg, n)                 # stabil: gleiche Ziele behalten die Quellreihenfolge
            keys = kg.numpy()[:n]
            self.ent = wp.empty(n, dtype=wp.int32)
            wp.copy(self.ent, vg, count=n)
            del kg, vg
        else:
            o = np.argsort(keys, kind="stable")
            keys = keys[o]
            self.ent = wp.array(vals[o], dtype=wp.int32)
        neu = np.empty(n, dtype=bool)
        neu[0] = True
        np.not_equal(keys[1:], keys[:-1], out=neu[1:])
        start = np.flatnonzero(neu).astype(np.int32)
        self.n = len(start)
        self.ziel = wp.array(keys[start], dtype=wp.int32)
        self.ptr = wp.array(np.append(start, np.int32(n)), dtype=wp.int32)


# ---------------------------------------------------------------------------------------------- Element-Operator float64
@wp.kernel
def ap64_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                elements: wp.array(dtype=int, ndim=2), Ke_std: wp.array(dtype=wp.float64, ndim=3),
                Ke_custom: wp.array(dtype=wp.float64, ndim=3), cidx: wp.array(dtype=wp.int32),
                elem_mat: wp.array(dtype=wp.int32), p: wp.array(dtype=wp.float64), q: wp.array(dtype=wp.float64)):
    """q += K p (Elementmatrizen, float64), je Knoten gesammelt (ersetzt compute_Ap_kernel mit Atomics)."""
    t = wp.tid()
    nd = ziel[t]
    a0 = wp.float64(0.0)
    a1 = wp.float64(0.0)
    a2 = wp.float64(0.0)
    for x in range(ptr[t], ptr[t + 1]):
        ec = ent[x]
        e = ec // 8
        r0 = (ec - e * 8) * 3
        ci = cidx[e]
        m = elem_mat[e]
        s0 = wp.float64(0.0)
        s1 = wp.float64(0.0)
        s2 = wp.float64(0.0)
        for n in range(8):
            b = elements[e, n] * 3
            for d in range(3):
                v = p[b + d]
                j = n * 3 + d
                if ci != -1:
                    s0 += Ke_custom[ci, r0, j] * v
                    s1 += Ke_custom[ci, r0 + 1, j] * v
                    s2 += Ke_custom[ci, r0 + 2, j] * v
                else:
                    s0 += Ke_std[m, r0, j] * v
                    s1 += Ke_std[m, r0 + 1, j] * v
                    s2 += Ke_std[m, r0 + 2, j] * v
        a0 += s0
        a1 += s1
        a2 += s2
    q[nd * 3 + 0] = q[nd * 3 + 0] + a0
    q[nd * 3 + 1] = q[nd * 3 + 1] + a1
    q[nd * 3 + 2] = q[nd * 3 + 2] + a2


@wp.kernel
def ap_mixed_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                    elements: wp.array(dtype=int, ndim=2), Ke_std: wp.array(dtype=wp.float32, ndim=3),
                    Ke_custom: wp.array(dtype=wp.float32, ndim=3), cidx: wp.array(dtype=wp.int32),
                    elem_mat: wp.array(dtype=wp.int32), p: wp.array(dtype=wp.float64), q: wp.array(dtype=wp.float64)):
    """q += K p mit float32-Elementprodukt und float64-Summe (wie compute_Ap_mixed_kernel: Starrkörper-Translation des
    Elements in float64 abgezogen, bevor auf float32 gerundet wird), je Knoten gesammelt."""
    t = wp.tid()
    nd = ziel[t]
    a0 = wp.float64(0.0)
    a1 = wp.float64(0.0)
    a2 = wp.float64(0.0)
    for x in range(ptr[t], ptr[t + 1]):
        ec = ent[x]
        e = ec // 8
        r0 = (ec - e * 8) * 3
        ci = cidx[e]
        m = elem_mat[e]
        tr = wp.vec3d(wp.float64(0.0), wp.float64(0.0), wp.float64(0.0))
        for n in range(8):
            b = elements[e, n] * 3
            tr += wp.vec3d(p[b + 0], p[b + 1], p[b + 2])
        tr = tr * wp.float64(0.125)
        s0 = wp.float32(0.0)
        s1 = wp.float32(0.0)
        s2 = wp.float32(0.0)
        for n in range(8):
            b = elements[e, n] * 3
            for d in range(3):
                v = wp.float32(p[b + d] - tr[d])
                j = n * 3 + d
                if ci != -1:
                    s0 += Ke_custom[ci, r0, j] * v
                    s1 += Ke_custom[ci, r0 + 1, j] * v
                    s2 += Ke_custom[ci, r0 + 2, j] * v
                else:
                    s0 += Ke_std[m, r0, j] * v
                    s1 += Ke_std[m, r0 + 1, j] * v
                    s2 += Ke_std[m, r0 + 2, j] * v
        a0 += wp.float64(s0)
        a1 += wp.float64(s1)
        a2 += wp.float64(s2)
    q[nd * 3 + 0] = q[nd * 3 + 0] + a0
    q[nd * 3 + 1] = q[nd * 3 + 1] + a1
    q[nd * 3 + 2] = q[nd * 3 + 2] + a2


@wp.kernel
def diag64_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                  Ke_std: wp.array(dtype=wp.float64, ndim=3), Ke_custom: wp.array(dtype=wp.float64, ndim=3),
                  cidx: wp.array(dtype=wp.int32), elem_mat: wp.array(dtype=wp.int32), diag: wp.array(dtype=wp.float64)):
    """diag += Hauptdiagonale der Elementmatrizen (Jacobi-Rückfall), je Knoten gesammelt."""
    t = wp.tid()
    nd = ziel[t]
    for d in range(3):
        s = wp.float64(0.0)
        for x in range(ptr[t], ptr[t + 1]):
            ec = ent[x]
            e = ec // 8
            i = (ec - e * 8) * 3 + d
            ci = cidx[e]
            if ci != -1:
                s += Ke_custom[ci, i, i]
            else:
                s += Ke_std[elem_mat[e], i, i]
        diag[nd * 3 + d] = diag[nd * 3 + d] + s


# ---------------------------------------------------------------------------------------------- Multigrid float32
@wp.kernel
def mg_ap_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                 elements: wp.array(dtype=wp.int32, ndim=2), Ke_std: wp.array(dtype=wp.float32, ndim=3),
                 Ke_custom: wp.array(dtype=wp.float32, ndim=3), custom_idx: wp.array(dtype=wp.int32),
                 elem_mat: wp.array(dtype=wp.int32), proj: wp.array(dtype=wp.mat33), use_proj: int,
                 elem_proj: wp.array(dtype=wp.uint8), p: wp.array(dtype=wp.float32), q: wp.array(dtype=wp.float32)):
    """q += P K P p (wie mg_apply_kernel bis v5.3.57; Projektoren nur bei Elementen mit gelagertem Knoten), je Knoten
    gesammelt."""
    t = wp.tid()
    nd = ziel[t]
    acc = wp.vec3()
    for x in range(ptr[t], ptr[t + 1]):
        ec = ent[x]
        e = ec >> 3
        r0 = (ec & 7) * 3
        ci = custom_idx[e]
        pr = 0
        if use_proj != 0:
            pr = int(elem_proj[e])
        s0 = wp.float32(0.0)
        s1 = wp.float32(0.0)
        s2 = wp.float32(0.0)
        if pr == 0:                                  # Normalfall: ohne Projektoren, Matrix fest je Element
            if ci >= 0:
                for n in range(8):
                    b = elements[e, n] * 3
                    for d in range(3):
                        v = p[b + d]
                        j = n * 3 + d
                        s0 += Ke_custom[ci, r0, j] * v
                        s1 += Ke_custom[ci, r0 + 1, j] * v
                        s2 += Ke_custom[ci, r0 + 2, j] * v
            else:
                m = elem_mat[e]
                for n in range(8):
                    b = elements[e, n] * 3
                    for d in range(3):
                        v = p[b + d]
                        j = n * 3 + d
                        s0 += Ke_std[m, r0, j] * v
                        s1 += Ke_std[m, r0 + 1, j] * v
                        s2 += Ke_std[m, r0 + 2, j] * v
            acc += wp.vec3(s0, s1, s2)
        else:                                        # Element mit gelagertem Knoten: P K P
            m = elem_mat[e]
            for n in range(8):
                node = elements[e, n]
                v3 = proj[node] * wp.vec3(p[node * 3 + 0], p[node * 3 + 1], p[node * 3 + 2])
                for d in range(3):
                    j = n * 3 + d
                    vv = v3[d]
                    if ci >= 0:
                        s0 += Ke_custom[ci, r0, j] * vv
                        s1 += Ke_custom[ci, r0 + 1, j] * vv
                        s2 += Ke_custom[ci, r0 + 2, j] * vv
                    else:
                        s0 += Ke_std[m, r0, j] * vv
                        s1 += Ke_std[m, r0 + 1, j] * vv
                        s2 += Ke_std[m, r0 + 2, j] * vv
            acc += proj[nd] * wp.vec3(s0, s1, s2)
    q[nd * 3 + 0] = q[nd * 3 + 0] + acc[0]
    q[nd * 3 + 1] = q[nd * 3 + 1] + acc[1]
    q[nd * 3 + 2] = q[nd * 3 + 2] + acc[2]


@wp.kernel
def mg_diag_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                   Ke_std: wp.array(dtype=wp.float32, ndim=3), Ke_custom: wp.array(dtype=wp.float32, ndim=3),
                   custom_idx: wp.array(dtype=wp.int32), elem_mat: wp.array(dtype=wp.int32),
                   D: wp.array(dtype=wp.float32, ndim=2)):
    """3x3-Diagonalblöcke der Knoten (unprojiziert), je Knoten gesammelt."""
    t = wp.tid()
    nd = ziel[t]
    for a in range(3):
        for b in range(3):
            s = wp.float32(0.0)
            for x in range(ptr[t], ptr[t + 1]):
                ec = ent[x]
                e = ec // 8
                r0 = (ec - e * 8) * 3
                ci = custom_idx[e]
                if ci >= 0:
                    s += Ke_custom[ci, r0 + a, r0 + b]
                else:
                    s += Ke_std[elem_mat[e], r0 + a, r0 + b]
            D[nd, a * 3 + b] = D[nd, a * 3 + b] + s


@wp.kernel
def mg_restrict_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                       rf: wp.array(dtype=wp.float32), w: wp.array(dtype=wp.float32, ndim=2),
                       rc: wp.array(dtype=wp.float32)):
    """rc += Rᵀ rf, je Grob-Knoten gesammelt (Einträge: feiner Knoten · 8 + Platz)."""
    t = wp.tid()
    cn = ziel[t]
    a = wp.vec3()
    for x in range(ptr[t], ptr[t + 1]):
        fs = ent[x]
        fn = fs // 8
        ws = w[fn, fs - fn * 8]
        a += wp.vec3(ws * rf[fn * 3 + 0], ws * rf[fn * 3 + 1], ws * rf[fn * 3 + 2])
    rc[cn * 3 + 0] = rc[cn * 3 + 0] + a[0]
    rc[cn * 3 + 1] = rc[cn * 3 + 1] + a[1]
    rc[cn * 3 + 2] = rc[cn * 3 + 2] + a[2]


# ---------------------------------------------------------------------------------------------- Federzeilen (16 Knoten)
@wp.kernel
def zeilen_s64_kernel(nodes: wp.array(dtype=wp.int32, ndim=2), w: wp.array(dtype=wp.float64, ndim=2),
                      k: wp.array(dtype=wp.float64), x: wp.array(dtype=wp.float64), s: wp.array(dtype=wp.float64)):
    """s_r = k_r (c_rᵀ x) je Zeile (Schritt 1 von q += k (cᵀx) c)."""
    r = wp.tid()
    kk = k[r]
    acc = wp.float64(0.0)
    if kk != wp.float64(0.0):
        for n in range(16):
            node = nodes[r, n]
            for d in range(3):
                acc += w[r, n * 3 + d] * x[node * 3 + d]
        acc = acc * kk
    s[r] = acc


@wp.kernel
def zeilen_sammeln64_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                            w: wp.array(dtype=wp.float64, ndim=2), s: wp.array(dtype=wp.float64),
                            q: wp.array(dtype=wp.float64)):
    """q_n += Σ s_r c_r,n über die Zeilen am Knoten (Einträge: Zeile · 16 + Platz)."""
    t = wp.tid()
    nd = ziel[t]
    a0 = wp.float64(0.0)
    a1 = wp.float64(0.0)
    a2 = wp.float64(0.0)
    for x in range(ptr[t], ptr[t + 1]):
        rs = ent[x]
        r = rs // 16
        c = s[r]
        if c != wp.float64(0.0):
            b = (rs - r * 16) * 3
            a0 += c * w[r, b + 0]
            a1 += c * w[r, b + 1]
            a2 += c * w[r, b + 2]
    q[nd * 3 + 0] = q[nd * 3 + 0] + a0
    q[nd * 3 + 1] = q[nd * 3 + 1] + a1
    q[nd * 3 + 2] = q[nd * 3 + 2] + a2


@wp.kernel
def zeilen_s32_kernel(nodes: wp.array(dtype=wp.int32, ndim=2), w: wp.array(dtype=wp.float32, ndim=2),
                      k: wp.array(dtype=wp.float32), x: wp.array(dtype=wp.float32), s: wp.array(dtype=wp.float32)):
    r = wp.tid()
    kk = k[r]
    acc = wp.float32(0.0)
    if kk != 0.0:
        for n in range(16):
            node = nodes[r, n]
            for d in range(3):
                acc += w[r, n * 3 + d] * x[node * 3 + d]
        acc = acc * kk
    s[r] = acc


@wp.kernel
def zeilen_sammeln32_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                            w: wp.array(dtype=wp.float32, ndim=2), s: wp.array(dtype=wp.float32),
                            q: wp.array(dtype=wp.float32)):
    t = wp.tid()
    nd = ziel[t]
    a = wp.vec3()
    for x in range(ptr[t], ptr[t + 1]):
        rs = ent[x]
        r = rs // 16
        c = s[r]
        if c != 0.0:
            b = (rs - r * 16) * 3
            a += wp.vec3(c * w[r, b + 0], c * w[r, b + 1], c * w[r, b + 2])
    q[nd * 3 + 0] = q[nd * 3 + 0] + a[0]
    q[nd * 3 + 1] = q[nd * 3 + 1] + a[1]
    q[nd * 3 + 2] = q[nd * 3 + 2] + a[2]


@wp.kernel
def zeilen_block32_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                          w: wp.array(dtype=wp.float32, ndim=2), k: wp.array(dtype=wp.float32),
                          D: wp.array(dtype=wp.float32, ndim=2)):
    """3x3-Block je Knoten += Σ k w_a w_aᵀ (Glätter-Anteil der Zeilen, wie mg_rows_block_kernel)."""
    t = wp.tid()
    nd = ziel[t]
    for a in range(3):
        for b in range(3):
            s = wp.float32(0.0)
            for x in range(ptr[t], ptr[t + 1]):
                rs = ent[x]
                r = rs // 16
                kk = k[r]
                if kk != 0.0:
                    o = (rs - r * 16) * 3
                    s += kk * w[r, o + a] * w[r, o + b]
            D[nd, a * 3 + b] = D[nd, a * 3 + b] + s


# ---------------------------------------------------------------------------------------------- Kontaktpaare (grob)
vec48f = wp.types.vector(length=48, dtype=wp.float32)


@wp.kernel
def paare_beitrag_kernel(pnodes: wp.array(dtype=wp.int32, ndim=2), Kp: wp.array(dtype=wp.float32, ndim=3),
                         x: wp.array(dtype=wp.float32), buf: wp.array(dtype=wp.float32, ndim=2)):
    """buf_p = K_p x_p (48 Werte je Paar, Schritt 1)."""
    p = wp.tid()
    ue = vec48f()
    for n in range(16):
        node = pnodes[p, n]
        for d in range(3):
            ue[n * 3 + d] = x[node * 3 + d]
    for i in range(48):
        s = wp.float32(0.0)
        for j in range(48):
            s += Kp[p, i, j] * ue[j]
        buf[p, i] = s


@wp.kernel
def paare_sammeln_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                         buf: wp.array(dtype=wp.float32, ndim=2), q: wp.array(dtype=wp.float32)):
    t = wp.tid()
    nd = ziel[t]
    a = wp.vec3()
    for x in range(ptr[t], ptr[t + 1]):
        ps = ent[x]
        p = ps // 16
        b = (ps - p * 16) * 3
        a += wp.vec3(buf[p, b + 0], buf[p, b + 1], buf[p, b + 2])
    q[nd * 3 + 0] = q[nd * 3 + 0] + a[0]
    q[nd * 3 + 1] = q[nd * 3 + 1] + a[1]
    q[nd * 3 + 2] = q[nd * 3 + 2] + a[2]


@wp.kernel
def paare_diag_kernel(ziel: wp.array(dtype=wp.int32), ptr: wp.array(dtype=wp.int32), ent: wp.array(dtype=wp.int32),
                      Kp: wp.array(dtype=wp.float32, ndim=3), D: wp.array(dtype=wp.float32, ndim=2)):
    """l1-Jacobi-Anteil der Paare: Diagonale je Freiheitsgrad += Σ_j |K_ij| (wie mg_pairs_diag_kernel)."""
    t = wp.tid()
    nd = ziel[t]
    for a in range(3):
        s = wp.float32(0.0)
        for x in range(ptr[t], ptr[t + 1]):
            ps = ent[x]
            p = ps // 16
            i = (ps - p * 16) * 3 + a
            for j in range(48):
                s += wp.abs(Kp[p, i, j])
        D[nd, a * 4] = D[nd, a * 4] + s


# ---------------------------------------------------------------------------------------------- Segmentsummen
class Segmente:
    """Summen über Einträge je Segment in fester Reihenfolge: Einträge nach Segment geordnet (stabil), Blöcke fester Länge
    innerhalb eines Segments; Teilsumme je Block, dann je Segment die Blöcke der Reihe nach."""

    def __init__(self, seg, n_seg, block=256):
        seg = np.asarray(seg, dtype=np.int64)
        order = np.argsort(seg, kind="stable")
        s_sorted = seg[order]
        start = np.searchsorted(s_sorted, np.arange(n_seg + 1))
        ba, be, bptr = [], [], [0]
        for g in range(n_seg):
            a_, e_ = int(start[g]), int(start[g + 1])
            for b_ in range(a_, e_, block):
                ba.append(b_)
                be.append(min(b_ + block, e_))
            bptr.append(len(ba))
        self.n_seg = n_seg
        self.n_blocks = len(ba)
        self.perm = wp.array(order.astype(np.int32) if len(order) else np.zeros(1, np.int32), dtype=wp.int32)
        self.ba = wp.array(np.asarray(ba or [0], dtype=np.int32), dtype=wp.int32)
        self.be = wp.array(np.asarray(be or [0], dtype=np.int32), dtype=wp.int32)
        self.bptr = wp.array(np.asarray(bptr, dtype=np.int32), dtype=wp.int32)


@wp.kernel
def block_summe_kernel(vals: wp.array(dtype=wp.float64, ndim=2), perm: wp.array(dtype=wp.int32),
                       ba: wp.array(dtype=wp.int32), be: wp.array(dtype=wp.int32), part: wp.array(dtype=wp.float64, ndim=2)):
    b, j = wp.tid()
    s = wp.float64(0.0)
    for i in range(ba[b], be[b]):
        s += vals[perm[i], j]
    part[b, j] = s


@wp.kernel
def segment_summe_kernel(part: wp.array(dtype=wp.float64, ndim=2), bptr: wp.array(dtype=wp.int32),
                         out: wp.array(dtype=wp.float64), off: int):
    """out[off + g · m + j] = Σ der Blöcke des Segments g (m Spalten)."""
    g, j = wp.tid()
    s = wp.float64(0.0)
    for b in range(bptr[g], bptr[g + 1]):
        s += part[b, j]
    out[off + g * part.shape[1] + j] = s


def segment_summen(seg_, vals, out, off=0, part=None):
    """out[off + g·m + j] = Σ_{i im Segment g} vals[i, j] (vals (n, m) float64 auf der GPU) in fester Reihenfolge."""
    m = vals.shape[1]
    if seg_.n_seg == 0:
        return
    if part is None or part.shape[0] < max(seg_.n_blocks, 1) or part.shape[1] != m:
        part = wp.zeros((max(seg_.n_blocks, 1), m), dtype=wp.float64)
    if seg_.n_blocks:
        wp.launch(block_summe_kernel, dim=(seg_.n_blocks, m), inputs=[vals, seg_.perm, seg_.ba, seg_.be, part])
    else:
        part.zero_()
    wp.launch(segment_summe_kernel, dim=(seg_.n_seg, m), inputs=[part, seg_.bptr, out, off])
    return part


@wp.kernel
def lager_werte_kernel(t: wp.array(dtype=wp.float64), idx: wp.array(dtype=wp.int32), proj: wp.array(dtype=wp.mat33d),
                       vals: wp.array(dtype=wp.float64, ndim=2)):
    """Gesperrter Anteil R = (I − P) t am projizierten Knoten: Spalten R (0–2), nur positive (3–5), nur negative (6–8)."""
    i = wp.tid()
    n = idx[i]
    t3 = wp.vec3d(t[n * 3 + 0], t[n * 3 + 1], t[n * 3 + 2])
    r = t3 - proj[i] * t3
    for k in range(3):
        rk = r[k]
        vals[i, k] = rk
        if rk > wp.float64(0.0):
            vals[i, 3 + k] = rk
            vals[i, 6 + k] = wp.float64(0.0)
        else:
            vals[i, 3 + k] = wp.float64(0.0)
            vals[i, 6 + k] = rk


class BauteilSummen:
    """Kräftebilanz je Bauteil (OP1/SP1 M3) in fester Reihenfolge: Σ t, Σ R, Σ max(R, 0), Σ min(R, 0) mit R = (I − P) t an
    den projizierten Knoten. Ersetzt bereich_summe_kernel / bauteil_summe_kernel / bauteil_lager_kernel (Atomics)."""

    def __init__(self, node_part, n_teile):
        self.part = np.asarray(node_part, dtype=np.int64)
        self.n_teile = int(n_teile)
        self.n_kn = len(self.part)
        self.seg_t = Segmente(self.part, self.n_teile)
        self.out_t = wp.zeros(self.n_teile * 3, dtype=wp.float64)
        self.out_l = wp.zeros(self.n_teile * 9, dtype=wp.float64)
        self._lager = None                         # (idx-Feld, Segmente, Werte-Feld)
        self._part_buf = None

    def rechne(self, v_gpu, idx_gpu=None, proj_gpu=None):
        """v_gpu: Knotenvektor (3 n) float64; idx_gpu/proj_gpu: projizierte Knoten und ihre Projektoren (oder None)."""
        self._part_buf = segment_summen(self.seg_t, v_gpu.reshape((self.n_kn, 3)), self.out_t, 0, self._part_buf)
        s_ = self.out_t.numpy().reshape(self.n_teile, 3)
        z_ = np.zeros((self.n_teile, 3))
        if idx_gpu is None or idx_gpu.shape[0] == 0:
            return s_, z_, z_.copy(), z_.copy()
        n_ = idx_gpu.shape[0]
        if self._lager is None or self._lager[0] is not idx_gpu:
            self._lager = (idx_gpu, Segmente(self.part[idx_gpu.numpy()], self.n_teile),
                           wp.empty((n_, 9), dtype=wp.float64))
        _, seg_l, vals = self._lager
        wp.launch(lager_werte_kernel, dim=n_, inputs=[v_gpu, idx_gpu, proj_gpu, vals])
        segment_summen(seg_l, vals, self.out_l)
        L = self.out_l.numpy().reshape(self.n_teile, 3, 3)
        return s_, L[:, 0, :].copy(), L[:, 1, :].copy(), L[:, 2, :].copy()


# ---------------------------------------------------------------------------------------------- bequeme Aufrufe
_ZEILEN_PLAENE = []               # (nodes-Feld, Plan) der zuletzt benutzten Zeilenstrukturen (Kontakt, Lager-Federn)


def zeilen_plan(nodes_gpu):
    """Sammelplan zu einem (R, 16)-Knotenfeld der Federzeilen (gemerkt, solange das Feld lebt; höchstens 6 Einträge)."""
    for a_, p_ in _ZEILEN_PLAENE:
        if a_ is nodes_gpu:
            return p_
    p_ = Plan(nodes_gpu.numpy())
    _ZEILEN_PLAENE.insert(0, (nodes_gpu, p_))
    del _ZEILEN_PLAENE[6:]
    return p_


def zeilen_anwenden64(nodes_gpu, w_gpu, k_gpu, x, q, s_buf=None):
    """q += Σ_r k_r (c_rᵀ x) c_r in fester Reihenfolge (ersetzt rows_apply_kernel)."""
    R = nodes_gpu.shape[0]
    if R == 0:
        return
    pl = zeilen_plan(nodes_gpu)
    s = s_buf if s_buf is not None and s_buf.shape[0] >= R else wp.empty(R, dtype=wp.float64)
    wp.launch(zeilen_s64_kernel, dim=R, inputs=[nodes_gpu, w_gpu, k_gpu, x, s])
    wp.launch(zeilen_sammeln64_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, w_gpu, s, q])


def zeilen_verteilen64(nodes_gpu, w_gpu, coef_gpu, f):
    """f += Σ_r coef_r c_r in fester Reihenfolge (ersetzt rows_scatter_kernel)."""
    if nodes_gpu.shape[0] == 0:
        return
    pl = zeilen_plan(nodes_gpu)
    wp.launch(zeilen_sammeln64_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, w_gpu, coef_gpu, f])


def element_plan(elements_np):
    """Sammelplan Knoten ← (Element, Ecke) für (ne, 8)-Elementfelder."""
    return Plan(np.asarray(elements_np).reshape(-1, 8))
