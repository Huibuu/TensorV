"""
Kanten zuerst (B-STL-2a, v4.3.0): Grenzen der erkannten Gebiete glätten, exakte Kantenkurven und Ecken für den B-Rep
des STL-Imports (Doku 20 § „Kanten zuerst“, Doku 33 § B-STL-2a).

Grundlage ist der Vorzeichenabstand s(x) der erkannten Formen (Ebene, Zylinder, Kugel, Kegel, Torus) mit dem Gradienten
∇s = `form.normale(x)`. Eine scharfe Kante zwischen zwei Formen ist die Menge {s₁ = 0, s₂ = 0}; ein Punkt wird mit
Gauß-Newton (kleinster Schritt, J = [∇s₁; ∇s₂]) auf sie gezogen, eine Ecke dreier Formen ist {s₁ = s₂ = s₃ = 0}.
Ein tangentialer Übergang (Verrundung) hat keinen gut bestimmten Schnitt; die Berührkurve folgt aus den Formparametern
(koaxial: Kreis, Ebene ⊥ Achse: Kreis, Ebene ∥ Achse: Gerade).
"""
import numpy as np

ECKE_SCHUB = 10.0               # tol: höchste Verschiebung eines Eckpunkts gegen den Netzpunkt
ECKE_TOL = 3.0                  # tol: so weit darf eine Gerade/ein Kreis am Eckpunkt vorbeilaufen (Toleranz der Ecke)
SCHARF_GRAD = 3.0               # Grad: Normalenwinkel der Formen an der Grenze, ab dem die Grenze als Knick gilt
ZACKE_GRAD = 20.0               # Grad: Umlenkung eines Polygonzugs, ab der ein Punkt als Zacke zählt


def vabstand(form, X):
    """Vorzeichenabstand der Punkte X (n×3) von der Form; Gradient = form.normale(X)."""
    X = np.atleast_2d(np.asarray(X, float))
    t = form.typ
    if t == "PLANE":
        return X @ form.n - form.d
    if t == "CYLINDER":
        return np.linalg.norm(form._rad(X), axis=1) - form.r
    if t == "SPHERE":
        return np.linalg.norm(X - form.c, axis=1) - form.r
    if t == "CONE":
        h, rv = form._hr(X)
        return np.linalg.norm(rv, axis=1) * np.cos(form.phi) - h * np.sin(form.phi)
    if t == "TORUS":
        h, _, rho = form._geo(X)
        return np.sqrt((rho - form.R) ** 2 + h * h) - form.r
    raise ValueError(t)


def projiziere(form, X, schritte=3):
    """Punkte X auf die Form ziehen (Fußpunkt; exakt nach einem Schritt außer beim Kegel)."""
    X = np.array(X, float)
    for _ in range(schritte):
        X = X - vabstand(form, X)[:, None] * form.normale(X)
    return X


def winkel(f1, f2, X):
    """Winkel (rad, 0 … π/2) zwischen den Flächennormalen zweier Formen an den Punkten X (Vorzeichen egal)."""
    c = np.abs(np.einsum("ij,ij->i", f1.normale(X), f2.normale(X)))
    return np.arccos(np.clip(c, 0.0, 1.0))


def auf_schnitt(f1, f2, X, schritte=20, tol=1e-12):
    """Punkte X mit Gauß-Newton (kleinster Schritt) auf die Schnittkurve {s₁ = s₂ = 0} ziehen.
    Rückgabe: (Punkte, konvergiert je Punkt). Bei (fast) tangentialen Formen schlecht bestimmt → nicht konvergiert."""
    X = np.array(X, float)
    ok = np.zeros(len(X), dtype=bool)
    for _ in range(schritte):
        r = np.stack([vabstand(f1, X), vabstand(f2, X)], axis=1)
        ok = np.abs(r).max(axis=1) <= tol
        if ok.all():
            break
        g1, g2 = f1.normale(X), f2.normale(X)
        a, b, c = np.einsum("ij,ij->i", g1, g1), np.einsum("ij,ij->i", g1, g2), np.einsum("ij,ij->i", g2, g2)
        det = a * c - b * b
        gut = det > 1e-10
        # (J Jᵀ)⁻¹ r, dann dx = −Jᵀ λ
        l1 = np.where(gut, (c * r[:, 0] - b * r[:, 1]) / np.where(gut, det, 1.0), 0.0)
        l2 = np.where(gut, (a * r[:, 1] - b * r[:, 0]) / np.where(gut, det, 1.0), 0.0)
        X = X - l1[:, None] * g1 - l2[:, None] * g2
    r = np.stack([vabstand(f1, X), vabstand(f2, X)], axis=1)
    return X, np.abs(r).max(axis=1) <= max(tol, 1e-9)


