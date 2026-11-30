"""
Schnittkräfte (ab v3.10.0, Roadmap I2.2 – dokumentation/14_schnittansicht.md § Schnittkräfte).

Kraft und Moment, die über eine Schnittebene durch das Material übertragen werden.

  * Ergebnis (exakt): aus dem Gleichgewicht der FE-Lösung. Der Solver liefert je Knoten die Elementkräfte K_elem·u
    (results["nodal_forces"], ohne Kontakt-, Lager- und Stabilisierungsfedern). Für die Knoten HINTER der Ebene ist
    −Σ K_elem·u genau die Kraft, die die Elemente über die Ebene auf diesen Teil übertragen (Knoten im Inneren tragen
    nur ihre äußere Last bei). Netzunabhängig im Gleichgewicht; Kontaktkräfte über eine Kontaktfuge zählen nicht mit.
  * Kontrolle: Integral des Spannungsvektors σ·n über die echte Schnittfläche (CAD-Kontur wie die Schnittansicht,
    section_cap.build_section_cap), Spannungen mit den Ansatzfunktionen an den Kantenmitten je Dreieck. Weicht ab, wo
    das Spannungsfeld grob aufgelöst ist (Querkraft im Kragbalken: 10 Voxel über die Höhe −4,7 %, 20 −1,1 %, 40 −0,3 %).
  * Grenze: Die Anfangsspannung vorgespannter Schrauben ist in K_elem·u nicht enthalten – ein Schnitt durch eine
    vorgespannte Schraube zeigt die Kraft ohne die Vorspannung (Hinweis "bolts").

Vorzeichen (eine Konvention für Hauptfenster, Python-Schnittstelle und Text, ab v4.2.17): F ist die Kraft, die der
WEGGESCHNITTENE Teil (hinter der Ebene) auf den SICHTBAREN Teil (Seite der Normale n) ausübt; M das zugehörige Moment um
den Flächenschwerpunkt (oder ref_point). Die Normale des sichtbaren Teils nach außen ist −n. Zerlegung mit dieser
Außennormalen: N = F·(−n) (> 0 Zug), Q = F + N n (Querkraft), M_t = M·(−n) (Torsion), M_b = M + M_t n (Biegung).
(Bis v4.2.16 lieferten F/M dieses Moduls und fem_api.schnittkraefte die Gegenkraft, nur das Hauptfenster negierte.)
"""
import numpy as np

STRESS_KEYS = ("nodal_stress_xx", "nodal_stress_yy", "nodal_stress_zz",
               "nodal_stress_xy", "nodal_stress_yz", "nodal_stress_xz")


