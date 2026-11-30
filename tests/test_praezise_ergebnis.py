# testart: gpu
"""
Ergebnisse im Exact-Modus (PR8, Doku 51 § 11): Kanäle und Kraft-Weg, CSV, Vergleich Rapid ↔ Exact, Speichern und
Laden, VTU-Export, Auswahl „Schritt k von N“, Abspielen, Berichtsabschnitt – an echten ccx-Ergebnissen (P5 Zugstab mit
Plastizität, P15 Schraube, Lochplatte Rapid + Exact im GUI).

Aufruf: venv\\Scripts\\python.exe tests\\test_praezise_ergebnis.py [--ohne-ccx] [--mit-kontakt]
CPU (ccx/Gmsh) und für die Lochplatte kurz die GPU (Rapid-Rechnung): vorher die Rechensperre in koordination.md prüfen.
--mit-kontakt rechnet zusätzlich P16 (Reibkontakt, mehrere Minuten) für Status und Schlupf in der Anzeige.
"""
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import testhelfer  # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

OHNE_CCX = "--ohne-ccx" in sys.argv
MIT_KONTAKT = "--mit-kontakt" in sys.argv
work = tempfile.mkdtemp(prefix="fem_pr8_test_")
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def info(text):
    print("INFO " + text, flush=True)


def auslassen(name, grund, pflicht=True):
    """SKIP-Zeile; mit FEM_CCX_PFLICHT=1 ist ein fehlender Rechenkern ein FAIL (TS1/T2)."""
    global ok
    ok &= testhelfer.ausgelassen(name, grund, pflicht)


from src.postprocessing import praezise_auswertung as PA                                     # noqa: E402

# ------------------------------------------------------------------------------------------------ 1 reine Logik (ohne ccx)
print("== 1 Vergleichslogik, Kurven, CSV (synthetisch)", flush=True)
P = np.random.default_rng(1).uniform(0, 10, (400, 3))
P[18] = P[17] + 0.01                                  # direkter Nachbar: darf nicht als eigene Spitze zählen (Abstand)
s = np.sin(P[:, 0]) * 100.0
p = s.copy()
p[17] += 40.0                                         # Spitze, die nur Exact sieht
p[18] += 39.0
v = PA.vergleich(P, s, p, n_spitzen=3)
check("Vergleich: größte Abweichung an der Spitze", v["spitzen"][0]["punkt"] == P[17].tolist()
      and abs(v["spitzen"][0]["differenz"] - 40.0) < 1e-9, f"{v['spitzen'][0]}")
check("Vergleich: Nachbarpunkt nicht doppelt gezählt (Mindestabstand)", all(
    np.linalg.norm(np.array(a["punkt"]) - np.array(b["punkt"])) > 0.1 for i, a in enumerate(v["spitzen"]) for b in v["spitzen"][:i]))
check("Vergleich: relativ bezogen auf den größten Exact-Betrag", abs(v["spitzen"][0]["relativ"] - 100 * 40.0 / v["ref"]) < 1e-9)
v2 = PA.vergleich(P, np.where(np.arange(400) < 10, np.nan, s), p)
check("Vergleich: NaN-Punkte entfallen", v2["n"] == 390 and np.isnan(v2["differenz"][:10]).all())
kan = {"t": PA._kanal("t", [0, 1, 2, 3], [0, 1, 2, 3], "-", "zeit"),
       "w": PA._kanal("w", [0, 1, 2, 3], [0, 1, 2, 3], "mm", "weg"),
       "k": PA._kanal("k", [0, 2, 3], [0, 20, 30], "N", "kontakt")}
x, y = PA.kurve(kan, "w", "k")
check("Kurve: Kanal mit weniger Punkten gibt die Zeiten vor, der andere wird gelesen", list(x) == [0, 2, 3] and list(y) == [0, 20, 30])
n_ = PA.kurven_csv(kan, [("w", "k"), ("t", "w")], os.path.join(work, "k.csv"))
txt = open(os.path.join(work, "k.csv"), encoding="utf-8-sig").read().splitlines()
check("CSV: Kopf mit Einheiten, leere Zellen bei kürzerer Kurve", n_ == 4 and txt[0].count(";") == 3 and txt[0].startswith("w (mm);k (N)")
      and txt[-1].startswith(";;"), txt[0] + " | " + txt[-1])

if OHNE_CCX:
    auslassen("Abschnitte mit Rechenkern", "--ohne-ccx", pflicht=False)
    print("ALLE PASS" if ok else "FEHLER", flush=True)
    sys.exit(0 if ok else 1)

from src.praezise import ccx_lauf as CL                                                      # noqa: E402
try:
    CL.finde_ccx()
    import gmsh                                                                              # noqa: E402,F401
except Exception as e:                                                                       # noqa: BLE001
    auslassen("Abschnitte mit Rechenkern", f"ccx oder Gmsh nicht vorhanden ({e})")
    print("ALLE PASS" if ok else "FEHLER", flush=True)
    sys.exit(0 if ok else 1)
