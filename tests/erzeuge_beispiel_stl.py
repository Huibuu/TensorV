"""Erzeugt die STL-Übungsdatei der Mitmach-Führung aus dem eigenen Beispiel Lochplatte (Doku 53 § 6c, Doku 50).

Aufruf: venv\\Scripts\\python.exe tests\\erzeuge_beispiel_stl.py
Quelle: beispiele/lochplatte/Lochplatte_model.step (eigene Geometrie). Ziel: beispiele/lochplatte/Lochplatte_STL.stl.
Keine fremden Netze als Beispiel verwenden: alles unter beispiele/ wird mit dem Programm weitergegeben."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUELLE = os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_model.step")
ZIEL = os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte_STL.stl")


def erzeuge(ziel=ZIEL):
    from build123d import export_stl, import_step
    export_stl(import_step(QUELLE), ziel, tolerance=0.01, angular_tolerance=0.2)
    return ziel


if __name__ == "__main__":
    pfad = erzeuge()
    print(pfad, os.path.getsize(pfad), "Byte")
