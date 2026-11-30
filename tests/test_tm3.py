# testart: gpu
"""Paket TM3 (Temperaturmodul, Wärme zwischen Bauteilen im Modus Exact): Verbund ideal (gemeinsame Knoten), Kontakt mit
„überträgt Wärme“ und Wärmeübergang h_c (*CONTACT PAIR + *GAP CONDUCTANCE), ideal (*TIE), Paar „nur Wärme“ (ohne Mechanik),
Spalt 0,05 mm (ADJUST / POSITION TOLERANCE), Fugenauswertung (Temperatur beider Seiten, Sprung, Wärmestrom), Bilanz;
Oberfläche wie im GUI (Kontaktdialog: Art „nur Wärme“, „überträgt Wärme“, h_c mit Richtwerten, Speichern/Laden,
Rückgängig, Exact rechnen, Ergebnisbaum mit Fuge; Rapid-Hinweis).
Handrechnung Doku 60 V3: 2 × 50 mm Stahl λ 50 W/(m·K), h_c 500 W/(m²·K), 100/0 °C → q = 100/(1 + 2 + 1) = 25 kW/m²,
Fuge 75/25 °C, Sprung 50 K.
Aufruf: venv/Scripts/python.exe tests/test_tm3.py"""
import copy
import itertools
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")        # Schrift für die Bilder des Kontaktfelds
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np

from src.praezise import auftrag as A, ccx_lauf as C, inp_schreiben as I, rechnung as RE, waerme as W
from src.postprocessing import waermebilanz as WB

LUFT_AUS = {"aktiv": False, "h": 7.5, "t_umgebung": None, "ausnahmen_flaechen": []}   # TW1: Literaturfälle sind wärmedicht (Standard-Luft aus)
work = tempfile.mkdtemp(prefix="fem_tm3_")
ok = True
T_START = time.perf_counter()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def rel(a, b):
    return abs(a - b) / max(abs(b), 1e-30)


# ---------------------------------------------------------------------------------------------- 1) ohne Gmsh
def quader_tet10(x0=0.0, L=50.0, b=10.0, h=10.0, n=(5, 1, 1)):
    """Tet10 aus einem Quadergitter (wie test_tm2) ab x0; Flächen 0: x=x0, 1: x=x0+L, 2: y=0, 3: y=b, 4: z=0, 5: z=h."""
    xs, ys, zs = (np.linspace(0, s, k + 1) for s, k in zip((L, b, h), n))
    xs = xs + x0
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
        for nr, (ax, wert) in enumerate(((0, x0), (0, x0 + L), (1, 0), (1, b), (2, 0), (2, h))):
            if np.allclose(q[:, ax], wert):
                a_, b2, c_ = key
                fl[nr].append([a_, b2, c_, kanten[tuple(sorted((a_, b2)))], kanten[tuple(sorted((b2, c_)))],
                               kanten[tuple(sorted((c_, a_)))]])
    return X, np.hstack([tets, mitte]), {k: np.array(v, dtype=np.int64) for k, v in fl.items()}


def zwei_bloecke(spalt=0.0, na=(5, 2, 2), nb=(7, 3, 3)):
    """Block A x 0…50 (Flächen 0–5), Block B x 50+spalt … 100+spalt (Flächen 6–11), nicht passende Netze."""
    Xa, Ta, Fa = quader_tet10(0.0, 50.0, n=na)
    Xb, Tb, Fb = quader_tet10(50.0 + spalt, 50.0, n=nb)
    fl = dict(Fa)
    fl.update({k + 6: v + len(Xa) for k, v in Fb.items()})
    return I.Netz(knoten=np.vstack([Xa, Xb]), tets=np.vstack([Ta, Tb + len(Xa)]),
                  tet_teil=np.concatenate([np.zeros(len(Ta), np.int64), np.ones(len(Tb), np.int64)]), flaechen_tri=fl)


STAHL = A.Werkstoff(name="Stahl", lam=50.0)
FL2 = [A.Flaeche(k, 0 if k < 6 else 1, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(12)]


def rb(art, fl_, v, **opt):
    return A.Randbedingung(art, "thermal", f"{art}_{fl_}", art, [fl_], wert=v, optionen=opt)


def auftrag2(kontakte=(), waerme_paare=(), rbs=None):
    rbs = rbs if rbs is not None else [rb("temp_flaeche", 0, 100.0), rb("temp_flaeche", 7, 0.0)]
    return A.Auftrag(name="tm3", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "A", STAHL), A.Bauteil(1, "B", STAHL)], flaechen=FL2,
                     waerme=rbs, kontakte=list(kontakte), waerme_paare=list(waerme_paare))


exe = C.finde_ccx()


def lauf(a, netz):
    with C.Arbeitsordner("tm3_test", basis=os.path.join(work, "laeufe")) as ao:
        f, h = RE._waerme_lauf(ao, 1, a, netz, exe, a.rechnung, None, None, {}, {})
        with open(ao.datei("waerme_lf1.inp"), encoding="ascii") as d:
            f["_inp"] = d.read()
        return f, h


def T_mittel(f, netz, xx, teil=None, tol=1e-6):
    """Mittlere Knotentemperatur bei x = xx (nur Knoten des Bauteils `teil`, sonst alle)."""
    m = np.abs(netz.knoten[:, 0] - xx) < tol
    if teil is not None:
        im = np.zeros(len(m), bool)
        im[np.unique(netz.tets[netz.tet_teil == teil])] = True
        m &= im
    return float(f["nodal_temperature"][m].mean())