from src import fem_api                                                                      # noqa: E402

CASES = os.path.join(ROOT, "validation", "cases")

# ------------------------------------------------------------------------------------------------ 2 P5 (Plastizität, 3 Schritte)
print("== 2 P5 Zugstab: Kanäle, Kraft-Weg, Speichern/Laden, VTU", flush=True)
t0 = time.time()
erg = fem_api.praezise_rechnen(os.path.join(CASES, "P5_Zugstab_elastisch_plastisch.json"), inkremente="alle", threads=3)
info(f"P5 gerechnet in {time.time() - t0:.1f} s")
lf = erg.lastfall()
kan = PA.kanaele(erg)
wege = [n for n in kan if kan[n]["art"] == "weg" and "Betrag" not in n]
kraefte = [n for n in kan if kan[n]["art"] == "kraft"]
lager = [n for n in kan if kan[n]["art"] == "lager"]
check("Kanäle: Zeit, Weg, Kraft, Reaktion vorhanden", bool(kan.get(PA.ZEIT)) and wege and kraefte and lager, str(list(kan)))
x, y = PA.kurve(kan, wege[0], kraefte[0])
check("Kraft-Weg: beginnt im Ursprung, endet bei 5 mm", x[0] == 0 and y[0] == 0 and abs(x[-1] - 5.0) < 1e-6, f"{x[-1]:.4f} mm, {y[-1]:.1f} N")
check("Kraft-Weg: Kraft wächst monoton (Verfestigung)", bool(np.all(np.diff(y) > 0)))
xr, yr = PA.kurve(kan, wege[0], lager[0])
check("Kraft-Weg: Reaktion des Lagers = −Last (Gleichgewicht ≤ 0,1 %)", abs(yr[-1] + y[-1]) < 1e-3 * abs(y[-1]), f"{yr[-1]:.1f} gegen {y[-1]:.1f}")
# Weg-Kraft aus der Rechnung (Plastizität): Kraft am Ende gegen σ·A (Kennlinie am Ende: σ_wahr · Querschnitt, Doku 33 PR4)
# TR3: 14 statt 18 Inkremente – seit UK3 (v5.2.0) starten die Programmschritte ab dem zweiten mit dem größten Inkrement 0,25 (Doku 33 „UK3“)
check("Kraft-Weg: 14 Inkremente, Ausgabepunkte = Inkremente + Ursprung", len(x) == len(lf.inkremente) + 1 == 15, f"{len(x)}")
pfad_csv = os.path.join(work, "kw.csv")
n_ = PA.kurven_csv(kan, [(wege[0], kraefte[0])], pfad_csv)
zeilen = open(pfad_csv, encoding="utf-8-sig").read().splitlines()
check("CSV: Zeilen und Werte", n_ == 15 and float(zeilen[-1].split(";")[0]) == 5.0, zeilen[0])
t = PA.bericht_daten(erg)
check("Berichtsdaten: 3 Schritte, plastische Dehnung wächst, Netz und Konvergenz vorhanden",
      len(t["schritte"]) == 3 and t["schritte"][0]["peeq_max"] < t["schritte"][-1]["peeq_max"] and t["netz"]["elemente"] > 100
      and t["konvergenz"]["inkremente"] == 14, f"ε_pl {[round(s['peeq_max'], 3) for s in t['schritte']]} %")
check("Berichtsdaten: Kennlinie und Verhalten des Werkstoffs", t["werkstoffe"][0]["verhalten"] == "elastisch_plastisch"
      and len(t["werkstoffe"][0]["kennlinie"]) >= 2)
# Speichern/Laden
ordner = os.path.join(work, "p5_erg")
gr = PA.speichern(erg, ordner, pruefsumme="abc")
erg2, pr = PA.laden(ordner)
check("Speichern: komprimiert (< 6 MB für 1 543 Knoten × 14 Inkremente)", gr < 6e6, f"{gr / 1e6:.2f} MB")
check("Laden: Prüfsumme, Lastfälle, Schritte, Inkremente", pr == "abc" and sorted(erg2.lastfaelle) == sorted(erg.lastfaelle)
      and len(erg2.lastfall().schritte) == 3 and len(erg2.lastfall().inkremente) == 14)
fa, fb = erg.lastfall().felder, erg2.lastfall().felder
fehler = {k: float(np.nanmax(np.abs(np.asarray(fa[k], float) - np.asarray(fb[k], float))) / (np.nanmax(np.abs(fa[k])) or 1.0))
          for k in fa if isinstance(fa[k], np.ndarray) and fa[k].dtype.kind == "f"}
check("Laden: Knotenfelder gleich (relativ ≤ 1·10⁻⁶, float32)", max(fehler.values()) <= 1e-6, f"{max(fehler, key=fehler.get)} {max(fehler.values()):.1e}")
check("Laden: Verlauf, Konvergenz, Hinweise, Zeiten erhalten",
      erg2.lastfall().verlauf == json.loads(json.dumps(erg.lastfall().verlauf)) and erg2.lastfall().konvergenz == erg.lastfall().konvergenz
      and erg2.hinweise == erg.hinweise and abs(erg2.zeiten["gesamt"] - erg.zeiten["gesamt"]) < 1e-9)