def grenzen_glaetten(netz, gebiete, label, tol, glatt=2.0, runden=12):
    """
    Dreiecke an der Grenze zweier Formgebiete dem Gebiet zuordnen, dessen Form sie besser trägt – nach der Normalen,
    nicht nach dem Abstand: an einem tangentialen Übergang (Verrundung an Ebene/Zylinder) liegen die Ecken der ersten
    Dreiecksreihen auf beiden Formen innerhalb tol (Abweichung quadratisch im Abstand zur Berührlinie), der Winkel
    zwischen Dreiecks- und Formnormale wächst dagegen linear. Kosten je Dreieck t und Gebiet L:
        Winkel(N_t, n_L(C_t)) in Grad + glatt · (Zahl der Nachbarn von t mit anderem Gebiet als L),
    zulässig nur, wenn alle drei Ecken ≤ tol auf der Form L liegen (das eigene Gebiet ist immer zulässig).
    Der Glattheitsterm macht die Grenze kurz und ruhig (Zähne der Dreieckstreppe gehen an die Seite mit mehr
    Nachbarn). Iteratives Umverteilen, je Runde gleichzeitig; Restflächen (OTHER) und Gebiete ohne Form bleiben.
    Rückgabe: (neues Label, Zahl der umgehängten Dreiecke).
    """
    T, P = netz.T, netz.P
    lab = np.asarray(label, dtype=np.int64).copy()
    kp = netz.kanten_paare
    mit_form = np.array([g["form"] is not None and g["typ"] != "OTHER" for g in gebiete] + [False])
    gew = np.ones(len(kp))
    grad = np.bincount(np.r_[kp[:, 0], kp[:, 1]], weights=np.r_[gew, gew], minlength=len(T))
    gesamt = np.zeros(len(T), dtype=bool)
    for _ in range(runden):
        a, b = lab[kp[:, 0]], lab[kp[:, 1]]
        m = (a != b) & mit_form[a] & mit_form[b]
        if not m.any():
            break
        # Kandidaten (Dreieck, Gebiet): eigenes Gebiet und die Gebiete der Nachbarn über eine Grenzkante
        t_k = np.r_[kp[m, 0], kp[m, 1]]
        l_k = np.r_[b[m], a[m]]
        t_e = np.unique(t_k)
        kand = np.unique(np.stack([np.r_[t_k, t_e], np.r_[l_k, lab[t_e]]], axis=1), axis=0)
        t_c, l_c = kand[:, 0], kand[:, 1]
        kosten = np.full(len(kand), np.inf)
        for L in np.unique(l_c):
            s = np.nonzero(l_c == L)[0]
            form = gebiete[L]["form"]
            tt = t_c[s]
            d = np.abs(vabstand(form, P[T[tt]].reshape(-1, 3))).reshape(-1, 3).max(axis=1)
            c = np.abs(np.einsum("ij,ij->i", form.normale(netz.C[tt]), netz.N[tt]))
            w = np.degrees(np.arccos(np.clip(c, 0.0, 1.0)))
            zul = (d <= tol) | (lab[tt] == L)
            kosten[s] = np.where(zul, w, np.inf)
        # Glattheit: Nachbarn mit anderem Gebiet als L
        basis = len(gebiete) + 1
        u, inv = np.unique(np.r_[kp[:, 0] * basis + lab[kp[:, 1]], kp[:, 1] * basis + lab[kp[:, 0]]],
                           return_inverse=True)
        n_ = np.bincount(inv, weights=np.r_[gew, gew])
        key = t_c * basis + l_c
        pos = np.minimum(np.searchsorted(u, key), len(u) - 1)
        n_gleich = np.where(u[pos] == key, n_[pos], 0.0)
        kosten = kosten + glatt * (grad[t_c] - n_gleich)
        # je Dreieck das günstigste Gebiet; nur wechseln, wenn echt günstiger als das eigene
        o = np.lexsort((kosten, t_c))
        t_o, l_o, k_o = t_c[o], l_c[o], kosten[o]
        erst = np.r_[True, t_o[1:] != t_o[:-1]]
        eig = {int(t): float(k) for t, l_, k in zip(t_c.tolist(), l_c.tolist(), kosten.tolist()) if lab[t] == l_}
        wechsel = [(t, l_) for t, l_, k in zip(t_o[erst].tolist(), l_o[erst].tolist(), k_o[erst].tolist())
                   if l_ != lab[t] and k < eig.get(t, np.inf) - 1e-9]
        if not wechsel:
            break
        tw = np.array([w_[0] for w_ in wechsel])
        lab[tw] = np.array([w_[1] for w_ in wechsel])
        gesamt[tw] = True
    lab = _ohne_splitter(netz, lab, np.asarray(label, dtype=np.int64))
    return lab, int((lab != np.asarray(label)).sum())


def streifen_aufloesen(netz, gebiete, label, tol, max_anteil=0.01):
    """
    Schmale Gebiete auflösen, deren Dreiecke vollständig von den Formen der Nachbargebiete getragen werden (alle Ecken
    ≤ tol): typisch ein Streifen einer großen Verrundung, der für sich innerhalb tol eben ist und als eigene „Ebene“
    erkannt wurde – seine Grenze zur Verrundung liegt dann mitten in der Rundung (Messhalterung fein, Doku 33 § B-STL-2a).
    Die Dreiecke werden von den Nachbarn her schichtweise vergeben, je Dreieck an das angrenzende Gebiet mit dem
    kleinsten Winkel zwischen Dreiecks- und Formnormale. Nur Gebiete unter `max_anteil` der Netzfläche; ein Gebiet,
    das nicht ganz vergeben werden kann, bleibt. Rückgabe: (neues Label, Zahl der aufgelösten Gebiete).
    """
    T, P = netz.T, netz.P
    lab = np.asarray(label, dtype=np.int64).copy()
    kp = netz.kanten_paare
    a_ges = float(netz.A.sum())
    mit_form = [g["form"] is not None and g["typ"] != "OTHER" for g in gebiete]
    flaeche = np.bincount(lab, weights=netz.A, minlength=len(gebiete))
    n_auf = 0
    a, b = lab[kp[:, 0]], lab[kp[:, 1]]
    m = a != b
    nachbarn = {}
    for x, y in zip(np.r_[a[m], b[m]].tolist(), np.r_[b[m], a[m]].tolist()):
        nachbarn.setdefault(x, set()).add(y)
    je = {}
    for t, L in enumerate(lab.tolist()):
        je.setdefault(L, []).append(t)
    for r in np.argsort(flaeche).tolist():
        if flaeche[r] <= 0 or flaeche[r] > max_anteil * a_ges or r not in je:
            continue
        tr = np.array(je[r])
        nb = sorted(x for x in nachbarn.get(r, ()) if x != r and mit_form[x])
        if not nb:
            continue
        # Kosten je (Dreieck, Nachbar): Normalenwinkel, ∞ wenn die Form das Dreieck nicht trägt
        V = P[T[tr]].reshape(-1, 3)
        kost = np.full((len(tr), len(nb)), np.inf)
        for j, L in enumerate(nb):
            f = gebiete[L]["form"]
            d = np.abs(vabstand(f, V)).reshape(-1, 3).max(axis=1)
            c = np.abs(np.einsum("ij,ij->i", f.normale(netz.C[tr]), netz.N[tr]))
            kost[:, j] = np.where(d <= tol, np.degrees(np.arccos(np.clip(c, 0.0, 1.0))), np.inf)
        if not np.isfinite(kost).any(axis=1).all():
            continue
        # schichtweise von den Nachbarn her vergeben
        pos = {int(t): k for k, t in enumerate(tr)}
        neu = lab.copy()
        offen = set(pos)
        while offen:
            schritt = {}
            for t in offen:
                nbt = netz.nb_idx[netz.nb_ptr[t]:netz.nb_ptr[t + 1]]
                ls = {int(neu[x]) for x in nbt if neu[x] != r}
                best = min(((kost[pos[t], nb.index(L)], L) for L in ls if L in nb), default=None)
                if best is not None and np.isfinite(best[0]):
                    schritt[t] = best[1]
            if not schritt:
                break
            for t, L in schritt.items():
                neu[t] = L
            offen -= set(schritt)
        if offen:
            continue
        for t in tr.tolist():
            je[int(neu[t])].append(t)
        del je[r]
        nr = nachbarn.pop(r, set())
        for L in nr:
            nachbarn[L] = (nachbarn.get(L, set()) | nr) - {L, r}
        lab = neu
        n_auf += 1
    return lab, n_auf


