"""
Manipulator für die Schnittebene:
  * 3 Pfeile   – Verschieben entlang der lokalen Achsen (rot/grün = in der Ebene, blau = Ebenennormale)
  * 3 Bögen    – Drehen um die lokalen Achsen
  * Ebene      – halbtransparent mit Rahmen
Der Manipulator wird in einer eigenen Renderer-Ebene gezeichnet (immer sichtbar, nicht verdeckt).
Strg beim Ziehen: Drehung in 15°-Schritten, Verschiebung in runden Schritten.

Bedienung über press()/drag()/release()/hover() mit Displaykoordinaten des Interactors.
on_change(normal, origin, final): final=False während des Ziehens, True beim Loslassen.
"""
import math
import numpy as np
import pyvista as pv
import vtk

AXIS_COLORS = [(0.90, 0.22, 0.21), (0.26, 0.63, 0.28), (0.12, 0.53, 0.90)]
HILITE = (1.0, 0.85, 0.1)


def _rot(axis, ang):
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def _frame_from_normal(n):
    n = np.asarray(n, dtype=np.float64)
    n = n / np.linalg.norm(n)
    # in-plane Achse möglichst an einer Weltachse ausrichten (ruhiges Erscheinungsbild)
    for ref in (np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0])):
        u = np.cross(ref, n)
        if np.linalg.norm(u) > 0.3:
            break
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    return np.column_stack([u, v, n])