check("Laden: Kraft-Weg aus dem geladenen Ergebnis identisch", np.allclose(PA.kurve(PA.kanaele(erg2), wege[0], kraefte[0])[1], y))
check("Laden: Werte an Punkten wie vorher (Tet10-Sonde)", np.allclose(
    PA.werte_praezise(erg2, [[5.0, 5.0, 5.0]], "Spannung Von-Mises (MPa)"), PA.werte_praezise(erg, [[5.0, 5.0, 5.0]], "Spannung Von-Mises (MPa)"),
    rtol=1e-6))
try:
    d = json.load(open(os.path.join(ordner, "ergebnis.json"), encoding="utf-8"))
    d["format"] = 99
    json.dump(d, open(os.path.join(ordner, "ergebnis.json"), "w", encoding="utf-8"))
    PA.laden(ordner)
    check("Laden: neueres Format wird abgelehnt", False)
except ValueError as e:
    check("Laden: neueres Format wird abgelehnt", "neueren" in str(e), str(e)[:80])
# Schnittkräfte aus dem Spannungsintegral (P5 mit NLGEOM: wahre Spannung × verformte Fläche = Lagerkraft)
b0_, b1_ = erg.netz.knoten.min(axis=0), erg.netz.knoten.max(axis=0)
sk_ = PA.schnittkraefte(erg, [1, 0, 0], (b0_ + b1_) / 2)
check("Schnittkräfte: Normalkraft im Zugstab = Lagerkraft (≤ 0,01 %), Querkraft und Momente null",
      abs(sk_["N"] - y[-1]) < 1e-4 * y[-1] and sk_["Q"] < 1e-3 * y[-1] and sk_["M_b"] < 1e-3 * y[-1] and sk_["method"] == "spannungsintegral",
      f"N {sk_['N']:.2f} gegen {y[-1]:.2f} N, Fläche {sk_['area']:.2f} mm² (unverformt {10.0 * 10.0:.0f})")
sk1_ = PA.schnittkraefte(erg, [1, 0, 0], (b0_ + b1_) / 2, schritt=1)
check("Schnittkräfte: Schritt 1 stimmt mit der Kraft am Ende von Schritt 1 überein (≤ 0,1 %)",
      abs(sk1_["N"] - np.interp(1.0, kan[PA.ZEIT]["v"], PA.kurve(kan, PA.ZEIT, kraefte[0])[1])) < 1e-3 * sk1_["N"], f"{sk1_['N']:.1f} N")
sk_u = PA.schnittkraefte(erg, [1, 0, 0], (b0_ + b1_) / 2, verformt=False)
check("Schnittkräfte: ohne Verformung der Fläche (falsch bei NLGEOM) liegt N um die Dehnung höher", sk_u["N"] > 1.04 * sk_["N"], f"{sk_u['N']:.0f} N")
check("Schnittkräfte: Ebene außerhalb des Netzes → None", PA.schnittkraefte(erg, [1, 0, 0], (b1_[0] + 50, 0, 0)) is None)
vtu = os.path.join(work, "p5.vtu")
namen = PA.export_vtu(erg, vtu, schritt=1)
import pyvista as pv                                                                         # noqa: E402
g = pv.read(vtu)
check("VTU: Tet10-Netz (QUADRATIC_TETRA) mit allen Feldern, Schritt 1",
      g.n_cells == len(erg.netz.tets) and int(g.celltypes[0]) == int(pv.CellType.QUADRATIC_TETRA)
      and "Dehnung plastisch äquivalent (%)" in g.point_data and "Spannung Von-Mises (MPa)" in g.point_data and "Bauteil-ID" in g.cell_data,
      f"{len(namen)} Felder, ε_pl max {float(g.point_data['Dehnung plastisch äquivalent (%)'].max()):.3f} %")
check("VTU: Schritt 1 ≠ letzter Schritt", float(g.point_data["Spannung Von-Mises (MPa)"].max())
      < float(PA.feld_praezise(erg.lastfall().felder, "Spannung Von-Mises (MPa)").max()))

# ------------------------------------------------------------------------------------------------ 3 P15 Schraube
print("== 3 P15 Schrauben-Hülse: Schraubenkräfte, Kontaktzeilen", flush=True)
erg15 = fem_api.praezise_rechnen(os.path.join(CASES, "P15_Schraube_Huelse_Kraftverhaeltnis.json"), inkremente="alle", threads=3)
k15 = PA.kanaele(erg15)
check("P15: Schraubenkraft als Kanal (aufgebrachte Kraft im Anziehschritt)", any(n.startswith("Schraubenkraft") for n in k15)
      and abs(k15[[n for n in k15 if n.startswith("Schraubenkraft")][0]]["v"][1] - 10000.0) < 1e-6,
      str([n for n in k15 if n.startswith("Schraube")]))
