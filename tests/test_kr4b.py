# testart: gpu
"""KR4b: Prüfung „Kontaktfläche fehlt“ ohne Fehlalarm an der Spindel, Exact nach abgebrochenem Referenzlauf (Doku 33 „## KR4b“).

Rechnung wie im Programm (Hauptfenster offscreen, Projekt laden, Referenzlauf über `_rapid_vorlauf_fuer_netz` wie beim
Exact-Rechnen mit „Aus dem Rapid-Ergebnis verfeinern“):
  S  Spindel_kurz (Kopie aus <Referenzordner>\\N133_Spindel, eigenes Erzeugungsskript erzeuge_spindel.py; fehlt der Ordner:
     SKIP), Exact Grob, „Nein, nur Endergebnis“: Referenzlauf läuft durch (v5.3.96 … v5.3.99: Abbruch „Kontaktfläche fehlt
     … 1 Randpunkt“ NACH dem konvergierten Ergebnis, Fehlalarm der Voxeltreppe), Axialkraft am Block 16 083,5 N wie am
     23.11. (045bc3a, gleiche Rechnung ohne Prüfung) ±0,5 %, Exact bekommt die Referenz.
  A  Klotz gleitet gegen eine nicht gewählte Wand (Modell aus test_kr4 F): Referenzlauf bricht mit „Kontaktfläche fehlt“ ab →
     Rückfrage „Exact ohne Referenz rechnen?“; „Abbrechen“ startet nichts, „Ohne Referenz“ vernetzt nach der Geometrie mit
     Hinweis am Ergebnis; Meldung nennt die nicht gewählte Fläche mit Bauteilname.
  W  kleine Stelle (unter 20 Randknoten, Entscheid): kein Abbruch, Meldung am Ergebnis.
Aufruf: venv\\Scripts\\python.exe tests\\test_kr4b.py [S|A|W]   (ohne Angabe alle, je ein eigener Prozess)
Dauer: S ~1,5 min, A ~1,5 min, W ~1,5 min (RTX 3070 Laptop).
"""
import json
import os
import re
import sys
import shutil
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
from tests import test_kr4 as K4   # noqa: E402  – Modelle und Fensteraufbau

ERG = []
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
SPINDEL = r"<Referenzordner>\N133_Spindel\Spindel_kurz"
SOLL_FZ = 16083.5          # N, Block fest, Referenzlauf am 23.11. (045bc3a) und 0ed4b22 identisch


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def _laden(pj, zs):
    app, M, meld = K4._fenster()
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(pj)
    app.processEvents()
    w.zwischenschritte_rechnen = bool(zs)
    if zs:
        w.zwischenschritte_anzahl = zs
    w.set_modus("praezise")
    return w, meld


def _bild(w, name, titel, vmax, z):
    try:
        import numpy as np
        import pyvista as pv
        g = pv.wrap(w.actors["voxel"][0].mapper.GetInput()).copy()
        vm = np.asarray((w.computed_results or {}).get("stress_vm"), dtype=float)
        if len(vm) == g.n_points:
            g.point_data["Von-Mises"] = vm
        else:
            g.cell_data["Von-Mises"] = vm
        s = g.slice(normal="z", origin=(g.center[0], g.center[1], z if z is not None else g.center[2]))
        pl = pv.Plotter(off_screen=True, window_size=(1000, 800))
        pl.set_background("white")
        pl.add_mesh(s, scalars="Von-Mises", clim=(0.0, vmax), cmap="turbo",
                    scalar_bar_args={"title": "Von-Mises (MPa)", "n_labels": 5, "color": "black"})
        pl.add_text(titel, font_size=10, color="black")
        pl.view_xy()
        os.makedirs(BILDER, exist_ok=True)
        pl.screenshot(os.path.join(BILDER, f"KR4b_{name}.png"))
        pl.close()
    except Exception as e:  # noqa: BLE001 – Bild ist Beigabe
        print(f"Hinweis: Bild {name} nicht erstellt ({e})", flush=True)


