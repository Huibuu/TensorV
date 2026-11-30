# testart: gpu
"""Lastschritte (L2a, Doku 48 § 4): Schrittschleife, eingefrorene Schraube, Reibungsgeschichte.
Aufruf:  venv/Scripts/python.exe tests/test_lastschritte.py [--nur N1,LS1,LS2,LS3,LS5,GL1,LS7,LS8,REIHE,ZW,ZWP,EINHEIT,API]

Rechenweg wie im GUI (tests/gui_like.py), Geometrien aus tests/messung_lastschritte.py (Stahl, F_V = 10 000 N, h ≈ 0,5 mm).
Sollwerte und Toleranzen aus Doku 48 § 4 (nicht lockern):
  N1   N = 1 bitgleich: Angaben „schritte“ = {1: 1} bzw. „schritt“ = 1 ändern nichts
  LS1  Hülse, Kraftverhältnis: Schritt 1 F_S = F_V; Schritt 2 (F_A = 5 000 N) F_S = F_V + Φ·F_A = 10 879 N, Hülse −5 879 N
       (2 %), Zusatzkraft Φ·F_A = 879 N (5 %)
  LS2  zwei Würfel reibungsfrei, p/2 + p/2 = p in einem Schritt (u, σ ≤ 1e-5 relativ), σzz = −p (3 %)
  LS3  Überlappstoß, Schritt 2 ohne Last = Schritt 1 (u, Kontaktkräfte, Schraubenkraft ≤ 1e-5, Gleitfläche gleich)
  LS4  Überlappstoß, F_Q = 0,8·μF_V nach dem Anziehen: Reibkraft = F_Q (3 %), F_K = F_V (2 %), Schraube = F_V (2 %)
  LS5  F_Q = 1,2·μF_V: Reibkraft = μ·F_K (5 %), Lagerreaktion = F_Q (Gleichgewicht 2 %), Schlupf ≫ Haft-Schlupf
  LS6  wie LS5, danach F_Q = 0: bleibender Schlupf, |Reibkraft| ≤ μ·F_K, Reibkraft = Schraubenquerkraft (2 %)
  GL1  Überlappstoß F_Q = 1,5·μF_V (ganz gleitend): ≤ 30 Kontaktiterationen, Reibkraft = μ·F_K (0,5 %), Lager = F_Q (2 %)
  LS8  geteilte Hülse, F_A und F_Q = 1 100 N: haftet (gleitend < 50 %), F_K = F_V − (1 − Φ)·F_A = 5 879 N (2 %),
       Reibkraft = F_Q − Schraubenanteil (5 %); Kontrolle F_Q = 1 300 N: Reibkraft = μ·F_K (5 %)
  REIHE Anziehreihenfolge zweier Schrauben: Schraube 1 verliert Kraft, wenn Schraube 2 angezogen wird; Fugenkraft = Summe
  dazu je Rechnung: Kontaktgeometrie genau einmal gebaut, reset() genau einmal (nicht in Schritt 2)
L2b (Doku 48 § 3.5, § 4, Doku 37):
  ZW   Lastfälle mit gleichem Anziehschritt: Zustand nach Schritt 1 aus dem Zwischenspeicher, Lastfall k = allein (u ≤ 1e-6),
       geänderte Vorspannkraft leert den Eintrag, Zeit je weiterem Lastfall
  ZWP  Prüfsumme der Eingaben je Schritt (Last, Faktor, Lager → Treffer oder nicht), immer = allein
  LS7  Stahlschraube in Aluminiumhülse, ΔT nach dem Anziehen (Lager radial frei): ΔF = Φ_FE·Δ/δ_P (5 %); bei ΔT angezogen:
       F_S = F_V; gleiches α: ΔF = 0
  EINHEIT  Topologie weist Schritte ab, Submodell: Faktor des letzten Schritts (ohne GPU)
  API  Projekt.setze_schritt, Ergebnis.schritt(k) (Felder, Schraubenkräfte, Kontakt), Submodell aus dem letzten Schritt
"""
import argparse
import io
import math
import os
import sys
import time

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import gui_like as G                                                     # noqa: E402
import messung_lastschritte as ML                                        # noqa: E402
from src.physics import solver as S                                      # noqa: E402
from src.physics import contact as CT                                    # noqa: E402
from build123d import Box, Pos, Align                                    # noqa: E402

F_V, MU, MAT = ML.F_V, ML.MU, ML.MAT
ok = True
ZEITEN = []


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


class _Mitschrift(io.TextIOBase):
    """Ausgabe weiterreichen und mitschreiben (Zählung „Kontakt-Geometrie:“, Zeit je Lastschritt)."""

    def __init__(self, ziel):
        self.ziel, self.zeilen, self._rest = ziel, [], ""

    def write(self, s):
        self.ziel.write(s)
        self._rest += s
        while "\n" in self._rest:
            z, self._rest = self._rest.split("\n", 1)
            self.zeilen.append((time.perf_counter(), z))
        return len(s)

    def flush(self):
        self.ziel.flush()


_resets = [0]
_reset_orig = CT.ContactModel.reset


def _reset_zaehlen(self):
    _resets[0] += 1
    return _reset_orig(self)


CT.ContactModel.reset = _reset_zaehlen


def rechnen(name, parts, vox, pitch, bcs, contacts, part_materials=None):
    """Lösen wie im GUI; prüft, dass die Kontaktgeometrie je Rechnung genau einmal gebaut und nur einmal zurückgesetzt
    wird. Rückgabe: Ergebnis, Liste der Schritt-Ergebnisse 1…N."""
    _resets[0] = 0
    m = _Mitschrift(sys.stdout)
    alt, sys.stdout = sys.stdout, m
    t0 = time.perf_counter()
    try:
        r = G.solve(parts, vox, pitch, bcs, material=MAT, contacts=contacts, part_materials=part_materials,
                    solver_module=S)
    finally:
        sys.stdout = alt
    t1 = time.perf_counter()
    if contacts:
        n_geo = sum(1 for _, z in m.zeilen if z.startswith("Kontakt-Geometrie:"))
        n_hit = sum(1 for _, z in m.zeilen if z.startswith("Kontakt-Geometrie aus dem Zwischenspeicher"))
        check(f"{name}: Kontaktgeometrie einmal gebaut", n_geo == 1 and n_hit == 0 and _resets[0] == 1,
              f"„Kontakt-Geometrie:“ {n_geo}×, Zwischenspeicher {n_hit}×, reset() {_resets[0]}×")
    schritte = list(r.get("schritte", [])) + [r]
    # Zeit je Schritt: ab der Zeile „Lastschritt k/N“ bis zur nächsten (bzw. bis zum Ende der Rechnung)
    marken = [t for t, z in m.zeilen if z.startswith("Lastschritt ") and "/" in z.split(":")[0]]
    if marken:
        grenzen = marken + [t1]
        zeiten = [grenzen[i + 1] - grenzen[i] for i in range(len(marken))]
        zeiten[0] += marken[0] - t0                                     # Aufbau zählt zum ersten Schritt
    else:
        zeiten = [t1 - t0]
    it = [s.get("contact", {}).get("iterations") for s in schritte]
    ZEITEN.append((name, int(vox.n_cells), [round(z, 1) for z in zeiten], it))
    print(f"  {name}: {len(schritte)} Schritt(e), {vox.n_cells} Voxel, Zeit je Schritt "
          f"{', '.join(f'{z:.1f} s' for z in zeiten)} (gesamt {t1 - t0:.1f} s), Kontakt-Iterationen {it}", flush=True)
    return r, schritte


def reib(r):
    return [s for s in r["contact"]["summary"] if s["type"] == "frictional"][0]


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


