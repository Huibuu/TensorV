"""
Geometrie anpassen: kleine Änderungen am B-Rep eines Bauteils mit Flächenhistorie.

Operationen (alle auf einem Solid, Flächen/Kanten über ihren Index in ordered_faces/ordered_edges):
  thicken        – Flächen aufdicken (t > 0, Material dazu) oder abtragen (t < 0): Flächen zu einem Körper
                   aufdicken und mit dem Bauteil vereinigen bzw. davon abziehen
  remove_faces   – Flächen löschen (Radien, Fasen, Bohrungen, Taschen); die Lücke wird von den Nachbarflächen
                   geschlossen (OCCT-Defeaturing)
  move_hole      – Bohrung/Tasche verschieben (Drehkörper-, Zylinder- oder Defeaturing-Weg, siehe op_move_hole)
  hole_diameter  – Durchmesser einer Bohrung (oder eines Zapfens) ändern: Zylinderfläche aufdicken/abtragen
  add_fillet     – Kanten verrunden (konstanter Radius oder linearer Verlauf R1 -> R2 entlang der Kante)
  add_chamfer    – Kanten fasen (gleicher Abstand, zwei Abstände oder Abstand + Winkel)
  offset         – Flächen-Offset (gewählte Flächen oder ganzes Bauteil); bei Freiformflächen oft nicht möglich
  split_face     – Fläche teilen (Ebene, Linie, Rechteck, Kreis): nur Trennkanten, Geometrie und Volumen bleiben
  tilt_face      – ebene Fläche um eine Achse in der Fläche (z.B. eine ihrer Kanten) neigen; die Nachbarflächen werden
                   verlängert bzw. gekürzt (OCCT-Schrägungsalgorithmus)

Jede Operation liefert neben dem neuen Solid die Zuordnung "alte Fläche -> neue Flächen". Grundlage ist die
Änderungshistorie der OCCT-Algorithmen (Modified/IsDeleted); Flächen, die eine Operation bewusst ersetzt (die
aufgedickte Fläche, die verschobene Bohrung), werden an ihrer erwarteten neuen Lage gesucht. Damit wandern die
Randbedingungen exakt mit.

Auswahlhilfen für das Fenster: same_surface_faces (Teilflächen derselben Trägerfläche), hole_feature_faces (ganze
Bohrung inkl. Fase, Senkung, Radien), coaxial_faces (koaxiale Zylinder), edge_chain (Tangentenkette einer Kante),
face_boundary_edges (Randkanten einer Fläche), straight_boundary_edges (gerade Randkanten als mögliche Drehachsen),
fillet_ends (Anfang und Ende der Kantenketten für den Radienverlauf).

Die Operationen laufen in einem eigenen Prozess (GeometryWorker): OCCT-Algorithmen können bei ungünstiger Geometrie
sehr lange rechnen oder hängen; der Prozess lässt sich dann beenden, ohne das Programm einzufrieren.
"""
import os
import math
import queue
import tempfile
import traceback
import multiprocessing as mp

import numpy as np

from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BinTools import BinTools, BinTools_FormatVersion
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedMapOfShape
from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as _ShapeListMap
from OCP.collections import List_TopoDS_Shape
from OCP.TopExp import TopExp
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_SOLID
from OCP.TopoDS import TopoDS, TopoDS_Shape, TopoDS_Compound, TopoDS_Shell
from OCP.BRepAlgoAPI import (BRepAlgoAPI_Defeaturing, BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut, BRepAlgoAPI_Splitter,
                             BRepAlgoAPI_Section, BRepAlgoAPI_Common)
from OCP.BOPAlgo import BOPAlgo_GlueEnum
from OCP.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
from OCP.GeomAbs import (GeomAbs_Intersection, GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere,
                         GeomAbs_Torus, GeomAbs_Circle, GeomAbs_Line)
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet, BRepFilletAPI_MakeChamfer
from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.ShapeFix import ShapeFix_Shape
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp, BRepGProp_Face
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve
from OCP.BRepBuilderAPI import (BRepBuilderAPI_Transform, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeEdge,
                                BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Trsf, gp_Vec, gp_Pnt, gp_Ax1, gp_Dir, gp_Pln, gp_Circ, gp_Ax2
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopLoc import TopLoc_Location

TIMEOUT_S = 120.0          # Zeitlimit je Operation

OP_LABELS = {
    "split_face": "Fläche teilen",
    "thicken": "Aufdicken / Abtragen",
    "remove_faces": "Flächen löschen",
    "move_hole": "Bohrung verschieben",
    "hole_diameter": "Durchmesser ändern",
    "add_fillet": "Radius hinzufügen",
    "tilt_face": "Fläche drehen",
    "add_chamfer": "Fase hinzufügen",
    "offset": "Offset",
    "subtract": "Bauteil abziehen",
}


class GeometryEditError(Exception):
    pass


# ----------------------------------------------------------------------------------------------
# Topologie-Hilfen
# ----------------------------------------------------------------------------------------------
def _shape_map(shape, kind):
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, kind, m)
    return m


def ordered_faces(shape):
    """Flächen in fester Reihenfolge (IndexedMap, ohne Duplikate) – Grundlage aller Flächenindizes."""
    m = _shape_map(shape, TopAbs_FACE)
    return [TopoDS.Face(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


def ordered_edges(shape):
    m = _shape_map(shape, TopAbs_EDGE)
    return [TopoDS.Edge(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


def _list(lst):
    """TopTools_ListOfShape -> Python-Liste."""
    return [s for s in lst]


def _volume(shape):
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, p)
    return float(p.Mass())


def _solids(shape):
    m = _shape_map(shape, TopAbs_SOLID)
    return [TopoDS.Solid(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


def _compound(shapes):
    c = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, s)
    return c


def _boolean(kind, a, b, glue=False):
    """
    Boolesche Operation (kind "fuse" oder "cut"), immer parallel gerechnet (am Messhalterung-Teil 0,9 -> 0,5 s).
    glue=True ("Glue Full", nochmals ~2x schneller) NUR, wenn sich die Körper höchstens berühren und nicht
    durchdringen – z.B. ein Füllkörper, der exakt im Hohlraum einer Bohrung liegt. Sonst wäre das Ergebnis falsch.
    """
    alg = BRepAlgoAPI_Fuse() if kind == "fuse" else BRepAlgoAPI_Cut()
    la, lb = List_TopoDS_Shape(), List_TopoDS_Shape()
    la.Append(a)
    lb.Append(b)
    alg.SetArguments(la)
    alg.SetTools(lb)
    alg.SetRunParallel(True)
    alg.SetFuzzyValue(1e-5)
    if glue:
        alg.SetGlue(BOPAlgo_GlueEnum.BOPAlgo_GlueFull)
    alg.Build()
    if not alg.IsDone():
        raise GeometryEditError("Boolesche Operation fehlgeschlagen.")
    return alg


def _union(bodies):
    """Werkzeugkörper vorab vereinigen: Boolesche Operationen verschneiden mehrere Werkzeuge NICHT untereinander
    (überlappende Werkzeuge blieben sonst getrennte Körper)."""
    out = bodies[0]
    for b in bodies[1:]:
        try:
            out = _boolean("fuse", out, b).Shape()
        except GeometryEditError:
            raise GeometryEditError("Die Werkzeugkörper ließen sich nicht vereinigen.")
    return out


def _diag(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    lo, hi = box.CornerMin(), box.CornerMax()
    return float(lo.Distance(hi)) or 1.0


def _edge_face_map(shape):
    """Kante -> angrenzende Flächen (IndexedDataMap)."""
    m = _ShapeListMap()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, m)
    return m


def _adjacency(shape, faces):
    """Nachbarflächen je Flächenindex (über gemeinsame Kanten)."""
    fmap = TopTools_IndexedMapOfShape()
    for f in faces:
        fmap.Add(f)
    em = _edge_face_map(shape)
    adj = [set() for _ in faces]
    for k in range(1, em.Extent() + 1):
        ids = sorted({fmap.FindIndex(f) - 1 for f in em.FindFromIndex(k)} - {-1})
        for a in ids:
            adj[a].update(b for b in ids if b != a)
    return adj


def face_anchor(face):
    """Punkt auf der Fläche nahe ihrem Schwerpunkt und die nach außen zeigende Normale dort."""
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face, loc)
    if tri is None or tri.NbTriangles() == 0:
        BRepMesh_IncrementalMesh(face, 0.05, False, 0.3, True)
        tri = BRep_Tool.Triangulation_s(face, loc)
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, p)
    c = p.CentreOfMass()
    target = np.array([c.X(), c.Y(), c.Z()])
    best = None
    if tri is not None and tri.NbTriangles() > 0:
        trsf = loc.Transformation()
        pts = np.array([[q.X(), q.Y(), q.Z()] for q in (tri.Node(i).Transformed(trsf) for i in range(1, tri.NbNodes() + 1))])
        tris = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
        cents = pts[tris].mean(axis=1)
        best = cents[np.argmin(np.linalg.norm(cents - target, axis=1))]
    if best is None:
        best = target
    # Normale am nächstgelegenen Flächenpunkt (Orientierung der Fläche im Solid berücksichtigt)
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    surf = BRep_Tool.Surface_s(face)
    uv = ShapeAnalysis_Surface(surf).ValueOfUV(gp_Pnt(*best), 1e-6)
    pnt, nrm = gp_Pnt(), gp_Vec()
    BRepGProp_Face(face).Normal(uv.X(), uv.Y(), pnt, nrm)
    n = np.array([nrm.X(), nrm.Y(), nrm.Z()])
    ln = np.linalg.norm(n)
    n = n / ln if ln > 0 else np.array([0.0, 0.0, 1.0])
    return np.array([pnt.X(), pnt.Y(), pnt.Z()]), n


def _surface_type(face):
    return BRepAdaptor_Surface(face).GetType()


def _locate_face(faces, point, ftype, tol, exclude=()):
    """Index der Fläche (gleicher Flächentyp) mit dem kleinsten Abstand zum Punkt, wenn < tol."""
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(x) for x in point])).Vertex()
    best, best_d = None, None
    for j, f in enumerate(faces):
        if j in exclude or (ftype is not None and _surface_type(f) != ftype):
            continue
        d = BRepExtrema_DistShapeShape(v, f)
        if not d.IsDone():
            continue
        dist = d.Value()
        if best_d is None or dist < best_d:
            best, best_d = j, dist
    if best is not None and best_d <= tol:
        return best
    return None


