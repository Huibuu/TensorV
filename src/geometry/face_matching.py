"""
Übertragung von Randbedingungen auf ein ausgetauschtes CAD-Modell (STEP-Update) – Flächenabgleich auf B-Rep-Ebene.

Je BC-Fläche des alten Modells (A) wird im neuen Modell (B) gesucht:
  * Merkmale: Flächentyp, Flächeninhalt, Schwerpunkt, Normale (Ebene), Achse/Radius (Zylinder)
  * Geometrische Überdeckung: beide Flächen werden flächengleichmäßig abgetastet; gemessen wird, welcher Anteil
    der einen Fläche auf der anderen liegt (KD-Tree). Dadurch werden auch geteilte, beschnittene oder vergrößerte
    Flächen sicher erkannt – nicht nur Flächen mit identischem Schwerpunkt.

Klassen je Randbedingung:
  "auto"    – alle Flächen eindeutig wiedergefunden (gleiche Lage; auch wenn die Fläche in mehrere geteilt wurde)
  "suggest" – Vorschlag: Fläche verschoben, im Radius geändert, beschnitten oder vergrößert -> Bestätigung nötig
  "delete"  – nichts Passendes im Suchradius -> Vorschlag: Randbedingung löschen
"""
from dataclasses import dataclass, field
import numpy as np
from scipy.spatial import cKDTree

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location
from OCP.TopAbs import TopAbs_REVERSED

_TYPE_NAMES = {GeomAbs_Plane: "PLANE", GeomAbs_Cylinder: "CYLINDER", GeomAbs_Cone: "CONE",
               GeomAbs_Sphere: "SPHERE", GeomAbs_Torus: "TORUS"}

N_SAMPLES = 500
COVER_AUTO = 0.97        # Anteil der alten Fläche, der von den neuen Flächen überdeckt sein muss (automatisch)
COVER_ON = 0.90          # neue Fläche gilt als "auf der alten Fläche liegend"
COVER_SUGGEST = 0.50     # darunter keine Überdeckungs-, sondern Ähnlichkeitssuche


@dataclass
class FaceInfo:
    face: object                      # build123d Face
    part_idx: int
    index: int                        # laufende Nummer im Modell
    ftype: str
    area: float
    centroid: np.ndarray
    normal: np.ndarray = None         # Ebene: Außennormale
    axis_dir: np.ndarray = None       # Zylinder/Kegel: Achsrichtung
    axis_pt: np.ndarray = None
    radius: float = None
    tri_points: np.ndarray = None     # Tessellierung (für Anzeige/Picking)
    tri_faces: np.ndarray = None
    samples_: np.ndarray = None       # flächengleichmäßige Abtastpunkte (erst bei Bedarf, siehe samples)

    @property
    def samples(self):
        """
        Abtastpunkte für den Flächenabgleich – erst beim ersten Zugriff berechnet (fester Seed je Fläche).
        "Geometrie anpassen" braucht sie nur beim Übernehmen und nur, wenn eine Randbedingung ihre Fläche verloren
        hat; vorab für alle Flächen gezogen kostete das ~1,5 s je Operation (Messhalterung, 500 Flächen).
        """
        if self.samples_ is None:
            if self.tri_faces is None or len(self.tri_faces) == 0:
                self.samples_ = self.centroid[None, :].copy()
            else:
                rng = np.random.default_rng(1000 + max(self.index, 0))
                self.samples_ = _sample_triangles(self.tri_points, self.tri_faces, N_SAMPLES, rng)
        return self.samples_

    @samples.setter
    def samples(self, value):
        self.samples_ = value

    @property
    def sample_spacing(self):
        return float(np.sqrt(max(self.area, 1e-12) / max(len(self.samples), 1)))


def _triangulation(face):
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if tri is None or tri.NbTriangles() == 0:
        return None, None
    trsf = loc.Transformation()
    pts = np.array([[p.X(), p.Y(), p.Z()] for p in (tri.Node(i).Transformed(trsf) for i in range(1, tri.NbNodes() + 1))])
    tris = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
    if face.wrapped.Orientation() == TopAbs_REVERSED:
        tris = tris[:, ::-1]
    return pts, tris


