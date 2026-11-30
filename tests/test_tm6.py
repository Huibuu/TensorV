# testart: gpu
"""Paket TM6 (Temperaturmodul, Ergänzungen in beiden Modi): Strahlung an die Umgebung (ε, T∞; Exact *RADIATE, Rapid
Wiederholung mit linearisiertem Leitwert), Wärmequelle im Bauteil (W → W/m³; Exact *DFLUX BF, Rapid f += q·∫N dV), Richtwerte
(ε, h_c), Werkstoffgrenze T_max je Werkstoff (Bibliothek mit Quelle) mit Hinweis und Ort; Handrechnungen Doku 60 V9 (TH10) und
V11 (TH11), Oberfläche wie im GUI (Dialog, Eigenschaftsfeld, Prüfliste, Speichern/Laden), Rapid <-> Exact.
Aufruf: venv/Scripts/python.exe tests/test_tm6.py"""
import itertools
import json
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
work = tempfile.mkdtemp(prefix="fem_tm6_")
ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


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




# ---------------------------------------------------------------------------------------------- 1) Daten, Einheiten, Bibliothek
print("== 1 Kennungen, Einheiten, Bibliothek (T_max), Auftrag", flush=True)
from src import materials as MAT, units as UN                                                  # noqa: E402
from src.bc_arten import WAERMEARTEN, art_aus_text, typ_von_art, TEXTE                          # noqa: E402
from src.fenster.hilfen import (KONTAKT_HC_RICHTWERTE, STRAHLUNG_RICHTWERTE, WAERME_TYPES, waerme_display)  # noqa: E402

check("Strahlung ist Wärmeart (Typ thermal), Text -> Art", Art.STRAHLUNG in WAERMEARTEN and typ_von_art(Art.STRAHLUNG) == "thermal"
      and art_aus_text("thermal", TEXTE[Art.STRAHLUNG]) is Art.STRAHLUNG and len(WAERME_TYPES) == 5, "")
check("Einheit Emissionsgrad: dimensionslos, Faktor 1", UN.einheit("Eps") == "–" and UN.faktor("Eps") == 1.0
      and UN.intern(0.8, "Eps") == 0.8, UN.einheit("Eps"))
check("Beschriftung: ε und T∞", waerme_display(Art.STRAHLUNG, 0.8, 20.0) == "ε = 0.8, T∞ = 20 °C", waerme_display(Art.STRAHLUNG, 0.8, 20.0))
check("Richtwerte: ε (4 Stufen, alle 0 < ε ≤ 1) und h_c (3 Stufen)", len(STRAHLUNG_RICHTWERTE) == 4
      and all(0 < e <= 1 for _t, e in STRAHLUNG_RICHTWERTE) and len(KONTAKT_HC_RICHTWERTE) == 3
      and sorted(h for _t, h in KONTAKT_HC_RICHTWERTE) == [260.0, 5000.0, 20000.0], "")

db = MAT.bibliothek()
alle = {n: w for k in db.values() for n, w in k.items()}
mit = [n for n, w in alle.items() if w.get("t_max") is not None]
check("Bibliothek: alle mitgelieferten Werkstoffe haben T_max", len(mit) == len(alle) and len(alle) >= 28, f"{len(mit)}/{len(alle)}")
roh = json.load(open(os.path.join(ROOT, "src", "data", "werkstoffe.json"), encoding="utf-8"))["kategorien"]
fehlt = [n for k in roh.values() for n, w in k.items() if not w.get("t_max_quelle") or not (-273 < float(w["t_max"]) < 5000)]
check("Bibliothek: jede Grenze mit Quelle, 0 < T_max < 5000 °C", not fehlt, fehlt)
check("Bibliothek: Kunststoffe = Dauergebrauchstemperatur (PA6 100, ABS 80, PEEK 250 °C), Baustahl 400 °C",
      alle["PA6 (Polyamid 6)"]["t_max"] == 100.0 and alle["ABS (Acrylnitril-Butadien-Styrol)"]["t_max"] == 80.0
      and alle["PEEK (Polyetheretherketon)"]["t_max"] == 250.0 and alle["Baustahl (S235JR)"]["t_max"] == 400.0
      and all("Dauergebrauch" in roh["Kunststoffe"][n]["t_max_quelle"] for n in roh["Kunststoffe"]), "")
check("Prüfung t_max: 6000 °C und −300 °C abgelehnt, 100 °C erlaubt", MAT.waerme_befund({"t_max": 6000.0}) is not None
      and MAT.waerme_befund({"t_max": -300.0}) is not None and MAT.waerme_befund({"t_max": 100.0}) is None, "")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "eigene.json")
MAT.eigenen_speichern("Mein PA", {"E": 3000.0, "nu": 0.35, "rho": 1.14, "lam": 0.29, "t_max": 90.0})
check("Eigener Werkstoff: T_max wird gespeichert und gelesen", MAT.bibliothek()["Eigene"]["Mein PA"].get("t_max") == 90.0, "")
try:
    MAT.eigenen_speichern("Zu heiß", {"E": 3000.0, "nu": 0.35, "rho": 1.14, "t_max": 9000.0})
    check("Eigener Werkstoff: T_max = 9000 wird abgelehnt", False)
except ValueError:
    check("Eigener Werkstoff: T_max = 9000 wird abgelehnt", True)
wk = A.Werkstoff.aus_programm({"E": 3000.0, "nu": 0.35, "rho": 1.14, "lam": 0.29, "t_max": 90.0})
check("Auftrag.Werkstoff trägt T_max", wk.t_max == 90.0 and A.Werkstoff.aus_programm({"E": 1.0}).t_max is None, "")
check("Strahlungs-Leitwert h_r: q = h_r·(T − T∞) = ε·σ·(T⁴ − T∞⁴) (Kelvin, ±1e-12)",
      all(abs(WB.strahlung_leitwert(t, 20.0, 0.8) * (t - 20.0) - 0.8 * 5.670e-11 * ((t + 273.15) ** 4 - 293.15 ** 4)) < 1e-12
          for t in (21.0, 100.0, 300.0, 800.0)), "")
