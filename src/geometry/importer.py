import re
import tempfile
import os
import numpy as np
import pyvista as pv
import vtk

# build123d (OCP, scipy, sklearn) erst bei Bedarf laden: kostet beim Programmstart ~3 s, beim ersten Start des Tages
# (kalter Dateicache, Virenscanner) ein Vielfaches. main.py lädt es nach dem Öffnen des Fensters im Hintergrund vor
# (warmup_cad_import), sodass der erste STEP-Import nicht wartet.


def import_step(filepath):
    from build123d import import_step as _imp
    return _imp(filepath)


def export_stl(shape, path, **kwargs):
    from build123d import export_stl as _exp
    return _exp(shape, path, **kwargs)


def warmup_cad_import():
    """build123d vorladen (Hintergrund-Thread nach dem Programmstart). Fehler hier sind unkritisch."""
    try:
        import build123d  # noqa: F401
    except Exception:
        pass

_ALLGEMEINE_NAMEN = {"", "compound", "solid", "shell", "face", "none", "unknown"}
# Von OpenCASCADE selbst vergebene Platzhalter („=>[0:1:1:2]“, „NAUO12“, „Open CASCADE STEP translator …“)
_AUTO_NAME = re.compile(r"^(=>\[|NAUO\d+$|Open CASCADE STEP translator)", re.IGNORECASE)


def _sinnvoller_name(label):
    """STEP-Name eines Knotens oder None, wenn er nur den Formtyp nennt (build123d setzt „COMPOUND“ u. ä.)."""
    name = str(label or "").strip()
    if name.lower() in _ALLGEMEINE_NAMEN or _AUTO_NAME.match(name):
        return None
    return name


def _step_namen(shape, solids):
    """Name je Solid aus den Beschriftungen der STEP-Struktur (Baugruppe: Name des Unterbauteils, sonst der des
    nächsthöheren benannten Knotens). Rückgabe: Liste gleicher Länge wie solids, None = kein Name in der Datei.
    build123d legt die Namen an den Kindern des Compounds ab, nicht an den Solids selbst."""
    namen = {}

    def lauf(knoten, geerbt, tiefe=0):
        name = _sinnvoller_name(getattr(knoten, "label", "")) or geerbt
        kinder = list(getattr(knoten, "children", None) or [])
        if not kinder or tiefe > 12:
            try:
                blaetter = knoten.solids()
            except Exception:
                blaetter = []
            for s in blaetter:
                if name:
                    namen.setdefault(hash(s), name)
            return
        for k in kinder:
            lauf(k, name, tiefe + 1)

    try:
        lauf(shape, None)
    except Exception:
        return [None] * len(solids)
    return [namen.get(hash(s)) for s in solids]


def load_step_parts(filepath: str):
    """
    Lädt eine STEP-Datei und spaltet sie in einzelne Solids auf.
    Gibt eine Liste von Dicts mit {'name', 'shape', 'mesh'} zurück.
    Name: Bauteilname aus der STEP-Datei (F15); fehlt er, bei einem Körper der Dateiname ohne Endung, bei mehreren
    „Bauteil_<n>“ (Reihenfolge in der Datei).
    """
    shape = import_step(filepath)
    parts = []

    solids = shape.solids()
    if not solids:
        solids = [shape]

    aus_datei = _step_namen(shape, solids)
    stem = os.path.splitext(os.path.basename(filepath))[0].strip()
    for i, s in enumerate(solids):
        name = aus_datei[i] or (stem if len(solids) == 1 and stem else f"Bauteil_{i+1}")
        parts.append(part_from_solid(name, s))
    return parts


# ------------------------------------------------------------------ Darstellung der Bauteile (ab v4.2.23, V2b)
# Unterscheidbare, nicht zu dunkle Farben (gedämpfte Okabe-Ito-Töne; die Schattierung braucht Helligkeit).
BAUTEIL_PALETTE = ("#6fa8dc", "#e69f4c", "#7bc47f", "#c48bd9", "#e6d35a", "#5fc4bd", "#e07d7d", "#a0a8b8")
BAUTEIL_STANDARDFARBE = "#dcdcdc"      # ein einzelnes Bauteil: neutrales Hellgrau wie bisher


