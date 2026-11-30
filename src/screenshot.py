"""Screenshot der 3D-Ansicht: als Datei speichern und in die Zwischenablage kopieren."""
import os
import time

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QFileDialog


def default_screenshot_dir(project_file=None):
    """<Projektordner>/screenshots, sonst der Bilder-Ordner des Benutzers."""
    if project_file:
        return os.path.join(os.path.dirname(os.path.abspath(project_file)), "screenshots")
    pics = os.path.join(os.path.expanduser("~"), "Pictures")
    return pics if os.path.isdir(pics) else os.path.expanduser("~")


def ansicht_bild(plotter, pfad, before=None, after=None, scale=2):
    """
    Speichert die aktuelle 3D-Ansicht ohne Dialog (scale-fache Auflösung) nach `pfad`.
    before/after: optionale Funktionen, z.B. um Bedienelemente für das Bild auszublenden.
    """
    if before:
        before()
    try:
        plotter.render()
        plotter.screenshot(pfad, scale=scale)
    finally:
        if after:
            after()
        plotter.render()
    return pfad


def save_view_screenshot(parent, plotter, default_dir, base_name="ansicht", before=None, after=None, scale=2):
    """
    Fragt nach dem Dateinamen, speichert das Bild (scale-fache Auflösung) und kopiert es in die Zwischenablage.
    before/after: optionale Funktionen, z.B. um Bedienelemente (Schnitt-Werkzeug) für das Bild auszublenden.
    Rückgabe: Pfad oder None.
    """
    try:
        os.makedirs(default_dir, exist_ok=True)
    except Exception:
        default_dir = os.path.expanduser("~")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    path, _ = QFileDialog.getSaveFileName(parent, "Screenshot speichern",
                                          os.path.join(default_dir, f"{base_name}_{stamp}.png"),
                                          "PNG-Bild (*.png);;JPEG-Bild (*.jpg)")
    if not path:
        return None
    if not os.path.splitext(path)[1]:
        path += ".png"
    ansicht_bild(plotter, path, before=before, after=after, scale=scale)
    img = QImage(path)
    if not img.isNull():
        QApplication.clipboard().setImage(img)
    return path
