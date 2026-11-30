# testart: cpu
"""
Benutzerfreundlichkeit UX1 (Doku 34 „UX1“, Doku 54 U60–U84): Umbenennung TensorV / Rapid / Exact, Prüfliste vor dem Rechnen,
Ergebnis-Zusammenfassung als Eintrag der Ergebnisliste statt Popup, Meldung „nicht konvergiert“ mit Ursache, Richtungshinweis und
Kraft/Verschiebung-Warnung im Lastdialog, Farbskala, Ansichts-Rückgängig, Glossar, Vorlagen auf der Startseite, Logo und Fenstersymbol.

Aufruf: venv\\Scripts\\python.exe tests\\test_ux1.py     (offscreen, keine Rechnung; kurz GPU für die Voxelisierung beim Laden)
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
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton                  # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                          # noqa: E402
from src.postprocessing import festigkeit_felder as FF                                        # noqa: E402

work = tempfile.mkdtemp(prefix="fem_ux1_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meld = []
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: (meld.append((_n, a[1], str(a[2])[:200])), QMessageBox.Yes)[1]))


def pump(n=8):
    for _ in range(n):
        app.processEvents()


w = M.MainWindow()
w.show()
pump()

print("== 1 Name, Modi, Logo", flush=True)
check("Fenstertitel „<Projekt> – TensorV“ (UI1: Projektname im Titel)", "– TensorV" in w.windowTitle(), w.windowTitle())
check("Modus-Knöpfe heißen Rapid und Exact", w.modus_schnell_btn.text() == "Rapid" and w.modus_praezise_btn.text() == "Exact",
      f"{w.modus_schnell_btn.text()} / {w.modus_praezise_btn.text()}")
check("Statusleiste Modus Rapid", "Rapid" in w.sb_modus.text(), w.sb_modus.text())
check("Logo und Symbol vorhanden", os.path.isfile(os.path.join(ROOT, "src", "data", "tensorv_logo.png"))
      and os.path.isfile(os.path.join(ROOT, "src", "data", "tensorv.ico")) and not w.windowIcon().isNull())
w.start_seite.aufbauen([])
pump()
logos = [lb for lb in w.start_seite.findChildren(QLabel) if lb.pixmap() is not None and not lb.pixmap().isNull()]
titel = [lb for lb in w.start_seite.findChildren(QLabel) if lb.text() == "TensorV"]
check("Startseite zeigt Logo und Namen TensorV", bool(logos) and bool(titel))
from src.ui.startseite import vorhandene_beispiele                                              # noqa: E402
check("Vorlagen: beispiele/<Fall>/beispiel.json erscheint als Kachel", any(n == "Kragbalken" for n, _, _ in vorhandene_beispiele()))

print("== 2 Dock, Knöpfe", flush=True)
check("Knopf „Ergebniskarte“ gibt es nicht mehr", not hasattr(w, "karte_btn"))
check("„Liste groß“ steht direkt bei den Ergebnissen im Dock", isinstance(w.ergebnis_gross_btn, QPushButton)
      and w.main_dock.isAncestorOf(w.ergebnis_gross_btn))
check("Direkter Knopf für erweiterte Netzeinstellungen im Band", hasattr(w, "praezise_erweitert_btn"))
g = w.screen().availableGeometry()
w.move(g.right() - 120, g.y() + 10)
pump()
w._im_bild_halten()
pump()
check("Fenster ragt nie aus dem Bild", g.contains(w.frameGeometry()), f"{w.frameGeometry()} in {g}")

print("== 3 Prüfliste", flush=True)
w.load_project_file(os.path.join(ROOT, "beispiele", "lochplatte", "Lochplatte.json"))
pump(20)
punkte = w._pruefpunkte()
check("Lochplatte (Lager und Last gesetzt): keine Fehler", not [p for p in punkte if p.stufe == "fehler"],
      [p.text[:50] for p in punkte])
alle = list(w.bcs)
w.bcs[:] = [b for b in alle if b.get("type") not in ("support", "displacement")]
fehler = [p for p in w._pruefpunkte() if p.stufe == "fehler"]
check("Ohne Lager: Fehler „Keine Lagerung“ mit Zeigen (Reiter Lasten & Lager)", len(fehler) == 1 and "Lagerung" in fehler[0].text
      and fehler[0].zeigen == 2)
w.bcs[:] = [b for b in alle if b.get("type") == "support"]
check("Ohne Last: Warnung „Keine Last“", any(p.stufe == "warnung" and "Keine Last" in p.text for p in w._pruefpunkte())
      or bool(w.gravity_checkbox.isChecked()))
w.bcs[:] = alle
from src.ui.pruefliste import PruefListe, Pruefpunkt                                            # noqa: E402
getan = []
dlg = PruefListe(w, [Pruefpunkt("warnung", "Test", 3, ("Beheben", lambda: getan.append(1))), Pruefpunkt("fehler", "Test2", 2)])
dlg.zeilen[0][2]["beheben"].click()
check("Prüfliste: „Beheben“ führt den Handgriff aus und markiert die Zeile", getan == [1] and "behoben" in dlg.zeilen[0][1].text())
check("Prüfliste: bei Fehlern ist „Trotzdem rechnen“ nicht Vorgabe", not dlg.rechnen_btn.isDefault())
dlg._anklicken(dlg.punkte[1])                        # UI3: Klick auf die Zeile (der Knopf „Zeigen“ entfällt)
check("Prüfliste: Klick auf die Zeile springt in den Reiter", dlg.aktion == "zeigen" and w._reiter == 2, f"{dlg.aktion}, Reiter {w._reiter}")
check("Rechnen im Offscreen-Test: Liste nur gemerkt, kein Popup", w.pruefliste_vor_rechnen() in (True,) and hasattr(w, "_letzte_pruefliste"))

print("== 4 Meldung nicht konvergiert", flush=True)
w.computed_results = {"relative_residual": 9.69e-9, "converged": False,
                      "contact": {"converged": False, "iterations": 30, "equilibrium": 0.12}}
kurz, lang = w.konvergenz_meldung()
check("Kontakt nicht konvergiert: benennt den Kontakt, nicht die Lagerung",
      "Kontakt" in kurz and "Lagerung" not in lang.split("Abhilfe")[0] and "9,7e-09" in lang, kurz)
w.computed_results = {"relative_residual": 3e-3, "converged": False}
kurz, lang = w.konvergenz_meldung()
check("Großer Restfehler: Gleichungslöser genannt, Lagerung als Ursache", "Gleichungslöser" in kurz and "Lagerung" in lang, kurz)
w.computed_results = None

print("== 5 Lastdialog", flush=True)
t0 = w._last_hinweis_text(0)
check("Kraft Normal: Hinweis nennt Richtung der Fläche und „Kraftkomponenten“ für Biegung (N64: umbenannt)",
      "senkrecht" in t0 and "Kraftkomponenten" in t0, t0)
check("Kraft Vektor: Hinweis auf den Pfeil", "Pfeil" in w._last_hinweis_text(1))
check("Achsentext", w._achsen_text([0, 0, -1.0]) == "−Z" and w._achsen_text([0.6, 0.8, 0]).startswith("("))
if w.bcs and w.selected_faces is not None:
    hashes = [b.get("hashes") for b in w.bcs if b.get("type") == "support"]
    w.selected_faces = [{"hash": h} for h in (hashes[0] if hashes else [])]
    w.bcs.append({"type": "displacement", "hashes": [f["hash"] for f in w.selected_faces], "display": "Verschiebung 5 mm"})
    check("Kraft auf Fläche mit Verschiebung: Warnung erkannt", bool(hashes) and bool(w._last_art_gemischt("force")))
    w.bcs.pop()
    w.selected_faces = []

print("== 6 Farbskala, Ansicht, Glossar", flush=True)
w.set_farbskala("viridis")
check("Farbskala viridis gilt für alle Felder, Sicherheit umgekehrt",
      FF.farbkarte("Spannung Von-Mises (MPa)") == "viridis" and FF.farbkarte(FF.SAFETY_NAME) == "viridis_r")
check("Farbskala wird in den Einstellungen gemerkt", _ini.value("farbskala") == "viridis")
w.set_farbskala("standard")
check("Standard: wieder bunt wie bisher", FF.farbkarte("Spannung Von-Mises (MPa)") == "turbo" and FF.farbkarte(FF.SAFETY_NAME) == "turbo_r")
check("N51: kein Schriftgrößenregler mehr (Einstellung ohne Wirkung entfernt)", not hasattr(w, "set_schrift_faktor"))

w._ansicht_merken()
kam0 = w._ansicht_zustand()["kamera"]
w.plotter.camera_position = [(300, 300, 300), (0, 0, 0), (0, 0, 1)]
w._ansicht_merken()
kam1 = w._ansicht_zustand()["kamera"]
w.ansicht_zurueck()
kam2 = w._ansicht_zustand()["kamera"]
check("Ansicht rückgängig: Kamera wie vorher", kam0 != kam1 and all(abs(a - b) < 1e-6 for x, y in zip(kam0, kam2) for a, b in zip(x, y)))
w.ansicht_wiederholen()
check("Ansicht wiederholen: Kamera wieder die neue", w._ansicht_zustand()["kamera"] == kam1)

from src.ui.glossar import GLOSSAR, glossar_ergaenzen                                          # noqa: E402
lb = QLabel("Lastfall 1", w)
glossar_ergaenzen(w)
check("Glossar: Tooltip an Elementen mit „Lastfall“", "Lastfall:" in lb.toolTip(), lb.toolTip()[:60])
n = glossar_ergaenzen(w)
check("Glossar: kein doppelter Zusatz beim zweiten Durchlauf", lb.toolTip().count("Lastfall:") == 1 and n == 0)
check("Glossar: alle sechs Begriffe", set(GLOSSAR) == {"Lastfall", "Lastschritt", "Inkrement", "Iteration", "Durchlauf", "Residuum"})

print("== 7 Ergebnisliste statt Popup", flush=True)
import numpy as np                                                                            # noqa: E402
w.computed_results = {"nodal_stress_vm": np.array([1.0, 25.0]), "displacements": np.zeros((2, 3)), "converged": True}
w._safety_summary = [{"re": 235.0, "sf": 9.0, "part": "Platte"}]
meld.clear()
k = w.ergebnis_karte_zeigen(5.2, "Innenradius 0,50 mm = 4,0 Voxel" + chr(10) * 2 + "Hinweis zwei")
pump()
check("Zusammenfassung ist Eintrag oben in der Ergebnisliste, kein Fenster", k is not None and w.eval_model.item(0) is k and not meld
      and "ausreichend sicher" in k.text() and k.rowCount() >= 4, k.text() if k is not None else "")
check("Zusammenfassung aufgeklappt", w.eval_tree.isExpanded(k.index()))
w.computed_results = None

print("\nGESAMT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
