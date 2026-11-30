"""
Modellprüfung vor dem Lösen („Preflight“).

`pruefe_modell(window)` liest den Zustand des Hauptfensters (nur lesend, ohne Qt-Aufrufe, ohne Rechnung) und gibt eine
Liste `{level, title, text, bc_key}` zurück – dasselbe Format wie `results["model_warnings"]` des Solvers:

* `level`: `"fehler"` (Rechnung sinnlos), `"warnung"`, `"hinweis"`
* `bc_key`: Schlüssel der betroffenen Randbedingung (Sprung im Modellbaum) oder None

Geprüft wird: Lagerung je Bauteil (Starrkörper, auch über Kontakte), Lasten/Lager auf dem Netz (Hüllquader),
Bauteile ohne Voxel, Kontakte, fehlende Streckgrenze Re, Werkstoffwerte; ob der PC reicht (CUDA, GPU-Speicher gegen den
freien Speicher, Arbeitsspeicher; Zahlen aus `ui/resources.py`) und die geschätzte Rechendauer (V3b).
"""
import numpy as np

from src import units as UN               # F16: Anzeige im gewählten Einheitensystem

from src.materials import festigkeit
from src.bc_arten import Art, art_von_bc  # A2/M1: Lagerart über die Kennung

PART_ARRAY = "part_id"
BOX_TOL_VOXELS = 1.0          # Hüllquader-Test: Toleranz in Voxelkanten
CONTACT_GAP_VOXELS = 3.0      # Kontakt: Hüllquader der beiden Bauteile weiter auseinander → „berühren sich nicht“


def _art(bc):
    """Kennung der Randbedingung (A2/M1, bc_arten.art_von_bc); unbekannter Text bzw. Kennung → None."""
    try:
        return art_von_bc(bc)
    except ValueError:
        return None


def _item(level, title, text, bc_key=None):
    return {"level": level, "title": title, "text": text, "bc_key": bc_key}


def _voxel_mesh(w):
    try:
        return w.actors["voxel"][0].mapper.GetInput()
    except Exception:
        return None


def _part_boxes(vox, n_parts):
    """Hüllquader (min, max) der Voxel je Bauteil; Bauteil ohne Voxel → None."""
    cells = np.asarray(vox.cells).reshape(-1, 9)[:, 1:]
    cp = (np.asarray(vox.cell_data[PART_ARRAY], dtype=np.int64) if PART_ARRAY in vox.cell_data
          else np.zeros(len(cells), dtype=np.int64))
    pts = np.asarray(vox.points)
    out = []
    for p in range(max(n_parts, int(cp.max(initial=0)) + 1)):
        m = cp == p
        if not m.any():
            out.append(None)
            continue
        q = pts[np.unique(cells[m].ravel())]
        out.append((q.min(axis=0), q.max(axis=0)))
    return out


def _bc_parts(bc):
    """Bauteil-Indizes, auf die eine Randbedingung wirkt (aus den Flächeneinträgen, sonst bc['part_idx'])."""
    s = {int(e["part_idx"]) for e in (bc.get("face_entries") or []) if isinstance(e, dict) and e.get("part_idx") is not None}
    if not s and bc.get("part_idx") is not None:
        s = {int(bc["part_idx"])}
    return s


def _bc_label(bc):
    t = {"support": "Lager", "force": "Last", "displacement": "Verschiebung"}.get(bc.get("type"), str(bc.get("type")))
    return f"{t} „{bc.get('display') or bc.get('subtype') or bc.get('key')}“"


def _bounds_of(bc):
    fm = bc.get("face_mesh")
    if fm is not None and getattr(fm, "n_points", 0):
        b = np.asarray(fm.bounds, dtype=float)
        return b[0::2], b[1::2]
    return None


def _names(w, n):
    try:
        names = list(w._part_names())
    except Exception:
        names = []
    return [names[i] if i < len(names) else f"Bauteil {i + 1}" for i in range(n)]


def _support_rank(bcs):
    """Rang der Flächennormalen gleitender Lager (3 = in allen Richtungen gehalten; nicht bewertbar → 3)."""
    try:
        n = []
        for bc in bcs:
            m = bc["face_mesh"].compute_normals(cell_normals=True, point_normals=False)
            n.append(np.asarray(m.cell_data["Normals"], dtype=float))
        n = np.vstack(n)
        n = n[np.isfinite(n).all(axis=1)]
        if not len(n):
            return 3
        s = np.linalg.svd(n, compute_uv=False)
        return int(np.sum(s > 0.05 * max(s[0], 1e-12)))
    except Exception:
        return 3


def schwerpunkte_der_bauteile(w, n_parts):
    """SF1: Schwerpunkt (mm) je Bauteil aus dem CAD-Körper (build123d, Masseschwerpunkt) – None, wenn nicht bekannt. Für den
    Drehanteil der Schwerkraft in der Starrkörper-Vorprüfung."""
    out = []
    for p in range(n_parts):
        try:
            c = w.cad_parts[p]["shape"].center()
            out.append(np.array([float(c.X), float(c.Y), float(c.Z)]))
        except Exception:                                     # noqa: BLE001 – ohne Schwerpunkt wird der Drehanteil nicht bewertet
            out.append(None)
    return out


