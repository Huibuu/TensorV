# testart: gpu
"""SI1 (Runde P Teil 2, Welle 4, Nachtrag AN1): Schnittfläche mit den echten Werten im Inneren in jedem Bild der Wiedergabe;
Spannungen in Rapid-Stellungen immer; Messpunkte im Inneren. Aufruf:
    venv\\Scripts\\python.exe tests\\test_si1.py              (Teil A Exact ~1 min, Teil B Rapid ~3 min mit GPU-Rechnung)
    venv\\Scripts\\python.exe tests\\test_si1.py --ohne-rapid

Referenzprojekt <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken (Exact-Ergebnis, auf Kopie; die Datei
enthält noch den entfallenen Schlüssel „stellungen_vm“); fehlt es, wird mit Hinweis übersprungen.
  1. Endbild unverändert: Deckel des Lastschritts wie bisher (Schnitt des Volumens), keine Wiedergabe-Schnittfläche
  2. Stellung k mit Schnitt: Schnittfläche liegt in der Ebene und an der verformten Stelle (Abstand des Randes zur verformten
     Außenhaut < Elementgröße), Farben aus dem Inneren (Wert an einer Innenstelle = Knotenwert der Stellung/des Inkrements,
     unabhängig aus dem Ergebnis nachgerechnet)
  3. Größe ohne gerechnete Stellung: Schnittfläche interpoliert und im Bild gekennzeichnet
  4. Messpunkt im Inneren (auf der Schnittfläche): Wert = Farbe der Schnittfläche, in Stellung k = Knotenwert der Stellung am
     Materialpunkt, Export (Messreihe) = derselbe Wert
  5. Abspielen mit Schnitt: Zeit je Bild; Ebene verschieben in der Stellung zeigt die neue Ebene
  6. Option „Spannungen in Zwischenstellungen“ und Rückfrage entfallen; alte Projekte mit dem Schlüssel laden ohne Fehler;
     Rapid: Von-Mises in jeder Stellung gerechnet
"""
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                          # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox                             # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import schnitt_innen as SI                                           # noqa: E402
from src.postprocessing import stellungen as ST                                              # noqa: E402

REFERENZ = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
MIT_RAPID = "--ohne-rapid" not in sys.argv
VM = "Spannung Von-Mises (MPa)"
fragen = []


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def starte(modus):
    work = tempfile.mkdtemp(prefix="fem_si1_")
    ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: ini)
    meld = []
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
    QMessageBox.question = staticmethod(lambda *a, **k: (fragen.append(a[1]), QMessageBox.Yes)[1])
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    ziel = os.path.join(work, "P18")
    shutil.copytree(REFERENZ, ziel)
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0]))
    for _ in range(30):
        pump(2)
        time.sleep(0.05)
    w.set_modus(modus)
    if modus == "schnell":
        t0 = time.perf_counter()
        w.on_solve()
        pump(30)
        print(f"  Rapid gerechnet in {time.perf_counter() - t0:.0f} s", flush=True)
        w.set_reiter(5)
    pump(20)
    w.tabs.setCurrentIndex(1)
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(10)
    return w, meld


def bildtext(w):
    a = w.plotter.renderer.actors.get("wiedergabe_text")
    return "" if a is None else " ".join((a.GetText(i) or "") for i in range(4))


