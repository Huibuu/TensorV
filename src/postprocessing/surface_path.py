"""
Pfad entlang der Oberfläche (ab v3.16.0, Wunsch Nutzer): bis v3.15.1 lief der Pfad als gerade Strecke durch das
Material – bei Formen mit Löchern (Topologie) teils durch Luft, die Linie sprang zwischen verformt (im Material) und
unverformt (außerhalb). Jetzt folgt der Pfad der Ergebnisfläche zwischen den beiden Klickpunkten:

1. kürzester Weg über die Kanten des Flächennetzes (Dijkstra; doppelte Punkte an Flächengrenzen werden verschweißt),
2. gleichmäßig nachgetastet und einige Male geglättet (Mittel der Nachbarn) mit Rückprojektion auf die Fläche –
   entfernt das Zickzack der Netzkanten, der Pfad bleibt auf der Fläche,
3. je Pfadpunkt Dreieck und baryzentrische Gewichte: damit liegen Linie (in jeder Verformung) und Werte (Knotenfelder
   der Fläche, wie angezeigt) exakt auf der Fläche.

Liegen die beiden Punkte auf nicht verbundenen Flächenstücken, gibt es keinen Weg über die Fläche (ValueError).
"""
import numpy as np


def _triangles(surf):
    """Dreiecke (k×3, Punktnummern der Fläche) – Vielecke werden als Fächer zerlegt, Punkte bleiben gleich."""
    faces = np.asarray(surf.faces, dtype=np.int64)
    if faces.size == 0:
        return np.zeros((0, 3), dtype=np.int64)
    tri = []
    i = 0
    n = faces.size
    # schneller Weg für reine Dreiecks- bzw. Vierecksnetze
    if n % 4 == 0 and np.all(faces[::4] == 3):
        return faces.reshape(-1, 4)[:, 1:].copy()
    if n % 5 == 0 and np.all(faces[::5] == 4):
        q = faces.reshape(-1, 5)[:, 1:]
        return np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
    while i < n:
        k = int(faces[i])
        ids = faces[i + 1:i + 1 + k]
        for j in range(1, k - 1):
            tri.append((ids[0], ids[j], ids[j + 1]))
        i += k + 1
    return np.asarray(tri, dtype=np.int64).reshape(-1, 3)


class SurfacePath:
    """Pfad auf einer Dreiecksfläche: Punkte (unverformt), Weg, Dreieck und Gewichte je Punkt."""

    def __init__(self, tri, cell, bary, points, s):
        self.tri = tri                  # Dreiecke der Fläche (Punktnummern)
        self.cell = cell                # Dreieck je Pfadpunkt
        self.bary = bary                # baryzentrische Gewichte je Pfadpunkt (n×3)
        self.points = points            # Pfadpunkte in der Lage, in der der Pfad berechnet wurde (unverformt)
        self.s = s                      # Weg in mm

    def at(self, values):
        """Knotenwerte der Fläche (n_punkte oder n_punkte×k) an den Pfadpunkten."""
        v = np.asarray(values, dtype=np.float64)
        ids = self.tri[self.cell]
        if v.ndim == 1:
            return np.einsum("ij,ij->i", v[ids], self.bary)
        return np.einsum("ijk,ij->ik", v[ids], self.bary)


def _closest_on_triangles(P, A, B, C):
    """Nächster Punkt je Zeile auf dem Dreieck (A, B, C) zu P (alles n×3) → (Punkt, baryzentrische Gewichte)."""
    ab, ac, ap = B - A, C - A, P - A
    d00 = np.einsum("ij,ij->i", ab, ab)
    d01 = np.einsum("ij,ij->i", ab, ac)
    d11 = np.einsum("ij,ij->i", ac, ac)
    d20 = np.einsum("ij,ij->i", ap, ab)
    d21 = np.einsum("ij,ij->i", ap, ac)
    den = d00 * d11 - d01 * d01
    den = np.where(np.abs(den) < 1e-300, 1e-300, den)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    u = 1.0 - v - w
    bary = np.stack([u, v, w], axis=1)
    inside = np.all(bary >= 0.0, axis=1)
    if not inside.all():                                  # außerhalb: nächster Punkt auf den drei Kanten
        out = ~inside
        best_d = np.full(out.sum(), np.inf)
        best_b = np.zeros((out.sum(), 3))
        Po = P[out]
        corners = (A[out], B[out], C[out])
        for a_, b_ in ((0, 1), (1, 2), (2, 0)):
            X0, X1 = corners[a_], corners[b_]
            e = X1 - X0
            ee = np.einsum("ij,ij->i", e, e)
            t = np.clip(np.einsum("ij,ij->i", Po - X0, e) / np.where(ee > 0, ee, 1.0), 0.0, 1.0)
            Q = X0 + t[:, None] * e
            d = np.einsum("ij,ij->i", Po - Q, Po - Q)
            better = d < best_d
            best_d[better] = d[better]
            bb = np.zeros((better.sum(), 3))
            bb[:, a_] = 1.0 - t[better]
            bb[:, b_] = t[better]
            best_b[better] = bb
        bary[out] = best_b
    Q = bary[:, :1] * A + bary[:, 1:2] * B + bary[:, 2:] * C
    return Q, bary


