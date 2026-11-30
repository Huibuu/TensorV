# testart: gpu
"""RW1 (Runde P Teil 2, Welle 5 Reste): Prüfungen im Hauptfenster (offscreen wie tests/gui_like.py). Aufruf:
    venv\\Scripts\\python.exe tests\\test_rw1.py            (Teil A Exact-Schnapphaken, CPU ~2 min)
    venv\\Scripts\\python.exe tests\\test_rw1.py --rapid    (zusätzlich Teil B: Rapid-Rechnung P18 auf der GPU, ~4 min)

  A1 (N121): Anzeigeaufbau je Inkrement (Exact, 61 Stellungen): Zeit und Werte gegen den bisherigen Weg (extract_surface je
     Inkrement), Werte gleich ≤ 1e-9; Zeit höchstens 60 % des bisherigen Wegs (allein gemessen 1,2 gegen 2,7 s je Größe)
  A2 (MP1-Rest): Messpunkte bleiben beim Wechsel des Inkrements stehen, ihre Werte stimmen mit der Messreihe (unabhängige
     Auswertung an den Dreieckspunkten) je Inkrement überein
"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
ARGV = list(sys.argv)
sys.argv = sys.argv[:1]
import numpy as np                                                                           # noqa: E402
import test_mp1 as M                                                                         # noqa: E402
from PySide6.QtCore import Qt                                                                # noqa: E402

T = M.T
check = T.check
BILDER = os.path.join(ROOT, "screenshots", "ergebnisse")



def waehle_inkrement(w, i):
    sc = w.schritt_combo
    j = sc.findData(1000 + int(i))
    sc.setCurrentIndex(j)
    M.pump(10)
    return j


def teil_a():
    from src.fenster import praezise_flaeche as FLV
    from src.postprocessing import stellungen as ST
    from src.ui.messreihe_dialog import MessreiheDialog
    print("== A: Exact-Schnapphaken", flush=True)
    w, meld = T.starte("praezise")
    w.show()
    M.pump(10)
    # A1: Zeit und Werte gegen den bisherigen Weg
    M.punkte_setzen(w, 4)

    def lauf(neu):
        w._wg_cache = None
        w._praezise_cache = None
        w._praezise_flaechenvorlage = None
        orig = (FLV.vorlage, FLV.aus_vorlage)
        if not neu:
            FLV.vorlage = lambda g, sub, f=None: (g.extract_surface(nonlinear_subdivision=sub), None)
            FLV.aus_vorlage = lambda *a: None
        t0 = time.process_time()
        c = w._wg_erfassen()
        dt = time.process_time() - t0
        FLV.vorlage, FLV.aus_vorlage = orig
        return c, dt

    c0, t0 = lauf(False)
    c1, t1 = lauf(True)
    ok = c0 is not None and c1 is not None
    dev, n_arr = 0.0, 0
    if ok:
        paare = [(x, y) for (a0, u0), (a1, u1) in zip(c0["daten"], c1["daten"]) for x, y in ((a0, a1), (u0, u1))]
        for k_ in c0["exact"]:
            for x, y in zip(c0["exact"][k_], c1["exact"][k_]):
                if isinstance(x, np.ndarray):
                    paare.append((x, y))
        for x, y in paare:
            ok = ok and x.shape == y.shape and np.array_equal(np.isnan(x), np.isnan(y))
            mm = ~np.isnan(x)
            if mm.any():
                dev = max(dev, float(np.abs(x[mm] - y[mm]).max()) / max(float(np.abs(x[mm]).max()), 1e-12))
            n_arr += 1
    check("A1 (N121): Flächenvorlage vorhanden (Gewichte des Netzes geprüft)",
          getattr(w, "_praezise_flaechenvorlage", None) is not None and w._praezise_flaechenvorlage["v"] is not None)
    check("A1 (N121): Werte aus der Vorlage = bisheriger Weg (≤ 1e-9, NaN-Muster gleich)", ok and dev <= 1e-9,
          f"{n_arr} Felder, größte Abweichung {dev:.2e}")
    print(f"  Anzeigeaufbau 61 Stellungen: bisher {t0:.2f} s, jetzt {t1:.2f} s", flush=True)
    check("A1 (N121): Anzeigeaufbau höchstens 60 % der bisherigen Zeit (CPU-Zeit, gleiche Sitzung)", t1 <= 0.6 * t0, f"{t1:.2f} s gegen {t0:.2f} s")
    # A2: Messpunkte bleiben, wenn der Regler (Exact-Stellungen) das erste Mal bewegt wird (Erfassen der Stellungen) und danach
    w.clear_measurements()
    w._wg_cache = None
    M.pump()
    M.punkte_setzen(w, 2)                                      # Messpunkte im angezeigten Endzustand, vor dem ersten Regler-Zug
    n0 = len(w.messpunkte())
    dlg = MessreiheDialog(w)
    dlg.show()
    for i in range(dlg.groessen_liste.count()):
        dlg.groessen_liste.item(i).setCheckState(Qt.Checked if dlg.groessen_liste.item(i).data(Qt.UserRole) == T.VM else Qt.Unchecked)
    D = dlg.vorschau()
    check("A2: Messreihe liefert Werte je Stellung", D is not None)
    check("A2: Messpunkte nach dem Sammeln der Messreihe noch da", len(w.messpunkte()) == n0, f"{len(w.messpunkte())} von {n0}")
    if D is None:
        return w
    voll = w._wg_voll()
    folge0 = w._st_folge0(voll)
    stell = [b for b in folge0 if b["art"] == "stellung"]
    wahl = [stell[i] for i in sorted({len(stell) // 4, len(stell) // 2, 3 * len(stell) // 4, 1})]
    texte, abw, ok_n = [], 0.0, True
    for k_, x in enumerate(wahl):
        pos = w._st_position(folge0, x)
        w.stellung_slider.setValue(pos)
        M.pump(12)
        if k_ == 0:
            check("A2 (MP1-Rest): Messpunkte bleiben nach dem ersten Zug des Reglers (Stellungen erfassen) stehen",
                  len(w.messpunkte()) == n0, f"{n0} → {len(w.messpunkte())}")
        ok_n = ok_n and len(w.messpunkte()) == n0
        for p in range(len(w.messpunkte())):
            pk = w._mess_eintraege[p]["punkt"]
            t_ = pk.get("text_bild", pk["wert_text"])
            soll = D["punkte"][p]["werte"]["Spannung Von-Mises"].get((x["k"], "st", x["j"]))
            texte.append((pos, p, t_, None if soll is None else round(soll, 4)))
            if soll is not None:
                abw = max(abw, max(0.0, abs(float(t_) - soll) - 0.006) / max(abs(soll), 1e-6))
    print("  Messpunkte (Reglerstellung, Punkt, Anzeige, Messreihe):", texte, flush=True)
    check("A2 (MP1-Rest): Messpunkte bleiben bei jedem Wechsel der Stellung stehen", ok_n and n0 == 2)
    check("A2 (MP1-Rest): Werte je Stellung = Messreihe (≤ 0,1 % + Rundung auf 2 Stellen)", abw <= 1e-3, f"größte Abweichung {abw:.2e}")
    verschieden = len({t[2] for t in texte if t[1] == 0}) > 1
    check("A2 (MP1-Rest): die Werte ändern sich mit der Stellung (kein Festhalten des alten Werts)", verschieden)
    # Wechsel des Exact-Inkrements über die Anzeige (Auswahl in der Liste, falls vorhanden) – Punkte und Werte des neuen Inkrements
    w._praezise_inkr = int(wahl[-1]["e"]["exact_inkr"])
    w.update_results_visualization()
    M.pump(12)
    w2 = [float(w._mess_eintraege[p]["punkt"]["wert_text"]) for p in range(len(w.messpunkte()))]
    soll2 = [D["punkte"][p]["werte"]["Spannung Von-Mises"].get((wahl[-1]["k"], "st", wahl[-1]["j"])) for p in range(len(w2))]
    check("A2 (MP1-Rest): Inkrement über die Anzeige gewechselt: Punkte da, Werte = Messreihe",
          len(w.messpunkte()) == n0 and all(s is not None and abs(a - s) <= 0.006 + 1e-3 * abs(s) for a, s in zip(w2, soll2)),
          f"Anzeige {w2}, Messreihe {[None if s is None else round(s, 3) for s in soll2]}")
    w._praezise_inkr = None
    w.update_results_visualization()
    dlg.close()
    return w


def obere_marke(w):
    """Beschriftung des Feldes über der Skala der Legende (Ergebnisbalken) und Skala des Mappers."""
    texte = []
    for bar in getattr(w.plotter.scalar_bars, "_scalar_bar_actors", {}).values():
        if bar.GetDrawAboveRangeSwatch():
            texte.append(str(bar.GetAboveRangeAnnotation()))
    rng = tuple(round(float(x), 6) for x in w.actors["results"][0].mapper.scalar_range)
    return texte, rng


def teil_c(w):
    """C (AB1-Rest): Legende Kontaktdruck – Marke „über …“ passt zur Skala (vorher: Leiste bis 100, Marke „über 200“)."""
    print("== C: Legende „über …“", flush=True)
    namen = [w.result_combo.itemText(i) for i in range(w.result_combo.count())]
    kd = next((n for n in namen if "Kontaktdruck" in n), None)
    check("C: Exact-Ergebnis hat die Größe Kontaktdruck", kd is not None, str(namen[:6]))
    if kd is None:
        return
    w.clear_measurements()
    w.result_combo.setCurrentText(kd)
    M.pump(12)
    w.use_custom_clim.setChecked(True)
    M.pump(8)
    w.clim_min.setValue(0.0)
    w.clim_max.setValue(200.0)
    w._clim_eingegeben()
    w._praezise_anz_key = None                                   # Neuaufbau der Ansicht wie nach einem Wechsel: Marke aus der Skala
    w.update_results_visualization()
    M.pump(12)
    t1, r1 = obere_marke(w)
    check("C: Skala 0 … 200: Marke „über 200“, Leiste bis 200", bool(t1) and all("200" in t for t in t1) and r1 == (0.0, 200.0), f"{t1} {r1}")
    w.clim_max.setValue(100.0)
    w._clim_eingegeben()
    M.pump(10)
    t2, r2 = obere_marke(w)
    check("C (AB1-Rest): Skala auf 0 … 100 geändert: Marke „über 100“ (nicht mehr „über 200“), Leiste bis 100",
          bool(t2) and all("100" in t and "200" not in t for t in t2) and r2 == (0.0, 100.0), f"{t2} {r2}")
    w.clim_min.setValue(10.0)
    w._clim_eingegeben()
    M.pump(10)
    bars = list(getattr(w.plotter.scalar_bars, "_scalar_bar_actors", {}).values())
    unten = [str(b.GetBelowRangeAnnotation()) for b in bars if b.GetDrawBelowRangeSwatch()]
    check("C (AB1-Rest): Untergrenze 10: Marke „unter 10“", bool(unten) and all("10" in t for t in unten), str(unten))
    w.use_custom_clim.setChecked(False)
    M.pump(10)
    w.result_combo.setCurrentText(T.VM)
    M.pump(10)


def bild_vm(surf, pfad, titel, bereich=None):
    """Von-Mises-Schnittbild der Ergebnisfläche (PyVista offscreen wie tests/bilder_pr6.py), Skala manuell sinnvoll."""
    import pyvista as pv
    anz = next((n for n in surf.point_data.keys() if "Von-Mises" in str(n)), None)
    if anz is None:
        return
    v = np.asarray(surf.point_data[anz], dtype=np.float64)
    v = v[np.isfinite(v)]
    clim = bereich or (0.0, float(np.percentile(v, 99.5)) if len(v) else 1.0)
    pl = pv.Plotter(off_screen=True, window_size=(1000, 700))
    pl.add_mesh(surf, scalars=anz, clim=clim, cmap="turbo", show_edges=False,
                scalar_bar_args={"title": "Von-Mises (MPa)", "n_labels": 5})
    pl.add_text(titel, font_size=10)
    pl.camera_position = "iso"
    pl.render()
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    pl.screenshot(pfad)
    pl.close()


def teil_d():
    """D (RE1-Rest N120): Bericht eines ECHTEN Teilergebnisses. Exact-Rechnung P18 (Kopie) im Programm gestartet und über den
    Abbruchknopf beendet, 110 s nachdem ccx rechnet; dann das Teilergebnis anzeigen und den Bericht prüfen.
    Dauer: Rapid-Vorlauf (GPU) + ccx bis Lastschritt 2, geschätzt 4–6 min."""
    from src.postprocessing import bericht as BER
    import tempfile
    print("== D: Teilergebnis (Exact, abgebrochen)", flush=True)
    w, meld = T.starte("praezise")
    w.show()
    M.pump(10)
    t0 = time.time()
    w.on_solve()
    gestoppt = False
    letzte, t_ccx = 0.0, None
    while getattr(w, "_praezise_laeuft", False) and time.time() - t0 < 1500:
        M.pump(4)
        time.sleep(0.2)
        tg = getattr(w, "_teil_gemeldet", None)
        if tg is not None and t_ccx is None:
            t_ccx = time.time()
        if not gestoppt and t_ccx is not None and time.time() - t_ccx >= 110 and w._praezise_fenster is not None:
            print(f"  Abbruch bei {tg} nach {time.time() - t0:.0f} s", flush=True)
            w._praezise_fenster.abbruch.set()
            gestoppt = True
        if time.time() - letzte > 30:
            letzte = time.time()
            print(f"  … {time.time() - t0:.0f} s, Stand {tg}", flush=True)
    M.pump(20)
    print(f"  Rechnung beendet nach {time.time() - t0:.0f} s, abgebrochen: {gestoppt}", flush=True)
    pe = w.praezise_ergebnis
    teil = pe is not None and any("Teilergebnis" in str(h) for h in pe.hinweise)
    check("D: abgebrochene Exact-Rechnung liefert ein Teilergebnis (Hinweis „Teilergebnis“)", gestoppt and teil,
          f"abgebrochen {gestoppt}, Hinweise {pe.hinweise if pe is not None else None}")
    if not teil:
        return
    d = BER.sammle(w)
    r = d["rechnung"]
    check("D (N120): Rechenzeit nicht erfasst (kein 0,0 s)", r["dauer_s"] is None, f"dauer_s {r['dauer_s']}")
    check("D (N120): Rechnung gilt nicht als konvergiert", r["konvergiert"] is False)
    check("D (N120): Kontaktkräfte entfallen", d["kontaktkraefte"] == [], f"{len(d['kontaktkraefte'])} Zeilen")
    check("D (N120): Lagerkräfte entfallen", d["lager"] == [], f"{len(d['lager'])} Zeilen")
    check("D (N120): Kraftbilanz „unbestimmt“, keine „0 N“-Behauptung", d["bilanz"]["unbestimmt"] is True and not d["bilanz"]["vorhanden"])
    ordner = tempfile.mkdtemp(prefix="fem_rw1_bericht_")
    pdf = os.path.join(ordner, "teilergebnis.pdf")
    try:
        BER.erstelle_praezise(w, pdf, html_daneben=True)
    except Exception as e:                                        # noqa: BLE001
        print("  Bericht:", repr(e), flush=True)
    html = os.path.join(ordner, "teilergebnis.html")
    text = open(html, encoding="utf-8").read() if os.path.isfile(html) else ""
    check("D (N120): Bericht (PDF und HTML) wurde erstellt", os.path.isfile(pdf) and os.path.getsize(pdf) > 5000 and bool(text),
          f"{os.path.getsize(pdf) if os.path.isfile(pdf) else 0} Byte")
    check("D (N120): Bericht zeigt Rechenzeit „nicht erfasst“", "nicht erfasst" in text)
    i3 = text.find(">3 Ergebnisse<")                              # BF4/N195: Teilergebnis fett, direkt am Anfang der Ergebnisse
    check("D (N195): Bericht nennt „TEILERGEBNIS“ fett im Kopf und am Anfang der Ergebnisse",
          0 < text.find("<b>TEILERGEBNIS") < i3 and 0 < text.find("<b>TEILERGEBNIS", i3) - i3 < 200)
    check("D (N120): Bericht zeigt Kraftbilanz „unbestimmt“ und nicht „0,0 s“", "unbestimmt" in text and "0,0 s" not in text)
    BILDER_ = os.path.join(ROOT, "screenshots", "ergebnisse")
    if w.result_surface is not None:
        bild_vm(w.result_surface, os.path.join(BILDER_, "RW1_N120_teilergebnis_vonmises.png"),
                "Teilergebnis (abgebrochen) – Von-Mises")
    if os.path.isfile(pdf):
        import shutil
        shutil.copy(pdf, os.path.join(BILDER_, "RW1_N120_teilergebnis_bericht.pdf"))
    w._wg_cache = None


def main():
    if "--teil" in ARGV:                                           # Teil D (GPU-Vorlauf + ccx, ~5 min)
        teil_d()
        print("\nGESAMT:", "ALLE PASS" if T.ok else "FEHLER", flush=True)
        os._exit(0 if T.ok else 1)
    nur_c = "--nur-c" in ARGV
    if nur_c:
        w, _m = T.starte("praezise")
        w.show()
        M.pump(10)
        if "--vorher" in ARGV:                                   # Nachweis des Fehlers: Anpassung der Marke abschalten
            w._legende_grenzen_neu = lambda *_a: None
        teil_c(w)
    else:
        w = teil_a()
        teil_c(w)
    print("\nGESAMT:", "ALLE PASS" if T.ok else "FEHLER", flush=True)
    os._exit(0 if T.ok else 1)


if __name__ == "__main__":
    main()