print("== 1 Zwei Blöcke 2 × 50 mm Stahl (Tet10 ohne Gmsh): Handrechnung Doku 60 V3", flush=True)
netz = zwei_bloecke()
SOLL_Q = 25.0 * 100.0 * 1e-3                 # 25 mW/mm² · 100 mm² = 2,5 W

# 1a Verbund: gemeinsame Knoten (ein Quader, Bauteile nach x geteilt) = ein Quader
Xe, Te, Fe = quader_tet10(0.0, 100.0, n=(10, 2, 2))
netz1 = I.Netz(knoten=Xe, tets=Te, tet_teil=np.zeros(len(Te), np.int64), flaechen_tri=Fe)
FL1 = [A.Flaeche(k, 0, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(6)]
a1 = A.Auftrag(name="tm3", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "A", STAHL)], flaechen=FL1,
               waerme=[rb("temp_flaeche", 0, 100.0), rb("konvektion", 1, 0.5, t_umgebung=0.0)])
schwer = Xe[Te[:, :4]].mean(axis=1)[:, 0]
netz2 = I.Netz(knoten=Xe, tets=Te, tet_teil=(schwer > 50).astype(np.int64), flaechen_tri=Fe)
FLv = [A.Flaeche(k, 0 if k in (0, 2, 3, 4, 5) else 1, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(6)]
a2 = A.Auftrag(name="tm3", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "A", STAHL), A.Bauteil(1, "B", STAHL)], flaechen=FLv,
               waerme=list(a1.waerme), kontakte=[A.Kontaktpaar(0, 1, "bonded")])
t0 = time.perf_counter()
fe, _ = lauf(a1, netz1)
fv, _ = lauf(a2, netz2)
d = float(np.max(np.abs(fe["nodal_temperature"] - fv["nodal_temperature"])))
check("1a Verbund (gemeinsame Knoten) = ein Quader (±0,1 %)", d < 0.1 * 1e-2 * 100.0 and "*TIE" not in fv["_inp"]
      and "CONTACT PAIR" not in fv["_inp"], f"größte Abweichung {d:.2e} K, {time.perf_counter() - t0:.2f} s")


def fuge_pruefen(name, f, netz, soll_a=75.0, soll_b=25.0, x_b=50.0, tol=0.01):
    fu = (f["waermebilanz"].get("fugen") or [None])[0]
    if fu is None:
        check(name, False, "keine Fugenauswertung")
        return None
    t_a, t_b = T_mittel(f, netz, 50.0, 0), T_mittel(f, netz, x_b, 1)
    gut = (rel(t_a, soll_a) < tol and rel(t_b, soll_b) < tol and rel(fu["t_a"], soll_a) < tol and rel(fu["t_b"], soll_b) < tol
           and rel(fu["watt"], SOLL_Q) < tol and rel(fu["watt_fluss"], SOLL_Q) < tol
           and f["waermebilanz"]["abweichung_prozent"] < 1.0)
    check(name, gut, f"Knoten {t_a:.3f}/{t_b:.3f} °C, Fuge {fu['t_a']:.3f}/{fu['t_b']:.3f} °C, Sprung {fu['sprung_k']:.3f} K, "
          f"{fu['watt']:.4f} W ({fu['methode']}; ∫q·n dA {fu['watt_fluss']:.4f} W, Soll {SOLL_Q:g}), "
          f"Bilanz {f['waermebilanz']['abweichung_prozent']:.3g} %")
    return fu


# 1b Kontakt (reibungsfrei) mit Wärmeübergang h_c = 500 W/(m²K) = 0,5 mW/(mm²K)
k_hc = A.Kontaktpaar(0, 1, "frictionless", h_c=0.5)
t0 = time.perf_counter()
fb, hb = lauf(auftrag2([k_hc]), netz)
t_1b = time.perf_counter() - t0
check("1b Eingabe: *CONTACT PAIR mit ADJUST + *GAP CONDUCTANCE 0,5 (zwei Zeilen)", "*GAP CONDUCTANCE\n0.5, 0., 23\n0.5, 1000., 23"
      in fb["_inp"] and "ADJUST=" in fb["_inp"] and "*TIE" not in fb["_inp"], f"{t_1b:.2f} s")
fu_b = fuge_pruefen("1b Kontakt h_c 500 W/(m²K): Fuge 75/25 °C, Q = 2,5 W (±1 %), Bilanz < 1 %", fb, netz)
if fu_b:
    check("1b Fugensprung 50 K (±5 %, Ziel ±1 %)", rel(fu_b["sprung_k"], 50.0) < 0.01, f"{fu_b['sprung_k']:.3f} K")
    zeilen = WB.text_zeilen(fb["waermebilanz"])
    check("1b Bilanz-Tabelle: Zeile „Fuge „A“ ↔ „B““ mit h_c, W, T_A/T_B, Sprung; Fuge zählt nicht zur Summe",
          any(t.startswith("Fuge „A“ ↔ „B“ (h_c 500") and "Sprung" in v and "W (A → B)" in v for t, v in zeilen)
          and rel(fb["waermebilanz"]["zugefuehrt_w"], SOLL_Q) < 0.01, zeilen[-1])