def _ohne_splitter(netz, lab, alt, runden=4):
    """Umgehängte Dreiecke, die ein Gebiet in getrennte Stücke zerlegen, zurückgeben: je Gebiet bleibt das größte
    zusammenhängende Stück, die geänderten Dreiecke der übrigen Stücke bekommen ihr altes Gebiet (ein abgetrenntes
    Stück würde sonst ein eigenes Kleingebiet – Messhalterung fein: Gebiete mit 1–2 Dreiecken 340 → 681)."""
    from .stl_import import _komponenten
    kp = netz.kanten_paare
    for _ in range(runden):
        comp = _komponenten(len(lab), kp[lab[kp[:, 0]] == lab[kp[:, 1]]])
        flaeche = np.bincount(comp, weights=netz.A)
        # größtes Stück je Gebiet
        o = np.lexsort((-flaeche[comp], lab))
        erst = np.r_[True, lab[o][1:] != lab[o][:-1]]
        groesst = np.full(int(lab.max()) + 2, -1)
        groesst[lab[o][erst]] = comp[o][erst]
        neben = comp != groesst[lab]
        zurueck = neben & (lab != alt)
        if not zurueck.any():
            break
        lab = lab.copy()
        lab[zurueck] = alt[zurueck]
    return lab


def _glatt(X, geschlossen, runden=12):
    """Kette geglättet (Taubin λ/μ: nimmt die Zacken, schrumpft gekrümmte Kanten nicht – reines Laplace zog z. B.
    kleine Kreise um 14 tol_d nach innen; Enden fest bzw. geschlossen umlaufend) – für `_entzacken` und den Rückgriff
    in `kette_kurve`."""
    S = np.array(X, float)
    for k in range(2 * runden):
        f = 0.5 if k % 2 == 0 else -0.53
        if geschlossen:
            Q = S[:-1]
            Q = Q + f * (0.5 * (np.roll(Q, 1, axis=0) + np.roll(Q, -1, axis=0)) - Q)
            S = np.vstack([Q, Q[:1]])
        else:
            S[1:-1] = S[1:-1] + f * (0.5 * (S[:-2] + S[2:]) - S[1:-1])
    return S


def ecke(formen, x0, schritte=12):
    """Eckpunkt mehrerer Formen (≥ 3) nahe x0: Gauß-Newton auf {sᵢ = 0} (kleinster Schritt, bei > 3 Formen
    Ausgleich). Rückgabe (Punkt, größter |sᵢ|, kleinster Singulärwert der Normalenmatrix – klein heißt: zwei Formen
    berühren sich tangential, der Punkt ist entlang der Berührlinie unbestimmt)."""
    x = np.array(x0, float)[None, :]
    sv = 0.0
    for _ in range(schritte):
        r = np.array([vabstand(f, x)[0] for f in formen])
        if np.abs(r).max() <= 1e-12:
            break
        J = np.vstack([f.normale(x)[0] for f in formen])
        dx = np.linalg.lstsq(J, -r, rcond=1e-8)[0]
        x = x + dx
        if np.linalg.norm(dx) < 1e-13:
            break
    J = np.vstack([f.normale(x)[0] for f in formen])
    sv = float(np.linalg.svd(J, compute_uv=False)[-1]) if len(formen) >= 3 else 0.0
    return x[0], float(max(abs(vabstand(f, x)[0]) for f in formen)), sv


# Vorrang der Form, auf der eine tangentiale Kante exakt liegt (Ebenen und Zylinder sind die Aufnahmeflächen)
VORRANG = {"PLANE": 0, "CYLINDER": 1, "CONE": 2, "SPHERE": 3, "TORUS": 4}


def _tangenten(X, geschlossen):
    """Einheitstangenten einer Punktkette (zentrale Differenzen)."""
    if geschlossen:
        d = np.roll(X, -1, axis=0) - np.roll(X, 1, axis=0)
        d[0] = d[-1] = X[1] - X[-2]
    else:
        d = np.gradient(X, axis=0)
    return d / np.maximum(np.linalg.norm(d, axis=1), 1e-300)[:, None]


def auf_beruehrung(fa, fb, X, geschlossen, schritte=12):
    """Punkte X auf die Berührlinie zweier tangential anschließender Formen ziehen: Punkt auf fa (s_a = 0), an dem die
    Normale von fb quer zur Kette keine Komponente hat (n_b · b = 0, b = Kettentangente × n_a) – dort sind die
    Normalen gleich, die Formen berühren sich. Newton in den Richtungen n_a und b (Ableitungen als Differenzen).
    Rückgabe (Punkte auf fa, konvergiert je Punkt)."""
    X = np.array(X, float)
    t = _tangenten(X, geschlossen)
    h = 1e-6 * max(1.0, float(np.abs(X).max()))

    def F(Y):
        na = fa.normale(Y)
        b = np.cross(t, na)
        b /= np.maximum(np.linalg.norm(b, axis=1), 1e-300)[:, None]
        return np.stack([vabstand(fa, Y), np.einsum("ij,ij->i", fb.normale(Y), b)], axis=1), na, b

    ok = np.zeros(len(X), dtype=bool)
    for _ in range(schritte):
        f0, na, b = F(X)
        ok = (np.abs(f0[:, 0]) <= 1e-10) & (np.abs(f0[:, 1]) <= 1e-9)
        if ok.all():
            break
        f1 = F(X + h * na)[0]
        f2 = F(X + h * b)[0]
        J = np.stack([(f1 - f0) / h, (f2 - f0) / h], axis=2)          # (n, 2 Gleichungen, 2 Richtungen)
        det = J[:, 0, 0] * J[:, 1, 1] - J[:, 0, 1] * J[:, 1, 0]
        gut = np.abs(det) > 1e-14
        dd = np.where(gut, det, 1.0)
        da = np.where(gut, -(J[:, 1, 1] * f0[:, 0] - J[:, 0, 1] * f0[:, 1]) / dd, -f0[:, 0])
        db = np.where(gut, -(-J[:, 1, 0] * f0[:, 0] + J[:, 0, 0] * f0[:, 1]) / dd, 0.0)
        X = X + da[:, None] * na + db[:, None] * b
    f0 = F(X)[0]
    return X, (np.abs(f0[:, 0]) <= 1e-9) & (np.abs(f0[:, 1]) <= 1e-7)


