"""
Gitterausrichtung (F21): Rechenrahmen R. Ohne Qt, nur numpy/build123d/OCP.

R = Drehmatrix, Zeilen = Gitterachsen in Modellkoordinaten; Rahmenkoordinaten x' = R·x (Drehung um den Ursprung).
Intern wird im Rahmen gerechnet: die CAD-Körper werden nach dem Import einmal gedreht (`drehe_shape`), alles Weitere
(Flächen, Hashes, Voxelnetz, Solver) bleibt unverändert. Zahlen, die der Nutzer eingibt oder abliest, werden an den
Grenzen mit `vek_in_rahmen` / `vek_ins_modell` / `tensor_ins_modell` umgerechnet.

Verfahren (Vorlage `tests/messung_ausrichtung_verfahren.py`, Doku 20 § Gitterausrichtung):
  * Richtungen: Normale je ebener Fläche, Achse je Zylinderfläche (Vorzeichen egal), Gewicht = Flächeninhalt,
    auf 0,5° gebündelt; Kegel, Torus, Freiform werden nicht gewertet.
  * Auswahl: größte gitterparallele Fläche P(R) (Winkel zur nächsten Gitterachse < 0,5°), bei Gleichstand kleinstes
    J(R) = Σ A·sin θ. Kandidaten: heutige Lage, Rahmen aus je zwei der 8 schwersten Richtungen, Dreh-Scan um jede.
    Rückführung auf die kleinste der 24 Würfelsymmetrien; Wechsel nur, wenn P um mehr als 1 % der gewerteten Fläche steigt.
"""
import itertools
import math

import numpy as np

PAR_DEG = 0.5            # gitterparallel: Winkel zur nächsten Gitterachse < 0,5°
GEWINN_MIN = 0.01        # Wechsel nur bei P-Gewinn > 1 % der gewerteten Fläche
_COS_PAR = math.cos(math.radians(PAR_DEG))


def _wuerfelgruppe():
    """Die 24 Drehungen, die das Würfelgitter auf sich abbilden (Vorzeichen-Permutationsmatrizen, det = +1)."""
    out = []
    for perm in itertools.permutations(range(3)):
        for s in itertools.product((1, -1), repeat=3):
            P = np.zeros((3, 3))
            for i, j in enumerate(perm):
                P[i, j] = s[i]
            if np.linalg.det(P) > 0:
                out.append(P)
    return out


CUBE = _wuerfelgruppe()


# ------------------------------------------------------------------ Richtungen und Gütemaße
def richtungen(shapes):
    """Gewertete Richtungen [(d, A, Typ)] (ebene Normalen, Zylinderachsen) und gesamte Oberfläche aller Bauteile."""
    dirs, total = [], 0.0
    for sh in shapes:
        for f in sh.faces():
            A = float(f.area)
            total += A
            t = str(f.geom_type).split(".")[-1].upper()
            try:
                if t == "PLANE":
                    n = f.normal_at()
                    dirs.append((np.array([n.X, n.Y, n.Z]), A, "PLANE"))
                elif t == "CYLINDER":
                    from OCP.BRepAdaptor import BRepAdaptor_Surface
                    d = BRepAdaptor_Surface(f.wrapped).Cylinder().Axis().Direction()
                    dirs.append((np.array([d.X(), d.Y(), d.Z()]), A, "CYLINDER"))
            except Exception:   # noqa: BLE001 – Fläche ohne auswertbare Richtung wird nicht gewertet
                pass
    return [(d / np.linalg.norm(d), A, t) for d, A, t in dirs], total


def buendeln(dirs, tol_deg=0.5):
    """Richtungen bündeln (±n gleich), Gewicht = Flächensumme; absteigend nach Gewicht → [[d, A], …]."""
    cos_t = math.cos(math.radians(tol_deg))
    cl = []
    for d, A, _ in sorted(dirs, key=lambda x: -x[1]):
        for c in cl:
            if abs(float(c[0] @ d)) > cos_t:
                c[1] += A
                break
        else:
            cl.append([d, A])
    return sorted(cl, key=lambda c: -c[1])


def kosten(R, D, W):
    """J(R) = Σ A·sin θ (θ = Winkel zur nächsten Gitterachse)."""
    c = np.clip(np.abs(D @ R.T).max(axis=1), 0.0, 1.0)
    return float((W * np.sqrt(1.0 - c * c)).sum())


