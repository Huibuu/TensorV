"""Validierungsfälle P5–P9 der nichtlinearen Exact-Rechnung (PR4, Doku 51 § 7) erzeugen: Geometrie (STEP, wo neu),
Projektdatei (.json) und Messgrößen mit Sollwerten (.probes.json) in validation/cases/. Ohne GPU, ohne ccx.

Aufruf: venv/Scripts/python.exe tests/erzeuge_faelle_pr4.py

Sollwerte (alle analytisch bzw. aus der Literatur, hier nachgerechnet):
  P5  Zugstab elastisch-plastisch, Prüfkennlinie, große Verformungen, 3 Lastschritte: einachsig ε = ln(1 + u/L) =
      σ/E + ε_pl(σ); Kraft F = σ·A₀·λ_q² mit ln λ_q = −ν·σ/E − ε_pl/2 (plastisch volumentreu).
  P6  Dickwandiges Rohr r_i = 20, r_a = 40, ideal-plastisch σ_F, ebene Dehnung, Teilplastizierung bis c = 30 mm:
      Hill (1950), The Mathematical Theory of Plasticity, Kap. V: p = 2k·[ln(c/a) + (1 − c²/b²)/2], k = σ_F/√3 (von Mises,
      volumentreu); Spannungen im plastischen Bereich σ_r = −p + 2k·ln(r/a), σθ = σ_r + 2k; elastischer Bereich Lamé mit
      q = k·(1 − c²/b²). Gegenprobe kompressibel (ν = 0,3, ebene Dehnung): eigene 1D-Lösung der rotationssymmetrischen
      Gleichungen (inkrementell, Rückprojektion) – Abweichung von Hill wird ausgegeben (Doku 33 „PR4“).
  P7  Vier-Punkt-Biegung, Rechteck 10 × 20, ideal-plastisch (Viertelmodell): reines Biegemoment in der Mitte
      M(κ) = M_F·(3/2)·(1 − (κ_F/κ)²/3) für κ ≥ κ_F, M_pl = σ_F·b·h²/4 (plastisches Gelenk); Wegvorgabe am Lastpunkt aus der
      Balkentheorie (Krümmungsverlauf integriert, elastischer Schubanteil) für κ = 0,8 / 3 / 10·κ_F.
  P8  Kragbalken große Durchbiegung, Einzellast fester Richtung, P·L²/(EI) = 1, 2, 3: Mattiasson, K.: Numerical results
      from large deflection beam and frame problems analysed by means of elliptic integrals. Int. J. Numer. Meth. Engng.
      17 (1981) 145–153 – hier mit eigener Lösung der Elastica (Schießverfahren) nachgerechnet.
  P9  Kunststoff-Zugstab PA6 trocken mit Kennlinie: 23 °C Bibliothek (Doku 52 § 3), 80 °C Prüfdatensatz (Annahme, keine
      Werkstoffangabe – belegte Werte fehlen, Doku 52 § 3), Lastfälle 23 / 80 / 51,5 °C (ΔT 0 / 57 / 28,5 K, α = 8·10⁻⁵):
      ε_mech = ln(1 + u/L) − α·ΔT = σ/E(T) + ε_pl(σ, T), Datensatz bei T wie materials.datensatz (linear zwischen 23/80 °C).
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

from src import materials as MAT
from src.bc_arten import temperatur_bc, temperatur_speichern
from src.geometry.importer import load_step_parts
from src.praezise.geometrie import face_hash

OUT = os.path.join(ROOT, "validation", "cases")
FEST, GLEIT = "Fest (XYZ gesperrt)", "Gleitend/Symmetrie (nur Normal gesperrt)"
U_VEKTOR, K_VEKTOR, DRUCK = "Verschiebung Vektor (mm)", "Kraft Vektor X,Y,Z (N)", "Druck (MPa)"
ART = {FEST: "fest", GLEIT: "gleitend", U_VEKTOR: "verschiebung_vektor", K_VEKTOR: "kraft_vektor", DRUCK: "druck"}
TYP = {FEST: "support", GLEIT: "support", U_VEKTOR: "displacement", K_VEKTOR: "force", DRUCK: "force"}


# ----------------------------------------------------------------------------------------- Helfer
def flaeche(parts, pred):
    """Hash der einzigen Fläche, deren Schwerpunkt (x, y, z) und Typ das Prädikat erfüllen."""
    treffer = []
    for f in parts[0]["shape"].faces():
        c = f.center()
        if pred(c.X, c.Y, c.Z, str(f.geom_type).split(".")[-1]):
            treffer.append(face_hash(f))
    if len(treffer) != 1:
        raise RuntimeError(f"Flächenwahl nicht eindeutig: {treffer}")
    return treffer[0]


def rb(i, subtype, wert, h, anzeige, **extra):
    return {"type": TYP[subtype], "art": ART[subtype], "subtype": subtype, "value": wert, "hashes": [h],
            "key": f"bc_{i}_{h}", "display": anzeige, "torque_center": None, **extra}


def projekt(cad, material, bcs, praezise=None):
    p = {"cad_path": cad, "material": material, "material_units": "MPa", "pitch": 1.0, "res_preset_index": 2,
         "resolution": 200, "cut_cells": True, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs}
    if praezise:
        p["praezise"] = praezise
    return p


def schreiben(fall, titel, proj, probes, netz=None, optionen=None):
    with open(os.path.join(OUT, f"{fall}.json"), "w", encoding="utf-8") as fh:
        json.dump(proj, fh, indent=4, ensure_ascii=False)
    meta = {"id": fall, "title": titel, "probes": probes, "parts": 1, "modus": "praezise", "netz": netz or {}}
    if optionen:
        meta["optionen"] = optionen
    with open(os.path.join(OUT, f"{fall}.probes.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=4, ensure_ascii=False)
    print(f"{fall}: {len(probes)} Messgrößen")
    for p in probes:
        print(f"   {p['name']}: {p['expected']:.6g} (±{100 * p['tol']:g} %)")


def sigma_einachsig(eps, E, kennlinie):
    """Einachsiger Zug: ε = σ/E + ε_pl(σ), Kennlinie σ(ε_pl) stückweise linear, hinter dem Ende konstant → (σ, ε_pl)."""
    k = np.asarray(kennlinie, float)
    if eps <= k[0, 0] / E:
        return E * eps, 0.0
    # ε_pl(σ) über die Kennlinie: Schnitt der Geraden ε_pl = eps − σ/E mit der Kurve σ(ε_pl) (Bisektion in ε_pl)
    def f(epl):
        return epl - (eps - np.interp(epl, k[:, 1], k[:, 0]) / E)
    lo, hi = 0.0, eps
    for _ in range(200):
        m = 0.5 * (lo + hi)
        lo, hi = (m, hi) if f(m) < 0 else (lo, m)
    epl = 0.5 * (lo + hi)
    return float(np.interp(epl, k[:, 1], k[:, 0])), float(epl)


# ----------------------------------------------------------------------------------------- Gegenrechnungen
def rohr_1d(a, b, E, nu, sy, p_end, n_el=800, n_ink=400, ebene_dehnung=True):
    """Rotationssymmetrisches Rohr unter Innendruck, ideal-plastisch (von Mises), kleine Dehnungen: 1D-FE in r (lineare
    Elemente, Mittelpunktsregel, Rückprojektion mit konsistenter Tangente). ε_z = 0 (ebene Dehnung).
    Rückgabe: Funktion r → (σ_r, σ_θ, σ_z, PEEQ) am Ende (Elementmitten), Radius der plastischen Zone."""
    r = np.linspace(a, b, n_el + 1)
    rm, h = 0.5 * (r[1:] + r[:-1]), np.diff(r)
    K, G = E / (3 * (1 - 2 * nu)), E / (2 * (1 + nu))
    C = K * np.ones((3, 3)) + 2 * G * (np.eye(3) - np.ones((3, 3)) / 3)
    u = np.zeros(n_el + 1)
    eps_p = np.zeros((n_el, 3))
    peeq = np.zeros(n_el)
    sig = np.zeros((n_el, 3))
    B = np.zeros((n_el, 2, 2))                                 # Zeilen ε_r, ε_θ; Spalten Knoten links, rechts
    B[:, 0, 0], B[:, 0, 1] = -1 / h, 1 / h
    B[:, 1, 0] = B[:, 1, 1] = 0.5 / rm
    w = rm * h
    Idev = np.eye(3) - np.ones((3, 3)) / 3
    for k in range(1, n_ink + 1):
        p = p_end * k / n_ink
        for it in range(40):
            eps = np.zeros((n_el, 3))
            eps[:, :2] = np.einsum("eij,ej->ei", B, np.column_stack([u[:-1], u[1:]]))
            s_tr = (eps - eps_p) @ C.T
            dev = s_tr - s_tr.mean(axis=1, keepdims=True)
            q = np.sqrt(1.5 * np.einsum("ei,ei->e", dev, dev))
            fl = q > sy
            dg = np.where(fl, (q - sy) / (3 * G), 0.0)
            qs = np.maximum(q, 1e-300)
            neu_sig = s_tr - (2 * G * dg * 1.5 / qs)[:, None] * dev
            neu_ep = eps_p + (dg * 1.5 / qs)[:, None] * dev
            neu_pq = peeq + dg
            nn = dev / np.maximum(np.linalg.norm(dev, axis=1, keepdims=True), 1e-300)
            th = np.where(fl, sy / qs, 1.0)
            Ct = (K * np.ones((3, 3)))[None] + 2 * G * th[:, None, None] * (Idev[None] - np.where(
                fl[:, None, None], np.einsum("ei,ej->eij", nn, nn), 0.0))
            fe = np.einsum("eki,ek->ei", B, neu_sig[:, :2]) * w[:, None]
            ke = np.einsum("eki,ekl,elj->eij", B, Ct[:, :2, :2], B) * w[:, None, None]
            R = np.zeros(n_el + 1)
            np.add.at(R, np.arange(n_el), fe[:, 0])
            np.add.at(R, np.arange(1, n_el + 1), fe[:, 1])
            R[0] -= p * a                                      # äußere Last je Radiant (Innendruck nach außen)
            if np.abs(R).max() < 1e-10 * max(p_end * a, np.abs(fe).max()):
                break
            diag = np.zeros(n_el + 1)
            np.add.at(diag, np.arange(n_el), ke[:, 0, 0])
            np.add.at(diag, np.arange(1, n_el + 1), ke[:, 1, 1])
            off = ke[:, 0, 1]
            from scipy.linalg import solve_banded
            ab = np.zeros((3, n_el + 1))
            ab[0, 1:], ab[1], ab[2, :-1] = off, diag, off
            u -= solve_banded((1, 1), ab, R)
        else:
            raise RuntimeError(f"1D-Rohr: keine Konvergenz bei p = {p:.3f}")
        sig, eps_p, peeq = neu_sig, neu_ep, neu_pq
    c = rm[peeq > 1e-12].max() if np.any(peeq > 1e-12) else a
    return (lambda rr: tuple(np.interp(rr, rm, sig[:, j]) for j in range(3)) + (np.interp(rr, rm, peeq),)), float(c), u, r


def elastica(k_last, n=4000):
    """Kragbalken, Einzellast fester Richtung am Ende, k = P·L²/(EI): EI·θ'' = −P·cos θ, θ(0) = 0, θ'(L) = 0 (Schießen
    auf θ'(0)). Rückgabe (w/L, u/L) – Durchbiegung und Verkürzung des Lastpunkts."""
    from scipy.integrate import solve_ivp
    from scipy.optimize import brentq

    def ende(m0):
        s = solve_ivp(lambda t, y: [y[1], -k_last * math.cos(y[0]), math.sin(y[0]), math.cos(y[0])], (0, 1),
                      [0.0, m0, 0.0, 0.0], method="DOP853", rtol=1e-12, atol=1e-13)
        return s.y[:, -1]
    m0 = brentq(lambda m: ende(m)[1], 0.0, k_last * 1.0 + 1e-9, xtol=1e-14)
    y = ende(m0)
    return float(y[2]), float(1.0 - y[3])


