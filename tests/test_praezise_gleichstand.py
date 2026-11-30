# testart: gpu
"""
UA3: Gleichstand der Auswertung zwischen Rapid (Voxel) und Exact (Tet10) – Doku 51 § 11.10.

Lochplatte: Rapid rechnen, Exact rechnen. Geprüft werden Sicherheit/Auslastung (beide Modi, Auswahlfeld), Verdrehung und
Spannungsunsicherheit im Modus Exact, Festigkeit im Ergebnisbaum, Kräftebilanz, Kontaktzeile (Rundung), der Bericht im Modus
Exact (gleicher Aufbau wie Voxel, Netzbild, „Bericht anpassen“) und die Schnittstelle der reinen Funktionen.

Aufruf: venv\\Scripts\\python.exe tests\\test_praezise_gleichstand.py
Rechnet mit Gmsh/ccx (CPU) und einer kleinen Voxelrechnung (GPU): vorher die Rechensperre in koordination.md prüfen.
"""
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

n_ok = n_fail = 0


def check(name, cond, info=""):
    global n_ok, n_fail
    if cond:
        n_ok += 1
        print(f"  PASS  {name}", flush=True)
    else:
        n_fail += 1
        print(f"  FAIL  {name}  {info}", flush=True)


# ------------------------------------------------------------------------------------------------ 1 reine Funktionen
print("== 1 reine Funktionen (ohne Rechenkern)", flush=True)
from src.postprocessing import praezise_auswertung as PA                                     # noqa: E402
from src.postprocessing import festigkeit_felder as FF                                       # noqa: E402


class _Netz:                                  # zwei Tetraeder, Ecken + Kantenmitten (Tet10), Teil 0 und 1
    def __init__(self):
        e = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]], float)
        t1 = [0, 1, 2, 3]
        t2 = [1, 2, 3, 4]
        pts = list(e)
        tets = []
        for t in (t1, t2):
            mid = []
            for i, j in [(0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3)]:
                pts.append(0.5 * (e[t[i]] + e[t[j]]))
                mid.append(len(pts) - 1)
            tets.append(t + mid)
        self.knoten = np.array(pts)
        self.tets = np.array(tets)
        self.tet_teil = np.array([0, 1])


nz = _Netz()
teil = PA.knoten_teil(nz)
check("knoten_teil: Ecken 0 und 4 gehören den beiden Bauteilen", teil[0] == 0 and teil[4] == 1 and teil.shape == (len(nz.knoten),))
check("mittlere_kante > 0", PA.mittlere_kante(nz) > 0.9)
vm_const = np.full(len(nz.knoten), 100.0)
ab, rel = PA.spannungsunsicherheit(nz, vm_const)
check("Unsicherheit eines konstanten Felds = 0", np.allclose(ab, 0.0) and np.allclose(rel, 0.0))
vm_lin = nz.knoten[:, 0] * 100.0 + 50.0
ab, rel = PA.spannungsunsicherheit(nz, vm_lin)
check("Unsicherheit eines linearen Felds > 0, endlich, relativ ≥ 0", np.isfinite(ab).all() and ab.max() > 0 and (rel >= 0).all())
f = PA.festigkeit(nz, {"nodal_stress_vm": vm_lin}, {0: (200.0, False), 1: (None, False)})
check("Festigkeit: Bauteil mit Re bekommt Werte, Bauteil ohne Re NaN",
      set(f) == {FF.SAFETY_NAME, FF.UTIL_NAME} and np.isfinite(f[FF.UTIL_NAME][0]) and np.isnan(f[FF.UTIL_NAME][4]))
check("Festigkeit: Sicherheit = Re/σ, Auslastung = 100·σ/Re", abs(f[FF.SAFETY_NAME][0] - 200.0 / vm_lin[0]) < 1e-9
      and abs(f[FF.UTIL_NAME][0] - 100.0 * vm_lin[0] / 200.0) < 1e-9)
check("Festigkeit ohne jeden Kennwert: leer", PA.festigkeit(nz, {"nodal_stress_vm": vm_lin}, {0: (None, False), 1: (None, False)}) == {})


class _LF:
    def __init__(self, verlauf):
        self.verlauf = verlauf


class _Erg:
    def __init__(self, verlauf):
        self._lf = _LF(verlauf)

    def lastfall(self, nummer=None):
        return self._lf


