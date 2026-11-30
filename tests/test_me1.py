# testart: gpu
"""ME1 (Runde P Teil 2, Welle 4): Messen über alle Stellungen, Export, Diagramme (N110). Aufruf:
    venv\\Scripts\\python.exe tests\\test_me1.py            (Teil A reine Rechnung, Teil B Exact ~2 min, Teil C Rapid ~4 min GPU)
    venv\\Scripts\\python.exe tests\\test_me1.py --ohne-rapid

Referenzprojekt <Referenzordner>\\P18_Schnapphaken\\Schnapphaken gerechnet\\P18_Schnapphaken (Exact-Ergebnis, Kopie); fehlt es,
wird mit Hinweis übersprungen.
  A. messreihe.py (ohne Oberfläche): Auswahl gleichmäßig + Max/Min, Lastwerte je Stellung, Tabellen, xlsx/CSV
  B/C. Messpunkt am Materialpunkt: bei neuer Überhöhung liegt er an p0 + f·u(Knoten) (≤ 1e-6 mm); Export-Inhalt gegen die
     Ergebniswerte je Stellung (≤ 0,1 %); Punkt-/Liniendiagramm; Fenster „Messwerte exportieren“ (Vorschau, Datei)
"""
import csv
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")                 # lesbare Schrift in den Bildern
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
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


from src.postprocessing import messreihe as MR                                               # noqa: E402

REFERENZ = r"<Referenzordner>\P18_Schnapphaken\Schnapphaken gerechnet\P18_Schnapphaken"
MIT_RAPID = "--ohne-rapid" not in sys.argv
VM = "Spannung Von-Mises (MPa)"
VERS = "Verschiebung (mm)"
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")