def _sample_triangles(pts, tris, n, rng):
    P = pts[tris]
    a = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    if a.sum() <= 0:
        return pts.copy()
    idx = rng.choice(len(tris), size=n, p=a / a.sum())
    r1, r2 = rng.random(n), rng.random(n)
    s = np.sqrt(r1)
    w0, w1, w2 = 1 - s, s * (1 - r2), s * r2
    T = P[idx]
    samples = w0[:, None] * T[:, 0] + w1[:, None] * T[:, 1] + w2[:, None] * T[:, 2]
    return np.vstack([samples, pts])          # Eckpunkte dazu: Ränder sicher erfasst


def face_info(face, part_idx, index, lin_tol, rng=None, with_samples=True):
    s = BRepAdaptor_Surface(face.wrapped)
    t = s.GetType()
    c = face.center()
    info = FaceInfo(face=face, part_idx=part_idx, index=index, ftype=_TYPE_NAMES.get(t, "OTHER"),
                    area=float(face.area), centroid=np.array([c.X, c.Y, c.Z]))
    if t == GeomAbs_Plane:
        n = face.normal_at(c)
        info.normal = np.array([n.X, n.Y, n.Z])
    elif t in (GeomAbs_Cylinder, GeomAbs_Cone):
        g = s.Cylinder() if t == GeomAbs_Cylinder else s.Cone()
        ax = g.Axis()
        info.axis_dir = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
        info.axis_pt = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
        info.radius = float(g.Radius() if t == GeomAbs_Cylinder else g.RefRadius())
    elif t == GeomAbs_Sphere:
        info.radius = float(s.Sphere().Radius())
    pts, tris = _triangulation(face)
    if pts is None:
        BRepMesh_IncrementalMesh(face.wrapped, lin_tol, False, 0.3, True)
        pts, tris = _triangulation(face)
    if pts is None:                                 # nicht tessellierbar: nur der Schwerpunkt
        pts, tris = info.centroid[None, :], np.zeros((0, 3), dtype=np.int64)
        info.samples = pts.copy()
    else:
        if with_samples:
            info.samples = _sample_triangles(pts, tris, N_SAMPLES, rng if rng is not None else np.random.default_rng(0))
        # echter Flächenschwerpunkt (face.center() liegt bei Zylindern auf dem Mantel statt auf der Achse)
        P = pts[tris]
        ar = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        if ar.sum() > 0:
            info.centroid = (ar[:, None] * P.mean(axis=1)).sum(axis=0) / ar.sum()
    info.tri_points, info.tri_faces = pts, tris
    return info


def model_faces(parts, lin_tol=None, seed=0, with_samples=True):
    """Alle Flächen aller Bauteile -> Liste FaceInfo (Tessellierung über OCP, ohne Umweg über STL-Dateien)."""
    rng = np.random.default_rng(seed)
    if lin_tol is None:
        lin_tol = 1e-3 * model_diagonal(parts)
    out = []
    for pi, p in enumerate(parts):
        out.extend(part_faces(p["shape"], pi, len(out), lin_tol, rng, with_samples=with_samples))
    return out


def part_faces(shape, part_idx, start_index, lin_tol, rng=None, with_samples=True, only=None, reuse=None):
    """
    FaceInfo aller Flächen eines Bauteils in fester Reihenfolge (ordered_faces – wie bei der Geometrieanpassung).
    with_samples=False: Abtastpunkte erst bei Bedarf (FaceInfo.samples).
    only/reuse (Geometrie anpassen): nur die lokalen Indizes in 'only' neu aufbereiten, für alle übrigen die FaceInfo
    aus reuse[lokaler Index] übernehmen (Fläche unverändert, nur die B-Rep-Fläche und der Index werden ersetzt).
    """
    import dataclasses
    from build123d import Face
    from src.geometry.geometry_edit import ordered_faces
    if rng is None:
        rng = np.random.default_rng(0)
    BRepMesh_IncrementalMesh(shape.wrapped, lin_tol, False, 0.3, True)
    out = []
    for k, f in enumerate(ordered_faces(shape.wrapped)):
        if only is not None and k not in only and reuse is not None and k in reuse:
            out.append(dataclasses.replace(reuse[k], face=Face(f), part_idx=part_idx, index=start_index + k))
        else:
            out.append(face_info(Face(f), part_idx, start_index + k, lin_tol, rng, with_samples=with_samples))
    return out