# ----------------------------------------------------------------------------------------- P5 Zugstab Kennlinie
os.makedirs(OUT, exist_ok=True)
t01 = load_step_parts(os.path.join(OUT, "T01_Zugstab_Kraft.stp"))
h_x0 = flaeche(t01, lambda x, y, z, t: abs(x) < 1e-6)
h_x1 = flaeche(t01, lambda x, y, z, t: abs(x - 100) < 1e-6)
h_y0 = flaeche(t01, lambda x, y, z, t: abs(y) < 1e-6)
h_z0 = flaeche(t01, lambda x, y, z, t: abs(z) < 1e-6)
L5, A5, E5, NU5 = 100.0, 100.0, 210000.0, 0.3
KL5 = [[235.0, 0.0], [300.0, 0.01], [360.0, 0.04], [420.0, 0.10], [450.0, 0.20]]
mat5 = {"E": E5, "nu": NU5, "rho": 7.85, "Re": 235.0, "verhalten": "elastisch_plastisch", "kennlinie": KL5,
        "quelle": "Prüfkennlinie (wahre Spannung über plastischer Dehnung) – keine Werkstoffangabe"}
fak5 = {"1": 0.2, "2": 0.5, "3": 1.0}
u5 = 5.0
lager = [rb(0, GLEIT, "", h_x0, "Symmetrie x"), rb(1, GLEIT, "", h_y0, "Symmetrie y"), rb(2, GLEIT, "", h_z0, "Symmetrie z")]
p5 = projekt("T01_Zugstab_Kraft.stp", mat5, lager + [rb(3, U_VEKTOR, [u5, None, None], h_x1, "Zug 5 mm", schritte=fak5)],
             {"grosse_verformung": True})
