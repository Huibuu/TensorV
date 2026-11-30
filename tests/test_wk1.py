# testart: gpu
"""WK1 (v5.3.73, Runde P Teil 2 Welle 2): eigene Kennlinie – gleiche Eingabe = gleiches Ergebnis (N68), Werkstoffdialog
zeigt den gewählten Werkstoff (N69), Bilinear-Dialog erklärt technisch ↔ wahr (N66). Befunde der Nutzerprüfung, Doku 59.
Aufruf: venv\\Scripts\\python.exe tests\\test_wk1.py      (offscreen; rechnet Rapid (GPU) und Exact (CalculiX), ca. 4 min)

  1. N66: Unter „Bilinear aus Re, Rm, A“ steht, dass Re, Rm, A technisch sind und Tabelle/Diagramm wahre Werte zeigen,
     mit der Zahl (Rm 70 MPa technisch → 91 MPa wahr bei A 30 %).
  2. N69: Kragbalken, PA6 aus der Liste gewählt → beim erneuten Öffnen stehen Gruppe „Kunststoffe“ und „PA6 (Polyamid 6)“
     (nicht „Manuell“), Felder unverändert; nach Speichern/Laden ebenso; ein geänderter Wert oder eine eigene Kennlinie
     → „Manuell“; ein altes Projekt ohne gemerkte Wahl lädt und zeigt „Manuell“.
  3. N68: Kragbalken, 700 N, Exact, „Verfeinern aus Rapid“ an (Standard), ohne vorherige Rapid-Rechnung wie beim Anwender: 
     eigene Kennlinie Bilinear 50/70/30 aus dem gespeicherten Projekt, PA6, Neustart + PA6, Kennlinie neu eingegeben,
     Dialog „OK“ ohne Änderung, PA6 – je Werkstoff dieselbe *ELASTIC/*PLASTIC-Karte und dasselbe Ergebnis (Max/Min der
     Fähnchen, ±0,1 %), auch gleich dem Lauf mit vorheriger Rapid-Rechnung. Vorher: 90,55 gegen 80,45 MPa.
Bilder: screenshots/ergebnisse/WK1_*.png (nicht im Repository).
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


work = tempfile.mkdtemp(prefix="fem_wk1_")
os.environ["FEM_WERKSTOFF_DATEI"] = os.path.join(work, "werkstoffe_eigene.json")   # Nutzerdatei nie anfassen
BILD = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILD, exist_ok=True)

from PySide6.QtCore import QEvent, QSettings, QTimer                    # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLabel, QLineEdit,  # noqa: E402
                               QMessageBox, QPushButton)
app = QApplication.instance() or QApplication(sys.argv)
from src import materials as MT                                         # noqa: E402
from src.fenster.werkstoff_dialog import WerkstoffDialog                # noqa: E402
from src.praezise import inp_schreiben as IS                            # noqa: E402

PA6_NAME = "PA6 (Polyamid 6)"
PA6 = MT.bibliothek()["Kunststoffe"][PA6_NAME]


def pump(n=5):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


def waechter():
    """Rückfragen ohne Bildschirm melden und mit der Standardantwort schließen (sonst hängt der Lauf)."""
    for wd in app.topLevelWidgets():
        if isinstance(wd, (QMessageBox, QDialog)) and wd.isVisible() and wd.isModal():
            print(f"   [Rückfrage] {wd.windowTitle()}: {str(wd.text() if isinstance(wd, QMessageBox) else '')[:200]}",
                  flush=True)
            b = wd.defaultButton() if isinstance(wd, QMessageBox) else None
            (b.click() if b is not None else wd.accept())


_wt = QTimer()
_wt.timeout.connect(waechter)
_wt.start(2000)

# ------------------------------------------------------------------------------------------- 1. N66
print("--- 1. N66 Bilinear: technisch ↔ wahr", flush=True)
BASIS = {k: PA6[k] for k in ("E", "nu", "rho", "Re", "alpha", "lam", "c", "t_max")}
wd = WerkstoffDialog(None, {**BASIS, **MT.nichtlinear_teil(PA6)}, PA6_NAME)
lb = wd.findChild(QLabel, "bilinear_erklaerung")
check("N66: Satz unter der Kurzform vorhanden (technische Werte, Beispiel ohne Eingabe)",
      lb is not None and "technische Werte" in lb.text() and "wahre Werte" in lb.text() and "Beispiel" in lb.text(),
      lb.text() if lb else None)
wd.ed_re.setText("50")
wd.ed_rm.setText("70")
wd.ed_a.setText("30")
check("N66: mit Re 50, Rm 70, A 30: „Rm 70 MPa technisch → 91 MPa wahr bei A 30 %“",
      "Rm 70 MPa technisch → 91 MPa wahr bei A 30 %" in lb.text(), lb.text())
check("N69: Werkstoffverhalten ohne Änderung → nicht geändert", not wd.geaendert())
wd._bilinear()
check("N69: Bilinear → geändert (Materialdialog wechselt auf „Manuell“)", wd.geaendert())
wd.resize(980, 680)
wd.grab().save(os.path.join(BILD, "WK1_N66_bilinear_nachher.png"))
wd.close()

# ------------------------------------------------------------------------------------------- 2. Hauptfenster
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
_ini = QSettings(os.path.join(work, "einstellungen.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)

projdir = os.path.join(work, "projekt")
os.makedirs(projdir)
shutil.copy(os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken_model.stp"), projdir)
d = json.load(open(os.path.join(ROOT, "beispiele", "kragbalken", "Kragbalken.json"), encoding="utf-8"))
for bc in d["bcs"]:
    if bc["type"] == "force":
        bc.update({"value": [0.0, 0.0, -700.0], "display": "Vektor [0.0, 0.0, -700.0] N", "load_cases": {"1": [0.0, 0.0, -700.0]}})
START = os.path.join(projdir, "Kragbalken.json")
json.dump(d, open(START, "w", encoding="utf-8"), indent=1)
exec_orig = QDialog.exec
ANSICHT = {}


def materialdialog(kategorie=None, name=None, verhalten=None, feld_e=None, bild=None):
    def fx(self):
        if self.windowTitle() == "Material definieren":
            g, l_ = self.findChild(QComboBox, "werkstoff_gruppe"), self.findChild(QComboBox, "werkstoff_liste")
            ANSICHT.update(gruppe=g.currentText(), name=l_.currentText() if l_.isEnabled() else "",
                           E=self.findChild(QLineEdit, "werkstoff_e").text())
            if bild:
                self.grab().save(os.path.join(BILD, bild))
            if kategorie:
                g.setCurrentText(kategorie)
                l_.setCurrentText(name)
            if feld_e is not None:
                e = self.findChild(QLineEdit, "werkstoff_e")
                e.setText(feld_e)
                e.textEdited.emit(feld_e)                       # wie Tippen des Anwenders
            if verhalten is not None:
                kn = [b_ for b_ in self.findChildren(QPushButton) if b_.text().endswith("…") and "elastisch" in b_.text()]
                kn[0].click()
            ANSICHT.update(gruppe_nach=g.currentText(), name_nach=l_.currentText() if l_.isEnabled() else "")
            return QDialog.Accepted
        if self.windowTitle().startswith("Werkstoffverhalten") and verhalten is not None:
            verhalten(self)
            self.accept()
            return QDialog.Accepted
        return exec_orig(self)
    return fx


def bediene(w, **kw):
    QDialog.exec = materialdialog(**kw)
    try:
        w.on_material(None)
    finally:
        QDialog.exec = exec_orig
    pump()


def bilinear(dlg):
    dlg.ed_re.setText("50")
    dlg.ed_rm.setText("70")
    dlg.ed_a.setText("30")
    dlg._bilinear()


def fenster(pfad):
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w.load_project_file(pfad)
    pump(30)
    return w


def speichern(w, ziel):
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    gs = QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
    try:
        w.save_project_files()
    finally:
        QFileDialog.getSaveFileName = gs
    return next(os.path.join(r_, f) for r_, _, fs in os.walk(os.path.dirname(ziel)) for f in fs
                if f == os.path.basename(ziel))


print("--- 2. N69 Werkstoffdialog zeigt den gewählten Werkstoff", flush=True)
w = fenster(START)
bediene(w, bild="WK1_N69_dialog_vorher_stahl.png")
check("N69: Stahl von Hand (altes Projekt ohne gemerkte Wahl) → „Manuell“, kein Fehler", ANSICHT.get("gruppe") == "Manuell",
      ANSICHT)
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
check("N69: PA6 gewählt → Gruppe/Name am Werkstoff gemerkt",
      (w.material.get("bib_gruppe"), w.material.get("bib_name")) == ("Kunststoffe", PA6_NAME), w.material.get("bib_name"))
bediene(w, bild="WK1_N69_dialog_nachher.png")
check("N69: erneut geöffnet: „Kunststoffe“ / „PA6 (Polyamid 6)“ statt „Manuell“, E 3000",
      (ANSICHT.get("gruppe"), ANSICHT.get("name")) == ("Kunststoffe", PA6_NAME)
      and ANSICHT.get("E", "").replace(".", "").replace(" ", "").startswith("3000"), ANSICHT)
check("N69: OK ohne Änderung lässt den Werkstoff unverändert (Datensätze, Kennlinie der Liste)",
      w.material.get("temperatur_daten") and w.material.get("bib_name") == PA6_NAME and w.material.get("E") == 3000.0)
gesp = speichern(w, os.path.join(work, "n69", "N69.json"))
w.close()
pump()
w = fenster(gesp)
bediene(w)
check("N69: nach Speichern/Laden steht wieder „Kunststoffe“ / „PA6 (Polyamid 6)“",
      (ANSICHT.get("gruppe"), ANSICHT.get("name")) == ("Kunststoffe", PA6_NAME), ANSICHT)
bediene(w, feld_e="2900")
check("N69: Wert geändert → „Manuell“, Wahl nicht mehr gemerkt",
      ANSICHT.get("gruppe_nach") == "Manuell" and "bib_name" not in w.material and w.material.get("E") == 2900.0,
      (ANSICHT, w.material.get("E")))
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
bediene(w, verhalten=bilinear)
check("N69: eigene Kennlinie (Bilinear) → „Manuell“, keine gemerkte Wahl",
      ANSICHT.get("gruppe_nach") == "Manuell" and "bib_name" not in w.material, ANSICHT)
bediene(w)
check("N69: danach öffnet der Dialog als „Manuell“ (eigener Werkstoff)", ANSICHT.get("gruppe") == "Manuell", ANSICHT)
w.close()
pump()

# ------------------------------------------------------------------------------------------- 3. N68
print("--- 3. N68 gleiche Eingabe = gleiche Karte = gleiches Ergebnis (Exact, ohne vorherige Rapid-Rechnung)", flush=True)
KARTEN = []
_wk = IS.werkstoff_karten


def _wk_merken(wst, name):
    t = _wk(wst, name)
    KARTEN.append(t)
    return t


IS.werkstoff_karten = _wk_merken


def exact(w, titel, bild):
    w.set_modus("praezise")
    pump(10)
    KARTEN.clear()
    t = time.perf_counter()
    w.on_solve_praezise()
    while getattr(w, "_praezise_laeuft", False) and time.perf_counter() - t < 900:
        pump(5)
        time.sleep(0.05)
    pump(30)
    dt = time.perf_counter() - t
    w.tabs.setCurrentIndex(1)
    pump(5)
    w._update_minmax()
    mm = getattr(w, "minmax_values", None) or {}
    mx, mn = float(mm["max"][1]), float(mm["min"][1])
    k = KARTEN[0] if KARTEN else ""
    karte = k.split("*ELASTIC")[1].split("*DENSITY")[0].strip() if "*ELASTIC" in k else ""
    print(f"   {titel}: Max {mx:.2f} / Min {mn:.3f} MPa, Netz aus Rapid: {not getattr(w, '_praezise_voxel_grund', 'x')}, "
          f"{dt:.1f} s, Karte {karte.splitlines()[:2]}", flush=True)
    try:
        w.plotter.add_text(f"WK1 N68 {titel}: Max {mx:.2f} MPa, Min {mn:.3f} MPa", font_size=9, name="wk1_titel")
        w.plotter.screenshot(os.path.join(BILD, bild))
    except Exception as ex:                                              # noqa: BLE001
        print("Bild:", ex)
    return {"max": mx, "min": mn, "karte": karte, "rapid_netz": not getattr(w, "_praezise_voxel_grund", "x")}


# Projekt mit eigener Kennlinie anlegen (wie der Anwender: PA6 der Liste, Bilinear 50/70/30, speichern)
w = fenster(START)
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
bediene(w, verhalten=bilinear)
EIGEN = speichern(w, os.path.join(work, "n68", "Kennlinie.json"))
w.close()
pump()
L = {}
w = fenster(EIGEN)
L[1] = exact(w, "Lauf 1 eigene Kennlinie (geladen)", "WK1_N68_lauf1_eigen.png")
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
L[2] = exact(w, "Lauf 2 PA6", "WK1_N68_lauf2_pa6.png")
w.close()
pump()
w = fenster(EIGEN)                                                        # „Neustart“
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
L[3] = exact(w, "Lauf 3 PA6 nach Neustart", "WK1_N68_lauf3_pa6.png")
bediene(w, verhalten=bilinear)
L[4] = exact(w, "Lauf 4 eigene Kennlinie neu eingegeben", "WK1_N68_lauf4_eigen.png")
bediene(w, verhalten=lambda dlg: None)                                    # Dialog öffnen, OK ohne Änderung
L[5] = exact(w, "Lauf 5 Dialog OK ohne Änderung", "WK1_N68_lauf5_eigen.png")
bediene(w, kategorie="Kunststoffe", name=PA6_NAME)
L[6] = exact(w, "Lauf 6 PA6", "WK1_N68_lauf6_pa6.png")
bediene(w, verhalten=bilinear)
w.set_modus("schnell")
pump(5)
w.on_solve()                                                              # Rapid vorher gerechnet (Weg des Nutzers in Lauf 1)
pump(30)
L[7] = exact(w, "Lauf 7 eigene Kennlinie, Rapid vorher gerechnet", "WK1_N68_lauf7_eigen_rapid.png")
w.close()
pump()


def gleich(a, b, tol=1e-3):
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-12)


check("N68: alle Läufe mit Netz aus dem Rapid-Ergebnis (fehlendes Rapid wird vorher gerechnet)",
      all(v["rapid_netz"] for v in L.values()), {k: v["rapid_netz"] for k, v in L.items()})
for gruppe, name in (((1, 4, 5, 7), "eigene Kennlinie"), ((2, 3, 6), "PA6")):
    ref = L[gruppe[0]]
    check(f"N68 {name}: gleiche *ELASTIC/*PLASTIC-Karte in den Läufen {gruppe}",
          all(L[i]["karte"] == ref["karte"] and ref["karte"] for i in gruppe), ref["karte"].splitlines()[:2])
    check(f"N68 {name}: gleiches Ergebnis (Max/Min-Fähnchen ±0,1 %) in den Läufen {gruppe}",
          all(gleich(L[i]["max"], ref["max"]) and gleich(L[i]["min"], ref["min"]) for i in gruppe),
          [(i, round(L[i]["max"], 3), round(L[i]["min"], 4)) for i in gruppe])
check("N68: eigene Kennlinie: Karte mit Bilinear 50,83 … 91 MPa und E 3000, ν 0,39",
      L[1]["karte"].startswith("3000, 0.39") and "50.8333, 0" in L[1]["karte"] and "91, 0.232446" in L[1]["karte"],
      L[1]["karte"].splitlines()[:3])

print(f"Dauer gesamt {time.time() - T0:.0f} s", flush=True)
_wt.stop()
shutil.rmtree(work, ignore_errors=True)
print("ALLE PRÜFUNGEN BESTANDEN" if ok else "MINDESTENS EINE PRÜFUNG FEHLGESCHLAGEN", flush=True)
from tests.prozessende import beenden                                     # noqa: E402 – TR3: Exit 0 statt 139
beenden(0 if ok else 1)