def teil_s():
    import numpy as np
    if not os.path.isdir(SPINDEL):
        print(f"SKIP S: {SPINDEL} fehlt (Projekt nicht im Repository)", flush=True)
        return
    work = tempfile.mkdtemp(prefix="test_kr4b_s_")
    ziel = os.path.join(work, "Spindel_kurz")
    shutil.copytree(SPINDEL, ziel)
    pj = os.path.join(ziel, "Spindel_kurz.json")
    with open(pj, encoding="utf-8") as f_:
        d = json.load(f_)
    d.setdefault("praezise", {}).update(feinheit="Grob", aus_voxel=True)
    with open(pj, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=2, ensure_ascii=False)
    w, meld = _laden(pj, 0)
    t0 = time.perf_counter()
    w._rapid_vorlauf_fuer_netz()
    dt = time.perf_counter() - t0
    res = w.computed_results or {}
    ab = res.get("abbruch")
    fz = [abs(float(s_["force"][2])) for s_ in res.get("support_reactions") or [] if "Fest" in str(s_.get("subtype"))]
    print(f"S: {dt:.1f} s, Abbruch {str(ab)[:200]}, Fz Block {np.round(fz, 1).tolist()}", flush=True)
    check("S1 Referenzlauf läuft durch (kein „Kontaktfläche fehlt“ am einzelnen Randpunkt)", bool(res) and ab is None,
          str(ab)[:160])
    check("S2 Kontakt konvergiert", bool((res.get("contact") or {}).get("converged")))
    check("S3 Axialkraft am Block 16 083,5 N wie vor KR4 (±0,5 %)",
          bool(fz) and abs(fz[0] / SOLL_FZ - 1.0) <= 0.005, f"{fz[0] if fz else float('nan'):.1f} N")
    _bild(w, "S_Spindel_Referenz", f"KR4b Spindel_kurz Referenzlauf ({dt:.0f} s, kein Abbruch)", 400.0, 49.71)
    v = w._praezise_vorbereiten("Exact Rechnung")
    check("S4 Exact bekommt die Referenz (Netz aus dem Rapid-Ergebnis, keine Rückfrage)",
          v is not None and v[2] is not None and not getattr(w, "_praezise_ref_abbruch", None),
          "ohne Referenz" if v is not None and v[2] is None else "")
    w.close()


def teil_a():
    work = tempfile.mkdtemp(prefix="test_kr4b_a_")
    pj = K4.klotz_wand(work)
    with open(pj, encoding="utf-8") as f_:
        d = json.load(f_)
    d["praezise"]["aus_voxel"] = True
    with open(pj, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=2, ensure_ascii=False)
    w, meld = _laden(pj, 5)
    w._referenz_abbruch_antwort = "abbrechen"
    t0 = time.perf_counter()
    v = w._praezise_vorbereiten("Exact Rechnung")
    dt = time.perf_counter() - t0
    ab = (w.computed_results or {}).get("abbruch")
    print(f"A: Referenzlauf {dt:.1f} s, Abbruch {str(ab)[:200]}", flush=True)
    check("A1 Referenzlauf bricht ab (Kontaktfläche fehlt)", isinstance(ab, dict) and bool(ab.get("flaeche_fehlt")), str(ab)[:120])
    check("A2 „Abbrechen“ → Exact startet nicht", v is None)
    abbr = w._referenz_abbruch()
    check("A3 Abbruch des Referenzlaufs erkannt", isinstance(abbr, dict) and "Kontaktfläche fehlt" in str(abbr.get("text")))
    w._referenz_abbruch_antwort = "ohne"
    v = w._praezise_vorbereiten("Exact Rechnung")
    check("A4 „Ohne Referenz rechnen“ → Netz nach der Geometrie (kein Netz aus dem Teilergebnis)",
          v is not None and v[2] is None and bool(getattr(w, "_praezise_ref_abbruch", None)))
    q = w._praezise_quelle_text(None)
    check("A5 Fortschrittsfeld nennt den abgebrochenen Referenzlauf", "Referenzlauf (Rapid) ist abgebrochen" in q, q[:120])

    class _E:
        hinweise = []
    e_, h_ = _E(), []
    w._praezise_hinweis_ref_abbruch(e_, h_)
    check("A6 Ergebnis-Hinweis an erster Stelle: ohne Referenz, weil der Referenzlauf abgebrochen ist, mit Grund",
          bool(h_) and h_[0].startswith("Ohne Referenz gerechnet, weil der Referenzlauf") and "Kontaktfläche fehlt" in h_[0],
          (h_[0] if h_ else "")[:140])
    kurz, lang = w.konvergenz_meldung()
    print("A: Meldung", lang[-400:].replace("\n", " | "), flush=True)
    check("A7 Meldung nennt die nicht gewählte Fläche mit Bauteilname (Wand des Grundkörpers)",
          "nicht als Kontaktfläche gewählt" in lang and "„Grundkörper“" in lang and "Ebene" in lang, lang[-200:])
    w._referenz_abbruch_antwort = None
    _bild(w, "A_Referenz_abgebrochen", "KR4b Klotz gegen Wand: Referenzlauf abgebrochen (Kontaktfläche fehlt)", 100.0, None)
    w.close()


