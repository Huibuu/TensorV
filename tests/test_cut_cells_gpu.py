# testart: gpu
r"""Randzellen-Matrizen auf der GPU (Z3, v4.2.29): Kernel gegen den früheren numpy-Weg.
Aufruf:  venv\Scripts\python.exe tests\test_cut_cells_gpu.py      (GPU)

Geprüft wird (Doku 21 § 16, 22):
  * Ke je Muster gegen den numpy-Weg (BLAS/einsum/linalg.solve): relativ zum größten Eintrag des Musters <= 1e-12
  * Gbar (= S_G / V) <= 1e-12; R (= -Kii^-1 Kci^T), bezogen auf den größten Eintrag aller Muster, <= max(1e-12, 1e-15 *
    Konditionszahl von Kii): R hängt über Kii^-1 an der Konditionszahl (bis ~1e6 bei einer einzelnen Punktschicht, bei
    nu = 0,499 ~1e8), beide Wege runden dort unterschiedlich; Muster, deren R im numpy-Weg nur Rundungsrauschen ist
    (z. B. ein einzelner Prüfpunkt), haben keinen eigenen Maßstab
  * Muster extrem: leer, voll, ein Prüfpunkt, zufällige Stufen 0…CUT_LEVELS, nahezu leer
  * Ke symmetrisch; Patch-Test (lineares Feld -> alpha = 0) mit R der GPU
"""
import os, sys
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src")); sys.path.insert(0, _ROOT)
from physics import solver as S
from physics.cut_cells_gpu import pattern_matrices

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def konstanten(E, nu, L):
    """Vorberechnete Größen wie in compute_cut_cell_matrices."""
    C = S.get_material_C_matrix(E, nu)
    h = S._spacing(L)
    detJ = np.prod(h) / 8.0
    pts = np.array([(a, b, c) for a in S.GP3 for b in S.GP3 for c in S.GP3])
    w = np.array([S.GW3[i] * S.GW3[j] * S.GW3[k] for i in range(3) for j in range(3) for k in range(3)])
    wd = w * detJ
    Bg = np.stack([S._B_matrix(*p, h) for p in pts]); Gg = np.stack([S._G_matrix(*p, h) for p in pts])
    K_flat = np.einsum('gki,kl,glj,g->gij', Bg, C, Bg, wd).reshape(27, -1)
    A_BG = np.einsum('gki,kl,glj,g->gij', Bg, C, Gg, wd).reshape(27, -1)
    A_GG = np.einsum('gki,kl,glj,g->gij', Gg, C, Gg, wd).reshape(27, -1)
    SB = (Bg * wd[:, None, None]).reshape(27, -1)
    SG = (Gg * wd[:, None, None]).reshape(27, -1)
    Kii_full = A_GG.sum(axis=0).reshape(9, 9)
    return dict(C=C, wd=wd, K_flat=K_flat, A_BG=A_BG, A_GG=A_GG, SB=SB, SG=SG, Kii_full=Kii_full,
                K_std=S.get_hexahedron_stiffness(E, nu, L))


def referenz_numpy(ins, k):
    """Früherer Weg (bis v4.2.28): numpy mit BLAS-Produkten, einsum und linalg.solve."""
    C, wd = k["C"], k["wd"]
    Ke = np.empty((len(ins), 24, 24))
    Ke[:] = (ins @ k["K_flat"]).reshape(-1, 24, 24)
    V = np.maximum(ins @ wd, 1e-30)[:, None, None]
    sB = (ins @ k["SB"]).reshape(-1, 6, 24); sG = (ins @ k["SG"]).reshape(-1, 6, 9)
    Kci = (ins @ k["A_BG"]).reshape(-1, 24, 9) - np.einsum('nki,kl,nlj->nij', sB, C, sG) / V
    Kii = (ins @ k["A_GG"]).reshape(-1, 9, 9) - np.einsum('nki,kl,nlj->nij', sG, C, sG) / V
    Kii = Kii + 1e-6 * k["Kii_full"]
    R = -np.linalg.solve(Kii, np.transpose(Kci, (0, 2, 1)))
    Ke += Kci @ R
    Ke = 0.5 * (Ke + np.transpose(Ke, (0, 2, 1)))
    Ke += k["K_std"] * 1e-4
    return Ke, R, sG / V, np.linalg.cond(Kii)


