# testart: schwer
"""Ablauftest am Bildschirm wie ein Anwender (Paket WT1, Doku 57 § 3.2 T7; Anwenderwunsch: „Irgendein Test soll ein
Modell aufbauen, was anpassen, nochmals rechnen, wieder was anpassen, einmal im einen Modus, einmal im anderen, einmal in
beiden … mit Reibung, ohne … auf Herz und Nieren, am besten onscreen“).

Aufruf (sichtbares Fenster, die Klicks sind zu sehen):
    venv\\Scripts\\python.exe tests\\test_ablauf_anwender.py [--nur a,b,c,d,e,f | --voll] [--ohne-exact]
Ohne Angabe laufen a, c, d, f (≈ 2 min); --voll fügt b (Schnapphaken P18, ≈ 64 min) und e (Kleiderhaken, ≈ 19 min) hinzu.
In der Suite/pytest läuft dasselbe Skript offscreen (QT_QPA_PLATFORM=offscreen). Bilder: screenshots/ablauf/ (nicht committen),
Ergebnisbilder zusätzlich als screenshots/ergebnisse/WT1_<Abschnitt>.png.

Der Test bedient das Hauptfenster über Knöpfe, Felder und Mausklicks ins 3D-Bild (Hilfen in tests/ablauf/bedienung.py), keine
internen Setter. Nur die Dateidialoge des Betriebssystems liefern den Pfad, den der Anwender dort eintippen würde.

Abschnitte:
  a  Kragbalken: Lager, Kraft → Rapid → Kraft ändern → Rapid → Werkstoff ändern → Exact → Netz feiner → Exact → Rapid;
     Ergebnis je Schritt gegen die Handrechnung (Biegung + Schub, ±5 %), „veraltet“-Band je Schritt
  b  Schnapphaken P18 (Kopie aus <Referenzordner>): Kontakt ohne/mit Reibung, 1 und 4 Lastschritte, Rapid, Exact aus Rapid,
     Moduswechsel hin und her, Kontaktstatus/-druck, Explosion, Zwischenbilder
  c  Lastschritte (Beispiel UA9/RK1, auf einen Zugstab 40 × 10 × 10 mm umgerechnet): Schritt 1 Weg −0,05/0/0 mm, Schritt 2
     x/y/z frei + Kraft 2000/0/0 N; Rapid und Exact gegen F·L/(E·A)
  d  Speichern → Neu → Laden → weiterrechnen ohne Neuvernetzen
  e  Referenzfall kleiderhaken aus <Referenzordner> durch beide Modi (der zweite Fall, P18_Schnapphaken, läuft in Abschnitt b)
  f  Altprojekt Kleiderhaken: widersprüchlicher Wegwert wird beim Öffnen abgeglichen und gemeldet; Wert ändern wirkt auf die Rechnung
"""
import os
import sys
import shutil
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                                        # noqa: BLE001
    pass
import numpy as np                                                       # noqa: E402

from PySide6.QtCore import QPoint, QSettings, Qt                                 # noqa: E402
from PySide6.QtTest import QTest                                         # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QMessageBox, QPushButton   # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                     # noqa: E402
from ablauf import bedienung as B                                        # noqa: E402

ARGS = sys.argv[1:]
NUR = set(ARGS[ARGS.index("--nur") + 1].split(",")) if "--nur" in ARGS else (set("abcdef") if "--voll" in ARGS else set("acdf"))
OHNE_EXACT = "--ohne-exact" in ARGS
SICHTBAR = QApplication.platformName() != "offscreen"
BILDER = os.path.join(ROOT, "screenshots", "ablauf")
ERGEBNISBILDER = os.path.join(ROOT, "screenshots", "ergebnisse")
os.makedirs(BILDER, exist_ok=True)
os.makedirs(ERGEBNISBILDER, exist_ok=True)
REFERENZ = r"<Referenzordner>"

ok = True
BEFUNDE = []
ABLAEUFE = []


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    if not cond:
        BEFUNDE.append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def info(text):
    print("INFO " + text, flush=True)


def zeit(text, t0):
    """t0: Startzeit (time.time()) oder, wenn kleiner als 1e6, schon die Dauer in s."""
    d = t0 if t0 < 1e6 else time.time() - t0
    print(f"ZEIT {text}: {d:.1f} s", flush=True)


work = tempfile.mkdtemp(prefix="fem_ablauf_")
_ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
M.MainWindow._recent_settings = staticmethod(lambda: _ini)
# Sicherungsdatei des Nutzers (%LOCALAPPDATA%\TensorV\autosave.json) nicht anfassen: eigene Datei im Arbeitsordner des Tests
M.MainWindow._autosave_path = lambda self: os.path.join(work, "autosave.json")
B.installiere()


def snap(w, abschnitt, nr, name, ergebnis=False):
    """Fensterbild je Schritt; ergebnis=True legt es zusätzlich als Ergebnisbild des Abschnitts ab."""
    pfad = B.bild(w, os.path.join(BILDER, f"{abschnitt}_{nr:02d}_{name}.png"))
    if ergebnis:
        shutil.copyfile(pfad, os.path.join(ERGEBNISBILDER, f"WT1_{abschnitt}.png"))
    return pfad


def band(w):
    return bool(w.stale_band.isVisibleTo(w))


def neues_fenster():
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    B.verarbeite(5)
    return w


# ============================================================================================================ Hilfen: Bedienung
def importiere(w, pfad):
    B.datei_vorgeben(pfad)
    w.import_btn.click()
    B.verarbeite(5)
    return bool(w.cad_parts)


def waehle_flaeche(w, face, strg=False):
    """Fläche mit dem Mauszeiger wählen: Weltpunkt auf der Fläche → Bildpunkt → Mausklick ins 3D-Bild."""
    n0 = len(w.selected_faces)
    c = face.center()
    B.klick_punkt(w, (c.X, c.Y, c.Z), strg=strg)
    return len(w.selected_faces) != n0 or bool(w.selected_faces)


def lager_fest(w):
    B.dialog_bedienen(lambda d: None)                                    # Standard „Fest (XYZ gesperrt)“, OK
    w.support_btn.click()
    B.verarbeite(3)


def kraft_vektor(w, x, y, z):
    def fuellen(d):
        art = d.findChildren(QComboBox)[0]
        art.setCurrentIndex(1)                                           # „Kraft Vektor X,Y,Z (N)“
        B.verarbeite(2)
        vek = B.feld(d, "Vektor")
        for edit, t in zip(vek.findChildren(QLineEdit)[:3], (x, y, z)):
            B.tippe(edit, t)
    B.dialog_bedienen(fuellen)
    w.force_btn.click()
    B.verarbeite(3)


def baum_zeile(w, teil):
    """Zeile des Modellbaums, deren Schlüssel mit „bc_“ beginnt und deren Text `teil` enthält."""
    for r in range(w.setup_model.rowCount()):
        it = w.setup_model.item(r)
        if str(it.data()).startswith("bc_") and teil in it.text():
            return r
    return -1


def baum_klicken(w, zeile):
    idx = w.setup_model.index(zeile, 0)
    w.setup_tree.clearSelection()                       # sonst löst ein Klick auf die schon gewählte Zeile nichts aus
    w.setup_tree.setCurrentIndex(w.setup_model.index(-1, -1))
    B.verarbeite(2)
    w.setup_tree.scrollTo(idx)
    B.verarbeite(2)
    rect = w.setup_tree.visualRect(idx)
    if rect.isValid() and not rect.isEmpty():
        # TN1 (RG-10): offscreen ist die Zeile nur 54 px breit, ihre Mitte liegt auf dem Häkchen (Zeile aus-/einschalten): die Last
        # wurde abgeschaltet und die Rechnung hatte Last 0. Geklickt wird am rechten Ende der Zeile (Text), nie auf dem Häkchen.
        QTest.mouseClick(w.setup_tree.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(max(rect.left() + 1, rect.right() - 4), rect.center().y()))
    else:
        w.setup_tree.setCurrentIndex(idx)
    B.verarbeite(4)


def anwenden_klicken(w):
    """Knopf „Anwenden“ im Eigenschaftenfeld klicken (vorher die ersetzten Felder der letzten Auswahl wegräumen)."""
    from PySide6.QtCore import QEvent
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    B.verarbeite(2)
    knoepfe = [b for b in w.findChildren(QPushButton) if b.text() == "Anwenden" and b.isVisible()]
    if not knoepfe:
        return False
    knoepfe[-1].click()
    B.verarbeite(4)
    return True


def eigenschaft_kraft_aendern(w, x, y, z, teil="Kraft"):
    """Last (oder Wegvorgabe: teil = "Vektor") im Modellbaum anklicken, im Eigenschaftenfeld den Vektor ändern, „Anwenden“ klicken."""
    r = baum_zeile(w, teil)
    if r < 0:
        return False
    baum_klicken(w, r)
    vek = B.feld(w.prop_layout, "Vektor")
    for edit, t in zip(vek.findChildren(QLineEdit)[:3], (x, y, z)):
        B.tippe(edit, t)
    if not anwenden_klicken(w):
        return False
    B.verarbeite(4)
    return True


def werkstoff_aendern(w, e_modul, nu, name=None):
    def fuellen(d):
        B.tippe(B.feld(d, "E-Modul"), e_modul)
        B.tippe(B.feld(d, "Querkontraktion"), nu)
    B.dialog_bedienen(fuellen)
    w.material_btn.click()
    B.verarbeite(3)


def voxelzahl(w, n):
    B.tippe_spin(w.res_spinbox, str(n))


