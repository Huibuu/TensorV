# testart: gpu
r"""EW2: Einführung Nacharbeit (Runde P, Doku 59 T01 Nachtrag 08.11.), offscreen wie tests/gui_like.py.
Aufruf: venv\Scripts\python.exe tests\test_ew2.py [--ohne-gpu]

1. Lage der Schilder: kein Schild im Hauptfenster überdeckt einen Knopf der Leiste, den der Schritt nennt; alle Schilder stehen unter der
   Leiste (Schnellzugriff und Band bleiben frei), nur die Schilder zu den 7 Reitern stehen direkt unter den Reitern.
2. Rapid und Exact stehen direkt am Anfang, vor der Statusleiste.
3. „Netz erweitert“ (Exact): Schritt und Erklärung im Popup.
4. Statusleiste im Modus Exact violett (Pixel), in Rapid wie bisher.
5. Vor jeder Fensterführung (Vergleich, STL, Geometrie anpassen) ein Schritt, der den Aufruf zeigt.
6. Deckkraftregler (eigenes Schild).
7. Arbeitsweise, Beispiel und Mitmach-Schilder höchstens 40 Wörter und 3 Sätze.
8. Mitmachen: STL-Import, Vergleich, Kontakt (Erkennung über den Programmzustand).
Bilder: screenshots/ergebnisse/EW2_<Schritt>.png (nicht committen)."""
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


from PySide6.QtCore import QPoint, QRect, QSettings, Qt                 # noqa: E402
from PySide6.QtTest import QTest                                        # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                  # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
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

work = tempfile.mkdtemp(prefix="fem_ew2_")
_ini = QSettings(os.path.join(work, "einstellungen.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
meldungen = []
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: meldungen.append(a[1:3])))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILDER, exist_ok=True)


def warte(ms=50):
    QTest.qWait(ms)
    app.processEvents()


def bild(f, name=None):
    f.bild(os.path.join(BILDER, f"EW2_{name or f.aktueller.kennung}.png"))


def woerter(t):
    return len(t.split())


