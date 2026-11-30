# testart: gpu
"""RK2 (Runde W Teil 2, Doku 33 „## RK2“, Doku 27 § 5.15): Rapid – gleiche Eingabe, gleiches Ergebnis; Kontakt hält nicht.

  S  Sammelkerne (src/physics/sammeln.py) gegen numpy: Element-Operator float64 (relativ ≤ 1e-12), gemischt fp32/fp64
     (≤ 1e-5), Multigrid-Operator mit Projektoren (float32, ≤ 1e-5), Diagonalen, Restriktion, Federzeilen, Kontaktpaare,
     Segmentsummen; jeder Kern zweimal gerechnet bitgleich.
  G  Gleiche Eingabe – bitgleiches Ergebnis (bis v5.3.57 Streuung durch Atomics: Balken 0,58 Mio. Knoten Δu 3,5e-7,
     test_bc_arten 10/11 Iterationen, P18 starr R_x 0,6633/0,6725 N): Balken (Fest, Gleitend, Druck, Kraft) und zwei
     Würfel mit Reibung (Kontakt, μ = 0,2, Querkraft 500 N) je zweimal im Prozess und einmal in einem neuen Prozess –
     Verschiebungen bitgleich, Iterationszahl gleich.
  K  KT2-Rest: Rapid prüft „Kontakt hält die Last“ vor der Rechnung wie Exact (vorher ~90 s Kontaktiteration bis
     „nicht ausreichend gehalten“): Querkraft 1 200 N > μ·N = 800 N → Abbruch < 30 s, gleicher Wortlaut wie Exact
     („Reibkraft reicht nicht (Querkraft 1200 N > μ·N = 0.2 · 4000 N = 800 N)“); reibungsfrei + 100 N quer → Abbruch
     „reibungsfreier Kontakt hält keine Querkraft“; 500 N (haftet) rechnet weiter.
Aufruf:  venv\\Scripts\\python.exe tests\\test_rk2.py [--nur S,G,K]      Dauer ≈ 2 min (GPU; Exact nur Vorprüfung)."""
import hashlib, json, os, subprocess, sys, tempfile, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

T0 = time.time()
NUR = sys.argv[sys.argv.index("--nur") + 1].split(",") if "--nur" in sys.argv else ["S", "G", "K"]
KIND = "--kind" in sys.argv
ok_n, fail = 0, []


def check(name, cond, info=""):
    global ok_n
    print(("PASS  " if cond else "FAIL  ") + name + (f" | {info}" if info else ""), flush=True)
    if cond:
        ok_n += 1
    else:
        fail.append(name)


def rel(a, b):
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    return float(np.abs(a - b).max() / max(np.abs(b).max(), 1e-300))