# 1c Paar „nur Wärme“: gleiches Ergebnis, keine Mechanik
p_nw = A.Kontaktpaar(0, 1, "thermal", h_c=0.5)
fc, _ = lauf(auftrag2(waerme_paare=[p_nw]), netz)
fu_c = fuge_pruefen("1c Paar „nur Wärme“ h_c 500: Fuge 75/25 °C, 2,5 W (±1 %)", fc, netz)
if fu_b and fu_c:
    check("1c „nur Wärme“ = Kontakt mit Wärmeübergang (±0,01 %)",
          np.allclose(fc["nodal_temperature"], fb["nodal_temperature"], atol=1e-4 * 100), "")

# 1d ideal (h_c leer) → *TIE: wie ein Körper (Fuge 50 °C, ±0,5 K aus nicht passenden Netzen, TA1 P3)
fd, _ = lauf(auftrag2([A.Kontaktpaar(0, 1, "frictionless")]), netz)
x = netz.knoten[:, 0]
lin = 100.0 - x
dd = float(np.max(np.abs(fd["nodal_temperature"] - lin)))
fu_d = (fd["waermebilanz"].get("fugen") or [None])[0]
check("1d ideal (h_c leer): *TIE mit POSITION TOLERANCE, Verlauf wie ein Körper (±1 K von 100 K), Q = 5 W (±1 %)",
      "*TIE, NAME=WT0, POSITION TOLERANCE=" in fd["_inp"] and dd < 1.0 and fu_d is not None
      and rel(fu_d["watt"], 5.0) < 0.01 and abs(fu_d["sprung_k"]) < 0.5,
      f"größte Abweichung {dd:.3f} K, Fuge {fu_d and round(fu_d['t_a'], 3)}/{fu_d and round(fu_d['t_b'], 3)} °C, "
      f"{fu_d and round(fu_d['watt'], 4)} W")

# 1e Spalt 0,05 mm: Kontakt h_c (ADJUST) und ideal (POSITION TOLERANCE) wie ohne Spalt
netz_s = zwei_bloecke(spalt=0.05)
fe1, _ = lauf(auftrag2([k_hc]), netz_s)
fuge_pruefen("1e Spalt 0,05 mm, Kontakt h_c 500 (ADJUST): Fuge 75/25 °C wie ohne Spalt (±1 %)", fe1, netz_s, x_b=50.05)
fe2, _ = lauf(auftrag2([A.Kontaktpaar(0, 1, "frictionless")]), netz_s)
fu_e2 = (fe2["waermebilanz"].get("fugen") or [None])[0]
check("1e Spalt 0,05 mm, ideal (POSITION TOLERANCE): Fuge ≈ 50 °C, Q = 5 W (±1 %)", fu_e2 is not None
      and abs(fu_e2["t_a"] - 50.0) < 0.5 and abs(fu_e2["t_b"] - 50.0) < 0.5 and rel(fu_e2["watt"], 5.0) < 0.01,
      fu_e2 and f"{fu_e2['t_a']:.3f}/{fu_e2['t_b']:.3f} °C, {fu_e2['watt']:.4f} W")
fe3, _ = lauf(auftrag2(waerme_paare=[p_nw]), netz_s)
fuge_pruefen("1e Spalt 0,05 mm, Paar „nur Wärme“: Fuge 75/25 °C (±1 %)", fe3, netz_s, x_b=50.05)

# 1f Kontakt ohne „überträgt Wärme“: keine Fuge, A überall 100 °C, B überall 0 °C
k_aus = A.Kontaktpaar(0, 1, "frictionless", waerme=False, h_c=0.5)
ff, _ = lauf(auftrag2([k_aus]), netz)
T = ff["nodal_temperature"]
na_ = np.unique(netz.tets[netz.tet_teil == 0])
nb_ = np.unique(netz.tets[netz.tet_teil == 1])
check("1f Kontakt ohne „überträgt Wärme“: keine Karte, A 100 °C, B 0 °C, keine Fuge",
      "CONTACT PAIR" not in ff["_inp"] and np.allclose(T[na_], 100.0) and np.allclose(T[nb_], 0.0)
      and not ff["waermebilanz"].get("fugen"), "")

# 1g Prüfungen: B ohne Temperatur – ohne Wärmeübergang Fehler, mit Wärmeübergang in Ordnung
nur_a = [rb("temp_flaeche", 0, 100.0), rb("konvektion", 7, 0.05, t_umgebung=20.0)]
check("1g Prüfung: B nur mit Konvektion, Kontakt ohne Wärme → in Ordnung (B gehalten)", not W.befunde(auftrag2([k_aus], rbs=nur_a)), "")
nur_a2 = [rb("temp_flaeche", 0, 100.0)]
bf = W.befunde(auftrag2([k_aus], rbs=nur_a2))
check("1g Prüfung: B ohne Temperatur, Kontakt ohne Wärme → Fehler mit Abhilfe „überträgt Wärme“/„nur Wärme“",
      any("„B“" in t and "überträgt Wärme" in t and "nur Wärme" in t for t in bf), bf[:1])
check("1g Prüfung: mit Wärmeübergang bzw. Paar „nur Wärme“ → keine Meldung",
      not W.befunde(auftrag2([k_hc], rbs=nur_a2)) and not W.befunde(auftrag2(waerme_paare=[p_nw], rbs=nur_a2)), "")
