# testart: gpu
"""EX2: Exact-Ergebnisse bei Kontakt (Doku 33 „## EX2“, Doku 51 § 10).

Rechnung wie im Programm (Hauptfenster offscreen, Projekt laden, on_solve_praezise). Projekte des GW2-Pakets und das
Zahnradpaar liegen nicht im Repository (<Referenzordner>\\GW2_Testfaelle, <Referenzordner>\\GW2_Zahnradpaar) – der Test arbeitet auf
Kopien im Temp-Ordner und überspringt mit Hinweis, wenn sie fehlen.
  A  ohne Rechnung (≈ 1 min): erweiterte Einstellungen bleiben beim Laden (KR4 Nr. 17); Kontaktnetz aus Spiel/Krümmung
     (Welle/Buchse 0,05 mm Spiel, r 10 → 1,0 mm); kein falscher Hinweis „Anfangsdurchdringung“; Hinweis „Netz zu grob“ bei
     gröberer Größe von Hand; Überschneidung: Zahnflanken in Berührung kein Fehlalarm, echter Zapfen weiter gemeldet;
     Kräftebilanz mit Drehmoment (Moment zählt nicht als Kraft, Momentenbilanz); Rückfrage Referenzlauf.
  E  Exact Grob (CPU, ≈ 13 min): Welle/Buchse μ 0,2 (Moment 2,0 Nm), Spindel Tr 16×4 (11 781 N), lange Mutter (11 781 N),
     je ±2 %; Kontaktzeile Spindel F_n ≈ F_ax/(cos 15°·cos 5,2°) ±3 %; Kräftebilanz ohne „100 %“; Kontaktdruck wählbar.
  Z  Zahnradpaar S0/S1 (≈ 6 min, mit Referenzlauf Rapid auf der GPU): M 20 Nm, F_t 833,3 N, F_r 303,3 N ±2 % mit Referenz,
     ohne Referenz ±2 % oder Hinweis; Kontaktzeile F_n = F_t/cos 20° = 886,8 N ±2 %.
Aufruf: venv\\Scripts\\python.exe tests\\test_ex2.py [A|E|Z]   (ohne Angabe alle Abschnitte, je ein eigener Prozess)
"""
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass
ERG = []
GW2 = r"<Referenzordner>\GW2_Testfaelle"
ZR = r"<Referenzordner>\GW2_Zahnradpaar"
if os.path.isdir(os.path.join(ZR, "alt_mit_Eingriffsstoerung")):   # EX4 (N175): altes Paar ZR_S0/ZR_S1 dort abgelegt
    ZR = os.path.join(ZR, "alt_mit_Eingriffsstoerung")


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def kopie(quelle):
    """Projektordner in den Temp-Ordner kopieren (Original unverändert); Rückgabe Pfad der Projektdatei oder None."""
    ordner = os.path.dirname(quelle)
    if not os.path.isfile(quelle):
        print(f"SKIP: {quelle} fehlt (Projekt nicht im Repository)", flush=True)
        return None
    ziel = os.path.join(tempfile.mkdtemp(prefix="test_ex2_"), os.path.basename(ordner))
    shutil.copytree(ordner, ziel)
    return os.path.join(ziel, os.path.basename(quelle))


def fenster():
    from tests.test_kr4 import _fenster
    app, M, meld = _fenster()
    w = M.MainWindow()
    w._show_error_dialog = lambda title, short_text, details="": meld.append(("critical", title, short_text))
    return app, w, meld


def exact(pj, einst=None):
    """Exact rechnen wie test_kr4.exact; einst: praezise-Einstellungen nach dem Laden. Rückgabe (w, felder, s, meld)."""
    app, w, meld = fenster()
    w.load_project_file(pj)
    app.processEvents()
    if einst:
        w.praezise_einst.update(einst)
    t0 = time.perf_counter()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
        if time.perf_counter() - t0 > 3600:
            break
    for _ in range(20):
        app.processEvents()
    pe = w.praezise_ergebnis
    return w, (pe.lastfall().felder if pe is not None else {}), time.perf_counter() - t0, meld


def hinweise(w):
    pe = w.praezise_ergebnis
    if pe is None:
        return ""
    return " ".join(str(h) for h in list(getattr(pe, "hinweise", []) or []) + list(getattr(pe.lastfall(), "hinweise", []) or []))