def bauteil_farbe(index, anzahl):
    """Automatische Farbe des Bauteils index (0-basiert): Baugruppe → Palette (ab dem 9. Bauteil abgedunkelt), ein
    einzelnes Bauteil → Hellgrau."""
    if anzahl <= 1:
        return BAUTEIL_STANDARDFARBE
    farbe = BAUTEIL_PALETTE[index % len(BAUTEIL_PALETTE)]
    runde = index // len(BAUTEIL_PALETTE)
    if runde:
        f = max(0.45, 1.0 - 0.18 * runde)
        farbe = "#" + "".join(f"{int(int(farbe[k:k + 2], 16) * f):02x}" for k in (1, 3, 5))
    return farbe


def anzeige_netz(mesh, kantenwinkel=30.0):
    """
    Anzeigenetz mit Punktnormalen: je CAD-Fläche glatt (Zylinder, Kugel ohne sichtbare Dreiecke), an Kanten über
    kantenwinkel scharf (Punkte dort geteilt). PyVista 0.49 mittelt bei smooth_shading=True über Kanten hinweg
    (split_sharp_edges ist aus): ebene Flächen zeigten Fächer-Streifen, Kanten liefen dunkel aus (Doku 33, V2b).
    Das Rechennetz bleibt unberührt – nur die Anzeige bekommt diese Kopie.
    """
    return mesh.compute_normals(cell_normals=False, point_normals=True, split_vertices=True,
                                feature_angle=kantenwinkel, consistent_normals=False, auto_orient_normals=False)


def add_part_actors(plotter, mesh, color, anzeige=None):
    """
    Bauteil zeichnen: Fläche (Phong-Schattierung mit anzeige_netz) und schwarze Kanten. Die Fläche wird mit
    Polygon-Versatz nach hinten geschoben, die Kanten nach vorn – sonst verschwinden Kantenstücke beim Drehen im Teil
    (Tiefenwerte von Linie und Dreieck sind an schrägen Kanten nicht gleich).
    Rückgabe: (Flächen-Actor, Kanten-Actor).
    """
    if anzeige is None:
        anzeige = anzeige_netz(mesh)
    # VTK löst gleiche Tiefenwerte standardmäßig NICHT auf (Modus 0): ohne diese Zeile wirken die Versatzwerte unten nicht
    # (gemessen: sichtbare Kantenpixel in 36 Ansichten 86 028 → 148 713, mit Werten unten 154 011; Doku 33, V2b)
    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
    a_s = plotter.add_mesh(anzeige, color=color, show_edges=False, smooth_shading=False, specular=0.3,
                           reset_camera=False)
    a_s.prop.interpolation = "Phong"
    a_s.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(2.0, 2.0)
    kanten = mesh.extract_feature_edges(feature_angle=30)
    if kanten.n_points == 0:
        # Alle Kanten tangential verrundet (z. B. Quader mit 12 Verrundungen): keine Kante über 30° → leeres Netz, und
        # add_mesh lehnt es mit „Empty meshes“ ab (Import brach vor dem Interaktor-Stil ab). Platzhalter: Linie der Länge 0
        # (zeichnet nichts), damit Bauteil-Actor und Kanten-Actor weiter paarweise in actors["cad"] stehen.
        c = np.asarray(mesh.center, dtype=np.float64)
        kanten = pv.Line(c, c, resolution=1)
    a_e = plotter.add_mesh(kanten, color="#111111", line_width=2, reset_camera=False)
    a_e.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-2.0, -2.0)
    return a_s, a_e


def load_parts(filepath: str, fortschritt=None):
    """
    Bauteile aus einer CAD- oder Netzdatei (ab v4.2.19, PX3). .step/.stp → load_step_parts. .stl/.obj → Flächen
    erkennen und als „<Name>_aus_stl.step“ neben die Netzdatei schreiben (Ordner nicht schreibbar → Temp-Ordner,
    stl_import.stl_to_step), danach diese STEP-Datei mit load_step_parts laden. Das Programm arbeitet ab dann nur mit der
    STEP-Datei (cad_path) – Projekt speichern/laden, Modell-Austausch und face_hash bleiben unverändert.
    fortschritt(anteil, text) → False bricht ab (stl_import.ImportAbbruch).
    Rückgabe: (Bauteile, Pfad der geladenen STEP-Datei, Bericht oder None bei STEP).
    """
    if os.path.splitext(filepath)[1].lower() in (".stl", ".obj"):
        from src.geometry.stl_import import stl_to_step
        step, bericht = stl_to_step(filepath, fortschritt=fortschritt)
        return load_step_parts(step), step, bericht
    return load_step_parts(filepath), filepath, None


