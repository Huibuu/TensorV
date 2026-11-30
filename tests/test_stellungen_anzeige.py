# testart: gpu
"""Stellungen im Rapid-Modus: Ergebnis und Anzeige (KS6, Doku 13, Doku 25 § 19.8). Aufruf:
    venv\\Scripts\\python.exe tests\\test_stellungen_anzeige.py        (~3 min, GPU, Hauptfenster ohne Bildschirm)

Rechnet den Schnapphaken P18 (validation/cases/P18_Schnapphaken.json, großes Gleiten) im Programm wie der Anwender: 
  Teil A: nur Lastschritt 1 (ein Lastschritt, mehrere Teilschritte)
    1. Ergebnis: Stellungen, float32, monoton wachsender Weg, Beschriftung
    2. Regler „Stellung“ sichtbar, Stellung zeigen (Kopie im Mapper, Punkte = Grund + Überhöhung · u), Überhöhung ändern,
       zurück zum Lastschritt
    3. Abspielen: jede Stellung genau einmal, GIF: ein Bild je Stellung (echte Verformung)
    4. Voxelansicht (ohne CAD-Fläche): dieselben Stellungen
  Teil B: drei Lastschritte
    5. Ergebnisfläche bleibt beim Schrittwechsel dieselbe (kein Neuaufbau), Felder pro Schritt verschieden
    6. Farbfeld einer Stellung = linear zwischen den Lastschritten, Verschiebung aus u
    7. Auswahl von Hand beendet die Stellung; Knöpfe ◀ ▶ gehen Stellung für Stellung
    8. GIF: Lastschritte und Stellungen (ohne interpolierte Zwischenbilder)
"""
import copy
import json
import os
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings, Qt                                                         # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox               # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import stellungen as ST                                              # noqa: E402
from src.fenster import ergebnis_ansicht as EA                                               # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ks6_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
# ST1 (N86) / SI1: die frühere Rückfrage „Spannungen in den Zwischenstellungen“ darf nicht mehr kommen (wird mitgezählt; Teil B prüft die interpolierten
# Spannungen zwischen den Lastschritten); alle übrigen Rückfragen (Prüfliste) mit Ja
fragen_vm = []
QMessageBox.question = staticmethod(lambda *a, **k: (fragen_vm.append(a[1]), QMessageBox.No)[1]
                                   if a[1] == "Spannungen in den Zwischenstellungen" else QMessageBox.Yes)
QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
QMessageBox.exec = QDialog.exec

FALL = os.path.join(ROOT, "validation", "cases", "P18_Schnapphaken.json")


def pump(n=8):
    for _ in range(n):
        app.processEvents()


def rechne(aendern=None):
    """P18 laden und rechnen wie im Programm; `aendern(d)` ändert das Projekt vorher."""
    d = json.load(open(FALL, encoding="utf-8"))
    d["cad_path"] = os.path.join(os.path.dirname(FALL), d["cad_path"])
    if aendern:
        aendern(d)
    pfad = os.path.join(work, f"p18_{len(os.listdir(work))}.json")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (pfad, ""))
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    pump(10)
    w.on_load_project()
    pump(20)
    t = time.perf_counter()
    w.on_solve()
    pump(30)
    print(f"  gerechnet in {time.perf_counter() - t:.0f} s", flush=True)
    w.set_reiter(5)
    pump(10)
    return w


def nur_schritt1(d):
    f1 = float(d["bcs"][1]["schritte"]["1"])
    d["bcs"][1]["value"] = [f1 * float(v) for v in d["bcs"][1]["value"]]
    d["bcs"][1].pop("schritte")


def text_von(w, name):
    a = w.plotter.renderer.actors.get(name)
    return "" if a is None else " ".join((a.GetText(i) or "") for i in range(4))


# ------------------------------------------------------------------------------------------------ Teil A
print("== A  ein Lastschritt, mehrere Teilschritte", flush=True)
w = rechne(nur_schritt1)
res = w.computed_results
st = res.get("stellungen") or []
n_pkt = w.actors["voxel"][0].mapper.GetInput().n_points
check("Rechnung ohne Fehlermeldung, Ergebnis da", res.get("displacements") is not None and not [m for m in meld if m[0] == "critical"],
      str(meld[:2]))
