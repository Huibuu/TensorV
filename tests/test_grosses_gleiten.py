# testart: gpu
"""Großes Gleiten im Rapid-Modus (KS3, Doku 25 § 19, Doku 33 „KS3“). Aufruf:  venv/Scripts/python.exe tests/test_grosses_gleiten.py

Block 10 × 10 × 10 mm mittig auf einer Platte 30 × 10 × 4 mm (Stahl, Reibung μ = 0,25), Andruck F_N = 10 000 N senkrecht
zur Kontaktfläche, Blockseite um d verschoben. Beide Körper um 25° um y gedreht, das Voxelgitter bleibt achsparallel
(Kontaktfläche schräg im Gitter, wie Messung KS1). Rechenweg wie im GUI (tests/gui_like.py).
  1. kleiner Weg (0,05 mm < 0,5 Voxel): kein großes Gleiten, Reibkraft = μ·F_N
  2. Weg 8 Voxel: großes Gleiten (Teilschritte, Gegenpunkte neu), Reibkraft = μ·F_N, Normalkraft = F_N, gleitet ganz
  3. wie 2, Kontakt auf von Hand gewählte Flächen beschränkt (Blockunterseite, Plattenoberseite): gleiche Kräfte
  4. Haften trotz großem Weg einer anderen Last: Querkraft 0,2·F_N (< μ·F_N) und Platte samt Block um 8 Voxel verschoben
     → Reibkraft = Querkraft (Anker hält die Haftkraft über die Teilschritte)
Toleranz Kräfte ±1 % (Coulomb exakt), Konvergenz Pflicht.
"""
import os
import sys
import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import gui_like as G                                                  # noqa: E402
from src.physics import solver as S                                   # noqa: E402
from src.physics.contact import kontakte_mit_flaechen                 # noqa: E402
from build123d import Box, Align, Location                            # noqa: E402

MAT = {"E": 210000.0, "nu": 0.3, "rho": 7.85}
MU, F_N, ALPHA, RES = 0.25, 10000.0, 25.0, 66
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


