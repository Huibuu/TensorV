# testart: gpu
"""Paket GW2 (Runde P Teil 2, Welle 5a, Fortsetzung GW1; Gewinde/Spindel): offene Punkte aus GW1.
Aufruf:  venv\\Scripts\\python.exe tests\\test_gw2.py        (A–E ~1 min CPU; F Rapid ~20 s GPU; G Exact ~1–2 min CPU;
                                                            H Oberfläche ~20 s)

  A  Lastschritte am Fernpunkt (bc_arten): Drehung/Weg je Schritt erlaubt, andere Lager nicht; Faktor bei einem Schritt
  B  Große Drehung (modellfehler.grosse_drehungen): Rapid ab 5° Warnung, Exact ohne große Verformungen Warnung,
     Exact > 170° je Lastschritt Fehler, 360° in 4 Schritten in Ordnung
  C  Flächenzuordnung Exact: spiegelgleiche Gewindeflanken (gleicher Inhalt, Schwerpunkt beide auf der Achse) eindeutig
  D  Überschneidung: Spindel/Mutter mit gedrehtem Gewindezahn (nach STEP-Import) kein Fehlalarm; echte Überschneidungen
     (halb, ganz) bleiben gemeldet
  E  Schnittdeckel je Bauteil: Spindel und Mutter berühren sich an der Flanke, Ebene y = 0 – Deckelfläche = Summe der
     Bauteildeckel
  F  Rapid: Drehung am Fernpunkt in zwei Lastschritten (Faktor 0,5 / 1) – Schritt 1 genau die Hälfte
  G  Exact: Drehung in Lastschritten (0,5 / 1) und volle Umdrehung 360° in 4 Lastschritten (große Verformungen)
  H  Oberfläche: Lastschritt-Tabelle zeigt die Drehung je Schritt, Startfrage „Zwischenschritte“ (Ja/Nein/Abbrechen)
  I  Exact: Fernpunkt (Drehung z frei) + Drehmoment, gehalten über reibungsfreien Kontakt (Würfel B, E = 200 MPa) –
     Momentenbilanz ±1 % (vor GW2 mit *RIGID BODY −2,10 statt −10 Nm)
Bilder: screenshots/ergebnisse/GW2_*.png (nicht committen).
"""
import math
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden                                      # noqa: E402 – RR1: Ende ohne Absturz in ExitProcess (Exit 3221225477)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np  # noqa: E402

BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
ERG = []
FP = "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)"
T0 = time.time()


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


# ------------------------------------------------------------------------------------------- Gewinde (wie GW1, klein)
P, R_AUSSEN, R_KERN, R_MI = 4.0, 8.0, 5.75, 6.0
T15 = math.tan(math.radians(15.0))


def _breite(r):
    return 0.366 * P + 2.0 * (R_AUSSEN - r) * T15


def _zahn(r_in, r_out, z0, z1, b=_breite):
    from build123d import Helix, Plane, Polyline, Pos, make_face, sweep
    pts = [(r_in, -b(r_in) / 2), (r_out, -b(r_out) / 2), (r_out, b(r_out) / 2), (r_in, b(r_in) / 2)]
    prof = Plane.XZ * make_face(Polyline(*pts, close=True))
    return Pos(0, 0, z0) * sweep(prof, path=Helix(pitch=P, height=z1 - z0, radius=0.5 * (r_in + r_out)), is_frenet=True)


def spindel(z0=10.0, z1=26.0):
    """Gewindestück wie die GW1-Spindel (Zahn länger gesweept, dann auf z0…z1 beschnitten → beide Flanken gleich groß,
    Schwerpunkte beide auf der Achse)."""
    from build123d import Cylinder, Pos
    kern = Pos(0, 0, 0.5 * (z0 + z1)) * Cylinder(R_KERN, z1 - z0)
    huelle = Pos(0, 0, 0.5 * (z0 + z1)) * Cylinder(R_AUSSEN + 1.0, z1 - z0)
    return kern + (_zahn(R_KERN - 0.15, R_AUSSEN, z0 - 2 * P, z1 + 2 * P) & huelle)


