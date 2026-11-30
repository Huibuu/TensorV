"""
Exakte Übertragung von Knotenfeldern des Voxelnetzes auf beliebige Punkte (z.B. die CAD-Oberfläche).

Ausgewertet werden die trilinearen FE-Ansatzfunktionen des Voxels, der den Punkt enthält – das ist
genau das Feld, das der Solver berechnet hat (keine Glättung, keine Abstandsgewichtung/IDW).
Punkte knapp außerhalb aller Voxel (am Rand liegt die CAD-Fläche teils zwischen den Voxeln) werden
am nächstgelegenen Punkt des Voxelgebiets ausgewertet.

Damit verschwinden die künstlichen Treppenstufen-Kerben aus der Darstellung: gezeigt wird die
Spannung auf der echten, glatten Bauteiloberfläche statt an den Ecken der Voxeltreppe.
"""
import numpy as np


def _keys(ijk):
    ijk = np.asarray(ijk, dtype=np.int64) + (1 << 20)
    return (ijk[..., 0] << 42) | (ijk[..., 1] << 21) | ijk[..., 2]


class VoxelFieldMapper:
    """
    Baugruppen (Zell-Array 'part_id'): jedes Bauteil hat eigene Voxel/Knoten im gemeinsamen Gitter. Die Suche
    läuft in einem je Bauteil verschobenen Indexraum (siehe voxelizer.virtual_ijk). Mit `part` (Zahl oder Array je
    Punkt) wird im angegebenen Bauteil gesucht; ohne Angabe im Bauteil, dessen Voxel den Punkt enthält –
    bei Überlagerung (Kontaktzone) im Voxel mit dem größeren Füllanteil.
    """
    def __init__(self, voxel_mesh):
        try:
            from src.geometry.voxelizer import cell_parts, part_stride, FILL_ARRAY
        except ImportError:
            from geometry.voxelizer import cell_parts, part_stride, FILL_ARRAY
        conn = np.asarray(voxel_mesh.cell_connectivity)
        cells = (conn.reshape(-1, 8) if conn.size == 8 * voxel_mesh.n_cells
                 else voxel_mesh.cells.reshape(-1, 9)[:, 1:])     # VTK_VOXEL: Ecke = x + 2y + 4z
        pts = voxel_mesh.points.astype(np.float64)
        p0 = pts[cells[:, 0]]
        sample = cells[:: max(1, len(cells) // 10000)]          # Kantenlängen: Stichprobe genügt (alle gleich)
        self.h = np.median(pts[sample[:, 7]] - pts[sample[:, 0]], axis=0)
        self.origin = p0.min(axis=0)                            # = kleinste Ecke aller Voxel
        ijk = np.round((p0 - self.origin) / self.h).astype(np.int64)
        parts = cell_parts(voxel_mesh)
        self.n_parts = int(parts.max(initial=0)) + 1
        self.D = part_stride(ijk)
        fill = (np.asarray(voxel_mesh.cell_data[FILL_ARRAY], dtype=np.float64) if FILL_ARRAY in voxel_mesh.cell_data
                else np.ones(len(cells)))
        # GPU-Weg: dichte Index-Tabelle je Bauteil (Messhalterung 2,6 Mio. Voxel: Aufbau 1,2 s -> ~0,3 s, Suche + Interpolation
        # von 12 Verfeinerungsrunden 3,3 s -> ~0,4 s). Zellnummern bleiben die des Netzes (cell_ids = Identität).
        self._gpu = None
        try:
            from src.physics.field_mapping_gpu import GpuLocator
            if GpuLocator.table_size(ijk, parts, self.n_parts) <= GpuLocator.MAX_GRID:
                self._gpu = GpuLocator(cells, ijk, parts, self.n_parts, self.origin, self.h)
        except Exception as e:  # noqa: BLE001 – ohne GPU/Warp: CPU-Weg
            print(f"Hinweis: Ergebnis-Interpolation auf der CPU ({e})")
            self._gpu = None
        if self._gpu is not None:
            self.cells = cells
            self.fill = fill
            self.cell_ids = np.arange(len(cells))
            return
        if self.n_parts > 1:
            ijk = ijk.copy()
            ijk[:, 0] += parts * self.D
        keys = _keys(ijk)
        order = np.argsort(keys)
        self.keys = keys[order]
        self.cells = cells[order]
        self.fill = fill[order]
        self.cell_ids = order                                   # sortierte Position -> Zellnummer im Netz

    def release_cache(self):
        """Auf der GPU gemerkte Knotenfelder samt Host-Verweisen freigeben (die Index-Tabellen bleiben)."""
        if self._gpu is not None:
            self._gpu.release_cache()

    def claim_cache(self, owner):
        """Mapper wird von mehreren Varianten gleicher Geometrie geteilt: der Feld-Cache gehört immer nur der zuletzt
        abfragenden (`owner`), die Felder der anderen werden freigegeben."""
        if getattr(self, "_cache_owner", None) != id(owner):
            self.release_cache()
            self._cache_owner = id(owner)

    def locate(self, query, part=None):
        """
        Zelle und lokale Koordinaten (0..1) je Punkt; Punkte außerhalb → nächster Punkt im Voxelgebiet.
        part: None, Bauteil-Index oder Array (je Punkt) – siehe Klassenbeschreibung.
        """
        q = np.asarray(query, dtype=np.float64)
        if self.n_parts == 1:
            return self._locate(q, 0)
        if part is not None:
            return self._locate(q, np.broadcast_to(np.asarray(part, dtype=np.int64), (len(q),)))
        best = None
        for p in range(self.n_parts):
            cell, loc, d = self._locate(q, p)
            if best is None:
                best = [cell, loc, d]
                continue
            fill_new = np.where(cell >= 0, self.fill[np.maximum(cell, 0)], -1.0)
            fill_old = np.where(best[0] >= 0, self.fill[np.maximum(best[0], 0)], -1.0)
            better = (cell >= 0) & ((d < best[2] - 1e-9) | ((np.abs(d - best[2]) <= 1e-9) & (fill_new > fill_old)))
            best[0][better], best[1][better], best[2][better] = cell[better], loc[better], d[better]
        return tuple(best)

    def _locate(self, q, part):
        if self._gpu is None:
            return self._locate_cpu(q, part)
        part = np.broadcast_to(np.asarray(part, dtype=np.int64), (len(q),))
        if self.n_parts == 1 or np.all(part == part[0]):
            return self._gpu.locate(q, int(part[0]) if len(part) else 0)
        cell = np.full(len(q), -1, dtype=np.int64)
        loc = np.zeros((len(q), 3))
        dist = np.full(len(q), np.inf)
        for p in np.unique(part):
            sel = np.where(part == p)[0]
            cell[sel], loc[sel], dist[sel] = self._gpu.locate(q[sel], int(p))
        return cell, loc, dist

    def _locate_cpu(self, q, part):
        f = (q - self.origin) / self.h
        if self.n_parts > 1:
            f = f.copy()
            f[:, 0] += np.asarray(part, dtype=np.float64) * self.D
        base = np.floor(f).astype(np.int64)
        best_cell = np.full(len(q), -1, dtype=np.int64)
        best_loc = np.zeros((len(q), 3))
        best_d = np.full(len(q), np.inf)
        # 1) Zelle, in der der Punkt liegt (Normalfall) – nur für den Rest die 26 Nachbarn durchsuchen
        k = _keys(base)
        pos = np.clip(np.searchsorted(self.keys, k), 0, len(self.keys) - 1)
        inside = self.keys[pos] == k
        best_cell[inside] = pos[inside]
        best_loc[inside] = np.clip(f[inside] - base[inside], 0.0, 1.0)
        best_d[inside] = 0.0
        rest = np.where(~inside)[0]
        if len(rest):
            fr, br = f[rest], base[rest]
            bd = np.full(len(rest), np.inf)
            for dz in (0, -1, 1):
                for dy in (0, -1, 1):
                    for dx in (0, -1, 1):
                        if dx == 0 and dy == 0 and dz == 0:
                            continue
                        cand = br + np.array([dx, dy, dz])
                        kk = _keys(cand)
                        pp = np.clip(np.searchsorted(self.keys, kk), 0, len(self.keys) - 1)
                        exists = self.keys[pp] == kk
                        loc = np.clip(fr - cand, 0.0, 1.0)
                        d = np.linalg.norm((fr - cand - loc) * self.h, axis=1)
                        better = exists & (d < bd - 1e-12)
                        bd[better] = d[better]
                        best_cell[rest[better]] = pp[better]
                        best_loc[rest[better]] = loc[better]
            best_d[rest] = bd
        return best_cell, best_loc, best_d

    def interpolate(self, query, fields, part=None):
        """fields: dict name → (n_points,) oder (n_points, k) Knotenwerte. Rückgabe dict name → Werte an query.
        part: Bauteil je Punkt (Baugruppen), siehe locate()."""
        cell, loc, dist = self.locate(query, part)
        found = cell >= 0
        if self._gpu is not None:
            arrs = {name: np.asarray(vals) for name, vals in fields.items()}
            res = self._gpu.interpolate(cell, loc, [v.reshape(len(v), -1) for v in arrs.values()])
            out = {}
            for (name, v), r in zip(arrs.items(), res):
                r = r.reshape((len(cell),) + v.shape[1:])
                r[~found] = np.nan
                out[name] = r
            out["_distance"] = dist
            return out
        x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
        # Gewichte der 8 VTK_VOXEL-Ecken (Bit 0 = x, Bit 1 = y, Bit 2 = z)
        w = np.empty((len(loc), 8))
        for c in range(8):
            wx = x if c & 1 else 1 - x
            wy = y if c & 2 else 1 - y
            wz = z if c & 4 else 1 - z
            w[:, c] = wx * wy * wz
        nodes = self.cells[np.where(found, cell, 0)]            # (N, 8)
        out = {}
        for name, vals in fields.items():
            v = np.asarray(vals)
            res = np.einsum('nc,nc...->n...', w, v[nodes])
            res[~found] = np.nan
            out[name] = res
        out["_distance"] = dist
        return out


def subdivide_long_triangles(surf, max_edge, max_triangles=1_000_000):
    """Unterteilung mit Dreiecksbudget: Kantenlänge vorab so wählen, dass EIN Durchlauf reicht."""
    surf = surf.triangulate()
    P = np.asarray(surf.points, dtype=np.float64)[surf.faces.reshape(-1, 4)[:, 1:]]
    L = np.stack([np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 1], axis=1),
                  np.linalg.norm(P[:, 0] - P[:, 2], axis=1)], axis=1).max(axis=1)
    A = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    H = 2.0 * A / np.maximum(L, 1e-30)                                # Höhe auf der längsten Kante

    def estimate(e):
        # Längste-Kante-Bisektion: ~2 * (L/e) * (H/e) Teildreiecke. Faktor 2.9 (an realen CAD-Triangulierungen
        # gemessen, spitze Fächerdreiecke werden mehrfach halbiert) NUR für tatsächlich geteilte Dreiecke –
        # ungeteilte bleiben 1 Dreieck.
        split = L > e
        n_split = 2.9 * 2.0 * np.maximum(1.0, L[split] / e) * np.maximum(1.0, H[split] / e)
        return float((~split).sum() + n_split.sum())

    e = max_edge
    # FIX: Hat das CAD-Netz schon (fast) so viele Dreiecke wie das Budget (z.B. 361 000 bei der Messhalterung-Halterung),
    # ist keine Unterteilung nötig. Vorher: Endlosschleife beim Suchen der Kantenlänge (Schätzung fiel nie unter
    # das Budget) -> Anzeige hing unbegrenzt.
    if len(L) >= 0.8 * max_triangles:
        return surf
    if estimate(e) > max_triangles:
        lo, hi = e, e * 2.0
        for _ in range(60):
            if estimate(hi) <= max_triangles:
                break
            hi *= 2.0
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if estimate(mid) > max_triangles else (lo, mid)
        e = hi
    return _subdivide_long_triangles(surf, e, 10 ** 12)


