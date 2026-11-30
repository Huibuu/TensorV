# testart: cpu
"""WD1 (v5.1.0): Werkstoffdaten – Kennlinien, Kunststoffe, Elastomere, Kurvenanpassung (Doku 52).
Aufruf: venv\\Scripts\\python.exe tests\\test_werkstoffe.py      (CPU, keine Rechnung)

  1. Bibliothek: Kategorien, Kunststoffe mit Kennlinie (geprüft, mit Quelle), PA trocken/konditioniert, PA66-GF30 linear
     mit Hinweis, Elastomere (Shore A → E nach Gent, C10 = E/6, D1, Drucker-stabil).
  2. Umrechnung technisch ↔ wahr, Streckkurve (geht durch den Streckpunkt, Anfangssteigung E), bilinear, Prüfung der
     Kennlinie (monoton, erste Zeile, Anfangssteigung = E).
  3. Datensätze je Temperatur: Interpolation, außerhalb, Zustand.
  4. Kurvenanpassung an synthetische Daten trifft die Parameter ±1 % (Neo-Hooke, Mooney-Rivlin, Yeoh, Ogden N = 1/2),
     Güte, Drucker-Prüfung erkennt instabile Parameter, CSV mit Dezimalkomma und Prozent.
  5. Rundweg JSON: eigene Bibliothek, Projekt-Dict, alte Projekte unverändert.
  6. Exact-Modus: Werkstoff → *PLASTIC bzw. *HYPERELASTIC (nur lesen, src/praezise unverändert).
  7. Dialog: Werkstoffverhalten (Zustand, Kennlinie, Anpassen) und Materialdialog des Hauptfensters (Knopf, Übernahme);
     Bilder tests/screenshots/wd1_*.png.
"""
import json
import os
import shutil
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

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


work = tempfile.mkdtemp(prefix="fem_wd1_")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "werkstoffe_eigene.json")
from src import materials as MT                                         # noqa: E402
from src import werkstoff_anpassung as WA                               # noqa: E402

# --------------------------------------------------------------------------------------------- 1. Bibliothek
db = MT.bibliothek()
check("Bibliothek: Kategorien Metalle, Kunststoffe, Elastomere", set(db) == {"Metalle", "Kunststoffe", "Elastomere"}, list(db))
mit_kl = {n: m for n, m in db["Kunststoffe"].items() if MT.verhalten(m) == "elastisch_plastisch"}
check("Kunststoffe mit Kennlinie: 8 (ABS, PC, POM, PA6, PA66, PEEK, PP, PE-HD)", len(mit_kl) == 8, sorted(mit_kl))
for n, m in mit_kl.items():
    bef = MT.kennlinie_pruefen(m.get("kennlinie"), m["E"])
    quellen = all(d.get("quelle") for d in m["temperatur_daten"])
    check(f"{n}: Kennlinie geprüft, Datensätze mit Quelle, Fließbeginn < σ_Y", not bef and quellen and
          m["kennlinie"][0][0] < min(d["sigma_y"] for d in m["temperatur_daten"]), bef)
pa6 = db["Kunststoffe"]["PA6 (Polyamid 6)"]
check("PA6: Zustände trocken und konditioniert", MT.temperaturen(pa6)[1] == ["trocken", "konditioniert"], MT.temperaturen(pa6))
gf = db["Kunststoffe"]["PA66-GF30 (Polyamid 66, 30 % Glasfaser)"]
check("PA66-GF30: linear-isotrop mit Hinweis auf Faserrichtung", MT.verhalten(gf) == "linear" and "orthotrop" in gf["hinweis"])
check("Kunststoffe ohne Datensatz bleiben linear (PET, PTFE, PVC, PMMA, Epoxid)",
      all(MT.verhalten(db["Kunststoffe"][n]) == "linear" for n in ("PET (Polyethylenterephthalat)", "PTFE (Teflon)",
          "PVC (Polyvinylchlorid, hart)", "Acryl (PMMA)", "Epoxidharz")))
check("Bibliothek: Baustahl unverändert linear", MT.verhalten(db["Metalle"]["Baustahl (S235JR)"]) == "linear"
      and "kennlinie" not in db["Metalle"]["Baustahl (S235JR)"])
check("Elastomere: 5 (NR, EPDM, NBR, FKM, VMQ)", len(db["Elastomere"]) == 5, list(db["Elastomere"]))
for n, m in db["Elastomere"].items():
    E_g = WA.e_aus_shore_a(m["shore_a"])
    p = m["hyper_parameter"]
    st = WA.drucker_pruefen(m["hyper_modell"], p)
    check(f"{n}: Shore A {m['shore_a']:g} → E {E_g:.3f} MPa (Gent), C10 = E/6, D1 = 2/2000, stabil, Quelle",
          abs(m["E"] / E_g - 1) < 1e-4 and abs(p["C10"] / (E_g / 6) - 1) < 1e-4 and p["D1"] == 0.001 and st["stabil"]
          and "Gent" in m["quelle"] and m["nu"] < 0.5, (m["E"], p))
check("Gent: Shore A 50 → 2,46 MPa (Literaturwert ≈ 2,5)", abs(WA.e_aus_shore_a(50) - 2.456) < 0.01, WA.e_aus_shore_a(50))