def _gerade(Y, tol):
    """Gerade durch die Kettenpunkte (Endpunkte, alle Punkte ≤ tol, Parameter monoton) → (p0, e, L) oder None."""
    d = Y[-1] - Y[0]
    L = float(np.linalg.norm(d))
    if L <= 0:
        return None
    e = d / L
    q = Y - Y[0]
    s = q @ e
    if np.linalg.norm(q - np.outer(s, e), axis=1).max() > tol or np.any(np.diff(s) <= 0):
        return None
    return Y[0].copy(), e, L


def _kreis(Y, tol, geschlossen):
    """Kreis durch die Kettenpunkte (Ausgleich in der Ausgleichsebene, alle Punkte ≤ tol, Winkel monoton, Schritt ≤
    60° wie `_kanten_geometrie`) → (m, nrm, x, r, Winkel je Punkt) oder None."""
    from .stl_import import _kreis2d, _einheit
    q = Y[:-1] if geschlossen else Y
    if len(q) < 3:
        return None
    c0 = q.mean(axis=0)
    _, sv, Vt = np.linalg.svd(q - c0, full_matrices=False)
    nrm = Vt[2]
    if sv[1] <= 0 or np.abs((q - c0) @ nrm).max() > tol:
        return None
    u, v = Vt[0], Vt[1]
    cx, cy, r = _kreis2d((q - c0) @ u, (q - c0) @ v)
    if not (np.isfinite(r) and r > 0):
        return None
    m = c0 + cx * u + cy * v
    # Mitte und Radius genauer: Kreis in der Ebene durch die Punkte (Ebene bleibt), Ausgleich gegen alle Punkte
    if np.abs(np.linalg.norm(q - m, axis=1) - r).max() > tol:
        return None
    x = _einheit(Y[0] - m - ((Y[0] - m) @ nrm) * nrm)
    y = np.cross(nrm, x)
    ang = np.unwrap(np.arctan2((Y - m) @ y, (Y - m) @ x))
    if ang[-1] < ang[0]:
        nrm, y, ang = -nrm, -y, -ang
    st = np.diff(ang)
    if not (np.all(st > 0) and np.all(st <= np.pi / 3)):
        return None
    if geschlossen and abs(ang[-1] - 2 * np.pi) > 1e-3:
        return None
    if not geschlossen and ang[-1] >= 2 * np.pi:
        return None
    return m, nrm, x, float(r), ang


def kurven_punkte(kurve, t):
    if kurve[0] == "linie":
        return kurve[1] + np.asarray(t)[:, None] * kurve[2]
    _, m, nrm, x, r = kurve[:5]
    y = np.cross(nrm, x)
    t = np.asarray(t)
    return m + r * (np.cos(t)[:, None] * x + np.sin(t)[:, None] * y)


def _parameter(kurve, X):
    """Parameter der Punkte X auf der Kurve (Fußpunkt; beim Kreis stetig abgewickelt)."""
    if kurve[0] == "linie":
        return (X - kurve[1]) @ kurve[2]
    _, m, nrm, x, r = kurve[:5]
    y = np.cross(nrm, x)
    return np.unwrap(np.arctan2((X - m) @ y, (X - m) @ x))


def kurven_abstand(kurve, X):
    """Abstand der Punkte X von der (unbegrenzten) Kurve."""
    if kurve[0] == "linie":
        q = X - kurve[1]
        return np.linalg.norm(q - np.outer(q @ kurve[2], kurve[2]), axis=1)
    _, m, nrm, x, r = kurve[:5]
    q = X - m
    h = q @ nrm
    rho = np.linalg.norm(q - np.outer(h, nrm), axis=1)
    return np.sqrt(h * h + (rho - r) ** 2)


