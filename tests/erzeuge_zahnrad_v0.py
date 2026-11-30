"""EX3 (Punkt 2): störungsfreies Zahnrad-Prüfpaar für test_ex2 Z – eigene Erzeugung (nach dem Vorbild des GW2-Zahnradpaars).

Aufbau (mm): Modul 2, Eingriffswinkel 20°, Ritzel z1 = 12, Rad z2 = 24, Breite 10, V-Null-Verzahnung x1 = +0,3, x2 = −0,3
(Achsabstand 36 mm und Betriebseingriffswinkel 20° bleiben; Grenzzähnezahl 17·(1 − 0,3) ≈ 11,9 < 12 → kein Unterschnitt).
Zahnform durch Abwälzen eines Zahnstangenwerkzeugs (Kopfhöhe 1,25·m, ohne Kopfrundung) – Evolventenflanke und Fuß-
Trochoide als Hüllkurve, nicht radial. Flankenspiel SPIEL_N = 0,1 mm nur an den Rückflanken (Achsabstand und Eingriffswinkel
bleiben; spielfrei trug die Rückflanke mit). Ohne Eingriffsstörung (GW2-Paar z1 = 12 ohne Profilverschiebung: Kopfkante des Rads
drückt auf den Ritzelfuß unter dem Grundkreis, F_r netzabhängig +11 … +17 %, Doku 33 „EX2“ Nr. 15).
Lastfall wie GW2: Ritzel Fernpunkt (Drehung z frei) mit 10 Nm, Rad Fernpunkt fest, Kontakt reibungsfrei an den Flanken in
Eingriffsnähe. Soll: M_Rad 20 Nm, F_t = T1/r_b1·cos α … am Rad F_t 833,3 N, F_r 303,3 N, F_n = F_t/cos 20° = 886,8 N.

`pruefen()` prüft die Geometrie vorab (2D, Wälzbewegung über eine Teilung): keine Überschneidung, Berührung am Ritzel nur
oberhalb des Grundkreises, Überdeckung > 1.
Aufruf: venv\\Scripts\\python.exe tests\\erzeuge_zahnrad_v0.py [Zielordner]   (Standard: Temp-Ordner)"""
import json
import math
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

M_, ALPHA, B = 2.0, math.radians(20.0), 10.0
Z1, Z2 = 12, 24
X1, X2 = 0.3, -0.3
A = M_ * (Z1 + Z2) / 2.0
T1 = 10.0
KOPF = 1.0          # Kopfhöhe × m (ohne Kürzung)
FUSS = 1.25         # Werkzeug-Kopfhöhe × m


def radien(z, x):
    rp = M_ * z / 2.0
    return rp, rp * math.cos(ALPHA), rp + M_ * (KOPF + x), rp - M_ * (FUSS - x)


def zahnluecke_halbwinkel(z, x, rs):
    """Halber Winkel der Zahnlücke (um die Lückenmitte) je Radius rs aus dem Abwälzen des Zahnstangenwerkzeugs."""
    rp, _, ra, rf = radien(z, x)
    yd = rp + x * M_                                  # Profilbezugslinie des Werkzeugs (Abstand vom Radmittelpunkt)
    h = np.linspace(rf, ra + 0.5 * M_, 400)           # Höhe y im Werkzeug (Werkzeugzahn = Zahnlücke des Rads)
    w = math.pi * M_ / 4.0 + (h - yd) * math.tan(ALPHA)
    w = np.maximum(w, 0.0)
    rand = np.concatenate([np.column_stack([-w, h]), np.column_stack([w, h]),
                           np.column_stack([np.linspace(-w[0], w[0], 60), np.full(60, rf)])])
    halb = np.zeros(len(rs))
    for phi in np.linspace(-0.9, 0.9, 1801):         # Wälzwinkel: Werkzeug verschiebt um rp·φ, Rad dreht um φ
        xr = rand[:, 0] + rp * phi
        c, s = math.cos(phi), math.sin(phi)          # Abrollen: Werkzeugpunkt x_r = −rp·φ berührt den Teilkreis bei φ
        X = c * xr - s * rand[:, 1]
        Y = s * xr + c * rand[:, 1]
        r = np.hypot(X, Y)
        th = np.abs(np.arctan2(X, Y))                # Winkel zur Lückenmitte (+y)
        k = np.searchsorted(rs, r)
        ok = (k > 0) & (k < len(rs))
        np.maximum.at(halb, k[ok], th[ok])
        np.maximum.at(halb, k[ok] - 1, th[ok])
    return halb


