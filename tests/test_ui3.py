# testart: cpu
"""
UI3 Oberfläche-Reste (Doku 33 „## UI3“): Prüfliste und weitere Werkzeuge als nicht modale Bedienfenster, Schnitt ohne graue
Ränder, Farbskala-Titel, Kraft 0 sofort rot, kleine Fenster.

Aufruf: venv/Scripts/python.exe tests/test_ui3.py     (offscreen, keine Rechnung)
"""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                          # noqa: E402
from PySide6.QtWidgets import QApplication                                                    # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ui3_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
w = M.MainWindow()
w.show()

print("== 1 Prüfliste als Bedienfenster", flush=True)
from src.ui.pruefliste import Pruefpunkt, PruefListe                                          # noqa: E402
from src.ui.bedienfenster import Bedienfenster                                                # noqa: E402
w.pruefliste_fenster_im_test = True
aufrufe = []
w._pruefpunkte = lambda: [Pruefpunkt("warnung", "Keine Last: Test", 2)]
w.on_solve_orig = w.on_solve
w.on_solve = lambda case=None: aufrufe.append(("on_solve", case, w.pruefliste_vor_rechnen()))
w._solve_only_case = None
erg = w.pruefliste_vor_rechnen()
f = getattr(w, "_pruefliste_fenster", None)
check("Liste erscheint als Bedienfenster, Rechnung startet noch nicht", erg is False and isinstance(f, Bedienfenster)
      and f.isVisible() and not f.isModal())
check("kein modaler Dialog: Hauptfenster bleibt bedienbar", w.isEnabled() and app.activeModalWidget() is None)
f.rechnen_btn.click()
check("„Trotzdem rechnen“ schließt und startet die Rechnung (Freigabe, nur eine Prüfung)",
      not f.isVisible() and aufrufe == [("on_solve", None, True)] and w._pruefliste_gezeigt, str(aufrufe))
w._pruefliste_gezeigt = False
w.pruefliste_vor_rechnen()
f = w._pruefliste_fenster
f.abbrechen_btn.click()
check("„Zurück“ schließt ohne Rechnung", not f.isVisible() and f.aktion == "abbrechen" and len(aufrufe) == 1)
w.pruefliste_vor_rechnen()
f = w._pruefliste_fenster
from PySide6.QtTest import QTest                                                              # noqa: E402
from PySide6.QtCore import Qt                                                                 # noqa: E402
QTest.keyClick(f, Qt.Key_Escape)
check("Esc schließt die Liste", not f.isVisible())
w._pruefpunkte = lambda: [Pruefpunkt("fehler", "Keine Lagerung: Test", 2)]
w.pruefliste_vor_rechnen()
f = w._pruefliste_fenster
check("bei Fehler kein „Trotzdem rechnen“, Enter rechnet nicht", f.rechnen_btn.isHidden())
QTest.keyClick(f, Qt.Key_Return)
check("Enter bei Fehler startet nichts", len(aufrufe) == 1)
f.abbrechen_btn.click()
w._pruefpunkte = lambda: [Pruefpunkt("warnung", "Keine Last: Test", 2), Pruefpunkt("hinweis", "Netz sehr fein: Test", 3)]
w.pruefliste_vor_rechnen()
f = w._pruefliste_fenster
f._anklicken(f.punkte[1])
check("Klick auf eine Zeile springt in den Reiter, die Liste bleibt offen", f.isVisible() and w._reiter == 3, str(w._reiter))
f.zeilen[1][2]["info"].click()
check("Info-Knopf blendet Meldung und „So geht's“ nur bei dieser Zeile ein", f._anleitungen[id(f.punkte[1])][1].isVisibleTo(f)
      and not f._anleitungen[id(f.punkte[0])][1].isVisibleTo(f))
f.zeilen[1][2]["info"].click()
check("Kurztitel statt Langtext in der Zeile", f.zeilen[1][1].text() == "Netz sehr fein", f.zeilen[1][1].text())
f._anklicken(f.punkte[0])
check("anderer Punkt: Reiter 2, Detail nennt „Last“", w._reiter == 2 and "Last" in f._anleitungen[id(f.punkte[0])][1].text())
from PySide6.QtCore import QPoint                                                             # noqa: E402
QTest.mouseClick(f._anleitungen[id(f.punkte[1])][0], Qt.LeftButton)
check("echter Mausklick auf die Zeile wirkt", w._reiter == 3, str(w._reiter))
f.abbrechen_btn.click()

