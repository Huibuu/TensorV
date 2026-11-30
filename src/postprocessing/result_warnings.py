"""
Hinweise und Warnungen zum Ergebnis (Ausbauplan 1.3, 1.4, 1.6 – dokumentation/32_warnungen.md).

Die Rechnung ist linear-elastisch auf einem Voxelgitter. An manchen Stellen sind die Spannungswerte deshalb keine
Festigkeitswerte, und manchmal gilt das Modell selbst nicht mehr. Dieses Modul findet solche Stellen und formuliert
Hinweise; es ändert kein Ergebnis.

  * Singularitäten (1.3): scharfe Innenkanten / zu kleine Innenradien (aus der B-Rep, geometry.singularities),
    Ränder fester Lager, Lastflächen kleiner als SMALL_LOAD_VOXEL_FACES Voxelflächen (Punktlast). Gemeldet wird eine
    Stelle nur, wenn die Von-Mises-Spannung dort mindestens REL_STRESS des Maximums erreicht oder das Maximum dort
    liegt. Zusätzlich: Maximum außerhalb aller markierten Stellen (Abstand > EXCLUDE_VOXELS Voxel).
  * Gültigkeit (1.4): Streckgrenze Re je Werkstoff (optional) überschritten; Verschiebung > LARGE_DISP der
    Bauteilgröße (geometrisch nichtlinear).
  * Kontakt (1.6): Kontaktzone schmaler als CONTACT_MIN_VOXELS Voxel (Kontaktdruck-Spitze ungenau).
  * Grob aufgelöste konkave Radien (v3.7.1): Kerbspitze unterschätzt; ab v4.2.8 mit Radius und Lage im Hinweis, damit
    der Submodell-Dialog Kasten und Auflösung vorschlagen kann (MainWindow._submodel_proposal).
  * Schräges gekrümmtes Lager (v3.10.0): gekrümmte Lagerfläche (Zylinder, Kegel, Freiform), deren Achse schräg zum
    Voxelgitter liegt – die Spannungen an der Einspannung sind dort ungenauer (Validierung H4 −9 %, T09 gerade −2,6 %).
  * Stabilisierung (Roadmap A4): Bauteile ohne eigenes Lager werden mit schwachen Federn gehalten; tragen die Federn
    mehr als STAB_REL der Last, ist das Bauteil nicht ausreichend gehalten (Ergebnis verfälscht).

Jeder Hinweis: dict(kind, level "warnung"|"hinweis", title, text, lines [(k,3) …], points (k,3)).
"""
import numpy as np

from src import units as UN               # F16: Anzeige im gewählten Einheitensystem (intern mm, N, MPa)
from src.bc_arten import Art, LAGER_FEST, LAGER_GELENK, art_von_bc   # A2/M1: Lastarten über die Kennung

REL_STRESS = 0.5             # Stelle zählt, wenn σ_vM dort >= REL_STRESS · σ_vM,max
NEAR_FEATURE_VOXELS = 1.5    # Spannung einer Stelle: Maximum der Flächenpunkte in diesem Abstand
NEAR_MAX_VOXELS = 3.0        # Maximum "liegt an" einer Stelle, wenn näher (Spitze sitzt auf dem Gitter 2–3 Voxel daneben)
EXCLUDE_VOXELS = 3.0         # für das Maximum ohne Singularitäten ausgeblendeter Abstand (= NEAR_MAX_VOXELS)
SMALL_LOAD_VOXEL_FACES = 4.0 # Lastfläche < 4 Voxelflächen -> Punktlast
LARGE_DISP = 0.05            # Verschiebung > 5 % der Bauteilgröße -> große Verformung
CONTACT_MIN_VOXELS = 10.0    # Kontaktzone schmaler als 10 Voxel -> Spitzendruck ungenau
STAB_REL = 1e-3              # Summe der Stabilisierungs-Federkräfte > 0,1 % der Last -> Hinweis
LOAD_SPREAD_TEXT = "2,5 Voxeln (solver.LOAD_SPREAD_VOXELS)"
try:
    from src.geometry.singularities import COARSE_RADIUS_VOXELS
except ImportError:
    from geometry.singularities import COARSE_RADIUS_VOXELS