def innenstelle(cap):
    """Punkt der Schnittfläche möglichst weit vom Rand (Inneres)."""
    rand = cap.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
    X = np.asarray(cap.points, dtype=np.float64)
    if not rand.n_points:
        return X[len(X) // 2]
    from scipy.spatial import cKDTree
    d, _ = cKDTree(np.asarray(rand.points)).query(X)
    return X[int(np.argmax(d))]


def teil(w, titel, rapid, h):
    print(f"== {titel}", flush=True)
    voll = w._wg_voll()
    folge = w._st_folge0(voll)
    check(f"{titel}: Stellungen vorhanden", len(folge) > 10, f"{len(folge)} Bilder")
    n_ = None

    # ---- 1. Endbild
    w.clip_action_btn.click()
    pump(15)
    cap_end = getattr(w, "_section_cap_mesh", None)
    check(f"{titel}: Endbild mit Schnitt: Deckel des Lastschritts sichtbar, keine Wiedergabe-Schnittfläche",
          w.slice_clip_actor is not None and bool(w.slice_clip_actor.GetVisibility()) and getattr(w, "_si_akt", None) is None
          and cap_end is not None and cap_end.n_cells > 0, f"{0 if cap_end is None else cap_end.n_points} Punkte")
    n_ = np.array(w.clip_plane.GetNormal())
    o_ = np.array(w.clip_plane.GetOrigin())

    # ---- 2. Stellung k
    w.schritt_abspiel_btn.click()
    pump(10)
    pos = 20 if not rapid else len(folge) // 2
    t0 = time.perf_counter()
    w.stellung_slider.setValue(pos)
    pump(20)
    dt = time.perf_counter() - t0
    sw = w._st_aktiv()
    akt = getattr(w, "_si_akt", None)
    cap = getattr(w, "_si_deckel_mesh", None)
    check(f"{titel}: Stellung {pos}: Schnittfläche des Bildes sichtbar, Deckel des Endzustands aus",
          sw is not None and akt is not None and bool(akt.GetVisibility()) and cap is not None and cap.n_cells > 0
          and not w.slice_clip_actor.GetVisibility(), f"{0 if cap is None else cap.n_points} Punkte, {dt:.2f} s")
    if cap is None or sw is None:
        return
    X = np.asarray(cap.points, dtype=np.float64)
    ab = np.abs((X - o_) @ n_)
    check(f"{titel}: Schnittfläche liegt in der Ebene (≤ 0,02 Elementgrößen)", float(ab.max()) <= 0.021 * h + 1e-9,
          f"max {float(ab.max()):.2e} mm, h {h:.4f}")
    rand = cap.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False, non_manifold_edges=False)
    from scipy.spatial import cKDTree
    hull = sw["spiel"]
    # Abstand der Randpunkte zur verformten Außenhaut (nächster Punkt auf deren Dreiecken)
    dist = []
    if rand.n_points:
        cl = hull.find_closest_cell(np.asarray(rand.points), return_closest_point=True)[1]
        dist = np.linalg.norm(np.asarray(rand.points) - cl, axis=1)
    d_max = float(np.max(dist)) if len(dist) else float("nan")
    # Vergleich: Deckel des Endzustands gegen die verformte Außenhaut der Stellung (zeigt, dass der Abstand aussagekräftig ist)
    cl_e = hull.find_closest_cell(np.asarray(cap_end.points), return_closest_point=True)[1]
    d_end = float(np.max(np.linalg.norm(np.asarray(cap_end.points) - cl_e, axis=1)))
    check(f"{titel}: Rand der Schnittfläche liegt an der verformten Außenhaut der Stellung (< Elementgröße)",
          len(dist) and d_max < h, f"max {d_max:.4f} mm, Elementgröße {h:.4f} mm (Deckel des Endzustands: {d_end:.3f} mm)")
    c = sw["c"]
    anz = c["anz"]
    xi = innenstelle(cap)
    wert_cap = float(np.asarray(pv_sample(cap, xi, anz)))
    # unabhängig nachgerechnet: Materialpunkt der Stelle und Knotenwert der Stellung/des Inkrements dort
    b = sw["b"]
    e = b["e"]
    f = float(w.scale_spinbox.value())
    if not rapid:
        pe = w.praezise_ergebnis
        g = pe.gitter(w._praezise_lf, w._praezise_schritt, inkrement=int(e["exact_inkr"]))
        R = np.asarray(w._grid_R(), dtype=np.float64)
        base = np.asarray(g.points, dtype=np.float64) @ R.T
        uu = np.asarray(g.point_data["Verschiebung"], dtype=np.float64) @ R.T
        feld = np.asarray(g.point_data[anz], dtype=np.float64)
    else:
        solid = w.solid_result_mesh
        base = np.asarray(solid.points, dtype=np.float64) - float(w._deform_factor) * np.asarray(solid.point_data["Verschiebung"])
        uu = np.asarray(e["u"], dtype=np.float64)
        feld = np.asarray(ST.stellung_feld(e, VM), dtype=np.float64) * float(c["faktor"])
    ger = SI.geruest(solid_aus(w, base), np.zeros_like(base), 0.0)
    # die Schnittfläche liegt um 0,02 Voxel zum Betrachter versetzt (Flimmern, wie im Endbild): Materialpunkt in der Ebene
    versatz = n_ / np.linalg.norm(n_) * 0.02 * float(w.pitch or 1.0)
    x0 = SI.materialpunkt(ger, uu, f, xi + versatz)
    ref = float(SI.sonde(ger, x0, {"f": feld})["f"][0]) if x0 is not None else float("nan")
    quelle = ST.quelle(e, VM)
    check(f"{titel}: Farbe der Schnittfläche im Inneren = Knotenwert der Stellung am Materialpunkt (±1 %), gerechnet",
          np.isfinite(ref) and abs(wert_cap - ref) <= 0.01 * max(abs(ref), 1e-6) and quelle in ("exact", "vm"),
          f"Schnittfläche {wert_cap:.5g}, Stellung {ref:.5g} MPa, Quelle {quelle}, Text {bildtext(w)[-60:]!r}")
    # Wert an der Außenhaut an derselben Stelle wäre ein anderer (Nachweis, dass innen ≠ außen)
    werte = np.asarray(cap.point_data[anz], dtype=np.float64)
    check(f"{titel}: Schnittfläche zeigt einen Verlauf im Inneren (nicht einfarbig)", float(np.nanmax(werte) - np.nanmin(werte)) > 0.1 * float(np.nanmax(werte)),
          f"{np.nanmin(werte):.4g} … {np.nanmax(werte):.4g}")

    # ---- 2b. Rapid: weitere Größe aus dem Spannungstensor der Stellung (Hauptspannung S1, Dehnung XX) – gerechnet
    if rapid:
        for gname in ("Hauptspannung S1 (MPa)", "Dehnung XX (%)"):
            w.result_combo.setCurrentText(gname)
            pump(10)
            folge_g = w._st_folge0(w._wg_voll())
            pg = next((i for i, b_ in enumerate(folge_g) if b_["art"] == "stellung" and b_["e"] is e), None)
            if pg is None:
                check(f"{titel}: {gname}: Stellung ist im Regler (gerechnet)", False, "nicht im Regler")
                continue
            w.stellung_slider.setValue(pg)
            pump(15)
            swg = w._st_aktiv()
            capg = getattr(w, "_si_deckel_mesh", None)
            if swg is None or capg is None:
                check(f"{titel}: {gname}: Schnittfläche in der Stellung", False)
                continue
            cg = swg["c"]
            xg = innenstelle(capg)
            wg_ = float(np.asarray(pv_sample(capg, xg, cg["anz"])))
            fg = np.asarray(ST.stellung_feld(e, gname, (w.computed_results or {}).get("stellungen_werkstoff"),
                                             np.asarray(w._grid_R(), dtype=np.float64)), dtype=np.float64) * float(cg["faktor"])
            x0g = SI.materialpunkt(ger, uu, f, xg + versatz)
            refg = float(SI.sonde(ger, x0g, {"f": fg})["f"][0]) if x0g is not None else float("nan")
            check(f"{titel}: {gname} in der Stellung gerechnet (Bild „gerechnet“), Schnittfläche innen = Wert der Stellung (±1 %)",
                  "gerechnet" in bildtext(w) and "interpoliert" not in bildtext(w)
                  and abs(wg_ - refg) <= 0.01 * max(abs(refg), 1e-6) + 1e-6, f"{wg_:.5g} gegen {refg:.5g}")
        w.result_combo.setCurrentText(VM)
        pump(10)
        w.stellung_slider.setValue(pos)
        pump(15)

    # ---- 4. Messpunkt im Inneren
    w._process_pick(np.asarray(xi), False, inspect_only=True)
    pump(5)
    pk = [e_["punkt"] for e_ in getattr(w, "_mess_eintraege", []) if e_.get("punkt")]
    pk = pk[-1] if pk else None
    check(f"{titel}: Messpunkt auf der Schnittfläche: im Inneren erkannt, Wert = Farbe der Schnittfläche",
          pk is not None and pk.get("innen") and abs(float(pk["wert_text"].replace(",", ".")) - wert_cap) <= 0.006 + 0.005 * abs(wert_cap),
          f"{None if pk is None else (pk.get('innen'), pk['wert_text'])} gegen {wert_cap:.4f}")
    if pk is not None and pk.get("innen"):
        check(f"{titel}: Materialpunkt des Messpunkts = Materialpunkt der Stelle (< 1 % Elementgröße)",
              x0 is not None and float(np.linalg.norm(np.asarray(pk["p0"]) - x0)) < 0.01 * h,
              f"{float(np.linalg.norm(np.asarray(pk['p0']) - x0)) if x0 is not None else 'nan'} mm")
        # andere Stellung: Wert der Stellung am selben Materialpunkt
        pos2 = max(1, pos - 6)
        w.stellung_slider.setValue(pos2)
        pump(15)
        sw2 = w._st_aktiv()
        e2 = sw2["b"]["e"] if sw2 is not None else None
        if e2 is not None:
            if not rapid:
                g2 = pe.gitter(w._praezise_lf, w._praezise_schritt, inkrement=int(e2["exact_inkr"]))
                feld2 = np.asarray(g2.point_data[anz], dtype=np.float64)
                u2 = np.asarray(g2.point_data["Verschiebung"], dtype=np.float64) @ R.T
            else:
                feld2 = np.asarray(ST.stellung_feld(e2, VM), dtype=np.float64) * float(c["faktor"])
                u2 = np.asarray(e2["u"], dtype=np.float64)
            r2 = SI.sonde(ger, np.asarray(pk["p0"]), {"f": feld2, "u": u2})
            ref2 = float(r2["f"][0])
            ort2 = np.asarray(pk["p0"]) + f * r2["u"].reshape(3)
            txt2 = pk.get("text_bild", "")
            check(f"{titel}: Messpunkt in Stellung {pos2}: Wert der Stellung am Materialpunkt, Ort folgt der Verformung",
                  txt2 and abs(float(txt2.replace(",", ".")) - ref2) <= 0.006 + 0.005 * abs(ref2)
                  and float(np.linalg.norm(np.asarray(pk["ort"]) - ort2)) < 0.01 * h,
                  f"angezeigt {txt2}, Stellung {ref2:.4f}, Ortabweichung {float(np.linalg.norm(np.asarray(pk['ort']) - ort2)):.2e} mm")
            D = w.messreihe_sammeln([VM], [p for p in w.messpunkte() if p["name"] == pk["name"]], [])
            werte_d = D["punkte"][0]["werte"].get(VM.split(" (")[0], {}) or next(iter(D["punkte"][0]["werte"].values()), {})
            from src.postprocessing import messreihe as MR
            s_k = MR.schluessel(sw2["b"]) if sw2 is not None else None
            v_exp = werte_d.get(s_k) if s_k is not None else None
            check(f"{titel}: Export (Messreihe) am Messpunkt im Inneren = angezeigter Wert der Stellung",
                  v_exp is not None and abs(float(v_exp) - ref2) <= 1e-3 * max(abs(ref2), 1e-6),
                  f"Export {v_exp}, Stellung {ref2:.5g}")
            # Messlinie auf der Schnittfläche (zwei Materialpunkte in der Ebene): Export = Innenwerte der Stellung entlang der Linie
            q0 = np.asarray(pk["p0"], dtype=np.float64)
            capb = w._section_cap_mesh
            Xb = np.asarray(capb.points, dtype=np.float64) - float(w._deform_factor) * np.asarray(capb.point_data["Verschiebung"])
            q1 = Xb[int(np.argmax(np.linalg.norm(Xb - q0, axis=1)))]
            q1 = q0 + 0.6 * (q1 - q0)
            ln = {"name": "Linie SI1", "p0": [float(x) for x in q0], "p1": [float(x) for x in q1], "art": "gerade"}
            sp_ = w.surface_path_values(ln["p0"], ln["p1"], art="gerade")[3]
            D2 = w.messreihe_sammeln([VM], [], [ln])
            wl = next(iter(D2["linien"][0]["werte"].values()), {}).get(s_k)
            soll_l = SI.sonde(ger, np.asarray(sp_.points), {"f": feld2})["f"]
            ok_l = wl is not None and np.isfinite(soll_l).sum() > 0.8 * len(soll_l) and np.allclose(
                np.asarray(wl)[np.isfinite(soll_l)], soll_l[np.isfinite(soll_l)], rtol=1e-3, atol=1e-6)
            check(f"{titel}: Messlinie auf der Schnittfläche: Export = Innenwerte der Stellung entlang der Linie", ok_l,
                  f"{len(soll_l)} Punkte, Export {None if wl is None else np.round(np.asarray(wl)[:3], 4)}, "
                  f"Stellung {np.round(soll_l[:3], 4)}")
    w.clear_measurements()
    pump(5)

    # ---- 5. Ebene verschieben in der Stellung
    w.stellung_slider.setValue(pos)
    pump(15)
    o_neu = o_ + n_ * 1.5
    w._on_clip_plane_changed(tuple(n_), tuple(o_neu), True)
    pump(15)
    cap2 = getattr(w, "_si_deckel_mesh", None)
    X2 = np.asarray(cap2.points) if cap2 is not None else np.zeros((0, 3))
    check(f"{titel}: Ebene in der Stellung verschoben: Schnittfläche an der neuen Ebene, Stellung bleibt",
          w._st_aktiv() is not None and len(X2) and float(np.abs((X2 - o_neu) @ n_).max()) <= 0.021 * h + 1e-9
          and not w.slice_clip_actor.GetVisibility(), f"{len(X2)} Punkte")
    w._on_clip_plane_changed(tuple(n_), tuple(o_), True)
    pump(10)

    # ---- 5b. Abspielen mit Schnitt
    w.schritt_abspiel_btn.setChecked(False)
    pump(5)
    zeiten = []
    orig = w._wg_bild
    w._wg_bild = lambda w_, b_, render=True: (lambda t: (orig(w_, b_, render), zeiten.append(time.perf_counter() - t)))(time.perf_counter())
    w.schritt_abspiel_btn.click()
    t0 = time.perf_counter()
    while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t0 < 240:
        pump(5)
        time.sleep(0.01)
    w._wg_bild = orig
    pump(10)
    check(f"{titel}: Abspielen mit Schnitt beendet, Schnittfläche danach weg, Deckel des Lastschritts wieder da",
          not w.schritt_abspiel_btn.isChecked() and getattr(w, "_si_akt", None) is None and bool(w.slice_clip_actor.GetVisibility()),
          f"{len(zeiten)} Bilder, je Bild Median {1e3 * np.median(zeiten) if zeiten else float('nan'):.0f} ms, "
          f"max {1e3 * max(zeiten) if zeiten else float('nan'):.0f} ms")

    # ---- 3. interpolierte Größe
    if not rapid:
        w.zwischenbilder_check.setChecked(True)
        pump(5)
        w.result_combo.setCurrentText("Spannung XX (MPa)")
        pump(10)
        voll = w._wg_voll()
        folge3 = w._st_folge0(voll)
        p3 = next((i for i, b_ in enumerate(folge3) if b_["art"] != "voll"
                   and ST.quelle(b_.get("e") or {}, "Spannung XX (MPa)") is None), None)
        if p3 is None:
            print("  (alle Stellungen haben „Spannung XX“ gerechnet – keine interpolierte Stellung im Projekt)", flush=True)
            w.result_combo.setCurrentText("Kontaktspalt (mm)")
            pump(10)
            folge3 = w._st_folge0(w._wg_voll())
            p3 = next((i for i, b_ in enumerate(folge3) if b_["art"] == "zwischen"), None)
        if p3 is not None:
            w.stellung_slider.setValue(p3)
            pump(15)
            txt = bildtext(w)
            check(f"{titel}: Größe ohne gerechnete Stellung: Schnittfläche gezeigt und als interpoliert gekennzeichnet",
                  getattr(w, "_si_akt", None) is not None and "Schnittfläche: interpoliert" in txt, repr(txt[-90:]))
        w.zwischenbilder_check.setChecked(False)
        w.result_combo.setCurrentText(VM)
        pump(10)
    w.stellung_slider.setValue(len(w._st_folge0(w._wg_voll())) - 1)
    pump(10)
    w.clip_action_btn.click()
    pump(10)