check("1g Prüfung: h_c ≤ 0 → Fehler", any("h_c muss größer als 0" in t for t in
                                           W.befunde(auftrag2([A.Kontaktpaar(0, 1, "frictionless", h_c=0.0)]))), "")
# B ohne Temperatur, Wärme fließt nur über die Fuge zur Konvektion
fg, _ = lauf(auftrag2([k_hc], rbs=[rb("temp_flaeche", 0, 100.0), rb("konvektion", 7, 0.05, t_umgebung=20.0)]), netz)
# Handrechnung: q = 80 / (1 + 2 + 1 + 20) = 3,333 mW/mm², Q = 0,3333 W, Fuge A 100 − 3,333 = 96,667, B 96,667 − 6,667 = 90
fu_g = (fg["waermebilanz"].get("fugen") or [None])[0]
check("1g Konvektion an B über die Fuge: Q = 0,3333 W, Fuge 96,67/90,00 °C (±1 %)", fu_g is not None
      and rel(fu_g["watt"], 1 / 3) < 0.01 and rel(fu_g["t_a"], 96.667) < 0.01 and rel(fu_g["t_b"], 90.0) < 0.01,
      fu_g and f"{fu_g['watt']:.5f} W, {fu_g['t_a']:.3f}/{fu_g['t_b']:.3f} °C")

# 1h Datenmodell: Paar „nur Wärme“ nie in der Mechanik; Auftrag speichern/laden behält h_c und Paare
daten = {"contacts": [{"part_a": 0, "part_b": 1, "type": "thermal", "h_c": 0.5, "search": 0.2},
                      {"part_a": 0, "part_b": 1, "type": "frictional", "mu": 0.1, "waerme": False}],
         "part_materials": {}}
try:
    ap = A.auftrag_aus_projekt(daten, bauteile=["A", "B"])
    check("1h auftrag_aus_projekt: „nur Wärme“ in waerme_paare (nicht in kontakte), h_c 0,5; Kontakt ohne Wärme",
          len(ap.waerme_paare) == 1 and ap.waerme_paare[0].h_c == 0.5 and len(ap.kontakte) == 1
          and ap.kontakte[0].waerme is False and ap.kontakte[0].h_c is None, "")
    pfad = os.path.join(work, "auftrag.json")
    ap.speichern(pfad)
    ap2 = A.Auftrag.laden(pfad)
    check("1h Auftrag speichern/laden: Paare „nur Wärme“, h_c, waerme bleiben",
          len(ap2.waerme_paare) == 1 and ap2.waerme_paare[0].h_c == 0.5 and ap2.kontakte[0].waerme is False, "")
except Exception as e:                                                                         # noqa: BLE001
    check("1h auftrag_aus_projekt", False, repr(e)[:200])
check("1h Übersetzbarkeit nennt das Paar „nur Wärme“ (TM3)",
      any("thermal" in z[0] and z[2] == "TM3" for z in auftrag2(waerme_paare=[p_nw]).uebersetzbarkeit()), "")

# 1i Temperaturfläche grenzt an die ideale Fuge (Knoten der Nebenseite B festgehalten UND gekoppelt): Rechnung läuft,
# Bilanz stimmt; Fugenstrom aus der Bilanz von A (exakt) – ∫q·n dA ist an der scharfen Ecke ungenau (Doku 33 „TM3“)
try:
    fi, _ = lauf(auftrag2([A.Kontaktpaar(0, 1, "frictionless")],
                          rbs=[rb("temp_flaeche", 0, 100.0), rb("temp_flaeche", 8, 0.0)]), netz)
    fu_i = fi["waermebilanz"]["fugen"][0]
    check("1i ideal, Temperaturfläche an der Fugenkante (Seite von B): Rechnung läuft, Bilanz < 1 %, Fugenstrom = "
          "zugeführt (Bilanz von A)", np.all(np.isfinite(fi["nodal_temperature"])) and fi["waermebilanz"]["abweichung_prozent"] < 1.0
          and fu_i["methode"] == "Bilanz" and rel(fu_i["watt"], fi["waermebilanz"]["zugefuehrt_w"]) < 1e-9,
          f"Bilanz {fi['waermebilanz']['abweichung_prozent']:.3g} %, Fuge {fu_i['watt']:.4f} W (∫q·n dA {fu_i['watt_fluss']:.4f} W)")
except Exception as e:                                                                         # noqa: BLE001
    check("1i ideal + Temperaturfläche an der Fugenkante: Rechnung läuft", False, repr(e)[:300])
# 1j Gruppe mit zwei Fugen (A ↔ B, A ↔ C): Strom je Fuge aus der Bilanz der Seite mit einer Fuge (B bzw. C)
Xa, Ta, Fa = quader_tet10(0.0, 50.0, n=(5, 2, 2))
Xb, Tb, Fb = quader_tet10(50.0, 50.0, n=(7, 3, 3))
Xc, Tc, Fc = quader_tet10(-50.0, 50.0, n=(6, 2, 2))
fl3 = dict(Fa)
fl3.update({k + 6: v + len(Xa) for k, v in Fb.items()})
fl3.update({k + 12: v + len(Xa) + len(Xb) for k, v in Fc.items()})
netz3 = I.Netz(knoten=np.vstack([Xa, Xb, Xc]), tets=np.vstack([Ta, Tb + len(Xa), Tc + len(Xa) + len(Xb)]),
               tet_teil=np.concatenate([np.zeros(len(Ta), np.int64), np.ones(len(Tb), np.int64), np.full(len(Tc), 2, np.int64)]),
               flaechen_tri=fl3)
