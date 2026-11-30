import pyvista as pv
import numpy as np

# Zell-Arrays des Voxelnetzes (cell_data). Bewusst KEINE point_data: Punktfelder werden in der Anzeige
# als Ergebnisfelder interpoliert und tauchen sonst in Auswahllisten auf.
PART_ARRAY = "part_id"      # Bauteil-Index (Reihenfolge wie MainWindow.cad_parts)
EMPTY_PARTS_KEY = "empty_parts"   # field_data: Indizes (0-basiert) der Bauteile ohne Voxel (nur wenn vorhanden)
FILL_ARRAY = "fill"        # Füllanteil des Voxels (1 = Mittelpunkt im Material, sonst Anteil der Probepunkte)

# VTK_VOXEL-Eckenreihenfolge (Bit 0 = x, Bit 1 = y, Bit 2 = z)
_CORNERS_VTK = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0],
                         [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]], dtype=np.int64)


def _inside_mask(polydata, points):
    """Innen/Außen-Test vieler Punkte gegen ein geschlossenes Oberflächennetz (GPU, Warp)."""
    import warp as wp
    try:
        from src.physics.solver import check_inside_kernel
    except ImportError:
        from physics.solver import check_inside_kernel
    surf = polydata.extract_surface() if not isinstance(polydata, pv.PolyData) else polydata
    surf = surf.triangulate()
    faces = surf.faces.reshape(-1, 4)[:, 1:]
    mesh = wp.Mesh(points=wp.array(surf.points.astype(np.float32), dtype=wp.vec3),
                   indices=wp.array(faces.flatten().astype(np.int32), dtype=int))
    out = wp.zeros(len(points), dtype=wp.int32)
    wp.launch(check_inside_kernel, dim=len(points),
              inputs=[mesh.id, wp.array(np.asarray(points, dtype=np.float32), dtype=wp.vec3), out])
    return out.numpy().astype(bool)


def _base_grid(polydata, pitch):
    """
    Voxel, deren Mittelpunkt im Bauteil liegt (PyVista-Stencil, wie polydata.voxelize): Ursprung (kleinste Ecke),
    Kantenlängen und Gitterindizes ijk >= 0. Direkt aus der Binärmaske – voxelize() wandelt dieselbe Maske über
    threshold() erst in ein UnstructuredGrid, das danach wieder in Indizes zurückgerechnet wurde (Messhalterung 2,6 Mio.
    Voxel: 1,3 s + 0,4 s -> 0,2 s, gleiche Voxel und gleicher Ursprung; h jetzt exakt statt aus float32-Punkten,
    Unterschied ~1e-6 relativ).
    """
    img = polydata.voxelize_binary_mask(spacing=pitch)
    mask = np.asarray(img.point_data["mask"]).reshape(img.dimensions, order="F")
    ijk = np.argwhere(mask > 0).astype(np.int64)
    if len(ijk) == 0:
        raise ValueError("Voxel-Gitter ist leer. Möglicherweise ist die Geometrie ungültig oder zu klein.")
    h = np.asarray(img.spacing, dtype=np.float64)
    lo = ijk.min(axis=0)
    origin = np.asarray(img.origin, dtype=np.float64) - 0.5 * h + lo * h     # Maskenpunkte = Voxelmittelpunkte
    return origin, h, ijk - lo


