# testart: ccx
"""Paket TM2 (Temperaturmodul, Wärmerechnung im Modus Exact): Wärme-.inp (Temperatur, Konvektion, Heizleistung,
Wärmestromdichte), Ergebnis Temperatur/ΔT/Wärmestromdichte/Gefälle, Wärmebilanz, Prüfungen (λ fehlt, Temperatur
unbestimmt), Lastfälle und Lastschritte, Oberfläche wie im GUI (Wärme anlegen, Exact rechnen, Ergebnisliste, Baum,
Speichern/Laden), Wärme + Mechanik, Rechenzeit Wärme gegen Mechanik.
Aufruf: venv/Scripts/python.exe tests/test_tm2.py"""
import itertools
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np

from src.bc_arten import Art
from src.praezise import auftrag as A, ccx_lauf as C, inp_schreiben as I, rechnung as RE, waerme as W
from src.postprocessing import waermebilanz as WB

LUFT_AUS = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen_flaechen": []}   # TW1: Literaturfälle sind wärmedicht (Standard-Luft aus)
work = tempfile.mkdtemp(prefix="fem_tm2_")
ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


# ---------------------------------------------------------------------------------------------- 1) Stab ohne Gmsh
def quader_tet10(L=100.0, b=10.0, h=10.0, n=(10, 1, 1)):
    """Tet10 aus einem Quadergitter (wie test_praezise); Flächen 0: x=0, 1: x=L, 2: y=0, 3: y=b, 4: z=0, 5: z=h."""
    xs, ys, zs = (np.linspace(0, s, k + 1) for s, k in zip((L, b, h), n))
    P = np.array(list(itertools.product(xs, ys, zs)))
    idx = lambda i, j, k: (i * (n[1] + 1) + j) * (n[2] + 1) + k  # noqa: E731
    tets = []
    for i, j, k in itertools.product(range(n[0]), range(n[1]), range(n[2])):
        for perm in itertools.permutations(range(3)):
            c = np.array([i, j, k])
            pf = [c.copy()]
            for ax in perm:
                c = c.copy()
                c[ax] += 1
                pf.append(c)
            t = [idx(*q) for q in pf]
            v = np.dot(np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]), P[t[3]] - P[t[0]])
            tets.append(t if v > 0 else [t[0], t[2], t[1], t[3]])
    tets = np.array(tets)
    kanten, X = {}, list(P)
    mitte = np.zeros((len(tets), 6), dtype=np.int64)
    for e, t in enumerate(tets):
        for m, (u, v) in enumerate(((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))):
            key = tuple(sorted((t[u], t[v])))
            if key not in kanten:
                kanten[key] = len(X)
                X.append(0.5 * (P[t[u]] + P[t[v]]))
            mitte[e, m] = kanten[key]
    X = np.array(X)
    seiten = {}
    for t in tets:
        for s in I.SEITEN_ECKEN:
            key = tuple(sorted(t[s]))
            seiten[key] = seiten.get(key, 0) + 1
    fl = {k: [] for k in range(6)}
    for key, cnt in seiten.items():
        if cnt != 1:
            continue
        q = X[list(key)]
        for nr, (ax, wert) in enumerate(((0, 0), (0, L), (1, 0), (1, b), (2, 0), (2, h))):
            if np.allclose(q[:, ax], wert):
                a_, b2, c_ = key
                fl[nr].append([a_, b2, c_, kanten[tuple(sorted((a_, b2)))], kanten[tuple(sorted((b2, c_)))],
                               kanten[tuple(sorted((c_, a_)))]])
    return I.Netz(knoten=X, tets=np.hstack([tets, mitte]), tet_teil=np.zeros(len(tets), dtype=np.int64),
                  flaechen_tri={k: np.array(v, dtype=np.int64) for k, v in fl.items()})


print("== 1 Stab (Tet10 ohne Gmsh): Handrechnungen Doku 60 V1, V2, V6", flush=True)
netz = quader_tet10()
FL = [A.Flaeche(k, 0, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(6)]
STAHL = A.Werkstoff(name="Stahl", lam=50.0)


def stab(rbs, werkstoff=STAHL, **kw):
    return A.Auftrag(name="tm2", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "Stab", werkstoff)], flaechen=FL, waerme=rbs, **kw)


