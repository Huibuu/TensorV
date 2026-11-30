import sys
import os
if __name__ == '__main__':
    # N5: Protokoll vor allen schweren Imports, damit auch ein Startfehler (fehlendes Modul, Syntaxfehler) in der
    # Protokolldatei und (ohne Konsole, pythonw) in einem Fehlerdialog erscheint. Nur beim Programmstart, nicht beim
    # Import durch die Tests.
    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from src import protokoll
    protokoll.einrichten()
    # Startbild (Anwenderwunsch): erscheint sofort, solange die schweren Module (PyVista, Warp, CAD-Kern) laden
    from PySide6.QtCore import Qt as _Qt
    from PySide6.QtGui import QPixmap as _QPixmap
    from PySide6.QtWidgets import QApplication as _QApp, QSplashScreen as _QSplash
    _app = _QApp.instance() or _QApp(sys.argv)
    _bild = _QPixmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "tensorv_logo.png"))
    _splash = _QSplash(_bild.scaled(420, 420, _Qt.KeepAspectRatio, _Qt.SmoothTransformation), _Qt.WindowStaysOnTopHint)
    _splash.show()
    _splash.showMessage("TensorV startet …", _Qt.AlignBottom | _Qt.AlignHCenter, _Qt.white)
    _app.processEvents()
from src import qt_lizenz                       # LZ3: Qt-Module, die es frei nur unter GPL gibt, nie laden (QtPy lädt sonst
qt_lizenz.sperren()                             # Qt Data Visualization von selbst mit); vor pyvistaqt/QtPy
from PySide6.QtWidgets import (
    QScrollArea, QGroupBox, QFrame, QHeaderView, QSplitter,
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTreeView, QDockWidget, QToolBar, QStatusBar, QFileDialog, QSpinBox, QLabel, QMessageBox, QSlider, QFormLayout, QDialog, QComboBox, QLineEdit, QDialogButtonBox, QCheckBox, QDoubleSpinBox, QTabWidget, QPushButton, QListWidget, QMenu, QToolButton
)
from PySide6.QtGui import QAction, QIcon, QStandardItemModel, QStandardItem
from PySide6.QtCore import Qt, QTimer
import vtk
from pyvistaqt import QtInteractor
import pyvista as pv
import numpy as np

# Füge src zum Python Path hinzu, damit wir das Modul importieren können
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.geometry.importer import load_step_parts, face_to_polydata, bauteil_farbe, add_part_actors, anzeige_netz
from src.geometry import grid_frame as GF
from src.ui.input_check import parse_number
from src import units as UN                     # F16: Einheitensystem der Oberfläche (intern immer mm, N, MPa)
from src.bc_arten import Art, BCArtFehler, TEXTE as ART_TEXTE, art_aus_text, art_von_bc   # A1/M1: feste Kennung bc["art"] (Doku 11 „Kennungen“)
from src.geometry.voxelizer import create_voxel_mesh
from src.physics.contact import (TYPE_LABELS as CONTACT_TYPE_LABELS, BONDED, NO_SEPARATION, FRICTIONLESS, FRICTIONAL,
                                 DEFAULT_CLOSE_GAP, detect_contact_pairs, default_search_distance, kontakte_mit_flaechen,
                                 ZWISCHEN_TEILE, ZWISCHEN_TEILE_FEIN)
# N3/A3: Hilfsfunktionen und Teile des Hauptfensters (wörtlich aus diesem Modul verschoben; die Namen bleiben hier verfügbar)
from src.fenster.hilfen import (MATERIAL_UNITS, face_hash, flaechen_toleranzen, flaechen_abstand, parse_face_hash,   # noqa: F401
                                EXTRA_BC_KEYS, _anz_zahl, _VEKTOR_PRAEFIX, _art_oder_none, bc_display_text, bc_art,
                                bc_anzeige, _WerteListe, bc_tree_label,
                                CONTACT_TYPES, CONTACT_HELP, contact_label, FORCE_ART, FORCE_TYPES, FORCE_VECTOR_IDX,   # noqa: F401
                                FORCE_FERNLAST_IDX, FORCE_POINT_LIKE_IDX, FORCE_POINT_IDX, FORCE_EDGE_IDX,
                                SUPPORT_TYPES, SUPPORT_LEGACY_SUBTYPES, SUPPORT_CYL_IDX, SUPPORT_BED_IDX, SUPPORT_FERNPUNKT_IDX,
                                SUPPORT_TOOLTIPS, CYL_LOCK_DEFAULT, MATERIAL_DB, apply_support_tooltips,
                                ue, _eingabe_text, typ_anzeigename, fuelle_typ_combo, bc_tooltip, fernpunkt_kurztext)
from src.fenster.projekt_io import ProjektIOMixin
from src.fenster.reiter import ReiterMixin
from src.fenster.pruefliste import PruefMixin
from src.fenster.ansicht_verlauf import AnsichtVerlaufMixin
from src.fenster.anzeige_einstellungen import AnzeigeEinstellungenMixin
from src.fenster.modellbaum import ModellbaumMixin
from src.fenster.lastfaelle import LastfaelleMixin
from src.fenster.lastschritte import LastschritteMixin
from src.fenster.einheiten import EinheitenMixin
from src.fenster.randbedingungen import RandbedingungenMixin
from src.fenster.bedienfenster_verwaltung import BedienfensterMixin
from src.fenster.ansicht_fenster import AnsichtFensterMixin
from src.fenster.waerme import WaermeMixin
from src.fenster.bauteile import BauteileMixin
from src.fenster.ergebnis import (ErgebnisMixin, EXTRA_NODAL_FIELDS, CONTACT_RESULT_NAMES, UNCERTAINTY_WARNING,   # noqa: F401
                                  _is_uncertainty, bar_title, SAFETY_NAME, UTIL_NAME, SAFETY_NAMES, SAFETY_CAP,
                                  CONTACT_STATUS_NAME, CONTACT_STATUS_COLORS, CONTACT_STATUS_LABELS, WARNING_COLOR,
                                  WARNING_HIGHLIGHT_COLOR, ROTATION_NAME)
from src.fenster.auswertung import AuswertungMixin
from src.fenster.messreihe_ui import MessreiheMixin
from src.fenster.auswahl import AuswahlMixin
from src.fenster.rueckgaengig import RueckgaengigMixin
from src.fenster.topologie import TopologieMixin
from src.fenster.konvergenz_dialog import KonvergenzMixin
from src.fenster.submodell import (SubmodellMixin, SUBMODEL_HALF_RADII, SUBMODEL_VOXELS_PER_RADIUS,   # noqa: F401
                                   SUBMODEL_MAX_RESOLUTION)
from src.fenster.geometrie import GeometrieMixin, RESOLUTION_PRESETS, _BEWEGUNG_VEKTOR   # noqa: F401
from src.fenster.praezise import PraeziseMixin
from src.fenster.praezise_ergebnis import PraeziseErgebnisMixin
from src.fenster.ergebnis_ansicht import ErgebnisAnsichtMixin
from src.fenster.lagerfenster import LagerfensterMixin
from src.fenster.materialstudie import MaterialstudieMixin            # MS2: Werkstoff je Lastfall

from src.materials import bibliothek, festigkeit as werkstoff_festigkeit, standard_werkstoff

# Zeilen im Auswertungsbaum, die zu einem Ergebnis gehören (Daten-Schlüssel); das Voxelnetz bleibt stehen
ERGEBNIS_ZEILEN = ("resources", "section_forces", "contact_result", "strength_result", "support_reaction", "result_warnings")



LIGHT_QSS = """QToolTip {
    background-color: #fcfcfc;
    color: #202020;
    border: 1px solid #0078d4;
    padding: 6px 8px;
    font-size: 13px;
}
QMainWindow {
    background-color: #f5f5f5;
    color: #333333;
}
QWidget {
    background-color: #f5f5f5;
    color: #333333;
    font-family: 'Segoe UI', Inter, sans-serif;
    font-size: 14px;
}
QDockWidget {
    background-color: #ffffff;
    border: 1px solid #cccccc;
}
QDockWidget::title {
    background: #e0e0e0;
    padding-left: 10px;
    padding-top: 4px;
}
QPushButton {
    background-color: #e0e0e0;
    border: 1px solid #bbbbbb;
    border-radius: 4px;
    padding: 6px 12px;
    color: #333333;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #d0d0d0;
    border: 1px solid #999999;
}
QPushButton:pressed {
    background-color: #c0c0c0;
}
QPushButton#PrimaryButton {
    background-color: #007acc;
    border: 1px solid #005a9e;
    color: white;
}
QPushButton#PrimaryButton:hover {
    background-color: #005a9e;
}
QPushButton#SuccessButton {
    background-color: #238636;
    border: 1px solid #1a6428;
    color: white;
}
QPushButton#SuccessButton:hover {
    background-color: #2ea043;
}
QPushButton#WarningButton {
    background-color: #d73a49;
    border: 1px solid #b31d28;
    color: white;
}
QPushButton#WarningButton:hover {
    background-color: #cb2431;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    color: #333333;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #007acc;
}
QTreeView, QListWidget {
    background-color: #ffffff;
    border: 1px solid #cccccc;
    color: #333333;
}
QTreeView::item { min-height: 24px; }
QTreeView::item:selected, QListWidget::item:selected {
    background-color: #007acc;
    color: white;
}
QHeaderView::section {
    background-color: #e0e0e0;
    padding: 4px;
    border: 1px solid #cccccc;
    color: #333333;
}
"""

DARK_QSS = """QToolTip {
    background-color: #2b2b2e;
    color: #f0f0f0;
    border: 1px solid #007acc;
    padding: 6px 8px;
    font-size: 13px;
}
QMainWindow {
    background-color: #1e1e1e;
    color: #ffffff;
}
QWidget {
    background-color: #1e1e1e;
    color: #e0e0e0;
    font-family: 'Segoe UI', Inter, sans-serif;
    font-size: 14px;
}
QDockWidget {
    background-color: #252526;
    border: 1px solid #333333;
    titlebar-close-icon: url(close.png);
    titlebar-normal-icon: url(float.png);
}
QDockWidget::title {
    background: #333333;
    padding-left: 10px;
    padding-top: 4px;
}
QPushButton {
    background-color: #3a3a3a;
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 6px 12px;
    color: #ffffff;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #4a4a4a;
    border: 1px solid #777777;
}
QPushButton:pressed {
    background-color: #2a2a2a;
}
QPushButton#PrimaryButton {
    background-color: #007acc;
    border: 1px solid #005a9e;
    color: white;
}
QPushButton#PrimaryButton:hover {
    background-color: #005a9e;
}
QPushButton#SuccessButton {
    background-color: #238636;
    border: 1px solid #1a6428;
    color: white;
    font-weight: bold;
}
QPushButton#SuccessButton:hover {
    background-color: #2ea043;
}
QPushButton#WarningButton {
    background-color: #d73a49;
    border: 1px solid #b31d28;
    color: white;
}
QPushButton#WarningButton:hover {
    background-color: #cb2431;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #2d2d2d;
    border: 1px solid #444444;
    border-radius: 4px;
    padding: 4px;
    color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #007acc;
}
QTreeView {
    background-color: #252526;
    border: 1px solid #333333;
    alternate-background-color: #2d2d2d;
}
QTreeView::item { min-height: 24px; }
QTreeView::item:selected {
    background-color: #094771;
    color: white;
}
QTabWidget::pane {
    border: 1px solid #333333;
    background: #1e1e1e;
}
QTabBar::tab {
    background: #2d2d2d;
    border: 1px solid #333333;
    border-bottom-color: #1e1e1e;
    min-width: 120px;
    padding: 8px 12px;
    color: #999999;
}
QTabBar::tab:selected {
    background: #1e1e1e;
    color: #ffffff;
    border-top: 2px solid #007acc;
}
QTabBar::tab:hover {
    background: #333333;
}
QStatusBar {
    background: #007acc;
    color: white;
}
QSplitter::handle {
    background-color: #333333;
    width: 2px;
}"""

# Obere Leiste (Ribbon, Schrittleiste) – gleiche Farben wie die bisherige Leiste (Theme bleibt), ab v3.8.0
_RIBBON_QSS = """
QWidget#TopBarHost { border-bottom: 1px solid %(line)s; background-color: %(bg)s; }
QFrame#AkzentLinie { background-color: %(top)s; border: none; }
QWidget#TopBar, QWidget#RibbonGroup, QWidget#StepBar { background-color: %(bg)s; }
QLabel, QCheckBox { color: %(fg)s; }
QLabel#RibbonCaption { color: %(dim)s; font-size: 11px; font-weight: normal; padding-top: 1px; }
QLabel#Estimate { color: %(dim)s; font-size: 11px; font-weight: normal; }
QToolButton { color: %(fg)s; font-size: 12px; font-weight: normal; padding: 2px 6px; border: 1px solid transparent;
              border-radius: 4px; background: transparent; }
QToolButton:hover { background-color: %(hover)s; border: 1px solid %(line)s; }
QToolButton:checked { background-color: %(checked)s; border: 1px solid %(accent)s; }
QToolButton:disabled { color: %(dim)s; }
QToolButton:checked:disabled { background: transparent; border: 1px solid transparent; }
QToolButton#RibbonPrimary { background-color: %(primary)s; color: white; font-weight: bold; }
QToolButton#RibbonSuccess { background-color: %(success)s; color: white; font-weight: bold; }
QToolButton#RibbonPrimary:hover, QToolButton#RibbonSuccess:hover { border: 1px solid white; }
QToolButton::menu-button { border: none; width: 12px; }
QFrame#VLine { background-color: %(line)s; max-width: 1px; margin: 4px 2px; }
QPushButton#Step { color: %(dim)s; background: transparent; border: none; border-bottom: 3px solid transparent;
                   padding: 6px 12px; font-size: 13px; font-weight: normal; }
QPushButton#Step[state="done"] { color: %(done)s; }
QPushButton#Step[state="current"] { color: %(fg)s; font-weight: bold; }
QPushButton#Step:hover { color: %(fg)s; background: %(hover)s; }
QPushButton#Step[aktiv="true"] { color: %(fg)s; font-weight: bold; border-bottom: 3px solid %(accent)s; }
QWidget#StepBar:focus { border: none; }
QLabel#StepInfo { color: %(dim)s; font-size: 12px; padding-left: 4px; }
QPushButton#Modus { background: transparent; border: 1px solid %(line)s; padding: 4px 14px; color: %(fg)s; }
QPushButton#Modus:checked { background: %(accent)s; color: white; font-weight: bold; border: 1px solid %(accent)s; }
QPushButton#Modus:disabled { color: %(dim)s; }
QPushButton#Modus:checked:disabled { color: white; }
"""
_RIBBON_FARBEN_LIGHT = dict(bg="#e4e4e4", line="#c8c8c8", fg="#333333", dim="#707070", hover="#d6d6d6",
                           checked="#cfe3f5", accent="#0078d4", primary="#0078d4", success="#107c10",
                           done="#107c10", top="transparent")
_RIBBON_FARBEN_DARK = dict(bg="#252526", line="#555555", fg="#ffffff", dim="#a0a0a0", hover="#3a3a3c",
                           checked="#0e3a5c", accent="#007acc", primary="#007acc", success="#238636",
                           done="#3fb950", top="transparent")
RIBBON_QSS_LIGHT = _RIBBON_QSS % _RIBBON_FARBEN_LIGHT
RIBBON_QSS_DARK = _RIBBON_QSS % _RIBBON_FARBEN_DARK

# Modus „Exact“ (PR7 schaltet ihn frei): Violett statt Blau an Reiter-Unterstrich, Modus-Schalter, Hauptknöpfen und einer
# 3 px Linie oben – dezent, aber auf einen Blick zu erkennen; der dunkle Hintergrund bleibt. (Vorschlag, Anwender)
AKZENT_PRAEZISE = {"dunkel": "#8b5cf6", "hell": "#7c3aed"}


def ribbon_qss(dunkel, modus="schnell"):
    """Stylesheet des Bandes für Theme und Rechenmodus (Rapid: blauer Akzent wie bisher, Exact: Violett)."""
    if modus != "praezise":
        return RIBBON_QSS_DARK if dunkel else RIBBON_QSS_LIGHT
    farben = dict(_RIBBON_FARBEN_DARK if dunkel else _RIBBON_FARBEN_LIGHT)
    akz = AKZENT_PRAEZISE["dunkel" if dunkel else "hell"]
    farben.update(accent=akz, primary=akz, checked="#2d1f52" if dunkel else "#e3d9fb", top=akz)
    return _RIBBON_QSS % farben


class _KeinErgebnis(Exception):
    """MS1: an der Messstelle liegt kein Ergebnis (Meldung steht schon in der Statuszeile)."""


TITEL_ABSTAND = chr(10) + " "            # UI3: Zeilenumbruch + Leerzeichen am Skalentitel hebt ihn über die Zahlen (waagrechte Skala)