COARSE_RADIUS_TEXT = "Validierung: 4 Voxel −12 %, ab 8 Voxeln ±2 %"
SUBMODEL_TEXT = ("Submodell um die Stelle (Knopf „Submodell“, Kasten und Auflösung werden aus Radius und Lage "
                 "vorgeschlagen; Validierung H3: Gesamtmodell −11,7 %, Submodell mit 16 Voxeln über den Radius ±5 %, in 2 s).")

VM = "Spannung Von-Mises (MPa)"


def _art(bc):
    """Kennung der Randbedingung (A2/M1, bc_arten.art_von_bc); unbekannter Text bzw. Kennung → None."""
    try:
        return art_von_bc(bc)
    except ValueError:
        return None


def _v(x, art, fmt):
    """Wert mit Einheit für Hinweistexte: Standardsystem unverändert (z. B. '12.3 MPa'); sonst im gewählten System
    (4 gültige Stellen, damit 0,3 GPa nicht zu 0,3 gerundet wird)."""
    from src import zahlformat as ZF                  # BF3 (N151): Dezimalkomma auch in den Warntexten
    if UN.ist_standard():
        return f"{ZF.formatiere(float(x), fmt)} {UN.einheit(art)}"
    return f"{ZF.formatiere(UN.anzeige(float(x), art), '.4g')} {UN.einheit(art)}"


def _support_edge_art(bc):
    """
    Lagerart → (Bezeichnung, nur nicht rechtwinklige Ränder) oder None (kein Lagerrand-Hinweis).
    Fest/Scharnier/Gelenk sperren alle Verschiebungen der Fläche: der ganze Rand ist eine Singularität. Gleit-/Symmetrie-
    lager sperren nur die Normalrichtung und das Zylinderlager (radial/tangential/axial wählbar) bei nur einer gesperrten
    Richtung ebenso: dort springt nur diese Komponente, und rechtwinklige Ränder (Symmetrieebene, die Fläche setzt
    sich gespiegelt fort) sind keine Singularität – gemeldet werden nur Ränder mit schräger Nachbarfläche.
    Elastisch gebettete Lager haben keinen Sprung.
    """
    art = _art(bc)
    if art in LAGER_FEST:                       # Fest, Scharnier: alle Verschiebungen gesperrt
        return "festen Lagers", False
    if art == Art.FERNPUNKT:                    # RP1: Fläche starr gekoppelt, Rand wie bei einer starren Fläche
        return "Fernpunkt-Lagers", False
    if art in LAGER_GELENK:                     # Gelenk Punkt/Achse: Fläche starr gekoppelt, Translation gesperrt
        return "Gelenklagers", False
    if art == Art.GLEITEND:
        return "Gleitlagers", True
    if art == Art.ZYLINDER:
        lock = bc.get("cyl_lock")
        n_lock = 2 if lock is None else len(lock)            # Standard sperrt radial und tangential
        return "Zylinderlagers", n_lock < 2
    return None


def _support_lines_brep(bc, part_shapes, h):
    """Lagerrand aus der B-Rep (Nachbarflächen bekannt); [] ohne Form oder Flächen."""
    try:
        from src.geometry.singularities import support_edge_lines
    except ImportError:
        from geometry.singularities import support_edge_lines
    entries = bc.get("face_entries") or [{"face": f, "part_idx": bc.get("part_idx", 0)} for f in bc.get("faces", [])]
    lines = []
    for pi in sorted({int(e.get("part_idx") or 0) for e in entries}):
        shp = part_shapes[pi] if pi < len(part_shapes) else None
        faces = [e["face"] for e in entries if int(e.get("part_idx") or 0) == pi]
        if shp is None or not faces:
            continue
        try:
            lines += support_edge_lines(shp, faces, h, skip_perpendicular=True)
        except Exception as e:                           # noqa: BLE001 – Hinweise dürfen die Auswertung nie stoppen
            print(f"Hinweis: Lagerrand nicht bestimmbar ({e})")
    return _densify(lines, 0.5 * h) if lines else []


def _tree(points):
    from scipy.spatial import cKDTree
    return cKDTree(np.asarray(points, dtype=np.float64))


def _boundary_lines(mesh):
    """Randlinien eines (zusammengesetzten) Flächennetzes als Liste von Punktfolgen."""
    import pyvista as pv
    m = mesh.clean(tolerance=1e-6) if isinstance(mesh, pv.PolyData) else mesh.extract_surface().clean()
    edges = m.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False,
                                    non_manifold_edges=False)
    if edges.n_cells == 0:
        return []
    pts = np.asarray(edges.points)
    segs = edges.lines.reshape(-1, 3)[:, 1:]
    return [pts[s] for s in segs]                      # einzelne Segmente reichen für Marker und Abstandssuche