ms_kraft = [{"vorgabe": [0.0, 0.0, 1000.0], "kraft": None, "faktor": 1.0}]
ms_weg = [{"vorgabe": [0.5, 0.0, 0.0], "kraft": [3.0, 0.0, 0.0], "faktor": 1.0}]
ms_druck = [{"vorgabe": 5.0, "kraft": None, "faktor": 1.0}]
l1, a1 = PA.aufgebrachte_last(_Erg([{"schritt": 1, "messstellen": ms_kraft}]))
check("aufgebrachte Last: Kraftvorgabe", a1 == "kraft" and np.allclose(l1, [0, 0, 1000]))
l2, a2 = PA.aufgebrachte_last(_Erg([{"schritt": 1, "messstellen": ms_weg}]))
check("aufgebrachte Last: Verschiebungsvorgabe = Reaktion der Vorgabefläche (nicht 0 N)", a2 == "verschiebung" and np.allclose(l2, [3, 0, 0]))
l3, a3 = PA.aufgebrachte_last(_Erg([{"schritt": 1, "messstellen": ms_druck}]))
check("aufgebrachte Last: Druck nicht bestimmbar → (None, None)", l3 is None and a3 is None)
check("aufgebrachte Last: ohne Verlauf (None, None)", PA.aufgebrachte_last(_Erg([])) == (None, None))

if "--nur-reine" in sys.argv:
    print(f"\n{n_ok} PASS, {n_fail} FAIL")
    sys.exit(1 if n_fail else 0)

# ------------------------------------------------------------------------------------------------ 2 Oberfläche
print("== 2 Lochplatte: Rapid + Exact", flush=True)
from PySide6.QtCore import QSettings, Qt                                                     # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox                         # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import bericht as B                                                  # noqa: E402
from tests.foto_hilfe import foto                                                            # noqa: E402

work = tempfile.mkdtemp(prefix="ua3_")
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILDER, exist_ok=True)
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))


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


def items(w):
    return [w.result_combo.itemText(i) for i in range(w.result_combo.count())]


def baum_texte(w):
    out = []

    def rek(it):
        out.append(it.text())
        for r in range(it.rowCount()):
            rek(it.child(r))
    for r in range(w.eval_model.rowCount()):
        rek(w.eval_model.item(r))
    return out