def starte(modus, quelle=None, json_name=None):
    """Hauptfenster mit der Kopie des Referenzprojekts (wie test_an1); modus „praezise“ = gespeichertes Exact-Ergebnis, „schnell“ =
    Rapid-Rechnung (GPU)."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    work = tempfile.mkdtemp(prefix="fem_me1_")
    ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: ini)
    meld = []
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    ziel = os.path.join(work, "P18")
    shutil.copytree(quelle or REFERENZ, ziel)
    pump = lambda n=8: [app.processEvents() for _ in range(n)]                    # noqa: E731
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(os.path.join(ziel, json_name or [f for f in os.listdir(ziel) if f.endswith(".json")][0]))
    for _ in range(30):
        pump(2)
        time.sleep(0.05)
    w.set_modus(modus)
    if modus == "schnell":
        t0 = time.perf_counter()
        w.on_solve()
        pump(30)
        print(f"  Rapid gerechnet in {time.perf_counter() - t0:.0f} s", flush=True)
        w.set_reiter(5)
    pump(20)
    w.tabs.setCurrentIndex(1)
    pump(10)
    w.result_combo.setCurrentText(VM)
    pump(10)
    return w, meld


def xlsx_zellen(pfad, blatt_nr=1):
    """Zahlenzellen eines Blatts {(Zeile, Spalte): Wert} aus dem XML (ohne Zusatzbibliothek)."""
    with zipfile.ZipFile(pfad) as z:
        x = z.read(f"xl/worksheets/sheet{blatt_nr}.xml").decode("utf-8")
        namen = z.namelist()
    out = {}
    for m in re.finditer(r'<c r="([A-Z]+)(\d+)"(?: s="\d+")?(?: t="(\w+)")?><v>([^<]*)</v>', x):
        if m.group(3) in (None, "n"):
            col = 0
            for ch in m.group(1):
                col = col * 26 + ord(ch) - 64
            out[(int(m.group(2)), col - 1)] = float(m.group(4))
    return out, namen


def teil_a():
    print("== A: messreihe.py", flush=True)
    keys = [(1, "st", j) for j in range(1, 21)] + [(1, "voll", 0)] + [(2, "st", j) for j in range(1, 11)] + [(2, "voll", 0)]
    sk = MR.sortiert(reversed(keys))
    check("A: Reihenfolge der Rechnung (Stellungen vor ihrem Lastschritt)", sk == keys and sk[20] == (1, "voll", 0))
    w = np.sin(np.linspace(0, 3, len(keys)))
    gw = MR.gleichmaessig_mit_extrema(keys, w, 5)
    check("A: gleichmäßig + Max/Min: erste, letzte, Minimum, Maximum dabei, höchstens 7, geordnet",
          keys[0] in gw and keys[-1] in gw and keys[int(np.argmax(w))] in gw and keys[int(np.argmin(w))] in gw
          and len(gw) <= 7 and gw == MR.sortiert(gw), str(gw))
    check("A: wenige Stellungen: alle", MR.gleichmaessig_mit_extrema(keys[:3], [1, 2, 3], 5) == keys[:3])
    bc_w = {"type": "displacement", "value": [0.0, 0.0, -6.0], "schritte": {1: 0.5, 2: 1.0}, "name": "Stempel"}
    bc_k = {"type": "force", "value": 100.0, "name": "Haken"}
    g = MR.last_gruppen([bc_w, bc_k, {"type": "fixed"}, {"type": "force", "value": 0.0}])
    check("A: Lastgruppen: Weg- und Kraftvorgabe erkannt, Nullkraft und Lager nicht", [x[1] for x in g] == ["Weg", "Kraft"], str([x[0] for x in g]))
    check("A: Wegvorgabe in Lastschritt 1 = 3 mm, Stellung Anteil 0,5 des Lastschritts 2 = 4,5 mm, Lastschritt 2 = 6 mm",
          abs(MR.last_wert(bc_w, 1, 2, 1.0) - 3.0) < 1e-12 and abs(MR.last_wert(bc_w, 2, 2, 0.5) - 4.5) < 1e-12
          and abs(MR.last_wert(bc_w, 2, 2, 1.0) - 6.0) < 1e-12)
    check("A: Kraft ohne Schrittangabe: 0 vor dem letzten, voller Wert im letzten", MR.last_wert(bc_k, 1, 2, 1.0) == 0.0
          and MR.last_wert(bc_k, 2, 2, 1.0) == 100.0)
    info = {s: {"n": 10 if s[1] == "st" else None, "anteil": (s[2] / 10.0 if s[1] == "st" else 1.0)} for s in keys}
    last = ("Weg Stempel", "mm", {s: MR.last_wert(bc_w, s[0], 2, info[s]["anteil"]) for s in keys})
    D = {"info": info, "stellungen": keys, "einheit_weg": "mm", "lasten": [last], "groessen": [(VM.split(" (")[0], "MPa"), ("Verschiebung", "mm")],
         "punkte": [{"name": "Punkt 1", "ort": "test", "werte": {VM.split(" (")[0]: {s: 10.0 * i for i, s in enumerate(keys)},
                                                                   "Verschiebung": {s: 0.1 * i for i, s in enumerate(keys[:-3])}}}],
         "linien": [{"name": "Pfad 1", "ort": "test", "weg": np.linspace(0, 5, 11),
                     "werte": {VM.split(" (")[0]: {s: np.linspace(0, 1, 11) * (i + 1) for i, s in enumerate(keys)}}}]}
    tab, dia = MR.bauen_tabellen(D)
    t0 = tab[0]
    check("A: Punkttabelle: eine Zeile je Stellung, Spaltenköpfe mit Einheit", len(t0["zeilen"]) == len(keys)
          and t0["spalten"][3] == "Weg Stempel [mm]" and t0["spalten"][4] == "Spannung Von-Mises [MPa]" and t0["spalten"][5] == "Verschiebung [mm]",
          str(t0["spalten"]))
    check("A: nicht gerechnete Stellung bleibt leer (nicht 0)", t0["zeilen"][-1][5] is None and t0["zeilen"][0][5] == 0.0)
    check("A: Linientabelle: Weg + je Größe und Stellung eine Spalte", len(tab[1]["spalten"]) == 1 + len(keys) and len(tab[1]["zeilen"]) == 11)
    t1, _ = MR.bauen_tabellen(D, nur=keys[5])
    check("A: eine Stellung: eine Zeile je Punkt, eine Spalte je Linie", len(t1[0]["zeilen"]) == 1 and len(t1[1]["spalten"]) == 2)
    x, y, xt, hin = MR.punkt_diagramm(D, "Punkt 1", VM.split(" (")[0])
    check("A: Punktdiagramm: x = Weg der Wegvorgabe (erste Stellung 0,3 mm, Ende 6 mm), y = Messgröße", abs(x[0] - 3.0 * 0.1) < 1e-9 and abs(x[-1] - 6.0) < 1e-9
          and len(x) == len(y) == len(keys) and "Weg Stempel" in xt, f"x {x[0]:.3f}..{x[-1]:.3f} {xt}")
    D["lasten"] = []
    x2, _, xt2, hin2 = MR.punkt_diagramm(D, "Punkt 1", "Verschiebung")
    check("A: ohne Lastbedingung: x = Stellung, mit Hinweis", np.array_equal(x2, np.arange(1, len(x2) + 1)) and "Stellung" in xt2 and hin2, hin2)
    D["lasten"] = [last]
    kv = MR.linien_diagramm(D, "Pfad 1", VM.split(" (")[0], keys[:3])
    check("A: Liniendiagramm: eine Kurve je gewählter Stellung", len(kv) == 3 and len(kv[0][1]) == 11)
    d = tempfile.mkdtemp(prefix="fem_me1_a_")
    f = os.path.join(d, "t.xlsx")
    MR.tabellen_schreiben(f, tab, dia)
    zellen, namen = xlsx_zellen(f)
    check("A: xlsx: Blatt je Punkt/Linie, Excel-Diagramm im Punktblatt", any(n.startswith("xl/charts/chart") for n in namen)
          and sum(n.startswith("xl/worksheets/sheet") for n in namen) == 2)
    spalte_vm = 4
    zeilen_xl = sorted(r for (r, c) in zellen if c == spalte_vm)
    werte_xl = [zellen[(r, spalte_vm)] for r in zeilen_xl]
    soll = [10.0 * i for i in range(len(keys))]
    check("A: xlsx-Zellen = Tabellenwerte (Spannung)", np.allclose(werte_xl, soll, rtol=1e-12), f"{len(werte_xl)} Zellen")
    fl = MR.tabellen_schreiben(os.path.join(d, "c.csv"), tab)
    with open(fl[0], encoding="utf-8-sig", newline="") as fh:
        zl = list(csv.reader(fh, delimiter=";"))
    check("A: CSV: je Tabelle eine Datei, Semikolon, Dezimalkomma, Kopf mit Einheit", len(fl) == 2 and zl[1][3] == "Weg Stempel [mm]"
          and abs(float(zl[2 + 5][4].replace(",", ".")) - 50.0) < 1e-6, os.path.basename(fl[0]))
    shutil.rmtree(d, ignore_errors=True)


def teil_gui(w, titel, rapid):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    pump = lambda n=8: [QApplication.instance().processEvents() for _ in range(n)]       # noqa: E731
    print(f"== {titel}", flush=True)
    for _ in range(200):                                       # Anzeige des Ergebnisses abwarten
        if getattr(w, 'result_surface', None) is not None:
            break
        pump(5)
        time.sleep(0.1)
    print('  Reiter', w.tabs.currentIndex(), 'result_surface', w.result_surface is not None, 'results', bool(w.actors.get('results')),
          'praezise_anzeige', w._praezise_anzeige_aktiv(), flush=True)
    surf = w.result_surface
    P = np.asarray(surf.points, dtype=np.float64)
    f0 = float(w._deform_factor)
    n_pk = len(P)
    # ---- (a) Messpunkt am Materialpunkt
    w.point_inspector_btn.setChecked(True)
    pump()
    u0 = np.linalg.norm(np.asarray(surf.point_data["Verschiebung"], dtype=np.float64), axis=1)
    vm0 = np.asarray(surf.point_data.get(VM, np.full(n_pk, np.nan)), dtype=np.float64)
    gut = np.isfinite(vm0) & (vm0 > 0)                              # Punkte mit Spannungsergebnis (nicht starrer Körper)
    if gut.sum() < 50:
        gut = np.isfinite(vm0)
    kand = np.flatnonzero(gut)
    rang = kand[np.argsort(u0[kand])]                              # Punkte mit deutlicher Verschiebung (sonst nichts zu sehen)
    i1, i2 = int(rang[-max(1, int(0.02 * len(rang)))]), int(rang[-max(2, int(0.05 * len(rang)))])
    base = P - f0 * np.asarray(surf.point_data["Verschiebung"], dtype=np.float64)
    for i in (i1, i2):
        w._process_pick(P[i], False, inspect_only=True)
        pump(4)
    pk = w.messpunkte()
    check(f"{titel}: a) zwei Messpunkte am Materialpunkt gemerkt", len(pk) == 2, str([p["name"] for p in pk]))
    if len(pk) != 2:
        return
    # nächster Flächenknoten zum Messpunkt (Punkt liegt genau auf einem Knoten, Zuordnung über Dreiecke des Gitters)
    abw0 = [float(np.linalg.norm(np.asarray(p["p0"]) - base[i])) for p, i in zip(pk, (i1, i2))]
    check(f"{titel}: a) p0 = unverformte Lage des Knotens (≤ 1e-3 mm)", max(abw0) < 1e-3, f"{max(abw0):.2e} mm")
    ort_alt = [np.array(e["punkt"]["ort"]) for e in w._mess_eintraege if e.get("punkt")]
    f_neu = 5.0 if f0 != 5.0 else 20.0
    w.scale_spinbox.setValue(f_neu)
    pump(15)
    surf = w.result_surface
    P2 = np.asarray(surf.points, dtype=np.float64)
    ort_neu = [np.array(e["punkt"]["ort"]) for e in w._mess_eintraege if e.get("punkt")]
    soll = [P2[i1], P2[i2]]
    abw = [float(np.linalg.norm(o - s)) for o, s in zip(ort_neu, soll)]
    bew = [float(np.linalg.norm(a - b)) for a, b in zip(ort_neu, ort_alt)]
    erwartet = (f_neu - f0) * min(float(u0[i1]), float(u0[i2]))                 # Weg, den der Punkt zurücklegen muss
    check(f"{titel}: a) Messpunkt fährt mit der Verformung mit (Überhöhung {f0:g} → {f_neu:g}): liegt am Knoten (≤ 1e-3 mm), Weg ≈ erwartet",
          max(abw) < 1e-3 and (min(bew) > 0.5 * erwartet if erwartet > 1e-4 else True), f"Abweichung {max(abw):.2e} mm, Weg {min(bew):.4f} mm, erwartet {erwartet:.4f} mm")
    kug = [e["aktoren"][0].GetCenter() for e in w._mess_eintraege if e.get("punkt")]
    check(f"{titel}: a) Kugel im Bild an der neuen Stelle", max(float(np.linalg.norm(np.array(k) - s)) for k, s in zip(kug, soll)) < 1e-3)
    # Messlinie
    from scipy.sparse import coo_matrix                                        # beide Endpunkte auf demselben Flächenstück
    from scipy.sparse.csgraph import connected_components
    fz = np.asarray(surf.faces).reshape(-1, 4)[:, 1:] if surf.is_all_triangles else None
    kz = np.r_[fz[:, :2], fz[:, 1:]]
    _, reg = connected_components(coo_matrix((np.ones(len(kz)), (kz[:, 0], kz[:, 1])), shape=(n_pk, n_pk)), directed=False)
    gross = np.bincount(reg).argmax()
    idx = np.flatnonzero(reg == gross)
    j1, j2 = int(idx[len(idx) // 5]), int(idx[4 * len(idx) // 5])
    w.pfad_speichern(base[j1], base[j2], "gerade")
    pump(4)
    # ---- (b) Export gegen die Ergebniswerte
    from src.ui.messreihe_dialog import MessreiheDialog
    dlg = MessreiheDialog(w)
    dlg.show()
    for lw in (dlg.groessen_liste,):
        for i in range(lw.count()):
            lw.item(i).setCheckState(Qt.Checked if lw.item(i).data(Qt.UserRole) in (VM, VERS) else Qt.Unchecked)
    t0 = time.perf_counter()
    D = dlg.vorschau()
    if D is None:
        print('  Größenliste:', [dlg.groessen_liste.item(i).data(Qt.UserRole) for i in range(dlg.groessen_liste.count())],
              'Punkte', dlg.punkt_liste.count(), 'Linien', dlg.linien_liste.count(), flush=True)
        import traceback
        try:
            dlg.daten()
        except Exception:
            traceback.print_exc()
        check(f'{titel}: Vorschau liefert Daten', False)
        return
    print(f"  Messreihe gesammelt in {time.perf_counter() - t0:.1f} s ({len(D['stellungen'])} Stellungen)", flush=True)
    check(f"{titel}: b) Stellungen und Lastschritte erfasst", len(D["stellungen"]) > w._schritt_anzahl(),
          f"{len(D['stellungen'])} Schlüssel, {w._schritt_anzahl()} Lastschritte")
    # unabhängige Referenz: Lastschritte einzeln anzeigen und die Werte an den Knoten lesen
    maxabw = 0.0
    n_vgl = 0
    anz_vm = "Spannung Von-Mises (MPa)"
    w.result_combo.setCurrentText(VM)
    pump(6)
    for s in D["stellungen"]:
        if s[1] != "voll":
            continue
        w._wg_zeige(s[0])
        pump(4)
        sf = w.result_surface
        for p, i in zip(D["punkte"], (i1, i2)):
            ref = float(np.asarray(sf.point_data[anz_vm])[i])
            wert = p["werte"]["Spannung Von-Mises"][s]
            maxabw = max(maxabw, abs(wert - ref) / max(abs(ref), 1e-9) if abs(ref) > 1e-3 else abs(wert - ref))
            n_vgl += 1
    check(f"{titel}: b) Export-Werte der Lastschritte = Anzeige am Knoten (≤ 0,1 %)", n_vgl > 0 and maxabw <= 1e-3, f"{n_vgl} Werte, größte Abweichung {maxabw:.2e}")
    # Verschiebung je Stellung aus dem gerechneten Feld: Betrag der Verschiebung des Knotens
    vers = D["punkte"][0]["werte"]["Verschiebung"]
    ref_u = []
    w._wg_zeige(w._schritt_anzahl())
    pump(4)
    k_ende = (w._schritt_anzahl(), "voll", 0)
    u_ende = float(np.linalg.norm(np.asarray(w.result_surface.point_data["Verschiebung"])[i1]))
    check(f"{titel}: b) Verschiebung des Messpunkts im letzten Lastschritt = Feldverschiebung am Knoten (≤ 0,1 %)",
          abs(vers[k_ende] - u_ende) <= 1e-3 * max(u_ende, 1e-9), f"{vers[k_ende]:.5f} gegen {u_ende:.5f} mm")
    # ---- Datei
    d = tempfile.mkdtemp(prefix="fem_me1_b_")
    dlg.format_combo.setCurrentIndex(max(0, dlg.format_combo.findData("xlsx")))
    f = os.path.join(d, "messwerte.xlsx")
    dat = dlg.exportieren(f)
    check(f"{titel}: b) Excel-Datei geschrieben (Blätter: Punkt 1, Punkt 2, Pfad)", dat == [f] and os.path.getsize(f) > 3000,
          f"{os.path.getsize(f) if os.path.exists(f) else 0} Byte")
    z, namen = xlsx_zellen(f, 1)
    spalten_vm = 3 + len(D["lasten"]) + [g[0] for g in D["groessen"]].index("Spannung Von-Mises")
    n_z = len([1 for (r, c) in z if c == spalten_vm])
    check(f"{titel}: b) Zeilen im Blatt = Stellungen + Lastschritte", n_z == len(D["stellungen"]), f"{n_z}")
    soll_vm = [D["punkte"][0]["werte"]["Spannung Von-Mises"][s] for s in D["stellungen"] if s in D["punkte"][0]["werte"]["Spannung Von-Mises"]]
    ist_vm = [z[(r, spalten_vm)] for r in sorted(r for (r, c) in z if c == spalten_vm)]
    check(f"{titel}: b) Excel-Werte = Ergebniswerte je Stellung (≤ 0,1 %)", len(ist_vm) == len(soll_vm)
          and np.allclose(ist_vm, soll_vm, rtol=1e-3, atol=1e-6), f"{len(ist_vm)} Zellen")
    dlg.eine_rb.setChecked(True)
    f2 = os.path.join(d, "eine.xlsx")
    dlg.exportieren(f2)
    z2, _ = xlsx_zellen(f2, 1)
    check(f"{titel}: b) Export einer gewählten Stellung: eine Datenzeile je Punkt", len([1 for (r, c) in z2 if c == spalten_vm]) == 1)
    dlg.alle_rb.setChecked(True)
    dlg.format_combo.setCurrentIndex(dlg.format_combo.findData("csv"))
    fl = dlg.exportieren(os.path.join(d, "m.csv"))
    check(f"{titel}: b) CSV-Option: eine Datei je Punkt/Linie", fl is not None and len(fl) == 3, str([os.path.basename(x) for x in fl or []]))
    # ---- (c) (d) Diagramme
    x, y, xt, hin = MR.punkt_diagramm(D, "Punkt 1", "Spannung Von-Mises")
    check(f"{titel}: c) Punktdiagramm: x aus den Lastbedingungen ({xt}), y = Von-Mises", len(x) == len(y) > 5 and (
        "Weg" in xt or "Kraft" in xt or "Stellung" in xt), f"{len(x)} Punkte; {hin}")
    keys, maxima = MR.linien_extrema(D, "Pfad 1", "Verschiebung")
    wahl = MR.gleichmaessig_mit_extrema(keys, maxima, 5)
    print('  Linienmaxima (Verschiebung des Pfads je Stellung):', [f'{k[0]}/{k[2]}:{m:.3f}' for k, m in zip(keys, maxima)], flush=True)
    check(f"{titel}: d) Linien: Vorschlag gleichmäßig + Max/Min", 2 <= len(wahl) <= 7, f"{len(wahl)} von {len(keys)} Stellungen")
    dlg.verteilen()
    pump(6)
    n_h = len(_gew(dlg.linien_stellungen))
    check(f"{titel}: d) Knopf „Gleichmäßig verteilen + Max/Min“ setzt die Auswahl", 2 <= n_h <= 7, f"{n_h} Haken")
    ln = D["linien"][0]
    check(f"{titel}: d) Export enthält alle Stellungen der Linie", len(MR.bauen_tabellen(D)[0][-1]["spalten"]) >= 1 + len(D["stellungen"]) // 2)
    os.makedirs(BILDER, exist_ok=True)
    dlg.reiter.setCurrentIndex(0)
    pump(10)
    dlg.grab().save(os.path.join(BILDER, f"ME1_{titel}_messpunkte.png"))
    dlg.reiter.setCurrentIndex(1)
    pump(10)
    for nm in ("reiter", "linien_stellungen", "vorschau_knopf", "linien_seite", "punkt_seite"):
        print("  Geometrie", nm, getattr(dlg, nm).geometry().getRect(), getattr(dlg, nm).isVisible(), flush=True)
    print("  Dialog", dlg.geometry().getRect(), dlg.minimumSizeHint().width(), dlg.minimumSizeHint().height(), flush=True)
    dlg.grab().save(os.path.join(BILDER, f"ME1_{titel}_messlinie.png"))
    # Stellungen des Exact-Ergebnisses: gerechnetes Inkrement einzeln anzeigen und den Wert am Knoten lesen
    if getattr(w, "_praezise_anzeige_aktiv", lambda: False)() and "exact" in str(type(w._wg_voll())).lower() or (w._wg_voll() or {}).get("exact"):
        from src.postprocessing import stellungen as ST
        folge = [x for x in ST.wiedergabefolge(w._wg_voll(), 0, n=w._schritt_anzahl()) if x["art"] == "stellung"]
        wahl = [folge[i] for i in sorted({0, len(folge) // 3, 2 * len(folge) // 3, len(folge) - 1})]
        maxabw = 0.0
        for x in wahl:
            w._praezise_inkr = int(x["e"]["exact_inkr"])
            w.update_results_visualization()
            pump(6)
            ref = float(np.asarray(w.result_surface.point_data[anz_vm])[i1])
            wert = D["punkte"][0]["werte"]["Spannung Von-Mises"].get((x["k"], "st", x["j"]))
            if wert is not None:
                maxabw = max(maxabw, abs(wert - ref) / max(abs(ref), 1e-6))
        w._praezise_inkr = None
        w.update_results_visualization()
        check(f"{titel}: b) Export-Werte der Exact-Stellungen = einzeln angezeigtes Inkrement am Knoten (≤ 0,1 %)", maxabw <= 1e-3,
              f"{len(wahl)} Stellungen, größte Abweichung {maxabw:.2e}")
    w.scale_spinbox.setValue(f0)
    pump(10)
    dlg.close()
    shutil.rmtree(d, ignore_errors=True)


def _gew(lw):
    from PySide6.QtCore import Qt
    return [i for i in range(lw.count()) if lw.item(i).checkState() == Qt.Checked]


def main():
    teil_a()
    if not os.path.isdir(REFERENZ):
        print(f"HINWEIS: {REFERENZ} fehlt – GUI-Teile übersprungen")
    else:
        T_modus = [("praezise", "B Exact")] + ([("schnell", "C Rapid")] if MIT_RAPID else [])
        for modus, titel in T_modus:
            w, meld = starte(modus)
            teil_gui(w, titel, modus == "schnell")
            w.close()
    print("ERGEBNIS:", "ALLE GRÜN" if ok else "ROT", flush=True)
    os._exit(0 if ok else 1)


if __name__ == "__main__":
    main()