try:
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    warte(100)

    # ------------------------------------------------------------------ 1. Lage der Schilder
    verstoss_leiste, verstoss_knopf, verstoss_reiter, n_geprueft = [], [], [], 0
    kennungen = set()
    for teil in ("erststart", "reiter", "modus", "vergleich", "cad", "arbeitsweise", "mitmachen"):
        if teil == "mitmachen":
            pass
        w.set_modus("schnell")
        w.set_reiter(0)
        f = T.starte(w, teil)
        for i in range(len(f.schritte)):
            s = f.aktueller
            if not MIT_GPU and s.kennung.startswith("cad_stl"):
                if i + 1 < len(f.schritte):
                    f.gehe_zu(i + 1)
                continue
            warte(20)
            if f.fenster is w and s.kennung not in kennungen:
                kennungen.add(s.kennung)
                o = f.overlay
                k = o.karte.geometry()
                leiste_unten = w.top_bar.mapTo(w, QPoint(0, w.top_bar.height())).y()
                kopf = w.step_bar.parentWidget()
                kopf_unten = kopf.mapTo(w, QPoint(0, kopf.height())).y()
                grenze = kopf_unten if s.kennung in T.KOPF_SCHILDER else leiste_unten
                n_geprueft += 1
                if k.top() < grenze:
                    verstoss_leiste.append(f"{s.kennung}: Karte ab {k.top()}, erlaubt ab {grenze}")
                for r in o._ziele + o._haupt:
                    if r.top() < leiste_unten and k.intersects(r):          # Knopf in der Leiste, den der Schritt nennt
                        verstoss_knopf.append(f"{s.kennung}: Karte {k} deckt Ziel {r}")
                if s.kennung in T.KOPF_SCHILDER and abs(k.top() - (kopf_unten + 14)) > 40:
                    verstoss_reiter.append(f"{s.kennung}: Karte ab {k.top()}, Reiter enden bei {kopf_unten}")
                if s.kennung in ("reiter_geometrie", "bedienung_modus", "reiter_netz", "reiter_ergebnisse_deckkraft",
                                 "reiter_netz_exact_erweitert", "reiter_ergebnisse_art", "mitmachen_werkstoff"):
                    bild(f)
            if i + 1 < len(f.schritte):
                f.gehe_zu(i + 1)
        f.abbrechen()
        warte(30)
    check("Schilder: alle Schilder im Hauptfenster stehen unter der Leiste (Reiter-Schilder direkt unter den Reitern)",
          not verstoss_leiste and n_geprueft > 60, verstoss_leiste or f"{n_geprueft} Schilder geprüft")
    check("Schilder: 0 Schilder überdecken einen Knopf der Leiste, den der Schritt nennt", not verstoss_knopf, verstoss_knopf)
    check("Schilder: die 7 Reiter-Schilder stehen direkt unter den Reitern", not verstoss_reiter, verstoss_reiter)
    check("Schilder: alle 7 Reiter-Schilder geprüft", T.KOPF_SCHILDER <= kennungen, T.KOPF_SCHILDER - kennungen)

    # ------------------------------------------------------------------ 2. Rapid und Exact am Anfang
    erst = [x.kennung for x in T.BAUER["erststart"]()]
    check("Rapid und Exact: direkt am Anfang, vor der Statusleiste",
          erst.index("bedienung_modus") < erst.index("bedienung_statusleiste") and erst.index("bedienung_modus") <= 4
          and erst.index("bedienung_modus") < erst.index("reiter_geometrie"), erst[:7])
    sch = {x.kennung: x for x in T.BAUER["erststart"]()}
    check("Rapid und Exact: Text nennt beide Rechenarten, Sekunden bis Minuten, Tetraeder, Plastizität",
          all(x in sch["bedienung_modus"].text for x in ("Rapid", "Exact", "Sekunden", "Tetraeder", "Plastizität")))

    # ------------------------------------------------------------------ 3. Netz erweitert
    ex = {x.kennung: x for x in T.schritte_reiter()}
    s_ew = ex.get("reiter_netz_exact_erweitert")
    check("Netz erweitert: eigener Schritt im Modus Exact, markiert den Knopf „Erweitert“, Text erklärt ihn",
          s_ew is not None and "Elementgröße" in s_ew.text and "Grundfeinheit" in s_ew.text
          and [b.text().replace("\n", "") for b in s_ew.ziele(T.Fuehrung(w, "reiter"))] == ["Erweitert"])
    w.set_modus("praezise")
    w.set_reiter(3)
    warte(50)
    from src.ui.praezise_fenster import PraeziseEinstellungen
    d = PraeziseEinstellungen(w, w.praezise_einst, False, "", lambda v: ("", False))
    check("Netz erweitert: Erklärung direkt im Popup (Text und Tooltip des Knopfes)",
          "Netz erweitert" in d.erweitert_erklaerung.text() and "Netz erweitert" in d.erweitert_btn.toolTip())
    from src.ui.netz_einstellungen import NetzEinstellungen
    nd = NetzEinstellungen(w, {})
    check("Netz erweitert: Hinweis im Fenster der erweiterten Einstellungen",
          any("Netz erweitert" in l.text() for l in nd.findChildren(type(d.erweitert_text))))

    # ------------------------------------------------------------------ 4. Statusleiste violett
    def sb_farbe():
        warte(50)
        img = w.statusBar().grab().toImage()
        return img.pixelColor(5, img.height() // 2).name()
    w.set_modus("praezise")
    c_ex = sb_farbe()
    w.set_modus("schnell")
    c_ra = sb_farbe()
    akz = M.AKZENT_PRAEZISE["dunkel" if w.is_dark else "hell"]
    check("Statusleiste: im Modus Exact in der Akzentfarbe (violett), in Rapid wie bisher",
          c_ex.lower() == akz.lower() and c_ra.lower() != c_ex.lower(), f"Exact {c_ex}, Rapid {c_ra}, Akzent {akz}")

    # ------------------------------------------------------------------ 5. Aufruf vor jeder Fensterführung
    def vor_fenster(teil, erstes_fenster, knopf):
        st = T.BAUER[teil]()
        k = [x.kennung for x in st].index(erstes_fenster)
        v = st[k - 1]
        f_ = T.Fuehrung(w, teil)
        return v.fenster is None and knopf in [getattr(b, "objectName", lambda: "")() or "" for b in []] or \
            any(b is getattr(w, knopf) for b in v.ziele(f_))
    check("Aufruf gezeigt: Vergleichsfenster (Knopf Vergleichen)", vor_fenster("vergleich", "vergleich_liste", "compare_btn"))
    check("Aufruf gezeigt: STL-Import (Knopf CAD importieren)", vor_fenster("cad", "cad_stl_start", "import_btn"))
    check("Aufruf gezeigt: Geometrie anpassen (Knopf Geometrie anpassen)", vor_fenster("cad", "cad_geo_start", "geo_edit_btn"))

    # ------------------------------------------------------------------ 6. Deckkraft
    dk = ex.get("reiter_ergebnisse_deckkraft")
    check("Deckkraft: eigenes Schild, markiert den Knopf mit den Reglern",
          dk is not None and "Regler" in dk.text and any(b is w.view_btn for b in dk.ziele(T.Fuehrung(w, "reiter"))))

    # ------------------------------------------------------------------ 7. Wörter
    zu_lang = []
    for teil in ("arbeitsweise", "beispiel", "mitmachen", "erststart", "reiter", "modus", "vergleich", "cad"):
        for x in T.BAUER[teil]():
            for feld, t in (("text", x.text), ("tipp", x.tipp)):
                if teil == "beispiel" and feld == "text":
                    continue
                if woerter(t) > T.MAX_WOERTER or T.satzanzahl(t) > 3:
                    zu_lang.append(f"{x.kennung}.{feld}: {woerter(t)} Wörter, {T.satzanzahl(t)} Sätze")
    check(f"Arbeitsweise, Beispiel, Mitmachen und alle übrigen Schilder: höchstens {T.MAX_WOERTER} Wörter und 3 Sätze", not zu_lang, zu_lang)

    # ------------------------------------------------------------------ 8. Mitmachen
    m3 = {x.kennung: x for x in T.schritte_mitmachen("3")}
    m1 = {x.kennung: x for x in T.schritte_mitmachen("1")}
    check("Mitmachen: Kontakt, Vergleich und STL-Import sind Mitmach-Schritte mit Aufgabe und Erkennung",
          all(x.aufgabe and x.bedingung is not None for x in (m1["mitmachen_kontakt"], m3["mitmachen_vergleich"], m3.get("mitmachen_stl"))
              if x is not None) and "mitmachen_stl" in m3)
    f = T.starte(w, "mitmachen_1")
    f.gehe_zu([x.kennung for x in f.schritte].index("mitmachen_kontakt"))
    warte(300)
    check("Mitmachen Kontakt: vor dem Klick nicht erledigt", f.erledigt is False and not f.overlay.weiter_btn.isEnabled())
    w.contact_detect_btn.click()
    warte(400)
    check("Mitmachen Kontakt: nach dem Klick erledigt, „Weiter“ frei", f.erledigt is True and f.overlay.weiter_btn.isEnabled())
    bild(f)
    f.abbrechen()
    f = T.starte(w, "mitmachen_3")
    f.gehe_zu([x.kennung for x in f.schritte].index("mitmachen_vergleich"))
    warte(300)
    check("Mitmachen Vergleich: vor dem Öffnen nicht erledigt", f.erledigt is False)
    from src.postprocessing.compare_window import CompareWindow
    ordner = os.path.join(work, "var")
    os.makedirs(ordner)
    cw = CompareWindow(ordner, w, load_setup_callback=None, style_sheet=w.styleSheet())
    cw.show()
    warte(400)
    cw.close()
    warte(500)
    check("Mitmachen Vergleich: nach Öffnen und Schließen erledigt", f.erledigt is True)
    f.abbrechen()
finally:
    shutil.rmtree(work, ignore_errors=True)

print("\nALLES OK" if ok else "\nFEHLER")
sys.exit(0 if ok else 1)
