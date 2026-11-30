"""
Exakte euklidische Abstandstransformation auf der GPU (Warp) und davon abgeleitet die Mittelfläche der Wandstärke.

Verfahren: Felzenszwalb/Huttenlocher (2012), „Distance Transforms of Sampled Functions“, Theory of Computing 8:
Das quadrierte Abstandsfeld ist separabel. Erst je Zeile entlang der letzten Achse der Abstand zum nächsten freien
Voxel, dann je Zeile entlang jeder weiteren Achse die untere Hüllkurve der Parabeln f(q) + w (p − q)² (w = Gitterabstand²).
Alle Zeilen einer Achse sind unabhängig und laufen parallel (ein Thread je Zeile). Das Ergebnis ist exakt – bei
Gitterabstand 1 mit ganzzahligen Quadraten bitgleich zu scipy.ndimage.distance_transform_edt (sampling wie dort).

Abstand wird für Voxel mit Wert ≠ 0 zum nächsten Voxel mit Wert 0 berechnet (wie scipy). Das Feld muss mindestens ein
Nullvoxel haben; ohne Nullvoxel oder ohne GPU (bzw. bei zu wenig Speicher) rechnet der Rückfall scipy.
"""
import numpy as np

try:
    import warp as wp
except Exception:  # noqa: BLE001 – ohne Warp bleibt nur der scipy-Weg
    wp = None

_GROSS = 1.0e30            # „kein freies Voxel in dieser Zeile“ (quadrierter Abstand)
_SCHWELLE = 1.0e29
_MAX_ELEMENTE = 120_000_000          # darüber (≈ 3,4 GB GPU-Speicher) scipy