def rechnen(w, timeout=3600):
    """Knopf „Rechnen“. Exact läuft im Hintergrund: warten, bis die Rechnung fertig ist. Rückgabe: Dauer in s."""
    t0 = time.time()
    w.solve_btn.click()
    B.verarbeite(3)
    if not B.warte(lambda: not getattr(w, "_praezise_laeuft", False), timeout):
        info(f"Exact-Rechnung nach {timeout} s nicht fertig – „Rechnung abbrechen“ geklickt")
        for b in w.findChildren(QPushButton):
            if b.text() == "Rechnung abbrechen" and b.isVisible():
                b.click()
                break
        B.warte(lambda: not getattr(w, "_praezise_laeuft", False), 300)
    B.verarbeite(5)
    return time.time() - t0


def modus(w, name):
    QTest.mouseClick(w.modus_praezise_btn if name == "praezise" else w.modus_schnell_btn, Qt.LeftButton)
    B.verarbeite(5)


def exact_einstellung(w, feinheit=None, aus_rapid=None):
    """Knopf „Einstellungen“ im Reiter Netz & Modus (nur im Modus Exact), Werte setzen, OK klicken."""
    w.set_reiter(3)
    B.verarbeite(3)
    w.praezise_einst_btn.click()
    B.verarbeite(4)
    dlg = w._praezise_dialog
    if feinheit is not None:
        i = [dlg.feinheit.itemText(k) for k in range(dlg.feinheit.count())].index(feinheit)
        dlg.feinheit.setCurrentIndex(i)
    if aus_rapid is not None and dlg.aus_voxel.isEnabled():
        dlg.aus_voxel.setChecked(bool(aus_rapid))
    B.verarbeite(3)
    B.bild_dialog(dlg, os.path.join(BILDER, "dialog_exact_einstellungen.png"))
    B._ok_klicken(dlg)                                      # Knopf „Übernehmen“
    B.verarbeite(4)
    return dlg


# ============================================================================================================ Hilfen: Werte lesen
def rapid_felder(w):
    """(Knoten, Verschiebung, Von-Mises) des Rapid-Ergebnisses."""
    r = w.computed_results
    u = np.asarray(r["displacements"], float).reshape(-1, 3)
    pts = np.asarray(w.actors["voxel"][0].mapper.GetInput().points, float)
    return pts, u, np.asarray(r["nodal_stress_vm"], float)


def exact_felder(w):
    erg = w.praezise_ergebnis
    lf = erg.lastfall()
    pts = np.asarray(erg.netz.knoten, float)
    u = np.asarray(lf.felder["displacements"], float).reshape(-1, 3)
    return pts, u, np.asarray(lf.felder["nodal_stress_vm"], float)


def balken_werte(pts, u, vm, laenge, achse=0):
    """Durchbiegung am freien Ende (mittlere |u_z| der Endfläche) und größte Von-Mises-Spannung im Streifen x = 30 ± 1 mm."""
    x = pts[:, achse] - pts[:, achse].min()
    ende = x >= laenge - 1e-6 if (x >= laenge - 1e-6).any() else x >= x.max() - 1e-6
    delta = float(np.abs(u[ende, 2]).mean())
    streifen = np.abs(x - 30.0) <= 1.0
    return delta, float(vm[streifen].max())


def balken_soll(F, E, nu, L=100.0, b=10.0, h=10.0):
    """Handrechnung Kragbalken: Biegung F·L³/(3·E·I) + Schub F·L/(κ·G·A) (κ = 5/6), σ = M·(h/2)/I an der Stelle x = 30 mm
    (Streifen ±1 mm: Bezugsspannung an der Streifenmitte plus Zuwachs bis x = 29)."""
    I = b * h ** 3 / 12.0
    G = E / (2.0 * (1.0 + nu))
    delta = F * L ** 3 / (3.0 * E * I) + F * L / ((5.0 / 6.0) * G * b * h)
    sigma_streifen = F * (L - 29.0) * (h / 2.0) / I
    return delta, sigma_streifen


# ============================================================================================================ Abschnitt a
def abschnitt_a():
    from build123d import Box, export_step
    info("=== Abschnitt a: Kragbalken, Rapid und Exact im Wechsel ===")
    T0 = time.time()
    step = os.path.join(work, "kragbalken.step")
    export_step(Box(100, 10, 10), step)
    w = neues_fenster()
    L, F1, F2 = 100.0, 100.0, 150.0
    E_STAHL, E_ALU = 210000.0, 70000.0
    schritte = []

    check("a1 Start: Fenster zeigt Modus Rapid, Reiter 1, kein Veraltet-Band", w.modus == "schnell" and not band(w))
    snap(w, "a", 1, "start")
    # --- Modell aufbauen: CAD importieren (Knopf), Lager und Kraft mit dem Mauszeiger wählen
    check("a2 CAD importieren (Knopf, Dateidialog)", importiere(w, step))
    B.kamera(w, (-1, -0.6, 0.5))
    faces = w.cad_parts[0]["shape"].faces()
    f_lo = min(faces, key=lambda f: f.center().X)
    f_hi = max(faces, key=lambda f: f.center().X)
    snap(w, "a", 2, "importiert")
    w.set_reiter(2)
    B.verarbeite(3)
    check("a3 Lager: Fläche am festen Ende mit Mausklick gewählt", waehle_flaeche(w, f_lo) and len(w.selected_faces) == 1,
          f"{len(w.selected_faces)} gewählt")
    lager_fest(w)
    check("a3 Lager: Randbedingung angelegt (Knopf Lagerung, Dialog OK)", any(b["type"] == "support" for b in w.bcs))
    B.kamera(w, (1, -0.6, 0.5))
    check("a4 Kraft: Fläche am freien Ende mit Mausklick gewählt", waehle_flaeche(w, f_hi), f"{len(w.selected_faces)} gewählt")
    kraft_vektor(w, "0", "0", f"-{F1:g}")
    kr = [b for b in w.bcs if b["type"] == "force"]
    check("a4 Kraft: Vektor 0/0/−100 N angelegt", len(kr) == 1 and np.allclose(kr[0]["value"], [0, 0, -F1]),
          str([b.get("value") for b in kr]))
    snap(w, "a", 3, "lager_und_kraft")
    mat = dict(w.material)
    check("a4 Werkstoff Standard Stahl E = 210 000 MPa", abs(mat["E"] - E_STAHL) < 1, str(mat))

    # --- Rapid 1
    w.set_reiter(3)
    voxelzahl(w, 160)
    t = rechnen(w)
    zeit("a5 Rapid 1", t)
    check("a5 Rapid 1: Ergebnis da, kein Veraltet-Band", w.computed_results is not None and not band(w))
    d_soll, s_soll = balken_soll(F1, E_STAHL, mat["nu"])
    d, s = balken_werte(*rapid_felder(w), L)
    check("a5 Rapid 1: Durchbiegung gegen Handrechnung (±5 %)", abs(d / d_soll - 1) <= 0.05, f"{d:.4f} mm, Soll {d_soll:.4f} ({d / d_soll - 1:+.2%})")
    check("a5 Rapid 1: Von-Mises im Streifen x = 30 gegen Handrechnung (±5 %)", abs(s / s_soll - 1) <= 0.05,
          f"{s:.2f} MPa, Soll {s_soll:.2f} ({s / s_soll - 1:+.2%})")
    snap(w, "a", 4, "rapid1", ergebnis=True)
    schritte.append(("Rapid 1", d, d_soll))

    # --- Kraft ändern → Band, Rapid 2
    w.set_reiter(2)
    check("a6 Kraft ändern (Modellbaum → Eigenschaften → Anwenden)", eigenschaft_kraft_aendern(w, "0", "0", f"-{F2:g}"))
    check("a6 Kraft geändert: Veraltet-Band sichtbar, Ergebnis bleibt sichtbar", band(w) and w.computed_results is not None)
    snap(w, "a", 5, "kraft_geaendert_veraltet")
    t = rechnen(w)
    zeit("a7 Rapid 2", t)
    d_soll, s_soll = balken_soll(F2, E_STAHL, mat["nu"])
    d, s = balken_werte(*rapid_felder(w), L)
    check("a7 Rapid 2: Band weg", not band(w))
    check("a7 Rapid 2: Durchbiegung bei 150 N (±5 %)", abs(d / d_soll - 1) <= 0.05, f"{d:.4f} mm, Soll {d_soll:.4f} ({d / d_soll - 1:+.2%})")
    check("a7 Rapid 2: Von-Mises bei 150 N (±5 %)", abs(s / s_soll - 1) <= 0.05, f"{s:.2f} MPa, Soll {s_soll:.2f} ({s / s_soll - 1:+.2%})")
    snap(w, "a", 6, "rapid2")
    schritte.append(("Rapid 2", d, d_soll))

    # --- Werkstoff ändern (Aluminium) → Band
    w.set_reiter(1)
    werkstoff_aendern(w, "70000", "0,33")
    check("a8 Werkstoff Aluminium E = 70 000 übernommen", abs(w.material["E"] - E_ALU) < 1 and abs(w.material["nu"] - 0.33) < 1e-9,
          str(w.material))
    check("a8 Werkstoff geändert: Veraltet-Band sichtbar (Rapid)", band(w))
    snap(w, "a", 7, "werkstoff_veraltet")
    nu_alu = w.material["nu"]
    d_alu, s_alu = balken_soll(F2, E_ALU, nu_alu)

    if not OHNE_EXACT:
        # --- Exact 1
        modus(w, "praezise")
        check("a9 Modus Exact: Rapid-Veraltet-Band gilt nicht für Exact (noch kein Exact-Ergebnis)", w.modus == "praezise" and not band(w),
              f"Band {band(w)}")
        t = rechnen(w)
        zeit("a10 Exact 1", t)
        check("a10 Exact 1: Ergebnis da, kein Band", w.praezise_ergebnis is not None and not band(w))
        if w.praezise_ergebnis is not None:
            d, s = balken_werte(*exact_felder(w), L)
            check("a10 Exact 1 (Aluminium, 150 N): Durchbiegung (±5 %)", abs(d / d_alu - 1) <= 0.05, f"{d:.4f} mm, Soll {d_alu:.4f} ({d / d_alu - 1:+.2%})")
            check("a10 Exact 1: Von-Mises im Streifen (±5 %)", abs(s / s_alu - 1) <= 0.05, f"{s:.2f} MPa, Soll {s_alu:.2f} ({s / s_alu - 1:+.2%})")
            schritte.append(("Exact 1", d, d_alu))
        snap(w, "a", 8, "exact1", ergebnis=False)
        n1 = int(w.praezise_ergebnis.netz.knoten.shape[0]) if w.praezise_ergebnis is not None else 0

        # --- Netz feiner → Exact 2
        feinheiten = [w.praezise_einst.get("feinheit")]
        naechste = {"Grob": "Mittel", "Mittel": "Fein", "Fein": "Mittel"}.get(feinheiten[0], "Fein")
        exact_einstellung(w, feinheit=naechste)
        check("a11 Netz feiner (Einstellungen → Feinheit): übernommen", w.praezise_einst.get("feinheit") == naechste,
              f"{feinheiten[0]} → {w.praezise_einst.get('feinheit')}")
        check("a11 Exact-Einstellung geändert: Veraltet-Band sichtbar", band(w))
        snap(w, "a", 9, "netz_veraltet")
        t = rechnen(w)
        zeit("a12 Exact 2", t)
        check("a12 Exact 2: Band weg", not band(w) and w.praezise_ergebnis is not None)
        if w.praezise_ergebnis is not None:
            d, s = balken_werte(*exact_felder(w), L)
            n2 = int(w.praezise_ergebnis.netz.knoten.shape[0])
            check("a12 Exact 2: Netz tatsächlich feiner (mehr Knoten)", n2 > n1, f"{n1} → {n2} Knoten")
            check("a12 Exact 2: Durchbiegung (±5 %)", abs(d / d_alu - 1) <= 0.05, f"{d:.4f} mm, Soll {d_alu:.4f} ({d / d_alu - 1:+.2%})")
            check("a12 Exact 2: Von-Mises im Streifen (±5 %)", abs(s / s_alu - 1) <= 0.05, f"{s:.2f} MPa, Soll {s_alu:.2f} ({s / s_alu - 1:+.2%})")
            schritte.append(("Exact 2", d, d_alu))
        snap(w, "a", 10, "exact2", ergebnis=True)

        # --- zurück nach Rapid: das Rapid-Ergebnis stammt noch vom Stahl → veraltet, dann neu rechnen
        modus(w, "schnell")
        check("a13 Zurück nach Rapid: Rapid-Ergebnis da und frisch, kein Veraltet-Band (WK1: Exact hat vorher Rapid gerechnet; Entscheid)",
              w.modus == "schnell" and not band(w) and w.computed_results is not None, f"Band {band(w)}")
        # RR1: seit WK1 (N68, 88e012c) rechnet Exact bei „Verfeinern aus Rapid“ erst Rapid, wenn das Rapid-Ergebnis fehlt oder veraltet ist –
        # das Rapid-Ergebnis steht danach für den Aluminium-Balken frisch da
        d_r, s_r = balken_werte(*rapid_felder(w), L)
        check("a13b Zurück nach Rapid (WK1: Rapid-Vorlauf des Exact-Netzes): Rapid-Ergebnis gehört zum Aluminium-Balken (±5 %)",
              abs(d_r / d_alu - 1) <= 0.05 and not getattr(w, "_results_stale", True), f"{d_r:.4f} mm, Soll {d_alu:.4f} ({d_r / d_alu - 1:+.2%})")
        snap(w, "a", 11, "zurueck_rapid_veraltet")
    t = rechnen(w)
    zeit("a14 Rapid 3", t)
    check("a14 Rapid 3: Band weg", not band(w))
    d, s = balken_werte(*rapid_felder(w), L)
    check("a14 Rapid 3 (Aluminium, 150 N): Durchbiegung (±5 %)", abs(d / d_alu - 1) <= 0.05, f"{d:.4f} mm, Soll {d_alu:.4f} ({d / d_alu - 1:+.2%})")
    check("a14 Rapid 3: Von-Mises im Streifen (±5 %)", abs(s / s_alu - 1) <= 0.05, f"{s:.2f} MPa, Soll {s_alu:.2f} ({s / s_alu - 1:+.2%})")
    snap(w, "a", 12, "rapid3")
    schritte.append(("Rapid 3", d, d_alu))
    ABLAEUFE.append("a Kragbalken (" + ", ".join(f"{n} {d:.4f}/{s:.4f}" for n, d, s in schritte) + ")")
    zeit("Abschnitt a gesamt", T0)
    w.setWindowModified(False)
    w.close()


