# testart: gpu
"""Zwischenspeicher über Rechnungen hinweg (ab v4.2.29, Paket Z1, Doku 44 § 8.3 und 27).
Aufruf: venv\\Scripts\\python.exe tests\\test_wiederverwenden.py      (GPU; läuft in der Validierungs-Suite mit)

Ein erneutes „Lösen“ im selben Fenster behält Randzellen, Lagerzeilen, Flächendreiecke, Gitterindizes, Feld-Mapper und
Multigrid-Hierarchie (`MainWindow._solve_cache`), solange Netz, CAD, Werkstoffe, Kontakt und Gitterausrichtung gleich
sind. Geprüft wird, über das echte Programm (`src/fem_api.Projekt`, `on_solve` wie im GUI):

  * Kraft ändern → erneut lösen: Zwischenspeicher wirksam (Randzellen nicht neu, Lagerzeilen und Hierarchie aus dem
    Zwischenspeicher) und das Ergebnis gleich einer frischen Rechnung in einem NEUEN Prozess (Stufe „bitgleich“ bzw.
    „Atomics-Streuung“ wie tests/messung_referenz.py: u ≤ 1e-7, σ_vM ≤ 2e-6 relativ, Iterationen nicht mehr);
  * Lager ändern: Lagerzeilen und Hierarchie neu, Randzellen bleiben; Ergebnis = frische Rechnung;
  * Werkstoff ändern, Netz neu (Auflösung), Kontaktart ändern: muss neu aufbauen (kein Treffer), Ergebnis = frisch;
  * gleiche Eingaben noch einmal lösen: Ergebnis gleich;
  * Speicher: Freigabe bei Voxelisieren, Neu, Topologie, Abbruch/Fehler und bei knappem GPU-Speicher (vor der Prüfung).
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

CASES = os.path.join(ROOT, "validation", "cases")
TOL_U = 1e-7            # Atomics-Streuung: Verschiebung, bezogen auf max |u| (wie tests/messung_referenz.py)
TOL_S = 2e-6            # Atomics-Streuung: Von-Mises, bezogen auf max σ_vM


# ----------------------------------------------------------------------------------------------------------------
# Änderungen am Projekt (gleich im Fenster nach der 1. Rechnung und im frischen Prozess vor der 1. Rechnung)
# ----------------------------------------------------------------------------------------------------------------
def aend_kraft(p):
    p.setze_wert(1, [0.0, 400.0, -900.0])


def aend_lager(p):
    """Ein Gleitlager wird zum festen Lager (gleiche Fläche, anderer Typ)."""
    w, M = p._w, p._M
    bc = next(b for b in w.bcs if b["type"] == "support")
    sub = M.SUPPORT_TYPES[0]
    w._apply_bc_to_selection("support", sub, "", M.bc_display_text("support", sub, ""), override_faces=bc["face_entries"],
                             existing_key=bc["key"], torque_center=bc.get("torque_center"))


def aend_werkstoff(p):
    p.setze_material(E=70000.0, nu=0.33)


def aend_netz(p):
    p._w.res_spinbox.setValue(60)


def aend_kontakt(p):
    p._w.contacts[0]["type"] = "bonded"


# Szenario: Fall, Änderung, erwartete Wiederverwendung (Randzellen / Lagerzeilen / Hierarchie), Netz neu?
SZENARIEN = {
    "kraft": dict(fall="T02_Kragbalken_KraftVektor", aend=aend_kraft, cut=True, lager=True, mg=True, netz=False),
    "lager": dict(fall="K3_Kontakt_Bloecke_Druck", aend=aend_lager, cut=True, lager=4, mg=False, netz=False),
    "werkstoff": dict(fall="T02_Kragbalken_KraftVektor", aend=aend_werkstoff, cut=False, lager=False, mg=False,
                      netz=False),
    "netz": dict(fall="K3_Kontakt_Bloecke_Druck", aend=aend_netz, cut=False, lager=False, mg=False, netz=True),
    "kontakt": dict(fall="K3_Kontakt_Bloecke_Druck", aend=aend_kontakt, cut=False, lager=False, mg=False, netz=False),
}


def projektdatei(fall, work):
    import shutil
    d = json.load(open(os.path.join(CASES, fall + ".json"), encoding="utf-8"))
    shutil.copy(os.path.join(CASES, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    pfad = os.path.join(work, fall + ".json")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    return pfad


def felder(w):
    r = w.computed_results
    sr = r.get("support_reactions") or []
    return {"u": np.asarray(r["displacements"], dtype=np.float64), "vm": np.asarray(r["nodal_stress_vm"], dtype=np.float64),
            "it": np.array([int(r.get("iterations", -1))]),
            "reak": np.array([s["force"] for s in sr], dtype=np.float64).reshape(-1, 3)}


# ----------------------------------------------------------------------------------------------------------------
# Frische Rechnung in einem neuen Prozess:  --lauf <Szenario> <Ausgabe.npz> <Projektdatei>
# ----------------------------------------------------------------------------------------------------------------
def lauf_frisch(name, ausgabe, pfad):
    from src.fem_api import Projekt
    sz = SZENARIEN[name]
    p = Projekt(pfad)
    sz["aend"](p)
    p.loese()
    np.savez(ausgabe, **felder(p._w))
    p.schliessen()


def stufe(a, b):
    """Stufe des Vergleichs a (Wiederverwendung) gegen b (frisch): 'bitgleich' / 'Atomics-Streuung' / 'Abweichung'."""
    du = float(np.max(np.abs(a["u"] - b["u"])) / max(np.max(np.abs(b["u"])), 1e-300))
    ds = float(np.nanmax(np.abs(a["vm"] - b["vm"])) / max(np.nanmax(np.abs(b["vm"])), 1e-300))
    mehr = int(a["it"][0]) - int(b["it"][0])
    ident = np.array_equal(a["u"], b["u"]) and np.array_equal(a["vm"], b["vm"], equal_nan=True) and mehr == 0
    if ident:
        return "bitgleich", du, ds, mehr
    if du <= TOL_U and ds <= TOL_S and mehr <= 0:
        return "Atomics-Streuung", du, ds, mehr
    return "Abweichung", du, ds, mehr


if len(sys.argv) > 1 and sys.argv[1] == "--lauf":
    lauf_frisch(sys.argv[2], sys.argv[3], sys.argv[4])
    sys.stdout.flush()
    sys.exit(0)

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src.fem_api import Projekt                                         # noqa: E402
import warp as wp                                                       # noqa: E402


def gpu_belegt():
    wp.synchronize()
    return int(wp.get_mempool_used_mem_current("cuda:0"))


def mit_ausgabe(fn):
    """fn() ausführen und die Ausgabe des Solvers mitschneiden (Zeilen zur Wiederverwendung)."""
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer):
        fn()
    return puffer.getvalue()


def szenario(name):
    sz = SZENARIEN[name]
    work = tempfile.mkdtemp(prefix=f"fem_wiederverwenden_{name}_")
    try:
        pfad = projektdatei(sz["fall"], work)
        p = Projekt(pfad)
        w = p._w
        zaehler = {"cut": 0}
        from src.physics import solver as S
        orig_cut = S.WarpSolver._cut_cells

        def cut_gezaehlt(self, *a, **k):
            zaehler["cut"] += 1
            return orig_cut(self, *a, **k)
        S.WarpSolver._cut_cells = cut_gezaehlt
        try:
            p.loese()
            erst = zaehler["cut"]
            wc0 = w._solve_cache
            check(f"[{name}] 1. Rechnung: Zwischenspeicher am Fenster angelegt (Randzellen, Hierarchie)",
                  wc0 is not None and wc0["cut"] is not None and "mg" in wc0["setup"] and erst == 1,
                  f"Randzellen {erst}×, Hierarchie {'mg' in (wc0 or {}).get('setup', {})}")
            sz["aend"](p)
            if sz["netz"]:
                w.on_voxelize()                      # neue Auflösung: wie im GUI zuerst voxelisieren
            nach_voxel = w._solve_cache
            aus = mit_ausgabe(w.on_solve)
            neu = zaehler["cut"] - erst
            a = felder(w)
        finally:
            S.WarpSolver._cut_cells = orig_cut
        wc1 = w._solve_cache
        treffer_lager = len(re.findall(r"support \[.*\]: aus dem Zwischenspeicher", aus))
        treffer_mg = "Hierarchie aus dem Zwischenspeicher" in aus
        check(f"[{name}] erneutes Lösen: Randzellen {'wiederverwendet' if sz['cut'] else 'neu berechnet'}",
              (neu == 0) == sz["cut"], f"{neu} Neuberechnung(en)")
        erw_lager = int(sz["lager"])          # True = 1 Lager (T02), Zahl = so viele; das geänderte Lager wird neu verarbeitet
        check(f"[{name}] erneutes Lösen: {erw_lager} Lager aus dem Zwischenspeicher (nur ein geändertes wird neu verarbeitet)",
              treffer_lager == erw_lager, f"{treffer_lager} Lager aus dem Zwischenspeicher")
        check(f"[{name}] erneutes Lösen: Multigrid-Hierarchie {'wiederverwendet' if sz['mg'] else 'neu aufgebaut'}",
              treffer_mg == sz["mg"], aus.count("Hierarchie aus dem Zwischenspeicher"))
        if name in ("kraft", "lager"):
            check(f"[{name}] derselbe Zwischenspeicher am Fenster (Netz, Werkstoff, Kontakt gleich)",
                  wc1 is wc0, "")
        elif sz["netz"]:
            check(f"[{name}] Voxelisieren verwirft den Zwischenspeicher (GPU-Speicher frei)", nach_voxel is None, "")
        else:
            check(f"[{name}] geänderte Eingabe: neuer Zwischenspeicher statt Treffer", wc1 is not wc0 and wc1 is not None, "")
        # frische Rechnung im neuen Prozess
        ausgabe = os.path.join(work, "frisch.npz")
        r = subprocess.run([sys.executable, "-X", "faulthandler", os.path.abspath(__file__), "--lauf", name, ausgabe, pfad],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode != 0 or not os.path.exists(ausgabe):
            check(f"[{name}] frische Rechnung im neuen Prozess", False, f"Rückgabe {r.returncode}: " + (r.stdout + r.stderr)[-2500:])
        else:
            b = dict(np.load(ausgabe))
            s, du, ds, mehr = stufe(a, b)
            check(f"[{name}] Ergebnis = frische Rechnung im neuen Prozess (Stufe {s})", s != "Abweichung",
                  f"max|Δu|/max|u| {du:.1e}, max|Δσ_vM|/max σ_vM {ds:.1e}, Iterationen {int(a['it'][0])} gegen "
                  f"{int(b['it'][0])}")
        p.schliessen()
    finally:
        import shutil
        shutil.rmtree(work, ignore_errors=True)


NUR = sys.argv[sys.argv.index("--nur") + 1:] if "--nur" in sys.argv else []     # nur diese Szenarien (Fehlersuche)
for n_ in SZENARIEN:
    if not NUR or n_ in NUR:
        szenario(n_)

if NUR:
    print("ALLE TESTS OK" if ok else "FEHLER")
    sys.exit(0 if ok else 1)
# --- gleiche Eingaben noch einmal lösen; Speicher freigeben ---------------------------------------------------------
work = tempfile.mkdtemp(prefix="fem_wiederverwenden_speicher_")
try:
    pfad = projektdatei("K3_Kontakt_Bloecke_Druck", work)
    p = Projekt(pfad)
    w = p._w
    p.loese()
    a = felder(w)
    wc0 = w._solve_cache
    aus = mit_ausgabe(w.on_solve)
    b = felder(w)
    s, du, ds, mehr = stufe(b, a)
    check("Gleiche Eingaben noch einmal lösen: Treffer, Ergebnis gleich (Stufe " + s + ")",
          w._solve_cache is wc0 and "Hierarchie aus dem Zwischenspeicher" in aus and s != "Abweichung",
          f"{du:.1e} / {ds:.1e}")
    # Speicher: Freigabe misst den belegten Warp-Speicher
    voll = gpu_belegt()
    w._solve_cache_leeren("Test")
    leer = gpu_belegt()
    check("Freigabe: Zwischenspeicher None, belegter GPU-Speicher sinkt deutlich (Hierarchie)",
          w._solve_cache is None and voll - leer > 8 * 2 ** 20, f"{voll / 2 ** 20:.0f} → {leer / 2 ** 20:.0f} MB")
    p.loese()
    voll = gpu_belegt()
    w.on_voxelize()
    leer = gpu_belegt()
    check("Voxelisieren: Zwischenspeicher verworfen, GPU-Speicher sinkt", w._solve_cache is None and voll - leer > 8 * 2 ** 20,
          f"{voll / 2 ** 20:.0f} → {leer / 2 ** 20:.0f} MB")
    # Fehler/Abbruch in der Rechnung: kein halbfertiger Zwischenspeicher
    from src.physics import solver as S
    orig_solve = S.WarpSolver.solve

    def kaputt(self):
        self._setup_begin()["mg"] = {"mg": None, "digest": "x", "dirty": False, "kd": None}   # halbfertiger Eintrag
        raise RuntimeError("Test: Rechnung abgebrochen")
    S.WarpSolver.solve = kaputt
    w._show_error_dialog = lambda *a, **k: None          # der Fehlerdialog würde ohne Bildschirm blockieren
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            w.on_solve()
    finally:
        S.WarpSolver.solve = orig_solve
    check("Fehler in der Rechnung: Zwischenspeicher verworfen, kein Ergebnis", w._solve_cache is None
          and w.computed_results is None, "")
    # Rechnung nach dem Fehler: frisch und richtig
    aus = mit_ausgabe(w.on_solve)
    c = felder(w)
    s, du, ds, mehr = stufe(c, a)
    check("Rechnung nach dem Fehler: neu aufgebaut, Ergebnis gleich (Stufe " + s + ")",
          "Hierarchie aus dem Zwischenspeicher" not in aus and w._solve_cache is not None and s != "Abweichung",
          f"{du:.1e} / {ds:.1e}")
    # knapper GPU-Speicher: vor der Modellprüfung zuerst den Zwischenspeicher freigeben
    from src.ui import resources as R
    orig_status = R.gpu_status
    try:
        R.gpu_status = lambda device="cuda:0": (True, 4 * 2 ** 30, 8 * 2 ** 30, "Test")
        w._solve_cache_vor_pruefung()
        behalten = w._solve_cache is not None
        wc_ = w._solve_cache
        R.gpu_status = lambda device="cuda:0": (True, 1 * 2 ** 20, 8 * 2 ** 30, "Test")
        w._solve_cache_vor_pruefung()
        freigegeben = w._solve_cache is None
    finally:
        R.gpu_status = orig_status
    check("Vor der Modellprüfung: genug freier GPU-Speicher → behalten, knapper Speicher → zuerst freigeben",
          behalten and wc_ is not None and freigegeben, "")
    p.loese()
    voll = gpu_belegt()
    p.schliessen()
    leer = gpu_belegt()
    check("Fenster schließen: Zwischenspeicher freigegeben (sonst fehlt der Speicher für das nächste Projekt)",
          w._solve_cache is None and voll - leer > 8 * 2 ** 20, f"{voll / 2 ** 20:.0f} → {leer / 2 ** 20:.0f} MB")
    p = Projekt(pfad)
    p.loese()
    check("Projekt neu geladen: eigener Zwischenspeicher, nicht der des vorigen Fensters", p._w._solve_cache is not None, "")
    p._w.on_new_project()
    check("Neues leeres Projekt: Zwischenspeicher verworfen", p._w._solve_cache is None, "")
    p.schliessen()
finally:
    import shutil
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