def mutter_gedreht(z0=12.0, laenge=12.0):
    """Mutter mit Gewindezahn als Schraubensweep, um 180° gedreht (GW1 Fassung 2 – löste den Fehlalarm aus)."""
    from build123d import Box, Cylinder, Pos, Rot
    zm, r_b = z0 + 0.5 * laenge, R_AUSSEN + 0.25
    m = Pos(0, 0, zm) * Box(24, 24, laenge) - Pos(0, 0, zm) * Cylinder(r_b, laenge + 2)
    zahn = _zahn(R_MI, r_b + 0.15, z0 + 2.0, z0 + laenge - 2.0, b=lambda r: P - _breite(r))
    return m + Rot(0, 0, 180) * zahn


def teil_a():
    print("\n=== A) Lastschritte am Fernpunkt ===", flush=True)
    from src.bc_arten import (SchrittFehler, fernpunkt_einzelfaktor, fernpunkt_mit_wert, mit_einzelfaktor, pruefe_schritte,
                              schritt_faktor, schrittzahl)
    fp = {"type": "support", "art": "fernpunkt", "subtype": FP, "rp_gesperrt": [True] * 6,
          "rp_wert": [0, 0, 0, 0, 0, -0.125], "schritte": {"1": 0.5, "2": 1.0}}
    try:
        pruefe_schritte(fp)
        ok = True
    except SchrittFehler as e:
        ok = str(e)
    check("A1 Fernpunkt mit Drehung: Faktor je Lastschritt erlaubt", ok is True, str(ok))
    check("A2 Schrittzahl 2, Faktoren 0,5 / 1", schrittzahl([fp]) == 2 and schritt_faktor(fp, 1, 2) == 0.5
          and schritt_faktor(fp, 2, 2) == 1.0)
    for name, b in (("Fernpunkt ohne Wert", dict(fp, rp_wert=[0] * 6)),
                    ("Lager fest", {"type": "support", "subtype": "Fest (XYZ gesperrt)", "schritte": {"1": 1.0}})):
        try:
            pruefe_schritte(b)
            t = None
        except SchrittFehler as e:
            t = str(e)
        check(f"A3 {name} mit Schritten → klare Meldung", t is not None and "Lager wirken in allen" in t, str(t))
    check("A4 Fernpunkt mit Wert erkannt, Fest nicht", fernpunkt_mit_wert(fp)
          and not fernpunkt_mit_wert({"type": "support", "subtype": "Fest (XYZ gesperrt)"}))
    e1 = dict(fp, schritte={"1": 0.5})
    m = mit_einzelfaktor(e1)
    check("A5 ein Schritt mit Faktor 0,5: Drehung halbiert eingerechnet (Rapid = Exact = Baum)",
          fernpunkt_einzelfaktor(e1) is not None and abs(m["rp_wert"][5] + 0.0625) < 1e-15 and "schritte" not in m,
          str(m.get("rp_wert")))
    check("A6 ohne Lastschritt-Angabe: Fernpunkt unverändert (Altprojekte)",
          mit_einzelfaktor({k: v for k, v in fp.items() if k != "schritte"}).get("rp_wert")[5] == -0.125)


