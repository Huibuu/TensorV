# testart: cpu
"""EF1 (Runde P Teil 2, Welle 6): Exact-Ablauf – Voranschläge, Startfrage, Fortschritt, Hängerwächter-Text.
Aufruf: venv/Scripts/python.exe tests/test_ef1.py
Abschnitte: P Prozessortext (N162). Weitere Abschnitte (Voranschläge N164/N149, Startfrage N134/N144, Residuum N165) folgen."""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ok = True
n_pass = n_fail = 0


def check(name, cond, info=""):
    global ok, n_pass, n_fail
    ok &= bool(cond)
    if cond:
        n_pass += 1
    else:
        n_fail += 1
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src import haengerwaechter as HW

# ---------------------------------------------------------------- P: Prozessortext (N162)
# Anwender: Meldung „Prozessor 135 %“ bei 14 % im Task-Manager (16 logische Kerne: 135 % = 1,35 Kerne = 8,4 %)
check("P1 Anteil an allen Kernen: 135 % bei 16 Kernen = 8,4 %", abs(HW.anteil_alle_kerne(135.0, 16) - 8.4375) < 1e-9)
t = HW.prozessor_text(135.0, 16)
check("P2 Text nennt Anteil und Kerne", "8 % aller Kerne" in t and "1,4 von 16 Kernen" in t, t)
check("P3 ohne Kernangabe: aus dem Rechner", HW.kerne_anzahl() >= 1)


def wzeile(cpu, kerne):
    """Anzeigezeile des Wächters nach 35 s Stille bei Messwert `cpu` (Kerne × 100 %) auf einem Rechner mit `kerne` Kernen."""
    alt = HW.kerne_anzahl
    HW.kerne_anzahl = lambda: kerne
    try:
        t = [0.0]
        w = HW.Haengerwaechter("Test", uhr=lambda: t[0], messer=lambda: (cpu, 0.0), blinker=lambda h: None,
                               anzeige=lambda a, b: None)
        while w.still_s() < 35:
            t[0] += 5.0
            w.pruefe()
        return w.text()
    finally:
        HW.kerne_anzahl = alt


s1, t1 = wzeile(135.0, 16)
check("P4 135 % von 16 Kernen: kein „hohe Auslastung“", s1 >= 1 and "aber (hohe" not in t1 and "arbeitet aber" in t1, t1)
s2, t2 = wzeile(1400.0, 16)
check("P5 1 400 % von 16 Kernen (87 %): „hohe Auslastung“", "hohe Auslastung" in t2, t2)

# ---------------------------------------------------------------- S: Startfrage „Zwischenschritte“ (N134/N144)
import shutil
import tempfile
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M

REF = "<Referenzordner>"
FAELLE = {
    "Schnapphaken": os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken.json"),
    "Kragbalken": os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken.json"),
    "Spindel": os.path.join(REF, "N133_Spindel", "Spindel_kurz", "Spindel_kurz.json"),
}
tmp = tempfile.mkdtemp(prefix="ef1_")


def laden(name):
    quelle = os.path.dirname(FAELLE[name])
    ziel = os.path.join(tmp, name)
    shutil.copytree(quelle, ziel)                      # nur auf Kopien arbeiten
    w = M.MainWindow()
    w.load_project_file(os.path.join(ziel, os.path.basename(FAELLE[name])))
    app.processEvents()
    return w


w = laden("Schnapphaken")
w.modus = "schnell"
p = w.zwischenschritte_plan()
check("S1 Schnapphaken Rapid: keine Frage, das Programm wählt selbst (N134)",
      not p["frage"] and (p["n_auto"] or 0) >= 10, p)
w.modus = "praezise"
p = w.zwischenschritte_plan()
check("S1b Schnapphaken Exact: ebenso keine Frage", not p["frage"], p)
w.close()

if os.path.exists(FAELLE["Kragbalken"]):
    w = laden("Kragbalken")
    w.modus = "praezise"
    p = w.zwischenschritte_plan()
    check("S2 Kragbalken Exact linear ohne Kontakt: keine Frage (N144)", not p["frage"], p)
    w.close()