# --------------------------------------------------------------------------------------------- 2. Umrechnung, Prüfung
ew, sw = MT.technisch_zu_wahr([0.1], [100.0])
check("technisch → wahr: ε = 0,1, σ = 100 → ln 1,1, 110", abs(ew[0] - np.log(1.1)) < 1e-15 and abs(sw[0] - 110.0) < 1e-12)
e = np.linspace(0, 0.5, 11)
s = 50 + 100 * e
e2, s2 = MT.wahr_zu_technisch(*MT.technisch_zu_wahr(e, s))
check("Rundweg technisch → wahr → technisch", np.allclose(e2, e, atol=1e-14) and np.allclose(s2, s, atol=1e-12))
for E, sy, ey in ((3000.0, 80.0, 0.045), (1000.0, 40.0, 0.20), (2200.0, 45.0, 0.025)):
    et, st_ = MT.streckkurve_technisch(E, sy, ey)
    anf = (st_[1] - st_[0]) / (et[1] - et[0])
    check(f"Streckkurve E {E:g}, σ_Y {sy:g}, ε_Y {ey:g}: durch den Streckpunkt, Anfangssteigung E ±1 %, monoton",
          abs(et[-1] - ey) < 1e-12 and abs(st_[-1] - sy) < 1e-9 and abs(anf / E - 1) < 0.01 and np.all(np.diff(st_) > 0),
          f"Anfang {anf:.1f}")
    check(f"Streckkurve: Prüfung Anfangssteigung = E besteht (E {E:g})", not MT.kennlinie_pruefen(None, E, (et, st_)))
k = MT.kennlinie_aus_streckpunkt(3000.0, 80.0, 0.045)
check("Kennlinie aus Streckpunkt: wahre Spannung am Streckpunkt σ_Y·(1+ε_Y), ideal-plastisch bis ε_pl 0,5",
      abs(k[-1][0] - 80.0 * 1.045) < 1e-3 and k[-1][1] == 0.5 and k[-2][0] == k[-1][0], k[-2:])
kb = MT.kennlinie_bilinear(210000.0, 235.0, 360.0, 0.26)
check("Bilinear S235 (Re 235, Rm 360, A 26 %): Fließbeginn wahr 235·(1+Re/E), geprüft",
      abs(kb[0][0] - 235.0 * (1 + 235.0 / 210000.0)) < 1e-9 and kb[0][1] == 0.0 and not MT.kennlinie_pruefen(kb, 210000.0),
      kb[:2])
check("Bilinear: letzter Punkt wahr Rm·(1+A)", abs(kb[-1][0] - 360.0 * 1.26) < 1e-9)
check("Prüfung: fallende Spannung erkannt", any("fällt" in b for b in MT.kennlinie_pruefen([[100, 0], [90, 0.1]], 1000)))
check("Prüfung: erste Zeile ε_pl ≠ 0 erkannt", any("erste Zeile" in b for b in MT.kennlinie_pruefen([[100, 0.01], [110, 0.1]])))
check("Prüfung: ε_pl nicht steigend erkannt", any("streng" in b for b in MT.kennlinie_pruefen([[100, 0], [110, 0]])))
check("Prüfung: Anfangssteigung 10 % neben E erkannt",
      any("Anfangssteigung" in b for b in MT.kennlinie_pruefen(None, 3000.0, ([0, 0.001, 0.002, 0.003, 0.02],
                                                                             [0, 3.3, 6.6, 9.9, 40]))))
try:
    MT.eigenen_speichern("Kaputt", {"E": 1000, "nu": 0.3, "rho": 1, "verhalten": "elastisch_plastisch",
                                    "kennlinie": [[50, 0], [40, 0.1]]})
    check("Eigener Werkstoff mit fallender Kennlinie wird abgelehnt", False)
except ValueError as e_:
    check("Eigener Werkstoff mit fallender Kennlinie wird abgelehnt", "fällt" in str(e_), e_)

# --------------------------------------------------------------------------------------------- 3. Datensätze
syn = {"E": 2000.0, "nu": 0.4, "verhalten": "elastisch_plastisch", "temperatur_daten": [
    {"T": 23, "E": 2000, "nu": 0.38, "kennlinie": [[50, 0], [60, 0.1]], "zustand": "trocken"},
    {"T": 80, "E": 800, "nu": 0.42, "kennlinie": [[20, 0], [30, 0.2]], "zustand": "trocken"},
    {"T": 23, "E": 900, "nu": 0.4, "kennlinie": [[30, 0], [35, 0.1]], "zustand": "konditioniert"}]}
syn = {**syn, **MT._nl_bereinigt(syn, 2000.0)}
d = MT.datensatz(syn, 51.5, "trocken")
check("Interpolation 51,5 °C: E, ν linear zwischen 23 und 80 °C", abs(d["E"] - 1400.0) < 1e-9 and abs(d["nu"] - 0.40) < 1e-12, d)
check("Interpolation: Kennlinie auf gemeinsamem Raster gemittelt (ε_pl 0 → 35, 0,1 → 42,5)",
      d["kennlinie"][0] == [35.0, 0.0] and any(abs(z[1] - 0.1) < 1e-12 and abs(z[0] - 42.5) < 1e-9 for z in d["kennlinie"]),
      d["kennlinie"])
d = MT.datensatz(syn, 120, "trocken")
check("Außerhalb (120 °C): nächster Datensatz, gekennzeichnet", d["ausserhalb"] and d["E"] == 800.0)
d = MT.datensatz(syn, 23, "konditioniert")
check("Zustand konditioniert: eigener Datensatz", d["E"] == 900.0 and d["kennlinie"][0][0] == 30.0)
m2 = MT.datensatz_anwenden(syn, 80, "trocken")
check("Datensatz anwenden: E, ν, Kennlinie und Auswahl im Werkstoff", m2["E"] == 800.0 and m2["kennlinie"][0][0] == 20.0
      and m2["temperatur"] == 80.0 and m2["zustand"] == "trocken" and syn["E"] == 2000.0)
check("Ohne T: 23 °C", MT.datensatz(syn)["T"] == 23.0)

# --------------------------------------------------------------------------------------------- 4. Kurvenanpassung
FAELLE = [("neo_hooke", {"C10": 0.5}), ("mooney_rivlin", {"C10": 0.4, "C01": 0.1}),
          ("yeoh", {"C10": 0.5, "C20": -0.02, "C30": 0.002}), ("ogden", {"MU1": 0.6, "ALPHA1": 2.5}),
          ("ogden", {"MU1": 0.55, "ALPHA1": 1.8, "MU2": 0.01, "ALPHA2": 6.0})]