def _vec(p):
    return np.array([p.X(), p.Y(), p.Z()])


def _axis_of(face):
    """(Achspunkt, Achsrichtung) einer Rotationsfläche (Zylinder, Kegel, Torus) oder None."""
    s = BRepAdaptor_Surface(face)
    t = s.GetType()
    if t == GeomAbs_Cylinder:
        ax = s.Cylinder().Axis()
    elif t == GeomAbs_Cone:
        ax = s.Cone().Axis()
    elif t == GeomAbs_Torus:
        ax = s.Torus().Axis()
    else:
        return None
    return _vec(ax.Location()), _vec(ax.Direction())


def _on_axis(p, a_pt, a_dir, tol):
    dv = p - a_pt
    return np.linalg.norm(dv - np.dot(dv, a_dir) * a_dir) <= tol


# ----------------------------------------------------------------------------------------------
# Auswahlhilfen (für das Fenster)
# ----------------------------------------------------------------------------------------------
def _same_surface(a, b, tol):
    """Liegen die Flächen a und b auf derselben Trägerfläche?"""
    sa, sb = BRepAdaptor_Surface(a), BRepAdaptor_Surface(b)
    t = sa.GetType()
    if sb.GetType() != t:
        return False
    par = lambda d1, d2: abs(abs(float(np.dot(d1, d2))) - 1.0) < 1e-6
    if t == GeomAbs_Plane:
        pa, pb = sa.Plane(), sb.Plane()
        na = _vec(pa.Axis().Direction())
        return par(na, _vec(pb.Axis().Direction())) and \
            abs(float(np.dot(_vec(pb.Location()) - _vec(pa.Location()), na))) <= tol
    if t == GeomAbs_Cylinder:
        ca, cb = sa.Cylinder(), sb.Cylinder()
        da = _vec(ca.Axis().Direction())
        return par(da, _vec(cb.Axis().Direction())) and abs(ca.Radius() - cb.Radius()) <= tol and \
            _on_axis(_vec(cb.Axis().Location()), _vec(ca.Axis().Location()), da, tol)
    if t == GeomAbs_Cone:
        ca, cb = sa.Cone(), sb.Cone()
        da = _vec(ca.Axis().Direction())
        return par(da, _vec(cb.Axis().Direction())) and abs(ca.SemiAngle() - cb.SemiAngle()) < 1e-6 and \
            np.linalg.norm(_vec(ca.Apex()) - _vec(cb.Apex())) <= tol
    if t == GeomAbs_Sphere:
        ca, cb = sa.Sphere(), sb.Sphere()
        return abs(ca.Radius() - cb.Radius()) <= tol and np.linalg.norm(_vec(ca.Location()) - _vec(cb.Location())) <= tol
    if t == GeomAbs_Torus:
        ca, cb = sa.Torus(), sb.Torus()
        return par(_vec(ca.Axis().Direction()), _vec(cb.Axis().Direction())) and \
            abs(ca.MajorRadius() - cb.MajorRadius()) <= tol and abs(ca.MinorRadius() - cb.MinorRadius()) <= tol and \
            np.linalg.norm(_vec(ca.Location()) - _vec(cb.Location())) <= tol
    # Freiform: einige Punkte von b auf die Trägerfläche von a projizieren
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    surf = BRep_Tool.Surface_s(a)
    u0, u1, v0, v1 = sb.FirstUParameter(), sb.LastUParameter(), sb.FirstVParameter(), sb.LastVParameter()
    for fu, fv in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.75), (0.25, 0.75), (0.75, 0.25)):
        q = sb.Value(u0 + fu * (u1 - u0), v0 + fv * (v1 - v0))
        pr = GeomAPI_ProjectPointOnSurf(q, surf)
        if pr.NbPoints() == 0 or pr.LowerDistance() > tol:
            return False
    return True


def same_surface_faces(solid, face_id):
    """
    Alle über Kanten zusammenhängenden Flächen derselben Trägerfläche wie face_id (STEP-Dateien teilen Zylinder,
    Kegel, Tori usw. oft in Hälften). Getrennte Flächen, die nur zufällig in derselben Ebene liegen, bleiben außen vor.
    """
    faces = ordered_faces(solid)
    adj = _adjacency(solid, faces)
    tol = 1e-5 * _diag(solid)
    out, todo = {face_id}, [face_id]
    while todo:
        k = todo.pop()
        for j in adj[k]:
            if j not in out and _same_surface(faces[face_id], faces[j], tol):
                out.add(j)
                todo.append(j)
    return sorted(out)


def _coaxial_circle(edge, a_pt, a_dir, tol):
    """(Radius, axiale Lage) einer koaxialen Kreiskante oder None."""
    c = BRepAdaptor_Curve(edge)
    if c.GetType() != GeomAbs_Circle:
        return None
    circ = c.Circle()
    if abs(abs(float(np.dot(_vec(circ.Axis().Direction()), a_dir))) - 1.0) > 1e-6:
        return None
    ctr = _vec(circ.Location())
    if not _on_axis(ctr, a_pt, a_dir, tol):
        return None
    return float(circ.Radius()), float(np.dot(ctr - a_pt, a_dir))


def _boundary_edges(face):
    """Randkanten einer Fläche ohne Nahtkanten (Kante kommt in der Fläche zweimal vor) und ohne entartete Kanten."""
    return [e for e in ordered_edges(face) if not BRep_Tool.Degenerated_s(e) and not BRep_Tool.IsClosed_s(e, face)]


def _is_cap(face, a_pt, a_dir, tol):
    """Ebene senkrecht zur Achse, deren Randkanten alle koaxiale Kreise sind (Boden einer Stufen-/Sackbohrung)."""
    s = BRepAdaptor_Surface(face)
    if s.GetType() != GeomAbs_Plane:
        return False
    if abs(abs(float(np.dot(_vec(s.Plane().Axis().Direction()), a_dir))) - 1.0) > 1e-6:
        return False
    edges = _boundary_edges(face)
    return bool(edges) and all(_coaxial_circle(e, a_pt, a_dir, tol) is not None for e in edges)


def hole_feature_faces(solid, face_id):
    """
    Ganze Bohrung als Merkmal: alle zusammenhängenden, zur angeklickten Rotationsfläche koaxialen Flächen –
    Zylinder, Fasen/Senkungen und Bohrspitzen (Kegel), Radien (Torus) sowie Böden von Stufen- und Sackbohrungen
    (Kreisring-/Kreisflächen senkrecht zur Achse). Nicht rotationssymmetrische Fläche -> nur ihre Teilflächen.
    """
    faces = ordered_faces(solid)
    axis = _axis_of(faces[face_id])
    if axis is None:
        return same_surface_faces(solid, face_id)
    a_pt, a_dir = axis
    tol = 1e-5 * _diag(solid)
    adj = _adjacency(solid, faces)

    def member(j):
        ax = _axis_of(faces[j])
        if ax is not None:
            return abs(abs(float(np.dot(ax[1], a_dir))) - 1.0) < 1e-6 and _on_axis(ax[0], a_pt, a_dir, tol)
        return _is_cap(faces[j], a_pt, a_dir, tol)

    out, todo = {face_id}, [face_id]
    while todo:
        k = todo.pop()
        for j in adj[k]:
            if j not in out and member(j):
                out.add(j)
                todo.append(j)
    return sorted(out)


