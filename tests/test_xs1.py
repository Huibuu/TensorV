# testart: gpu
"""Paket XS1 (Runde P Teil 2 Welle 3, v5.3.79; Nutzerprüfung NP1 B7 Teil 1b: N96, N99, N100, N97). Aufruf:
    venv\\Scripts\\python.exe tests\\test_xs1.py            (~7 min: Teil A rechnet P18 in Exact, GPU + CalculiX)
    venv\\Scripts\\python.exe tests\\test_xs1.py --ohne-ccx (~20 s: nur Teil 0)

  0  ohne Rechnung: Inkremente → Stellungen (Auswahl gleichmäßig über die Zeit, Schrittenden ausgenommen, höchstens 60),
     Herkunft „exact“, Ausgabe je Inkrement in der Eingabedatei OHNE andere Schrittweite, Hinweis „ein Schritt“ entfällt
     bei einem Lastschritt, Auswahl der Zwischenschritte aus gelesenen Inkrementen (schlank, Schrittenden voll)
  A  Referenz P18_Schnapphaken (Kopie, 1 Lastschritt, Exact wie im Programm; fehlt <Referenzordner>\\P18_Schnapphaken: SKIP):
     N96  ≥ 20 Stellungen, Regler und Abspielen im Abspielfenster, Kontaktdruck in einer Stellung an der Rampe > 0 (gerechnet,
          nicht interpoliert), Σ Druck × Fläche ≈ Normalkraft ± 5 %, Endergebnis wie vor XS1 (≤ 0,1 %), kein Hinweis „ein Schritt“
"""
import json
import os
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from prozessende import beenden                                      # noqa: E402 – RR1: Ende ohne Absturz in ExitProcess (Exit 3221225477)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import numpy as np                                                                           # noqa: E402

ok = True
n_pass = n_fail = 0


def check(name, cond, info=""):
    global ok, n_pass, n_fail
    ok &= bool(cond)
    if cond:
        n_pass += 1
    else:
        n_fail += 1
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from PySide6.QtCore import QSettings                                                         # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox                            # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                         # noqa: E402
from src.postprocessing import stellungen as ST                                              # noqa: E402
from src.praezise import rechnung as R                                                       # noqa: E402
from src.postprocessing import praezise_auswertung as PA_                                    # noqa: E402

REFERENZ = r"<Referenzordner>\P18_Schnapphaken"
# Endwerte P18 Exact vor XS1 (Code 1ceb655, tests/messung_xs1.py, 18.11.2026; Doku 33 „## XS1“). vm_max neu 0,2909308
# (KR4-Stand, Doku 33 „KR4“ Nr. 16: andere Inkrementfolge des Vorlaufs, gleicher Endzustand; Entscheid,
# bestätigt; vorher 0,2884809). Toleranz 0,1 % unverändert
VORHER = {"vm_max": 0.2909308, "u_max": 5.0, "fn": 0.0}


def pump(n=8):
    for _ in range(n):
        app.processEvents()


# ------------------------------------------------------------------------------------------------ 0 ohne Rechnung
print("== 0  ohne Rechnung", flush=True)
ink = []
for i in range(1, 101):                                    # 100 Inkremente in Schritt 1, Ende bei Zeit 1,0
    ink.append({"schritt": 1, "inkrement": i, "zeit": i / 100.0, "displacements": np.zeros((4, 3)),
                "contact_summary": [{"normal_force": float(i), "friction_force": 0.2 * i}]})
voll = ST.exact_stellungen(ink, 1)
st = voll["stellungen"]
zeiten = [e["zeit"] for e in st]
check("N96 Stellungen aus Inkrementen: höchstens 60, Schrittende ausgenommen, aufsteigend, gleichmäßig verteilt",
      len(st) == ST.EXACT_STELLUNGEN_MAX and max(zeiten) < 1.0 and zeiten == sorted(zeiten)
      and max(np.diff(zeiten)) <= 0.03 and voll.get("exact") and voll["schritte"] == [],
      f"{len(st)} Stellungen, Abstand max {max(np.diff(zeiten)):.3f}")