BEREICH = {"einachsig": 3.0, "zweiachsig": 1.5, "eben": 2.0}
for modell, p in FAELLE:
    n = WA.ogden_n(p) if modell == "ogden" else 1
    versuche = {a: WA.synthetisch(modell, p, a, eps_max=BEREICH[a]) for a in WA.ARTEN}
    r = WA.anpassen(modell, versuche, n=n)
    abw = {k: r["parameter"][k] / p[k] - 1 for k in p}
    check(f"Anpassung {modell}{'-' + str(n) if modell == 'ogden' else ''}: Parameter ±1 %",
          all(abs(x) < 0.01 for x in abw.values()), {k: f"{100 * x:+.2e} %" for k, x in abw.items()})
    check(f"  Güte R² > 0,9999 je Versuchsart, D1 = 2/K, stabil",
          all(g["r2"] > 0.9999 for g in r["guete"].values()) and abs(r["parameter"]["D1"] - 0.001) < 1e-15
          and r["stabilitaet"]["stabil"], {a: round(g["r2"], 6) for a, g in r["guete"].items()})
rng = np.random.default_rng(1)
eps_, P_ = WA.synthetisch("mooney_rivlin", {"C10": 0.4, "C01": 0.1}, "einachsig", eps_max=2.0, n=40)
r = WA.anpassen("mooney_rivlin", {"einachsig": (eps_, P_ * (1 + 0.002 * rng.standard_normal(len(P_))))})
check("Anpassung mit 0,2 % Rauschen (nur einachsig): Mooney-Rivlin μ0 ±1 %",
      abs(r["mu0"] / 1.0 - 1) < 0.01, r["parameter"])
st = WA.drucker_pruefen("mooney_rivlin", {"C10": -0.1, "C01": 0.5})
check("Drucker: Mooney-Rivlin C10 < 0 instabil erkannt", not st["stabil"] and st["instabil"], WA.stabilitaet_text(st))
st = WA.drucker_pruefen("yeoh", {"C10": 0.5, "C20": -0.3, "C30": 0.0})
check("Drucker: Yeoh mit stark negativem C20 instabil erkannt", not st["stabil"], WA.stabilitaet_text(st))
check("Anfangsschubmodul: NH 2·C10, MR 2·(C10+C01), Ogden Σμ",
      WA.anfangs_schubmodul("neo_hooke", {"C10": 0.5}) == 1.0 and WA.anfangs_schubmodul("mooney_rivlin", {"C10": 0.4, "C01": 0.1}) == 1.0
      and abs(WA.anfangs_schubmodul("ogden", FAELLE[4][1]) - 0.56) < 1e-12)
for a in WA.ARTEN:                                                    # kleine Dehnung: P ≈ E·ε bzw. 4μ ε / 8μ ε / 4μ ε
    P = WA.nennspannung("ogden", {"MU1": 1.0, "ALPHA1": 2.0}, a, [1e-6])[0] / 1e-6
    soll = {"einachsig": 3.0, "zweiachsig": 6.0, "eben": 4.0}[a]
    check(f"Analytisch kleine Dehnung {a}: Steigung {soll:g}·μ (Ogden α = 2 = Neo-Hooke)", abs(P / soll - 1) < 1e-4, P)
P_nh = WA.nennspannung("neo_hooke", {"C10": 0.5}, "einachsig", [1.0])[0]
check("Neo-Hooke einachsig λ = 2: P = 2·C10·(λ − λ⁻²) = 1,75", abs(P_nh - 1.75) < 1e-12, P_nh)
csv_text = "Dehnung (%);Spannung (MPa)\n0;0\n10;0,52\n50,0;1,9\n100;3,1\n"
e_c, s_c = WA.csv_lesen(csv_text)
check("CSV: Kopfzeile, Semikolon, Dezimalkomma, Prozent → Anteil", np.allclose(e_c, [0, 0.1, 0.5, 1.0])
      and np.allclose(s_c, [0, 0.52, 1.9, 3.1]), (e_c, s_c))
e_c, s_c = WA.csv_lesen("0.0,0.0\n0.2,1.0\n0.4,1.8\n")
check("CSV: Komma als Trenner, Punkt als Dezimalzeichen", np.allclose(e_c, [0, 0.2, 0.4]) and np.allclose(s_c, [0, 1, 1.8]))


def csv_text(e, s, kopf="Dehnung;Spannung"):
    return kopf + "\n" + "\n".join(f"{float(a)!r};{float(b)!r}".replace(".", ",") for a, b in zip(e, s)) + "\n"


# Zugversuch technisch (PA6 bis zum Streckpunkt + Verfestigung) und dieselbe Kurve wahr: beide Wege → gleiche Kennlinie
e_t, s_t = MT.streckkurve_technisch(3000.0, 80.0, 0.045)
e_t, s_t = np.concatenate([e_t, [0.08, 0.15, 0.3]]), np.concatenate([s_t, [82.0, 86.0, 92.0]])
e_w, s_w = MT.technisch_zu_wahr(e_t, s_t)
r_t = WA.kurve_lesen(csv_text(e_t, s_t), "technisch")
r_w = WA.kurve_lesen(csv_text(e_w, s_w), "wahr")
check("Einlesen wahr: intern in technische Werte umgerechnet (Rundweg ≤ 1e-12)",
      np.allclose(r_w["eps"], e_t, rtol=0, atol=1e-12) and np.allclose(r_w["sig"], s_t, rtol=1e-12),
      float(np.max(np.abs(r_w["sig"] - s_t))))
k_t = MT.kennlinie_aus_technisch(r_t["eps"], r_t["sig"], 3000.0)
k_w = MT.kennlinie_aus_technisch(r_w["eps"], r_w["sig"], 3000.0)
check("Einlesen technisch oder wahr → dieselbe Kennlinie (wahre Spannung, plastische Dehnung)",
      len(k_t) == len(k_w) and np.allclose(k_t, k_w, rtol=1e-10, atol=1e-12), (k_t[-1], k_w[-1]))
