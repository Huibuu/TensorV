# testart: cpu
"""
Ergebnisanzeige (UA4, Doku 13 § „Schritte, GIF, Netzlinien, Körper“): Explosion im Exact-Ergebnis, Größe der Min/Max- und
Pfadkugeln, Körper ein-/ausblenden, Netzlinien, Farbstufen als Auswahlliste, Schritte
zurück/vor und Abspielen mit interpolierten Zwischenbildern, GIF-Aufnahme, Ergebniskarte, Voxel und Tet nebeneinander.

Aufruf: venv\\Scripts\\python.exe tests\\test_ergebnisansicht.py [Projektdatei mit gespeichertem Exact-Ergebnis]
Ohne Angabe wird das Referenzergebnis des Schnapphakens (<Referenzordner>\\P18_Schnapphaken\\P18_Schnapphaken.json,
2 Bauteile, 10 Schritte, Ordner P18_Schnapphaken_praezise) benutzt; fehlt es, bricht der Test mit einer Meldung ab (SKIP).
Keine Rechnung: das Projekt wird mit dem gespeicherten Ergebnis geladen (kurz GPU für die Voxelisierung, offscreen).
"""
import os
import shutil
import sys
import tempfile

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

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


QUELLE = sys.argv[1] if len(sys.argv) > 1 else r"<Referenzordner>\P18_Schnapphaken\P18_Schnapphaken.json"
if not os.path.isfile(QUELLE):
    testhelfer.ausgelassen("Ergebnisansicht", f"Referenzprojekt fehlt ({QUELLE}); liegt nur lokal, nicht im Repository", pflicht=False)
    print("ALLE TESTS BESTANDEN (übersprungen)")
    sys.exit(0)

work = tempfile.mkdtemp(prefix="fem_ua4_")
quelle_ordner = os.path.dirname(QUELLE)
basis = os.path.splitext(os.path.basename(QUELLE))[0]
for n_ in os.listdir(quelle_ordner):
    if n_.startswith(basis) and not n_.endswith(".log"):
        s_ = os.path.join(quelle_ordner, n_)
        if os.path.isdir(s_) and "varianten" not in n_:
            shutil.copytree(s_, os.path.join(work, n_))
        elif os.path.isfile(s_) and not n_.endswith(".png"):
            shutil.copy(s_, work)
for n_ in os.listdir(quelle_ordner):
    if n_.endswith(".stp") or n_.endswith(".step"):
        shutil.copy(os.path.join(quelle_ordner, n_), work)
projekt = os.path.join(work, os.path.basename(QUELLE))

from PySide6.QtCore import QSettings, Qt                                                     # noqa: E402
from PySide6.QtTest import QTest                                                             # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox                         # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
import foto_hilfe                                                                            # noqa: E402

_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))


def pump(n=8):
    for _ in range(n):
        app.processEvents()


_ERSATZ = [0]


def bild3d():
    """Bild der 3D-Ansicht als Feld (das Hauptfenster zeichnet offscreen schwarz, daher der Umweg über foto_hilfe)."""
    import PIL.Image as I
    pfad = os.path.join(work, "bild.png")
    try:
        foto_hilfe.foto(w, pfad, groesse=(640, 420))
    except RuntimeError:                                  # TR3: GitHub-Läufer ohne OpenGL – Ersatzbild (der Test zählt nur die GIF-Bilder)
        _ERSATZ[0] += 1
        return np.full((420, 640, 3), (_ERSATZ[0] * 7) % 251, dtype=np.uint8)
    return np.asarray(I.open(pfad).convert("RGB"))


def text_von(name):
    a = w.plotter.renderer.actors.get(name)
    if a is None:
        return ""
    return " ".join((a.GetText(i) or "") for i in range(4)) if hasattr(a, "GetText") else str(a.GetInput())


w = M.MainWindow()
w.resize(1500, 900)
w.show()
pump(10)
w.load_project_file(projekt)
pump(30)
QTest.mouseClick(w.modus_praezise_btn, Qt.LeftButton)
pump(40)
pe = w.praezise_ergebnis
check("Projekt mit Exact-Ergebnis geladen, 2 Bauteile, mehrere Schritte",
      pe is not None and len(w.cad_parts) == 2 and w.schritt_combo.count() > 1, f"{w.schritt_combo.count()} Schritte")
if pe is None:
    raise SystemExit("kein Exact-Ergebnis – weitere Prüfungen entfallen")