check("Grenzprüfung: Überschreitung mit Ort und Anteil, andere Bauteile/ohne Grenze nichts", WB.grenz_pruefung(
      [("A", 100.0, "W", [0, 1, 2]), ("B", None, "W", [3]), ("C", 500.0, "W", [3])],
      np.array([50.0, 120.0, 80.0, 900.0]), np.array([[0, 0, 0], [1, 2, 3], [4, 5, 6], [7, 8, 9.0]]))[0]["ort"] == [1.0, 2.0, 3.0], "")

# ---------------------------------------------------------------------------------------------- 2) Exact (ccx, Tet10 ohne Gmsh)
print("== 2 Exact: TH10 Strahlung (V9), TH11 Wärmequelle (V11), Werkstoffgrenze, Prüfungen", flush=True)
from scipy.optimize import brentq                                                              # noqa: E402

netz = quader_tet10()
FL = [A.Flaeche(k, 0, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(6)]
SIG = 5.670e-11


def stab(rbs, lam=5.0, quellen=None, tmax=None, name="Werkstoff"):
    return A.Auftrag(name="tm6", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "Stab", A.Werkstoff(name=name, lam=lam, t_max=tmax))], flaechen=FL,
                     waerme=rbs, waerme_quellen=quellen or [])


def rb(art, fl_, v, **opt):
    return A.Randbedingung(art, "thermal", f"{art}_{fl_}", art, [fl_], wert=v, optionen=opt)


exe = C.finde_ccx()
x = netz.knoten[:, 0]


def lauf(a, lf=1, behalten=False):
    with C.Arbeitsordner("tm6_test", basis=os.path.join(work, "laeufe")) as ao:
        r = RE._waerme_lauf(ao, lf, a, netz, exe, a.rechnung, None, None, {}, {})
        inp = open(ao.datei("waerme_lf1.inp"), encoding="ascii").read() if os.path.exists(ao.datei("waerme_lf1.inp")) else ""
        return r + (inp,)


def T_bei(f, xx):
    return float(f["nodal_temperature"][np.abs(x - xx) < 1e-9].mean())


T1, TI, EPS = 300.0, 20.0, 0.8
T2 = brentq(lambda t: 5.0 * (T1 - t) / 100.0 - EPS * SIG * ((t + 273.15) ** 4 - (TI + 273.15) ** 4), TI, T1)
t0 = time.perf_counter()
f10, h10, inp10 = lauf(stab([rb("temp_flaeche", 0, T1), rb("strahlung", 1, EPS, t_umgebung=TI)]))
check("TH10 Exact: T(L) = Handrechnung (nichtlinear, Kelvin) ±0,01 %", rel(T_bei(f10, 100), T2) < 1e-4,
      f"{T_bei(f10, 100):.4f} / {T2:.4f} °C, {time.perf_counter() - t0:.2f} s")
check("TH10 Exact: Eingabe mit *RADIATE R<s>, *PHYSICAL CONSTANTS (absoluter Nullpunkt, Stefan-Boltzmann)",
      "*RADIATE" in inp10 and ", R" in inp10.split("*RADIATE")[1].split("\n")[1] and "ABSOLUTE ZERO=-273.15" in inp10
      and "STEFAN BOLTZMANN=5.67e-11" in inp10, [z for z in inp10.split("\n") if "RADIATE" in z or "PHYSICAL" in z or ", R" in z][:3])
b10 = f10["waermebilanz"]
q10 = 5.0 * (T1 - T2) / 100.0 * 100.0 * 1e-3
check("TH10 Bilanz: +0,2873 W an 300 °C, −0,2873 W Strahlung, Abweichung < 0,01 %",
      rel(b10["zeilen"][0]["watt"], q10) < 1e-3 and rel(b10["zeilen"][1]["watt"], -q10) < 1e-3 and b10["abweichung_prozent"] < 0.01,
      [round(z["watt"], 6) for z in b10["zeilen"]] + [b10["abweichung_prozent"]])
check("TH10: Strahlung allein bestimmt die Temperatur (kein Befund ohne Konvektion)",
      not [t for t in W.befunde(stab([rb("temp_flaeche", 0, T1), rb("strahlung", 1, EPS, t_umgebung=TI)])) if "Temperatur oder" in t]
      and not W.befunde(stab([rb("waermestromdichte", 0, 0.5), rb("strahlung", 1, EPS, t_umgebung=TI)])), "")
check("Ohne Temperatur, Konvektion oder Strahlung bleibt der Befund „Mindestens eine Fläche …“",
      any(t.startswith("Mindestens eine Fläche braucht eine Temperatur oder Konvektion") for t in W.befunde(stab([rb("waermestromdichte", 0, 0.5)]))), "")
f10b, _h, _i = lauf(stab([rb("temp_flaeche", 0, T1), rb("strahlung", 1, 1.0, t_umgebung=TI)]))
check("ε = 1 strahlt mehr ab als ε = 0,8 (T(L) kleiner)", T_bei(f10b, 100) < T_bei(f10, 100) - 1.0,
      f"{T_bei(f10b, 100):.2f} < {T_bei(f10, 100):.2f}")
