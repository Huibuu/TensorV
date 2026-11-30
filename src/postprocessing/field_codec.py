"""
Kompakte, verlustbegrenzte Kodierung von Knotenfeldern auf dem Voxelgitter (Variantenablage, Format 2).

Ablauf je Spalte (z. B. Spannung XX an allen Knoten eines Bauteils):
  1. Quantisieren mit festem Schritt: q = round((v - v_min) / Schritt). Fehler je Wert garantiert <= Schritt / 2.
  2. Vorhersage jedes Knotens aus schon kodierten Nachbarn derselben j-Ebene bzw. der vorigen j-Ebene
     (2D-Lorenzo-Prädiktor in i/j: q[i-1,j] + q[i,j-1] - q[i-1,j-1]; fehlt ein Nachbar: q[i-1,j], sonst q[i,j-1],
     sonst 0). Gespeichert wird nur der Rest r = q - Vorhersage – bei glatten FE-Feldern fast immer sehr klein.
  3. Reste als Zickzack-Ganzzahlen (0, -1, 1, -2, … -> 0, 1, 2, 3, …) in 16 bzw. 32 Bit, Bytes nach Stelle getrennt
     (erst alle niederwertigen, dann alle höherwertigen Bytes) und bz2-komprimiert.
     Gemessen an Messhalterung (9 Spalten): bz2 7,8 MB in 2,7 s; lzma Stufe 6 7,0 MB in 80 s, Stufe 2 8,8 MB in 7 s –
     bz2 ist der beste Kompromiss (Speichern einer Variante soll nicht spürbar warten lassen).
Die Rekonstruktion ist ganzzahlig exakt (q wird bitgleich zurückgewonnen), der Fehler also nur die Quantisierung.

Warum 2D und nicht 3D-Lorenzo (7 Nachbarn): Am echten Messhalterung-Feld (2,8 Mio. Knoten) gleich klein (7,1 gegen 7,2 MB
für Verschiebung + Spannungstensor bei Schritt 2e-4 der Spanne), aber die Dekodierung bleibt vektorisierbar: eine
Schleife über die j-Ebenen (einige hundert), innerhalb der Ebene eine segmentierte Summe entlang i.

Die Knotenreihenfolge wird nicht gespeichert: Kodierer und Dekodierer leiten sie aus den Gitterindizes der Knoten
ab (die beim Laden aus der Voxelbelegung neu entstehen). Siehe dokumentation/29_ergebnis_export.md.
"""
import bz2
import concurrent.futures
import lzma
import os
import threading

import numpy as np