def _densify(lines, step):
    """Polylinien/Segmente so unterteilen, dass benachbarte Punkte höchstens `step` auseinander liegen."""
    out = []
    for L in lines:
        L = np.asarray(L, dtype=np.float64)
        pts = [L[0]]
        for a, b in zip(L[:-1], L[1:]):
            n = int(np.ceil(np.linalg.norm(b - a) / max(step, 1e-9)))
            for k in range(1, n + 1):
                pts.append(a + (b - a) * k / n)
        out.append(np.asarray(pts))
    return out


def _bc_label(bc):
    return bc.get("display") or bc.get("subtype") or bc.get("type", "")


def _near_points(P, pts_list, r):
    """
    Für jeden Flächenpunkt die nächste Kandidatenstelle (Index in pts_list) im Abstand <= r, sonst -1.
    Suchbaum über die (wenigen) Kandidatenpunkte statt über alle Flächenpunkte; vorher Vorauswahl der Flächenpunkte
    über den erweiterten Hüllquader der Kandidaten (Messhalterung 1,4 Mio. Flächenpunkte: Baum über alle 0,6 s gespart).
    Liegt ein Flächenpunkt bei zwei Stellen, zählt er für die nähere.
    """
    owner = np.full(len(P), -1, dtype=np.int64)
    if not pts_list:
        return owner
    C = np.vstack(pts_list)
    lab = np.concatenate([np.full(len(x), i, dtype=np.int64) for i, x in enumerate(pts_list)])
    lo, hi = C.min(axis=0) - r, C.max(axis=0) + r
    sel = np.flatnonzero(np.all((P >= lo) & (P <= hi), axis=1))
    if len(sel):
        d, j = _tree(C).query(P[sel], distance_upper_bound=r)
        ok = np.isfinite(d)
        owner[sel[ok]] = lab[j[ok]]
    return owner