def part_from_solid(name, solid):
    """Bauteil-Dict {'name', 'shape', 'mesh'} aus einem build123d-Solid (Anzeige-Tessellierung wie beim Import)."""
    temp_fd, temp_path = tempfile.mkstemp(suffix=".stl")
    os.close(temp_fd)
    try:
        # tolerance ist in build123d RELATIV (BRepMesh_IncrementalMesh(..., isRelative=True): Bruchteil der Kanten-/
        # Flächengröße, kein Absolutwert in mm); gebunden wird die Feinheit hier von angular_tolerance (0,1 rad).
        # Gemessen v4.1.16 (M9): 0,001 … 0,05 liefert dieselben Dreiecke, siehe Doku 33.
        export_stl(solid, temp_path, tolerance=0.01, angular_tolerance=0.1)
        mesh = pv.read(temp_path)
        return {"name": name, "shape": solid, "mesh": mesh}
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

def fine_part_mesh(shape, tolerance=0.002, angular_tolerance=0.02):
    """
    Fein tesselliertes Bauteilnetz für die Kontaktgeometrie. Die Anzeige-Tessellierung (Sehnenfehler 0,01 mm) ist für
    gekrümmte Kontakte zu grob: z.B. beim Zylinder auf Platte beträgt der Spalt über die ganze Kontaktbreite nur
    ~0,1 mm – Facettenfehler von 0,01 mm verfälschen dort Druckverteilung und Normale.
    Vernetzt wird eine Kopie ohne Triangulation (Q1): OpenCASCADE behält eine vorhandene Triangulation, deren
    Sehnenfehler schon klein genug ist, und prüft den Winkel nicht – das Anzeige-Netz (0,1 rad) bliebe stehen (K4 p₀
    +16,6 % statt +2,2 %). Früher löschte `bounding_box()` im Hover-Index sie nebenbei (BRepTools.Clean, bis B3).
    """
    from build123d import Shape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    kopie = Shape.cast(BRepBuilderAPI_Copy(shape.wrapped, True, False).Shape())
    temp_fd, temp_path = tempfile.mkstemp(suffix=".stl")
    os.close(temp_fd)
    try:
        export_stl(kopie, temp_path, tolerance=tolerance, angular_tolerance=angular_tolerance)
        return pv.read(temp_path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def _flaeche_ocp(face, tolerance=1e-3, angular_tolerance=0.1):
    """Flächennetz direkt aus OpenCASCADE (N12): vernetzen wie export_stl, Dreiecke aus BRep_Tool.Triangulation lesen –
    ohne temporäre STL-Datei. None, wenn die Fläche keine Triangulation liefert."""
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopAbs import TopAbs_REVERSED
    BRepMesh_IncrementalMesh(face.wrapped, tolerance, True, angular_tolerance, True)
    loc = TopLoc_Location()
    tri = BRep_Tool.Triangulation_s(face.wrapped, loc)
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
    umgekehrt = face.wrapped.Orientation() == TopAbs_REVERSED
    for j in range(1, m + 1):
        a, b, c = tri.Triangle(j).Get()
        tris[j - 1] = (a - 1, c - 1, b - 1) if umgekehrt else (a - 1, b - 1, c - 1)
    return pv.PolyData(pts, np.hstack([np.full((m, 1), 3), tris]).ravel())


def face_to_polydata(face) -> pv.PolyData:
    """Konvertiert eine einzelne CAD-Fläche (build123d) in ein PyVista-Netz zur farbigen Hervorhebung.
    Direkt aus OpenCASCADE (N12, ~40 % schneller); ohne Triangulation oder bei Fehler über eine temporäre STL-Datei."""
    try:
        mesh = _flaeche_ocp(face)
        if mesh is not None:
            return mesh
    except Exception:  # noqa: BLE001 – Rückfall auf den bewährten Weg
        pass
    temp_fd, temp_path = tempfile.mkstemp(suffix=".stl")
    os.close(temp_fd)
    try:
        export_stl(face, temp_path)
        mesh = pv.read(temp_path)
        return mesh
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


# ------------------------------------------------------------------ STEP-Export (ab v4.2.18, PX1)
def teil_netz_im_modell(p, R=None):
    """UB2 (N147): Oberflächennetz eines Bauteils (Dreiecke, ohne Felder) im CAD-System der Datei: liegt das Bauteil im Rahmen
    des Voxelgitters (R ≠ I), werden die Punkte mit Rᵀ zurückgedreht (wie die STEP-Ausgabe)."""
    import numpy as np
    from src.geometry import grid_frame as GF
    m = p["mesh"].extract_surface().triangulate().copy()
    m.clear_data()
    if R is not None and not GF.ist_einheit(R):
        m.points = GF.vek_ins_modell(np.asarray(m.points, dtype=float), np.asarray(R, dtype=float))
    return m


def form_netz_zu_solid(p, R=None):
    """UB2 (N147): Bauteil ohne CAD-Körper (Topologie-Form) → facettierter Volumenkörper mit dem Bauteilnamen als Label.
    Löst ValueError mit verständlichem Text aus, wenn das Netz nicht geschlossen ist."""
    solid, info = mesh_to_solid(teil_netz_im_modell(p, R))
    if not info["gueltig"]:
        raise ValueError("Der aus dem Netz erzeugte Körper besteht die Prüfung nicht.")
    return solid


def export_step_parts(parts, path, R=None):
    """
    Bauteile als STEP schreiben (Baugruppe: ein Compound, je Bauteil ein Körper mit dem Bauteilnamen als Label).
    Die Körper liegen im Rahmen des Voxelgitters (F21); mit R (Rahmen = R·Modell) werden sie mit Rᵀ ins CAD-System
    zurückgedreht, sodass die Datei wieder so liegt wie die importierte. Rückgabe: Anzahl der geschriebenen Bauteile.
    """
    import numpy as np
    from build123d import Compound, export_step
    from src.geometry import grid_frame as GF
    shapes = []
    for p in parts:
        s = p.get("shape")
        if s is None:                                    # UB2 (N147): Topologie-Form hat nur ein Netz → facettierter Körper
            s = form_netz_zu_solid(p, R)
        elif R is not None and not GF.ist_einheit(R):
            s = GF.drehe_shape(s, np.asarray(R, dtype=float).T)
        try:
            s.label = str(p.get("name", ""))
        except Exception:
            pass
        shapes.append(s)
    if not shapes:
        raise ValueError("Es sind keine Bauteile geladen.")
    ok = export_step(shapes[0] if len(shapes) == 1 else Compound(children=shapes), path)
    if ok is False:
        raise RuntimeError("Die STEP-Datei konnte nicht geschrieben werden.")
    return len(shapes)


def mesh_to_solid(surf, tol=1e-6):
    """
    Geschlossenes Dreiecksnetz (PyVista) → OCCT-Volumenkörper. Jedes Dreieck wird eine ebene Fläche. Ist das Netz
    sauber geschlossen (jede Kante genau zwei Dreiecke, nach Zusammenführen gleicher Punkte), teilen die Flächen ihre
    Ecken und Kanten von Anfang an und werden direkt zur Schale gefasst (BRep_Builder, Z11b – Vernähen von 100 000
    Dreiecken dauerte Minuten); sonst werden sie vernäht (BRepBuilderAPI_Sewing). Danach Volumenkörper und
    BRepCheck_Analyzer. Grenze: der Körper ist facettiert (jede Facette eine eigene Ebene), keine Regelgeometrie wie
    Zylinder oder Ebenen, und die Datei wird mit der Dreieckszahl groß. Löst einen Fehler aus, wenn das Netz nicht schließt.
    Rückgabe: (build123d-Solid, Info-Dict mit Dreieckszahl, freien Kanten, Volumen, gültig, direkt).
    """
    import numpy as np
    from OCP.BRepCheck import BRepCheck_Analyzer
    from build123d import Solid

    tri = surf.triangulate()
    pts = np.asarray(tri.points, dtype=float)
    faces = np.asarray(tri.faces, dtype=np.int64).reshape(-1, 4)[:, 1:]
    if len(faces) == 0:
        raise ValueError("Das Netz enthält keine Dreiecke.")
    flaeche = np.linalg.norm(np.cross(pts[faces[:, 1]] - pts[faces[:, 0]], pts[faces[:, 2]] - pts[faces[:, 0]]), axis=1)
    faces = faces[flaeche >= 1e-12]                                      # entartete Dreiecke
    solid = _schale_direkt(pts, faces)
    direkt = solid is not None
    free = 0
    if solid is None:
        solid, free = _schale_vernaeht(pts, faces, tol)
    # Orientierung: Volumen negativ → Schale umdrehen
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid, g)
    if g.Mass() < 0:
        solid.Reverse()
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(solid, g)
    valid = bool(BRepCheck_Analyzer(solid, True, True).IsValid())
    info = {"dreiecke": int(len(faces)), "freie_kanten": free, "volumen": float(g.Mass()), "gueltig": valid,
            "direkt": direkt}
    if free:
        raise ValueError(f"Die Form ist nicht geschlossen ({free} freie Kanten nach dem Vernähen) – kein Volumenkörper möglich.")
    return Solid(solid), info