a_ = np.radians(ALPHA)
R = np.array([[np.cos(a_), 0.0, np.sin(a_)], [0.0, 1.0, 0.0], [-np.sin(a_), 0.0, np.cos(a_)]])
EX, EZ = R[:, 0], R[:, 2]
parts = G.import_shapes([Box(30, 10, 4, align=(Align.CENTER, Align.CENTER, Align.MIN)),
                         Box(10, 10, 10, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(Location((0, 0, 4)))],
                        grid_frame=R)
vox, pitch = G.voxelize(parts, RES)
H = float(np.min(pitch)) if np.ndim(pitch) else float(pitch)


def flaeche(mitte_lokal, teil):
    ziel = R @ np.asarray(mitte_lokal, float)
    return G.faces(parts, lambda f: np.linalg.norm(np.array([f.center().X, f.center().Y, f.center().Z]) - ziel) < 1e-3,
                   part=teil)


def rechne(bcs, flaechen=False, option=False):
    k = {"part_a": 0, "part_b": 1, "type": "frictional", "mu": MU, "search": 0.2}
    if option:
        k["gleit_gross"] = True                       # KS6: Kontakt-Option „großes Gleiten möglich“
    if flaechen:
        k["faces_a"] = [e["hash"] for e in flaeche((0, 0, 4), 0)]           # Plattenoberseite
        k["faces_b"] = [e["hash"] for e in flaeche((0, 0, 4), 1)]           # Blockunterseite
    kontakte = kontakte_mit_flaechen([k], parts)
    if flaechen:
        check("Flächenwahl: Netze übergeben", kontakte[0].get("_netz_a") is not None and kontakte[0].get("_netz_b") is not None)
    return G.solve(parts, vox, pitch, bcs, material=MAT, contacts=kontakte, solver_module=S)


def grund():
    return [G.bc("support", "Fest", "", flaeche((0, 0, 0), 0)),
            G.bc("force", "Kraft Vektor X,Y,Z (N)", list(-F_N * EZ), flaeche((0, 0, 14), 1))]


def gleiten(d):
    return grund() + [G.bc("displacement", "Verschiebung Normal (mm)", -d, flaeche((5, 0, 9), 1))]


def kraefte(r):
    c = r["contact"]["summary"][0]
    return c, r["contact"]


# 1) kleiner Weg: Ablauf wie bisher
r_klein = rechne(gleiten(0.05))
c, info = kraefte(r_klein)
check("Kleiner Weg: kein großes Gleiten", not info.get("grosses_gleiten"), f"h = {H:.3f} mm")
check("Kleiner Weg: keine Stellungen (nur ein Teilschritt)", not (r_klein.get("stellungen") or []))
check("Kleiner Weg: Reibkraft = μ·F_N", abs(c["friction_force"] - MU * c["normal_force"]) <= 0.01 * MU * F_N,
      f"{c['friction_force']:.1f} vs {MU * c['normal_force']:.1f} N")
check("Kleiner Weg: konvergiert", info["converged"], f"{info['iterations']} Kontakt-Iterationen")

# 2) großer Weg (8 Voxel): Teilschritte mit neu gesuchten Gegenpunkten
d = 8 * H
r_gross = rechne(gleiten(d))
c, info = kraefte(r_gross)
check("Großer Weg: großes Gleiten aktiv", info.get("grosses_gleiten"), f"Weg {d:.3f} mm")
check("Großer Weg: Normalkraft = F_N", abs(c["normal_force"] - F_N) <= 0.01 * F_N, f"{c['normal_force']:.1f} N")
check("Großer Weg: Reibkraft = μ·F_N", abs(c["friction_force"] - MU * c["normal_force"]) <= 0.01 * MU * F_N,
      f"{c['friction_force']:.1f} vs {MU * c['normal_force']:.1f} N")
check("Großer Weg: gleitet ganz", c["closed_area"] >= 90.0 and c["sliding_area"] >= 0.9 * c["closed_area"],
      f"gleitend {c['sliding_area']:.1f}/{c['closed_area']:.1f} mm² (Kontaktfläche 100 mm²)")
check("Großer Weg: konvergiert", info["converged"], f"{info['iterations']} Kontakt-Iterationen")
F_R_auto = c["friction_force"]
# KS6: jeder Teilschritt ist als Stellung im Ergebnis (Verschiebung wächst mit dem Anteil, letzte Stellung = Lastschritt)
st = r_gross.get("stellungen") or []
um = np.linalg.norm(np.asarray(r_gross["displacements"]).reshape(-1, 3), axis=1).max()
n_t = len(st) + 1
check("Stellungen: ⌈Weg/Voxel⌉ Teilschritte → eine Stellung weniger vor dem Lastschritt",
      d / H <= n_t <= d / H + 1 and [e["teil"] for e in st] == list(range(1, n_t)) and all(e["n_teil"] == n_t for e in st),
      f"{n_t} Teilschritte, Weg {d / H:.2f} Voxel")
check("Stellungen: Verschiebung wächst linear mit dem Anteil (±5 %)",
      all(abs(float(np.linalg.norm(e["u"], axis=1).max()) - e["anteil"] * um) <= 0.05 * um for e in st))
check("Stellungen: konvergiert, Normalkraft wächst mit dem Lastanteil (Andruck linear von 0 auf F_N, ±2 %)",
      all(e["konvergiert"] and abs(e["normalkraft"] - e["anteil"] * F_N) <= 0.02 * F_N for e in st),
      str([round(e["normalkraft"]) for e in st]))
# KS7: Teilschrittverlauf und Kontakt-Ereignisse im Ergebnis (Grundlage für einen Voxel-Vorlauf der Exact-Rechnung)
ts = (r_gross.get("contact") or {}).get("teilschritte") or []
ev = (r_gross.get("contact") or {}).get("ereignisse") or []
zt = [e["zeit"] for e in ts]
check("Teilschritte: einer je Teilschritt, Zeit = Lastanteil steigend bis 1",
      len(ts) == n_t and all(b_ > a_ for a_, b_ in zip(zt, zt[1:])) and abs(zt[-1] - 1.0) < 1e-12
      and all(e["kontakte"] and e["kontakte"][0]["punkte"] > 0 for e in ts), f"{len(ts)} Einträge, Zeiten {np.round(zt, 3)}")
n_ev = np.asarray(ev[0]["normale"], float) if ev and ev[0].get("normale") is not None else np.zeros(3)
check("Ereignisse ebene Fläche: nur Kontaktbeginn im ersten Teilschritt, Normale senkrecht zur Fläche (±5°)",
      [e["art"] for e in ev] == ["beginn"] and abs(ev[0]["zeit"] - 1.0 / n_t) < 1e-12 and ev[0]["zeit_vorher"] == 0.0
      and abs(abs(float(n_ev @ EZ)) - 1.0) < 1.0 - np.cos(np.radians(5.0)),
      f"{[(e['art'], round(e['zeit'], 3)) for e in ev]}, Normale {np.round(n_ev, 3)}")

# 3) wie 2, Kontakt nur auf den gewählten Flächen
c, info = kraefte(rechne(gleiten(d), flaechen=True))
check("Gewählte Flächen: Reibkraft = μ·F_N", abs(c["friction_force"] - MU * c["normal_force"]) <= 0.01 * MU * F_N,
      f"{c['friction_force']:.1f} N (automatisch {F_R_auto:.1f} N)")
check("Gewählte Flächen: Normalkraft = F_N", abs(c["normal_force"] - F_N) <= 0.01 * F_N, f"{c['normal_force']:.1f} N")
check("Gewählte Flächen: konvergiert", info["converged"], f"{info['iterations']} Kontakt-Iterationen")

# 4) Haften über große Verschiebung: Platte unten um 8 Voxel verschoben (statt fest), Block folgt haftend
bcs = [G.bc("displacement", "Verschiebung Vektor (mm)", list(d * EX), flaeche((0, 0, 0), 0)),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", list(-F_N * EZ), flaeche((0, 0, 14), 1)),
       G.bc("force", "Kraft Vektor X,Y,Z (N)", list(0.2 * F_N * EX), flaeche((-5, 0, 9), 1))]
c, info = kraefte(rechne(bcs))
check("Haften mitgenommen: großes Gleiten aktiv", info.get("grosses_gleiten"))
check("Haften mitgenommen: Reibkraft = Querkraft", abs(c["friction_force"] - 0.2 * F_N) <= 0.01 * 0.2 * F_N,
      f"{c['friction_force']:.1f} vs {0.2 * F_N:.1f} N")
check("Haften mitgenommen: überwiegend Haften", c["sliding_area"] < 0.5 * c["closed_area"],
      f"gleitend {c['sliding_area']:.1f}/{c['closed_area']:.1f} mm²")
check("Haften mitgenommen: konvergiert", info["converged"], f"{info['iterations']} Kontakt-Iterationen")

# 5) KS6: Kontakt-Option bei reiner Kraftvorgabe (kein Weg → keine Automatik). Platte fest, Andruck F_N, Querkraft 0,2·F_N < μ·F_N:
#    Block haftet (exakt: Reibkraft = Querkraft). Mit Option rechnet der Löser Teilschritte über den Lastanteil
bcs5 = grund() + [G.bc("force", "Kraft Vektor X,Y,Z (N)", list(0.2 * F_N * EX), flaeche((-5, 0, 9), 1))]
c0, info0 = kraefte(rechne(bcs5))
check("Kraftvorgabe ohne Option: kein großes Gleiten (wie bisher)", not info0.get("grosses_gleiten"))
check("Kraftvorgabe ohne Option: Reibkraft = Querkraft", abs(c0["friction_force"] - 0.2 * F_N) <= 0.01 * 0.2 * F_N,
      f"{c0['friction_force']:.1f} vs {0.2 * F_N:.1f} N")
r5 = rechne(bcs5, option=True)
c5, info5 = kraefte(r5)
st5 = r5.get("stellungen") or []
from src.physics.contact import GROSS_KRAFT_TEILE                      # noqa: E402
check("Kraftvorgabe mit Option: großes Gleiten aktiv, Teilschritte über den Lastanteil", info5.get("grosses_gleiten")
      and len(st5) == GROSS_KRAFT_TEILE - 1, f"{len(st5)} Stellungen")
check("Kraftvorgabe mit Option: Reibkraft = Querkraft (±1 %) wie ohne Option", abs(c5["friction_force"] - 0.2 * F_N) <= 0.01 * 0.2 * F_N
      and abs(c5["friction_force"] - c0["friction_force"]) <= 0.01 * 0.2 * F_N, f"{c5['friction_force']:.1f} vs {c0['friction_force']:.1f} N")
check("Kraftvorgabe mit Option: Normalkraft = F_N (±1 %), überwiegend Haften, konvergiert",
      abs(c5["normal_force"] - F_N) <= 0.01 * F_N and c5["sliding_area"] < 0.5 * c5["closed_area"] and info5["converged"],
      f"{c5['normal_force']:.1f} N, gleitend {c5['sliding_area']:.1f}/{c5['closed_area']:.1f} mm²")
check("Kraftvorgabe mit Option: Stellungen wachsen mit dem Lastanteil (Normalkraft j/n · F_N, ±2 %)",
      all(abs(e["normalkraft"] - e["anteil"] * F_N) <= 0.02 * F_N for e in st5),
      str([round(e["normalkraft"]) for e in st5]))

# KS7: Ereigniserkennung aus einem vorgegebenen Verlauf (ohne Rechnung): Schräge 30° → Rastfläche (Knick 30° über drei
# Teilschritte), Sprung, Kontaktende
from src.physics.contact import kontakt_ereignisse                    # noqa: E402


def bild(n_grad, punkte=10):
    a = np.radians(n_grad)
    return [{"kontakt": 0, "seite": 1, "gegen": 0, "punkte": punkte, "flaeche": 0.1 * punkte, "normalkraft": 1.0 * punkte,
             "reibkraft": 0.0, "ort": [0.0, 0.0, 0.0], "ort_gegen": [0.0, 0.0, 0.0],
             "normale": [np.sin(a), 0.0, np.cos(a)] if punkte else None}]


vl = [{"schritt": 1, "teil": j, "zeit": j / 8, "sprung": 0.0, "kontakte": b}
      for j, b in enumerate([bild(0, 0), bild(30), bild(30), bild(20), bild(10), bild(0), bild(0), bild(0, 0)], start=1)]
vl[6]["sprung"] = 0.75
ev_s = kontakt_ereignisse(vl)
check("Ereigniserkennung: Beginn, Flächenwechsel (> 15° zur Normale beim letzten Ereignis), Sprung, Ende mit Zeit davor",
      [(e["art"], e["teil"]) for e in ev_s] == [("beginn", 2), ("flaechenwechsel", 5), ("sprung", 7), ("ende", 8)]
      and ev_s[1]["zeit_vorher"] == 4 / 8 and abs(ev_s[1]["winkel"] - 20.0) < 1e-9 and ev_s[2]["sprung_mm"] == 0.75,
      str([(e["art"], e["teil"], round(e.get("winkel", 0.0), 1)) for e in ev_s]))
# Rollenwechsel: erst steht der Kontaktort der Kontaktseite (Rundung gleitet über die Gegenfläche), ab Teilschritt 4 steht der der
# Gegenseite (deren Kante trägt, die Fläche der Kontaktseite gleitet darüber) – Weg 1 Voxel je Teilschritt
vr = []
for j in range(1, 7):
    b = bild(0)
    b[0]["ort"] = [0.0, 0.0, 0.0] if j <= 3 else [float(j - 3), 0.0, 0.0]
    b[0]["ort_gegen"] = [float(-j), 0.0, 0.0] if j <= 3 else [-3.0, 0.0, 0.0]
    vr.append({"schritt": 1, "teil": j, "zeit": j / 6, "sprung": 0.0, "h": 1.0, "kontakte": b})
ev_r = kontakt_ereignisse(vr)
check("Ereigniserkennung: Rollenwechsel, wenn der Kontaktort der Gegenseite stehen bleibt (Kante der Gegenseite trägt)",
      [(e["art"], e["teil"], e.get("traeger")) for e in ev_r] == [("beginn", 1, None), ("rollenwechsel", 4, 0)],
      str([(e["art"], e["teil"], e.get("traeger")) for e in ev_r]))

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
