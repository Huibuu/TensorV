# testart: gpu
"""KR3: Rapid-Kontakt – Zwischenstellungen ohne Durchdringung und ohne kraftlose Berührung (Befunde N7, N2-Rest, N8;
Doku 25 § 19.12, Doku 33 „KR3“).

Projekt des Nutzers „Schnapphaken modifiziert“ (<Referenzordner>, Kopie; Haken ABS, Block starr, Weg −5,5 mm, Reibung 0,2,
298 034 Voxel), Rapid wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve). Je Stellung werden die echten
CAD-Flächen beider Bauteile mit der Verschiebung verformt und gegeneinander geprüft (nicht die Voxelwürfel):
  1. keine Stellung, in der sich die Flächen mehr als 0,5 Voxel durchdringen (vorher bis 8,1 Voxel),
  2. keine Stellung ohne Kontaktkraft, solange sich die Flächen berühren (Abstand ≤ 0,5 Voxel; vorher bis 14 Stellungen),
  3. keine grobe Kraftspitze: Normalkraft höchstens 50 N (vorher 104–155 N beim Einrasten bzw. 3 380 N nach Mitreißen der Spitze;
     gemessen 16–34 N, die Restspitze beim Einrasten ist offen, Doku 33 „KR3“),
  4. Rechnung ohne vorzeitigen Abbruch, eingerastet (Endkraft 0), Anteil der Stellungen steigt (auch nach Halbierungen),
  5. Fortschrittsanzeige (N8): „Lastschritt 1 von 1 · Teilschritt b von c · Kontaktrunde k von höchstens 60“ im Fenster
     und in der Statusleiste.
Dauer ~3 min (RTX 3070 Laptop). Aufruf: venv\\Scripts\\python.exe tests\\test_kr3.py
"""
import os
import re
import sys
import time
import shutil
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
QUELLE = r"<Referenzordner>\Schnapphaken modifiziert"
ERG = []


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def main():
    import numpy as np
    import warp as wp
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    import src.progress_window as PW
    from src.physics import solver as S
    from src.physics import contact as C
    from src.physics.field_mapping import VoxelFieldMapper, subdivide_long_triangles

    if not os.path.isdir(QUELLE):
        print(f"SKIP: Projekt {QUELLE} fehlt")
        return 0
    meldungen = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meldungen.append((_n, a[1] if len(a) > 1 else "",
                                                                                      str(a[2]) if len(a) > 2 else ""))))
    fang, stellen = {}, []
    alt_init = S.WarpSolver.__init__

    def init_(self, *a, **k):
        alt_init(self, *a, **k)
        fang["solver"] = self
    S.WarpSolver.__init__ = init_
    alt_stelle = PW.SolveProgress.stelle

    def stelle_(self, text):
        alt_stelle(self, text)
        if text:
            stellen.append((text, self.phase_label.text()))
            p = self.parent()
            while p is not None and not hasattr(p, "statusBar"):
                p = p.parent()
            fang["status"] = p.statusBar().currentMessage() if p is not None else ""
    PW.SolveProgress.stelle = stelle_

    ziel = tempfile.mkdtemp(prefix="test_kr3_")
    for f in os.listdir(QUELLE):
        if os.path.isfile(os.path.join(QUELLE, f)):
            shutil.copy2(os.path.join(QUELLE, f), ziel)
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meldungen.append(("critical", title, short_text))
    w.update_results_visualization = lambda *a, **k: None
    w.load_project_file(os.path.join(ziel, "Schnapphaken modifiziert.json"))
    t0 = time.perf_counter()
    w.computed_results = None
    w.on_solve()
    dt = time.perf_counter() - t0
    res = w.computed_results or {}
    s = fang["solver"]
    h = float(np.min(s.h))
    stell = list(res.get("stellungen") or [])
    print(f"Rechnung {dt:.1f} s, {len(stell)} Stellungen, h = {h:.4f} mm", flush=True)
    check("Rechnung mit Stellungen", len(stell) >= 40, f"{len(stell)} Stellungen")
    if not stell:
        print(f"\nGESAMT: {sum(ERG)}/{len(ERG)} bestanden (ohne Stellungen abgebrochen)", flush=True)
        return 1
    abbruch = [m for m in meldungen if "vorzeitig" in (m[1] + m[2]) or "nicht weiter" in (m[1] + m[2])]
    check("kein vorzeitiger Abbruch", not abbruch and not (res.get("abbruch")), str(abbruch[:1]))

    # echte Flächen beider Bauteile, verformt
    mapper = VoxelFieldMapper(s.voxel_mesh)
    teile = []
    for m in s.cad_parts_meshes[:2]:
        sf = subdivide_long_triangles(m.triangulate().clean(), 0.5 * h)
        teile.append((np.asarray(sf.points, dtype=np.float64), sf.faces.reshape(-1, 4)[:, 1:].astype(np.int32)))

    def abstand(Pq, Pm, Tm):
        wm = wp.Mesh(points=wp.array(Pm.astype(np.float32), dtype=wp.vec3), indices=wp.array(Tm.reshape(-1), dtype=wp.int32))
        n = len(Pq)
        cl, fn, sg = wp.zeros(n, dtype=wp.vec3), wp.zeros(n, dtype=wp.vec3), wp.zeros(n, dtype=float)
        fc, fd = wp.zeros(n, dtype=wp.int32), wp.zeros(n, dtype=wp.int32)
        wp.launch(C._naechster_kernel, dim=n, inputs=[wm.id, wp.array(Pq.astype(np.float32), dtype=wp.vec3), 5.0, 1,
                                                       cl, fn, sg, fc, fd])
        d = np.linalg.norm(Pq - cl.numpy().astype(np.float64), axis=1)
        return np.where(fd.numpy().astype(bool), d * np.where(sg.numpy() < 0, -1.0, 1.0), np.inf)

    def spalt(u):
        u3 = np.asarray(u, dtype=np.float64).reshape(-1, 3)
        Pd = [P + np.nan_to_num(mapper.interpolate(P, {"u": u3}, part=np.full(len(P), p))["u"])
              for p, (P, _) in enumerate(teile)]
        return min(float(np.min(abstand(Pd[0], Pd[1], teile[1][1]))), float(np.min(abstand(Pd[1], Pd[0], teile[0][1]))))

    pen, ohne, fn_max = [], [], 0.0
    for i, e in enumerate(stell):
        g = spalt(e["u"]) / h                           # < 0: Durchdringung in Voxeln
        fn = float(e.get("normalkraft") or 0.0)
        fn_max = max(fn_max, fn)
        if g < -0.5:
            pen.append((i + 1, round(-g, 2)))
        if g < 0.5 and fn < 1e-3:
            ohne.append((i + 1, round(g, 2)))
    check("keine Stellung mit Durchdringung > 0,5 Voxel", not pen, str(pen[:6]))
    check("keine Stellung ohne Kraft bei Berührung", not ohne, str(ohne[:6]))
    check("keine grobe Kraftspitze (Normalkraft ≤ 50 N)", fn_max <= 50.0, f"max {fn_max:.2f} N")
    fn_ende = [float(e.get("normalkraft") or 0.0) for e in stell[-5:]]
    check("eingerastet (Kraft am Ende 0)", max(fn_ende) < 1e-3, str([round(x, 4) for x in fn_ende]))
    ant = [float(e["anteil"]) for e in stell]
    check("Anteil der Stellungen steigt", all(b > a for a, b in zip(ant, ant[1:])) and ant[-1] < 1.0,
          f"{ant[:3]} … {ant[-2:]}")
    vt = (res.get("contact") or {}).get("teilschritte") or []
    check("Überdeckung je Teilschritt erfasst", vt and all("eindringung" in v for v in vt),
          f"max {max([v.get('eindringung', 0.0) for v in vt] or [0]) / h:.2f} Voxel")
    # RR1: seit ST1 (N87, 8655fbb) heißt es nach einer Teilschritt-Halbierung „Teilschritt j – x % des Lastschritts (Teilschritte verkleinert)“
    muster = re.compile(r"^Lastschritt 1 von 1 · Teilschritt \d+( von \d+| – \d+ % des Lastschritts \(Teilschritte verkleinert\)) · Kontaktrunde \d+ von höchstens 60$")
    check("Fortschritt: Lastschritt · Teilschritt · Kontaktrunde", stellen and all(muster.match(t) for t, _ in stellen),
          stellen[-1][0] if stellen else "keine Anzeige")
    check("Fortschritt steht im Fenster", stellen and stellen[-1][1].startswith(stellen[-1][0]), stellen[-1][1] if stellen else "")
    check("Fortschritt in der Statusleiste", fang.get("status", "").startswith("Lastschritt 1 von 1"), fang.get("status", ""))
    print(f"Dauer Rechnung {dt:.1f} s", flush=True)
    w.computed_results = None
    shutil.rmtree(ziel, ignore_errors=True)
    print(f"\nGESAMT: {sum(ERG)}/{len(ERG)} bestanden", flush=True)
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(rc)