def kette_kurve(fa, fb, X, geschlossen, tol, band):
    """
    Exakte Kurve für eine Grenzkette (Netzpunkte X von Knoten zu Knoten) zwischen den Formen fa, fb (fb = None: an
    Freiform/Rest, die Kante liegt dann auf fa).
      scharf (Normalenwinkel ≥ SCHARF_GRAD): Punkte auf die Schnittkurve (Gauß-Newton),
      tangential: Punkte auf die Berührlinie (auf der Form mit Vorrang, Ebene vor Zylinder …),
      an Freiform: Punkte auf fa.
    Durch die gezogenen Punkte Y Gerade oder Kreis (alle ≤ tol); sonst Polygonzug durch Y. Bedingungen: Y liegt höchstens
    `band` von der Kette entfernt (sonst gehört die Kette nicht zu dieser Kurve – Mischgebiet), die Kurve liegt
    zwischen den Punkten ≤ tol auf fa und auf fb (tangential: ≤ größter Spalt der Formen + tol).
    Rückgabe dict (art "linie"/"kreis"/"polygon", kurve, Y, art_grenze, spalt) oder None (Netzpunkte bleiben).
    """
    if fb is not None and VORRANG.get(fb.typ, 9) < VORRANG.get(fa.typ, 9):
        fa, fb = fb, fa
    if fb is None:
        grenze = "freiform"
        Y, ok = projiziere(fa, X), np.ones(len(X), dtype=bool)
    else:
        w = np.degrees(np.median(winkel(fa, fb, X)))
        if w >= SCHARF_GRAD:
            grenze = "scharf"
            Y, ok = auf_schnitt(fa, fb, X)
        else:
            grenze = "tangential"
            Y, ok = auf_beruehrung(fa, fb, X, geschlossen)
    gezogen = ok.all() and np.linalg.norm(Y - X, axis=1).max() <= band
    geglaettet = False
    if not gezogen and fb is not None and grenze == "tangential":
        # Berührlinie unbestimmt (zwei fast gleiche Formen, etwa Stücke derselben Freiformfläche): die Netzpunkte auf
        # die Form mit Vorrang ziehen, wenn sie dort auch auf der anderen Form liegen
        Y2 = projiziere(fa, X)
        if np.abs(vabstand(fb, Y2)).max() <= tol and np.linalg.norm(Y2 - X, axis=1).max() <= ECKE_SCHUB * tol:
            Y, gezogen = Y2, True
        elif len(X) >= 4:
            # Treppe zweier fast gleicher Formen (Torus/Torus, Zylinder/Torus unter 2°): die geglättete Kette auf die
            # Vorrangform, wenn sie die andere Form so gut trifft wie die Netzpunkte selbst (+ tol), höchstens 1,5
            # Netzkanten wandert und netto kaum Fläche verschiebt (Komplex fein: 23 Zickzack-Kanten blieben Netzpunkte)
            Y3 = projiziere(fa, _glatt(X, geschlossen))
            Y3[[0, -1]] = Y2[[0, -1]]
            ds = np.linalg.norm(np.diff(X, axis=0), axis=1)
            if np.abs(vabstand(fb, Y3)).max() <= np.abs(vabstand(fb, X)).max() + tol and \
                    np.linalg.norm(Y3 - X, axis=1).max() <= max(ECKE_SCHUB * tol, 1.5 * float(ds.mean())) and \
                    _nettoschub(X, Y3, fa, geschlossen) <= ECKE_TOL * tol:
                Y, gezogen, geglaettet = Y3, True, True
    if not gezogen:
        Y = X.copy()                       # nur der Rückgriff auf Gerade/Kreis durch die Netzpunkte bleibt
    if geschlossen:
        Y[-1] = Y[0]
    spalt = float(np.abs(vabstand(fb, Y)).max()) if fb is not None else 0.0
    grenzen = [(fa, tol)] + ([(fb, spalt + tol)] if fb is not None else [])

    def auf_formen(P):
        return all(float(np.abs(vabstand(f, P)).max()) <= g for f, g in grenzen)

    erg = {"grenze": grenze, "spalt": spalt, "Y": Y, "ersatz": None}
    # Kreis durch die Netzpunkte selbst (bisheriger Weg, `_kanten_geometrie`): Rückgriff, wenn der Kreis durch die
    # gezogenen Punkte den Ausgleich verfehlt oder an einer Ecke vorbeiläuft (tangential: Berührkreis etwas neben dem
    # Netzrand, die Ecke darf nicht so weit wandern)
    from .stl_import import _kanten_geometrie
    g = _kanten_geometrie(X, tol, geschlossen, [f for f, _ in grenzen]) if len(X) >= 3 else ("polygon",)
    if g[0] == "kreis":
        _, m, nrm, x, r, t_ende = g
        kurve = ("kreis", np.asarray(m, float), np.asarray(nrm, float), np.asarray(x, float), float(r))
        t = _parameter(kurve, X)
        t = t - t[0]
        if geschlossen:
            t[-1] = 2 * np.pi
        erg["ersatz"] = {"art": "kreis", "kurve": kurve, "t": t, "Y": X.copy()}
    elif g[0] == "linie" and len(X) > 2:
        L = float(np.linalg.norm(X[-1] - X[0]))
        e = (X[-1] - X[0]) / L
        erg["ersatz"] = {"art": "linie", "kurve": ("linie", X[0].copy(), e), "t": np.clip((X - X[0]) @ e, 0.0, L),
                         "Y": X.copy()}
    if not gezogen:
        if erg["ersatz"] is None:
            return None
        erg.update(erg["ersatz"])
        erg["ersatz"] = None
        return erg
    if not geschlossen and len(Y) >= 2:
        gr = _gerade(Y, tol)
        if gr is not None:
            p0, e, L = gr
            s = np.linspace(0.0, L, 9)
            if len(Y) == 2 or auf_formen(p0 + s[:, None] * e):
                erg.update(art="linie", kurve=("linie", p0, e), t=np.clip((Y - p0) @ e, 0.0, L))
                erg["t"][[0, -1]] = 0.0, L
                return erg
    kr = _kreis(Y, tol, geschlossen)
    if kr is not None:
        m, nrm, x, r, ang = kr
        kurve = ("kreis", m, nrm, x, r)
        tt = np.linspace(ang[0], ang[-1], max(9, 4 * len(Y)))
        if auf_formen(kurven_punkte(kurve, tt)):
            t = ang - ang[0]
            if geschlossen:
                t[-1] = 2 * np.pi
            erg.update(art="kreis", kurve=kurve, t=t)
            return erg
    if erg["ersatz"] is not None:
        erg.update(erg["ersatz"])
        erg["ersatz"] = None
        return erg
    # Polygonzug durch die gezogenen Punkte nur bei kleiner Verschiebung (sonst ändert er die Flächen der Nachbarn zu
    # stark – Komplex fein: 3 → 16 Gebiete aus Dreiecken); größere Abweichung: Netzpunkte bleiben
    if not geglaettet and np.linalg.norm(Y - X, axis=1).max() > ECKE_SCHUB * tol:
        return None
    erg.update(art="polygon", kurve=None, t=None)
    return erg


def _polygon_bereinigen(Y, tol):
    """Polygonzug ohne Rücksprünge: ein Zwischenpunkt entfällt, wenn er (fast) auf dem Vorgänger liegt oder der Zug an
    ihm umkehrt UND er höchstens tol neben der Strecke seiner Nachbarn liegt (gezogene Treppenpunkte, die auf der Kurve
    hin und her liegen). Echte Ecken einer Kette (grobe Netze: Umlenkung > 90° ohne Knoten) bleiben – ihr Löschen
    kostete einem Gebiet ein Viertel seines Flächeninhalts."""
    Y = list(Y)
    geaendert = True
    while geaendert and len(Y) > 2:
        geaendert = False
        for i in range(1, len(Y) - 1):
            a, b = Y[i] - Y[i - 1], Y[i + 1] - Y[i]
            if np.linalg.norm(a) < 1e-12 or np.linalg.norm(b) < 1e-12:
                del Y[i]
                geaendert = True
                break
            if a @ b < 0:
                d = Y[i + 1] - Y[i - 1]
                L2 = float(d @ d)
                q = Y[i] - Y[i - 1]
                abst = np.linalg.norm(q - (q @ d) / L2 * d) if L2 > 0 else np.linalg.norm(q)
                if abst <= tol:
                    del Y[i]
                    geaendert = True
                    break
    return np.array(Y)