a3 = A.Auftrag(name="tm3", waerme_luft=LUFT_AUS, bauteile=[A.Bauteil(0, "A", STAHL), A.Bauteil(1, "B", STAHL), A.Bauteil(2, "C", STAHL)],
               flaechen=[A.Flaeche(k, k // 6, f"PLANE_{k}", [], 0.0, "PLANE") for k in range(18)],
               waerme=[rb("temp_flaeche", 2, 100.0), rb("temp_flaeche", 7, 0.0), rb("temp_flaeche", 12, 0.0)],
               kontakte=[A.Kontaktpaar(0, 1, "frictionless", h_c=0.5)], waerme_paare=[A.Kontaktpaar(0, 2, "thermal", h_c=0.5)])
f3, _ = lauf(a3, netz3)
fz = f3["waermebilanz"].get("fugen") or []
zl = {z["flaechen"][0]: z["watt"] for z in f3["waermebilanz"]["zeilen"]}
check("1j zwei Fugen an A: je Fuge Strom = Abfuhr der Gegenseite (B bzw. C), Summe = Zufuhr an A, Bilanz < 1 %",
      len(fz) == 2 and all(f_["methode"] == "Bilanz" for f_ in fz) and rel(fz[0]["watt"], -zl[7]) < 1e-9
      and rel(fz[1]["watt"], -zl[12]) < 1e-9 and rel(fz[0]["watt"] + fz[1]["watt"], zl[2]) < 0.01
      and f3["waermebilanz"]["abweichung_prozent"] < 1.0,
      [(f_["anzeige"], round(f_["watt"], 4), round(f_["watt_fluss"], 4)) for f_ in fz])

if "--nur1" in sys.argv:
    print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
    print("ALLE PASS" if ok else "FEHLER")
    sys.exit(0 if ok else 1)

# ---------------------------------------------------------------------------------------------- 2) Oberfläche
print("== 2 Oberfläche wie im GUI: Kontaktdialog, Speichern/Laden, Rückgängig, Exact rechnen, Rapid-Hinweis", flush=True)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QLabel, QLineEdit, QMessageBox,  # noqa: E402
                               QPushButton)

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
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
import src.fenster.bauteile as B                                                              # noqa: E402
from src.bc_arten import Art                                                                  # noqa: E402
from src.geometry.importer import face_to_polydata                                            # noqa: E402
from build123d import Box, Compound, Pos, export_step                                         # noqa: E402

B.QMessageBox.warning = staticmethod(lambda parent, title, text, *a, **k: meldungen.append(("warning", title, text)))
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILDER, exist_ok=True)


def pump(n=5):
    for _ in range(n):
        app.processEvents()


def warte(bed, t_max=600):
    t = time.time()
    while not bed() and time.time() - t < t_max:
        app.processEvents()
        time.sleep(0.05)
    return bed()


def ent(f, i):
    return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": i}


def feld_bild(name):
    """Eigenschaftsfeld (Kontaktdialog) als Bild – die 3D-Ansicht zeigt den Dialog nicht."""
    try:
        w.prop_layout.parentWidget().grab().save(os.path.join(BILDER, name))
    except Exception as e:                                                                    # noqa: BLE001
        print("Bild nicht möglich:", e)


def bild(w_, name):
    try:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from foto_hilfe import foto
        foto(w_, os.path.join(BILDER, name))
    except Exception as e:                                                                    # noqa: BLE001
        print("Bild nicht möglich:", e)


step = os.path.join(work, "zwei_bloecke.step")
export_step(Compound(children=[Pos(25, 0, 0) * Box(50, 10, 10), Pos(75, 0, 0) * Box(50, 10, 10)]), step)
w = M.MainWindow()
w.luft_setzen(aktiv=False)   # TW1
w.resize(1500, 900)
w.show()
pump()
w.on_import_cad(step)
pump()
check("Baugruppe: zwei Bauteile", len(w.cad_parts) == 2, len(w.cad_parts))
ia = min(range(2), key=lambda i: w.cad_parts[i]["shape"].center().X)
ib = 1 - ia
for i in range(2):
    w.part_materials[i] = dict(w._part_material(i), lam=50.0, alpha=1.2e-5)
fa_ = w.cad_parts[ia]["shape"].faces()
fb_ = w.cad_parts[ib]["shape"].faces()
f_a0 = min(fa_, key=lambda f: f.center().X)                       # x = 0 (Bauteil A außen)
f_a1 = max(fa_, key=lambda f: f.center().X)                       # x = 50 (A, Fuge)
f_b0 = min(fb_, key=lambda f: f.center().X)                       # x = 50 (B, Fuge)
f_b1 = max(fb_, key=lambda f: f.center().X)                       # x = 100 (B außen)
w.set_modus("praezise")
pump()
# Paar über die Flächenwahl anlegen (erst A, dann B mit Strg) – wie im GUI
w.contacts.clear()
w._refresh_contact_items()
w.selected_faces = [ent(f_a1, ia), ent(f_b0, ib)]
w.on_add_contact()
pump()
check("Kontakt mit den gewählten Stirnflächen angelegt (Verbund)", len(w.contacts) == 1 and w.contacts[0]["type"] == "bonded"
      and len(w.contacts[0].get("faces_a", [])) == 1, w.contacts)