def rel_feld(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    return float(np.max(np.abs(a - b)) / max(float(np.max(np.abs(b))), 1e-30))


def querkraft_schraube(vox, r, z_schnitt, achse=0):
    """Querkraft im Schraubenschaft (Bauteil 0) im Schnitt z = z_schnitt: Summe der Element-Knotenkräfte K_elem·u über die
    Schraubenknoten oberhalb des Schnitts (Elemente ganz oberhalb tragen Σ = 0 bei, nur die geschnittenen bleiben)."""
    pts = np.asarray(vox.points, dtype=np.float64)
    sel = (np.asarray(r["node_part"]) == 0) & (pts[:, 2] > z_schnitt + 1e-6)
    return float(np.asarray(r["nodal_forces"], dtype=np.float64)[sel, achse].sum())


def schlupf_quer(vox, r):
    pts_xy = [(-12, 0), (12, 0), (0, -10), (0, 10)]
    u2 = ML._mapper_probe(vox, r, [(x, y, 8.25) for x, y in pts_xy], 2, "ux")
    u1 = ML._mapper_probe(vox, r, [(x, y, 7.75) for x, y in pts_xy], 1, "ux")
    return float(np.mean(u2 - u1))


# --------------------------------------------------------------------------------------------------------- N1
def test_n1():
    """N = 1 bitgleich: zwei Würfel mit Reibung (Druck + Querlast), ohne und mit Angabe „schritte“ = {1: 1}."""
    parts = G.import_shapes([Box(10, 10, 10, align=(Align.MIN,) * 3),
                             Pos(0, 0, 10) * Box(10, 10, 10, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 20)
    lager = G.bc("support", "Fest (XYZ gesperrt)", "", G.faces(parts, G.plane_at(2, 0.0), part=0))
    kontakt = [{"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.3, "search": 0.2}]
    seite = [G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(1, 0.0), part=1))]

    def last(extra):
        return [G.bc("force", ML.KVEK, [500.0, 0.0, -10000.0], G.faces(parts, G.plane_at(2, 20.0), part=1)) | extra]
    r0, _ = rechnen("N1 ohne Angabe", parts, vox, pitch, [lager] + seite + last({}), kontakt)
    r1, s1 = rechnen("N1 schritte={1: 1}", parts, vox, pitch, [lager] + seite + last({"schritte": {"1": 1.0}}), kontakt)
    # Bitgleich ist über zwei Läufe nicht prüfbar: die GPU summiert mit atomic_add in wechselnder Reihenfolge, schon
    # derselbe Code streut von Lauf zu Lauf (gemessen T08…K6 alt gegen alt: u ≤ 1e-9, σ_vM ≤ 1,3e-6 relativ, Doku 33 „L2a“).
    # Geprüft wird „gleich bis auf diese Streuung“: u ≤ 1e-8, σ_vM ≤ 1e-5, Kontaktstatus und Iterationszahl identisch.
    du, ds = rel_feld(r1["displacements"], r0["displacements"]), rel_feld(r1["nodal_stress_vm"], r0["nodal_stress_vm"])
    dp = rel_feld(r1["contact"]["pressure"], r0["contact"]["pressure"])
    st = np.array_equal(r0["contact"]["status"], r1["contact"]["status"])
    check("N1: N = 1 mit Angabe gleich wie ohne (Streuung der GPU-Summation)",
          du <= 1e-8 and ds <= 1e-5 and dp <= 1e-5 and st and len(s1) == 1 and r1.get("schritt") == 1
          and r0["contact"]["iterations"] == r1["contact"]["iterations"],
          f"u {du:.1e}, σ_vM {ds:.1e}, Druck {dp:.1e}, Status gleich {st}, Kontakt-Iterationen "
          f"{r0['contact']['iterations']} / {r1['contact']['iterations']}")


# --------------------------------------------------------------------------------------------------------- LS1
def test_ls1():
    parts = ML.geometrie_axial()
    vox, pitch = G.voxelize(parts, 112)
    F_A = 5000.0
    lager = G.bc("support", ML.FEST, "", G.faces(parts, G.plane_at(2, -8.0), part=0))
    vorsp = G.bc("force", ML.VORSP, F_V, G.faces(parts, G.cylinder_r(4.0), part=0)) | {"part": 0}
    last = G.bc("force", ML.KVEK, [0.0, 0.0, F_A], G.faces(parts, G.plane_at(2, 48.0), part=0))
    kontakt = [{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2}]
    # N = 1 bitgleich auch mit Schraube: Anziehschritt 1 angegeben = Standard
    ra, _ = rechnen("LS1 nur F_V", parts, vox, pitch, [lager, vorsp], kontakt)
    rb, _ = rechnen("LS1 nur F_V, schritt=1", parts, vox, pitch, [lager, dict(vorsp, schritt=1)], kontakt)
    du = rel_feld(rb["displacements"], ra["displacements"])
    db = rel(rb["bolt_forces"][0], ra["bolt_forces"][0])
    check("N1: Schraube mit Anziehschritt 1 gleich wie ohne Angabe (Streuung der GPU-Summation)",
          du <= 1e-8 and db <= 1e-12 and len(rb.get("schritte", [None])) == 0,
          f"u {du:.1e}, Schraube {ra['bolt_forces'][0]:.6f} / {rb['bolt_forces'][0]:.6f} N")
    r, sch = rechnen("LS1", parts, vox, pitch, [lager, vorsp, last], kontakt)
    check("LS1: Schraube + Last ohne Angabe → 2 Schritte", len(sch) == 2 and r["schritt"] == 2, f"{len(sch)} Schritte")
    s1, s2 = sch[0], sch[-1]
    FS1, FS2 = s1["bolt_forces"][0], s2["bolt_forces"][0]
    Fs2 = ML._mean_sigma(vox, s2, 0.0, 4.0, 20.0, 0) * ML.A_S
    Fp2 = ML._mean_sigma(vox, s2, 5.0, 10.0, 20.0, 1) * ML.A_P
    soll_s, soll_p, soll_z = F_V + ML.PHI_HAND * F_A, -(F_V - (1 - ML.PHI_HAND) * F_A), ML.PHI_HAND * F_A
    check("LS1: Schritt 1 F_S = F_V", rel(FS1, F_V) < 0.02, f"{FS1:.1f} N")
    check("LS1: Schritt 2 F_S = F_V + Φ·F_A (2 %)", rel(FS2, soll_s) < 0.02,
          f"Schraubenkraft {FS2:.1f} N, Schaft aus σzz {Fs2:.1f} N, Hand {soll_s:.1f} N ({100 * (FS2 / soll_s - 1):+.2f} %)")
    check("LS1: Schritt 2 Hülse −(F_V − (1 − Φ)·F_A) (2 %)", rel(Fp2, soll_p) < 0.02,
          f"{Fp2:.1f} N, Hand {soll_p:.1f} N ({100 * (Fp2 / soll_p - 1):+.2f} %)")
    check("LS1: Zusatzkraft Φ·F_A (5 %)", rel(FS2 - FS1, soll_z) < 0.05,
          f"{FS2 - FS1:.1f} N, Hand {soll_z:.1f} N (Φ_FE = {(FS2 - FS1) / F_A:.4f})")
    check("LS1: Gleichgewicht Schaft + Hülse = F_A (2 %)", rel(Fs2 + Fp2, F_A) < 0.02, f"{Fs2 + Fp2:.1f} N")


# --------------------------------------------------------------------------------------------------------- LS2
def test_ls2():
    parts = G.import_shapes([Box(10, 10, 10, align=(Align.MIN,) * 3),
                             Pos(0, 0, 10) * Box(10, 10, 10, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 20)
    p = 100.0
    F = p * 100.0
    lager = [G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(2, 0.0), part=0)),
             G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(0, 0.0), part=0)),
             G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(1, 0.0), part=0)),
             G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(0, 0.0), part=1)),
             G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(1, 0.0), part=1))]
    kontakt = [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}]
    last = G.bc("force", ML.KVEK, [0.0, 0.0, -F], G.faces(parts, G.plane_at(2, 20.0), part=1))
    r1, _ = rechnen("LS2 ein Schritt", parts, vox, pitch, lager + [last], kontakt)
    r2, sch = rechnen("LS2 zwei Schritte", parts, vox, pitch, lager + [dict(last, schritte={"1": 0.5, "2": 1.0})], kontakt)
    du, ds = rel_feld(r2["displacements"], r1["displacements"]), rel_feld(r2["nodal_stress_vm"], r1["nodal_stress_vm"])
    check("LS2: zwei Schritte = ein Schritt (u, σ ≤ 1e-5 relativ)", len(sch) == 2 and du <= 1e-5 and ds <= 1e-5,
          f"u {du:.2e}, σ_vM {ds:.2e}")
    szz = ML._mapper_probe(vox, r2, [(5, 5, 5)], 0, "nodal_stress_zz")[0]
    check("LS2: σzz = −p (3 %)", rel(szz, -p) < 0.03, f"{szz:.2f} MPa")
    c1 = sch[0]["contact"]["summary"][0]["normal_force"]
    c2 = r2["contact"]["summary"][0]["normal_force"]
    check("LS2: Kontaktkraft p·A/2, p·A (2 %)", rel(c1, F / 2) < 0.02 and rel(c2, F) < 0.02, f"{c1:.1f} / {c2:.1f} N")