def edge_chain(solid, edge_id):
    """Kanten der Tangentenkette, die OCCT beim Verrunden/Fasen von edge_id automatisch mitnimmt."""
    edges = ordered_edges(solid)
    emap = _shape_map(solid, TopAbs_EDGE)
    mf = BRepFilletAPI_MakeFillet(solid)
    try:
        mf.Add(1.0, edges[edge_id])
    except Exception:
        return [edge_id]
    if mf.NbContours() < 1:
        return [edge_id]
    out = sorted({emap.FindIndex(mf.Edge(1, k)) - 1 for k in range(1, mf.NbEdges(1) + 1)} - {-1})
    return out or [edge_id]


def face_boundary_edges(solid, face_id):
    """
    Indizes der Randkanten einer Fläche samt ihren Teilflächen (same_surface_faces) – z.B. oberer und unterer Rand
    einer Bohrung. Ohne Naht- und entartete Kanten und ohne die Trennlinien zwischen den Teilflächen.
    """
    faces = ordered_faces(solid)
    group = same_surface_faces(solid, face_id)
    gmap = TopTools_IndexedMapOfShape()
    for j in group:
        gmap.Add(faces[j])
    e2f = _edge_face_map(solid)
    emap = _shape_map(solid, TopAbs_EDGE)
    out = set()
    for j in group:
        for e in _boundary_edges(faces[j]):
            k = e2f.FindIndex(e)
            if k > 0 and all(gmap.FindIndex(f) > 0 for f in e2f.FindFromIndex(k)):
                continue                            # Trennlinie zwischen zwei Teilflächen
            out.add(emap.FindIndex(e) - 1)
    return sorted(out - {-1})


def coaxial_faces(solid, face_id):
    """Alle Zylinderflächen mit gleicher Achse und gleichem Radius (Bohrungen bestehen oft aus zwei Hälften)."""
    faces = ordered_faces(solid)
    c0 = cylinder_info(faces[face_id])
    if c0 is None:
        return [face_id]
    r0, p0, d0, _ = c0
    tol = 1e-4 * _diag(solid)
    out = []
    for j, f in enumerate(faces):
        c = cylinder_info(f) if _surface_type(f) == GeomAbs_Cylinder else None
        if c is None or abs(c[0] - r0) > tol or abs(abs(float(np.dot(c[2], d0))) - 1) > 1e-6:
            continue
        dv = c[1] - p0
        if np.linalg.norm(dv - np.dot(dv, d0) * d0) <= tol:
            out.append(j)
    return out or [face_id]


def cylinder_info(face):
    """(Radius, Achspunkt, Achsrichtung, ist_Bohrung) einer Zylinderfläche oder None."""
    s = BRepAdaptor_Surface(face)
    if s.GetType() != GeomAbs_Cylinder:
        return None
    cyl = s.Cylinder()
    ax = cyl.Axis()
    a_pt = _vec(ax.Location())
    a_dir = _vec(ax.Direction())
    p, n = face_anchor(face)
    r_vec = (p - a_pt) - np.dot(p - a_pt, a_dir) * a_dir
    is_hole = float(np.dot(n, r_vec)) < 0          # Außennormale zeigt zur Achse -> Bohrung
    return float(cyl.Radius()), a_pt, a_dir, is_hole


# ----------------------------------------------------------------------------------------------
# Historie
# ----------------------------------------------------------------------------------------------
class _History:
    """Verkettete Historie mehrerer Schritte: Fläche -> Liste der Bildflächen."""

    def __init__(self, start_faces):
        self.images = {i: [f] for i, f in enumerate(start_faces)}

    def apply(self, alg):
        """alg: OCCT-Algorithmus mit Modified/IsDeleted (BRepBuilderAPI_MakeShape bzw. BRepTools_History)."""
        is_removed = getattr(alg, "IsDeleted", None) or getattr(alg, "IsRemoved")
        for i, imgs in self.images.items():
            new = []
            for f in imgs:
                if is_removed(f):
                    continue
                mod = _list(alg.Modified(f))
                new.extend(mod if mod else [f])
            self.images[i] = new

    def apply_reshape(self, ctx):
        """Ersetzungen einer Reparatur (ShapeBuild_ReShape) übernehmen."""
        for i, imgs in self.images.items():
            new = []
            for f in imgs:
                v = ctx.Value(f)
                if v.IsNull():
                    continue
                new.extend([v] if v.ShapeType() == TopAbs_FACE else ordered_faces(v))
            self.images[i] = new

    def to_indices(self, final_faces):
        m = TopTools_IndexedMapOfShape()
        for f in final_faces:
            m.Add(f)
        out = {}
        for i, imgs in self.images.items():
            idx = []
            for f in imgs:
                k = m.FindIndex(f)
                if k > 0 and (k - 1) not in idx:
                    idx.append(k - 1)
            out[i] = idx
        return out


def _finish(shape, hist, old_faces, expected=None, removed=()):
    """
    Ergebnis prüfen, Zuordnung alte -> neue Flächen bilden -> (Solid, mapping, changed, Volumen).
    expected: {alter Index: (Punkt, Flächentyp)} – Flächen, die die Operation bewusst ersetzt; sie werden an der
    erwarteten neuen Lage gesucht.
    removed: Flächen, die die Operation bewusst löscht (alle anderen ohne Bild werden an ihrer alten Lage gesucht).
    Bewusst KEIN Zusammenfassen gleichartiger Flächen (UnifySameDomain): das wirkt auf das ganze Bauteil und würde
    auch weit entfernte, im Original getrennte Flächen verschmelzen – eine Randbedingung würde dann größer.
    """
    solids = _solids(shape)
    if not solids:
        raise GeometryEditError("Die Operation hat keinen Volumenkörper erzeugt.")
    if len(solids) > 1:
        vols = sorted(((_volume(s), s) for s in solids), key=lambda x: -x[0])
        if vols[1][0] > 1e-6 * vols[0][0]:
            raise GeometryEditError(f"Das Ergebnis zerfällt in {len(solids)} getrennte Körper – Wert zu groß?")
        shape = vols[0][1]
    else:
        shape = solids[0]
    if not BRepCheck_Analyzer(shape).IsValid():
        fix = ShapeFix_Shape(shape)
        fix.Perform()
        hist.apply_reshape(fix.Context())
        solids = _solids(fix.Shape())
        if not solids or not BRepCheck_Analyzer(solids[0]).IsValid():
            raise GeometryEditError("Das Ergebnis ist geometrisch ungültig (OCCT-Prüfung fehlgeschlagen).")
        shape = solids[0]
    volume = _volume(shape)                         # einzige Volumenberechnung je Operation (~0,4 s bei Messhalterung)
    if volume <= 0:
        raise GeometryEditError("Das Ergebnis hat kein positives Volumen.")
    new_faces = ordered_faces(shape)
    mapping = hist.to_indices(new_faces)
    tol = 1e-3 * _diag(shape)
    expected = dict(expected or {})
    for i, imgs in mapping.items():                  # Sicherheitsnetz: Bild unerwartet verloren
        if not imgs and i not in expected and i not in removed:
            p, _ = face_anchor(old_faces[i])
            expected[i] = (p, _surface_type(old_faces[i]))
    for i, (pt, ftype) in expected.items():
        j = _locate_face(new_faces, pt, ftype, tol)
        if j is None:
            j = _locate_face(new_faces, pt, None, tol)
        mapping[i] = [j] if j is not None else []
    # geänderte Flächen (für die Hervorhebung und damit das Fenster nur diese neu aufbereitet): alles, was nicht
    # unverändert aus dem Ausgangsmodell übernommen wurde. Ohne UnifySameDomain behalten unveränderte Flächen ihre
    # Topologie (gleiche TShape), der Vergleich ist daher exakt und kostet keine Flächenberechnung.
    old_map = TopTools_IndexedMapOfShape()
    for f in old_faces:
        old_map.Add(f)
    moved = {j for i in expected for j in mapping.get(i, [])}
    changed = [j for j, f in enumerate(new_faces) if j in moved or old_map.FindIndex(f) == 0]
    return shape, mapping, changed, volume


# ----------------------------------------------------------------------------------------------
# Operationen
# ----------------------------------------------------------------------------------------------
def _thicken_body(faces, t):
    """Flächen um |t| zu einem Körper aufdicken; t > 0 nach außen, t < 0 nach innen."""
    if len(faces) > 1:
        # zusammenhängende Flächen gemeinsam aufdicken (saubere Übergänge an den gemeinsamen Kanten)
        sh = TopoDS_Shell()
        b = BRep_Builder()
        b.MakeShell(sh)
        for f in faces:
            b.Add(sh, f)
        try:
            mo = BRepOffset_MakeOffset()
            mo.Initialize(sh, float(t), 1e-5, BRepOffset_Skin, False, False, GeomAbs_Intersection, True)
            mo.MakeOffsetShape()
            if mo.IsDone() and _solids(mo.Shape()):
                return [mo.Shape()]
        except Exception:
            pass
    bodies = []
    for f in faces:
        mo = BRepOffset_MakeOffset()
        mo.Initialize(f, float(t), 1e-5, BRepOffset_Skin, False, False, GeomAbs_Intersection, True)
        mo.MakeOffsetShape()
        if not mo.IsDone():
            raise GeometryEditError("Eine Fläche ließ sich nicht aufdicken (Freiformfläche zu stark gekrümmt?).")
        bodies.append(mo.Shape())
    return bodies