def unterteilte_dreiecke(surf, max_edge, max_triangles=1_000_000):
    """WR1: dieselbe Längste-Kante-Bisektion wie subdivide_long_triangles (gleiche Kantenlänge, gleiche Dreiecke in
    gleicher Reihenfolge), aber nur die Eckpunkte je Dreieck (T, 3, 3) – ohne Punktliste, ohne Zusammenführen doppelter
    Kantenmittelpunkte und ohne PolyData. Für Rechnungen, die nur Schwerpunkt, Normale und Fläche brauchen
    (WarpSolver._surface_triangles: Lagerfedern, Wärme-Randbedingungen). Kantenmittelpunkte sind bitgleich zu denen
    der Punktliste (0,5·(a + b) aus denselben Eckpunkten). Gemessen (Doku 33 „## WR1“ Nr. 3): Konvektionsflächen des
    Kragbalkens (1,07 Mio. Voxel, Budget 400 000 Dreiecke) 0,9 → 0,38 s."""
    surf = surf.triangulate()
    pts = np.asarray(surf.points, dtype=np.float64)
    tri0 = surf.faces.reshape(-1, 4)[:, 1:]
    P = pts[tri0]
    L = np.stack([np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 1], axis=1),
                  np.linalg.norm(P[:, 0] - P[:, 2], axis=1)], axis=1).max(axis=1)
    if len(L) >= 0.8 * max_triangles:
        return P
    A = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    H = 2.0 * A / np.maximum(L, 1e-30)

    def estimate(e):
        split = L > e
        n_split = 2.9 * 2.0 * np.maximum(1.0, L[split] / e) * np.maximum(1.0, H[split] / e)
        return float((~split).sum() + n_split.sum())

    e = max_edge
    if estimate(e) > max_triangles:
        lo, hi = e, e * 2.0
        for _ in range(60):
            if estimate(hi) <= max_triangles:
                break
            hi *= 2.0
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if estimate(mid) > max_triangles else (lo, mid)
        e = hi
    e = max(e, np.sqrt(4.5 * float(surf.area) / 10 ** 12))     # wie _subdivide_long_triangles(…, 10**12)
    done = []
    for _ in range(64):
        ed = np.stack([np.linalg.norm(P[:, 1] - P[:, 0], axis=1), np.linalg.norm(P[:, 2] - P[:, 1], axis=1),
                       np.linalg.norm(P[:, 0] - P[:, 2], axis=1)], axis=1)
        k = ed.argmax(axis=1)
        long_ = ed[np.arange(len(P)), k] > e
        done.append(P[~long_])
        P = P[long_]
        k = k[long_]
        if len(P) == 0:
            break
        r = np.arange(len(P))
        a, b, c = P[r, k], P[r, (k + 1) % 3], P[r, (k + 2) % 3]
        m = 0.5 * (a + b)
        P = np.concatenate([np.stack([a, m, c], axis=1), np.stack([m, b, c], axis=1)])
    return np.concatenate(done + ([P] if len(P) else []))