c = w.contacts[0]


def kontakt_feld(art=None):
    """Eigenschaftsfeld des Kontakts öffnen → (Art-Auswahl, „Überträgt Wärme“, h_c-Feld, Anwenden, Texte)."""
    w.setup_tree.clearSelection()
    row = next(r for r in range(w.setup_model.rowCount()) if w.setup_model.item(r).data() == "contact_0")
    w.setup_tree.setCurrentIndex(w.setup_model.index(row, 0))
    pump()
    from PySide6.QtCore import QEvent
    app.sendPostedEvents(None, QEvent.DeferredDelete)              # altes Eigenschaftsfeld wirklich entfernen
    pump()
    feld = w.prop_layout.parentWidget()
    erw = next(iter(reversed([x for x in feld.findChildren(QPushButton, "kontakt_erweitert") if x.isVisible()])), None)      # TN1 (RG-04): seit SL1 stehen Wärmeübergang und Kontaktflächen unter „Erweitert ▸“
    if erw is not None and not erw.isChecked():
        erw.setChecked(True)
        pump()
    if art is not None:                                           # TN1: Art im Feld wählen, bevor die Felder gelesen werden
        cb_ = [x for x in feld.findChildren(QComboBox) if x.isVisible() and x.count() >= 5 and "Verbund" in x.itemText(0)][-1]
        cb_.setCurrentIndex([cb_.itemText(i) for i in range(cb_.count())].index(art))
        pump()
    combo = [x for x in feld.findChildren(QComboBox) if x.isVisible() and x.count() >= 5 and "Verbund" in x.itemText(0)]
    chk = [x for x in feld.findChildren(QCheckBox) if x.isVisible() and x.text() == "Überträgt Wärme"]
    hc = [x for x in feld.findChildren(QLineEdit) if x.isVisible() and x.placeholderText() == "leer = ideal"]
    knopf = [x for x in feld.findChildren(QPushButton) if x.isVisible() and x.text() == "Anwenden"]
    texte = [x.text() for x in feld.findChildren(QLabel) if x.isVisible()]
    if len(combo) > 1 or len(chk) > 1 or len(hc) > 1:
        print(f"INFO mehrere Eigenschaftsfelder sichtbar: {len(combo)}/{len(chk)}/{len(hc)}", flush=True)
    return (combo[-1] if combo else None, chk[-1] if chk else None, hc[-1] if hc else None, knopf[-1] if knopf else None, texte)


def baumtext():
    return [w.setup_model.item(r).text() for r in range(w.setup_model.rowCount())
            if str(w.setup_model.item(r).data()).startswith("contact_")]


# TN1 (RG-04, gewollt seit SL1): Wärmefelder erscheinen nur, wenn das Projekt Wärme nutzt und die Art nicht „Verbund“ ist;
# dieser Test behandelt Wärme, also gilt das Projekt hier als wärmenutzend (nur die Anzeige, nichts wird gerechnet).
w._projekt_nutzt_waerme = lambda: True
combo, chk, hc, anw, texte = kontakt_feld("Nur Wärme (keine mechanische Wirkung)")
check("Dialog: Art „Nur Wärme (keine mechanische Wirkung)“ wählbar, „Überträgt Wärme“, Feld h_c (W/(m²·K)) mit Richtwerten",
      combo is not None and chk is not None and hc is not None and anw is not None
      and "Nur Wärme (keine mechanische Wirkung)" in [combo.itemText(i) for i in range(combo.count())]
      and any("h_c (W/(m²·K))" in t for t in texte)
      and any("Wärmeübergang h_c" in t and "2 000–10 000" in t and "Luftspalt" in t for t in texte),
      [t for t in texte if "Wärme" in t][:3])
combo, chk, hc, anw, texte = kontakt_feld()
feld_bild("TM3_kontaktdialog_verbund_nachher.png")
check("Dialog Verbund: keine Wärmefelder (Verbund leitet ideal, nichts einzustellen), Art-Auswahl und Anwenden da",
      combo is not None and anw is not None and chk is None and hc is None
      and combo.currentText().startswith("Verbund"), (combo and combo.currentText(), chk, hc))
combo, chk, hc, anw, texte = kontakt_feld("Reibungsfrei (Abheben möglich)")
# Kontakt reibungsfrei, h_c 500
w.ru_verlauf()
n_ru = len(w._ru_undo)
check("Reibungsfrei: „Überträgt Wärme“ bedienbar, h_c bedienbar", chk.isEnabled() and chk.isChecked() and hc.isEnabled(), "")
hc.setText("500")
anw.click()
pump()
check("Anwenden: Art reibungsfrei, h_c intern 0,5 mW/(mm²·K), „waerme“ nicht gespeichert (Standard an)",
      c["type"] == "frictionless" and abs(c.get("h_c", 0) - 0.5) < 1e-12 and "waerme" not in c, c)
check("Baum: „Kontakt: … – Reibungsfrei (Abheben möglich), h_c 500 W/(m²·K)“",
      any("Reibungsfrei" in t and "h_c 500 W/(m²·K)" in t for t in baumtext()), baumtext())