def parallel_flaeche(R, D, W):
    """P(R): Fläche, deren Richtung < 0,5° von einer Gitterachse abweicht."""
    return float(W[np.abs(D @ R.T).max(axis=1) > _COS_PAR].sum())


def _schluessel(R, D, W):
    return (-round(parallel_flaeche(R, D, W), 6), kosten(R, D, W))


def _rahmen(d1, d2):
    e1 = d1 / np.linalg.norm(d1)
    e2 = d2 - (d2 @ e1) * e1
    e2 /= np.linalg.norm(e2)
    return np.vstack([e1, e2, np.cross(e1, e2)])


def _scan_um(n, D, W, step_deg=0.5):
    """Beste Drehung um die Achse n (Gitterachse z = n): Scan 0…90°."""
    n = n / np.linalg.norm(n)
    a = np.eye(3)[np.argmin(np.abs(n))]
    u = np.cross(n, a)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    best = None
    for phi in np.radians(np.arange(0.0, 90.0, step_deg)):
        e1 = math.cos(phi) * u + math.sin(phi) * v
        R = np.vstack([e1, np.cross(n, e1), n])
        c = _schluessel(R, D, W)
        if best is None or c < best[0]:
            best = (c, R)
    return best[1]


def winkel_deg(R):
    """Drehwinkel von R gegenüber der Einheitsmatrix."""
    return math.degrees(math.acos(float(np.clip((np.trace(R) - 1) / 2, -1.0, 1.0))))


def _kanonisch(R):
    """Unter den 24 gleichwertigen Gittern das mit dem kleinsten Drehwinkel zur heutigen Lage."""
    return min((P @ R for P in CUBE), key=winkel_deg)


# ------------------------------------------------------------------ Ausrichtung bestimmen
def beste_ausrichtung(shapes, n_dirs=8):
    """Beste Gitterausrichtung aller Bauteile → (R, info).

    info: winkel (°), p_vorher/p_nachher (Anteil gitterparalleler Fläche an der gewerteten Fläche, 0…1),
    gewertet (Anteil der gewerteten an der gesamten Oberfläche), j_vorher/j_nachher, n_flaechen, wechsel (bool).
    """
    dirs, total = richtungen(shapes)
    info = {"winkel": 0.0, "p_vorher": 0.0, "p_nachher": 0.0, "gewertet": 0.0, "j_vorher": 0.0, "j_nachher": 0.0,
            "n_flaechen": len(dirs), "wechsel": False}
    if not dirs:
        return np.eye(3), info
    D = np.array([d for d, _, _ in dirs])
    W = np.array([A for _, A, _ in dirs])
    Wsum = float(W.sum())
    cl = buendeln(dirs)[:n_dirs]
    cands = [np.eye(3)]
    for i, (di, _) in enumerate(cl):
        cands.append(_scan_um(di, D, W))
        for dj, _ in cl[i + 1:]:
            if abs(float(di @ dj)) < math.cos(math.radians(5.0)):
                cands.append(_rahmen(di, dj))
    R1 = _kanonisch(min(cands, key=lambda R: _schluessel(R, D, W)))
    I = np.eye(3)
    if parallel_flaeche(R1, D, W) - parallel_flaeche(I, D, W) <= GEWINN_MIN * Wsum:
        R1 = I                                    # kein spürbarer Gewinn: achsparallele Modelle bleiben unverändert
    info.update(winkel=winkel_deg(R1), p_vorher=parallel_flaeche(I, D, W) / Wsum,
                p_nachher=parallel_flaeche(R1, D, W) / Wsum, gewertet=Wsum / total if total > 0 else 0.0,
                j_vorher=kosten(I, D, W), j_nachher=kosten(R1, D, W), wechsel=bool(winkel_deg(R1) > 1e-9))
    return R1, info


def info_im_rahmen(shapes, R):
    """Kennzahlen für Körper, die schon im Rahmen R liegen (Gitter = Koordinatenachsen): Drehwinkel, gitterparallele
    Fläche vorher (Gitter wie CAD, Achsen = Spalten von R in Rahmenkoordinaten) und nachher (heutiges Gitter)."""
    dirs, total = richtungen(shapes)
    R = np.asarray(R, dtype=float)
    info = {"winkel": winkel_deg(R), "p_vorher": 0.0, "p_nachher": 0.0, "n_flaechen": len(dirs),
            "gewertet": 0.0, "wechsel": bool(winkel_deg(R) > 1e-9)}
    if dirs:
        D = np.array([d for d, _, _ in dirs])
        W = np.array([A for _, A, _ in dirs])
        Wsum = float(W.sum())
        info["p_vorher"] = parallel_flaeche(R.T, D, W) / Wsum
        info["p_nachher"] = parallel_flaeche(np.eye(3), D, W) / Wsum
        info["gewertet"] = Wsum / total if total > 0 else 0.0
    return info