def baum_zeilen(w):
    """Texte der Ergebnisliste (Lagerreaktionen mit Kräftebilanz, Kontakt (Exact))."""
    w._praezise_zeige_reaktionen()
    w._praezise_baum()                     # EX3: Kontakt (Exact) wie im Programm nach der Rechnung (Modus Exact)
    out = []
    m = w.eval_model
    for r in range(m.rowCount()):
        it = m.item(r)
        if it is None:
            continue
        out.append(it.text())
        for k in range(it.rowCount()):
            out.append("  " + it.child(k).text())
    return out


def auswahl(w):
    return [w.result_combo.itemText(i) for i in range(w.result_combo.count())]


# ------------------------------------------------------------------------------------------------------------- A
def teil_a():
    import numpy as np
    from tests.test_kr4 import welle_buchse
    work = tempfile.mkdtemp(prefix="test_ex2_a_")
    pj = welle_buchse(work, 0.2)
    # A1 KR4 Nr. 17: netz_erweitert und threads bleiben beim Laden
    with open(pj, encoding="utf-8") as f_:
        d = json.load(f_)
    d["praezise"]["netz_erweitert"] = {"kontakt_h": 1.4}
    pj2 = pj.replace(".json", "_kh.json")
    with open(pj2, "w", encoding="utf-8") as f_:
        json.dump(d, f_, indent=2, ensure_ascii=False)
    app, w, meld = fenster()
    w.load_project_file(pj2)
    app.processEvents()
    check("A1 erweiterte Einstellungen bleiben beim Laden (KR4 Nr. 17)",
          (w.praezise_einst.get("netz_erweitert") or {}).get("kontakt_h") == 1.4 and w.praezise_einst.get("threads") == 3,
          str({k: w.praezise_einst.get(k) for k in ("netz_erweitert", "threads")}))
    # A2/A3: Netz ohne Rechnung, Kontaktnetz aus Spiel und Krümmung
    from src.praezise import kontakt as K
    from src.praezise import netzsteuerung as NS

    def netz(w_):
        auftrag, shapes, voxel, steuerung = w_._praezise_vorbereiten("Vernetzen")
        return auftrag, NS.vernetze_gesteuert(auftrag, shapes, voxel=voxel, steuerung=NS.steuerung_aus(steuerung),
                                              merken=False)
    app, w, meld = fenster()
    w.load_project_file(pj)
    app.processEvents()
    t0 = time.perf_counter()
    auftrag, v = netz(w)
    p_ = (v.feld.info.get("kontakt") or {}).get("paare", {}).get("0", {})
    print(f"A2: {time.perf_counter() - t0:.1f} s, FHG {v.netz.n_fhg}, Kontaktnetz {p_.get('h_neben')}, Spiel {p_.get('spiel')}, "
          f"Radius {p_.get('radius')}", flush=True)
    check("A2 Kontaktnetz Welle/Buchse aus Spiel 0,05 und r 10: √(2·r·s) = 1,0 mm (±5 %)",
          abs(float(p_.get("h_neben") or 0) - 1.0) <= 0.05 and abs(float(p_.get("spiel") or 0) - 0.05) < 1e-3,
          f"{p_.get('h_neben')} mm, Spiel {p_.get('spiel')}")
    pa = K.paare(v.netz, auftrag)
    hw = " ".join(h for p in pa for h in p.hinweise)
    check("A3 kein Hinweis „Anfangsdurchdringung“ bei 0,05 mm Spiel (vorher 0,207 mm)", "Anfangsdurchdringung" not in hw,
          f"spalt_min {pa[0].spalt_min:.4f} mm")
    # A4 Hinweis „Netz zu grob“ bei gröberer Größe von Hand (2,6 mm statt 1,0 mm)
    w.praezise_einst["netz_erweitert"] = {"kontakt_h": 2.6}
    auftrag, v = netz(w)
    kh = " ".join(v.info.get("kontakt_hinweise") or [])
    check("A4 Hinweis „Netz an der Kontaktfläche zu grob für das Spiel“ (Größe von Hand 2,6 mm)",
          "zu grob für das Spiel" in kh, kh[:160])
    # A5 Überschneidung: Berührung kein Fehlalarm, echter Zapfen gemeldet
    from src import modellfehler as MF
    from build123d import Box, Pos
    a_, b_ = Box(10, 10, 10), Pos(9.5, 0, 0) * Box(10, 10, 10)
    u = MF.ueberschneidungen([a_.wrapped, b_.wrapped])
    check("A5 echte Überschneidung (0,5 mm) wird gemeldet", len(u) == 1 and abs(u[0]["volumen"] - 50.0) < 0.5, str(u)[:120])
    zr = os.path.join(ZR, "ZR_S0", "ZR_S0_model.stp")
    if os.path.isfile(zr):
        from src.geometry.importer import load_step_parts
        u = MF.ueberschneidungen([p["shape"].wrapped for p in load_step_parts(zr)])
        check("A6 Zahnradpaar S0 (Flanken berühren sich, Schnitt 0,0068 mm³ / 2 µm dick): kein Fehlalarm (N173)", not u, str(u))
    else:
        print(f"SKIP A6: {zr} fehlt", flush=True)
    # A7 Kräftebilanz mit Drehmoment (N172)
    from src.postprocessing import praezise_auswertung as PA
    from src.postprocessing.bericht import kraeftebilanz, momentenbilanz_text
    from src.fenster.hilfen import ue

    class _LF:
        verlauf = [{"schritt": 1, "messstellen": [{"art": "moment", "vorgabe": [0.0, 0.0, 10.0], "kraft": None,
                                                    "ort": [0.0, 0.0, 5.0]}]}]

    class _E:
        def lastfall(self, _=None):
            return _LF()
    last, art = PA.aufgebrachte_last(_E())
    mom = PA.aufgebrachtes_moment(_E())
    check("A7 Drehmoment 10 Nm zählt nicht als Kraft (vorher „aufgebracht 10.0 N“)",
          last is not None and float(np.linalg.norm(last)) == 0.0, str(last))
    res = {"applied_load": last, "applied_moment": mom,
           # Handrechnung Zahnradpaar: Ritzel (Achse 0, 0) frei drehbar → Lager ohne Moment; Rad (36, 0) fest: Reaktion −F_c,
           # Moment um die eigene Achse +24 mm × 833,3 N = 20 000 Nmm; um den Ursprung 20 000 − 36 × 833,3 = −10 000 Nmm
           "support_reactions": [{"force": [303.3, 833.3, 0.0], "moment": [0.0, 0.0, 0.0], "center": [0.0, 0.0, 5.0]},
                                 {"force": [-303.3, -833.3, 0.0], "moment": [0.0, 0.0, 19998.0], "center": [36.0, 0.0, 5.0]}]}
    bil = kraeftebilanz(res)
    txt = momentenbilanz_text(bil, ue) or ""
    print("A7:", txt, flush=True)
    check("A8 Momentenbilanz: aufgebracht 10 Nm, Reaktion −10 Nm (Achsabstand 36 × F_t), keine 100 %",
          "Momente" in txt and "100,00 %" not in txt and abs(bil["m_abweichung_pct"]) < 1.0, txt)
    # A9 Rückfrage Referenzlauf (N163)
    app, w, meld = fenster()
    w.load_project_file(pj)
    app.processEvents()
    w.referenz_fragen_setzen(True)
    check("A9 Rückfrage nötig: Verfeinern aus, kein Rapid-Ergebnis, Lasten vorhanden", w._referenz_frage_noetig())
    w._referenz_frage_antwort = "abbrechen"
    check("A10 „Abbrechen“ bricht das Vernetzen ab", w._praezise_vorbereiten("Vernetzen") is None)
    w._referenz_frage_antwort = "nein"
    v_ = w._praezise_vorbereiten("Vernetzen")
    check("A11 „Nein“ vernetzt ohne Referenz und fragt danach nicht erneut",
          v_ is not None and v_[2] is None and not w.praezise_einst.get("aus_voxel") and not w._referenz_frage_noetig())
    w.referenz_fragen_setzen(False)
    w._referenz_nein = False
    check("A12 „Nicht mehr fragen“ (Einstellung) schaltet die Rückfrage ab", not w._referenz_frage_noetig())
    w.referenz_fragen_setzen(True)


