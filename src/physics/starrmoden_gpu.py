"""SK1: Stabilisierungsfedern nur in den freien Starrkörperbewegungen eines Bauteils bzw. einer Bauteilgruppe.

Bis v5.3.42 bekam jeder Knoten eines nicht ganz gehaltenen Bauteils eine Feder 1e-9·E·h in alle Richtungen: sie wirkte
gegen die ganze Verschiebung (auch die elastische und die vom Kontakt gehaltene) und trug in Baugruppen 0,3–0,6 % der Last
(Prüfbaugruppe 6,9 N bzw. 11,1 N) → Fehlalarm „nicht ausreichend gehalten“. Jetzt: Energie ½·κ·Σ_j (g_jᵀ u)² mit den
M-orthonormalen freien Moden g_j (starrkoerper.m_orthonormal); Kraft K_s u = κ Σ_j g_j (g_jᵀ u). Eine verformende oder
anderweitig gehaltene Bewegung spürt die Feder nicht, die freie Starrkörperbewegung sehr schwach (κ je Knoten)."""
import numpy as np
import warp as wp
try:
    from src.physics import sammeln as SM
except ImportError:
    from physics import sammeln as SM


@wp.kernel
def moden_block_kernel(ba: wp.array(dtype=wp.int32), be: wp.array(dtype=wp.int32), sel: wp.array(dtype=wp.int32),
                       grp: wp.array(dtype=wp.int32), pos: wp.array(dtype=wp.vec3d), S: wp.array(dtype=wp.float64),
                       nk: wp.array(dtype=wp.int32), x: wp.array(dtype=wp.float64), part: wp.array(dtype=wp.float64, ndim=2)):
    """Teilsumme je Block (ein Block liegt ganz in einer Gruppe g): part[b, j] = Σ g_j,n · x_n (Starrkörperanteil der freien
    Mode j). RK2: danach die Blöcke je Gruppe der Reihe nach (sammeln.segment_summe_kernel) – vorher Atomics je Knoten."""
    b, j = wp.tid()
    s = wp.float64(0.0)
    a0 = ba[b]
    e0 = be[b]
    if e0 > a0:
        g = grp[a0]
        if j < nk[g]:
            k = g * 36 + j
            m0 = S[k]
            m1 = S[k + 6]
            m2 = S[k + 12]
            m3 = S[k + 18]
            m4 = S[k + 24]
            m5 = S[k + 30]
            for i in range(a0, e0):
                n = sel[i]
                r = pos[i]
                gx = m0 + m4 * r[2] - m5 * r[1]
                gy = m1 - m3 * r[2] + m5 * r[0]
                gz = m2 + m3 * r[1] - m4 * r[0]
                s += gx * x[n * 3] + gy * x[n * 3 + 1] + gz * x[n * 3 + 2]
    part[b, j] = s


@wp.kernel
def moden_apply_kernel(sel: wp.array(dtype=wp.int32), grp: wp.array(dtype=wp.int32), pos: wp.array(dtype=wp.vec3d),
                       S: wp.array(dtype=wp.float64), nk: wp.array(dtype=wp.int32), kap: wp.array(dtype=wp.float64),
                       a: wp.array(dtype=wp.float64), q: wp.array(dtype=wp.float64)):
    """q_n += κ_g Σ_j a_j g_j,n."""
    i = wp.tid()
    n = sel[i]
    g = grp[i]
    r = pos[i]
    fx = wp.float64(0.0)
    fy = wp.float64(0.0)
    fz = wp.float64(0.0)
    for j in range(nk[g]):
        b = g * 36 + j
        m0 = S[b]
        m1 = S[b + 6]
        m2 = S[b + 12]
        m3 = S[b + 18]
        m4 = S[b + 24]
        m5 = S[b + 30]
        aj = a[g * 6 + j]
        fx += aj * (m0 + m4 * r[2] - m5 * r[1])
        fy += aj * (m1 - m3 * r[2] + m5 * r[0])
        fz += aj * (m2 + m3 * r[1] - m4 * r[0])
    k = kap[g]
    q[n * 3] = q[n * 3] + k * fx
    q[n * 3 + 1] = q[n * 3 + 1] + k * fy
    q[n * 3 + 2] = q[n * 3 + 2] + k * fz