# ============================================================================================================ Referenzfälle
def kopie_referenz(name):
    """Arbeitskopie von <Referenzordner>\\<name> (Original bleibt unberührt); Rückgabe: Pfad der Projektdatei."""
    ziel = os.path.join(work, name)
    if not os.path.isdir(ziel):
        shutil.copytree(os.path.join(REFERENZ, name), ziel, ignore=shutil.ignore_patterns("varianten"))
    return os.path.join(ziel, name + ".json")


def projekt_oeffnen(w, pfad):
    """Knopf „Projekt öffnen“ (Dateidialog liefert den Pfad)."""
    B.datei_vorgeben(pfad)
    w.load_btn.click()
    B.verarbeite(8)
    return bool(w.cad_parts)


def kontakt_zeile(w):
    for r in range(w.setup_model.rowCount()):
        if str(w.setup_model.item(r).data()).startswith("contact_"):
            return r
    return -1


def kontakt_art(w, art):
    """Kontakt im Modellbaum anklicken, im Eigenschaftenfeld „Art“ wählen, „Anwenden“ klicken."""
    from src.fenster.hilfen import CONTACT_TYPE_LABELS
    r = kontakt_zeile(w)
    if r < 0:
        return False
    baum_klicken(w, r)
    combo = B.feld(w.prop_layout, "Art")
    combo.setCurrentIndex(combo.findText(CONTACT_TYPE_LABELS[art]))
    B.verarbeite(3)
    if not anwenden_klicken(w):
        return False
    B.verarbeite(4)
    return w.contacts[0]["type"] == art


def lastschritte_setzen(w, n):
    """Knopf „Lastschritte“: n gleichmäßige Schritte der Wegvorgabe (Knopf „+ Schritt“, „Gleichmäßig k/n“), Übernehmen.
    n = 1: „Alle auf Standard“."""
    def fuellen(d):
        if n <= 1:
            d.alle_btn.click()
            return
        while d.spalten() < n:
            d.plus_btn.click()
            B.verarbeite(2)
        zeile = next(i for i, (t, b, _) in enumerate(d._zeilen) if b.get("type") == "displacement")
        d.tabelle.setCurrentCell(zeile, 1)
        d.gleich_btn.click()
        B.verarbeite(2)
        B.bild_dialog(d, os.path.join(BILDER, f"dialog_lastschritte_{n}.png"))
    B.dialog_bedienen(fuellen)
    w.schritte_btn.click()
    B.verarbeite(4)
    return w.schrittzahl_modell()


def rapid_kennwerte(w):
    """Lagerreaktion an der Wurzel (R_x, R_z, |R|), Kontaktgrößen und Schrittzahl des Rapid-Ergebnisses."""
    r = w.computed_results
    sr = r.get("support_reactions") or []
    F = np.asarray(sr[0]["force"], float) if sr else np.full(3, np.nan)
    c = r.get("contact") or {}
    summ = (c.get("summary") or [{}])[0]
    return {"Rx": float(F[0]), "Rz": float(F[2]), "R": float(np.linalg.norm(F)), "Fn": float(summ.get("normal_force", np.nan)),
            "FR": float(summ.get("friction_force", np.nan)), "geschlossen": float(summ.get("closed_area", np.nan)),
            "schritte": len(r.get("schritte") or []) + 1, "konv": bool(r.get("converged", True)),
            "vm": float(np.nanmax(np.asarray(r["nodal_stress_vm"], float)))}


def exact_kennwerte(w):
    erg = w.praezise_ergebnis
    lf = erg.lastfall()
    sr = lf.felder.get("support_reactions") or []
    F = np.asarray(sr[0]["force"], float) if sr else np.full(3, np.nan)
    p = np.asarray(lf.felder.get("nodal_contact_pressure", []), float)
    return {"Rx": float(F[0]), "Rz": float(F[2]), "R": float(np.linalg.norm(F)),
            "pmax": float(np.nanmax(p)) if p.size else float("nan"),
            "knoten": int(erg.netz.knoten.shape[0]), "schritte": len(lf.schritte), "zeit": float(lf.zeit_s),
            "vm": float(np.nanmax(np.asarray(lf.felder["nodal_stress_vm"], float)))}


def ergebnis_zeigen(w, text):
    """Ergebnisreiter öffnen und die Ergebnisart (Auswahlfeld) wählen, soweit angeboten. Rückgabe: Eintrag gefunden."""
    w.set_reiter(5)
    B.verarbeite(4)
    i = w.result_combo.findText(text)
    if i < 0:
        return False
    w.result_combo.setCurrentIndex(i)
    B.verarbeite(5)
    return True