def section_forces(cad_surface, normal, origin, pitch, mapper, results, ref_point=None, part_meshes=None,
                   voxel_points=None):
    """
    cad_surface: geschlossene, unverformte CAD-Triangulierung; mapper: VoxelFieldMapper des Voxelnetzes;
    results: Ergebnis-Dict des Solvers (Knotenspannungen, STRESS_KEYS, nodal_forces); voxel_points: Knoten des
    Voxelnetzes (für das Gleichgewicht; ohne sie nur das Spannungsintegral). Rückgabe: dict oder None.
    """
    try:
        from src.postprocessing.section_cap import build_section_cap, plane_basis
    except ImportError:
        from postprocessing.section_cap import build_section_cap, plane_basis
    n, _, _ = plane_basis(normal)
    cap = build_section_cap(cad_surface, n, np.asarray(origin, dtype=np.float64), pitch)
    if cap is None or cap.n_cells == 0:
        return None
    cap = cap.triangulate()
    P = np.asarray(cap.points, dtype=np.float64)
    T = cap.faces.reshape(-1, 4)[:, 1:]
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(B - A, C - A), axis=1)
    keep = area > 0
    A, B, C, area = A[keep], B[keep], C[keep], area[keep]
    q = np.concatenate([(A + B) / 2, (B + C) / 2, (C + A) / 2])            # Kantenmitten, Gewicht je 1/3
    w = np.tile(area / 3.0, 3)
    part = None
    if part_meshes is not None and len(part_meshes) > 1 and getattr(mapper, "n_parts", 1) > 1:
        try:
            from src.physics.solver import points_inside_cad
        except ImportError:
            from physics.solver import points_inside_cad
        part = np.full(len(q), -1, dtype=np.int64)
        for p_i, pm in enumerate(part_meshes):
            free = part < 0
            if free.any():
                part[np.where(free)[0][points_inside_cad(pm, q[free])]] = p_i
        part[part < 0] = 0
    v = mapper.interpolate(q, {k: np.asarray(results[k]) for k in STRESS_KEYS}, part=part)
    sxx, syy, szz, sxy, syz, sxz = (np.nan_to_num(np.asarray(v[k], dtype=np.float64)) for k in STRESS_KEYS)
    t = np.stack([sxx * n[0] + sxy * n[1] + sxz * n[2],
                  sxy * n[0] + syy * n[1] + syz * n[2],
                  sxz * n[0] + syz * n[1] + szz * n[2]], axis=1)          # Spannungsvektor σ·n
    A_tot = float(area.sum())
    cg = (w[:, None] * q).sum(axis=0) / A_tot
    ref = cg if ref_point is None else np.asarray(ref_point, dtype=np.float64)
    F_s = -(w[:, None] * t).sum(axis=0)                 # σ·n wirkt vom Normalenteil auf den Gegenteil; Konvention: Wirkung
    M_s = -(w[:, None] * np.cross(q - ref, t)).sum(axis=0)   # des weggeschnittenen auf den sichtbaren Teil → Vorzeichen drehen
    nf = results.get("nodal_forces")
    if nf is not None and voxel_points is not None and len(voxel_points) == len(nf):
        X = np.asarray(voxel_points, dtype=np.float64)
        back = (X - np.asarray(origin, dtype=np.float64)) @ n < 0
        nfb = np.asarray(nf, dtype=np.float64)[back]
        F = nfb.sum(axis=0)                              # Σ K_elem·u hinter der Ebene = Wirkung des weggeschnittenen Teils
        M = np.cross(X[back] - ref, nfb).sum(axis=0)     # auf den sichtbaren (Konvention siehe Modulkopf)
        method = "gleichgewicht"
    else:
        F, M, method = F_s, M_s, "spannungsintegral"
    N = float(-F @ n)                                    # Zug positiv: Außennormale des sichtbaren Teils ist −n
    Qv = F + N * n
    Mt = float(-M @ n)
    Mb = M + Mt * n
    return {"area": A_tot, "centroid": cg, "ref_point": ref, "normal": n, "F": F, "M": M, "N": N, "Q_vec": Qv,
            "method": method, "F_stress": F_s, "M_stress": M_s, "bolts": bool(results.get("has_bolts", False)),
            "Q": float(np.linalg.norm(Qv)), "M_t": Mt, "M_b_vec": Mb, "M_b": float(np.linalg.norm(Mb)),
            "n_nan": int(np.sum(~np.isfinite(np.asarray(v[STRESS_KEYS[0]], dtype=np.float64))))}


def format_section_forces(sf):
    """Kurzer Text für Statuszeile / Auswertungsbaum (Kräfte N, Momente Nm)."""
    if sf is None:
        return "Schnittkräfte: Ebene schneidet das Bauteil nicht"
    F, M = sf["F"], sf["M"] / 1000.0
    return (f"Schnittkräfte ({sf['area']:.1f} mm²): N = {sf['N']:.1f} N, Q = {sf['Q']:.1f} N, "
            f"M_t = {sf['M_t'] / 1000.0:.3f} Nm, M_b = {sf['M_b'] / 1000.0:.3f} Nm | "
            f"F = ({F[0]:.1f}, {F[1]:.1f}, {F[2]:.1f}) N, M = ({M[0]:.3f}, {M[1]:.3f}, {M[2]:.3f}) Nm um "
            f"({sf['ref_point'][0]:.2f}, {sf['ref_point'][1]:.2f}, {sf['ref_point'][2]:.2f})")