d15 = PA.bericht_daten(erg15)
check("P15: Berichtsdaten Schrauben und Kontaktpaar", len(d15["schrauben"]) == 1 and abs(d15["schrauben"][0]["kraft"] - 10000.0) < 1e-6
      and len(d15["kontakte"]) >= 1, str(d15["schrauben"][0]["verlauf"]))

# ------------------------------------------------------------------------------------------------ 4 GUI
print("== 4 Oberfläche: Auswahl, Player, Baum, Export, Speichern/Laden, Bericht (P5)", flush=True)
from PySide6.QtCore import QSettings, Qt                                                     # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox                         # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402

_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
ziel = {}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel["pfad"], ""))


def pump(n=6):
    for _ in range(n):
        app.processEvents()


def warte(bed, s=300):
    t_ = time.time()
    while not bed() and time.time() - t_ < s:
        app.processEvents()
        time.sleep(0.03)
    pump()
    return bed()


def rechne_praezise(w, **einst):
    QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
    pump(10)
    w.praezise_einst.update(feinheit="Mittel", stufe=3, fhg_max=100_000, threads=3, **einst)
    QTest.mouseClick(w.solve_btn, Qt.LeftButton)
    warte(lambda: not w._praezise_laeuft, 600)


w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w.load_project_file(os.path.join(CASES, "P5_Zugstab_elastisch_plastisch.json"))
pump(20)
check("alte Projekte: ohne gespeichertes Ergebnis kein Exact-Ergebnis", w.praezise_ergebnis is None and not meld, str(meld[-1:]))
rechne_praezise(w, aus_voxel=False, inkremente="alle")
pe = w.praezise_ergebnis
# TR3: bei „alle Inkremente“ stehen die 14 Inkremente (U106) hinter den 3 Schritten in der Auswahl
check("Exact gerechnet, 3 Schritte, Auswahl „Schritt k von N“ sichtbar",
      pe is not None and w.schritt_combo.count() == 3 + len(pe.lastfall().inkremente) and w._schritt_anzahl() == 3 and w.schritt_combo.isVisibleTo(w) and w.schritt_combo.itemText(2) == "Schritt 3 von 3"
      and w.schritt_abspiel_btn.isVisibleTo(w), str(meld[-2:]))
check("Standard: letzter Schritt", w.schritt_combo.currentIndex() == 2 and w._praezise_schritt is None)
vm3 = float(w.result_surface.point_data["Spannung Von-Mises (MPa)"].max())
w.schritt_combo.setCurrentIndex(0)
pump(10)
vm1 = float(w.result_surface.point_data["Spannung Von-Mises (MPa)"].max())
check("Schritt 1 zeigt die Spannung von Schritt 1", w._praezise_schritt == 1 and abs(vm1 - 290.8) < 1.0 and vm3 > 360.0,
      f"{vm1:.2f} (Schritt 1) gegen {vm3:.2f} (Schritt 3) MPa")
check("Titel der Skala nennt Exact", any("Exact" in t_ for t_ in w.plotter.scalar_bars.keys()))
w.result_combo.setCurrentText("Dehnung plastisch äquivalent (%)")
pump(10)
peeq1 = float(w.result_surface.point_data[w.active_scalar].max())
w.zeige_praezise_schritt(3)
pump(10)
peeq3 = float(w.result_surface.point_data[w.active_scalar].max())
check("Plastische Dehnung je Schritt (Schritt 1 < Schritt 3)", 0 < peeq1 < peeq3 and w.active_scalar == "Dehnung plastisch äquivalent (%)",
      f"{peeq1:.3f} < {peeq3:.3f} %")
try:
    w.zeige_praezise_schritt(7)
    check("Schritt 7 gibt es nicht", False)
except KeyError as e:
    check("Schritt 7 gibt es nicht", "nicht gerechnet" in str(e))
w.schritt_combo.setCurrentIndex(0)
pump(5)
w.schritt_abspiel_btn.setChecked(True)
folge = []
t_ = time.time()
while w.schritt_abspiel_btn.isChecked() and time.time() - t_ < 30:
    app.processEvents()
    time.sleep(0.03)
    if not folge or folge[-1] != w.schritt_combo.currentIndex():
        folge.append(w.schritt_combo.currentIndex())
check("Abspielen: Schritt 1 → 2 → 3, hält am letzten", folge == [0, 1, 2] and w._praezise_schritt is None and not w.schritt_abspiel_btn.isChecked(),
      str(folge))
wurzeln = [w.eval_model.item(r).text() for r in range(w.eval_model.rowCount())]
check("Auswertungsbaum: Exact-Rechnung, Plastizität und Lagerreaktionen", "Exact-Rechnung" in wurzeln
      and "Plastizität (Exact)" in wurzeln and "Lagerreaktionen" in wurzeln, str(wurzeln))
