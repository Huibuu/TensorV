"""
Formerkennung des STL-Imports (Z10): die rechenintensiven Teile des `Erkenner` (stl_import.py) als Warp-Kernel.

Eine Form (Ebene, Zylinder, Kugel, Kegel, Torus) „trägt“ ein Dreieck, wenn alle drei Ecken höchstens tol von ihr entfernt
sind und die Dreiecksnormale um höchstens den Winkel des Dreiecks (cos_t) von der Formnormalen im Schwerpunkt abweicht –
dieselbe Regel wie `Erkenner.passt`, dieselben Formeln für Abstand und Normale wie die Formklassen.

  * `Bewerter.wachse`: Gebiet des Keims = Zusammenhangskomponente der getragenen, freien Dreiecke über die
    Kantennachbarschaft (Breitensuche, jedes Dreieck höchstens einmal geprüft).
  * `Bewerter.ringe`: Umgebungen der Keiminsel (Ringe über Kanten mit Knick < 60°).
  * `Bewerter.passt_stapel`: K Formen gleichen Typs gegen M Dreiecke → Treffer (K, M); GPU ab K·M ≥ 200 000.
  * `Bewerter.paare`: Paare (Gebiet, Dreieck) → mittlerer Eckenabstand und Treffer (Grenzbereinigung).
  * `Ausgleich`: Levenberg-Marquardt, treue Übertragung von MINPACK lmder (wie scipy.optimize.leastsq).
  * `Seele`: Torus-Startwert für viele Probe-Nebenradien zugleich.

Gerät: die Suchen und Ausgleiche sind von Natur aus der Reihe nach und klein (Gebiete im Mittel < 100 Dreiecke, 98 % der
Ausgleiche < 100 Punkte) und laufen als Kernel auf der CPU (ein Faden, kein Python je Schritt). Auf der GPU kostete
schon der Start eines Kernels mehr als die meisten Aufgaben; gebündelte Ausgleiche (ein Faden je Ausgleich) waren auf
der Laptop-GPU (float64 = 1/64) 9× langsamer als die CPU-Helferprozesse (Doku 33 § Z10).

Formparameter je Zeile wie `stl_import._form_aus_zeile`: PLANE [n, d] · CYLINDER [x0, a, r] · SPHERE [c, r] ·
CONE [s, a, φ] · TORUS [c, a, R, r].
"""
import numpy as np

try:
    import warp as wp
except Exception:  # noqa: BLE001 – ohne Warp lehnt stl_import den Import mit Meldung ab
    wp = None

TYP_NR = {"PLANE": 0, "CYLINDER": 1, "SPHERE": 2, "CONE": 3, "TORUS": 4}
_GPU_AB = 200_000          # ab so vielen Form-Dreieck-Paaren lohnt die GPU (Start, Kopie) – gemessen Doku 33 § Z10


if wp is not None:
    @wp.struct
    class _Form:
        typ: int
        p0: wp.vec3d          # Normale (Ebene), Achspunkt, Mitte, Spitze
        p1: wp.vec3d          # Achse
        s0: wp.float64        # d (Ebene), r, cos φ (Kegel), R (Torus)
        s1: wp.float64        # sin φ (Kegel), r (Torus)

    @wp.func
    def _laenge(v: wp.vec3d):
        return wp.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])

    @wp.func
    def _einheit(v: wp.vec3d):
        return v / wp.max(_laenge(v), wp.float64(1.0e-300))

    @wp.func
    def _abstand(f: _Form, p: wp.vec3d):
        if f.typ == 0:
            return wp.abs(wp.dot(p, f.p0) - f.s0)
        if f.typ == 2:
            return wp.abs(_laenge(p - f.p0) - f.s0)
        q = p - f.p0
        h = wp.dot(q, f.p1)
        rv = q - h * f.p1
        if f.typ == 1:
            return wp.abs(_laenge(rv) - f.s0)
        if f.typ == 3:
            return wp.abs(_laenge(rv) * f.s0 - h * f.s1)
        rho = _laenge(rv) - f.s0
        return wp.abs(wp.sqrt(rho * rho + h * h) - f.s1)

    @wp.func
    def _normale(f: _Form, p: wp.vec3d):
        if f.typ == 0:
            return f.p0
        if f.typ == 2:
            return _einheit(p - f.p0)
        q = p - f.p0
        h = wp.dot(q, f.p1)
        rv = q - h * f.p1
        if f.typ == 1:
            return _einheit(rv)
        if f.typ == 3:
            return f.s0 * _einheit(rv) - f.s1 * f.p1
        return _einheit(p - (f.p0 + f.s0 * _einheit(rv)))

    @wp.func
    def _traegt(f: _Form, t: int, P: wp.array(dtype=wp.vec3d), T: wp.array2d(dtype=wp.int32),
                N: wp.array(dtype=wp.vec3d), C: wp.array(dtype=wp.vec3d), cos_t: wp.array(dtype=wp.float64),
                tol: wp.float64):
        for k in range(3):
            if _abstand(f, P[T[t, k]]) > tol:
                return False
        return wp.abs(wp.dot(N[t], _normale(f, C[t]))) >= cos_t[t]

    @wp.kernel
    def _wachse_kernel(f: _Form, P: wp.array(dtype=wp.vec3d), T: wp.array2d(dtype=wp.int32),
                       N: wp.array(dtype=wp.vec3d), C: wp.array(dtype=wp.vec3d), cos_t: wp.array(dtype=wp.float64),
                       nb_ptr: wp.array(dtype=wp.int32), nb_idx: wp.array(dtype=wp.int32),
                       frei: wp.array(dtype=wp.uint8), stempel: wp.array(dtype=wp.int32), marke: int,
                       keim: wp.array(dtype=wp.int32), n_keim: int, tol: wp.float64,
                       schlange: wp.array(dtype=wp.int32), n_aus: wp.array(dtype=wp.int32)):
        ende = int(0)
        for i in range(n_keim):
            t = keim[i]
            if frei[t] != wp.uint8(0) and stempel[t] != marke:
                if _traegt(f, t, P, T, N, C, cos_t, tol):
                    stempel[t] = marke
                    schlange[ende] = t
                    ende += 1
        kopf = int(0)
        while kopf < ende:
            t = schlange[kopf]
            kopf += 1
            for j in range(nb_ptr[t], nb_ptr[t + 1]):
                u = nb_idx[j]
                if frei[u] != wp.uint8(0) and stempel[u] != marke:
                    stempel[u] = marke
                    if _traegt(f, u, P, T, N, C, cos_t, tol):
                        schlange[ende] = u
                        ende += 1
        n_aus[0] = ende

    @wp.func
    def _form_zeile(typ: int, Z: wp.array2d(dtype=wp.float64), k: int):
        f = _Form()
        f.typ = typ
        f.p0 = wp.vec3d(Z[k, 0], Z[k, 1], Z[k, 2])
        if typ == 0 or typ == 2:
            f.s0 = Z[k, 3]
        else:
            f.p1 = wp.vec3d(Z[k, 3], Z[k, 4], Z[k, 5])
            f.s0 = Z[k, 6]
            f.s1 = Z[k, 7]
        return f

    @wp.kernel
    def _stapel_kernel(typ: int, Z: wp.array2d(dtype=wp.float64), tris: wp.array(dtype=wp.int32),
                       P: wp.array(dtype=wp.vec3d), T: wp.array2d(dtype=wp.int32), N: wp.array(dtype=wp.vec3d),
                       C: wp.array(dtype=wp.vec3d), cos_t: wp.array(dtype=wp.float64), tol: wp.float64,
                       aus: wp.array2d(dtype=wp.uint8)):
        k, m = wp.tid()
        if _traegt(_form_zeile(typ, Z, k), tris[m], P, T, N, C, cos_t, tol):
            aus[k, m] = wp.uint8(1)
        else:
            aus[k, m] = wp.uint8(0)


