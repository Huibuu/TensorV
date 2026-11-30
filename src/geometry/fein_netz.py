"""VB1: Feine CAD-Vernetzung für die Kontaktgeometrie – gleichzeitig in Hilfsprozessen, Ergebnis bitgleich.

Die Kontaktgeometrie braucht fein vernetzte CAD-Flächen (OpenCASCADE, Sehnenfehler 0,002 relativ, Winkel 0,02 rad): die
gewählten Kontaktflächen einzeln (contact._flaechen_netz → importer._flaeche_ocp) und – nur bei Bedarf – das ganze Bauteil
(importer.fine_part_mesh). OpenCASCADE hält dabei die Python-Sperre (GIL, gemessen: zweiter Thread auf 16 % gebremst); Threads
bringen nichts, die Flächen wurden nacheinander vernetzt (Zahnrad-Prüfpaar: 16 Flächen 10–20 s, wellige Splines je Flanke
bis 60 s, Doku 33 „## VB1“).

Hier vernetzt ein Pool von Hilfsprozessen (spawn, ohne Neuladen des Hauptprogramms) jede Fläche bzw. jedes Bauteil mit genau
denselben Aufrufen wie bisher; übergeben wird die Form im Binärformat von OpenCASCADE (ohne Triangulation), zurück kommen die
Knoten und Dreiecke. Das Zusammenführen (merge, clean, triangulate) geschieht wie bisher im Hauptprozess. Dreiecke und Knoten
sind bitgleich zum bisherigen Weg (tests/test_vb1.py). Kleine Aufträge (wenige Dreiecke im Anzeigenetz) bleiben im Prozess –
der Start der Hilfsprozesse kostet ~1–2 s.

Rückfall: Scheitert der Pool (kein Start möglich, Hilfsprozess abgestürzt – BrokenProcessPool statt endlosen Wartens), wird
wie bisher im Prozess vernetzt.
"""
import io
import os

import numpy as np

TOL_FEIN = 0.002          # wie importer.fine_part_mesh / contact._flaechen_netz
WINKEL_FEIN = 0.02
# Hilfsprozesse erst ab dieser Zahl Dreiecke im Anzeigenetz der betroffenen Bauteile (Zahnrad-Prüfpaar 70 000, Spindel_kurz
# 13 000 – dort Einzelvernetzung 0,3 s; Schnapphaken < 2 000)
POOL_AB_DREIECKEN = 40_000


