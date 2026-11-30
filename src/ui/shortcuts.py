"""Anpassbare Tastenkürzel (ab v3.15.1, Wunsch Nutzer): Standardbelegung wie bisher, eigene Belegung über
Einstellungen → Tastenkürzel, dauerhaft gespeichert (QSettings „shortcuts/<Knopf>“).
"""
import re

from PySide6.QtCore import QSettings
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QKeySequenceEdit, QDialogButtonBox, QPushButton,
                               QLabel, QMessageBox, QScrollArea, QWidget)

# (Knopf-Attribut im Hauptfenster, Bezeichnung, Standard)
SHORTCUTS = (
    ("new_btn", "Neues Projekt", "Ctrl+N"),
    ("load_btn", "Projekt öffnen", "Ctrl+O"),
    ("save_btn", "Projekt speichern", "Ctrl+S"),
    ("undo_btn", "Rückgängig", "Ctrl+Z"),
    ("redo_btn", "Wiederholen", "Ctrl+Y"),
    ("import_btn", "CAD importieren", "Ctrl+I"),
    ("voxelize_btn", "Voxelnetz generieren", "Ctrl+G"),
    ("solve_btn", "Rechnen", "F5"),
    ("topo_btn", "Topologie", ""),
    ("minmax_btn", "Min/Max-Fähnchen an/aus", "M"),
    ("anim_btn", "Animation an/aus", "A"),
    ("clip_action_btn", "Schnitt an/aus", "S"),
    ("path_btn", "Pfad", ""),
    ("point_inspector_btn", "Punkt-Inspektor", ""),
    ("principal_btn", "Hauptspannungen", ""),
    ("explode_btn", "Explosion", ""),
    ("submodel_btn", "Submodell", ""),
    ("snapshot_btn", "Zwischenspeichern (Variante)", ""),
    ("compare_btn", "Vergleichen", ""),
    ("screenshot_btn", "Screenshot", "Ctrl+P"),
)
FIXED = "Reiter wechseln: Strg+1 … Strg+7, Alt+Pfeil links/rechts, Strg+Tab / Strg+Umschalt+Tab\n" \
        "Pfeil links/rechts (nicht in Eingabefeldern, Listen und Menüs); Pos1/Ende auf der Reiterleiste\n" \
        "F5  Rechnen (aus jedem Reiter)\n" \
        "Strg+Umschalt+Z  Wiederholen (zusätzlich zur Belegung oben)\n" \
        "In Eingabefeldern gilt Strg+Z / Strg+Y für das Feld selbst\n" \
        "Entf  Ausgewählte Randbedingung löschen (Modellbaum)\n" \
        "Maus: links drehen, Mitte verschieben, Rad zoomen, rechts Fläche wählen (Strg: mehrere)"


def _settings():
    from src import appdaten
    return appdaten.einstellungen()


def current(attr, default):
    v = _settings().value(f"shortcuts/{attr}")
    return default if v is None else str(v)


def _set_tooltip(btn, seq):
    tip = btn.toolTip() or ""
    tip = re.sub(r"<br>Tastenkürzel: [^<]*$", "", tip)
    if seq:
        tip += f"<br>Tastenkürzel: {seq}"
    btn.setToolTip(tip)


# Feste Kürzel des Programms (nicht umbelegbar): eine eigene Belegung darf sie nicht doppeln (U132)
FESTE_KUERZEL = ("Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+6", "Ctrl+7", "Alt+Left", "Alt+Right", "Ctrl+Tab",
                 "Ctrl+Shift+Tab", "Left", "Right", "Home", "End", "Ctrl+Shift+Z", "Ctrl+Shift+S", "F1", "F11", "Del")


# Knöpfe, die nur in ihrem Reiter des Bands sichtbar sind (ein Knopfkürzel wirkt nur bei sichtbarem Knopf); alle anderen
# stehen immer in der Kopfzeile (Schnellzugriff, Rechnen) und behalten ihr Kürzel am Knopf
NUR_IM_REITER = ("import_btn", "voxelize_btn", "screenshot_btn", "topo_btn", "snapshot_btn", "compare_btn")