if wp is not None:
    @wp.kernel
    def _paare_kernel(typen: wp.array(dtype=wp.int32), Z: wp.array2d(dtype=wp.float64),
                      g_idx: wp.array(dtype=wp.int32), t_idx: wp.array(dtype=wp.int32), P: wp.array(dtype=wp.vec3d),
                      T: wp.array2d(dtype=wp.int32), N: wp.array(dtype=wp.vec3d), C: wp.array(dtype=wp.vec3d),
                      cos_t: wp.array(dtype=wp.float64), tol: wp.float64, e: wp.array(dtype=wp.float64),
                      ok: wp.array(dtype=wp.uint8)):
        """Paar i = (Gebiet g, Dreieck t): mittlerer Eckenabstand von der Form des Gebiets und ob sie das Dreieck
        trägt (wie `Erkenner._fehler`)."""
        i = wp.tid()
        g = g_idx[i]
        t = t_idx[i]
        f = _form_zeile(typen[g], Z, g)
        d0 = _abstand(f, P[T[t, 0]])
        d1 = _abstand(f, P[T[t, 1]])
        d2 = _abstand(f, P[T[t, 2]])
        e[i] = ((d0 + d1) + d2) / wp.float64(3.0)
        if _traegt(f, t, P, T, N, C, cos_t, tol):
            ok[i] = wp.uint8(1)
        else:
            ok[i] = wp.uint8(0)


if wp is not None:
    @wp.kernel
    def _ringe_kernel(nb_ptr: wp.array(dtype=wp.int32), nb_idx: wp.array(dtype=wp.int32),
                      nb_knick: wp.array(dtype=wp.float64), frei: wp.array(dtype=wp.uint8),
                      stempel: wp.array(dtype=wp.int32), marke: int, insel: wp.array(dtype=wp.int32), n_insel: int,
                      max_ring: int, max_tri: int, knick_max: wp.float64, schlange: wp.array(dtype=wp.int32),
                      ende_ring: wp.array(dtype=wp.int32)):
        """Ringe um die Insel über Kanten mit Knick < knick_max, nur freie Dreiecke: schlange[0:ende_ring[k]] =
        Insel + Ringe 1…k (Breitensuche in Schichten); Abbruch, wenn kein neues Dreieck kommt oder max_tri erreicht."""
        ende = int(0)
        for i in range(n_insel):
            t = insel[i]
            if stempel[t] != marke:
                stempel[t] = marke
                schlange[ende] = t
                ende += 1
        ende_ring[0] = ende
        kopf = int(0)
        for k in range(1, max_ring + 1):
            ende_ring[k] = -1
        k = int(1)
        weiter = int(1)
        while weiter == 1 and k <= max_ring:
            alt_ende = ende
            while kopf < alt_ende:
                t = schlange[kopf]
                kopf += 1
                for j in range(nb_ptr[t], nb_ptr[t + 1]):
                    u = nb_idx[j]
                    if nb_knick[j] < knick_max and frei[u] != wp.uint8(0) and stempel[u] != marke:
                        stempel[u] = marke
                        schlange[ende] = u
                        ende += 1
            if ende == alt_ende:
                weiter = 0
            else:
                ende_ring[k] = ende
                if ende >= max_tri:
                    weiter = 0
                k += 1


def verfuegbar():
    if wp is None:
        return False
    try:
        if not wp.is_initialized() if hasattr(wp, "is_initialized") else True:
            wp.config.log_level = wp.LOG_WARNING              # kein Begrüßungstext (je Helferprozess)
        wp.init()
        return True
    except Exception:  # noqa: BLE001
        return False


def _form(typ, z):
    z = _zeilen8(typ, np.atleast_2d(z))[0]
    f = _Form()
    f.typ = TYP_NR[typ]
    f.p0, f.p1 = wp.vec3d(*z[:3]), wp.vec3d(*z[3:6])
    if typ in ("PLANE", "SPHERE"):
        f.s0 = wp.float64(z[3])
    else:
        f.s0, f.s1 = wp.float64(z[6]), wp.float64(z[7])
    return f


