# -*- coding: utf-8 -*-
"""KP1 (Doku 33 „## KP1“): P18_Schnapphaken (Kopie des gerechneten Nutzerprojekts) in Exact, Stellung N (Standard 37) –
Bild im Programm (offscreen) und Schnitt 1:1 durch die Rampe; Eindringtiefe an der ANGEZEIGTEN Fläche (N113).

  venv\\Scripts\\python.exe tests\\bilder_kp1.py <Projektordner (Kopie)> <Kennung> [Stellung] [Überhöhung]

Keine Rechnung (gespeichertes Ergebnis); beim Laden kurze GPU-Voxelisierung (Rechensperre beachten).
"""
import os
import sys

if os.environ.get("KP1_SICHTBAR") != "1":          # KP1_SICHTBAR=1: echtes, sichtbares Fenster (Onscreen-Prüfung)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")


def eindringung(sp, knoten_teil, huelle_teil):
    """Tiefe (mm) der Punkte des Teils `knoten_teil` in der geschlossenen Fläche des Teils `huelle_teil` (0 = außen)."""
    import numpy as np
    tp = np.rint(np.asarray(sp.point_data["_part"]))
    h = sp.extract_points(tp == huelle_teil, adjacent_cells=False).extract_surface().triangulate().clean()
    pts = np.asarray(sp.points)[tp == knoten_teil]
    import pyvista as pv
    sel = pv.PolyData(pts).select_enclosed_points(h, tolerance=1e-9, check_surface=False)
    inn = np.asarray(sel["SelectedPoints"]).astype(bool)
    d = np.zeros(len(pts))
    if inn.any():
        _, cp = h.find_closest_cell(pts[inn], return_closest_point=True)
        d[inn] = np.linalg.norm(pts[inn] - cp, axis=1)
    return d, pts


def schnittbild(sp, pfad, titel, y=None, fenster_mm=3.0):
    """Schnitt y = konst. durch Haken (rot) und Block (blau), Maßstab 1:1 (gleiche Achsen), Ausschnitt um die tiefste Stelle."""
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tp = np.rint(np.asarray(sp.point_data["_part"]))
    d, pts = eindringung(sp, 0, 1)
    d2, pts2 = eindringung(sp, 1, 0)
    mitte = pts[np.argmax(d)] if d.max() > 0 else (pts2[np.argmax(d2)] if d2.max() > 0 else np.asarray(sp.points).mean(0))
    if y is None:
        y = float(mitte[1])
    fig, axs = plt.subplots(1, 2, figsize=(13, 6.2))
    for ax, ws in zip(axs, (None, fenster_mm)):
        for t, farbe, name in ((0, "#c0392b", "Haken"), (1, "#2471a3", "Block")):
            s = sp.extract_points(tp == t, adjacent_cells=False).extract_surface().slice(normal="y", origin=(0, y, 0))
            if s.n_points == 0:
                continue
            P = np.asarray(s.points)
            for c in range(s.n_cells):
                ids = s.get_cell(c).point_ids
                ax.plot(P[ids, 0], P[ids, 2], "-", color=farbe, lw=1.4)
            ax.plot([], [], "-", color=farbe, label=name)
        if ws:
            ax.set_xlim(mitte[0] - ws, mitte[0] + ws)
            ax.set_ylim(mitte[2] - ws * 0.7, mitte[2] + ws * 0.7)
            ax.set_title(f"Ausschnitt ±{ws:g} mm um die tiefste Stelle")
        else:
            ax.set_title(f"Schnitt y = {y:.2f} mm")
            ax.legend(loc="best")
        ax.set_aspect("equal")
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("z (mm)")
        ax.grid(alpha=0.3)
    fig.suptitle(titel + f"\ngrößte Eindringtiefe Haken→Block {d.max():.4f} mm, Block→Haken {d2.max():.4f} mm", fontsize=10)
    fig.tight_layout()
    fig.savefig(pfad, dpi=110)
    plt.close(fig)
    return d.max(), d2.max()