def pv_sample(cap, x, name):
    import pyvista as pv
    q = pv.PolyData(np.asarray(x, dtype=np.float64).reshape(1, 3)).sample(cap, tolerance=1e-6)
    return np.asarray(q.point_data[name])[0]


def pv_poly(p):
    import pyvista as pv
    return pv.PolyData(np.asarray(p))


def solid_aus(w, base):
    """Volumennetz des angezeigten Ergebnisses mit Punkten `base` (Zellen wie im Ergebnis)."""
    import pyvista as pv
    g = pv.UnstructuredGrid()
    g.ShallowCopy(w.solid_result_mesh)
    g.points = np.asarray(base, dtype=np.float64)
    return g


if not os.path.isdir(REFERENZ):
    print(f"SKIP: Referenzprojekt {REFERENZ} fehlt (Nutzerprojekt, nicht im Repository)", flush=True)
    sys.exit(0)

t_start = time.perf_counter()
w, meld = starte("praezise")
check("Altes Projekt mit „stellungen_vm“ lädt ohne Fehler, Option nicht mehr vorhanden",
      w._praezise_anzeige_aktiv() and not [m for m in meld if m[0] == "critical"] and not hasattr(w, "stellungen_vm_combo")
      and "stellungen_vm" not in w._collect_project_data(None), str(meld[:2]))
from src.postprocessing import praezise_auswertung as PA                                     # noqa: E402
teil(w, "Exact", False, float(PA.mittlere_kante(w.praezise_ergebnis.netz)))
print(f"Teil A {time.perf_counter() - t_start:.0f} s", flush=True)

if MIT_RAPID:
    t1 = time.perf_counter()
    fragen.clear()
    w2, meld2 = starte("schnell")
    st = list((w2.computed_results or {}).get("stellungen") or [])
    check("Rapid: keine Rückfrage „Spannungen in den Zwischenstellungen“, Von-Mises in jeder Stellung gerechnet",
          not [f for f in fragen if "Zwischenstellungen" in str(f)] and len(st) > 10 and all(e.get("vm") is not None for e in st),
          f"{len(st)} Stellungen, Fragen {fragen}")
    teil(w2, "Rapid", True, float(w2.pitch))
    print(f"Teil B {time.perf_counter() - t1:.0f} s", flush=True)

print("ALLES BESTANDEN" if ok else "ES GIBT FEHLER", flush=True)
sys.stdout.flush()
from tests.prozessende import beenden                                                        # noqa: E402
beenden(0 if ok else 1)