check("N96 Stellung: Teilschritt j von n, Anteil, Normal-/Reibkraft aus dem Inkrement",
      st[0]["teil"] == 1 and st[0]["n_teil"] == len(st) + 1 and abs(st[0]["anteil"] - st[0]["zeit"]) < 1e-12
      and abs(st[0]["normalkraft"] - 100 * st[0]["zeit"]) < 1e-9 and abs(st[0]["reibkraft"] - 20 * st[0]["zeit"]) < 1e-9)
check("N96 Herkunft der Farbe „exact“ nur für gespeicherte Größen (Verschiebung ja, Spannung XX nein, abgeleitete ja)",
      ST.quelle(st[0], "Verschiebung Z (mm)") == "exact" and ST.quelle(st[0], "Spannung XX (MPa)") is None
      and ST.quelle(st[0], "Kontaktspalt (mm)") is None and ST.quelle(st[0], "Kontaktstatus") == "exact")
for pf_ in ink:
    pf_["nodal_contact_pressure"] = np.zeros(4)
voll = ST.exact_stellungen(ink, 1)
folge = ST.wiedergabefolge(voll, 0, nur_gerechnet="Kontaktdruck (MPa)")
folge_xx = ST.wiedergabefolge(voll, 0, nur_gerechnet="Spannung XX (MPa)")
check("N96 Wiedergabe ohne Zwischenbilder: alle Exact-Stellungen + Lastschritt (Spannung XX nur Lastschritt)",
      len(folge) == 61 and folge[-1]["art"] == "voll" and all(b["art"] == "stellung" for b in folge[:-1])
      and [b["art"] for b in folge_xx] == ["voll"])
ink2 = [{"schritt": k, "inkrement": j, "zeit": k - 1 + j / 4.0, "displacements": np.zeros((4, 3))}
        for k in (1, 2) for j in (1, 2, 3, 4)]
v2 = ST.exact_stellungen(ink2, 2)
check("N96 zwei Lastschritte: je Schritt 3 Stellungen (Ende ausgenommen), Stellungen vor dem Lastschritt",
      [len(s["stellungen"]) for s in v2["schritte"]] == [3] and len(v2["stellungen"]) == 3
      and [e["teil"] for e in v2["stellungen"]] == [1, 2, 3])
check("N96 nur Schrittenden (linear) → keine Stellungen", ST.exact_stellungen(
    [{"schritt": 1, "inkrement": 1, "zeit": 1.0}], 1) is None and ST.exact_stellungen([], 1) is None)
# Auswahl in der Rechnung: frd-Blöcke, Zwischenschritte aus gelesenen Inkrementen
bl = [{"schritt": 1, "inkrement": i, "zeit": i / 200.0, "name": n} for i in range(1, 201) for n in ("DISP", "STRESS")]
gew = R._stellungen_waehlen(bl)
schl = sorted({(b["schritt"], b["inkrement"]) for b in gew})
check("N96 Lesen: höchstens 60 Inkremente + Schrittende, alle Größen je gewähltem Inkrement",
      len(schl) == R.STELLUNGEN_MAX + 1 and (1, 200) in schl and len(gew) == 2 * len(schl), f"{len(schl)}")
# SI1 (19.11.): die Zwischenschritte behalten seit SI1 alle Spannungs-/Dehnungskomponenten (Schnittfläche mit Innenwerten);
# weggelassen werden weiter Felder, die keine Stellung braucht (hier die Wärmestromdichte)
pfs = [{"schritt": 1, "zeit": i / 80.0, "displacements": np.ones((3, 3)), "nodal_stress_xx": np.ones(3),
        "nodal_heat_flux": np.ones(3), "nodal_stress_vm": np.ones(3), "contact_summary": []} for i in range(1, 81)]
aus = R._stellungen_auswahl(pfs, [pfs[-1]])
innen = [p for p in aus if p is not pfs[-1]]
check("N96 Zwischenschritte schlank (nur Anzeigefelder, float32), Schrittende unverändert voll; SI1: Spannungskomponenten bleiben",
      len(innen) == R.STELLUNGEN_MAX and all("nodal_heat_flux" not in p and "nodal_stress_xx" in p
                                             and p["displacements"].dtype == np.float32 and p.get("stellung") for p in innen)
      and "nodal_heat_flux" in pfs[-1] and pfs[-1]["displacements"].dtype == np.float64 and aus[-1] is pfs[-1])