def _auf_kante(k, Q):
    """Punkte Q auf die Kante k ziehen: scharf auf die Schnittkurve, sonst auf die Form mit Vorrang."""
    fs = k["formen"]
    if k["grenze"] == "scharf" and len(fs) == 2:
        Z, ok = auf_schnitt(fs[0], fs[1], Q)
        return np.where(ok[:, None], Z, Q)       # nicht konvergiert: Mitte bleibt (keine Einfügung)
    f = min(fs, key=lambda f_: VORRANG.get(f_.typ, 9))
    return projiziere(f, Q)


def _abstand_zug(x, Y):
    """Abstand des Punkts x vom Polygonzug Y."""
    A, d = Y[:-1], Y[1:] - Y[:-1]
    t = np.clip(((x - A) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300), 0.0, 1.0)
    return float(np.linalg.norm(A + t[:, None] * d - x, axis=1).min())


def _nettoschub(Y, Z, f, geschlossen):
    """Mittlere vorzeichenbehaftete Verschiebung quer zur Kante (∫δ ds / Länge), wenn der Zug Y punktweise nach Z
    wandert: so viel Fläche gibt die eine Nachbarfläche je Kantenlänge an die andere ab (Zacken heben sich auf)."""
    ds = np.linalg.norm(np.diff(Y, axis=0), axis=1)
    quer = np.cross(_tangenten(Z, geschlossen), f.normale(Z))
    delta = np.einsum("ij,ij->i", Z - Y, quer)
    return abs(float((0.5 * (delta[1:] + delta[:-1]) * ds).sum())) / max(float(ds.sum()), 1e-300)


def zacken_maske(Y, N):
    """Punkte eines Polygonzugs, an denen er abwechselnd nach links und rechts umlenkt (je ≥ ZACKE_GRAD, Seite bezogen auf
    die Normalen N je Punkt) – die Treppe der Netzdreiecke."""
    m = np.zeros(len(Y), dtype=bool)
    if len(Y) < 4:
        return m
    a, b = Y[1:-1] - Y[:-2], Y[2:] - Y[1:-1]
    cw = np.einsum("ij,ij->i", a, b) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-300)
    sg = np.sign(np.einsum("ij,ij->i", np.cross(a, b), N[1:-1]))
    stark = cw < np.cos(np.radians(ZACKE_GRAD))
    w = stark[:-1] & stark[1:] & (sg[:-1] != sg[1:])
    m[1:-2] |= w
    m[2:-1] |= w
    return m


def _entzacken(Y, k, geschlossen, tol):
    """Polygonzug ohne Treppe (Vorschlag des Nutzers: die Kante soll etwa eine Gerade bzw. ein Spline sein, kein Zickzack
    der Dreiecke): hat der Zug Zacken (`zacken_maske`), wird er geglättet (Taubin, Enden fest) und auf die Kante gezogen
    (`_auf_kante`). Angenommen, wenn er auf der Vorrangform ≤ tol und auf der anderen Form ≤ Spalt + tol liegt, höchstens
    1,5 mittlere Stücklängen vom Zug abweicht und den Nachbarn netto kaum Fläche verschiebt: die vorzeichenbehaftete
    Verschiebung quer zur Kante ∫δ ds je Länge ≤ ECKE_TOL · tol (Zacken wechseln die Seite, ihre Summe ist klein – die
    Grenze „Abweichung ≤ halbe Stücklänge“ lehnte bei Komplex fein 22 geglättete Kanten ab, die mit 0,0–0,7 tol auf
    beiden Formen lagen); sonst bleibt der Zug."""
    if len(Y) < 4:
        return Y
    f = min(k["formen"], key=lambda f_: VORRANG.get(f_.typ, 9))
    if not zacken_maske(Y, f.normale(Y)).any():
        return Y
    Z = _auf_kante(k, _glatt(Y, geschlossen))
    Z[0], Z[-1] = Y[0], Y[-1]
    ds = np.linalg.norm(np.diff(Y, axis=0), axis=1)
    if np.linalg.norm(Z - Y, axis=1).max() > max(ECKE_SCHUB * tol, 1.5 * float(ds.mean())):
        return Y
    if _nettoschub(Y, Z, f, geschlossen) > ECKE_TOL * tol:
        return Y
    for f_ in k["formen"]:
        if float(np.abs(vabstand(f_, Z)).max()) > (tol if f_ is f else k.get("spalt", 0.0) + tol):
            return Y
    return Z


def _verfeinern(Y, k, tol, stufen=4):
    """Polygonzug auf den Formen: Mitten der Stücke, deren auf die Kante gezogene Mitte mehr als tol von der Sehne
    abweicht, werden eingefügt (bis `stufen` Halbierungen) – die Kante liegt dann auch zwischen den Netzpunkten auf
    beiden Flächen (Sehnen eines Netzes gegen gekrümmte Flächen: bis 30 tol)."""
    if len(k["formen"]) != 2:
        return Y                # an Freiform: eingefügte Punkte lägen nur auf einer Fläche
    for _ in range(stufen):
        M = 0.5 * (Y[1:] + Y[:-1])
        Z = _auf_kante(k, M)
        d = Y[1:] - Y[:-1]
        L2 = np.maximum(np.einsum("ij,ij->i", d, d), 1e-300)
        s_ = np.einsum("ij,ij->i", Z - Y[:-1], d) / L2
        ab = np.linalg.norm(Z - M, axis=1)
        # nur echte Durchbiegung der Sehne: Fußpunkt zwischen den Enden, weniger als eine halbe Sehne daneben (sonst
        # sprang Newton auf einen anderen Ast der Schnittkurve – Komplex grob: 4 Flächen ungültig)
        neu = (ab > tol) & (ab < 0.25 * np.sqrt(L2)) & (s_ > 0.25) & (s_ < 0.75)
        # eingefügt wird nur, was auf beiden Formen liegt (tangential: auf die Vorrangform gezogen, die andere muss
        # ihn auch tragen – sonst machte die Einfügung 4 Flächen ungültig)
        neu &= np.all([np.abs(vabstand(f, Z)) <= tol for f in k["formen"]], axis=0)
        if not neu.any():
            break
        aus = [Y[0]]
        for j in range(len(M)):
            if neu[j]:
                aus.append(Z[j])
            aus.append(Y[j + 1])
        Y = np.array(aus)
    return Y