Q_FLUSS = 50.0                                                  # mW/mm² = 50 kW/m²
T_WAND_HAND = ((Q_FLUSS / (0.9 * SIG) + (TI + 273.15) ** 4) ** 0.25) - 273.15
fw, _h, _i = lauf(stab([rb("waermestromdichte", 0, Q_FLUSS), rb("strahlung", 1, 0.9, t_umgebung=TI)], lam=50.0))
check("Exact: Wärmestromdichte 50 kW/m² + Strahlung (nichts sonst hält die Temperatur): T(L) = ((q/(ε·σ) + T∞⁴)^¼ (±0,05 %)",
      rel(T_bei(fw, 100), T_WAND_HAND) < 5e-4 and rel(T_bei(fw, 0), T_WAND_HAND + Q_FLUSS * 100.0 / 50.0) < 5e-4,
      f"{T_bei(fw, 100):.3f} / {T_WAND_HAND:.3f} °C, Bilanz {fw['waermebilanz']['abweichung_prozent']:.2g} %")
fh, _h, _i = lauf(stab([rb("temp_flaeche", 0, 100.0), rb("strahlung", 1, 0.9, t_umgebung=TI), rb("konvektion", 1, 0.01, t_umgebung=TI)]))
check("Strahlung + Konvektion auf derselben Fläche: Bilanz < 0,01 %", fh["waermebilanz"]["abweichung_prozent"] < 0.01,
      fh["waermebilanz"]["abweichung_prozent"])

a10 = stab([rb("temp_flaeche", 0, T1), rb("strahlung", 1, EPS, t_umgebung=TI)])
check("Strahlung macht das Feld nichtlinear: Vielfaches nur bei gleichen Faktoren",
      W.hat_strahlung(a10) and W.feld_massstab((0.5, 0.5), (1.0, 1.0), linear=False) is None
      and W.feld_massstab((1.0, 1.0), (1.0, 1.0), linear=False) == 1.0 and W.feld_massstab((0.5, 0.5), (1.0, 1.0)) == 0.5
      and W.feld_massstab((0.0, 0.0), (1.0, 1.0), linear=False) == 0.0, "")

# TH11 Wärmequelle: T_max = T_s + q·L²/(8λ)
P_MW = 5000.0
f11, h11, inp11 = lauf(stab([rb("temp_flaeche", 0, 20.0), rb("temp_flaeche", 1, 20.0)], lam=50.0, quellen=[[0, P_MW]], tmax=30.0))
tmax_hand = 20.0 + (P_MW / 10000.0) * 100.0 ** 2 / (8 * 50.0)
check("TH11 Exact: T_max = T_s + q·L²/(8λ) = 32,5 °C (±0,01 %)", rel(float(f11["nodal_temperature"].max()), tmax_hand) < 1e-4,
      f"{f11['nodal_temperature'].max():.4f} / {tmax_hand:.4f}")
check("TH11 Exact: Eingabe mit *DFLUX BF auf der Elementgruppe des Bauteils (q = P/V = 0,5 mW/mm³)",
      "BF, 0.5" in inp11 and "T0, BF" in inp11, [z for z in inp11.split("\n") if "BF" in z])
b11 = f11["waermebilanz"]
quelle_zeile = next(z for z in b11["zeilen"] if z["art"] == "quelle")
check("TH11 Bilanz: Quelle +5 W, je Fläche −2,5 W, Abweichung < 0,01 % (Quellanteil an den Temperaturknoten berücksichtigt)",
      rel(quelle_zeile["watt"], 5.0) < 1e-9 and all(rel(z["watt"], -2.5) < 1e-4 for z in b11["zeilen"] if z["art"] == "temp_flaeche")
      and b11["abweichung_prozent"] < 0.01, [round(z["watt"], 5) for z in b11["zeilen"]] + [b11["abweichung_prozent"]])
g = (b11.get("grenzen") or [None])[0]
check("Werkstoffgrenze T_max = 30 °C: Hinweis mit Bauteil, Temperatur, Ort (Mitte), Anteil",
      g is not None and g["bauteil"] == "Stab" and abs(g["t_max"] - 32.5) < 0.01 and abs(g["ort"][0] - 50.0) < 1e-6
      and any("Werkstoffgrenze überschritten" in t and "„Stab“" in t and "x = 50.0" in t for t in h11), h11[-1:])
f11b, h11b, _i = lauf(stab([rb("temp_flaeche", 0, 20.0), rb("temp_flaeche", 1, 20.0)], lam=50.0, quellen=[[0, P_MW]], tmax=40.0))
check("Unter der Grenze (T_max = 40 °C): kein Hinweis, keine „grenzen“", not f11b["waermebilanz"].get("grenzen")
      and not any("Werkstoffgrenze" in t for t in h11b), "")
f11c, _h, _i = lauf(stab([rb("temp_flaeche", 0, 20.0), rb("temp_flaeche", 1, 20.0)], lam=50.0, quellen=[[0, P_MW]]))
check("Ohne T_max im Werkstoff: nie ein Hinweis", not f11c["waermebilanz"].get("grenzen"), "")
f11d, _h, _i = lauf(stab([rb("temp_flaeche", 0, 20.0), rb("temp_flaeche", 1, 20.0)], lam=50.0, quellen=[[0, -P_MW]]))
check("Wärmesenke (−5 W): kältestes Minimum in der Mitte 7,5 °C", rel(float(f11d["nodal_temperature"].min()), 7.5) < 1e-3,
      f"{f11d['nodal_temperature'].min():.3f}")
# Quelle + Strahlung zusammen: Bilanz
fq, _h, _i = lauf(stab([rb("strahlung", 1, 0.9, t_umgebung=20.0), rb("temp_flaeche", 0, 100.0)], lam=50.0, quellen=[[0, 200.0]]))
check("Quelle + Strahlung + Temperatur: Bilanz < 0,05 %", fq["waermebilanz"]["abweichung_prozent"] < 0.05,
      fq["waermebilanz"]["abweichung_prozent"])