def model_diagonal(parts):
    b = np.array([p["mesh"].bounds for p in parts]).reshape(-1, 3, 2)
    lo, hi = b[:, :, 0].min(axis=0), b[:, :, 1].max(axis=0)
    return float(np.linalg.norm(hi - lo)) or 1.0


# ----------------------------------------------------------------------------------------------
# Überdeckung und Ähnlichkeit
# ----------------------------------------------------------------------------------------------
def _coverage(pts, tree, tol):
    """Anteil der Punkte, deren nächster Nachbar im Baum näher als tol liegt."""
    if tree is None or len(pts) == 0:
        return 0.0
    d, _ = tree.query(pts, k=1, distance_upper_bound=tol)
    return float(np.mean(np.isfinite(d)))


def _same_surface(a, b, tol):
    """Liegen beide Flächen auf derselben Trägerfläche (Ebene / Zylinder)?"""
    if a.ftype != b.ftype:
        return False
    if a.ftype == "PLANE" and a.normal is not None and b.normal is not None:
        return float(np.dot(a.normal, b.normal)) > 0.999 and abs(float(np.dot(a.normal, b.centroid - a.centroid))) < tol
    if a.ftype in ("CYLINDER", "CONE") and a.axis_dir is not None and b.axis_dir is not None:
        if abs(float(np.dot(a.axis_dir, b.axis_dir))) < 0.999 or abs(a.radius - b.radius) > tol:
            return False
        dv = b.axis_pt - a.axis_pt
        return float(np.linalg.norm(dv - np.dot(dv, a.axis_dir) * a.axis_dir)) < tol
    return True


def _similarity_cost(a, b, search_radius):
    """Kleiner = ähnlicher; None = nicht vergleichbar (anderer Typ, andere Richtung, zu weit weg ...)."""
    if a.ftype != b.ftype:
        return None
    d = float(np.linalg.norm(a.centroid - b.centroid))
    if d > search_radius:
        return None
    ratio = b.area / max(a.area, 1e-12)
    if not (1 / 3 <= ratio <= 3):
        return None
    cost = d / search_radius + abs(np.log(ratio))
    if a.ftype == "PLANE" and a.normal is not None and b.normal is not None:
        al = float(np.dot(a.normal, b.normal))
        if al < 0.9:
            return None
        cost += 5 * (1 - al)
    if a.ftype in ("CYLINDER", "CONE", "SPHERE") and a.radius and b.radius:
        rr = b.radius / a.radius
        if not (0.5 <= rr <= 2):
            return None
        cost += abs(np.log(rr))
        if a.axis_dir is not None and b.axis_dir is not None:
            al = abs(float(np.dot(a.axis_dir, b.axis_dir)))
            if al < 0.9:
                return None
            cost += 5 * (1 - al)
    return cost


@dataclass
class FaceMatch:
    status: str                       # auto | suggest | delete
    new_indices: list                 # Indizes in der Liste der neuen Flächen
    reason: str