def rb(art, fl_, v, **opt):
    return A.Randbedingung(art, "thermal", f"{art}_{fl_}", art, [fl_], wert=v, optionen=opt)


exe = C.finde_ccx()
x = netz.knoten[:, 0]


def lauf(a, lf=1, vorher=None):
    with C.Arbeitsordner("tm2_test", basis=os.path.join(work, "laeufe")) as ao:
        return RE._waerme_lauf(ao, lf, a, netz, exe, a.rechnung, None, None, {}, {} if vorher is None else vorher)


def T_bei(f, xx):
    return float(f["nodal_temperature"][np.abs(x - xx) < 1e-9].mean())


t0 = time.perf_counter()
f1, h1 = lauf(stab([rb("temp_flaeche", 0, 100.0), rb("temp_flaeche", 1, 20.0)]))
check("V1 Stab 100/20 °C: Mitte 60 °C, q = 40 kW/m², Gefälle 0,8 K/mm (±0,1 %)",
      rel(T_bei(f1, 50), 60) < 1e-3 and rel(float(np.median(f1["nodal_heat_flux"])), 40000) < 1e-3
      and rel(float(np.median(f1["nodal_temp_gradient"])), 0.8) < 1e-3,
      f"T(50) {T_bei(f1, 50):.4f}, q {np.median(f1['nodal_heat_flux']):.1f} W/m², {time.perf_counter() - t0:.2f} s")
check("V1: Wärmestrom in +x (q_x > 0), q_y = q_z = 0", float(np.median(f1["nodal_heat_flux_x"])) > 39000
      and np.abs(f1["nodal_heat_flux_y"]).max() < 1 and np.abs(f1["nodal_heat_flux_z"]).max() < 1, "")
check("V1: ΔT gegen Bezug 23 °C", np.allclose(f1["nodal_delta_t"], f1["nodal_temperature"] - 23.0), "")
b1 = f1["waermebilanz"]
check("V1 Bilanz: +4 W an 100 °C, −4 W an 20 °C, Abweichung < 0,01 %",
      rel(b1["zeilen"][0]["watt"], 4.0) < 1e-3 and rel(b1["zeilen"][1]["watt"], -4.0) < 1e-3 and b1["abweichung_prozent"] < 0.01,
      [round(z["watt"], 5) for z in b1["zeilen"]])
f2, _ = lauf(stab([rb("temp_flaeche", 0, 100.0), rb("konvektion", 1, 0.05, t_umgebung=20.0)]))
check("V2 Konvektion h 50 W/(m²K): T(L) = 92,73 °C (±0,1 %)", rel(T_bei(f2, 100), 92.727) < 1e-3, f"{T_bei(f2, 100):.4f}")
check("V2 Bilanz < 0,01 %, Konvektion −0,3636 W", f2["waermebilanz"]["abweichung_prozent"] < 0.01
      and rel(f2["waermebilanz"]["zeilen"][1]["watt"], -0.36364) < 1e-3, f2["waermebilanz"]["zeilen"][1]["watt"])
f6, _ = lauf(stab([rb("waermestromdichte", 0, 0.5), rb("konvektion", 1, 0.05, t_umgebung=20.0)]))
check("V6 Wärmestromdichte 500 W/m²: T(0) = 31, T(L) = 30 °C", rel(T_bei(f6, 0), 31) < 1e-3 and rel(T_bei(f6, 100), 30) < 1e-3,
      f"{T_bei(f6, 0):.4f} / {T_bei(f6, 100):.4f}")
f6p, _ = lauf(stab([rb("waermestrom", 0, 50.0), rb("konvektion", 1, 0.05, t_umgebung=20.0)]))
check("V6 als Heizleistung 0,05 W auf 100 mm²: gleiches Feld, Bilanz +0,05 W",
      np.allclose(f6p["nodal_temperature"], f6["nodal_temperature"], atol=1e-4)
      and rel(f6p["waermebilanz"]["zeilen"][0]["watt"], 0.05) < 1e-9, f6p["waermebilanz"]["zeilen"][0]["watt"])
f_mm, _ = lauf(stab([rb("temp_flaeche", 0, 100.0), rb("konvektion", 1, 0.05, t_umgebung=20.0)],
                    werkstoff=A.Werkstoff(name="Alu", lam=200.0)))