probes = []
for k, f in fak5.items():
    eps = math.log1p(u5 * f / L5)
    s, epl = sigma_einachsig(eps, E5, KL5)
    probes.append({"name": f"Wahre Spannung σxx, Schritt {k} (ε = ln(1 + u/L) = {eps:.5f})", "field": "sxx",
                   "point": [50, 5, 5], "schritt": int(k), "expected": s, "tol": 0.02,
                   "formula": "ε = σ/E + ε_pl(σ) aus der Kennlinie (wahre Größen)"})
probes.append({"name": "Plastische Vergleichsdehnung, Schritt 3", "field": "peeq", "point": [50, 5, 5], "schritt": 3,
               "expected": epl, "tol": 0.02, "formula": "ε_pl = ln(1 + u/L) − σ/E"})
lq = math.exp(-NU5 * s / E5 - epl / 2)
probes.append({"name": "Zugkraft (Reaktion Symmetrie x), Schritt 3", "field": "reaction_force", "support": 0,
               "dir": [-1, 0, 0], "schritt": 3, "expected": s * A5 * lq * lq, "tol": 0.02,
               "formula": "F = σ·A₀·λ_q², ln λ_q = −ν·σ/E − ε_pl/2"})
schreiben("P5_Zugstab_elastisch_plastisch", "Exact-Modus nichtlinear: Zugstab elastisch-plastisch, Kennlinie, "
          "3 Lastschritte, große Verformungen", p5, probes, optionen={"grosse_verformung": True})