# --------------------------------------------------------------------------------------------------------- Überlappstoß
def _quer_bcs(parts, F_Q, schritte, F_V_=F_V):
    bcs = [G.bc("support", ML.FEST, "", G.faces(parts, G.plane_at(0, -40.0), part=1)),
           G.bc("force", ML.VORSP, F_V_, G.faces(parts, G.cylinder_r(4.0), part=0)) | {"part": 0},
           G.bc("force", ML.KVEK, [float(F_Q), 0.0, 0.0], G.faces(parts, G.plane_at(0, 40.0), part=2))
           | {"schritte": schritte}]
    contacts = [{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2},
                {"part_a": 0, "part_b": 2, "type": "bonded", "search": 0.2},
                {"part_a": 1, "part_b": 2, "type": "frictional", "mu": MU, "search": 0.2}]
    return bcs, contacts


def test_ls3_ls4():
    """Eine Rechnung: 1 Anziehen, 2 nichts (LS3), 3 F_Q = 0,8·μF_V (LS4)."""
    parts = ML.geometrie_quer()
    vox, pitch = G.voxelize(parts, 160)
    F_Q = 0.8 * MU * F_V
    bcs, contacts = _quer_bcs(parts, F_Q, {"3": 1.0})
    r, sch = rechnen("LS3/LS4", parts, vox, pitch, bcs, contacts)
    s1, s2, s3 = sch
    c1, c2, c3 = reib(s1), reib(s2), reib(s3)
    # u an den Knoten im Material: die äußeren Ecken der Randzellen (außerhalb der CAD-Geometrie, nur über die kleine
    # Stabilisierung gehalten) tragen keine Ergebnisgröße – dort streut u um die Kontaktkonvergenz (gemessen 8e-5,
    # im Material 5e-7, Doku 33 „L2a“). Ausgegeben werden beide.
    from src.physics.solver import points_inside_cad
    P = np.asarray(vox.points, dtype=np.float64)
    npart = np.asarray(r["node_part"])
    innen = np.zeros(len(P), dtype=bool)
    for p_ in range(len(parts)):
        m_ = npart == p_
        innen[m_] = points_inside_cad(parts[p_]["mesh"], P[m_])
    du_alle = rel_feld(s2["displacements"], s1["displacements"])
    u1, u2 = np.asarray(s1["displacements"]), np.asarray(s2["displacements"])
    du = float(np.max(np.abs(u2[innen] - u1[innen])) / np.max(np.abs(u1[innen])))
    dn = rel(c2["normal_force"], c1["normal_force"])
    dr = abs(c2["friction_force"] - c1["friction_force"]) / c1["normal_force"]
    db = rel(s2["bolt_forces"][0], s1["bolt_forces"][0])
    check("LS3: Schritt 2 ohne Last = Schritt 1 (u im Material, Kontaktkräfte, Schraube ≤ 1e-5)",
          max(du, dn, dr, db) <= 1e-5, f"u {du:.2e} (alle Knoten {du_alle:.2e}), Normalkraft {dn:.2e}, Reibkraft {dr:.2e} "
                                       f"(bez. F_n), Schraube {db:.2e}")
    check("LS3: Gleitfläche gleich", abs(c2["sliding_area"] - c1["sliding_area"]) <= 1e-6 * c1["area"],
          f"{c1['sliding_area']:.2f} / {c2['sliding_area']:.2f} mm²")
    check("LS4: Reibkraft = F_Q (3 %)", rel(c3["friction_force"], F_Q) < 0.03, f"{c3['friction_force']:.1f} N vs {F_Q:.0f} N")
    check("LS4: F_K = F_V (2 %)", rel(c3["normal_force"], F_V) < 0.02, f"{c3['normal_force']:.1f} N")
    check("LS4: Schraubenkraft = F_V (2 %)", rel(s3["bolt_forces"][0], F_V) < 0.02, f"{s3['bolt_forces'][0]:.1f} N")
    check("LS3/LS4: konvergiert", all(s["contact"]["converged"] for s in sch), str([s["contact"]["iterations"] for s in sch]))
    return schlupf_quer(vox, s3), schlupf_quer(vox, s1)


def test_ls5_ls6(haft_schlupf, vorspann_schlupf):
    """Eine Rechnung: 1 Anziehen, 2 F_Q = 1,2·μF_V (LS5), 3 F_Q = 0 (LS6)."""
    parts = ML.geometrie_quer()
    vox, pitch = G.voxelize(parts, 160)
    F_Q = 1.2 * MU * F_V
    bcs, contacts = _quer_bcs(parts, F_Q, {"2": 1.0, "3": 0.0})
    r, sch = rechnen("LS5/LS6", parts, vox, pitch, bcs, contacts)
    s1, s2, s3 = sch
    c2, c3 = reib(s2), reib(s3)
    R2 = s2["support_reactions"][0]["force"][0]
    slip2, slip3 = schlupf_quer(vox, s2), schlupf_quer(vox, s3)
    check("LS5: Reibkraft = μ·F_K (5 %)", rel(c2["friction_force"], MU * c2["normal_force"]) < 0.05,
          f"{c2['friction_force']:.1f} N vs μ·F_K = {MU * c2['normal_force']:.1f} N")
    check("LS5: Lagerreaktion = F_Q (Gleichgewicht 2 %)", rel(abs(R2), F_Q) < 0.02,
          f"{R2:.1f} N, Rest über die Schraube {abs(R2) - c2['friction_force']:.1f} N (F_Q − μF_K = "
          f"{F_Q - MU * c2['normal_force']:.1f} N)")
    check("LS5: Schlupf ≫ Haft-Schlupf (> 5×)", slip2 > 5 * abs(haft_schlupf),
          f"{slip2 * 1000:.3f} µm vs Haften (LS4) {haft_schlupf * 1000:.3f} µm")
    check("LS6: bleibender Schlupf nach Entlasten (> 10× Vorspann-Schlupf)", slip3 > 10 * abs(vorspann_schlupf),
          f"{slip3 * 1000:.3f} µm (Schritt 2 {slip2 * 1000:.3f} µm, nur Vorspannung {vorspann_schlupf * 1000:.4f} µm)")
    check("LS6: |Reibkraft| ≤ μ·F_K", c3["friction_force"] <= MU * c3["normal_force"] * (1 + 1e-9),
          f"{c3['friction_force']:.1f} N ≤ {MU * c3['normal_force']:.1f} N")
    Q3 = querkraft_schraube(vox, s3, 8.0)
    check("LS6: Reibkraft = Querkraft der Schraube (Gleichgewicht 2 %)",
          rel(abs(Q3), c3["friction_force"]) < 0.02, f"Reibkraft {c3['friction_force']:.1f} N, Schraube {Q3:.1f} N")
    check("LS5/LS6: konvergiert", all(s["contact"]["converged"] for s in sch),
          str([(s["contact"]["iterations"], round(s["contact"]["equilibrium"], 5)) for s in sch]))