def starrkoerper_frei(bcs, contacts, n_parts, schwerkraft=False, schwerpunkte=None):
    """SK1: je Bauteil ohne Kontakt (das Kontakte halten erst in der Rechnung) die Vorprüfung der Starrkörperbewegungen
    (src/starrkoerper.vorpruefung). Rückgabe [(Bauteil, Ergebnis dict)] nur für Bauteile mit freien Bewegungen."""
    from src import starrkoerper as SK
    mit_kontakt = {int(x) for c in contacts or [] for x in (c.get("part_a"), c.get("part_b")) if x is not None}
    out = []
    for p in range(n_parts):
        if p in mit_kontakt:
            continue
        auf_p = [b for b in bcs if (_bc_parts(b) or ({0} if n_parts == 1 else set())) == {p}]
        lager = [b for b in auf_p if b.get("type") in ("support", "displacement")]
        if not lager:
            continue
        lasten = [b for b in auf_p if b.get("type") == "force"]
        try:
            sp = schwerpunkte[p] if schwerpunkte and p < len(schwerpunkte) else None
            r = SK.vorpruefung(lager, lasten, np.array([0.0, 0.0, -1.0]) if schwerkraft else None, art_von=_art,
                               schwerpunkt=sp)
        except Exception:                                    # noqa: BLE001 – Prüfung darf das Rechnen nie verhindern
            r = None
        if r and r["frei"] > 0:
            out.append((p, r))
    return out


def starrkoerper_items(bcs, contacts, n_parts, names, schwerkraft=False, schwerpunkte=None):
    out = []
    for p, r in starrkoerper_frei(bcs, contacts, n_parts, schwerkraft, schwerpunkte):
        frei = "; ".join(r["texte"])
        if r["treibt"]:
            out.append((p, _item("warnung", "Bauteil frei beweglich (Last treibt es an)",
                                 f"{names[p]} kann sich frei bewegen: {frei}. Die Last treibt diese Bewegung an – die "
                                 "Rechnung bricht mit einer Meldung ab. Die freie Richtung sperren oder ein weiteres Lager setzen.", r["bc_key"])))
        else:
            out.append((p, _item("hinweis", "Bauteil frei beweglich",
                                 f"{names[p]} kann sich frei bewegen: {frei}. "
                                 + ("Die Last treibt das nicht an – gerechnet wird mit schwacher Stabilisierung."
                                    if r["treibt"] is False else
                                    "Treibt die Last diese Bewegung an, bricht die Rechnung mit Meldung ab; sonst wird mit schwacher Stabilisierung gerechnet."), r["bc_key"])))
    return out


def _kontakt_flaeche_pruefen(w, parts, c, ci, names, pitch):
    """KB1 (N19/N27): hat der Kontakt eine Kontaktfläche? Schnelle Paarsuche wie im Löser (contact.kontakt_vorpruefung),
    Ergebnis je Bauteilnetz/Suchabstand/Voxelgröße zwischengespeichert. Rückgabe: Liste von Prüfpunkten."""
    if c.get("type") == "thermal" or not c.get("active", True):
        return []
    a, b = int(c["part_a"]), int(c["part_b"])
    try:
        from src.physics.contact import kontakt_vorpruefung, BONDED
        meshes = [p["mesh"] for p in parts]
        cache = w.__dict__.setdefault("_kb1_vorpruefung", {})
        key = (id(meshes[a]), id(meshes[b]), c.get("search"), round(pitch, 9), "erg")
        if key not in cache:
            cache[key] = kontakt_vorpruefung(meshes, c, pitch, cache=cache.setdefault("netze", {}))
        r = cache[key]
    except Exception as e:                                           # noqa: BLE001 – Prüfung darf nie das Rechnen verhindern
        print(f"Kontaktprüfung nicht möglich: {e}")
        return []
    verbund = str(c.get("type") or BONDED) == BONDED
    wer = f"Kontakt {ci + 1} ({names[a]} ↔ {names[b]})"
    if r["art"] == "keine":
        return [_item("warnung", "Kontakt ohne Kontaktfläche",
                      f"{wer}: Die Bauteile haben dort keine gegenüberliegenden Flächen (Suchabstand {r['such']:.3g} mm) – der "
                      "Kontakt hätte keine Wirkung, die Bauteile wären nicht verbunden. Kontakt löschen oder Geometrie prüfen.")]
    if r["art"] == "versatz":
        if verbund:
            return [_item("hinweis", "Verbund mit Spalt oder Überdeckung",
                          f"{wer}: Die Flächen liegen nicht genau aufeinander (bis {r['abstand']:.3g} mm). Der Verbund "
                          "überbrückt den Abstand.")]
        return [_item("warnung", "Kontakt ohne Kontaktfläche",
                      f"{wer}: Die Flächen liegen bis {r['abstand']:.3g} mm auseinander, mehr als der Suchabstand "
                      f"{r['such']:.3g} mm – der Kontakt hätte keine Wirkung. Suchabstand im Kontakt erhöhen.")]
    if r["art"] == "durchdringung" and not verbund:
        return [_item("warnung", "Kontakt bei sich durchdringenden Bauteilen",
                      f"{wer}: Die Bauteile stecken ineinander ({r['tief']:.0f} mm² Fläche im anderen Bauteil). Ein Kontakt "
                      "mit Abheben oder Gleiten kann das nicht auflösen (riesiger Kontaktdruck). Geometrie prüfen (Bohrung "
                      "vergessen?) oder die Kontaktart „Verbund“ wählen.")]
    return []