def op_thicken(solid, face_ids, t):
    t = float(t)
    if abs(t) < 1e-9:
        raise GeometryEditError("Der Wert ist 0.")
    old = ordered_faces(solid)
    faces = [old[i] for i in face_ids]
    expected = {}
    for i in face_ids:
        p, n = face_anchor(old[i])
        expected[i] = (p + t * n, _surface_type(old[i]))
    tool = _union(_thicken_body(faces, t))
    # kein Glue: der aufgedickte Körper kann Nachbarbereiche durchdringen (z.B. Boden einer Tasche)
    alg = _boolean("fuse" if t > 0 else "cut", solid, tool)
    hist = _History(old)
    hist.apply(alg)
    return _finish(alg.Shape(), hist, old, expected)


def _defeature(solid, faces):
    d = BRepAlgoAPI_Defeaturing()
    d.SetShape(solid)
    d.SetToFillHistory(True)
    d.SetRunParallel(True)                          # am Messhalterung-Teil 4,4 -> 3,0 s
    for f in faces:
        d.AddFaceToRemove(f)
    d.Build()
    if not d.IsDone():
        raise GeometryEditError("Die Flächen lassen sich nicht entfernen (die Nachbarflächen können die Lücke "
                                "nicht schließen). Tipp: alle Flächen des Merkmals gemeinsam wählen.")
    return d


def op_remove_faces(solid, face_ids):
    old = ordered_faces(solid)
    d = _defeature(solid, [old[i] for i in face_ids])
    if not all(d.IsDeleted(old[i]) for i in face_ids):
        raise GeometryEditError("Die Flächen ließen sich nicht entfernen (Merkmal nicht erkannt). Tipp: alle Flächen "
                                "des Merkmals gemeinsam wählen, z.B. beide Hälften einer Bohrung.")
    hist = _History(old)
    hist.apply(d)
    return _finish(d.Shape(), hist, old, removed=set(face_ids))


def _cylindrical_hole(faces):
    """
    Reine Zylinderbohrung (alle Flächen koaxial, gleicher Radius, Bohrung statt Zapfen)?
    -> (Radius, Achspunkt, Achsrichtung, t_min, t_max) mit dem axialen Bereich der Bohrung, sonst None.
    """
    infos = [cylinder_info(f) for f in faces]
    if not infos or any(c is None or not c[3] for c in infos):
        return None
    r0, p0, d0, _ = infos[0]
    tol = 1e-6 * max(r0, 1.0)
    for r, p, d, _ in infos[1:]:
        dv = p - p0
        if abs(r - r0) > tol * 100 or abs(abs(float(np.dot(d, d0))) - 1) > 1e-6 or \
                np.linalg.norm(dv - np.dot(dv, d0) * d0) > 1e-4 * max(r0, 1.0):
            return None
    ts = []
    for f in faces:
        for e in ordered_edges(f):
            c = BRepAdaptor_Curve(e)
            for u in np.linspace(c.FirstParameter(), c.LastParameter(), 9):
                ts.append(float(np.dot(_vec(c.Value(float(u))) - p0, d0)))
    return r0, p0, d0, min(ts), max(ts)


def _cylinder_solid(r, p0, d0, t0, t1):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2
    base = p0 + t0 * d0
    ax = gp_Ax2(gp_Pnt(*[float(x) for x in base]), gp_Dir(*[float(x) for x in d0]))
    return BRepPrimAPI_MakeCylinder(ax, float(r), float(t1 - t0)).Shape()


def _rotational_profile(faces, a_pt, a_dir, tol):
    """
    Profil einer rotationssymmetrischen Bohrung in der (r, z)-Halbebene:
    -> (Liste von Segmenten [(r,z)-Start, (r,z)-Ende, (r,z)-Mitte oder None], offene Enden) oder None.
    Jede Fläche liefert ein Segment zwischen ihren koaxialen Randkreisen: Zylinder/Kegel/Kreisring -> Gerade,
    Torus -> Kreisbogen (über einen Mittelpunkt), Kreisfläche/Kegelspitze -> Segment bis zur Achse.
    """
    segs = []
    for f in faces:
        s = BRepAdaptor_Surface(f)
        t = s.GetType()
        circles = []
        for e in _boundary_edges(f):
            c = _coaxial_circle(e, a_pt, a_dir, tol)
            if c is None:
                return None                         # Rand ist kein koaxialer Kreis (schräg/gekrümmt auslaufend)
            if all(abs(c[0] - q[0]) > tol or abs(c[1] - q[1]) > tol for q in circles):
                circles.append(c)
        if t == GeomAbs_Cone and len(circles) == 1:                         # Bohrspitze
            circles.append((0.0, float(np.dot(_vec(s.Cone().Apex()) - a_pt, a_dir))))
        elif t == GeomAbs_Plane and len(circles) == 1:                      # Boden einer Sackbohrung
            circles.append((0.0, circles[0][1]))
        if len(circles) != 2:
            return None
        mid = None
        if t == GeomAbs_Torus:
            u = 0.5 * (s.FirstUParameter() + s.LastUParameter())
            v = 0.5 * (s.FirstVParameter() + s.LastVParameter())
            q = _vec(s.Value(u, v)) - a_pt
            z = float(np.dot(q, a_dir))
            mid = (float(np.linalg.norm(q - z * a_dir)), z)
        elif t not in (GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Plane):
            return None
        segs.append([circles[0], circles[1], mid])
    # Enden: Kreise, die nur in einem Segment vorkommen (auf der Achse r = 0 zählen nicht)
    def key(c):
        return (round(c[0] / tol), round(c[1] / tol))
    count = {}
    for a, b, _ in segs:
        for c in (a, b):
            count[key(c)] = count.get(key(c), 0) + 1
    ends = [c for a, b, _ in segs for c in (a, b) if count[key(c)] == 1 and c[0] > tol]
    return segs, ends


def _profile_solid(segs, ends, a_pt, a_dir, shift, ext, tol):
    """
    Drehkörper aus dem Profil (360° um die Achse), um 'shift' verschoben. ext > 0 verlängert die offenen Enden
    axial nach außen (zum Neubohren, damit die Bohrung sicher durchgeht); ext = 0 ergibt exakt den Hohlraum.
    """
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    # Kette aufbauen: an einem offenen Ende beginnen
    if not ends:
        return None
    def key(c):
        return (round(c[0] / tol), round(c[1] / tol))
    todo = [list(s) for s in segs]
    chain, cur = [], ends[0]
    while todo:
        nxt = None
        for s in todo:
            if key(s[0]) == key(cur):
                nxt = (s[0], s[1], s[2])
            elif key(s[1]) == key(cur):
                nxt = (s[1], s[0], s[2])
            if nxt:
                todo.remove(s)
                break
        if nxt is None:
            return None                              # Profil nicht zusammenhängend
        chain.append(nxt)
        cur = nxt[1]
    zs = [c[1] for s in chain for c in (s[0], s[1])]
    zmin, zmax = min(zs), max(zs)
    e_r = np.cross(a_dir, [1.0, 0.0, 0.0])
    if np.linalg.norm(e_r) < 1e-6:
        e_r = np.cross(a_dir, [0.0, 1.0, 0.0])
    e_r /= np.linalg.norm(e_r)
    origin = a_pt + shift
    P = lambda c: gp_Pnt(*[float(x) for x in origin + c[1] * a_dir + c[0] * e_r])
    pts_edges = []

    def line(c1, c2):
        if abs(c1[0] - c2[0]) > 1e-12 or abs(c1[1] - c2[1]) > 1e-12:
            pts_edges.append(BRepBuilderAPI_MakeEdge(P(c1), P(c2)).Edge())

    def outward(c):
        return 1.0 if abs(c[1] - zmax) <= abs(c[1] - zmin) else -1.0
    start, end = chain[0][0], chain[-1][1]
    pre = []
    if ext > 0 and start[0] > tol:
        s_out = (start[0], start[1] + outward(start) * ext)
        pre = [(0.0, s_out[1]), s_out]
    elif start[0] > tol:
        pre = [(0.0, start[1])]
    seq_start = pre + [start]
    for a, b in zip(seq_start[:-1], seq_start[1:]):
        line(a, b)
    for a, b, mid in chain:
        if mid is None:
            line(a, b)
        else:
            pts_edges.append(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(P(a), P(mid), P(b)).Value()).Edge())
    post = []
    if end[0] > tol:
        if ext > 0:
            e_out = (end[0], end[1] + outward(end) * ext)
            post = [e_out, (0.0, e_out[1])]
        else:
            post = [(0.0, end[1])]
    seq_end = [end] + post
    for a, b in zip(seq_end[:-1], seq_end[1:]):
        line(a, b)
    # Schluss entlang der Achse
    first = seq_start[0]
    last = seq_end[-1]
    line(last, first)
    w = BRepBuilderAPI_MakeWire()
    for e in pts_edges:
        w.Add(e)
    if not w.IsDone():
        return None
    face = BRepBuilderAPI_MakeFace(w.Wire(), True)
    if not face.IsDone():
        return None
    rev = BRepPrimAPI_MakeRevol(face.Face(), gp_Ax1(gp_Pnt(*[float(x) for x in origin]),
                                                    gp_Dir(*[float(x) for x in a_dir])), 2 * math.pi)
    if not rev.IsDone():
        return None
    sol = _solids(rev.Shape())
    return sol[0] if sol else None