def _subdivide_long_triangles(surf, max_edge, max_triangles):
    """
    Halbiert Dreiecke solange an ihrer längsten Kante, bis keine Kante mehr > max_edge ist
    (vektorisiert; ersetzt VTKs subdivide_adaptive, das bei Millionen Dreiecken minutenlang rechnet).
    Die Dreieckszahl wächst mit der Fläche – auch lange, spitze CAD-Dreiecke (Fächer vom Lochrand
    zu den Ecken) werden dort fein, wo sie liegen. Bei Überschreitung von max_triangles wird max_edge
    vergrößert.
    """
    import pyvista as pv
    surf = surf.triangulate()
    pts = [np.asarray(surf.points, dtype=np.float64)]
    tri = surf.faces.reshape(-1, 4)[:, 1:].astype(np.int64)
    area = float(surf.area)
    max_edge = max(max_edge, np.sqrt(4.5 * area / max_triangles))    # Bisektion erzeugt ~4.4 * Fläche / Kante² Dreiecke
    n_pts = len(pts[0])
    allp = pts[0]
    done = []
    for _ in range(64):
        P = allp[tri]
        e = np.stack([np.linalg.norm(P[:, 1] - P[:, 0], axis=1),     # Kante 0: v0-v1
                      np.linalg.norm(P[:, 2] - P[:, 1], axis=1),     # Kante 1: v1-v2
                      np.linalg.norm(P[:, 0] - P[:, 2], axis=1)], axis=1)
        k = e.argmax(axis=1)
        long_ = e[np.arange(len(tri)), k] > max_edge
        done.append(tri[~long_])
        tri = tri[long_]; k = k[long_]
        if len(tri) == 0:
            break
        # Eckpunkte so rotieren, dass die längste Kante a-b ist, c gegenüber
        a = tri[np.arange(len(tri)), k]
        b = tri[np.arange(len(tri)), (k + 1) % 3]
        c = tri[np.arange(len(tri)), (k + 2) % 3]
        mid = 0.5 * (allp[a] + allp[b])
        m_idx = n_pts + np.arange(len(tri))
        n_pts += len(tri)
        allp = np.vstack([allp, mid])
        tri = np.vstack([np.stack([a, m_idx, c], axis=1), np.stack([m_idx, b, c], axis=1)])
    tri = np.vstack(done + ([tri] if len(tri) else []))
    # Doppelte Kantenmittelpunkte (Nachbardreiecke halbieren dieselbe Kante) zusammenführen.
    # Eigene Variante über gerundete Koordinaten – VTKs clean() brauchte dafür ~50 s.
    tol = 1e-7 * max(float(np.ptp(allp, axis=0).max()), 1e-12)
    q = np.round((allp - allp.min(axis=0)) / tol).astype(np.int64)
    q = np.ascontiguousarray(q)
    _, first, inv = np.unique(q.view(np.dtype((np.void, q.dtype.itemsize * 3))).ravel(),
                              return_index=True, return_inverse=True)
    inv = np.asarray(inv).ravel()
    pts_u = allp[first]
    tri = inv[tri]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    faces = np.hstack([np.full((len(tri), 1), 3, dtype=np.int64), tri]).ravel()
    return pv.PolyData(pts_u, faces)