def main():
    import numpy as np
    import time
    import foto_hilfe
    from bilder_xs1 import fenster
    from src.postprocessing import stellungen as ST
    ordner, kennung = sys.argv[1], sys.argv[2]
    nr = int(sys.argv[3]) if len(sys.argv) > 3 else 37
    ueberh = float(sys.argv[4]) if len(sys.argv) > 4 else None
    t0 = time.perf_counter()
    app, w, pj, meld, pump = fenster(ordner)
    if w.praezise_ergebnis is None:
        print("kein gespeichertes Exact-Ergebnis", flush=True)
        os._exit(1)
    if w.modus != "praezise":
        w.set_modus("praezise")
        pump(20)
    w.set_reiter(5)
    pump(10)
    print(f"Überhöhung nach dem Laden: {w.scale_spinbox.value():g}", flush=True)
    if ueberh is not None:
        w.scale_spinbox.setValue(ueberh)
        pump(10)
    os.makedirs(BILDER, exist_ok=True)
    w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
    pump(10)
    voll = w._wg_voll()
    folge0 = w._st_folge0(voll)
    pos = next(i for i, b in enumerate(folge0) if b["art"] == "stellung" and b["e"]["teil"] == nr)
    e = folge0[pos]["e"]
    w.stellung_slider.setValue(pos)
    pump(10)
    sw = w._st_w
    sp = sw["spiel"]
    f = w.scale_spinbox.value()
    fn = "–" if e.get("normalkraft") is None else f"{e['normalkraft']:.2f} N"
    ft = "–" if e.get("reibkraft") is None else f"{e['reibkraft']:.3f} N"
    print(f"Stellung {e['teil']} von {e['n_teil']}: Inkrement {e['exact_inkr']}, Zeit {e['zeit']:.3f}, "
          f"Normalkraft {fn}, Reibkraft {ft}, Überhöhung {f:g}", flush=True)
    a = w.plotter.renderer.actors.get("wiedergabe_text")
    if a is not None:
        print("  Text:", " ".join((a.GetText(i) or "") for i in range(4)).strip().replace("\n", " / "), flush=True)
    d, _ = eindringung(sp, 0, 1)
    d2, _ = eindringung(sp, 1, 0)
    print(f"  angezeigte Fläche: Haken→Block max {d.max():.4f} mm ({int((d > 1e-4).sum())} Punkte), "
          f"Block→Haken max {d2.max():.4f} mm ({int((d2 > 1e-4).sum())} Punkte)", flush=True)
    pts = np.asarray(sp.points)
    tp = np.rint(np.asarray(sp.point_data["_part"]))
    blk = pts[tp == 1]
    fp = np.array([blk[:, 0].min() + 0.6, blk[:, 1].mean(), blk[:, 2].min()])
    cam = w.plotter.camera
    cam.focal_point = tuple(fp)
    cam.position = tuple(fp + np.array([-6.0, -14.0, 8.0]))
    cam.up = (0.0, 0.0, 1.0)
    w.plotter.renderer.ResetCameraClippingRange()
    p1 = os.path.join(BILDER, f"KP1_N113_{kennung}_programm.png")
    foto_hilfe.foto(w, p1, groesse=(1100, 750))
    print("Bild:", p1, flush=True)
    cam.position = tuple(fp + np.array([0.0, -16.0, 0.0]))   # von der Seite (Blick in +y)
    w.plotter.renderer.ResetCameraClippingRange()
    p1b = os.path.join(BILDER, f"KP1_N113_{kennung}_programm_seite.png")
    foto_hilfe.foto(w, p1b, groesse=(1100, 750))
    print("Bild:", p1b, flush=True)
    p2 = os.path.join(BILDER, f"KP1_N113_{kennung}_schnitt.png")
    schnittbild(sp, p2, f"Stellung {e['teil']} von {e['n_teil']} (Exact), Überhöhung {f:g}, "
                f"Normalkraft {fn}")
    print("Bild:", p2, flush=True)
    for m in meld:
        print("Meldung:", m, flush=True)
    print(f"Dauer {time.perf_counter() - t0:.1f} s", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
