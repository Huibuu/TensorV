"""
Fenster zum Nebeneinander-Betrachten gespeicherter Ergebnis-Schnappschüsse (bis zu 4 Ansichten).

Klassisches Postprocessing: gespeicherte Ergebnisdateien werden geöffnet und als Farbbilder nebeneinander
gezeigt – gemeinsame Farbskala, gekoppelte Kameras. Es wird bewusst keine Kennwert-Tabelle erzeugt.

Schnitt (ab v3.3.0; ab v3.7.1 bedient wie im Hauptfenster): eine gemeinsame Ebene für alle Ansichten, Knöpfe
„Schnittansicht an/Aus“ und „Schnittansicht bearbeiten“. Das Schnitt-Werkzeug (src/clip_gizmo.py: Pfeile ziehen =
verschieben, Bögen ziehen = drehen, Strg = Raster) erscheint in jeder Ansicht und bewegt die Ebene aller Ansichten.
Beim Ziehen schnelle GPU-Vorschau (Clipping-Ebene), beim Loslassen exakter Schnitt. Min/Max-Fähnchen (ab v3.8.0)
je Ansicht wie im Hauptfenster (src/postprocessing/minmax.py). Varianten im Format 2
(Knotenfeld) bekommen eine Schnittfläche mit Ergebnisfarben wie in der Hauptansicht; Format 1 (nur Fläche) wird nur
aufgeschnitten.

Pfad (ab v3.12.0): zwei Punkte per Rechtsklick in einer beliebigen Ansicht → Werte entlang der Strecke für alle
angezeigten Varianten im Format 2 in einem Diagramm übereinander (z. B. Gesamtmodell und Submodell, Netzstudien),
src/postprocessing/path_chart.py.
"""
import numpy as np
import pyvista as pv
import vtk
from pyvistaqt import QtInteractor
from PySide6.QtCore import Qt, QTimer
import os
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QComboBox,
                               QLabel, QPushButton, QDoubleSpinBox, QSpinBox, QCheckBox, QInputDialog, QMessageBox, QWidget,
                               QFileDialog, QApplication)

try:
    from src import units as UN                  # F16: Einheitensystem der Oberfläche (intern mm, N, MPa)
    from src.postprocessing.result_snapshot import ResultStore, MehrOrdnerSpeicher
    from src.postprocessing.minmax import find_extremes, make_markers
    from src.clip_gizmo import ClipGizmo
    from src.ui.icons import icon
    from src.postprocessing.path_chart import path_points, show_path_chart, PATH_SAMPLES
    from src.postprocessing.surface_path import SurfaceProjector, make_path, _triangles, PATH_MODES
except ImportError:
    import units as UN
    from postprocessing.result_snapshot import ResultStore, MehrOrdnerSpeicher
    from postprocessing.minmax import find_extremes, make_markers
    from clip_gizmo import ClipGizmo
    from ui.icons import icon
    from postprocessing.path_chart import path_points, show_path_chart, PATH_SAMPLES
    from postprocessing.surface_path import SurfaceProjector, make_path, _triangles, PATH_MODES

ICON_COLOR = "#9a9a9a"           # mittleres Grau: lesbar im hellen und im dunklen Theme

MAX_VIEWS = 4
_LAYOUTS = {1: (1, 1), 2: (1, 2), 3: (1, 3), 4: (2, 2)}