LZMA_PRESET = 6
THREADS = max(1, min(8, (os.cpu_count() or 2) // 2))       # physische Kerne (bz2 je Spalte)


class GridLayout:
    """
    Reihenfolge der Knoten für Kodierung/Dekodierung: nach j, dann k, dann i (Zeilen entlang i), dazu je Knoten die
    Position der Vorhersage-Nachbarn (i-1,j,k) [= voriger Eintrag], (i,j-1,k) und (i-1,j-1,k) in dieser Reihenfolge.
    Werte dürfen (n,) oder (n, Spalten) sein – mehrere Spalten in einem Durchlauf sind deutlich schneller.
    """

    def __init__(self, node_ijk):
        ijk = np.asarray(node_ijk, dtype=np.int64)
        self.n = len(ijk)
        self._lock = threading.Lock()
        self._plane_cache = None
        if self.n == 0:
            self.order = np.zeros(0, dtype=np.int64)
            self.bounds = np.zeros(1, dtype=np.int64)
            return
        ijk = ijk - ijk.min(axis=0)
        ni, nj, nk = (int(v) + 1 for v in ijk.max(axis=0))
        # nach j, dann k, dann i: ein zusammengesetzter Schlüssel statt lexsort über drei Spalten (stabil: gleiche
        # Reihenfolge wie lexsort auch bei doppelten Indizes)
        key_u = (ijk[:, 1] * nk + ijk[:, 2]) * (ni + 1) + ijk[:, 0]
        self.order = np.argsort(key_u, kind="stable")
        s = ijk[self.order]
        key = key_u[self.order]                                      # aufsteigend in Kodierreihenfolge
        self.bounds = np.searchsorted(s[:, 1], np.arange(nj + 1))

        def find(di, dj):
            kk = key - dj * nk * (ni + 1) - di
            pos = np.clip(np.searchsorted(key, kk), 0, self.n - 1)
            ok = (key[pos] == kk) & (s[:, 1] >= dj) & (s[:, 0] >= di)
            return np.where(ok, pos, -1)
        # Nachbar i-1 in derselben Zeile vorhanden <=> voriger Eintrag (sortiert) ist genau dieser Knoten
        self.left = np.zeros(self.n, dtype=bool)
        self.left[1:] = key[1:] == key[:-1] + 1
        self.up = find(0, 1)
        self.diag = find(1, 1)
        self.diag[~self.left | (self.up < 0)] = -1           # Gradient von oben nur, wenn alle drei Nachbarn da sind

    def _offset(self, qs, sl, left):
        """Vorhersageanteil aus der vorigen j-Ebene: Gradient (in der Zeile) bzw. Wert darüber (Zeilenanfang)."""
        up, dg = self.up[sl], self.diag[sl]
        upv = np.where((up >= 0)[:, None], qs[np.maximum(up, 0)], 0)
        dgv = np.where((dg >= 0)[:, None], qs[np.maximum(dg, 0)], 0)
        return np.where(left[:, None], np.where((dg >= 0)[:, None], upv - dgv, 0), upv)

    def residuals(self, q):
        """q: ganzzahlige Werte in Knotenreihenfolge, (n,) oder (n, C) -> Reste in Kodierreihenfolge."""
        q = np.asarray(q, dtype=np.int64)
        if self.n == 0:
            return q.copy()
        qs = q[self.order].reshape(self.n, -1)
        sl = slice(0, self.n)
        prev = np.vstack([np.zeros((1, qs.shape[1]), dtype=np.int64), qs[:-1]])
        pred = np.where(self.left[:, None], prev, 0) + self._offset(qs, sl, self.left)
        return (qs - pred).reshape((self.n,) + q.shape[1:])

    def _planes(self):
        """Wertunabhängige Bausteine je j-Ebene (einmal je Layout, von allen Spalten und Varianten geteilt): Nachbar
        oben/Diagonale (ein Verweis auf die Nullzeile n, wenn er fehlt), Maske des Vorhersageanteils, Zeilenanfänge."""
        with self._lock:
            if self._plane_cache is None:
                cache = []
                for j in range(len(self.bounds) - 1):
                    a, b = int(self.bounds[j]), int(self.bounds[j + 1])
                    if b <= a:
                        cache.append(None)
                        continue
                    left, up, dg = self.left[a:b], self.up[a:b], self.diag[a:b]
                    grad = left & (dg >= 0)
                    start = ~left
                    cache.append((a, b, np.where(up >= 0, up, self.n), np.where(dg >= 0, dg, self.n),
                                  (start | grad)[:, None], grad[:, None], np.flatnonzero(start), np.cumsum(start) - 1))
                self._plane_cache = cache
        return self._plane_cache

    def reconstruct(self, r):
        """Reste in Kodierreihenfolge -> ganzzahlige Werte in Knotenreihenfolge (Schleife über die j-Ebenen)."""
        r = np.asarray(r, dtype=np.int64)
        if self.n == 0:
            return r.copy()
        rr = r.reshape(self.n, -1)
        qs = np.zeros((self.n + 1, rr.shape[1]), dtype=np.int64)         # letzte Zeile: Nullzeile für fehlende Nachbarn
        for pl in self._planes():
            if pl is None:
                continue
            a, b, up, dg, use_up, use_dg, first, seg = pl
            # in der Zeile: Vorgänger + Rest + Gradient von oben; Zeilenanfang: Rest + Wert darüber (bzw. 0)
            s = rr[a:b] + qs[up] * use_up - qs[dg] * use_dg
            cs = np.cumsum(s, axis=0)
            qs[a:b] = cs - (cs[first] - s[first])[seg]
        out = np.empty((self.n, qs.shape[1]), dtype=np.int64)
        out[self.order] = qs[:self.n]
        return out.reshape(r.shape)


def _pack_ints(r):
    z = ((r << 1) ^ (r >> 63)).astype(np.uint64)                # Zickzack: kleine Beträge -> kleine Zahlen
    if len(z) == 0 or z.max() < 1 << 16:
        dt = np.dtype("<u2")
    elif z.max() < 1 << 32:
        dt = np.dtype("<u4")
    else:
        dt = np.dtype("<u8")
    planes = np.ascontiguousarray(z.astype(dt).view(np.uint8).reshape(-1, dt.itemsize).T)   # Bytes nach Stelle
    return np.frombuffer(bz2.compress(planes.tobytes(), 9), dtype=np.uint8), dt.str


def _unpack_ints(buf, dt):
    dt = np.dtype(dt)
    planes = np.frombuffer(bz2.decompress(np.asarray(buf, dtype=np.uint8).tobytes()), dtype=np.uint8)
    z = np.ascontiguousarray(planes.reshape(dt.itemsize, -1).T).view(dt).ravel().astype(np.int64)
    return (z >> 1) ^ -(z & 1)


def parallel(fn, items, max_threads=None):
    """fn auf jedes Element, Ergebnisse in Reihenfolge. bz2 und große numpy-Operationen geben den GIL frei, daher
    laufen die Spalten in Threads (Ergebnis unabhängig von der Threadzahl)."""
    items = list(items)
    n = min(len(items), max_threads or THREADS)
    if n <= 1:
        return [fn(x) for x in items]
    with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(fn, items))


def encode_block(layout, values, steps):
    """
    values (n, C) float an den Knoten (Reihenfolge wie layout), steps (C,) > 0 -> Liste je Spalte mit komprimierten
    Daten (dict: data, dtype, lo, step, ggf. nan). NaN bleibt NaN (eigene Bitmaske). Fehler je Wert <= step / 2.
    Die Spalten sind voneinander unabhängig (Quantisieren, Vorhersage, bz2) und werden in Threads kodiert.
    """
    v = np.asarray(values, dtype=np.float64)
    v = v[:, None] if v.ndim == 1 else v.reshape(v.shape[0], int(np.prod(v.shape[1:])))
    steps = np.broadcast_to(np.asarray(steps, dtype=np.float64), (v.shape[1],))

    def spalte(c):
        vc = v[:, c]
        nan = ~np.isfinite(vc)
        lo = float(np.min(vc[~nan])) if (~nan).any() else 0.0
        q = np.where(nan, 0, np.round((np.where(nan, 0.0, vc) - lo) / steps[c])).astype(np.int64)
        data, dt = _pack_ints(layout.residuals(q))
        e = {"data": data, "dtype": dt, "lo": lo, "step": float(steps[c])}
        if nan.any():
            e["nan"] = np.frombuffer(lzma.compress(np.packbits(nan).tobytes(), preset=LZMA_PRESET), dtype=np.uint8)
        return e
    return parallel(spalte, range(v.shape[1]))


def decode_block(layout, encs):
    """Gegenstück zu encode_block -> (n, C) float64 in Knotenreihenfolge (Spalten in Threads)."""
    if not encs:
        return np.zeros((layout.n, 0))
    if layout.n == 0:
        return np.zeros((0, len(encs)))

    def spalte(e):
        q = layout.reconstruct(_unpack_ints(e["data"], e["dtype"]))
        v = e["lo"] + q.astype(np.float64) * e["step"]
        if e.get("nan") is not None:
            nan = np.unpackbits(np.frombuffer(lzma.decompress(np.asarray(e["nan"], dtype=np.uint8).tobytes()),
                                              dtype=np.uint8))[:layout.n].astype(bool)
            v[nan] = np.nan
        return v
    return np.stack(parallel(spalte, encs), axis=1)


# ----------------------------------------------------------------------------------------------
# Voxelbelegung (Bitmaske im Hüllquader) und Füllanteile
# ----------------------------------------------------------------------------------------------
def encode_occupancy(cell_ijk):
    """Gitterindizes der Voxel -> (lo, shape, komprimierte Bitmaske). Reihenfolge geht verloren (wird neu sortiert)."""
    ijk = np.asarray(cell_ijk, dtype=np.int64)
    lo = ijk.min(axis=0)
    shape = ijk.max(axis=0) - lo + 1
    m = np.zeros(tuple(int(s) for s in shape), dtype=bool)
    m[tuple((ijk - lo).T)] = True
    bits = np.frombuffer(lzma.compress(np.packbits(m.ravel()).tobytes(), preset=LZMA_PRESET), dtype=np.uint8)
    return lo, shape, bits


def decode_occupancy(lo, shape, bits):
    """-> Gitterindizes der Voxel in C-Reihenfolge des Hüllquaders (i langsam, k schnell)."""
    shape = tuple(int(s) for s in shape)
    n = int(np.prod(shape))
    m = np.unpackbits(np.frombuffer(lzma.decompress(np.asarray(bits, dtype=np.uint8).tobytes()), dtype=np.uint8))[:n]
    return np.argwhere(m.reshape(shape)) + np.asarray(lo, dtype=np.int64)


def occupancy_order(cell_ijk):
    """Reihenfolge, in der decode_occupancy die Voxel liefert (C-Reihenfolge) – zum Mitsortieren von Zelldaten."""
    ijk = np.asarray(cell_ijk, dtype=np.int64)
    return np.lexsort((ijk[:, 2], ijk[:, 1], ijk[:, 0]))


def pack_bytes(a, dtype):
    return np.frombuffer(lzma.compress(np.ascontiguousarray(np.asarray(a, dtype=dtype)).tobytes(),
                                       preset=LZMA_PRESET), dtype=np.uint8)


def unpack_bytes(buf, dtype):
    return np.frombuffer(lzma.decompress(np.asarray(buf, dtype=np.uint8).tobytes()), dtype=dtype).copy()


# ----------------------------------------------------------------------------------------------
# Dreiecksnetze (geschlossene CAD-Triangulierung, 16-Bit-Koordinaten)
# ----------------------------------------------------------------------------------------------
def encode_mesh(pts_q, tri):
    """
    pts_q (n,3) uint16 (quantisierte Koordinaten), tri (m,3) Punktindizes -> dict komprimierter Bytes.
    Punkte entlang der Z-Kurve sortiert und als Differenzen (modulo 2^16, exakt umkehrbar) gespeichert, Dreiecke nach
    kleinstem Punktindex sortiert und spaltenweise als Differenzen. Die Reihenfolge von Punkten/Dreiecken ändert sich
    (für Anzeige und Schnitt ohne Bedeutung). Messhalterung (361 000 Dreiecke): 2,7 MB (npz) -> ~1,4 MB.
    """
    try:
        from src.geometry.voxelizer import morton_codes
    except ImportError:
        from geometry.voxelizer import morton_codes
    pts_q = np.asarray(pts_q, dtype=np.uint16)
    perm = np.argsort(morton_codes(pts_q.astype(np.int64)), kind="stable")
    inv = np.empty(len(perm), dtype=np.int64)
    inv[perm] = np.arange(len(perm))
    p = pts_q[perm]
    dp = np.diff(p.astype(np.int64), axis=0, prepend=np.zeros((1, 3), dtype=np.int64)) % 65536
    t = inv[np.asarray(tri, dtype=np.int64)]
    t = t[np.argsort(t.min(axis=1), kind="stable")]
    dt = np.diff(t, axis=0, prepend=np.zeros((1, 3), dtype=np.int64))
    zt = ((dt << 1) ^ (dt >> 63)).astype(np.uint32)
    return {"pts": pack_bytes(dp.T, np.uint16), "tri": pack_bytes(zt.T, np.uint32),
            "n": np.array([len(p), len(t)], dtype=np.int64)}


def decode_mesh(enc):
    n_p, n_t = (int(v) for v in np.asarray(enc["n"]))
    dp = unpack_bytes(enc["pts"], np.uint16).reshape(3, n_p).T.astype(np.int64)
    pts_q = (np.cumsum(dp, axis=0) % 65536).astype(np.uint16)
    zt = unpack_bytes(enc["tri"], np.uint32).reshape(3, n_t).T.astype(np.int64)
    tri = np.cumsum((zt >> 1) ^ -(zt & 1), axis=0)
    return pts_q, tri