# ----------------------------------------------------------------------------------------- P6 Rohr Teilplastizierung
t03 = load_step_parts(os.path.join(OUT, "T03_Rohr_Innendruck.stp"))
a6, b6, c6, E6, NU6, SY6 = 20.0, 40.0, 30.0, 210000.0, 0.3, 300.0
k6 = SY6 / math.sqrt(3)
p6 = 2 * k6 * (math.log(c6 / a6) + 0.5 * (1 - c6 ** 2 / b6 ** 2))
py6 = k6 * (1 - a6 ** 2 / b6 ** 2)                      # Fließbeginn innen (volumentreu)
mat6 = {"E": E6, "nu": NU6, "rho": 7.85, "Re": SY6, "verhalten": "elastisch_plastisch", "kennlinie": [[SY6, 0.0]],
        "quelle": "ideal-plastisch (Prüfwerkstoff)"}
hx = flaeche(t03, lambda x, y, z, t: abs(x) < 1e-6 and t == "PLANE")
hy = flaeche(t03, lambda x, y, z, t: abs(y) < 1e-6 and t == "PLANE")
hz0 = flaeche(t03, lambda x, y, z, t: abs(z) < 1e-6 and t == "PLANE")
hz1 = flaeche(t03, lambda x, y, z, t: z > 1 and t == "PLANE" and abs(x) > 1 and abs(y) > 1)
hi = flaeche(t03, lambda x, y, z, t: t == "CYLINDER" and math.hypot(x, y) < 30)
fak6 = {"1": 0.8 * py6 / p6, "2": 1.0}
bcs6 = [rb(0, GLEIT, "", hx, "Symmetrie x"), rb(1, GLEIT, "", hy, "Symmetrie y"), rb(2, GLEIT, "", hz0, "eben unten"),
        rb(3, GLEIT, "", hz1, "eben oben"), rb(4, DRUCK, p6, hi, f"Innendruck {p6:.2f} MPa", schritte=fak6)]
