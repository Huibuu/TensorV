"""Modellfehler erkennen und in Worten erklären (PM1): das Programm rechnet nicht um einen Fehler im Modell
herum, sondern meldet ihn vor der Rechnung – in Rapid und Exact gleich – und bietet einen Handgriff an.

Reine Python-/numpy-/OCP-Funktionen ohne Qt (Prüfliste in fenster/pruefliste.py, Tests in tests/test_pm1.py):

* getrennte_flaechen / achse_fehlt: Gelenk (Fernpunkt um die Achse der Fläche) auf mehreren getrennten Bohrungen, die
  zusammen keinen Zylinder um eine gemeinsame Achse bilden (Prüfbaugruppe P1: vier Schraubenlöcher) – Rapid rechnete still ein
  Kugelgelenk, Exact brach ab.
* ueberschneidungen: zwei Bauteile durchdringen sich (Prüfbaugruppe P2/P3: Zapfen ohne Aussparung) mit Volumen und Ort.
* lastsumme: Summe der äußeren Kräfte und Momente (Prüfbaugruppe P5: 20 Nm Restmoment aus versetzter Presskraft).
"""
import numpy as np

TOL_UEBERSCHNEIDUNG_REL = 1e-6      # gemeinsames Volumen kleiner als dieser Anteil des kleineren Bauteils = Rundung
TOL_UEBERSCHNEIDUNG_ABS = 1e-3      # mm³
VERDACHT_ANTEIL = 0.5               # GW2: Schnittmenge ab diesem Anteil des kleineren Bauteils wird gegengeprüft
GEGENPROBE_PUNKTE = 200             # Stichpunkte der Gegenprobe (Spindel/Mutter: ≈ 0,1 s je Punkt im kleineren Bauteil)
GEGENPROBE_MIN_ERWARTET = 20        # so viele Treffer müssen bei echtem Volumen zu erwarten sein, sonst keine Entscheidung


# ---------------------------------------------------------------------------------------- Gelenk auf getrennten Flächen
def getrennte_flaechen(face_mesh):
    """Anzahl der getrennten Flächenstücke (zusammenhängende Teile) eines Flächennetzes."""
    import pyvista as pv
    fm = face_mesh if isinstance(face_mesh, pv.PolyData) else face_mesh.extract_surface()
    if not fm.n_cells:
        return 0
    try:
        ids = np.asarray(fm.connectivity(extraction_mode="all").cell_data["RegionId"])
        return int(len(np.unique(ids)))
    except Exception:                                    # noqa: BLE001 – ältere PyVista-Versionen: ein Stück annehmen
        return 1


def achse_fehlt(face_mesh):
    """Bilden die Dreiecke des Flächennetzes zusammen einen Zylinder um EINE Achse? Rückgabe (Abweichung, Stückzahl).
    Achse = Richtung, zu der die Normalen am wenigsten gehören (kleinster Eigenwert von Σ n·nᵀ), Punkt = Schnitt der
    Normalengeraden im Sinne der kleinsten Quadrate; Maß wie der Rechenkern (bc_arten.zylinder_abweichung, Grenze
    ZYLINDER_STREUUNG_MAX)."""
    import pyvista as pv
    from src.bc_arten import zylinder_abweichung
    fm = face_mesh if isinstance(face_mesh, pv.PolyData) else face_mesh.extract_surface()
    fm = fm.triangulate()
    if not fm.n_cells:
        return float("inf"), 0
    g = fm.compute_cell_sizes(length=False, area=True, volume=False)
    fl = np.asarray(g.cell_data["Area"], dtype=np.float64)
    p = np.asarray(fm.points, dtype=np.float64)[fm.faces.reshape(-1, 4)[:, 1:]]
    c = p.mean(axis=1)
    cr = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    ok = fl > 0
    c, n, fl = c[ok], cr[ok] / np.linalg.norm(cr[ok], axis=1)[:, None], fl[ok]
    if not len(fl):
        return float("inf"), 0
    M = (n * fl[:, None]).T @ n
    w, V = np.linalg.eigh(M)
    achse = V[:, 0]
    A = np.zeros((3, 3))
    b = np.zeros(3)
    for ni, ci, fi in zip(n, c, fl):
        P = np.eye(3) - np.outer(ni, ni)
        A += fi * P
        b += fi * (P @ ci)
    x0 = np.linalg.lstsq(A, b, rcond=None)[0]
    abw, _r = zylinder_abweichung(c, n, x0, achse, fl)
    return float(abw), getrennte_flaechen(fm)