nur_q = stab([rb("waermestromdichte", 0, 0.5)], lam=50.0, quellen=[[0, 100.0]])
check("Quelle ohne Temperatur/Konvektion/Strahlung: Befund; hat_waerme schon mit Quelle", W.hat_waerme(stab([], quellen=[[0, 1.0]]))
      and any("Mindestens eine Fläche" in t for t in W.befunde(nur_q)), "")
check("Quelle für unbekanntes Bauteil: klarer Befund", any("Wärmequelle: Bauteil 3 gibt es nicht" in t for t in W.befunde(
      stab([rb("temp_flaeche", 0, 20.0)], quellen=[[2, 1.0]]))), W.befunde(stab([rb("temp_flaeche", 0, 20.0)], quellen=[[2, 1.0]])))
a2 = stab([rb("temp_flaeche", 0, 20.0)], quellen=[[0, 1000.0]])
a2.lastschritte = [A.Lastschritt(1), A.Lastschritt(2)]
check("Quelle wirkt wie eine Wärme-Randbedingung ohne Faktor: nur im letzten Lastschritt (Schritt 1: keine Quelle)",
      W.quellen_im_lastfall(a2, 1) == [] and W.quellen_im_lastfall(a2, 2) == [(0, 1000.0)] and W.quellen_im_lastfall(a2) == [(0, 1000.0)]
      and W.faktoren_im_lastfall(a2, 1, 2)[-1] == 1.0 and W.faktoren_im_lastfall(a2, 1, 1)[-1] == 0.0, "")

# Auftrag aus dem Projekt: Wärmequellen aus daten["waerme"]["quellen"], Rundlauf über JSON
daten_min = {"cad_path": "", "material": {"E": 210000.0, "nu": 0.3, "rho": 7.85, "lam": 50.0, "t_max": 300.0}, "bcs": [],
             "waerme": {"bezugstemperatur": 23.0, "quellen": {"0": 5000.0, "1": 0.0}}}
ap = A.auftrag_aus_projekt(daten_min)
check("Auftrag aus dem Projekt: Wärmequelle [0, 5000 mW] (0 W entfällt), T_max im Werkstoff, JSON-Rundlauf",
      ap.waerme_quellen == [[0, 5000.0]] and A.Auftrag.aus_dict(json.loads(ap.als_json())).waerme_quellen == [[0, 5000.0]]
      and all(b.werkstoff.t_max == 300.0 for b in ap.bauteile), str(ap.waerme_quellen))
open(os.path.join(work, "TH_exact_inp.txt"), "w", encoding="utf-8").write(inp10)

# ---------------------------------------------------------------------------------------------- 3) Rapid und Oberfläche wie im GUI
print("== 3 Rapid wie im GUI: TH10R, TH11R, Werkstoffgrenze, Prüfliste, Dialog, Speichern/Laden", flush=True)
from PySide6.QtCore import QEvent                                                              # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QLineEdit, QMessageBox, QPushButton)  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
meldungen = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda parent, title, text, *a, _n=n_, **k: meldungen.append((_n, title, text))))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.exec = lambda self: 0
ausnahmen = []
_alt_hook = sys.excepthook


def _hook(t, v, tb):
    import traceback
    ausnahmen.append("".join(traceback.format_exception(t, v, tb))[-300:])
    _alt_hook(t, v, tb)


sys.excepthook = _hook
import src.main as M                                                                          # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
from src.geometry.importer import face_to_polydata                                            # noqa: E402
from src.physics import waerme as WR                                                          # noqa: E402
from build123d import Box, export_step                                                       # noqa: E402

fehlerdialoge = []


def pump(n=5):
    for _ in range(n):
        app.processEvents()


def ent(f, i=0):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def fenster(step_, res):
    w_ = M.MainWindow()
    w_.luft_setzen(aktiv=False)   # TW1
    w_.resize(1500, 900)
    w_.show()
    pump()
    w_._show_error_dialog = lambda title, short_text, details="": fehlerdialoge.append((title, short_text))
    w_.on_import_cad(step_)
    pump()
    w_.res_spinbox.setValue(res)
    return w_


def rechne(w_):
    t = time.perf_counter()
    w_.on_solve()
    pump()
    return time.perf_counter() - t


def T_an(w_, pkt, feld="nodal_temperature"):
    from src.physics.field_mapping import VoxelFieldMapper
    vox = w_.actors["voxel"][0].mapper.GetInput()
    return float(VoxelFieldMapper(vox).interpolate(np.asarray([pkt], float), {"v": np.asarray(w_.computed_results[feld])})["v"][0])


def baum(w_):
    out = []
    for r in range(w_.eval_model.rowCount()):
        it = w_.eval_model.item(r)
        out.append(it.text())
        out += ["  " + it.child(j).text() for j in range(it.rowCount())]
    return out


def baumtexte(w_):
    return [w_.setup_model.item(r, 0).text() for r in range(w_.setup_model.rowCount())]


eingabe, dialoge = {}, {}


def fake_exec(self):
    if self.windowTitle() == "Wärme definieren":
        combo = self.findChildren(QComboBox)[0]
        combo.setCurrentIndex(eingabe["i"])
        edits = self.findChildren(QLineEdit)
        edits[0].setText(eingabe["wert"])
        if "t" in eingabe:
            edits[1].setText(eingabe["t"])
        dialoge[eingabe["i"]] = self
        return QDialog.Accepted
    return QDialog.Accepted


QDialog.exec = fake_exec


def legen(w_, flaeche, i, wert, t=None):
    eingabe.clear()
    eingabe.update(i=i, wert=wert, **({} if t is None else {"t": t}))
    w_.selected_faces = [ent(flaeche, 0)]
    w_.on_apply_waerme(i)
    pump(2)