def match_face(a, new_faces, trees, diag, search_radius):
    """Eine alte Fläche im neuen Modell suchen."""
    tol_geo = 2e-3 * diag
    near = [b for b in new_faces
            if b.ftype == a.ftype and np.linalg.norm(b.centroid - a.centroid) <= search_radius + np.sqrt(a.area + b.area)]
    # 1) Neue Flächen, die auf der alten liegen (gleiche Lage; auch geteilt/beschnitten)
    on = []
    for b in near:
        tol_b = max(2.5 * b.sample_spacing, tol_geo)
        if _same_surface(a, b, tol_geo) and _coverage(b.samples, trees["A"], max(2.5 * a.sample_spacing, tol_geo)) >= COVER_ON:
            on.append(b)
    if on:
        pts = np.vstack([b.samples for b in on])
        tol_u = max(2.5 * max(b.sample_spacing for b in on), tol_geo)
        cov = _coverage(a.samples, cKDTree(pts), tol_u)
        if cov >= COVER_AUTO:
            reason = "unverändert" if len(on) == 1 else f"in {len(on)} Flächen geteilt"
            return FaceMatch("auto", [b.index for b in on], reason)
        if cov >= COVER_SUGGEST:
            return FaceMatch("suggest", [b.index for b in on], f"beschnitten (noch {cov * 100:.0f} % der Fläche vorhanden)")
    # 2) Eine neue Fläche, die die alte enthält (Fläche vergrößert, z.B. Bohrung entfernt)
    for b in near:
        if _same_surface(a, b, tol_geo):
            tol_b = max(2.5 * b.sample_spacing, tol_geo)
            if _coverage(a.samples, cKDTree(b.samples), tol_b) >= COVER_AUTO:
                return FaceMatch("suggest", [b.index], f"vergrößert ({b.area / a.area:.1f}-fache Fläche)")
    # 3) Ähnlichste Fläche in der Umgebung (verschoben / Radius geändert)
    best, best_cost = None, None
    for b in near:
        cst = _similarity_cost(a, b, search_radius)
        if cst is not None and (best_cost is None or cst < best_cost):
            best, best_cost = b, cst
    if best is not None:
        d = float(np.linalg.norm(best.centroid - a.centroid))
        parts = [f"verschoben um {d:.2f} mm"] if d > tol_geo else []
        if a.radius and best.radius and abs(best.radius - a.radius) > 1e-6 * diag:
            parts.append(f"Radius {a.radius:.2f} → {best.radius:.2f} mm")
        if abs(best.area / a.area - 1) > 0.02:
            parts.append(f"Fläche {best.area / a.area * 100:.0f} %")
        return FaceMatch("suggest", [best.index], ", ".join(parts) or "ähnliche Fläche")
    return FaceMatch("delete", [], "keine passende Fläche im Suchradius")


@dataclass
class BCTransfer:
    bc_index: int
    status: str                         # auto | suggest | delete
    old_faces: list                     # FaceInfo (altes Modell, unverändert)
    new_indices: list                   # Vorschlag (Indizes in new_faces)
    reasons: list = field(default_factory=list)
    transform: object = None            # RigidTransform (alt → neu), wenn das Modell als Ganzes bewegt wurde
    kontakt: object = None              # (Kontaktindex, Seite "a"/"b"), wenn der Plan eine Kontaktfläche betrifft (KR1)


# ----------------------------------------------------------------------------------------------
# Gesamtverschiebung / -drehung des Modells (starre Transformation altes → neues Modell)
# ----------------------------------------------------------------------------------------------
N_BIG = 80               # so viele größte Flächen je Modell für die Suche der Transformation
TRANS_ACCEPT = 0.40      # mindestens dieser Flächenanteil des alten Modells muss in der neuen Lage wiederkehren
TRANS_GAIN = 0.25        # ... und um so viel mehr als ohne Bewegung
AREA_TOL = 0.02          # Flächenverhältnis 1 ± AREA_TOL gilt als gleiche Fläche


@dataclass
class RigidTransform:
    R: np.ndarray                    # 3x3 Drehung
    t: np.ndarray                    # Verschiebung: x_neu = R·x_alt + t
    score: float = 0.0               # wiedergefundener Flächenanteil des alten Modells
    score_identity: float = 0.0      # derselbe Anteil ohne Bewegung

    @property
    def angle_deg(self):
        return float(np.degrees(np.arccos(np.clip((np.trace(self.R) - 1) / 2, -1.0, 1.0))))

    def point(self, p):
        return np.asarray(p, dtype=float) @ self.R.T + self.t

    def vector(self, v):
        return np.asarray(v, dtype=float) @ self.R.T

    def matrix4(self):
        M = np.eye(4)
        M[:3, :3], M[:3, 3] = self.R, self.t
        return M

    def text(self):
        parts = []
        if np.linalg.norm(self.t) > 1e-9:
            parts.append(f"verschoben um {np.linalg.norm(self.t):.2f} mm")
        if self.angle_deg > 0.05:
            parts.append(f"gedreht um {self.angle_deg:.1f}°")
        return "Gesamtmodell " + " und ".join(parts or ["unverändert"])