_REFINE_GPU_MIN = 20_000          # darunter lohnt der GPU-Weg nicht (Kernelstart, Kopien)


def refine_by_value(surf, value_fn, min_edge, tol, max_triangles=3_000_000, max_iter=12, use_gpu=None):
    """
    Wertabhängige Verfeinerung: halbiert die längste Kante eines Dreiecks, solange sich das Feld
    entlang dieser Kante um mehr als `tol` ändert und die Kante länger als `min_edge` ist.
    Dadurch wird die Anzeigefläche genau dort fein, wo sich die Spannung stark ändert (Kerben),
    und lange, spitze CAD-Dreiecke erzeugen keine sichtbaren "Strahlen" mehr in der Farbinterpolation.

    value_fn(points) -> (N, k) Feldwerte (bereits normiert, z.B. auf die Wertespanne).

    use_gpu: None = Kantenprüfung und Aufteilen je Runde auf der GPU (field_mapping_gpu.RefineGpu), sobald genug
    Dreiecke da sind und Warp/CUDA verfügbar ist; False = reiner numpy-Weg (Vergleich im Test). Beide Wege liefern
    dieselben Punkte und Dreiecke (Messhalterung: bitgleich geprüft, Doku 33).

    Budget: Reicht max_triangles nicht mehr für alle Teilungen einer Runde, werden nur die Kanten mit der größten
    Wertänderung geteilt (bis das Budget erschöpft ist), danach endet die Verfeinerung. Bis v3.2 brach sie dann
    sofort ab – hatte schon das CAD-Netz fast so viele Dreiecke wie das Budget (Messhalterung: 361 000 bei 300 000 in der
    Variantenablage), wurde gar nicht verfeinert ([29](../../dokumentation/29_ergebnis_export.md)).
    """
    import pyvista as pv
    surf_pts = np.asarray(surf.points, dtype=np.float64)
    tri = surf.faces.reshape(-1, 4)[:, 1:].astype(np.int64)
    # Doppelte Eingabepunkte zusammenführen (gleiche Toleranz wie bisher am Ende) – danach entstehen keine neuen
    # Duplikate mehr: jeder Kantenmittelpunkt wird über den Kantenschlüssel genau einmal angelegt (v3.5.0, vorher
    # je angrenzendem Dreieck einmal, Wertabfrage doppelt, am Ende teure Duplikatsuche über alle Koordinaten).
    tol_p = 1e-7 * max(float(np.ptp(surf_pts, axis=0).max()), 1e-12) if len(surf_pts) else 1.0
    q = np.ascontiguousarray(np.round((surf_pts - surf_pts.min(axis=0)) / tol_p).astype(np.int64))
    _, first, inv = np.unique(q.view(np.dtype((np.void, q.dtype.itemsize * 3))).ravel(),
                              return_index=True, return_inverse=True)
    inv = np.asarray(inv).ravel()
    tri = inv[tri]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    n_pts = len(first)
    cap = max(2 * n_pts, 1024)                              # Punktspeicher mit Reserve (wächst durch Verdoppeln)
    allp = np.empty((cap, 3))
    allp[:n_pts] = surf_pts[first]
    v0 = np.atleast_2d(np.asarray(value_fn(allp[:n_pts]), dtype=np.float64))
    if v0.shape[0] != n_pts:
        v0 = v0.T
    vals = np.empty((cap, v0.shape[1]))
    vals[:n_pts] = v0
    edge_keys = np.zeros(0, dtype=np.int64)                 # sortierte Kantenschlüssel min·N + max ...
    edge_mid = np.zeros(0, dtype=np.int64)                  # ... und ihr Mittelpunkt
    big = np.int64(n_pts + int(max_triangles) + 8)           # > jede Punktnummer (je Teilung höchstens 1 neuer Punkt)
    n_done = 0
    done = []
    min_edge2 = float(min_edge) ** 2
    gpu = None
    if use_gpu is not False and len(tri) >= _REFINE_GPU_MIN:
        try:
            try:
                from src.physics.field_mapping_gpu import RefineGpu
            except ImportError:
                from physics.field_mapping_gpu import RefineGpu
            gpu = RefineGpu(allp[:n_pts], vals[:n_pts])
        except Exception as e:  # noqa: BLE001 – ohne GPU/Warp: numpy-Weg
            print(f"Hinweis: Verfeinerung auf der CPU ({e})")
            gpu = None
    for _ in range(max_iter):
        if gpu is not None:
            n_split = gpu.evaluate(tri, min_edge2, tol)
            if n_split == 0:
                break
            room = max_triangles - n_done - len(tri)                   # jede Teilung: +1 Dreieck
            last = n_split > room
            if last:
                if room <= 0:
                    break
                dv_h, flag_h = gpu.host_dv_flag()
                cand = np.flatnonzero(flag_h)
                keep = cand[np.argsort(-dv_h[cand], kind="stable")[:room]]     # größte Wertänderung zuerst
                flag_h = np.zeros(len(tri), dtype=np.int32)
                flag_h[keep] = 1
                gpu.set_flag(flag_h)
                n_split = len(keep)
            n_done += len(tri) - n_split
            a, b, c, key = gpu.compact(n_split, big)
            tri = None
        else:
            p0, p1, p2 = allp[tri[:, 0]], allp[tri[:, 1]], allp[tri[:, 2]]
            e = np.empty((len(tri), 3))                                    # quadrierte Kantenlängen (ohne Wurzel)
            d = p1 - p0
            e[:, 0] = np.einsum("ij,ij->i", d, d)
            d = p2 - p1
            e[:, 1] = np.einsum("ij,ij->i", d, d)
            d = p0 - p2
            e[:, 2] = np.einsum("ij,ij->i", d, d)
            k = e.argmax(axis=1)
            r = np.arange(len(tri))
            a = tri[r, k]
            b = tri[r, (k + 1) % 3]
            long_ = e[r, k] > min_edge2
            dv = np.zeros(len(tri))
            li = np.flatnonzero(long_)                                     # Wertänderung nur an langen Kanten
            if len(li):
                dv[li] = np.nanmax(np.abs(vals[a[li]] - vals[b[li]]), axis=1, initial=0.0)
            split = long_ & (dv > tol)
            if not split.any():
                break
            room = max_triangles - n_done - len(tri)                       # jede Teilung: +1 Dreieck
            last = split.sum() > room
            if last:
                if room <= 0:
                    break
                cand = np.flatnonzero(split)
                keep = cand[np.argsort(-dv[cand], kind="stable")[:room]]     # größte Wertänderung zuerst
                split = np.zeros_like(split)
                split[keep] = True
            done.append(tri[~split])
            n_done += len(done[-1])
            tri, a, b, k = tri[split], a[split], b[split], k[split]
            c = tri[np.arange(len(tri)), (k + 2) % 3]
        # Mittelpunkt je Kante genau einmal: vorhandene Schlüssel nachschlagen, fehlende neu anlegen
        if gpu is None:
            key = np.minimum(a, b) * big + np.maximum(a, b)
        ukey, uinv = np.unique(key, return_inverse=True)
        pos = np.searchsorted(edge_keys, ukey)
        hit = (pos < len(edge_keys)) & (edge_keys[np.minimum(pos, max(len(edge_keys) - 1, 0))] == ukey)             if len(edge_keys) else np.zeros(len(ukey), dtype=bool)
        mid_of = np.empty(len(ukey), dtype=np.int64)
        mid_of[hit] = edge_mid[pos[hit]]
        new = np.flatnonzero(~hit)
        if len(new):
            ia, ib = ukey[new] // big, ukey[new] % big
            if n_pts + len(new) > cap:
                cap = max(2 * cap, n_pts + len(new))
                allp = np.resize(allp, (cap, 3))
                vals = np.resize(vals, (cap, vals.shape[1]))
            mids = 0.5 * (allp[ia] + allp[ib])
            allp[n_pts:n_pts + len(new)] = mids
            mv = np.atleast_2d(np.asarray(value_fn(mids), dtype=np.float64))
            if mv.shape[0] != len(mids):
                mv = mv.T
            vals[n_pts:n_pts + len(new)] = mv
            if gpu is not None:
                gpu.append(mids, mv)
            mid_of[new] = n_pts + np.arange(len(new))
            n_pts += len(new)
            order = np.argsort(np.concatenate([edge_keys, ukey[new]]), kind="stable")
            edge_keys = np.concatenate([edge_keys, ukey[new]])[order]
            edge_mid = np.concatenate([edge_mid, mid_of[new]])[order]
        m_idx = mid_of[np.asarray(uinv).ravel()]
        tri = np.vstack([np.stack([a, m_idx, c], axis=1), np.stack([m_idx, b, c], axis=1)])
        if last:
            break
    if gpu is not None:
        done = gpu.done_triangles()
    tri = np.vstack(done + [tri])
    faces = np.hstack([np.full((len(tri), 1), 3, dtype=np.int64), tri]).ravel()
    return pv.PolyData(allp[:n_pts].copy(), faces)


