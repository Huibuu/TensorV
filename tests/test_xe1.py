# testart: gpu
"""Paket XE1 (Exact-Reste, Doku 33 „## XE1“).

Teil A – TM3-Rest: Randbedingungen auf DECKUNGSGLEICHEN Flächen zweier Bauteile (gleicher Flächen-Hash).
  Testbaugruppe (selbst gebaut): Quader A 20×10×10 mm (x 0…20) und Stab B 100×10×10 mm (x 20…120), Stirn an Stirn, ohne
  Kontakt (nicht verbunden). Die Stirnflächen bei x = 20 sind deckungsgleich (gleicher Hash).
  Fall B: A fest bei x = 0; B fest auf SEINER Stirnfläche x = 20, Kraft +1000 N in x auf B bei x = 120.
          Soll: u_x(B, x = 120) = F·L/(E·A) = 4,762e-3 mm (±5 %), A bleibt in Ruhe.
  Fall A (Spiegel): A fest auf SEINER Stirnfläche x = 20, Kraft −1000 N in x auf A bei x = 0; B fest bei x = 120.
          Soll: u_x(A, x = 0) = −F·L_A/(E·A) = −9,524e-4 mm (±5 %).
  A1 Auftrag (Exact, wie „Exact rechnen“ im Fenster): Lager auf der Fläche des richtigen Bauteils.
  A2 Projekt speichern und laden: Lager hängt danach am richtigen Bauteil (Rapid).
  A3 Rechnung Exact und Rapid (aus der gespeicherten Projektdatei): Sollwerte, Rapid ↔ Exact ±5 %.
  A4 Altprojekt ohne Bauteilangabe je Fläche: Rapid (Laden) und Exact wählen dasselbe Bauteil, Exact gibt einen Hinweis.
Aufruf: venv\\Scripts\\python.exe tests\\test_xe1.py [--teil A]
"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import numpy as np                                                  # noqa: E402

ERG = []
T0 = time.perf_counter()
WORK = tempfile.mkdtemp(prefix="fem_xe1_")
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
E_STAHL, F = 210000.0, 1000.0
U_B = F * 100.0 / (E_STAHL * 100.0)                                # 4,762e-3 mm
U_A = -F * 20.0 / (E_STAHL * 100.0)                                # −9,524e-4 mm


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


def baugruppe(pfad):
    from build123d import Align, Box, Compound, Pos, export_step
    M = (Align.MIN,) * 3
    a = Box(20, 10, 10, align=M)
    b = Pos(20, 0, 0) * Box(100, 10, 10, align=M)
    export_step(Compound(children=[a, b]), pfad)


def teil_a():
    print("== A Randbedingungen auf deckungsgleichen Flächen zweier Bauteile (TM3-Rest)", flush=True)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)          # noqa: F841
    import gui_like as G
    import src.main as M
    from src.bc_arten import Art
    from src.fem_api import Projekt, praezise_rechnen
    step = os.path.join(WORK, "xe1_stirn.step")
    baugruppe(step)
    w = M.MainWindow()
    w.on_import_cad(step)
    parts = w.cad_parts
    w.contacts = []                                                 # wie „Kontakt löschen“: die Bauteile sind nicht verbunden
    w._geloeschte_kontakte = {(0, 1)}
    check("Testbaugruppe: 2 Bauteile, A (20 mm) vor B (100 mm)", len(parts) == 2
          and parts[0]["shape"].bounding_box().max.X < 20.5, f"{len(parts)} Bauteile")
    ia, ib = 0, 1
    fuge_a = G.faces(parts, G.plane_at(0, 20.0), part=ia)
    fuge_b = G.faces(parts, G.plane_at(0, 20.0), part=ib)
    check("Stirnflächen bei x = 20 deckungsgleich (gleicher Hash)", fuge_a[0]["hash"] == fuge_b[0]["hash"], fuge_a[0]["hash"])

    def rb(typ, sub, wert, eintr, key, art):
        d = G.bc(typ, sub, wert, eintr, art=art, key=key)
        d["active"] = True
        return d

    fest = "Fest (XYZ gesperrt)"
    kraft = "Kraft Vektor X,Y,Z (N)"
    faelle = {
        "B": [rb("support", fest, "", G.faces(parts, G.plane_at(0, 0.0), part=ia), "lager_a_aussen", Art.FEST),
              rb("support", fest, "", fuge_b, "lager_fuge", Art.FEST),
              rb("force", kraft, [F, 0.0, 0.0], G.faces(parts, G.plane_at(0, 120.0), part=ib), "last", Art.KRAFT_VEKTOR)],
        "A": [rb("support", fest, "", fuge_a, "lager_fuge", Art.FEST),
              rb("support", fest, "", G.faces(parts, G.plane_at(0, 120.0), part=ib), "lager_b_aussen", Art.FEST),
              rb("force", kraft, [-F, 0.0, 0.0], G.faces(parts, G.plane_at(0, 0.0), part=ia), "last", Art.KRAFT_VEKTOR)],
    }
    soll_teil = {"B": ib, "A": ia}
    pfade = {}
    for fall, bcs in faelle.items():
        w.bcs = bcs
        auftrag, _ = w._praezise_auftrag()
        rb_ = next(r for r in auftrag.randbedingungen if r.schluessel == "lager_fuge")
        teile = sorted({auftrag.flaechen[n].bauteil for n in rb_.flaechen})
        check(f"A1 Fall {fall}: Exact-Auftrag – Lager der Fuge auf Bauteil {fall}", teile == [soll_teil[fall]],
              f"Bauteile {teile}")
        daten = w._collect_project_data(os.path.abspath(step))
        pfade[fall] = os.path.join(WORK, f"xe1_fall_{fall}.json")
        with open(pfade[fall], "w", encoding="utf-8") as fh:
            json.dump(daten, fh, ensure_ascii=False, indent=1)
    w.close()

    for fall, pfad in pfade.items():
        p = Projekt(pfad)
        try:
            bc = next(b for b in p._w.bcs if fuge_a[0]["hash"] in (b.get("hashes") or []))
            teile = sorted({fe.get("part_idx") for fe in bc.get("face_entries") or []})
            check(f"A2 Fall {fall}: nach Speichern und Laden Lager der Fuge auf Bauteil {fall}", teile == [soll_teil[fall]],
                  f"Bauteile {teile}")
            t = time.perf_counter()
            pt = [119.0, 5.0, 5.0] if fall == "B" else [1.0, 5.0, 5.0]
            try:
                r = p.loese(aufloesung=60)
                ur = float(np.asarray(r.werte_an([pt], "Verschiebung")).reshape(-1)[0])
            except Exception as ex:                                 # noqa: BLE001 – Fehler ist das Prüfergebnis
                ur = float("nan")
                print("Rapid-Fehler:", str(ex)[:200], flush=True)
            dt_r = time.perf_counter() - t
        finally:
            p.schliessen()
        t = time.perf_counter()
        hinweise, ue = "", float("nan")
        try:
            e = praezise_rechnen(pfad, h_max=3.0)
            from src.praezise.frd_lesen import Tet10Sonde
            so = Tet10Sonde(e.netz.knoten, e.netz.tets)
            pt = [119.0, 5.0, 5.0] if fall == "B" else [1.0, 5.0, 5.0]
            ue = float(so.werte(np.asarray([pt], float), np.asarray(e.lastfall().felder["displacements"])[:, 0])[0])
            hinweise = " ".join(e.lastfall().hinweise)
        except Exception as ex:                                     # noqa: BLE001 – Fehler ist das Prüfergebnis
            hinweise = f"Exact-Fehler: {ex}"[:300]
        dt_e = time.perf_counter() - t
        soll = U_B * 99.0 / 100.0 if fall == "B" else U_A * 19.0 / 20.0     # Messpunkt 1 mm vor dem Ende (x = 119 bzw. 1)
        check(f"A3 Fall {fall}: Exact u_x = {soll:.4e} mm (±5 %)", rel(ue, soll) <= 0.05,
              f"{ue:.4e} mm, {dt_e:.1f} s {hinweise[:160]}")
        check(f"A3 Fall {fall}: Rapid u_x = {soll:.4e} mm (±5 %)", rel(ur, soll) <= 0.05, f"{ur:.4e} mm, {dt_r:.1f} s")
        check(f"A3 Fall {fall}: Rapid ↔ Exact ±5 %", rel(ur, ue) <= 0.05, f"{(ur / ue - 1) * 100 if ue else float('nan'):+.2f} %")

    # A4 Altprojekt: Bauteilangabe je Fläche fehlt (Projekte vor v5.3.57)
    with open(pfade["B"], encoding="utf-8") as fh:
        alt = json.load(fh)
    for b in alt["bcs"]:
        b.pop("face_parts", None)
    pfad_alt = os.path.join(WORK, "xe1_alt.json")
    with open(pfad_alt, "w", encoding="utf-8") as fh:
        json.dump(alt, fh, ensure_ascii=False, indent=1)
    p = Projekt(pfad_alt)
    try:
        bc = next(b for b in p._w.bcs if fuge_a[0]["hash"] in (b.get("hashes") or []))
        teil_rapid = sorted({fe.get("part_idx") for fe in bc.get("face_entries") or []})
    finally:
        p.schliessen()
    from src.praezise.geometrie import auftrag_aus_projektdatei
    auftrag, _ = auftrag_aus_projektdatei(pfad_alt)
    rb_ = next(r for r in auftrag.randbedingungen if r.schluessel == "lager_fuge")
    teil_exact = sorted({auftrag.flaechen[n].bauteil for n in rb_.flaechen})
    check("A4 Altprojekt: Rapid (Laden) und Exact wählen dasselbe Bauteil", teil_rapid == teil_exact,
          f"Rapid {teil_rapid}, Exact {teil_exact}")
    hin = " ".join(auftrag.hinweise)
    check("A4 Altprojekt: Exact-Hinweis „deckungsgleich … neu speichern“", "deckungsgleich" in hin and "speichern" in hin,
          hin[:200])


if __name__ == "__main__":
    teile = sys.argv[sys.argv.index("--teil") + 1].upper() if "--teil" in sys.argv else "A"
    if "A" in teile:
        teil_a()
    n_ok = sum(ERG)
    print(f"\nErgebnis: {n_ok}/{len(ERG)} bestanden, {time.perf_counter() - T0:.0f} s", flush=True)
    print("ERGEBNIS:", "alle bestanden" if all(ERG) else "FEHLER", flush=True)
    sys.stdout.flush()
    sys.exit(0 if all(ERG) else 1)
