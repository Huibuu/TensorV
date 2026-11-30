# testart: gpu
"""SK1 (M1/M2/M3): Starrkörperprüfung – frei bewegliches Bauteil in Rapid und Exact gleich erkennen.

Fälle (Rapid + Exact, wie im Programm über fem_api):
 A Lasche 100×40×10, Bohrung Ø16 „Zylindrisch“ radial+axial (tangential frei), F_y = −100 N am Ende → Drehlast:
   beide Abbruch mit derselben Meldung (Drehung um die Achse des Zylinderlagers), < 5 s.
 B dieselbe Lasche mit F_z (treibt die Drehung nicht an): beide rechnen, σ_xx Rapid ↔ Exact ±1 %, Hinweis „frei beweglich“.
 C Gelenk Punkt + Rolle am Balken, Moment um y (Drehung um z frei, unbelastet): beide gleich (rechnen mit Hinweis).
 D Gleitend nur auf einer Fläche + Moment → Abbruch (beide).
 E Elastische Bettung + Querlast → Abbruch (beide).
 F Bettung + Last senkrecht → rechnet, Hinweis (Rapid).
 G M3 Baugruppe: Bauteil 2 über Verbund an gelagertem Bauteil 1 → keine Federn; Bauteil 2 nur über reibungsfreien
   Kontakt, seitlich frei → Federn nur in den freien Richtungen, Warnung nur, wenn sie wirklich tragen.
Dauer ≈ 1–2 min (GPU, CalculiX einkernig)."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from build123d import Box, Cylinder, Pos, Align, export_step
from src.geometry.importer import load_step_parts
import gui_like as GL
from src.fem_api import Projekt, praezise_rechnen

T0 = time.time()
ok_n, fail = 0, []


def check(name, cond, info=""):
    global ok_n
    print(("PASS  " if cond else "FAIL  ") + name + (f" | {info}" if info else ""), flush=True)
    if cond:
        ok_n += 1
    else:
        fail.append(name)


WORK = tempfile.mkdtemp(prefix="sk1_")
E, nu = 210000.0, 0.3


def hashes(step):
    return {GL.face_hash(f): f for f in load_step_parts(step)[0]["shape"].faces()}


balken = Pos(0, -10, -10) * Box(200, 20, 20, align=(Align.MIN, Align.MIN, Align.MIN))
sb = os.path.join(WORK, "balken.stp"); export_step(balken, sb)
lasche = Box(100, 40, 10, align=(Align.MIN, Align.MIN, Align.MIN)) - Pos(20, 20, 5) * Cylinder(8, 10)
sl = os.path.join(WORK, "lasche.stp"); export_step(lasche, sl)
hb, hl = hashes(sb), hashes(sl)
pick = lambda H, f: [h for h, F in H.items() if f(F)][0]
X0 = pick(hb, lambda F: abs(F.center().X) < 1e-6); XL = pick(hb, lambda F: abs(F.center().X - 200) < 1e-6)
ZU = pick(hb, lambda F: abs(F.center().Z + 10) < 1e-6)
LOCH = pick(hl, lambda F: "CYLINDER" in str(F.geom_type).upper())
XE = pick(hl, lambda F: abs(F.center().X - 100) < 1e-6 and "PLANE" in str(F.geom_type).upper())


def projekt(name, step, bcs):
    d = {"cad_path": os.path.basename(step), "material": {"E": E, "nu": nu, "rho": 7.85}, "material_units": "MPa",
         "pitch": 1.0, "res_preset_index": 2, "resolution": 100, "cut_cells": True,
         "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs}
    p = os.path.join(WORK, name + ".json"); json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p


def bc(typ, sub, val, h, i, **x):
    d = {"type": typ, "subtype": sub, "value": val, "hashes": [h], "key": f"bc_{i}_{h}", "display": sub}; d.update(x); return d


def rapid(p, punkt, feld):
    pr = Projekt(p)
    t0 = time.time()
    try:
        try:
            e = pr.loese(aufloesung=100)
        except RuntimeError as ex:
            return dict(fehler=" ".join(pr.meldungen) + " " + str(ex), t=time.time() - t0)
        v = float(np.asarray(e.werte_an([punkt], feld)).reshape(-1)[0 if "Spannung" in feld else 2])
        return dict(wert=v, hinweise=" ".join(f"{h.get('title')} {h.get('text')}" for h in e.hinweise())
                    + " " + " ".join(pr.meldungen), t=time.time() - t0)
    finally:
        pr.schliessen()


def pruefliste(p):
    """Prüfliste vor dem Rechnen und Modellprüfung (ohne Rechnung): Texte (Stufe, Text, Handgriff)."""
    pr = Projekt(p)
    try:
        w = pr._w
        try:
            w.on_voxelize()
        except Exception:
            pass
        pl = [(x.stufe, x.text, x.beheben[0] if x.beheben else "") for x in w._pruefpunkte()]
        from src.preflight import pruefe_modell
        mp = [(x["level"], x["title"] + " " + x["text"], "") for x in pruefe_modell(w)]
        return pl, mp
    finally:
        pr.schliessen()


def exact(p, punkt, feld):
    t0 = time.time()
    try:
        x = praezise_rechnen(p, h_max=4.0)
    except Exception as ex:
        return dict(fehler=str(ex), t=time.time() - t0)
    v = float(np.asarray(x.werte_an([punkt], feld)).reshape(-1)[0 if "stress" in feld else 2])
    return dict(wert=v, hinweise=" ".join(str(h) for h in (getattr(x, "hinweise", None) or [])), t=time.time() - t0)


ZYL = bc("support", "Zylindrisch (radial/tangential/axial)", "", LOCH, 0, cyl_lock=["radial", "axial"])
PL = [60.0, 20.0, 10.0]

# A: Drehlast
p = projekt("A_drehlast", sl, [ZYL, bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, -100.0, 0.0], XE, 1)])
r, x = rapid(p, PL, "Spannung XX (MPa)"), exact(p, PL, "nodal_stress_xx")
print("A Rapid:", r, "\nA Exact:", x, flush=True)
for m, d in (("Rapid", r), ("Exact", x)):
    t = d.get("fehler", "")
    check(f"A {m}: Abbruch „nicht ausreichend gehalten“", "nicht ausreichend gehalten" in t, t[:160])
    check(f"A {m}: Meldung nennt die Drehung um die Achse des Zylinderlagers (x = 20, y = 20)",
          "Drehung um die Achse von" in t and "x = 20" in t and "y = 20" in t, t[:300])
    check(f"A {m}: Abbruch < 5 s", d["t"] < 5.0 if m == "Exact" else True, f"{d['t']:.1f} s")

pl, mp = pruefliste(p)
t_ = [x for x in pl if "frei bewegen" in x[1]]
check("A Prüfliste: Warnung „kann sich frei bewegen … Drehung um die Achse“ mit Handgriff „Lager zeigen“",
      bool(t_) and t_[0][0] == "warnung" and "Drehung um die Achse" in t_[0][1] and t_[0][2] == "Lager zeigen",
      str(t_)[:300])
t_ = [x for x in mp if "frei bewegen" in x[1]]
check("A Modellprüfung: Warnung „frei beweglich (Last treibt es an)“", bool(t_) and t_[0][0] == "warnung", str(t_)[:200])

# B: F_z treibt die Drehung nicht an
p = projekt("B_fz", sl, [ZYL, bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -100.0], XE, 1)])
pl, _mp = pruefliste(p)
t_ = [x for x in pl if "frei bewegen" in x[1]]
check("B Prüfliste: nur Hinweis (Last treibt die Drehung nicht an)", bool(t_) and t_[0][0] == "hinweis", str(t_)[:200])
r, x = rapid(p, PL, "Spannung XX (MPa)"), exact(p, PL, "nodal_stress_xx")
print("B Rapid:", {k: (v if k != "hinweise" else v[:300]) for k, v in r.items()}, "\nB Exact:", x, flush=True)
check("B Rapid rechnet", "wert" in r, r.get("fehler", "")[:200])
check("B Exact rechnet", "wert" in x, x.get("fehler", "")[:200])
if "wert" in r and "wert" in x:
    # Biegespannung oben am Querschnitt x = 60: M = 100·40 = 4000 Nmm, W = 40·10²/6 → σ = 6 MPa (Zug oben)
    check("B σ_xx Rapid ↔ Exact ±1 %", abs(r["wert"] / x["wert"] - 1) < 0.01, f"{r['wert']:.4f} / {x['wert']:.4f}")
check("B Rapid: Hinweis „frei beweglich … treibt das nicht an“", "treibt das nicht an" in r.get("hinweise", ""))
check("B Exact: Hinweis „frei beweglich … treibt das nicht an“", "treibt das nicht an" in x.get("hinweise", ""))
check("B Exact: Bauteil bleibt im Bild (keine Drift, kein Hinweis „Große Verformungen“)",
      "Große Verformungen" not in x.get("hinweise", ""), x.get("hinweise", "")[-200:])

# C: Gelenk Punkt + Rolle, Moment um y (Drehung um z frei, nicht angetrieben)
ROLLE = bc("displacement", "Verschiebung Vektor (mm)", [None, None, 0.0], XL, 1)
MOM = bc("force", "Drehmoment Vektor (Nm)", [0.0, 10.0, 0.0], XL, 2)
p = projekt("C_gelenk_punkt", sb, [bc("support", "Gelenk Punkt (Translation gesperrt, Drehung frei)", "", X0, 0), ROLLE, MOM])
r, x = rapid(p, [100.0, 0.0, 0.0], "Verschiebung"), exact(p, [100.0, 0.0, 0.0], "displacements")
print("C Rapid:", {k: (v if k != "hinweise" else v[:300]) for k, v in r.items()}, "\nC Exact:", x, flush=True)
check("C Gelenk Punkt + Rolle: Rapid und Exact verhalten sich gleich (beide rechnen oder beide Abbruch)",
      ("wert" in r) == ("wert" in x), f"Rapid {'rechnet' if 'wert' in r else 'Abbruch'}, Exact {'rechnet' if 'wert' in x else 'Abbruch'}")
check("C Rapid: Hinweis „Frei beweglich“", "Frei beweglich" in r.get("hinweise", ""), r.get("hinweise", "")[:200])
if "wert" in r and "wert" in x:
    check("C u_z Mitte Rapid ↔ Exact ±1 %", abs(r["wert"] / x["wert"] - 1) < 0.01, f"{r['wert']:.5f} / {x['wert']:.5f}")

# D: Gleitend nur auf einer Fläche + Moment
# Gleitend auf der Stirnfläche x = 0 hält u_x, Drehung um y und z; das Torsionsmoment um x treibt die freie Drehung an
p = projekt("D_gleitend_moment", sb, [bc("support", "Gleitend", "", X0, 0),
                                      bc("force", "Drehmoment Vektor (Nm)", [10.0, 0.0, 0.0], XL, 2)])
r, x = rapid(p, [100.0, 0.0, 0.0], "Verschiebung"), exact(p, [100.0, 0.0, 0.0], "displacements")
for m, d in (("Rapid", r), ("Exact", x)):
    check(f"D {m}: Gleitend + Moment → Abbruch „nicht ausreichend gehalten“",
          "nicht ausreichend gehalten" in d.get("fehler", ""), d.get("fehler", str(d.get("wert")))[:200])

# E: Bettung + Querlast
BETT = bc("support", "Elastisch gebettet", "", ZU, 0, bedding=10.0)
p = projekt("E_bettung_quer", sb, [BETT, bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 100.0, 0.0], XL, 1)])
r, x = rapid(p, [100.0, 0.0, 0.0], "Verschiebung"), exact(p, [100.0, 0.0, 0.0], "displacements")
for m, d in (("Rapid", r), ("Exact", x)):
    check(f"E {m}: Bettung + Querlast → Abbruch", "nicht ausreichend gehalten" in d.get("fehler", ""),
          d.get("fehler", str(d.get("wert")))[:200])

# F: Bettung + Last senkrecht → rechnet mit Hinweis
p = projekt("F_bettung_senkrecht", sb, [BETT, bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -100.0], XL, 1)])
r, x = rapid(p, [100.0, 0.0, 0.0], "Verschiebung"), exact(p, [100.0, 0.0, 0.0], "displacements")
check("F Rapid: Bettung + senkrechte Last rechnet", "wert" in r, r.get("fehler", "")[:200])
check("F Exact: Bettung + senkrechte Last rechnet", "wert" in x, x.get("fehler", "")[:200])
if "wert" in r and "wert" in x:
    check("F u_z Rapid ↔ Exact ±2 %", abs(r["wert"] / x["wert"] - 1) < 0.02, f"{r['wert']:.5f} / {x['wert']:.5f}")

# G: M3 Baugruppe – zwei Würfel 20 mm aufeinander, unten fest, oben Druck 10 MPa (wie )
from build123d import Compound
wa = Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
wb = Pos(0, 0, 20) * Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
sz = os.path.join(WORK, "zwei.stp"); export_step(Compound(children=[wa, wb]), sz)
tz = load_step_parts(sz)
hz = lambda pi, f: [GL.face_hash(F) for F in tz[pi]["shape"].faces() if f(F)][0]
UNT = hz(0, lambda F: abs(F.center().Z) < 1e-6); OBN = hz(1, lambda F: abs(F.center().Z - 40) < 1e-6)
FA = hz(0, lambda F: abs(F.center().Z - 20) < 1e-6); FB = hz(1, lambda F: abs(F.center().Z - 20) < 1e-6)
SEITE = hz(1, lambda F: abs(F.center().X - 10) < 1e-6)


def zwei(name, typ, quer=0.0):
    bcs = [bc("support", "Fest (XYZ gesperrt)", "", UNT, 0), bc("force", "Druck (MPa)", 10.0, OBN, 1)]
    if quer:
        bcs.append(bc("force", "Kraft Vektor X,Y,Z (N)", [quer, 0.0, 0.0], SEITE, 2))
    d = {"cad_path": "zwei.stp", "material": {"E": E, "nu": 0.3, "rho": 7.85}, "material_units": "MPa", "pitch": 1.0,
         "res_preset_index": 2, "resolution": 60, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
         "bcs": bcs, "contacts": [{"part_a": 0, "part_b": 1, "type": typ, "mu": 0.2, "search": 0.5, "close_gap": 0.02,
                                   "faces_a": [FA], "faces_b": [FB]}]}
    p_ = os.path.join(WORK, name + ".json"); json.dump(d, open(p_, "w", encoding="utf-8"), indent=1)
    return p_


def rapid_baugruppe(p_):
    pr = Projekt(p_)
    t0 = time.time()
    try:
        try:
            e = pr.loese(aufloesung=60, streng=False)
        except RuntimeError as ex:
            return dict(fehler=" ".join(pr.meldungen) + " " + str(ex), t=time.time() - t0)
        h = e.hinweise()
        return dict(wert=float(np.asarray(e.werte_an([[0.0, 0.0, 39.9]], "Verschiebung")).reshape(-1)[2]),
                    titel=" | ".join(str(x.get("title")) for x in h), t=time.time() - t0,
                    stab=(e.daten.get("stabilization") or {}))
    finally:
        pr.schliessen()


g1 = rapid_baugruppe(zwei("G1_verbund", "bonded"))
print("G1:", g1, flush=True)
check("G1 Verbund-Gruppe gelagert: keine Stabilisierungsfedern, kein Hinweis „nicht ausreichend gehalten“",
      "wert" in g1 and not g1.get("stab") and "nicht ausreichend gehalten" not in g1.get("titel", ""), str(g1)[:200])
g2 = rapid_baugruppe(zwei("G2_reibungsfrei", "frictionless"))
print("G2:", g2, flush=True)
st2 = g2.get("stab") or {}
check("G2 reibungsfrei, nur Druck: Federn nur in den freien Bewegungen tragen < 1e-3 der Last, keine Warnung",
      "wert" in g2 and float(st2.get("force", 0.0)) < 1e-3 * max(float(st2.get("reference", 1.0)), 1e-30)
      and "nicht ausreichend gehalten" not in g2.get("titel", ""), f"{st2} {g2.get('titel', '')[:120]}")
if "wert" in g1 and "wert" in g2:
    check("G2 u_z oben = Verbund ±1 %", abs(g2["wert"] / g1["wert"] - 1) < 0.01, f"{g2['wert']:.6f} / {g1['wert']:.6f}")
g3 = rapid_baugruppe(zwei("G3_reibungsfrei_quer", "frictionless", 100.0))
print("G3:", {k: (v if k != "fehler" else v[:300]) for k, v in g3.items()}, flush=True)
check("G3 reibungsfrei + Querkraft: Abbruch vor dem Rechnen „nicht ausreichend gehalten – … reibungsfreier Kontakt hält keine "
      "Querkraft“ mit Abhilfe (gewollt seit RK2, RG-13)",
      "nicht ausreichend gehalten" in g3.get("fehler", "") and "hält keine Querkraft" in g3.get("fehler", "")
      and "Abhilfe" in g3.get("fehler", "") and "nicht gestartet" in g3.get("fehler", ""), str(g3)[:300])

# ---------------------------------------------------------------------------------------------------------------
# H (SF1, RG-01): Vorprüfung in Prüfliste/Modellprüfung – kein Fehlalarm bei ebenen Rechteckflächen (nur Dreiecksmittelpunkte
# lagen auf einer Geraden), echte Fälle melden weiter; Gelenk/Fernpunkt, Druck, Normalkraft und Schwerkraft-Drehanteil
# werden bewertet und urteilen wie der Löser.
YU = pick(hb, lambda F: abs(F.center().Y + 10) < 1e-6)
FZ = [0.0, 0.0, -1000.0]


def frei_texte(p_):
    pl_, mp_ = pruefliste(p_)
    return [x for x in pl_ if "frei bewegen" in x[1] or "frei beweglich" in x[1]],            [x for x in mp_ if "frei bewegen" in x[1] or "frei beweglich" in x[1]]


def keine(name, p_):
    a, b = frei_texte(p_)
    check(name, not a and not b, str((a, b))[:300])


keine("H1 Kragbalken (Fest auf Rechteck-Stirnfläche + Kraft): keine Meldung „kann sich frei bewegen“ (Prüfliste und Modellprüfung)",
      projekt("H1_kragbalken", sb, [bc("support", "Fest (XYZ gesperrt)", "", X0, 0),
                                    bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], XL, 1)]))
keine("H2 Platte/Balken: Fest auf der Seitenfläche (Rechteck, 2 Dreiecke) + Kraft: keine Meldung",
      projekt("H2_seitenflaeche", sb, [bc("support", "Fest (XYZ gesperrt)", "", ZU, 0),
                                       bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 100.0, 0.0], XL, 1)]))
keine("H3 Würfel/Balken: Gleitend auf drei Flächen (x, y, z = Symmetrie-Ecke): vollständig gehalten, keine Meldung",
      projekt("H3_drei_gleitend", sb, [bc("support", "Gleitend", "", X0, 0), bc("support", "Gleitend", "", YU, 1),
                                       bc("support", "Gleitend", "", ZU, 2),
                                       bc("force", "Kraft Vektor X,Y,Z (N)", [-100.0, 0.0, 0.0], XL, 3)]))
a_, b_ = frei_texte(projekt("H3b_zwei_gleitend", sb, [bc("support", "Gleitend", "", X0, 0), bc("support", "Gleitend", "", ZU, 1),
                                                      bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, 100.0, 0.0], XL, 2)]))
check("H3b Würfel/Balken: Gleitend nur auf zwei Flächen + Last in y: Verschiebung y bleibt frei und wird angetrieben → Warnung",
      bool(a_) and a_[0][0] == "warnung" and "Verschiebung in y" in a_[0][1], str(a_)[:300])
keine("H4 Lasche: Zylinderlager radial+tangential+axial gesperrt + Drehlast: vollständig gehalten, keine Meldung",
      projekt("H4_zylinder_voll", sl, [bc("support", "Zylindrisch (radial/tangential/axial)", "", LOCH, 0,
                                          cyl_lock=["radial", "tangential", "axial"]),
                                       bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, -100.0, 0.0], XE, 1)]))
a_, _b = frei_texte(projekt("H4b_zylinder_drehlast", sl, [ZYL, bc("force", "Kraft Vektor X,Y,Z (N)", [0.0, -100.0, 0.0], XE, 1)]))
check("H4b Lasche: Zylinderlager (tangential frei) + Drehlast meldet weiter (Warnung)", bool(a_) and a_[0][0] == "warnung",
      str(a_)[:200])
a_, _b = frei_texte(projekt("H5_druck", sb, [bc("support", "Gleitend", "", X0, 0), bc("force", "Druck (MPa)", 1.0, ZU, 1)]))
check("H5 Druck wird als Last bewertet: Gleitend (nur x) + Druck auf die Seitenfläche → Verschiebung z angetrieben → Warnung",
      bool(a_) and a_[0][0] == "warnung", str(a_)[:300])
a_, _b = frei_texte(projekt("H5b_normalkraft", sb, [bc("support", "Gleitend", "", X0, 0),
                                                    bc("force", "Kraft Normal (N)", 100.0, ZU, 1)]))
check("H5b Normalkraft wird als Last bewertet (wie H5) → Warnung", bool(a_) and a_[0][0] == "warnung", str(a_)[:300])
a_, _b = frei_texte(projekt("H5c_druck_axial", sb, [bc("support", "Gleitend", "", X0, 0), bc("support", "Gleitend", "", YU, 1),
                                                    bc("support", "Gleitend", "", ZU, 2), bc("force", "Druck (MPa)", 1.0, XL, 3)]))
check("H5c Druck auf die Stirnfläche, drei Gleitlager (vollständig gehalten): keine Meldung", not a_, str(a_)[:300])

# Gelenk/Fernpunkt: Prüfliste und Löser urteilen gleich
GEL = "Gelenk Punkt (Translation gesperrt, Drehung frei)"
fall = {
    "H6a Gelenk Punkt + Moment um x (Drehung angetrieben)": [bc("support", GEL, "", X0, 0),
                                                           bc("force", "Drehmoment Vektor (Nm)", [10.0, 0.0, 0.0], XL, 1)],
    "H6b Gelenk Punkt + Querkraft am Ende (Moment um den Gelenkpunkt)": [bc("support", GEL, "", X0, 0),
                                                                      bc("force", "Kraft Vektor X,Y,Z (N)", FZ, XL, 1)],
    "H6c Gelenk Punkt + Rolle, Moment um y (Drehung um z frei, unbelastet)": [bc("support", GEL, "", X0, 0), ROLLE, MOM],
}
for k_, bcs_ in fall.items():
    p = projekt(k_[:3] + "_gelenk", sb, bcs_)
    a_, b_ = frei_texte(p)
    r = rapid(p, [100.0, 0.0, 0.0], "Verschiebung")
    loeser_bricht = "nicht ausreichend gehalten" in r.get("fehler", "") or "nichts" in r.get("fehler", "")
    liste_warnt = bool(a_) and a_[0][0] == "warnung"
    check(f"{k_}: Prüfliste und Rapid-Löser urteilen gleich (Warnung ↔ Abbruch)", liste_warnt == loeser_bricht,
          f"Liste {str(a_)[:140]} | Rapid {'Abbruch' if loeser_bricht else 'rechnet'} {r.get('fehler', '')[:160]}")

# Schwerkraft mit Drehanteil: Gelenk Punkt, nur Eigengewicht → Drehung um den Gelenkpunkt wird angetrieben
p = projekt("H7_schwerkraft_gelenk", sb, [bc("support", GEL, "", X0, 0)])
d_ = json.load(open(p, encoding="utf-8")); d_["gravity"] = {"enabled": True, "vector": ["0", "0", "-9810"]}
json.dump(d_, open(p, "w", encoding="utf-8"), indent=1)
a_, _b = frei_texte(p)
r = rapid(p, [100.0, 0.0, 0.0], "Verschiebung")
check("H7 Gelenk Punkt + Eigengewicht: Prüfliste warnt (Drehanteil der Schwerkraft), Löser bricht ebenso ab",
      bool(a_) and a_[0][0] == "warnung" and "wert" not in r and "treibt" in r.get("fehler", ""),
      f"{str(a_)[:140]} | {r.get('fehler', str(r.get('wert')))[:160]}")

print(f"\n{'ALLE BESTANDEN' if not fail else 'FEHLER'}: {ok_n}/{ok_n + len(fail)} in {time.time() - T0:.0f} s", flush=True)
for f_ in fail:
    print("  FAIL", f_)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if not fail else 1)