# ----------------------------------------------------------------------------------------------
# Ergebnisfläche auf der CAD-Oberfläche (je Bauteil)
# ----------------------------------------------------------------------------------------------
CONTACT_FIELDS = {"pressure": "Kontaktdruck (MPa)", "shear": "Kontakt-Reibspannung (MPa)", "gap": "Kontaktspalt (mm)",
                  "pressure_raw": "Kontaktdruck roh (MPa)",       # roh = ungeglättet (Ausbauplan 1.6, Doku 32)
                  "status": "Kontaktstatus"}      # 0 offen, 1 geschlossen/haftet, 2 gleitet (ab v3.8.0, Doku 34 § 4)
_CRIT = ("Spannung Von-Mises (MPa)", "Spannung XX (MPa)", "Spannung YY (MPa)", "Spannung ZZ (MPa)", "Verschiebung (mm)")


def _surface_of(mesh):
    import pyvista as pv
    s = mesh if isinstance(mesh, pv.PolyData) else mesh.extract_surface()
    return s.extract_surface(algorithm="dataset_surface").triangulate()


def contact_fields_on_points(points, part, contact, pitch):
    """
    Kontaktgrößen (Druck, Reibspannung, Spalt) an Oberflächenpunkten eines Bauteils – direkt von den
    Kontakt-Integrationspunkten übernommen (nächster Punkt innerhalb 0,6 Voxel), nicht über das Voxelfeld
    interpoliert (das wäre zur Hälfte mit den Nullwerten der inneren Knoten gemittelt).
    Rückgabe: dict Name → Werte (außerhalb der Kontaktzone: Druck/Reibung 0, Spalt NaN).
    """
    from scipy.spatial import cKDTree
    pts = np.asarray(points, dtype=np.float64)
    out = {CONTACT_FIELDS["pressure"]: np.zeros(len(pts)), CONTACT_FIELDS["shear"]: np.zeros(len(pts)),
           CONTACT_FIELDS["gap"]: np.full(len(pts), np.nan)}
    if contact is not None and "pressure_raw" in contact:
        out[CONTACT_FIELDS["pressure_raw"]] = np.zeros(len(pts))
    if contact is not None and len(contact.get("status", [])):
        out[CONTACT_FIELDS["status"]] = np.full(len(pts), np.nan)      # außerhalb der Kontaktzone: kein Status
    if contact is None or len(contact.get("pressure", [])) == 0:
        return out
    src, idx = [], []
    for side, key in (("slave_part", "slave_points"), ("master_part", "master_points")):
        m = np.asarray(contact[side]) == part
        if m.any():
            src.append(np.asarray(contact[key])[m])
            idx.append(np.where(m)[0])
    if not src:
        return out
    src, idx = np.vstack(src), np.concatenate(idx)
    d, j = cKDTree(src).query(pts, distance_upper_bound=0.6 * float(pitch))
    hit = np.isfinite(d)
    k = idx[j[hit]]
    out[CONTACT_FIELDS["pressure"]][hit] = np.asarray(contact["pressure"])[k]
    out[CONTACT_FIELDS["shear"]][hit] = np.asarray(contact["shear"])[k]
    if "pressure_raw" in contact:
        out[CONTACT_FIELDS["pressure_raw"]][hit] = np.asarray(contact["pressure_raw"])[k]
    if CONTACT_FIELDS["status"] in out:
        out[CONTACT_FIELDS["status"]][hit] = np.asarray(contact["status"], dtype=np.float64)[k]
    gap = np.asarray(contact["gap"])[k]
    has_n = np.asarray(contact.get("has_normal", np.ones(len(contact["gap"]), bool)))[k]
    g = out[CONTACT_FIELDS["gap"]]
    g[np.where(hit)[0][has_n]] = gap[has_n]
    return out


