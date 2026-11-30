"""Randzellen-Matrizen auf der GPU (Z3, v4.2.29).

Die Matrix einer Randzelle hängt nur vom Füllmuster ihrer 27 Prüfpunkte ab (Stufen 0…CUT_LEVELS). Je verschiedenes
Muster werden hier in float64 berechnet (Kernel statt numpy, vorher 1,7 s bei 44 329 Mustern):

    Ke = Σ_g f_g K_g  +  Kci R,   symmetrisiert, + 1e-4 K_std
    Kci = Σ_g f_g A_BG,g − S_Bᵀ C S_G / V,   Kii = Σ_g f_g A_GG,g − S_Gᵀ C S_G / V  (+ 1e-6 Kii_voll)
    R = −Kii⁻¹ Kciᵀ,   Gbar = S_G / V

Dieselben Formeln und dieselbe Summationsreihenfolge wie der frühere numpy-Weg (Doku 21 § 16); der Unterschied liegt bei
der Rundung der Summen (BLAS/einsum gegen Schleife), relativ ~1e-15.
"""
import numpy as np
import warp as wp


@wp.kernel
def cc_sums_kernel(ins: wp.array(dtype=wp.float64, ndim=2), SB: wp.array(dtype=wp.float64, ndim=2),
                   SG: wp.array(dtype=wp.float64, ndim=2), wd: wp.array(dtype=wp.float64),
                   sB: wp.array(dtype=wp.float64, ndim=2), sG: wp.array(dtype=wp.float64, ndim=2),
                   V: wp.array(dtype=wp.float64)):
    """Je Muster: S_B = Σ f B w (144), S_G = Σ f G w (54) und V = max(Σ f w, 1e-30)."""
    tid = wp.tid()
    p = tid // 199
    c = tid - p * 199
    s = wp.float64(0.0)
    if c < 144:
        for g in range(27):
            s += ins[p, g] * SB[g, c]
        sB[p, c] = s
    elif c < 198:
        for g in range(27):
            s += ins[p, g] * SG[g, c - 144]
        sG[p, c - 144] = s
    else:
        for g in range(27):
            s += ins[p, g] * wd[g]
        V[p] = wp.max(s, wp.float64(1.0e-30))


@wp.kernel
def cc_csg_kernel(sG: wp.array(dtype=wp.float64, ndim=2), C: wp.array(dtype=wp.float64, ndim=2),
                  csg: wp.array(dtype=wp.float64, ndim=2)):
    """C · S_G je Muster (6×9)."""
    tid = wp.tid()
    p = tid // 54
    c = tid - p * 54
    r = c // 9
    j = c - r * 9
    s = wp.float64(0.0)
    for l in range(6):
        s += C[r, l] * sG[p, l * 9 + j]
    csg[p, c] = s


@wp.kernel
def cc_kci_kii_kernel(ins: wp.array(dtype=wp.float64, ndim=2), ABG: wp.array(dtype=wp.float64, ndim=2),
                      AGG: wp.array(dtype=wp.float64, ndim=2), sB: wp.array(dtype=wp.float64, ndim=2),
                      sG: wp.array(dtype=wp.float64, ndim=2), csg: wp.array(dtype=wp.float64, ndim=2),
                      V: wp.array(dtype=wp.float64), Kii_full: wp.array(dtype=wp.float64),
                      Kci: wp.array(dtype=wp.float64, ndim=2), Kii: wp.array(dtype=wp.float64, ndim=2)):
    """Kci (24×9, 216 Einträge) und Kii (9×9, 81 Einträge) je Muster."""
    tid = wp.tid()
    p = tid // 297
    c = tid - p * 297
    s = wp.float64(0.0)
    t = wp.float64(0.0)
    if c < 216:
        i = c // 9
        j = c - i * 9
        for g in range(27):
            s += ins[p, g] * ABG[g, c]
        for k in range(6):
            t += sB[p, k * 24 + i] * csg[p, k * 9 + j]
        Kci[p, c] = s - t / V[p]
    else:
        cc = c - 216
        i = cc // 9
        j = cc - i * 9
        for g in range(27):
            s += ins[p, g] * AGG[g, cc]
        for k in range(6):
            t += sG[p, k * 9 + i] * csg[p, k * 9 + j]
        Kii[p, cc] = (s - t / V[p]) + wp.float64(1.0e-6) * Kii_full[cc]