class Bewerter:
    """Netzdaten einmal als Warp-Felder (CPU ohne Kopie, GPU bei Bedarf); `frei` wird geteilt (Änderungen am
    numpy-Feld sieht der Kernel sofort)."""

    def __init__(self, netz, frei, cos_t):
        self.n = netz
        self.cpu = "cpu"
        self._P = np.ascontiguousarray(netz.P, dtype=np.float64)
        self._T = np.ascontiguousarray(netz.T, dtype=np.int32)
        self._N = np.ascontiguousarray(netz.N, dtype=np.float64)
        self._C = np.ascontiguousarray(netz.C, dtype=np.float64)
        self._cos = cos_t                                        # wird von _setze_toleranz ersetzt → set_cos
        self._ptr = np.ascontiguousarray(netz.nb_ptr, dtype=np.int32)
        self._idx = np.ascontiguousarray(netz.nb_idx, dtype=np.int32)
        self._frei = frei.view(np.uint8)
        m = len(netz.T)
        self._stempel = np.zeros(m, dtype=np.int32)
        self._schlange = np.zeros(m, dtype=np.int32)
        self._n_aus = np.zeros(1, dtype=np.int32)
        self._marke = 0
        dev = self.cpu
        self.wP = wp.array(self._P, dtype=wp.vec3d, device=dev, copy=False)
        self.wT = wp.array(self._T, dtype=wp.int32, device=dev, copy=False)
        self.wN = wp.array(self._N, dtype=wp.vec3d, device=dev, copy=False)
        self.wC = wp.array(self._C, dtype=wp.vec3d, device=dev, copy=False)
        self.wptr = wp.array(self._ptr, dtype=wp.int32, device=dev, copy=False)
        self.widx = wp.array(self._idx, dtype=wp.int32, device=dev, copy=False)
        self.wfrei = wp.array(self._frei, dtype=wp.uint8, device=dev, copy=False)
        self.wst = wp.array(self._stempel, dtype=wp.int32, device=dev, copy=False)
        self.wsch = wp.array(self._schlange, dtype=wp.int32, device=dev, copy=False)
        self.wn = wp.array(self._n_aus, dtype=wp.int32, device=dev, copy=False)
        self._knick = None
        self._keim = np.zeros(m, dtype=np.int32)
        self.wkeim = wp.array(self._keim, dtype=wp.int32, device=dev, copy=False)
        self._start = None
        self.set_cos(cos_t)
        self._gpu = None

    def set_cos(self, cos_t):
        self._cos = np.ascontiguousarray(cos_t, dtype=np.float64)
        self.wcos = wp.array(self._cos, dtype=wp.float64, device=self.cpu, copy=False)
        self._gpu = None

    def wachse(self, typ, z, keim, tol):
        """Gebiet (aufsteigend sortierte Dreiecksnummern) des Keims für die Form (typ, z). Der Start ist einmal
        aufgezeichnet (`record_cmd`); je Aufruf werden nur Form, Marke, Keimzahl und Toleranz gesetzt – das Packen
        aller Argumente kostete sonst ~0,1 ms je Aufruf, mehr als die meisten Suchen."""
        keim = np.asarray(keim).ravel()
        self._marke += 1
        if self._marke >= 2**31 - 1:
            self._stempel[:] = 0
            self._marke = 1
        self._keim[:len(keim)] = keim
        if self._start is None:
            self._start = wp.launch(_wachse_kernel, dim=1, device=self.cpu, record_cmd=True,
                                    inputs=[_form(typ, z), self.wP, self.wT, self.wN, self.wC, self.wcos, self.wptr,
                                            self.widx, self.wfrei, self.wst, 0, self.wkeim, 0, wp.float64(tol),
                                            self.wsch, self.wn])
        st = self._start
        st.set_param_at_index(0, _form(typ, z))
        st.set_param_at_index(5, self.wcos)
        st.set_param_at_index(10, self._marke)
        st.set_param_at_index(12, len(keim))
        st.set_param_at_index(13, wp.float64(tol))
        st.launch()
        return np.sort(self._schlange[:int(self._n_aus[0])]).astype(np.int64)

    def paare(self, typen, Z8, g_idx, t_idx, tol):
        """Für Paare (Gebiet, Dreieck): mittlerer Eckenabstand e und Treffer ok; typen/Z8 je Gebiet (TYP_NR, Zeile
        aus `_zeilen8`)."""
        k = len(g_idx)
        e = np.empty(k)
        ok = np.empty(k, dtype=np.uint8)
        dev = self.cpu
        w = lambda a, d: wp.array(np.ascontiguousarray(a, dtype=np.int32 if d is wp.int32 else None), dtype=d,
                                  device=dev, copy=False)
        wp.launch(_paare_kernel, dim=k, device=dev,
                  inputs=[w(typen, wp.int32), wp.array(np.ascontiguousarray(Z8), dtype=wp.float64, device=dev,
                                                       copy=False),
                          w(g_idx, wp.int32), w(t_idx, wp.int32), self.wP, self.wT, self.wN, self.wC, self.wcos,
                          wp.float64(tol), wp.array(e, dtype=wp.float64, device=dev, copy=False),
                          wp.array(ok, dtype=wp.uint8, device=dev, copy=False)])
        return e, ok.view(bool)

    def ringe(self, insel, max_ring, max_tri, knick_max=60.0):
        """Insel + Ringe 1…k als (Dreiecke in Suchreihenfolge, Ende je Ring; −1 = Ring nicht erreicht)."""
        if self._knick is None:
            self._knick = np.ascontiguousarray(self.n.nb_knick, dtype=np.float64)
            self.wknick = wp.array(self._knick, dtype=wp.float64, device=self.cpu, copy=False)
            self._ende_ring = np.zeros(64, dtype=np.int32)
            self.wende = wp.array(self._ende_ring, dtype=wp.int32, device=self.cpu, copy=False)
        insel = np.asarray(insel).ravel()
        self._marke += 1
        if self._marke >= 2**31 - 1:
            self._stempel[:] = 0
            self._marke = 1
        self._keim[:len(insel)] = insel
        wp.launch(_ringe_kernel, dim=1, device=self.cpu,
                  inputs=[self.wptr, self.widx, self.wknick, self.wfrei, self.wst, self._marke, self.wkeim, len(insel),
                          max_ring, max_tri, wp.float64(knick_max), self.wsch, self.wende])
        return self._schlange, self._ende_ring[:max_ring + 1].copy()

    def _gpu_felder(self):
        if self._gpu is None:
            dev = "cuda:0"
            self._gpu = {k: wp.array(v, dtype=d, device=dev) for k, v, d in
                         (("P", self._P, wp.vec3d), ("T", self._T, wp.int32), ("N", self._N, wp.vec3d),
                          ("C", self._C, wp.vec3d), ("cos", self._cos, wp.float64))}
        return self._gpu

    def passt_stapel(self, typ, Z, tris, tol, geraet=None):
        """Treffer (K, M) als bool von K Formen (Zeilen von Z) gegen die Dreiecke tris."""
        K, M = len(Z), len(tris)
        if geraet is None:
            geraet = "cuda:0" if K * M >= _GPU_AB and wp.is_cuda_available() else self.cpu
        Z8 = _zeilen8(typ, Z)
        if geraet == self.cpu:
            felder = (self.wP, self.wT, self.wN, self.wC, self.wcos)
        else:
            g = self._gpu_felder()
            g["cos"].assign(self._cos)                       # cos_t kann sich am Platz ändern (Rauschschätzung)
            felder = (g["P"], g["T"], g["N"], g["C"], g["cos"])
        kopie = geraet != self.cpu
        wZ = wp.array(Z8, dtype=wp.float64, device=geraet, copy=kopie)
        wt = wp.array(np.ascontiguousarray(tris, dtype=np.int32), dtype=wp.int32, device=geraet, copy=kopie)
        aus = np.empty((K, M), dtype=np.uint8) if not kopie else None
        waus = (wp.array(aus, dtype=wp.uint8, device=geraet, copy=False) if not kopie
                else wp.empty((K, M), dtype=wp.uint8, device=geraet))
        wp.launch(_stapel_kernel, dim=(K, M), device=geraet,
                  inputs=[TYP_NR[typ], wZ, wt, *felder, wp.float64(tol), waus])
        return (aus if not kopie else waus.numpy()).view(bool)


