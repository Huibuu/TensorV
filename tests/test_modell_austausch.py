# testart: cpu
"""Test Modell-Austausch: Flächenabgleich mit Gesamtverschiebung/-drehung des Modells (CPU, keine GPU).
Aufruf: venv\\Scripts\\python.exe tests\\test_modell_austausch.py"""
import os, sys
# TR3 (Entscheid): Geschwindigkeitsprüfungen laufen nur auf dem eigenen Rechner; auf GitHub gilt nur „läuft und rechnet richtig“
AUF_GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
    import time
    from build123d import Box, Cylinder, Pos, Rot, Axis, fillet, Face
    from src.geometry.importer import part_from_solid
    from src.geometry.face_matching import plan_bc_transfer, estimate_rigid_transform, model_faces, model_diagonal

    def teil(dia=10.0):
        pt = Box(100, 40, 10) - Pos(20, 0, 0) * Cylinder(dia / 2, 10)
        pt = fillet(pt.edges().filter_by(Axis.Z).group_by(Axis.X)[-1], 4)
        return pt.solids()[0]

    def parts(s):
        return [part_from_solid("T", s)]

    def bcs_fuer(shape):
        """Lager an x = -50, Kraft auf x = +50 (Fläche mit dem größten bzw. kleinsten x-Schwerpunkt unter den Ebenen)."""
        fs = shape.faces()
        lag = min((f for f in fs if abs(f.normal_at().X + 1) < 1e-6), key=lambda f: f.center().X)
        kra = max((f for f in fs if abs(f.normal_at().X - 1) < 1e-6), key=lambda f: f.center().X)
        loch = [f for f in fs if f.geom_type.name == "CYLINDER" and f.area > 200]
        return [{"type": "support", "subtype": "Fest", "face_entries": [{"face": lag, "part_idx": 0}]},
                {"type": "force", "subtype": "Kraft Normal (N)", "face_entries": [{"face": kra, "part_idx": 0}]},
                {"type": "force", "subtype": "Druck (MPa)", "face_entries": [{"face": f, "part_idx": 0} for f in loch]}]

    alt = teil()
    old_parts = parts(alt)
    bcs = bcs_fuer(alt)
    check("Aufbau: drei Randbedingungen mit Flächen", len(bcs) == 3 and all(b["face_entries"] for b in bcs))

    def lauf(neu_shape, **kw):
        t0 = time.time()
        plans, nf = plan_bc_transfer(bcs, old_parts, parts(neu_shape), **kw)
        return plans, nf, time.time() - t0

    def wie_alt(plans, nf, neu_shape):
        """Gewählte neue Flächen liegen in der bewegten Lage an der erwarteten Stelle (Zuordnung Lager → Lagerfläche)."""
        return all(p.status == "auto" for p in plans)

    # --- 1) unverändert: keine Bewegung erkannt, alles automatisch
    plans, nf, dt = lauf(teil())
    check("unverändert: keine Transformation", all(p.transform is None for p in plans))
    check("unverändert: alles automatisch", all(p.status == "auto" for p in plans), [p.status for p in plans])

    # --- 2) Verschiebung (30, -12, 5)
    t = np.array([30.0, -12.0, 5.0])
    plans, nf, dt = lauf(Pos(*t) * teil())
    T = plans[0].transform
    check("Verschiebung: Transformation erkannt", T is not None and np.allclose(T.t, t, atol=0.2) and T.angle_deg < 0.1,
          None if T is None else f"t={np.round(T.t, 3)}, Winkel {T.angle_deg:.3f}°")
    check("Verschiebung: alle Randbedingungen automatisch", all(p.status == "auto" for p in plans), [p.status for p in plans])
    lag = nf[plans[0].new_indices[0]]
    check("Verschiebung: Lager auf der verschobenen Stirnfläche x = -20", abs(lag.centroid[0] - (-50 + t[0])) < 1e-3,
          f"x={lag.centroid[0]:.3f}")
    check("Verschiebung: Zeit des Abgleichs < 5 s (nur lokal)", dt < 5 or AUF_GITHUB, f"{dt:.2f} s")

    # --- 3) Drehung 35° um eine schräge Achse plus Verschiebung
    ax = Axis((0, 0, 0), (1, 2, 3))
    neu = Pos(-40, 15, 7) * (Rot(0, 0, 0) * alt.rotate(ax, 35.0))
    plans, nf, dt = lauf(neu)
    T = plans[0].transform
    check("Drehung 35° um schräge Achse: erkannt", T is not None and abs(T.angle_deg - 35.0) < 0.5,
          None if T is None else f"{T.angle_deg:.2f}°, Treffer {T.score * 100:.0f} % (ohne Bewegung {T.score_identity * 100:.0f} %)")
    check("Drehung: alle Randbedingungen automatisch", all(p.status == "auto" for p in plans), [p.status for p in plans])
    if T is not None and plans[0].new_indices:
        a = plans[0].old_faces[0]
        b = nf[plans[0].new_indices[0]]
        check("Drehung: Lager liegt auf der bewegten Fläche", np.linalg.norm(T.point(a.centroid) - b.centroid) < 0.1,
              f"Abstand {np.linalg.norm(T.point(a.centroid) - b.centroid):.4f} mm")
        check("Drehung: Normale mitgedreht", float(np.dot(T.vector(a.normal), b.normal)) > 0.9999)

    # --- 4) Bewegung plus geänderte Bohrung (Durchmesser 10 → 12): Fläche der Bohrung wird vorgeschlagen
    plans, nf, dt = lauf(Pos(*t) * teil(12.0))
    T = plans[0].transform
    st = [p.status for p in plans]
    check("Bewegung + Bohrung 12 mm: Transformation erkannt", T is not None and np.allclose(T.t, t, atol=0.2))
    check("Bewegung + Bohrung 12 mm: Lager und Kraft automatisch, Druck Vorschlag",
          st[0] == "auto" and st[1] == "auto" and st[2] == "suggest", st)
    check("Vorschlag nennt die Bewegung", any("verschoben" in r for r in plans[2].reasons), plans[2].reasons)

    # --- 5) nur Bohrung verschoben (Modell als Ganzes liegt noch): keine Gesamtbewegung
    neu = Box(100, 40, 10) - Pos(35, 5, 0) * Cylinder(5, 10)
    neu = fillet(neu.edges().filter_by(Axis.Z).group_by(Axis.X)[-1], 4).solids()[0]
    plans, nf, dt = lauf(neu)
    check("Bohrung verschoben: keine Gesamtbewegung", all(p.transform is None for p in plans))
    check("Bohrung verschoben: Druck als Vorschlag", plans[2].status == "suggest", plans[2].status)

    # --- 6) Schalter
    plans, nf, dt = lauf(Pos(*t) * teil(), detect_transform=False)
    check("Ohne Erkennung: alter Weg (Vorschläge)", all(p.transform is None for p in plans)
          and any(p.status != "auto" for p in plans), [p.status for p in plans])

    print("\nGESAMT:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