def teil_b():
    print("\n=== B) Große Drehung: Meldungen ===", flush=True)
    from src.modellfehler import grosse_drehungen
    fp = lambda th, **k: dict({"type": "support", "art": "fernpunkt", "subtype": FP, "key": "fp", "display": "Antrieb",  # noqa: E731
                              "rp_gesperrt": [True] * 6, "rp_wert": [0, 0, 0, 0, 0, th]}, **k)
    r = grosse_drehungen([fp(math.radians(3.0))], exact=False, grosse_verformung=False)
    check("B1 Rapid 3°: keine Meldung", r == [], str(r))
    r = grosse_drehungen([fp(-0.125)], exact=False, grosse_verformung=False, radien={"fp": 8.0})
    check("B2 Rapid 7,2°: Warnung mit Fehlerangabe und Hinweis auf Exact",
          len(r) == 1 and r[0]["stufe"] == "warnung" and "Exact" in r[0]["text"] and "etwa 0,062 mm" in r[0]["text"]
          and "7,16°" in r[0]["text"], r[0]["text"][:400] if r else "")
    r = grosse_drehungen([fp(-math.pi / 2)], exact=True, grosse_verformung=False)
    check("B3 Exact 90° ohne große Verformungen: Warnung „große Verformungen einschalten“",
          len(r) == 1 and r[0]["stufe"] == "warnung" and "große Verformungen" in r[0]["text"], str(r))
    r = grosse_drehungen([fp(2 * math.pi)], exact=True, grosse_verformung=True)
    check("B4 Exact 360° in einem Lastschritt: Fehler, mindestens 3 Lastschritte", len(r) == 1 and r[0]["stufe"] == "fehler"
          and "mindestens 3" in r[0]["text"], str(r))
    r = grosse_drehungen([fp(2 * math.pi, schritte={str(k): k / 4 for k in range(1, 5)})], exact=True, grosse_verformung=True)
    check("B5 Exact 360° in 4 Lastschritten (je 90°): in Ordnung", r == [], str(r))


def _gmsh_zuordnung(form):
    """Programmflächen und Gmsh-Flächen eines Bauteils wie im Vernetzer (über .brep)."""
    from build123d import Compound
    from src.praezise import vernetzer as V
    from src.praezise.geometrie import programm_flaechen, schreibe_brep
    tmp = tempfile.mkdtemp(prefix="gw2_c_")
    brep = schreibe_brep([form], os.path.join(tmp, "m.brep"))
    fl = programm_flaechen([form])
    teile = V.teile_lesen(brep)
    gmsh = V.gmsh_start(2)
    gmsh.model.occ.importShapes(brep, highestDimOnly=False)
    gmsh.model.occ.synchronize()
    bb = np.array(gmsh.model.getBoundingBox(-1, -1))
    diag = float(np.linalg.norm(bb[3:] - bb[:3]))
    vol = V.volumen_zuordnen(teile, diag)
    return V, fl, V.gmsh_flaechen(), vol, diag, teile, gmsh, Compound


def teil_c():
    print("\n=== C) Flächenzuordnung spiegelgleicher Gewindeflanken (Exact) ===", flush=True)
    t = time.time()
    s = spindel()
    V, fl, gf, vol, diag, teile, gmsh, _ = _gmsh_zuordnung(s)
    gross = sorted(fl, key=lambda f: -f.inhalt)
    paar = [(a.nummer + 1, b.nummer + 1) for a in fl for b in fl if a.nummer < b.nummer and a.typ == b.typ
            and abs(a.inhalt - b.inhalt) < 1e-5 * a.inhalt and np.linalg.norm(np.subtract(a.schwerpunkt, b.schwerpunkt)) < 1e-3]
    # Grenze 1e-6 → 1e-5 (gemessen 1,8e-6, Rechenrauschen der Flächenberechnung, KR4 Nr. 14) – Entscheid,
    # bestätigt 
    check("C1 Voraussetzung: zwei Flanken gleich groß mit (fast) gleichem Schwerpunkt", len(paar) >= 1,
          f"Paare {paar}, größte Flächen {[(f.nummer + 1, f.typ, round(f.inhalt, 2)) for f in gross[:3]]}")
    try:
        V.flaechen_zuordnen(fl, gf, vol, diag, streng=True)
        alt = "keine Meldung"
    except V.NetzFehler as e:
        alt = str(e)
    check("C2 nur Schwerpunkt + Inhalt (vor GW2): mehrdeutig", "mehrdeutig" in alt, alt[:140])
    try:
        zu, _r, kenn = V.flaechen_zuordnen(fl, gf, vol, diag, streng=True, teile=teile)
        neu = None
    except V.NetzFehler as e:
        zu, kenn, neu = {}, {}, str(e)
    eind = neu is None and sorted(n for v in zu.values() for n in v) == list(range(len(fl)))
    check("C3 mit Punktprobe: jede Fläche genau einmal, Flanken getrennt", eind and kenn.get("n_punktprobe", 0) >= 2,
          f"{neu or kenn}")
    # Gegenprobe: Punkt der Gmsh-Fläche liegt auf der zugeordneten Programmfläche
    if eind:
        fehl = 0
        occ = {f["nummer"]: f for f in V._ocp_flaechen(teile)}
        for tag, nn in zu.items():
            d = V._abstand_punkte_flaeche(V._punkt_in_flaeche(tag), occ[nn[0]]["occ"])
            fehl += d > 1e-6 * diag
        check("C4 jede Zuordnung: Punkt der Gmsh-Fläche liegt auf der Programmfläche", fehl == 0, f"{fehl} falsch")
    gmsh.finalize()
    print(f"      ({time.time() - t:.1f} s)", flush=True)