print("== 1b Hintergrundprüfung: behobene Punkte verschwinden", flush=True)
zustand = {"lager": False, "last": False}


def punkte_jetzt():
    out = []
    if not zustand["lager"]:
        out.append(Pruefpunkt("fehler", "Keine Lagerung: Test", 2))
    if not zustand["last"]:
        out.append(Pruefpunkt("warnung", "Keine Last: Test", 2))
    return out


w._pruefpunkte = punkte_jetzt
w.pruefliste_vor_rechnen()
f = w._pruefliste_fenster
check("Start: zwei Punkte, bei Fehler kein „Trotzdem rechnen“", len(f.zeilen) == 2 and f.rechnen_btn.isHidden())
f._anklicken(f.punkte[0])
check("Klick lässt die Liste offen (Reiter gewechselt)", f.isVisible() and w._reiter == 2 and f.aktion == "zeigen")
check("Zeitgeber läuft, solange die Liste offen ist", f._timer.isActive())
check("ohne Änderung bleibt die Liste gleich", f.nachpruefen() is False and len(f.zeilen) == 2)
zustand["lager"] = True
check("Lager gesetzt → Punkt verschwindet, „Trotzdem rechnen“ erscheint", f.nachpruefen() and len(f.zeilen) == 1
      and not f.rechnen_btn.isHidden() and f._gewaehlt is None)
zustand["last"] = True
f.nachpruefen()
check("alles behoben → „Alles in Ordnung“, Knopf „Rechnen“", len(f.zeilen) == 0 and "Alles in Ordnung" in f.kopfzeile.text()
      and f.rechnen_btn.text() == "Rechnen")
zustand["lager"] = False
f.nachpruefen()
check("neuer Fehler erscheint wieder", len(f.zeilen) == 1 and f.rechnen_btn.isHidden())
f.abbrechen_btn.click()
check("Zeitgeber steht nach dem Schließen", not f._timer.isActive())
w.pruefliste_fenster_im_test = False

print("== 2 Schnitt, Explosion, Gitter als Bedienfenster", flush=True)
import numpy as np                                                                            # noqa: E402
from build123d import Align, Box, Compound, Pos, export_step                                  # noqa: E402
from PySide6.QtWidgets import QDialog                                                         # noqa: E402


def kein_dialog(self):
    raise AssertionError("modaler Dialog geöffnet: " + self.windowTitle())


QDialog.exec = kein_dialog
step = os.path.join(work, "zwei.step")
export_step(Compound(children=[Box(100, 40, 10, align=(Align.MIN,) * 3), Pos(0, 0, 10) * Box(40, 40, 10, align=(Align.MIN,) * 3)]), step)
w.on_import_cad(step)
for _ in range(10):
    app.processEvents()
check("Testmodell mit zwei Bauteilen", len(w.cad_parts) == 2)
w.clip_action_btn.click()
sf = w._bf_offen("schnitt")
check("Schnitt-Knopf öffnet das Schnitt-Fenster", sf is not None and w.clip_action_btn.isChecked())
fe = sf.felder
fe["richtung"].setCurrentIndex(0)
fe["richtung"].activated.emit(0)
fe["pos"].setValue(30.0)
check("Schnitt: Lage 30 mm gilt sofort", abs(w.clip_plane.GetOrigin()[0] - 30.0) < 1e-6, str(w.clip_plane.GetOrigin()))
n0 = np.array(w.clip_plane.GetNormal())
fe["umkehren"].click()
check("Schnitt: Seite umkehren dreht die Normale", np.allclose(np.array(w.clip_plane.GetNormal()), -n0))
fe["regler"].setValue(500)
check("Schnitt: Regler setzt die Lage (Mitte 50 mm)", abs(w.clip_plane.GetOrigin()[0] - 50.0) < 0.2, str(w.clip_plane.GetOrigin()))
w._on_clip_plane_changed((1.0, 0.0, 0.0), (65.0, 20.0, 10.0), True)          # wie Ziehen am Werkzeug im Bild
check("Schnitt: Ziehen am Werkzeug im Bild aktualisiert das Fenster", abs(fe["pos"].value() - 65.0) < 1e-6
      and w.clip_gizmo is not None and w.clip_edit_btn.isChecked() and fe["werkzeug"].isChecked(), str(fe["pos"].value()))
