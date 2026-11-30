# testart: gpu
"""KT2 (K1/K2/K3): Kontakt in Rapid und Exact gleich behandeln.

Fälle (über fem_api wie im Programm; Rapid = Hauptfenster, Exact = praezise_rechnen):
 K3 Winkel (Platte 40×20×10 + Wand 10×20×20) mit Block 20×20×10, der auf der Platte liegt und die Wand berührt.
    Verbund NUR auf der Bodenfläche gewählt, Block wird mit 1 000 N von der Wand weggezogen:
    Rapid setzt keine Kontaktpunkte an die Wand (Kraft dort 0 ± 1e-6 der Last), u_x Rapid ↔ Exact ±2 %;
    ohne Wahl (automatisch) verbindet Rapid weiter alle berührenden Flächen (Wand trägt mit).
 K1 Zwei Würfel 20 mm, unten fest, oben Druck 10 MPa, reibungsfrei: Exact max|u| ≤ 0,002 mm (vorher 238 mm),
    u_z oben wie vorher (−0,001877 mm ±0,5 %), Hinweis „seitlich nur durch Kontakt gehalten“, Rapid unverändert.
 K2 Reibung μ = 0,2, Querkraft 1 200 N > μ·N = 800 N: Exact bricht vor der Rechnung ab (< 30 s, vorher > 12 min ohne
    Ergebnis) mit „nicht ausreichend gehalten – … Reibkraft reicht nicht (Querkraft 1200 N > μ·N … 800 N)“;
    Querkraft 500 N (haftet) rechnet weiter (u_x Rapid ↔ Exact ±2 %); reibungsfrei + Querkraft: Abbruch „reibungsfrei“.
    Rapid mit 1 200 N: „nicht ausreichend gehalten“ (mit --ohne-lang übersprungen).
Dauer ≈ 4–5 min (GPU, CalculiX einkernig).  Aufruf: venv\\Scripts\\python.exe tests\\test_kt2.py [--ohne-lang]"""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from build123d import Box, Compound, Pos, Align, export_step
from src.geometry.importer import load_step_parts
import gui_like as GL
from src.fem_api import Projekt, praezise_rechnen

T0 = time.time()
OHNE_LANG = "--ohne-lang" in sys.argv
NUR = sys.argv[sys.argv.index("--nur") + 1].split(",") if "--nur" in sys.argv else ["K3", "K1", "K2"]
ok_n, fail = 0, []


def check(name, cond, info=""):
    global ok_n
    print(("PASS  " if cond else "FAIL  ") + name + (f" | {info}" if info else ""), flush=True)
    if cond:
        ok_n += 1
    else:
        fail.append(name)


WORK = tempfile.mkdtemp(prefix="kt2_")
E, NU = 210000.0, 0.3


def bc(typ, sub, val, h, i, **x):
    d = {"type": typ, "subtype": sub, "value": val, "hashes": [h], "key": f"bc_{i}", "display": sub}
    d.update(x)
    return d


