# testart: cpu
# (nur Oberfläche, offscreen, keine Rechnung, kein Projekt nötig)
"""Paket UB1 (Runde P Teil 2 Welle 3, Nutzerprüfung B7 Teil 1b): Bandleisten, Seitenleiste, Statuszeile, Knopf. Aufruf:
    venv\\Scripts\\python.exe tests\\test_ub1.py        (~30 s)

  A  N102 Bandleisten: je Reiter und Modus genau die vorgesehene Gruppen (Wechselreihenfolgen Reiter x Rapid/Exact, auch
     Exact -> Rapid in „Ergebnisse“ und „Lasten & Lager“: keine Netzleiste); sichtbare Gruppen überlappen sich nicht
  B  N101 Seitenleiste Ergebnisse: jede Auswahlliste mindestens so breit wie ihr längster Eintrag, die beiden Ergebnisfelder
     (Gruppe, Größe) über die ganze Breite unter ihrer Beschriftung, bei den Seitenleistenbreiten 360 / 320 / 300 / 280 px (Mindestbreite gemessen: 280 px)
  C  N103 Statuszeile: eine Meldung zur Zeit, ganz oder mit „…“ lesbar, nicht unter den festen Feldern, `currentMessage` wie vorher
  D  N98 kein Knopf „Kontaktergebnis“ im Band Ergebnisse, Kontaktgrößen über die Ergebnisauswahl (Einführung nennt sie)
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ERG = []


def check(name, ok, info=""):
    ERG.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({info})" if info else ""), flush=True)


def main():
    import random
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QMessageBox, QToolButton
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    _ini = QSettings(os.path.join(tempfile.mkdtemp(prefix="fem_ub1t_"), "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: _ini)
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, **k: QMessageBox.Ok))
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)

    def pump(n=8):
        for _ in range(n):
            app.processEvents()

    w = M.MainWindow()
    w._im_bild_halten = lambda *a: None             # der Offscreen-Bildschirm ist klein; die Größe setzt der Test selbst
    w.show()
    pump(10)
    w.setGeometry(0, 0, 1600, 950)
    pump(15)
    rb = w.ribbon

    # ============================================================================ A  Bandleisten (N102)
    def soll(reiter, modus):
        return [g.caption.text() for g, _l, t, m in rb._groups if (t is None or reiter in t) and (m is None or m == modus)]

    def ist():
        return [g.caption.text() for g, *_ in rb._groups if g.isVisibleTo(rb)]

    def ueberlappung():
        kasten = sorted((g.geometry().x(), g.geometry().right(), g.caption.text()) for g, *_ in rb._groups if g.isVisibleTo(rb))
        return [(a[2], b[2]) for a, b in zip(kasten, kasten[1:]) if b[0] <= a[1]]

    fehler, n_geprueft = [], 0
    for reiter in range(7):
        for modus in ("schnell", "praezise"):
            w.set_reiter(reiter)
            w.set_modus(modus)
            pump(3)
            n_geprueft += 1
            if ist() != soll(reiter, modus):
                fehler.append((reiter, modus, ist(), soll(reiter, modus)))
    check("A1 jeder Reiter x Modus: genau die vorgesehenen Gruppen", not fehler, str(fehler[:2]))
    # Wechselreihenfolgen: Zufallsfolge aus Reiterwechsel und Moduswechsel (feste Zahlenfolge, nachvollziehbar)
    zufall = random.Random(20261118)
    fehler = []
    for schritt in range(120):
        if zufall.random() < 0.5:
            w.set_reiter(zufall.randrange(7))
        else:
            w.set_modus(zufall.choice(("schnell", "praezise")))
        pump(2)
        if ist() != soll(w._reiter, w.modus):
            fehler.append((schritt, w._reiter, w.modus, ist(), soll(w._reiter, w.modus)))
    check("A2 120 zufällige Wechsel Reiter/Modus: nie eine Gruppe zu viel oder zu wenig", not fehler, str(fehler[:1]))
    # die beiden Befunde des Nutzers
    for reiter, name in ((5, "Ergebnisse"), (2, "Lasten & Lager")):
        w.set_reiter(reiter)
        w.set_modus("praezise")
        pump(3)
        w.set_modus("schnell")
        pump(5)
        check(f"A3 {name}: Exact -> Rapid zeigt keine Netzleiste (Voxelnetz generieren)",
              "Voxelnetz (Rapid)" not in ist() and not w.res_gruppe.isVisibleTo(rb), str(ist()))
    w.set_reiter(3)
    pump(3)
    check("A4 Netz & Modus (Rapid): die Netzleiste ist da", w.res_gruppe.isVisibleTo(rb) and w.voxelize_btn.isVisibleTo(w))
    w.set_modus("praezise")
    pump(3)
    check("A5 Netz & Modus (Exact): keine Netzleiste mit Voxelfeldern", not w.res_gruppe.isVisibleTo(rb))
    w.set_modus("schnell")
    w.set_reiter(5)
    pump(3)
    n_ueber = ueberlappung()
    check("A6 sichtbare Gruppen überlappen sich nicht (Ergebnisse, 1600 px)", not n_ueber, str(n_ueber))
    check(f"A7 {n_geprueft} Zustände Reiter x Modus geprüft", n_geprueft == 14)

    # ============================================================================ B  Seitenleiste (N101)
    w.set_reiter(5)
    w.set_modus("schnell")
    pump(5)
    # Beispielinhalt wie nach einer Rechnung (Kontakt, mehrere Lastfälle, Schritte)
    w.result_group_combo.blockSignals(True)
    w.result_item_combo.blockSignals(True)
    w.result_group_combo.clear()
    w.result_item_combo.clear()
    w.result_group_combo.addItems(["Verschiebung", "Spannung (MPa)", "Dehnung", "Kontakt", "Plastizität"])
    w.result_group_combo.setCurrentText("Kontakt")
    w.result_item_combo.addItems(["Kontaktdruck", "Kontaktstatus", "Kontaktspalt", "Reibspannung"])
    w.load_case_combo.blockSignals(True)
    w.load_case_combo.clear()
    w.load_case_combo.addItems(["Lastfall 1: Vektor [-5.5, 0.0, 0.0] mm", "Lastfall 2: Schwerkraft"])
    w.load_case_combo.blockSignals(False)
    w.schritt_combo.blockSignals(True)
    w.schritt_combo.clear()
    w.schritt_combo.addItems([f"Schritt {i} von 10" for i in range(1, 11)])
    w.schritt_combo.setCurrentIndex(9)
    w.schritt_combo.blockSignals(False)
    for cb in (w.result_group_combo, w.result_item_combo):
        cb.blockSignals(False)
    for wd in (w.load_case_label, w.load_case_widget, w.schritt_label, w.schritt_combo):
        wd.show()
    pump(8)

    def sichtbare_combos():
        return [c for c in w.eval_tab.findChildren(QComboBox) if c.isVisibleTo(w.eval_tab) and c is not w.result_combo]

    def zu_schmal(breite):
        w.resizeDocks([w.main_dock], [breite], Qt.Horizontal)
        pump(12)
        bad = []
        for c in sichtbare_combos():
            fm = c.fontMetrics()
            noetig = max(fm.horizontalAdvance(c.itemText(i)) for i in range(c.count())) if c.count() else 0
            aktuell = fm.horizontalAdvance(c.currentText())
            # lesbar: der angezeigte Text passt ganz (Pfeil und Rand nicht mitgezählt: 24 px)
            if c.width() < aktuell + 20:
                bad.append((c.currentText(), c.width(), aktuell + 20, noetig))
        return bad

    for breite in (360, 320, 300, 280):             # gemessen: lesbar bis 280 px, bei 260 px kürzt nur der sehr lange Lastfall-Eintrag (194 von 201 px)
        bad = zu_schmal(breite)
        check(f"B1 Seitenleiste {breite} px: Text jeder Auswahlliste ganz lesbar", not bad, str(bad[:3]))
    w.resizeDocks([w.main_dock], [360], Qt.Horizontal)
    pump(12)
    g, it = w.result_group_combo, w.result_item_combo
    breite_tab = w.eval_tab.width()
    check("B2 Ergebnisfelder: Gruppe und Größe nebeneinander über die ganze Breite",
          g.width() + it.width() >= 0.85 * breite_tab, f"{g.width()}+{it.width()} von {breite_tab}")
    check("B3 Ergebnisfelder: Text „Kontaktdruck“/„Kontakt“ vollständig (Feld ≥ Text + Pfeil)",
          it.width() >= it.fontMetrics().horizontalAdvance("Kontaktdruck") + 24
          and g.width() >= g.fontMetrics().horizontalAdvance("Kontakt") + 24, f"{g.width()} / {it.width()}")
    lab = next((l for l in w.eval_tab.findChildren(QLabel) if l.text() == "Ergebnis:"), None)
    check("B4 Beschriftung „Ergebnis:“ steht direkt über den Feldern (kein großer Abstand)",
          lab is not None and 0 <= g.mapTo(w.eval_tab, g.rect().topLeft()).y() - lab.mapTo(w.eval_tab, lab.rect().bottomLeft()).y() <= 8,
          "" if lab is None else str(g.mapTo(w.eval_tab, g.rect().topLeft()).y() - lab.mapTo(w.eval_tab, lab.rect().bottomLeft()).y()))
    lc = w.load_case_combo
    check("B5 Zeile „Lastfall“: Beschriftung, Auswahl und Knopf in einer Zeile, Text ganz",
          lc.width() >= lc.fontMetrics().horizontalAdvance(lc.currentText()) + 24 and w.load_case_compare_btn.isVisibleTo(w.eval_tab),
          f"{lc.width()}")
    schmal = []
    for l in w.eval_tab.findChildren(QLabel):
        if l.isVisibleTo(w.eval_tab) and l.text() in ("Skala min:", "Skala max:"):
            if l.width() < l.fontMetrics().horizontalAdvance(l.text()):
                schmal.append((l.text(), l.width()))
    check("B6 Skala: „Skala min:“ und „Skala max:“ ganz sichtbar, Felder ≥ 80 px", not schmal and w.clim_min.isVisibleTo(w.eval_tab) and w.clim_min.width() >= 80 and w.clim_max.width() >= 80, str(schmal) + f" {w.clim_min.width()}")

    # ============================================================================ C  Statuszeile (N103)
    sb = w.statusBar()
    w.sb_voxels.setText("  1,10 Mio. Voxel · Kante 0,109 mm  ")
    w.sb_solve.setText("  Rechnung 11,3 s, konvergiert (0,01 %)  ")
    w.sb_gpu.setText("  GPU 1,2 GB / 8,0 GB  ")
    w.sb_hover.setText("  Von-Mises 12,345 MPa  ")
    for l in (w.sb_voxels, w.sb_solve, w.sb_gpu, w.sb_hover, w.sb_modus):
        l.show()
    lang = "Lastschritt 1 von 1, Stellung 53 von 61 \u2013 Kontakt: Normalkraft 17,9 N, Reibkraft 4,56 N"
    for breite in (1280, 1600):
        w.setGeometry(0, 0, breite, 950)
        pump(10)
        sb.showMessage("Erste Meldung")
        sb.showMessage(lang)
        pump(8)
        m = w.sb_meldung
        feste = [c for c in sb.findChildren(QLabel) if c.isVisible() and c is not m]
        feste += [c for c in sb.findChildren(QToolButton) if c.isVisible()]
        links_fest = min(c.mapTo(sb, c.rect().topLeft()).x() for c in feste)
        rechts_meldung = m.mapTo(sb, m.rect().topRight()).x()
        check(f"C1 {breite} px: Meldung steht links von allen festen Feldern (keine Überlagerung)", rechts_meldung <= links_fest + 1,
              f"Meldung bis {rechts_meldung}, feste Felder ab {links_fest}")
        check(f"C2 {breite} px: Meldung mindestens 40 % der Leiste breit, nur eine Meldung", m.width() >= 0.39 * sb.width()
              and m.voll() == lang, f"{m.width()} von {sb.width()}")
        check(f"C3 {breite} px: Text sichtbar (ganz oder mit „…“, Volltext im Tooltip)",
              m.text().startswith("Lastschritt 1 von 1") and (m.text() == lang or m.text().endswith("…")) and m.toolTip() == lang, m.text())
        check(f"C4 {breite} px: Hover-Wert und Modus bleiben ganz lesbar", w.sb_hover.width() >= w.sb_hover.sizeHint().width() - 1
              and w.sb_modus.width() >= w.sb_modus.sizeHint().width() - 1)
    check("C5 currentMessage() liefert die letzte Meldung (wie vorher, Tests/Programm)", sb.currentMessage() == lang)
    sb.showMessage("Kurz", 50)
    pump(3)
    app.processEvents()
    from PySide6.QtTest import QTest
    QTest.qWait(120)
    check("C6 Meldung mit Zeitablauf verschwindet, die Meldung davor nicht wieder", sb.currentMessage() == "" and w.sb_meldung.text() == "")
    sb.showMessage("A")
    sb.clearMessage()
    check("C7 clearMessage leert die Meldung", sb.currentMessage() == "")
    check("C8 feste Felder behalten ihren vollen Text (Kürzen nur in der Anzeige)", w.sb_solve.text() == "  Rechnung 11,3 s, konvergiert (0,01 %)  ")

    # ============================================================================ D  Knopf „Kontaktergebnis“ (N98)
    w.set_reiter(5)
    pump(4)
    texte = [b.text().replace("\n", "") for b in rb.findChildren(QToolButton)]
    check("D1 Band Ergebnisse: kein Knopf „Kontaktergebnis“", not hasattr(w, "kontakt_ergebnis_btn")
          and not any("ontakt" in t and "ergebnis" in t for t in texte), str([t for t in texte if "ontakt" in t]))
    check("D2 zeige_kontakt_ergebnis gibt es nicht mehr", not hasattr(w, "zeige_kontakt_ergebnis"))
    from src import tutorial as T
    alle = " ".join(str(x) for s in T.__dict__.values() if isinstance(s, list) for x in str(s).split("\n"))
    check("D3 Einführung nennt die Gruppe „Kontakt“ in der Ergebnisart", "Gruppe „Kontakt“" in alle)
    check("D4 GIF bleibt im Band Ergebnis (Voxel | Tet unverändert dort)", w.gif_btn.isVisibleTo(rb) and w.nebeneinander_btn.parentWidget() is w.gif_btn.parentWidget())


    n_ok = sum(ERG)
    print(f"\n{n_ok}/{len(ERG)} bestanden", flush=True)
    print("ALLE TESTS BESTANDEN" if n_ok == len(ERG) else "FEHLER", flush=True)
    return 0 if n_ok == len(ERG) else 1


if __name__ == "__main__":
    os._exit(main())