f1d, c_1d, u_1d, r_1d = rohr_1d(a6, b6, E6, NU6, SY6, p6)
f1d_inc, c_inc, _, _ = rohr_1d(a6, b6, E6, 0.49, SY6, p6)
hill = {"σθ(b)": 2 * k6 * c6 ** 2 / b6 ** 2, "σθ(a)": -p6 + 2 * k6, "σr(c)": -k6 * (1 - c6 ** 2 / b6 ** 2)}
eindim = {"σθ(b)": f1d(b6 - 1e-9)[1], "σθ(a)": f1d(a6 + 1e-9)[1], "σr(c)": f1d(c6)[0]}
eindim_inc = {"σθ(b)": f1d_inc(b6 - 1e-9)[1], "σθ(a)": f1d_inc(a6 + 1e-9)[1], "σr(c)": f1d_inc(c6)[0]}
print(f"P6: p = {p6:.3f} MPa (c = 30), Fließbeginn {py6:.3f} MPa; plastische Zone 1D ν=0,3: c = {c_1d:.2f}, "
      f"ν=0,49: c = {c_inc:.2f}")
for key_ in hill:
    print(f"   {key_}: Hill {hill[key_]:.3f}, 1D ν=0,3 {eindim[key_]:.3f} ({100 * (eindim[key_] / hill[key_] - 1):+.2f} %), "
          f"1D ν=0,49 {eindim_inc[key_]:.3f} ({100 * (eindim_inc[key_] / hill[key_] - 1):+.2f} %)")
s1 = fak6["1"] * p6
probes = [{"name": "Schritt 1 (elastisch): σθ innen", "field": "sxx", "point": [0, a6, 10], "schritt": 1,
           "expected": s1 * (b6 ** 2 + a6 ** 2) / (b6 ** 2 - a6 ** 2), "tol": 0.02, "formula": "Lamé"},
          {"name": "Schritt 2: σθ außen (elastischer Bereich, c = 30 mm)", "field": "sxx", "point": [0, b6, 10],
           "schritt": 2, "expected": hill["σθ(b)"], "tol": 0.02, "formula": "σθ(b) = 2k·c²/b² (Hill 1950)"},
          {"name": "Schritt 2: σθ innen (plastischer Bereich)", "field": "sxx", "point": [0, a6, 10], "schritt": 2,
           "expected": hill["σθ(a)"], "tol": 0.02, "formula": "σθ(a) = −p + 2k (Hill 1950)"},
          {"name": "Schritt 2: σr an der Fließgrenze r = c", "field": "syy", "point": [0, c6, 10], "schritt": 2,
           "expected": hill["σr(c)"], "tol": 0.02, "formula": "σr(c) = −k·(1 − c²/b²) (Hill 1950)"}]
