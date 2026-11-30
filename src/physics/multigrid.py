"""
Geometrisches Multigrid (GMG) als Vorkonditionierer für den PCG-Solver auf regulären Voxelgittern.

Aufbau:
  * Hierarchie: je 2x2x2 Voxel einer Ebene bilden ein Voxel der nächstgröberen Ebene.
  * Prolongation R: trilineare Interpolation (exakt die Formfunktionen des HEXA8-Elements).
  * Grobgitter-Operator: Galerkin A_c = R^T A_f R, elementweise berechnet:
        Ke_c = sum_{Kinder s} T_s^T (P_s Ke_s P_s) T_s
    Dadurch fließen Cut-Cells, Teilfüllungen und Lager-Projektionen P exakt in die groben Ebenen ein.
    Voll gefüllte, unbeschränkte Grob-Elemente teilen sich EINE Standardmatrix (wie auf Ebene 0),
    nur Rand-Elemente bekommen eine eigene Matrix → Speicherbedarf ~ Oberfläche, nicht Volumen.
  * Glätter: gedämpftes Block-Jacobi (3x3 Knotenblöcke, pseudo-invertiert → gesperrte Richtungen = 0).
  * Gröbste Ebene: dichte Pseudo-Inverse (direkter Löser).
  * Alles in float32 – ein Vorkonditionierer braucht keine volle Genauigkeit, der äußere PCG
    rechnet weiterhin in float64 und bestimmt die Endgenauigkeit.

Der V-Zyklus ist symmetrisch (gleiche Anzahl Vor-/Nachglättungen, lineare Operationen) und damit
als PCG-Vorkonditionierer zulässig.
"""
import time
import numpy as np
import warp as wp
from scipy.linalg import lapack as _lapack
try:
    from src.physics import sammeln as SM
except ImportError:
    from physics import sammeln as SM

