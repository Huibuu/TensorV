# testart: gpu
"""Konvergenzstudie (Paket C1 – dokumentation/45_konvergenzstudie.md).
Aufruf: venv\\Scripts\\python.exe tests\\test_konvergenz.py      (GPU; läuft in der Validierungs-Suite mit)

  1) Auswertung an synthetischen Reihen (CPU): Ordnung, Richardson, GCI, alle Einstufungen, Grenzfälle.
  2) T01 Zugstab: alle Stufen gleich (σ_xx = F/A, u_x = F·l/(E·A) exakt) → „konvergiert“, Extrapolation = Sollwert.
  3) H3 Lochplatte (Kerbradius 8 Voxel in der feinsten Stufe, Heywood): Extrapolation gegen den Sollwert ±5 %.
  4) Singularität: L-Winkel mit scharfer Innenkante, Spannungsmaximum wächst mit jeder Stufe → „Singularität“, keine Zahl.
  5) Abbruch über das Abbruch-Flag (K1) mitten in der Rechnung; Voranschlag (plan) ohne Rechnung.
Gerechnet wird über die Python-Schnittstelle, also über das echte Programm (MainWindow ohne Fenster, wie im GUI).

Auflösungen (Rechenzeit klein halten): T01 200/133/89 (80 000 … 8 000 Voxel, wenige Sekunden); H3 Stufen 200/400/800 mit
Faktor 2 (feinste 10 Mio. Voxel, 8 Voxel über den Kerbradius, ca. 70 s; die Stufen davor 3 s und 12 s); L-Winkel 60/90/135
(unter 50 000 Voxel).
"""
import json
import math
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")        # Schrift für die Bildschirmfotos (offscreen hat keine)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np                                                      # noqa: E402
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ok = True
UEBERSPRUNGEN = []


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src.postprocessing import konvergenz as KV                         # noqa: E402

# ---------------------------------------------------------------------------------------------------------------------
# 1) Auswertung an synthetischen Reihen (CPU)
# ---------------------------------------------------------------------------------------------------------------------
H = [0.5, 1.0, 2.0]                                                     # Voxelgröße, fein → grob (Verhältnis 2)
a = KV.auswerten_reihe(H, [100 + 3 * h ** 2 for h in H])
check("Reihe p = 2 (exakt quadratisch): Ordnung 2,00, Extrapolation 100,000",
      a["einstufung"] == KV.KONVERGIERT and abs(a["p"] - 2.0) < 1e-6 and abs(a["extrapoliert"] - 100.0) < 1e-6,
      f"p {a['p']:.4f}, ext {a['extrapoliert']:.4f}, GCI {100 * a['gci']:.2f} %")
a = KV.auswerten_reihe([1.0, 1.5, 2.25], [100 + 4 * h ** 1.5 for h in (1.0, 1.5, 2.25)])
check("Reihe p = 1,5 mit Verhältnis 1,5 (ungleich zu 2): Ordnung 1,50, Extrapolation 100,00",
      a["einstufung"] == KV.KONVERGIERT and abs(a["p"] - 1.5) < 1e-6 and abs(a["extrapoliert"] - 100.0) < 1e-6,
      f"p {a['p']:.4f}, ext {a['extrapoliert']:.4f}")
a = KV.auswerten_reihe([1.0, 1.4, 1.9], [100 + 4 * h ** 2 for h in (1.0, 1.4, 1.9)])
check("Reihe mit ungleichen Verhältnissen (1,4 und 1,36): Ordnung 2,00 aus der Fixpunktiteration",
      abs(a["p"] - 2.0) < 1e-6 and abs(a["extrapoliert"] - 100.0) < 1e-6, f"p {a['p']:.4f}")
a = KV.auswerten_reihe(H, [100 + 30 * h for h in H])
check("Reihe p = 1, Fehler 13 %: „monoton, aber langsam“ mit Extrapolation 100 und GCI 16 %",
      a["einstufung"] == KV.LANGSAM and abs(a["extrapoliert"] - 100.0) < 1e-6 and a["gci"] > KV.GCI_TOL,
      f"GCI {100 * a['gci']:.1f} %")