check("Ein Lastschritt, Stellungen vor dem Lastschritt gespeichert", w.schritt_combo.count() == 1 and len(st) >= 3, f"{len(st)} Stellungen")
check("Stellung: u float32 (Knoten × 3), Anteil j/n, konvergiert, Kräfte",
      all(e["u"].shape == (n_pkt, 3) and e["u"].dtype == np.float32 and np.isfinite(e["u"]).all() and e["konvergiert"]
          and abs(e["anteil"] - e["teil"] / e["n_teil"]) < 1e-12 and "normalkraft" in e and "reibkraft" in e for e in st))
mx = [float(np.linalg.norm(e["u"], axis=1).max()) for e in st]
mx_end = float(np.linalg.norm(np.asarray(res["displacements"]), axis=1).max())
check("Weg wächst mit dem Anteil (Wegvorgabe linear) bis zum Lastschritt", all(b >= a - 1e-6 for a, b in zip(mx, mx[1:]))
      and mx[-1] <= mx_end * 1.001, f"{mx[0]:.3f} … {mx[-1]:.3f} → {mx_end:.3f} mm")
check("Verschiebung der Stellung j liegt bei j/n des Wegs (±5 % des Endwerts)",
      all(abs(m - e["anteil"] * mx_end) <= 0.05 * mx_end for m, e in zip(mx, st)), str([round(m / mx_end, 3) for m in mx]))
n_ges = len(st) + 1
af = w.abspiel_fenster                         # ST1 (N95): Regler und Abspielsteuerung im Abspielfenster
check("Regler „Stellung“ sichtbar mit allen Bildern (Abspielfenster), Abspielknöpfe sichtbar, „Animation“",
      w.stellung_slider.isVisibleTo(af) and w.stellung_slider.maximum() == n_ges - 1 and w.schritt_abspiel_btn.isVisibleTo(w.eval_tab)
      and w.anim_btn.text() == "Animation" and w.schritt_zurueck_btn.isVisibleTo(af), f"{w.stellung_slider.maximum() + 1} Bilder")
check("Regler steht auf dem Lastschritt (letzte Stellung)", w.stellung_slider.value() == n_ges - 1)

print("-- Spannungen in den Stellungen (SI1: immer gerechnet, Option entfallen)", flush=True)
check("SI1: Option „Spannungen in Zwischenstellungen“ entfallen", not hasattr(w, "stellungen_vm_combo"))
check("Jede Stellung trägt Von-Mises und den Spannungstensor (float32, je Knoten)",
      all("vm" in e and e["vm"].dtype == np.float32 and e["vm"].shape == (n_pkt,) and np.isfinite(e["vm"]).all()
          and e.get("s") is not None and e["s"].shape == (n_pkt, 6) and e["s"].dtype == np.float32 for e in st))
vm_max = [float(e["vm"].max()) for e in st]
vm_end = float(np.nanmax(np.asarray(res["nodal_stress_vm"])))
check("Von-Mises wächst mit dem Teilschritt und liegt in der Größenordnung des Lastschritts (0,3…3 ×)",
      all(b >= a - 1e-6 for a, b in zip(vm_max, vm_max[1:])) and 0.3 * vm_end <= vm_max[-1] <= 3.0 * vm_end,
      f"{vm_max[0]:.2f} … {vm_max[-1]:.2f} MPa, Lastschritt {vm_end:.2f} MPa (geglättet)")
check("SI1: kein Projektschlüssel „stellungen_vm“ mehr", "stellungen_vm" not in w._collect_project_data(None))
print("-- Stellung zeigen", flush=True)
akt = w.actors["results"][0]
orig_eingabe = akt.mapper.GetInput()
w.stellung_slider.setValue(1)
pump(5)
sw = w._st_w
c = w._wg_cache
check("Stellung 2 im Bild: Kopie im Mapper, Originaldaten unberührt", sw is not None and akt.mapper.GetInput() is sw["spiel"]
      and sw["spiel"] is not orig_eingabe and c is not None and c["gew"] is not None)
u_soll = ST.auf_punkte(c["gew"], st[1]["u"])
check("Wiedergabe färbt nach dem gewählten Feld: aktives Feld der Kopie, nicht „Verschiebung“ (Fehler seit UA4, 02.11.)",
      sw["spiel"].active_scalars_name == c["anz"], f"aktiv {sw['spiel'].active_scalars_name!r}, gewählt {c['anz']!r}")
f = float(w.scale_spinbox.value())
check("Punkte = Grundpunkte + Überhöhung · u der Stellung (aus der Flächenzuordnung)",
      np.allclose(np.asarray(sw["spiel"].points), c["base"] + f * u_soll, atol=1e-6), f"Überhöhung {f:g}")