# RX1 (Doku 33 „## RX1“): Zapfen/Bolzen, der im Verbund in einer Bohrung des anderen Bauteils steckt – Rapid macht die
# Verbindung bei wenigen Voxeln über den Radius zu steif (Prüfmodell Wand mit 2 Zapfen Ø 5,8 in 3-mm-Platte gegen Exact:
# 1,8 Voxel −59 %, 2,7 −39 %, 3,6 −6 %, 4,5 −12 %, 5,4 −8 %, 7,2 −4 %, 9,1 +1,5 %; Prüfbaugruppe Stangen −21 %, ohne Zapfen ±0,5 %).
# Schwelle 7 Voxel: ab 7,2 Voxeln innerhalb ±5 % (Führungsstangen der Prüfbaugruppe Ø 12 bei 0,8 mm Voxelkante = 7,5 Voxel ohne Meldung).
VERBUND_ZAPFEN_VOXEL = 7.0
# Konkave Rundungen/Bohrungen mit weniger Voxeln über den Radius: Kerbspannung deutlich zu klein (Validierung H3 4 Voxel
# −14,2 %; result_warnings.COARSE_RADIUS_TEXT „4 Voxel −12 %, ab 8 Voxeln ±2 %“). Entscheid: vor dem
# Rechnen nur die sehr groben (< 4 Voxel) melden, die Warnung nach der Rechnung bleibt.
RADIUS_GROB_VOXEL = 4.0