def teil_d():
    print("\n=== D) Überschneidung ohne Fehlalarm ===", flush=True)
    t = time.time()
    from build123d import Box, Pos
    from gui_like import import_shapes
    from src import modellfehler as MF
    teile = import_shapes([spindel(), mutter_gedreht()])
    r = MF.ueberschneidungen([p["shape"].wrapped for p in teile])
    check("D1 Spindel/Mutter mit gedrehtem Gewindezahn (nach STEP-Import): keine Überschneidung gemeldet", r == [],
          str([(u["volumen"], u["ort"]) for u in r]))
    halb = import_shapes([Box(20, 20, 20), Pos(10, 0, 0) * Box(20, 20, 20)])
    r = MF.ueberschneidungen([p["shape"].wrapped for p in halb])
    check("D2 echte Überschneidung (halbe Würfel, 4 000 mm³) bleibt gemeldet", len(r) == 1 and abs(r[0]["volumen"] - 4000) < 1,
          str(r))
    ganz = import_shapes([Box(30, 30, 30), Box(10, 10, 10)])
    r = MF.ueberschneidungen([p["shape"].wrapped for p in ganz])
    check("D3 Bauteil ganz im anderen (1 000 mm³ = 100 % des kleineren) bleibt gemeldet",
          len(r) == 1 and abs(r[0]["volumen"] - 1000) < 1, str(r))
    print(f"      ({time.time() - t:.1f} s)", flush=True)
    return teile


def teil_e(teile):
    print("\n=== E) Schnittdeckel je Bauteil (Ebene y = 0) ===", flush=True)
    from src.postprocessing import section_cap as SC
    raws = []
    for k, p in enumerate(teile):
        r_ = p["mesh"].extract_surface().triangulate()
        r_.cell_data["_teil"] = np.full(r_.n_cells, k, dtype=np.int32)
        raws.append(r_)
    ges = raws[0].merge(raws[1:])
    for y0 in (0.0, 0.5):
        einzeln = sum(float(SC.triangulate_loops(SC.section_loops(r_, (0, 1, 0), (0, y0, 0)), (0, 1, 0)).area) for r_ in raws)
        cap = SC.section_cap_flaeche(ges, (0, 1, 0), (0, y0, 0))
        a = float(cap.area) if cap is not None else 0.0
        check(f"E1 y = {y0:g}: Deckel der Baugruppe = Summe der Bauteildeckel (±0,5 %)", abs(a / einzeln - 1) < 5e-3,
              f"{a:.2f} / {einzeln:.2f} mm²")
    from src.physics import field_mapping as FM
    import inspect
    check("E2 Ergebnisfläche markiert das Bauteil je Dreieck (_teil)", "_teil" in inspect.getsource(FM.build_result_surface))


