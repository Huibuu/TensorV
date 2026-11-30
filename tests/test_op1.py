# testart: gpu
"""OP1 (Runde O, Doku 57 § 2.1, Doku 33 „OP1“): Rapid-Kern – Kräftebilanz je Bauteil im Gleichungslöser (starres Bauteil unter
Wegvorgabe), Lagerreaktionen aller Lagerarten (R11/U108). Rechenweg wie im GUI (tests/gui_like.py bzw. Hauptfenster).
Aufruf:  venv/Scripts/python.exe tests/test_op1.py [--nur R11,STARR]

  R11    Lagerreaktion für gleitend/Symmetrie (drei Flächen mit gemeinsamen Kanten), elastische Bettung, Zylinderlager und
         Kraft an der Wegvorgabe: Summe der Reaktionen + aufgebrachte Kräfte = 0 (±1 % der Last), Reaktion je Lager =
         gesperrte Lastkomponente (±1 %), Kräftebilanz der Anzeige (bericht.kraeftebilanz) ≤ 1 %
  STARR  Schnapphaken P18 (Prüffall, Auflösung 120, Weg −3 mm, Reibung μ = 0,2) mit „starrem“ Gegenstück (E × 1000):
         Lagerkraft an der Wurzel = Kontaktkraft = Kraft an der Wegvorgabe (±1 %), R_x/R_z = μ (±5 %); zweimal gerechnet
         gleich (≤ 0,1 %). Bis v5.2.9 hörte der Gleichungslöser zu früh auf (Restkraft ~19 N bei 3 N Kontaktkraft).
"""
import argparse
import json
import os
import sys
import tempfile

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import gui_like as G                                                     # noqa: E402
from build123d import Box, Cylinder, Align                               # noqa: E402

ok = True
MIN3 = (Align.MIN,) * 3
STAHL = {"E": 210000.0, "nu": 0.3, "rho": 7.85}
KVEK = "Kraft Vektor X,Y,Z (N)"
GLEIT = "Gleitend/Symmetrie (nur Normal gesperrt)"
BETT = "Elastisch gebettet (Bettung N/mm³)"
ZYL = "Zylindrisch (radial/tangential/axial)"
FEST = "Fest (XYZ gesperrt)"


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" – {info}" if info else ""), flush=True)


def flaeche(parts, axis, value, part=None):
    return G.faces(parts, G.plane_at(axis, value), part=part)


def summe_reaktionen(r):
    return np.sum([np.asarray(s["force"], dtype=np.float64) for s in (r.get("support_reactions") or [])], axis=0)


def bilanz(name, r, F_last):
    """Σ Lagerreaktionen + Last + Kraft der Wegvorgaben = 0 (±1 % von |Last|), Anzeige-Kräftebilanz ≤ 1 %."""
    from src.postprocessing.bericht import kraeftebilanz
    F_last = np.asarray(F_last, dtype=np.float64)
    R = summe_reaktionen(r)
    W = np.asarray(r.get("weg_kraft", np.zeros(3)), dtype=np.float64)
    ref = max(float(np.linalg.norm(F_last)), float(np.linalg.norm(W)), 1e-12)
    rest = float(np.linalg.norm(R + F_last + W)) / ref
    check(f"{name}: Σ Reaktionen + Last + Wegvorgabe = 0 (±1 %)", rest <= 0.01,
          f"Σ R {np.round(R, 3)} N, Last {np.round(F_last, 3)} N, Wegvorgabe {np.round(W, 3)} N, Rest {100 * rest:.3f} %")
    kb = kraeftebilanz(r)
    check(f"{name}: Kräftebilanz der Anzeige ≤ 1 %", np.isfinite(kb["abweichung_pct"]) and kb["abweichung_pct"] <= 1.0,
          f"{kb['abweichung_pct']:.3f} %")