def _grid_of(voxel_mesh):
    """Gitterursprung, Kantenlängen (hx, hy, hz) und ganzzahlige Indizes ijk aller Voxel (Zellreihenfolge)."""
    cells = voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    pts = voxel_mesh.points
    p0 = pts[cells[:, 0]].astype(np.float64)
    sample = cells[:: max(1, len(cells) // 10000)]
    h = np.median(pts[sample[:, 7]].astype(np.float64) - pts[sample[:, 0]].astype(np.float64), axis=0)
    origin = p0.min(axis=0)
    ijk = np.round((p0 - origin) / h).astype(np.int64)
    return origin, h, ijk


def _partial_ijk(polydata, ijk, origin, h, n_probe=4, min_fraction=None):
    """
    Nachbarvoxel (26er-Nachbarschaft) von ijk, die das Bauteil TEILWEISE berühren (Probe mit n_probe^3 Punkten).
    Rückgabe: (ijk der ergänzten Voxel, deren Füllanteil).

    Umsetzung über ein 3D-Belegungsfeld (regelmäßiges Gitter): Nachbarschaft per morphologischer Dilatation.
    Vorher: 26 Nachbarn je Voxel als Liste + mehrfaches Sortieren (5 Mio. Voxel: ~40 s).
    """
    from scipy import ndimage
    lo = ijk.min(axis=0) - 1                                                            # 1 Voxel Rand
    shape = tuple(int(v) for v in (ijk.max(axis=0) - lo + 2))
    occ = np.zeros(shape, dtype=bool)
    occ[tuple((ijk - lo).T)] = True
    cand = np.argwhere(ndimage.binary_dilation(occ, structure=np.ones((3, 3, 3), dtype=bool)) & ~occ) + lo
    if len(cand) == 0:
        return np.zeros((0, 3), dtype=np.int64), np.zeros(0)
    if min_fraction is None:
        min_fraction = 0.05  # Splitter < 5 % verschlechtern nur die Kondition (25 % getestet: Treppenkerben kehren zurück)
    # Probepunkte direkt auf der GPU erzeugen und zählen (vorher auf der CPU: K x n^3 x 3 float64 erzeugen und
    # kopieren). Gleiche Punkte (Rechenreihenfolge), gleiche Innen/Außen-Abfrage -> bitgleiche Füllanteile.
    try:
        from src.geometry.voxelizer_gpu import partial_fractions
    except ImportError:
        from geometry.voxelizer_gpu import partial_fractions
    frac = partial_fractions(polydata, cand, origin, h, n_probe)
    keep = (frac > 0) & (frac >= min_fraction)
    return cand[keep], frac[keep]


def _build_cells(all_ijk, origin, h, use_gpu=True):
    """
    Knoten und Konnektivität (VTK_VOXEL) für Voxel mit Gitterindizes all_ijk (Zellreihenfolge bleibt erhalten).
    Knotennummerierung entlang der Z-Kurve (Morton, siehe _morton_order) – Zellen vorher mit morton_sort ordnen.
    """
    lo = all_ijk.min(axis=0)
    rel = all_ijk - lo
    nshape = tuple(int(v) for v in (rel.max(axis=0) + 2))
    if use_gpu:
        # GPU-Weg (Doku 44 § 5, S8): dieselbe Knotennummerierung, ~1,9 s -> ~0,2 s bei 2,6 Mio. Voxeln (Messhalterung)
        try:
            try:
                from src.geometry.voxelizer_gpu import build_cells as _build_cells_gpu
            except ImportError:
                from geometry.voxelizer_gpu import build_cells as _build_cells_gpu
            res = _build_cells_gpu(rel, nshape)
        except Exception as e:  # noqa: BLE001 – ohne GPU/Warp: CPU-Weg
            print(f"Hinweis: Knotenaufbau auf der CPU ({e})")
            res = None
        if res is not None:
            return origin + (res[0] + lo) * h, res[1]
    node_occ = np.zeros(nshape, dtype=bool)
    for off in _CORNERS_VTK:
        node_occ[tuple((rel + off).T)] = True
    node_lin = np.flatnonzero(node_occ)
    node_lin = node_lin[np.argsort(morton_codes(np.stack(np.unravel_index(node_lin, nshape), axis=1)), kind="stable")]
    conn = np.empty((len(rel), 8), dtype=np.int64)
    if node_occ.size < 400_000_000:
        # direkte Indextabelle (int32) statt Suche
        node_id = np.full(nshape, -1, dtype=np.int32)
        node_id.ravel()[node_lin] = np.arange(len(node_lin), dtype=np.int32)
        for k, off in enumerate(_CORNERS_VTK):
            conn[:, k] = node_id[tuple((rel + off).T)]
        del node_id
    else:                                                                             # sehr große Hüllquader: speichersparend
        order = np.argsort(node_lin)
        lin_sorted = node_lin[order]
        for k, off in enumerate(_CORNERS_VTK):
            conn[:, k] = order[np.searchsorted(lin_sorted, np.ravel_multi_index(tuple((rel + off).T), nshape))]
    point_ijk = np.stack(np.unravel_index(node_lin, nshape), axis=1) + lo
    points = origin + point_ijk * h
    return points, conn


def _spread_table():
    """Tabelle: 10 Bit -> auf jede dritte Stelle verteilt (Morton-Kodierung)."""
    v = np.arange(1024, dtype=np.uint64)
    out = np.zeros(1024, dtype=np.uint64)
    for b in range(10):
        out |= ((v >> np.uint64(b)) & np.uint64(1)) << np.uint64(3 * b)
    return out


_SPREAD = _spread_table()


def _spread_bits(v):
    """Bits 0..19 von v auf jede dritte Stelle verteilen (zwei Tabellenzugriffe statt Bit-Schleife)."""
    v = np.asarray(v, dtype=np.int64)
    return _SPREAD[v & 1023] | (_SPREAD[(v >> 10) & 1023] << np.uint64(30))


def morton_codes(ijk):
    """Morton-Schlüssel (Z-Kurve) ganzzahliger Gitterkoordinaten 0 <= ijk < 2^20 je Achse."""
    ijk = np.asarray(ijk, dtype=np.int64)
    return _spread_bits(ijk[:, 0]) | (_spread_bits(ijk[:, 1]) << np.uint64(1)) | (_spread_bits(ijk[:, 2]) << np.uint64(2))


def morton_sort(ijk):
    """Permutation, die Gitterzellen ijk entlang der Z-Kurve ordnet (stabil)."""
    ijk = np.asarray(ijk, dtype=np.int64)
    return np.argsort(morton_codes(ijk - ijk.min(axis=0)), kind="stable")


def _make_grid(points, conn, part_id, fill):
    cells_arr = np.hstack([np.full((len(conn), 1), 8, dtype=np.int64), conn]).ravel()
    grid = pv.UnstructuredGrid(cells_arr, np.full(len(conn), pv.CellType.VOXEL, dtype=np.uint8), points)
    grid.cell_data[PART_ARRAY] = np.asarray(part_id, dtype=np.int32)
    grid.cell_data[FILL_ARRAY] = np.asarray(fill, dtype=np.float32)
    return grid


def _single_part(polydata, origin, h, ijk, partial_cells, n_probe=4, min_fraction=None):
    """
    Ein Bauteil: Voxel mit Mittelpunkt im Material (fill = 1) und – für Cut-Cells – alle Nachbarvoxel, die das
    Bauteil TEILWEISE berühren (Probe mit n_probe^3 Punkten, fill = Anteil).

    PyVista übernimmt nur Voxel, deren Mittelpunkt innen liegt. Für Cut-Cells fehlen damit genau die
    Voxel, in denen die Kontur verläuft, aber deren Mittelpunkt außen liegt → die Kontur bleibt dort eine
    Treppe mit einspringenden Ecken (echte Kerben, Spannungsspitzen wachsen mit feinerem Netz).
    Mit der Zusatzschicht schneidet die Cut-Cell-Integration das Gebiet exakt auf die CAD-Kontur zu.
    Zellen und Knoten entlang der Z-Kurve (morton_sort, _build_cells).
    """
    fill = np.ones(len(ijk))
    if partial_cells:
        add, frac = _partial_ijk(polydata, ijk, origin, h, n_probe, min_fraction)
        if len(add):
            ijk = np.vstack([ijk, add])
            fill = np.concatenate([fill, frac])
            print(f"Cut-Cell-Randschicht: {len(add)} teilgefüllte Voxel ergänzt")
    perm = morton_sort(ijk)
    points, conn = _build_cells(ijk[perm], origin, h)
    return _make_grid(points, conn, np.zeros(len(ijk)), fill[perm])


UEBERSCHNEIDUNG_INFO = {}     # KB1: letzte Messung {"voxel": n, "paare": [(a, b, n_voxel, mitte_xyz), …]} für Meldungen
UEBERSCHNEIDUNG_KEY = "ueberschneidung"      # field_data des Voxelnetzes: Zeilen [a, b, Voxel, x, y, z]


def ueberschneidung_texte(voxel_mesh, h, contacts=None, names=None):
    """KB1 (N19): Meldungen (Stufe, Titel, Text) zu sich durchdringenden Bauteilen aus field_data des Voxelnetzes.
    Mit Verbund-Kontakt zwischen den beiden Bauteilen: Hinweis (der Verbund klebt die eingesteckten Flächen fest), sonst
    Warnung (im Überschneidungsgebiet liegt doppelt Werkstoff, ein Kontakt mit Abheben würde dort riesige Drücke zeigen)."""
    try:
        rows = np.asarray(voxel_mesh.field_data[UEBERSCHNEIDUNG_KEY], dtype=np.float64).reshape(-1, 6) \
            if UEBERSCHNEIDUNG_KEY in voxel_mesh.field_data else np.zeros((0, 6))
    except Exception:                                             # noqa: BLE001 – Meldung ist Beigabe
        return []
    vol_h = float(np.prod(np.broadcast_to(np.asarray(h, dtype=np.float64), (3,))))
    out = []
    for a, b, n, x, y, z in rows:
        a, b = int(a), int(b)
        na = names[a] if names and a < len(names) else f"Bauteil {a + 1}"
        nb = names[b] if names and b < len(names) else f"Bauteil {b + 1}"
        arten = {str(c.get("type") or "bonded") for c in contacts or []
                 if {int(c.get("part_a", -1)), int(c.get("part_b", -1))} == {a, b}}
        text = (f"{na} und {nb} durchdringen sich (etwa {n * vol_h:.0f} mm³ um x = {x:.1f}, y = {y:.1f}, z = {z:.1f} mm). "
                "Beide Bauteile haben dort Werkstoff (Ergebnis ohne Loch).")
        if "bonded" in arten:
            out.append(("hinweis", "Bauteile durchdringen sich", text + " Der Verbund-Kontakt klebt sie dort zusammen."))
        else:
            out.append(("warnung", "Bauteile durchdringen sich",
                        text + (" Ohne Verbund sind sie dort nicht verbunden" if not arten else
                                " Ein Kontakt mit Abheben/Gleiten kann eine so tiefe Überschneidung nicht auflösen")
                        + " – Geometrie prüfen (Bohrung vergessen?) oder einen Verbund-Kontakt anlegen."))
    return out


def _ueberschneidung_ergaenzen(part_meshes, origin, h, ijk, ohne=None):
    """KB1 (Doku 59 N19): Voxel im Überschneidungsgebiet zweier Bauteile ergänzen.

    Das Grundgitter (_base_grid) entsteht aus der VEREINIGTEN Oberfläche aller Bauteile; die Innen/Außen-Maske zählt
    Durchstoßpunkte (gerade Zahl = außen). Wo sich zwei Bauteile durchdringen (Stange ohne Bohrung im Block, Flächen
    überdecken sich), liegt ein Voxelmittelpunkt in ZWEI geschlossenen Flächen – die Maske hält ihn für außen, keines
    der Bauteile bekam dort Voxel: Loch im Ergebnis (Prüfbaugruppe: 1144 Flächenpunkte ohne Ergebnis, Testbaugruppe Stab
    Ø8 durch Block 7938). Hier: je Paar sich überlappender Bauteil-Quader alle Gitterpunkte im Überlappungsquader
    gegen beide Bauteile prüfen (GPU) und Mittelpunkte, die in mindestens zwei Bauteilen liegen, ergänzen. Ohne
    Durchdringung bleibt ijk unverändert (bitgleich wie vorher). ohne: Bauteilpaare (frozenset), die NICHT ergänzt werden
    (Gleit-Kontakt: anfängliche Überschneidung soll wie bisher früh mit Meldung abbrechen, KR2/test_kr2 B; die Modellprüfung
    warnt vor der Rechnung). Rückgabe: ijk (ergänzt, ≥ 0)."""
    UEBERSCHNEIDUNG_INFO.clear()
    n_parts = len(part_meshes)
    if n_parts < 2 or len(ijk) == 0:
        return ijk
    h = np.asarray(h, dtype=np.float64)
    hi_ijk = ijk.max(axis=0)
    boxes = [np.array(pm.bounds, dtype=np.float64).reshape(3, 2) for pm in part_meshes]
    extra, paare = [], []
    for a in range(n_parts):
        for b in range(a + 1, n_parts):
            if ohne and frozenset((a, b)) in ohne:
                continue
            lo = np.maximum(boxes[a][:, 0], boxes[b][:, 0])
            hi = np.minimum(boxes[a][:, 1], boxes[b][:, 1])
            if np.any(hi - lo <= 0.5 * h):                   # Quader berühren sich höchstens: keine Durchdringung
                continue
            i0 = np.maximum(np.ceil((lo - origin) / h - 0.5).astype(np.int64), 0)
            i1 = np.minimum(np.floor((hi - origin) / h - 0.5).astype(np.int64), hi_ijk)
            if np.any(i1 < i0):
                continue
            n_box = int(np.prod(i1 - i0 + 1))
            if n_box > 40_000_000:                           # Schutz: sehr großer Überlappungsquader (Speicher)
                print(f"Hinweis: Überschneidungsprüfung Bauteil {a + 1}/{b + 1} übersprungen ({n_box} Gitterpunkte)")
                continue
            g = np.stack(np.meshgrid(*[np.arange(i0[k], i1[k] + 1) for k in range(3)], indexing="ij"),
                         axis=-1).reshape(-1, 3)
            c = origin + (g + 0.5) * h
            in_a = _inside_mask(part_meshes[a], c)
            if not in_a.any():
                continue
            g, c = g[in_a], c[in_a]
            in_b = _inside_mask(part_meshes[b], c)
            if in_b.any():
                extra.append(g[in_b])
                paare.append((a, b, int(in_b.sum()), [float(v) for v in c[in_b].mean(axis=0)]))
    if not extra:
        return ijk
    extra = np.unique(np.vstack(extra), axis=0)
    # nur Voxel, die das Grundgitter nicht schon hat (ungerade Zahl von Bauteilen: Maske war dort schon „innen“)
    dims = hi_ijk + 1
    key = lambda v: (v[:, 0] * dims[1] + v[:, 1]) * dims[2] + v[:, 2]           # noqa: E731
    neu = extra[~np.isin(key(extra), key(ijk))]
    UEBERSCHNEIDUNG_INFO.update({"voxel": int(len(extra)), "neu": int(len(neu)), "paare": paare})
    if len(neu):
        print(f"Baugruppe: Bauteile durchdringen sich – {len(neu)} Voxel im Überschneidungsgebiet ergänzt ("
              + ", ".join(f"Bauteil {a + 1}/{b + 1}: {n} Voxel" for a, b, n, _ in paare) + ")")
        ijk = np.vstack([ijk, neu])
    return ijk


def _voxelize_parts(part_meshes, origin, h, ijk, partial_cells, ueberschneidung_ohne=None):
    """
    Baugruppe: jedes Bauteil im GEMEINSAMEN Gitter (Ursprung/Kanten von base_mesh) mit eigenen Voxeln und Knoten.
    Berühren sich Bauteile, liegen dort Voxel/Knoten beider Bauteile übereinander – die Kopplung übernimmt der
    Kontakt (Solver). Vorher wurde die Baugruppe als EIN Körper voxelisiert: jede Berührung war verklebt und
    Spalte unter einer Voxelkante verschwanden.
    Zellen/Knoten je Bauteil entlang der Z-Kurve (Bauteile nacheinander).
    """
    try:
        from src.physics.solver import points_distance_to_mesh
    except ImportError:
        from physics.solver import points_distance_to_mesh
    ijk = _ueberschneidung_ergaenzen(part_meshes, origin, h, ijk, ohne=ueberschneidung_ohne)
    centers = origin + (ijk + 0.5) * h
    n_parts = len(part_meshes)
    member = np.zeros((len(ijk), n_parts), dtype=bool)
    for p, pm in enumerate(part_meshes):
        b = np.array(pm.bounds, dtype=np.float64).reshape(3, 2)
        box = np.where(np.all((centers >= b[:, 0] - h) & (centers <= b[:, 1] + h), axis=1))[0]
        if len(box):
            member[box, p] = _inside_mask(pm, centers[box])
    # Voxel, deren Mittelpunkt in keinem Bauteil liegt (PyVista-Test weicht minimal ab): dem nächsten Bauteil zuordnen
    orphan = np.where(~member.any(axis=1))[0]
    if len(orphan):
        dist = np.stack([points_distance_to_mesh(pm, centers[orphan]) for pm in part_meshes], axis=1)
        member[orphan, np.argmin(dist, axis=1)] = True

    points_all, conn_all, part_all, fill_all = [], [], [], []
    offset, n_partial = 0, 0
    empty_parts = []
    for p, pm in enumerate(part_meshes):
        ijk_p = ijk[member[:, p]]
        fill_p = np.ones(len(ijk_p))
        if len(ijk_p) == 0:
            print(f"Warnung: Bauteil {p + 1} enthält keinen Voxelmittelpunkt (zu dünn für die Auflösung?)")
            empty_parts.append(p)
            continue
        if partial_cells:
            add, frac = _partial_ijk(pm, ijk_p, origin, h)
            if len(add):
                ijk_p = np.vstack([ijk_p, add])
                fill_p = np.concatenate([fill_p, frac])
                n_partial += len(add)
        perm = morton_sort(ijk_p)
        ijk_p, fill_p = ijk_p[perm], fill_p[perm]
        pts, conn = _build_cells(ijk_p, origin, h)
        points_all.append(pts)
        conn_all.append(conn + offset)
        part_all.append(np.full(len(conn), p))
        fill_all.append(fill_p)
        offset += len(pts)
    if not conn_all:
        raise ValueError("Voxel-Gitter ist leer. Möglicherweise ist die Geometrie ungültig oder zu klein.")
    grid = _make_grid(np.vstack(points_all), np.vstack(conn_all), np.concatenate(part_all), np.concatenate(fill_all))
    if UEBERSCHNEIDUNG_INFO.get("paare"):
        # KB1: Durchdringungen (Bauteil a, b, Voxelzahl, Mitte x, y, z) für Modellprüfung und Meldungen des Lösers
        grid.field_data[UEBERSCHNEIDUNG_KEY] = np.asarray(
            [[a, b, n, *m] for a, b, n, m in UEBERSCHNEIDUNG_INFO["paare"]], dtype=np.float64)
    if empty_parts:
        # Bauteile ohne Voxel an die Modellwarnungen (Anzeige: main.py liest field_data[EMPTY_PARTS_KEY])
        grid.field_data[EMPTY_PARTS_KEY] = np.asarray(empty_parts, dtype=np.int32)
    counts = np.bincount(grid.cell_data[PART_ARRAY], minlength=n_parts)
    print(f"Baugruppe: {n_parts} Bauteile getrennt voxelisiert ({', '.join(str(c) for c in counts)} Voxel"
          + (f", davon {n_partial} Randschicht" if partial_cells else "") + ")")
    return grid


def create_voxel_mesh(polydata: pv.PolyData, resolution: int = 32, partial_cells: bool = False,
                      part_meshes=None, ueberschneidung_ohne=None) -> pv.PolyData:
    """
    Erstellt ein Voxel-Gitter aus einem CAD-Netz mithilfe von PyVista's extrem effizientem
    Voxelizer. Erzeugt direkt ein UnstructuredGrid (Voxel) ohne RAM-raubende Matrizen.

    partial_cells=True (für Cut-Cells): zusätzlich alle Voxel, die das Bauteil nur teilweise berühren.
    part_meshes: Liste der Bauteilnetze (Baugruppe). Ab zwei Bauteilen bekommt jedes Bauteil eigene Voxel und
    Knoten im gemeinsamen Gitter (Zell-Array 'part_id'); polydata ist dann die Vereinigung aller Bauteile.
    """
    import time
    start = time.time()

    bounds = polydata.bounds
    max_extent = max(bounds[1]-bounds[0], bounds[3]-bounds[2], bounds[5]-bounds[4])
    pitch = max_extent / float(resolution)

    print(f"Voxelisiere mit Pitch = {pitch:.4f} mm...")
    origin, h, ijk = _base_grid(polydata, pitch)
    if part_meshes is not None and len(part_meshes) > 1:
        voxel_mesh = _voxelize_parts(part_meshes, origin, h, ijk, partial_cells, ueberschneidung_ohne)
    else:
        voxel_mesh = _single_part(polydata, origin, h, ijk, partial_cells)

    print(f"Voxelisierung abgeschlossen in {time.time() - start:.2f}s ({voxel_mesh.n_cells} Voxel)")

    return voxel_mesh, pitch


def cell_parts(voxel_mesh):
    """Bauteil-Index je Zelle (0 für alte Netze ohne Array)."""
    if PART_ARRAY in voxel_mesh.cell_data:
        return np.asarray(voxel_mesh.cell_data[PART_ARRAY], dtype=np.int64)
    return np.zeros(voxel_mesh.n_cells, dtype=np.int64)


def node_parts(voxel_mesh, cells=None):
    """Bauteil-Index je Knoten (über die Zellen; Knoten ohne Zelle: 0)."""
    if cells is None:
        cells = voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    out = np.zeros(voxel_mesh.n_points, dtype=np.int64)
    out[np.asarray(cells).ravel()] = np.repeat(cell_parts(voxel_mesh), 8)
    return out


def part_stride(ijk, pad=8, align=4096):
    """Versatz D je Bauteil in i-Richtung (Vielfaches von 4096, größer als die Gitterausdehnung)."""
    ijk = np.asarray(ijk, dtype=np.int64)
    span = (int(ijk[:, 0].max() - ijk[:, 0].min()) if len(ijk) else 0) + pad
    return ((span + align - 1) // align) * align


def virtual_ijk(ijk, parts, D=None):
    """
    Gitterindizes je Bauteil in einen eigenen Bereich verschieben: i' = i + Bauteil · D.
    Damit bleiben Bauteile in allen Modulen, die über Gitterschlüssel suchen (Multigrid, Randextrapolation,
    Feldabbildung), getrennt, obwohl sich ihre Voxel räumlich überlagern. D ist ein Vielfaches von 4096,
    damit die Vergröberung (i // 2 über bis zu 12 Ebenen) für alle Bauteile im selben Raster bleibt.
    Rückgabe: (verschobene Indizes, D). Ein Bauteil (alle Indizes 0): unverändert.
    """
    ijk = np.asarray(ijk, dtype=np.int64)
    parts = np.asarray(parts, dtype=np.int64)
    if D is None:
        D = part_stride(ijk)
    if len(ijk) == 0 or parts.max(initial=0) == 0:
        _pruefe_schluesselbereich(ijk, parts, D)
        return ijk, D
    out = ijk.copy()
    out[:, 0] += parts * D
    _pruefe_schluesselbereich(out, parts, D)
    return out, D


KEY_LIMIT = 1 << 20      # Gitterschlüssel: 21 Bit je Achse mit Versatz 2^20 (multigrid._key, field_mapping)


def _pruefe_schluesselbereich(ijk, parts=None, D=None):
    """ValueError, wenn Gitterindizes (inkl. Bauteilversatz) den Schlüsselbereich 0…2^20−1 je Achse verlassen würden –
    sonst würden Schlüssel verschiedener Knoten still zusammenfallen (falsche Nachbarn, falsche Ergebnisse)."""
    if len(ijk) == 0:
        return
    mx = np.asarray(ijk).max(axis=0)
    mn = np.asarray(ijk).min(axis=0)
    if mx.max() >= KEY_LIMIT or mn.min() < -KEY_LIMIT:
        n_p = int(np.max(parts)) + 1 if parts is not None and len(parts) else 1
        raise ValueError(
            f"Das Voxelgitter ist zu groß für die Gitterschlüssel (größter Index {int(mx.max())} bei höchstens "
            f"{KEY_LIMIT - 1} je Achse; {n_p} Bauteil(e), Bauteilversatz {D}). "
            "Auflösung verringern oder die Baugruppe in weniger Bauteile bzw. kleinere Teilbaugruppen aufteilen.")
