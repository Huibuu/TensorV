"""
Prüfdialog beim Modell-Austausch: Randbedingungen, die nicht eindeutig übertragen werden konnten.

Links das alte Modell mit der Fläche der Randbedingung, rechts das neue Modell mit dem Vorschlag (orange) und der
alten Fläche als halbtransparentem "Geist". Klick auf eine Fläche rechts wählt sie an/ab (mehrere möglich).
Je Randbedingung: Auswahl übernehmen, löschen oder den ursprünglichen Vorschlag wiederherstellen.
Ergebnis: self.decisions = {bc_index: [Indizes der neuen Flächen]} (leere Liste = Randbedingung löschen).
"""
import numpy as np
import pyvista as pv
import vtk
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QLabel,
                               QPushButton, QMessageBox, QWidget)

COL_FORCE, COL_SUPPORT, COL_SEL = "#e53935", "#43a047", "#ff9800"


def _faces_mesh(infos, with_ids=False):
    """Tessellierte Flächen (FaceInfo) zu einem Netz; optional mit Zellfeld face_id für das Picking."""
    pts, cells, ids, off = [], [], [], 0
    for f in infos:
        if f.tri_faces is None or len(f.tri_faces) == 0:
            continue
        pts.append(f.tri_points)
        cells.append(np.hstack([np.full((len(f.tri_faces), 1), 3), f.tri_faces + off]))
        ids.append(np.full(len(f.tri_faces), f.index, dtype=np.int64))
        off += len(f.tri_points)
    if not pts:
        return None
    m = pv.PolyData(np.vstack(pts), np.vstack(cells).ravel())
    if with_ids:
        m.cell_data["face_id"] = np.concatenate(ids)
    return m


def faces_along_ray(ren, x, y, v0, e1, e2, tri_face):
    """
    Flächen-IDs entlang des Sichtstrahls durch den Bildpunkt (x, y) des Renderers, vorne zuerst.
    Eigener Möller-Trumbore-Schnitt mit allen Dreiecken (v0, e1 = v1 - v0, e2 = v2 - v0; tri_face = Flächen-ID je
    Dreieck) – vtkOBBTree lieferte nicht alle Treffer, Durchklicken braucht aber alle.
    """
    ends = []
    for z in (0.0, 1.0):
        ren.SetDisplayPoint(float(x), float(y), z)
        ren.DisplayToWorld()
        w = ren.GetWorldPoint()
        ends.append(np.array(w[:3]) / (w[3] if w[3] else 1.0))
    o, d = ends[0], ends[1] - ends[0]
    p = np.cross(d, e2)
    det = (e1 * p).sum(axis=1)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    s = o - v0
    u = (s * p).sum(axis=1) * inv
    q = np.cross(s, e1)
    v = (q * d).sum(axis=1) * inv
    t = (q * e2).sum(axis=1) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t >= 0) & (t <= 1)
    if not hit.any():
        return []
    order = np.argsort(t[hit])
    seq = []
    for fid in tri_face[hit][order]:
        if int(fid) not in seq:
            seq.append(int(fid))
    return seq


class PickStyle(vtk.vtkInteractorStyleTrackballCamera):
    """
    Bedienung wie im Setup: linke Taste dreht (Standard), Rechtsklick wählt, Mausbewegung ohne gedrückte Taste
    meldet die Position für die Hover-Hervorhebung. Die rechte Taste zoomt nicht: eigene Beobachter für
    RightButtonPress/-Release ersetzen die Standardbehandlung der Trackball-Kamera.
    on_right_click(x, y, ctrl) und on_hover((x, y)) sind Rückrufe des Fensters.
    """

    def __init__(self, on_right_click, on_hover=None):
        super().__init__()
        self._on_right_click = on_right_click
        self._on_hover = on_hover
        self.AddObserver("RightButtonPressEvent", self._right_press)
        self.AddObserver("RightButtonReleaseEvent", lambda *a: None)
        self.AddObserver("MouseMoveEvent", self._mouse_move)

    def _right_press(self, obj, event):
        iren = self.GetInteractor()
        x, y = iren.GetEventPosition()
        self._on_right_click(x, y, bool(iren.GetControlKey()))

    def _mouse_move(self, obj, event):
        self.OnMouseMove()                              # Drehen/Verschieben mit der linken/mittleren Taste
        if self._on_hover is not None and self.GetState() == 0:
            self._on_hover(self.GetInteractor().GetEventPosition())