# --------------------------------------------------------------------------------------------------- S Sammelkerne
def teil_s():
    import warp as wp
    wp.init()
    from src.physics import sammeln as SM
    rng = np.random.default_rng(5)
    C8 = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])
    nx, ny, nz = 9, 7, 5
    gi = np.stack(np.meshgrid(np.arange(nx), np.arange(ny), np.arange(nz), indexing="ij"), -1).reshape(-1, 3)
    gi = gi[rng.random(len(gi)) < 0.8]                                   # Lücken: Knoten mit 1–8 Elementen
    nid = lambda ijk: (ijk[..., 0] * (ny + 1) + ijk[..., 1]) * (nz + 1) + ijk[..., 2]
    el = nid(gi[:, None, :] + C8[None]).astype(np.int32)
    nn = (nx + 1) * (ny + 1) * (nz + 1) + 3                             # 3 verwaiste Knoten am Ende
    ne = len(el)
    # Elementmatrizen symmetrisch, ohne Kraft aus einer Starrkörper-Verschiebung (K·t = 0 wie jede echte Steifigkeit –
    # das gemischte fp32/fp64-Produkt zieht die Translation des Elements vorher ab)
    Tr = np.kron(np.ones((8, 1)), np.eye(3))
    Pt = np.eye(24) - Tr @ np.linalg.solve(Tr.T @ Tr, Tr.T)
    A = Pt @ rng.standard_normal((2, 24, 24))
    Ks = np.einsum("mij,mkj->mik", A, A)                                 # zwei Werkstoffe
    B = Pt @ rng.standard_normal((6, 24, 24))
    Kc = np.einsum("cij,ckj->cik", B, B)
    cidx = np.full(ne, -1, np.int32)
    cidx[rng.choice(ne, 6, replace=False)] = np.arange(6)
    emat = rng.integers(0, 2, ne).astype(np.int32)
    p = rng.standard_normal(nn * 3)

    def Ke(e):
        return Kc[cidx[e]] if cidx[e] >= 0 else Ks[emat[e]]
    q_ref = np.zeros(nn * 3)
    d_ref = np.zeros(nn * 3)
    for e in range(ne):
        dof = (el[e][:, None] * 3 + np.arange(3)).ravel()
        q_ref[dof] += Ke(e) @ p[dof]
        d_ref[dof] += np.diag(Ke(e))
    pl = SM.element_plan(el)
    elg = wp.array(el, dtype=int, ndim=2)
    args = [wp.array(Ks, dtype=wp.float64), wp.array(Kc, dtype=wp.float64), wp.array(cidx, dtype=wp.int32),
            wp.array(emat, dtype=wp.int32)]

    def ap64():
        q = wp.zeros(nn * 3, dtype=wp.float64)
        wp.launch(SM.ap64_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, elg] + args + [wp.array(p, dtype=wp.float64), q])
        return q.numpy()
    q1, q2 = ap64(), ap64()
    check("S Element-Operator float64 = numpy (relativ ≤ 1e-12)", rel(q1, q_ref) <= 1e-12, f"{rel(q1, q_ref):.1e}")
    check("S Element-Operator float64 zweimal bitgleich", np.array_equal(q1, q2))
    check("S verwaiste Knoten bleiben 0", not np.any(q1[-9:]))
    a32 = [wp.array(Ks.astype(np.float32), dtype=wp.float32), wp.array(Kc.astype(np.float32), dtype=wp.float32)] + args[2:]
    qm = wp.zeros(nn * 3, dtype=wp.float64)
    wp.launch(SM.ap_mixed_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, elg] + a32 + [wp.array(p, dtype=wp.float64), qm])
    check("S gemischt fp32/fp64 = numpy (relativ ≤ 1e-5)", rel(qm.numpy(), q_ref) <= 1e-5, f"{rel(qm.numpy(), q_ref):.1e}")
    dg = wp.zeros(nn * 3, dtype=wp.float64)
    wp.launch(SM.diag64_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent] + args + [dg])
    check("S Diagonale float64 = numpy", rel(dg.numpy(), d_ref) <= 1e-12, f"{rel(dg.numpy(), d_ref):.1e}")
    # Multigrid-Operator mit Projektoren (gelagerte Knoten: P = 0 bzw. I − n nᵀ)
    proj = np.tile(np.eye(3), (nn, 1, 1))
    fest = rng.choice(nn - 3, 20, replace=False)
    proj[fest[:10]] = 0.0
    nv = rng.standard_normal((10, 3))
    nv /= np.linalg.norm(nv, axis=1)[:, None]
    proj[fest[10:]] = np.eye(3)[None] - nv[:, :, None] * nv[:, None, :]
    akt = np.any(proj != np.eye(3)[None], axis=(1, 2))
    eproj = np.any(akt[el], axis=1)
    P = np.zeros((nn * 3, nn * 3))
    for i in range(nn):
        P[i * 3:i * 3 + 3, i * 3:i * 3 + 3] = proj[i]
    Kg = np.zeros((nn * 3, nn * 3))
    for e in range(ne):
        dof = (el[e][:, None] * 3 + np.arange(3)).ravel()
        Kg[np.ix_(dof, dof)] += Ke(e)
    q_mg = P @ Kg @ P @ p

    def mgap():
        q = wp.zeros(nn * 3, dtype=wp.float32)
        wp.launch(SM.mg_ap_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent, wp.array(el, dtype=wp.int32)] + a32 +
                  [wp.array(proj.astype(np.float32), dtype=wp.mat33), 1, wp.array(eproj.astype(np.uint8), dtype=wp.uint8),
                   wp.array(p.astype(np.float32), dtype=wp.float32), q])
        return q.numpy()
    m1, m2 = mgap(), mgap()
    check("S Multigrid-Operator P K P (float32) = numpy (relativ ≤ 1e-5)", rel(m1, q_mg) <= 1e-5, f"{rel(m1, q_mg):.1e}")
    check("S Multigrid-Operator zweimal bitgleich", np.array_equal(m1, m2))
    D = wp.zeros((nn, 9), dtype=wp.float32)
    wp.launch(SM.mg_diag_kernel, dim=pl.n, inputs=[pl.ziel, pl.ptr, pl.ent] + a32 + [D])
    D_ref = np.stack([Kg[i * 3:i * 3 + 3, i * 3:i * 3 + 3].ravel() for i in range(nn)])
    check("S Diagonalblöcke float32 = numpy (≤ 1e-5)", rel(D.numpy(), D_ref) <= 1e-5, f"{rel(D.numpy(), D_ref):.1e}")
    # Restriktion: feine Knoten → bis zu 8 Grobknoten mit Gewichten
    nf, nc = 500, 80
    ids = rng.integers(0, nc, (nf, 8)).astype(np.int32)
    ids[rng.random((nf, 8)) < 0.4] = -1
    w = rng.random((nf, 8)).astype(np.float32)
    rf = rng.standard_normal(nf * 3).astype(np.float32)
    rc_ref = np.zeros((nc, 3))
    for fn in range(nf):
        for s in range(8):
            if ids[fn, s] >= 0:
                rc_ref[ids[fn, s]] += w[fn, s] * rf[fn * 3:fn * 3 + 3]
    rp = SM.Plan(ids)
    rc = wp.zeros(nc * 3, dtype=wp.float32)
    wp.launch(SM.mg_restrict_kernel, dim=rp.n, inputs=[rp.ziel, rp.ptr, rp.ent, wp.array(rf, dtype=wp.float32),
                                                       wp.array(w, dtype=wp.float32), rc])
    check("S Restriktion Rᵀ r = numpy (≤ 1e-5)", rel(rc.numpy(), rc_ref.ravel()) <= 1e-5, f"{rel(rc.numpy(), rc_ref.ravel()):.1e}")
    # Federzeilen (16 Knoten, auch doppelte Knoten in einer Zeile) float64
    R = 300
    rn = rng.integers(0, nn, (R, 16)).astype(np.int32)
    rn[:, 5] = rn[:, 4]
    rw = rng.standard_normal((R, 48))
    rk = rng.random(R)
    rk[::7] = 0.0
    x = rng.standard_normal(nn * 3)
    dofs = (rn[:, :, None] * 3 + np.arange(3)).reshape(R, 48)
    s_ = rk * np.einsum("rj,rj->r", rw, x[dofs])
    qz_ref = np.zeros(nn * 3)
    np.add.at(qz_ref, dofs.ravel(), (s_[:, None] * rw).ravel())
    rng_ = wp.array(rn, dtype=wp.int32)
    qz = wp.zeros(nn * 3, dtype=wp.float64)
    SM.zeilen_anwenden64(rng_, wp.array(rw, dtype=wp.float64), wp.array(rk, dtype=wp.float64),
                         wp.array(x, dtype=wp.float64), qz)
    check("S Federzeilen q += k (cᵀx) c = numpy (≤ 1e-12)", rel(qz.numpy(), qz_ref) <= 1e-12, f"{rel(qz.numpy(), qz_ref):.1e}")
    fz = wp.zeros(nn * 3, dtype=wp.float64)
    SM.zeilen_verteilen64(rng_, wp.array(rw, dtype=wp.float64), wp.array(s_, dtype=wp.float64), fz)
    check("S Zeilenkräfte f += coef c = numpy (≤ 1e-12)", rel(fz.numpy(), qz_ref) <= 1e-12, f"{rel(fz.numpy(), qz_ref):.1e}")
    # Kontaktpaare (48 × 48) float32
    npr = 60
    pn = rng.integers(0, nn, (npr, 16)).astype(np.int32)
    Kp = rng.standard_normal((npr, 48, 48)).astype(np.float32)
    pd = (pn[:, :, None] * 3 + np.arange(3)).reshape(npr, 48)
    qp_ref = np.zeros(nn * 3)
    np.add.at(qp_ref, pd.ravel(), np.einsum("pij,pj->pi", Kp.astype(np.float64), x[pd]).ravel())
    pp = SM.Plan(pn)
    buf = wp.zeros((npr, 48), dtype=wp.float32)
    qp = wp.zeros(nn * 3, dtype=wp.float32)
    pn_g, Kp_g = wp.array(pn, dtype=wp.int32), wp.array(Kp, dtype=wp.float32)
    wp.launch(SM.paare_beitrag_kernel, dim=npr, inputs=[pn_g, Kp_g, wp.array(x.astype(np.float32), dtype=wp.float32), buf])
    wp.launch(SM.paare_sammeln_kernel, dim=pp.n, inputs=[pp.ziel, pp.ptr, pp.ent, buf, qp])
    check("S Kontaktpaare = numpy (≤ 1e-5)", rel(qp.numpy(), qp_ref) <= 1e-5, f"{rel(qp.numpy(), qp_ref):.1e}")
    # Segmentsummen (Gruppen ungeordnet, leere Gruppe)
    seg = rng.integers(0, 5, 10_000)
    seg[seg == 3] = 4
    vals = rng.standard_normal((10_000, 4))
    sg = SM.Segmente(seg, 5, block=64)
    out = wp.zeros(20, dtype=wp.float64)
    SM.segment_summen(sg, wp.array(vals, dtype=wp.float64), out)
    ref = np.stack([np.bincount(seg, weights=vals[:, j], minlength=5) for j in range(4)], axis=1)
    check("S Segmentsummen = numpy (≤ 1e-12), leere Gruppe 0", rel(out.numpy().reshape(5, 4), ref) <= 1e-12
          and not np.any(out.numpy().reshape(5, 4)[3]), f"{rel(out.numpy().reshape(5, 4), ref):.1e}")