class SurfaceProjector:
    """Projektion beliebiger Punkte auf die Dreiecksfläche (nächster Punkt): Kandidaten-Dreiecke über einen KD-Baum der
    Dreiecksmitten, exakt nächster Punkt je Kandidat."""

    def __init__(self, points, tri, k=16):
        from scipy.spatial import cKDTree
        self.X = np.asarray(points, dtype=np.float64)
        endlich = np.isfinite(self.X).all(axis=1)
        if not endlich.all():                      # MS1: Dreiecke mit NaN/inf-Punkten nie in den Suchbaum (cKDTree: „data must be finite“)
            tri = tri[endlich[tri].all(axis=1)]
            if len(tri) == 0:
                raise ValueError("an dieser Stelle liegt kein Ergebnis (die Fläche enthält nur ungültige Punkte)")
        self.tri = tri
        self.cent = self.X[tri].mean(axis=1)
        self.tree = cKDTree(self.cent)
        self.k = int(min(k, len(tri)))

    def project(self, P):
        P = np.atleast_2d(np.asarray(P, dtype=np.float64))
        _, cand = self.tree.query(P, k=self.k)
        cand = np.asarray(cand).reshape(len(P), -1)
        best_d = np.full(len(P), np.inf)
        best_c = np.zeros(len(P), dtype=np.int64)
        best_q = np.zeros_like(P)
        best_b = np.zeros((len(P), 3))
        for j in range(cand.shape[1]):
            c = cand[:, j]
            t = self.tri[c]
            Q, b = _closest_on_triangles(P, self.X[t[:, 0]], self.X[t[:, 1]], self.X[t[:, 2]])
            d = np.einsum("ij,ij->i", P - Q, P - Q)
            better = d < best_d
            best_d[better], best_c[better], best_q[better], best_b[better] = d[better], c[better], Q[better], b[better]
        return best_q, best_c, best_b


def _resample(P, n):
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    if s[-1] <= 0:
        return np.repeat(P[:1], n, axis=0)
    t = np.linspace(0.0, s[-1], n)
    return np.stack([np.interp(t, s, P[:, k]) for k in range(3)], axis=1)