def gelenk_ohne_achse(bc):
    """Hat das Lager/der Fernpunkt keine ausdrückliche Achse (soll sie aus der Fläche bestimmen)? Betrifft Gelenk Achse
    (alt), Fernpunkt mit Achse aus der Zylinderfläche."""
    from src.bc_arten import ACHSE_AUS_ZYLINDER, Art, art_von_bc
    try:
        art = art_von_bc(bc)
    except ValueError:
        return False
    if art == Art.GELENK_ACHSE:
        return not bc.get("hinge_axis")
    if art == Art.FERNPUNKT:
        return bc.get("rp_achse_aus") == ACHSE_AUS_ZYLINDER and bc.get("rp_achsen") is None
    return False


# ---------------------------------------------------------------------------------------------- Überschneidung
# EX2 (N173): Zahnradpaar S0 (Zähne berühren sich auf der Eingriffslinie): gemeinsames Volumen 0,0068 mm³ – über der
# Rundungsgrenze (10⁻³ mm³), aber nur etwa 2 µm dick; die Prüfliste meldete „überschneiden sich … Fehler im Modell“, Exact
# rechnete richtig. Mittlere Dicke = 2·V / Oberfläche der Schnittmenge; dünner als TOL_UEBERSCHNEIDUNG_DICKE = Berührung.
TOL_UEBERSCHNEIDUNG_DICKE = 0.01     # mm


def _dicke(s, v):
    """Mittlere Dicke (mm) einer Schnittmenge s mit Volumen v: 2·V / Oberfläche (dünne Scheibe: Dicke); inf ohne Fläche."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    try:
        p = GProp_GProps()
        BRepGProp.SurfaceProperties_s(s, p)
        a = abs(float(p.Mass()))
    except Exception:                                    # noqa: BLE001
        return float("inf")
    return 2.0 * v / a if a > 0 else float("inf")


def _gegenprobe_leer(fa, fb, schnitt, v, a_kleiner):
    """GW2: Zweite, unabhängige Prüfung einer verdächtig großen Schnittmenge (≥ VERDACHT_ANTEIL des kleineren Bauteils).
    Nach dem STEP-Import lieferte OpenCASCADE für Spindel und Mutter (Gewindezahn als Schraubensweep) als Schnittmenge die
    ganze Mutter (6 423 mm³), tatsächlich 0. Stichpunkte im Hüllquader der Schnittmenge: Punkt im kleineren Bauteil UND im
    anderen? Erwartet bei echtem Volumen v: n·v/V_Quader Treffer. Rückgabe True (= leer, Fehlalarm), wenn mindestens
    GEGENPROBE_MIN_ERWARTET Treffer zu erwarten sind, aber weniger als 10 % davon kommen; sonst False (Meldung bleibt,
    auch wenn die Probe nichts entscheiden kann)."""
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.TopAbs import TopAbs_IN
        from OCP.gp import gp_Pnt
        b = Bnd_Box()
        BRepBndLib.Add_s(schnitt, b)
        lo, hi = b.CornerMin(), b.CornerMax()
        lo, hi = np.array([lo.X(), lo.Y(), lo.Z()]), np.array([hi.X(), hi.Y(), hi.Z()])
        v_box = float(np.prod(np.maximum(hi - lo, 0.0)))
        if v_box <= 0.0:
            return False
        erwartet = GEGENPROBE_PUNKTE * min(1.0, v / v_box)
        if erwartet < GEGENPROBE_MIN_ERWARTET:
            return False
        klein, gross = (fa, fb) if a_kleiner else (fb, fa)
        ck, cg = BRepClass3d_SolidClassifier(klein), BRepClass3d_SolidClassifier(gross)
        pk = lo + np.random.default_rng(20261119).random((GEGENPROBE_PUNKTE, 3)) * (hi - lo)
        treffer = 0
        for x in pk:
            q = gp_Pnt(*map(float, x))
            ck.Perform(q, 1e-7)
            if ck.State() != TopAbs_IN:
                continue
            cg.Perform(q, 1e-7)
            treffer += cg.State() == TopAbs_IN
        return treffer < 0.1 * erwartet
    except Exception:                                    # noqa: BLE001 – im Zweifel bleibt die Meldung
        return False


def _geteilt(form):
    """Kopie mit geteilten geschlossenen Flächen: zwei deckungsgleiche geschlossene Zylinderflächen (Zapfen in passender
    Bohrung) bringen die Booleschen Operationen von OpenCASCADE durcheinander (gemeinsames Volumen mit falschem Vorzeichen)."""
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
    d = ShapeUpgrade_ShapeDivideClosed(form)
    d.SetNbSplitPoints(1)
    d.Perform()
    return d.Result()


def ueberschneidungen(formen, cache=None):
    """Paare sich durchdringender Bauteile. formen: Liste der OCP-Formen (Index = Bauteil). Rückgabe Liste
    {a, b, volumen (mm³), ort (x, y, z)} der Paare mit gemeinsamem Volumen über der Rundung. cache: dict, damit dieselbe
    Form nicht erneut geteilt wird."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    cache = {} if cache is None else cache
    boxen, geteilt, vol = [], {}, []
    for f in formen:
        b = Bnd_Box()
        BRepBndLib.Add_s(f, b)
        boxen.append(b)
        p = GProp_GProps()
        BRepGProp.VolumeProperties_s(f, p)
        vol.append(abs(float(p.Mass())))
    out = []
    for i in range(len(formen)):
        for j in range(i + 1, len(formen)):
            if boxen[i].IsOut(boxen[j]):
                continue
            for k in (i, j):
                if k not in geteilt:
                    geteilt[k] = cache.setdefault(id(formen[k]), (formen[k], _geteilt(formen[k])))[1]
            try:
                c = BRepAlgoAPI_Common(geteilt[i], geteilt[j])
                s = c.Shape()
                p = GProp_GProps()
                BRepGProp.VolumeProperties_s(s, p)
                v = abs(float(p.Mass()))
            except Exception:                            # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
                continue
            if v > max(TOL_UEBERSCHNEIDUNG_ABS, TOL_UEBERSCHNEIDUNG_REL * min(vol[i], vol[j])):
                if v >= VERDACHT_ANTEIL * min(vol[i], vol[j]) and _gegenprobe_leer(formen[i], formen[j], s, v,
                                                                                vol[i] <= vol[j]):
                    continue                             # GW2: Rechenfehler des Geometriekerns, keine Überschneidung
                if _dicke(s, v) < TOL_UEBERSCHNEIDUNG_DICKE:
                    continue                             # EX2 (N173): Berührung (Zahnflanken), keine Überschneidung
                m = p.CentreOfMass()
                out.append({"a": i, "b": j, "volumen": v, "ort": (m.X(), m.Y(), m.Z())})
    return out