# --------------------------------------------------------------------------------------------------- G gleich
def balken():
    from build123d import Box, Align
    import gui_like as G
    from src.physics import solver as S
    from src.bc_arten import Art, TEXTE
    parts = G.import_shapes([Box(200.0, 10.0, 10.0, align=(Align.MIN, Align.MIN, Align.MIN))])
    vox, pitch = G.voxelize(parts, 200)
    f = lambda a, v: G.faces(parts, G.plane_at(a, v))
    fall = ((("support", Art.FEST, "", f(0, 0.0)), ("support", Art.GLEITEND, "", f(0, 200.0)),
             ("force", Art.DRUCK, 1.0, f(2, 10.0)), ("force", Art.KRAFT_NORMAL, 500.0, f(2, 0.0))))
    r = G.solve(parts, vox, pitch, [G.bc(t_, TEXTE[a], v, e, art=a) for t_, a, v, e in fall], solver_module=S)
    return np.asarray(r["displacements"], np.float64), int(r["iterations"])


def wuerfel_projekt(work, name, typ, quer):
    from build123d import Box, Compound, Pos, Align, export_step
    from src.geometry.importer import load_step_parts
    import gui_like as GL
    sz = os.path.join(work, "zwei.stp")
    if not os.path.exists(sz):
        export_step(Compound(children=[Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)),
                                       Pos(0, 0, 20) * Box(20, 20, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))]), sz)
    tz = load_step_parts(sz)
    hz = lambda pi, fn: [GL.face_hash(F) for F in tz[pi]["shape"].faces() if fn(F)][0]
    bc = lambda typ_, sub, val, h, i: {"type": typ_, "subtype": sub, "value": val, "hashes": [h], "key": f"bc_{i}",
                                       "display": sub}
    bcs = [bc("support", "Fest (XYZ gesperrt)", "", hz(0, lambda F: abs(F.center().Z) < 1e-6), 0),
           bc("force", "Druck (MPa)", 10.0, hz(1, lambda F: abs(F.center().Z - 40) < 1e-6), 1)]
    if quer:
        bcs.append(bc("force", "Kraft Vektor X,Y,Z (N)", [quer, 0.0, 0.0], hz(1, lambda F: abs(F.center().X - 10) < 1e-6), 2))
    d = {"cad_path": "zwei.stp", "material": {"E": 210000.0, "nu": 0.3, "rho": 7.85}, "material_units": "MPa",
         "pitch": 1.0, "res_preset_index": 2, "resolution": 120, "cut_cells": True,
         "gravity": {"enabled": False, "vector": ["0", "0", "-9.81"]}, "bcs": bcs,
         "contacts": [{"part_a": 0, "part_b": 1, "type": typ, "mu": 0.2, "search": 0.5, "close_gap": 0.02,
                       "faces_a": [hz(0, lambda F: abs(F.center().Z - 20) < 1e-6)],
                       "faces_b": [hz(1, lambda F: abs(F.center().Z - 20) < 1e-6)]}]}
    p = os.path.join(work, name + ".json")
    json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return p