check("λ wirkt: Aluminium 200 W/(m·K) → T(L) = 98,04 °C", rel(T_bei(f_mm, 100), 20 + 80 / (1 + 0.05 * 100 / 200) ) < 1e-3,
      f"{T_bei(f_mm, 100):.4f}")

print("== 2 Prüfungen vor der Rechnung", flush=True)
ohne_lam = stab([rb("temp_flaeche", 0, 100.0)], werkstoff=A.Werkstoff(name="ohne λ"))
check("λ fehlt → Befund mit Bauteilname und Abhilfe", any("Stab" in t and "Wärmeleitfähigkeit" in t for t in W.befunde(ohne_lam)),
      W.befunde(ohne_lam)[:1])
nur_fluss = stab([rb("waermestromdichte", 0, 0.5)])
check("nur Wärmestrom, keine Temperatur/Konvektion → Befund „Mindestens eine Fläche …“",
      any(t.startswith("Mindestens eine Fläche braucht eine Temperatur oder Konvektion") for t in W.befunde(nur_fluss)), "")
try:
    RE.vorab_pruefen(nur_fluss)
    check("vorab_pruefen meldet den Fehler vor dem Vernetzen", False)
except A.AuftragFehler as e:
    check("vorab_pruefen meldet den Fehler vor dem Vernetzen (kein ccx-Absturz)", "Mindestens eine Fläche" in str(e), str(e)[:80])
zwei = A.Auftrag(name="z", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "A", STAHL), A.Bauteil(1, "B", STAHL)],
                 flaechen=[A.Flaeche(0, 0, "h0"), A.Flaeche(1, 1, "h1")],
                 waerme=[rb("temp_flaeche", 0, 50.0)])
check("zwei Bauteile ohne Verbund: das ungehaltene Bauteil wird genannt", any("„B“" in t for t in W.befunde(zwei)), W.befunde(zwei))
zwei.kontakte.append(A.Kontaktpaar(0, 1, "bonded"))
check("zwei Bauteile im Verbund: in Ordnung", W.befunde(zwei) == [], W.befunde(zwei))
check("Übersetzungstabelle: vier Wärmearten übersetzt (TM2)", all(A.uebersetzung(a)[0] == A.UEBERSETZT and A.uebersetzung(a)[1] == "TM2"
                                                                  for a in (Art.TEMP_FLAECHE, Art.KONVEKTION, Art.WAERMESTROM,
                                                                            Art.WAERMESTROMDICHTE)), "")
a_rt = stab([rb("konvektion", 1, 0.05, t_umgebung=20.0)], bezugstemperatur=30.0)
b_rt = A.Auftrag.laden(a_rt.speichern(os.path.join(work, "rt.json")))
check("Auftrag mit Wärme und Bezugstemperatur: JSON-Rundweg", b_rt == a_rt and b_rt.waerme[0].optionen["t_umgebung"] == 20.0
      and b_rt.bezugstemperatur == 30.0, "")

print("== 3 Lastfälle und Lastschritte", flush=True)
r_t = rb("temp_flaeche", 0, 100.0)
r_t.lastfaelle = {"1": 100.0, "2": 60.0}
r_k = rb("konvektion", 1, 0.05, t_umgebung=20.0)
a_lf = stab([r_t, r_k])
a_lf.lastfaelle = [A.Lastfall(1), A.Lastfall(2)]
w1 = W.werte_im_lastfall(a_lf, 1)
w2 = W.werte_im_lastfall(a_lf, 2)
check("Lastfalltabelle: Temperatur je Lastfall (100 / 60 °C)", w1[0][2] == 100.0 and w2[0][2] == 60.0, (w1[0][2], w2[0][2]))
r_t.lastfaelle = {"1": 100.0, "2": 0.0}
check("Lastfalltabelle: 0 = aus (Lastfall 2 ohne Temperaturfläche; Konvektion ohne Tabelle wie Lasten nur in Lastfall 1)",
      not any(x[1] == Art.TEMP_FLAECHE for x in W.werte_im_lastfall(a_lf, 2)) and len(W.werte_im_lastfall(a_lf, 1)) == 2,
      [x[1].value for x in W.werte_im_lastfall(a_lf, 2)])