check("Rückgängig gebucht (Kontakt geändert)", len(w._ru_undo) > n_ru, f"{n_ru} → {len(w._ru_undo)}")
# ungültiger Wert
combo, chk, hc, anw, _ = kontakt_feld()
n_m = len(meldungen)
hc.setText("abc")
anw.click()
pump()
check("h_c „abc“: Meldung mit Richtwerten, Kontakt unverändert", len(meldungen) > n_m and "Richtwerte" in meldungen[-1][2]
      and abs(c.get("h_c", 0) - 0.5) < 1e-12, meldungen[-1:])
hc.setText("-5")
anw.click()
check("h_c −5: abgelehnt", abs(c.get("h_c", 0) - 0.5) < 1e-12, "")
# „Überträgt Wärme“ aus
combo, chk, hc, anw, _ = kontakt_feld()
chk.setChecked(False)
pump()
check("„Überträgt Wärme“ aus: h_c gesperrt", not hc.isEnabled(), "")
anw.click()
check("Anwenden: waerme = False, Baum „ohne Wärme“", c.get("waerme") is False and any("ohne Wärme" in t for t in baumtext()),
      baumtext())
w.ru_rueckgaengig()
pump()
c = w.contacts[0]
check("Rückgängig: wieder „überträgt Wärme“ (h_c 500)", "waerme" not in c and abs(c.get("h_c", 0) - 0.5) < 1e-12, c)
# Art „Nur Wärme“
combo, chk, hc, anw, _ = kontakt_feld()
combo.setCurrentIndex([combo.itemText(i) for i in range(combo.count())].index("Nur Wärme (keine mechanische Wirkung)"))
pump()
check("Nur Wärme: „Überträgt Wärme“ an und gesperrt, h_c bedienbar, μ/„Berührung bis“ gesperrt",
      chk.isChecked() and not chk.isEnabled() and hc.isEnabled(), "")
anw.click()
pump()
c = w.contacts[0]
check("Anwenden: Art thermal, h_c 500 bleibt, Baum „Wärmeübergang: … – nur Wärme, h_c = 500 W/(m²·K)“",
      c["type"] == "thermal" and abs(c.get("h_c", 0) - 0.5) < 1e-12
      and any(t.startswith("Wärmeübergang:") and "nur Wärme, h_c = 500 W/(m²·K)" in t for t in baumtext()), baumtext())
combo, chk, hc, anw, texte = kontakt_feld()
check("Nur Wärme: Flächentext „Die Wärme fließt nur über diese Flächen“", any("Wärme fließt nur über diese Flächen" in t
                                                                               for t in texte), "")
feld_bild("TM3_kontaktdialog_nur_waerme.png")
# Auftrag: Mechanik sieht das Paar nicht
from src.praezise.geometrie import auftrag_aus_daten                                          # noqa: E402
a_, _ = auftrag_aus_daten(w._collect_project_data(step), tempfile.mkdtemp())
check("Auftrag: Paar „nur Wärme“ in waerme_paare mit gewählten Flächen, nicht in kontakte (Mechanik)",
      not a_.kontakte and len(a_.waerme_paare) == 1 and a_.waerme_paare[0].kontaktflaechen_a
      and a_.waerme_paare[0].kontaktflaechen_b and abs(a_.waerme_paare[0].h_c - 0.5) < 1e-12, a_.waerme_paare)
teil_von = {f.nummer: f.bauteil for f in a_.flaechen}
kp = a_.waerme_paare[0] if a_.waerme_paare else None
check("Auftrag: deckungsgleiche Stirnflächen (gleicher Hash) je Seite dem eigenen Bauteil zugeordnet",
      kp is not None and {teil_von[n] for n in kp.kontaktflaechen_a} == {kp.bauteil_a}
      and {teil_von[n] for n in kp.kontaktflaechen_b} == {kp.bauteil_b} and not a_.pruefen(),
      kp and f"A {kp.kontaktflaechen_a}, B {kp.kontaktflaechen_b}")
check("Exact-Voranschlag: „nur Wärme“ macht die Rechnung nicht nichtlinear", not w._praezise_nichtlinear(), "")

# Speichern / Laden
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(work, "p", "p.json"), ""))
os.makedirs(os.path.join(work, "p"), exist_ok=True)
QMessageBox.clickedButton = lambda self: [b for b in self.buttons() if b.text().startswith("Nur")][0] if self.buttons() else None
w.on_save_project()
gespeichert = os.path.join(work, "p", "p", "p.json")
if not os.path.exists(gespeichert):
    gespeichert = os.path.join(work, "p", "p.json")
w2 = M.MainWindow()
w2.luft_setzen(aktiv=False)   # TW1
w2.load_project_file(gespeichert)
pump()
c2 = w2.contacts[0] if w2.contacts else {}
check("Speichern/Laden: Paar „nur Wärme“ mit h_c und Flächen", c2.get("type") == "thermal" and abs(c2.get("h_c", 0) - 0.5) < 1e-12
      and c2.get("faces_a") == c.get("faces_a"), c2)
w2.close()

# Exact rechnen: A x=0 100 °C, B x=100 0 °C, Paar „nur Wärme“ h_c 500 → Fuge 75/25 °C
w.waerme_anlegen(Art.TEMP_FLAECHE, 100.0, faces=[ent(f_a0, ia)])
w.waerme_anlegen(Art.TEMP_FLAECHE, 0.0, faces=[ent(f_b1, ib)])
pp = w._pruefpunkte()
check("Prüfliste: keine Fehler (B über die Fuge verbunden)", not any(p.stufe == "fehler" for p in pp), [p.text[:60] for p in pp])
w.praezise_einst.update(feinheit="Mittel", stufe=3, aus_voxel=False)


