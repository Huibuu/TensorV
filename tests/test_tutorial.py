# testart: gpu
"""EL1: Einsteigertutorial (src/tutorial.py, Doku 53) über die echte GUI (offscreen).
Aufruf: venv\\Scripts\\python.exe tests\\test_tutorial.py [--ohne-gpu]

Teil A (ohne GPU): Erststart-Flag und Wiederaufruf, Menü „Einführung anzeigen“, Reihenfolge der Schritte, Zurück, Abbruch (Esc),
Overlay schließt sich und stellt Reiter/Modus wieder her, Abdunklung (hell im Ziel, dunkel sonst), jeder Schritt hat sichtbare
Ziele, Reitertexte mit 3–5 Sätzen und dem Namen des wichtigsten Knopfes, Moduswechsel wird gezeigt, Vergleichsfenster.
Teil B (GPU, weil das Beispiel das Voxelnetz erzeugt und die Fenster mit Warp-Kernen erkennen): Beispiel Kragbalken wird
geladen (Vorlage unverändert, nicht in „zuletzt geöffnet“), STL-Import-Fenster und Geometrie-Fenster werden erklärt.
Die Führung rechnet nie. Bilder aller Schritte: screenshots/ergebnisse/EL1_<Schritt>.png (nicht committen)."""
import hashlib
import os
import shutil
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
MIT_GPU = "--ohne-gpu" not in sys.argv


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings, Qt, QTimer                       # noqa: E402
from PySide6.QtTest import QTest                                       # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                 # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
# Die Plattform „offscreen“ findet unter Windows keine Schrift: Systemschrift laden, damit die Bilder der Schritte lesbar sind
from PySide6.QtGui import QFont, QFontDatabase                          # noqa: E402
_schrift = [f for f in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf") if os.path.exists(f)]
if _schrift:
    _fam = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(_schrift[0]))
    _sym = r"C:\Windows\Fonts\seguisym.ttf"
    _fam2 = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(_sym)) if os.path.exists(_sym) else []
    if _fam:
        _font = QFont(_fam[0], 9)
        _font.setFamilies(_fam + _fam2)
        app.setFont(_font)
import src.main as M                                                    # noqa: E402
import bf2_bruecke  # noqa: F401,E402 – BF2: Bedienfenster statt modaler Dialoge, Brücke für die Bedienung
import src.tutorial as T                                                # noqa: E402