r_x = WA.kurve_lesen(csv_text(e_w, s_w), "technisch")
k_falsch = MT.kennlinie_aus_technisch(r_x["eps"], r_x["sig"], 3000.0)
check("Gegenprobe: wahre Daten als technisch gelesen → Endspannung zu hoch (doppelt umgerechnet)",
      k_falsch[-1][0] > 1.2 * k_t[-1][0], (k_falsch[-1][0], k_t[-1][0]))
try:
    WA.kurve_lesen(csv_text(e_t, s_t), "automatisch")
    check("Kurvenart nur technisch oder wahr (keine Erkennung)", False)
except ValueError:
    check("Kurvenart nur technisch oder wahr (keine Erkennung)", True)
# Elastomer: Versuch als wahre Werte (log. Dehnung, Cauchy-Spannung) → Anpassung an Nennspannungen trifft ±1 %
p_mr = {"C10": 0.4, "C01": 0.1}
versuche = {}
for a in WA.ARTEN:
    e_, P_ = WA.synthetisch("mooney_rivlin", p_mr, a, eps_max=BEREICH[a])
    r_ = WA.kurve_lesen(csv_text(np.log1p(e_), (1 + e_) * P_), "wahr")
    versuche[a] = (r_["eps"], r_["sig"])
r = WA.anpassen("mooney_rivlin", versuche)
check("Elastomer aus wahren Werten: Mooney-Rivlin C10/C01 ±1 %",
      all(abs(r["parameter"][k] / v - 1) < 0.01 for k, v in p_mr.items()), r["parameter"])

# --------------------------------------------------------------------------------------------- 5. Rundweg JSON
voll = {"E": 3.6, "nu": 0.49, "rho": 1.1, "verhalten": "hyperelastisch", "hyper_modell": "ogden",
        "hyper_parameter": {"MU1": 0.55, "ALPHA1": 1.8, "MU2": 0.01, "ALPHA2": 6.0, "D1": 0.001, "D2": 0.0},
        "shore_a": 60.0, "quelle": "Versuch Labor 2026", "hinweis": "Test"}
MT.eigenen_speichern("Mein Gummi", voll)
db2 = MT.bibliothek()
g = db2["Eigene"]["Mein Gummi"]
check("Rundweg eigene Bibliothek: hyperelastisch vollständig", all(g[k] == voll[k] for k in voll), g)
pl = {"E": 3000.0, "nu": 0.39, "rho": 1.13, **{k: v for k, v in pa6.items() if k in MT.NL_FELDER}}
MT.eigenen_speichern("Mein PA6", pl)
g = MT.bibliothek()["Eigene"]["Mein PA6"]
check("Rundweg eigene Bibliothek: Kennlinie und Datensätze", g["kennlinie"] == pl["kennlinie"]
      and g["temperatur_daten"] == pl["temperatur_daten"] and g["verhalten"] == "elastisch_plastisch")
projekt = json.loads(json.dumps({"material": dict(pa6), "part_materials": {"1": voll}}))
check("Rundweg Projekt-JSON: Werkstoff-Dict unverändert", projekt["material"] == pa6 and projekt["part_materials"]["1"] == voll)
alt = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": 235.0}
check("Altes Projekt: bereinigt unverändert, Verhalten linear, kein nichtlinearer Teil",
      MT._bereinigt(alt) == alt and MT.verhalten(alt) == "linear" and MT.nichtlinear_teil(alt) == {})

# --------------------------------------------------------------------------------------------- 6. Exact-Modus (lesen)
from src.praezise import auftrag as A                                   # noqa: E402
from src.praezise.inp_schreiben import werkstoff_karten                 # noqa: E402
k_pa = werkstoff_karten(A.Werkstoff.aus_programm(pa6, "PA6"), "PA6")
check("Exact: PA6 → *ELASTIC + *PLASTIC mit Kennlinie", "*PLASTIC" in k_pa and k_pa.count("\n") > 10, k_pa.splitlines()[:4])
k_nr = werkstoff_karten(A.Werkstoff.aus_programm(db["Elastomere"]["NR (Naturkautschuk)"], "NR"), "NR")
check("Exact: NR → *HYPERELASTIC, NEO HOOKE", "*HYPERELASTIC, NEO HOOKE" in k_nr, k_nr.splitlines()[:3])
k_st = werkstoff_karten(A.Werkstoff.aus_programm(db["Metalle"]["Baustahl (S235JR)"], "S"), "S")
check("Exact: Baustahl → nur *ELASTIC", "*PLASTIC" not in k_st and "*ELASTIC" in k_st)

# --------------------------------------------------------------------------------------------- 7. Dialoge
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton   # noqa: E402
app = QApplication.instance() or QApplication([])
# „offscreen“ findet unter Windows keine Schrift (Kästchen statt Text): Systemschrift laden, nur für die Bilder
from PySide6.QtGui import QFont, QFontDatabase                          # noqa: E402
for _f in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
    if os.path.exists(_f):
        _fam = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(_f))
        if _fam:
            app.setFont(QFont(_fam[0], 9))
            break
from src.fenster.werkstoff_dialog import HINWEIS, WerkstoffDialog       # noqa: E402
bild = os.path.join(ROOT, "tests", "screenshots")
os.makedirs(bild, exist_ok=True)

dlg = WerkstoffDialog(None, pa6, "PA6 (Polyamid 6)")
dlg.show()
app.processEvents()
check("Dialog PA6: Verhalten elastisch-plastisch, Kennlinie in der Tabelle", dlg.verhalten.currentData() == "elastisch_plastisch"
      and dlg.tab_pl.rowCount() == len(pa6["kennlinie"]))
check("Dialog: Hinweis Exact-Modus sichtbar", HINWEIS == "Nur im Exact-Modus wirksam; der Rapid-Modus rechnet linear mit E.")
dlg.grab().save(os.path.join(bild, "wd1_werkstoffdialog_pa6.png"))
dlg.zustand.setCurrentText("konditioniert")
app.processEvents()
erg = dlg.ergebnis()
check("Dialog: Zustand konditioniert → E 1000, Kennlinie σ_Y 40", abs(dlg.E - 1000.0) < 1e-9 and erg["zustand"] == "konditioniert"
      and abs(erg["kennlinie"][-1][0] - 40.0 * 1.2) < 1e-3 and dlg.e_vorschlag() == (1000.0, 0.39), erg["kennlinie"][-1])
