# testart: gpu
"""VB1: Rapid-Vorbereitung bei fein unterteilten Freiformflächen (Doku 33 „## VB1“).

  N  Netze (nur CPU, ≈ 2 min): fein_netz.vernetzen (Hilfsprozesse und im Prozess) bitgleich zu importer.fine_part_mesh
     und contact._flaechen_netz – Zahnrad-Prüfpaar (tests/erzeuge_zahnrad_v0.py, n = 16), Beispiel Schnapphaken,
     Spindel_kurz (<Referenzordner>, sonst SKIP).
  R  Rechnung wie im Programm (Hauptfenster offscreen, GPU, ≈ 4 min): Zahnrad n = 16 – feines Netz der ganzen Bauteile wird
     nicht erzeugt (gewählte Kontaktflächen, kein großes Gleiten), Ergebnis gleich wie mit vorab erzeugtem Netz (Verschiebung
     und Randzellen bitgleich, Knotenspannungen innerhalb der Streuung zweier gleicher GPU-Läufe, gemessen 3·10⁻⁷);
     Schnapphaken (großes Gleiten) – das feine Netz wird erzeugt und ist dasselbe wie importer.fine_part_mesh.
  T  Zeit (GPU, ≈ 3 min): „Vorbereitung“ beim Zahnrad mit n = 60 Stützpunkten je Flanke ≤ 2 × der mit n = 16.
Aufruf: venv\\Scripts\\python.exe tests\\test_vb1.py [N|R|T]   (ohne Angabe alle Abschnitte, je ein eigener Prozess)
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:  # noqa: BLE001
    pass
ERG = []
SPINDEL = r"<Referenzordner>\N133_Spindel\Spindel_kurz\Spindel_kurz.json"
STREUUNG = 1e-6          # Knotenspannungen: zwei gleiche GPU-Läufe streuen bis 3·10⁻⁷ relativ (Doku 33 „## VB1“)


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def zahnrad(n, ziel):
    """Zahnrad-Prüfpaar mit n Stützpunkten je Flanke (Erzeugung tests/erzeuge_zahnrad_v0.py, nur n geändert)."""
    spec = importlib.util.spec_from_file_location("zr_vb1", os.path.join(ROOT, "tests", "erzeuge_zahnrad_v0.py"))
    zr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(zr)
    zr.zahnprofil.__defaults__ = (int(n), False)
    return zr.projekt(ziel)


def kopie(quelle):
    if not os.path.isfile(quelle):
        print(f"SKIP: {quelle} fehlt (Projekt nicht im Repository)", flush=True)
        return None
    ziel = os.path.join(tempfile.mkdtemp(prefix="test_vb1_"), os.path.basename(os.path.dirname(quelle)))
    shutil.copytree(os.path.dirname(quelle), ziel)
    return os.path.join(ziel, os.path.basename(quelle))


def gleich(a, b):
    import numpy as np
    if a is None or b is None:
        return a is None and b is None
    return (a.n_points == b.n_points and a.n_cells == b.n_cells
            and np.array_equal(np.asarray(a.points), np.asarray(b.points))
            and np.array_equal(np.asarray(a.faces), np.asarray(b.faces)))


# ------------------------------------------------------------------ N: Netze bitgleich
def teil_n():
    from src.geometry import fein_netz as FN
    from src.geometry.importer import fine_part_mesh, load_step_parts
    from src.physics.contact import _flaechen_hash, _flaechen_netz, _modell_diagonale
    from src.flaechenwahl import aufloesen
    projekte = [("Zahnrad n=16", zahnrad(16, os.path.join(tempfile.mkdtemp(prefix="test_vb1_"), "ZR"))),
                ("Schnapphaken", kopie(os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken.json"))),
                ("Spindel_kurz", kopie(SPINDEL))]
    for name, pj in projekte:
        if pj is None:
            continue
        with open(pj, encoding="utf-8") as f:
            d = json.load(f)
        parts = load_step_parts(os.path.join(os.path.dirname(pj), d["cad_path"]))
        used = sorted({int(c["part_a"]) for c in d["contacts"]} | {int(c["part_b"]) for c in d["contacts"]})
        gruppen = []
        for c in d["contacts"]:
            if c.get("faces_a") and c.get("faces_b"):
                for teil, hs in ((int(c["part_a"]), c["faces_a"]), (int(c["part_b"]), c["faces_b"])):
                    gruppen.append(aufloesen([(f_, _flaechen_hash(f_)) for f_ in parts[teil]["shape"].faces()], hs,
                                             _modell_diagonale(parts))[0])
        bt = [parts[t]["shape"] for t in used]
        t = time.perf_counter()
        alt_g, alt_b = [_flaechen_netz(g) for g in gruppen], [fine_part_mesh(s) for s in bt]
        t_alt = time.perf_counter() - t
        for par in (True, False):
            t = time.perf_counter()
            neu_g, neu_b = FN.vernetzen(gruppen, bt, parallel=par)
            dt = time.perf_counter() - t
            ok = all(gleich(a, b) for a, b in zip(alt_g + alt_b, neu_g + neu_b)) and len(neu_g) == len(alt_g)
            check(f"N {name}: Flächen- und Bauteilnetze bitgleich ({'Hilfsprozesse' if par else 'im Prozess'})", ok,
                  f"{len(gruppen)} Flächengruppen, {len(bt)} Bauteile; bisher {t_alt:.1f} s, neu {dt:.1f} s")
    # abgestürzter Hilfsprozess: Fehler statt endlosen Wartens (der Aufrufer vernetzt dann im Prozess)
    from concurrent.futures.process import BrokenProcessPool
    t = time.perf_counter()
    try:
        FN._im_pool([("absturz",)], 1)
        gemeldet = False
    except BrokenProcessPool:
        gemeldet = True
    check("N Hilfsprozess abgestürzt: Fehler gemeldet statt Warten", gemeldet and time.perf_counter() - t < 60,
          f"{time.perf_counter() - t:.1f} s")


# ------------------------------------------------------------------ R/T: Rechnung wie im Programm
FENSTER = []


def aufraeumen():
    """Fenster, Anzeige und Hintergrund-Threads vor dem Prozessende schließen (sonst Zugriffsverletzung beim Beenden,
    wie bei test_ablauf_anwender bekannt)."""
    from PySide6.QtWidgets import QApplication
    for w in FENSTER:
        try:
            pool = getattr(w, "_prep_pool", None)
            if pool is not None:
                pool.shutdown(wait=True)
            w.plotter.close()
            w.close()
        except Exception:  # noqa: BLE001
            pass
    app = QApplication.instance()
    if app is not None:
        for _ in range(10):
            app.processEvents()


def fenster():
    from tests.test_kr4 import _fenster
    app, M, meld = _fenster()
    w = M.MainWindow()
    FENSTER.append(w)
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    return app, w, meld


def rechnen(pj, vorab_fein=False, nur_vorbereitung=False):
    """Projekt laden, Rapid rechnen. Rückgabe (Fenster, Dauer der Stufe „Vorbereitung“ s, Ergebnis-Dict)."""
    from src.progress_window import SolveProgress
    app, w, meld = fenster()
    w.load_project_file(pj)
    app.processEvents()
    if w.modus != "schnell":
        w.set_modus("schnell")
    if vorab_fein:                                    # bisheriger Ablauf: feines Bauteilnetz vor der Rechnung
        from src.geometry.fein_netz import netz_von
        for m in w._contact_meshes() or []:
            netz_von(m)
    stufen = []
    alt = SolveProgress.stage

    class _Fertig(BaseException):
        pass

    def stage(self_, name, *a, **k):
        stufen.append((time.perf_counter(), str(name)))
        if nur_vorbereitung and len(stufen) >= 2:
            raise _Fertig()
        return alt(self_, name, *a, **k)
    SolveProgress.stage = stage
    try:
        w.on_solve()
    except _Fertig:
        pass
    finally:
        SolveProgress.stage = alt
    for _ in range(20):
        app.processEvents()
    t_vorb = next((stufen[i + 1][0] - stufen[i][0] for i in range(len(stufen) - 1) if stufen[i][1] == "Vorbereitung"), None)
    return w, t_vorb, getattr(w, "computed_results", None)


def teil_r():
    import numpy as np
    pj = zahnrad(16, os.path.join(tempfile.mkdtemp(prefix="test_vb1_"), "ZR"))
    w1, t1, r1 = rechnen(pj)
    fein = [p.get("mesh_contact") for p in w1.cad_parts]
    check("R Zahnrad: feines Netz der ganzen Bauteile nicht erzeugt (gewählte Flächen, kein großes Gleiten)",
          all(m is None for m in fein), f"Vorbereitung {t1:.1f} s")
    w2, t2, r2 = rechnen(pj, vorab_fein=True)
    check("R Zahnrad (Vergleich): feines Netz vorab erzeugt", all(p.get("mesh_contact") is not None for p in w2.cad_parts),
          f"Vorbereitung {t2:.1f} s")
    ok = isinstance(r1, dict) and isinstance(r2, dict)
    check("R Zahnrad: beide Rechnungen mit Ergebnis", ok)
    if ok:
        for k in ("displacements", "cell_volume_fraction"):
            check(f"R Zahnrad: {k} bitgleich", np.array_equal(np.asarray(r1[k]), np.asarray(r2[k])))
        a, b = np.asarray(r1["nodal_stress_vm"], float), np.asarray(r2["nodal_stress_vm"], float)
        rel = float(np.abs(a - b).max() / max(np.abs(a).max(), 1e-30))
        check("R Zahnrad: Knotenspannung Von-Mises innerhalb der GPU-Streuung", rel <= STREUUNG, f"rel. {rel:.1e}")
    pj2 = kopie(os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken.json"))
    w3, _, r3 = rechnen(pj2)
    from src.geometry.importer import fine_part_mesh
    m3 = [p.get("mesh_contact") for p in w3.cad_parts]
    check("R Schnapphaken (großes Gleiten): feines Bauteilnetz erzeugt", all(m is not None for m in m3))
    check("R Schnapphaken: feines Bauteilnetz = importer.fine_part_mesh",
          all(m is not None and gleich(m, fine_part_mesh(p["shape"])) for m, p in zip(m3, w3.cad_parts)))
    check("R Schnapphaken: Ergebnis vorhanden", isinstance(r3, dict) and "displacements" in r3)


def teil_t():
    zeiten = {}
    for n in (16, 60):
        pj = zahnrad(n, os.path.join(tempfile.mkdtemp(prefix="test_vb1_"), f"ZR{n}"))
        _, t, _ = rechnen(pj, nur_vorbereitung=True)
        zeiten[n] = t
        print(f"  n = {n}: Vorbereitung {t:.1f} s", flush=True)
    check("T Zahnrad: Vorbereitung n = 60 ≤ 2 × n = 16", zeiten[60] is not None and zeiten[16] is not None
          and zeiten[60] <= 2.0 * zeiten[16], f"{zeiten[16]:.1f} s → {zeiten[60]:.1f} s")


def main(teil):
    if teil:
        {"N": teil_n, "R": teil_r, "T": teil_t}[teil]()
        print(f"Ergebnis {teil}: {sum(ERG)}/{len(ERG)} bestanden", flush=True)
        aufraeumen()
        sys.stdout.flush()
        os._exit(0 if all(ERG) else 1)
    gesamt, ok = 0, 0
    for t_ in ("N", "R", "T"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
        vollstaendig = False
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "SKIP", "  n =")):
                print(z_, flush=True)
                if z_.startswith(("PASS", "FAIL")):
                    gesamt += 1
                    ok += z_.startswith("PASS")
            vollstaendig = vollstaendig or z_.startswith(f"Ergebnis {t_}:")
        if r_.returncode not in (0, 1):
            if vollstaendig:
                # vorbestehend: Zugriffsverletzung beim Prozessende nach mehreren Rechnungen im Fenster (auch mit dem Code vor
                # VB1, Doku 33 „## VB1“ Nr. 10) – alle Prüfungen sind oben einzeln gezählt
                print(f"HINWEIS Abschnitt {t_}: Absturz beim Prozessende (Code {r_.returncode}) nach vollständigem Ergebnis",
                      flush=True)
            else:
                print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode} vor dem Ergebnis", flush=True)
                gesamt += 1
    # RR2: Schlusszeile in einer Form, die die Suite erkennt (testauswertung; „n/m bestanden“ nach dem Namen nicht)
    print(f"test_vb1: {ok}/{gesamt} {'ALLE PASS' if ok == gesamt and gesamt else 'FEHLER'}", flush=True)
    sys.exit(0 if ok == gesamt and gesamt else 1)


if __name__ == "__main__":
    main(sys.argv[1].upper() if len(sys.argv) > 1 else None)