# --------------------------------------------------------------------------------------------------------- R11
def test_r11():
    # a) Würfel auf drei Symmetrieebenen (gemeinsame Kanten und Ecke), schräge Kraft oben: jede Ebene trägt genau ihre
    #    Normalkomponente; bis v5.2.9 lieferte der Rechenkern für gleitende Lager keine Reaktion
    parts = G.import_shapes([Box(20, 20, 20, align=MIN3)])
    vox, pitch = G.voxelize(parts, 40)
    F = np.array([300.0, -200.0, -1000.0])
    bcs = [G.bc("support", GLEIT, "", flaeche(parts, 0, 0.0), key="x0"),
           G.bc("support", GLEIT, "", flaeche(parts, 1, 0.0), key="y0"),
           G.bc("support", GLEIT, "", flaeche(parts, 2, 0.0), key="z0"),
           G.bc("force", KVEK, F.tolist(), flaeche(parts, 2, 20.0))]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    rec = {s["key"]: np.asarray(s["force"]) for s in r.get("support_reactions") or []}
    check("R11 Würfel: drei gleitende Lager mit Reaktion", set(rec) == {"x0", "y0", "z0"}, sorted(rec))
    for k, ax in (("x0", 0), ("y0", 1), ("z0", 2)):
        if k in rec:
            soll = np.zeros(3)
            soll[ax] = -F[ax]
            d = float(np.linalg.norm(rec[k] - soll)) / float(np.linalg.norm(F))
            check(f"R11 Würfel: Lager {k} trägt −F_{'xyz'[ax]} (±1 % von |F|)", d <= 0.01,
                  f"{np.round(rec[k], 3)} N gegen {np.round(soll, 3)} N")
    bilanz("R11 Würfel", r, F)

    # b) Platte elastisch gebettet + zwei Symmetrieebenen, Kraft schräg
    parts = G.import_shapes([Box(20, 10, 4, align=MIN3)])
    vox, pitch = G.voxelize(parts, 40)
    F = np.array([0.0, 0.0, -2000.0])
    bcs = [G.bc("support", BETT, "", flaeche(parts, 2, 0.0), bedding=50.0, key="bett"),
           G.bc("support", GLEIT, "", flaeche(parts, 0, 0.0), key="x0"),
           G.bc("support", GLEIT, "", flaeche(parts, 1, 0.0), key="y0"),
           G.bc("force", KVEK, F.tolist(), flaeche(parts, 2, 4.0))]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    rec = {s["key"]: np.asarray(s["force"]) for s in r.get("support_reactions") or []}
    check("R11 Bettung: Reaktion der Bettung ausgewiesen", "bett" in rec, sorted(rec))
    if "bett" in rec:
        check("R11 Bettung: Bettung trägt die Last (F_z ±1 %)", abs(rec["bett"][2] - 2000.0) <= 20.0, f"{np.round(rec['bett'], 3)} N")
    bilanz("R11 Bettung", r, F)

    # c) Zylinder: Zylinderlager (radial + tangential) am Mantel, Boden gleitend, Kraft quer + axial oben
    parts = G.import_shapes([Cylinder(10.0, 40.0, align=(Align.CENTER, Align.CENTER, Align.MIN))])
    vox, pitch = G.voxelize(parts, 60)
    F = np.array([400.0, 0.0, -1000.0])
    bcs = [G.bc("support", ZYL, "", G.faces(parts, G.cylinder_r(10.0)), cyl_lock=["radial", "tangential"], key="zyl"),
           G.bc("support", GLEIT, "", flaeche(parts, 2, 0.0), key="boden"),
           G.bc("force", KVEK, F.tolist(), flaeche(parts, 2, 40.0))]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    rec = {s["key"]: np.asarray(s["force"]) for s in r.get("support_reactions") or []}
    check("R11 Zylinder: Zylinderlager und Boden mit Reaktion", {"zyl", "boden"} <= set(rec), sorted(rec))
    if {"zyl", "boden"} <= set(rec):
        check("R11 Zylinder: Mantel trägt die Querkraft (F_x ±1 % von |F|)", abs(rec["zyl"][0] + F[0]) <= 0.01 * np.linalg.norm(F),
              f"{np.round(rec['zyl'], 3)} N")
        check("R11 Zylinder: Boden trägt die Axialkraft (F_z ±1 % von |F|)", abs(rec["boden"][2] + F[2]) <= 0.01 * np.linalg.norm(F),
              f"{np.round(rec['boden'], 3)} N")
    bilanz("R11 Zylinder", r, F)

    # d) Zugstab: Wurzel fest, Ende Wegvorgabe −0,05 mm in x → Kraft an der Wegvorgabe = −Lagerreaktion
    parts = G.import_shapes([Box(40, 10, 10, align=MIN3)])
    vox, pitch = G.voxelize(parts, 60)
    bcs = [G.bc("support", FEST, "", flaeche(parts, 0, 0.0), key="fest"),
           G.bc("displacement", "Verschiebung Vektor (mm)", [-0.05, 0.0, 0.0], flaeche(parts, 0, 40.0), key="weg")]
    r = G.solve(parts, vox, pitch, bcs, material=STAHL)
    W = np.asarray(r.get("weg_kraft", np.zeros(3)))
    wk = r.get("weg_kraefte") or []
    check("R11 Wegvorgabe: Kraft je Wegvorgabe ausgewiesen", len(wk) == 1 and wk[0].get("key") == "weg", wk)
    soll = 210000.0 * 100.0 * 0.05 / 40.0                      # F = E·A·u/L (Querdehnung frei bis auf die Wurzel)
    check("R11 Wegvorgabe: Kraft ≈ E·A·u/L (±5 %, Wurzel fest)", abs(-W[0] / soll - 1) <= 0.05, f"{W[0]:.1f} N gegen −{soll:.1f} N")
    bilanz("R11 Wegvorgabe", r, np.zeros(3))