n_schritte = w.schritt_combo.count()
w.set_reiter(5)
pump(10)
check("Ergebnisfläche trägt das Bauteilfeld _part (Voraussetzung für Explosion und Körper aus)",
      "_part" in w.result_surface.point_data and set(np.unique(np.rint(w.result_surface.point_data["_part"]))) == {0.0, 1.0})

# ------------------------------------------------------------------------------------------------ 1 Explosion
print("== 1 Explosion (U43)", flush=True)
w.explode_btn.setChecked(True)
pump(15)
check("Explosion Exact: Ergebnis als zwei Bauteile verschoben, zusammenhängende Fläche aus",
      len(w.actors.get("explode", [])) == 2 and not w.actors["results"][0].GetVisibility()
      and all(a.GetVisibility() for a in w.actors["explode"]))
pos = [np.linalg.norm(a.GetPosition()) for a in w.actors["explode"]]
check("Explosion: beide Bauteile sind verschoben", min(pos) > 0.0 or max(pos) > 0.5, str(np.round(pos, 3)))
import pyvista as pv                                                                         # noqa: E402
_kugel = w.plotter.add_mesh(pv.Sphere(radius=w._marker_radius(0.4), center=np.asarray(w.result_surface.points)[0]),
                            color="#ffcc00", pickable=False, reset_camera=False)
w.actors["path"] = [_kugel]                      # Pfadkugel wie beim Pfad-Werkzeug
w._messungen_sichtbarkeit()
pfad_akteure = list(w.actors.get("path", []))
check("Explosion: Pfadkugel (blieb bisher stehen) ist ausgeblendet", pfad_akteure and not any(a.GetVisibility() for a in pfad_akteure))
w.explode_btn.setChecked(False)
pump(10)
check("Explosion aus: zusammenhängende Fläche wieder da, keine Teilbilder, Pfadkugel wieder sichtbar",
      w.actors["results"][0].GetVisibility() and not w.actors.get("explode") and _kugel.GetVisibility())
w.plotter.remove_actor(_kugel)
w.actors["path"] = []

# ------------------------------------------------------------------------------------------------ 2 Kugelgröße
print("== 2 Min/Max-Kugeln (U11)", flush=True)
diag = w._modell_diagonale()
r = w._marker_radius(0.45, diag, 0.006)
w.pitch = 1.0                                    # „kein Voxelraster“ (frühere Ursache: pitch = 1,0 → Kugel 0,45 mm)
r_alt_pitch = max(0.45 * 1.0, 0.006 * diag)
check("Kugelradius im Modus Exact aus Netzweite/Modellgröße: ≤ 0,5 % der Diagonale, unabhängig vom Voxelabstand",
      abs(w._marker_radius(0.45, diag, 0.006) - r) < 1e-12 and r <= 0.005 * diag + 1e-12 < r_alt_pitch,
      f"{r:.3f} mm bei Diagonale {diag:.1f} mm (früher {r_alt_pitch:.3f})")

# ------------------------------------------------------------------------------------------------ 3 Körper, Netzlinien
print("== 3 Körper ein-/ausblenden, Netzlinien", flush=True)
w.koerper_zeigen(0, False)
pump(10)
check("Körper 0 ausgeblendet: nur noch ein Teilbild, zusammenhängende Fläche aus",
      len(w.actors.get("explode", [])) == 1 and not w.actors["results"][0].GetVisibility())
w.koerper_zeigen(1, False)
check("Der letzte sichtbare Körper lässt sich nicht ausblenden", len(w.actors.get("explode", [])) == 1)
w.koerper_alle_zeigen()
pump(10)
check("Alle Körper wieder gezeigt", not w.actors.get("explode") and w.actors["results"][0].GetVisibility())
w._koerper_menue_fuellen()
check("Menü „Körper“: ein Haken je Körper + „Alle zeigen“", len(w.koerper_menu.actions()) >= 3, str([a.text() for a in w.koerper_menu.actions()]))