SPIEL_N = 0.1       # Flankenspiel (Normalenrichtung, mm): nur die Rückflanken (Seite −ψ) beider Räder je um SPIEL_N/2 dünner –
                    # spielfrei trug die Rückflanke mit (F_r +15 %, Summe 1 030 / resultierend 902 N, Doku 33 „EX3“)


def zahnprofil(z, x, n=16, rueck=False):           # n: Stützpunkte je Flanke (60 bremsten die Rapid-Kontaktgeometrie > 15 min)
    """(r, ψ): halber Zahnwinkel je Radius vom Fuß- bis zum Kopfkreis (Zahnmitte bei Winkel 0); `rueck`: Rückflanke mit
    Flankenspiel (Normalabstand SPIEL_N/2 = Drehung um SPIEL_N/(2·r_b), Eigenschaft der Evolvente)."""
    _, rb, ra, rf = radien(z, x)
    rs = np.linspace(rf, ra, 2000)
    psi = math.pi / z - zahnluecke_halbwinkel(z, x, rs)
    if rueck:
        psi = psi - 0.5 * SPIEL_N / rb
    i0 = int(np.argmax(psi > 1e-9))
    rsel = np.unique(np.concatenate([np.linspace(rs[i0], ra, n), np.linspace(rs[i0], rs[i0] + 0.3 * M_, 5)]))
    rsel = rsel[np.concatenate([[True], np.diff(rsel) > 0.02 * M_])]      # fast gleiche Punkte: Spline nicht baubar
    return rsel, np.interp(rsel, rs, psi)


def _flanken(z, x):
    """(r, ψ_vorn, ψ_rueck) auf gemeinsamen Radien (Fuß bis Kopf)."""
    r, pv = zahnprofil(z, x)
    r2, pr = zahnprofil(z, x, rueck=True)
    return r, pv, np.interp(r, r2, pr, left=pr[0])


def kontur_punkte(z, x, versatz, mitte=(0.0, 0.0), je_kreis=4):
    """Geschlossener Polygonzug der Stirnkontur (2D) für die Prüfung."""
    r, psi, psr = _flanken(z, x)
    _, _, ra, rf = radien(z, x)
    pts = []
    for k in range(z):
        c = versatz + 2.0 * math.pi * k / z
        pts += [(rr * math.cos(c - p), rr * math.sin(c - p)) for rr, p in zip(r, psr)]
        pts += [(ra * math.cos(t), ra * math.sin(t)) for t in np.linspace(c - psr[-1], c + psi[-1], 12)[1:-1]]
        pts += [(rr * math.cos(c + p), rr * math.sin(c + p)) for rr, p in zip(r[::-1], psi[::-1])]
        cn = versatz + 2.0 * math.pi * (k + 1) / z
        pts += [(r[0] * math.cos(t), r[0] * math.sin(t)) for t in np.linspace(c + psi[0], cn - psr[0], 8)[1:-1]]
    P = np.array(pts) + np.asarray(mitte)
    return P


def _innen(P, Q):
    """Punkte Q innerhalb des Polygons P (gerade/ungerade, vektorisiert)."""
    x, y = Q[:, 0][:, None], Q[:, 1][:, None]
    x1, y1 = P[:, 0][None], P[:, 1][None]
    x2, y2 = np.roll(P[:, 0], -1)[None], np.roll(P[:, 1], -1)[None]
    kreuz = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / np.where(y2 != y1, y2 - y1, 1e-300) + x1)
    return kreuz.sum(axis=1) % 2 == 1


def _abstand(P, Q):
    """Kleinster Abstand der Punkte Q zum Polygonzug P."""
    a, b = P, np.roll(P, -1, axis=0)
    ab = b - a
    t = np.clip(np.einsum("qkj,kj->qk", Q[:, None, :] - a[None], ab) / np.maximum((ab ** 2).sum(1), 1e-300)[None], 0, 1)
    d = Q[:, None, :] - (a[None] + t[..., None] * ab[None])
    return np.sqrt((d ** 2).sum(-1)).min(axis=1)


def versatz_rad(d1=0.0):
    """Lage des Rads zur Ritzeldrehung d1 (spielfrei: Lückenmitte gegenüber der Zahnmitte, Wälzbedingung)."""
    return math.pi / Z2 + math.pi - d1 * Z1 / Z2