class ClipGizmo:
    def __init__(self, plotter, bounds, normal, origin, on_change):
        self.plotter = plotter
        self.on_change = on_change
        self.ren = plotter.renderer
        self.ren_win = plotter.ren_win
        b = np.asarray(bounds, dtype=np.float64).reshape(3, 2)
        self.diag = float(np.linalg.norm(b[:, 1] - b[:, 0])) or 1.0
        self.size = 0.16 * self.diag
        self.R = _frame_from_normal(normal)
        self.o = np.asarray(origin, dtype=np.float64)
        self.visible = True
        self._drag = None
        self._hover = None

        # eigene Renderer-Ebene über der Szene
        if self.ren_win.GetNumberOfLayers() < 2:
            self.ren_win.SetNumberOfLayers(2)
        self.overlay = vtk.vtkRenderer()
        self.overlay.SetLayer(1)
        self.overlay.InteractiveOff()
        self.overlay.SetViewport(self.ren.GetViewport())
        self.ren_win.AddRenderer(self.overlay)
        self._sync_tag = self.overlay.AddObserver("StartEvent", self._sync_camera)

        self.handles = []          # (actor, kind, axis)
        self._hit_paths = {}       # (kind, axis) -> Punktfolge im lokalen System (für die Trefferprüfung)
        s = self.size
        for i in range(3):
            d = np.zeros(3)
            d[i] = 1.0
            arrow = pv.Arrow(start=(0, 0, 0), direction=d, scale=s, tip_length=0.22, tip_radius=0.07, shaft_radius=0.022)
            self._add(arrow, AXIS_COLORS[i], "move", i)
            self._hit_paths[("move", i)] = np.outer(np.linspace(0.12, 1.0, 12), d) * s
        r = 0.72 * s
        # Bogen um Achse i: in der Ebene der beiden anderen Achsen, halbkreisförmig mit Pfeilspitzen
        arcs = {0: (1, 2), 1: (2, 0), 2: (0, 1)}
        for i, (bi, ci) in arcs.items():
            t = np.linspace(-np.pi / 2, np.pi / 2, 64)
            pts = np.zeros((len(t), 3))
            pts[:, ci] = r * np.cos(t)
            pts[:, bi] = r * np.sin(t)
            arc = pv.lines_from_points(pts).tube(radius=0.022 * s, n_sides=12)
            for k, sgn in ((0, -1.0), (-1, 1.0)):
                tang = np.zeros(3)
                tang[ci] = -r * np.sin(t[k])
                tang[bi] = r * np.cos(t[k])
                tang = sgn * tang / np.linalg.norm(tang)
                arc = arc.merge(pv.Cone(center=pts[k] + tang * 0.05 * s, direction=tang, height=0.12 * s,
                                        radius=0.05 * s, resolution=16))
            self._add(arc, AXIS_COLORS[i], "rot", i)
            self._hit_paths[("rot", i)] = pts
        self._center = self._add(pv.Sphere(radius=0.045 * s), (0.85, 0.85, 0.85), None, None, pickable=False)

        # Ebene (in der Hauptszene, tiefenrichtig, nicht anwählbar)
        L = 0.38 * self.diag
        # minimal auf die behaltene Seite versetzt: liegt die Ebene exakt in der Schnittfläche, flimmert diese (Z-Fighting)
        quad = pv.Plane(center=(0, 0, 2e-3 * self.diag), direction=(0, 0, 1), i_size=2 * L, j_size=2 * L,
                        i_resolution=1, j_resolution=1)
        self.plane_actor = self._make_actor(quad, (0.55, 0.75, 1.0), opacity=0.07)
        self.outline_actor = self._make_actor(quad.extract_feature_edges(boundary_edges=True, feature_edges=False,
                                                                         manifold_edges=False, non_manifold_edges=False),
                                              (0.55, 0.75, 1.0), opacity=0.8)
        for a in (self.plane_actor, self.outline_actor):
            a.SetPickable(False)
            a.GetProperty().LightingOff()
            self.ren.AddActor(a)

        self._update_matrices()

    # ------------------------------------------------------------------------------------------
    def _make_actor(self, mesh, color, opacity=1.0):
        m = vtk.vtkPolyDataMapper()
        m.SetInputData(mesh)
        m.ScalarVisibilityOff()
        a = vtk.vtkActor()
        a.SetMapper(m)
        p = a.GetProperty()
        p.SetColor(*color)
        p.SetOpacity(opacity)
        return a

    def _add(self, mesh, color, kind, axis, pickable=True):
        a = self._make_actor(mesh, color)
        a.GetProperty().SetAmbient(0.35)
        a.GetProperty().SetDiffuse(0.75)
        a.SetPickable(pickable)
        self.overlay.AddActor(a)
        self.handles.append((a, kind, axis))
        return a

    def _sync_camera(self, *_):
        self.overlay.GetActiveCamera().DeepCopy(self.ren.GetActiveCamera())
        self.overlay.SetViewport(self.ren.GetViewport())
        self.overlay.ResetCameraClippingRange()

    def _update_matrices(self):
        M = vtk.vtkMatrix4x4()
        for r in range(3):
            for c in range(3):
                M.SetElement(r, c, self.R[r, c])
            M.SetElement(r, 3, self.o[r])
        for a, _, _ in self.handles:
            a.SetUserMatrix(M)
        self.plane_actor.SetUserMatrix(M)
        self.outline_actor.SetUserMatrix(M)

    @property
    def normal(self):
        return self.R[:, 2].copy()

    @property
    def origin(self):
        return self.o.copy()

    def set_plane(self, normal, origin):
        self.R = _frame_from_normal(normal)
        self.o = np.asarray(origin, dtype=np.float64)
        self._update_matrices()

    def set_visible(self, on):
        self.visible = bool(on)
        for a, _, _ in self.handles:
            a.SetVisibility(self.visible)
        self._ebene_zeigen()

    def _ebene_zeigen(self):
        """UI3: die durchsichtige Schnittebene (Fläche + Rand) nur während des Ziehens; im Ruhezustand sähe sie wie ein offenes
        Fenster hinter dem Modell aus (Anwender). Pfeile und Bögen bleiben stehen."""
        an = self.visible and self.dragging
        self.plane_actor.SetVisibility(an)
        self.outline_actor.SetVisibility(an)

    def remove(self):
        try:
            self.overlay.RemoveObserver(self._sync_tag)
            self.overlay.RemoveAllViewProps()
            self.ren_win.RemoveRenderer(self.overlay)
        except Exception:
            pass
        for a in (self.plane_actor, self.outline_actor):
            try:
                self.ren.RemoveActor(a)
            except Exception:
                pass
        self.handles = []

    @property
    def dragging(self):
        return self._drag is not None

    # ------------------------------------------------------------------------------------------
    def _to_display(self, p):
        self.ren.SetWorldPoint(float(p[0]), float(p[1]), float(p[2]), 1.0)
        self.ren.WorldToDisplay()
        d = self.ren.GetDisplayPoint()
        return np.array([d[0], d[1]], dtype=np.float64)

    PICK_PIXELS = 10.0

    def _pick(self, x, y):
        """
        Trefferprüfung in Bildschirmkoordinaten: Abstand der Maus zu den projizierten Pfeilachsen bzw. Bögen.
        Deterministisch und großzügig (dünne Griffe sind mit VTK-Pickern unzuverlässig zu treffen).
        Rückgabe: (handle, Weltpunkt auf dem Griff) oder (None, None).
        """
        if not self.visible or not self.handles:
            return None, None
        m = np.array([x, y], dtype=np.float64)
        best, best_d, best_pt = None, self.PICK_PIXELS, None
        for a, kind, axis in self.handles:
            if kind is None:
                continue
            W = self._hit_paths[(kind, axis)] @ self.R.T + self.o        # lokal -> Welt
            D = np.array([self._to_display(p) for p in W])
            p0, p1 = D[:-1], D[1:]
            seg = p1 - p0
            L2 = np.maximum((seg ** 2).sum(axis=1), 1e-12)
            t = np.clip(((m - p0) * seg).sum(axis=1) / L2, 0.0, 1.0)
            proj = p0 + seg * t[:, None]
            dist = np.linalg.norm(proj - m, axis=1)
            k = int(np.argmin(dist))
            if dist[k] < best_d:
                best_d = dist[k]
                best = (a, kind, axis)
                best_pt = W[k] + (W[k + 1] - W[k]) * t[k]
        return best, best_pt

    def _set_hilite(self, handle):
        if handle is self._hover:
            return False
        if self._hover is not None:
            a, _, axis = self._hover
            a.GetProperty().SetColor(*AXIS_COLORS[axis])
        if handle is not None:
            handle[0].GetProperty().SetColor(*HILITE)
        self._hover = handle
        return True

    def hover(self, x, y):
        """Griff unter der Maus hervorheben. Rückgabe: True, wenn neu gezeichnet werden muss."""
        if self.dragging:
            return False
        h, _ = self._pick(x, y)
        return self._set_hilite(h)

    def press(self, x, y):
        h, pt = self._pick(x, y)
        if h is None:
            return False
        self._set_hilite(h)
        _, kind, axis = h
        self._drag = {"kind": kind, "axis": axis, "p0": np.array([x, y], dtype=np.float64),
                      "R0": self.R.copy(), "o0": self.o.copy(), "q0": pt}
        self._ebene_zeigen()
        return True

    def drag(self, x, y, snap=False):
        if not self.dragging:
            return
        g = self._drag
        m = np.array([x, y], dtype=np.float64) - g["p0"]
        a = g["R0"][:, g["axis"]]
        if g["kind"] == "move":
            L = self.size
            dvec = self._to_display(g["o0"] + a * L) - self._to_display(g["o0"])
            if np.dot(dvec, dvec) < 25.0:                  # Achse zeigt fast auf den Betrachter
                dvec = np.array([0.0, 40.0])
            t = float(np.dot(m, dvec) / np.dot(dvec, dvec) * L)
            if snap:
                step = 10.0 ** round(math.log10(self.diag / 100.0))
                t = round(t / step) * step
            self.o = g["o0"] + a * t
            self.R = g["R0"]
        else:
            r = g["q0"] - g["o0"]
            r = r - a * np.dot(r, a)
            rr = float(np.linalg.norm(r)) or 0.72 * self.size
            tang = np.cross(a, r / rr) if np.linalg.norm(r) > 0 else g["R0"][:, (g["axis"] + 1) % 3]
            half = 0.5 * rr
            dvec = self._to_display(g["q0"] + tang * half) - self._to_display(g["q0"])
            if np.dot(dvec, dvec) < 25.0:
                dvec = np.array([40.0, 0.0])
            ang = float(np.dot(m, dvec) / np.dot(dvec, dvec) * half / rr)
            if snap:
                st = math.radians(15.0)
                ang = round(ang / st) * st
            self.R = _rot(a, ang) @ g["R0"]
            self.o = g["o0"]
        self._update_matrices()
        if self.on_change:
            self.on_change(self.normal, self.origin, False)

    def release(self):
        if not self.dragging:
            return
        self._drag = None
        self._ebene_zeigen()
        if self.on_change:
            self.on_change(self.normal, self.origin, True)