def an_flaeche_ausrichten(face, shapes):
    """Manuell: Gitterachse z = Normale der gewählten ebenen Fläche, Drehung um z per Scan nach demselben Maß.
    → (R, info). `face` und `shapes` im Modellsystem (vor der Drehung)."""
    t = str(face.geom_type).split(".")[-1].upper()
    if t != "PLANE":
        raise ValueError("Nur ebene Flächen können das Gitter ausrichten.")
    dirs, _ = richtungen(shapes)
    D = np.array([d for d, _, _ in dirs]) if dirs else np.zeros((0, 3))
    W = np.array([A for _, A, _ in dirs]) if dirs else np.zeros(0)
    n = face.normal_at()
    nv = np.array([n.X, n.Y, n.Z])
    # Die Würfelsymmetrien erhalten die Gitterparallelität der gewählten Fläche; nur der Drehwinkel wird kleiner.
    R = _kanonisch(_scan_um(nv, D, W) if len(W) else _rahmen(np.eye(3)[np.argmin(np.abs(nv))], nv))
    Wsum = float(W.sum()) if len(W) else 0.0
    I = np.eye(3)
    info = {"winkel": winkel_deg(R), "n_flaechen": len(dirs), "wechsel": bool(winkel_deg(R) > 1e-9),
            "p_vorher": parallel_flaeche(I, D, W) / Wsum if Wsum > 0 else 0.0,
            "p_nachher": parallel_flaeche(R, D, W) / Wsum if Wsum > 0 else 0.0,
            "gewertet": 0.0, "j_vorher": kosten(I, D, W) if len(W) else 0.0, "j_nachher": kosten(R, D, W) if len(W) else 0.0}
    return R, info


# ------------------------------------------------------------------ Körper drehen
def drehe_shape(shape, R):
    """Körper um den Ursprung drehen (x' = R·x). Die Geometrie wird mitgedreht (kopiert), keine Location bleibt hängen,
    damit Flächen, Schwerpunkte und Netze ohne Sonderfall im Rahmen vorliegen."""
    R = np.asarray(R, dtype=float)
    if np.allclose(R, np.eye(3), atol=1e-14):
        return shape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    t = gp_Trsf()
    t.SetValues(R[0, 0], R[0, 1], R[0, 2], 0.0, R[1, 0], R[1, 1], R[1, 2], 0.0, R[2, 0], R[2, 1], R[2, 2], 0.0)
    moved = BRepBuilderAPI_Transform(shape.wrapped, t, True).Shape()
    from build123d import Shape
    return Shape.cast(moved)


def drehe_shapes(shapes, R):
    return [drehe_shape(s, R) for s in shapes]


# ------------------------------------------------------------------ Umrechnung an den Grenzen
def vek_in_rahmen(v, R):
    """Modell → Rahmen: v' = R·v (Kraft, Richtung, Punkt; Form (3,) oder (n, 3))."""
    v = np.asarray(v, dtype=float)
    return v @ np.asarray(R, dtype=float).T


def vek_ins_modell(v, R):
    """Rahmen → Modell: v = Rᵀ·v' (Verschiebung, Kraft, Punkt; Form (3,) oder (n, 3))."""
    v = np.asarray(v, dtype=float)
    return v @ np.asarray(R, dtype=float)


def tensor_ins_modell(t6, R):
    """Symmetrischer Tensor im Rahmen → Modell: σ = Rᵀ·σ'·R. t6: (n, 6) mit Spalten xx yy zz xy yz xz."""
    t6 = np.asarray(t6, dtype=float)
    single = t6.ndim == 1
    t6 = np.atleast_2d(t6)
    n = len(t6)
    T = np.empty((n, 3, 3))
    T[:, 0, 0], T[:, 1, 1], T[:, 2, 2] = t6[:, 0], t6[:, 1], t6[:, 2]
    T[:, 0, 1] = T[:, 1, 0] = t6[:, 3]
    T[:, 1, 2] = T[:, 2, 1] = t6[:, 4]
    T[:, 0, 2] = T[:, 2, 0] = t6[:, 5]
    R = np.asarray(R, dtype=float)
    M = np.einsum("ji,njk,kl->nil", R, T, R)       # Rᵀ·T·R
    out = np.stack([M[:, 0, 0], M[:, 1, 1], M[:, 2, 2], M[:, 0, 1], M[:, 1, 2], M[:, 0, 2]], axis=1)
    return out[0] if single else out


