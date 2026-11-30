"""Messmarken im Bildschirmraum (B1): Marken, Pfeile, Maßlinien und Wert mit Hintergrund. Weltpunkte werden vor jedem
Zeichnen neu in Bildschirmpixel umgerechnet (Renderer-StartEvent); Größen von Marken und Pfeilen sind Pixel und ändern sich
beim Zoomen nicht. Reines VTK, keine Qt-Abhängigkeit (Test ohne Hauptfenster möglich)."""
import numpy as np
import vtk

PFEIL_LAENGE, PFEIL_HALB = 13.0, 4.5       # Pixel
MARKE_R = 4.5                               # Punktmarke (gefüllt), Pixel
FANG_R = 7.0                                # Vorschau-Marke, Pixel
WEISS = (255, 255, 255)


def _rgb(f):
    return tuple(int(round(255 * c)) for c in f)


def welt_zu_anzeige(renderer, P):
    """Weltpunkte (n×3) → Pixel (n×2) im Fenster des Renderers; zweite Rückgabe: vor der Kamera?"""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    cam = renderer.GetActiveCamera()
    m = cam.GetCompositeProjectionTransformMatrix(renderer.GetTiledAspectRatio(), -1.0, 1.0)
    M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
    h = np.c_[P, np.ones(len(P))] @ M.T
    w = np.where(np.abs(h[:, 3]) < 1e-12, 1e-12, h[:, 3])
    ndc = h[:, :3] / w[:, None]
    breite, hoehe = renderer.GetSize()
    ox, oy = renderer.GetOrigin()
    xy = np.c_[ox + 0.5 * (ndc[:, 0] + 1.0) * breite, oy + 0.5 * (ndc[:, 1] + 1.0) * hoehe]
    return xy, (h[:, 3] > 0) & (np.abs(ndc[:, 2]) <= 1.5)


def _kreis(c, r, n=18):
    ph = np.linspace(0.0, 2.0 * np.pi, n, endpoint=False)
    return np.c_[c[0] + r * np.cos(ph), c[1] + r * np.sin(ph)]


def _umriss(art, c, r):
    """Umrisspolygon einer Fangmarke in Pixeln: Ecke Quadrat, Mitte Dreieck, Kreismitte Kreis, Kante Raute, Fläche Kreuz-Raute."""
    x, y = c
    if art == "ecke":
        return np.array([[x - r, y - r], [x + r, y - r], [x + r, y + r], [x - r, y + r]])
    if art == "kantenmitte":
        return np.array([[x - r, y - r], [x + r, y - r], [x, y + r]])
    if art == "kreismitte":
        return _kreis(c, r)
    return np.array([[x, y - r], [x + r, y], [x, y + r], [x - r, y]])