@wp.kernel
def cc_solve_kernel(Kii: wp.array(dtype=wp.float64, ndim=2), Kci: wp.array(dtype=wp.float64, ndim=2),
                    sG: wp.array(dtype=wp.float64, ndim=2), V: wp.array(dtype=wp.float64),
                    Rout: wp.array(dtype=wp.float64, ndim=2), Gbar: wp.array(dtype=wp.float64, ndim=2),
                    work: wp.array(dtype=wp.float64, ndim=2)):
    """R = −Kii⁻¹ Kciᵀ (Gauß mit Spaltenpivot, 9×9 mit 24 rechten Seiten) und Gbar = S_G / V, ein Thread je Muster.
    work: (n, 9·33) Arbeitsfeld [A (9×9) | B (9×24)]."""
    p = wp.tid()
    for i in range(9):
        for j in range(9):
            work[p, i * 9 + j] = Kii[p, i * 9 + j]
        for j in range(24):
            work[p, 81 + i * 24 + j] = Kci[p, j * 9 + i]
    for col in range(9):
        piv = int(col)
        best = wp.float64(wp.abs(work[p, col * 9 + col]))
        for r in range(col + 1, 9):
            v = wp.abs(work[p, r * 9 + col])
            if v > best:
                best = v
                piv = r
        if piv != col:
            for j in range(9):
                tmp = work[p, col * 9 + j]
                work[p, col * 9 + j] = work[p, piv * 9 + j]
                work[p, piv * 9 + j] = tmp
            for j in range(24):
                tmp = work[p, 81 + col * 24 + j]
                work[p, 81 + col * 24 + j] = work[p, 81 + piv * 24 + j]
                work[p, 81 + piv * 24 + j] = tmp
        d = work[p, col * 9 + col]
        for r in range(col + 1, 9):
            f = work[p, r * 9 + col] / d
            for j in range(col, 9):
                work[p, r * 9 + j] -= f * work[p, col * 9 + j]
            for j in range(24):
                work[p, 81 + r * 24 + j] -= f * work[p, 81 + col * 24 + j]
    for j in range(24):
        for ii in range(9):
            i = 8 - ii
            s = work[p, 81 + i * 24 + j]
            for k in range(i + 1, 9):
                s -= work[p, i * 9 + k] * work[p, 81 + k * 24 + j]
            work[p, 81 + i * 24 + j] = s / work[p, i * 9 + i]
    for i in range(9):
        for j in range(24):
            Rout[p, i * 24 + j] = -work[p, 81 + i * 24 + j]
    for c in range(54):
        Gbar[p, c] = sG[p, c] / V[p]


@wp.kernel
def cc_ke_kernel(ins: wp.array(dtype=wp.float64, ndim=2), Kflat: wp.array(dtype=wp.float64, ndim=2),
                 Kci: wp.array(dtype=wp.float64, ndim=2), R: wp.array(dtype=wp.float64, ndim=2),
                 Kstd: wp.array(dtype=wp.float64), Ke: wp.array(dtype=wp.float64, ndim=2)):
    """Ke[i, j] = ½ (a_ij + a_ji) + 1e-4 Kstd[i, j],  a_ij = Σ_g f_g K_g[i, j] + Σ_m Kci[i, m] R[m, j]."""
    tid = wp.tid()
    p = tid // 576
    c = tid - p * 576
    i = c // 24
    j = c - i * 24
    cT = j * 24 + i
    a = wp.float64(0.0)
    b = wp.float64(0.0)
    for g in range(27):
        a += ins[p, g] * Kflat[g, c]
        b += ins[p, g] * Kflat[g, cT]
    for m in range(9):
        a += Kci[p, i * 9 + m] * R[p, m * 24 + j]
        b += Kci[p, j * 9 + m] * R[p, m * 24 + i]
    Ke[p, c] = wp.float64(0.5) * (a + b) + Kstd[c] * wp.float64(1.0e-4)