# ------------------------------------------------------------------ Projekt / Beschriftung
def modus_text(gf, info=None):
    """Text für den Modellbaum: "Gitter: wie CAD | automatisch (31,7°, gitterparallel 0 → 100 %) | an Fläche (…)"."""
    mode = (gf or {}).get("mode", "aus")
    if mode == "aus":
        return "Gitter: wie CAD"
    R = np.asarray(gf.get("R") if gf.get("R") is not None else np.eye(3), dtype=float)
    w = f"{winkel_deg(R):.1f}".replace(".", ",") + "°"
    p = ""
    if info and "p_vorher" in info and "p_nachher" in info:
        p = f", gitterparallel {info['p_vorher'] * 100:.0f} → {info['p_nachher'] * 100:.0f} %"
    return f"Gitter: {'automatisch' if mode == 'auto' else 'an Fläche'} ({w}{p})"


def rahmen_aus_projekt(d):
    """Projektschlüssel `grid_frame` → {"mode", "R", "face"}; fehlt er oder ist er ungültig: aus (R = I)."""
    try:
        if isinstance(d, dict) and d.get("mode") in ("auto", "face"):
            R = np.asarray(d.get("R"), dtype=float)
            if R.shape == (3, 3) and np.allclose(R @ R.T, np.eye(3), atol=1e-6):
                return {"mode": d["mode"], "R": R, "face": d.get("face")}
    except Exception:   # noqa: BLE001 – defekter Eintrag: wie "aus"
        pass
    return {"mode": "aus", "R": np.eye(3), "face": None}


def rahmen_fuer_projekt(gf):
    """{"mode", "R", "face"} → JSON-fähig (R als 3×3-Liste)."""
    R = np.eye(3) if gf is None or gf.get("R") is None else np.asarray(gf["R"], dtype=float)
    return {"mode": (gf or {}).get("mode", "aus"), "R": [[float(x) for x in r] for r in R], "face": (gf or {}).get("face")}


# ------------------------------------------------------------------ Grenzen zum Nutzer (P3E-2)
# Im Projekt stehen die Werte des Nutzers im MODELLSYSTEM (Vektoren, Punkte); intern rechnet alles im Rahmen. Die
# Umrechnung geschieht erst, wenn die Werte an Solver, Voxelnetz oder Anzeige gehen (`bc_in_rahmen`), und die Ergebnisse
# werden direkt nach dem Lösen ins Modellsystem gedreht (`ergebnis_ins_modell`).
_BC_PUNKTE = ("torque_center", "remote_point", "load_point", "hinge_point")        # Punkte (3,) → R·x
_BC_RICHTUNGEN = ("remote_moment", "hinge_axis")                                # Vektoren (3,) → R·v
_STRESS_KEYS = ("nodal_stress_xx", "nodal_stress_yy", "nodal_stress_zz",
                "nodal_stress_xy", "nodal_stress_yz", "nodal_stress_xz")
_STRAIN_KEYS = ("nodal_strain_xx", "nodal_strain_yy", "nodal_strain_zz",
                "nodal_strain_xy", "nodal_strain_yz", "nodal_strain_xz")
_WAERME_KEYS = ("nodal_heat_flux_x", "nodal_heat_flux_y", "nodal_heat_flux_z")


def ist_einheit(R):
    return R is None or np.allclose(np.asarray(R, dtype=float), np.eye(3), atol=1e-14)


def vektor_mit_luecken_in_rahmen(v, R):
    """Vektor mit möglichen None-Komponenten ("frei", vorgegebene Verschiebung) nach R·v. Freie Komponenten lassen sich
    nur umrechnen, wenn R die Achsen auf Achsen abbildet (Zeilen mit genau einem Eintrag ±1); sonst ValueError."""
    R = np.asarray(R, dtype=float)
    if all(c is not None for c in v):
        return [float(x) for x in R @ np.asarray(v, dtype=float)]
    out = []
    for i in range(3):
        j = int(np.argmax(np.abs(R[i])))
        if abs(abs(R[i, j]) - 1.0) > 1e-9:
            raise ValueError("Eine vorgegebene Verschiebung mit freien Komponenten lässt sich bei schräg zum CAD "
                             "ausgerichtetem Gitter nicht umrechnen. Bitte alle drei Komponenten angeben oder das "
                             "Gitter auf „wie CAD“ stellen.")
        out.append(None if v[j] is None else float(R[i, j]) * float(v[j]))
    return out


