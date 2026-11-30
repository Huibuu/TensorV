# testart: gpu
"""LR1 (Runde P Teil 2, Welle 6): N170 / N65 – Lagerreaktionen im Ergebnisbild als fliegende Fenster (offscreen wie im Programm:
Hauptfenster, Rechnung über `on_solve` / `on_solve_praezise`, Auswahlfeld, Ziehen mit der Maus), Ergebnisliste, Bericht.
Aufruf: venv\\Scripts\\python.exe tests\\test_lr1.py [K|Z|B]
  K  Kragbalken (Rapid, 3 s): Fz 450 N im Fenster, Name statt Kennung, Umschalten, Ausblenden, Ziehen, Kamera, Lastfälle, Liste
  Z  Zahnrad S0 (Exact, ~45 s CPU): Mz Rad 20,0 Nm ± 2 %, Namen aus dem Modellbaum, Gelenk/Fernpunkt  (übersprungen ohne <Referenzordner>)
  B  Bericht: Bild der Fenster im Abschnitt „Lagerreaktionen“ (Wahl im Ergebnis-Dropdown, sonst alle Lager)"""
import os
import re
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

ERG = []
TEILE = [a.upper() for a in sys.argv[1:]] or ["K", "Z", "B"]
ZR = r"<Referenzordner>\GW2_Zahnradpaar"
if os.path.isdir(os.path.join(ZR, "alt_mit_Eingriffsstoerung")):   # EX4 (N175): altes Paar ZR_S0/ZR_S1 dort abgelegt
    ZR = os.path.join(ZR, "alt_mit_Eingriffsstoerung")
BILD = os.path.join(_ROOT, "screenshots", "ergebnisse")


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if str(info) else ""), flush=True)


def zahl(text):
    m = re.search(r"-?\d+(?:,\d+)?", str(text).replace("−", "-"))
    return float(m.group(0).replace(",", ".")) if m else float("nan")


def pump(app, n=10):
    for _ in range(n):
        app.processEvents()


def start():
    app = QApplication.instance() or QApplication(sys.argv)
    from PySide6.QtGui import QFont, QFontDatabase
    for f_ in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(f_):
            fam = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(f_))
            if fam:
                app.setFont(QFont(fam[0], 9))
            break
    for name in ("warning", "critical", "information"):
        setattr(QMessageBox, name, staticmethod(lambda *a, **k: None))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    return app


def kragbalken(app, kraft=450.0):
    """Balken 200×20×20, links fest, rechts Kraft −Fz; wie im Programm gerechnet (Rapid)."""
    import src.main as M
    from build123d import Box, Align, export_step
    from src.geometry.importer import face_to_polydata
    from src.fenster.hilfen import FORCE_TYPES
    step = os.path.join(tempfile.mkdtemp(prefix="fem_lr1_"), "balken.step")
    export_step(Box(200, 20, 20, align=(Align.MIN,) * 3), step)
    w = M.MainWindow()
    w.on_import_cad(step)

    def flaeche(achse, wert):
        return next(f for f in w.cad_parts[0]["shape"].faces() if "PLANE" in str(f.geom_type).upper()
                    and abs(getattr(f.center(), "XYZ"[achse]) - wert) < 1e-6)

    def eintrag(f):
        return {"face": f, "hash": M.face_hash(f), "mesh": face_to_polydata(f), "part_idx": 0}

    w._apply_bc_to_selection("support", "Fest (XYZ gesperrt)", "", "Fest (XYZ gesperrt)", override_faces=[eintrag(flaeche(0, 0.0))])
    w._apply_bc_to_selection("force", FORCE_TYPES[1], [0.0, 0.0, -kraft], "", override_faces=[eintrag(flaeche(0, 200.0))])
    pump(app)
    return w


def lager_gruppe(w, groesse=0):
    """Wie der Anwender: im Ergebnis-Dropdown die Gruppe „Lagerreaktionen“ wählen, im Größenfeld `groesse` (0 = Alle Lager)."""
    gc = w.result_group_combo
    gc.setCurrentIndex(gc.findData("Lagerreaktionen"))
    w.result_item_combo.setCurrentIndex(groesse)
    pump(QApplication.instance(), 5)


def lager_eintraege(w):
    return [(w.result_item_combo.itemText(i), w.result_item_combo.itemData(i)) for i in range(w.result_item_combo.count())]


def fenster_texte(w):
    return {k: (f.titel.text(), f.werte.text(), f.bezug.text()) for k, f in w._lager_fenster.items() if f.isVisibleTo(w.plotter.interactor)}


