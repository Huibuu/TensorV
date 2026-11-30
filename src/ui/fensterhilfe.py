"""Gemeinsame Einrichtung der Zusatzfenster (STL-Import, Ergebnisvergleich): Vollbild/Maximieren, Größe passend zum Bildschirm.

Bis v5.0 hatte das Vergleichsfenster feste 1500 × 900 (größer als kleine Bildschirme), der STL-Import 1250 × 760 ohne Maximieren.
Jetzt: Schaltflächen Minimieren/Maximieren in der Titelleiste, Größenanfasser unten rechts, F11 = Vollbild an/aus, Startgröße
höchstens 95 % des nutzbaren Bildschirmbereichs (mittig)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut


def zusatzfenster_einrichten(dlg, breite, hoehe):
    """Dialog `dlg` maximierbar machen und seine Startgröße (breite × hoehe) auf den Bildschirm begrenzen."""
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
    dlg.setSizeGripEnabled(True)
    bild = (dlg.parent().screen() if dlg.parent() is not None and dlg.parent().windowHandle() is not None else None) \
        or QGuiApplication.primaryScreen()
    if bild is not None:
        g = bild.availableGeometry()
        breite = min(breite, int(g.width() * 0.95))
        hoehe = min(hoehe, int(g.height() * 0.95))
        dlg.resize(breite, hoehe)
        dlg.move(g.x() + (g.width() - breite) // 2, g.y() + (g.height() - hoehe) // 2)
    else:
        dlg.resize(breite, hoehe)

    def vollbild():
        if dlg.isFullScreen():
            dlg.showNormal()
        else:
            dlg.showFullScreen()
    dlg._vollbild_kuerzel = QShortcut(QKeySequence("F11"), dlg)
    dlg._vollbild_kuerzel.activated.connect(vollbild)
    return dlg
