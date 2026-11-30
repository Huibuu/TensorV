"""Validierungsfälle P10–P13 der Exact-Rechnung mit Gummi (hyperelastisch, PR5, Doku 51 § 8) erzeugen: Geometrie
(STEP), Projektdatei (.json) und Messgrößen mit Sollwerten (.probes.json) in validation/cases/. Ohne GPU, ohne ccx.

Aufruf: venv/Scripts/python.exe tests/erzeuge_faelle_pr5.py

Je Fall vier getrennte Körper, einer je Modell (eine Rechnung für alle vier):
  Neo-Hooke     NR der Bibliothek (Shore A 60): C10 = 0,601 MPa
  Mooney-Rivlin C10 = 0,4, C01 = 0,1 MPa
  Yeoh          C10 = 0,5, C20 = −0,02, C30 = 0,002 MPa
  Ogden N = 3   Treloar-Anpassung nach Ogden, R. W.: Large deformation isotropic elasticity – on the correlation of
                theory and experiment for incompressible rubberlike solids. Proc. R. Soc. Lond. A 326 (1972) 565–584:
                μ = 0,63 / 0,0012 / −0,01 MPa, α = 1,3 / 5,0 / −2,0
  alle mit D1 = 2/K, K = 2 000 MPa (Bibliothek, Doku 52 § 3), weitere D = 0.

Sollwerte (P10–P12 analytisch, homogener Zustand): Formänderungsenergie wie CalculiX (isochor/volumetrisch getrennt)
  W = W_iso(λ̄1, λ̄2, λ̄3) + Σ (J − 1)^(2i)/Di,  λ̄ = J^(−1/3)·λ
  W_iso: NH C10(Ī1 − 3); MR + C01(Ī2 − 3); Yeoh Σ Ci0(Ī1 − 3)^i; Ogden Σ 2μi/αi²(Σ λ̄^αi − 3)
  Cauchy-Hauptspannungen σi = λi/J · ∂W/∂λi (komplexer Differenzenschritt, exakt bis auf Rundung); unbekannte
  Querstreckungen aus σ = 0 auf den freien Seiten (kompressibel exakt; inkompressibel zum Vergleich ausgegeben).
  P10 einachsig: λ1 = 1,5/2 (Zug) und 0,85/0,7 (Druck), λ2 = λ3 aus σ2 = 0. Kraft F = σ1·A0·λ2·λ3.
  P11 einfache Scherung: F = [[1, γ, 0], [0, 1, 0], [0, 0, 1]], γ = 0,5/1; σ = Σ σi·ni·niᵀ in den Eigenrichtungen von
      B = F·Fᵀ; Messgröße τ = σxy (unabhängig vom Druck). Probe: lange Schicht 100 × 5 (Dicke) × 2, unten fest, oben um γ·5
      verschoben, Seiten z eben (ebene Dehnung), Enden nur in Dickenrichtung geführt (u_y = 0); die Enden stören nur auf
      etwa eine Schichtdicke (Normalspannung σxx dort 0 statt N1), gemessen wird in
      der Mitte (x = 50, 10 Schichtdicken vom Ende).
  P12 gleichmäßig zweiachsig: λ1 = λ2 = 1,5/2, λ3 aus σ3 = 0.
  P13 Gummipuffer verklebt (Zylinder D = 40, H = 20, Formfaktor S = D/(4H) = 0,5, Viertelmodell), NR der Bibliothek,
      Stauchung 5/10/15 % in 3 Schritten (bei ≈ 16,5 % faltet sich die freie Fläche am verklebten Rand ein – ohne Kontakt
      nicht weiter rechenbar, Doku 33 „PR5“): Kraft-Weg gegen die Konvergenz in sich (Richardson-Extrapolation einer
      Netzfolge, Doku 33 „PR5“, Werte in REFERENZ_P13 unten); zum Vergleich Gent/Lindley E_c = E0·(1 + 2·k·S²).
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass
import numpy as np
from scipy.optimize import brentq

from src.geometry.importer import load_step_parts
from src.praezise.geometrie import face_hash
from src.praezise.hyperelastik import hauptspannungen, spannung_homogen

OUT = os.path.join(ROOT, "validation", "cases")
FEST, GLEIT = "Fest (XYZ gesperrt)", "Gleitend/Symmetrie (nur Normal gesperrt)"
U_VEKTOR = "Verschiebung Vektor (mm)"
ART = {FEST: "fest", GLEIT: "gleitend", U_VEKTOR: "verschiebung_vektor"}
TYP = {FEST: "support", GLEIT: "support", U_VEKTOR: "displacement"}
D1 = 2.0 / 2000.0
MODELLE = [
    ("Neo-Hooke", "neo_hooke", {"C10": 0.601, "D1": D1}),
    ("Mooney-Rivlin", "mooney_rivlin", {"C10": 0.4, "C01": 0.1, "D1": D1}),
    ("Yeoh", "yeoh", {"C10": 0.5, "C20": -0.02, "C30": 0.002, "D1": D1, "D2": 0.0, "D3": 0.0}),
    ("Ogden N=3", "ogden", {"MU1": 0.63, "ALPHA1": 1.3, "MU2": 0.0012, "ALPHA2": 5.0, "MU3": -0.01, "ALPHA3": -2.0,
                            "D1": D1, "D2": 0.0, "D3": 0.0}),
]
QUELLE = {"neo_hooke": "NR der Bibliothek (Shore A 60, Gent 1958), Doku 52 § 3",
          "mooney_rivlin": "Prüfwerkstoff (keine Werkstoffangabe)", "yeoh": "Prüfwerkstoff (keine Werkstoffangabe)",
          "ogden": "Treloar-Anpassung, Ogden (1972), Proc. R. Soc. Lond. A 326, 565–584"}


# ----------------------------------------------------------------------------------------- Sollwerte
# Formänderungsenergie und Cauchy-Spannungen: src/praezise/hyperelastik.py (energie, hauptspannungen,
# spannung_homogen) – reine Formeln, unabhängig vom Rechenkern.
def einachsig(modell, p, l1):
    t = brentq(lambda t: hauptspannungen(modell, p, [l1, t, t])[1], 0.2, 3.0, xtol=1e-15)
    s = hauptspannungen(modell, p, [l1, t, t])
    return s[0], t


def zweiachsig(modell, p, l):
    t = brentq(lambda t: hauptspannungen(modell, p, [l, l, t])[2], 0.01, 3.0, xtol=1e-15)
    return hauptspannungen(modell, p, [l, l, t])[0], t


def scherung(modell, p, g):
    return spannung_homogen(modell, p, [[1, g, 0], [0, 1, 0], [0, 0, 1]])


def inkompressibel(modell, p):
    q = {k: v for k, v in p.items() if not k.startswith("D")}
    return q


def einachsig_inkompressibel(modell, p, l1):
    """Inkompressibel: σ1 = λ1·∂W/∂λ1 − λ2·∂W/∂λ2 mit λ2 = λ1^(−½) (Druck aus σ2 = 0)."""
    q = inkompressibel(modell, p)
    lam = [l1, l1 ** -0.5, l1 ** -0.5]
    s = hauptspannungen(modell, q, lam)
    return s[0] - s[1]


# ----------------------------------------------------------------------------------------- Helfer
def flaechen(teil, pred):
    out = []
    for f in teil["shape"].faces():
        c = f.center()
        if pred(c.X, c.Y, c.Z, str(f.geom_type).split(".")[-1]):
            out.append(face_hash(f))
    return out


def flaeche(teil, pred):
    t = flaechen(teil, pred)
    if len(t) != 1:
        raise RuntimeError(f"Flächenwahl nicht eindeutig: {t}")
    return t[0]


def rb(i, subtype, wert, h, anzeige, **extra):
    hs = h if isinstance(h, list) else [h]
    return {"type": TYP[subtype], "art": ART[subtype], "subtype": subtype, "value": wert, "hashes": hs,
            "key": f"bc_{i}_{hs[0]}", "display": anzeige, "torque_center": None, **extra}


def gummi(modell, p, name):
    mu0 = (2 * (p["C10"] + p.get("C01", 0.0)) if modell != "ogden"
           else sum(v for k, v in p.items() if k.startswith("MU")))
    return {"name": name, "E": 3 * mu0, "nu": 0.49, "rho": 1.1, "verhalten": "hyperelastisch", "hyper_modell": modell,
            "hyper_parameter": dict(p), "quelle": QUELLE[modell]}


def projekt(cad, materialien, bcs, extra=None):
    p = {"cad_path": cad, "material": materialien[0], "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
         "resolution": 200, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs,
         "part_materials": {str(i): m for i, m in enumerate(materialien)}}
    p.update(extra or {})
    return p


def schreiben(fall, titel, proj, probes, netz=None, parts=1):
    with open(os.path.join(OUT, f"{fall}.json"), "w", encoding="utf-8") as fh:
        json.dump(proj, fh, indent=4, ensure_ascii=False)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": parts, "modus": "praezise", "netz": netz or {}}
    with open(os.path.join(OUT, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=4, ensure_ascii=False)
    print(f"{fall}: {len(probes)} Messgrößen")
    for p in probes:
        print(f"   {p['name']}: {p['expected']:.6g} (±{100 * p['tol']:g} %)")


def teile_nach(parts, achse):
    """Teile nach der Lage ihres Schwerpunkts entlang `achse` sortiert (Reihenfolge der Modelle)."""
    return sorted(range(len(parts)), key=lambda i: getattr(parts[i]["shape"].center(), achse))


# ----------------------------------------------------------------------------------------- Geometrie
from build123d import Align, Box, Compound, Cylinder, Pos, export_step  # noqa: E402

os.makedirs(OUT, exist_ok=True)
A0 = 10.0
ABST = 20.0
wuerfel = Compound([Pos(0, ABST * i, 0) * Box(A0, A0, A0, align=(Align.MIN, Align.MIN, Align.MIN)) for i in range(4)])
stp_w = os.path.join(OUT, "P10_Gummi_Wuerfel.stp")
export_step(wuerfel, stp_w)
tw = load_step_parts(stp_w)
ord_w = teile_nach(tw, "Y")
if ord_w != list(range(4)):
    raise SystemExit(f"Reihenfolge der Würfel unerwartet: {ord_w}")
MATS = [gummi(m, p, n) for n, m, p in MODELLE]


def wuerfel_flaechen(i):
    t, y0 = tw[i], ABST * i
    e = 1e-6
    return {"x0": flaeche(t, lambda x, y, z, _: abs(x) < e), "x1": flaeche(t, lambda x, y, z, _: abs(x - A0) < e),
            "y0": flaeche(t, lambda x, y, z, _: abs(y - y0) < e), "y1": flaeche(t, lambda x, y, z, _: abs(y - y0 - A0) < e),
            "z0": flaeche(t, lambda x, y, z, _: abs(z) < e)}


WF = [wuerfel_flaechen(i) for i in range(4)]
MITTE = [[A0 / 2, ABST * i + A0 / 2, A0 / 2] for i in range(4)]

# ----------------------------------------------------------------------------------------- P10 einachsig
ZUG, DRUCK = 2.0, 0.7
fak10 = {"1": 0.5, "2": 1.0}
bcs = [rb(i, GLEIT, "", WF[i]["x0"], f"Symmetrie x {MODELLE[i][0]}") for i in range(4)]
bcs += [rb(4 + i, GLEIT, "", [WF[i]["y0"], WF[i]["z0"]], f"Symmetrie y, z {MODELLE[i][0]}") for i in range(4)]
u_z, u_d = (ZUG - 1) * A0, (DRUCK - 1) * A0
bcs += [rb(8 + i, U_VEKTOR, [u_z, None, None], WF[i]["x1"], f"Zug/Druck {MODELLE[i][0]}", schritte=fak10,
           load_cases={"1": [u_z, None, None], "2": [u_d, None, None]}) for i in range(4)]
p10 = projekt("P10_Gummi_Wuerfel.stp", MATS, bcs, {"load_case_names": {"1": "Zug λ = 2", "2": "Druck λ = 0,7"}})
probes = []
for i, (n, m, p) in enumerate(MODELLE):
    for lf, u_end in ((1, u_z), (2, u_d)):
        for k, f in fak10.items():
            l1 = 1 + u_end * f / A0
            s, t = einachsig(m, p, l1)
            s_ink = einachsig_inkompressibel(m, p, l1)
            probes.append({"name": f"{n}: σxx einachsig λ = {l1:g} (inkompressibel {s_ink:.5g})", "field": "sxx",
                           "point": MITTE[i], "lastfall": lf, "schritt": int(k), "expected": s, "tol": 0.02,
                           "formula": "σ1 = λ1/J·∂W/∂λ1, σ2 = σ3 = 0 (kompressibel, D1 = 0,001)"})
        F = s * A0 * A0 * t * t
        probes.append({"name": f"{n}: Kraft einachsig λ = {l1:g}", "field": "reaction_force", "support": i,
                       "dir": [-1, 0, 0], "lastfall": lf, "schritt": 2, "expected": F, "tol": 0.02,
                       "formula": "F = σ1·A0·λ2·λ3"})
schreiben("P10_Gummi_einachsig", "Exact-Modus Gummi: einachsiger Zug (λ = 2) und Druck (λ = 0,7), Neo-Hooke, "
          "Mooney-Rivlin, Yeoh, Ogden", p10, probes, netz={"h_max": 5.0}, parts=4)

# ----------------------------------------------------------------------------------------- P12 zweiachsig
BIAX = 2.0
fak12 = {"1": 0.5, "2": 1.0}
u_b = (BIAX - 1) * A0
bcs = [rb(i, GLEIT, "", WF[i]["x0"], f"Symmetrie x {MODELLE[i][0]}") for i in range(4)]
bcs += [rb(4 + i, GLEIT, "", [WF[i]["y0"], WF[i]["z0"]], f"Symmetrie y, z {MODELLE[i][0]}") for i in range(4)]
bcs += [rb(8 + i, U_VEKTOR, [u_b, None, None], WF[i]["x1"], f"Zug x {MODELLE[i][0]}", schritte=fak12) for i in range(4)]
bcs += [rb(12 + i, U_VEKTOR, [None, u_b, None], WF[i]["y1"], f"Zug y {MODELLE[i][0]}", schritte=fak12) for i in range(4)]
p12 = projekt("P10_Gummi_Wuerfel.stp", MATS, bcs)
probes = []
for i, (n, m, p) in enumerate(MODELLE):
    for k, f in fak12.items():
        l = 1 + u_b * f / A0
        s, t = zweiachsig(m, p, l)
        for fld in ("sxx", "syy"):
            probes.append({"name": f"{n}: σ{fld[1:]} zweiachsig λ = {l:g} (λ3 = {t:.4f})", "field": fld,
                           "point": MITTE[i], "schritt": int(k), "expected": s, "tol": 0.02,
                           "formula": "σ1 = σ2 = λ/J·∂W/∂λ1, σ3 = 0 (kompressibel, D1 = 0,001)"})
    probes.append({"name": f"{n}: Kraft x zweiachsig λ = {l:g}", "field": "reaction_force", "support": i,
                   "dir": [-1, 0, 0], "schritt": 2, "expected": s * A0 * A0 * l * t, "tol": 0.02,
                   "formula": "F = σ1·A0·λ2·λ3"})
schreiben("P12_Gummi_zweiachsig", "Exact-Modus Gummi: gleichmäßig zweiachsiger Zug (λ = 2), Neo-Hooke, "
          "Mooney-Rivlin, Yeoh, Ogden", p12, probes, netz={"h_max": 5.0}, parts=4)

# ----------------------------------------------------------------------------------------- P11 einfache Scherung
LS, HS, BS, ABS_Z = 100.0, 5.0, 2.0, 10.0
schichten = Compound([Pos(0, 0, ABS_Z * i) * Box(LS, HS, BS, align=(Align.MIN, Align.MIN, Align.MIN)) for i in range(4)])
stp_s = os.path.join(OUT, "P11_Gummi_Schicht.stp")
export_step(schichten, stp_s)
ts = load_step_parts(stp_s)
if teile_nach(ts, "Z") != list(range(4)):
    raise SystemExit("Reihenfolge der Schichten unerwartet")
GAMMA = 1.0
fak11 = {"1": 0.5, "2": 1.0}
e_ = 1e-6
bcs, probes = [], []
for i in range(4):
    z0 = ABS_Z * i
    bcs.append(rb(i, FEST, "", flaeche(ts[i], lambda x, y, z, _: abs(y) < e_), f"unten fest {MODELLE[i][0]}"))
for i in range(4):
    z0 = ABS_Z * i
    bcs.append(rb(4 + i, GLEIT, "", flaechen(ts[i], lambda x, y, z, _, z0=z0: abs(z - z0) < e_ or abs(z - z0 - BS) < e_),
                  f"eben z {MODELLE[i][0]}"))
for i in range(4):
    bcs.append(rb(8 + i, U_VEKTOR, [GAMMA * HS, 0.0, 0.0], flaeche(ts[i], lambda x, y, z, _: abs(y - HS) < e_),
                  f"oben verschoben {MODELLE[i][0]}", schritte=fak11))
# Enden in Dickenrichtung geführt (u_y = 0 wie im exakten Scherzustand, u_x frei): ganz freie Enden falten sich an der
# Ecke zur verklebten Fläche ein – keine Konvergenz bei γ 0,5 → 1 (Doku 33 „PR5“ Versuch 3)
for i in range(4):
    bcs.append(rb(12 + i, U_VEKTOR, [None, 0.0, None], flaechen(ts[i], lambda x, y, z, _: abs(x) < e_ or abs(x - LS) < e_),
                  f"Enden geführt {MODELLE[i][0]}", schritte={"1": 1.0, "2": 1.0}))
for i, (n, m, p) in enumerate(MODELLE):
    for k, f in fak11.items():
        g = GAMMA * f
        sig = scherung(m, p, g)
        probes.append({"name": f"{n}: Schubspannung τ = σxy, γ = {g:g} (σxx − σyy = {sig[0, 0] - sig[1, 1]:.4g})",
                       "field": "sxy", "point": [LS / 2, HS / 2, ABS_Z * i + BS / 2], "schritt": int(k),
                       "expected": float(sig[0, 1]), "tol": 0.02,
                       "formula": "σ = Σ σi·ni·niᵀ, B = F·Fᵀ, F = [[1, γ, 0], [0, 1, 0], [0, 0, 1]]"})
schreiben("P11_Gummi_einfache_Scherung", "Exact-Modus Gummi: einfache Scherung (γ = 1) einer langen Schicht, "
          "Neo-Hooke, Mooney-Rivlin, Yeoh, Ogden", projekt("P11_Gummi_Schicht.stp", MATS, bcs), probes,
          netz={"h_max": 1.25}, parts=4)

# ----------------------------------------------------------------------------------------- P13 Gummipuffer
RP, HP = 20.0, 20.0
STAUCH = 0.15
fak13 = {"1": 1 / 3, "2": 2 / 3, "3": 1.0}
puffer = Cylinder(RP, HP, align=(Align.CENTER, Align.CENTER, Align.MIN)) & Box(RP, RP, HP, align=(Align.MIN, Align.MIN, Align.MIN))
stp_p = os.path.join(OUT, "P13_Gummipuffer.stp")
export_step(puffer, stp_p)
tp = load_step_parts(stp_p)
nr = MATS[0]
bcs = [rb(0, GLEIT, "", flaeche(tp[0], lambda x, y, z, t: abs(x) < e_ and t == "PLANE"), "Symmetrie x"),
       rb(1, GLEIT, "", flaeche(tp[0], lambda x, y, z, t: abs(y) < e_ and t == "PLANE"), "Symmetrie y"),
       rb(2, FEST, "", flaeche(tp[0], lambda x, y, z, t: abs(z) < e_), "unten verklebt"),
       rb(3, U_VEKTOR, [0.0, 0.0, -STAUCH * HP], flaeche(tp[0], lambda x, y, z, t: abs(z - HP) < e_),
          "oben verklebt, Stauchung 15 %", schritte=fak13)]
# Referenz: Kraft des ganzen Puffers (4 × Viertel) je Schritt, Richardson-Extrapolation der Netzfolge (Doku 33 „PR5“
# Versuch 7); Spanne mit Ordnung 1 … 2: 15 % 1 230,4 … 1 242,8 N
REFERENZ_P13 = {"1": 370.58, "2": 783.69, "3": 1239.94}    # N, h = 2 / 1,4 / 1,0 mm, beobachtete Ordnung 1,62
E0 = 6 * nr["hyper_parameter"]["C10"]
S = 2 * RP / (4 * HP)
print(f"P13: E0 = {E0:.3f} MPa, S = {S:.2f}; Gent/Lindley (k = 0,73) kleine Stauchung ε: F ≈ "
      f"{E0 * (1 + 2 * 0.73 * S * S) * math.pi * RP ** 2:.1f}·ε N")
probes = []
if REFERENZ_P13:
    for k, f in fak13.items():
        probes.append({"name": f"Kraft Puffer bei {100 * STAUCH * f:g} % Stauchung (Viertelmodell; ganzer Puffer 4-fach)", "field": "reaction_force",
                       "support": 2, "dir": [0, 0, 1], "schritt": int(k), "expected": REFERENZ_P13[k] / 4.0, "tol": 0.03,
                       "formula": "Konvergenz in sich: Richardson-Extrapolation der Netzfolge (Doku 33 „PR5“)"})
schreiben("P13_Gummipuffer_Kraft_Weg", "Exact-Modus Gummi: verklebter Gummipuffer D 40 × H 20 (NR, Neo-Hooke), "
          "Stauchung bis 15 %, Kraft-Weg", projekt("P13_Gummipuffer.stp", [nr], bcs), probes)