class Anzeige2D:
    """Ein Satz Bildschirmzeichnung. Mit `aktoren` in den Renderer legen; `entfernen()` löst den Beobachter."""

    def __init__(self, renderer, skala=1.0):
        self.renderer, self.skala = renderer, float(skala)
        self.linien, self.pfeile, self.punkte, self.fangmarken, self.texte = [], [], [], [], []
        self.pd_l, self.pd_f = vtk.vtkPolyData(), vtk.vtkPolyData()
        self.a_linie, self.a_flaeche = self._aktor(self.pd_l, 2.5), self._aktor(self.pd_f, 1.0)
        self.text_aktoren = []
        self._beob = renderer.AddObserver("StartEvent", lambda *_: self.neu())

    @staticmethod
    def _aktor(pd, breite):
        m = vtk.vtkPolyDataMapper2D()
        m.SetInputData(pd)
        m.SetColorModeToDirectScalars()
        m.ScalarVisibilityOn()
        a = vtk.vtkActor2D()
        a.SetMapper(m)
        a.GetProperty().SetLineWidth(breite)
        a.PickableOff()
        return a

    @property
    def aktoren(self):
        return [self.a_linie, self.a_flaeche] + self.text_aktoren

    def entfernen(self):
        if self._beob is not None:
            self.renderer.RemoveObserver(self._beob)
            self._beob = None

    # ----------------------------------------------------------------------------------------------- Inhalt
    def linie(self, pts, farbe):
        if len(pts) >= 2:
            self.linien.append((np.asarray(pts, dtype=np.float64), _rgb(farbe)))

    def pfeil(self, spitze, dahinter, farbe):
        self.pfeile.append((np.asarray(spitze, dtype=np.float64), np.asarray(dahinter, dtype=np.float64), _rgb(farbe)))

    def punkt(self, p, farbe):
        self.punkte.append((np.asarray(p, dtype=np.float64), _rgb(farbe)))

    def fangmarke(self, p, art, farbe):
        self.fangmarken.append((np.asarray(p, dtype=np.float64), art, _rgb(farbe)))

    def text(self, p, inhalt, versatz_px=16.0, farbe=(1.0, 0.45, 0.0)):
        ta = vtk.vtkTextActor()
        ta.SetInput(inhalt)
        tp = ta.GetTextProperty()
        tp.SetFontSize(int(round(15 * self.skala)))
        tp.SetBold(True)
        tp.SetColor(0.0, 0.0, 0.0)
        tp.SetJustificationToCentered()
        tp.SetVerticalJustificationToCentered()
        tp.SetBackgroundColor(1.0, 1.0, 1.0)
        tp.SetBackgroundOpacity(0.92)
        tp.SetFrame(True)
        tp.SetFrameColor(*farbe)
        tp.SetFrameWidth(2)
        ta.PickableOff()
        self.text_aktoren.append(ta)
        self.texte.append((np.asarray(p, dtype=np.float64), ta, versatz_px))
        return ta

    def leeren(self):
        self.linien, self.pfeile, self.punkte, self.fangmarken = [], [], [], []
        for _, ta, _ in self.texte:
            self.renderer.RemoveViewProp(ta)
        self.texte = []
        self.text_aktoren = []
        self.neu()

    # ----------------------------------------------------------------------------------------------- Zeichnen
    def neu(self):
        s = self.skala
        pts, lines, polys, cl, cp = vtk.vtkPoints(), vtk.vtkCellArray(), vtk.vtkCellArray(), \
            vtk.vtkUnsignedCharArray(), vtk.vtkUnsignedCharArray()
        for c in (cl, cp):
            c.SetNumberOfComponents(3)

        def add(xy, farbe, zellen, cols, schliessen=False):
            ids = [pts.InsertNextPoint(x, y, 0.0) for x, y in xy]
            if schliessen:
                ids.append(ids[0])
            zellen.InsertNextCell(len(ids), ids)
            cols.InsertNextTuple3(*farbe)
        for P, f in self.linien:
            xy, vor = welt_zu_anzeige(self.renderer, P)
            if vor.all():
                add(xy, f, lines, cl)
        for sp, da, f in self.pfeile:
            xy, vor = welt_zu_anzeige(self.renderer, np.vstack([sp, da]))
            v = xy[0] - xy[1]
            n = np.linalg.norm(v)
            if vor.all() and n > 1e-6:
                u = v / n
                q = np.array([-u[1], u[0]])
                b = xy[0] - u * PFEIL_LAENGE * s
                add([xy[0], b + q * PFEIL_HALB * s, b - q * PFEIL_HALB * s], f, polys, cp)
        for P, f in self.punkte:
            xy, vor = welt_zu_anzeige(self.renderer, P)
            if vor.all():
                add(_kreis(xy[0], (MARKE_R + 2.0) * s), WEISS, polys, cp)
                add(_kreis(xy[0], MARKE_R * s), f, polys, cp)
        for P, art, f in self.fangmarken:
            xy, vor = welt_zu_anzeige(self.renderer, P)
            if vor.all():
                add(_umriss(art, xy[0], FANG_R * s), f, lines, cl, schliessen=True)
                if art in ("kreismitte", "kantenmitte", "ecke"):
                    add(_kreis(xy[0], 1.6 * s, 8), f, polys, cp)
        for P, ta, versatz in self.texte:
            xy, vor = welt_zu_anzeige(self.renderer, P)
            ta.SetVisibility(bool(vor.all()))
            if vor.all():
                ta.SetPosition(float(xy[0][0]), float(xy[0][1]) + versatz * s)
        self.pd_l.SetPoints(pts)
        self.pd_l.SetLines(lines)
        self.pd_l.GetCellData().SetScalars(cl)
        self.pd_l.Modified()
        self.pd_f.SetPoints(pts)
        self.pd_f.SetPolys(polys)
        self.pd_f.GetCellData().SetScalars(cp)
        self.pd_f.Modified()