dlg.verhalten.setCurrentIndex(MT.VERHALTEN.index("hyperelastisch"))
dlg.modell.setCurrentIndex(WA.MODELLE.index("mooney_rivlin"))
p_mr = {"C10": 0.4, "C01": 0.1}
for a in WA.ARTEN:
    dlg.lade_versuch(a, *WA.synthetisch("mooney_rivlin", p_mr, a, eps_max=BEREICH[a]))
r = dlg.anpassen()
pt = dlg._parameter_tabelle()
check("Dialog: Anpassen Mooney-Rivlin trifft C10/C01 ±1 %, Tabelle gefüllt",
      r is not None and abs(pt["C10"] / 0.4 - 1) < 0.01 and abs(pt["C01"] / 0.1 - 1) < 0.01 and "D1" in pt, pt)
check("Dialog: E-Vorschlag für den Rapid-Modus 3·μ0", abs(dlg.e_vorschlag()[0] - 3.0) < 0.03, dlg.e_vorschlag())
check("Dialog: Güte und Stabilität angezeigt", "R²" in dlg.befund_hy.text() and "Stabil" in dlg.befund_hy.text(),
      dlg.befund_hy.text()[:80])
app.processEvents()
dlg.grab().save(os.path.join(bild, "wd1_werkstoffdialog_anpassung.png"))
erg = dlg.ergebnis()
check("Dialog: Ergebnis hyperelastisch mit Modell und Parametern", erg["verhalten"] == "hyperelastisch"
      and erg["hyper_modell"] == "mooney_rivlin" and abs(erg["hyper_parameter"]["C10"] / 0.4 - 1) < 0.01)
dlg.close()
dlg = WerkstoffDialog(None, {"E": 3000.0, "nu": 0.39, "rho": 1.13, "verhalten": "elastisch_plastisch"}, "Versuch")
dlg.show()
check("Dialog: Auswahl „Daten: technisch / wahr“ (Standard technisch, keine Automatik) mit sichtbarer Erklärung",
      [dlg.kurve_pl.itemData(i) for i in range(dlg.kurve_pl.count())] == ["technisch", "wahr"]
      and dlg.kurve_pl.currentData() == "technisch" and "F/A₀" in dlg._kurvenart_info().text())
dlg.kurve_pl.setCurrentIndex(1)
r_d, bef_d = dlg.lade_plastisch_datei(csv_text(e_w, s_w))
check("Dialog: Zugversuch als wahre Werte geladen → Kennlinie wie aus technischen Werten, Hinweis angezeigt",
      np.allclose(dlg._kennlinie_tabelle(), [[float(f"{a:.6g}"), float(f"{b:.6g}")] for a, b in k_t], rtol=1e-6)
      and not bef_d and "wahre Werte" in dlg.info_pl.text(), dlg.info_pl.text())
app.processEvents()
dlg.grab().save(os.path.join(bild, "wd1_werkstoffdialog_csv_wahr.png"))
dlg.close()
nbr = db["Elastomere"]["NBR (Nitrilkautschuk)"]
dlg = WerkstoffDialog(None, nbr, "NBR (Nitrilkautschuk)")
dlg.show()
check("Dialog NBR: hyperelastisch Neo-Hooke aus der Bibliothek, C10 in der Tabelle",
      dlg.verhalten.currentData() == "hyperelastisch" and abs(dlg._parameter_tabelle()["C10"] - nbr["hyper_parameter"]["C10"]) < 1e-9)
dlg.modell.setCurrentIndex(WA.MODELLE.index("yeoh"))
p_y = {"C10": 0.9, "C20": -0.05, "C30": 0.006}
for a in WA.ARTEN:
    dlg.lade_versuch(a, *WA.synthetisch("yeoh", p_y, a, eps_max=BEREICH[a]))
dlg.anpassen()
pt = dlg._parameter_tabelle()
check("Dialog NBR: Yeoh-Anpassung trifft C10/C20/C30 ±1 %, D1–D3 vorhanden",
      all(abs(pt[k] / v - 1) < 0.01 for k, v in p_y.items()) and {"D1", "D2", "D3"} <= set(pt), pt)
app.processEvents()
dlg.grab().save(os.path.join(bild, "wd1_werkstoffdialog_elastomer.png"))
dlg.close()

# Materialdialog des Hauptfensters: Kunststoff wählen → Verhalten übernommen; Knopf öffnet den neuen Dialog
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
w = M.MainWindow()
exec_orig = QDialog.exec
info = {}


def fake_exec(self):
    if self.windowTitle() == "Material definieren":
        combos = self.findChildren(QComboBox)
        cat = next(c for c in combos if c.findText("Manuell") >= 0)
        info["kategorien"] = [cat.itemText(i) for i in range(cat.count())]
        cat.setCurrentText("Kunststoffe")
        mat = next(c for c in combos if c.findText("PA6 (Polyamid 6)") >= 0)
        mat.setCurrentText("PA6 (Polyamid 6)")
        knopf = [b for b in self.findChildren(QPushButton) if "…" in b.text() and "elastisch" in b.text()]
        info["knopf"] = knopf[0].text() if knopf else None
        if knopf:
            knopf[0].click()
        return QDialog.Accepted
    if self.windowTitle().startswith("Werkstoffverhalten"):
        info["wd"] = True
        self.zustand.setCurrentText("konditioniert")
        self.accept()
        return QDialog.Accepted
    return exec_orig(self)


QDialog.exec = fake_exec
try:
    w.on_material(None)
finally:
    QDialog.exec = exec_orig
check("Materialdialog: Kategorie Elastomere in der Liste", "Elastomere" in info.get("kategorien", []), info.get("kategorien"))
check("Materialdialog: Knopf „elastisch-plastisch (Kennlinie) …“ öffnet den Werkstoffdialog",
      info.get("knopf") == "elastisch-plastisch (Kennlinie) …" and info.get("wd"), info)