# --------------------------------------------------------------------------------------------------------- GL1
def test_gleiten_ueber_grenze():
    """GL1 (Doku 25 § 17): Überlappstoß, 1 Anziehen, 2 F_Q = 1,5·μF_V – ganz gleitend, die Schraube trägt den Rest über
    Biegung. Bis v5.0.0 nach 150 Kontaktiterationen nicht konvergiert (Gleichgewicht 1,5 %, Restfeder SLIP_PROX = 1e-3);
    gemessen mit dem semi-glatten Newton-Verfahren 10 Iterationen. Grenze 30 Iterationen (deutlich unter den 125 des
    Ausgangs bei 1,1·μF_V), Reibkraft = μ·F_K (0,5 %), Lagerreaktion = F_Q (2 %)."""
    parts = ML.geometrie_quer()
    vox, pitch = G.voxelize(parts, 160)
    F_Q = 1.5 * MU * F_V
    bcs, contacts = _quer_bcs(parts, F_Q, {"2": 1.0})
    r, sch = rechnen("GL1 1,5·μF_V", parts, vox, pitch, bcs, contacts)
    c2 = reib(sch[-1])
    it = [s["contact"]["iterations"] for s in sch]
    R2 = sch[-1]["support_reactions"][0]["force"][0]
    check("GL1: 1,5·μF_V konvergiert in ≤ 30 Kontaktiterationen je Schritt",
          all(s["contact"]["converged"] for s in sch) and max(it) <= 30,
          f"{it}, Gleichgewicht {sch[-1]['contact']['equilibrium']:.1e}")
    check("GL1: Reibkraft = μ·F_K (0,5 %)", rel(c2["friction_force"], MU * c2["normal_force"]) < 0.005,
          f"{c2['friction_force']:.1f} N vs μ·F_K = {MU * c2['normal_force']:.1f} N")
    check("GL1: Lagerreaktion = F_Q (Gleichgewicht 2 %)", rel(abs(R2), F_Q) < 0.02,
          f"{R2:.1f} N, Rest über die Schraube {abs(R2) - c2['friction_force']:.1f} N")
    check("GL1: ganz gleitend (gleitend ≥ 95 % der geschlossenen Fläche)",
          c2["sliding_area"] >= 0.95 * c2["closed_area"], f"{c2['sliding_area']:.1f} / {c2['closed_area']:.1f} mm²")