def ohne_html(t):
    return re.sub(r"<[^>]+>", " ", t).replace("&nbsp;", " ")


def liste_zeilen(w):
    out = []

    def rek(it, t):
        out.append(("  " * t) + it.text())
        for r in range(it.rowCount()):
            rek(it.child(r), t + 1)
    for r in range(w.eval_model.rowCount()):
        rek(w.eval_model.item(r), 0)
    return out


# ------------------------------------------------------------------------------------------------------------- K
def teil_k():
    app = start()
    w = kragbalken(app)
    w.show()
    pump(app, 20)
    t = time.perf_counter()
    w.on_solve()
    pump(app, 30)
    print(f"Rechnung Kragbalken (Rapid): {time.perf_counter() - t:.1f} s", flush=True)
    w.set_reiter(5) if hasattr(w, "set_reiter") else None
    w.tabs.setCurrentIndex(1)
    pump(app, 20)
    cr = w.computed_results or {}
    recs = cr.get("support_reactions") or []
    check("K1 Rechnung liefert ein Lager mit Fz = 450 N", len(recs) == 1 and abs(recs[0]["force"][2] - 450.0) < 4.5,
          str([r["force"] for r in recs]))
    # ---- Auswahl im vorhandenen Ergebnis-Dropdown (kein eigenes Auswahlfeld)
    gruppen = [(w.result_group_combo.itemText(i), w.result_group_combo.itemData(i)) for i in range(w.result_group_combo.count())]
    farbe0 = w.result_combo.currentText()
    ft0 = fenster_texte(w)
    lager_gruppe(w, 0)
    items = lager_eintraege(w)
    check("K2 Ergebnis-Dropdown hat die Gruppe „Lagerreaktionen“ (neben Verschiebung, Spannung, …), kein eigenes Auswahlfeld; "
          "im Größenfeld: Alle Lager und je Lager ein Eintrag",
          any(t == "Lagerreaktionen" for t, _ in gruppen) and len(gruppen) >= 3 and not hasattr(w, "lager_combo")
          and len(items) == 2 and items[0][0] == "Alle Lager", f"{gruppen} / {items}")
    check("K3 Anzeigename wie im Modellbaum (Lager [Fest (XYZ gesperrt)]), nie die Kennung bc_…",
          items[1][0] == "Lager [Fest (XYZ gesperrt)]" and not any("bc_" in n for n, _ in items), items[1][0])
    check("K3b Farbdarstellung bleibt beim Wählen der Gruppe unverändert; vorher (andere Gruppe) keine Fenster",
          w.result_combo.currentText() == farbe0 and len(ft0) == 0, f"{farbe0} → {w.result_combo.currentText()}, Fenster vorher {len(ft0)}")
    # ---- Fenster
    ft = fenster_texte(w)
    check("K4 Gruppe „Lagerreaktionen“, Größe „Alle Lager“: ein Fenster am Lager", len(ft) == 1, str(list(ft)))
    titel, werte, bezug = next(iter(ft.values())) if ft else ("", "", "")
    z = ohne_html(werte)
    check("K5 Fenster: Titel = Anzeigename", titel == "Lager [Fest (XYZ gesperrt)]", titel)
    check("K6 Fenster nennt Fx, Fy, Fz, Mx, My, Mz", all(g in z for g in ("Fx", "Fy", "Fz", "Mx", "My", "Mz")), z)
    mfz = re.search(r"Fz\s+(-?[\d,]+)\s*N", z.replace("−", "-"))
    check("K7 Fenster: Fz = 450 N (3 gültige Stellen, Einheit N)", mfz is not None and abs(zahl(mfz.group(1)) - 450.0) <= 4.5, z)
    check("K8 Fenster: Momente in Nm", "Nm" in z, z)
    mmy = re.search(r"My\s+(-?[\d,]+)\s*Nm", z.replace("−", "-"))
    check("K9 Fenster: My = F·L = 450 N · 0,2 m = 90 Nm (um den Flächenschwerpunkt, ±2 %)",
          mmy is not None and abs(abs(zahl(mmy.group(1))) / 90.0 - 1.0) <= 0.02, z)
    check("K10 Bezugspunkt genannt (Flächenschwerpunkt mit Koordinaten und mm)", "Flächenschwerpunkt" in bezug and "mm" in bezug, bezug)
    f0 = next(iter(w._lager_fenster.values()))
    check("K11 drei gültige Stellen (keine Zahl mit mehr als 3 Ziffern ohne Rundung: 450 statt 449,6)", "449" not in z and "450" in z, z)
    # ---- Linie und Bezugspunkt im Bild
    k0 = next(iter(w._lager_fenster))
    a0 = w._lager_anker_px(k0)
    check("K12 Bezugspunkt liegt im Bild; Linie vom Fenster zum Punkt vorhanden",
          a0 is not None and 0 <= a0.x() <= w.plotter.interactor.width() and len(w._lager_linien.eintraege) == 1
          and w._lager_linien.eintraege[0][0] is not None, str(a0))
    # ---- Kamera bewegt sich: Fenster folgt dem Bauteil
    pos0 = (f0.x(), f0.y())
    w.plotter.camera.azimuth = 40
    w.plotter.render()
    pump(app, 10)
    a1 = w._lager_anker_px(k0)
    pos1 = (f0.x(), f0.y())
    check("K13 Kamera gedreht: Bezugspunkt wandert im Bild, das Fenster geht mit",
          a1 is not None and (abs(a1.x() - a0.x()) > 1 or abs(a1.y() - a0.y()) > 1) and pos1 != pos0, f"{a0} → {a1}, Fenster {pos0} → {pos1}")
    # ---- Ziehen mit der Maus
    f0.raise_()
    start_p = f0.rect().center()
    QTest.mousePress(f0, Qt.LeftButton, Qt.NoModifier, start_p)
    QTest.mouseMove(f0, start_p + QPoint(-30, 25))
    QTest.mouseRelease(f0, Qt.LeftButton, Qt.NoModifier, start_p + QPoint(-30, 25))
    pump(app, 5)
    pos2 = (f0.x(), f0.y())
    check("K14 Fenster mit der Maus verschiebbar", pos2 != pos1 and abs((pos2[0] - pos1[0]) + 30) <= 2 and abs((pos2[1] - pos1[1]) - 25) <= 2,
          f"{pos1} → {pos2}")
    w.plotter.camera.azimuth = -25
    w.plotter.render()
    pump(app, 10)
    a2 = w._lager_anker_px(k0)
    rel = (f0.x() - a2.x(), f0.y() - a2.y())
    rel0 = (pos2[0] - a1.x(), pos2[1] - a1.y())
    check("K15 verschobenes Fenster behält seinen Abstand zum Bezugspunkt, wenn die Ansicht gedreht wird",
          abs(rel[0] - rel0[0]) <= 2 and abs(rel[1] - rel0[1]) <= 2, f"{rel0} → {rel}")
    # ---- ausblenden / Umschalten
    f0.zu.click()
    pump(app, 5)
    check("K16 Schließkreuz blendet das Fenster aus", len(fenster_texte(w)) == 0)
    w.result_item_combo.setCurrentIndex(0)
    w.result_item_combo.activated.emit(0)                # der Anwender wählt „Alle Lager“ noch einmal
    pump(app, 5)
    check("K17 „Alle Lager“ noch einmal wählen holt das Fenster zurück", len(fenster_texte(w)) == 1)
    w.result_group_combo.setCurrentIndex(0)              # andere Gruppe (Verschiebung)
    pump(app, 5)
    check("K18 andere Gruppe gewählt: keine Fenster; die Farbdarstellung folgt der Gruppe (Verschiebung)",
          len(fenster_texte(w)) == 0 and w.result_combo.currentText().startswith("Verschiebung"), w.result_combo.currentText())
    lager_gruppe(w, 1)
    check("K19 Größe „Lager […]“ zeigt genau dieses Lager", len(fenster_texte(w)) == 1)
    w.tabs.setCurrentIndex(0)
    pump(app, 5)
    check("K20 im Aufbau-Reiter (nicht Ergebnis) keine Fenster", len(fenster_texte(w)) == 0)
    w.tabs.setCurrentIndex(1)
    pump(app, 5)
    check("K21 zurück im Ergebnis-Reiter wieder sichtbar", len(fenster_texte(w)) == 1)
    # ---- Ergebnisliste
    zeilen = liste_zeilen(w)
    i_lr = next((i for i, z_ in enumerate(zeilen) if z_.strip() == "Lagerreaktionen"), None)
    block = zeilen[i_lr:i_lr + 12] if i_lr is not None else []
    check("K22 Ergebnisliste: Lager mit Anzeigename statt Kennung", any("Lager [Fest (XYZ gesperrt)]" in z_ for z_ in block)
          and not any("bc_" in z_ for z_ in zeilen), "\n".join(block))
    check("K23 Ergebnisliste: eine Größe je Zeile (Fx … Mz je eine Zeile)",
          all(sum(1 for z_ in block if z_.strip().startswith(g + " =")) == 1 for g in ("Fx", "Fy", "Fz", "Mx", "My", "Mz")), "\n".join(block))
    check("K24 Ergebnisliste: Bezugspunkt genannt", any("Bezugspunkt: Flächenschwerpunkt" in z_ for z_ in block))
    # ---- Verformung/Überhöhung: Bezugspunkt folgt der Verformung nicht am festen Lager (bleibt) und die Fenster überleben Neuzeichnen
    w.scale_spinbox.setValue(500)
    pump(app, 20)
    check("K25 Überhöhung geändert: Fenster bleibt, Bezugspunkt im Bild", len(fenster_texte(w)) == 1 and w._lager_anker_px(k0) is not None)
    # ---- neue Rechnung bei gewählter Gruppe: Gruppe und Fenster bleiben
    lager_gruppe(w, 0)
    w.on_solve()
    pump(app, 30)
    w.tabs.setCurrentIndex(1)
    pump(app, 20)
    check("K26 nach neuer Rechnung bleibt die Gruppe „Lagerreaktionen“ gewählt, das Fenster steht wieder am Lager",
          w.result_group_combo.currentData() == "Lagerreaktionen" and w.result_item_combo.currentData() == "__alle__"
          and len(fenster_texte(w)) == 1, f"{w.result_group_combo.currentData()} / {w.result_item_combo.currentData()} / {len(fenster_texte(w))}")
    # ---- Bild
    os.makedirs(BILD, exist_ok=True)
    w.resize(1500, 900)
    pump(app, 30)
    w.grab().save(os.path.join(BILD, "LR1_Kragbalken_nachher.png"))
    w.close()