def bc_in_rahmen(bc, R):
    """Randbedingung (Werte im Modellsystem) → Kopie mit Werten im Rahmen für Solver und Anzeige. Bei R = I dasselbe
    Objekt. Umgerechnet werden: Vektorwert, Drehmomentmittelpunkt, Fernpunkt, Fernmoment, Lastpunkt, Lastkante."""
    if ist_einheit(R):
        return bc
    R = np.asarray(R, dtype=float)
    out = dict(bc)
    v = bc.get("value")
    if isinstance(v, (list, tuple)) and len(v) == 3:
        out["value"] = vektor_mit_luecken_in_rahmen(v, R)
    for k in _BC_PUNKTE + _BC_RICHTUNGEN:
        if bc.get(k) is not None:
            out[k] = [float(x) for x in R @ np.asarray(bc[k], dtype=float).reshape(3)]
    if bc.get("load_edge") is not None:
        out["load_edge"] = [[float(x) for x in r] for r in vek_in_rahmen(np.asarray(bc["load_edge"], dtype=float), R)]
    if bc.get("art") == "fernpunkt" or "Fernpunkt" in str(bc.get("subtype") or ""):
        # RP1: die sechs Freiheitsgrade des Fernpunkts beziehen sich auf die Modellachsen – im Rahmen sind das R·e_i
        out["rp_basis"] = [[float(x) for x in r] for r in R]
    return out


def bcs_in_rahmen(bcs, R):
    return list(bcs) if ist_einheit(R) else [bc_in_rahmen(b, R) for b in bcs]


def schwerkraft_in_rahmen(g, R):
    return [float(x) for x in vek_in_rahmen(np.asarray(g, dtype=float), R)]


def dehnung_ins_modell(e6, R):
    """Dehnungstensor mit technischer Gleitung in den Spalten 3…5 (wie der Solver) → Modellsystem, gleiche Form."""
    e = np.array(e6, dtype=np.float64, copy=True)
    e[..., 3:] *= 0.5
    m = tensor_ins_modell(e, R)
    m[..., 3:] *= 2.0
    return m