# --------------------------------------------------------------------------------------------------------- LS8
def test_ls8():
    parts = ML.geometrie_kombi()
    vox, pitch = G.voxelize(parts, 112)
    F_A = 5000.0
    F_K_soll = F_V - (1 - ML.PHI_HAND) * F_A
    schlupf, haft = {}, {}
    for F_Q in (1100.0, 1300.0):
        bcs = [G.bc("support", ML.FEST, "", G.faces(parts, G.plane_at(2, -8.0), part=0)),
               G.bc("force", ML.VORSP, F_V, G.faces(parts, G.cylinder_r(4.0), part=0)) | {"part": 0},
               G.bc("force", ML.KVEK, [0.0, 0.0, F_A], G.faces(parts, G.plane_at(2, 48.0), part=0)),
               G.bc("force", ML.KVEK, [F_Q, 0.0, 0.0], G.faces(parts, G.cylinder_r(10.0), part=2))]
        contacts = [{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2},
                    {"part_a": 0, "part_b": 2, "type": "bonded", "search": 0.2},
                    {"part_a": 1, "part_b": 2, "type": "frictional", "mu": MU, "search": 0.2}]
        r, sch = rechnen(f"LS8 F_Q = {F_Q:.0f}", parts, vox, pitch, bcs, contacts)
        c = reib(r)
        # mittlere Relativverschiebung x in der Fuge (obere gegen untere Hülse) an 8 Punkten r = 7,5 mm
        pts = [(7.5 * math.cos(t), 7.5 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
        schlupf[F_Q] = float(np.mean(ML._mapper_probe(vox, r, [(x, y, 20.25) for x, y in pts], 2, "ux")
                                     - ML._mapper_probe(vox, r, [(x, y, 19.75) for x, y in pts], 1, "ux")))
        haft[F_Q] = c["closed_area"] - c["sliding_area"]
        if F_Q == 1100.0:
            Q = querkraft_schraube(vox, r, 20.0)
            # „Haftet“ (Sollwert ab L2a, Entscheid): Haftkern vorhanden und Reibkraft unter μ·F_K. Der Sollwert
            # aus L1 „gleitend < 50 % der Fuge“ widerspricht der Teilgleit-Lösung (Mindlin: bei 90 % Ausnutzung haftet nur
            # ein Kern von ~20 % der Fläche); gemessen 93 % Teilgleiten bei 94 % Ausnutzung (Doku 48 § 6.4)
            check("LS8: haftet (Haftkern vorhanden, Reibkraft < μ·F_K)",
                  haft[F_Q] > 0.0 and c["friction_force"] < MU * c["normal_force"],
                  f"haftend {haft[F_Q]:.1f} mm² von {c['closed_area']:.1f} mm² (ein Schritt heute: 0), Reibkraft "
                  f"{c['friction_force']:.1f} N < μ·F_K = {MU * c['normal_force']:.1f} N")
            check("LS8: F_K = F_V − (1 − Φ)·F_A (2 %)", rel(c["normal_force"], F_K_soll) < 0.02,
                  f"{c['normal_force']:.1f} N vs {F_K_soll:.1f} N (ein Schritt heute: 4 994 N)")
            check("LS8: Reibkraft = F_Q − Schraubenanteil (5 %)", rel(c["friction_force"], F_Q - abs(Q)) < 0.05,
                  f"Reibkraft {c['friction_force']:.1f} N, Schraube {Q:.1f} N, F_Q − Schraube {F_Q - abs(Q):.1f} N")
        else:
            check("LS8: Kontrolle F_Q = 1 300 N > μ·F_K: Reibkraft = μ·F_K (5 %)",
                  rel(c["friction_force"], MU * c["normal_force"]) < 0.05,
                  f"{c['friction_force']:.1f} N vs μ·F_K = {MU * c['normal_force']:.1f} N (gleitend "
                  f"{c['sliding_area']:.1f}/{c['closed_area']:.1f} mm²)")
        check(f"LS8 F_Q = {F_Q:.0f}: konvergiert", r["contact"]["converged"] and sch[0]["contact"]["converged"],
              f"{[s['contact']['iterations'] for s in sch]} Kontakt-Iterationen, Gleichgewicht "
              f"{r['contact']['equilibrium']:.1e}")
    # Haften gegen Gleiten: der Schlupf unterhalb der Rutschgrenze bleibt klein gegen den des Gleitfalls (Faktor 5)
    check("LS8: Schlupf bei F_Q = 1 100 N < 1/5 des Gleitfalls F_Q = 1 300 N",
          abs(schlupf[1100.0]) < 0.2 * abs(schlupf[1300.0]) and haft[1300.0] <= haft[1100.0],
          f"{schlupf[1100.0] * 1000:.3f} µm vs {schlupf[1300.0] * 1000:.3f} µm; haftend {haft[1100.0]:.1f} / "
          f"{haft[1300.0]:.1f} mm²")


# --------------------------------------------------------------------------------------------------------- Reihenfolge
def test_reihenfolge():
    """Zwei Platten 50 × 24 × 8, zwei Schrauben M8 bei x = ±9 (Kopf/Mutter Ø 14 × 6, Bohrung Ø 9), Fuge reibungsfrei,
    Platte 1 Stirnseite fest. Schraube 1 in Schritt 1, Schraube 2 in Schritt 2."""
    from build123d import Cylinder
    def cyl(x, r_, h_, z0):
        return Pos(x, 0, z0) * Cylinder(r_, h_, align=(Align.CENTER, Align.CENTER, Align.MIN))
    p1 = Pos(-25, -12, 0) * Box(50, 24, 8, align=(Align.MIN,) * 3) - cyl(-9, 4.5, 8, 0) - cyl(9, 4.5, 8, 0)
    p2 = Pos(-25, -12, 8) * Box(50, 24, 8, align=(Align.MIN,) * 3) - cyl(-9, 4.5, 8, 8) - cyl(9, 4.5, 8, 8)
    b1 = cyl(-9, 7, 6, -6) + cyl(-9, 4, 16, 0) + cyl(-9, 7, 6, 16)
    b2 = cyl(9, 7, 6, -6) + cyl(9, 4, 16, 0) + cyl(9, 7, 6, 16)
    parts = G.import_shapes([b1, b2, p1, p2])
    vox, pitch = G.voxelize(parts, 112)

    bcs = [G.bc("support", ML.FEST, "", G.faces(parts, G.plane_at(0, -25.0), part=2)),
           G.bc("force", ML.VORSP, F_V, G.faces(parts, G.cylinder_r(4.0), part=0)) | {"part": 0, "schritt": 1},
           G.bc("force", ML.VORSP, F_V, G.faces(parts, G.cylinder_r(4.0), part=1)) | {"part": 1, "schritt": 2}]
    contacts = [{"part_a": 0, "part_b": 2, "type": "bonded", "search": 0.2},
                {"part_a": 0, "part_b": 3, "type": "bonded", "search": 0.2},
                {"part_a": 1, "part_b": 2, "type": "bonded", "search": 0.2},
                {"part_a": 1, "part_b": 3, "type": "bonded", "search": 0.2},
                {"part_a": 2, "part_b": 3, "type": "frictionless", "search": 0.2}]
    r, sch = rechnen("Reihenfolge", parts, vox, pitch, bcs, contacts)
    s1, s2 = sch
    F11, F21 = s1["bolt_forces"]
    F12, F22 = s2["bolt_forces"]
    fuge1 = [s for s in s1["contact"]["summary"] if s["type"] == "frictionless"][0]["normal_force"]
    fuge2 = [s for s in s2["contact"]["summary"] if s["type"] == "frictionless"][0]["normal_force"]
    check("Reihenfolge: Schritt 1 Schraube 1 = F_V, Schraube 2 spannungslos",
          rel(F11, F_V) < 0.02 and abs(F21) < 0.02 * F_V, f"{F11:.1f} N, {F21:.1f} N")
    check("Reihenfolge: Schritt 2 Schraube 2 = F_V", rel(F22, F_V) < 0.02, f"{F22:.1f} N")
    check("Reihenfolge: Schraube 1 verliert Kraft (Vorzeichen)", F12 < F11 - 1e-3 * F_V,
          f"{F11:.1f} → {F12:.1f} N ({F12 - F11:+.1f} N)")
    check("Reihenfolge: Fugenkraft = Summe der Schraubenkräfte (2 %)",
          rel(fuge1, F11 + F21) < 0.02 and rel(fuge2, F12 + F22) < 0.02,
          f"Schritt 1 {fuge1:.1f} vs {F11 + F21:.1f} N, Schritt 2 {fuge2:.1f} vs {F12 + F22:.1f} N")


# --------------------------------------------------------------------------------------------------------- L2b
class Modell:
    """Netz, Bauteil- und Kontaktnetze einmal und der Zwischenspeicher des Fensters (main._run_solve: cut/setup über die
    Lastfälle). cache=False: jeder Fall rechnet allein (kein Zwischenspeicher, neue Randzellen und Kontaktgeometrie)."""

    def __init__(self, parts, vox, pitch, contacts, cache=True, part_materials=None):
        self.parts, self.vox, self.pitch, self.contacts, self.cache = parts, vox, pitch, contacts, cache
        self.meshes = [p["mesh"] for p in parts]
        self.cmeshes = None
        if len(parts) >= 2 and contacts:
            used = {c["part_a"] for c in contacts} | {c["part_b"] for c in contacts}
            self.cmeshes = [G.fine_part_mesh(p["shape"]) if i in used else p["mesh"] for i, p in enumerate(parts)]
        self.wc = {"cut": None, "setup": {}}
        self.pm = part_materials or [None] * len(parts)

    def solve(self, bcs):
        """Rückgabe: Ergebnis, Schritt-Ergebnisse 1…N, Zeilen „Lastschritte aus dem Zwischenspeicher“, Zeit (s)."""
        m = _Mitschrift(sys.stdout)
        alt, sys.stdout = sys.stdout, m
        t0 = time.perf_counter()
        try:
            s = S.WarpSolver(self.vox, list(bcs), MAT, self.pitch, use_cut_cells=True, cad_mesh=self.meshes,
                             cad_parts_meshes=self.meshes, contacts=self.contacts, part_materials=self.pm,
                             contact_meshes=self.cmeshes, cut_cache=self.wc["cut"] if self.cache else None,
                             setup_cache=self.wc["setup"] if self.cache else None)
            r = s.solve()
            if self.cache and self.wc["cut"] is None:
                self.wc["cut"] = getattr(s, "cut_result", None)
        finally:
            sys.stdout = alt
        dt = time.perf_counter() - t0
        treffer = [z for _, z in m.zeilen if z.startswith("Lastschritte aus dem Zwischenspeicher")]
        return r, list(r.get("schritte", [])) + [r], treffer, dt


def vergleiche(a_schritte, b_schritte):
    """Größte Abweichungen zweier Schrittfolgen: u, σ_vM (relativ zum Größtwert), Kontaktdruck, Schraubenkräfte
    (relativ), Kontaktstatus identisch."""
    w = {"u": 0.0, "svm": 0.0, "p": 0.0, "F": 0.0, "status": True}
    for a, b in zip(a_schritte, b_schritte):
        w["u"] = max(w["u"], rel_feld(a["displacements"], b["displacements"]))
        w["svm"] = max(w["svm"], rel_feld(a["nodal_stress_vm"], b["nodal_stress_vm"]))
        if a.get("contact"):
            w["p"] = max(w["p"], rel_feld(a["contact"]["pressure"], b["contact"]["pressure"]))
            w["status"] &= bool(np.array_equal(a["contact"]["status"], b["contact"]["status"]))
        for fa, fb in zip(a.get("bolt_forces") or [], b.get("bolt_forces") or []):
            w["F"] = max(w["F"], rel(fa, fb))
    return w


def test_zwischenspeicher():
    """Lastfälle mit gleichem Anziehschritt (L2b, Doku 48 § 3.5): Überlappstoß, Schritt 1 Anziehen, Schritt 2 Querlast
    F_Q = 0,4 / 0,6 / 0,8·μF_V (Haften). Lastfall 2 und 3 übernehmen den Zustand nach Schritt 1 aus dem Zwischenspeicher;
    Ergebnis = derselbe Lastfall allein gerechnet (u ≤ 1e-6 relativ). Geänderte Vorspannkraft leert den Eintrag."""
    parts = ML.geometrie_quer()
    vox, pitch = G.voxelize(parts, 160)
    _, contacts = _quer_bcs(parts, 0.0, None)
    fq = [f * MU * F_V for f in (0.4, 0.6, 0.8)]
    mit = Modell(parts, vox, pitch, contacts, cache=True)
    allein = Modell(parts, vox, pitch, contacts, cache=False)
    erg_m, erg_a = [], []
    for i, F_Q in enumerate(fq, start=1):
        bcs, _ = _quer_bcs(parts, F_Q, {"2": 1.0})
        erg_m.append(mit.solve(bcs))
        erg_a.append(allein.solve(bcs))
        print(f"  Lastfall {i} (F_Q = {F_Q:.0f} N): mit Zwischenspeicher {erg_m[-1][3]:.1f} s, allein {erg_a[-1][3]:.1f} s, "
              f"Treffer {erg_m[-1][2]}", flush=True)
    check("ZW: Lastfall 1 rechnet alles (kein Treffer), Lastfall 2 und 3 übernehmen Schritt 1",
          not erg_m[0][2] and all(len(e[2]) == 1 and "Schritte 1…1" in e[2][0] for e in erg_m[1:]),
          [e[2] for e in erg_m])
    for i in (1, 2, 3):
        w = vergleiche(erg_m[i - 1][1], erg_a[i - 1][1])
        check(f"ZW: Lastfall {i} mit Zwischenspeicher = allein (u ≤ 1e-6, Schraube ≤ 1e-6, Status gleich; σ_vM, Druck ≤ 1e-5)",
              w["u"] <= 1e-6 and w["F"] <= 1e-6 and w["status"] and w["svm"] <= 1e-5 and w["p"] <= 1e-5
              and len(erg_m[i - 1][1]) == len(erg_a[i - 1][1]) == 2,
              f"u {w['u']:.1e}, Schraube {w['F']:.1e}, σ_vM {w['svm']:.1e}, Druck {w['p']:.1e}, Status gleich {w['status']}")
        s_m, s_a = erg_m[i - 1][1], erg_a[i - 1][1]
        check(f"ZW: Lastfall {i} konvergiert in beiden Schritten, Kontakt-Iterationen gleich",
              all(s["contact"]["converged"] for s in s_m)
              and [s["contact"]["iterations"] for s in s_m] == [s["contact"]["iterations"] for s in s_a],
              f"mit {[s['contact']['iterations'] for s in s_m]}, allein {[s['contact']['iterations'] for s in s_a]}")
    t_m = sum(e[3] for e in erg_m[1:])
    t_a = sum(e[3] for e in erg_a[1:])
    check("ZW: weitere Lastfälle schneller als allein", t_m < t_a,
          f"je weiterer Lastfall {t_m / 2:.1f} s mit gegen {t_a / 2:.1f} s allein (Faktor {t_a / t_m:.2f}); "
          f"Lastfall 1 {erg_m[0][3]:.1f} s mit / {erg_a[0][3]:.1f} s allein")
    # geänderte Vorspannkraft → kein Treffer, Eintrag wird ersetzt
    bcs, _ = _quer_bcs(parts, fq[0], {"2": 1.0}, F_V_=9000.0)
    r9, s9, tr9, _ = mit.solve(bcs)
    check("ZW: geänderte Vorspannkraft → kein Treffer, Schritt 1 neu gerechnet (F_S = 9 000 N)",
          not tr9 and rel(s9[0]["bolt_forces"][0], 9000.0) < 0.02, f"Treffer {tr9}, F_S {s9[0]['bolt_forces'][0]:.1f} N")
    r10, s10, tr10, _ = mit.solve(_quer_bcs(parts, fq[0], {"2": 1.0})[0])
    check("ZW: danach wieder 10 000 N → kein Treffer (Eintrag war ersetzt), Schraube 10 000 N",
          not tr10 and rel(s10[0]["bolt_forces"][0], F_V) < 0.02, f"Treffer {tr10}, F_S {s10[0]['bolt_forces'][0]:.1f} N")


def test_zwischenspeicher_pruefsumme():
    """Prüfsumme der Eingaben je Schritt (kleines Modell, zwei Würfel reibungsfrei): gleiche Schritte 1…m → Treffer; geänderte
    Last oder Faktor in einem Schritt ≤ m, anderes Lager oder starre Kopplung → kein Treffer; jedes Mal = allein."""
    parts = G.import_shapes([Box(10, 10, 10, align=(Align.MIN,) * 3),
                             Pos(0, 0, 10) * Box(10, 10, 10, align=(Align.MIN,) * 3)])
    vox, pitch = G.voxelize(parts, 20)
    kontakt = [{"part_a": 0, "part_b": 1, "type": "frictionless", "search": 0.2}]

    def lager(z_flaeche=0.0):
        return [G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(2, z_flaeche), part=0)),
                G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(0, 0.0), part=0)),
                G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(1, 0.0), part=0)),
                G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(0, 0.0), part=1)),
                G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(1, 0.0), part=1))]

    def last(F, schritte):
        return G.bc("force", ML.KVEK, [0.0, 0.0, -F], G.faces(parts, G.plane_at(2, 20.0), part=1)) | {"schritte": schritte}

    def fall(F1, F2, f1=None, f2=None, lag=None):
        # Last 1 wirkt in Schritt 1 (und bleibt), Last 2 nur in Schritt 3; N = 3
        return (lag or lager()) + [last(F1, f1 or {"1": 1.0, "2": 1.0, "3": 1.0}), last(F2, f2 or {"3": 1.0})]

    mit = Modell(parts, vox, pitch, kontakt, cache=True)
    allein = Modell(parts, vox, pitch, kontakt, cache=False)
    folge = [("A (erste Rechnung)", fall(5000.0, 2000.0), 0),
             ("B nur Last 2 anders", fall(5000.0, 3000.0), 2),
             ("C Last 1 anders", fall(6000.0, 3000.0), 0),
             ("D Faktor Schritt 2 anders", fall(6000.0, 3000.0, f1={"1": 1.0, "2": 0.5, "3": 1.0}), 1),
             ("E wie D, Last 2 anders", fall(6000.0, 1000.0, f1={"1": 1.0, "2": 0.5, "3": 1.0}), 2),
             ("F anderes Lager (z = 0 → eigener Schlüssel)", fall(6000.0, 1000.0, f1={"1": 1.0, "2": 0.5, "3": 1.0},
                                                                  lag=lager()[:1] + lager()[1:] + [G.bc("support", "Gleitend", "", G.faces(parts, G.plane_at(0, 10.0), part=1))]), 0)]
    for name, bcs, soll in folge:
        r, sch, tr, _ = mit.solve(bcs)
        ra, scha, _, _ = allein.solve(bcs)
        m_ = int(tr[0].split("Schritte 1…")[1].split(" ")[0]) if tr else 0
        w = vergleiche(sch, scha)
        check(f"ZWP {name}: übernommene Schritte {m_} (Soll {soll}), gleich wie allein (u ≤ 1e-6, σ_vM ≤ 1e-5)",
              m_ == soll and len(sch) == 3 and w["u"] <= 1e-6 and w["svm"] <= 1e-5 and w["p"] <= 1e-5,
              f"u {w['u']:.1e}, σ_vM {w['svm']:.1e}, Druck {w['p']:.1e}")