schreiben("P6_Rohr_Teilplastizierung", "Exact-Modus nichtlinear: dickwandiges Rohr elastisch-plastisch, "
          "Teilplastizierung (Hill), ebene Dehnung", projekt("T03_Rohr_Innendruck.stp", mat6, bcs6), probes,
          netz={"h_max": 2.0})

# ----------------------------------------------------------------------------------------- P7 Vier-Punkt-Biegung
from build123d import Align, Box, Pos, export_step  # noqa: E402

L7, X_LAST, X_LAGER, B7, H7, PAD, DICKE = 150.0, 50.0, 148.0, 10.0, 20.0, 4.0, 2.0
E7, NU7, SY7 = 210000.0, 0.3, 240.0
balken = Box(L7, B7 / 2, H7, align=(Align.MIN, Align.MIN, Align.CENTER))
last = Pos(X_LAST - PAD / 2, 0, H7 / 2) * Box(PAD, B7 / 2, DICKE, align=(Align.MIN, Align.MIN, Align.MIN))
lagerk = Pos(X_LAGER - PAD / 2, 0, -H7 / 2) * Box(PAD, B7 / 2, DICKE, align=(Align.MIN, Align.MIN, Align.MAX))
form7 = balken + last + lagerk
stp7 = os.path.join(OUT, "P7_Biegebalken_plastisches_Gelenk.stp")
export_step(form7, stp7)
t07 = load_step_parts(stp7)
MF = SY7 * (B7 / 2) * H7 ** 2 / 6                     # Viertelmodell: halbe Breite
MPL = 1.5 * MF
KF = 2 * SY7 / (E7 * H7)
S7 = X_LAGER - X_LAST
G7 = E7 / (2 * (1 + NU7))


def kappa(M):
    m = abs(M) / MF
    return KF * m if m <= 1 else KF / math.sqrt(max(3 - 2 * m, 1e-300))


def weg_last(k_mitte, n=20001):
    """Durchbiegung des Lastpunkts gegenüber dem Lager (Balkentheorie, elastisch-ideal-plastisch) bei Krümmung k_mitte im
    reinen Biegebereich; dazu elastischer Schubanteil R·s/(κ_s·G·A)."""
    m0 = k_mitte / KF * MF if k_mitte <= KF else MF * 1.5 * (1 - (KF / k_mitte) ** 2 / 3)
    x = np.linspace(0, X_LAGER, n)
    M = np.where(x <= X_LAST, m0, m0 * (X_LAGER - x) / S7)
    kap = np.array([kappa(v) for v in M])
    theta = np.concatenate([[0], np.cumsum(0.5 * (kap[1:] + kap[:-1]) * np.diff(x))])
    sel_ = x >= X_LAST
    d = np.trapezoid(theta[sel_], x[sel_])
    R = m0 / S7
    return d + R * S7 / (5 / 6 * G7 * (B7 / 2) * H7), m0


ziele = {"1": 0.8, "2": 3.0, "3": 10.0}
wege = {k: weg_last(v * KF) for k, v in ziele.items()}
d_end = wege["3"][0]
fak7 = {k: wege[k][0] / d_end for k in ziele}
h_sym = flaeche(t07, lambda x, y, z, t: abs(x) < 1e-6)
h_symy = flaeche(t07, lambda x, y, z, t: abs(y) < 1e-6)
h_last = flaeche(t07, lambda x, y, z, t: abs(z - (H7 / 2 + DICKE)) < 1e-6)
h_lager = flaeche(t07, lambda x, y, z, t: abs(z + (H7 / 2 + DICKE)) < 1e-6)
mat7 = {"E": E7, "nu": NU7, "rho": 7.85, "Re": SY7, "verhalten": "elastisch_plastisch", "kennlinie": [[SY7, 0.0]],
        "quelle": "ideal-plastisch (Prüfwerkstoff)"}