step = os.path.join(work, "stab.step")
export_step(Box(100, 10, 10), step)
w = fenster(step, 100)
fs = w.cad_parts[0]["shape"].faces()
f_x0, f_x1 = min(fs, key=lambda f: f.center().X), max(fs, key=lambda f: f.center().X)
X0 = f_x0.center().X
w.part_materials[0] = dict(w._part_material(0), lam=5.0, alpha=1.2e-5, t_max=250.0, name="Kunststoffartig")

# Dialog Strahlung (Art 5) wie im GUI
legen(w, f_x0, 0, "300")
legen(w, f_x1, 4, "0.8", "20")
th = [b for b in w.bcs if b.get("type") == "thermal"]
check("Dialog Strahlung: Randbedingung ε = 0,8, T∞ = 20 °C, Art Strahlung, Wert unverändert (dimensionslos)",
      len(th) == 2 and th[1]["art"] == Art.STRAHLUNG and th[1]["value"] == 0.8 and th[1]["t_umgebung"] == 20.0
      and th[1]["type"] == "thermal", [(b["art"], b["value"]) for b in th])
check("Baum: Zeile „Wärme [ε = 0,8, T∞ = 20 °C]“", any(t == "Wärme [ε = 0,8, T∞ = 20 °C]" for t in baumtexte(w)), baumtexte(w))
check("Dialog: Richtwerte Konvektion 4 Zeilen, Strahlung 5 Zeilen (Auswahl + 4 Stufen), sonst keine",
      dialoge[4].findChildren(QComboBox)[1].count() == 5 and dialoge[0].findChildren(QComboBox)[1].count() == 0, "")
n_th = len([b for b in w.bcs if b.get("type") == "thermal"])
meldungen.clear()
legen(w, f_x1, 4, "1.5", "20")
check("Dialog: ε = 1,5 wird abgelehnt (nur 0 < ε ≤ 1)", len([b for b in w.bcs if b.get("type") == "thermal"]) == n_th, len(meldungen))
try:
    w.waerme_anlegen(Art.STRAHLUNG, 0.0, 20.0, faces=[ent(f_x1)])
    check("waerme_anlegen: ε = 0 wird abgelehnt", False)
except ValueError as e:
    check("waerme_anlegen: ε = 0 wird abgelehnt", "Emissionsgrad" in str(e), str(e)[:60])
try:
    w.waerme_anlegen(Art.STRAHLUNG, 0.5, None, faces=[ent(f_x1)])
    check("waerme_anlegen: Strahlung ohne Umgebungstemperatur wird abgelehnt", False)
except ValueError as e:
    check("waerme_anlegen: Strahlung ohne Umgebungstemperatur wird abgelehnt", "Umgebungstemperatur" in str(e), str(e)[:60])

# Eigenschaftsfeld der Strahlung
key_s = th[1]["key"]
row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r, 0).data() == key_s)
w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
pump()
app.sendPostedEvents(None, QEvent.DeferredDelete)
pw = w.prop_layout.parentWidget()
edits = [e for e in pw.findChildren(QLineEdit)]
combos = [c for c in pw.findChildren(QComboBox)]
check("Eigenschaftsfeld Strahlung: Art, ε 0,8, T∞ 20, Richtwerte ε",
      combos[0].currentIndex() == 4 and edits[0].text() == "0.8" and edits[1].text() == "20" and combos[1].count() == 5,
      f"{[c.currentIndex() for c in combos]} {[e.text() for e in edits]}")
edits[0].setText("0.9")
next(b for b in pw.findChildren(QPushButton) if b.text() == "Anwenden").click()
pump()
bcs_ = next(b for b in w.bcs if b.get("key") == key_s)
check("Eigenschaftsfeld: Anwenden ändert ε (T∞ bleibt)", bcs_["value"] == 0.9 and bcs_["t_umgebung"] == 20.0
      and any(t == "Wärme [ε = 0,9, T∞ = 20 °C]" for t in baumtexte(w)), f"{bcs_['value']}")
# zurück auf ε = 0,8 über dasselbe Eigenschaftsfeld
w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
pump()
app.sendPostedEvents(None, QEvent.DeferredDelete)
pw = w.prop_layout.parentWidget()
edits = [e for e in pw.findChildren(QLineEdit)]
edits[0].setText("0.8")
next(b for b in pw.findChildren(QPushButton) if b.text() == "Anwenden").click()
pump()
check("Eigenschaftsfeld: zurück auf ε = 0,8", next(b for b in w.bcs if b.get("key") == key_s)["value"] == 0.8
      and any(t == "Wärme [ε = 0,8, T∞ = 20 °C]" for t in baumtexte(w)), "")

# Rapid: TH10R
t_gui = rechne(w)
res = w.computed_results or {}
check("TH10R Rapid: Rechnung fertig, Temperatur im Ergebnis", "nodal_temperature" in res and res.get("nur_waerme"),
      f"{t_gui:.1f} s, Meldungen {meldungen[-1:]}, Fehler {fehlerdialoge[-1:]}")