def test_ls7():
    """LS7 (Doku 48 § 4, § 6.4): Stahlschraube (α 12·10⁻⁶) in Aluminiumhülse (E 70 000, α 23·10⁻⁶), 1: F_V · 2: ΔT = +100 K
    beide. Sollwert: ΔF_S = Φ·Δ/δ_P mit Δ = (α_P − α_S)·ΔT·L, δ_P = L/(E_P·A_P) und dem Kraftverhältnis Φ DESSELBEN Modells aus
    der mechanischen Messung (Schritt 1 F_V, Schritt 2 F_A = 5 000 N auf den Kopf): Φ enthält die Nachgiebigkeit von Kopf und
    Mutter, die die starre Handrechnung ΔF = Δ/(δ_S + δ_P) = 7 080 N nicht kennt (Doku 48 § 7.4). Toleranz 5 % auf ΔF.
    Lager (GL1, Entscheid): Mutter-Unterseite gleitend, Mutter-Mantel zylindrisch nur tangential – die
    Wärmedehnung der Mutter ist frei, Starrkörperbewegungen sind gesperrt. Bis v5.1.0 „Fest“ auf der Unterseite: das sperrte
    die radiale Wärmedehnung der Mutter (gleiches α: ΔF = −645 N statt 0; LS7 −5,54 %). Angezogen bei ΔT bleibt F_S = F_V;
    gleiches α in Schraube und Hülse: spannungsfreie Dehnung, ΔF = 0."""
    from src.bc_arten import temperatur_bc
    parts = ML.geometrie_axial()
    vox, pitch = G.voxelize(parts, 112)
    pm = [{"E": 210000.0, "nu": 0.3, "rho": 7.85, "alpha": 12e-6}, {"E": 70000.0, "nu": 0.3, "rho": 2.7, "alpha": 23e-6}]
    delta = (23e-6 - 12e-6) * 100.0 * 40.0
    dP = 40.0 / (70000.0 * ML.A_P)
    dF_starr = delta / (40.0 / (210000.0 * ML.A_S) + dP)
    mantel = lambda f: "CYLINDER" in str(f.geom_type).upper() and abs(f.radius - 12.0) < 1e-3 and f.center().Z < 0
    lager = [G.bc("support", "Gleitend/Symmetrie (nur Normal gesperrt)", "", G.faces(parts, G.plane_at(2, -8.0), part=0)),
             G.bc("support", "Zylindrisch (radial/tangential/axial)", "", G.faces(parts, mantel, part=0), cyl_lock=["tangential"])]
    vorsp = G.bc("force", ML.VORSP, F_V, G.faces(parts, G.cylinder_r(4.0), part=0)) | {"part": 0}
    kontakt = [{"part_a": 0, "part_b": 1, "type": "bonded", "search": 0.2}]
    F_A = 5000.0
    last = G.bc("force", ML.KVEK, [0.0, 0.0, F_A], G.faces(parts, G.plane_at(2, 48.0), part=0))
    rm, schm = rechnen("LS7 Kraftverhältnis (Aluminiumhülse)", parts, vox, pitch, lager + [vorsp, last], kontakt, pm)
    phi = (schm[-1]["bolt_forces"][0] - schm[0]["bolt_forces"][0]) / F_A
    dF_soll = phi * delta / dP
    r, sch = rechnen("LS7 ΔT nach dem Anziehen", parts, vox, pitch, lager + [vorsp, temperatur_bc(None, 100.0)], kontakt, pm)
    F1, F2 = sch[0]["bolt_forces"][0], sch[-1]["bolt_forces"][0]
    check("LS7: Schritt 1 F_S = F_V, Schritt 2 (ohne Angabe: ΔT im letzten) ΔF = Φ_FE·Δ/δ_P (5 %)",
          len(sch) == 2 and rel(F1, F_V) < 0.02 and rel(F2 - F1, dF_soll) < 0.05,
          f"F_S {F1:.1f} → {F2:.1f} N, ΔF {F2 - F1:.1f} N, Soll {dF_soll:.1f} N (Φ_FE {phi:.4f}; {100 * ((F2 - F1) / dF_soll - 1):+.2f} %); "
          f"starre Hand {dF_starr:.1f} N ({100 * ((F2 - F1) / dF_starr - 1):+.1f} %)")
    check("LS7: Temperatur im Ergebnis des Schritts 2, nicht im Schritt 1",
          bool(sch[-1]["temperature"]) and not sch[0]["temperature"], f"{sch[0]['temperature']} / {sch[-1]['temperature']}")
    check("LS7: konvergiert", all(s["converged"] for s in sch))
    # bei dieser Temperatur angezogen: ΔT in beiden Schritten → keine Änderung der Schraubenkraft
    r2, sch2 = rechnen("LS7 bei ΔT angezogen", parts, vox, pitch,
                       lager + [vorsp, temperatur_bc(None, 100.0) | {"schritte": {"1": 1.0, "2": 1.0}}], kontakt, pm)
    G1, G2 = sch2[0]["bolt_forces"][0], sch2[-1]["bolt_forces"][0]
    check("LS7: ΔT schon im Anziehschritt → F_S bleibt F_V (2 %)", rel(G1, F_V) < 0.02 and rel(G2, F_V) < 0.02,
          f"{G1:.1f} N → {G2:.1f} N")
    # Gleiches α in Schraube und Hülse: gleichmäßig erwärmt muss die Baugruppe spannungsfrei wachsen (prüft, dass kein
    # Lager die Wärmedehnung behindert; mit „Fest“ auf der Mutter-Unterseite −645 N)
    pm_g = [dict(pm[0], alpha=pm[1]["alpha"]), pm[1]]
    _, schg = rechnen("LS7 gleiches α", parts, vox, pitch, lager + [vorsp, temperatur_bc(None, 100.0)], kontakt, pm_g)
    dF_g = schg[-1]["bolt_forces"][0] - schg[0]["bolt_forces"][0]
    check("LS7: gleiches α → spannungsfreie Dehnung, ΔF = 0 (≤ 0,1 % F_V)", abs(dF_g) <= 1e-3 * F_V, f"ΔF {dF_g:.2f} N")