def zu_schritt(w, k, grenze=600):
    """Mit den Knöpfen „zurück“/„vor“ (eine Stellung je Klick) zum Lastschritt k (0-basiert) wandern. Rückgabe: Klicks oder −1."""
    n = 0
    while w.schritt_combo.currentIndex() != k and n < grenze:
        knopf = w.schritt_zurueck_btn if w.schritt_combo.currentIndex() > k else w.schritt_vor_btn
        if not knopf.isEnabled():
            return -1
        knopf.click()
        B.verarbeite(3)
        n += 1
    return n if w.schritt_combo.currentIndex() == k else -1


def bildbereich(w):
    b = np.asarray(w.plotter.bounds, float).reshape(3, 2)
    return float(np.ptp(b, axis=1).sum())


# ============================================================================================================ Abschnitt b
def abschnitt_b():
    info("=== Abschnitt b: Schnapphaken P18 (Kopie <Referenzordner>), Kontakt ohne/mit Reibung, Lastschritte, Rapid, Exact ===")
    T0 = time.time()
    from src.physics.contact import FRICTIONLESS, FRICTIONAL
    from src.ui.load_case_table import case_vector
    pfad = kopie_referenz("P18_Schnapphaken")
    w = neues_fenster()
    res_neu = ARGS[ARGS.index("--res") + 1] if "--res" in ARGS else None
    check("b1 Projekt öffnen (Knopf, Dateidialog): zwei Bauteile, Kontakt, Lager, Wegvorgabe", projekt_oeffnen(w, pfad)
          and len(w.cad_parts) == 2 and len(w.contacts) == 1 and any(b["type"] == "displacement" for b in w.bcs),
          f"{len(w.cad_parts)} Bauteile, {len(w.contacts)} Kontakt")
    weg = next(b for b in w.bcs if b["type"] == "displacement")
    check("b1 Wegvorgabe: Rechenwert −5/0/0 mm", np.allclose(case_vector(weg, 1), [-5.0, 0, 0]), f"{weg.get('display')} / {weg.get('value')}")
    check("b1 Kontakt im Projekt: Reibung μ = 0,2", w.contacts[0]["type"] == FRICTIONAL and abs(w.contacts[0]["mu"] - 0.2) < 1e-9,
          str(w.contacts[0].get("type")))
    check("b1 Modus Rapid, kein Veraltet-Band nach dem Öffnen", w.modus == "schnell" and not band(w))
    snap(w, "b", 1, "projekt_geoeffnet")
    if res_neu:
        w.set_reiter(3)
        voxelzahl(w, res_neu)
    info(f"Projekt: Voxelzahl {w.res_spinbox.value()}, Exact-Einstellungen {w.praezise_einst}, Exact-Ergebnis im Projekt: "
         f"{w.praezise_ergebnis is not None}")

    # ---- Kontakt ohne Reibung, 1 Schritt, Weg −5 mm wie im Projekt: der Haken rastet ein, der Kontakt ist am Ende offen
    w.set_reiter(1)
    check("b2 Kontakt auf „reibungsfrei“ (Modellbaum → Eigenschaften → Anwenden)", kontakt_art(w, FRICTIONLESS))
    check("b2 Lastschritte: 1 Schritt (Alle auf Standard)", lastschritte_setzen(w, 1) == 1)
    snap(w, "b", 2, "kontakt_reibungsfrei")
    t = rechnen(w)
    zeit("b3 Rapid ohne Reibung, Weg 5 mm, 1 Schritt", t)
    check("b3 Rapid ohne Reibung: Ergebnis da, kein Band", w.computed_results is not None and not band(w))
    k0 = rapid_kennwerte(w)
    info(f"Rapid ohne Reibung, Weg 5 mm: {k0}")
    check("b3 Weg 5 mm: eingerastet – Kontaktkraft und Lagerkraft R_z fast 0 (Kontakt offen, ≤ 0,1 N)", k0["Fn"] <= 0.1 and abs(k0["Rz"]) <= 0.1,
          f"F_n {k0['Fn']:.3f} N, R_z {k0['Rz']:.3f} N")
    snap(w, "b", 3, "rapid_eingerastet_5mm")

    # ---- Weg ändern auf −3 mm (Rastfläche, Sollwerte der Prüfung P18), ohne Reibung
    w.set_reiter(2)
    check("b4 Wegvorgabe ändern auf −3 mm (Modellbaum → Eigenschaften → Anwenden)",
          eigenschaft_kraft_aendern(w, "-3", "0", "0", teil="Verschiebung"), str([b.get("value") for b in w.bcs if b["type"] == "displacement"]))
    weg = next(b for b in w.bcs if b["type"] == "displacement")
    check("b4 Weg −3/0/0 mm übernommen (Rechenwert und Anzeige)", np.allclose(case_vector(weg, 1), [-3.0, 0, 0]) and "-3" in str(weg.get("display")),
          f"{weg.get('display')} / {case_vector(weg, 1)}")
    check("b4 Weg geändert: Veraltet-Band, altes Ergebnis bleibt", band(w) and w.computed_results is not None)
    snap(w, "b", 4, "weg_geaendert_veraltet")
    t = rechnen(w)
    zeit("b4 Rapid ohne Reibung, Weg 3 mm", t)
    k1 = rapid_kennwerte(w)
    info(f"Rapid ohne Reibung, Weg 3 mm: {k1}")
    check("b4 Rapid ohne Reibung, Rastfläche: Kontakt trägt (F_n > 0, geschlossen > 0)", k1["Fn"] > 0 and k1["geschlossen"] > 0,
          f"F_n {k1['Fn']:.3f} N, geschlossen {k1['geschlossen']:.3f} mm²")
    check("b4 Rapid ohne Reibung: keine Reibkraft (F_R ≤ 0,1 % von F_n)", k1["FR"] <= 1e-3 * max(k1["Fn"], 1e-12), f"F_R {k1['FR']:.4g}")
    check("b4 Rapid ohne Reibung, Rastfläche: R_x/R_z ≈ 0 (|R_x| ≤ 3 % von |R_z|)", abs(k1["Rx"]) <= 0.03 * max(abs(k1["Rz"]), 1e-9),
          f"R_x {k1['Rx']:.3f} N, R_z {k1['Rz']:.3f} N")
    ergebnis_zeigen(w, "Kontaktdruck (MPa)")
    snap(w, "b", 5, "rapid_ohne_reibung_kontaktdruck")

    # ---- Kontakt mit Reibung μ = 0,2, 1 Schritt, Weg −3 mm: Sollwerte der Prüfung P18 (Schritt 2, Rastfläche)
    w.set_reiter(1)
    check("b5 Kontakt auf „Reibung“ μ = 0,2", kontakt_art(w, FRICTIONAL))
    check("b5 Kontakt geändert: Veraltet-Band, altes Ergebnis bleibt", band(w) and w.computed_results is not None)
    t = rechnen(w)
    zeit("b5 Rapid mit Reibung, Weg 3 mm", t)
    check("b5 Rapid mit Reibung: Band weg", not band(w) and w.computed_results is not None)
    k2 = rapid_kennwerte(w)
    info(f"Rapid mit Reibung, Weg 3 mm: {k2}")
    check("b5 Rapid mit Reibung: Reibkraft ≤ μ · F_n (Coulomb-Grenze, 1 % Spiel) und > 0", 0 < k2["FR"] <= 0.2 * k2["Fn"] * 1.01,
          f"F_R {k2['FR']:.3f}, μF_n {0.2 * k2['Fn']:.3f}")
    check("b5 Rastfläche: R_x/R_z gegen Sollwert P18 = μ = 0,2 (±5 %)", abs(k2["Rx"] / k2["Rz"] / 0.2 - 1) <= 0.05,
          f"{k2['Rx'] / k2['Rz']:.4f} (R_x {k2['Rx']:.3f}, R_z {k2['Rz']:.3f})")
    # Sollwert P18 (Prüffall, PA6 E = 2500 MPa): P = E·I·δ/(l²·(l/3 − μ·e/2)) ist linear in E – das Referenzprojekt rechnet
    # den Haken mit E = 2200 MPa (OP1: bis v5.2.9 stand hier fest 3,219 N, gültig nur für E = 2500 MPa)
    pm0 = (w.part_materials.get(0) or w.part_materials.get("0") or w.material) if hasattr(w, "part_materials") else w.material
    soll_rz = 3.2192617564625166 * float(pm0["E"]) / 2500.0
    check(f"b5 Rastfläche: Auslenkkraft R_z gegen Sollwert P18 (E {float(pm0['E']):g} MPa: {soll_rz:.3f} N, ±5 %)",
          abs(k2["Rz"] / soll_rz - 1) <= 0.05, f"{k2['Rz']:.3f} N ({k2['Rz'] / soll_rz - 1:+.1%})")
    ergebnis_zeigen(w, "Kontakt-Reibspannung (MPa)")
    snap(w, "b", 6, "rapid_mit_reibung_reibspannung", ergebnis=True)

    # ---- 4 Lastschritte (gleichmäßig 0,75 / 1,5 / 2,25 / 3,0 mm), Rapid: Endzustand wie bei 1 Schritt
    w.set_reiter(2)
    n = lastschritte_setzen(w, 4)
    check("b6 Lastschritte: 4 gleichmäßige Schritte (Knöpfe „+ Schritt“, „Gleichmäßig k/n“)", n == 4, f"Schrittzahl {n}")
    check("b6 Lastschritte geändert: Veraltet-Band", band(w))
    t = rechnen(w)
    zeit("b7 Rapid mit Reibung, 4 Lastschritte", t)
    mit_reibung_ok = w.computed_results is not None
    check("b7 Rapid mit Reibung, 4 Lastschritte: Rechnung läuft durch (kein Abbruch, Ergebnis da)", mit_reibung_ok,
          "Rechnung abgebrochen: " + "; ".join(m for m in B.UNERWARTET[-1:]))
    if mit_reibung_ok:
        k3 = rapid_kennwerte(w)
        info(f"Rapid mit Reibung, 4 Schritte: {k3}")
        check("b7 Rapid 4 Schritte: Endzustand wie 1 Schritt (|R_z| ±10 %, Reibung bahnabhängig)", abs(k3["Rz"] / k2["Rz"] - 1) <= 0.10,
              f"R_z {k2['Rz']:.3f} → {k3['Rz']:.3f} N ({k3['Rz'] / k2['Rz'] - 1:+.1%})")
        check("b7 Rapid 4 Schritte: Reibkraft ≤ μ · F_n", 0 < k3["FR"] <= 0.2 * k3["Fn"] * 1.01, f"F_R {k3['FR']:.3f}, μF_n {0.2 * k3['Fn']:.3f}")
    else:
        # Ausweichen: reibungsfrei ist bahnunabhängig – 4 Schritte müssen den Endzustand von einem Schritt (b4) erreichen
        w.set_reiter(1)
        check("b7 Ausweichen: Kontakt wieder auf „reibungsfrei“", kontakt_art(w, FRICTIONLESS))
        t = rechnen(w)
        zeit("b7 Rapid ohne Reibung, 4 Lastschritte", t)
        check("b7 Rapid ohne Reibung, 4 Lastschritte: Ergebnis da", w.computed_results is not None)
        if w.computed_results is None:
            ABLAEUFE.append("b Schnapphaken P18 (Rapid mit 4 Lastschritten nicht rechenbar)")
            w.setWindowModified(False)
            w.close()
            return
        k3 = rapid_kennwerte(w)
        info(f"Rapid ohne Reibung, 4 Schritte: {k3}")
        check("b7 Rapid ohne Reibung: 4 Schritte wie 1 Schritt (|R_z| ±10 %, bahnunabhängig)", abs(k3["Rz"] / k1["Rz"] - 1) <= 0.10,
              f"R_z {k1['Rz']:.3f} → {k3['Rz']:.3f} N ({k3['Rz'] / k1['Rz'] - 1:+.1%})")
    check("b7 Rapid 4 Schritte: vier Lastschritte im Ergebnis", k3["schritte"] == 4 and w.schritt_combo.count() == 4,
          f"{k3['schritte']} Schritte, Auswahl {w.schritt_combo.count()}")
    ergebnis_zeigen(w, "Kontaktstatus")
    check("b7 Ergebnisart „Kontaktstatus“ wählbar", w.result_combo.currentText() == "Kontaktstatus", w.result_combo.currentText())
    snap(w, "b", 6, "rapid_4_schritte_kontaktstatus")
    stufen = []                                          # Schritte durchblättern: Knöpfe „◀ zurück“/„vor ▶“ (Stellung für Stellung)
    for k in (2, 1, 0):
        klicks = zu_schritt(w, k)
        snap(w, "b", 7 + (2 - k), f"rapid_schritt_{k + 1}")
        stufen.append((w.schritt_combo.currentIndex(), klicks))
    check("b7 Zurückblättern mit dem Knopf „◀ zurück“ bis Schritt 3, 2, 1", [x[0] for x in stufen] == [2, 1, 0] and all(x[1] >= 0 for x in stufen),
          str(stufen))
    # Explosion (Schritt 2): folgt dem gewählten Schritt (U120)
    zu_schritt(w, 1)
    if w.explode_btn.isChecked():
        w.explode_btn.click()
    gr0 = bildbereich(w)
    QTest.mouseClick(w.explode_btn, Qt.LeftButton)
    B.verarbeite(5)
    check("b8 Explosion an (Knopf): Baugruppe auseinandergezogen (größerer Bildbereich)",
          w.explode_btn.isChecked() and bildbereich(w) > gr0 * 1.0001, f"{gr0:.2f} → {bildbereich(w):.2f}")
    snap(w, "b", 10, "explosion_schritt2")
    zu_schritt(w, 2)
    snap(w, "b", 11, "explosion_schritt3")
    check("b8 Explosion bleibt beim Weiterschalten an und zeigt Schritt 3 (U120)", w.explode_btn.isChecked() and w.schritt_combo.currentIndex() == 2
          and bildbereich(w) > gr0 * 1.0001, f"Bildbereich {bildbereich(w):.2f}")
    QTest.mouseClick(w.explode_btn, Qt.LeftButton)
    check("b8 Explosion aus", not w.explode_btn.isChecked())
    zb = w.zwischenbilder_check
    zb_anfang = zb.isChecked()                      # ST1 (N86): Standard aus (nur gerechnete Bilder)
    zb.click()
    B.verarbeite(3)
    ein_aus = zb.isChecked() != zb_anfang
    zb.click()
    check("b8 Zwischenbilder (interpoliert) lässt sich ein- und ausschalten", ein_aus and zb.isChecked() == zb_anfang)
    zu_schritt(w, 0)
    w.schritt_abspiel_btn.click()
    B.warte(lambda: w.schritt_combo.currentIndex() == w.schritt_combo.count() - 1, 20)
    check("b8 Schritte abspielen läuft bis zum letzten Schritt", w.schritt_combo.currentIndex() == w.schritt_combo.count() - 1,
          str(w.schritt_combo.currentIndex()))
    if w.schritt_abspiel_btn.isChecked():
        w.schritt_abspiel_btn.click()
    snap(w, "b", 12, "rapid_abgespielt_letzter_schritt")

    if not OHNE_EXACT:
        # ---- Exact mit „Verfeinern aus Rapid“
        modus(w, "praezise")
        w.set_reiter(3)
        B.verarbeite(3)
        check("b9 Modus Exact: „Verfeinern aus Rapid“ angeboten (aktuelles Rapid-Ergebnis)", w.praezise_verfeinern_btn.isEnabled(),
              w._verfeinern_grund())
        exact_einstellung(w, aus_rapid=True)
        check("b9 Exact-Einstellung: aus Rapid verfeinern an", bool(w.praezise_einst.get("aus_voxel")))
        snap(w, "b", 13, "exact_vor_rechnung")
        t = rechnen(w, timeout=3000)
        zeit("b10 Exact aus Rapid", t)
        check("b10 Exact: Ergebnis da, Band weg", w.praezise_ergebnis is not None and not band(w))
        if w.praezise_ergebnis is not None:
            kx = exact_kennwerte(w)
            info(f"Exact aus Rapid: {kx}")
            check("b10 Exact: Kontaktdruck vorhanden (max > 0)", kx["pmax"] > 0, f"{kx['pmax']:.3g} MPa")
            check("b10 Exact: Auslenkkraft R_z gegen Rapid (±15 %)", abs(kx["Rz"] / k3["Rz"] - 1) <= 0.15,
                  f"Rapid {k3['Rz']:.3f} N, Exact {kx['Rz']:.3f} N ({kx['Rz'] / k3['Rz'] - 1:+.1%})")
            ergebnis_zeigen(w, "Kontaktdruck (MPa)")
            snap(w, "b", 14, "exact_kontaktdruck")
            ergebnis_zeigen(w, "Spannung Von-Mises (MPa)")
            snap(w, "b", 15, "exact_vonmises", ergebnis=True)
        # ---- Moduswechsel hin und her: Ergebnisse bleiben erhalten, nichts wird neu gerechnet
        erg_r, erg_x = w.computed_results, w.praezise_ergebnis
        for i in range(2):
            modus(w, "schnell")
            check(f"b11 Wechsel {i + 1} nach Rapid: Rapid-Ergebnis unverändert, Exact bleibt, kein Band",
                  w.computed_results is erg_r and w.praezise_ergebnis is erg_x and not band(w), f"Band {band(w)}")
            snap(w, "b", 16 + 2 * i, f"wechsel{i + 1}_rapid")
            modus(w, "praezise")
            check(f"b11 Wechsel {i + 1} nach Exact: Exact-Ergebnis unverändert, kein Band",
                  w.computed_results is erg_r and w.praezise_ergebnis is erg_x and not band(w), f"Band {band(w)}")
            snap(w, "b", 17 + 2 * i, f"wechsel{i + 1}_exact")
        # ---- Kontakt im Modus Exact ändern: beide Ergebnisse veralten
        w.set_reiter(1)
        check("b12 Kontakt auf reibungsfrei (im Modus Exact)", kontakt_art(w, FRICTIONLESS))
        check("b12 Exact-Ergebnis trägt das Veraltet-Band", band(w))
        modus(w, "schnell")
        check("b12 Rapid-Ergebnis trägt ebenfalls das Veraltet-Band (Kontakt gilt für beide)", band(w), f"Band {band(w)}")
        snap(w, "b", 20, "kontakt_geaendert_beide_veraltet")
    w.setWindowModified(False)
    ABLAEUFE.append(f"b Schnapphaken P18 (Rapid 5 mm eingerastet R_z {k0['Rz']:.2f}, 3 mm ohne Reibung R_z {k1['Rz']:.2f}, mit Reibung {k2['Rz']:.2f}, 4 Schritte {k3['Rz']:.2f})")
    zeit("Abschnitt b gesamt", T0)
    w.close()