def op_move_hole(solid, face_ids, vec):
    """
    Bohrung/Tasche verschieben – drei Wege, der schnellste passende wird genommen:
      1. Rotationssymmetrische Bohrung mit planen, senkrechten Rändern (Zylinder, Fasen, Senkungen, Radien, Stufen,
         Böden): Hohlraum exakt als Drehkörper aus dem Profil, damit füllen (Glue, liegt im Hohlraum) und an der
         Zielstelle neu bohren. Rapid, Fase/Senkung wandern mit.
      2. Reine Zylinderbohrung mit schräg/gekrümmt auslaufenden Rändern: Bohrungswand bis knapp vor die Achse
         aufdicken (folgt dem Rand exakt) + dünner Kern, füllen, neu bohren.
      3. Sonst (Taschen, beliebige Merkmale): Merkmal entfernen (Defeaturing), den aufgefüllten Bereich verschieben
         und wieder abziehen.
    """
    v = np.asarray(vec, dtype=float)
    if np.linalg.norm(v) < 1e-9:
        raise GeometryEditError("Die Verschiebung ist 0.")
    old = ordered_faces(solid)
    feat = [old[i] for i in face_ids]
    hist = _History(old)
    cut = None
    axis = None
    for f in feat:
        axis = _axis_of(f)
        if axis is not None:
            break
    if axis is not None:
        tol = 1e-5 * _diag(solid)
        prof = _rotational_profile(feat, axis[0], axis[1], tol)
        if prof is not None and prof[1]:
            segs, ends = prof
            r_max = max(max(a[0], b[0]) for a, b, _ in segs)
            plug = _profile_solid(segs, ends, axis[0], axis[1], np.zeros(3), 0.0, tol)
            # Bohrer über die offenen Enden hinaus verlängert, bei Verschiebung entlang der Achse zusätzlich um diese:
            # sonst bliebe das Ende einer Durchgangsbohrung zugefüllt (Bohrung wird kürzer)
            drill = _profile_solid(segs, ends, axis[0], axis[1], v, 0.5 * r_max + abs(float(np.dot(v, axis[1]))), tol)
            if plug is not None and drill is not None:
                try:
                    fu = _boolean("fuse", solid, plug, glue=True)
                    hist.apply(fu)
                    cut = _boolean("cut", fu.Shape(), drill)
                    hist.apply(cut)
                except GeometryEditError:
                    hist, cut = _History(old), None
    if cut is None:
        cyl = _cylindrical_hole(feat)
        if cyl is not None:
            r, p0, d0, t0, t1 = cyl
            # Füllung, die dem Bohrungsrand exakt folgt (auch bei schräg/gekrümmt auslaufenden Bohrungen): Bohrungs-
            # wand bis knapp vor die Achse aufdicken; nur der dünne Kern (10 % des Radius) ist ein einfacher Zylinder
            tube = _thicken_body(feat, 0.95 * r)
            core = _cylinder_solid(0.10 * r, p0, d0, t0, t1)
            fu = _boolean("fuse", solid, _union(tube + [core]), glue=True)
            hist.apply(fu)
            ext = 0.5 * r + abs(float(np.dot(v, d0)))     # neue Bohrung länger (auch bei Verschiebung entlang der Achse)
            drill = _cylinder_solid(r, p0 + v, d0, t0 - ext, t1 + ext)
            cut = _boolean("cut", fu.Shape(), drill)
            hist.apply(cut)
    if cut is None:
        d = _defeature(solid, feat)
        filled = d.Shape()
        # entfernter Bereich = aufgefülltes Bauteil minus Original
        c = _boolean("cut", filled, solid)
        if _volume(c.Shape()) <= 1e-9:
            raise GeometryEditError("Die Auswahl ist keine Bohrung oder Tasche (kein Hohlraum gefunden).")
        tr = gp_Trsf()
        tr.SetTranslation(gp_Vec(*[float(x) for x in v]))
        moved = BRepBuilderAPI_Transform(c.Shape(), tr, True).Shape()
        cut = _boolean("cut", filled, moved)
        hist.apply(d)
        hist.apply(cut)
    expected = {}
    for i in face_ids:
        p, _ = face_anchor(old[i])
        expected[i] = (p + v, _surface_type(old[i]))
    return _finish(cut.Shape(), hist, old, expected)


def op_hole_diameter(solid, face_ids, new_diameter):
    old = ordered_faces(solid)
    cyl = [(i, cylinder_info(old[i])) for i in face_ids]
    cyl = [(i, c) for i, c in cyl if c is not None]
    if not cyl:
        raise GeometryEditError("Bitte die Zylinderfläche der Bohrung (bzw. des Zapfens) wählen.")
    r0, _, _, is_hole = cyl[0][1]
    if any(abs(c[0] - r0) > 1e-6 * max(r0, 1) for _, c in cyl):
        raise GeometryEditError("Die gewählten Zylinderflächen haben unterschiedliche Radien.")
    r1 = 0.5 * float(new_diameter)
    if r1 <= 0:
        raise GeometryEditError("Der Durchmesser muss positiv sein.")
    t = (r0 - r1) if is_hole else (r1 - r0)           # t > 0: Material dazu
    return op_thicken(solid, [i for i, _ in cyl], t)


def _fillet_builder(solid, edge_ids, r1, r2=None):
    """MakeFillet mit den Kanten (Kette je einmal); r2 gesetzt: linearer Verlauf r1 (Kettenanfang) -> r2 (Kettenende)."""
    edges = ordered_edges(solid)
    mf = BRepFilletAPI_MakeFillet(solid)
    for i in edge_ids:
        if mf.Contour(edges[i]) == 0:            # schon über die Tangentenkette einer anderen Kante enthalten
            if r2 is None:
                mf.Add(float(r1), edges[i])
            else:
                mf.Add(float(r1), float(r2), edges[i])
    return mf


def fillet_ends(solid, edge_ids):
    """
    Anfang und Ende der Kantenketten, wie sie der Verrundungsalgorithmus sieht: Liste (Anfangspunkt, Endpunkt,
    geschlossen?) je Kette. Bei einem Radienverlauf gilt R1 am Anfang, R2 am Ende (das Fenster zeigt beide Punkte).
    """
    mf = _fillet_builder(solid, edge_ids, 1.0)
    out = []
    for ic in range(1, mf.NbContours() + 1):
        fv, lv = mf.FirstVertex(ic), mf.LastVertex(ic)
        p0, p1 = BRep_Tool.Pnt_s(fv), BRep_Tool.Pnt_s(lv)
        out.append((np.array([p0.X(), p0.Y(), p0.Z()]), np.array([p1.X(), p1.Y(), p1.Z()]), bool(fv.IsSame(lv))))
    return out


def op_add_fillet(solid, edge_ids, radius, radius2=None, swap=False):
    """
    Kanten verrunden. Nur radius: konstanter Radius. radius2 gesetzt: linearer Verlauf von radius am Anfang der Kante
    (bzw. Kantenkette) zu radius2 am Ende; swap vertauscht die beiden Enden. Geschlossene Ketten (z.B. Bohrungsrand)
    haben kein Ende – dort ist nur ein konstanter Radius möglich.
    """
    radius = float(radius)
    if radius <= 0 or (radius2 is not None and float(radius2) <= 0):
        raise GeometryEditError("Der Radius muss positiv sein.")
    r1, r2 = radius, (None if radius2 is None or abs(float(radius2) - radius) < 1e-12 else float(radius2))
    if r2 is not None and swap:
        r1, r2 = r2, r1
    old = ordered_faces(solid)
    mf = _fillet_builder(solid, edge_ids, r1, r2)
    if r2 is not None:
        for ic in range(1, mf.NbContours() + 1):
            if mf.FirstVertex(ic).IsSame(mf.LastVertex(ic)):
                raise GeometryEditError("Eine geschlossene Kantenkette (z.B. Bohrungsrand) hat keinen Anfang und kein "
                                        "Ende – dort ist nur ein konstanter Radius möglich.")
    try:
        mf.Build()
    except Exception:
        pass
    if not mf.IsDone():
        raise GeometryEditError("Die Kanten lassen sich mit diesem Radius nicht verrunden (Radius zu groß?).")
    hist = _History(old)
    hist.apply(mf)
    return _finish(mf.Shape(), hist, old)