if os.path.exists(FAELLE["Spindel"]):
    w = laden("Spindel")
    w.modus = "schnell"
    p = w.zwischenschritte_plan()
    check("S3 Spindel Rapid (Kontakt, kein Weg, Drehung am Fernpunkt): Frage kommt", p["frage"], p)
    w.modus = "praezise"
    p = w.zwischenschritte_plan()
    check("S4 Spindel Exact (nichtlinear): Frage kommt", p["frage"], p)
    w.close()
else:
    print("HINWEIS: Spindel_kurz fehlt – S3/S4 übersprungen")
shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- V: Voranschläge innerhalb Faktor 2 (N164/N149), Messwerte Doku 59
# Zahlen: Spindel_kurz Exact Mittel „aus Rapid verfeinern“ 298 260 FHG / 1 170,8 s (B15 Teil 1); ZR_S0 Exact Grob ohne Referenz
# 65 229 FHG / 29,6 s (B15 Teil 2); Schnapphaken 3 mm Rapid 39,2 s, Prüfliste vorher „ca. 2 s“ (B12). Vorher (v5.3.98): 20 000 FHG / 6 s,
# 3 000 FHG / 0 s, ca. 2 s.
os.environ["FEM_RECHENZEITEN"] = os.path.join(tmp, "keine_zeiten.json")      # ohne Vorgeschichte: Modell allein
from src.ui import praezise_fenster as PFF
from src.ui import resources as RES


def im_faktor(ist, soll, f=2.0):
    return soll / f <= ist <= soll * f


tmp = tempfile.mkdtemp(prefix="ef1v_")
os.environ["FEM_RECHENZEITEN"] = os.path.join(tmp, "keine_zeiten.json")
tabelle = []
if os.path.exists(FAELLE["Spindel"]):
    w = laden("Spindel")
    w.modus = "schnell"
    fhg = w._praezise_fhg_schaetzung(w.praezise_einst)
    t, ram = PFF.zeit_ram_text(fhg, w._praezise_nichtlinear(), 1.0, w._praezise_hat_kontakt())
    tabelle.append(("Spindel", fhg, 298_260, t, 1170.8))
    check("V1 Spindel Exact: Freiheitsgrade innerhalb Faktor 2 (298 260)", im_faktor(fhg, 298_260), f"{fhg:,.0f}")
    check("V2 Spindel Exact: Zeit innerhalb Faktor 2 (1 170,8 s)", im_faktor(t, 1170.8), f"{t:.0f} s")
    w.computed_results = object()
    check("V2b Rapid-Hinweis nennt dieselben Zahlen", "etwa" in w.exact_empfehlung() and "Freiheitsgrade" in w.exact_empfehlung(),
          w.exact_empfehlung())
    w.close()
# EF2: ZR_S0 liegt seit EX4 (N175) im Unterordner „alt_mit_Eingriffsstoerung“ – dieselbe Datei, V3/V4 gelten weiter
zr = next((p for p in (os.path.join(REF, "GW2_Zahnradpaar", u, "ZR_S0", "ZR_S0.json") for u in ("", "alt_mit_Eingriffsstoerung"))
           if os.path.exists(p)), None)
if zr is None:
    print("HINWEIS: ZR_S0 fehlt – V3/V4 übersprungen")
else:
    FAELLE["Zahnrad"] = zr
    w = laden("Zahnrad")
    w.modus = "schnell"
    fhg = w._praezise_fhg_schaetzung(w.praezise_einst)
    t, ram = PFF.zeit_ram_text(fhg, w._praezise_nichtlinear(), 1.0, w._praezise_hat_kontakt())
    tabelle.append(("Zahnrad", fhg, 65_229, t, 29.6))
    check("V3 Zahnrad Rapid-Hinweis: Freiheitsgrade innerhalb Faktor 2 (65 229)", im_faktor(fhg, 65_229), f"{fhg:,.0f}")
    check("V4 Zahnrad Rapid-Hinweis: Zeit innerhalb Faktor 2 (29,6 s)", im_faktor(t, 29.6), f"{t:.1f} s")
    w.close()