w.edges_btn.setChecked(True)
pump(10)
ka = w.actors.get("netzkanten", [])
n_lin = ka[0].mapper.GetInput().GetNumberOfLines() if ka else 0
check("Netzlinien an (Exact): Kantenobjekt mit Linien über dem Ergebnis", bool(ka) and n_lin > 100, f"{n_lin} Linien")
w.scale_spinbox.setValue(20)
pump(10)
e_ = w._netz_kanten
lines = np.asarray(e_.lines).reshape(-1, 3)
laenge = np.linalg.norm(np.asarray(e_.points)[lines[:, 1]] - np.asarray(e_.points)[lines[:, 2]], axis=1)
sol = np.asarray(w.solid_result_mesh.points)
check("Netzlinien folgen der Verformung (Punkte = Punkte des verformten Netzes)", np.allclose(np.asarray(e_.points), sol))
check("Netzlinien: nur Elementkanten (Länge höchstens eine Elementkante, keine Querlinien)", laenge.max() < 0.25 * diag,
      f"längste Linie {laenge.max():.2f} mm bei Diagonale {diag:.1f} mm, {len(laenge)} Linien")
w.scale_spinbox.setValue(1)
pump(10)
w.explode_btn.setChecked(True)
pump(10)
check("Netzlinien bei Explosion aus (kein falsch liegendes Netz)", not w.actors.get("netzkanten"))
w.explode_btn.setChecked(False)
w.edges_btn.setChecked(False)
pump(10)
check("Netzlinien aus: Objekt entfernt", not w.actors.get("netzkanten"))

check("Keine Auswahl „Mittelung“ mehr (Elementmittelung entfernt, Entscheid)",
      not hasattr(w, "mittelung_combo") and not hasattr(w, "_praezise_mittelung"))

# ------------------------------------------------------------------------------------------------ 4 Farbstufen
print("== 4 Farbstufen als Auswahlliste (U45)", flush=True)
cs = w.color_steps_spin
check("Farbstufen: nicht editierbare Auswahlliste mit „eigene Zahl …“", not cs.isEditable() and cs.itemText(cs.count() - 1) == "eigene Zahl …")
cs.setValue(7)
check("Eigene Zahl wird als Eintrag geführt, nur ein eigener Eintrag", cs.value() == 7 and cs.currentText() == "7"
      and sum(1 for i in range(cs.count()) if cs.itemText(i) == "7") == 1)
cs.setValue(10)
cs.setValue(0)
check("Zurück auf stufenlos / 10: Eintrag 7 entfernt", cs.value() == 0 and cs.findText("7") < 0 and cs.currentText() == "stufenlos")

# ------------------------------------------------------------------------------------------------ 5 Schritte
print("== 5 Schritte, Abspielen, Zwischenbilder, GIF (U44, U49, U52)", flush=True)
af = w.abspiel_fenster                         # ST1 (N95): Regler und Abspielsteuerung im Abspielfenster
check("Animation heißt bei mehreren Schritten „Animation“, Knöpfe Schritt zurück/vor sichtbar (im Abspielfenster)",
      w.anim_btn.text() == "Animation" and w.schritt_abspiel_btn.isVisibleTo(w.eval_tab)
      and w.schritt_zurueck_btn.isVisibleTo(af) and w.schritt_vor_btn.isVisibleTo(af)
      and w.schritt_tempo_combo.isVisibleTo(af) and w.zwischenbilder_check.isVisibleTo(af))
w.schritt_combo.setCurrentIndex(0)
pump(10)
QTest.mouseClick(w.schritt_vor_btn, Qt.LeftButton)
pump(10)
check("Schritt vor: Schritt 2", w.schritt_combo.currentIndex() == 1 and w._praezise_schritt == 2)
QTest.mouseClick(w.schritt_zurueck_btn, Qt.LeftButton)
pump(10)
check("Schritt zurück: Schritt 1, Knopf „zurück“ am Anfang gesperrt", w.schritt_combo.currentIndex() == 0 and not w.schritt_zurueck_btn.isEnabled())
w.schritt_combo.setCurrentIndex(n_schritte - 1)
pump(10)
check("Letzter Schritt: Knopf „vor“ gesperrt", not w.schritt_vor_btn.isEnabled())

w.schritt_combo.setCurrentIndex(0)
pump(10)
c = w._wg_erfassen()
check("Felder aller Schritte erfasst (gleiche Fläche in jedem Schritt)", c is not None and len(c["daten"]) == n_schritte,
      "" if c is None else f"{len(c['daten'])} Schritte, {c['daten'][0][0].shape[0]} Punkte")