def verschiebung_luecken_fuellen(surf):
    """MS1 (N29/N30): CAD-Flächenpunkte ohne Voxel in der Nähe (Lücke im Voxelnetz, z. B. Schlitz oder dünner Steg im
    Bauteil) bekommen von der Interpolation NaN, auch als Verschiebung – die verformte Ergebnisfläche hatte dann NaN-
    Koordinaten (Punkt-/Pfadmessung: „data must be finite“). Die Verschiebung dieser Punkte wird vom nächsten Punkt mit
    Ergebnis DESSELBEN Bauteils übernommen (die Fläche bleibt geschlossen und endlich). Die Farbfelder bleiben NaN
    (ehrlich: dort liegt kein Ergebnis). Rückgabe: Zahl der gefüllten Punkte."""
    if "Verschiebung" not in surf.point_data:
        return 0
    u = np.array(surf.point_data["Verschiebung"], dtype=np.float64)
    schlecht = ~np.isfinite(u).all(axis=1)
    if not schlecht.any():
        return 0
    from scipy.spatial import cKDTree
    P = np.asarray(surf.points, dtype=np.float64)
    ok = np.isfinite(P).all(axis=1)
    teil = (np.rint(np.asarray(surf.point_data["_part"])).astype(np.int64) if "_part" in surf.point_data
            else np.zeros(len(P), dtype=np.int64))
    gefuellt = 0
    for t in np.unique(teil[schlecht]):
        quelle = np.where((teil == t) & ~schlecht & ok)[0]
        ziel = np.where((teil == t) & schlecht & ok)[0]
        if len(quelle) == 0 or len(ziel) == 0:
            u[ziel] = 0.0                                      # Bauteil ganz ohne Ergebnis: unverformt zeigen
            gefuellt += len(ziel)
            continue
        _, j = cKDTree(P[quelle]).query(P[ziel])
        u[ziel] = u[quelle[j]]
        gefuellt += len(ziel)
    u[~ok] = 0.0
    surf.point_data["Verschiebung"] = u
    return gefuellt