check("N96 ohne Zwischenschritte (nur Schrittenden) → leere Liste", R._stellungen_auswahl([pfs[-1]], [pfs[-1]]) == [])
# Eingabedatei: Ausgabe je Inkrement, Schrittweite wie ohne Zwischenschritte
from src.praezise import inp_schreiben as I                                                  # noqa: E402
quelle_inp = open(I.__file__, encoding="utf-8").read()
check("N96 Eingabedatei: FREQUENCY=1 mit Zwischenschritten, Schrittweite hängt nur an „alle Inkremente“",
      "je_inkrement = a.ausgabe.inkremente == \"alle\" or bool(getattr(a.ausgabe, \"stellungen\", False))" in quelle_inp
      and "NL_INKREMENT_VERLAUF if a.ausgabe.inkremente == \"alle\"" in quelle_inp)
from src.praezise.auftrag import Ausgabe                                                     # noqa: E402
check("N96 Zwischenschritte standardmäßig an (Anwender: immer, wenn es kaum länger dauert)", Ausgabe().stellungen is True)

if "--ohne-ccx" in sys.argv:
    print(f"\n{n_pass} PASS, {n_fail} FAIL")
    print("ALLE PASS" if ok else "FEHLER", flush=True)
    beenden(0 if ok else 1)

# ------------------------------------------------------------------------------------------------ A Referenz P18 Exact
print("== A  P18_Schnapphaken Exact (1 Lastschritt)", flush=True)
if not os.path.isdir(REFERENZ):
    print(f"SKIP A: Referenzprojekt {REFERENZ} fehlt (Nutzerprojekt, nicht im Repository)", flush=True)