def pruefen(schritte=61):
    """Geometrische Vorprüfung: Rückgabe dict(ueberschneidung_mm, r_min_beruehrung, r_b1, ueberdeckung)."""
    _, rb1, ra1, _ = radien(Z1, X1)
    _, rb2, ra2, _ = radien(Z2, X2)
    eps = (math.sqrt(ra1 ** 2 - rb1 ** 2) + math.sqrt(ra2 ** 2 - rb2 ** 2) - A * math.sin(ALPHA)) / (math.pi * M_ * math.cos(ALPHA))
    tief, r_min = 0.0, math.inf
    for d1 in np.linspace(-math.pi / Z1, math.pi / Z1, schritte):
        P1 = kontur_punkte(Z1, X1, d1)
        P2 = kontur_punkte(Z2, X2, versatz_rad(d1) - math.pi, (A, 0.0))
        nah2 = P2[np.hypot(P2[:, 0], P2[:, 1]) < ra1 + 0.1]
        nah1 = P1[np.hypot(P1[:, 0] - A, P1[:, 1]) < ra2 + 0.1]
        if len(nah2):
            rein = _innen(P1, nah2)
            if rein.any():
                tief = max(tief, float(_abstand(P1, nah2[rein]).max()))
            d = _abstand(P1, nah2)
            beruehr = nah2[d < 2e-3]
            if len(beruehr):
                # Berührpunkt am Ritzel: Radius des nächsten Ritzelpunkts
                r_min = min(r_min, float(np.hypot(beruehr[:, 0], beruehr[:, 1]).min()))
        if len(nah1):
            rein = _innen(P2, nah1)
            if rein.any():
                tief = max(tief, float(_abstand(P2, nah1[rein]).max()))
    return dict(ueberschneidung_mm=tief, r_min_beruehrung=r_min, r_b1=rb1, ueberdeckung=eps)


def _rad(z, x, versatz, r_bohr, mitte_x):
    from build123d import Cylinder, Pos, Spline, Wire, extrude, make_face
    r, psi, psr = _flanken(z, x)
    _, _, ra, _ = radien(z, x)
    kanten = []
    for k in range(z):
        c = versatz + 2.0 * math.pi * k / z
        kanten.append(Spline(*[(rr * math.cos(c - p), rr * math.sin(c - p)) for rr, p in zip(r, psr)]))
        kanten.append(Spline(*[(ra * math.cos(t), ra * math.sin(t)) for t in np.linspace(c - psr[-1], c + psi[-1], 5)]))
        kanten.append(Spline(*[(rr * math.cos(c + p), rr * math.sin(c + p)) for rr, p in zip(r[::-1], psi[::-1])]))
        cn = versatz + 2.0 * math.pi * (k + 1) / z
        kanten.append(Spline(*[(r[0] * math.cos(t), r[0] * math.sin(t)) for t in np.linspace(c + psi[0], cn - psr[0], 6)]))
    k_ = extrude(make_face(Wire(kanten)), B)
    k_ = k_ - Pos(0, 0, B / 2) * Cylinder(r_bohr, B + 2)
    return Pos(mitte_x, 0, 0) * k_