def test_topologie_submodell_einheit():
    """Topologie weist Schrittangaben ab (Meldung); Submodell rechnet einen Schritt (Faktor des letzten Schritts, Hinweis)."""
    from src.physics.topopt import check_supported
    from src.physics.submodel import _letzter_schritt
    from src.bc_arten import schrittzahl
    last = {"type": "force", "subtype": ML.KVEK, "value": [0.0, 0.0, -100.0], "display": "Kraft"}
    lager = {"type": "support", "subtype": ML.FEST, "value": "", "display": "Fest"}
    check("TOPO: Last ohne Schrittangabe erlaubt", check_supported([dict(lager), dict(last)], []) is None,
          check_supported([dict(lager), dict(last)], []))
    m1 = check_supported([dict(lager), dict(last, schritte={"1": 0.5, "2": 1.0})], [])
    check("TOPO: schritte mit Schritt 2 → Meldung", m1 is not None and "Lastschritte werden nicht unterstützt" in m1, m1)
    m2 = check_supported([dict(lager), dict(last, schritte={"1": 1.0})], [])
    check("TOPO: schritte nur Schritt 1 (N = 1) erlaubt", m2 is None, m2)
    m3 = check_supported([dict(lager, schritte={"1": 1.0}), dict(last)], [])
    check("TOPO: Angabe an einem Lager → Meldung des SchrittFehlers", m3 is not None and "Lager wirken in allen" in m3, m3)
    nb = _letzter_schritt(dict(last, schritte={"1": 0.5, "2": 0.25}), 2)
    check("SUB: Wert × Faktor des letzten Schritts, Schrittangaben entfernt",
          nb["value"] == [0.0, 0.0, -25.0] and "schritte" not in nb and "schritt" not in nb, nb["value"])
    nb = _letzter_schritt(dict(last), 2)
    check("SUB: ohne Angabe Faktor 1 im letzten Schritt, Wert unverändert", nb["value"] == [0.0, 0.0, -100.0], nb["value"])
    nb = _letzter_schritt(dict(last, schritte={"1": 1.0}), 2)
    check("SUB: Last nur im Schritt 1 → im letzten Schritt 0", nb["value"] == [0.0, 0.0, -0.0], nb["value"])
    check("SUB: schrittzahl der Gesamtbedingungen", schrittzahl([dict(last, schritte={"1": 1.0, "3": 0.5})]) == 3)