bcs7 = [rb(0, GLEIT, "", h_sym, "Symmetrie Mitte"), rb(1, GLEIT, "", h_symy, "Symmetrie y"),
        rb(2, GLEIT, "", h_lager, "Auflager"), rb(3, U_VEKTOR, [None, None, -d_end], h_last, "Lastpunkt Weg", schritte=fak7)]
print(f"P7: M_F = {MF:.1f} N·mm, M_pl = {MPL:.1f} N·mm (Viertel), κ_F = {KF:.4e}/mm; Wege "
      + ", ".join(f"Schritt {k}: {wege[k][0]:.4f} mm (κ = {ziele[k]:g}·κ_F, M = {wege[k][1]:.1f})" for k in ziele))
probes = [{"name": f"Biegemoment in der Mitte, Schritt {k} (κ = {ziele[k]:g}·κ_F)", "field": "reaction_moment",
           "support": 0, "dir": [0, 1, 0], "schritt": int(k), "expected": wege[k][1], "tol": 0.03,
           "formula": "M = M_F·3/2·(1 − (κ_F/κ)²/3), M_pl = σ_F·b·h²/4 (Viertel: b/2)"} for k in ("2", "3")]
probes.append({"name": "Grenze plastisches Gelenk: M(Schritt 3)/M_pl", "field": "reaction_moment", "support": 0,
               "dir": [0, 1, 0], "schritt": 3, "expected": MPL, "tol": 0.03,
               "formula": "M_pl = σ_F·b·h²/4 (κ → ∞; bei 10·κ_F 0,33 % darunter)"})
schreiben("P7_Biegebalken_plastisches_Gelenk", "Exact-Modus nichtlinear: Vier-Punkt-Biegung, plastisches Gelenk "
          "(M_pl), Viertelmodell", projekt("P7_Biegebalken_plastisches_Gelenk.stp", mat7, bcs7), probes,
          netz={"h_max": 2.5})

# ----------------------------------------------------------------------------------------- P8 Kragbalken groß
L8, B8, E8, NU8 = 100.0, 2.0, 210000.0, 0.3
form8 = Box(L8, B8, B8, align=(Align.MIN, Align.CENTER, Align.CENTER))
stp8 = os.path.join(OUT, "P8_Kragbalken_grosse_Durchbiegung.stp")
export_step(form8, stp8)
t08 = load_step_parts(stp8)
EI8 = E8 * B8 ** 4 / 12
P8 = 3.0 * EI8 / L8 ** 2
literatur = {1: (0.30172, 0.05643), 2: (0.49346, 0.16064), 3: (0.60325, 0.25442)}     # Mattiasson (1981), Tabelle
for k_, (w_lit, u_lit) in literatur.items():
    w_e, u_e = elastica(float(k_))
    print(f"P8: k = {k_}: Elastica w/L {w_e:.5f} (Literatur {w_lit}), u/L {u_e:.5f} (Literatur {u_lit})")
    if abs(w_e - w_lit) > 2e-5 or abs(u_e - u_lit) > 2e-5:
        raise SystemExit("Literaturwert und Elastica stimmen nicht überein – Sollwerte prüfen")
h_ein = flaeche(t08, lambda x, y, z, t: abs(x) < 1e-6)
h_end = flaeche(t08, lambda x, y, z, t: abs(x - L8) < 1e-6)
fak8 = {"1": 1 / 3, "2": 2 / 3, "3": 1.0}
bcs8 = [rb(0, FEST, "", h_ein, "Einspannung"), rb(1, K_VEKTOR, [0.0, 0.0, -P8], h_end, f"Endlast {P8:.2f} N",
                                                   schritte=fak8)]
probes = []
for k_, (w_lit, u_lit) in literatur.items():
    probes.append({"name": f"Durchbiegung w, P·L²/(EI) = {k_}", "field": "uz", "point": [L8, 0, 0], "schritt": k_,
                   "expected": -w_lit * L8, "tol": 0.02, "formula": "Mattiasson (1981), Elastica"})
    probes.append({"name": f"Verkürzung u, P·L²/(EI) = {k_}", "field": "ux", "point": [L8, 0, 0], "schritt": k_,
                   "expected": -u_lit * L8, "tol": 0.02, "formula": "Mattiasson (1981), Elastica"})