fe["pos"].setValue(80.0)
sf.abbrechen_knopf.click()
check("Schnitt: Abbrechen stellt die alte Ebene wieder her und schließt",
      not sf.isVisible() and np.allclose(np.array(w.clip_plane.GetNormal()), n0) and w.clip_action_btn.isChecked()
      and abs(w.clip_plane.GetOrigin()[0] - 50.0) < 1e-6, str(w.clip_plane.GetOrigin()))
w.clip_action_btn.click()
check("Schnitt aus: Fenster zu", w._bf_offen("schnitt") is None and not w.clip_action_btn.isChecked())

w.explode_btn.click()
ef = w._bf_offen("explosion")
check("Explosion-Knopf öffnet das Explosions-Fenster", ef is not None and w.explode_btn.isChecked())
ef.felder["abstand"].setValue(120)
check("Explosion: Regler 120 % wirkt (Versatz wächst)", abs(w.EXPLODE_FACTOR - 1.2) < 1e-9)
v1 = np.linalg.norm(w._explode_offsets())
ef.abbrechen_knopf.click()
check("Explosion: Abbrechen stellt 60 % wieder her (Explosion bleibt an, der Knopf war geklickt)",
      abs(w.EXPLODE_FACTOR - 0.6) < 1e-9 and w.explode_btn.isChecked() and not ef.isVisible() and v1 > 0)
w.explode_btn.click()
check("Explosion aus per Knopf", not w.explode_btn.isChecked() and w._bf_offen("explosion") is None)

w.grid_menu.actions()[0].trigger()
gf = w._bf_offen("gitter")
check("Gitter ausrichten: Menü öffnet das Gitter-Fenster", gf is not None)
gf.felder["face"].setChecked(True)
check("Gitter: Fläche-Art ohne Auswahl → OK/Anwenden gesperrt", not gf.ok_knopf.isEnabled() and not gf.anwenden_knopf.isEnabled())
gf.felder["aus"].setChecked(True)
check("Gitter: „Wie CAD“ → OK frei", gf.ok_knopf.isEnabled())
gf.felder["auto"].setChecked(True)
gf.ok_knopf.click()
check("Gitter: automatisch angewendet, Fenster zu", not gf.isVisible() and w.grid_frame.get("mode") in ("auto", "aus"),
      str(w.grid_frame.get("mode")))

print("== 3 Schnitt ohne ungültige Randpunkte (N26)", flush=True)
from src.postprocessing.section_cap import nan_vom_nachbarn_fuellen                          # noqa: E402
X = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [10, 0, 0], [11, 0, 0], [12, 0, 0]], dtype=float)
teil = np.array([0, 0, 0, 1, 1, 1])
nan = float("nan")
vm = np.array([5.0, nan, nan, 50.0, nan, 70.0])
vek = np.array([[1, 1, 1], [nan, nan, nan], [2, 2, 2], [9, 9, 9], [8, 8, 8], [nan, 0, 0]], dtype=float)
leer = np.full(6, nan)
r = nan_vom_nachbarn_fuellen(X, {"vm": vm, "u": vek, "leer": leer}, teil)
check("N26: alle ungültigen Punkte gefüllt (Zahl 0 NaN), Feld und Vektor",
      np.isfinite(r["vm"]).all() and np.isfinite(r["u"]).all(), f"vm {r['vm']}")
check("N26: Wert vom nächsten gültigen Punkt DESSELBEN Bauteils", r["vm"][1] == 5.0 and r["vm"][2] == 5.0 and r["vm"][4] in (50.0, 70.0)
      and r["vm"][3] == 50.0, str(r["vm"]))
check("N26: Feld ohne einen gültigen Wert bleibt unverändert, Eingabe unverändert", np.isnan(r["leer"]).all() and np.isnan(vm[1]))

print("== 3b Schnittfläche: Überhöhung wechseln verschiebt die Roh-Fläche nicht (Bruchstücke)", flush=True)
import pyvista as pv                                                                          # noqa: E402
from src.postprocessing.section_cap import build_section_cap_deformed                        # noqa: E402


class _Mapper:
    n_parts = 1

    def interpolate(self, X, felder, part=None):
        return {k: np.zeros((len(X),) + np.asarray(v).shape[1:]) for k, v in felder.items()}