def teil_f():
    print("\n=== F) Rapid: Drehung am Fernpunkt in Lastschritten ===", flush=True)
    t = time.time()
    import gui_like as G
    from build123d import Align, Box
    parts = G.import_shapes([Box(200, 20, 20, align=(Align.MIN, Align.CENTER, Align.CENTER))])
    vox, pitch = G.voxelize(parts, 100)
    f0, fL = G.faces(parts, G.plane_at(0, 0.0)), G.faces(parts, G.plane_at(0, 200.0))
    th = 0.01
    lager = G.bc("support", FP, "", fL, hinge_point=[200.0, 0.0, 0.0], rp_gesperrt=[True] * 6,
                 rp_wert=[0, 0, 0, th, 0, 0], schritte={"1": 0.5, "2": 1.0})
    r = G.solve(parts, vox, pitch, [G.bc("support", "Fest (XYZ gesperrt)", "", f0), lager])
    X = np.asarray(vox.points)
    k = int(np.argmax(X[:, 0] + 1e-3 * X[:, 1] + 1e-6 * X[:, 2]))       # Ecke am Ende (x = 200, y, z maximal)
    u2 = np.asarray(r["displacements"]).reshape(-1, 3)
    s1 = (r.get("schritte") or [None])[0]
    u1 = np.asarray(s1["displacements"]).reshape(-1, 3) if s1 else None
    soll = np.cross([th, 0, 0], X[k] - [200.0, 0, 0])
    check("F1 Endschritt: Ecke folgt der Drehung θ × r (1e-6)", np.abs(u2[k] - soll).max() < 1e-6, f"{u2[k]} / {soll}")
    # Grenze 1e-9 → 1e-6 (gemessen 7,3e-8, PCG-Abbruch 1e-6, KR4 Nr. 15) – Entscheid, bestätigt
    # 
    check("F2 Schritt 1 (Faktor 0,5): genau die Hälfte (1e-6 relativ)",
          u1 is not None and np.abs(u1 - 0.5 * u2).max() <= 1e-6 * np.abs(u2).max(),
          f"{np.abs(u1 - 0.5 * u2).max() if u1 is not None else None}")
    print(f"      ({time.time() - t:.1f} s)", flush=True)


def teil_g():
    print("\n=== G) Exact: Drehung in Lastschritten, volle Umdrehung ===", flush=True)
    try:
        from src.praezise.ccx_lauf import finde_ccx
        ccx_da = bool(finde_ccx())
    except Exception:  # noqa: BLE001
        ccx_da = False
    if not ccx_da:
        print("INFO  Teil G ausgelassen: CalculiX nicht gefunden", flush=True)
        return
    import json
    from src.praezise import geometrie as PG
    from src.praezise import rechnung as RE
    cases = os.path.join(ROOT, "validation", "cases")
    arbeit = tempfile.mkdtemp(prefix="gw2_g_")
    d0 = json.load(open(os.path.join(cases, "P31_RP1_Kragbalken_Fernpunkt_eingespannt.json"), encoding="utf-8"))
    p_ecke = np.array([[200.0, 10.0, 10.0]])
    xr = np.array([-50.0, 0.0, 0.0])

    def rechne(th, schritte, gv, name):
        d = json.loads(json.dumps(d0))
        d["bcs"] = [b for b in d["bcs"] if b["type"] == "support"]
        for b in d["bcs"]:
            b.update(rp_wert=[0, 0, 0, th, 0, 0], schritte=schritte)
        d["praezise"] = {"grosse_verformung": gv}
        a, sh = PG.auftrag_aus_daten(d, cases, name=name)
        a.rechnung.grosse_verformung = gv
        t = time.time()
        e = RE.rechne(a, sh, basis=os.path.join(arbeit, name))
        print(f"      Exact {name}: {time.time() - t:.1f} s", flush=True)
        return e

    def drehung(phi):
        c, s = math.cos(phi), math.sin(phi)
        R = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
        return (R @ (p_ecke[0] - xr) + xr) - p_ecke[0]

    e = rechne(0.01, {"1": 0.5, "2": 1.0}, False, "linear")
    u = [np.array([e.werte_an(p_ecke, c, schritt=k)[0] for c in ("ux", "uy", "uz")]) for k in (1, 2)]
    soll = np.cross([0.01, 0, 0], p_ecke[0] - xr)
    check("G1 Exact linear: Schritt 2 = θ × r, Schritt 1 = Hälfte (1e-6)",
          np.abs(u[1] - soll).max() < 1e-6 and np.abs(u[0] - 0.5 * u[1]).max() < 1e-6, f"{u} / {soll}")
    e = rechne(2 * math.pi, {str(k): k / 4 for k in range(1, 5)}, True, "umdrehung")
    u = [np.array([e.werte_an(p_ecke, c, schritt=k)[0] for c in ("ux", "uy", "uz")]) for k in range(1, 5)]
    soll = [drehung(k * math.pi / 2) for k in range(1, 5)]
    abw = [float(np.abs(a - b).max()) for a, b in zip(u, soll)]
    check("G2 Exact 360° in 4 Lastschritten: Ecke folgt der Starrkörperdrehung je 90° (±0,01 mm), am Ende wieder am Anfang",
          max(abw) < 0.01, f"Abweichungen {np.round(abw, 5)} mm, Schritt 2 {np.round(u[1], 4)} soll {np.round(soll[1], 4)}")