class ModelSwapDialog(QDialog):
    def __init__(self, plans, new_faces, bcs, old_parts, new_parts, auto_names=(), parent=None,
                 style_sheet=None, bg_white=False, title="Modell austauschen – Randbedingungen prüfen",
                 finish_text="Fertig – Modell austauschen"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1600, 900)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        if style_sheet:
            self.setStyleSheet(style_sheet.replace("QMainWindow", "QDialog"))
        self.plans = [p for p in plans if p.status != "auto"]
        self.new_faces = new_faces
        self.bcs = bcs
        self.bg_white = bool(bg_white)
        self.selection = {p.bc_index: list(p.new_indices) for p in self.plans}
        self.decisions = {}                 # bc_index -> Liste neuer Flächen (leer = löschen)
        self._dyn_actors = []

        root = QHBoxLayout(self)
        side = QVBoxLayout()
        info = QLabel()
        info.setWordWrap(True)
        n_auto = len(auto_names)
        info.setText(f"<b>{n_auto} Randbedingung(en) automatisch übertragen</b>"
                     + (": " + ", ".join(auto_names) if n_auto else "")
                     + f"<br><br><b>{len(self.plans)} zur Prüfung:</b>")
        side.addWidget(info)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show_current)
        side.addWidget(self.list, 1)
        hint = QLabel("<b>Rechtsklick</b> auf Flächen im rechten Fenster ändert die Auswahl (an/ab, mehrere "
                      "möglich). Erneuter Rechtsklick an derselben Stelle wählt die dahinterliegende Fläche "
                      "(z.B. eine Bohrung). Linke Taste dreht die Ansicht.")
        hint.setWordWrap(True)
        side.addWidget(hint)
        self.btn_accept = QPushButton("Auswahl übernehmen")
        self.btn_accept.clicked.connect(self._accept_current)
        self.btn_delete = QPushButton("Randbedingung löschen")
        self.btn_delete.clicked.connect(self._delete_current)
        self.btn_reset = QPushButton("Vorschlag wiederherstellen")
        self.btn_reset.clicked.connect(self._reset_current)
        for b in (self.btn_accept, self.btn_delete, self.btn_reset):
            side.addWidget(b)
        side.addSpacing(20)
        btn_ok = QPushButton(finish_text)
        btn_ok.setObjectName("SuccessButton")
        btn_ok.clicked.connect(self._finish)
        btn_cancel = QPushButton("Abbrechen (nichts ändern)")
        btn_cancel.clicked.connect(self.reject)
        side.addWidget(btn_ok)
        side.addWidget(btn_cancel)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(360)
        root.addWidget(side_w)

        views = QVBoxLayout()
        titles = QHBoxLayout()
        titles.addWidget(QLabel("<b>Altes Modell</b> – Fläche der Randbedingung"), 1)
        titles.addWidget(QLabel("<b>Neues Modell</b> – Vorschlag (orange), alte Lage (halbtransparent)"), 1)
        views.addLayout(titles)
        self.plotter = QtInteractor(self, shape=(1, 2))
        self.plotter.set_background("white" if self.bg_white else "black")
        views.addWidget(self.plotter.interactor, 1)
        root.addLayout(views, 1)

        # Grundgeometrie einmal aufbauen
        edge_col = "#333333" if self.bg_white else "#bbbbbb"
        self.plotter.subplot(0, 0)
        for p in old_parts:
            self.plotter.add_mesh(p["mesh"], color="#9e9e9e", opacity=0.35, smooth_shading=False, pickable=False)
            self.plotter.add_mesh(p["mesh"].extract_feature_edges(feature_angle=30), color=edge_col, line_width=1,
                                  pickable=False)
        self.plotter.subplot(0, 1)
        self.new_mesh = _faces_mesh(new_faces, with_ids=True)
        self.new_actor = self.plotter.add_mesh(self.new_mesh, color="#9e9e9e", opacity=0.55, smooth_shading=False,
                                               pickable=True)
        for p in new_parts:
            self.plotter.add_mesh(p["mesh"].extract_feature_edges(feature_angle=30), color=edge_col, line_width=1,
                                  pickable=False)
        self.plotter.link_views()

        # Strahlschnitt mit dem neuen Modell: liefert ALLE Flächen entlang des Sichtstrahls (Durchklicken).
        # Eigener Möller-Trumbore-Schnitt (vtkOBBTree lieferte nicht alle Treffer).
        T = np.asarray(self.new_mesh.points)[self.new_mesh.faces.reshape(-1, 4)[:, 1:]]
        self._tri_v0, self._tri_e1, self._tri_e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
        self._tri_face = np.asarray(self.new_mesh.cell_data["face_id"])
        self._last_click = None             # (x, y, Flächenfolge, Position in der Folge)
        # Bedienung wie im Setup: Rechtsklick wählt (ohne Zoom), Hover hebt die Fläche unter der Maus hervor
        self._style = PickStyle(self._on_right_click, self._schedule_hover)
        self.plotter.iren.style = self._style   # über PyVista: bleibt auch nach Doppelklick (v4.0.0)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._do_hover)
        self._hover_pos = None
        self._hover_fid = None
        self._hover_actor = None

        for p in self.plans:
            self.list.addItem(QListWidgetItem(""))
        self._refresh_list()
        if self.plans:
            self.list.setCurrentRow(0)
        self.plotter.subplot(0, 0)
        self.plotter.reset_camera()

    # ------------------------------------------------------------------------------------------
    def _bc_name(self, plan):
        bc = self.bcs[plan.bc_index]
        return bc.get("display") or bc.get("subtype") or f"Randbedingung {plan.bc_index + 1}"

    def _bc_color(self, plan):
        return COL_SUPPORT if self.bcs[plan.bc_index].get("type") == "support" else COL_FORCE

    def _refresh_list(self):
        for row, p in enumerate(self.plans):
            name = self._bc_name(p)
            d = self.decisions.get(p.bc_index)
            if d is None:
                state = "offen – " + ("Vorschlag: löschen" if p.status == "delete" else "; ".join(p.reasons))
                mark = "●"
            elif d:
                state = f"übernommen ({len(d)} Fläche{'n' if len(d) != 1 else ''})"
                mark = "✔"
            else:
                state = "wird gelöscht"
                mark = "✖"
            self.list.item(row).setText(f"{mark} {name}\n     {state}")

    def _current(self):
        row = self.list.currentRow()
        return self.plans[row] if 0 <= row < len(self.plans) else None

    def _show_current(self, *_):
        for ren_idx, act in self._dyn_actors:
            self.plotter.renderers[ren_idx].RemoveActor(act)
        self._dyn_actors = []
        p = self._current()
        if p is None:
            self.plotter.render()
            return
        col = self._bc_color(p)
        old = _faces_mesh(p.old_faces)
        if old is not None:
            self.plotter.subplot(0, 0)
            self._dyn_actors.append((0, self.plotter.add_mesh(old, color=col, opacity=1.0, show_edges=False,
                                                              reset_camera=False, pickable=False)))
            self.plotter.subplot(0, 1)
            ghost = old if getattr(p, "transform", None) is None else old.transform(p.transform.matrix4(), inplace=False)
            self._dyn_actors.append((1, self.plotter.add_mesh(ghost, color=col, opacity=0.3, reset_camera=False,
                                                              pickable=False)))      # Geist in der Lage nach der Bewegung
        sel = [self.new_faces[j] for j in self.selection[p.bc_index]]
        sm = _faces_mesh(sel)
        if sm is not None:
            self.plotter.subplot(0, 1)
            self._dyn_actors.append((1, self.plotter.add_mesh(sm, color=COL_SEL, opacity=1.0, reset_camera=False,
                                                              pickable=False)))
        self.btn_accept.setText("Auswahl übernehmen" if self.selection[p.bc_index] else "Übernehmen (= löschen)")
        self.plotter.render()

    def _advance(self):
        self._refresh_list()
        for k in range(len(self.plans)):                      # zum nächsten offenen Punkt
            row = (self.list.currentRow() + 1 + k) % len(self.plans)
            if self.plans[row].bc_index not in self.decisions:
                self.list.setCurrentRow(row)
                return
        self._show_current()

    def _accept_current(self):
        p = self._current()
        if p is not None:
            self.decisions[p.bc_index] = list(self.selection[p.bc_index])
            self._advance()

    def _delete_current(self):
        p = self._current()
        if p is not None:
            self.decisions[p.bc_index] = []
            self._advance()

    def _reset_current(self):
        p = self._current()
        if p is not None:
            self.selection[p.bc_index] = list(p.new_indices)
            self.decisions.pop(p.bc_index, None)
            self._refresh_list()
            self._show_current()

    # ------------------------------------------------------------------------------------------
    def _in_right_view(self, x, y):
        iren = getattr(self.plotter, "iren", None)
        return iren is not None and iren.interactor.FindPokedRenderer(x, y) is self.plotter.renderers[1]

    def _on_right_click(self, x, y, ctrl=False):
        """Rechtsklick im rechten Fenster -> Fläche an/abwählen (Strg wie ohne: Auswahl ist hier immer additiv)."""
        if self._in_right_view(x, y):
            self.toggle_at(x, y)

    def _schedule_hover(self, pos):
        self._hover_pos = pos
        self._hover_timer.start(40)

    def _do_hover(self):
        """Fläche unter der Maus im rechten Fenster orange halbtransparent hervorheben (wie im Setup)."""
        if self._hover_pos is None:
            return
        x, y = self._hover_pos
        seq = self._faces_along_ray(x, y) if self._in_right_view(x, y) else []
        fid = seq[0] if seq else None
        if fid == self._hover_fid:
            return
        self._hover_fid = fid
        if self._hover_actor is not None:
            self.plotter.renderers[1].RemoveActor(self._hover_actor)
            self._hover_actor = None
        if fid is not None:
            m = _faces_mesh([self.new_faces[fid]])
            if m is not None:
                self.plotter.subplot(0, 1)
                self._hover_actor = self.plotter.add_mesh(m, color="orange", opacity=0.4, show_edges=True,
                                                          line_width=4, edge_color="orange", pickable=False,
                                                          reset_camera=False)
        self.plotter.render()

    def _faces_along_ray(self, x, y):
        """Flächen-IDs entlang des Sichtstrahls durch den Bildpunkt (x, y), vorne zuerst."""
        return faces_along_ray(self.plotter.renderers[1], x, y, self._tri_v0, self._tri_e1, self._tri_e2,
                               self._tri_face)

    def _toggle(self, fid):
        sel = self.selection[self._current().bc_index]
        if fid in sel:
            sel.remove(fid)
        else:
            sel.append(fid)

    def toggle_at(self, x, y):
        """
        Klick: vorderste Fläche an/abwählen. Erneuter Klick an derselben Stelle: diese Änderung zurücknehmen und
        stattdessen die dahinterliegende Fläche wählen (Bohrungen, Innenflächen hinter der transparenten Hülle).
        """
        p = self._current()
        if p is None:
            return False
        seq = self._faces_along_ray(x, y)
        if not seq:
            return False
        lc = self._last_click
        if lc is not None and abs(lc[0] - x) + abs(lc[1] - y) <= 4 and lc[2] == seq and lc[4] == p.bc_index:
            self._toggle(seq[lc[3]])                         # vorige Wahl zurücknehmen
            k = (lc[3] + 1) % len(seq)
        else:
            k = 0
        self._toggle(seq[k])
        self._last_click = (x, y, seq, k, p.bc_index)
        self.decisions.pop(p.bc_index, None)                # geändert -> wieder offen
        self._refresh_list()
        self._show_current()
        return True

    def _finish(self):
        open_ = [p for p in self.plans if p.bc_index not in self.decisions]
        if open_:
            r = QMessageBox.question(self, "Offene Punkte",
                                     f"{len(open_)} Randbedingung(en) sind noch offen.\n"
                                     "Für diese die aktuelle Auswahl übernehmen (ohne Auswahl: löschen)?")
            if r != QMessageBox.Yes:
                return
            for p in open_:
                self.decisions[p.bc_index] = list(self.selection[p.bc_index])
        self.accept()

    def closeEvent(self, event):
        self._hover_timer.stop()
        try:
            self.plotter.close()
        except Exception:
            pass
        super().closeEvent(event)

    def done(self, r):
        self._hover_timer.stop()
        try:
            self.plotter.close()
        except Exception:
            pass
        super().done(r)
