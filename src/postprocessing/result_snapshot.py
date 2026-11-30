"""
Speichersparende Ergebnis-Schnappschüsse für den Variantenvergleich.

Format 2 (ab v3.3.0, Standard): gespeichert wird das KNOTENFELD des Voxelnetzes statt einer fertigen Fläche
([29](../../dokumentation/29_ergebnis_export.md)):
  * Voxelbelegung je Bauteil als Bitmaske, Füllanteile, Ursprung und Kantenlänge (`_geometrie/vox_<hash>.npz`)
  * geschlossene CAD-Triangulierung je Bauteil (`_geometrie/cad_<hash>.npz`)
  * Verschiebung + Spannungstensor an allen Knoten, verlustbegrenzt kodiert (`field_codec`: Schritt REL_STEP der
    Spanne, Vorhersage aus den Nachbarknoten, bz2); weitere Felder nur, wenn sie sich NICHT aus diesen ableiten
    lassen (z. B. Dehnungstensor bei vorgespannten Schrauben) – geprüft beim Speichern
  * Kontaktgrößen an den Kontaktpunkten (Baugruppe)
Beim Laden entstehen Voxelnetz, Knotenfelder und die Ergebnisfläche wie in der Hauptansicht (build_result_surface,
an Spannungsgradienten verfeinert); Schnitte sind möglich (VariantVolume.section). Messhalterung 2,6 Mio. Voxel: ~8 MB.

Format 1 (bis v3.2, weiterhin lesbar): nur die auf die CAD-Oberfläche übertragene Ergebnisfläche:
  * Anzeigeauflösung begrenzt (Dreiecksbudget, Verfeinerung weiterhin dort, wo sich die Spannung ändert)
  * Koordinaten und Felder als 16-Bit-Ganzzahlen relativ zu Min/Max je Feld (Auflösung ~1.5e-5 der Spanne,
    weit unter dem Diskretisierungsfehler)
  * Sind Spannungs- und Dehnungstensor vollständig vorhanden, werden nur Verschiebung + beide Tensoren gespeichert;
    Vergleichs- und Hauptwerte (Von-Mises, Hauptspannungen/-dehnungen, GDH) werden beim Laden abgeleitet.
    (Beide Tensoren, weil die Spannung in vorgespannten Schrauben die Anfangsspannung enthält, die Dehnung nicht –
    die Dehnung lässt sich dort nicht aus der Spannung zurückrechnen.)
  * Dateien komprimiert auf der Platte, gleiche Geometrie (z.B. nur Last geändert) nur einmal
Typisch: einige MB pro Variante statt mehrerer hundert MB.
"""
import hashlib
import json
import os
import shutil
import time

import numpy as np
import pyvista as pv

FORMAT_VERSION = 2
REL_STEP = 2e-4                     # Quantisierungsschritt Format 2, relativ zur Spanne je Komponente (Fehler <= 1e-4)
DERIVE_TOL = 1e-3                   # Feld gilt als ableitbar, wenn die Ableitung um höchstens DERIVE_TOL der Spanne abweicht
COMPARE_SUB_BUDGET = 600_000        # Ergebnisfläche beim Laden (Format 2): Grundunterteilung / Verfeinerung
COMPARE_REFINE_BUDGET = 1_500_000   # halbes Budget der Hauptansicht – im 2×2-Vergleich nicht sichtbar, halber Speicher
_NAN_CODE = 65535          # reservierter Code für NaN
_Q_MAX = 65534.0

DISP = "Verschiebung"
STRESS_TENSOR = ["Spannung XX (MPa)", "Spannung YY (MPa)", "Spannung ZZ (MPa)",
                 "Spannung XY (MPa)", "Spannung YZ (MPa)", "Spannung XZ (MPa)"]
# Schubanteile als technische Gleitung gamma (wie im Solver), alles in %
STRAIN_TENSOR = ["Dehnung XX (%)", "Dehnung YY (%)", "Dehnung ZZ (%)",
                 "Dehnung XY (%)", "Dehnung YZ (%)", "Dehnung XZ (%)"]
# Felder, die sich aus Verschiebung + Tensoren ableiten lassen (werden nicht gespeichert)
DERIVED = {"Verschiebung (mm)", "Verschiebung X (mm)", "Verschiebung Y (mm)", "Verschiebung Z (mm)",
           "Verdrehung (°)",                       # hängt von der gewählten Achse ab – nur im Hauptfenster
           "Spannung Von-Mises (MPa)", "Spannung Worst Principal (MPa)",
           "Hauptspannung S1 (MPa)", "Hauptspannung S2 (MPa)", "Hauptspannung S3 (MPa)",
           "Vergleichsspannung GDH (MPa)",
           "Dehnung Von-Mises (%)", "Dehnung Worst Principal (%)",
           "Hauptdehnung E1 (%)", "Hauptdehnung E2 (%)", "Hauptdehnung E3 (%)"}


def _gf():
    try:
        from src.geometry import grid_frame
    except ImportError:
        from geometry import grid_frame
    return grid_frame


def meta_rahmen(meta):
    """Gitterausrichtung R (F21) einer Variante aus der Meta-Datei; fehlt sie: Einheitsmatrix (Gitter wie CAD)."""
    R = (meta or {}).get("grid_R")
    try:
        R = np.asarray(R, dtype=float)
        if R.shape == (3, 3):
            return R
    except (TypeError, ValueError):
        pass
    return np.eye(3)


def komponenten_ins_modell(pd, R):
    """Komponentenfelder (Verschiebung X/Y/Z, Spannungs- und Dehnungstensor) in `pd` (Punktdaten, in place) vom Rahmen
    ins Modellsystem drehen. Geometrie und der Vektor „Verschiebung“ (Verformung) bleiben im Rahmen; Von-Mises,
    Hauptwerte usw. sind invariant. Ohne Drehung (R = I) passiert nichts."""
    GF = _gf()
    if GF.ist_einheit(R):
        return
    if DISP in pd:
        u = GF.vek_ins_modell(np.asarray(pd[DISP], dtype=np.float64).reshape(-1, 3), R)
        for k, ax in enumerate("XYZ"):
            nm = f"Verschiebung {ax} (mm)"
            if nm in pd:
                pd[nm] = np.ascontiguousarray(u[:, k]).astype(np.float32)
    for names, conv in ((STRESS_TENSOR, GF.tensor_ins_modell), (STRAIN_TENSOR, GF.dehnung_ins_modell)):
        if all(n in pd for n in names):
            a = conv(np.stack([np.asarray(pd[n], dtype=np.float64) for n in names], axis=1), R)
            for i, n in enumerate(names):
                pd[n] = np.ascontiguousarray(a[:, i]).astype(np.float32)


# ----------------------------------------------------------------------------------------------
# Quantisierung
# ----------------------------------------------------------------------------------------------
def _quantize(v):
    """float-Array beliebiger Form -> (uint16-Codes, min, max) je letzter Achse (Spalte)."""
    v = np.asarray(v, dtype=np.float64)
    flat = v.reshape(len(v), -1)
    lo = np.nanmin(np.where(np.isfinite(flat), flat, np.nan), axis=0) if np.isfinite(flat).any() else np.zeros(flat.shape[1])
    hi = np.nanmax(np.where(np.isfinite(flat), flat, np.nan), axis=0) if np.isfinite(flat).any() else np.zeros(flat.shape[1])
    lo = np.nan_to_num(lo)
    hi = np.nan_to_num(hi)
    span = np.where(hi - lo > 0, hi - lo, 1.0)
    q = np.round((flat - lo) / span * _Q_MAX)
    q = np.where(np.isfinite(flat), np.clip(q, 0, _Q_MAX), _NAN_CODE).astype(np.uint16)
    return q.reshape(v.shape), lo, hi