def projekt(name, step, bcs, kontakte, aufl):
    d = {"cad_path": os.path.basename(step), "material": {"E": E, "nu": NU, "rho": 7.85}, "material_units": "MPa",
         "pitch": 1.0, "res_preset_index": 2, "resolution": aufl, "cut_cells": True,
         "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs, "contacts": kontakte}
    p = os.path.join(WORK, name + ".json")
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p


def rapid(p, punkt, aufl, mit_kontakt=False):
    pr = Projekt(p)
    t0 = time.time()
    try:
        try:
            e = pr.loese(aufloesung=aufl, streng=False)
        except RuntimeError as ex:
            return dict(fehler=" ".join(pr.meldungen) + " " + str(ex), t=time.time() - t0)
        u = np.asarray(e.werte_an([punkt], "Verschiebung")).reshape(-1)[:3]
        h = e.hinweise()
        out = dict(u=u, umax=float(np.nanmax(np.linalg.norm(np.asarray(e.feld("Verschiebung")), axis=1))),
                   konv=bool(e.daten.get("converged")), titel=" | ".join(str(x.get("title")) for x in h),
                   t=time.time() - t0)
        if mit_kontakt:
            c = e.daten.get("contact") or {}
            out["kontakt"] = {k: np.asarray(c.get(k)) for k in ("slave_points", "master_points", "normals", "area",
                                                                 "pressure", "shear") if c.get(k) is not None}
            out["R"] = getattr(e, "_R", None)
        return out
    finally:
        pr.schliessen()


def exact(p, punkt, h_max=4.0):
    t0 = time.time()
    try:
        x = praezise_rechnen(p, h_max=h_max)
    except Exception as ex:
        return dict(fehler=str(ex), t=time.time() - t0)
    u = np.asarray(x.werte_an([punkt], "displacements")).reshape(-1)[:3]
    f = x.lastfall()
    f = getattr(f, "felder", f)
    return dict(u=u, umax=float(np.nanmax(np.linalg.norm(np.asarray(f["displacements"]), axis=1))),
                hinweise=" ".join(str(h) for h in (getattr(x, "hinweise", None) or [])), t=time.time() - t0)


# ------------------------------------------------------------------------------------------------ K3 Winkel + Block
winkel = Box(40, 20, 10, align=(Align.MIN, Align.CENTER, Align.MIN)) + \
    Pos(30, 0, 10) * Box(10, 20, 20, align=(Align.MIN, Align.CENTER, Align.MIN))
block = Pos(10, 0, 10) * Box(20, 20, 10, align=(Align.MIN, Align.CENTER, Align.MIN))
sw = os.path.join(WORK, "winkel.stp")
export_step(Compound(children=[winkel, block]), sw)
tw = load_step_parts(sw)
iw = 0 if abs(tw[0]["shape"].bounding_box().min.X) < 1e-6 else 1      # Winkel beginnt bei x = 0
ib = 1 - iw
hw = lambda pi, f: [GL.face_hash(F) for F in tw[pi]["shape"].faces() if f(F)]
W_UNT = hw(iw, lambda F: abs(F.center().Z) < 1e-6)[0]
W_BODEN = hw(iw, lambda F: abs(F.center().Z - 10) < 1e-6 and abs(F.normal_at().Z) > 0.99)   # Plattenoberseite
B_BODEN = hw(ib, lambda F: abs(F.center().Z - 10) < 1e-6 and abs(F.normal_at().Z) > 0.99)
B_LINKS = hw(ib, lambda F: abs(F.center().X - 10) < 1e-6)[0]
check("K3 Aufbau: Bodenfläche Winkel und Block je eine Fläche", len(W_BODEN) == 1 and len(B_BODEN) == 1,
      f"{W_BODEN} {B_BODEN}")
LAST = 1000.0
P_B = [10.0, 0.0, 15.0]                                    # Mitte der gezogenen Blockfläche


def k3(name, mit_wahl):
    k = {"part_a": iw, "part_b": ib, "type": "bonded", "mu": 0.2, "search": 0.5, "close_gap": 0.02}
    if mit_wahl:
        k.update(faces_a=W_BODEN, faces_b=B_BODEN)
    return projekt(name, sw, [bc("support", "Fest (XYZ gesperrt)", "", W_UNT, 0),
                              bc("force", "Kraft Vektor X,Y,Z (N)", [-LAST, 0.0, 0.0], B_LINKS, 1)], [k], 80)


def wandkraft(r):
    """Kontaktpunkte und Betrag der Kontaktkraft an der Wand (x = 30, z > 10,5) im Modellsystem."""
    c = r.get("kontakt") or {}
    xs = c.get("slave_points")
    if xs is None or not len(xs):
        return 0, 0.0
    R = r.get("R")
    X = xs @ np.asarray(R) if R is not None else xs            # Rahmen → Modell (R orthogonal, Zeilenvektoren)
    xm = c["master_points"] @ np.asarray(R) if R is not None else c["master_points"]
    an_wand = ((np.abs(X[:, 0] - 30.0) < 1.0) | (np.abs(xm[:, 0] - 30.0) < 1.0)) & (X[:, 2] > 10.5)
    kraft = np.hypot(np.asarray(c.get("pressure", 0.0)), np.asarray(c.get("shear", 0.0))) * np.asarray(c.get("area", 0.0))
    return int(an_wand.sum()), float(np.asarray(kraft)[an_wand].sum()) if np.ndim(kraft) else 0.0


def teil_k3():
    r3 = rapid(k3("K3_verbund_boden", True), P_B, 80, mit_kontakt=True)
    print("K3 Rapid gewählt:", {k: v for k, v in r3.items() if k not in ("kontakt", "R")}, flush=True)
    n_w, f_w = wandkraft(r3)
    check("K3 Rapid: Verbund nur auf der gewählten Bodenfläche – keine Kontaktpunkte an der Wand", n_w == 0, f"{n_w} Punkte")
    check("K3 Rapid: Kraft an der ungewählten Wand 0 ± 1e-6 der Last", f_w <= 1e-6 * LAST, f"{f_w:.3g} N")
    r3a = rapid(k3("K3_verbund_auto", False), P_B, 80, mit_kontakt=True)
    n_wa, f_wa = wandkraft(r3a)
    print("K3 Rapid automatisch:", {k: v for k, v in r3a.items() if k not in ("kontakt", "R")}, n_wa, f_wa, flush=True)
    check("K3 Rapid ohne Wahl wie bisher: Verbund an allen berührenden Flächen (Wand trägt mit)",
          n_wa > 0 and f_wa > 0.05 * LAST, f"{n_wa} Punkte, {f_wa:.1f} N")
    x3 = exact(k3("K3_verbund_boden_exact", True), P_B, h_max=2.0)
    print("K3 Exact gewählt:", x3, flush=True)
    check("K3 Exact rechnet", "u" in x3, x3.get("fehler", "")[:200])
    if "u" in r3 and "u" in x3:
        check("K3 u_x Block Rapid ↔ Exact ±2 %", abs(r3["u"][0] / x3["u"][0] - 1) < 0.02,
              f"{r3['u'][0]:.6f} / {x3['u'][0]:.6f}")
    if "u" in r3 and "u" in r3a:
        check("K3 Verbund nur Boden ist weicher als Verbund an Boden + Wand (> 5 %)", abs(r3["u"][0]) > 1.05 * abs(r3a["u"][0]),
              f"{r3['u'][0]:.6f} / {r3a['u'][0]:.6f}")
    x3a = exact(k3("K3_verbund_auto_exact", False), P_B, h_max=2.0)
    print("K3 Exact automatisch:", x3a, flush=True)
    if "u" in r3a and "u" in x3a:
        check("K3 ohne Wahl: u_x Rapid ↔ Exact ±2 % (beide alle berührenden Flächen)", abs(r3a["u"][0] / x3a["u"][0] - 1) < 0.02,
              f"{r3a['u'][0]:.6f} / {x3a['u'][0]:.6f}")

# ------------------------------------------------------------------------------------------------ K1/K2 zwei Würfel
wa = Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
wb = Pos(0, 0, 20) * Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
sz = os.path.join(WORK, "zwei.stp")
export_step(Compound(children=[wa, wb]), sz)
tz = load_step_parts(sz)
hz = lambda pi, f: [GL.face_hash(F) for F in tz[pi]["shape"].faces() if f(F)][0]
UNT = hz(0, lambda F: abs(F.center().Z) < 1e-6)
OBN = hz(1, lambda F: abs(F.center().Z - 40) < 1e-6)
FA = hz(0, lambda F: abs(F.center().Z - 20) < 1e-6)
FB = hz(1, lambda F: abs(F.center().Z - 20) < 1e-6)
SEITE = hz(1, lambda F: abs(F.center().X - 10) < 1e-6)
P_TOP = [0.0, 0.0, 39.9]


def zwei(name, typ, quer=0.0):
    bcs = [bc("support", "Fest (XYZ gesperrt)", "", UNT, 0), bc("force", "Druck (MPa)", 10.0, OBN, 1)]
    if quer:
        bcs.append(bc("force", "Kraft Vektor X,Y,Z (N)", [quer, 0.0, 0.0], SEITE, 2))
    return projekt(name, sz, bcs, [{"part_a": 0, "part_b": 1, "type": typ, "mu": 0.2, "search": 0.5, "close_gap": 0.02,
                                    "faces_a": [FA], "faces_b": [FB]}], 120)


def teil_k1():
    p = zwei("K1_reibungsfrei", "frictionless")
    r1, x1 = rapid(p, P_TOP, 120), exact(p, P_TOP)
    print("K1 Rapid:", r1, "\nK1 Exact:", x1, flush=True)
    check("K1 Rapid reibungsfrei unverändert: u_z oben −0,001871 mm ±0,5 %",
          "u" in r1 and abs(r1["u"][2] / -0.001871 - 1) < 0.005, str(r1.get("u")))
    check("K1 Exact rechnet", "u" in x1, x1.get("fehler", "")[:200])
    if "u" in x1:
        check("K1 Exact: max|u| ≤ 0,002 mm (vorher 238 mm, Würfel driftete seitlich)", x1["umax"] <= 0.002, f"{x1['umax']:.4g} mm")
        check("K1 Exact: u_z oben wie vorher −0,001877 mm ±0,5 %", abs(x1["u"][2] / -0.001877 - 1) < 0.005, f"{x1['u'][2]:.6f}")
        check("K1 Exact: Hinweis „seitlich nur durch Kontakt gehalten“", "seitlich nur durch Kontakt gehalten" in x1["hinweise"],
              x1["hinweise"][:300])
        check("K1 Exact: kein Hinweis „Große Verformungen“ und kein „nicht ausreichend gehalten“",
              "Große Verformungen" not in x1["hinweise"] and "nicht ausreichend gehalten" not in x1["hinweise"], x1["hinweise"][:300])
        if "u" in r1:
            check("K1 u_z Rapid ↔ Exact ±1 %", abs(r1["u"][2] / x1["u"][2] - 1) < 0.01, f"{r1['u'][2]:.6f} / {x1['u'][2]:.6f}")

def teil_k2():
    p = zwei("K2_reibung_quer_gleitet", "frictional", 1200.0)
    x2 = exact(p, P_TOP)
    print("K2 Exact gleitet:", x2, flush=True)
    t2 = x2.get("fehler", "")
    check("K2 Exact gleitet: Meldung „nicht ausreichend gehalten – … Reibkraft reicht nicht“",
          "nicht ausreichend gehalten" in t2 and "Reibkraft reicht nicht" in t2, t2[:300])
    check("K2 Exact gleitet: Zahlen Querkraft 1200 N und μ·N = 800 N in der Meldung", "1200 N" in t2 and "= 800 N" in t2, t2[:300])
    check("K2 Exact gleitet: Abbruch vor der Rechnung < 30 s (vorher > 12 min)", x2["t"] < 30.0, f"{x2['t']:.1f} s")
    p = zwei("K2_reibung_quer_haftet", "frictional", 500.0)
    r2h, x2h = rapid(p, P_TOP, 120), exact(p, P_TOP)
    print("K2 haftet Rapid:", r2h, "\nK2 haftet Exact:", x2h, flush=True)
    check("K2 haftet (500 N < 800 N): Exact rechnet", "u" in x2h, x2h.get("fehler", "")[:200])
    if "u" in r2h and "u" in x2h:
        check("K2 haftet: u_x oben Rapid ↔ Exact ±2 %", abs(r2h["u"][0] / x2h["u"][0] - 1) < 0.02,
              f"{r2h['u'][0]:.6f} / {x2h['u'][0]:.6f}")
    p = zwei("K2_reibungsfrei_quer", "frictionless", 100.0)
    x2r = exact(p, P_TOP)
    t2r = x2r.get("fehler", "")
    print("K2 reibungsfrei quer Exact:", x2r, flush=True)
    check("K2 reibungsfrei + Querkraft: Exact Abbruch „nicht ausreichend gehalten – … reibungsfreier Kontakt hält keine Querkraft“",
          "nicht ausreichend gehalten" in t2r and "reibungsfrei" in t2r and x2r["t"] < 30.0, t2r[:300])
    if not OHNE_LANG:
        r2 = rapid(zwei("K2_reibung_quer_gleitet_rapid", "frictional", 1200.0), P_TOP, 120)
        print("K2 Rapid gleitet:", {k: v for k, v in r2.items()}, flush=True)
        check("K2 Rapid gleitet: „nicht ausreichend gehalten“ ()",
              "nicht ausreichend gehalten" in (r2.get("titel", "") + r2.get("fehler", "")), str(r2)[:300])

for teil_, fn_ in (("K3", teil_k3), ("K1", teil_k1), ("K2", teil_k2)):
    if teil_ in NUR:
        fn_()

print(f"\nERGEBNIS test_kt2: {ok_n}/{ok_n + len(fail)} PASS, {time.time() - T0:.0f} s", flush=True)
for f_ in fail:
    print("  FAIL:", f_)
print("ALLE PASS" if not fail else f"{len(fail)} FAIL", flush=True)
sys.exit(1 if fail else 0)
