# testart: cpu
"""Test Breite der Kontaktzone (ContactModel._closed_width): ebene Streifen, Kreisfläche, Halbzylinder, ganzer Ring (CPU).
Aufruf: venv\\Scripts\\python.exe tests\\test_kontaktbreite.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from types import SimpleNamespace
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def main():
    from src.physics.contact import ContactModel
    f = ContactModel._closed_width

    def breite(X, N, h):
        """Zone aus Punkten X mit Normalen N, alle geschlossen; Punktfläche h²."""
        obj = SimpleNamespace(xs=X, n=N, area=np.full(len(X), h * h), _ring_width=ContactModel._ring_width)
        return float(f(obj, np.ones(len(X), bool), np.ones(len(X))))

    h = 0.5
    g = np.arange(0, 20 + 1e-9, h)
    # 1) ebener Streifen 4 mm × 20 mm (Hertz-Linienkontakt), Normale +z
    xx, yy = np.meshgrid(np.arange(-2, 2 + 1e-9, h), g)
    X = np.c_[xx.ravel(), yy.ravel(), np.zeros(xx.size)]
    N = np.tile([0, 0, 1.0], (len(X), 1))
    w = breite(X, N, h)
    check("Streifen 4 mm: Breite 4 mm (+ ein Punktabstand)", abs(w - 4.0) <= h + 0.1, f"{w:.2f} mm")
    # 2) Kreisfläche Durchmesser 10 mm
    gx, gy = np.meshgrid(np.arange(-5, 5 + 1e-9, h), np.arange(-5, 5 + 1e-9, h))
    ins = gx ** 2 + gy ** 2 <= 25
    X = np.c_[gx[ins], gy[ins], np.zeros(ins.sum())]
    w = breite(X, np.tile([0, 0, 1.0], (len(X), 1)), h)
    check("Kreisfläche Ø 10 mm: Breite 10 mm", abs(w - 10.0) <= h + 0.1, f"{w:.2f} mm")
    # 3) Halbzylinder (Bolzen in Bohrung, Last einseitig): R = 10 mm, Bogen 180°, axial 6 mm  -> Breite = axial 6 mm
    R = 10.0
    for ax_len, bogen_deg, soll in ((6.0, 180.0, 6.0), (40.0, 180.0, np.pi * R), (12.0, 60.0, R * np.radians(60.0))):
        th = np.radians(np.arange(-bogen_deg / 2, bogen_deg / 2 + 1e-9, h / R * 180 / np.pi))
        z = np.arange(0, ax_len + 1e-9, h)
        tt, zz = np.meshgrid(th, z)
        X = np.c_[R * np.cos(tt).ravel(), R * np.sin(tt).ravel(), zz.ravel()]
        N = np.c_[np.cos(tt).ravel(), np.sin(tt).ravel(), np.zeros(tt.size)]
        w = breite(X, N, h)
        check(f"Halbzylinder/Bogen {bogen_deg:g}° axial {ax_len:g} mm: Breite {soll:.1f} mm", abs(w - soll) <= 1.5 * h + 0.03 * soll,
              f"{w:.2f} mm")
    # 4) ganzer Ring (360°), axial 5 mm
    th = np.radians(np.arange(0, 360, h / R * 180 / np.pi))
    z = np.arange(0, 5 + 1e-9, h)
    tt, zz = np.meshgrid(th, z)
    X = np.c_[R * np.cos(tt).ravel(), R * np.sin(tt).ravel(), zz.ravel()]
    N = np.c_[np.cos(tt).ravel(), np.sin(tt).ravel(), np.zeros(tt.size)]
    w = breite(X, N, h)
    check("Ganzer Ring, axial 5 mm: Breite 5 mm", abs(w - 5.0) <= 1.5 * h, f"{w:.2f} mm")
    # 5) Ring um eine schräge Achse (Achse (1,2,2)/3)
    ax = np.array([1.0, 2.0, 2.0]) / 3.0
    e1 = np.cross(ax, [0, 0, 1.0]); e1 /= np.linalg.norm(e1)
    e2 = np.cross(ax, e1)
    th = np.radians(np.arange(-90, 90 + 1e-9, h / R * 180 / np.pi))
    z = np.arange(0, 7 + 1e-9, h)
    tt, zz = np.meshgrid(th, z)
    rad = np.cos(tt).ravel()[:, None] * e1 + np.sin(tt).ravel()[:, None] * e2
    X = R * rad + zz.ravel()[:, None] * ax
    w = breite(X, rad, h)
    check("Halbzylinder um schräge Achse, axial 7 mm: Breite 7 mm", abs(w - 7.0) <= 1.5 * h, f"{w:.2f} mm")
    print("\nGESAMT:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