# ------------------------------------------------------------------------------------------------ Große Drehung (GW2)
RAPID_DREHUNG_MAX = np.radians(5.0)      # Rapid rechnet linear: Drehung als θ×r, Fehler ≈ r·θ²/2 (10°, r = 8 mm: 0,12 mm)
EXACT_SCHRITT_DREHUNG_MAX = np.radians(170.0)   # Exact: Drehvektor je Lastschritt unter 180° (sonst mehrdeutig)


def _z(x, fmt):
    """Zahl mit Dezimalkomma (Meldungstexte)."""
    return format(float(x), fmt).replace(".", ",")


def grosse_drehungen(bcs, exact, grosse_verformung, radien=None):
    """GW2: vorgegebene Drehungen am Fernpunkt prüfen. Rapid (linear) rechnet nur kleine Drehungen richtig; Exact braucht
    „große Verformungen“ und je Lastschritt einen Zuwachs unter 180°. radien: {bc-Schlüssel: Abstand der Fläche von der
    Drehachse (mm)} für die Fehlerangabe. Rückgabe [{stufe, text, key}] (leer = in Ordnung)."""
    from src.bc_arten import fernpunkt_mit_wert, fernpunkt_sperre, schritt_faktor, schrittzahl, SchrittFehler
    aktiv = [b for b in bcs if b.get("active", True)]
    try:
        n = schrittzahl([b for b in aktiv if b.get("type") != "support" or fernpunkt_mit_wert(b)])
    except SchrittFehler:
        n = 1
    out = []
    for bc in aktiv:
        if not fernpunkt_mit_wert(bc):
            continue
        _g, w = fernpunkt_sperre(bc)
        th = np.asarray(w[3:6], dtype=np.float64)
        if not np.any(th):
            continue
        fak = [schritt_faktor(bc, k, n) if n > 1 else 1.0 for k in range(1, n + 1)]
        theta_max = max(abs(f) for f in fak) * float(np.linalg.norm(th))
        zuwachs = max(abs(f - f0) for f, f0 in zip(fak, [0.0] + fak[:-1])) * float(np.linalg.norm(th))
        name = bc.get("display") or "Fernpunkt"
        grad = float(np.degrees(theta_max))
        r = (radien or {}).get(bc.get("key"))
        if not exact:
            if theta_max > RAPID_DREHUNG_MAX:
                fehler = (f" Am Rand der Fläche (r ≈ {_z(r, '.1f')} mm) beträgt der Fehler der Bewegung etwa "
                          f"{_z(r * theta_max ** 2 / 2, '.2g')} mm." if r else "")
                out.append(dict(stufe="warnung", key=bc.get("key"), text=(
                    f"„{name}“ dreht um {_z(grad, '.3g')}°. Rapid rechnet linear und gibt nur kleine Drehungen (bis etwa 5°) richtig "
                    f"wieder – größere Drehungen werden als gerade Verschiebung gerechnet (Bauteil wird größer statt gedreht)."
                    f"{fehler} Für große Drehungen Exact mit „große Verformungen“ verwenden.")))
            continue
        if not grosse_verformung and theta_max > RAPID_DREHUNG_MAX:
            out.append(dict(stufe="warnung", key=bc.get("key"), text=(
                f"„{name}“ dreht um {_z(grad, '.3g')}°, „große Verformungen“ ist aus. Ohne große Verformungen rechnet Exact die "
                "Drehung als kleine Drehung (ungenau ab etwa 5°). In den Exact-Einstellungen „große Verformungen“ einschalten.")))
        if zuwachs > EXACT_SCHRITT_DREHUNG_MAX:
            k_min = int(np.ceil(theta_max / EXACT_SCHRITT_DREHUNG_MAX))
            out.append(dict(stufe="fehler", key=bc.get("key"), text=(
                f"„{name}“ dreht in einem Lastschritt um {_z(np.degrees(zuwachs), '.3g')}°. Exact kann je Lastschritt höchstens "
                f"170° Drehung vorgeben (sonst ist die Drehrichtung mehrdeutig). Die Drehung auf mindestens {k_min} "
                "Lastschritte verteilen (Lastschritte → Zeile wählen → „Gleichmäßig k/n“).")))
    return out


