import os
import time
import warp as wp
import numpy as np

# A2/M1: Lastarten über die feste Kennung bc["art"] (Doku 11 „Kennungen“), nicht über den Menütext
from src.bc_arten import Art, LAGER_FEST, LAGER_GELENK, art_von_bc, typ_von_art, fernpunkt_sperre, fernpunkt_text
from src.bc_arten import (ZYLINDER_STREUUNG_MAX, ACHSE_AUS_ZYLINDER, zylinder_abweichung, achse_fehlt_text, achsen_aus_richtung,
                          fernpunkt_achsen, lager_ohne_knoten_text, migriere, rechenart)
# Lastschritte (L2a, Doku 48): Schrittzahl, Faktor je Schritt, Anziehschritt der Schrauben
from src.bc_arten import schrittzahl, schritt_faktor, anziehschritt, schritt_frei, mit_einzelfaktor

# Initialisiere NVIDIA Warp
wp.init()


@wp.kernel
def check_inside_kernel(mesh: wp.uint64, points: wp.array(dtype=wp.vec3), is_inside: wp.array(dtype=wp.int32)):
    tid = wp.tid()
    p = points[tid]
    # FIX: Vorzeichen über die (generalisierte) Windungszahl statt über die Normale des nächsten
    # Dreiecks. sign_normal stufte z.B. Punkte mitten in dünnen Platten mit langen, spitzen
    # CAD-Dreiecken als "außen" ein → fehlende Steifigkeit in Cut-Cells, falsche Randvoxel.
    max_dist = 1e6
    query = wp.mesh_query_point_sign_winding_number(mesh, p, max_dist)
    if query.sign < 0.0:
        is_inside[tid] = 1
    else:
        is_inside[tid] = 0

@wp.kernel
def signed_distance_kernel(mesh: wp.uint64, points: wp.array(dtype=wp.vec3), sd: wp.array(dtype=wp.float32),
                           nn: wp.array(dtype=wp.vec3)):
    """Vorzeichenbehafteter Abstand zur Oberfläche (> 0 im Material), Vorzeichen über die Windungszahl."""
    tid = wp.tid()
    p = points[tid]
    query = wp.mesh_query_point_sign_winding_number(mesh, p, 1e6)
    d = float(0.0)
    nrm = wp.vec3(0.0, 0.0, 1.0)
    if query.result:
        cp = wp.mesh_eval_position(mesh, query.face, query.u, query.v)
        d = wp.length(p - cp)
        if d > 1e-12:
            nrm = (p - cp) / d
        else:
            nrm = wp.mesh_eval_face_normal(mesh, query.face)
    if query.sign < 0.0:
        sd[tid] = d
    else:
        sd[tid] = -d
    nn[tid] = nrm


def _merged_cad_surface(cad_mesh):
    """Geschlossene, triangulierte CAD-Oberfläche (Baugruppen: alle Bauteile zusammengeführt)."""
    import pyvista as pv
    if isinstance(cad_mesh, (list, tuple)):
        surfs = [m if isinstance(m, pv.PolyData) else m.extract_surface() for m in cad_mesh]
        cad_mesh = surfs[0].merge(surfs[1:]) if len(surfs) > 1 else surfs[0]
    if not isinstance(cad_mesh, pv.PolyData):
        cad_mesh = cad_mesh.extract_surface()
    return cad_mesh.triangulate()

def points_inside_cad(cad_mesh, points):
    """Innen/Außen-Test beliebig vieler Punkte gegen die CAD-Oberfläche (GPU)."""
    surf = _merged_cad_surface(cad_mesh)
    faces = surf.faces.reshape(-1, 4)[:, 1:]
    mesh = wp.Mesh(points=wp.array(surf.points.astype(np.float32), dtype=wp.vec3),
                   indices=wp.array(faces.flatten().astype(np.int32), dtype=int))
    out = wp.zeros(len(points), dtype=wp.int32)
    wp.launch(check_inside_kernel, dim=len(points),
              inputs=[mesh.id, wp.array(np.asarray(points, dtype=np.float32), dtype=wp.vec3), out])
    return out.numpy().astype(bool)


def plane_section_area(cad_mesh, axis, s):
    """Fläche des Schnitts einer geschlossenen CAD-Oberfläche mit der Ebene {x : x·axis = s} (mm²).

    Vorzeichenbehaftete Polygonfläche aus den Schnittsegmenten (je Dreieck, nach der Außennormale des Dreiecks
    orientiert): Außenkonturen zählen positiv, Bohrungen negativ – ohne Konturen zusammenzusetzen. Exakt für die
    Dreiecksfläche (Sehnenfehler der Tessellierung ≈ 0,1 % bei Rundquerschnitten). Rückgabe 0.0, wenn die Ebene das
    Netz nicht schneidet.
    """
    surf = _merged_cad_surface(cad_mesh)
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    tri = surf.faces.reshape(-1, 4)[:, 1:]
    p = np.asarray(surf.points, dtype=np.float64)
    c0 = a * float(s)                                  # Punkt auf der Ebene (Ursprung der Flächensumme)
    d = (p - c0) @ a                                   # vorzeichenbehafteter Abstand der Knoten zur Ebene
    d[np.abs(d) < 1e-9] = 1e-9                         # Knoten genau in der Ebene: zur positiven Seite
    dt = d[tri]                                        # (T, 3)
    npos = (dt > 0).sum(axis=1)
    cut = (npos == 1) | (npos == 2)
    if not np.any(cut):
        return 0.0
    tri, dt = tri[cut], dt[cut]
    npos = npos[cut]
    # Einzelner Knoten auf der anderen Seite (lone) und die beiden anderen (A, B)
    lone = np.where(npos == 1, np.argmax(dt > 0, axis=1), np.argmax(dt < 0, axis=1))
    rows = np.arange(len(tri))
    ia, ib = (lone + 1) % 3, (lone + 2) % 3
    vL, vA, vB = p[tri[rows, lone]], p[tri[rows, ia]], p[tri[rows, ib]]
    dL, dA, dB = dt[rows, lone], dt[rows, ia], dt[rows, ib]
    pA = vL + ((dL / (dL - dA))[:, None]) * (vA - vL)
    pB = vL + ((dL / (dL - dB))[:, None]) * (vB - vL)
    # Außennormale aus der Windung (v0, v1, v2); Konturrichtung t = a × m (m: Außennormale in der Ebene)
    v0, v1, v2 = p[tri[:, 0]], p[tri[:, 1]], p[tri[:, 2]]
    nt = np.cross(v1 - v0, v2 - v0)
    tdir = np.cross(a[None, :], nt)
    flip = np.einsum('ij,ij->i', pB - pA, tdir) < 0
    q0 = np.where(flip[:, None], pB, pA) - c0
    q1 = np.where(flip[:, None], pA, pB) - c0
    return float(abs(0.5 * np.sum(np.cross(q0, q1) @ a)))


@wp.kernel
def closest_distance_kernel(mesh: wp.uint64, points: wp.array(dtype=wp.vec3), out: wp.array(dtype=wp.float32)):
    tid = wp.tid()
    p = points[tid]
    q = wp.mesh_query_point_no_sign(mesh, p, 1.0e6)
    if q.result:
        c = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        out[tid] = wp.length(p - c)
    else:
        out[tid] = 1.0e30

def points_distance_to_mesh(surface, points):
    """Ungerichteter Abstand vieler Punkte zum nächsten Punkt eines (auch offenen) Dreiecksnetzes (GPU)."""
    import pyvista as pv
    surf = surface if isinstance(surface, pv.PolyData) else surface.extract_surface()
    surf = surf.triangulate()
    faces = surf.faces.reshape(-1, 4)[:, 1:]
    mesh = wp.Mesh(points=wp.array(np.asarray(surf.points, dtype=np.float32), dtype=wp.vec3),
                   indices=wp.array(faces.flatten().astype(np.int32), dtype=int))
    out = wp.zeros(len(points), dtype=wp.float32)
    wp.launch(closest_distance_kernel, dim=len(points),
              inputs=[mesh.id, wp.array(np.asarray(points, dtype=np.float32), dtype=wp.vec3), out])
    return out.numpy().astype(np.float64)

@wp.kernel
def reaction_traction_kernel(grid_f: wp.uint64, pf: wp.array(dtype=wp.vec3d), ff: wp.array(dtype=wp.vec3d),
                             grid_t: wp.uint64, pt: wp.array(dtype=wp.vec3d), at: wp.array(dtype=wp.float64),
                             xs: wp.array(dtype=wp.vec3d), ns: wp.array(dtype=wp.vec3d), sg: wp.float64, h: wp.float64,
                             t_out: wp.array(dtype=wp.vec3d), a_out: wp.array(dtype=wp.float64)):
    i = wp.tid()
    x = xs[i]
    n = ns[i]
    xq = wp.vec3(float(x[0]), float(x[1]), float(x[2]))
    rn = wp.float64(3.0) * sg + wp.float64(2.0) * h
    rt = wp.float64(3.0) * sg
    s2 = sg * sg
    acc = wp.vec3d(wp.float64(0.0), wp.float64(0.0), wp.float64(0.0))
    j = int(0)
    q = wp.hash_grid_query(grid_f, xq, float(rn) * 1.001)       # Kandidaten über fp32-Gitter, Prüfung in fp64
    while wp.hash_grid_query_next(q, j):
        d = pf[j] - x
        d2 = wp.dot(d, d)
        dn = wp.dot(d, n)
        # Abschneiden wie bei den Flächenstücken bei 3σ entlang der Fläche (bis v4.1.16 Kräfte bis 3σ + 2h, Flächen bis
        # 3σ: Spannung systematisch um den Faktor 1/(1 − e^−4,5) = +1,1 % zu groß; ebene Einspannung −1,07 → +0,03 %)
        if d2 <= rn * rn and wp.abs(dn) <= wp.float64(2.0) * h and d2 - dn * dn <= rt * rt:
            acc = acc + wp.exp(wp.float64(-0.5) * wp.max(d2 - dn * dn, wp.float64(0.0)) / s2) * ff[j]
    a = wp.float64(0.0)
    k = int(0)
    qt = wp.hash_grid_query(grid_t, xq, float(rt) * 1.001)
    while wp.hash_grid_query_next(qt, k):
        e = pt[k] - x
        e2 = wp.dot(e, e)
        if e2 <= rt * rt:
            a = a + wp.exp(wp.float64(-0.5) * e2 / s2) * at[k]
    t_out[i] = acc
    a_out[i] = a

def reaction_traction_gpu(pf, ff, pt, at, xs, ns, sg, h):
    """Je Fußpunkt Σ w·F (Lagerkräfte der Knoten, Gauß-Kern über den Abstand entlang der Fläche, |Normalabstand| ≤ 2h,
    bis 3σ entlang der Fläche) und Σ w·A (feine Flächenstücke bis 3σ) – Spannung aus den Lagerreaktionen (Doku 44 § 7) auf der GPU."""
    keep = []
    def _grid(p, r):
        a32 = wp.array(np.asarray(p, dtype=np.float32), dtype=wp.vec3)
        g = wp.HashGrid(128, 128, 128)
        g.build(a32, float(r))
        keep.append(a32)
        return g
    d64 = lambda a: wp.array(np.ascontiguousarray(a, dtype=np.float64), dtype=wp.vec3d)   # noqa: E731
    gf = _grid(pf, 3.0 * sg + 2.0 * h)
    gt = _grid(pt, 3.0 * sg)
    t_out = wp.zeros(len(xs), dtype=wp.vec3d)
    a_out = wp.zeros(len(xs), dtype=wp.float64)
    wp.launch(reaction_traction_kernel, dim=len(xs),
              inputs=[gf.id, d64(pf), d64(ff), gt.id, d64(pt), wp.array(np.asarray(at, dtype=np.float64), dtype=wp.float64),
                      d64(xs), d64(ns), wp.float64(sg), wp.float64(h), t_out, a_out])
    return t_out.numpy().astype(np.float64), a_out.numpy().astype(np.float64)

def _spacing(L):
    """Voxel-Kantenlängen (hx, hy, hz). Akzeptiert einen Skalar (Würfel) oder 3 Werte (Quader)."""
    h = np.broadcast_to(np.asarray(L, dtype=np.float64), (3,)).copy()
    return h

def get_voxel_spacing(voxel_mesh):
    """
    Liest die TATSÄCHLICHEN Voxel-Kantenlängen aus dem Netz. PyVista's voxelize(spacing=pitch)
    rundet die Zellanzahl pro Achse und passt die Kantenlänge je Achse an – die Voxel sind
    daher i.A. Quader (z.B. 3.125 x 3.5 x 3.3 mm) und NICHT Würfel der Kantenlänge 'pitch'.
    """
    cells = voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    # Stichprobe genügt für die Zellgröße (alle Zellen einer Voxelisierung sind gleich groß)
    sample = cells[::max(1, len(cells) // 200000)]
    pts = voxel_mesh.points[sample].astype(np.float64)
    ext = pts.max(axis=1) - pts.min(axis=1)
    h_cell = np.median(ext, axis=0)
    # Punkte liegen als float32 vor -> Rundungsrauschen je Zelle (bei feinen Netzen / großen
    # Koordinaten > 1e-4 relativ). Kantenlänge daher aus der GESAMTausdehnung des Gitters
    # geteilt durch die Anzahl Zellschichten bestimmen – das Rauschen mittelt sich heraus.
    used_mask = np.bincount(cells.ravel(), minlength=voxel_mesh.n_points) > 0
    used = voxel_mesh.points[used_mask].astype(np.float64)
    span = used.max(axis=0) - used.min(axis=0)
    n_layers = np.maximum(np.round(span / h_cell), 1.0)
    h = span / n_layers
    # Nur echte Abweichungen (verschiedene Zellgrößen) ablehnen, nicht float32-Rauschen
    if np.any(np.abs(ext - h) > 1e-2 * h):
        raise RuntimeError("Voxel-Netz ist nicht regulär (unterschiedliche Zellgrößen) – Solver unterstützt nur reguläre Gitter.")
    return h

# Element mit inkompatiblen Moden (Wilson/Taylor): 9 elementinterne Zusatzmoden phi = (1-xi^2, 1-eta^2, 1-zeta^2) je
# Verschiebungsrichtung, je Element statisch kondensiert -> Ke bleibt 24x24 (Solver/Multigrid unverändert), kein
# Schub- und Volumen-Locking. Immer an (ab v3.6.1 kein Schalter mehr); das klassische HEXA8 gibt es nur noch als
# Vergleich über get_hexahedron_stiffness(..., incompatible=False).
# Randzellen: 27 Gauß-Punkte (3x3x3), bis v4.2.10 Ja/Nein-Proben, ab v4.2.11 Füllanteil je Teilquader (CUT_RAMP,
# CUT_LEVELS unten). Die Momentenanpassung (Gewichte aus dem echten
# Anschnitt, v3.5.0–v4.2.6 als Option) wurde in v4.2.7 nach Messung entfernt: an glatten Innenflächen besser, an
# Kerben überschätzt sie die Spitze (Lochplatte 30,74 -> 31,27 MPa auch ohne Symmetrieebene), keine geometrische
# Wahl je Zelle trennt Kerbe und Bohrung (dokumentation/33).


# 3-Punkt-Gauß-Regel (exakt): Stützstellen ±√0,6 und 0, Gewichte 5/9, 8/9, 5/9
GP3 = np.array([-np.sqrt(0.6), 0.0, np.sqrt(0.6)])
# Randzellen ab v4.2.11: Füllanteil je Gauß-Punkt (Teilquader) statt 0/1 – Rampe über CUT_RAMP · halbe Ausdehnung des
# Teilquaders entlang der Flächennormalen, gerundet auf 1/CUT_LEVELS (Messreihe Doku 33 Paket G3: Rampe 1 → T09 an der
# Einspannung rot; ohne Rundung H5 4,5 statt 1,9 GB)
CUT_RAMP = 0.5
CUT_LEVELS = 4
# Stabilisierung jeder Randzelle: + CUT_STAB·K_std (Faktor wie in cut_cells_gpu.cc_ke_kernel); die Wärmelast der Randzellen
# enthält denselben Anteil der vollen Zelle, sonst ist eine freie Wärmedehnung nicht exakt spannungsfrei (W1, Doku 47)
CUT_STAB = 1.0e-4
# UA6 (U25): starrer Körper im Rapid-Modus = E-Modul × 1000 (gemessen K4 Hertz, Zylinder starr: 6/6 gegen Hertz mit
# E* = E/(1 − ν²), p₀ +2,9 %; 55 statt 93 Iterationen, 48 statt 92 s; Doku 33 „UA6“)
STARR_FAKTOR = 1000.0
GW3 = np.array([5.0 / 9.0, 8.0 / 9.0, 5.0 / 9.0])


def _B_matrix(xi, eta, zeta, h):
    """B (6x24) des trilinearen Hexaeders am Punkt (xi, eta, zeta), Voigt [xx, yy, zz, xy, yz, xz] mit Gleitungen."""
    nodes = ((-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))
    ix, iy, iz = 2.0 / h
    B = np.zeros((6, 24))
    for i, (a, b, c) in enumerate(nodes):
        dx = 0.125 * a * (1 + b * eta) * (1 + c * zeta) * ix
        dy = 0.125 * b * (1 + a * xi) * (1 + c * zeta) * iy
        dz = 0.125 * c * (1 + a * xi) * (1 + b * eta) * iz
        k = 3 * i
        B[0, k] = dx; B[1, k + 1] = dy; B[2, k + 2] = dz
        B[3, k] = dy; B[3, k + 1] = dx
        B[4, k + 1] = dz; B[4, k + 2] = dy
        B[5, k] = dz; B[5, k + 2] = dx
    return B


def _G_matrix(xi, eta, zeta, h):
    """Dehnungen der 9 inkompatiblen Moden (6x9). alpha[3*m + d]: Mode m (1-xi^2, 1-eta^2, 1-zeta^2), Richtung d."""
    gx, gy, gz = -2.0 * xi * 2.0 / h[0], -2.0 * eta * 2.0 / h[1], -2.0 * zeta * 2.0 / h[2]
    G = np.zeros((6, 9))
    G[0, 0] = gx                  # eps_xx  <- u_x Mode xi
    G[1, 4] = gy                  # eps_yy  <- u_y Mode eta
    G[2, 8] = gz                  # eps_zz  <- u_z Mode zeta
    G[3, 3] = gy; G[3, 1] = gx    # gamma_xy = du_x/dy + du_y/dx
    G[4, 7] = gz; G[4, 5] = gy    # gamma_yz = du_y/dz + du_z/dy
    G[5, 6] = gz; G[5, 2] = gx    # gamma_xz = du_x/dz + du_z/dx
    return G


def incompatible_standard(E, nu, L):
    """Kondensierte Standardmatrix (24x24) und Rückrechnung der Zusatzmoden R (9x24), alpha = R u_e (2x2x2-Gauß)."""
    C = get_material_C_matrix(E, nu).astype(np.float64)
    h = _spacing(L)
    detJ = np.prod(h) / 8.0
    g = 1.0 / np.sqrt(3.0)
    Kcc = np.zeros((24, 24)); Kci = np.zeros((24, 9)); Kii = np.zeros((9, 9))
    for xi in (-g, g):
        for eta in (-g, g):
            for zeta in (-g, g):
                B = _B_matrix(xi, eta, zeta, h); G = _G_matrix(xi, eta, zeta, h)
                Kcc += B.T @ C @ B * detJ
                Kci += B.T @ C @ G * detJ
                Kii += G.T @ C @ G * detJ
    R = -np.linalg.solve(Kii, Kci.T)
    K = Kcc + Kci @ R
    return 0.5 * (K + K.T), R


def compute_cut_cell_matrices(E, nu, L, voxel_mesh, boundary_cell_ids, cad_mesh):
    import pyvista as pv
    import time
    print(f"Berechne {len(boundary_cell_ids)} individuelle Cut-Cell-Matrizen (3x3x3 Gauß-Punkte, Füllanteil je Teilquader)...")
    t0 = time.time()
    
    C = get_material_C_matrix(E, nu)

    nodes_local = np.array([
        [-1, -1, -1], [ 1, -1, -1], [ 1,  1, -1], [-1,  1, -1],
        [-1, -1,  1], [ 1, -1,  1], [ 1,  1,  1], [-1,  1,  1]
    ], dtype=np.float64)
    
    # 3x3x3 Sub-Voxel Integration
    gp = GP3
    weights = GW3
    
    gauss_points = []
    gauss_weights = []
    for i in range(3):
        for j in range(3):
            for k in range(3):
                gauss_points.append((gp[i], gp[j], gp[k]))
                gauss_weights.append(weights[i] * weights[j] * weights[k])
                
    num_gp = len(gauss_points)
    num_cells = len(boundary_cell_ids)
    
    h = _spacing(L)
    hw = h / 2.0
    gp_array = np.array(gauss_points, dtype=np.float64)          # Shape (27, 3)
    # Füllanteil je Prüfpunkt (ab v4.2.11, Doku 21/25 § 16): statt 0/1 der Anteil des Teilquaders, den der Gauß-Punkt
    # vertritt (Gewichte 5/9, 8/9, 5/9 → Intervalle [−1, −4/9], [−4/9, 4/9], [4/9, 1]), auf der Materialseite der Fläche –
    # Ebene durch den nächsten Flächenpunkt, linear über CUT_RAMP · Ausdehnung des Quaders entlang der Normalen,
    # gerundet auf 1/CUT_LEVELS. Mit 0/1 sprang die Zellsteifigkeit, sobald ein Punkt die Fläche kreuzte (Welle im
    # Kontaktdruck K4 −3,8…+2,8 %, Doku 33 Paket G3); die Rundung hält die Zahl verschiedener Matrizen klein.
    # Ab v4.2.29 (Z3) rechnen Zellmittelpunkte, Prüfpunkte, Innen/Außen, Stufen und Musterschlüssel in Kernels
    # (cut_cells_gpu.cell_levels); vorher numpy auf 9,3 Mio. Punkten.
    bc1 = np.array([-13.0 / 18.0, 0.0, 13.0 / 18.0]); bh1 = np.array([5.0 / 18.0, 4.0 / 9.0, 5.0 / 18.0])
    bcx = np.array([(bc1[i], bc1[j], bc1[k]) for i in range(3) for j in range(3) for k in range(3)])
    bhx = np.array([(bh1[i], bh1[j], bh1[k]) for i in range(3) for j in range(3) for k in range(3)])

    t_gpu_start = time.time()
    cad_surf = _merged_cad_surface(cad_mesh)
    faces = cad_surf.faces.reshape(-1, 4)[:, 1:]
    import warp as wp
    mesh_gpu = wp.Mesh(points=wp.array(cad_surf.points, dtype=wp.vec3), indices=wp.array(faces.flatten(), dtype=int))
    try:
        from src.physics.cut_cells_gpu import cell_levels
    except ImportError:
        from physics.cut_cells_gpu import cell_levels
    cells_array = voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    is_inside, lev, pattern_key = cell_levels(mesh_gpu.id, np.asarray(voxel_mesh.points), cells_array[boundary_cell_ids], h,
                                              gp_array, bcx, bhx * hw[None, :], CUT_RAMP, CUT_LEVELS)
    frac = lev.astype(np.float64) / CUT_LEVELS
    print(f"GPU-Prüfpunkte, Innen/Außen und Füllstufen für {num_cells * num_gp} Punkte dauerte {time.time() - t_gpu_start:.4f}s")

    # Vektorisierter Matrix-Zusammenbau
    t_mat = time.time()
    detJ = np.prod(h) / 8.0
    invJx, invJy, invJz = 2.0 / h
    
    integ_inside, integ_pts, integ_w = is_inside, np.array(gauss_points), np.asarray(gauss_weights)

    K_int = np.zeros((len(integ_pts), 24, 24), dtype=np.float64)
    for g_idx, (xi, eta, zeta) in enumerate(integ_pts):
        B = np.zeros((6, 24), dtype=np.float64)
        for i in range(8):
            xi_i, eta_i, zeta_i = nodes_local[i]
            B_dx = 0.125 * xi_i * (1 + eta * eta_i) * (1 + zeta * zeta_i) * invJx
            B_dy = 0.125 * eta_i * (1 + xi * xi_i) * (1 + zeta * zeta_i) * invJy
            B_dz = 0.125 * zeta_i * (1 + xi * xi_i) * (1 + eta * eta_i) * invJz
            col = i * 3
            B[0, col] = B_dx; B[1, col+1] = B_dy; B[2, col+2] = B_dz
            B[3, col] = B_dy; B[3, col+1] = B_dx
            B[4, col+1] = B_dz; B[4, col+2] = B_dy
            B[5, col] = B_dz; B[5, col+2] = B_dx
        K_int[g_idx] = B.T @ C @ B * detJ * integ_w[g_idx]

    # Die Matrix einer Randzelle hängt NUR von ihrem Innen/Außen-Muster ab. Bei realen Bauteilen
    # (ebene Flächen, Platten, Bohrungen) teilen sich tausende Zellen dasselbe Muster -> jede Matrix
    # nur einmal pro Muster speichern. Spart GB an Speicher und Bandbreite pro PCG-Iteration.
    # Schlüssel = 27 Füllstufen als Ziffern zur Basis 5 (cut_cells_gpu.cc_key_kernel), gleiche Ordnung wie der frühere Byte-Vergleich
    _, first, pattern_of_cell = np.unique(pattern_key, return_index=True, return_inverse=True)
    unique_inside = frac[first]
    n_unique = len(first)

    K_flat = K_int.reshape(len(integ_pts), -1)
    # Taylor-Korrektur der inkompatiblen Moden über den MATERIALANTEIL der Zelle:
    # G~ = G - Gbar, Gbar = Mittel von G über die Integrationspunkte im Material -> konstante Dehnungen exakt
    # (Patch-Test auch in teilgefüllten Zellen). Summen linear in den Innen/Außen-Bits:
    #   Kci = sum w B^T C G - S_B^T C S_G / V,  Kii = sum w G^T C G - S_G^T C S_G / V
    # Die Matrizen je Muster entstehen ab v4.2.29 (Z3) in cut_cells_gpu.py (float64-Kernel, vorher numpy 1,7 s).
    try:
        from src.physics.cut_cells_gpu import pattern_matrices
    except ImportError:
        from physics.cut_cells_gpu import pattern_matrices
    nI = len(integ_pts)
    wd = np.asarray(integ_w) * detJ
    Bg = np.stack([_B_matrix(*p, h) for p in integ_pts]); Gg = np.stack([_G_matrix(*p, h) for p in integ_pts])
    A_BG = np.einsum('gki,kl,glj,g->gij', Bg, C, Gg, wd).reshape(nI, -1)
    A_GG = np.einsum('gki,kl,glj,g->gij', Gg, C, Gg, wd).reshape(nI, -1)
    SB = (Bg * wd[:, None, None]).reshape(nI, -1)
    SG = (Gg * wd[:, None, None]).reshape(nI, -1)
    Kii_full = A_GG.sum(axis=0).reshape(9, 9)
    # Stabilisierung: FCM-Stabilisierung 1e-4 K_std (1e-2..1e-4 getestet: ohne Einfluss auf die Spannungen)
    K_std = get_hexahedron_stiffness(E, nu, L)
    Ke_custom, R_custom, Gbar_custom = pattern_matrices(unique_inside, K_flat, A_BG, A_GG, SB, SG, wd, C, Kii_full, K_std)

    # Gefüllter Volumenanteil je Zelle (Gewichte summieren sich auf 8)
    volume_fraction = frac @ integ_w / 8.0

    print(f"Matrix-Zusammenbau vektorisiert in {time.time() - t_mat:.4f}s "
          f"({num_cells} Randzellen, {n_unique} verschiedene Muster)")
    print(f"Gesamte Cut-Cell Matrizen in {time.time() - t0:.2f}s")

    return (Ke_custom, np.asarray(pattern_of_cell).ravel().astype(np.int32), volume_fraction, is_inside,
            R_custom, Gbar_custom, frac)

def get_hexahedron_stiffness(E, nu, L, incompatible=None):
    """
    Berechnet die lokale 24x24 Steifigkeitsmatrix K_e für einen Voxel (Kantenlänge L)
    mittels 2x2x2 Gauss-Quadratur. incompatible (Standard True): mit inkompatiblen Moden, kondensiert; False =
    klassisches HEXA8 (nur noch als Vergleich, z. B. tests/test_genauigkeit.py).
    """
    if True if incompatible is None else incompatible:
        return incompatible_standard(E, nu, L)[0]
    C = get_material_C_matrix(E, nu)
    h = _spacing(L)
    detJ = np.prod(h) / 8.0
    gp = 1.0 / np.sqrt(3.0)
    Ke_full = np.zeros((24, 24), dtype=np.float64)
    for xi, eta, zeta in [(-gp, -gp, -gp), (gp, -gp, -gp), (gp, gp, -gp), (-gp, gp, -gp),
                          (-gp, -gp, gp), (gp, -gp, gp), (gp, gp, gp), (-gp, gp, gp)]:
        B = _B_matrix(xi, eta, zeta, h)
        Ke_full += B.T @ C @ B * detJ
    return Ke_full

@wp.kernel
def worst_principal_kernel(t: wp.array(dtype=wp.float32, ndim=2), shear_factor: wp.float32,
                           out: wp.array(dtype=wp.float32)):
    """Betragsmäßig größte Hauptkomponente (mit Vorzeichen) eines Voigt-Tensors [xx,yy,zz,xy,yz,xz]."""
    tid = wp.tid()
    xx = t[tid, 0]
    if wp.isnan(xx):
        out[tid] = xx
        return
    xy = t[tid, 3] * shear_factor
    yz = t[tid, 4] * shear_factor
    xz = t[tid, 5] * shear_factor
    T = wp.mat33(xx, xy, xz,
                 xy, t[tid, 1], yz,
                 xz, yz, t[tid, 2])
    Q = wp.mat33()
    ev = wp.vec3()
    wp.eig3(T, Q, ev)
    lo = wp.min(ev[0], wp.min(ev[1], ev[2]))
    hi = wp.max(ev[0], wp.max(ev[1], ev[2]))
    if wp.abs(hi) > wp.abs(lo):
        out[tid] = hi
    else:
        out[tid] = lo

def compute_principals(raw_tensors, is_strain=False):
    """Worst Principal je Zeile – auf der GPU (vorher numpy.eigvalsh: mehrere Sekunden bei Mio. Werten)."""
    N = raw_tensors.shape[0]
    if N == 0:
        return np.zeros(0, dtype=np.float64)
    t_gpu = wp.array(np.ascontiguousarray(raw_tensors, dtype=np.float32), dtype=wp.float32)
    out = wp.zeros(N, dtype=wp.float32)
    wp.launch(worst_principal_kernel, dim=N, inputs=[t_gpu, wp.float32(0.5 if is_strain else 1.0), out])
    return out.numpy().astype(np.float64)

@wp.kernel
def principal_values_kernel(t: wp.array(dtype=wp.float32, ndim=2), shear_factor: wp.float32,
                            out: wp.array(dtype=wp.float32, ndim=2)):
    """Drei Hauptwerte absteigend (1 >= 2 >= 3) eines Voigt-Tensors [xx,yy,zz,xy,yz,xz]."""
    tid = wp.tid()
    xx = t[tid, 0]
    if wp.isnan(xx):
        out[tid, 0] = xx
        out[tid, 1] = xx
        out[tid, 2] = xx
        return
    xy = t[tid, 3] * shear_factor
    yz = t[tid, 4] * shear_factor
    xz = t[tid, 5] * shear_factor
    T = wp.mat33(xx, xy, xz,
                 xy, t[tid, 1], yz,
                 xz, yz, t[tid, 2])
    Q = wp.mat33()
    ev = wp.vec3()
    wp.eig3(T, Q, ev)
    a = ev[0]
    b = ev[1]
    c = ev[2]
    hi = wp.max(a, wp.max(b, c))
    lo = wp.min(a, wp.min(b, c))
    out[tid, 0] = hi
    out[tid, 1] = a + b + c - hi - lo
    out[tid, 2] = lo

def compute_principal_values(raw_tensors, is_strain=False):
    """Hauptwerte (N, 3) absteigend sortiert – auf der GPU. Dehnungen mit technischer Gleitung (Faktor 0.5)."""
    N = raw_tensors.shape[0]
    if N == 0:
        return np.zeros((0, 3), dtype=np.float64)
    t_gpu = wp.array(np.ascontiguousarray(raw_tensors, dtype=np.float32), dtype=wp.float32)
    out = wp.zeros((N, 3), dtype=wp.float32)
    wp.launch(principal_values_kernel, dim=N, inputs=[t_gpu, wp.float32(0.5 if is_strain else 1.0), out])
    return out.numpy().astype(np.float64)

@wp.kernel
def tensor_invariants_kernel(t: wp.array(dtype=wp.float32, ndim=2), shear_factor: wp.float32, vm_shear: wp.float32,
                             with_p: int, out_vm: wp.array(dtype=wp.float32), out_worst: wp.array(dtype=wp.float32),
                             out_p: wp.array(dtype=wp.float32, ndim=2)):
    """Je Voigt-Tensor [xx,yy,zz,xy,yz,xz] in einem Durchgang: Wurzel der Von-Mises-Summe, betragsmäßig größte
    Hauptkomponente (mit Vorzeichen) und – mit with_p – die drei Hauptwerte absteigend. Gleiche Formeln und gleiche
    Eigenwertberechnung (wp.eig3) wie compute_von_mises, worst_principal_kernel und principal_values_kernel."""
    tid = wp.tid()
    xx = t[tid, 0]
    yy = t[tid, 1]
    zz = t[tid, 2]
    xy = t[tid, 3]
    yz = t[tid, 4]
    xz = t[tid, 5]
    term1 = (xx - yy) * (xx - yy) + (yy - zz) * (yy - zz) + (zz - xx) * (zz - xx)
    term2 = vm_shear * (xy * xy + yz * yz + xz * xz)
    out_vm[tid] = wp.sqrt(0.5 * (term1 + term2))
    if wp.isnan(xx):
        out_worst[tid] = xx
        if with_p != 0:
            out_p[tid, 0] = xx
            out_p[tid, 1] = xx
            out_p[tid, 2] = xx
        return
    sxy = xy * shear_factor
    syz = yz * shear_factor
    sxz = xz * shear_factor
    T = wp.mat33(xx, sxy, sxz,
                 sxy, yy, syz,
                 sxz, syz, zz)
    Q = wp.mat33()
    ev = wp.vec3()
    wp.eig3(T, Q, ev)
    a = ev[0]
    b = ev[1]
    c = ev[2]
    hi = wp.max(a, wp.max(b, c))
    lo = wp.min(a, wp.min(b, c))
    if wp.abs(hi) > wp.abs(lo):
        out_worst[tid] = hi
    else:
        out_worst[tid] = lo
    if with_p != 0:
        out_p[tid, 0] = hi
        out_p[tid, 1] = a + b + c - hi - lo
        out_p[tid, 2] = lo

def compute_invariants(raw_tensors, is_strain=False, with_p=False, nu=0.3):
    """Von Mises, Worst Principal (und mit with_p die Hauptwerte) je Zeile – ein GPU-Durchgang statt mehrerer
    (bis v4.2.29 compute_von_mises auf der CPU plus compute_principals / compute_principal_values mit je eigenem
    Hin- und Rückweg). Ergebnis: (von_mises wie compute_von_mises, worst wie compute_principals (float64),
    Hauptwerte (N, 3) float64 oder None). Dehnungen: Hauptwerte und Worst mit technischer Gleitung (Faktor 0.5);
    Einheiten wie bei den Einzelfunktionen (Prozent wird vom Aufrufer angewandt)."""
    N = raw_tensors.shape[0]
    if N == 0:
        vm0 = compute_von_mises(np.asarray(raw_tensors, dtype=np.float32), is_strain=is_strain, nu=nu)
        return vm0, np.zeros(0, dtype=np.float64), (np.zeros((0, 3), dtype=np.float64) if with_p else None)
    t_gpu = wp.array(np.ascontiguousarray(raw_tensors, dtype=np.float32), dtype=wp.float32)
    o_vm = wp.zeros(N, dtype=wp.float32)
    o_w = wp.zeros(N, dtype=wp.float32)
    o_p = wp.zeros((N, 3) if with_p else (1, 3), dtype=wp.float32)
    wp.launch(tensor_invariants_kernel, dim=N,
              inputs=[t_gpu, wp.float32(0.5 if is_strain else 1.0), wp.float32(1.5 if is_strain else 6.0),
                      1 if with_p else 0, o_vm, o_w, o_p])
    root = o_vm.numpy()
    if is_strain:                                   # Faktor/Datentyp wie compute_von_mises (nu skalar oder je Zeile)
        vm = (1.0 / (1.0 + nu)) * root * 100.0
    else:
        vm = root
    return vm, o_w.numpy().astype(np.float64), (o_p.numpy().astype(np.float64) if with_p else None)

def compute_gdh(principal_stresses, nu):
    """
    Vergleichsspannung nach der Hypothese der größten Dehnung: sigma_v = E*eps_i = s_i - nu (s_j + s_k),
    betragsmäßig größter Wert mit Vorzeichen. Aus Spannungen, damit die Schraubenvorspannung enthalten ist.
    """
    p = np.asarray(principal_stresses, dtype=np.float64)
    nu = np.asarray(nu, dtype=np.float64)
    if nu.ndim == 1:                                   # Werkstoff je Knoten (Baugruppe)
        nu = nu[:, None]
    g = p - nu * (p.sum(axis=1, keepdims=True) - p)
    return np.where(np.abs(g[:, 0]) >= np.abs(g[:, 2]), g[:, 0], g[:, 2])

def compute_von_mises(raw_tensors, is_strain=False, nu=0.3):
    xx = raw_tensors[:, 0]
    yy = raw_tensors[:, 1]
    zz = raw_tensors[:, 2]
    xy = raw_tensors[:, 3]
    yz = raw_tensors[:, 4]
    xz = raw_tensors[:, 5]
    
    if is_strain:
        term1 = (xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2
        # Gamma (Engineering strain) in Tensor-Scherdehnung umrechnen
        term2 = 1.5 * (xy**2 + yz**2 + xz**2)
        return (1.0 / (1.0 + nu)) * np.sqrt(0.5 * (term1 + term2)) * 100.0 # in %
    else:
        term1 = (xx - yy)**2 + (yy - zz)**2 + (zz - xx)**2
        term2 = 6.0 * (xy**2 + yz**2 + xz**2)
        return np.sqrt(0.5 * (term1 + term2))

def get_material_C_matrix(E, nu):
    c1 = E / ((1 + nu) * (1 - 2 * nu))
    C = c1 * np.array([
        [1-nu, nu,   nu,   0,          0,          0],
        [nu,   1-nu, nu,   0,          0,          0],
        [nu,   nu,   1-nu, 0,          0,          0],
        [0,    0,    0,    (1-2*nu)/2, 0,          0],
        [0,    0,    0,    0,          (1-2*nu)/2, 0],
        [0,    0,    0,    0,          0,          (1-2*nu)/2]
    ], dtype=np.float64)
    return C

def get_hexahedron_B_center(L):
    """
    Berechnet die Verzerrungs-Verschiebungs-Matrix B exakt im Zentrum des Voxels (xi=eta=zeta=0).
    """
    return _B_matrix(0.0, 0.0, 0.0, _spacing(L))

vec24d = wp.types.vector(length=24, dtype=wp.float64)

@wp.kernel
def project_nodes_kernel(v: wp.array(dtype=wp.float64), proj: wp.array(dtype=wp.mat33d)):
    """v_i = P_i v_i je Knoten (P = I frei, 0 fest, I - n n^T gleitend)."""
    tid = wp.tid()
    r = proj[tid] * wp.vec3d(v[tid * 3 + 0], v[tid * 3 + 1], v[tid * 3 + 2])
    v[tid * 3 + 0] = r[0]
    v[tid * 3 + 1] = r[1]
    v[tid * 3 + 2] = r[2]

@wp.kernel
def project_active_kernel(v: wp.array(dtype=wp.float64), idx: wp.array(dtype=wp.int32),
                          proj: wp.array(dtype=wp.mat33d)):
    """v_n = P_n v_n nur an den Knoten idx (P != I); alle übrigen Knoten bleiben unverändert."""
    tid = wp.tid()
    n = idx[tid]
    r = proj[tid] * wp.vec3d(v[n * 3 + 0], v[n * 3 + 1], v[n * 3 + 2])
    v[n * 3 + 0] = r[0]
    v[n * 3 + 1] = r[1]
    v[n * 3 + 2] = r[2]

@wp.kernel
def sparse_add_kernel(v: wp.array(dtype=wp.float64), idx: wp.array(dtype=wp.int32), val: wp.array(dtype=wp.float64),
                      faktor: wp.float64):
    """v[idx] += faktor · val (dünn besetzter Lastvektor, Kräftebilanz SP1)."""
    tid = wp.tid()
    n = idx[tid]
    v[n] = v[n] + faktor * val[tid]

@wp.kernel
def f64_to_f32_kernel(a: wp.array(dtype=wp.float64), b: wp.array(dtype=wp.float32)):
    tid = wp.tid()
    b[tid] = wp.float32(a[tid])

@wp.kernel
def f32_to_f64_kernel(a: wp.array(dtype=wp.float32), b: wp.array(dtype=wp.float64)):
    tid = wp.tid()
    b[tid] = wp.float64(a[tid])

@wp.kernel
def jacobi_proj_kernel(r: wp.array(dtype=wp.float64), diag: wp.array(dtype=wp.float64),
                       proj: wp.array(dtype=wp.mat33d), z: wp.array(dtype=wp.float64)):
    """Fallback-Vorkonditionierer: z = P D^-1 r."""
    tid = wp.tid()
    v = wp.vec3d()
    for d in range(3):
        m = diag[tid * 3 + d]
        if m > wp.float64(1e-30):
            v[d] = r[tid * 3 + d] / m
    v = proj[tid] * v
    z[tid * 3 + 0] = v[0]
    z[tid * 3 + 1] = v[1]
    z[tid * 3 + 2] = v[2]

@wp.kernel
def vec_add_kernel(
    a: wp.array(dtype=wp.float64),
    alpha: wp.float64,
    b: wp.array(dtype=wp.float64),
    out: wp.array(dtype=wp.float64)
):
    tid = wp.tid()
    out[tid] = a[tid] + alpha * b[tid]

@wp.kernel
def vec_axpy_dev_kernel(
    a: wp.array(dtype=wp.float64),
    alpha: wp.array(dtype=wp.float64),
    sign: wp.float64,
    b: wp.array(dtype=wp.float64),
    out: wp.array(dtype=wp.float64)
):
    """out = a + sign·alpha[0]·b (Skalar auf der GPU; PCG ohne Rückkopplung zur CPU)."""
    tid = wp.tid()
    out[tid] = a[tid] + (sign * alpha[0]) * b[tid]


@wp.kernel
def pcg_alpha_kernel(rsold: wp.array(dtype=wp.float64), pq: wp.array(dtype=wp.float64),
                     alpha: wp.array(dtype=wp.float64), bad: wp.array(dtype=wp.float64)):
    """α = r·z / p·q; bei p·q <= 0 oder NaN/inf: α = 0 und Merker (Zusammenbruch)."""
    v = pq[0]
    if v > wp.float64(0.0) and wp.isfinite(v):
        alpha[0] = rsold[0] / v
    else:
        alpha[0] = wp.float64(0.0)
        bad[0] = wp.float64(1.0)


@wp.kernel
def pcg_beta_kernel(rznew: wp.array(dtype=wp.float64), rsold: wp.array(dtype=wp.float64),
                    beta: wp.array(dtype=wp.float64)):
    """β = (r·z)_neu / (r·z)_alt; danach gilt (r·z)_neu als alt."""
    beta[0] = rznew[0] / rsold[0]
    rsold[0] = rznew[0]


# Lager (fest / gleitend) auf Flächen, die NICHT auf Knotenebenen des Gitters liegen (gekrümmt, schräg, versetzt) –
# HYBRID-LAGER (ab v3.6.1, dokumentation/11, 33): Knoten AUSSERHALB des Materials werden exakt gesperrt (Projektoren,
# kostet nichts), dazu je Randzelle EIN schwacher Federpunkt an der echten Fläche (flächengewichteter Schwerpunkt
# der Flächenstücke in der Zelle), über die Ansatzfunktionen: Energie ½ k (Σ N_i u_i · d)², k = SUPPORT_ALPHA·E·A/h.
# Vorher wurden alle Knoten bis 0,6 Voxel gesperrt (Lager bis 0,6 Voxel im Material: Einspannung streute 10–26 %).
# Gemessen: T09 Einspannung σθ/σr max 12,8/15,4 -> 5,2/6,6 %, H4 +12,6 -> −9,0 %; Messhalterung 47 PCG-Iterationen wie
# vorher, Gesamtzeit 14 -> 19 s. Reine Federn (ohne Sperrung, steif) brauchten bei Messhalterung 205–2025 Iterationen.
# Liegen ≥ 90 % der Lagerknoten auf der Fläche (gitterparallele Ebene), bleibt die exakte Sperrung allein.
SUPPORT_ALPHA = 3.0
# Spannung aus den Lagerreaktionen (v4.1.x, Doku 44 § 7): Knoten näher als RAND_AUS Kernbreiten am Rand der Lagerfläche
# behalten die Patch-Rückgewinnung
RAND_AUS = 2.0
# Topologieoptimierung (SIMP, src/physics/topopt.py): Dichte je Voxel in Stufen 0, 1/(n-1) … 1; Steifigkeit
# E = E_MIN·E0 + ρ^p·(1 − E_MIN)·E0. Jede Stufe ist eine eigene Werkstoffklasse (Ke, C), so laufen PCG, Multigrid und
# Spannungen unverändert über den Werkstoff-Index je Element.
TOPO_LEVELS = 101
TOPO_PENALTY = 3.0
TOPO_EMIN = 1e-9
LOAD_SPREAD_VOXELS = 2.5   # Punkt-/Kantenlast: über diesen Radius (Voxel) auf der Fläche verteilt (Roadmap I4.1)
MG_KEEP_CELLS = 6_000_000       # Multigrid-Hierarchie für die nächste Rechnung behalten bis zu dieser Voxelzahl (GPU-Speicher)
STAB_KAPPA = 1e-10              # SK1: Moden-Federn je Knoten κ = STAB_KAPPA·E·h, nur in den freien Starrkörperbewegungen
KOPPEL_STAB_WEG = 1.0           # KR4: Hilfsfeder einer freien Kopplungsrichtung, nur über Kontakt gehalten: Last verschiebt um 1 Voxel
FREMD_TIEFE = 1.5               # KR4: tiefer (Voxel) im Gegenbauteil = Kontaktfläche fehlt dort (Abbruch mit Teilergebnis)
# KR4b: ein fehlende Kontaktfläche zeigt sich an einer FLÄCHE eindringender Randknoten (test_kr2 D2 43, test_kr4 F 1 924), ein
# einzelner Knoten ist Voxeltreppe: Spindel_kurz (Drehung 7,2°) 1 Randknoten 1,5 Voxel tief, der am Anfang 0,29 mm AUSSERHALB
# der Spindel-CAD-Fläche lag (Randzelle) – echte Eindringung 0,02 mm. Darum mindestens FREMD_MIN_PUNKTE Knoten, oder ein Knoten
# tiefer als FREMD_TIEFE_EINZEL Voxel im voll gefüllten Inneren (Füllanteil ≥ FREMD_VOLL, Randzellen des Gegenbauteils zählen nicht)
FREMD_MIN_PUNKTE = 4
# Entscheid (KR4b): abgebrochen wird nur bei einer großen Stelle (ab FREMD_ABBRUCH_PUNKTE Randknoten: Schnapphaken
# mit höherer Rastnase 43, Klotz durch die Wand 1 924); darunter rechnet Rapid weiter und meldet die Stelle am Ergebnis
FREMD_ABBRUCH_PUNKTE = 20
FREMD_TIEFE_EINZEL = 3.0
FREMD_VOLL = 0.999
KOPPEL_STAB_HALB = 12          # KR4: höchstens so oft halbieren (Weg 2^12 Voxel), dann „hält nichts“ wie ohne Kontakt
MAPPER_KEEP_CELLS = 6_000_000   # Feld-Mapper für die nächste Rechnung (Lastfall) behalten bis zu dieser Voxelzahl (GPU-Speicher)
LASTSCHRITT_KEEP_CELLS = 1_000_000  # Zustand der Lastschritte für den nächsten Lastfall behalten (CPU-Speicher: u, Kräfte je Schritt)

# Patch-Rückgewinnung der Randschicht (boundary_spr_kernel), Werte an K2 (Statistik über 3000 Oberflächenpunkte),
# T02, T03, C1, C2 und K1 abgestimmt (dokumentation/28_genauigkeit_ausbau.md):
SPR_RADIUS = 2            # Zellen je Richtung um den Knoten (2 -> 4x4x4 Zellen)
SPR_CUT_WEIGHT = 0.1      # Gewicht der Punkte aus geschnittenen Zellen (Dehnungen dort gitterabhängig verrauscht)
SPR_QUAD_RIDGE = 1.0      # Dämpfung der quadratischen Terme (relativ zu M00): stabile, fast lineare Extrapolation
_GP27 = [(gi, gj, gk) for gi in GP3 for gj in GP3 for gk in GP3]


def get_gauss27_data(L):
    """3x3x3-Gauss: B-Matrizen (27,6,24), Formfunktionen (27,8), Gewichte (27) – Reihenfolge wie in den Cut-Cells."""
    nodes = np.array([
        [-1, -1, -1], [ 1, -1, -1], [ 1,  1, -1], [-1,  1, -1],
        [-1, -1,  1], [ 1, -1,  1], [ 1,  1,  1], [-1,  1,  1]
    ], dtype=np.float64)
    h = _spacing(L)
    B = np.zeros((27, 6, 24)); N = np.zeros((27, 8)); W = np.zeros(27)
    g = 0
    for i in range(3):
        for j in range(3):
            for k in range(3):
                xi, eta, zeta = GP3[i], GP3[j], GP3[k]
                W[g] = GW3[i] * GW3[j] * GW3[k]
                B[g] = _B_matrix(xi, eta, zeta, h)
                for n in range(8):
                    a, b, c = nodes[n]
                    N[g, n] = 0.125 * (1 + a * xi) * (1 + b * eta) * (1 + c * zeta)
                g += 1
    return B, N, W

vec24f = wp.types.vector(length=24, dtype=wp.float32)
vec9f = wp.types.vector(length=9, dtype=wp.float32)
vec48f = wp.types.vector(length=48, dtype=wp.float32)
vec8f = wp.types.vector(length=8, dtype=wp.float32)
vec6f = wp.types.vector(length=6, dtype=wp.float32)


@wp.func
def _modes_alpha(e: int, ue: vec24f, custom_idx: wp.array(dtype=wp.int32), elem_mat: wp.array(dtype=wp.int32),
                 n_mat: int, R_all: wp.array(dtype=wp.float32, ndim=3)) -> vec9f:
    """Zusatzmoden alpha = R u_e (R je Werkstoff für volle Zellen, je Muster für Cut-Cells)."""
    ci = custom_idx[e]
    r = elem_mat[e]
    if ci >= 0:
        r = n_mat + ci
    al = vec9f()
    for m in range(9):
        v = wp.float32(0.0)
        for j in range(24):
            v += R_all[r, m, j] * ue[j]
        al[m] = v
    return al


@wp.func
def _modes_strain(e: int, g: int, al: vec9f, k: int, custom_idx: wp.array(dtype=wp.int32), n_mat: int,
                  G_gp: wp.array(dtype=wp.float32, ndim=3), Gbar_all: wp.array(dtype=wp.float32, ndim=3)) -> wp.float32:
    """Dehnungsanteil k der Zusatzmoden am Integrationspunkt g: (G_g - Gbar) alpha (Gbar = 0 für volle Zellen)."""
    ci = custom_idx[e]
    v = wp.float32(0.0)
    for m in range(9):
        gk = G_gp[g, k, m]
        if ci >= 0:
            gk = gk - Gbar_all[n_mat + ci, k, m]
        v += gk * al[m]
    return v


@wp.kernel
def l2_recovery_kernel(
    elements: wp.array(dtype=int, ndim=2),
    x: wp.array(dtype=wp.float64),                   # float64; je Element relativ zu Knoten 0
    gp_mask: wp.array(dtype=wp.int32),
    B_gp: wp.array(dtype=wp.float32, ndim=3),
    N_gp: wp.array(dtype=wp.float32, ndim=2),
    W_gp: wp.array(dtype=wp.float32),
    n_gp: int,
    custom_idx: wp.array(dtype=wp.int32),
    elem_mat: wp.array(dtype=wp.int32),
    n_mat: int,
    R_all: wp.array(dtype=wp.float32, ndim=3),
    G_gp: wp.array(dtype=wp.float32, ndim=3),
    Gbar_all: wp.array(dtype=wp.float32, ndim=3),
    use_modes: int,
    strain_sum: wp.array(dtype=wp.float32, ndim=2),
    weight_sum: wp.array(dtype=wp.float32),
):
    """
    Knotendehnungen per (lumped) L2-Projektion aus den Integrationspunkten IM Material:
        eps_i = sum_e sum_g N_i(g) w_g eps(g) / sum_e sum_g N_i(g) w_g     (nur g innerhalb des CAD)
    Ersetzt die Extrapolation zu den Voxelecken: Knoten an Treppenstufen außerhalb des Bauteils
    bekamen dort Werte aus fast leeren Randvoxeln -> künstliche Kerbspitzen.
    """
    tid = wp.tid()
    mask = gp_mask[tid]
    if mask == 0:
        return
    ue = vec24f()
    b0 = elements[tid, 0] * 3
    for n in range(8):
        base = elements[tid, n] * 3
        ue[n * 3 + 0] = wp.float32(x[base + 0] - x[b0 + 0])
        ue[n * 3 + 1] = wp.float32(x[base + 1] - x[b0 + 1])
        ue[n * 3 + 2] = wp.float32(x[base + 2] - x[b0 + 2])
    acc = vec48f()
    wacc = vec8f()
    al = vec9f()
    if use_modes == 1:
        al = _modes_alpha(tid, ue, custom_idx, elem_mat, n_mat, R_all)
    for g in range(n_gp):
        if (mask >> g) & 1 == 1:
            w = W_gp[g]
            eps = vec6f()
            for i in range(6):
                v = wp.float32(0.0)
                for j in range(24):
                    v += B_gp[g, i, j] * ue[j]
                if use_modes == 1:
                    v += _modes_strain(tid, g, al, i, custom_idx, n_mat, G_gp, Gbar_all)
                eps[i] = v
            for n in range(8):
                wn = N_gp[g, n] * w
                wacc[n] += wn
                for i in range(6):
                    acc[n * 6 + i] += wn * eps[i]
    for n in range(8):
        node = elements[tid, n]
        wp.atomic_add(weight_sum, node, wacc[n])
        for i in range(6):
            wp.atomic_add(strain_sum, node, i, acc[n * 6 + i])

vec10f = wp.types.vector(length=10, dtype=wp.float32)
mat10f = wp.types.matrix(shape=(10, 10), dtype=wp.float32)
mat10x6f = wp.types.matrix(shape=(10, 6), dtype=wp.float32)

@wp.func
def _ijk_key(i: int, j: int, k: int) -> wp.int64:
    off = wp.int64(1048576)
    return ((wp.int64(i) + off) << wp.int64(42)) | ((wp.int64(j) + off) << wp.int64(21)) | (wp.int64(k) + off)

@wp.func
def _find_key(keys: wp.array(dtype=wp.int64), key: wp.int64) -> int:
    lo = int(0)
    hi = keys.shape[0]
    while lo < hi:
        mid = (lo + hi) // 2
        if keys[mid] < key:
            lo = mid + 1
        else:
            hi = mid
    if lo < keys.shape[0]:
        if keys[lo] == key:
            return lo
    return -1

@wp.kernel
def closest_surface_point_kernel(mesh: wp.uint64, points: wp.array(dtype=wp.vec3), max_dist: float,
                                 out_p: wp.array(dtype=wp.vec3), out_n: wp.array(dtype=wp.vec3),
                                 out_f: wp.array(dtype=wp.int32), found: wp.array(dtype=wp.int32)):
    """Nächster Punkt auf der CAD-Oberfläche und Normale des getroffenen Dreiecks (Orientierung wird später geprüft).
    Geglättete Knotennormalen wurden getestet (v3.3.0): kein Gewinn, an der Kante Druckfläche/Symmetrieebene (T03)
    sogar falsch – deshalb Facettennormale."""
    tid = wp.tid()
    q = wp.mesh_query_point_no_sign(mesh, points[tid], max_dist)
    if q.result:
        out_p[tid] = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        out_f[tid] = q.face
        m = wp.mesh_get(mesh)
        i0 = m.indices[q.face * 3 + 0]
        i1 = m.indices[q.face * 3 + 1]
        i2 = m.indices[q.face * 3 + 2]
        nrm = wp.cross(m.points[i1] - m.points[i0], m.points[i2] - m.points[i0])
        ln = wp.length(nrm)
        if ln > 0.0:
            out_n[tid] = nrm / ln
            found[tid] = 1


@wp.func
def _spr_basis(x: float, y: float, z: float) -> vec10f:
    return vec10f(1.0, x, y, z, x * x, y * y, z * z, x * y, y * z, x * z)


@wp.kernel
def boundary_spr_kernel(
    bnodes: wp.array(dtype=wp.int32),                # Knoten der Randschicht (an Cut-Cells)
    node_ijk: wp.array(dtype=wp.vec3i),              # Gitterindex je Knoten (je Bauteil verschoben)
    cell_keys: wp.array(dtype=wp.int64),             # sortierte Gitterschlüssel aller Zellen
    cell_ids: wp.array(dtype=wp.int32),              # zugehörige Zellnummern
    elements: wp.array(dtype=int, ndim=2),
    x: wp.array(dtype=wp.float64),                   # float64; je Element relativ zu Knoten 0
    gp_mask: wp.array(dtype=wp.int32),
    B_gp: wp.array(dtype=wp.float32, ndim=3),
    gp_pos: wp.array(dtype=wp.vec3),                 # Lage der 27 Integrationspunkte in der Zelle (0..1 je Richtung)
    W_gp: wp.array(dtype=wp.float32),
    radius: int,
    cutw: float,
    qridge: float,
    custom_idx: wp.array(dtype=wp.int32),
    elem_mat: wp.array(dtype=wp.int32),
    n_mat: int,
    R_all: wp.array(dtype=wp.float32, ndim=3),
    G_gp: wp.array(dtype=wp.float32, ndim=3),
    Gbar_all: wp.array(dtype=wp.float32, ndim=3),
    use_modes: int,
    surf_rel: wp.array(dtype=wp.vec3),               # nächster Oberflächenpunkt relativ zum Knoten (in Voxeln)
    surf_n: wp.array(dtype=wp.vec3),                 # Außennormale dort
    surf_mode: wp.array(dtype=wp.int32),             # 0 = keine Randbedingung bekannt, 1 = Spannungsvektor vorgegeben
    surf_p: wp.array(dtype=wp.float32),              # Normalspannung an der Oberfläche (frei: 0, Druck: -p)
    C: wp.array(dtype=wp.float32, ndim=3),           # je Werkstoff
    node_mat: wp.array(dtype=wp.int32),
    nodal_strains: wp.array(dtype=wp.float32, ndim=2),
    nodal_stresses: wp.array(dtype=wp.float32, ndim=2),
):
    """
    Spannungen der Randschicht per Patch-Rückgewinnung (SPR): quadratische Ausgleichsfunktion je Dehnungskomponente
    direkt durch die Integrationspunkte IM Material der Zellen im Umkreis (radius Zellen je Richtung) und Auswertung
    am Knoten. Die Integrationspunkte reichen bis auf 0,11 Voxel an die Oberfläche heran – die Extrapolation ist
    kurz (vorher: aus inneren Knoten über 2 Voxel, unter ebenen Flächen nur 2 Stützebenen -> Oberflächenspannung in
    Biegung systematisch 1–4 % zu niedrig).

    Danach Randbedingung an der Oberfläche (surf_mode = 1): am nächsten Oberflächenpunkt muss gelten
    sigma_nn = surf_p, sigma_nt = 0 (freie Fläche: 0, Druckfläche: -p). Die tangentialen Dehnungen (gut bestimmt)
    bleiben, Normaldehnung und Schub zur Normalen werden aus dem Werkstoffgesetz so gesetzt, dass die Bedingung gilt.
    Die Korrektur wird am Oberflächenpunkt bestimmt und als Verschiebung des ganzen Polynoms übernommen.
    """
    tid = wp.tid()
    node = bnodes[tid]
    c0 = node_ijk[node]
    M = mat10f()
    R = mat10x6f()
    cnt = int(0)
    for a in range(-radius, radius):
        for b in range(-radius, radius):
            for c in range(-radius, radius):
                idx = _find_key(cell_keys, _ijk_key(c0[0] + a, c0[1] + b, c0[2] + c))
                if idx < 0:
                    continue
                e = cell_ids[idx]
                mask = gp_mask[e]
                if mask == 0:
                    continue
                ue = vec24f()
                b0 = elements[e, 0] * 3
                for n in range(8):
                    base = elements[e, n] * 3
                    ue[n * 3 + 0] = wp.float32(x[base + 0] - x[b0 + 0])
                    ue[n * 3 + 1] = wp.float32(x[base + 1] - x[b0 + 1])
                    ue[n * 3 + 2] = wp.float32(x[base + 2] - x[b0 + 2])
                al = vec9f()
                if use_modes == 1:
                    al = _modes_alpha(e, ue, custom_idx, elem_mat, n_mat, R_all)
                for g in range(27):
                    if (mask >> g) & 1 == 1:
                        gp = gp_pos[g]
                        phi = _spr_basis(wp.float32(a) + gp[0], wp.float32(b) + gp[1], wp.float32(c) + gp[2])
                        w = W_gp[g]
                        if mask != 134217727:          # geschnittene Zelle (nicht alle 27 Punkte im Material)
                            w = w * cutw
                        for p in range(10):
                            for q in range(10):
                                M[p, q] = M[p, q] + w * phi[p] * phi[q]
                        for k in range(6):
                            v = wp.float32(0.0)
                            for j in range(24):
                                v += B_gp[g, k, j] * ue[j]
                            if use_modes == 1:
                                v += _modes_strain(e, g, al, k, custom_idx, n_mat, G_gp, Gbar_all)
                            for p in range(10):
                                R[p, k] = R[p, k] + w * phi[p] * v
                        cnt += 1
    if cnt < 10:
        return      # zu wenig Stützpunkte (z. B. einzelne Ecke): L2-Wert behalten
    # Cholesky mit schwacher Regularisierung (Richtungen ohne Ausdehnung der Stützpunkte -> Koeffizient gegen 0)
    nb = int(10)
    L = mat10f()
    for i in range(nb):
        for j in range(i + 1):
            sm = M[i, j]
            if i == j and i >= 4:
                sm = sm + qridge * M[0, 0]
            elif i == j and i >= 1:
                sm = sm + wp.float32(1.0e-5) * M[0, 0]
            for k in range(j):
                sm = sm - L[i, k] * L[j, k]
            if i == j:
                floor = wp.float32(1.0e-6) * M[0, 0]
                if sm < floor:
                    sm = floor
                L[i, i] = wp.sqrt(sm)
            else:
                L[i, j] = sm / L[j, j]
    sr = surf_rel[tid]
    phs = _spr_basis(sr[0], sr[1], sr[2])
    eps_n = vec6f()
    eps_s = vec6f()
    for k in range(6):
        yv = vec10f()
        for i in range(nb):           # L y = R
            sm = R[i, k]
            for j in range(i):
                sm = sm - L[i, j] * yv[j]
            yv[i] = sm / L[i, i]
        xv = vec10f()
        for ii in range(nb):          # L^T x = y  (rückwärts)
            i = nb - 1 - ii
            sm = yv[i]
            for j in range(i + 1, nb):
                sm = sm - L[j, i] * xv[j]
            xv[i] = sm / L[i, i]
        eps_n[k] = xv[0]              # Wert am Knoten (Ursprung)
        v = wp.float32(0.0)
        for p in range(10):
            v += xv[p] * phs[p]
        eps_s[k] = v                  # Wert am Oberflächenpunkt
    mt = node_mat[node]
    if surf_mode[tid] == 1:
        lam = C[mt, 0, 1]
        mu = C[mt, 3, 3]
        nv = surf_n[tid]
        # Tangentenbasis
        t1 = wp.vec3(1.0, 0.0, 0.0)
        if wp.abs(nv[0]) > 0.9:
            t1 = wp.vec3(0.0, 1.0, 0.0)
        t1 = wp.normalize(t1 - wp.dot(t1, nv) * nv)
        t2 = wp.cross(nv, t1)
        Q = wp.mat33(t1[0], t1[1], t1[2], t2[0], t2[1], t2[2], nv[0], nv[1], nv[2])   # Zeilen = lokale Achsen
        Es = wp.mat33(eps_s[0], 0.5 * eps_s[3], 0.5 * eps_s[5],
                      0.5 * eps_s[3], eps_s[1], 0.5 * eps_s[4],
                      0.5 * eps_s[5], 0.5 * eps_s[4], eps_s[2])
        El = Q @ Es @ wp.transpose(Q)
        e11 = El[0, 0]
        e22 = El[1, 1]
        enn = (surf_p[tid] - lam * (e11 + e22)) / (lam + 2.0 * mu)
        Ec = wp.mat33(e11, El[0, 1], 0.0,
                      El[1, 0], e22, 0.0,
                      0.0, 0.0, enn)
        D = wp.transpose(Q) @ (Ec - El) @ Q          # Korrektur in globalen Koordinaten
        eps_n[0] = eps_n[0] + D[0, 0]
        eps_n[1] = eps_n[1] + D[1, 1]
        eps_n[2] = eps_n[2] + D[2, 2]
        eps_n[3] = eps_n[3] + 2.0 * D[0, 1]
        eps_n[4] = eps_n[4] + 2.0 * D[1, 2]
        eps_n[5] = eps_n[5] + 2.0 * D[0, 2]
    for i in range(6):
        nodal_strains[node, i] = eps_n[i]
    for i in range(6):
        v = wp.float32(0.0)
        for j in range(6):
            v += C[mt, i, j] * eps_n[j]
        nodal_stresses[node, i] = v

@wp.kernel
def stress_error_kernel(
    elements: wp.array(dtype=int, ndim=2),
    x: wp.array(dtype=wp.float64),                   # float64; je Element relativ zu Knoten 0
    gp_mask: wp.array(dtype=wp.int32),
    B_gp: wp.array(dtype=wp.float32, ndim=3),
    N_gp: wp.array(dtype=wp.float32, ndim=2),
    W_gp: wp.array(dtype=wp.float32),
    custom_idx: wp.array(dtype=wp.int32),
    elem_mat: wp.array(dtype=wp.int32),
    n_mat: int,
    R_all: wp.array(dtype=wp.float32, ndim=3),
    G_gp: wp.array(dtype=wp.float32, ndim=3),
    Gbar_all: wp.array(dtype=wp.float32, ndim=3),
    use_modes: int,
    C: wp.array(dtype=wp.float32, ndim=3),
    nodal_stresses: wp.array(dtype=wp.float32, ndim=2),
    cutw: float,
    err_sum: wp.array(dtype=wp.float32),
    w_sum: wp.array(dtype=wp.float32),
):
    """
    Fehlerschätzer nach Zienkiewicz-Zhu: an jedem Integrationspunkt im Material die Differenz zwischen der
    geglätteten Spannung (Knotenwerte, mit den Ansatzfunktionen interpoliert) und der rohen Spannung des Elements
    (C (B u + G~ alpha)); Von-Mises-Betrag der Differenz, quadratisch und flächengewichtet auf die Knoten verteilt.
    """
    tid = wp.tid()
    mask = gp_mask[tid]
    if mask == 0:
        return
    ue = vec24f()
    b0 = elements[tid, 0] * 3
    for n in range(8):
        base = elements[tid, n] * 3
        ue[n * 3 + 0] = wp.float32(x[base + 0] - x[b0 + 0])
        ue[n * 3 + 1] = wp.float32(x[base + 1] - x[b0 + 1])
        ue[n * 3 + 2] = wp.float32(x[base + 2] - x[b0 + 2])
    al = vec9f()
    if use_modes == 1:
        al = _modes_alpha(tid, ue, custom_idx, elem_mat, n_mat, R_all)
    mt = elem_mat[tid]
    acc = vec8f()
    wacc = vec8f()
    for g in range(27):
        if (mask >> g) & 1 == 1:
            eps = vec6f()
            for i in range(6):
                v = wp.float32(0.0)
                for j in range(24):
                    v += B_gp[g, i, j] * ue[j]
                if use_modes == 1:
                    v += _modes_strain(tid, g, al, i, custom_idx, n_mat, G_gp, Gbar_all)
                eps[i] = v
            d = vec6f()
            for i in range(6):
                sr = wp.float32(0.0)
                for j in range(6):
                    sr += C[mt, i, j] * eps[j]
                ss = wp.float32(0.0)
                for n in range(8):
                    ss += N_gp[g, n] * nodal_stresses[elements[tid, n], i]
                d[i] = ss - sr
            vm2 = 0.5 * ((d[0] - d[1]) * (d[0] - d[1]) + (d[1] - d[2]) * (d[1] - d[2]) + (d[2] - d[0]) * (d[2] - d[0])) \
                + 3.0 * (d[3] * d[3] + d[4] * d[4] + d[5] * d[5])
            w = W_gp[g]
            if mask != 134217727:              # geschnittene Zelle: wie in der Rückgewinnung schwach gewichtet
                w = w * cutw
            for n in range(8):
                wn = N_gp[g, n] * w
                acc[n] += wn * vm2
                wacc[n] += wn
    for n in range(8):
        node = elements[tid, n]
        wp.atomic_add(err_sum, node, acc[n])
        wp.atomic_add(w_sum, node, wacc[n])


@wp.kernel
def l2_normalize_kernel(
    C: wp.array(dtype=wp.float32, ndim=3),
    node_mat: wp.array(dtype=wp.int32),
    strain_sum: wp.array(dtype=wp.float32, ndim=2),
    weight_sum: wp.array(dtype=wp.float32),
    nodal_strains: wp.array(dtype=wp.float32, ndim=2),
    nodal_stresses: wp.array(dtype=wp.float32, ndim=2),
):
    tid = wp.tid()
    wsum = weight_sum[tid]
    if wsum > 0.0:
        inv = 1.0 / wsum
        for i in range(6):
            nodal_strains[tid, i] = strain_sum[tid, i] * inv
        mt = node_mat[tid]
        for i in range(6):
            val = wp.float32(0.0)
            for j in range(6):
                val += C[mt, i, j] * nodal_strains[tid, j]
            nodal_stresses[tid, i] = val

@wp.kernel
def compute_stresses_kernel(
    elements: wp.array(dtype=int, ndim=2),
    x: wp.array(dtype=wp.float64),                   # float64; je Element relativ zu Knoten 0
    B: wp.array(dtype=wp.float32, ndim=2),
    C: wp.array(dtype=wp.float32, ndim=3),
    elem_mat: wp.array(dtype=wp.int32),
    custom_idx: wp.array(dtype=wp.int32),
    n_mat: int,
    R_all: wp.array(dtype=wp.float32, ndim=3),
    Gbar_all: wp.array(dtype=wp.float32, ndim=3),
    use_modes: int,
    strains: wp.array(dtype=wp.float32, ndim=2),
    stresses: wp.array(dtype=wp.float32, ndim=2)
):
    tid = wp.tid() # Ein Thread pro Element
    
    # 1. Lokalen Verschiebungsvektor u (24x1) sammeln
    # Wir machen das implizit bei der Multiplikation, um lokalen Speicher zu sparen.
    
    # 2. Dehnung epsilon = B * u berechnen (6x1)
    r0 = elements[tid, 0] * 3
    for i in range(6):
        val = wp.float32(0.0)
        for j in range(24):
            node_j = elements[tid, j // 3]
            dof_j = node_j * 3 + (j % 3)
            val += B[i, j] * wp.float32(x[dof_j] - x[r0 + (j % 3)])
        strains[tid, i] = val
    # Zusatzmoden: G(0) = 0 in der Zellmitte, in Cut-Cells bleibt -Gbar alpha (Taylor-Korrektur)
    if use_modes == 1:
        ci = custom_idx[tid]
        if ci >= 0:
            ue = vec24f()
            b0 = elements[tid, 0] * 3
            for n in range(8):
                base = elements[tid, n] * 3
                ue[n * 3 + 0] = wp.float32(x[base + 0] - x[b0 + 0])
                ue[n * 3 + 1] = wp.float32(x[base + 1] - x[b0 + 1])
                ue[n * 3 + 2] = wp.float32(x[base + 2] - x[b0 + 2])
            al = _modes_alpha(tid, ue, custom_idx, elem_mat, n_mat, R_all)
            for i in range(6):
                v = wp.float32(0.0)
                for m in range(9):
                    v -= Gbar_all[n_mat + ci, i, m] * al[m]
                strains[tid, i] = strains[tid, i] + v
        
    # 3. Spannung sigma = C * epsilon berechnen (6x1), C des Bauteil-Werkstoffs
    mt = elem_mat[tid]
    for i in range(6):
        val = wp.float32(0.0)
        for j in range(6):
            val += C[mt, i, j] * strains[tid, j]
        stresses[tid, i] = val

# Äußeres PCG-Produkt: Element in float32 mit abgezogener Translation, Summe float64 (gemessen: Doku 44 § 8.4).
# Das mitgeführte Residuum wird alle PCG_REFRESH Iterationen und vor jedem Abbruch exakt neu gebildet.
# Nur ab PCG_MIXED_MIN_CELLS Zellen: darunter ist die GPU nicht bandbreitengebunden (kein Gewinn) und die Ergebnisse
# sollen bis auf Rundung des float64-Weges reproduzierbar bleiben (Test „Dichte 1 überall“, 1e-9).
# Fällt das exakte Residuum um mehr als PCG_STAGNATION über das mitgeführte, oder bestätigt es den Abbruch nicht,
# wechselt der PCG auf float64 (Neustart).
# Entwicklungsschalter FEM_PCG_FP64=1: altes reines float64-Produkt (zum Vergleich).
PCG_MIXED = os.environ.get("FEM_PCG_FP64", "") == ""
PCG_MIXED_MIN_CELLS = int(os.environ.get("FEM_PCG_MIXED_MIN", "2000000"))
PCG_REFRESH = 10
PCG_STAGNATION = 3.0
PCG_MIN_PROGRESS = 0.5      # mindestens Faktor 2 Residuumabnahme je PCG_REFRESH Iterationen, sonst float64
# Kräftebilanz je Bauteil (OP1, Doku 25 § 20): Summe der Restkräfte eines Bauteils höchstens PCG_BILANZ_TOL der größten
# übertragenen Kraft (Lager/Lasten je Bauteil); sonst wird die Toleranz verschärft (höchstens PCG_BILANZ_MAX Prüfungen
# je Lösung, nicht unter PCG_BILANZ_TOL_MIN)
PCG_BILANZ_TOL = 1e-4
PCG_BILANZ_MAX = 4
PCG_BILANZ_TOL_MIN = 1e-13
# Stillstand (GW1, Befund Anwender: Spindel Tr 16x4, Endrunde Kontakt steht ab ≈ 2 000 It. bei 1,2e-7, Ziel 1e-8,
# abgebrochen bei 4 000 It.): sinkt das beste Residuum PCG_STILLSTAND_FENSTER Iterationen lang nicht um den Faktor
# PCG_STILLSTAND_FAKTOR und liegt es unter PCG_STILLSTAND_MAX, entscheidet die Kräftebilanz je Bauteil (bilanz): erfüllt →
# Schritt mit Hinweis abgeschlossen, sonst weiter wie bisher. Nur für Toleranzen unter PCG_STILLSTAND_MAX (Endrunde Kontakt).
# Anwender (Bild: Endrunde flach bei 1,3e-7 über 150 It.): „wenn 20 oder 50 Schritte fast keine Änderung bringen, vorher
# abschließen“ → Fenster 50 It., Verbesserung < 10 % = Stillstand (vorher 500 It. ohne Halbierung; Spindel: 1 261 s)
PCG_STILLSTAND_FENSTER = 50
PCG_STILLSTAND_FAKTOR = 0.9
PCG_STILLSTAND_MAX = 1e-6
# Kontakt-Zwischenrunden (Paket Z6): solange die vorige Runde noch weit von der Konvergenz war, löst der PCG nur auf
# CONTACT_TOL_LOOSE; sonst voll (1e-8), nur eine volle Runde darf die Iteration beenden.
# K4: 196 → 93 PCG-Iterationen, Lösung näher am Fixpunkt der Kontaktiteration als vorher (Doku 25 § 4, Doku 33 „Z6“).
CONTACT_TOL_LOOSE = 1e-5
KONTAKT_PCG_TOL = 1e-8      # relative PCG-Toleranz der vollen Kontaktrunden
# GW2 (verworfen, Doku 33 GW2 Teil 16): 1e-7 sparte bei der Spindel μ 170 → 142 s, machte aber test_kontakt_zwischenspeicher
# k4/k5 rot (Residuum > 1e-8) und die Kraftspitze des Schnapphakens (test_kt3 E5) 10,34 → 14,19 N; 1e-6 noch gröber
CONTACT_LOOSE_FAR = 10.0    # „weit“: Kontakt-Knotenkräfte oder Gleichgewicht über 10·tol_f und Status gewechselt
CONTACT_LOOSE_MAX = 12      # höchstens so viele lockere Runden je Teilschritt, nach der ersten vollen Runde keine mehr (OP1)
# SP1 (M1): volle Runde ohne Statuswechsel und Eindringung, Kontakt-Knotenkräfte relativ weniger als so viel geändert →
# Fixpunkt der Kontaktiteration (weitere Runden rechnen dasselbe), konvergiert
CONTACT_STATIONAER = 1e-10


# Teilschritt-Halbierung (RK1, Doku 25 § 19.11): ein Teilschritt mit NaN oder Pendeln (TEIL_SPRUNG_MAX Sprünge der
# Gegenpunkte, gemessen P18 mit Lastschritten: 3–10 Sprünge je gescheitertem Teilschritt, 1 je echtem Abschnappen) wird
# zurückgesetzt und halbiert, höchstens TEIL_HALBIERUNG_MAX-mal ineinander (1/64 des Anfangsteilschritts).
TEIL_SPRUNG_MAX = 3
TEIL_HALBIERUNG_MAX = 6
# Frühabbruch der Kontaktrunden (KR2, Befund N4c, Doku 25 § 4): nach STILL_RUNDEN Runden eines Teilschritts ändern sich die
# Kontakt-Knotenkräfte bzw. das Gleichgewichtsmaß in allen letzten STILL_FENSTER vollen Runden noch um mehr als STILL_GRENZE
# (10 %) und hat sich das Beste dieser Runden gegenüber den Runden davor nicht wenigstens um STILL_BESSER verkleinert → kein
# Fortschritt, der Teilschritt gilt als gescheitert (Halbieren, sonst Teilergebnis mit Meldung). Gemessen P18 mit erhöhter
# Rastnase (Nutzerprotokoll 07.11.): Runde 117 … 150 unverändert 0,34 / 0,17, 0 Statuswechsel; ein langsamer, aber guter
# Verlauf fiel dagegen 0,61 → 0,29 → 0,087 → 0,016 und konvergierte in Runde 21 (Doku 33 „KR2“).
STILL_RUNDEN = 20
STILL_FENSTER = 10
STILL_GRENZE = 0.1
STILL_BESSER = 0.5
# Die STILL_RUNDEN zählen ab dem letzten Neusuchen der Gegenpunkte (Sprung beim großen Gleiten = Neustart der Iteration;
# P18 mit höherer Rastnase: 6 Sprünge bis Runde 15, danach 0,39 → … konvergiert erst nach Runde 20); unabhängig davon
# höchstens STILL_HART Runden mit mehr als STILL_GRENZE Änderung
STILL_HART = 60
# höchstens so viele gescheiterte Teilschritte je Lastschritt (Halbierung, Wiederanlauf, erneut gescheitert …) – sonst
# Teilergebnis (gemessen P18 0,5-mm-Stufe: 22 gescheiterte Versuche in 6 min ohne Fortschritt)
TEIL_FEHL_MAX = 12
# … und höchstens so viele in den beiden kleinsten Teilschrittgrößen (Halbierung ≥ TEIL_HALBIERUNG_MAX − 1). Beide Zähler
# beginnen neu, sobald der Teilschritt wieder seine volle Größe hat (Stelle überwunden). Gemessen P18 mit höherer Rastnase:
# gelöste Stellen ≤ 1 Fehlschlag dort, festgefahren (neue Flächen nicht im Kontakt) Pendeln 1/2575 ↔ 1/1304 ohne Ende
TEIL_TIEF_MAX = 4
# RK2: ein unkonvergiert übernommener Teilschritt darf die Kontakt-Normalkraft höchstens um diesen Faktor über die größte
# der bisher übernommenen Teilschritte heben – sonst läuft der Kontakt auseinander (test_kr2 D5: 7 N → 1,8·10¹⁶ N) und die
# Rechnung endet mit dem Teilergebnis davor statt mit einem unsinnigen Ergebnis
KRAFT_SPRUNG_FAKTOR = 1000.0


class NumerikFehler(RuntimeError):
    """Ungültige Zahlen (NaN/unendlich) im Gleichungslöser oder in den Kontaktgrößen (RK1): die laufende
    Lösung ist unbrauchbar. Die Teilschrittschleife setzt auf den letzten gültigen Zustand zurück und halbiert den
    Teilschritt; ohne Ausweg bricht die Rechnung mit klarer Meldung ab (nie weiter mit NaN rechnen)."""


class KontaktStillstand(NumerikFehler):
    """Kontaktrunden ohne Fortschritt (KR2, N4c): wie NumerikFehler behandelt (Zurücksetzen, Halbieren); ort = Lage des
    auffälligsten Kopplungspunkts (Referenzlage, mm) für die Meldung."""

    def __init__(self, text, ort=None):
        super().__init__(text)
        self.ort = ort


# KR3: Schritte der Halbierungssuche, wie weit eine springende Lösung bis zur Berührung gegangen wird (1/256)
SPRUNG_SUCHE = 8
# KR3: Sprung in die Gegenseite – zuerst halbieren, höchstens bis zu dieser Halbierung (1/8), danach nur bis zur Berührung
# gehen (P18 grob, test_op1 STARR: 3 Halbierungen genügen; tiefer schaukelte der Schnapphaken beim Einrasten im kleinsten
# Teilschritt auf, 4·10³⁵ N, 194 s)
SPRUNG_HALBIERUNG = 3


class ReibStartFehler(NumerikFehler):
    """GW2: der erste Teilschritt mit Reibung läuft mit Haften als Start auseinander – einmal mit „Gleiten zuerst“
    (ContactModel.gleiten_zuerst) wiederholen, ohne zu halbieren."""


class KontaktDurchdringung(KontaktStillstand):
    """Überdeckungsprüfung (KR3, N7, Doku 25 § 19.12): nach dem Teilschritt stecken die Flächen tiefer ineinander, als der
    Löser weiß (EINDRING_MAX Voxel) – zurücksetzen und halbieren; zählt nicht als Fehlschlag (kein Teilergebnis-Abbruch),
    im kleinsten Teilschritt wird übernommen und gemeldet."""


class WarpSolver:
    def __init__(self, voxel_mesh, bcs, material, pitch, use_cut_cells=False, cad_mesh=None, cad_parts_meshes=None,
                 contacts=None, part_materials=None, contact_meshes=None, elem_density=None, cut_cache=None,
                 setup_cache=None):
        """
        contacts       : Kontaktdefinitionen zwischen Bauteilen (siehe physics/contact.py); nur bei Baugruppen mit
                         getrennt voxelisierten Bauteilen (Zell-Array 'part_id') wirksam
        part_materials : Werkstoff je Bauteil (Liste, Eintrag None = 'material')
        elem_density   : Dichte je Voxel 0…1 (Topologieoptimierung, SIMP); None = volles Material
        cut_cache      : Randzellen einer früheren Rechnung desselben Netzes (self.cut_result) – spart die
                         Randzellen-Matrizen in jeder Iteration der Topologieoptimierung
        setup_cache    : Zwischenspeicher (dict) für mehrere Rechnungen auf demselben Modell, die sich nur in Lasten
                         (bzw. Dichte) unterscheiden: Lagerzeilen, Flächendreiecke, Gitterindizes, Feld-Mapper und
                         Multigrid-Hierarchie werden einmal aufgebaut (Doku 44 § 8.3). Treffer nur bei gleicher
                         Prüfsumme der Eingaben; sonst wird neu aufgebaut.
        """
        self.setup_cache = setup_cache
        # Wärmerechnung (TR1, physics/waerme.py): Wärme-Randbedingungen (Typ "thermal") dieses Lastfalls und
        # Bezugstemperatur; das Hauptfenster setzt sie nach dem Anlegen. Leer = keine Wärmerechnung.
        self.waerme_bcs = []
        self.bezugstemperatur = 23.0
        self.waerme_quellen = {}              # TM6: Wärmequelle je Bauteil (Index → mW, im ganzen Bauteil gleichmäßig)
        self.waerme_halten = {}               # WB1 (N71): ganzes Bauteil auf fester Temperatur (Index → °C)
        self.waerme_namen = []                # TM6: Bauteilnamen für Meldungen der Wärmerechnung (leer = „Bauteil n“)
        self.elem_density = None if elem_density is None else np.asarray(elem_density, dtype=np.float64)
        self.cut_cache = cut_cache
        self.n_levels = 1                     # Werkstoffklassen je Werkstoff (TOPO_LEVELS mit elem_density)
        try:
            from src.geometry.voxelizer import cell_parts
        except ImportError:
            from geometry.voxelizer import cell_parts
        self.voxel_mesh = voxel_mesh
        self.bcs = bcs
        self.material = material
        self.cad_parts_meshes = cad_parts_meshes or []
        # TM3: Paare „nur Wärme“ haben keine mechanische Wirkung – die Mechanik sieht sie nie; die Wärmerechnung (TR2) findet
        # sie in waerme_kontakte
        self.contacts = [c for c in contacts or [] if c.get("type") != "thermal"]
        self.waerme_kontakte = [c for c in contacts or [] if c.get("type") == "thermal"]
        # fein tessellierte Bauteilnetze für die Kontaktgeometrie (None = cad_parts_meshes)
        self.contact_meshes = contact_meshes
        # CAD is typically in mm, so we use MPa (N/mm^2) for E.
        # This means K is in N/mm, Forces are in N, and Displacements are in mm.
        # Tatsächliche Voxelgröße (hx, hy, hz) aus dem Netz – NICHT der angefragte 'pitch'
        self.h = get_voxel_spacing(voxel_mesh)
        self.L = float(np.max(self.h))  # nur für Such-Toleranzen (Randbedingungen)
        self.cell_volume = float(np.prod(self.h))
        if abs(self.L - float(pitch)) > 1e-6 * self.L or np.ptp(self.h) > 1e-6 * self.L:
            print(f"Hinweis: Voxel sind Quader {np.round(self.h, 4)} mm statt Würfel mit Pitch {float(pitch):.4f} mm – wird exakt berücksichtigt.")
        self.use_cut_cells = use_cut_cells
        self.progress = None   # optionales Fortschrittsfenster (src/progress_window.SolveProgress)
        self.cad_mesh = cad_mesh
        self.model_warnings = []              # Modellwarnungen für die Anzeige (results["model_warnings"], Doku 21)

        # Bauteile (Baugruppe: eigene Voxel/Knoten je Bauteil) und Werkstoff je Bauteil
        self.cell_part = cell_parts(voxel_mesh)
        self.n_parts = int(self.cell_part.max(initial=0)) + 1
        self.multi = self.n_parts > 1
        self.part_mats = []
        for p in range(max(self.n_parts, len(self.cad_parts_meshes), 1)):
            m = part_materials[p] if (part_materials and p < len(part_materials) and part_materials[p]) else material
            al = m.get("alpha")                   # Wärmeausdehnungskoeffizient 1/K (W1, Doku 47), None = nicht angegeben
            starr = bool(m.get("starr"))          # UA6 (U25): starrer Körper = E × STARR_FAKTOR, ohne Wärmedehnung
            lam = m.get("lam")                    # Wärmeleitfähigkeit W/(m·K) = mW/(mm·K) (TR1, Wärmerechnung)
            self.part_mats.append({"E": float(m["E"]) * (STARR_FAKTOR if starr else 1.0), "nu": float(m["nu"]),
                                   "rho": float(m.get("rho", 7.85)),
                                   "alpha": None if al in (None, "") or starr else float(al),
                                   "lam": None if lam in (None, "") else float(lam),
                                   "t_max": None if m.get("t_max") in (None, "") else float(m["t_max"]),
                                   "temperatur_daten": m.get("temperatur_daten") or None, "zustand": m.get("zustand"),
                                   "name": m.get("name")})
            if starr:
                self.model_warnings.append(f"Bauteil {p + 1} ist starr: im Rapid-Modus mit {STARR_FAKTOR:g}-fachem E-Modul "
                                           "gerechnet (verformt sich praktisch nicht; Spannungen darin sind nicht aussagekräftig).")
        keys = []
        self.mat_of_part = np.zeros(len(self.part_mats), dtype=np.int32)
        for p, m in enumerate(self.part_mats):
            k = (m["E"], m["nu"])
            if k not in keys:
                keys.append(k)
            self.mat_of_part[p] = keys.index(k)
        self.mat_E = np.array([k[0] for k in keys])
        self.mat_nu = np.array([k[1] for k in keys])
        self.E = float(self.part_mats[0]["E"])
        self.nu = float(self.part_mats[0]["nu"])

        # Ke je Werkstoff auf GPU (float64 im äußeren PCG, float32 im Multigrid)
        self.Ke_std_np = np.stack([get_hexahedron_stiffness(E, nu, self.h) for E, nu in keys])
        self.Ke_gpu = wp.array(self.Ke_std_np, dtype=wp.float64)

        # B und C Matrizen für Spannungsberechnung (C je Werkstoff)
        self.C_np = np.stack([get_material_C_matrix(E, nu) for E, nu in keys])
        B_np = get_hexahedron_B_center(self.h)
        self.C_gpu = wp.array(self.C_np.astype(np.float32), dtype=wp.float32)
        self.B_gpu = wp.array(B_np, dtype=wp.float32)

    # ---------------------------------------------------------------------------------
    # Flächen-Randbedingungen auf gekrümmten / mehreren Flächen
    # ---------------------------------------------------------------------------------
    @staticmethod
    def _bc_is_single_plane(bc):
        """True, wenn die Randbedingung auf EINER ebenen Fläche liegt (bewährter Pfad mit einer Normale)."""
        faces = bc.get("faces") or []
        if len(faces) != 1:
            return len(faces) == 0
        gt = getattr(faces[0], "geom_type", None)
        return gt is None or "PLANE" in str(gt).upper()

    def _fernpunkt_wege(self, n_schritte):
        """GW2: größter Weg je Bauteil aus der vorgegebenen Bewegung am Fernpunkt (|U0| + |θ|·Abstand des Bauteils von der
        Drehachse, × größter Schrittfaktor) – {Bauteil: mm}."""
        out = {}
        for bc in self.bcs:
            if bc.get("type") != "support" or self._art(bc) != Art.FERNPUNKT:
                continue
            try:
                _g, w = fernpunkt_sperre(bc)
            except ValueError:
                continue
            if not any(w):
                continue
            th = np.asarray(w[3:6], dtype=np.float64)
            fak = max(abs(schritt_faktor(bc, k_, n_schritte)) for k_ in range(1, n_schritte + 1)) if n_schritte > 1 else 1.0
            Xr = np.asarray(bc.get("hinge_point") or [0.0, 0.0, 0.0], dtype=np.float64)
            for p_ in (self._bc_parts(bc) or range(self.n_parts)):
                r_ = 0.0
                if np.any(th) and p_ < len(self.cad_parts_meshes):
                    d_ = np.asarray(self.cad_parts_meshes[p_].points, dtype=np.float64) - Xr
                    a_ = th / np.linalg.norm(th)
                    r_ = float(np.max(np.linalg.norm(d_ - np.outer(d_ @ a_, a_), axis=1)))
                out[int(p_)] = max(out.get(int(p_), 0.0), fak * (float(np.linalg.norm(w[:3])) + float(np.linalg.norm(th)) * r_))
        return out

    def _gleitweg_kontakt(self, n_schritte, mit_fernpunkt=False):
        """Großes Gleiten (KS3): größter Weg [mm] der Kontaktpartner ZUEINANDER aus den Wegvorgaben (Verschiebung in mm)
        an Bauteilen mit Kontakt reibungsfrei oder Reibung, über alle Lastschritte (Vektor × größter Schrittfaktor; je
        Bauteil die größte Vorgabe, ohne Vorgabe 0). Verschiebt eine Vorgabe beide Partner gleich (Starrkörper, test_contact
        „Verschoben 50 mm“), gleitet nichts. 0 = kein Weg zueinander."""
        vek = {}
        for bc in self.bcs:
            if bc.get("type") != "displacement" or "(mm)" not in str(bc.get("subtype", "")):
                continue
            ps = self._bc_parts(bc)
            try:
                v = np.asarray(bc.get("value"), dtype=np.float64).ravel()
            except (TypeError, ValueError):
                continue
            if v.size == 1:                                        # Verschiebung normal: Richtung der Flächennormale
                try:
                    fm = bc["face_mesh"].compute_normals(cell_normals=True, point_normals=False)
                    n_ = np.asarray(fm.cell_data["Normals"], dtype=np.float64).mean(axis=0)
                    v = float(v[0]) * n_ / max(float(np.linalg.norm(n_)), 1e-30)
                except Exception:                                  # noqa: BLE001 – ohne Normale: Betrag in x
                    v = np.array([float(v[0]), 0.0, 0.0])
            if v.size != 3:
                continue
            v = v * max(abs(schritt_faktor(bc, k_, n_schritte)) for k_ in range(1, n_schritte + 1))
            for p_ in (ps or range(self.n_parts)):
                if np.linalg.norm(v) > np.linalg.norm(vek.get(int(p_), np.zeros(3))):
                    vek[int(p_)] = v
        weg = 0.0
        fp = self._fernpunkt_wege(n_schritte) if mit_fernpunkt else {}
        for c in self.contacts:
            if c.get("type") not in ("frictionless", "frictional"):
                continue
            va, vb = vek.get(int(c["part_a"]), np.zeros(3)), vek.get(int(c["part_b"]), np.zeros(3))
            weg = max(weg, float(np.linalg.norm(va - vb)))
            weg = max(weg, abs(fp.get(int(c["part_a"]), 0.0) - fp.get(int(c["part_b"]), 0.0)))   # GW2 (Drehung: Betrag)
        return weg

    def _bc_parts(self, bc):
        """Bauteile, zu denen die Flächen einer Randbedingung gehören (None = unbekannt/alle)."""
        ps = {fe.get("part_idx") for fe in (bc.get("face_entries") or []) if isinstance(fe, dict)}
        if bc.get("part_idx") is not None:
            ps.add(bc.get("part_idx"))
        ps.discard(None)
        return sorted(int(p) for p in ps) if ps else None

    def _surface_triangles(self, bc, orient=True, edge=0.5):
        """Feine Dreiecke der BC-Fläche mit Schwerpunkt, AUSSEN-Normale und Fläche (gekrümmte Flächen).
        orient=False: Normale unorientiert (für Lasten, die die Normale nicht brauchen, z. B. Kraft als Vektor)."""
        import pyvista as pv
        try:
            from src.physics.field_mapping import unterteilte_dreiecke
        except ImportError:
            from physics.field_mapping import unterteilte_dreiecke
        # Zwischenspeicher je Rechnung (Lagerfedern und Spannung aus den Lagerreaktionen nutzen dieselben Dreiecke;
        # Unterteilung kostete Messhalterung ~1,5 s je Aufruf); Kopien, weil die Orientierung n verändert
        # Mit Zwischenspeicher mehrerer Rechnungen (Lastfälle): je Flächennetz statt je Randbedingungs-Objekt
        sc = getattr(self, "_scache", None)
        if sc is not None:
            cache, key = sc["tri"], (self._face_digest(bc), float(edge), float(self.L))
        else:
            cache, key = self.__dict__.setdefault("_tri_cache", {}), (id(bc), float(edge))
        if key not in cache:
            fm = bc["face_mesh"]
            fm = fm if isinstance(fm, pv.PolyData) else fm.extract_surface()
            # WR1: nur die Eckpunkte der Teildreiecke (ohne Punktliste/Zusammenführen, gleiche Dreiecke)
            P = unterteilte_dreiecke(fm.triangulate(), edge * self.L, max_triangles=400_000)
            cr = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
            area = 0.5 * np.linalg.norm(cr, axis=1)
            ok = area > 0
            P, cr, area = P[ok], cr[ok], area[ok]
            cache[key] = (P.mean(axis=1), cr / (2.0 * area[:, None]), area)
        c, n, area = (x.copy() for x in cache[key])
        if not orient:
            return c, n, area
        # Orientierung nach außen: beidseitige Probe im Abstand h/2 (größer als die Abweichung zwischen
        # Flächen- und Bauteil-Triangulierung, sonst kippt z.B. bei der Innenseite einer Kugel das Vorzeichen).
        # Eindeutig: vorne außen + hinten innen. Unklare Dreiecke (z.B. sehr dünne Wände) übernehmen die
        # Mehrheitsorientierung der eindeutigen. Baugruppe: nur gegen das eigene Bauteil prüfen (an einer
        # Kontaktfläche läge "vorne" sonst im Nachbarbauteil).
        cad_src = self._orient_source(bc)
        if cad_src is not None:
            d = 0.5 * self.L
            ins_front = points_inside_cad(cad_src, c + d * n)
            ins_back = points_inside_cad(cad_src, c - d * n)
            ok = ~ins_front & ins_back          # Normale zeigt bereits nach außen
            flip = ins_front & ~ins_back        # Normale zeigt ins Material
            n[flip] *= -1.0
            unclear = ~(ok | flip)
            if np.any(unclear):
                if flip.sum() > ok.sum():
                    n[unclear] *= -1.0
        else:
            f0 = bc["faces"][0]
            ref = f0.normal_at(f0.center())
            ref = np.array([ref.X, ref.Y, ref.Z])
            if np.dot(n.sum(axis=0), ref) < 0:
                n *= -1.0
        return c, n, area

    def _orient_source(self, bc):
        """Körper für die Innen/Außen-Probe einer Randbedingungsfläche: bei Baugruppen nur die eigenen Bauteile (an einer
        Kontaktfläche läge "vorne" sonst im Nachbarbauteil)."""
        cad_src = self.cad_mesh if self.cad_mesh is not None else (self.cad_parts_meshes or None)
        parts = self._bc_parts(bc) if self.multi else None
        if parts and self.cad_parts_meshes:
            cad_src = [self.cad_parts_meshes[p] for p in parts if p < len(self.cad_parts_meshes)] or cad_src
        return cad_src

    ORIENT_SAMPLES = 12

    def _checked_outward(self, bc, c, n, edge):
        """Stichprobe der Außenorientierung unorientierter Flächendreiecke (Normale aus der Triangulierung): wenige,
        über die Fläche verteilte Dreiecke mit der beidseitigen Innen/Außen-Probe wie in _surface_triangles. Zeigt
        auch nur eines eindeutig ins Material, Warnung und Probe für alle Dreiecke (orient=True). Kosten: 2·12 Punkte
        statt der ganzen Fläche (Messhalterung ~1 s)."""
        cad_src = self._orient_source(bc)
        if cad_src is None or len(c) == 0:
            return n
        idx = np.unique(np.linspace(0, len(c) - 1, min(self.ORIENT_SAMPLES, len(c))).astype(np.int64))
        d = 0.5 * self.L
        front = points_inside_cad(cad_src, c[idx] + d * n[idx])
        back = points_inside_cad(cad_src, c[idx] - d * n[idx])
        wrong = front & ~back
        if not np.any(wrong):
            return n
        print(f"WARNUNG: {self._bc_label(bc)}: Flächennormale zeigt bei {int(wrong.sum())} von {len(idx)} Stichproben ins "
              "Material – Außenorientierung für alle Dreiecke geprüft.")
        self._warn("hinweis", "Flächenorientierung korrigiert",
                   f"{self._bc_label(bc)}: Die Triangulierung der Lagerfläche ist nicht nach außen orientiert "
                   f"({int(wrong.sum())} von {len(idx)} Stichproben); die Normalen wurden für alle Dreiecke geprüft.", bc)
        _, n_full, _ = self._surface_triangles(bc, orient=True, edge=edge)
        return n_full

    # Zylinderlager (ab v3.10.0, Roadmap I4.2): gesperrte Richtungen in Zylinderkoordinaten der Lagerfläche
    CYL_DIRS = ("radial", "tangential", "axial")
    CYL_DEFAULT_LOCK = ("radial", "axial")        # Welle im Lager: dreht frei, sonst gehalten

    @staticmethod
    def _art(bc):
        """Feste Kennung der Randbedingung (A2/M1): bc["art"], ohne Kennung (Aufrufe ohne Oberfläche, Tests) aus Typ und
        Text (bc_arten.art_von_bc). Kennung passt nicht zum Typ → ValueError (kein stilles Umdeuten)."""
        art = art_von_bc(bc)
        if typ_von_art(art) != bc.get("type"):
            raise ValueError(f"Randbedingung „{bc.get('display') or bc.get('subtype')}“: Kennung „{art.value}“ passt "
                             f"nicht zum Typ „{bc.get('type')}“.")
        return rechenart(bc, art)            # LG1: Fernpunkt-Last rechnet als Starre Kopplung bzw. Remote-Kraft

    @staticmethod
    def _is_cylindrical(bc):
        return bc.get("type") == "support" and WarpSolver._art(bc) == Art.ZYLINDER

    def _hinge_setup(self, bc, node_indices):
        """Gelenk (ab v4.2.12, G4/H5) → Kopplungsdaten wie bei der starren Kopplung. Referenzpunkt X_r = bc["hinge_point"],
        sonst bei „Achse“ der Achspunkt der zylindrischen Fläche, sonst der Flächenschwerpunkt. „Punkt“: alle drei
        Drehungen um X_r frei; „Achse“: nur die Drehung um bc["hinge_axis"] (sonst die Achse der zylindrischen Fläche)
        frei, die beiden anderen gesperrt. Frei heißt: die Kopplung überträgt dafür kein Moment (Ziel 0); die Translation
        des Punktes bleibt gesperrt (U = 0), die Kraft ergibt sich als Reaktion."""
        # LG1: EIN Rechenweg – Gelenk Punkt/Achse rechnen als Fernpunkt (bc_arten.migriere: u gesperrt,
        # Drehungen frei bzw. nur Drehung 1 um die Achse frei); bis v5.3.43 eigener Zweig mit denselben Zahlen
        if self._art(bc) in (Art.GELENK_PUNKT, Art.GELENK_ACHSE):
            m = self._migriert(bc)
            return self._fernpunkt_setup(m, node_indices, self._fernpunkt_punkt(m))
        return self._fernpunkt_setup(bc, node_indices, self._fernpunkt_punkt(bc))

    def _migriert(self, bc):
        """bc_arten.migriere(bc), je Randbedingung einmal je Rechnung; die Kopie hält das Original (gleiche Zwischenspeicher-
        Schlüssel id(…) bleiben gültig, keine Wiederverwendung einer freigegebenen Kennung). Anzeigename bleibt der alte."""
        cache = self.__dict__.setdefault("_lg1_migriert", {})
        hit = cache.get(id(bc))
        if hit is None or hit[0] is not bc:
            m = migriere(bc)
            m["display"], m["subtype"] = bc.get("display") or bc.get("subtype"), bc.get("subtype", "")   # Kennung in m["art"]
            hit = (bc, m)
            cache[id(bc)] = hit
        return hit[1]

    def _fernpunkt_punkt(self, bc):
        """Bezugspunkt eines Fernpunkts/Gelenks: bc["hinge_point"], bei Achse aus der Zylinderfläche der Achspunkt, sonst der
        Flächenschwerpunkt."""
        pt = bc.get("hinge_point")
        if pt is not None and len(pt):
            return self._bc_vec3(bc, "hinge_point", "Fernpunkt")
        if bc.get("rp_achse_aus") == ACHSE_AUS_ZYLINDER:
            return self._fernpunkt_zylinderachse(bc)[0]
        c, _n, a = self._surface_triangles(bc, orient=False, edge=1.0)
        return np.average(c, axis=0, weights=a)

    def _fernpunkt_zylinderachse(self, bc):
        """Achse der Zylinderfläche (Punkt, Richtung) für einen Fernpunkt/ein Gelenk ohne Achsangabe. Keine Zylinderfläche
        (Streuung > ZYLINDER_STREUUNG_MAX) → ValueError „Achse angeben“ (: Rapid und Exact gleich; bis v5.3.43 rechnete
        Rapid still als Punktgelenk weiter)."""
        x0, ax, _r, spread = self._cylinder_axis(bc, was="Gelenk")
        if spread > ZYLINDER_STREUUNG_MAX:
            raise ValueError(achse_fehlt_text(bc.get("display") or bc.get("subtype") or "Gelenk"))
        return x0, ax

    def _fernpunkt_basis(self, bc):
        """Richtungen der sechs Freiheitsgrade im Rechenrahmen: Spalte i = Richtung i + 1 (LG1: eigenes Achsensystem
        rp_achsen bzw. Zylinderachse; bei ausgerichtetem Gitter mit rp_basis = Modellachsen im Rahmen gedreht)."""
        R = np.asarray(bc.get("rp_basis") if bc.get("rp_basis") is not None else np.eye(3), dtype=np.float64).reshape(3, 3)
        if bc.get("rp_achse_aus") == ACHSE_AUS_ZYLINDER and bc.get("rp_achsen") is None:
            return achsen_aus_richtung(self._fernpunkt_zylinderachse(bc)[1], 0).T     # Achse schon im Rechenrahmen
        try:
            A = fernpunkt_achsen(bc)
        except ValueError as e:
            raise ValueError(str(e)) from None
        return R @ A.T

    def _fernpunkt_setup(self, bc, node_indices, Xr):
        """Fernpunkt (RP1, Doku 59 N20): Fläche starr an den Bezugspunkt X_r gekoppelt (RBE2 wie das Gelenk); jeder der sechs
        Freiheitsgrade (u_x, u_y, u_z, Drehung x, y, z) ist gesperrt (Wert vorgebbar) oder frei. Gesperrt: die Bewegung des
        Punktes in dieser Richtung ist vorgegeben (Wert, Standard 0); frei: die Kopplung überträgt in dieser Richtung keine
        Kraft bzw. kein Moment (wie die freien Drehungen des Gelenks). Richtungen im Modellsystem; bei ausgerichtetem
        Gitter dreht bc["rp_basis"] (Spalten = Modellachsen im Rahmen) sie mit. Rückgabe wie _hinge_setup, dazu die
        vorgegebene Starrkörperbewegung U0/theta0 der gesperrten Richtungen."""
        try:
            gesperrt, wert = fernpunkt_sperre(bc)
        except ValueError as e:
            raise ValueError(str(e)) from None
        B = self._fernpunkt_basis(bc)
        free = []
        U0, th0 = np.zeros(3), np.zeros(3)
        for i in range(6):
            d = np.zeros(6)
            d[(0 if i < 3 else 3):(3 if i < 3 else 6)] = B[:, i % 3]
            if gesperrt[i]:
                if i < 3:
                    U0 += wert[i] * B[:, i]
                else:
                    th0 += wert[i] * B[:, i - 3]
            else:
                free.append(d)
        free = np.asarray(free, dtype=np.float64).reshape(-1, 6)
        Xr = np.asarray(Xr, dtype=np.float64)
        print(f"    -> Fernpunkt: starr gekoppelt an {np.round(Xr, 3)}, {fernpunkt_text(gesperrt, wert)}, "
              f"{len(free)} freie Richtung(en)")
        if np.linalg.norm(th0) > np.radians(5.0):                     # GW2: Rapid linear – große Drehung nur Näherung
            print(f"    !! Fernpunkt: vorgegebene Drehung {np.degrees(np.linalg.norm(th0)):.3g}° – Rapid rechnet linear "
                  "(Drehung als θ×r), ab etwa 5° ungenau; für große Drehungen Exact mit „große Verformungen“")
        return {"nodes": node_indices, "Xr": Xr, "F": np.zeros(3), "M": np.zeros(3), "free": free, "hinge": True,
                "fernpunkt": True, "U0": U0, "theta0": th0, "key": bc.get("key"), "subtype": bc.get("subtype", "")}

    def _fernpunkt_nachgiebig_setup(self, bc):
        """Fernpunkt mit nachgiebiger Kopplung (RP1): Daten für rigid_couple. Je Richtung k die Verteilung t_k
        (_fernpunkt_verteilung); gesperrt → Bedingung t_kᵀ u = Wert_k (mm bzw. rad), Kopplungskraft λ_k t_k unbekannt;
        frei → keine Bedingung. Die Fläche verformt sich frei (keine Versteifung, anders als die starre Kopplung)."""
        gesperrt, wert = fernpunkt_sperre(bc)
        B = self._fernpunkt_basis(bc)                     # LG1: eigenes Achsensystem (rp_achsen)
        Xr = self._fernpunkt_punkt(bc)
        t6, A_ = self._fernpunkt_verteilung(bc, np.asarray(Xr, dtype=np.float64), B)
        knoten = np.unique(np.concatenate([np.nonzero(np.any(t != 0.0, axis=1))[0] for t in t6]))
        print(f"    -> Fernpunkt nachgiebig: Punkt {np.round(Xr, 3)}, {fernpunkt_text(gesperrt, wert)}, Fläche {A_:.1f} mm², "
              f"{len(knoten)} Knoten (Fläche verformt sich frei, mittlere Bewegung folgt dem Punkt)")
        return {"t": [t.ravel() for t in t6], "gesperrt": gesperrt, "c0": np.asarray(wert, float), "c": np.asarray(wert, float),
                "Xr": np.asarray(Xr, dtype=np.float64), "B": B, "knoten": knoten, "key": bc.get("key"),
                "subtype": bc.get("subtype", ""), "_bc": bc}

    def _fernpunkt_verteilung(self, bc, Xr, B):
        """Fernpunkt nachgiebig (RP1, RBE3-artig): je Freiheitsgrad k des Punktes (Verschiebung B[:, k], Drehung um B[:, k−3])
        die Knotenkräfte t_k (n_punkte, 3) einer Einheitskraft bzw. eines Einheitsmoments (1 N, 1 N·mm) am Punkt X_r,
        statisch gleichwertig auf die Fläche verteilt wie die Remote-Kraft: t(x) = F/A + α × (x − c), α = I⁻¹ M_c. Dieselben
        Vektoren sind die Gewichte der Kopplungsbedingung: t_kᵀ u = mittlere Bewegung der Fläche in Richtung k (für jede
        Starrkörperbewegung exakt deren Anteil k, Prinzip der virtuellen Arbeit). Rückgabe (Liste von 6 Feldern, Fläche)."""
        try:
            from src.physics.field_mapping import VoxelFieldMapper
        except ImportError:
            from physics.field_mapping import VoxelFieldMapper
        if getattr(self, "_load_mapper", None) is None:
            self._load_mapper = VoxelFieldMapper(self.voxel_mesh)
        m = self._load_mapper
        c, _n, a = self._surface_triangles(bc, False)
        parts = self._bc_parts(bc) if self.multi else None
        cell, loc, dist = m.locate(c, parts[0] if parts and len(parts) == 1 else None)
        ok = (cell >= 0) & (dist <= 0.6 * float(np.max(self.h)))
        if not np.any(ok):
            raise ValueError(f"{self._bc_label(bc)}: Die Fläche des Fernpunkts liegt nicht am Voxelnetz.")
        c, a, cell, loc = c[ok], a[ok], cell[ok], loc[ok]
        A_ = float(a.sum())
        cg = (a[:, None] * c).sum(axis=0) / A_
        r_ = c - cg
        I_ = np.eye(3) * float(np.sum(a * np.einsum('ij,ij->i', r_, r_))) - np.einsum('i,ij,ik->jk', a, r_, r_)
        x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
        nodes = m.cells[cell]
        w8 = [(x if k & 1 else 1 - x) * (y if k & 2 else 1 - y) * (z if k & 4 else 1 - z) for k in range(8)]
        out = []
        for k in range(6):
            F = B[:, k] if k < 3 else np.zeros(3)
            M = B[:, k - 3] if k >= 3 else np.zeros(3)
            Mc = M + np.cross(Xr - cg, F)
            alpha_ = np.linalg.lstsq(I_, Mc, rcond=None)[0]
            f_tri = a[:, None] * (F[None, :] / A_ + np.cross(alpha_[None, :], r_))
            f = np.zeros((self.voxel_mesh.n_points, 3))
            for j in range(8):
                np.add.at(f, nodes[:, j], w8[j][:, None] * f_tri)
            out.append(f)
        return out, A_

    def _cylinder_axis(self, bc, was="Zylinderlager"):
        """Achse (Punkt, Richtung) und Radius der Lagerfläche. Aus bc["axis_point"]/bc["axis_dir"], sonst als
        Ausgleich aus den Flächenstücken: Richtung = Eigenvektor des kleinsten Eigenwerts von Σ a n nᵀ (Normalen stehen
        senkrecht zur Achse), Punkt x aus (Σ a Q) x = Σ a Q c mit Q = I − a aᵀ − n nᵀ (Lot vom Flächenpunkt auf die
        Achse liegt in Normalenrichtung). Gilt für Außen- und Innenflächen (Welle, Bohrung)."""
        cache = self.__dict__.setdefault("_cyl_axis_cache", {})   # nicht im bc-Dict (wird als JSON gespeichert)
        if id(bc) in cache:
            return cache[id(bc)]
        c, n, a = self._surface_triangles(bc, orient=False, edge=1.0)
        if bc.get("axis_dir") is not None:
            ax = np.asarray(bc["axis_dir"], dtype=np.float64)
        else:
            M = np.einsum('k,ki,kj->ij', a, n, n)
            ev, V = np.linalg.eigh(M)
            ax = V[:, 0]
        ax = ax / np.linalg.norm(ax)
        if bc.get("axis_point") is not None:
            x0 = np.asarray(bc["axis_point"], dtype=np.float64)
        else:
            Q = np.eye(3)[None] - np.outer(ax, ax)[None] - np.einsum('ki,kj->kij', n, n)
            A = np.einsum('k,kij->ij', a, Q)
            b = np.einsum('k,kij,kj->i', a, Q, c)
            x0, *_ = np.linalg.lstsq(A, b, rcond=None)
        # Punkt auf die Mitte der Fläche entlang der Achse schieben (nur Kosmetik für die Ausgabe)
        x0 = x0 + ax * float(np.dot(np.average(c, axis=0, weights=a) - x0, ax))
        d = c - x0
        r = np.linalg.norm(d - np.outer(d @ ax, ax), axis=1)
        r_mean = float(np.average(r, weights=a))
        # LG1/L3: dasselbe Maß und dieselbe Grenze wie Exact (bc_arten): Radiusstreuung und Normalen zur Achse
        spread = zylinder_abweichung(c, n, x0, ax, a)[0]
        print(f"    -> {was}: Achse ({x0[0]:.3f}, {x0[1]:.3f}, {x0[2]:.3f}) + t·({ax[0]:.4f}, {ax[1]:.4f}, "
              f"{ax[2]:.4f}), Radius {r_mean:.3f} mm (Streuung {100 * spread:.2f} %)")
        if spread > ZYLINDER_STREUUNG_MAX and was == "Zylinderlager":
            print(f"WARNUNG: Zylinderlager auf einer Fläche, die kein Zylinder ist (Radius streut {100 * spread:.0f} %) "
                  "– radial/tangential sind dort nicht eindeutig.")
            self._warn("warnung", "Zylinderlager auf Nicht-Zylinder",
                       f"{self._bc_label(bc)}: Die Fläche ist kein Zylinder (Radius streut {100 * spread:.0f} %) – "
                       "radial/tangential sind dort nicht eindeutig.", bc)
        out = (x0, ax, r_mean, spread)
        cache[id(bc)] = out
        return out

    def _cylinder_dirs(self, bc, pts):
        """Gesperrte Einheitsrichtungen je Punkt (Liste von (n, 3)-Feldern) für ein Zylinderlager."""
        x0, ax, _, _ = self._cylinder_axis(bc)
        lock = bc.get("cyl_lock")
        lock = self.CYL_DEFAULT_LOCK if lock is None else tuple(lock)
        d = np.asarray(pts, dtype=np.float64) - x0
        er = d - np.outer(d @ ax, ax)
        er /= np.maximum(np.linalg.norm(er, axis=1, keepdims=True), 1e-30)
        et = np.cross(ax[None, :], er)
        ea = np.tile(ax, (len(er), 1))
        dirs = {"radial": er, "tangential": et, "axial": ea}
        return [dirs[k] for k in self.CYL_DIRS if k in lock]

    def _per_node_normals(self, bc, node_indices):
        """Außennormale je BC-Knoten = Normale des nächstgelegenen Flächendreiecks."""
        from scipy.spatial import cKDTree
        c, n, _ = self._surface_triangles(bc)
        _, idx = cKDTree(c).query(self.voxel_mesh.points[node_indices].astype(np.float64))
        return n[idx]


    @staticmethod
    def _contact_surface_points(cm):
        """Punkte der Kontaktlösung je Bauteil für _surface_conditions: {Bauteil: (KD-Baum, Punkte, Außennormalen,
        Druck (> 0), Art)}. Art 1 = Spannungsvektor bekannt (geschlossen ohne Schub – reibungsfrei / ohne Abheben, Druck
        aus der Lösung – oder offen, Druck 0), 2 = geschlossen mit unbekanntem Schub (Verbund, Reibung). Beide Seiten:
        Slave-Punkte x_s (Außennormale -n) und Master-Punkte x_m (Außennormale n) mit demselben Druck."""
        if cm is None or not getattr(cm, "n_points", 0):
            return None
        try:
            from src.physics.contact import FRICTIONLESS, NO_SEPARATION
        except ImportError:
            from physics.contact import FRICTIONLESS, NO_SEPARATION
        from scipy.spatial import cKDTree
        press, _, _, status = cm.point_results()
        no_shear = np.array([d["type"] in (FRICTIONLESS, NO_SEPARATION) for d in cm.defs])[cm.pdef]
        kind = np.where((status > 0) & ~no_shear, 2, 1)
        press = np.where(status > 0, press, 0.0)
        slave = np.array([d["slave"] for d in cm.defs])[cm.pdef]
        master = np.array([d["master"] for d in cm.defs])[cm.pdef]
        out = {}
        for part in np.unique(np.concatenate([slave, master])):
            ms, mm = slave == part, master == part
            X = np.vstack([cm.xs[ms], cm.xm[mm]])
            if len(X):
                out[int(part)] = (cKDTree(X), X, np.vstack([-cm.n[ms], cm.n[mm]]),
                                  np.concatenate([press[ms], press[mm]]), np.concatenate([kind[ms], kind[mm]]))
        return out

    def _support_reaction_stresses(self, nodal_stresses, bc_forces, nu_node, kern=2.0, nodal_strains=None, E_node=None, node_part=None,
                                   e0_node=None):
        """Idee R (Doku 44 § 7): Spannung der Knoten an festen Lagerflächen aus den Lagerreaktionen.
        bc_forces: id(bc) -> (Knoten, Lagerkräfte r = K_eff·u − f dieses Lagers, N) aus solve.
        Spannungsvektor t = Σ w r / Σ w A (Gauß-Kern über den Abstand entlang der Fläche, Knoten bis 2 Voxel neben der
        Fläche, feine Flächenstücke); festes Lager: tangentiale Dehnungen 0 -> σ_tt = ν/(1−ν)·σ_nn. Überschreibt
        nodal_stresses (in place) für Knoten bis 1 Voxel an der Lagerfläche.
        e0_node (Wärmedehnung W1, Doku 47): α·ΔT je Knoten. Tangentiale Gesamtdehnung 0 heißt dann elastische Dehnung
        −α·ΔT: σ_tt = ν/(1−ν)·σ_nn − E·α·ΔT/(1−ν); Dehnungen ε = C⁻¹σ + α·ΔT·m (Gesamtdehnung wie im übrigen Feld)."""
        import pyvista as pv
        from scipy.spatial import cKDTree
        h = float(np.min(self.h))
        sg = kern * h
        P = np.asarray(self.voxel_mesh.points, dtype=np.float64)
        nu_arr = np.broadcast_to(np.asarray(nu_node, dtype=np.float64), (len(P),))
        n_set = 0
        for bc in self.bcs:
            # LG1: jede Randbedingung, die alle drei Verschiebungen sperrt (Fest, Zylinder mit allen drei
            # Richtungen, Verschiebung Vektor ohne freie Komponente) – bis v5.3.43 nur Fest/Scharnier
            if (bc.get("type") not in ("support", "displacement") or not self._voll_gesperrt(bc) or bc.get("face_mesh") is None
                    or id(bc) not in bc_forces):
                continue
            fm = bc["face_mesh"]
            fm = fm if isinstance(fm, pv.PolyData) else fm.extract_surface()
            # feine Dreiecke (1 Voxel), Fläche; Normale aus der Triangulierung der CAD-Fläche ohne Außen-/Innenprobe (kostete
            # Messhalterung ~1 s). Das Vorzeichen zählt (σ wechselt mit n das Vorzeichen); die Flächen eines Körpers sind nach außen
            # trianguliert (v4.2.0 geprüft: H4, T09, T08, K6, H6, ebene Einspannung gedreht – 100 % wie mit Probe).
            # Ab v4.2.11 abgesichert durch eine Stichprobe (12 Dreiecke); bei Widerspruch Probe für alle
            tc, tnrm, ta = self._surface_triangles(bc, orient=False, edge=1.0)
            if len(ta) == 0:
                continue
            tnrm = self._checked_outward(bc, tc, tnrm, edge=1.0)
            tree_t = cKDTree(tc)
            act_b, F_b = bc_forces[id(bc)]                        # nur Lagerkräfte dieses Lagers (gesperrt + Federzeilen)
            parts_b = self._bc_parts(bc) if (self.multi and node_part is not None) else None
            if len(act_b) == 0:
                continue
            # Knoten bis 1 Voxel an der Fläche: Fußpunkt und Normale
            d_all = points_distance_to_mesh(fm, P)
            sel = np.where(d_all < 1.0 * h)[0]
            if parts_b:
                sel = sel[np.isin(node_part[sel], list(parts_b))]
            if len(sel) == 0:
                continue
            # Rand der Lagerfläche (Lagerkante, Übergang zu Symmetrieebenen) ausnehmen: dort ist der Kern einseitig
            # (T09 an der Symmetrieebene −2,60 → −5,08 %) bzw. die Spannung singulär
            edges = fm.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
            if edges.n_points > 0:
                ep = np.asarray(edges.points, dtype=np.float64)
                el = edges.lines.reshape(-1, 3)[:, 1:]
                ns = np.maximum(2, (np.linalg.norm(ep[el[:, 1]] - ep[el[:, 0]], axis=1) / (0.25 * h)).astype(int))
                eps_ = np.vstack([ep[a_] + np.linspace(0, 1, k_)[:, None] * (ep[b_] - ep[a_]) for (a_, b_), k_ in zip(el, ns)])
                d_edge, _ = cKDTree(eps_).query(P[sel])
                sel = sel[d_edge > RAND_AUS * sg]
            if len(sel) == 0:
                continue
            _, cid = tree_t.query(P[sel])                          # Fußpunkt: Lot auf das nächste feine Dreieck
            nv = tnrm[cid]
            xs = P[sel] - np.einsum("ij,ij->i", P[sel] - tc[cid], nv)[:, None] * nv
            # Summen Σ w·F und Σ w·A je Fußpunkt auf der GPU (Hash-Gitter, fp64; bis v4.1.8 Suchbäume auf der CPU)
            T, aw = reaction_traction_gpu(P[act_b], F_b, tc, ta, xs, nv, sg, h)
            ok = aw > 0.0
            T[ok] /= aw[ok, None]
            nb_, sb = nv, sel
            snn = np.einsum("ij,ij->i", T, nb_)
            tau = T - snn[:, None] * nb_
            nu_b = nu_arr[sb]
            stt = nu_b / (1.0 - nu_b) * snn
            e0_b = None
            if e0_node is not None:
                e0_b = np.asarray(e0_node, dtype=np.float64)[sb]
                E_b = np.broadcast_to(np.asarray(E_node if E_node is not None else self.E, dtype=np.float64), (len(P),))[sb]
                stt = stt - E_b * e0_b / (1.0 - nu_b)
            S = (stt[:, None, None] * (np.eye(3)[None] - np.einsum("ki,kj->kij", nb_, nb_))
                 + snn[:, None, None] * np.einsum("ki,kj->kij", nb_, nb_)
                 + np.einsum("ki,kj->kij", tau, nb_) + np.einsum("ki,kj->kij", nb_, tau))
            vals = np.stack([S[:, 0, 0], S[:, 1, 1], S[:, 2, 2], S[:, 0, 1], S[:, 1, 2], S[:, 0, 2]], axis=1)
            nodal_stresses[sb[ok]] = vals[ok]
            if nodal_strains is not None and E_node is not None:   # Dehnungen passend (ε = C⁻¹σ, Schub als Gleitung)
                Eb = np.broadcast_to(np.asarray(E_node, dtype=np.float64), (len(P),))[sb]
                tr = vals[:, 0] + vals[:, 1] + vals[:, 2]
                eps = np.empty_like(vals)
                eps[:, :3] = ((1.0 + nu_b)[:, None] * vals[:, :3] - (nu_b * tr)[:, None]) / Eb[:, None]
                eps[:, 3:] = 2.0 * (1.0 + nu_b)[:, None] * vals[:, 3:] / Eb[:, None]
                if e0_b is not None:
                    eps[:, :3] += e0_b[:, None]
                nodal_strains[sb[ok]] = eps[ok]
            n_set += int(ok.sum())
        print(f"Lagerreaktion: {n_set} Knoten an festen Lagern aus den Reaktionen gesetzt")

    def _surface_conditions(self, bnodes, node_part, pts64, contact=None, cache_key=None, faktor=None):
        """
        Je Randknoten: nächster Punkt auf einer Oberfläche mit BEKANNTER Randbedingung (relativ zum Knoten, in Voxeln),
        Außennormale und Normalspannung dort – für die Spannungsrückgewinnung (boundary_spr_kernel):
        mode 1 = Spannungsvektor bekannt (freie Fläche: sigma_n = 0, Druckfläche: sigma_n = -p), mode 0 = keine solche
        Fläche in der Nähe. Flächen mit Lager, Verschiebung, Kraft, Schraube oder Kontakt zu einem anderen Bauteil
        werden bei der Suche ausgelassen – so bekommt z. B. ein Knoten an der Kante zwischen Druckfläche und
        Symmetrieebene die Bedingung der Druckfläche.
        Kontaktflächen (contact = ContactModel, ab v3.7.1) nach dem Zustand der Lösung: geschlossen ohne Schub ->
        sigma_n = -p (Kontaktdruck), offen -> frei, geschlossen mit Schub (Verbund, Reibung) -> ausgelassen.
        cache_key (mit Zwischenspeicher): Kennung der Randknoten; die lastunabhängige Suche (nächster Oberflächenpunkt,
        Normale, Flächenmasken) wird je Netz und Randbedingungsflächen einmal gemacht, nur die Druckwerte der Druckflächen
        und der Kontaktzustand werden je Rechnung neu eingesetzt.
        faktor (Lastschritte, L2a): Funktion bc → Faktor des laufenden Schritts; der Druck einer Druckfläche ist Wert × Faktor.
        """
        import pyvista as pv
        nb = len(bnodes)
        srel = np.zeros((nb, 3), dtype=np.float32)
        sn = np.zeros((nb, 3), dtype=np.float32)
        smode = np.zeros(nb, dtype=np.int32)
        sp = np.zeros(nb, dtype=np.float32)
        meshes = self.cad_parts_meshes if (self.multi and self.cad_parts_meshes) else None
        if meshes is None:
            src = self.cad_mesh if self.cad_mesh is not None else self.cad_parts_meshes
            if src is None or (isinstance(src, (list, tuple)) and len(src) == 0):
                return srel, sn, smode, sp                # ohne CAD-Oberfläche: nur Patch-Rückgewinnung
            meshes = [src]
            groups = [np.arange(nb)]
        else:
            groups = [np.where(node_part[bnodes] == p)[0] for p in range(len(meshes))]
        hmax = float(np.max(self.h))
        tol = 0.25 * hmax + 1e-9
        surfs = [_merged_cad_surface(m) for m in meshes]
        bc_meshes = []
        bc_digests = []
        for bc in self.bcs:
            fm = bc.get("face_mesh")
            if fm is None or bc.get("type") == "gravity":
                continue
            bc_digests.append(self._face_digest(bc))
            fm = fm if isinstance(fm, pv.PolyData) else fm.extract_surface()
            p_val = None
            if bc["type"] == "force" and self._art(bc) == Art.DRUCK:
                try:
                    p_val = float(bc["value"])
                except (TypeError, ValueError):
                    p_val = None
                if p_val is not None and faktor is not None:
                    p_val *= faktor(bc)
            parts = self._bc_parts(bc) if self.multi else None
            bc_meshes.append((fm, p_val, parts))
        cpts = self._contact_surface_points(contact)
        sc_ = getattr(self, "_scache", None)
        store = None
        if sc_ is not None and cache_key is not None:
            # Schlüssel: Randknoten, Voxelgröße, Flächennetze (Prüfsumme), ob Druckfläche (Wert egal), Bauteile
            skey = (cache_key, hmax, tuple((dg_, m_[1] is None, tuple(m_[2]) if m_[2] is not None else None)
                                           for dg_, m_ in zip(bc_digests, bc_meshes)))
            if sc_.get("sc_key") != skey:
                sc_["sc_key"] = skey
                sc_["sc"] = {}
            store = sc_["sc"]
        for p, idx in enumerate(groups):
            if len(idx) == 0:
                continue
            hit = store.get(p) if store is not None else None
            if hit is not None:
                if hit == "leer":
                    continue
                sel, srel_s, sn_s, tri_of, ons, ntri = hit
                tri_p = np.zeros(ntri)
                for bi, on in ons:                        # Druckwerte der Druckflächen in der Reihenfolge der Randbedingungen
                    tri_p[on] = -bc_meshes[bi][1]
                srel[sel] = srel_s
                sn[sel] = sn_s
                sp[sel] = tri_p[tri_of]
                smode[sel] = 1
                continue
            surf = surfs[p]
            tri = surf.faces.reshape(-1, 4)[:, 1:]
            ct = np.asarray(surf.points, dtype=np.float64)[tri].mean(axis=1)
            known = np.ones(len(tri), dtype=bool)
            tri_p = np.zeros(len(tri))
            ons = []
            for bi, (fm, p_val, parts) in enumerate(bc_meshes):
                if parts is not None and p not in parts:
                    continue
                on = points_distance_to_mesh(fm, ct) < tol
                if p_val is None:
                    known &= ~on
                else:
                    tri_p[on] = -p_val
                    ons.append((bi, on))
            if self.multi and len(surfs) > 1:
                for o, so in enumerate(surfs):            # Kontaktzone: Oberfläche berührt ein anderes Bauteil
                    if o != p:
                        known &= points_distance_to_mesh(so, ct) > 0.5 * hmax
            kid = np.where(known)[0]
            if len(kid) == 0:
                if store is not None:
                    store[p] = "leer"
                continue
            mesh = wp.Mesh(points=wp.array(np.asarray(surf.points, dtype=np.float32), dtype=wp.vec3),
                           indices=wp.array(tri[kid].ravel().astype(np.int32), dtype=wp.int32))
            q = wp.array(pts64[bnodes[idx]].astype(np.float32), dtype=wp.vec3)
            out_p = wp.zeros(len(idx), dtype=wp.vec3)
            out_n = wp.zeros(len(idx), dtype=wp.vec3)
            out_f = wp.zeros(len(idx), dtype=wp.int32)
            found = wp.zeros(len(idx), dtype=wp.int32)
            wp.launch(closest_surface_point_kernel, dim=len(idx),
                      inputs=[mesh.id, q, 1.5 * hmax, out_p, out_n, out_f, found])
            xs = out_p.numpy().astype(np.float64)
            n = out_n.numpy().astype(np.float64)
            ok = found.numpy().astype(bool)
            # Normale nach außen: Probe in Richtung n darf nicht im Bauteil liegen
            d = 0.25 * hmax
            front_in = points_inside_cad(surf, xs + d * n)
            back_in = points_inside_cad(surf, xs - d * n)
            n[front_in & ~back_in] *= -1.0
            ok &= front_in != back_in                     # eindeutig orientiert (sonst z. B. sehr dünne Wand)
            sel = idx[ok]
            srel[sel] = ((xs[ok] - pts64[bnodes[sel]]) / self.h).astype(np.float32)
            sn[sel] = n[ok].astype(np.float32)
            tri_of = kid[out_f.numpy()[ok]]
            sp[sel] = tri_p[tri_of]
            smode[sel] = 1
            if store is not None:
                store[p] = (sel, srel[sel].copy(), sn[sel].copy(), tri_of, ons, len(tri))
        # Kontaktflächen nach dem ZUSTAND der Kontaktlösung (ab v3.7.1), je Randknoten aus den Kontaktpunkten: liegt
        # ein Kontaktpunkt des eigenen Bauteils höchstens so nah wie die gefundene Oberfläche (+ 0,5 Voxel, Punkte im
        # Abstand 0,5 Voxel), gilt seine Bedingung – geschlossen ohne Schub: sigma_n = -p, offen: frei, geschlossen mit
        # Schub: keine. Bis v3.7.0 wurden Kontaktflächen nur nach dem UNVERFORMTEN Abstand (< 0,5 Voxel) ausgelassen;
        # in K4 galt so die Blockoberseite (2 große CAD-Dreiecke) in der Kontaktzone als frei (sigma_zz = 0 statt -p)
        # und der Zylinder ab x = 1,3 mm (Kontakt bis b = 2 mm) – Sprung entlang der Voxelschichten (Treppenstufen).
        if cpts is not None:
            for p, idx in enumerate(groups):
                if len(idx) == 0 or p not in cpts:
                    continue
                tree, X, Nn, pr_, kn_ = cpts[p]
                q = pts64[bnodes[idx]]
                dist, nbr = tree.query(q, k=4, distance_upper_bound=1.5 * hmax)
                d_reg = np.where(smode[idx] == 1, np.linalg.norm(srel[idx] * self.h, axis=1), np.inf)
                hit = np.isfinite(dist[:, 0]) & (dist[:, 0] <= d_reg + 0.5 * hmax)
                if not hit.any():
                    continue
                d_, n_ = dist[hit], nbr[hit]
                ok_ = np.isfinite(d_)
                w_ = np.where(ok_, 1.0 / np.maximum(np.where(ok_, d_, 1.0), 1e-3 * hmax), 0.0)
                n_ = np.where(ok_, n_, 0)
                p_node = (w_ * pr_[n_]).sum(axis=1) / w_.sum(axis=1)
                first = n_[:, 0]
                j = idx[hit]
                srel[j] = ((X[first] - q[hit]) / self.h).astype(np.float32)
                sn[j] = Nn[first].astype(np.float32)
                sp[j] = (-p_node).astype(np.float32)
                smode[j] = np.where(kn_[first] == 1, 1, 0).astype(np.int32)
        return srel, sn, smode, sp

    @staticmethod
    def _kontakt_haelt_pruefen(cm, teile, lasten, ip, wer, SK):
        """RK2 (KT2-Rest): Gruppe ohne eigene Lagerung, nur über ebenen Kontakt (reibungsfrei/Reibung) gehalten –
        hält der Kontakt die äußere Last je Lastschritt überhaupt? Wie Exact (praezise.rechnung.reibung_ursache, gleiche
        Bewertung und Meldung starrkoerper.kontakt_haelt_nicht): Abbruch vor der Rechnung statt ~90 s Kontaktiteration bis
        „nicht ausreichend gehalten“. Druckrichtung je Kopplungspunkt: +n auf die Seite s (slave), −n auf die Gegenseite.
        Nicht entscheidbar (kein Abbruch): Verbund/ohne Abheben, großes Gleiten, gekrümmte oder mehrere Richtungen."""
        pd_ = np.asarray(getattr(cm, "c_pdef", np.zeros(0)), dtype=np.int64)
        if not len(pd_) or not cm.defs:
            return
        sl_ = np.array([int(d["slave"]) for d in cm.defs], dtype=np.int64)[pd_]
        ms_ = np.array([int(d["master"]) for d in cm.defs], dtype=np.int64)[pd_]
        in_s = np.isin(sl_, list(teile))
        sel = in_s ^ np.isin(ms_, list(teile))
        if not sel.any():
            return
        dfs = [int(i) for i in np.unique(pd_[sel])]
        if any(cm.defs[i].get("type") not in ("frictionless", "frictional") for i in dfs):
            return
        if set(dfs) & set(getattr(cm, "_gm", {}) or {}):
            return
        n_ = np.where(in_s[sel][:, None], cm.c_n[sel], -np.asarray(cm.c_n)[sel])
        mu_ = max(float(cm.defs[i].get("mu", 0.0) or 0.0) if cm.defs[i].get("type") == "frictional" else 0.0 for i in dfs)
        for k_, f_ in enumerate(lasten):
            F_ = np.asarray(f_, dtype=np.float64).reshape(-1, 3)[ip].sum(axis=0)
            geh = SK.kontakt_haelt_nicht(F_, n_, mu_, wer)
            if geh:
                schritt_ = f" (Lastschritt {k_ + 1})" if len(lasten) > 1 else ""
                raise ValueError("\n".join([geh[0] + schritt_, "Ursache: " + geh[1], "Abhilfe: " + geh[2],
                                            "Die Rechnung wurde nicht gestartet (kein Gleichgewicht möglich)."]))

    @staticmethod
    def _bc_label(bc):
        """Lesbare Bezeichnung einer Randbedingung für Meldungen."""
        art = {"force": "Kraft", "support": "Lager", "displacement": "Verschiebung", "gravity": "Schwerkraft",
               "temperature": "Temperatur", "thermal": "Wärme"}.get(
            bc.get("type"), str(bc.get("type")))
        sub = bc.get("subtype")
        name = bc.get("name") or bc.get("label") or bc.get("hash")
        return art + (f" [{sub}]" if sub else "") + (f" „{name}“" if name else "")

    def _warn(self, level, title, text, bc=None):
        """Modellwarnung sammeln (zusätzlich zur Konsole). Je Randbedingung und Titel nur einmal."""
        ident = (id(bc) if bc is not None else None, title)
        if any(w.get("_id") == ident for w in self.model_warnings):
            return
        from src.zahlformat import komma                     # BF3 (N151): Dezimalkomma in allen Warn- und Hinweistexten
        title, text = komma(title), komma(text)
        self.model_warnings.append({"level": level, "title": title, "text": text,
                                    "bc_key": bc.get("key") if bc is not None else None, "_id": ident})

    def _hinweis_e_von_t(self, felder, node_part):
        """TW1 (N18, Doku 60 § 4.10): Rapid rechnet mit EINEM E je Bauteil (Datensatz der gewählten Werkstofftemperatur, Standard
        23 °C); Exact nimmt E(T) je Element aus den Datensätzen je Temperatur. Hat ein Bauteil Datensätze je Temperatur und weicht E
        bei der berechneten mittleren Bauteiltemperatur um mehr als 5 % von dem gerechneten E ab, gibt es eine Modellwarnung."""
        try:
            from src.materials import datensatz
        except ImportError:                                       # pragma: no cover
            from materials import datensatz
        T = np.asarray(felder.get("nodal_temperature"), dtype=float) if felder.get("nodal_temperature") is not None else None
        if T is None:
            return
        npart = np.asarray(node_part)
        namen = list(getattr(self, "waerme_namen", None) or [])
        for p, m in enumerate(self.part_mats):
            daten = m.get("temperatur_daten")
            if not daten or len({float(d.get("T", 23.0)) for d in daten}) < 2:
                continue
            sel = (npart == p) & np.isfinite(T)
            if not np.any(sel):
                continue
            t_m = float(T[sel].mean())
            try:
                e_t = datensatz({"temperatur_daten": daten, "E": m["E"]}, t_m, m.get("zustand")).get("E")
            except (KeyError, ValueError, TypeError):
                continue
            if not e_t or float(m["E"]) <= 0.0:
                continue
            ab = 100.0 * (float(e_t) / float(m["E"]) - 1.0)
            if abs(ab) <= 5.0:
                continue
            name = namen[p] if 0 <= p < len(namen) and namen[p] else f"Bauteil {p + 1}"
            self._warn("warnung", f"Rapid ohne E(T): {name}",
                       f"„{name}“: Rapid rechnet mit E = {float(m['E']):g} MPa (Werkstofftemperatur). Bei der berechneten mittleren "
                       f"Temperatur von {t_m:.0f} °C liegt E laut Werkstoffdaten bei {float(e_t):g} MPa ({ab:+.0f} %) – Verformungen "
                       f"fallen in Rapid um etwa {abs(ab):.0f} % "
                       f"{'zu klein' if ab < 0 else 'zu groß'} aus. Abhilfe: Modus Exact (rechnet E(T) je Element) oder im "
                       "Werkstoff die Temperatur des Datensatzes wählen, bei der das Bauteil arbeitet.")

    def _bc_float(self, bc, was="Wert"):
        """Zahl aus bc["value"]; ungültig → ValueError mit Bezeichnung der Randbedingung (kein stiller Standardwert)."""
        try:
            v = float(bc["value"])
        except (TypeError, ValueError, KeyError):
            v = float("nan")
        if not np.isfinite(v):
            raise ValueError(f"Ungültiger {was} „{bc.get('value')}“ bei {self._bc_label(bc)} – keine endliche Zahl. "
                             "Bitte die Eingabe korrigieren.")
        return v

    def _bc_vec3(self, bc, key="value", was="Vektor", default=None):
        """3-Vektor aus bc[key]; ungültig → ValueError mit Bezeichnung der Randbedingung."""
        raw = bc.get(key)
        if default is not None and (raw is None or (hasattr(raw, "__len__") and len(raw) == 0)):
            raw = default
        try:
            v = np.asarray(raw, dtype=np.float64).ravel()
        except (TypeError, ValueError):
            v = np.full(3, np.nan)
        if v.shape != (3,) or not np.all(np.isfinite(v)):
            raise ValueError(f"Ungültiger {was} „{raw}“ bei {self._bc_label(bc)} – erwartet drei endliche Zahlen (x, y, z).")
        return v

    def _bc_vec3_frei(self, bc, key="value", was="Vektor"):
        """Wie _bc_vec3, aber None-Komponenten gelten als „frei“ (vorgegebene Verschiebung nur in den übrigen Achsen).
        Rückgabe (Vektor mit 0 an freien Stellen, Maske frei). Alle drei frei → ValueError."""
        raw = bc.get(key)
        try:
            frei = np.array([c is None for c in raw], dtype=bool)
            v = np.asarray([0.0 if c is None else c for c in raw], dtype=np.float64).ravel()
        except (TypeError, ValueError):
            frei = np.zeros(3, dtype=bool)
            v = np.full(3, np.nan)
        if v.shape != (3,) or frei.shape != (3,) or not np.all(np.isfinite(v)) or frei.all():
            raise ValueError(f"Ungültiger {was} „{raw}“ bei {self._bc_label(bc)} – erwartet Zahlen (x, y, z), "
                             "höchstens zwei Komponenten dürfen leer (frei) sein.")
        return v, frei

    def _surface_traction_consistent(self, bc, traction_fn, orient=True, with_points=False):
        """Konsistenter Lastvektor (n_knoten, 3): je Flächendreieck Kraft traction_fn(normale, fläche) auf die 8 Knoten
        der Zelle, die den Schwerpunkt enthält, gewichtet mit den Ansatzfunktionen dort (Summe exakt).
        with_points=True: traction_fn(normale, fläche, schwerpunkte) – für Lasten mit Hebelarm (Drehmoment)."""
        try:
            from src.physics.field_mapping import VoxelFieldMapper
        except ImportError:
            from physics.field_mapping import VoxelFieldMapper
        if getattr(self, "_load_mapper", None) is None:
            self._load_mapper = VoxelFieldMapper(self.voxel_mesh)
        m = self._load_mapper
        c, n, a = self._surface_triangles(bc, orient)
        parts = self._bc_parts(bc) if self.multi else None
        cell, loc, dist = m.locate(c, parts[0] if parts and len(parts) == 1 else None)
        # nur Flächenpunkte am Bauteil (die BC-Fläche kann größer sein, z. B. Hilfsflächen in Tests); die Last wird auf
        # diese verteilt (traction_fn bekommt nur deren Flächen) -> Resultierende exakt
        ok = (cell >= 0) & (dist <= 0.6 * float(np.max(self.h)))
        if not np.any(ok):
            print("Warnung: Lastfläche liegt nicht am Voxelnetz – Last ignoriert")
            self._warn("warnung", "Last ignoriert",
                       f"{self._bc_label(bc)}: Die Lastfläche liegt nicht am Voxelnetz – die Last wurde nicht aufgebracht.", bc)
            return np.zeros((self.voxel_mesh.n_points, 3)), 0.0
        n, a, cell, loc = n[ok], a[ok], cell[ok], loc[ok]
        f_tri = traction_fn(n, a, c[ok]) if with_points else traction_fn(n, a)
        f = np.zeros((self.voxel_mesh.n_points, 3))
        x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
        nodes = m.cells[cell]                                    # VTK_VOXEL: Ecke = x + 2y + 4z
        for k in range(8):
            w = (x if k & 1 else 1 - x) * (y if k & 2 else 1 - y) * (z if k & 4 else 1 - z)
            np.add.at(f, nodes[:, k], w[:, None] * f_tri)
        return f, float(a.sum())

    def _support_rows(self, bc, cells, sliding, dirs_fn=None, bedding=None, orient=False):
        """Federzeilen eines Lagers an Punkten der echten Fläche: (nodes (R, 16), w (R, 16, 3), elems (R, 2), k (R,)).
        Fest: 3 Zeilen je Punkt (x, y, z); gleitend: 1 Zeile entlang der Flächennormale; dirs_fn(Punkte) -> Liste von
        Richtungsfeldern (Zylinderlager: radial/tangential/axial je Punkt). Seite B der Zeile (Knoten
        8..15) ist dieselbe Zelle mit Gewicht 0 (gleiches Format wie die Kontaktzeilen)."""
        try:
            from src.physics.field_mapping import VoxelFieldMapper
        except ImportError:
            from physics.field_mapping import VoxelFieldMapper
        if getattr(self, "_load_mapper", None) is None:
            self._load_mapper = VoxelFieldMapper(self.voxel_mesh)
        m = self._load_mapper
        # Flächenstücke ≤ 1 Voxel genügen (je Zelle ohnehin zusammengefasst; 0,5 Voxel kostete Messhalterung +2 s)
        # orient=True (LG1): Außennormale – nur für eine Wegvorgabe senkrecht zur Fläche mit Wert ≠ 0 (Vorzeichen zählt)
        c, n, a = self._surface_triangles(bc, orient=orient, edge=1.0)
        parts = self._bc_parts(bc) if self.multi else None
        cell, loc, dist = m.locate(c, parts[0] if parts and len(parts) == 1 else None)
        ok = (cell >= 0) & (dist <= 0.6 * float(np.max(self.h)))
        c, n, a, cell, loc = c[ok], n[ok], a[ok], cell[ok], loc[ok]
        if len(cell) == 0:
            return None
        # locate liefert die Position im Mapper (CPU-Weg: nach Schlüsseln sortiert) – Zellnummer des Netzes über cell_ids
        # (RK1: im CPU-Ersatzweg wirkten die Lagerfedern sonst an falschen Zellen; GPU-Weg: Identität)
        cell = np.asarray(m.cell_ids)[cell]
        # ein Federpunkt je Zelle (flächengewichteter Schwerpunkt der Flächenstücke, Summe der Fläche, mittlere Normale)
        uc, inv = np.unique(cell, return_inverse=True)
        inv = inv.ravel()
        A_ = np.bincount(inv, weights=a)
        loc = np.stack([np.bincount(inv, weights=a * loc[:, k]) for k in range(3)], axis=1) / A_[:, None]
        cw = np.stack([np.bincount(inv, weights=a * c[:, k]) for k in range(3)], axis=1) / A_[:, None]
        n = np.stack([np.bincount(inv, weights=a * n[:, k]) for k in range(3)], axis=1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
        cell, a = uc, A_
        # Gewichte je HEXA8-Knoten der Zelle (Reihenfolge wie cells: (0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),...)
        off = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])
        N = np.ones((len(cell), 8))
        for j in range(8):
            for ax in range(3):
                N[:, j] *= np.where(off[j, ax] == 1, loc[:, ax], 1.0 - loc[:, ax])
        E_c = np.array([m_["E"] for m_ in self.part_mats])[self.cell_part[cell]]
        k_pt = SUPPORT_ALPHA * E_c * a / float(np.min(self.h))
        if bedding is not None:                       # elastische Bettung: k = c·A (c in N/mm³), physikalisch nachgiebig
            k_pt = float(bedding) * a
        if dirs_fn is not None:
            dirs = dirs_fn(cw)
        else:
            dirs = [n] if sliding else [np.tile(e, (len(cell), 1)) for e in np.eye(3)]
        nodes, w, elems, k = [], [], [], []
        for d in dirs:
            ww = np.zeros((len(cell), 16, 3))
            ww[:, :8, :] = N[:, :, None] * d[:, None, :]
            nodes.append(np.concatenate([cells[cell], cells[cell]], axis=1))
            w.append(ww)
            elems.append(np.stack([cell, cell], axis=1))
            k.append(k_pt)
        return np.concatenate(nodes), np.concatenate(w), np.concatenate(elems), np.concatenate(k)

    def _weg_mischverfahren(self, bc, cells, dists, node_indices, n_schritte, dirs_fn, soll, orient, support_rows,
                            support_row_nodes, f_cpu, weg_soll):
        """LG1: Wegvorgabe (Verschiebung Vektor/Normal) wie das Lager „Fest“ bzw. „Gleitend“ – liegen die Knoten
        nicht auf der Fläche (schräg/gekrümmt, < 90 % näher als 0,05 Voxel), Federzeilen an der echten Fläche mit Sollwert s
        (Energie ½k(wᵀu − s)², also Kraft k·s·w zusätzlich in f; folgt dem Faktor je Lastschritt wie die übrige Last) und exakte
        Sperre nur der Knoten außerhalb des Materials. Bis v5.3.43 wurden alle Knoten bis 0,6 Voxel gesperrt (Lasche, Bohrung:
        u −0,66 %, σ_max −5,7 % gegen „Fest“). dirs_fn wie _support_rows (None = Flächennormale), soll je Richtung.
        Rückgabe: die exakt zu sperrenden Knoten (alle, wenn das Mischverfahren nicht greift: Knoten auf der Fläche, ohne
        CAD-Oberfläche, „frei“ in einem Lastschritt – dort wechselt die Sperrung je Schritt)."""
        if not len(node_indices):
            return node_indices
        on_face = float(np.mean(dists[node_indices] < 0.05 * float(np.min(self.h))))
        has_cad = self.cad_mesh is not None or bool(self.cad_parts_meshes)
        if on_face >= 0.9 or not has_cad:
            return node_indices
        if any(schritt_frei(bc, k_) for k_ in range(1, n_schritte + 1)):
            print(f"    -> {self._bc_label(bc)}: „frei“ in einem Lastschritt – Knoten bis 0,6 Voxel gesperrt (kein Mischverfahren)")
            return node_indices
        rows = self._support_rows(bc, cells, sliding=dirs_fn is None, dirs_fn=dirs_fn, orient=orient)
        if rows is None:
            return node_indices
        rn, rw, _re, rk = rows
        s = np.repeat(np.asarray(soll, dtype=np.float64), len(rk) // len(soll))       # Zeilen je Richtung blockweise
        support_rows.append(rows)
        support_row_nodes[np.unique(rn[:, :8])] = True
        if np.any(s != 0.0):
            fz = np.zeros((len(dists), 3), dtype=np.float64)
            np.add.at(fz, rn.ravel(), ((rk * s)[:, None, None] * rw).reshape(-1, 3))
            f_cpu.reshape(-1, 3)[:] += fz
            iz = np.where(np.any(fz != 0.0, axis=1))[0]
            fz = (iz, fz[iz])
        else:
            fz = None
        weg_soll.append({"bc": bc, "rows": len(support_rows) - 1, "s": s, "f": fz})
        cad_src = self.cad_mesh if self.cad_mesh is not None else self.cad_parts_meshes
        parts_ = self._bc_parts(bc) if self.multi else None
        if parts_ and self.cad_parts_meshes:
            cad_src = [self.cad_parts_meshes[p_] for p_ in parts_]
        pts_ = self.voxel_mesh.points[node_indices]
        inside = points_inside_cad(cad_src, pts_)
        on_surf = points_distance_to_mesh(_merged_cad_surface(cad_src), pts_) < 1e-3 * float(np.min(self.h))
        out = node_indices[~inside | on_surf]
        print(f"    -> Wegvorgabe an der echten Fläche: {len(rk)} Federzeilen ({100 * on_face:.0f} % der Knoten auf der "
              f"Fläche), {len(out)} Knoten außerhalb exakt gesperrt")
        return out

    def _voll_gesperrt(self, bc):
        """LG1: Randbedingung sperrt alle drei Verschiebungen (Fest, Scharnier, Zylinder radial+tangential+axial, Verschiebung
        Vektor ohne freie Komponente und ohne „frei“ in einem Lastschritt) – dort ist die tangentiale Dehnung an der Fläche 0
        und die Spannung aus der Lagerreaktion gilt (σ_tt = ν/(1−ν)·σ_nn, _support_reaction_stresses)."""
        typ = bc.get("type")
        if typ == "support":
            art = self._art(bc)
            if art in LAGER_FEST:
                return True
            if art == Art.ZYLINDER:
                lock = bc.get("cyl_lock")
                return set(self.CYL_DEFAULT_LOCK if lock is None else lock) >= set(self.CYL_DIRS)
            return False
        if typ == "displacement" and not callable(bc.get("u_field")) and isinstance(bc.get("value"), list):
            return (len(bc["value"]) == 3 and all(c is not None for c in bc["value"])
                    and not any(schritt_frei(bc, k_) for k_ in range(1, schrittzahl(self.bcs) + 1)))
        return False

    def _stage(self, name):
        if self.progress is not None:
            self.progress.stage(name)

    # ---------------------------------------------------------------------------------
    # Zwischenspeicher für mehrere Rechnungen auf demselben Modell (Lastfälle, Topologie; Doku 44 § 8.3)
    # ---------------------------------------------------------------------------------
    _CACHE_SKIP_KEYS = frozenset(("faces", "face_entries", "face_mesh", "key", "display", "active", "load_cases",
                                  "load_case", "name", "label", "schritt", "schritte"))

    @staticmethod
    def _freeze(v):
        """Hashbare, inhaltsgleiche Darstellung eines Wertes (Zahlen, Texte, Listen, Felder); sonst Objekt-Identität."""
        import hashlib
        if v is None or isinstance(v, (str, bool, int, float)):
            return v
        if isinstance(v, (list, tuple)):
            return tuple(WarpSolver._freeze(x) for x in v)
        if isinstance(v, dict):
            return tuple(sorted((str(k), WarpSolver._freeze(x)) for k, x in v.items()))
        if isinstance(v, np.ndarray):
            return ("nd", v.shape, str(v.dtype), hashlib.md5(np.ascontiguousarray(v).tobytes()).hexdigest())
        return ("obj", type(v).__name__, id(v))

    def _face_digest(self, bc):
        """Prüfsumme des Flächennetzes einer Randbedingung (je Randbedingung einmal)."""
        import hashlib
        memo = self.__dict__.setdefault("_face_digest_memo", {})
        k = id(bc)
        if k not in memo:
            fm = bc.get("face_mesh")
            h = hashlib.md5()
            if fm is not None:
                h.update(np.ascontiguousarray(np.asarray(fm.points, dtype=np.float64)).tobytes())
                h.update(str(getattr(fm, "n_cells", 0)).encode())
                # Zellenfolge/Umlaufsinn gehören dazu: gleiche Punkte, aber umgedrehte Dreiecke ergeben andere Normalen
                # (sonst bediente der Zwischenspeicher die Außenorientierungsprobe mit den alten Normalen, keine Warnung)
                cells = fm.faces if hasattr(fm, "faces") else getattr(fm, "cells", None)
                if cells is not None:
                    h.update(np.ascontiguousarray(np.asarray(cells, dtype=np.int64)).tobytes())
            memo[k] = h.hexdigest()
        return memo[k]

    def _support_key(self, bc):
        """Schlüssel eines Lagers für den Zwischenspeicher: alle Eigenschaften außer den schweren CAD-Objekten und
        den Lastfall-Angaben, dazu die Prüfsumme des Flächennetzes."""
        items = [(k, self._freeze(v)) for k, v in sorted(bc.items()) if k not in self._CACHE_SKIP_KEYS]
        return (tuple(items), self._face_digest(bc))

    def _setup_begin(self):
        """Zwischenspeicher dieser Rechnung (dict) oder None. Gilt nur für dasselbe Netz, dieselben Werkstoffe,
        Voxelgrößen, Bauteilnetze und Kontaktdefinitionen; ändert sich etwas davon, wird der Speicher geleert."""
        cache = self.setup_cache
        if cache is None:
            return None
        try:
            from src.physics.contact import kontakte_signatur
        except ImportError:
            from physics.contact import kontakte_signatur
        vm = self.voxel_mesh
        cm = self.cad_mesh
        cad_id = tuple(id(m) for m in cm) if isinstance(cm, (list, tuple)) else id(cm)   # Liste: je Aufruf neu angelegt
        sig = (id(vm), int(vm.n_points), int(vm.n_cells), tuple(tuple(sorted(m.items())) for m in self.part_mats),
               tuple(float(x) for x in self.h), cad_id, tuple(id(m) for m in self.cad_parts_meshes),
               kontakte_signatur(self.contacts), bool(self.use_cut_cells))
        if cache.get("sig") != sig:
            cache.clear()
            cache["sig"] = sig
            cache["supports"] = {}
            cache["tri"] = {}
        return cache

    def _density_classes(self, elem_mat, node_mat, cell_to_custom_idx, Ke_custom):
        """Topologieoptimierung (SIMP): Dichte je Voxel auf TOPO_LEVELS Stufen gerundet; je Werkstoff und Stufe eine
        Klasse mit E = E_MIN·E0 + ρ^p·(1 − E_MIN)·E0 (Ke, C, E; ν bleibt). Elemente → Klasse ihrer Stufe, Knoten → volle
        Klasse (Knotenspannungen des vollen Werkstoffs). Randzellen: je (Muster, Stufe) eine skalierte Matrix; die
        Zusatzmoden (R, Ḡ) hängen nicht vom Faktor ab."""
        L = TOPO_LEVELS
        lv = np.clip(np.rint(self.elem_density * (L - 1)), 0, L - 1).astype(np.int64)
        s_lv = TOPO_EMIN + (1.0 - TOPO_EMIN) * (np.arange(L) / (L - 1)) ** TOPO_PENALTY
        nb = len(self.Ke_std_np)
        self.Ke_std_np = (self.Ke_std_np[:, None] * s_lv[None, :, None, None]).reshape(nb * L, 24, 24)
        self.Ke_gpu = wp.array(self.Ke_std_np, dtype=wp.float64)
        self.C_np = (self.C_np[:, None] * s_lv[None, :, None, None]).reshape((nb * L,) + self.C_np.shape[1:])
        self.C_gpu = wp.array(self.C_np.astype(np.float32), dtype=wp.float32)
        self.mat_E = (self.mat_E[:, None] * s_lv[None, :]).ravel()
        self.mat_nu = np.repeat(self.mat_nu, L)
        self.n_levels = L
        self.density_level = lv
        elem_mat = (elem_mat.astype(np.int64) * L + lv).astype(np.int32)
        node_mat = (node_mat.astype(np.int64) * L + L - 1).astype(np.int32)
        cut = cell_to_custom_idx >= 0
        if cut.any():
            key = cell_to_custom_idx[cut].astype(np.int64) * L + lv[cut]
            ukey, inv = np.unique(key, return_inverse=True)
            pat, plv = ukey // L, ukey % L
            Ke_custom = Ke_custom[pat] * s_lv[plv][:, None, None]
            self.R_custom = self.R_custom[pat]
            self.Gbar_custom = self.Gbar_custom[pat]
            cell_to_custom_idx = cell_to_custom_idx.copy()
            cell_to_custom_idx[cut] = inv.astype(np.int32)
        return elem_mat, node_mat, cell_to_custom_idx, Ke_custom

    def _topo_schrumpfen(self, rec, f_cpu, support_rows, cells):
        """Topologie, Fläche darf schrumpfen (ab v4.2.16, PT3; Option je Randbedingung bc["schrumpfen"], Doku 39):
        Last – Knotenkräfte F0 dieser Randbedingung mit dem Knotengewicht w (Mittel von ρ^p der Nachbarzellen) gewichtet
        und so skaliert, dass die Resultierende R0 bleibt: f = s·w·F0, s = |R0|² / Σ w (R0·F0). Lager – Federzeilen an der
        echten Fläche mit der Dichte ihrer Zelle wie das Material (E_MIN + (1 − E_MIN)·ρ^p); gesperrte Knoten wirken ohnehin
        nur über die (dichteabhängigen) Nachbarzellen. Daten für die Empfindlichkeiten in self.topo_lasten / topo_federn."""
        bc, f_alt, n_sr0 = rec
        rho = np.asarray(self.elem_density, dtype=np.float64)
        if bc["type"] == "force" and f_alt is not None:
            F = f_cpu.reshape(-1, 3)
            dF = F - f_alt.reshape(-1, 3)
            idx = np.where(np.abs(dF).sum(axis=1) > 0)[0]
            if not len(idx):
                return
            F0 = dF[idx]
            R0 = F0.sum(axis=0)
            if float(R0 @ R0) <= (1e-9 * float(np.abs(F0).sum())) ** 2:
                self._warn("hinweis", "Lastfläche bleibt voll",
                           f"{self._bc_label(bc)}: Die Last hat keine Resultierende (z. B. Drehmoment) – „Fläche darf "
                           "schrumpfen“ wirkt hier nicht, die Last bleibt auf der ganzen Fläche.", bc)
                return
            if getattr(self, "_topo_wknoten", None) is None:
                cnt = np.bincount(cells.ravel(), minlength=len(F))
                # Gewicht ρ^p wie die Steifigkeit: mit ρ (linear) trugen graue Zellen der Lastfläche zu viel Last, an der
                # Form blieben dünne belastete Splitter (Kragträger: Kontrollrechnung 1,32 statt 0,28 mm, Doku 33)
                q_ = TOPO_PENALTY
                sm = np.bincount(cells.ravel(), weights=np.repeat(rho ** q_, 8), minlength=len(F))
                self._topo_wknoten = (sm / np.maximum(cnt, 1), cnt, q_)
            w = self._topo_wknoten[0][idx]
            a = F0 @ R0
            D = max(float(np.sum(w * a)), 1e-30 * float(R0 @ R0))
            s = float(R0 @ R0) / D
            F[idx] += (s * w - 1.0)[:, None] * F0
            self.topo_lasten.append({"idx": idx, "F0": F0, "w": w, "s": s, "R0": R0, "D": D})
            print(f"    -> Fläche darf schrumpfen: Last auf {len(idx)} Knoten nach Dichte verteilt (Resultierende "
                  f"{np.round(F[idx].sum(axis=0), 3)} N, Faktor {s:.3g})")
        elif bc["type"] == "support":
            for i in range(n_sr0, len(support_rows)):
                nodes_, w_, el_, k_ = support_rows[i]
                ce = el_[:, 0]
                support_rows[i] = (nodes_, w_, el_, k_ * (TOPO_EMIN + (1.0 - TOPO_EMIN) * rho[ce] ** TOPO_PENALTY))
                self.topo_federn.append({"nodes": nodes_, "w": w_, "cell": ce, "k0": k_})

    def _cut_cells(self, cells, node_part):
        """Randzellen (Cut-Cells): je Innen/Außen-Muster eine Matrix. Baugruppe: je Bauteil gegen das eigene CAD-Netz
        mit dessen Werkstoff."""
        import pyvista as pv
        n_cells = len(cells)
        cell_to_custom_idx = np.full(n_cells, -1, dtype=np.int32)
        Ke_custom = np.zeros((0, 24, 24), dtype=np.float64)
        cell_volume_fraction = np.ones(n_cells, dtype=np.float64)
        cell_gp_mask = np.full(n_cells, (1 << 27) - 1, dtype=np.int32)  # alle 27 Integrationspunkte im Material
        self.R_custom = np.zeros((0, 9, 24)); self.Gbar_custom = np.zeros((0, 6, 9))
        self.cut_frac = None
        if pv.__version__ >= '0.43.0':
            surface = self.voxel_mesh.extract_surface(pass_cellid=True, algorithm='dataset_surface')
        else:
            surface = self.voxel_mesh.extract_surface(pass_cellid=True)
        if "vtkOriginalCellIds" not in surface.cell_data:
            return cell_to_custom_idx, Ke_custom, cell_volume_fraction, cell_gp_mask
        boundary_cell_ids = np.asarray(surface.cell_data["vtkOriginalCellIds"])
        # Zusätzlich: jede Zelle mit einem Eckknoten außerhalb der CAD-Geometrie ist geschnitten
        # (auch wenn sie nicht auf der Oberfläche des Voxelnetzes liegt, z.B. an konvexen Kanten)
        try:
            pts = self.voxel_mesh.points
            if self.multi and len(self.cad_parts_meshes) >= self.n_parts:
                corner_in = np.ones(len(pts), dtype=bool)
                for p in range(self.n_parts):
                    idx = np.where(node_part == p)[0]
                    if len(idx):
                        corner_in[idx] = points_inside_cad(self.cad_parts_meshes[p], pts[idx])
            else:
                corner_in = points_inside_cad(self.cad_mesh, pts)
            cut_by_corner = np.where(~np.all(corner_in[cells], axis=1))[0]
            boundary_cell_ids = np.concatenate([boundary_cell_ids, cut_by_corner])
        except Exception as e:
            print(f"Hinweis: Ecken-Test für Cut-Cells fehlgeschlagen ({e}), nutze nur Netz-Oberfläche.")
        ids = np.unique(boundary_cell_ids)
        groups = ([(p, ids[self.cell_part[ids] == p]) for p in range(self.n_parts)] if self.multi
                  else [(0, ids)])
        Ks, Rs, Gs, off = [], [], [], 0
        for p, ids_p in groups:
            if len(ids_p) == 0:
                continue
            m = self.part_mats[p]
            cad = (self.cad_parts_meshes[p] if self.multi and p < len(self.cad_parts_meshes) else self.cad_mesh)
            Ke_p, pat, vf, ins, R_p, Gb_p, fr_p = compute_cut_cell_matrices(m["E"], m["nu"], self.h, self.voxel_mesh, ids_p, cad)
            # Füllanteile je Prüfpunkt (Stufen 0…CUT_LEVELS) für die Vorspannlast der Schrauben – wie die Steifigkeit
            fi, ff = self.cut_frac if self.cut_frac is not None else (np.zeros(0, np.int64), np.zeros((0, 27), np.uint8))
            self.cut_frac = (np.concatenate([fi, ids_p]),
                             np.concatenate([ff, np.round(fr_p * CUT_LEVELS).astype(np.uint8)]))
            cell_to_custom_idx[ids_p] = pat + off
            cell_volume_fraction[ids_p] = vf
            bits = (ins.astype(np.int64) << np.arange(27, dtype=np.int64)).sum(axis=1)
            cell_gp_mask[ids_p] = bits.astype(np.int32)
            Ks.append(Ke_p); Rs.append(R_p); Gs.append(Gb_p)
            off += len(Ke_p)
        if Ks:
            Ke_custom = np.concatenate(Ks)
            self.R_custom = np.concatenate(Rs); self.Gbar_custom = np.concatenate(Gs)
        return cell_to_custom_idx, Ke_custom, cell_volume_fraction, cell_gp_mask

    def _gp_gewichte(self, sel, cell_gp_mask):
        """Gewicht je Integrationspunkt (M, 27) der Zellen sel wie in der Steifigkeit: 1 im Material, 0 außen, in Randzellen
        der Füllanteil (Stufen 0…CUT_LEVELS, v4.2.11). Für Vorspannlast und Wärmelast."""
        bits = ((cell_gp_mask[sel][:, None].astype(np.int64) >> np.arange(27)) & 1).astype(np.float64)
        if getattr(self, "cut_frac", None) is not None and len(self.cut_frac[0]) and len(sel):
            fi, ff = self.cut_frac
            ff = ff.astype(np.float64) / CUT_LEVELS
            order = np.argsort(fi)
            pos = np.searchsorted(fi[order], sel)
            pos = np.minimum(pos, len(fi) - 1)
            hit = fi[order][pos] == sel
            bits[hit] = ff[order][pos[hit]]
        return bits

    def _waermelast(self, dT_part, cells, cell_gp_mask, n_dof):
        """Wärmedehnung (W1, Doku 47): Anfangsdehnung ε0 = α·ΔT·I je Bauteil, σ = C(ε − ε0).
        Last f = ∫ Bᵀ C ε0 dV = s·∫ Bᵀ m dV mit s = E·α·ΔT/(1 − 2ν) (C ε0 = s·m, m = [1,1,1,0,0,0]) über dieselben 27
        Integrationspunkte und Füllanteile wie die Steifigkeit – so ist eine freie Dehnung u = α·ΔT·x exakt spannungsfrei
        (auch in Randzellen, samt deren Stabilisierung CUT_STAB·K_std). Die Zusatzmoden erhalten keine Last
        (∫(G − Ḡ) dV = 0 je Zelle).
        Rückgabe None (kein ΔT ≠ 0) oder {"f": Knotenlast, "s": s je Bauteil (MPa), "e0": α·ΔT je Bauteil}."""
        n_p = len(self.part_mats)
        s_p, e0_p = np.zeros(n_p), np.zeros(n_p)
        fehlt = []
        for p, dT in sorted(dT_part.items()):
            if dT == 0.0:
                continue
            m = self.part_mats[p]
            if m.get("alpha") is None:
                fehlt.append(p)
                continue
            e0_p[p] = m["alpha"] * dT
            s_p[p] = m["E"] * e0_p[p] / (1.0 - 2.0 * m["nu"])
        if fehlt:
            raise ValueError("Temperaturänderung gesetzt, aber kein Wärmeausdehnungskoeffizient α beim Werkstoff von "
                             + ", ".join(f"Bauteil {p + 1}" for p in fehlt) + " – α im Werkstoff angeben (1/K).")
        if not np.any(s_p):
            return None
        if self.elem_density is not None:
            raise ValueError("Wärmedehnung in der Topologieoptimierung wird nicht unterstützt – Temperaturänderung entfernen.")
        sel = np.where(s_p[self.cell_part] != 0.0)[0]
        B27b, _, W27b = get_gauss27_data(self.h)
        m6 = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
        Bm = (W27b / 8.0 * self.cell_volume)[:, None] * np.einsum('gij,i->gj', B27b, m6)     # (27, 24) je Punkt
        f_cell = np.tile(Bm.sum(axis=0), (len(sel), 1))                                        # volle Zelle
        part_ = cell_gp_mask[sel] != (1 << 27) - 1
        if getattr(self, "cut_frac", None) is not None and len(self.cut_frac[0]):
            part_ |= np.isin(sel, self.cut_frac[0])
        if np.any(part_):
            f_cell[part_] = self._gp_gewichte(sel[part_], cell_gp_mask) @ Bm + CUT_STAB * Bm.sum(axis=0)
        f_cell *= s_p[self.cell_part[sel]][:, None]
        f = np.zeros(n_dof, dtype=np.float64)
        nodes = cells[sel]
        for i in range(8):
            for d in range(3):
                f += np.bincount(nodes[:, i] * 3 + d, weights=f_cell[:, i * 3 + d], minlength=n_dof)
        for p in np.nonzero(s_p)[0]:
            print(f"Wärmedehnung: Bauteil {p + 1}: ΔT = {dT_part[p]:g} K, α = {self.part_mats[p]['alpha']:.3g} 1/K, "
                  f"ε0 = {e0_p[p]:.4g}, E·α·ΔT/(1−2ν) = {s_p[p]:.4g} MPa")
        return {"f": f, "s": s_p, "e0": e0_p, "dT": {int(p): float(dT_part[p]) for p in np.nonzero(s_p)[0]}}

    WAERME_BLOCK = 200_000                # TR2: Zellen je Block der Feldlast (Speicher ~100 MB je Block)

    def _waermelast_feld(self, dT_node, cells, cell_gp_mask, n_dof, node_part):
        """TR2 (Doku 47 „Temperaturfeld“): Wärmedehnung aus dem berechneten Temperaturfeld, ΔT je Knoten = T − T_Bezug.
        ε0 = α·ΔT(x)·I, an den 27 Integrationspunkten trilinear interpoliert: s_g = E·α/(1 − 2ν)·Σ N_i(g) ΔT_i und
        f = Σ_g w_g s_g Bᵀ_g m mit denselben Gewichten und Füllanteilen wie _waermelast (Randzellen + CUT_STAB) – für
        konstantes ΔT gleich _waermelast. Rückgabe None (Feld ≈ 0) oder wie _waermelast plus
        s_node/e0_node (je Knoten), s_cell (Zellmitte = Mittel der 8 Knoten) und feld {Bauteil: ΔT min/mittel/max};
        "s"/"e0" je Bauteil = Mittel über die Zellen (nur Schraubenkraft F_th), "dT" leer (ΔT je Bauteil bleibt Sonderfall)."""
        dT_node = np.asarray(dT_node, dtype=np.float64)
        n_p = len(self.part_mats)
        cpart = np.asarray(self.cell_part)
        dTc = dT_node[cells]                                                        # (n_zellen, 8)
        mx = np.zeros(n_p)
        np.maximum.at(mx, cpart, np.abs(dTc).max(axis=1))
        aktiv = mx > 1e-9
        if not aktiv.any():
            return None
        fehlt = [p for p in np.nonzero(aktiv)[0] if self.part_mats[p].get("alpha") is None]
        if fehlt:
            raise ValueError("Temperaturfeld berechnet, aber kein Wärmeausdehnungskoeffizient α beim Werkstoff von "
                             + ", ".join(f"Bauteil {p + 1}" for p in fehlt) + " – α im Werkstoff angeben (1/K).")
        if self.elem_density is not None:
            raise ValueError("Wärmedehnung in der Topologieoptimierung wird nicht unterstützt – Wärme-Randbedingungen entfernen.")
        alpha_p = np.array([float(m.get("alpha") or 0.0) if aktiv[p] else 0.0 for p, m in enumerate(self.part_mats)])
        c_p = np.array([m["E"] * alpha_p[p] / (1.0 - 2.0 * m["nu"]) for p, m in enumerate(self.part_mats)])
        sel = np.nonzero(c_p[cpart] != 0.0)[0]
        B27b, N27, W27b = get_gauss27_data(self.h)
        m6 = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
        Bm = (W27b / 8.0 * self.cell_volume)[:, None] * np.einsum('gij,i->gj', B27b, m6)     # (27, 24) je Punkt
        cut_ids = (np.asarray(self.cut_frac[0]) if getattr(self, "cut_frac", None) is not None and len(self.cut_frac[0])
                   else None)
        f = np.zeros(n_dof, dtype=np.float64)
        d3 = np.arange(3)
        for a0 in range(0, len(sel), self.WAERME_BLOCK):
            sc = sel[a0:a0 + self.WAERME_BLOCK]
            sg = (dTc[sc] @ N27.T) * c_p[cpart[sc]][:, None]                         # s je Integrationspunkt (M, 27)
            teil = cell_gp_mask[sc] != (1 << 27) - 1
            if cut_ids is not None:
                teil |= np.isin(sc, cut_ids)
            if np.any(teil):
                sg[teil] *= self._gp_gewichte(sc[teil], cell_gp_mask) + CUT_STAB
            f_cell = sg @ Bm                                                         # (M, 24)
            idx = (cells[sc][:, :, None] * 3 + d3).reshape(len(sc), 24)
            f += np.bincount(idx.ravel(), weights=f_cell.ravel(), minlength=n_dof)
        s_node = c_p[node_part] * dT_node
        e0_node = alpha_p[node_part] * dT_node
        s_cell = c_p[cpart] * dTc.mean(axis=1)
        anz = np.maximum(np.bincount(cpart, minlength=n_p), 1)
        s_p = np.bincount(cpart, weights=s_cell, minlength=n_p) / anz
        dTm = dTc.mean(axis=1)
        feld = {}
        for p in np.nonzero(aktiv)[0]:
            v = dTm[cpart == p]
            feld[int(p)] = {"dT_min": float(v.min()), "dT_mittel": float(v.mean()), "dT_max": float(v.max()),
                            "alpha": float(alpha_p[p])}
            print(f"Wärmedehnung aus dem Temperaturfeld: Bauteil {p + 1}: ΔT {v.min():.4g} … {v.max():.4g} K "
                  f"(Mittel {v.mean():.4g} K), α = {alpha_p[p]:.3g} 1/K")
        return {"f": f, "s": s_p, "e0": np.bincount(cpart, weights=alpha_p[cpart] * dTm, minlength=n_p) / anz, "dT": {},
                "s_node": s_node, "e0_node": e0_node, "s_cell": s_cell, "feld": feld}

    @staticmethod
    def _feld_am_flaechenpunkt(feld, node_ijk, bnodes, srel, benutzt):
        """TR2: Knotenfeld (z. B. s des Temperaturfelds) am Oberflächenpunkt Knoten + srel (in Voxeln, _surface_conditions),
        trilinear aus den Ecken der Gitterzelle um den Punkt (Gitterindizes node_ijk, je Bauteil verschoben); Ecken ohne
        Knoten bzw. ohne Zelle entfallen (Gewichte neu normiert), ohne jede Ecke gilt der Knotenwert."""
        feld = np.asarray(feld, dtype=np.float64)
        ijk = np.asarray(node_ijk, dtype=np.int64) + (1 << 20)
        keys = (ijk[:, 0] << 42) | (ijk[:, 1] << 21) | ijk[:, 2]
        order = np.argsort(keys)
        ks = keys[order]
        p = np.asarray(node_ijk, dtype=np.float64)[bnodes] + np.asarray(srel, dtype=np.float64)
        b = np.floor(p)
        fr = p - b
        b = b.astype(np.int64) + (1 << 20)
        acc = np.zeros(len(bnodes))
        ws = np.zeros(len(bnodes))
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    key = ((b[:, 0] + dx) << 42) | ((b[:, 1] + dy) << 21) | (b[:, 2] + dz)
                    pos = np.minimum(np.searchsorted(ks, key), len(ks) - 1)
                    idx = order[pos]
                    hit = (ks[pos] == key) & benutzt[idx]
                    w = ((fr[:, 0] if dx else 1.0 - fr[:, 0]) * (fr[:, 1] if dy else 1.0 - fr[:, 1])
                         * (fr[:, 2] if dz else 1.0 - fr[:, 2]))
                    w = np.where(hit, w, 0.0)
                    acc += w * feld[idx]
                    ws += w
        return np.where(ws > 1e-12, acc / np.maximum(ws, 1e-300), feld[bnodes])

    @staticmethod
    def _th_knoten(th, node_part):
        """Anfangsspannung s und Anfangsdehnung α·ΔT je Knoten (TR2: Temperaturfeld je Knoten, sonst je Bauteil)."""
        if "s_node" in th:
            return th["s_node"], th["e0_node"]
        return th["s"][node_part], th["e0"][node_part]

    def _th_zellen(self, th):
        """Anfangsspannung s je Zelle (Zellmitte; TR2: aus dem Temperaturfeld, sonst je Bauteil)."""
        return th["s_cell"] if "s_cell" in th else th["s"][self.cell_part]

    def _th_kombinieren(self, th_a, th_b, node_part):
        """TR2: Wärmedehnung ΔT je Bauteil (th_a) und aus dem Temperaturfeld (th_b) überlagern (Last, s, ε0 addieren)."""
        if th_a is None or th_b is None:
            return th_b if th_a is None else th_a
        sa, ea = self._th_knoten(th_a, node_part)
        sb, eb = self._th_knoten(th_b, node_part)
        out = {"f": th_a["f"] + th_b["f"], "s": th_a["s"] + th_b["s"], "e0": th_a["e0"] + th_b["e0"],
               "dT": {**(th_a.get("dT") or {}), **(th_b.get("dT") or {})}, "s_node": sa + sb, "e0_node": ea + eb,
               "s_cell": self._th_zellen(th_a) + self._th_zellen(th_b),
               "feld": {**(th_a.get("feld") or {}), **(th_b.get("feld") or {})}}
        return out

    # Knotenfelder der Mechanik (Ergebnis ohne Mechanik: Nullfelder, damit Anzeige und Werkzeuge unverändert bleiben)
    _MECH_KNOTEN = ("nodal_stress_vm", "nodal_stress_wp", "nodal_strain_vm", "nodal_strain_wp", "nodal_stress_xx",
                    "nodal_stress_yy", "nodal_stress_zz", "nodal_strain_xx", "nodal_strain_yy", "nodal_strain_zz",
                    "nodal_stress_xy", "nodal_stress_yz", "nodal_stress_xz", "nodal_strain_xy", "nodal_strain_yz",
                    "nodal_strain_xz", "nodal_stress_p1", "nodal_stress_p2", "nodal_stress_p3", "nodal_strain_p1",
                    "nodal_strain_p2", "nodal_strain_p3", "nodal_stress_gdh", "nodal_stress_err", "nodal_stress_err_rel")
    _MECH_ZELLEN = ("stress_vm", "stress_wp", "strain_vm", "strain_wp", "stress_xx", "stress_yy", "stress_zz")

    def _nur_waerme_ergebnis(self, wf, cells, node_part, cell_volume_fraction):
        """Ergebnis einer reinen Wärmerechnung (TR1, keine Lager/Lasten): Temperaturfelder und Wärmebilanz, Mechanik
        null (Verschiebung 0, Spannungen 0) mit denselben Schlüsseln wie eine Mechanikrechnung; `nur_waerme` = True."""
        n_p, n_c = int(self.voxel_mesh.n_points), len(cells)
        info = wf.get("waerme_info") or {}
        out = {k: np.zeros(n_p, dtype=np.float32) for k in self._MECH_KNOTEN}
        out.update({k: np.zeros(n_c, dtype=np.float32) for k in self._MECH_ZELLEN})
        out.update({
            "displacements": np.zeros((n_p, 3)), "nodal_counts": np.bincount(cells.ravel(), minlength=n_p),
            "cell_volume_fraction": cell_volume_fraction, "bolt_forces": [], "converged": bool(info.get("konvergiert", True)),
            "iterations": int(info.get("iterationen", 0)), "relative_residual": float(info.get("residuum", 0.0)),
            "node_part": node_part, "stabilization": None, "support_reactions": [],
            "nodal_forces": np.zeros((n_p, 3), dtype=np.float32), "applied_load": np.zeros(3), "weg_kraft": np.zeros(3),
            "weg_kraefte": [], "applied_moment": np.zeros(3), "has_bolts": False, "abbruch": None, "temperature": {},
            "rigid_couplings": [], "schritt": 1, "stellungen": [], "schritte": [], "nur_waerme": True,
            "model_warnings": [{k: v for k, v in w.items() if k != "_id"} for w in self.model_warnings],
        })
        out.update(wf)
        self.f_resultierende = np.zeros(3)
        return out

    def solve(self):
        try:
            from src.geometry.voxelizer import virtual_ijk, FILL_ARRAY
            from src.physics.contact import (ContactModel, rows_dot_kernel,
                                             node_springs_kernel, TYPE_LABELS, GROSS_SCHWELLE, GROSS_TEILWEG, GROSS_SPRUNG,
                                             GROSS_TEILSCHRITTE_MAX, GROSS_KRAFT_TEILE, EINDRING_MAX, kontakt_ereignisse, ZWISCHEN_TEILE)
            from src.physics import sammeln as SM
        except ImportError:
            from geometry.voxelizer import virtual_ijk, FILL_ARRAY
            from physics.contact import (ContactModel, rows_dot_kernel,
                                         node_springs_kernel, TYPE_LABELS, GROSS_SCHWELLE, GROSS_TEILWEG, GROSS_SPRUNG,
                                         GROSS_TEILSCHRITTE_MAX, GROSS_KRAFT_TEILE, EINDRING_MAX, kontakt_ereignisse, ZWISCHEN_TEILE)
            from physics import sammeln as SM
        try:
            from src.postprocessing.stellungen import StellungsSpeicher, kontakt_kompakt, kontakt_bytes
        except ImportError:
            from postprocessing.stellungen import StellungsSpeicher, kontakt_kompakt, kontakt_bytes
        try:
            from src.geometry.fein_netz import netz_schluessel
        except ImportError:
            from geometry.fein_netz import netz_schluessel
        self.model_warnings = []
        # TR1: nur Wärme-Randbedingungen, keine Mechanik (keine Lager, Lasten, Schwerkraft) – nur die Wärmerechnung
        waerme_bcs = [b_ for b_ in (self.waerme_bcs or []) if b_.get("type") == "thermal"]
        waerme_an = bool(waerme_bcs) or bool(getattr(self, "waerme_halten", None))   # WB1: auch nur „Bauteil halten“
        if waerme_an and any(b_.get("type") == "temperature" for b_ in self.bcs):
            # TM4 (Doku 60 § 4.4): bei berechneter Temperatur gilt nur die berechnete Verteilung; „ΔT je Bauteil“ bleibt
            # unberücksichtigt (die Prüfliste meldet beides, im Exact-Modus ebenso)
            dt_bcs = [b_ for b_ in self.bcs if b_.get("type") == "temperature"]
            self.bcs = [b_ for b_ in self.bcs if b_.get("type") != "temperature"]
            for b_ in dt_bcs:
                self._warn("warnung", "Temperaturänderung ΔT je Bauteil nicht berücksichtigt",
                           "Zugleich sind Wärme-Randbedingungen gesetzt: es gilt die berechnete Temperaturverteilung, die "
                           "Temperaturänderung ΔT je Bauteil bleibt unberücksichtigt.", b_)
        nur_waerme = waerme_an and not self.bcs
        # Lastschritte (L2a, Doku 48 § 3): Zahl N der Schritte, Angaben geprüft (SchrittFehler mit Text). N = 1 (keine
        # Schraube in einem späteren Schritt, keine Faktoren je Schritt) rechnet genau wie ohne Schritte.
        # WR1: Wärme-Randbedingungen zählen mit (wie die Temperaturänderung ΔT): Schraube + Wärme ohne Schrittangabe =
        # Schritt 1 Anziehen, Schritt 2 Wärme (Doku 48 § 3.2) – vorher 1 Schritt, die Wärme wirkte schon beim Anziehen
        n_schritte = schrittzahl(list(self.bcs) + waerme_bcs)
        if n_schritte == 1:                     # LS1: Faktor der Schritt-Tabelle zählt auch bei einem Schritt (Wert × Faktor)
            self.bcs = [mit_einzelfaktor(b_) for b_ in self.bcs]
        scache = self._scache = self._setup_begin()     # Zwischenspeicher mehrerer Rechnungen (None = aus)
        if scache is not None and getattr(self, "_load_mapper", None) is None:
            self._load_mapper = scache.get("mapper")
        try:                                    # Bauteile ohne Voxel (Voxelisierung, field_data["empty_parts"])
            ep = self.voxel_mesh.field_data["empty_parts"] if "empty_parts" in self.voxel_mesh.field_data else []
        except Exception:
            ep = []
        for p in np.asarray(ep, dtype=np.int64).ravel():
            self._warn("warnung", "Bauteil ohne Voxel",
                       f"Bauteil {int(p) + 1} hat keine Voxel (zu dünn für die Auflösung) und fehlt im Modell – "
                       "Auflösung erhöhen. Randbedingungen auf diesem Bauteil wirken nicht.")
        try:                                    # KB1 (N19): Bauteile durchdringen sich (field_data der Voxelisierung)
            from src.geometry.voxelizer import ueberschneidung_texte
        except ImportError:
            from geometry.voxelizer import ueberschneidung_texte
        for lvl_, tit_, txt_ in ueberschneidung_texte(self.voxel_mesh, self.h, self.contacts):
            if not any(w_.get("text") == txt_ for w_ in self.model_warnings):
                self.model_warnings.append({"level": lvl_, "title": tit_, "text": txt_, "bc_key": None, "_id": (None, txt_)})
        if self.multi:
            mats = ", ".join(f"Bauteil {p + 1}: E={m['E']:g}" for p, m in enumerate(self.part_mats[:self.n_parts]))
            print(f"Starte Warp Solver: Baugruppe mit {self.n_parts} Bauteilen ({mats} MPa), Voxel={np.round(self.h, 4)} mm...")
        else:
            print(f"Starte Warp Solver mit E={self.E} MPa, nu={self.nu}, Voxel={np.round(self.h, 4)} mm...")

        n_points = self.voxel_mesh.n_points
        n_dof = n_points * 3

        # Cells Array in (num_elements, 8) Format umwandeln (VTK_VOXEL)
        cells_vtk = self.voxel_mesh.cells.reshape(-1, 9)[:, 1:]

        # WICHTIG: VTK_VOXEL Knotenreihenfolge weicht von Standard-FEM HEXA8 ab!
        # VTK_VOXEL: 0(0,0), 1(1,0), 2(0,1), 3(1,1)
        # FEM HEXA8: 0(0,0), 1(1,0), 2(1,1), 3(0,1)
        # Wir müssen Index 2 und 3 sowie 6 und 7 für jedes Element tauschen,
        # damit die Steifigkeitsmatrix nicht "in sich verdreht" wird!
        cells = cells_vtk.copy()
        cells[:, 2] = cells_vtk[:, 3]
        cells[:, 3] = cells_vtk[:, 2]
        cells[:, 6] = cells_vtk[:, 7]
        cells[:, 7] = cells_vtk[:, 6]

        n_cells = len(cells)
        node_part = np.zeros(n_points, dtype=np.int64)
        node_part[cells.ravel()] = np.repeat(self.cell_part, 8)
        elem_mat = self.mat_of_part[self.cell_part].astype(np.int32)
        node_mat = self.mat_of_part[node_part].astype(np.int32)
        self.elem_mat_gpu = wp.array(elem_mat, dtype=wp.int32)

        # Echte Cut-Cells
        self._stage("Cut-Cells (Randzellen)")
        if self.use_cut_cells and self.cad_mesh is not None and self.cut_cache is not None:
            cell_to_custom_idx, Ke_custom, cell_volume_fraction, cell_gp_mask, self.R_custom, self.Gbar_custom, \
                self.cut_frac = self.cut_cache
        elif self.use_cut_cells and self.cad_mesh is not None:
            cell_to_custom_idx, Ke_custom, cell_volume_fraction, cell_gp_mask = self._cut_cells(cells, node_part)
            self.cut_result = (cell_to_custom_idx, Ke_custom, cell_volume_fraction, cell_gp_mask,
                               self.R_custom, self.Gbar_custom, self.cut_frac)
        else:
            if self.use_cut_cells:
                print("Warnung: Cut-Cells aktiviert, aber kein CAD-Netz übergeben. Ignoriere Cut-Cells.")
                self._warn("hinweis", "Cut-Cells nicht verwendet",
                           "Cut-Cells sind aktiviert, aber es liegt kein CAD-Netz vor – es wird mit reinen Voxeln gerechnet.")
            cell_to_custom_idx = np.full(n_cells, -1, dtype=np.int32)
            Ke_custom = np.zeros((0, 24, 24), dtype=np.float64)
            cell_volume_fraction = np.ones(n_cells, dtype=np.float64)
            cell_gp_mask = np.full(n_cells, (1 << 27) - 1, dtype=np.int32)
        if self.elem_density is not None:                   # Topologieoptimierung: Dichtestufen als Werkstoffklassen
            elem_mat, node_mat, cell_to_custom_idx, Ke_custom = self._density_classes(elem_mat, node_mat,
                                                                                      cell_to_custom_idx, Ke_custom)
            self.elem_mat_gpu = wp.array(elem_mat, dtype=wp.int32)

        self.cell_to_custom_idx_gpu = wp.array(cell_to_custom_idx, dtype=wp.int32)
        self.Ke_custom_gpu = wp.array(Ke_custom if len(Ke_custom) else np.zeros((1, 24, 24)), dtype=wp.float64)  # Dummy für Warp

        f_cpu = np.zeros(n_dof, dtype=np.float64)
        # Zwangsbedingungen je Knoten: sum n n^T (gesperrte Richtungen) und Zielwerte.
        # Werden nach dem Mapping in Projektor P und Vorgabe g umgerechnet -> exakte Elimination
        # statt Penalty-Federn (keine künstliche Konditionszahl ~1e6 mehr).
        constr_C = np.zeros((n_points, 3, 3), dtype=np.float64)
        constr_b = np.zeros((n_points, 3), dtype=np.float64)
        weg_X = []                       # RK1 (R5): je Wegvorgabe (bc, Knoten, Sperrmatrix X) für „frei“ in späteren Schritten
        bolts = []   # kraftgesteuerte Schraubenvorspannungen
        rigids = []  # starre Kopplungen (RBE2): Fläche bewegt sich als starrer Körper, Last F/M am Referenzpunkt
        rbe3s = []   # RP1: Fernpunkte mit nachgiebiger Kopplung (RBE3-artig): mittlere Bewegung der Fläche je Richtung vorgegeben
        eich = []    # RP1: Hilfslagerung (Knoten, Richtung) für Bauteile, die nur ein nachgiebiger Fernpunkt hält (Reaktion → 0)
        support_rows = []                                   # Federzeilen der Hybrid-Lager an der echten Fläche
        support_row_nodes = np.zeros(n_points, dtype=bool)
        bettung_nodes = np.zeros(n_points, dtype=bool)        # elastische Bettung (nur normal: hält nicht in der Ebene)
        # je Lager (id(bc)): gesperrte Knoten und Index der eigenen Federzeilen – für die Lagerreaktion (Idee R, M2)
        support_react = {}

        # 1. Randbedingungen Mappen
        self._stage("Randbedingungen")
        print("Mappe Randbedingungen auf Voxel-Knoten...")
        rho_part = np.array([m["rho"] for m in self.part_mats])
        sup_rec = None                   # Aufnahme des gerade verarbeiteten Lagers (Zwischenspeicher, Doku 44 § 8.3)
        topo_rec = None                  # Topologie, Fläche darf schrumpfen: (bc, Lastvektor davor, Zahl der Federzeilen)
        self.topo_lasten, self.topo_federn, self._topo_wknoten = [], [], None
        dT_part = {}                     # Temperaturänderung je Bauteil (K), Wärmedehnung (W1, Doku 47)
        # Lastschritte (N > 1): Beitrag jeder Last zu Knotenlast und Verschiebungsvorgabe getrennt, damit die Last eines
        # Schritts f_k = Σ Faktor_i(k)·f_i ohne neues Abbilden entsteht (Doku 48 § 3.3); Temperaturangaben je Eintrag
        schritt_lasten = []
        temp_eintraege = []              # (bc, Bauteil, ΔT)
        schritt_rec = None               # (bc, Knotenlast davor, Verschiebungsvorgabe davor, Zahl der Kopplungen davor)

        def _schritt_last_ende(rec):
            """Lastschritte: Beitrag der eben verarbeiteten Randbedingung (Differenz zu vorher) ablegen."""
            bc_, f0_, b0_, nr0_ = rec
            # Lager wirken in allen Schritten ohne Beitrag – außer den vorgegebenen Werten eines Fernpunkts (RP1): sie
            # folgen wie eine Wegvorgabe dem Faktor je Schritt (ohne Angabe: im letzten Schritt)
            if (bc_["type"] == "support" and self._art(bc_) != Art.FERNPUNKT) or self._art(bc_) in (Art.SCHRAUBE, Art.TEMPERATUR):
                return
            df_ = f_cpu - f0_
            fi_ = np.nonzero(df_)[0]
            db_ = constr_b - b0_
            bi_ = np.nonzero(np.any(db_ != 0.0, axis=1))[0]
            schritt_lasten.append({"bc": bc_, "fi": fi_, "fv": df_[fi_], "bi": bi_, "bv": db_[bi_]})
            for rg_ in rigids[nr0_:]:                     # starre Kopplung: Kraft und Moment je Schritt skaliert
                rg_["_bc"] = bc_

        x_rec = [None]                   # Sperrmatrizen des gerade verarbeiteten Lagers (Anteil an der Reaktion, R11)
        weg_react = []                   # je Wegvorgabe (bc, Knoten, Sperrmatrix): Kraft an der Vorgabefläche (R11)
        weg_soll = []                    # LG1: Wegvorgaben im Mischverfahren {bc, rows (Index in support_rows), s, f (Sollkraft)}

        def _cadd(idx, X):
            """constr_C[idx] += X, bei laufender Aufnahme mit Eintrag in sup_rec."""
            constr_C[idx] += X
            if sup_rec is not None:
                sup_rec["C"].append((np.array(idx), np.array(X, dtype=np.float64)))
            if x_rec[0] is not None:
                x_rec[0].append((np.array(idx), np.array(X, dtype=np.float64)))

        for bc in self.bcs:
            # A2/M1: die Kennung wählt den Zweig (Werte und Mengen aus bc_arten), nicht ein Teilstring des Menütexts – die
            # frühere Reihenfolgeabhängigkeit der elif-Kette ist damit aufgelöst, jede Kennung trifft genau einen Zweig
            # (Doku 11 „Kennungen“). Innerhalb einer Art entscheiden weiter Geometrie (eben/gekrümmt) und Wertform (Liste/Zahl)
            art = self._art(bc)
            x_rec[0] = (support_react.setdefault(id(bc), {}).setdefault("X", [])
                        if bc["type"] == "support" and art not in LAGER_GELENK else None)
            if sup_rec is not None:      # Lager der vorigen Runde vollständig verarbeitet: wiedergabefähig
                sup_rec["done"] = True
                sup_rec = None
            if topo_rec is not None:     # Randbedingung der vorigen Runde: Fläche darf schrumpfen
                self._topo_schrumpfen(topo_rec, f_cpu, support_rows, cells)
                topo_rec = None
            if self.elem_density is not None and bc.get("schrumpfen") and bc["type"] in ("force", "support"):
                topo_rec = (bc, f_cpu.copy() if bc["type"] == "force" else None, len(support_rows))
            if schritt_rec is not None:  # Lastschritte: Beitrag der vorigen Randbedingung ablegen
                _schritt_last_ende(schritt_rec)
                schritt_rec = None
            if n_schritte > 1:
                schritt_rec = (bc, f_cpu.copy(), constr_b.copy(), len(rigids))
            if bc["type"] == "gravity":
                gravity_vec = self._bc_vec3(bc, was="Schwerkraftvektor") * 1000.0 # m/s² -> mm/s²
                rho = rho_part[self.cell_part] * 1e-9 # g/cm³ -> tonnes/mm³ (je Bauteil)
                # Zellmasse (bei Cut-Cells nur der gefüllte Volumenanteil), je 1/8 auf die 8 Knoten
                m_cells = self.cell_volume * rho * cell_volume_fraction
                node_mass = np.bincount(cells.ravel(), weights=np.repeat(m_cells / 8.0, 8), minlength=n_points)
                f_cpu += (node_mass[:, np.newaxis] * gravity_vec[np.newaxis, :]).ravel()

                total_mass = float(np.sum(m_cells))
                print(f"Schwerkraft per Lumped-Mass Matrix angewendet (Total: {total_mass:.4f} t)")
                continue
            if art == Art.TEMPERATUR:
                # Temperaturänderung je Bauteil (W1, Doku 47): nur sammeln, Last nach der Schleife (_waermelast)
                p_ = bc.get("part_idx")
                for q_ in (range(self.n_parts) if p_ is None else [int(p_)]):
                    if not 0 <= q_ < self.n_parts:
                        self._warn("warnung", "Temperatur ignoriert",
                                   f"{self._bc_label(bc)}: Bauteil {q_ + 1} ist nicht im Netz – keine Wärmedehnung.", bc)
                        continue
                    dT_part[q_] = dT_part.get(q_, 0.0) + self._bc_float(bc, "Wert der Temperaturänderung")
                    temp_eintraege.append((bc, q_, self._bc_float(bc, "Wert der Temperaturänderung")))
                continue

            if bc["type"] == "support" and scache is not None:
                # Lager sind in allen Lastfällen gleich: Ergebnis der ersten Verarbeitung wiedergeben (gleiche Reihenfolge,
                # gleiche Zahlen), sonst bei dieser Verarbeitung aufnehmen
                skey = self._support_key(bc)
                hit = scache["supports"].get(skey)
                if hit is not None and hit.get("done"):
                    if hit["rows"] is not None:
                        support_rows.append(hit["rows"])
                        (bettung_nodes if self._art(bc) == Art.ELASTISCH else support_row_nodes)[
                            np.unique(hit["rows"][0][:, :8])] = True
                        if hit["react_rows"]:
                            support_react.setdefault(id(bc), {})["rows"] = len(support_rows) - 1
                    if hit["locked"] is not None:
                        support_react.setdefault(id(bc), {})["locked"] = hit["locked"].copy()
                    for idx_, X_ in hit["C"]:
                        constr_C[idx_] += X_
                        if x_rec[0] is not None:
                            x_rec[0].append((idx_, X_))
                    for idx_, b_ in hit.get("b", ()):          # Fernpunkt (RP1): vorgegebene Werte der gesperrten Richtungen
                        constr_b[idx_] += b_
                    if hit.get("rigid") is not None:          # Gelenk: eigene Kopie (die Lösung schreibt U, theta, R hinein)
                        rigids.append(dict(hit["rigid"]))
                    if hit.get("rbe3") is not None:           # RP1: Fernpunkt nachgiebig, eigene Kopie
                        rbe3s.append(dict(hit["rbe3"]))
                    for lv_, ti_, tx_ in hit["warn"]:
                        self._warn(lv_, ti_, tx_, bc)
                    print(f"  support [{bc.get('subtype', '')}]: aus dem Zwischenspeicher "
                          f"({0 if hit['rows'] is None else len(hit['rows'][3])} Federzeilen, "
                          f"{0 if hit['locked'] is None else len(hit['locked'])} gesperrte Knoten)")
                    continue
                sup_rec = {"rows": None, "react_rows": False, "locked": None, "C": [], "warn": [], "done": False, "rigid": None}
                scache["supports"][skey] = sup_rec

            face_mesh = bc["face_mesh"]
            # Abstand nur für Knoten in der (um die Toleranz erweiterten) Bounding-Box der Fläche
            # berechnen – statt für alle ~1 Mio. Knoten (identisches Ergebnis, ein Bruchteil der Zeit)
            import pyvista as pv
            fb = np.array(face_mesh.bounds, dtype=np.float64).reshape(3, 2)
            tol_box = self.L * 0.6 + 1e-9
            all_pts = self.voxel_mesh.points
            cand = np.where(np.all((all_pts >= fb[:, 0] - tol_box) & (all_pts <= fb[:, 1] + tol_box), axis=1))[0]
            # Baugruppe: nur Knoten des Bauteils, zu dem die Fläche gehört. An Kontaktflächen liegen Knoten
            # mehrerer Bauteile übereinander – sonst würde z.B. ein Lager auch das Nachbarbauteil festhalten.
            bc_parts = self._bc_parts(bc) if self.multi else None
            if bc_parts is not None and len(cand):
                cand = cand[np.isin(node_part[cand], bc_parts)]
            dists = np.full(n_points, np.inf, dtype=np.float64)
            if len(cand) > 0:
                # FIX: VTKs compute_implicit_distance lieferte für Voxel-Knoten auf ebenen Flächen teils
                # falsche (große) Abstände -> Lager erfassten z.B. nur 227 von 8 800 Knoten.
                dists[cand] = points_distance_to_mesh(face_mesh, all_pts[cand])

            mask = dists < (self.L * 0.6)  # Korrektur: war 1.5 -> friert zu viele Voxelschichten ein
            node_indices = np.where(mask)[0]

            if len(node_indices) == 0:
                if bc["type"] == "support":
                    # LG1/L4: Meldung in Worten mit dem Namen des Lagers (bis v5.3.43 „Kritisch: Keine Einspannungsknoten …“)
                    raise RuntimeError(lager_ohne_knoten_text(bc.get("display") or bc.get("subtype") or "Lager"))
                else:
                    print(f"Warnung: Keine Kraftknoten für BC {bc['type']} (Hash {bc.get('hash', '')}) gefunden!")
                    self._warn("warnung", "Last ignoriert",
                               f"{self._bc_label(bc)}: Keine Knoten an der gewählten Fläche gefunden – "
                               "die Randbedingung wurde nicht aufgebracht.", bc)
                    continue

            print(f"  {bc['type']} [{bc.get('subtype', '')}]: {len(node_indices)} Knoten")
            if art == Art.ELASTISCH:
                # Elastisch gebettetes Lager (ab v4.1.4, Doku 44 § 4/N3): nur Federn an der echten Fläche, keine Sperrung –
                # das Gegenstück gibt nach, die Lagerkante ist nicht mehr singulär
                c_bed = float(bc.get("bedding") or 0.0)
                if c_bed <= 0.0:
                    raise RuntimeError("Elastisch gebettetes Lager ohne Bettungsziffer (N/mm³ > 0)")
                # nur in Flächennormale (RK1, Entscheid des Nutzers 04.11.2026): eine Federzeile je Punkt wie
                # „Gleitend“ – bis v5.2.0 wirkte die Bettung in x, y, z gleich (gebettete Platte zu steif)
                rows = self._support_rows(bc, cells, sliding=True, bedding=c_bed)
                if rows is not None:
                    support_rows.append(rows)
                    bettung_nodes[np.unique(rows[0][:, :8])] = True
                    support_react.setdefault(id(bc), {})["rows"] = len(support_rows) - 1     # Reaktion der Federn (R11)
                    if sup_rec is not None:
                        sup_rec["rows"], sup_rec["react_rows"] = rows, True
                    print(f"    -> elastische Bettung c = {c_bed:g} N/mm³: {len(rows[3])} Federzeilen")
                else:
                    self._warn("warnung", "Lager ignoriert",
                               f"{self._bc_label(bc)}: Keine Stützstellen am Bauteil gefunden – das Lager wurde nicht aufgebracht.", bc)
                    if sup_rec is not None:
                        sup_rec["warn"].append(("warnung", "Lager ignoriert",
                                                f"{self._bc_label(bc)}: Keine Stützstellen am Bauteil gefunden – das Lager wurde nicht aufgebracht."))
                continue
            # Gelenk vor Fest: nur noch Gelenk Punkt/Achse. „Scharnier/Pinned (… kein Gelenk)“ enthält das Wort „Gelenk“ und
            # lief bis v4.2.29 hier hinein (Fund A1, Mitte 0,482 statt 0,243 mm) – Kennung scharnier rechnet wie Fest (H5)
            if art in LAGER_GELENK:
                # Gelenk (ab v4.2.12, G4/H5): Fläche starr an einen Referenzpunkt gekoppelt (RBE2), Translation des Punktes
                # gesperrt, Drehung frei (um den Punkt bzw. um eine Achse). Gelöst wie die starre Kopplung (rigid_couple):
                # nur die freien Drehungen werden bestimmt, und zwar so, dass die Kopplung kein Moment überträgt.
                if art == Art.FERNPUNKT and bc.get("rp_kopplung") == "nachgiebig":
                    # RP1 nachgiebig (RBE3-artig): Flächenknoten bleiben frei; je gesperrter Richtung eine Bedingung
                    # t_kᵀ u = Wert mit der Kopplungskraft λ_k t_k als Unbekannter (gelöst in rigid_couple)
                    rb = self._fernpunkt_nachgiebig_setup(bc)
                    rbe3s.append(rb)
                    if sup_rec is not None:
                        sup_rec["rbe3"] = rb
                    continue
                # Fernpunkt (RP1): dieselbe Kopplung, freie Richtungen beliebig aus den sechs; vorgegebene Werte der gesperrten
                # Richtungen als Starrkörperbewegung g = U0 + θ0 × (x − X_r) der Flächenknoten (Verschiebungsvorgabe)
                rg = self._hinge_setup(bc, node_indices)
                _cadd(node_indices, np.eye(3))
                if rg.get("fernpunkt") and (np.any(rg["U0"]) or np.any(rg["theta0"])):
                    rel_ = self.voxel_mesh.points[node_indices].astype(np.float64) - rg["Xr"]
                    g_rp = rg["U0"][None, :] + np.cross(rg["theta0"][None, :], rel_)
                    constr_b[node_indices] += g_rp
                    if sup_rec is not None:
                        sup_rec.setdefault("b", []).append((np.array(node_indices), g_rp))
                rigids.append(rg)
                if sup_rec is not None:
                    sup_rec["rigid"] = rg
                continue
            if bc["type"] == "support":
                on_face = float(np.mean(dists[node_indices] < 0.05 * float(np.min(self.h))))
                has_cad = self.cad_mesh is not None or bool(self.cad_parts_meshes)
                if on_face < 0.9 and has_cad:                 # ohne CAD-Oberfläche: Sperrung wie bisher
                    fixed = art in LAGER_FEST
                    dfn = (lambda q, _bc=bc: self._cylinder_dirs(_bc, q)) if self._is_cylindrical(bc) else None
                    rows = self._support_rows(bc, cells, sliding=not fixed, dirs_fn=dfn)
                    if rows is not None:
                        support_rows.append(rows)
                        support_react.setdefault(id(bc), {})["rows"] = len(support_rows) - 1
                        support_row_nodes[np.unique(rows[0][:, :8])] = True
                        if sup_rec is not None:
                            sup_rec["rows"], sup_rec["react_rows"] = rows, True
                        print(f"    -> Lager an der echten Fläche: {len(rows[3])} Federzeilen "
                              f"({100 * on_face:.0f} % der Knoten liegen auf der Fläche)")
                        # dazu exakte Sperrung der Knoten AUSSERHALB des Materials (kostet nichts)
                        cad_src = self.cad_mesh if self.cad_mesh is not None else self.cad_parts_meshes
                        parts_ = self._bc_parts(bc) if self.multi else None
                        if parts_ and self.cad_parts_meshes:
                            cad_src = [self.cad_parts_meshes[p_] for p_ in parts_]
                        pts_ = self.voxel_mesh.points[node_indices]
                        inside = points_inside_cad(cad_src, pts_)
                        # Knoten AUF der Bauteiloberfläche (z. B. ebene Fläche, die auf einer Gitterebene liegt)
                        # ebenfalls sperren: dort ist der Innen/Außen-Test zufällig -> sonst ein Flickenteppich aus
                        # gesperrten und freien Knoten (Lochplatte mit 40 Voxeln: Kerbspannung schwankte über die
                        # Dicke 29,6…33,8 MPa)
                        # Toleranz 0,001 Voxel: nur die Mehrdeutigkeit des Tests auflösen, die Lagerfläche nicht ins
                        # Material verschieben (0,05 Voxel: H4 −8,8 → −10,1 %)
                        on_surf = points_distance_to_mesh(_merged_cad_surface(cad_src), pts_) < 1e-3 * float(np.min(self.h))
                        node_indices = node_indices[~inside | on_surf]
                        print(f"    -> hybrid: {len(node_indices)} Knoten außerhalb exakt gesperrt "
                              f"(davon {int((on_surf & inside).sum())} innen-getestet auf der Oberfläche)")
                        if len(node_indices) == 0:
                            continue
            if bc["type"] == "support":
                support_react.setdefault(id(bc), {})["locked"] = node_indices
                if sup_rec is not None:
                    sup_rec["locked"] = node_indices.copy()
                if art in LAGER_FEST:
                    _cadd(node_indices, np.eye(3))
                elif self._is_cylindrical(bc):
                    # Zylinderlager: radial/tangential/axial je Knoten (Roadmap I4.2)
                    for e in self._cylinder_dirs(bc, self.voxel_mesh.points[node_indices]):
                        _cadd(node_indices, np.einsum('ni,nj->nij', e, e))
                elif self._bc_is_single_plane(bc):
                    # Gleitend/Symmetrie: sperrt die CAD-Normalen-Richtung exakt (Projektion I - n n^T)
                    normal = bc["faces"][0].normal_at(bc["faces"][0].center())
                    n_vec = np.array([normal.X, normal.Y, normal.Z], dtype=np.float64)
                    n_norm = np.linalg.norm(n_vec)
                    if n_norm > 1e-12:
                        n_vec /= n_norm
                    _cadd(node_indices, np.outer(n_vec, n_vec))
                else:
                    # FIX: gekrümmte / mehrere Flächen (z.B. Bohrung): Normale JE KNOTEN statt einer
                    # Normale der ersten Fläche (sonst nur eine Richtung gesperrt)
                    nn = self._per_node_normals(bc, node_indices)
                    _cadd(node_indices, np.einsum('ni,nj->nij', nn, nn))

            elif bc["type"] == "force":
                if art == Art.STARRE_KOPPLUNG:
                    # Starre Kopplung (ab v3.11.0, Roadmap I4.5b): die Knoten der Fläche bewegen sich wie ein starrer
                    # Körper u_i = U + Θ × (x_i − X_r); Kraft F und Moment M greifen am Referenzpunkt X_r an. Die
                    # Knoten werden gesperrt, die 6 Unbekannten (U, Θ) nach dem Lösen über Überlagerung bestimmt
                    # (solve_linear, rigid_couple) – wie die Schraubenvorspannung, ohne zusätzliche Freiheitsgrade.
                    Xr = self._bc_vec3(bc, "remote_point", "Referenzpunkt", [0.0, 0.0, 0.0])
                    Fr = self._bc_vec3(bc, "value", "Kraftvektor", [0.0, 0.0, 0.0])
                    Mr = self._bc_vec3(bc, "remote_moment", "Momentvektor", [0.0, 0.0, 0.0]) * 1000.0
                    constr_C[node_indices] += np.eye(3)
                    rigids.append({"nodes": node_indices, "Xr": Xr, "F": Fr, "M": Mr, "free": np.eye(6)})
                    print(f"Starre Kopplung: {len(node_indices)} Knoten, F {np.round(Fr, 3)} N, M {np.round(Mr / 1000.0, 4)} Nm "
                          f"am Punkt {np.round(Xr, 3)}")
                    continue
                if art == Art.SCHRAUBE:
                    part_idx = bc.get("part_idx")
                    if part_idx is None or part_idx >= len(self.cad_parts_meshes):
                        print("Fehler: Bauteil für Vorspannung nicht gefunden.")
                        self._warn("warnung", "Vorspannung ignoriert",
                                   f"{self._bc_label(bc)}: Das Bauteil der Schraube wurde nicht gefunden.", bc)
                        continue

                    # Calculate cylinder axis from normals
                    face_mesh = bc["face_mesh"]
                    normals = face_mesh.compute_normals(cell_normals=True, point_normals=False)["Normals"]
                    n1 = normals[0]
                    axis = None
                    for n2 in normals:
                        cross = np.cross(n1, n2)
                        norm = np.linalg.norm(cross)
                        if norm > 0.1:
                            axis = cross / norm
                            break

                    if axis is None:
                        print("Warnung: Gewählte Fläche ist nicht zylindrisch, Vorspannung ignoriert.")
                        self._warn("warnung", "Vorspannung ignoriert",
                                   f"{self._bc_label(bc)}: Die gewählte Fläche ist nicht zylindrisch – keine Vorspannung aufgebracht.", bc)
                        continue

                    part_mesh = self.cad_parts_meshes[part_idx]
                    # Alle Zellen des Schraubenbauteils, auch Randzellen: die Last wird unten nur über die
                    # Integrationspunkte im Material gebildet (wie deren Steifigkeit). Vorher: nur volle Zellen
                    # (Baugruppe) bzw. Zellmittelpunkt im Bauteil – Randzellen hatten Steifigkeit, aber keine
                    # Vorspannlast (v3.10.0, Doku 33).
                    bolt_cells = np.where(self.cell_part == part_idx)[0] if self.multi else np.arange(n_cells)
                    if len(bolt_cells) == 0:
                        print("Warnung: Keine Voxel innerhalb der Schraube gefunden, Vorspannung ignoriert.")
                        self._warn("warnung", "Vorspannung ignoriert",
                                   f"{self._bc_label(bc)}: Keine Voxel innerhalb der Schraube gefunden – "
                                   "Auflösung erhöhen. Keine Vorspannung aufgebracht.", bc)
                        continue

                    # Calculate Pretension Stress
                    F = self._bc_float(bc, "Vorspannkraft")
                    pts = part_mesh.points
                    proj = pts @ axis
                    length = np.max(proj) - np.min(proj)
                    cproj = self.voxel_mesh.cell_centers().points[bolt_cells].astype(np.float64) @ axis
                    mid = 0.5 * (cproj.min() + cproj.max())      # Mittelschnitt (dort wird die Axialkraft gemessen)
                    # Querschnitt: exakter Schnitt der Bauteiloberfläche mit der Ebene senkrecht zur Achse im
                    # Mittelschnitt (v4.1.16, H4). Vorher Volumen/Länge des ganzen Körpers – mit Kopf, Mutter oder
                    # abgesetztem Schaft zu groß, die Schaftkraft entsprechend zu klein (Doku 33).
                    try:
                        area = plane_section_area(part_mesh, axis, mid)
                    except Exception:
                        area = 0.0
                    if not (area > 1e-6):
                        # Rückfall (Netz nicht geschlossen o. ä.): echtes Volumen / Länge (v3.10.0)
                        try:
                            vol = abs(float((part_mesh if hasattr(part_mesh, "volume") else part_mesh.extract_surface()).volume))
                        except Exception:
                            vol = 0.0
                        if vol <= 0:
                            vol = float(np.sum(cell_volume_fraction[bolt_cells])) * self.cell_volume
                        area = vol / length if length > 1e-6 else 1.0
                        self._warn("hinweis", "Schraubenquerschnitt genähert",
                                   f"{self._bc_label(bc)}: Der Querschnitt im Mittelschnitt konnte nicht bestimmt werden "
                                   "– Volumen/Länge des Bauteils verwendet (bei Kopf oder Mutter ungenau).", bc)

                    sigma_0_mag = F / area
                    sigma_tensor = sigma_0_mag * np.outer(axis, axis)
                    sigma_voigt = np.array([
                        sigma_tensor[0,0], sigma_tensor[1,1], sigma_tensor[2,2],
                        sigma_tensor[0,1], sigma_tensor[1,2], sigma_tensor[0,2]
                    ], dtype=np.float64)

                    # Anfangsspannungs-Methode: sigma = C*B*u + sigma_0  ->  K*u = -∫ B^T sigma_0 dV.
                    # Die Last wird hier nur vorbereitet: nach dem Lösen wird die Vorspannung so
                    # skaliert, dass in der Schraube GENAU die Kraft F wirkt (wie ein Vorspannelement
                    # in üblichen FE-Programmen). Vorher: reine Schrumpfung -> tatsächliche Kraft um die Nachgiebigkeit
                    # der verspannten Teile zu klein.
                    # Last -∫ Bᵀσ0 dV über das MATERIAL jeder Zelle – mit denselben 27 Integrationspunkten wie die
                    # Steifigkeit der Randzellen (v3.10.0). Vorher volles Zellvolumen mit B in der Zellmitte: in
                    # Randzellen passte die Last nicht zur (kleineren) Steifigkeit, eine freie Schraube wurde mit
                    # Randzellen 2 mm LÄNGER statt kürzer (Skalierung −55, Doku 33). Für volle Zellen identisch.
                    B27b, _, W27b = get_gauss27_data(self.h)
                    WB = (W27b / 8.0 * self.cell_volume)[:, None, None] * B27b                 # (27, 6, 24)
                    bits = self._gp_gewichte(bolt_cells, cell_gp_mask)      # Füllanteile wie die Steifigkeit (v4.2.11)
                    Bint = np.einsum('mg,gij->mij', bits, WB)                                     # (M, 6, 24) ∫B dV
                    f_cell = -np.einsum('mij,i->mj', Bint, sigma_voigt)                          # (M, 24)
                    f_pre = np.zeros(n_dof, dtype=np.float64)
                    bolt_nodes = cells[bolt_cells]  # (M, 8)
                    for i in range(8):
                        for d in range(3):
                            np.add.at(f_pre, bolt_nodes[:, i] * 3 + d, f_cell[:, i * 3 + d])
                    bolts.append({"cells": bolt_cells, "axis": axis, "F": F, "area": area, "mid": mid, "sigma0": sigma_voigt,
                                  "f_pre": f_pre, "proj": cproj, "C": self.C_np[self.mat_of_part[part_idx] * self.n_levels + self.n_levels - 1],
                                  "Bint": Bint, "vol": bits @ (W27b / 8.0 * self.cell_volume), "part": part_idx,
                                  "schritt": anziehschritt(bc), "scale": 0.0})   # Anziehschritt; Skalierung eingefroren
                    print(f"Schraubenvorspannung: {F} N auf {len(bolt_cells)} Voxel (Querschnitt {area:.2f} mm²), Achse {np.round(axis, 3)}")
                    continue

                elif art in (Art.PUNKTLAST, Art.KANTENLAST):
                    # Punkt- bzw. Kantenlast (ab v3.11.0, Roadmap I4.1): Kraftvektor auf die Flächenstücke im Umkreis
                    # LOAD_SPREAD_VOXELS·h um den Punkt bzw. die Kante, gleichmäßig (F/A_Umkreis). Reine Knotenlasten
                    # erzeugen netzabhängige Spitzen; so bleibt das Ergebnis ab wenigen Voxeln Abstand netzunabhängig.
                    # A2: Art statt „load_point/load_edge gesetzt“ (die Oberfläche setzt beides nur bei diesen Arten);
                    # fehlt die Laststelle, wird nicht still über die ganze Fläche verteilt
                    if bc.get("load_point" if art == Art.PUNKTLAST else "load_edge") is None:
                        raise ValueError(f"{self._bc_label(bc)}: Laststelle fehlt (Punkt bzw. Kante) – bitte die Last neu "
                                         "an der Laststelle anlegen.")
                    F = self._bc_vec3(bc, was="Kraftvektor")
                    R_ = LOAD_SPREAD_VOXELS * float(np.max(self.h))
                    if art == Art.PUNKTLAST:
                        ref_pts = np.asarray(bc["load_point"], dtype=np.float64).reshape(1, 3)
                    else:
                        ref_pts = np.asarray(bc["load_edge"], dtype=np.float64).reshape(-1, 3)
                        # Kante dicht abtasten (Abstand ≤ h/4), damit der Streifen gleichmäßig breit ist
                        seg = [ref_pts[:1]]
                        for a_, b_ in zip(ref_pts[:-1], ref_pts[1:]):
                            k_ = max(1, int(np.ceil(np.linalg.norm(b_ - a_) / (0.25 * float(np.min(self.h))))))
                            seg.append(a_ + (b_ - a_) * (np.arange(1, k_ + 1) / k_)[:, None])
                        ref_pts = np.vstack(seg)
                    from scipy.spatial import cKDTree
                    tree_ = cKDTree(ref_pts)
                    sel_ = {}

                    def _spread(n, a, F=F, R_=R_, tree_=tree_, sel_=sel_):
                        cpts = sel_["c"]
                        d_, _ = tree_.query(cpts)
                        w_ = (d_ <= R_).astype(np.float64)
                        A_ = float(np.sum(a * w_))
                        sel_["A"] = A_
                        if A_ <= 0:
                            return np.zeros((len(a), 3))
                        return (w_ * a / A_)[:, None] * F[None, :]
                    c_all, _, _ = self._surface_triangles(bc, orient=False)
                    if getattr(self, "_load_mapper", None) is None:
                        try:
                            from src.physics.field_mapping import VoxelFieldMapper
                        except ImportError:
                            from physics.field_mapping import VoxelFieldMapper
                        self._load_mapper = VoxelFieldMapper(self.voxel_mesh)
                    parts_ = self._bc_parts(bc) if self.multi else None
                    _cell, _, _dist = self._load_mapper.locate(c_all, parts_[0] if parts_ and len(parts_) == 1 else None)
                    sel_["c"] = c_all[(_cell >= 0) & (_dist <= 0.6 * float(np.max(self.h)))]
                    f_nodes, _ = self._surface_traction_consistent(bc, _spread, orient=False)
                    if sel_.get("A", 0.0) <= 0:
                        print("Warnung: Punkt-/Kantenlast liegt nicht auf der gewählten Fläche – Last ignoriert.")
                        self._warn("warnung", "Last ignoriert",
                                   f"{self._bc_label(bc)}: Punkt bzw. Kante liegt nicht auf der gewählten Fläche – "
                                   "die Last wurde nicht aufgebracht.", bc)
                        continue
                    f_cpu.reshape(-1, 3)[:] += f_nodes
                    kind_ = "Punktlast" if art == Art.PUNKTLAST else "Kantenlast"
                    print(f"{kind_}: {np.round(F, 3)} N verteilt auf {sel_['A']:.2f} mm² (Radius {R_:.3f} mm = "
                          f"{LOAD_SPREAD_VOXELS:g} Voxel)")
                    bc["_spread_area"] = sel_["A"]
                    continue

                elif art == Art.FERNLAST:
                    # Kraft/Moment an einem Punkt im Raum, verteilt auf die Fläche (RBE3-artig, ohne Versteifung; ab
                    # v3.10.0, Roadmap I4.5). Statisch gleichwertig: Resultierende F, Moment um den Flächenschwerpunkt
                    # c: M_c = M + (X_r − c) × F. Flächenlast t(x) = F/A + α × (x − c) mit α = I⁻¹ M_c,
                    # I = Σ a (|r|² 1 − r rᵀ) über die Flächendreiecke → Resultierende und Moment exakt (diskret).
                    F = self._bc_vec3(bc, "value", "Kraftvektor", [0.0, 0.0, 0.0])
                    Xr = self._bc_vec3(bc, "remote_point", "Referenzpunkt", [0.0, 0.0, 0.0])
                    M = self._bc_vec3(bc, "remote_moment", "Momentvektor", [0.0, 0.0, 0.0]) * 1000.0   # Nm -> Nmm
                    cache_ = {}

                    def _remote(n, a, F=F, Xr=Xr, M=M, cache_=cache_):
                        cpts = cache_["c"]
                        A_ = float(a.sum())
                        cg = (a[:, None] * cpts).sum(axis=0) / A_
                        r_ = cpts - cg
                        I_ = np.eye(3) * float(np.sum(a * np.einsum('ij,ij->i', r_, r_))) - np.einsum('i,ij,ik->jk', a, r_, r_)
                        Mc = M + np.cross(Xr - cg, F)
                        alpha_ = np.linalg.lstsq(I_, Mc, rcond=None)[0]
                        cache_["cg"], cache_["Mc"] = cg, Mc
                        return a[:, None] * (F[None, :] / A_ + np.cross(alpha_[None, :], r_))
                    # Flächenpunkte (Schwerpunkte der Dreiecke) werden für die Hebelarme gebraucht: gleiche Auswahl wie
                    # in _surface_traction_consistent (nur Punkte am Bauteil)
                    c_all, _, _ = self._surface_triangles(bc, orient=False)
                    if getattr(self, "_load_mapper", None) is None:
                        try:
                            from src.physics.field_mapping import VoxelFieldMapper
                        except ImportError:
                            from physics.field_mapping import VoxelFieldMapper
                        self._load_mapper = VoxelFieldMapper(self.voxel_mesh)
                    parts_ = self._bc_parts(bc) if self.multi else None
                    _cell, _, _dist = self._load_mapper.locate(c_all, parts_[0] if parts_ and len(parts_) == 1 else None)
                    cache_["c"] = c_all[(_cell >= 0) & (_dist <= 0.6 * float(np.max(self.h)))]
                    f_nodes, a_tot = self._surface_traction_consistent(bc, _remote, orient=False)
                    f_cpu.reshape(-1, 3)[:] += f_nodes
                    print(f"Remote-Last: F {np.round(F, 3)} N, M {np.round(M / 1000.0, 4)} Nm am Punkt {np.round(Xr, 3)} -> "
                          f"Fläche {a_tot:.1f} mm², Schwerpunkt {np.round(cache_.get('cg', Xr), 3)}, Moment dort "
                          f"{np.round(cache_.get('Mc', M) / 1000.0, 4)} Nm")
                    continue

                elif art == Art.LAGERLAST:
                    # Lagerlast (Bolzen im Loch / Welle im Lager, ab v3.10.0, Roadmap I4.3): Kraftvektor F auf die
                    # belastete Hälfte der Zylinderfläche, Druck p(θ) = p0·cos θ in Richtung −n (in das Material),
                    # cos θ = (−n)·F̂ ≥ 0. p0 so, dass die Resultierende in F-Richtung exakt |F| ist (Σ p0 cos²θ A = |F|);
                    # quer heben sich die Anteile auf (Ausgabe). Anteil entlang der Achse: gleichmäßig über die Fläche.
                    F = self._bc_vec3(bc, was="Kraftvektor")
                    _, ax, R_, _ = self._cylinder_axis(bc)
                    F_ax = float(F @ ax) * ax
                    Fp = F - F_ax
                    Fn = float(np.linalg.norm(Fp))
                    if Fn > 0:
                        Fh = Fp / Fn

                        def _bearing(n, a, Fh=Fh, Fn=Fn):
                            c_ = np.clip(-(n @ Fh), 0.0, None)
                            s_ = Fn / max(float(np.sum(a * c_ * c_)), 1e-30)
                            return -(s_ * c_ * a)[:, None] * n
                        f_nodes, a_tot = self._surface_traction_consistent(bc, _bearing)
                        f_cpu.reshape(-1, 3)[:] += f_nodes
                        res_ = f_nodes.sum(axis=0)
                        print(f"Lagerlast: {Fn:.1f} N auf die halbe Zylinderfläche (r = {R_:.3f} mm, {a_tot:.1f} mm² gesamt), "
                              f"Resultierende {np.round(res_, 3)} N")
                    if np.linalg.norm(F_ax) > 1e-12 * max(np.linalg.norm(F), 1e-30):
                        print(f"Hinweis: Lagerlast hat einen Anteil entlang der Achse ({np.round(F_ax, 3)} N) – gleichmäßig verteilt.")
                        f_nodes, _ = self._surface_traction_consistent(
                            bc, lambda n, a: (F_ax / a.sum())[None, :] * a[:, None], orient=False)
                        f_cpu.reshape(-1, 3)[:] += f_nodes
                    continue

                elif art == Art.MOMENT:
                    # Drehmoment als Flächenlast t(x) = α × (x − c), α = I⁻¹ M, c = Flächenschwerpunkt, I = Σ a (|r|²·1 − r rᵀ)
                    # über die Flächendreiecke; konsistent über die Ansatzfunktionen wie alle Flächenlasten (v4.1.16, M7).
                    # Resultierende exakt 0 (c ist der Flächenschwerpunkt), Moment exakt M. Vorher: Knotenkräfte auf alle
                    # Knoten bis 0,6 Voxel an der Fläche, gewichtet mit der Zellenzahl (netzabhängige Spitzen).
                    torque_vec = self._bc_vec3(bc, was="Momentvektor") * 1000.0 # Nm -> Nmm
                    cache_ = {}

                    def _torque(n, a, pts, M=torque_vec, cache_=cache_):
                        cg = (a[:, None] * pts).sum(axis=0) / max(float(a.sum()), 1e-30)
                        r_ = pts - cg
                        I_ = np.eye(3) * float(np.sum(a * np.einsum('ij,ij->i', r_, r_))) - np.einsum('i,ij,ik->jk', a, r_, r_)
                        try:
                            al_ = np.linalg.solve(I_, M)
                        except np.linalg.LinAlgError:
                            al_ = np.zeros(3)
                            self._warn("warnung", "Drehmoment ignoriert",
                                       f"{self._bc_label(bc)}: Die Flächenpunkte liegen auf einer Geraden – "
                                       "das Drehmoment kann nicht aufgebracht werden.", bc)
                        cache_["cg"] = cg
                        return a[:, None] * np.cross(al_[None, :], r_)
                    f_nodes, a_tot = self._surface_traction_consistent(bc, _torque, orient=False, with_points=True)
                    f_cpu.reshape(-1, 3)[:] += f_nodes
                    cg_ = cache_.get("cg", np.zeros(3))
                    m_chk = np.cross(self.voxel_mesh.points.astype(np.float64) - cg_, f_nodes).sum(axis=0)
                    print(f"Drehmoment angewendet: {np.round(torque_vec / 1000.0, 4)} Nm auf {a_tot:.1f} mm², Resultierende "
                          f"{np.round(f_nodes.sum(axis=0), 4)} N, Moment der Knotenkräfte {np.round(m_chk / 1000.0, 4)} Nm")
                    continue

                elif art == Art.DRUCK and not self._bc_is_single_plane(bc):
                    # FIX: Druck auf gekrümmten / mehreren Flächen (Bohrung, Behälter): je Dreieck
                    # p * A * (-n) -> Resultierende = p * ∫ -n dA (z.B. 0 für eine volle Bohrung)
                    pressure = self._bc_float(bc, "Druck")
                    # konsistente Flächenlast: je Dreieck über die Ansatzfunktionen der Zelle (_surface_traction_consistent)
                    f_nodes, a_tot = self._surface_traction_consistent(bc, lambda n, a: -pressure * a[:, None] * n)
                    if bc.get("face_mesh_voll") is not None:
                        # Topologie-Form, Fläche darf schrumpfen (v4.2.16, topopt.form_faelle): auf der verbliebenen Fläche
                        # die volle Resultierende des Drucks auf die ganze Fläche (Wunsch Nutzer; Kräfte verteilen ohnehin F/A)
                        voll = bc.setdefault("_bc_voll", dict(bc, face_mesh=bc["face_mesh_voll"]))   # bleibt bestehen:
                        _, n_all, a_all = self._surface_triangles(voll, True)            # Zwischenspeicher je id(bc)
                        R_nom = (-pressure * a_all[:, None] * n_all).sum(axis=0)
                        R_ist = f_nodes.sum(axis=0)
                        if float(R_ist @ R_nom) > 0:
                            f_nodes = f_nodes * (float(R_nom @ R_nom) / float(R_ist @ R_nom))
                    f_cpu.reshape(-1, 3)[:] += f_nodes
                    print(f"Druck angewendet (gekrümmt): {pressure} MPa auf {a_tot:.2f} mm², Resultierende {np.round(f_nodes.sum(axis=0), 3)} N")
                    continue
                elif (art == Art.KRAFT_NORMAL and not isinstance(bc["value"], list)
                      and not self._bc_is_single_plane(bc)):
                    # Normalkraft auf gekrümmten / mehreren Flächen: Betrag F flächenanteilig entlang -n
                    total_force = self._bc_float(bc, "Kraftbetrag")
                    # Fläche der tatsächlich verteilten Dreiecke (nur am Bauteil liegende, wie die übrigen Lastarten):
                    # die Resultierende entspricht so der Eingabe, auch wenn Teile der Fläche nicht am Netz liegen
                    f_nodes, a_sum = self._surface_traction_consistent(
                        bc, lambda n, a: -(total_force / max(float(a.sum()), 1e-30)) * a[:, None] * n)
                    f_cpu.reshape(-1, 3)[:] += f_nodes
                    print(f"Normalkraft (gekrümmt): {total_force} N auf {a_sum:.2f} mm²")
                    continue
                elif art == Art.DRUCK:
                    pressure = self._bc_float(bc, "Druck")  # MPa = N/mm²
                    area = bc.get("flaeche_voll") or face_mesh.area   # Topologie-Form (v4.2.16): volle Last bleibt
                    total_force = pressure * area
                    normal = bc["faces"][0].normal_at(bc["faces"][0].center())
                    force_vec = np.array([-normal.X, -normal.Y, -normal.Z], dtype=np.float64) * total_force
                    print(f"Druck angewendet: {pressure} MPa auf Fläche {area:.2f} mm² -> {total_force:.2f} N")
                else:
                    if isinstance(bc["value"], list): # Vektor
                        force_vec = self._bc_vec3(bc, was="Kraftvektor")
                    else: # Normal
                        total_force = self._bc_float(bc, "Kraftbetrag")
                        normal = bc["faces"][0].normal_at(bc["faces"][0].center())
                        force_vec = np.array([-normal.X, -normal.Y, -normal.Z], dtype=np.float64) * total_force

                # Kraft gleichmäßig über die Fläche (Flächenlast F/A), konsistent auf die Knoten verteilt
                f_nodes, _ = self._surface_traction_consistent(
                    bc, lambda n, a: (force_vec / a.sum())[None, :] * a[:, None], orient=False)
                f_cpu.reshape(-1, 3)[:] += f_nodes

            elif bc["type"] == "displacement":
                # Verschiebungen: Entscheidung nach der Wertform wie bisher (Feld / Liste / Zahl), nicht nach dem Text
                if callable(bc.get("u_field")):
                    # Verschiebungsfeld je Knoten (Submodell: Verschiebungen der Grobrechnung am Schnittrand, ab v3.11.0)
                    vals = np.asarray(bc["u_field"](self.voxel_mesh.points[node_indices].astype(np.float64)), dtype=np.float64)
                    constr_C[node_indices] += np.eye(3)
                    constr_b[node_indices] += vals
                    weg_X.append((bc, node_indices.copy(), np.eye(3)))
                    weg_react.append((bc, node_indices.copy(), np.eye(3)))
                    print(f"    -> Verschiebungsfeld auf {len(node_indices)} Knoten (max |u| {np.abs(vals).max():.4e} mm)")
                elif isinstance(bc["value"], list): # Vektor
                    disp_vec, frei = self._bc_vec3_frei(bc, was="Verschiebungsvektor")
                    # LG1: an schräger/gekrümmter Fläche dasselbe Mischverfahren wie „Fest“ (Federzeilen an der
                    # echten Fläche mit Sollwert, exakte Sperre nur außerhalb des Materials)
                    gesperrt_ = [j_ for j_ in range(3) if not frei[j_]]
                    node_indices = self._weg_mischverfahren(
                        bc, cells, dists, node_indices, n_schritte,
                        lambda q, _g=gesperrt_: [np.tile(np.eye(3)[j_], (len(q), 1)) for j_ in _g],
                        [float(disp_vec[j_]) for j_ in gesperrt_], False, support_rows, support_row_nodes, f_cpu, weg_soll)
                    constr_C[node_indices] += np.diag((~frei).astype(np.float64))   # freie Komponenten bleiben ungesperrt
                    constr_b[node_indices] += disp_vec
                    weg_X.append((bc, node_indices.copy(), np.diag((~frei).astype(np.float64))))
                    weg_react.append((bc, node_indices.copy(), np.diag((~frei).astype(np.float64))))
                else: # Normal
                    disp_mag = self._bc_float(bc, "Verschiebung")
                    if any(schritt_frei(bc, k_) for k_ in range(1, n_schritte + 1)):
                        raise ValueError(f"{self._bc_label(bc)}: „frei“ in einem Lastschritt gibt es nur für die Verschiebung "
                                         "als Vektor (x, y, z), nicht für die Verschiebung senkrecht zur Fläche.")
                    # LG1: Mischverfahren wie „Gleitend“; Sollwert u·n = −Wert entlang der Außennormale
                    node_indices = self._weg_mischverfahren(bc, cells, dists, node_indices, n_schritte, None, [-disp_mag],
                                                            disp_mag != 0.0, support_rows, support_row_nodes, f_cpu, weg_soll)
                    if not len(node_indices):
                        continue
                    if self._bc_is_single_plane(bc):
                        normal = bc["faces"][0].normal_at(bc["faces"][0].center())
                        n_vec = np.array([normal.X, normal.Y, normal.Z], dtype=np.float64)
                        n_norm = np.linalg.norm(n_vec)
                        if n_norm > 1e-12:
                            n_vec /= n_norm
                        nn = np.tile(n_vec, (len(node_indices), 1))
                    else:
                        nn = self._per_node_normals(bc, node_indices)   # gekrümmte Fläche: Normale je Knoten
                    # u·n = -disp_mag (positiver Wert = in das Bauteil hinein, wie bisher)
                    constr_C[node_indices] += np.einsum('ni,nj->nij', nn, nn)
                    constr_b[node_indices] += -disp_mag * nn
                    weg_react.append((bc, node_indices.copy(), np.einsum('ni,nj->nij', nn, nn)))


        if sup_rec is not None:          # letztes Lager der Schleife vollständig verarbeitet
            sup_rec["done"] = True
            sup_rec = None
        if topo_rec is not None:
            self._topo_schrumpfen(topo_rec, f_cpu, support_rows, cells)
            topo_rec = None
        if schritt_rec is not None:
            _schritt_last_ende(schritt_rec)
            schritt_rec = None
        # Wärmedehnung (W1, Doku 47): äquivalente Knotenkräfte der Anfangsdehnung ε0 = α·ΔT·I, f = ∫ Bᵀ C ε0 dV; die Last ist
        # in sich im Gleichgewicht (Resultierende und Moment 0) und geht wie eine äußere Last in f ein (Kontakt, Lastfälle)
        th = self._waermelast(dT_part, cells, cell_gp_mask, n_dof) if dT_part and n_schritte == 1 else None
        if th is not None:
            f_cpu += th["f"]
        # Lastschritte: Wärmelast je Schritt aus ΔT × Faktor (Standard: nur im letzten Schritt)
        th_schritte = [th]
        if n_schritte > 1:
            th_schritte = []
            for k_ in range(1, n_schritte + 1):
                dT_k = {}
                for bc_, q_, v_ in temp_eintraege:
                    fac_ = schritt_faktor(bc_, k_, n_schritte)
                    if fac_ != 0.0:
                        dT_k[q_] = dT_k.get(q_, 0.0) + fac_ * v_
                th_schritte.append(self._waermelast(dT_k, cells, cell_gp_mask, n_dof) if dT_k else None)

        def _schritt_eingabe(k_):
            """Lastschritte: äußere Knotenlast f_k = Σ Faktor_i(k)·f_i (+ Wärmelast des Schritts) und Verschiebungsvorgabe
            b_k = Σ Faktor_i(k)·b_i je Knoten (ohne Vorspannung)."""
            f_ = np.zeros(n_dof, dtype=np.float64)
            cb_ = np.zeros((n_points, 3), dtype=np.float64)
            for L_ in schritt_lasten:
                fac_ = schritt_faktor(L_["bc"], k_, n_schritte)
                if fac_ != 0.0:
                    f_[L_["fi"]] += fac_ * L_["fv"]
                    fr_ = schritt_frei(L_["bc"], k_)
                    cb_[L_["bi"]] += fac_ * (L_["bv"] if fr_ is None else L_["bv"] * ~np.asarray(fr_, dtype=bool))
            if th_schritte[k_ - 1] is not None:
                f_ += th_schritte[k_ - 1]["f"]
            return f_, cb_
        def _weg_soll_kraft(k_):
            """LG1: Sollkräfte k·s·w der Wegvorgaben im Mischverfahren im Schritt k (in f enthalten, aber keine äußere Last –
            sie gehören zur Reaktion der Wegvorgabe). Rückgabe (n_punkte, 3)."""
            out_ = np.zeros((n_points, 3), dtype=np.float64)
            for e_ in weg_soll:
                if e_["f"] is not None:
                    fac_ = schritt_faktor(e_["bc"], k_, n_schritte) if n_schritte > 1 else 1.0
                    out_[e_["f"][0]] += fac_ * e_["f"][1]
            return out_
        # Summe der äußeren Knotenlasten (Prüfung, v4.2.16); ohne die Sollkräfte der Wegvorgaben (LG1)
        self.f_resultierende = (f_cpu.reshape(-1, 3).sum(axis=0)
                                - sum((e_["f"][1].sum(axis=0) for e_ in weg_soll if e_["f"] is not None), np.zeros(3)))
        # Zellsuche der Lastverteilung (GPU-Raster über die ganze Bounding-Box) wird nicht mehr gebraucht: freigeben,
        # sonst fehlen bei großen Modellen (> 10 Mio. Voxel, 8 GB) einige 100 MB im PCG. Mit Zwischenspeicher für die
        # nächste Rechnung (Lastfall) behalten, solange das Netz klein genug ist.
        # TR2: _load_mapper entsteht erst mit einer Flächenlast – ohne Last (nur Lager + Wärme) gibt es ihn nicht
        _lm = getattr(self, "_load_mapper", None)
        if scache is not None and _lm is not None and n_cells <= MAPPER_KEEP_CELLS:
            scache["mapper"] = _lm
        waerme_mapper = _lm if waerme_bcs else None                   # TR1: Flächenpunkte der Wärme-Randbedingungen
        self._load_mapper = None
        import time
        try:
            from src.physics.multigrid import GeometricMultigrid
        except ImportError:
            from physics.multigrid import GeometricMultigrid
        t_setup = time.time()

        # 2. Zwangsbedingungen -> Knoten-Projektor P und vorgegebene Verschiebung g.
        #    u = g + y mit y im Bild von P;  löse  P K P y = P (f - K g).
        # Knoten ohne Element (verwaiste Punkte des Voxelgitters) festhalten -> keine Nullzeilen
        used = np.zeros(n_points, dtype=bool)
        used[cells.ravel()] = True

        def _projektion(cC):
            """Projektor P je Knoten, gesperrte Knoten, Pseudoinverse der Sperrmatrix, Knoten mit P ≠ I aus constr_C
            (Anfang; RK1/R5: je Lastschritt neu, wenn eine Wegvorgabe in einer Richtung frei wird)."""
            pr_ = np.tile(np.eye(3), (n_points, 1, 1))
            act_ = np.where(np.abs(cC).sum(axis=(1, 2)) > 0)[0]
            cp_ = None
            if len(act_):
                ev, V = np.linalg.eigh(cC[act_])
                locked = ev > 1e-6 * ev.max(axis=1, keepdims=True)           # gesperrte Richtungen
                Vl = V * locked[:, None, :]
                Pc = np.einsum('nik,njk->nij', Vl, Vl)
                pr_[act_] = np.eye(3) - Pc
                # LG1: in allen drei Richtungen gesperrt → P exakt 0 (aus Σ e eᵀ dreier Richtungen, z. B. Zylinder radial +
                # tangential + axial, blieben Rundungsreste ~1e-16 – der Knoten galt nicht als ganz gesperrt)
                pr_[act_[locked.all(axis=1)]] = 0.0
                inv_ev = np.where(locked, 1.0 / np.where(locked, ev, 1.0), 0.0)
                cp_ = np.einsum('nik,nk,njk->nij', V, inv_ev, V)
            pr_[~used] = 0.0
            # P != I nur an gesperrten (active) und verwaisten Knoten – alle anderen sind exakt I: nur diese Knoten prüfen
            # statt des dichten (n_punkte, 3, 3)-Feldes (Messhalterung 2,8 Mio. Knoten: 0,3 s weniger, Werte unverändert)
            chg_ = np.union1d(act_, np.where(~used)[0])
            Pch_ = pr_[chg_]
            na_ = np.zeros(n_points, dtype=bool)
            na_[chg_] = np.abs(Pch_ - np.eye(3)).sum(axis=(1, 2)) > 1e-12
            return pr_, act_, cp_, chg_, Pch_, na_
        # RP1 Fernpunkt nachgiebig: hält sonst nichts das Bauteil (Starrkörperbewegungen frei), wäre K singulär. Hilfslagerung
        # 3-2-1 an drei weit auseinanderliegenden freien Knoten (statisch bestimmt); ihre Reaktionen setzt rigid_couple mit
        # vorgegebenen Hilfsverschiebungen η exakt auf 0 – das Ergebnis hängt nicht von ihr ab.
        if rbe3s:
            P_e = np.asarray(self.voxel_mesh.points, dtype=np.float64)
            teile_e = sorted({int(p_) for rb_ in rbe3s for p_ in np.unique(node_part[rb_["knoten"]])})
            for p_ in teile_e:
                in_p = used & (node_part == p_)
                ip = np.where(in_p)[0]
                if len(ip) < 3:
                    continue
                c_ = P_e[ip].mean(axis=0)
                L_ = max(float(np.max(np.ptp(P_e[ip], axis=0))), 1e-12)
                r_ = (P_e[ip] - c_) / L_
                F_ = np.zeros((len(ip), 3, 6))
                F_[:, [0, 1, 2], [0, 1, 2]] = 1.0
                F_[:, 0, 4], F_[:, 0, 5] = r_[:, 2], -r_[:, 1]
                F_[:, 1, 3], F_[:, 1, 5] = -r_[:, 2], r_[:, 0]
                F_[:, 2, 3], F_[:, 2, 4] = r_[:, 1], -r_[:, 0]
                G_ = np.einsum("nia,nij,njb->ab", F_, constr_C[ip], F_)
                for rn_, rw_, _re, _rk in support_rows:
                    sel_ = np.isin(rn_[:, 0], ip)
                    if np.any(sel_):
                        ids_ = rn_[sel_].ravel()
                        r2 = (P_e[ids_] - c_) / L_
                        F2 = np.zeros((len(ids_), 3, 6))
                        F2[:, [0, 1, 2], [0, 1, 2]] = 1.0
                        F2[:, 0, 4], F2[:, 0, 5] = r2[:, 2], -r2[:, 1]
                        F2[:, 1, 3], F2[:, 1, 5] = -r2[:, 2], r2[:, 0]
                        F2[:, 2, 3], F2[:, 2, 4] = r2[:, 1], -r2[:, 0]
                        a_ = np.einsum("rnd,rnde->re", rw_[sel_], F2.reshape(int(sel_.sum()), 16, 3, 6))
                        G_ += a_.T @ a_
                ev_, V_ = np.linalg.eigh(G_)
                gehalten_ = ev_ > 1e-9 * max(float(ev_.max()), 1e-300) if ev_.max() > 0 else np.zeros(6, bool)
                n_frei_ = int(np.count_nonzero(~gehalten_))
                if n_frei_ == 0:
                    continue
                # Halten die gesperrten Richtungen der nachgiebigen Fernpunkte zusammen mit den übrigen Lagern alle sechs
                # Starrkörperbewegungen? Sonst wäre das Bauteil frei beweglich (gemessen: 6e9 mm statt Meldung)
                zeilen_ = [V_[:, i] for i in np.where(gehalten_)[0]]
                for rb_ in rbe3s:
                    for k_, g_ in enumerate(rb_["gesperrt"]):
                        if g_:
                            a6_ = np.einsum("ni,nia->a", rb_["t"][k_].reshape(-1, 3)[ip], F_)
                            if np.linalg.norm(a6_) > 0:
                                zeilen_.append(a6_ / np.linalg.norm(a6_))
                sv_ = np.linalg.svd(np.array(zeilen_), compute_uv=False) if zeilen_ else np.zeros(1)
                rang_ = int(np.count_nonzero(sv_ > 1e-6 * max(float(sv_.max()), 1e-300)))
                if rang_ < 6:
                    name_ = next((rb_["subtype"] for rb_ in rbe3s), "Fernpunkt")
                    raise ValueError(f"„{name_}“: in den freien Richtungen hält nichts das Bauteil – es wäre frei beweglich "
                                     f"({6 - rang_} von 6 Starrkörperbewegungen ungehalten). Mehr Richtungen sperren oder ein "
                                     "weiteres Lager setzen.")
                frei_k = ip[np.abs(constr_C[ip]).sum(axis=(1, 2)) == 0]
                if len(frei_k) < 3:
                    continue
                Pk = P_e[frei_k]
                ka = frei_k[np.argmax(np.linalg.norm(Pk - c_, axis=1))]
                kb = frei_k[np.argmax(np.linalg.norm(Pk - P_e[ka], axis=1))]
                e_ = (P_e[kb] - P_e[ka]) / max(np.linalg.norm(P_e[kb] - P_e[ka]), 1e-30)
                quer = Pk - P_e[ka]
                quer = quer - np.outer(quer @ e_, e_)
                kc = frei_k[np.argmax(np.linalg.norm(quer, axis=1))]
                n_ = np.cross(e_, P_e[kc] - P_e[ka])
                if np.linalg.norm(n_) < 1e-9 * L_ * L_:
                    continue
                n_ /= np.linalg.norm(n_)
                q_ = np.cross(n_, e_)
                for k_, dirs_ in ((ka, np.eye(3)), (kb, np.array([n_, q_])), (kc, n_[None, :])):
                    for d_ in dirs_:
                        constr_C[k_] += np.outer(d_, d_)
                        eich.append((int(k_), np.asarray(d_, dtype=np.float64)))
                print(f"    -> Fernpunkt nachgiebig: Bauteil {p_ + 1} sonst nicht ganz gehalten ({n_frei_} von 6 frei) – "
                      f"Hilfslagerung an Knoten {ka}, {kb}, {kc} (Reaktion wird auf 0 gesetzt)")
        proj_np, active, C_pinv, chg, P_chg, node_active = _projektion(constr_C)
        g_np = np.zeros((n_points, 3), dtype=np.float64)
        if C_pinv is not None:
            g_np[active] = np.einsum('nij,nj->ni', C_pinv, constr_b[active])  # (Mittelwert bei Mehrfachvorgaben)
        n_locked_dofs = int(np.round(3 * len(chg) - np.trace(P_chg, axis1=1, axis2=2).sum()))
        if n_locked_dofs == 0 and not support_rows and not nur_waerme:
            print("WARNUNG: Keine Lagerung definiert – das Modell kann sich frei bewegen (Starrkörperbewegung).")
            self._warn("warnung", "Keine Lagerung",
                       "Es ist keine Lagerung definiert – das Modell kann sich frei bewegen (Starrkörperbewegung).")

        # 3. Kontakt zwischen Bauteilen (Baugruppe)
        cm = None
        kontakt_mapper = None                                        # Zellsuche für das große Gleiten (neu_paaren)
        kraft_option = any(bool(c_.get("gleit_gross")) and c_.get("type") in ("frictionless", "frictional")
                           for c_ in self.contacts)                  # Kontakt-Option „großes Gleiten möglich“ (KS6)
        # GW2 (Anwender): Startfrage „Zwischenschritte rechnen?“ mit Ja → Kontakte mit „zwischenschritte“: großes Gleiten
        # an, jeder Lastschritt in mindestens so vielen Teilschritten, wie das Kennzeichen angibt (Startfrage 5 oder 10;
        # True = ZWISCHEN_TEILE) – Stellungen zum Abspielen
        zwischen_erzwungen = any(bool(c_.get("zwischenschritte")) and c_.get("type") in ("frictionless", "frictional")
                                 for c_ in self.contacts)
        kraft_aus_zwischen = False   # GW2: Kontakt-Option nur wegen der Startfrage eingeschaltet (Kraftvorgabe ohne Weg)
        zwischen_teile = max([ZWISCHEN_TEILE if c_.get("zwischenschritte") is True else int(c_.get("zwischenschritte"))
                              for c_ in self.contacts if c_.get("zwischenschritte")
                              and c_.get("type") in ("frictionless", "frictional")] or [ZWISCHEN_TEILE])
        if self.multi and self.contacts and len(self.cad_parts_meshes) >= self.n_parts:
            self._stage("Kontakt (Geometrie)")
            cmesh = (self.contact_meshes if self.contact_meshes is not None and len(self.contact_meshes) >= self.n_parts
                     else self.cad_parts_meshes)
            # Großes Gleiten (KS3, Doku 25 § 19): Wegvorgabe an einem Kontaktbauteil über GROSS_SCHWELLE Voxel
            gleitweg = self._gleitweg_kontakt(n_schritte)
            if gleitweg <= GROSS_SCHWELLE * float(np.min(self.h)):
                gleitweg = 0.0
            if zwischen_erzwungen:
                # GW2: Zwischenschritte gewünscht – Zuschnitt aus dem echten Weg (Wegvorgaben UND Bewegung am Fernpunkt,
                # Drehung × Abstand), nicht pauschal GROSS_KRAFT_RESERVE (30 Voxel ≈ 8 mm: an der Spindel zwei Gewindegänge
                # → Gegenpunkte auf falschen Flanken, Querkraft 39 kN). Ohne jede Bewegung: Reserve wie „großes Gleiten möglich“.
                gw_ = self._gleitweg_kontakt(n_schritte, mit_fernpunkt=True)
                if gw_ > 0.0:
                    gleitweg = max(gleitweg, gw_, GROSS_SCHWELLE * float(np.min(self.h)) * 1.01)
                    print(f"Zwischenschritte: Weg der Kontaktpartner bis {gw_:.3f} mm (mit Fernpunkt-Bewegung) – "
                          "großes Gleiten mit diesem Weg")
                else:
                    self.contacts = [dict(c_, gleit_gross=True) if c_.get("type") in ("frictionless", "frictional") else c_
                                     for c_ in self.contacts]
                    kraft_option = True
                    kraft_aus_zwischen = True             # Teilschritte nach der Startfrage (5/10), nicht GROSS_KRAFT_TEILE
            # Kontakt-Geometrie je Netz nur einmal (Paket Z6): Netz, Werkstoffe, Voxelgröße und Kontaktdefinitionen
            # stecken schon in der Prüfsumme des Zwischenspeichers (_setup_begin), hier noch die Bauteilnetze des Kontakts
            # VB1: Platzhalter des feinen Bauteilnetzes (fein_netz) über ihr Kennzeichen, ohne zu vernetzen
            ckey = (tuple(id(m) for m in cmesh), tuple(netz_schluessel(m) for m in cmesh),
                    tuple(float(m["E"]) for m in self.part_mats), round(gleitweg, 9), bool(kraft_option))
            hit = scache.get("contact") if scache is not None else None
            if hit is not None and hit[0] == ckey:
                cm = hit[1]
                cm.reset()
                print(f"Kontakt-Geometrie aus dem Zwischenspeicher: {cm.n_points} Punkte, {cm.n_coupling} "
                      f"Kopplungspunkte, {cm.n_rows} Zeilen")
            else:
                cm = ContactModel(self.contacts, cmesh, self.voxel_mesh, cells,
                                  [m["E"] for m in self.part_mats], self.h,
                                  mapper=scache.get("mapper") if scache is not None else None, gleitweg=gleitweg)
                if scache is not None:
                    scache["contact"] = (ckey, cm)
                    if scache.get("mapper") is None and n_cells <= MAPPER_KEEP_CELLS:
                        scache["mapper"] = cm.mapper                 # Anzeige und weitere Lastfälle nutzen ihn
                kontakt_mapper = cm.mapper
                cm.mapper = None                                     # nicht doppelt über den Zwischenspeicher halten
            try:                                                     # KB1 (N19/N27): Kontakte ohne Fläche nie still
                from src.physics.contact import kontakt_texte
            except ImportError:
                from physics.contact import kontakt_texte
            for lvl_, tit_, txt_ in kontakt_texte(cm.defs, self.contacts):
                if not any(w_.get("text") == txt_ for w_ in self.model_warnings):   # je Kontakt eine Meldung
                    self.model_warnings.append({"level": lvl_, "title": tit_, "text": txt_, "bc_key": None,
                                                "_id": (None, txt_)})
            if cm.n_rows == 0:
                cm = None
            elif cm._gm:
                if kontakt_mapper is None:
                    kontakt_mapper = scache.get("mapper") if scache is not None else None
                if kontakt_mapper is None:
                    try:
                        from src.physics.field_mapping import VoxelFieldMapper
                    except ImportError:
                        from physics.field_mapping import VoxelFieldMapper
                    kontakt_mapper = VoxelFieldMapper(self.voxel_mesh)
                if gleitweg > 0.0:
                    print(f"Großes Gleiten: Wegvorgabe bis {gleitweg:.3f} mm an Kontaktbauteilen (> {GROSS_SCHWELLE:g} Voxel) – "
                          f"Lastschritte in Teilschritten zu höchstens {GROSS_TEILWEG:g} Voxel, Gegenpunkte je Teilschritt neu")
                if kraft_option:
                    print(f"Großes Gleiten (Kontakt-Option): Lastschritte mit geänderter Last in mindestens {GROSS_KRAFT_TEILE} "
                          "Teilschritten über den Lastanteil, Gegenpunkte je Teilschritt neu")
                ue_ = getattr(cm, "anfang_ueberschneidung", None) if cm is not None else None
                if ue_ is not None and ue_["tiefe"] > float(np.min(self.h)):
                    # KR2 (N4c): tiefe Anfangsüberschneidung (mehr als ein Voxel) – mit großem Gleiten findet die Paarsuche
                    # die eingedrungenen Punkte nicht sicher (P18 nach Offset +0,5 mm: 0,4 mm, Kontaktrunden ohne Fortschritt)
                    o_ = ue_["ort"]
                    ue_text = (f"Kontakt {ue_['kontakt'] + 1}: Die Bauteile überschneiden sich schon vor der Bewegung um bis zu "
                               f"{ue_['tiefe']:.2f} mm (bei x = {o_[0]:.2f}, y = {o_[1]:.2f}, z = {o_[2]:.2f} mm, "
                               f"{ue_['tiefe'] / float(np.min(self.h)):.1f} Voxel).")
                    print("WARNUNG: " + ue_text)
                    self._warn("warnung", "Bauteile überschneiden sich am Anfang",
                               ue_text + " Beim großen Gleiten kann die Rechnung eine so tiefe Überschneidung nicht sicher "
                               "auflösen. Bitte Geometrie prüfen – z. B. verschiebt „Offset“ in „Geometrie anpassen“ auch "
                               "die anschließenden Flächen (Schrägen, Rundungen) mit.")
        elif self.multi and not self.contacts:
            print("Hinweis: Baugruppe ohne Kontaktdefinition – die Bauteile sind nicht miteinander verbunden.")
            self._warn("warnung", "Baugruppe ohne Kontakt",
                       "Die Baugruppe hat keine Kontaktdefinition – die Bauteile sind nicht miteinander verbunden."
                       + (" Paare „nur Wärme“ verbinden mechanisch nicht." if self.waerme_kontakte else ""))

        # Wärmerechnung (TR1, Doku 60 § 2.2, Doku 21 „Wärmerechnung im Modus Rapid“): eigener skalarer Löser (physics/waerme.py) auf demselben Netz
        # (Randzellen, Flächenpunkte, Verbund-Kopplungspunkte) vor der Mechanik; der Mechanik-Löser bleibt unverändert
        waerme_felder = None
        if waerme_an:
            self._stage("Temperatur berechnen")
            try:
                from src.physics.waerme import WaermeRapid, schritt_faktoren
                from src.physics.field_mapping import VoxelFieldMapper as _VFM
            except ImportError:
                from physics.waerme import WaermeRapid, schritt_faktoren
                from physics.field_mapping import VoxelFieldMapper as _VFM
            if waerme_mapper is None:
                waerme_mapper = (scache.get("mapper") if scache is not None else None) or kontakt_mapper
            if waerme_mapper is None:
                waerme_mapper = _VFM(self.voxel_mesh)
                if scache is not None and n_cells <= MAPPER_KEEP_CELLS:
                    scache["mapper"] = waerme_mapper
            # TR2: Paare „nur Wärme“ – eigenes Kontaktmodell nur mit Kopplungspunkten (keine mechanischen Zeilen)
            cm_w = None
            if self.multi and self.waerme_kontakte and len(self.cad_parts_meshes) >= self.n_parts:
                cmesh_w = (self.contact_meshes if self.contact_meshes is not None
                           and len(self.contact_meshes) >= self.n_parts else self.cad_parts_meshes)
                wkey = (tuple(id(m) for m in cmesh_w), tuple(netz_schluessel(m) for m in cmesh_w),
                        repr([(c_.get("part_a"), c_.get("part_b"), c_.get("search"), c_.get("faces_a"), c_.get("faces_b"))
                              for c_ in self.waerme_kontakte]))
                hit_w = scache.get("waerme_kontakt") if scache is not None else None
                if hit_w is not None and hit_w[0] == wkey:
                    cm_w = hit_w[1]
                else:
                    cm_w = ContactModel(self.waerme_kontakte, cmesh_w, self.voxel_mesh, cells,
                                        [m["E"] for m in self.part_mats], self.h, mapper=waerme_mapper, nur_kopplung=True)
                    cm_w.mapper = None
                    if scache is not None:
                        scache["waerme_kontakt"] = (wkey, cm_w)
            n_w = schrittzahl(list(self.bcs) + waerme_bcs)
            wr = WaermeRapid(self, cells, node_part, cell_gp_mask, waerme_mapper, cm=cm, bezug=self.bezugstemperatur,
                             n_schritte=n_w, cm_waerme=cm_w)
            waerme_felder = wr.rechne(waerme_bcs)
            self._hinweis_e_von_t(waerme_felder, node_part)
            if nur_waerme:
                waerme_mapper = None
                return self._nur_waerme_ergebnis(waerme_felder, cells, node_part, cell_volume_fraction)
            # TR2 (Doku 47 „Temperaturfeld“): das Temperaturfeld wirkt als Wärmedehnung – ΔT = T − T_Bezug je Knoten,
            # Last an den 27 Integrationspunkten; überlagert ΔT je Bauteil. Lastschritte: Feld des jeweiligen Schritts (Faktoren
            # der Wärme-Randbedingungen; Schritte ohne Wärme-Randbedingung ohne Feld, gleiche Faktoren = gleiches Feld)
            if n_schritte == 1:
                th_f = self._waermelast_feld(waerme_felder["nodal_delta_t"], cells, cell_gp_mask, n_dof, node_part)
                if th_f is not None:
                    f_cpu += th_f["f"]
                    th = self._th_kombinieren(th, th_f, node_part)
                    th_schritte = [th]
            else:
                mit_q = bool(self.waerme_quellen or getattr(self, "waerme_halten", None))   # WB1: Halten wie Quelle
                felder_k = {schritt_faktoren(waerme_bcs, n_w, n_w, mit_q): waerme_felder["nodal_delta_t"]}
                for k_ in range(1, n_schritte + 1):
                    fak_ = schritt_faktoren(waerme_bcs, k_, n_w, mit_q)
                    if not any(fak_):
                        continue
                    if fak_ not in felder_k:
                        felder_k[fak_] = wr.rechne(waerme_bcs, schritt=k_)["nodal_delta_t"]
                    th_f = self._waermelast_feld(felder_k[fak_], cells, cell_gp_mask, n_dof, node_part)
                    if th_f is not None:
                        th_schritte[k_ - 1] = self._th_kombinieren(th_schritte[k_ - 1], th_f, node_part)
                del felder_k
            waerme_mapper = None

        # Lastschritte über Lastfälle hinweg (L2b, Doku 48 § 3.5): sind Randbedingungen, Lager, Schrauben und die Lasten der
        # Schritte 1…m in diesem Lastfall dieselben wie in einer früheren Rechnung auf demselben Modell (kumulative Prüfsumme je
        # Schritt über die tatsächlichen Eingaben: Knotenlast, Verschiebungsvorgabe, Wärmelast, Lager, Schrauben), wird der
        # Zustand nach Schritt m aus dem Zwischenspeicher übernommen (u-Warmstart, Kontaktzustand mit S_p, Schraubenskalierung,
        # Ergebnisdaten der Schritte) statt neu gerechnet. Nicht bei starrer Kopplung (Zustand mit Faktor-Gedächtnis) und nicht
        # in der Topologie; nur bis LASTSCHRITT_KEEP_CELLS Voxel (CPU-Speicher).
        ls_digest = None                  # kumulative Prüfsummen der Schritte 1…N−1 (None = nicht zwischenspeichern)
        ls_rest = None                    # übernommene Schritte 1…m (Liste der Einträge) oder None
        if (n_schritte > 1 and scache is not None and not rigids and self.elem_density is None
                and n_cells <= LASTSCHRITT_KEEP_CELLS and not (cm is not None and cm._gm)
                and not any(schritt_frei(b_, k_) for b_, _i, _X in weg_X for k_ in range(1, n_schritte + 1))):   # großes Gleiten: Zustand je Teilschritt
            import hashlib

            def _spdig(h_, v_):
                v_ = np.ascontiguousarray(v_, dtype=np.float64).ravel()
                nz_ = np.flatnonzero(v_)
                h_.update(nz_.tobytes())
                h_.update(v_[nz_].tobytes())
            hb = hashlib.md5()
            hb.update(repr([(i_, self._support_key(bc_)) for i_, bc_ in enumerate(self.bcs)
                            if bc_.get("type") == "support"]).encode())
            hb.update(np.ascontiguousarray(chg).tobytes())
            hb.update(np.ascontiguousarray(P_chg).tobytes())
            for r_ in support_rows:
                for a_ in r_:
                    hb.update(np.ascontiguousarray(a_).tobytes())
            for b_ in bolts:
                hb.update(repr((float(b_["F"]), int(b_["schritt"]), int(b_["part"]), float(b_["area"]))).encode())
                _spdig(hb, b_["f_pre"])
            hb.update(repr((n_cells, n_points, cm is not None)).encode())
            ls_digest = []
            for k_ in range(1, n_schritte):
                f_, cb_ = _schritt_eingabe(k_)
                hb = hb.copy()
                _spdig(hb, f_)
                _spdig(hb, cb_)
                th_ = th_schritte[k_ - 1]
                if th_ is not None:
                    _spdig(hb, th_["f"])
                    hb.update(repr((np.asarray(th_["s"]).tolist(), sorted(th_["dT"].items()))).encode())
                ls_digest.append(hb.hexdigest())
            lst = scache.setdefault("lastschritte", {})
            m_ = 0
            for k_ in range(1, n_schritte):
                e_ = lst.get(k_)
                if e_ is None or e_["digest"] != ls_digest[k_ - 1] or (e_["cm"] is None) != (cm is None):
                    break
                m_ = k_
            if m_ > 0:
                ls_rest = [lst[k_] for k_ in range(1, m_ + 1)]
                if cm is not None:
                    cm.zustand_setzen(ls_rest[-1]["cm"])               # Zustand nach Schritt m (inkl. w, S_p, Richtungen)
                    cm.w_gpu = wp.array(cm.w.reshape(cm.n_rows, 48), dtype=wp.float64)
                print(f"Lastschritte aus dem Zwischenspeicher: Schritte 1…{m_} übernommen (gleiche Randbedingungen, Lager, "
                      f"Schrauben und Lasten), gerechnet wird ab Schritt {m_ + 1} von {n_schritte}")

        # Schwache Stabilisierungsfedern für Bauteile ohne eigene Lagerung (nur über Kontakt gehalten): verhindert
        # eine singuläre Matrix, solange der Kontakt offen ist. Steifigkeit 1e-9·E·h je Knoten → Reaktionskraft
        # vernachlässigbar (wird ausgegeben).
        # Ebenso für Bauteile, die nur elastisch gebettet sind (RK1, R8: die Bettung wirkt nur normal, Verschieben/Drehen in der
        # Bettungsebene wäre sonst frei).
        # OP1 (R9): maßgeblich ist, ob die Lager des Bauteils alle sechs Starrkörperbewegungen sperren (Rang der Sperrungen
        # auf den Starrkörpermoden), nicht nur, ob es überhaupt ein Lager hat – ein Bügel mit gleitender Seitenfläche (nur
        # Normale gesperrt) bekam keine Federn, der PCG lief ins Leere (Residuum 8e7).
        # SK1: die Prüfung läuft für JEDES Bauteil bzw. jede Gruppe von Bauteilen, die über Verbund
        # zusammenhängen (vorher nur bei Baugruppen/Bettung – ein einzelnes Bauteil mit Zylinderlager „tangential frei“ und
        # Drehlast „konvergierte“ auf 379 mm). Treibt die Last eine freie Bewegung an und hält auch kein Kontakt die Gruppe,
        # bricht die Rechnung vor dem PCG mit Meldung in Worten ab; sonst Federn nur in den freien Starrkörperbewegungen
        # (M3: vorher 1e-9·E·h an jedem Knoten in alle Richtungen → trugen in Baugruppen 0,3–0,6 % der Last).
        spring_np = np.zeros(n_points)              # Kennzeichen: Knoten mit Moden-Federn (Ausgabe „nur über Kontakt gehalten“)
        moden = None
        kontakt_teile = set()                       # KR4: auch für die RP1-Prüfung der Kopplungen (_beweglich_pruefen)
        if not nur_waerme:
            try:
                from src import starrkoerper as SK
                from src.physics.starrmoden_gpu import ModenFedern
            except ImportError:
                import starrkoerper as SK
                from physics.starrmoden_gpu import ModenFedern
            P_all = np.asarray(self.voxel_mesh.points, dtype=np.float64)
            n_t = self.n_parts if self.multi else 1
            eltern_ = list(range(n_t))

            def _w(i_):
                while eltern_[i_] != i_:
                    i_ = eltern_[i_]
                return i_
            kontakt_teile = set()                    # Bauteile an einem Kontakt ohne Verbund (Kontakt hält erst in der Iteration)
            if self.multi:
                for c_ in self.contacts:
                    a_, b_ = int(c_.get("part_a", -1)), int(c_.get("part_b", -1))
                    if not (0 <= a_ < n_t and 0 <= b_ < n_t) or a_ == b_:
                        continue
                    if c_.get("type", "bonded") == "bonded":
                        eltern_[_w(a_)] = _w(b_)
                    else:
                        kontakt_teile.update((a_, b_))
            gruppen_ = {}
            for p in range(n_t):
                gruppen_.setdefault(_w(p), []).append(p)
            lasten_ = [f_cpu] if n_schritte == 1 else [_schritt_eingabe(k_)[0] for k_ in range(1, n_schritte + 1)]
            achsen_ = []                              # Zylinderlager: Achse für die Meldung („Drehung um die Achse der Bohrung …“)
            for bc_ in self.bcs:
                if self._is_cylindrical(bc_):
                    try:
                        x0_, ax_, _r, _s = self._cylinder_axis(bc_)
                        achsen_.append((self._bc_label(bc_), ax_, x0_))
                    except Exception:
                        pass
            mod_gr = []
            for _g, teile_ in sorted(gruppen_.items()):
                in_p = (used & np.isin(node_part, teile_)) if self.multi else used
                ip = np.where(in_p)[0]
                if len(ip) < 3:
                    continue
                c_, L_ = SK.bezug(P_all[ip])
                G_ = np.zeros((6, 6))
                gl = ip[np.abs(constr_C[ip]).sum(axis=(1, 2)) > 0]
                if len(gl):
                    F_ = SK.modus_matrix(P_all[gl], c_, L_)
                    G_ += np.einsum("nia,nij,njb->ab", F_, constr_C[gl], F_)
                for rn_, rw_, _re, _rk in support_rows:
                    sel_ = np.isin(rn_[:, 0], ip)
                    if np.any(sel_):
                        a_ = np.einsum("rnd,rnde->re", rw_[sel_],
                                       SK.modus_matrix(P_all[rn_[sel_].ravel()], c_, L_).reshape(int(sel_.sum()), 16, 3, 6))
                        G_ += a_.T @ a_
                B_, n_frei = SK.freie_moden(G_)
                if n_frei == 0:
                    continue
                wer_ = ("Das Bauteil" if not self.multi else
                        ("Bauteil " if len(teile_) == 1 else "Die über Verbund verbundenen Bauteile ")
                        + ", ".join(str(t_ + 1) for t_ in teile_))
                texte_ = SK.beschreibe(B_, c_, L_, achsen_)
                mit_kontakt = any(t_ in kontakt_teile for t_ in teile_)
                if mit_kontakt and n_frei == 6 and cm is not None:
                    self._kontakt_haelt_pruefen(cm, teile_, lasten_, ip, wer_, SK)
                treibt_ = any(SK.treibt_an(B_, P_all[ip], np.asarray(f_).reshape(-1, 3)[ip], c_, L_) for f_ in lasten_)
                if treibt_ and not mit_kontakt:
                    raise ValueError(SK.meldung_abbruch(wer_, texte_))
                Fm_ = SK.modus_matrix(P_all[ip], c_, L_)
                E_ = max(self.part_mats[t_]["E"] for t_ in teile_) if self.multi else self.part_mats[0]["E"]
                mod_gr.append((ip, SK.m_orthonormal(B_, Fm_), c_, L_, STAB_KAPPA * E_ * float(np.mean(self.h)), teile_))
                spring_np[ip] = 1.0
                print(f"Hinweis: {wer_} " + ("hat keine eigene Lagerung" if n_frei == 6 else
                                            f"ist durch seine Lager nicht ganz gehalten ({n_frei} von 6 "
                                            "Starrkörperbewegungen frei: " + SK.text_frei(texte_) + ")")
                      + (" außer der elastischen Bettung (wirkt nur senkrecht)" if np.any(bettung_nodes & in_p) else "")
                      + (" – der Kontakt hält es erst in der Iteration" if mit_kontakt else "")
                      + f" – schwache Federn nur in diesen Richtungen ({STAB_KAPPA:g}·E·h je Knoten).")
                if not mit_kontakt:
                    self._warn("hinweis", f"Frei beweglich: {wer_}", SK.hinweis_unbelastet(wer_, texte_))
            if mod_gr:
                moden = ModenFedern(P_all, mod_gr)
        has_springs = moden is not None

        elements_gpu = wp.array(cells, dtype=int, ndim=2)
        # RK2: Sammelplan Knoten ← (Element, Ecke): Operator, Diagonale und Knotenkräfte summieren je Knoten in fester
        # Reihenfolge statt mit Atomics (gleiche Eingabe – bitgleiches Ergebnis, Doku 27 § 5.15)
        el_plan = SM.element_plan(cells)
        # Projektoren nur für Knoten mit P != I (gelagert, gleitend, verwaist): spart n_punkte·72 Byte und die
        # Lese-Zugriffe auf alle Knoten je Operatoranwendung (Doku 44 § 8.4, Speicher). Dichtes Feld nur im Jacobi-Rückfall.
        proj_act_np = chg[np.any(P_chg != np.eye(3)[None], axis=(1, 2))].astype(np.int32)
        n_proj_act = len(proj_act_np)
        proj_act_idx_gpu = wp.array(proj_act_np, dtype=wp.int32) if n_proj_act else None
        proj_act_val_gpu = wp.array(proj_np[proj_act_np], dtype=wp.mat33d) if n_proj_act else None
        proj_dense = [None]

        def project(v):
            if n_proj_act:
                wp.launch(kernel=project_active_kernel, dim=n_proj_act, inputs=[v, proj_act_idx_gpu, proj_act_val_gpu])
        # Federzeilen: Kontakt (veränderlich) + Lager an der echten Fläche (fest), gemeinsam in Operator und Multigrid
        if support_rows:
            sr_nodes = np.concatenate([r_[0] for r_ in support_rows])
            sr_w = np.concatenate([r_[1] for r_ in support_rows])
            sr_elems = np.concatenate([r_[2] for r_ in support_rows])
            sr_k = np.concatenate([r_[3] for r_ in support_rows])
        else:
            sr_nodes = np.zeros((0, 16), np.int64); sr_w = np.zeros((0, 16, 3)); sr_elems = np.zeros((0, 2), np.int64)
            sr_k = np.zeros(0)
        has_rows = cm is not None or len(sr_k) > 0

        def rows_struct():
            if cm is None:
                return sr_nodes, sr_w, sr_elems
            return (np.concatenate([cm.nodes, sr_nodes]), np.concatenate([cm.w.reshape(cm.n_rows, 16, 3), sr_w]),
                    np.concatenate([cm.elems, sr_elems]))

        def rows_k():
            return sr_k if cm is None else np.concatenate([cm.k_effective(), sr_k])

        k_gpu = None
        if has_rows:
            _rn, _rw, _ = rows_struct()
            rows_nodes_gpu = wp.array(_rn.astype(np.int32), dtype=wp.int32)
            rows_w_gpu = wp.array(_rw.reshape(len(_rn), 48), dtype=wp.float64)
            n_rows_all = len(_rn)
            k_gpu = wp.array(rows_k(), dtype=wp.float64)

        def gpu_dot(a, b):
            return float(wp.utils.array_inner(a, b))

        def apply_K(v, out):
            """out = K_eff v (Elemente + Kontaktfedern + Stabilisierungsfedern), ohne Projektion."""
            out.zero_()
            wp.launch(kernel=SM.ap64_kernel, dim=el_plan.n,
                      inputs=[el_plan.ziel, el_plan.ptr, el_plan.ent, elements_gpu, self.Ke_gpu, self.Ke_custom_gpu,
                              self.cell_to_custom_idx_gpu, self.elem_mat_gpu, v, out])
            if has_rows:
                SM.zeilen_anwenden64(rows_nodes_gpu, rows_w_gpu, k_gpu, v, out)
            if has_springs:
                moden.apply(v, out)

        def apply_A(v, out):
            """out = P K v  (v liegt bereits im Bild von P)."""
            apply_K(v, out)
            project(out)

        def apply_A_mixed(v, out):
            """Wie apply_A, Elementprodukt in float32 (Summe float64); Federzeilen/Knotenfedern bleiben float64.
            Nur in den PCG-Iterationen; Residuum wird alle PCG_REFRESH Iterationen exakt (float64) neu gebildet."""
            out.zero_()
            lv0 = mg.levels[0]
            wp.launch(kernel=SM.ap_mixed_kernel, dim=el_plan.n,
                      inputs=[el_plan.ziel, el_plan.ptr, el_plan.ent, elements_gpu, lv0.Ke_std, lv0.Ke_custom,
                              lv0.custom_idx, lv0.elem_mat, v, out])
            if has_rows:
                SM.zeilen_anwenden64(rows_nodes_gpu, rows_w_gpu, k_gpu, v, out)
            if has_springs:
                moden.apply(v, out)
            project(out)

        self._stage("Multigrid-Aufbau")
        # 4. Vorkonditionierer: geometrisches Multigrid (float32), Fallback Jacobi
        mg = None
        # Gitterindizes außerhalb des try: ein Überlauf der Gitterschlüssel (21 Bit/Achse) ist ein Fehler des Modells
        # (ValueError aus virtual_ijk), kein Grund für den stillen Jacobi-Fallback
        if scache is not None and "node_ijk" in scache:
            node_ijk = scache["node_ijk"]                           # gleiches Netz: Gitterindizes wiederverwenden
        else:
            pts64 = self.voxel_mesh.points.astype(np.float64)
            origin = pts64[used].min(axis=0)
            node_ijk = np.round((pts64 - origin) / self.h).astype(np.int64)
            node_ijk, _ = virtual_ijk(node_ijk, node_part)          # Bauteile getrennt (Baugruppe)
            if scache is not None:
                scache["node_ijk"] = node_ijk
        mg_state = None                                             # Eintrag im Zwischenspeicher (Hierarchie + Zustand)
        # übernommener Zustand mit gedrehten Zeilenrichtungen (Gleiten in den Vorschritten): Hierarchie neu mit diesen Gewichten
        ls_w_geaendert = bool(ls_rest and cm is not None and not np.array_equal(cm.w, cm._w0))
        try:
            # Wiederverwendung der Hierarchie (Lastfälle): nur bei exakt gleichen Eingaben (Prüfsumme), sonst Neuaufbau
            import hashlib
            digest = sdigest = None
            if scache is not None:
                # Struktur (Gitter, Lager, Randzellen-Lage) und Zahlen (Werkstoff-Klassen, Matrizen) getrennt: bei gleicher
                # Struktur und anderen Zahlen (Topologie: Dichtestufen) bleibt die Hierarchie, nur die Zahlen werden neu
                hs = hashlib.md5()
                _rn, _rw, _re = rows_struct() if has_rows else (None, None, None)
                for arr_ in (active, proj_np[active], cell_to_custom_idx >= 0, _rn, _rw, _re):
                    if arr_ is not None:
                        hs.update(str(np.shape(arr_)).encode())
                        hs.update(np.ascontiguousarray(arr_).tobytes())
                hs.update(repr((n_points, n_cells)).encode())
                sdigest = hs.hexdigest()
                hh = hashlib.md5()
                hh.update(sdigest.encode())
                for arr_ in (elem_mat, cell_to_custom_idx, self.Ke_std_np):
                    hh.update(str(np.shape(arr_)).encode())
                    hh.update(np.ascontiguousarray(arr_).tobytes())
                if len(Ke_custom) and Ke_custom.nbytes <= (64 << 20):    # Inhalt (kleine Muster-Tabelle) …
                    hh.update(np.ascontiguousarray(Ke_custom).tobytes())
                    kc_id = 0
                else:                                                    # … sonst Objekt-Identität (Randzellen-Cache)
                    kc_id = id(Ke_custom) if len(Ke_custom) else 0
                hh.update(repr((len(Ke_custom), kc_id)).encode())
                digest = hh.hexdigest()
            ms = scache.get("mg") if scache is not None else None
            if (ms is not None and ms["mg"] is not None and ms["digest"] != digest and ms.get("sdigest") == sdigest
                    and bool(has_rows) == bool(ms["mg"].has_contact) and not (has_rows and (ms["dirty"] or ls_w_geaendert))):
                try:                                                 # gleiche Struktur, andere Zahlen: nur Zahlen neu
                    ms["mg"].update_numbers(self.Ke_std_np, Ke_custom, cell_to_custom_idx, elem_mat)
                    ms["digest"] = digest
                    if has_rows:                                 # TO5: mit Kontaktzeilen (gleiche Struktur, in sdigest)
                        ms["kd"] = None                          # update_contact unten erzwingen (Paare, Diagonale, grob)
                except Exception:
                    import traceback
                    traceback.print_exc()
                    ms["mg"] = None                                  # unbrauchbar -> Neuaufbau unten
            if ms is not None and ms["digest"] == digest and ms["mg"] is not None:
                mg_state = ms
                mg = ms["mg"]
                if has_rows:
                    if ms["dirty"] or ls_w_geaendert:               # Reibung hat die Zeilenrichtungen geändert
                        mg.set_contact(*rows_struct())
                        ms["dirty"], ms["kd"] = False, None
                    k0 = rows_k()
                    kd = hashlib.md5(np.ascontiguousarray(k0, dtype=np.float64).tobytes()).hexdigest()
                    if ms.get("kd") != kd:                          # Steifigkeiten wie im Zustand der Hierarchie: nichts zu tun
                        mg.update_contact(k0)
                        ms["kd"] = kd
                print("Multigrid: Hierarchie aus dem Zwischenspeicher (gleiche Lager, Werkstoffe, Zeilen)")
            else:
                if scache is not None:
                    scache.pop("mg", None)          # alte Hierarchie freigeben, bevor die neue GPU-Speicher belegt
                    ms = None
                mg = GeometricMultigrid(cells, node_ijk, self.Ke_std_np, Ke_custom, cell_to_custom_idx, proj_np,
                                        node_active, elem_mat=elem_mat, elements_gpu=elements_gpu, plan0=el_plan)
                k0 = None
                if has_rows:
                    mg.set_contact(*rows_struct())
                    k0 = rows_k()
                    mg.update_contact(k0)
                if scache is not None:
                    mg_state = scache["mg"] = {"mg": mg, "digest": digest, "sdigest": sdigest, "dirty": False,
                                               "kd": None if k0 is None else
                                               hashlib.md5(np.ascontiguousarray(k0, dtype=np.float64).tobytes()).hexdigest()}
            if ls_w_geaendert and mg_state is not None:
                mg_state["dirty"] = True                            # die nächste Rechnung beginnt wieder mit w0
            r32 = wp.zeros(n_dof, dtype=wp.float32)
            z32 = wp.zeros(n_dof, dtype=wp.float32)
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"WARNUNG: Multigrid-Aufbau fehlgeschlagen ({e}) – verwende Jacobi-Vorkonditionierer (langsamer).")
            mg = None
            mg_state = None
            if scache is not None:
                scache.pop("mg", None)
            proj_dense[0] = wp.array(proj_np, dtype=wp.mat33d)
            diag_gpu = wp.zeros(n_dof, dtype=wp.float64)
            wp.launch(kernel=SM.diag64_kernel, dim=el_plan.n,
                      inputs=[el_plan.ziel, el_plan.ptr, el_plan.ent, self.Ke_gpu, self.Ke_custom_gpu,
                              self.cell_to_custom_idx_gpu, self.elem_mat_gpu, diag_gpu])

        def precondition(r, z):
            if mg is not None:
                wp.launch(kernel=f64_to_f32_kernel, dim=n_dof, inputs=[r, r32])
                mg.precondition(r32, z32)
                wp.launch(kernel=f32_to_f64_kernel, dim=n_dof, inputs=[z32, z])
                # Suchrichtung exakt in den zulässigen Raum (Bild von P): bei schrägen Lagern liegt die
                # Multigrid-Ausgabe (float32, Projektoren nur je Element) nicht exakt darin -> p^T P K p kein
                # Energiemaß mehr, PCG brach ab (H4: p^T K p < 0 in Iteration 1, auch in v3.2)
                project(z)
            else:
                wp.launch(kernel=jacobi_proj_kernel, dim=n_points, inputs=[r, diag_gpu, proj_dense[0], z])

        print(f"Solver-Setup (Lager, Multigrid) in {time.time() - t_setup:.2f}s")
        q_gpu = wp.zeros(n_dof, dtype=wp.float64)
        stage_name = ["Solver (PCG)"]

        # Vorgegebene Verschiebungen mit gemeinsamem Starrkörperanteil t (z. B. beide Enden um 100 mm verschoben):
        # g sitzt nur auf den gesperrten Knoten, K g ist dann riesig (Sprung um t über eine Voxelschicht) und das
        # Abbruchkriterium relativ zu ‖P(f − K g)‖ wird entsprechend grob (Lösung nur auf ~1e-3 genau). Gleichwertig:
        # t auf ALLE Knoten legen (K t = 0 bis auf Federn), an den gesperrten Richtungen weiter genau g. Gewählt wird
        # automatisch die Variante mit der kleineren rechten Seite (Roadmap A1, Doku 21 § Starrkörperanteil).
        def _g_heben(g_in, f_in):
            """Vorgabe g und Last f → g mit Starrkörperanteil auf allen Knoten, wenn die rechte Seite damit kleiner wird."""
            if not (len(active) and np.any(g_in)):
                return g_in
            Pc_all = np.eye(3) - proj_np[active]                              # gesperrte Richtungen je Knoten
            t_rb, *_ = np.linalg.lstsq(Pc_all.sum(axis=0), g_in[active].sum(axis=0), rcond=None)
            if np.linalg.norm(t_rb) > 0:
                g_lift = np.zeros_like(g_in)
                g_lift[used] = t_rb
                g_lift[active] = g_in[active] + np.einsum('nij,j->ni', proj_np[active], t_rb)
                g_lift[~used] = 0.0

                def _rhs_norm(gv):
                    r_ = wp.array(f_in, dtype=wp.float64)
                    apply_K(wp.array(gv.ravel(), dtype=wp.float64), q_gpu)
                    wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[r_, wp.float64(-1.0), q_gpu, r_])
                    project(r_)
                    return np.sqrt(gpu_dot(r_, r_))
                n_old, n_new = _rhs_norm(g_in), _rhs_norm(g_lift)
                if n_new < n_old:
                    print(f"Vorgegebene Verschiebung: Starrkörperanteil ({t_rb[0]:.3g}, {t_rb[1]:.3g}, {t_rb[2]:.3g}) mm "
                          f"auf alle Knoten gelegt (rechte Seite {n_old:.2e} -> {n_new:.2e})")
                    return g_lift
            return g_in
        if n_schritte == 1:
            g_np = _g_heben(g_np, f_cpu)

        def _schritt_last(k_):
            """Lastschritte: äußere Last im Schritt k (Σ Faktor·f_i + Wärmelast des Schritts, ohne Vorspannung) und
            vorgegebene Verschiebung g des Schritts. N = 1: Last und g wie ohne Schritte."""
            if n_schritte == 1:
                return f_cpu, g_np
            f_, cb_ = _schritt_eingabe(k_)
            g_ = np.zeros((n_points, 3), dtype=np.float64)
            if C_pinv is not None:
                g_[active] = np.einsum('nij,nj->ni', C_pinv, cb_[active])
            return f_, _g_heben(g_, f_)

        pcg_mixed_ok = [True]       # False, sobald das fp32-Produkt die Toleranz nicht erreicht hat (Rückfall float64)
        pcg_tol = [None]            # Toleranz einer Kontakt-Zwischenrunde (None = Standard)
        n_teile_b = int(node_part.max(initial=0)) + 1

        _bt = {}                    # Kräftebilanz auf der GPU (SP1 M3): Bauteilnummern, Ausgabe der Summen

        def _bauteil_summen(v_gpu):
            """
            Summen je Bauteil (n_Bauteile × 3) eines Knotenvektors t auf der GPU (SP1 M3, vorher Kopie des ganzen Vektors
            auf die CPU und numpy je Prüfung, K4 0,8 s): Σ t, Σ R, Σ max(R, 0), Σ min(R, 0) mit dem gesperrten Anteil
            R = (I − P) t an den projizierten Knoten (Projektor des laufenden Lastschritts, derselbe wie project()).
            Zur CPU gehen nur 4 · 3 · n_Bauteile Zahlen.
            """
            # RK2: Segmentsummen in fester Reihenfolge (vorher Teilsummen je Block mit Atomics → Streuung von Lauf zu Lauf)
            if "bs" not in _bt:
                _bt["bs"] = SM.BauteilSummen(node_part, n_teile_b)
            return _bt["bs"].rechne(v_gpu, proj_act_idx_gpu if n_proj_act else None, proj_act_val_gpu)

        def run_pcg(f_np, g_nodes, y0=None):
            """
            Löst P K P y = P (f - K g), gibt (u = y + g, y) als GPU-Arrays (float64) und Konvergenzinfo zurück.
            y0: Startwert (Warmstart, z.B. aus der vorigen Kontakt-Iteration). Abbruch relativ zu ‖P(f − K g)‖.
            """
            has_g = bool(np.any(g_nodes))
            g_gpu = wp.array(np.asarray(g_nodes, dtype=np.float64).ravel(), dtype=wp.float64) if has_g else None
            r_gpu = wp.array(f_np, dtype=wp.float64)
            if has_g:
                apply_K(g_gpu, q_gpu)
                wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[r_gpu, wp.float64(-1.0), q_gpu, r_gpu])
            project(r_gpu)
            b_norm2 = gpu_dot(r_gpu, r_gpu)
            if not np.isfinite(b_norm2):
                # RK1: ungültige rechte Seite (z. B. NaN aus den Kontaktgrößen) – nicht 150 Runden mit NaN rechnen
                raise NumerikFehler("Die Lastseite des Gleichungssystems enthält ungültige Zahlen (NaN).")
            mixed = mg is not None and PCG_MIXED and pcg_mixed_ok[0] and n_cells >= PCG_MIXED_MIN_CELLS
            use_mixed = [mixed]                              # wird bei Rückfall auf float64 abgeschaltet
            b_gpu = wp.clone(r_gpu) if mixed else None      # P (f - K g) für das exakte Residuum

            self._stage(stage_name[0])
            start_time = time.time()
            zero_load = b_norm2 == 0
            if y0 is not None and not zero_load:
                x_gpu = wp.clone(y0)
                apply_A(x_gpu, q_gpu)
                wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[r_gpu, wp.float64(-1.0), q_gpu, r_gpu])
            else:
                x_gpu = wp.zeros(n_dof, dtype=wp.float64)
            z_gpu = wp.zeros(n_dof, dtype=wp.float64)
            p_gpu = wp.zeros(n_dof, dtype=wp.float64)

            precondition(r_gpu, z_gpu)
            wp.copy(p_gpu, z_gpu)
            rsold = gpu_dot(r_gpu, z_gpu)

            # Last 0 (RK1: Entlastungsschritt): Lösung y = 0, NICHT der Warmstart des Vorschritts (bis v5.2.0
            # wurde y0 unverändert zurückgegeben – der Schritt zeigte die Verformung des Vorschritts)
            ref = b_norm2 if not zero_load else 1.0
            max_iters = 5000 if mg is not None else 30000
            # Kontakt: genauer lösen – die Kontaktkräfte werden aus k·g aktualisiert, Lösungsrauschen ginge direkt ein
            # (GW2: gröbere Toleranz geprüft und verworfen – Schnapphaken-Kraftspitze +37 %, siehe KONTAKT_PCG_TOL)
            tol = (KONTAKT_PCG_TOL if cm is not None else 1e-6) if mg is not None else 1e-4
            if pcg_tol[0] is not None:
                tol = max(tol, pcg_tol[0])                   # Kontakt-Zwischenrunde (CONTACT_TOL_LOOSE)
            r_dot_r = gpu_dot(r_gpu, r_gpu)
            rel_residual = 0.0 if zero_load else float(np.sqrt(r_dot_r / ref))
            converged = zero_load or rel_residual < tol
            n_iters = 0
            n_bilanz = [0]
            pf_sum = [None]
            f_nz = [None]

            def bilanz():
                """
                Kräftebilanz je Bauteil (OP1, Doku 25 § 20): Das relative Residuum bezieht sich auf ‖P(f − K g)‖. Mit einem
                sehr steifen Bauteil unter Wegvorgabe (Option „starr“: E × 1000) ist diese Norm riesig (P18: ~1e9 N), die
                Toleranz erlaubte dann am weichen Bauteil einen Kraftrest von ~19 N bei 3 N übertragener Kraft (Lagerkraft
                falsch, Kontaktänderungen unter der Schwelle → PCG nach 0 Iterationen). Geprüft wird daher zusätzlich die
                Summe der ungleichgewichtigen Knotenkräfte je Bauteil gegen die größte übertragene Kraft (Lagerkräfte und
                Lasten je Bauteil). Rückgabe: Faktor für die Toleranz (1.0 = Bilanz in Ordnung).
                """
                if n_bilanz[0] >= PCG_BILANZ_MAX:
                    return 1.0
                n_bilanz[0] += 1
                # z und q sind an dieser Stelle frei (z wird danach neu vorkonditioniert, q in der nächsten Iteration
                # neu gebildet) – kein zusätzlicher GPU-Speicher; f nur dünn besetzt auf der GPU (Lasten, Kontaktkräfte)
                if f_nz[0] is None:
                    f_ = np.asarray(f_np, dtype=np.float64).ravel()
                    nz_ = np.flatnonzero(f_).astype(np.int32)
                    f_nz[0] = (wp.array(nz_, dtype=wp.int32), wp.array(f_[nz_], dtype=wp.float64), len(nz_))
                fi_, fv_, fn_ = f_nz[0]
                if pf_sum[0] is None:                                                  # Σ P f je Bauteil (einmal)
                    z_gpu.zero_()
                    if fn_:
                        wp.launch(sparse_add_kernel, dim=fn_, inputs=[z_gpu, fi_, fv_, wp.float64(1.0)])
                    s_, r_, _, _ = _bauteil_summen(z_gpu)
                    pf_sum[0] = s_ - r_
                wp.copy(z_gpu, x_gpu)
                if has_g:
                    wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[x_gpu, wp.float64(1.0), g_gpu, z_gpu])
                apply_K(z_gpu, q_gpu)
                wp.copy(z_gpu, q_gpu)                                                  # t = K u − f
                if fn_:
                    wp.launch(sparse_add_kernel, dim=fn_, inputs=[z_gpu, fi_, fv_, wp.float64(-1.0)])
                s_, r_, rp_, rm_ = _bauteil_summen(z_gpu)
                rest = s_ - r_                                                         # Σ P(K u − f) = −Residuum je Bauteil
                # Maßstab: einseitige Summen der Lagerkräfte R = (I − P) t je Bauteil und Richtung (Zugstab mit Wurzel und
                # Wegvorgabe am selben Bauteil: die Summe wäre 0) und die Summe der Lasten je Bauteil
                F_ref = max(float(np.max(rp_)), float(np.max(-rm_)), float(np.max(np.linalg.norm(pf_sum[0], axis=1))))
                rest_max = float(np.max(np.linalg.norm(rest, axis=1)))
                # Rundungsgrenze: unter 1e-13·‖P(f − K g)‖ ist der Rest nicht mehr aufzulösen (ganz offener Kontakt, nichts
                # übertragen) – dann nicht weiter verschärfen
                if rest_max <= max(PCG_BILANZ_TOL * F_ref, PCG_BILANZ_TOL_MIN * float(np.sqrt(ref))):
                    return 1.0
                quote = rest_max / max(F_ref, 1e-300)
                fak = float(np.clip(0.3 * PCG_BILANZ_TOL / quote, 1e-4, 0.5))
                print(f"Kräftebilanz: Rest {quote:.1e} der übertragenen Kraft {F_ref:.3g} N – Toleranz "
                      f"{tol:.0e} → {max(tol * fak, PCG_BILANZ_TOL_MIN):.0e}")
                return fak

            if converged and not zero_load:
                fak_ = bilanz()
                if fak_ < 1.0:
                    tol = max(tol * fak_, PCG_BILANZ_TOL_MIN)
                    converged = False

            # Skalare (α, β, p·q, r·z) bleiben auf der GPU: je Iteration nur noch die Synchronisation für das
            # Residuum (r·r), statt drei (p·q, r·r, r·z). Rechnung und Abbruch wie zuvor (Doku 44 § 8.3, N10).
            d_rsold = wp.array([rsold], dtype=wp.float64)
            d_pq = wp.zeros(1, dtype=wp.float64)
            d_rr = wp.zeros(1, dtype=wp.float64)
            d_rz = wp.zeros(1, dtype=wp.float64)
            d_alpha = wp.zeros(1, dtype=wp.float64)
            d_beta = wp.zeros(1, dtype=wp.float64)
            d_bad = wp.zeros(1, dtype=wp.float64)
            def exact_residual():
                """r = P (f - K g) - P K x in float64 (ersetzt das mitgeführte Residuum; Doku 44 § 8.4)."""
                apply_A(x_gpu, q_gpu)
                wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[b_gpu, wp.float64(-1.0), q_gpu, r_gpu])

            prev_rel = rel_residual           # exaktes Residuum bei der letzten Auffrischung (Fortschrittsprüfung)
            best_rel, best_i = rel_residual, 0    # Stillstand (GW1): bestes Residuum und seine Iteration
            stillstand = False
            for i in range(0 if converged else max_iters):
                n_iters = i + 1
                (apply_A_mixed if use_mixed[0] else apply_A)(p_gpu, q_gpu)       # q = P K p
                wp.utils.array_inner(p_gpu, q_gpu, out=d_pq)
                wp.launch(kernel=pcg_alpha_kernel, dim=1, inputs=[d_rsold, d_pq, d_alpha, d_bad])
                wp.launch(kernel=vec_axpy_dev_kernel, dim=n_dof, inputs=[x_gpu, d_alpha, 1.0, p_gpu, x_gpu])
                wp.launch(kernel=vec_axpy_dev_kernel, dim=n_dof, inputs=[r_gpu, d_alpha, -1.0, q_gpu, r_gpu])
                refreshed = False
                rel_rec = None                            # mitgeführtes Residuum vor dem Ersetzen (nur bei Auffrischung)
                if use_mixed[0] and (i + 1) % PCG_REFRESH == 0:
                    wp.utils.array_inner(r_gpu, r_gpu, out=d_rr)
                    rel_rec = float(np.sqrt(float(d_rr.numpy()[0]) / ref))
                    exact_residual()
                    refreshed = True
                wp.utils.array_inner(r_gpu, r_gpu, out=d_rr)
                r_dot_r = float(d_rr.numpy()[0])          # einzige Synchronisation der Iteration
                if d_bad.numpy()[0] != 0.0:
                    # P K P ist positiv (semi-)definit. <= 0 / NaN heißt: singuläres System
                    # (Starrkörperbewegung, fehlende/ungenügende Lagerung) oder numerischer Zusammenbruch.
                    # (α war 0: x und r sind unverändert)
                    pq_ = float(d_pq.numpy()[0])
                    print(f"FEHLER: PCG-Zusammenbruch in Iteration {i+1} (p^T K p = {pq_:.3e}). "
                          "Modell ausreichend gelagert?")
                    if not np.isfinite(pq_):
                        raise NumerikFehler(f"Gleichungslöser: ungültige Zahlen (NaN) in Iteration {i + 1}.")
                    break
                if not np.isfinite(r_dot_r):
                    raise NumerikFehler(f"Gleichungslöser: ungültiges Residuum (NaN) in Iteration {i + 1}.")
                rel_residual = float(np.sqrt(r_dot_r / ref))
                if use_mixed[0] and not refreshed and rel_residual < tol:
                    # Abbruch nur auf dem exakten Residuum (das mitgeführte weicht um die fp32-Produktfehler ab)
                    rel_rec = rel_residual
                    exact_residual()
                    wp.utils.array_inner(r_gpu, r_gpu, out=d_rr)
                    r_dot_r = float(d_rr.numpy()[0])
                    rel_residual = float(np.sqrt(r_dot_r / ref))
                if self.progress is not None:
                    self.progress.iteration(i + 1, rel_residual, tol)
                if rel_residual < tol:
                    fak_ = bilanz()
                    if fak_ >= 1.0:
                        converged = True
                        break
                    tol = max(tol * fak_, PCG_BILANZ_TOL_MIN)          # Kräftebilanz je Bauteil noch nicht erfüllt
                if rel_residual < PCG_STILLSTAND_FAKTOR * best_rel:
                    best_rel, best_i = rel_residual, i
                elif (i - best_i >= PCG_STILLSTAND_FENSTER and tol < PCG_STILLSTAND_MAX
                      and rel_residual < PCG_STILLSTAND_MAX and not (use_mixed[0] and not refreshed)):
                    # Stillstand (GW1): Kräftebilanz entscheidet; erfüllt → abschließen, sonst neues Fenster
                    best_i = i
                    if n_bilanz[0] < PCG_BILANZ_MAX and bilanz() >= 1.0:
                        print(f"Hinweis: Gleichungslöser steht still bei rel. Residuum {rel_residual:.2e} (Ziel {tol:.0e}, "
                              f"seit {PCG_STILLSTAND_FENSTER} Iterationen keine Besserung um {1 - PCG_STILLSTAND_FAKTOR:.0%}); Kräftebilanz je Bauteil "
                              f"erfüllt – Schritt abgeschlossen (Iteration {i + 1}).")
                        converged = stillstand = True
                        break
                slow = refreshed and rel_residual > PCG_MIN_PROGRESS * prev_rel
                if refreshed:
                    prev_rel = rel_residual
                if use_mixed[0] and rel_rec is not None and (rel_rec < tol or rel_residual > PCG_STAGNATION * rel_rec
                                                             or slow):
                    # Das mitgeführte Residuum meldet Konvergenz, das exakte nicht, oder beide laufen auseinander: der
                    # Boden des fp32-Produkts liegt über der Toleranz (verschiebungsdominierte Aufgaben, ‖K‖‖u‖ ≫ ‖f‖,
                    # z. B. Welle unter Torsion, ν → 0,5). Rest in float64, sauberer Neustart mit dem exakten
                    # Residuum (Doku 44 § 8.4).
                    use_mixed[0] = False
                    pcg_mixed_ok[0] = False
                    print(f"Hinweis: fp32-Produkt erreicht Toleranz nicht (exakt {rel_residual:.2e}) – "
                          f"weiter in float64 ab Iteration {i + 1}.")
                    precondition(r_gpu, z_gpu)
                    wp.copy(p_gpu, z_gpu)
                    d_rsold.fill_(gpu_dot(r_gpu, z_gpu))
                    continue
                precondition(r_gpu, z_gpu)
                wp.utils.array_inner(r_gpu, z_gpu, out=d_rz)
                wp.launch(kernel=pcg_beta_kernel, dim=1, inputs=[d_rz, d_rsold, d_beta])
                wp.launch(kernel=vec_axpy_dev_kernel, dim=n_dof, inputs=[z_gpu, d_beta, 1.0, p_gpu, p_gpu])
                if (i+1) % 100 == 0:
                    print(f"Iter {i+1}: rel. Residuum = {rel_residual:.3e}")

            if converged:
                print(f"-> PCG Konvergiert nach {n_iters} Iterationen! (rel. Residuum: {rel_residual:.2e}, Dauer: {time.time()-start_time:.2f}s)")
            else:
                # Vorher wurde ein NICHT konvergiertes Ergebnis kommentarlos als Lösung ausgegeben
                print(f"WARNUNG: PCG NICHT konvergiert nach {n_iters} Iterationen (rel. Residuum {rel_residual:.3e} > {tol:.0e}). Ergebnisse sind unzuverlässig!")
            # Gesamtverschiebung u = y + g
            if not has_g:
                return x_gpu, x_gpu, converged, n_iters, rel_residual     # u = y (nur gelesen)
            u_gpu = wp.zeros(n_dof, dtype=wp.float64)
            wp.launch(kernel=vec_add_kernel, dim=n_dof, inputs=[x_gpu, wp.float64(1.0), g_gpu, u_gpu])
            return u_gpu, x_gpu, converged, n_iters, rel_residual

        # Kraftgesteuerte Schraubenvorspannung: Lösungen je Schraube überlagern, Skalierung so, dass in
        # jeder Schraube (Querschnitt in Schraubenmitte) exakt die vorgegebene Kraft wirkt. Mit Kontakt gilt die
        # Überlagerung je Kontakt-Iteration (dort ist das Teilproblem linear) – die Skalierung wird jedes Mal neu
        # bestimmt, der Kontaktzustand berücksichtigt also die Vorspannung.
        Bc = get_hexahedron_B_center(self.h)

        def axial_force(u_flat, b):
            """Axialkraft in Schraubenmitte aus der Verschiebung: volumengewichtetes Mittel der Axialspannung über die
            Integrationspunkte im Material (∫σ dV / ∫dV, wie die Steifigkeit) mal Querschnitt."""
            ue = u_flat.reshape(-1, 3)[cells[b["sec_cells"]]].reshape(-1, 24)
            sig = np.einsum('mij,mj->mi', b["sec_Bint"], ue) @ b["C"].T     # (M, 6) ∫σ dV je Zelle
            a = b["axis"]
            s_ax = (sig[:, 0] * a[0] ** 2 + sig[:, 1] * a[1] ** 2 + sig[:, 2] * a[2] ** 2
                    + 2 * (sig[:, 3] * a[0] * a[1] + sig[:, 4] * a[1] * a[2] + sig[:, 5] * a[0] * a[2]))
            return float(np.sum(s_ax) / max(float(np.sum(b["sec_vol"])), 1e-30)) * b["area"]

        def kraft_waerme(b, th_):
            """Wärmedehnung der Schraube (W1): Anfangsspannung −s·m trägt −s·A zur Axialkraft bei (unabhängig von u).
            WR1 (TR2-Rest): mit Temperaturfeld s im Messquerschnitt (Zellen sec_cells, gewichtet wie axial_force mit dem
            Volumen im Material) statt des Mittels über das ganze Schraubenbauteil (Kopf und Mutter eingeschlossen) – bei
            einem Temperaturgefälle längs der Schraube wich das ab. ΔT je Bauteil (konstant): s des Bauteils wie bisher."""
            if th_ is None or b["part"] >= len(th_["s"]):
                return 0.0
            s_c = th_.get("s_cell")
            if s_c is not None and len(b["sec_cells"]):
                v_ = np.asarray(b["sec_vol"], dtype=np.float64)
                s_m = float(np.sum(np.asarray(s_c)[b["sec_cells"]] * v_) / max(float(np.sum(v_)), 1e-30))
                return -s_m * b["area"]
            return -float(th_["s"][b["part"]]) * b["area"]

        for b in bolts:
            mid = b["mid"]
            sel = np.abs(b["proj"] - mid) < 0.75 * self.L
            b["sec_cells"] = b["cells"][sel] if np.any(sel) else b["cells"]
            b["sec_Bint"] = b["Bint"][sel] if np.any(sel) else b["Bint"]
            b["sec_vol"] = b["vol"][sel] if np.any(sel) else b["vol"]
            b["F_th"] = kraft_waerme(b, th)
        warm = {"ext": None, "pre": [None] * len(bolts), "rig": [[None] * len(rg["free"]) for rg in rigids]}
        bolt_ctrl = list(range(len(bolts)))     # Lastschritte: Schrauben, die im laufenden Schritt angezogen werden
        schritt_k = [1]                         # laufender Lastschritt
        if ls_rest:                             # Zustand nach Schritt m aus dem Zwischenspeicher (Schraubenskalierung, Warmstarts)
            for b_, sc_ in zip(bolts, ls_rest[-1]["scales"]):
                b_["scale"] = sc_
            if ls_rest[-1]["warm_ext"] is not None:
                warm["ext"] = wp.array(ls_rest[-1]["warm_ext"], dtype=wp.float64)
            for j_, w_ in enumerate(ls_rest[-1]["warm_pre"]):
                if w_ is not None:
                    warm["pre"][j_] = wp.array(w_, dtype=wp.float64)
        if rigids and bolts:
            print("Hinweis: starre Kopplung und Schraubenvorspannung zusammen – die Vorspannlösungen halten die gekoppelte "
                  "Fläche fest (Näherung).")

        def _reaction(u_np, f_np):
            """Lagerkräfte der gesperrten Knoten: K_eff u − f (je Knoten, N)."""
            apply_K(wp.array(np.asarray(u_np, dtype=np.float64), dtype=wp.float64), q_gpu)
            return q_gpu.numpy().reshape(-1, 3) - np.asarray(f_np, dtype=np.float64).reshape(-1, 3)

        def _beweglich_pruefen(sols, rows, P_, f_np=None):
            """RP1: hält nichts das Bauteil in einer freien Richtung einer Kopplung (Gelenk/Fernpunkt/starre Kopplung ohne
            weiteres Lager), folgt das ganze Bauteil der Einheitsbewegung u_k der Fläche als Starrkörper: u_k = r_k auf allen
            seinen Knoten. Gemessen (Doku 33 RP1): frei beweglich → Kopplungsmatrix trotzdem gut konditioniert (14), Lösung
            10⁸ mm. Prüfung: kleinster Abstand ‖(U − R)c‖ / ‖R c‖ über alle Kombinationen c der freien Richtungen (R = Starr-
            körperfelder auf den Knoten der Bauteile der Fläche, U = Lösungen); < 1e-3 → Fehlermeldung statt Unsinn."""
            for j, rg in enumerate(rigids):
                ks = [i for i, (jj, _d) in enumerate(rows) if jj == j]
                if not ks:
                    continue
                m_ = np.isin(node_part, np.unique(node_part[rg["nodes"]])) & used
                rel_ = P_[m_] - rg["Xr"]
                Rm = np.stack([(rows[i][1][:3][None, :] + np.cross(rows[i][1][3:][None, :], rel_)).ravel() for i in ks], axis=1)
                Um = np.stack([np.asarray(sols[i]).reshape(-1, 3)[m_].ravel() for i in ks], axis=1)
                _Q, T_ = np.linalg.qr(Rm)
                if np.min(np.abs(np.diag(T_))) <= 1e-12 * np.max(np.abs(np.diag(T_))):
                    continue                                   # Richtungen linear abhängig (z. B. Fläche auf der Achse)
                _U, sv_, Vt_ = np.linalg.svd(np.linalg.solve(T_.T, (Um - Rm).T).T, full_matrices=False)
                s_min = float(sv_.min())
                print(f"    Kopplung {j + 1}: Abstand der freien Richtungen zur Starrkörperbewegung {s_min:.3g} "
                      "(< 1e-3 = frei beweglich)")
                if s_min < 1e-3:
                    name = rg.get("subtype") or "Kopplung"
                    # SK1: treibt die Last die freie Bewegung nicht an (Arbeit der Knotenlast und der Kopplungs-
                    # last an ihr ≈ 0), rechnet Rapid wie Exact mit Hinweis weiter: die Bewegung wird auf 0 gesetzt
                    frei_ = []
                    for i_s in np.where(sv_ < 1e-3)[0]:
                        c_ = np.linalg.solve(T_, Vt_[i_s])                 # Kombination der freien Richtungen
                        mot = (Rm @ c_).reshape(-1, 3)
                        sk_ = max(float(np.linalg.norm(mot, axis=1).max()), 1e-300)
                        c_, mot = c_ / sk_, mot / sk_                       # größte Knotenbewegung 1 mm
                        arb = 0.0
                        bez = float(np.linalg.norm(np.concatenate([rg["F"], rg["M"]])))
                        if f_np is not None:
                            fm = np.asarray(f_np, dtype=np.float64).reshape(-1, 3)[m_]
                            arb += float(np.sum(fm * mot))
                            bez += float(np.linalg.norm(fm, axis=1).sum())
                        arb += float(sum(ck * (rows[i][1] @ np.concatenate([rg["F"], rg["M"]])) for ck, i in zip(c_, ks)))
                        cv = np.zeros(len(rows))
                        cv[ks] = c_
                        if bez > 0.0 and abs(arb) > 1e-6 * bez:
                            teile_j = {int(t_) for t_ in np.unique(node_part[m_])}
                            if cm is not None and teile_j & kontakt_teile:
                                # KR4 (GW2-Zusatztests): nur über Kontakt MIT Anfangsspiel gehalten (Welle in Buchse, Kolben
                                # mit Querkraft, Zahnwelle mit Flankenspiel) – der Kontakt hält erst, wenn das Spiel zu ist.
                                # Schwache Feder in dieser Bewegung (Steifigkeit: die treibende Last verschiebt um
                                # KOPPEL_STAB_WEG Voxel), nur solange der Kontakt dagegen weicher ist (rigid_couple)
                                kap_ = abs(arb) / (KOPPEL_STAB_WEG * float(np.mean(self.h)))
                                warm.setdefault("kstab", []).append({"cv": cv, "kappa": kap_, "name": name, "n": 0})
                                print(f"Hinweis: „{name}“: freie Richtung nur über Kontakt gehalten – schwache Feder "
                                      f"{kap_:.4g} N/mm, bis der Kontakt anliegt")
                                continue
                            raise ValueError(f"„{name}“: in den freien Richtungen hält nichts das Bauteil, und die Last treibt "
                                             "diese Bewegung an – es wäre frei beweglich (Starrkörperbewegung). Mehr "
                                             "Richtungen sperren oder ein weiteres Lager setzen.")
                        frei_.append(cv)
                    if not frei_:
                        continue
                    warm.setdefault("mech", []).extend(frei_)
                    self._warn("hinweis", f"Frei beweglich: {name}",
                               f"„{name}“: in den freien Richtungen hält nichts das Bauteil, die Last treibt diese Bewegung "
                               "aber nicht an – sie wird auf 0 gesetzt (wie im Modus Exact).")
                    print(f"Hinweis: „{name}“ frei beweglich, die Last treibt das nicht an – Bewegung auf 0 gesetzt")

        def rigid_couple(f_np, u_ext):
            """Starre Kopplungen: u = u_0 + Σ q_k u_k. u_0 = Lösung mit festgehaltenen Flächen, u_k = Fläche um eine
            Einheits-Starrkörperbewegung k (3 Verschiebungen, 3 Drehungen um X_r) verschoben. q aus dem Gleichgewicht:
            Kraft und Moment (um X_r), die die Kopplung auf das Bauteil überträgt, = F und M.
            RP1 Fernpunkt nachgiebig: dazu je gesperrter Richtung k die Lösung zur Einheitslast t_k (Unbekannte λ_k =
            Kopplungskraft) mit der Bedingung t_kᵀ u = Wert_k; Hilfslagerung (eich): je Richtung die Lösung zur Einheits-
            verschiebung (Unbekannte η) mit der Bedingung „Reaktion dort = 0“. Alle Unbekannten aus einem Gleichungssystem."""
            P_ = self.voxel_mesh.points.astype(np.float64)
            sols, rows = [], []         # Lösungen je freier Starrkörperbewegung; Zeilen (Kopplung, Richtung im 6er-Raum)
            for j, rg in enumerate(rigids):
                rel = P_[rg["nodes"]] - rg["Xr"]
                for k, d_k in enumerate(rg["free"]):
                    g_k = np.zeros_like(g_np)
                    g_k[rg["nodes"]] = d_k[:3][None, :] + np.cross(d_k[3:][None, :], rel)
                    wk = warm["rig"][j][k]
                    xk, warm["rig"][j][k], ck, nk, _ = run_pcg(np.zeros(n_dof), g_k, wk)
                    stats["iters"] += nk
                    stats["converged"] = stats["converged"] and ck
                    sols.append(xk.numpy())
                    rows.append((j, d_k))
            n_rig = len(sols)
            lasten = [None] * n_rig                         # Last je Basislösung (None = 0)
            lam_idx = []                                    # (Fernpunkt j, Richtung k) je λ-Spalte
            for j, rb in enumerate(rbe3s):
                for k in range(6):
                    if not rb["gesperrt"][k]:
                        continue
                    wk = warm.setdefault("rbe3", {}).get((j, k))
                    xk, w_neu, ck, nk, _ = run_pcg(rb["t"][k], np.zeros_like(g_np), wk)
                    warm["rbe3"][(j, k)] = w_neu
                    stats["iters"] += nk
                    stats["converged"] = stats["converged"] and ck
                    sols.append(xk.numpy())
                    lasten.append(rb["t"][k])
                    lam_idx.append((j, k))
            for i_e, (n_e, d_e) in enumerate(eich):
                g_k = np.zeros_like(g_np)
                g_k[n_e] = d_e
                wk = warm.setdefault("eich", {}).get(i_e)
                xk, w_neu, ck, nk, _ = run_pcg(np.zeros(n_dof), g_k, wk)
                warm["eich"][i_e] = w_neu
                stats["iters"] += nk
                stats["converged"] = stats["converged"] and ck
                sols.append(xk.numpy())
                lasten.append(None)

            def resultant(r):
                out = []
                for rg in rigids:
                    rr = r[rg["nodes"]]
                    out += list(rr.sum(axis=0)) + list(np.cross(P_[rg["nodes"]] - rg["Xr"], rr).sum(axis=0))
                return np.asarray(out)
            # Gleichungen: Anteil der übertragenen Kraft/des Moments (um X_r) in der freien Richtung = Vorgabe (Kopplung:
            # F und M; Gelenk: Moment 0 in den freien Drehrichtungen)
            W = np.zeros((len(rows), 6 * len(rigids)))
            for i_, (j, d_k) in enumerate(rows):
                W[i_, 6 * j:6 * j + 6] = d_k
            if rows and not warm.get("beweglich_geprueft"):
                _beweglich_pruefen(sols[:n_rig], rows, P_, f_np)
                warm["beweglich_geprueft"] = True
            n_b = len(sols)
            if n_b:
                r0 = _reaction(u_ext, f_np)
                rs = [_reaction(s_, np.zeros(n_dof) if l_ is None else l_) for s_, l_ in zip(sols, lasten)]
                zeilen, rechts = [], []
                if rows:
                    target = np.concatenate([np.concatenate([rg["F"], rg["M"]]) for rg in rigids])
                    zeilen.append(W @ np.stack([resultant(r_) for r_ in rs], axis=1))
                    rechts.append(W @ (target - resultant(r0)))
                    for st_ in warm.get("kstab") or []:
                        # KR4: Steifigkeit des Systems gegen die freie Bewegung (Amplitude a, q = a·cv, größte Knotenbewegung
                        # a mm) aus den Einheitslösungen dieser Runde (enthalten die Kontaktfedern). Ist der Kontakt
                        # mindestens so steif wie die Hilfsfeder, entfällt sie (Ergebnis ohne Feder). Sonst Feder; liegt der
                        # Kontakt noch nicht an, halbiert sie sich je Runde (Weg verdoppelt sich, bis das Spiel zu ist)
                        cv_ = st_["cv"]
                        k_c = float(cv_ @ zeilen[0][:, :n_rig] @ cv_)
                        if k_c >= st_["kappa"]:
                            if st_.get("aktiv"):
                                print(f"    Kontakt hält „{st_['name']}“ (Steifigkeit {k_c:.4g} N/mm) – Hilfsfeder entfällt")
                            st_["aktiv"] = False
                            continue
                        if st_.get("aktiv"):
                            st_["kappa"] *= 0.5
                            st_["n"] += 1
                            if st_["n"] > KOPPEL_STAB_HALB:
                                raise ValueError(f"„{st_['name']}“: in den freien Richtungen hält nichts das Bauteil – auch "
                                                 "der Kontakt nicht (er schließt nicht). Mehr Richtungen sperren, ein weiteres "
                                                 "Lager setzen oder Kontaktflächen und Spiel prüfen.")
                        st_["aktiv"] = True
                        nn_ = float(cv_ @ cv_)
                        zeilen[0][:, :n_rig] += st_["kappa"] * np.outer(cv_, cv_) / nn_ ** 2
                        print(f"    Hilfsfeder „{st_['name']}“ {st_['kappa']:.4g} N/mm (Kontakt {k_c:.4g} N/mm)")
                for j, k in lam_idx:                         # t_kᵀ u = Wert_k
                    t_ = rbe3s[j]["t"][k]
                    zeilen.append(np.array([[float(t_ @ s_) for s_ in sols]]))
                    rechts.append(np.array([float(rbe3s[j]["c"][k]) - float(t_ @ u_ext)]))
                for n_e, d_e in eich:                        # Reaktion der Hilfslagerung = 0
                    zeilen.append(np.array([[float(d_e @ r_[n_e]) for r_ in rs]]))
                    rechts.append(np.array([-float(d_e @ r0[n_e])]))
                mech_ = warm.get("mech", [])
                if mech_ and rows:
                    # SK1: unbelastete freie Bewegung (Mechanismus) = 0 statt Abbruch. Die Gleichgewichtszeile in dieser
                    # Richtung ist ≈ 0 (Rauschen) – sie wird durch die Bedingung „Bewegung = 0“ ersetzt (Zeilen auf das
                    # Komplement der Mechanismus-Richtungen gedreht), sonst verstärkt die Zeilenskalierung das Rauschen
                    # (gemessen: Gelenk Punkt + Rolle 0,0078 statt 0,0089 mm)
                    Cm = np.array(mech_)
                    _u, _s, Vh_ = np.linalg.svd(Cm)
                    Nc = Vh_[len(mech_):].T                   # Basis des Komplements (len(rows) × (len(rows) − m))
                    zeilen[0] = Nc.T @ zeilen[0]
                    rechts[0] = Nc.T @ rechts[0]
                    for cv in mech_:
                        zeilen.append(np.concatenate([cv, np.zeros(n_b - len(cv))])[None, :])
                        rechts.append(np.zeros(1))
                A = np.vstack(zeilen)
                rhs = np.concatenate(rechts)
                try:
                    # RP1: frei bewegliche Richtung erkennen – Kondition der zeilen- und spaltenweise skalierten Matrix (Kraft,
                    # Moment, Weg und Drehung haben verschiedene Einheiten)
                    if not np.all(np.isfinite(A)):
                        raise np.linalg.LinAlgError("nicht endlich")
                    sz = np.abs(A).max(axis=1)
                    sz = np.where(sz > 0, sz, 1.0)
                    As = A / sz[:, None]
                    ss = np.abs(As).max(axis=0)
                    if ss.min() <= 1e-12 * max(ss.max(), 1e-300):
                        raise np.linalg.LinAlgError("singulär")
                    As = As / ss[None, :]
                    if np.linalg.cond(As) > 1e10:
                        raise np.linalg.LinAlgError("singulär")
                    q = (np.linalg.solve(As, rhs / sz) if As.shape[0] == As.shape[1]
                         else np.linalg.lstsq(As, rhs / sz, rcond=None)[0]) / ss
                except np.linalg.LinAlgError:
                    raise ValueError("Starre Kopplung/Gelenk/Fernpunkt: die freien Richtungen lassen das Bauteil frei "
                                     "beweglich (keine Steifigkeit dagegen). Mehr Richtungen sperren oder ein weiteres Lager "
                                     "setzen.") from None
            else:                                          # Fernpunkt mit allen sechs Richtungen gesperrt: nichts zu bestimmen
                q = np.zeros(0)
            u = u_ext + sum(qk * s_ for qk, s_ in zip(q, sols))
            f_kop = np.zeros(n_dof)                        # Kopplungskräfte der nachgiebigen Fernpunkte (Reaktion auf das Bauteil)
            for qk, (j, k) in zip(q[n_rig:n_rig + len(lam_idx)], lam_idx):
                f_kop += qk * rbe3s[j]["t"][k]
            kop_kraft[0] = f_kop if lam_idx else None
            for j, rb in enumerate(rbe3s):
                lam6 = np.zeros(6)
                for qk, (jj, k) in zip(q[n_rig:n_rig + len(lam_idx)], lam_idx):
                    if jj == j:
                        lam6[k] = qk
                fit = np.array([float(t_ @ u) for t_ in rb["t"]])     # mittlere Bewegung der Fläche je Richtung
                B_ = rb["B"]
                rb["U"], rb["theta"] = B_ @ fit[:3], B_ @ fit[3:]
                rb["R"] = np.concatenate([B_ @ lam6[:3], B_ @ lam6[3:]])
                print(f"Fernpunkt nachgiebig {j + 1}: mittlere Verschiebung {np.round(rb['U'], 6)} mm, Drehung "
                      f"{np.round(rb['theta'], 8)} rad um {np.round(rb['Xr'], 3)}, Reaktionskraft {np.round(rb['R'][:3], 3)} N, "
                      f"Moment {np.round(rb['R'][3:] / 1000.0, 5)} Nm")
            if eich:
                eta = q[n_rig + len(lam_idx):]
                print(f"    Hilfslagerung: Restreaktion {np.abs(np.array([d_e @ _reaction(u, f_np + f_kop)[n_e] for n_e, d_e in eich])).max():.2e} N "
                      f"(Soll 0), Hilfsverschiebungen bis {np.abs(eta).max():.3g} mm")
            q = q[:n_rig]
            R_fin = resultant(_reaction(u, f_np + f_kop)) if any(rg.get("hinge") for rg in rigids) else None
            for j, rg in enumerate(rigids):
                # Fernpunkt (RP1): vorgegebene Bewegung der gesperrten Richtungen (U0, θ0) plus die freien Anteile
                rg["U"] = np.array(rg.get("U0", np.zeros(3)), dtype=np.float64)
                rg["theta"] = np.array(rg.get("theta0", np.zeros(3)), dtype=np.float64)
                for qk, (jj, d_k) in zip(q, rows):
                    if jj == j:
                        rg["U"] = rg["U"] + qk * d_k[:3]
                        rg["theta"] = rg["theta"] + qk * d_k[3:]
                if rg.get("fernpunkt"):
                    rg["R"] = R_fin[6 * j:6 * j + 6]
                    print(f"Fernpunkt {j + 1}: Verschiebung {np.round(rg['U'], 6)} mm, Drehung {np.round(rg['theta'], 8)} rad "
                          f"um {np.round(rg['Xr'], 3)}, Reaktionskraft {np.round(rg['R'][:3], 3)} N, Moment "
                          f"{np.round(rg['R'][3:] / 1000.0, 5)} Nm")
                elif rg.get("hinge"):
                    rg["R"] = R_fin[6 * j:6 * j + 6]
                    print(f"Gelenk {j + 1}: Drehung {np.round(rg['theta'], 8)} rad um {np.round(rg['Xr'], 3)}, "
                          f"Reaktionskraft {np.round(rg['R'][:3], 3)} N, Moment {np.round(rg['R'][3:] / 1000.0, 5)} Nm")
                else:
                    print(f"Starre Kopplung {j + 1}: Verschiebung {np.round(rg['U'], 6)} mm, Drehung "
                          f"{np.round(rg['theta'], 8)} rad um {np.round(rg['Xr'], 3)}")
            return u
        kop_kraft = [None]                  # RP1: Kopplungskräfte der nachgiebigen Fernpunkte der letzten Lösung (n_dof)
        stats = {"iters": 0, "converged": True, "rel": 0.0}

        def solve_linear(f_np):
            """Lineares Teilproblem (fester Kontaktzustand) inkl. Schraubenvorspannung. Rückgabe u (numpy), Skalierungen."""
            ue_gpu, warm["ext"], cv, ni, rr = run_pcg(f_np, g_np, warm["ext"])
            stats["iters"] += ni
            stats["converged"] = stats["converged"] and cv
            if pcg_tol[0] is None:                           # lockere Zwischenrunden zählen nicht zum Residuum der Lösung
                stats["rel"] = max(stats["rel"], rr)
            u_ext = ue_gpu.numpy()
            if rigids or rbe3s or eich:
                u_ext = rigid_couple(f_np, u_ext)
            if not bolts:
                return u_ext, [], []
            # Lastschritte (L2a, Doku 48 § 3.2): kraftgesteuert nur die Schrauben, die in diesem Schritt angezogen werden
            # (bolt_ctrl); früher angezogene sind eingefroren (Skalierung fest, scale·f_pre steckt schon in f_np, kein
            # eigener PCG), später angezogene noch spannungslos (Skalierung 0). N = 1: alle Schrauben kraftgesteuert.
            ctrl = bolt_ctrl
            scales = np.array([b_["scale"] if b_["schritt"] < schritt_k[0] else 0.0 for b_ in bolts])
            u_pre = []
            for j in ctrl:
                b = bolts[j]
                xb, warm["pre"][j], cb, nb, rb = run_pcg(b["f_pre"], np.zeros_like(g_np), warm["pre"][j])
                u_pre.append(xb.numpy())
                stats["iters"] += nb
                stats["converged"] = stats["converged"] and cb
            nbolt = len(ctrl)
            u_tot = u_ext
            if nbolt:
                Mx = np.zeros((nbolt, nbolt))
                F_ext = np.zeros(nbolt)
                for jj, j in enumerate(ctrl):
                    bj = bolts[j]
                    F_ext[jj] = axial_force(u_ext, bj) + bj["F_th"]
                    for i in range(nbolt):
                        Mx[jj, i] = axial_force(u_pre[i], bj)
                    Mx[jj, jj] += bj["F"]                                    # eigene Anfangsspannung σ0·A = F
                target = np.array([bolts[j]["F"] for j in ctrl])
                # Eine Schraube, die nichts verspannt (freies Ende), kann keine Kraft aufbauen -> Diagonale ~0.
                # Dann: Warnung und reine Verkürzung (Skalierung 1) für diese Schraube.
                free = np.abs(np.diag(Mx)) < 1e-3 * np.abs(target)
                sc_c = np.ones(nbolt)
                act = ~free
                if np.any(act):
                    rhs = target[act] - F_ext[act] - Mx[np.ix_(act, free)] @ sc_c[free]
                    sc_c[act] = np.linalg.solve(Mx[np.ix_(act, act)], rhs)
                u_tot = u_ext + sum(sc * up for sc, up in zip(sc_c, u_pre))
                scales[ctrl] = sc_c
            # Kraft je Schraube: kraftgesteuert = F; eingefroren aus der Steifigkeit axial_force(u) + scale·F + F_th
            forces = [axial_force(u_tot, bj) + scales[j] * bj["F"] + bj["F_th"] for j, bj in enumerate(bolts)]
            return u_tot, scales, forces

        # Lastschritte (L2a, Doku 48 § 3.3): Schritte k = 1…N nacheinander in DERSELBEN Rechnung. Der Zustand am Ende von
        # Schritt k (u und Warmstarts, Kontakt λ/Status/Gleiten/kfac/Zeilenrichtungen/Gewichte, bleibender Schlupf S_p,
        # Skalierung der angezogenen Schrauben) ist der Anfang von Schritt k + 1; cm.reset() nur einmal (vor Schritt 1,
        # beim Bau bzw. aus dem Zwischenspeicher). Ergebnis je Schritt in schritt_daten, Spannungen danach.
        # Großes Gleiten (KS3): Last/Weg am Ende des Vorschritts (Anfang der Teilschritte) und letzte Lösung (Neusuche)
        teil_f0 = teil_g0 = None
        u_letzt = None
        verlauf_teil = []                       # KS7: Kurzbild des Kontakts je Teilschritt (großes Gleiten)
        vm_stellung = True                      # SI1: Spannungen in den Stellungen immer (Option und Rückfrage entfallen)
        stellungen = StellungsSpeicher(n_points, mit_vm=vm_stellung)   # KS6: Verschiebung (und Von-Mises) je Teilschritt
        vm_rechner = {}
        stellung_zeit = {"vm": 0.0, "kontakt": 0.0}           # ST1: Mehrzeit je Stellung (Von-Mises, Kontaktdaten)

        def _kontakt_stellung():
            """ST1 (N92): Kontaktdruck, Reibspannung, Status und Gegenpunkt der tragenden Kontaktpunkte dieses Teilschritts
            (vorher gab es je Stellung nur die Summen Normal-/Reibkraft; die Anzeige mischte Druck und Status zwischen den
            Lastschritten und zeigte am Schnapphaken nach dem Überschnappen nie Kontakt)."""
            if cm is None or not cm.n_points:
                return None
            try:
                press_, shear_, _, status_ = cm.point_results()
                xm_, _ = cm.punkte_gegenseite()
                return kontakt_kompakt(press_, shear_, status_, xm_)
            except Exception as e_:                    # noqa: BLE001 – Anzeigedaten dürfen die Rechnung nie stören
                print(f"Kontaktdaten der Stellung nicht gespeichert: {e_}")
                return None

        def stellung_vm(u_, th_):
            """Von-Mises-Spannung je Knoten aus der Verschiebung u_ eines Teilschritts (KS6): Elementspannung im Elementmittel
            (compute_stresses_kernel wie beim Lastschritt), auf die Knoten gemittelt; ungeglättet, ohne Randschicht-Rückgewinnung,
            ohne Vorspannung der Schrauben (Doku 25 § 19.8)."""
            if not vm_rechner:
                n_mat_ = len(self.Ke_std_np)
                R_c = getattr(self, "R_custom", np.zeros((0, 9, 24)))
                G_c = getattr(self, "Gbar_custom", np.zeros((0, 6, 9)))
                if len(R_c) != len(Ke_custom):
                    R_c = np.zeros((len(Ke_custom), 9, 24)); G_c = np.zeros((len(Ke_custom), 6, 9))
                R_s = np.stack([incompatible_standard(E_, nu_, self.h)[1] for E_, nu_ in zip(self.mat_E, self.mat_nu)])
                vm_rechner.update(
                    n_mat=n_mat_,
                    R=wp.array(np.concatenate([R_s, R_c]).astype(np.float32), dtype=wp.float32),
                    G=wp.array(np.concatenate([np.zeros((n_mat_, 6, 9)), G_c]).astype(np.float32), dtype=wp.float32),
                    cidx=wp.array(cell_to_custom_idx.astype(np.int32), dtype=wp.int32),
                    zaehler=np.maximum(np.bincount(cells.ravel(), minlength=n_points), 1).astype(np.float64))
            vr = vm_rechner
            x_ = wp.array(np.asarray(u_, dtype=np.float64), dtype=wp.float64)
            eps_ = wp.zeros((n_cells, 6), dtype=wp.float32)
            sig_ = wp.zeros((n_cells, 6), dtype=wp.float32)
            wp.launch(kernel=compute_stresses_kernel, dim=n_cells,
                      inputs=[elements_gpu, x_, self.B_gpu, self.C_gpu, self.elem_mat_gpu, vr["cidx"], vr["n_mat"],
                              vr["R"], vr["G"], 1, eps_, sig_])
            sig = sig_.numpy()
            if th_ is not None:
                sig[:, :3] -= th_["s"][self.cell_part].astype(np.float32)[:, None]
            vm_c, _, _ = compute_invariants(sig, is_strain=False)
            vm_n = np.bincount(cells.ravel(), weights=np.repeat(np.asarray(vm_c, dtype=np.float64), 8), minlength=n_points)
            # SI1: Spannungstensor je Knoten (Elementmittel wie Von-Mises) – daraus alle Spannungs- und Dehnungsgrößen der
            # Stellung (stellungen.stellung_feld); Dehnungen über das Hookesche Gesetz je Knoten (Rapid ist linear elastisch)
            if "mittel" not in vr:                  # Knotenmittel als dünne Matrix (einmal je Rechnung; 6 bincounts kosteten 90 ms)
                import scipy.sparse as _sp
                rv = cells.ravel()
                vr["mittel"] = _sp.csr_matrix((1.0 / vr["zaehler"][rv], (rv, np.repeat(np.arange(n_cells), 8))),
                                              shape=(n_points, n_cells))
            s_n = np.asarray(vr["mittel"] @ sig.astype(np.float64), dtype=np.float32)
            return (vm_n / vr["zaehler"]).astype(np.float32), s_n
        schritt_daten = []
        contact_info = None
        diag_modell = float(np.linalg.norm(np.ptp(np.asarray(self.voxel_mesh.points)[used], axis=0)))
        weg_frei_aktiv = n_schritte > 1 and any(schritt_frei(b_, k_) for b_, _n, _X in weg_X for k_ in range(1, n_schritte + 1))
        frei_sig_alt = [tuple((i_, ()) for i_ in range(len(weg_X)))]
        for e_ in (ls_rest or []):             # Schritte 1…m aus dem Zwischenspeicher (L2b), Lagerreaktionen auf die Lager dieses Lastfalls
            sd_ = dict(e_["daten"])
            sd_["bc_react"] = {id(self.bcs[i_]): v_ for i_, v_ in e_["bc_react_idx"].items()}
            schritt_daten.append(sd_)
        abbruch_info = [None]                  # KR2: Teilergebnis nach Kontakt ohne Fortschritt (Schritt, Anteil, Meldung)
        for k_s in range(len(schritt_daten) + 1, n_schritte + 1):
            if abbruch_info[0] is not None:   # vorzeitig beendet: weitere Lastschritte nicht rechnen
                break
            schritt_k[0] = k_s
            bolt_ctrl[:] = [j_ for j_, b_ in enumerate(bolts) if b_["schritt"] == k_s]
            if weg_frei_aktiv:
                frei_sig = tuple((i_, tuple(schritt_frei(b_, k_s) or ())) for i_, (b_, _n, _X) in enumerate(weg_X))
                if frei_sig != frei_sig_alt[0]:
                    # RK1 (R5): Wegvorgabe in diesem Schritt (teilweise) frei → Sperrmatrix, Projektor, Multigrid neu
                    cC_ = constr_C.copy()
                    for b_, n_, X_ in weg_X:
                        fr_ = schritt_frei(b_, k_s)
                        if fr_:
                            Q_ = np.diag((~np.asarray(fr_, dtype=bool)).astype(np.float64))
                            cC_[n_] -= X_ - Q_ @ X_ @ Q_
                    proj_np, active, C_pinv, chg, P_chg, node_active = _projektion(cC_)
                    proj_act_np = chg[np.any(P_chg != np.eye(3)[None], axis=(1, 2))].astype(np.int32)
                    n_proj_act = len(proj_act_np)
                    proj_act_idx_gpu = wp.array(proj_act_np, dtype=wp.int32) if n_proj_act else None
                    proj_act_val_gpu = wp.array(proj_np[proj_act_np], dtype=wp.mat33d) if n_proj_act else None
                    if proj_dense[0] is not None:
                        proj_dense[0] = wp.array(proj_np, dtype=wp.mat33d)
                    if mg is not None:
                        if scache is not None:
                            scache.pop("mg", None)
                        mg_state = None
                        mg = GeometricMultigrid(cells, node_ijk, self.Ke_std_np, Ke_custom, cell_to_custom_idx, proj_np,
                                                node_active, elem_mat=elem_mat, elements_gpu=elements_gpu, plan0=el_plan)
                        if has_rows:
                            mg.set_contact(*rows_struct())
                            mg.update_contact(rows_k())
                    warm["ext"] = None
                    warm["pre"] = [None] * len(bolts)
                    warm.pop("rbe3", None)                    # RP1: Startwerte gelten nur für die alte Sperrung
                    warm.pop("eich", None)
                    print(f"Lastschritt {k_s}: Wegvorgabe frei in "
                          + ", ".join(f"{self._bc_label(b_)} {''.join(a_ for a_, f_ in zip('xyz', schritt_frei(b_, k_s)) if f_)}"
                                      for b_, _n, _X in weg_X if schritt_frei(b_, k_s))
                          + f" – Sperrung neu ({int(np.round(3 * len(chg) - np.trace(P_chg, axis1=1, axis2=2).sum()))} "
                          "gesperrte Freiheitsgrade)" if any(schritt_frei(b_, k_s) for b_, _n, _X in weg_X)
                          else f"Lastschritt {k_s}: Wegvorgaben wieder in allen Richtungen")
                    frei_sig_alt[0] = frei_sig
            f_last, g_np = _schritt_last(k_s)
            th = th_schritte[k_s - 1]
            f_solve = f_last
            if n_schritte > 1:
                print(f"Lastschritt {k_s}/{n_schritte}: "
                      + (f"Schrauben {', '.join(str(j_ + 1) for j_ in bolt_ctrl)} kraftgesteuert, " if bolt_ctrl else "")
                      + f"{sum(1 for b_ in bolts if b_['schritt'] < k_s)} eingefroren, äußere Last "
                      f"{np.round(f_last.reshape(-1, 3).sum(axis=0), 3)} N")
                f_solve = f_last.copy()
                for b_ in bolts:
                    b_["F_th"] = kraft_waerme(b_, th)
                    if b_["schritt"] < k_s:                   # eingefroren: Vorspannlast als gewöhnliche Last
                        f_solve += b_["scale"] * b_["f_pre"]
                for rg_ in rigids:                            # starre Kopplung: Kraft und Moment × Faktor
                    if rg_.get("_bc") is not None:
                        fac_ = schritt_faktor(rg_["_bc"], k_s, n_schritte)
                        rg_.setdefault("F0", rg_["F"])
                        rg_.setdefault("M0", rg_["M"])
                        rg_["F"], rg_["M"] = fac_ * rg_["F0"], fac_ * rg_["M0"]
                        if rg_.get("fernpunkt"):              # GW2: vorgegebene Bewegung (Anzeige/Reaktion) × Faktor
                            rg_.setdefault("U0_voll", rg_["U0"])
                            rg_.setdefault("theta0_voll", rg_["theta0"])
                            rg_["U0"], rg_["theta0"] = fac_ * rg_["U0_voll"], fac_ * rg_["theta0_voll"]
                for rb_ in rbe3s:                             # RP1 nachgiebig: vorgegebene Werte × Faktor (wie Wegvorgabe)
                    rb_["c"] = schritt_faktor(rb_["_bc"], k_s, n_schritte) * rb_["c0"]
            if k_s > 1 and cm is not None:
                # Federn des vorigen Schritts nachführen: die Kontaktschleife endet nach cm.update ohne Nachführen von
                # Operator und Multigrid (keine neue Hierarchie, nur set_contact/update_contact wie zwischen Iterationen)
                k_gpu = wp.array(rows_k(), dtype=wp.float64)
                if cm.dirs_changed:
                    cm.w_gpu = wp.array(cm.w.reshape(cm.n_rows, 48), dtype=wp.float64)
                    _rn, _rw, _ = rows_struct()
                    rows_w_gpu = wp.array(_rw.reshape(len(_rn), 48), dtype=wp.float64)
                    if mg is not None:
                        mg.set_contact(*rows_struct())
                        if mg_state is not None:
                            mg_state["dirty"] = True
                if mg is not None and (contact_info is None or contact_info.get("k_changed") or cm.dirs_changed):
                    mg.update_contact(rows_k())
                    if mg_state is not None:
                        mg_state["kd"] = None
            stats.update(iters=0, converged=True, rel=0.0)
            cm_it0 = cm.iteration if cm is not None else 0
            contact_info = None
            fc_last = None                                             # Kontakt-Lastvektor der letzten Lösung (Lagerreaktion)
            if cm is None:
                u_tot, bolt_scales, bolt_forces = solve_linear(f_solve)
            else:
                # 5. Augmented Lagrange (Uzawa): lineare Lösung mit festem Kontaktzustand, dann Kontaktkräfte/-status
                #    aktualisieren – bis Status stabil und Eindringung/Kraftänderung klein. Keine Zeitschritte.
                u_tot = np.zeros(n_dof)
                coef_gpu = wp.zeros(cm.n_rows, dtype=wp.float64)
                s_gpu = wp.zeros(cm.n_rows, dtype=wp.float64)
                has_fric = bool(np.any(cm.kind == 2))
                max_it = 150 if has_fric else 60                       # Reibung braucht mehr Iterationen
                # Kraftkriterium (Änderung der Kontakt-Knotenkräfte je Iteration): Reibung 0,5 % (üblicher Standardwert)
                # (Normaldruck und Reibkraft beeinflussen sich über das Kippmoment und kriechen sonst lange weiter)
                tol_f = 5e-3 if has_fric else 1e-3
                fl_prev = None
                hmin = float(np.min(self.h))
                # Kontaktkräfte unter KRAFT_NULL gelten als null (KS6): bei ganz offenem Kontakt (Haken nach dem Einrasten frei)
                # sind sie ~1e-18 N, das relative Maß wäre Rauschen/Rauschen = 1 → 150 Iterationen je Teilschritt, „nicht konvergiert“
                KRAFT_NULL = 1e-9
                def row_forces(lam_rows, w_gpu):
                    """Knotenkräfte der Kontaktzeilen, Normal- und Reibanteil getrennt (Reibkraft oft viel kleiner)."""
                    out_ = []
                    for sel in (cm.kind != 2, cm.kind == 2):
                        if not np.any(sel):
                            continue
                        f_gpu = wp.zeros(n_dof, dtype=wp.float64)
                        SM.zeilen_verteilen64(cm.nodes_gpu, w_gpu, wp.array(np.where(sel, lam_rows, 0.0), dtype=wp.float64),
                                              f_gpu)
                        out_.append(f_gpu.numpy())
                    return out_

                # Großes Gleiten (KS3, Doku 25 § 19): Schritt in Teilschritte (Last und Weg linear vom Ende des Vorschritts bis
                # zu diesem Schritt, je Teilschritt höchstens GROSS_TEILWEG Voxel Weg); vor jedem Teilschritt (außer dem
                # allerersten) die Gegenpunkte auf der verformten Gegenfläche neu suchen. Ohne großes Gleiten ein Teilschritt =
                # der ganze Schritt, Ablauf wie bisher.
                g_ziel = g_np
                if teil_f0 is None:
                    teil_f0 = np.zeros_like(np.asarray(f_solve, dtype=np.float64))
                    teil_g0 = np.zeros_like(np.asarray(g_ziel, dtype=np.float64))
                n_teil = 1
                if cm._gm:
                    dg_ = (np.asarray(g_ziel, dtype=np.float64) - teil_g0).reshape(-1, 3)
                    weg_t = float(np.max(np.linalg.norm(dg_, axis=1))) if len(dg_) else 0.0
                    n_teil = int(np.clip(np.ceil(weg_t / (GROSS_TEILWEG * hmin)), 1, GROSS_TEILSCHRITTE_MAX))
                    # Kontakt-Option „großes Gleiten möglich“ (KS6): bei Kraftvorgaben ist der Weg vorab unbekannt – die Teilschritte
                    # laufen dann über den Lastanteil (je Teilschritt 1/GROSS_KRAFT_TEILE der Laständerung)
                    if kraft_option and float(np.max(np.abs(np.asarray(f_solve, dtype=np.float64) - teil_f0))) > 0.0:
                        # GW2: kommt die Option nur von der Startfrage, gilt deren Zahl (5 oder 10; Spindel A rechnete sonst 10)
                        n_teil = max(n_teil, int(zwischen_teile) if kraft_aus_zwischen else GROSS_KRAFT_TEILE)
                    if zwischen_erzwungen:                    # GW2: Zwischenschritte gewünscht (Startfrage)
                        n_teil = max(n_teil, int(zwischen_teile))
                    print(f"Großes Gleiten, Lastschritt {k_s}: Weg {weg_t:.3f} mm in {n_teil} Teilschritten")
                teil_nicht_konv = 0
                fn_max_t = [0.0]               # RK2: größte Kontakt-Normalkraft der übernommenen Teilschritte dieses Lastschritts

                def _neu_paaren(u_):
                    """Gegenpunkte zur Lösung u_ neu suchen, Operator und Multigrid nachführen (großes Gleiten)."""
                    nonlocal rows_nodes_gpu, rows_w_gpu, k_gpu
                    # GW2: Drehung der Lager (Fernpunkt/Gelenk) je Bauteil – Bezugssystem für die Kraftrichtung (neu_paaren)
                    # (Ausgleich der starren Bewegung u = U + θ × (X − X_r) an den Knoten der Kopplung zur Lösung u_ – im
                    # Teilschritt gilt die tatsächliche Drehung, nicht die des ganzen Lastschritts)
                    td_ = {}
                    P_all_rg = np.asarray(self.voxel_mesh.points, dtype=np.float64)
                    u3_ = np.asarray(u_, dtype=np.float64).reshape(-1, 3) if u_ is not None else None
                    for rg_ in rigids if u3_ is not None else []:
                        kn_ = np.asarray(rg_["nodes"])[:: max(1, len(rg_["nodes"]) // 2000)]
                        r_ = P_all_rg[kn_] - np.asarray(rg_["Xr"], dtype=np.float64)
                        A_ = np.zeros((3 * len(kn_), 6))
                        for i_ in range(3):
                            A_[i_::3, i_] = 1.0
                        A_[0::3, 4], A_[0::3, 5] = r_[:, 2], -r_[:, 1]           # (θ × r)_x = θ_y r_z − θ_z r_y
                        A_[1::3, 3], A_[1::3, 5] = -r_[:, 2], r_[:, 0]           # (θ × r)_y = θ_z r_x − θ_x r_z
                        A_[2::3, 3], A_[2::3, 4] = r_[:, 1], -r_[:, 0]           # (θ × r)_z = θ_x r_y − θ_y r_x
                        x_ = np.linalg.lstsq(A_, u3_[kn_].ravel(), rcond=None)[0]
                        th_ = x_[3:]
                        if np.linalg.norm(th_) > 1e-9:
                            for p_ in (np.unique(node_part[rg_["nodes"]]) if self.multi else [0]):
                                td_[int(p_)] = th_
                    cm.teil_drehung = td_
                    inf_ = cm.neu_paaren(u_, kontakt_mapper)
                    _rn, _rw, _ = rows_struct()
                    rows_nodes_gpu = wp.array(_rn.astype(np.int32), dtype=wp.int32)
                    rows_w_gpu = wp.array(_rw.reshape(len(_rn), 48), dtype=wp.float64)
                    k_gpu = wp.array(rows_k(), dtype=wp.float64)
                    if mg is not None:
                        mg.set_contact(*rows_struct())
                        mg.update_contact(rows_k())
                        if mg_state is not None:
                            mg_state["dirty"] = True
                            mg_state["kd"] = None
                    return inf_
                def _operator_nachfuehren():
                    """Operator und Multigrid nach dem Zurücksetzen des Kontaktzustands neu (RK1, wie nach _neu_paaren)."""
                    nonlocal rows_nodes_gpu, rows_w_gpu, k_gpu
                    _rn, _rw, _ = rows_struct()
                    rows_nodes_gpu = wp.array(_rn.astype(np.int32), dtype=wp.int32)
                    rows_w_gpu = wp.array(_rw.reshape(len(_rn), 48), dtype=wp.float64)
                    k_gpu = wp.array(rows_k(), dtype=wp.float64)
                    if mg is not None:
                        mg.set_contact(*rows_struct())
                        mg.update_contact(rows_k())
                        if mg_state is not None:
                            mg_state["dirty"] = True
                            mg_state["kd"] = None

                # Teilschritte als Anteil a des Lastschritts (RK1): scheitert ein Teilschritt (NaN im Gleichungslöser oder in den
                # Kontaktgrößen, Pendeln), wird auf den Zustand am Teilschrittanfang zurückgesetzt und der Teilschritt halbiert
                # (höchstens TEIL_HALBIERUNG_MAX-mal je Lastschritt); ohne Ausweg Abbruch mit Meldung statt Weiterrechnen mit NaN.
                a_alt, da_t, j_t, n_halb, n_ok = 0.0, 1.0 / n_teil, 0, 0, 0
                da_0 = da_t
                teil_verkleinert = [False]              # ST1 (N87): in diesem Lastschritt wurde ein Teilschritt halbiert

                def _teil_text(a_):
                    """ST1 (N87): Anzeige des Teilschritts. Solange kein Teilschritt halbiert wurde „Teilschritt j von n“; danach
                    ändert sich n mit jeder Halbierung/Verdopplung (P18: 59 → 115 → 68) – dann ohne Gesamtzahl, mit dem
                    erreichten Anteil des Lastschritts (wächst stetig)."""
                    if not teil_verkleinert[0]:
                        return f"Teilschritt {j_t} von {n_teil}"
                    return f"Teilschritt {j_t} – {100.0 * a_:.0f} % des Lastschritts (Teilschritte verkleinert)"
                n_eindr = 0                                   # KR3: im kleinsten Teilschritt übernommene Durchdringungen
                pen_letzt = 0.0                               # KR3: Durchdringung am Ende des letzten gültigen Teilschritts
                n_fehl, n_tief, ort_stau = 0, 0, None         # KR2: gescheiterte Teilschritte (davon in den kleinsten
                #                                               zwei Größen), Ort des Stillstands

                def _stau_ort(u_, rel0_):
                    """KR2: Lage (Referenzlage, mm) des Kopplungspunkts mit dem größten Sprung (großes Gleiten) bzw. dem
                    kleinsten Spalt (größte Eindringung) – Ortsangabe der Meldung bei Kontakt ohne Fortschritt."""
                    try:
                        if cm._gm and rel0_ is not None:
                            i_ = int(np.argmax(np.linalg.norm(cm.relativ(u_) - rel0_, axis=1)))
                        else:
                            rn_ = np.asarray(cm.c_normal_row)
                            g_ = np.where(rn_ >= 0, (cm.g0 + cm.s)[np.maximum(rn_, 0)], np.inf)
                            i_ = int(np.argmin(g_))
                        return [float(x_) for x_ in np.asarray(cm.c_xs[i_], dtype=np.float64)]
                    except Exception:                    # noqa: BLE001 – Ortsangabe ist Zusatz
                        return None
                def _fremd_eindringung(u_):
                    """KR4 (test_kr2 D2): dringt ein Bauteil eines Kontaktpaars tiefer als FREMD_TIEFE Voxel in das Gegenbauteil
                    ein, fehlt dort eine Kontaktfläche (gewählte Flächen halten die Teile auseinander; der weiche Kontakt
                    lässt höchstens Bruchteile eines Voxels zu). Geprüft werden alle Randknoten beider Bauteile in der
                    verformten Lage gegen das Voxelgebiet des Gegenbauteils (zurückgerechnet um dessen Verschiebung dort);
                    Knoten, die schon am Anfang in dessen Voxelgebiet liegen, zählen nicht. Rückgabe None oder Angaben."""
                    try:
                        z_ = warm.get("fremd")
                        if z_ is None:
                            mp_ = kontakt_mapper
                            if mp_ is None:
                                try:
                                    from src.physics.field_mapping import VoxelFieldMapper
                                except ImportError:
                                    from physics.field_mapping import VoxelFieldMapper
                                mp_ = VoxelFieldMapper(self.voxel_mesh)
                            paare_ = sorted({tuple(sorted((int(d_["slave"]), int(d_["master"])))) for d_ in cm.defs
                                             if d_.get("type") in ("frictionless", "frictional", "no_separation")})
                            ct_ = np.asarray(cells)
                            cp_ = node_part[ct_[:, 0]]
                            rand_ = {}
                            # Knoten an gewählten Kontaktflächen (Zellen der Kopplungspunkte beider Seiten) zählen nicht: dort
                            # hält der Kontakt (an Kanten dringt der weiche Kontakt örtlich tiefer ein – test_kr2 D5 Blockkante,
                            # 43 Punkte); gesucht sind Teile, die mit einer NICHT gewählten Fläche eindringen
                            gew_ = np.zeros(n_points, dtype=bool)
                            gew_[np.unique(np.asarray(cm.nodes))] = True
                            for t_ in {t for p_ in paare_ for t in p_}:
                                cnt_ = np.bincount(ct_[cp_ == t_].ravel(), minlength=n_points)
                                rand_[t_] = np.where((cnt_ > 0) & (cnt_ < 8) & ~gew_)[0]
                            z_ = warm["fremd"] = {"mapper": mp_, "paare": paare_, "rand": rand_, "start": {}}
                        if not z_["paare"]:
                            return None
                        h_ = float(np.min(self.h))
                        P_ = np.asarray(self.voxel_mesh.points, dtype=np.float64)
                        u3_ = np.asarray(u_, dtype=np.float64).reshape(-1, 3)
                        mp_ = z_["mapper"]
                        tief_ = FREMD_TIEFE * h_
                        schlimm = None
                        for a_, b_ in z_["paare"]:
                            for s_, g_ in ((a_, b_), (b_, a_)):
                                kn_ = z_["rand"][s_]
                                if not len(kn_):
                                    continue

                                def _innen(x_, _g=g_, t_=None, voll_=False):
                                    """Knoten (Lage x_) tiefer als t_ (Standard tief_) im Voxelgebiet von _g (Mittelpunkt und 6
                                    Nachbarn); voll_: nur in voll gefüllten Zellen (Füllanteil ≥ FREMD_VOLL, ohne Randzellen)."""
                                    t_ = tief_ if t_ is None else t_

                                    def _in(q_):
                                        c_, _l, dd_ = mp_.locate(q_, part=_g)
                                        if not voll_:
                                            return dd_ <= 0.0
                                        return (dd_ <= 0.0) & (c_ >= 0) & (np.asarray(mp_.fill)[np.maximum(c_, 0)] >= FREMD_VOLL)
                                    ok_ = _in(x_)
                                    for ax_ in range(3):
                                        for sg_ in (-1.0, 1.0):
                                            if not np.any(ok_):
                                                return ok_
                                            d_ = np.zeros(3)
                                            d_[ax_] = sg_ * t_
                                            ok_ &= _in(x_ + d_)
                                    return ok_
                                key_ = (s_, g_)
                                if key_ not in z_["start"]:
                                    # am Anfang schon im Voxelgebiet des Gegenbauteils (Randzellen überlappen bei engem Spiel,
                                    # Gewinde: Gänge greifen im Voxelnetz ineinander) – zählt nie
                                    # (Spindel A: Mutterknoten auf dem Rand des Spindelgebiets, Abstand 3e-14 mm) – darum zählt
                                    # jeder Knoten näher als FREMD_TIEFE Voxel am Gegenbauteil als „schon dort“
                                    z_["start"][key_] = mp_.locate(P_[kn_], part=g_)[2] <= tief_
                                x_ = P_[kn_] + u3_[kn_]
                                kand_ = np.where(~z_["start"][key_] & (mp_.locate(x_, part=g_)[2] <= 0.0))[0]
                                if not len(kand_):
                                    continue
                                # Referenzlage im Gegenbauteil: X mit X + u_g(X) = x (Fixpunkt; bewegt sich das Gegenbauteil
                                # um Millimeter – Schnapphaken –, ist u_g am Ort x die Verschiebung eines anderen Punkts)
                                xg_ = x_[kand_].copy()
                                for _i in range(4):
                                    xg_ = x_[kand_] - mp_.interpolate(xg_, {"u": u3_}, part=g_)["u"]
                                m_tief = _innen(xg_)
                                tief_k = kand_[m_tief]
                                # KR4b: erst ab FREMD_MIN_PUNKTE Knoten eine Fläche; ein einzelner Knoten nur, wenn er tiefer als
                                # FREMD_TIEFE_EINZEL Voxel im voll gefüllten Inneren des Gegenbauteils steckt
                                if 0 < len(tief_k) < FREMD_MIN_PUNKTE:
                                    if not np.any(_innen(xg_[m_tief], t_=FREMD_TIEFE_EINZEL * h_, voll_=True)):
                                        if not z_.get("vermerkt"):
                                            print(f"Hinweis: {len(tief_k)} einzelne(r) Randpunkt(e) von Bauteil {s_ + 1} mehr als "
                                                  f"{FREMD_TIEFE:g} Voxel tief im Voxelgebiet von Bauteil {g_ + 1} (Voxeltreppe am Rand, "
                                                  "keine Eindringung einer Fläche) – kein Abbruch")
                                            z_["vermerkt"] = True
                                        tief_k = tief_k[:0]
                                if len(tief_k) and (schlimm is None or len(tief_k) > schlimm[2]):
                                    i_ = tief_k[np.argmax(np.linalg.norm(u3_[kn_[tief_k]], axis=1))]
                                    schlimm = (s_, g_, len(tief_k), [float(v) for v in P_[kn_[i_]]],
                                               [float(v) for v in x_[i_]])
                        if schlimm is None:
                            return None
                        s_, g_, n_, o_, ov_ = schlimm
                        text_ = (f"Kontaktfläche fehlt: Bauteil {s_ + 1} dringt bei x = {o_[0]:.2f}, y = {o_[1]:.2f}, "
                                 f"z = {o_[2]:.2f} mm mehr als {FREMD_TIEFE:g} Voxel ({tief_:.2f} mm) in Bauteil {g_ + 1} ein "
                                 f"({n_} {'Randpunkt' if n_ == 1 else 'Randpunkte'}) – an dieser Stelle ist auf einer der beiden Seiten keine Kontaktfläche "
                                 "gewählt, deshalb hält dort nichts die Teile auseinander. Abhilfe: bitte die Fläche an dieser "
                                 "Stelle (z. B. eine neue Fläche nach „Geometrie anpassen“ oder „Modell austauschen“) in den "
                                 "Kontakt aufnehmen.")
                        abbr_ = n_ >= FREMD_ABBRUCH_PUNKTE
                        if not abbr_:                           # kleine Stelle: weiterrechnen, Meldung am Ergebnis
                            text_ = (f"Kontaktfläche fehlt an einer kleinen Stelle: Bauteil {s_ + 1} dringt bei x = {o_[0]:.2f}, "
                                     f"y = {o_[1]:.2f}, z = {o_[2]:.2f} mm mehr als {FREMD_TIEFE:g} Voxel ({tief_:.2f} mm) in "
                                     f"Bauteil {g_ + 1} ein ({n_} Randpunkte). Gerechnet wurde weiter; dort durchdringen sich "
                                     "die Teile, Spannungen und Kontaktkräfte in der Nähe sind unsicher. Abhilfe: die Fläche an "
                                     "dieser Stelle in den Kontakt aufnehmen.")
                        return {"text": text_, "ort": o_, "ort_verformt": ov_, "teil": s_, "gegen": g_, "punkte": n_,
                                "abbruch": abbr_}
                    except Exception as e_f:                    # noqa: BLE001 – Prüfung ist Zusatz, die Rechnung läuft weiter
                        print(f"Hinweis: Prüfung auf fehlende Kontaktfläche übersprungen ({e_f})")
                        return None

                while a_alt < 1.0 - 1e-12:
                    a_t = min(1.0, a_alt + da_t)
                    if a_t > 1.0 - 1e-9:
                        a_t = 1.0
                    j_t += 1
                    letzt_t = a_t >= 1.0
                    f_it = f_solve if letzt_t else teil_f0 + a_t * (f_solve - teil_f0)
                    g_np = g_ziel if letzt_t else teil_g0 + a_t * (g_ziel - teil_g0)
                    sicher_t = (cm.sichern(), u_letzt, None if warm["ext"] is None else wp.clone(warm["ext"]), contact_info,
                               dict(stats))
                    try:
                        info_p = {}
                        if cm._gm and u_letzt is not None:
                            info_p = _neu_paaren(u_letzt)
                        rel_paar = cm.relativ(np.zeros(n_dof) if u_letzt is None else u_letzt) if cm._gm else None
                        # KR3: Lösung, an der die Gegenpunkte zuletzt gesucht wurden (Ausgangspunkt der Sprungbegrenzung)
                        u_paar = np.zeros(n_dof) if u_letzt is None else np.array(u_letzt, dtype=np.float64)
                        n_sprung = 0
                        sprung_max = 0.0
                        fl_prev = None
                        voll_gerechnet, n_locker = False, 0
                        m_verlauf = []                   # KR2: max(Kraftänderung, Gleichgewicht) der vollen Runden
                        it_paar = 0                      # KR2: Runde des letzten Neusuchens der Gegenpunkte
                        for it in range(max_it):
                            stage_name[0] = "Solver (PCG)" if it == 0 else f"Kontakt-Iteration {it + 1}"
                            if self.progress is not None and hasattr(self.progress, "stelle"):
                                # KR3 (N8): wo die Rechnung steht; höchstens = harte Grenze der Runden (KR2: ohne Fortschritt
                                # endet ein Teilschritt schon ab Runde STILL_RUNDEN)
                                self.progress.stelle(f"Lastschritt {k_s} von {n_schritte}"
                                                     + (f" · {_teil_text(a_alt)}" if n_teil > 1 else "")
                                                     + f" · Kontaktrunde {it + 1} von höchstens {min(max_it, STILL_HART)}")
                            # Zwischenrunde: Startzustand (geraten) oder die vorige Runde war noch weit von der Konvergenz entfernt
                            # (Status gewechselt UND Kontakt-Knotenkräfte oder Gleichgewicht über CONTACT_LOOSE_FAR·tol_f) → nur
                            # locker lösen, λ wird in der nächsten Runde ohnehin neu bestimmt. Konvergenz nur nach einer vollen Runde.
                            # Nicht über die Statuszahl allein: Randpunkte mit Druck ≈ 0 wechseln endlos (Doku 25 § 15).
                            # Lastschritt k > 1: der Start ist der auskonvergierte Zustand des Vorschritts, nicht geraten → erste Runde
                            # voll (eine lockere Runde verfälschte über die steifen Haftzeilen die Kräfte, LS3: u 7,4e-5, Doku 33)
                            loose = (cm.nonlinear and mg is not None and it + 1 < max_it
                                     and ((contact_info is None and k_s == 1)
                                          or (contact_info is not None and contact_info["changed"] > 0
                                              and max(contact_info["force_change"], contact_info["equilibrium"])
                                              > CONTACT_LOOSE_FAR * tol_f)))
                            # OP1 (K4 15 000 N): nach der ersten vollen Runde und spätestens nach CONTACT_LOOSE_MAX
                            # lockeren Runden nur noch voll – sonst kippen Randpunkte in den ungenauen Zwischenrunden im
                            # Dreiertakt, die Kraftänderung bleibt über 10·tol_f und die Iteration kommt aus den Zwischenrunden
                            # nie heraus (gemessen 59 von 60 Runden locker, „nicht konvergiert“, 552 s)
                            loose = loose and not voll_gerechnet and n_locker < CONTACT_LOOSE_MAX
                            if loose:
                                n_locker += 1
                            else:
                                voll_gerechnet = True
                            pcg_tol[0] = CONTACT_TOL_LOOSE if loose else None
                            coef_np = cm.rhs_coefficients()
                            k_solve = cm.k_effective()
                            coef_gpu = wp.array(coef_np, dtype=wp.float64)
                            fc_gpu = wp.zeros(n_dof, dtype=wp.float64)
                            SM.zeilen_verteilen64(cm.nodes_gpu, cm.w_gpu, coef_gpu, fc_gpu)
                            fc_last = fc_gpu.numpy()
                            fk_ = cm.kraft_korrektur(n_dof) if hasattr(cm, "kraft_korrektur") else None
                            if fk_ is not None:                    # GW2: Drehkorrektur der Kontaktkraft (großes Gleiten)
                                fc_last = fc_last + fk_
                            u_tot, bolt_scales, bolt_forces = solve_linear(f_it + fc_last)
                            wp.launch(rows_dot_kernel, dim=cm.n_rows, inputs=[cm.nodes_gpu, cm.w_gpu,
                                                                              wp.array(u_tot, dtype=wp.float64), s_gpu])
                            umax = float(np.max(np.abs(u_tot))) if len(u_tot) else 0.0
                            # Eindringungs-Toleranz relativ zur größten Verschiebung, aber höchstens 1e-3 Voxel: sonst darf ein
                            # Kontakt bei großer Biegung oder Starrkörperbewegung an anderer Stelle Zehntel-Voxel eindringen
                            # (Roadmap A2, Doku 25 § 4)
                            tol_pen = max(min(1e-3 * umax, 1e-3 * hmin), 1e-7 * hmin)
                            s_np = s_gpu.numpy()
                            # Kontaktkraft je Zeile, die in DIESER Lösung u wirkt (Rechte Seite + Feder): λ_u = coef − k_eff·s
                            lam_u = coef_np - k_solve * s_np
                            cm.lam_u, cm.lam_u_dir = lam_u, cm.row_dir.copy()       # Lastschritte: Kraft der Lösung für S_p
                            w_solve_gpu = cm.w_gpu                                       # Zeilenrichtungen dieser Lösung
                            info = cm.update(s_np.copy(), tol_pen)
                            if not (np.isfinite(info.get("penetration", 0.0)) and cm.endlich()):
                                raise NumerikFehler("Ungültige Zahlen (NaN) in den Kontaktgrößen.")
                            if info.get("penetration", 0.0) > 10.0 * diag_modell:
                                # RK1 (Kleiderhaken 10 N): Eindringung größer als das Modell – die Kontaktiteration läuft
                                # auseinander (gemessen ×15 je Runde, 3e10 mm nach 9 Runden à 24 s). Halbieren hilft nicht (das
                                # Bauteil hängt nur am Kontakt), daher sofort abbrechen mit Ursache und Abhilfe
                                if (cm.hat_reibung() and not getattr(cm, "_gleit_zuerst", False) and a_alt == 0.0
                                        and k_s == 1):
                                    raise ReibStartFehler(f"Kontaktrechnung mit Haften als Start läuft auseinander "
                                                          f"(Eindringung {info['penetration']:.3g} mm nach {it + 1} Runden)")
                                frei_ = [p_ + 1 for p_ in range(self.n_parts if self.multi else 1)
                                         if np.any(spring_np[(node_part == p_) if self.multi else used])]
                                raise RuntimeError(
                                    f"Die Kontaktrechnung läuft auseinander (Eindringung {info['penetration']:.3g} mm nach "
                                    f"{it + 1} Kontakt-Iterationen, Lastschritt {k_s}). "
                                    + (f"Bauteil {', '.join(map(str, frei_))} wird ganz oder teilweise nur über den Kontakt "
                                       "gehalten. " if frei_ else "")
                                    + "Abhilfe: das Bauteil zusätzlich lagern (z. B. Symmetrie/gleitend an einer ebenen Seitenfläche, "
                                    "elastisch gebettet), die Last als Verschiebung vorgeben oder den Kontakt reibungsfrei/verbunden "
                                    "rechnen. Hängt das Teil drehbar (z. B. Bügel auf einer Stange) und hält nur die Reibung das "
                                    "Drehmoment der Last, gibt es ohne große Drehung kein Gleichgewicht – dann den Weg vorgeben.")
                            w_new_gpu = (wp.array(cm.w.reshape(cm.n_rows, 48), dtype=wp.float64) if cm.dirs_changed else w_solve_gpu)
                            # Konvergenz über die resultierenden KNOTENkräfte der Kontaktkräfte λ: mehrere Kontaktpunkte teilen sich
                            # dieselben Voxelknoten (überbestimmt) – wie sich die Kraft auf diese Punkte verteilt, ist für die Lösung
                            # gleichgültig, wandert aber langsam weiter (Status einzelner Punkte wechselt endlos).
                            fl = row_forces(cm.lam, w_new_gpu)
                            rel_f = (max(float(np.linalg.norm(a_ - b_) / max(np.linalg.norm(a_), KRAFT_NULL)) for a_, b_ in zip(fl, fl_prev))
                                     if fl_prev is not None else 1.0)
                            fl_prev = fl
                            # Gleichgewicht (Doku 25 § 15): die ausgegebenen Kontaktkräfte λ (nach dem Schritt) gegen die Kräfte,
                            # die in der Lösung u tatsächlich wirken. K u = f + F(λ_u) gilt exakt (PCG) – weicht F(λ) davon ab
                            # (Statuswechsel, Reibprojektion), passen Kontaktkräfte und Verschiebung/Spannungen nicht zusammen.
                            fu = row_forces(lam_u, w_solve_gpu)
                            rel_eq = max((float(np.linalg.norm(a_ - b_) / max(np.linalg.norm(a_), np.linalg.norm(b_), KRAFT_NULL))
                                          for a_, b_ in zip(fl, fu)), default=0.0)
                            info["force_change"] = rel_f
                            info["equilibrium"] = rel_eq
                            # SP1 (M1): Fixpunkt – eine volle Runde ohne Statuswechsel, ohne Eindringung und ohne Änderung der
                            # Kontaktkräfte ergibt in jeder weiteren Runde dieselbe rechte Seite und dieselbe Lösung. Das
                            # Gleichgewichtsmaß ist dann kein Iterationsfehler mehr (offener Kontakt mit Kräften ~1e-5 N: rel_eq
                            # blieb bei 1,1e-3 > 1e-3 stehen, 60 Runden ohne Fortschritt, Teilschritt halbiert; P18 reibungsfrei
                            # 822 s, Doku 27 § 5.14)
                            stationaer = (it >= 1 and not loose and info["changed"] == 0 and info["penetration"] <= tol_pen
                                          and rel_f <= CONTACT_STATIONAER)
                            info["converged"] = (not cm.nonlinear) or (it >= 1 and not loose and info["penetration"] <= tol_pen
                                                                       and rel_f <= tol_f and rel_eq <= tol_f) or stationaer
                            print(f"Kontakt-Iteration {it + 1}{' (Zwischenrunde)' if loose else ''}: geschlossen {info['closed']}/{info['n_normal']}, "
                                  f"Statuswechsel {info['changed']}, Eindringung/Versatz {info['penetration']:.2e} mm "
                                  f"(Toleranz {tol_pen:.1e}), Änderung der Kontakt-Knotenkräfte {rel_f:.1e}, "
                                  f"Gleichgewicht {rel_eq:.1e} (Ziel {tol_f:.0e})")
                            if self.progress is not None:
                                self.progress.step(text=f"Kontakt-Iteration {it + 1}: {info['changed']} Statuswechsel")
                            contact_info = info
                            if not loose:
                                m_verlauf.append(max(rel_f, rel_eq))
                            m_neu = min(m_verlauf[-STILL_FENSTER:]) if len(m_verlauf) >= STILL_FENSTER else 0.0
                            m_alt = min(m_verlauf[:-STILL_FENSTER], default=float("inf"))
                            # Runden seit dem letzten Neusuchen der Gegenpunkte (Sprung = Neustart der Iteration, 100 %)
                            # KR3: die harte Grenze STILL_HART gilt für jeden nicht konvergierten Versuch (vorher nur über
                            # STILL_GRENZE – test_kr2 B hing bei 9 % Änderung ohne Statuswechsel 150 Runden fest)
                            if (not info["converged"] and cm.nonlinear
                                    and ((m_neu > STILL_GRENZE and it + 1 - it_paar >= STILL_RUNDEN
                                          and m_neu > STILL_BESSER * m_alt)
                                         or it + 1 >= STILL_HART)):
                                # KR2 (N4c): kein Fortschritt – nicht bis max_it (150) weiterrechnen
                                if n_halb >= TEIL_HALBIERUNG_MAX and n_fehl < TEIL_FEHL_MAX and n_tief < TEIL_TIEF_MAX:
                                    # kleinster Teilschritt: wie bisher nach max_it unkonvergiert übernehmen, aber schon jetzt
                                    # (P18 mit höherer Rastnase: der nächste Teilschritt konvergiert wieder); zählt als gescheitert
                                    # RK2: aber nicht, wenn die Kontaktkraft dabei auseinanderläuft (test_kr2 D5: 5 N → 1,8·10¹⁶ N
                                    # in einem Teilschritt übernommen, danach falsches Ergebnis) – dann Teilergebnis bis hierher
                                    fn_ = float(sum(r_["normal_force"] for r_ in cm.summary()))
                                    if fn_max_t[0] > 0.0 and not (fn_ <= KRAFT_SPRUNG_FAKTOR * fn_max_t[0]):
                                        raise KontaktStillstand(
                                            f"Kontakt läuft auseinander (Normalkraft {fn_:.3g} N, bisher höchstens "
                                            f"{fn_max_t[0]:.3g} N) – Teilschritt nicht übernommen.", ort=_stau_ort(u_tot, rel_paar))
                                    n_fehl += 1
                                    n_tief += 1
                                    print(f"WARNUNG: Teilschritt {j_t} ohne Fortschritt nach {it + 1} Kontakt-Iterationen – "
                                          f"nicht konvergiert übernommen ({n_fehl} von höchstens {TEIL_FEHL_MAX})")
                                    break
                                raise KontaktStillstand(
                                    f"Kontakt ohne Fortschritt ({it + 1} Kontakt-Iterationen, die Kontaktkräfte ändern sich noch um "
                                    f"mindestens {100 * min(m_verlauf[-STILL_FENSTER:]):.0f} % je Iteration).",
                                    ort=_stau_ort(u_tot, rel_paar))
                            if cm._gm and n_sprung < 10:
                                # Sprung im Teilschritt (Abschnappen: der Arm federt in EINER Lösung um viele Voxel zurück):
                                # die Gegenpunkte vom Teilschrittanfang gelten nicht mehr – sofort neu suchen, weiterrechnen
                                # (gemessen als Relativverschiebung der Partner – eine gemeinsame Bewegung zählt nicht)
                                sprung = float(np.max(np.linalg.norm(cm.relativ(u_tot) - rel_paar, axis=1)))
                                if sprung > GROSS_SPRUNG * hmin:
                                    print(f"Großes Gleiten: Sprung {sprung:.3f} mm im Teilschritt {j_t} – Gegenpunkte neu")
                                    ort_sprung = _stau_ort(u_tot, rel_paar)              # KR2: Ort vor dem Neusuchen
                                    # KR3 (N2/N7): springt die Lösung in die Gegenseite hinein (Arm federt ohne Kontakt
                                    # ganz zurück, Rastnase im Block), nur so weit gehen, bis sich die Flächen berühren,
                                    # und dort neu suchen – sonst wird die Nase zur falschen Seite herausgedrückt
                                    # (Kraftspitze 147 N beim Einrasten, Doku 33 „KR3“)
                                    pen_0 = cm.eindringung(u_paar, kontakt_mapper, roh=True)[0]
                                    grenze_ = pen_0 + EINDRING_MAX * hmin
                                    pen_z = cm.eindringung(u_tot, kontakt_mapper, roh=True)[0]
                                    if pen_z > grenze_ and n_halb < min(TEIL_HALBIERUNG_MAX, SPRUNG_HALBIERUNG):
                                        # zuerst wie jede andere Durchdringung: zurücksetzen und halbieren (nur begrenzen
                                        # verfälschte den groben P18-Fall test_op1 STARR: R_x/R_z 0,28 statt 0,20)
                                        raise KontaktDurchdringung(
                                            f"Sprung in die Gegenseite ({pen_z / hmin:.1f} Voxel).", ort=ort_sprung)
                                    if pen_z > grenze_:                  # danach: nur bis zur Berührung
                                        lo_, hi_ = 0.0, 1.0
                                        for _ in range(SPRUNG_SUCHE):
                                            mi_ = 0.5 * (lo_ + hi_)
                                            if cm.eindringung(u_paar + mi_ * (u_tot - u_paar), kontakt_mapper,
                                                              roh=True)[0] > grenze_:
                                                hi_ = mi_
                                            else:
                                                lo_ = mi_
                                        print(f"Großes Gleiten: Sprung bis zur Berührung begrenzt ({100 * lo_:.0f} %)")
                                        u_tot = u_paar + lo_ * (u_tot - u_paar)
                                    _neu_paaren(u_tot)
                                    u_paar = np.array(u_tot, dtype=np.float64)
                                    rel_paar = cm.relativ(u_tot)
                                    n_sprung += 1
                                    if n_sprung >= TEIL_SPRUNG_MAX and n_halb < TEIL_HALBIERUNG_MAX:
                                        raise KontaktStillstand(f"Kontakt pendelt ({n_sprung} Sprünge der Gegenpunkte in einem "
                                                                "Teilschritt).", ort=ort_sprung)
                                    sprung_max = max(sprung_max, sprung)
                                    fl_prev = None
                                    m_verlauf, it_paar = [], it + 1          # KR2: Stillstand ab hier neu zählen
                                    info["converged"] = False
                                    continue
                            if info["converged"]:
                                break
                            k_gpu = wp.array(rows_k(), dtype=wp.float64)                 # Operator immer exakt
                            if cm.dirs_changed:                                          # Reibung: Tangentialrichtungen gedreht
                                cm.w_gpu = wp.array(cm.w.reshape(cm.n_rows, 48), dtype=wp.float64)
                                _rn, _rw, _ = rows_struct()
                                rows_w_gpu = wp.array(_rw.reshape(len(_rn), 48), dtype=wp.float64)
                                if mg is not None:
                                    mg.set_contact(*rows_struct())
                                    if mg_state is not None:
                                        mg_state["dirty"] = True                 # Zeilenrichtungen weichen vom Anfangszustand ab
                            if (info["k_changed"] or cm.dirs_changed) and mg is not None:
                                mg.update_contact(rows_k())
                                if mg_state is not None:
                                    mg_state["kd"] = None                        # Steifigkeiten weichen vom Anfangszustand ab
                        if not cm.endlich() or not np.all(np.isfinite(u_tot)):
                            raise NumerikFehler("Ungültige Zahlen (NaN) in den Kontaktgrößen bzw. der Verschiebung.")
                        if not (contact_info or {}).get("converged") and cm.nonlinear and n_halb < TEIL_HALBIERUNG_MAX and cm._gm \
                                and (n_sprung >= TEIL_SPRUNG_MAX or it + 1 >= max_it):
                            # Pendeln: Gegenpunkte springen immer wieder bzw. Iterationsgrenze erreicht → kleinerer Teilschritt
                            raise NumerikFehler(f"Kontakt pendelt ({n_sprung} Sprünge, {it + 1} Kontakt-Iterationen).", )
                        pen_t = 0.0
                        if cm._gm:
                            # KR3 (N7): Überdeckungsprüfung – Gegenpunkte an der Lösung neu suchen und die echte Eindringung
                            # mit der des Lösers vergleichen. Mehr als EINDRING_MAX Voxel unbemerkt (Kante überfahren, Punkte
                            # ohne Gegenpunkt, Sprung an einem unsinnigen Zwischenstand) → zurücksetzen und halbieren
                            pen_t, ort_t = cm.eindringung(u_tot, kontakt_mapper)
                            # nur, wenn sie IN diesem Teilschritt entstanden ist (eine geerbte Durchdringung wird durch
                            # Halbieren nicht kleiner, sondern beim Neusuchen herausgedrückt)
                            if pen_t > EINDRING_MAX * hmin and pen_t > pen_letzt + EINDRING_MAX * hmin:
                                if n_halb < TEIL_HALBIERUNG_MAX:
                                    raise KontaktDurchdringung(
                                        f"Die Bauteile durchdringen sich um {pen_t / hmin:.1f} Voxel ({pen_t:.3f} mm).", ort=ort_t)
                                n_eindr += 1
                                print(f"WARNUNG: Teilschritt {j_t}: Durchdringung {pen_t / hmin:.1f} Voxel auch im kleinsten "
                                      "Teilschritt – übernommen")
                    except NumerikFehler as e_t:
                        cm.wiederherstellen(sicher_t[0])
                        u_letzt, contact_info = sicher_t[1], sicher_t[3]
                        warm["ext"] = sicher_t[2]
                        stats.clear(); stats.update(sicher_t[4])
                        if isinstance(e_t, ReibStartFehler):
                            # GW2: einmal mit „Gleiten zuerst“ wiederholen (gleicher Teilschritt, keine Halbierung)
                            cm._gleit_zuerst = True
                            n_gz = cm.gleiten_zuerst()
                            print(f"WARNUNG: {e_t} – Teilschritt {j_t} wird mit Gleiten als Start wiederholt "
                                  f"({n_gz} Reibzeilen)")
                            _operator_nachfuehren()
                            pcg_tol[0] = None
                            j_t -= 1
                            continue
                        _operator_nachfuehren()
                        pcg_tol[0] = None
                        j_t -= 1
                        if not isinstance(e_t, KontaktDurchdringung):   # KR3: Halbieren wegen Überdeckung ist kein Fehlschlag
                            n_fehl += 1
                            n_tief += int(n_halb >= TEIL_HALBIERUNG_MAX - 1)
                        if getattr(e_t, "ort", None) is not None:
                            ort_stau = e_t.ort
                        if n_halb >= TEIL_HALBIERUNG_MAX or n_fehl > TEIL_FEHL_MAX or n_tief > TEIL_TIEF_MAX:
                            ort_ = (f"Lastschritt {k_s} von {n_schritte}, " if n_schritte > 1 else "") + f"bei {100 * a_alt:.1f} % des Schritts"
                            stau_ = isinstance(e_t, KontaktStillstand)
                            text_ = (f"{str(e_t).rstrip('.')} – {ort_}, nach {n_fehl} gescheiterten Teilschritten, {n_halb} Halbierungen"
                                     + (f". Ort: x = {ort_stau[0]:.2f}, y = {ort_stau[1]:.2f}, z = {ort_stau[2]:.2f} mm"
                                        if ort_stau is not None else "")
                                     + ". " + ("Häufige Ursache: Die Teile verkeilen sich oder ein Teil läuft auf eine Kante bzw. Fläche, "
                                               "die nicht als Kontaktfläche gewählt ist (z. B. eine neue Seitenfläche nach „Geometrie "
                                               "anpassen“), und dringt dort ein. " if stau_ else "")
                                     + "Abhilfe: Kontaktflächen an dieser Stelle prüfen und ergänzen, Geometrie prüfen (Stufen, "
                                     "Kanten in Bewegungsrichtung), mehr Lastschritte, Netz feiner wählen (Rapid-Feinheit) "
                                     "oder den Kontakt reibungsfrei rechnen.")
                            if u_letzt is not None and (a_alt > 0.0 or k_s > 1):
                                # KR2 (N4c): Teilergebnis – Stand des letzten gültigen Teilschritts statt gar keiner Lösung
                                abbruch_info[0] = {"schritt": k_s, "anteil": a_alt, "text": text_, "ort": ort_stau}
                                break
                            raise RuntimeError(f"Die Rechnung ist abgebrochen: {text_}") from e_t
                        n_halb += 1
                        n_ok = 0
                        teil_verkleinert[0] = True
                        da_t *= 0.5
                        n_teil = j_t + int(np.ceil((1.0 - a_alt) / da_t - 1e-9))
                        print(f"WARNUNG: Teilschritt {j_t + 1} zurückgesetzt ({e_t}) – Teilschritt halbiert, "
                              f"jetzt {n_teil} Teilschritte (Halbierung {n_halb} von höchstens {TEIL_HALBIERUNG_MAX})")
                        self._warn("hinweis", "Teilschritt verkleinert",
                                   f"{e_t} Der Teilschritt wurde automatisch zurückgesetzt und halbiert – das Ergebnis ist "
                                   "davon nicht betroffen, die Rechnung dauert etwas länger.")
                        continue
                    a_alt = a_t
                    pen_letzt = pen_t
                    n_ok += 1
                    if n_halb and n_ok >= 2 and da_t < da_0:
                        # nach zwei gelungenen Teilschritten wieder größer (höchstens bis zur Anfangsgröße)
                        da_t, n_halb, n_ok = min(da_0, 2.0 * da_t), n_halb - 1, 0
                        n_teil = j_t + int(np.ceil((1.0 - a_alt) / da_t - 1e-9))
                    if n_halb == 0 and da_t >= da_0 - 1e-15:
                        # KR2: schwierige Stelle überwunden (Teilschritt wieder in voller Größe) – Fehlschläge neu zählen
                        # (P18 mit höherer Rastnase: zwei gelöste Stellen mit je 6 Halbierungen dürfen nicht abbrechen)
                        n_fehl = n_tief = 0
                    u_letzt = u_tot
                    if not (contact_info or {}).get("converged"):
                        teil_nicht_konv += 1
                    if cm._gm:
                        # Teilschrittverlauf und Ereignisse (KS7, Doku 25 § 19.10): Kurzbild des Kontakts je Teilschritt
                        verlauf_teil.append({"schritt": k_s, "teil": j_t, "n_teil": n_teil, "zeit": (k_s - 1) + a_t, "h": hmin,
                                             "kontakt_it": it + 1, "konvergiert": bool((contact_info or {}).get("converged")),
                                             "sprung": sprung_max, "eindringung": pen_t, "kontakte": cm.teilschritt_bild()})
                    if n_teil > 1:
                        zs_ = cm.summary()
                        fn_max_t[0] = max(fn_max_t[0], float(sum(r_["normal_force"] for r_ in zs_)))
                        if not letzt_t:                        # die letzte Stellung ist der Lastschritt selbst
                            # Anteil des Lastschritts = a_t (nach Halbierungen ist teil/n_teil nicht mehr der Anteil, KR3)
                            _t_vm = time.perf_counter()
                            vm_s_, s_s_ = stellung_vm(u_tot, th) if vm_stellung else (None, None)
                            e0_s_ = None
                            if th is not None and s_s_ is not None:     # SI1: Wärmedehnung je Knoten (Dehnung = C⁻¹σ + ε0)
                                e0_s_ = np.asarray(self._th_knoten(th, node_part)[1], dtype=np.float32)
                            _t_k = time.perf_counter()
                            stellungen.add(k_s, j_t, n_teil, u_tot, anteil=float(a_t),
                                           konvergiert=bool((contact_info or {}).get("converged")),
                                           normalkraft=float(sum(r_["normal_force"] for r_ in zs_)),
                                           reibkraft=float(sum(r_["friction_force"] for r_ in zs_)),
                                           vm=vm_s_, s=s_s_, e0=e0_s_, kontakt=_kontakt_stellung())
                            # ST1: Zeit je Stellung für Von-Mises (N86) und Kontaktdaten (N92), Doku 25 § 19.8
                            stellung_zeit["vm"] += _t_k - _t_vm
                            stellung_zeit["kontakt"] += time.perf_counter() - _t_k
                        print(f"Teilschritt {j_t}/{n_teil}: gepaart {info_p.get('gepaart', '–')} (neu {info_p.get('neu', 0)}, "
                              f"gelöst {info_p.get('geloest', 0)}), {it + 1} Kontakt-Iterationen"
                              f"{'' if (contact_info or {}).get('converged') else ' (nicht konvergiert)'}, Normalkraft "
                              f"{sum(r_['normal_force'] for r_ in zs_):.3f} N, Reibkraft {sum(r_['friction_force'] for r_ in zs_):.3f} N")
                        if self.progress is not None:
                            self.progress.step(text=f"Lastschritt {k_s}: {_teil_text(a_t)}")
                    fe_ = _fremd_eindringung(u_tot)
                    if fe_ is not None and not fe_.get("abbruch", True):
                        # KR4b (Entscheid): kleine Stelle → nur Meldung am Ergebnis, Rechnung läuft weiter
                        print("WARNUNG: " + fe_["text"])
                        self._warn("warning", "Kontaktfläche fehlt (kleine Stelle)", fe_["text"])
                        fe_ = None
                    if fe_ is not None:
                        # KR4: Teilergebnis an dieser Stellung (zeigt, wo das Teil eindringt) statt weiter ohne Frühabbruch
                        print("FEHLER: " + fe_["text"])
                        abbruch_info[0] = {"schritt": k_s, "anteil": float(a_t), "text": fe_["text"], "ort": fe_["ort"],
                                           "flaeche_fehlt": fe_}
                        break
                if self.progress is not None and hasattr(self.progress, "stelle"):
                    self.progress.stelle(None)                     # KR3 (N8): Kontaktrechnung dieses Schritts fertig
                if n_teil > 1 and abbruch_info[0] is None:
                    # ST1 (N87): endgültige Zahl der Teilschritte (= gelungene Teilschritte, der letzte ist der Lastschritt) in
                    # Stellungen und Teilschrittverlauf nachtragen – während der Rechnung änderte sie sich mit jeder Halbierung
                    n_teil = j_t
                    stellungen.n_teil_setzen(k_s, j_t)
                    for v_ in verlauf_teil:
                        if v_["schritt"] == k_s:
                            v_["n_teil"] = j_t
                if abbruch_info[0] is not None:
                    # KR2: Teilergebnis beim Anteil a_alt dieses Lastschritts – Verschiebung des letzten gültigen Teilschritts,
                    # Last und Wegvorgabe auf diesen Anteil, Kontaktzustand (schon zurückgesetzt) als Kontakt-Lastvektor
                    a_ab = float(abbruch_info[0]["anteil"])
                    rest_f = (1.0 - a_ab) * (np.asarray(f_solve, dtype=np.float64) - teil_f0)
                    f_solve = np.asarray(f_solve, dtype=np.float64) - rest_f
                    f_last = np.asarray(f_last, dtype=np.float64) - rest_f
                    g_ziel = teil_g0 + a_ab * (np.asarray(g_ziel, dtype=np.float64) - teil_g0)
                    g_np = g_ziel
                    u_tot = np.asarray(u_letzt, dtype=np.float64)
                    fc_gpu = wp.zeros(n_dof, dtype=wp.float64)
                    SM.zeilen_verteilen64(cm.nodes_gpu, cm.w_gpu, wp.array(cm.rhs_coefficients(), dtype=wp.float64), fc_gpu)
                    fc_last = fc_gpu.numpy()
                    stats["converged"] = False
                    print(f"FEHLER: Kontaktrechnung vorzeitig beendet – {abbruch_info[0]['text']}")
                    self._warn("hinweis", "Rechnung vorzeitig beendet (Kontakt)",      # Dialog: konvergenz_meldung (main)
                               f"Die Kontaktrechnung kommt nicht weiter: {abbruch_info[0]['text']} Gezeigt wird das Teilergebnis "
                               f"bis {100 * a_ab:.0f} % " + (f"von Lastschritt {k_s}" if n_schritte > 1 else "der Last")
                               + " (letzte gültige Stellung); die weiteren Stellungen fehlen.")
                # Anfang der Teilschritte des nächsten Lastschritts (auch ohne großes Gleiten: Halbierung nach NaN, RK1)
                teil_f0, teil_g0 = np.array(f_solve, dtype=np.float64), np.array(g_ziel, dtype=np.float64)
                if cm._gm:
                    if teil_nicht_konv > 1 or (teil_nicht_konv == 1 and (contact_info or {}).get("converged")):
                        print(f"WARNUNG: großes Gleiten – {teil_nicht_konv} von {n_teil} Teilschritten nicht konvergiert")
                pcg_tol[0] = None
                if not (contact_info or {}).get("converged"):
                    # Ausgegeben werden die Kontaktkräfte nach dem letzten Schritt (Kontaktbedingungen erfüllt: p ≥ 0,
                    # Coulomb); sie passen nur bis auf das Gleichgewichtsmaß zur Verschiebung und den Spannungen
                    print("WARNUNG: Kontakt-Iteration nicht konvergiert – Ergebnis prüfen (Kontaktstatus wechselt noch). "
                          f"Die ausgegebenen Kontaktkräfte weichen um {100 * (contact_info or {}).get('equilibrium', 1.0):.1f} % "
                          "von den Kräften der Verschiebungslösung ab.")
                    stats["converged"] = False
                for row in cm.summary():
                    print(f"Kontakt {row['index'] + 1} ({TYPE_LABELS.get(row['type'], row['type'])}): Normalkraft "
                          f"{row['normal_force']:.1f} N, Reibkraft {row['friction_force']:.1f} N, geschlossen "
                          f"{row['closed_area']:.1f}/{row['area']:.1f} mm², max. Druck {row['max_pressure']:.2f} MPa")
            for j, bj in enumerate(bolts):
                if j in bolt_ctrl:
                    print(f"Schraube {j+1}: Sollkraft {bj['F']:.1f} N, erreicht {bolt_forces[j]:.1f} N (Skalierung {bolt_scales[j]:.4f})")
                else:
                    print(f"Schraube {j+1}: {'eingefroren' if bj['schritt'] < k_s else 'noch nicht angezogen'} "
                          f"(Anziehschritt {bj['schritt']}), Kraft {bolt_forces[j]:.1f} N (Skalierung {bolt_scales[j]:.4f})")
            stab = None
            if has_springs:
                fs = float(np.linalg.norm(moden.kraefte(u_tot), axis=1).sum())
                print(f"Stabilisierungsfedern: Summe der Federkräfte {fs:.3e} N (sollte gegenüber den Lasten vernachlässigbar sein)")
                # Bezug für den Hinweis (Roadmap A4): Summe der Beträge der äußeren Knotenlasten bzw. der Kontakt-Normalkräfte
                # (bei reiner Verschiebungsvorgabe gibt es keine äußeren Lasten)
                ref = float(np.linalg.norm(f_last.reshape(-1, 3) - _weg_soll_kraft(k_s), axis=1).sum())
                if cm is not None:
                    ref = max(ref, sum(abs(r_["normal_force"]) for r_ in cm.summary()))
                stab = {"force": float(fs), "reference": ref,
                        "parts": [int(p) for p in range(self.n_parts) if np.any(spring_np[node_part == p])] if self.multi else [0]}
            # Ohne jede Lagerung (keine gesperrten Freiheitsgrade, keine Lager-Federzeilen, keine Stabilisierungsfedern) ist
            # die Aufgabe nur lösbar, wenn die Lasten im Gleichgewicht sind. Sonst kann der PCG trotzdem "konvergieren"
            # (Randzellen: Residuum fällt, während die Verschiebung ins Unendliche wächst, 3,5·10¹⁰ mm, v3.10.0, Doku 33).
            if n_locked_dofs == 0 and not support_rows and not has_springs:
                fv = f_last.reshape(-1, 3)
                P_ = self.voxel_mesh.points.astype(np.float64)
                scale_f = float(np.linalg.norm(fv, axis=1).sum())
                if scale_f > 0:
                    c_ = P_[used].mean(axis=0)
                    diag_ = float(np.linalg.norm(np.ptp(P_[used], axis=0)))
                    res_F = float(np.linalg.norm(fv.sum(axis=0)))
                    res_M = float(np.linalg.norm(np.cross(P_ - c_, fv).sum(axis=0)))
                    if res_F > 1e-6 * scale_f or res_M > 1e-6 * scale_f * diag_:
                        print(f"FEHLER: Modell ohne Lagerung mit nicht ausgeglichenen Lasten (Resultierende {res_F:.3g} N, "
                              f"Moment {res_M:.3g} Nmm) – keine Lösung. Lager ergänzen.")
                        self._warn("warnung", "Keine Lagerung, Lasten nicht im Gleichgewicht",
                                   f"Ohne Lagerung sind die Lasten nicht ausgeglichen (Resultierende {res_F:.3g} N, "
                                   f"Moment {res_M:.3g} Nmm) – keine Lösung. Lager ergänzen.")
                        stats["converged"] = False
            converged, n_iters, rel_residual = stats["converged"], stats["iters"], stats["rel"]
            x_gpu = wp.array(u_tot, dtype=wp.float64)
            # Knotenkräfte der Elemente K_elem·u (ohne Kontakt-, Lager- und Stabilisierungsfedern): Summe über die Knoten
            # hinter einer Schnittebene = über das Material übertragene Schnittkraft, exakt im Gleichgewicht der FE-Lösung
            # (Schnittkräfte, Roadmap I2.2, postprocessing/section_forces.py)
            nf_gpu = wp.zeros(n_dof, dtype=wp.float64)
            wp.launch(kernel=SM.ap64_kernel, dim=el_plan.n,
                      inputs=[el_plan.ziel, el_plan.ptr, el_plan.ent, elements_gpu, self.Ke_gpu, self.Ke_custom_gpu,
                              self.cell_to_custom_idx_gpu, self.elem_mat_gpu, x_gpu, nf_gpu])
            nodal_forces = nf_gpu.numpy().reshape(-1, 3)
            del nf_gpu
            if th is not None:                  # Wärmedehnung (W1): innere Knotenkräfte ∫ Bᵀ C(ε − ε0) dV = K_elem·u − f_th
                nodal_forces = nodal_forces - th["f"].reshape(-1, 3)
            # Lagerreaktion je festem Lager (Idee R): r = K_eff·u − f (f inkl. skalierter Vorspannlast und
            # Kontaktkräfte) nur in den gesperrten Richtungen der Knoten DIESES Lagers, dazu die Kräfte seiner eigenen
            # Federzeilen (−k·(cᵀu)·c). Äußere Lasten, Schwerkraft, Vorspannung, Kontakt-/Verbundkräfte und Reaktionen
            # anderer Lager zählen nicht mehr mit (bis v4.1.16: K_elem·u aller Knoten bis 2 Voxel neben der Fläche).
            # R11 (OP1, U108): Reaktion je Lager aller Arten (fest, gleitend/Symmetrie, Zylinder, Bettung) und Kraft an jeder
            # Wegvorgabe. An Knoten, die mehrere Randbedingungen sperren (gemeinsame Kanten), wird die Reaktion nach den
            # Sperrmatrizen aufgeteilt (Anteil X_bc·C⁺·r, Summe der Anteile = r) – bis v5.2.9 zählte jedes feste Lager die
            # ganze Kantenreaktion, die Kräftebilanz war dort doppelt. bc_react (Spannung aus den Lagerreaktionen) bleibt
            # wie bisher: volle Reaktion an den Knoten der festen Lager.
            support_reactions = []              # Lagerreaktionen je Lager für die Anzeige (F1)
            bc_react = {}
            weg_kraft = np.zeros(3)             # Kraft der Wegvorgaben auf das Modell (Summe, N)
            weg_kraefte = []                    # je Wegvorgabe {key, force}
            if weg_react or weg_soll or any(bc.get("type") == "support" and self._art(bc) not in LAGER_GELENK for bc in self.bcs):
                f_tot = f_solve.copy()                  # Lastvektor des Schritts (inkl. eingefrorener Vorspannlast)
                if fc_last is not None:
                    f_tot += fc_last
                for j_ in bolt_ctrl:                     # kraftgesteuerte Schrauben dieses Schritts
                    f_tot += bolt_scales[j_] * np.asarray(bolts[j_]["f_pre"], dtype=np.float64)
                if kop_kraft[0] is not None:             # RP1: Kopplungskraft der nachgiebigen Fernpunkte wirkt wie eine Last
                    f_tot += kop_kraft[0]
                r_eff = _reaction(u_tot, f_tot)
                r_lock = np.einsum("nij,nj->ni", np.eye(3)[None] - proj_np, r_eff)   # nur gesperrte Richtungen
                u3 = u_tot.reshape(-1, 3)
                cp_full = np.zeros((n_points, 3, 3))
                if C_pinv is not None:
                    cp_full[active] = C_pinv

                def _anteil(R_, eintraege):
                    """R_[idx] += X·C⁺·r je Sperreintrag (idx, X) einer Randbedingung."""
                    for idx_, X_ in eintraege:
                        X_ = np.broadcast_to(np.asarray(X_, dtype=np.float64), (len(idx_), 3, 3))
                        np.add.at(R_, idx_, np.einsum("nij,njk,nk->ni", X_, cp_full[idx_], r_lock[idx_]))

                for bc in self.bcs:
                    st = bc.get("subtype", "")
                    rec = support_react.get(id(bc))
                    if bc.get("type") != "support" or self._art(bc) in LAGER_GELENK or rec is None:
                        continue
                    lk = rec.get("locked")
                    if (lk is None or not len(lk)) and rec.get("rows") is None:
                        continue
                    R_f = np.zeros((n_points, 3), dtype=np.float64)        # Federzeilen (Hybrid-Lager, Bettung)
                    if rec.get("rows") is not None:
                        rn, rw, _re, rk = support_rows[rec["rows"]]
                        s_ = np.einsum("rnd,rnd->r", rw, u3[rn])
                        np.add.at(R_f, rn.ravel(), (-(rk * s_)[:, None, None] * rw).reshape(-1, 3))
                    if self._voll_gesperrt(bc):              # LG1: auch Zylinder radial+tangential+axial (= Fest)
                        R_b = R_f.copy()
                        if lk is not None and len(lk):
                            R_b[lk] += r_lock[lk]
                        idx_v = np.where(np.any(R_b != 0.0, axis=1))[0]
                        bc_react[id(bc)] = (idx_v, R_b[idx_v])
                    R_a = R_f
                    if lk is not None and len(lk):
                        _anteil(R_a, rec.get("X") or [(lk, np.eye(3))])
                    idx_b = np.where(np.any(R_a != 0.0, axis=1))[0]
                    # Ergebnisausgabe je Lager (F1): Kraft und Moment um den Flächenschwerpunkt, Reaktion auf das Bauteil (N, Nmm)
                    try:
                        ctr = np.asarray(bc["face_mesh"].center_of_mass(), dtype=np.float64)
                    except Exception:                                        # noqa: BLE001 – Schwerpunkt nur Anzeige
                        ctr = self.voxel_mesh.points[idx_b].mean(axis=0) if len(idx_b) else np.zeros(3)
                    Fb = R_a.sum(axis=0)
                    Mb = np.cross(self.voxel_mesh.points[idx_b].astype(np.float64) - ctr, R_a[idx_b]).sum(axis=0) if len(idx_b) else np.zeros(3)
                    support_reactions.append({"key": bc.get("key"), "subtype": st, "center": ctr.tolist(),
                                              "force": Fb.tolist(), "moment": Mb.tolist(), "n_nodes": int(len(idx_b))})
                # LG1: Federzeilen der Wegvorgaben im Mischverfahren: Kraft −k·(wᵀu − Faktor·s)·w auf das Bauteil
                weg_zeilen = {}
                for e_ in weg_soll:
                    rn, rw, _re, rk = support_rows[e_["rows"]]
                    fac_ = schritt_faktor(e_["bc"], k_s, n_schritte) if n_schritte > 1 else 1.0
                    s_ = np.einsum("rnd,rnd->r", rw, u3[rn]) - fac_ * e_["s"]
                    R_z = np.zeros((n_points, 3), dtype=np.float64)
                    np.add.at(R_z, rn.ravel(), (-(rk * s_)[:, None, None] * rw).reshape(-1, 3))
                    weg_zeilen[id(e_["bc"])] = R_z
                weg_bcs = {id(b_): b_ for b_, _i, _X in weg_react}
                weg_bcs.update({id(e_["bc"]): e_["bc"] for e_ in weg_soll})
                for bid_, bc_ in weg_bcs.items():                          # Kraft an der Wegvorgabe (je Schritt „frei“)
                    R_w = weg_zeilen.get(bid_, np.zeros((n_points, 3), dtype=np.float64)).copy()
                    lk_w = []
                    for b_, idx_, X_ in weg_react:
                        if b_ is not bc_:
                            continue
                        fr_ = schritt_frei(bc_, k_s) if n_schritte > 1 else None
                        if fr_:
                            Q_ = np.diag((~np.asarray(fr_, dtype=bool)).astype(np.float64))
                            X_ = Q_ @ np.asarray(X_, dtype=np.float64) @ Q_
                        _anteil(R_w, [(idx_, X_)])
                        lk_w.append(idx_)
                    if self._voll_gesperrt(bc_):
                        # LG1: Spannung aus der Reaktion wie bei „Fest“ (volle Reaktion an den gesperrten Knoten + Federzeilen)
                        R_b = weg_zeilen.get(bid_, np.zeros((n_points, 3), dtype=np.float64)).copy()
                        for idx_ in lk_w:
                            R_b[idx_] += r_lock[idx_]
                        idx_v = np.where(np.any(R_b != 0.0, axis=1))[0]
                        bc_react[bid_] = (idx_v, R_b[idx_v])
                    Fw = R_w.sum(axis=0)
                    weg_kraft += Fw
                    weg_kraefte.append({"key": bc_.get("key"), "force": Fw.tolist()})
            # Gelenke (G4): übertragene Kraft und Moment um den Referenzpunkt (Reaktion auf das Bauteil, N, Nmm; Moment ≈ 0 in
            # den freien Drehrichtungen)
            for rg in rigids:
                if rg.get("hinge") and rg.get("R") is not None:
                    support_reactions.append({"key": rg.get("key"), "subtype": rg.get("subtype", ""), "center": rg["Xr"].tolist(),
                                              "force": np.asarray(rg["R"][:3]).tolist(), "moment": np.asarray(rg["R"][3:]).tolist(),
                                              "n_nodes": int(len(rg["nodes"]))})
            for rb in rbe3s:                     # RP1: Fernpunkt nachgiebig – Kopplungskraft und -moment um den Punkt
                if rb.get("R") is not None:
                    support_reactions.append({"key": rb.get("key"), "subtype": rb.get("subtype", ""), "center": rb["Xr"].tolist(),
                                              "force": np.asarray(rb["R"][:3]).tolist(), "moment": np.asarray(rb["R"][3:]).tolist(),
                                              "n_nodes": int(len(rb["knoten"]))})
            # Ergebnis des Schritts festhalten (Spannungen danach, Kontaktzustand als Kopie)
            schritt_daten.append({
                "u": u_tot, "bolt_scales": bolt_scales, "bolt_forces": bolt_forces, "th": th, "f_last": f_last,
                "converged": converged, "iters": n_iters, "rel": rel_residual, "stab": stab, "nodal_forces": nodal_forces,
                "bc_react": bc_react, "support_reactions": support_reactions, "contact_info": contact_info,
                "weg_kraft": weg_kraft, "weg_kraefte": weg_kraefte,
                "cm": cm.zustand() if cm is not None else None,
                # KT3 (N85): Paarung des großen Gleitens am Schrittende – sonst zeigte jeder frühere Lastschritt seinen Druck
                # an den Gegenpunkten des LETZTEN Schritts (P18, 3 Lastschritte: Schritt 1 am Haken bei x = 15 mm statt 18 mm)
                "cm_paar": ({n_: getattr(cm, n_).copy() for n_ in ("c_xm", "c_em", "c_Nm")}
                            if cm is not None and cm._gm else None),
                "cm_iter": (cm.iteration - cm_it0) if cm is not None else 0,
                "stellungen": stellungen.von_schritt(k_s),
                "rigid_couplings": [{"point": rg["Xr"].tolist(), "U": np.asarray(rg.get("U", np.zeros(3))).tolist(),
                                     "theta": np.asarray(rg.get("theta", np.zeros(3))).tolist()} for rg in rigids]})
            if k_s < n_schritte and abbruch_info[0] is None:      # KR2: Teilergebnis nicht als fertigen Schritt ablegen
                # Schrauben dieses Schritts einfrieren (Skalierung fest), Reibungsgeschichte fortschreiben (Doku 48 § 3.4)
                for j_ in bolt_ctrl:
                    bolts[j_]["scale"] = float(bolt_scales[j_])
                if cm is not None:
                    n_sp = cm.schritt_abschliessen()
                    if n_sp:
                        print(f"Lastschritt {k_s}: bleibender Reibschlupf an {n_sp} Kopplungspunkten")
                if ls_digest is not None:
                    # Zustand nach Schritt k für die nächsten Lastfälle ablegen (Arrays werden nur gelesen, nicht kopiert)
                    sd_ = schritt_daten[-1]
                    pos_ = {id(bc_): i_ for i_, bc_ in enumerate(self.bcs)}
                    scache["lastschritte"][k_s] = {
                        "digest": ls_digest[k_s - 1],
                        "daten": {k_: v_ for k_, v_ in sd_.items() if k_ != "bc_react"},
                        "bc_react_idx": {pos_[i_]: v_ for i_, v_ in sd_["bc_react"].items() if i_ in pos_},
                        "cm": None if cm is None else {**cm.zustand(), "w": cm.w.copy(), "dirs_changed": cm.dirs_changed},
                        "scales": [float(b_["scale"]) for b_ in bolts],
                        "warm_ext": None if warm["ext"] is None else warm["ext"].numpy(),
                        "warm_pre": [None if w_ is None else w_.numpy() for w_ in warm["pre"]]}
        # Spannungen und Dehnungen auf GPU berechnen
        # x_gpu ist float64 (Solver-Präzision). Die Spannungs-Kernel lesen float64 und rechnen je Element mit der
        # Verschiebung relativ zu Knoten 0 (Dehnung ist translationsunabhängig); erst diese kleinen Differenzen werden
        # auf float32 gekürzt. Vorher wurde die absolute Verschiebung gekürzt: bei großer Starrkörperbewegung
        # (50 mm, h = 0,5 mm) ~1 MPa Fehler (Roadmap A1, Doku 35).
        # GPU-Speicher: Multigrid-Hierarchie (~0,5 KB/Voxel) und PCG-Hilfsfelder werden hier nicht mehr gebraucht. Mit
        # Zwischenspeicher (Lastfälle, Topologie) bleibt die Hierarchie für die nächste Rechnung erhalten, außer das Netz
        # ist größer als MG_KEEP_CELLS (dann wäre der Spitzenspeicher der Spannungsberechnung entscheidend).
        if scache is not None and n_cells > MG_KEEP_CELLS:
            scache.pop("mg", None)
            mg_state = None
        if mg_state is None:
            mg = None
        q_gpu = r32 = z32 = None
        rows_nodes_gpu = rows_w_gpu = k_gpu = None
        proj_act_idx_gpu = proj_act_val_gpu = proj_dense[0] = None
        ergebnisse = []
        ereignisse_teil = kontakt_ereignisse(verlauf_teil) if verlauf_teil else []     # KS7
        for e_ in ereignisse_teil:
            print(f"Kontakt-Ereignis: {e_['art']} bei Zeit {e_['zeit']:.3f} (Lastschritt {e_['schritt']}, Teilschritt "
                  f"{e_['teil']})" + (f", Normale {np.round(e_['normale'], 3)}" if e_.get('normale') is not None else "")
                  + (f", Sprung {e_['sprung_mm']:.3f} mm" if 'sprung_mm' in e_ else ""))
        if stellungen.liste:
            print(f"Stellungen: {len(stellungen.liste)} von {stellungen.gesehen} Teilschritten im Ergebnis "
                  f"({stellungen.nbytes / 1e6:.0f} MB, davon Kontakt "
                  f"{sum(kontakt_bytes(e_) for e_ in stellungen.liste) / 1e6:.2f} MB); Zeit Von-Mises "
                  f"{stellung_zeit['vm']:.2f} s, Kontaktdaten {stellung_zeit['kontakt']:.2f} s")
            self.stellung_zeit = dict(stellung_zeit, n=stellungen.gesehen)      # ST1: Messung N86/N92
        for k_s, sd in enumerate(schritt_daten, start=1):
            # Spannungen je Lastschritt aus dessen Verschiebung (N = 1: genau die eine Lösung wie ohne Schritte)
            u_tot, bolt_scales, bolt_forces, th = sd["u"], sd["bolt_scales"], sd["bolt_forces"], sd["th"]
            converged, n_iters, rel_residual, stab = sd["converged"], sd["iters"], sd["rel"], sd["stab"]
            nodal_forces, bc_react, support_reactions = sd["nodal_forces"], sd["bc_react"], sd["support_reactions"]
            contact_info, f_last = sd["contact_info"], sd["f_last"]
            if cm is not None:
                cm.zustand_setzen(sd["cm"])
                if sd.get("cm_paar"):
                    cm.zustand_setzen(sd["cm_paar"])
            faktor_fn = None if n_schritte == 1 else (lambda bc_, _k=k_s: schritt_faktor(bc_, _k, n_schritte))
            x_gpu = wp.array(u_tot, dtype=wp.float64)
            strains_gpu = wp.zeros((n_cells, 6), dtype=wp.float32)
            stresses_gpu = wp.zeros((n_cells, 6), dtype=wp.float32)
            node_mat_gpu = wp.array(node_mat, dtype=wp.int32)

            self._stage("Spannungen und Dehnungen")
            print("Berechne Spannungen und Dehnungen...")
            # Zusatzmoden der Elemente (inkompatible Moden): R je Werkstoff (volle Zellen) + je Cut-Cell-Muster
            n_mat = len(self.Ke_std_np)
            use_modes = 1
            R_cust = getattr(self, "R_custom", np.zeros((0, 9, 24)))
            Gb_cust = getattr(self, "Gbar_custom", np.zeros((0, 6, 9)))
            if len(R_cust) != len(Ke_custom):
                R_cust = np.zeros((len(Ke_custom), 9, 24)); Gb_cust = np.zeros((len(Ke_custom), 6, 9))
            R_key = (np.asarray(self.mat_E, dtype=np.float64).tobytes(), np.asarray(self.mat_nu, dtype=np.float64).tobytes(),
                     np.asarray(self.h, dtype=np.float64).tobytes())
            if scache is not None and scache.get("R_std_key") == R_key:       # Topologie: 101 Dichtestufen, jede Iteration gleich
                R_std = scache["R_std"]
            else:
                R_std = np.stack([incompatible_standard(E, nu, self.h)[1] for E, nu in zip(self.mat_E, self.mat_nu)])
                if scache is not None:
                    scache["R_std_key"], scache["R_std"] = R_key, R_std
            R_all_gpu = wp.array(np.concatenate([R_std, R_cust]).astype(np.float32), dtype=wp.float32)
            Gbar_all_gpu = wp.array(np.concatenate([np.zeros((n_mat, 6, 9)), Gb_cust]).astype(np.float32), dtype=wp.float32)
            G27_gpu = wp.array(np.stack([_G_matrix(*g, self.h) for g in _GP27]).astype(np.float32), dtype=wp.float32)
            custom_idx_gpu = wp.array(cell_to_custom_idx.astype(np.int32), dtype=wp.int32)
            wp.launch(kernel=compute_stresses_kernel, dim=n_cells,
                      inputs=[elements_gpu, x_gpu, self.B_gpu, self.C_gpu, self.elem_mat_gpu, custom_idx_gpu, n_mat,
                              R_all_gpu, Gbar_all_gpu, use_modes, strains_gpu, stresses_gpu])

            print("Berechne Knoten-Spannungen (L2-Projektion aus Integrationspunkten im Material)...")
            n_points = self.voxel_mesh.n_points
            nodal_strains_sum = wp.zeros((n_points, 6), dtype=wp.float32)
            nodal_weights = wp.zeros(n_points, dtype=wp.float32)
            nodal_strains_gpu = wp.zeros((n_points, 6), dtype=wp.float32)
            nodal_stresses_gpu = wp.zeros((n_points, 6), dtype=wp.float32)
            B27, N27, W27 = get_gauss27_data(self.h)
            B27_gpu = wp.array(B27.astype(np.float32), dtype=wp.float32)
            N27_gpu = wp.array(N27.astype(np.float32), dtype=wp.float32)
            W27_gpu = wp.array(W27.astype(np.float32), dtype=wp.float32)
            wp.launch(kernel=l2_recovery_kernel, dim=n_cells,
                      inputs=[elements_gpu, x_gpu, wp.array(cell_gp_mask, dtype=wp.int32), B27_gpu, N27_gpu, W27_gpu, 27,
                              custom_idx_gpu, self.elem_mat_gpu, n_mat, R_all_gpu, G27_gpu, Gbar_all_gpu, use_modes,
                              nodal_strains_sum, nodal_weights])
            wp.launch(kernel=l2_normalize_kernel, dim=n_points, inputs=[self.C_gpu, node_mat_gpu, nodal_strains_sum, nodal_weights, nodal_strains_gpu, nodal_stresses_gpu])
            nodal_counts = np.bincount(cells.ravel(), minlength=n_points).astype(np.int32)

            # Randschicht-Knoten (an geschnittenen Zellen und an der Oberfläche des Voxelnetzes): Patch-Rückgewinnung aus
            # den Integrationspunkten im Material plus Randbedingung an der Oberfläche (frei / Druck), siehe
            # boundary_spr_kernel. Oberflächenknoten = Knoten mit weniger als 8 Zellen (auch ohne Cut-Cells).
            # Randknoten, Zellschlüssel und deren Sortierung hängen nur vom Netz (Zellen, Randzellenmuster, Gitterindizes) ab,
            # nicht von der Last: mit Zwischenspeicher je Netz (und je Muster-Zuordnung, die sich in der Topologie mit der Dichte
            # ändert) einmal bestimmt und samt GPU-Feldern wiederverwendet (Messhalterung 0,5 s je weiterer Rechnung)
            import hashlib
            surf_key = None
            if scache is not None:
                surf_key = (id(node_ijk), hashlib.md5(np.ascontiguousarray(cell_to_custom_idx).tobytes()).hexdigest())
            sf = scache.get("surf") if scache is not None else None
            if sf is None or sf["key"] != surf_key:
                sf = {"key": surf_key, "any": False}
                surf_cell = np.any(nodal_counts[cells] < 8, axis=1) | (cell_to_custom_idx >= 0)
                if np.any(surf_cell):
                    sf["any"] = True
                    # Gitterindizes (je Bauteil verschoben) wie beim Multigrid-Aufbau: gleiche Zellen, gleicher Ursprung
                    # → dieselben Werte; nur Stützstellen im eigenen Bauteil
                    boundary_n = np.zeros(n_points, dtype=bool)
                    boundary_n[cells[surf_cell].ravel()] = True
                    bnodes = np.where(boundary_n)[0].astype(np.int32)
                    sf["bnodes"] = bnodes
                    if len(bnodes) > 0:
                        cik = node_ijk[cells[:, 0]] + (1 << 20)           # Zelle = Gitterindex ihrer Ecke 0 (kleinste)
                        ckeys = (cik[:, 0] << 42) | (cik[:, 1] << 21) | cik[:, 2]
                        corder = np.argsort(ckeys)
                        sf["gpu"] = (wp.array(bnodes, dtype=wp.int32), wp.array(node_ijk.astype(np.int32), dtype=wp.vec3i),
                                     wp.array(ckeys[corder], dtype=wp.int64), wp.array(corder.astype(np.int32), dtype=wp.int32))
                if scache is not None and n_cells <= MG_KEEP_CELLS:      # große Netze: GPU-Speicher nicht über die Rechnung halten
                    scache["surf"] = sf
            if sf["any"]:
                t_bx = time.time()
                pts64 = self.voxel_mesh.points.astype(np.float64)
                bnodes = sf["bnodes"]
                if len(bnodes) > 0:
                    srel, sn, smode, sp = self._surface_conditions(bnodes, node_part, pts64, contact=cm,
                                                                   cache_key=sf["key"] if scache is not None else None,
                                                                   faktor=faktor_fn)
                    if th is not None:
                        # Wärmedehnung (W1): der Kernel setzt (C ε)_nn = sp; gefordert ist σ_nn = (C ε)_nn − s = sp →
                        # (C ε)_nn = sp + s (s = E·α·ΔT/(1−2ν) des Bauteils). Kopie: sp kann aus dem Zwischenspeicher stammen
                        # TR2: s je Knoten (Temperaturfeld bzw. Bauteil); beim Temperaturfeld s AM OBERFLÄCHENPUNKT (die
                        # Bedingung gilt dort, bis 1–2 Voxel vom Knoten entfernt – mit s des Knotens: TH7R 3,3 MPa Fehler)
                        s_kn = self._th_knoten(th, node_part)[0]
                        s_b = (self._feld_am_flaechenpunkt(s_kn, node_ijk, bnodes, srel, nodal_counts > 0)
                               if "s_node" in th else s_kn[bnodes])
                        sp = (np.asarray(sp, dtype=np.float64) + s_b).astype(np.float32)
                    gp01 = np.array([[(1.0 + g[0]) / 2, (1.0 + g[1]) / 2, (1.0 + g[2]) / 2] for g in _GP27], dtype=np.float32)
                    wp.launch(kernel=boundary_spr_kernel, dim=len(bnodes),
                              inputs=[*sf["gpu"],
                                      elements_gpu, x_gpu, wp.array(cell_gp_mask, dtype=wp.int32), B27_gpu,
                                      wp.array(gp01, dtype=wp.vec3), W27_gpu, SPR_RADIUS, float(SPR_CUT_WEIGHT), float(SPR_QUAD_RIDGE),
                                      custom_idx_gpu, self.elem_mat_gpu, n_mat, R_all_gpu, G27_gpu, Gbar_all_gpu, use_modes,
                                      wp.array(srel, dtype=wp.vec3), wp.array(sn, dtype=wp.vec3),
                                      wp.array(smode, dtype=wp.int32), wp.array(sp, dtype=wp.float32),
                                      self.C_gpu, node_mat_gpu, nodal_strains_gpu, nodal_stresses_gpu])
                    wp.synchronize()
                    print(f"Randschicht (Patch-Rückgewinnung) für {len(bnodes)} Knoten in {time.time() - t_bx:.2f}s "
                          f"({int(smode.sum())} mit Randbedingung an der Oberfläche)")

            # Fehlerschätzer (Ausbauplan 31, Maßnahme 1.5): Unterschied geglättete <-> rohe Spannung je Knoten
            err_sum = wp.zeros(n_points, dtype=wp.float32)
            err_w = wp.zeros(n_points, dtype=wp.float32)
            wp.launch(kernel=stress_error_kernel, dim=n_cells,
                      inputs=[elements_gpu, x_gpu, wp.array(cell_gp_mask, dtype=wp.int32), B27_gpu, N27_gpu, W27_gpu,
                              custom_idx_gpu, self.elem_mat_gpu, n_mat, R_all_gpu, G27_gpu, Gbar_all_gpu, use_modes,
                              self.C_gpu, nodal_stresses_gpu, float(SPR_CUT_WEIGHT), err_sum, err_w])

            # Ergebnisse zurück auf CPU holen
            wp.synchronize()
            displacements = x_gpu.numpy().reshape(-1, 3)
            raw_strains = strains_gpu.numpy()
            raw_stresses = stresses_gpu.numpy()
            # Vorspannung (Anfangsspannung) zur angezeigten Spannung in der Schraube addieren
            node_prestress = np.zeros((n_points, 6))
            if bolts:
                cell_count = np.bincount(cells.ravel(), minlength=n_points).astype(np.float64)
                for sc, b in zip(bolt_scales, bolts):
                    sv = (sc * b["sigma0"]).astype(np.float32)
                    raw_stresses[b["cells"]] += sv
                    frac = np.bincount(cells[b["cells"]].ravel(), minlength=n_points) / np.maximum(cell_count, 1.0)
                    node_prestress += frac[:, None] * (sc * b["sigma0"])[None, :]
            if th is not None:
                # Wärmedehnung (W1, Doku 47): σ = C(ε − ε0) = C ε − s·m je Bauteil (s = E·α·ΔT/(1−2ν), m = [1,1,1,0,0,0]); die
                # Dehnungen bleiben Gesamtdehnungen ε (inkl. α·ΔT)
                raw_stresses[:, :3] -= self._th_zellen(th).astype(np.float32)[:, None]    # TR2: Feld in der Zellmitte

            # Querkontraktion je Zelle/Knoten (Werkstoff je Bauteil)
            nu_cell = self.mat_nu[elem_mat] if self.multi else self.nu
            nu_node = self.mat_nu[node_mat] if self.multi else self.nu

            # Von Mises und Principal auf CPU auswerten (sehr schnell mit numpy)
            stress_vm, stress_wp, _ = compute_invariants(raw_stresses, is_strain=False)

            strain_vm, strain_wp, _ = compute_invariants(raw_strains, is_strain=True, nu=nu_cell)
            strain_wp = strain_wp * 100.0 # in %

            nodal_stresses_cpu = nodal_stresses_gpu.numpy()
            if bolts:
                nodal_stresses_cpu = (nodal_stresses_cpu + node_prestress).astype(np.float32)
            nodal_strains_cpu = nodal_strains_gpu.numpy()
            e0_node = None
            if th is not None:                  # Wärmedehnung (W1): Knotenspannungen σ = C ε − s·m (wie die Elementspannungen)
                s_kn, e0_kn = self._th_knoten(th, node_part)                # TR2: je Knoten (Feld bzw. Bauteil)
                s_node = np.where(nodal_counts > 0, s_kn, 0.0)
                nodal_stresses_cpu[:, :3] -= s_node.astype(np.float32)[:, None]
                e0_node = np.where(nodal_counts > 0, e0_kn, 0.0)
            # Spannung an festen Lagerflächen aus den Lagerreaktionen (ab v4.1.0, Doku 44 § 7)
            t_lr = time.time()
            self._support_reaction_stresses(nodal_stresses_cpu, bc_react, nu_node, nodal_strains=nodal_strains_cpu, node_part=node_part,
                                            E_node=(self.mat_E[node_mat] if self.multi else self.E), e0_node=e0_node)
            print(f"    ({time.time() - t_lr:.2f}s)")

            n_stress_vm, n_stress_wp, n_stress_p = compute_invariants(nodal_stresses_cpu, with_p=True)
            n_strain_vm, n_strain_wp, n_strain_p = compute_invariants(nodal_strains_cpu, is_strain=True, with_p=True, nu=nu_node)
            n_strain_wp = n_strain_wp * 100.0  # in % (Fix: fehlte, Anzeige ist "%")
            n_strain_p = n_strain_p * 100.0    # in %
            n_stress_gdh = compute_gdh(n_stress_p, nu_node)
            # Fehlerschätzer: Knotenwert = sqrt(gewichtetes Mittel der quadrierten Differenzen); relativ zur örtlichen
            # Von-Mises-Spannung, nach unten begrenzt auf 5 % der größten (sonst explodiert der Wert in fast spannungsfreien Zonen)
            _es, _ew = err_sum.numpy(), err_w.numpy()
            n_err = np.sqrt(np.where(_ew > 0, _es / np.maximum(_ew, 1e-30), 0.0)).astype(np.float32)
            _ref = np.maximum(n_stress_vm, 0.05 * float(np.max(n_stress_vm)) if len(n_stress_vm) else 1.0)
            n_err_rel = (100.0 * n_err / np.maximum(_ref, 1e-12)).astype(np.float32)

            out = {
                "displacements": displacements,
                "stress_vm": stress_vm,
                "stress_wp": stress_wp,
                "strain_vm": strain_vm,
                "strain_wp": strain_wp,
                "nodal_stress_vm": n_stress_vm,
                "nodal_stress_wp": n_stress_wp,
                "nodal_strain_vm": n_strain_vm,
                "nodal_strain_wp": n_strain_wp,
                "nodal_stress_xx": nodal_stresses_cpu[:, 0],
                "nodal_stress_yy": nodal_stresses_cpu[:, 1],
                "nodal_stress_zz": nodal_stresses_cpu[:, 2],
                "nodal_strain_xx": nodal_strains_cpu[:, 0] * 100.0,  # in %
                "nodal_strain_yy": nodal_strains_cpu[:, 1] * 100.0,
                "nodal_strain_zz": nodal_strains_cpu[:, 2] * 100.0,
                "nodal_stress_xy": nodal_stresses_cpu[:, 3],
                "nodal_stress_yz": nodal_stresses_cpu[:, 4],
                "nodal_stress_xz": nodal_stresses_cpu[:, 5],
                "nodal_strain_xy": nodal_strains_cpu[:, 3] * 100.0,   # technische Gleitung, in %
                "nodal_strain_yz": nodal_strains_cpu[:, 4] * 100.0,
                "nodal_strain_xz": nodal_strains_cpu[:, 5] * 100.0,
                "nodal_stress_p1": n_stress_p[:, 0],
                "nodal_stress_p2": n_stress_p[:, 1],
                "nodal_stress_p3": n_stress_p[:, 2],
                "nodal_strain_p1": n_strain_p[:, 0],
                "nodal_strain_p2": n_strain_p[:, 1],
                "nodal_strain_p3": n_strain_p[:, 2],
                "nodal_stress_gdh": n_stress_gdh,
                # Fehlerschätzer: Von-Mises der Differenz geglättet <-> roh (MPa) und bezogen auf die örtliche Spannung (%)
                "nodal_stress_err": n_err,
                "nodal_stress_err_rel": n_err_rel,
                "stress_xx": raw_stresses[:, 0],
                "stress_yy": raw_stresses[:, 1],
                "stress_zz": raw_stresses[:, 2],
                "nodal_counts": nodal_counts,  # Anzahl angrenzender Zellen je Knoten
                "cell_volume_fraction": cell_volume_fraction,
                "bolt_forces": bolt_forces,
                "converged": converged,
                "iterations": n_iters,
                "relative_residual": rel_residual,
                "node_part": node_part,
                # Modellwarnungen [{level: "warnung"|"hinweis", title, text, bc_key}] (Doku 21 § Modellwarnungen)
                "model_warnings": [{k: v for k, v in w.items() if k != "_id"} for w in self.model_warnings],
                "stabilization": stab,          # None oder {force, reference, parts}: schwache Federn an Bauteilen ohne Lager
                "support_reactions": support_reactions,   # [{key, subtype, center, force, moment, n_nodes}] (F1)
                "nodal_forces": nodal_forces.astype(np.float32),   # K_elem·u je Knoten (N), für Schnittkräfte
                # Resultierende und Moment (um den Ursprung, Nmm) der äußeren Lasten f (ohne Kontakt, Vorspannung als Last)
                "applied_load": f_last.reshape(-1, 3).sum(axis=0),
                # R11 (OP1): Kraft der Wegvorgaben auf das Modell (Summe und je Vorgabe, N) – Kräftebilanz mit Wegvorgabe
                "weg_kraft": np.asarray(sd.get("weg_kraft", np.zeros(3)), dtype=np.float64),
                "weg_kraefte": list(sd.get("weg_kraefte") or []),
                "applied_moment": np.cross(self.voxel_mesh.points.astype(np.float64), f_last.reshape(-1, 3)).sum(axis=0),
                "has_bolts": bool(bolts),
                # KR2: Teilergebnis nach Kontakt ohne Fortschritt ({schritt, anteil, text, ort}), sonst None
                "abbruch": (dict(abbruch_info[0]) if abbruch_info[0] is not None and k_s == len(schritt_daten) else None),
                # Wärmedehnung (W1, Doku 47): ΔT je Bauteil (K) und Anfangsspannung s = E·α·ΔT/(1−2ν) (MPa); leer = keine
                "temperature": {} if th is None else {int(p): {"dT": dT, "alpha": self.part_mats[p]["alpha"], "s": float(th["s"][p])}
                                                      for p, dT in th["dT"].items()},
                # TR2: Wärmedehnung aus dem Temperaturfeld je Bauteil {dT_min, dT_mittel, dT_max, alpha} (K); leer = keine
                "temperatur_feld": {} if th is None else dict(th.get("feld") or {}),
                "rigid_couplings": sd["rigid_couplings"],
            }
            if cm is not None:
                press, shear, gap, status = cm.point_results()
                xm_akt, n_akt = cm.punkte_gegenseite()          # KT3 (N85): Gegenpunkte nach der aktuellen Paarung
                out["contact"] = {
                    "slave_points": cm.xs, "master_points": xm_akt, "normals": n_akt, "area": cm.area,
                    "pressure": press, "shear": shear, "gap": gap, "status": status, "definition": cm.pdef,
                    "pressure_raw": cm.raw_pressure(),          # ungeglättet (Ausbauplan 1.6, Doku 32)
                    "slave_part": np.array([d["slave"] for d in cm.defs])[cm.pdef] if cm.n_points else np.zeros(0, np.int64),
                    "master_part": np.array([d["master"] for d in cm.defs])[cm.pdef] if cm.n_points else np.zeros(0, np.int64),
                    "has_normal": cm.normal_row >= 0, "summary": cm.summary(), "iterations": sd["cm_iter"],
                    "grosses_gleiten": bool(cm._gm),           # KS3: Teilschritte mit neu gesuchten Gegenpunkten
                    # KS7 (Doku 25 § 19.10): Teilschritte dieses Lastschritts (Kurzbild) und erkannte Kontakt-Ereignisse
                    "teilschritte": [e_ for e_ in verlauf_teil if e_["schritt"] == k_s],
                    "ereignisse": [e_ for e_ in ereignisse_teil if e_["schritt"] == k_s],
                    "converged": bool((contact_info or {}).get("converged", False)),
                    # Abweichung der ausgegebenen Kontaktkräfte von den Kräften der Verschiebungslösung (Doku 25 § 15)
                    "equilibrium": float((contact_info or {}).get("equilibrium", 0.0)),
                }
                out["nodal_contact_pressure"] = cm.nodal_field(press, n_points, cells)
                out["nodal_contact_pressure_raw"] = cm.nodal_field(out["contact"]["pressure_raw"], n_points, cells)
                if np.any(shear):
                    out["nodal_contact_shear"] = cm.nodal_field(shear, n_points, cells)
                has_gap = cm.normal_row >= 0
                if np.any(has_gap):
                    out["nodal_contact_gap"] = cm.nodal_field(np.where(has_gap, gap, 0.0), n_points, cells)
            out["schritt"] = k_s
            out["stellungen"] = stellungen.behalten(sd.get("stellungen") or [])      # KS6: nach dem Ausdünnen
            if out["stellungen"]:                    # SI1: Werkstoff je Knoten für die Dehnungen der Stellungen
                out["stellungen_werkstoff"] = {
                    "E": np.asarray(self.mat_E[node_mat] if self.multi else np.full(n_points, self.E), dtype=np.float32),
                    "nu": np.asarray(self.mat_nu[node_mat] if self.multi else np.full(n_points, self.nu), dtype=np.float32)}
            ergebnisse.append(out)
        # Lastschritte (Doku 48 § 3.3): Ergebnis = letzter Schritt (alle Schlüssel wie ohne Schritte), dazu die Schritte
        # 1…N−1 in out["schritte"] (gleiche Schlüssel) und out["schritt"] = N. Konvergiert nur, wenn alle Schritte es sind.
        out = ergebnisse[-1]
        out["schritte"] = ergebnisse[:-1]
        out["converged"] = bool(all(e_["converged"] for e_ in ergebnisse))
        if waerme_felder:                     # TR1: Temperaturfeld gilt im letzten Lastschritt (Doku 60 § 4.4)
            out.update(waerme_felder)
        self.f_resultierende = f_last.reshape(-1, 3).sum(axis=0) - _weg_soll_kraft(n_schritte).sum(axis=0)
        return out