class _ClipStyle(vtk.vtkInteractorStyleTrackballCamera):
    """Kamera wie gewohnt; ein Klick auf Pfeil/Bogen des Schnitt-Werkzeugs (in der Ansicht unter der Maus) bewegt die
    Ebene statt der Kamera – wie die CustomStyle des Hauptfensters (main.py)."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.AddObserver("LeftButtonPressEvent", self._press)
        self.AddObserver("LeftButtonReleaseEvent", self._release)
        self.AddObserver("MouseMoveEvent", self._move)
        self.AddObserver("RightButtonPressEvent", self._right_press)
        self.AddObserver("RightButtonReleaseEvent", lambda *_: None)

    def _right_press(self, obj, event):
        """Rechtsklick zoomt nicht (wie im Hauptfenster, Rad zoomt); mit „Pfad“ wählt er einen Punkt auf der Fläche der
        Ansicht unter der Maus. (Bis v3.15.0 zoomte die rechte Taste – der Pfad ließ sich so nicht wählen.)"""
        if not self.win.path_btn.isChecked():
            return
        x, y = self.GetInteractor().GetEventPosition()
        ren = self.GetInteractor().FindPokedRenderer(x, y)
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.005)
        if picker.Pick(x, y, 0, ren) and picker.GetActor() is not None:
            self.win._path_pick(ren, np.array(picker.GetPickPosition(), dtype=np.float64))

    def _gizmo_at(self, x, y):
        ren = self.GetInteractor().FindPokedRenderer(x, y)
        for gz in self.win._gizmos:
            if gz.visible and gz.ren is ren:
                return gz
        return None

    def _dragging(self):
        return next((gz for gz in self.win._gizmos if gz.dragging), None)

    def _press(self, obj, event):
        x, y = self.GetInteractor().GetEventPosition()
        if self.win._scalar_bar_hit(x, y):                     # Farbskala angeklickt → Min/Max setzen (wie Hauptfenster)
            QTimer.singleShot(0, self.win.edit_color_range)
            return
        gz = self._gizmo_at(x, y)
        if gz is not None and gz.press(x, y):
            self.win.plotter.render()
            return
        self.OnLeftButtonDown()

    def _release(self, obj, event):
        gz = self._dragging()
        if gz is not None:
            gz.release()
            return
        self.OnLeftButtonUp()

    def _move(self, obj, event):
        x, y = self.GetInteractor().GetEventPosition()
        gz = self._dragging()
        if gz is not None:
            gz.drag(x, y, snap=bool(self.GetInteractor().GetControlKey()))
            return
        self.OnMouseMove()
        if self.GetState() == 0 and self.win._gizmos:
            changed = False
            for g in self.win._gizmos:
                if g.visible:
                    changed |= g.hover(x, y)
            if changed:
                self.win.plotter.render()


class CompareWindow(QDialog):
    _frame_mix = False          # Varianten mit verschiedener Gitterausrichtung (F21) werden gezeigt

    def __init__(self, store_dir, parent=None, load_setup_callback=None, style_sheet=None, bg_white=False):
        """
        load_setup_callback(pfad_zur_aufbau_json): lädt eine Variante als Projekt ins Hauptfenster.
        style_sheet / bg_white: Theme und 3D-Hintergrund wie im Hauptfenster (siehe apply_theme).
        """
        super().__init__(parent)
        self.load_setup_callback = load_setup_callback
        self._bg_white = bool(bg_white)
        if style_sheet:
            self.setStyleSheet(style_sheet.replace("QMainWindow", "QDialog"))
        self.setWindowTitle("Ergebnisse vergleichen")
        from src.ui.fensterhilfe import zusatzfenster_einrichten
        zusatzfenster_einrichten(self, 1500, 900)          # maximierbar, F11 Vollbild, passt auf den Bildschirm
        self.store = MehrOrdnerSpeicher(store_dir)       # ST1: ein Ordner oder mehrere gleichzeitig
        self._cache = {}                 # id -> (surf, meta), nur die angezeigten Varianten
        self._sec_cache = {}             # (id, Ergebnisart) -> (Schlüssel, geschnittene Fläche, Schnittfläche)
        self._diff_map = {}              # Differenz-Kennung -> (Fläche, meta) der Differenzbilder (F10, ab v4.2.17)
        self.plotter = None
        self._shown_ids = None           # Varianten der aktuellen Ansicht (Blickrichtung bleibt, solange gleich)
        self._views = []                 # je Ansicht: Ergebnis-Actor, Schnittflächen-Actor, volle verformte Fläche
        self._gizmos = []                # Schnitt-Werkzeug je Ansicht
        self.clip_plane = vtk.vtkPlane()  # gemeinsame Schnittebene (wie MainWindow.clip_plane)
        self.clip_plane.SetNormal(1, 0, 0)
        self.clip_plane.SetOrigin(0, 0, 0)

        root = QHBoxLayout(self)
        side = QVBoxLayout()
        self.folder_label = QLabel()
        self.folder_label.setWordWrap(True)
        side.addWidget(self.folder_label)
        btn_folder = QPushButton("Anderen Variantenordner öffnen…")
        btn_folder.setToolTip("Ersetzt alle bisherigen Ordner durch den gewählten")
        btn_folder.clicked.connect(self._choose_folder)
        side.addWidget(btn_folder)
        btn_add = QPushButton("Weiteren Ordner hinzufügen…")
        btn_add.setToolTip("Varianten aus einem zweiten Ordner zusätzlich in die Liste aufnehmen (zum Vergleich über Ordner hinweg)")
        btn_add.clicked.connect(self._add_folder)
        side.addWidget(btn_add)
        self.btn_drop = QPushButton("Ordner aus der Liste nehmen…")
        self.btn_drop.setToolTip("Nimmt einen der geladenen Ordner wieder aus dem Vergleich (die Dateien bleiben unberührt)")
        self.btn_drop.clicked.connect(self._drop_folder)
        side.addWidget(self.btn_drop)
        side.addWidget(QLabel(f"Gespeicherte Ergebnisse (max. {MAX_VIEWS} anhaken):"))
        self.list = QListWidget()
        self.list.itemChanged.connect(self._on_check_changed)
        self.list.itemDoubleClicked.connect(
            lambda it: it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked))
        side.addWidget(self.list, 1)

        row = QHBoxLayout()
        btn_ren = QPushButton("Umbenennen")
        btn_ren.clicked.connect(self._rename)
        btn_del = QPushButton("Löschen")
        btn_del.clicked.connect(self._delete)
        row.addWidget(btn_ren)
        row.addWidget(btn_del)
        side.addLayout(row)
        if self.load_setup_callback is not None:
            btn_load = QPushButton("Variante als Projekt laden")
            btn_load.setToolTip("Modell und Aufbau der markierten Variante ins Hauptfenster laden")
            btn_load.clicked.connect(self._load_as_project)
            side.addWidget(btn_load)

        side.addWidget(QLabel("Ergebnisart:"))
        self.field_combo = QComboBox()
        self.field_combo.currentTextChanged.connect(self.refresh_views)
        side.addWidget(self.field_combo)

        # Ergebnisart je Ansicht (ab v4.2.17, Roadmap I3.4): dieselbe Rechnung mit mehreren Ergebnisarten nebeneinander
        self.per_view = QCheckBox("Ergebnisart je Ansicht")
        self.per_view.setToolTip("Jede Ansicht bekommt ihre eigene Ergebnisart. Mit „Ansichten je Variante“ erscheint\n"
                                 "dieselbe Rechnung mehrfach nebeneinander (höchstens 4 Ansichten insgesamt).\n"
                                 "Jede Ansicht hat dann ihre eigene Farbskala.")
        self.per_view.toggled.connect(self._on_per_view_toggled)
        side.addWidget(self.per_view)
        self.view_box = QWidget()
        vb = QVBoxLayout(self.view_box)
        vb.setContentsMargins(0, 0, 0, 0)
        row_dup = QHBoxLayout()
        row_dup.addWidget(QLabel("Ansichten je Variante:"))
        self.dup_spin = QSpinBox()
        self.dup_spin.setRange(1, MAX_VIEWS)
        self.dup_spin.setValue(2)
        self.dup_spin.valueChanged.connect(self.refresh_views)
        row_dup.addWidget(self.dup_spin)
        vb.addLayout(row_dup)
        self.view_fields, self.view_field_rows = [], []
        for k in range(MAX_VIEWS):
            cb = QComboBox()
            cb.currentTextChanged.connect(self.refresh_views)
            lab = QLabel(f"Ansicht {k + 1}:")
            row_ = QWidget()
            hl = QHBoxLayout(row_)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(lab)
            hl.addWidget(cb, 1)
            vb.addWidget(row_)
            self.view_fields.append(cb)
            self.view_field_rows.append(row_)
        self.view_box.setVisible(False)
        side.addWidget(self.view_box)

        # Differenzbild zweier Varianten gleicher Geometrie (F10, ab v4.2.17)
        self.diff_cb = QCheckBox("Differenzbild (zweite − erste)")
        self.diff_cb.setToolTip("Dritte Ansicht mit der Differenz der gewählten Ergebnisart zweier angehakter Varianten\n"
                                "gleicher Geometrie (gleiche Voxelbelegung): knotenweise, Zielwert minus Ausgangswert.\n"
                                "Farbskala symmetrisch um 0.")
        self.diff_cb.toggled.connect(self.refresh_views)
        side.addWidget(self.diff_cb)

        side.addWidget(QLabel("Verformungsskalierung:"))
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.0, 1e6)
        self.scale.setDecimals(1)
        self.scale.setValue(0.0)
        self.scale.setKeyboardTracking(False)          # erst nach Enter neu zeichnen, nicht bei jeder Ziffer
        self.scale.valueChanged.connect(self.refresh_views)
        side.addWidget(self.scale)

        self.common_clim = QCheckBox("Gemeinsame Farbskala")
        self.common_clim.setChecked(True)
        self.common_clim.toggled.connect(self.refresh_views)
        side.addWidget(self.common_clim)

        # Manuelle Skala: vorbelegt mit Min/Max der aktuellen Ansicht, solange sie aus ist
        self.manual_clim = QCheckBox("Manuelle Skala")
        self.manual_clim.toggled.connect(self.refresh_views)
        side.addWidget(self.manual_clim)
        clim_row = QHBoxLayout()
        self.clim_min = QDoubleSpinBox()
        self.clim_max = QDoubleSpinBox()
        for sb, label in ((self.clim_min, "Min:"), (self.clim_max, "Max:")):
            sb.setRange(-1e12, 1e12)
            sb.setDecimals(3)
            sb.setKeyboardTracking(False)
            sb.valueChanged.connect(lambda *_: self.manual_clim.isChecked() and self.refresh_views())
            clim_row.addWidget(QLabel(label))
            clim_row.addWidget(sb, 1)
        side.addLayout(clim_row)

        # Schnitt wie im Hauptfenster: gemeinsame Ebene für alle Ansichten, Werkzeug zum Verschieben/Drehen
        # (unverformt geschnitten, dann verformt – wie die Hauptansicht)
        sec_row = QHBoxLayout()
        self.clip_action_btn = QPushButton(icon("section", ICON_COLOR), "Schnitt")
        self.clip_action_btn.setCheckable(True)
        self.clip_action_btn.setToolTip("Alle Ansichten an derselben Ebene aufschneiden. Varianten im Format 2 zeigen\n"
                                        "die Schnittfläche mit Ergebnisfarben (Werte aus dem gespeicherten Knotenfeld).")
        self.clip_action_btn.toggled.connect(self._on_clip_toggled)
        self.clip_edit_btn = QPushButton(icon("section_edit", ICON_COLOR), "Schnitt bearbeiten")
        self.clip_edit_btn.setCheckable(True)
        self.clip_edit_btn.setChecked(True)
        self.clip_edit_btn.setEnabled(False)
        self.clip_edit_btn.setToolTip("Schnitt-Werkzeug ein-/ausblenden: Pfeile ziehen = verschieben,\n"
                                      "Bögen ziehen = drehen, Strg = Raster (15° bzw. runde Schritte).")
        self.clip_edit_btn.toggled.connect(self._on_clip_edit_toggled)
        sec_row.addWidget(self.clip_action_btn)
        sec_row.addWidget(self.clip_edit_btn)
        side.addLayout(sec_row)
        self.minmax_btn = QPushButton(icon("minmax", ICON_COLOR), "Min / Max")
        self.minmax_btn.setCheckable(True)
        self.minmax_btn.setChecked(True)
        self.minmax_btn.setToolTip("Fähnchen am größten und kleinsten Wert der angezeigten Ergebnisart – je Ansicht\n"
                                   "(mit Schnitt: inkl. Schnittfläche), wie im Hauptfenster")
        self.minmax_btn.toggled.connect(lambda *_: self.refresh_views())
        side.addWidget(self.minmax_btn)
        self.path_btn = QPushButton(icon("path", ICON_COLOR), "Pfad")
        self.path_btn.setCheckable(True)
        self.path_btn.setToolTip("Ergebnis entlang einer Strecke für alle angezeigten Varianten übereinander:\n"
                                 "zwei Punkte per Rechtsklick in einer Ansicht wählen → Diagramm (durch das Material,\n"
                                 "unverformte Lage). Nur Varianten im Format 2 (mit Knotenfeld).")
        self.path_btn.toggled.connect(self._on_path_toggled)
        side.addWidget(self.path_btn)
        self.path_mode_combo = QComboBox()                   # Art des Pfads wie im Hauptfenster (v3.16.0)
        for key_, text_ in PATH_MODES:
            self.path_mode_combo.addItem(text_.split(" (")[0], key_)
        self.path_mode_combo.setToolTip("\n".join(t for _, t in PATH_MODES))
        side.addWidget(self.path_mode_combo)
        self.pfad_gespeichert_combo = QComboBox()            # ER2: im Hauptfenster gespeicherte Pfade (Projekt) wählbar
        self.pfad_gespeichert_combo.setToolTip("Im Hauptfenster gespeicherte Pfade: wählen, um denselben Pfad in allen\n"
                                               "angezeigten Varianten zu zeigen (ohne die Punkte neu zu klicken).")
        self.pfad_gespeichert_combo.activated.connect(self._gespeicherten_pfad_waehlen)
        side.addWidget(self.pfad_gespeichert_combo)
        self._gespeicherte_pfade_laden()
        self._path_points = []
        self._path_actors = []
        self._path_lines = []            # Pfadlinien je Ansicht (v3.15.1)
        self._path_dialog = None
        self._path_last = None

        self.usage = QLabel()
        self.usage.setWordWrap(True)
        side.addWidget(self.usage)

        btn_shot = QPushButton("📷 Screenshot")
        btn_shot.setToolTip("Bild aller Ansichten (mit Legende) speichern und in die Zwischenablage kopieren")
        btn_shot.clicked.connect(self._screenshot)
        side.addWidget(btn_shot)

        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(300)
        root.addWidget(side_w)

        self.view_host = QVBoxLayout()
        root.addLayout(self.view_host, 1)

        self.reload_list()

    # ------------------------------------------------------------------------------------------
    def apply_theme(self, style_sheet, bg_white):
        """Theme (Qt-Stylesheet des Hauptfensters) und 3D-Hintergrund übernehmen – auch nachträglich."""
        self._bg_white = bool(bg_white)
        if style_sheet:
            self.setStyleSheet(style_sheet.replace("QMainWindow", "QDialog"))
        self.refresh_views()

    def _text_color(self):
        return "black" if self._bg_white else "white"

    def _screenshot(self):
        if self.plotter is None:
            QMessageBox.information(self, "Screenshot", "Bitte zuerst Ergebnisse zum Anzeigen anhaken.")
            return
        try:
            from src.screenshot import save_view_screenshot
        except ImportError:
            from screenshot import save_view_screenshot
        # Ablage: <Projekt>/screenshots (der Variantenordner liegt in <Projekt>/varianten)
        default_dir = os.path.join(os.path.dirname(os.path.abspath(self.store.dir)), "screenshots")
        shown = [gz for gz in self._gizmos if gz.visible]                       # Werkzeug nicht im Bild
        path = save_view_screenshot(self, self.plotter, default_dir, "vergleich",
                                    before=(lambda: [gz.set_visible(False) for gz in shown]) if shown else None,
                                    after=(lambda: [gz.set_visible(True) for gz in shown]) if shown else None)
        if path:
            self.usage.setText(f"Screenshot gespeichert (auch in der Zwischenablage):\n{os.path.basename(path)}")

    def _choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Variantenordner wählen", self.store.dir)
        if d:
            self.store = MehrOrdnerSpeicher(d)
            self._cache.clear()
            self.reload_list()

    def _add_folder(self, d=None):
        """ST1: zweiten (dritten …) Variantenordner zusätzlich laden. Rückgabe: True, wenn neu aufgenommen."""
        if not d:
            d = QFileDialog.getExistingDirectory(self, "Weiteren Variantenordner hinzufügen", os.path.dirname(self.store.dir))
        if not d:
            return False
        ok = self.store.hinzu(d)
        if not ok:
            QMessageBox.information(self, "Vergleich", "Dieser Ordner ist schon in der Liste.")
            return False
        checked = set(self._checked_ids())
        self.reload_list()
        self._restore_checks(checked)
        return True

    def _drop_folder(self, d=None):
        """ST1: einen Ordner wieder aus dem Vergleich nehmen (nur aus der Liste, nichts wird gelöscht)."""
        if len(self.store.speicher) <= 1:
            QMessageBox.information(self, "Vergleich", "Es ist nur ein Ordner geladen – der bleibt.")
            return False
        if not d:
            namen = [f"{os.path.basename(os.path.normpath(o))}   ({o})" for o in self.store.ordner]
            wahl, ok = QInputDialog.getItem(self, "Ordner aus der Liste nehmen", "Welchen Ordner?", namen, 0, False)
            if not ok:
                return False
            d = self.store.ordner[namen.index(wahl)]
        checked = {v for v in self._checked_ids()}
        if not self.store.entfernen(d):
            return False
        self._cache.clear()
        self.reload_list()
        self._restore_checks(checked)
        return True

    def reload_list(self):
        ordner = self.store.ordner
        mehrere = len(ordner) > 1
        namen = [os.path.basename(os.path.normpath(o)) or o for o in ordner]
        self.folder_label.setText(("Ordner: " + ", ".join(namen)) if mehrere else f"Ordner: {namen[0]}")
        self.folder_label.setToolTip(chr(10).join(ordner))
        self.btn_drop.setVisible(mehrere)
        self.list.blockSignals(True)
        self.list.clear()
        # Lastfälle einer gemeinsam gespeicherten Variante (ab v3.16.0): Kopfzeile (alle an/aus) + je Lastfall eine Zeile
        metas = self.store.list()
        groups = {}
        for m in metas:
            if m.get("group"):
                groups.setdefault(m["group"], []).append(m)
        done = set()
        for m in metas:
            g = m.get("group")
            if g and g in done:
                continue
            if g:
                done.add(g)
                head = QListWidgetItem(f"{g}   ({m['created']}, {len(groups[g])} Lastfälle)")
                head.setData(Qt.UserRole, None)
                head.setData(Qt.UserRole + 1, g)
                head.setFlags(head.flags() | Qt.ItemIsUserCheckable)
                head.setCheckState(Qt.Unchecked)
                self.list.addItem(head)
                for mm in groups[g]:
                    it = QListWidgetItem(f"      {mm.get('group_label') or mm['name']}")
                    it.setData(Qt.UserRole, mm["id"])
                    it.setData(Qt.UserRole + 2, g)
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Unchecked)
                    it.setToolTip(mm["name"])
                    self.list.addItem(it)
                continue
            it = QListWidgetItem(f"{m['name']}   ({m['created']})" + (f"   [{m['ordner']}]" if mehrere else ""))
            it.setData(Qt.UserRole, m["id"])
            it.setToolTip(m.get("ordner_pfad", ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.usage.setText(f"Belegt: {self.store.disk_usage() / 2**20:.1f} MB")
        self.refresh_views()

    def _checked_ids(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).data(Qt.UserRole) is not None and self.list.item(i).checkState() == Qt.Checked]

    def _group_items(self, g):
        return [self.list.item(i) for i in range(self.list.count()) if self.list.item(i).data(Qt.UserRole + 2) == g]

    def _sync_group_heads(self):
        """Kopfzeilen der Lastfall-Gruppen: angehakt (alle), teilweise oder aus – nach den Lastfällen."""
        for i in range(self.list.count()):
            head = self.list.item(i)
            g = head.data(Qt.UserRole + 1)
            if not g:
                continue
            st = [c.checkState() == Qt.Checked for c in self._group_items(g)]
            head.setCheckState(Qt.Checked if st and all(st) else Qt.PartiallyChecked if any(st) else Qt.Unchecked)

    def _on_check_changed(self, item):
        g = item.data(Qt.UserRole + 1)
        if g:                                             # Kopfzeile: alle Lastfälle der Gruppe an/aus
            on = item.checkState() != Qt.Unchecked
            self.list.blockSignals(True)
            kids = self._group_items(g)
            others = [v for v in self._checked_ids() if v not in {c.data(Qt.UserRole) for c in kids}]
            if on and len(others) + len(kids) > MAX_VIEWS:
                self._sync_group_heads()
                self.list.blockSignals(False)
                QMessageBox.information(self, "Vergleich", f"Es können höchstens {MAX_VIEWS} Ergebnisse gleichzeitig "
                                        "angezeigt werden – Lastfälle einzeln anhaken.")
                return
            for c in kids:
                c.setCheckState(Qt.Checked if on else Qt.Unchecked)
            self._sync_group_heads()
            self.list.blockSignals(False)
            self.refresh_views()
            return
        if item.checkState() == Qt.Checked and len(self._checked_ids()) > MAX_VIEWS:
            self.list.blockSignals(True)
            item.setCheckState(Qt.Unchecked)
            self.list.blockSignals(False)
            QMessageBox.information(self, "Vergleich", f"Es können höchstens {MAX_VIEWS} Ergebnisse gleichzeitig angezeigt werden.")
            return
        self.list.blockSignals(True)
        self._sync_group_heads()
        self.list.blockSignals(False)
        self.refresh_views()

    def _selected_id(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _rename(self):
        vid = self._selected_id()
        if not vid:
            return
        name, ok = QInputDialog.getText(self, "Umbenennen", "Neuer Name:", text=self.store.meta(vid)["name"])
        if ok and name.strip():
            checked = set(self._checked_ids())
            new_vid = self.store.rename(vid, name.strip())
            self._cache.pop(vid, None)
            self.reload_list()
            self._restore_checks(checked - {vid} | ({new_vid} if vid in checked else set()))

    def _restore_checks(self, ids):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole) is not None:
                it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in ids else Qt.Unchecked)
        self._sync_group_heads()
        self.list.blockSignals(False)
        self.refresh_views()

    def _load_as_project(self):
        vid = self._selected_id()
        if not vid:
            QMessageBox.information(self, "Variante laden", "Bitte zuerst eine Variante in der Liste markieren.")
            return
        path = self.store.setup_file(vid)
        if not path:
            QMessageBox.warning(self, "Variante laden", "Zu dieser Variante ist kein Aufbau gespeichert.")
            return
        self.load_setup_callback(path)

    def _delete(self):
        vid = self._selected_id()
        if not vid:
            return
        if QMessageBox.question(self, "Löschen", "Gespeichertes Ergebnis wirklich löschen?") == QMessageBox.Yes:
            self.store.remove(vid)
            self._cache.pop(vid, None)
            self.reload_list()

    # ------------------------------------------------------------------------------------------
    def _get(self, vid):
        if vid in self._diff_map:                                # Differenzbild (F10)
            return self._diff_map[vid]
        if vid not in self._cache:
            name = self.store.meta(vid)["name"]

            def progress(text):
                self.usage.setText(f"Lade „{name}“: {text} …")
                QApplication.processEvents()
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._cache[vid] = self.store.load(vid, progress=progress)
            finally:
                QApplication.restoreOverrideCursor()
                self.usage.setText(f"Belegt: {self.store.disk_usage() / 2**20:.1f} MB")
        return self._cache[vid]

    @staticmethod
    def _common_bounds(surfs):
        b = np.array([s.bounds for s, _ in surfs], dtype=np.float64).reshape(-1, 3, 2)
        return np.c_[b[:, :, 0].min(axis=0), b[:, :, 1].max(axis=0)].ravel()

    def _section_plane(self, surfs):
        """Normale und Punkt der gemeinsamen Schnittebene. Liegt der Punkt außerhalb oder auf dem Rand des gemeinsamen
        Hüllquaders (erster Schnitt, andere Varianten), wird er mittig gesetzt – wie im Hauptfenster."""
        b = self._common_bounds(surfs).reshape(3, 2)
        o = np.array(self.clip_plane.GetOrigin(), dtype=np.float64)
        margin = 0.02 * (b[:, 1] - b[:, 0])
        if np.any(o <= b[:, 0] + margin) or np.any(o >= b[:, 1] - margin):
            self.clip_plane.SetOrigin(*b.mean(axis=1))
        n = np.array(self.clip_plane.GetNormal(), dtype=np.float64)
        return n / np.linalg.norm(n), np.array(self.clip_plane.GetOrigin(), dtype=np.float64)

    def _on_clip_toggled(self, checked):
        self.clip_edit_btn.setEnabled(checked)
        self.refresh_views()
        if checked and self.plotter is not None:
            self.usage.setText("Schnittansicht: Pfeile ziehen = verschieben, Bögen ziehen = drehen, "
                               "Strg = Raster (15° bzw. runde Schritte).")

    def _on_clip_edit_toggled(self, checked):
        """'Schnittansicht bearbeiten': Werkzeug in allen Ansichten ein- oder ausblenden."""
        for gz in self._gizmos:
            gz.set_visible(checked)
        if self.plotter is not None:
            self.plotter.render()

    def _remove_gizmos(self):
        for gz in self._gizmos:
            gz.remove()
        self._gizmos = []

    def _on_clip_plane_changed(self, normal, origin, final):
        """Vom Schnitt-Werkzeug einer Ansicht: Ebene aller Ansichten mitführen. Während des Ziehens nur GPU-Vorschau
        (volle Fläche mit Clipping-Ebene, Schnittfläche ausgeblendet), beim Loslassen exakter Schnitt."""
        self.clip_plane.SetNormal(*normal)
        self.clip_plane.SetOrigin(*origin)
        for gz in self._gizmos:
            if not gz.dragging:
                gz.set_plane(normal, origin)
        if final:
            # nicht im Mausereignis des Plotters neu aufbauen – der Plotter wird dabei ersetzt
            QTimer.singleShot(0, self.refresh_views)
            return
        for v in self._views:
            m = v["actor"].mapper
            if m.GetInput() is not v["full"]:
                m.SetInputData(v["full"])
            if m.GetNumberOfClippingPlanes() == 0:
                m.AddClippingPlane(self.clip_plane)
            if v["cap"] is not None:
                v["cap"].SetVisibility(False)
            for a in v.get("markers", []):                 # Fähnchen gelten für den exakten Schnitt
                a.SetVisibility(False)
        self.plotter.render()

    def _sectioned(self, vid, surf, meta, normal, origin, scale, field):
        """(geschnittene Außenfläche – unverformt, Schnittfläche – verformt oder None); zuletzt berechnet gepuffert."""
        key = (tuple(normal), tuple(origin), float(scale), field)
        hit = self._sec_cache.get((vid, field))
        if hit is not None and hit[0] == key:
            return hit[1], hit[2]
        vol = meta.get("volume")
        if vol is not None:
            clipped, cap = vol.section(surf, normal, origin, scale, field)
        else:
            try:
                from src.postprocessing.section_cap import clip_by_undeformed
            except ImportError:
                from postprocessing.section_cap import clip_by_undeformed
            names = [n for n in (field, "Verschiebung") if n and n in surf.point_data]
            clipped, cap = clip_by_undeformed(surf, surf.points, normal, origin, field_names=names), None
        self._sec_cache[(vid, field)] = (key, clipped, cap)
        return clipped, cap

    @staticmethod
    def _feld(cb):
        """Interner Feldname (Schlüssel) einer Ergebnisart-Auswahl; angezeigt wird der Name mit der Einheit des gewählten Systems."""
        d = cb.currentData()
        return d if d else cb.currentText()

    @staticmethod
    def _fuelle(cb, names):
        for n in names:
            cb.addItem(UN.feld_anzeigename(n), n)

    @staticmethod
    def _waehle(cb, name):
        i = cb.findData(name)
        if i >= 0:
            cb.setCurrentIndex(i)

    _VORSCHLAG = ["Spannung Von-Mises (MPa)", "Verschiebung (mm)", "Hauptspannung S1 (MPa)", "Dehnung Von-Mises (%)"]

    def _update_field_combo(self, surfs):
        names = None
        for s, _ in surfs:
            n = [k for k in s.point_data.keys() if s.point_data[k].ndim == 1 and not k.startswith("_")]
            names = n if names is None else [k for k in names if k in n]
        names = sorted(names or [])
        cur = self._feld(self.field_combo)
        self.field_combo.blockSignals(True)
        self.field_combo.clear()
        self._fuelle(self.field_combo, names)
        if cur in names:
            self._waehle(self.field_combo, cur)
        elif "Spannung Von-Mises (MPa)" in names:
            self._waehle(self.field_combo, "Spannung Von-Mises (MPa)")
        self.field_combo.blockSignals(False)
        # Ergebnisart je Ansicht: gleiche Auswahl, Vorbelegung je Ansicht verschieden (Spannung, Verschiebung, …)
        for k, cb in enumerate(self.view_fields):
            old = self._feld(cb)
            cb.blockSignals(True)
            cb.clear()
            self._fuelle(cb, names)
            if old in names:
                self._waehle(cb, old)
            else:
                self._waehle(cb, next((n for n in self._VORSCHLAG[k:] + self._VORSCHLAG[:k] if n in names),
                                       self._feld(self.field_combo)))
            cb.blockSignals(False)

    def _on_per_view_toggled(self, on):
        self.view_box.setVisible(bool(on))
        self.refresh_views()

    def _diff_pruefen(self, ids):
        """(True, "") wenn für die zwei angehakten Varianten ein Differenzbild möglich ist, sonst (False, Grund). Gleiche
        Geometrie heißt: gleicher vox-Hash (Voxelbelegung, Ursprung, Kantenlänge), gleiche Gitterausrichtung, ein Bauteil."""
        if len(ids) != 2:
            return False, "genau zwei Varianten anhaken"
        ms = [self._get(v)[1] for v in ids]
        if any(m.get("volume") is None for m in ms):
            return False, "älteres Format ohne Knotenfeld"
        if ms[0].get("voxels") != ms[1].get("voxels"):
            return False, "die Varianten haben nicht dieselbe Voxelgeometrie (anderer vox-Hash)"
        from src.postprocessing.result_snapshot import meta_rahmen
        if not np.allclose(meta_rahmen(ms[0]), meta_rahmen(ms[1]), atol=1e-12):
            return False, "verschiedene Gitterausrichtung"
        if getattr(ms[0]["volume"].mapper, "n_parts", 1) > 1:
            return False, "Baugruppe (mehrere Bauteile) wird nicht unterstützt"
        return True, ""

    def _build_diff(self, vid_a, vid_b, field):
        """Differenzbild zweier Varianten gleicher Geometrie: Knotenwerte von B minus A (knotenweise exakt, im Modellsystem),
        auf die Ergebnisfläche von A abgebildet (lineare Ansatzfunktionen → Differenz der Flächenwerte). Rückgabe
        (Kennung, (Fläche, meta)); meta["volume"] ist ein VariantVolume mit dem Differenzfeld, damit Schnitt und Pfad
        wie bei jeder Variante gehen. Die Verformung (Überhöhung) ist die von A."""
        from src.postprocessing.result_snapshot import VariantVolume, DISP
        key = f"diff|{vid_a}|{vid_b}|{field}"
        if key in self._diff_map:
            return key, self._diff_map[key]
        sa, ma = self._get(vid_a)
        _, mb = self._get(vid_b)
        va, vb = ma["volume"], mb["volume"]
        for v in (va, vb):
            v._ensure([field])
            if field not in v.grid.point_data:
                raise ValueError(f"{field} liegt nicht als Knotenfeld vor")
        d = (np.asarray(vb._model_grid(field).point_data[field], dtype=np.float64)
             - np.asarray(va._model_grid(field).point_data[field], dtype=np.float64))
        g = va.grid.copy(deep=False)
        for n in list(g.point_data.keys()):
            if n != DISP:
                del g.point_data[n]
        g.point_data[field] = d.astype(np.float32)
        surf = sa.copy(deep=False)
        for n in list(surf.point_data.keys()):
            if n not in (DISP, ):
                del surf.point_data[n]
        surf.point_data[field] = np.asarray(va.mapper.interpolate(
            np.asarray(surf.points, dtype=np.float64), {field: d.astype(np.float32)})[field], dtype=np.float32)
        dv = VariantVolume(g, va.part_meshes, va.cad_raw, va.mapper, va.pitch, va.E, va.nu, False, None)
        meta = {"name": f"Differenz {mb['name']} − {ma['name']}", "volume": dv, "pitch": ma.get("pitch"),
                "grid_R": ma.get("grid_R"), "diff": True, "id": key}
        self._diff_map[key] = (surf, meta)
        return key, self._diff_map[key]

    def _make_specs(self, ids):
        """Ansichten: je angehakter Variante eine, mit „Ergebnisart je Ansicht“ mehrere (Ansichten je Variante), mit
        Differenzbild eine weitere. Eintrag: vid (Kennung der Daten), field, diff (True bei Differenz), data (Fläche, meta)."""
        main = self._feld(self.field_combo)
        per_view = self.per_view.isChecked() and bool(ids)
        dup = max(1, min(self.dup_spin.value(), MAX_VIEWS // len(ids))) if per_view else 1
        specs = []
        for vid in ids:
            for _ in range(dup):
                f = self._feld(self.view_fields[len(specs)]) if per_view else ""
                specs.append({"vid": vid, "field": f or main, "diff": False, "data": self._get(vid)})
        if self.diff_cb.isChecked() and not per_view and main:
            ok, why = self._diff_pruefen(ids)
            if ok:
                try:
                    key, data = self._build_diff(ids[0], ids[1], main)
                    specs.append({"vid": key, "field": main, "diff": True, "data": data})
                except Exception as e:                       # noqa: BLE001 – Differenz ist Zusatz
                    import traceback
                    traceback.print_exc()
                    self.usage.setText(f"Differenzbild nicht möglich ({e})")
            else:
                self.usage.setText(f"Differenzbild nicht möglich: {why}.")
        for k, row in enumerate(self.view_field_rows):
            row.setVisible(per_view and k < len(specs))
        return specs

    def _sync_clim_fields(self, lo, hi):
        span = max(abs(lo), abs(hi), 1e-12)
        dec = int(min(6, max(1, 3 - np.floor(np.log10(span)))))
        f = 10.0 ** dec
        for sb, v in ((self.clim_min, np.floor(lo * f) / f), (self.clim_max, np.ceil(hi * f) / f)):
            sb.blockSignals(True)
            sb.setDecimals(dec)
            sb.setSingleStep(10.0 ** (np.floor(np.log10(span)) - 1))
            sb.setValue(v)
            sb.blockSignals(False)

    def refresh_views(self, *_):
        """Ansichten neu aufbauen. Ab v3.16.0 nicht verschachtelt: Beim Laden einer Variante werden Ereignisse
        verarbeitet (Fortschritt); ein Klick auf weitere Kästchen startete bis dahin einen zweiten Aufbau mitten im
        ersten (zwei Plotter, doppelte GPU-Last – Absturz beim Nutzer beim Ein-/Ausschalten mehrerer Lastfälle).
        Jetzt wird der Wunsch gemerkt und nach dem laufenden Aufbau einmal nachgeholt."""
        if getattr(self, "_refreshing", False):
            self._refresh_pending = True
            return
        self._refreshing = True
        try:
            while True:
                self._refresh_pending = False
                self._refresh_views_once()
                if not self._refresh_pending:
                    break
        finally:
            self._refreshing = False

    def _refresh_views_once(self):
        ids = self._checked_ids()
        for vid in list(self._cache):          # nicht mehr angezeigte Varianten aus dem RAM entfernen
            if vid not in ids:
                del self._cache[vid]
        base_surfs = [self._get(v) for v in ids]
        self._update_field_combo(base_surfs)
        specs = self._make_specs(ids)
        keep = {s["vid"] for s in specs}
        for key in [k for k in self._sec_cache if k[0] not in keep]:
            del self._sec_cache[key]
        for key in [k for k in self._diff_map if k not in keep]:
            del self._diff_map[key]
        surfs = [s["data"] for s in specs]
        fields = [s["field"] for s in specs]
        is_diff = [bool(s["diff"]) for s in specs]
        # Gitterausrichtung (F21): jede Variante liegt in ihrem Rahmen R_k, die Komponenten im Modellsystem. Bei
        # verschiedenem R werden die Ansichten über die Modellkoordinaten in den Rahmen der ersten Variante gedreht
        # (Q_k = R_1·R_kᵀ); Schnitt und Pfad sind dann nicht möglich.
        from src.postprocessing.result_snapshot import meta_rahmen
        frames = [meta_rahmen(m) for _, m in surfs]
        self._frame_mix = bool(frames) and any(not np.allclose(f, frames[0], atol=1e-9) for f in frames)
        q_views = [frames[0] @ f.T for f in frames] if frames else []

        camera = None
        self._remove_gizmos()
        self._views = []
        sig = [s["vid"] for s in specs]
        if self.plotter is not None:
            if self._shown_ids == sig:            # gleiche Ansichten: Blickrichtung behalten (wie im Hauptfenster)
                camera = vtk.vtkCamera()
                camera.DeepCopy(self.plotter.renderers[0].GetActiveCamera())
            self.view_host.removeWidget(self.plotter.interactor)
            self.plotter.close()
            self.plotter.interactor.deleteLater()
            self.plotter = None
        self._shown_ids = sig
        self._path_points, self._path_actors, self._path_lines = [], [], []   # gehören zum alten Plotter
        if not surfs:
            return

        shape = _LAYOUTS[len(surfs)]
        field = self._feld(self.field_combo)
        scale = self.scale.value()

        # Schnitt: je Ansicht geschnittene Außenfläche (unverformt) + Schnittfläche (schon verformt)
        sections = None
        if self.clip_action_btn.isChecked() and surfs and not self._frame_mix:
            normal, origin = self._section_plane(surfs)
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                sections = []
                for sp_, (s, m) in zip(specs, surfs):
                    self.usage.setText(f"Schneide „{m['name']}“ …")
                    QApplication.processEvents()
                    sections.append(self._sectioned(sp_["vid"], s, m, normal, origin, scale, sp_["field"]))
            except Exception as e:      # noqa: BLE001 – Schnitt ist Zusatz, Ansicht soll trotzdem kommen
                import traceback
                traceback.print_exc()
                sections = None
                QMessageBox.warning(self, "Schnitt", f"Schnitt nicht möglich: {e}")
            finally:
                QApplication.restoreOverrideCursor()
                self.usage.setText(f"Belegt: {self.store.disk_usage() / 2**20:.1f} MB")

        def _werte(k):
            """Alle Werte der Ansicht k (Fläche, mit Schnitt: geschnittene Fläche + Schnittfläche) in ihrer Ergebnisart."""
            f_ = fields[k]
            if sections is None:
                return [np.asarray(surfs[k][0].point_data[f_])] if f_ in surfs[k][0].point_data else []
            c_, cap_ = sections[k]
            out = [np.asarray(c_.point_data[f_])] if f_ in c_.point_data else []
            if cap_ is not None and f_ in cap_.point_data:
                out.append(np.asarray(cap_.point_data[f_]))
            return out

        # Gemeinsame Skala nur, wenn alle (normalen) Ansichten dieselbe Ergebnisart zeigen; Differenzbilder haben eine
        # eigene, um 0 symmetrische Skala
        normal_k = [k for k in range(len(specs)) if not is_diff[k]]
        same_field = len({fields[k] for k in normal_k}) <= 1
        field0 = fields[normal_k[0]] if normal_k else field
        clim, clim_diff = None, {}
        if same_field and field0:
            vals = [v_ for k in normal_k for v_ in _werte(k)]
            vals = np.concatenate(vals) if vals else np.zeros(0)
            vals = vals[np.isfinite(vals)] * UN.feld_faktor(field0)       # Skala in der Anzeigeeinheit (F16)
            if self.manual_clim.isChecked():
                clim = (self.clim_min.value(), self.clim_max.value())
            elif len(vals):
                self._sync_clim_fields(float(vals.min()), float(vals.max()))
                if self.common_clim.isChecked():
                    clim = (float(vals.min()), float(vals.max()))
        for k in range(len(specs)):
            if is_diff[k]:
                dv = [v_[np.isfinite(v_)] for v_ in _werte(k)]
                m_ = float(max((np.abs(v_).max() for v_ in dv if len(v_)), default=0.0)) * UN.feld_faktor(fields[k])
                clim_diff[k] = (-m_, m_) if m_ > 0 else (-1.0, 1.0)

        # Gemeinsame Skala: Legende als eigene, schmale Zeile über die volle Breite (alle Ansichten)
        shared_legend = clim is not None and bool(field0) and same_field
        if shared_legend:
            rows, cols = shape
            self.plotter = QtInteractor(self, shape=(rows + 1, cols), groups=[(rows, np.s_[:])],
                                        row_weights=[1.0] * rows + [0.16], border=False)
        else:
            self.plotter = QtInteractor(self, shape=shape, border=False)
        self.plotter.set_background("white" if self._bg_white else "black")   # gilt für alle Ansichten
        self.view_host.addWidget(self.plotter.interactor)
        fg = self._text_color()

        first_mapper = None
        for k, (surf, meta) in enumerate(surfs):
            self.plotter.subplot(k // shape[1], k % shape[1])
            fld = fields[k]
            cmap = "coolwarm" if is_diff[k] else ("jet" if "Verschiebung" in fld else "turbo")
            clim_k = clim_diff[k] if is_diff[k] else clim
            surf = surf.copy(deep=False)                         # gleiche Variante mehrfach: eigene aktive Felder je Ansicht
            mesh = surf
            cap = None
            if sections is not None:
                mesh, cap = sections[k]
                mesh = mesh.copy(deep=False)
                cap = None if cap is None else cap.copy(deep=False)
            if scale and "Verschiebung" in mesh.point_data:
                base = mesh
                mesh = base.copy()
                mesh.points = base.points + scale * np.asarray(base.point_data["Verschiebung"])
            full = surf                                          # volle Fläche für die Vorschau beim Ziehen
            if sections is not None and scale and "Verschiebung" in surf.point_data:
                full = surf.copy()
                full.points = surf.points + scale * np.asarray(surf.point_data["Verschiebung"])
            fld_a = fld                                          # Spiegelfeld in der Anzeigeeinheit (F16; Standard: keins)
            if fld and UN.feld_art(fld) and not UN.ist_standard():
                fld_a, fak_ = UN.feld_anzeigename(fld), UN.feld_faktor(fld)
                for m_ in (mesh, cap, full):
                    if m_ is not None and fld in m_.point_data and fld_a not in m_.point_data:
                        m_.point_data[fld_a] = np.asarray(m_.point_data[fld], dtype=np.float64) * fak_
            show_bar = not shared_legend or is_diff[k]           # eigene Skala je Ansicht: eigener Farbbalken
            title = (f"Δ {fld_a}" if is_diff[k] else fld_a) + " " * k
            # PyVista legt Farbbalken mit gleichem Titel zusammen -> Titel je Ansicht eindeutig (Leerzeichen)
            act = self.plotter.add_mesh(mesh, scalars=fld_a or None, cmap=cmap, clim=clim_k, show_scalar_bar=show_bar,
                                        scalar_bar_args={"title": title, "color": fg} if show_bar else None,
                                        nan_color="lightgray")
            if first_mapper is None and not is_diff[k]:
                first_mapper = act.mapper
            cap_act = None
            if cap is not None and cap.n_cells and fld_a in cap.point_data:
                # einheitliche Normalen zur weggeschnittenen Seite (wie Hauptansicht: sonst gesprenkelte Beleuchtung)
                cap.point_data.active_normals = np.tile(-normal, (cap.n_points, 1))
                cap_act = self.plotter.add_mesh(cap, scalars=fld_a, cmap=cmap, clim=act.mapper.scalar_range,
                                                show_scalar_bar=False, nan_color="lightgray", smooth_shading=False)
            if fld_a and fld_a in full.point_data:
                full.set_active_scalars(fld_a, preference="point")   # Vorschau in derselben Ergebnisart
            markers, ext = [], None
            if self.minmax_btn.isChecked() and fld:
                # Fähnchen an der angezeigten (verformten) Fläche + Schnittfläche dieser Ansicht
                ext = find_extremes([act.mapper.GetInput()] + ([cap] if cap_act is not None else []), fld)
                h = float(meta.get("pitch") or 0.0) or 0.004 * float(np.linalg.norm(np.ptp(np.asarray(mesh.points), axis=0)))
                diag = float(np.linalg.norm(np.ptp(np.asarray(mesh.points), axis=0)))
                for a in make_markers(ext, fld, max(0.45 * h, 0.006 * diag), dark_background=not self._bg_white):
                    self.plotter.renderer.AddActor(a)
                    markers.append(a)
            if self._frame_mix and not np.allclose(q_views[k], np.eye(3), atol=1e-12):
                tr = vtk.vtkTransform()
                m4 = vtk.vtkMatrix4x4()
                for i_ in range(3):
                    for j_ in range(3):
                        m4.SetElement(i_, j_, float(q_views[k][i_, j_]))
                tr.SetMatrix(m4)
                for a_ in [act] + markers:
                    if hasattr(a_, "SetUserTransform"):
                        a_.SetUserTransform(tr)
                    else:                               # Schild (vtkCaptionActor2D): Ankerpunkt mitdrehen
                        a_.SetAttachmentPoint(*(q_views[k] @ np.array(a_.GetAttachmentPoint())))
            self._views.append({"actor": act, "cap": cap_act, "full": full, "markers": markers, "extremes": ext,
                                "ren": self.plotter.renderer, "scale": float(scale), "surf": surf,
                                "vid": specs[k]["vid"], "field": fld, "diff": is_diff[k]})
            label = meta["name"]
            if not is_diff[k] and (self.per_view.isChecked() or len({s["vid"] for s in specs}) < len(specs)):
                label += f" – {fld_a}"
            elif is_diff[k]:
                label += f": {fld_a} (Verformung von {self.store.meta(ids[0])['name']})"
            if sections is not None and meta.get("volume") is None:
                label += "  (älteres Format: ohne Schnittfläche)"
            self.plotter.add_text(label, font_size=10, color=fg)
        if shared_legend and first_mapper is not None:
            self.plotter.subplot(shape[0], 0)
            self.plotter.add_scalar_bar(title=UN.feld_anzeigename(field0), mapper=first_mapper, vertical=False, color=fg,
                                        position_x=0.2, position_y=0.12, width=0.6, height=0.62,
                                        title_font_size=16, label_font_size=14, n_labels=7, fmt="%.3g")
        n_views = len(surfs)
        if n_views > 1:   # nur die Ergebnisansichten koppeln (nicht die Legendenzeile)
            idx = [self.plotter.renderers.loc_to_index((k // shape[1], k % shape[1])) for k in range(n_views)]
            self.plotter.link_views(views=idx)
        if camera is not None:
            self.plotter.renderers[0].GetActiveCamera().DeepCopy(camera)
            for k in range(n_views):
                self.plotter.subplot(k // shape[1], k % shape[1])
                self.plotter.renderer.ResetCameraClippingRange()
        else:
            for k in range(n_views):
                self.plotter.subplot(k // shape[1], k % shape[1])
                self.plotter.reset_camera()
        if sections is not None:
            # Schnitt-Werkzeug in jeder Ansicht (gemeinsame Ebene), Größe nach dem gemeinsamen Hüllquader
            bounds = self._common_bounds(surfs)
            for k in range(n_views):
                self.plotter.subplot(k // shape[1], k % shape[1])
                gz = ClipGizmo(self.plotter, bounds, normal, origin, self._on_clip_plane_changed)
                gz.set_visible(self.clip_edit_btn.isChecked())
                self._gizmos.append(gz)
        # Stil-Objekt festhalten: sonst entfernt Python den Wrapper, VTK ruft dann ein leeres Objekt (ohne .win) auf
        self._clip_style = _ClipStyle(self)
        self.plotter.iren.style = self._clip_style   # über PyVista: bleibt auch nach Doppelklick (v4.0.0)
        self.plotter.render()
        if self._frame_mix:
            self.usage.setText("Hinweis: Die Varianten haben verschiedene Gitterausrichtung – Ansicht im Rahmen der "
                               "ersten Variante, Komponenten im Modellsystem; Schnitt und Pfad nicht möglich.")

    # ------------------------------------------------------------------------------------------ Farbskala anklicken
    def _scalar_bar_hit(self, x, y):
        """True, wenn die Bildschirmposition (Pixel) auf einer Farbskala liegt (gemeinsame Legende oder je Ansicht)."""
        if self.plotter is None:
            return False
        for ren in self.plotter.renderers:
            acts = ren.GetActors2D()
            acts.InitTraversal()
            for _ in range(acts.GetNumberOfItems()):
                a = acts.GetNextActor2D()
                if a is None or not a.IsA("vtkScalarBarActor") or not a.GetVisibility():
                    continue
                x0, y0 = a.GetPositionCoordinate().GetComputedDisplayValue(ren)
                x1, y1 = a.GetPosition2Coordinate().GetComputedDisplayValue(ren)
                if min(x0, x1) - 5 <= x <= max(x0, x1) + 5 and min(y0, y1) - 5 <= y <= max(y0, y1) + 5:
                    return True
        return False

    def edit_color_range(self, vmin=None, vmax=None):
        """Farbskala von Hand setzen (Dialog oder direkt mit Werten): „Manuelle Skala“ an, Min/Max übernehmen."""
        if vmin is None or vmax is None:
            from PySide6.QtWidgets import QFormLayout, QDialogButtonBox
            dlg = QDialog(self)
            dlg.setWindowTitle("Farbskala")
            lay = QFormLayout(dlg)
            e_min, e_max = QDoubleSpinBox(), QDoubleSpinBox()
            for e, v in ((e_min, self.clim_min.value()), (e_max, self.clim_max.value())):
                e.setRange(-1e12, 1e12); e.setDecimals(4); e.setValue(v)
            lay.addRow("Minimum:", e_min)
            lay.addRow("Maximum:", e_max)
            auto = QPushButton("Automatisch (Datenbereich)")
            lay.addRow(auto)
            bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
            lay.addRow(bb)
            res = {"auto": False}
            auto.clicked.connect(lambda *_: (res.update(auto=True), dlg.accept()))
            if dlg.exec() != QDialog.Accepted:
                return False
            if res["auto"]:
                self.manual_clim.setChecked(False)
                return True
            vmin, vmax = e_min.value(), e_max.value()
        if vmax <= vmin:
            self.usage.setText("Farbskala: Maximum muss größer als Minimum sein.")
            return False
        for sb, v in ((self.clim_min, vmin), (self.clim_max, vmax)):
            sb.blockSignals(True); sb.setValue(float(v)); sb.blockSignals(False)
        if self.manual_clim.isChecked():
            self.refresh_views()
        else:
            self.manual_clim.setChecked(True)               # zeichnet neu
        return True

    # ------------------------------------------------------------------------------------------ Pfad
    def _on_path_toggled(self, on):
        self._clear_path_markers()
        if on and self._frame_mix:
            self.usage.setText("Pfad nicht möglich: die Varianten haben verschiedene Gitterausrichtung.")
            self.path_btn.blockSignals(True)
            self.path_btn.setChecked(False)
            self.path_btn.blockSignals(False)
            return
        if on:
            self.usage.setText("Pfad: Anfangspunkt per Rechtsklick auf eine Ansicht wählen.")

    def _gespeicherte_pfade_laden(self):
        """Liste der im Hauptfenster gespeicherten Pfade (`pfade` des Projekts) in die Auswahl übernehmen."""
        c = self.pfad_gespeichert_combo
        c.blockSignals(True)
        c.clear()
        pf = list(getattr(self.parent(), "pfade", None) or [])
        c.addItem("Gespeicherter Pfad …" if pf else "(keine gespeicherten Pfade)", -1)
        for i, p_ in enumerate(pf):
            c.addItem(str(p_.get("name", f"Pfad {i + 1}")), i)
        c.setEnabled(bool(pf))
        c.blockSignals(False)

    def _gespeicherten_pfad_waehlen(self, *_):
        i = self.pfad_gespeichert_combo.currentData()
        pf = list(getattr(self.parent(), "pfade", None) or [])
        if i is None or i < 0 or i >= len(pf):
            return
        if self._frame_mix:
            self.usage.setText("Pfad nicht möglich: die Varianten haben verschiedene Gitterausrichtung.")
            return
        p_ = pf[i]
        k = self.path_mode_combo.findData(p_.get("art", "gerade"))
        if k >= 0:
            self.path_mode_combo.setCurrentIndex(k)
        self.path_btn.blockSignals(True)
        self.path_btn.setChecked(True)
        self.path_btn.blockSignals(False)
        self.pfad_zeigen(p_["p0"], p_["p1"])

    def pfad_zeigen(self, p0, p1):
        """Pfad von p0 nach p1 (unverformte Lage) in allen Ansichten zeichnen und das Diagramm zeigen."""
        self._clear_path_markers()
        self._path_points = [np.asarray(p0, dtype=np.float64)[:3], np.asarray(p1, dtype=np.float64)[:3]]
        if not self._views:
            return
        b = self._common_bounds([(v["full"], None) for v in self._views])
        r = 0.006 * float(np.linalg.norm(b[1::2] - b[0::2]))
        for v in self._views:
            for q in self._path_points:
                mp = vtk.vtkPolyDataMapper()
                mp.SetInputData(pv.Sphere(radius=r, center=q))
                a = vtk.vtkActor()
                a.SetMapper(mp)
                a.GetProperty().SetColor(1.0, 0.8, 0.0)
                a.PickableOff()
                v["ren"].AddActor(a)
                self._path_actors.append((v["ren"], a))
        try:
            self._path_sp = self._surface_path(self._views[0], self._path_points[0], self._path_points[1])
        except Exception as e:                           # noqa: BLE001
            self._path_sp = None
            self.usage.setText(f"Pfad über die Oberfläche nicht möglich ({e}) – gerade Strecke.")
        self._draw_path_lines(self._path_points[0], self._path_points[1])
        try:
            self.show_path(self._path_points[0], self._path_points[1])
        except Exception as e:                           # noqa: BLE001
            import traceback
            traceback.print_exc()
            self.usage.setText(f"Pfadauswertung nicht möglich ({e})")

    def _clear_path_markers(self):
        self._path_points = []
        if self.plotter is not None:
            for ren, a in self._path_actors + self._path_lines:
                ren.RemoveActor(a)
            self.plotter.render()
        self._path_actors = []
        self._path_lines = []

    def _undeformed_point(self, view, point):
        """Gewählter Punkt der (um scale verformt) angezeigten Fläche → Lage im unverformten Bauteil: Punkt minus
        scale · Verschiebung am nächsten Flächenpunkt (exakt bei scale 0)."""
        if not view["scale"]:
            return point
        best = None
        for m in [view["actor"].mapper.GetInput()] + ([view["cap"].mapper.GetInput()] if view["cap"] is not None else []):
            mesh = pv.wrap(m)
            if mesh.n_points == 0 or "Verschiebung" not in mesh.point_data:
                continue
            d2 = np.einsum("ij,ij->i", mesh.points - point, mesh.points - point)
            i = int(np.argmin(d2))
            if best is None or d2[i] < best[0]:
                best = (float(d2[i]), np.asarray(mesh.point_data["Verschiebung"][i], dtype=np.float64))
        return point if best is None else point - view["scale"] * best[1]

    def _path_pick(self, ren, point):
        view = next((v for v in self._views if v["ren"] is ren), None)
        if view is None:
            return
        if len(self._path_points) >= 2:
            self._clear_path_markers()
        self._path_points.append(self._undeformed_point(view, point))
        b = self._common_bounds([(v["full"], None) for v in self._views])
        r = 0.006 * float(np.linalg.norm(b[1::2] - b[0::2]))
        for v in self._views:                                   # Markierung in jeder Ansicht
            mp = vtk.vtkPolyDataMapper()
            mp.SetInputData(pv.Sphere(radius=r, center=point))
            a = vtk.vtkActor()
            a.SetMapper(mp)
            a.GetProperty().SetColor(1.0, 0.8, 0.0)
            a.PickableOff()
            v["ren"].AddActor(a)
            self._path_actors.append((v["ren"], a))
        self.plotter.render()
        if len(self._path_points) == 2:
            try:
                self._path_sp = self._surface_path(view, self._path_points[0], self._path_points[1])
            except Exception as e:                       # noqa: BLE001 – z. B. Punkte auf getrennten Teilen
                self._path_sp = None
                self.usage.setText(f"Pfad über die Oberfläche nicht möglich ({e}) – gerade Strecke.")
            self._draw_path_lines(self._path_points[0], self._path_points[1])
            try:
                self.show_path(self._path_points[0], self._path_points[1])
            except Exception as e:                       # noqa: BLE001
                import traceback
                traceback.print_exc()
                self.usage.setText(f"Pfadauswertung nicht möglich ({e})")
            self._pfad_im_projekt_speichern()
        else:
            self.usage.setText("Pfad: Endpunkt per Rechtsklick wählen.")

    def _pfad_im_projekt_speichern(self):
        """UI3 (ER1-Rest c): ein im Vergleichsfenster gewählter Pfad kommt in die Pfadliste des Projekts (wie im Hauptfenster) –
        er wird mit dem Projekt gespeichert und steht in der Auswahl „Gespeicherter Pfad …“. Gleiche Endpunkte nicht doppelt."""
        haupt = self.parent()
        if haupt is None or not hasattr(haupt, "pfad_speichern") or len(self._path_points) != 2:
            return
        try:
            p0, p1 = (np.asarray(q, dtype=np.float64)[:3] for q in self._path_points)
            for pf in getattr(haupt, "pfade", None) or []:
                if np.allclose(pf["p0"], p0, atol=1e-6) and np.allclose(pf["p1"], p1, atol=1e-6):
                    return
            haupt.pfad_speichern(p0, p1, self.path_mode_combo.currentData() or "gerade")
            self._gespeicherte_pfade_laden()
            self.usage.setText(self.usage.text() + "  (Pfad im Projekt gespeichert)")
        except Exception as e:                           # noqa: BLE001 – Speichern ist Zusatz
            print(f"Pfad nicht im Projekt gespeichert: {e}")

    def _cap_mesh(self, v):
        """Schnittfläche einer Ansicht (verformt, mit Feldern) oder None – nur bei aktivem Schnitt."""
        if not self.clip_action_btn.isChecked() or v.get("cap") is None:
            return None
        m = pv.wrap(v["cap"].mapper.GetInput())
        return m if m.n_cells and m.n_points else None

    def _view_projector(self, v):
        """Projektor auf die unverformte Fläche einer Ansicht (zwischengespeichert in der Ansicht). Bei aktivem Schnitt
        ist das die Schnittfläche der Ansicht (ab v4.2.17, wie im Hauptfenster), sonst die Ergebnisfläche."""
        cap = self._cap_mesh(v)
        key = "_proj_cap" if cap is not None else "_proj"
        if v.get(key) is None:
            if cap is not None:
                X = np.asarray(cap.points, dtype=np.float64)
                if v["scale"] and "Verschiebung" in cap.point_data:       # Schnittfläche ist schon um scale·u verformt
                    X = X - v["scale"] * np.asarray(cap.point_data["Verschiebung"], dtype=np.float64)
                v[key] = SurfaceProjector(X, _triangles(cap))
            else:
                surf = v["surf"]
                v[key] = SurfaceProjector(np.asarray(surf.points, dtype=np.float64), _triangles(surf))
        return v[key]

    def _surface_path(self, view, p0, p1):
        """Pfad entlang der (unverformten) Fläche der angeklickten Ansicht – bei aktivem Schnitt entlang der
        Schnittfläche (ab v4.2.17), sonst der Oberfläche (ab v3.16.0, wie Hauptfenster)."""
        proj = self._view_projector(view)
        return make_path(proj.X, proj.tri, p0, p1, mode=self.path_mode_combo.currentData() or "gerade",
                         n=PATH_SAMPLES, projector=proj)

    def _on_view_surface(self, v, pts):
        """Pfadpunkte auf die Fläche einer Ansicht projizieren → (Dreiecke, Zelle, Gewichte)."""
        proj = self._view_projector(v)
        _, cell, bary = proj.project(pts)
        return proj.tri, cell, bary

    def _view_fields_mesh(self, v):
        """Netz mit den Feldern der Ansicht für Pfadwerte außerhalb der Ansatzfunktionen: Schnittfläche oder Fläche."""
        cap = self._cap_mesh(v)
        return cap if cap is not None else v["surf"]

    def _draw_path_lines(self, p0, p1):
        """Pfad als rote Linie in jeder Ansicht (immer sichtbar, auch durch das Material), in deren Verformung;
        ab v3.16.0 entlang der Oberfläche, ab v4.2.17 bei aktivem Schnitt entlang der Schnittfläche."""
        sp = getattr(self, "_path_sp", None)
        q = sp.points if sp is not None else path_points(p0, p1, PATH_SAMPLES)[1]
        for v in self._views:
            vid = v["vid"]
            pts = np.asarray(q, dtype=np.float64)
            if sp is not None and v.get("surf") is not None:
                try:
                    cap = self._cap_mesh(v)
                    tri, cell, bary = self._on_view_surface(v, pts)
                    if cap is not None:                   # Schnittfläche: Punkte liegen schon in der verformten Lage
                        X = np.asarray(cap.points, dtype=np.float64)
                    else:
                        surf = v["surf"]
                        X = np.asarray(surf.points, dtype=np.float64)
                        if v["scale"] and "Verschiebung" in surf.point_data:
                            X = X + v["scale"] * np.asarray(surf.point_data["Verschiebung"], dtype=np.float64)
                    pts = np.einsum("ijk,ij->ik", X[tri[cell]], bary)
                except Exception:                         # noqa: BLE001 – Linie wie bisher
                    sp_ok = False
                else:
                    sp_ok = True
            else:
                sp_ok = False
            if v["scale"] and not sp_ok:
                _, meta = self._get(vid)
                vol = meta.get("volume")
                if vol is not None:
                    try:
                        # „Verschiebung“ des Netzes steht wie die Geometrie im Rahmen der Variante – die Linie liegt
                        # ebenfalls im Rahmen, deshalb keine Drehung ins Modellsystem (geprüft mit gedrehter Variante,
                        # tests/test_grid_frame.py)
                        vol._ensure(["Verschiebung"])
                        if "Verschiebung" in vol.grid.point_data:
                            u = vol.mapper.interpolate(pts, {"u": np.asarray(vol.grid.point_data["Verschiebung"])})["u"]
                            pts = pts + v["scale"] * np.nan_to_num(np.asarray(u, dtype=np.float64).reshape(-1, 3))
                    except Exception:                     # noqa: BLE001 – Linie unverformt, Diagramm geht trotzdem
                        pass
            coord = vtk.vtkCoordinate()
            coord.SetCoordinateSystemToWorld()
            m2 = vtk.vtkPolyDataMapper2D()
            m2.SetInputData(pv.lines_from_points(pts))
            m2.SetTransformCoordinate(coord)
            a = vtk.vtkActor2D()
            a.SetMapper(m2)
            a.GetProperty().SetColor(1.0, 0.1, 0.1)
            a.GetProperty().SetLineWidth(3)
            a.PickableOff()
            v["ren"].AddActor(a)
            self._path_lines.append((v["ren"], a))
        self.plotter.render()

    def path_values(self, p0, p1, field=None, n=PATH_SAMPLES, sp=None):
        """Werte der Ergebnisart entlang p0 → p1 (unverformt) je angezeigter Ansicht, mit den FE-Ansatzfunktionen
        ihres Voxelnetzes. sp (SurfacePath, ab v3.16.0): Pfad entlang der Oberfläche (bei aktivem Schnitt der
        Schnittfläche) statt gerader Strecke; wo die Ansatzfunktionen dort nichts liefern, gilt der Wert der angezeigten
        Fläche. Ohne `field` gilt je Ansicht deren eigene Ergebnisart (Ergebnisart je Ansicht, Differenzbild). Komponenten
        (Verschiebung X…, Spannung XX…) werden im Modellsystem geliefert wie die angezeigte Fläche (ab v4.2.17; bei
        gedrehtem Gitter vorher im Rahmen). Rückgabe (Weg in mm, [(Name, Werte)], Hinweise); außerhalb des Materials NaN."""
        s_, q = (sp.s, sp.points) if sp is not None else path_points(p0, p1, n)
        series, notes, flds = [], [], []
        entries = [(v["vid"], v["field"] if field is None or v.get("diff") else field, v) for v in self._views]
        for vid, fld, view in entries:
            _, meta = self._get(vid)
            vol = meta.get("volume")
            if vol is None:
                notes.append(f"{meta['name']}: älteres Format ohne Knotenfeld – kein Pfad")
                continue
            if view.get("diff") and field is not None and field != view["field"]:
                notes.append(f"{meta['name']}: nur für {view['field']} vorhanden")
                continue
            vol._ensure([fld])
            if fld not in vol.grid.point_data:
                notes.append(f"{meta['name']}: {fld} liegt nicht als Knotenfeld vor")
                continue
            grid = vol._model_grid(fld)                    # Komponenten im Modellsystem, Rest = Rahmennetz
            v = np.asarray(vol.mapper.interpolate(q, {"v": np.asarray(grid.point_data[fld])})["v"], dtype=np.float64)
            fm = self._view_fields_mesh(view) if (sp is not None and view.get("surf") is not None) else None
            if fm is not None and fld in fm.point_data and not np.all(np.isfinite(v)):
                tri, cell, bary = self._on_view_surface(view, q)
                fv = np.asarray(fm.point_data[fld], dtype=np.float64)
                bad = ~np.isfinite(v)
                v[bad] = np.einsum("ij,ij->i", fv[tri[cell[bad]]], bary[bad])
            series.append((meta["name"], v))
            flds.append(fld)
        if len(set(flds)) > 1 or len({n_ for n_, _ in series}) < len(series):     # Ergebnisart in die Bezeichnung
            series = [(f"{n_} · {f_}", v_) for (n_, v_), f_ in zip(series, flds)]
        self._path_fields = flds
        return s_, series, notes

    def show_path(self, p0, p1, field=None):
        sp = getattr(self, "_path_sp", None)
        s_, series, notes = self.path_values(p0, p1, field, sp=sp)
        flds = list(getattr(self, "_path_fields", []))
        title = flds[0] if len(set(flds)) == 1 else ("mehrere Ergebnisarten" if flds else
                                                      (field or self._feld(self.field_combo)))
        pts = None if sp is None else sp.points
        if self._path_dialog is not None:
            self._path_dialog.close()
        self._path_dialog = show_path_chart(self, s_, series, title, np.asarray(p0), np.asarray(p1), notes, pts=pts)
        self._path_last = (s_, series, title, np.asarray(p0), np.asarray(p1), pts)
        self.usage.setText(f"Pfad: {len(series)} Kurven im Diagramm. Nächster Rechtsklick beginnt einen neuen Pfad.")
        return self._path_dialog

    def closeEvent(self, event):
        if self._path_dialog is not None:
            self._path_dialog.close()
        self._remove_gizmos()
        if self.plotter is not None:
            self.plotter.close()
        self._cache.clear()
        self._sec_cache.clear()
        try:                                                # SP1 (N10): geteilte Geometrien der Varianten freigeben
            from src.postprocessing import result_snapshot as _rs
            _rs._GRID_CACHE.clear()
        except Exception:                                   # noqa: BLE001 – Aufräumen darf das Schließen nie stören
            pass
        tmp = getattr(self, "temp_ordner", None)           # SP1 (N11): Vergleich ohne Ablage im Projekt → Ordner weg
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        super().closeEvent(event)


# ----------------------------------------------------------------------------------------------------------------
# Vergleich Rapid ↔ Exact (PR8, Doku 51 § 11.3)
# ----------------------------------------------------------------------------------------------------------------
class SchnellPraeziseVergleich(QDialog):
    """Gleiche Größe an gleichen Stellen: Ergebnis der Rapid-Rechnung (Voxel) und der Exact-Rechnung (Tet10) auf der
    Oberfläche des Exact-Netzes, als Rapid-, Exact- oder Differenzbild (Exact − Rapid, Farbskala symmetrisch um 0),
    dazu die Tabelle der größten Abweichungen, eine Sonde an einem Punkt und ein Pfad durch das Bauteil.

    gegenueber: `praezise_auswertung.Gegenueberstellung`; schnell_werte(punkte, name) → Rapid-Wert im Material an
    beliebigen Punkten (Modellsystem, NaN außerhalb) oder None; R: Gitterrahmen (Anzeigepunkt = R · Modellpunkt)."""

    def __init__(self, parent, gegenueber, schnell_werte=None, R=None, style_sheet=None, bg_white=False):
        super().__init__(parent)
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QLineEdit, QRadioButton
        self.setWindowTitle("Vergleich Rapid ↔ Exact")
        self.setWindowFlag(Qt.Tool, True)
        if style_sheet:
            self.setStyleSheet(style_sheet.replace("QMainWindow", "QDialog"))
        self.resize(1100, 720)
        self.g = gegenueber
        self._schnell_werte = schnell_werte
        self.R = np.eye(3) if R is None else np.asarray(R, float)
        self._cache = {}
        self._path_dialog = None
        self._Item = QTableWidgetItem
        lay = QHBoxLayout(self)
        links = QVBoxLayout()
        lay.addLayout(links, 5)
        kopf = QHBoxLayout()
        kopf.addWidget(QLabel("Größe:"))
        self.field_combo = QComboBox()
        self.field_combo.addItems(self.g.groessen())
        kopf.addWidget(self.field_combo, 1)
        self.modus = {}
        for key, text in (("schnell", "Rapid"), ("praezise", "Exact"), ("differenz", "Differenz (Exact − Rapid)")):
            rb = QRadioButton(text)
            self.modus[key] = rb
            kopf.addWidget(rb)
        self.modus["differenz"].setChecked(True)
        links.addLayout(kopf)
        self.plotter = QtInteractor(self)
        self.plotter.set_background("white" if bg_white else "black")
        links.addWidget(self.plotter.interactor, 1)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        links.addWidget(self.info)
        rechts = QVBoxLayout()
        lay.addLayout(rechts, 4)
        rechts.addWidget(QLabel("Größte Abweichungen (Exact − Rapid):"))
        self.tabelle = QTableWidget(0, 5)
        self.tabelle.setHorizontalHeaderLabels(["Stelle", "Rapid", "Exact", "Differenz", "rel. [%]"])
        self.tabelle.horizontalHeader().setStretchLastSection(True)
        self.tabelle.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabelle.setSelectionBehavior(QTableWidget.SelectRows)
        rechts.addWidget(self.tabelle, 2)
        rechts.addWidget(QLabel("Sonde und Pfad (Modellkoordinaten, mm):"))
        self.p_felder = []
        for name in ("Punkt", "Pfad bis"):
            z = QHBoxLayout()
            z.addWidget(QLabel(name + ":"))
            e3 = [QLineEdit() for _ in range(3)]
            for e in e3:
                e.setMaximumWidth(80)
                z.addWidget(e)
            self.p_felder.append(e3)
            rechts.addLayout(z)
        zeile = QHBoxLayout()
        self.sonde_btn = QPushButton("Werte am Punkt")
        self.pfad_btn = QPushButton("Pfad zeigen")
        self.csv_btn = QPushButton("Tabelle als CSV …")
        self.ganz_btn = QPushButton("Ganze Ansicht")
        for b in (self.sonde_btn, self.pfad_btn, self.csv_btn, self.ganz_btn):
            zeile.addWidget(b)
        self.ganz_btn.clicked.connect(lambda *_: self.ganze_ansicht())
        rechts.addLayout(zeile)
        self.sonde_label = QLabel("")
        self.sonde_label.setWordWrap(True)
        rechts.addWidget(self.sonde_label)
        self.field_combo.currentIndexChanged.connect(lambda *_: self._neu())
        for rb in self.modus.values():
            rb.toggled.connect(lambda *_: self._zeigen())
        self.tabelle.cellClicked.connect(lambda r, c: self._zu_zeile(r))
        self.sonde_btn.clicked.connect(lambda *_: self.sonde())
        self.pfad_btn.clicked.connect(lambda *_: self.pfad_zeigen())
        self.csv_btn.clicked.connect(lambda *_: self.tabelle_csv())
        self._neu()
        self._setze_punkt(1, self._standard_pfadende())

    # ------------------------------------------------------------------ Daten
    def _standard_pfadende(self):
        """Pfadende, das vom Punkt aus ganz im Material liegt: der entfernteste Randknoten, dessen Strecke zum Punkt in
        sieben Stichproben im Netz bleibt (sonst der Schwerpunkt der Randknoten)."""
        from src.postprocessing import praezise_auswertung as PA
        try:
            p0 = self._punkt(0)
            d = np.linalg.norm(self.g.punkte - p0, axis=1)
            kand = np.argsort(-d)[:600:4]                    # 150 entfernte Randknoten, gleichmäßig über die Entfernung verteilt
            t = np.linspace(0.05, 0.95, 7)[None, :, None]
            P = (p0[None, None, :] + t * (self.g.punkte[kand] - p0)[:, None, :]).reshape(-1, 3)
            w = PA.werte_praezise(self.g.erg, P, self._feld(), self.g.lastfall, self.g.schritt).reshape(len(kand), 7)
            gut = np.where(np.isfinite(w).all(axis=1))[0]
            if len(gut):
                return self.g.punkte[kand[gut[0]]]               # der entfernteste mit durchgehend Material
        except Exception:                                    # noqa: BLE001 – nur ein Vorschlag
            pass
        return self.g.punkte.mean(axis=0)

    def _feld(self):
        return self.field_combo.currentText()

    def ergebnis(self):
        name = self._feld()
        if name not in self._cache:
            self._cache[name] = self.g.ergebnis(name)
        return self._cache[name]

    def _setze_punkt(self, i, p):
        for e, v in zip(self.p_felder[i], p):
            e.setText(f"{float(v):.4g}")

    def _punkt(self, i):
        return np.array([float(e.text().replace(",", ".")) for e in self.p_felder[i]])

    def _neu(self):
        """Neue Größe gewählt: Tabelle füllen, Bild neu."""
        if not self._feld():
            return
        v = self.ergebnis()
        from src.postprocessing.praezise_auswertung import vergleich_tabelle
        zeilen = vergleich_tabelle(v)
        f = UN.feld_faktor(self._feld())
        self.tabelle.setRowCount(len(zeilen))
        for r, (titel, s, p, d, rel) in enumerate(zeilen):
            titel = titel.replace("Abweichung ", "Abw. ").replace(" bei (", " (").replace(") mm", ")")
            for c, t in enumerate((titel, f"{s * f:.5g}", f"{p * f:.5g}", f"{d * f:+.4g}", f"{rel:+.2f}")):
                it = self._Item(t)
                it.setTextAlignment(int(Qt.AlignLeft if c == 0 else Qt.AlignRight) | int(Qt.AlignVCenter))
                self.tabelle.setItem(r, c, it)
        for c in range(5):
            self.tabelle.resizeColumnToContents(c)
        if v.get("spitzen"):
            self._setze_punkt(0, v["spitzen"][0]["punkt"])
        einh = UN.feld_einheit(self._feld())
        self.info.setText(f"{v['n']} Randknoten des Exact-Netzes · Rapid-Wert = gewichteter Mittelwert der drei nächsten "
                          f"Punkte der Rapid-Ergebnisfläche (größter Abstand {self.g.abstand_max * UN.faktor('L'):.3g} "
                          f"{UN.einheit('L')}) · Streuung der Differenz (RMS) {v.get('rms_relativ', float('nan')):.2f} % des "
                          f"größten Exact-Werts {('(' + einh + ')') if einh else ''}")
        self._zeigen()

    def _zu_zeile(self, r):
        v = self.ergebnis()
        n_max = sum(1 for k in ("max_schnell", "min_schnell") if k in v)
        i = r - n_max
        if 0 <= i < len(v.get("spitzen", [])):
            self._setze_punkt(0, v["spitzen"][i]["punkt"])
            self.zoom_auf(v["spitzen"][i]["punkt"])
            self.sonde()

    # ------------------------------------------------------------------ Bild
    def _flaeche(self):
        """Oberfläche des Exact-Netzes (Anzeigelage, Gitterrahmen); die Felder kommen in `_zeigen` dazu."""
        if "_flaeche" not in self._cache:
            from src.postprocessing import praezise_auswertung as PA
            g = PA.gitter(self.g.erg, self.g.lastfall, self.g.schritt, mit_teil=False)
            g.point_data.clear()
            g.points = np.asarray(g.points) @ self.R.T
            self._cache["_flaeche"] = g
        return self._cache["_flaeche"]

    def _zeigen(self):
        if not self._feld():
            return
        v = self.ergebnis()
        g = self._flaeche()
        arr = {}
        for key in ("schnell", "praezise", "differenz"):
            a = np.full(g.n_points, np.nan)
            a[self.g.knoten] = v[key]
            arr[key] = a
        key = next(k for k, rb in self.modus.items() if rb.isChecked())
        fak = UN.feld_faktor(self._feld())
        name = {"schnell": "Rapid", "praezise": "Exact", "differenz": "Differenz"}[key]
        sk = f"{name}: {UN.feld_anzeigename(self._feld())}"
        g.point_data.clear()
        g.point_data[sk] = arr[key] * fak
        surf = g.extract_surface(nonlinear_subdivision=1)
        self.plotter.clear()
        if key == "differenz":
            lim = float(np.nanmax(np.abs(arr["differenz"]))) * abs(fak) or 1.0
            kw = dict(cmap="coolwarm", clim=(-lim, lim))
        else:                                                  # gemeinsame Skala für Rapid und Exact
            alle = np.concatenate([arr["schnell"][self.g.knoten], arr["praezise"][self.g.knoten]]) * fak
            kw = dict(cmap="turbo", clim=(float(np.nanmin(alle)), float(np.nanmax(alle))))
        neu_ = not self._cache.get("_kamera")
        self.plotter.add_mesh(surf, scalars=sk, smooth_shading=True, nan_color="#808080", show_scalar_bar=True,
                              scalar_bar_args={"title": sk, "fmt": "%.4g"}, reset_camera=neu_, **kw)
        if neu_:                                               # erste Ansicht: Umgebung der größten Abweichung, danach bleibt die Kamera
            self._cache["_kamera"] = True
            if v.get("spitzen"):
                self.zoom_auf(v["spitzen"][0]["punkt"])
        self.plotter.render()

    def zoom_auf(self, punkt_modell, anteil=0.10):
        """Kamera auf die Umgebung eines Punkts (Modellkoordinaten; Halbbreite = `anteil` der Modelldiagonale)."""
        c = self.R @ np.asarray(punkt_modell, float)
        diag = float(np.linalg.norm(self.g.punkte.max(axis=0) - self.g.punkte.min(axis=0)))
        r = max(anteil * diag, 1e-6)
        self.plotter.reset_camera(bounds=[c[0] - r, c[0] + r, c[1] - r, c[1] + r, c[2] - r, c[2] + r])

    def ganze_ansicht(self):
        self.plotter.reset_camera()
        self.plotter.render()

    # ------------------------------------------------------------------ Sonde, Pfad, CSV
    def sonde(self):
        """Werte beider Rechnungen am eingetragenen Punkt (Rapid: Voxelfeld, Exact: Tet10-Formfunktionen)."""
        from src.postprocessing import praezise_auswertung as PA
        p = self._punkt(0)[None, :]
        name = self._feld()
        pz = float(PA.werte_praezise(self.g.erg, p, name, self.g.lastfall, self.g.schritt)[0])
        sz = float("nan")
        if self._schnell_werte is not None:
            sz = float(np.asarray(self._schnell_werte(p, name))[0])
        f, e = UN.feld_faktor(name), UN.feld_einheit(name)
        self.sonde_label.setText(f"{UN.feld_anzeigename(name)}: Rapid {sz * f:.5g} · Exact {pz * f:.5g} {e}"
                                 + (f" · Differenz {100 * (pz - sz) / pz:+.2f} %" if np.isfinite(sz) and pz else ""))
        return sz, pz

    def pfad_werte(self, n=200):
        """(Weg, Rapid, Exact) entlang der Strecke Punkt → Pfad bis; außerhalb des Materials NaN."""
        from src.postprocessing import praezise_auswertung as PA
        s, P = path_points(self._punkt(0), self._punkt(1), n)
        name = self._feld()
        pz = PA.werte_praezise(self.g.erg, P, name, self.g.lastfall, self.g.schritt)
        sz = np.asarray(self._schnell_werte(P, name), float) if self._schnell_werte is not None else np.full(len(P), np.nan)
        return s, sz, pz

    def pfad_zeigen(self):
        s, sz, pz = self.pfad_werte()
        if self._path_dialog is not None:
            self._path_dialog.close()
        self._path_dialog = show_path_chart(self, s, [("Rapid", sz), ("Exact", pz)], self._feld(), self._punkt(0),
                                            self._punkt(1), notes=["Beide Kurven aus den Ansatzfunktionen der jeweiligen "
                                                                   "Rechnung (Voxel trilinear, Tet10 quadratisch)."])
        return self._path_dialog

    def tabelle_csv(self, pfad=None):
        import csv
        if pfad is None:
            pfad, _ = QFileDialog.getSaveFileName(self, "Vergleich als CSV", "vergleich_schnell_praezise.csv", "CSV (*.csv)")
            if not pfad:
                return None
        v = self.ergebnis()
        f = UN.feld_faktor(self._feld())
        from src.postprocessing.praezise_auswertung import vergleich_tabelle
        with open(pfad, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow([f"# {UN.feld_anzeigename(self._feld())} ({UN.feld_einheit(self._feld())})", "Rapid", "Exact",
                        "Differenz", "relativ [%]"])
            for t, s, p, d, rel in vergleich_tabelle(v):
                w.writerow([t, f"{s * f:.6g}", f"{p * f:.6g}", f"{d * f:.6g}", f"{rel:.4g}"])
        return pfad

    def closeEvent(self, event):
        if self._path_dialog is not None:
            self._path_dialog.close()
        if self.plotter is not None:
            self.plotter.close()
        super().closeEvent(event)


class NebeneinanderAnsicht(QDialog):
    """Voxel- (Rapid) und Tet-Ergebnis (Exact) nebeneinander (UA4, U41): zwei Ansichten mit verbundener Kamera
    (Drehen, Zoomen, Verschieben wirkt auf beide) und gemeinsamer Farbskala – dieselbe Größe, derselbe Wertebereich.
    `flaechen`: [(Titel, pv.PolyData in der angezeigten Lage mit den Feldern als Punktdaten), …] (genau zwei)."""

    def __init__(self, parent, flaechen, name="Spannung Von-Mises (MPa)", style_sheet=None, bg_white=False):
        super().__init__(parent)
        self.setWindowTitle("Voxel und Tet nebeneinander")
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        if style_sheet:
            self.setStyleSheet(style_sheet)
        self.resize(1400, 760)
        self._flaechen = [(t, m) for t, m in flaechen]
        self._bg = "white" if bg_white else "black"
        self._neu_zeichnen_ok = False
        lay = QVBoxLayout(self)
        oben = QHBoxLayout()
        oben.addWidget(QLabel("Größe:"))
        self.feld_combo = QComboBox()
        namen = None
        for _, m in self._flaechen:
            n_ = {k for k in m.point_data.keys() if not k.startswith("_") and np.asarray(m.point_data[k]).ndim == 1}
            namen = n_ if namen is None else namen & n_
        for n_ in sorted(namen or []):
            self.feld_combo.addItem(n_)
        i = self.feld_combo.findText(name)
        self.feld_combo.setCurrentIndex(max(0, i))
        self.feld_combo.currentIndexChanged.connect(lambda *_: self._zeichnen())
        oben.addWidget(self.feld_combo, 1)
        self.hinweis = QLabel("Gemeinsame Farbskala; die Kamera ist verbunden.")
        oben.addWidget(self.hinweis)
        lay.addLayout(oben)
        self.plotter = QtInteractor(self, shape=(1, 2), border=False)
        lay.addWidget(self.plotter.interactor, 1)
        self._zeichnen(erstes=True)

    def _zeichnen(self, erstes=False):
        name = self.feld_combo.currentText()
        if not name:
            return
        werte = [np.asarray(m.point_data[name], float) for _, m in self._flaechen]
        werte = [w[np.isfinite(w)] for w in werte]
        lo = min(float(w.min()) for w in werte if w.size)
        hi = max(float(w.max()) for w in werte if w.size)
        if hi - lo < 1e-12:
            hi = lo + 1.0
        self.clim = (lo, hi)
        cmap = "jet" if "Verschiebung" in name else "turbo"
        for k, (titel, m) in enumerate(self._flaechen):
            self.plotter.subplot(0, k)
            self.plotter.clear()
            self.plotter.set_background(self._bg)
            self.plotter.add_mesh(m, scalars=name, cmap=cmap, clim=self.clim, smooth_shading=True,
                                  interpolate_before_map=True, show_scalar_bar=True,
                                  scalar_bar_args={"title": f"{titel}: {name}", "vertical": False,
                                                   "color": "black" if self._bg == "white" else "white"})
            self.plotter.add_text(titel, position="upper_left", font_size=11,
                                  color="black" if self._bg == "white" else "white")
        if erstes:
            self.plotter.link_views()
            self.plotter.subplot(0, 0)
            self.plotter.view_isometric()
        self.plotter.render()

    def closeEvent(self, event):
        try:
            self.plotter.close()
        except Exception:                                            # noqa: BLE001 – Fenster wird ohnehin geschlossen
            pass
        super().closeEvent(event)