# ------------------------------------------------------------------------------------------------------- Lastsumme
def lastsumme(bcs):
    """Summe der äußeren Kräfte und Momente aller aktiven Lasten, die sich ohne Rechnung bestimmen lassen (Kraft Normal,
    Kraft Vektor, Druck, Drehmoment Vektor; Normalkraft und Druck wirken gegen die Außennormale wie im Rechenkern).
    Rückgabe dict(kraft (N), moment (Nm um `bezug`), bezug (mm), nicht_erfasst [Anzeigen]) oder None ohne Last.
    Bezug = Mittelpunkt der Angriffspunkte (bei Kraftsumme 0 hängt das Moment nicht vom Bezug ab)."""
    from src.bc_arten import Art, art_von_bc
    lasten, nicht = [], []
    for b in bcs:
        if b.get("type") != "force" or not b.get("active", True):
            continue
        try:
            art = art_von_bc(b)
        except ValueError:
            continue
        v = b.get("value")
        F, M = np.zeros(3), np.zeros(3)
        try:
            if art == Art.KRAFT_VEKTOR and isinstance(v, (list, tuple)):
                F = np.array([float(c or 0.0) for c in v])
            elif art in (Art.KRAFT_NORMAL, Art.DRUCK) and not isinstance(v, (list, tuple)):
                f = (b.get("faces") or [None])[0]
                n = f.normal_at(f.center())
                betrag = float(v) * (float(b.get("flaeche_voll") or f.area) if art == Art.DRUCK else 1.0)
                F = -betrag * np.array([n.X, n.Y, n.Z])
            elif art == Art.MOMENT and isinstance(v, (list, tuple)):
                M = np.array([float(c or 0.0) for c in v]) * 1000.0        # Nm → N·mm
            else:
                nicht.append(str(b.get("display") or b.get("subtype") or art))
                continue
        except (TypeError, ValueError, AttributeError):
            nicht.append(str(b.get("display") or b.get("subtype") or art))
            continue
        p = b.get("torque_center")
        lasten.append((F, M, None if p is None else np.asarray(p, dtype=float)))
    if not lasten:
        return None
    pts = [p for _, _, p in lasten if p is not None]
    bezug = np.mean(pts, axis=0) if pts else np.zeros(3)
    F_ges = sum(F for F, _, _ in lasten)
    M_ges = np.zeros(3)
    versatz = np.zeros(3)                                       # nur der Teil aus versetzten Kraftlinien (nicht aus gesetzten Drehmomenten)
    for F, M, p in lasten:
        M_ges += M
        if p is not None:
            versatz += np.cross(p - bezug, F)
    M_ges += versatz
    return {"kraft": F_ges, "moment": M_ges / 1000.0, "bezug": bezug, "nicht_erfasst": nicht,
            "versatz": versatz / 1000.0, "kraft_betrag": float(sum(np.linalg.norm(F) for F, _, _ in lasten))}