def op_add_chamfer(solid, edge_ids, d1, d2=None, angle=None, flip=False):
    """
    Kanten fasen. Nur d1: gleicher Abstand auf beiden Seiten. d1 + d2: zwei Abstände. d1 + angle (Grad): Abstand
    und Winkel. Bei zwei Abständen bzw. Winkel bezieht sich d1 auf die erste angrenzende Fläche, flip tauscht.
    """
    d1 = float(d1)
    if d1 <= 0 or (d2 is not None and float(d2) <= 0):
        raise GeometryEditError("Die Fasenabstände müssen positiv sein.")
    if angle is not None and not (0.0 < float(angle) < 90.0):
        raise GeometryEditError("Der Fasenwinkel muss zwischen 0° und 90° liegen.")
    old = ordered_faces(solid)
    edges = ordered_edges(solid)
    e2f = _edge_face_map(solid)
    mc = BRepFilletAPI_MakeChamfer(solid)
    for i in edge_ids:
        e = edges[i]
        if mc.Contour(e) != 0:
            continue
        adj = []
        k = e2f.FindIndex(e)
        if k > 0:
            for f in e2f.FindFromIndex(k):
                if all(not f.IsSame(g) for g in adj):
                    adj.append(f)
        f = adj[1] if flip and len(adj) > 1 else (adj[0] if adj else None)
        if angle is not None and f is not None:
            mc.AddDA(d1, math.radians(float(angle)), e, TopoDS.Face(f))
        elif d2 is not None and abs(float(d2) - d1) > 1e-12 and f is not None:
            mc.Add(d1, float(d2), e, TopoDS.Face(f))
        else:
            mc.Add(d1, e)
    try:
        mc.Build()
    except Exception:
        pass
    if not mc.IsDone():
        raise GeometryEditError("Die Kanten lassen sich mit diesen Werten nicht fasen (Fase zu groß?).")
    hist = _History(old)
    hist.apply(mc)
    return _finish(mc.Shape(), hist, old)


def _rot_about(p, a_pt, a_dir, ang):
    """Punkt p um die Gerade (a_pt, a_dir) im Rechtsschraubensinn um ang (rad) drehen (Rodrigues)."""
    k = np.asarray(a_dir, dtype=float)
    k = k / np.linalg.norm(k)
    v = np.asarray(p, dtype=float) - a_pt
    return a_pt + v * math.cos(ang) + np.cross(k, v) * math.sin(ang) + k * np.dot(k, v) * (1.0 - math.cos(ang))


def straight_boundary_edges(solid, face_ids):
    """
    Gerade Randkanten der gewählten Flächen als mögliche Drehachsen: Liste (Kantenindex, Anfangspunkt, Richtung,
    Länge). Kanten, die zwei gewählte Flächen verbinden (innere Trennlinien), entfallen.
    """
    faces = ordered_faces(solid)
    edges = ordered_edges(solid)
    emap = TopTools_IndexedMapOfShape()
    for e in edges:
        emap.Add(e)
    count = {}
    for i in face_ids:
        for e in _boundary_edges(faces[i]):
            k = emap.FindIndex(e) - 1
            count[k] = count.get(k, 0) + 1
    out = []
    for k, n in sorted(count.items()):
        c = BRepAdaptor_Curve(edges[k])
        if n != 1 or c.GetType() != GeomAbs_Line:
            continue
        p0, p1 = _vec(c.Value(c.FirstParameter())), _vec(c.Value(c.LastParameter()))
        ln = float(np.linalg.norm(p1 - p0))
        if ln > 1e-9:
            out.append((k, p0, (p1 - p0) / ln, ln))
    return out


def op_tilt_face(solid, face_ids, axis_point, axis_dir, angle):
    """
    Ebene Fläche(n) um eine Achse in der Fläche neigen (Winkel in Grad, positiv im Rechtsschraubensinn um axis_dir).
    Die Fläche dreht sich starr um die Achse; die Nachbarflächen werden verlängert bzw. gekürzt
    (BRepOffsetAPI_DraftAngle mit der Neutralebene durch die Achse). Dreht die Fläche nach außen, kommt ein Keil
    Material dazu, sonst fällt er weg. Die Achse muss in der Flächenebene liegen und am Rand oder außerhalb der Fläche
    verlaufen (nicht durch sie hindurch).
    """
    ang = float(angle)
    if not (0.0 < abs(ang) < 89.0):
        raise GeometryEditError("Der Drehwinkel muss zwischen 0° und 89° liegen (Betrag).")
    old = ordered_faces(solid)
    faces = [old[i] for i in face_ids]
    if not faces:
        raise GeometryEditError("Keine Fläche gewählt.")
    diag = _diag(solid)
    a = _unit(axis_dir, "Die Drehachse")
    a_pt = np.asarray(axis_point, dtype=float)
    anchors = []
    for f in faces:
        if _surface_type(f) != GeomAbs_Plane:
            raise GeometryEditError("Drehen geht nur bei ebenen Flächen.")
        anchors.append(face_anchor(f))
    n = anchors[0][1]
    for p, nn in anchors[1:]:
        if np.linalg.norm(nn - n) > 1e-6 or abs(float(np.dot(p - anchors[0][0], n))) > 1e-5 * diag:
            raise GeometryEditError("Die gewählten Flächen liegen nicht in einer Ebene.")
    if abs(float(np.dot(a, n))) > 1e-4:
        raise GeometryEditError("Die Drehachse liegt nicht in der Fläche (sie muss senkrecht zur Flächennormale "
                                "verlaufen, z.B. eine Kante der Fläche).")
    a_pt = a_pt - float(np.dot(a_pt - anchors[0][0], n)) * n          # Achspunkt in die Flächenebene
    d = np.cross(n, a)                                                # in der Fläche, senkrecht zur Achse
    side = []
    for f in faces:
        for e in _boundary_edges(f):
            c = BRepAdaptor_Curve(e)
            for u in np.linspace(c.FirstParameter(), c.LastParameter(), 12):
                side.append(float(np.dot(_vec(c.Value(float(u))) - a_pt, d)))
    tol = 1e-4 * diag
    if min(side) < -tol and max(side) > tol:
        raise GeometryEditError("Die Drehachse verläuft durch die Fläche. Bitte eine Achse am Rand oder außerhalb "
                                "wählen (z.B. eine Randkante der Fläche).")
    d_dir = gp_Dir(*[float(x) for x in d])
    neutral = gp_Pln(gp_Pnt(*[float(x) for x in a_pt]), d_dir)
    da = BRepOffsetAPI_DraftAngle(solid)
    try:
        for f in faces:
            da.Add(f, d_dir, -math.radians(ang), neutral)      # Höhe über der Fläche = s·tan(ang), s = Abstand längs d
        da.Build()
    except Exception:
        raise GeometryEditError("Die Fläche lässt sich so nicht neigen (Nachbarflächen können nicht angepasst werden).")
    if not da.IsDone():
        raise GeometryEditError("Die Fläche lässt sich so nicht neigen (Nachbarflächen können nicht angepasst werden, "
                                "Winkel zu groß?).")
    expected = {}
    for i, (p, _) in zip(face_ids, anchors):
        expected[i] = (_rot_about(p, a_pt, a, math.radians(ang)), GeomAbs_Plane)
    hist = _History(old)
    hist.apply(da)
    return _finish(da.Shape(), hist, old, expected)


def op_offset(solid, face_ids, dist):
    """Flächen-Offset; face_ids leer = ganzes Bauteil. Experimentell: scheitert oft an Freiformflächen."""
    dist = float(dist)
    if abs(dist) < 1e-9:
        raise GeometryEditError("Der Wert ist 0.")
    old = ordered_faces(solid)
    mo = BRepOffset_MakeOffset()
    mo.Initialize(solid, dist if not face_ids else 0.0, 1e-5, BRepOffset_Skin, False, False, GeomAbs_Intersection, False)
    for i in face_ids:
        mo.SetOffsetOnFace(old[i], dist)
    try:
        mo.MakeOffsetShape()
    except Exception:
        raise GeometryEditError("Offset nicht möglich (OCCT-Fehler). Alternative: 'Aufdicken / Abtragen'.")
    if not mo.IsDone():
        raise GeometryEditError("Offset nicht möglich. Bei Freiformflächen und Übergängen klappt das oft nicht – "
                                "Alternative: 'Aufdicken / Abtragen'.")
    shape = mo.Shape()
    if not BRepCheck_Analyzer(shape).IsValid():
        raise GeometryEditError("Offset liefert eine ungültige Geometrie. Alternative: 'Aufdicken / Abtragen'.")
    # Zuordnung über die erwartete Lage (der Offset-Algorithmus baut alle Flächen neu auf)
    sel = set(face_ids) if face_ids else set(range(len(old)))
    expected = {}
    for i, f in enumerate(old):
        p, n = face_anchor(f)
        expected[i] = (p + (dist * n if i in sel else 0.0), _surface_type(f))
    hist = _History(old)
    hist.images = {i: [] for i in range(len(old))}
    return _finish(shape, hist, old, expected)


def _plane_basis(face):
    """(Ankerpunkt, Normale) einer ebenen Fläche, sonst None."""
    if _surface_type(face) != GeomAbs_Plane:
        return None
    return face_anchor(face)


