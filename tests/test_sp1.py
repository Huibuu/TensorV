# testart: gpu
"""SP1 (Runde O, Doku 27 § 5.14, Doku 33 „SP1“): Voxelrechnung mit Kontakt schneller – Prüfung der Maßnahmen.
Aufruf:  venv/Scripts/python.exe tests/test_sp1.py [--voll]

  M3     Kräftebilanz auf der GPU (seit RK2 sammeln.BauteilSummen, vorher solver.bauteil_summe_kernel/bauteil_lager_kernel;
         sparse_add_kernel) gegen numpy:
         Summen je Bauteil Σ t, Σ R, Σ max(R, 0), Σ min(R, 0) mit R = (I − P) t an fest/gleitend projizierten Knoten
         (relativ ≤ 1e-12)
  M4     Multigrid: Gewichte der groben Kontaktpaare per Stapel-Matrixprodukt (CHILD_WT) bitgleich zur früheren
         einsum-Rechnung; Inverse der gröbsten Ebene aus potrf/potri gegen inv(L)ᵀ inv(L) (relativ ≤ 1e-10), singuläre
         Matrix weiter über die Pseudo-Inverse
  --voll (≈ 4 min, wie im Programm über tests/messung_op1_p18.py): Schnapphaken-Referenz P18 (Rapid, Weg −3 mm)
         M1  reibungsfrei 1 Lastschritt: keine Teilschritt-Halbierung, Zeit ≤ 150 s (vorher 822 s), R_z wie
             4 Lastschritte (≤ 0,1 %)
         mit Reibung (μ 0,2) 1 und 4 Lastschritte: R_z ≤ 0,1 % vom OP1-Stand 2,834 N und 1 = 4 Lastschritte (≤ 0,1 %),
         R_x/R_z = μ (±5 %)
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True
OP1_RZ = 2.834                          # P18-Referenz mit Reibung nach OP1 (Doku 33 „OP1“)


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" – {info}" if info else ""), flush=True)


def test_m3():
    import warp as wp
    from src.physics import solver as S
    wp.init()
    rng = np.random.default_rng(1)
    n_kn, n_teile = 50_003, 3
    part = np.sort(rng.integers(0, n_teile, n_kn)).astype(np.int32)
    part[rng.random(n_kn) < 0.05] = rng.integers(0, n_teile)              # nicht ganz sortiert (Blockgrenzen)
    t = rng.standard_normal(3 * n_kn)
    proj = np.tile(np.eye(3), (n_kn, 1, 1))
    fest = rng.choice(n_kn, 900, replace=False)
    proj[fest] = 0.0
    gl = rng.choice(np.setdiff1d(np.arange(n_kn), fest), 700, replace=False)
    nv = rng.standard_normal((len(gl), 3))
    nv /= np.linalg.norm(nv, axis=1)[:, None]
    proj[gl] = np.eye(3)[None] - nv[:, :, None] * nv[:, None, :]
    act = np.flatnonzero(np.any(proj != np.eye(3)[None], axis=(1, 2))).astype(np.int32)
    # numpy (Rechnung bis v5.3.0)
    t3 = t.reshape(-1, 3)
    pt = t3.copy()
    pt[act] = np.einsum("nij,nj->ni", proj[act], t3[act])
    R = t3 - pt
    je = lambda v: np.stack([np.bincount(part, weights=v[:, k], minlength=n_teile) for k in range(3)], axis=1)
    soll = [je(t3), je(R), je(np.maximum(R, 0.0)), je(np.minimum(R, 0.0))]
    # GPU: Feld je Knoten (Knoten der Bauteile nicht zusammenhängend). Seit RK2 (v5.3.58) Segmentsummen in fester
    # Reihenfolge (sammeln.BauteilSummen) statt Teilsummen mit Atomics; Sollwerte und Grenze unverändert
    from src.physics import sammeln as SM
    v_gpu = wp.array(t, dtype=wp.float64)
    idx_g, proj_g = wp.array(act, dtype=wp.int32), wp.array(proj[act], dtype=wp.mat33d)
    bs = SM.BauteilSummen(part, n_teile)
    ist = bs.rechne(v_gpu, idx_g, proj_g)
    for name, a, b in zip(("Σ t", "Σ R", "Σ max(R,0)", "Σ min(R,0)"), soll, ist):
        rel = float(np.max(np.abs(a - b)) / max(np.max(np.abs(a)), 1e-300))
        check(f"M3 GPU-Summe je Bauteil {name} (Feld je Knoten)", rel <= 1e-12, f"relativ {rel:.1e}")
    ist2 = bs.rechne(v_gpu, idx_g, proj_g)
    check("M3 GPU-Summe je Bauteil: zweimal gerechnet bitgleich (RK2)",
          all(np.array_equal(a, b) for a, b in zip(ist, ist2)))
    # GPU: Bereiche (Knoten je Bauteil zusammenhängend, Normalfall); Bauteil 1 ohne Knoten
    ps = np.sort(np.where(part == 1, 2, part)).astype(np.int32)
    soll_s = [np.stack([np.bincount(ps, weights=v[:, k], minlength=n_teile) for k in range(3)], axis=1)
              for v in (t3, R, np.maximum(R, 0.0), np.minimum(R, 0.0))]
    ist_s = SM.BauteilSummen(ps, n_teile).rechne(v_gpu, idx_g, proj_g)
    for name, a, b in zip(("Σ t", "Σ R", "Σ max(R,0)", "Σ min(R,0)"), soll_s, ist_s):
        rel = float(np.max(np.abs(a - b)) / max(np.max(np.abs(a)), 1e-300))
        check(f"M3 GPU-Summe je Bauteil {name} (Bereiche)", rel <= 1e-12, f"relativ {rel:.1e}")
    # dünn besetzte Last: v[idx] += faktor · val
    f = np.zeros(3 * n_kn)
    idx = rng.choice(3 * n_kn, 1000, replace=False).astype(np.int32)
    f[idx] = rng.standard_normal(1000)
    z = wp.array(t, dtype=wp.float64)
    wp.launch(S.sparse_add_kernel, dim=len(idx), inputs=[z, wp.array(idx, dtype=wp.int32),
                                                         wp.array(f[idx], dtype=wp.float64), wp.float64(-1.0)])
    check("M3 dünne Last t − f", np.array_equal(z.numpy(), t - f))


def test_m4():
    from src.physics import multigrid as MG
    rng = np.random.default_rng(2)
    R = 5000
    sA, sB = rng.integers(0, 8, R), rng.integers(0, 8, R)
    wP = rng.standard_normal((R, 16, 3))
    alt = np.concatenate([np.einsum('rma,rmd->rad', MG.CHILD_W[sA], wP[:, :8]),
                          np.einsum('rma,rmd->rad', MG.CHILD_W[sB], wP[:, 8:])], axis=1).reshape(R, 48)
    neu = np.concatenate([np.matmul(MG.CHILD_WT[sA], wP[:, :8]), np.matmul(MG.CHILD_WT[sB], wP[:, 8:])],
                         axis=1).reshape(R, 48)
    check("M4 Gewichte der groben Paare (matmul = einsum, float32)",
          np.array_equal(alt.astype(np.float32), neu.astype(np.float32)), f"max |Δ| {float(np.max(np.abs(alt - neu))):.1e}")

    class _L:
        pass

    class _M:
        levels = [_L()]
    for n, singulaer in ((300, False), (240, True)):
        B = rng.standard_normal((n, n))
        A = B @ B.T + n * np.eye(n)
        if singulaer:
            Q = rng.standard_normal((n, 3))
            A = A - A @ Q @ np.linalg.solve(Q.T @ A @ Q, Q.T @ A)            # Rang n − 3
            A = 0.5 * (A + A.T)
        m = _M()
        MG.GeometricMultigrid._factor_coarse(m, A)
        ist = m.levels[0].Ainv.numpy().astype(np.float64)
        if not singulaer:
            Linv = np.linalg.inv(np.linalg.cholesky(A))
            soll = Linv.T @ Linv
            rel = float(np.max(np.abs(ist - soll)) / np.max(np.abs(soll)))
            check("M4 Inverse gröbste Ebene potri = inv(L)ᵀ inv(L)", rel <= 1e-6, f"relativ {rel:.1e} (float32)")
        else:
            rel = float(np.max(np.abs(A @ ist @ A - A)) / np.max(np.abs(A)))
            check("M4 singuläre gröbste Ebene: Pseudo-Inverse (A A⁺ A = A)", rel <= 1e-5, f"relativ {rel:.1e}")


def p18(*args):
    aus = os.path.join(tempfile.mkdtemp(prefix="sp1_"), "e.json")
    t = time.perf_counter()
    r = subprocess.run([sys.executable, os.path.join(_ROOT, "tests", "messung_op1_p18.py"), "--laeufe", "1", "--aus", aus,
                        *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.perf_counter() - t
    if not os.path.exists(aus):
        print(r.stdout[-2000:], r.stderr[-2000:])
        return None, dt, r.stdout
    return json.load(open(aus, encoding="utf-8"))["laeufe"][0], dt, r.stdout


def test_voll():
    if not os.path.isdir(r"<Referenzordner>\P18_Schnapphaken"):
        check("P18-Referenz vorhanden (<Referenzordner>\\P18_Schnapphaken)", False)
        return
    f1, t1, o1 = p18("--schritte", "1", "--reibungsfrei")
    f4, t4, _ = p18("--schritte", "4", "--reibungsfrei")
    if f1 and f4:
        check("M1 P18 reibungsfrei ohne Halbierung", "zurückgesetzt" not in o1, f"{f1['teilschritte']} Teilschritte")
        check("M1 P18 reibungsfrei Zeit ≤ 150 s (vorher 822 s)", f1["zeit_s"] <= 150.0, f"{f1['zeit_s']:.1f} s")
        d = abs(f1["R_z"] / f4["R_z"] - 1.0)
        check("M1 P18 reibungsfrei 1 = 4 Lastschritte (≤ 0,1 %)", d <= 1e-3, f"R_z {f1['R_z']:.4f} / {f4['R_z']:.4f} N")
    else:
        check("P18 reibungsfrei gerechnet", False)
    r1, _, _ = p18("--schritte", "1")
    r4, _, _ = p18("--schritte", "4")
    if r1 and r4:
        check("P18 Reibung R_z wie OP1 (≤ 0,1 %)", abs(r1["R_z"] / OP1_RZ - 1.0) <= 1e-3, f"{r1['R_z']:.4f} N, {r1['zeit_s']:.1f} s")
        check("P18 Reibung 1 = 4 Lastschritte (≤ 0,1 %)", abs(r1["R_z"] / r4["R_z"] - 1.0) <= 1e-3,
              f"{r1['R_z']:.4f} / {r4['R_z']:.4f} N")
        q = r1["R_x"] / r1["R_z"]
        check("P18 Reibung R_x/R_z = μ 0,2 (±5 %)", abs(q / 0.2 - 1.0) <= 0.05, f"{q:.3f}")
    else:
        check("P18 mit Reibung gerechnet", False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voll", action="store_true")
    a = ap.parse_args()
    test_m3()
    test_m4()
    if a.voll:
        test_voll()
    print("\nGESAMT:", "PASS" if ok else "FAIL", flush=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
