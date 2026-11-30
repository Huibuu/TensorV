"""
Fenster "Geometrie anpassen": kleine Änderungen am CAD-Modell, ohne das Programm zu verlassen.

Werkzeuge: Aufdicken/Abtragen, Bohrung verschieben, Durchmesser ändern, Flächen löschen, Radius hinzufügen,
Fase hinzufügen, Offset, Fläche teilen (Ebene, Linie, Rechteck, Kreis) und Flächen einer Randbedingung zuordnen
(zusammenfügen, ohne die Geometrie zu ändern). Auswahl per Rechtsklick; Teilflächen (z.B. Hälften einer Bohrung
oder Fase) werden automatisch mitgewählt, mit Alt eine einzelne Teilfläche. Kanten: die Tangentenkette wird mitgewählt, Rechtsklick auf
eine Fläche wählt ihre Randkanten.
Jede Operation läuft im Geometrieprozess (geometry_edit.GeometryWorker, mit Zeitlimit und Abbrechen) und landet in
einer Liste mit Rückgängig. Die Randbedingungen werden über die Flächenhistorie mitgeführt und auf der geänderten
Geometrie angezeigt (rot = Last, grün = Lager). Geänderte Flächen sind türkis hinterlegt.

"Übernehmen" liefert self.result (siehe _accept); Voxelnetz und Ergebnisse verwirft danach das Hauptfenster –
neu vernetzen und lösen startet der Anwender selbst.
"""
import dataclasses
import json
import os

import numpy as np
import pyvista as pv
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QLabel, QPushButton, QMessageBox,
                               QWidget, QComboBox, QStackedWidget, QDoubleSpinBox, QFormLayout, QCheckBox,
                               QGroupBox, QApplication)

from src.geometry.geometry_edit import (GeometryWorker, ordered_edges, coaxial_faces, cylinder_info, OP_LABELS,
                                        same_surface_faces, hole_feature_faces, edge_chain, face_boundary_edges,
                                        straight_boundary_edges, fillet_ends, _axis_of, sketch_frame, sketch_point,
                                        sketch_coords, sketch_split_params, sketch_snap_points, edge_polyline,
                                        GeometryEditError, write_brep)
from src.geometry.face_matching import part_faces, model_diagonal, face_info
from src.geometry.importer import part_from_solid
from src.model_swap_dialog import faces_along_ray, _faces_mesh, PickStyle
from src.clip_gizmo import ClipGizmo

COL_FORCE, COL_SUPPORT, COL_SEL, COL_CHANGED = "#e53935", "#43a047", "#ff9800", "#26c6da"
COL_HOVER = "orange"            # wie die Hover-Hervorhebung im Setup (halbtransparent)
COL_PREVIEW = "#7e57c2"         # Vorschau: transparente Ergebnisform
COL_AXIS = "#ffeb3b"            # Drehachse beim Neigen

# Werkzeuge in der Reihenfolge der Auswahlliste: (Operation, Anzeigename, Auswahl "faces"/"edges")
TOOLS = [
    ("thicken", "Aufdicken / Abtragen", "faces"),
    ("move_hole", "Bohrung verschieben", "faces"),
    ("hole_diameter", "Durchmesser ändern", "faces"),
    ("remove_faces", "Flächen löschen (Radien, Fasen, Bohrungen)", "faces"),
    ("add_fillet", "Radius hinzufügen (Kanten)", "edges"),
    ("add_chamfer", "Fase hinzufügen (Kanten)", "edges"),
    ("offset", "Offset (experimentell)", "faces"),
    ("split_face", "Fläche teilen (Ebene, Linie, Rechteck, Kreis)", "faces"),
    ("assign_bc", "Flächen einer Randbedingung zuordnen / zusammenfügen", "faces"),
    ("tilt_face", "Fläche drehen (Neigung um eine Kante)", "faces"),
    ("subtract", "Bauteil abziehen (Bohrung/Aussparung)", "faces"),
]
LIFT_REL = 2e-4                  # Versatz der Hervorhebungen gegen Z-Fighting (Anteil der Modelldiagonale)
HOLE_TOOLS = ("move_hole", "hole_diameter")          # Werkzeuge, bei denen nur Rotationsflächen getroffen werden
SPLIT_MODES = [("plane", "Ebene"), ("line", "Linie auf der Fläche"), ("rect", "Rechteck auf der Fläche"),
               ("circle", "Kreis auf der Fläche")]
ASSIGN_ACTIONS = ["Auswahl zur Randbedingung hinzufügen", "Auswahl aus der Randbedingung entfernen",
                  "Randbedingung auf die Auswahl beschränken"]


EDGE_HINT = ("Kanten per Klick wählen (Strg = mehrere) – tangential anschließende Kanten (z.B. beide Hälften "
             "eines Bohrungsrands) werden mitgewählt. Klick auf eine Fläche statt auf eine Kante wählt ihre "
             "Randkanten (z.B. oberer und unterer Rand einer Bohrung, mit Strg einzelne wieder abwählen).")


def _spin(lo, hi, val, dec=3, suffix=" mm", step=0.5):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    s.setSuffix(suffix)
    return s


