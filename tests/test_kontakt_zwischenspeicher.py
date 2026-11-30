# testart: gpu
"""Kontakt schneller (ab v4.2.29, Paket Z6, Doku 25 § 4/§ 3, Doku 33 „Z6“).
Aufruf: venv\\Scripts\\python.exe tests\\test_kontakt_zwischenspeicher.py      (GPU)

Geprüft wird:
  * Abtastung der Kontaktflächen (`contact._sample_surface`) bitgleich zur bisherigen Rechnung
    (`field_mapping.subdivide_long_triangles` + Zusammenfassen über np.unique) – an Flächen mit langen, schmalen
    Dreiecken (grob tessellierter Zylinder, Gewinde-ähnliche Wendel) und an einer Kugel;
  * Kontakt-Geometrie im Zwischenspeicher (`ContactModel` je Netz, `reset()` je Rechnung): Kraft ändern → erneut lösen
    im selben Fenster nutzt die Geometrie wieder, das Ergebnis ist gleich einer frischen Rechnung in einem NEUEN Prozess
    (Kontaktstatus je Punkt identisch, u ≤ 1e-7, σ_vM ≤ 2e-6 relativ, Iterationen nicht mehr) – reibungsfrei (K4) und
    mit Reibung (K5, Gleiten dreht die Zeilenrichtungen; reset() muss sie zurückstellen);
  * Zwischenrunden mit lockerer Toleranz: die letzte Kontaktrunde ist eine volle Runde (1e-8), Residuum der Lösung ≤ 1e-8.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CASES = os.path.join(ROOT, "validation", "cases")
TOL_U = 1e-7
TOL_S = 2e-6
# Fall, Index der Kraft, neue Kraft
SZENARIEN = {"k4": ("K4_Hertz_Zylinder", 5, [0.0, 0.0, -15000.0]),
             "k5": ("K5_Reibung_Gleiten", 2, [0.0, 0.0, -12000.0])}


def projektdatei(fall, work):
    d = json.load(open(os.path.join(CASES, fall + ".json"), encoding="utf-8"))
    shutil.copy(os.path.join(CASES, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    pfad = os.path.join(work, fall + ".json")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    return pfad


def felder(w):
    r = w.computed_results
    c = r.get("contact") or {}
    return {"u": np.asarray(r["displacements"], dtype=np.float64), "vm": np.asarray(r["nodal_stress_vm"], dtype=np.float64),
            "it": np.array([int(r.get("iterations", -1))]), "status": np.asarray(c.get("status")),
            "rel": np.array([float(r.get("relative_residual", np.nan))])}


def lauf_frisch(name, ausgabe, pfad):
    from src.fem_api import Projekt
    fall, idx, wert = SZENARIEN[name]
    p = Projekt(pfad)
    p.setze_wert(idx, wert)
    p.loese()
    np.savez(ausgabe, **felder(p._w))
    p.schliessen()


if len(sys.argv) > 1 and sys.argv[1] == "--lauf":
    lauf_frisch(sys.argv[2], sys.argv[3], sys.argv[4])
    sys.stdout.flush()
    sys.exit(0)

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


# ----------------------------------------------------------------------------------------------------------------
# 1. Abtastung bitgleich
# ----------------------------------------------------------------------------------------------------------------
import pyvista as pv                                                    # noqa: E402
from src.physics import contact as C                                    # noqa: E402
from src.physics.field_mapping import subdivide_long_triangles          # noqa: E402


def abtastung_bisher(surf, max_edge, max_triangles=1_500_000):
    """Stand bis v4.2.28 (Referenz)."""
    fine = subdivide_long_triangles(surf, max_edge, max_triangles=max_triangles)
    P = np.asarray(fine.points, dtype=np.float64)[fine.faces.reshape(-1, 4)[:, 1:]]
    cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = 0.5 * np.linalg.norm(cr, axis=1)
    ok_ = area > 1e-14
    x, n, a = P[ok_].mean(axis=1), cr[ok_] / (2.0 * area[ok_, None]), area[ok_]
    cell = np.floor((x - x.min(axis=0)) / max_edge).astype(np.int64)
    ax = np.argmax(np.abs(n), axis=1)
    sg = (n[np.arange(len(n)), ax] > 0).astype(np.int64)
    key = (((cell[:, 0] * 1_000_003 + cell[:, 1]) * 1_000_033 + cell[:, 2]) * 6 + ax * 2 + sg)
    _, grp = np.unique(key, return_inverse=True)
    A = np.bincount(grp, weights=a)
    X = np.stack([np.bincount(grp, weights=a * x[:, d]) for d in range(3)], axis=1) / A[:, None]
    Nn = np.stack([np.bincount(grp, weights=a * n[:, d]) for d in range(3)], axis=1)
    Nn /= np.maximum(np.linalg.norm(Nn, axis=1, keepdims=True), 1e-30)
    return X, Nn, A


def wendel(n_um=6, n_seg=40, r=5.0, steigung=1.0, breite=0.8):
    """Schmales Wendelband (lange, spitze Dreiecke wie an einem Gewinde)."""
    t = np.linspace(0.0, 2 * np.pi * n_um, n_um * n_seg + 1)
    inner = np.c_[r * np.cos(t), r * np.sin(t), steigung * t / (2 * np.pi)]
    aussen = np.c_[(r + breite) * np.cos(t), (r + breite) * np.sin(t), steigung * t / (2 * np.pi) + 0.1]
    P = np.vstack([inner, aussen])
    m = len(t)
    F = []
    for i in range(m - 1):
        F += [[3, i, i + 1, m + i], [3, i + 1, m + i + 1, m + i]]
    return pv.PolyData(P, np.array(F).ravel())


flaechen = {"Zylinder grob (30 Segmente)": (pv.Cylinder(radius=10.0, height=40.0, resolution=30).triangulate(), 0.25),
            "Wendel": (wendel(), 0.05),
            "Kugel": (pv.Sphere(radius=3.0, theta_resolution=40, phi_resolution=40), 0.1)}
for name, (s_, e_) in flaechen.items():
    for budget in (1_500_000, 20_000):
        r0 = abtastung_bisher(s_, e_, budget)
        r1 = C._sample_surface(s_, e_, budget)
        gleich = all(a.shape == b.shape and np.array_equal(a, b) for a, b in zip(r0, r1))
        check(f"Abtastung bitgleich zur bisherigen Rechnung: {name}, Budget {budget}", gleich,
              f"{len(r1[0])} Punkte")

# ----------------------------------------------------------------------------------------------------------------
# 2. Kontakt-Geometrie im Zwischenspeicher, Ergebnis = frische Rechnung; 3. letzte Runde voll
# ----------------------------------------------------------------------------------------------------------------
from src.fem_api import Projekt                                         # noqa: E402


def szenario(name):
    fall, idx, wert = SZENARIEN[name]
    work = tempfile.mkdtemp(prefix=f"fem_kontakt_zw_{name}_")
    try:
        pfad = projektdatei(fall, work)
        p = Projekt(pfad)
        w = p._w
        aus1 = io.StringIO()
        with contextlib.redirect_stdout(aus1):
            p.loese()
        a1 = aus1.getvalue()
        runden = [z for z in a1.splitlines() if z.startswith("Kontakt-Iteration ")]
        check(f"[{name}] 1. Rechnung: Kontakt-Geometrie neu aufgebaut", "Kontakt-Geometrie:" in a1
              and "Kontakt-Geometrie aus dem Zwischenspeicher" not in a1)
        check(f"[{name}] letzte Kontaktrunde voll gerechnet (keine Zwischenrunde), Residuum ≤ 1e-8",
              bool(runden) and "Zwischenrunde" not in runden[-1]
              and float(w.computed_results.get("relative_residual", 1.0)) <= 1e-8,
              f"{len(runden)} Runden, davon {sum('Zwischenrunde' in z for z in runden)} Zwischenrunden, Residuum "
              f"{w.computed_results.get('relative_residual'):.1e}")
        p.setze_wert(idx, wert)
        aus2 = io.StringIO()
        with contextlib.redirect_stdout(aus2):
            w.on_solve()
        a2 = aus2.getvalue()
        check(f"[{name}] erneutes Lösen (Kraft geändert): Kontakt-Geometrie aus dem Zwischenspeicher",
              "Kontakt-Geometrie aus dem Zwischenspeicher" in a2)
        a = felder(w)
        ausgabe = os.path.join(work, "frisch.npz")
        r = subprocess.run([sys.executable, "-X", "faulthandler", os.path.abspath(__file__), "--lauf", name, ausgabe, pfad],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0 or not os.path.exists(ausgabe):
            check(f"[{name}] frische Rechnung im neuen Prozess", False, f"Rückgabe {r.returncode}: " + (r.stdout + r.stderr)[-2500:])
        else:
            b = dict(np.load(ausgabe))
            du = float(np.max(np.abs(a["u"] - b["u"])) / max(np.max(np.abs(b["u"])), 1e-300))
            ds = float(np.nanmax(np.abs(a["vm"] - b["vm"])) / max(np.nanmax(np.abs(b["vm"])), 1e-300))
            st = a["status"].shape == b["status"].shape and np.array_equal(a["status"], b["status"])
            check(f"[{name}] Ergebnis = frische Rechnung im neuen Prozess (Kontaktstatus je Punkt, u, σ_vM, Iterationen)",
                  st and du <= TOL_U and ds <= TOL_S and int(a["it"][0]) <= int(b["it"][0]),
                  f"Status gleich {st} ({len(b['status'])} Punkte), max|Δu|/max|u| {du:.1e}, max|Δσ_vM|/max {ds:.1e}, "
                  f"Iterationen {int(a['it'][0])} gegen {int(b['it'][0])}")
        p.schliessen()
    finally:
        shutil.rmtree(work, ignore_errors=True)


for n_ in SZENARIEN:
    szenario(n_)

print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