kugel = pv.Sphere(radius=20.0, theta_resolution=40, phi_resolution=40).triangulate()
roh0 = np.array(kugel.points, copy=True)
u = np.random.default_rng(1).normal(scale=0.1, size=kugel.points.shape)
vm = pv.PolyData(roh0.copy())
vm.point_data["Verschiebung"] = np.zeros_like(roh0)


def cap(scale):
    return build_section_cap_deformed(kugel, u, (1.0, 0.0, 0.0), (0.0, 0.0, 0.0), 1.0, _Mapper(), vm, scale, field_names=[],
                                      part_meshes=None)


c1 = cap(1.0)
cap(60.0)
cap(20.0)
c2 = cap(1.0)
check("Roh-Fläche bleibt unverändert (vorher: wuchs mit jeder Überhöhung)", np.array_equal(np.asarray(kugel.points), roh0),
      f"max Abweichung {np.abs(np.asarray(kugel.points) - roh0).max():.3g} mm")
check("gleiche Überhöhung → gleiche Schnittfläche nach dem Wechsel", c1 is not None and c2 is not None
      and np.allclose(c1.bounds, c2.bounds, atol=1e-9), f"{c1.bounds if c1 else None} / {c2.bounds if c2 else None}")

print("== 5 Kraft 0 sofort rot (UA9-Rest)", flush=True)
from PySide6.QtWidgets import QComboBox, QLineEdit                                            # noqa: E402
from src.fenster.hilfen import FORCE_TYPES                                                    # noqa: E402
lf = w.on_apply_force()
for _ in range(4):
    app.processEvents()
tc = next(c for c in lf.formular.findChildren(QComboBox) if c.count() == len(FORCE_TYPES))
tc.setCurrentIndex(1)                                    # Kraft Vektor X,Y,Z
for _ in range(4):
    app.processEvents()
vek = [e for e in lf.formular.findChildren(QLineEdit) if e.isVisibleTo(lf.formular)]
check("Kraft Vektor: drei Eingabefelder X, Y, Z sichtbar", len(vek) == 3, str(len(vek)))
for e in vek:
    e.setText("0")
check("Kraft Vektor 0;0;0: alle drei Felder sofort rot, OK gesperrt (beim Tippen, nicht erst bei OK)",
      all(e.property("eingabe_fehler") for e in vek) and not lf._eingabe_gueltig, str([e.property("eingabe_fehler") for e in vek]))
check("Tooltip erklärt es", "keine Wirkung" in vek[0].toolTip(), vek[0].toolTip())
vek[1].setText("5")
check("eine Richtung ungleich 0 → rot weg, OK frei", not any(e.property("eingabe_fehler") for e in vek) and lf._eingabe_gueltig)
vek[1].setText("")
vek[0].setText("")
vek[2].setText("")
check("alles leer → ebenfalls rot", all(e.property("eingabe_fehler") for e in vek))
tc.setCurrentIndex(3)                                    # Drehmoment: andere Regel (kein Gruppenfehler)
for _ in range(4):
    app.processEvents()
check("andere Art (Drehmoment): keine Gruppenregel", lf._eingabe_gueltig or not all(e.property("eingabe_fehler") for e in vek))
lf.abbrechen_und_schliessen()

print("== 4 Schnittebene nur beim Ziehen sichtbar", flush=True)
w.clip_action_btn.click()
gz = w.clip_gizmo
check("Ruhezustand: Pfeile da, durchsichtige Ebene (offenes Fenster) nicht", gz.visible and not gz.plane_actor.GetVisibility()
      and not gz.outline_actor.GetVisibility() and all(a_.GetVisibility() for a_, _, _ in gz.handles))
gz._drag = {}                                             # wie „Pfeil angefasst“
gz._ebene_zeigen()
check("beim Ziehen: Ebene sichtbar", gz.plane_actor.GetVisibility() and gz.outline_actor.GetVisibility())
gz.release()
check("nach dem Loslassen: Ebene weg, Werkzeug bleibt", not gz.plane_actor.GetVisibility() and gz.visible)
w.clip_action_btn.click()
w._bf_schliessen_alle()