# ------------------------------------------------------------------------------------------------------------- Z
def teil_z():
    from test_ex2 import kopie, exact
    pj = kopie(os.path.join(ZR, "ZR_S0", "ZR_S0.json"))
    if pj is None:
        print("SKIP Z: Projekt Zahnrad nicht vorhanden", flush=True)
        return
    w, f, dt, meld = exact(pj)
    check("Z1 Exact-Ergebnis vorhanden", bool(f), f"{dt:.1f} s")
    app = QApplication.instance()
    w.show()
    w.tabs.setCurrentIndex(1)
    pump(app, 30)
    recs = f.get("support_reactions") or []
    check("Z2 zwei Lager in der Rechnung (Ritzel Gelenk, Rad Fernpunkt)", len(recs) == 2, str([r.get("key") for r in recs]))
    ft0 = fenster_texte(w)
    lager_gruppe(w, 0)
    items = [t for t, _ in lager_eintraege(w)]
    check("Z3 Ergebnis-Dropdown: Gruppe „Lagerreaktionen“, Größen Alle Lager + 2 Lager – ohne Kennung bc_ (Exact)",
          len(items) == 3 and items[0] == "Alle Lager" and not any("bc_" in n for n in items), str(items))
    ft = fenster_texte(w)
    check("Z4 zwei Fenster bei „Alle Lager“ (Exact wie Rapid), vorher in der Farbgruppe keine", len(ft) == 2 and len(ft0) == 0, f"{len(ft)} / {len(ft0)}")
    rad = [(k, v) for k, v in ft.items() if str(k).startswith("bc_2_")]
    z = ohne_html(rad[0][1][1]).replace("−", "-") if rad else ""
    m = re.search(r"Mz\s+(-?[\d,]+)\s*Nm", z)
    check("Z5 Fenster Rad: |Mz| = 20,0 Nm (±2 %)", m is not None and abs(abs(zahl(m.group(1))) / 20.0 - 1.0) <= 0.02, z)
    mt = re.search(r"Fy\s+(-?[\d,]+)\s*N", z)
    check("Z6 Fenster Rad: |Fy| = F_t = 833 N (±2 %)", mt is not None and abs(abs(zahl(mt.group(1))) / 833.3 - 1.0) <= 0.02, z)
    check("Z7 Fenster nennen den Bezugspunkt (Gelenkpunkt bzw. Flächenschwerpunkt)",
          all(("Bezugspunkt:" in v[2]) for v in ft.values()), str([v[2] for v in ft.values()]))
    check("Z8 Namen im Fenster sind Anzeigenamen (Lager/Verschiebung […]), nicht die Kennung",
          all(("bc_" not in v[0]) and ("[" in v[0]) for v in ft.values()), str([v[0] for v in ft.values()]))
    # Umschalten je Lager
    lager_gruppe(w, 1)
    n1 = len(fenster_texte(w))
    lager_gruppe(w, 2)
    n2 = len(fenster_texte(w))
    check("Z9 Umschalten je Lager: jedes Mal genau ein Fenster", n1 == 1 and n2 == 1,
          f"{n1}, {n2}; Wahl {w._lager_auswahl()}, Fenster {list(w._lager_fenster)}, Reiter {w.tabs.currentIndex()}")
    os.makedirs(BILD, exist_ok=True)
    lager_gruppe(w, 0)
    w.resize(1500, 900)
    pump(app, 30)
    w.grab().save(os.path.join(BILD, "LR1_Zahnrad_nachher.png"))
    w.close()