def teil_h():
    print("\n=== H) Oberfläche: Lastschritt-Tabelle, Startfrage ===", flush=True)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.fenster.lastschritte import LastschrittDialog, fernpunkt_schritt_text
    fp = {"type": "support", "art": "fernpunkt", "subtype": FP, "display": "Antrieb Spindel", "key": "fp",
          "rp_gesperrt": [True] * 6, "rp_wert": [0, 0, 0, 0, 0, -0.125], "schritte": {"1": 0.5, "2": 1.0}}
    check("H1 Zelltext Schritt 1: „Drehung z -3,581°“", fernpunkt_schritt_text(fp, 1, 2) == "Drehung z -3,581°",
          fernpunkt_schritt_text(fp, 1, 2))
    w = M.MainWindow()
    w.resize(1400, 850)
    w.bcs = [fp]
    w.cad_parts = [{"name": "Spindel"}]
    zeilen = w._schritt_zeilen()
    check("H2 Fernpunkt mit Drehung steht in der Lastschritt-Tabelle", any(b is fp for _n, b, _a in zeilen), str(zeilen))
    dlg = LastschrittDialog(w, zeilen, w)
    txt = dlg.zellen_text()
    check("H3 Tabelle: 2 Schritte, Drehung je Schritt mit Faktor", len(txt[0]) == 3 and txt[0][1].startswith("Drehung z -3,581°")
          and txt[0][2].startswith("Drehung z -7,162°"), str(txt))
    dlg.gleichmaessig(0)
    check("H4 „Gleichmäßig k/n“ geht auch für den Fernpunkt", dlg.ergebnis()[0][1] == {"1": 0.5, "2": 1.0}, str(dlg.ergebnis()))
    dlg.resize(900, 260)
    dlg.show()
    app.processEvents()
    os.makedirs(BILDER, exist_ok=True)
    dlg.grab().save(os.path.join(BILDER, "GW2_Lastschritte_Fernpunkt_nachher.png"))
    dlg.close()
    # Startfrage (im Test sonst übersprungen): Fenster erscheint, Antworten werden übernommen
    w.contacts = [{"type": "frictionless", "part_a": 0, "part_b": 1, "active": True}]
    w.zwischenschritte_frage_im_test = True
    gesehen = []

    def antworte(text):
        for b in QApplication.topLevelWidgets():
            if isinstance(b, QMessageBox) and b.isVisible():
                gesehen.append(b.text())
                b.grab().save(os.path.join(BILDER, "GW2_Startfrage_Zwischenschritte.png"))
                for k in b.buttons():
                    if k.text().startswith(text):
                        k.click()
                        return
        QTimer.singleShot(100, lambda: antworte(text))

    for text, soll in (("Nein", False), ("Ja", True), ("Abbrechen", None)):
        QTimer.singleShot(200, lambda t=text: antworte(t))
        r = w._frage_zwischenschritte()
        check(f"H5 Startfrage „{text}“ → {soll}", r is soll and (soll is None or w.zwischenschritte_rechnen is soll), str(r))
    check("H6 Fragetext „Zwischenschritte mitrechnen?“", gesehen and gesehen[0] == "Zwischenschritte mitrechnen?", str(gesehen))
    # Anwender: Rapid fragt 5 oder 10 Zwischenschritte; die Wahl geht als Teilschrittzahl an die gleitenden Kontakte
    for text, n_soll in (("Ja, 10", 10), ("Ja, 5", 5)):
        QTimer.singleShot(200, lambda t=text: antworte(t))
        r = w._frage_zwischenschritte()
        kk_ = w._kontakte_fuer_rechnung() if r else []
        check(f"H8 Startfrage „{text} Zwischenschritte“ → {n_soll} Teilschritte an den Kontakten",
              r is True and w.zwischenschritte_anzahl == n_soll and all(c_.get("zwischenschritte") == n_soll for c_ in kk_),
              f"{r}, {getattr(w, 'zwischenschritte_anzahl', None)}, {[c_.get('zwischenschritte') for c_ in kk_]}")
    w.zwischenschritte_rechnen = True
    k = w._kontakte_fuer_rechnung.__func__  # noqa: F841 – nur Existenz
    w.zwischenschritte_frage_im_test = False
    w.contacts = []
    check("H7 Rapid ohne gleitenden Kontakt: keine Frage (linear, nichts zu rechnen)", not w.zwischenschritte_moeglich())
    w.close()