def muster(n, rng):
    ins = np.zeros((n, 27))
    ins[0] = 0.0
    ins[1] = 1.0
    ins[2, 13] = 1.0                                           # nur der mittlere Prüfpunkt
    ins[3, :] = 0.25; ins[4, :] = 0.0; ins[4, 0] = 0.25      # nahezu leer
    ins[5:] = np.round(rng.random((n - 5, 27)) * 4) / 4        # Stufen 0, 1/4 … 1
    # Ebenenschnitte (wie an realen Flächen): Füllung nur auf einer Seite
    idx = np.arange(27).reshape(3, 3, 3)
    for i in range(6, min(n, 6 + 40)):
        ax = rng.integers(0, 3); cut = rng.integers(0, 4)
        f = np.zeros((3, 3, 3))
        sl = [slice(None)] * 3; sl[ax] = slice(0, cut); f[tuple(sl)] = 1.0
        ins[i] = f.ravel()
    return ins


for (E, NU, L) in ((210000.0, 0.3, 1.0), (113800.0, 0.342, (0.3738, 0.3738, 0.3743)), (70000.0, 0.499, 2.5)):
    rng = np.random.default_rng(1)
    ins = muster(3000, rng)
    k = konstanten(E, NU, L)
    Ke, R, Gb, _ = None, None, None, None
    Ke, R, Gb = pattern_matrices(ins, k["K_flat"], k["A_BG"], k["A_GG"], k["SB"], k["SG"], k["wd"], k["C"], k["Kii_full"], k["K_std"])
    Ke0, R0, Gb0, cond = referenz_numpy(ins, k)
    sc = np.max(np.abs(Ke0), axis=(1, 2))
    dKe = np.max(np.abs(Ke - Ke0), axis=(1, 2)) / sc
    dGb = np.max(np.abs(Gb - Gb0), axis=(1, 2)) / np.maximum(np.max(np.abs(Gb0), axis=(1, 2)), 1e-300)
    sR = np.max(np.abs(R0))                                    # Maßstab: größter Eintrag aller Muster
    dR = np.max(np.abs(R - R0), axis=(1, 2)) / sR
    tag = f"E={E:g} nu={NU}"
    check(f"Ke gegen numpy ({tag}, {len(ins)} Muster)", dKe.max() <= 1e-12, f"max rel {dKe.max():.1e}")
    check(f"Gbar gegen numpy ({tag})", dGb.max() <= 1e-12, f"max rel {dGb.max():.1e}")
    # Muster mit mathematisch R = 0 (ein einzelner Prüfpunkt: Kci = 0 exakt): beide Wege liefern nur Rundungsrauschen
    null = np.max(np.abs(R0), axis=(1, 2)) < 1e-6 * sR
    check(f"R gegen numpy, Schranke max(1e-12, 1e-15 · cond(Kii)) ({tag})", np.all((dR <= np.maximum(1e-12, 1e-15 * cond))[~null]),
          f"max rel {dR[~null].max():.1e}, davon > 1e-12: {(dR[~null] > 1e-12).sum()}, max cond {cond.max():.1e}, "
          f"max rel/cond {np.max(dR[~null] / cond[~null]):.1e}")
    check(f"R der {int(null.sum())} Muster mit R = 0 nur Rauschen ({tag})",
          np.all(np.abs(R[null]) <= 1e-10 * sR) and np.all(np.abs(R0[null]) <= 1e-10 * sR),
          f"max |R| {np.abs(R[null]).max() / sR:.1e}, numpy {np.abs(R0[null]).max() / sR:.1e} (relativ zum größten R)")
    check(f"Ke symmetrisch ({tag})", np.max(np.abs(Ke - np.transpose(Ke, (0, 2, 1))), axis=(1, 2)).max() <= 1e-12 * sc.max())

# Patch-Test: lineares Verschiebungsfeld -> alpha = R u = 0 (Muster mit nennenswerter Füllung)
E, NU, L = 210000.0, 0.3, 1.0
k = konstanten(E, NU, L)
ins = muster(400, np.random.default_rng(2))
Ke, R, Gb = pattern_matrices(ins, k["K_flat"], k["A_BG"], k["A_GG"], k["SB"], k["SG"], k["wd"], k["C"], k["Kii_full"], k["K_std"])
NODES = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
A = np.random.default_rng(0).normal(size=(3, 3))
u = (NODES @ A.T).ravel()
voll = (ins @ k["wd"]) > 0.05 * k["wd"].sum()
err = np.abs(np.einsum("pij,j->pi", R[voll], u)).max()
check("Patch-Test (lineares Feld -> alpha = 0) mit R der GPU", err < 1e-9, f"{int(voll.sum())} Muster, max |alpha| {err:.1e}")

print("\nGESAMT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
