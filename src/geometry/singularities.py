"""
Erkennung singulärer Stellen in der CAD-Geometrie (Ausbauplan 1.3, dokumentation/32_warnungen.md).

Scharfe **Innenkanten** (einspringende Ecken ohne Radius) erzeugen in der linear-elastischen Lösung eine Spannungs-
singularität: Der Rechenwert dort wächst mit jeder Netzverfeinerung und ist kein Festigkeitswert. Dasselbe gilt für
Innenradien, die kleiner als etwa ein Voxel sind – auf dem Voxelgitter sind sie scharf.

Ausgewertet wird die B-Rep (OCP), nicht die Triangulierung: Knick und Konkavität einer Kante folgen aus den
Außennormalen der beiden angrenzenden Flächen und der Richtung ins Innere der Fläche:

    d_A = n_A × t_A        (t_A: Kantentangente in der Laufrichtung der Kante in Fläche A; Material links)
    konkav  ⇔  n_B · d_A > 0     (Fläche A läuft von der Kante weg auf die Außenseite von Fläche B)

Ergebnis: Liste von Kanten mit Abtastpunkten (Polylinie) und Art, unabhängig von Last und Spannung. Ob eine Stelle
wirklich stört, entscheidet erst result_warnings an Hand der Spannungen.
"""
import numpy as np

SHARP_ANGLE_DEG = 15.0      # Knick zwischen den Flächennormalen, ab dem eine Kante als scharf gilt
SMALL_RADIUS_VOXELS = 1.0   # konkave Radien kleiner als so viele Voxel gelten auf dem Gitter als scharf
COARSE_RADIUS_VOXELS = 8.0  # konkave Radien unter so vielen Voxeln: Kerbspitze unterschätzt (v3.7.1; Validierung:
                            # 4 Voxel −12 % (H3, bis v4.2.10 −13 %), ab 8 Voxeln ±2 %, 40 Voxel −0,2 % (K1))


def _occ():
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.BRep import BRep_Tool
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus, GeomAbs_Sphere
    return locals()


def _wrapped(shape):
    return getattr(shape, "wrapped", shape)


def _face_normal(o, face, p):
    """Außennormale der (im Solid orientierten) Fläche am Flächenpunkt nächst p."""
    surf = o["BRep_Tool"].Surface_s(face)
    uv = o["ShapeAnalysis_Surface"](surf).ValueOfUV(o["gp_Pnt"](*p), 1e-7)
    pnt, nrm = o["gp_Pnt"](), o["gp_Vec"]()
    o["BRepGProp_Face"](face).Normal(uv.X(), uv.Y(), pnt, nrm)
    n = np.array([nrm.X(), nrm.Y(), nrm.Z()])
    ln = np.linalg.norm(n)
    return n / ln if ln > 0 else None


def _edge_samples(o, edge, step):
    c = o["BRepAdaptor_Curve"](edge)
    a, b = c.FirstParameter(), c.LastParameter()
    # Länge grob über 20 Teilstücke, dann Abtastung etwa alle `step`
    ts = np.linspace(a, b, 21)
    P = np.array([[c.Value(t).X(), c.Value(t).Y(), c.Value(t).Z()] for t in ts])
    length = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
    n = int(np.clip(np.ceil(length / max(step, 1e-9)), 2, 400)) + 1
    ts = np.linspace(a, b, n)
    pts, tans = [], []
    for t in ts:
        p, v = o["gp_Pnt"](), o["gp_Vec"]()
        c.D1(t, p, v)
        pts.append([p.X(), p.Y(), p.Z()])
        tans.append([v.X(), v.Y(), v.Z()])
    tans = np.asarray(tans)
    tans /= np.maximum(np.linalg.norm(tans, axis=1, keepdims=True), 1e-30)
    return np.asarray(pts), tans, length


def _edges_with_faces(o, solid):
    """[(Kante, [(Fläche, Kante wie in der Fläche orientiert), …])] – Orientierung je Fläche aus dem Explorer."""
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as IndexedMap
    emap = IndexedMap()
    o["TopExp"].MapShapes_s(solid, o["TopAbs_EDGE"], emap)          # Kante -> fester Index (orientierungsfrei)
    by_edge = {}
    exp_f = o["TopExp_Explorer"](solid, o["TopAbs_FACE"])
    while exp_f.More():
        face = o["TopoDS"].Face(exp_f.Current())
        exp_e = o["TopExp_Explorer"](face, o["TopAbs_EDGE"])
        while exp_e.More():
            e = o["TopoDS"].Edge(exp_e.Current())
            by_edge.setdefault(emap.FindIndex(e), [e, []])[1].append((face, e))
            exp_e.Next()
        exp_f.Next()
    return list(by_edge.values())


