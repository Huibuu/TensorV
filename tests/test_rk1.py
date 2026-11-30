# testart: gpu
"""RK1 (Runde R, Doku 57 § 2.1): Rapid-Kern – Lager im CPU-Ersatzweg, Nulllast-Schritt, Lager je Lastschritt, Übermaß,
elastische Bettung nur senkrecht, NaN-Schutz. Rechenweg wie im GUI (tests/gui_like.py).
Aufruf:  venv/Scripts/python.exe tests/test_rk1.py [--nur R2,R4,R5,R6,R8,NAN]

  R2   Lagerfedern im CPU-Ersatzweg der Zellsuche (GpuLocator abgeschaltet) = GPU-Weg: gleiche Federzeilen (Zellen,
       Gewichte), Verschiebung ±1e-6 relativ
  R4   Entlastungsschritt (Schritt 2 Faktor 0, ohne Kontakt): Verschiebung 0 (≤ 1e-9 der Verschiebung von Schritt 1)
  R5   Lager je Lastschritt: Schritt 1 Wegvorgabe −0,05 mm in x, Schritt 2 x „frei“ + Kraft F in x → Schritt 2 hängt nur
       an der Kraft (Handrechnung Zugstab u = F·L/(E·A), ±2 %), Schritt 1 Weg = Vorgabe
  R6   Presssitz radiales Übermaß 0,015 mm (< close_gap 0,02 mm): Fugendruck nach Lamé (EVZ) ±5 %
  R8   elastische Bettung nur senkrecht: eine Federzeile je Stützpunkt in Flächennormale; gebettete Platte unter
       gleichmäßigem Druck w = p/c (Winkler, ±2 %), Kippen unter außermittiger Last θ = F·e/(c·I) (±5 %)
  NAN  NumerikFehler bei NaN in der Lastseite (run_pcg bricht sofort ab, keine 150 Runden)
"""
import argparse
import os
import sys

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import gui_like as G                                                     # noqa: E402
from src.physics import solver as S                                      # noqa: E402
from src.physics import field_mapping_gpu as FMG                         # noqa: E402
from build123d import Box, Cylinder, Align, Pos                          # noqa: E402

ok = True
MIN3 = (Align.MIN,) * 3
STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85}
KVEK = "Kraft Vektor X,Y,Z (N)"
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
BETT = "Elastisch gebettet (Bettung N/mm³)"


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" – {info}" if info else ""), flush=True)


def flaeche(parts, axis, value, part=None):
    return G.faces(parts, G.plane_at(axis, value), part=part)