def _zeilen8(typ, Z):
    """Formzeilen (K, ≤ 8) → (K, 8) für den Kernel; Kegel mit cos φ, sin φ statt φ (wie numpy gerechnet)."""
    Z = np.asarray(Z, dtype=np.float64)
    Z8 = np.zeros((len(Z), 8))
    Z8[:, :Z.shape[1]] = Z
    if typ == "CONE":
        Z8[:, 6], Z8[:, 7] = np.cos(Z[:, 6]), np.sin(Z[:, 6])
    return Z8


# ----------------------------------------------------------------------------------------------------------------
# Ausgleichsrechnung (Levenberg-Marquardt) als kompilierter Kernel (Z10)
#
# Treue Übertragung von MINPACK lmder (Moré, Garbow, Hillstrom 1980; Moré 1978, The Levenberg-Marquardt algorithm:
# implementation and theory) mit qrfac (QR mit Spaltenpivotisierung), lmpar, qrsolv und enorm – derselbe Ablauf wie
# scipy.optimize.leastsq (mode 1, diag aus den Spaltennormen der Jacobi-Matrix), nur ohne Python-Aufruf je Iteration:
# 98 % der Ausgleiche des Erkenners haben < 100 Punkte, dort kostete scipy ~55 µs je Iteration an Aufrufen (Doku 33 § Z10).
# Residuen und Jacobi-Matrizen wie die `verfeinere`-Methoden in stl_import.py (Achse über θ/φ):
#   1 Zylinder [θ, φ, cu, cv, r] (Achspunkt cu·u + cv·v), 2 Kugel [c, r], 3 Kegel [s, θ, φ, φK], 4 Torus [c, θ, φ, R, r].
# Speicher: Jacobi-Matrix spaltenweise (Spalte j ab j·ld), n-Vektoren in w ab Vielfachen von 8.
# ----------------------------------------------------------------------------------------------------------------
_X, _DIAG, _QTF, _WA1, _WA2, _WA3, _LW1, _LW2, _QW = 0, 8, 16, 24, 32, 40, 48, 56, 64