def _zylinder_flaechen(shape):
    """Zylinder- und Torusflächen eines Bauteils (B-Rep): Liste dict(r, p0 (Achsenpunkt), d (Achse, None bei Torus),
    konkav (Bohrung/Kehle), lo, hi (Hüllquader))."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus
    out = []
    for f in shape.faces():
        s = BRepAdaptor_Surface(f.wrapped)
        typ = s.GetType()
        if typ not in (GeomAbs_Cylinder, GeomAbs_Torus):
            continue
        try:
            q = f.position_at(0.5, 0.5)
            n = f.normal_at(q)
            bb = f.bounding_box()
            if typ == GeomAbs_Cylinder:
                cy = s.Cylinder()
                r = float(cy.Radius())
                ax = cy.Axis()
                p0 = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
                d = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
                v = np.array([q.X, q.Y, q.Z]) - p0
                radial = v - np.dot(v, d) * d                      # vom Achsenpunkt zum Flächenpunkt
                konkav = float(np.dot(radial, [n.X, n.Y, n.Z])) < 0.0
            else:
                to = s.Torus()
                r, d = float(to.MinorRadius()), None
                ax = to.Axis()
                p0 = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
                konkav = False                                     # Kehlen: über concave_features nach der Rechnung
            out.append({"r": r, "p0": p0, "d": d, "konkav": konkav, "q": np.array([q.X, q.Y, q.Z]),
                        "lo": np.array([bb.min.X, bb.min.Y, bb.min.Z]), "hi": np.array([bb.max.X, bb.max.Y, bb.max.Z])})
        except Exception:      # noqa: BLE001 – einzelne Fläche nicht auswertbar: überspringen
            continue
    return out


def _zylinder_je_bauteil(w, parts):
    cache = w.__dict__.setdefault("_rx1_zylinder", {})
    out = []
    for p in parts:
        sh = p.get("shape")
        key = id(sh)
        if key not in cache:
            try:
                cache[key] = _zylinder_flaechen(sh) if sh is not None else []
            except Exception as e:          # noqa: BLE001 – Prüfung ist Beigabe
                print(f"Zylinderflächen nicht lesbar: {e}")
                cache[key] = []
        out.append(cache[key])
    return out


def verbund_zapfen(zyl, contacts, h, shapes=None):
    """RX1: Zapfen/Bolzen im Verbund – je Verbund-Kontakt koaxiale, gleich große Zylinderflächen beider Bauteile (eine
    außen, eine Bohrung) oder (shapes gegeben) ein Zapfen, der ohne Bohrung im anderen Bauteil steckt (Durchdringung, wie
    im Prüfprojekt des Nutzers), mit Radius kleiner als VERBUND_ZAPFEN_VOXEL Voxel. Rückgabe: Liste (Kontaktindex, a, b,
    kleinster Radius, Zahl der Zapfen)."""
    from src.physics.contact import BONDED
    out = []

    def _steckt(fa, b):
        if shapes is None or shapes[b] is None:
            return False
        try:
            from build123d import Vector
            return bool(shapes[b].is_inside(Vector(*fa["q"]), tolerance=1e-4))
        except Exception:          # noqa: BLE001
            return False
    for ci, c in enumerate(contacts):
        if str(c.get("type") or BONDED) != BONDED or not c.get("active", True):
            continue
        a, b = c.get("part_a"), c.get("part_b")
        if a is None or b is None or a == b or not (0 <= a < len(zyl) and 0 <= b < len(zyl)):
            continue
        gefunden = []
        for fa, b_ in [(f, b) for f in zyl[a]] + [(f, a) for f in zyl[b]]:
            if fa["d"] is None or fa["r"] >= VERBUND_ZAPFEN_VOXEL * h:
                continue
            if not fa["konkav"] and _steckt(fa, b_):
                gefunden.append(fa)                      # Zapfen ohne Bohrung im anderen Bauteil
                continue
            if b_ == a:
                continue                                 # koaxiale Paare nur einmal (a gegen b) prüfen
            for fb in zyl[b]:
                if fb["d"] is None or fa["konkav"] == fb["konkav"]:
                    continue
                if abs(fa["r"] - fb["r"]) > 0.02 * fa["r"] + 0.02 or abs(float(np.dot(fa["d"], fb["d"]))) < 0.999:
                    continue
                v = fb["p0"] - fa["p0"]
                if np.linalg.norm(v - np.dot(v, fa["d"]) * fa["d"]) > 0.05 * fa["r"] + 0.02:
                    continue
                if np.any(fa["lo"] > fb["hi"] + 0.05) or np.any(fb["lo"] > fa["hi"] + 0.05):
                    continue
                gefunden.append(fa)
                break
        # je Zapfen einmal zählen (Zylinder sind in OpenCASCADE oft zwei Halbflächen, und beide Seiten finden ihn)
        achsen = []
        for f in gefunden:
            if not any(abs(f["r"] - g["r"]) <= 0.02 * f["r"] + 0.02 and abs(float(np.dot(f["d"], g["d"]))) > 0.999
                       and np.linalg.norm((g["p0"] - f["p0"]) - np.dot(g["p0"] - f["p0"], f["d"]) * f["d"]) <= 0.05 * f["r"] + 0.02
                       for g in achsen):
                achsen.append(f)
        if achsen:
            out.append((ci, a, b, min(f["r"] for f in achsen), len(achsen)))
    return out


def grobe_bohrungen(zyl, h):
    """RX1: konkave Zylinderflächen (Bohrungen, Kehlen als Zylinder) mit Radius < RADIUS_GROB_VOXEL Voxel je Bauteil:
    Liste (Bauteil, kleinster Radius, Anzahl Flächen)."""
    out = []
    for p, fl in enumerate(zyl):
        # „weniger als 4 Voxel“ (Entscheid); genau 4,0 Voxel (H3, Kühlkörper-Beispiel r 2 mm bei 0,5 mm) nicht –
        # dort bleibt die Warnung nach der Rechnung (result_warnings „radius_grob“, nur wo die Spannung hoch ist)
        rs = [f["r"] for f in fl if f["konkav"] and f["d"] is not None and f["r"] < 0.99 * RADIUS_GROB_VOXEL * h]
        if rs:
            out.append((p, min(rs), len(rs)))
    return out


def pruefe_modell(window):
    """Modell prüfen; Rückgabe: Liste von `{level, title, text, bc_key}` (leer = nichts auffällig)."""
    w = window
    out = []
    parts = list(getattr(w, "cad_parts", None) or [])
    n_parts = len(parts)
    if not n_parts:
        return [_item("fehler", "Kein Modell", "Es ist noch kein CAD-Modell importiert.")]
    names = _names(w, n_parts)
    bcs = [b for b in (w._active_bcs() if hasattr(w, "_active_bcs") else getattr(w, "bcs", []))
           if b.get("type") != "gravity"]
    grav = False
    try:
        grav = bool(w.gravity_checkbox.isChecked())
    except Exception:
        grav = any(b.get("type") == "gravity" for b in getattr(w, "bcs", []))
    vox = _voxel_mesh(w)
    pitch = float(getattr(w, "pitch", 0.0) or 0.0)
    contacts = list(getattr(w, "contacts", None) or [])

    # WB1 (N71): Wärme am ganzen Bauteil (gehaltene Temperatur, Wärmequelle) ist auch eine Eingabe – reine Temperaturrechnung
    waerme_teil = bool(getattr(w, "part_halten", None)) or any(
        float(v) != 0.0 for v in (getattr(w, "part_quelle", None) or {}).values())
    if not bcs and not grav and not waerme_teil:
        out.append(_item("fehler", "Keine Randbedingung", "Es sind weder Lager noch Lasten (noch Schwerkraft) aktiv."))
    if vox is None:
        out.append(_item("hinweis", "Nicht voxelisiert",
                         "Das Modell ist noch nicht voxelisiert – Prüfungen am Netz (Lasten, leere Bauteile, GPU-Speicher) entfallen."))

    # --- Bauteile ohne Voxel
    boxes = None
    empty = set()
    if vox is not None:
        boxes = _part_boxes(vox, n_parts)
        try:
            ep = vox.field_data["empty_parts"] if "empty_parts" in vox.field_data else []
        except Exception:
            ep = []
        empty = {int(p) for p in np.asarray(ep, dtype=np.int64).ravel()} | {i for i in range(n_parts) if boxes[i] is None}
        for p in sorted(empty):
            out.append(_item("warnung", "Bauteil ohne Voxel",
                             f"{names[p] if p < n_parts else f'Bauteil {p + 1}'} hat keine Voxel (zu dünn für die Auflösung) "
                             "und fehlt im Modell – Auflösung erhöhen. Randbedingungen auf diesem Bauteil wirken nicht."))

    # --- Randbedingungen: Fläche, Bauteil, Lage auf dem Netz
    tol = BOX_TOL_VOXELS * pitch
    for b in bcs:
        key = b.get("key")
        label = _bc_label(b)
        if b.get("type") == "temperature":          # Wärmedehnung (W2): Bauteil statt Fläche, eigene Prüfung unten
            continue
        if not (b.get("faces") or b.get("face_entries") or b.get("face_mesh") is not None):
            if b.get("load_point") is None and b.get("load_edge") is None:
                out.append(_item("warnung", "Randbedingung ohne Fläche", f"{label} ist keiner Fläche zugeordnet.", key))
            continue
        bp = _bc_parts(b)
        on_empty = sorted(p for p in bp if p in empty)
        if on_empty and len(on_empty) == len(bp):
            out.append(_item("warnung", "Randbedingung auf leerem Bauteil",
                             f"{label} liegt auf {', '.join(names[p] for p in on_empty if p < n_parts)} ohne Voxel "
                             "und wirkt nicht.", key))
            continue
        bb = _bounds_of(b)
        if bb is not None and boxes is not None:
            cand = [p for p in (bp or range(n_parts)) if p < len(boxes) and boxes[p] is not None]
            hit = any(np.all(bb[0] <= boxes[p][1] + tol) and np.all(bb[1] >= boxes[p][0] - tol) for p in cand)
            if cand and not hit:
                out.append(_item("warnung", "Randbedingung außerhalb des Netzes",
                                 f"{label}: die Fläche liegt außerhalb des Voxelnetzes ihres Bauteils – wurde das Modell "
                                 "verschoben oder neu importiert? Randbedingung neu setzen.", key))

    # --- Lagerung je Bauteil (Starrkörper), Kontakte halten Bauteile
    support_types = ("support", "displacement")
    fixed = {}                                # Bauteil → Liste gleitender Lager (oder None bei hartem Lager)
    hard = set()
    sliding = {}
    for b in bcs:
        if b.get("type") not in support_types:
            continue
        for p in (_bc_parts(b) or ({0} if n_parts == 1 else set())):
            if b.get("type") == "support" and _art(b) == Art.GLEITEND:      # A2/M1: Kennung statt Text
                sliding.setdefault(p, []).append(b)
            else:
                hard.add(p)
    # Kontaktgraph: feste Verbindung (alles außer „reibungsfrei, Abheben möglich“) und schwache Verbindung
    def _reach(seed, kinds_weak):
        seen = set(seed)
        stack = list(seed)
        while stack:
            p = stack.pop()
            for c in contacts:
                a, bb_ = c.get("part_a"), c.get("part_b")
                if p not in (a, bb_):
                    continue
                if c.get("type") == "frictionless" and not kinds_weak:
                    continue
                q = bb_ if p == a else a
                if q is not None and q not in seen:
                    seen.add(q)
                    stack.append(q)
        return seen
    hard_all = hard | set(sliding)
    # SK1 (Schritt 4): Bauteile ohne Kontakt – alle sechs Starrkörperbewegungen gegen die Lager (auch Drehungen,
    # z. B. Zylinderlager „tangential frei“), wie der Rechenkern; Last treibt die freie Bewegung an → Warnung
    sk_frei = {}
    for p, it_ in starrkoerper_items(bcs, contacts, n_parts, names, grav, schwerpunkte_der_bauteile(w, n_parts) if grav else None):
        sk_frei[p] = it_
        out.append(it_)
    strong = _reach(hard_all, False)
    weak = _reach(hard_all, True)
    has_load = bool(grav) or any(b.get("type") == "force" for b in bcs)
    for p in range(n_parts):
        if p in empty:
            continue
        if p not in weak:
            out.append(_item("warnung", "Bauteil ohne Lager (Starrkörper)",
                             f"{names[p]} hat kein Lager und ist über keinen Kontakt gehalten – es kann sich ungehindert "
                             "bewegen" + ("; die Last treibt es davon." if has_load else ".")
                             + " Lager setzen oder Kontakt zu einem gelagerten Bauteil herstellen."))
        elif p not in strong:
            out.append(_item("hinweis", "Bauteil nur über reibungsfreien Kontakt gehalten",
                             f"{names[p]} ist nur über einen reibungsfreien Kontakt (Abheben möglich) mit einem gelagerten "
                             "Bauteil verbunden – tangential und beim Abheben nicht gehalten (Stabilisierungsfedern greifen)."))
        elif p in sk_frei:
            continue                                  # SK1: eigene Meldung (auch Drehungen) unten
        elif p not in hard and p in sliding:
            if _support_rank(sliding[p]) < 3:
                out.append(_item("hinweis", "Nur gleitende Lager",
                                 f"{names[p]} ist nur durch gleitende Lager gehalten, deren Flächennormalen nicht in drei "
                                 "Richtungen weisen – Verschiebung in der freien Richtung (Starrkörper) möglich.",
                                 sliding[p][0].get("key")))

    # --- Kontakte
    for c in contacts:
        a, bq = c.get("part_a"), c.get("part_b")
        if a is None or bq is None or not (0 <= a < n_parts and 0 <= bq < n_parts) or a == bq:
            out.append(_item("warnung", "Kontakt ohne Partner",
                             f"Ein Kontakt verweist auf nicht vorhandene Bauteile ({a}, {bq}) und wird nicht gerechnet."))
            continue
        if a in empty or bq in empty:
            out.append(_item("warnung", "Kontakt auf leerem Bauteil",
                             f"Kontakt {names[a]} – {names[bq]}: ein Bauteil hat keine Voxel."))
        elif boxes is not None and pitch > 0 and boxes[a] is not None and boxes[bq] is not None:
            gap = np.maximum(boxes[a][0] - boxes[bq][1], boxes[bq][0] - boxes[a][1])
            if float(np.max(gap)) > CONTACT_GAP_VOXELS * pitch:
                out.append(_item("hinweis", "Kontakt ohne Berührung",
                                 f"Kontakt {names[a]} – {names[bq]}: die Hüllquader der Bauteile sind {UN.anzeige(float(np.max(gap)), 'L'):.3g} {UN.einheit('L')} "
                                 "auseinander – es kann keine Kontaktfläche entstehen."))
            else:
                out += _kontakt_flaeche_pruefen(w, parts, c, contacts.index(c), names, pitch)
    # --- RX1: kleine Zapfen im Verbund, sehr grob abgebildete Bohrungen (B-Rep, Voxelkante = pitch)
    if pitch > 0:
        try:
            zyl = _zylinder_je_bauteil(w, parts)
            zapfen = sorted(verbund_zapfen(zyl, contacts, pitch, shapes=[p.get("shape") for p in parts]),
                            key=lambda z_: z_[3])
            if zapfen:                       # eine Meldung für alle Stellen (Prüfbaugruppe: 2 Kontakte), die kleinsten zuerst
                stellen = "; ".join(
                    f"{names[a]} ↔ {names[b]}: " + ("ein Zapfen" if n_ == 1 else f"{n_} Zapfen")
                    + f" Radius {UN.anzeige(r, 'L'):.3g} {UN.einheit('L')} = {r / pitch:.1f} Voxel"
                    for _ci, a, b, r, n_ in zapfen[:4]) + (" …" if len(zapfen) > 4 else "")
                r_min = zapfen[0][3]
                out.append(_item(
                    "warnung", "Kleiner Zapfen im Verbund",
                    f"{stellen}. Zapfen bzw. Bolzen, die verbunden im anderen Bauteil stecken, bildet Rapid mit so wenigen "
                    "Voxeln über den Radius zu steif ab – die Verformung der Baugruppe wird zu klein (Messung: 2 Voxel −59 %, "
                    f"4 Voxel −6 … −12 %, ab {VERBUND_ZAPFEN_VOXEL:g} Voxeln ±5 %; Stangen mit Zapfen −21 %). Abhilfe: Auflösung erhöhen "
                    f"(Voxelkante ≤ {UN.anzeige(r_min / VERBUND_ZAPFEN_VOXEL, 'L'):.2g} {UN.einheit('L')}) oder mit Exact "
                    "rechnen."))
            grob = grobe_bohrungen(zyl, pitch)
            if grob:
                teile = "; ".join(f"{names[p]}: Radius {UN.anzeige(r, 'L'):.3g} {UN.einheit('L')} = {r / pitch:.1f} Voxel"
                                  + (f" ({n_} Flächen)" if n_ > 1 else "") for p, r, n_ in grob[:4])
                out.append(_item(
                    "hinweis", "Bohrungen mit sehr wenigen Voxeln",
                    f"{teile}. Mit weniger als {RADIUS_GROB_VOXEL:g} Voxeln über den Radius bildet das Voxelgitter eine Bohrung nur als "
                    "Treppe ab: Spannungen am Bohrungsrand sind dann deutlich zu klein (Validierung Lochplatte: 4 Voxel −14 %). "
                    "Für Spannungen an der Bohrung Auflösung erhöhen, ein Submodell rechnen oder Exact verwenden; die "
                    "Verformung der übrigen Bauteile ist davon kaum betroffen."))
        except Exception as e:                                       # noqa: BLE001 – Prüfung ist Beigabe
            print(f"Prüfung kleine Radien nicht möglich: {e}")

    # --- KB1 (N19): Bauteile durchdringen sich (Voxelisierung)
    if vox is not None:
        try:
            from src.geometry.voxelizer import ueberschneidung_texte
            for lvl_, tit_, txt_ in ueberschneidung_texte(vox, pitch, contacts, names):
                out.append(_item(lvl_, tit_, txt_))
        except Exception as e:                                       # noqa: BLE001 – Prüfung ist Beigabe
            print(f"Prüfung Durchdringung nicht möglich: {e}")

    # --- Werkstoffe: Re und Werte
    def _mat(i):
        try:
            return w._part_material(i)
        except Exception:
            return getattr(w, "material", None) or {}
    no_re = []
    for p in range(n_parts):
        m = _mat(p) or {}
        try:
            E, nu = float(m.get("E", 0)), float(m.get("nu", 0))
            if not (E > 0 and 0.0 <= nu < 0.5):
                out.append(_item("warnung", "Ungültiger Werkstoff",
                                 f"{names[p]}: E = {m.get('E') if UN.ist_standard() else UN.mit_einheit(E, 'S')}, ν = {m.get('nu')} – erwartet E > 0 und 0 ≤ ν < 0,5."))
        except (TypeError, ValueError):
            out.append(_item("warnung", "Ungültiger Werkstoff", f"{names[p]}: E/ν sind keine Zahlen."))
        if festigkeit(m)[0] is None:
            no_re.append(names[p])
    if no_re:
        out.append(_item("hinweis", "Keine Streckgrenze hinterlegt",
                         f"Für {', '.join(no_re)} ist keine Streckgrenze Re (spröde Werkstoffe: Zugfestigkeit Rm) eingetragen – "
                         "die Festigkeitsprüfung (Ampel, Warnung „Streckgrenze“) entfällt."))

    # --- Wärmedehnung (W2, Doku 47): ΔT braucht α; ohne Lager nur freie Dehnung
    temps = [b for b in bcs if b.get("type") == "temperature" and float(b.get("value") or 0.0) != 0.0]
    if temps:
        betroffen = set()
        for b in temps:
            p = b.get("part_idx")
            betroffen |= set(range(n_parts)) if p is None else {int(p)}
        ohne_alpha = [names[p] for p in sorted(betroffen) if p < n_parts and not (_mat(p) or {}).get("alpha")]
        if ohne_alpha:
            out.append(_item("fehler", "Wärmeausdehnungskoeffizient fehlt",
                             f"Für {', '.join(ohne_alpha)} ist eine Temperaturänderung ΔT gesetzt, der Werkstoff hat aber keinen "
                             "Wärmeausdehnungskoeffizienten α – Werkstoff ändern und α eintragen (Stahl ≈ 12·10⁻⁶ 1/K).",
                             temps[0].get("key")))
        if not any(b.get("type") in ("support", "displacement") for b in bcs):
            out.append(_item("hinweis", "Temperaturänderung ohne Lager",
                             "Es ist kein Lager gesetzt: die Bauteile dehnen sich frei aus (zulässig, es entstehen keine "
                             "Spannungen), bewegen sich aber als Starrkörper – für Spannungen aus behinderter Dehnung Lager setzen."))

    # --- Gitterausrichtung (F21): Hauptflächen schräg zum Gitter, obwohl das Gitter nicht ausgerichtet ist
    try:
        gf = getattr(w, "grid_frame", None)
        if isinstance(gf, dict) and gf.get("mode", "aus") == "aus":
            from src.geometry.grid_frame import beste_ausrichtung
            shapes = [p["shape"] for p in parts if p.get("shape") is not None]
            R, gi = beste_ausrichtung(shapes) if shapes else (None, None)
            if gi is not None and gi["wechsel"] and gi["p_nachher"] - gi["p_vorher"] > 0.10:
                winkel = f"{gi['winkel']:.1f}".replace(".", ",")
                p_vor, p_nach = f"{100 * gi['p_vorher']:.0f}", f"{100 * gi['p_nachher']:.0f}"
                out.append(_item(
                    "hinweis", "Hauptflächen schräg zum Gitter",
                    f"Die ebenen Hauptflächen liegen {winkel}° schräg zum Rechengitter "
                    f"(gitterparallele Fläche {p_vor} % → {p_nach} % bei Ausrichtung). "
                    "Schräge ebene Flächen werden als Treppe abgebildet (mehr Streuung an Oberfläche und Lagern). "
                    "Rat: Gitter ausrichten (Modellbaum „Gitter“ → Automatisch)."))
    except Exception:   # noqa: BLE001 – Hinweis ist Komfort, die Prüfung darf daran nie scheitern
        pass

    # --- Reicht der PC? CUDA, GPU-Speicher, Arbeitsspeicher (V3b, Doku 32 § 11)
    try:
        from src.ui import resources as R
        hat_cuda, gpu_frei, gpu_gesamt, gpu_name = R.gpu_status()
        if hat_cuda is False:
            out.append(_item("fehler", "Keine CUDA-Grafikkarte",
                             "Rapid-Modus gesperrt: Der Rapid-Modus (Voxel-Löser) rechnet auf einer NVIDIA-Grafikkarte (CUDA); es wurde keine "
                             "gefunden. Abhilfe: NVIDIA-Treiber installieren bzw. aktualisieren (Hilfe → "
                             "Systemprüfung zeigt den Stand) oder auf einem Rechner mit NVIDIA-Karte rechnen. "
                             "Der Exact-Modus (CalculiX) braucht keine Grafikkarte und bleibt nutzbar."))
        n_vox = int(vox.n_cells) if vox is not None else 0
        arten = [str(c.get("type") or "bonded") for c in contacts
                 if c.get("part_a") is not None and c.get("part_b") is not None and c.get("part_a") != c.get("part_b")
                 and c.get("type") != "thermal"]                       # TM3: nur Wärme – kein mechanischer Kontakt
        if n_vox and hat_cuda and gpu_gesamt > 0:
            need = R.gpu_bedarf(n_vox, kontakt=bool(arten))
            gb = lambda b: f"{b / 2 ** 30:.1f}".replace(".", ",")                     # noqa: E731 – GB mit Komma
            txt = (f"{R.fmt_count(n_vox)} Voxel{' mit Kontakt' if arten else ''} brauchen "
                   f"voraussichtlich ~{gb(need)} GB GPU-Speicher; frei sind {gb(gpu_frei)} GB von {gb(gpu_gesamt)} GB"
                   f"{f' ({gpu_name})' if gpu_name else ''}.")
            if need > gpu_frei:
                per = R.GPU_BYTES_PER_VOXEL_KONTAKT if arten else R.GPU_BYTES_PER_VOXEL
                max_n = max((gpu_frei - R.GPU_BYTES_BASE) / per, 0.0)
                out.append(_item("fehler", "GPU-Speicher reicht nicht",
                                 txt + f" Das reicht nicht (Abbruch mit Speicherfehler). Auflösung verringern, höchstens "
                                       f"~{R.fmt_count(max_n)} Voxel."))
            elif need > 0.85 * gpu_frei:
                out.append(_item("warnung", "GPU-Speicher knapp",
                                 txt + " Das ist knapp; andere Programme auf der Grafikkarte schließen oder die Auflösung "
                                       "verringern, sonst droht Abbruch."))
            elif need > 0.65 * gpu_frei:
                out.append(_item("hinweis", "GPU-Speicher fast voll", txt))
        if n_vox:
            ram_frei, ram_gesamt = R.ram_status()
            if ram_frei:
                need_r = R.ram_bedarf(n_vox)
                gbr = lambda b: f"{b / 2 ** 30:.1f}".replace(".", ",")                # noqa: E731
                txt = (f"Das Programm braucht bei {R.fmt_count(n_vox)} Voxeln"
                       f" voraussichtlich ~{gbr(need_r)} GB Arbeitsspeicher; frei sind {gbr(ram_frei)} GB von "
                       f"{gbr(ram_gesamt)} GB.")
                if need_r > ram_frei:
                    out.append(_item("fehler", "Arbeitsspeicher reicht nicht",
                                     txt + " Auflösung verringern oder andere Programme schließen."))
                elif need_r > 0.8 * ram_frei:
                    out.append(_item("warnung", "Arbeitsspeicher knapp",
                                     txt + " Andere Programme schließen oder die Auflösung verringern."))
    except Exception:   # noqa: BLE001 – die Ressourcenprüfung darf die Modellprüfung nie zum Absturz bringen
        pass

    # --- Geschätzte Rechendauer (V3b): Voxelzahl, Lastfälle, Kontakt, Zeiten früherer Rechnungen dieses PCs
    if vox is not None and vox.n_cells:
        try:
            from src.ui import resources as R
            try:
                lf = max(len(w._load_case_numbers()), 1)
            except Exception:
                lf = 1
            arten = [str(c.get("type") or "bonded") for c in contacts
                     if c.get("part_a") is not None and c.get("part_b") is not None and c.get("part_a") != c.get("part_b")
                     and c.get("type") != "thermal"]                   # TM3: nur Wärme – kein mechanischer Kontakt
            _, _, _, gname = R.gpu_status()
            try:
                teil = int(w.teilschritte_schaetzung())             # EF1 (N149): Zwischenschritte/großes Gleiten
            except Exception:                                       # noqa: BLE001
                teil = 1
            z = R.zeit_schaetzen(vox.n_cells, lf, arten, gname, teilschritte=teil)
            txt = "Geschätzte Rechendauer " + R.zeit_text(vox.n_cells, lf, arten, gname, teilschritte=teil) + "."
            if z["t"] > 1800:
                out.append(_item("warnung", "Lange Rechendauer",
                                 txt + " Das dauert über eine halbe Stunde; mit gröberem Netz oder einem Lastfall zuerst "
                                       "prüfen, ob das Modell stimmt."))
            else:
                out.append(_item("hinweis", "Geschätzte Rechendauer", txt))
        except Exception:   # noqa: BLE001
            pass
    return out