work = tempfile.mkdtemp(prefix="fem_tutorial_")
_ini = QSettings(os.path.join(work, "einstellungen.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: print("MSG", a[1:3])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILDER, exist_ok=True)


def warte(ms=50):
    QTest.qWait(ms)
    app.processEvents()


def overlays():
    return [w for w in QApplication.topLevelWidgets() if w.objectName() == "TutorialOverlay" and w.isVisible()]


def bild(f):
    f.bild(os.path.join(BILDER, f"EL1_{f.aktueller.kennung}.png"))


def datei_hash(pfad):
    with open(pfad, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def vorlage_hashes():
    return {n: datei_hash(os.path.join(T.BEISPIEL_ORDNER, n)) for n in sorted(os.listdir(T.BEISPIEL_ORDNER))
            if os.path.isfile(os.path.join(T.BEISPIEL_ORDNER, n))} if os.path.isdir(T.BEISPIEL_ORDNER) else {}


vorlage_vorher = vorlage_hashes()
gesehen_schritte = set()
try:
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    warte(100)

    # ------------------------------------------------------------------ Erststart-Flag
    check("Erststart: Zustand leer = Einführung nicht gesehen", T.einfuehrung_gesehen(w) is False)
    check("Erststart: kein Eintrag in den Einstellungen", not _ini.contains(T.SCHLUESSEL_GESEHEN))
    check("Erststart: eingeplant", T.erststart_pruefen(w, verzoegerung_ms=10) is True)
    for _ in range(60):
        warte(50)
        if T.aktive_fuehrung(w) is not None:
            break
    f = T.aktive_fuehrung(w)
    check("Erststart: Einführung öffnet sich von selbst", f is not None and f.teil == "erststart" and len(overlays()) == 1)
    check("Erststart: 'gesehen' gespeichert (Einstellungen, nicht Projekt)", T.einfuehrung_gesehen(w) is True
          and str(_ini.value(T.SCHLUESSEL_GESEHEN)).lower() == "true" and not w.isWindowModified())
    check("Erststart: erstes Bild ist das Willkommen", f.aktueller.kennung == "willkommen" and f.index == 0)
    f.abbrechen()
    check("Wiederaufruf: nach dem ersten Mal kein Erststart mehr", T.erststart_pruefen(w, verzoegerung_ms=10) is False)
    warte(100)
    check("Wiederaufruf: nichts öffnet sich", T.aktive_fuehrung(w) is None and not overlays())

    # ------------------------------------------------------------------ Menü Einstellungen → Einführung anzeigen
    teile = [t for t, _ in T.TEILE]
    check("Menü: Eintrag 'Einführung anzeigen' im Menü Hilfe (EW1)",
          w.einfuehrung_menue.title() == "Einführung anzeigen" and w.einfuehrung_menue.menuAction() in w.hilfe_menu.actions()
          and w.einfuehrung_menue.menuAction() not in w.settings_menu.actions())
    check("Menü: Erststart, Reiter-Führung, Modus-Erklärung, Vergleich, CAD, Beispiel, Temperatur (TM7), Schnapphaken (RW1), Arbeitsweise und (EW1) vier Mitmach-Teile",
          teile == ["erststart", "reiter", "modus", "vergleich", "cad", "beispiel", "temperatur", "schnapphaken", "arbeitsweise",
                    "mitmachen", "mitmachen_1", "mitmachen_2", "mitmachen_3"]
          and [a.text() for a in w.einfuehrung_menue.actions()] == [n for _, n in T.TEILE])
    w.einfuehrung_aktionen["reiter"].trigger()
    warte(100)
    f = T.aktive_fuehrung(w)
    check("Menü: 'Reiter-Führung' startet genau diesen Teil (nach 'gesehen' erneut möglich)",
          f is not None and f.teil == "reiter" and f.index == 0 and f.aktueller.kennung == "reiter_geometrie")
    w.einfuehrung_aktionen["modus"].trigger()
    warte(50)
    f2 = T.aktive_fuehrung(w)
    check("Menü: neuer Teil ersetzt die laufende Führung", f2 is not f and f.ergebnis == "abgebrochen" and f2.teil == "modus"
          and len(overlays()) == 1)
    f2.abbrechen()

    # ------------------------------------------------------------------ Reihenfolge, Texte, Ziele (Erststart durchlaufen)
    w.set_reiter(2)
    w.set_modus("schnell")
    warte(50)
    f = T.starte(w, "erststart")
    reiter_kennungen = [f"reiter_{key}" for block in T.REITER_SCHILDER for (key, *_r) in block]
    soll = (["willkommen", "bedienung", "bedienung_reiter", "bedienung_modus", "bedienung_statusleiste"] + reiter_kennungen
            + ["modus_vergleich", "modus_wechsel", "modus_grenzen"]
            + ["cad_stl_aufruf", "cad_stl_start", "cad_stl_erkennung", "cad_stl_gebiete", "cad_stl_zusammen", "cad_stl_vorschlaege",
               "cad_stl_ende", "cad_geo_aufruf", "cad_geo_start", "cad_geo_auswahl", "cad_geo_ausfuehren", "cad_geo_ende"]
            + ["vergleich_aufruf", "vergleich_liste", "vergleich_art", "vergleich_diff", "vergleich_pfad", "vergleich_schnell_praezise"] + ["schluss"])
    check("Erststart enthält ALLE Teile: STL-Import, Geometrie anpassen (CAD bearbeiten) und Vergleich",
          [x.kennung for x in f.schritte] == soll
          and {x.kennung for t in ("modus", "vergleich", "cad", "reiter") for x in T.BAUER[t]()} <= {x.kennung for x in f.schritte},
          [x.kennung for x in f.schritte])
    ist, fehl_ziel, fehl_text, fehl_knopf, fehl_reiter, fehl_dunkel, fehl_tipp = [], [], [], [], [], [], []
    modi = {}
    n_schritte = len(f.schritte)

    def uebersprungen(k):
        """Ohne GPU entfällt das STL-Fenster (die Erkennung läuft mit Warp-Kernen); es kommt in Teil B dran."""
        return not MIT_GPU and f.schritte[k].kennung.startswith("cad_stl")
    for i in range(n_schritte):
        if uebersprungen(i):
            continue
        s = f.aktueller
        ist.append(s.kennung)
        warte(30)
        o = f.overlay
        if o is None or not o.isVisible() or o.size() != f.fenster.size():
            fehl_ziel.append(s.kennung + " (Overlay)")
        if s.ziele is not None and not o._ziele:
            fehl_ziel.append(s.kennung)
        if s.kennung.startswith("reiter_"):
            k = next(n for n, block in enumerate(T.REITER_SCHILDER) for (key, *_r) in block if f"reiter_{key}" == s.kennung)
            if w._reiter != k:
                fehl_reiter.append(s.kennung)
        if s.kennung.startswith(("reiter_", "bedienung", "modus_", "cad_", "vergleich_", "willkommen", "schluss")):
            n_w = len(s.text.split())
            if n_w > T.MAX_WOERTER or T.satzanzahl(s.text) > 3:
                fehl_text.append(f"{s.kennung}: {n_w} Wörter, {T.satzanzahl(s.text)} Sätze")
        if s.kennung.startswith("reiter_") and s.kennung not in {f"reiter_{blk[0][0]}" for blk in T.REITER_SCHILDER}:
            # jedes im Text genannte Knopf-Schild: alle Knöpfe im hellen Rahmen stehen (mit ihrem Namen) im Text
            import re
            from PySide6.QtWidgets import QToolButton
            for wdg in s.ziele(f):
                if isinstance(wdg, QToolButton) and wdg.text():
                    t = re.sub(r"[-\s]", "", wdg.text())            # Zeilenumbruch und Trennstrich im Knopftext ignorieren
                    if t not in re.sub(r"[-\s]", "", s.text):
                        fehl_knopf.append(f"{s.kennung}: '{t}'")
            if not o._haupt:
                fehl_knopf.append(s.kennung + " (ohne Hauptknopf-Rahmen)")
        modi[s.kennung] = w.modus
        # Abdunklung: im Ziel (fast) durchsichtig, außerhalb dunkel
        if o is not None and o._ziele:
            img = o.grab().toImage()
            r = o._ziele[0]
            innen = img.pixelColor(r.center()).alpha()
            fremd = None
            for px in range(10, img.width() - 10, 97):
                for py in range(img.height() - 10, 10, -61):
                    from PySide6.QtCore import QPoint
                    p = QPoint(px, py)
                    if all(not z.adjusted(-8, -8, 8, 8).contains(p) for z in o._ziele + o._haupt) \
                            and not o.karte.geometry().adjusted(-8, -8, 8, 8).contains(p):
                        fremd = p
                        break
                if fremd is not None:
                    break
            aussen = img.pixelColor(fremd).alpha() if fremd is not None else 255
            if not (innen <= 1 and aussen >= 150):
                fehl_dunkel.append(f"{s.kennung}: innen {innen}, außen {aussen}")
        bild(f)
        gesehen_schritte.add(s.kennung)
        nxt = i + 1
        while nxt < n_schritte and uebersprungen(nxt):
            nxt += 1
        if nxt < n_schritte:
            f.gehe_zu(nxt)
    soll_lauf = [k for k in soll if MIT_GPU or not k.startswith("cad_stl")]
    check("Reihenfolge im Lauf: Willkommen, Bedienung, 7 Reiter, 3 Modus, STL, Geometrie, Vergleich, Schluss", ist == soll_lauf,
          ist if ist != soll_lauf else f"{len(ist)} Schritte")
    check("Overlay: Fenster deckt das Hauptfenster, jedes Ziel hat eine sichtbare Fläche", not fehl_ziel, fehl_ziel)
    check("Reiter-Führung: der gezeigte Reiter passt zum Schritt (Geometrie → Bericht)", not fehl_reiter, fehl_reiter)
    check(f"Schilder der Einführung: höchstens {T.MAX_WOERTER} Wörter und 3 Sätze", not fehl_text, fehl_text)
    check("Schilder nennen alle Knöpfe im hellen Rahmen, der wichtigste ist orange umrandet", not fehl_knopf, fehl_knopf)
    check("Abdunklung: Ziel hell, Rest dunkel", not fehl_dunkel, fehl_dunkel)
    bed = {x.kennung: x for x in f.schritte}
    check("Bedienung auf einen Blick: Maus, Reiterwechsel, Kürzel und Statusleiste genannt",
          all(x in bed["bedienung"].text for x in ("Linksklick", "Mausrad"))
          and all(x in bed["bedienung_reiter"].text for x in ("Pfeiltasten", "F5"))
          and "Statusleiste" in bed["bedienung_statusleiste"].text and "gespeichert" in bed["bedienung_statusleiste"].text)
    import re
    texte_alle = [x.titel + " " + x.text + " " + x.tipp for x in T.alle_schritte()]
    kuerzel = sorted({m for t in texte_alle for m in re.findall(r"Strg\+\w+|Alt\+\w+|Umschalt\+\w+|F(?:[1-4]|[6-9]|1[0-2])|\(M\)|\(S\)|Esc", t)})
    check("Tastenkürzel stehen nicht im Tutorial (nur Pfeiltasten zum Reiterwechsel und F5 zum Rechnen)", not kuerzel, kuerzel)
    check("Moduswechsel wird ausdrücklich gezeigt: Rapid → Exact → Rapid",
          modi["modus_vergleich"] == "schnell" and modi["modus_wechsel"] == "praezise" and modi["modus_grenzen"] == "schnell",
          modi)
    check("Modus-Erklärung nennt Vor- und Nachteile, Zeiten, Grenzen; Rapid kann auch Kontakt",
          all(x in bed["modus_vergleich"].text for x in ("Rapid", "Exact", "Sekunden", "Minuten", "Beide können Kontakt"))
          and "NVIDIA" in bed["modus_grenzen"].text and "Faustregel" in bed["modus_grenzen"].text)
    f.gehe_zu(n_schritte - 1)
    check("Letzter Schritt heißt 'Fertig'", f.overlay.weiter_btn.text() == "Fertig")
    f.weiter()
    check("Ende: Ergebnis 'fertig', Overlay geschlossen", f.ergebnis == "fertig" and f.overlay is None and not overlays()
          and T.aktive_fuehrung(w) is None)
    check("Ende: Reiter und Modus wie vor der Führung", w._reiter == 2 and w.modus == "schnell",
          f"Reiter {w._reiter + 1}, Modus {w.modus}")

    # ------------------------------------------------------------------ Zurück, Pfeiltasten, Abbruch
    f = T.starte(w, "reiter")
    ids = [x.kennung for x in f.schritte]
    f.gehe_zu(ids.index("reiter_lasten"))
    k1 = f.aktueller.kennung
    QTest.keyClick(f.overlay, Qt.Key_Left)
    check("Zurück: Pfeil links geht einen Schritt zurück", f.aktueller.kennung == "reiter_werkstoffe_kontakte" and k1 == "reiter_lasten"
          and w._reiter == 1)
    QTest.keyClick(f.overlay, Qt.Key_Right)
    check("Weiter: Pfeil rechts", f.aktueller.kennung == "reiter_lasten" and w._reiter == 2)
    f.gehe_zu(0)
    check("Erster Schritt: 'Zurück' gesperrt", not f.overlay.zurueck_btn.isEnabled())
    w.set_modus("praezise")            # Modus während der Führung geändert: Esc stellt den Stand vor der Führung wieder her
    QTest.keyClick(f.overlay, Qt.Key_Escape)
    check("Abbruch: Esc beendet die Führung", f.ergebnis == "abgebrochen" and f.overlay is None and not overlays()
          and T.aktive_fuehrung(w) is None)
    check("Abbruch: Reiter und Modus wiederhergestellt (Stand vor der Führung)", w._reiter == 2 and w.modus == "schnell",
          f"Reiter {w._reiter + 1}, Modus {w.modus}")
    f = T.starte(w, "reiter")
    f.overlay.beenden_btn.click()
    check("Abbruch: Knopf 'Beenden'", f.ergebnis == "abgebrochen" and not overlays())
    f = T.starte(w, "modus")
    for _ in range(3):
        f.weiter()
    check("Teil 'Modus-Erklärung' endet nach drei Schritten", f.ergebnis == "fertig" and w.modus == "schnell")

    # Klicks während der Führung erreichen die Oberfläche nicht
    ausgeloest = []
    w.solve_band_btn.clicked.connect(lambda *_: ausgeloest.append(1))
    f = T.starte(w, "reiter")
    f.gehe_zu([x.kennung for x in f.schritte].index("reiter_rechnen_knopf"))
    warte(50)
    from PySide6.QtCore import QPoint
    pos = f.overlay._haupt[0].center()
    QTest.mouseClick(f.overlay, Qt.LeftButton, Qt.NoModifier, pos)
    warte(30)
    check("Overlay fängt Klicks ab (Rechnen-Knopf im Band löst nichts aus)", ausgeloest == [] and f.aktiv)
    f.abbrechen()

    # ------------------------------------------------------------------ Vergleichsfenster
    f = T.starte(w, "vergleich")
    n_v = len(f.schritte)
    fehl = []
    fenster_ok = True
    for i in range(n_v):
        s = f.aktueller
        warte(40)
        if not f.overlay._ziele:
            fehl.append(s.kennung)
        if s.kennung.startswith("vergleich_") and s.kennung not in ("vergleich_schnell_praezise", "vergleich_aufruf"):
            fenster_ok &= f.fenster.windowTitle() == "Ergebnisse vergleichen" and f.fenster is not w
        bild(f)
        gesehen_schritte.add(s.kennung)
        if i < n_v - 1:
            f.weiter()
    check("Vergleich: Liste, Ergebnisart/Skala, Differenzbild, Pfad/MinMax/Schnitt, Rapid↔Exact je mit Ziel", not fehl, fehl)
    check("Vergleich: Schritte im Vergleichsfenster, letzter im Hauptfenster", fenster_ok and f.fenster is w and n_v == 6)
    f.weiter()
    check("Vergleich: Fenster geschlossen, Modus zurück", not [x for x in QApplication.topLevelWidgets()
                                                              if x.isVisible() and x.windowTitle() == "Ergebnisse vergleichen"]
          and w.modus == "schnell")

    # ------------------------------------------------------------------ Bedienung und Arbeitsweise (Best Practices)
    w.set_reiter(2)
    w.set_modus("schnell")
    f = T.starte(w, "arbeitsweise")
    fehl, kennungen, ohne_tipp = [], [], []
    for i in range(len(f.schritte)):
        s = f.aktueller
        kennungen.append(s.kennung)
        warte(40)
        if not f.overlay._ziele:
            fehl.append(s.kennung)
        if not s.tipp:
            ohne_tipp.append(s.kennung)
        bild(f)
        gesehen_schritte.add(s.kennung)
        if i < len(f.schritte) - 1:
            f.weiter()
    check("Arbeitsweise: Bedienung, grob→fein, Modell, Warnungen, Konvergenz, Exact, Dokumentieren – je mit sichtbarem Ziel",
          kennungen == ["bedienung", "bedienung_reiter", "bedienung_modus", "bedienung_statusleiste", "arb_grob_fein", "arb_netz_schaetzung",
                        "arb_modell", "arb_lasten", "arb_warnungen", "arb_warnungen_grenzen", "arb_konvergenz", "arb_submodell", "arb_praezise",
                        "arb_vergleich_re", "arb_dokumentieren"] and not fehl, fehl or kennungen)
    check("Arbeitsweise: jeder Schritt hat einen Tipp", not ohne_tipp, ohne_tipp)
    f.weiter()
    check("Arbeitsweise: Ende stellt Reiter und Modus wieder her", w._reiter == 2 and w.modus == "schnell")

    # ------------------------------------------------------------------ alle Schritte: Titel und Text
    alle = T.alle_schritte()
    check("Alle Schritte haben Titel und Text (Beispiel: Text aus dem Projekt)",
          all(s.titel and (s.text or s.teil == "beispiel") for s in alle) and len({s.kennung for s in alle}) == len(alle),
          f"{len(alle)} verschiedene Schritte")

    # ------------------------------------------------------------------ HT1: neue Funktionen in Einführung und Hilfe
    nach = {s.kennung: s for s in alle}
    check("HT1 Einführung: Schilder zu Materialstudie und PowerPoint-Bericht, auch im Erststart",
          {"reiter_lasten_materialstudie", "reiter_bericht_pptx"} <= set(soll),
          [k for k in soll if "materialstudie" in k or "pptx" in k])
    check("HT1 Einführung: Lagerreaktionen, Referenzlauf, Zwischenschritte, Normalkraft (Summe) genannt",
          "Lagerreaktionen" in nach["reiter_ergebnisse_art"].text and "Referenzlauf" in nach["reiter_netz_exact"].text
          and "Zwischenschritten" in nach["reiter_rechnen_knopf"].text and "Normalkraft (Summe)" in nach["sh_ergebnis"].text)
    check("HT1 Einführung: PowerPoint auch in Arbeitsweise und Mitmachen",
          "PowerPoint" in nach["arb_dokumentieren"].text and "PowerPoint" in nach["mitmachen_bericht"].text)

    import re
    from PySide6.QtWidgets import QToolButton
    from src.ui import hilfe

    def seite_von(attr):
        return hilfe.seite_fuer_knopf(getattr(w, attr))
    soll_seiten = {"report_btn": "04_bericht.md", "report_edit_btn": "04_bericht.md", "pptx_btn": "04_bericht.md",
                   "export_step_btn": "04_bericht.md", "materialstudie_anlegen_btn": "05_materialstudie.md",
                   "lf_werkstoff_btn": "05_materialstudie.md", "solve_btn": "06_exact_rechnen.md",
                   "praezise_einst_btn": "06_exact_rechnen.md", "praezise_vorschau_btn": "06_exact_rechnen.md",
                   "point_inspector_btn": "13_ergebnisanzeige.md", "path_btn": "13_ergebnisanzeige.md",
                   "minmax_btn": "13_ergebnisanzeige.md", "support_btn": "11_randbedingungen.md"}
    ist_seiten = {a: seite_von(a) for a in soll_seiten}
    check("HT1 F1: Knöpfe öffnen die passende Seite", ist_seiten == soll_seiten,
          {a: s for a, s in ist_seiten.items() if s != soll_seiten[a]})
    vorhandene = {re.sub(r"[-\s]", "", b.text()) for b in w.findChildren(QToolButton)}
    if vorhandene & {"Animation", "Verformunganimieren"}:        # ein Knopf, je nach Ergebnis zwei Namen (ergebnis_ansicht)
        vorhandene |= {"Animation", "Verformunganimieren"}
    tot = [t for texte_ in hilfe.KNOPF_SEITEN.values() for t in texte_ if re.sub(r"[-\s]", "", t) not in vorhandene]
    check("HT1 F1: jeder zugeordnete Knopfname gibt es im Programm", not tot, tot)
    seiten = {s for _w, s in hilfe.THEMEN} | set(hilfe.KNOPF_SEITEN) | {"04_bericht.md", "05_materialstudie.md", "06_exact_rechnen.md"}
    kaputt = [s for s in seiten if not os.path.exists(os.path.join(hilfe.DOKU_ORDNER, s))]
    for s in ("03_bedienung.md", "04_bericht.md", "05_materialstudie.md", "06_exact_rechnen.md", "13_ergebnisanzeige.md"):
        with open(os.path.join(hilfe.DOKU_ORDNER, s), encoding="utf-8") as fh:
            kaputt += [f"{s} -> {z}" for z in re.findall(r"\]\(([\w.\-]+\.md)", fh.read())
                       if not os.path.exists(os.path.join(hilfe.DOKU_ORDNER, z))]
    check("HT1 Hilfe: alle Seiten und Verweise zwischen den Seiten existieren", not kaputt, kaputt)
    w.set_reiter(6)
    echt_widget_at = QApplication.widgetAt
    QApplication.widgetAt = staticmethod(lambda *a: None)          # Mauszeiger offscreen zufällig über einem Knopf
    check("HT1 F1: Reiter „Bericht“ öffnet die Berichtsseite", hilfe.seite_fuer(w) == "04_bericht.md", hilfe.seite_fuer(w))
    for s, wort in (("04_bericht.md", "PowerPoint"), ("05_materialstudie.md", "Materialstudie"), ("06_exact_rechnen.md", "Referenzlauf")):
        h = hilfe.hilfe_oeffnen(w, s)
        warte(150)
        check(f"HT1 Hilfefenster zeigt {s}", h.dlg.isVisible() and wort in h.browser.toPlainText(), h.titel.text())
        h.dlg.grab().save(os.path.join(BILDER, f"HT1_hilfe_{s[:-3]}.png"))
        h.dlg.close()
    for s in ("03_bedienung.md", "13_ergebnisanzeige.md"):
        h = hilfe.hilfe_oeffnen(w, s)
        warte(150)
        h.dlg.grab().save(os.path.join(BILDER, f"HT1_hilfe_{s[:-3]}.png"))
        h.dlg.close()
    QApplication.widgetAt = echt_widget_at
    h = hilfe.hilfe_oeffnen(w, "03_bedienung.md")
    doc, farben = h.browser.document(), set()
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            if it.fragment().charFormat().isAnchor():
                farben.add(it.fragment().charFormat().foreground().color().name())
            it += 1
        block = block.next()
    h.dlg.close()
    check("HT1 Hilfe: Verweise in lesbarer Farbe (dunkles Design)", farben == {hilfe.VERWEIS_DUNKEL}, farben)
    # keine Verweise auf Menüs, die es so nicht gibt (Systemprüfung und Fehlerbericht stehen im Menü Hilfe)
    falsch = []
    for rel, muster in (("startpruefung.py", "Einstellungen → Systemprüfung"), ("haengerwaechter.py", "Einstellungen → Fehlerbericht"),
                        ("preflight.py", "(Einstellungen → "), ("fenster/lagerfenster.py", "Lagerreaktionen im Bild")):
        with open(os.path.join(ROOT, "src", rel), encoding="utf-8") as fh:
            if muster in fh.read():
                falsch.append(f"{rel}: {muster}")
    check("HT1 Meldungen: keine Verweise auf nicht vorhandene Menüpunkte oder Auswahlfelder", not falsch, falsch)

    # HT1: die STL-Übung benutzt eine eigene, mitgelieferte Datei (aus der Lochplatte), nie ein fremdes Netz
    import subprocess
    rel = os.path.relpath(T.STL_UEBUNG, ROOT).replace(os.sep, "/")
    getrackt = subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=ROOT, capture_output=True).returncode == 0
    m_stl = {x.kennung: x for x in T.schritte_mitmachen("3")}.get("mitmachen_stl")
    check("HT1 STL-Übung: Datei liegt unter beispiele/lochplatte und ist Teil des Repositorys",
          rel == "beispiele/lochplatte/Lochplatte_STL.stl" and os.path.isfile(T.STL_UEBUNG) and getrackt, rel)
    check("HT1 STL-Übung: Mitmach-Schritt vorhanden und nennt genau diese Datei",
          m_stl is not None and os.path.normpath(T.STL_UEBUNG) in m_stl.aufgabe and "STL_Import" not in m_stl.aufgabe,
          m_stl.aufgabe if m_stl else None)

    # ------------------------------------------------------------------ Teil B: braucht die GPU (Voxelnetz, Erkennung)
    if MIT_GPU:
        from src.stl_import_dialog import StlImportDialog
        dlg = StlImportDialog(T.STL_UEBUNG, w)
        geladen = dlg.laden()
        typen = sorted(g["typ"] for k in dlg.koerper for g in k.gebiete) if geladen else []
        check("HT1 STL-Übung: Erkennung findet 6 Ebenen und 1 Zylinder, keine Restfläche",
              geladen and typen == ["CYLINDER"] + ["PLANE"] * 6, typen)
        dlg.resize(1300, 800)
        dlg.show()
        warte(300)
        dlg.grab().save(os.path.join(BILDER, "HT1_stl_uebung_fenster.png"))
        dlg.reject()
        from src.postprocessing.compare_window import CompareWindow     # noqa: F401
        recent_vorher = list(w._recent_projects())
        f = T.starte(w, "beispiel")
        n_b = len(f.schritte)
        texte = {}
        for i in range(n_b):
            s = f.aktueller
            if f.ergebnis is not None:
                break
            warte(60)
            texte[s.kennung] = f.overlay.text.text() if f.overlay is not None else ""
            if s.ziele is not None and f.overlay is not None and not f.overlay._ziele:
                check(f"Beispiel: Ziel von {s.kennung}", False)
            bild(f)
            gesehen_schritte.add(s.kennung)
            if i < n_b - 1:
                f.weiter()
        check("Beispiel: Kragbalken geladen (ein Bauteil, Lager und Kraft, Stahl)",
              len(w.cad_parts) == 1 and len(w.bcs) == 2 and abs(w.material["E"] - 210000.0) < 1e-6, f"{len(w.cad_parts)} Bauteil(e)")
        check("Beispiel: Texte nennen Werkstoff und Randbedingungen aus dem geladenen Projekt",
              "210000" in texte.get("beispiel_werkstoff", "") and "1000" in texte.get("beispiel_lasten", "")
              and "Fest" in texte.get("beispiel_lasten", ""), texte.get("beispiel_lasten", "")[:120])
        check("Beispiel: nicht in 'zuletzt geöffnet', Vorlage unverändert (Arbeitskopie)",
              list(w._recent_projects()) == recent_vorher and vorlage_hashes() == vorlage_vorher)
        f.weiter()
        check("Beispiel: Ende, keine Rechnung ausgelöst, Beispiel bleibt geladen", f.ergebnis == "fertig" and len(w.cad_parts) == 1
              and w.computed_results is None)

        # TM7: Teil „Temperatur“ am Beispiel Kühlkörper (WG1: mit Leistungsbaustein; Rapid + Exact gespeichert, Führung rechnet nie)
        f = T.starte(w, "temperatur")
        n_t = len(f.schritte)
        kennungen_t, fehl_t = [], []
        for i in range(n_t):
            s = f.aktueller
            if f.ergebnis is not None:
                break
            warte(80)
            kennungen_t.append(s.kennung)
            if s.ziele is not None and f.overlay is not None and not f.overlay._ziele:
                fehl_t.append(s.kennung)
            bild(f)
            gesehen_schritte.add(s.kennung)
            if i < n_t - 1:
                f.weiter()
        check("Temperatur: neun Schilder, jedes mit sichtbarem Ziel", n_t == 9 and not fehl_t, f"{kennungen_t} {fehl_t}")
        check("Temperatur: Beispiel Kühlkörper geladen (2 Bauteile, Wärme-Randbedingung, Quelle 10 W, Wärmekontakt)",
              len(w.cad_parts) == 2 and any(b.get("type") == "thermal" for b in w.bcs)
              and abs(sum(getattr(w, "part_quelle", {}).values()) - 10000.0) < 1e-6
              and any(c_.get("h_c") and c_.get("waerme", True) is not False for c_ in w.contacts),     # WG1: Kontakt „Ohne Abheben“ mit h_c
              f"{len(w.cad_parts)} Bauteile, Quellen {getattr(w, 'part_quelle', None)}")
        check("Temperatur: Vergleichsfenster zeigt zwei gespeicherte Rechnungen (Rapid, Exact)",
              T.beispiel_variante is not None and len([n_ for n_ in os.listdir(os.path.join(T.KK_ORDNER, "varianten"))
                                                       if os.path.exists(os.path.join(T.KK_ORDNER, "varianten", n_, "ergebnis.npz"))
                                                       or os.path.exists(os.path.join(T.KK_ORDNER, "varianten", n_, "aufbau.json"))]) == 2)
        check("Temperatur: Vorlage unverändert, keine Rechnung ausgelöst", w.computed_results is None)
        f.weiter()
        check("Temperatur: Ende", f.ergebnis == "fertig")

        # RW1 (BS1-Rest): Teil „Kontakt mit Reibung“ am Beispiel Schnapphaken (Führung rechnet nie)
        f = T.starte(w, "schnapphaken")
        n_s = len(f.schritte)
        kennungen_s, fehl_s, lang_s = [], [], []
        for i in range(n_s):
            s = f.aktueller
            if f.ergebnis is not None:
                break
            warte(80)
            kennungen_s.append(s.kennung)
            if s.ziele is not None and f.overlay is not None and not f.overlay._ziele:
                fehl_s.append(s.kennung)
            if len(str(s.text).split()) > 40:
                lang_s.append((s.kennung, len(str(s.text).split())))
            bild(f)
            gesehen_schritte.add(s.kennung)
            if i < n_s - 1:
                f.weiter()
        check("Schnapphaken: sechs Schilder, jedes mit sichtbarem Ziel, höchstens 40 Wörter", n_s == 6 and not fehl_s and not lang_s,
              f"{kennungen_s} {fehl_s} {lang_s}")
        check("Schnapphaken: Beispiel geladen (2 Bauteile, Kontakt mit Reibung μ 0,2), keine Rechnung ausgelöst",
              len(w.cad_parts) == 2 and any(c_.get("type") == "frictional" and abs(float(c_.get("mu", 0)) - 0.2) < 1e-9 for c_ in w.contacts) and w.computed_results is None,
              f"{len(w.cad_parts)} Bauteile, Kontakte {[(c_.get('type'), c_.get('mu')) for c_ in w.contacts]}")
        check("Schnapphaken: Text nennt Reibkraft durch Normalkraft = Reibwert und den gespeicherten Wert",
              any("Reibkraft geteilt durch Normalkraft" in str(s_.text) and "0,2" in str(s_.text) for s_ in f.schritte))
        f.weiter()
        check("Schnapphaken: Ende", f.ergebnis == "fertig")

        f = T.starte(w, "cad")
        fehl = []
        titel = []
        for i in range(len(f.schritte)):
            s = f.aktueller
            warte(60)
            titel.append(f.fenster.windowTitle())
            if not f.overlay._ziele:
                fehl.append(s.kennung)
            bild(f)
            gesehen_schritte.add(s.kennung)
            if i < len(f.schritte) - 1:
                f.weiter()
        check("CAD-Fenster: STL-Import- und Geometrie-Fenster je mit sichtbaren Zielen", not fehl, fehl)
        check("CAD-Fenster: erst 'Netz importieren', dann 'Geometrie anpassen'",
              titel[1].startswith("Netz importieren") and titel[-1] == "Geometrie anpassen" and len(f.schritte) == 12, titel[::5])
        f.weiter()
        check("CAD-Fenster: beide Fenster geschlossen", not [x for x in QApplication.topLevelWidgets()
                                                            if x.isVisible() and x.windowTitle() in ("Geometrie anpassen",)
                                                            or x.isVisible() and x.windowTitle().startswith("Netz importieren")])

    print(f"INFO Bilder: {len(gesehen_schritte)} Schritte in {BILDER}")
finally:
    shutil.rmtree(work, ignore_errors=True)
print("ALLE TESTS BESTANDEN" if ok else "TESTS FEHLGESCHLAGEN")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