def rel_feld(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    return float(np.linalg.norm(a - b) / max(np.linalg.norm(b), 1e-300))


# --------------------------------------------------------------------------------------------------------- R2
def test_r2():
    """CPU-Ersatzweg der Zellsuche: Lagerzeilen und Verschiebung wie im GPU-Weg."""
    parts = G.import_shapes([Box(20, 10, 4, align=MIN3)])
    vox, pitch = G.voxelize(parts, 40)
    bcs = [G.bc("support", BETT, "", flaeche(parts, 2, 0.0), bedding=50.0),
           G.bc("support", GLEIT, "", flaeche(parts, 0, 0.0)), G.bc("support", GLEIT, "", flaeche(parts, 1, 0.0)),
           G.bc("force", KVEK, [0.0, 0.0, -2000.0], flaeche(parts, 2, 4.0))]
    zeilen = []
    alt = S.WarpSolver._support_rows

    def mit(self_, *a, **k):
        r_ = alt(self_, *a, **k)
        zeilen.append(r_)
        return r_
    S.WarpSolver._support_rows = mit
    try:
        r_gpu = G.solve(parts, vox, pitch, bcs, material=STAHL)
        z_gpu = zeilen[:]
        zeilen.clear()
        grenze = FMG.GpuLocator.MAX_GRID
        FMG.GpuLocator.MAX_GRID = -1                      # erzwingt den CPU-Weg (VoxelFieldMapper._gpu = None)
        try:
            from src.physics.field_mapping import VoxelFieldMapper
            m_ = VoxelFieldMapper(vox)
            umsortiert = m_._gpu is None and not np.array_equal(np.asarray(m_.cell_ids), np.arange(len(m_.cell_ids)))
            r_cpu = G.solve(parts, vox, pitch, bcs, material=STAHL)
        finally:
            FMG.GpuLocator.MAX_GRID = grenze
        z_cpu = zeilen[:]
    finally:
        S.WarpSolver._support_rows = alt
    check("R2: CPU-Weg sortiert die Zellen um (Prüfung aussagekräftig)", umsortiert)
    gleich = (len(z_gpu) == len(z_cpu) == 1 and z_gpu[0] is not None and z_cpu[0] is not None
              and np.array_equal(z_gpu[0][2], z_cpu[0][2]) and np.array_equal(z_gpu[0][0], z_cpu[0][0])
              and np.allclose(z_gpu[0][1], z_cpu[0][1], rtol=0, atol=1e-12) and np.allclose(z_gpu[0][3], z_cpu[0][3]))
    check("R2: gleiche Lagerzeilen (Zellen, Knoten, Gewichte, Steifigkeit)", gleich,
          f"Zeilen GPU {len(z_gpu[0][3]) if z_gpu and z_gpu[0] is not None else 0}, "
          f"CPU {len(z_cpu[0][3]) if z_cpu and z_cpu[0] is not None else 0}")
    du = rel_feld(r_cpu["displacements"], r_gpu["displacements"])
    check("R2: gleiche Verschiebung (±1e-6 relativ)", du <= 1e-6, f"Abweichung {du:.1e}")


# --------------------------------------------------------------------------------------------------------- R4
def test_r4():
    """Entlastungsschritt: Last in Schritt 1, Faktor 0 in Schritt 2 → Verschiebung 0."""
    parts = G.import_shapes([Box(40, 10, 10, align=MIN3)])
    vox, pitch = G.voxelize(parts, 40)
    bcs = [G.bc("support", "Fest (XYZ gesperrt)", "", flaeche(parts, 0, 0.0)),
           G.bc("force", KVEK, [0.0, 0.0, -500.0], flaeche(parts, 0, 40.0), schritte={"1": 1.0, "2": 0.0})]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    u1 = float(np.max(np.abs(np.asarray(r["schritte"][0]["displacements"]))))
    u2 = float(np.max(np.abs(np.asarray(r["displacements"]))))
    check("R4: Schritt 1 verformt", u1 > 1e-3, f"|u|max {u1:.4e} mm")
    check("R4: Entlastungsschritt Verschiebung 0 (≤ 1e-9·u₁)", u2 <= 1e-9 * u1, f"|u|max {u2:.3e} mm (Schritt 1 {u1:.3e})")


# --------------------------------------------------------------------------------------------------------- R5
def test_r5():
    """Wegvorgabe in Schritt 1, Richtung x in Schritt 2 frei + Kraft (Anwenderwunsch)."""
    L_, A_ = 40.0, 10.0 * 10.0
    parts = G.import_shapes([Box(L_, 10, 10, align=MIN3)])
    vox, pitch = G.voxelize(parts, 48)
    F = 2000.0
    u_soll = F * L_ / (STAHL["E"] * A_)                                  # Zugstab (Querdehnung frei): 3,81e-3 mm
    # Wurzel x = 0 nur in x gesperrt (gleitend) und ein Punkt-artiges Halten über Symmetrieebenen y = 0, z = 0
    bcs = [G.bc("support", GLEIT, "", flaeche(parts, 0, 0.0)), G.bc("support", GLEIT, "", flaeche(parts, 1, 0.0)),
           G.bc("support", GLEIT, "", flaeche(parts, 2, 0.0)),
           G.bc("displacement", "Verschiebung Vektor (mm)", [-0.05, 0.0, 0.0], flaeche(parts, 0, L_),
                art="verschiebung_vektor", schritte={"1": {"faktor": 1.0}, "2": {"faktor": 0.0, "frei": [True, True, True]}}),
           G.bc("force", KVEK, [F, 0.0, 0.0], flaeche(parts, 0, L_), schritte={"1": 0.0, "2": 1.0})]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    P = vox.points
    ende = np.abs(P[:, 0] - L_) < 1e-6
    u1 = float(np.mean(np.asarray(r["schritte"][0]["displacements"])[ende, 0]))
    u2 = float(np.mean(np.asarray(r["displacements"])[ende, 0]))
    check("R5: Schritt 1 Wegvorgabe −0,05 mm", abs(u1 + 0.05) <= 1e-6, f"u_x {u1:.6f} mm")
    check("R5: Schritt 2 x frei + Kraft: u = F·L/(E·A) (±2 %)", abs(u2 / u_soll - 1) <= 0.02,
          f"u_x {u2:.5e} mm (Soll {u_soll:.5e}, {100 * (u2 / u_soll - 1):+.2f} %)")


# --------------------------------------------------------------------------------------------------------- R6
def test_r6():
    """Presssitz: radiales Übermaß 0,015 mm (kleiner als close_gap 0,02 mm) erzeugt den Fugendruck nach Lamé."""
    b_, c_, L_, d_ = 10.0, 20.0, 10.0, 0.015
    E, nu = STAHL["E"], STAHL["nu"]
    # EVZ, gleicher Werkstoff, Vollwelle: Übermaß wie freie Wärmedehnung (1+ν)·α·ΔT·b → p = E·δ·(c²−b²)/(2(1−ν²)·b·c²)
    p_ = E * d_ * (c_ ** 2 - b_ ** 2) / (2 * (1 - nu) * (1 + nu) * b_ * c_ ** 2)
    bolzen = Cylinder(b_ + d_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Box(b_ + 1, b_ + 1, L_, align=MIN3)
    huelse = (Cylinder(c_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))
              - Cylinder(b_, L_, align=(Align.CENTER, Align.CENTER, Align.MIN))) & Box(c_, c_, L_, align=MIN3)
    parts = G.import_shapes([bolzen, huelse])
    bcs = []
    for q in (0, 1):
        for ax in (0, 1, 2):
            bcs.append(G.bc("support", GLEIT, "", flaeche(parts, ax, 0.0, part=q)))
        bcs.append(G.bc("support", GLEIT, "", flaeche(parts, 2, L_, part=q)))
    vox, pitch = G.voxelize(parts, 64)
    r = G.solve(parts, vox, pitch, bcs, material=STAHL,
                contacts=[{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2, "close_gap": 0.02}])
    ct = r["contact"]
    pr = np.asarray(ct["pressure"], dtype=np.float64)
    ang = np.degrees(np.arctan2(ct["slave_points"][:, 1], ct["slave_points"][:, 0]))
    zz = ct["slave_points"][:, 2]
    innen = (ang > 10) & (ang < 80) & (zz > 2) & (zz < L_ - 2)
    p_fe = float(np.mean(pr[innen])) if np.any(innen) else 0.0
    check("R6: Presssitz 0,015 mm – Fugendruck nach Lamé (±5 %)", ct["converged"] and abs(p_fe / p_ - 1) <= 0.05,
          f"p = {p_fe:.2f} MPa (Soll {p_:.2f}, {100 * (p_fe / p_ - 1):+.2f} %), {int(innen.sum())} Punkte")


# --------------------------------------------------------------------------------------------------------- R8
def test_r8():
    """Elastische Bettung nur senkrecht (Winkler)."""
    a_, t_, c_b = 20.0, 4.0, 2.0                        # Platte 20 × 20 × 4, Bettung 2 N/mm³ (Platte gegen Bettung starr)
    parts = G.import_shapes([Box(a_, a_, t_, align=MIN3)])
    vox, pitch = G.voxelize(parts, 40)
    zeilen = []
    alt = S.WarpSolver._support_rows

    def mit(self_, *a, **k):
        r_ = alt(self_, *a, **k)
        zeilen.append((k.get("bedding"), r_))
        return r_
    S.WarpSolver._support_rows = mit
    try:
        F = 800.0                                         # p = 2 MPa → w = p/c = 1 mm
        bett = G.bc("support", BETT, "", flaeche(parts, 2, 0.0), bedding=c_b)
        r = G.solve(parts, vox, pitch, [bett, G.bc("force", KVEK, [0.0, 0.0, -F], flaeche(parts, 2, t_))], material=STAHL)
        # außermittig: Steg 4 × 20 × 1 am Rand (x = 16…20) auf derselben Platte, Kraft auf den Steg → Exzentrizität 8 mm
        teile_m = G.import_shapes([Box(a_, a_, t_, align=MIN3) + Pos(a_ - 4.0, 0, t_) * Box(4.0, a_, 1.0, align=MIN3)])
        vox_m, pitch_m = G.voxelize(teile_m, 40)
        r_m = G.solve(teile_m, vox_m, pitch_m, [G.bc("support", BETT, "", flaeche(teile_m, 2, 0.0), bedding=c_b),
                                                G.bc("force", KVEK, [0.0, 0.0, -F], flaeche(teile_m, 2, t_ + 1.0))],
                      material=STAHL)
    finally:
        S.WarpSolver._support_rows = alt
    rows = [z_ for b_, z_ in zeilen if b_ is not None and z_ is not None]
    n_pkt = len(np.unique(rows[0][2][:, 0])) if rows else 0
    n_z = len(rows[0][3]) if rows else 0
    nrm_ok = bool(rows) and np.allclose(np.abs(rows[0][1][:, :8, :].sum(axis=1)), [0.0, 0.0, 1.0], atol=1e-9)
    check("R8: eine Federzeile je Stützpunkt, Richtung = Flächennormale", rows and n_z == n_pkt and nrm_ok,
          f"{n_z} Zeilen für {n_pkt} Stützpunkte")
    P = vox.points
    oben = np.abs(P[:, 2] - t_) < 1e-6
    w = -float(np.mean(np.asarray(r["displacements"])[oben, 2]))
    w_soll = F / (a_ * a_) / c_b
    check("R8: gleichmäßiger Druck w = p/c (Winkler, ±2 %)", abs(w / w_soll - 1) <= 0.02,
          f"w {w:.5f} mm (Soll {w_soll:.5f}, {100 * (w / w_soll - 1):+.2f} %)")
    Pm = vox_m.points
    unten = np.abs(Pm[:, 2]) < 1e-6
    uz = np.asarray(r_m["displacements"])[unten, 2]
    th = float(np.polyfit(Pm[unten, 0] - a_ / 2, uz, 1)[0])  # Last bei x = 18 drückt +x tiefer: uz = −w − θ·(x − 10)
    th = -th
    th_soll = F * 8.0 / (c_b * a_ * a_ ** 3 / 12.0)
    check("R8: Kippen unter außermittiger Last θ = F·e/(c·I) (±5 %)", abs(th / th_soll - 1) <= 0.05,
          f"θ {th:.5e} rad (Soll {th_soll:.5e}, {100 * (th / th_soll - 1):+.2f} %)")


# --------------------------------------------------------------------------------------------------------- NAN
def test_nan():
    """NaN in der Last → NumerikFehler sofort (statt 150 Kontaktrunden mit NaN)."""
    parts = G.import_shapes([Box(20, 10, 10, align=MIN3)])
    vox, pitch = G.voxelize(parts, 20)
    bcs = [G.bc("support", "Fest (XYZ gesperrt)", "", flaeche(parts, 0, 0.0)),
           G.bc("force", KVEK, [0.0, 0.0, float("nan")], flaeche(parts, 0, 20.0))]
    meldung = ""
    try:
        G.solve(parts, vox, pitch, bcs, material=STAHL)
    except Exception as e:                                # noqa: BLE001 – Art und Text werden geprüft
        meldung = f"{type(e).__name__}: {e}"
    check("NAN: ungültige Last bricht mit klarer Meldung ab", "NaN" in meldung or "ungültig" in meldung.lower(),
          meldung[:200] or "kein Abbruch")

    # NaN mitten in der Kontaktrechnung (Kontaktbeiwerte einmal ungültig): Teilschritt zurücksetzen, halbieren, Ergebnis
    # endlich und gleich der Rechnung ohne Störung (±1e-6), Hinweis an die Oberfläche
    from src.physics import contact as CT
    teile = G.import_shapes([Box(10, 10, 10, align=MIN3), Pos(0, 0, 10) * Box(10, 10, 10, align=MIN3)])
    vox2, pitch2 = G.voxelize(teile, 20)
    bcs2 = [G.bc("support", "Fest (XYZ gesperrt)", "", flaeche(teile, 2, 0.0, part=0)),
            G.bc("support", GLEIT, "", flaeche(teile, 0, 0.0, part=1)), G.bc("support", GLEIT, "", flaeche(teile, 1, 0.0, part=1)),
            G.bc("force", KVEK, [0.0, 0.0, -5000.0], flaeche(teile, 2, 20.0, part=1))]
    kontakt = [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}]
    r0 = G.solve(teile, vox2, pitch2, bcs2, material=STAHL, contacts=kontakt)
    alt = CT.ContactModel.rhs_coefficients
    aufrufe = [0]

    def gestoert(self_):
        c_ = alt(self_)
        aufrufe[0] += 1
        return c_ * np.nan if aufrufe[0] == 2 else c_
    CT.ContactModel.rhs_coefficients = gestoert
    try:
        r1 = G.solve(teile, vox2, pitch2, bcs2, material=STAHL, contacts=kontakt)
    finally:
        CT.ContactModel.rhs_coefficients = alt
    u1 = np.asarray(r1["displacements"], dtype=np.float64)
    du = rel_feld(u1, r0["displacements"])
    hinweis = any("Teilschritt verkleinert" in str(w_.get("title", "")) for w_ in (r1.get("model_warnings") or []))
    check("NAN: NaN in den Kontaktgrößen → Teilschritt zurückgesetzt und halbiert, Ergebnis wie ungestört (±1e-6)",
          np.all(np.isfinite(u1)) and du <= 1e-6 and hinweis and r1["contact"]["converged"],
          f"Abweichung {du:.1e}, Hinweis {hinweis}, Kontakt konvergiert {r1['contact']['converged']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", default="")
    a = ap.parse_args()
    nur = {x.strip().upper() for x in a.nur.split(",") if x.strip()}

    def an(n):
        return not nur or n in nur
    for n_, f_ in (("R2", test_r2), ("R4", test_r4), ("R5", test_r5), ("R6", test_r6), ("R8", test_r8), ("NAN", test_nan)):
        if an(n_):
            print(f"--- {n_}", flush=True)
            try:
                f_()
            except Exception as e:                        # noqa: BLE001 – Absturz eines Abschnitts = FAIL, weiter
                import traceback
                traceback.print_exc()
                check(f"{n_}: läuft ohne Absturz", False, f"{type(e).__name__}: {e}")
    print("ALLE TESTS OK" if ok else "FEHLER", flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)