def helfer_anzahl():
    """Zahl der Hilfsprozesse: halbe Kernzahl, höchstens 6 (wie stl_import), mindestens 2."""
    return max(min((os.cpu_count() or 2) // 2, 6), 2)


# ------------------------------------------------------------------ Austausch der Formen (Binärformat, ohne Triangulation)
def form_bytes(shape_w):
    """TopoDS_Shape → Bytes (BinTools, ohne Triangulation und Normalen)."""
    from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
    s = io.BytesIO()
    BinTools.Write_s(shape_w, s, False, False, BinTools_FormatVersion_CURRENT)
    return s.getvalue()


def form_aus_bytes(daten):
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    sh = TopoDS_Shape()
    BinTools.Read_s(sh, io.BytesIO(daten))
    return sh


# ------------------------------------------------------------------ Arbeit (im Hilfsprozess und im Rückfall im Prozess)
def _dreiecke_lesen(face_w):
    """Triangulation einer Fläche (TopoDS_Face) → (Knoten (n,3), Dreiecke (m,3)) wie importer._flaeche_ocp."""
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopAbs import TopAbs_REVERSED
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face_w, loc)
    if tri is None:
        return None
    tr = loc.Transformation()
    n, m = tri.NbNodes(), tri.NbTriangles()
    if n < 3 or m < 1:
        return None
    pts = np.empty((n, 3), dtype=np.float64)
    for i in range(1, n + 1):
        p = tri.Node(i).Transformed(tr)
        pts[i - 1] = (p.X(), p.Y(), p.Z())
    tris = np.empty((m, 3), dtype=np.int64)
    umgekehrt = face_w.Orientation() == TopAbs_REVERSED
    for j in range(1, m + 1):
        a, b, c = tri.Triangle(j).Get()
        tris[j - 1] = (a - 1, c - 1, b - 1) if umgekehrt else (a - 1, b - 1, c - 1)
    return pts, tris


def flaeche_vernetzen(face_w, tolerance=TOL_FEIN, angular_tolerance=WINKEL_FEIN):
    """Eine Fläche wie contact._flaechen_netz/_flaeche_ocp: Kopie ohne Triangulation, BRepMesh, Dreiecke lesen."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    kopie = _als_flaeche(BRepBuilderAPI_Copy(face_w, True, False).Shape())
    BRepMesh_IncrementalMesh(kopie, tolerance, True, angular_tolerance, True)
    return _dreiecke_lesen(kopie)


def bauteil_stl(shape_w, pfad, tolerance=TOL_FEIN, angular_tolerance=WINKEL_FEIN):
    """Ganzes Bauteil wie importer.fine_part_mesh (Kopie ohne Triangulation, build123d.export_stl: BRepMesh + Perform,
    binäres STL) – nur mit OCP, damit der Hilfsprozess build123d nicht laden muss."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.StlAPI import StlAPI_Writer
    kopie = BRepBuilderAPI_Copy(shape_w, True, False).Shape()
    mesh = BRepMesh_IncrementalMesh(kopie, tolerance, True, angular_tolerance, True)
    mesh.Perform()
    w = StlAPI_Writer()
    w.ASCIIMode = False
    return bool(w.Write(kopie, str(pfad)))


def _auftrag(a):
    """Hilfsprozess: a = ("flaeche", bytes) → (Knoten, Dreiecke) | ("bauteil", bytes, pfad) → bool.
    ("absturz",) beendet den Hilfsprozess hart – nur für tests/test_vb1.py (Rückfall statt endlosen Wartens)."""
    if a[0] == "absturz":
        os._exit(3)
    form = form_aus_bytes(a[1])
    if a[0] == "flaeche":
        return flaeche_vernetzen(_als_flaeche(form))
    return bauteil_stl(form, a[2])


def _als_flaeche(shape_w):
    """TopoDS_Shape → TopoDS_Face (OCP-Versionen: TopoDS.Face bzw. TopoDS.Face_s)."""
    from OCP.TopoDS import TopoDS
    f = getattr(TopoDS, "Face_s", None) or TopoDS.Face
    return f(shape_w)


# ------------------------------------------------------------------ Pool (spawn, ohne Hauptmodul wie stl_import._Helfer)
def _im_pool(auftraege, anzahl):
    """Aufträge in einem Prozess-Pool (spawn) ausführen; Ergebnisse in Auftragsreihenfolge. concurrent.futures statt
    multiprocessing.Pool: stirbt ein Hilfsprozess (z. B. Absturz in OpenCASCADE), kommt BrokenProcessPool statt endlosen
    Wartens – der Aufrufer vernetzt dann im Prozess. Alle Aufträge werden im Block ohne Hauptmodul abgegeben: die Helfer
    starten dabei (sonst lüde jeder Helfer das Hauptprogramm mit Qt/VTK)."""
    import sys
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    haupt = sys.modules["__main__"]
    alt = {k: haupt.__dict__[k] for k in ("__spec__", "__file__") if k in haupt.__dict__}
    ex = None
    try:
        try:
            haupt.__spec__ = None
            haupt.__dict__.pop("__file__", None)
            ex = ProcessPoolExecutor(max_workers=anzahl, mp_context=mp.get_context("spawn"))
            futs = [ex.submit(_auftrag, a) for a in auftraege]
        finally:
            haupt.__dict__.pop("__spec__", None)
            haupt.__dict__.update(alt)
        return [f.result() for f in futs]
    finally:
        if ex is not None:
            ex.shutdown(wait=True, cancel_futures=True)


def _polydata(ergebnis):
    import pyvista as pv
    if ergebnis is None:
        return None
    pts, tris = ergebnis
    return pv.PolyData(pts, np.hstack([np.full((len(tris), 1), 3), tris]).ravel())


def _zusammen(teile):
    """Wie contact._flaechen_netz: Flächennetze zusammenführen, clean, triangulate."""
    import pyvista as pv
    teile = [m for m in teile if m is not None and m.n_cells]
    if not teile:
        return None
    netz = teile[0] if len(teile) == 1 else pv.merge(teile)
    return netz.clean().triangulate()


def vernetzen(flaechen_gruppen, bauteile=(), parallel=None):
    """Feine Netze für die Kontaktgeometrie in einem Zug.

    flaechen_gruppen: Liste von Flächenlisten (build123d-Faces, je Kontaktseite) → je Gruppe ein Netz wie
    contact._flaechen_netz (None ohne Triangulation). bauteile: Liste von Formen → je Form ein Netz wie
    importer.fine_part_mesh. parallel: True/False erzwingen, None = automatisch (Pool ab POOL_AB_DREIECKEN, siehe
    `lohnt_pool`). Rückgabe (Netze der Gruppen, Netze der Bauteile)."""
    import tempfile
    import pyvista as pv
    gruppen = [list(g) for g in flaechen_gruppen]
    bauteile = list(bauteile)
    if parallel is None:
        parallel = len(gruppen) + len(bauteile) > 0 and sum(len(g) for g in gruppen) + len(bauteile) > 1
    pfade = []
    for _ in bauteile:
        fd, p = tempfile.mkstemp(suffix=".stl")
        os.close(fd)
        pfade.append(p)
    try:
        if parallel:
            try:
                auftr = [("flaeche", form_bytes(f.wrapped)) for g in gruppen for f in g] + \
                        [("bauteil", form_bytes(s.wrapped), p) for s, p in zip(bauteile, pfade)]
                # große Aufträge zuerst (ganze Bauteile), damit sie nicht am Ende allein laufen
                reihenfolge = sorted(range(len(auftr)), key=lambda i: 0 if auftr[i][0] == "bauteil" else 1)
                erg_r = _im_pool([auftr[i] for i in reihenfolge], min(helfer_anzahl(), max(len(auftr), 1)))
                erg = [None] * len(auftr)
                for i, e in zip(reihenfolge, erg_r):
                    erg[i] = e
            except Exception as ex:                                     # noqa: BLE001 – Rückfall im Prozess
                print(f"Feine Vernetzung in Hilfsprozessen nicht möglich ({ex}) – vernetze im Programm.")
                parallel = False
        if not parallel:
            erg = [flaeche_vernetzen(f.wrapped) for g in gruppen for f in g] + \
                  [bauteil_stl(s.wrapped, p) for s, p in zip(bauteile, pfade)]
        netze_g, k = [], 0
        for g in gruppen:
            netze_g.append(_zusammen([_polydata(e) for e in erg[k:k + len(g)]]))
            k += len(g)
        netze_b = [pv.read(p) for p in pfade]
        return netze_g, netze_b
    finally:
        for p in pfade:
            if os.path.exists(p):
                os.remove(p)


class BauteilNetzBeiBedarf:
    """Feines Bauteilnetz (wie importer.fine_part_mesh) erst, wenn die Kontaktgeometrie es braucht.

    Mit gewählten Kontaktflächen und ohne großes Gleiten nutzt die Kontaktgeometrie nur die Flächennetze; das feine Netz des
    ganzen Bauteils (Zahnrad-Prüfpaar: 4,4 Mio. Dreiecke, 20–30 s) blieb ungenutzt. Es wird jetzt erst beim ersten Zugriff
    erzeugt (großes Gleiten, Zwischenschritte, Verbund ohne Flächenwahl, Standard-Suchabstand, Wärmekontakt) – dann für alle
    Bauteile der Gruppe zugleich (Hilfsprozesse) – und im Bauteil-Dict wie bisher als p["mesh_contact"] behalten. Das Netz
    ist dasselbe wie bisher (gleiche Aufrufe), die Ergebnisse bleiben gleich.

    Zugriff: netz() → PolyData; bounds/n_points/n_cells vernetzen ebenfalls. `schluessel` kennzeichnet das Netz ohne zu
    vernetzen (Prüfsumme des Kontakt-Zwischenspeichers im Löser)."""

    def __init__(self, p):
        self.p = p
        self.shape_id = id(p.get("shape"))
        self.gruppe = [self]

    @property
    def schluessel(self):
        return ("fein", self.shape_id)

    @property
    def vernetzt(self):
        return self.p.get("mesh_contact") is not None

    def netz(self):
        if not self.vernetzt:
            offen = [g for g in self.gruppe if not g.vernetzt]
            if self not in offen:
                offen.append(self)
            shapes = [g.p["shape"] for g in offen]
            try:
                n = sum(int(g.p["mesh"].n_cells) for g in offen if g.p.get("mesh") is not None)
                _, netze = vernetzen([], shapes, parallel=len(offen) > 1 and n >= POOL_AB_DREIECKEN)
                for g, m in zip(offen, netze):
                    g.p["mesh_contact"] = m
            except Exception as e:                                      # noqa: BLE001 – wie bisher: Anzeigenetz
                for g in offen:
                    if not g.vernetzt:
                        print(f"Feine Tessellierung für Bauteil nicht möglich ({e}) – nutze Anzeigenetz.")
                        g.p["mesh_contact"] = g.p["mesh"]
        return self.p["mesh_contact"]

    @property
    def bounds(self):
        return self.netz().bounds

    @property
    def n_points(self):
        return self.netz().n_points

    @property
    def n_cells(self):
        return self.netz().n_cells


def netze_bei_bedarf(cad_parts, teile):
    """Platzhalter je Bauteil (Liste in der Reihenfolge von cad_parts; Bauteile ohne Kontakt bzw. ohne CAD-Form: Anzeigenetz).
    Die Platzhalter bleiben im Bauteil-Dict (p["_fein_bei_bedarf"]) – gleiche Objekte bei jeder Rechnung, damit der
    Kontakt-Zwischenspeicher des Lösers trifft."""
    out, gruppe = [], []
    for i, p in enumerate(cad_parts):
        if i in teile and p.get("shape") is not None:
            ph = p.get("_fein_bei_bedarf")
            if ph is None or ph.shape_id != id(p.get("shape")):
                ph = p["_fein_bei_bedarf"] = BauteilNetzBeiBedarf(p)
            gruppe.append(ph)
            out.append(ph)
        else:
            out.append(p["mesh"])
    for ph in gruppe:
        ph.gruppe = gruppe
    return out


def netz_von(m):
    """PolyData eines Netzes oder Platzhalters (BauteilNetzBeiBedarf)."""
    return m.netz() if isinstance(m, BauteilNetzBeiBedarf) else m


def netz_schluessel(m):
    """Kennzeichen für Prüfsummen: Platzhalter ohne Vernetzen, sonst (Knoten, Dreiecke) wie bisher."""
    return m.schluessel if isinstance(m, BauteilNetzBeiBedarf) else (int(m.n_points), int(m.n_cells))


def lohnt_pool(cad_parts, teile):
    """Hilfsprozesse nur, wenn die Bauteile genug Dreiecke im Anzeigenetz haben (Start ~1–2 s)."""
    n = 0
    for t in teile:
        try:
            n += int(cad_parts[t]["mesh"].n_cells)
        except Exception:                                               # noqa: BLE001
            pass
    return n >= POOL_AB_DREIECKEN
