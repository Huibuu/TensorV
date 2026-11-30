"""Flächenzuordnung der Bauteilanzeige (B3): ein Netz je Bauteil mit Zellfeld „face_id“ (Fläche je Dreieck) und Zell-Locator.

Die Hover-Hervorhebung fand die Fläche früher über die Hüllquader aller B-Rep-Flächen und `distance_to` je Kandidat
(66–129 ms je Suche, bis 328 ms; Doku 33 § B3). Hier liest man die Fläche direkt aus der nächsten Zelle des Netzes
(Locator, O(log n)), die Hervorhebung ist ein Auszug der Zellen dieser Fläche. Das Netz entsteht aus den Dreiecken, die
OpenCASCADE beim Anzeige-Netz schon an die Flächen gehängt hat (ohne neu zu vernetzen); das Rechennetz bleibt unberührt.
"""
import numpy as np
import pyvista as pv
import vtk


def _dreiecke_der_flaeche(face):
    """(Punkte, Dreiecke) einer build123d-Fläche aus der vorhandenen Triangulation, sonst None (dann neu vernetzen)."""
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopAbs import TopAbs_REVERSED
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if tri is None:
        return None
    n, m = tri.NbNodes(), tri.NbTriangles()
    if n < 3 or m < 1:
        return None
    tr = None if loc.IsIdentity() else loc.Transformation()
    pts = np.empty((n, 3), dtype=np.float64)
    for i in range(1, n + 1):
        p = tri.Node(i)
        if tr is not None:
            p = p.Transformed(tr)
        pts[i - 1] = (p.X(), p.Y(), p.Z())
    tris = np.empty((m, 3), dtype=np.int64)
    umgekehrt = face.wrapped.Orientation() == TopAbs_REVERSED
    for j in range(1, m + 1):
        a, b, c = tri.Triangle(j).Get()
        tris[j - 1] = (a - 1, c - 1, b - 1) if umgekehrt else (a - 1, b - 1, c - 1)
    return pts, tris


class FlaechenNetz:
    """Alle Flächen EINES Bauteils in einem Netz. `faces` = build123d-Flächen in der Reihenfolge von `shape.faces()`,
    `face_id` (Zellfeld) = Nummer der Fläche (0-basiert innerhalb des Bauteils)."""

    def __init__(self, shape):
        from src.geometry.importer import face_to_polydata
        self.faces = list(shape.faces())
        P, T, ids = [], [], []
        off = 0
        for k, f in enumerate(self.faces):
            d = _dreiecke_der_flaeche(f)
            if d is None:                               # ohne Triangulation: wie bisher einzeln vernetzen
                m = face_to_polydata(f)
                d = (np.asarray(m.points, dtype=np.float64), np.asarray(m.regular_faces, dtype=np.int64)) \
                    if m.n_cells else None
            if d is None:
                continue
            P.append(d[0])
            T.append(d[1] + off)
            ids.append(np.full(len(d[1]), k, dtype=np.int32))
            off += len(d[0])
        self.punkte = np.vstack(P) if P else np.zeros((0, 3))
        self.dreiecke = np.vstack(T) if T else np.zeros((0, 3), dtype=np.int64)
        self.face_id = np.concatenate(ids) if ids else np.zeros(0, dtype=np.int32)
        self.netz = pv.PolyData.from_regular_faces(self.punkte, self.dreiecke) if len(self.dreiecke) else pv.PolyData()
        self.netz.cell_data["face_id"] = self.face_id
        # Zellbereich je Fläche (die Dreiecke einer Fläche liegen hintereinander)
        self._start = np.searchsorted(self.face_id, np.arange(len(self.faces) + 1))
        self._locator = None
        self._auszuege = {}

    def _loc(self):
        if self._locator is None:
            self._locator = vtk.vtkStaticCellLocator()
            self._locator.SetDataSet(self.netz)
            self._locator.BuildLocator()
        return self._locator

    def flaeche_an(self, punkt):
        """Nummer der Fläche, deren Dreieck dem Punkt am nächsten liegt (None ohne Netz)."""
        if not self.netz.n_cells:
            return None
        zelle, sub, d2 = vtk.mutable(0), vtk.mutable(0), vtk.mutable(0.0)
        nah = [0.0, 0.0, 0.0]
        self._loc().FindClosestPoint(list(map(float, punkt)), nah, zelle, sub, d2)
        return int(self.face_id[int(zelle)])

    def auszug(self, i):
        """Netz der Fläche i (für die Hervorhebung), je Fläche einmal gebaut."""
        m = self._auszuege.get(i)
        if m is None:
            a, b = int(self._start[i]), int(self._start[i + 1])
            tri = self.dreiecke[a:b]
            u, inv = np.unique(tri, return_inverse=True)
            m = pv.PolyData.from_regular_faces(self.punkte[u], inv.reshape(-1, 3))
            self._auszuege[i] = m
        return m