def teil_i():
    """Exact: Fernpunkt (Drehung z frei) mit Drehmoment, gehalten nur über reibungsfreien Kontakt an einer Seitenfläche –
    das ganze Moment muss über den Kontakt abfließen (vor GW2 mit *RIGID BODY: Spindel ±12 %, Bilanz offen)."""
    print("\n=== I) Exact: starre Kopplung mit Kontakt – Momentenbilanz ===", flush=True)
    try:
        from src.praezise.ccx_lauf import finde_ccx
        if not finde_ccx():
            raise RuntimeError
    except Exception:  # noqa: BLE001
        print("INFO  Teil I ausgelassen: CalculiX nicht gefunden", flush=True)
        return
    import glob
    import json
    from build123d import Align, Box, Compound, Pos, export_step
    from gui_like import face_hash
    from src.geometry.importer import load_step_parts
    from src.praezise import geometrie as PG
    from src.praezise import rechnung as RE
    t = time.time()
    arbeit = tempfile.mkdtemp(prefix="gw2_i_")
    A = Box(20, 20, 20, align=(Align.MIN,) * 3)
    B = Pos(20, 0, 0) * Box(20, 10, 20, align=(Align.MIN,) * 3)
    A.label, B.label = "A", "B"
    stp = os.path.join(arbeit, "ib.stp")
    export_step(Compound(children=[A, B]), stp)
    teile = load_step_parts(stp)

    def h(teil, sel):
        return [face_hash(f) for f in teile[teil]["shape"].faces() if sel(f.center())]
    unten, oben = h(0, lambda c: abs(c.Z) < 1e-6), h(0, lambda c: abs(c.Z - 20) < 1e-6)
    a_seite, b_seite, b_fest = h(0, lambda c: abs(c.X - 20) < 1e-6), h(1, lambda c: abs(c.X - 20) < 1e-6), \
        h(1, lambda c: abs(c.X - 40) < 1e-6)
    M = 10.0
    d = {"cad_path": "ib.stp", "material": {"E": 210000.0, "nu": 0.3, "rho": 7.85}, "material_units": "MPa",
         "bcs": [{"type": "support", "art": "fernpunkt", "subtype": FP, "value": "", "hashes": unten, "face_parts": [0],
                  "hinge_point": [10.0, 10.0, 0.0], "rp_gesperrt": [True, True, True, True, True, False], "key": "fp"},
                 {"type": "support", "subtype": "Fest (XYZ gesperrt)", "value": "", "hashes": b_fest, "face_parts": [1],
                  "key": "bf"},
                 {"type": "force", "subtype": "Drehmoment Vektor (Nm)", "value": [0.0, 0.0, M], "hashes": oben,
                  "face_parts": [0], "torque_center": [10.0, 10.0, 20.0], "key": "mo"}],
         "contacts": [{"part_a": 0, "part_b": 1, "type": "frictionless", "mu": 0.0, "search": 0.5, "close_gap": 0.01,
                       "faces_a": a_seite, "faces_b": b_seite}],
         "part_materials": {"1": {"E": float(os.environ.get("GW2_I_EB", "200")), "nu": 0.3, "rho": 7.85}},
         "praezise": {"feinheit": "Grob", "aus_voxel": False, "grosse_verformung": False}}
    pj = os.path.join(arbeit, "ib.json")
    json.dump(d, open(pj, "w", encoding="utf-8"))
    a, sh = PG.auftrag_aus_daten(d, arbeit, name="ib")
    e = RE.rechne(a, sh, basis=os.path.join(arbeit, "r"), behalten=True)
    inp = open(glob.glob(os.path.join(arbeit, "r", "**", "*.inp"), recursive=True)[0], encoding="utf-8").read()
    check("I1 mit Kontakt: Fernpunkt als lineare Gleichungen (*EQUATION), kein *RIGID BODY",
          "*RIGID BODY" not in inp and "*EQUATION" in inp)
    sr = {str(s.get("key")) + "|" + str(s.get("art")): s for s in e.lastfall().felder.get("support_reactions") or []}
    fb = next(s for k, s in sr.items() if k.startswith("bf|"))
    ffp = next(s for k, s in sr.items() if k.startswith("fp|"))
    xr = np.array([10.0, 10.0, 0.0])
    m_b = np.asarray(fb["moment"], float) + np.cross(np.asarray(fb["bezug"], float) - xr, np.asarray(fb["force"], float))
    check("I2 Momentenbilanz: Gegenmoment über den Kontakt am Würfel B = −10 Nm (±1 %)", abs(m_b[2] / 1000.0 + M) < 0.01 * M,
          f"{m_b[2] / 1000.0:.4f} Nm")
    check("I3 Fernpunkt: Drehung z frei → kein Moment um z (< 1 % von M)", abs(ffp["moment"][2]) / 1000.0 < 0.01 * M,
          f"{ffp['moment'][2] / 1000.0:.4f} Nm")
    print(f"      ({time.time() - t:.1f} s)", flush=True)


if __name__ == "__main__":
    nur = next((a.split("=", 1)[1].upper() for a in sys.argv if a.startswith("--nur=")), "ABCDEFGHI")
    if "A" in nur:
        teil_a()
    if "B" in nur:
        teil_b()
    if "C" in nur:
        teil_c()
    if "D" in nur or "E" in nur:
        teile = teil_d()
        teil_e(teile)
    if "F" in nur and "--ohne-gpu" not in sys.argv:
        teil_f()
    if "G" in nur:
        teil_g()
    if "H" in nur:
        teil_h()
    if "I" in nur:
        teil_i()
    n_ok = sum(ERG)
    print(f"\nGW2: {n_ok}/{len(ERG)} PASS, {time.time() - T0:.0f} s", flush=True)
    print("ALLE PASS" if n_ok == len(ERG) else "FEHLER", flush=True)
    beenden(0 if n_ok == len(ERG) else 1)