def _section_edges(face, plane_pt, plane_n, size):
    """Schnittkanten der Fläche mit einer Ebene (Punkt, Normale)."""
    pl = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*[float(x) for x in plane_pt]),
                                        gp_Dir(*[float(x) for x in plane_n])),
                                 -size, size, -size, size).Face()
    sec = BRepAlgoAPI_Section(face, pl)
    sec.Build()
    if not sec.IsDone():
        return []
    return ordered_edges(sec.Shape())


def _unit(v, what):
    v = np.asarray(v, dtype=float)
    ln = float(np.linalg.norm(v))
    if ln < 1e-12:
        raise GeometryEditError(f"{what} ist der Nullvektor.")
    return v / ln


def _shape_tool_face(face, mode, p):
    """Werkzeugfläche (Rechteck bzw. Kreis) in der Ebene der ebenen Fläche."""
    pt, n = face_anchor(face)
    c = np.asarray(p["center"], dtype=float)
    c = c - float(np.dot(c - pt, n)) * n                          # Mittelpunkt in die Flächenebene projizieren
    if mode == "circle":
        r = float(p["radius"])
        if r <= 0:
            raise GeometryEditError("Der Radius muss größer als 0 sein.")
        edge = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(*[float(x) for x in c]), gp_Dir(*[float(x) for x in n])), r)).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
    else:
        w, h = (float(x) for x in p["size"])
        if w <= 0 or h <= 0:
            raise GeometryEditError("Breite und Höhe müssen größer als 0 sein.")
        hint = np.asarray(p.get("u_hint") or [1.0, 0.0, 0.0], dtype=float)
        u = hint - float(np.dot(hint, n)) * n
        if np.linalg.norm(u) < 1e-6:
            hint = np.array([0.0, 1.0, 0.0])
            u = hint - float(np.dot(hint, n)) * n
        u = u / np.linalg.norm(u)
        v = np.cross(n, u)
        a = math.radians(float(p.get("angle") or 0.0))
        u, v = math.cos(a) * u + math.sin(a) * v, -math.sin(a) * u + math.cos(a) * v
        corners = [c + sx * 0.5 * w * u + sy * 0.5 * h * v for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        mw = BRepBuilderAPI_MakeWire()
        for k in range(4):
            a_, b_ = corners[k], corners[(k + 1) % 4]
            mw.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*[float(x) for x in a_]), gp_Pnt(*[float(x) for x in b_])).Edge())
        wire = mw.Wire()
    return BRepBuilderAPI_MakeFace(wire, True).Face()


def op_split_face(solid, face_ids, p):
    """
    Fläche(n) teilen (Randbedingung nur auf einem Teil). Die Geometrie bleibt gleich, die Fläche bekommt Trennkanten
    (BRepAlgoAPI_Splitter mit Kanten als Werkzeug: das Volumen wird nicht geteilt, nur die Flächen).
    Arten (p["mode"]):
      plane   Ebene (p["point"], p["normal"]): Schnitt mit den gewählten Flächen
      line    Linie (p["point"], p["direction"]) auf der Fläche: Ebene durch die Linie senkrecht zur Fläche
      rect    Rechteck (p["center"], p["size"] = (Breite, Höhe), p["angle"] in °, p["u_hint"] = Bezugsrichtung für
              die Breite) auf einer ebenen Fläche
      circle  Kreis (p["center"], p["radius"]) auf einer ebenen Fläche
    Die Trennkanten werden auf die gewählten Flächen beschnitten, andere Flächen in derselben Ebene bleiben ungeteilt.
    """
    mode = p.get("mode", "plane")
    if mode not in ("plane", "line", "rect", "circle"):
        raise GeometryEditError(f"Unbekannte Teilungsart: {mode}")
    old = ordered_faces(solid)
    faces = [old[i] for i in face_ids]
    if not faces:
        raise GeometryEditError("Keine Fläche gewählt.")
    size = 10.0 * _diag(solid)
    tools = []
    for f in faces:
        if mode == "plane":
            tools += _section_edges(f, p["point"], _unit(p["normal"], "Die Ebenennormale"), size)
        elif mode == "line":
            basis = _plane_basis(f)
            if basis is None:
                raise GeometryEditError("Teilen entlang einer Linie geht nur auf ebenen Flächen "
                                        "(bei gekrümmten Flächen die Art 'Ebene' wählen).")
            d = _unit(p["direction"], "Die Linienrichtung")
            nrm = np.cross(d, basis[1])
            if np.linalg.norm(nrm) < 1e-6:
                raise GeometryEditError("Die Linie steht senkrecht auf der Fläche – sie liegt nicht in der Fläche.")
            tools += _section_edges(f, p["point"], _unit(nrm, "Die Ebenennormale"), size)
        else:
            if _plane_basis(f) is None:
                raise GeometryEditError("Rechteck und Kreis gehen nur auf ebenen Flächen.")
            tf = _shape_tool_face(f, mode, p)
            com = BRepAlgoAPI_Common(f, tf)
            com.Build()
            if not com.IsDone() or not ordered_faces(com.Shape()):
                continue
            tools += ordered_edges(com.Shape())
    if not tools:
        raise GeometryEditError("Die Trennlinie schneidet die gewählte Fläche nicht.")
    sp = BRepAlgoAPI_Splitter()
    la, lt = List_TopoDS_Shape(), List_TopoDS_Shape()
    la.Append(solid)
    for e in tools:
        lt.Append(e)
    sp.SetArguments(la)
    sp.SetTools(lt)
    sp.SetRunParallel(True)
    sp.SetFuzzyValue(1e-5)
    sp.Build()
    if not sp.IsDone():
        raise GeometryEditError("Die Fläche ließ sich nicht teilen.")
    hist = _History(old)
    hist.apply(sp)
    shape = sp.Shape()
    new_faces = ordered_faces(shape)
    new_idx = hist.to_indices(new_faces)
    if not any(len(new_idx[i]) > 1 for i in face_ids):
        raise GeometryEditError("Die Fläche wurde nicht geteilt (die Linie bzw. Form liegt außerhalb oder überdeckt "
                                "die ganze Fläche).")
    return _finish(shape, hist, old)


# ----------------------------------------------------------------------------------------------
# Skizze auf einer ebenen Fläche (Fläche teilen): lokales Koordinatensystem an einer Bezugskante
# ----------------------------------------------------------------------------------------------
def sketch_frame(origin, u, normal, toward):
    """
    Lokales Koordinatensystem einer ebenen Fläche: Ursprung origin, Achse u (in die Fläche projiziert) entlang der
    Bezugskante, Achse v senkrecht dazu in der Fläche und zwar zur Seite von toward (z.B. Flächenschwerpunkt), sodass
    der Abstand von der Bezugskante positiv in die Fläche hinein zählt. Rückgabe {"o", "u", "v", "n"}.
    """
    n = _unit(normal, "Die Flächennormale")
    u = np.asarray(u, dtype=float)
    u = _unit(u - float(np.dot(u, n)) * n, "Die Kantenrichtung")
    v = np.cross(n, u)
    o = np.asarray(origin, dtype=float)
    if float(np.dot(v, np.asarray(toward, dtype=float) - o)) < 0.0:
        v = -v
    return {"o": o, "u": u, "v": v, "n": n}


def sketch_point(fr, a, b):
    """Punkt im Rahmen zu den lokalen Koordinaten (a entlang der Bezugskante, b von ihr in die Fläche)."""
    return fr["o"] + float(a) * fr["u"] + float(b) * fr["v"]


def sketch_coords(fr, p):
    """Lokale Koordinaten (a, b) eines Punkts im Rahmen (die Komponente entlang der Normalen entfällt)."""
    d = np.asarray(p, dtype=float) - fr["o"]
    return float(np.dot(d, fr["u"])), float(np.dot(d, fr["v"]))


def sketch_split_params(fr, mode, a, b, w=0.0, h=0.0, r=0.0, angle=0.0):
    """
    Parameter für op_split_face aus Skizzenmaßen (ohne "faces"), alles relativ zur Bezugskante:
      rect    Ecke bei (a, b), Breite w entlang der Kante, Höhe h senkrecht dazu (in die Fläche)
      circle  Mittelpunkt (a, b), Radius r
      line    Punkt (a, b), Winkel angle (°) zur Bezugskante; 0° = parallel im Abstand b, 90° = senkrecht bei a
    Die Richtung der Bezugskante geht als u_hint ein, die Drehung bleibt 0: das Rechteck liegt exakt an der Kante.
    """
    if mode == "rect":
        return {"mode": "rect", "center": [float(x) for x in sketch_point(fr, a + 0.5 * w, b + 0.5 * h)],
                "size": [float(w), float(h)], "angle": 0.0, "u_hint": [float(x) for x in fr["u"]]}
    if mode == "circle":
        return {"mode": "circle", "center": [float(x) for x in sketch_point(fr, a, b)], "radius": float(r)}
    if mode == "line":
        t = math.radians(float(angle))
        d = math.cos(t) * fr["u"] + math.sin(t) * fr["v"]
        return {"mode": "line", "point": [float(x) for x in sketch_point(fr, a, b)],
                "direction": [float(x) for x in d]}
    raise GeometryEditError(f"Unbekannte Skizzenart: {mode}")