# FEM-HEXA8 Eckenreihenfolge (identisch zur Element-Knotenreihenfolge im Solver)
CORNERS = np.array([
    [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
    [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]
], dtype=np.int64)


def _child_weights():
    """W[s, m, a]: Gewicht von Grob-Knoten a für Knoten m des Kind-Elements im Oktanten s."""
    W = np.zeros((8, 8, 8), dtype=np.float64)
    for s in range(8):
        for m in range(8):
            pos = (CORNERS[s] + CORNERS[m]) / 2.0
            for a in range(8):
                W[s, m, a] = np.prod(1.0 - np.abs(pos - CORNERS[a]))
    return W


CHILD_W = _child_weights()
CHILD_WT = np.ascontiguousarray(CHILD_W.transpose(0, 2, 1))     # ŵ_a = Σ_m CHILD_W[s, m, a] w_m als Matrixprodukt (SP1)


def galerkin_standard(Ke_child):
    """Grobe Standardmatrix aus 8 vollen, unbeschränkten Standard-Kindern."""
    Kc = np.zeros((24, 24), dtype=np.float64)
    for s in range(8):
        T = np.kron(CHILD_W[s], np.eye(3))  # (24 Kind-DOF, 24 Grob-DOF)
        Kc += T.T @ Ke_child @ T
    return Kc


vec24f = wp.types.vector(length=24, dtype=wp.float32)


# ----------------------------------------------------------------------------------------------
# Kernels (float32)
# ----------------------------------------------------------------------------------------------
@wp.kernel
def mg_pinv_blocks_kernel(
    D: wp.array(dtype=wp.float32, ndim=2),
    proj: wp.array(dtype=wp.mat33),
    use_proj: int,
    Dinv: wp.array(dtype=wp.mat33),
):
    """Dinv = pinv(P D P). Gesperrte (und leere) Richtungen bekommen 0."""
    tid = wp.tid()
    M = wp.mat33(D[tid, 0], D[tid, 1], D[tid, 2],
                 D[tid, 3], D[tid, 4], D[tid, 5],
                 D[tid, 6], D[tid, 7], D[tid, 8])
    if use_proj != 0:
        P = proj[tid]
        M = P * M * P
    Q = wp.mat33()
    ev = wp.vec3()
    wp.eig3(M, Q, ev)
    emax = wp.max(wp.abs(ev[0]), wp.max(wp.abs(ev[1]), wp.abs(ev[2])))
    inv = wp.mat33(0.0)
    if emax > 0.0:
        for i in range(3):
            if ev[i] > 1.0e-5 * emax:
                v = wp.vec3(Q[0, i], Q[1, i], Q[2, i])
                inv += wp.outer(v, v) / ev[i]
    Dinv[tid] = inv


@wp.kernel
def mg_first_smooth_kernel(b: wp.array(dtype=wp.float32), Dinv: wp.array(dtype=wp.mat33),
                           omega: wp.float32, x: wp.array(dtype=wp.float32)):
    """x = omega * Dinv * b (erste Jacobi-Sweep ab x = 0, spart eine Operator-Anwendung)."""
    tid = wp.tid()
    v = Dinv[tid] * wp.vec3(b[tid * 3 + 0], b[tid * 3 + 1], b[tid * 3 + 2])
    x[tid * 3 + 0] = omega * v[0]
    x[tid * 3 + 1] = omega * v[1]
    x[tid * 3 + 2] = omega * v[2]


@wp.kernel
def mg_smooth_kernel(b: wp.array(dtype=wp.float32), q: wp.array(dtype=wp.float32),
                     Dinv: wp.array(dtype=wp.mat33), omega: wp.float32, x: wp.array(dtype=wp.float32)):
    """x += omega * Dinv * (b - A x), mit q = A x."""
    tid = wp.tid()
    r = wp.vec3(b[tid * 3 + 0] - q[tid * 3 + 0], b[tid * 3 + 1] - q[tid * 3 + 1], b[tid * 3 + 2] - q[tid * 3 + 2])
    v = Dinv[tid] * r
    x[tid * 3 + 0] += omega * v[0]
    x[tid * 3 + 1] += omega * v[1]
    x[tid * 3 + 2] += omega * v[2]


@wp.kernel
def mg_scale_kernel(y: wp.array(dtype=wp.float32), s: wp.float32, x: wp.array(dtype=wp.float32)):
    """x = s * y"""
    tid = wp.tid()
    x[tid] = s * y[tid]


@wp.kernel
def mg_prolong_build_kernel(fine_ijk: wp.array(dtype=wp.vec3i), table: wp.array(dtype=wp.int32), c_lo: wp.vec3i,
                            c_dims: wp.vec3i, ids: wp.array(dtype=wp.int32, ndim=2),
                            wts: wp.array(dtype=wp.float32, ndim=2)):
    """Prolongation je feinem Knoten: Grob-Knoten floor/ceil(i/2) je Achse über die dichte Index-Tabelle.
    Ecke s (HEXA8-Reihenfolge wie CORNERS) nur, wenn ihr Offset 1 auf ungeraden Koordinaten liegt; Gewicht 0,5^(#ungerade)."""
    n = wp.tid()
    f = fine_ijk[n]
    lx = f[0] // 2
    ly = f[1] // 2
    lz = f[2] // 2
    ox = f[0] - 2 * lx
    oy = f[1] - 2 * ly
    oz = f[2] - 2 * lz
    w = wp.float32(1.0)
    if ox == 1:
        w = w * wp.float32(0.5)
    if oy == 1:
        w = w * wp.float32(0.5)
    if oz == 1:
        w = w * wp.float32(0.5)
    for s in range(8):
        # CORNERS (FEM-HEXA8): (0,0,0) (1,0,0) (1,1,0) (0,1,0) (0,0,1) (1,0,1) (1,1,1) (0,1,1)
        dx = 0
        dy = 0
        dz = 0
        if s == 1 or s == 2 or s == 5 or s == 6:
            dx = 1
        if s == 2 or s == 3 or s == 6 or s == 7:
            dy = 1
        if s >= 4:
            dz = 1
        ids[n, s] = -1
        wts[n, s] = wp.float32(0.0)
        if (dx == 1 and ox == 0) or (dy == 1 and oy == 0) or (dz == 1 and oz == 0):
            continue
        rx = lx + dx - c_lo[0]
        ry = ly + dy - c_lo[1]
        rz = lz + dz - c_lo[2]
        if rx < 0 or ry < 0 or rz < 0 or rx >= c_dims[0] or ry >= c_dims[1] or rz >= c_dims[2]:
            continue
        c = table[(rx * c_dims[1] + ry) * c_dims[2] + rz]
        if c >= 0:
            ids[n, s] = c
            wts[n, s] = w


@wp.kernel
def mg_cheb_init_kernel(b: wp.array(dtype=wp.float32), q: wp.array(dtype=wp.float32), use_q: int,
                        Dinv: wp.array(dtype=wp.mat33), inv_theta: wp.float32,
                        r: wp.array(dtype=wp.float32), d: wp.array(dtype=wp.float32)):
    """Chebyshev-Start: r = Dinv (b - q) (q = A x, bei x = 0 ohne q), d = r / theta."""
    tid = wp.tid()
    v = wp.vec3(b[tid * 3 + 0], b[tid * 3 + 1], b[tid * 3 + 2])
    if use_q != 0:
        v = v - wp.vec3(q[tid * 3 + 0], q[tid * 3 + 1], q[tid * 3 + 2])
    z = Dinv[tid] * v
    for c in range(3):
        r[tid * 3 + c] = z[c]
        d[tid * 3 + c] = z[c] * inv_theta


@wp.kernel
def mg_cheb_step_kernel(q: wp.array(dtype=wp.float32), Dinv: wp.array(dtype=wp.mat33), a: wp.float32,
                        bb: wp.float32, x: wp.array(dtype=wp.float32), r: wp.array(dtype=wp.float32),
                        d: wp.array(dtype=wp.float32)):
    """Chebyshev-Schritt mit q = A d:  x += d ; r -= Dinv q ; d = a d + bb r."""
    tid = wp.tid()
    z = Dinv[tid] * wp.vec3(q[tid * 3 + 0], q[tid * 3 + 1], q[tid * 3 + 2])
    for c in range(3):
        x[tid * 3 + c] += d[tid * 3 + c]
        rn = r[tid * 3 + c] - z[c]
        r[tid * 3 + c] = rn
        d[tid * 3 + c] = a * d[tid * 3 + c] + bb * rn


@wp.kernel
def mg_axpy_kernel(a: wp.float32, x: wp.array(dtype=wp.float32), y: wp.array(dtype=wp.float32)):
    """y += a x"""
    tid = wp.tid()
    y[tid] += a * x[tid]


@wp.kernel
def mg_xpay_kernel(x: wp.array(dtype=wp.float32), a: wp.float32, y: wp.array(dtype=wp.float32)):
    """y = x + a y"""
    tid = wp.tid()
    y[tid] = x[tid] + a * y[tid]


# Lanczos ohne Synchronisierung je Schritt (KS7): die Skalare bleiben auf der GPU, Abbruch über ein Merkmal st[0];
# st = [aktiv, rz (float64 des float32-Skalarprodukts), Zahl alpha, Zahl beta]. Rechnung wie vorher in Python: float64-Division
# der float32-Skalarprodukte, für die Vektoroperationen auf float32 gerundet.
@wp.kernel
def mg_lanczos_start_kernel(rz: wp.array(dtype=wp.float32), st: wp.array(dtype=wp.float64)):
    r = wp.float64(rz[0])
    st[0] = wp.float64(0.0)
    if r > wp.float64(0.0):
        st[0] = wp.float64(1.0)
    st[1] = r
    st[2] = wp.float64(0.0)
    st[3] = wp.float64(0.0)


@wp.kernel
def mg_lanczos_alpha_kernel(pq: wp.array(dtype=wp.float32), st: wp.array(dtype=wp.float64),
                            alphas: wp.array(dtype=wp.float64), i: int, a32: wp.array(dtype=wp.float32)):
    a32[0] = wp.float32(0.0)
    if st[0] > wp.float64(0.5):
        p_ = wp.float64(pq[0])
        if p_ > wp.float64(0.0):
            a = st[1] / p_
            alphas[i] = a
            st[2] = st[2] + wp.float64(1.0)
            a32[0] = wp.float32(a)
        else:
            st[0] = wp.float64(0.0)


@wp.kernel
def mg_lanczos_beta_kernel(rz: wp.array(dtype=wp.float32), st: wp.array(dtype=wp.float64),
                           betas: wp.array(dtype=wp.float64), i: int, b32: wp.array(dtype=wp.float32)):
    b32[0] = wp.float32(0.0)
    if st[0] > wp.float64(0.5):
        r = wp.float64(rz[0])
        if r > wp.float64(0.0):
            b = r / st[1]
            betas[i] = b
            st[3] = st[3] + wp.float64(1.0)
            st[1] = r
            b32[0] = wp.float32(b)
        else:
            st[0] = wp.float64(0.0)


@wp.kernel
def mg_axpy_dev_kernel(a: wp.array(dtype=wp.float32), vz: wp.float32, x: wp.array(dtype=wp.float32),
                       y: wp.array(dtype=wp.float32)):
    """y += (vz·a[0]) x (vz = ±1, Skalar auf der GPU)"""
    tid = wp.tid()
    y[tid] += (vz * a[0]) * x[tid]


@wp.kernel
def mg_xpay_dev_kernel(x: wp.array(dtype=wp.float32), a: wp.array(dtype=wp.float32), y: wp.array(dtype=wp.float32)):
    """y = x + a[0] y (Skalar auf der GPU)"""
    tid = wp.tid()
    y[tid] = x[tid] + a[0] * y[tid]


@wp.kernel
def mg_residual_kernel(b: wp.array(dtype=wp.float32), q: wp.array(dtype=wp.float32), r: wp.array(dtype=wp.float32)):
    tid = wp.tid()
    r[tid] = b[tid] - q[tid]


@wp.kernel
def mg_prolong_add_kernel(xc: wp.array(dtype=wp.float32), ids: wp.array(dtype=wp.int32, ndim=2),
                          w: wp.array(dtype=wp.float32, ndim=2), proj: wp.array(dtype=wp.mat33),
                          use_proj: int, xf: wp.array(dtype=wp.float32)):
    """xf += P R xc."""
    fn = wp.tid()
    c = wp.vec3()
    for s in range(8):
        cn = ids[fn, s]
        if cn >= 0:
            ws = w[fn, s]
            c += ws * wp.vec3(xc[cn * 3 + 0], xc[cn * 3 + 1], xc[cn * 3 + 2])
    if use_proj != 0:
        c = proj[fn] * c
    xf[fn * 3 + 0] += c[0]
    xf[fn * 3 + 1] += c[1]
    xf[fn * 3 + 2] += c[2]


@wp.kernel
def mg_dense_matvec_kernel(A: wp.array(dtype=wp.float32, ndim=2), b: wp.array(dtype=wp.float32),
                           x: wp.array(dtype=wp.float32)):
    i = wp.tid()
    s = wp.float32(0.0)
    for j in range(A.shape[1]):
        s += A[i, j] * b[j]
    x[i] = s


@wp.kernel
def mg_galerkin_kernel(
    children: wp.array(dtype=wp.int32, ndim=2),     # (n_coarse_custom, 8) Kind-Element je Oktant, -1 = leer
    Ke_std: wp.array(dtype=wp.float32, ndim=3),      # Kind-Ebene, je Werkstoff
    Ke_custom: wp.array(dtype=wp.float32, ndim=3),   # Kind-Ebene
    custom_idx: wp.array(dtype=wp.int32),            # Kind-Ebene
    elem_mat: wp.array(dtype=wp.int32),              # Kind-Ebene
    elements: wp.array(dtype=wp.int32, ndim=2),      # Kind-Ebene (für Knoten-Projektoren)
    proj: wp.array(dtype=wp.mat33),
    use_proj: int,
    W: wp.array(dtype=wp.float32, ndim=3),           # (8 Oktanten, 8 Kind-Knoten, 8 Grob-Knoten)
    Kc: wp.array(dtype=wp.float32, ndim=3),          # Ausgabe (n_coarse_custom, 24, 24)
    n8: int,                                         # = 8, als Laufzeitwert → Warp entrollt die Schleifen nicht
):
    """Ein Thread pro (Grob-Element, Knotenpaar a, b): 3x3-Block von sum_s T_s^T (P K_s P) T_s."""
    tid = wp.tid()
    ce = tid // 64
    a = (tid // 8) % 8
    b = tid % 8
    blk = wp.mat33(0.0)
    for s in range(n8):
        child = children[ce, s]
        if child >= 0:
            cidx = custom_idx[child]
            mat = elem_mat[child]
            for m in range(n8):
                wma = W[s, m, a]
                if wma != 0.0:
                    for n in range(n8):
                        wnb = W[s, n, b]
                        if wnb != 0.0:
                            K = wp.mat33()
                            for i in range(3):
                                for j in range(3):
                                    if cidx >= 0:
                                        K[i, j] = Ke_custom[cidx, m * 3 + i, n * 3 + j]
                                    else:
                                        K[i, j] = Ke_std[mat, m * 3 + i, n * 3 + j]
                            if use_proj != 0:
                                K = proj[elements[child, m]] * K * proj[elements[child, n]]
                            blk += (wma * wnb) * K
    for i in range(3):
        for j in range(3):
            Kc[ce, a * 3 + i, b * 3 + j] = blk[i, j]


# ----------------------------------------------------------------------------------------------
# Kontakt-Kopplung (siehe contact.py)
#   Ebene 0: "Kontaktzeilen" r mit 16 Knoten (8 je Seite) und Gewichten w_r (48), Steifigkeit k_r:
#            Beitrag k_r w_r w_rᵀ (Rang 1). Gewichte bereits mit den Knoten-Projektoren P multipliziert.
#   Ebene ≥ 1: "Kontaktpaare" = Paar aus Grob-Element Seite A und Seite B mit voller 48x48-Matrix
#            (Galerkin: Σ T_sᵀ K T_s, T = trilineare Interpolation je Seite) – viele Zeilen fallen zusammen.
# ----------------------------------------------------------------------------------------------
vec48f = wp.types.vector(length=48, dtype=wp.float32)


@wp.kernel
def mg_pairs_from_rows_kernel(start: wp.array(dtype=wp.int32), order: wp.array(dtype=wp.int32),
                              what: wp.array(dtype=wp.float32, ndim=2), k: wp.array(dtype=wp.float32),
                              Kp: wp.array(dtype=wp.float32, ndim=3)):
    """Ebene 1: Kp[p] = Σ_{Zeilen r im Paar p} k_r ŵ_r ŵ_rᵀ (ŵ = auf die Grob-Elemente übertragene Gewichte)."""
    tid = wp.tid()
    p = tid // 2304
    ij = tid - p * 2304
    i = ij // 48
    j = ij - i * 48
    s = wp.float32(0.0)
    for t in range(start[p], start[p + 1]):
        r = order[t]
        s += k[r] * what[r, i] * what[r, j]
    Kp[p, i, j] = s


@wp.kernel
def mg_pairs_coarsen_kernel(start: wp.array(dtype=wp.int32), order: wp.array(dtype=wp.int32),
                            sA: wp.array(dtype=wp.int32), sB: wp.array(dtype=wp.int32),
                            Kf: wp.array(dtype=wp.float32, ndim=3), W: wp.array(dtype=wp.float32, ndim=3),
                            Kc: wp.array(dtype=wp.float32, ndim=3), n8: int):
    """Grob-Paar = Σ Tᵀ K_fein T über seine feinen Paare (T je Seite: CHILD_W des Oktanten)."""
    tid = wp.tid()
    cp = tid // 2304
    ij = tid - cp * 2304
    i = ij // 48
    j = ij - i * 48
    side_i = i // 24
    a = (i - side_i * 24) // 3
    di = i % 3
    side_j = j // 24
    b = (j - side_j * 24) // 3
    dj = j % 3
    s = wp.float32(0.0)
    for t in range(start[cp], start[cp + 1]):
        f = order[t]
        oi = sA[f]
        if side_i == 1:
            oi = sB[f]
        oj = sA[f]
        if side_j == 1:
            oj = sB[f]
        for m in range(n8):
            wm = W[oi, m, a]
            if wm != 0.0:
                for n in range(n8):
                    wn = W[oj, n, b]
                    if wn != 0.0:
                        s += wm * wn * Kf[f, side_i * 24 + m * 3 + di, side_j * 24 + n * 3 + dj]
    Kc[cp, i, j] = s


# ----------------------------------------------------------------------------------------------
# Hierarchie
# ----------------------------------------------------------------------------------------------
class _Level:
    pass


# Glätter: Chebyshev-Polynom in D^-1 A (Jacobi-vorkonditioniert) vom Grad CHEB_DEGREE, gedämpft wird das Intervall
# [lambda_max / CHEB_RATIO, lambda_max]. Gegenüber gedämpftem Jacobi (omega fest je Ebene) gemessen an Messhalterung 2,6 Mio.
# Voxel: 91–97 -> 49 PCG-Iterationen bei etwa gleicher Arbeit je Iteration; vor allem braucht er kein fein abgestimmtes
# omega (Jacobi: 1 % mehr omega -> bis 30 % mehr Iterationen) und ist robust gegen eine Überschätzung von lambda_max.
# lambda_max(D^-1 A) aus LANCZOS_STEPS Lanczos-Schritten (Jacobi-vorkonditionierter CG auf Zufallsvektor) mal
# LAMBDA_SAFETY. Vorher: 15 Schritte Potenzmethode – unterschätzten bei Messhalterung lambda_max um 25 % (3,1 statt >= 3,98),
# omega * lambda lag dann bei 2,17 > 2 (Jacobi instabil, Iterationszahl schwankte je nach Knotennummerierung 84–139).
CHEB_DEGREE = 4
CHEB_RATIO = 10.0
LANCZOS_STEPS = 20
# SP1 (M4): Neuschätzung nach jedem Kontaktwechsel mit 10 statt 20 Schritten (P18: 764 Aufrufe 19,2 → 9,1 s; P18 mit
# Reibung R_z +0,035 %, R_x −0,05 %, Iterationen 727 → 712; Doku 27 § 5.14)
LANCZOS_STEPS_KONTAKT = 10
LAMBDA_SAFETY = 1.1
# Gedämpftes Jacobi nur noch für die gröbste Ebene ohne direkten Löser: omega = min(0,6, OMEGA_LAMBDA / lambda_max)
# (stabil für omega * lambda_max < 2; lambda_max wächst mit nu: 2,8 bei 0,3 -> 4,5 bei 0,49).
OMEGA_LAMBDA = 1.7
POWER_ITERS = 15            # Potenzmethode _lambda_max (nur noch zur unabhängigen Kontrolle in den Tests)


def _key(ijk):
    """Eindeutiger int64-Schlüssel für Gitterkoordinaten (je 21 Bit, Offset gegen Negative)."""
    ijk = np.asarray(ijk, dtype=np.int64) + (1 << 20)
    return (ijk[..., 0] << 42) | (ijk[..., 1] << 21) | ijk[..., 2]


@wp.kernel
def mg_unique_flag_kernel(skey: wp.array(dtype=wp.uint64), flag: wp.array(dtype=wp.int32)):
    r = wp.tid()
    if r == 0:
        flag[r] = 1
    elif skey[r] != skey[r - 1]:
        flag[r] = 1
    else:
        flag[r] = 0


@wp.kernel
def mg_unique_scatter_kernel(skey: wp.array(dtype=wp.uint64), sidx: wp.array(dtype=wp.int32), flag: wp.array(dtype=wp.int32),
                             gid: wp.array(dtype=wp.int32), ukey: wp.array(dtype=wp.uint64), inv: wp.array(dtype=wp.int32)):
    r = wp.tid()
    g = gid[r] - 1                          # inklusiver Scan der Marken: Gruppennummer 1-basiert
    if flag[r] != 0:
        ukey[g] = skey[r]
    inv[sidx[r]] = g


UNIQUE_GPU_MIN = 200_000


def _unique_inverse(keys):
    """np.unique(keys, return_inverse=True) für nichtnegative int64-Schlüssel, ab UNIQUE_GPU_MIN Einträgen auf der GPU
    (Radixsortierung wie voxelizer_gpu.build_cells): eindeutige Schlüssel aufsteigend, Gruppe je Eintrag. Ergebnis identisch."""
    keys = np.asarray(keys)
    n = len(keys)
    if n < UNIQUE_GPU_MIN or n >= 2 ** 31 or keys.min() < 0:
        return np.unique(keys, return_inverse=True)
    k = wp.array(np.ascontiguousarray(keys, dtype=np.uint64), dtype=wp.uint64, device=wp.get_device())
    skey = wp.zeros(2 * n, dtype=wp.uint64)
    sidx = wp.zeros(2 * n, dtype=wp.int32)
    wp.copy(skey, k, count=n)
    wp.launch(mg_iota_kernel, dim=n, inputs=[sidx])
    del k
    wp.utils.radix_sort_pairs(skey, sidx, n)
    flag = wp.zeros(n, dtype=wp.int32)
    wp.launch(mg_unique_flag_kernel, dim=n, inputs=[skey, flag])
    gid = wp.zeros(n, dtype=wp.int32)
    wp.utils.array_scan(flag, gid, inclusive=True)
    n_u = int(gid.numpy()[n - 1])
    ukey = wp.zeros(n_u, dtype=wp.uint64)
    inv = wp.zeros(n, dtype=wp.int32)
    wp.launch(mg_unique_scatter_kernel, dim=n, inputs=[skey, sidx, flag, gid, ukey, inv])
    return ukey.numpy().astype(np.int64), inv.numpy().astype(np.int64)


@wp.kernel
def mg_iota_kernel(a: wp.array(dtype=wp.int32)):
    t = wp.tid()
    a[t] = t


def _group(keys):
    """Gruppierung: (eindeutige Schlüssel, Gruppe je Eintrag, Einträge nach Gruppe sortiert, Startindizes)."""
    ukeys, grp = np.unique(keys, return_inverse=True)
    order = np.argsort(grp, kind="stable").astype(np.int32)
    start = np.zeros(len(ukeys) + 1, dtype=np.int32)
    np.cumsum(np.bincount(grp, minlength=len(ukeys)), out=start[1:])
    return ukeys, grp, order, start


_BLAS_STEUERUNG = []      # threadpoolctl.ThreadpoolController (einmal gebaut) bzw. None ohne threadpoolctl


def _wenige_threads():
    """BLAS auf 4 Threads begrenzen (Kontextmanager) für die kleinen dichten Matrizen der gröbsten Ebene; ohne threadpoolctl
    unverändert. Mit allen 16 Threads (OpenBLAS, i7-11800H) dauerten Cholesky + Inverse bei 576 DOF 0,76 s statt 0,021 s –
    das lief bei Kontakt in jedem update_contact (Schnapphaken P18 im Programm 196 s statt 65 s, Doku 33 „KS7“); Eigenzerlegung
    792 DOF 0,10 s bei 16, 0,06 s bei 4 Threads."""
    if not _BLAS_STEUERUNG:
        try:
            from threadpoolctl import ThreadpoolController
            _BLAS_STEUERUNG.append(ThreadpoolController())     # Bibliothekssuche einmal (je Aufruf ≈ 20 ms unter Windows)
        except ImportError:
            _BLAS_STEUERUNG.append(None)
    if _BLAS_STEUERUNG[0] is None:
        import contextlib
        return contextlib.nullcontext()
    return _BLAS_STEUERUNG[0].limit(limits=4, user_api="blas")


class GeometricMultigrid:
    def __init__(self, elements, node_ijk, Ke_std, Ke_custom, custom_idx, proj, node_active,
                 omega=0.6, coarse_dofs=1500, max_levels=12, verbose=True, elem_mat=None, elements_gpu=None, plan0=None):
        """
        elements    : (ne, 8) int  Knoten je Element (FEM-HEXA8-Reihenfolge)
        node_ijk    : (nn, 3) int  ganzzahlige Gitterkoordinaten der Knoten (Baugruppen: je Bauteil verschoben,
                                   siehe voxelizer.virtual_ijk – Bauteile werden so nie zusammengelegt)
        Ke_std      : (24, 24) oder (n_mat, 24, 24) Standard-Elementmatrix je Werkstoff
        Ke_custom   : (nc, 24, 24) Cut-Cell-Matrizen, custom_idx (ne,) → Index oder -1
        proj        : (nn, 3, 3)   Knoten-Projektoren P (I = frei, 0 = fest, I - n n^T = gleitend)
        node_active : (nn,) bool   Knoten, deren Projektor != I ist (macht Grob-Elemente "custom")
        elem_mat    : (ne,) int    Werkstoff-Index je Element (Standard 0)
        elements_gpu: optional, vorhandenes int32-GPU-Feld (ne, 8) derselben Elemente (spart eine Kopie)
        plan0       : optional, Sammelplan (sammeln.element_plan) derselben Elemente (spart den Aufbau)
        Kontakt: danach set_contact(...) und update_contact(k).
        RK2: alle Summen über Elemente, Zeilen, Paare und die Restriktion sammeln je Zielknoten in fester Reihenfolge
        (sammeln.py) – gleiche Eingabe, bitgleicher Vorkonditionierer.
        """
        t0 = time.time()
        self.omega = wp.float32(omega)
        self.levels = []
        self.W_gpu = wp.array(CHILD_W.astype(np.float32), dtype=wp.float32)
        self.proj_np = np.asarray(proj, dtype=np.float64)
        self.has_contact = False
        # --- Ebene 0: Struktur (Geometrie, Projektoren); Werkstoff- und Matrixzahlen setzt _zahlen()
        L0 = _Level()
        L0.n_nodes = len(node_ijk)
        L0.elements_np = np.asarray(elements, dtype=np.int32)
        L0.elem_ijk = np.asarray(node_ijk, dtype=np.int64)[L0.elements_np[:, 0]]
        L0.node_ijk = np.asarray(node_ijk, dtype=np.int64)
        # Elemente mit gesperrten Knoten sind für die Grob-Ebene "nicht standard"
        L0.elem_active = np.any(np.asarray(node_active)[L0.elements_np], axis=1)
        if elements_gpu is not None and tuple(elements_gpu.shape) == L0.elements_np.shape:
            L0.elements = elements_gpu
        else:
            L0.elements = wp.array(L0.elements_np, dtype=wp.int32)
        L0.proj = wp.array(np.asarray(proj, dtype=np.float32), dtype=wp.mat33)
        L0.use_proj = 1
        L0.elem_proj = wp.array(L0.elem_active.astype(np.uint8), dtype=wp.uint8)
        L0.plan = plan0 if plan0 is not None and plan0.n_ent == L0.elements_np.size else SM.element_plan(L0.elements_np)
        self.levels.append(L0)

        # --- gröbere Ebenen
        while len(self.levels) < max_levels and self.levels[-1].n_nodes * 3 > coarse_dofs:
            F = self.levels[-1]
            C = _Level()
            parent_ijk = F.elem_ijk // 2
            octant = F.elem_ijk - 2 * parent_ijk               # (ne, 3) ∈ {0,1}
            slot = octant[:, 0] + 2 * octant[:, 1] + 4 * octant[:, 2]
            slot = np.array([0, 1, 3, 2, 4, 5, 7, 6])[slot]    # (x,y,z)-Bits → HEXA8-Eckenindex
            pkeys = _key(parent_ijk)
            ukeys, parent_of = _unique_inverse(pkeys)
            n_ce = len(ukeys)
            if n_ce >= 0.9 * len(F.elem_ijk):                  # Vergröberung bringt nichts mehr
                break
            F.parent_of = parent_of.astype(np.int64)           # für die Kontaktpaare
            F.slot = slot.astype(np.int32)
            children = np.full((n_ce, 8), -1, dtype=np.int32)
            children[parent_of, slot] = np.arange(len(F.elem_ijk), dtype=np.int32)
            first_child = np.full(n_ce, -1, dtype=np.int64)
            first_child[parent_of] = np.arange(len(F.elem_ijk))
            C.elem_ijk = parent_ijk[first_child]
            C.children, C.first_child = children, first_child   # für die Zahlen (_zahlen)

            # Grob-Knoten
            corner_ijk = C.elem_ijk[:, None, :] + CORNERS[None, :, :]   # (n_ce, 8, 3)
            ckeys = _key(corner_ijk).ravel()
            unode_keys, inv = _unique_inverse(ckeys)
            C.elements_np = inv.reshape(n_ce, 8).astype(np.int32)
            C.n_nodes = len(unode_keys)
            C.node_ijk = np.zeros((C.n_nodes, 3), dtype=np.int64)
            C.node_ijk[C.elements_np.ravel()] = corner_ijk.reshape(-1, 3)

            # Prolongation: feiner Knoten (i,j,k) → Grob-Knoten floor/ceil(i/2) je Achse
            fi = F.node_ijk
            lo = fi // 2
            odd = fi - 2 * lo
            # Grob-Knoten über eine dichte Index-Tabelle suchen, auf der GPU (statt Schlüssel + searchsorted je Ecke:
            # Messhalterung 2,6 Mio. Voxel ~2 s -> < 0,1 s). Riesige Hüllquader (Baugruppen: Bauteile im Indexraum weit
            # auseinandergeschoben) -> bisherige Suche auf der CPU.
            c_lo = C.node_ijk.min(axis=0)
            c_dims = C.node_ijk.max(axis=0) - c_lo + 1
            if int(np.prod(c_dims)) <= 64_000_000 and np.abs(fi).max(initial=0) < 2 ** 30:
                table = np.full(int(np.prod(c_dims)), -1, dtype=np.int32)
                rel = C.node_ijk - c_lo
                table[(rel[:, 0] * c_dims[1] + rel[:, 1]) * c_dims[2] + rel[:, 2]] = np.arange(C.n_nodes, dtype=np.int32)
                ids_g = wp.zeros((F.n_nodes, 8), dtype=wp.int32)
                wts_g = wp.zeros((F.n_nodes, 8), dtype=wp.float32)
                shift = 2 * (fi.min(axis=0) // 2)                  # gerade Verschiebung ins Positive (Parität bleibt)
                wp.launch(mg_prolong_build_kernel, dim=F.n_nodes,
                          inputs=[wp.array((fi - shift).astype(np.int32), dtype=wp.vec3i), wp.array(table, dtype=wp.int32),
                                  wp.vec3i(*[int(v) for v in c_lo - shift // 2]), wp.vec3i(*[int(v) for v in c_dims]),
                                  ids_g, wts_g])
                C.P_ids, C.P_w = ids_g, wts_g
            else:
                ids = np.full((F.n_nodes, 8), -1, dtype=np.int32)
                wts = np.zeros((F.n_nodes, 8), dtype=np.float32)
                wgt = np.prod(np.where(odd == 1, 0.5, 1.0), axis=1)
                for s_ in range(8):
                    off = CORNERS[s_]
                    use = np.all((off == 0) | (odd == 1), axis=1)      # Offset 1 nur bei ungerader Koordinate
                    k = _key(lo + off)
                    pos = np.clip(np.searchsorted(unode_keys, k), 0, len(unode_keys) - 1)
                    found = use & (unode_keys[pos] == k)
                    ids[found, s_] = pos[found]
                    wts[found, s_] = wgt[found]
                C.P_ids = wp.array(ids, dtype=wp.int32)
                C.P_w = wp.array(wts, dtype=wp.float32)
            # Knoten ohne Element (verwaiste Punkte) haben keine Interpolation → bleiben 0
            C.r_plan = SM.Plan(C.P_ids.numpy())           # Restriktion Rᵀ: je Grob-Knoten gesammelt (RK2)

            C.full = np.all(children >= 0, axis=1)
            C.elements = wp.array(C.elements_np, dtype=wp.int32)
            C.plan = SM.element_plan(C.elements_np)
            C.proj = wp.zeros(1, dtype=wp.mat33)
            C.use_proj = 0
            C.elem_proj = wp.zeros(1, dtype=wp.uint8)
            self.levels.append(C)

        # --- Arbeitsfelder je Ebene (hängen nur von der Struktur ab)
        for L in self.levels:
            L.D_elem = wp.zeros((L.n_nodes, 9), dtype=wp.float32)
            L.Dinv = wp.zeros(L.n_nodes, dtype=wp.mat33)
            n = L.n_nodes * 3
            L.x = wp.zeros(n, dtype=wp.float32)
            L.b = wp.zeros(n, dtype=wp.float32)
            L.q = wp.zeros(n, dtype=wp.float32)
            L.r = wp.zeros(n, dtype=wp.float32)
            L.d = wp.zeros(n, dtype=wp.float32)       # Chebyshev-Suchrichtung
            L.rows = None          # Kontaktzeilen (nur Ebene 0)
            L.pairs = None         # Kontaktpaare (Ebene >= 1)
        self.coarse_direct = self.levels[-1].n_nodes * 3 <= 2 * coarse_dofs
        self._omega_max = float(omega)

        # --- Zahlen: Werkstoffe, Elementmatrizen (Galerkin), Diagonalen, grobe Matrix, Glätter-Intervalle
        self._zahlen(Ke_std, Ke_custom, custom_idx, elem_mat)
        self._verbose = verbose
        if verbose:
            self._melde(t0)

    def _melde(self, t0, text="Aufbau"):
        sizes = " -> ".join(f"{len(L.elements_np)}" for L in self.levels)
        print(f"Multigrid: {len(self.levels)} Ebenen (Elemente: {sizes}), "
              f"gröbste Ebene {'direkt' if self.coarse_direct else 'iterativ'} "
              f"({self.levels[-1].n_nodes * 3} DOF), Chebyshev-Glätter Grad {CHEB_DEGREE}, "
              f"lambda_max {self.lambda_max}, "
              f"{text} {time.time() - t0:.2f}s")

    def update_numbers(self, Ke_std, Ke_custom, custom_idx, elem_mat):
        """
        Dieselbe Hierarchie (Gitter, Grob-Elemente und -Knoten, Prolongation, Projektoren) mit neuen Zahlen:
        andere Werkstoff-Klassen je Element (Topologie: Dichtestufen), andere Elementmatrizen. Ergebnis wie ein
        Neuaufbau mit denselben Eingaben (gleiche Zahlenfolge). Die Struktur (Knoten- und Elementanordnung,
        Randzellen-Muster nonstd = custom_idx >= 0, Projektoren, Kontaktzeilen) muss gleich sein – das prüft der Aufrufer.
        Mit Kontakt (ab v5.3.60, TO5): die Paare der groben Ebenen hängen nur von den Zeilen und ihren Steifigkeiten ab,
        nicht von den Elementzahlen; der Aufrufer MUSS danach update_contact(k) aufrufen (Diagonalen, Spektrum und grobe
        Ebene mit Kontakt). Vorher baute die Topologie mit Verbund die Hierarchie in jeder Iteration neu (0,31 s von
        0,79 s je Iteration, Doku 33 „TO5“).
        """
        t0 = time.time()
        self._zahlen(Ke_std, Ke_custom, custom_idx, elem_mat)
        if self._verbose:
            self._melde(t0, "Zahlen neu")

    def _zahlen(self, Ke_std, Ke_custom, custom_idx, elem_mat):
        Ke_std = np.asarray(Ke_std, dtype=np.float64)
        if Ke_std.ndim == 2:
            Ke_std = Ke_std[None]
        L0 = self.levels[0]
        L0.Ke_std_np = Ke_std
        L0.elem_mat_np = (np.zeros(len(L0.elements_np), dtype=np.int32) if elem_mat is None
                          else np.asarray(elem_mat, dtype=np.int32))
        custom_idx = np.asarray(custom_idx, dtype=np.int32)
        L0.nonstd = (custom_idx >= 0) | L0.elem_active
        L0.Ke_std = wp.array(L0.Ke_std_np.astype(np.float32), dtype=wp.float32)
        L0.elem_mat = wp.array(L0.elem_mat_np, dtype=wp.int32)
        kc = np.asarray(Ke_custom, dtype=np.float32)
        L0.Ke_custom = wp.array(kc if len(kc) else np.zeros((1, 24, 24), np.float32), dtype=wp.float32)
        L0.custom_idx = wp.array(custom_idx, dtype=wp.int32)

        # Grob-Element-Matrizen: Standard, wenn alle 8 Kinder existieren und Standard sind
        for li in range(1, len(self.levels)):
            F, C = self.levels[li - 1], self.levels[li]
            children = C.children
            C.elem_mat_np = F.elem_mat_np[C.first_child]        # Kinder gehören zum selben Bauteil
            child_nonstd = np.zeros(children.shape, dtype=bool)
            child_nonstd[children >= 0] = F.nonstd[children[children >= 0]]
            # verschiedene Werkstoffklassen unter den Kindern (Topologieoptimierung: Dichte je Voxel) -> Galerkin je
            # Kind statt der Matrix des ersten Kindes; ohne Dichte gehören alle Kinder zum selben Bauteil (nie gemischt)
            child_mat = F.elem_mat_np[np.maximum(children, 0)]
            mixed = np.any((children >= 0) & (child_mat != C.elem_mat_np[:, None]), axis=1)
            C.nonstd = ~C.full | np.any(child_nonstd, axis=1) | mixed
            cust = np.where(C.nonstd)[0]
            cidx = np.full(len(children), -1, dtype=np.int32)
            cidx[cust] = np.arange(len(cust), dtype=np.int32)
            src = getattr(C, "_ke_quelle", None)
            if src is None or not np.array_equal(src, F.Ke_std_np):   # Standardmatrizen gleich geblieben (Topologie: immer) -> behalten
                C.Ke_std_np = np.stack([galerkin_standard(K) for K in F.Ke_std_np])
                C.Ke_std = wp.array(C.Ke_std_np.astype(np.float32), dtype=wp.float32)
                C._ke_quelle = F.Ke_std_np
            C.elem_mat = wp.array(C.elem_mat_np, dtype=wp.int32)
            C.custom_idx = wp.array(cidx, dtype=wp.int32)
            C.Ke_custom = wp.zeros((max(len(cust), 1), 24, 24), dtype=wp.float32)
            if len(cust):
                wp.launch(mg_galerkin_kernel, dim=len(cust) * 64,
                          inputs=[wp.array(children[cust], dtype=wp.int32), F.Ke_std, F.Ke_custom, F.custom_idx,
                                  F.elem_mat, F.elements, F.proj, F.use_proj, self.W_gpu, C.Ke_custom, 8])

        # --- Glätter-Diagonalen (Elementanteil bleibt gespeichert, Kontakt wird bei Bedarf addiert)
        for L in self.levels:
            L.D_elem.zero_()
            wp.launch(SM.mg_diag_kernel, dim=L.plan.n,
                      inputs=[L.plan.ziel, L.plan.ptr, L.plan.ent, L.Ke_std, L.Ke_custom, L.custom_idx, L.elem_mat,
                              L.D_elem])
        self._update_dinv()

        # --- direkter Löser auf der gröbsten Ebene (Elementanteil assemblieren und merken)
        Lc = self.levels[-1]
        if self.coarse_direct:
            n = Lc.n_nodes * 3
            A = np.zeros((n, n), dtype=np.float64)
            el = Lc.elements_np
            dofs = (el[:, :, None] * 3 + np.arange(3)[None, None, :]).reshape(-1, 24)
            cidx = Lc.custom_idx.numpy()
            Kc = Lc.Ke_custom.numpy().astype(np.float64)
            Ks = Lc.Ke_std_np
            mats = Lc.elem_mat_np
            for e in range(len(el)):
                Ke = Kc[cidx[e]] if cidx[e] >= 0 else Ks[mats[e]]
                A[np.ix_(dofs[e], dofs[e])] += Ke
            if Lc.use_proj:
                P = np.zeros((n, n))
                pr = Lc.proj.numpy().astype(np.float64)
                for i in range(Lc.n_nodes):
                    P[i * 3:i * 3 + 3, i * 3:i * 3 + 3] = pr[i]
                A = P @ A @ P
            self._A_coarse_elem = 0.5 * (A + A.T)
            if not self.has_contact:                     # mit Kontakt zerlegt update_contact die grobe Ebene (mit Paaren)
                self._factor_coarse(self._A_coarse_elem, robust=True)
        if self.has_contact:                             # update_contact folgt (Spektrum mit den Zeilen)
            return
        self._set_level_omega(self._omega_max)

    # ------------------------------------------------------------------------------------------
    def _lambda_max(self, L):
        """Größter Eigenwert von D^-1 A der Ebene (Potenzmethode, auf der GPU)."""
        n = L.n_nodes * 3
        rng = np.random.default_rng(0)
        x = wp.array(rng.standard_normal(n).astype(np.float32), dtype=wp.float32)
        y = wp.zeros(n, dtype=wp.float32)
        lam = 0.0
        xn = float(np.sqrt(float(wp.utils.array_inner(x, x))))      # RK2: Summe in fester Reihenfolge (statt Atomics)
        if xn <= 0:
            return 0.0
        wp.launch(mg_scale_kernel, dim=n, inputs=[x, wp.float32(1.0 / xn), x])
        for _ in range(POWER_ITERS):
            self._apply(L, x, L.q)
            wp.launch(mg_first_smooth_kernel, dim=L.n_nodes, inputs=[L.q, L.Dinv, wp.float32(1.0), y])
            lam = float(np.sqrt(float(wp.utils.array_inner(y, y))))
            if lam <= 0:
                return 0.0
            wp.launch(mg_scale_kernel, dim=n, inputs=[y, wp.float32(1.0 / lam), x])
        return lam

    def _lambda_max_lanczos(self, L, steps=None):
        """
        Größter Eigenwert von D^-1 A der Ebene über Lanczos: Jacobi-vorkonditionierter CG auf einem Zufallsvektor,
        aus seinen Koeffizienten die Tridiagonalmatrix T (Ritz-Werte). Der größte Ritz-Wert nähert lambda_max von
        unten und konvergiert viel schneller als die Potenzmethode (20 Schritte ~ auf 1–3 % genau).
        """
        steps = steps or LANCZOS_STEPS
        n = L.n_nodes * 3
        # Startvektor (fester Zufallsstartwert) einmal je Ebene erzeugen und im Arbeitsspeicher halten, je Aufruf nur
        # hochladen (SP1 M4: vorher je Aufruf n Zufallszahlen neu erzeugt; gleiche Zahlen, bitgleich). Nicht auf der GPU
        # halten: K4 +128 MiB GPU-Spitze gemessen
        r0 = getattr(L, "_lanczos_r0", None)
        if r0 is None or r0.shape[0] != n:
            rng = np.random.default_rng(0)
            r0 = L._lanczos_r0 = rng.standard_normal(n).astype(np.float32)
        r = wp.array(r0, dtype=wp.float32)
        z = wp.zeros(n, dtype=wp.float32)
        p = wp.zeros(n, dtype=wp.float32)
        # Skalare auf der GPU (KS7): vorher zwei Synchronisierungen je Schritt (P18: 920 Aufrufe, 20,7 s im Profil); die Iterierte x
        # wird für die Koeffizienten nicht gebraucht und entfällt
        sk = wp.zeros(1, dtype=wp.float32)
        a32 = wp.zeros(1, dtype=wp.float32)
        st = wp.zeros(4, dtype=wp.float64)
        al = wp.zeros(steps, dtype=wp.float64)
        be = wp.zeros(steps, dtype=wp.float64)
        wp.launch(mg_first_smooth_kernel, dim=L.n_nodes, inputs=[r, L.Dinv, wp.float32(1.0), z])
        wp.copy(p, z)
        wp.utils.array_inner(r, z, out=sk)
        wp.launch(mg_lanczos_start_kernel, dim=1, inputs=[sk, st])
        for i in range(steps):
            self._apply(L, p, L.q)
            wp.utils.array_inner(p, L.q, out=sk)
            wp.launch(mg_lanczos_alpha_kernel, dim=1, inputs=[sk, st, al, i, a32])
            wp.launch(mg_axpy_dev_kernel, dim=n, inputs=[a32, wp.float32(-1.0), L.q, r])
            wp.launch(mg_first_smooth_kernel, dim=L.n_nodes, inputs=[r, L.Dinv, wp.float32(1.0), z])
            wp.utils.array_inner(r, z, out=sk)
            wp.launch(mg_lanczos_beta_kernel, dim=1, inputs=[sk, st, be, i, a32])
            wp.launch(mg_xpay_dev_kernel, dim=n, inputs=[z, a32, p])
        st_ = st.numpy()
        k = int(round(st_[2]))
        if k == 0:
            return 0.0
        alphas, betas = al.numpy()[:k].tolist(), be.numpy()[:int(round(st_[3]))].tolist()
        T = np.zeros((k, k))
        for i in range(k):
            T[i, i] = 1.0 / alphas[i] + (betas[i - 1] / alphas[i - 1] if i > 0 else 0.0)
            if i + 1 < k:
                T[i, i + 1] = T[i + 1, i] = np.sqrt(betas[i]) / alphas[i]
        return float(np.linalg.eigvalsh(T).max())

    def _set_level_omega(self, omega_max, steps=None):
        """
        lambda_max(D^-1 A) je Ebene (beim Aufbau mit LANCZOS_STEPS, nach jedem Kontaktwechsel in update_contact mit
        LANCZOS_STEPS_KONTAKT Schritten) -> Chebyshev-Intervall und omega des Jacobi-Glätters der gröbsten Ebene.
        Die gröbste Ebene mit direktem Löser braucht keinen Glätter.
        """
        self.lambda_max = []
        for li, L in enumerate(self.levels):
            if li == len(self.levels) - 1 and self.coarse_direct:
                L.omega = wp.float32(omega_max)
                L.cheb_lam = 0.0
                continue
            lam = LAMBDA_SAFETY * self._lambda_max_lanczos(L, steps)   # Lanczos nähert von unten
            om = min(omega_max, OMEGA_LAMBDA / lam) if lam > 0 else omega_max
            L.omega = wp.float32(om)
            L.cheb_lam = lam
            self.lambda_max.append(round(lam, 3))
        self.omegas = [float(L.omega) for L in self.levels]

    def _chebyshev(self, L, from_zero):
        """
        Chebyshev-Glättung vom Grad CHEB_DEGREE auf L.x (rechte Seite L.b), Intervall [lam/CHEB_RATIO, lam].
        from_zero: Start bei x = 0 (spart die Residuums-Anwendung). Vor- und Nachglättung mit demselben Polynom
        -> der V-Zyklus bleibt symmetrisch (Voraussetzung für den PCG).
        """
        lam_hi = L.cheb_lam
        lam_lo = lam_hi / CHEB_RATIO
        theta, delta = 0.5 * (lam_hi + lam_lo), 0.5 * (lam_hi - lam_lo)
        sigma = theta / delta
        rho = 1.0 / sigma
        if from_zero:
            L.x.zero_()
        else:
            self._apply(L, L.x, L.q)
        wp.launch(mg_cheb_init_kernel, dim=L.n_nodes,
                  inputs=[L.b, L.q, 0 if from_zero else 1, L.Dinv, wp.float32(1.0 / theta), L.r, L.d])
        for _ in range(CHEB_DEGREE - 1):
            self._apply(L, L.d, L.q)
            rho1 = 1.0 / (2.0 * sigma - rho)
            wp.launch(mg_cheb_step_kernel, dim=L.n_nodes,
                      inputs=[L.q, L.Dinv, wp.float32(rho1 * rho), wp.float32(2.0 * rho1 / delta), L.x, L.r, L.d])
            rho = rho1
        wp.launch(mg_axpy_kernel, dim=L.n_nodes * 3, inputs=[wp.float32(1.0), L.d, L.x])

    def _factor_coarse(self, A, robust=False):
        """(Pseudo-)Inverse der gröbsten Ebene. Cholesky (schnell) nur bei sicher regulärer Matrix, sonst
        Eigenzerlegung mit Pseudo-Inverse (freie Starrkörperbewegungen, z.B. nur über Kontakt gehaltene Teile)."""
        Lc = self.levels[-1]
        Ainv = None
        with _wenige_threads():                      # KS7: mit allen BLAS-Threads 36-mal langsamer (siehe _wenige_threads)
            if not robust:
                # SP1 (M4): Inverse direkt aus dem Cholesky-Faktor (LAPACK potrf/potri) statt inv(L) und vollem
                # Produkt Lᵀ⁻¹L⁻¹ (P18: 191 Aufrufe à 39 ms bei 756 Freiheitsgraden)
                c_, info_ = _lapack.dpotrf(A, lower=1, clean=1)
                if info_ == 0:
                    dg = np.diag(c_) ** 2
                    if dg.min() > 1e-9 * dg.max():
                        inv_, info_ = _lapack.dpotri(c_, lower=1)
                        if info_ == 0:
                            Ainv = np.tril(inv_) + np.tril(inv_, -1).T
            if Ainv is None:
                ev, V = np.linalg.eigh(A)
                keep = ev > 1e-9 * max(ev.max(), 1e-30)
                Ainv = (V[:, keep] / ev[keep]) @ V[:, keep].T
        Lc.Ainv = wp.array(Ainv.astype(np.float32), dtype=wp.float32)

    def _update_dinv(self):
        for L in self.levels:
            D = wp.clone(L.D_elem)
            if L.rows is not None:
                pl = L.rows["plan"]
                wp.launch(SM.zeilen_block32_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, L.rows["w"], L.rows["k"], D])
            if L.pairs is not None and L.pairs["n"]:
                pl = L.pairs["plan"]
                wp.launch(SM.paare_diag_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, L.pairs["K"], D])
            proj_arr = L.proj if L.use_proj else wp.zeros(L.n_nodes, dtype=wp.mat33)
            wp.launch(mg_pinv_blocks_kernel, dim=L.n_nodes, inputs=[D, proj_arr, L.use_proj, L.Dinv])

    # ------------------------------------------------------------------------------------------ Kontakt
    def set_contact(self, row_nodes, row_w, row_elems):
        """
        Kontaktzeilen der feinsten Ebene registrieren (Struktur, ohne Steifigkeit):
        row_nodes (R, 16) Knoten (8 Seite A, 8 Seite B), row_w (R, 16, 3) Gewichte (N_a · Richtung, Seite B negativ),
        row_elems (R, 2) Element Seite A / Seite B. Die gröberen Ebenen bekommen daraus Kontaktpaare.
        """
        R = len(row_nodes)
        if R == 0:
            return
        L0 = self.levels[0]
        nodes = np.asarray(row_nodes, dtype=np.int64)
        w = np.asarray(row_w, dtype=np.float64).reshape(R, 16, 3)
        # Lager-Projektion (P K P); nur Knoten mit Projektor ≠ Einheit rechnen (KS7: einsum über alle Zeilen kostete bei P18 ≈ 30 ms
        # je Aufruf, Kontaktzeilen liegen fast nie auf gelagerten Knoten; Einheit · w = w exakt)
        if getattr(self, "_proj_eins", None) is None:
            self._proj_eins = np.all(self.proj_np == np.eye(3), axis=(1, 2))
        wP = w.copy()
        m = ~self._proj_eins[nodes]
        if m.any():
            wP[m] = np.einsum('kij,kj->ki', self.proj_np[nodes[m]], w[m])
        L0.rows = {"n": R, "nodes": wp.array(nodes.astype(np.int32), dtype=wp.int32),
                   "w": wp.array(wP.reshape(R, 48).astype(np.float32), dtype=wp.float32),
                   "k": wp.zeros(R, dtype=wp.float32),
                   "plan": SM.Plan(nodes), "s": wp.zeros(R, dtype=wp.float32)}
        if len(self.levels) > 1:
            el = np.asarray(row_elems, dtype=np.int64)
            sA, sB = L0.slot[el[:, 0]], L0.slot[el[:, 1]]
            pa, pb = L0.parent_of[el[:, 0]], L0.parent_of[el[:, 1]]
            # Gewichte auf die 2x8 Grob-Knoten übertragen: ŵ_a = Σ_m CHILD_W[s, m, a] w_m
            # (SP1 M4: Stapel-Matrixprodukt statt einsum, P18 25 → 5 ms je Aufruf, Ergebnis bitgleich geprüft an LS8G)
            what = np.concatenate([np.matmul(CHILD_WT[sA], wP[:, :8]),
                                   np.matmul(CHILD_WT[sB], wP[:, 8:])], axis=1).reshape(R, 48)
            C = self.levels[1]
            ukeys, _, order, start = _group(pa * len(C.elements_np) + pb)
            pel = np.stack([ukeys // len(C.elements_np), ukeys % len(C.elements_np)], axis=1)
            pn = np.concatenate([C.elements_np[pel[:, 0]], C.elements_np[pel[:, 1]]], axis=1)
            C.pairs = {"n": len(ukeys), "elems": pel, "nodes": wp.array(pn, dtype=wp.int32),
                       "start": wp.array(start, dtype=wp.int32), "order": wp.array(order, dtype=wp.int32),
                       "what": wp.array(what.astype(np.float32), dtype=wp.float32),
                       "K": wp.zeros((len(ukeys), 48, 48), dtype=wp.float32),
                       "plan": SM.Plan(pn), "buf": wp.zeros((max(len(ukeys), 1), 48), dtype=wp.float32)}
            for li in range(2, len(self.levels)):
                F, C = self.levels[li - 1], self.levels[li]
                fel = F.pairs["elems"]
                pa, pb = F.parent_of[fel[:, 0]], F.parent_of[fel[:, 1]]
                ukeys, _, order, start = _group(pa * len(C.elements_np) + pb)
                pel = np.stack([ukeys // len(C.elements_np), ukeys % len(C.elements_np)], axis=1)
                pn = np.concatenate([C.elements_np[pel[:, 0]], C.elements_np[pel[:, 1]]], axis=1)
                C.pairs = {"n": len(ukeys), "elems": pel, "nodes": wp.array(pn, dtype=wp.int32),
                           "start": wp.array(start, dtype=wp.int32), "order": wp.array(order, dtype=wp.int32),
                           "sA": wp.array(F.slot[fel[:, 0]], dtype=wp.int32),
                           "sB": wp.array(F.slot[fel[:, 1]], dtype=wp.int32),
                           "K": wp.zeros((len(ukeys), 48, 48), dtype=wp.float32),
                           "plan": SM.Plan(pn), "buf": wp.zeros((max(len(ukeys), 1), 48), dtype=wp.float32)}
        self.has_contact = True
        self._row_nodes_np, self._row_wP_np = nodes, wP

    def update_contact(self, k):
        """Steifigkeit je Kontaktzeile setzen (0 = offen/inaktiv) und alle Ebenen nachziehen."""
        if not self.has_contact:
            return
        t0 = time.time()
        L0 = self.levels[0]
        k = np.asarray(k, dtype=np.float32)
        L0.rows["k"] = wp.array(k, dtype=wp.float32)
        for li in range(1, len(self.levels)):
            L = self.levels[li]
            P = L.pairs
            if li == 1:
                wp.launch(mg_pairs_from_rows_kernel, dim=P["n"] * 2304,
                          inputs=[P["start"], P["order"], P["what"], L0.rows["k"], P["K"]])
            else:
                F = self.levels[li - 1]
                wp.launch(mg_pairs_coarsen_kernel, dim=P["n"] * 2304,
                          inputs=[P["start"], P["order"], P["sA"], P["sB"], F.pairs["K"], self.W_gpu, P["K"], 8])
        self._update_dinv()
        self._set_level_omega(self._omega_max, LANCZOS_STEPS_KONTAKT)     # Spektrum mit den Zeilen neu schätzen
        if self.coarse_direct:
            Lc = self.levels[-1]
            A = self._A_coarse_elem.copy()
            if len(self.levels) == 1:
                rows = np.asarray(k, dtype=np.float64) > 0
                dofs = (self._row_nodes_np[rows][:, :, None] * 3 + np.arange(3)).reshape(-1, 48)
                wv = self._row_wP_np[rows].reshape(-1, 48)
                kk = np.asarray(k, dtype=np.float64)[rows]
                for r in range(len(dofs)):
                    A[np.ix_(dofs[r], dofs[r])] += kk[r] * np.outer(wv[r], wv[r])
            else:
                P = Lc.pairs
                Kp = P["K"].numpy().astype(np.float64)
                pn = P["nodes"].numpy().astype(np.int64)
                dofs = (pn[:, :, None] * 3 + np.arange(3)).reshape(-1, 48)
                for p in range(len(dofs)):
                    A[np.ix_(dofs[p], dofs[p])] += Kp[p]
            self._factor_coarse(0.5 * (A + A.T))
        self.contact_update_time = time.time() - t0

    # ------------------------------------------------------------------------------------------
    def _apply(self, L, x, q):
        q.zero_()
        pl = L.plan
        wp.launch(SM.mg_ap_kernel, dim=pl.n,
                  inputs=[pl.ziel, pl.ptr, pl.ent, L.elements, L.Ke_std, L.Ke_custom, L.custom_idx, L.elem_mat, L.proj,
                          L.use_proj, L.elem_proj, x, q])
        if L.rows is not None:
            R_, pl = L.rows, L.rows["plan"]
            wp.launch(SM.zeilen_s32_kernel, dim=R_["n"], inputs=[R_["nodes"], R_["w"], R_["k"], x, R_["s"]])
            wp.launch(SM.zeilen_sammeln32_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, R_["w"], R_["s"], q])
        if L.pairs is not None and L.pairs["n"]:
            P_, pl = L.pairs, L.pairs["plan"]
            wp.launch(SM.paare_beitrag_kernel, dim=P_["n"], inputs=[P_["nodes"], P_["K"], x, P_["buf"]])
            wp.launch(SM.paare_sammeln_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, P_["buf"], q])

    def _vcycle(self, li):
        L = self.levels[li]
        if li == len(self.levels) - 1:
            if self.coarse_direct:
                wp.launch(mg_dense_matvec_kernel, dim=L.n_nodes * 3, inputs=[L.Ainv, L.b, L.x])
            else:
                wp.launch(mg_first_smooth_kernel, dim=L.n_nodes, inputs=[L.b, L.Dinv, L.omega, L.x])
                for _ in range(30):
                    self._apply(L, L.x, L.q)
                    wp.launch(mg_smooth_kernel, dim=L.n_nodes, inputs=[L.b, L.q, L.Dinv, L.omega, L.x])
            return
        C = self.levels[li + 1]
        # Vorglättung (ab x = 0)
        self._chebyshev(L, True)
        # Grobgitterkorrektur
        self._apply(L, L.x, L.q)
        wp.launch(mg_residual_kernel, dim=L.n_nodes * 3, inputs=[L.b, L.q, L.r])
        C.b.zero_()
        wp.launch(SM.mg_restrict_kernel, dim=C.r_plan.n, inputs=[C.r_plan.ziel, C.r_plan.ptr, C.r_plan.ent, L.r, C.P_w, C.b])
        self._vcycle(li + 1)
        wp.launch(mg_prolong_add_kernel, dim=L.n_nodes, inputs=[C.x, C.P_ids, C.P_w, L.proj, L.use_proj, L.x])
        # Nachglättung
        self._chebyshev(L, False)

    def precondition(self, r32, z32):
        """z = M^-1 r (float32-Vektoren der feinsten Ebene)."""
        L0 = self.levels[0]
        wp.copy(L0.b, r32)
        self._vcycle(0)
        wp.copy(z32, L0.x)
