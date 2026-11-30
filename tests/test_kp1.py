# testart: gpu
"""Paket KP1 (Runde P Teil 2 Welle 4, v5.3.81; Nutzerprüfung NP1 B7 Teil 1c: N113, N109). Aufruf:
    venv\\Scripts\\python.exe tests\\test_kp1.py             (~30 s: Teil 0 + Teil A, gespeichertes Nutzerergebnis, keine Rechnung;
                                                            beim Laden kurze GPU-Voxelisierung)
    venv\\Scripts\\python.exe tests\\test_kp1.py --rechnen   (~7 min: dazu Teil B, P18 in Exact wie im Programm, GPU + CalculiX)

  0  ohne Rechnung: Knoten nur starrer Bauteile (Verbundknoten gehören nicht dazu), Hinweis „bleibende Verformung“ (N109)
     nur für geflossene, verformbare Bauteile
  A  gerechnetes Nutzerprojekt P18 (<Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet, Kopie; fehlt es: SKIP):
     N113 Stellung 37 von 61 (Normalkraft 3,33 N, Reib/Normal = μ 0,2 ± 5 %): Darstellung 1:1 (Punkte = Grundform + u,
          starrer Block als Ganzes verschoben), Eindringtiefe an der angezeigten Fläche ≤ 0,1·h (Spaltgrenze des Programms),
          starrer Block bei Spannung/Kontaktdruck grau (NaN), Verschiebung dort gerechnet, Min-Fähnchen nicht am Block
     N109 Endzustand: kein Kontakt, Lagerkraft ≈ 0, Restspannungen nur an der plastischen Zone (> 3 mm davon ≤ 0,001 MPa),
          Hinweis „bleibende Verformung“ aus den Endfeldern
  B  (--rechnen) P18 neu in Exact: Hinweis „bleibende Verformung“ im Ergebnis, Endergebnis unverändert (Von-Mises max wie XS1)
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
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True
n_pass = n_fail = 0


def check(name, cond, info=""):
    global ok, n_pass, n_fail
    ok &= bool(cond)
    if cond:
        n_pass += 1
    else:
        n_fail += 1
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtWidgets import QApplication, QDialog, QMessageBox                            # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import stellungen as ST                                              # noqa: E402
from src.postprocessing import praezise_auswertung as PA                                     # noqa: E402
from src.praezise import rechnung as R                                                       # noqa: E402
from src.praezise import auftrag as A                                                        # noqa: E402
from bilder_kp1 import eindringung                                                           # noqa: E402

GERECHNET = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
VM_ENDE_XS1 = 0.2884809473957213          # Von-Mises max am Ende, Exact (Doku 33 „## XS1“)
RECHNEN = "--rechnen" in sys.argv


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def vm_aus(f):
    """Von-Mises an den Knoten: gespeichertes Feld oder aus den Komponenten (gespeicherte Endschritte tragen nur diese)."""
    if "nodal_stress_vm" in f:
        return np.asarray(f["nodal_stress_vm"], float)
    sx, sy, sz, txy, tyz, txz = (np.asarray(f[f"nodal_stress_{k}"], float) for k in ("xx", "yy", "zz", "xy", "yz", "xz"))
    return np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (txy ** 2 + tyz ** 2 + txz ** 2))


# ------------------------------------------------------------------------------------------------ 0 ohne Rechnung
print("== 0  ohne Rechnung", flush=True)


class _Netz:
    pass


nz = _Netz()
nz.knoten = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1], [2, 0, 0], [2, 1, 0]], float)
nz.tets = np.array([[0, 1, 2, 3], [1, 4, 2, 3], [1, 5, 6, 4]])        # Knoten 1, 4 teilen Teil 0/1 und Teil 2
nz.tet_teil = np.array([0, 1, 2])
m = PA.knoten_nur_starr(nz, [2])
check("N113 Knoten nur starrer Bauteile: Verbundknoten (mit verformbarem Teil geteilt) gehören nicht dazu",
      m.tolist() == [False, False, False, False, False, True, True], m.tolist())


def _auftrag(werkstoffe):
    a = A.Auftrag(name="t")
    a.bauteile = [A.Bauteil(index=i, name=f"T{i}", werkstoff=w) for i, w in enumerate(werkstoffe)]
    return a


pl = A.Werkstoff(name="PA6", verhalten="elastisch_plastisch", kennlinie=[[12.76, 0.0], [46.0, 0.0035], [46.0, 0.5]])
lin = A.Werkstoff(name="Stahl")
peeq = np.zeros(len(nz.knoten))
peeq[0] = 0.0255                                                       # % (Feld wie aus frd_lesen; P18 Nase)
peeq[1] = 0.0015                                                       # 0,0015 % < Schwelle 0,002 % (Unterschwingen)
h0 = R.eigenspannung_pruefen(_auftrag([pl, lin, lin]), nz, {"nodal_peeq": peeq})
check("N109 Hinweis „bleibende Verformung … Eigenspannungen“ für das geflossene Bauteil (0,0255 %, 1 Knoten über 0,002 %)",
      len(h0) == 1 and "„T0“" in h0[0] and "bleibende Verformung" in h0[0] and "0.0255 %" in h0[0] and "1 Knoten" in h0[0]
      and "Eigenspannungen" in h0[0], h0)
check("N109 kein Hinweis ohne Fließen (PEEQ ≤ 0,002 %), ohne plastischen Werkstoff oder ohne PEEQ-Feld",
      R.eigenspannung_pruefen(_auftrag([pl, lin, lin]), nz, {"nodal_peeq": np.minimum(peeq, 0.0015)}) == []
      and R.eigenspannung_pruefen(_auftrag([lin, lin, lin]), nz, {"nodal_peeq": peeq}) == []
      and R.eigenspannung_pruefen(_auftrag([pl, lin, lin]), nz, {}) == [])


# ------------------------------------------------------------------------------------------------ Fenster
def fenster(ordner):
    meld = []
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: meld.append((_n, str(a[1:3])[:300]))))
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    pj = os.path.join(ordner, [f for f in os.listdir(ordner) if f.endswith(".json")][0])
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    pump()
    w.load_project_file(pj)
    pump()
    return w, pj, meld


def stellung_zeigen(w, nr):
    voll = w._wg_voll()
    folge0 = w._st_folge0(voll)
    pos = next(i for i, b in enumerate(folge0) if b["art"] == "stellung" and b["e"]["teil"] == nr)
    w.stellung_slider.setValue(pos)
    pump(10)
    return folge0[pos]["e"], w._st_w


# ------------------------------------------------------------------------------------------------ A gespeichertes Ergebnis
print("== A  gerechnetes Nutzerprojekt P18 (Kopie)", flush=True)
tmp = tempfile.mkdtemp(prefix="kp1_")
if not os.path.isdir(GERECHNET):
    print(f"SKIP Teil A: {GERECHNET} fehlt", flush=True)
else:
    t0 = time.perf_counter()
    ordner = os.path.join(tmp, "P18_Schnapphaken")
    shutil.copytree(GERECHNET, ordner)
    w, pj, meld = fenster(ordner)
    pe = w.praezise_ergebnis
    check("Gespeichertes Exact-Ergebnis geladen", pe is not None, meld[:2])
    if pe is not None:
        if w.modus != "praezise":
            w.set_modus("praezise")
            pump(20)
        w.set_reiter(5)
        pump(10)
        w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
        pump(10)
        e37, sw = stellung_zeigen(w, 37)
        check("N113 Stellung 37 von 61 = Inkrement 36, Normalkraft 3,33 N, Reib/Normal = μ 0,2 ± 5 %",
              e37["n_teil"] == 61 and e37["exact_inkr"] == 36 and abs(e37["normalkraft"] - 3.326) < 0.01
              and abs(e37["reibkraft"] / e37["normalkraft"] - 0.2) <= 0.01,
              f"{e37['normalkraft']:.3f} N / {e37['reibkraft']:.3f} N")
        sp = sw["spiel"]
        tp = np.rint(np.asarray(sp.point_data["_part"]))
        u = np.asarray(sp.point_data["Verschiebung"], float)
        f = float(w.scale_spinbox.value())
        abw = float(np.abs(np.asarray(sp.points) - (sw["c"]["base"] + u)).max())
        ub = u[tp == 1]
        check("N113 Darstellung 1:1: Überhöhung 1, Punkte = Grundform + gerechnete Verschiebung; starrer Block als Ganzes "
              "verschoben (−3,015 mm in x, Streuung 0)",
              f == 1.0 and abw < 1e-9 and abs(ub[:, 0].mean() + 3.0147) < 1e-3 and float(np.ptp(ub, axis=0).max()) < 1e-9,
              f"Überhöhung {f:g}, Abweichung {abw:.2e} mm, Block u_x {ub[:, 0].mean():.4f} mm")
        d01, _ = eindringung(sp, 0, 1)
        d10, _ = eindringung(sp, 1, 0)
        grenze = float(pe.lastfall().inkremente[36]["contact_summary"][0]["spalt_grenze"])
        check("N113 Eindringtiefe an der angezeigten Fläche ≤ 0,1·h (Spaltgrenze des Programms) – kein sichtbares Einsinken",
              max(d01.max(), d10.max()) <= grenze,
              f"Haken→Block {d01.max():.4f} mm, Block→Haken {d10.max():.4f} mm, Grenze {grenze:.4f} mm")
        vm = np.asarray(sp.point_data[sw["c"]["anz"]], float)
        uv = np.asarray(sp.point_data["Verschiebung"], float)
        check("N113 starrer Block in der Stellung grau (Von-Mises NaN), Haken mit Werten, Verschiebung am Block gerechnet",
              np.isnan(vm[tp == 1]).all() and np.isfinite(vm[tp == 0]).all() and np.isfinite(uv[tp == 1]).all(),
              f"Block NaN {int(np.isnan(vm[tp == 1]).sum())}/{int((tp == 1).sum())}, Haken endlich "
              f"{int(np.isfinite(vm[tp == 0]).sum())}/{int((tp == 0).sum())}")
        # Endschritt: Von-Mises und Kontaktdruck am Block grau, Min-Fähnchen auf dem Haken
        w.stellung_slider.setValue(w.stellung_slider.maximum())
        pump(10)
        rs = w.result_surface
        tpe = np.rint(np.asarray(rs.point_data["_part"]))
        werte = {}
        for nm in ("Spannung Von-Mises (MPa)", "Kontaktdruck (MPa)", "Verschiebung X (mm)"):
            w.result_combo.setCurrentText(nm)
            pump(10)
            rs = w.result_surface
            anz = w.active_scalar
            from src import units as UN
            v = np.asarray(rs.point_data[UN.feld_anzeigename(anz)], float)
            werte[nm] = (np.isnan(v[tpe == 1]).all(), v)
        check("N113 Endschritt: Von-Mises und Kontaktdruck am starren Block grau (NaN), Verschiebung X dort −5 mm",
              werte["Spannung Von-Mises (MPa)"][0] and werte["Kontaktdruck (MPa)"][0]
              and np.allclose(werte["Verschiebung X (mm)"][1][tpe == 1], -5.0, atol=1e-6),
              {k: v[0] for k, v in werte.items()})
        w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
        pump(10)
        from src.postprocessing.minmax import find_extremes
        rs = w.result_surface
        ex = find_extremes([rs], UN.feld_anzeigename(w.active_scalar))
        pkt = [np.asarray(ex[k][0]) for k in ("max", "min") if ex.get(k) is not None]
        blk = np.asarray(rs.points)[tpe == 1]
        lo, hi = blk.min(0) - 1e-6, blk.max(0) + 1e-6
        im_block = [bool(np.all((p >= lo) & (p <= hi))) for p in pkt if np.size(p) == 3]
        check("N113 Min-/Max-Fähnchen Von-Mises nicht am starren Block", im_block and not any(im_block), str(ex)[:200])
        # N109 Herkunft mit Zahlen (Endzustand)
        lr = pe.lastfall()
        rest = lr.schritte[-1]
        kraft = rest.get("support_reactions") or []
        lag = max(float(np.abs(np.asarray(r_.get("force") or [0, 0, 0], float)).max()) for r_ in kraft) if kraft else np.nan
        cs = (rest.get("contact_summary") or [{}])[0]
        netz = pe.netz
        k0 = np.unique(netz.tets[netz.tet_teil == 0])
        pq = np.nan_to_num(np.asarray(rest["nodal_peeq"], float)) / 100.0
        vme = vm_aus(rest)
        plz = k0[pq[k0] > 1e-6]                                       # jeder Knoten, an dem der Werkstoff geflossen ist
        from scipy.spatial import cKDTree
        dist, _ = cKDTree(netz.knoten[plz]).query(netz.knoten[k0])
        weit = vme[k0][dist > 3.0]
        check("N109 Endzustand ohne Kontakt (Druck 0) und ohne Last (Lagerkraft < 1e−6 N)",
              (cs.get("normal_force") in (None, 0.0)) and float(np.nanmax(rest["nodal_contact_pressure"])) == 0.0 and lag < 1e-6,
              f"Lagerkraft max {lag:.1e} N")
        check("N109 Restspannung echt: Maximum an der geflossenen Zone (PEEQ > 0), > 3 mm davon ≤ 0,001 MPa (kein Rauschen)",
              len(plz) > 0 and float(np.max(vme[plz])) == float(np.max(vme[k0])) and float(weit.max()) <= 1e-3,
              f"{len(plz)} geflossene Knoten, VM max {np.max(vme[k0]):.4f} MPa, weit weg max {weit.max():.2e} MPa, "
              f"PEEQ max {100 * pq[k0].max():.4f} %")
        h_ = R.eigenspannung_pruefen(pe.auftrag, netz, rest)
        check("N109 Hinweis aus den Endfeldern: „Bauteil_1“ bleibende Verformung, plastische Dehnung bis 0,0255 %",
              len(h_) == 1 and "Bauteil_1" in h_[0] and "0.0255 %" in h_[0], h_)
        a_ = [x for x in pe.hinweise + lr.hinweise if "starrer Körper" in x]
        print(f"INFO Teil A {time.perf_counter() - t0:.1f} s; Hinweis starrer Körper (gespeichert, alter Text): {a_[:1]}",
              flush=True)
    w.close()
    pump()

# ------------------------------------------------------------------------------------------------ B Rechnung
if RECHNEN:
    print("== B  P18 neu in Exact (Kopie, Rechensperre!)", flush=True)
    if not os.path.isdir(GERECHNET):
        print("SKIP Teil B: Nutzerprojekt fehlt", flush=True)
    else:
        ordner = os.path.join(tmp, "neu")
        os.makedirs(ordner)
        for fn in os.listdir(GERECHNET):
            if fn.endswith((".json", ".stp")):
                shutil.copy2(os.path.join(GERECHNET, fn), ordner)
        w, pj, meld = fenster(ordner)
        t0 = time.perf_counter()
        w.on_solve_praezise()
        while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
            app.processEvents()
            time.sleep(0.05)
        pump(20)
        pe = w.praezise_ergebnis
        print(f"INFO Rechnung Exact (mit Vorlauf) {time.perf_counter() - t0:.1f} s", flush=True)
        check("B Rechnung fertig", pe is not None, meld[:3])
        if pe is not None:
            lr = pe.lastfall()
            hin = [h for h in lr.hinweise if "bleibende Verformung" in h]
            check("N109 Hinweis „bleibende Verformung … Eigenspannungen“ im Ergebnis", len(hin) == 1, hin)
            vm_ = float(np.nanmax(vm_aus(lr.schritte[-1])))
            check("B Endergebnis unverändert: Von-Mises max wie XS1 (≤ 0,1 %)", abs(vm_ / VM_ENDE_XS1 - 1) <= 1e-3,
                  f"{vm_:.5f} gegen {VM_ENDE_XS1:.5f} MPa")
            st_ = [x["e"] for x in ST.wiedergabefolge(w._wg_voll(), 0) if x["art"] == "stellung"]
            e37 = next((e for e in st_ if e["teil"] == 37), None)
            check("B Stellung 37: Reib/Normal = μ 0,2 ± 5 %", e37 is not None and e37.get("normalkraft")
                  and abs(e37["reibkraft"] / e37["normalkraft"] - 0.2) <= 0.01,
                  e37 and (e37.get("normalkraft"), e37.get("reibkraft")))
        w.close()
        pump()

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{n_pass}/{n_pass + n_fail} bestanden", flush=True)
os._exit(0 if ok else 1)