def pattern_matrices(ins, K_flat, A_BG, A_GG, SB, SG, wd, C, Kii_full, K_std):
    """Matrizen je Muster. ins: (n, 27) Füllanteile (float64). Rückgabe numpy: Ke (n,24,24), R (n,9,24), Gbar (n,6,9)."""
    n = len(ins)
    f64 = wp.float64

    def up(a):
        return wp.array(np.ascontiguousarray(a, dtype=np.float64), dtype=f64)

    d_ins = up(ins)
    d_SB, d_SG, d_wd = up(SB), up(SG), up(wd)
    d_C, d_ABG, d_AGG = up(C), up(A_BG), up(A_GG)
    d_Kflat, d_Kii_full, d_Kstd = up(K_flat), up(Kii_full.ravel()), up(K_std.ravel())
    d_sB = wp.zeros((n, 144), dtype=f64)
    d_sG = wp.zeros((n, 54), dtype=f64)
    d_V = wp.zeros(n, dtype=f64)
    wp.launch(cc_sums_kernel, dim=n * 199, inputs=[d_ins, d_SB, d_SG, d_wd, d_sB, d_sG, d_V])
    d_csg = wp.zeros((n, 54), dtype=f64)
    wp.launch(cc_csg_kernel, dim=n * 54, inputs=[d_sG, d_C, d_csg])
    d_Kci = wp.zeros((n, 216), dtype=f64)
    d_Kii = wp.zeros((n, 81), dtype=f64)
    wp.launch(cc_kci_kii_kernel, dim=n * 297,
              inputs=[d_ins, d_ABG, d_AGG, d_sB, d_sG, d_csg, d_V, d_Kii_full, d_Kci, d_Kii])
    del d_sB, d_csg
    d_R = wp.zeros((n, 216), dtype=f64)
    d_Gbar = wp.zeros((n, 54), dtype=f64)
    d_work = wp.zeros((n, 81 + 216), dtype=f64)
    wp.launch(cc_solve_kernel, dim=n, inputs=[d_Kii, d_Kci, d_sG, d_V, d_R, d_Gbar, d_work])
    del d_work, d_Kii, d_sG
    d_Ke = wp.zeros((n, 576), dtype=f64)
    wp.launch(cc_ke_kernel, dim=n * 576, inputs=[d_ins, d_Kflat, d_Kci, d_R, d_Kstd, d_Ke])
    Ke = d_Ke.numpy().reshape(n, 24, 24)
    R = d_R.numpy().reshape(n, 9, 24)
    Gbar = d_Gbar.numpy().reshape(n, 6, 9)
    return Ke, R, Gbar


# ----------------------------------------------------------------------------------------------------------------
# Prüfpunkte, Innen/Außen und Füllstufen je Randzelle (statt numpy auf 9,3 Mio. Punkten)
# ----------------------------------------------------------------------------------------------------------------
@wp.kernel
def cc_centers_kernel(points: wp.array(dtype=wp.vec3d), cells: wp.array(dtype=wp.int32, ndim=2),
                      centers: wp.array(dtype=wp.vec3d)):
    """Zellmittelpunkt = Mittel der 8 Eckpunkte (Summe in Eckenreihenfolge, wie np.mean)."""
    c = wp.tid()
    s = wp.vec3d(wp.float64(0.0), wp.float64(0.0), wp.float64(0.0))
    for k in range(8):
        s = s + points[cells[c, k]]
    centers[c] = s / wp.float64(8.0)


@wp.kernel
def cc_inside_kernel(mesh: wp.uint64, centers: wp.array(dtype=wp.vec3d), hw: wp.vec3d,
                     gp: wp.array(dtype=wp.vec3d), inside: wp.array(dtype=wp.uint8, ndim=2)):
    """Innen/Außen an den 27 Gauß-Punkten (Vorzeichen über die Windungszahl wie check_inside_kernel)."""
    tid = wp.tid()
    c = tid // 27
    g = tid - c * 27
    q = centers[c] + wp.cw_mul(gp[g], hw)
    p = wp.vec3(wp.float32(q[0]), wp.float32(q[1]), wp.float32(q[2]))
    query = wp.mesh_query_point_sign_winding_number(mesh, p, 1.0e6)
    if query.sign < 0.0:
        inside[c, g] = wp.uint8(1)
    else:
        inside[c, g] = wp.uint8(0)