# ============================================================================================================ Abschnitt c
def zelle_klicken(d, zeile, spalte):
    """Mausklick auf eine Zelle der Lastschritt-Tabelle."""
    t = d.tabelle
    t.scrollToItem(t.item(zeile, spalte))
    B.verarbeite(2)
    rect = t.visualItemRect(t.item(zeile, spalte))
    QTest.mouseClick(t.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    B.verarbeite(3)


def vektor_fuellen(werte, frei=None):
    """Handler für den Unterdialog „<Last> in Schritt k“: Werte X/Y/Z eintippen, „frei“-Kästchen setzen."""
    from PySide6.QtWidgets import QCheckBox

    def f(dlg):
        edits = [e for e in dlg.findChildren(QLineEdit)][:3]
        cbs = dlg.findChildren(QCheckBox)
        for e, v in zip(edits, werte):
            if e.isEnabled():
                B.tippe(e, v)
        for cb, an in zip(cbs, frei or ()):
            if an and not cb.isChecked():
                cb.click()
        B.verarbeite(2)
    return f


def abschnitt_c():
    from build123d import Align, Box, export_step
    info("=== Abschnitt c: Lastschritte – Schritt 1 Weg, Schritt 2 x frei + Kraft (Beispiel UA9/RK1), Rapid und Exact ===")
    T0 = time.time()
    L, W, F = 40.0, -0.05, 2000.0
    step = os.path.join(work, "zugstab.step")
    export_step(Box(L, 10, 10, align=(Align.MIN, Align.MIN, Align.MIN)), step)
    w = neues_fenster()
    E = w.material["E"]
    u2_soll = F * L / (E * 100.0)                                         # Zugstab, Querdehnung frei: F·L/(E·A)
    check("c1 CAD importieren", importiere(w, step))
    faces = w.cad_parts[0]["shape"].faces()
    f_x0 = min(faces, key=lambda f: f.center().X)
    f_y0 = min(faces, key=lambda f: f.center().Y)
    f_z0 = min(faces, key=lambda f: f.center().Z)
    f_xl = max(faces, key=lambda f: f.center().X)
    w.set_reiter(2)

    def lager_gleitend():
        def f(d):
            d.findChildren(QComboBox)[0].setCurrentIndex(1)              # „Gleitend/Symmetrie (nur Normal gesperrt)“
            B.verarbeite(2)
        B.dialog_bedienen(f)
        w.support_btn.click()
        B.verarbeite(3)
    B.kamera(w, (-1, -1, -1), hoch=(0, 0, 1))
    for fl in (f_x0, f_y0, f_z0):                                         # drei Symmetrieebenen: x = 0, y = 0, z = 0
        w.clear_selection()
        waehle_flaeche(w, fl)
        lager_gleitend()
    n_lager = sum(1 for b in w.bcs if b["type"] == "support")
    check("c2 Lager: drei gleitende Lager (Flächen x = 0, y = 0, z = 0 mit Mausklick gewählt)", n_lager == 3, f"{n_lager}")
    B.kamera(w, (1, -1, 0.6))
    w.clear_selection()
    check("c3 Fläche am Stabende (x = L) mit Mausklick gewählt", waehle_flaeche(w, f_xl) and len(w.selected_faces) == 1)

    def weg(d):
        d.findChildren(QComboBox)[0].setCurrentIndex(5)                    # „Verschiebung Vektor (mm)“
        B.verarbeite(2)
        for e, t in zip(B.feld(d, "Vektor").findChildren(QLineEdit)[:3], (f"{W:g}", "0", "0")):
            B.tippe(e, t)
    B.dialog_bedienen(weg)
    w.force_btn.click()
    B.verarbeite(3)
    check("c3 Wegvorgabe −0,05/0/0 mm angelegt", any(b["type"] == "displacement" for b in w.bcs))
    if not w.selected_faces:
        waehle_flaeche(w, f_xl)
    kraft_vektor(w, f"{F:g}", "0", "0")
    check("c3 Kraft 2000/0/0 N auf derselben Fläche angelegt (Rückfrage „Kraft und Verschiebung auf derselben Fläche“ bejaht)",
          any(b["type"] == "force" for b in w.bcs) and any("derselben Fläche" in m[1] for m in B.MELDUNGEN if m[0] == "question"))
    snap(w, "c", 1, "modell_lager_weg_kraft")

    # ---- Lastschritte: Schritt 1 Weg −0,05 mm, Kraft 0; Schritt 2 x/y/z frei, Kraft 2000 N
    def tabelle(d):
        while d.spalten() < 2:
            d.plus_btn.click()
            B.verarbeite(2)
        zw = next(i for i, (t, b, _) in enumerate(d._zeilen) if b.get("type") == "displacement")
        zk = next(i for i, (t, b, _) in enumerate(d._zeilen) if b.get("type") == "force")
        # RR1: seit LS3 (N81) fragt das Fenster nach jeder Eingabe „Übrige Schritte wieder gleichmäßig verteilen?“. Der Anwender
        # will hier genau die eingetippten Werte (Schritt 1 Weg −0,05, Kraft 0) – er antwortet „Nein“ (sonst überschreibt „Ja“ sie).
        antwort_alt = B._ANTWORT["frage"]
        B._ANTWORT["frage"] = QMessageBox.No
        for z, s, h in ((zw, 1, vektor_fuellen((f"{W:g}", "0", "0"))), (zw, 2, vektor_fuellen(("0", "0", "0"), (True, True, True))),
                        (zk, 1, vektor_fuellen(("0", "0", "0"))), (zk, 2, vektor_fuellen((f"{F:g}", "0", "0")))):
            B.dialog_bedienen(h)
            zelle_klicken(d, z, s)
        B._ANTWORT["frage"] = antwort_alt
        B.bild_dialog(d, os.path.join(BILDER, "dialog_lastschritte_c.png"))
        info("Lastschritt-Tabelle: " + " | ".join(";".join(r) for r in d.zellen_text()))
    B.dialog_bedienen(tabelle)
    w.schritte_btn.click()
    B.verarbeite(4)
    wg = next(b for b in w.bcs if b["type"] == "displacement")
    kr = next(b for b in w.bcs if b["type"] == "force")
    check("c4 Lastschritte: zwei Schritte", w.schrittzahl_modell() == 2, str(w.schrittzahl_modell()))
    check("c4 Weg: Schritt 1 fest, Schritt 2 in x, y, z frei", (lambda e_: isinstance(e_, dict) and e_.get("frei") == [True, True, True])((wg.get("schritte") or {}).get("2")),
          str(wg.get("schritte")))
    check("c4 Kraft: Schritt 1 = 0, Schritt 2 = voller Wert", (kr.get("schritte") or {}).get("1") in (0, 0.0) and (kr.get("schritte") or {}).get("2") in (1, 1.0),
          str(kr.get("schritte")))
    snap(w, "c", 2, "lastschritte_gesetzt")

    # ---- Rapid
    w.set_reiter(3)
    voxelzahl(w, 48)
    t = rechnen(w)
    zeit("c5 Rapid", t)
    check("c5 Rapid: Ergebnis mit zwei Lastschritten", w.computed_results is not None and len(w.computed_results.get("schritte") or []) == 1)
    pts, u2, _ = rapid_felder(w)
    u1 = np.asarray(w.computed_results["schritte"][0]["displacements"], float).reshape(-1, 3)
    ende = np.abs(pts[:, 0] - pts[:, 0].max()) < 1e-6
    check("c5 Rapid Schritt 1: Weg am Ende = −0,05 mm (±0,5 %)", abs(u1[ende, 0].mean() / W - 1) <= 0.005, f"u_x {u1[ende, 0].mean():.5f} mm")
    check("c5 Rapid Schritt 2: x frei + Kraft: u = F·L/(E·A) (±5 %)", abs(u2[ende, 0].mean() / u2_soll - 1) <= 0.05,
          f"u_x {u2[ende, 0].mean():.5e} mm, Soll {u2_soll:.5e} ({u2[ende, 0].mean() / u2_soll - 1:+.2%})")
    ergebnis_zeigen(w, "Verschiebung X (mm)")
    snap(w, "c", 3, "rapid_schritt2_ux", ergebnis=True)
    # Ansicht Lastfall · Schritt (Band): beide Schritte anzeigen
    n_ans = w.ansicht_combo.count()
    check("c6 Ansicht Lastfall · Schritt: zwei Einträge", n_ans == 2, str([w.ansicht_combo.itemText(i) for i in range(n_ans)]))
    w.set_reiter(2)
    w.ansicht_weiter(-1)
    B.verarbeite(4)
    snap(w, "c", 4, "ansicht_schritt1_lastpfeile")
    w.ansicht_weiter(1)
    B.verarbeite(4)
    snap(w, "c", 5, "ansicht_schritt2_lastpfeile")

    if not OHNE_EXACT:
        modus(w, "praezise")
        t = rechnen(w, timeout=1800)
        zeit("c7 Exact", t)
        check("c7 Prüfliste warnt im Modus Exact nicht mehr vor „frei“ (OP2: Exact setzt es um)",
              not any("„frei“ gesetzt" in p_.text for p_ in (getattr(w, "_letzte_pruefliste", None) or [])),
              str([p_.text[:50] for p_ in (getattr(w, "_letzte_pruefliste", None) or [])]))
        check("c7 Exact: Ergebnis da", w.praezise_ergebnis is not None and not band(w))
        if w.praezise_ergebnis is not None:
            lf = w.praezise_ergebnis.lastfall()
            pk = np.asarray(w.praezise_ergebnis.netz.knoten, float)
            en = np.abs(pk[:, 0] - pk[:, 0].max()) < 1e-6
            ux1 = np.asarray(lf.schritte[0]["displacements"], float).reshape(-1, 3)[en, 0].mean()
            ux2 = np.asarray(lf.felder["displacements"], float).reshape(-1, 3)[en, 0].mean()
            check("c7 Exact Schritt 1: Weg −0,05 mm (±0,5 %)", abs(ux1 / W - 1) <= 0.005, f"u_x {ux1:.5f} mm")
            check("c7 Exact Schritt 2: x frei + Kraft: u = F·L/(E·A) (±5 %)", abs(ux2 / u2_soll - 1) <= 0.05,
                  f"u_x {ux2:.5e} mm, Soll {u2_soll:.5e} ({ux2 / u2_soll - 1:+.2%})")
        snap(w, "c", 6, "exact_schritt2")
        # ---- OP2 (U121): Zwischenbilder (interpoliert) im Modus Exact – Wiedergabe der zwei Lastschritte mit Zwischenbildern
        if w.praezise_ergebnis is not None and hasattr(w, "zwischenbilder_check"):
            ergebnis_zeigen(w, "Verschiebung X (mm)")
            w.zwischenbilder_check.setChecked(True)
            B.verarbeite(2)
            c_wg = w._wg_erfassen()
            gif_c = os.path.join(BILDER, "exact_zwischenbilder_c.gif")
            n_gif = 0
            if c_wg is not None:
                def bild3d_gif():
                    """TR3: Offscreen hat das Hauptfenster keinen OpenGL-Kontext (plotter.screenshot: „Render window is not
                    current“) – Bild der 3D-Ansicht wie in test_ergebnisansicht über foto_hilfe."""
                    import PIL.Image as _I
                    import foto_hilfe
                    pf_ = os.path.join(work, "gif_bild_c.png")
                    foto_hilfe.foto(w, pf_, groesse=(640, 420))
                    return np.asarray(_I.open(pf_).convert("RGB"))
                w.gif_aufnehmen(gif_c, bild_fn=bild3d_gif)
                try:
                    from PIL import Image
                    with Image.open(gif_c) as im_:
                        n_gif = int(getattr(im_, "n_frames", 1))
                        im_.seek(n_gif // 2)
                        im_.convert("RGB").save(os.path.join(BILDER, "exact_zwischenbild_mitte_c.png"))
                except Exception as e_:                       # noqa: BLE001
                    info(f"GIF nicht lesbar: {e_}")
            check("c7 U121 Exact: Zwischenbilder (interpoliert) – Wiedergabe erfasst, GIF mit mehr Bildern als Lastschritten",
                  c_wg is not None and n_gif > 2, f"{n_gif} Bilder, {gif_c}")
        # ---- OP2: Exact-Ergebnis als Variante speichern (Knopf „Speichern“, „Beides“) und als Projekt wieder öffnen
        if w.praezise_ergebnis is not None:
            from src.postprocessing.result_snapshot import ResultStore, project_store_dir
            proj_c = os.path.join(work, "proj_c", "zugstab_c.json")
            os.makedirs(os.path.dirname(proj_c), exist_ok=True)
            B.datei_vorgeben(proj_c)

            def beides(box):
                for b_ in box.buttons():
                    if b_.text().replace("&", "") == "Beides":
                        b_.click()
                        break
            B.dialog_bedienen(beides)
            t_v = time.time()
            w.save_btn.click()
            B.verarbeite(8)
            proj_c = os.path.join(os.path.dirname(proj_c), "zugstab_c", "zugstab_c.json")
            st_ = ResultStore(project_store_dir(proj_c)) if os.path.isfile(proj_c) else None
            metas = st_.list() if st_ else []
            vexact = [m_ for m_ in metas if m_.get("modus") == "praezise"]
            check("c8 Speichern „Beides“ im Modus Exact: Variante aus dem Exact-Ergebnis abgelegt (OP2)",
                  len(vexact) == 1, f"{len(metas)} Varianten, {time.time() - t_v:.1f} s")
            if vexact:
                vdir_ = os.path.join(st_.dir, vexact[0]["id"])
                surf_, _m = st_.load(vexact[0]["id"])
                check("c8 Variante (Exact): Ergebnisfläche mit Verschiebung für „Ergebnisse vergleichen“ und vollständiges "
                      "Exact-Ergebnis daneben", "Verschiebung" in surf_.point_data and surf_.n_points > 0
                      and os.path.isfile(os.path.join(vdir_, "aufbau_praezise", "ergebnis.json")),
                      f"{surf_.n_points} Punkte, Ordner {sum(os.path.getsize(os.path.join(d_, f_)) for d_, _x, fs_ in os.walk(vdir_) for f_ in fs_) / 2**20:.2f} MB")
                w.setWindowModified(False)
                check("c8 Variante als Projekt öffnen (aufbau.json)", projekt_oeffnen(w, os.path.join(vdir_, "aufbau.json")))
                modus(w, "praezise")
                B.verarbeite(4)
                pe_ = w.praezise_ergebnis
                ux2_v = None
                if pe_ is not None:
                    pk_ = np.asarray(pe_.netz.knoten, float)
                    en_ = np.abs(pk_[:, 0] - pk_[:, 0].max()) < 1e-6
                    ux2_v = np.asarray(pe_.lastfall().felder["displacements"], float).reshape(-1, 3)[en_, 0].mean()
                check("c8 Geöffnete Variante: Exact-Ergebnis wieder da, Schritt 2 gleich (±1e-6 relativ), nicht veraltet",
                      ux2_v is not None and abs(ux2_v / ux2 - 1) <= 1e-6 and not w._praezise_stale,
                      f"u_x {ux2_v} / {ux2:.6e}, veraltet {getattr(w, '_praezise_stale', None)}")
                snap(w, "c", 7, "exact_variante_geoeffnet")
    ABLAEUFE.append("c Lastschritte (Weg → x frei + Kraft)")
    zeit("Abschnitt c gesamt", T0)
    w.setWindowModified(False)
    w.close()


# ============================================================================================================ Abschnitt d
def abschnitt_d():
    from build123d import Box, export_step
    info("=== Abschnitt d: Speichern → Neu → Laden → weiterrechnen ohne Neuvernetzen ===")
    T0 = time.time()
    L, F = 100.0, 100.0
    step = os.path.join(work, "kragbalken_d.step")
    export_step(Box(100, 10, 10), step)
    w = neues_fenster()
    check("d1 Modell: importieren, Lager, Kraft 100 N", importiere(w, step))
    B.kamera(w, (-1, -0.6, 0.5))
    faces = w.cad_parts[0]["shape"].faces()
    w.set_reiter(2)
    waehle_flaeche(w, min(faces, key=lambda f: f.center().X))
    lager_fest(w)
    B.kamera(w, (1, -0.6, 0.5))
    w.clear_selection()
    waehle_flaeche(w, max(faces, key=lambda f: f.center().X))
    kraft_vektor(w, "0", "0", f"-{F:g}")
    w.set_reiter(3)
    voxelzahl(w, 160)
    t = rechnen(w)
    zeit("d2 Rapid", t)
    nu = w.material["nu"]
    d_soll, _ = balken_soll(F, w.material["E"], nu)
    d0, _ = balken_werte(*rapid_felder(w), L)
    check("d2 Rapid vor dem Speichern: Durchbiegung (±5 %)", abs(d0 / d_soll - 1) <= 0.05, f"{d0:.4f} mm, Soll {d_soll:.4f}")
    n_vox0 = w.actors["voxel"][0].mapper.GetInput().n_cells
    snap(w, "d", 1, "vor_dem_speichern")

    # ---- Speichern (Knopf), Auswahl „Beides“ (Projekt und Ergebnis)
    proj = os.path.join(work, "proj_d", "balken_d.json")
    os.makedirs(os.path.dirname(proj), exist_ok=True)
    B.datei_vorgeben(proj)

    def speichern_beides(box):
        for b in box.buttons():
            if b.text().replace("&", "") in ("Beides", "Nur Projekt"):
                b.click()
                if b.text().replace("&", "") == "Beides":
                    break
    B.dialog_bedienen(speichern_beides)
    w.save_btn.click()
    B.verarbeite(8)
    proj = os.path.join(os.path.dirname(proj), "balken_d", "balken_d.json")             # das Programm legt einen Projektordner an
    check("d3 Speichern (Knopf, Dateidialog, „Beides“): Projektordner mit Projektdatei und Modellkopie angelegt",
          os.path.isfile(proj) and os.path.isfile(os.path.join(os.path.dirname(proj), "balken_d_model.step")),
          str(os.listdir(os.path.dirname(proj)) if os.path.isdir(os.path.dirname(proj)) else "kein Ordner"))
    check("d3 Speichern „Beides“: Ergebnis als Variante abgelegt", os.path.isdir(os.path.join(os.path.dirname(proj), "varianten"))
          and bool(os.listdir(os.path.join(os.path.dirname(proj), "varianten"))))
    check("d3 Nach dem Speichern: Fenster nicht mehr als „geändert“ markiert", not w.isWindowModified())
    # ---- Neu (Knopf)
    w.new_btn.click()
    B.verarbeite(6)
    check("d4 Neues Projekt (Knopf): Modell, Lasten und Ergebnis leer", not w.cad_parts and not w.bcs and w.computed_results is None and not band(w))
    snap(w, "d", 2, "neues_projekt_leer")
    # ---- Laden (Knopf)
    check("d5 Projekt öffnen (Knopf, Dateidialog)", projekt_oeffnen(w, proj) and len(w.cad_parts) == 1)
    check("d5 Geladen: Lager, Kraft −100 N, Werkstoff, Voxelzahl wie gespeichert",
          any(b["type"] == "support" for b in w.bcs) and any(b["type"] == "force" and np.allclose(b["value"], [0, 0, -F]) for b in w.bcs)
          and w.material["E"] == 210000.0 and w.res_spinbox.value() == 160, f"{len(w.bcs)} Randbedingungen, Voxelzahl {w.res_spinbox.value()}")
    check("d5 Geladen: Ergebnis des gespeicherten Standes zur Ansicht vorhanden oder sauber leer (kein Veraltet-Band ohne Änderung)", not band(w))
    snap(w, "d", 3, "geladen")

    # ---- weiterrechnen ohne Neuvernetzen
    aufrufe = []
    orig = w.on_voxelize
    w.on_voxelize = lambda *a, **k: (aufrufe.append(1), orig(*a, **k))[1]
    w.set_reiter(2)
    check("d6 Kraft ändern auf 150 N nach dem Laden", eigenschaft_kraft_aendern(w, "0", "0", "-150"))
    t = rechnen(w)
    zeit("d6 Rapid nach dem Laden", t)
    d1, _ = balken_werte(*rapid_felder(w), L)
    d1_soll, _ = balken_soll(1.5 * F, w.material["E"], nu)
    check("d6 Weiterrechnen ohne Neuvernetzen: Voxelnetz nicht neu erzeugt", not aufrufe, f"{len(aufrufe)} Aufrufe von „Voxelnetz erzeugen“")
    check("d6 Rapid nach dem Laden: Durchbiegung bei 150 N (±5 %) und gleiches Netz", abs(d1 / d1_soll - 1) <= 0.05
          and w.actors["voxel"][0].mapper.GetInput().n_cells == n_vox0, f"{d1:.4f} mm, Soll {d1_soll:.4f}; Zellen {w.actors['voxel'][0].mapper.GetInput().n_cells} / {n_vox0}")
    check("d6 Verhältnis der Durchbiegungen 150 N / 100 N = 1,5 (±2 %)", abs(d1 / d0 / 1.5 - 1) <= 0.02, f"{d1 / d0:.4f}")
    snap(w, "d", 4, "weitergerechnet", ergebnis=True)
    if not OHNE_EXACT:
        modus(w, "praezise")
        t = rechnen(w)
        zeit("d7 Exact nach dem Laden", t)
        check("d7 Exact nach dem Laden: Ergebnis da, Durchbiegung (±5 %)", w.praezise_ergebnis is not None
              and abs(balken_werte(*exact_felder(w), L)[0] / d1_soll - 1) <= 0.05 if w.praezise_ergebnis is not None else False)
        snap(w, "d", 5, "exact_nach_laden")
    ABLAEUFE.append("d Speichern → Neu → Laden → weiterrechnen")
    zeit("Abschnitt d gesamt", T0)
    w.setWindowModified(False)
    w.close()


# ============================================================================================================ Abschnitt e
def referenzfall(name, kuerzel, timeout_exact=2400):
    """Referenzprojekt aus <Referenzordner> mit den gespeicherten Einstellungen: Rapid, dann Exact (Verfeinern aus Rapid), Bilder."""
    info(f"=== Abschnitt {kuerzel}: Referenzfall {name} durch beide Modi ===")
    T0 = time.time()
    pfad = kopie_referenz(name)
    w = neues_fenster()
    check(f"{kuerzel}1 {name}: Projekt öffnen (Knopf)", projekt_oeffnen(w, pfad) and len(w.cad_parts) >= 1, f"{len(w.cad_parts)} Bauteile")
    check(f"{kuerzel}1 {name}: Kontakt und Wegvorgabe im Modell", bool(w.contacts) and any(b["type"] == "displacement" for b in w.bcs))
    weg = next(b for b in w.bcs if b["type"] == "displacement")
    from src.ui.load_case_table import case_vector
    check(f"{kuerzel}1 {name}: Anzeige der Wegvorgabe gleich dem Rechenwert (U104/U111)",
          np.allclose(case_vector(weg, 1), weg["value"]), f"Anzeige {weg.get('display')}, Tabelle {case_vector(weg, 1)}, Wert {weg['value']}")
    snap(w, kuerzel, 1, "geoeffnet")
    info(f"{name}: Voxelzahl {w.res_spinbox.value()}, Exact {w.praezise_einst}")
    t = rechnen(w)
    zeit(f"{kuerzel}2 Rapid {name}", t)
    check(f"{kuerzel}2 {name}: Rapid-Ergebnis da, kein Band", w.computed_results is not None and not band(w))
    k = rapid_kennwerte(w) if w.computed_results is not None else {}
    info(f"{name} Rapid: {k}")
    check(f"{kuerzel}2 {name}: Rapid konvergiert, Spannungen endlich", bool(k) and k["konv"] and np.isfinite(k["vm"]) and k["vm"] > 0, str(k))
    ergebnis_zeigen(w, "Spannung Von-Mises (MPa)")
    snap(w, kuerzel, 2, "rapid_vonmises", ergebnis=True)
    if "Kontaktdruck (MPa)" in [w.result_combo.itemText(i) for i in range(w.result_combo.count())]:
        ergebnis_zeigen(w, "Kontaktdruck (MPa)")
        snap(w, kuerzel, 3, "rapid_kontaktdruck")
    if not OHNE_EXACT:
        modus(w, "praezise")
        w.set_reiter(3)
        check(f"{kuerzel}3 {name}: Exact – „Verfeinern aus Rapid“ angeboten", w.praezise_verfeinern_btn.isEnabled(), w._verfeinern_grund())
        t = rechnen(w, timeout=timeout_exact)
        zeit(f"{kuerzel}4 Exact {name}", t)
        check(f"{kuerzel}4 {name}: Exact-Ergebnis da, kein Band", w.praezise_ergebnis is not None and not band(w),
              "kein Ergebnis (Abbruch oder Zeitüberschreitung)" if w.praezise_ergebnis is None else "")
        if w.praezise_ergebnis is not None:
            kx = exact_kennwerte(w)
            info(f"{name} Exact: {kx}")
            check(f"{kuerzel}4 {name}: Exact-Spannungen endlich, Von-Mises-Spitze plausibel gegen Rapid (Faktor 0,3 … 5)",
                  np.isfinite(kx["vm"]) and 0.3 <= kx["vm"] / k["vm"] <= 5.0, f"Rapid {k['vm']:.2f} MPa, Exact {kx['vm']:.2f} MPa")
            ergebnis_zeigen(w, "Spannung Von-Mises (MPa)")
            snap(w, kuerzel, 4, "exact_vonmises")
        modus(w, "schnell")
        check(f"{kuerzel}5 {name}: zurück nach Rapid, Ergebnis bleibt, kein Band", w.computed_results is not None and not band(w))
        snap(w, kuerzel, 5, "zurueck_rapid")
    ABLAEUFE.append(f"{kuerzel} Referenzfall {name}")
    zeit(f"Abschnitt {kuerzel} gesamt", T0)
    w.setWindowModified(False)
    w.close()


def abschnitt_e():
    referenzfall("kleiderhaken", "e")


def abschnitt_f():
    """Altprojekt mit zwei verschiedenen Werten für dieselbe Wegvorgabe (Kleiderhaken: Lastdialog 2 mm, Lastfall-Tabelle −5 mm,
    U104): beim Öffnen wird abgeglichen und gemeldet; die Wegvorgabe im Eigenschaftenfeld ändern wirkt auch auf die Rechnung."""
    from src.ui.load_case_table import case_vector
    info("=== Abschnitt f: Altprojekt mit widersprüchlichem Wegwert (Kleiderhaken), Abgleich beim Öffnen ===")
    w = neues_fenster()
    n0 = len(B.MELDUNGEN)
    check("f1 Kleiderhaken öffnen", projekt_oeffnen(w, kopie_referenz("kleiderhaken")))
    weg = next(b for b in w.bcs if b["type"] == "displacement")
    check("f1 Wegvorgabe: Anzeige, Lastdialog-Wert und Lastfall-Tabelle gleich (gerechnet wurde immer die Tabelle: −5 mm)",
          np.allclose(case_vector(weg, 1), weg["value"]) and np.allclose(weg["value"], [0, 0, -5.0]) and "-5" in str(weg.get("display")),
          f"Anzeige {weg.get('display')}, Wert {weg['value']}, Tabelle {case_vector(weg, 1)}")
    check("f1 Meldung „Wert abgeglichen“ nennt beide Werte", any(m[1] == "Wert abgeglichen" and "2" in m[2] and "-5" in m[2]
                                                                 for m in B.MELDUNGEN[n0:]), str([m[1] for m in B.MELDUNGEN[n0:]]))
    w.set_reiter(2)
    check("f2 Wegvorgabe im Eigenschaftenfeld ändern (−3 mm): Lastfall-Tabelle folgt", eigenschaft_kraft_aendern(w, "0", "0", "-3", teil="Verschiebung")
          and np.allclose(case_vector(next(b for b in w.bcs if b["type"] == "displacement"), 1), [0, 0, -3.0]))
    snap(w, "f", 1, "kleiderhaken_abgeglichen")
    w.setWindowModified(False)
    w.close()


# ============================================================================================================ Hauptteil
if __name__ == "__main__":
    ARBEIT = {"a": abschnitt_a, "b": abschnitt_b, "c": abschnitt_c, "d": abschnitt_d, "e": abschnitt_e, "f": abschnitt_f}
    try:
        for kuerzel in "abcdef":
            if kuerzel in NUR and kuerzel in ARBEIT:
                try:
                    ARBEIT[kuerzel]()
                except Exception as e:                       # noqa: BLE001 – der Ablauf selbst ist der Befund
                    import traceback
                    traceback.print_exc()
                    check(f"Abschnitt {kuerzel} läuft ohne Ausnahme durch", False, f"{type(e).__name__}: {e}")
    finally:
        info(f"Abläufe: {len(ABLAEUFE)}; Befunde (FAIL): {len(BEFUNDE)}")
        for a in ABLAEUFE:
            info("Ablauf " + a)
        for b in BEFUNDE:
            info("Befund " + b)
        info(f"Meldungsfenster: {len(B.MELDUNGEN)}; Dialoge ohne vorgesehene Eingabe: {B.UNERWARTET}")
        print("ALLES BESTANDEN" if ok else "FEHLER", flush=True)
    sys.stdout.flush()
    from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
    beenden(0 if ok else 1)