check("Materialdialog: PA6 konditioniert übernommen (E 1000, Kennlinie, Verhalten, Zustand)",
      w.material.get("verhalten") == "elastisch_plastisch" and w.material.get("E") == 1000.0
      and w.material.get("zustand") == "konditioniert" and w.material.get("kennlinie"), {k: w.material.get(k) for k in ("E", "verhalten", "zustand")})

def waehle(kategorie, name):
    def f(self):
        if self.windowTitle() != "Material definieren":
            return exec_orig(self)
        combos = self.findChildren(QComboBox)
        next(c for c in combos if c.findText("Manuell") >= 0).setCurrentText(kategorie)
        next(c for c in combos if c.findText(name) >= 0).setCurrentText(name)
        return QDialog.Accepted
    return f


try:
    QDialog.exec = waehle("Elastomere", "NBR (Nitrilkautschuk)")
    w.on_material(None)
    check("Materialdialog: NBR → hyperelastisch Neo-Hooke, E (Rapid-Modus) 5,52 MPa, ν 0,49",
          w.material.get("verhalten") == "hyperelastisch" and w.material.get("hyper_modell") == "neo_hooke"
          and abs(w.material["E"] - 5.5205) < 1e-3 and w.material["nu"] == 0.49, w.material)
    QDialog.exec = waehle("Metalle", "Baustahl (S235JR)")
    w.on_material(None)
    check("Materialdialog: danach Baustahl → linear, keine nichtlinearen Schlüssel mehr",
          not MT.nichtlinear_teil(w.material) and w.material["E"] == 210000.0, w.material)
    QDialog.exec = waehle("Elastomere", "VMQ (Silikonkautschuk)")
    w.on_material(1 if len(w.cad_parts) > 1 else None)
    check("Materialdialog: Projekt-JSON mit hyperelastischem Werkstoff (Rundweg)",
          json.loads(json.dumps(w.material)) == w.material)
finally:
    QDialog.exec = exec_orig
# --------------------------------------------------------------------------------------------- 8. WS1 (v5.3.8, T08)
# A: eigenen löschen ohne KeyError; B: „Alle Bauteile“ wirkt auf alle; B: „Starrer Körper“ als Gruppe, „starr“ statt E-Modul
from PySide6.QtWidgets import QCheckBox, QLineEdit                               # noqa: E402


KAT_WAHL = {}


def dialog_lauf(w_, part, aktion):
    """Öffnet den Materialdialog, führt aktion(dialog, gruppe, liste) aus, bestätigt mit OK. Liefert Fehler/Meldungen."""
    from PySide6.QtWidgets import QMessageBox
    fehler = []
    ex_orig, w_orig, i_orig = QDialog.exec, QMessageBox.warning, QMessageBox.information

    def fx(self):
        if self.windowTitle() == "Material definieren":
            aktion(self, self.findChild(QComboBox, "werkstoff_gruppe"), self.findChild(QComboBox, "werkstoff_liste"))
            return QDialog.Accepted
        if self.objectName() == "werkstoff_kategorie_dialog":          # WS2: Kategorie-Auswahl beim Speichern
            if KAT_WAHL.get("wert"):
                self.setTextValue(KAT_WAHL["wert"])
            KAT_WAHL["vorschlag"] = self.textValue()
            KAT_WAHL["auswahl"] = list(self.comboBoxItems())
            return QDialog.Accepted
        return ex_orig(self)
    QDialog.exec = fx
    QMessageBox.warning = staticmethod(lambda *a, **k: fehler.append(("warning", a[2] if len(a) > 2 else "")))
    QMessageBox.information = staticmethod(lambda *a, **k: fehler.append(("info", a[2] if len(a) > 2 else "")))
    try:
        w_.on_material(part)
    except Exception as e:                                              # noqa: BLE001
        fehler.append(("EXC", repr(e)))
    finally:
        QDialog.exec, QMessageBox.warning, QMessageBox.information = ex_orig, w_orig, i_orig
    return fehler


def cats(d):
    c = d.findChild(QComboBox, "werkstoff_gruppe")
    return c, [c.itemText(i) for i in range(c.count())]


def knopf(d, text):
    return next(b for b in d.findChildren(QPushButton) if text in b.text())


# A: letzten eigenen löschen, einen von zwei löschen, neu anlegen, Fenster wieder öffnen
w.cad_parts = [{"name": "Bauteil_1"}, {"name": "Bauteil_2"}]
w.part_materials = {}
for _n in list(MT.bibliothek().get("Eigene", {})):                 # Reste früherer Abschnitte entfernen
    MT.eigenen_loeschen(_n)
MT.eigenen_speichern("WS1-Eigen-A", {"E": 1000.0, "nu": 0.3, "rho": 1.0})
MT.eigenen_speichern("WS1-Eigen-B", {"E": 2000.0, "nu": 0.3, "rho": 1.0})
log = {}


def akt_loeschen(d, cat, mat):
    log.setdefault("kats", []).append(cats(d)[1])
    cat.setCurrentText("Eigene")
    mat.setCurrentText("WS1-Eigen-A")
    knopf(d, "Eigenen löschen").click()
    log["nach1"] = (cats(d)[1], cat.currentText())
    cat.setCurrentText("Eigene")
    mat.setCurrentText("WS1-Eigen-B")
    knopf(d, "Eigenen löschen").click()
    log["nach2"] = (cats(d)[1], cat.currentText())


f = dialog_lauf(w, None, akt_loeschen)
check("A: zwei eigene löschen (einen von zwei, dann den letzten): 0 Fehlermeldungen", not f, f)
check("A: Gruppe „Eigene“ danach weg, Auswahl auf vorhandener Gruppe", "Eigene" not in log["nach2"][0] and log["nach2"][1] in log["nach2"][0],
      log.get("nach2"))