a = KV.auswerten_reihe(H, [90.0, 95.0, 93.0])
check("Reihe 93/95/90: „nicht monoton“, keine Extrapolation, Spanne 90…95",
      a["einstufung"] == KV.NICHT_MONOTON and a["extrapoliert"] is None and a["spanne"] == (90.0, 95.0))
a = KV.auswerten_reihe(H, [100 + 40 * h ** -0.5 for h in H], singulaer_moeglich=True, singulaer_hinweis=True)
check("Reihe h^−0,5 (wächst) mit Hinweis „Maximum an Singularität“: Einstufung Singularität, keine Extrapolation",
      a["einstufung"] == KV.SINGULARITAET and a["extrapoliert"] is None and a["p"] is None)
a = KV.auswerten_reihe(H, [100 + 40 * h ** -0.5 for h in H], singulaer_moeglich=True, singulaer_hinweis=False)
check("dieselbe Reihe ohne Hinweis: „nicht konvergiert“ (nicht als Singularität behauptet), keine Extrapolation",
      a["einstufung"] == KV.NICHT_KONVERGIERT and a["extrapoliert"] is None)
a = KV.auswerten_reihe(H, [100 - 20 * h ** -0.7 for h in H], singulaer_moeglich=True, singulaer_hinweis=True)
check("fallende, divergierende Reihe: nie „Singularität“ (Wert wächst nicht)", a["einstufung"] == KV.NICHT_KONVERGIERT)
a = KV.auswerten_reihe(H, [100.0, 100.0, 100.0])
check("alle Stufen gleich: konvergiert, Extrapolation = Wert, GCI 0", a["einstufung"] == KV.KONVERGIERT
      and a["extrapoliert"] == 100.0 and a["gci"] == 0.0)
a = KV.auswerten_reihe([1.0, 2.0], [12.0, 10.0])
check("zwei Stufen: „nur zwei Stufen“, keine Extrapolation", a["einstufung"] == KV.ZWEI_STUFEN and a["extrapoliert"] is None
      and abs(a["differenz"] - 1 / 6) < 1e-12, a["text"][:60])
a = KV.auswerten_reihe([1.0, 2.0], [12.0, 10.0], p_annahme=1.0)
check("zwei Stufen mit angenommener Ordnung 1: Extrapolation 14, GCI mit Fs = 3",
      abs(a["extrapoliert"] - 14.0) < 1e-9 and abs(a["gci"] - 0.5) < 1e-9)
a = KV.auswerten_reihe(H, [100.0, float("nan"), 101.0])
check("NaN (Punkt außerhalb des Materials): „nicht auswertbar“, keine Zahl", a["einstufung"] == KV.NICHT_AUSWERTBAR
      and a["extrapoliert"] is None)
a = KV.auswerten_reihe([1.0, 1.01, 1.02], [100.0, 101.0, 102.0])
check("Voxelgrößen fast gleich (Verhältnis 1,01): „nicht auswertbar“", a["einstufung"] == KV.NICHT_AUSWERTBAR)
a = KV.auswerten_reihe(H, [100.0, 100.7, 114.0])
check("Differenzen schrumpfen sehr stark (Quotient 0,05): Ordnung auf 4 begrenzt, Extrapolation vorsichtig",
      a["einstufung"] in (KV.KONVERGIERT, KV.LANGSAM) and a["p"] is not None and a["extrapoliert"] is not None
      and a["extrapoliert"] <= 100.7, f"p {a['p']:.2f} ext {a['extrapoliert']:.4f}")
check("Auflösungen: feinste = Einstellung, gröbere durch den Faktor", KV.stufen_aufloesungen(200, 3, 1.5) == [89, 133, 200]
      and KV.stufen_aufloesungen(800, 3, 2.0) == [200, 400, 800] and KV.stufen_aufloesungen(100, 2, 2.0) == [50, 100])
try:
    KV.stufen_aufloesungen(20, 3, 2.0)
    check("zu grobe Anfangsstufe wird abgewiesen", False)
except ValueError as e:
    check("zu grobe Anfangsstufe wird abgewiesen", "gröbste Stufe" in str(e), str(e)[:60])