def _dequantize(q, lo, hi):
    flat = q.reshape(len(q), -1)
    v = lo + flat.astype(np.float64) / _Q_MAX * (hi - lo)
    v[flat == _NAN_CODE] = np.nan
    return v.reshape(q.shape).astype(np.float32)


# ----------------------------------------------------------------------------------------------
# Ableitungen (linear-elastisch, isotrop)
# ----------------------------------------------------------------------------------------------
def _von_mises(t):
    xx, yy, zz, xy, yz, xz = (t[:, i] for i in range(6))
    return np.sqrt(0.5 * ((xx - yy) ** 2 + (yy - zz) ** 2 + (zz - xx) ** 2) + 3.0 * (xy ** 2 + yz ** 2 + xz ** 2))


def principal_values(t):
    """
    Hauptwerte absteigend sortiert (n,3); t Voigt [xx,yy,zz,xy,yz,xz] mit Tensor-Schub.
    Geschlossene Lösung für symmetrische 3×3-Matrizen (trigonometrische Form der kubischen Gleichung) statt
    np.linalg.eigvalsh: 2,8 Mio. Knoten 1,8 s -> ~0,2 s; Abweichung ~1e-12 der Spanne. Die Formel ist wichtig für
    das Laden von Varianten (Format 2) und für Schnitte, die die Hauptwerte an allen Knoten brauchen.
    """
    t = np.asarray(t, dtype=np.float64)
    out = np.full((len(t), 3), np.nan)
    ok = np.all(np.isfinite(t), axis=1)
    if not ok.any():
        return out
    a11, a22, a33, a12, a23, a13 = (t[ok, i] for i in range(6))
    q = (a11 + a22 + a33) / 3.0
    b11, b22, b33 = a11 - q, a22 - q, a33 - q
    p1 = a12 * a12 + a23 * a23 + a13 * a13
    p = np.sqrt((b11 * b11 + b22 * b22 + b33 * b33 + 2.0 * p1) / 6.0)
    ps = np.where(p > 0, p, 1.0)
    det = (b11 * (b22 * b33 - a23 * a23) - a12 * (a12 * b33 - a23 * a13) + a13 * (a12 * a23 - b22 * a13))
    r = np.clip(det / (2.0 * ps ** 3), -1.0, 1.0)
    phi = np.arccos(r) / 3.0
    e1 = q + 2.0 * p * np.cos(phi)
    e3 = q + 2.0 * p * np.cos(phi + 2.0 * np.pi / 3.0)
    e2 = 3.0 * q - e1 - e3
    out[ok] = np.stack([e1, e2, e3], axis=1)                    # e1 >= e2 >= e3 (phi in [0, pi/3])
    return out


def _worst(p):
    """Betragsmäßig größter Hauptwert (mit Vorzeichen) aus sortierten Hauptwerten (n,3)."""
    return np.where(np.abs(p[:, 0]) >= np.abs(p[:, 2]), p[:, 0], p[:, 2])


def gdh_from_principal_stresses(p, nu):
    """
    Vergleichsspannung nach der Hypothese der größten Dehnung (GDH): sigma_v = E * eps_i = s_i - nu (s_j + s_k),
    betragsmäßig größter Wert mit Vorzeichen. Aus den Spannungen berechnet, damit die Anfangsspannung
    vorgespannter Schrauben enthalten ist.
    """
    tr = p.sum(axis=1, keepdims=True)
    nu = np.asarray(nu, dtype=np.float64)
    if nu.ndim == 1:                                  # Werkstoff je Punkt (Baugruppe)
        nu = nu[:, None]
    g = p - nu * (tr - p)
    return _worst(g)


def strains_from_stresses(s, E, nu):
    """Linear-elastisch: Dehnungstensor (technische Gleitung) aus Spannungstensor, beides Voigt (n,6)."""
    nu = np.asarray(nu, dtype=np.float64)
    G = E / (2.0 * (1.0 + nu))
    if np.ndim(G) == 1:
        G = G[:, None]
    eps = np.empty_like(s)
    eps[:, 0] = (s[:, 0] - nu * (s[:, 1] + s[:, 2])) / E
    eps[:, 1] = (s[:, 1] - nu * (s[:, 0] + s[:, 2])) / E
    eps[:, 2] = (s[:, 2] - nu * (s[:, 0] + s[:, 1])) / E
    eps[:, 3:] = s[:, 3:] / G
    return eps


_NEEDS_PS = {"Spannung Worst Principal (MPa)", "Hauptspannung S1 (MPa)", "Hauptspannung S2 (MPa)",
             "Hauptspannung S3 (MPa)", "Vergleichsspannung GDH (MPa)"}
_NEEDS_PE = {"Dehnung Worst Principal (%)", "Hauptdehnung E1 (%)", "Hauptdehnung E2 (%)", "Hauptdehnung E3 (%)"}


def derive_fields(disp, stress, E, nu, strain_pct=None, only=None):
    """
    Alle Anzeigefelder aus Verschiebung (n,3), Spannungstensor (n,6) [MPa] und – falls vorhanden –
    Dehnungstensor (n,6) [%, Schub als technische Gleitung]. Ohne Dehnungstensor wird er linear-elastisch
    aus der Spannung berechnet (in vorgespannten Schrauben dann nicht exakt).
    only: nur diese Felder liefern (Hauptwerte werden dann nur berechnet, wenn eines davon sie braucht).
    """
    if only is not None:
        only = set(only)
        if not only & (_NEEDS_PS | _NEEDS_PE):
            full = _derive_all(disp, stress, E, nu, strain_pct, need_ps=False, need_pe=False)
        else:
            full = _derive_all(disp, stress, E, nu, strain_pct, need_ps=bool(only & _NEEDS_PS),
                               need_pe=bool(only & _NEEDS_PE))
        return {k: v for k, v in full.items() if k in only}
    return _derive_all(disp, stress, E, nu, strain_pct)


_DERIVE_CHUNK = 400_000          # ab dieser Knotenzahl wird die Ableitung in Blöcken auf Threads verteilt