# ------------------------------------------------------------------------------------------------------------- B
def teil_b():
    from src.postprocessing import bericht as B
    app = start()
    w = kragbalken(app)
    w.show()
    w.resize(1500, 900)
    pump(app, 20)
    w.on_solve()
    pump(app, 30)
    w.tabs.setCurrentIndex(1)
    pump(app, 20)
    lager_gruppe(w, 0)
    work = tempfile.mkdtemp(prefix="fem_lr1_b_")
    t = time.perf_counter()
    bi = B.bilder(w, os.path.join(work, "ein"), hot=[])
    print(f"Berichtsbilder (Fenster an): {time.perf_counter() - t:.1f} s", flush=True)
    check("B1 Gruppe „Lagerreaktionen“ gewählt: Berichtsbild „lager“ vorhanden", "lager" in bi and os.path.isfile(bi.get("lager", "")), ", ".join(sorted(bi)))
    daten = B.sammle(w)
    txt = B.html(daten, bi)
    i = txt.find("Lagerreaktionen und Kräftebilanz")
    j = txt.find("Lagerreaktionen am Bauteil")
    k = txt.find("Kräftebilanz:", i)
    check("B2 Abschnitt „Lagerreaktionen“ enthält das Bild der Fenster (Bild nach der Tabelle, vor der Kräftebilanz)",
          i >= 0 and i < j < k and "data:image/png" in txt[i:j], f"{i} < {j} < {k}")
    eintr = B._lager_eintraege(w, "Spannung Von-Mises (MPa)")
    check("B3 Bildeintrag: Name, sechs Werte, Bezugspunkt; Fz 450 N",
          len(eintr) == 1 and eintr[0][1].startswith("Lager [Fest (XYZ gesperrt)]") and "Fz = 450 N" in eintr[0][1]
          and "Bezugspunkt" in eintr[0][1], str(eintr[:1])[:200])
    from PySide6.QtGui import QImage
    if "lager" in bi:
        qi = QImage(bi["lager"])
        check("B4 Bild 2000 × 1250 px", (qi.width(), qi.height()) == (2000, 1250), f"{qi.width()} × {qi.height()}")
        os.makedirs(BILD, exist_ok=True)
        qi.save(os.path.join(BILD, "LR1_Bericht_Kragbalken.png"))
    for f_ in list(w._lager_fenster.values()):               # der Anwender schließt das Fenster mit dem Kreuz
        f_.zu.click()
    pump(app, 5)
    bi2 = B.bilder(w, os.path.join(work, "zu"), hot=[])
    txt2 = B.html(B.sammle(w), bi2)
    check("B5 alle Fenster geschlossen: kein Bild „lager“, kein Bild im Abschnitt", "lager" not in bi2 and "Lagerreaktionen am Bauteil" not in txt2, ", ".join(sorted(bi2)))
    w.result_group_combo.setCurrentIndex(0)                  # andere Gruppe: der Bericht zeigt alle Lager (Kapitel Lagerreaktionen)
    pump(app, 5)
    bi3 = B.bilder(w, os.path.join(work, "andere"), hot=[])
    check("B6 Gruppe nicht gewählt: Bericht enthält das Bild trotzdem (alle Lager)", "lager" in bi3, ", ".join(sorted(bi3)))
    w.close()


def main():
    if "B" in TEILE:
        teil_b()
    if "K" in TEILE:
        teil_k()
    if "Z" in TEILE:
        teil_z()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden", flush=True)
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(code)