def test_api():
    """Schnittstelle (Doku 37): Projekt.setze_schritt, Ergebnis.schritte/schritt(k), schraubenkraefte, kontakt; Submodell
    aus dem letzten Schritt."""
    import json
    import shutil
    import tempfile
    from src.bc_arten import SchrittFehler
    from src.fem_api import Projekt
    cases = os.path.join(_ROOT, "validation", "cases")
    work = tempfile.mkdtemp(prefix="fem_lastschritte_")
    try:
        def projektdatei(fall):
            d = json.load(open(os.path.join(cases, fall + ".json"), encoding="utf-8"))
            shutil.copy(os.path.join(cases, d["cad_path"]), work)
            d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
            pfad = os.path.join(work, fall + ".json")
            json.dump(d, open(pfad, "w", encoding="utf-8"))
            return pfad
        # --- Welle (Kraft + Drehmoment, linear): Schritt 1 = halbe Last, Schritt 2 = volle Last
        p = Projekt(projektdatei("C1_Welle_Biegung_Torsion"))
        w = p._w
        e0 = p.loese(aufloesung=60)
        check("API: ohne Schrittangabe ein Schritt", e0.schritte == 1 and e0.schritt(1) is e0, e0.schritte)
        u_ref = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3).copy()
        vm_ref = np.asarray(w.computed_results["nodal_stress_vm"], dtype=np.float64).copy()
        try:
            e0.schritt(2)
            fehler = ""
        except IndexError as ex:
            fehler = str(ex)
        check("API: schritt(2) bei einem Schritt → IndexError mit Text", "nicht vorhanden" in fehler, fehler)
        p.setze_schritt("Kraft", faktoren={1: 0.5, 2: 1.0}).setze_schritt("Drehmoment", faktoren={1: 0.5, 2: 1.0})
        b_kraft = [b for b in w.bcs if "Kraft" in str(b.get("subtype"))][0]
        check("API: Faktoren gesetzt (Schlüssel als Text)", b_kraft["schritte"] == {"1": 0.5, "2": 1.0}, b_kraft.get("schritte"))
        e = p.loese(aufloesung=60)
        check("API: zwei Schritte, schritt(2) ist das Ergebnis selbst", e.schritte == 2 and e.schritt(2) is e and e.nummer == 2)
        u2 = np.asarray(w.computed_results["displacements"], dtype=np.float64).reshape(-1, 3)
        check("API: Schritt 2 (volle Last) = Rechnung mit einem Schritt (u ≤ 1e-6 relativ)",
              float(np.max(np.abs(u2 - u_ref)) / np.max(np.abs(u_ref))) <= 1e-6,
              f"{float(np.max(np.abs(u2 - u_ref)) / np.max(np.abs(u_ref))):.1e}")
        s1 = e.schritt(1)
        u1 = np.asarray(s1.daten["displacements"], dtype=np.float64).reshape(-1, 3)
        d1 = float(np.max(np.abs(u1 - 0.5 * u2)) / np.max(np.abs(u2)))
        check("API: Schritt 1 = halbe Last (linear, u ≤ 1e-6 relativ)", d1 <= 1e-6 and s1.nummer == 1, f"{d1:.1e}")
        vm1 = np.asarray(s1.feld("Spannung Von-Mises (MPa)"), dtype=np.float64)
        vm2 = np.asarray(e.feld("Spannung Von-Mises (MPa)"), dtype=np.float64)
        dv = float(np.max(np.abs(vm1 - 0.5 * vm2)) / np.max(vm2))
        check("API: Schritt 1 Feld „Spannung Von-Mises (MPa)“ = halbe Last (≤ 1e-5), Ergebnis danach wieder Schritt 2",
              dv <= 1e-5 and np.allclose(w.computed_results["nodal_stress_vm"], vm_ref, rtol=1e-4, atol=1e-6 * float(vm_ref.max())),
              f"{dv:.1e}")
        mx1, mx2 = s1.maximum("Spannung Von-Mises (MPa)")[0], e.maximum("Spannung Von-Mises (MPa)")[0]
        z1, z2 = s1.zusammenfassung(), e.zusammenfassung()
        check("API: Zusammenfassung mit Schritt/Schritten, Extremwert Schritt 1 < Schritt 2",
              z1["schritt"] == 1 and z2["schritt"] == 2 and z2["schritte"] == 2 and mx1 < mx2
              and abs(z1["max_verschiebung_mm"] - 0.5 * z2["max_verschiebung_mm"]) <= 1e-6 * z2["max_verschiebung_mm"],
              f"{z1}, {z2}")
        check("API: schritt(3) → IndexError", _wirft(lambda: e.schritt(3), IndexError))
        check("API: bericht/submodell an einem früheren Schritt → NotImplementedError",
              _wirft(lambda: s1.bericht("x.pdf"), NotImplementedError) and _wirft(lambda: s1.submodell([0, 1, 0, 1, 0, 1]), NotImplementedError))
        check("API: ohne Schraube/Kontakt leere Listen", e.schraubenkraefte == [] and e.kontakt == [])
        # --- Gültigkeit: Lager nimmt keine Angabe an, Randbedingung bleibt unverändert; Zurücksetzen
        lager = [b for b in w.bcs if b.get("type") == "support"][0]
        fehler = ""
        try:
            p.setze_schritt("Fest", faktoren={1: 1.0})
        except SchrittFehler as ex:
            fehler = str(ex)
        check("API: Angabe an einem Lager → SchrittFehler, Lager unverändert",
              "Lager wirken in allen" in fehler and "schritte" not in lager and "schritt" not in lager, fehler)
        check("API: schritt und faktoren zugleich → ValueError", _wirft(lambda: p.setze_schritt("Kraft", schritt=1, faktoren={1: 1.0}), ValueError))
        check("API: ungültiger Faktor → SchrittFehler, alte Angabe bleibt",
              _wirft(lambda: p.setze_schritt("Kraft", faktoren={1: "x"}), ValueError) and b_kraft["schritte"] == {"1": 0.5, "2": 1.0},
              b_kraft.get("schritte"))
        p.setze_schritt("Kraft", schritt=2)
        check("API: schritt = k an einer Last = {k: 1}", b_kraft["schritte"] == {"2": 1.0}, b_kraft.get("schritte"))
        p.setze_schritt("Kraft").setze_schritt("Drehmoment")
        check("API: ohne Angabe entfernt die Schrittangaben", "schritte" not in b_kraft and p._w.bcs and
              all("schritte" not in b for b in w.bcs))
        p.schliessen()
        # --- Submodell rechnet einen Schritt: Lochplatte H3, Kraft −500 N mit Faktoren {1: 1, 2: 0,5} (Schritt 2 = −250 N)
        # gegen dieselbe Platte mit −250 N in einem Schritt: Randverschiebung aus dem letzten Schritt, Last × Faktor des letzten
        pj = projektdatei("H3_Lochplatte_kleines_Loch")
        kasten = [0, 3, 0, 3, 0, 1]
        pa = Projekt(pj)
        pa.setze_wert("Kraft Normal", -250.0)
        ea = pa.loese(aufloesung=100)
        sa = ea.submodell(kasten, aufloesung=48)
        va = float(sa.werte_an([[0, 0.5, 0.5]], "nodal_stress_xx")[0])
        pa.schliessen()
        pb = Projekt(pj)
        pb.setze_schritt("Kraft Normal", faktoren={1: 1.0, 2: 0.5})
        eb = pb.loese(aufloesung=100)
        sb_ = eb.submodell(kasten, aufloesung=48)
        vb = float(sb_.werte_an([[0, 0.5, 0.5]], "nodal_stress_xx")[0])
        check("API: Grobrechnung hat 2 Schritte, Schritt 2 = −250 N (u ≤ 1e-6 relativ)",
              eb.schritte == 2 and float(np.max(np.abs(np.asarray(eb.daten["displacements"]) - np.asarray(ea.daten["displacements"])))
                                          / np.max(np.abs(np.asarray(ea.daten["displacements"])))) <= 1e-6)
        check("SUB: Hinweis „Submodell rechnet einen Schritt“ im Bericht, nicht bei einem Schritt",
              any(t.startswith("Submodell rechnet einen Schritt") for t in sb_.bericht)
              and not any(t.startswith("Submodell rechnet einen Schritt") for t in sa.bericht), sb_.bericht)
        check("SUB: Submodell aus dem letzten Schritt = Submodell der Last im letzten Schritt (σxx am Scheitel ≤ 1e-4)",
              abs(vb / va - 1) <= 1e-4 and abs(va) > 1.0, f"{vb:.4f} / {va:.4f} MPa ({abs(vb / va - 1):.1e})")
        pb.schliessen()
        # --- Schraube: Anziehschritt
        p = Projekt(projektdatei("T08_Schraube_Vorspannung"))
        sb = [b for b in p._w.bcs if b.get("type") == "force" and "Schraube" in str(b.get("subtype"))][0]
        p.setze_schritt("Schraube", schritt=2)
        check("API: Schraube → Anziehschritt 2", sb["schritt"] == 2 and "schritte" not in sb, sb.get("schritt"))
        check("API: Faktoren an einer Schraube → SchrittFehler, Anziehschritt bleibt",
              _wirft(lambda: p.setze_schritt("Schraube", faktoren={1: 1.0}), ValueError) and sb["schritt"] == 2, sb.get("schritt"))
        p.setze_schritt("Schraube")
        check("API: Schraube zurücksetzen entfernt den Anziehschritt", "schritt" not in sb)
        p.schliessen()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _wirft(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:                                                    # noqa: BLE001
        return False
    return False


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", default="", help="Kommagetrennt: N1, LS1, LS2, LS3, LS5, GL1, LS7, LS8, REIHE, ZW, ZWP, EINHEIT, API "
                                              "(LS3 = LS3/LS4, LS5 = LS5/LS6 mit LS3/LS4 als Bezug)")
    a = ap.parse_args()
    nur = {x.strip().upper() for x in a.nur.split(",") if x.strip()}

    def an(k):
        return not nur or k in nur
    if an("N1"):
        test_n1()
    if an("LS1"):
        test_ls1()
    if an("LS2"):
        test_ls2()
    haft = None
    if an("LS3") or an("LS5"):
        haft = test_ls3_ls4()
    if an("LS5"):
        test_ls5_ls6(*haft)
    if an("GL1"):
        test_gleiten_ueber_grenze()
    if an("LS8"):
        test_ls8()
    if an("REIHE"):
        test_reihenfolge()
    if an("EINHEIT"):
        test_topologie_submodell_einheit()
    if an("ZWP"):
        test_zwischenspeicher_pruefsumme()
    if an("ZW"):
        test_zwischenspeicher()
    if an("LS7"):
        test_ls7()
    if an("API"):
        test_api()
    print("Laufzeiten (Rechnung, Voxel, Zeit je Schritt in s, Kontakt-Iterationen je Schritt):")
    for z in ZEITEN:
        print("  ", z)
    print("ALLE TESTS OK" if ok else "FEHLER", flush=True)
    if "src.fem_api" in sys.modules:                  # mit Qt-Fenster (API): geordnet beenden, os._exit endet dort mit Segfault
        sys.exit(0 if ok else 1)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)