def exact_rechnen(name):
    t0_ = time.perf_counter()
    w.on_solve_praezise()
    fertig_ = warte(lambda: not w._praezise_laeuft)
    pe_ = w.praezise_ergebnis
    dt = time.perf_counter() - t0_
    if not (fertig_ and pe_ is not None):
        check(f"{name}: Exact-Rechnung fertig", False, meldungen[-1:])
        return None, dt
    return pe_, dt


pe, dt = exact_rechnen("nur Wärme")
if pe is not None:
    pf = pe.lastfall().felder
    fu = (pf["waermebilanz"].get("fugen") or [None])[0]
    check("Exact (Gmsh-Netz), Paar „nur Wärme“ h_c 500: Fuge 75/25 °C, Sprung 50 K, 2,5 W (±1 %), Bilanz < 1 %",
          fu is not None and rel(fu["t_a"], 75.0) < 0.01 and rel(fu["t_b"], 25.0) < 0.01 and rel(fu["sprung_k"], 50.0) < 0.01
          and rel(abs(fu["watt"]), SOLL_Q) < 0.01 and pf["waermebilanz"]["abweichung_prozent"] < 1.0,
          fu and f"{fu['t_a']:.3f}/{fu['t_b']:.3f} °C, Sprung {fu['sprung_k']:.3f} K, {fu['watt']:.4f} W, {dt:.1f} s, "
                 f"{len(pe.netz.tets)} Tet10")
    baum = []
    for r in range(w.eval_model.rowCount()):
        it = w.eval_model.item(r)
        baum += [it.text()] + ["  " + it.child(j).text() for j in range(it.rowCount())]
    # WB1 (N77): Richtung und Temperaturen mit den Bauteilnamen statt „A → B“ / „T_A“
    check("Ergebnisbaum: Wärmebilanz mit Zeile „Fuge …“ (Wärmestrom, Richtung und T mit Bauteilnamen, Sprung)",
          any("Fuge" in t and "Sprung" in t and "W (Bauteil_1 → Bauteil_2)" in t and "T Bauteil_1" in t for t in baum),
          [t for t in baum if "Fuge" in t][:2])
    check("Nur Wärme: keine Mechanik (keine Kontaktkarte in der Mechanik, Verschiebung 0)", pf.get("nur_waerme")
          and not np.any(pf["displacements"]), "")
    w.result_combo.setCurrentText("Temperatur (°C)")
    pump()
    w.plotter.camera_position = [(50, -160, 80), (50, 0, 0), (0, 0, 1)]
    bild(w, "TM3_fugensprung.png")
# Kontakt reibungsfrei ideal (h_c leer): Fuge ≈ 50 °C
c["type"] = "frictionless"
c.pop("h_c", None)
w._refresh_contact_items()
w._mark_results_stale("Kontakt geändert")
pe, dt = exact_rechnen("ideal")
if pe is not None:
    fu = (pe.lastfall().felder["waermebilanz"].get("fugen") or [None])[0]
    check("Exact, Kontakt reibungsfrei mit Wärme ideal (*TIE): Fuge ≈ 50 °C (±0,5 K), 5 W (±1 %)",
          fu is not None and abs(fu["t_a"] - 50.0) < 0.5 and abs(fu["t_b"] - 50.0) < 0.5 and rel(abs(fu["watt"]), 5.0) < 0.01,
          fu and f"{fu['t_a']:.3f}/{fu['t_b']:.3f} °C, {fu['watt']:.4f} W, {dt:.1f} s")

# Rapid: Paar „nur Wärme“ – Mechanik sieht es nicht, Hinweis „wirkt in Rapid noch nicht“
c["type"] = "thermal"
c["h_c"] = 0.5
w._refresh_contact_items()
w.set_modus("schnell")
pump()
w.res_spinbox.setValue(40)
t0 = time.perf_counter()
w.on_solve()
pump()
res = w.computed_results or {}
titel = [str(x.get("title", "")) for x in (w.result_warnings or [])]
# seit TR2 (v5.3.29) rechnet Rapid die Paare „nur Wärme“: Fuge wie Exact (Doku 60 V3: 75/25 °C, 2,5 W)
fz = ((res.get("waermebilanz") or {}).get("fugen") or [None])[0]
check("Rapid mit Paar „nur Wärme“ (TR2): Wärme fließt, Fuge 75/25 °C und 2,5 W (±1 %), kein Hinweis „wirkt noch nicht“",
      "nodal_temperature" in res and fz is not None and rel(fz["t_a"], 75.0) < 0.01 and rel(fz["t_b"], 25.0) < 0.01
      and rel(abs(fz["watt"]), 2.5) < 0.01 and not any("nur Wärme" in t and "Rapid" in t for t in titel),
      f"{time.perf_counter() - t0:.1f} s, {fz and (round(fz['t_a'], 3), round(fz['t_b'], 3), round(fz['watt'], 4))}, {titel}")

check("keine Ausnahme in der Oberfläche (Qt-Slots)", not ausnahmen, ausnahmen[:2])
print(f"\nDauer {time.perf_counter() - T_START:.0f} s")
print("ALLE PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
