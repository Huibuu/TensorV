"""Bild der 3D-Ansicht des Hauptfensters für Tests und Berichte. Das Hauptfenster rendert ohne sichtbares Fenster schwarz;
darum werden seine Zeichenobjekte (3D, 2D, Skalen, Griffe) in einen Offscreen-Plotter gehängt, mit derselben Kamera
gezeichnet und wieder ausgehängt (das Hauptfenster bleibt unverändert)."""
import os

import vtk
import pyvista as pv


def foto(fenster, pfad, groesse=(1100, 750)):
    # TR3: Auf dem GitHub-Läufer gibt es kein OpenGL (wglChoosePixelFormatARB fehlt, kein OSMesa): `screenshot` stürzt dort mit
    # Zugriffsverletzung ab (Exit 3221225477, test_tm2/test_tm3) statt eine Ausnahme zu werfen – Bilder sind ein Zusatz, also auslassen.
    if os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("FEM_KEINE_BILDER") == "1":
        raise RuntimeError("kein OpenGL auf diesem Rechner (GitHub-Läufer): Bild ausgelassen")
    ren = fenster.plotter.renderer
    props = list(ren.GetViewProps())
    pl = pv.Plotter(off_screen=True, window_size=list(groesse))
    for p in props:
        pl.renderer.AddViewProp(p)
    pl.renderer.SetBackground(ren.GetBackground())
    cam = vtk.vtkCamera()
    cam.DeepCopy(ren.GetActiveCamera())
    pl.renderer.SetActiveCamera(cam)
    pl.camera_set = True                       # sonst stellt PyVista beim Bild die Kamera auf alles ein (Ausschnitt ginge verloren)
    pl.renderer.ResetCameraClippingRange()
    try:
        pl.screenshot(pfad)
    finally:
        for p in props:
            pl.renderer.RemoveViewProp(p)
        pl.close()
    return pfad