def _normal_on_edge(o, face, edge_in_face, t, cache):
    """Außennormale der Fläche an der Kante (Parameter t), über die Parameterkurve der Kante in der Fläche (keine
    Projektion nötig – der Kurvenparameter ist in OCC derselbe wie der der 3D-Kurve)."""
    key = id(face)
    if key not in cache:
        cache[key] = o["BRepGProp_Face"](face)
    uv = o["BRepAdaptor_Curve2d"](edge_in_face, face).Value(t)
    pnt, nrm = o["gp_Pnt"](), o["gp_Vec"]()
    cache[key].Normal(uv.X(), uv.Y(), pnt, nrm)
    x, y, z = nrm.X(), nrm.Y(), nrm.Z()
    ln = (x * x + y * y + z * z) ** 0.5
    return (x / ln, y / ln, z / ln) if ln > 0 else None


PERPENDICULAR_COS = 0.17    # |cos| der Normalen von Lager- und Nachbarfläche, darunter gilt der Rand als rechtwinklig (≈ 80…100°)


def support_edge_lines(shape, support_faces, h, skip_perpendicular=False):
    """
    Randkanten einer Lagerfläche (aus einer oder mehreren B-Rep-Flächen) als Polylinien, Abtastung etwa alle h/2.
    Kanten, an denen zwei Lagerflächen aneinanderstoßen, sind innen und entfallen. skip_perpendicular=True (Gleit-/
    Symmetrielager): Ränder, an denen die Nachbarfläche rechtwinklig auf der Lagerfläche steht, entfallen – dort setzt
    sich die Fläche gespiegelt fort, das Lager ist eine Symmetrieebene und erzeugt keine Singularität.
    support_faces: build123d-Flächen oder TopoDS_Face. Rückgabe [] bei fehlenden Daten (Aufrufer entscheidet).
    """
    o = _occ()
    sup = [getattr(f, "wrapped", f) for f in support_faces]
    if not sup:
        return []
    solid = _wrapped(shape)
    out, gcache = [], {}
    step = 0.5 * float(h)
    for edge, faces in _edges_with_faces(o, solid):
        if o["BRep_Tool"].Degenerated_s(edge) or len(faces) != 2:
            continue
        flags = [any(fc.IsSame(s) for s in sup) for fc, _ in faces]
        if sum(flags) != 1:
            continue                                     # kein Lagerrand oder Kante zwischen zwei Lagerflächen
        (fs, es), (fn, en) = (faces[0], faces[1]) if flags[0] else (faces[1], faces[0])
        if skip_perpendicular:
            c = o["BRepAdaptor_Curve"](edge)
            t = 0.5 * (c.FirstParameter() + c.LastParameter())
            try:
                ns, nn = _normal_on_edge(o, fs, es, t, gcache), _normal_on_edge(o, fn, en, t, gcache)
            except Exception:                            # noqa: BLE001 – Kante ohne Parameterkurve: als Rand behalten
                ns = nn = None
            if ns is not None and nn is not None and abs(ns[0] * nn[0] + ns[1] * nn[1] + ns[2] * nn[2]) < PERPENDICULAR_COS:
                continue
        pts, _, _ = _edge_samples(o, edge, step)
        out.append(pts)
    return out


CHAIN_TURN_DEG = 35.0      # Richtungswechsel an einem Knoten, bis zu dem zwei Innenkanten zu einer Linie gehören