# ---------------------------------------------------------------------------------------------------------------------
# 2)–5) Rechnungen über die Python-Schnittstelle
# ---------------------------------------------------------------------------------------------------------------------
from src.fem_api import Projekt                                         # noqa: E402

work = tempfile.mkdtemp(prefix="fem_konvergenz_")
cases = os.path.join(ROOT, "validation", "cases")


def lade(fall, ziel=None):
    """Validierungsfall als Projekt in einen Arbeitsordner kopieren (CAD-Pfad absolut)."""
    d = json.load(open(os.path.join(cases, fall + ".json"), encoding="utf-8"))
    shutil.copy(os.path.join(cases, d["cad_path"]), work)
    d["cad_path"] = os.path.join(work, os.path.basename(d["cad_path"]))
    pfad = os.path.join(work, fall + ".json")
    json.dump(d, open(pfad, "w", encoding="utf-8"))
    return pfad


def gr(S, teil):
    return next(g for g in S.groessen if teil in g["name"])


try:
    # ------------------------------------------------------------------ T01 Zugstab: alle Stufen gleich
    p = Projekt(lade("T01_Zugstab_Kraft"))
    pl = KV.plan(p, 3, 1.5)
    check("Voranschlag: 3 Stufen 89/133/200, Voxelzahl wächst, Dauer und GPU-Bedarf vorhanden, passt",
          [s["aufloesung"] for s in pl["stufen"]] == [89, 133, 200] and pl["passt"]
          and pl["stufen"][0]["voxel"] < pl["stufen"][1]["voxel"] < pl["stufen"][2]["voxel"]
          and all(s["dauer_s"] > 0 and s["gpu_bedarf"] > 0 for s in pl["stufen"]),
          f"{[round(s['voxel']) for s in pl['stufen']]} Voxel, ~{pl['dauer_s']:.0f} s")
    gT = [KV.punkt([50, 5, 5], "Spannung XX (MPa)", "σxx Stabmitte"), KV.punkt([100, 5, 5], "Verschiebung X (mm)", "u_x Ende"),
          KV.maximum(), KV.max_verschiebung(), KV.reaktionen()]
    S = KV.studie(p, 3, 1.5, gT)
    print(S.text(), flush=True)
    check("T01: drei Stufen gerechnet, alle vom Löser konvergiert, feinste = Einstellung (200)",
          len(S.stufen) == 3 and all(s["konvergiert"] for s in S.stufen) and S.stufen[-1]["aufloesung"] == 200)
    g = gr(S, "σxx")
    check("T01 σxx: alle Stufen gleich → konvergiert, Extrapolation = Sollwert 100 MPa (±1 %)",
          g["einstufung"] == KV.KONVERGIERT and abs(g["extrapoliert"] / 100.0 - 1) < 0.01,
          f"{[round(v, 4) for v in g['werte']]}, ext {g['extrapoliert']:.4f}")
    g = gr(S, "u_x")
    check("T01 u_x: konvergiert, Extrapolation = Sollwert 0,047619 mm (±1 %)",
          g["einstufung"] == KV.KONVERGIERT and abs(g["extrapoliert"] / 0.047619047619 - 1) < 0.01,
          f"{[round(v, 6) for v in g['werte']]}, ext {g['extrapoliert']:.6f}")
    g = gr(S, "Lagerkräfte")
    # TN1 (veralteter Test): Lagerreaktionen je Lager gibt es seit F1 (v4.2.1) auch für Gleitlager (Reaktion in Normalrichtung); hier
    # tragen die drei Gleitlager die Last 10 000 N aus der Stirnfläche ab. Geprüft wird daher: Summe = Last (±1 %), konvergiert.
    check("T01 Lagerkräfte: Gleitlager melden die Normalreaktion, Summe = Last 10 000 N (±1 %) in allen Stufen, konvergiert",
          g["einstufung"] == KV.KONVERGIERT and all(abs(v / 10000.0 - 1) < 0.01 for v in g["werte"])
          and S.schlechteste() == KV.KONVERGIERT, f"{g['einstufung']} {g['werte']}")
    check("T01 größte Verschiebung: konvergiert", gr(S, "Verschiebung")["einstufung"] == KV.KONVERGIERT)
    g = gr(S, "Maximum")
    check("T01 Maximum σ_vM: 100,06…100,17 MPa – Rauschen unter 0,5 % gilt als gleich (konvergiert, Ort wird mitgeführt)",
          g["einstufung"] == KV.KONVERGIERT and all(o is not None for o in g["orte"]), [round(v, 3) for v in g["werte"]])
    check("T01 Empfehlung: Auflösung ausreichend", S.empfehlung["art"] == "keine", S.empfehlung["text"])
    d = S.to_dict()
    check("T01: to_dict ist JSON-tauglich (ohne NaN/numpy)", json.loads(json.dumps(d)) == d)
    check("T01: Fenster steht auf der feinsten Stufe (Auflösung 200 wie vorher)", p.aufloesung == 200)
    p.schliessen()

    # ------------------------------------------------------------------ früh beenden: nichts ändert sich mehr
    p = Projekt(lade("T01_Zugstab_Kraft"))
    S = KV.studie(p, 3, 1.5, [KV.punkt([50, 5, 5], "Spannung XX (MPa)"), KV.max_verschiebung()], frueh_ende=True)
    check("Früh beenden (T01): nach zwei Stufen aufgehört, feinste Auflösung 200 nicht gerechnet, trotzdem „konvergiert“",
          len(S.stufen) == 2 and S.frueh_beendet == [200] and S.schlechteste() == KV.KONVERGIERT and "Früh beendet" in S.text(),
          f"{[s_['aufloesung'] for s_ in S.stufen]}, {S.frueh_beendet}")
    S = KV.studie(p, 3, 1.5, [KV.punkt([50, 5, 5], "Spannung XX (MPa)")], frueh_ende=False)
    check("Ohne frueh_ende rechnet die Studie alle drei Stufen", len(S.stufen) == 3 and S.frueh_beendet == [])
    p.schliessen()

    # ------------------------------------------------------------------ Abbruch (K1) mitten in der Rechnung
    p = Projekt(lade("T01_Zugstab_Kraft"))
    try:
        KV.studie(p, 3, 1.5, [KV.max_verschiebung()], abbruch=lambda: True)
        check("Abbruch: StudieAbgebrochen", False)
    except KV.StudieAbgebrochen as e:
        check("Abbruch: StudieAbgebrochen, Teilstudie ohne fertige Stufe, markiert als abgebrochen",
              e.studie.abgebrochen and len(e.studie.stufen) == 0 and p._w.computed_results is None,
              f"{len(e.studie.stufen)} Stufen")
    p.schliessen()

    # ------------------------------------------------------------------ H3: Kerbspannung (Kerbradius 4 / 5,7 / 8 Voxel)
    # Gemessen (Doku 45 § 6): 26,51 / 28,06 / 29,97 MPa bei 400 / 566 / 800 – die Änderungen werden NICHT kleiner
    # (5,6 % → 6,4 %): vor dem asymptotischen Bereich. Eine Richardson-Extrapolation wäre hier irreführend (mit Faktor 2,
    # 200/400/800, +8,9 % gegen Heywood). Gefordert ist deshalb: die Studie behauptet keine Konvergenz, extrapoliert nicht
    # (oder nur innerhalb ±5 % des Sollwerts), das Band enthält den Sollwert nie falsch, und sie empfiehlt das Submodell.
    SOLL = 30.003020202020203                                            # Heywood, wie im Validierungsfall H3
    p = Projekt(lade("H3_Lochplatte_kleines_Loch"))
    res_h3, f_h3 = 800, 2 ** 0.5
    pl = KV.plan(p, 3, f_h3, res_h3)
    check("H3 Voranschlag: Stufen 400/566/800",
          [s_["aufloesung"] for s_ in pl["stufen"]] == [400, 566, 800],
          f"{pl['stufen'][-1]['voxel'] / 1e6:.1f} Mio. Voxel, {pl['stufen'][-1]['gpu_bedarf'] / 2**30:.1f} GB GPU, "
          f"{pl['stufen'][-1]['ram_bedarf'] / 2**30:.1f} GB RAM, ca. {pl['dauer_s']:.0f} s")
    h3_laeuft = pl["passt"]
    if not h3_laeuft:                                    # Speicher des PCs reicht für die feinste Stufe nicht: ehrlich melden
        UEBERSPRUNGEN.append("H3 (feinste Stufe: " + pl["stufen"][-1]["grund"] + ")")
        print("SKIP H3: feinste Stufe passt nicht in den Speicher – " + pl["stufen"][-1]["grund"]
              + "; die Konvergenzstudie ließe sie mit Hinweis aus (ueberspringen=True), der Sollwert-Vergleich braucht sie aber.",
              flush=True)
    else:
        check("H3: feinste Stufe passt in GPU- und Arbeitsspeicher", True)
    if h3_laeuft:
        gH = [KV.punkt([0, 0.5, 0.5], "Spannung XX (MPa)", "Kerbspannung σxx am Lochscheitel"), KV.maximum()]
        S = KV.studie(p, 3, f_h3, gH, aufloesung=res_h3, ueberspringen=True)      # Speicher kann während des Laufs sinken
        print(S.text(), flush=True)
        if len(S.stufen) < 3:
            UEBERSPRUNGEN.append("H3 (Stufe zur Laufzeit zu teuer: " + "; ".join(u["grund"] for u in S.uebersprungen) + ")")
            print("SKIP H3: nicht alle drei Stufen passten zur Laufzeit in den Speicher – " + "; ".join(u["grund"] for u in S.uebersprungen), flush=True)
        else:
            g = gr(S, "Kerbspannung")
            abw = [100 * (v / SOLL - 1) for v in g["werte"]]
            check("H3: Werte je Stufe (grob → fein) gegen Heywood", len(g["werte"]) == 3, ", ".join(f"{x:+.2f} %" for x in abw))
            check("H3: feinste Stufe (8 Voxel über den Radius) ±5 % gegen Heywood", abs(abw[-1]) < 5.0, f"{abw[-1]:+.2f} %")
            check("H3: Einstufung nicht „konvergiert“ (Änderungen werden nicht kleiner)", g["einstufung"] != KV.KONVERGIERT,
                  g["einstufung"])
            check("H3: keine irreführende Extrapolation – keine Zahl oder innerhalb ±5 % des Sollwerts",
                  g["extrapoliert"] is None or abs(g["extrapoliert"] / SOLL - 1) < 0.05, f"ext {g['extrapoliert']}, p {g['p']}")
            check("H3: Empfehlung Submodell mit Kasten um die Kerbe (Kerbradius grob / feinere Stufe passt nicht)",
                  S.empfehlung["art"] == "submodell" and len(S.empfehlung["kasten"]) == 6 and S.empfehlung["submodell_aufloesung"] >= 64,
                  S.empfehlung["text"][:100])
    p.schliessen()

    # ------------------------------------------------------------------ Singularität: L-Winkel, scharfe Innenkante
    import validation.generate_cases as GC
    from build123d import Box, Align, Pos
    GC.OUT = work
    MIN3 = (Align.MIN, Align.MIN, Align.MIN)
    L = Box(40, 10, 10, align=MIN3) + Box(10, 10, 40, align=MIN3)
    F_L = 1000.0
    GC.write_case({
        "id": "L_Winkel_Innenkante", "title": "L-Winkel mit scharfer Innenkante", "shape": L, "resolution": 90,
        "bcs": [GC.bc("support", GC.GLEIT, "", lambda s: GC.sel(s, lambda x, y, z, t: abs(x - 40) < 1e-6), "Stirnfläche x = 40"),
                GC.bc("support", GC.GLEIT, "", lambda s: GC.sel(s, lambda x, y, z, t: abs(y) < 1e-6), "Seitenfläche y = 0"),
                GC.bc("support", GC.GLEIT, "", lambda s: GC.sel(s, lambda x, y, z, t: abs(z) < 1e-6), "Unterseite z = 0"),
                GC.bc("force", GC.K_VEKTOR, [F_L, 0.0, 0.0], lambda s: GC.sel(s, lambda x, y, z, t: abs(z - 40) < 1e-6),
                      "Stirnfläche z = 40")],
        "probes": []})
    p = Projekt(os.path.join(work, "L_Winkel_Innenkante.json"))
    S = KV.studie(p, 3, 1.5, [KV.maximum(), KV.max_verschiebung()], aufloesung=135)
    print(S.text(), flush=True)
    g = gr(S, "Maximum")
    check("L-Winkel: Spannungsmaximum wächst mit jeder Verfeinerung",
          g["werte"][0] < g["werte"][1] < g["werte"][2], [round(v, 2) for v in g["werte"]])
    check("L-Winkel: Hinweis „scharfe Innenkante“ bzw. „Maximum an Singularität“ in der feinsten Stufe",
          any(k in ("innenkante", "maximum_singular") for k in S.stufen[-1]["hinweise"]), S.stufen[-1]["hinweise"])
    check("L-Winkel: Einstufung Singularität – keine Extrapolation, kein Band nach oben, keine Ordnung",
          g["einstufung"] == KV.SINGULARITAET and g["extrapoliert"] is None and g["p"] is None and g["band"][1] == float("inf"),
          g["text"][:90])
    gu = gr(S, "Verschiebung")
    sp = (gu["spanne"][1] - gu["spanne"][0]) / gu["spanne"][1]
    check("L-Winkel: die größte Verschiebung wächst nicht mit (Spanne der drei Stufen unter 2 %, keine Extrapolation behauptet)",
          sp < 0.02 and gu["einstufung"] in (KV.NICHT_MONOTON, KV.KONVERGIERT, KV.LANGSAM),
          f"{gu['einstufung']}, {[round(v, 5) for v in gu['werte']]}, Spanne {100 * sp:.2f} %")
    check("L-Winkel Empfehlung: Singularität statt Verfeinerung", S.empfehlung["art"] == "singularitaet", S.empfehlung["text"][:80])
    p.schliessen()

    # ------------------------------------------------------------------ GUI-Teil (C2): echter Mausweg
    # Dialog, Lauf mit Fortschrittsfenster, Abbruch, Diagramm, Baum, Empfehlung, Speichern/Laden – alles über Mausklicks
    # (QTest) auf die Knöpfe des Hauptfensters; die Studie rechnet mit den Rechnungen des Programms.
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from src import units as UN
    BILDER = os.path.join(ROOT, "tests", "screenshots")
    os.makedirs(BILDER, exist_ok=True)

    def klick(knopf):
        QTest.mouseClick(knopf, Qt.LeftButton)

    def baumzeile(w, schluessel):
        for r in range(w.eval_model.rowCount()):
            if w.eval_model.item(r).data() == schluessel:
                return w.eval_model.item(r)
        return None

    # --- H3 mit drei kleinen Stufen (178 / 267 / 400, 1,3 Mio. Voxel in der feinsten): Kerbe, Empfehlung Submodell
    p = Projekt(lade("H3_Lochplatte_kleines_Loch"))
    w = p._w
    w.show()
    w.tabs.setCurrentIndex(1)
    w.res_spinbox.setValue(400)
    zu = {}

    def bediene_dialog():
        dlg = getattr(w, "_konvergenz_dlg", None)
        if dlg is None:
            QTimer.singleShot(50, bediene_dialog)
            return
        zu["zeilen"] = dlg.tabelle.rowCount()
        zu["auf"] = dlg.aufloesungen()
        zu["plan"] = dlg.plan_label.text()
        zu["rechnen_an"] = dlg.rechnen_btn.isEnabled()
        for sp, v in zip((dlg.px, dlg.py, dlg.pz), (0.0, 0.5, 0.5)):
            sp.setValue(UN.anzeige(v, "L"))
        klick(dlg.punkt_btn)
        zu["punkte"] = dlg.punkte.count()
        dlg.grab().save(os.path.join(BILDER, "konvergenz_dialog.png"))
        klick(dlg.rechnen_btn)

    QTimer.singleShot(100, bediene_dialog)
    klick(w.konvergenz_btn)
    check("GUI: Dialog zeigt 3 Stufen 178/267/400 mit Voranschlag und ist rechenbereit",
          zu.get("zeilen") == 3 and zu.get("auf") == [178, 267, 400] and zu.get("rechnen_an"), f"{zu.get('auf')}, {zu.get('plan', '')[:60]}")
    check("GUI: Messpunkt per Knopf hinzugefügt", zu.get("punkte") == 1, zu.get("punkte"))
    check("GUI: Studie im Projekt und als Zeile im Auswertungsbaum", len(getattr(w, "konvergenzstudien", [])) == 1
          and baumzeile(w, "konvergenz_1") is not None, baumzeile(w, "konvergenz_1").text() if baumzeile(w, "konvergenz_1") else "")
    d = w.konvergenzstudien[0]
    check("GUI: drei Stufen, Größen Maximum, Verschiebung, Lagerkräfte, Messpunkt; Empfehlung Submodell (Kerbradius grob)",
          len(d["stufen"]) == 3 and len(d["groessen"]) == 4 and d["empfehlung"]["art"] == "submodell",
          [g["name"] + ": " + g["einstufung"] for g in d["groessen"]])
    ed = w._konvergenz_ergebnis_dlg
    check("GUI: Diagramm-Fenster offen, Knopf „Submodell hier“ sichtbar", ed.isVisible() and not ed.emp_btn.isHidden()
          and ed.emp_btn.text().startswith("Submodell hier"), ed.emp_btn.text())
    for i in range(ed.combo.count()):
        ed.combo.setCurrentIndex(i)
        QApplication.processEvents()
        ed.grab().save(os.path.join(BILDER, f"konvergenz_ergebnis_{i + 1}.png"))
    check("GUI: Einstufung in Worten steht unter dem Diagramm", len(ed.einstufung.text()) > 40, ed.einstufung.text()[:90])

    # --- Empfehlung „Submodell hier“: Submodell-Dialog mit vorbelegtem Kasten (Modellsystem, Anzeigeeinheit beachten)
    kasten, sub_res = d["empfehlung"]["kasten"], d["empfehlung"]["submodell_aufloesung"]
    klick(ed.emp_btn)
    sd = getattr(w, "_submodell_dlg", None)
    check("GUI: „Submodell hier“ öffnet den Submodell-Dialog mit dem Kasten der Empfehlung (mm) und der Auflösung",
          sd is not None and sd.isVisible() and all(abs(e.value() - UN.anzeige(v, "L")) < 1e-3 for e, v in zip(sd._eds, kasten))
          and sd._res.value() == sub_res, f"{[round(e.value(), 4) for e in sd._eds]} / {sd._res.value()}" if sd else "kein Dialog")
    if sd is not None:
        sd.reject()
    UN.setze({"laenge": "m", "spannung": "GPa"})
    try:
        d_ed = w._konvergenz_oeffnen(1)
        dia = d_ed._ansicht
        check("GUI Einheiten: Diagramm beschriftet die Voxelkante in m und den Wert in GPa (Maximum-Größe)",
              "(m)" in dia.achsentitel("x") and "GPa" in dia.achsentitel("y"), dia.achsentitel("y"))
        klick(d_ed.emp_btn)
        sd = getattr(w, "_submodell_dlg", None)
        check("GUI Einheiten: Kasten im Submodell-Dialog in m (Anzeigeeinheit), nicht in mm",
              sd is not None and all(abs(e.value() - v * 1e-3) < 1e-6 for e, v in zip(sd._eds, kasten)),
              f"{[round(e.value(), 6) for e in sd._eds]}" if sd else "kein Dialog")
        if sd is not None:
            sd.reject()
    finally:
        UN.zuruecksetzen()

    # --- Empfehlung „Auflösung erhöhen“ (Eintrag mit dieser Empfehlung; Daten wie von studie geliefert)
    d2 = json.loads(json.dumps(d))
    d2["empfehlung"] = {"art": "aufloesung", "aufloesung": 520, "voxel": 2.2e6, "gpu_bedarf": 3e9, "gpu_frei": 7e9,
                        "dauer_s": 40.0, "passt": True, "text": "Auflösung auf 520 erhöhen"}
    ed2 = w._konvergenz_eintragen(d2, zeigen=True)
    klick(ed2.emp_btn)
    check("GUI: „Auflösung auf 520 erhöhen“ setzt die Auflösung im Hauptfenster", w.res_spinbox.value() == 520
          and w.konvergenzstudien[-1]["nr"] == 2, w.res_spinbox.value())

    # --- Doppelklick im Auswertungsbaum öffnet das Diagramm
    w.show()
    w.tabs.setCurrentIndex(1)
    QApplication.processEvents()
    zeile = baumzeile(w, "konvergenz_1")
    alt = w._konvergenz_ergebnis_dlg
    w.eval_tree.scrollTo(zeile.index())
    rect = w.eval_tree.visualRect(zeile.index())
    QTest.mouseClick(w.eval_tree.viewport(), Qt.LeftButton, pos=rect.center())            # erst wählen, dann Doppelklick
    QTest.mouseDClick(w.eval_tree.viewport(), Qt.LeftButton, pos=rect.center())
    check("GUI: Doppelklick auf die Studie im Auswertungsbaum öffnet das Diagramm",
          w._konvergenz_ergebnis_dlg is not alt and w._konvergenz_ergebnis_dlg.isVisible(), rect.isValid())

    # --- Speichern und Laden: die Studien bleiben im Projekt
    pfad = os.path.join(work, "h3_mit_studie.json")
    daten = w._collect_project_data(os.path.abspath(w.cad_path))
    json.dump(daten, open(pfad, "w", encoding="utf-8"))
    w.konvergenzstudien = []
    w._konvergenz_baum_neu()
    check("GUI: Baumzeilen der Studien entfernt", baumzeile(w, "konvergenz_1") is None)
    w.load_project_file(pfad)
    check("GUI: Projekt laden stellt beide Studien samt Baumzeilen wieder her (Werte unverändert)",
          len(w.konvergenzstudien) == 2 and baumzeile(w, "konvergenz_1") is not None and baumzeile(w, "konvergenz_2") is not None
          and w.konvergenzstudien[0]["groessen"][0]["werte"] == d["groessen"][0]["werte"],
          len(w.konvergenzstudien))
    p.schliessen()

    # --- Abbruch über den Knopf im Fortschrittsfenster (echter Mausklick), Studie am T01-Zugstab
    p = Projekt(lade("T01_Zugstab_Kraft"))
    w = p._w
    w.show()
    w.tabs.setCurrentIndex(1)
    seen = {"info": "", "klick": 0}

    def bediene_dialog2():
        dlg = getattr(w, "_konvergenz_dlg", None)
        if dlg is None:
            QTimer.singleShot(50, bediene_dialog2)
            return
        klick(dlg.rechnen_btn)

    def abbrechen():
        pg = getattr(w, "_progress", None)
        if pg is not None and pg.hart_scharf and pg.hart_btn.isEnabled():
            seen["info"] = pg.studie_label.text()
            seen["klick"] += 1
            klick(pg.hart_btn)
    tm = QTimer()
    tm.setInterval(20)
    tm.timeout.connect(abbrechen)
    tm.start()
    QTimer.singleShot(100, bediene_dialog2)
    klick(w.konvergenz_btn)
    tm.stop()
    check("GUI Abbruch: Fortschrittsfenster nennt die Stufe, „Rechnung abbrechen“ beendet die Studie ohne Eintrag",
          seen["klick"] >= 1 and seen["info"].startswith("Konvergenzstudie – Stufe 1 von 3")
          and not getattr(w, "konvergenzstudien", []) and not w._studie_laeuft and "abgebrochen" in w.statusBar().currentMessage(),
          f"{seen['info']!r}, {w.statusBar().currentMessage()[:60]!r}")
    p.schliessen()
finally:
    shutil.rmtree(work, ignore_errors=True)
print(("ALLE TESTS OK" if ok else "FEHLER") + (f" (übersprungen: {'; '.join(UEBERSPRUNGEN)})" if UEBERSPRUNGEN else ""), flush=True)
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
