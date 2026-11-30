"""Ordner und Einstellungen von TensorV – eine einzige Stelle (RL1, L6).

Alle Daten des Programms liegen unter dem Namen „TensorV“:
* Daten je Benutzer:   %LOCALAPPDATA%\\TensorV   (Protokolle, Startprüfung-Zwischenspeicher, Rechenzeiten, Sicherung)
* Eigene Werkstoffe:   %APPDATA%\\TensorV        (bzw. ~/.tensorv)
* Einstellungen:       QSettings("TensorV", "TensorV")
* Arbeitsordner:       %TEMP%\\TensorV_praezise

Beim ersten Start werden Daten aus den früheren Orten (``FEM``, ``VoxelFEM``, ``~/.voxelfem``, QSettings
„Huibuu/VoxelFEM“) einmalig kopiert (nie überschrieben, die alten Daten bleiben unberührt). Die Übernahme läuft höchstens
einmal je Prozess und legt im neuen Ordner die Marke ``.uebernommen`` an."""
import os
import shutil

NAME = "TensorV"
QSETTINGS_ORGANISATION = "TensorV"
QSETTINGS_ANWENDUNG = "TensorV"
ALT_QSETTINGS = ("Huibuu", "VoxelFEM")
MARKE = ".uebernommen"
_erledigt = set()


def _basis_lokal():
    return os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")


def _kopiere_fehlendes(quelle, ziel):
    """Kopiert Dateien/Ordner aus `quelle` nach `ziel`, ohne vorhandene zu überschreiben. Gibt die Zahl der Kopien zurück."""
    n = 0
    if not os.path.isdir(quelle):
        return 0
    for wurzel, _ordner, dateien in os.walk(quelle):
        rel = os.path.relpath(wurzel, quelle)
        zielordner = ziel if rel == "." else os.path.join(ziel, rel)
        os.makedirs(zielordner, exist_ok=True)
        for d in dateien:
            z = os.path.join(zielordner, d)
            if not os.path.exists(z):
                try:
                    shutil.copy2(os.path.join(wurzel, d), z)
                    n += 1
                except OSError:
                    pass
    return n


def _uebernehmen(neu, alte_orte):
    """Einmalige Übernahme aus den alten Orten in `neu` (Marke verhindert Wiederholung)."""
    if neu in _erledigt:
        return
    _erledigt.add(neu)
    marke = os.path.join(neu, MARKE)
    if os.path.exists(marke):
        return
    os.makedirs(neu, exist_ok=True)
    for alt in alte_orte:
        _kopiere_fehlendes(alt, neu)
    try:
        with open(marke, "w", encoding="utf-8") as f:
            f.write("Einmalige Übernahme alter Daten (FEM/VoxelFEM) erledigt.\n")
    except OSError:
        pass


def datenordner():
    """%LOCALAPPDATA%\\TensorV (mit einmaliger Übernahme aus ``FEM`` und ``VoxelFEM``)."""
    basis = _basis_lokal()
    neu = os.path.join(basis, NAME)
    _uebernehmen(neu, [os.path.join(basis, "FEM"), os.path.join(basis, "VoxelFEM")])
    return neu


def werkstoffordner():
    """%APPDATA%\\TensorV bzw. ~/.tensorv (mit Übernahme aus ``VoxelFEM`` bzw. ~/.voxelfem)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        neu, alt = os.path.join(appdata, NAME), os.path.join(appdata, "VoxelFEM")
    else:
        neu, alt = os.path.join(os.path.expanduser("~"), ".tensorv"), os.path.join(os.path.expanduser("~"), ".voxelfem")
    _uebernehmen(neu, [alt])
    return neu


def arbeitsordner_basis():
    """%TEMP%\\TensorV_praezise (Arbeitsordner der Präzisionsrechnungen; kein Übernehmen nötig, nur Zwischenablage)."""
    import tempfile
    return os.path.join(tempfile.gettempdir(), NAME + "_praezise")


def einstellungen():
    """QSettings des Programms; übernimmt beim ersten Aufruf die Schlüssel aus „Huibuu/VoxelFEM“ (ohne zu überschreiben)."""
    from PySide6.QtCore import QSettings
    neu = QSettings(QSETTINGS_ORGANISATION, QSETTINGS_ANWENDUNG)
    if not neu.value("_uebernommen", False, type=bool) and ("qsettings",) not in _erledigt:
        _erledigt.add(("qsettings",))
        alt = QSettings(*ALT_QSETTINGS)
        for k in alt.allKeys():
            if not neu.contains(k):
                neu.setValue(k, alt.value(k))
        neu.setValue("_uebernommen", True)
        neu.sync()
    return neu