def _glaetten(proj, P, n, smooth, diag):
    """Linie P glätten und straffen, auf der Fläche bleiben: grob → fein (die Glättung wirkt nur über wenige Nachbarn, auf dem
    groben Raster straffen wenige Schritte die ganze Linie). Ein Schritt, dessen Rückprojektion weiter als ein Punktabstand
    springt (z. B. auf die andere Seite einer dünnen Wand), entfällt. Endpunkte bleiben."""
    levels = [m for m in (n // 8, n // 4, n // 2) if m >= 8] + [n]
    for m in levels:
        P = _resample(P, m)
        h = float(np.linalg.norm(P[-1] - P[0])) / max(m - 1, 1)
        for _ in range(int(smooth)):
            S = 0.5 * P[1:-1] + 0.25 * (P[:-2] + P[2:])
            Q = proj.project(S)[0]
            ok = np.linalg.norm(Q - S, axis=1) <= max(h, 1e-9 * diag)
            P[1:-1][ok] = Q[ok]
            P = _resample(P, m)
    return P


def _geodaete(X, tri, rep, q0, c0, b0, q1, c1, b1):
    """Kürzester Weg auf der Dreiecksfläche von q0 (Dreieck c0, Gewichte b0) nach q1 (Dreieck c1, Gewichte b1) als Folge von
    Flächenpunkten (Anfang, Kantenschnitte und Netzecken, Ende), jeder Abschnitt liegt in einem Dreieck – die Länge ist
    die Weglänge auf der Fläche. Verfahren: Dijkstra über die Kantenmitten gibt den Dreiecksstreifen, darin der exakte
    kürzeste Weg im abgewickelten Streifen (Trichter-Verfahren). Kein Zickzack der Netzkanten, kein Umweg über Netzecken.
    Löst ValueError, wenn kein Streifen existiert oder der Streifen entartet."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    T = rep[tri]
    m = len(T)
    nv = int(T.max()) + 1
    if c0 == c1:
        return np.vstack([q0, q1])
    kanten = np.sort(np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], axis=1).reshape(-1, 2), axis=1)   # Zeile 3·t + k
    schluessel = kanten[:, 0].astype(np.int64) * nv + kanten[:, 1]
    uniq, inv, cnt = np.unique(schluessel, return_inverse=True, return_counts=True)
    ne = len(uniq)
    inv = inv.reshape(-1)
    o = np.argsort(inv, kind="stable")
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    tri_a = np.full(ne, -1, dtype=np.int64)
    tri_b = np.full(ne, -1, dtype=np.int64)
    gut = cnt >= 2
    tri_a[gut] = o[start[gut]] // 3
    tri_b[gut] = o[start[gut] + 1] // 3
    eu0, eu1 = uniq // nv, uniq % nv
    mitte = 0.5 * (X[eu0] + X[eu1])
    kt = inv.reshape(m, 3)                                   # Kantennummer der drei Kanten je Dreieck
    zeilen, spalten, gew = [], [], []
    for a_, b_ in ((0, 1), (1, 2), (2, 0)):
        ga, gb = kt[:, a_], kt[:, b_]
        ok = gut[ga] & gut[gb]
        zeilen.append(ga[ok])
        spalten.append(gb[ok])
        gew.append(np.linalg.norm(mitte[ga[ok]] - mitte[gb[ok]], axis=1) + 1e-12)
    for knoten, q, c in ((ne, q0, c0), (ne + 1, q1, c1)):
        g = kt[c][gut[kt[c]]]
        zeilen.append(np.full(len(g), knoten))
        spalten.append(g)
        gew.append(np.linalg.norm(mitte[g] - q, axis=1) + 1e-12)
    z, s_, w_ = np.concatenate(zeilen), np.concatenate(spalten), np.concatenate(gew)
    G = coo_matrix((np.concatenate([w_, w_]), (np.concatenate([z, s_]), np.concatenate([s_, z]))), shape=(ne + 2, ne + 2)).tocsr()
    dist, pred = dijkstra(G, directed=False, indices=ne, return_predecessors=True)
    if not np.isfinite(dist[ne + 1]):
        raise ValueError("kein Dreiecksstreifen zwischen den Punkten")
    kette = [ne + 1]
    while kette[-1] != ne:
        kette.append(int(pred[kette[-1]]))
    kanten_folge = kette[::-1][1:-1]
    if not kanten_folge:
        raise ValueError("kein Kantenübergang")
    # Dreiecksfolge entlang der Kanten
    folge = [int(c0)]
    for g in kanten_folge:
        a_, b_ = int(tri_a[g]), int(tri_b[g])
        cur = folge[-1]
        if cur == a_:
            folge.append(b_)
        elif cur == b_:
            folge.append(a_)
        else:
            raise ValueError("Streifen nicht zusammenhängend")
    if folge[-1] != int(c1):
        raise ValueError("Streifen endet nicht im Zieldreieck")

    def cross2(u, v):
        return u[0] * v[1] - u[1] * v[0]

    # Abwickeln: Lage der Ecken je Dreieck in der Ebene
    v0, v1, v2 = (int(i) for i in T[c0])
    d01, d02, d12 = (float(np.linalg.norm(X[a] - X[b])) for a, b in ((v0, v1), (v0, v2), (v1, v2)))
    if d01 <= 0:
        raise ValueError("entartetes Dreieck")
    x2 = (d01 ** 2 + d02 ** 2 - d12 ** 2) / (2.0 * d01)
    lage = {v0: np.zeros(2), v1: np.array([d01, 0.0]), v2: np.array([x2, np.sqrt(max(d02 ** 2 - x2 ** 2, 0.0))])}
    lagen = [dict(lage)]
    portale = []                                              # (links_id, rechts_id, links_xy, rechts_xy)
    for j, g in enumerate(kanten_folge):
        a, b = int(eu0[g]), int(eu1[g])
        cur, nxt = folge[j], folge[j + 1]
        spitze = [int(v) for v in T[cur] if int(v) != a and int(v) != b]
        neu = [int(v) for v in T[nxt] if int(v) != a and int(v) != b]
        if len(spitze) != 1 or len(neu) != 1:
            raise ValueError("entartetes Dreieck im Streifen")
        la = lagen[-1]
        pa, pb, ps = la[a], la[b], la[spitze[0]]
        L = float(np.linalg.norm(pb - pa))
        if L <= 0:
            raise ValueError("entartete Kante")
        u = (pb - pa) / L
        nl = np.array([-u[1], u[0]])
        da, db = float(np.linalg.norm(X[neu[0]] - X[a])), float(np.linalg.norm(X[neu[0]] - X[b]))
        xx = (da ** 2 - db ** 2 + L ** 2) / (2.0 * L)
        yy = np.sqrt(max(da ** 2 - xx ** 2, 0.0))
        seite = 1.0 if cross2(u, ps - pa) > 0 else -1.0
        pn = pa + xx * u - seite * yy * nl
        lagen.append({a: pa, b: pb, neu[0]: pn})
        d = 0.5 * (pa + pb) - ps
        if cross2(d, pa - 0.5 * (pa + pb)) > 0:               # a links der Laufrichtung
            portale.append((a, b, pa, pb))
        else:
            portale.append((b, a, pb, pa))
    lage_c0, lage_c1 = lagen[0], lagen[-1]
    P_start = sum(float(b0[k]) * lage_c0[int(T[c0][k])] for k in range(3))
    P_ende = sum(float(b1[k]) * lage_c1[int(T[c1][k])] for k in range(3))
    # Trichter-Verfahren
    links = [P_start] + [p[2] for p in portale] + [P_ende]
    rechts = [P_start] + [p[3] for p in portale] + [P_ende]
    n_p = len(links)
    pfad = [(0, -1)]                                           # (Portalnummer, Eckennummer oder -1)
    apex, L_, R_ = P_start, P_start, P_start
    ia = il = ir = 0
    i = 1
    schutz = 0
    while i < n_p:
        schutz += 1
        if schutz > 20 * n_p + 100:
            raise ValueError("Trichter terminiert nicht")
        gl, gr = links[i], rechts[i]
        if cross2(R_ - apex, gr - apex) >= 0.0:
            if np.allclose(apex, R_) or cross2(L_ - apex, gr - apex) < 0.0:
                R_, ir = gr, i
            else:
                pfad.append((il, portale[il - 1][0] if il - 1 < len(portale) else -1))
                apex, ia = L_, il
                L_ = R_ = apex
                il = ir = ia
                i = ia + 1
                continue
        if cross2(L_ - apex, gl - apex) <= 0.0:
            if np.allclose(apex, L_) or cross2(R_ - apex, gl - apex) > 0.0:
                L_, il = gl, i
            else:
                pfad.append((ir, portale[ir - 1][1] if ir - 1 < len(portale) else -1))
                apex, ia = R_, ir
                L_ = R_ = apex
                il = ir = ia
                i = ia + 1
                continue
        i += 1
    pfad.append((n_p - 1, -1))
    pfad = [pfad[0]] + [q for q in pfad[1:-1] if 0 < q[0] < n_p - 1 and q[1] >= 0] + [pfad[-1]]       # Anfang/Ende nicht doppelt
    # zurück in 3D: Ecken als Netzpunkte, dazwischen die Schnitte der Strecke mit den Portalen
    P3 = [np.asarray(q0, dtype=np.float64)]
    punkte2 = [P_start]
    for (idx, vid) in pfad[1:-1]:
        punkte2.append((lagen[idx][vid]) if vid >= 0 else None)
    punkte2.append(P_ende)
    for k in range(len(pfad) - 1):
        (ia_, va_), (ib_, vb_) = pfad[k], pfad[k + 1]
        A = punkte2[k]
        B = punkte2[k + 1]
        for j in range(ia_ + 1, ib_):                          # Portale zwischen den beiden Wegpunkten (Portal j gehört zu Kante j-1)
            lid, rid, lp, rp = portale[j - 1]
            r = B - A
            e = rp - lp
            den = cross2(r, e)
            if abs(den) < 1e-14:
                continue
            t = cross2(A - lp, r) / cross2(e, r)
            t = min(max(t, 0.0), 1.0)
            P3.append(X[lid] + t * (X[rid] - X[lid]))
        if vb_ >= 0:
            P3.append(X[vb_])
    P3.append(np.asarray(q1, dtype=np.float64))
    return np.asarray(P3)


def surface_path(points, faces_or_surf, p0, p1, n=400, smooth=40, projector=None):
    """Pfad über die Fläche von p0 nach p1 (beide werden zuerst auf die Fläche projiziert).

    points: Flächenpunkte (unverformt), faces_or_surf: PolyData (für die Zellen) oder Dreiecke k×3.
    Rückgabe SurfacePath mit genau n Punkten (gleichmäßiger Abstand)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    X = np.asarray(points, dtype=np.float64)
    tri = faces_or_surf if isinstance(faces_or_surf, np.ndarray) else _triangles(faces_or_surf)
    if len(tri) == 0:
        raise ValueError("Fläche ohne Zellen")
    proj = projector if projector is not None else SurfaceProjector(X, tri)
    diag = float(np.linalg.norm(X.max(axis=0) - X.min(axis=0))) or 1.0
    # doppelte Punkte (geteilte Normalen, Flächengrenzen der CAD-Fläche) verschweißen
    pairs = cKDTree(X).query_pairs(1e-7 * diag, output_type="ndarray")
    rep = np.arange(len(X))
    if len(pairs):
        from scipy.sparse.csgraph import connected_components
        g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(X), len(X)))
        _, rep = connected_components(g, directed=False)
        first = np.full(rep.max() + 1, -1)
        for i in range(len(X) - 1, -1, -1):
            first[rep[i]] = i
        rep = first[rep]
    T = rep[tri]
    e = np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    e = e[e[:, 0] != e[:, 1]]
    w = np.linalg.norm(X[e[:, 0]] - X[e[:, 1]], axis=1) + 1e-12 * diag
    G = coo_matrix((np.concatenate([w, w]), (np.concatenate([e[:, 0], e[:, 1]]), np.concatenate([e[:, 1], e[:, 0]]))),
                   shape=(len(X), len(X))).tocsr()
    q0, c0, b0 = proj.project(p0)
    q1, c1, b1 = proj.project(p1)
    i0 = int(rep[tri[c0[0]][np.argmax(b0[0])]])
    i1 = int(rep[tri[c1[0]][np.argmax(b1[0])]])
    dist, pred = dijkstra(G, directed=False, indices=i0, return_predecessors=True)
    if not np.isfinite(dist[i1]):
        raise ValueError("Anfangs- und Endpunkt liegen auf nicht verbundenen Flächenstücken")
    chain = [i1]
    while chain[-1] != i0:
        chain.append(int(pred[chain[-1]]))
    try:                                                # exakter kürzester Weg (Trichter im Dreiecksstreifen)
        Pg = _resample(_geodaete(X, tri, rep, q0[0], int(c0[0]), b0[0], q1[0], int(c1[0]), b1[0]), n)
        Qg, cellg, baryg = proj.project(Pg)
        Qg[0], Qg[-1] = q0[0], q1[0]
        sg = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Qg, axis=0), axis=1))])
        return SurfacePath(tri, cellg, baryg, Qg, sg)
    except (ValueError, KeyError, IndexError, np.linalg.LinAlgError):
        pass                                            # sonst Netzkanten-Weg mit Glättung
    P = np.vstack([q0, X[chain[::-1]], q1])
    # Zickzack der Netzkanten glätten und den Weg straffen, auf der Fläche bleiben: grob → fein (die Glättung wirkt
    # nur über wenige Nachbarn, auf dem groben Raster straffen wenige Schritte den ganzen Weg). Ein Schritt, dessen
    # Rückprojektion weiter als ein Punktabstand springt (z. B. auf die andere Seite einer dünnen Wand), entfällt.
    P = _glaetten(proj, P, n, smooth, diag)
    P[0], P[-1] = q0[0], q1[0]
    Q, cell, bary = proj.project(P)
    Q[0], Q[-1] = q0[0], q1[0]
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    return SurfacePath(tri, cell, bary, Q, s)