# ------------------------------------------------------------------------------------------------------------- E
def achskraft(f):
    return max([abs(float(s_["force"][2])) for s_ in f.get("support_reactions") or []] or [float("nan")])


def teil_e():
    import numpy as np
    from tests.test_kr4 import lager
    faelle = [("WB2", os.path.join(GW2, "welle_buchse", "WB_mu02", "WB_mu02.json")),
              ("SP", os.path.join(GW2, "spindel_gw2", "Spindel_moment", "Spindel_moment.json")),
              ("LANG", os.path.join(GW2, "spindel_gw2_lang", "Spindel_moment", "Spindel_moment.json")),
              ("KOLBEN", os.path.join(GW2, "kolben", "K_mu02", "K_mu02.json"))]
    for name, q in faelle:
        pj = kopie(q)
        if pj is None:
            continue
        w, f, dt, meld = exact(pj)
        hw = hinweise(w)
        if name == "KOLBEN":                         # EX3: Querkraft 500 N, μ 0,2
            cs = (f.get("contact_summary") or [{}])[0] if f else {}
            fn = float(cs.get("normal_anzeige", cs.get("normal_force", float("nan"))))
            fr = float(cs.get("kraft_resultierende", float("nan")))
            print(f"E KOLBEN: {dt:.1f} s, Summe {fn:.1f} N, resultierend {fr:.1f} N, Quelle {cs.get('normal_quelle')}", flush=True)
            check("E KOLBEN μ 0,2: Normalkraft (Summe) 500 N (±2 %; vorher ∫p dA 2 101 N, korrigiert 511 N)",
                  abs(fn / 500.0 - 1.0) <= 0.02, f"{fn:.1f} N")
            check("E KOLBEN: resultierende Kontaktkraft √(500² + 100²) = 509,9 N (±2 %)",
                  abs(fr / math.hypot(500.0, 100.0) - 1.0) <= 0.02, f"{fr:.1f} N")
            w.close()
            continue
        print(f"E {name}: {dt:.1f} s, Hinweise: {hw[:300]}", flush=True)
        check(f"E {name}: Exact-Ergebnis vorhanden", bool(f), str([m for m in meld if m[0] == 'critical'])[:160])
        if not f:
            continue
        check(f"E {name}: kein Hinweis „Anfangsdurchdringung“ / „zu grob“", "Anfangsdurchdringung" not in hw
              and "zu grob" not in hw, hw[:160])
        if name == "WB2":
            _, M_b = lager(f, "Fest")
            check("E WB2 μ 0,2: Moment an der Buchse 2,0 Nm (±2 %; vorher Grob 2,0505)", abs(abs(M_b) - 2.0) <= 0.04, f"{M_b:.4f}")
            continue
        F_ = achskraft(f)
        check(f"E {name}: Axialkraft 2π·T/P = 11 781 N (±2 %; vorher Grob {'17 347' if name == 'SP' else '25 229'} N)",
              abs(F_ / 11781.0 - 1.0) <= 0.02, f"{F_:.1f} N")
        z = baum_zeilen(w)
        bil = [t for t in z if "Kräftebilanz" in t]
        print(f"E {name}: {bil}", flush=True)
        check(f"E {name}: Kräftebilanz bei Drehmoment mit Momenten, ohne „100,00 %“ (N172)",
              bil and "Momente" in bil[0] and "100,00 %" not in bil[0], str(bil)[:200])
        if name == "SP":
            cs = (f.get("contact_summary") or [{}])[0]
            fn = float(cs.get("normal_anzeige", cs.get("normal_force", float("nan"))))
            fr = float(cs.get("kraft_resultierende", float("nan")))
            soll = 11781.0 / (math.cos(math.radians(15.0)) * math.cos(math.radians(5.19)))
            kz = [t for t in z if t.strip().startswith("Paar ") and "Normalkraft" in t]   # Zeilen „Paar 1 (…)“ (Zählung ab 1)
            print(f"E SP Kontaktzeile: {kz}", flush=True)
            # EX3 (Entscheid): Normalkraft (Summe) und resultierende Kontaktkraft
            check("E SP Kontaktzeile Normalkraft (Summe) ≈ F_ax/(cos 15°·cos 5,19°) = 12 247 N (±3 %; vorher 138 404 N, N168)",
                  abs(fn / soll - 1.0) <= 0.03, f"{fn:.0f} N, Quelle {cs.get('normal_quelle')}")
            check("E SP Kontaktzeile resultierende Kontaktkraft = F_ax 11 781 N (±2 %)", abs(fr / 11781.0 - 1.0) <= 0.02,
                  f"{fr:.0f} N")
            check("E SP Kontaktzeile zeigt beide Werte", bool(kz) and "Normalkraft (Summe)" in kz[0]
                  and "resultierende Kontaktkraft" in kz[0], str(kz)[:200])
            check("E SP Ergebnisgröße „Kontaktdruck“ wählbar (N169)", "Kontaktdruck (MPa)" in auswahl(w), str(auswahl(w))[:200])
        w.close()