check("Verschiebung der Stellung geringer als im Lastschritt, Beschriftung nennt Stellung 2",
      np.abs(u_soll).max() < np.abs(c["daten"][0][1]).max() and "Stellung 2 von" in text_von(w, "wiedergabe_text"), text_von(w, "wiedergabe_text"))
w.result_combo.setCurrentText("Spannung Von-Mises (MPa)")
pump(10)
w.stellung_slider.setValue(2)
pump(5)
c_vm = w._wg_cache
b_vm = w._st_w["b"]
check("Von-Mises in der Stellung = gespeicherter Wert auf den Punkten, Text nennt die Herkunft",
      np.allclose(np.asarray(w._st_w["spiel"].point_data[c_vm["anz"]]), ST.auf_punkte(c_vm["gew"], st[2]["vm"]), rtol=1e-4, atol=1e-6)
      and "aus der Spannung dieses Teilschritts (gerechnet" in text_von(w, "wiedergabe_text"), text_von(w, "wiedergabe_text"))
w.stellung_slider.setValue(1)
pump(5)
w.scale_spinbox.setValue(f * 2.0)
pump(5)
check("Überhöhung geändert: dieselbe Stellung neu gezeichnet", np.allclose(np.asarray(w._st_w["spiel"].points),
                                                                       c["base"] + 2.0 * f * u_soll, atol=1e-6))
w.scale_spinbox.setValue(f)
pump(5)
w.stellung_slider.setValue(n_ges - 1)
pump(10)
check("Zurück auf den Lastschritt: Originaldaten im Mapper, keine Kopie, Text weg", w._st_w is None
      and w.actors["results"][0].mapper.GetInput() is not sw["spiel"] and "wiedergabe_text" not in w.plotter.renderer.actors)

print("-- Abspielen und GIF", flush=True)
bilder_gezeichnet = []
_orig_bild = w._wg_bild


def _bild_merken(wg, b, render=True):
    bilder_gezeichnet.append((b["art"], b.get("j")))
    return _orig_bild(wg, b, render)


w._wg_bild = _bild_merken
w.stellung_slider.setValue(0)
pump(5)
bilder_gezeichnet.clear()
w.schritt_tempo_combo.setCurrentIndex(3)
w.anim_btn.setChecked(True)
t0 = time.time()
while w.schritt_abspiel_btn.isChecked() and time.time() - t0 < 60:
    app.processEvents()
    time.sleep(0.01)
pump(10)
js = [j for a, j in bilder_gezeichnet if a == "stellung"]
check("Animation spielt jede Stellung genau einmal in Reihenfolge, dann den Lastschritt",
      js == list(range(1, len(st) + 1)) and [a for a, _ in bilder_gezeichnet][-1] == "voll"
      and not any(a == "zwischen" for a, _ in bilder_gezeichnet), str(bilder_gezeichnet[:8]))
check("Nach dem Abspielen: Lastschritt voll angezeigt, Regler am Ende", w._st_w is None and w.stellung_slider.value() == n_ges - 1)
w._wg_bild = _orig_bild

import foto_hilfe                                                                            # noqa: E402
import PIL.Image as I                                                                        # noqa: E402


def bild3d():
    pfad = os.path.join(work, "bild.png")
    foto_hilfe.foto(w, pfad, groesse=(480, 320))
    return np.asarray(I.open(pfad).convert("RGB"))


gif = os.path.join(work, "stellungen.gif")
erg = w.gif_aufnehmen(gif, bild_fn=bild3d)
im = I.open(gif)
check("GIF: ein Bild je Stellung und Lastschritt (echte Verformung, nicht die Schwingung)", erg == gif and im.n_frames == n_ges,
      f"{im.n_frames} Bilder, {os.path.getsize(gif) / 1e6:.2f} MB")
check("GIF: Anzeige danach unverändert (Lastschritt, keine Kopie)", w._st_w is None and w.stellung_slider.value() == n_ges - 1)

print("-- Voxelansicht", flush=True)
w.cad_result_checkbox.setChecked(False)
pump(20)
w.stellung_slider.setValue(1)
pump(5)
c2 = w._wg_cache
check("Voxelansicht: Stellung zeigbar (Punkte = Knoten des Voxelnetzes)", w._st_w is not None and c2 is not None and c2["gew"] is not None
      and not w.result_cad_mode)