def felder_neu_auf_flaeche(surf, voxel_mesh, mapper, pitch, contact=None):
    """Felder einer anderen Lösung (anderer Lastschritt) auf eine schon gebaute Ergebnisfläche übertragen (KS6): die
    Dreiecke bleiben, die Werte der Knoten des Voxelnetzes und die Kontaktgrößen werden an den UNVERFORMTEN Punkten der
    Fläche (surf.points − Skalierung · Verschiebung muss vorher zurückgenommen sein: Aufrufer übergibt `surf` mit
    Grundpunkten) neu eingesetzt. Ersetzt `build_result_surface` beim Wechsel zwischen Lastschritten (statt ~0,7 s ~0,1 s).
    Rückgabe: Namen der gesetzten Felder."""
    names = list(voxel_mesh.point_data.keys())
    multi = "_part" in surf.point_data
    part = np.asarray(surf.point_data["_part"]).astype(np.int64) if multi else None
    vals = mapper.interpolate(np.asarray(surf.points, dtype=np.float64),
                              {n: np.asarray(voxel_mesh.point_data[n]) for n in names}, part=part)
    for n in names:
        surf.point_data[n] = vals[n]
    verschiebung_luecken_fuellen(surf)
    if contact is not None:
        pts = np.asarray(surf.points, dtype=np.float64)
        for p in (np.unique(part) if multi else [0]):
            sel = (part == p) if multi else slice(None)
            for n, v in contact_fields_on_points(pts[sel], int(p), contact, pitch).items():
                if n not in surf.point_data:
                    surf.point_data[n] = np.full(surf.n_points, np.nan)
                arr = np.asarray(surf.point_data[n], dtype=np.float64).copy()
                arr[sel] = v
                surf.point_data[n] = arr
    return names


def prepare_result_surface(part_meshes, pitch, sub_budget=600_000):
    """Werteunabhängiger Teil von build_result_surface (Roh-Fläche und Grundunterteilung je Bauteil) – läuft in einem
    Hintergrund-Thread, während die GPU rechnet (Doku 44 § 5, S1). part_meshes: eigene Kopien (VTK im Thread nur
    mit eigenen Daten). Aufteilung des Budgets wie bei einer Baugruppe, sobald es mehrere Bauteile gibt."""
    pitch = float(pitch or 1.0)
    raws = [_surface_of(m) for m in part_meshes]
    areas = np.array([max(r.area, 1e-12) for r in raws])
    multi = len(raws) > 1
    subs = [subdivide_long_triangles(r, pitch, max_triangles=max(int(sub_budget * (areas[p] / areas.sum() if multi else 1.0)), 10_000))
            for p, r in enumerate(raws)]
    return {"pitch": pitch, "sub_budget": sub_budget, "multi": multi, "raws": raws, "subs": subs}