r_t.lastfaelle = None
r_t.schritte = {"1": 0.5, "2": 1.0}
a_lf.lastschritte = [A.Lastschritt(1), A.Lastschritt(2)]
check("Lastschritt-Faktor des letzten Schritts gilt (Faktor 1 → 100 °C)", W.werte_im_lastfall(a_lf, 1)[0][2] == 100.0, "")
r_t.schritte = {"1": 1.0, "2": 0.5}
check("Faktor 0,5 im letzten Schritt skaliert T − T_Bezug: 23 + 0,5·77 = 61,5 °C",
      abs(W.werte_im_lastfall(a_lf, 1)[0][2] - 61.5) < 1e-12, W.werte_im_lastfall(a_lf, 1)[0][2])
vorher = {}
a_gl = stab([rb("temp_flaeche", 0, 100.0), rb("konvektion", 1, 0.05, t_umgebung=20.0)])
a_gl.waerme[0].lastfaelle = {"1": 100.0, "2": 100.0}
a_gl.waerme[1].lastfaelle = {"1": 0.05, "2": 0.05}
lauf(a_gl, 1, vorher)
t0 = time.perf_counter()
fg, _ = lauf(a_gl, 2, vorher)
check("gleiche Wärmeeingabe in Lastfall 2 → Ergebnis übernommen (kein neuer ccx-Lauf)", len(vorher) == 1
      and rel(T_bei(fg, 100), 92.727) < 1e-3, f"{time.perf_counter() - t0:.3f} s")

print("== 4 Oberfläche wie im GUI (Exact, Gmsh + CalculiX)", flush=True)
from PySide6.QtWidgets import QApplication, QMessageBox                                       # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
ausnahmen = []
_alt_hook = sys.excepthook


def _hook(t, v, tb):
    import traceback
    ausnahmen.append("".join(traceback.format_exception(t, v, tb))[-300:])
    _alt_hook(t, v, tb)


sys.excepthook = _hook
import src.main as M                                                                          # noqa: E402
from src.geometry.importer import face_to_polydata                                            # noqa: E402
from build123d import Box, Cylinder, export_step                                              # noqa: E402

step = os.path.join(work, "stab.step")
export_step(Box(100, 10, 10), step)


def pump(n=5):
    for _ in range(n):
        app.processEvents()


def warte(bed, t_max=600):
    t = time.time()
    while not bed() and time.time() - t < t_max:
        app.processEvents()
        time.sleep(0.05)
    return bed()


def ent(f, i=0):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


w = M.MainWindow()


w.luft_setzen(aktiv=False)   # TW1
w.resize(1500, 900)
w.show()
pump()
w.on_import_cad(step)
pump()
fs = w.cad_parts[0]["shape"].faces()
f_x0, f_x1 = min(fs, key=lambda f: f.center().X), max(fs, key=lambda f: f.center().X)
w.set_modus("praezise")
pump()
w.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(f_x0)])
w.waerme_anlegen(Art.KONVEKTION, 50.0, 20.0, faces=[ent(f_x1)])
material_std = dict(w.material)                                   # TW1 (N15): der Standard hat jetzt λ – der alte ohne Wärmewerte meldet es
w.material = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
pp = w._pruefpunkte()
check("Prüfliste Exact, nur Wärme: kein „Keine Lagerung“, aber λ fehlt (Werkstoff ohne λ) mit Handgriff",
      not any("Keine Lagerung" in p.text for p in pp) and any(p.stufe == "fehler" and "Wärmeleitfähigkeit" in p.text
                                                              and p.beheben for p in pp), [p.text[:50] for p in pp])