# Schnittkräfte in der Oberfläche
QTest.mouseClick(w.clip_action_btn, Qt.LeftButton)                # Schnittansicht an (der Knopf meldet „clicked“)
pump(10)
w.clip_plane.SetNormal(1.0, 0.0, 0.0)
w.clip_plane.SetOrigin(50.0, 5.0, 5.0)
w._sf_key = None
w._update_section_forces()
pump(5)
sfw = getattr(w, "section_forces", None)
wz = [w.eval_model.item(r).text() for r in range(w.eval_model.rowCount())]
check("Schnittkräfte im Modus Exact: Baumzeile mit Normalkraft = Kraft des Schritts 3 (≤ 0,01 %)",
      sfw is not None and "Schnittkräfte (sichtbarer Teil)" in wz and abs(sfw["N"] - 34994.5) < 1e-3 * 34994.5, f"{sfw['N'] if sfw else None}")
w.schritt_combo.setCurrentIndex(0)
pump(10)
w._update_section_forces()
check("Schnittkräfte folgen dem Schritt (Schritt 1: 28 807 N)", w.section_forces is not None and abs(w.section_forces["N"] - 28807.15) < 5.0, f"{w.section_forces['N']:.1f}")
w.schritt_combo.setCurrentIndex(2)
QTest.mouseClick(w.clip_action_btn, Qt.LeftButton)                # Schnittansicht aus
pump(10)
check("Schnittansicht aus: Schnittkräfte entfernt", "Schnittkräfte (sichtbarer Teil)" not in [w.eval_model.item(r).text() for r in range(w.eval_model.rowCount())])
# Kraft-Weg-Fenster
kw = w.on_praezise_kraft_weg()
pump(5)
check("Kraft-Weg-Fenster: Weg und Kraft vorgewählt, 1 Kurve mit 15 Punkten",
      kw is not None and kw.x_combo.currentText().startswith("Weg") and kw.y_combo.currentText().startswith("Kraft")
      and len(kw.dia.kurven()) == 1 and kw.dia.kurven()[0].count() == 15, kw.x_combo.currentText() if kw else "")
kw.y_combo.setCurrentText([kw.y_combo.itemText(i) for i in range(kw.y_combo.count()) if kw.y_combo.itemText(i).startswith("Reaktion")][0])
pump(3)
check("Kraft-Weg-Fenster: Auswahl ändern ersetzt die Kurve (1 Kurve, Reaktion)", len(kw._kurven) == 1 and kw._kurven[0][1].startswith("Reaktion"))
kw.add_btn.click()
kw.y_combo.setCurrentText([kw.y_combo.itemText(i) for i in range(kw.y_combo.count()) if kw.y_combo.itemText(i).startswith("Kraft")][0])
pump(3)
check("Kraft-Weg-Fenster: Kurve hinzufügen – zweite Kurve, die erste bleibt", len(kw._kurven) == 2 and len(kw.dia.kurven()) == 2
      and kw._kurven[0][1].startswith("Reaktion") and kw._kurven[1][1].startswith("Kraft"), str(kw._kurven))
pfad = kw.csv_speichern(os.path.join(work, "kw_fenster.csv"))
check("Kraft-Weg-Fenster: CSV mit 4 Spalten", len(open(pfad, encoding="utf-8-sig").readline().split(";")) == 4)
kw.close()
# Export
ziel["pfad"] = os.path.join(work, "gui.vtu")
check("VTU aus der Oberfläche (Tet10, Schritt 3)", w.on_export_vtu() is not None and pv.read(ziel["pfad"]).n_cells == len(pe.netz.tets))
ziel["pfad"] = os.path.join(work, "gui.csv")
check("CSV aus der Oberfläche (Knotenwerte)", w.on_export_csv() is not None and len(open(ziel["pfad"], encoding="utf-8-sig").read().splitlines()) == len(pe.netz.knoten) + 1)
# Speichern / Laden
ziel["pfad"] = os.path.join(work, "proj", "p.json")
check("Projekt speichern legt das Exact-Ergebnis daneben ab", w.save_project_files() is True
      and os.path.isfile(os.path.join(work, "proj", "p", "p_praezise", "ergebnis.json")), str(os.listdir(os.path.join(work, "proj", "p"))))
w2 = M.MainWindow()
w2.show()
pump(5)
w2.load_project_file(os.path.join(work, "proj", "p", "p.json"))
pump(20)
check("Projekt laden: Exact-Ergebnis zurück, nicht veraltet, 3 Schritte",
      w2.praezise_ergebnis is not None and not w2._praezise_stale and len(w2.praezise_ergebnis.lastfall().schritte) == 3,
      str(meld[-1:]))
check("Projekt laden: Einstellungen Exact erhalten", w2.praezise_einst["stufe"] == 3 and w2.praezise_einst["fhg_max"] == 100_000)
QTest.mouseClick(w2.modus_praezise_btn, Qt.LeftButton)
pump(20)
check("Geladenes Ergebnis wird angezeigt (Skala Exact, Auswahl 3 Schritte)", bool(w2.actors.get("results"))
      and w2._schritt_anzahl() == 3 and any("Exact" in t_ for t_ in w2.plotter.scalar_bars.keys()))
