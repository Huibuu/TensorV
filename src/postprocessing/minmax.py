"""
Min/Max-Fähnchen in der Ergebnisansicht (ab v3.8.0, dokumentation/34_ui.md § 2).

Je angezeigter Ergebnisart werden der absolut größte und der absolut kleinste Wert der SICHTBAREN Geometrie markiert:
Ergebnisfläche (CAD- oder Voxelansicht) und – bei Schnittansicht – zusätzlich die Schnittfläche. Das ist genau das,
was die Farbskala zeigt. Markiert wird der Punkt selbst (kleine weiße Kugel, in der verformten Lage) und ein Schild
mit Wert und Einheit, das über einen Hinweisstrich mit dem Punkt verbunden ist und den Punkt nicht verdeckt.
(Ein zweites Fähnchen „Maximum ohne Singularität“ wurde auf Wunsch des Nutzers verworfen: angezeigt werden nur das
absolute Maximum und Minimum.)
"""
import re
import numpy as np
import vtk


def unit_of(field):
    """Einheit aus dem Namen der Ergebnisart: 'Spannung Von-Mises (MPa)' -> 'MPa'."""
    m = re.search(r"\(([^)]*)\)\s*$", str(field))
    return m.group(1) if m else ""


def fmt_value(v):
    """Wert mit 4 gültigen Stellen, deutsches Komma; Exponent nur für sehr große/kleine Beträge."""
    if not np.isfinite(v):
        return "–"
    a = abs(v)
    if a == 0:
        s = "0"
    elif a >= 1e5 or a < 1e-3:
        s = f"{v:.3e}"
    else:
        dec = max(0, 3 - int(np.floor(np.log10(a))))
        s = f"{v:.{dec}f}"
    return s.replace(".", ",")


def find_extremes(meshes, field):
    """
    meshes: angezeigte Flächen (verformt) mit dem Punktfeld `field`; NaN (z.B. Spalt außerhalb des Kontakts) zählt nicht.
    Rückgabe: {'max': (Punkt, Wert) | None, 'min': (Punkt, Wert) | None}.
    """
    import pyvista as pv
    P, V = [], []
    for m in meshes:
        m = pv.wrap(m) if m is not None else None          # auch reine VTK-Objekte (Mapper-Eingang)
        if m is None or m.n_points == 0 or field not in m.point_data:
            continue
        v = np.asarray(m.point_data[field], dtype=np.float64)
        if v.ndim != 1 or len(v) != m.n_points:
            continue
        P.append(np.asarray(m.points, dtype=np.float64))
        V.append(v)
    out = {"max": None, "min": None}
    if not V:
        return out
    P, V = np.vstack(P), np.concatenate(V)
    ok = np.isfinite(V) & np.isfinite(P).all(axis=1)        # MS1: Punkt UND Wert endlich
    if not ok.any():
        return out
    i_max = int(np.argmax(np.where(ok, V, -np.inf)))
    i_min = int(np.argmin(np.where(ok, V, np.inf)))
    out["max"], out["min"] = (P[i_max], float(V[i_max])), (P[i_min], float(V[i_min]))
    return out


# ----------------------------------------------------------------------------------------------- Darstellung
_STYLE = {   # Farbe von Rahmen/Hinweisstrich, Versatz des Schilds in Bildpunkten relativ zum Punkt
    "max": ((0.86, 0.16, 0.16), (36, 28)),
    "min": ((0.13, 0.40, 0.90), (-150, -46)),
}
_LABEL = {"max": "Max", "min": "Min"}


def label_text(kind, value, field):
    """Schildtext; Wert und Einheit im gewählten Einheitensystem (F16, intern mm/MPa; Standardsystem unverändert)."""
    from src import units as UN
    u = UN.feld_einheit(field)
    return f"{_LABEL[kind]}: {fmt_value(float(value) * UN.feld_faktor(field))}" + (f" {u}" if u else "")


def make_markers(extremes, field, size, dark_background=True):
    """
    vtk-Actors der Fähnchen: je Extrem eine Kugel am Punkt (3D, richtig verdeckt) und ein Schild mit Hinweisstrich
    (vtkCaptionActor2D, immer lesbar). size: Kugelradius [mm]. Rückgabe: Liste der Actors.
    """
    acts = []
    for kind in ("max", "min"):
        e = extremes.get(kind)
        if e is None:
            continue
        (p, v), (col, off) = e, _STYLE[kind]
        sph = vtk.vtkSphereSource()
        sph.SetCenter(*map(float, p))
        sph.SetRadius(float(size))
        sph.SetThetaResolution(16)
        sph.SetPhiResolution(12)
        m = vtk.vtkPolyDataMapper()
        m.SetInputConnection(sph.GetOutputPort())
        a = vtk.vtkActor()
        a.SetMapper(m)
        # weiße Kugel (die Farbskalen jet/turbo enthalten kein Weiß – eine rote Kugel ginge in der roten Zone unter),
        # auf weißem Hintergrund dunkelgrau
        a.GetProperty().SetColor(*((1.0, 1.0, 1.0) if dark_background else (0.15, 0.15, 0.15)))
        a.GetProperty().SetAmbient(0.6)
        a.SetPickable(False)
        acts.append(a)

        cap = vtk.vtkCaptionActor2D()
        cap.SetCaption(label_text(kind, v, field))
        cap.SetAttachmentPoint(*map(float, p))
        cap.BorderOff()
        cap.LeaderOn()
        cap.ThreeDimensionalLeaderOff()
        cap.SetPadding(4)
        cap.GetPositionCoordinate().SetCoordinateSystemToDisplay()
        cap.GetPositionCoordinate().SetValue(*off)            # relativ zum Punkt (vtkCaptionActor2D)
        cap.SetWidth(0.001)                                     # Größe folgt dem Text
        cap.SetHeight(0.001)
        tp = cap.GetCaptionTextProperty()
        tp.SetFontSize(15)
        tp.SetBold(True)
        tp.SetItalic(False)
        tp.SetShadow(False)
        # lesbar auf jedem Hintergrund: dunkle Ansicht → schwarzes Schild, weiße Schrift; helle Ansicht → umgekehrt
        # (farbige Schilder waren auf dem Farbverlauf schlecht lesbar). Max/Min unterscheiden Text und Hinweisstrich.
        fg, bg = ((1.0, 1.0, 1.0), (0.0, 0.0, 0.0)) if dark_background else ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        tp.SetColor(*fg)
        tp.SetBackgroundColor(*bg)
        tp.SetBackgroundOpacity(0.85)
        tp.SetFrame(True)
        tp.SetFrameColor(*col)
        tp.SetFrameWidth(2)
        tp.SetFontFamilyToArial()
        cap.GetTextActor().SetTextScaleModeToNone()
        cap.GetProperty().SetColor(*col)                        # Hinweisstrich
        cap.GetProperty().SetLineWidth(2)
        cap.SetPickable(False)
        acts.append(cap)
    return acts