# ------------------------------------------------------------------------------------------------------------- Z
def teil_z():
    # EX3 (Punkt 2, Entscheid): störungsfreies Paar (V-Null x₁ = +0,3 / x₂ = −0,3, Fuß als Trochoide), selbst
    # erzeugt (tests/erzeuge_zahnrad_v0.py) – das GW2-Paar ZR_S0/ZR_S1 hat eine Eingriffsstörung (z₁ = 12 ohne
    # Profilverschiebung), dort ist F_r netzabhängig (Doku 33 „EX2“ Nr. 15, Doku 42)
    from tests import erzeuge_zahnrad_v0 as ZV
    g = ZV.pruefen(31)
    print(f"Z Geometrie: {g}", flush=True)
    check("Z Geometrie: keine Überschneidung (< 0,01 mm), Berührung über dem Grundkreis, Überdeckung > 1",
          g["ueberschneidung_mm"] < 0.01 and g["r_min_beruehrung"] > g["r_b1"] and g["ueberdeckung"] > 1.0, str(g))
    quelle = ZV.projekt(os.path.join(tempfile.mkdtemp(prefix="test_ex2_zr_"), "ZR_V0_S0"))
    for stellung in ("ZR_V0_S0",):
        for mit in (False, True):
            pj = kopie(quelle)
            if pj is None:
                return
            w, f, dt, meld = exact(pj, {"aus_voxel": True} if mit else None)
            tag = f"Z {stellung} {'mit' if mit else 'ohne'} Referenz"
            check(f"{tag}: Exact-Ergebnis vorhanden", bool(f), str([m for m in meld if m[0] == 'critical'])[:160])
            if not f:
                continue
            rad = [s_ for s_ in f.get("support_reactions") or [] if str(s_.get("key", "")).startswith("bc_2_")]
            F = rad[0]["force"] if rad else [float("nan")] * 3
            M = abs(float(rad[0]["moment"][2])) / 1000.0 if rad else float("nan")
            hw = hinweise(w)
            cs = (f.get("contact_summary") or [{}])[0]
            fn = float(cs.get("normal_anzeige", cs.get("normal_force", float("nan"))))
            print(f"{tag}: {dt:.1f} s, M {M:.3f} Nm, F_t {abs(F[1]):.1f}, F_r {abs(F[0]):.1f}, F_n {fn:.1f}, Hinweise {hw[:300]}",
                  flush=True)
            ok_ = (abs(M / 20.0 - 1) <= 0.02 and abs(abs(F[1]) / 833.3 - 1) <= 0.02 and abs(abs(F[0]) / 303.3 - 1) <= 0.02)
            check(f"{tag}: M 20 Nm, F_t 833,3 N, F_r 303,3 N (±2 %)", ok_, f"{M:.3f} / {abs(F[1]):.1f} / {abs(F[0]):.1f}")
            fr = float(cs.get("kraft_resultierende", float("nan")))
            check(f"{tag}: Normalkraft (Summe) F_t/cos 20° = 886,8 N (±2 %; vorher 48 010 / 9 692 N, N168)",
                  abs(fn / 886.8 - 1.0) <= 0.02, f"{fn:.1f} N, Quelle {cs.get('normal_quelle')}")
            check(f"{tag}: resultierende Kontaktkraft 886,8 N (±2 %)", abs(fr / 886.8 - 1.0) <= 0.02, f"{fr:.1f} N")
            if mit:
                check(f"{tag}: Ergebnisgröße „Kontaktdruck“ wählbar", "Kontaktdruck (MPa)" in auswahl(w))
            w.close()


