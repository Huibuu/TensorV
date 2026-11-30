# testart: cpu
"""Z2 (Geschwindigkeitsrunde): compute_invariants (ein GPU-Durchgang für Von Mises, Worst Principal und Hauptwerte)
gegen die bisherigen Einzelfunktionen compute_von_mises / compute_principals / compute_principal_values.
Aufruf: venv\\Scripts\\python.exe tests\\test_invarianten.py

Geprüft: Spannungen und Dehnungen, Querkontraktion skalar und je Zeile (Datentyp wie vorher), NaN-Zeilen,
leere Eingabe, entartete Tensoren (Null, hydrostatisch, reiner Schub). Toleranz: relativ 1e-6 zum Größtwert
(Float32-Rundung; Hauptwerte und Worst Principal laufen durch denselben wp.eig3-Aufruf und sind bitgleich).
"""
import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import src.physics.solver as S                                          # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    m = np.isnan(a) | np.isnan(b)
    if not np.array_equal(np.isnan(a), np.isnan(b)):
        return np.inf
    d = np.abs(np.where(m, 0.0, a - b))
    return float(d.max() / max(np.abs(np.where(m, 0.0, b)).max(), 1e-30)) if d.size else 0.0


rng = np.random.default_rng(7)
N = 200_000
sig = rng.normal(0.0, 150.0, (N, 6)).astype(np.float32)
eps = rng.normal(0.0, 1e-3, (N, 6)).astype(np.float32)
sig[:5] = 0.0                                                           # Null
sig[5, :3] = 100.0; sig[5, 3:] = 0.0                                    # hydrostatisch
sig[6, :3] = 0.0; sig[6, 3] = 80.0; sig[6, 4:] = 0.0                    # reiner Schub
sig[7, 0] = np.nan                                                      # NaN-Zeile
eps[7, 0] = np.nan

# Spannungen
vm, wp_, p = S.compute_invariants(sig, with_p=True)
ref_vm = S.compute_von_mises(sig)
ref_wp = S.compute_principals(sig)
ref_p = S.compute_principal_values(sig)
check("Spannung: Von Mises", rel(vm, ref_vm) <= 1e-6, f"{rel(vm, ref_vm):.2e}, dtype {vm.dtype} vs {ref_vm.dtype}")
check("Spannung: Datentyp Von Mises wie vorher", vm.dtype == ref_vm.dtype)
check("Spannung: Worst Principal bitgleich", np.array_equal(wp_, ref_wp, equal_nan=True))
check("Spannung: Hauptwerte bitgleich", np.array_equal(p, ref_p, equal_nan=True))
check("Spannung: Hauptwerte absteigend", bool(np.all(p[8:, 0] >= p[8:, 1]) and np.all(p[8:, 1] >= p[8:, 2])))
check("Spannung: NaN-Zeile bleibt NaN", bool(np.isnan(vm[7]) and np.isnan(wp_[7]) and np.all(np.isnan(p[7]))))

# Dehnungen, Querkontraktion skalar
for nu in (0.3, np.float64(0.33)):
    vm_e, wp_e, p_e = S.compute_invariants(eps, is_strain=True, with_p=True, nu=nu)
    ref = S.compute_von_mises(eps, is_strain=True, nu=nu)
    check(f"Dehnung nu={nu!r}: Von Mises", rel(vm_e, ref) <= 1e-6 and vm_e.dtype == ref.dtype,
          f"{rel(vm_e, ref):.2e}, dtype {vm_e.dtype} vs {ref.dtype}")
    check(f"Dehnung nu={nu!r}: Worst Principal bitgleich", np.array_equal(wp_e, S.compute_principals(eps, is_strain=True), equal_nan=True))
    check(f"Dehnung nu={nu!r}: Hauptwerte bitgleich", np.array_equal(p_e, S.compute_principal_values(eps, is_strain=True), equal_nan=True))

# Dehnungen, Querkontraktion je Zeile (Baugruppe, float64)
nu_row = rng.uniform(0.25, 0.35, N)
vm_r, _, _ = S.compute_invariants(eps, is_strain=True, nu=nu_row)
ref = S.compute_von_mises(eps, is_strain=True, nu=nu_row)
check("Dehnung nu je Zeile: Von Mises", rel(vm_r, ref) <= 1e-6 and vm_r.dtype == ref.dtype,
      f"{rel(vm_r, ref):.2e}, dtype {vm_r.dtype} vs {ref.dtype}")

# ohne Hauptwerte, leere Eingabe
vm0, wp0, p0 = S.compute_invariants(sig)
check("ohne with_p: keine Hauptwerte, Rest gleich", p0 is None and np.array_equal(wp0, wp_, equal_nan=True)
      and np.array_equal(vm0, vm, equal_nan=True))
e_vm, e_wp, e_p = S.compute_invariants(np.zeros((0, 6), np.float32), with_p=True)
check("leere Eingabe", len(e_vm) == 0 and len(e_wp) == 0 and e_p.shape == (0, 3))

print("\nGESAMT: " + ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