# --------------------------------------------------------------------------------------------------------- STARR
def test_starr():
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QDialog
    app = QApplication.instance() or QApplication(sys.argv)          # noqa: F841
    import src.main as M
    cd = os.path.join(_ROOT, "validation", "cases")
    d = json.load(open(os.path.join(cd, "P18_Schnapphaken.json"), encoding="utf-8"))
    d["cad_path"] = os.path.join(cd, d["cad_path"])
    d["resolution"] = 120
    d["part_materials"]["1"]["starr"] = True                          # Gegenstück „starr“ (E × 1000)
    for b in d["bcs"]:
        if b["type"] == "displacement":
            b["value"] = [-3.0, 0.0, 0.0]
            b.pop("schritte", None)
    proj = os.path.join(tempfile.mkdtemp(prefix="op1_"), "P18_Schnapphaken.json")
    json.dump(d, open(proj, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (proj, ""))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, **k: None))
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    w = M.MainWindow()
    w.update_results_visualization = lambda *a, **k: None
    w.on_load_project()
    werte = []
    for lauf in (1, 2):
        w.computed_results = None
        w.on_solve()
        r = w.computed_results or {}
        if r.get("displacements") is None:
            check(f"STARR Lauf {lauf}: Ergebnis da", False)
            return
        R = np.asarray(r["support_reactions"][0]["force"], dtype=np.float64)
        Wk = np.asarray(r.get("weg_kraft", np.zeros(3)), dtype=np.float64)
        summ = (r.get("contact") or {}).get("summary") or [{}]
        F_n = float(summ[0].get("normal_force", np.nan))
        werte.append(R)
        print(f"STARR Lauf {lauf}: Wurzel R {np.round(R, 4)} N, Wegvorgabe {np.round(Wk, 4)} N, F_n {F_n:.4f} N", flush=True)
    R1, R2 = werte
    check("STARR: Wurzelkraft = −Kraft an der Wegvorgabe (±1 %)", float(np.linalg.norm(R1 + Wk)) <= 0.01 * float(np.linalg.norm(R1)),
          f"R {np.round(R1, 4)}, Weg {np.round(Wk, 4)}")
    check("STARR: Auslenkkraft R_z = Kontakt-Normalkraft (±1 %)", abs(R1[2] / F_n - 1) <= 0.01, f"R_z {R1[2]:.4f}, F_n {F_n:.4f}")
    check("STARR: Rastfläche R_x/R_z = μ = 0,2 (±5 %)", abs(R1[0] / R1[2] / 0.2 - 1) <= 0.05, f"{R1[0] / R1[2]:.4f}")
    check("STARR: zweimal gerechnet gleich (≤ 0,1 %)", float(np.linalg.norm(R1 - R2)) <= 1e-3 * float(np.linalg.norm(R1)),
          f"{np.round(R1, 5)} / {np.round(R2, 5)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur", default="R11,STARR")
    a = ap.parse_args()
    nur = {s.strip().upper() for s in a.nur.split(",")}
    if "R11" in nur:
        test_r11()
    if "STARR" in nur:
        test_starr()
    print("ERGEBNIS: " + ("ALLE BESTANDEN" if ok else "FEHLER"), flush=True)
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)