# ---------------------------------------------------------------------- Pfad in einer Ebene (ab v3.16.0)
PATH_MODES = [("gerade", "Gerade Strecke zwischen den Punkten, auf die Fläche projiziert"),
              ("kuerzester", "Kürzester Weg über die Fläche"),
              ("x", "In der Ebene x = konstant (senkrecht zu X)"),
              ("y", "In der Ebene y = konstant (senkrecht zu Y)"),
              ("z", "In der Ebene z = konstant (senkrecht zu Z)")]


def _weld(X, diag):
    """Vertreter je Punkt (doppelte Punkte an Flächengrenzen auf einen zusammengelegt)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    pairs = cKDTree(X).query_pairs(1e-7 * diag, output_type="ndarray")
    rep = np.arange(len(X))
    if len(pairs):
        g = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(X), len(X)))
        _, lab = connected_components(g, directed=False)
        first = np.full(lab.max() + 1, -1)
        first[lab[::-1]] = np.arange(len(X))[::-1]
        rep = first[lab]
    return rep


def plane_path(points, tri, p0, p1, normal, n=400, projector=None):
    """Pfad entlang der Schnittlinie der Fläche mit der Ebene durch p0 (Normale normal): von p0 bis zu dem Punkt der
    Schnittlinie, der p1 am nächsten liegt (liegt p1 in der Ebene: genau p1). Auf der Schnittlinie der kürzere Weg
    (geschlossene Linie: die kürzere Seite)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    X = np.asarray(points, dtype=np.float64)
    tri = np.asarray(tri, dtype=np.int64)
    proj = projector if projector is not None else SurfaceProjector(X, tri)
    diag = float(np.linalg.norm(X.max(axis=0) - X.min(axis=0))) or 1.0
    nrm = np.asarray(normal, dtype=np.float64)
    nrm = nrm / (np.linalg.norm(nrm) or 1.0)
    q0_, c0_, _ = proj.project(p0)
    q1_, c1_, _ = proj.project(p1)
    q0, q1 = q0_[0], q1_[0]
    d0 = (X - q0) @ nrm
    eps = 1e-9 * diag
    rep = _weld(X, diag)
    a, b = np.concatenate([tri[:, 0], tri[:, 1], tri[:, 2]]), np.concatenate([tri[:, 1], tri[:, 2], tri[:, 0]])
    for sgn in (1.0, -1.0):
        # Punkte genau in der Ebene leicht verschieben (keine Sonderfälle); liegt eine ganze Fläche in der Ebene und
        # schneidet sonst nichts, die andere Seite: der Pfad läuft dann am Rand dieser Fläche
        d = d0.copy()
        d[np.abs(d) < eps] = sgn * eps
        cross = (d[a] > 0) != (d[b] > 0)
        if (cross.reshape(3, len(tri)).sum(axis=0) == 2).any():
            break
    ra, rb = rep[a], rep[b]
    key = np.minimum(ra, rb) * len(X) + np.maximum(ra, rb)
    nt = len(tri)
    cross3 = cross.reshape(3, nt).T                      # je Dreieck: welche Kanten schneiden die Ebene
    key3 = key.reshape(3, nt).T
    sel = cross3.sum(axis=1) == 2
    if not sel.any():
        raise ValueError("Die Ebene schneidet die Fläche nicht")
    ek = key3[sel][cross3[sel]].reshape(-1, 2)           # zwei geschnittene Kanten je Dreieck = ein Segment
    uk, inv = np.unique(ek.ravel(), return_inverse=True)
    inv = inv.reshape(-1, 2)
    # Lage der Knoten: Schnittpunkt auf der jeweiligen Kante
    first_edge = {}
    for kk, aa, bb in zip(key[cross], a[cross], b[cross]):
        if kk not in first_edge:
            first_edge[kk] = (aa, bb)
    ab = np.array([first_edge[k] for k in uk])
    da, db = d[ab[:, 0]], d[ab[:, 1]]
    t = da / (da - db)
    N = X[ab[:, 0]] + t[:, None] * (X[ab[:, 1]] - X[ab[:, 0]])
    # Anfangs- und Endpunkt als eigene Knoten an das Segment ihres Dreiecks hängen (sonst liefe der Pfad vom
    # nächsten Knoten aus ein Stück zurück)
    seg_tri = np.where(sel)[0]
    on_plane1 = abs(float((q1 - q0) @ nrm)) < 1e-6 * diag
    tree = cKDTree(N)

    def ends(c, q):
        r = np.searchsorted(seg_tri, c)
        if r < len(seg_tri) and seg_tri[r] == c:
            return [int(inv[r, 0]), int(inv[r, 1])]
        # Dreieck wird von der Ebene nicht geschnitten (Punkt auf Kante/Ecke): die nächsten Schnittknoten
        k = min(3, len(N))
        return sorted({int(j) for j in np.atleast_1d(tree.query(q, k=k)[1])})
    nN = len(N)
    rows, cols, ws = [inv[:, 0], inv[:, 1]], [inv[:, 1], inv[:, 0]], []
    w = np.linalg.norm(N[inv[:, 0]] - N[inv[:, 1]], axis=1) + 1e-12 * diag
    ws = [w, w]
    for j in ends(int(c0_[0]), q0):                       # Knoten nN = Anfangspunkt
        rows += [np.array([nN]), np.array([j])]
        cols += [np.array([j]), np.array([nN])]
        ws += [np.array([np.linalg.norm(N[j] - q0) + 1e-12 * diag])] * 2
    if on_plane1:
        for j in ends(int(c1_[0]), q1):                   # Knoten nN + 1 = Endpunkt
            rows += [np.array([nN + 1]), np.array([j])]
            cols += [np.array([j]), np.array([nN + 1])]
            ws += [np.array([np.linalg.norm(N[j] - q1) + 1e-12 * diag])] * 2
    NN = np.vstack([N, q0, q1])
    G = coo_matrix((np.concatenate(ws), (np.concatenate(rows), np.concatenate(cols))), shape=(nN + 2, nN + 2)).tocsr()
    dist, pred = dijkstra(G, directed=False, indices=nN, return_predecessors=True)
    if on_plane1 and np.isfinite(dist[nN + 1]):
        i1 = nN + 1
    else:                                                # Endpunkt außerhalb der Ebene: nächster Punkt der Linie
        reach = np.where(np.isfinite(dist[:nN]))[0]
        i1 = int(reach[np.argmin(np.linalg.norm(N[reach] - q1, axis=1))])
    chain = [i1]
    while chain[-1] != nN:
        chain.append(int(pred[chain[-1]]))
    P = NN[chain[::-1]]
    end = P[-1]
    P = _resample(P, n)
    Q, cell, bary = proj.project(P)
    Q[0], Q[-1] = q0, end
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    return SurfacePath(tri, cell, bary, Q, s)