if wp is not None:
    @wp.func
    def _enorm(a: wp.array(dtype=wp.float64), o: int, n: int):
        null = wp.float64(0.0)
        eins = wp.float64(1.0)
        rdwarf = wp.float64(3.834e-20)
        agiant = wp.float64(1.304e19) / wp.float64(n)
        s1 = wp.float64(0.0)
        s2 = wp.float64(0.0)
        s3 = wp.float64(0.0)
        x1max = wp.float64(0.0)
        x3max = wp.float64(0.0)
        for i in range(n):
            xabs = wp.abs(a[o + i])
            if xabs > rdwarf and xabs < agiant:
                s2 = s2 + xabs * xabs
            elif xabs <= rdwarf:
                if xabs > x3max:
                    q = x3max / xabs
                    s3 = eins + s3 * q * q
                    x3max = xabs
                elif xabs != null:
                    q = xabs / x3max
                    s3 = s3 + q * q
            else:
                if xabs > x1max:
                    q = x1max / xabs
                    s1 = eins + s1 * q * q
                    x1max = xabs
                else:
                    q = xabs / x1max
                    s1 = s1 + q * q
        erg = x3max * wp.sqrt(s3)
        if s1 != null:
            erg = x1max * wp.sqrt(s1 + (s2 / x1max) / x1max)
        elif s2 != null:
            if s2 >= x3max:
                erg = wp.sqrt(s2 * (eins + (x3max / s2) * (x3max * s3)))
            else:
                erg = wp.sqrt(x3max * ((s2 / x3max) + (x3max * s3)))
        return erg

    @wp.func
    def _achse_w(th: wp.float64, ph: wp.float64):
        return wp.vec3d(wp.sin(th) * wp.cos(ph), wp.sin(th) * wp.sin(ph), wp.cos(th))

    @wp.func
    def _lm_f(typ: int, P: wp.array(dtype=wp.vec3d), m: int, hu: wp.vec3d, hv: wp.vec3d,
              w: wp.array(dtype=wp.float64), ox: int, out: wp.array(dtype=wp.float64), oo: int):
        if typ == 1:
            a = _achse_w(w[ox], w[ox + 1])
            c = w[ox + 2] * hu + w[ox + 3] * hv
            for i in range(m):
                q = P[i] - c
                rv = q - wp.dot(q, a) * a
                out[oo + i] = _laenge(rv) - w[ox + 4]
        elif typ == 2:
            c = wp.vec3d(w[ox], w[ox + 1], w[ox + 2])
            for i in range(m):
                out[oo + i] = _laenge(P[i] - c) - w[ox + 3]
        elif typ == 3:
            s = wp.vec3d(w[ox], w[ox + 1], w[ox + 2])
            a = _achse_w(w[ox + 3], w[ox + 4])
            cp = wp.cos(w[ox + 5])
            sp = wp.sin(w[ox + 5])
            for i in range(m):
                v = P[i] - s
                h = wp.dot(v, a)
                out[oo + i] = _laenge(v - h * a) * cp - h * sp
        else:
            c = wp.vec3d(w[ox], w[ox + 1], w[ox + 2])
            a = _achse_w(w[ox + 3], w[ox + 4])
            for i in range(m):
                q = P[i] - c
                h = wp.dot(q, a)
                dr = _laenge(q - h * a) - w[ox + 5]
                out[oo + i] = wp.sqrt(dr * dr + h * h) - w[ox + 6]

    @wp.func
    def _lm_j(typ: int, P: wp.array(dtype=wp.vec3d), m: int, hu: wp.vec3d, hv: wp.vec3d,
              w: wp.array(dtype=wp.float64), fj: wp.array(dtype=wp.float64), ld: int):
        winzig = wp.float64(1.0e-300)
        eins = wp.float64(1.0)
        if typ == 2:
            c = wp.vec3d(w[0], w[1], w[2])
            for i in range(m):
                q = P[i] - c
                nq = wp.max(_laenge(q), winzig)
                fj[i] = -q[0] / nq
                fj[ld + i] = -q[1] / nq
                fj[2 * ld + i] = -q[2] / nq
                fj[3 * ld + i] = -eins
            return
        o = int(0)
        if typ != 1:
            o = 3
        th = w[o]
        ph = w[o + 1]
        a = _achse_w(th, ph)
        d0 = wp.vec3d(wp.cos(th) * wp.cos(ph), wp.cos(th) * wp.sin(ph), -wp.sin(th))
        d1 = wp.vec3d(-wp.sin(th) * wp.sin(ph), wp.sin(th) * wp.cos(ph), wp.float64(0.0))
        if typ == 1:
            c = w[2] * hu + w[3] * hv
            for i in range(m):
                q = P[i] - c
                h = wp.dot(q, a)
                rv = q - h * a
                e = rv / wp.max(_laenge(rv), winzig)
                fj[i] = -h * wp.dot(e, d0)
                fj[ld + i] = -h * wp.dot(e, d1)
                fj[2 * ld + i] = -wp.dot(e, hu)
                fj[3 * ld + i] = -wp.dot(e, hv)
                fj[4 * ld + i] = -eins
        elif typ == 3:
            s = wp.vec3d(w[0], w[1], w[2])
            cp = wp.cos(w[5])
            sp = wp.sin(w[5])
            for i in range(m):
                v = P[i] - s
                h = wp.dot(v, a)
                rv = v - h * a
                r = _laenge(rv)
                e = rv / wp.max(r, winzig)
                gk = -(h * cp) * e - sp * v
                g = cp * e - sp * a
                fj[i] = -g[0]
                fj[ld + i] = -g[1]
                fj[2 * ld + i] = -g[2]
                fj[3 * ld + i] = wp.dot(gk, d0)
                fj[4 * ld + i] = wp.dot(gk, d1)
                fj[5 * ld + i] = -r * sp - h * cp
        else:
            c = wp.vec3d(w[0], w[1], w[2])
            for i in range(m):
                q = P[i] - c
                h = wp.dot(q, a)
                rv = q - h * a
                rho = _laenge(rv)
                dr = rho - w[5]
                ww = wp.sqrt(dr * dr + h * h)
                e = rv / wp.max(rho, winzig)
                wi = eins / wp.max(ww, winzig)
                gq = (dr * wi) * e + (h * wi) * a
                gk = (h * wi) * (q - dr * e)
                fj[i] = -gq[0]
                fj[ld + i] = -gq[1]
                fj[2 * ld + i] = -gq[2]
                fj[3 * ld + i] = wp.dot(gk, d0)
                fj[4 * ld + i] = wp.dot(gk, d1)
                fj[5 * ld + i] = -dr * wi
                fj[6 * ld + i] = -eins

    @wp.func
    def _qrfac(m: int, n: int, fj: wp.array(dtype=wp.float64), ld: int, ip: wp.array(dtype=wp.int32),
               w: wp.array(dtype=wp.float64)):
        """QR mit Spaltenpivotisierung (Householder); rdiag → WA1, acnorm → WA2, wa → WA3."""
        epsmch = wp.float64(2.220446049250313e-16)
        null = wp.float64(0.0)
        for j in range(n):
            acn = _enorm(fj, j * ld, m)
            w[_WA2 + j] = acn
            w[_WA1 + j] = acn
            w[_WA3 + j] = acn
            ip[j] = j
        for j in range(wp.min(m, n)):
            kmax = int(j)
            for k in range(j, n):
                if w[_WA1 + k] > w[_WA1 + kmax]:
                    kmax = k
            if kmax != j:
                for i in range(m):
                    t = fj[j * ld + i]
                    fj[j * ld + i] = fj[kmax * ld + i]
                    fj[kmax * ld + i] = t
                w[_WA1 + kmax] = w[_WA1 + j]
                w[_WA3 + kmax] = w[_WA3 + j]
                ki = ip[j]
                ip[j] = ip[kmax]
                ip[kmax] = ki
            ajnorm = _enorm(fj, j * ld + j, m - j)
            if ajnorm != null:
                if fj[j * ld + j] < null:
                    ajnorm = -ajnorm
                for i in range(j, m):
                    fj[j * ld + i] = fj[j * ld + i] / ajnorm
                fj[j * ld + j] = fj[j * ld + j] + wp.float64(1.0)
                for k in range(j + 1, n):
                    summe = wp.float64(0.0)
                    for i in range(j, m):
                        summe = summe + fj[j * ld + i] * fj[k * ld + i]
                    t = summe / fj[j * ld + j]
                    for i in range(j, m):
                        fj[k * ld + i] = fj[k * ld + i] - t * fj[j * ld + i]
                    if w[_WA1 + k] != null:
                        t2 = fj[k * ld + j] / w[_WA1 + k]
                        w[_WA1 + k] = w[_WA1 + k] * wp.sqrt(wp.max(null, wp.float64(1.0) - t2 * t2))
                        q = w[_WA1 + k] / w[_WA3 + k]
                        if wp.float64(0.05) * q * q <= epsmch:
                            w[_WA1 + k] = _enorm(fj, k * ld + j + 1, m - j - 1)
                            w[_WA3 + k] = w[_WA1 + k]
            w[_WA1 + j] = -ajnorm

    @wp.func
    def _qrsolv(n: int, fj: wp.array(dtype=wp.float64), ld: int, ip: wp.array(dtype=wp.int32),
                w: wp.array(dtype=wp.float64)):
        """diag → LW1, qtb → QTF, x → WA1, sdiag → WA2, wa → QW."""
        null = wp.float64(0.0)
        for j in range(n):
            for i in range(j, n):
                fj[j * ld + i] = fj[i * ld + j]
            w[_WA1 + j] = fj[j * ld + j]
            w[_QW + j] = w[_QTF + j]
        for j in range(n):
            l = ip[j]
            if w[_LW1 + l] != null:
                for k in range(j, n):
                    w[_WA2 + k] = null
                w[_WA2 + j] = w[_LW1 + l]
                qtbpj = wp.float64(0.0)
                for k in range(j, n):
                    if w[_WA2 + k] != null:
                        rkk = fj[k * ld + k]
                        sn = wp.float64(0.0)
                        cs = wp.float64(0.0)
                        if wp.abs(rkk) < wp.abs(w[_WA2 + k]):
                            cotan = rkk / w[_WA2 + k]
                            sn = wp.float64(0.5) / wp.sqrt(wp.float64(0.25) + wp.float64(0.25) * cotan * cotan)
                            cs = sn * cotan
                        else:
                            tn = w[_WA2 + k] / rkk
                            cs = wp.float64(0.5) / wp.sqrt(wp.float64(0.25) + wp.float64(0.25) * tn * tn)
                            sn = cs * tn
                        fj[k * ld + k] = cs * rkk + sn * w[_WA2 + k]
                        t = cs * w[_QW + k] + sn * qtbpj
                        qtbpj = -sn * w[_QW + k] + cs * qtbpj
                        w[_QW + k] = t
                        for i in range(k + 1, n):
                            t3 = cs * fj[k * ld + i] + sn * w[_WA2 + i]
                            w[_WA2 + i] = -sn * fj[k * ld + i] + cs * w[_WA2 + i]
                            fj[k * ld + i] = t3
            w[_WA2 + j] = fj[j * ld + j]
            fj[j * ld + j] = w[_WA1 + j]
        nsing = int(n)
        for j in range(n):
            if w[_WA2 + j] == null and nsing == n:
                nsing = j
            if nsing < n:
                w[_QW + j] = null
        for k in range(nsing):
            j = nsing - 1 - k
            summe = wp.float64(0.0)
            for i in range(j + 1, nsing):
                summe = summe + fj[j * ld + i] * w[_QW + i]
            w[_QW + j] = (w[_QW + j] - summe) / w[_WA2 + j]
        for j in range(n):
            w[_WA1 + ip[j]] = w[_QW + j]

    @wp.func
    def _lmpar(n: int, fj: wp.array(dtype=wp.float64), ld: int, ip: wp.array(dtype=wp.int32),
               w: wp.array(dtype=wp.float64), delta: wp.float64, par_ein: wp.float64):
        """Levenberg-Marquardt-Parameter; x → WA1, sdiag → WA2 (Hilfsfelder LW1, LW2). Rückgabe: par."""
        null = wp.float64(0.0)
        p1 = wp.float64(0.1)
        dwarf = wp.float64(2.2250738585072014e-308)
        par = par_ein
        nsing = int(n)
        for j in range(n):
            w[_LW1 + j] = w[_QTF + j]
            if fj[j * ld + j] == null and nsing == n:
                nsing = j
            if nsing < n:
                w[_LW1 + j] = null
        for k in range(nsing):
            j = nsing - 1 - k
            w[_LW1 + j] = w[_LW1 + j] / fj[j * ld + j]
            t = w[_LW1 + j]
            for i in range(j):
                w[_LW1 + i] = w[_LW1 + i] - fj[j * ld + i] * t
        for j in range(n):
            w[_WA1 + ip[j]] = w[_LW1 + j]
        for j in range(n):
            w[_LW2 + j] = w[_DIAG + j] * w[_WA1 + j]
        dxnorm = _enorm(w, _LW2, n)
        fp = dxnorm - delta
        erg = null
        if fp > p1 * delta:
            parl = wp.float64(0.0)
            if nsing >= n:
                for j in range(n):
                    l = ip[j]
                    w[_LW1 + j] = w[_DIAG + l] * (w[_LW2 + l] / dxnorm)
                for j in range(n):
                    summe = wp.float64(0.0)
                    for i in range(j):
                        summe = summe + fj[j * ld + i] * w[_LW1 + i]
                    w[_LW1 + j] = (w[_LW1 + j] - summe) / fj[j * ld + j]
                t1 = _enorm(w, _LW1, n)
                parl = ((fp / delta) / t1) / t1
            for j in range(n):
                summe = wp.float64(0.0)
                for i in range(j + 1):
                    summe = summe + fj[j * ld + i] * w[_QTF + i]
                w[_LW1 + j] = summe / w[_DIAG + ip[j]]
            gnorm = _enorm(w, _LW1, n)
            paru = gnorm / delta
            if paru == null:
                paru = dwarf / wp.min(delta, p1)
            par = wp.max(par, parl)
            par = wp.min(par, paru)
            if par == null:
                par = gnorm / dxnorm
            it = int(0)
            weiter = int(1)
            while weiter == 1:
                it += 1
                if par == null:
                    par = wp.max(dwarf, wp.float64(0.001) * paru)
                ts = wp.sqrt(par)
                for j in range(n):
                    w[_LW1 + j] = ts * w[_DIAG + j]
                _qrsolv(n, fj, ld, ip, w)
                for j in range(n):
                    w[_LW2 + j] = w[_DIAG + j] * w[_WA1 + j]
                dxnorm = _enorm(w, _LW2, n)
                fpalt = fp
                fp = dxnorm - delta
                if wp.abs(fp) <= p1 * delta or (parl == null and fp <= fpalt and fpalt < null) or it == 10:
                    weiter = 0
                else:
                    for j in range(n):
                        l = ip[j]
                        w[_LW1 + j] = w[_DIAG + l] * (w[_LW2 + l] / dxnorm)
                    for j in range(n):
                        w[_LW1 + j] = w[_LW1 + j] / w[_WA2 + j]
                        tj = w[_LW1 + j]
                        for i in range(j + 1, n):
                            w[_LW1 + i] = w[_LW1 + i] - fj[j * ld + i] * tj
                    t2 = _enorm(w, _LW1, n)
                    parc = ((fp / delta) / t2) / t2
                    if fp > null:
                        parl = wp.max(parl, par)
                    if fp < null:
                        paru = wp.min(paru, par)
                    par = wp.max(parl, par + parc)
            erg = par
        return erg

    @wp.kernel
    def _lm_kernel(typ: int, P: wp.array(dtype=wp.vec3d), m: int, n: int, hu: wp.vec3d, hv: wp.vec3d,
                   w: wp.array(dtype=wp.float64), fj: wp.array(dtype=wp.float64), fv: wp.array(dtype=wp.float64),
                   ip: wp.array(dtype=wp.int32), ld: int, maxfev: int, ftol: wp.float64, xtol: wp.float64,
                   gtol: wp.float64, factor: wp.float64, aus: wp.array(dtype=wp.int32)):
        epsmch = wp.float64(2.220446049250313e-16)
        null = wp.float64(0.0)
        info = int(0)
        _lm_f(typ, P, m, hu, hv, w, _X, fv, 0)
        nfev = int(1)
        fnorm = _enorm(fv, 0, m)
        par = wp.float64(0.0)
        it = int(1)
        delta = wp.float64(0.0)
        xnorm = wp.float64(0.0)
        gnorm = wp.float64(0.0)
        fertig = int(0)
        while fertig == 0:
            _lm_j(typ, P, m, hu, hv, w, fj, ld)
            _qrfac(m, n, fj, ld, ip, w)
            if it == 1:
                for j in range(n):
                    w[_DIAG + j] = w[_WA2 + j]
                    if w[_WA2 + j] == null:
                        w[_DIAG + j] = wp.float64(1.0)
                for j in range(n):
                    w[_WA3 + j] = w[_DIAG + j] * w[_X + j]
                xnorm = _enorm(w, _WA3, n)
                delta = factor * xnorm
                if delta == null:
                    delta = factor
            for i in range(m):
                fv[ld + i] = fv[i]
            for j in range(n):
                if fj[j * ld + j] != null:
                    summe = wp.float64(0.0)
                    for i in range(j, m):
                        summe = summe + fj[j * ld + i] * fv[ld + i]
                    t = -summe / fj[j * ld + j]
                    for i in range(j, m):
                        fv[ld + i] = fv[ld + i] + fj[j * ld + i] * t
                fj[j * ld + j] = w[_WA1 + j]
                w[_QTF + j] = fv[ld + j]
            gnorm = null
            if fnorm != null:
                for j in range(n):
                    l = ip[j]
                    if w[_WA2 + l] != null:
                        summe = wp.float64(0.0)
                        for i in range(j + 1):
                            summe = summe + fj[j * ld + i] * (w[_QTF + i] / fnorm)
                        gnorm = wp.max(gnorm, wp.abs(summe / w[_WA2 + l]))
            if gnorm <= gtol:
                info = 4
                fertig = 1
            else:
                for j in range(n):
                    w[_DIAG + j] = wp.max(w[_DIAG + j], w[_WA2 + j])
                innen = int(1)
                while innen == 1:
                    par = _lmpar(n, fj, ld, ip, w, delta, par)
                    for j in range(n):
                        w[_WA1 + j] = -w[_WA1 + j]
                        w[_WA2 + j] = w[_X + j] + w[_WA1 + j]
                        w[_WA3 + j] = w[_DIAG + j] * w[_WA1 + j]
                    pnorm = _enorm(w, _WA3, n)
                    if it == 1:
                        delta = wp.min(delta, pnorm)
                    _lm_f(typ, P, m, hu, hv, w, _WA2, fv, ld)
                    nfev += 1
                    fnorm1 = _enorm(fv, ld, m)
                    actred = wp.float64(-1.0)
                    if wp.float64(0.1) * fnorm1 < fnorm:
                        q = fnorm1 / fnorm
                        actred = wp.float64(1.0) - q * q
                    for j in range(n):
                        w[_WA3 + j] = null
                        tw = w[_WA1 + ip[j]]
                        for i in range(j + 1):
                            w[_WA3 + i] = w[_WA3 + i] + fj[j * ld + i] * tw
                    temp1 = _enorm(w, _WA3, n) / fnorm
                    temp2 = (wp.sqrt(par) * pnorm) / fnorm
                    prered = temp1 * temp1 + temp2 * temp2 / wp.float64(0.5)
                    dirder = -(temp1 * temp1 + temp2 * temp2)
                    ratio = wp.float64(0.0)
                    if prered != null:
                        ratio = actred / prered
                    if ratio <= wp.float64(0.25):
                        tt = wp.float64(0.5)
                        if actred < null:
                            tt = wp.float64(0.5) * dirder / (dirder + wp.float64(0.5) * actred)
                        if wp.float64(0.1) * fnorm1 >= fnorm or tt < wp.float64(0.1):
                            tt = wp.float64(0.1)
                        delta = tt * wp.min(delta, pnorm / wp.float64(0.1))
                        par = par / tt
                    elif par == null or ratio >= wp.float64(0.75):
                        delta = pnorm / wp.float64(0.5)
                        par = wp.float64(0.5) * par
                    if ratio >= wp.float64(1.0e-4):
                        for j in range(n):
                            w[_X + j] = w[_WA2 + j]
                            w[_WA2 + j] = w[_DIAG + j] * w[_X + j]
                        for i in range(m):
                            fv[i] = fv[ld + i]
                        xnorm = _enorm(w, _WA2, n)
                        fnorm = fnorm1
                        it += 1
                    klein = wp.abs(actred) <= ftol and prered <= ftol and wp.float64(0.5) * ratio <= wp.float64(1.0)
                    if klein:
                        info = 1
                    if delta <= xtol * xnorm:
                        info = 2
                    if klein and info == 2:
                        info = 3
                    if info == 0:
                        if nfev >= maxfev:
                            info = 5
                        if (wp.abs(actred) <= epsmch and prered <= epsmch
                                and wp.float64(0.5) * ratio <= wp.float64(1.0)):
                            info = 6
                        if delta <= epsmch * xnorm:
                            info = 7
                        if gnorm <= epsmch:
                            info = 8
                    if info != 0:
                        innen = 0
                        fertig = 1
                    elif ratio >= wp.float64(1.0e-4):
                        innen = 0
        aus[0] = info
        aus[1] = nfev