def ergebnis_ins_modell(results, R):
    """Ergebnis des Solvers (Rahmen) direkt nach dem Lösen ins Modellsystem drehen (in place, einmal je Ergebnis).

    Gedreht werden: Verschiebung, Spannungs-/Dehnungskomponenten xx…xz, Lagerreaktionen (Kraft, Moment, Mittelpunkt),
    aufgebrachte Last/Moment, Knotenkräfte, starre Kopplungen. Invariante Felder (σ_vM, Hauptwerte, GDH,
    Fehlerschätzer) bleiben. Für Anzeige und Auswertung im Rahmen bleiben die Originale erhalten:
    results["displacements_frame"] (verformte Anzeige) und results["_rahmen"] (Knotenkräfte, Spannungskomponenten,
    Zellspannungen; `ergebnis_im_rahmen`). results["grid_R"] = R. Zellspannungen stress_xx/yy/zz haben keine
    Schubanteile und lassen sich nicht drehen – sie entfallen bei R ≠ I."""
    if results is None or "grid_R" in results:
        return results
    R = np.asarray(R if R is not None else np.eye(3), dtype=float)
    results["grid_R"] = R.copy()
    if ist_einheit(R):
        return results
    rahmen = {}

    def put(key, new):
        rahmen[key] = results[key]
        results[key] = new

    u = results.get("displacements")
    if u is not None:
        ua = np.asarray(u)
        results["displacements_frame"] = u
        results["displacements"] = vek_ins_modell(ua.reshape(-1, 3), R).astype(ua.dtype).reshape(ua.shape)
    nf = results.get("nodal_forces")
    if nf is not None:
        a = np.asarray(nf)
        put("nodal_forces", vek_ins_modell(a.reshape(-1, 3), R).astype(a.dtype).reshape(a.shape))
    if all(k in results for k in _STRESS_KEYS):
        old = np.stack([np.asarray(results[k], dtype=np.float64) for k in _STRESS_KEYS], axis=1)
        new = tensor_ins_modell(old, R)
        for i, k in enumerate(_STRESS_KEYS):
            dt = np.asarray(results[k]).dtype
            put(k, np.ascontiguousarray(new[:, i]).astype(dt))
    if all(k in results for k in _STRAIN_KEYS):
        old = np.stack([np.asarray(results[k], dtype=np.float64) for k in _STRAIN_KEYS], axis=1)
        new = dehnung_ins_modell(old, R)
        for i, k in enumerate(_STRAIN_KEYS):
            dt = np.asarray(results[k]).dtype
            put(k, np.ascontiguousarray(new[:, i]).astype(dt))
    if all(k in results for k in _WAERME_KEYS):           # TR1: Wärmestromdichte X/Y/Z ist ein Vektor
        old = np.stack([np.asarray(results[k], dtype=np.float64) for k in _WAERME_KEYS], axis=1)
        new = vek_ins_modell(old, R)
        for i, k in enumerate(_WAERME_KEYS):
            put(k, np.ascontiguousarray(new[:, i]))
    for k in ("stress_xx", "stress_yy", "stress_zz"):
        if k in results:
            rahmen[k] = results.pop(k)
    recs = results.get("support_reactions")
    if recs:
        rahmen["support_reactions"] = recs
        new = []
        for r in recs:
            r2 = dict(r)
            for k in ("force", "moment", "center"):
                if r.get(k) is not None:
                    r2[k] = vek_ins_modell(np.asarray(r[k], dtype=float).reshape(3), R)
            new.append(r2)
        results["support_reactions"] = new
    for k in ("applied_load", "applied_moment", "weg_kraft"):
        if results.get(k) is not None:
            results[k] = vek_ins_modell(np.asarray(results[k], dtype=float).reshape(3), R)
    if results.get("weg_kraefte"):                    # R11 (OP1): Kraft je Wegvorgabe
        results["weg_kraefte"] = [dict(d, force=[float(x) for x in vek_ins_modell(np.asarray(d["force"], dtype=float).reshape(3), R)])
                                  for d in results["weg_kraefte"]]
    rg = results.get("rigid_couplings")
    if rg:
        rahmen["rigid_couplings"] = rg
        results["rigid_couplings"] = [
            {k: ([float(x) for x in vek_ins_modell(np.asarray(v, dtype=float).reshape(3), R)] if k in ("point", "U", "theta")
                 else v) for k, v in d.items()} for d in rg]
    results["_rahmen"] = rahmen
    return results


def ergebnis_im_rahmen(results):
    """Flache Kopie des Ergebnisses mit den Originalen im Rahmen (Schnittkräfte, Hauptrichtungen u. a., die mit der
    Geometrie im Rahmen rechnen). Ohne Drehung (R = I) dasselbe Objekt."""
    if results is None or "_rahmen" not in results:
        return results
    out = dict(results)
    out.update(results["_rahmen"])
    if "displacements_frame" in results:
        out["displacements"] = results["displacements_frame"]
    return out


def schnittkraefte_ins_modell(sf, R):
    """Ergebnis von `section_forces` (Rahmen) → Modellsystem (Vektoren, Schwerpunkt, Normale, Bezugspunkt). Skalare
    N, Q, M_t, M_b sind invariant. Kopie; bei R = I dasselbe Objekt."""
    if sf is None or ist_einheit(R):
        return sf
    out = dict(sf)
    for k in ("centroid", "ref_point", "normal", "F", "M", "Q_vec", "F_stress", "M_stress", "M_b_vec"):
        if sf.get(k) is not None:
            out[k] = vek_ins_modell(np.asarray(sf[k], dtype=float).reshape(3), R)
    return out


def felder_ins_modell(disp, stress6=None, strain6=None, R=None):
    """Für Schnappschüsse und Vergleich: Komponentenfelder eines Knotenfelds im Rahmen → Modellsystem.
    disp (n, 3), stress6/strain6 (n, 6, Schub als technische Gleitung). Rückgabe (disp_m, stress_m, strain_m)."""
    if ist_einheit(R):
        return disp, stress6, strain6
    d = vek_ins_modell(np.asarray(disp, dtype=float).reshape(-1, 3), R) if disp is not None else None
    s = tensor_ins_modell(np.asarray(stress6, dtype=float), R) if stress6 is not None else None
    e = dehnung_ins_modell(np.asarray(strain6, dtype=float), R) if strain6 is not None else None
    return d, s, e