class MainWindow(AnsichtVerlaufMixin, AnzeigeEinstellungenMixin, PruefMixin, ReiterMixin, ModellbaumMixin, ProjektIOMixin, LastfaelleMixin, LastschritteMixin, EinheitenMixin, RandbedingungenMixin, BedienfensterMixin, AnsichtFensterMixin, WaermeMixin, BauteileMixin, ErgebnisMixin,
                 AuswertungMixin, AuswahlMixin, RueckgaengigMixin, TopologieMixin, SubmodellMixin, KonvergenzMixin, GeometrieMixin,
                 PraeziseMixin, ErgebnisAnsichtMixin, LagerfensterMixin, PraeziseErgebnisMixin, MessreiheMixin, MaterialstudieMixin,
                 QMainWindow):
    # UI1 (T02): Projektname in der Fensterüberschrift – jede Zuweisung von project_file zieht den Titel nach
    @property
    def project_file(self):
        return self.__dict__.get("_project_file")

    @project_file.setter
    def project_file(self, wert):
        self._project_file = wert
        self._titel_aktualisieren()

    def _titel_aktualisieren(self):
        """„<Projekt> – TensorV[*]“ (Exact: „… – TensorV – Exact (Tetraeder)[*]“); ohne Datei „Unbenannt“."""
        if self.project_file:
            pf = os.path.abspath(self.project_file)
            name = os.path.splitext(os.path.basename(pf))[0]
            if os.path.basename(pf) == "aufbau.json":
                name = os.path.basename(os.path.dirname(pf)) + " (Variante)"
        else:
            name = getattr(self, "_titel_name_var", None) or "Unbenannt"
        exact = getattr(self, "modus", "schnell") == "praezise"
        self.setWindowTitle(f"{name} – TensorV{' – Exact (Tetraeder)' if exact else ''}[*]")

    def __init__(self):
        super().__init__()
        from src.ui import dialog_hoehe                    # UI2 (N33): Dialoge nie höher als der Bildschirm
        dialog_hoehe.installiere()
        self.setWindowTitle("Unbenannt – TensorV[*]")
        self.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "data", "tensorv.ico")))
        self.resize(1200, 800)
        
        # Data models
        self.setup_model = QStandardItemModel()
        self.setup_model.setHorizontalHeaderLabels(["Setup"])
        self.setup_model.itemChanged.connect(self.on_item_changed)
        
        self.eval_model = QStandardItemModel()
        self.eval_model.setHorizontalHeaderLabels(["Ergebnisse"])
        self.eval_model.itemChanged.connect(self.on_item_changed)
        
        self.cad_parts = [] # Speichert alle importierten Bauteile
        self.actors = {} # Speichert PyVista Actors als Listen für Sichtbarkeits-Toggle
        self.clip_plane = vtk.vtkPlane() # Globale Schnittebene
        self.clip_plane.SetNormal(1, 0, 0)
        self.clip_plane.SetOrigin(0, 0, 0)
        
        self.selected_faces = [] # Liste der aktuell ausgewählten B-Rep Faces
        self.selected_actors = [] # Visualisierung der Auswahl
        
        self.bcs = [] # Liste der zugewiesenen Randbedingungen
        self.bezugstemperatur = 23.0   # °C, spannungsfreier Zustand (TM1, Doku 60); Standard wie inp_schreiben.T_STANDARD
        self.part_t0 = {}              # Anfangstemperatur je Bauteil-Index in °C (fehlt = Bezugstemperatur, TM1)
        self.part_quelle = {}          # Wärmequelle je Bauteil-Index in mW (fehlt = keine, TM6)
        self.part_halten = {}          # WB1 (N71): Bauteil-Index → °C, ganzes Bauteil stationär auf dieser Temperatur
        self.luft = None               # Standard-Konvektion an Luft (TW1, N17): None = Standard (an, 7,5 W/(m²·K), Bezugstemperatur)
        self.material = standard_werkstoff()   # Standard Baustahl S235JR mit Wärmewerten (TW1/N15), E und Re in MPa (UA3: Re wie im Dialog vorbelegt, sonst keine Sicherheit/Auslastung)
        self.pitch = None # Kantenlänge der Voxel
        self.computed_results = None   # EL1: vorher erst nach „Neu“/Laden gesetzt; der Moduswechsel im frischen Fenster warf einen AttributeError
        self.cad_path = None # Absoluter Pfad zum CAD Modell
        self.project_file = None # Pfad der Projekt-JSON im Projektordner
        self.contacts = []        # Kontaktdefinitionen zwischen Bauteilen (physics/contact.py)
        self.part_materials = {}  # Werkstoff je Bauteil-Index (fehlt = self.material)
        self.part_colors = {}     # vom Nutzer gewählte Farbe je Bauteil-Index (fehlt = automatische Farbe, V2b)
        self.cad_dateien = []     # je Import eine Datei (Baugruppe aus mehreren STEP-Dateien)
        self._bc_counter = 0      # fortlaufender Zähler für eindeutige Randbedingungs-Schlüssel (H6)
        self._results_stale = False   # Ergebnis passt nicht mehr zum Modell (H3/U1)
        self._ru_init()               # Rückgängig/Wiederholen des Modellzustands (U1, fenster/rueckgaengig.py)
        self._praezise_init()         # Exact-Modus (PR7, fenster/praezise.py)

        self.setup_ui()
        self.is_dark = False
        self._theme_wechseln()  # Standard: Darkmode mit schwarzem 3D-Hintergrund
        if self._theme_gespeichert() == "hell":          # UB2 (N157): gewähltes Hell-Theme beim Start wieder anwenden
            self._theme_wechseln()

    def setup_ui(self):
        from PySide6.QtWidgets import QStackedWidget, QGridLayout, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QSlider, QComboBox, QCheckBox, QSpinBox, QLineEdit, QGroupBox, QFormLayout, QTreeView, QListWidget, QDockWidget, QTabWidget, QDoubleSpinBox, QFrame, QSizePolicy, QButtonGroup
        from PySide6.QtCore import Qt
        from pyvistaqt import QtInteractor
        self._reiter = 0                                # sichtbarer Reiter 0…6 (fenster/reiter.py), Dock-Seite 0 für 0…4, 1 für 5…6
        self.modus = "schnell"                          # Rechenmodus „schnell“ | „praezise“ (PR7)
        
        # --- CENTRAL WIDGET ---
        self.plotter = QtInteractor(self)
        # Bis zum CAD-Import: Trackball ohne Zoom mit der rechten Taste (rechte Taste nur zum Wählen; Rad zoomt).
        # Über PyVista gesetzt, damit dessen Doppelklick-Prüfung (Diagramme) nicht den Standardstil zurückholt (v4.0.0)
        _st = vtk.vtkInteractorStyleTrackballCamera()
        _st.AddObserver("RightButtonPressEvent", lambda *_: None)
        _st.AddObserver("RightButtonReleaseEvent", lambda *_: None)
        self.plotter.iren.style = _st
        self.central_stack = QStackedWidget(self)
        # Die 3D-Ansicht meldet sonst ihre aktuelle Größe als Mindestgröße (nach dem Laden 1656 × 984): das Fenster wuchs über den
        # Bildschirm hinaus und bei jedem Reiterwechsel/Rechnen weiter (Nutzerbefund 27.10.). Größe soll vom Fenster kommen.
        self.plotter.interactor.setMinimumSize(200, 150)
        self.plotter.interactor.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.central_stack.addWidget(self.plotter.interactor)
        from src.ui.startseite import StartSeite          # U12: Startseite, solange kein Modell geladen ist
        self.start_seite = StartSeite(self)
        self.start_seite.importieren.connect(lambda: self.on_import_cad())
        self.start_seite.oeffnen.connect(lambda: self.on_load_project())
        self.start_seite.projekt.connect(lambda p: self.projekt_oeffnen_fragen(p))
        self.central_stack.addWidget(self.start_seite)
        # Gelbes Band „Ergebnis veraltet“ über der 3D-Ansicht (H3/U1)
        self.stale_band = QLabel("⚠ Ergebnis veraltet – Modell, Werkstoff, Randbedingung oder Kontakt wurden nach der "
                                 "Rechnung geändert. Bitte neu rechnen.")
        self.stale_band.setObjectName("StaleBand")
        self.stale_band.setStyleSheet("QLabel#StaleBand { background:#fbc02d; color:#000000; padding:6px 10px; "
                                      "font-weight:bold; }")
        self.stale_band.setWordWrap(True)
        self.stale_band.hide()
        _central = QWidget(self)
        _cl = QVBoxLayout(_central)
        _cl.setContentsMargins(0, 0, 0, 0)
        _cl.setSpacing(0)
        _cl.addWidget(self.stale_band)
        _cl.addWidget(self.central_stack, 1)
        self._central_layout = _cl                     # UA1: Fortschrittsfeld der Exact-Rechnung unter der 3D-Ansicht
        self.setCentralWidget(_central)
        
        self.grid_frame = self._default_grid_frame()   # Gitterausrichtung F21 (Doku 20): Rechenrahmen R am Projekt
        self._cam_R = np.eye(3)                        # Rahmen, mit dem die Kamera zurzeit gedreht ist
        self._axes_actor = None
        self._install_axes_widget()
        self._set_plot_background(False)
        
        # --- OBERE LEISTE (ab v3.8.0: Ribbon mit Icons, Gruppen je Tab, Schrittleiste – dokumentation/34_ui.md) ---
        from PySide6.QtWidgets import QMenu, QWidgetAction, QToolButton
        from PySide6.QtGui import QKeySequence, QShortcut
        from src.ui.ribbon import Ribbon, RibbonGroup, StepBar, tool_button, hover_open_menu, STEPS as _STEPS
        self.ribbon = rb = Ribbon()

        # Kopfzeile (v5): Schnellzugriff | Reiterleiste | Prüfmeldung | Modus Rapid/Exact | Einstellungen | Hilfe.
        # Die Reiter 1…7 ersetzen Schrittleiste und Dock-Reiter; das Band darunter zeigt nur die Gruppen des Reiters.
        schnell = []                                    # Schnellzugriff: nur Symbol, Tooltip mit Kürzel
        self.new_btn = tool_button("new", "Neues Projekt", "Leeres Projekt beginnen", shortcut="Ctrl+N", nur_symbol=True)
        self.new_btn.clicked.connect(lambda *_: self.on_new_project_fragen())
        self.recent_menu = QMenu(self)
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self.load_btn = tool_button("open", "Projekt öffnen", "Gespeichertes Projekt laden – Pfeil: zuletzt geöffnete Projekte",
                                    shortcut="Ctrl+O", popup=self.recent_menu, nur_symbol=True)
        self.load_btn.clicked.connect(lambda *_: self.on_load_project())
        self.save_btn = tool_button("save", "Projekt speichern", "Projektordner mit Modellkopie speichern (die Ergebnisse "
                                    "bleiben erhalten)", shortcut="Ctrl+S", nur_symbol=True)
        self.save_btn.clicked.connect(lambda *_: self.on_save_project(direkt=True))
        self.save_menu = QMenu(self)                   # Pfeil am Knopf: „Speichern unter …“ (Strg+Umschalt+S) fragt immer nach dem Ziel
        self.save_unter_action = self.save_menu.addAction("Speichern unter …	Strg+Umschalt+S", lambda: self.on_save_project())
        self.save_btn.setMenu(self.save_menu)
        self.save_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self._save_unter_kuerzel = QShortcut(QKeySequence("Ctrl+Shift+S"), self)
        self._save_unter_kuerzel.activated.connect(lambda: self.on_save_project())
        # Rückgängig / Wiederholen (U1): Klick = ein Schritt, Pfeil = Verlauf mit Beschriftungen (mehrere Schritte)
        self.undo_menu = QMenu(self)
        self.undo_menu.aboutToShow.connect(lambda: self._ru_menue_fuellen(self.undo_menu, self._ru_undo, self.ru_rueckgaengig))
        self.undo_btn = tool_button("undo", "Rückgängig", "Letzte Änderung am Modell zurücknehmen (Randbedingungen, Kontakte, "
                                    "Werkstoffe, Schwerkraft, Lastfälle, Bauteile)\n– Pfeil: Verlauf", popup=self.undo_menu,
                                    nur_symbol=True)
        self.undo_btn.clicked.connect(lambda *_: self.ru_rueckgaengig())
        self.redo_menu = QMenu(self)
        self.redo_menu.aboutToShow.connect(lambda: self._ru_menue_fuellen(self.redo_menu, self._ru_redo, self.ru_wiederholen))
        self.redo_btn = tool_button("redo", "Wiederholen", "Zurückgenommene Änderung wiederherstellen\n– Pfeil: Verlauf",
                                    popup=self.redo_menu, nur_symbol=True)
        self.redo_btn.clicked.connect(lambda *_: self.ru_wiederholen())
        self.undo_btn.setEnabled(False)
        self.redo_btn.setEnabled(False)
        schnell = [self.new_btn, self.load_btn, self.save_btn, self.undo_btn, self.redo_btn]

        # ---------------------------------------------------------------- Reiter 1: Geometrie
        g = RibbonGroup("Modell")
        self.import_btn = g.add(tool_button("import", "CAD\nimportieren", "STEP-Datei laden (Baugruppen: je Bauteil).\n"
                                            "STL/OBJ: Flächen werden erkannt und als STEP gespeichert.",
                                            shortcut="Ctrl+I"))
        self.import_btn.clicked.connect(lambda *_: self.on_import_cad(None))
        self.swap_btn = g.add(tool_button("swap", "Modell\naustauschen",
                                          "Neue STEP-Version laden und Randbedingungen automatisch übertragen –\n"
                                          "wenn das Bauteil überarbeitet wurde. Unklare Fälle werden zur Prüfung vorgelegt."))
        self.swap_btn.clicked.connect(lambda *_: self.on_swap_model(None))
        self.geo_edit_btn = g.add(tool_button("geometry", "Geometrie\nanpassen",
                                              "Kleine Änderungen am CAD-Modell: aufdicken/abtragen, Bohrung verschieben,\n"
                                              "Durchmesser ändern, Flächen löschen, Radien hinzufügen, Offset.\n"
                                              "Randbedingungen werden mitgeführt."))
        self.geo_edit_btn.clicked.connect(lambda *_: self.on_edit_geometry())
        # UI1 (T07): STEP-Ausgabe auch hier (gleiche Funktion wie „Modell (STEP)“ im Reiter Bericht)
        self.export_step_geo_btn = g.add(tool_button("export", "Modell\n(STEP)", "Das aktuelle Modell als STEP-Datei (CAD) ausgeben –\n"
                                                     "z. B. als neue Version nach „Geometrie anpassen“"))
        self.export_step_geo_btn.clicked.connect(lambda *_: self.on_export_step())
        self.w_model = QWidget()                    # früher Behälter von Austauschen/Geometrie (Kompatibilität)
        rb.add_group(g, tabs=(0,))

        # ---------------------------------------------------------------- Reiter 2: Werkstoffe & Kontakte
        g = RibbonGroup("Werkstoff")
        self.material_btn = g.add(tool_button("material", "Werkstoff\nwählen",
                                              "Werkstoff (E-Modul, Querdehnzahl, Dichte, Streckgrenze Re) für alle\n"
                                              "Bauteile oder je Bauteil – vor dem Rechnen nötig."))
        self.material_btn.clicked.connect(lambda *_: self.on_material(None))
        self.bezug_btn = g.add(tool_button("thermo", self._bezug_text(), "Bezugstemperatur: die Temperatur, bei der das Bauteil\n"
                                           "spannungsfrei ist (Standard 23 °C). Wärmedehnung und Temperaturanalyse\n"
                                           "beziehen sich darauf."))
        self.bezug_btn.clicked.connect(lambda *_: self.on_bezugstemperatur_band())
        rb.add_group(g, tabs=(1,))

        g = RibbonGroup("Kontakte")
        self.contact_detect_btn = g.add(tool_button("detect", "Kontakte\nerkennen", "Berührende Bauteile einer Baugruppe\n"
                                                    "automatisch als Verbund-Kontakt anlegen – nur bei mehreren Bauteilen."))
        self.contact_detect_btn.clicked.connect(lambda *_: self.on_detect_contacts_band())
        self.contact_btn = g.add(tool_button("contact", "Kontakt\nanlegen", "Flächen zweier Bauteile gewählt (Strg + Klick):\n"
                                             "Kontakt zwischen diesen Bauteilen anlegen. Nichts gewählt: alle erkennen."))
        self.contact_btn.clicked.connect(lambda *_: self.on_add_contact())
        self.contact_del_btn = g.add(tool_button("delete", "Kontakt\nlöschen", "Im Modellbaum gewählten Kontakt löschen –\n"
                                                 "die Bauteile sind dort dann nicht mehr verbunden."))
        self.contact_del_btn.clicked.connect(lambda *_: self.on_delete_contact_band())
        rb.add_group(g, tabs=(1,))

        # ---------------------------------------------------------------- Reiter 3: Lasten & Lager
        g = RibbonGroup("Randbedingungen")
        self.force_btn = g.add(tool_button("force", "Last", "Last auf die gewählten Flächen: Kraft, Druck, Moment,\n"
                                           "Verschiebung, Schraubenvorspannung. Fläche vorher mit Rechtsklick wählen."))
        self.support_btn = g.add(tool_button("support", "Lager", "Gewählte Flächen lagern: fest, gleitend/Symmetrie, Zylinder,\n"
                                             "gebettet, Fernpunkt/Gelenk. Fläche vorher mit Rechtsklick wählen."))
        self.gravity_btn = g.add(tool_button("gravity", "Schwerkraft", "Eigengewicht des ganzen Modells – ohne Flächenwahl.\n"
                                             "Richtung und Betrag im Eigenschaftsfeld (Standard 9,81 m/s² nach −Z)."))
        for b, f in ((self.force_btn, self.on_apply_force), (self.support_btn, self.on_apply_support),
                     (self.gravity_btn, self.on_add_gravity)):
            b.clicked.connect(lambda _=False, f=f: f())
        self.delete_bc_btn = g.add(tool_button("delete", "Löschen", "Im Modellbaum gewählte Randbedingung löschen",
                                               shortcut=None))
        self.delete_bc_btn.setToolTip("<b>Löschen</b><br>Im Modellbaum gewählte Randbedingung löschen<br>Tastenkürzel: Entf (im Baum)")
        self.delete_bc_btn.clicked.connect(lambda *_: self.on_delete_bc())
        rb.add_group(g, tabs=(2,))

        g = RibbonGroup("Wärme")
        # TB2 (N16/N55/N60, Entscheid): EIN Ort für Wärme-Eingaben – das Fenster „Wärme definieren“ (Wirkt auf: Fläche oder
        # ganzes Bauteil) und der Knopf „Umgebung (Luft)“ für die Standard-Konvektion. Die Bezugstemperatur steht nur im Band
        # „Werkstoff“ (Reiter 2), die frühere Menü-Liste und der Knopf „Temperatur“ im Werkstoff-Band entfallen.
        self.waerme_btn = g.add(tool_button("thermo", "Wärme\ndefinieren",
                                            "Wärme eingeben (ein Fenster): auf einer Fläche – Temperatur halten, Konvektion, Heizleistung,\n"
                                            "Wärmestrom, Strahlung – oder im ganzen Bauteil – Wärmequelle, Temperaturänderung ΔT.\n"
                                            "Fläche vorher mit Rechtsklick wählen, für ein Bauteil im Modellbaum anklicken."))
        self.waerme_btn.clicked.connect(lambda *_: self.on_apply_waerme())
        self.waerme_luft_btn = g.add(tool_button("thermo", "Umgebung\n(Luft)",
                                                 "Standard-Wärmeabgabe an Luft: jede Wärmerechnung gibt über freie Flächen Wärme an Luft ab.\n"
                                                 "Wärmeübergang und Lufttemperatur ändern oder ausschalten (wärmedicht)."))
        self.waerme_luft_btn.clicked.connect(lambda *_: self.on_luft_oeffnen())
        self.waerme_btns = [self.waerme_btn]                  # Tutorial: der Knopf „Wärme definieren“
        rb.add_group(g, tabs=(2,))

        g = RibbonGroup("Lastfälle")
        # Lastfälle als Spalten im Modellbaum (v3.15.1): Lager Kästchen, Lasten Wert (0 = aus)
        self.add_case_btn = g.add(tool_button("new", "Lastfall\nhinzufügen", "Spalte für einen weiteren Lastfall im Modellbaum\n"
                                              "anhängen (Lager an, Lasten 0)"))
        self.add_case_btn.clicked.connect(lambda *_: self.add_load_case_column())
        self.del_case_btn = g.add(tool_button("delete", "Lastfall\nentfernen", "Letzte Lastfall-Spalte entfernen"))
        self.del_case_btn.clicked.connect(lambda *_: self.on_remove_load_case_click())   # U134: mit Rückfrage
        # MS2 (N156): Materialstudie – Werkstoff je Lastfall (Tabelle) und Lastfall-Kopien je Werkstoff
        self.lf_werkstoff_btn = g.add(tool_button("material", "Werkstoff je\nLastfall",
                                                  "Je Lastfall und Bauteil einen anderen Werkstoff als im Reiter Werkstoffe\n"
                                                  "wählen (Standard: wie Grundwerkstoff)"))
        self.lf_werkstoff_btn.clicked.connect(lambda *_: self.werkstoff_je_lastfall_dialog())
        self.materialstudie_anlegen_btn = g.add(tool_button("compare", "Material-\nstudie …",
                                                            "Denselben Lastfall mit mehreren Werkstoffen rechnen: je Werkstoff\n"
                                                            "eine Kopie des Lastfalls (z. B. „LF 1 – PA6“), danach Vergleichstabelle"))
        self.materialstudie_anlegen_btn.clicked.connect(lambda *_: self.materialstudie_dialog())
        self.schritte_btn = g.add(tool_button("recent", "Last-\nschritte", "Lasten und Schraubenvorspannung auf Lastschritte\n"
                                              "verteilen (z. B. erst Anziehen, dann Betriebslast). Ohne Eingabe: Schraube\n"
                                              "Schritt 1, Lasten im letzten Schritt."))     # Lastschritte (L3, Doku 48)
        self.schritte_btn.clicked.connect(lambda *_: self.on_lastschritte())
        self._ansicht_leiste_bauen(g)                       # UA9: Liste „Lastfall · Schritt“ + Weiter-Knopf, Lastpfeile folgen
        rb.add_group(g, tabs=(2,))

        # ---------------------------------------------------------------- Reiter 4: Netz & Modus
        # Netz: Voreinstellung, Voxel entlang der längsten Kante, Gesamtzahl frei eintippbar, Schätzung
        g = RibbonGroup("Voxelnetz (Rapid)")
        self.res_gruppe = g                         # UA8/U131: im Modus Exact ausgeblendet (Rapid-Feinheit gilt dort nicht)
        net = QWidget()
        nl = QGridLayout(net)
        nl.setContentsMargins(2, 0, 2, 0)
        nl.setHorizontalSpacing(4)
        nl.setVerticalSpacing(1)
        self.res_preset_combo = QComboBox()
        self.res_preset_combo.addItems(["Sehr Grob (~0.1 Mio. Voxel)", "Grob (~0.3 Mio. Voxel)", "Mittel (~1 Mio. Voxel)", "Fein (~2.5 Mio. Voxel)", "Sehr Fein (~5 Mio. Voxel)",
                                     "Benutzerdefiniert (Kante von Hand)"])        # UB2 (N146): Handänderung der Kante
        self.res_preset_combo.setCurrentIndex(1)
        self.res_preset_combo.currentIndexChanged.connect(self.apply_resolution_preset)
        self.res_preset_combo.setToolTip("Voreinstellung der Netzfeinheit (setzt Kante und Gesamtzahl)")
        nl.addWidget(self.res_preset_combo, 0, 0, 1, 4)
        lbl_edge = QLabel("Kante:")
        lbl_edge.setToolTip("Voxel entlang der längsten Kante des Modells")
        nl.addWidget(lbl_edge, 1, 0)
        self.res_spinbox = QSpinBox()
        self.res_spinbox.setRange(8, 3000)
        self.res_spinbox.setValue(64)
        self.res_spinbox.setSingleStep(8)
        self.res_spinbox.setToolTip("Voxel entlang der längsten Kante des Modells")
        self.res_spinbox.setKeyboardTracking(False)          # Schätzung erst nach Enter/Verlassen, nicht bei jeder Ziffer
        self.res_spinbox.valueChanged.connect(self.update_voxel_estimate)
        nl.addWidget(self.res_spinbox, 1, 1)
        lbl_tot = QLabel("Gesamt:")
        nl.addWidget(lbl_tot, 1, 2)
        self.voxel_count_edit = QLineEdit()
        self.voxel_count_edit.setPlaceholderText("z.B. 2,5 Mio")
        self.voxel_count_edit.setMaximumWidth(95)
        self.voxel_count_edit.setToolTip("Gewünschte Voxelzahl frei eintippen, z.B. „2,5 Mio“, „800 000“, „300 k“.\n"
                                         "Die Kante wird daraus berechnet. Nach dem Rechnen zeigt die Statusleiste,\n"
                                         "wie viel feiner der Rechner noch schafft.")
        self.voxel_count_edit.editingFinished.connect(self._on_voxel_count_entered)
        nl.addWidget(self.voxel_count_edit, 1, 3)
        self.voxel_estimate_label = QLabel("")
        self.voxel_estimate_label.setObjectName("Estimate")
        nl.addWidget(self.voxel_estimate_label, 2, 0, 1, 4)
        self.w_res = net                            # Kompatibilität (früher Behälter der Voxelanzahl)
        g.add(net)
        self.voxelize_btn = g.add(tool_button("voxelize", "Voxelnetz\ngenerieren", "Modell mit der eingestellten Feinheit "
                                              "in Voxel zerlegen – vor dem Rechnen nötig.", shortcut="Ctrl+G",
                                              primary="primary"))
        self.voxelize_btn.clicked.connect(lambda *_: self.on_voxelize())
        rb.add_group(g, tabs=(3,), modus="schnell")

        g = RibbonGroup("Gitter")
        self.grid_menu = QMenu(self)                  # früher nur im Rechtsklickmenü des Baumeintrags „Gitter“
        self.grid_menu.addAction("Fenster mit allen Arten …", lambda: self.gitter_fenster_oeffnen())   # UI3
        self.grid_menu.addSeparator()
        self.grid_menu.addAction("Automatisch ausrichten", lambda: self.on_grid_frame_auto())
        self.grid_menu.addAction("An gewählter ebener Fläche ausrichten", lambda: self.on_grid_frame_face())
        self.grid_menu.addAction("Wie CAD (nicht ausrichten)", lambda: self.on_grid_frame_off())
        self.grid_btn = g.add(tool_button("grid", "Gitter\nausrichten", "Voxelgitter an das Bauteil anlegen (schräge Bauteile\n"
                                          "werden genauer): automatisch, an einer ebenen Fläche oder wie das CAD-Modell.",
                                          popup=self.grid_menu))
        self.grid_btn.setPopupMode(QToolButton.InstantPopup)
        rb.add_group(g, tabs=(3,), modus="schnell")

        # Modus Exact (PR7): Netz-Einstellungen, Verfeinern aus dem Rapid-Ergebnis, Netzvorschau
        g = RibbonGroup("Exact-Netz")
        self.praezise_einst_btn = g.add(tool_button("settings", "Einstellungen", "Grundfeinheit, Genauigkeit, Obergrenze,\n"
                                                    "große Verformungen – mit Voranschlag für Zeit und Speicher."))
        self.praezise_einst_btn.clicked.connect(lambda *_: self.on_praezise_einstellungen())
        self.praezise_erweitert_btn = g.add(tool_button("settings", "Erweitert", "Erweiterte Netzeinstellungen: größte/kleinste\n"
                                                        "Elementgröße, feinere Flächen, Netz wiederverwenden – direkt geöffnet."))
        self.praezise_erweitert_btn.clicked.connect(lambda *_: self.on_praezise_einstellungen(erweitert=True))
        self.praezise_verfeinern_btn = g.add(tool_button("probe", "Verfeinern\naus Rapid", "Netz dort fein, wo das Ergebnis der\n"
                                                         "Rapid-Rechnung Spannungsspitzen, starke Verformung oder Kontakt zeigt;\n"
                                                         "sonst grob – spart Rechenzeit. (Umschalter)"))
        self.praezise_verfeinern_btn.setCheckable(True)
        self.praezise_verfeinern_btn.setChecked(True)
        self.praezise_verfeinern_btn.toggled.connect(self.on_praezise_verfeinern_toggled)
        self.praezise_vorschau_btn = g.add(tool_button("meshview", "Vernetzen", "Tetraedernetz erzeugen (ohne zu rechnen): Elementzahl,\n"
                                                       "Netzgüte und Voranschlag erscheinen unter dem Bild. Das Netz wird beim\n"
                                                       "Rechnen wiederverwendet.", primary="primary"))
        self.praezise_vorschau_btn.clicked.connect(lambda *_: self.on_praezise_vernetzen())
        self.praezise_netz_btn = g.add(tool_button("meshview", "Netz\nanzeigen", "Das erzeugte Tetraedernetz im Bild zeigen; ausgeschaltet\n"
                                                   "kommt das normale Modell zurück.", checkable=True))
        self.praezise_netz_btn.setEnabled(False)
        self.praezise_netz_btn.toggled.connect(self.on_praezise_netz_anzeigen)
        self.praezise_feld_btn = g.add(tool_button("probe", "Größen-\nfeld", "Gewünschte Elementgröße im Raum (Punkte): klein = fein\n"
                                                   "vernetzt. Nach dem Vernetzen.", checkable=True))
        self.praezise_feld_btn.setEnabled(False)
        self.praezise_feld_btn.toggled.connect(self.on_praezise_groessenfeld)
        rb.add_group(g, tabs=(3,), modus="praezise")

        # ---------------------------------------------------------------- Reiter 5: Rechnen
        # Der Knopf „Rechnen“ steht in der Kopfzeile (aus jedem Reiter erreichbar, F5); hier nur der Hinweis darauf
        g = RibbonGroup("Rechnen")
        self.solve_menu = QMenu(self)
        self.solve_menu.aboutToShow.connect(self._fill_solve_menu)
        self.solve_btn = tool_button("solve", "Rechnen", "Berechnung starten (alle Lastfälle) – aus jedem Reiter möglich.\n"
                                     "Pfeil: einen Lastfall wählen", shortcut="F5", primary="success", popup=self.solve_menu)
        self.solve_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.solve_btn.setMinimumHeight(34)
        self.solve_btn.clicked.connect(lambda *_: self.on_solve())
        # EW1 (T01): derselbe grüne Knopf steht zusätzlich im Band des Reiters (vorher nur ein Platzhaltertext); beide teilen das Menü
        self.solve_band_btn = g.add(tool_button("solve", "Rechnen", "Berechnung starten (alle Lastfälle) – aus jedem Reiter möglich.\n"
                                                "Pfeil: einen Lastfall wählen", shortcut=None, primary="success", popup=self.solve_menu))
        self.solve_band_btn.clicked.connect(lambda *_: self.on_solve())
        rb.add_group(g, tabs=(4,))
        g = RibbonGroup("Optimieren")
        self.topo_menu = QMenu(self)
        self.topo_menu.aboutToShow.connect(self._fill_topology_menu)
        self.topo_btn = g.add(tool_button("topology", "Topologie", "Topologieoptimierung: bei vorgegebenem Volumen die\n"
                                          "steifste Form im Bauraum finden (Lager- und Lastflächen bleiben Material).\n"
                                          "Pfeil: Form als STL speichern, nachrechnen, Original wiederherstellen.",
                                          popup=self.topo_menu))
        self.topo_btn.clicked.connect(lambda *_: self.on_topology())
        rb.add_group(g, tabs=(4,), modus="schnell")          # UA1: Topologie rechnet auf Voxeln – im Modus Exact weg

        # ---------------------------------------------------------------- Reiter 6: Ergebnisse
        g_anzeige = RibbonGroup("Anzeige")
        self.minmax_btn = g_anzeige.add(tool_button("minmax", "Min / Max", "Fähnchen am größten und kleinsten Wert der\n"
                                                    "angezeigten Ergebnisart (mit Schnitt: inkl. Schnittfläche)",
                                                    checkable=True, shortcut="M"))
        self.minmax_btn.setChecked(True)
        self.minmax_btn.toggled.connect(lambda *_: self._update_minmax())
        self.principal_btn = g_anzeige.add(tool_button("principal", "Haupt-\nspannungen", "Hauptspannungs-Kreuze auf der Fläche: je zwei "
                                                       "Striche entlang der\nHauptrichtungen, rot = Zug, blau = Druck, Länge ∝ Betrag "
                                                       "(Lastfluss)", checkable=True))
        self.principal_btn.toggled.connect(lambda *_: self._update_minmax())
        self.anim_btn = g_anzeige.add(tool_button("animate", "Animation", "Verformung animieren: der Faktor läuft periodisch\n"
                                                  "0 → eingestellte Skalierung → 0 (Biegung, Torsion sofort erkennbar)",
                                                  checkable=True, shortcut="A"))
        self.anim_btn.toggled.connect(self._on_animation_toggled)
        self.edges_btn = g_anzeige.add(tool_button("grid", "Netz-\nlinien", "Linien des Netzes über dem Ergebnis ein-/ausblenden.\n"
                                                   "Exact: Kanten der Elemente an der Oberfläche. Rapid: Kanten der\n"
                                                   "Darstellung (Voxelhülle; mit „Ergebnis auf CAD-Oberfläche“ die Dreiecke\n"
                                                   "der CAD-Fläche, nicht das Rechennetz)", checkable=True))
        self.edges_btn.toggled.connect(lambda *_: self._update_minmax())
        self.koerper_menu = QMenu(self)
        self.koerper_menu.aboutToShow.connect(self._koerper_menue_fuellen)
        self.koerper_btn = g_anzeige.add(tool_button("layers", "Körper", "Einzelne Körper der Baugruppe im Ergebnis ein- und\n"
                                                     "ausblenden (Haken im Menü)", popup=self.koerper_menu))
        self.koerper_btn.clicked.connect(lambda *_: self.koerper_btn.showMenu())

        g_ergebnis = RibbonGroup("Ergebnis")
        # UB1 (N98): der Knopf „Kontaktergebnis“ entfällt – die Kontaktgrößen (Status, Druck, Spalt, Reibspannung) stehen in
        # der Ergebnisauswahl der Seitenleiste (Gruppe „Kontakt“, nur mit Kontakt im Modell)
        self.gif_btn = g_ergebnis.add(tool_button("film", "GIF", "Aufnahme als GIF: bei mehreren Lastschritten die\n"
                                                  "Schritte (mit Zwischenbildern), sonst die Verformungsanimation"))
        self.gif_btn.clicked.connect(lambda *_: self.gif_aufnehmen())
        self.nebeneinander_btn = g_ergebnis.add(tool_button("splitview", "Voxel\n| Tet", "Rapid- und Exact-Ergebnis nebeneinander, "
                                                            "gleiche Kamera und Skala\n(braucht beide Rechnungen zum selben Modell)"))
        self.nebeneinander_btn.clicked.connect(lambda *_: self.on_nebeneinander())

        g_auswerten = RibbonGroup("Auswerten")
        self.point_inspector_btn = g_auswerten.add(tool_button("probe", "Punkt-\nInspektor", "Rechtsklick auf die Ergebnisfläche "
                                                               "zeigt den Wert an diesem Punkt", checkable=True))
        self.path_menu = QMenu(self)                       # Art des Pfads (v3.16.0): gerade, kürzester Weg, Ebene
        self.path_mode = "gerade"
        from src.postprocessing.surface_path import PATH_MODES
        from PySide6.QtGui import QActionGroup
        grp = QActionGroup(self.path_menu)
        for key_, text_ in PATH_MODES:
            act_ = self.path_menu.addAction(text_)
            act_.setCheckable(True)
            act_.setChecked(key_ == self.path_mode)
            act_.setData(key_)
            grp.addAction(act_)
        grp.triggered.connect(lambda a: self.set_path_mode(a.data()))
        self.path_btn = g_auswerten.add(tool_button("path", "Pfad", "Ergebnis entlang der Oberfläche: zwei Punkte per Rechtsklick\n"
                                                    "auf die Ergebnisfläche wählen → Diagramm. Pfeil: Art des Pfads (gerade über die\n"
                                                    "Fläche, kürzester Weg, Ebene senkrecht zu X/Y/Z)",
                                                    checkable=True, popup=self.path_menu))
        self.path_btn.toggled.connect(self._on_path_toggled)
        self.path_btn.toggled.connect(lambda on: self._mess_fenster_aktualisieren(pfade=True))   # UI3: Pfad öffnet das Mess-Fenster nicht mehr (Liste in der Seitenleiste)

        g_nach = RibbonGroup("Nachrechnen")
        self.submodel_menu = QMenu(self)                  # Pfeil am Knopf: Submodelle aus-/einblenden, löschen
        self.submodel_menu.addAction("Neues Submodell …", lambda: self.on_submodel())
        self.submodel_zeigen_action = self.submodel_menu.addAction("Submodelle anzeigen")
        self.submodel_zeigen_action.setCheckable(True)
        self.submodel_zeigen_action.toggled.connect(lambda an: self._submodell_alle_zeigen(an))
        self.submodel_loeschen_action = self.submodel_menu.addAction("Alle Submodelle löschen", lambda: self._submodell_loeschen())
        self.submodel_menu.aboutToShow.connect(self._submodell_menue_fuellen)
        self.submodel_btn = g_nach.add(tool_button("submodel", "Submodell", "Kasten um eine Kerbe fein neu rechnen: Verschiebungen\n"
                                                   "der aktuellen Rechnung am Kastenrand vorgegeben, Ergebnis als Variante.\n"
                                                   "Pfeil: Submodelle aus-/einblenden oder löschen.", popup=self.submodel_menu))
        self.submodel_btn.clicked.connect(lambda *_: self.on_submodel())
        self.konvergenz_btn = g_nach.add(tool_button("konvergenz", "Konvergenz-\nstudie", "Ist das Netz fein genug? Dieselbe Aufgabe mit 2–3 Auflösungen\n"
                                                     "rechnen: Diagramm mit Extrapolation, Einstufung und Empfehlung"))
        self.konvergenz_btn.clicked.connect(lambda *_: self.on_konvergenz())

        g_var = RibbonGroup("Varianten")
        self.snapshot_btn = g_var.add(tool_button("snapshot", "Variante\nspeichern", "Aktuelles Ergebnis mit Modell und "
                                                  "Aufbau als Variante im Projektordner ablegen"))
        self.snapshot_btn.setEnabled(False)
        self.snapshot_btn.clicked.connect(lambda *_: self.on_save_snapshot())
        self.compare_btn = g_var.add(tool_button("compare", "Vergleichen", "Gespeicherte Varianten des Projekts nebeneinander "
                                                 "anzeigen"))
        self.compare_btn.clicked.connect(lambda *_: self.on_compare_results())

        # Messen (v4.2.24): Abstände, Winkel, Radien am CAD-Modell und Hüllquader – in Geometrie und Ergebnisse
        g_mess = RibbonGroup("Maße")
        from src.postprocessing.measure import ARTEN as MESS_ARTEN
        from PySide6.QtGui import QActionGroup as _QAG
        self.measure_mode = MESS_ARTEN[0][0]
        self._measure_sel, self.measure_results = [], []
        self._mess_eintraege = []                                  # BF1: je Zeile der Messliste die Bildteile (zum einzelnen Löschen)
        self.measure_menu = QMenu(self)
        mgrp = _QAG(self.measure_menu)
        for key_, text_, _ in MESS_ARTEN:
            act_ = self.measure_menu.addAction(text_)
            act_.setCheckable(True)
            act_.setChecked(key_ == self.measure_mode)
            act_.setData(key_)
            mgrp.addAction(act_)
        mgrp.triggered.connect(lambda a: self.set_measure_mode(a.data()))
        self.measure_menu.addSeparator()
        self.measure_menu.addAction("Messungen löschen", self.clear_measurements)
        self.measure_menu.addSeparator()
        self.bbox_btn = self.measure_menu.addAction("Hüllquader zeigen")          # B1: früher eigener Knopf
        self.bbox_btn.setCheckable(True)
        self.bbox_btn.setToolTip("Hauptabmessungen: kleinster Quader um das Modell mit Maßen")
        self.measure_btn = g_mess.add(tool_button("ruler", "Messen", "Rechtsklick auf das Modell: Punkte, Flächen oder Kanten\n"
                                                  "wählen, die Maßlinie mit Wert erscheint im Bild (Modell unverformt).\n"
                                                  "Pfeil: Art – Abstand Punkt/Fläche, Winkel, Radius, Hüllquader",
                                                  checkable=True, popup=self.measure_menu))
        self.measure_btn.toggled.connect(self._on_measure_toggled)
        self.measure_btn.clicked.connect(lambda an: self._mess_fenster_umschalten(an))     # BF1: Knopf öffnet/schließt das Bedienfenster
        self.point_inspector_btn.toggled.connect(lambda on: on and (self.measure_btn.setChecked(False), self.path_btn.setChecked(False)))   # OP3 (U137): Pfad und Punkt nie gleichzeitig
        self.point_inspector_btn.toggled.connect(lambda *_: self._mess_fenster_aktualisieren())
        self.bbox_mode = "achsen"
        self.bbox_menu = self.measure_menu.addMenu("Art des Hüllquaders")
        bgrp = _QAG(self.bbox_menu)
        for key_, text_ in (("achsen", "Achsparallel im Modellsystem (X, Y, Z)"),
                            ("bauteil", "Am Bauteil ausgerichtet (kleinster Quader)")):
            act_ = self.bbox_menu.addAction(text_)
            act_.setCheckable(True)
            act_.setChecked(key_ == self.bbox_mode)
            act_.setData(key_)
            bgrp.addAction(act_)
        bgrp.triggered.connect(lambda a: self.set_bbox_mode(a.data()))
        self.bbox_btn.toggled.connect(lambda *_: self._update_bbox())
        self.bbox_btn.toggled.connect(lambda *_: self._mess_fenster_aktualisieren())

        # Exact (PR8): Kraft-Weg und Vergleich mit der Rapid-Rechnung, nur im Modus Exact
        g_pz = RibbonGroup("Exact-Ergebnis")
        self.kraft_weg_btn = g_pz.add(tool_button("kraftweg", "Kraft-Weg", "Kraft über Weg oder Lastschritt aus der Exact-Rechnung:\n"
                                                  "Lagerreaktion, Last, Kontakt- und Schraubenkraft; mehrere Kurven, CSV und Bild"))
        self.kraft_weg_btn.clicked.connect(lambda *_: self.on_praezise_kraft_weg())
        self.praezise_vergleich_btn = g_pz.add(tool_button("compare", "Rapid ↔\nExact", "Dieselbe Größe an denselben Stellen aus beiden\n"
                                                           "Rechnungen: Differenzbild, Tabelle der größten Abweichungen, Sonde, Pfad"))
        self.praezise_vergleich_btn.clicked.connect(lambda *_: self.on_praezise_vergleich())

        rb.add_group(g_anzeige, tabs=(5,))
        rb.add_group(g_ergebnis, tabs=(5,))
        rb.add_group(g_auswerten, tabs=(5,))
        rb.add_group(g_pz, tabs=(5,), modus="praezise")
        rb.add_group(g_nach, tabs=(5,), modus="schnell")     # UA1: Submodell/Konvergenzstudie nur im Modus Rapid
        rb.add_group(g_var, tabs=(5,))

        # ---------------------------------------------------------------- Reiter 7: Bericht
        g = RibbonGroup("Rechenbericht")
        self.report_btn = g.add(tool_button("report", "Bericht\n(PDF)", "Rechenbericht als PDF: Modell, Randbedingungen, Ergebnisse,\n"
                                            "Nachweis und Verlässlichkeit – nach dem Rechnen.", primary="primary"))
        self.report_btn.clicked.connect(lambda *_: self.on_export_bericht())
        self.report_edit_btn = g.add(tool_button("settings", "Bericht\nanpassen", "Inhalt des Rechenberichts wählen (Abschnitte, "
                                                 "Bilder, Titel)"))
        self.report_edit_btn.clicked.connect(lambda *_: self.on_export_bericht_anpassen())
        self.pptx_btn = g.add(tool_button("report", "Bericht\n(PowerPoint)", "Bericht als PowerPoint-Folien (Vorlage wählbar unter\n"
                                          "Einstellungen → PowerPoint-Vorlage) – nach dem Rechnen."))      # PP1
        self.pptx_btn.clicked.connect(lambda *_: __import__("src.fenster.bericht_pptx_ui", fromlist=["x"]).exportieren(self))
        rb.add_group(g, tabs=(6,))
        g = RibbonGroup("Daten")
        self.export_vtu_btn = g.add(tool_button("export", "Ergebnis\n(VTU)", "Alle Felder als VTU-Datei für ParaView"))
        self.export_vtu_btn.clicked.connect(lambda *_: self.on_export_vtu())
        self.export_csv_btn = g.add(tool_button("tabelle", "Knotenwerte\n(CSV)", "Knotenpunkte mit allen Feldern als CSV-Tabelle"))
        self.export_csv_btn.clicked.connect(lambda *_: self.on_export_csv())
        self.messreihe_btn = g.add(tool_button("tabelle", "Messwerte\n(Excel)", "Messpunkte und Messlinien über alle Stellungen und "
                                               "Lastschritte:\nAuswahl, Vorschau, Excel-Datei (.xlsx) oder CSV"))
        self.messreihe_btn.clicked.connect(lambda *_: self.messreihe_dialog_oeffnen())
        self.export_step_btn = g.add(tool_button("export", "Modell\n(STEP)", "Das aktuelle Modell als STEP-Datei (CAD) oder STL ausgeben –\n"
                                                 "liegt eine optimierte Form (Topologie) vor, wird sie angeboten (facettiert)"))
        self.export_step_btn.clicked.connect(lambda *_: self.on_export_step())
        rb.add_group(g, tabs=(6,))

        # Deckkraft: früher oben in der Leiste und doppelt im Auswertung-Tab – jetzt im Menü „Ansicht“
        self.slider_voxel = QSlider(Qt.Horizontal)
        self.slider_voxel.setRange(0, 10); self.slider_voxel.setValue(10)
        self.slider_voxel.valueChanged.connect(self.on_voxel_opacity_changed)
        self.slider_cad = QSlider(Qt.Horizontal)
        self.slider_cad.setRange(0, 10); self.slider_cad.setValue(10)
        self.slider_cad.valueChanged.connect(self.on_cad_opacity_changed)
        self.slider_cad_eval = self.slider_cad          # gleiche Deckkraft in beiden Tabs
        self.slider_results = QSlider(Qt.Horizontal)
        self.slider_results.setRange(0, 10)
        self.slider_results.setValue(10)
        self.slider_results.valueChanged.connect(self.on_results_opacity_changed)
        self.view_menu = QMenu(self)
        vw = QWidget()
        vf = QFormLayout(vw)
        vf.setContentsMargins(10, 6, 10, 6)
        for text, sl in (("CAD-Modell", self.slider_cad), ("Voxelnetz", self.slider_voxel),
                         ("Ergebnis (verformt)", self.slider_results)):
            sl.setMinimumWidth(160)
            sl.setPageStep(1)                           # Klick neben den Griff = ein Schritt (vorher sprang er ans Ende: 0 = unsichtbar)
            zeile_ = QWidget()
            hz_ = QHBoxLayout(zeile_)
            hz_.setContentsMargins(0, 0, 0, 0)
            hz_.addWidget(sl, 1)
            proz_ = QLabel(f"{sl.value() * 10} %")      # Wert neben dem Regler
            proz_.setMinimumWidth(42)
            proz_.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            sl.valueChanged.connect(lambda v, l=proz_: l.setText(f"{v * 10} %"))
            hz_.addWidget(proz_)
            vf.addRow(text + ":", zeile_)
        wa = QWidgetAction(self.view_menu)
        wa.setDefaultWidget(vw)
        self.view_menu.addAction(wa)
        # Gespeicherte Ansichten (ab v3.10.0, Roadmap I3.7): Kamera merken und wiederherstellen, im Projekt gespeichert
        self.saved_views = []
        self.view_menu.addSeparator()
        self.views_menu = self.view_menu.addMenu("Gespeicherte Ansichten")
        self.views_menu.aboutToShow.connect(self._fill_views_menu)
        self.w_vox = self.w_cad = vw                    # Kompatibilität

        # Ansicht: in allen Reitern am rechten Bandende
        rb.add_stretch()
        g = RibbonGroup("Ansicht")
        self.view_btn = g.add(tool_button("view", "Deckkraft", "Deckkraft von CAD-Modell, Voxelnetz und Ergebnis",
                                          popup=self.view_menu))
        self.view_btn.setPopupMode(QToolButton.InstantPopup)
        hover_open_menu(self.view_btn)                  # Untermenü „Deckkraft“ öffnet beim Darüberfahren (v4.2.22)
        g.add(self.measure_btn)                         # UI3: Messen oben rechts neben der Deckkraft, in jedem Reiter nutzbar
        self.clip_action_btn = g.add(tool_button("section", "Schnitt", "Schnittansicht an/aus", checkable=True, shortcut="S"))
        self.clip_action_btn.clicked.connect(self.on_clip_toggled)
        self.clip_action_btn.clicked.connect(lambda an: self.schnitt_fenster_oeffnen() if an else self._bf_schliessen_name("schnitt"))   # UI3
        self.clip_edit_btn = g.add(tool_button("section_edit", "Schnitt\nbearbeiten",
                                               "Schnitt-Werkzeug ein-/ausblenden: Pfeile ziehen = verschieben, Bögen ziehen = "
                                               "drehen, Strg = Raster (15° bzw. runde Schritte).\nEsc blendet das Werkzeug aus.",
                                               checkable=True))
        self.clip_edit_btn.setChecked(True)
        self.clip_edit_btn.setEnabled(False)
        self.clip_edit_btn.clicked.connect(self.on_clip_edit_toggled)
        self.parallel_btn = g.add(tool_button("parallel", "Parallel-\nansicht", "Zwischen Perspektive (wie das Auge sieht) und "
                                              "Parallelansicht (gleiche Längen bleiben gleich lang, wie eine Zeichnung) umschalten.\n"
                                              "Gilt in Geometrie und Ergebnis, wird mit dem Projekt und den gespeicherten Ansichten "
                                              "gespeichert und im Rechenbericht übernommen.", checkable=True, shortcut="V"))
        self.parallel_btn.toggled.connect(lambda an: self.set_parallel_ansicht(an))
        self.explode_btn = g.add(tool_button("explode", "Explosion", "Baugruppe auseinandergezogen zeigen (nur Ansicht):\n"
                                             "jedes Bauteil um 60 % seines Abstands zur Modellmitte verschoben –\n"
                                             "Kontaktflächen werden sichtbar", checkable=True))
        self.explode_btn.toggled.connect(lambda *_: self._update_minmax())
        self.explode_btn.clicked.connect(lambda an: self.explosion_fenster_oeffnen() if an else self._bf_schliessen_name("explosion"))   # UI3
        self.screenshot_btn = g.add(tool_button("screenshot", "Bild\nspeichern", "Bild der 3D-Ansicht speichern (und in die "
                                                "Zwischenablage kopieren)", shortcut="Ctrl+P"))
        self.screenshot_btn.clicked.connect(lambda *_: self.on_screenshot())
        rb.add_group(g)

        self.settings_menu = QMenu(self)
        self.settings_menu.addAction("Theme hell / dunkel", self.toggle_theme)
        self.settings_menu.addAction("Hintergrund der 3D-Ansicht weiß / dunkel", self.change_bg_color)
        self.settings_menu.addSeparator()
        self.units_action = self.settings_menu.addAction("Einheiten …", self.on_units)
        self.settings_menu.addAction("Tastenkürzel …", self._show_shortcuts)
        self.settings_menu.addAction("Ansicht zurück (Strg+Alt+Z)", lambda: self.ansicht_zurueck())
        self.settings_menu.addAction("Ansicht wiederholen (Strg+Alt+Y)", lambda: self.ansicht_wiederholen())
        self._anzeige_menue_bauen(self.settings_menu)        # UX1: Farbskala
        self.settings_menu.addAction("PowerPoint-Vorlage …",   # PP1
                                     lambda *_: __import__("src.fenster.bericht_pptx_ui", fromlist=["x"]).vorlage_dialog(self))
        # EW1: eigenes Menü „Hilfe“ (vorher alles unter Einstellungen): Bedienungsanleitung, Einführung, Begriffe,
        # Systemprüfung und Fehlerbericht (systemdialoge.installiere), Protokoll, Über
        self.hilfe_menu = QMenu(self)
        self.hilfe_menu.addAction("Bedienungsanleitung (F1)", lambda *_: self.on_hilfe())
        from src.tutorial import menue_einhaengen; menue_einhaengen(self)     # EL1: Hilfe → Einführung anzeigen
        self.hilfe_menu.addAction("Begriffe …", lambda: __import__("src.ui.glossar", fromlist=["x"]).begriffe_dialog(self))
        self.hilfe_menu.addSeparator()
        self.hilfe_menu.addAction("Protokoll öffnen", self._open_log)
        self.hilfe_menu.addAction("Rechenkern einrichten …", self._rechenkern_einrichten)        # LZ3
        self.hilfe_menu.addAction("Über TensorV und Lizenzen …", lambda: __import__("src.ui.ueber_dialog", fromlist=["x"]).ueber_dialog_zeigen(self))   # LZ2
        self.settings_btn = tool_button("settings", "Einstellungen", "Theme, Hintergrund, Einheiten, Tastenkürzel, Farbskala",
                                        popup=self.settings_menu, nur_symbol=True)
        self.settings_btn.setPopupMode(QToolButton.InstantPopup)
        self.help_btn = tool_button("help", "Hilfe", "Hilfe", popup=self.hilfe_menu, shortcut=None, nur_symbol=True)
        self.help_btn.setPopupMode(QToolButton.InstantPopup)
        self.help_btn.setToolTip("<b>Hilfe</b><br>Bedienungsanleitung, Einführung, Begriffe, Systemprüfung, Fehlerbericht, "
                                 "Protokoll, Über<br>Tastenkürzel: F1 = Anleitung zum aktuellen Reiter")

        # Modus Rapid | Exact (PR7)
        self.modus_widget = QWidget()
        mh_ = QHBoxLayout(self.modus_widget)
        mh_.setContentsMargins(0, 0, 0, 0)
        mh_.setSpacing(0)
        mh_.addWidget(QLabel("Modus:  "))
        self.modus_gruppe = QButtonGroup(self)
        self.modus_gruppe.setExclusive(True)
        self.modus_schnell_btn = QPushButton("Rapid")
        self.modus_praezise_btn = QPushButton("Exact")
        for b_, tip_ in ((self.modus_schnell_btn, "Voxelrechnung auf der GPU: schnell, für Entwürfe und Vergleiche."),
                         (self.modus_praezise_btn, "Rechnung auf angepasstem Tetraedernetz (CalculiX) für genaue Spannungen an Kerben,\n"
                                                   "Kontakt, Plastizität, große Verformungen. Alle Eingaben gelten unverändert.")):
            b_.setObjectName("Modus")
            b_.setCheckable(True)
            b_.setMinimumWidth(78)
            b_.setFocusPolicy(Qt.NoFocus)
            b_.setToolTip(tip_)
            self.modus_gruppe.addButton(b_)
            mh_.addWidget(b_)
        self.modus_schnell_btn.setChecked(True)
        self.modus_schnell_btn.clicked.connect(lambda *_: self._modus_knopf("schnell"))
        self.modus_praezise_btn.clicked.connect(lambda *_: self._modus_knopf("praezise"))

        self.step_bar = StepBar()
        self.step_bar.clicked.connect(self._on_step_clicked)
        self.step_bar.gewechselt.connect(self._reiter_delta)
        kopf = QWidget()
        kopf.setObjectName("TopBar")
        kh = QHBoxLayout(kopf)
        kh.setContentsMargins(6, 2, 6, 0)
        kh.setSpacing(1)
        for b in schnell:
            kh.addWidget(b)
        kh.addSpacing(16)
        kh.addWidget(self.step_bar)
        kh.addSpacing(14)
        kh.addWidget(self.step_bar.info)
        kh.addStretch(1)
        kh.addWidget(self.solve_btn)                  # „Rechnen“ aus jedem Reiter (auch F5 gilt dann überall)
        kh.addSpacing(14)
        kh.addWidget(self.modus_widget)
        kh.addSpacing(10)
        kh.addWidget(self.settings_btn)
        kh.addWidget(self.help_btn)
        self.top_bar = QWidget()
        self.top_bar.setObjectName("TopBarHost")
        tbl = QVBoxLayout(self.top_bar)
        tbl.setContentsMargins(0, 0, 0, 0)
        tbl.setSpacing(0)
        self.akzent_linie = QFrame()                   # 3 px Linie oben: im Modus Exact in der Akzentfarbe (ribbon_qss)
        self.akzent_linie.setObjectName("AkzentLinie")
        self.akzent_linie.setFixedHeight(3)
        tbl.addWidget(self.akzent_linie)
        tbl.addWidget(kopf)
        tbl.addWidget(rb)
        self.setup_only_widgets = []                    # ab v3.8.0: Gruppen je Tab (Ribbon.show_for_tab)

        # Schwerkraft: ab v3.8.0 eine Last im Modellbaum (ohne Flächenwahl). Die Felder bleiben die Datenhalter
        # (Projektformat, Tests), werden aber nicht mehr in der Leiste angezeigt.
        self.gravity_checkbox = QCheckBox("Schwerkraft an/Aus", self)
        self.gravity_checkbox.setChecked(False)
        self.gravity_checkbox.hide()
        self.grav_x = QLineEdit("0", self); self.grav_y = QLineEdit("0", self); self.grav_z = QLineEdit("-9.81", self)
        from src.ui.input_check import attach_check            # U2: ungültige Zahl sofort rot
        for _e, _n in ((self.grav_x, "g X"), (self.grav_y, "g Y"), (self.grav_z, "g Z")):
            attach_check(_e, "zahl", _n)
        self.grav_widget = QWidget(self)
        for w in (self.grav_x, self.grav_y, self.grav_z, self.grav_widget):
            w.hide()
        self.gravity_checkbox.toggled.connect(lambda *_: self._on_gravity_changed())
        for e in (self.grav_x, self.grav_y, self.grav_z):
            e.textChanged.connect(lambda *_: self._on_gravity_changed())

        self.setMenuWidget(self.top_bar)
        from src.ui import shortcuts as _shortcuts
        from PySide6.QtGui import QShortcut, QKeySequence    # U13: F1 öffnet die passende Seite der Dokumentation
        self._f1 = QShortcut(QKeySequence("F1"), self)
        self._f1.setContext(Qt.ApplicationShortcut)
        self._f1.activated.connect(self.on_hilfe)
        self._redo_umschalt = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)    # U1: zweite Belegung für Wiederholen
        self._redo_umschalt.activated.connect(self._ru_wiederholen_taste)
        self._reiter_kuerzel = []                      # v5: Reiter wechseln – Strg+1…7, Alt+Pfeil, Strg+Tab (Pfeiltasten auf der Leiste)
        for i_ in range(len(_STEPS)):
            sc_ = QShortcut(QKeySequence(f"Ctrl+{i_ + 1}"), self)
            sc_.activated.connect(lambda i=i_: self.set_reiter(i))
            self._reiter_kuerzel.append(sc_)
        for seq_, d_ in (("Alt+Right", 1), ("Alt+Left", -1), ("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1)):
            sc_ = QShortcut(QKeySequence(seq_), self)
            sc_.activated.connect(lambda d=d_: self._reiter_delta(d))
            self._reiter_kuerzel.append(sc_)
        self._reiter_pfeiltasten_einrichten()          # Pfeil links/rechts ohne Modifikator, wo der Fokus sie nicht braucht
        from src.ui.hilfe import tooltips_ergaenzen
        from src.ui.glossar import glossar_ergaenzen
        glossar_ergaenzen(self)                        # UX1: Begriffe (Lastfall, Lastschritt, Inkrement …) im Tooltip
        tooltips_ergaenzen(self)                       # „F1: Hilfe – <Seite>“ in den Tooltips der Leistenknöpfe
        _shortcuts.apply(self)                       # eigene Tastenkürzel (Einstellungen → Tastenkürzel, v3.15.1)

        # --- DOCK WIDGET ---
        self.main_dock = QDockWidget("TensorV", self)
        self.main_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()                       # v5: die sichtbaren Reiter stehen oben (Reiterleiste), das Dock folgt ihnen
        self.tabs.currentChanged.connect(self.on_tab_changed)

        # Setup Tab
        self.setup_tab = QWidget()
        setup_layout = QVBoxLayout(self.setup_tab)

        # SL1: kein Kopf mehr über der Leiste. Der Reitertitel steht schon in der Reiterleiste (das Label bleibt
        # unsichtbar bestehen, der Text wird weiter gesetzt); die Zusammenfassung ist eine graue Zeile unter dem Baum (Reiter 1–4)
        # bzw. über der Ergebnisliste (Reiter 5–7).
        self.reiter_titel = QLabel("", self)
        self.reiter_titel.setObjectName("DockTitel")
        self.reiter_titel.setVisible(False)
        self.reiter_info = QLabel("")
        self.reiter_info.setObjectName("DockInfo")
        self.reiter_info_erg = QLabel("")
        self.reiter_info_erg.setObjectName("DockInfo")
        for l_ in (self.reiter_info, self.reiter_info_erg):
            l_.setWordWrap(True)
            l_.setTextFormat(Qt.RichText)
            l_.setStyleSheet("color: gray; padding: 0 4px;")

        step2 = QGroupBox("Modellbaum")
        step2_layout = QVBoxLayout(step2)
        self.baum_alles_cb = QCheckBox("alles zeigen")                # SL1: Reiter 3 zeigt nur Lasten/Lager; hier auch Werkstoffe/Kontakte
        self.baum_alles_cb.setToolTip("Reiter „Lasten & Lager“ zeigt nur Bauteile, Lasten und Lager. "
                                      "Haken: auch Werkstoffe und Kontakte im Baum zeigen.")
        self.baum_alles_cb.setVisible(False)
        step2_layout.addWidget(self.baum_alles_cb)
        # Last / Lager / Schwerkraft / Löschen / Lastfälle stehen seit v5 im Band (Reiter „Lasten & Lager“)

        self.setup_tree = QTreeView()
        self.setup_tree.setModel(self.setup_model)
        self.setup_tree.setSelectionBehavior(QTreeView.SelectRows)
        self.setup_tree.setSelectionMode(QTreeView.ExtendedSelection)    # KB2 (N28): Strg/Umschalt wählt mehrere Einträge
        from src.ui.load_case_table import VectorCellDelegate
        self.setup_tree.setItemDelegate(VectorCellDelegate(self.setup_tree))   # Vektor-Zellen: Felder X / Y / Z
        for sig in (self.setup_model.rowsInserted, self.setup_model.rowsRemoved):
            sig.connect(lambda *_: QTimer.singleShot(0, self._sync_load_case_columns))
        self._baum_einrichten()                         # UA5: Icons statt Kästchen, Baum je Reiter filtern und ordnen
        self._haken_klick = False                       # Haken im Baum vom Nutzer geklickt (Standard der Reiter wird überschrieben)
        self.setup_tree.pressed.connect(lambda *_: setattr(self, "_haken_klick", True))
        self.setup_tree.clicked.connect(lambda *_: QTimer.singleShot(0, lambda: setattr(self, "_haken_klick", False)))
        self.setup_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setup_tree.customContextMenuRequested.connect(self.on_tree_context_menu)
        self.setup_tree.selectionModel().selectionChanged.connect(self.on_tree_selection)
        self.setup_tree.activated.connect(self._baum_aktiviert)          # BF2: Doppelklick/Enter öffnet das Bedienfenster des Eintrags
        # N45: Baum und Eigenschaften teilen die Seitenleiste in einem senkrechten Teiler – die Höhe des Baums folgt seinem Inhalt
        # (höchstens die Hälfte), und der Anwender kann sie mit dem Griff dazwischen ziehen
        baum_box = QWidget()
        baum_box_layout = QVBoxLayout(baum_box)
        baum_box_layout.setContentsMargins(0, 0, 0, 0)
        baum_box_layout.addWidget(self.setup_tree, 10)
        baum_box_layout.addWidget(self.reiter_info)
        self.baum_teiler = QSplitter(Qt.Vertical)
        self.baum_teiler.setChildrenCollapsible(False)
        self.baum_teiler.addWidget(baum_box)
        self._baum_hoehe_hand = False
        self.baum_teiler.splitterMoved.connect(lambda *_: setattr(self, "_baum_hoehe_hand", True))
        self.setup_tree.setMinimumHeight(150)
        self.baum_alles_cb.toggled.connect(self._baum_alles_umschalten)
        sc_del = QShortcut(QKeySequence(Qt.Key_Delete), self.setup_tree)
        sc_del.setContext(Qt.WidgetWithChildrenShortcut)
        sc_del.activated.connect(self.on_delete_bc)
        self._init_autosave()                          # F8: Sicherung alle 3 min, Wiederherstellen nach Absturz

        prop_box = QGroupBox("Eigenschaften")
        self.prop_layout = QFormLayout(prop_box)
        self.prop_label = QLabel("Klicken Sie auf ein Element im Baum, um seine Eigenschaften zu sehen.")
        self.prop_label.setWordWrap(True)
        self.prop_layout.addRow(self.prop_label)
        # SL1: Eigenschaften in eigenem Rollbereich mit kleinerem Anteil – der Baum behält mindestens 60 % der Leistenhöhe,
        # lange Eigenschaften rollen für sich (vorher wuchs die Seite und der Baum blieb bei ~7 Zeilen)
        prop_box.setMinimumHeight(0)
        prop_box.setTitle("")                                           # Überschrift „Eigenschaften“ spart Höhe (Baum ≥ 60 %)
        prop_box.setStyleSheet("QGroupBox { margin-top: 0; padding-top: 2px; }")
        self.prop_layout.setVerticalSpacing(4)
        self.prop_scroll = QScrollArea()
        self.prop_scroll.setWidgetResizable(True)
        self.prop_scroll.setFrameShape(QFrame.NoFrame)
        self.prop_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.prop_scroll.setMinimumHeight(110)
        self.prop_scroll.setWidget(prop_box)
        self.baum_teiler.addWidget(self.prop_scroll)
        self.baum_teiler.setStretchFactor(0, 1)
        self.baum_teiler.setStretchFactor(1, 0)
        step2_layout.addWidget(self.baum_teiler, 1)
        self.setup_model.rowsInserted.connect(lambda *_: self._baum_hoehe_planen())
        self.setup_model.rowsRemoved.connect(lambda *_: self._baum_hoehe_planen())
        from src.fenster.modellbaum import TeilerFilter
        self._baum_teiler_filter = TeilerFilter(self)                   # Größe der Seitenleiste geändert → Höhe neu bestimmen
        self.baum_teiler.installEventFilter(self._baum_teiler_filter)
        setup_layout.addWidget(step2)

        self.tabs.addTab(self._scroll_seite(self.setup_tab), "Setup")

        # Eval Tab
        self.eval_tab = QWidget()
        eval_layout = QVBoxLayout(self.eval_tab)
        eval_layout.addWidget(self.reiter_info_erg)                    # SL1: Zusammenfassung als graue Zeile statt Kopf

        eval_form = QFormLayout()

        # Ergebnisart: vollständige Liste bleibt (Schlüssel der Felder, von vielen Stellen benutzt), angezeigt werden
        # zwei Auswahllisten Gruppe → Größe (ab v3.8.0)
        self.result_combo = QComboBox(self.eval_tab)
        self.result_combo.addItems([
            "Verschiebung (mm)", "Verschiebung X (mm)", "Verschiebung Y (mm)", "Verschiebung Z (mm)", ROTATION_NAME,
            "Spannung Von-Mises (MPa)", "Vergleichsspannung GDH (MPa)",
            "Spannung Worst Principal (MPa)",
            "Hauptspannung S1 (MPa)", "Hauptspannung S2 (MPa)", "Hauptspannung S3 (MPa)",
            "Spannung XX (MPa)", "Spannung YY (MPa)", "Spannung ZZ (MPa)",
            "Spannung XY (MPa)", "Spannung YZ (MPa)", "Spannung XZ (MPa)",
            "Dehnung Von-Mises (%)", "Dehnung Worst Principal (%)",
            "Hauptdehnung E1 (%)", "Hauptdehnung E2 (%)", "Hauptdehnung E3 (%)",
            "Dehnung XX (%)", "Dehnung YY (%)", "Dehnung ZZ (%)",
            "Dehnung XY (%)", "Dehnung YZ (%)", "Dehnung XZ (%)"
        ])
        self.result_combo.currentIndexChanged.connect(self.update_results_visualization)
        self.result_combo.setEnabled(False)
        self.result_combo.hide()
        self.result_group_combo = QComboBox()
        self.result_item_combo = QComboBox()
        self.result_group_combo.setToolTip("Gruppe der Ergebnisart")
        self.result_item_combo.setToolTip("Größe innerhalb der Gruppe")
        # UB1 (N101): Beschriftung über den beiden Auswahlfeldern, die Felder nutzen die ganze Breite (vorher teilten sie sich
        # die Feldspalte neben der langen Beschriftung der Zeile „Spannungen in Zwischenstellungen:“ – 55 und 83 px); ist die
        # Seitenleiste zu schmal für beide nebeneinander, stehen sie untereinander (Text immer ganz lesbar)
        from src.ui.seitenleiste_felder import UmbrechendeZeile, combo_lesbar
        eval_form.addRow(QLabel("Ergebnis:"))
        eval_form.addRow(UmbrechendeZeile([self.result_group_combo, self.result_item_combo], [2, 3]))
        # Verdrehung um eine Achse (ab v3.16.0, Wunsch Nutzer): Achse und Bezugspunkt wählbar
        self.rot_axis_btn = QPushButton("Drehachse …")
        self.rot_axis_btn.setToolTip("Achse und Bezugspunkt der Verdrehung: X, Y, Z, frei oder die Achse eines Drehmoments")
        self.rot_axis_btn.clicked.connect(lambda *_: self.edit_rotation_reference())
        self.rot_axis_label = QLabel("")
        self.rot_axis_label.setWordWrap(True)
        rot_row = QHBoxLayout()
        rot_row.addWidget(self.rot_axis_btn)
        rot_row.addWidget(self.rot_axis_label, 1)
        self.rot_axis_widget = QWidget()
        self.rot_axis_widget.setLayout(rot_row)
        eval_form.addRow("", self.rot_axis_widget)
        self.rot_axis_widget.hide()
        self.result_combo.currentIndexChanged.connect(
            lambda *_: self.rot_axis_widget.setVisible(self.result_combo.currentText() == ROTATION_NAME))
        # Lastfälle (ab v3.15.0): nur sichtbar, wenn mehr als ein Lastfall gerechnet wurde
        self.load_case_combo = QComboBox()
        self.load_case_combo.setToolTip("Ergebnis dieses Lastfalls anzeigen (alle Lastfälle sind gerechnet)")
        self.load_case_combo.currentIndexChanged.connect(self._on_load_case_changed)
        self.load_case_compare_btn = QPushButton("Alle vergleichen")
        self.load_case_compare_btn.setToolTip("Alle Lastfälle im Vergleichsfenster nebeneinander zeigen (nur zum Ansehen, es wird nichts im Projekt gespeichert)")
        self.load_case_compare_btn.clicked.connect(lambda *_: self.on_compare_load_cases())
        self.load_case_label = QLabel("Lastfall:")            # UB1 (N101): Beschriftung neben der Auswahl, Knopf darunter, ganze Breite
        lc_row = QVBoxLayout()
        lc_row.setContentsMargins(0, 0, 0, 0)
        lc_row.setSpacing(4)
        lc_row.addWidget(UmbrechendeZeile([self.load_case_label, self.load_case_combo], [0, 1]))   # bei schmaler Leiste Beschriftung über der Auswahl
        lc_row.addWidget(self.load_case_compare_btn)
        # MS2: Vergleichstabelle der Materialstudie (nur sichtbar, wenn ein Lastfall einen eigenen Werkstoff hat)
        self.materialstudie_btn = QPushButton("Materialstudie (Tabelle)")
        self.materialstudie_btn.setToolTip("Alle Lastfälle mit Werkstoff, größter Verschiebung, größter Spannung, kleinster "
                                           "Sicherheit und Masse in einer Tabelle vergleichen")
        self.materialstudie_btn.clicked.connect(lambda *_: self.materialstudie_tabelle())
        self.materialstudie_btn.hide()
        lc_row.addWidget(self.materialstudie_btn)
        self.load_case_widget = QWidget()
        self.load_case_widget.setLayout(lc_row)
        eval_form.addRow(self.load_case_widget)
        self.load_case_label.hide()
        self.load_case_widget.hide()
        self._baue_schritt_auswahl(eval_form)               # Lastschritte (L3): Auswahl „Schritt k von N“
        self._lager_baue_auswahl(eval_form)                 # LR1 (N170): Lagerreaktionen als fliegende Fenster im Bild
        self.load_case_results = {}
        self.result_group_combo.currentIndexChanged.connect(self._on_result_group_changed)
        self.result_item_combo.currentIndexChanged.connect(self._on_result_item_changed)
        self.result_combo.model().rowsInserted.connect(lambda *_: self._rebuild_result_selectors())
        self.result_combo.model().rowsRemoved.connect(lambda *_: self._rebuild_result_selectors())
        self.result_combo.currentIndexChanged.connect(lambda *_: self._sync_result_selectors())
        self._rebuild_result_selectors()

        # Streckgrenzen-Ampel (ab v3.8.0): grün eingehalten / rot überschritten / grau keine Re hinterlegt
        self.yield_lamp = QLabel("")
        self.yield_lamp.setObjectName("YieldLamp")
        self.yield_lamp.setWordWrap(True)
        self.yield_lamp.hide()
        eval_form.addRow(self.yield_lamp)
        # deutliche Warnung bei der Ergebnisart „Spannungsunsicherheit“ (Vorgabe Anwender: grober Schätzer, Doku 32 § 9)
        self.uncertainty_banner = QLabel("⚠ " + UNCERTAINTY_WARNING)
        self.uncertainty_banner.setObjectName("UncertaintyBanner")
        self.uncertainty_banner.setWordWrap(True)
        self.uncertainty_banner.setStyleSheet("QLabel#UncertaintyBanner { background-color: #fff3cd; color: #5c4400; "
                                              "border: 1px solid #e0a800; border-radius: 4px; padding: 6px; }")
        self.uncertainty_banner.hide()
        eval_form.addRow(self.uncertainty_banner)

        self.scale_spinbox = QSpinBox()
        self.scale_spinbox.setRange(0, 1000000)       # 0 = unverformt
        self.scale_spinbox.setValue(1)
        self.scale_spinbox.setSingleStep(10)
        # erst nach Enter/Verlassen neu zeichnen (vorher bei jeder Ziffer: „100“ = drei Neuaufbauten); Pfeile sofort
        self.scale_spinbox.setKeyboardTracking(False)
        self.scale_spinbox.valueChanged.connect(self.update_results_visualization)
        eval_form.addRow("Verformung Skalierung:", self.scale_spinbox)

        self.cad_result_checkbox = QCheckBox("Ergebnis auf CAD-Oberfläche (glatt, ohne Voxeltreppe)")
        self.cad_result_checkbox.setChecked(True)
        self.cad_result_checkbox.stateChanged.connect(self.update_results_visualization)
        eval_form.addRow(self.cad_result_checkbox)
        self.warnings_checkbox = QCheckBox("Hinweise zum Ergebnis in der Ansicht markieren")
        self.warnings_checkbox.setToolTip("Singuläre Stellen, kleine Lastflächen, Streckgrenze, große Verformung,\n"
                                          "schmale Kontaktzonen – Liste im Auswertungsbaum unter „Hinweise“.")
        self.warnings_checkbox.setChecked(True)
        self.warnings_checkbox.toggled.connect(lambda *_: self._draw_result_warnings())
        eval_form.addRow(self.warnings_checkbox)

        self.use_custom_clim = QCheckBox("Manuelle Skala")
        self.use_custom_clim.stateChanged.connect(self._clim_umgeschaltet)
        eval_form.addRow(self.use_custom_clim)

        self.clim_min = QDoubleSpinBox()
        self.clim_min.setRange(-1e9, 1e9); self.clim_min.setValue(0.0)
        self.clim_min.setDecimals(3); self.clim_min.setKeyboardTracking(False)
        self.clim_min.editingFinished.connect(self._clim_eingegeben)

        self.clim_max = QDoubleSpinBox()
        self.clim_max.setRange(-1e9, 1e9); self.clim_max.setValue(200.0)
        self.clim_max.setDecimals(3); self.clim_max.setKeyboardTracking(False)
        self.clim_max.editingFinished.connect(self._clim_eingegeben)
        # UB1 (N101): zwei Zeilen „Skala min:“ / „Skala max:“ statt einer Zeile mit vier Teilen (dort schrumpften die Beschriftungen
        # „Min:“/„Max:“ auf „M“); die Felder nutzen die Breite
        eval_form.addRow("Skala min:", self.clim_min)
        eval_form.addRow("Skala max:", self.clim_max)
        # AN1 (N111): die Grenzen sind bei „Manuelle Skala“ aus ausgegraut (zeigen die automatischen Werte), beim Einschalten
        # werden sie frei – der Cursor springt in „Skala min“, die Statuszeile sagt, dass man Grenzen eingeben kann
        _tip = ("Grenzen der Farbskala. Sie sind vorbelegt mit den automatischen Werten des Bildes und lassen sich ändern, "
                "sobald „Manuelle Skala“ eingeschaltet ist.")
        self.clim_min.setToolTip(_tip)
        self.clim_max.setToolTip(_tip)
        self.use_custom_clim.toggled.connect(self._clim_felder_aktivieren)
        self._clim_felder_aktivieren(False)
        from src.ui.steps_combo import StepsCombo
        self.color_steps_spin = StepsCombo()            # Auswahlliste (v3.15.1), Schnittstelle wie QSpinBox
        self.color_steps_spin.setToolTip("Farbskala in gleich breite Stufen teilen (z. B. 10) – zum Ablesen und für "
                                         "Berichte.\nstufenlos = Verlauf; „eigene Zahl …“ für 2–32 Stufen")
        self.color_steps_spin.valueChanged.connect(lambda *_: self._apply_color_steps(render=True))
        eval_form.addRow("Farbstufen:", self.color_steps_spin)

        eval_layout.addLayout(eval_form)

        self.eval_tree = QTreeView()
        self.eval_tree.setModel(self.eval_model)
        self.eval_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.eval_tree.customContextMenuRequested.connect(self.on_eval_context_menu)   # U127: eigenes Menü der Ergebnisliste
        self.eval_tree.selectionModel().selectionChanged.connect(self._on_eval_selection)
        kopf_zeile = QHBoxLayout()                       # Anwenderwunsch: „Liste groß“ direkt bei den Ergebnissen
        kopf_zeile.addWidget(QLabel("Ergebnisse:"))
        kopf_zeile.addStretch(1)
        self.ergebnis_gross_btn = QPushButton("Liste groß")
        self.ergebnis_gross_btn.setToolTip("Ergebnisliste in einem Fenster, das sich vergrößern lässt, zum besseren Lesen und Kopieren")
        self.ergebnis_gross_btn.clicked.connect(lambda *_: self.ergebnis_fenster_gross())
        kopf_zeile.addWidget(self.ergebnis_gross_btn)
        eval_layout.addLayout(kopf_zeile)
        eval_layout.addWidget(self.eval_tree)

        # BF1: Messliste und Pfadliste stehen im schwebenden Mess-Bedienfenster, nicht mehr in der Seitenleiste
        from src.ui.messfenster import MessFenster
        self.pfade = []
        self._pfad_aktiv = None
        self.mess_fenster = MessFenster(self)
        eval_layout.addWidget(self.mess_fenster.liste_box)       # UI3: Messliste und Pfadliste wieder in der Seitenleiste
        eval_layout.addWidget(self.mess_fenster.pfade_box)
        self.measurements_list = self.mess_fenster.messliste
        self.clear_measurements_btn = self.mess_fenster.alle_loeschen_knopf
        self.pfade_list = self.mess_fenster.pfade_list
        self.pfade_list.currentRowChanged.connect(self._pfad_zeile_gewaehlt)
        self.pfade_list.itemChanged.connect(self._pfad_haken)
        self.pfade_list.itemDoubleClicked.connect(lambda it: self.pfad_diagramm(self.pfade_list.row(it)))
        self.pfad_loeschen_btn = self.mess_fenster.pfad_loeschen_btn
        self.pfad_loeschen_btn.clicked.connect(lambda *_: self.pfad_loeschen())

        self.tabs.addTab(self._scroll_seite(self.eval_tab), "Auswertung")

        dock_container = QWidget()
        dock_layout = QVBoxLayout(dock_container)
        dock_layout.setContentsMargins(0,0,0,0)
        dock_layout.addWidget(self.tabs, 1)
        self.main_dock.setWidget(dock_container)
        self._dock_mindestbreite()
        self._dock_schrift_einrichten()                # SL1: Schrift skaliert mit der Breite der Seitenleiste
        self.addDockWidget(Qt.RightDockWidgetArea, self.main_dock)
        from src.fenster.reiter import SEITENLEISTE_START_BREITE
        self.resizeDocks([self.main_dock], [SEITENLEISTE_START_BREITE], Qt.Horizontal)   # SL1: Breite unabhängig vom Fensterstart
        self._ansicht_verlauf_init()                   # UX1: Rückgängig für Kamera/Ergebnisgröße

        self.cut_cell_checkbox = QCheckBox("True Cut-Cells")
        self.cut_cell_checkbox.setChecked(True)
        self.cut_cell_checkbox.hide()

        # Statusleiste (ab v3.8.0): dauerhaft Voxel, letzte Rechnung, GPU-Speicher
        from src.ui.meldungsflaeche import KuerzLabel          # UB1 (N103): gekürzt statt die Meldung zu verdecken
        self.sb_voxels = KuerzLabel("")
        self.sb_solve = KuerzLabel("")
        self.sb_gpu = KuerzLabel("")
        self.sb_hover = KuerzLabel("", fest=True)                     # Wert unter der Maus (Reiter Ergebnisse, ab v3.10.0)
        self.sb_modus = QLabel("  Modus: Rapid  ")
        for w in (self.sb_hover, self.sb_modus, self.sb_voxels, self.sb_solve, self.sb_gpu):
            w.setObjectName("SbItem")
            self.statusBar().addPermanentWidget(w)
            w.hide()                                   # erst sichtbar, wenn es etwas anzuzeigen gibt
        self.sb_modus.show()
        self._units_beschriften()                      # Einheiten hinter GPU, davor die Meldungsliste (feste Reihenfolge, v5)
        from src.ui.meldungsflaeche import meldungsflaeche_einbauen   # UB1 (N103): eine lesbare Meldung links, nie unter den festen Feldern
        meldungsflaeche_einbauen(self)
        from src.ui.message_log import install_message_log      # U6: Verlauf der Statuszeilen-Meldungen
        self.message_log = install_message_log(self)
        self.last_resources = None

        # Schrittleiste und Schwerkraft-Eintrag regelmäßig nachführen (billig: nur Zustandsabfragen)
        from PySide6.QtCore import QTimer
        self._step_timer = QTimer(self)
        self._step_timer.setInterval(400)
        self._step_timer.timeout.connect(self._update_steps)
        self._step_timer.start()
        self.ribbon.hoehe_angleichen()
        self._reiter_anzeigen()

    # ================================================================== Oberfläche ab v3.8.0 (dokumentation/34_ui.md)
    def _recolor_icons(self):
        """Icons der Knöpfe in der Farbe des Themes (hell/dunkel) neu zeichnen."""
        from src.ui.icons import icon
        from PySide6.QtWidgets import QToolButton
        dark = getattr(self, "is_dark", True)
        col, dis = ("#e8e8e8", "#6a6a6a") if dark else ("#333333", "#a8a8a8")
        for b in self.findChildren(QToolButton):
            n = b.property("icon_name")
            if n:
                c = "#ffffff" if b.objectName() in ("RibbonPrimary", "RibbonSuccess") else col
                b.setIcon(icon(n, c, dis))

    def _rechenkern_einrichten(self):
        """Hilfe → „Rechenkern einrichten …“ (LZ3): CalculiX vom Autor laden; ist er schon da, nur Bescheid geben."""
        from src.praezise import rechenkern_laden as RL
        if not RL.fehlt():
            from src.praezise.ccx_lauf import finde_ccx
            QMessageBox.information(self, RL.FRAGE_TITEL, f"Der Rechenkern ist bereits eingerichtet:\n{finde_ccx()}")
            return
        RL.anbieten(self, nachfragen=True)

    def _open_log(self):
        """Öffnet die Protokolldatei (N5) im Standardprogramm; ohne Datei Hinweis mit dem Ordner."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from src import protokoll
        pfad = protokoll.log_pfad()
        if os.path.isfile(pfad):
            QDesktopServices.openUrl(QUrl.fromLocalFile(pfad))
        else:
            QMessageBox.information(self, "Protokoll", f"Noch keine Protokolldatei vorhanden.\nOrdner: {os.path.dirname(pfad)}")

    def _show_shortcuts(self):
        """Einstellungen → Tastenkürzel: Belegung ansehen und ändern (v3.15.1; vorher nur eine Liste)."""
        from src.ui import shortcuts
        return shortcuts.edit(self)

    def on_hilfe(self):
        from src.ui.hilfe import hilfe_oeffnen
        return hilfe_oeffnen(self)

    # ------------------------------------------------------------------ Schrittleiste
    def _update_steps(self):
        if not hasattr(self, "step_bar"):
            return
        self._baum_pflegen_wenn_noetig()
        self._sync_gravity_item()
        beide_ = (getattr(self, "praezise_ergebnis", None) is not None and getattr(self, "computed_results", None) is not None)
        if hasattr(self, "nebeneinander_btn") and self.nebeneinander_btn.isVisibleTo(self.nebeneinander_btn.parentWidget() or self) != beide_:
            self.nebeneinander_btn.setVisible(beide_)            # UI3: „Voxel | Tet“ nur, wenn Rapid- UND Exact-Ergebnis vorliegen
        has_cad = bool(self.cad_parts)
        self._startseite_pruefen()
        has_bc = bool(self.bcs) or self.gravity_checkbox.isChecked()
        praezise = getattr(self, "modus", "schnell") == "praezise"
        pe = getattr(self, "praezise_ergebnis", None)
        # U50: Haken „Netz“ im Modus Exact für Netz/Größenfeld (Vorschau) oder ein (auch geladenes) Exact-Ergebnis,
        # Haken „Rechnen/Ergebnisse/Bericht“ ebenso – nicht nur für Voxel
        has_vox = bool(self.actors.get("voxel")) or (
            praezise and (pe is not None or getattr(self, "_praezise_netz", None) is not None))
        has_res = getattr(self, "computed_displacements", None) is not None or pe is not None
        done = set()
        if has_cad:
            done |= {"import", "material"}              # Material hat immer einen Wert (Standard: Baustahl)
        if has_bc:
            done.add("bcs")
        if has_vox:
            done.add("mesh")
        if has_res:
            done |= {"solve", "eval", "report"}
        order = ["import", "bcs", "mesh", "solve", "eval", "report"]
        current = next((k for k in order if k not in done), "eval")
        m = self.material or {}
        pf_text, pf_info = "", ""
        if has_cad and not has_res and not praezise:   # Modellprüfung (F3, Voxelkriterien) – bei sehr großen Netzen nur beim Lösen
            try:
                big = has_vox and self.actors["voxel"][0].mapper.GetInput().n_cells > 1_500_000
                # nicht während einer Rechnung (Dock gesperrt) und nur bei geändertem Modell: die Prüfung kostet ~0,5 s
                # (Teilekästen, Flächen, Gitterausrichtung) und lief bis v4.2.15 alle 400 ms – auch während der
                # Topologieoptimierung über die Ereignisschleife (Bracket 328 000 Voxel: ~40 % der Rechenzeit, Doku 33)
                rechnet = not self.main_dock.isEnabled()
                sig_ = (tuple(id(p_.get("mesh")) for p_ in self.cad_parts), tuple((b.get("key"), str(b.get("value")), str(b.get("subtype")))
                                                   for b in self.bcs), str(m),
                        self.actors["voxel"][0].mapper.GetInput().n_cells if has_vox else 0,
                        len(self.contacts or []), self.gravity_checkbox.isChecked(),
                        str((getattr(self, "grid_frame", None) or {}).get("mode")))
                cache_ = getattr(self, "_preflight_cache", None)
                if not big and (rechnet or (cache_ is not None and cache_[0] == sig_)):
                    items = cache_[1] if cache_ is not None else None
                    nf = sum(i["level"] == "fehler" for i in items or [])
                    nw = len(items or []) - nf
                    if items:
                        pf_text = "\nModellprüfung:\n" + "\n".join(f"• {i['title']}: {i['text']}" for i in items[:6])
                        pf_info = f"⚠ Modellprüfung: {nf} Fehler, {nw} Warnung(en) – Klick auf „Rechnen“ zeigt die Ursache"
                    elif items is not None:
                        pf_info = "Modellprüfung: in Ordnung"
                    big = True                               # unten nicht neu prüfen
                if not big:
                    from src.preflight import pruefe_modell
                    items = [i for i in pruefe_modell(self) if i["level"] in ("fehler", "warnung")]
                    self._preflight_cache = (sig_, items)
                    nf = sum(i["level"] == "fehler" for i in items)
                    nw = len(items) - nf
                    if items:
                        pf_text = "\nModellprüfung:\n" + "\n".join(f"• {i['title']}: {i['text']}" for i in items[:6])
                        pf_info = f"⚠ Modellprüfung: {nf} Fehler, {nw} Warnung(en) – Klick auf „Rechnen“ zeigt die Ursache"
                    else:
                        pf_info = "Modellprüfung: in Ordnung"
            except Exception:
                pass
        tips = {
            "import": "Geometrie: CAD-Modell importieren (STEP, STL, OBJ), austauschen, anpassen"
                      + (f" – {len(self.cad_parts)} Bauteil(e) geladen" if has_cad else "") + "  [Strg+1]",
            "material": f"Werkstoffe & Kontakte – Werkstoff: E = {m.get('E', '?')} MPa, ν = {m.get('nu', '?')}"
                        + (f", Re = {m['Re']} MPa" if m.get("Re") not in (None, "") else ", keine Streckgrenze hinterlegt")
                        + "  [Strg+2]",
            "bcs": f"Lasten & Lager – {len(self.bcs)} Randbedingung(en)"
                   + (" + Schwerkraft" if self.gravity_checkbox.isChecked() else "") + "  [Strg+3]",
            "mesh": ("Netz & Modus – Netz erzeugen (Exact: Vernetzen)" if praezise else "Netz & Modus – Voxelnetz erzeugen")
                    + (f" ({self.actors['voxel'][0].mapper.GetInput().n_cells:,} Voxel)".replace(",", " ")
                       if self.actors.get("voxel") and not praezise else "") + "  [Strg+4]",
            "solve": "Rechnen – Berechnung starten (F5)  [Strg+5]" + pf_text,
            "eval": "Ergebnisse ansehen, auswerten, nachrechnen  [Strg+6]",
            "report": "Bericht und Ausgabe: Rechenbericht (PDF), VTU, CSV, STEP  [Strg+7]",
        }
        key = (frozenset(done), current, tuple(sorted(tips.items())), pf_info)
        if key != getattr(self, "_steps_key", None):
            self._steps_key = key
            self.step_bar.set_state(done, current, tips)
            self.meldung_kurz_setzen(pf_info)
            self._reiter_info_aktualisieren()
            if self.modus == "praezise":                 # UA1: im Modus Exact keine Voxelangaben
                self._praezise_statusleiste()
            elif has_vox:
                self.sb_voxels.setText("  " + f"{self.actors['voxel'][0].mapper.GetInput().n_cells / 1e6:.2f}".replace(".", ",")
                                       + " Mio. Voxel  ")
                self.sb_voxels.setVisible(True)
            else:
                self.sb_voxels.setText("")
                self.sb_voxels.setVisible(False)
        self._reiter_info_aktualisieren()

    def _on_step_clicked(self, key):
        """Klick auf einen Reiter: nur umschalten; die Aktionen stehen im Band des Reiters."""
        from src.ui.ribbon import SCHLUESSEL
        self.set_reiter(SCHLUESSEL.index(key))

    # ------------------------------------------------------------------ Ressourcen nach dem Lösen
    def _evaluate_resources(self, n_voxels, solve_time, sampler):
        try:
            from src.ui.resources import evaluate, fmt_bytes, fmt_time
            import psutil
            vm = psutil.virtual_memory()
            proc = psutil.Process().memory_info().rss
            r = evaluate(n_voxels, float(self.pitch or 0.0), solve_time, sampler.peak, sampler.total,
                         sampler.free_at_end, sampler.base, ram_used=proc, ram_total=vm.total)
        except Exception as e:                       # noqa: BLE001 – Auswertung ist Zusatz
            print(f"Ressourcenauswertung nicht möglich: {e}")
            return
        self.last_resources = r
        if self.computed_results.get("converged", True):         # Rechenzeit für die Dauerschätzung merken (V3b)
            try:
                from src.ui.resources import zeit_merken
                zeit_merken(n_voxels, solve_time, len(self._load_case_numbers()), [c.get("type") for c in self.contacts],
                            self._gpu_name(), teilschritte=self.teilschritte_schaetzung())
            except Exception as e:                       # noqa: BLE001 – Zusatz, darf die Auswertung nie stören
                print(f"Rechenzeit nicht gemerkt: {e}")
        conv = "konvergiert ✓" if self.computed_results.get("converged", True) else "NICHT konvergiert ✗"
        self.sb_solve.setText(f"  Rechnung {fmt_time(solve_time)}, {conv}  ")
        self.sb_solve.show()
        if r.get("gpu_total"):
            self.sb_gpu.setText(f"  GPU {fmt_bytes(r['gpu_peak'])} / {fmt_bytes(r['gpu_total'])}  ")
            self.sb_gpu.show()
        self.sb_gpu.setToolTip(r["text"])
        self.sb_solve.setToolTip(r["text"])
        root = QStandardItem("Ressourcen der Rechnung")
        root.setEditable(False)
        root.setData("resources")
        for line in r["text"].split("\n"):
            it = QStandardItem(line)
            it.setEditable(False)
            it.setToolTip(line)
            root.appendRow(it)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "resources":
                self.eval_model.removeRow(row)
        self.eval_model.appendRow(root)
        self.eval_tree.expand(root.index())
        print("Ressourcen: " + r["text"].replace("\n", " | "))

    def on_tab_changed(self, index):
        self._bauteil_legende_aktualisieren()
        self._lager_ansicht_gewechselt()               # LR1: Lagerfenster nur im Ergebnisbild
        self.clear_selection()
        self._clear_contact_highlight()
        if hasattr(self, 'clear_measurements'):
            self.clear_measurements()
        show_setup = (index == 0)
        show_eval = (index == 1)
        
        self._reiter_an_seite_anpassen(index)         # Code, der die Dock-Seite direkt setzt, nimmt den Reiter mit
        if hasattr(self, 'ribbon'):
            self._reiter_anzeigen()                   # Gruppen des Bandes je Reiter (Doku 34, Oberfläche v5)

        # CAD is visible in BOTH tabs! (außer bei Deckkraft 0)
        self._apply_cad_visibility()
                
        # BCs are only visible in Setup Tab
        inactive = {b_.get("key") for b_ in self.bcs if not b_.get("active", True)}
        for key, acts in self.actors.items():
            if key.startswith("bc_"):
                for act in acts:
                    act.SetVisibility(show_setup and key not in inactive)
                    
        # Voxel is visible ONLY in Setup Tab! (User requested: Voxel im Setup, Deformiert in Auswertung)
        self._apply_voxel_visibility()                             # Voxelnetz: Standard je Reiter oder Haken des Nutzers
        
        # Results (deformed) only visible in Eval Tab
        if "results" in self.actors:
            for act in self.actors["results"]:
                act.SetVisibility(show_eval and not self._exploding())
        self._apply_explosion()                                   # Explosionsdarstellung (nur Auswertung)
                
        if getattr(self, 'slice_clip_actor', None) is not None:
            self.slice_clip_actor.SetVisibility(show_eval and self.clip_action_btn.isChecked())
        for act in self.actors.get("warnings", []):              # Hinweise zum Ergebnis nur in der Auswertung
            act.SetVisibility(show_eval)
        for act in self.actors.get("minmax", []) + self.actors.get("principal", []):   # Min/Max, Hauptspannungen
            act.SetVisibility(show_eval and not self._exploding())
        if not show_eval and getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)

        self.plotter.render()

    def on_pick(self, point, menue=False):
        if self._punktwahl_verarbeiten(point):               # VK1: Punkt/Kante für die Kraftrichtung
            return
        if getattr(self, "measure_btn", None) is not None and self.measure_btn.isChecked():
            self._measure_pick(point)
            return
        # Wenn im Auswertungs-Tab: Keine Flächenauswahl! Nur Punkt-Inspektor falls aktiv.
        if hasattr(self, 'tabs') and self.tabs.currentIndex() == 1:
            if getattr(self, "path_btn", None) is not None and self.path_btn.isChecked():
                try:
                    self._path_add_point(point)
                except ValueError as e:                      # MS1: kein Fehlerfenster, wenn an der Stelle kein Ergebnis liegt
                    self.statusBar().showMessage(f"Pfad nicht möglich: {e}")
                return
            if hasattr(self, 'point_inspector_btn') and self.point_inspector_btn.isChecked():
                self._process_pick(point, False, inspect_only=True)
            return
            
        if not self.cad_parts:
            return
            
        # Modifiers prüfen (CTRL für Multi-Select)
        modifiers = QApplication.keyboardModifiers()
        ctrl_pressed = bool(modifiers & Qt.ControlModifier)
        
        if menue and not ctrl_pressed:                       # U8: Rechtsklick auf Fläche → Menü „Lager/Kraft/Druck hier“
            def pick_und_menue():
                self._process_pick(point, ctrl_pressed)
                self._flaechenmenue()
            QTimer.singleShot(50, pick_und_menue)
            return
        QTimer.singleShot(50, lambda: self._process_pick(point, ctrl_pressed))

    def _process_pick(self, point, ctrl_pressed, inspect_only=False, umschalten=False, kette=False):
        from build123d import Vector
        self._last_pick_point = [float(c) for c in point]   # für Punkt-/Kantenlast (Roadmap I4.1)
        
        if not self.cad_parts: return
        
        all_faces = []
        for i, p in enumerate(self.cad_parts):
            for k, f in enumerate(p["shape"].faces() if p.get("shape") is not None else []):
                all_faces.append((f, i, k))
        if not all_faces:                       # Topologie-Form: keine CAD-Flächen (Randbedingungen bleiben)
            self.statusBar().showMessage("Topologie-Form: Flächen sind nicht wählbar – Randbedingungen am Original "
                                         "ändern (Kontextmenü: Original-Modell wiederherstellen).")
            return
                
        teil, self._pick_teil = getattr(self, "_pick_teil", None), None
        if teil is not None and any(a_[1] == teil for a_ in all_faces):       # Explosion: nur Flächen des getroffenen Bauteils
            all_faces = [a_ for a_ in all_faces if a_[1] == teil]
        closest_face, owner_part_idx, face_nr = self._deckungsgleiche_flaeche(all_faces, point)

        # 1b. Werte abfragen (Inspektor), falls Ergebnisse vorliegen
        if ("results" in self.actors and len(self.actors["results"]) > 0 
            and getattr(self, "active_scalar", None) is not None):
            try:
                # N5 (ER2): der Mapper zeigt in einer Stellung eine Kopie mit dem Teilschritt-Feld; `mapper.dataset` liefert dann noch
                # das alte Netz (Inspektor zeigte Werte des vollen Lastschritts) – deshalb die tatsächlich angezeigte Eingabe nehmen
                import pyvista as _pv
                _m = self.actors["results"][0].mapper
                # RW1: nach dem Durchschalten der Schritte (Erfassen) ist die Eingabe des Mappers bis zum nächsten Bild leer – dann
                # die Daten des Mappers nehmen (vorher: ein Klick direkt danach tat still nichts)
                _inp = _m.GetInput()
                res_mesh = _pv.wrap(_inp) if (_inp is not None and _inp.GetNumberOfPoints() > 0) else _m.dataset
                if res_mesh and self.active_scalar in res_mesh.point_data:
                    from scipy.spatial import cKDTree
                    pts_ = np.asarray(res_mesh.points, dtype=np.float64)
                    wert_ = np.asarray(res_mesh.point_data[self.active_scalar], dtype=np.float64)
                    ok_ = np.isfinite(pts_).all(axis=1) & np.isfinite(wert_.reshape(len(wert_), -1)).all(axis=1)   # MS1: nur Punkte mit Ergebnis
                    if not ok_.any():
                        self.statusBar().showMessage("Messung nicht möglich: an dieser Stelle liegt kein Ergebnis.")
                        raise _KeinErgebnis()
                    tree = cKDTree(pts_[ok_])
                    dist, idx = tree.query(point)
                    if not np.isfinite(dist) or dist > 3.0 * float(getattr(self, "pitch", 1.0) or 1.0) + 2.0:
                        self.statusBar().showMessage("Messung nicht möglich: an dieser Stelle liegt kein Ergebnis "
                                                     "(Lücke im Rechennetz).")
                        raise _KeinErgebnis()
                    val = wert_[np.flatnonzero(ok_)[idx]] * UN.feld_faktor(self.active_scalar)
                    # SI1: Klick auf die Schnittfläche – Wert im Inneren (Farbe der Schnittfläche), nicht der Außenhaut
                    innen_ = self._si_schnitt_wert(point, dist) if hasattr(self, "_si_schnitt_wert") else None
                    if innen_ is not None:
                        val = innen_
                    self.statusBar().showMessage(f"🔍 Wert an Mausposition: {val:.2f} | Fläche selektiert")
                    if inspect_only:
                        self.statusBar().showMessage(f"🔍 Wert an Mausposition: {val:.2f}")
                        if not hasattr(self, 'measurement_actors'):
                            self.measurement_actors = []
                        label_text = f"{val:.2f}"
                        
                        # N110 (a): der Messpunkt merkt sich den Materialpunkt (unverformte Lage), nicht die Raumposition
                        try:
                            p0_ = [float(x) for x in (self._si_materialpunkt(point) if innen_ is not None
                                                      else self._undeformed_point(point))]
                        except Exception:                                # noqa: BLE001 – ohne Zuordnung bleibt er an der Raumposition
                            p0_ = None
                        akt_ = self._messpunkt_aktoren(point, label_text)
                        self.measurement_actors.extend(akt_)
                        pm_ = self._pt_modell(point)
                        p_str = f"P({pm_[0]:.1f}, {pm_[1]:.1f}, {pm_[2]:.1f}): {val:.2f}"
                        self._mess_eintrag_neu(p_str, aktoren=akt_)
                        if p0_ is not None:
                            self._messpunkt_zaehler = getattr(self, "_messpunkt_zaehler", 0) + 1
                            self._mess_eintraege[-1]["punkt"] = {"name": f"Punkt {self._messpunkt_zaehler}", "p0": p0_,
                                                                 "wert_text": label_text, "innen": innen_ is not None,
                                                                 "ort": np.asarray(point, dtype=np.float64)}
                            self._messungen_sichtbarkeit()                       # MP1 (N129): bei Explosion am Bauteil zeigen
            except _KeinErgebnis:
                pass                                                    # Meldung steht schon in der Statuszeile
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.statusBar().showMessage(f"Fehler bei Punktmessung: {e}")
                
        if inspect_only:
            return
            
        # FW1 (N14): Klick auf eine Stelle, an der Flächen mehrerer Bauteile übereinander liegen und von denen schon eine gewählt
        # ist: derselbe Klick wählt die andere DAZU (vorher ersetzte er die Auswahl – „sobald ich die andere anwähle, ist die
        # eine wieder weg“); sind alle gewählt, nimmt der Klick alle heraus. Ohne Strg-Taste, weil der Nutzer sie nicht kennt.
        stapel = getattr(self, "_pick_stapel", None)
        if umschalten and not ctrl_pressed and not kette and stapel and any((f["hash"], f.get("part_idx")) in stapel for f in self.selected_faces):
            ctrl_pressed = True

        # Invariante ID der Fläche
        hash_str = face_hash(closest_face)
        
        # Toggle Logik (FW1: Schlüssel = Hash UND Bauteil – zwei gleich große Flächen gleicher Lage in zwei Bauteilen, z. B. Stange
        # Ø12 auf Bohrungsgrund Ø12, haben denselben Hash; vorher galt mit der einen auch die andere als gewählt)
        is_already_selected = any(f["hash"] == hash_str and f.get("part_idx") == owner_part_idx for f in self.selected_faces)

        if kette:                                            # B1: Doppelklick wählt die Flächenkette (Radienkette)
            if not ctrl_pressed:
                self.selected_faces.clear()
            bekannt = {(f["hash"], f.get("part_idx")) for f in self.selected_faces}
            n_kette = 0
            for f_, k_ in self._flaechenkette(owner_part_idx, face_nr, closest_face):
                h_ = face_hash(f_)
                n_kette += 1
                if (h_, k_) not in bekannt:
                    bekannt.add((h_, k_))
                    self.selected_faces.append({"face": f_, "hash": h_, "mesh": face_to_polydata(f_), "part_idx": k_})
            self.update_selection_visuals()
            self.statusBar().showMessage(f"Flächenkette: {n_kette} Fläche(n) gewählt, insgesamt {len(self.selected_faces)}.")
            return
        if umschalten and not ctrl_pressed and is_already_selected:      # B1: zweiter Klick wählt die Fläche ab
            self.selected_faces = [f for f in self.selected_faces if not (f["hash"] == hash_str and f.get("part_idx") == owner_part_idx)]
            self.update_selection_visuals()
            return
        
        if not ctrl_pressed:
            hinweis_ = getattr(self, "_pick_hinweis", "")           # FW1: clear_selection zeigt sonst den Hinweis schon (und verbraucht ihn)
            self.clear_selection()
            self._pick_hinweis = hinweis_
            
        if is_already_selected and ctrl_pressed:
            # Deselect (KT1: liegen an der Stelle mehrere gewählte Flächen deckungsgleich, gehen alle zusammen heraus)
            weg = (getattr(self, "_pick_abwahl", None) or set()) | {(hash_str, owner_part_idx)}
            self.selected_faces = [f for f in self.selected_faces if (f["hash"], f.get("part_idx")) not in weg]
        elif not is_already_selected:
            # Select
            face_mesh = face_to_polydata(closest_face)
            self.selected_faces.append({
                "face": closest_face,
                "hash": hash_str,
                "mesh": face_mesh,
                "part_idx": owner_part_idx
            })
            
        self.update_selection_visuals()
        
    def _deckungsgleiche_flaeche(self, all_faces, point):
        """KT1 (N9): nächste Fläche am Pickpunkt → (Fläche, Bauteilnummer, Flächennummer). Liegen Flächen verschiedener Bauteile
        deckungsgleich übereinander (Stirnfläche der Stange auf dem Bohrungsgrund, Kontaktflächen allgemein), hätte `min` immer
        das Bauteil mit der kleineren Nummer genommen und die Fläche des anderen wäre nie wählbar gewesen. Jetzt: je Bauteil die
        nächste Fläche; liegen mehrere gleich nah (≤ 0,02 mm, FW1), wählt der Klick die erste davon, die
        noch nicht gewählt ist – ein zweiter Klick (Strg) an derselben Stelle nimmt also die Fläche des anderen Bauteils dazu."""
        from build123d import Vector
        p = Vector(point)
        je_teil = {}
        for item in all_faces:
            d = item[0].distance_to(p)
            if item[1] not in je_teil or d < je_teil[item[1]][0]:
                je_teil[item[1]] = (d, item)
        tr = getattr(self, "_pick_treffer", None)           # FW1: das getroffene Bauteil nimmt die Fläche des Anzeigenetzes (= Hover)
        if tr is not None and tr[1] in je_teil and np.allclose(tr[0], np.asarray(point, dtype=np.float64), atol=1e-6):
            treffer = next((it for it in all_faces if it[1] == tr[1] and it[2] == tr[2]), None)
            if treffer is not None:
                je_teil[tr[1]] = (min(je_teil[tr[1]][0], treffer[0].distance_to(p)), treffer)
        d_min = min(d for d, _ in je_teil.values())
        tol = 0.02          # FW1: Rundflächen liegen im Netz um die Sehnenabweichung (bis ~0,01 mm) neben der echten Fläche; 1e-4 erkannte
                            # aufeinanderliegende Zylinder (Bolzen in Bohrung) nicht, die Fläche des anderen Bauteils war nie wählbar
        nah = [it for d, it in sorted(je_teil.values(), key=lambda x: (x[1][1])) if d <= d_min + tol]
        if len(nah) > 1:
            gewaehlt = {(f["hash"], f.get("part_idx")) for f in getattr(self, "selected_faces", [])}
            frei = [it for it in nah if (face_hash(it[0]), it[1]) not in gewaehlt]
            namen = self._part_names()
            self._pick_hinweis = ("Hier liegen Flächen von " + " und ".join(f"„{namen[it[1]]}“" for it in nah)
                                  + " übereinander – nochmal an dieselbe Stelle klicken wählt die andere dazu, ein weiterer Klick nimmt alle wieder heraus.")
            self._pick_abwahl = None if frei else {(face_hash(it[0]), it[1]) for it in nah}      # alle schon gewählt: Klick wählt alle ab
            self._pick_stapel = {(face_hash(it[0]), it[1]) for it in nah}      # (Hash, Bauteil)
            return (frei or nah)[0]
        self._pick_abwahl = None
        self._pick_stapel = None
        return nah[0]

    def _flaechenkette(self, teil, nr, face):
        """Flächenkette der Fläche Nr. `nr` des Bauteils `teil` → [(Fläche, Bauteilnummer)] (nur die Fläche selbst, wenn sie
        keine Rundung ist). Die tangentialen Nachbarpaare werden je Körper einmal berechnet."""
        from src.geometry import stl_import as SI
        shape = self.cad_parts[teil]["shape"]
        cache = self.__dict__.setdefault("_kette_cache", {})
        if id(shape) not in cache:
            paare, radius = SI.tangentiale_flaechenpaare(shape.wrapped)
            cache[id(shape)] = (paare, radius, list(shape.faces()))
        paare, radius, flaechen = cache[id(shape)]
        if len(radius) != len(flaechen):
            return [(face, teil)]
        return [(flaechen[i], teil) for i in SI.flaechenkette(nr, paare, radius)]

    def clear_selection(self):
        self.selected_faces.clear()
        self.update_selection_visuals()
        
    def update_selection_visuals(self):
        # Alte Selection Actors löschen
        for act in self.selected_actors:
            self.plotter.remove_actor(act)
        self.selected_actors.clear()
        
        # Neue zeichnen. Die Auswahl bleibt immer orange (Entscheid des Nutzers 05.11.: die Kontaktfarben Blau/Orange gehören
        # nur an die Kontaktflächen im Kontakt-Reiter, nicht an die Auswahl; U118-Änderung zurückgenommen).
        for f in self.selected_faces:
            act = self.plotter.add_mesh(f["mesh"], color="orange", opacity=1.0, show_edges=True, line_width=4, edge_color="orange", reset_camera=False)
            if self.clip_action_btn.isChecked():
                act.mapper.AddClippingPlane(self.clip_plane)
            act.SetPosition(*self._versatz_teil(f.get("part_idx")))      # Explosion im Setup: wandert mit dem Bauteil
            self.selected_actors.append(act)
            
        self.plotter.render()
        if hasattr(self, "_netz_auswahl_live"):                  # UA8/U115: offener Netzdialog zeigt die Auswahl mit
            self._netz_auswahl_live()
        self._baugruppe_auswahl_live()                           # TO3: offenes Baugruppen-Fenster der Topologie
        self._bauteil_legende_aktualisieren()                    # TB2 (N56): Legende nennt „ausgewählte Fläche“ (orange)
        self._bedienfenster_auswahl_live()                       # BF2: offene Bedienfenster (Lager, Last, Kontakt …) zeigen die Auswahl mit
        num = len(self.selected_faces)
        hinweis, self._pick_hinweis = getattr(self, "_pick_hinweis", ""), ""         # KT1: Hinweis auf deckungsgleiche Flächen
        self.statusBar().showMessage((f"{num} Fläche(n) ausgewählt." + (" " + hinweis if hinweis else "")) if num > 0 else "Bereit")
        
    def _selection_center(self):
        faces = getattr(self, "selected_faces", None) or []
        if not faces:
            return [0.0, 0.0, 0.0]
        c = self._pt_modell(np.mean([np.asarray(f["mesh"].center) for f in faces], axis=0))   # angezeigt: Modellsystem
        return [round(float(v), 3) for v in c]


    def _has_result(self):
        if getattr(self, "modus", "schnell") == "praezise" and getattr(self, "praezise_ergebnis", None) is not None:
            return bool(self.cad_parts)                          # OP2: Exact-Ergebnis lässt sich als Variante speichern
        return getattr(self, "computed_displacements", None) is not None and bool(self.actors.get("voxel")) and bool(self.cad_parts)

    def _mark_modified(self, grund=""):
        """Projekt hat ungespeicherte Änderungen (Sternchen im Fenstertitel, Rückfrage beim Schließen). Zentrale Stelle
        für Rückgängig/Wiederholen: der zuvor gemerkte Modellzustand kommt mit einer Beschriftung auf den Stapel."""
        self.setWindowModified(True)
        self._ru_buchen(grund)

    def _set_results_stale(self, stale, reason=""):
        self._results_stale = bool(stale)
        if not stale:
            self._ru_ergebnis_merken()          # U2: das Ergebnis gilt für diesen Modellzustand (Prüfsumme für Rückgängig)
        band = getattr(self, "stale_band", None)
        if band is None:
            return
        if stale:
            band.setToolTip(reason or "")
            band.show()
        else:
            band.hide()

    def _mark_results_stale(self, reason=""):
        """Modell/Werkstoff/Randbedingung/Kontakt nach der Rechnung geändert: Ergebnis bleibt sichtbar, trägt aber das
        gelbe Band „Ergebnis veraltet – neu rechnen“. Ohne Ergebnis nur „geändert“ vermerken."""
        self._mark_modified(reason)
        if getattr(self, "praezise_ergebnis", None) is not None:       # PR7: das Exact-Ergebnis veraltet ebenso
            self._praezise_stale = True
        if getattr(self, "computed_results", None) is not None:
            self._set_results_stale(True, reason)
        if hasattr(self, "_praezise_band"):
            self._praezise_band()
            if self.modus == "praezise" and getattr(self, "praezise_ergebnis", None) is not None:
                self.stale_band.setToolTip(reason or "")

    def _invalidate_results(self, reason=""):
        """Ergebnis verwerfen (z. B. nach neuem Voxelnetz: Knotenzahl passt nicht mehr). Räumt Ergebnisse,
        Anzeige-Zwischenspeicher, Ergebnis-Actors und Hinweise auf."""
        had = getattr(self, "computed_results", None) is not None or bool(self.actors.get("results"))
        if getattr(self, "modus", "schnell") == "praezise":
            self._praezise_ergebnis_verwerfen()          # PR7: im Modus Exact gilt „verwerfen“ für das Exact-Ergebnis
        self._solve_cache_leeren(reason)                 # neues Netz bzw. Abbruch: Zwischenspeicher der Rechnung (Z1) gilt nicht mehr
        self.computed_results = None
        self.computed_displacements = None
        self.load_case_results = {}
        self.result_surface = None
        self._geom_key = None
        self._cad_result_cache = None
        self._singularity_cache = None
        self._result_version = getattr(self, "_result_version", 0) + 1
        if getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)
        self._clear_result_warnings()
        for key in ("results", "minmax", "principal", "explode", "path", "pfade"):
            for act in self.actors.pop(key, []):
                self.plotter.remove_actor(act)
        self._submodell_alle_entfernen()                 # Submodell-Ergebnisse gehören zum verworfenen Gesamtergebnis (B2)
        self._path_points = []
        self._path_line = None
        for row in range(self.eval_model.rowCount() - 1, -1, -1):      # Ergebniszeilen im Auswertungsbaum (Netz bleibt)
            if str(self.eval_model.item(row).data()) in ERGEBNIS_ZEILEN:
                self.eval_model.removeRow(row)
        for attr in ("slice_clip_actor",):
            act = getattr(self, attr, None)
            if act is not None:
                try:
                    self.plotter.remove_actor(act)
                except Exception:  # noqa: BLE001 – Actor evtl. schon entfernt
                    pass
            setattr(self, attr, None)
        for attr in ("warped_cad", "solid_result_mesh", "active_scalar"):
            if hasattr(self, attr):
                delattr(self, attr)
        self.clear_measurements()
        self.result_combo.setEnabled(False)
        self.snapshot_btn.setEnabled(False)
        self.yield_lamp.hide()
        try:
            self._update_load_case_selector()
        except Exception:  # noqa: BLE001 – Auswahl nur Komfort
            pass
        self._set_results_stale(False)
        if had:
            self.statusBar().showMessage(f"Ergebnis verworfen{': ' + reason if reason else ''} – bitte neu rechnen.")

    def _show_error_dialog(self, title, short_text, details):
        """Fehler als Dialog (H7): Kurztext + einklappbarer Traceback („Details einblenden“), statt Statuszeile."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle(title)
        box.setText(short_text)
        if details:
            box.setDetailedText(details)
        box.setStandardButtons(QMessageBox.Ok)
        box.exec()

    def on_save_snapshot(self, name=None, ziel_ordner=None):
        """Aktuelles Ergebnis + Modell + Aufbau als Variante im Projektordner ablegen. name: ohne Rückfrage (z. B.
        Lastfälle vergleichen). ziel_ordner (SP1): anderer Ordner statt <Projekt>\\varianten, z. B. der temporäre Ordner
        von „Alle vergleichen“ – dann weder Projektdatei noch Rückfrage nötig. Rückgabe: Kennung der Variante oder None."""
        if getattr(self, "modus", "schnell") == "praezise" and getattr(self, "praezise_ergebnis", None) is not None:
            return self._praezise_variante_speichern(name, ziel_ordner=ziel_ordner)     # OP2: Variante aus dem Exact-Ergebnis
        if getattr(self, "computed_displacements", None) is None or not self.actors.get("voxel") or not self.cad_parts:
            QMessageBox.information(self, "Zwischenspeichern", "Es liegt kein Ergebnis auf einer CAD-Geometrie vor.")
            return
        if not self._ram_freimachen_wenn_knapp():            # SP1 (N10): knapp → erst freigeben, sonst sauber abbrechen
            QMessageBox.warning(self, "Arbeitsspeicher knapp",
                                "Es sind weniger als 1,5 GB Arbeitsspeicher frei – die Variante wird nicht gespeichert, "
                                "damit das Programm nicht abstürzt.\nBitte andere Programme schließen und noch einmal versuchen.")
            return None
        if not self.project_file and ziel_ordner is None:
            if QMessageBox.question(self, "Zwischenspeichern",
                                    "Varianten werden im Projektordner abgelegt.\nProjekt jetzt speichern?") != QMessageBox.Yes:
                return
            if not self.save_project_files():
                return
        import os
        from PySide6.QtWidgets import QInputDialog
        from src.postprocessing.result_snapshot import ResultStore, project_store_dir
        store = ResultStore(ziel_ordner or project_store_dir(self.project_file))
        if name is None and ziel_ordner is None and len(getattr(self, "load_case_results", {}) or {}) >= 2 \
                and self.load_case_combo.count() >= 2:
            return self._save_load_case_snapshots(f"Variante {len(store.list()) + 1}")
        if name is None:
            name, ok = QInputDialog.getText(self, "Ergebnis zwischenspeichern", "Name der Variante:",
                                            text=f"Variante {len(store.list()) + 1}")
            if not ok or not name.strip():
                return None
        voxel_mesh = self.actors["voxel"][0].mapper.GetInput()
        if "Verschiebung" not in voxel_mesh.point_data:      # Felder werden in update_results_visualization gesetzt
            self.update_results_visualization()
            voxel_mesh = self.actors["voxel"][0].mapper.GetInput()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.statusBar().showMessage("Variante wird gespeichert (Knotenfeld kodieren)…")
        QApplication.processEvents()
        try:
            # Format 2: Knotenfeld + Voxelbelegung + CAD-Triangulierung statt fertiger Fläche – die Vergleichsansicht
            # baut die Fläche wie die Hauptansicht neu auf und kann schneiden (dokumentation/29_ergebnis_export.md)
            materials = [(float(self._part_material(i)["E"]), float(self._part_material(i)["nu"]))
                         for i in range(len(self.cad_parts))]
            setup = self._collect_project_data(os.path.basename(self.cad_path))
            R_ = self._grid_R()
            vid = store.add(None, name.strip(), E=float(self.material["E"]), nu=float(self.material["nu"]),
                      setup=setup, model_file=self.cad_path, voxel_mesh=self._snapshot_mesh_im_rahmen(voxel_mesh),
                      part_meshes=[p["mesh"] for p in self.cad_parts], materials=materials,
                      pitch=float(self.pitch or 1.0), contact=(self.computed_results or {}).get("contact"),
                      extra_meta=({"grid_R": R_.tolist()} if not GF.ist_einheit(R_) else None))
        except Exception as e:
            import traceback
            traceback.print_exc()
            QMessageBox.critical(self, "Zwischenspeichern fehlgeschlagen", str(e))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._mapper_feldcache_freigeben()               # SP1 (N10): Felder der abgelegten Lastfälle nicht festhalten
        if ziel_ordner is None:
            self.statusBar().showMessage(f"Variante '{name.strip()}' gespeichert – {len(store.list())} Varianten im Ordner "
                                         f"({store.disk_usage() / 2**20:.1f} MB)")
        return vid

    def _snapshot_mesh_im_rahmen(self, voxel_mesh):
        """Schnappschuss und Vergleich rechnen im Rahmen (Geometrie, Verschiebung und Komponenten gehören zusammen,
        R steht in der Meta-Datei der Variante, Doku 20/29). Die Anzeige-Felder des Voxelnetzes tragen die
        Komponenten im Modellsystem; hier werden sie für die Ablage in den Rahmen zurückgedreht (Kopie)."""
        R = self._grid_R()
        if GF.ist_einheit(R):
            return voxel_mesh
        from src.postprocessing.result_snapshot import STRESS_TENSOR, STRAIN_TENSOR
        vm = voxel_mesh.copy(deep=False)
        pd = voxel_mesh.point_data
        if all(n in pd for n in STRESS_TENSOR):
            a = GF.tensor_ins_modell(np.stack([np.asarray(pd[n], dtype=np.float64) for n in STRESS_TENSOR], axis=1), R.T)
            for i, n in enumerate(STRESS_TENSOR):
                vm.point_data[n] = np.ascontiguousarray(a[:, i]).astype(np.asarray(pd[n]).dtype)
        if all(n in pd for n in STRAIN_TENSOR):
            a = GF.dehnung_ins_modell(np.stack([np.asarray(pd[n], dtype=np.float64) for n in STRAIN_TENSOR], axis=1), R.T)
            for i, n in enumerate(STRAIN_TENSOR):
                vm.point_data[n] = np.ascontiguousarray(a[:, i]).astype(np.asarray(pd[n]).dtype)
        return vm

    def on_compare_results(self, ordner=None, temporaer=False):
        """Vergleichsfenster. ordner: statt des Variantenordners des Projekts (SP1: „Alle vergleichen“ legt die Lastfälle nur
        in einem temporären Ordner ab; temporaer=True → Ordner wird beim Schließen des Fensters gelöscht)."""
        import os
        from src.postprocessing.compare_window import CompareWindow
        from src.postprocessing.result_snapshot import project_store_dir
        if ordner:
            folder = ordner
        elif self.project_file:
            folder = project_store_dir(self.project_file)
        else:
            folder = QFileDialog.getExistingDirectory(self, "Variantenordner wählen (…\\<Projekt>\\varianten)")
            if not folder:
                return
        os.makedirs(folder, exist_ok=True)
        self._compare_window = CompareWindow(folder, self, load_setup_callback=self.load_project_file,
                                             style_sheet=self.styleSheet(), bg_white=getattr(self, "_bg_is_white", False))
        if temporaer:
            self._compare_window.temp_ordner = folder
        self._compare_window.show()

    # ------------------------------------------------------------------ Screenshot
    # ------------------------------------------------------------------ Modellprüfung vor dem Lösen (F3)
    def _preflight_check(self, ask=True):
        """Modellprüfung (src/preflight.py). False = nicht rechnen (Fehler, oder Warnungen und Nutzer sagt „Nein“)."""
        # Der Wandstärken-Hinweis (GPU, ~0,5 s) hält kurz GPU-Speicher; die Prüfung des freien Speichers soll ihn nicht
        # als belegt sehen
        self.wait_thin_wall_check(timeout=30.0)
        try:
            from src.preflight import pruefe_modell
            items = pruefe_modell(self)
        except Exception as e:                          # die Prüfung darf das Lösen nie verhindern
            print(f"Modellprüfung nicht möglich: {e}")
            return True
        self._preflight_items = items
        self._preflight_jump_key = None
        fehler = [i for i in items if i["level"] == "fehler"]
        warn = [i for i in items if i["level"] == "warnung"]
        fmt = lambda lst: "\n".join(f"• {i['title']}: {i['text']}" for i in lst)      # noqa: E731
        for it in items:
            if it.get("bc_key"):
                self._preflight_jump_key = it["bc_key"]
                break
        if fehler or (warn and ask):
            self._jump_to_bc_key(getattr(self, "_preflight_jump_key", None))
        if fehler:
            self._show_error_dialog("Modellprüfung: Rechnung nicht möglich", fmt(fehler)
                                    + ("\n\nWeitere Warnungen:\n" + fmt(warn) if warn else ""), "")
            self.statusBar().showMessage(f"Modellprüfung: {fehler[0]['title']} – Rechnung nicht gestartet")
            return False
        if warn and ask:
            answer = QMessageBox.question(self, "Modellprüfung: Warnungen",
                                          fmt(warn) + "\n\nTrotzdem rechnen?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if answer != QMessageBox.Yes:
                return False
        return True

    # ------------------------------------------------------------------ Export (VTU / CSV, F5)
    def _export_veraltet_ok(self):
        """U130: Ist das Ergebnis veraltet (Modell nach der Rechnung geändert), vor dem Export fragen – der Bericht sperrt
        in diesem Fall ganz, der Export soll nicht stillschweigend ein altes Ergebnis schreiben."""
        if not (getattr(self, "_results_stale", False) or getattr(self, "_praezise_stale", False) and self._praezise_anzeige_aktiv()):
            return True
        antwort = QMessageBox.question(
            self, "Ergebnis veraltet",
            "Das Ergebnis ist veraltet: Modell, Werkstoff, Randbedingung oder Kontakt wurden nach der Rechnung geändert.\n\n"
            "Die exportierten Werte gehören zum alten Modellzustand. Trotzdem exportieren?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return antwort == QMessageBox.Yes

    def _export_grid(self):
        """(Gitter mit Ergebnisfeldern, Feldnamen) oder None mit Meldung."""
        if not self._has_result() or not self.actors.get("voxel"):
            QMessageBox.information(self, "Exportieren", "Es liegt noch kein Ergebnis vor – bitte zuerst rechnen.")
            return None
        if not self._export_veraltet_ok():
            return None
        from src.postprocessing.export import build_result_grid
        try:
            return build_result_grid(self.actors["voxel"][0].mapper.GetInput(), self.computed_results)
        except ValueError as e:
            QMessageBox.warning(self, "Exportieren", str(e))
            return None

    def on_export_vtu(self):
        if self._praezise_anzeige_aktiv():              # PR8: Tet10-Netz mit allen Feldern der Exact-Rechnung
            return self._praezise_export_vtu()
        res = self._export_grid()
        if res is None:
            return
        base = os.path.splitext(self.project_file or self.cad_path or "ergebnis")[0] + ".vtu"
        path, _ = QFileDialog.getSaveFileName(self, "Ergebnis als VTU exportieren (ParaView)", base, "VTK-Netz (*.vtu)")
        if not path:
            return
        if not path.lower().endswith(".vtu"):
            path += ".vtu"
        try:
            res[0].save(path)
        except Exception as e:
            QMessageBox.critical(self, "Exportieren", f"VTU konnte nicht geschrieben werden:\n{e}")
            return
        self.statusBar().showMessage(f"VTU exportiert: {path} ({len(res[1])} Felder)")

    def on_export_csv(self):
        if self._praezise_anzeige_aktiv():
            return self._praezise_export_csv()
        res = self._export_grid()
        if res is None:
            return
        base = os.path.splitext(self.project_file or self.cad_path or "ergebnis")[0] + ".csv"
        path, _ = QFileDialog.getSaveFileName(self, "Knotenfelder als CSV exportieren", base, "CSV (*.csv)")
        if not path:
            return
        from src.postprocessing.export import export_csv
        try:
            n = export_csv(res[0], None, path)
        except Exception as e:
            QMessageBox.critical(self, "Exportieren", f"CSV konnte nicht geschrieben werden:\n{e}")
            return
        self.statusBar().showMessage(f"CSV exportiert: {path} ({n} Zeilen)")

    def on_screenshot(self):
        from src.screenshot import save_view_screenshot, default_screenshot_dir
        gz = getattr(self, "clip_gizmo", None)
        was_visible = gz is not None and gz.visible
        base = os.path.splitext(os.path.basename(self.project_file or self.cad_path or "ansicht"))[0]
        path = save_view_screenshot(
            self, self.plotter, default_screenshot_dir(self.project_file), base,
            before=(lambda: gz.set_visible(False)) if was_visible else None,      # Schnitt-Werkzeug nicht im Bild
            after=(lambda: gz.set_visible(True)) if was_visible else None)
        if path:
            self.statusBar().showMessage(f"Screenshot gespeichert: {path} (auch in der Zwischenablage)")

    def _reset_eval_settings(self):
        """Auswertung auf Standard (bei „Neu“ und beim Laden/Importieren eines Projekts; bis v3.15.0 blieben z. B. die
        manuelle Farbskala und die Farbstufen des vorigen Projekts stehen – Wunsch Nutzer)."""
        self.topology_result = None
        self.topology_zwischenstand = None
        self._topology_backup = None
        self._opacity_defaults_done = False
        self._rotation_ref = None
        self.load_case_names = None
        self.load_case_materials = None             # MS2: Werkstoff je Lastfall (Materialstudie)
        self._path_line = None
        self._path_points = []
        self.pfade_zuruecksetzen()                  # ER1 (N3): gespeicherte Pfade gehören zum Projekt
        self.load_case_results = {}
        self.gravity_load_cases = None
        self.gravity_schritte = None
        self._extra_case_columns = 0
        self._sync_load_case_columns()
        self._koerper_aus().clear()                      # UA4: alle Körper wieder zeigen, Zwischenbilder verwerfen
        self._wg_cache = None
        for btn in ("anim_btn", "path_btn", "point_inspector_btn", "principal_btn", "explode_btn", "edges_btn"):
            b = getattr(self, btn, None)
            if b is not None and b.isChecked():
                b.blockSignals(True); b.setChecked(False); b.blockSignals(False)
        widgets = [self.scale_spinbox, self.use_custom_clim, self.clim_min, self.clim_max, self.color_steps_spin,
                   self.cad_result_checkbox, self.warnings_checkbox, self.minmax_btn]
        for w_ in widgets:
            w_.blockSignals(True)
        self.scale_spinbox.setValue(1)
        self.use_custom_clim.setChecked(False)
        self.skala_grenzen = {}                                  # AB1 (N115): gemerkte Grenzen gehören zum Projekt
        self.clim_min.setValue(0.0)
        self.clim_max.setValue(200.0)
        self.color_steps_spin.setValue(0)
        self.cad_result_checkbox.setChecked(True)
        self.warnings_checkbox.setChecked(True)
        self.minmax_btn.setChecked(True)
        for w_ in widgets:
            w_.blockSignals(False)
        self._clim_felder_aktivieren(False)                      # AN1 (N111)
        self.result_combo.blockSignals(True)
        i = self.result_combo.findText("Spannung Von-Mises (MPa)")
        if i >= 0:
            self.result_combo.setCurrentIndex(i)
        self.result_combo.blockSignals(False)
        self._sync_result_selectors()
        self._update_load_case_selector()
        
    # AB1 (N115): zuletzt eingegebene Grenzen der manuellen Skala je Größe merken (im Projekt gespeichert)
    def _clim_schluessel(self):
        return str(self.result_combo.currentText())

    def _clim_merken(self):
        """Eingegebene Grenzen der aktuellen Größe merken (nur bei eingeschalteter manueller Skala und gültigen Grenzen)."""
        if not self.use_custom_clim.isChecked() or self.clim_max.value() <= self.clim_min.value():
            return
        if getattr(self, "skala_grenzen", None) is None:
            self.skala_grenzen = {}
        neu = [float(self.clim_min.value()), float(self.clim_max.value())]
        if self.skala_grenzen.get(self._clim_schluessel()) != neu:
            self.skala_grenzen[self._clim_schluessel()] = neu
            self.setWindowModified(True)

    def _clim_gemerkt_setzen(self):
        """Felder mit den gemerkten Grenzen der aktuellen Größe belegen; True, wenn welche da waren."""
        g = (getattr(self, "skala_grenzen", None) or {}).get(self._clim_schluessel())
        if not g or g[1] <= g[0]:
            return False
        for f_, v_ in ((self.clim_min, g[0]), (self.clim_max, g[1])):
            f_.blockSignals(True)
            f_.setValue(float(v_))
            f_.blockSignals(False)
        return True

    def _clim_eingegeben(self, *_):
        self._clim_merken()
        self.update_clim_only()

    def _clim_umgeschaltet(self, *_):
        """Manuelle Skala an: zuletzt eingegebene Grenzen dieser Größe wieder einsetzen (sonst die sichtbaren Werte)."""
        if self.use_custom_clim.isChecked():
            self._clim_gemerkt_setzen()
        self.update_clim_only()

    def _clim_felder_aktivieren(self, an):
        """AN1 (N111): Felder „Skala min/max“ nur bei eingeschalteter manueller Skala bedienbar; beim Einschalten Hinweis."""
        for f_ in (self.clim_min, self.clim_max):
            f_.setEnabled(bool(an))
        if an and self.isVisible():
            try:
                self.clim_min.setFocus()
                self.clim_min.selectAll()
                self.statusBar().showMessage("Manuelle Skala: Grenzen „Skala min“ und „Skala max“ eingeben "
                                             "(vorbelegt mit den automatischen Werten).")
            except Exception:                                  # noqa: BLE001 – nur Hinweis
                pass

    @staticmethod
    def _scroll_seite(seite):
        """Seite des Seitenmenüs in einen Rollbereich: ihre Mindestgröße (lange Auswahllisten, Haken mit langem Text) darf
        das Seitenmenü nicht breiter als das Fenster machen (bis v4.2.21 schob es sich halb aus dem Bild)."""
        from PySide6.QtWidgets import QScrollArea, QFrame
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(seite)
        from src.ui.leiste import seite_ohne_waagrechte_leiste     # UI1 (T03): keine waagrechte Rollleiste
        seite_ohne_waagrechte_leiste(sa, seite)
        return sa

    def _dock_mindestbreite(self):
        """Auswahllisten im Seitenmenü schrumpfen lassen und eine kleine Mindestbreite setzen."""
        for cb in self.tabs.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        # UB1 (N101): Seite „Auswertung“: Auswahlfelder immer so breit wie ihr längster Eintrag („Kontaktdruck“ statt „Konta▾“,
        # sonst wurden die beiden Ergebnisfelder auf 55 und 83 px gedrückt, obwohl 104 px Mindestbreite nötig sind); reicht die
        # Breite für Beschriftung und Feld nebeneinander nicht, steht die Beschriftung über dem Feld (WrapLongRows) – das Feld
        # nutzt dann die ganze Breite. Die Felder wachsen mit (kein Abstand zwischen Beschriftung und kleinem Feld).
        from src.ui.seitenleiste_felder import combo_lesbar
        for cb in self.eval_tab.findChildren(QComboBox):
            combo_lesbar(cb)
        for form in self.eval_tab.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.main_dock.setMinimumWidth(240)            # SL1: schmaler möglich, die Schrift schrumpft mit

    def _select_bc_subtype(self, combo, options, subtype):
        """Typ im Formular wählen (M5): unbekannter/umbenannter Typ erscheint als eigener Eintrag „… (unbekannt)“,
        damit das Formular nicht still „Index 0“ zeigt und Speichern den Typ nicht unbemerkt ändert."""
        subtype = SUPPORT_LEGACY_SUBTYPES.get(subtype, subtype)    # früherer Text des Scharnier-Lagers (H5)
        try:
            combo.setCurrentIndex(list(options).index(subtype))
        except ValueError:
            combo.addItem(f"{subtype} (unbekannt)")
            combo.setCurrentIndex(combo.count() - 1)
            combo.setToolTip("Dieser Typ ist in dieser Programmversion nicht bekannt. Anwenden würde ihn ersetzen.")

    # ------------------------------------------------------------------ Randbedingung im Baum hervorheben
    BC_HIGHLIGHT_COLOR = (1.0, 0.83, 0.0)      # Gelb: kommt sonst nicht vor (rot Kraft, grün Lager, orange Auswahl)
    BC_DIM_OPACITY = 0.3                       # übrige Randbedingungen blass

    def on_solve(self, case=None):
        """case: nur diesen Lastfall rechnen (Pfeil am Knopf „Rechnen“), None = alle Lastfälle."""
        self._solve_only_case = None if case is None else int(case)
        if not self.pruefliste_vor_rechnen():            # UX1: Prüfliste statt einzelner Popups
            return
        if self._frage_zwischenschritte() is None:      # GW2: Startfrage „Zwischenschritte rechnen?“ (Abbrechen)
            return
        if self.modus == "praezise":                    # PR7: Tetraedernetz + CalculiX im Hintergrund
            return self.on_solve_praezise(case)
        return self._rapid_rechnen()

    def zwischenschritte_moeglich(self):
        """GW2: Gibt es bei dieser Rechnung Zwischenschritte (Stellungen)? Exact immer; Rapid nur mit Kontakt reibungsfrei/
        Reibung (ohne Kontakt ist Rapid linear: jeder Zwischenstand ist das Endergebnis × Anteil, nichts zu rechnen)."""
        if self.modus == "praezise":
            return True
        return any(c.get("active", True) and c.get("type") in ("frictionless", "frictional") for c in (self.contacts or []))

    def zwischenschritte_plan(self):
        """EF1 (N134/N144): Soll die Startfrage „Zwischenschritte“ kommen, und wie viele Zwischenschritte rechnet das Programm
        ohnehin? Rückgabe dict(frage=bool, n_auto=int oder None, grund=str).
        * keine Frage, wenn es keine Zwischenschritte gibt (Exact linear ohne Kontakt: 0 Inkremente, N144; Rapid ohne
          gleitenden Kontakt) oder
        * wenn das Programm bei langem Gleitweg ohnehin selbst mindestens so viele Schritte wählt, wie die feinste Antwort
          (ZWISCHEN_TEILE_FEIN) verlangt (Schnapphaken 3 mm: 28 Schritte bei Antwort „5“, N134).
        n_auto: voraussichtliche Zahl der Teilschritte je Lastschritt aus dem Weg der Wegvorgaben (Weg / Voxelkante, wie
        der Löser, GROSS_TEILWEG = 1 Voxel), None ohne Wegvorgabe oder ohne Voxelnetz."""
        if not self.zwischenschritte_moeglich():
            return dict(frage=False, n_auto=None, grund="keine Zwischenschritte möglich")
        if self.modus == "praezise":
            try:
                if not self._praezise_nichtlinear():
                    return dict(frage=False, n_auto=None, grund="linear gerechnet: keine Zwischenschritte (0 Inkremente)")
            except Exception:                                     # noqa: BLE001 – im Zweifel fragen
                pass
        n_auto = None
        try:
            from src.physics.contact import GROSS_SCHWELLE, GROSS_TEILWEG
            h = float(self.pitch or 0.0)
            weg = max([self._kontakt_gleitweg(c.get("part_a"), c.get("part_b")) for c in (self.contacts or [])
                       if c.get("active", True) and c.get("type") in ("frictionless", "frictional")
                       and c.get("part_a") is not None and c.get("part_b") is not None] or [0.0])
            if h > 0.0 and weg > GROSS_SCHWELLE * h:
                n_auto = int(np.ceil(weg / (GROSS_TEILWEG * h)))
        except Exception:                                         # noqa: BLE001
            n_auto = None
        if n_auto is not None and n_auto >= ZWISCHEN_TEILE_FEIN:
            return dict(frage=False, n_auto=n_auto,
                        grund=f"das Programm rechnet bei diesem Gleitweg ohnehin etwa {n_auto} Zwischenschritte je Lastschritt")
        return dict(frage=True, n_auto=n_auto, grund="")

    def teilschritte_schaetzung(self):
        """EF1 (N149): Teilschritte je Lastschritt, mit denen Rapid voraussichtlich rechnet (für die Dauerschätzung):
        längerer Gleitweg → die Zahl des Programms, sonst die Antwort der Startfrage (5/10), sonst 1."""
        try:
            n_auto = int(self.zwischenschritte_plan().get("n_auto") or 0)
        except Exception:                                         # noqa: BLE001
            n_auto = 0
        n_frage = int(getattr(self, "zwischenschritte_anzahl", None) or ZWISCHEN_TEILE) \
            if getattr(self, "zwischenschritte_rechnen", False) and self.zwischenschritte_moeglich() else 1
        return max(n_auto, n_frage, 1)

    def _frage_zwischenschritte(self):
        """GW2 (Entscheid): bei jeder Rechnung beim Start fragen, ob Zwischenschritte (Stellungen zum Abspielen)
        gerechnet werden. Rückgabe True/False (gemerkt in self.zwischenschritte_rechnen, auch im Projekt) oder None
        (Abbrechen). Ohne Bildschirm (Tests) und ohne mögliche Zwischenschritte keine Frage: gemerkter Wert.
        EF1: auch keine Frage, wenn das Programm die Schritte ohnehin selbst wählt oder es keine gibt (`zwischenschritte_plan`)."""
        alt = getattr(self, "zwischenschritte_rechnen", None)
        # ohne bisherige Antwort wie vor GW2: Exact mit Zwischenschritten (XS1), Rapid nur bei großem Gleiten
        standard = (self.modus == "praezise") if alt is None else bool(alt)
        plan = self.zwischenschritte_plan()
        self._zwischen_plan = plan
        if not plan["frage"]:
            return standard
        if QApplication.platformName() == "offscreen" and not getattr(self, "zwischenschritte_frage_im_test", False):
            return standard                             # Tests: keine Frage, nichts merken (Verhalten wie vor GW2)
        box = QMessageBox(self)
        box.setWindowTitle("Zwischenschritte")
        box.setIcon(QMessageBox.Question)
        exact = self.modus == "praezise"
        box.setText("Zwischenschritte mitrechnen?")
        box.setInformativeText(
            "Ja: Der Verlauf vom unbelasteten Zustand bis zum Endzustand wird in Zwischenschritten gerechnet und lässt sich "
            "danach abspielen (Bewegung, Spannungen und Kontakt in jeder Stellung). "
            + "5 Zwischenschritte je Lastschritt (schneller, für Variantenstudien) oder 10 (feiner, flüssiger abzuspielen); "
            + ("Rapid und Exact rechnen dieselben Zwischenschritte, die Stellungen lassen sich vergleichen."
               if exact else "10 dauern etwa doppelt so lange. Exact rechnet dieselben Zwischenschritte.")
            + (f" Mindestens so viele; bei Ihrem Gleitweg rechnet das Programm voraussichtlich etwa {plan['n_auto']} je Lastschritt."
               if plan.get("n_auto") else "")
            + "\nNein: nur das Endergebnis (Zwischenschritte, die für die Genauigkeit nötig sind, rechnet das Programm "
              "trotzdem).")
        # GW2 (Anwender): wählbar 5 oder 10 Zwischenschritte je Lastschritt – in Rapid UND Exact dieselbe Zahl
        ja_knoepfe = {box.addButton(f"Ja, {n_} Zwischenschritte ({w_})", QMessageBox.YesRole): n_
                      for n_, w_ in ((ZWISCHEN_TEILE, "schneller"), (ZWISCHEN_TEILE_FEIN, "feiner"))}
        nein = box.addButton("Nein, nur Endergebnis", QMessageBox.NoRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        anzahl_alt = getattr(self, "zwischenschritte_anzahl", None) or ZWISCHEN_TEILE
        ja_vor = next((k_ for k_, n_ in ja_knoepfe.items() if n_ in (None, anzahl_alt)), next(iter(ja_knoepfe)))
        box.setDefaultButton(ja_vor if standard else nein)
        box.exec()
        k = box.clickedButton()
        if k not in ja_knoepfe and k is not nein:
            return None
        self.zwischenschritte_rechnen = k in ja_knoepfe
        if ja_knoepfe.get(k) is not None:
            self.zwischenschritte_anzahl = ja_knoepfe[k]
        return self.zwischenschritte_rechnen

    def _kontakte_fuer_rechnung(self):
        """Kontakte mit gewählten Flächen für den Rapid-Löser; GW2: mit Zwischenschritten großes Gleiten an allen
        gleitenden Kontakten das Kennzeichen „zwischenschritte“ = Teilschritte je Lastschritt (5 oder 10, Startfrage; Löser:
        großes Gleiten mit dem echten Weg, mindestens so viele Teilschritte)."""
        k = kontakte_mit_flaechen(self.contacts, self.cad_parts)
        # Rapid-Vorlauf für Exact (Anwender): MIT Zwischenschritten, wenn gewünscht – die Kontakt-Ereignisse der
        # Teilschritte gehen an Exact (PV1) und ersparen dort meist den zweiten Durchlauf
        if self.modus == "praezise" or not getattr(self, "zwischenschritte_rechnen", False):
            return k
        n_ = int(getattr(self, "zwischenschritte_anzahl", None) or ZWISCHEN_TEILE)     # 5 oder 10 (Startfrage)
        return [dict(c, zwischenschritte=n_) if c.get("type") in ("frictionless", "frictional") else c for c in k]

    def _rapid_rechnen(self):
        """Rechnung im Modus Rapid (ohne Prüfliste; auch Vorlauf für „Verfeinern aus Rapid“ im Modus Exact, WK1)."""
        # UA8/U125: geänderte Feinheit wird beim Rechnen übernommen (sonst rechnet der Löser das alte Netz)
        feinheit_neu = (getattr(self, "_voxel_res_used", None) is not None
                        and self._voxel_res_used != int(self.res_spinbox.value()))
        if self.cad_parts and ("voxel" not in self.actors or not self.actors["voxel"] or feinheit_neu):
            self.statusBar().showMessage("Noch kein Voxelnetz – wird mit der gewählten Feinheit erzeugt …"
                                         if not feinheit_neu else "Feinheit geändert – Voxelnetz wird neu erzeugt …")   # UX1 (U75)
            QApplication.processEvents()
            self.on_voxelize()
        if "voxel" not in self.actors or not self.actors["voxel"]:
            QMessageBox.warning(self, "Warnung", "Bitte zuerst ein Modell importieren – das Voxelnetz entsteht beim Rechnen von selbst.")
            return
            
        waerme = any(b.get("type") == "thermal" for b in self._active_bcs())       # TR1: reine Temperaturrechnung
        waerme = waerme or bool(getattr(self, "part_halten", None)) \
            or any(float(v) != 0.0 for v in (getattr(self, "part_quelle", None) or {}).values())   # WB1: Wärme am ganzen Bauteil
        if not self._mechanik_bcs() and not self.gravity_checkbox.isChecked() and not waerme:
            QMessageBox.warning(self, "Warnung", "Bitte weise mindestens ein Lager und eine Kraft zu "
                                "(oder für eine Temperaturrechnung eine Wärme-Randbedingung)!")
            return

        # Speicher- und Dauerprüfung (V3b): die Modellprüfung vergleicht den GPU-Bedarf mit dem freien Speicher; die
        # frühere Rückfrage „Sehr großes Voxelnetz“ (1000 Byte/Voxel gegen den Gesamtspeicher) entfällt.
        # Muss VOR dem Fortschrittsfenster kommen – sonst läge die Rückfrage verdeckt dahinter.
        self._solve_cache_vor_pruefung()               # gehaltene Hierarchie zählt für die Speicherprüfung (Z1)
        if not self._preflight_check(ask=not getattr(self, "_pruefliste_gezeigt", False)):   # Modellprüfung: Fehler stoppen, Warnungen fragen (U128: nur eine Rückfrage)
            return
        try:
            from src.ui.resources import statuszeile_schaetzung
            est = statuszeile_schaetzung(self.actors["voxel"][0].mapper.GetInput().n_cells,
                                         len(self._load_case_numbers()), [c.get("type") for c in self.contacts],
                                         self._gpu_name(), teilschritte=self.teilschritte_schaetzung())
            if est:
                self.statusBar().showMessage(est)
        except Exception as e:                           # noqa: BLE001 – Schätzung ist Zusatz
            print(f"Dauerschätzung nicht möglich: {e}")

        # Fortschrittsfenster (Phasen, Konvergenzdiagramm, Zeitbilanz); Bedienelemente bis zum Ende sperren
        from src.progress_window import SolveProgress
        self._progress = SolveProgress(self, "Berechnung")
        if getattr(self, "_studie_info", None):               # Konvergenzstudie: welche Stufe
            self._progress.studie_info(self._studie_info)
        self.central_stack.addWidget(self._progress)
        self.central_stack.setCurrentWidget(self._progress)
        self.main_dock.setEnabled(False)
        self.top_bar.setEnabled(False)
        try:
            self._run_solve()
        finally:
            self.main_dock.setEnabled(True)
            self.top_bar.setEnabled(True)
            self.central_stack.setCurrentIndex(0)
            self.central_stack.removeWidget(self._progress)
            self._progress.deleteLater()             # UA7 (U01): sonst bleibt jedes Fortschrittsfeld liegen (+6 MB je Rechnung)
            self._progress = None

    # ------------------------------------------------------------------ Zwischenspeicher über Rechnungen (Z1)
    @staticmethod
    def _netz_pruefsumme(meshes):
        """Inhalts-Prüfsumme von Flächennetzen (Punkte, Zellen): ein im Fenster geändertes CAD-Netz darf nie einen
        alten Zwischenspeicher treffen."""
        import hashlib
        h = hashlib.md5()
        for m in meshes or []:
            if m is None:
                continue
            h.update(np.ascontiguousarray(np.asarray(m.points, dtype=np.float64)).tobytes())
            h.update(f"{m.n_points}/{m.n_cells}".encode())
            f = getattr(m, "faces", None)
            if f is not None and len(f):
                h.update(np.ascontiguousarray(f).tobytes())
        return h.hexdigest()

    def _solve_cache_schluessel(self, voxel_mesh, cad_parts_meshes, use_cut_cells):
        """Alles, wovon Randzellen, Lager-Zeilen, Gitterindizes und Multigrid-Hierarchie abhängen – außer den Lasten
        (die ändern nur die rechte Seite) und den Lagern (die prüft der Solver selbst, `_support_key`)."""
        parts_mat = tuple(tuple(sorted((self.part_materials.get(i) or {}).items())) for i in range(len(self.cad_parts)))
        return (int(voxel_mesh.n_points), int(voxel_mesh.n_cells), tuple(sorted((self.material or {}).items())), parts_mat,
                bool(use_cut_cells), float(self.pitch or 0.0), repr(self.contacts), repr(getattr(self, "grid_frame", None)),
                self._netz_pruefsumme(cad_parts_meshes))

    def _solve_cache_holen(self, voxel_mesh, cad_parts_meshes, use_cut_cells):
        """Zwischenspeicher dieses Voxelnetzes (dict: mesh, key, cut = Randzellen, setup = Zwischenspeicher des Solvers).
        Bleibt über Rechnungen erhalten, solange Netz, CAD, Werkstoffe, Kontakt und Gitterausrichtung gleich sind; sonst
        (oder bei anderem Netzobjekt) wird er geleert und neu angelegt."""
        key = self._solve_cache_schluessel(voxel_mesh, cad_parts_meshes, use_cut_cells)
        wc = getattr(self, "_solve_cache", None)
        if wc is not None and wc["mesh"] is voxel_mesh and wc["key"] == key:
            return wc
        self._solve_cache_leeren("Modell geändert")
        self._solve_cache = {"mesh": voxel_mesh, "key": key, "cut": None, "setup": {}, "meshes": list(cad_parts_meshes)}
        return self._solve_cache

    def _solve_cache_leeren(self, grund=""):
        """Zwischenspeicher verwerfen und den GPU-Speicher der gehaltenen Multigrid-Hierarchie freigeben."""
        wc = getattr(self, "_solve_cache", None)
        self._solve_cache = None
        if wc is None:
            return
        had_mg = "mg" in wc["setup"]
        wc["setup"].clear()
        wc.clear()
        if had_mg:
            import gc
            gc.collect()                                  # Warp gibt die Arrays mit dem letzten Verweis frei
        if grund:
            print(f"Zwischenspeicher der Rechnung verworfen ({grund})")

    RAM_KNAPP_MIN = 1.5 * 2 ** 30        # darunter frei: Zwischenspeicher abgeben, vor Varianten/Vergleich warnen

    def _ram_knapp(self):
        """True, wenn weniger als RAM_KNAPP_MIN Arbeitsspeicher frei ist (SP1, N10). Nicht abfragbar: False."""
        from src.ui import resources as R
        frei, _ = R.ram_status()
        return bool(frei) and frei < self.RAM_KNAPP_MIN

    def _ram_freimachen_wenn_knapp(self):
        """SP1 (N10): Ist der Arbeitsspeicher knapp, werden die Zwischenspeicher abgegeben, die nur Zeit sparen (Feldspeicher
        des Interpolators, geteilte Variantengeometrien, Zwischenspeicher der Rechnung samt Multigrid, Anzeigefläche
        wird bei Bedarf neu gebaut). Das Ergebnis selbst bleibt. Rückgabe: True = danach genug frei (oder nicht abfragbar)."""
        if not self._ram_knapp():
            return True
        import gc
        self._mapper_feldcache_freigeben()
        try:
            from src.postprocessing import result_snapshot as _rs
            _rs._GRID_CACHE.clear()
        except Exception:                                # noqa: BLE001
            pass
        self._solve_cache_leeren("Arbeitsspeicher knapp")
        gc.collect()
        ok = not self._ram_knapp()
        self.statusBar().showMessage("Arbeitsspeicher war knapp: Zwischenspeicher wurden freigegeben"
                                     + ("." if ok else " – es reicht noch nicht, bitte andere Programme schließen."))
        return ok

    def _solve_cache_vor_pruefung(self):
        """Vor der Modellprüfung: reicht der freie GPU-Speicher für die Rechnung nicht, wird zuerst der
        Zwischenspeicher freigegeben (die Prüfung rechnet gegen den freien Speicher). Die Rechnung verliert dann nur
        die Wiederverwendung."""
        self._ram_freimachen_wenn_knapp()                # SP1 (N10): auch der Arbeitsspeicher zählt für die Modellprüfung
        wc = getattr(self, "_solve_cache", None)
        if wc is None or "mg" not in wc["setup"]:
            return
        try:
            from src.ui import resources as R
            hat, frei, gesamt, _ = R.gpu_status()
            if not hat or gesamt <= 0:
                return
            n = int(wc["mesh"].n_cells)
            need = R.gpu_bedarf(n, kontakt=bool(self.contacts))
            if need > 0.65 * frei:                       # ab hier würde die Prüfung warnen: erst Speicher freimachen
                self._solve_cache_leeren("GPU-Speicher knapp")
        except Exception as e:                           # noqa: BLE001 – nur Komfort, die Rechnung geht auch so
            print(f"Speicherprüfung des Zwischenspeichers nicht möglich: {e}")

    def _run_solve(self):
        from src.progress_window import RechnungAbgebrochen
        prog = self._progress
        prog.stage("Vorbereitung")
        # Cut-Cells wurden nach dem Voxelisieren umgeschaltet → Netz passt nicht (Randschicht) → neu voxelisieren
        if getattr(self, "voxel_partial_cells", None) is not None and self.voxel_partial_cells != self.cut_cell_checkbox.isChecked():
            self.on_voxelize()

        self.statusBar().showMessage("Rechenkern wird gestartet …")
        QApplication.processEvents()
        
        grav_bc = None
        if hasattr(self, 'gravity_checkbox') and self.gravity_checkbox.isChecked():
            try:
                g_vec = [float(t.text().replace(",", ".")) for t in (self.grav_x, self.grav_y, self.grav_z)]
                if not all(np.isfinite(g_vec)):
                    raise ValueError("nicht endlich")
            except ValueError:
                msg = ("Schwerkraft ist eingeschaltet, aber die Felder X/Y/Z enthalten keine gültigen Zahlen "
                       f"({self.grav_x.text()!r}, {self.grav_y.text()!r}, {self.grav_z.text()!r}). "
                       "Die Rechnung wurde nicht gestartet.")
                self.statusBar().showMessage("Schwerkraft ungültig – Rechnung nicht gestartet")
                prog.finish(False, "Schwerkraft ungültig")
                self._show_error_dialog("Schwerkraft ungültig", msg, "")
                return
            grav_bc = {"type": "gravity", "art": Art.SCHWERKRAFT, "value": g_vec, "key": "global_gravity"}
            if getattr(self, "gravity_schritte", None):
                grav_bc["schritte"] = dict(self.gravity_schritte)         # Faktor je Lastschritt (L3)
            self.bcs.append(grav_bc)
            
        self._clear_result_warnings()
        try:
            from src.physics.solver import WarpSolver
            
            # PyVista polydata ist in self.actors["voxel"][0].mapper.GetInput()
            voxel_mesh = self.actors["voxel"][0].mapper.GetInput()
            
            # FIX: vorher nur actors["cad"][0] (= erstes Bauteil) → bei Baugruppen wurden alle
            # Randzellen der übrigen Bauteile als "außen" (fast steifigkeitslos) gerechnet.
            # Außerdem wurden die Bauteilnetze nie übergeben → Schraubenvorspannung wirkungslos.
            cad_parts_meshes = [p["mesh"] for p in self.cad_parts]
            cad_mesh = cad_parts_meshes if cad_parts_meshes else None

            use_cut_cells = getattr(self, 'cut_cell_checkbox', None) is not None and self.cut_cell_checkbox.isChecked()
            # Ergebnisanzeige vorbereiten, während die GPU rechnet (Doku 44 § 5, S1)
            self._start_result_surface_prep(cad_parts_meshes)
            made = []
            def make_solver(bcs_k, cut_cache=None, setup_cache=None, werkstoffe=None):
                bcs_k = self._bcs_im_rahmen(bcs_k)          # Werte im Modellsystem → Rahmen (F21)
                # MS2: Werkstoffe des Lastfalls (Materialstudie); ohne Angabe der Grundwerkstoff je Bauteil wie bisher
                mat_, pm_ = werkstoffe if werkstoffe is not None else \
                    (self.material, [self.part_materials.get(i) for i in range(len(self.cad_parts))])
                s_ = WarpSolver(voxel_mesh, bcs_k, mat_, self.pitch, use_cut_cells=use_cut_cells,
                                cad_mesh=cad_mesh, cad_parts_meshes=cad_parts_meshes,
                                contacts=self._kontakte_fuer_rechnung(),   # gewählte Flächen (KS3), GW2 Zwischenschritte
                                part_materials=pm_,
                                contact_meshes=self._contact_meshes(), cut_cache=cut_cache, setup_cache=setup_cache)
                s_.progress = prog
                sm = getattr(self, "_shared_mapper", None)
                if sm is not None and sm[0] is voxel_mesh:      # gleiches Netz: Feld-Mapper wiederverwenden
                    s_._load_mapper = sm[1]
                made.append(s_)
                return s_
            from src.ui.resources import GpuMemorySampler
            import time as _time
            sampler = GpuMemorySampler().start()            # GPU-Speicher-Spitze für die Ressourcenauswertung
            t_solve = _time.time()
            prog.abbrechbar(True)                           # M13: Abbruch ab hier bis zum Ende der Rechnung möglich
            try:
                cases = self._load_case_numbers()
                only = getattr(self, "_solve_only_case", None)
                if only is not None and only in cases:      # „Lösen“ → Pfeil → ein Lastfall (v3.15.1)
                    cases = [only]
                if only is None:                            # „Nur Lastfall k“ ersetzt nur diesen; die übrigen bleiben
                    self.load_case_results = {}
                # Zwischenspeicher am Fenster (ab v4.2.29, Z1): Randzellen, Lagerzeilen, Flächendreiecke, Gitterindizes,
                # Feld-Mapper und Multigrid-Hierarchie bleiben über Rechnungen erhalten, solange Netz, CAD, Werkstoffe,
                # Kontakt und Gitterausrichtung gleich sind (Prüfsumme); Lasten und Lager ändern nur die rechte Seite
                # bzw. die Lagerzeilen (der Solver prüft sie selbst, Doku 44 § 8.3). Das gilt auch für ein einzelnes
                # „Lösen“ nach einer Laständerung.
                wc = self._solve_cache_holen(voxel_mesh, cad_parts_meshes, use_cut_cells)
                setup_cache = wc["setup"]
                # Ausgangswert der Speichermessung von der Rechnung, die den Zwischenspeicher gefüllt hat: sonst läge die
                # gehaltene Hierarchie im „Vorher“ und der Bedarf je Voxel (Schätzung) fiele bei jeder Wiederholung zu klein aus
                if "gpu_base" in wc:
                    sampler.base = wc["gpu_base"]
                else:
                    wc["gpu_base"] = sampler.base

                # MS2: Randzellen (Ke je Muster mit dem E des Bauteils) und Multigrid-Hierarchie hängen vom Werkstoff ab – je
                # Werkstoffsatz ein eigener Randzellen-Speicher; der Solver leert seinen Zwischenspeicher selbst, wenn sich die
                # Werkstoffe ändern (_setup_begin). Lastfälle mit gleichem Werkstoffsatz rechnen nacheinander (eine Hierarchie).
                from src import materialstudie as MS
                sig_grund = MS.signatur(*self._werkstoffe_fuer_lastfall(None))

                def loese_fall(bcs_k, k=None):
                    wk_ = self._werkstoffe_fuer_lastfall(k)
                    sig_ = MS.signatur(*wk_)
                    cut_je = wc.setdefault("cut_je", {})
                    if sig_ == sig_grund:
                        cut_ = wc["cut"]
                    else:
                        cut_ = cut_je.get(sig_)
                    s_ = make_solver(bcs_k, cut_, setup_cache, werkstoffe=wk_)
                    # TR1: Wärme-Randbedingungen dieses Lastfalls (Lastfalltabelle, 0 = aus) – eigene Wärmerechnung im Solver
                    wb_ = self._waerme_bcs_fuer_lastfall(k if k is not None else (cases[0] if cases else 1))
                    quelle_ = any(float(v) != 0.0 for v in (getattr(self, "part_quelle", None) or {}).values())
                    halten_ = dict(getattr(self, "part_halten", None) or {})      # WB1 (N71): Bauteil auf fester Temperatur
                    if wb_ or quelle_ or halten_:
                        # TW1 (N17): Standard-Konvektion an Luft auf allen freien Außenflächen (Doku 60 § 4.9)
                        wb_ = self._bcs_im_rahmen(wb_) + self._luft_bcs_fuer_rechnung()
                    if quelle_ and not wb_ and not halten_:        # BR1 (TM6 Nr. 2): Wärmequelle ohne jede Abfuhr – wie Exact melden
                        from src.physics.waerme import WaermeFehler
                        raise WaermeFehler("Mindestens eine Fläche braucht eine Temperatur oder Konvektion (oder Strahlung) – sonst ist "
                                           "die Temperatur nicht bestimmt (die Wärme der Quelle kann nirgends hin). Abhilfe: "
                                           "„Temperatur auf Fläche“, „Konvektion“ oder „Strahlung“ auf eine Fläche legen oder die "
                                           "Konvektion an Luft (Standard) einschalten.")
                    if wb_ or halten_:
                        s_.waerme_bcs = wb_
                        s_.bezugstemperatur = self._bezugstemperatur()
                        s_.waerme_quellen = dict(getattr(self, "part_quelle", None) or {})
                        s_.waerme_halten = halten_
                        s_.waerme_namen = list(self._part_names())
                    res_ = s_.solve()
                    if sig_ == sig_grund:
                        if wc["cut"] is None:
                            wc["cut"] = getattr(s_, "cut_result", None)
                    elif cut_je.get(sig_) is None:
                        # Arbeitsspeicher: Randzellen-Matrizen je Satz ~180 MB am Kragbalken (39 000 Zellen), bei großen Modellen
                        # mehrere GB – darum nur der zuletzt gerechnete zusätzliche Satz (gleiche Sätze rechnen ohnehin nacheinander)
                        cut_je.clear()
                        cut_je[sig_] = getattr(s_, "cut_result", None)
                    return res_
                try:
                    if len(cases) <= 1 and not self._has_load_case_table() and only is None:
                        # MS2: auch ein einzelner Lastfall kann einen eigenen Werkstoff haben
                        self.computed_results = loese_fall(self._mechanik_bcs(), cases[0] if cases and
                                                           self._lastfall_hat_eigene_werkstoffe(cases[0]) else None)
                    elif len(cases) <= 1:
                        self.computed_results = loese_fall(self._bcs_for_load_case(cases[0]), cases[0])
                        self.load_case_results[cases[0]] = self.computed_results
                    else:                                       # Lastfälle (v3.15.0): Randzellen nur einmal
                        # MS2: gleiche Werkstoffsätze nacheinander (stabile Sortierung: ohne Materialstudie unverändert)
                        reihe_ = {}
                        for k in cases:
                            reihe_.setdefault(MS.signatur(*self._werkstoffe_fuer_lastfall(k)), len(reihe_))
                        cases_ = sorted(cases, key=lambda k: reihe_[MS.signatur(*self._werkstoffe_fuer_lastfall(k))])
                        for i_, k in enumerate(cases_):
                            prog.stage(f"Lastfall {k} ({i_ + 1} von {len(cases)})"
                                       + (f" – {MS.lastfall_text(self.load_case_materials, k, self._part_names())}"
                                          if self._lastfall_hat_eigene_werkstoffe(k) else ""))
                            self.load_case_results[k] = loese_fall(self._bcs_for_load_case(k), k)
                        self.computed_results = self.load_case_results[cases[0]]
                except BaseException:                           # Abbruch/Fehler: halbfertigen Zwischenspeicher nicht behalten
                    self._solve_cache_leeren("Rechnung nicht beendet")
                    raise
                if setup_cache.get("mapper") is not None:       # Anzeige nutzt denselben Mapper
                    self._shared_mapper = (voxel_mesh, setup_cache["mapper"])
            finally:
                sampler.stop()
                t_solve = _time.time() - t_solve
                for s_ in made:                                 # Mapper des Solvers für die Anzeige übernehmen
                    if getattr(s_, "_load_mapper", None) is not None:
                        self._shared_mapper = (voxel_mesh, s_._load_mapper)
                        break
                made.clear()                                    # Solver nicht festhalten (GPU-Speicher)
                if grav_bc and grav_bc in self.bcs:
                    self.bcs.remove(grav_bc)
            prog.abbrechbar(False)                          # ab hier läuft nur noch die Anzeige

            self._results_to_model()                         # Ergebnisse ins Modellsystem (F21); displacements_frame bleibt
            self._result_version = getattr(self, "_result_version", 0) + 1  # macht Anzeige-Caches ungültig
            self._set_results_stale(False)                  # frisches Ergebnis (H3/U1)
            
            # Combobox aktivieren
            self.result_combo.setEnabled(True)
            self.snapshot_btn.setEnabled(True)
            
            self._show_contact_summary()
            self._show_support_reactions()
            self._update_load_case_selector()
            # Ergebnisse visualisieren
            prog.stage("Ergebnisanzeige aufbauen")
            self.update_results_visualization()
            self._show_strength_summary()
            prog.stage("Hinweise zum Ergebnis")
            self._update_result_warnings()
            self._popup_model_warnings(self._model_warnings_from_results())
            self._update_yield_lamp()
            self._evaluate_resources(voxel_mesh.n_cells, t_solve, sampler)
            self._letzte_rechenzeit_s = float(t_solve)

            self.set_reiter(5)
            n_vox = voxel_mesh.n_cells
            bilanz = prog.finish(bool(self.computed_results.get("converged", True)),
                                 f"{n_vox / 1e6:.2f} Mio. Voxel, {self.computed_results.get('iterations', '?')} Iterationen")
            print("Zeitbilanz: " + bilanz)
            if self.computed_results.get("converged", True):
                n_warn = sum(1 for w in getattr(self, "result_warnings", []) if w["level"] == "warnung")
                hint = (f" – {len(self.result_warnings)} Hinweise zum Ergebnis ({n_warn} Warnungen), siehe Auswertungsbaum"
                        if getattr(self, "result_warnings", None) else "")
                self.statusBar().showMessage(f"Berechnung erfolgreich ({self.computed_results.get('iterations', '?')} Iterationen){hint} – {bilanz}")
                self.ergebnis_karte_zeigen(t_solve)                       # UA4 (U47): kurze Karte statt langer Meldung
            else:
                kurz, lang = self.konvergenz_meldung()                    # UX1 (U67): benennt, WAS nicht konvergierte
                self.statusBar().showMessage(kurz)
                QMessageBox.warning(self, "Rechnung nicht vollständig konvergiert", lang)
        except RechnungAbgebrochen:
            # M13: sauberer Zustand – kein halbes Ergebnis, Meldung; das Modell selbst bleibt unverändert
            if grav_bc and grav_bc in self.bcs:
                self.bcs.remove(grav_bc)
            self.load_case_results = {}
            self._invalidate_results("Rechnung abgebrochen")
            self.statusBar().showMessage("Rechnung abgebrochen – kein Ergebnis übernommen")
            prog.finish(False, "vom Nutzer abgebrochen")
            print("Rechnung vom Nutzer abgebrochen")
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(tb)
            self.statusBar().showMessage(f"Fehler im Rechenkern: {str(e)}")
            prog.finish(False, f"Fehler: {e}")
            # Ergebnis des vorigen Laufs gehört nicht mehr zu diesem Stand (H3)
            self._invalidate_results("Rechnung fehlgeschlagen")
            self._show_error_dialog("Fehler bei der Berechnung", f"Die Berechnung ist fehlgeschlagen:\n{e}", tb)

    _FLAECHEN_ART = {"PLANE": "Ebene", "CYLINDER": "Zylinderfläche", "CONE": "Kegelfläche", "SPHERE": "Kugelfläche",
                     "TORUS": "Torusfläche (Rundung)", "BSPLINE": "Freiformfläche", "BEZIER": "Freiformfläche"}

    def _flaeche_fehlt_zusatz(self, fe):
        """KR4b: zur Meldung „Kontaktfläche fehlt“ die CAD-Flächen beider Bauteile am gemeldeten Ort nennen, die in keinem
        Kontakt dieses Paars gewählt sind (Art, Größe, Lage, Bauteilname) – so findet der Anwender die Fläche im Modell."""
        if not isinstance(fe, dict) or fe.get("ort") is None:
            return ""
        try:
            from build123d import Vector
            from src.fenster.hilfen import face_hash
            namen = list(self._part_names())
            s_, g_ = int(fe["teil"]), int(fe["gegen"])
            gew = set()
            for c in self.contacts or []:
                if {c.get("part_a"), c.get("part_b")} == {s_, g_}:
                    gew.update(c.get("faces_a") or [])
                    gew.update(c.get("faces_b") or [])
            v_s = Vector(*[float(x) for x in fe["ort"]])                        # Randpunkt in der Ausgangslage
            v_g = Vector(*[float(x) for x in (fe.get("ort_verformt") or fe["ort"])])   # dort steckt er im Gegenbauteil
            zeilen = []
            for t, v in ((g_, v_g), (s_, v_s)):
                shape = self.cad_parts[t].get("shape")
                if shape is None:
                    continue
                best = min(((f.distance_to(v), f) for f in shape.faces()), key=lambda x: x[0], default=None)
                if best is None or best[0] > 3.0 * float(self.pitch or 1.0) + 1.0:
                    continue
                f = best[1]
                if face_hash(f) in gew:
                    continue
                c_ = f.center()
                art = self._FLAECHEN_ART.get(str(f.geom_type).split(".")[-1], "Fläche")
                zeilen.append(f"• {art} von Bauteil „{namen[t] if t < len(namen) else t + 1}“ ({f.area:.1f} mm², Mitte "
                              f"x = {c_.X:.1f}, y = {c_.Y:.1f}, z = {c_.Z:.1f} mm)".replace(".", ","))
            if not zeilen:
                return ""
            return ("\n\nAm gemeldeten Ort nicht als Kontaktfläche gewählt:\n" + "\n".join(zeilen)
                    + "\nDiese Fläche im Kontakt der beiden Bauteile ergänzen.")
        except Exception as e:                           # noqa: BLE001 – Zusatz zur Meldung
            print(f"Flächenangabe zur Meldung nicht möglich: {e}")
            return ""

    def konvergenz_meldung(self):
        """(Kurztext für die Statusleiste, Langtext für das Fenster) zu einer nicht konvergierten Rapid-Rechnung (U67).
        Das Residuum der Gleichungslösung steht in der Meldung nur, wenn es wirklich zu groß ist – bei Kontakt ist meist
        die Kontakt-Iteration die Ursache, obwohl das Residuum der letzten Lösung winzig ist."""
        cr = self.computed_results or {}
        rel = cr.get("relative_residual")
        rel_t = f"{rel:.1e}".replace(".", ",") if isinstance(rel, (int, float)) and np.isfinite(rel) else "–"
        schritte = list(cr.get("schritte") or []) + [cr]
        nicht = [str(e.get("schritt", i + 1)) for i, e in enumerate(schritte) if not e.get("converged", True)]
        wo = (f" (Lastschritt {', '.join(nicht)})" if len(schritte) > 1 and nicht else "")
        kontakt = cr.get("contact") or {}
        ohne_lager = any("Keine Lagerung" in str(w.get("title", "")) for w in (cr.get("model_warnings") or [])
                         if isinstance(w, dict))
        abbruch = cr.get("abbruch")
        if isinstance(abbruch, dict):                             # KR2 (N4c): Kontakt ohne Fortschritt, Teilergebnis
            bis = f"{100 * float(abbruch.get('anteil', 0.0)):.0f} %"
            kurz = f"Rechnung vorzeitig beendet: Kontakt kommt nicht weiter – Teilergebnis bis {bis} der Last."
            lang = (f"Die Kontaktrechnung kommt nicht weiter und wurde vorzeitig beendet. Gezeigt wird das Teilergebnis bis {bis} "
                    + (f"von Lastschritt {abbruch.get('schritt')} " if len(schritte) > 1 or abbruch.get("schritt", 1) > 1 else "der Last ")
                    + f"(letzte gültige Stellung).\n\n{abbruch.get('text', '')}"
                    + self._flaeche_fehlt_zusatz(abbruch.get("flaeche_fehlt")))
        elif isinstance(rel, (int, float)) and np.isfinite(rel) and rel > 1e-5:
            kurz = f"Rechnung nicht konvergiert{wo}: Gleichungslöser erreichte die Genauigkeit nicht (Restfehler {rel_t})."
            lang = (f"Der Gleichungslöser hat die geforderte Genauigkeit nicht erreicht (relativer Restfehler {rel_t}){wo}. "
                    "Die Ergebnisse sind unzuverlässig.\n\nHäufige Ursache: Das Modell ist nicht ausreichend gelagert "
                    "(frei beweglich) oder hat sehr weiche Bereiche. Lagerung prüfen oder in Reiter „Lasten & Lager“ ergänzen.")
        elif kontakt and not kontakt.get("converged", True):
            eq = kontakt.get("equilibrium")
            eq_t = f" Die Kontaktkräfte weichen um {100 * eq:.1f} % vom Gleichgewicht ab.".replace(".", ",") if eq else ""
            kurz = (f"Kontakt nicht ganz eingestellt{wo}: die Kontaktzonen wechseln nach {kontakt.get('iterations', '?')} "
                    "Iterationen noch – Verformung brauchbar, Kontaktdruck unsicher.")
            lang = (f"Der Kontakt hat sich nicht ganz eingestellt{wo}: Nach {kontakt.get('iterations', '?')} Iterationen "
                    f"wechseln Kontaktstellen noch zwischen „anliegend“ und „offen“.{eq_t}\n\n"
                    f"Der Gleichungslöser selbst hat konvergiert (Restfehler {rel_t}). Verformung und Gesamtkräfte sind ein "
                    "brauchbarer Hinweis; Kontaktdruck und Spannungen nahe der Kontaktstellen sind unsicher.\n\n"
                    "Abhilfe: Last in mehr Lastschritten aufbringen, den Kontaktabstand prüfen oder im Modus Exact rechnen.")
        elif ohne_lager:
            kurz = "Rechnung nicht konvergiert: keine Lagerung, Lasten nicht im Gleichgewicht."
            lang = "Das Modell hat keine Lagerung und die Lasten sind nicht ausgeglichen – es gibt keine Lösung. Lager ergänzen."
        else:
            kurz = f"Rechnung nicht konvergiert{wo} (Restfehler {rel_t}) – Ergebnis prüfen."
            lang = (f"Die Rechnung hat die vorgegebene Genauigkeit nicht erreicht{wo} (Restfehler {rel_t}). Ergebnis mit Vorsicht "
                    "verwenden; Lagerung, Lasten und Kontakte prüfen.")
        return kurz, lang

    def show_settings(self):
        """ab v3.8.0: Einstellungen als Menü am Knopf (Theme, Hintergrund, Tastenkürzel)."""
        self.settings_btn.showMenu()
        
    def change_bg_color(self):
        self._set_plot_background(not getattr(self, "_bg_is_white", False))

    def _set_plot_background(self, white):
        """3D-Hintergrund setzen und Schrift (Farbbalken, Texte) kontrastierend einfärben."""
        self._bg_is_white = bool(white)
        self.plotter.set_background("white" if white else "black")
        self._apply_plot_text_color()
        cw = getattr(self, "_compare_window", None)
        if cw is not None and cw.isVisible():          # offenes Vergleichsfenster mitziehen (Theme + Hintergrund)
            cw.apply_theme(self.styleSheet(), self._bg_is_white)

    def _apply_plot_text_color(self):
        rgb = (0.0, 0.0, 0.0) if getattr(self, "_bg_is_white", False) else (1.0, 1.0, 1.0)
        try:
            self.plotter.theme.font.color = rgb          # für künftige Farbbalken/Texte
        except Exception:
            pass
        for bar in list(getattr(self.plotter, "scalar_bars", {}).values()):
            for tp in (bar.GetTitleTextProperty(), bar.GetLabelTextProperty(), bar.GetAnnotationTextProperty()):
                tp.SetColor(*rgb)
            try:                                         # UI3: Titel der waagrechten Skala über den Zahlen (nicht darauf)
                t_ = bar.GetTitle() or ""
                if t_ and bar.GetOrientation() == 0 and not t_.endswith(TITEL_ABSTAND):
                    bar.SetTitle(t_ + TITEL_ABSTAND)
            except Exception:                            # noqa: BLE001 – nur Schönheit
                pass
        self.plotter.render()
            
    def _ribbon_stil(self):
        """Stylesheet des Bandes nach Theme und Rechenmodus; im Modus Exact Violett statt Blau (auch die Modus-Anzeige unten)."""
        dunkel = getattr(self, "is_dark", True)
        self.top_bar.setStyleSheet(ribbon_qss(dunkel, self.modus))
        akz = AKZENT_PRAEZISE["dunkel" if dunkel else "hell"]
        # EW2 (T01): im Modus Exact ist auch die untere Statusleiste violett (wie die Akzentlinie oben); Rapid: Stil des Themes
        # RR1: die Felder der Statuszeile (Meldungsfläche seit UB1 links) haben sonst den Grundton des Fensters (QWidget-Regel) und
        # decken das Violett ab – im Modus Exact deshalb durchsichtig
        self.statusBar().setStyleSheet(f"QStatusBar {{ background: {akz}; color: white; }} QStatusBar QLabel {{ background: transparent; }}"
                                       if self.modus == "praezise" else "")
        if hasattr(self, "sb_modus"):
            self.sb_modus.setStyleSheet(f"background-color: {akz}; color: white; font-weight: bold;"
                                        if self.modus == "praezise" else "")

    THEME_SCHLUESSEL = "theme"

    def _theme_gespeichert(self):
        """UB2 (N157): zuletzt gewähltes Theme aus den Einstellungen ("hell" oder "dunkel"; sonst "dunkel")."""
        try:
            v = str(self._recent_settings().value(self.THEME_SCHLUESSEL, "dunkel") or "dunkel").lower()
        except Exception:                                # noqa: BLE001 – Einstellungen nicht lesbar: Standard
            return "dunkel"
        return "hell" if v == "hell" else "dunkel"

    def _theme_speichern(self):
        try:
            self._recent_settings().setValue(self.THEME_SCHLUESSEL, "dunkel" if getattr(self, "is_dark", True) else "hell")
        except Exception:                                # noqa: BLE001 – nicht speicherbar: Theme gilt nur für diese Sitzung
            pass

    def toggle_theme(self):
        """Theme hell/dunkel umschalten; die Wahl wird gespeichert und beim nächsten Start angewendet (UB2, N157)."""
        self._theme_wechseln()
        self._theme_speichern()

    def _theme_wechseln(self):
        if getattr(self, "is_dark", True):
            self.setStyleSheet(LIGHT_QSS)
            self.is_dark = False
            self._set_plot_background(True)
            self._ribbon_stil()
            self._recolor_icons()
        else:
            self.setStyleSheet(DARK_QSS)
            self.is_dark = True
            self._set_plot_background(False)
            self._ribbon_stil()
            self._recolor_icons()

if __name__ == '__main__':
    app = QApplication.instance() or QApplication(sys.argv)
    from src.ui.anzeige_komma import deutsche_standardknoepfe
    deutsche_standardknoepfe(app)               # UB3 (N188): „Yes/No/Cancel“ → „Ja/Nein/Abbrechen“

    # Use Fusion style as a clean base across OS
    app.setStyle("Fusion") 
    try:                                           # eigenes Symbol in der Windows-Taskleiste (nicht das von python.exe)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Huibuu.TensorV")
    except Exception:
        pass
    
    window = MainWindow()
    window._an_bildschirm_anpassen()               # Größe und Lage passend zum Bildschirm
    window.show()
    _splash.finish(window)                          # Startbild weg, sobald das Hauptfenster steht
    window._startseite_zeigen()
    from src import haftung                                                 # LZ3: Haftungsausschluss einmal bestätigen
    if not haftung.beim_start_pruefen(window):
        window.close()
        sys.exit(0)
    from src.praezise import rechenkern_laden                               # LZ3: Rechenkern fehlt → einmal anbieten
    rechenkern_laden.beim_start_anbieten(window)
    from src.ui.systemdialoge import installiere; installiere(window)      # PR9: Startprüfung, Fehlerbericht
    from src.tutorial import erststart_pruefen; erststart_pruefen(window)  # EL1: Einführung beim ersten Start

    # Schwere Module erst nach dem Öffnen des Fensters im Hintergrund vorladen (CAD-Kern für den STEP-Import, Warp/Solver
    # für die erste Berechnung) – das Fenster ist sofort bedienbar, der erste Import/Solve wartet trotzdem nicht.
    def _warmup():
        from src.geometry.importer import warmup_cad_import
        warmup_cad_import()
        try:
            import src.physics.solver  # noqa: F401
        except Exception:
            pass
    import threading
    threading.Thread(target=_warmup, name="warmup", daemon=True).start()
    sys.exit(app.exec())