LM_TYP = {"CYLINDER": 1, "SPHERE": 2, "CONE": 3, "TORUS": 4}


class Ausgleich:
    """Levenberg-Marquardt (MINPACK lmder) für eine Form als Warp-Kernel auf der CPU. Felder werden wiederverwendet,
    der Start ist aufgezeichnet (je Aufruf werden nur Typ, Punktzahl, Hilfsachsen und Grenzen gesetzt)."""

    def __init__(self, ld=4096):
        self._groesse(ld)

    def _groesse(self, ld):
        self.ld = ld
        dev = "cpu"
        self._P = np.zeros((ld, 3))
        self._w = np.zeros(80)
        self._fj = np.zeros(8 * ld)
        self._fv = np.zeros(2 * ld)
        self._ip = np.zeros(8, dtype=np.int32)
        self._aus = np.zeros(2, dtype=np.int32)
        self.wP = wp.array(self._P, dtype=wp.vec3d, device=dev, copy=False)
        felder = [wp.array(a, dtype=d, device=dev, copy=False) for a, d in
                  ((self._w, wp.float64), (self._fj, wp.float64), (self._fv, wp.float64), (self._ip, wp.int32),
                   (self._aus, wp.int32))]
        null = wp.vec3d(0.0, 0.0, 0.0)
        self._felder = felder
        self._start = wp.launch(_lm_kernel, dim=1, device=dev, record_cmd=True,
                                inputs=[1, self.wP, 0, 0, null, null, *felder[:4], ld, 1, wp.float64(1e-8),
                                        wp.float64(1e-8), wp.float64(1e-8), wp.float64(100.0), felder[4]])

    def loese(self, typ, pts, x0, maxfev, hu=None, hv=None, ftol=1e-8, xtol=1e-8, gtol=1e-8, factor=100.0):
        """Parameter nach dem Ausgleich (wie leastsq(…)[0]); Rückgabe (x, info, nfev)."""
        m, n = len(pts), len(x0)
        if m > self.ld:
            self._groesse(int(2 ** np.ceil(np.log2(m))))
        self._P[:m] = pts
        self._w[:n] = x0
        st = self._start
        st.set_param_at_index(0, LM_TYP[typ])
        st.set_param_at_index(2, m)
        st.set_param_at_index(3, n)
        if hu is not None:
            st.set_param_at_index(4, wp.vec3d(*hu))
            st.set_param_at_index(5, wp.vec3d(*hv))
        st.set_param_at_index(11, int(maxfev))
        st.set_param_at_index(12, wp.float64(ftol))
        st.set_param_at_index(13, wp.float64(xtol))
        st.set_param_at_index(14, wp.float64(gtol))
        st.set_param_at_index(15, wp.float64(factor))
        st.launch()
        return self._w[:n].copy(), int(self._aus[0]), int(self._aus[1])