w.material = material_std
w.part_materials[0] = dict(w._part_material(0), lam=50.0, alpha=1.2e-5)
pp = w._pruefpunkte()
check("Prüfliste nach λ = 50: keine Fehler", not any(p.stufe == "fehler" for p in pp), [p.text[:60] for p in pp])
w.praezise_einst.update(feinheit="Mittel", stufe=3, aus_voxel=False)
t0 = time.perf_counter()
w.on_solve_praezise()
fertig = warte(lambda: not w._praezise_laeuft)
t_waerme_gui = time.perf_counter() - t0
pe = w.praezise_ergebnis
check("Exact, nur Wärme: Rechnung fertig, Ergebnis da", fertig and pe is not None, f"{t_waerme_gui:.1f} s, Meldungen {meldungen[-1:]}")
if pe is not None:
    pf = pe.lastfall().felder
    T = pf["nodal_temperature"]
    xx = pe.netz.knoten[:, 0]
    check("Ergebnis: T(x=+50) = 92,73 °C (V2, ±0,5 %), T(x=−50) = 100 °C",
          rel(float(T[xx > 50 - 1e-6].mean()), 92.727) < 5e-3 and rel(float(T[xx < -50 + 1e-6].mean()), 100.0) < 1e-6,
          f"{T[xx > 50 - 1e-6].mean():.4f} / {T[xx < -50 + 1e-6].mean():.4f}, {len(pe.netz.tets)} Tet10")
    check("Ergebnis: nur Wärme, keine Mechanik (Verschiebung 0, kein Spannungsfeld)", pf.get("nur_waerme")
          and not np.any(pf["displacements"]) and "nodal_stress_vm" not in pf, "")
    items = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    check("Ergebnisliste: Temperatur, ΔT, Wärmestromdichte (Betrag, X/Y/Z), Gefälle; Temperatur gewählt",
          all(n in items for n in W.FELDER.values()) and w.result_combo.currentText() == "Temperatur (°C)",
          w.result_combo.currentText())
    grp = [w.result_group_combo.itemText(i) for i in range(w.result_group_combo.count())]
    check("Ergebnisgruppe „Temperatur“", any(g.startswith("Temperatur") for g in grp), grp)
    sf = w.result_surface
    check("Farbbild: Temperatur auf der Oberfläche 92,7 … 100 °C", sf is not None and "Temperatur (°C)" in sf.point_data
          and abs(float(np.min(sf.point_data["Temperatur (°C)"])) - 92.73) < 0.5
          and abs(float(np.max(sf.point_data["Temperatur (°C)"])) - 100.0) < 1e-3, "")
    baum = []
    for r in range(w.eval_model.rowCount()):
        it = w.eval_model.item(r)
        baum.append(it.text())
        baum += ["  " + it.child(j).text() for j in range(it.rowCount())]
    check("Ergebnisbaum: Wärmebilanz mit Flächen, Summen, Abweichung", any("Wärmebilanz" in t for t in baum)
          and any("Abweichung" in t for t in baum) and any("Summe zugeführt" in t for t in baum), [t for t in baum if "W" in t][:6])
    bil = pf["waermebilanz"]
    check("Bilanz Gmsh-Netz: zugeführt ≈ 0,3636 W, Abweichung < 1 %", rel(bil["zugefuehrt_w"], 0.36364) < 5e-3
          and bil["abweichung_prozent"] < 1.0, f"{bil['zugefuehrt_w']:.5f} W, {bil['abweichung_prozent']:.3g} %")
    # Punkt-Inspektor / Werte an Punkten
    tp = pe.werte_an(np.array([[0.0, 0.0, 0.0]]), "nodal_temperature")
    check("Werte an Punkten (Punkt-Inspektor, Pfade): T(0) = 96,36 °C", rel(float(tp[0]), 96.364) < 5e-3, float(tp[0]))
    # Speichern/Laden des Exact-Ergebnisses
    from src.postprocessing import praezise_auswertung as PA
    ordner = os.path.join(work, "erg")
    PA.speichern(pe, ordner)
    pe2, _ = PA.laden(ordner)
    pf2 = pe2.lastfall().felder
    check("Exact-Ergebnis speichern/laden: Temperatur und Bilanz bleiben", np.allclose(pf2["nodal_temperature"], T, rtol=1e-6)
          and abs(pf2["waermebilanz"]["zugefuehrt_w"] - bil["zugefuehrt_w"]) < 1e-12 and pe2.auftrag.waerme, "")
    w.result_combo.setCurrentText("Wärmestromdichte (W/m²)")
    pump()
    check("Anzeige wechselt auf Wärmestromdichte", w.active_scalar == "Wärmestromdichte (W/m²)", w.active_scalar)
    try:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from foto_hilfe import foto
        os.makedirs(os.path.join(ROOT, "screenshots", "ergebnisse"), exist_ok=True)
        w.result_combo.setCurrentText("Temperatur (°C)")
        pump()
        foto(w, os.path.join(ROOT, "screenshots", "ergebnisse", "TM2_temperatur_stab.png"))
    except Exception as e:                                                                    # noqa: BLE001
        print("Bild nicht möglich:", e)

print("== 5 Wärme + Mechanik, Rechenzeit", flush=True)
w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(f_x0)])
w._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -100.0], "Vektor [0.0, 0.0, -100.0] N",
                         override_faces=[ent(f_x1)])