def teil_w():
    """W (Entscheid): kleine Stelle (unter FREMD_ABBRUCH_PUNKTE Randknoten) → kein Abbruch, Rechnung läuft zu
    Ende, Meldung „Kontaktfläche fehlt (kleine Stelle)“ am Ergebnis. Nachgestellt mit dem Klotz aus test_kr4 F und hoch
    gesetzter Abbruchgrenze (die Wand ergibt sonst 1 924 Randknoten = Abbruch)."""
    import src.physics.solver as S
    grenze = S.FREMD_ABBRUCH_PUNKTE
    check("W0 Abbruchgrenze 20 Randknoten (Entscheid)", grenze == 20, str(grenze))
    S.FREMD_ABBRUCH_PUNKTE = 10 ** 9
    work = tempfile.mkdtemp(prefix="test_kr4b_w_")
    w, res, dt, meld = K4.rapid(K4.klotz_wand(work), zs=5)
    S.FREMD_ABBRUCH_PUNKTE = grenze
    ab = res.get("abbruch")
    mw = [m for m in res.get("model_warnings") or [] if isinstance(m, dict) and "kleine Stelle" in str(m.get("title"))]
    print(f"W: {dt:.1f} s, Abbruch {str(ab)[:160]}, Meldung {str(mw)[:300]}", flush=True)
    check("W1 kleine Stelle: kein Abbruch, Ergebnis bis 100 % der Last", bool(res) and ab is None
          and res.get("displacements") is not None, str(ab)[:120])
    t_ = str(mw[0].get("text")) if mw else ""
    check("W2 Meldung am Ergebnis „Kontaktfläche fehlt an einer kleinen Stelle“ mit Ort und Abhilfe",
          "Kontaktfläche fehlt an einer kleinen Stelle" in t_ and "x = " in t_ and "in den Kontakt aufnehmen" in t_, t_[:160])
    _bild(w, "W_kleine_Stelle", f"KR4b kleine Stelle: weitergerechnet mit Meldung ({dt:.0f} s)", 100.0, None)
    w.close()


def main(teil):
    if teil == "S":
        teil_s()
    if teil == "A":
        teil_a()
    if teil == "W":
        teil_w()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        code = main(sys.argv[1])
        sys.stdout.flush()
        from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
        beenden(code)
    import subprocess
    gesamt, ok_ = 0, 0
    for t_ in ("S", "A", "W"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "SKIP")) or re.match(r"^(S|A|W)\w*: ", z_):
                print(z_, flush=True)
            m_ = re.match(r"(\d+)/(\d+) bestanden", z_)
            if m_:
                ok_, gesamt = ok_ + int(m_.group(1)), gesamt + int(m_.group(2))
        if r_.returncode not in (0, 1):
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode}\n{r_.stderr[-1500:]}", flush=True)
            gesamt += 1
    print(f"\n{ok_}/{gesamt} bestanden")
    sys.exit(0 if ok_ == gesamt and gesamt else 1)