def transform_face_info(a, T):
    """Kopie einer FaceInfo in der Lage nach der Bewegung T (die B-Rep-Fläche bleibt die alte)."""
    import dataclasses
    b = dataclasses.replace(a)
    b.centroid = T.point(a.centroid)
    if a.normal is not None:
        b.normal = T.vector(a.normal)
    if a.axis_dir is not None:
        b.axis_dir = T.vector(a.axis_dir)
        b.axis_pt = T.point(a.axis_pt)
    if a.tri_points is not None:
        b.tri_points = T.point(a.tri_points)
    b.samples_ = T.point(a.samples)               # gleiche Abtastpunkte wie die alte Fläche, nur mitbewegt
    return b


def _kabsch(A, B):
    """Starre Bewegung (R, t) mit B ≈ R·A + t (kleinste Quadrate, ohne Spiegelung)."""
    ca, cb = A.mean(axis=0), B.mean(axis=0)
    U, _, Vt = np.linalg.svd((A - ca).T @ (B - cb))
    D = np.diag([1.0, 1.0, 1.0 if np.linalg.det(Vt.T @ U.T) >= 0 else -1.0])
    R = Vt.T @ D @ U.T
    return R, cb - R @ ca


class _PoseScorer:
    """Bewertet eine Bewegung: flächengewichteter Anteil der alten Flächen, die im neuen Modell wiederkehren."""

    def __init__(self, olds, news, tol):
        self.olds, self.news, self.tol = olds, news, tol
        self.tree = cKDTree(np.array([f.centroid for f in news]))
        self.total = sum(f.area for f in olds) or 1.0

    def _hit(self, a, c):
        for j in self.tree.query_ball_point(c, self.tol):
            b = self.news[j]
            if b.ftype == a.ftype and abs(b.area / max(a.area, 1e-12) - 1) <= AREA_TOL:
                return j
        return None

    def score(self, R, t):
        return sum(a.area for a in self.olds if self._hit(a, R @ a.centroid + t) is not None) / self.total

    def pairs(self, R, t):
        out = []
        for i, a in enumerate(self.olds):
            j = self._hit(a, R @ a.centroid + t)
            if j is not None:
                out.append((i, j))
        return out


def _ausrichtung_ok(a, b, R):
    """Ebenen-Normalen und Zylinderachsen müssen nach der Drehung zusammenpassen (sonst ist das Paar falsch)."""
    if a.normal is not None and b.normal is not None:
        return float(np.dot(R @ a.normal, b.normal)) > 0.98
    if a.axis_dir is not None and b.axis_dir is not None:
        return abs(float(np.dot(R @ a.axis_dir, b.axis_dir))) > 0.98
    return True