def _schale_direkt(pts, faces):
    """Volumenkörper aus einem sauber geschlossenen, einheitlich orientierten Netz ohne Vernähen (None, wenn eine Kante
    nicht genau zweimal und gegenläufig vorkommt)."""
    import numpy as np
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace
    from OCP.TopoDS import TopoDS, TopoDS_Vertex, TopoDS_Wire, TopoDS_Shell, TopoDS_Solid
    from OCP.gp import gp_Pnt
    P, inv = np.unique(pts, axis=0, return_inverse=True)
    T = inv.reshape(-1)[faces]
    if np.any((T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 2] == T[:, 0])):
        return None
    E = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], axis=1).reshape(-1, 2)
    k = np.sort(E, axis=1)
    uq, idx, cnt = np.unique(k, axis=0, return_inverse=True, return_counts=True)
    idx = idx.reshape(-1)
    if np.any(cnt != 2):
        return None
    # gegenläufig: je ungerichteter Kante einmal (a < b) und einmal (a > b)
    vor = E[:, 0] < E[:, 1]
    if np.any(np.bincount(idx[vor], minlength=len(uq)) != 1):
        return None
    B = BRep_Builder()
    ecken = []
    for p in P:
        v = TopoDS_Vertex()
        B.MakeVertex(v, gp_Pnt(*map(float, p)), 1e-7)
        ecken.append(v)
    kanten = []
    for a, b in uq:
        me = BRepBuilderAPI_MakeEdge(ecken[a], ecken[b])
        if not me.IsDone():
            return None
        kanten.append(me.Edge())
    sh = TopoDS_Shell()
    B.MakeShell(sh)
    for i in range(len(T)):
        w = TopoDS_Wire()
        B.MakeWire(w)
        for j in range(3):
            e = kanten[idx[3 * i + j]]
            B.Add(w, e if vor[3 * i + j] else TopoDS.Edge(e.Reversed()))
        w.Closed(True)
        mf = BRepBuilderAPI_MakeFace(w, True)
        if not mf.IsDone():
            return None
        B.Add(sh, mf.Face())
    if not BRep_Tool.IsClosed_s(sh):
        return None
    sh.Closed(True)
    so = TopoDS_Solid()
    B.MakeSolid(so)
    B.Add(so, sh)
    return so