if c2 is not None and c2["gew"] is not None and w._st_w is not None:
    ids = c2["gew"][0][:, 0]
    check("Voxelansicht: Verschiebung der Stellung = u an den Knoten",
          np.allclose(np.asarray(w._st_w["spiel"].point_data["Verschiebung"]), st[1]["u"][ids], atol=1e-6))
w.stellung_slider.setValue(n_ges - 1)
pump(10)
w.cad_result_checkbox.setChecked(True)
pump(20)
w.close()
del w

# ------------------------------------------------------------------------------------------------ Teil B
print("== B  drei Lastschritte", flush=True)
w = rechne()
res = w.computed_results
n = w.schritt_combo.count()
voll = w._voll_ergebnis(res)
proSchritt = [len(s.get("stellungen") or []) for s in voll["schritte"]] + [len(voll.get("stellungen") or [])]
check("Drei Lastschritte mit Stellungen je Schritt", n == 3 and all(p >= 1 for p in proSchritt), str(proSchritt))
check("SI1: drei Lastschritte ohne Rückfrage, Von-Mises und Spannungstensor in jeder Stellung",
      not fragen_vm and all("vm" in e and e.get("s") is not None for x in voll["schritte"] + [voll] for e in x["stellungen"]),
      str(fragen_vm))
w.zwischenbilder_check.setChecked(True)           # ST1 (N86): Teil B zeigt auch interpolierte Stellungen (Standard: aus)
pump(5)
print(f"  Stellungen: {ST.gesamtzahl(voll)}, Speicher {sum(e['u'].nbytes for s in voll['schritte'] + [voll] for e in s['stellungen']) / 1e6:.0f} MB", flush=True)
folge0 = ST.wiedergabefolge(voll, 0)
check("Regler: Lastschritte + alle Stellungen", w.stellung_slider.maximum() + 1 == len(folge0) == 3 + ST.gesamtzahl(voll))

surf0 = w._cad_result_cache["surf"]
zeiten, npts = [], set()
for k in (1, 2, 3, 2, 1, 3):
    t = time.perf_counter()
    w.zeige_schritt(k)
    zeiten.append(time.perf_counter() - t)
    npts.add(w.result_surface.n_points)
check("Schrittwechsel baut die CAD-Fläche nicht neu (gleiches Objekt, gleiche Punktzahl)",
      w._cad_result_cache["surf"] is surf0 and len(npts) == 1, f"{npts}, Zeit je Wechsel {np.mean(zeiten):.2f} s")
def kamera():
    c = w.plotter.camera
    return np.concatenate([np.array(c.position), np.array(c.focal_point), np.array(c.up), [c.view_angle, c.parallel_scale]])


# Ausschnitt eingestellt (hineingezoomt und verschoben): Schrittwechsel, Stellungen und Abspielen dürfen ihn nicht zurücksetzen
w.plotter.renderer.camera_set = False      # wie nach dem Laden eines Projekts (Kamera nur auf VTK-Ebene eingestellt)
cam = w.plotter.camera
fp = np.array(cam.focal_point) + np.array([2.0, 0.0, 0.5])
cam.focal_point = tuple(fp)
cam.position = tuple(np.array(cam.position) + np.array([2.0, 0.0, 0.5]))
cam.zoom(4.0)
w.plotter.render()
k_vor = kamera()
for k in (1, 2, 3, 1):
    w.zeige_schritt(k)
    pump(5)
k_nach_schritt = kamera()
check("Schrittwechsel setzt den Bildausschnitt nicht zurück", np.allclose(k_vor, k_nach_schritt, rtol=1e-6, atol=1e-6),
      f"Abweichung {np.abs(k_vor - k_nach_schritt).max():.3g}")
w.stellung_slider.setValue(7)
pump(5)
w.stellung_slider.setValue(30)
pump(5)
w.stellung_slider.setValue(w.stellung_slider.maximum())
pump(5)
check("Stellungen und Regler setzen den Bildausschnitt nicht zurück", np.allclose(k_vor, kamera(), rtol=1e-6, atol=1e-6),
      f"Abweichung {np.abs(k_vor - kamera()).max():.3g}")
w.zeige_schritt(3)
pump(5)
vm = [float(np.nanmax(np.asarray(w.result_surface.point_data["Spannung Von-Mises (MPa)"]))) if (w.zeige_schritt(k) or True) else 0
      for k in (1, 2, 3)]