def _fenster_weit(seq):
    """Kürzel mit Strg/Alt oder F-Taste gelten in jedem Reiter; einzelne Buchstaben (M, A, S) nur dort, wo der Knopf sichtbar
    ist (Reiter Ergebnisse) – sonst würde eine Taste beim Arbeiten in anderen Reitern etwas auslösen."""
    return bool(seq) and (seq.startswith(("Ctrl+", "Alt+", "Meta+")) or (seq[0] == "F" and seq[1:].isdigit()))


def apply(win):
    """Gespeicherte (sonst Standard-)Belegung auf die Knöpfe legen. Strg-/Alt-/F-Kürzel wirken in allen Reitern (U132:
    Fensterkürzel, das den Knopf auslöst, auch wenn dessen Reiter gerade nicht sichtbar ist)."""
    from PySide6.QtGui import QShortcut
    alt = getattr(win, "_kuerzel_objekte", [])
    for q in alt:
        q.setEnabled(False)
        q.deleteLater()
    neu = []
    for attr, _, default in SHORTCUTS:
        b = getattr(win, attr, None)
        if b is None:
            continue
        seq = current(attr, default)
        if attr in NUR_IM_REITER and _fenster_weit(seq):
            b.setShortcut(QKeySequence())
            q = QShortcut(QKeySequence(seq), win)
            q.activated.connect(lambda b=b: b.isEnabled() and b.click())
            neu.append(q)
        else:
            b.setShortcut(QKeySequence(seq))
        _set_tooltip(b, seq)
    win._kuerzel_objekte = neu


def edit(win):
    """Dialog: je Funktion ein Feld (hineinklicken, Taste drücken), „Standard“ setzt alles zurück."""
    dlg = QDialog(win)
    dlg.setWindowTitle("Tastenkürzel")
    dlg.resize(460, 620)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel("In ein Feld klicken und die neue Taste(nkombination) drücken. Leer = kein Kürzel."))
    area = QScrollArea()
    area.setWidgetResizable(True)
    inner = QWidget()
    form = QFormLayout(inner)
    edits = {}
    for attr, label, default in SHORTCUTS:
        if getattr(win, attr, None) is None:
            continue
        e = QKeySequenceEdit(QKeySequence(current(attr, default)))
        if hasattr(e, "setClearButtonEnabled"):
            e.setClearButtonEnabled(True)
        form.addRow(label + ":", e)
        edits[attr] = e
    area.setWidget(inner)
    lay.addWidget(area, 1)
    lay.addWidget(QLabel(FIXED))
    b_def = QPushButton("Standard wiederherstellen")

    def defaults():
        for attr, _, default in SHORTCUTS:
            if attr in edits:
                edits[attr].setKeySequence(QKeySequence(default))
    b_def.clicked.connect(defaults)
    lay.addWidget(b_def)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    lay.addWidget(bb)

    def ok():
        seqs = {a: e.keySequence().toString() for a, e in edits.items()}
        used = {}
        for a, sq in seqs.items():
            if sq and sq in used:
                names = {x[0]: x[1] for x in SHORTCUTS}
                QMessageBox.warning(dlg, "Tastenkürzel", f"„{sq}“ ist doppelt belegt: {names[used[sq]]} und {names[a]}.")
                return
            used[sq] = a
            if sq and sq in FESTE_KUERZEL:
                QMessageBox.warning(dlg, "Tastenkürzel", f"„{sq}“ ist im Programm fest belegt (siehe Liste unten) und kann für "
                                    f"„{dict((x[0], x[1]) for x in SHORTCUTS)[a]}“ nicht verwendet werden.")
                return
        st = _settings()
        for attr, _, default in SHORTCUTS:
            if attr in seqs:
                if seqs[attr] == default:
                    st.remove(f"shortcuts/{attr}")
                else:
                    st.setValue(f"shortcuts/{attr}", seqs[attr])
        apply(win)
        dlg.accept()
    bb.accepted.connect(ok)
    bb.rejected.connect(dlg.reject)
    return dlg.exec() == QDialog.Accepted