t0 = time.perf_counter()
w.on_solve_praezise()
fertig = warte(lambda: not w._praezise_laeuft)
pe = w.praezise_ergebnis
if fertig and pe is not None:
    pf = pe.lastfall().felder
    z = pe.zeiten
    t_w = float(z.get("waerme_lf1", 0.0))
    t_m = float(z.get("ccx_lf1", 0.0))
    check("Wärme + Mechanik: Spannung und Temperatur im selben Ergebnis",
          "nodal_stress_vm" in pf and "nodal_temperature" in pf and rel(float(pf["nodal_temperature"].max()), 100.0) < 1e-6, "")
    check("Hinweis: Spannungen enthalten die Wärmedehnung des Felds noch nicht",
          any("Wärmedehnung aus der berechneten Temperatur" in h for h in pe.lastfall().hinweise), "")
    info_ = f"Wärme {t_w:.2f} s, Mechanik ccx {t_m:.2f} s, {len(pe.netz.tets)} Tet10"
    print("INFO kleines Netz (Prozessstart überwiegt): " + info_, flush=True)
else:
    check("Wärme + Mechanik: Rechnung fertig", False, meldungen[-1:])
# Rechenzeit an einem Netz, bei dem gerechnet wird (nicht nur Prozessstart): Kragbalken mit Loch, fein
export_step(Box(200, 40, 20) - Cylinder(8, 20), step2 := os.path.join(work, "balken.step"))
w2 = M.MainWindow()
w2.luft_setzen(aktiv=False)   # TW1
w2.on_import_cad(step2)
pump()
fs2 = w2.cad_parts[0]["shape"].faces()
w2.set_modus("praezise")
w2.part_materials[0] = dict(w2._part_material(0), lam=50.0, alpha=1.2e-5)
g0, g1 = min(fs2, key=lambda f: f.center().X), max(fs2, key=lambda f: f.center().X)
w2.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(g0)])
w2.waerme_anlegen(Art.KONVEKTION, 25.0, 20.0, faces=[ent(f) for f in fs2 if f is not g0])
w2._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[ent(g0)])
w2._apply_bc_to_selection("force", "Kraft Vektor X,Y,Z (N)", [0.0, 0.0, -1000.0], "Vektor [0.0, 0.0, -1000.0] N",
                          override_faces=[ent(g1)])
w2.praezise_einst.update(feinheit="Fein", stufe=5, aus_voxel=False, fhg_max=2_000_000)
w2.on_solve_praezise()
fertig = warte(lambda: not w2._praezise_laeuft, 1200)
pe = w2.praezise_ergebnis
if fertig and pe is not None:
    z = pe.zeiten
    t_w = float(z.get("waerme_lf1", 0.0))
    t_m = sum(float(z.get(k, 0.0)) for k in ("inp_lf1", "ccx_lf1", "lesen_lf1"))
    bil = pe.lastfall().felder["waermebilanz"]
    print("INFO Zeiten: " + ", ".join(f"{k} {v:.2f}" for k, v in z.items() if isinstance(v, (int, float))
                                     and ("lf1" in k or k == "vernetzen")), flush=True)
    # TR3 (Entscheid): kein Zeitziel für die Wärmerechnung – „die Rechnung braucht so lange wie sie braucht“.
    # Die Prüfung „Wärme < 20 % der Mechanik“ (39 % gemessen) entfällt; die Zeiten bleiben als Information stehen.
    print(f"INFO Rechenzeit Wärme {t_w:.2f} s, Mechanik {t_m:.2f} s ({100 * t_w / max(t_m, 1e-9):.0f} %), {len(pe.netz.tets)} Tet10, "
          f"{pe.netz.n_fhg:,} FHG Mechanik".replace(",", " "), flush=True)
    check("Balken mit Konvektion: Bilanz < 1 %", bil["abweichung_prozent"] < 1.0,
          f"zu {bil['zugefuehrt_w']:.4f} W, ab {bil['abgefuehrt_w']:.4f} W, {bil['abweichung_prozent']:.3g} %")
else:
    check("Balken: Rechnung fertig", False, meldungen[-1:])
check("keine Ausnahme in der Oberfläche (Qt-Slots)", not ausnahmen, ausnahmen[:2])

print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
print("ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