def collect_warnings(part_shapes, part_names, part_materials, bcs, h, points, vm, disp, part_of_point=None,
                     contact=None, features=None, stabilization=None, s1=None):
    """
    part_shapes: CAD-Formen je Bauteil (build123d/TopoDS, None erlaubt); part_names: Namen; part_materials: Werkstoff-
    Dict je Bauteil (optional "Re" in MPa); bcs: MainWindow.bcs; h: Voxelkante [mm]; points/vm/disp: unverformte
    Ergebnisfläche (Punkte, Von-Mises, Verschiebungsvektor); part_of_point: Bauteil je Punkt (Baugruppe);
    contact: computed_results["contact"]; features: bereits berechnete concave_features je Bauteil (Zwischenspeicher);
    stabilization: computed_results["stabilization"] (None oder {force, reference, parts}).
    s1: größte Hauptspannung je Punkt (wie vm); spröde Werkstoffe (sprod, Rm) werden damit gegen Rm geprüft (ab v4.2.28).
    Rückgabe: (Hinweise, features).
    """
    h = float(h)
    P = np.asarray(points, dtype=np.float64)
    vm = np.asarray(vm, dtype=np.float64)
    U = np.asarray(disp, dtype=np.float64).reshape(len(P), -1) if disp is not None else None
    part = (np.zeros(len(P), dtype=np.int64) if part_of_point is None
            else np.asarray(part_of_point).astype(np.int64))
    n_parts = max(len(part_shapes), int(part.max(initial=0)) + 1)
    out = []
    if len(P) == 0 or not np.isfinite(vm).any():
        return out, features
    i_max = int(np.nanargmax(vm))
    vm_max, p_max = float(vm[i_max]), P[i_max]

    # ------------------------------------------------------------------ Kandidaten für Singularitäten
    if features is None:
        features = []
        try:
            from src.geometry.singularities import concave_features
        except ImportError:
            from geometry.singularities import concave_features
        for shp in part_shapes:
            try:
                features.append(concave_features(shp, h, coarse=True) if shp is not None else [])
            except Exception as e:                       # noqa: BLE001 – Hinweise dürfen die Auswertung nie stoppen
                print(f"Hinweis: Kantenanalyse nicht möglich ({e})")
                features.append([])
    cands = []      # (art, titel, Linien, Bauteil oder None, Zusatz)
    coarse = []     # grob aufgelöste Radien (keine Singularität): (titel, Punkte, Bauteil, Radius)
    for pi, feats in enumerate(features):
        name = part_names[pi] if pi < len(part_names) else f"Bauteil {pi + 1}"
        for f in feats:
            if f["kind"] == "radius_grob":
                coarse.append((f"Innenradius {_v(f['radius'], 'L', '.2f')} = {f['radius'] / h:.1f} Voxel – {name}",
                               f["points"], pi, f["radius"]))
            elif f["kind"] == "innenkante":
                n_e = int(f.get("n_edges", 1))
                cands.append(("innenkante", f"Scharfe Innenkante ({f['angle_deg']:.0f}°, {_v(f['length'], 'L', '.1f')}"
                              + (f", {n_e} Kanten zu einer Linie" if n_e > 1 else "") + f") – {name}",
                              [f["points"]], pi, {}))
            else:
                cands.append(("kleiner_radius", f"Innenradius {_v(f['radius'], 'L', '.2f')} < 1 Voxel ({_v(h, 'L', '.2f')}) – {name}",
                              [f["points"]], pi, {}))
    for bc in bcs or []:
        mesh = bc.get("face_mesh")
        if mesh is None:
            continue
        art = _support_edge_art(bc) if bc.get("type") == "support" else None
        if art is not None:
            label, skip_perp = art
            if skip_perp:
                lines = _support_lines_brep(bc, part_shapes, h)
            else:
                lines = _densify(_boundary_lines(mesh), 0.5 * h)
            if lines:
                cands.append(("lagerkante", f"Rand des {label} „{_bc_label(bc)}“", lines, None, {"label": label}))
        elif bc.get("type") in ("force", "displacement") and _art(bc) != Art.SCHRAUBE:
            area = float(mesh.area)
            if area < SMALL_LOAD_VOXEL_FACES * h * h:
                cands.append(("punktlast", f"Kleine Lastfläche „{_bc_label(bc)}“", [np.asarray(mesh.points)], None,
                              {"area": area}))

    # ------------------------------------------------------------------ Bewertung an den Spannungen
    relevant = []
    owner = _near_points(P, [np.vstack(c[2]) for c in cands], NEAR_FEATURE_VOXELS * h)
    for ci, (kind, title, lines, pi, extra) in enumerate(cands):
        pts = np.vstack(lines)
        m_c = owner == ci
        s_near = float(np.nanmax(vm[m_c])) if m_c.any() and np.isfinite(vm[m_c]).any() else float("nan")
        d_max = float(np.min(np.linalg.norm(pts - p_max, axis=1)))
        at_max = d_max <= NEAR_MAX_VOXELS * h
        if kind == "punktlast" or at_max or (np.isfinite(s_near) and s_near >= REL_STRESS * vm_max):
            relevant.append((kind, title, lines, pi, s_near, at_max, extra))

    # Maximum ohne die markierten Stellen
    vm_clean = vm.copy()
    if relevant:
        near = _near_points(P, [np.vstack(r[2]) for r in relevant], EXCLUDE_VOXELS * h)
        vm_clean[near >= 0] = np.nan
    clean_ok = np.isfinite(vm_clean).any()
    vm_max_clean = float(np.nanmax(vm_clean)) if clean_ok else float("nan")
    p_max_clean = P[int(np.nanargmax(vm_clean))] if clean_ok else None

    at_max_items = [r for r in relevant if r[5]]
    if at_max_items:
        kinds = ", ".join(sorted({_KIND_TEXT[r[0]] for r in at_max_items}))
        txt = (f"Das Spannungsmaximum σ_vM = {_v(vm_max, 'S', '.1f')} liegt an einer singulären Stelle ({kinds}). Dort wächst "
               "der Rechenwert mit jeder Netzverfeinerung – er ist kein Festigkeitswert.")
        if clean_ok:
            txt += (f" Größte Spannung außerhalb der markierten Stellen (> {EXCLUDE_VOXELS:g} Voxel Abstand): "
                    f"{_v(vm_max_clean, 'S', '.1f')}.")
        out.append({"kind": "maximum_singular", "level": "warnung", "title": "Maximum an Singularität",
                    "text": txt, "lines": [], "points": np.vstack([p_max] + ([p_max_clean] if clean_ok else []))})
    for kind, title, lines, pi, s_near, at_max, extra in relevant:
        if kind == "punktlast":
            area = extra["area"]
            txt = (f"Lastfläche {_v(area, 'A', '.2f')} = {area / (h * h):.1f} Voxelflächen (< {SMALL_LOAD_VOXEL_FACES:g}). Die "
                   "Last wirkt fast wie eine Punktlast: Spannungen und Verschiebungen direkt unter der Last hängen vom "
                   "Netz ab. In einigen Voxeln Abstand gilt das Ergebnis (Saint-Venant).")
        else:
            txt = (f"σ_vM in der Nähe: {_v(s_near, 'S', '.1f')}"
                   + (f" ({100 * s_near / vm_max:.0f} % des Maximums)" if vm_max > 0 else "")
                   + (" – hier liegt das Maximum" if at_max else "") + ". " + _KIND_HELP[kind])
        out.append({"kind": kind, "level": "warnung" if at_max or kind == "punktlast" else "hinweis",
                    "title": title, "text": txt, "lines": lines, "points": np.zeros((0, 3))})

    # ------------------------------------------------------------------ grob aufgelöste Radien (ab v3.7.1)
    # Keine Singularität (der Wert konvergiert), aber die Kerbspitze ist bei wenigen Voxeln über den Radius
    # unterschätzt. Gemeldet, wenn die Spannung dort mindestens REL_STRESS des Maximums erreicht; Warnung, wenn das
    # Maximum (ohne singuläre Stellen) dort liegt.
    if coarse:
        owner_c = _near_points(P, [c[1] for c in coarse], NEAR_FEATURE_VOXELS * h)
        for ci, (title, pts_c, pi, r) in enumerate(coarse):
            m_c = owner_c == ci
            s_near = float(np.nanmax(vm[m_c])) if m_c.any() and np.isfinite(vm[m_c]).any() else float("nan")
            ref = vm_max_clean if np.isfinite(vm_max_clean) else vm_max
            if not (np.isfinite(s_near) and np.isfinite(ref) and ref > 0.0 and s_near >= REL_STRESS * ref):
                continue                       # TW1: reine Wärmerechnung (Spannung überall 0) teilte durch 0 (Protokoll-Traceback)
            d_c = (float(np.min(np.linalg.norm(np.asarray(pts_c) - p_max_clean, axis=1)))
                   if p_max_clean is not None else float("inf"))
            at_c = d_c <= max(NEAR_MAX_VOXELS * h, r)
            i_c = np.flatnonzero(m_c)[int(np.nanargmax(vm[m_c]))]          # höchste Spannung am Radius
            # Abhilfe (ab v4.2.8): Submodell um die Stelle – rechnet nur einen Kasten fein (Knopf „Submodell“ schlägt
            # Kasten und Auflösung aus Radius und Lage vor, MainWindow._submodel_proposal)
            out.append({"kind": "radius_grob", "level": "warnung" if at_c else "hinweis", "title": title,
                        "text": (f"σ_vM in der Nähe: {_v(s_near, 'S', '.1f')} ({100 * s_near / ref:.0f} % des Maximums"
                                 + (", hier liegt das Maximum" if at_c else "") + f"). Der Radius ist nur {r / h:.1f} "
                                 f"Voxel groß ({COARSE_RADIUS_TEXT}). Die Spannungsspitze am Radius wird dann "
                                 "unterschätzt; für eine Festigkeitsaussage Voxel verkleinern (mindestens "
                                 f"{COARSE_RADIUS_VOXELS:g} Voxel über den Radius) oder ohne das ganze Bauteil fein zu "
                                 f"rechnen: {SUBMODEL_TEXT}"),
                        "lines": [np.asarray(pts_c)], "points": np.zeros((0, 3)),
                        "radius": float(r), "center": np.asarray(P[i_c], dtype=np.float64)})

    # ------------------------------------------------------------------ Gültigkeit (Streckgrenze, große Verformung)
    for pi in range(n_parts):
        m = part == pi
        if not m.any():
            continue
        name = part_names[pi] if pi < len(part_names) else f"Bauteil {pi + 1}"
        mat = part_materials[pi] if pi < len(part_materials) and part_materials[pi] else {}
        # Spröde Werkstoffe (N13) haben keine Streckgrenze: die Von-Mises-Prüfung gegen Re entfällt, Ampel und
        # Festigkeitsauswertung bewerten dort die größte Hauptspannung gegen Rm
        re = None if mat.get("sprod") else mat.get("Re")
        rm = mat.get("Rm") if mat.get("sprod") else None
        v_all = float(np.nanmax(vm[m])) if np.isfinite(vm[m]).any() else float("nan")
        v_cln = float(np.nanmax(vm_clean[m])) if np.isfinite(vm_clean[m]).any() else float("nan")
        # PL1 (N53): Rapid rechnet linear-elastisch – Spannungen über der Kennlinie sind hier keine Plastizität
        plast = (" Die Kennlinie (elastisch-plastisch) dieses Werkstoffs wirkt nur im Modus Exact; Rapid rechnet "
                 "linear-elastisch – für das Fließen im Modus Exact rechnen.") \
            if mat.get("verhalten") == "elastisch_plastisch" else ""
        if re:
            re = float(re)
            if np.isfinite(v_cln) and v_cln > re:
                i = np.where(m)[0][int(np.nanargmax(vm_clean[m]))]
                out.append({"kind": "streckgrenze", "level": "warnung", "title": f"Streckgrenze überschritten – {name}",
                            "text": (f"σ_vM = {_v(v_cln, 'S', '.1f')} > Re = {_v(re, 'S', '.0f')} (auch abseits singulärer Stellen). "
                                     "Der Werkstoff fließt; die linear-elastische Rechnung gilt dort nicht mehr "
                                     "(Spannungen zu hoch, Verformungen zu klein)." + plast),
                            "lines": [], "points": P[i][None, :]})
            elif np.isfinite(v_all) and v_all > re:
                out.append({"kind": "streckgrenze_singular", "level": "hinweis",
                            "title": f"Re nur an singulären Stellen überschritten – {name}",
                            "text": (f"σ_vM,max = {_v(v_all, 'S', '.1f')} > Re = {_v(re, 'S', '.0f')}, aber nur an markierten Stellen; "
                                     f"außerhalb höchstens {_v(v_cln, 'S', '.1f')}. Örtliches Fließen an Kerben ist bei zähen "
                                     "Werkstoffen meist zulässig – für eine Bewertung Radius modellieren oder "
                                     "Kerbspannungskonzept verwenden." + plast),
                            "lines": [], "points": np.zeros((0, 3))})
        if rm and s1 is not None:                       # spröde: größte Hauptspannung S1 gegen Rm (O5, ab v4.2.28)
            rm = float(rm)
            s1p = np.asarray(s1, dtype=np.float64)
            s1_clean = np.where(np.isfinite(vm_clean), s1p, np.nan)      # ohne die markierten Stellen wie bei σ_vM
            s_all = float(np.nanmax(s1p[m])) if np.isfinite(s1p[m]).any() else float("nan")
            s_cln = float(np.nanmax(s1_clean[m])) if np.isfinite(s1_clean[m]).any() else float("nan")
            if np.isfinite(s_cln) and s_cln > rm:
                i = np.where(m)[0][int(np.nanargmax(s1_clean[m]))]
                out.append({"kind": "zugfestigkeit", "level": "warnung", "title": f"Zugfestigkeit überschritten – {name}",
                            "text": (f"Größte Hauptspannung S1 = {_v(s_cln, 'S', '.1f')} > Rm = {_v(rm, 'S', '.0f')} (auch abseits "
                                     "singulärer Stellen). Spröde Werkstoffe haben keine Streckgrenze: bewertet wird S1 "
                                     "gegen Rm, nicht σ_vM gegen Re; das Bauteil bricht dort."),
                            "lines": [], "points": P[i][None, :]})
            elif np.isfinite(s_all) and s_all > rm:
                out.append({"kind": "zugfestigkeit_singular", "level": "hinweis",
                            "title": f"Rm nur an singulären Stellen überschritten – {name}",
                            "text": (f"S1,max = {_v(s_all, 'S', '.1f')} > Rm = {_v(rm, 'S', '.0f')}, aber nur an markierten Stellen; "
                                     f"außerhalb höchstens {_v(s_cln, 'S', '.1f')} (spröde Werkstoffe: S1 gegen Rm). Spitzen "
                                     "an Kerben und Lasteinleitungen sind modellbedingt – für eine Bewertung Radius "
                                     "modellieren oder fein nachrechnen."),
                            "lines": [], "points": np.zeros((0, 3))})
        if U is not None:
            mag = np.linalg.norm(U[m], axis=1) if U.shape[1] == 3 else np.abs(U[m, 0])
            if np.isfinite(mag).any():
                umax = float(np.nanmax(mag))
                size = float(np.linalg.norm(P[m].max(axis=0) - P[m].min(axis=0)))
                if size > 0 and umax > LARGE_DISP * size:
                    i = np.where(m)[0][int(np.nanargmax(mag))]
                    out.append({"kind": "grosse_verformung", "level": "warnung",
                                "title": f"Große Verformung – {name}",
                                "text": (f"u_max = {_v(umax, 'L', '.3g')} = {100 * umax / size:.1f} % der Bauteilgröße "
                                         f"({_v(size, 'L', '.1f')}, > {100 * LARGE_DISP:g} %). Die Rechnung setzt kleine "
                                         "Verformungen voraus (geometrisch linear); bei so großen Verformungen werden "
                                         "Steifigkeit und Spannungen ungenau (Versteifung durch Zug, Beulen nicht "
                                         "erfasst)."),
                                "lines": [], "points": P[i][None, :]})

    # ------------------------------------------------------------------ Kontakt: Breite der Zone
    for row in (contact or {}).get("summary", []) if contact else []:
        w = row.get("width")
        if w is None or not np.isfinite(w) or row.get("normal_force", 0.0) <= 0:
            continue
        if w < CONTACT_MIN_VOXELS * h:
            sl = np.asarray(contact.get("slave_points", np.zeros((0, 3))))
            dfn = np.asarray(contact.get("definition", np.zeros(0, np.int64)))
            pr = np.asarray(contact.get("pressure", np.zeros(0)))
            sel = (dfn == row["index"]) if len(dfn) == len(sl) else np.zeros(len(sl), bool)
            pts = sl[sel & (pr > 1e-3 * max(float(pr[sel].max()) if sel.any() else 0.0, 1e-30))] if sel.any() else sl[:0]
            raw = row.get("max_pressure_raw")
            out.append({"kind": "kontakt_schmal", "level": "hinweis",
                        "title": f"Schmale Kontaktzone ({w / h:.1f} Voxel)",
                        "text": (f"Die geschlossene Kontaktzone ist nur {_v(w, 'L', '.2f')} = {w / h:.1f} Voxel breit "
                                 f"(< {CONTACT_MIN_VOXELS:g}). Der Spitzendruck ist dann ungenau (Hertz-Fälle: +5 … +10 %): "
                                 f"geglättet {_v(row.get('max_pressure', float('nan')), 'S', '.1f')}"
                                 + (f", roh {_v(raw, 'S', '.1f')}" if raw is not None else "")
                                 + ". Die Kontaktkraft stimmt. Für den Spitzendruck feiner vernetzen."),
                        "lines": [], "points": pts})

    # ------------------------------------------------------------------ Punkt-/Kantenlast (verteilt, Roadmap I4.1)
    for bc in bcs or []:
        art = _art(bc) if bc.get("type") == "force" else None
        lp = bc.get("load_point") if art == Art.PUNKTLAST else bc.get("load_edge") if art == Art.KANTENLAST else None
        if lp is None:
            continue
        pts_ = np.asarray(lp, dtype=np.float64).reshape(-1, 3)
        kind_ = "Punktlast" if art == Art.PUNKTLAST else "Kantenlast"
        out.append({"kind": "lastverteilung", "level": "hinweis", "title": f"{kind_} verteilt – {_bc_label(bc)}",
                    "text": (f"Die {kind_} ist über einen Umkreis von {LOAD_SPREAD_TEXT} auf die Fläche verteilt (eine "
                             "echte Punkt- oder Linienlast hätte unendlich hohe Spannungen). Spannungen in diesem Umkreis "
                             "und einige Voxel daneben nicht bewerten (Saint-Venant); weiter weg gilt das Ergebnis."),
                    "lines": [pts_] if len(pts_) > 1 else [], "points": pts_[:1] if len(pts_) == 1 else pts_[:0]})

    # ------------------------------------------------------------------ Lager auf schräger, gekrümmter Fläche
    for bc in bcs or []:
        if bc.get("type") != "support" or bc.get("face_mesh") is None:
            continue
        gts = [str(getattr(f, "geom_type", "")).upper() for f in (bc.get("faces") or [])]
        if not gts or all("PLANE" in g for g in gts):
            continue
        # ab v3.13.1 jede gekrümmte Fläche, auch mit gitterparalleler Achse: dasselbe Rohr achsparallel streut am
        # Umfang sogar stärker (−14 %) als schräg (−6 %), die Ursache ist die Krümmung, nicht die Lage (Doku 33/35 I1.4)
        try:
            fm = bc["face_mesh"]
            fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
        except Exception:                                  # noqa: BLE001
            continue
        if fm.n_points == 0:
            continue
        out.append({"kind": "lager_schraeg", "level": "hinweis",
                    "title": f"Lager auf gekrümmter Fläche – {_bc_label(bc)}",
                    "text": ("Das Lager sitzt auf einer gekrümmten Fläche. Dort schneidet die Fläche das Voxelgitter "
                             "unregelmäßig; die Spannungen direkt an der Einspannung streuen von Punkt zu Punkt (Validierung: "
                             "Rohr außen eingespannt, Mittel −1 … −2 %, einzelne Punkte bis −9 % schräg bzw. −14 % "
                             "achsparallel) und werden beim Verfeinern nur langsam besser. Werte direkt an der Einspannung "
                             "vorsichtig bewerten (Mittelwerte über die Fläche sind zuverlässiger), für Spitzenwerte ein "
                             "Submodell rechnen. Ausrichten am Gitter hilft nicht."),
                    "lines": [], "points": np.asarray(fm.center, dtype=np.float64)[None, :]})

    # ------------------------------------------------------------------ Stabilisierungsfedern (Bauteil ohne Lager)
    if stabilization:
        fs, ref = float(stabilization.get("force", 0.0)), float(stabilization.get("reference", 0.0))
        if fs > STAB_REL * max(ref, 1e-30):
            idx = [int(i) for i in stabilization.get("parts", [])]
            names = ", ".join(part_names[i] if i < len(part_names) else f"Bauteil {i + 1}" for i in idx) or "Bauteil"
            sel = np.isin(part, idx) if idx else np.ones(len(P), bool)
            share = f"{100.0 * fs / ref:.2g} %" if ref > 0 else "die ganze Last (keine äußere Last)"
            out.append({"kind": "stabilisierung", "level": "warnung",
                        "title": f"Bauteil nicht ausreichend gehalten – {names}",
                        "text": (f"{names} hat kein eigenes Lager und wird nur über Kontakt gehalten. Damit die Rechnung "
                                 f"lösbar bleibt, halten sehr weiche Federn das Bauteil – nur in den Richtungen, in denen es frei "
                                 f"beweglich wäre (SK1). Diese "
                                 f"Federn tragen hier {_v(fs, 'F', '.3g')} = {share} der Last (Grenze {100 * STAB_REL:g} %): "
                                 "der Kontakt hält das Bauteil nicht in allen Richtungen (offen, reibungsfrei oder "
                                 "Starrkörperbewegung möglich). Verschiebungen und Spannungen sind dann unzuverlässig. "
                                 "Ein Lager ergänzen (z. B. Symmetrie- oder Gleitlager) oder Verbund-/Reibkontakt verwenden."),
                        "lines": [], "points": P[sel][:1] if sel.any() else P[:0]})
    return out, features