def projekt(ordner, name="ZR_V0_S0", drehung_teilung=0.0):
    """Projekt (STEP + JSON) wie das GW2-Zahnradpaar; Rückgabe Pfad der Projektdatei."""
    from build123d import Compound, export_step
    os.makedirs(ordner, exist_ok=True)
    d1 = drehung_teilung * 2.0 * math.pi / Z1
    teile = [("Ritzel", _rad(Z1, X1, d1, 4.0, 0.0)), ("Rad", _rad(Z2, X2, versatz_rad(d1) - math.pi, 6.0, A))]
    for n, k in teile:
        k.label = n
    stp = os.path.join(ordner, f"{name}_model.stp")
    export_step(Compound(children=[k for _, k in teile]), stp)
    from src.geometry.importer import load_step_parts
    from tests.gui_like import face_hash
    fl = []
    for i, p in enumerate(load_step_parts(stp)):
        for f in p["shape"].faces():
            c = f.center()
            fl.append(dict(teil=i, typ=str(f.geom_type).split(".")[-1], x=c.X, y=c.Y, z=c.Z, r=getattr(f, "radius", None),
                           hash=face_hash(f)))
    rp1, rp2 = M_ * Z1 / 2.0, M_ * Z2 / 2.0
    zyl = lambda f, r_: f["typ"] == "CYLINDER" and f["r"] is not None and abs(f["r"] - r_) < 1e-3     # noqa: E731
    flanke = lambda f: f["typ"] not in ("PLANE", "CYLINDER") and abs(f["z"] - B / 2) < 1e-3          # noqa: E731
    nah = lambda f: math.hypot(f["x"] - rp1 - M_ * X1, f["y"]) < 7.0                                  # noqa: E731
    sel = {"bohrung1": [f["hash"] for f in fl if f["teil"] == 0 and zyl(f, 4.0)],
           "bohrung2": [f["hash"] for f in fl if f["teil"] == 1 and zyl(f, 6.0)],
           "flanken1": [f["hash"] for f in fl if f["teil"] == 0 and flanke(f) and nah(f)
                        and rp1 - 1.3 * M_ < math.hypot(f["x"], f["y"]) < rp1 + 1.4 * M_],
           "flanken2": [f["hash"] for f in fl if f["teil"] == 1 and flanke(f) and nah(f)
                        and rp2 - 1.6 * M_ < math.hypot(f["x"] - A, f["y"]) < rp2 + 1.01 * M_]}
    for k, v in sel.items():
        if not v:
            raise RuntimeError(f"Auswahl {k} leer")
    from src.materials import standard_werkstoff
    stahl = standard_werkstoff()
    bcs = [
        {"type": "support", "art": "fernpunkt", "subtype": "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)", "value": "",
         "hashes": sel["bohrung1"], "face_parts": [0] * len(sel["bohrung1"]), "display": "Ritzel: Drehung z frei", "active": True,
         "hinge_point": [0.0, 0.0, B / 2], "rp_gesperrt": [True, True, True, True, True, False], "rp_wert": [0] * 6,
         "rp_kopplung": "starr", "torque_center": [0.0, 0.0, B / 2]},
        {"type": "support", "art": "fernpunkt", "subtype": "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)", "value": "",
         "hashes": sel["bohrung2"], "face_parts": [1] * len(sel["bohrung2"]), "display": "Rad: fest (Reaktion = T2)", "active": True,
         "hinge_point": [A, 0.0, B / 2], "rp_gesperrt": [True] * 6, "rp_wert": [0] * 6, "rp_kopplung": "starr",
         "torque_center": [A, 0.0, B / 2]},
        {"type": "force", "subtype": "Drehmoment Vektor (Nm)", "value": [0.0, 0.0, T1], "hashes": sel["bohrung1"],
         "face_parts": [0] * len(sel["bohrung1"]), "display": f"Antrieb {T1:g} Nm", "active": True,
         "torque_center": [0.0, 0.0, B / 2]}]
    for i, b in enumerate(bcs):
        b["key"] = f"bc_{i + 1}_{b['hashes'][0]}"
    d = {"projekt_format": 2, "programm_version": "5.3.105", "cad_path": f"{name}_model.stp", "material": stahl,
         "material_units": "MPa", "units": {"laenge": "mm", "kraft": "N", "spannung": "MPa", "moment": "Nm"},
         "cut_cells": True, "res_preset_index": 2, "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]},
         "bcs": bcs, "load_case_names": {}, "part_materials": {str(i): dict(stahl) for i in range(2)}, "part_colors": {},
         "part_names": [n for n, _ in teile],
         "contacts": [{"part_a": 0, "part_b": 1, "type": "frictionless", "mu": 0.0, "search": 0.3, "close_gap": 0.02,
                       "faces_a": sel["flanken1"], "faces_b": sel["flanken2"]}],
         "geloeschte_kontakte": [], "views": [], "konvergenzstudien": [], "pfade": [],
         "praezise": {"feinheit": "Grob", "aus_voxel": False, "stufe": 3, "fhg_max": 300000, "grosse_verformung": False,
                      "inkremente": "schrittende", "ein_schritt": False, "threads": 3}}
    pj = os.path.join(ordner, f"{name}.json")
    with open(pj, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=4, ensure_ascii=False)
    return pj


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("Prüfung:", pruefen(), flush=True)
    ziel = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="zr_v0_")
    print("Projekt:", projekt(os.path.join(ziel, "ZR_V0_S0")), flush=True)