def _tri_normal(X, t):
    nv = np.cross(X[t[1]] - X[t[0]], X[t[2]] - X[t[0]])
    return nv / (np.linalg.norm(nv) or 1.0)


def _normale_zur_ansicht(X, t, ansicht):
    """Dreiecksnormale, zur Kamera hin ausgerichtet (ansicht = Richtung von der Fläche zur Kamera). Ohne Ansicht: wie im
    Netz gewickelt."""
    nv = _tri_normal(X, t)
    if ansicht is not None and float(nv @ ansicht) < 0.0:
        nv = -nv
    return nv


def _huellflaeche_locator(proj):
    """VTK-Zellsuche (Strahlschnitt) für die Dreiecksfläche des Projektors, einmal je Projektor aufgebaut."""
    loc = getattr(proj, "_strahl_locator", None)
    if loc is None:
        import pyvista as pv
        import vtk
        faces = np.hstack([np.full((len(proj.tri), 1), 3, dtype=np.int64), proj.tri]).ravel()
        mesh = pv.PolyData(proj.X, faces)
        loc = vtk.vtkStaticCellLocator()
        loc.SetDataSet(mesh)
        loc.BuildLocator()
        proj._strahl_locator = (loc, mesh)
        loc = proj._strahl_locator
    return loc[0]