# ----------------------------------------------------------------------------------------------------------------
# Torus-Startwert (Z10): für viele Probe-Nebenradien r zugleich liegen die Punkte S = C − r·N beim Torus auf dem
# Seelenkreis → Ebene (kleinster Eigenvektor der 3×3-Streumatrix statt SVD der m×3-Matrix) und Kreis (lineare
# Ausgleichsrechnung, 3×3-Normalgleichungen wie `Torus._seele`). Ein Faden je r.
# ----------------------------------------------------------------------------------------------------------------
if wp is not None:
    @wp.func
    def _eigen3(A: wp.mat33d):
        """Symmetrische 3×3-Matrix: zyklisches Jacobi-Verfahren → (Eigenwerte als Diagonale von A, Eigenvektoren als
        Spalten von V)."""
        V = wp.identity(n=3, dtype=wp.float64)
        for _ in range(16):
            aus = A[0, 1] * A[0, 1] + A[0, 2] * A[0, 2] + A[1, 2] * A[1, 2]
            dia = A[0, 0] * A[0, 0] + A[1, 1] * A[1, 1] + A[2, 2] * A[2, 2]
            if aus > wp.float64(1.0e-36) * dia:
                for paar in range(3):
                    p = int(0)
                    q = int(1)
                    if paar == 1:
                        q = 2
                    elif paar == 2:
                        p = 1
                        q = 2
                    if A[p, q] != wp.float64(0.0):
                        theta = (A[q, q] - A[p, p]) / (wp.float64(2.0) * A[p, q])
                        t = wp.float64(1.0) / (wp.abs(theta) + wp.sqrt(theta * theta + wp.float64(1.0)))
                        if theta < wp.float64(0.0):
                            t = -t
                        c = wp.float64(1.0) / wp.sqrt(t * t + wp.float64(1.0))
                        s = t * c
                        J = wp.identity(n=3, dtype=wp.float64)
                        J[p, p] = c
                        J[q, q] = c
                        J[p, q] = s
                        J[q, p] = -s
                        A = wp.transpose(J) * A * J
                        V = V * J
        return A, V

    @wp.kernel
    def _seele_kernel(C: wp.array(dtype=wp.vec3d), N: wp.array(dtype=wp.vec3d), m: int,
                      rs: wp.array(dtype=wp.float64), res: wp.array(dtype=wp.float64),
                      cc: wp.array(dtype=wp.vec3d), aa: wp.array(dtype=wp.vec3d), RR: wp.array(dtype=wp.float64)):
        k = wp.tid()
        r = rs[k]
        mi = wp.vec3d(wp.float64(0.0), wp.float64(0.0), wp.float64(0.0))
        for i in range(m):
            mi = mi + (C[i] - r * N[i])
        mi = mi / wp.float64(m)
        S = wp.mat33d()
        for i in range(m):
            q = C[i] - r * N[i] - mi
            S = S + wp.outer(q, q)
        D, V = _eigen3(S)
        i0 = int(0)
        i2 = int(0)
        for j in range(1, 3):
            if D[j, j] < D[i0, i0]:
                i0 = j
            if D[j, j] > D[i2, i2]:
                i2 = j
        i1 = 3 - i0 - i2
        a = wp.vec3d(V[0, i0], V[1, i0], V[2, i0])
        u = wp.vec3d(V[0, i2], V[1, i2], V[2, i2])
        v = wp.vec3d(V[0, i1], V[1, i1], V[2, i1])
        M = wp.mat33d()
        b = wp.vec3d()
        for i in range(m):
            q = C[i] - r * N[i] - mi
            x = wp.dot(q, u)
            y = wp.dot(q, v)
            z = wp.vec3d(x, y, wp.float64(1.0))
            M = M + wp.outer(z, z)
            b = b - (x * x + y * y) * z
        M = M + wp.float64(1.0e-30) * wp.identity(n=3, dtype=wp.float64)
        sol = wp.inverse(M) * b
        cx = -sol[0] / wp.float64(2.0)
        cy = -sol[1] / wp.float64(2.0)
        R = wp.sqrt(wp.max(cx * cx + cy * cy - sol[2], wp.float64(0.0)))
        summe = wp.float64(0.0)
        for i in range(m):
            q = C[i] - r * N[i] - mi
            dx = wp.dot(q, u) - cx
            dy = wp.dot(q, v) - cy
            h = wp.dot(q, a)
            d = wp.sqrt(dx * dx + dy * dy) - R
            summe = summe + d * d + h * h
        res[k] = wp.sqrt(summe / wp.float64(m))
        cc[k] = mi + cx * u + cy * v
        aa[k] = a
        RR[k] = R


