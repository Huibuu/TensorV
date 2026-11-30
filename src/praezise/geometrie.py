"""Bauteile und Flächen der CAD-Datei in Programmreihenfolge (PR1, Doku 51 § 2.2) – ohne Qt.

Flächennummer wie im Programm (model_faces): je Bauteil `ordered_faces`, über die Bauteile fortlaufend. Der Hash ist
derselbe wie `src/fenster/hilfen.face_hash` (Typ_Fläche_X_Y_Z, dort mit Qt-Importen); daran hängen die Randbedingungen
der Projektdatei. Die Zuordnung zu den Gmsh-Flächen (Schwerpunkt und Inhalt, Doku 51 § 1.3) macht der Vernetzer (PR2).
"""
import os

from src.praezise.auftrag import Flaeche


def face_hash(face):
    """Wie src/fenster/hilfen.face_hash: sitzungsübergreifend stabile Kennung einer CAD-Fläche."""
    c = face.center()
    return f"{str(face.geom_type).split('.')[-1]}_{face.area:.3f}_{c.X:.3f}_{c.Y:.3f}_{c.Z:.3f}"


def bauteile_laden(cad_pfad):
    """STEP → Liste {name, shape} wie das Programm (importer.load_step_parts)."""
    from src.geometry.importer import load_step_parts
    return load_step_parts(cad_pfad)


def programm_flaechen(shapes):
    """Flächen aller Bauteile (build123d-Formen) als `Flaeche` in Programmreihenfolge."""
    from build123d import Face
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from src.geometry.geometry_edit import ordered_faces
    out = []
    for ti, s in enumerate(shapes):
        for f in ordered_faces(s.wrapped):
            p = GProp_GProps()
            BRepGProp.SurfaceProperties_s(f, p)
            c = p.CentreOfMass()
            bf = Face(f)
            out.append(Flaeche(nummer=len(out), bauteil=ti, hash=face_hash(bf), schwerpunkt=[c.X(), c.Y(), c.Z()],
                               inhalt=float(p.Mass()), typ=str(bf.geom_type).split(".")[-1]))
    return out


def diagonale(shapes):
    """Diagonale des Hüllquaders aller Bauteile (mm) – Bezug der Toleranzen."""
    import numpy as np
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for s in shapes:
        b = s.bounding_box()
        lo = np.minimum(lo, [b.min.X, b.min.Y, b.min.Z])
        hi = np.maximum(hi, [b.max.X, b.max.Y, b.max.Z])
    return float(np.linalg.norm(hi - lo))


def schreibe_brep(shapes, pfad):
    """Alle Bauteile als Verbund in eine .brep-Datei (Gmsh liest sie mit occ.importShapes; Bauteile bleiben getrennt)."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Compound
    b = BRep_Builder()
    c = TopoDS_Compound()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, s.wrapped)
    BRepTools.Write_s(c, pfad)
    return pfad


def auftrag_aus_projektdatei(pfad, name=None):
    """Projektdatei (.json) + CAD-Datei → vollständiger Auftrag (Flächen zugeordnet). CAD-Pfad relativ zur Projektdatei."""
    import json
    with open(pfad, encoding="utf-8") as f:
        daten = json.load(f)
    return auftrag_aus_daten(daten, os.path.dirname(os.path.abspath(pfad)),
                             name=name or os.path.splitext(os.path.basename(pfad))[0], quelle=os.path.abspath(pfad))


def auftrag_aus_daten(daten, ordner, name="Rechnung", quelle=""):
    """Projektdaten (dict wie die Projektdatei) + CAD-Datei → (Auftrag, Bauteilformen). CAD-Pfad relativ zu `ordner`."""
    from src.praezise.auftrag import auftrag_aus_projekt
    cad = daten.get("cad_path") or ""
    if not os.path.isabs(cad):
        cad = os.path.join(ordner, cad)
    teile = bauteile_laden(cad)
    shapes = [p["shape"] for p in teile]
    fl = programm_flaechen(shapes)
    namen = daten.get("part_names") or [p["name"] for p in teile]
    return auftrag_aus_projekt(daten, name=name, bauteile=namen, flaechen=fl, quelle=quelle,
                               diagonale=diagonale(shapes)), shapes