w = laden("Schnapphaken")
w.modus = "schnell"
n_vox = w.actors["voxel"][0].mapper.GetInput().n_cells
teil = w.teilschritte_schaetzung()
z = RES.zeit_schaetzen(n_vox, 1, ["frictional"], "", teilschritte=teil)["t"]
tabelle.append(("Schnapphaken", None, None, z, 39.2))
check("V5 Schnapphaken Prüfliste/Bericht: Dauer innerhalb Faktor 2 (39,2 s)", im_faktor(z, 39.2), f"{z:.1f} s bei {teil} Teilschritten, {n_vox} Voxel")
from src import preflight as PRE
txt = " ".join(str(i.get("text", "")) for i in PRE.pruefe_modell(w) if "Rechendauer" in str(i.get("title", "")))
check("V6 Prüfliste enthält die Schätzung mit Teilschritten", "Teilschritte" in txt, txt)
w.close()
shutil.rmtree(tmp, ignore_errors=True)
print("Tabelle (Fall, FHG geschätzt, FHG gemessen, Zeit geschätzt s, gemessen s):", tabelle, flush=True)

# ---------------------------------------------------------------- R: Residuum-Kurve und Restzeit (N165)
from src.praezise import ccx_lauf as CL

CVG = """SUMMARY OF C0NVERGENCE INFORMATION
  STEP   INC  ATT   ITER     CONT.   RESID.        CORR.      RESID.      CORR.
                              EL.    FORCE         DISP       FLUX        TEMP.
                              (#)     (%)           (%)        (%)         (%)
     1     1     1     1    44874  0.1666E+03  0.1000E+03  0.0000E+00  0.0000E+00
     1     1     1     2    25023  0.2782E+02  0.4072E+02  0.0000E+00  0.0000E+00
     1     1     1     7    10878  0.5361E-02  0.2923E+02  0.0000E+00  0.0000E+00

SUMMARY OF JOB INFORMATION
  STEP      INC     ATT  ITRS     TOT TIME     STEP TIME      INC TIME
     1          1     1    33  0.100000E+00  0.100000E+00  0.100000E+00
"""
tmp_r = tempfile.mkdtemp(prefix="ef1r_")
pfad = os.path.join(tmp_r, "lf1.cvg")
with open(pfad, "w", encoding="utf-8") as fh:
    fh.write(CVG)
lauf = CL.ProzessLauf(["x"], tmp_r, parser=CL.CcxZeilen(schritte=1))
lauf._cvg_pfad = pfad
fs = lauf.cvg_nachlesen()
check("R1 Konvergenzdatei: 3 Iterationen mit Residuum, Schlussübersicht nicht mitgelesen",
      len(fs) == 3 and [f.iteration for f in fs] == [1, 2, 7], [(f.iteration, f.residuum) for f in fs])
check("R2 Residuum relativ in voller Genauigkeit (Spindel Iteration 7: 5,361e-5)", abs(fs[2].residuum - 5.361e-5) < 1e-12, fs[2].residuum)
check("R3 zweiter Aufruf liefert nichts doppelt", lauf.cvg_nachlesen() == [])
pz = lauf.parser
check("R4 Bildschirmzeile „largest residual force= 0.000000“ erzeugt danach keinen zweiten Punkt",
      pz.zeile(" largest residual force= 0.000000 in node 1 and dof 1") is None)
shutil.rmtree(tmp_r, ignore_errors=True)

from src.ui.praezise_fenster import PraeziseFortschritt, rest_text
w_f = PraeziseFortschritt(None, "Test")
for f in fs:
    w_f.fortschritt(f)
punkte = len(w_f.kurve._x[:w_f.kurve._n])
check("R5 Residuum-Diagramm hat Punkte (Spindel Iteration 7 …)", punkte == 3, punkte)
f0 = CL.Fortschritt(phase="rechnen", text="x", anteil=0.0, rest_s=231.0, durchlauf=1, durchlaeufe=4)
check("R6 Restzeit läuft herunter (nach 60 s: noch ca. 2 min 51 s)", "2 min 51" in rest_text(f0, 60.0), rest_text(f0, 60.0))
check("R7 Restzeit überschritten: „unbekannt“ statt eingefrorener Zahl (N165: stand 4 min unverändert)",
      "unbekannt" in rest_text(f0, 300.0) and "noch ca." not in rest_text(f0, 300.0), rest_text(f0, 300.0))