schreiben("P8_Kragbalken_grosse_Durchbiegung", "Exact-Modus nichtlinear: Kragbalken große Durchbiegung (Mattiasson), "
          "Einzellast fester Richtung", projekt("P8_Kragbalken_grosse_Durchbiegung.stp",
                                                {"E": E8, "nu": NU8, "rho": 7.85}, bcs8, {"grosse_verformung": True}),
          probes, netz={"h_max": 0.67}, optionen={"grosse_verformung": True})

# ----------------------------------------------------------------------------------------- P9 PA6 23/80 °C
pa6 = MAT.bibliothek()["Kunststoffe"]["PA6 (Polyamid 6)"]
d23 = [d for d in pa6["temperatur_daten"] if d.get("zustand") == "trocken"][0]
d80 = {"T": 80.0, "zustand": "trocken", "E": 1000.0, "nu": 0.39, "sigma_y": 45.0, "eps_y": 0.08,
       "quelle": "Prüfdatensatz für die Validierung (Annahme, keine Werkstoffangabe): belegte Werte für PA6 bei 80 °C "
                 "fehlen (Doku 52 § 3)"}
for d in (d23, d80):
    d["kennlinie"] = MAT.kennlinie_aus_streckpunkt(d["E"], d["sigma_y"], d["eps_y"])
mat9 = {"E": 3000.0, "nu": 0.39, "rho": 1.13, "Re": 50.0, "alpha": 8e-5, "verhalten": "elastisch_plastisch",
        "temperatur_daten": [dict(d23), dict(d80)], "temperatur": 23.0, "zustand": "trocken",
        "quelle": "PA6 trocken 23 °C: Bibliothek (Saechtling/Domininghaus, Doku 52); 80 °C: Prüfdatensatz"}
u9, ALPHA9 = 6.0, 8e-5
lf9 = {1: 0.0, 2: 57.0, 3: 28.5}
fak9 = {"1": 0.5, "2": 1.0}
zug9 = rb(3, U_VEKTOR, [u9, None, None], h_x1, "Zug 6 mm", schritte=fak9,
          load_cases={str(k): [u9, None, None] for k in lf9})
temp9 = temperatur_speichern(temperatur_bc(None, 57.0, lastfaelle=lf9))
temp9["schritte"] = {"1": 1.0, "2": 1.0}             # Lastfalltemperatur in beiden Schritten (ohne Angabe: nur im letzten)
p9 = projekt("T01_Zugstab_Kraft.stp", mat9, lager + [zug9, temp9], {"grosse_verformung": True})
p9["load_case_names"] = {"1": "23 °C", "2": "80 °C", "3": "51,5 °C"}
probes = []
for lf, dT in lf9.items():
    T = 23.0 + dT
    ds = MAT.datensatz(mat9, T, "trocken")
    for k, f in fak9.items():
        eps = math.log1p(u9 * f / 100.0) - ALPHA9 * dT
        s, epl = sigma_einachsig(eps, ds["E"], ds["kennlinie"])
        probes.append({"name": f"σxx bei {T:g} °C, Schritt {k} (ε_mech {eps:.4f}, ε_pl {epl:.4f})", "field": "sxx",
                       "point": [50, 5, 5], "lastfall": lf, "schritt": int(k), "expected": s, "tol": 0.02,
                       "formula": "ε = σ/E(T) + ε_pl(σ, T), Datensatz bei T (materials.datensatz)"})
schreiben("P9_Kunststoff_Zugstab_PA6_Temperatur", "Exact-Modus nichtlinear: Kunststoff-Zugstab PA6 mit Kennlinie bei "
          "23/80 °C (und 51,5 °C interpoliert), große Verformungen", p9, probes, optionen={"grosse_verformung": True})