def merge_edge_chains(features, turn_deg=CHAIN_TURN_DEG):
    """
    Facettierte STEP-Dateien (z. B. aus einem Netz erzeugt) liefern an einer Kerbe viele kurze Innenkanten hintereinander.
    Aneinanderstoßende Innenkanten werden zu EINER Linie zusammengefasst: am Knoten wird je Kante die geradeste Fortsetzung
    gesucht, die Richtung darf sich um höchstens `turn_deg` ändern (Ecken und Querkanten bleiben getrennt). Die Linie trägt
    `n_edges`; `length` ist die Summe, `angle_deg` das längengewichtete Mittel. Andere Arten bleiben unverändert.
    """
    from scipy.spatial import cKDTree
    kant = [i for i, f in enumerate(features) if f.get("kind") == "innenkante" and len(f["points"]) >= 2]
    if len(kant) < 2:
        return features
    ends = []                                  # (Merkmal, 0 = Anfang / 1 = Ende, Punkt, Richtung vom Knoten weg)
    for i in kant:
        P = np.asarray(features[i]["points"], dtype=float)
        ends.append((i, 0, P[0], P[1] - P[0]))
        ends.append((i, 1, P[-1], P[-2] - P[-1]))
    X = np.array([e[2] for e in ends])
    tol = max(1e-6, 1e-5 * float(np.ptp(X, axis=0).max()))
    tree = cKDTree(X)
    cos_turn = np.cos(np.radians(turn_deg))

    def unit(v):
        n = np.linalg.norm(v)
        return v / n if n > 0 else v
    link = {}                                  # Endpunkt-Nr. (2·Kante + Ende) -> verbundener Endpunkt
    cand = []
    for a, b in tree.query_pairs(tol):
        if ends[a][0] == ends[b][0]:
            continue                           # beide Enden derselben Kante (Schleife)
        d = float(np.dot(unit(ends[a][3]), unit(ends[b][3])))
        if d <= -cos_turn:                     # Richtungen vom Knoten weg entgegengesetzt: Linie läuft durch
            cand.append((d, a, b))
    for d, a, b in sorted(cand):               # am Knoten zuerst die geradeste Fortsetzung; Querkanten bleiben getrennt
        if a not in link and b not in link:
            link[a], link[b] = b, a
    seen, chains = set(), []

    def walk(n, ent):
        """Kette ab Kante n (Eintritt am Ende ent) bis zum freien Ende; Einträge (Kante, rückwärts durchlaufen)."""
        chain, cur = [], (n, ent)
        while cur[0] not in seen:
            seen.add(cur[0])
            chain.append((kant[cur[0]], cur[1] == 1))
            nxt = link.get(2 * cur[0] + (1 - cur[1]))
            if nxt is None:
                break
            cur = (nxt // 2, nxt % 2)
        return chain
    for n in range(len(kant)):                 # Ketten mit freiem Ende zuerst, danach geschlossene Schleifen
        if n not in seen and link.get(2 * n) is None:
            chains.append(walk(n, 0))
        elif n not in seen and link.get(2 * n + 1) is None:
            chains.append(walk(n, 1))
    for n in range(len(kant)):
        if n not in seen:
            chains.append(walk(n, 0))
    merged = []
    for chain in chains:
        if len(chain) == 1:
            merged.append(features[chain[0][0]])
            continue
        pts, length, ang_w = [], 0.0, 0.0
        for cur, rev in chain:
            f = features[cur]
            P = np.asarray(f["points"], dtype=float)
            P = P[::-1] if rev else P
            pts.append(P if not pts else P[1:])
            length += float(f.get("length", 0.0))
            ang_w += float(f.get("angle_deg", 0.0)) * float(f.get("length", 0.0))
        merged.append({"kind": "innenkante", "points": np.vstack(pts), "length": length,
                       "angle_deg": ang_w / length if length > 0 else float(features[chain[0][0]].get("angle_deg", 0.0)),
                       "n_edges": len(chain)})
    ks = set(kant)
    others = [f for i, f in enumerate(features) if i not in ks]
    return merged + others


_CHECK = (0.5, 0.2, 0.8, 0.35, 0.65)    # Prüfstellen entlang der Kante (Anteil des Parameterbereichs), Mitte zuerst


def concave_features(shape, h, coarse=False):
    """
    Scharfe Innenkanten und zu kleine konkave Radien eines Bauteils.
    shape: build123d-Form oder TopoDS_Shape; h: Voxelkante (mm).
    Rückgabe: Liste von dict(kind="innenkante"|"kleiner_radius"|"radius_grob", points=(k,3), length, angle_deg | radius).
    coarse=True (ab v3.7.1) liefert zusätzlich "radius_grob": konkaver Radius zwischen SMALL_RADIUS_VOXELS und
    COARSE_RADIUS_VOXELS Voxeln – keine Singularität, aber die Kerbspitze wird vom Gitter noch unterschätzt.

    Je Kante höchstens 5 Prüfstellen; ist die Kante in der Mitte tangential (Knick < SHARP_ANGLE_DEG, der Normalfall
    bei verrundeten Bauteilen), wird sie sofort verworfen. Abtastpunkte für die Markierung nur für gemeldete Kanten.
    Messhalterung (481 Flächen): vorher 35 s (bis zu 400 Prüfpunkte je Kante mit Projektion auf die Fläche), jetzt ~1 s.
    """
    o = _occ()
    solid = _wrapped(shape)
    out = []
    step = 0.5 * float(h)
    cos_sharp = np.cos(np.radians(SHARP_ANGLE_DEG))
    gcache = {}
    for edge, faces in _edges_with_faces(o, solid):
        if o["BRep_Tool"].Degenerated_s(edge) or len(faces) != 2:
            continue
        (fa, ea), (fb, eb) = faces
        if fa.IsSame(fb):                      # Naht einer geschlossenen Fläche (Zylinder) – keine echte Kante
            continue
        c = o["BRepAdaptor_Curve"](edge)
        t0, t1 = c.FirstParameter(), c.LastParameter()
        # Laufrichtung der Kante in Fläche A (Material links bei Außennormale)
        sign_a = -1.0 if ea.Orientation() == o["TopAbs_REVERSED"] else 1.0
        concave, coss = [], []
        for frac in _CHECK:
            t = t0 + frac * (t1 - t0)
            try:
                na = _normal_on_edge(o, fa, ea, t, gcache)
                nb = _normal_on_edge(o, fb, eb, t, gcache)
            except Exception:                  # noqa: BLE001 – Kante ohne Parameterkurve: überspringen
                na = nb = None
            if na is None or nb is None:
                continue
            cs = na[0] * nb[0] + na[1] * nb[1] + na[2] * nb[2]
            if not coss and cs > cos_sharp:    # in der Mitte tangential -> keine scharfe Kante
                break
            p, v = o["gp_Pnt"](), o["gp_Vec"]()
            c.D1(t, p, v)
            tx, ty, tz = sign_a * v.X(), sign_a * v.Y(), sign_a * v.Z()
            d_a = (na[1] * tz - na[2] * ty, na[2] * tx - na[0] * tz, na[0] * ty - na[1] * tx)     # n_A × t_A
            concave.append(nb[0] * d_a[0] + nb[1] * d_a[1] + nb[2] * d_a[2] > 1e-9)
            coss.append(cs)
        if len(coss) < 2:
            continue
        ang = float(np.degrees(np.arccos(np.clip(np.median(coss), -1.0, 1.0))))
        if ang >= SHARP_ANGLE_DEG and np.mean(concave) > 0.5:
            pts, _, length = _edge_samples(o, edge, step)
            out.append({"kind": "innenkante", "points": pts, "length": length, "angle_deg": ang})
    # konkave Radien (Zylinder/Torus-Rundungen mit Material außen), die kleiner als ~1 Voxel (scharf) bzw. als
    # COARSE_RADIUS_VOXELS (grob aufgelöst) sind
    exp_f = o["TopExp_Explorer"](solid, o["TopAbs_FACE"])
    while exp_f.More():
        face = o["TopoDS"].Face(exp_f.Current())
        exp_f.Next()
        s = o["BRepAdaptor_Surface"](face)
        typ = s.GetType()
        if typ == o["GeomAbs_Cylinder"]:
            r = s.Cylinder().Radius()
            ax = s.Cylinder().Axis()
        elif typ == o["GeomAbs_Torus"]:
            r = s.Torus().MinorRadius()
            ax = None
        else:
            continue
        if r >= (COARSE_RADIUS_VOXELS if coarse else SMALL_RADIUS_VOXELS) * h:
            continue
        u0, u1, v0, v1 = s.FirstUParameter(), s.LastUParameter(), s.FirstVParameter(), s.LastVParameter()
        uu, vv = np.meshgrid(np.linspace(u0, u1, 7)[1:-1], np.linspace(v0, v1, 7)[1:-1])
        P = np.array([[s.Value(u, v).X(), s.Value(u, v).Y(), s.Value(u, v).Z()] for u, v in zip(uu.ravel(), vv.ravel())])
        # konkav: Außennormale zeigt zur Krümmungsmitte (bei Zylinder: zur Achse)
        p = P[len(P) // 2]
        n = _face_normal(o, face, p)
        if n is None:
            continue
        if ax is not None:
            a_pt = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
            a_dir = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
            rv = (p - a_pt) - np.dot(p - a_pt, a_dir) * a_dir
            concave = float(np.dot(n, rv)) < 0
        else:
            tor = s.Torus()
            c = np.array([tor.Location().X(), tor.Location().Y(), tor.Location().Z()])
            zd = np.array([tor.Axis().Direction().X(), tor.Axis().Direction().Y(), tor.Axis().Direction().Z()])
            q = p - c
            ring = q - np.dot(q, zd) * zd
            ring = c + tor.MajorRadius() * ring / max(np.linalg.norm(ring), 1e-30)
            concave = float(np.dot(n, p - ring)) < 0
        if concave:
            out.append({"kind": "kleiner_radius" if r < SMALL_RADIUS_VOXELS * h else "radius_grob", "points": P,
                        "length": 0.0, "radius": float(r)})
    return merge_edge_chains(out)