vm1 = float(np.nanmax(c["daten"][0][0]))
vm2 = float(np.nanmax(c["daten"][1][0]))
w.schritt_combo.setCurrentIndex(0)
pump(5)
w1 = w._wg_beginn(c)
w._wg_bild(w1, {"art": "zwischen", "k": 1, "t": 0.5})
mitte = np.asarray(w1["spiel"].point_data[c["anz"]])
soll = 0.5 * (c["daten"][0][0] + c["daten"][1][0])
check("Zwischenbild t = 0,5 ist das Mittel der Felder beider Schritte (linear interpoliert)", np.allclose(mitte, soll))
check("Zwischenbild trägt den Hinweis „interpoliert“ im Bild", "interpoliert" in text_von("wiedergabe_text"))
check("Anzeigedaten bleiben beim Abspielen unberührt (Kopie im Mapper)", np.allclose(np.asarray(w.result_surface.point_data[c["anz"]]), c["daten"][0][0]))
w._wg_ende(w1, 1)
check("Abspielen beendet: Originaldaten zurück, Schritt 1 angezeigt", w.schritt_combo.currentIndex() == 0
      and w.actors["results"][0].mapper.GetInput() is not w1["spiel"])

from src.postprocessing import stellungen as ST                       # noqa: E402
folge_mit = ST.wiedergabefolge(None, 8, n=n_schritte)
folge_ohne = ST.wiedergabefolge(None, 0, n=n_schritte)
check("Bildfolge: mit Zwischenbildern (n−1)·8+1, ohne n", len(folge_mit) == (n_schritte - 1) * 8 + 1 and len(folge_ohne) == n_schritte)

w.schritt_tempo_combo.setCurrentIndex(3)                           # 4× (schnell, damit der Test kurz bleibt)
w.zwischenbilder_check.setChecked(True)
w.anim_btn.setChecked(True)
import time                                                          # noqa: E402
t_ = time.time()
folge = []
while w.schritt_abspiel_btn.isChecked() and time.time() - t_ < 60:
    app.processEvents()
    time.sleep(0.01)
    if not folge or folge[-1] != w.schritt_combo.currentIndex():
        folge.append(w.schritt_combo.currentIndex())
pump(10)
check("Knopf „Animation“ spielt die Schritte 1 … N, hält am letzten (Schritt N voll angezeigt)",
      folge == list(range(n_schritte)) and not w.anim_btn.isChecked() and w._praezise_schritt is None
      and w.schritt_combo.currentIndex() == n_schritte - 1, str(folge))
check("Nach dem Abspielen: Text „interpoliert“ weg", "wiedergabe_text" not in w.plotter.renderer.actors)

# GIF
gif = os.path.join(work, "schritte.gif")
w.schritt_combo.setCurrentIndex(0)
pump(10)
erg = w.gif_aufnehmen(gif, bild_fn=bild3d)
from PIL import Image                                                # noqa: E402
im = Image.open(gif)
check("GIF der Schritte: Datei mit allen Bildern (inkl. Zwischenbildern), Endlosschleife", erg == gif and im.n_frames >= n_schritte
      and im.n_frames == (n_schritte - 1) * 6 + 1, f"{im.n_frames} Bilder, {os.path.getsize(gif) / 1e6:.2f} MB")
check("GIF: Anzeige danach wieder im Ausgangsschritt", w.schritt_combo.currentIndex() == 0 and w._praezise_schritt == 1)
w.zwischenbilder_check.setChecked(False)
gif2 = os.path.join(work, "nur_schritte.gif")
w.gif_aufnehmen(gif2, bild_fn=bild3d)
check("GIF ohne Zwischenbilder: ein Bild je Schritt", Image.open(gif2).n_frames == n_schritte)
w.zwischenbilder_check.setChecked(True)
bilder, dauern = w._gif_animation(bild3d)
check("GIF der Verformungsanimation (einzelner Schritt): eine Schwingung", len(bilder) == 30 and len(dauern) == 30)
w.schritt_combo.setCurrentIndex(n_schritte - 1)
pump(10)