def estimate_rigid_transform(old_faces, new_faces, diag, seed=0):
    """
    Gesamtverschiebung/-drehung des Modells erkennen. Rückgabe RigidTransform oder None (Modell liegt noch da, oder
    keine eindeutige starre Bewegung erkennbar).
    Vorgehen: Paare gleicher Flächen (Typ, Flächeninhalt, Radius) unter den größten Flächen; zuerst Abstimmung über
    die Verschiebungen (reine Verschiebung), sonst RANSAC mit je drei Paaren (Kabsch) und Verfeinern über alle Treffer.
    Bewertet wird der Flächenanteil des alten Modells, der in der neuen Lage wiederkehrt; angenommen nur, wenn er
    deutlich größer ist als ohne Bewegung.
    """
    olds = sorted([f for f in old_faces if f.area > 0], key=lambda f: -f.area)[:N_BIG]
    news = sorted([f for f in new_faces if f.area > 0], key=lambda f: -f.area)[:N_BIG]
    if len(olds) < 2 or len(news) < 2:
        return None
    tol = 3e-3 * diag
    sc = _PoseScorer(olds, news, tol)
    I3, z3 = np.eye(3), np.zeros(3)
    s_id = sc.score(I3, z3)
    if s_id >= 0.95:
        return None
    cand = []                                                  # Paare (alt, neu) gleicher Flächen
    for i, a in enumerate(olds):
        for j, b in enumerate(news):
            if a.ftype != b.ftype or abs(b.area / a.area - 1) > AREA_TOL:
                continue
            if a.radius and b.radius and abs(b.radius / a.radius - 1) > AREA_TOL:
                continue
            cand.append((i, j))
    if not cand:
        return None
    best = [s_id, I3, z3]
    # 1) reine Verschiebung: Abstimmung über die Differenzvektoren
    votes = {}
    for i, j in cand:
        d = news[j].centroid - olds[i].centroid
        votes.setdefault(tuple(np.round(d / tol).astype(int)), []).append(d)
    for ds in sorted(votes.values(), key=len, reverse=True)[:200]:
        t = np.mean(ds, axis=0)
        s = sc.score(I3, t)
        if s > best[0]:
            best = [s, I3, t]
    # 2) Drehung + Verschiebung: RANSAC über je drei Paare
    if best[0] < 0.9 and len(cand) >= 3:
        rng = np.random.default_rng(seed)
        for _ in range(500):
            P = [cand[x] for x in rng.choice(len(cand), size=3, replace=False)]
            if len({p[0] for p in P}) < 3 or len({p[1] for p in P}) < 3:
                continue
            A = np.array([olds[i].centroid for i, _ in P])
            B = np.array([news[j].centroid for _, j in P])
            dA = [np.linalg.norm(A[x] - A[y]) for x, y in ((0, 1), (0, 2), (1, 2))]
            dB = [np.linalg.norm(B[x] - B[y]) for x, y in ((0, 1), (0, 2), (1, 2))]
            if max(abs(u - v) for u, v in zip(dA, dB)) > 2 * tol:
                continue
            if np.linalg.norm(np.cross(A[1] - A[0], A[2] - A[0])) < 1e-3 * diag * diag:
                continue                                       # fast auf einer Geraden: Drehung um sie unbestimmt
            R, t = _kabsch(A, B)
            if not all(_ausrichtung_ok(olds[i], news[j], R) for i, j in P):
                continue
            s = sc.score(R, t)
            if s > best[0] + 1e-9 or (abs(s - best[0]) <= 1e-9 and best[1] is not I3 and np.trace(R) > np.trace(best[1])):
                best = [s, R, t]                               # bei Gleichstand die kleinere Drehung
        if best[1] is not I3:                                  # Verfeinern über alle Treffer
            for _ in range(2):
                pr = [(i, j) for i, j in sc.pairs(best[1], best[2]) if _ausrichtung_ok(olds[i], news[j], best[1])]
                if len(pr) < 3:
                    break
                R, t = _kabsch(np.array([olds[i].centroid for i, _ in pr]), np.array([news[j].centroid for _, j in pr]))
                s = sc.score(R, t)
                if s >= best[0]:
                    best = [s, R, t]
    s, R, t = best
    if s < TRANS_ACCEPT or s < s_id + TRANS_GAIN:
        return None
    return RigidTransform(R=np.asarray(R), t=np.asarray(t), score=float(s), score_identity=float(s_id))