if wp is not None:
    @wp.kernel
    def _erste_achse(occ: wp.array(dtype=wp.uint8), f: wp.array(dtype=wp.float64), n: int, inner: int,
                     w: wp.float64):
        """Quadrat des Abstands zum nächsten Nullvoxel in der Zeile (zwei Durchläufe), Gitterabstand² = w."""
        zeile = wp.tid()
        base = (zeile // inner) * n * inner + (zeile % inner)
        c = wp.float64(1.0e30)
        for k in range(n):
            idx = base + k * inner
            if occ[idx] == wp.uint8(0):
                c = wp.float64(0.0)
            else:
                c = c + wp.float64(1.0)
            f[idx] = c
        c = wp.float64(1.0e30)
        for kk in range(n):
            k = n - 1 - kk
            idx = base + k * inner
            if occ[idx] == wp.uint8(0):
                c = wp.float64(0.0)
            else:
                c = c + wp.float64(1.0)
            m = wp.min(f[idx], c)
            if m > wp.float64(1.0e20):
                f[idx] = wp.float64(1.0e30)
            else:
                f[idx] = m * m * w

    @wp.kernel
    def _weitere_achse(fin: wp.array(dtype=wp.float64), fout: wp.array(dtype=wp.float64),
                       v: wp.array(dtype=wp.int32), z: wp.array(dtype=wp.float64), n: int, inner: int,
                       w: wp.float64):
        """Untere Hüllkurve der Parabeln f(q) + w (p − q)² je Zeile (Felzenszwalb/Huttenlocher)."""
        zeile = wp.tid()
        base = (zeile // inner) * n * inner + (zeile % inner)
        sb = zeile * (n + 1)
        k = int(-1)
        for q in range(n):
            fq = fin[base + q * inner]
            if fq < wp.float64(1.0e29):
                qd = wp.float64(q)
                fqq = fq + w * qd * qd
                s = wp.float64(-1.0e300)
                if k >= 0:
                    fertig = int(0)
                    while fertig == 0:
                        vk = v[sb + k]
                        vkd = wp.float64(vk)
                        fv = fin[base + vk * inner] + w * vkd * vkd
                        s = (fqq - fv) / (wp.float64(2.0) * w * (qd - vkd))
                        if s <= z[sb + k]:
                            k = k - 1
                        else:
                            fertig = 1
                k = k + 1
                v[sb + k] = q
                z[sb + k] = s
        if k < 0:
            for p in range(n):
                fout[base + p * inner] = wp.float64(1.0e30)
        else:
            j = int(0)
            for p in range(n):
                pd = wp.float64(p)
                while j < k and z[sb + j + 1] < pd:
                    j = j + 1
                vj = v[sb + j]
                dd = pd - wp.float64(vj)
                fout[base + p * inner] = w * dd * dd + fin[base + vj * inner]

    @wp.kernel
    def _wurzel32(f: wp.array(dtype=wp.float64), out: wp.array(dtype=wp.float32)):
        i = wp.tid()
        out[i] = wp.float32(wp.sqrt(f[i]))

    @wp.kernel
    def _wurzel64(f: wp.array(dtype=wp.float64), out: wp.array(dtype=wp.float64)):
        i = wp.tid()
        out[i] = wp.sqrt(f[i])

    @wp.kernel
    def _belegen(rel: wp.array(dtype=wp.vec3i), ny: int, nz: int, occ: wp.array(dtype=wp.uint8)):
        i = wp.tid()
        c = rel[i]
        occ[(c[0] * ny + c[1]) * nz + c[2]] = wp.uint8(1)

    @wp.kernel
    def _grat(d: wp.array(dtype=wp.float32), occ: wp.array(dtype=wp.uint8), nx: int, ny: int, nz: int,
              flag: wp.array(dtype=wp.int32)):
        """Lokales Maximum des Abstands in der 3×3×3-Umgebung (nur Materialvoxel) – Mittelfläche der Wand."""
        idx = wp.tid()
        flag[idx] = 0
        if occ[idx] == wp.uint8(0):
            return
        k = idx % nz
        j = (idx // nz) % ny
        i = idx // (nz * ny)
        dm = d[idx]
        ok = int(1)
        for a in range(-1, 2):
            for b in range(-1, 2):
                for c in range(-1, 2):
                    ii = i + a
                    jj = j + b
                    kk = k + c
                    if ii >= 0 and ii < nx and jj >= 0 and jj < ny and kk >= 0 and kk < nz:
                        if d[(ii * ny + jj) * nz + kk] > dm:
                            ok = 0
        flag[idx] = ok

    @wp.kernel
    def _sammeln(flag: wp.array(dtype=wp.int32), pos: wp.array(dtype=wp.int32), d: wp.array(dtype=wp.float32),
                 lin: wp.array(dtype=wp.int32), wert: wp.array(dtype=wp.float32)):
        i = wp.tid()
        if flag[i] != 0:
            lin[pos[i]] = i
            wert[pos[i]] = d[i]


def gpu_verfuegbar():
    try:
        return wp is not None and wp.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001
        return False


def _passt(n_elem):
    """Reicht der freie GPU-Speicher (≈ 29–41 Byte je Voxel plus Reserve)?"""
    if n_elem >= 2 ** 31 or n_elem > _MAX_ELEMENTE:
        return False
    try:
        frei = wp.get_device().free_memory
    except Exception:  # noqa: BLE001 – ältere Warp-Versionen: nur die feste Grenze
        return True
    return frei is None or frei > 48 * n_elem + 256 * 2 ** 20


def _quadrat_abstand(occ_dev, dims, sampling):
    """occ_dev: Warp-Feld uint8 (flach, C-Reihenfolge, Form dims) -> Warp-Feld float64 mit quadriertem Abstand."""
    n_elem = int(np.prod(dims))
    f_a = wp.zeros(n_elem, dtype=wp.float64)
    f_b = wp.zeros(n_elem, dtype=wp.float64)
    puffer = max((n_elem // int(dims[a])) * (int(dims[a]) + 1) for a in range(3))      # ≈ n_elem + Zeilen
    v = wp.zeros(puffer, dtype=wp.int32)
    z = wp.zeros(puffer, dtype=wp.float64)
    for rang, achse in enumerate((2, 1, 0)):
        n = int(dims[achse])
        inner = int(np.prod(dims[achse + 1:])) if achse < 2 else 1
        zeilen = n_elem // n
        w = wp.float64(float(sampling[achse]) ** 2)
        if rang == 0:
            wp.launch(_erste_achse, dim=zeilen, inputs=[occ_dev, f_a, n, inner, w])
        else:
            wp.launch(_weitere_achse, dim=zeilen, inputs=[f_a, f_b, v, z, n, inner, w])
            f_a, f_b = f_b, f_a
    return f_a


def _zurueckgeben():
    """Die Puffer sind freigegeben; der Speicherpool von Warp reicht sie erst nach einer Synchronisation an die GPU
    zurück. Parallel laufende Prüfungen des freien GPU-Speichers (Modellprüfung) sehen sonst die Spitze."""
    try:
        wp.synchronize_device()
    except Exception:  # noqa: BLE001
        pass


def _edt_gpu(occ, s, dtype):
    dims = occ.shape
    occ_dev = wp.array(np.ascontiguousarray(occ != 0).view(np.uint8).ravel(), dtype=wp.uint8)
    f = _quadrat_abstand(occ_dev, dims, s)
    del occ_dev
    if np.dtype(dtype) == np.float32:
        out = wp.zeros(occ.size, dtype=wp.float32)
        wp.launch(_wurzel32, dim=occ.size, inputs=[f, out])
    else:
        out = wp.zeros(occ.size, dtype=wp.float64)
        wp.launch(_wurzel64, dim=occ.size, inputs=[f, out])
    return out.numpy().reshape(dims)


def distance_transform_edt(occ, sampling=None, dtype=np.float64):
    """
    Wie scipy.ndimage.distance_transform_edt(occ, sampling) (nur Abstand, 3D): Abstand jedes Voxels ≠ 0 zum nächsten
    Voxel = 0, in Längeneinheiten des Gitterabstands sampling (je Achse). GPU, Rückfall scipy. dtype float32/float64.
    """
    occ = np.asarray(occ)
    s = np.ones(occ.ndim) if sampling is None else np.broadcast_to(np.asarray(sampling, dtype=np.float64), (occ.ndim,))
    benutzbar = occ.ndim == 3 and occ.size > 0 and gpu_verfuegbar() and _passt(occ.size) and not occ.all()
    if benutzbar:
        try:
            erg = _edt_gpu(occ, s, dtype)
            _zurueckgeben()
            return erg
        except Exception as e:  # noqa: BLE001 – z. B. GPU-Speicher knapp: scipy rechnet es auch
            print(f"Abstandstransformation auf der GPU nicht möglich ({e}) – scipy.")
    from scipy import ndimage
    return ndimage.distance_transform_edt(occ, sampling=None if sampling is None else s).astype(dtype)


def _mittelflaeche(rel, dims):
    """Rechenteil von mittelflaeche_gpu (Puffer werden beim Verlassen freigegeben)."""
    n_elem = int(np.prod(dims))
    nx, ny, nz = (int(d) for d in dims)
    rel_d = wp.array(np.ascontiguousarray(rel, dtype=np.int32), dtype=wp.vec3i)
    occ = wp.zeros(n_elem, dtype=wp.uint8)
    wp.launch(_belegen, dim=len(rel), inputs=[rel_d, ny, nz, occ])
    del rel_d
    f = _quadrat_abstand(occ, dims, (1.0, 1.0, 1.0))
    d = wp.zeros(n_elem, dtype=wp.float32)
    wp.launch(_wurzel32, dim=n_elem, inputs=[f, d])
    del f
    flag = wp.zeros(n_elem, dtype=wp.int32)
    wp.launch(_grat, dim=n_elem, inputs=[d, occ, nx, ny, nz, flag])
    pos = wp.zeros(n_elem, dtype=wp.int32)
    wp.utils.array_scan(flag, pos, inclusive=False)
    n_g = int(pos.numpy()[n_elem - 1]) + int(flag.numpy()[n_elem - 1])
    lin = wp.zeros(max(n_g, 1), dtype=wp.int32)
    wert = wp.zeros(max(n_g, 1), dtype=wp.float32)
    wp.launch(_sammeln, dim=n_elem, inputs=[flag, pos, d, lin, wert])
    return wert.numpy()[:n_g], lin.numpy()[:n_g].astype(np.int64)


def mittelflaeche_gpu(rel, dims):
    """
    Mittelfläche der Wand auf der GPU: rel (n, 3) Gitterindizes der Materialvoxel in einem Feld der Form dims (mit
    einer freien Randschicht ringsum). Rückgabe (Abstand float32, linearer Index int64 aufsteigend) der lokalen Maxima
    des Abstands (≥ jeder Wert der 3×3×3-Umgebung), oder None (keine GPU / Speicher) -> der Aufrufer rechnet mit scipy.
    """
    n_elem = int(np.prod(dims))
    if not gpu_verfuegbar() or not _passt(n_elem + len(rel) * 4):
        return None
    try:
        erg = _mittelflaeche(rel, dims)
        _zurueckgeben()
        return erg
    except Exception as e:  # noqa: BLE001
        print(f"Mittelfläche der Wand auf der GPU nicht möglich ({e}) – scipy.")
        return None