# ------------------------------------------------------------------------------------------------ 6 Karte, Ergebnisfenster
print("== 6 Ergebniskarte, großes Ergebnisfenster (U47, U44)", flush=True)
meld.clear()
k = w.ergebnis_karte_zeigen(12.3, "Hinweis eins" + chr(10) * 2 + "Hinweis zwei")
pump(5)
zeilen = [k.child(i).text() for i in range(3)]
# EA1: seit LB1 (N65) steht unter den 3 Zeilen die Zeile „Lagerkraft (alle Lager zusammen)“, dann die Hinweise
check("Ergebniskarte: Eintrag oben in der Ergebnisliste mit 3 Zeilen (Spannung, Sicherheit, Verschiebung/Zeit), Lagerkraft (N65) und Hinweisen, kein Meldungsfenster",
      k is not None and w.eval_model.item(0) is k and k.rowCount() == 5 and "Lagerkraft" in k.child(3).text() and "Von-Mises" in zeilen[0] and "Sicherheit" in zeilen[1]
      and "Verschiebung" in zeilen[2] and "12,3 s" in zeilen[2] and not meld, " | ".join(zeilen))
hw = k.child(4)
check("Karte: Hinweise als Unterpunkte, aufgeklappt", hw.rowCount() == 2 and "Hinweis zwei" in hw.child(1).text()
      and w.eval_tree.isExpanded(k.index()) and w.eval_tree.isExpanded(hw.index()))
k2 = w.ergebnis_karte_zeigen(5.0)
check("Karte: erneut gezeigt ersetzt den alten Eintrag", sum(1 for r in range(w.eval_model.rowCount())
      if str(w.eval_model.item(r).data()) == "ergebnis_karte") == 1 and k2.rowCount() == 4)
g = w.ergebnis_fenster_gross()
pump(5)
check("Ergebnisfenster groß: Text der Ergebnisliste, vergrößerbar", g.isVisible() and g.windowFlags() & Qt.WindowMaximizeButtonHint)
g.close()

# ------------------------------------------------------------------------------------------------ 7 nebeneinander
print("== 7 Voxel und Tet nebeneinander (U41), Kontaktergebnis (U36)", flush=True)
meld.clear()
v = w.on_nebeneinander()
check("Nebeneinander ohne Rapid-Ergebnis: klare Meldung statt Fenster", v is None and meld and "Rapid" in meld[-1][2], str(meld[-1:]))
from src.postprocessing.compare_window import NebeneinanderAnsicht   # noqa: E402
import pyvista as pv                                                  # noqa: E402
sp = w.result_surface.copy(deep=True)
sv = w.result_surface.copy(deep=True)
sv.point_data["Spannung Von-Mises (MPa)"] = np.asarray(sv.point_data["Spannung Von-Mises (MPa)"]) * 0.5
nb = NebeneinanderAnsicht(w, [("Rapid (Voxel)", sv), ("Exact (Tet10)", sp)])
nb.show()
pump(10)
vm_l, vm_r = [np.nanmax(m.point_data["Spannung Von-Mises (MPa)"]) for _, m in nb._flaechen]
check("Nebeneinander: zwei Ansichten, gemeinsame Skala über beide Ergebnisse, Kamera verbunden",
      nb.plotter.shape == (1, 2) and abs(nb.clim[1] - max(vm_l, vm_r)) < 1e-9 and nb.clim[0] <= 0.0 + 1e-9,
      f"Skala {nb.clim[0]:.3f} … {nb.clim[1]:.3f}")
nb.close()
nw = NebeneinanderAnsicht(w, [("Rapid (Voxel)", sv), ("Exact (Tet10)", sp)], bg_white=True)
nw.show()
pump(10)
farben = []
for bar in nw.plotter.scalar_bars.values():
    farben.append(tuple(round(c) for c in bar.GetTitleTextProperty().GetColor()) + tuple(round(c) for c in bar.GetLabelTextProperty().GetColor()))
check("Nebeneinander bei weißem Hintergrund: Legendentext schwarz (nicht weiß auf weiß)", farben and all(f == (0, 0, 0, 0, 0, 0) for f in farben), str(farben))
nw.close()
w.result_group_combo.setCurrentIndex(0)
meld.clear()
# UB1 (N98): den Knopf „Kontaktergebnis“ gibt es nicht mehr; die Kontaktgrößen stehen in der Ergebnisauswahl (Gruppe Kontakt)
hat_kontakt = any(w.result_group_combo.itemData(i) == "Kontakt" for i in range(w.result_group_combo.count()))
check("Kein Knopf „Kontaktergebnis“ mehr; Gruppe Kontakt in der Ergebnisauswahl (mit Kontakt im Modell)",
      not hasattr(w, "kontakt_ergebnis_btn") and not hasattr(w, "zeige_kontakt_ergebnis") and hat_kontakt)

print("ALLE TESTS BESTANDEN" if ok else "FEHLER")
sys.stdout.flush()
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if ok else 1)