class Seele:
    """Torus-Startwert für viele Probe-Nebenradien (Warp-Kernel auf der CPU, Felder wiederverwendet)."""

    def __init__(self, ld=4096, kmax=128):
        self.ld, self.kmax = ld, kmax
        self._C = np.zeros((ld, 3))
        self._N = np.zeros((ld, 3))
        self._rs = np.zeros(kmax)
        self._res = np.zeros(kmax)
        self._cc = np.zeros((kmax, 3))
        self._aa = np.zeros((kmax, 3))
        self._RR = np.zeros(kmax)
        dev = "cpu"
        f = [wp.array(self._C, dtype=wp.vec3d, device=dev, copy=False),
             wp.array(self._N, dtype=wp.vec3d, device=dev, copy=False), 0,
             wp.array(self._rs, dtype=wp.float64, device=dev, copy=False),
             wp.array(self._res, dtype=wp.float64, device=dev, copy=False),
             wp.array(self._cc, dtype=wp.vec3d, device=dev, copy=False),
             wp.array(self._aa, dtype=wp.vec3d, device=dev, copy=False),
             wp.array(self._RR, dtype=wp.float64, device=dev, copy=False)]
        self._start = wp.launch(_seele_kernel, dim=kmax, device=dev, inputs=f, record_cmd=True)

    def rechne(self, ctr, nrm, rs):
        m, k = len(ctr), len(rs)
        if m > self.ld or k > self.kmax:
            self.__init__(max(self.ld, int(2 ** np.ceil(np.log2(m)))), max(self.kmax, k))
        self._C[:m] = ctr
        self._N[:m] = nrm
        self._rs[:k] = rs
        st = self._start
        st.set_param_at_index(2, m)
        st.set_dim(k)
        st.launch()
        return self._res[:k].copy(), self._cc[:k].copy(), self._aa[:k].copy(), self._RR[:k].copy()
