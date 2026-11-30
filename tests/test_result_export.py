# testart: cpu
"""Test Variantenablage Format 2 (Knotenfeld) und Ergebnis-Export ([29](../dokumentation/29_ergebnis_export.md)).
Ohne Solver: Ergebnisfelder werden auf echten Voxelnetzen (mit Cut-Cell-Randschicht, auch Baugruppe) synthetisch
vorgegeben. Prüft Kodierung (Fehlergrenze), Speichern/Laden, Ableitbarkeit, Schnitt, Budget der Verfeinerung.
Aufruf: venv\\Scripts\\python.exe tests\\test_result_export.py"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def synthetic_fields(vm, E=210000.0, nu=0.3, prestress=None):
    """Glatte Verschiebung + Spannungstensor an den Knoten, alle Anzeigefelder wie im Hauptfenster."""
    from src.postprocessing.result_snapshot import derive_fields, STRESS_TENSOR, STRAIN_TENSOR
    X = np.asarray(vm.points, dtype=np.float64)
    c = X.mean(axis=0)
    r = X - c
    u = np.stack([1e-3 * r[:, 0] * r[:, 2], -2e-4 * r[:, 1] + 1e-5 * r[:, 0] ** 2, 3e-4 * np.sin(r[:, 0] / 7.0)], axis=1)
    s = np.stack([50 + 3 * r[:, 0] + 0.2 * r[:, 1] ** 2, -20 + 2 * r[:, 2], 10 * np.cos(r[:, 1] / 5.0),
                  5 + r[:, 0] * 0.5, -3 + 0.1 * r[:, 2] ** 2, 2 * np.sin(r[:, 2] / 3.0)], axis=1)
    strain = None
    if prestress is not None:                     # wie Schraubenvorspannung: Anfangsspannung nur in σ
        from src.postprocessing.result_snapshot import strains_from_stresses
        strain = strains_from_stresses(s, E, nu) * 100.0
        s = s + prestress
    d = derive_fields(u, s, E, nu, strain_pct=strain)
    vm.point_data["Verschiebung"] = u
    for k, v in d.items():
        vm.point_data[k] = v
    return vm


def z8_checks():
    """Paket Z8 (v4.2.29): GPU-Abstandstransformation, Mittelfläche der Wand, Spalten in Threads, Ableitung in Blöcken."""
    from scipy import ndimage
    from src.geometry import abstand_gpu as AG, wall_thickness as WT
    from src.postprocessing import field_codec as fc, result_snapshot as RS
    rng = np.random.default_rng(11)

    # 1. Abstandstransformation gegen scipy: Gitterabstand 1 bitgleich, ungleiche Kantenlängen bis auf Rundung
    gleich, rund = True, 0.0
    for shape, p in (((30, 21, 17), 0.7), ((64, 5, 40), 0.9), ((8, 8, 8), 0.5), ((40, 40, 40), 0.98)):
        occ = rng.random(shape) < p
        occ[0] = occ[-1] = False
        occ[:, 0] = occ[:, -1] = False
        occ[:, :, 0] = occ[:, :, -1] = False
        gleich &= np.array_equal(ndimage.distance_transform_edt(occ), AG.distance_transform_edt(occ))
        for samp in ((0.5, 1.0, 2.0), (1.0, 0.25, 0.3)):
            rund = max(rund, float(np.abs(ndimage.distance_transform_edt(occ, sampling=samp)
                                          - AG.distance_transform_edt(occ, sampling=samp)).max()))
    check("EDT auf der GPU: Gitterabstand 1 bitgleich zu scipy", gleich and AG.gpu_verfuegbar() or not AG.gpu_verfuegbar())
    check("EDT auf der GPU: ungleiche Kantenlängen gleich bis auf Rundung (≤ 1e-12)", rund <= 1e-12, f"{rund:.1e}")
    f32 = AG.distance_transform_edt(occ, dtype=np.float32)
    check("EDT auf der GPU: float32 = float32(scipy)",
          f32.dtype == np.float32 and np.array_equal(f32, ndimage.distance_transform_edt(occ).astype(np.float32)))

    # 2. Mittelfläche der Wand (GPU) gegen die scipy-Formel
    ok_w = True
    for shape, p in (((40, 30, 30), 0.8), ((60, 20, 25), 0.95)):
        ijk = np.argwhere(rng.random(shape) < p)
        t_g, i_g = WT.wall_thickness_voxels(ijk)
        lo = ijk.min(axis=0) - 1
        occ = np.zeros(tuple(ijk.max(axis=0) - lo + 2), dtype=bool)
        occ[tuple((ijk - lo).T)] = True
        d = ndimage.distance_transform_edt(occ).astype(np.float32)
        ridge = occ & (d >= ndimage.maximum_filter(d, size=3))
        ok_w &= np.array_equal(t_g, 2.0 * d[ridge] - 0.5) and np.array_equal(i_g, np.argwhere(ridge) + lo)
    check("Wandstärke: Mittelfläche auf der GPU = scipy (Werte und Indizes)", ok_w)

    # 2b. GPU-Speicher: auch bei flachen Feldern (Platte) bleibt die Spitze klein und wird danach zurückgegeben
    # (Fehler in der Erstfassung: Scratch-Puffer ≈ Voxel × längste Achse / kürzeste Achse → 5,8 GB, Modellprüfung blockierte)
    if AG.gpu_verfuegbar():
        import warp as wp
        platte = np.argwhere(np.ones((6, 300, 300), dtype=bool))            # 540 000 Voxel, Achsen 6 : 300 : 300
        wp.synchronize()
        if hasattr(wp, "reset_mempool_used_mem_high"):
            wp.reset_mempool_used_mem_high("cuda:0")
        belegt0 = wp.get_mempool_used_mem_current("cuda:0")
        frei0 = wp.get_device("cuda:0").free_memory
        WT.wall_thickness_voxels(platte)
        hoch = wp.get_mempool_used_mem_high("cuda:0")
        check("Wandstärke GPU: Speicherspitze bei flacher Platte klein (≤ 60 Byte je Feldzelle)",
              hoch - belegt0 <= 60 * 8 * 302 * 302, f"{(hoch - belegt0) / 2 ** 20:.0f} MB")
        check("Wandstärke GPU: Speicher danach zurückgegeben (Pool und freie GPU wie vorher)",
              wp.get_mempool_used_mem_current("cuda:0") == belegt0
              and abs(wp.get_device("cuda:0").free_memory - frei0) < 64 * 2 ** 20,
              f"Pool {wp.get_mempool_used_mem_current('cuda:0') - belegt0} Byte, frei {(frei0 - wp.get_device('cuda:0').free_memory) / 2 ** 20:.0f} MB weniger")

    else:
        import testhelfer
        testhelfer.ausgelassen("Wandstärke GPU: Speicherspitze und Rückgabe (2 Prüfungen)", "keine GPU", pflicht=False)

    # 3. Kodierer: Threads ändern kein Byte; Reihenfolge der Knoten wie lexsort
    ni, nj, nk = 36, 28, 18
    ii, jj, kk = np.meshgrid(np.arange(ni), np.arange(nj), np.arange(nk), indexing="ij")
    ijk = np.stack([ii.ravel(), jj.ravel(), kk.ravel()], axis=1)
    ijk = ijk[rng.random(len(ijk)) > 0.3]
    ijk = ijk[rng.permutation(len(ijk))]
    L = fc.GridLayout(ijk)
    check("GridLayout: Knotenreihenfolge gleich lexsort (j, k, i)",
          np.array_equal(L.order, np.lexsort((ijk[:, 0], ijk[:, 2], ijk[:, 1]))))
    n = len(ijk)
    V = np.stack([np.sin(ijk[:, 0] / 5.0) * 100 + rng.normal(0, 0.1, n), np.cos(ijk[:, 1] / 7.0) * 3e4,
                  rng.normal(size=n) * 1e6, np.where(rng.random(n) > 0.9, np.nan, ijk[:, 2] * 1.5), np.zeros(n),
                  np.full(n, np.nan), ijk[:, 0] * 0.3, ijk[:, 2] * 7.0, rng.normal(size=n)], axis=1)
    steps = np.array([0.02, 6.0, 200.0, 0.01, 1.0, 1.0, 0.1, 0.5, 0.05])
    n0 = fc.THREADS
    try:
        fc.THREADS = 1
        e1 = fc.encode_block(L, V, steps)
        d1 = fc.decode_block(L, e1)
        fc.THREADS = 6
        e6 = fc.encode_block(fc.GridLayout(ijk), V, steps)
        d6 = fc.decode_block(fc.GridLayout(ijk), e6)
    finally:
        fc.THREADS = n0
    same = all(a["dtype"] == b["dtype"] and a["lo"] == b["lo"] and bytes(a["data"]) == bytes(b["data"])
               and ("nan" in a) == ("nan" in b) and (("nan" not in a) or bytes(a["nan"]) == bytes(b["nan"]))
               for a, b in zip(e1, e6))
    check("Kodierer: 1 Thread und 6 Threads erzeugen dieselben Bytes", same)
    check("Dekodierer: 1 Thread und 6 Threads bitgleich", np.array_equal(d1, d6, equal_nan=True))
    err = np.nanmax(np.abs(d6 - V) / steps)
    check("Kodierer: Fehler je Wert höchstens halber Schritt", err <= 0.5 + 1e-9, f"{err:.3f} Schritt")

    # 4. Ableitung in Blöcken = in einem Stück
    m = 2 * RS._DERIVE_CHUNK + 12345
    disp, s = rng.normal(size=(m, 3)), rng.normal(size=(m, 6)) * 100
    s[::97] = np.nan
    nu_f = np.where(rng.random(m) > 0.5, 0.33, 0.3)
    a = RS._derive_chunk(disp, s, 113800.0, 0.342)
    b = RS._derive_all(disp, s, 113800.0, 0.342)
    c = RS._derive_chunk(disp, s, np.where(nu_f > 0.31, 70000.0, 210000.0), nu_f)
    d = RS._derive_all(disp, s, np.where(nu_f > 0.31, 70000.0, 210000.0), nu_f)
    eq = lambda x, y: set(x) == set(y) and all(np.array_equal(x[k], y[k], equal_nan=True) for k in x)       # noqa: E731
    check("Ableitung der Anzeigefelder: Blöcke auf Threads bitgleich (Werkstoff Zahl und je Knoten)", eq(a, b) and eq(c, d))


def main():
    import pyvista as pv
    import src.postprocessing.field_codec as fc
    import src.postprocessing.result_snapshot as rs
    from src.postprocessing.result_snapshot import ResultStore, principal_values
    from src.geometry.voxelizer import create_voxel_mesh
    from src.physics.field_mapping import build_result_surface, refine_by_value
    work = tempfile.mkdtemp(prefix="fem_export_")
    try:
        rng = np.random.default_rng(3)

        # ---------------------------------------------------------------- 1) Kodierung
        g = np.argwhere(np.ones((23, 17, 11), dtype=bool))
        g = g[(np.linalg.norm(g - [11, 8, 5], axis=1) < 9) & ~((g[:, 0] > 14) & (g[:, 1] < 5))]   # Loch, Kerbe
        gi = g[rng.permutation(len(g))]                     # Knotenreihenfolge beliebig
        L = fc.GridLayout(gi)
        n = L.n
        V = np.stack([np.sin(gi[:, 0] / 3.0) * 100, gi[:, 1] ** 2 * 0.5, rng.normal(size=n) * 1e3,
                      np.full(n, 7.0), 1e9 + gi[:, 2] * 1e6], axis=1)
        V[5, 0] = np.nan
        V[::7, 2] = np.nan
        steps = np.array([0.01, 0.001, 0.5, 1.0, 10.0])
        D = fc.decode_block(L, fc.encode_block(L, V, steps))
        fin = np.isfinite(V)
        err = np.max(np.abs(np.where(fin, D - V, 0)) / steps)
        check("Kodierung: Fehler <= halber Schritt (glatt, Rauschen, konstant, groß)", err <= 0.5 + 1e-9, f"{err:.4f}")
        check("Kodierung: NaN-Muster erhalten", np.array_equal(fin, np.isfinite(D)))
        q = rng.integers(-2**40, 2**40, size=(n, 2))
        check("Kodierung: Ganzzahlen exakt (64-Bit-Reste)", np.array_equal(L.reconstruct(L.residuals(q)), q))
        E0 = fc.GridLayout(np.zeros((0, 3), dtype=np.int64))
        check("Kodierung: leeres Gitter", fc.decode_block(E0, fc.encode_block(E0, np.zeros((0, 2)), [1, 1])).shape == (0, 2))

        lo, shape, bits = fc.encode_occupancy(gi)
        back = fc.decode_occupancy(lo, shape, bits)
        check("Belegung: Bitmaske exakt", np.array_equal(back, gi[fc.occupancy_order(gi)]))

        sph = pv.Sphere(radius=20, theta_resolution=60, phi_resolution=40).triangulate()
        qp, plo, phi = rs._quantize(np.asarray(sph.points))
        tri = sph.faces.reshape(-1, 4)[:, 1:]
        qp2, tri2 = fc.decode_mesh(fc.encode_mesh(qp, tri))
        same = sorted(map(tuple, np.sort(qp[tri].reshape(len(tri), -1).reshape(-1, 3, 3), axis=1).reshape(len(tri), -1).tolist())) == \
            sorted(map(tuple, np.sort(qp2[tri2].reshape(len(tri2), -1).reshape(-1, 3, 3), axis=1).reshape(len(tri2), -1).tolist()))
        check("Dreiecksnetz: gleiche Dreiecke nach Kodierung", same and len(qp2) == len(qp))

        t = rng.normal(size=(50000, 6)) * 100
        t[:10, 3:] = 0                                        # Diagonaltensoren, doppelte Eigenwerte
        t[10:20] = [5, 5, 5, 0, 0, 0]
        T = np.zeros((len(t), 3, 3))
        for a, (i, j) in enumerate([(0, 0), (1, 1), (2, 2), (0, 1), (1, 2), (0, 2)]):
            T[:, i, j] = T[:, j, i] = t[:, a]
        ref = np.linalg.eigvalsh(T)[:, ::-1]
        dev = np.max(np.abs(principal_values(t) - ref)) / np.ptp(ref)
        check("Hauptwerte: geschlossene Formel = eigvalsh", dev < 1e-10, f"{dev:.1e}")

        # ---------------------------------------------------------------- 2) Speichern/Laden ein Bauteil
        part = pv.Cylinder(radius=10, height=30, resolution=48).triangulate().clean()   # gekrümmt: Cut-Cells
        vm, pitch = create_voxel_mesh(part, resolution=24, partial_cells=True)
        synthetic_fields(vm)
        store = ResultStore(os.path.join(work, "varianten"))
        model = os.path.join(work, "m.stl")
        part.save(model)
        vid = store.add(None, "A", E=210000.0, nu=0.3, setup={"cad_path": "x"}, model_file=model, voxel_mesh=vm,
                        part_meshes=[part], materials=[(210000.0, 0.3)], pitch=pitch)
        meta = store.meta(vid)
        cols = {c["name"] for c in meta["columns"]}
        check("Format 2: nur Verschiebung + Spannungstensor gespeichert",
              meta["format"] == 2 and cols == {"Verschiebung"} | set(rs.STRESS_TENSOR) and not meta["strain_stored"],
              sorted(cols))
        files = sorted(os.listdir(store.geom_dir))
        check("Format 2: Voxel- und CAD-Datei in _geometrie", len(files) == 2 and files[0].startswith("cad_")
              and files[1].startswith("vox_"), files)
        surf, m2 = store.load(vid)
        grid = m2["volume"].grid
        check("Laden: Voxelnetz gleich groß", grid.n_cells == vm.n_cells and grid.n_points == vm.n_points,
              f"{grid.n_cells}/{vm.n_cells}")
        # Knotenwerte über die Koordinaten zuordnen
        key = lambda P: np.lexsort(np.round(np.asarray(P) / (pitch * 1e-3)).T[::-1])
        a, b = key(vm.points), key(grid.points)
        worst = 0.0
        for c, col in enumerate(meta["columns"]):
            orig = np.asarray(vm.point_data[col["name"]])
            orig = orig[:, col["comp"]] if col["comp"] is not None else orig
            new = np.asarray(grid.point_data[col["name"]])
            new = new[:, col["comp"]] if col["comp"] is not None else new
            worst = max(worst, float(np.max(np.abs(new[b] - orig[a]))) / meta["encoding"][0][c]["step"])
        check("Laden: Knotenwerte bis auf halben Schritt (+float32)", worst <= 0.51, f"{worst:.3f} Schritte")
        check("Laden: Fläche mit allen Anzeigefeldern", all(k in surf.point_data for k in vm.point_data.keys()),
              f"{len(surf.point_data.keys())} Felder")
        ref, _, _ = build_result_surface([part], vm, pitch, sub_budget=rs.COMPARE_SUB_BUDGET,
                                         refine_budget=rs.COMPARE_REFINE_BUDGET)
        f = "Spannung Von-Mises (MPa)"
        span = np.ptp(ref.point_data[f])
        dmax = abs(np.nanmax(surf.point_data[f]) - np.nanmax(ref.point_data[f])) / span
        check("Laden: Maximum Von-Mises wie Fläche aus dem Original", dmax < 1e-3, f"{dmax:.1e} der Spanne")
        for fn in ("Hauptspannung S1 (MPa)", "Dehnung Von-Mises (%)", "Verschiebung (mm)"):
            dd = abs(np.nanmax(surf.point_data[fn]) - np.nanmax(ref.point_data[fn])) / max(np.ptp(ref.point_data[fn]), 1e-30)
            check(f"Laden: Maximum {fn}", dd < 1e-3, f"{dd:.1e}")
        clipped, cap = m2["volume"].section(surf, [0, 0, 1], surf.center, 0.0, "Hauptspannung S1 (MPa)")
        check("Schnitt: Außenfläche halbiert, Schnittfläche mit Werten",
              cap is not None and cap.n_cells > 0 and np.isfinite(cap.point_data["Hauptspannung S1 (MPa)"]).all()
              and 0.3 * surf.n_cells < clipped.n_cells < 0.7 * surf.n_cells, f"{clipped.n_cells}/{surf.n_cells}")
        clipped, cap = m2["volume"].section(surf, [1, 0, 0], surf.center, 50.0, "Spannung Von-Mises (MPa)")
        check("Schnitt: verformt (Skalierung 50)", cap is not None and "Verschiebung" in cap.point_data)

        # gleiche Geometrie, andere Last -> Geometriedateien werden geteilt
        vm2 = synthetic_fields(vm.copy(), prestress=None)
        for k in list(vm2.point_data.keys()):
            vm2.point_data[k] = np.asarray(vm2.point_data[k]) * 2.0
        vid2 = store.add(None, "B", E=210000.0, nu=0.3, voxel_mesh=vm2, part_meshes=[part],
                         materials=[(210000.0, 0.3)], pitch=pitch)
        check("Gleiche Geometrie: _geometrie unverändert (2 Dateien)", len(os.listdir(store.geom_dir)) == 2)
        # Varianten gleicher Geometrie teilen Netz, Feldabbildung und Unterteilung (SB); die Felder bleiben eigen
        fvm = "Spannung Von-Mises (MPa)"
        sA, mA = store.load(vid)
        maxA = float(np.nanmax(sA.point_data[fvm]))
        sB, mB = store.load(vid2)
        vA, vB = mA["volume"], mB["volume"]
        check("Gleiche Geometrie: Feldabbildung und Netzpunkte geteilt",
              vA.mapper is vB.mapper and np.shares_memory(vA.grid.points, vB.grid.points))
        check("Gleiche Geometrie: Felder eigen (B = 2 × A, A unverändert)",
              abs(float(np.nanmax(sB.point_data[fvm])) / maxA - 2.0) < 1e-3
              and float(np.nanmax(sA.point_data[fvm])) == maxA,
              f"{float(np.nanmax(sB.point_data[fvm])) / maxA:.4f}")
        store.remove(vid)
        check("Löschen: geteilte Geometrie bleibt", len(os.listdir(store.geom_dir)) == 2)
        store.remove(vid2)
        check("Löschen: letzte Variante räumt _geometrie auf", len(os.listdir(store.geom_dir)) == 0)

        # ---------------------------------------------------------------- 3) Vorspannung: Dehnung nicht ableitbar
        vm3 = synthetic_fields(vm.copy(), prestress=np.array([300.0, 0, 0, 0, 0, 0]))
        vid3 = store.add(None, "Vorspannung", E=210000.0, nu=0.3, voxel_mesh=vm3, part_meshes=[part],
                         materials=[(210000.0, 0.3)], pitch=pitch)
        m3 = store.meta(vid3)
        check("Vorspannung: Dehnungstensor mitgespeichert", m3["strain_stored"]
              and set(rs.STRAIN_TENSOR) <= {c["name"] for c in m3["columns"]})
        s3, _ = store.load(vid3)
        r3, _, _ = build_result_surface([part], vm3, pitch, sub_budget=rs.COMPARE_SUB_BUDGET,
                                        refine_budget=rs.COMPARE_REFINE_BUDGET)
        fn = "Dehnung XX (%)"
        dd = abs(np.nanmax(s3.point_data[fn]) - np.nanmax(r3.point_data[fn])) / np.ptp(r3.point_data[fn])
        check("Vorspannung: Dehnung XX wie im Original", dd < 1e-3, f"{dd:.1e}")

        # ---------------------------------------------------------------- 4) Baugruppe, zwei Werkstoffe, Kontakt
        a = pv.Box(bounds=(0, 20, 0, 10, 0, 5)).triangulate()
        b = pv.Box(bounds=(5, 15, 2, 8, 5, 12)).triangulate()
        vma, pa = create_voxel_mesh(a.merge(b), resolution=20, partial_cells=True, part_meshes=[a, b])
        synthetic_fields(vma)
        from src.geometry.voxelizer import node_parts
        npart = node_parts(vma)
        E_n, nu_n = np.where(npart == 0, 210000.0, 70000.0), np.where(npart == 0, 0.3, 0.33)
        from src.postprocessing.result_snapshot import derive_fields, STRESS_TENSOR
        d = derive_fields(np.asarray(vma.point_data["Verschiebung"]),
                          np.stack([vma.point_data[k] for k in STRESS_TENSOR], axis=1), E_n, nu_n)
        for k, v in d.items():
            vma.point_data[k] = v
        contact = {"slave_points": np.array([[10.0, 5.0, 5.0]]), "master_points": np.array([[10.0, 5.0, 5.0]]),
                   "slave_part": np.array([1]), "master_part": np.array([0]), "pressure": np.array([12.5]),
                   "shear": np.array([1.5]), "gap": np.array([0.0]), "has_normal": np.array([True])}
        vid4 = store.add(None, "Baugruppe", E=210000.0, nu=0.3, voxel_mesh=vma, part_meshes=[a, b],
                         materials=[(210000.0, 0.3), (70000.0, 0.33)], pitch=pa, contact=contact)
        m4 = store.meta(vid4)
        check("Baugruppe: Werkstoffe je Bauteil, Dehnung ableitbar", not m4["strain_stored"] and len(m4["encoding"]) == 2)
        s4, mm4 = store.load(vid4)
        check("Baugruppe: Bauteil je Punkt und Kontaktdruck auf der Fläche",
              "_part" in s4.point_data and np.nanmax(s4.point_data["Kontaktdruck (MPa)"]) == 12.5)
        g4 = mm4["volume"].grid
        check("Baugruppe: Knoten beider Bauteile getrennt", g4.n_points == vma.n_points, f"{g4.n_points}/{vma.n_points}")
        cl, cp = mm4["volume"].section(s4, [0, 1, 0], [10, 5.01, 6], 0.0, "Spannung Von-Mises (MPa)")
        check("Baugruppe: Schnitt durch beide Bauteile", cp is not None and set(np.unique(cp.point_data["_part"])) == {0.0, 1.0})

        # ---------------------------------------------------------------- 5) Format 1 bleibt lesbar
        from src.postprocessing.result_snapshot import build_compare_surface
        old = build_compare_surface([part], vm, pitch)
        vid5 = store.add(old, "alt", E=210000.0, nu=0.3)
        s5, m5 = store.load(vid5)
        check("Format 1: weiterhin speicher- und ladbar", m5["format"] == 1 and "volume" not in m5
              and "Spannung Von-Mises (MPa)" in s5.point_data)

        # ---------------------------------------------------------------- 6) Verfeinerung bei knappem Budget
        flat = pv.Plane(i_resolution=60, j_resolution=60, i_size=100, j_size=100).triangulate()
        def val(p):
            return np.tanh(np.asarray(p)[:, :1] / 3.0)              # steiler Sprung bei x = 0
        n0 = flat.n_cells
        r = refine_by_value(flat, val, min_edge=0.1, tol=0.01, max_triangles=int(n0 * 1.3))
        check("Verfeinerung: Budget kleiner als nötig -> trotzdem verfeinert, Budget eingehalten",
              n0 < r.n_cells <= int(n0 * 1.3), f"{n0} -> {r.n_cells}")
        r = refine_by_value(flat, val, min_edge=0.1, tol=0.01, max_triangles=n0 - 10)
        check("Verfeinerung: Netz schon über dem Budget -> unverändert", r.n_cells == n0)

        # GPU-Weg der Verfeinerung (S7) und des Knotenaufbaus (S8) liefern dieselben Punkte/Dreiecke wie der CPU-Weg
        flat2 = pv.Plane(i_resolution=110, j_resolution=110, i_size=100, j_size=100).triangulate()   # > GPU-Schwelle
        n2 = flat2.n_cells
        for tag, budget in (("Budget reicht", 4 * n2), ("Budget knapp", int(n2 * 1.3))):
            rg = refine_by_value(flat2, val, min_edge=0.1, tol=0.01, max_triangles=budget)
            rc = refine_by_value(flat2, val, min_edge=0.1, tol=0.01, max_triangles=budget, use_gpu=False)
            check(f"Verfeinerung GPU = CPU ({tag})", rg.n_cells > n2 and np.array_equal(rg.points, rc.points)
                  and np.array_equal(rg.faces, rc.faces), f"{n2} -> {rg.n_cells}")
        from src.geometry import voxelizer as vxm
        ci = np.random.default_rng(5).integers(-20, 25, size=(8000, 3))
        ci = ci[vxm.morton_sort(ci)]
        pg, cg = vxm._build_cells(ci, np.array([1.0, 2.0, 3.0]), np.full(3, 0.5), use_gpu=True)
        pc, cc = vxm._build_cells(ci, np.array([1.0, 2.0, 3.0]), np.full(3, 0.5), use_gpu=False)
        check("Knotenaufbau GPU = CPU (Punkte, Konnektivität)", np.array_equal(pg, pc) and np.array_equal(cg, cc),
              f"{len(pc)} Knoten")

        # ---------------------------------------------------------------- 7) Schnitt im Vergleichsfenster (v3.7.1)
        # Bedienung wie im Hauptfenster: Knöpfe an/Aus und bearbeiten, Werkzeug in jeder Ansicht, echte Mausereignisse
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from src.postprocessing.compare_window import CompareWindow
        app = QApplication.instance() or QApplication(sys.argv)
        cw = CompareWindow(store.dir)
        cw.show()
        for i in range(cw.list.count()):                          # Format 2 (Vorspannung) und Format 1 (alt)
            it = cw.list.item(i)
            if it.data(Qt.UserRole) in (vid3, vid5):
                it.setCheckState(Qt.Checked)
        app.processEvents()
        cw.field_combo.setCurrentText("Spannung Von-Mises (MPa)")
        check("Vergleich Schnitt: Knöpfe wie im Hauptfenster",
              cw.clip_action_btn.text() == "Schnitt" and cw.clip_edit_btn.text() == "Schnitt bearbeiten"
              and not cw.clip_edit_btn.isEnabled())
        cam0 = np.array(cw.plotter.renderers[0].GetActiveCamera().GetPosition())
        cw.clip_action_btn.setChecked(True)
        app.processEvents()
        n_full = [store.load(v)[0].n_cells for v in (vid3, vid5)]
        caps = [v["cap"] for v in cw._views]
        check("Vergleich Schnitt an: Werkzeug in jeder Ansicht, Schnittfläche nur bei Format 2",
              len(cw._gizmos) == 2 and cw.clip_edit_btn.isEnabled() and sum(c is not None for c in caps) == 1,
              f"{len(cw._gizmos)} Werkzeuge, Schnittflächen {[c is not None for c in caps]}")
        n_cut = [v["actor"].mapper.GetInput().GetNumberOfCells() for v in cw._views]
        check("Vergleich Schnitt an: Außenflächen aufgeschnitten (Ebene mittig)",
              len(n_cut) == 2 and all(0.3 * a < b < 0.7 * a for a, b in zip(n_full, n_cut)), f"{n_cut} von {n_full}")
        cam1 = np.array(cw.plotter.renderers[0].GetActiveCamera().GetPosition())
        check("Vergleich Schnitt an: Blickrichtung bleibt", np.allclose(cam0, cam1), f"{cam1 - cam0}")
        # (v3.8.0) Min/Max-Fähnchen je Ansicht: Extrem der angezeigten Außenfläche + Schnittfläche dieser Ansicht
        f_vm = "Spannung Von-Mises (MPa)"
        okmm = cw.minmax_btn.isChecked() and len(cw._views) == 2
        for v in cw._views:
            vals = [np.asarray(v["actor"].mapper.GetInput().GetPointData().GetArray(f_vm))]
            if v["cap"] is not None:
                vals.append(np.asarray(v["cap"].mapper.GetInput().GetPointData().GetArray(f_vm)))
            allv = np.concatenate([x for x in vals if x is not None])
            okmm &= (len(v["markers"]) == 4 and np.isclose(v["extremes"]["max"][1], np.nanmax(allv))
                     and np.isclose(v["extremes"]["min"][1], np.nanmin(allv)))
        check("Vergleich Min/Max: Fähnchen je Ansicht am Extrem von Außen- und Schnittfläche", okmm,
              [round(v["extremes"]["max"][1], 2) for v in cw._views])

        # Pfeil der Ebenennormale im ersten Bild greifen und ziehen (echte Mausereignisse über den Interaktor);
        # offscreen hat das VTK-Fenster sonst die Größe 0x0 (Klickkoordinaten wären bedeutungslos)
        cw.resize(1500, 900)
        app.processEvents()
        sz = cw.plotter.interactor.size()
        cw.plotter.ren_win.SetSize(sz.width(), sz.height())
        cw.plotter.render()
        gz = cw._gizmos[0]
        iren = cw.plotter.iren.interactor
        o0 = np.array(cw.clip_plane.GetOrigin())
        p_tip = gz._to_display(gz.o + gz.R[:, 2] * gz.size * 0.7)
        p_end = gz._to_display(gz.o + gz.R[:, 2] * gz.size * 1.4)
        def mouse(ev, p):
            iren.SetEventPosition(int(round(p[0])), int(round(p[1])))
            iren.InvokeEvent(ev)
        mouse("MouseMoveEvent", p_tip)
        mouse("LeftButtonPressEvent", p_tip)
        grabbed = gz.dragging
        mouse("MouseMoveEvent", (p_tip + p_end) / 2)
        mouse("MouseMoveEvent", p_end)
        preview = all(v["actor"].mapper.GetNumberOfClippingPlanes() == 1 for v in cw._views) and \
            all(v["cap"] is None or not v["cap"].GetVisibility() for v in cw._views)
        other_follows = np.allclose(cw._gizmos[1].origin, cw._gizmos[0].origin)
        mouse("LeftButtonReleaseEvent", p_end)
        for _ in range(3):
            app.processEvents()                                    # exakter Schnitt nach dem Loslassen (singleShot)
        o1 = np.array(cw.clip_plane.GetOrigin())
        moved = float(np.dot(o1 - o0, np.array(cw.clip_plane.GetNormal())))
        check("Vergleich Schnitt: Pfeil greifen und ziehen verschiebt die Ebene (Kamera dreht nicht)",
              grabbed and moved > 0.1 * gz.size, f"gegriffen {grabbed}, verschoben {moved:.3f} mm")
        check("Vergleich Schnitt: beim Ziehen GPU-Vorschau in allen Ansichten, zweites Werkzeug folgt",
              preview and other_follows)
        n_cut2 = [v["actor"].mapper.GetInput().GetNumberOfCells() for v in cw._views]
        check("Vergleich Schnitt: nach dem Loslassen exakt neu geschnitten, Schnittfläche wieder da",
              all(a != b for a, b in zip(n_cut, n_cut2)) and len(cw._gizmos) == 2
              and sum(v["cap"] is not None for v in cw._views) == 1
              and all(v["actor"].mapper.GetNumberOfClippingPlanes() == 0 for v in cw._views), f"{n_cut} -> {n_cut2}")
        cam2 = np.array(cw.plotter.renderers[0].GetActiveCamera().GetPosition())
        check("Vergleich Schnitt: Blickrichtung bleibt nach dem Neuschnitt", np.allclose(cam1, cam2))

        # Drehen: schräge Ebene wie mit dem Bogen (Werkzeug meldet Normale/Punkt), beide Ansichten folgen
        nrm = np.array([1.0, 1.0, 0.0]) / np.sqrt(2.0)
        cw._on_clip_plane_changed(nrm, np.array(cw.store.load(vid3)[0].center), True)
        for _ in range(3):
            app.processEvents()
        check("Vergleich Schnitt: schräge Ebene (gedreht) in allen Ansichten",
              np.allclose(cw._gizmos[1].normal, nrm) and np.allclose(cw._gizmos[0].normal, nrm)
              and sum(v["cap"] is not None for v in cw._views) == 1)
        cw.clip_edit_btn.setChecked(False)
        check("Vergleich Schnitt: 'bearbeiten' aus blendet das Werkzeug aus, Schnitt bleibt",
              all(not g.visible for g in cw._gizmos) and sum(v["cap"] is not None for v in cw._views) == 1)
        cw.minmax_btn.setChecked(False)
        app.processEvents()
        check("Vergleich Min/Max aus: keine Fähnchen", all(not v["markers"] for v in cw._views))
        cw.clip_action_btn.setChecked(False)
        app.processEvents()
        n_off = [v["actor"].mapper.GetInput().GetNumberOfCells() for v in cw._views]
        check("Vergleich Schnitt aus: volle Flächen, kein Werkzeug, keine Schnittfläche",
              n_off == n_full and not cw._gizmos and all(v["cap"] is None for v in cw._views)
              and not cw.clip_edit_btn.isEnabled(), f"{n_off}")

        # ---------------------------------------------------------------- 8) Pfad im Vergleichsfenster (v3.12.0)
        # Zylinder entlang x (|x| ≤ 15); Strecke x = −20 … 20 auf der Achse der Knotenmittel: σxx = 350 + 3·(x − cx)
        # + 0,2·(y − cy)² (Vorspannung 300) – linear in x, also bis auf Kodierung und den y-Anteil exakt interpolierbar
        import vtk
        from src.postprocessing.path_chart import save_path_csv, PATH_SAMPLES
        c3 = np.asarray(vm.points, dtype=np.float64).mean(axis=0)
        p0, p1 = np.array([-20.0, c3[1], c3[2]]), np.array([20.0, c3[1], c3[2]])
        s_, series, notes = cw.path_values(p0, p1, "Spannung XX (MPa)")
        check("Vergleich Pfad: eine Kurve je Variante im Format 2, Format 1 mit Hinweis",
              len(series) == 1 and series[0][0] == "Vorspannung" and len(notes) == 1 and "älteres Format" in notes[0],
              f"{[n for n, _ in series]} {notes}")
        v_ = series[0][1]
        xq = p0[0] + s_ / s_[-1] * (p1[0] - p0[0])
        fin = np.isfinite(v_)
        # im Bauteil (|x| ≤ 15); dahinter, noch im angeschnittenen Randvoxel, gilt der Randwert (wie im Hauptfenster)
        inside = fin & (np.abs(xq) <= 15.0)
        err = float(np.max(np.abs(v_[inside] - (350.0 + 3.0 * (xq[inside] - c3[0]))))) if inside.any() else np.inf
        check("Vergleich Pfad: Werte durch das Material wie vorgegeben (±0,15 MPa)",
              err < 0.15 and inside.sum() > 0.7 * len(xq), f"{err:.3f} MPa, {inside.sum()} Punkte")
        check("Vergleich Pfad: außerhalb des Voxelnetzes keine Werte (Lücke an beiden Enden)",
              not fin[0] and not fin[-1] and np.all(np.abs(xq[fin]) <= 15.0 + pitch + 1e-9),
              f"{fin.mean():.3f} auf dem Material")
        csv = os.path.join(work, "pfad_vergleich.csv")
        save_path_csv(csv, s_, series, "Spannung XX (MPa)", p0, p1)
        lines = open(csv, encoding="utf-8").read().splitlines()
        check("Vergleich Pfad: CSV mit einer Spalte je Variante", len(lines) == 2 + PATH_SAMPLES
              and lines[1].endswith(";Vorspannung"), lines[1])

        # per Rechtsklick in der ersten Ansicht: zwei sichtbare Punkte der Fläche (echte Mausereignisse)
        cw.field_combo.setCurrentText("Spannung Von-Mises (MPa)")
        cw.path_btn.setChecked(True)
        app.processEvents()
        sz = cw.plotter.interactor.size()
        cw.plotter.ren_win.SetSize(sz.width(), sz.height())
        cw.plotter.render()
        v0 = cw._views[0]
        ren0 = v0["ren"]
        P = pv.wrap(v0["actor"].mapper.GetInput()).points
        cam = np.array(ren0.GetActiveCamera().GetPosition())
        i0 = int(np.argmin(np.linalg.norm(P - cam, axis=1)))
        far = np.abs(P[:, 0] - P[i0, 0]) > 8.0
        d = np.linalg.norm(P - cam, axis=1)
        i1 = int(np.where(far)[0][np.argmin(d[far])])
        iren = cw.plotter.iren.interactor
        def disp(X):
            co = vtk.vtkCoordinate()
            co.SetCoordinateSystemToWorld()
            co.SetValue(*X)
            return co.GetComputedDoubleDisplayValue(ren0)
        for X in (P[i0], P[i1]):
            q = disp(X)
            iren.SetEventPosition(int(round(q[0])), int(round(q[1])))
            iren.InvokeEvent("RightButtonPressEvent")
            iren.InvokeEvent("RightButtonReleaseEvent")
        app.processEvents()
        got = cw._path_last
        dpick = max(float(np.linalg.norm(got[3] - P[i0])), float(np.linalg.norm(got[4] - P[i1]))) if got else np.inf
        check("Vergleich Pfad per Rechtsklick: Diagramm mit Kurve, Punkte auf der Fläche, Markierung in jeder Ansicht",
              cw._path_dialog is not None and cw._path_dialog.isVisible() and got is not None and len(got[1]) == 1
              and dpick < 0.6 and len(cw._path_actors) == 2 * len(cw._views), f"Abstand {dpick:.3f} mm")
        cw.path_btn.setChecked(False)
        check("Vergleich Pfad aus: Markierungen weg", not cw._path_actors and not cw._path_points)

        # ---------------------------------------------------------------- 9) v4.2.17: Ergebnisart je Ansicht (I3.4),
        # Differenzbild (F10), Pfad entlang der Schnittfläche
        vmA = synthetic_fields(vm.copy())
        vmB = synthetic_fields(vm.copy())
        for k_ in list(vmB.point_data.keys()):
            vmB.point_data[k_] = np.asarray(vmB.point_data[k_]) * 2.0
        vidA = store.add(None, "DA", E=210000.0, nu=0.3, voxel_mesh=vmA, part_meshes=[part],
                         materials=[(210000.0, 0.3)], pitch=pitch)
        vidB = store.add(None, "DB", E=210000.0, nu=0.3, voxel_mesh=vmB, part_meshes=[part],
                         materials=[(210000.0, 0.3)], pitch=pitch)
        cw.reload_list()

        def haken(ids_):
            cw.list.blockSignals(True)
            for i_ in range(cw.list.count()):
                it_ = cw.list.item(i_)
                if it_.data(Qt.UserRole) is not None:
                    it_.setCheckState(Qt.Checked if it_.data(Qt.UserRole) in ids_ else Qt.Unchecked)
            cw.list.blockSignals(False)
            cw.refresh_views()
            app.processEvents()
        haken([vidA])
        f_vm, f_u = "Spannung Von-Mises (MPa)", "Verschiebung (mm)"
        cw.field_combo.setCurrentText(f_vm)
        cw.minmax_btn.setChecked(True)
        cw.per_view.setChecked(True)
        cw.view_fields[1].setCurrentText(f_u)
        app.processEvents()
        sA_, _ = cw._get(vidA)
        rng_ok = len(cw._views) == 2 and [v["field"] for v in cw._views] == [f_vm, f_u]
        for v in cw._views:
            rng_ok &= np.allclose(v["actor"].mapper.scalar_range, (np.nanmin(sA_.point_data[v["field"]]),
                                                                    np.nanmax(sA_.point_data[v["field"]])), rtol=1e-4)
        check("Ergebnisart je Ansicht: dieselbe Rechnung zweimal, je Ansicht eigene Ergebnisart und Farbskala",
              rng_ok and len(cw.plotter.scalar_bars) == 2 and cw.view_box.isVisibleTo(cw),
              f"{[v['field'] for v in cw._views]}, {len(cw.plotter.scalar_bars)} Farbbalken")
        s_, series, notes = cw.path_values(p0, p1)
        check("Ergebnisart je Ansicht: Pfad liefert je Ansicht eine Kurve mit Ergebnisart in der Bezeichnung",
              len(series) == 2 and all("·" in n_ for n_, _ in series)
              and {n_.split(" · ")[1] for n_, _ in series} == {f_vm, f_u}, [n_ for n_, _ in series])
        cw.per_view.setChecked(False)
        haken([vidA, vidB])
        cw.diff_cb.setChecked(True)
        app.processEvents()
        sB_, _ = cw._get(vidB)
        dv = cw._views[2] if len(cw._views) == 3 else None
        d_ok = dv is not None and dv["diff"]
        if d_ok:
            dif = np.asarray(dv["surf"].point_data[f_vm], dtype=float)           # B = 2·A → Differenz = A
            ref_ = np.asarray(sA_.point_data[f_vm], dtype=float)
            d_ok = len(dif) == len(ref_) and np.nanmax(np.abs(dif - ref_)) < 2e-3 * np.nanmax(np.abs(ref_))
            lo_, hi_ = dv["actor"].mapper.scalar_range
            d_ok &= abs(lo_ + hi_) < 1e-9 * max(abs(hi_), 1.0) and hi_ > 0
        check("Differenzbild: dritte Ansicht = Variante B minus A (hier B = 2·A → A), Skala symmetrisch um 0", d_ok,
              "" if dv is None else f"{dv['actor'].mapper.scalar_range}")
        haken([vidA, vid5])
        check("Differenzbild: nicht möglich bei älterem Format (Hinweis, nur zwei Ansichten)",
              len(cw._views) == 2 and "nicht möglich" in cw.usage.text(), cw.usage.text())
        haken([vidA, vid3])                       # gleiche Geometrie (gleicher vox-Hash), andere Felder
        check("Differenzbild: Varianten gleicher Geometrie → dritte Ansicht", len(cw._views) == 3 and cw._views[2]["diff"])
        haken([vidA, vidB])
        # Pfad entlang der Schnittfläche (Vergleichsfenster)
        cw.clip_plane.SetNormal(1.0, 0.0, 0.0)
        cw.clip_plane.SetOrigin(*sA_.center)
        cw.clip_action_btn.setChecked(True)
        app.processEvents()
        capm = pv.wrap(cw._views[0]["cap"].mapper.GetInput()) if cw._views and cw._views[0]["cap"] is not None else None
        got3 = False
        if capm is not None:
            Pc = np.asarray(capm.points)
            i0 = int(np.argmin(Pc[:, 1] + 0.3 * Pc[:, 2]))
            i1 = int(np.argmax(Pc[:, 1] + 0.3 * Pc[:, 2]))
            cw.path_btn.setChecked(True)
            cw._path_pick(cw._views[0]["ren"], Pc[i0])
            cw._path_pick(cw._views[0]["ren"], Pc[i1])
            app.processEvents()
            sp3 = getattr(cw, "_path_sp", None)
            nrm3 = np.array(cw.clip_plane.GetNormal())
            o3 = np.array(cw.clip_plane.GetOrigin())
            dplane = float(np.max(np.abs((sp3.points - o3) @ nrm3))) if sp3 is not None else np.inf
            last3 = cw._path_last
            vals_ok = last3 is not None and len(last3[1]) == 3 and all(np.isfinite(v_[1]).all() for v_ in last3[1])
            if vals_ok:
                spn = max(float(np.nanmax(np.abs(last3[1][0][1]))), 1e-30)
                vals_ok = float(np.nanmax(np.abs(last3[1][2][1] - last3[1][0][1]))) < 5e-3 * spn   # Differenz = A
            got3 = sp3 is not None and dplane < 1e-3 and vals_ok
            check("Vergleich Pfad mit Schnitt: Pfad liegt in der Schnittebene, Kurven für A, B und Differenz (= A)", got3,
                  f"Abstand zur Ebene {dplane:.2e} mm")
            lines_ok = len(cw._path_lines) == len(cw._views)
            check("Vergleich Pfad mit Schnitt: Linie in jeder Ansicht", lines_ok, f"{len(cw._path_lines)} Linien")
        else:
            check("Vergleich Pfad mit Schnitt: Schnittfläche vorhanden", False)
        cw.path_btn.setChecked(False)
        cw.clip_action_btn.setChecked(False)
        cw.diff_cb.setChecked(False)
        app.processEvents()
        cw.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    z8_checks()
    print("ALLE TESTS OK" if ok else "FEHLER")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