check("A: nach dem Löschen eines von zwei bleibt „Eigene“", "Eigene" in log["nach1"][0], log.get("nach1"))
check("A: Bibliothek ohne eigene Werkstoffe", "Eigene" not in MT.bibliothek())


def akt_neu(d, cat, mat):
    from PySide6.QtWidgets import QInputDialog
    QInputDialog.getText = staticmethod(lambda *a, **k: ("WS1-Neu", True))
    cat.setCurrentText("Manuell")
    knopf(d, "Als eigenen Werkstoff speichern").click()
    log["neu"] = cats(d)[1]
    log["neu_cat"] = cat.currentText()


f = dialog_lauf(w, None, akt_neu)
check("A: danach neu anlegen: 0 Fehler, Gruppe „Eigene“ wieder da und gewählt", not f and "Eigene" in log["neu"] and log["neu_cat"] == "Eigene", (f, log.get("neu_cat")))
f = dialog_lauf(w, None, lambda d, c, m: log.__setitem__("wieder", cats(d)[1]))
check("A: Fenster schließen und wieder öffnen: 0 Fehler, „Eigene“ vorhanden", not f and "Eigene" in log["wieder"], f)
MT.eigenen_loeschen("WS1-Neu")

# B: „Alle Bauteile“ trotz eigener/starrer Werkstoffe wirksam
w.cad_parts = [{"name": "Bauteil_1"}, {"name": "Bauteil_2"}]
w.part_materials = {0: {"E": 2200.0, "nu": 0.35, "rho": 1.04}, 1: {"E": 210000.0, "nu": 0.3, "rho": 7.85, "starr": True}}


def akt_alle(d, cat, mat):
    log["alle_kats"] = cats(d)[1]
    cat.setCurrentText("Metalle")
    mat.setCurrentText("Baustahl (S235JR)")


f = dialog_lauf(w, None, akt_alle)
check("B: „Alle Bauteile“ → Gruppe „Starrer Körper“ nicht angeboten", "Starrer Körper" not in log["alle_kats"], log["alle_kats"])
E0 = [w._part_material(i)["E"] for i in range(2)]
check("B: nach Übernehmen tragen 2/2 Bauteile den Werkstoff (part_materials, Baum)",
      not f and len(w.part_materials) == 2 and all(abs(e - 210000.0) < 1 for e in E0) and not any(m.get("starr") for m in w.part_materials.values())
      and all("210000" in w._baum_material_text(i) for i in range(2)), (f, E0))

# B: Starrer Körper als Gruppe
log.clear()


def akt_starr(d, cat, mat):
    log["kats"] = cats(d)[1]
    log["starr_cb"] = [c.text() for c in d.findChildren(QCheckBox) if "Starr" in c.text()]
    cat.setCurrentText("Starrer Körper")
    log["mat_leer"] = (mat.count() == 0)
    log["e_sichtbar"] = d.findChild(QLineEdit, "werkstoff_e").isVisibleTo(d)


f = dialog_lauf(w, 1, akt_starr)
k = log.get("kats", [])
check("B: Gruppen: Metalle, Kunststoffe, Elastomere, Starrer Körper, Manuell (Reihenfolge, kein Kästchen)",
      k[-2:] == ["Starrer Körper", "Manuell"] and k[0] == "Metalle" and not log.get("starr_cb"), k)
check("B: Starrer Körper: Werkstoffliste leer, Bauteil starr gespeichert, kein Fehler", not f and log.get("mat_leer") and w.part_materials[1].get("starr"), (f, log))
check("B: Starrer Körper: keine E-Modul-Felder", log.get("e_sichtbar") is False)
check("B: Baum und Eigenschaften zeigen „starr“ statt E-Modul", w._baum_material_text(1) == "Werkstoff: starr"
      and w._baum_material_text(0).startswith("Werkstoff: E ="))

# --------------------------------------------------------------------------------------------- 9. WS2 (v5.3.21): Kategorie
# eigene Werkstoffe stehen unter „Eigene“ UND in der gewählten Gruppe; Löschen entfernt beide; alte ohne Kategorie nur „Eigene“
for _n in list(MT.bibliothek().get("Eigene", {})):
    MT.eigenen_loeschen(_n)
db = MT.bibliothek()
vor_metalle = set(db["Metalle"])
log.clear()


def speichern_als(name, wahl, gruppe_vorher="Metalle"):
    def akt(d, cat, mat):
        from PySide6.QtWidgets import QInputDialog
        QInputDialog.getText = staticmethod(lambda *a, **k: (name, True))
        cat.setCurrentText(gruppe_vorher)
        mat.setCurrentIndex(0)
        knopf(d, "Als eigenen Werkstoff speichern").click()
        log["gruppe"] = cat.currentText()
        log["liste"] = [mat.itemText(i) for i in range(mat.count())]
        log["alle"] = cats(d)[1]
    KAT_WAHL.clear()
    if wahl:
        KAT_WAHL["wert"] = wahl
    return dialog_lauf(w, None, akt)


f = speichern_als("WS2-Alu", None)                                    # Vorschlag = aktuelle Gruppe Metalle
db = MT.bibliothek()
check("WS2: Vorschlag = aktuelle Gruppe (Metalle), Auswahl enthält alle mitgelieferten Gruppen + „Nur unter Eigene“",
      KAT_WAHL.get("vorschlag") == "Metalle" and KAT_WAHL["auswahl"][:3] == ["Metalle", "Kunststoffe", "Elastomere"]
      and KAT_WAHL["auswahl"][-1].startswith("Nur unter"), KAT_WAHL)
check("WS2: Werkstoff erscheint unter „Eigene“ UND in Metalle, 0 Fehler, Dialog steht danach auf Metalle",
      not f and "WS2-Alu" in db["Eigene"] and "WS2-Alu" in db["Metalle"] and log["gruppe"] == "Metalle" and "WS2-Alu" in log["liste"], (f, log))