if "nodal_temperature" in res:
    TL = T_an(w, [X0 + 100.0, 0, 0])
    info = res["waerme_info"]
    check("TH10R: T(L) = Handrechnung 242,54 °C (±0,2 %)", rel(TL, T2) < 2e-3 and rel(T_an(w, [X0, 0, 0]), 300.0) < 1e-6,
          f"{TL:.4f} / {T2:.4f}")
    check("TH10R: Strahlungsrunden 2–20, konvergiert (Wandtemperatur-Änderung < 0,1 K)", 2 <= info["strahl_runden"] <= 20
          and info["strahl_konvergiert"] and info["strahl_diff"] < 0.1, f"{info['strahl_runden']} Runden, ±{info['strahl_diff']:.3g} K")
    check("TH10R gegen Exact: T(L) und Wärmestrom stimmen auf < 0,5 % überein",
          rel(TL, T_bei(f10, 100)) < 5e-3 and rel(res["waermebilanz"]["zeilen"][1]["watt"], b10["zeilen"][1]["watt"]) < 5e-3,
          f"{TL:.3f} / {T_bei(f10, 100):.3f}")
    bil = res["waermebilanz"]
    check("TH10R Bilanz: Strahlung −0,2873 W (±0,2 %), Abweichung < 0,1 %", rel(bil["zeilen"][1]["watt"], -q10) < 2e-3
          and bil["abweichung_prozent"] < 0.1, f"{bil['zeilen'][1]['watt']:.5f} W, {bil['abweichung_prozent']:.3g} %")
    gr = bil.get("grenzen") or []
    check("TH10R Werkstoffgrenze T_max = 250 °C: Hinweis „Kunststoffartig“ (300 °C an der Heizfläche), Ort im Rahmen markiert",
          len(gr) == 1 and abs(gr[0]["t_max"] - 300.0) < 1e-6 and gr[0]["bauteil"] and gr[0]["rahmen"]
          and any("Werkstoffgrenze überschritten" in (m_.get("text") or "") for m_ in res.get("model_warnings") or []),
          [(m_.get("title")) for m_ in res.get("model_warnings") or []])
    b_ = baum(w)
    check("Ergebnisbaum: Werkstoffgrenze mit Temperatur und Ort in Modellkoordinaten, Strahlungsrunden",
          any("Werkstoffgrenze" in t and "250" in t for t in b_) and any("bis 300" in t and "x = -50,0" in t for t in b_)
          and any(t.strip().startswith("Strahlung:") for t in b_), [t for t in b_ if "grenze" in t.lower() or "Strahlung" in t])
    check("Ergebnisbaum: Strahlungszeile in der Bilanz (ε, T∞)", any("ε = 0,8" in t for t in b_), [t for t in b_ if " W" in t][:4])
    # Berichtsdaten (Abschnitt 3.7): Werkstoffgrenze mit Ort im Modellsystem
    from src.postprocessing import bericht as B
    try:
        d_b = B.sammle(w)["waerme"]
        gz = (d_b["bilanz"].get("grenzen") or [{}])[0]
        check("Bericht: Daten enthalten die Werkstoffgrenze (Ort im Modellsystem, rahmen = False)", gz.get("ort") is not None and gz["rahmen"] is False
              and abs(abs(gz["ort"][0]) - 50.0) < 1e-6, gz.get("ort"))
    except Exception as e:                                                                       # noqa: BLE001
        check("Bericht: Daten enthalten die Werkstoffgrenze", False, repr(e)[:200])
    # PDF-Bericht (Abschnitt 3.7): Strahlung in der Tabelle der Randbedingungen, Wärmequelle, Werkstoffgrenze mit Ort
    w.setze_bauteil_quelle(0, 1.5)
    rechne(w)
    pdf = os.path.join(work, "tm6_bericht.pdf")
    try:
        B.erstelle(w, pdf, bilder_ordner=os.path.join(work, "bilder"))
        from PySide6.QtPdf import QPdfDocument
        d_ = QPdfDocument()
        d_.load(pdf)
        n_seiten = d_.pageCount()
        txt = " ".join(d_.getAllText(i).text() for i in range(n_seiten))
        d_.close()
        txt = " ".join(txt.split())                              # Zeilenumbrüche des PDFs glätten
        soll = ("Temperatur", "Strahlung an die Umgebung", "Wärmequellen im Bauteil", "Werkstoffgrenze überschritten", "stab: 1,500 W")
        fehlt = [t for t in soll if t not in txt] + ([] if __import__("re").search(r"3\.\d+ Temperatur", txt) else ["3.x Temperatur"])
        check("Bericht 3.7: Strahlung in der Randbedingungs-Tabelle, Wärmequelle 1,5 W, Werkstoffgrenze überschritten mit Ort",
              not fehlt, f"{n_seiten} Seiten, fehlt: {fehlt}")
        if fehlt:
            open(os.path.join(work, "tm6_bericht.txt"), "w", encoding="utf-8").write(txt)
            print("Berichtstext:", os.path.join(work, "tm6_bericht.txt"))
    except Exception as e:                                                                       # noqa: BLE001
        check("Bericht 3.7 als PDF", False, repr(e)[:200])
    w.setze_bauteil_quelle(0, 0.0)
    # Nicht konvergiert: nur 1 Runde erlaubt → klare Warnung
    alt = WR.STRAHL_MAXRUNDEN
    WR.STRAHL_MAXRUNDEN = 1
    try:
        rechne(w)
        mw = (w.computed_results or {}).get("model_warnings") or []
        check("Strahlung mit nur 1 Runde: Warnung „Strahlung nicht konvergiert“ mit Abhilfe",
              any(m_.get("title") == "Strahlung nicht konvergiert" and "Abhilfe" in m_.get("text", "") for m_ in mw)
              and not w.computed_results["waerme_info"]["strahl_konvergiert"], [m_.get("title") for m_ in mw])
    finally:
        WR.STRAHL_MAXRUNDEN = alt
    # Lastfalltabelle: ε je Lastfall (Lastfall 2 mit ε = 0,4), 0 = aus
    sb = next(b_ for b_ in w.bcs if b_.get("art") == Art.STRAHLUNG.value)
    tb_ = next(b_ for b_ in w.bcs if b_.get("art") == Art.TEMP_FLAECHE.value)
    sb["load_cases"] = {"1": 0.8, "2": 0.4}
    tb_["load_cases"] = {"1": 300.0, "2": 300.0}
    w._sync_load_case_columns()
    rechne(w)
    lcr = getattr(w, "load_case_results", {}) or {}
    T2b = brentq(lambda t: 5.0 * (T1 - t) / 100.0 - 0.4 * SIG * ((t + 273.15) ** 4 - (TI + 273.15) ** 4), TI, T1)
    if 1 in lcr and 2 in lcr:
        t1_, t2_ = lcr[1]["waerme_info"]["t_min"], lcr[2]["waerme_info"]["t_min"]
        check("Lastfälle: ε 0,8 / 0,4 → Wandtemperatur 242,54 / %.2f °C (±0,3 %%, Rapid)" % T2b,
              rel(t1_, T2) < 3e-3 and rel(t2_, T2b) < 3e-3, f"{t1_:.3f} / {t2_:.3f} (Hand {T2:.3f} / {T2b:.3f})")
    else:
        check("Lastfälle: zwei Ergebnisse", False, list(lcr))
    sb["load_cases"] = {"1": 0.8, "2": 0.0}
    w._sync_load_case_columns()
    rechne(w)
    lcr = getattr(w, "load_case_results", {}) or {}
    check("Lastfall mit ε = 0 (Strahlung aus): Fläche bleibt wärmedicht, Stab überall 300 °C",
          2 in lcr and rel(lcr[2]["waerme_info"]["t_min"], 300.0) < 1e-6 and not lcr[2]["waerme_info"].get("strahl_runden"),
          "" if 2 not in lcr else f"{lcr[2]['waerme_info']['t_min']:.4f} °C")
    del sb["load_cases"], tb_["load_cases"]
    w._sync_load_case_columns()