class ModenFedern:
    """Moden-Federn mehrerer Körper. gruppen: [(Knoten (k,), Basis M-orthonormal (6, m), c (3,), L, κ, Bauteile)]."""

    def __init__(self, punkte, gruppen):
        self.gruppen = gruppen
        sel, grp, pos = [], [], []
        S = np.zeros((max(len(gruppen), 1), 6, 6))
        nk = np.zeros(max(len(gruppen), 1), np.int32)
        kap = np.zeros(max(len(gruppen), 1))
        for g, (kn, B, c, L, kp, _t) in enumerate(gruppen):
            kn = np.asarray(kn, dtype=np.int64)
            sel.append(kn)
            grp.append(np.full(len(kn), g, np.int32))
            pos.append((np.asarray(punkte, dtype=np.float64)[kn] - c) / L)
            S[g, :, :B.shape[1]] = B
            nk[g] = B.shape[1]
            kap[g] = kp
        self.sel_np = np.concatenate(sel).astype(np.int32)
        self.grp_np = np.concatenate(grp)
        self.pos_np = np.concatenate(pos)
        self.S_np, self.nk_np, self.kap_np = S, nk, kap
        self.n = len(self.sel_np)
        self.sel = wp.array(self.sel_np, dtype=wp.int32)
        self.grp = wp.array(self.grp_np, dtype=wp.int32)
        self.pos = wp.array(self.pos_np, dtype=wp.vec3d)
        self.S = wp.array(S.ravel(), dtype=wp.float64)
        self.nk = wp.array(nk, dtype=wp.int32)
        self.kap = wp.array(kap, dtype=wp.float64)
        self.a = wp.zeros(len(nk) * 6, dtype=wp.float64)
        # Blöcke je Gruppe (Einträge sind nach Gruppe geordnet: Reihenfolge der Segmente = Reihenfolge der Einträge)
        self.seg = SM.Segmente(self.grp_np, len(nk))
        assert np.array_equal(self.seg.perm.numpy()[:self.n], np.arange(self.n)), "ModenFedern: Einträge nicht nach Gruppe"
        self.part = wp.zeros((max(self.seg.n_blocks, 1), 6), dtype=wp.float64)

    def apply(self, v, out):
        """out += K_s v (GPU)."""
        if self.seg.n_blocks:
            wp.launch(kernel=moden_block_kernel, dim=(self.seg.n_blocks, 6),
                      inputs=[self.seg.ba, self.seg.be, self.sel, self.grp, self.pos, self.S, self.nk, v, self.part])
        else:
            self.part.zero_()
        wp.launch(kernel=SM.segment_summe_kernel, dim=(self.seg.n_seg, 6), inputs=[self.part, self.seg.bptr, self.a, 0])
        wp.launch(kernel=moden_apply_kernel, dim=self.n,
                  inputs=[self.sel, self.grp, self.pos, self.S, self.nk, self.kap, self.a, out])

    def kraefte(self, u):
        """Federkräfte je Knoten (n_punkte, 3) auf der CPU (Ausgabe/Prüfung)."""
        u = np.asarray(u, dtype=np.float64).reshape(-1, 3)
        q = np.zeros_like(u)
        for g, (kn, B, c, L, kp, _t) in enumerate(self.gruppen):
            m_ = self.grp_np == g
            r = self.pos_np[m_]
            F = np.zeros((len(r), 3, 6))
            F[:, [0, 1, 2], [0, 1, 2]] = 1.0
            F[:, 0, 4], F[:, 0, 5] = r[:, 2], -r[:, 1]
            F[:, 1, 3], F[:, 1, 5] = -r[:, 2], r[:, 0]
            F[:, 2, 3], F[:, 2, 4] = r[:, 1], -r[:, 0]
            G = np.einsum("nia,aj->nij", F, B)                  # (n, 3, m)
            a = np.einsum("nij,ni->j", G, u[kn])
            q[kn] += kp * np.einsum("nij,j->ni", G, a)
        return q