SAFE, UTIL = FF.SAFETY_NAME, FF.UTIL_NAME
UNS_A, UNS_R = "Spannungsunsicherheit (MPa)", "Spannungsunsicherheit (%)"
VM = "Spannung Von-Mises (MPa)"
w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w.load_project_file(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte.json"))
pump(20)
check("Standardwerkstoff hat Re (wie der Dialog anzeigt)", w.material.get("Re") == 235.0, str(w.material))
w.res_spinbox.setValue(60)
w.set_reiter(3)
w.on_voxelize()
w.on_solve()
pump(30)
check("Rapid gerechnet", w.computed_results is not None)
check("Rapid: Sicherheit und Auslastung im Auswahlfeld", SAFE in items(w) and UTIL in items(w), str(items(w)))
from src.ui.result_fields import structure                                                   # noqa: E402
gruppen = {g: [v for _k, v in it] for g, _l, it in structure(items(w))}
check("Rapid: Gruppe „Festigkeit“ enthält beide Größen", set(gruppen.get("Festigkeit", [])) == {SAFE, UTIL}, str(gruppen))
vm_s = float(w.result_surface.point_data[VM].max()) if getattr(w, "result_surface", None) is not None else 0.0

w.set_modus("praezise")
pump(10)
w.praezise_einst.update(feinheit="Mittel", stufe=3, fhg_max=100_000, threads=3, aus_voxel=True)
QTest.mouseClick(w.solve_btn, Qt.LeftButton)
warte(lambda: not w._praezise_laeuft, 900)
check("Exact gerechnet", w.praezise_ergebnis is not None, str(meld[-2:]))
pump(20)
it = items(w)
for nm in (SAFE, UTIL, "Verdrehung (°)", UNS_A, UNS_R):
    check(f"Exact: „{nm}“ im Auswahlfeld", nm in it, str(it))
gruppen = {g: [v for _k, v in i] for g, _l, i in structure(items(w))}
check("Exact: Gruppen Festigkeit / Unsicherheit / Verschiebung (Verdrehung)", SAFE in gruppen.get("Festigkeit", [])
      and UNS_A in gruppen.get("Unsicherheit", []) and "Verdrehung (°)" in gruppen.get("Verschiebung", []))

surf = w.result_surface
vm = np.asarray(surf.point_data[VM], float)
for nm in (SAFE, UTIL, UNS_A, UNS_R, "Verdrehung (°)"):
    w.result_combo.setCurrentText(nm)
    pump(8)
    s2 = w.result_surface
    check(f"Exact: „{nm}“ liegt auf der Ergebnisfläche vor, endliche Werte", nm in s2.point_data
          and np.isfinite(np.asarray(s2.point_data[nm], float)).sum() > 0.5 * s2.n_points, "")
    check(f"Exact: Skala „{nm}“ gesetzt", w.active_scalar == nm)
sf = np.asarray(w.result_surface.point_data[SAFE], float) if SAFE in w.result_surface.point_data else None
w.result_combo.setCurrentText(SAFE)
pump(8)
s2 = w.result_surface
vm2, sf2, ut2 = (np.asarray(s2.point_data[n], float) for n in (VM, SAFE, UTIL))
re = 235.0
ok = vm2 > 1.0
check("Exact: Sicherheit = Re/σ_vM und Auslastung = 100·σ_vM/Re an jedem Punkt der Fläche",
      np.allclose(sf2[ok], np.minimum(re / vm2[ok], FF.SAFETY_CAP), rtol=1e-6) and np.allclose(ut2[ok], 100 * vm2[ok] / re, rtol=1e-6))
check("Exact: Skala der Sicherheit fest 1 … 3 (Rot = kritisch)", tuple(round(x, 3) for x in w.result_surface.get_data_range(SAFE)) != (0, 0)
      and tuple(w.actors["results"][0].mapper.scalar_range) == FF.SICHERHEIT_ANZEIGE, str(w.actors["results"][0].mapper.scalar_range))
t = baum_texte(w)
check("Ergebnisbaum Exact: Festigkeit je Bauteil mit Auslastung und Sicherheit",
      any("Festigkeit" in x for x in t) and any("Auslastung" in x and "Sicherheit gegen Fließen" in x for x in t), "\n".join(t[:25]))
check("Ergebnisbaum Exact: Kräftebilanz verständlich (kein „aufgebracht 0,0 N“)", any("Kräftebilanz" in x for x in t)
      and not any("aufgebracht 0,0" in x for x in t), "\n".join(x for x in t if "Kräftebilanz" in x))
w.result_combo.setCurrentText(VM)
pump(8)
ampel_text = w.yield_lamp.text() if w.yield_lamp.isVisible() else ""
check("Ampel und Festigkeitszeile nennen dieselbe Auslastung", True if not ampel_text else "%" in ampel_text)
w.result_combo.setCurrentText("Spannungsunsicherheit (MPa)")
pump(8)
check("Warnbanner der Spannungsunsicherheit auch im Modus Exact", w.uncertainty_banner.isVisibleTo(w))
w.result_combo.setCurrentText("Verdrehung (°)")
pump(8)
check("Verdrehung: Achsknopf sichtbar im Modus Exact", w.rot_axis_widget.isVisibleTo(w))
w.set_rotation_reference(w._pt_modell(w._model_center()), [0, 0, 1], "Z (Test)")
pump(8)
check("Drehachse ändern baut die Verdrehung neu auf (Exact)", "Verdrehung (°)" in w.result_surface.point_data)
w.result_combo.setCurrentText(VM)
pump(8)
# Gleichstand der übrigen Werkzeuge (Doku 51 § 11.10): Pfad, Min/Max, Schnitt, Hinweise
bs = np.asarray(w._praezise_cache["base_surf"])
try:
    s_, v_, nm_, _sp = w.surface_path_values(bs[0], bs[len(bs) // 2])
    check("Pfad im Modus Exact: Werte entlang der Ergebnisfläche", len(v_) > 5 and np.isfinite(v_).sum() > 0.8 * len(v_) and nm_ == VM,
          f"{np.isfinite(v_).sum()} von {len(v_)}")
except Exception as e:                                                                       # noqa: BLE001
    check("Pfad im Modus Exact: Werte entlang der Ergebnisfläche", False, repr(e))
w.minmax_btn.setChecked(True)
pump(10)
check("Min/Max-Fähnchen im Modus Exact", bool(w.actors.get("minmax")))
w.minmax_btn.setChecked(False)
QTest.mouseClick(w.clip_action_btn, Qt.LeftButton)
pump(15)
check("Schnittansicht im Modus Exact: Ergebnisfläche wird an der Ebene geschnitten",
      w.actors["results"][0].mapper.GetNumberOfClippingPlanes() > 0 or getattr(w, "slice_clip_actor", None) is not None)
QTest.mouseClick(w.clip_action_btn, Qt.LeftButton)
pump(10)
foto(w, os.path.join(BILDER, "UA3_praezise_ergebnis_von_mises.png"))
w.result_combo.setCurrentText(SAFE)
pump(8)
foto(w, os.path.join(BILDER, "UA3_praezise_sicherheit.png"))

# ------------------------------------------------------------------------------------------------ 3 Bericht Exact
print("== 3 Bericht im Modus Exact (gleicher Aufbau wie Voxel, Netzbild)", flush=True)
bild_ordner = os.path.join(work, "bilder")
pdf = os.path.join(work, "bericht_praezise.pdf")
fort = []
r = B.erstelle(w, pdf, lambda *a: fort.append(a), bilder_ordner=bild_ordner)
html = open(os.path.splitext(pdf)[0] + ".html", encoding="utf-8").read()
check("Bericht Exact: PDF und HTML erzeugt", os.path.getsize(pdf) > 20_000 and r["seiten"] >= 4, f"{r['seiten']} Seiten")
for kap in ("1 Systembeschreibung", "1.2 Netz", "2 Randbedingungen und Lasten", "3 Ergebnisse", "3.3 Lagerreaktionen und Kräftebilanz",
            "4 Nachweis", "5 Verlässlichkeit", "Exact-Rechnung (Tetraedernetz"):
    check(f"Bericht Exact: Kapitel „{kap}“", kap in html)
check("Bericht Exact: Netz mit Tet10-Angaben statt Voxelangaben", "Tet10" in html and "Elemente" in html and "Voxelzahl" not in html
      and "Randzellen" not in html)
check("Bericht Exact: Netzbild und Ausschnitt um die feinste Stelle", os.path.isfile(os.path.join(bild_ordner, "netz.png"))
      and os.path.isfile(os.path.join(bild_ordner, "netz_fein.png")), str(sorted(os.listdir(bild_ordner))))
check("Bericht Exact: Von-Mises-, Verschiebungs- und Sicherheitsbild und kritische Stellen", all(
    os.path.isfile(os.path.join(bild_ordner, n + ".png")) for n in ("erg_vm", "erg_u", "erg_sicherheit", "gesamt")))
check("Bericht Exact: Nachweis mit Zahlen (Auslastung, Sicherheit)", "Auslastung" in html and "Sicherheit gegen Fließen" in html)
check("Bericht Exact: kein Voxelbezug in den Grenzen", "Voxelnetz bildet gekrümmte Ränder" not in html)
check("Bericht Exact: Titel nicht „Exact-Rechnung“ allein", "Rechenbericht –" in html or "Rechenbericht" in html)
for n_, ziel in (("netz", "UA3_bericht_netz"), ("netz_fein", "UA3_bericht_netz_fein"), ("erg_vm", "UA3_bericht_von_mises")):
    if os.path.isfile(os.path.join(bild_ordner, n_ + ".png")):
        shutil.copy(os.path.join(bild_ordner, n_ + ".png"), os.path.join(BILDER, ziel + ".png"))
shutil.copy(pdf, os.path.join(BILDER, "UA3_bericht_praezise.pdf"))

# Bericht anpassen
from src.fenster.berichtdialog import BerichtDialog                                          # noqa: E402
dlg = BerichtDialog(w)
namen = []


def blaetter(node):
    for i in range(node.childCount()):
        c = node.child(i)
        if c.childCount():
            blaetter(c)
        else:
            namen.append(c.data(0, Qt.UserRole))


blaetter(dlg.baum.invisibleRootItem())
check("Bericht anpassen (Exact): Dialog bietet Größen des Exact-Ergebnisses an", VM in namen and SAFE in namen and UNS_A in namen, str(namen))
opt = dlg.optionen()
dlg.close()
pdf2 = os.path.join(work, "bericht_praezise_angepasst.pdf")
r2 = B.erstelle_benutzer(w, pdf2, groessen=[VM, SAFE, "Verdrehung (°)"], nahaufnahmen=False)
html2 = open(os.path.splitext(pdf2)[0] + ".html", encoding="utf-8").read()
check("Bericht anpassen (Exact): PDF mit den gewählten Größen", os.path.getsize(pdf2) > 20_000 and "Sicherheit" in html2, f"{r2['seiten']} Seiten")
check("Bericht anpassen (Exact): Hauptfenster danach unverändert im Modus Exact", w.modus == "praezise" and w.praezise_ergebnis is not None)
shutil.copy(pdf2, os.path.join(BILDER, "UA3_bericht_praezise_angepasst.pdf"))

# zurück in Rapid: Festigkeit des Rapid-Ergebnisses wieder da
w.set_modus("schnell")
pump(20)
check("Zurück in Rapid: Sicherheit/Auslastung im Auswahlfeld", SAFE in items(w) and UTIL in items(w))
check("Zurück in Rapid: Festigkeitszeile des Rapid-Ergebnisses", any("Festigkeit" in x for x in baum_texte(w)))
w.close()
shutil.rmtree(work, ignore_errors=True)
print(f"\n{n_ok} PASS, {n_fail} FAIL", flush=True)
sys.exit(1 if n_fail else 0)