def edge_polyline(edge, n=24):
    """Punkte (n, 3) entlang einer Kante (für Anzeige und Einrasten)."""
    c = BRepAdaptor_Curve(edge)
    us = np.linspace(c.FirstParameter(), c.LastParameter(), n)
    return np.array([[q.X(), q.Y(), q.Z()] for q in (c.Value(float(u)) for u in us)])


def sketch_snap_points(face_wrapped, n=24):
    """
    Einrastpunkte und Randlinien einer Fläche: ([(Punkt, Art)], [Polylinie je Randkante]). Arten: "Ecke" (Kantenenden),
    "Mitte" (Kantenmitte nach Bogenlänge), "Mittelpunkt" (Kreis- und Bogenkanten, z.B. Bohrungsmitte). Die Randkanten
    enthalten auch die Trennlinien früherer Teilungen.
    """
    pts, polys = [], []
    for e in _boundary_edges(face_wrapped):
        c = BRepAdaptor_Curve(e)
        poly = edge_polyline(e, n)
        polys.append(poly)
        seg = np.linalg.norm(np.diff(poly, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        if s[-1] < 1e-12:
            continue
        closed = float(np.linalg.norm(poly[0] - poly[-1])) < 1e-9 * max(s[-1], 1.0)
        if not closed:
            pts.append((poly[0], "Ecke"))
            pts.append((poly[-1], "Ecke"))
            pts.append((_vec(c.Value(0.5 * (c.FirstParameter() + c.LastParameter()))), "Mitte"))   # Gerade, Kreisbogen exakt
        if c.GetType() == GeomAbs_Circle:
            pts.append((_vec(c.Circle().Location()), "Mittelpunkt"))
    return pts, polys


def op_subtract(solid, werkzeug_pfad):
    """
    Boolesche Differenz: das Werkzeugbauteil A (Datei werkzeug_pfad, bleibt unverändert) wird von diesem Bauteil B
    abgezogen (z. B. Bolzen von Platte = Bohrung). Flächen, die der Schnitt nur beschneidet oder teilt, behalten
    ihre Randbedingungen (Flächenhistorie des Schnitts); ganz entfernte Flächen gelten als gelöscht, die Wand der
    entstehenden Aussparung ist neu. Berühren sich A und B nur oder liegen getrennt, bleibt das Volumen gleich:
    das ist ein Fehler mit klarer Meldung.
    """
    werkzeug = read_brep(werkzeug_pfad)
    if not _solids(werkzeug):
        raise GeometryEditError("Das Werkzeug-Bauteil enthält keinen Volumenkörper.")
    old = ordered_faces(solid)
    v0 = _volume(solid)
    alg = _boolean("cut", solid, werkzeug)
    shape = alg.Shape()
    if not _solids(shape):
        raise GeometryEditError("Das Werkzeug-Bauteil füllt das ganze Bauteil aus – es bliebe nichts übrig.")
    hist = _History(old)
    hist.apply(alg)
    gone = {i for i, f in enumerate(old) if alg.IsDeleted(f)}
    res = _finish(shape, hist, old, removed=gone)
    if abs(res[3] - v0) <= 1e-7 * v0:
        raise GeometryEditError("Die beiden Bauteile schneiden sich nicht (sie liegen getrennt oder berühren sich nur) "
                                "– es gibt nichts abzuziehen.")
    return res


OPERATIONS = {
    "subtract": lambda s, p: op_subtract(s, p["tool_brep"]),
    "split_face": lambda s, p: op_split_face(s, p["faces"], p),
    "thicken": lambda s, p: op_thicken(s, p["faces"], p["value"]),
    "remove_faces": lambda s, p: op_remove_faces(s, p["faces"]),
    "move_hole": lambda s, p: op_move_hole(s, p["faces"], p["vector"]),
    "hole_diameter": lambda s, p: op_hole_diameter(s, p["faces"], p["value"]),
    "add_fillet": lambda s, p: op_add_fillet(s, p["edges"], p["value"], p.get("value2"), bool(p.get("swap"))),
    "tilt_face": lambda s, p: op_tilt_face(s, p["faces"], p["axis_point"], p["axis_dir"], p["angle"]),
    "add_chamfer": lambda s, p: op_add_chamfer(s, p["edges"], p["value"], p.get("value2"), p.get("angle"),
                                               bool(p.get("flip"))),
    "offset": lambda s, p: op_offset(s, p.get("faces") or [], p["value"]),
}


def run_operation_full(solid, op, params):
    """Operation direkt ausführen -> (neues Solid, mapping, changed, Volumen des Ergebnisses)."""
    if op not in OPERATIONS:
        raise GeometryEditError(f"Unbekannte Operation: {op}")
    return OPERATIONS[op](solid, params)


def run_operation(solid, op, params):
    """Operation direkt ausführen -> (neues Solid, {alter Index: [neue Indizes]}, [geänderte neue Indizes])."""
    return run_operation_full(solid, op, params)[:3]


# ----------------------------------------------------------------------------------------------
# Datei-Austausch und Arbeitsprozess
# ----------------------------------------------------------------------------------------------
def write_brep(shape, path):
    """Binär und ohne Triangulierung (am Messhalterung-Teil 0,8 s -> 0,03 s gegenüber dem Text-BRep mit Triangulierung)."""
    BinTools.Write_s(shape, path, False, False, BinTools_FormatVersion.BinTools_FormatVersion_CURRENT)


def read_brep(path):
    s = TopoDS_Shape()
    BinTools.Read_s(s, path)
    solids = _solids(s)
    return solids[0] if solids else s


def _worker_main(req_q, resp_q):
    while True:
        req = req_q.get()
        if req is None:
            break
        job_id, op, in_path, out_path, params = req
        try:
            solid = read_brep(in_path)
            v0 = params.get("volume_old")
            if v0 is None:                       # nur beim ersten Mal; danach liefert das Fenster den Wert mit
                v0 = _volume(solid)
            shape, mapping, changed, v1 = run_operation_full(solid, op, params)
            write_brep(shape, out_path)
            resp_q.put((job_id, "ok", {"mapping": mapping, "changed": changed, "volume_old": v0,
                                       "volume_new": v1}))
        except GeometryEditError as e:
            resp_q.put((job_id, "error", str(e)))
        except Exception as e:
            traceback.print_exc()
            resp_q.put((job_id, "error", f"Interner Fehler: {e}"))


class GeometryWorker:
    """
    Dauerhafter Arbeitsprozess für Geometrieoperationen (spart das Laden von OCCT je Operation).
    start() startet den Prozess vorab (das Fenster ruft es beim Öffnen auf, damit die erste Operation nicht auf das
    Laden von OCCT wartet), submit() startet eine Operation, poll() fragt das Ergebnis ab (nicht blockierend),
    cancel() beendet den Prozess.
    """

    def __init__(self):
        self._ctx = mp.get_context("spawn")
        self._proc = None
        self._req = self._resp = None
        self._job = 0
        self._tmp = tempfile.mkdtemp(prefix="geoedit_")
        self.current = None              # (job_id, out_path, Startzeit)

    def _ensure(self):
        if self._proc is None or not self._proc.is_alive():
            self._req, self._resp = self._ctx.Queue(), self._ctx.Queue()
            self._proc = self._ctx.Process(target=_worker_main, args=(self._req, self._resp), daemon=True)
            self._proc.start()

    def start(self):
        self._ensure()

    def submit(self, solid, op, params):
        import time
        self._ensure()
        self._job += 1
        in_path = os.path.join(self._tmp, f"in_{self._job}.bin")
        out_path = os.path.join(self._tmp, f"out_{self._job}.bin")
        write_brep(solid, in_path)
        self._req.put((self._job, op, in_path, out_path, params))
        self.current = (self._job, out_path, time.time())
        return self._job

    def elapsed(self):
        import time
        return time.time() - self.current[2] if self.current else 0.0

    def poll(self):
        """None = läuft noch; sonst ("ok", Solid, Info) oder ("error", None, Meldung)."""
        if self.current is None:
            return None
        if self._proc is not None and not self._proc.is_alive():
            self.current = None
            return ("error", None, "Der Geometrieprozess ist abgestürzt.")
        try:
            job_id, status, payload = self._resp.get_nowait()
        except queue.Empty:
            if self.elapsed() > TIMEOUT_S:
                self.cancel()
                return ("error", None, f"Abgebrochen: die Operation dauerte länger als {TIMEOUT_S:.0f} s.")
            return None
        if job_id != self.current[0]:
            return None                     # Antwort einer abgebrochenen Operation
        out_path = self.current[1]
        self.current = None
        if status != "ok":
            return ("error", None, payload)
        return ("ok", read_brep(out_path), payload)

    def cancel(self):
        self.current = None
        if self._proc is not None and self._proc.is_alive():
            self._proc.kill()
            self._proc.join(2)
        self._proc = None

    def shutdown(self):
        try:
            if self._proc is not None and self._proc.is_alive():
                self._req.put(None)
                self._proc.join(2)
        except Exception:
            pass
        self.cancel()
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)