@wp.kernel
def cc_levels_kernel(mesh: wp.uint64, centers: wp.array(dtype=wp.vec3d), hw: wp.vec3d,
                     bcx: wp.array(dtype=wp.vec3d), wbox: wp.array(dtype=wp.vec3d), ramp: wp.float64, levels_n: wp.float64,
                     lev: wp.array(dtype=wp.uint8, ndim=2)):
    """Füllstufe (0…CUT_LEVELS) je Prüfpunkt: vorzeichenbehafteter Abstand und Normale des Teilquader-Mittelpunkts,
    Rampe über ramp · halbe Ausdehnung des Quaders entlang der Normalen (wie signed_distance_kernel + numpy-Formel)."""
    tid = wp.tid()
    c = tid // 27
    g = tid - c * 27
    q = centers[c] + wp.cw_mul(bcx[g], hw)
    p = wp.vec3(wp.float32(q[0]), wp.float32(q[1]), wp.float32(q[2]))
    query = wp.mesh_query_point_sign_winding_number(mesh, p, 1.0e6)
    d = float(0.0)
    nrm = wp.vec3(0.0, 0.0, 1.0)
    if query.result:
        cp = wp.mesh_eval_position(mesh, query.face, query.u, query.v)
        d = wp.length(p - cp)
        if d > 1.0e-12:
            nrm = (p - cp) / d
        else:
            nrm = wp.mesh_eval_face_normal(mesh, query.face)
    sd = d
    if query.sign >= 0.0:
        sd = -d
    w = wbox[g]
    a_n = (wp.abs(wp.float64(nrm[0])) * w[0] + wp.abs(wp.float64(nrm[1])) * w[1] + wp.abs(wp.float64(nrm[2])) * w[2]) * ramp
    frac = wp.float64(0.5) + wp.float64(sd) / (wp.float64(2.0) * wp.max(a_n, wp.float64(1.0e-30)))
    frac = wp.min(wp.max(frac, wp.float64(0.0)), wp.float64(1.0))
    lev[c, g] = wp.uint8(wp.rint(frac * levels_n))


@wp.kernel
def cc_key_kernel(lev: wp.array(dtype=wp.uint8, ndim=2), key: wp.array(dtype=wp.int64)):
    """Musterschlüssel: 27 Stufen (0…4) als Ziffern zur Basis 5, Punkt 0 höchstwertig (5^27 < 2^63); die Ordnung der
    Schlüssel ist die lexikografische der Stufenfolge, wie beim früheren Byte-Vergleich."""
    c = wp.tid()
    k = wp.int64(0)
    for g in range(27):
        k = k * wp.int64(5) + wp.int64(lev[c, g])
    key[c] = k


def cell_levels(mesh_id, points, cells, h, gp, gw_boxes_c, gw_boxes_w, ramp, levels_n):
    """Randzellen -> (inside (M,27) bool, Stufen (M,27) uint8, Musterschlüssel (M,) int64).
    points: (np, 3) float64, cells: (M, 8) int Eckknoten, h: Zellkanten, gp: (27,3) Gauß-Punkte, gw_boxes_c: (27,3) Mittelpunkte
    der Teilquader (in halben Kanten), gw_boxes_w: (27,3) halbe Teilquaderausdehnung (bhx·hw) für die Rampe."""
    m = len(cells)
    if points.dtype == np.float64:
        d_pts = wp.array(np.ascontiguousarray(points), dtype=wp.vec3d)
        d_cells = wp.array(np.ascontiguousarray(cells, dtype=np.int32), dtype=wp.int32)
        d_centers = wp.zeros(m, dtype=wp.vec3d)
        wp.launch(cc_centers_kernel, dim=m, inputs=[d_pts, d_cells, d_centers])
        del d_pts, d_cells
    else:                       # float32-Netze: Mittel in float32 wie bisher (np.mean), dann ins GPU-Feld
        d_centers = wp.array(np.mean(points[cells], axis=1).astype(np.float64), dtype=wp.vec3d)
    hw = wp.vec3d(*[float(v) / 2.0 for v in h])
    d_inside = wp.zeros((m, 27), dtype=wp.uint8)
    wp.launch(cc_inside_kernel, dim=m * 27,
              inputs=[mesh_id, d_centers, hw, wp.array(gp, dtype=wp.vec3d), d_inside])
    d_lev = wp.zeros((m, 27), dtype=wp.uint8)
    wp.launch(cc_levels_kernel, dim=m * 27,
              inputs=[mesh_id, d_centers, hw, wp.array(gw_boxes_c, dtype=wp.vec3d), wp.array(gw_boxes_w, dtype=wp.vec3d),
                      wp.float64(ramp), wp.float64(levels_n), d_lev])
    d_key = wp.zeros(m, dtype=wp.int64)
    wp.launch(cc_key_kernel, dim=m, inputs=[d_lev, d_key])
    return d_inside.numpy().astype(bool), d_lev.numpy(), d_key.numpy()