check("WS2: Werte in beiden Einträgen gleich, beide als eigen gekennzeichnet",
      db["Eigene"]["WS2-Alu"]["E"] == db["Metalle"]["WS2-Alu"]["E"] and db["Metalle"]["WS2-Alu"].get("eigen") and db["Eigene"]["WS2-Alu"].get("eigen"))
check("WS2: mitgelieferte Metalle unverändert (nur ein Eintrag mehr)", set(db["Metalle"]) - {"WS2-Alu"} == vor_metalle)

f = speichern_als("WS2-Kunst", "Kunststoffe")
db = MT.bibliothek()
check("WS2: andere Gruppe gewählt (Kunststoffe): dort und unter „Eigene“, nicht in Metalle",
      not f and "WS2-Kunst" in db["Kunststoffe"] and "WS2-Kunst" in db["Eigene"] and "WS2-Kunst" not in db["Metalle"], f)

f = speichern_als("WS2-Nur", "Nur unter „Eigene“")
db = MT.bibliothek()
check("WS2: „Nur unter Eigene“: nur dort", not f and "WS2-Nur" in db["Eigene"]
      and not any("WS2-Nur" in d for c, d in db.items() if c != "Eigene"), f)

# Löschen entfernt beide Einträge (aus der Gruppe heraus und aus „Eigene“ heraus)
def akt_loesch_gruppe(d, cat, mat):
    cat.setCurrentText("Metalle")
    mat.setCurrentText("WS2-Alu")
    knopf(d, "Eigenen löschen").click()
    log["nach_loeschen"] = [mat.itemText(i) for i in range(mat.count())]


f = dialog_lauf(w, None, akt_loesch_gruppe)
db = MT.bibliothek()
check("WS2: Löschen aus der Gruppe Metalle entfernt beide Einträge, 0 Fehler",
      not f and "WS2-Alu" not in db["Metalle"] and "WS2-Alu" not in db.get("Eigene", {}), (f, log.get("nach_loeschen")))


def akt_loesch_eigene(d, cat, mat):
    cat.setCurrentText("Eigene")
    mat.setCurrentText("WS2-Kunst")
    knopf(d, "Eigenen löschen").click()


f = dialog_lauf(w, None, akt_loesch_eigene)
db = MT.bibliothek()
check("WS2: Löschen aus „Eigene“ entfernt auch den Eintrag in Kunststoffe", not f and "WS2-Kunst" not in db["Kunststoffe"]
      and "WS2-Kunst" not in db.get("Eigene", {}), f)

# „umbenennen“ = unter neuem Namen speichern, alten löschen; Kategorie wechseln = erneut speichern
MT.eigenen_speichern("WS2-Alt", {"E": 70000, "nu": 0.33, "rho": 2.7}, kategorie="Metalle")
MT.eigenen_speichern("WS2-Neu", {"E": 70000, "nu": 0.33, "rho": 2.7}, kategorie="Metalle")
MT.eigenen_loeschen("WS2-Alt")
db = MT.bibliothek()
check("WS2: Umbenennen: nur der neue Name in beiden Gruppen", "WS2-Neu" in db["Metalle"] and "WS2-Neu" in db["Eigene"]
      and "WS2-Alt" not in db["Metalle"] and "WS2-Alt" not in db["Eigene"])
MT.eigenen_speichern("WS2-Neu", {"E": 70000, "nu": 0.33, "rho": 2.7}, kategorie="Kunststoffe")
db = MT.bibliothek()
check("WS2: Kategorie wechseln: nur noch in der neuen Gruppe und unter „Eigene“", "WS2-Neu" in db["Kunststoffe"]
      and "WS2-Neu" not in db["Metalle"] and "WS2-Neu" in db["Eigene"])

# Programm neu starten = Bibliothek frisch aus der Datei lesen; Datei-Inhalt prüfen
import json as _json
with open(MT.eigene_datei(), encoding="utf-8") as _f:
    roh = _json.load(_f)["kategorien"]
check("WS2: Datei: alles unter „Eigene“ mit Feld „kategorie“", list(roh) == ["Eigene"] and roh["Eigene"]["WS2-Neu"]["kategorie"] == "Kunststoffe", roh)
import importlib
importlib.reload(MT)
db = MT.bibliothek()
check("WS2: nach Neustart (Modul neu geladen) beide Einträge vorhanden", "WS2-Neu" in db["Kunststoffe"] and "WS2-Neu" in db["Eigene"])

# Altdatei: ohne Kategorie nur „Eigene“; alte Struktur mit Gruppenschlüssel bleibt in beiden sichtbar
with open(MT.eigene_datei(), "w", encoding="utf-8") as _f:
    _json.dump({"kategorien": {"Eigene": {"WS2-Alt1": {"E": 100000, "nu": 0.3, "rho": 7.0}},
                               "Metalle": {"WS2-Alt2": {"E": 120000, "nu": 0.3, "rho": 8.0}}}}, _f)
db = MT.bibliothek()
check("WS2: Altdatei ohne Kategorie: nur unter „Eigene“", "WS2-Alt1" in db["Eigene"] and not any("WS2-Alt1" in d for c, d in db.items() if c != "Eigene"))
check("WS2: Altdatei mit Gruppenschlüssel: in Metalle und „Eigene“", "WS2-Alt2" in db["Metalle"] and "WS2-Alt2" in db["Eigene"])
MT.eigenen_loeschen("WS2-Alt1"); MT.eigenen_loeschen("WS2-Alt2")
for bad in ("Manuell", "Starrer Körper"):
    try:
        MT.eigenen_speichern("WS2-X", {"E": 1, "nu": 0.3, "rho": 1}, kategorie=bad)
        check(f"WS2: Kategorie „{bad}“ abgelehnt", False)
    except ValueError:
        check(f"WS2: Kategorie „{bad}“ abgelehnt", True)

w.close()                                    # Hauptfenster schließen wie test_ui (sonst Absturz beim Beenden, rc 139)
app.processEvents()
shutil.rmtree(work, ignore_errors=True)

print("GESAMT:", "PASS" if ok else "FAIL", flush=True)
sys.exit(0 if ok else 1)