else:
    work = tempfile.mkdtemp(prefix="fem_xs1_")
    _ini = QSettings(os.path.join(work, "recent.ini"), QSettings.IniFormat)
    M.MainWindow._recent_settings = staticmethod(lambda: _ini)
    meld = []
    for n_ in ("warning", "critical", "information"):
        setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: meld.append((_n, a[1], str(a[2])[:200]))))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QDialog.exec = lambda self_, *a, **k: int(QDialog.Rejected)
    ziel = os.path.join(work, "P18")
    os.makedirs(ziel)
    for f in os.listdir(REFERENZ):
        if os.path.isfile(os.path.join(REFERENZ, f)):
            shutil.copy2(os.path.join(REFERENZ, f), ziel)
    pj = os.path.join(ziel, [f for f in os.listdir(ziel) if f.endswith(".json")][0])
    w = M.MainWindow()
    w.resize(1500, 900)
    w.show()
    pump(10)
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    w.load_project_file(pj)
    pump(10)
    t0 = time.perf_counter()
    w.on_solve_praezise()
    # EX6 (Anwenderwunsch): ohne Zeitgrenze – mit feiner Kontaktrundung rechnet P18 Grob ≈ 1 h und mehr
    # (vorher Abbruch nach 3600 s); Hänger fängt die Suite nicht mehr ab (run_validation.OHNE_ZEITLIMIT)
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
    pump(20)
    dt = time.perf_counter() - t0
    pe = w.praezise_ergebnis
    check("Exact-Rechnung fertig", pe is not None, f"{dt:.0f} s, {meld[-2:]}")
    if pe is not None:
        print(f"Rechnung {dt:.1f} s (ccx {pe.lastfall().zeit_s:.1f} s)", flush=True)
        if os.environ.get("XS1_ERGEBNIS"):          # Ergebnis für Schnittbilder sichern (Ordner, wird angelegt)
            w._praezise_ergebnis_speichern(pj)
            shutil.copytree(w._praezise_ordner(pj), os.environ["XS1_ERGEBNIS"], dirs_exist_ok=True)
            print("Ergebnis gesichert:", os.environ["XS1_ERGEBNIS"], flush=True)
        lr = pe.lastfall()
        voll = w._wg_voll()
        n_st = ST.gesamtzahl(voll)
        check("N96 Exact zeigt Zwischenschritte: ≥ 20 Stellungen bei einem Lastschritt", n_st >= 20 and len(lr.schritte) == 1,
              f"{n_st} Stellungen, {len(lr.inkremente)} Inkremente")
        check("N96 kein Hinweis „ein Schritt nicht angewendet“ bei einem Lastschritt",
              not any("ein Schritt" in h or "einem Schritt rechnen" in h for h in pe.hinweise + lr.hinweise))
        f = lr.felder
        # ohne Kontaktkraft am Ende steht „keine Angabe“ (NaN) in der Zusammenfassung – das ist 0 N
        fn_end = sum(float(np.nan_to_num(z.get("normal_force") or 0.0)) for z in f.get("contact_summary") or [] if z)
        werte = {"vm_max": float(np.nanmax(f["nodal_stress_vm"])),
                 "u_max": float(np.nanmax(np.linalg.norm(f["displacements"], axis=1))), "fn": fn_end}
        print("Endwerte:", werte, flush=True)
        for k_, v_ in werte.items():
            if VORHER.get(k_) is not None:
                ref = VORHER[k_]
                check(f"N96 Endergebnis unverändert: {k_} {v_:.6g} gegen {ref:.6g} (≤ 0,1 %)",
                      abs(v_ - ref) <= 1e-3 * max(abs(ref), 1e-9) or (abs(ref) < 1e-6 and abs(v_) < 1e-6))
        # Stellung an der Rampe: größte Normalkraft
        st = [x["e"] for x in ST.wiedergabefolge(voll, 0) if x["art"] == "stellung"]
        e_max = max(st, key=lambda e: e.get("normalkraft") or 0.0)
        pf = lr.inkremente[e_max["exact_inkr"]]
        from src.praezise import kontakt as KT
        paare = KT.paare(pe.netz, pe.auftrag)
        integral = sum(KT.druck_integral(pf["nodal_contact_pressure"], pe.netz.quadratur(p.flaechen_neben)) for p in paare)
        fn = float(e_max.get("normalkraft") or 0.0)
        check("N96 Kontaktdruck in der Rampen-Stellung > 0 (gerechnet)",
              fn > 0 and float(np.nanmax(pf["nodal_contact_pressure"])) > 0,
              f"Stellung {e_max['teil']}: Normalkraft {fn:.3f} N, Druck max {float(np.nanmax(pf['nodal_contact_pressure'])):.3f} MPa")
        check("N96 Σ Druck × Fläche ≈ Normalkraft ± 5 % (Rampen-Stellung)",
              fn > 0 and abs(integral - fn) <= 0.05 * fn, f"∫p dA {integral:.4f} N gegen {fn:.4f} N "
              f"({100 * (integral / fn - 1) if fn else float('nan'):+.1f} %)")
        # N99/N100: Spalt und Status nur an Nebenknoten mit gegenüberliegender Kontaktfläche (oder Druck)
        netz = pe.netz
        nk = np.unique(np.concatenate([netz.tri6(p.flaechen_neben).ravel() for p in paare]))
        teil_kn = PA_.knoten_teil(netz)
        block = np.where(teil_kn == paare[0].haupt_teil)[0]
        # Rastfläche: Fläche des Hakens, die keine Kontaktfläche ist und zum Block hin zeigt (Normale −x)
        rast = [fl for fl in range(len(netz.flaechen_tri)) if len(netz.flaechen_tri.get(fl, ())) and fl not in paare[0].flaechen_neben
                and np.all(teil_kn[np.unique(netz.tri6([fl]))] == paare[0].neben_teil)
                and np.ptp(netz.knoten[np.unique(netz.tri6([fl])), 0]) < 1e-6           # Ebene x = konst. (quer zur Schubrichtung)
                and netz.knoten[np.unique(netz.tri6([fl])), 0].min() > 10]              # an der Nase, nicht am Fuß
        rast_kn = np.unique(netz.tri6(rast)) if rast else np.zeros(0, np.int64)
        for titel, pf_ in (("Ende", f), (f"Stellung {e_max['teil']}", pf)):
            gap = np.asarray(pf_["nodal_contact_gap"], float)
            st_ = np.asarray(pf_["nodal_contact_status"], float)
            pr_ = np.nan_to_num(np.asarray(pf_["nodal_contact_pressure"], float))
            check(f"N99 Kontaktspalt ({titel}): nur am Haken mit gegenüberliegender Blockfläche, nicht am Block, nicht überall",
                  not np.isfinite(gap[block]).any() and 0 < np.isfinite(gap).sum() < 0.5 * len(nk),
                  f"{int(np.isfinite(gap).sum())} Knoten (Kontaktflächen {len(nk)}), Block {int(np.isfinite(gap[block]).sum())}, "
                  f"Spalt {np.nanmin(gap):.4g} … {np.nanmax(gap):.4g} mm")
            check(f"N100 Kontaktstatus ({titel}): nur auf Kontaktflächen mit Gegenüber, jeder Druckknoten behält seinen Status",
                  np.isfinite(st_).sum() <= np.isfinite(gap[nk]).sum() and np.all(st_[pr_ > 0] >= 1)
                  and not np.isfinite(st_[np.setdiff1d(np.arange(len(st_)), nk)]).any(),
                  f"{int(np.isfinite(st_).sum())} Knoten mit Status, {int(np.sum(pr_ > 0))} Druckknoten")
        g_end = np.asarray(f["nodal_contact_gap"], float)[rast_kn]
        check("N99 Rastfläche (keine Kontaktfläche) zeigt am Ende den Spalt zum Block (Anwender: „da fehlt auch eine Fläche“)",
              len(rast_kn) and np.isfinite(g_end).sum() >= 0.3 * len(rast_kn) and 0.2 < float(np.nanmin(g_end)) < 1.0,
              f"Flächen {rast}, {int(np.isfinite(g_end).sum())}/{len(rast_kn)} Knoten, "
              f"{np.nanmin(g_end) if np.isfinite(g_end).any() else float('nan'):.3f} … "
              f"{np.nanmax(g_end) if np.isfinite(g_end).any() else float('nan'):.3f} mm")
        # Anzeige: Kontaktdruck, Regler auf die Rampen-Stellung
        w.result_combo.setCurrentText("Kontaktdruck (MPa)")
        pump(10)
        folge0 = w._st_folge0(voll)
        pos = next(i for i, b in enumerate(folge0) if b["art"] == "stellung" and b["e"] is e_max)
        af = w.abspiel_fenster
        w.schritt_abspiel_btn.click()
        pump(10)
        w.schritt_abspiel_btn.setChecked(False)
        pump(5)
        check("N96 Abspielfenster: Regler mit allen Stellungen + Lastschritt", af.isVisible()
              and w.stellung_slider.maximum() + 1 == len(folge0) and len(folge0) == n_st + 1,
              f"Regler {w.stellung_slider.maximum() + 1}, Folge {len(folge0)}")
        t1 = time.perf_counter()
        w.stellung_slider.setValue(pos)
        pump(10)
        t_erf = time.perf_counter() - t1
        sw = w._st_aktiv()
        werte_bild = None
        if sw is not None:
            werte_bild = np.asarray(sw["spiel"].point_data[sw["c"]["anz"]], dtype=float)
        txt = w.plotter.renderer.actors.get("wiedergabe_text")
        txt = " ".join((txt.GetText(i) or "") for i in range(4)) if txt is not None else ""
        check("N96 Stellung im Bild: Kontaktdruck gerechnet (> 0, wie im Inkrement), Beschriftung „gerechnet (Exact …)“",
              werte_bild is not None and abs(float(np.nanmax(werte_bild)) - float(np.nanmax(pf["nodal_contact_pressure"])))
              <= 0.02 * float(np.nanmax(pf["nodal_contact_pressure"])) and "gerechnet (Exact" in txt,
              f"Bild max {np.nan if werte_bild is None else float(np.nanmax(werte_bild)):.4g} MPa, Inkrement "
              f"{float(np.nanmax(pf['nodal_contact_pressure'])):.4g} MPa, Vorbereitung {t_erf:.1f} s, Text {txt[:80]!r}")
        check("N97 nie negative Größen an der Fläche ≥ 0 (vorher Kontaktdruck −2,57 MPa durch Überschwingen)",
              werte_bild is not None and float(np.nanmin(werte_bild)) >= 0.0,
              f"min {np.nan if werte_bild is None else float(np.nanmin(werte_bild)):.4g}")
        # Abspielen bis zum Ende
        gezeigt = []
        _orig = w._wg_bild
        w._wg_bild = lambda w_, b, render=True: (gezeigt.append(b["art"]), _orig(w_, b, render))[1]
        af.bereich_alles()
        w.stellung_slider.setValue(0)
        pump(3)
        w.schritt_abspiel_btn.click()
        t1 = time.perf_counter()
        while w.schritt_abspiel_btn.isChecked() and time.perf_counter() - t1 < 120:
            app.processEvents()
            time.sleep(0.01)
        w._wg_bild = _orig
        check("N96 Abspielen zeigt alle Stellungen und hält am Ende an",
              gezeigt.count("stellung") >= n_st and not w.schritt_abspiel_btn.isChecked(),
              f"{gezeigt.count('stellung')} Stellungen, {gezeigt.count('voll')} Lastschritte gezeigt")
        af.schliessen()
        pump(5)
        check("Keine Fehlermeldung", not [m for m in meld if m[0] == "critical"], str(meld[:3]))
        # B (XS1-Nachtrag, Anwender): Abbruch durch den Anwender früh im einen Lastschritt (hier bei 20 %; das Programm hat
        # keine Schwelle – angeboten wird, sobald ein Zwischenschritt gerechnet ist) → Teilergebnis bis dorthin angeboten/gezeigt
        print("== B  Abbruch bei 20 % (Teilergebnis)", flush=True)
        fragen_b = []
        QMessageBox.question = staticmethod(lambda *a, **k: (fragen_b.append((a[1], str(a[2]))), QMessageBox.Yes)[1])
        w.praezise_ergebnis = None
        w._praezise_netz_fertig = None
        echt_fs = w._praezise_fortschritt
        abgebrochen = []

        def fs_(f, _echt=echt_fs):
            _echt(f)
            # nur im Lauf von CalculiX (konvergierte Inkremente gezählt), nicht im Rapid-Vorlauf (meldet ebenfalls „rechnen“)
            if (f.phase == "rechnen" and (f.inkremente_fertig or 0) >= 1 and (f.anteil or 0.0) >= 0.2 and not abgebrochen
                    and w._praezise_fenster is not None):
                abgebrochen.append(float(f.anteil))
                w._praezise_fenster.abbruch.set()
        w._praezise_fortschritt = fs_
        t0 = time.perf_counter()
        w.on_solve_praezise()
        while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
            app.processEvents()
            time.sleep(0.05)
            if time.perf_counter() - t0 > 3600:
                break
        pump(20)
        w._praezise_fortschritt = echt_fs
        pe_b = w.praezise_ergebnis
        print(f"Abbruch bei {abgebrochen} nach {time.perf_counter() - t0:.0f} s; Fragen {[q[0] for q in fragen_b]}", flush=True)
        check("Abbruch: Frage „bisherige Zwischenschritte anzeigen?“ kommt", abgebrochen and any(
            "Zwischenschritte" in q[1] for q in fragen_b), str(fragen_b[-1:])[:300])
        voll_b = w._wg_voll() if pe_b is not None else None
        lr_b = pe_b.lastfall() if pe_b is not None else None
        anteil_b = float(lr_b.schritte[-1].get("zeit") or 0.0) if lr_b is not None else 0.0
        check("Abbruch bei 20 %: Teilergebnis bis zum Abbruch mit Zwischenschritten, als Teilergebnis beschriftet",
              lr_b is not None and 0.15 <= anteil_b < 1.0 and ST.gesamtzahl(voll_b) >= 3
              and any("Teilergebnis bis" in h for h in lr_b.hinweise),
              f"Ende bei {anteil_b:.3f}, {ST.gesamtzahl(voll_b)} Stellungen, Hinweise {[h[:60] for h in (lr_b.hinweise if lr_b else [])][:2]}")
        if lr_b is not None:
            v_end = float(np.nanmax(lr_b.schritte[-1]["nodal_stress_vm"]))
            check("Abbruch: letzter gerechneter Stand vollständig (Spannungskomponenten vorhanden, Von-Mises > 0)",
                  "nodal_stress_xx" in lr_b.schritte[-1] and v_end > 0, f"Von-Mises max {v_end:.3f} MPa")
    w.close()
    shutil.rmtree(work, ignore_errors=True)

print(f"\n{n_pass} PASS, {n_fail} FAIL")
print("ALLE PASS" if ok else "FEHLER", flush=True)
beenden(0 if ok else 1)