def _streng(t):
    """Parameter streng steigend (Knoten der Parameterkurven): Zwischenwerte, die nicht über dem Vorgänger bzw. unter
    dem Ende liegen, entfallen."""
    eps = 1e-9 * max(float(t[-1] - t[0]), 1e-300)
    aus = [t[0]]
    for x in t[1:-1]:
        if aus[-1] + eps < x < t[-1] - eps:
            aus.append(x)
    return np.array(aus + [t[-1]], float)


def _fusspunkt(kurve, p):
    """Nächster Punkt der Kurve (linie/kreis) zu p."""
    if kurve[0] == "linie":
        return kurve[1] + ((p - kurve[1]) @ kurve[2]) * kurve[2]
    _, m, nrm, x, r = kurve
    q = p - m
    q = q - (q @ nrm) * nrm
    n_ = np.linalg.norm(q)
    return m + r * (q / n_ if n_ > 0 else x)


class Kantenplan:
    """
    Kanten und Ecken des B-Rep vorab (B-STL-2a): je Grenzkette eine Kurve (Gerade/Kreis exakt auf den Formen, sonst
    Polygonzug durch die auf die Formen gezogenen Punkte, sonst die Netzpunkte), je Knoten ein Eckpunkt, in dem alle
    Kanten enden. Schnittstelle für den Flächenbau (B-STL-2b): `kurven[i]` (dict: art, kurve, Y, t, grenze, formen)
    und `ecken` (Netzpunkt → (Punkt, Toleranz)).
    """

    def __init__(self, P, ketten, formen, tol, verschiebbar, speicher=None, gesperrt=()):
        """ketten: [(Punktindizes, Gebiet links, rechts)]; formen: Gebiet → Form (Regelfläche) oder None (Freiform mit
        eigener Fläche); Gebiete, die in `formen` fehlen, sind Restdreiecke (Ebene durch ihre Netzpunkte – ihre Kanten
        bleiben, wo sie sind). verschiebbar: Gebiet → Fläche aus Formparametern (Ecken dürfen um mehr als tol wandern).
        gesperrt: Gebiete, deren Fläche mit geplanten Kanten scheiterte – ihre Kanten und Ecken bleiben in den
        Netzpunkten (zweite Stufe in `_koerper_aus_netz`, vor dem Bau aus Dreiecken)."""
        self.P, self.tol = P, tol
        self.gesperrt = set(gesperrt)
        self.speicher = {} if speicher is None else speicher     # Kurven je Kette über die Läufe des B-Rep
        self.kurven = [None] * len(ketten)
        self.ecken = {}
        self.n_typ = {"linie": 0, "kreis": 0, "polygon": 0, "netz": 0}
        an_knoten = {}
        for i, (idx, g, h) in enumerate(ketten):
            if g not in formen or h not in formen or g in self.gesperrt or h in self.gesperrt:
                continue
            fa, fb = formen[g], formen[h]
            if len(idx) < 2 or (fa is None and fb is None):
                continue
            X = P[idx]
            schl = (idx.tobytes(), id(fa), id(fb))
            if schl in self.speicher:
                k = self.speicher[schl]
                k = None if k is None else {x: (y.copy() if isinstance(y, np.ndarray) else y) for x, y in k.items()}
            else:
                band = max(5.0 * tol, float(np.median(np.linalg.norm(np.diff(X, axis=0), axis=1))))
                k = kette_kurve(fa if fa is not None else fb, fb if fa is not None else None, X, idx[0] == idx[-1],
                                tol, band)
                self.speicher[schl] = None if k is None else dict(k)
            if k is None:
                continue
            k["formen"] = [f for f in (fa, fb) if f is not None]
            self.kurven[i] = k
            if idx[0] != idx[-1]:
                for ende, v in ((0, int(idx[0])), (-1, int(idx[-1]))):
                    an_knoten.setdefault(v, []).append((i, ende))
        self._ecken(ketten, formen, verschiebbar, an_knoten)
        for i, (idx, g, h) in enumerate(ketten):
            self._abschluss(i, idx)

    def _ecken(self, ketten, formen, verschiebbar, an_knoten):
        P, tol = self.P, self.tol
        # alle Gebiete je Knoten (auch die der Ketten ohne Kurve)
        um = {}
        for idx, g, h in ketten:
            if idx[0] != idx[-1]:
                for v in (int(idx[0]), int(idx[-1])):
                    um.setdefault(v, set()).update((g, h))
        for v, enden in an_knoten.items():
            gebiete = um[v]
            fs = [formen[x] for x in gebiete if formen.get(x) is not None]
            kurven = [self.kurven[i]["kurve"] for i, _ in enden if self.kurven[i]["art"] in ("linie", "kreis")]
            kand = []
            if len(fs) >= 3 and len(fs) == len(gebiete) and kurven:
                schl = ("ecke", v) + tuple(sorted(id(f) for f in fs))
                if schl not in self.speicher:
                    self.speicher[schl] = ecke(fs, P[v])
                p, res, sv = self.speicher[schl]
                if res <= 1e-9 and sv >= np.sin(np.radians(SCHARF_GRAD)):
                    kand.append(p)
            kand += [_fusspunkt(k, P[v]) for k in kurven]
            if len(kurven) >= 2:
                # Punkt, der allen Kurven nahe liegt (Mittel der Fußpunkte, wiederholt): tangential zusammenlaufende
                # Kurven (Kegelstücke an einem Zylinder) treffen sich nicht in einem Newton-Eckpunkt
                p = P[v].copy()
                for _ in range(5):
                    p = np.mean([_fusspunkt(k, p) for k in kurven], axis=0)
                kand.append(p)
                # paarweise Schnittpunkte (abwechselnd auf beide Kurven ziehen)
                for a_ in range(len(kurven)):
                    for b_ in range(a_ + 1, len(kurven)):
                        p = P[v].copy()
                        for _ in range(8):
                            p = _fusspunkt(kurven[a_], _fusspunkt(kurven[b_], p))
                        kand.append(p)
            frei = all(verschiebbar.get(x, False) for x in gebiete)
            # so weit darf eine Ecke vom Netzpunkt wandern: höchstens ECKE_SCHUB · tol und 2 % der kürzesten anliegenden
            # Kette (bei Kleinstgebieten aus 2–6 Dreiecken änderte ein Schub um 10 tol den Flächeninhalt um > 5 %)
            kurz = min(float(np.linalg.norm(np.diff(P[ketten[i][0]], axis=0), axis=1).sum()) for i, _ in enden)
            band = min(ECKE_SCHUB * tol, 0.02 * kurz)
            # bester Eckpunkt: möglichst viele Kurven ≤ ECKE_TOL · tol, dann kleinste größte Lücke zu diesen
            def wert(p):
                d = np.array([float(kurven_abstand(k, p[None])[0]) for k in kurven])
                drin = d <= ECKE_TOL * tol
                return (-int(drin.sum()), float(d[drin].max()) if drin.any() else 0.0)
            best, best_w = P[v].copy(), wert(P[v])
            # an Restdreiecken (Ebene durch ihre drei Netzpunkte) bleibt die Ecke im Netzpunkt – schon ein Schub um tol
            # machte 14 Restdreiecke der direkten Schale ungültig (Komplex fein, Rückfall aufs Vernähen +4,5 s)
            rest = any(x not in formen or x in self.gesperrt for x in gebiete)
            for p in kand:
                if rest or np.linalg.norm(p - P[v]) > (band if frei else tol):
                    continue
                w_ = wert(p)
                if w_ < best_w:
                    best, best_w = p, w_
            # Kurven, die die Ecke nicht bis auf ECKE_TOL · tol treffen, werden Polygonzüge (enden dann genau in der
            # Ecke); die Toleranz der Ecke deckt die Lücke zu den übrigen Kurven
            luecke = 0.0
            for i, _ in enden:
                k = self.kurven[i]
                if k["art"] == "kreis":
                    # Geraden werden in `_abschluss` von Ecke zu Ecke gelegt und dort geprüft
                    d = float(kurven_abstand(k["kurve"], best[None])[0])
                    if d > ECKE_TOL * tol and k.get("ersatz") is not None and k["ersatz"]["art"] == "kreis":
                        d2 = float(kurven_abstand(k["ersatz"]["kurve"], best[None])[0])
                        if d2 <= ECKE_TOL * tol:
                            k.update(k["ersatz"])
                            k["ersatz"], d = None, d2
                    if d > ECKE_TOL * tol:
                        k["art"], k["kurve"] = "polygon", None
                    else:
                        luecke = max(luecke, d)
            self.ecken[v] = (best, max(tol, 1.01 * luecke))

    def _abschluss(self, i, idx):
        """Kurve auf ihre Ecken setzen: Parameter je Punkt, Anfang/Ende genau in den Eckpunkten."""
        k = self.kurven[i]
        if k is None:
            self.n_typ["netz"] += 1
            return
        geschlossen = idx[0] == idx[-1]
        Y = k["Y"].copy()
        X = self.P[idx]
        if geschlossen:
            pa = k["kurve"][1] + k["kurve"][4] * k["kurve"][3] if k["art"] == "kreis" else Y[0]
            self.ecken[int(idx[0])] = (pa, self.tol)
            pb = pa
        else:
            pa, pb = self.ecken[int(idx[0])][0], self.ecken[int(idx[-1])][0]
        Y[0], Y[-1] = pa, pb
        if k["art"] == "linie":
            L = float(np.linalg.norm(pb - pa))
            if L <= 0:
                k["art"] = "polygon"
            else:
                e = (pb - pa) / L
                t = np.maximum.accumulate(np.clip((Y - pa) @ e, 0.0, L))
                t[0], t[-1] = 0.0, L
                k["kurve"], k["t"] = ("linie", pa, e), _streng(t)
                # Strecke Ecke → Ecke muss die gezogenen Punkte und die Formen treffen
                M = pa + np.linspace(0.0, L, 9)[:, None] * e
                tol = self.tol
                # eine einzelne Netzkante bleibt Strecke (gleiche Geometrie wie ein Polygonzug aus einem Stück)
                if len(Y) > 2 and (float(kurven_abstand(k["kurve"], Y).max()) > ECKE_TOL * tol or
                                   any(float(np.abs(vabstand(f, M)).max()) > ECKE_TOL * tol for f in k["formen"])):
                    k["art"] = "polygon"
        if k["art"] == "kreis":
            _, m, nrm, x, r = k["kurve"]
            xa = pa - m - ((pa - m) @ nrm) * nrm
            kurve = ("kreis", m, nrm, xa / np.linalg.norm(xa), r)
            t = _parameter(kurve, Y)
            t = t - t[0]
            if geschlossen:
                t[-1] = 2 * np.pi
            else:
                tb = float(t[-1]) % (2 * np.pi)
                t = np.maximum.accumulate(np.clip(t, 0.0, tb))
                t[0], t[-1] = 0.0, tb
                # Bogen von Ecke zu Ecke muss so lang sein wie der Bogen durch die Kettenpunkte (eine Ecke knapp vor
                # dem Anfang ergäbe sonst fast den ganzen Kreis)
                spanne = float(k["t"][-1])
                if abs(tb - spanne) > max(0.05, 0.1 * spanne):
                    k["art"] = "polygon"
            if k["art"] == "kreis":
                # Lücke Ecke ↔ Kurve als Toleranz der Ecke (≤ ECKE_TOL · tol nach `_ecken`)
                for v, p, tt in ((int(idx[0]), pa, 0.0), (int(idx[-1]), pb, float(t[-1]))):
                    gap = float(np.linalg.norm(kurven_punkte(kurve, [tt])[0] - p))
                    self.ecken[v] = (self.ecken[v][0], max(self.ecken[v][1], 1.01 * gap))
                k["kurve"], k["t"] = kurve, _streng(t)
        if k["art"] == "polygon":
            k["schub"] = float(np.linalg.norm(Y - X, axis=1).max())
            Y = _entzacken(_polygon_bereinigen(Y, self.tol), k, geschlossen, self.tol)
            if len(Y) == len(X):
                k["schub"] = max(k["schub"], float(np.linalg.norm(Y - X, axis=1).max()))
            else:
                k["schub"] = max(k["schub"], max(_abstand_zug(x, Y) for x in X))
            Y = _verfeinern(Y, k, self.tol)
            k["kurve"], k["t"] = None, None
        else:
            k["schub"] = float(kurven_abstand(k["kurve"], X).max())
        k["Y"] = Y
        self.n_typ[k["art"]] += 1
