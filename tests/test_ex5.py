# testart: gpu
"""EX5: Exact-Kontakt beim Gleiten über Kanten (Doku 33 „## EX5“, Doku 51 § 10.5a).

Rechnung wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve_praezise mit Rapid-Vorlauf):
  K  Prüfmodell „Klotz gleitet über Plattenende“ (eigene Erzeugung, tests/messung_ex5.modell): Stahlklotz 4 × 4 × 2 mit
     0,005 mm Übermaß auf einer Platte 20 × 10 × 2, Verschiebung der Oberseite 10 mm in +x – ab 8 mm ganz neben der Platte.
     Handrechnung: Kraft nach dem Ende = 0. Soll: Kraft hinter der Kante (Weg ≥ 8,4 mm) ≤ 1 % der größten Kraft davor;
     Gleitweg je Ausgabezeitpunkt höchstens eine Elementkante. Seit EX5 offen (Doku 42): K4/K5 rot, bis eine Lösung ohne
     Zeitverlust an P18 gefunden ist (Grenze des Gleitwegs je Inkrement gemessen: Prüfmodell grün, P18 > ×3 langsamer).
  S  Beispiel Schnapphaken (Kopie, scharfe Kanten): Ende R_z nicht schlechter als 3,15 N (−2,2 % gegen 3,219 N);
     keine Stellung mit Druck über einem Spalt > 5 % der Kraft (offen, Doku 42 – bleibt rot, bis behoben).
Aufruf: venv\\Scripts\\python.exe tests\\test_ex5.py [K|S]   (ohne Angabe beide, je ein eigener Prozess)
Dauer: K ≈ 1 min, S ≈ 8 min (RTX 3070 Laptop, Exact CPU).
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
ERG = []
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def _schnittbild(w, name, titel, felder, vmax):
    """Von-Mises-Schnitt y = Mitte durch das Exact-Netz (Skala 0 … vmax MPa) nach screenshots/ergebnisse/EX5_<name>.png."""
    try:
        import numpy as np
        import pyvista as pv
        g = w.praezise_ergebnis.gitter()
        if g is None:
            print(f"Hinweis: Bild {name}: kein Gitter", flush=True)
            return
        vm = np.asarray(felder.get("nodal_stress_vm"), dtype=float)
        u = np.asarray(felder.get("displacements"), dtype=float)
        if len(vm) == g.n_points:
            g.point_data["Von-Mises"] = vm
        if u.shape == (g.n_points, 3):
            g.points = np.asarray(g.points) + u
        s = g.slice(normal="y", origin=g.center)
        pl = pv.Plotter(off_screen=True, window_size=(1100, 650))
        pl.add_mesh(s, scalars="Von-Mises", clim=(0.0, vmax), cmap="turbo",
                    scalar_bar_args={"title": "Von-Mises (MPa)", "n_labels": 5, "color": "black"})
        pl.set_background("white")
        pl.add_text(titel, font_size=10, color="black")
        pl.view_xz()
        os.makedirs(BILDER, exist_ok=True)
        pl.screenshot(os.path.join(BILDER, f"EX5_{name}.png"))
        pl.close()
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print(f"Hinweis: Bild {name} nicht erstellt ({e})", flush=True)


def teil_k():
    import messung_ex5 as M
    from tests import test_kr4 as K4
    work = tempfile.mkdtemp(prefix="test_ex5_k_")
    pj = M.modell(work, name="KV")
    w, f, dt, meld = K4.exact(pj)
    print(f"K: Rechnung {dt:.1f} s", flush=True)
    pe = w.praezise_ergebnis
    check("K1 Exact-Ergebnis vorhanden", pe is not None, str([m for m in meld if m[0] == "critical"])[:200])
    if pe is None:
        return
    zeilen = M.auswerten(pe.lastfall())
    for z in zeilen:
        print(f"  Weg {z['weg']:6.2f} mm: Normalkraft {z['normal']}", flush=True)
    def kraft(z):                                         # ohne Kontaktkraft (None/NaN): kein Kontakt mehr = 0
        n = z["normal"]
        return 0.0 if n is None or n != n else abs(float(n))
    davor = max(kraft(z) for z in zeilen if z["weg"] <= 4.0 + 1e-6)
    danach = [kraft(z) for z in zeilen if z["weg"] >= 8.4 - 1e-6]
    check("K2 Kraft vor der Kante > 0", davor > 0.0, f"{davor:.1f} N")
    check("K3 Ausgabezeitpunkte hinter der Kante (Weg ≥ 8,4 mm)", len(danach) >= 2, str(len(danach)))
    check("K4 Kraft hinter der Kante ≤ 1 % der Kraft davor (Handrechnung 0)",
          bool(danach) and max(danach) <= 0.01 * davor, f"{max(danach) if danach else None} / {davor:.1f} N")
    wege = [z["weg"] for z in zeilen]
    schritt = max(b - a for a, b in zip([0.0] + wege[:-1], wege))
    check("K5 Gleitweg je Ausgabezeitpunkt ≤ Elementkante der Nebenseite (≤ 1 mm)", schritt <= 1.0,
          f"größter Schritt {schritt:.3f} mm")
    _schnittbild(w, "K_klotz_ende", "EX5 Klotz über Plattenende, Weg 10 mm: Von-Mises (Schnitt y = 0)",
                 pe.lastfall().felder, 50.0)
    w.close()


def teil_s():
    import messung_ex4 as M4
    work = tempfile.mkdtemp(prefix="test_ex5_s_")
    ordner = os.path.join(work, "SH")
    protokoll = []
    M4.diagnose(protokoll)
    app, w, pj, meld, pump = M4.fenster(ordner)
    t0 = time.perf_counter()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
    pump(20)
    dt = time.perf_counter() - t0
    print(f"S: Rechnung {dt:.1f} s", flush=True)
    pe = w.praezise_ergebnis
    check("S1 Exact-Ergebnis vorhanden", pe is not None, str(meld)[:200])
    if pe is None:
        return
    rz = None
    for sr in pe.lastfall().felder.get("support_reactions") or []:
        if str(sr.get("key", "")).startswith("bc_1_"):
            rz = abs(float(sr["force"][2]))
    check("S2 Ende R_z nicht schlechter als −2,2 % gegen 3,219 N", rz is not None and abs(rz - 3.219) <= 0.022 * 3.219 + 1e-3,
          f"{rz}")
    zeiten = protokoll[-1]["zeiten"] if protokoll else []
    schlecht = [(z["zeit"], z.get("spalt_umgekehrt"), z.get("spalt_anteil")) for z in zeiten
                if (z.get("spalt_anteil") or 0) > 0.05
                or any((u or {}).get("spalt_anteil", 0) > 0.05 for u in (z.get("spalt_umgekehrt") or []))]
    check("S3 keine Stellung mit Druck über einem Spalt > 5 % der Kraft (offen, Doku 42)", not schlecht,
          f"{len(schlecht)} Stellungen, erste Zeit {schlecht[0][0] if schlecht else '-'}")
    _schnittbild(w, "S_schnapphaken_ende", "EX5 Schnapphaken Ende: Von-Mises (Schnitt y = Mitte)", pe.lastfall().felder, 50.0)


def main(teil):
    if teil == "K":
        teil_k()
    if teil == "S":
        teil_s()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        code = main(sys.argv[1])
        sys.stdout.flush()
        from tests.prozessende import beenden
        beenden(code)
    import subprocess
    gesamt, ok_ = 0, 0
    for t_ in ("K", "S"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        gemeldet = False
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "K:", "S:")):
                print(z_, flush=True)
            m_ = re.match(r"(\d+)/(\d+) bestanden", z_)
            if m_:
                ok_, gesamt = ok_ + int(m_.group(1)), gesamt + int(m_.group(2))
                gemeldet = True
        if r_.returncode not in (0, 1) and not gemeldet:
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode}", flush=True)
            print(r_.stderr[-1500:], flush=True)
            gesamt += 1
    print(f"\n{ok_}/{gesamt} bestanden")
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(0 if ok_ == gesamt else 1)
