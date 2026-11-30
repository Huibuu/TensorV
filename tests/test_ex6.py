# testart: gpu
"""EX6: Exact-Kontakt an der Kontaktstelle (Doku 33 „## EX6“, Befund N198 aus Doku 59 „Nachtest 3“).

Wie im Programm (Hauptfenster offscreen, Projekt laden); das ausgelieferte Beispiel Schnapphaken wird als Kopie geladen.
  A  ohne Rechnung (≈ 1 min):
     a  in jeder Stellung mit Normalkraft > 0 haben BEIDE Teile Kontaktknoten mit Druck > 0 und geschlossene Knoten
        (vorher je Stellung nur die Nebenseite); Gegenprobe: ohne Übertragung nur ein Teil (Fehler nachgestellt)
     c  Min/Max-Marke einer Stellung liegt auf dem Knoten mit dem Wert; mit Explosion zeigen die Bauteilkopien die Werte
        der gezeigten Stellung (auch nach dem Weiterblättern) und keine veralteten Marken
  R  Exact neu gerechnet wie im Programm (Kopie, Feinheit Mittel, Rapid-Vorlauf; ≈ 4–6 h): a am frischen Ergebnis;
     Netz fein an der Blockrundung; b Kraftrichtung in der Gleitphase (Reibverhältnis µ) und Von-Mises des Hakens an der
     Kontaktstelle (Grenzen aus der Messung, Doku 33 „## EX6“)
  RB dieselben Prüfungen am gespeicherten Beispielergebnis (≈ 1 min)
Aufruf: venv\\Scripts\\python.exe tests\\test_ex6.py [A|R|RB]   (ohne Angabe A und RB, je ein eigener Prozess)
"""
import os
import subprocess
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:  # noqa: BLE001
    pass
ERG = []


def check(name, cond, info=""):
    ERG.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def beide_teile(tag, erg, still=False):
    """a: je Stellung mit Normalkraft Druck > 0 und geschlossene Knoten auf beiden Bauteilen. Rückgabe: Liste der Fehler."""
    import numpy as np
    from src.postprocessing import praezise_auswertung as PA
    teil = PA.knoten_teil(erg.netz)
    lf = erg.lastfall()
    folge = {id(x): x for x in list(lf.inkremente) + list(lf.schritte)}.values()
    fehlt, n = [], 0
    for pf in sorted(folge, key=lambda x: float(x.get("zeit") or 0.0)):
        z = (pf.get("contact_summary") or [None])[0] or {}
        if (z.get("normal_force") or 0.0) <= 0.1 or pf.get("nodal_contact_pressure") is None:
            continue
        n += 1
        pr = np.nan_to_num(np.asarray(pf["nodal_contact_pressure"], float))
        st = np.asarray(pf.get("nodal_contact_status"), float)
        for t in np.unique(teil):
            if not ((pr[teil == t] > 0).any() and (np.nan_to_num(st[teil == t]) >= 1).any()):
                fehlt.append((round(float(pf.get("zeit") or 0.0), 3), int(t)))
    if not still:
        check(f"{tag} a: jede Stellung mit Normalkraft – Druck > 0 und geschlossene Knoten auf beiden Teilen ({n} Zeitpunkte)",
              n > 0 and not fehlt, f"fehlt (Zeit, Teil): {fehlt[:8]}")
    return fehlt


def fenster():
    from tests.test_ex4 import fenster as f4
    return f4()