w_f._rest_f, w_f._rest_t = f0, time.time() - 300.0      # EF1: der Zeitgeber führt die Restzeit nach (ohne neue Meldung)
w_f.abbrechen_btn.setEnabled(True)
w_f._rest_tick()
check("R9 Zeitgeber setzt die Restzeit ohne neue Meldung auf „unbekannt“", "unbekannt" in w_f.rest_label.text(), w_f.rest_label.text())
check("R8 Achse nimmt Residuum 1,666 (166 %) mit, Kurve sichtbar (obere Grenze >= 10)", w_f.diagramm._home["y"][1] >= 10.0,
      w_f.diagramm._home["y"])
w_f.close()

# ---------------------------------------------------------------- G: Exact im großen Fortschrittsfenster (N166)
w = M.MainWindow()
panel = w._praezise_panel("Exact Rechnung", gross=True)
check("G1 Exact-Rechnung: Fortschrittsfeld ersetzt die 3D-Ansicht (wie Rapid)",
      w.central_stack.currentWidget() is panel and w.central_stack.indexOf(panel) >= 0)
w.resize(1500, 950)
w.show()
M.pump(8) if hasattr(M, "pump") else app.processEvents()
check("G1b EF2 (N166): großes Feld ohne Höhenbegrenzung, Diagramm lesbar groß (>= 250 px hoch, vorher höchstens 340 px für das ganze Feld)",
      panel.maximumHeight() > 1000 and panel.diagramm.height() >= 250, (panel.maximumHeight(), panel.diagramm.height()))
w._praezise_laeuft = True
w._praezise_sperren(True)
check("G2 Abbrechen-Knopf bleibt bedienbar, Eingaben gesperrt",
      panel.abbrechen_btn.isEnabled() and not w.main_dock.isEnabled() and not w.top_bar.isEnabled())
w._praezise_thread = None
w._zwischen_thread = None
w._praezise_ende()
check("G3 nach der Rechnung: 3D-Ansicht wieder da, Feld mit Zusammenfassung unter der Ansicht",
      w.central_stack.currentIndex() == 0 and w.central_stack.indexOf(panel) < 0 and w._central_layout.indexOf(panel) >= 0
      and w.main_dock.isEnabled(), (w.central_stack.currentIndex(), w._central_layout.indexOf(panel)))
check("G3b EF2: unter der 3D-Ansicht wieder auf 340 px begrenzt", panel.maximumHeight() == 340, panel.maximumHeight())
w._praezise_panel_weg()
check("G4 Schließen entfernt das Feld", w._praezise_fenster is None and w._central_layout.indexOf(panel) < 0)
p2 = w._praezise_panel("Vernetzen")
check("G5 Netzvorschau bleibt klein (3D-Ansicht sichtbar)", w.central_stack.currentIndex() == 0 and w._central_layout.indexOf(p2) >= 0)
w._praezise_panel_weg()
import inspect
check("G6 EF2 (N166): Vernetzen läuft im großen Feld (Aufruf mit gross=True), danach wieder klein",
      'self._praezise_panel("Vernetzen", gross=True)' in inspect.getsource(M.MainWindow.on_praezise_vernetzen)
      and "_praezise_panel_klein()" in inspect.getsource(M.MainWindow._praezise_ende))
w.close()

# ---------------------------------------------------------------- E: EF2 Schätzungen gegen die Messwerte (N149/N164), R10 Restzeit (N165)
# Messwerte aus gespeicherten Exact-Ergebnissen (Doku 33 „## EF2“): (Größenfeld-Voranschlag, erzeugtes Netz)
FELD_NETZ = [("Schnapphaken P18 Grob", 10_521, 19_740), ("Schnapphaken P18 Probe", 11_511, 17_847), ("Schnapphaken Beispiel", 24_487, 36_699),
             ("Zahnrad ZR_V0_S0", 53_597, 82_980), ("Kleiderhaken", 65_734, 81_384), ("Spindel Moment", 169_442, 162_093),
             ("Spindel ohne Referenz", 241_676, 219_789), ("Spindel mit Referenz", 317_611, 277_857), ("Kühlkörper", 150_004, 145_017)]
for nm, est, ist in FELD_NETZ:
    k = min(PFF.fhg_aus_feld(est), 300_000.0 if "Spindel" in nm else 1e9)
    check(f"E1 FHG {nm}: Voranschlag innerhalb Faktor 1,5 ({ist:,})".replace(",", " "), im_faktor(k, ist, 1.5), f"{k:,.0f} (roh {est:,})")