def _naechster_punkt(proj, S):
    """Exakt nächster Flächenpunkt je Zeile von S (auch weit von der Fläche, bei langen Dreiecken) → (Punkt, Dreieck,
    Gewichte). SurfaceProjector.project sucht nur unter den 16 nächsten Dreiecksmitten und genügt für Punkte nahe der
    Fläche (Klicks)."""
    import vtk
    loc = _huellflaeche_locator(proj)
    cell = np.zeros(len(S), dtype=np.int64)
    gc = vtk.vtkGenericCell()
    cp, cid, sub, d2 = [0.0, 0.0, 0.0], vtk.mutable(0), vtk.mutable(0), vtk.mutable(0.0)
    for i in range(len(S)):
        loc.FindClosestPoint(S[i].tolist(), cp, gc, cid, sub, d2)
        cell[i] = int(cid)
    t = proj.tri[cell]
    Q, bary = _closest_on_triangles(S, proj.X[t[:, 0]], proj.X[t[:, 1]], proj.X[t[:, 2]])
    return Q, cell, bary


def _strahlen(proj, S, richtung, reichweite, start=0.0):
    """Schnitte der Strahlen S + t·richtung (start < t <= reichweite) mit der Fläche → (Anzahl getrennter Treffer je Strahl,
    erster Treffer: Punkt, Dreieck, Gewichte, gefunden). Treffer an gemeinsamen Dreieckskanten und -ecken zählen einmal
    (gleiche Entfernung t). Die Anzahl liefert die Parität: ungerade = Startpunkt im Körper."""
    import vtk
    loc = _huellflaeche_locator(proj)
    d = np.asarray(richtung, dtype=np.float64)
    gc, pts, ids = vtk.vtkGenericCell(), vtk.vtkPoints(), vtk.vtkIdList()
    tol_t = 1e-7 * max(float(reichweite), 1e-9)
    anzahl = np.zeros(len(S), dtype=np.int64)
    gefunden = np.zeros(len(S), dtype=bool)
    P = np.zeros_like(S)
    for i in range(len(S)):
        a = S[i] + start * d
        pts.Reset()
        ids.Reset()
        if not loc.IntersectWithLine(a.tolist(), (S[i] + reichweite * d).tolist(), 1e-9, pts, ids, gc):
            continue
        Z = np.array([pts.GetPoint(k) for k in range(pts.GetNumberOfPoints())])
        t = (Z - a) @ d
        gut = t > tol_t
        if not gut.any():
            continue
        t, Z = t[gut], Z[gut]
        o = np.argsort(t)
        t, Z = t[o], Z[o]
        anzahl[i] = 1 + int((np.diff(t) > 10.0 * tol_t).sum())
        P[i], gefunden[i] = Z[0], True
    cell = np.zeros(len(S), dtype=np.int64)
    bary = np.zeros((len(S), 3))
    if gefunden.any():
        _, cell[gefunden], bary[gefunden] = proj.project(P[gefunden])
        P[gefunden] = np.einsum("ij,ijk->ik", bary[gefunden], proj.X[proj.tri[cell[gefunden]]])
    return anzahl, P, cell, bary, gefunden