def build_result_surface(part_meshes, voxel_mesh, pitch, sub_budget=600_000, refine_budget=3_000_000,
                         contact=None, progress=None, mapper=None, prepared=None):
    """
    Ergebnisfläche auf der echten CAD-Oberfläche: je Bauteil unterteilen, an Spannungsgradienten verfeinern und
    die Felder mit den FE-Ansatzfunktionen DIESES Bauteils interpolieren (Baugruppe: an Kontaktflächen liegen
    Voxel beider Bauteile übereinander). Danach zusammengeführt.
    Rückgabe: (Fläche mit allen point_data-Feldern, geschlossene Roh-Triangulierung, Mapper).
    Ein Bauteil: identisch zum bisherigen Ablauf.
    mapper: Mapper desselben Netzes (z. B. aus dem Solver), prepared: Ergebnis von prepare_result_surface – beides
    nur Zeitersparnis; passt `prepared` nicht (andere Bauteile, Teilung oder Budgets), wird neu unterteilt.
    """
    mapper = mapper if mapper is not None else VoxelFieldMapper(voxel_mesh)
    pitch = float(pitch or 1.0)
    multi = len(part_meshes) > 1 and mapper.n_parts > 1
    raws = [_surface_of(m) for m in part_meshes]
    if prepared is not None and not (
            prepared["pitch"] == pitch and prepared["sub_budget"] == sub_budget and prepared["multi"] == multi
            and len(prepared["raws"]) == len(raws)
            and all(a.n_points == b.n_points and a.n_cells == b.n_cells for a, b in zip(prepared["raws"], raws))):
        prepared = None
    areas = np.array([max(r.area, 1e-12) for r in raws])
    crit = [n for n in _CRIT if n in voxel_mesh.point_data]
    spans = {n: max(float(np.nanmax(voxel_mesh.point_data[n]) - np.nanmin(voxel_mesh.point_data[n])), 1e-30)
             for n in crit}
    names = list(voxel_mesh.point_data.keys())
    surfs = []
    for p, raw in enumerate(raws):
        share = areas[p] / areas.sum() if multi else 1.0
        part = p if multi else None
        if progress is not None:
            progress(f"Fläche unterteilen" + (f" (Bauteil {p + 1}/{len(raws)})" if multi else ""))
        # vorbereitete Unterteilung kann von mehreren Aufrufern geteilt werden (Vergleichsfenster): flache Kopie, damit
        # die Felder unten nicht am gemeinsamen Netz landen
        s = (prepared["subs"][p].copy(deep=False) if prepared is not None
             else subdivide_long_triangles(raw, pitch, max_triangles=max(int(sub_budget * share), 10_000)))
        if crit:
            def _norm_vals(pts, _part=part):
                v = mapper.interpolate(pts, {n: np.asarray(voxel_mesh.point_data[n]) for n in crit}, part=_part)
                return np.stack([v[n] / spans[n] for n in crit], axis=1)
            if progress is not None:
                progress("an Spannungsgradienten verfeinern")
            s = refine_by_value(s, _norm_vals, min_edge=0.5 * pitch, tol=0.01,
                                max_triangles=max(int(refine_budget * share), 20_000))
        if progress is not None:
            progress(f"Ergebnisse auf {s.n_cells / 1e6:.2f} Mio. Dreiecke übertragen")
        vals = mapper.interpolate(s.points, {n: np.asarray(voxel_mesh.point_data[n]) for n in names}, part=part)
        for n in names:
            s.point_data[n] = vals[n]
        if contact is not None:
            for n, v in contact_fields_on_points(s.points, p, contact, pitch).items():
                s.point_data[n] = v
        if multi:
            s.point_data["_part"] = np.full(s.n_points, float(p))       # Bauteil je Punkt (intern, "_" = nicht anzeigen)
        surfs.append(s)
    surf = surfs[0] if len(surfs) == 1 else surfs[0].merge(surfs[1:])
    verschiebung_luecken_fuellen(surf)
    if len(raws) == 1:
        cad_raw = raws[0]
    else:
        # GW2: Bauteil je Dreieck – der Schnittdeckel wird je Bauteil gebildet (section_cap.section_loops): an berührenden
        # Flächen (Gewindeflanke Spindel/Mutter, Spalt 0) liefen die Konturen beider Bauteile sonst ineinander, der Deckel
        # der Mutter fehlte (Anwender, Ebene y = 0)
        get = []
        for p, raw in enumerate(raws):
            r_ = raw.copy(deep=False)
            r_.cell_data["_teil"] = np.full(r_.n_cells, p, dtype=np.int32)
            get.append(r_)
        cad_raw = get[0].merge(get[1:])
    return surf, cad_raw, mapper