def teil_a():
    import numpy as np
    from src.praezise import kontakt as KT
    from src.postprocessing import praezise_auswertung as PA
    # Gegenprobe: Laden ohne Übertragung → nur ein Teil je Stellung (Stand vor EX6)
    echt = KT.auf_gegenseite
    KT.auf_gegenseite = lambda *a, **k: 0
    try:
        erg0, _ = PA.laden(os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken_praezise"))
    finally:
        KT.auf_gegenseite = echt
    # Gegenprobe (EX6, neues Beispiel 27.11.2026): im alten Beispiel fehlte ohne Übertragung in 21 Stellungen ein Teil (N198
    # nachgestellt); im neuen tragen nach dem Rollentausch beide Teile CalculIX-Werte, ein fehlendes Teil lässt sich daran nicht
    # mehr zeigen. Geprüft wird deshalb, dass die Übertragung Knoten ergänzt, die CalculiX nicht ausgibt.
    f_alt = beide_teile("A Gegenprobe", erg0, still=True)
    erg1, _ = PA.laden(os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken_praezise"))
    lf1 = erg1.lastfall()
    zus = sum(int((np.asarray(pf.get("nodal_contact_uebertragen"), float) > 0.5).sum())
              for pf in list(lf1.inkremente) + list(lf1.schritte) if pf.get("nodal_contact_uebertragen") is not None)
    check("A Gegenprobe: die Übertragung ergänzt Kontaktknoten auf der Gegenseite (ohne sie fehlten Werte, N198)",
          zus > 0, f"{zus} übertragene Knotenwerte, ohne Übertragung fehlend (Zeit, Teil): {len(f_alt)}")
    app, w, meld, pump = fenster()
    check("A Beispiel: Exact-Ergebnis geladen", w.praezise_ergebnis is not None)
    if w.praezise_ergebnis is None:
        return
    beide_teile("A Beispiel", w.praezise_ergebnis)
    f = w.praezise_ergebnis.lastfall().felder
    cs = (f.get("contact_summary") or [None])[0] or {}
    # Werte des gespeicherten Beispiels (EX6, neu gerechnet 27.11.2026; vorher 3,1485 N / 74,22 MPa)
    check("A Beispiel: Kräfte und Liste unverändert (Ende Normalkraft 3,0433 N, p_max 115,01 MPa wie gespeichert)",
          abs((cs.get("normal_force") or 0) - 3.04331) < 1e-3 and abs((cs.get("max_pressure") or 0) - 115.011) < 1e-2,
          f"{cs.get('normal_force')}, {cs.get('max_pressure')}")
    if w.modus != "praezise":
        w.set_modus("praezise")
    w.set_reiter(5)
    pump(20)
    w.result_combo.setCurrentText("Kontaktdruck (MPa)")
    pump(10)
    voll = w._wg_voll()
    folge0 = w._st_folge0(voll)
    pos = [i for i, b in enumerate(folge0) if b["art"] == "stellung"]
    # EX6: „Stellung 4/5“ des Nutzerbilds = Zeit 0,2875 / 0,4125 (altes Beispiel); im neuen Beispiel (mehr Stellungen) die
    # Stellungen mit der nächsten Zeit
    inkr = w.praezise_ergebnis.lastfall().inkremente

    def zeit_pos(i):
        e_ = folge0[i].get("e") or {}
        k_ = e_.get("exact_inkr")
        return float(inkr[int(k_)].get("zeit") or 0.0) if k_ is not None else -1.0
    pos = sorted(pos, key=lambda i: abs(zeit_pos(i) - 0.2875))[:1] + sorted(pos, key=lambda i: abs(zeit_pos(i) - 0.4125))[:1]
    pos = [None, None, None] + pos                       # pos[3] ≈ 0,2875, pos[4] ≈ 0,4125
    # c: Stellung 4 ohne Explosion – Marke am Knoten mit dem größten Wert der gezeigten Fläche
    w.stellung_slider.setValue(pos[3])
    pump(10)
    sp = w._st_w["spiel"]
    v = np.asarray(sp.point_data["Kontaktdruck (MPa)"], float)
    i = int(np.nanargmax(v))
    mx = (w.minmax_values or {}).get("max")
    check("A c: Max-Marke einer Stellung am Punkt mit dem größten Wert (Ort und Wert)",
          mx is not None and np.linalg.norm(np.asarray(mx[0]) - np.asarray(sp.points[i])) < 1e-6 and abs(mx[1] - v[i]) < 1e-9,
          f"{None if mx is None else (np.round(mx[0], 3).tolist(), round(mx[1], 3))} gegen {np.round(sp.points[i], 3).tolist()}, {v[i]:.3f}")
    # … und der Wert ist der gerechnete Knotenwert (kein Überschwingen der Flächendarstellung; vorher 17,19 statt 16,59 MPa)
    e4 = folge0[pos[3]]["e"]
    pf4 = w.praezise_ergebnis.lastfall().inkremente[int(e4["exact_inkr"])]
    p4 = float(np.nanmax(np.asarray(pf4["nodal_contact_pressure"], float)))
    check("A c: Max-Marke = größter Knotendruck der Stellung (±0,5 %)", mx is not None and abs(mx[1] / p4 - 1.0) <= 0.005,
          f"Marke {None if mx is None else round(mx[1], 3)}, Knoten {p4:.3f} MPa")
    tp = np.rint(np.asarray(sp.point_data["_part"])).astype(int)
    check("A c: Stellung 4 – Kontaktdruck in der Anzeige auf beiden Teilen", all((v[tp == t] > 0).any() for t in (0, 1)),
          str({t: int((v[tp == t] > 0).sum()) for t in (0, 1)}))
    # c: Explosion in der Stellung einschalten, dann weiterblättern
    w.EXPLODE_FACTOR = 0.08
    w.explode_btn.setChecked(True)
    pump(10)

    def teile_ok(tag):
        st_w = w._st_w
        teile = (st_w or {}).get("teile") or []
        s = np.asarray(st_w["spiel"].point_data["Kontaktdruck (MPa)"], float) if st_w else None
        gleich = bool(teile) and all(np.allclose(np.asarray(sub.point_data["Kontaktdruck (MPa)"], float), s[ids])
                                     for _a, sub, ids in teile)
        versatz = [tuple(round(x, 3) for x in a.GetPosition()) for a, _s, _i in teile]
        sichtbar_alt = [a for a in w.actors.get("explode", []) if a.GetVisibility()]
        marken = [a for a in w.actors.get("minmax", []) if a.GetVisibility()]
        check(f"A c: Explosion {tag} – Kopien je Bauteil mit Versatz zeigen die Werte der Stellung, keine alten Kopien/Marken",
              gleich and len(set(versatz)) == len(teile) >= 2 and not sichtbar_alt and not marken
              and not st_w["act"].GetVisibility(),
              f"Teile {len(teile)}, Versatz {versatz}, alte Kopien {len(sichtbar_alt)}, Marken {len(marken)}")
    teile_ok("in Stellung 4 eingeschaltet")
    w.stellung_slider.setValue(pos[4])
    pump(10)
    teile_ok("weitergeblättert auf Stellung 5")
    w.explode_btn.setChecked(False)
    pump(10)
    check("A c: Explosion aus – Stellung wieder zusammengesetzt, Marke zurück",
          w._st_w is not None and not w._st_w.get("teile") and w._st_w["act"].GetVisibility()
          and any(a.GetVisibility() for a in w.actors.get("minmax", [])))
    for m in meld:
        print("Meldung:", m, flush=True)


# R: Grenzen aus den Messungen (Doku 33 „## EX6“ Nr. 19–21): Haken-VM im Band 0–0,1 mm um die Druckknoten bei Zeit ≈ 0,5
# V9 9,9 / V8 9,4 MPa (vorher 1,2), am Ende 42,3 / 45,8 MPa (vorher 15,9); Reibverhältnis in der Gleitphase V9 0,200–0,202
# (µ 0,2; mit grob facettierter Rundung 0,57–0,73); Rundung r 0,2 mm bei „Mittel“ h = r/4 = 0,05 mm
VM_KONTAKT_05 = 6.0
VM_KONTAKT_ENDE = 30.0
REIB_TOLERANZ = 0.03
RUNDUNG_KANTE_MAX = 0.075


def haken_vm_kontakt(erg, pf):
    """Größtes Von-Mises des Hakens (Teil 0) im Band 0–0,1 mm um die von CalculiX ausgewerteten Druckknoten (Schnittband
    |y − y_Kraftmitte| < 1 mm, verformte Lage) – wie tests/messung_ex6_schnitt.py."""
    import numpy as np
    from src.postprocessing import praezise_auswertung as PA
    teil = PA.knoten_teil(erg.netz)
    pr = np.nan_to_num(np.asarray(pf["nodal_contact_pressure"], float))
    ueb = pf.get("nodal_contact_uebertragen")
    ueb = np.zeros(len(pr), bool) if ueb is None else np.asarray(ueb, float) > 0.5
    X = np.asarray(erg.netz.knoten, float) + np.asarray(pf["displacements"], float)
    dk = np.where((pr > 0) & ~ueb)[0]
    if not len(dk):
        return 0.0
    mitte = (X[dk] * pr[dk, None]).sum(axis=0) / pr[dk].sum()
    m = np.where((teil == 0) & (np.abs(X[:, 1] - mitte[1]) < 1.0))[0]
    from scipy.spatial import cKDTree
    d, _ = cKDTree(X[dk]).query(X[m])
    vm = np.asarray(pf["nodal_stress_vm"], float)[m]
    return float(vm[d <= 0.1].max()) if (d <= 0.1).any() else 0.0


def reibverhaeltnis(erg, pf):
    """Kraft auf den Haken (−Lagerreaktion) gegen die druckgewichtete Hakennormale an den Druckknoten: Tangential/Normal."""
    import numpy as np
    from src.postprocessing import praezise_auswertung as PA
    from src.praezise import kontakt as KT
    teil = PA.knoten_teil(erg.netz)
    X = np.asarray(erg.netz.knoten, float) + np.asarray(pf["displacements"], float)
    _kn, _h, tri, aussen = KT._oberflaeche_teil(erg.netz, erg.auftrag, 0)
    N = KT.knoten_normalen(X, tri, aussen)
    pr = np.nan_to_num(np.asarray(pf["nodal_contact_pressure"], float))
    m = (teil == 0) & (pr > 0) & (np.linalg.norm(N, axis=1) > 0.5)
    if not m.any():
        return None
    n = (N[m] * pr[m, None]).sum(0)
    n /= np.linalg.norm(n)
    sr = pf.get("support_reactions")
    sr = sr[0] if isinstance(sr, list) else sr
    fk = -np.asarray(sr.get("kraft") or sr.get("force"), float)
    fn = -float(fk @ n)
    return float(np.linalg.norm(fk + fn * n)) / max(fn, 1e-9)


def pruefe_ergebnis(tag, erg):
    """R a–c am Ergebnis `erg` (Exact, Beispiel Schnapphaken, Feinheit Mittel)."""
    import numpy as np
    beide_teile(tag, erg)
    lf = erg.lastfall()
    folge = sorted({id(x): x for x in list(lf.inkremente) + list(lf.schritte)}.values(),
                   key=lambda x: float(x.get("zeit") or 0.0))
    zeit = np.array([float(x.get("zeit") or 0.0) for x in folge])

    def bei(t):
        return folge[int(np.argmin(np.abs(zeit - t)))]
    # Netz: feine Rundung (Code 13 „Kontaktrundung“) an den Blockrundungen r 0,2 (Zylinderflächen 11, 15 im Programm)
    kanten = []
    for nr in (11, 15):
        t6 = erg.netz.flaechen_tri.get(nr)
        if t6 is not None and len(t6):
            K = np.asarray(erg.netz.knoten, float)[np.asarray(t6)[:, :3]]
            kanten += list(np.linalg.norm(K[:, [1, 2, 0]] - K, axis=2).ravel())
    hk = float(np.median(kanten)) if kanten else np.inf
    check(f"{tag} Netz: Blockrundung r 0,2 fein (Kante Median ≤ {RUNDUNG_KANTE_MAX} mm; vorher 0,20)", hk <= RUNDUNG_KANTE_MAX,
          f"{hk:.4f} mm")
    r = [reibverhaeltnis(erg, bei(t)) for t in (0.29, 0.35, 0.41, 0.45)]
    check(f"{tag} b: Kraftrichtung in der Gleitphase – Reibkraft/Normalkraft = µ 0,2 ± {REIB_TOLERANZ} (facettiert 0,57–0,73)",
          all(x is not None and abs(x - 0.2) <= REIB_TOLERANZ for x in r), [None if x is None else round(x, 3) for x in r])
    p5, pe = bei(0.5), folge[-1]
    v5, ve = haken_vm_kontakt(erg, p5), haken_vm_kontakt(erg, pe)
    check(f"{tag} b: Haken-Von-Mises an der Kontaktstelle, Zeit ≈ 0,5 ≥ {VM_KONTAKT_05} MPa (vorher 1,2; V9 9,9)",
          v5 >= VM_KONTAKT_05, f"Zeit {float(p5.get('zeit')):.3f}: {v5:.2f} MPa")
    check(f"{tag} b: Haken-Von-Mises an der Kontaktstelle, Ende ≥ {VM_KONTAKT_ENDE} MPa (vorher 15,9; V9 42,3)",
          ve >= VM_KONTAKT_ENDE and abs(float(pe.get("zeit") or 0.0) - 1.0) < 1e-6, f"Zeit {pe.get('zeit')}: {ve:.2f} MPa")


def teil_r():
    """R: Beispiel (Kopie) wie im Programm neu rechnen – Feinheit Mittel, Rapid-Vorlauf (≈ 4–6 h) – und prüfen;
    `RB`: nur das gespeicherte Beispielergebnis prüfen (vom Programm gerechnet, ≈ 1 min)."""
    import shutil
    import tempfile
    from src.postprocessing import praezise_auswertung as PA
    if len(sys.argv) > 1 and sys.argv[1] == "RB":
        erg, _ = PA.laden(os.path.join(ROOT, "beispiele", "schnapphaken", "Schnapphaken_praezise"))
        pruefe_ergebnis("RB Beispiel", erg)
        return
    ziel = tempfile.mkdtemp(prefix="ex6_r_")
    for f in ("Schnapphaken.json", "Schnapphaken_model.stp", "beispiel.json"):
        shutil.copy(os.path.join(ROOT, "beispiele", "schnapphaken", f), ziel)
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from messung_ex4 import fenster as f4
    app, w, pj, meld, pump = f4(ziel)
    t0 = time.time()
    w.on_solve_praezise()
    while w._praezise_laeuft or getattr(w, "_praezise_thread", None) is not None:
        app.processEvents()
        time.sleep(0.05)
    pump(20)
    print(f"R: Exact gerechnet in {time.time() - t0:.0f} s", flush=True)
    check("R: Exact-Ergebnis vorhanden, volle Last",
          w.praezise_ergebnis is not None and not any("Teilergebnis" in str(h) for h in w.praezise_ergebnis.hinweise))
    if w.praezise_ergebnis is not None:
        pruefe_ergebnis("R", w.praezise_ergebnis)
    for m in meld:
        print("Meldung:", m, flush=True)


if __name__ == "__main__":
    art = sys.argv[1] if len(sys.argv) > 1 else None
    if art is None:
        rc = 0
        for a in ("A", "RB"):
            t0 = time.time()
            r = subprocess.run([sys.executable, __file__, a])
            print(f"Abschnitt {a}: Exit {r.returncode}, {time.time() - t0:.0f} s", flush=True)
            rc = rc or r.returncode
        print("ALLE PASS" if rc == 0 else "FEHLER", flush=True)    # Schlussmarke für die Suite (testauswertung)
        sys.exit(rc)
    t0 = time.time()
    {"A": teil_a, "R": teil_r, "RB": teil_r}[art]()
    n_ok = sum(ERG)
    print(f"ERGEBNIS test_ex6 {art}: {n_ok}/{len(ERG)} PASS, {time.time() - t0:.0f} s", flush=True)
    sys.stdout.flush()
    from tests.prozessende import beenden
    beenden(0 if all(ERG) else 1)