# Rapid: nur Wärmestromdichte + Strahlung (kalter Start, stark nichtlinear: T∞ → 724 °C) – Startschätzung und Aitken-Dämpfung
w7 = fenster(step, 100)
w7.part_materials[0] = dict(w7._part_material(0), lam=50.0, alpha=1.2e-5)
w7.waerme_anlegen(Art.WAERMESTROMDICHTE, 50000.0, faces=[ent(f_x0)])
w7.waerme_anlegen(Art.STRAHLUNG, 0.9, 20.0, faces=[ent(f_x1)])
rechne(w7)
r7 = w7.computed_results or {}
if "nodal_temperature" in r7:
    i7 = r7["waerme_info"]
    check("Rapid: Wärmestromdichte + Strahlung ohne feste Temperatur: T(L) = Handrechnung (±0,3 %), konvergiert in höchstens 8 Runden",
          rel(T_an(w7, [X0 + 100.0, 0, 0]), T_WAND_HAND) < 3e-3 and i7["strahl_konvergiert"] and i7["strahl_runden"] <= 8
          and r7["waermebilanz"]["abweichung_prozent"] < 0.1,
          f"{T_an(w7, [X0 + 100.0, 0, 0]):.2f} / {T_WAND_HAND:.2f} °C, {i7['strahl_runden']} Runden")
else:
    check("Rapid: Wärmestromdichte + Strahlung gerechnet", False, [t[1][:100] for t in fehlerdialoge][-1:])

# TH11R: Wärmequelle über das Eigenschaftsfeld des Bauteils
w3 = fenster(step, 100)
w3.part_materials[0] = dict(w3._part_material(0), lam=50.0, alpha=1.2e-5, t_max=30.0, name="Stahl (λ 50)")
w3.waerme_anlegen(Art.TEMP_FLAECHE, 20.0, faces=[ent(f_x0)])
w3.waerme_anlegen(Art.TEMP_FLAECHE, 20.0, faces=[ent(f_x1)])
check("Wärmequelle setzen: 5 W → intern 5000 mW, Rückgabe True, nochmal gleicher Wert False; 0 entfernt",
      w3.setze_bauteil_quelle(0, 5.0) is True and w3._quelle(0) == 5000.0 and w3.setze_bauteil_quelle(0, 5.0) is False
      and w3.setze_bauteil_quelle(0, 0.0) is True and not w3.part_quelle and w3.setze_bauteil_quelle(0, 5.0) is True, str(w3.part_quelle))
w3._show_part_properties(0)
pump()
pw3 = w3.prop_layout.parentWidget()
labels = [l.text() for l in pw3.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel)]
q_edit = next((e for e in pw3.findChildren(QLineEdit) if e.text() == "5"), None)
check("Eigenschaftsfeld des Bauteils: Feld „Wärmequelle im Bauteil (W)“ mit Wert 5", any("Wärmequelle im Bauteil (W)" in t for t in labels)
      and q_edit is not None, [t for t in labels if "Wärme" in t])
q_edit.setText("6")
q_edit.editingFinished.emit()
pump()
check("Feld ändern übernimmt den Wert (6 W)", w3._quelle(0) == 6000.0, w3._quelle(0))
w3.setze_bauteil_quelle(0, 5.0)
pp = w3._pruefpunkte()
check("Prüfliste: Quelle + Temperatur auf den Enden → keine Fehler", not any(p.stufe == "fehler" for p in pp), [p.text[:60] for p in pp])
t_gui = rechne(w3)
res3 = w3.computed_results or {}
if "nodal_temperature" in res3:
    tm = float(np.nanmax(np.asarray(res3["nodal_temperature"])))
    check("TH11R Rapid: T_max = 32,5 °C (±0,5 %)", rel(res3["waerme_info"]["t_max"], 32.5) < 5e-3,
          f"{res3['waerme_info']['t_max']:.4f} {t_gui:.1f} s")
    b3 = res3["waermebilanz"]
    qz = next((z for z in b3["zeilen"] if z["art"] == "quelle"), None)
    check("TH11R Bilanz: Quelle +5 W exakt, je Fläche −2,5 W, Abweichung < 0,1 %", qz is not None and rel(qz["watt"], 5.0) < 1e-9
          and all(rel(z["watt"], -2.5) < 2e-3 for z in b3["zeilen"] if z["art"] == "temp_flaeche") and b3["abweichung_prozent"] < 0.1,
          [round(z["watt"], 5) for z in b3["zeilen"]])
    check("TH11R gegen Exact: T_max auf < 0,5 % gleich", rel(res3["waerme_info"]["t_max"], float(f11["nodal_temperature"].max())) < 5e-3, "")
    gr3 = b3.get("grenzen") or []
    check("TH11R Werkstoffgrenze 30 °C: Hinweis mit dem Bauteilnamen aus dem Fenster", len(gr3) == 1
          and gr3[0]["bauteil"] == w3._part_names()[0], [g["bauteil"] for g in gr3])