def main(teil):
    {"A": teil_a, "E": teil_e, "Z": teil_z}[teil]()
    print(f"\n{sum(ERG)}/{len(ERG)} bestanden")
    return 0 if all(ERG) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1:
        code = main(sys.argv[1])
        sys.stdout.flush()
        from tests.prozessende import beenden
        beenden(code)
    import subprocess
    gesamt, ok_ = 0, 0
    for t_ in ("A", "E", "Z"):
        r_ = subprocess.run([sys.executable, os.path.abspath(__file__), t_], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        gemeldet = False
        for z_ in r_.stdout.splitlines():
            if z_.startswith(("PASS", "FAIL", "SKIP")) or re.match(r"^(A\d|E |Z )", z_):
                print(z_, flush=True)
            m_ = re.match(r"(\d+)/(\d+) bestanden", z_)
            if m_:
                ok_, gesamt = ok_ + int(m_.group(1)), gesamt + int(m_.group(2))
                gemeldet = True
        if r_.returncode not in (0, 1) and not gemeldet:
            print(f"FAIL Abschnitt {t_}: Prozess endete mit {r_.returncode}", flush=True)
            print(r_.stderr[-1500:], flush=True)
            gesamt += 1
    print(f"\n{ok_}/{gesamt} bestanden")
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(0 if ok_ == gesamt else 1)