def _edge_polylines(shape, n=24):
    """
    Polylinien der B-Rep-Kanten eines Solids – für Anzeige und Kantenauswahl. None (nicht angezeigt, nicht wählbar)
    für entartete Kanten, Nahtkanten und Trennlinien zwischen Teilflächen derselben Trägerfläche (z.B. zwischen den
    beiden Hälften einer Bohrung) – dort gibt es nichts zu verrunden oder zu fasen.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRep import BRep_Tool
    from src.geometry.geometry_edit import _edge_face_map, _same_surface, _diag, _surface_type
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface, GeomAbs_OtherSurface
    from OCP.TopoDS import TopoDS
    e2f = _edge_face_map(shape.wrapped)
    tol = 1e-5 * _diag(shape.wrapped)
    out = []
    for e in ordered_edges(shape.wrapped):
        if BRep_Tool.Degenerated_s(e):
            out.append(None)
            continue
        k = e2f.FindIndex(e)
        if k > 0:
            fs = []
            for f in e2f.FindFromIndex(k):
                if all(not f.IsSame(g) for g in fs):
                    fs.append(TopoDS.Face(f))
            if len(fs) == 1:                    # Nahtkante (beide Seiten dieselbe Fläche)
                out.append(None)
                continue
            if len(fs) == 2 and _surface_type(fs[0]) == _surface_type(fs[1]) and _surface_type(fs[0]) not in (
                    GeomAbs_BSplineSurface, GeomAbs_BezierSurface, GeomAbs_OtherSurface):
                if _same_surface(fs[0], fs[1], tol):
                    out.append(None)            # Trennlinie zwischen Teilflächen
                    continue
        c = BRepAdaptor_Curve(e)
        us = np.linspace(c.FirstParameter(), c.LastParameter(), n)
        out.append(np.array([[q.X(), q.Y(), q.Z()] for q in (c.Value(float(u)) for u in us)]))
    return out


def _polylines_mesh(polys):
    """Polylinien (Liste von (n, 3)-Arrays, None wird übersprungen) als ein Linien-Netz."""
    pts, lines, k = [], [], 0
    for poly in polys:
        if poly is None or len(poly) < 2:
            continue
        pts.append(poly)
        lines.append(np.hstack([[len(poly)], np.arange(k, k + len(poly))]))
        k += len(poly)
    if not pts:
        return None
    m = pv.PolyData(np.vstack(pts))
    m.lines = np.hstack(lines)
    return m


class MoveGizmo(ClipGizmo):
    """
    Nur die drei Verschiebe-Pfeile des Schnitt-Werkzeugs (ohne Drehbögen und Ebene), ausgerichtet an den Achsen des
    Modellsystems (R: Modellsystem → Rahmen). Ziehen am Pfeil verschiebt den Ursprung entlang der Achse, Strg = runde
    Schritte. on_change(normal, origin, final) wie beim Schnitt-Werkzeug.
    """

    def __init__(self, plotter, bounds, origin, R, on_change):
        super().__init__(plotter, bounds, R[:, 2], origin, on_change)
        keep = []
        for h in self.handles:
            if h[1] in ("move", None):
                keep.append(h)
            else:
                self.overlay.RemoveActor(h[0])
        self.handles = keep
        for a in (self.plane_actor, self.outline_actor):
            self.ren.RemoveActor(a)
        self.R = np.array(R, dtype=float)           # lokale Achse i = Achse i des Modellsystems
        self._update_matrices()


class _EditStyle(PickStyle):
    """PickStyle plus Ziehen am Pfeil-Werkzeug: ein Treffer auf einen Pfeil dreht nicht die Kamera, sondern verschiebt."""

    def __init__(self, on_right_click, on_hover, get_gizmo, on_left_click=None):
        super().__init__(on_right_click, on_hover)
        self._get_gizmo = get_gizmo
        self._on_left_click = on_left_click     # (x, y) -> bool: Linksklick ohne Ziehen (Skizzenpunkt); True = verbraucht
        self._press_at = None
        self.AddObserver("LeftButtonPressEvent", self._left_press)
        self.AddObserver("LeftButtonReleaseEvent", self._left_release)
        self.AddObserver("MouseMoveEvent", self._gizmo_move)

    def _left_press(self, obj, event):
        gz = self._get_gizmo()
        x, y = self.GetInteractor().GetEventPosition()
        self._press_at = (x, y)
        if gz is not None and gz.press(x, y):
            self._press_at = None
            self.GetInteractor().Render()
            return
        self.OnLeftButtonDown()

    def _left_release(self, obj, event):
        gz = self._get_gizmo()
        if gz is not None and gz.dragging:
            gz.release()
            self.GetInteractor().Render()
            return
        self.OnLeftButtonUp()
        x, y = self.GetInteractor().GetEventPosition()
        p, self._press_at = self._press_at, None
        if self._on_left_click is not None and p is not None and abs(p[0] - x) + abs(p[1] - y) <= 4:
            self._on_left_click(x, y)               # kein Ziehen: Klick (die Kamera hat sich dabei nicht bewegt)

    def _gizmo_move(self, obj, event):
        gz = self._get_gizmo()
        if gz is None:
            return
        x, y = self.GetInteractor().GetEventPosition()
        if gz.dragging:
            gz.drag(x, y, snap=bool(self.GetInteractor().GetControlKey()))
            self.GetInteractor().Render()
        elif gz.hover(x, y):
            self.GetInteractor().Render()


class GeometryEditDialog(QDialog):
    def __init__(self, parts, bcs, parent=None, style_sheet=None, bg_white=False, R=None, abziehen=None):
        """abziehen: (A, B) = Bauteilnummern ab 0 – Werkzeug „Bauteil abziehen“ vorgewählt (PM1, Handgriff der Prüfliste).
        R: Gitterausrichtung (F21). Die Körper liegen im Rahmen; Vektoren, die der Nutzer im CAD-System eingibt
        (Bohrung verschieben), werden mit R in den Rahmen gedreht."""
        super().__init__(parent)
        self.R = np.eye(3) if R is None else np.asarray(R, dtype=float)
        self.setWindowTitle("Geometrie anpassen")
        self.resize(1500, 900)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        if style_sheet:
            self.setStyleSheet(style_sheet.replace("QMainWindow", "QDialog"))
        self.bg_white = bool(bg_white)
        self.bcs = bcs
        self.result = None
        self.worker = GeometryWorker()
        self.worker.start()                 # OCCT im Geometrieprozess lädt, während das Fenster aufgebaut wird
        self._pending = None                # Operation, die gerade im Geometrieprozess läuft
        self._dyn = []
        self._last_click = None
        self.sel_part = None                # Auswahl: Bauteil + lokale Flächen-/Kantenindizes
        self.sel_ids = []
        self._preview = None                # fertig berechnete Vorschau: {"key", "state", "part", "op"}
        self._prev_actors = []
        self._base_actor = None             # Anzeige des Modells (wird in der Vorschau abgeblendet)
        self.gizmo = None                   # Pfeil-Werkzeug (Bohrung verschieben)
        self._ghost = None                  # verschobene Auswahl beim Ziehen
        self._tilt_axes = []                # mögliche Drehachsen der gewählten Fläche: (Anfang, Richtung, Länge)
        self._fil_ends = None               # Anfang/Ende der gewählten Kantenketten (Radienverlauf)
        self._sk = None                     # Skizze (Fläche teilen): Flächendaten, Einrastpunkte, Bezugskanten
        self._sk_clicks = []                # gesetzte Skizzenpunkte (lokale Koordinaten, exakt)
        self._sk_exact = {}                 # exakte Werte der Felder, wo ein Klick sie gesetzt hat (Feld rundet auf 3 Stellen)
        self._sub_queue = None              # Bauteil abziehen von mehreren Bauteilen: noch ausstehende Ziele (BO1)
        self._sub_info = None               # Werkzeugbauteil, übersprungene Bauteile, Anzahl erledigt
        self._sub_n = 0                     # Zähler für die Dateien des Werkzeugkörpers

        self.diag = model_diagonal(parts)
        self.lin_tol = 1e-3 * self.diag
        state0 = self._make_state([dict(p) for p in parts], None, None)
        state0["orig_map"] = {i: [i] for i in range(len(state0["faces"]))}
        state0["changed"] = set()
        state0["bc_over"] = {}
        state0["label"] = "Ausgangsmodell"
        state0["volume"] = None              # wird bei der ersten Operation vom Geometrieprozess bestimmt
        self.states = [state0]
        self.orig_faces = state0["faces"]
        self.bc_orig = self._bc_original_faces(parts)

        self._build_ui()
        self._rebuild_scene(reset_camera=True)
        self._on_tool_changed(0)
        if abziehen is not None:                                      # PM1: Handgriff „Bauteil abziehen …“ der Prüfliste
            a, b = (int(abziehen[0]), int(abziehen[1]))
            if 0 <= a < self.sub_tool.count() and 0 <= b < self.sub_target.count():
                self.tool_combo.setCurrentIndex([t[0] for t in TOOLS].index("subtract"))
                self.sub_tool.setCurrentIndex(a)
                self.sub_target.setCurrentIndex(b)

    # ------------------------------------------------------------------------------------------
    # Zustand
    # ------------------------------------------------------------------------------------------
    def _make_state(self, parts, prev, changed_part, info=None):
        """
        Flächen (FaceInfo, global nummeriert), Offsets und Kanten je Bauteil; unveränderte Bauteile übernehmen.
        Im geänderten Bauteil werden nur die Flächen neu aufbereitet, die die Operation geändert hat (info["changed"]);
        unveränderte Flächen übernehmen Tessellierung und Kennwerte ihrer Vorgängerfläche. Abtastpunkte für den
        Flächenabgleich entstehen erst bei Bedarf (FaceInfo.samples).
        """
        faces, offsets, edges = [], [], []
        for pi, p in enumerate(parts):
            offsets.append(len(faces))
            if prev is not None and pi != changed_part:
                old = [f for f in prev["faces"] if f.part_idx == pi]
                faces.extend(dataclasses.replace(f, index=len(faces) + k) for k, f in enumerate(old))
                edges.append(prev["edges"][pi])
            else:
                only = reuse = None
                if prev is not None and info is not None:
                    changed = set(info["changed"])
                    off = prev["offsets"][pi]
                    reuse = {}
                    for i, js in info["mapping"].items():
                        js = list(js)
                        if len(js) == 1 and js[0] not in changed:
                            reuse[js[0]] = prev["faces"][off + int(i)]
                    only = changed
                faces.extend(part_faces(p["shape"], pi, len(faces), self.lin_tol, with_samples=False,
                                        only=only, reuse=reuse))
                edges.append(_edge_polylines(p["shape"]))
        offsets.append(len(faces))
        return {"parts": parts, "faces": faces, "offsets": offsets, "edges": edges}

    @property
    def state(self):
        return self.states[-1]

    def _bc_original_faces(self, parts):
        """Je Randbedingung die globalen Indizes ihrer Flächen im Ausgangsmodell."""
        out = []
        for bc in self.bcs:
            entries = bc.get("face_entries") or [{"face": f, "part_idx": bc.get("part_idx", 0)} for f in bc.get("faces", [])]
            idx = []
            for e in entries:
                f = e["face"]
                pi = e.get("part_idx") or 0
                lo, hi = self.state["offsets"][pi], self.state["offsets"][pi + 1]
                for j in range(lo, hi):
                    if self.orig_faces[j].face.wrapped.IsSame(f.wrapped):
                        idx.append(j)
                        break
            out.append(idx)
        return out

    def _bc_current(self, b):
        """Aktuelle Flächen einer Randbedingung und ob eine ihrer Flächen verloren ging."""
        over = self.state.get("bc_over", {}).get(b)
        if over is not None:                      # vom Nutzer zugeordnet (Werkzeug "Randbedingung zuordnen")
            return list(over[0]), bool(over[1]) or not over[0]
        cur, lost = [], False
        for o in self.bc_orig[b]:
            imgs = self.state["orig_map"].get(o, [])
            lost |= not imgs
            cur.extend(j for j in imgs if j not in cur)
        return cur, lost

    def _bc_name(self, b):
        bc = self.bcs[b]
        return bc.get("display") or bc.get("subtype") or f"Randbedingung {b + 1}"

    # ------------------------------------------------------------------------------------------
    # Oberfläche
    # ------------------------------------------------------------------------------------------
    def _build_ui(self):
        root = QHBoxLayout(self)
        side = QVBoxLayout()

        how = QLabel("<b>Auswahl:</b> Klick · <b>Strg</b>+Klick = mehrere / abwählen · "
                     "erneuter Klick an derselben Stelle = Fläche dahinter · <b>Alt</b>+Klick = nur diese "
                     "Teilfläche/Kante · linke Taste dreht")
        how.setWordWrap(True)
        side.addWidget(how)
        grp = QGroupBox("Werkzeug")
        gl = QVBoxLayout(grp)
        self.tool_combo = QComboBox()
        for _, label, _ in TOOLS:
            self.tool_combo.addItem(label)
        self.tool_combo.currentIndexChanged.connect(self._on_tool_changed)
        gl.addWidget(self.tool_combo)
        self.pages = QStackedWidget()
        # Aufdicken / Abtragen
        w = QWidget(); f = QFormLayout(w)
        self.thick_val = _spin(-1000, 1000, 1.0)
        f.addRow("Dicke:", self.thick_val)
        f.addRow(self._hint("Positiv = Material dazu (aufdicken), negativ = Material weg (abtragen). "
                            "Die Fläche wird senkrecht zu sich selbst versetzt; mehrere zusammenhängende "
                            "Flächen werden gemeinsam aufgedickt."))
        self.pages.addWidget(w)
        # Bohrung verschieben
        w = QWidget(); f = QFormLayout(w)
        self.mv_x, self.mv_y, self.mv_z = (_spin(-10000, 10000, 0.0) for _ in range(3))
        f.addRow("ΔX:", self.mv_x); f.addRow("ΔY:", self.mv_y); f.addRow("ΔZ:", self.mv_z)
        f.addRow(self._hint("Bohrung per Klick wählen – die ganze Bohrung wird mitgewählt (alle Teilflächen, "
                            "Fasen, Senkungen, Radien, Stufen). Taschen: alle Flächen mit Strg wählen."))
        self.pages.addWidget(w)
        # Durchmesser
        w = QWidget(); f = QFormLayout(w)
        self.dia_cur = QLabel("–")
        self.dia_val = _spin(0.001, 10000, 10.0)
        f.addRow("aktuell:", self.dia_cur)
        f.addRow("neuer Ø:", self.dia_val)
        f.addRow(self._hint("Zylinderfläche einer Bohrung oder eines Zapfens per Klick wählen."))
        self.pages.addWidget(w)
        # Flächen löschen
        w = QWidget(); f = QFormLayout(w)
        f.addRow(self._hint("Flächen eines Merkmals wählen (Radius, Fase, Bohrung, Tasche, Rippe). Die "
                            "Nachbarflächen schließen die Lücke. Teilflächen werden automatisch mitgewählt."))
        self.pages.addWidget(w)
        # Radius hinzufügen
        w = QWidget(); f = QFormLayout(w)
        self.fil_val = _spin(0.001, 1000, 1.0)
        self.fil_var = QCheckBox("Radienverlauf (Anfang → Ende)")
        self.fil_val2 = _spin(0.001, 1000, 2.0)
        self.fil_swap = QCheckBox("Enden tauschen")
        self.fil_lbl1, self.fil_lbl2 = QLabel("Radius:"), QLabel("Radius Ende:")
        f.addRow(self.fil_lbl1, self.fil_val)
        f.addRow("", self.fil_var)
        f.addRow(self.fil_lbl2, self.fil_val2)
        f.addRow("", self.fil_swap)
        f.addRow(self._hint(EDGE_HINT + " Radienverlauf: der Radius ändert sich linear vom Anfang (R1, grün) zum Ende "
                            "(R2, rot) der Kante bzw. Kantenkette; die Markierungen erscheinen nach der Kantenwahl. "
                            "Geschlossene Ketten (Bohrungsrand) haben kein Ende – dort nur konstanter Radius."))

        def _fil_var(on):
            self.fil_lbl1.setText("Radius Anfang:" if on else "Radius:")
            for wd in (self.fil_lbl2, self.fil_val2, self.fil_swap):
                wd.setVisible(on)
            if self._tool()[0] == "add_fillet":
                self._show_selection()
        self.fil_var.toggled.connect(_fil_var)
        self.fil_swap.toggled.connect(lambda *_: self._tool()[0] == "add_fillet" and self._show_selection())
        _fil_var(False)
        self.pages.addWidget(w)
        # Fase hinzufügen
        w = QWidget(); f = QFormLayout(w)
        self.cha_mode = QComboBox()
        self.cha_mode.addItems(["gleicher Abstand", "zwei Abstände", "Abstand + Winkel"])
        self.cha_d1 = _spin(0.001, 1000, 1.0)
        self.cha_d2 = _spin(0.001, 1000, 1.0)
        self.cha_ang = _spin(0.1, 89.9, 45.0, dec=1, suffix=" °", step=5.0)
        self.cha_flip = QCheckBox("Seiten tauschen")
        f.addRow("Art:", self.cha_mode)
        f.addRow("Abstand:", self.cha_d1)
        f.addRow("2. Abstand:", self.cha_d2)
        f.addRow("Winkel:", self.cha_ang)
        f.addRow("", self.cha_flip)
        f.addRow(self._hint(EDGE_HINT + " Bei zwei Abständen bzw. Winkel gilt der (erste) Abstand auf einer der beiden "
                            "angrenzenden Flächen – „Seiten tauschen“ wechselt sie."))

        def _cha_mode(i):
            self.cha_d2.setEnabled(i == 1)
            self.cha_ang.setEnabled(i == 2)
            self.cha_flip.setEnabled(i != 0)
        self.cha_mode.currentIndexChanged.connect(_cha_mode)
        _cha_mode(0)
        self.pages.addWidget(w)
        # Offset
        w = QWidget(); f = QFormLayout(w)
        self.off_val = _spin(-1000, 1000, 0.5)
        self.off_all = QCheckBox("ganzes Bauteil")
        self.off_all.toggled.connect(lambda *_: self._update_sel_label())
        f.addRow("Abstand:", self.off_val)
        f.addRow("", self.off_all)
        f.addRow(self._hint("Experimentell: klappt meist nur bei Ebenen, Zylindern und einfachen Übergängen. "
                            "Bei Freiformflächen 'Aufdicken / Abtragen' verwenden."))
        self.pages.addWidget(w)
        # Fläche teilen
        w = QWidget(); f = QFormLayout(w)
        self.split_mode = QComboBox()
        for _, label in SPLIT_MODES:
            self.split_mode.addItem(label)
        self.sp_pt = [_spin(-1e6, 1e6, 0.0) for _ in range(3)]
        self.sp_dir = [_spin(-1e6, 1e6, v, dec=4, suffix="", step=0.1) for v in (1.0, 0.0, 0.0)]
        self.sp_w = _spin(0.001, 1e6, 10.0)
        self.sp_h = _spin(0.001, 1e6, 10.0)
        self.sp_ang = _spin(-360, 360, 0.0, dec=3, suffix=" °", step=5.0)
        self.sp_r = _spin(0.001, 1e6, 5.0)
        # Skizze (Linie, Rechteck, Kreis): Maße relativ zu einer Bezugskante der Fläche
        self.sk_edge = QComboBox()
        self.sk_flip = QCheckBox("Maße vom Kantenende")
        self.sk_a = _spin(-1e6, 1e6, 0.0)
        self.sk_b = _spin(-1e6, 1e6, 0.0)
        self.sk_info = QLabel("")
        self.sk_info.setWordWrap(True)
        self.sp_pt_lbl, self.sp_dir_lbl = QLabel("Punkt:"), QLabel("Normale:")
        f.addRow("Art:", self.split_mode)
        self.sp_pt_w, self.sp_dir_w = QWidget(), QWidget()
        for lbl, boxes, cont in ((self.sp_pt_lbl, self.sp_pt, self.sp_pt_w), (self.sp_dir_lbl, self.sp_dir, self.sp_dir_w)):
            row = QHBoxLayout(cont)
            row.setContentsMargins(0, 0, 0, 0)
            for bx in boxes:
                row.addWidget(bx)
            f.addRow(lbl, cont)
        (self.sk_edge_lbl, self.sk_a_lbl, self.sk_b_lbl, self.sp_w_lbl, self.sp_h_lbl, self.sp_ang_lbl,
         self.sp_r_lbl) = (QLabel(t) for t in ("Bezugskante:", "a:", "b:", "Breite:", "Höhe:", "Winkel:", "Radius:"))
        f.addRow(self.sk_edge_lbl, self.sk_edge)
        f.addRow("", self.sk_flip)
        f.addRow(self.sk_a_lbl, self.sk_a); f.addRow(self.sk_b_lbl, self.sk_b)
        f.addRow(self.sp_w_lbl, self.sp_w); f.addRow(self.sp_h_lbl, self.sp_h)
        f.addRow(self.sp_ang_lbl, self.sp_ang); f.addRow(self.sp_r_lbl, self.sp_r)
        f.addRow(self.sk_info)
        hint = self._hint("Fläche per Klick wählen. Maße relativ zur Bezugskante: a entlang der Kante (Achse rot), "
                          "b von ihr in die Fläche (grün). Punkte auch per Linksklick ohne Ziehen: rastet auf Ecken, "
                          "Kantenmitten, Kreismittelpunkte und Kanten ein (Rechteck: zwei Gegenecken, Kreis: Mitte und "
                          "Randpunkt, Linie: zwei Punkte).")
        hint.setToolTip("Ebene: Punkt und Normale im Modellsystem. Linie, Rechteck, Kreis: Skizze auf einer ebenen Fläche, "
                        "gelb gezeichnet, die entstehende Teilfläche türkis. Alle Maße lassen sich nach dem Klicken im Feld "
                        "ändern. Die Geometrie bleibt gleich; 'Vorschau' zeigt das genaue Ergebnis, danach lässt sich eine "
                        "Randbedingung mit 'Flächen zuordnen' auf einen Teil beschränken.")
        f.addRow(hint)

        def _split_mode(i):
            m = SPLIT_MODES[i][0]
            self.sp_pt_lbl.setText("Punkt:")
            self.sp_dir_lbl.setText("Normale:")
            for wd in (self.sp_pt_lbl, self.sp_pt_w, self.sp_dir_lbl, self.sp_dir_w):
                wd.setVisible(m == "plane")
            for wd in (self.sk_edge_lbl, self.sk_edge, self.sk_flip, self.sk_a_lbl, self.sk_a, self.sk_b_lbl, self.sk_b,
                       self.sk_info):
                wd.setVisible(m != "plane")
            for wd in (self.sp_w_lbl, self.sp_w, self.sp_h_lbl, self.sp_h):
                wd.setVisible(m == "rect")
            for wd in (self.sp_r_lbl, self.sp_r):
                wd.setVisible(m == "circle")
            for wd in (self.sp_ang_lbl, self.sp_ang):
                wd.setVisible(m == "line")
            what = {"rect": "Ecke", "circle": "Mitte", "line": "Punkt"}.get(m, "")
            self.sk_a_lbl.setText(f"{what} a (entlang):")
            self.sk_b_lbl.setText(f"{what} b (Abstand):")
            self.sp_w_lbl.setText("Breite (entlang):")
            self.sp_h_lbl.setText("Höhe (Abstand):")
            self.sp_ang_lbl.setText("Winkel zur Kante:")
            self._sketch_defaults()
        self.split_mode.currentIndexChanged.connect(_split_mode)
        _split_mode(0)
        self.pages.addWidget(w)
        # Flächen einer Randbedingung zuordnen
        w = QWidget(); f = QFormLayout(w)
        self.assign_bc = QComboBox()
        for b in range(len(self.bcs)):
            self.assign_bc.addItem(f"{b + 1}: {self._bc_name(b)}")
        self.assign_act = QComboBox()
        self.assign_act.addItems(ASSIGN_ACTIONS)
        f.addRow("Randbedingung:", self.assign_bc)
        f.addRow("Aktion:", self.assign_act)
        f.addRow(self._hint("Mehrere Flächen (Strg + Klick; hier wird jede Fläche einzeln gewählt, auch Teile "
                            "einer geteilten Fläche) zu einer Randbedingung zusammenfügen oder eine Randbedingung auf "
                            "einen Teil beschränken, z.B. nach 'Fläche teilen'. Die Geometrie bleibt unverändert. "
                            "Randbedingung und Auswahl müssen sich im selben Bauteil befinden."))
        self.pages.addWidget(w)
        # Fläche drehen
        w = QWidget(); f = QFormLayout(w)
        self.tilt_axis = QComboBox()
        self.tilt_pt = [_spin(-1e6, 1e6, 0.0) for _ in range(3)]
        self.tilt_dir = [_spin(-1e6, 1e6, v, dec=4, suffix="", step=0.1) for v in (0.0, 1.0, 0.0)]
        self.tilt_ang = _spin(-89, 89, 5.0, dec=2, suffix=" °", step=1.0)
        f.addRow("Drehachse:", self.tilt_axis)
        for lbl, boxes in (("Punkt:", self.tilt_pt), ("Richtung:", self.tilt_dir)):
            row = QHBoxLayout()
            for bx in boxes:
                row.addWidget(bx)
            f.addRow(lbl, row)
        f.addRow("Winkel:", self.tilt_ang)
        f.addRow(self._hint("Ebene Fläche(n) per Rechtsklick wählen, dann eine ihrer geraden Randkanten als Drehachse "
                            "(gelb, Pfeil = Richtung). Die Fläche dreht sich starr um die Achse, die Nachbarflächen "
                            "werden verlängert bzw. gekürzt. Positiver Winkel = Rechtsschraubensinn um die Richtung "
                            "(Daumen in Pfeilrichtung); dreht die Fläche nach außen, kommt ein Keil Material dazu. "
                            "Punkt/Richtung (Modellsystem) lassen sich auch von Hand ändern; die Achse muss in der "
                            "Fläche liegen und darf sie nicht durchschneiden. Bei Löchern in der Fläche kann OCCT bei "
                            "großen Winkeln scheitern."))
        self.tilt_axis.currentIndexChanged.connect(self._tilt_axis_chosen)
        self.pages.addWidget(w)
        # Bauteil abziehen (BO1)
        w = QWidget(); f = QFormLayout(w)
        namen = [f"{i + 1}: {p.get('name') or 'Bauteil'}" for i, p in enumerate(self.state["parts"])]
        self.sub_tool = QComboBox(); self.sub_tool.addItems(namen)
        self.sub_target = QComboBox(); self.sub_target.addItems(namen)
        if len(namen) > 1:
            self.sub_target.setCurrentIndex(1)
        self.sub_all = QCheckBox("von allen anderen abziehen")
        self.sub_all.setToolTip("A wird nacheinander von jedem anderen Bauteil abgezogen, das es durchdringt; "
                                "Bauteile ohne Schnitt werden übersprungen.")
        f.addRow("Werkzeug A (bleibt):", self.sub_tool)
        f.addRow("abziehen von B:", self.sub_target)
        f.addRow("", self.sub_all)
        f.addRow(self._hint("Bauteil A wird von Bauteil B abgezogen: A bleibt unverändert, B bekommt dort eine "
                            "Aussparung, wo A in B hineinragt (z. B. Bolzen von Platte = Bohrung). Werkstoff, Lager, "
                            "Lasten und Kontakte von B bleiben, soweit ihre Flächen erhalten sind. Mit einem Rechtsklick "
                            "auf ein Bauteil im 3D-Fenster wird es als B eingetragen. Schneiden sich A und B nicht, "
                            "meldet das Fenster es und ändert nichts."))
        self.pages.addWidget(w)
        gl.addWidget(self.pages)
        self.sel_label = QLabel("Keine Auswahl")
        self.sel_label.setWordWrap(True)
        gl.addWidget(self.sel_label)
        row = QHBoxLayout()
        self.btn_clear = QPushButton("Auswahl leeren")
        self.btn_clear.clicked.connect(self._clear_selection)
        self.btn_preview = QPushButton("Vorschau")
        self.btn_preview.setToolTip("Rechnet die Änderung und zeigt das Ergebnis transparent – ohne sie zu übernehmen. "
                                    "„Ausführen“ übernimmt die Vorschau sofort, wenn sich nichts geändert hat.")
        self.btn_preview.clicked.connect(lambda *_: self._run(preview=True))
        self.btn_run = QPushButton("Ausführen")
        self.btn_run.setObjectName("PrimaryButton")
        self.btn_run.clicked.connect(lambda *_: self._run())
        row.addWidget(self.btn_clear); row.addWidget(self.btn_preview); row.addWidget(self.btn_run)
        gl.addLayout(row)
        side.addWidget(grp)
        # jede Änderung eines Werts macht eine fertige Vorschau ungültig; Pfeile/Drehachse folgen den Werten
        for sb in self.pages.findChildren(QDoubleSpinBox):
            sb.valueChanged.connect(self._params_changed)
        for cb in self.pages.findChildren(QComboBox):
            cb.currentIndexChanged.connect(self._params_changed)
        for ck in self.pages.findChildren(QCheckBox):
            ck.toggled.connect(self._params_changed)

        self.busy_label = QLabel("")
        self.busy_label.setWordWrap(True)
        self.btn_cancel_op = QPushButton("Operation abbrechen")
        self.btn_cancel_op.clicked.connect(self._cancel_op)
        self.btn_cancel_op.hide()
        side.addWidget(self.busy_label)
        side.addWidget(self.btn_cancel_op)

        side.addWidget(QLabel("<b>Änderungen</b>"))
        self.op_list = QListWidget()
        side.addWidget(self.op_list, 1)
        self.btn_undo = QPushButton("Letzte Änderung rückgängig")
        self.btn_undo.clicked.connect(self._undo)
        side.addWidget(self.btn_undo)
        self.bc_label = QLabel("")
        self.bc_label.setWordWrap(True)
        side.addWidget(self.bc_label)

        side.addSpacing(10)
        note = self._hint("Nach dem Übernehmen werden Voxelnetz und Ergebnisse verworfen. Danach "
                          "'Rechnen' (das Voxelnetz entsteht dabei von selbst).")
        side.addWidget(note)
        self.btn_ok = QPushButton("Übernehmen")
        self.btn_ok.setObjectName("SuccessButton")
        self.btn_ok.clicked.connect(self._accept)
        btn_close = QPushButton("Abbrechen (nichts ändern)")
        btn_close.clicked.connect(self.reject)
        side.addWidget(self.btn_ok)
        side.addWidget(btn_close)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(380)
        root.addWidget(side_w)

        self.plotter = QtInteractor(self)
        self.plotter.set_background("white" if self.bg_white else "black")
        root.addWidget(self.plotter.interactor, 1)
        # Bedienung wie im Setup: linke Taste dreht, Klick (links oder rechts) wählt (ohne Zoom), Hover hebt hervor
        self._style = _EditStyle(lambda x, y, ctrl: self.on_right_click(x, y, ctrl), self.schedule_hover,
                                 lambda: self.gizmo, lambda x, y: self._links_klick(x, y))
        self.plotter.iren.style = self._style   # über PyVista: bleibt auch nach Doppelklick (v4.0.0)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._do_hover)
        self._hover_pos = None
        self._hover_key = None
        self._hover_actor = None
        self._edge_segs = None
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self._poll)

    @staticmethod
    def _hint(text):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #888888;")
        return lbl

    # ------------------------------------------------------------------------------------------
    # Darstellung
    # ------------------------------------------------------------------------------------------
    def _rebuild_scene(self, reset_camera=False):
        cam = None if reset_camera else self.plotter.camera_position
        self._remove_gizmo()                    # liegt in einer eigenen Renderer-Ebene, plotter.clear() erfasst es nicht
        self._prev_actors = []
        self.plotter.clear()
        self.plotter.enable_lightkit()
        st = self.state
        self.face_mesh = _faces_mesh(st["faces"], with_ids=True)
        self._base_actor = self.plotter.add_mesh(self.face_mesh, color="#b0b0b0", smooth_shading=False, pickable=False)
        edge_col = "#333333" if self.bg_white else "#202020"
        lines_mesh = _polylines_mesh([poly for polys in st["edges"] for poly in polys])
        if lines_mesh is not None:              # B-Rep-Kanten (kein Anzeige-Netz des Bauteils nötig)
            self.plotter.add_mesh(lines_mesh, color=edge_col, line_width=1, pickable=False)
        T = np.asarray(self.face_mesh.points)[self.face_mesh.faces.reshape(-1, 4)[:, 1:]]
        self._tri = (T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0], np.asarray(self.face_mesh.cell_data["face_id"]))
        # Randbedingungen auf der aktuellen Geometrie
        lines = []
        for b in range(len(self.bcs)):
            cur, lost = self._bc_current(b)
            m = self._lift(_faces_mesh([st["faces"][j] for j in cur]), 1)
            if m is not None:
                col = COL_SUPPORT if self.bcs[b].get("type") == "support" else COL_FORCE
                self.plotter.add_mesh(m, color=col, opacity=0.9, pickable=False, reset_camera=False)
            if lost:
                lines.append(f"⚠ {self._bc_name(b)}: Fläche entfernt – wird beim Übernehmen zur Prüfung vorgelegt")
        self.bc_label.setText("<br>".join(lines))
        ch = self._lift(_faces_mesh([st["faces"][j] for j in st["changed"]]), 2)
        if ch is not None:
            self.plotter.add_mesh(ch, color=COL_CHANGED, opacity=0.45, pickable=False, reset_camera=False)
        if cam is not None:
            self.plotter.camera_position = cam
        else:
            self.plotter.reset_camera()
        self._edge_actor = None
        self._hover_actor = None
        self._hover_key = None
        self._edge_segs = None
        self._show_selection()

    def _lift(self, m, stufe=1):
        """
        Hervorhebungsnetz minimal entlang der Außennormalen versetzen (Stufe 1 … 4 = Lagerung, Änderung, Auswahl, Hover):
        liegt es exakt auf der Bauteilfläche, flimmert es (Z-Fighting) und verschwindet teilweise im Bauteil – wie die
        Schnittkappe (Doku 40). Die Dreiecke der Flächen sind nach außen orientiert (face_matching).
        """
        if m is None or m.n_points == 0:
            return m
        n = m.compute_normals(cell_normals=False, point_normals=True, split_vertices=True, feature_angle=30.0,
                              auto_orient_normals=False, consistent_normals=False).copy(deep=True)   # eigene Punkte
        b = np.asarray(self.face_mesh.bounds, dtype=float)
        eps = LIFT_REL * float(np.linalg.norm([b[1] - b[0], b[3] - b[2], b[5] - b[4]])) * stufe
        n.points = np.asarray(n.points) + eps * np.asarray(n.point_data["Normals"])
        return n

    def _tool(self):
        return TOOLS[self.tool_combo.currentIndex()]

    def _show_selection(self):
        self._clear_preview(render=False)       # Auswahl geändert -> eine fertige Vorschau gilt nicht mehr
        for a in self._dyn:
            self.plotter.remove_actor(a, render=False)
        self._dyn = []
        self._ghost = None
        st = self.state
        mode = self._tool()[2]
        if mode == "edges":
            m = _polylines_mesh([poly for polys in st["edges"] for poly in polys])
            if m is not None:
                self._dyn.append(self.plotter.add_mesh(m, color="#ffffff" if not self.bg_white else "#000000",
                                                       line_width=2, pickable=False, reset_camera=False))
            if self.sel_part is not None and self.sel_ids:
                sp = [st["edges"][self.sel_part][i] for i in self.sel_ids if st["edges"][self.sel_part][i] is not None]
                for poly in sp:
                    self._dyn.append(self.plotter.add_mesh(pv.lines_from_points(poly), color=COL_SEL, line_width=6,
                                                           pickable=False, reset_camera=False))
                if self._tool()[0] == "add_fillet" and self.fil_var.isChecked():
                    self._show_fillet_ends()
        elif self.sel_part is not None and self.sel_ids:
            off = st["offsets"][self.sel_part]
            m = self._lift(_faces_mesh([st["faces"][off + i] for i in self.sel_ids]), 3)
            if m is not None:
                self._dyn.append(self.plotter.add_mesh(m, color=COL_SEL, opacity=1.0, pickable=False,
                                                       reset_camera=False))
                if self._tool()[0] == "move_hole":      # Auswahl als „Geist“, der beim Ziehen mitwandert
                    self._ghost = self.plotter.add_mesh(m.copy(), color=COL_PREVIEW, opacity=0.5, pickable=False,
                                                        reset_camera=False)
                    self._dyn.append(self._ghost)
            if self._tool()[0] == "tilt_face":
                self._show_tilt_axis()
            if self._tool()[0] == "split_face":
                self._show_split_overlay()
        else:
            self._sk = None
        self._update_sel_label()
        self._update_gizmo()
        self.plotter.render()

    # ------------------------------------------------------------------------------------------
    # Werkzeug-Hilfen: Pfeile (Bohrung verschieben), Drehachse, Radienverlauf
    # ------------------------------------------------------------------------------------------
    def _sel_centroid(self):
        """Schwerpunkt der gewählten Flächen im Rahmen."""
        st = self.state
        cs = [np.asarray(st["faces"][st["offsets"][self.sel_part] + i].centroid, dtype=float) for i in self.sel_ids]
        return np.mean(cs, axis=0)

    def _move_delta(self):
        """Verschiebung (ΔX, ΔY, ΔZ im Modellsystem) aus den Eingabefeldern."""
        return np.array([self.mv_x.value(), self.mv_y.value(), self.mv_z.value()])

    def _remove_gizmo(self):
        if self.gizmo is not None:
            self.gizmo.remove()
            self.gizmo = None

    def _update_gizmo(self):
        """Pfeile an der Auswahl zeigen, solange „Bohrung verschieben“ aktiv und eine Bohrung gewählt ist."""
        want = (self._tool()[0] == "move_hole" and self.sel_part is not None and bool(self.sel_ids)
                and self._pending is None)
        if not want:
            self._remove_gizmo()
            return
        c0 = self._sel_centroid()
        self._gizmo_c0 = c0
        o = c0 + self.R @ self._move_delta()
        if self.gizmo is None:
            self.gizmo = MoveGizmo(self.plotter, self.face_mesh.bounds, o, self.R, self._on_gizmo)
        else:
            self.gizmo.set_plane(self.R[:, 2], o)
            self.gizmo.R = self.R.copy()
            self.gizmo._update_matrices()
        if self._ghost is not None:
            self._ghost.SetPosition(*[float(x) for x in self.R @ self._move_delta()])

    def _on_gizmo(self, normal, origin, final):
        """Rückruf des Pfeil-Werkzeugs beim Ziehen: Felder ΔX/ΔY/ΔZ nachführen, Geist verschieben."""
        d = self.R.T @ (np.asarray(origin, dtype=float) - self._gizmo_c0)           # Rahmen → Modellsystem
        for bx, v in zip((self.mv_x, self.mv_y, self.mv_z), d):
            bx.blockSignals(True)
            bx.setValue(float(v))
            bx.blockSignals(False)
        if self._ghost is not None:
            # Geist an der Stelle der Eingabefelder (auf 3 Stellen gerundet): genau dort entsteht die Bohrung
            self._ghost.SetPosition(*[float(x) for x in self.R @ self._move_delta()])
        if final:
            self._clear_preview(render=False)
        self.plotter.render()

    def _params_changed(self, *_):
        """Ein Wert wurde geändert: Vorschau verwerfen, Pfeile/Geist/Drehachse mitführen."""
        if self._pending is not None:
            return
        self._clear_preview(render=False)
        tool = self._tool()[0]
        if tool == "move_hole" and self.gizmo is not None:
            o = self._gizmo_c0 + self.R @ self._move_delta()
            self.gizmo.set_plane(self.R[:, 2], o)
            self.gizmo.R = self.R.copy()
            self.gizmo._update_matrices()
            if self._ghost is not None:
                self._ghost.SetPosition(*[float(x) for x in self.R @ self._move_delta()])
            self.plotter.render()
        elif tool in ("tilt_face", "split_face") and self.sel_part is not None and self.sel_ids:
            self._show_selection()
        elif tool == "subtract":
            self._sub_label()

    # Fläche drehen
    def _fill_tilt_axes(self):
        """Mögliche Drehachsen (gerade Randkanten der gewählten Flächen) in die Auswahlliste eintragen."""
        self._tilt_axes = []
        self.tilt_axis.blockSignals(True)
        self.tilt_axis.clear()
        if self.sel_part is not None and self.sel_ids:
            try:
                axes = straight_boundary_edges(self.state["parts"][self.sel_part]["shape"].wrapped, self.sel_ids)
            except Exception:
                axes = []
            for k, p0, d, ln in axes:
                mid = self.R.T @ (p0 + 0.5 * ln * d)
                self._tilt_axes.append((p0, d, ln))
                self.tilt_axis.addItem(f"Kante {k}: Länge {ln:.1f} mm, Mitte ({mid[0]:.1f}, {mid[1]:.1f}, {mid[2]:.1f})")
        self.tilt_axis.addItem("frei (Punkt und Richtung von Hand)")
        self.tilt_axis.blockSignals(False)
        self.tilt_axis.setCurrentIndex(0)
        self._tilt_axis_chosen(0)

    def _tilt_axis_chosen(self, i):
        """Achse aus der Liste: Punkt und Richtung (Modellsystem) in die Felder schreiben."""
        if not (0 <= i < len(self._tilt_axes)):
            return
        p0, d, _ = self._tilt_axes[i]
        for bx, v in zip(self.tilt_pt, self.R.T @ p0):
            bx.blockSignals(True); bx.setValue(float(v)); bx.blockSignals(False)
        for bx, v in zip(self.tilt_dir, self.R.T @ d):
            bx.blockSignals(True); bx.setValue(float(v)); bx.blockSignals(False)

    def _tilt_axis_frame(self):
        """(Punkt, Richtung) der Drehachse im Rahmen aus den Feldern."""
        return (self.R @ np.array([b.value() for b in self.tilt_pt]),
                self.R @ np.array([b.value() for b in self.tilt_dir]))

    def _show_tilt_axis(self):
        """Drehachse als gelbe Linie mit Pfeilspitze (Richtung) zeichnen."""
        p, d = self._tilt_axis_frame()
        ln = float(np.linalg.norm(d))
        if ln < 1e-9:
            return
        d = d / ln
        i = self.tilt_axis.currentIndex()
        L = self._tilt_axes[i][2] if 0 <= i < len(self._tilt_axes) else 0.25 * self.diag
        self._dyn.append(self.plotter.add_mesh(pv.Line(p, p + d * L), color=COL_AXIS, line_width=6, pickable=False,
                                               reset_camera=False))
        tip = pv.Cone(center=p + d * L, direction=d, height=0.05 * self.diag, radius=0.015 * self.diag, resolution=16)
        self._dyn.append(self.plotter.add_mesh(tip, color=COL_AXIS, pickable=False, reset_camera=False))

    # Radienverlauf
    def _show_fillet_ends(self):
        """Anfang (R1, grün) und Ende (R2, rot) der gewählten Kantenketten markieren."""
        try:
            ends = fillet_ends(self.state["parts"][self.sel_part]["shape"].wrapped, self.sel_ids)
        except Exception:
            return
        self._fil_ends = ends
        swap = self.fil_swap.isChecked()
        for p0, p1, closed in ends:
            if closed:
                continue
            for p, col, lab in ((p0, "#43a047", "R2" if swap else "R1"), (p1, "#e53935", "R1" if swap else "R2")):
                self._dyn.append(self.plotter.add_mesh(pv.Sphere(radius=0.012 * self.diag, center=p), color=col,
                                                       pickable=False, reset_camera=False))
                try:
                    self._dyn.append(self.plotter.add_point_labels([p], [lab], font_size=16, text_color=col,
                                                                   shape=None, show_points=False, always_visible=True,
                                                                   pickable=False, reset_camera=False))
                except Exception:
                    pass

    # Vorschau
    def _clear_preview(self, render=True):
        """Anzeige der Vorschau entfernen, Modell wieder deckend zeigen."""
        had = self._preview is not None or bool(self._prev_actors)
        self._preview = None
        for a in self._prev_actors:
            self.plotter.remove_actor(a, render=False)
        self._prev_actors = []
        if had:
            for a in self._dyn:                 # die Teilungs-Vorschau blendet Auswahl und Skizze aus
                a.SetVisibility(True)
        if had and self._base_actor is not None:
            self._base_actor.GetProperty().SetOpacity(1.0)
            if render:
                self.plotter.render()

    def _show_preview(self):
        """Ergebnisform transparent über dem abgeblendeten Modell; die geänderten Flächen türkis."""
        pv_ = self._preview
        st, part = pv_["state"], pv_["part"]
        self._base_actor.GetProperty().SetOpacity(0.25)
        lo, hi = st["offsets"][part], st["offsets"][part + 1]
        m = self._lift(_faces_mesh(st["faces"][lo:hi]), 1)
        if m is not None:
            self._prev_actors.append(self.plotter.add_mesh(m, color=COL_PREVIEW, opacity=0.55, pickable=False,
                                                           reset_camera=False))
        if pv_["op"] == "split_face":
            self._show_split_result(st)
        else:
            ch = self._lift(_faces_mesh([st["faces"][j] for j in st["changed"]]), 2)
            if ch is not None:
                self._prev_actors.append(self.plotter.add_mesh(ch, color=COL_CHANGED, opacity=0.85, pickable=False,
                                                               reset_camera=False))
        self.plotter.render()

    def _show_split_result(self, st):
        """
        Vorschau der Teilung: jede entstandene Teilfläche in eigener Farbe (kleinste zuerst türkis) mit dunkler
        Randlinie, damit die Trennkante zu sehen ist; die gelbe Skizze und die Auswahl (liegen davor) sind währenddessen
        ausgeblendet.
        """
        for a in self._dyn:
            a.SetVisibility(False)
        cols = [COL_CHANGED, "#ffd54f", "#81c784", "#f06292", "#ba68c8"]
        edge_col = "#ffffff" if not self.bg_white else "#000000"
        old = self.state
        sel = [old["faces"][old["offsets"][self.sel_part] + i] for i in self.sel_ids]

        def piece(j):               # Teilfläche der geteilten Fläche: in der Ebene einer gewählten Fläche
            f = st["faces"][j]
            return f.ftype == "PLANE" and f.normal is not None and any(
                s.ftype == "PLANE" and s.normal is not None and float(np.dot(f.normal, s.normal)) > 1 - 1e-6
                and abs(float(np.dot(np.asarray(f.centroid) - s.centroid, s.normal))) <= 1e-4 * self.diag for s in sel)
        # (st["changed"] enthält auch die Nachbarflächen, deren Rand die Trennkante berührt)
        for k, j in enumerate(sorted((j for j in st["changed"] if piece(j)), key=lambda j: st["faces"][j].area)):
            m = self._lift(_faces_mesh([st["faces"][j]]), 2)
            if m is not None:
                self._prev_actors.append(self.plotter.add_mesh(m, color=cols[k % len(cols)], opacity=0.9, pickable=False,
                                                               reset_camera=False))
            nrm = st["faces"][j].normal
            up = LIFT_REL * self.diag * 3 * (np.asarray(nrm) if nrm is not None else 0.0)      # vor die Fläche (Stufe 3)
            for poly in sketch_snap_points(st["faces"][j].face.wrapped)[1]:
                self._prev_actors.append(self.plotter.add_mesh(pv.lines_from_points(poly + up), color=edge_col,
                                                               line_width=3, pickable=False, reset_camera=False))

    def _update_sel_label(self):
        if self._tool()[0] == "subtract":
            self._sub_label()
            return
        if self.sel_part is None or not self.sel_ids:
            self.sel_label.setText("Keine Auswahl – im 3D-Fenster " +
                                   ("Kanten" if self._tool()[2] == "edges" else "Flächen") + " per Rechtsklick wählen.")
            can = self._tool()[0] == "offset" and self.off_all.isChecked() and self._pending is None
            self.btn_run.setEnabled(can)
            self.btn_preview.setEnabled(can)
            return
        name = self.state["parts"][self.sel_part]["name"]
        what = "Kante" if self._tool()[2] == "edges" else "Fläche"
        n = len(self.sel_ids)
        self.sel_label.setText(f"{n} {what}{'n' if n != 1 else ''} gewählt ({name})")
        self.btn_run.setEnabled(self._pending is None)
        self.btn_preview.setEnabled(self._pending is None and self._tool()[0] != "assign_bc")

    # ------------------------------------------------------------------------------------------
    # Auswahl
    # ------------------------------------------------------------------------------------------
    def _on_tool_changed(self, idx):
        self.pages.setCurrentIndex(idx)
        self._clear_selection()

    def _clear_selection(self):
        self.sel_part, self.sel_ids = None, []
        self._last_click = None
        self.dia_cur.setText("–")
        self._show_selection()

    def on_right_click(self, x, y, ctrl=False, alt=None):
        """Rechtsklick im 3D-Fenster: Fläche bzw. Kante wählen (Strg = hinzufügen/abwählen, Alt = nur diese)."""
        if self._pending is not None:
            return False                                # Operation läuft
        if alt is None:
            iren = getattr(self.plotter, "iren", None)
            alt = bool(iren.interactor.GetAltKey()) if iren is not None else False
        self._single = bool(alt)
        if self._tool()[2] == "edges":
            return self.pick_edge_at(x, y, add=ctrl)
        return self.pick_face_at(x, y, add=ctrl)

    # Hover-Hervorhebung (wie bei der Definition der Lagerungen im Setup)
    def schedule_hover(self, pos):
        if self.gizmo is not None and self.gizmo.dragging:
            return
        self._hover_pos = pos
        self._hover_timer.start(40)

    def _do_hover(self):
        if self._hover_pos is None or self._pending is not None or getattr(self.plotter, "iren", None) is None:
            return
        x, y = self._hover_pos
        st = self.state
        if self._tool()[2] == "edges":
            hit = self._edge_at(x, y)
            key = ("e",) + hit[2:] if hit else None
        else:
            seq = self._ray_faces(x, y)
            key = ("f", seq[0]) if seq else None
        if key == self._hover_key:
            return
        self._hover_key = key
        if self._hover_actor is not None:
            self.plotter.remove_actor(self._hover_actor, render=False)
            self._hover_actor = None
        if key is not None and key[0] == "f":
            m = self._lift(_faces_mesh([st["faces"][key[1]]]), 4)
            if m is not None:
                self._hover_actor = self.plotter.add_mesh(m, color=COL_HOVER, opacity=0.4, show_edges=True,
                                                          line_width=4, edge_color=COL_HOVER, pickable=False,
                                                          reset_camera=False)
        elif key is not None:
            poly = st["edges"][key[1]][key[2]]
            self._hover_actor = self.plotter.add_mesh(pv.lines_from_points(poly), color=COL_HOVER, line_width=6,
                                                      opacity=0.7, pickable=False, reset_camera=False)
        self.plotter.render()

    def _toggle(self, part, ids):
        """Lokale Indizes ids des Bauteils part an/abwählen (Auswahl nur innerhalb eines Bauteils)."""
        if self.sel_part is not None and part != self.sel_part:
            self.sel_ids = []
        self.sel_part = part
        if all(i in self.sel_ids for i in ids):
            self.sel_ids = [i for i in self.sel_ids if i not in ids]
        else:
            self.sel_ids += [i for i in ids if i not in self.sel_ids]
        if not self.sel_ids:
            self.sel_part = None

    def _expand(self, part, local):
        """
        Mitzuwählende Flächen zur angeklickten Fläche:
          Alt gedrückt      -> nur diese Teilfläche
          Bohrung verschieben -> ganze Bohrung (Zylinder, Fasen, Senkungen, Radien, Stufen, Boden)
          Durchmesser ändern  -> koaxiale Zylinder gleichen Radius
          sonst             -> alle zusammenhängenden Teilflächen derselben Trägerfläche
        """
        if getattr(self, "_single", False) or self._tool()[0] == "assign_bc":
            return [local]
        shape = self.state["parts"][part]["shape"].wrapped
        op = self._tool()[0]
        try:
            if op == "move_hole":
                return hole_feature_faces(shape, local)
            if op == "hole_diameter":
                return coaxial_faces(shape, local)
            return same_surface_faces(shape, local)
        except Exception:
            return [local]

    def _select(self, part, ids, add):
        if add:
            self._toggle(part, ids)
        else:
            self.sel_part, self.sel_ids = part, list(ids)

    def _ray_faces(self, x, y):
        """
        Flächen entlang des Sichtstrahls (vorderste zuerst). Bei „Bohrung verschieben“ und „Durchmesser ändern“ nur
        Rotationsflächen (Zylinder, Kegel, Torus): die Ebenen des Bauteils (Deck-, Bodenfläche) liegen auf dem Strahl
        durch die Bohrung und dürften sonst weder getroffen noch beim erneuten Klick „dahinter“ gewählt werden –
        eine Ebene ist keine Bohrung (Fehler „keine Bohrung“ bzw. Zerfall beim Entfernen einer Außenfläche).
        Alt = beliebige Flächen.
        """
        seq = faces_along_ray(self.plotter.renderer, x, y, *self._tri)
        if seq and self._tool()[0] in HOLE_TOOLS and not getattr(self, "_single", False):
            faces = self.state["faces"]
            seq = [s for s in seq if _axis_of(faces[s].face.wrapped) is not None]
        return seq

    def pick_face_at(self, x, y, add=False):
        """
        Vorderste Fläche wählen (add: an/abwählen). Erneuter Klick an derselben Stelle: vorige Wahl zurücknehmen und
        die dahinterliegende Fläche wählen (Bohrungen, Innenflächen).
        """
        seq = self._ray_faces(x, y)
        if not seq:
            if self._tool()[0] in HOLE_TOOLS and not getattr(self, "_single", False) \
                    and faces_along_ray(self.plotter.renderer, x, y, *self._tri):
                self.busy_label.setText("Keine Bohrungswand getroffen – bitte die gekrümmte Wand der Bohrung anklicken "
                                        "(Alt + Rechtsklick wählt beliebige Flächen, z.B. für Taschen).")
            return False
        st = self.state
        lc = self._last_click
        if lc is not None and abs(lc[0] - x) + abs(lc[1] - y) <= 4 and lc[2] == seq:
            k_prev = lc[3]
            if add:
                fi = st["faces"][seq[k_prev]]
                self._toggle(fi.part_idx, self._expand(fi.part_idx, seq[k_prev] - st["offsets"][fi.part_idx]))
            k = (k_prev + 1) % len(seq)
        else:
            k = 0
        fi = st["faces"][seq[k]]
        local = seq[k] - st["offsets"][fi.part_idx]
        self._select(fi.part_idx, self._expand(fi.part_idx, local), add)
        self._last_click = (x, y, seq, k)
        if self._tool()[0] == "hole_diameter" and self.sel_ids:
            c = cylinder_info(st["faces"][st["offsets"][self.sel_part] + self.sel_ids[0]].face.wrapped)
            if c is not None:
                self.dia_cur.setText(f"Ø {2 * c[0]:.3f} mm ({'Bohrung' if c[3] else 'Zapfen'})")
                self.dia_val.setValue(2 * c[0])
        if self._tool()[0] == "split_face" and self.sel_ids:
            self._fill_split_point()
        if self._tool()[0] == "tilt_face":
            self._fill_tilt_axes()
        self._show_selection()
        return True

    def _fill_split_point(self):
        """Punkt/Mittelpunkt des Teilungswerkzeugs mit dem Schwerpunkt der gewählten Flächen vorbelegen (Modellsystem)."""
        st = self.state
        cs = [np.asarray(st["faces"][st["offsets"][self.sel_part] + i].centroid, dtype=float) for i in self.sel_ids]
        c = self.R.T @ np.mean(cs, axis=0)                  # Rahmen → Modellsystem
        for bx, v in zip(self.sp_pt, c):
            bx.blockSignals(True)
            bx.setValue(float(v))
            bx.blockSignals(False)
        self._sketch_setup()
        self._sketch_defaults()

    # ------------------------------------------------------------------------------------------
    # Skizze auf der Fläche (Fläche teilen: Linie, Rechteck, Kreis)
    # ------------------------------------------------------------------------------------------
    SNAP_PX, EDGE_PX = 12.0, 8.0               # Fangradius in Bildpunkten: Ecken/Mitten bzw. Kanten

    def _sketch_mode(self):
        """Skizzenart ('rect', 'circle', 'line') oder None bei 'Ebene' bzw. anderem Werkzeug."""
        if self._tool()[0] != "split_face":
            return None
        m = SPLIT_MODES[self.split_mode.currentIndex()][0]
        return None if m == "plane" else m

    def _sketch_setup(self):
        """
        Skizzendaten der gewählten Fläche(n): Ebene, Bezugskanten (gerade Randkanten, längste zuerst), Einrastpunkte und
        Randlinien. Ohne ebene, koplanare Auswahl gibt es keine Skizze (self._sk = None, Hinweis im Fenster).
        """
        self._sk, self._sk_clicks, self._sk_exact = None, [], {}
        self.sk_edge.blockSignals(True)
        self.sk_edge.clear()
        self.sk_edge.blockSignals(False)
        self.sk_info.setText("")
        if self.sel_part is None or not self.sel_ids:
            return
        st = self.state
        fis = [st["faces"][st["offsets"][self.sel_part] + i] for i in self.sel_ids]
        n0 = None if fis[0].normal is None else np.asarray(fis[0].normal, dtype=float)
        ok = n0 is not None and all(fi.ftype == "PLANE" and fi.normal is not None for fi in fis)
        if ok:
            n0 = n0 / np.linalg.norm(n0)
            ok = all(float(np.dot(fi.normal, n0)) > 1 - 1e-6
                     and abs(float(np.dot(np.asarray(fi.centroid, dtype=float) - fis[0].centroid, n0))) <= 1e-4 * self.diag
                     for fi in fis[1:])
        if not ok:
            self.sk_info.setText("Skizze nur auf ebenen Flächen in einer gemeinsamen Ebene (hier nicht gegeben).")
            return
        try:
            axes = straight_boundary_edges(st["parts"][self.sel_part]["shape"].wrapped, self.sel_ids)
        except Exception:
            axes = []
        axes = sorted(axes, key=lambda e: -e[3])
        pts, polys = [], []
        for fi in fis:
            p, q = sketch_snap_points(fi.face.wrapped)
            pts += p
            polys += q
        c = np.sum([np.asarray(fi.centroid, dtype=float) * fi.area for fi in fis], axis=0) / sum(fi.area for fi in fis)
        pts.append((c, "Schwerpunkt"))
        A = np.vstack([q[:-1] for q in polys]) if polys else np.zeros((0, 3))
        B = np.vstack([q[1:] for q in polys]) if polys else np.zeros((0, 3))
        self._sk = {"n": n0, "centroid": c, "faces": fis, "edges": axes, "pts": pts, "A": A, "B": B,
                    "area": float(sum(fi.area for fi in fis))}
        self.sk_edge.blockSignals(True)
        for k, p0, d, ln in axes:
            m0 = self.R.T @ p0
            self.sk_edge.addItem(f"Kante {k}: Länge {ln:.1f} mm, ab ({m0[0]:.1f}, {m0[1]:.1f}, {m0[2]:.1f})")
        self.sk_edge.addItem("Achsen des Modellsystems (Ursprung im Flächenschwerpunkt)")
        self.sk_edge.blockSignals(False)
        self.sk_edge.setCurrentIndex(0)

    def _sketch_frame(self):
        """Lokales Koordinatensystem der Skizze (siehe geometry_edit.sketch_frame) nach Bezugskante und Kantenende."""
        sk = self._sk
        i = self.sk_edge.currentIndex()
        if 0 <= i < len(sk["edges"]):
            _, p0, d, ln = sk["edges"][i]
            o, u = (p0 + ln * d, -d) if self.sk_flip.isChecked() else (p0, d)
        else:
            o, u = sk["centroid"], self.R[:, 0]
            if np.linalg.norm(u - float(np.dot(u, sk["n"])) * sk["n"]) < 1e-6:
                u = self.R[:, 1]
        return sketch_frame(o, u, sk["n"], sk["centroid"])

    def _skv(self, key, spin):
        """Feldwert; wo ein Klick ihn gesetzt hat, der exakte Wert (das Feld rundet auf 3 Stellen)."""
        ex = self._sk_exact.get(key)
        if ex is not None and abs(ex - spin.value()) <= 0.5 * 10 ** -spin.decimals() + 1e-12:
            return ex
        return spin.value()

    def _sk_set(self, key, spin, val):
        spin.blockSignals(True)
        spin.setValue(float(val))
        spin.blockSignals(False)
        self._sk_exact[key] = float(val)

    def _sketch_values(self):
        return {"a": self._skv("a", self.sk_a), "b": self._skv("b", self.sk_b), "w": self._skv("w", self.sp_w),
                "h": self._skv("h", self.sp_h), "r": self._skv("r", self.sp_r), "ang": self._skv("ang", self.sp_ang)}

    def _sketch_defaults(self):
        """Skizze beim Wählen einer Fläche bzw. Wechsel der Art: in der Flächenmitte (Schwerpunkt), Winkel 0°."""
        mode = self._sketch_mode()
        self._sk_clicks, self._sk_exact = [], {}
        if mode is None or self._sk is None:
            return
        ca, cb = sketch_coords(self._sketch_frame(), self._sk["centroid"])
        w, h = self.sp_w.value(), self.sp_h.value()
        a, b = (ca - 0.5 * w, cb - 0.5 * h) if mode == "rect" else (ca, cb)
        for sp, v in ((self.sk_a, a), (self.sk_b, b)):
            sp.blockSignals(True)
            sp.setValue(float(v))
            sp.blockSignals(False)
        self.sp_ang.blockSignals(True)
        self.sp_ang.setValue(0.0)
        self.sp_ang.blockSignals(False)

    def _sketch_params(self, mode):
        """Parameter der Teilung aus der Skizze (Rahmen, siehe geometry_edit.sketch_split_params)."""
        v = self._sketch_values()
        return sketch_split_params(self._sketch_frame(), mode, v["a"], v["b"], v["w"], v["h"], v["r"], v["ang"])

    def _screen_pts(self, P3):
        """Bildschirmkoordinaten (Bildpunkte) der Weltpunkte (n, 3)."""
        ren = self.plotter.renderer
        M = ren.GetActiveCamera().GetCompositeProjectionTransformMatrix(ren.GetTiledAspectRatio(), -1, 1)
        M = np.array([[M.GetElement(i, j) for j in range(4)] for i in range(4)])
        w, h = ren.GetSize()
        ox, oy = ren.GetOrigin()
        P = np.hstack([np.asarray(P3, dtype=float), np.ones((len(P3), 1))]) @ M.T
        ndc = P[:, :3] / P[:, 3:4]
        return np.column_stack([(ndc[:, 0] + 1) * 0.5 * w + ox, (ndc[:, 1] + 1) * 0.5 * h + oy])

    def _sketch_pick(self, fr, x, y):
        """
        Punkt der Skizzenebene unter dem Bildpunkt (x, y) und seine Art: rastet auf Ecken, Kantenmitten, Kreismittelpunkte
        und den Schwerpunkt (SNAP_PX), sonst auf die nächste Randkante (EDGE_PX) ein, sonst frei (auf 0,01 mm gerundet).
        """
        sk = self._sk
        c = np.array([x, y], dtype=float)
        P = np.array([p for p, _ in sk["pts"]])
        d = np.linalg.norm(self._screen_pts(P) - c, axis=1)
        j = int(np.argmin(d))
        if d[j] <= self.SNAP_PX:
            return P[j], sk["pts"][j][1]
        if len(sk["A"]):
            a, b = self._screen_pts(sk["A"]), self._screen_pts(sk["B"])
            ab = b - a
            t = np.clip(((c - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
            dist = np.linalg.norm(a + t[:, None] * ab - c, axis=1)
            k = int(np.argmin(dist))
            if dist[k] <= self.EDGE_PX:
                return sk["A"][k] + t[k] * (sk["B"][k] - sk["A"][k]), "Kante"
        ren = self.plotter.renderer
        ends = []
        for z in (0.0, 1.0):                                    # Sichtstrahl, wie faces_along_ray
            ren.SetDisplayPoint(float(x), float(y), z)
            ren.DisplayToWorld()
            wp = ren.GetWorldPoint()
            ends.append(np.array(wp[:3]) / (wp[3] if wp[3] else 1.0))
        o, dv = ends[0], ends[1] - ends[0]
        den = float(np.dot(dv, fr["n"]))
        if abs(den) < 1e-12:
            return None
        free = o + float(np.dot(fr["o"] - o, fr["n"])) / den * dv
        a_, b_ = sketch_coords(fr, free)
        return sketch_point(fr, round(a_, 2), round(b_, 2)), "frei"

    def _links_klick(self, x, y):
        """UI1 (T06): Linksklick ohne Ziehen wählt Flächen/Kanten wie der Rechtsklick (Drehen mit gedrückter Taste bleibt);
        zuerst der Skizzenpunkt bei „Fläche teilen“, sonst die Auswahl."""
        if self.sketch_click(x, y):
            return True
        ctrl = bool(self.plotter.iren.interactor.GetControlKey())
        self.on_right_click(x, y, ctrl)
        return True

    def sketch_click(self, x, y):
        """
        Linksklick (ohne Ziehen) im 3D-Fenster bei 'Fläche teilen' mit Skizze: Skizzenpunkt setzen. Rechteck: zwei
        Gegenecken; Kreis: Mittelpunkt, dann ein Punkt auf dem Kreis; Linie: zwei Punkte. Der dritte Klick beginnt neu.
        """
        mode = self._sketch_mode()
        if mode is None or self._sk is None or self._pending is not None:
            return False
        fr = self._sketch_frame()
        hit = self._sketch_pick(fr, x, y)
        if hit is None:
            return False
        a, b = sketch_coords(fr, hit[0])
        if len(self._sk_clicks) != 1:
            self._sk_clicks = []
        self._sk_clicks.append((a, b))
        note = ""
        if len(self._sk_clicks) == 1:
            self._sk_set("a", self.sk_a, a)
            self._sk_set("b", self.sk_b, b)
            note = {"rect": "Gegenecke klicken", "circle": "Punkt auf dem Kreis klicken (oder Radius eingeben)",
                    "line": "zweiten Punkt der Linie klicken (oder Winkel eingeben)"}[mode]
        else:
            (a1, b1), (a2, b2) = self._sk_clicks
            if mode == "rect":
                if abs(a2 - a1) < 1e-3 or abs(b2 - b1) < 1e-3:
                    note = "die beiden Ecken liegen auf einer Linie – kein Rechteck"
                else:
                    self._sk_set("a", self.sk_a, min(a1, a2))
                    self._sk_set("b", self.sk_b, min(b1, b2))
                    self._sk_set("w", self.sp_w, abs(a2 - a1))
                    self._sk_set("h", self.sp_h, abs(b2 - b1))
            elif mode == "circle":
                r = float(np.hypot(a2 - a1, b2 - b1))
                if r < 1e-3:
                    note = "der Punkt liegt auf dem Mittelpunkt – kein Kreis"
                else:
                    self._sk_set("r", self.sp_r, r)
            else:
                if float(np.hypot(a2 - a1, b2 - b1)) < 1e-3:
                    note = "beide Punkte fallen zusammen – keine Linie"
                else:
                    self._sk_set("ang", self.sp_ang, float(np.degrees(np.arctan2(b2 - b1, a2 - a1))))
        self._show_selection()
        self.busy_label.setText(f"Skizzenpunkt {len(self._sk_clicks)}: {hit[1]} (a = {a:.3f}, b = {b:.3f} mm)"
                                + (f" – {note}" if note else ""))
        return True

    def _poly_mesh(self, pts, color, width, normal=None, lift=0.0, closed=False):
        """Linienzug als Anzeigeobjekt (um lift entlang der Normalen vor die Fläche gesetzt)."""
        pts = np.asarray(pts, dtype=float)
        if closed:
            pts = np.vstack([pts, pts[:1]])
        if normal is not None:
            pts = pts + lift * np.asarray(normal)
        self._dyn.append(self.plotter.add_mesh(pv.lines_from_points(pts), color=color, line_width=width, pickable=False,
                                               reset_camera=False))

    def _show_split_overlay(self):
        """
        Live-Vorschau der Teilung (nur Anzeige, keine Operation): Skizze (gelb), Bezugsachsen (rot a, grün b), gesetzte
        Punkte, bei Rechteck/Kreis die entstehende Teilfläche (türkis), bei Ebene/Linie die Schnittlinie; die
        Kurzangabe steht im Feld unter den Maßen. Fehler zeigen sich als Text, nie als Absturz.
        """
        from build123d import Face
        from src.geometry.geometry_edit import _shape_tool_face, ordered_faces, BRepAlgoAPI_Common, _unit
        mode = SPLIT_MODES[self.split_mode.currentIndex()][0]
        info = ""
        try:
            if mode == "plane":
                sk_faces = [self.state["faces"][self.state["offsets"][self.sel_part] + i] for i in self.sel_ids]
                pt = self.R @ np.array([b.value() for b in self.sp_pt])
                nrm = _unit(self.R @ np.array([b.value() for b in self.sp_dir]), "Die Ebenennormale")
                n_cut = self._split_cut_lines(sk_faces, pt, nrm, None)
                info = ("Schnittlinie der Ebene mit der Fläche: " + (f"{n_cut:.2f} mm lang." if n_cut else "keine – die "
                        "Ebene schneidet die gewählte Fläche nicht."))
            elif self._sk is None:
                return
            else:
                sk, fr = self._sk, self._sketch_frame()
                v = self._sketch_values()
                prm = sketch_split_params(fr, mode, v["a"], v["b"], v["w"], v["h"], v["r"], v["ang"])
                eps = LIFT_REL * self.diag * 6
                L = 0.08 * self.diag
                self._poly_mesh([fr["o"], fr["o"] + L * fr["u"]], "#ff5252", 5, fr["n"], eps)
                self._poly_mesh([fr["o"], fr["o"] + L * fr["v"]], "#69f0ae", 5, fr["n"], eps)
                for a_, b_ in self._sk_clicks:
                    self._dyn.append(self.plotter.add_mesh(pv.Sphere(radius=0.006 * self.diag,
                                                           center=sketch_point(fr, a_, b_) + fr["n"] * eps),
                                                           color="#ff4081", pickable=False, reset_camera=False))
                if mode == "line":
                    d = np.asarray(prm["direction"])
                    nrm = _unit(np.cross(d, sk["n"]), "Die Linienrichtung")
                    n_cut = self._split_cut_lines(sk["faces"], np.asarray(prm["point"]), nrm, sk["n"])
                    info = ("Linie: Schnitt mit der Fläche " + (f"{n_cut:.2f} mm lang." if n_cut else
                            "leer – die Linie schneidet die Fläche nicht."))
                else:
                    if mode == "rect":
                        a, b, w, h = v["a"], v["b"], v["w"], v["h"]
                        outline = [sketch_point(fr, a, b), sketch_point(fr, a + w, b), sketch_point(fr, a + w, b + h),
                                   sketch_point(fr, a, b + h)]
                        what = f"Rechteck {w:g} × {h:g} mm"
                    else:
                        t = np.linspace(0.0, 2 * np.pi, 73)[:-1]
                        outline = [sketch_point(fr, v["a"] + v["r"] * np.cos(q), v["b"] + v["r"] * np.sin(q)) for q in t]
                        what = f"Kreis R {v['r']:g} mm"
                    self._poly_mesh(outline, COL_AXIS, 4, sk["n"], eps, closed=True)
                    part, pieces = 0.0, []
                    for fi in sk["faces"]:
                        f = fi.face.wrapped
                        com = BRepAlgoAPI_Common(f, _shape_tool_face(f, mode, prm))
                        com.Build()
                        if not com.IsDone():
                            continue
                        for cf in ordered_faces(com.Shape()):
                            pieces.append(face_info(Face(cf), 0, 0, self.lin_tol, with_samples=False))
                    for pc in pieces:
                        part += pc.area
                    m = _faces_mesh(pieces)
                    if m is not None:
                        m.points = np.asarray(m.points) + sk["n"] * (eps * 0.5)
                        self._dyn.append(self.plotter.add_mesh(m, color=COL_CHANGED, opacity=0.7, pickable=False,
                                                               reset_camera=False))
                    tot = sk["area"]
                    if part < 1e-9 * max(tot, 1.0):
                        info = f"{what}: liegt außerhalb der Fläche – es entsteht keine Teilfläche."
                    elif part > tot * (1 - 1e-9):
                        info = f"{what} überdeckt die ganze Fläche – nichts zu teilen."
                    else:
                        info = (f"{what}: Teilfläche {part:.2f} mm² von {tot:.2f} mm² ({100 * part / tot:.1f} %), "
                                f"Rest {tot - part:.2f} mm².")
        except GeometryEditError as e:
            info = f"Skizze: {e}"
        except Exception as e:
            info = f"Vorschau der Skizze nicht möglich: {e}"
        self.sk_info.setText(info)

    def _split_cut_lines(self, fis, pt, nrm, normal):
        """Schnitt der Ebene (pt, nrm) mit den Flächen als gelbe Linien zeichnen; Rückgabe: Gesamtlänge."""
        from src.geometry.geometry_edit import _section_edges
        total = 0.0
        for fi in fis:
            for e in _section_edges(fi.face.wrapped, pt, nrm, 10.0 * self.diag):
                poly = edge_polyline(e, 32)
                total += float(np.linalg.norm(np.diff(poly, axis=0), axis=1).sum())
                self._poly_mesh(poly, COL_AXIS, 5, normal if normal is not None else fi.normal, LIFT_REL * self.diag * 6)
        return total

    def _segments(self):
        """Alle Kantensegmente als Arrays (Anfang, Ende, Bauteil, Kante) – einmal je Zustand."""
        if self._edge_segs is None:
            A, B, P, E = [], [], [], []
            for pi, polys in enumerate(self.state["edges"]):
                for ei, poly in enumerate(polys):
                    if poly is None or len(poly) < 2:
                        continue
                    A.append(poly[:-1])
                    B.append(poly[1:])
                    P.append(np.full(len(poly) - 1, pi))
                    E.append(np.full(len(poly) - 1, ei))
            self._edge_segs = (np.vstack(A), np.vstack(B), np.concatenate(P), np.concatenate(E)) if A else None
        return self._edge_segs

    def _edge_at(self, x, y, max_px=8.0):
        """(Abstand, Tiefe, Bauteil, Kante) der Kante mit dem kleinsten Bildschirmabstand (bis max_px) oder None."""
        segs = self._segments()
        if segs is None:
            return None
        ren = self.plotter.renderer
        M = ren.GetActiveCamera().GetCompositeProjectionTransformMatrix(ren.GetTiledAspectRatio(), -1, 1)
        M = np.array([[M.GetElement(i, j) for j in range(4)] for i in range(4)])
        w, h = ren.GetSize()
        ox, oy = ren.GetOrigin()

        def screen(P3):
            P = np.hstack([P3, np.ones((len(P3), 1))]) @ M.T
            ndc = P[:, :3] / P[:, 3:4]
            return np.column_stack([(ndc[:, 0] + 1) * 0.5 * w + ox, (ndc[:, 1] + 1) * 0.5 * h + oy]), ndc[:, 2]
        a, za = screen(segs[0])
        b, zb = screen(segs[1])
        ab = b - a
        c = np.array([x, y], dtype=float)
        t = np.clip(((c - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
        dist = np.linalg.norm(a + t[:, None] * ab - c, axis=1)
        depth = za + t * (zb - za)
        ok = np.flatnonzero(dist <= max_px)
        if len(ok) == 0:
            return None
        k = ok[np.lexsort((depth[ok], np.round(dist[ok], 1)))[0]]   # nächste, bei Gleichstand die vordere
        return float(dist[k]), float(depth[k]), int(segs[2][k]), int(segs[3][k])

    def pick_edge_at(self, x, y, max_px=8.0, add=False):
        """
        Kante mit dem kleinsten Bildschirmabstand zum Klick wählen (add: an/abwählen); die Tangentenkette wird
        mitgewählt (ohne Alt). Liegt keine Kante nahe, aber eine Fläche unter dem Klick: ihre Randkanten.
        """
        hit = self._edge_at(x, y, max_px)
        single = getattr(self, "_single", False)
        if hit is not None:
            part, eid = hit[2], hit[3]
            ids = [eid] if single else self._chain(part, eid)
        else:
            seq = faces_along_ray(self.plotter.renderer, x, y, *self._tri)
            if not seq:
                return False
            fi = self.state["faces"][seq[0]]
            part = fi.part_idx
            try:
                ids = face_boundary_edges(self.state["parts"][part]["shape"].wrapped,
                                          seq[0] - self.state["offsets"][part])
            except Exception:
                ids = []
            if not ids:
                return False
        self._select(part, ids, add)
        self._show_selection()
        return True

    def _chain(self, part, eid):
        try:
            return edge_chain(self.state["parts"][part]["shape"].wrapped, eid)
        except Exception:
            return [eid]

    # ------------------------------------------------------------------------------------------
    # Operationen
    # ------------------------------------------------------------------------------------------
    def _params(self):
        op = self._tool()[0]
        if op == "thicken":
            return op, {"faces": self.sel_ids, "value": self.thick_val.value()}, f"{self.thick_val.value():+.3f} mm"
        if op == "move_hole":
            v = [self.mv_x.value(), self.mv_y.value(), self.mv_z.value()]
            vf = [float(x) for x in self.R @ np.asarray(v, dtype=float)]            # Modellsystem → Rahmen
            return op, {"faces": self.sel_ids, "vector": vf}, f"um ({v[0]:g}, {v[1]:g}, {v[2]:g}) mm"
        if op == "hole_diameter":
            return op, {"faces": self.sel_ids, "value": self.dia_val.value()}, f"auf Ø {self.dia_val.value():g} mm"
        if op == "remove_faces":
            return op, {"faces": self.sel_ids}, ""
        if op == "add_fillet":
            prm = {"edges": self.sel_ids, "value": self.fil_val.value()}
            if self.fil_var.isChecked():
                prm["value2"] = self.fil_val2.value()
                prm["swap"] = self.fil_swap.isChecked()
                a, b = (self.fil_val2.value(), self.fil_val.value()) if prm["swap"] else (self.fil_val.value(),
                                                                                         self.fil_val2.value())
                return op, prm, f"R {a:g} → {b:g} mm"
            return op, prm, f"R {self.fil_val.value():g} mm"
        if op == "add_chamfer":
            mode = self.cha_mode.currentIndex()
            prm = {"edges": self.sel_ids, "value": self.cha_d1.value(), "flip": self.cha_flip.isChecked()}
            if mode == 1:
                prm["value2"] = self.cha_d2.value()
                desc = f"{self.cha_d1.value():g} × {self.cha_d2.value():g} mm"
            elif mode == 2:
                prm["angle"] = self.cha_ang.value()
                desc = f"{self.cha_d1.value():g} mm × {self.cha_ang.value():g}°"
            else:
                desc = f"{self.cha_d1.value():g} mm"
            return op, prm, desc
        if op == "split_face":
            mode = SPLIT_MODES[self.split_mode.currentIndex()][0]
            pt = self.R @ np.array([b.value() for b in self.sp_pt])               # Modellsystem → Rahmen
            d = self.R @ np.array([b.value() for b in self.sp_dir])
            prm = {"faces": self.sel_ids, "mode": mode, "point": [float(x) for x in pt],
                   "normal": [float(x) for x in d], "direction": [float(x) for x in d],
                   "center": [float(x) for x in pt], "u_hint": [float(x) for x in self.R[:, 0]],
                   "size": [self.sp_w.value(), self.sp_h.value()], "angle": self.sp_ang.value(),
                   "radius": self.sp_r.value()}
            if mode != "plane" and self._sk is not None:                # Skizze: Maße relativ zur Bezugskante, exakt
                prm.update(self._sketch_params(mode))
                v = self._sketch_values()
                desc = {"line": "(Linie)", "rect": f"(Rechteck {v['w']:g} × {v['h']:g} mm)",
                        "circle": f"(Kreis R {v['r']:g} mm)"}[mode]
                return op, prm, desc
            desc = {"plane": "(Ebene)", "line": "(Linie)", "rect": f"(Rechteck {self.sp_w.value():g} × "
                    f"{self.sp_h.value():g} mm)", "circle": f"(Kreis R {self.sp_r.value():g} mm)"}[mode]
            return op, prm, desc
        if op == "tilt_face":
            p, d = self._tilt_axis_frame()
            ang = self.tilt_ang.value()
            return op, {"faces": self.sel_ids, "axis_point": [float(x) for x in p], "axis_dir": [float(x) for x in d],
                        "angle": ang}, f"um {ang:+g}°"
        faces = [] if self.off_all.isChecked() else self.sel_ids
        return op, {"faces": faces, "value": self.off_val.value()}, \
            f"{self.off_val.value():+.3f} mm" + (" (ganzes Bauteil)" if not faces else "")

    def _assign_bc(self):
        """Werkzeug "Randbedingung zuordnen": Auswahl zu einer Randbedingung hinzufügen/entfernen oder sie darauf
        beschränken. Die Geometrie bleibt unverändert (neuer Zustand ohne Geometrieprozess, mit Rückgängig)."""
        if not self.bcs:
            QMessageBox.information(self, "Geometrie anpassen", "Es gibt keine Randbedingungen.")
            return
        if self.sel_part is None or not self.sel_ids:
            QMessageBox.information(self, "Geometrie anpassen", "Bitte zuerst Flächen wählen.")
            return
        b = self.assign_bc.currentIndex()
        act = self.assign_act.currentIndex()
        prev = self.state
        sel = [prev["offsets"][self.sel_part] + i for i in self.sel_ids]
        cur, lost = self._bc_current(b)
        if cur and act != 2 and {prev["faces"][j].part_idx for j in cur} != {self.sel_part}:
            QMessageBox.information(self, "Geometrie anpassen",
                                    "Die Randbedingung liegt in einem anderen Bauteil als die Auswahl.")
            return
        if act == 0:
            new = cur + [j for j in sel if j not in cur]
            what = f"{len(new) - len(cur)} Fläche(n) zugefügt"
        elif act == 1:
            new = [j for j in cur if j not in sel]
            what = f"{len(cur) - len(new)} Fläche(n) entfernt"
        else:
            new = list(sel)
            what = f"auf {len(new)} Fläche(n) beschränkt"
        if not new:
            QMessageBox.information(self, "Geometrie anpassen", "Die Randbedingung würde keine Fläche behalten.")
            return
        st = dict(prev)
        st["bc_over"] = dict(prev.get("bc_over", {}))
        st["bc_over"][b] = (new, lost and act != 2)
        st["changed"] = set()
        st["label"] = f"Randbedingung {b + 1} ({self._bc_name(b)}): {what}"
        self.states.append(st)
        self.op_list.addItem(f"{len(self.states) - 1}. {st['label']}")
        self.busy_label.setText(f"Fertig: {st['label']}")
        self.sel_part, self.sel_ids = None, []
        self._rebuild_scene()

    def _run(self, preview=False):
        """
        Ausführen bzw. (preview=True) nur rechnen und transparent zeigen. Liegt für genau diese Eingaben schon eine
        fertige Vorschau vor, übernimmt „Ausführen“ sie sofort, ohne neu zu rechnen.
        """
        if self._tool()[0] == "assign_bc":
            self._assign_bc()
            return
        if self._tool()[0] == "subtract":
            self._run_subtract(preview)
            return
        op, params, desc = self._params()
        part = self.sel_part
        if part is None:
            if op == "offset" and self.off_all.isChecked() and len(self.state["parts"]) == 1:
                part = 0
            else:
                QMessageBox.information(self, "Geometrie anpassen", "Bitte zuerst Flächen bzw. Kanten wählen.")
                return
        n = len(params.get("faces") or params.get("edges") or [])
        what = "Kante" if op in ("add_fillet", "add_chamfer") else "Fläche"
        label = f"{OP_LABELS[op]} {desc}".strip() + (f" – {n} {what}{'n' if n != 1 else ''}" if n else "")
        key = (len(self.states), op, part, json.dumps(params, sort_keys=True, default=float))
        if not preview and self._preview is not None and self._preview["key"] == key:
            self._commit_preview()
            return
        self._clear_preview(render=False)
        params["volume_old"] = self.state.get("volume")   # spart die Volumenberechnung im Geometrieprozess
        self.worker.submit(self.state["parts"][part]["shape"].wrapped, op, params)
        self._pending = (op, part, label, bool(preview), key)
        self._set_busy(True)
        self._remove_gizmo()
        self.timer.start()

    def _set_busy(self, busy):
        for w in (self.tool_combo, self.pages, self.btn_clear, self.btn_run, self.btn_preview, self.btn_undo,
                  self.btn_ok):
            w.setEnabled(not busy)
        self.btn_cancel_op.setVisible(busy)
        if busy:
            self.busy_label.setText("Berechne …")
        else:
            self._update_sel_label()
            self._update_gizmo()

    def _cancel_op(self):
        self._sub_queue = None
        self.timer.stop()
        self.worker.cancel()
        self._pending = None
        self._set_busy(False)
        self.busy_label.setText("Operation abgebrochen.")

    def _poll(self):
        res = self.worker.poll()
        if res is None:
            if self._pending is not None:
                self.busy_label.setText(f"Berechne {self._pending[2]} … {self.worker.elapsed():.0f} s")
            return
        self.timer.stop()
        op, part, label, preview, key = self._pending
        self._pending = None
        status, solid, info = res
        if op == "subtract" and self._sub_queue is not None:
            self._poll_subtract(status, solid, info, part, label)
            return
        if status != "ok":
            self._set_busy(False)
            self.busy_label.setText(f"<span style='color:#e53935'>Nicht möglich:</span> {info}")
            return
        try:
            if preview:
                self._store_preview(op, part, solid, info, label, key)
            else:
                self._apply_result(part, solid, info, label)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.busy_label.setText(f"<span style='color:#e53935'>Fehler beim Übernehmen:</span> {e}")
        self._set_busy(False)

    # ------------------------------------------------------------------------------------------
    # Bauteil abziehen (BO1)
    # ------------------------------------------------------------------------------------------
    def _sub_namen(self):
        return [p.get("name") or f"Bauteil {i + 1}" for i, p in enumerate(self.state["parts"])]

    def _sub_label(self):
        """Hinweiszeile und Knöpfe des Werkzeugs „Bauteil abziehen“ (braucht keine Flächenauswahl)."""
        n = self._sub_namen()
        if self.sel_part is not None and 0 <= self.sel_part < self.sub_target.count() \
                and self.sel_part != self.sub_tool.currentIndex() and self.sub_target.currentIndex() != self.sel_part:
            self.sub_target.blockSignals(True)          # Rechtsklick auf ein Bauteil = Ziel B
            self.sub_target.setCurrentIndex(self.sel_part)
            self.sub_target.blockSignals(False)
        a, b = self.sub_tool.currentIndex(), self.sub_target.currentIndex()
        if len(n) < 2:
            self.sel_label.setText("Das Modell hat nur ein Bauteil – zum Abziehen braucht es zwei.")
            ok = False
        elif a == b and not self.sub_all.isChecked():
            self.sel_label.setText("A und B sind dasselbe Bauteil – bitte zwei verschiedene wählen.")
            ok = False
        else:
            ziel = "allen anderen Bauteilen" if self.sub_all.isChecked() else n[b]
            self.sel_label.setText(f"{n[a]} wird von {ziel} abgezogen.")
            ok = True
        busy = self._pending is not None
        self.btn_run.setEnabled(ok and not busy)
        self.btn_preview.setEnabled(ok and not busy and not self.sub_all.isChecked())

    def _sub_start(self, a, b, preview):
        """Ein Abziehen (A von B) im Geometrieprozess starten."""
        self._sub_n += 1
        pfad = os.path.join(self.worker._tmp, f"werkzeug_{self._sub_n}.bin")
        write_brep(self.state["parts"][a]["shape"].wrapped, pfad)
        n = self._sub_namen()
        label = f"{OP_LABELS['subtract']} {n[a]} von {n[b]}"
        params = {"tool_brep": pfad, "volume_old": None}
        key = (len(self.states), "subtract", b, a)
        if not preview and self._preview is not None and self._preview["key"] == key and self._sub_queue is None:
            self._commit_preview()
            return
        self._clear_preview(render=False)
        self.worker.submit(self.state["parts"][b]["shape"].wrapped, "subtract", params)
        self._pending = ("subtract", b, label, bool(preview), key)
        self._set_busy(True)
        self.timer.start()

    def _run_subtract(self, preview=False):
        n = self._sub_namen()
        a, b = self.sub_tool.currentIndex(), self.sub_target.currentIndex()
        if len(n) < 2:
            QMessageBox.information(self, "Geometrie anpassen",
                                    "Das Modell hat nur ein Bauteil – zum Abziehen braucht es zwei.")
            return
        if self.sub_all.isChecked():
            ziele = [i for i in range(len(n)) if i != a]
            self._sub_queue = ziele[1:]
            self._sub_info = {"a": a, "skip": [], "done": 0}
            self._sub_start(a, ziele[0], False)
            return
        if a == b:
            QMessageBox.information(self, "Geometrie anpassen",
                                    "A und B sind dasselbe Bauteil – bitte zwei verschiedene wählen.")
            return
        self._sub_queue = None
        self._sub_start(a, b, preview)

    def _poll_subtract(self, status, solid, info, part, label):
        """Schritt beim Abziehen von mehreren Bauteilen; Bauteile ohne Schnitt werden übersprungen."""
        si = self._sub_info
        n = self._sub_namen()
        if status == "ok":
            try:
                self._apply_result(part, solid, info, label)
                si["done"] += 1
            except Exception as e:
                import traceback
                traceback.print_exc()
                self._sub_queue = None
                self._set_busy(False)
                self.busy_label.setText(f"<span style='color:#e53935'>Fehler beim Übernehmen:</span> {e}")
                return
        elif "schneiden sich nicht" in str(info):
            si["skip"].append(n[part])
        else:
            self._sub_queue = None
            self._set_busy(False)
            self.busy_label.setText(f"<span style='color:#e53935'>Nicht möglich bei {n[part]}:</span> {info}")
            return
        if self._sub_queue:
            self._sub_start(si["a"], self._sub_queue.pop(0), False)
            return
        self._sub_queue = None
        self._set_busy(False)
        if si["done"] == 0:
            self.busy_label.setText("<span style='color:#e53935'>Nicht möglich:</span> "
                                    f"{n[si['a']]} schneidet kein anderes Bauteil – es gibt nichts abzuziehen.")
        else:
            rest = f" (nicht geschnitten: {', '.join(si['skip'])})" if si["skip"] else ""
            self.busy_label.setText(f"Fertig: {n[si['a']]} von {si['done']} Bauteil(en) abgezogen{rest}.")

    def apply_result(self, part, solid, info, label):
        """Öffentlich für Tests: Ergebnis einer Operation als neuen Zustand übernehmen."""
        self._apply_result(part, solid, info, label)

    def _build_state(self, part, solid, info, label):
        """Neuer Zustand aus dem Ergebnis des Geometrieprozesses (noch nicht in die Liste aufgenommen)."""
        from build123d import Solid
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            prev = self.state
            if prev.get("volume") is None:
                prev["volume"] = info["volume_old"]
            parts = list(prev["parts"])
            # Anzeige-Netz (STL) erst beim Übernehmen (_accept) – das Fenster zeichnet aus den Flächen-Tessellierungen
            parts[part] = {"name": prev["parts"][part]["name"], "shape": Solid(solid), "mesh": None,
                           "volume": abs(float(info["volume_new"]))}
            st = self._make_state(parts, prev, part, info)
            off_old, off_new = prev["offsets"], st["offsets"]
            local_map = {int(k): v for k, v in info["mapping"].items()}

            def to_new(g):
                pi = next(k for k in range(len(off_old) - 1) if off_old[k] <= g < off_old[k + 1])
                loc = g - off_old[pi]
                if pi == part:
                    return [off_new[pi] + j for j in local_map.get(loc, [])]
                return [off_new[pi] + loc]

            st["orig_map"] = {o: [n for g in cur for n in to_new(g)] for o, cur in prev["orig_map"].items()}
            st["changed"] = {off_new[part] + j for j in info["changed"]}
            st["bc_over"] = {}
            for b, (cur, lost) in prev.get("bc_over", {}).items():
                new = []
                for g in cur:
                    imgs = to_new(g)
                    lost |= not imgs
                    new.extend(j for j in imgs if j not in new)
                st["bc_over"][b] = (new, lost)
            dv = info["volume_new"] - info["volume_old"]
            st["label"] = f"{label}  (ΔV = {dv:+.1f} mm³)"
            st["volume"] = info["volume_new"]
            return st
        finally:
            QApplication.restoreOverrideCursor()

    def _push_state(self, st):
        self.states.append(st)
        self.op_list.addItem(f"{len(self.states) - 1}. {st['label']}")
        self.busy_label.setText(f"Fertig: {st['label']}")
        self.sel_part, self.sel_ids = None, []
        self._rebuild_scene()

    def _apply_result(self, part, solid, info, label):
        self._push_state(self._build_state(part, solid, info, label))

    def _store_preview(self, op, part, solid, info, label, key):
        """Fertig berechnetes Ergebnis als Vorschau zeigen (transparent), ohne es zu übernehmen."""
        st = self._build_state(part, solid, info, label)
        self._preview = {"key": key, "state": st, "part": part, "op": op}
        self._show_preview()
        dv = info["volume_new"] - info["volume_old"]
        self.busy_label.setText(f"Vorschau: {label}  (ΔV = {dv:+.1f} mm³) – „Ausführen“ übernimmt sie, "
                                f"jede Änderung eines Werts oder der Auswahl verwirft sie.")

    def _commit_preview(self):
        """Vorschau als neuen Zustand übernehmen (ohne neue Rechnung)."""
        st = self._preview["state"]
        self._preview = None
        self._push_state(st)

    def _undo(self):
        if len(self.states) <= 1:
            return
        self.states.pop()
        self.op_list.takeItem(self.op_list.count() - 1)
        self.busy_label.setText("Letzte Änderung zurückgenommen.")
        self._clear_selection()
        self._rebuild_scene()

    # ------------------------------------------------------------------------------------------
    def _accept(self):
        if len(self.states) <= 1:
            QMessageBox.information(self, "Geometrie anpassen", "Es wurde nichts geändert.")
            return
        st = self.state
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for k, p in enumerate(st["parts"]):
                if p.get("mesh") is None:        # geänderte Bauteile: Anzeige-Netz wie beim Import
                    st["parts"][k] = part_from_solid(p["name"], p["shape"])
                    st["parts"][k]["volume"] = p.get("volume")
        finally:
            QApplication.restoreOverrideCursor()
        self.result = {
            "parts": st["parts"],
            "faces": st["faces"],
            "operations": [s["label"] for s in self.states[1:]],
            "orig_faces": self.orig_faces,                      # KR1: Flächenhistorie auch für Kontaktflächen
            "orig_map": dict(st["orig_map"]),
            # je Randbedingung: (Flächen im Ausgangsmodell als FaceInfo, aktuelle Indizes, Fläche verloren?)
            "bcs": [([self.orig_faces[o] for o in self.bc_orig[b]],) + tuple(self._bc_current(b))
                    for b in range(len(self.bcs))],
        }
        self.accept()

    def _shutdown(self):
        self._remove_gizmo()
        self.timer.stop()
        self._hover_timer.stop()
        self.worker.shutdown()
        try:
            self.plotter.close()
        except Exception:
            pass

    def closeEvent(self, event):
        self._shutdown()
        super().closeEvent(event)

    def done(self, r):
        self._shutdown()
        super().done(r)