w2.close()
# Bericht Exact
from src.postprocessing import bericht as B                                                  # noqa: E402
pdf = os.path.join(work, "bericht_p5.pdf")
ziel["pfad"] = pdf
fort = []
r = B.erstelle_praezise(w, pdf, lambda *a: fort.append(a))
html = open(os.path.splitext(pdf)[0] + ".html", encoding="utf-8").read()
check("Bericht Exact: PDF und HTML, mehrere Seiten", os.path.isfile(pdf) and r["seiten"] >= 2 and os.path.getsize(pdf) > 20_000,
      f"{r['seiten']} Seiten, {r['groesse_b'] / 1e3:.0f} kB, {r['dauer_s']:.1f} s")
for stichwort in ("Exact-Rechnung", "Werkstoffgesetze", "Kennlinie", "Lastschritte und Konvergenz", "Ergebnisse je Lastschritt",
                  "Tet10", "elastisch-plastisch", "Grenzen der Exact-Rechnung"):
    check(f"Bericht Exact enthält „{stichwort}“", stichwort in html)
check("Bericht Exact: Bilder eingebettet (Ergebnis, Kraft-Weg, Kennlinie)", html.count("data:image/png;base64") >= 2, str(html.count("data:image/png")))
# veraltet
w._praezise_stale = True
try:
    B.erstelle_praezise(w, pdf)
    check("Bericht: veraltetes Exact-Ergebnis wird nicht berichtet", False)
except B.BerichtFehler as e:
    check("Bericht: veraltetes Exact-Ergebnis wird nicht berichtet", "veraltet" in str(e))
w._praezise_stale = False
w.close()

