"""
Pfadauswertung mehrerer Varianten übereinander (Vergleichsfenster, ab v3.12.0): Diagramm Wert über Weg mit einer
Kurve je Variante und CSV-Export mit einer Spalte je Variante. Die Werte selbst kommen aus dem Knotenfeld der
Variante (Format 2) über die FE-Ansatzfunktionen des Voxelnetzes – derselbe Weg wie im Hauptfenster
(MainWindow.path_values). Außerhalb des Materials einer Variante (z. B. außerhalb eines Submodell-Kastens): NaN,
im Diagramm eine Lücke.
"""
import numpy as np

from src import units as UN

PATH_SAMPLES = 400                       # wie MainWindow.PATH_SAMPLES


def path_points(p0, p1, n=PATH_SAMPLES):
    """Weg (mm) und Punkte der Strecke p0 → p1."""
    p0, p1 = np.asarray(p0, dtype=np.float64), np.asarray(p1, dtype=np.float64)
    t = np.linspace(0.0, 1.0, int(n))
    return t * float(np.linalg.norm(p1 - p0)), p0[None, :] + t[:, None] * (p1 - p0)[None, :]


def save_path_csv(path, s_, series, name, p0, p1, pts=None):
    """series: Liste (Bezeichnung, Werte) – eine Spalte je Variante; leere Zelle außerhalb des Materials.
    pts: Pfadpunkte (entlang der Oberfläche, ab v3.16.0); ohne: gerade Strecke p0 → p1."""
    p0, p1 = np.asarray(p0), np.asarray(p1)
    fl, fv, el = UN.faktor("L"), UN.feld_faktor(name), UN.einheit("L")      # F16: gewähltes Einheitensystem
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Pfad von {list(np.round(p0 * fl, 4))} bis {list(np.round(p1 * fl, 4))} {el}; "
                 f"Ergebnisart {UN.feld_anzeigename(name)}\n")
        fh.write(f"weg_{el};x_{el};y_{el};z_{el};" + ";".join(lbl.replace(";", ",") for lbl, _ in series) + "\n")
        L = float(s_[-1]) or 1.0
        for i, a in enumerate(s_):
            q = (np.asarray(pts[i]) if pts is not None else p0 + (a / L) * (p1 - p0)) * fl
            vals = ["" if not np.isfinite(v[i]) else f"{v[i] * fv:.8g}" for _, v in series]
            fh.write(f"{a * fl:.6g};{q[0]:.6g};{q[1]:.6g};{q[2]:.6g};" + ";".join(vals) + "\n")
    return path


def show_path_chart(parent, s_, series, name, p0, p1, notes=(), pts=None):
    """Nicht modales Diagramm mit einer Kurve je Variante, Knopf „Als CSV speichern“. Rückgabe: Dialog."""
    from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QFileDialog
    try:
        from src.ui.diagramm import Diagramm, farbe, polster
    except ImportError:
        from ui.diagramm import Diagramm, farbe, polster
    dlg = QDialog(parent)
    fl, fv, el = UN.faktor("L"), UN.feld_faktor(name), UN.einheit("L")      # F16: Anzeige im gewählten System
    name_a = UN.feld_anzeigename(name)
    s_save, series_save, p0_save, p1_save = s_, series, p0, p1          # CSV bekommt die internen Werte
    s_ = np.asarray(s_) * fl
    series = [(l, np.asarray(v) * fv) for l, v in series]
    p0, p1 = np.asarray(p0) * fl, np.asarray(p1) * fl
    dlg.setWindowTitle(f"Pfad (Vergleich): {name_a}")
    dlg.resize(760, 500)
    lay = QVBoxLayout(dlg)
    allv = np.concatenate([v for _, v in series]) if series else np.zeros(0)
    fin = allv[np.isfinite(allv)]
    head = (f"von ({p0[0]:.2f}, {p0[1]:.2f}, {p0[2]:.2f}) bis ({p1[0]:.2f}, {p1[1]:.2f}, {p1[2]:.2f}) {el}, "
            f"Länge {s_[-1]:.2f} {el} – " + ("entlang der Oberfläche" if pts is not None else "Werte durch das Material")
            + " (unverformte Lage)")
    lbl = QLabel("\n".join([head] + [f"{l}: " + (f"min {np.nanmin(v):.4g}, max {np.nanmax(v):.4g}"
                                                 if np.isfinite(v).any() else "kein Material auf dem Pfad")
                                     for l, v in series] + list(notes)))
    lbl.setWordWrap(True)
    lay.addWidget(lbl)
    dia = Diagramm(f"Weg ({el})", name_a, legende=True, dateiname="pfad_vergleich")
    for k, (label, v_) in enumerate(series):
        dia.linie(label, farbe(k), breite=2.0).setze(s_, v_)             # NaN außerhalb des Materials = Lücke
    dia.bereich(x=(0.0, float(s_[-1]) or 1.0), y=polster(fin.min(), fin.max()) if len(fin) else None)
    lay.addWidget(dia, 1)
    btn = QPushButton("Als CSV speichern …")

    def save_csv():
        path, _ = QFileDialog.getSaveFileName(dlg, "Pfad als CSV", "pfad_vergleich.csv", "CSV (*.csv)")
        if path:
            save_path_csv(path, s_save, series_save, name, p0_save, p1_save, pts)
    btn.clicked.connect(save_csv)
    lay.addWidget(btn)
    dlg.setModal(False)
    dlg.diagramm = dia
    dlg.show()
    return dlg