def _derive_all(disp, stress, E, nu, strain_pct=None, need_ps=True, need_pe=True):
    """Ableitung der Anzeigefelder; alle Operationen sind elementweise je Knoten, große Felder laufen daher in
    Blöcken auf Threads (numpy gibt den GIL frei) – Ergebnis unabhängig von der Blockung."""
    n = len(stress)
    if n < 2 * _DERIVE_CHUNK:
        return _derive_chunk(disp, stress, E, nu, strain_pct, need_ps, need_pe)
    _, _, fc = _mods()
    n_blk = min(fc.THREADS, n // _DERIVE_CHUNK)
    cuts = np.linspace(0, n, n_blk + 1).astype(int)

    def cut(x, a, b):
        return x[a:b] if (x is not None and np.ndim(x) and len(x) == n) else x
    parts = fc.parallel(lambda ab: _derive_chunk(disp[ab[0]:ab[1]], stress[ab[0]:ab[1]], cut(E, *ab), cut(nu, *ab),
                                                 cut(strain_pct, *ab), need_ps, need_pe),
                        list(zip(cuts[:-1], cuts[1:])), max_threads=n_blk)
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def _derive_chunk(disp, stress, E, nu, strain_pct=None, need_ps=True, need_pe=True):
    s = np.asarray(stress, dtype=np.float64)
    eps = (np.asarray(strain_pct, dtype=np.float64) / 100.0) if strain_pct is not None else strains_from_stresses(s, E, nu)
    eps_t = eps.copy()
    eps_t[:, 3:] *= 0.5                             # Tensor-Schub für Vergleichs-/Hauptdehnung
    nan3 = np.full((len(s), 3), np.nan)
    ps = principal_values(s) if need_ps else nan3
    pe = principal_values(eps_t) if need_pe else nan3
    out = {
        "Verschiebung (mm)": np.linalg.norm(disp, axis=1),
        "Verschiebung X (mm)": np.asarray(disp, dtype=np.float64)[:, 0],
        "Verschiebung Y (mm)": np.asarray(disp, dtype=np.float64)[:, 1],
        "Verschiebung Z (mm)": np.asarray(disp, dtype=np.float64)[:, 2],
        "Spannung Von-Mises (MPa)": _von_mises(s),
        "Spannung Worst Principal (MPa)": _worst(ps),
        "Hauptspannung S1 (MPa)": ps[:, 0],
        "Hauptspannung S2 (MPa)": ps[:, 1],
        "Hauptspannung S3 (MPa)": ps[:, 2],
        "Vergleichsspannung GDH (MPa)": gdh_from_principal_stresses(ps, nu),
        # Vergleichsdehnung wie im Solver: 1/(1+nu) * sqrt(0.5*(...) + 3*eps_ij^2)
        "Dehnung Von-Mises (%)": _von_mises(eps_t) / (1.0 + np.asarray(nu, dtype=np.float64)) * 100.0,
        "Dehnung Worst Principal (%)": _worst(pe) * 100.0,
        "Hauptdehnung E1 (%)": pe[:, 0] * 100.0,
        "Hauptdehnung E2 (%)": pe[:, 1] * 100.0,
        "Hauptdehnung E3 (%)": pe[:, 2] * 100.0,
    }
    for i, name in enumerate(STRESS_TENSOR):
        out[name] = s[:, i]
    for i, name in enumerate(STRAIN_TENSOR):
        out[name] = eps[:, i] * 100.0
    return {k: v.astype(np.float32) for k, v in out.items()}


# ----------------------------------------------------------------------------------------------
# Aufbau der Vergleichsfläche
# ----------------------------------------------------------------------------------------------
def build_compare_surface(cad_surface, voxel_mesh, pitch, max_triangles=300_000, contact=None):
    """
    Ergebnisfläche wie in der Hauptansicht, aber mit kleinem Dreiecksbudget (für 2x2-Ansichten reicht das,
    mehr Dreiecke als Bildpunkte sind unsichtbar). voxel_mesh muss die Ergebnisfelder als point_data tragen.
    cad_surface: Fläche oder Liste der Bauteilnetze (Baugruppe: Felder je Bauteil, Kontaktgrößen aus `contact`).
    """
    if isinstance(cad_surface, (list, tuple)):
        try:
            from src.physics.field_mapping import build_result_surface
        except ImportError:
            from physics.field_mapping import build_result_surface
        surf, _, _ = build_result_surface(list(cad_surface), voxel_mesh, pitch,
                                          sub_budget=max(max_triangles // 2, 10_000), refine_budget=max_triangles,
                                          contact=contact)
        return surf
    try:
        from src.physics.field_mapping import VoxelFieldMapper, subdivide_long_triangles, refine_by_value
    except ImportError:
        from physics.field_mapping import VoxelFieldMapper, subdivide_long_triangles, refine_by_value
    surf = cad_surface.extract_surface(algorithm="dataset_surface").triangulate() \
        if not isinstance(cad_surface, pv.PolyData) else cad_surface.triangulate()
    mapper = VoxelFieldMapper(voxel_mesh)
    pitch = float(pitch or 1.0)
    surf = subdivide_long_triangles(surf, pitch, max_triangles=max(max_triangles // 2, 10_000))
    crit = [n for n in ("Spannung Von-Mises (MPa)", "Spannung XX (MPa)", "Spannung YY (MPa)", "Spannung ZZ (MPa)",
                        "Verschiebung (mm)") if n in voxel_mesh.point_data]
    if crit:
        spans = {n: max(float(np.nanmax(voxel_mesh.point_data[n]) - np.nanmin(voxel_mesh.point_data[n])), 1e-30)
                 for n in crit}

        def _norm_vals(pts):
            v = mapper.interpolate(pts, {n: np.asarray(voxel_mesh.point_data[n]) for n in crit})
            return np.stack([v[n] / spans[n] for n in crit], axis=1)
        surf = refine_by_value(surf, _norm_vals, min_edge=0.5 * pitch, tol=0.01, max_triangles=max_triangles)
    names = list(voxel_mesh.point_data.keys())
    vals = mapper.interpolate(surf.points, {n: np.asarray(voxel_mesh.point_data[n]) for n in names})
    for n in names:
        surf.point_data[n] = vals[n]
    from src.physics.field_mapping import verschiebung_luecken_fuellen          # MS1: keine NaN-Koordinaten in der Fläche
    verschiebung_luecken_fuellen(surf)
    return surf


# ----------------------------------------------------------------------------------------------
# Einzelner Schnappschuss
# ----------------------------------------------------------------------------------------------
def _pack_geometry(surf):
    pts = np.asarray(surf.points, dtype=np.float64)
    tri = surf.faces.reshape(-1, 4)[:, 1:]
    qp, lo, hi = _quantize(pts)
    tri = tri.astype(np.uint16 if len(pts) <= 65535 else np.uint32)
    h = hashlib.sha1()
    h.update(qp.tobytes()); h.update(lo.tobytes()); h.update(hi.tobytes()); h.update(tri.tobytes())
    return {"pts_q": qp, "pts_lo": lo, "pts_hi": hi, "tri": tri}, h.hexdigest()[:16]


def _unpack_geometry(g):
    pts = _dequantize(g["pts_q"], g["pts_lo"], g["pts_hi"])
    tri = g["tri"].astype(np.int64)
    faces = np.hstack([np.full((len(tri), 1), 3, dtype=np.int64), tri]).ravel()
    return pv.PolyData(pts, faces)


def _pack_fields(surf, E, nu):
    names = list(surf.point_data.keys())
    full_tensor = (all(n in names for n in STRESS_TENSOR + STRAIN_TENSOR) and DISP in names
                   and E and nu is not None)
    keep = [DISP] + STRESS_TENSOR + STRAIN_TENSOR if full_tensor else names
    if full_tensor:
        keep += [n for n in names if n not in keep and n not in DERIVED]   # z.B. später weitere Felder
    data, index = {}, []
    for i, n in enumerate(keep):
        q, lo, hi = _quantize(np.asarray(surf.point_data[n]))
        data[f"f{i}_q"], data[f"f{i}_lo"], data[f"f{i}_hi"] = q, lo, hi
        index.append(n)
    return data, index, bool(full_tensor)


# ----------------------------------------------------------------------------------------------
# Format 2: Knotenfeld des Voxelnetzes
# ----------------------------------------------------------------------------------------------
def _mods():
    try:
        from src.geometry import voxelizer as vx
        from src.physics import field_mapping as fm
        from src.postprocessing import field_codec as fc
    except ImportError:
        from geometry import voxelizer as vx
        from physics import field_mapping as fm
        from postprocessing import field_codec as fc
    return vx, fm, fc


def _sha(*arrays):
    h = hashlib.sha1()
    for a in arrays:
        h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()[:16]


def _voxel_structure(voxel_mesh):
    """
    Ursprung (kleinste Voxelecke), Kantenlängen und je Bauteil: Gitterindizes und Füllanteile der Voxel, Knotennummern
    und Gitterindizes der Knoten. Gleiche Herleitung wie VoxelFieldMapper.
    """
    vx, _, _ = _mods()
    conn = np.asarray(voxel_mesh.cell_connectivity)
    cells = conn.reshape(-1, 8) if conn.size == 8 * voxel_mesh.n_cells else voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    pts = np.asarray(voxel_mesh.points, dtype=np.float64)
    p0 = pts[cells[:, 0]]
    sample = cells[:: max(1, len(cells) // 10000)]
    h = np.median(pts[sample[:, 7]] - pts[sample[:, 0]], axis=0)
    origin = p0.min(axis=0)
    cijk = np.round((p0 - origin) / h).astype(np.int64)
    parts = vx.cell_parts(voxel_mesh)
    fill = (np.asarray(voxel_mesh.cell_data[vx.FILL_ARRAY], dtype=np.float32) if vx.FILL_ARRAY in voxel_mesh.cell_data
            else np.ones(len(cells), dtype=np.float32))
    out = []
    for p in range(int(parts.max(initial=0)) + 1):
        sel = parts == p
        used = np.zeros(len(pts), dtype=bool)
        used[cells[sel].ravel()] = True
        nodes = np.flatnonzero(used)
        out.append({"cell_ijk": cijk[sel], "fill": fill[sel], "nodes": nodes,
                    "node_ijk": np.round((pts[nodes] - origin) / h).astype(np.int64)})
    return origin, h, out


def _voxel_key(origin, h, parts):
    """Hash der Voxelbelegung (ohne sie zu kodieren) – gleiche Geometrie wird nur einmal gespeichert."""
    _, _, fc = _mods()
    arrs = [np.asarray(origin, dtype=np.float64), np.asarray(h, dtype=np.float64)]
    for d in parts:
        order = fc.occupancy_order(d["cell_ijk"])
        arrs += [d["cell_ijk"][order], d["fill"][order].astype(np.float16)]
    return _sha(*arrs)


def _pack_voxels(origin, h, parts):
    """Voxelbelegung je Bauteil -> Inhalt der vox-Datei. Füllanteile float16 (Vielfache von 1/64: exakt)."""
    _, _, fc = _mods()
    content = {"origin": np.asarray(origin, dtype=np.float64), "h": np.asarray(h, dtype=np.float64),
               "n_parts": np.array([len(parts)])}
    for p, d in enumerate(parts):
        lo, shape, bits = fc.encode_occupancy(d["cell_ijk"])
        order = fc.occupancy_order(d["cell_ijk"])
        content[f"p{p}_lo"], content[f"p{p}_shape"], content[f"p{p}_bits"] = lo, shape, bits
        content[f"p{p}_fill"] = fc.pack_bytes(d["fill"][order], np.float16)
    return content


def _rebuild_voxel_mesh(g):
    """vox-Datei -> (Voxelnetz wie beim Rechnen: je Bauteil Morton-Reihenfolge; Knotenbereich (von, bis) je Bauteil)."""
    vx, _, fc = _mods()
    origin, h = np.asarray(g["origin"]), np.asarray(g["h"])
    pts_l, conn_l, part_l, fill_l, ranges = [], [], [], [], []
    off = 0
    for p in range(int(np.asarray(g["n_parts"])[0])):
        ijk = fc.decode_occupancy(g[f"p{p}_lo"], g[f"p{p}_shape"], g[f"p{p}_bits"])
        fill = fc.unpack_bytes(g[f"p{p}_fill"], np.float16).astype(np.float32)
        perm = vx.morton_sort(ijk)
        pts, conn = vx._build_cells(ijk[perm], origin, h)
        pts_l.append(pts)
        conn_l.append(conn + off)
        part_l.append(np.full(len(conn), p, dtype=np.int32))
        fill_l.append(fill[perm])
        ranges.append((off, off + len(pts)))
        off += len(pts)
    grid = vx._make_grid(np.vstack(pts_l), np.vstack(conn_l), np.concatenate(part_l), np.concatenate(fill_l))
    return grid, ranges


# Zuletzt rekonstruierte Voxelnetze (je Geometriedatei): Varianten derselben Geometrie teilen sich das Netz – jede
# bekommt eine flache Kopie mit eigenen Feldern (ab v3.10.0, Roadmap A7; Messhalterung 5,5 Mio. Knoten: 4 s je Laden)
_GRID_CACHE = {}
_GRID_CACHE_MAX = 2


class _Geometrie:
    """
    Alles, was Varianten gleicher Geometrie (gleiche vox-/cad-Datei, gleiche Voxelgröße) gemeinsam haben, wird einmal
    berechnet und geteilt (Doku 44 § 5, SB): Voxelnetz, Knotenreihenfolge der Kodierung, Randschicht, Feldabbildung
    (GPU-Index-Tabellen), CAD-Bauteile und deren Grundunterteilung. Vorher baute jede Variante das alles neu
    (Messhalterung: ~2 s je Laden, ~0,5 GB Arbeitsspeicher je Variante – der Feld-Cache der Feldabbildung hielt alle
    abgeleiteten Felder fest).
    """

    def __init__(self, grid, ranges, origin, h):
        self.grid, self.ranges, self.origin, self.h = grid, ranges, origin, h
        self._layouts = self._lay = self._mapper = None
        self._cad = {}
        self._prepared = {}

    def netz(self):
        """Flache Kopie des Voxelnetzes: Punkte und Zellen geteilt, Felder je Variante eigen."""
        return self.grid.copy(deep=False)

    def layouts(self):
        if self._layouts is None:
            _, _, fc = _mods()
            pts = np.asarray(self.grid.points, dtype=np.float64)
            self._layouts = [fc.GridLayout(np.round((pts[a:b] - self.origin) / self.h).astype(np.int64))
                             for a, b in self.ranges]
        return self._layouts

    def randschicht(self):
        if self._lay is None:
            self._lay = _surface_layer_nodes(self.grid)
        return self._lay

    def mapper(self):
        if self._mapper is None:
            _, fm, _ = _mods()
            self._mapper = fm.VoxelFieldMapper(self.grid)
        return self._mapper

    def cad(self, path):
        key = (os.path.abspath(path), os.path.getmtime(path))
        if key not in self._cad:
            with np.load(path) as g:
                self._cad[key] = _unpack_cad(g)
        return key, self._cad[key]

    def prepared(self, cad_key, parts, pitch, sub_budget):
        key = (cad_key, float(pitch), sub_budget)
        if key not in self._prepared:
            _, fm, _ = _mods()
            self._prepared[key] = fm.prepare_result_surface(parts, pitch, sub_budget=sub_budget)
        return self._prepared[key]


def _cached_voxel_mesh(path):
    """Geteilte Geometrie zur vox-Datei (siehe _Geometrie); die zuletzt benutzten werden gemerkt."""
    key = (os.path.abspath(path), os.path.getmtime(path))
    hit = _GRID_CACHE.get(key)
    if hit is None:
        with np.load(path) as g:
            grid, ranges = _rebuild_voxel_mesh(g)
            origin, h = np.asarray(g["origin"]), np.asarray(g["h"])
        while len(_GRID_CACHE) >= _GRID_CACHE_MAX:
            _GRID_CACHE.pop(next(iter(_GRID_CACHE)))
        hit = _Geometrie(grid, ranges, origin, h)
        _GRID_CACHE[key] = hit
    return hit


def _surface_layer_nodes(grid):
    """Knoten der Randschicht: Zellen mit Teilfüllung oder mit einem Knoten an der Oberfläche des Voxelnetzes (weniger
    als 8 Zellen). Nur dort liegen Punkte der Ergebnisfläche (CAD-Oberfläche) – die abgeleiteten Felder werden nur hier
    gebraucht."""
    vx, _, _ = _mods()
    conn = np.asarray(grid.cell_connectivity).reshape(-1, 8)
    cnt = np.bincount(conn.ravel(), minlength=grid.n_points)
    cell = np.any(cnt[conn] < 8, axis=1)
    if vx.FILL_ARRAY in grid.cell_data:
        cell |= np.asarray(grid.cell_data[vx.FILL_ARRAY]) < 0.999
    mask = np.zeros(grid.n_points, dtype=bool)
    mask[conn[cell].ravel()] = True
    return mask


def _cad_quantized(part_meshes):
    """Je Bauteil (16-Bit-Punkte, min, max, Dreiecke) der geschlossenen CAD-Triangulierung."""
    out = []
    for m in part_meshes:
        s = (m if isinstance(m, pv.PolyData) else m.extract_surface()).triangulate()
        qp, lo, hi = _quantize(np.asarray(s.points, dtype=np.float64))
        out.append((qp, lo, hi, s.faces.reshape(-1, 4)[:, 1:]))
    return out


def _pack_cad(quantized):
    """
    Geschlossene CAD-Triangulierung je Bauteil: Koordinaten 16 Bit relativ zum Hüllquader (wie die Ergebnisfläche in
    Format 1; ~3 µm bei 200 mm), Punkte/Dreiecke über field_codec.encode_mesh komprimiert.
    """
    _, _, fc = _mods()
    content = {"n_parts": np.array([len(quantized)])}
    for p, (qp, lo, hi, tri) in enumerate(quantized):
        content[f"p{p}_lo"], content[f"p{p}_hi"] = lo, hi
        for k, v in fc.encode_mesh(qp, tri).items():
            content[f"p{p}_{k}"] = v
    return content


def _unpack_cad(g):
    _, _, fc = _mods()
    out = []
    for p in range(int(np.asarray(g["n_parts"])[0])):
        qp, tri = fc.decode_mesh({k: g[f"p{p}_{k}"] for k in ("pts", "tri", "n")})
        out.append(_unpack_geometry({"pts_q": qp, "pts_lo": g[f"p{p}_lo"], "pts_hi": g[f"p{p}_hi"], "tri": tri}))
    return out


def _node_materials(voxel_mesh, materials, E, nu):
    """E, ν je Knoten (Baugruppe mit verschiedenen Werkstoffen) oder als Zahl."""
    if not materials or len({(float(m[0]), float(m[1])) for m in materials}) <= 1:
        if materials:
            E, nu = materials[0]
        return float(E), float(nu)
    vx, _, _ = _mods()
    npart = vx.node_parts(voxel_mesh)
    mat = np.asarray(materials, dtype=np.float64)
    idx = np.minimum(npart, len(mat) - 1)
    return mat[idx, 0], mat[idx, 1]


def _close(a, b):
    """Gleich bis auf DERIVE_TOL der Spanne (gleiche NaN-Muster)."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    if a.shape != b.shape or not np.array_equal(np.isfinite(a), np.isfinite(b)):
        return False
    ok = np.isfinite(a)
    if not ok.any():
        return True
    span = max(float(np.max(b[ok]) - np.min(b[ok])), 1e-30)
    return float(np.max(np.abs(a[ok] - b[ok]))) <= DERIVE_TOL * span


_CONTACT_KEYS = ("slave_points", "master_points", "slave_part", "master_part", "pressure", "shear", "gap", "has_normal",
                 "pressure_raw", "status")      # status ab v3.8.0 (Kontaktstatus, Doku 34 § 4)


class VariantVolume:
    """
    Im Speicher gehaltenes Voxelnetz einer Variante (Format 2) für Schnitte im Vergleichsfenster: Grundfelder
    (Verschiebung, Tensoren, nicht ableitbare Felder) als Knotenwerte; abgeleitete Felder (Von-Mises, Hauptwerte, …)
    werden bei Bedarf für die gewählte Ergebnisart berechnet (Messhalterung: ~3 s je Wechsel der Ergebnisart).
    """

    def __init__(self, grid, part_meshes, cad_raw, mapper, pitch, E, nu, strain_stored, R=None):
        self.grid, self.part_meshes, self.cad_raw, self.mapper = grid, part_meshes, cad_raw, mapper
        self.pitch, self.E, self.nu, self.strain_stored = float(pitch), E, nu, strain_stored
        self.R = np.eye(3) if R is None else np.asarray(R, dtype=float)      # Gitterausrichtung der Variante (F21)

    def _model_grid(self, field):
        """Voxelnetz für den Schnitt: ist `field` eine Komponente (Verschiebung X/Y/Z, Spannung/Dehnung XX…XZ) und die
        Variante gedreht, ein flaches Netz, dessen Feld im Modellsystem steht (die Grundfelder bleiben im Rahmen)."""
        GF = _gf()
        if GF.ist_einheit(self.R):
            return self.grid
        pd = self.grid.point_data
        if field in ("Verschiebung X (mm)", "Verschiebung Y (mm)", "Verschiebung Z (mm)"):
            if DISP not in pd:
                return self.grid
            u = GF.vek_ins_modell(np.asarray(pd[DISP], dtype=np.float64).reshape(-1, 3), self.R)
            val = u[:, "XYZ".index(field.split()[1])]
        elif field in STRESS_TENSOR or field in STRAIN_TENSOR:
            names = STRESS_TENSOR if field in STRESS_TENSOR else STRAIN_TENSOR
            if names is STRAIN_TENSOR and not all(n in pd for n in names):
                self._ensure(list(names))                   # Dehnungstensor nicht gespeichert: ganz ableiten
            if not all(n in pd for n in names):
                return self.grid
            conv = GF.tensor_ins_modell if names is STRESS_TENSOR else GF.dehnung_ins_modell
            a = conv(np.stack([np.asarray(pd[n], dtype=np.float64) for n in names], axis=1), self.R)
            val = a[:, list(names).index(field)]
        else:
            return self.grid
        g2 = self.grid.copy(deep=False)
        g2.point_data[field] = np.ascontiguousarray(val).astype(np.float32)
        return g2

    def _ensure(self, names):
        pd = self.grid.point_data
        missing = [n for n in names if n not in pd]
        if not missing:
            return
        stress = np.stack([pd[n] for n in STRESS_TENSOR], axis=1)
        strain = np.stack([pd[n] for n in STRAIN_TENSOR], axis=1) if self.strain_stored else None
        d = derive_fields(np.asarray(pd[DISP]), stress, self.E, self.nu, strain_pct=strain, only=missing)
        base = set(STRESS_TENSOR) | (set(STRAIN_TENSOR) if self.strain_stored else set())
        for n in list(pd.keys()):                       # nur die zuletzt angeforderten abgeleiteten Felder behalten
            if n in d and n not in base and n not in names:
                del pd[n]
        for n in missing:
            if n in d:
                pd[n] = d[n]

    def section(self, surf, normal, origin, scale, field):
        """
        Schnitt wie in der Hauptansicht (unverformt geschnitten, dann verformt) -> (geschnittene Außenfläche,
        unverformt, mit den Feldern; Schnittfläche, schon um scale verformt, oder None).
        """
        try:
            from src.postprocessing.section_cap import build_section_cap, clip_by_undeformed
        except ImportError:
            from postprocessing.section_cap import build_section_cap, clip_by_undeformed
        self.mapper.claim_cache(self)        # Feld-Cache des geteilten Mappers gehört dieser Variante
        names = [n for n in (field, DISP) if n and n in surf.point_data]
        clipped = clip_by_undeformed(surf, surf.points, normal, origin, field_names=names)
        cap = None
        if field:
            self._ensure([field])
            if field in self.grid.point_data:
                cap = build_section_cap(self.cad_raw, normal, origin, self.pitch, mapper=self.mapper,
                                        voxel_mesh=self._model_grid(field), scale=scale, field_names=[field],
                                        part_meshes=self.part_meshes if len(self.part_meshes) > 1 else None)
        return clipped, cap


VARIANTS_DIRNAME = "varianten"
_GEOM_DIRNAME = "_geometrie"
_RESULT_FILE = "ergebnis.npz"
SETUP_FILE = "aufbau.json"


def project_store_dir(project_file):
    """Variantenordner eines Projekts: <Projektordner>/varianten"""
    return os.path.join(os.path.dirname(os.path.abspath(project_file)), VARIANTS_DIRNAME)


def _safe_name(name):
    s = "".join(c if (c.isalnum() or c in " -_.,()+") else "_" for c in str(name)).strip(" .")
    return (s or "Variante")[:60]


class ResultStore:
    """
    Variantenablage eines Projekts. Jede Variante ist ein eigener, vollständiger Ordner:
        <id>/ergebnis.npz    Format 2: kodierte Knotenfelder + Metadaten (Format 1: Felder der Fläche, 16 Bit)
        <id>/aufbau.json     Projektdaten zum Zeitpunkt des Speicherns (als Projekt ladbar)
        <id>/modell.<ext>    zugehöriges CAD-Modell
        _geometrie/vox_<hash>.npz    Format 2: Voxelbelegung, Füllanteile, Ursprung, Kantenlänge
        _geometrie/cad_<hash>.npz    Format 2: geschlossene CAD-Triangulierung je Bauteil
        _geometrie/geom_<hash>.npz   Format 1: Ergebnisfläche
    Dateien in _geometrie werden von Varianten mit gleicher Geometrie gemeinsam genutzt.
    <id> = Zeitstempel + Name. Im Arbeitsspeicher liegt nichts – geladen wird nur, was angezeigt wird.
    """

    def __init__(self, directory):
        self.dir = directory
        self.geom_dir = os.path.join(self.dir, _GEOM_DIRNAME)
        os.makedirs(self.geom_dir, exist_ok=True)

    def _vdir(self, vid):
        return os.path.join(self.dir, vid)

    @staticmethod
    def _write_meta_file(path, content, meta):
        content = dict(content)
        content["meta"] = np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8)
        tmp = path + ".tmp.npz"
        np.savez_compressed(tmp, **content)
        os.replace(tmp, path)

    # -- Schreiben -------------------------------------------------------------------------------
    def _new_variant_dir(self, name, setup, model_file):
        """Ordner <Zeitstempel>_<Name> anlegen, Modell kopieren, aufbau.json schreiben -> (id, Ordner, Modellname)."""
        stamp = time.strftime("%Y%m%d_%H%M%S")
        vid = f"{stamp}_{_safe_name(name)}"
        k = 2
        while os.path.exists(self._vdir(vid)):
            vid = f"{stamp}_{_safe_name(name)}_{k}"
            k += 1
        vdir = self._vdir(vid)
        os.makedirs(vdir)
        model_name = None
        if model_file and os.path.exists(model_file):
            model_name = "modell" + os.path.splitext(model_file)[1].lower()
            shutil.copy2(model_file, os.path.join(vdir, model_name))
        if setup is not None:
            setup = dict(setup)
            if model_name:
                setup["cad_path"] = model_name
            with open(os.path.join(vdir, SETUP_FILE), "w", encoding="utf-8") as fh:
                json.dump(setup, fh, indent=4)
        return vid, vdir, model_name

    def _write_shared(self, prefix, hsh, build):
        """
        Von Varianten gemeinsam genutzte Datei _geometrie/<prefix>_<hash>.npz. build() liefert den Inhalt und wird nur
        aufgerufen, wenn die Datei noch fehlt (Kodieren der Geometrie kostet bei Messhalterung ~4 s).
        """
        path = os.path.join(self.geom_dir, f"{prefix}_{hsh}.npz")
        if not os.path.exists(path):
            tmp = path + ".tmp.npz"
            np.savez(tmp, **build())                     # Inhalte sind schon komprimiert
            os.replace(tmp, path)
        return hsh

    def add(self, surf, name, E=None, nu=None, setup=None, model_file=None, extra_meta=None,
            voxel_mesh=None, part_meshes=None, materials=None, pitch=None, contact=None):
        """
        Format 2 (voxel_mesh angegeben): voxel_mesh mit den Ergebnisfeldern als point_data, part_meshes = CAD-Netze
        der Bauteile (wie MainWindow.cad_parts[i]["mesh"]), materials = [(E, ν), …] je Bauteil, pitch = Voxelgröße,
        contact = Kontaktergebnis des Solvers (Baugruppe). surf wird dann nicht gebraucht.
        Format 1 (nur surf): Ergebnisfläche (build_compare_surface) – für alte Aufrufer und Tests.
        setup: Projektdaten-Dict (wird als aufbau.json abgelegt, cad_path zeigt auf die mitkopierte Modelldatei);
        model_file: Pfad zum CAD-Modell der Variante.
        """
        if voxel_mesh is not None:
            return self._add_nodal(name, E, nu, setup, model_file, extra_meta, voxel_mesh, part_meshes, materials,
                                   pitch, contact)
        geom, ghash = _pack_geometry(surf)
        gpath = os.path.join(self.geom_dir, f"geom_{ghash}.npz")
        if not os.path.exists(gpath):
            np.savez_compressed(gpath, **geom)
        fields, index, derived = _pack_fields(surf, E, nu)
        vid, vdir, model_name = self._new_variant_dir(name, setup, model_file)
        meta = {"format": 1, "name": str(name), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "geometry": ghash, "fields": index, "derived": derived, "E": E, "nu": nu,
                "model": model_name, "source_model": os.path.basename(model_file) if model_file else None,
                "n_points": int(surf.n_points), "n_triangles": int(surf.n_cells)}
        meta.update(extra_meta or {})
        self._write_meta_file(os.path.join(vdir, _RESULT_FILE), fields, meta)
        return vid

    def _add_nodal(self, name, E, nu, setup, model_file, extra_meta, voxel_mesh, part_meshes, materials, pitch,
                   contact):
        """Format 2: Knotenfeld + Voxelbelegung + CAD-Triangulierung (siehe Modulbeschreibung)."""
        _, _, fc = _mods()
        t0 = time.time()
        pd = voxel_mesh.point_data
        if DISP not in pd or not all(n in pd for n in STRESS_TENSOR):
            raise ValueError("Voxelnetz ohne Verschiebung/Spannungstensor – Ergebnis zuerst anzeigen lassen.")
        if E is None or nu is None:
            E, nu = materials[0] if materials else (E, nu)
        E_n, nu_n = _node_materials(voxel_mesh, materials, E, nu)
        names = list(pd.keys())
        disp = np.asarray(pd[DISP], dtype=np.float64)
        stress = np.stack([np.asarray(pd[n], dtype=np.float64) for n in STRESS_TENSOR], axis=1)

        # Welche Felder lassen sich aus Verschiebung + Spannungstensor (ggf. + Dehnungstensor) ableiten?
        stored = [DISP] + list(STRESS_TENSOR)
        derived = derive_fields(disp, stress, E_n, nu_n)
        strain_stored = all(n in pd for n in STRAIN_TENSOR) and not all(_close(derived[n], pd[n]) for n in STRAIN_TENSOR)
        if strain_stored:                               # z. B. Vorspannung: Anfangsspannung in σ, nicht in ε
            stored += list(STRAIN_TENSOR)
            derived = derive_fields(disp, stress, E_n, nu_n,
                                    strain_pct=np.stack([np.asarray(pd[n]) for n in STRAIN_TENSOR], axis=1))
        cand = [n for n in names if n not in stored and n in derived]
        close = dict(zip(cand, fc.parallel(lambda n: _close(derived[n], pd[n]), cand)))
        stored += [n for n in names if n not in stored and not close.get(n, False)]
        columns, cols = [], []
        for n in stored:
            v = np.asarray(pd[n], dtype=np.float64).reshape(voxel_mesh.n_points, -1)
            for c in range(v.shape[1]):
                columns.append({"name": n, "comp": c if v.shape[1] > 1 else None})
                cols.append(v[:, c])
        V = np.stack(cols, axis=1)
        fin = np.isfinite(V)
        span = np.array([float(np.ptp(V[fin[:, c], c])) if fin[:, c].any() else 0.0 for c in range(V.shape[1])])
        scale = np.array([float(np.max(np.abs(V[fin[:, c], c]))) if fin[:, c].any() else 1.0
                          for c in range(V.shape[1])])
        steps = np.where(span > 0, span * REL_STEP, np.maximum(scale, 1e-30) * REL_STEP)

        origin, h, parts = _voxel_structure(voxel_mesh)
        vhash = self._write_shared("vox", _voxel_key(origin, h, parts), lambda: _pack_voxels(origin, h, parts))
        chash = None
        if part_meshes:
            cq = _cad_quantized(part_meshes)
            chash = self._write_shared("cad", _sha(*[a for t in cq for a in t]), lambda: _pack_cad(cq))
        content, enc_meta = {}, []
        for p, d in enumerate(parts):
            encs = fc.encode_block(fc.GridLayout(d["node_ijk"]), V[d["nodes"]], steps)
            pm = []
            for c, e in enumerate(encs):
                content[f"p{p}_c{c}"] = e["data"]
                if e.get("nan") is not None:
                    content[f"p{p}_c{c}_nan"] = e["nan"]
                pm.append({"dtype": e["dtype"], "lo": e["lo"], "step": e["step"], "nan": e.get("nan") is not None})
            enc_meta.append(pm)
        has_contact = contact is not None and len(contact.get("pressure", [])) > 0
        if has_contact:
            for k in _CONTACT_KEYS:
                if k in contact:
                    content[f"contact_{k}"] = np.asarray(contact[k])

        vid, vdir, model_name = self._new_variant_dir(name, setup, model_file)
        meta = {"format": 2, "name": str(name), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                "voxels": vhash, "cad": chash, "columns": columns, "encoding": enc_meta, "field_order": names,
                "strain_stored": bool(strain_stored), "E": float(E), "nu": float(nu),
                "materials": [[float(m[0]), float(m[1])] for m in materials] if materials else None,
                "pitch": float(pitch) if pitch else float(np.mean(h)), "rel_step": REL_STEP,
                "n_nodes": int(voxel_mesh.n_points), "n_cells": int(voxel_mesh.n_cells), "contact": bool(has_contact),
                "model": model_name, "source_model": os.path.basename(model_file) if model_file else None}
        meta.update(extra_meta or {})
        self._write_meta_file(os.path.join(vdir, _RESULT_FILE), content, meta)
        print(f"Variante '{name}' (Format 2) gespeichert: {len(columns)} Spalten an {voxel_mesh.n_points} Knoten, "
              f"{os.path.getsize(os.path.join(vdir, _RESULT_FILE)) / 2**20:.1f} MB in {time.time() - t0:.1f}s")
        return vid

    def _shared_files(self, meta):
        if meta.get("format", 1) >= 2:
            return [f"vox_{meta['voxels']}.npz"] + ([f"cad_{meta['cad']}.npz"] if meta.get("cad") else [])
        return [f"geom_{meta['geometry']}.npz"]

    def remove(self, vid):
        files = self._shared_files(self.meta(vid))
        shutil.rmtree(self._vdir(vid))
        used = {f for m in self.list() for f in self._shared_files(m)}
        for f in files:
            path = os.path.join(self.geom_dir, f)
            if f not in used and os.path.exists(path):
                os.remove(path)

    def set_meta(self, vid, **values):
        """Zusatzangaben in den Metadaten setzen (z. B. group/group_label: Lastfälle einer gemeinsam gespeicherten
        Variante, ab v3.16.0)."""
        path = os.path.join(self._vdir(vid), _RESULT_FILE)
        with np.load(path) as z:
            content = {k: z[k] for k in z.files if k != "meta"}
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
        meta.update(values)
        self._write_meta_file(path, content, meta)

    def rename(self, vid, new_name):
        """Name in den Metadaten und im Ordnernamen ändern. Rückgabe: neue id."""
        path = os.path.join(self._vdir(vid), _RESULT_FILE)
        with np.load(path) as z:
            content = {k: z[k] for k in z.files if k != "meta"}
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
        meta["name"] = str(new_name)
        self._write_meta_file(path, content, meta)
        new_vid = f"{vid[:15]}_{_safe_name(new_name)}"           # Zeitstempel behalten
        if new_vid != vid and not os.path.exists(self._vdir(new_vid)):
            os.rename(self._vdir(vid), self._vdir(new_vid))
            return new_vid
        return vid

    # -- Lesen -----------------------------------------------------------------------------------
    def meta(self, vid):
        with np.load(os.path.join(self._vdir(vid), _RESULT_FILE)) as z:
            m = json.loads(bytes(z["meta"]).decode("utf-8"))
        m["id"] = vid
        return m

    def setup_file(self, vid):
        """Pfad zur aufbau.json der Variante (als Projekt ladbar) oder None."""
        p = os.path.join(self._vdir(vid), SETUP_FILE)
        return p if os.path.exists(p) else None

    def list(self):
        """Metadaten aller Varianten, älteste zuerst."""
        out = []
        for d in sorted(os.listdir(self.dir)):
            if os.path.isfile(os.path.join(self.dir, d, _RESULT_FILE)):
                try:
                    out.append(self.meta(d))
                except Exception as e:      # beschädigte Variante überspringen statt den Vergleich zu blockieren
                    print(f"Hinweis: Variante {d} nicht lesbar ({e})")
        return out

    def load(self, vid, progress=None):
        """
        -> (pv.PolyData mit allen Anzeigefeldern, meta). Format 2: meta["volume"] = VariantVolume (Schnitte; nur im
        Arbeitsspeicher). progress(text): optionale Rückmeldung für lange Ladevorgänge.
        """
        with np.load(os.path.join(self._vdir(vid), _RESULT_FILE)) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            if meta.get("format", 1) >= 2:
                meta["id"] = vid
                return self._load_nodal(z, meta, progress)
            fields = {n: _dequantize(z[f"f{i}_q"], z[f"f{i}_lo"], z[f"f{i}_hi"]) for i, n in enumerate(meta["fields"])}
        meta["id"] = vid
        with np.load(os.path.join(self.geom_dir, f"geom_{meta['geometry']}.npz")) as g:
            surf = _unpack_geometry(g)
        if meta.get("derived"):
            stress = np.stack([fields[n] for n in STRESS_TENSOR], axis=1)
            strain = np.stack([fields[n] for n in STRAIN_TENSOR], axis=1)
            nu = fields["_nu"] if "_nu" in fields else float(meta["nu"])       # Baugruppe: ν je Punkt
            fields.update(derive_fields(fields[DISP], stress, float(meta["E"]), nu, strain_pct=strain))
        for n, v in fields.items():
            surf.point_data[n] = v
        komponenten_ins_modell(surf.point_data, meta_rahmen(meta))
        return surf, meta

    def _load_nodal(self, z, meta, progress=None):
        """Format 2: Voxelnetz + Knotenfelder rekonstruieren, Ergebnisfläche wie in der Hauptansicht aufbauen."""
        _, fm, fc = _mods()
        say = progress or (lambda t: None)
        t0 = time.time()
        say("Voxelnetz rekonstruieren")
        geo = _cached_voxel_mesh(os.path.join(self.geom_dir, f"vox_{meta['voxels']}.npz"))
        grid, ranges = geo.netz(), geo.ranges
        say("Knotenfelder dekodieren")
        cols = meta["columns"]
        V = np.empty((grid.n_points, len(cols)), dtype=np.float64)
        layouts = geo.layouts()
        for p, (a, b) in enumerate(ranges):
            encs = []
            for c, em in enumerate(meta["encoding"][p]):
                encs.append({"data": z[f"p{p}_c{c}"], "dtype": em["dtype"], "lo": em["lo"], "step": em["step"],
                             "nan": z[f"p{p}_c{c}_nan"] if em["nan"] else None})
            V[a:b] = fc.decode_block(layouts[p], encs)
        base = {}
        for c, col in enumerate(cols):
            base.setdefault(col["name"], []).append(V[:, c])
        base = dict(zip(base, fc.parallel(lambda v: (np.stack(v, axis=1) if len(v) > 1 else v[0]).astype(np.float32),
                                          list(base.values()))))
        del V
        E_n, nu_n = _node_materials(grid, meta.get("materials"), meta["E"], meta["nu"])
        strain = np.stack([base[n] for n in STRAIN_TENSOR], axis=1) if meta.get("strain_stored") else None
        say("abgeleitete Felder berechnen")
        # nur in der Randschicht (die Ergebnisfläche liest nur dort; das Netz behält danach ohnehin nur die Grundfelder)
        lay = geo.randschicht()
        sel = np.where(lay)[0]
        pick = lambda a: (a[sel] if np.ndim(a) and len(a) == grid.n_points else a)        # noqa: E731
        d_sub = derive_fields(base[DISP][sel], np.stack([base[n] for n in STRESS_TENSOR], axis=1)[sel], pick(E_n),
                              pick(nu_n), strain_pct=(strain[sel] if strain is not None else None))
        derived = {}
        for n_, v_ in d_sub.items():
            full = np.full((grid.n_points,) + v_.shape[1:], np.nan, dtype=v_.dtype)
            full[sel] = v_
            derived[n_] = full
        for n in meta["field_order"]:
            if n in base:
                grid.point_data[n] = base[n]
            elif n in derived:
                grid.point_data[n] = derived[n]
        contact = None
        if meta.get("contact"):
            contact = {k: z[f"contact_{k}"] for k in _CONTACT_KEYS if f"contact_{k}" in z.files}
        parts, prepared = [], None
        if meta.get("cad"):
            cad_key, parts = geo.cad(os.path.join(self.geom_dir, f"cad_{meta['cad']}.npz"))
            prepared = geo.prepared(cad_key, parts, meta["pitch"], COMPARE_SUB_BUDGET)
        say("Ergebnisfläche aufbauen")
        surf, cad_raw, mapper = fm.build_result_surface(parts, grid, meta["pitch"], sub_budget=COMPARE_SUB_BUDGET,
                                                        refine_budget=COMPARE_REFINE_BUDGET, contact=contact,
                                                        mapper=geo.mapper(), prepared=prepared)
        mapper.release_cache()         # gemerkte Felder dieser Variante nicht festhalten (Mapper wird geteilt)
        # Voxelnetz nur mit den Grundfeldern behalten (Schnitte leiten die gewählte Ergebnisart bei Bedarf ab)
        for n in list(grid.point_data.keys()):
            if n not in base:
                del grid.point_data[n]
        R = meta_rahmen(meta)
        komponenten_ins_modell(surf.point_data, R)          # Komponenten im Modellsystem, Geometrie bleibt im Rahmen
        meta["volume"] = VariantVolume(grid, parts, cad_raw, mapper, meta["pitch"], E_n, nu_n,
                                       bool(meta.get("strain_stored")), R)
        meta["n_points"], meta["n_triangles"] = int(surf.n_points), int(surf.n_cells)
        print(f"Variante '{meta['name']}' geladen (Format 2): {grid.n_points} Knoten, {surf.n_cells} Dreiecke "
              f"in {time.time() - t0:.1f}s")
        return surf, meta

    def disk_usage(self):
        """Belegter Platz aller Varianten inkl. Modellkopien (Bytes)."""
        total = 0
        for root, _, files in os.walk(self.dir):
            total += sum(os.path.getsize(os.path.join(root, f)) for f in files)
        return total


class MehrOrdnerSpeicher:
    """ST1: Varianten aus mehreren Ordnern gleichzeitig (Vergleichsfenster). Bietet dieselbe Schnittstelle wie ein
    ResultStore (list, meta, load, rename, remove, setup_file, set_meta, disk_usage, dir) über eine Liste von Ordnern.
    Jede Variante gehört zu genau einem Ordner (Metadatum "ordner" = Ordnername). Gleiche Kennungen in zwei Ordnern
    (z. B. Kopien) bekommen intern „<Ordnername>/<id>“, damit sie sich nicht überdecken; geschrieben wird immer im
    Ordner, aus dem die Variante stammt."""

    def __init__(self, ordner):
        self.speicher = []
        self._wo = {}                                   # Kennung → (Speicher, echte id)
        for d in ([ordner] if isinstance(ordner, (str, os.PathLike)) else list(ordner)):
            self.hinzu(d)

    @property
    def dir(self):                                      # erster Ordner: Ablage für Bilder, Vorgabe für Dialoge
        return self.speicher[0].dir

    @property
    def ordner(self):
        return [s.dir for s in self.speicher]

    def hinzu(self, d):
        """Ordner aufnehmen (False, wenn schon dabei)."""
        d = os.path.abspath(d)
        if any(os.path.normcase(os.path.abspath(s.dir)) == os.path.normcase(d) for s in self.speicher):
            return False
        self.speicher.append(ResultStore(d))
        return True

    def entfernen(self, d):
        """Ordner aus der Liste nehmen (der letzte bleibt immer)."""
        if len(self.speicher) <= 1:
            return False
        d = os.path.normcase(os.path.abspath(d))
        self.speicher = [s for s in self.speicher if os.path.normcase(os.path.abspath(s.dir)) != d]
        return True

    @staticmethod
    def _name(speicher):
        return os.path.basename(os.path.normpath(speicher.dir)) or speicher.dir

    def _auf(self, vid):
        if vid not in self._wo:
            self.list()
        if vid not in self._wo:
            raise KeyError(vid)
        return self._wo[vid]

    def list(self):
        """Metadaten aller Varianten aller Ordner (je Ordner älteste zuerst, Ordner in Listenreihenfolge)."""
        out, self._wo = [], {}
        mehrere = len(self.speicher) > 1
        for sp in self.speicher:
            name = self._name(sp)
            for m in sp.list():
                echt = m["id"]
                vid = echt if echt not in self._wo else f"{name}/{echt}"
                self._wo[vid] = (sp, echt)
                m = dict(m)
                m["id"] = vid
                m["ordner"] = name
                m["ordner_pfad"] = sp.dir
                if mehrere and m.get("group"):
                    m["group"] = f"{name}: {m['group']}"       # gleiche Gruppennamen in zwei Ordnern nicht vermischen
                out.append(m)
        return out

    def meta(self, vid):
        sp, echt = self._auf(vid)
        m = sp.meta(echt)
        m["id"] = vid
        m["ordner"] = self._name(sp)
        m["ordner_pfad"] = sp.dir
        return m

    def setup_file(self, vid):
        sp, echt = self._auf(vid)
        return sp.setup_file(echt)

    def load(self, vid, progress=None):
        sp, echt = self._auf(vid)
        return sp.load(echt, progress=progress)

    def set_meta(self, vid, **values):
        sp, echt = self._auf(vid)
        return sp.set_meta(echt, **values)

    def remove(self, vid):
        sp, echt = self._auf(vid)
        sp.remove(echt)
        self._wo.pop(vid, None)

    def rename(self, vid, new_name):
        sp, echt = self._auf(vid)
        neu = sp.rename(echt, new_name)
        name = self._name(sp)
        self.list()
        return next((k for k, (s_, e_) in self._wo.items() if s_ is sp and e_ == neu), neu)

    def disk_usage(self):
        return sum(s.disk_usage() for s in self.speicher)