_KIND_TEXT = {"innenkante": "scharfe Innenkante", "kleiner_radius": "Innenradius < 1 Voxel",
              "lagerkante": "Rand eines starren Lagers", "punktlast": "kleine Lastfläche"}
_KIND_HELP = {
    "innenkante": ("Eine scharfe Innenkante ist eine Kerbe mit Radius 0: der Spannungswert dort steigt mit jeder "
                   "Verfeinerung. Für eine Festigkeitsaussage den tatsächlichen Radius modellieren."),
    "kleiner_radius": ("Der Radius ist kleiner als ein Voxel und wird vom Gitter nicht aufgelöst – er wirkt wie eine "
                       "scharfe Kante. Voxel verkleinern (mindestens 3–4 Voxel über den Radius) oder den Wert nicht "
                       "zur Bewertung verwenden."),
    "lagerkante": ("Am Rand eines starren Lagers springt die Verschiebung von 0 auf frei – das ist in der Rechnung "
                   "eine Singularität (in Wirklichkeit gibt das Gegenstück nach). Spannungen in den ersten Voxeln am "
                   "Lagerrand nicht bewerten. Bei Gleit- und Zylinderlagern springt nur die gesperrte Komponente; die "
                   "Spitze ist schwächer, aber ebenfalls netzabhängig."),
    "punktlast": "",
}