check("Felder wechseln mit dem Schritt (Von-Mises-Maxima verschieden)", len(set(round(v, 3) for v in vm)) >= 2, str([round(v, 1) for v in vm]))
w.zeige_schritt(3)
pump(5)
c = w._wg_erfassen()
check("Wiedergabe-Daten aller Lastschritte erfasst (gleiche Fläche), Stellungen zuordenbar", c is not None and len(c["daten"]) == 3
      and c["gew"] is not None, "" if c is None else f"{c['daten'][0][0].shape[0]} Punkte")

# Stellung in Schritt 2: Farbfeld linear zwischen Schritt 1 und 2 – SI1: Spannungen sind je Stellung gerechnet, deshalb hier
# eine Größe, die nicht je Stellung vorliegt (Spannungsunsicherheit)
w.result_combo.setCurrentText("Spannungsunsicherheit (MPa)")
pump(10)
c = w._wg_erfassen()
pos = next(i for i, b in enumerate(folge0) if b["art"] == "stellung" and b["k"] == 2 and b["j"] == 2)
w.stellung_slider.setValue(pos)
pump(5)
b = folge0[pos]
a = b["e"]["anteil"]
soll = (1 - a) * c["daten"][0][0] + a * c["daten"][1][0]
ist = np.asarray(w._st_w["spiel"].point_data[c["anz"]])
check("Stellung 2 von Schritt 2: Farbfeld = linear zwischen Lastschritt 1 und 2", np.allclose(ist, soll, rtol=1e-4, atol=1e-4),
      f"Anteil {a:.2f}")
check("Hinweis im Bild: Lastschritt, Stellung, Normalkraft", "Lastschritt 2 von 3" in text_von(w, "wiedergabe_text")
      and "Normalkraft" in text_von(w, "wiedergabe_text"), text_von(w, "wiedergabe_text"))

# Verschiebungsgröße exakt
w.result_combo.setCurrentText("Verschiebung (mm)")
pump(10)
c = w._wg_erfassen()
w.stellung_slider.setValue(pos)
pump(5)
exakt = ST.auf_punkte(c["gew"], np.linalg.norm(b["e"]["u"], axis=1)) * c["faktor"]
check("Verschiebung (mm) einer Stellung exakt aus u (nicht interpoliert)",
      np.allclose(np.asarray(w._st_w["spiel"].point_data[c["anz"]]), exakt, atol=1e-5))
check("Farbskala deckt auch die Stellungen ab", c["bereich"] is not None and c["bereich"][1] >= float(exakt.max()) - 1e-6)

# Auswahl von Hand beendet die Stellung
w.schritt_combo.setCurrentIndex(0)
pump(10)
check("Lastschritt von Hand gewählt: Stellung verlassen, Regler steht auf Lastschritt 1", w._st_w is None
      and w.stellung_slider.value() == 0 + sum(1 for x in folge0 if x["art"] == "stellung" and x["k"] == 1), f"Regler {w.stellung_slider.value()}")
p0 = w.stellung_slider.value()
QTest.mouseClick(w.schritt_vor_btn, Qt.LeftButton)
pump(5)
check("Knopf „vor“: nächste Stellung (nicht der nächste Lastschritt)", w.stellung_slider.value() == p0 + 1
      and folge0[p0 + 1]["art"] == "stellung", f"{p0} → {w.stellung_slider.value()}")
QTest.mouseClick(w.schritt_zurueck_btn, Qt.LeftButton)
pump(5)
check("Knopf „zurück“: wieder der Lastschritt", w.stellung_slider.value() == p0 and w._st_w is None)

# GIF
def bild3d():
    pfad = os.path.join(work, "bild.png")
    foto_hilfe.foto(w, pfad, groesse=(480, 320))
    return np.asarray(I.open(pfad).convert("RGB"))


w.zeige_schritt(1)
pump(5)
gif = os.path.join(work, "schritte.gif")
w.gif_aufnehmen(gif, bild_fn=bild3d)
im = I.open(gif)
soll_n = len(EA.ErgebnisAnsichtMixin._gif_ausduennen(ST.wiedergabefolge(voll, EA.GIF_ZWISCHENBILDER)))
check("GIF: Lastschritte und alle Stellungen, keine interpolierten Zwischenbilder",
      im.n_frames == soll_n == len(folge0), f"{im.n_frames} Bilder, {os.path.getsize(gif) / 1e6:.2f} MB")
check("Keine Fehlermeldung während der Anzeige", not [m for m in meld if m[0] == "critical"], str([m for m in meld if m[0] == "critical"]))

print("\nALLE TESTS BESTANDEN" if ok else "\nFEHLER")
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