def _schale_vernaeht(pts, faces, tol):
    """Bisheriger Weg: je Dreieck eine Fläche, vernähen, Schale → Volumenkörper. Rückgabe (Körper, freie Kanten)."""
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing,
                                    BRepBuilderAPI_MakeSolid)
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    sew = BRepBuilderAPI_Sewing(tol)
    for a, b, c in faces:
        mp = BRepBuilderAPI_MakePolygon(gp_Pnt(*pts[a]), gp_Pnt(*pts[b]), gp_Pnt(*pts[c]), True)
        mf = BRepBuilderAPI_MakeFace(mp.Wire(), True)
        if mf.IsDone():
            sew.Add(mf.Face())
    sew.Perform()
    free = int(sew.NbFreeEdges())
    ex = TopExp_Explorer(sew.SewedShape(), TopAbs_SHELL)
    if not ex.More():
        raise ValueError("Vernähen ergab keine Schale.")
    ms = BRepBuilderAPI_MakeSolid(TopoDS.Shell(ex.Current()))
    return ms.Solid(), free


def export_step_mesh(surf, path, name="Topologie-Form"):
    """Geschlossene Form (Dreiecksnetz) als facettierten STEP-Volumenkörper schreiben (siehe mesh_to_solid). Rückgabe: Info."""
    from build123d import export_step
    solid, info = mesh_to_solid(surf)
    if not info["gueltig"]:
        raise ValueError("Der erzeugte Körper besteht die Prüfung (BRepCheck) nicht.")
    solid.label = name
    export_step(solid, path)
    return info