print("== 6 Ergebnis/Skala wechseln: grobe Zwischenansicht bleibt nicht stehen (Temperatur)", flush=True)
from PySide6.QtWidgets import QFileDialog, QMessageBox                                        # noqa: E402
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
projekt = os.path.join(ROOT, "validation", "cases", "TH5R_Kuehlrippe.json")
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (projekt, ""))
w2 = M.MainWindow()
w2.resize(1400, 850)
w2.show()
w2.on_load_project()
w2.on_solve()
w2.set_reiter(5)
for _ in range(10):
    app.processEvents()
ia = next(i for i in range(w2.result_combo.count()) if w2.result_combo.itemText(i).startswith("Temperatur ("))
iv = next(i for i in range(w2.result_combo.count()) if w2.result_combo.itemText(i).startswith("Temperaturgef"))
w2.result_combo.setCurrentIndex(ia)
for _ in range(5):
    app.processEvents()
w2._lod_active = True                                    # wie nach einem Drehen, dessen Ende nicht gemeldet wurde
w2.actors["results"][0].SetVisibility(False)
w2.result_combo.setCurrentIndex(iv)
for _ in range(5):
    app.processEvents()
rng = w2.actors["results"][0].mapper.GetScalarRange()
check("Ergebnisart gewechselt: grobe Ansicht beendet, volle Fläche sichtbar, Skala folgt",
      not w2._lod_active and w2.actors["results"][0].GetVisibility() and abs(rng[1] - 0.948) < 0.05, f"{rng}")
w2._lod_active = True
w2.actors["results"][0].SetVisibility(False)
w2.use_custom_clim.setChecked(True)
w2.clim_min.setValue(0.1)
w2.clim_max.setValue(0.5)
w2.clim_max.editingFinished.emit()
for _ in range(5):
    app.processEvents()
rng = w2.actors["results"][0].mapper.GetScalarRange()
check("Skala geändert: grobe Ansicht beendet, Skala 0,1–0,5 gilt", not w2._lod_active and w2.actors["results"][0].GetVisibility()
      and abs(rng[0] - 0.1) < 1e-6 and abs(rng[1] - 0.5) < 1e-6, f"{rng}")

print("== 7 Ort zeigen: Werkstoffgrenze im Ergebnisbaum markiert die Stelle im 3D-Bild", flush=True)
from PySide6.QtGui import QStandardItem                                                       # noqa: E402
text = "⚠ Werkstoffgrenze „Stab“ (zulässig 30,0 °C): bis 70,0 °C bei x = 5,0, y = 2,0, z = 1,0 mm; 5,0 % der Knoten darüber"
it = QStandardItem(text)
it.setEditable(False)
w2.eval_model.appendRow(it)
w2.eval_tree.setCurrentIndex(w2.eval_model.indexFromItem(it))
for _ in range(5):
    app.processEvents()
ka = w2.actors.get("ort_zeigen", [])
mitte = np.array(ka[0].GetCenter()) if ka else None
soll = np.asarray(w2._grid_R(), float) @ np.array([5.0, 2.0, 1.0])
check("Klick auf die Werkstoffgrenze: rote Kugel an der genannten Stelle", bool(ka) and np.allclose(mitte, soll, atol=1e-6),
      f"{mitte} soll {soll}")
w2.eval_tree.setCurrentIndex(w2.eval_model.index(0, 0))
for _ in range(5):
    app.processEvents()
check("andere Zeile gewählt: Markierung verschwindet wieder", not w2.actors.get("ort_zeigen"))

print("== 8 kleine Fenster (TR3-Befund 800 x 800)", flush=True)
w3 = M.MainWindow()
w3.resize(800, 800)
w3.show()
w3._an_bildschirm_anpassen()
w3.resize(800, 800)
for _ in range(10):
    app.processEvents()
w3._an_bildschirm_anpassen()
for _ in range(10):
    app.processEvents()
breiten = []
for r in range(7):
    w3.set_reiter(r)
    for _ in range(4):
        app.processEvents()
    breiten.append((w3.main_dock.width(), w3.plotter.interactor.width(), w3.width()))
check("800 px breit: Seitenleiste höchstens 45 % und 3D-Ansicht mindestens 400 px in allen Reitern",
      all(d <= 0.45 * b and v >= 400 for d, v, b in breiten), str(breiten[:2]))

print("ALLES BESTANDEN" if ok else "ES GIBT FEHLER", flush=True)
os._exit(0 if ok else 1)