# Lastschritte: Faktor der Quelle im Tupel der Rapid-Faktoren
check("Rapid-Faktoren: Quelle als letzter Eintrag, nur im letzten Schritt 1",
      WR.schritt_faktoren([], 2, 2, quellen=True) == (1.0,) and WR.schritt_faktoren([], 1, 2, quellen=True) == (0.0,)
      and WR.schritt_faktoren([], 2, 2) == (), "")

# Prüfliste: Quelle ohne Temperatur, Konvektion oder Strahlung; Quelle ohne λ
w4 = fenster(step, 100)
w4.part_materials[0] = dict(w4._part_material(0), lam=5.0)
w4.setze_bauteil_quelle(0, 2.0)
pp = w4._pruefpunkte()
check("Prüfliste: nur Quelle → Fehler „Mindestens eine Fläche braucht eine Temperatur oder Konvektion (oder Strahlung)“",
      any(p.stufe == "fehler" and "Temperatur oder Konvektion (oder Strahlung)" in p.text for p in pp), [p.text[:70] for p in pp])
w4.waerme_anlegen(Art.STRAHLUNG, 0.9, 20.0, faces=[ent(f_x1)])
pp = w4._pruefpunkte()
check("Prüfliste: Quelle + Strahlung (ohne Temperatur) → keine Fehler (Strahlung bestimmt die Temperatur)",
      not any(p.stufe == "fehler" for p in pp), [p.text[:70] for p in pp])
w4.part_materials[0] = {k: v for k, v in w4._part_material(0).items() if k != "lam"}
pp = w4._pruefpunkte()
check("Prüfliste: Quelle ohne λ → Fehler mit Handgriff „Werkstoff öffnen“", any(p.stufe == "fehler" and "Wärmequelle" in p.text and p.beheben
      for p in pp), [p.text[:70] for p in pp])
w4.part_materials[0] = dict(w4._part_material(0), lam=5.0)

# Speichern/Laden: Quellen im Projekt, Altprojekt ohne
data = w3._collect_project_data("m.step")
check("Projekt: Wärmequelle gespeichert (waerme.quellen), Bezug bleibt", data["waerme"]["quellen"] == {"0": 5000.0}
      and data["waerme"]["bezugstemperatur"] == 23.0, str(data.get("waerme")))
w5 = fenster(step, 100)
w5._waerme_laden(data["waerme"])
check("Laden: Wärmequelle wieder da", w5._quelle(0) == 5000.0, w5.part_quelle)
w5._waerme_laden(None)
check("Laden eines Altprojekts ohne „waerme“: keine Quelle", not w5.part_quelle, w5.part_quelle)
w6 = fenster(step, 100)
w6.luft_setzen(aktiv=True)                                      # TW1: Standard-Luft wieder an (fenster() schaltet sie für die Literaturfälle aus)
check("Standardprojekt: keine Wärmeangaben im Projekt (nichts Neues gespeichert)", "waerme" not in w6._collect_project_data("m.step"), "")

# Kontakt-Dialog: Richtwert-Auswahl für h_c (Quelltext + Funktion)
quelle_text = open(os.path.join(ROOT, "src", "fenster", "bauteile.py"), encoding="utf-8").read()
check("Kontaktdialog: Richtwert-Auswahl h_c eingebaut (KONTAKT_HC_RICHTWERTE)", "hc_richt" in quelle_text and "KONTAKT_HC_RICHTWERTE" in quelle_text, "")
check("Werkstoffdialog: Feld „Werkstoffgrenze T_max (°C)“ eingebaut", "Werkstoffgrenze T_max (°C):" in quelle_text, "")
from src.fenster.bauteile import BauteileMixin                                                 # noqa: E402


class _Feld:
    def __init__(self, t):
        self._t = t

    def text(self):
        return self._t


class _Haken:
    def isChecked(self):
        return False


v = BauteileMixin._material_aus_feldern(_Feld("3000"), _Feld("0.35"), _Feld("1.14"), _Feld("50"), _Feld(""), _Haken(),
                                        _Feld(""), _Feld("0.29"), _Feld("1400"), _Feld("100"))
check("Werkstoffdialog: Felder -> Werkstoff mit T_max = 100 °C", v.get("t_max") == 100.0 and v.get("lam") == 0.29, str(v))
v = BauteileMixin._material_aus_feldern(_Feld("3000"), _Feld("0.35"), _Feld("1.14"), _Feld("50"), _Feld(""), _Haken(), _Feld(""),
                                        _Feld(""), _Feld(""), _Feld(""))
check("Werkstoffdialog: leeres Feld = keine Grenze", "t_max" not in v, str(v))
try:
    BauteileMixin._material_aus_feldern(_Feld("3000"), _Feld("0.35"), _Feld("1.14"), _Feld("50"), _Feld(""), _Haken(), _Feld(""),
                                        _Feld(""), _Feld(""), _Feld("9000"))
    check("Werkstoffdialog: T_max = 9000 wird abgelehnt", False)
except ValueError:
    check("Werkstoffdialog: T_max = 9000 wird abgelehnt", True)

check("Keine unbehandelten Ausnahmen in der Oberfläche", not ausnahmen, ausnahmen[:1])
print(f"\nDauer {time.perf_counter() - T_START:.1f} s")
print("GESAMT:", "ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