def rapid(p):
    from src.fem_api import Projekt
    pr = Projekt(p)
    t0 = time.time()
    try:
        try:
            e = pr.loese(aufloesung=120, streng=False)
        except RuntimeError as ex:
            return dict(fehler=" ".join(pr.meldungen) + " " + str(ex), t=time.time() - t0)
        return dict(u=np.asarray(e.feld("Verschiebung"), np.float64), it=e.daten.get("iterations"), t=time.time() - t0)
    finally:
        pr.schliessen()


def kennung(u):
    return hashlib.md5(np.ascontiguousarray(u).tobytes()).hexdigest()


def teil_g():
    work = tempfile.mkdtemp(prefix="rk2_")
    p = wuerfel_projekt(work, "haftet", "frictional", 500.0)
    if KIND:                                         # neuer Prozess: Kennungen ausgeben
        u, it = balken()
        r = rapid(p)
        print("KIND", kennung(u), it, kennung(r["u"]) if "u" in r else r.get("fehler"), r.get("it"), flush=True)
        return
    (u1, i1), (u2, i2) = balken(), balken()
    check("G Balken zweimal im Prozess: Verschiebungen bitgleich, Iterationen gleich", np.array_equal(u1, u2) and i1 == i2,
          f"du {rel(u1, u2):.1e}, It {i1}/{i2}")
    r1, r2 = rapid(p), rapid(p)
    ok_ = "u" in r1 and "u" in r2
    check("G zwei Würfel mit Reibung (500 N quer) rechnen", ok_, str(r1.get("fehler", ""))[:200])
    if ok_:
        check("G Würfel mit Reibung zweimal im Prozess: bitgleich, Iterationen gleich",
              np.array_equal(r1["u"], r2["u"]) and r1["it"] == r2["it"], f"du {rel(r1['u'], r2['u']):.1e}, It {r1['it']}/{r2['it']}")
    o = subprocess.run([sys.executable, os.path.abspath(__file__), "--nur", "G", "--kind"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    z = [l for l in o.stdout.splitlines() if l.startswith("KIND ")]
    k = z[-1].split() if z else []
    check("G neuer Prozess: Balken bitgleich (Kennung, Iterationen)", len(k) == 5 and k[1] == kennung(u1) and int(k[2]) == i1,
          " ".join(k[1:3]) + f" / {kennung(u1)} {i1}")
    if ok_:
        check("G neuer Prozess: Würfel mit Reibung bitgleich", len(k) == 5 and k[3] == kennung(r1["u"]) and k[4] == str(r1["it"]),
              " ".join(k[3:5]) + f" / {kennung(r1['u'])} {r1['it']}")


# --------------------------------------------------------------------------------------------------- K Kontakt hält
def teil_k():
    from src.fem_api import praezise_rechnen
    work = tempfile.mkdtemp(prefix="rk2k_")
    p = wuerfel_projekt(work, "gleitet", "frictional", 1200.0)
    r = rapid(p)
    t = r.get("fehler", "")
    print("K Rapid gleitet:", t[:400], f"{r['t']:.1f} s", flush=True)
    kern = "Reibkraft reicht nicht (Querkraft 1200 N > μ·N = 0.2 · 4000 N = 800 N)"
    check("K Rapid 1200 N quer: Abbruch „nicht ausreichend gehalten – … Reibkraft reicht nicht“ mit den Zahlen",
          "nicht ausreichend gehalten" in t and kern in t, t[:300])
    check("K Rapid: Abbruch vor der Rechnung < 30 s (vorher ~90 s)", "u" not in r and r["t"] < 30.0, f"{r['t']:.1f} s")
    check("K Rapid: Abhilfe in der Meldung", "Abhilfe:" in t and "nicht gestartet" in t, t[-200:])
    t0 = time.time()
    try:
        praezise_rechnen(p, h_max=4.0)
        tx = ""
    except Exception as ex:                                              # noqa: BLE001
        tx = str(ex)
    check("K Exact: gleiche Kernaussage wie Rapid (gemeinsame Bewertung)", kern in tx, f"{tx[:200]} ({time.time() - t0:.0f} s)")
    p = wuerfel_projekt(work, "reibungsfrei_quer", "frictionless", 100.0)
    r = rapid(p)
    t = r.get("fehler", "")
    check("K Rapid reibungsfrei + 100 N quer: Abbruch „reibungsfreier Kontakt hält keine Querkraft“",
          "nicht ausreichend gehalten" in t and "reibungsfreier Kontakt hält keine Querkraft" in t and r["t"] < 30.0, t[:300])
    p = wuerfel_projekt(work, "haftet_k", "frictional", 500.0)
    r = rapid(p)
    check("K Rapid 500 N quer (haftet, 500 < 800 N): rechnet", "u" in r, r.get("fehler", "")[:200])
    p = wuerfel_projekt(work, "reibungsfrei", "frictionless", 0.0)
    r = rapid(p)
    check("K Rapid reibungsfrei ohne Querkraft: rechnet (nur Druck)", "u" in r, r.get("fehler", "")[:200])


for teil_, fn_ in (("S", teil_s), ("G", teil_g), ("K", teil_k)):
    if teil_ in NUR:
        fn_()
if KIND:
    sys.exit(0)
print(f"\nERGEBNIS test_rk2: {ok_n}/{ok_n + len(fail)} PASS, {time.time() - T0:.0f} s", flush=True)
for f_ in fail:
    print("  FAIL:", f_)
print("ALLE PASS" if not fail else f"{len(fail)} FAIL", flush=True)
sys.exit(1 if fail else 0)