# ------------------------------------------------------------------------------------------------ 5 Lochplatte: Rapid + Exact
print("== 5 Lochplatte: Vergleich Rapid ↔ Exact, Bericht mit Abschnitt", flush=True)
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w.load_project_file(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte.json"))
pump(20)
w.res_spinbox.setValue(60)
w.set_reiter(3)
w.on_voxelize()
w.on_solve()
pump(30)
check("Rapid gerechnet", w.computed_results is not None)
g0, grund = w.praezise_gegenueberstellung()
check("Vergleich ohne Exact-Ergebnis: Hinweis statt Fenster", g0 is None and "Exact" in grund, grund)
rechne_praezise(w, aus_voxel=True)
check("Lochplatte Exact gerechnet", w.praezise_ergebnis is not None, str(meld[-2:]))
check("Standard der Zwischenergebnisse: nur Schrittenden (schnell)", w.praezise_einst["inkremente"] == "schrittende"
      and w.praezise_ergebnis.auftrag.ausgabe.inkremente == "schrittende")
kwl = w.on_praezise_kraft_weg()
pump(3)
check("Kraft-Weg bei „nur Schrittenden“: Hinweis und Knopf „Feinere Kurve rechnen“", kwl.fein_btn.isVisibleTo(kwl) and "nur einen Punkt" in kwl.info.text(),
      kwl.info.text()[:120])
aufrufe = []
w.on_solve_praezise = lambda case=None: aufrufe.append(case)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
kwl.fein_btn.click()
check("Feinere Kurve: Einstellung „alle Inkremente“ gesetzt und Rechnung angestoßen", w.praezise_einst["inkremente"] == "alle" and aufrufe == [None]
      and w._praezise_inkremente() == "alle")
del w.on_solve_praezise
w.praezise_einst["inkremente"] = "schrittende"
kwl.close()
vw = w.on_praezise_vergleich()
pump(10)
check("Vergleichsfenster: Größen Von-Mises, Verschiebung, Tabelle mit Maximum, Minimum und 5 Abweichungen",
      vw is not None and vw.field_combo.findText("Spannung Von-Mises (MPa)") >= 0 and vw.tabelle.rowCount() == 7,
      f"{vw.tabelle.rowCount() if vw else '-'} Zeilen")
vm = vw.ergebnis()
check("Vergleich: Exact-Spitze am Lochrand höher als die Voxelspitze (Doku 33 PR2: Kerbe)", vm["max_praezise"][0] > vm["max_schnell"][0],
      f"Exact {vm['max_praezise'][0]:.1f} gegen Rapid {vm['max_schnell'][0]:.1f} MPa")
check("Vergleich: Abstand der Schnellfläche zu den Randknoten klein (≤ 1 Voxelkante)", w.pitch and vw.g.abstand_max <= 1.0 * float(w.pitch) * 1.5,
      f"{vw.g.abstand_max:.3f} mm, Voxel {float(w.pitch):.3f} mm")
sz, pz = vw.sonde()
check("Sonde: beide Werte an der größten Abweichung", np.isfinite(sz) and np.isfinite(pz) and pz > sz > 0, f"Rapid {sz:.2f}, Exact {pz:.2f}")
sp, sn, pr = vw.pfad_werte(60)
check("Pfad: 60 Punkte, beide Kurven fast durchgehend mit Werten (Standardende liegt im Material)",
      len(sp) == 60 and np.isfinite(sn).sum() >= 50 and np.isfinite(pr).sum() >= 55,
      f"{np.isfinite(sn).sum()} bzw. {np.isfinite(pr).sum()} gültige Punkte")
vw.modus["praezise"].setChecked(True)
pump(5)
vw.modus["schnell"].setChecked(True)
pump(5)
csvp = vw.tabelle_csv(os.path.join(work, "vgl.csv"))
check("Vergleich: CSV mit 7 Zeilen + Kopf", len(open(csvp, encoding="utf-8-sig").read().splitlines()) == 8)
vw.close()
pdf2 = os.path.join(work, "bericht_loch.pdf")
w.set_modus("schnell")
pump(20)
r2 = B.erstelle(w, pdf2)
html2 = open(os.path.splitext(pdf2)[0] + ".html", encoding="utf-8").read()
check("Rapid-Bericht mit Exact-Ergebnis: Unterabschnitt „Exact-Rechnung“ mit Vergleich", "Exact-Rechnung (Tetraedernetz" in html2
      and "Formeln:" in html2 and "Vergleich mit der Rapid-Rechnung" in html2, f"{r2['seiten']} Seiten")
check("Vergleichstabelle im Bericht (Von-Mises mit Spitzen)", "Abweichung 1 bei" in html2 and "Größter Wert" in html2)
w.set_modus("praezise")
pump(20)
w._praezise_stale = False
vorher = w.praezise_ergebnis
w.praezise_ergebnis = None
w._praezise_ergebnis_verwerfen()
r3 = B.erstelle(w, os.path.join(work, "bericht_ohne.pdf"))
html3 = open(os.path.join(work, "bericht_ohne.html"), encoding="utf-8").read()
check("Rapid-Bericht ohne Exact-Ergebnis: kein Exact-Abschnitt", "Formeln:" in html3 and "Exact-Rechnung" not in html3)
w.close()

# ------------------------------------------------------------------------------------------------ 6 Kontakt (eingesetzte Felder)
print("== 6 Kontakt, Status, Schlupf, Schrauben (Felder in das P5-Ergebnis eingesetzt: Anzeige, Baum, Kanäle, Bericht)", flush=True)
import copy                                                                                  # noqa: E402
from src.praezise.auftrag import Kontaktpaar, Schraube                                       # noqa: E402
e6 = copy.deepcopy(erg)
e6.auftrag.kontakte.append(Kontaktpaar(bauteil_a=0, bauteil_b=0, art="frictional", mu=0.2))
e6.auftrag.schrauben.append(Schraube(schluessel="s1", bauteil=0, kraft=10000.0, anziehschritt=1, anzeige="Schraube 1"))
nn = len(e6.netz.knoten)
for lf6 in e6.lastfaelle.values():
    for k_, pf in enumerate(lf6.schritte + lf6.inkremente):
        stufe = int(np.ceil(float(pf.get("zeit", k_ + 1)) - 1e-9))              # Schritt, zu dem der Ausgabepunkt gehört
        st = np.full(nn, np.nan)
        st[:50], st[50:100], st[100:150], st[150:200] = 0.0, 1.0, 2.0, 3.0
        sl = np.full(nn, np.nan)
        sl[100:150] = 0.01 * stufe
        pf["nodal_contact_status"], pf["nodal_contact_slip"] = st, sl
        pf["nodal_contact_pressure"] = np.where(np.isfinite(st), 5.0 * stufe, np.nan)
        pf["contact_summary"] = [dict(index=0, art="frictional", normal_force=1000.0 * stufe, friction_force=200.0 * stufe, max_pressure=12.5,
                                      knoten_geschlossen=150, knoten_haftend=50, knoten_gleitend=50, reib_verhaeltnis=0.2, flaeche_kontakt=10.0)]
        pf["bolt_forces"] = [10000.0 * stufe]
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w.load_project_file(os.path.join(CASES, "P5_Zugstab_elastisch_plastisch.json"))
pump(20)
QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
pump(10)
w._praezise_uebernehmen(e6)
pump(10)
items = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
check("Ergebnisliste: Kontaktdruck, Schlupf, Status", "Kontaktdruck (MPa)" in items and "Kontakt-Schlupf (mm)" in items and "Kontaktstatus" in items, str(items[-6:]))
w.result_combo.setCurrentText("Kontaktstatus")
pump(10)
st = np.asarray(w.result_surface.point_data["Kontaktstatus"], float)
check("Kontaktstatus: nur 0, 1, 2 (3 → 1 wie im Rapid-Modus), Gleiten kommt vor", set(np.unique(st[np.isfinite(st)])) <= {0.0, 1.0, 2.0} and (st == 2).any(),
      str(np.unique(st[np.isfinite(st)])))
w.result_combo.setCurrentText("Kontakt-Schlupf (mm)")
pump(10)
sl1 = float(np.nanmax(w.result_surface.point_data["Kontakt-Schlupf (mm)"]))
w.zeige_praezise_schritt(1)
pump(10)
sl0 = float(np.nanmax(w.result_surface.point_data["Kontakt-Schlupf (mm)"]))
check("Schlupf je Schritt (Schritt 1 kleiner als Schritt 3)", 0 < sl0 < sl1, f"{sl0:.3f} < {sl1:.3f} mm")
wurzeln = [w.eval_model.item(r).text() for r in range(w.eval_model.rowCount())]
check("Baum: Kontakt (Exact) und Schraubenkräfte", "Kontakt (Exact)" in wurzeln and "Schraubenkräfte (Exact)" in wurzeln, str(wurzeln))
kt = [w.eval_model.item(r) for r in range(w.eval_model.rowCount()) if w.eval_model.item(r).text() == "Kontakt (Exact)"][0].child(0).text()
check("Kontaktzeile Schritt 1: Normalkraft 1000 N, Reibkraft 200 N, Knoten", "1000" in kt and "200" in kt and "gleiten 50" in kt, kt)
k6 = PA.kanaele(e6)
check("Kanäle: Kontaktkraft, Reibkraft, Schraubenkraft an den Inkrementen", all(n_ in k6 for n_ in ("Kontaktkraft Paar 1 (N)", "Reibkraft Paar 1 (N)", "Schraubenkraft 1 (N)"))
      and k6["Kontaktkraft Paar 1 (N)"]["v"][-1] == 3000.0, str([n_ for n_ in k6 if "kraft" in n_]))
x6, y6 = PA.kurve(k6, [n_ for n_ in k6 if n_.startswith("Weg X")][0], "Kontaktkraft Paar 1 (N)")
check("Kraft-Weg: Kontaktkraft über dem Weg (Kanal mit weniger Punkten gibt die Zeiten)", len(x6) == len(y6) >= 4 and y6[-1] == 3000.0, f"{len(x6)} Punkte")
d6 = PA.bericht_daten(e6)
check("Berichtsdaten: Kontaktpaar mit Kräften und Knotenzahlen, Schraube mit Verlauf", d6["kontakte"][-1]["normal_force"] == 3000.0
      and d6["kontakte"][-1]["knoten_gleitend"] == 50 and d6["schrauben"][-1]["verlauf"] == [10000.0, 20000.0, 30000.0])
r6 = B.erstelle_praezise(w, os.path.join(work, "bericht_kontakt.pdf"))
h6 = open(os.path.join(work, "bericht_kontakt.html"), encoding="utf-8").read()
check("Bericht: Abschnitt Kontakt und Schrauben mit Reibung und Schraubenkraft", "Kontakt und Schrauben" in h6 and "Reibung" in h6 and "Sollkraft" in h6,
      f"{r6['seiten']} Seiten")
ordner6 = os.path.join(work, "e6")
PA.speichern(e6, ordner6)
e6b, _ = PA.laden(ordner6)
sb = e6b.lastfall().schritte[0]
check("Speichern/Laden: Status, Schlupf, Kontaktzusammenfassung, Schraubenkraft bleiben", np.allclose(np.nan_to_num(sb["nodal_contact_status"], nan=-1), np.nan_to_num(e6.lastfall().schritte[0]["nodal_contact_status"], nan=-1))
      and sb["contact_summary"][0]["normal_force"] == 1000.0 and sb["bolt_forces"] == [10000.0])
w.close()

# ------------------------------------------------------------------------------------------------ 7 Kontakt (optional, P16)
if MIT_KONTAKT:
    print("== 7 P16 Reibkontakt: Status, Schlupf, Kontaktzeilen", flush=True)
    w = M.MainWindow()
    w.show()
    pump(10)
    w.load_project_file(os.path.join(CASES, "P16_Rutschgrenze_Gleiten.json"))
    pump(20)
    t0 = time.time()
    rechne_praezise(w, aus_voxel=False)
    info(f"P16 gerechnet in {time.time() - t0:.0f} s")
    items = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    check("Ergebnisliste: Kontaktdruck, Schlupf, Status", "Kontaktdruck (MPa)" in items and "Kontakt-Schlupf (mm)" in items and "Kontaktstatus" in items, str(items[-8:]))
    w.result_combo.setCurrentText("Kontaktstatus")
    pump(10)
    st = np.asarray(w.result_surface.point_data["Kontaktstatus"], float)
    check("Kontaktstatus: nur 0, 1, 2 (3 → 1), Gleiten kommt vor", set(np.unique(st[np.isfinite(st)])) <= {0.0, 1.0, 2.0} and (st == 2).any(),
          str(np.unique(st[np.isfinite(st)])))
    wurzeln = [w.eval_model.item(r).text() for r in range(w.eval_model.rowCount())]
    check("Baum: Kontakt (Exact)", "Kontakt (Exact)" in wurzeln, str(wurzeln))
    kv = w.on_praezise_kraft_weg()
    check("Kraft-Weg: Kontaktkraft als Kanal", any(kv.y_combo.itemText(i).startswith("Kontaktkraft") for i in range(kv.y_combo.count())))
    w.close()

shutil.rmtree(work, ignore_errors=True)
print("ALLE PASS" if ok else "FEHLER", flush=True)
sys.exit(0 if ok else 1)