def plan_bc_transfer(bcs, old_parts, new_parts, search_radius=None, new_faces=None, detect_transform=True):
    """
    Vorschlag für alle Randbedingungen. Rückgabe: (Liste BCTransfer, Liste FaceInfo des neuen Modells).
    bcs: Randbedingungen des Programms (mit 'face_entries': [{'face', 'part_idx', ...}]), Schwerkraft wird ignoriert.
    """
    diag = max(model_diagonal(old_parts), model_diagonal(new_parts))
    if search_radius is None:
        search_radius = 0.15 * diag
    if new_faces is None:
        new_faces = model_faces(new_parts, lin_tol=1e-3 * diag)
    rng = np.random.default_rng(1)
    plans = []
    # Gesamtverschiebung/-drehung des Modells: die alten Flächen werden vor dem Abgleich in die neue Lage gebracht
    T = None
    if detect_transform and bcs:
        try:
            T = estimate_rigid_transform(model_faces(old_parts, lin_tol=1e-3 * diag, with_samples=False), new_faces, diag)
        except Exception:
            T = None
    for i, bc in enumerate(bcs):
        entries = bc.get("face_entries") or [{"face": f, "part_idx": bc.get("part_idx", 0)} for f in bc.get("faces", [])]
        if not entries:
            continue
        olds = [face_info(e["face"], e.get("part_idx") or 0, -1, 1e-3 * diag, rng) for e in entries]
        new_idx, reasons, stati = [], [], []
        for a in olds:
            a_pos = transform_face_info(a, T) if T is not None else a
            m = match_face(a_pos, new_faces, {"A": cKDTree(a_pos.samples)}, diag, search_radius)
            stati.append(m.status)
            reasons.append(m.reason)
            for j in m.new_indices:
                if j not in new_idx:
                    new_idx.append(j)
        if all(s == "auto" for s in stati):
            status = "auto"
        elif all(s == "delete" for s in stati):
            status = "delete"
        else:
            status = "suggest"
        if T is not None:
            reasons = [T.text()] + reasons
        plans.append(BCTransfer(bc_index=i, status=status, old_faces=olds, new_indices=new_idx, reasons=reasons,
                                transform=T))
    # Dieselbe neue Fläche bei mehreren automatisch übertragenen Randbedingungen -> zur Prüfung vorlegen
    owner = {}
    for p in plans:
        if p.status == "auto":
            for j in p.new_indices:
                owner.setdefault(j, []).append(p)
    for j, ps in owner.items():
        if len(ps) > 1:
            for p in ps:
                p.status = "suggest"
                p.reasons.append("Fläche wird auch von einer anderen Randbedingung verwendet")
    return plans, new_faces


def area_centroid(infos):
    """Flächengewichteter Schwerpunkt mehrerer Flächen."""
    if not infos:
        return None
    A = np.array([f.area for f in infos])
    C = np.array([f.centroid for f in infos])
    return (A[:, None] * C).sum(axis=0) / max(A.sum(), 1e-12)


def kontakt_plaene_abgleich(seiten, new_faces, diag, T=None, search_radius=None, start=0, historie=None):
    """
    KR1: Kontaktflächen wie Randbedingungen auf das neue Modell übertragen.
    seiten: [(Kontaktindex, Seite "a"/"b", Anzeigename, [alte FaceInfo])]. Rückgabe: (Liste BCTransfer mit kontakt=(ci, seite)
    und bc_index = start + Laufnummer, Liste Pseudo-Randbedingungen {"display", "type"} für den Zuordnungsdialog).
    historie: optional {Laufnummer: (aktuelle Indizes, verloren?)} aus der Flächenhistorie der Geometrieänderung; ohne
    Verlust gilt die Fläche als sicher übertragen, sonst schlägt der Flächenabgleich die Ersatzflächen vor.
    """
    if search_radius is None:
        search_radius = 0.15 * diag
    plans, pseudo = [], []
    for k, (ci, seite, name, olds) in enumerate(seiten):
        new_idx, reasons, stati = [], [], []
        hist = (historie or {}).get(k)
        if hist is not None and not hist[1]:
            plans.append(BCTransfer(bc_index=start + k, status="auto", old_faces=olds, new_indices=list(hist[0]),
                                    reasons=["unverändert"], kontakt=(ci, seite)))
            pseudo.append({"display": name, "type": "contact"})
            continue
        if hist is not None:
            new_idx = list(hist[0])
        for a in olds:
            a_pos = transform_face_info(a, T) if T is not None else a
            m = match_face(a_pos, new_faces, {"A": cKDTree(a_pos.samples)}, diag, search_radius)
            stati.append(m.status)
            reasons.append(m.reason)
            for j in m.new_indices:
                if j not in new_idx:
                    new_idx.append(j)
        if hist is not None:
            status = "suggest" if new_idx else "delete"
            reasons.insert(0, "Fläche durch die Geometrieänderung entfernt")
        elif all(s == "auto" for s in stati):
            status = "auto"
        elif all(s == "delete" for s in stati):
            status = "delete"
        else:
            status = "suggest"
        plans.append(BCTransfer(bc_index=start + k, status=status, old_faces=olds, new_indices=new_idx, reasons=reasons,
                                transform=T, kontakt=(ci, seite)))
        pseudo.append({"display": name, "type": "contact"})
    return plans, pseudo