def make_path(points, tri, p0, p1, mode="gerade", n=400, projector=None, ansicht=None, rueckfall=True):
    """Pfad nach Art (PATH_MODES): gerade (Strecke auf die Fläche projiziert), kürzester Weg über die Fläche oder in einer
    Ebene senkrecht zu X/Y/Z durch den Anfangspunkt.

    „gerade“ (ab v4.3.0, Wunsch Anwender: der Pfad lief als Schnittlinie der Ebene durch beide Punkte und die Flächennormale
    in Kurven bzw. an Kanten entlang): Die Punkte werden gerade verbunden (Strecke im Raum, n Abtastpunkte), jeder Abtastpunkt
    wird **entlang der mittleren Normale** der Flächennormalen an beiden Endpunkten auf die Fläche gebracht: liegt er im Körper,
    nach außen bis zur Austrittsstelle, liegt er außerhalb (Hohlkehle), in die Fläche hinein. Das ist stetig – über eine Kante
    läuft die Linie auf jeder Fläche gerade und knickt nur an der Kante (der nächste Flächenpunkt dagegen springt an der
    Mittelebene zweier Flächen und schnitt die Kante als Sehne ab, Nutzertest 25.10.: zwei Knicke). Rückgabe SurfacePath:
    points/s = projizierte Linie, strecke = (Anfang, Ende) der geraden Strecke, laenge_strecke = ihre Länge.

    ansicht: Richtung von der Fläche zur Kamera (3,). Die Normalen an den Punkten werden nach der Sichtseite ausgerichtet
    (ohne Ansicht wie gewickelt, bei fast entgegengesetzten Normalen wird die zweite gedreht)."""
    X = np.asarray(points, dtype=np.float64)
    tri = tri if isinstance(tri, np.ndarray) else _triangles(tri)
    proj = projector if projector is not None else SurfaceProjector(X, tri)
    ansicht = None if ansicht is None else _unit_or_none(ansicht)
    if mode == "kuerzester":
        return surface_path(X, tri, p0, p1, n=n, projector=proj)
    if mode in ("x", "y", "z"):
        return plane_path(X, tri, p0, p1, np.eye(3)["xyz".index(mode)], n=n, projector=proj)
    q0, c0, _ = proj.project(p0)
    q1, c1, _ = proj.project(p1)
    chord = q1[0] - q0[0]
    laenge = float(np.linalg.norm(chord))
    if not laenge > 0:
        raise ValueError("Anfangs- und Endpunkt fallen zusammen")
    n0 = _normale_zur_ansicht(X, tri[c0[0]], ansicht)
    n1 = _normale_zur_ansicht(X, tri[c1[0]], ansicht)
    if ansicht is None and np.linalg.norm(n0 + n1) < 0.35:
        n1 = -n1
    nm = n0 + n1
    if np.linalg.norm(nm) < 1e-9:                          # genau entgegengesetzt: Normale des Anfangspunkts
        nm = n0
    nm = nm / np.linalg.norm(nm)
    diag = float(np.linalg.norm(X.max(axis=0) - X.min(axis=0))) or 1.0
    S = q0[0][None, :] + np.linspace(0.0, 1.0, int(n))[:, None] * chord[None, :]
    eps = 1e-6 * diag
    # im Körper (ungerade Zahl Schnitte des Strahls nach außen): erster Schnitt nach außen = Austrittsstelle
    anz, Q, cell, bary, ok = _strahlen(proj, S, nm, 2.0 * diag, start=0.0)
    innen = ok & (anz % 2 == 1)
    # außerhalb (Hohlkehle) oder auf der Fläche: entgegen der Normale in die Fläche hinein, vom Punkt ein Stück nach außen
    rest = np.where(~innen)[0]
    if len(rest):
        _, Q2, c2, b2, ok2 = _strahlen(proj, S[rest], -nm, 2.0 * diag, start=-eps)
        Q[rest[ok2]], cell[rest[ok2]], bary[rest[ok2]] = Q2[ok2], c2[ok2], b2[ok2]
        kein = rest[~ok2]
        if len(kein):                                      # Strahl trifft nichts: nächster Flächenpunkt
            Q[kein], cell[kein], bary[kein] = proj.project(S[kein])
    # Der Strahl gilt nur, solange er örtlich bleibt: bei verwinkelten Bauteilen trifft er sonst eine ferne Wand (Messhalterung: Sprünge bis
    # 76 mm). Länge des Strahls bis zum Treffer höchstens 2,5 × Abstand zum nächsten Flächenpunkt (+ 1 % der Bauteilgröße),
    # sonst der nächste Flächenpunkt selbst.
    Qn, cn, bn = _naechster_punkt(proj, S)
    weit_ = np.linalg.norm(Q - S, axis=1) > 2.5 * np.linalg.norm(Qn - S, axis=1) + 0.01 * diag
    ort = np.where(weit_)[0]
    Q[ort], cell[ort], bary[ort] = Qn[ort], cn[ort], bn[ort]
    Q[0], Q[-1] = q0[0], q1[0]
    schritt = np.linalg.norm(np.diff(Q, axis=0), axis=1)
    # Sprung (Strahlen streifen eine Kante, Silhouette): ein weiter Schritt, dessen Mitte neben der Fläche liegt
    weit = np.where(schritt > 3.0 * laenge / max(len(Q) - 1, 1))[0]
    sprung = False
    if len(weit):
        mitte = 0.5 * (Q[weit] + Q[weit + 1])
        sprung = float(np.linalg.norm(proj.project(mitte)[0] - mitte, axis=1).max()) > max(0.005 * laenge, 1e-4 * diag)
    if sprung and rueckfall:
        sp = surface_path(X, tri, q0[0], q1[0], n=n, projector=proj)
        sp.hinweis = (f"Die Projektion der Strecke ist nicht stetig – kürzester Weg über die Fläche "
                      f"(Linie {sp.s[-1]:.2f} mm, gerade Strecke {laenge:.2f} mm)")
    else:
        s = np.concatenate([[0.0], np.cumsum(schritt)])
        sp = SurfacePath(tri, cell, bary, Q, s)
        sp.hinweis = None
        sp.sprung = bool(sprung)
    sp.strecke = (q0[0].copy(), q1[0].copy())
    sp.laenge_strecke = laenge
    return sp


def _unit_or_none(v):
    v = np.asarray(v, dtype=np.float64).reshape(3)
    nv = float(np.linalg.norm(v))
    return v / nv if nv > 0 else None