for nm, est, ist in (("Zahnrad Nachtest 2 (a)", 54_000, 107_793), ("Zahnrad Nachtest 2 (b)", 54_000, 122_922)):
    k = PFF.fhg_aus_feld(est)
    check(f"E1b FHG {nm}: innerhalb Faktor 2 (Grenze: Rollentausch/Netz mit Referenz, Doku 33 EF2)", im_faktor(k, ist, 2.0), f"{k:,.0f} gegen {ist:,}")
# ccx-Zeit: (FHG gemessen, Teilschritte, ccx s) – nur Fälle mit etwa der angenommenen Iterationszahl
for nm, fhg, ts, ccx in (("Schnapphaken 28 Teilschritte", 36_699, 28, 204.0), ("Zahnrad ZR_V0_S0", 82_980, 2, 58.0),
                         ("Spindel mit Referenz 27 It.", 298_260, 2, 579.0),
                         ("Schnapphaken P18 68 Inkremente", 19_740, 68, 231.5)):
    n_, c_, r_ = PFF.zeit_teile(fhg, True, 1.0, True, ts)
    check(f"E2 ccx-Zeit {nm}: innerhalb Faktor 1,5 ({ccx:g} s)", im_faktor(c_, ccx, 1.5), f"{c_:.0f} s")
for nm, fhg, ts, ccx in (("Spindel EX3 mit Referenz (46 It.)", 277_857, 2, 991.5), ("Spindel EX3 ohne Referenz", 219_789, 2, 820.9),
                         ("Zahnrad ZR_S0 Grob (nur 10 It.)", 65_229, 2, 29.6)):
    n_, c_, r_ = PFF.zeit_teile(fhg, True, 1.0, True, ts)
    check(f"E2b ccx-Zeit {nm}: innerhalb Faktor 2 (Grenze: 27 … 48 Iterationen je nach Lauf) ({ccx:g} s)", im_faktor(c_, ccx, 2.0), f"{c_:.0f} s")
t1 = PFF.zeit_ram_text(36_699, True, 1.0, True, 1)[0]
t28 = PFF.zeit_ram_text(36_699, True, 1.0, True, 28)[0]
check("E3 mehr Teilschritte → längere Zeit (28 gegen 1 Teilschritt)", t28 > 3 * t1, (t1, t28))
# R10: Restzeit aus Verlauf und Voranschlag – Schnapphaken (Nachtest 2): bei 10 % Last und 12 s stand „noch ca. 28 s“, gerechnet 204 s
r = PFF.rest_gemischt(28.0, 0.10, 200.0, 12.0)
check("R10 Restzeit am Anfang aus dem Voranschlag (bei 10 % Last, 12 s: 150 … 200 s statt 28 s)", 150.0 <= r <= 200.0, r)
check("R11 Restzeit nie unter dem Verlauf", PFF.rest_gemischt(500.0, 0.5, 200.0, 100.0) >= 500.0)
check("R12 mit Last gegen 100 % zählt der Verlauf", abs(PFF.rest_gemischt(10.0, 0.97, 200.0, 190.0) - 10.0) < 6.0,
      PFF.rest_gemischt(10.0, 0.97, 200.0, 190.0))
check("R13 ohne Voranschlag unverändert", PFF.rest_gemischt(28.0, 0.1, None, 12.0) == 28.0)
f_sh = CL.Fortschritt(phase="rechnen", text="x", anteil=0.10, rest_s=28.0, durchlauf=1, durchlaeufe=2, rest_art="inkremente")
check("R14 Text mit Voranschlag: „noch ca. 2 min …“ statt „noch ca. 28 s“", "28 s" not in rest_text(f_sh, 0.0, 200.0, 12.0)
      and "min" in rest_text(f_sh, 0.0, 200.0, 12.0), rest_text(f_sh, 0.0, 200.0, 12.0))

print(f"\n{n_pass} PASS, {n_fail} FAIL")
print("ALLE TESTS OK" if ok else "FEHLER", flush=True)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden  # noqa: E402 – RR2: Ende ohne Absturz in ExitProcess (Exit 3221225477), wie TR3/RR1
beenden(0 if ok else 1)
