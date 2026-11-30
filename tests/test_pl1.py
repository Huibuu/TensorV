# testart: gpu
"""PL1 (v5.3.69, Runde P Teil 2): Werkstoff-Kennlinie und Plastizität (Befunde N46, N53, N41, N42, N44, N48 der
Nutzerprüfung, Doku 59).
Aufruf: venv\\Scripts\\python.exe tests\\test_pl1.py      (offscreen; Teil 3 rechnet Rapid (GPU) und Exact (CalculiX))

  1. Werkstoffdialog (N46, N41, N42): PA6 der Werkstoffliste, Bilinear 50 / 70 / 30 → nach OK und erneutem Öffnen steht
     die eigene Kurve (nicht wieder die Kurve der Liste); die Datensätze der Liste entfallen, E des Datensatzes bleibt.
     Kurzform: feste Beschriftung „Bruchdehnung A (%)“, Meldung bei A = 0,3 nennt Prozent, Re/E und den Vorschlag 30.
     Tabelle zeigt immer die Punkte der Kurve (Zeilenzahl = Kennlinie, Mindesthöhe).
  2. Hauptfenster (N46, N44, N48): Kragbalken (ein Bauteil). Werkstoff über „Werkstoff dieses Bauteils“ setzen und danach
     über das Band (ohne Bauteil) wechseln → der Wechsel wirkt (vorher verdeckte der Bauteil-Werkstoff den Standard);
     Baumzeile und Kurzinfo zeigen denselben Werkstoff. Eigene Kennlinie über den Dialog → Projekt speichern, neu laden
     → Kennlinie unverändert, und die Exact-Eingabedatei (*PLASTIC) enthält genau diese Kurve.
  3. Rechnen (N53): Kragbalken PA6 (Liste), Kraft −700 N.
     Rapid: Hinweis „Streckgrenze überschritten“ erklärt, dass die Kennlinie nur im Modus Exact wirkt.
     Exact: Von-Mises an den Integrationspunkten ≤ Ende der Kennlinie 83,6 MPa (+0,1 %), Knotenwerte darüber werden im
     Ergebnis erklärt (Hinweis). Traglast Kragbalken ideal-plastisch (σ_F = 240 MPa, weggesteuert):
     F_pl = σ_F·b·h²/(4·L) = 2400 N, ±5 %.
Bilder: screenshots/ergebnisse/test_pl1_*.png (nicht im Repository).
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
from prozessende import beenden                                      # noqa: E402 – RR1: Ende ohne Absturz in ExitProcess (Exit 3221225477)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True
T0 = time.time()


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


work = tempfile.mkdtemp(prefix="fem_pl1_")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "werkstoffe_eigene.json")   # Nutzerdatei nie anfassen
BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)

from PySide6.QtCore import QEvent                                       # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QMessageBox,  # noqa: E402
                               QPushButton)
app = QApplication.instance() or QApplication(sys.argv)
from src import materials as MT                                         # noqa: E402
from src.fenster.werkstoff_dialog import WerkstoffDialog                # noqa: E402

PA6_NAME = "PA6 (Polyamid 6)"
PA6 = MT.bibliothek()["Kunststoffe"][PA6_NAME]
BASIS = {k: PA6[k] for k in ("E", "nu", "rho", "Re", "alpha", "lam", "c", "t_max")}
BILINEAR = MT.kennlinie_bilinear(3000.0, 50.0, 70.0, 0.30)


def pump(n=5):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


# ------------------------------------------------------------------------------------------- 1. Werkstoffdialog
print("--- 1. Werkstoffdialog (N46, N41, N42)", flush=True)
wd = WerkstoffDialog(None, {**BASIS, **MT.nichtlinear_teil(PA6)}, PA6_NAME)
check("N42: Tabelle zeigt die Punkte der Kennlinie der Liste (Zeilen = Punkte)",
      wd.tab_pl.rowCount() == len(PA6["kennlinie"]) == 15, wd.tab_pl.rowCount())
check("N42: Tabelle hat eine Mindesthöhe (nicht zusammengedrückt)", wd.tab_pl.minimumHeight() >= 150,
      wd.tab_pl.minimumHeight())
from PySide6.QtWidgets import QLabel                                    # noqa: E402
texte = [lb.text() for lb in wd.findChildren(QLabel)]
check("N41: feste Beschriftung „Bruchdehnung A (%)“ neben dem Feld, Platzhalter mit Beispiel",
      "Bruchdehnung A (%)" in texte and wd.ed_a.placeholderText().startswith("z. B."), wd.ed_a.placeholderText())
wd.ed_re.setText("50")
wd.ed_rm.setText("70")
wd.ed_a.setText("0,3")
b = wd.bilinear_befund() or ""
check("N41: Meldung bei A = 0,3 nennt Prozent, Re/E in % und den Vorschlag 30",
      "%" in b and "Re/E" in b and "1,67 %" in b and "30" in b, b)
meld = []
orig_warn = QMessageBox.warning
QMessageBox.warning = staticmethod(lambda *a, **k: meld.append(a[2] if len(a) > 2 else ""))
try:
    wd._bilinear()
finally:
    QMessageBox.warning = orig_warn
check("N41: Knopf mit A = 0,3 zeigt diese Meldung und lässt die Tabelle unverändert",
      meld and meld[0] == b and wd.tab_pl.rowCount() == 15, meld)
wd.ed_a.setText("30")
check("N41: A = 30 (%) ist in Ordnung", wd.bilinear_befund() is None, wd.bilinear_befund())
wd._bilinear()
k_tab = wd._kennlinie_tabelle()
check("N46: Bilinear 50 / 70 / 30 steht in der Tabelle (Fließbeginn 50,83 MPa wahr)",
      len(k_tab) == len(BILINEAR) and abs(k_tab[0][0] - 50.8333) < 1e-3, k_tab[:2])
erg = wd.ergebnis()
check("N46: Ergebnis ohne Datensätze der Liste (eigene Kurve ersetzt sie), Kennlinie = Bilinear",
      "temperatur_daten" not in erg and np.allclose(erg.get("kennlinie"), BILINEAR, rtol=1e-5)
      and erg.get("verhalten") == "elastisch_plastisch", sorted(erg))
check("N46: E/ν des gewählten Datensatzes bleiben für den Materialdialog (E 3000, ν 0,39)",
      wd.e_vorschlag() == (3000.0, 0.39), wd.e_vorschlag())
wd.grab().save(os.path.join(BILD, "test_pl1_dialog_bilinear.png"))
wd.close()
wd2 = WerkstoffDialog(None, {**BASIS, **erg}, PA6_NAME)
check("N46: erneut geöffnet steht die eigene Kurve (nicht 12,8 MPa der Liste)",
      np.allclose(wd2._kennlinie_tabelle(), BILINEAR, rtol=1e-5), wd2._kennlinie_tabelle()[:2])
wd2.close()
# Ohne eigene Kurve bleibt alles wie bisher: Zustand wählen behält die Datensätze (Temperaturabhängigkeit)
wd3 = WerkstoffDialog(None, {**BASIS, **MT.nichtlinear_teil(PA6)}, PA6_NAME)
wd3.zustand.setCurrentText("konditioniert")
e3 = wd3.ergebnis()
check("unverändert: Zustand „konditioniert“ ohne eigene Kurve behält die Datensätze (23 Punkte, Ende 48 MPa)",
      e3.get("temperatur_daten") and len(e3.get("kennlinie")) == 23 and e3["kennlinie"][-1][0] == 48.0,
      len(e3.get("kennlinie") or []))
wd3.close()
# Exact-Eingabe aus dem Werkstoff mit eigener Kurve: genau diese Kurve
from src.praezise.auftrag import Werkstoff                              # noqa: E402
from src.praezise.inp_schreiben import werkstoff_karten                 # noqa: E402
karten = werkstoff_karten(Werkstoff.aus_programm({**BASIS, **erg}), "W0")
zeilen_pl = karten.split("*PLASTIC")[1].split("*DENSITY")[0].strip().splitlines()
check("N46: Exact schreibt die eigene Kurve (*PLASTIC, 9 Zeilen, erste 50,83 MPa)",
      len(zeilen_pl) == len(BILINEAR) and zeilen_pl[0].startswith("50.833"), zeilen_pl[:2])

# ------------------------------------------------------------------------------------------- 2. Hauptfenster
print("--- 2. Hauptfenster (N44, N48, Speichern/Laden)", flush=True)
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung

projdir = os.path.join(work, "projekt")
os.makedirs(projdir)
for f in ("Kragbalken.json", "Kragbalken_model.stp"):
    shutil.copy(os.path.join(ROOT, "beispiele", "kragbalken", f), projdir)
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump()
w.load_project_file(os.path.join(projdir, "Kragbalken.json"))
pump(20)
check("Kragbalken geladen: ein Bauteil", len(w.cad_parts) == 1, len(w.cad_parts))
exec_orig = QDialog.exec


def materialdialog(kategorie=None, name=None, verhalten=None, merke=None):
    """Materialdialog bedienen: Werkstoff wählen; `verhalten(dialog)` bedient den Werkstoffverhalten-Dialog."""
    def fx(self):
        if self.windowTitle() == "Material definieren":
            if merke is not None:
                merke["E_feld"] = self.findChild(QLineEdit, "werkstoff_e").text()
            if kategorie:
                self.findChild(QComboBox, "werkstoff_gruppe").setCurrentText(kategorie)
                self.findChild(QComboBox, "werkstoff_liste").setCurrentText(name)
            if verhalten is not None:
                kn = [b_ for b_ in self.findChildren(QPushButton) if b_.text().endswith("…") and "elastisch" in b_.text()]
                kn[0].click()
            return QDialog.Accepted
        if self.windowTitle().startswith("Werkstoffverhalten") and verhalten is not None:
            verhalten(self)
            self.accept()
            return QDialog.Accepted
        return exec_orig(self)
    return fx


def bediene(part, **kw):
    QDialog.exec = materialdialog(**kw)
    try:
        w.on_material(part)
    finally:
        QDialog.exec = exec_orig
    pump()


def baum_material():
    m = w.setup_model
    return [m.item(r, 0).text() for r in range(m.rowCount()) if str(m.item(r, 0).data() or "").startswith("mat_")]


# Alter Zustand (wie im Projekt des Nutzers, N44/N48): Bauteil mit eigenem Werkstoff PA6, Standard Stahl
w.part_materials[0] = {**BASIS, **MT.nichtlinear_teil(PA6)}
w._baum_pflegen()
merke = {}
bediene(None, merke=merke)
check("N44: Materialdialog über das Band zeigt den wirksamen Werkstoff des Bauteils (E 3000, nicht 210000)",
      merke.get("E_feld", "").replace(".", "").replace(" ", "").startswith("3000"), merke)
bediene(None, kategorie="Metalle", name="Aluminium (Standard)")
e_wirk = w._part_material(0)["E"]
check("N48: Wahl über das Band wirkt (Aluminium, E ≈ 70000), kein verdeckender Bauteil-Werkstoff mehr",
      60000 <= e_wirk <= 75000 and 0 not in w.part_materials, (e_wirk, list(w.part_materials)))
w._baum_pflegen()
w._reiter = 1
w._reiter_info_aktualisieren()
info = w.reiter_info.text() if hasattr(w.reiter_info, "text") else ""
bz = baum_material()
e_txt = str(int(round(e_wirk)))
check("N44: Baumzeile zeigt den wirksamen Werkstoff (ohne „(Standard)“ beim Einzelteil)",
      bz and "(Standard)" not in bz[0] and e_txt in bz[0].replace(" ", "").replace(".", ""), bz)
check("N44: Kurzinfo nennt dasselbe E und keine „Bauteil(e) mit eigenem Werkstoff“",
      e_txt in info.replace(" ", "").replace(".", "") and "eigenem Werkstoff" not in info, info[:160])
# „Werkstoff dieses Bauteils ändern“ (part = 0) wirkt gleich
bediene(0, kategorie="Kunststoffe", name=PA6_NAME)
check("N48: „Werkstoff dieses Bauteils“ beim Einzelteil schreibt den Werkstoff des Modells (PA6, kein zweiter)",
      w.material.get("E") == 3000.0 and 0 not in w.part_materials, (w.material.get("E"), list(w.part_materials)))


# Eigene Kennlinie über den Werkstoffdialog, speichern, neu laden
def bilinear_setzen(d):
    d.ed_re.setText("50")
    d.ed_rm.setText("70")
    d.ed_a.setText("30")
    d._bilinear()


bediene(None, kategorie="Kunststoffe", name=PA6_NAME, verhalten=bilinear_setzen)
check("N46: nach OK im Materialdialog trägt der Werkstoff die Bilinear-Kurve",
      np.allclose(w.material.get("kennlinie") or [[0, 0]], BILINEAR, rtol=1e-5)
      and not w.material.get("temperatur_daten"), (w.material.get("kennlinie") or [])[:2])
wd_log = {}


def nur_ansehen(d):
    wd_log["k"] = d._kennlinie_tabelle()


bediene(None, verhalten=nur_ansehen)
check("N46: erneutes Öffnen des Werkstoffverhaltens zeigt die eigene Kurve",
      np.allclose(wd_log.get("k") or [[0, 0]], BILINEAR, rtol=1e-5), (wd_log.get("k") or [])[:2])
ziel = os.path.join(work, "gespeichert", "PL1_Kragbalken.json")
os.makedirs(os.path.dirname(ziel))
gs_orig = QFileDialog.getSaveFileName
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
try:
    w.save_project_files()
finally:
    QFileDialog.getSaveFileName = gs_orig
pfad = next((os.path.join(r_, f) for r_, _, fs in os.walk(os.path.dirname(ziel)) for f in fs
             if f == "PL1_Kragbalken.json"), None)
check("Projekt gespeichert", pfad and os.path.isfile(pfad), pfad)
daten = json.load(open(pfad, encoding="utf-8")) if pfad else {}
check("N46: Projektdatei enthält die Bilinear-Kurve",
      np.allclose((daten.get("material") or {}).get("kennlinie") or [[0, 0]], BILINEAR, rtol=1e-5))
w2 = M.MainWindow()
w2.load_project_file(pfad)
pump(20)
check("N46: nach dem Laden trägt der Werkstoff die Bilinear-Kurve",
      np.allclose(w2._part_material(0).get("kennlinie") or [[0, 0]], BILINEAR, rtol=1e-5))
from src.praezise.geometrie import auftrag_aus_projektdatei              # noqa: E402
auftrag, _ = auftrag_aus_projektdatei(pfad)
k2 = werkstoff_karten(auftrag.bauteile[0].werkstoff, "W0")
z2 = k2.split("*PLASTIC")[1].split("*DENSITY")[0].strip().splitlines()
check("N46: Exact rechnet mit der gespeicherten Kurve (*PLASTIC erste Zeile 50,83 MPa, 9 Zeilen)",
      len(z2) == len(BILINEAR) and z2[0].startswith("50.833"), z2[:2])
w2.close()
w.close()
pump()

# ------------------------------------------------------------------------------------------- 3. Rechnen
print("--- 3. Rechnen (N53): Rapid und Exact", flush=True)
proj = json.load(open(os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken.json"), encoding="utf-8"))
proj["cad_path"] = os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken_model.stp")
proj["material"] = json.loads(json.dumps(PA6))
for bc in proj["bcs"]:
    if bc["type"] == "force":
        bc["value"] = [0.0, 0.0, -700.0]
        bc["display"] = "Vektor [0.0, 0.0, -700.0] N"
rapid_pfad = os.path.join(work, "rapid", "Kragbalken.json")
os.makedirs(os.path.dirname(rapid_pfad))
shutil.copy(proj["cad_path"], os.path.dirname(rapid_pfad))
json.dump({**proj, "cad_path": "Kragbalken_model.stp"}, open(rapid_pfad, "w", encoding="utf-8"), indent=1)
from src.fem_api import Projekt, praezise_rechnen                       # noqa: E402
t = time.time()
p = Projekt(rapid_pfad)
er = p.loese()
hw = er.hinweise()
t_rapid = time.time() - t
sg = [h for h in hw if (h.get("kind") or "").startswith("streckgrenze")]
check("N53 Rapid: Hinweis zur Streckgrenze erklärt, dass die Kennlinie nur im Modus Exact wirkt",
      sg and all("nur im Modus Exact" in (h.get("text") or "") for h in sg),
      f"{len(sg)} Hinweis(e), σ_vM,max {er.maximum()}, {t_rapid:.1f} s")
try:
    w_r = p._w
    w_r.plotter.screenshot(os.path.join(BILD, "test_pl1_N53_rapid.png"))
except Exception as ex:                                                  # noqa: BLE001
    print("Bild Rapid:", ex)


def vm(s):
    sx, sy, sz, sxy, sxz, syz = s.T
    return np.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2) + 3 * (sxy ** 2 + syz ** 2 + sxz ** 2))


def ip_spannungen(ordner):
    """Eingabedatei des Laufs um *EL PRINT S ergänzen und erneut rechnen (CalculiX, Integrationspunkte aus der .dat)."""
    from src.praezise import ccx_lauf as C
    inp = next(f for f in os.listdir(ordner) if f.endswith(".inp") and not f.endswith("_ip.inp"))
    txt = open(os.path.join(ordner, inp), encoding="utf-8", errors="replace").read()
    elsets = sorted(set(re.findall(r"\*ELEMENT, TYPE=C3D10, ELSET=(\w+)", txt)))
    druck = "".join(f"*EL PRINT, ELSET={s}\nS\n" for s in elsets)
    job = os.path.splitext(inp)[0] + "_ip"
    open(os.path.join(ordner, job + ".inp"), "w", encoding="utf-8").write(
        re.sub(r"(?im)^\*END STEP", lambda _m: druck + "*END STEP", txt))
    C.ccx_starten(ordner, job).warte()
    dat = open(os.path.join(ordner, job + ".dat"), encoding="utf-8", errors="replace").read()
    blk = dat.split("stresses (elem, integ.pnt.,sxx,syy,szz,sxy,sxz,syz)")[-1]
    a = []
    for z in blk.splitlines():
        t_ = z.split()
        if len(t_) == 8:
            try:
                a.append([float(x) for x in t_])
            except ValueError:
                pass
    return vm(np.asarray(a)[:, 2:8]) if a else np.zeros(0)


t = time.time()
ep = praezise_rechnen(json.loads(json.dumps(proj)), arbeitsordner_behalten=True)
t_ex = time.time() - t
lf = ep.lastfall()
vk = float(np.nanmax(lf.felder["nodal_stress_vm"]))
vip = ip_spannungen(ep.ordner)
hin = list(getattr(lf, "hinweise", None) or []) + list(ep.hinweise or [])
check("N53 Exact: Von-Mises an den Integrationspunkten ≤ Ende der Kennlinie 83,6 MPa (+0,1 %)",
      len(vip) > 100 and float(vip.max()) <= 83.6 * 1.001,
      f"IP max {float(vip.max()) if len(vip) else float('nan'):.3f} MPa ({len(vip)} Punkte), Knoten max {vk:.2f} MPa, "
      f"{t_ex:.1f} s")
check("N53 Exact: Knotenwert über der Kennlinie wird im Ergebnis erklärt (Hinweis mit Zahl und Ende der Kennlinie)",
      vk <= 83.6 * 1.005 or any("Von-Mises an den Knoten" in str(h) and "83,6" in str(h).replace(".", ",") for h in hin),
      [str(h)[:140] for h in hin if "Von-Mises" in str(h)])
try:
    import pyvista as pv
    g = ep.gitter()
    nm = next(n for n in g.point_data.keys() if "Mises" in n)
    pl = pv.Plotter(off_screen=True, window_size=(1200, 700))
    pl.add_mesh(g.extract_surface(algorithm="dataset_surface"), scalars=nm, cmap="jet",
                scalar_bar_args={"title": "Von-Mises (MPa), Knoten"})
    pl.add_text(f"test_pl1 N53: Kragbalken PA6, 700 N, Exact – Knoten max {vk:.1f} MPa, "
                f"Integrationspunkte max {float(vip.max()):.2f} MPa (Kennlinie 83,6)", font_size=9)
    pl.view_isometric()
    pl.screenshot(os.path.join(BILD, "test_pl1_N53_exact.png"))
    pl.close()
except Exception as ex:                                                  # noqa: BLE001
    print("Bild Exact:", ex)
if ep.ordner and os.path.isdir(ep.ordner):
    shutil.rmtree(ep.ordner, ignore_errors=True)

# Traglast Kragbalken ideal-plastisch, weggesteuert (Spitze 15 mm ≈ 10-fache elastische Grenzdurchbiegung)
SIGMA_F, L_, B_, H_ = 240.0, 200.0, 20.0, 20.0
F_PL = SIGMA_F * B_ * H_ ** 2 / (4.0 * L_)
pt = json.loads(json.dumps(proj))
pt["material"] = {"E": 210000.0, "nu": 0.3, "rho": 7.85, "Re": SIGMA_F, "verhalten": "elastisch_plastisch",
                  "kennlinie": [[SIGMA_F, 0.0]]}
for bc in pt["bcs"]:
    if bc["type"] == "force":
        bc.update({"type": "displacement", "art": "verschiebung_vektor", "subtype": "Verschiebung Vektor (mm)",
                   "value": [None, None, -15.0], "display": "Weg Spitze", "schritte": {"1": 0.1, "2": 0.4, "3": 1.0}})
t = time.time()
et = praezise_rechnen(pt)
t_tr = time.time() - t
sr = (et.lastfall().felder.get("support_reactions") or [])
fz = abs(float(sr[0]["force"][2])) if sr else float("nan")
check(f"Traglast Kragbalken ideal-plastisch: Lagerkraft bei 15 mm = F_pl {F_PL:.0f} N ±5 %",
      abs(fz / F_PL - 1.0) <= 0.05, f"{fz:.0f} N ({100 * (fz / F_PL - 1):+.1f} %), {t_tr:.1f} s")

print(f"Dauer gesamt {time.time() - T0:.0f} s", flush=True)
shutil.rmtree(work, ignore_errors=True)
print("ALLE PRÜFUNGEN BESTANDEN" if ok else "MINDESTENS EINE PRÜFUNG FEHLGESCHLAGEN", flush=True)
beenden(0 if ok else 1)
