"""
Solver-Validierung (1-Klick-Test): rechnet ALLE Testfälle durch und vergleicht mit den Sollwerten.

    venv\\Scripts\\python.exe validation\\run_validation.py          # alles in der Konsole, Bericht REPORT.md
    venv\\Scripts\\python.exe validation\\run_validation.py --gui    # Fenster mit "Alle Tests starten" (Solver_Validierung.bat)
    venv\\Scripts\\python.exe validation\\run_validation.py --only K4_Hertz_Zylinder TEST_test_contact
    venv\\Scripts\\python.exe validation\\run_validation.py --list   # alle Fall-IDs anzeigen
    venv\\Scripts\\python.exe validation\\run_validation.py --case T01_Zugstab_Kraft   # ein Fall (JSON-Ausgabe)
    venv\\Scripts\\python.exe validation\\run_validation.py --jobs 1   # nacheinander (Standard: 3 Fälle gleichzeitig)

Zwei Gruppen von Testfällen (beide werden automatisch gefunden – neue Fälle brauchen keine Änderung hier):
  1. Validierungsfälle  validation/cases/<ID>.json/.stp/.probes.json  (erzeugt von generate_cases.py, Beschreibung
     CASES.md): durchlaufen die echte App – Projekt laden → voxelisieren → lösen → Messgrößen mit Sollwert vergleichen.
     Messgrößen (Feld "field" in .probes.json):
        ux/uy/uz            Verschiebung am Punkt [mm]
        sxx/syy/szz/svm     Spannung σxx/σyy/σzz bzw. Von-Mises am Punkt [MPa]
        <feld>_diff         Differenz zwischen "point" und "point2"
        bolt_force          erreichte Schraubenkraft [N]
        contact_force       Normalkraft des Kontakts (Index "contact", Standard 0) [N]
        friction_force      resultierende Reibkraft des Kontakts [N]
        contact_pmax        maximaler (geglätteter) Kontaktdruck [MPa]
        sproj               Normalspannung n·σ·n entlang der Richtung "dir" (Modellsystem), nur mit "points" [MPa]
        reaction_force/_moment  Kraft [N] bzw. Moment [Nmm] eines Lagers/Gelenks (Index "support", Richtung "dir"); optional "ref" =
                            Bezugsgröße der Abweichung bei Sollwert 0
     Punkte und Richtungen stehen im Modellsystem (CAD); mit grid_frame im Projekt werden Punkte mit R in den Rahmen
     des Voxelnetzes umgerechnet (die Ergebnisse stehen im Modellsystem).
     Punktwerte: trilineare Ansatzfunktionen des Voxels (VoxelFieldMapper), Baugruppe: Voxel mit größerem Füllanteil.
     Mit "modus": "praezise" in der .probes.json (Fälle P*, ab PR2) rechnet der Fall im Präzisionsmodus: Tet10-Netz und
     CalculiX über fem_api.praezise_rechnen (ohne Fenster, ohne GPU), Netzvorgaben aus "netz"; Punktwerte mit den
     quadratischen Formfunktionen des Tet10; keine Nachrechnung mit feinerem Netz.
  2. Regressionstests   tests/test_*.py  (ID "TEST_<Dateiname>"): Prüfungen mit "PASS|FAIL Name | Info"-Zeilen
     (Kontakt am Solver, Solver-Physik, GUI Speichern/Laden). Jede Prüfung erscheint als eigene Zeile.

Jeder Fall läuft in einem eigenen Prozess (GPU-Speicher wird danach freigegeben); ab v4.2.9 bis zu --jobs Fälle
gleichzeitig (SuitePlanner: längste zuerst, GPU- und Arbeitsspeicher-Budget; Messreihe Doku 33 Paket SUITE). Ergebnis: REPORT.md (aktueller
Lauf mit Trend), HISTORY.md / history.jsonl (Protokoll aller Läufe).
"""
import os
import sys
import json
import time
import glob
import argparse
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CASES_DIR = os.path.join(HERE, "cases")
TESTS_DIR = os.path.join(ROOT, "tests")
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)
import testauswertung  # noqa: E402  – gemeinsamer Leser der Testausgaben (TS1)
TEST_PREFIX = "TEST_"
RESULT_TAG = "@@RESULT@@"
# TS1/V1: Fälle, deren Sollwert aus eigenen Rechnungen (Netzfolge/Extrapolation) stammt, nicht aus einer unabhängigen Formel:
# der Bericht zählt sie getrennt als „Regression“ (Sollwert und Toleranz unverändert).
REGRESSION_FAELLE = {
    "P13_Gummipuffer_Kraft_Weg": "Sollwert = Extrapolation eigener Tet10-Netzfolge (Gummi, Doku 51 / 33)",
    "P20_ORing": "Sollwert = Extrapolation eigener Netzfolge, Kontaktsteifigkeit an diesem Fall eingestellt (Doku 51 / 33)",
}
MIN_PUNKTE_ANTEIL = 0.9      # TS1/V6: Mittelwert-/Maximum-Messgrößen verlangen mindestens 90 % gültige Punkte (vorher 50 %)


def min_punkte(n):
    """Mindestzahl gültiger Punkte bei n Messpunkten (aufgerundet)."""
    import math
    return math.ceil(round(n * MIN_PUNKTE_ANTEIL, 9))

# Nachrechnen mit feinerem Netz (ab v3.7.1): liegt eine Messgröße eines Validierungsfalls außerhalb der Toleranz, wird
# der Fall eine Stufe feiner wiederholt, bis alles in der Toleranz liegt oder die feinste Stufe gerechnet ist. Stufen =
# Ziel-Voxelzahlen der App (src/main.py RESOLUTION_PRESETS: Sehr Grob … Sehr Fein). Bewertet (Zählung, ✅/❌) wird nur
# der Originallauf; die Nachrechnungen stehen in Klammern daneben.
REFINE_LEVELS = [("Sehr Grob", 100_000), ("Grob", 300_000), ("Mittel", 1_000_000), ("Fein", 2_500_000),
                 ("Sehr Fein", 5_000_000)]
REFINE_MIN_STEP = 1.3        # nächste Stufe muss mindestens 1,3× so viele Voxel haben


def peak_ram_mb(proc=None):
    """Spitze des Arbeitsspeichers (Working Set) [MB] eines beendeten Popen-Prozesses bzw. des eigenen Prozesses (Windows,
    nur zur Planung der Suite); None, wenn nicht abfragbar."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = k32.GetCurrentProcess() if proc is None else wintypes.HANDLE(int(proc._handle))
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return round(pmc.PeakWorkingSetSize / 2 ** 20)
    except Exception:  # noqa: BLE001
        pass
    return None


class RamWatch:
    """Arbeitsspeicher-Spitze eines Prozessbaums (der venv-Starter python.exe startet den eigentlichen Interpreter als
    Kindprozess): fragt alle 0,5 s die Spitzenwerte (peak_wset) ab, nur zur Planung der Suite."""

    def __init__(self, pid):
        import threading
        self.peak = None
        self._stop = threading.Event()
        try:
            import psutil
            self._root = psutil.Process(pid)
        except Exception:  # noqa: BLE001
            return
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                procs = [self._root] + self._root.children(recursive=True)
                v = sum(getattr(p_.memory_info(), "peak_wset", 0) for p_ in procs) / 2 ** 20
                self.peak = max(self.peak or 0, round(v))
            except Exception:  # noqa: BLE001 – Prozess beendet
                pass
            self._stop.wait(0.5)

    def stop(self):
        self._stop.set()
        return self.peak


def run_test_script(case_id):
    """Regressionstest tests/<name>.py ausführen; jede PASS/FAIL-Zeile wird eine Prüfung (Feld 'check').
    Gestartet über tests/testhelfer.py (unbehandelte Ausnahmen werden zur FAIL-Zeile), gelesen mit
    tests/testauswertung.py – derselbe Leser wie die pytest-Hülle (TS1: eingerückte Zeilen, Exit-Code, Traceback auf stderr,
    Schlussmarke, Mindestzahl Prüfungen, SKIP-Zeilen)."""
    name = case_id[len(TEST_PREFIX):]
    path = os.path.join(TESTS_DIR, name + ".py")
    t0 = time.time()
    def starte():
        pr_ = subprocess.Popen([sys.executable, os.path.join(TESTS_DIR, "testhelfer.py"), path], cwd=ROOT, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        rw_ = RamWatch(pr_.pid)
        so_, se_ = pr_.communicate()
        return pr_, so_, se_, rw_.stop()

    proc, stdout, stderr, ram_mb = starte()
    out = stdout or ""
    wiederholt = ""
    if (testauswertung.ist_abbau_absturz(testauswertung.auswerten(out, stderr, proc.returncode), proc.returncode, stderr)
            and time.time() - t0 < 600):
        # Absturz beim Beenden nach vollständiger, grüner Ausgabe (bekannte Eigenheit): einmal wiederholen, sichtbar vermerken
        proc, stdout, stderr, ram_mb = starte()
        out = stdout or ""
        wiederholt = "erster Lauf: Absturz beim Beenden (0xC0000005), Wiederholung " + ("grün" if proc.returncode == 0 else "ebenfalls abgestürzt")
    title = name
    try:
        with open(path, encoding="utf-8") as fh:
            doc = fh.read().split('"""')
        if len(doc) > 1:
            title = doc[1].strip().splitlines()[0]
    except OSError:
        pass
    urteil = testauswertung.auswerten(out, stderr, proc.returncode, skript=name + ".py")
    probes, seen = [], {}
    for ok, nm, info in urteil["proben"]:
        seen[nm] = seen.get(nm, 0) + 1
        if seen[nm] > 1:                                     # gleicher Name mehrfach → durchnummerieren
            nm = f"{nm} ({seen[nm]})"
        probes.append({"name": nm, "field": "check", "expected": 1.0, "value": 1.0 if ok else 0.0,
                       "deviation": 0.0 if ok else 1.0, "tol": 0.0, "ok": ok, "info": info})
    messages = [wiederholt] if wiederholt else []
    for nm, grund in urteil["skips"]:                        # Auslassungen sichtbar machen (zählen nicht als bestanden)
        messages.append(f"SKIP {nm} | {grund}")
    if urteil["fehler"]:
        messages += urteil["fehler"]
        tail = (stderr or "").strip().splitlines()
        # als Fehlschlag zählen – sonst erscheint ein Abbruch in der Summe nur als "weniger Messgrößen"
        zusatz = [f for f in urteil["fehler"] if not f.endswith("fehlgeschlagen")]
        if zusatz and probes:
            probes.append({"name": "Testskript fehlerfrei durchgelaufen", "field": "check", "expected": 1.0, "value": 0.0,
                           "deviation": 1.0, "tol": 0.0, "ok": False,
                           "info": "; ".join(zusatz) + ((" | " + tail[-1]) if tail else "")})
        elif not probes and not urteil["skips"]:
            messages.append(tail[-1] if tail else f"Exit-Code {proc.returncode}")
    res = {"id": case_id, "title": title, "probes": probes, "time": time.time() - t0, "voxels": 0, "iterations": 0,
           "converged": bool(probes) and not urteil["rot"], "messages": messages, "kind": "test", "ram_mb": ram_mb,
           "auslassungen": urteil["skips"], "n_pruefungen": len(probes)}
    if not probes:
        if urteil["skips"] and not urteil["fehler"]:
            res["converged"] = True                          # ganzes Skript ausgelassen: kein Fehler, aber keine Prüfung
            res["nur_ausgelassen"] = True
        else:
            res["error"] = (urteil["fehler"] or ["keine Prüfungen gefunden"])[-1]
    return res


# =============================================================================================
# Ein Fall (läuft im Unterprozess)
# =============================================================================================
def run_case_praezise(case_id, meta):
    """Validierungsfall im Präzisionsmodus ("modus": "praezise" in .probes.json; PR2, Doku 51 § 5): Projekt ohne Fenster
    über fem_api.praezise_rechnen (Tet10, CalculiX), Netzvorgaben aus "netz" der .probes.json. Messgrößen wie im
    Schnellmodus; Punktwerte mit den quadratischen Formfunktionen des Tet10 (frd_lesen.Tet10Sonde)."""
    import numpy as np
    sys.path.insert(0, ROOT)
    t0 = time.time()
    from src.fem_api import praezise_rechnen
    t_imp = time.time()
    messages = []
    try:
        e = praezise_rechnen(os.path.join(CASES_DIR, f"{case_id}.json"), **(meta.get("netz") or {}),
                             **(meta.get("optionen") or {}))
    except Exception as ex:  # noqa: BLE001 – Fehler des Falls als Ergebnis melden
        return {"id": case_id, "title": meta["title"], "probes": [], "messages": messages, "kind": "praezise",
                "error": "keine Lösung – " + str(getattr(ex, "meldung", ex)).replace("\n", " / ")}
    t_solve = time.time()
    lf = e.lastfall()
    key = {"sxx": "nodal_stress_xx", "syy": "nodal_stress_yy", "szz": "nodal_stress_zz", "sxy": "nodal_stress_xy",
           "syz": "nodal_stress_yz", "sxz": "nodal_stress_xz", "svm": "nodal_stress_vm", "peeq": "nodal_peeq",
           "temp": "nodal_temperature", "hfl": "nodal_heat_flux"}                # TM2: Temperatur (°C), W/m²
    teiler = {"peeq": 100.0}                                 # Programmgröße in %, Messgröße als Anteil
    cur = {"f": lf.felder, "lf": lf}

    def feld(name):
        if name in ("ux", "uy", "uz"):
            return np.asarray(cur["f"]["displacements"])[:, "xyz".index(name[1])]
        return np.asarray(cur["f"][key[name]], float) / teiler.get(name, 1.0)

    def werte(pts, f, pr):
        if f == "sproj":
            n = np.asarray(pr["dir"], float)
            n = n / np.linalg.norm(n)
            g = {k: feld(k) for k in ("sxx", "syy", "szz", "sxy", "syz", "sxz")}
            v = (n[0] ** 2 * g["sxx"] + n[1] ** 2 * g["syy"] + n[2] ** 2 * g["szz"]
                 + 2.0 * (n[0] * n[1] * g["sxy"] + n[1] * n[2] * g["syz"] + n[0] * n[2] * g["sxz"]))
        else:
            v = feld(f)
        if getattr(e, "_sonde", None) is None:
            from src.praezise.frd_lesen import Tet10Sonde
            e._sonde = Tet10Sonde(e.netz.knoten, e.netz.tets)
        return e._sonde.werte(np.asarray(pts, float).reshape(-1, 3), v)

    def waehle(k, lastfall=None):
        cur["lf"] = e.lastfall(lastfall)                     # PR4: Messgröße je Lastfall ("lastfall" in der .probes.json)
        l_ = cur["lf"]
        cur["f"] = l_.felder if k is None or int(k) >= len(l_.schritte) else l_.schritte[int(k) - 1]

    def messwert(pr):
        f = pr["field"]
        if f == "reaction_ratio":                            # PR6: Verhältnis zweier Komponenten einer Lagerreaktion
            sr = cur["f"].get("support_reactions") or []
            k_ = pr.get("support", 0)
            if len(sr) <= k_:
                return float("nan")
            d1, d2 = (np.asarray(pr[k], float) / np.linalg.norm(pr[k]) for k in ("dir", "dir2"))
            return float(np.dot(sr[k_]["force"], d1)) / float(np.dot(sr[k_]["force"], d2))
        if f in ("reaction_force", "reaction_moment"):
            sr = cur["f"].get("support_reactions") or []
            k_ = pr.get("support", 0)
            d_ = np.asarray(pr["dir"], float)
            return float(np.dot(sr[k_]["force" if f == "reaction_force" else "moment"], d_ / np.linalg.norm(d_))) \
                if len(sr) > k_ else float("nan")
        if f in ("waermestrom", "bilanz"):                   # TM2: Wärmestrom einer Fläche (W) bzw. abgeführt/zugeführt
            wb = cur["f"].get("waermebilanz") or {}
            if f == "bilanz":
                return float(wb["abgefuehrt_w"]) / float(wb["zugefuehrt_w"]) if wb.get("zugefuehrt_w") else float("nan")
            z_ = (wb.get("zeilen") or [])[pr.get("zeile", 0)]
            return float("nan") if z_.get("watt") is None else float(z_["watt"])
        if f in ("fuge_watt", "fuge_sprung", "fuge_ta", "fuge_tb"):   # TM3: Fuge zwischen Bauteilen (W, K, °C)
            fz = (cur["f"].get("waermebilanz") or {}).get("fugen") or []
            k_ = pr.get("fuge", 0)
            if len(fz) <= k_:
                return float("nan")
            v_ = fz[k_][{"fuge_watt": "watt", "fuge_sprung": "sprung_k", "fuge_ta": "t_a", "fuge_tb": "t_b"}[f]]
            return float("nan") if v_ is None else float(v_)
        if f == "bolt_force":                                # PR6: Reaktion am Vorspannknoten
            bf = cur["f"].get("bolt_forces") or []
            return float(bf[0]) if len(bf) else float("nan")
        if f in ("contact_force", "friction_force", "contact_pmax", "friction_mu"):   # PR6: Kontaktkraft je Paar
            summ = cur["f"].get("contact_summary") or []
            k_ = pr.get("contact", 0)
            row = summ[k_] if len(summ) > k_ else None
            if row is None:
                return float("nan")
            if f == "friction_mu":                           # Coulomb-Grenze beim Gleiten: ∫|τ| dA / ∫p dA
                return float(row.get("reib_verhaeltnis", float(row["friction_force"]) / float(row["normal_force"])))
            key_ = {"contact_force": "normal_force", "friction_force": "friction_force", "contact_pmax": "max_pressure"}[f]
            return float(row[key_])
        if "points" in pr:
            vals = werte(pr["points"], f, pr)
            exp_ = float(pr["expected"])
            devs = (vals - exp_) / abs(exp_)
            devs = devs[np.isfinite(devs)]
            punkt_zahl[pr["name"]] = f"{len(devs)}/{len(pr['points'])}"
            if len(devs) < max(3, min_punkte(len(pr["points"]))):          # TS1/V6: mindestens 90 % gültig
                raise ValueError(f"nur {len(devs)} von {len(pr['points'])} Punkten im Netz (verlangt ≥ {MIN_PUNKTE_ANTEIL:.0%})")
            d_ = float(devs.mean()) if pr.get("stat") == "mean" else float(devs[np.argmax(np.abs(devs))])
            return exp_ * (1.0 + d_) if exp_ > 0 else exp_ * (1.0 - d_)
        if f.endswith("_diff"):
            return float(werte(pr["point"], f[:-5], pr)[0] - werte(pr["point2"], f[:-5], pr)[0])
        return float(werte(pr["point"], f, pr)[0])

    probes = []
    punkt_zahl = {}                                          # TS1/V6: gültige Punkte je Mittelwert-/Maximum-Messgröße
    for pr in meta["probes"]:
        try:
            if pr.get("schritt_diff"):
                k1, k2 = pr["schritt_diff"]
                waehle(k1, pr.get("lastfall"))
                v1 = messwert(pr)
                waehle(k2, pr.get("lastfall"))
                val = v1 - messwert(pr)
            else:
                waehle(pr.get("schritt"), pr.get("lastfall"))
                val = messwert(pr)
        except Exception as ex:  # noqa: BLE001
            val = float("nan")
            messages.append(f"Messpunkt {pr['name']}: {ex}")
        finally:
            waehle(None)
        exp = float(pr["expected"])
        ref_ = abs(float(pr["ref"])) if pr.get("ref") else abs(exp)
        dev = (val - exp) / ref_ if ref_ != 0 else float("nan")
        ok = bool(np.isfinite(dev) and abs(dev) <= pr["tol"])
        probes.append({"name": pr["name"], "field": pr["field"], "expected": exp, "value": val, "deviation": dev,
                       "tol": pr["tol"], "ok": ok, "est": None, "punkte": punkt_zahl.get(pr["name"])})
    g = e.netz_info["guete"]
    try:                                                    # VR1: Ergebnisbild je Fall, falls noch keins liegt
        from validation import fallbild
        fallbild.speichere_praezise(e, case_id)
    except Exception as ex:  # noqa: BLE001 – das Bild darf die Rechnung nie stören
        messages.append(f"Ergebnisbild nicht erzeugt: {ex}")
    t_end = time.time()
    phases = {"import": t_imp - t0, "solve": t_solve - t_imp, "post": t_end - t_solve,
              **{k: v for k, v in e.zeiten.items()}}
    return {"id": case_id, "title": meta["title"], "probes": probes, "time": t_end - t0, "kind": "praezise",
            "voxels": 0, "fhg": int(g["fhg"]), "tets": int(g["tets"]), "iterations": -1, "resolution": None,
            "converged": True, "bcs": len(e.auftrag.randbedingungen), "messages": messages + list(e.hinweise),
            "hints": [], "phases": phases, "netz": meta.get("netz") or {}, "ram_mb": peak_ram_mb(),
            "guete": {k: g[k] for k in ("minSJ_min", "gamma_min", "seitenverh_max", "kante_min", "begradigt")}}


def run_case(case_id, res_override=None):
    if case_id.startswith(TEST_PREFIX):                     # Regressionstest (tests/test_*.py)
        print(RESULT_TAG + json.dumps(run_test_script(case_id)), flush=True)
        return
    meta0 = json.load(open(os.path.join(CASES_DIR, f"{case_id}.probes.json"), encoding="utf-8"))
    if meta0.get("modus") == "praezise":                    # Präzisionsmodus (PR2): ohne Fenster, ohne GPU
        print(RESULT_TAG + json.dumps(run_case_praezise(case_id, meta0)), flush=True)
        return
    t_proc = time.time()
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, ROOT)
    import numpy as np
    import tempfile
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    import src.main as M
    from src.geometry import grid_frame as GF_
    from src.physics.field_mapping import VoxelFieldMapper
    t_imp = time.time()

    project = os.path.join(CASES_DIR, f"{case_id}.json")
    resolution = json.load(open(project, encoding="utf-8")).get("resolution")
    if res_override:                                        # Nachrechnung: Projektkopie mit feinerer Auflösung
        d = json.load(open(project, encoding="utf-8"))
        d["resolution"] = int(res_override)
        d["cad_path"] = os.path.join(CASES_DIR, d["cad_path"])
        project = os.path.join(tempfile.mkdtemp(prefix="fem_nachrechnung_"), f"{case_id}.json")
        json.dump(d, open(project, "w", encoding="utf-8"))
        resolution = int(res_override)
    meta = json.load(open(os.path.join(CASES_DIR, f"{case_id}.probes.json"), encoding="utf-8"))
    messages = []
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (project, ""))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    for n in ("warning", "critical", "information"):
        setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: messages.append(f"{_n}: {a[1] if len(a) > 1 else ''} {a[2] if len(a) > 2 else ''}")))
    # Modale Dialoge als Objekt (box.exec()) warten ohne Bildschirm ewig auf einen Klick – Prozess ohne CPU (Hänger der
    # H3-Nachrechnung „Fein“ in L3, Doku 33 § Q4): als Meldung festhalten und wie „Abbrechen“ behandeln
    from PySide6.QtWidgets import QDialog

    def _dialog_exec(self_, *a, **k):
        messages.append(f"Dialog: {self_.windowTitle()} {self_.text() if hasattr(self_, 'text') else ''}".strip())
        return int(QDialog.Rejected)
    QDialog.exec = _dialog_exec
    QMessageBox.exec = _dialog_exec

    t0 = time.time()
    w = M.MainWindow()
    # Fehlerdialog des Hauptfensters (z. B. Modellprüfung „Arbeitsspeicher reicht nicht“) als Meldung statt Dialog
    w._show_error_dialog = lambda title, short_text, details="": messages.append(f"critical: {title}: {short_text}")
    w.update_results_visualization = lambda *a, **k: None     # Anzeige wird für den Test nicht gebraucht
    # Zeitanteil Voxelisieren (nur gemessen, Ablauf unverändert; Paket SUITE)
    t_vox = [0.0]
    _on_voxelize = w.on_voxelize

    def _timed_voxelize(*a, **k):
        t_ = time.time()
        try:
            return _on_voxelize(*a, **k)
        finally:
            t_vox[0] += time.time() - t_

    w.on_voxelize = _timed_voxelize
    t_win = time.time()
    w.on_load_project()
    t_load = time.time()
    n_bcs = len(w.bcs)
    w.on_solve()
    t_solve = time.time()
    res = w.computed_results or {}
    if res.get("displacements") is None:                    # Rechnung nicht gestartet oder abgebrochen: klarer Fehler
        crit = [m for m in messages if m.startswith(("critical", "Dialog"))]
        knapp = any("reicht nicht" in m for m in crit)       # Modellprüfung: Speicher (z. B. neben parallelen Fällen)
        print(RESULT_TAG + json.dumps({"id": case_id, "title": meta["title"], "probes": [], "messages": messages,
                                       "error": "keine Lösung – " + (crit[0] if crit else "Rechnung nicht gestartet"),
                                       "speicher_knapp": knapp, "resolution": resolution, "ram_mb": peak_ram_mb()}),
              flush=True)
        return
    vox = w.actors["voxel"][0].mapper.GetInput()
    mapper = VoxelFieldMapper(vox)

    def fields_von(r_):
        u = np.asarray(r_.get("displacements"))
        return {
            "sxx": r_.get("nodal_stress_xx"), "syy": r_.get("nodal_stress_yy"), "szz": r_.get("nodal_stress_zz"),
            "sxy": r_.get("nodal_stress_xy"), "syz": r_.get("nodal_stress_yz"), "sxz": r_.get("nodal_stress_xz"),
            "svm": r_.get("nodal_stress_vm"),
            "ux": u[:, 0] if u.ndim == 2 else None, "uy": u[:, 1] if u.ndim == 2 else None, "uz": u[:, 2] if u.ndim == 2 else None,
            "temp": r_.get("nodal_temperature"), "hfl": r_.get("nodal_heat_flux"),          # TR1: °C, W/m²
        }
    # Lastschritte (Doku 48): "cur" = Ergebnis, aus dem die Messgröße gelesen wird – ohne Schlüssel "schritt" das letzte
    cur = {"res": res, "fields": fields_von(res)}
    schritte_ = list(res.get("schritte") or [])
    # Gitterausrichtung (F21): Ergebnisse stehen im Modellsystem, das Voxelnetz im Rahmen → Messpunkte (Modellsystem)
    # mit R in den Rahmen (x' = R·x). Ohne grid_frame im Projekt ist R = I (Messpunkte unverändert).
    R_ = np.asarray(w._grid_R(), dtype=np.float64)

    def to_frame(p):
        return np.asarray(p, dtype=np.float64) @ R_.T

    def field_of(pr):
        """Knotenfeld einer Messgröße; "sproj": Normalspannung n·σ·n entlang der Richtung "dir" (Modellsystem)."""
        if pr["field"] != "sproj":
            return np.asarray(cur["fields"][pr["field"]])
        n = np.asarray(pr["dir"], dtype=np.float64)
        n = n / np.linalg.norm(n)
        g = {k: np.asarray(cur["fields"][k], dtype=np.float64) for k in ("sxx", "syy", "szz", "sxy", "syz", "sxz")}
        return (n[0] ** 2 * g["sxx"] + n[1] ** 2 * g["syy"] + n[2] ** 2 * g["szz"]
                + 2.0 * (n[0] * n[1] * g["sxy"] + n[1] * n[2] * g["syz"] + n[0] * n[2] * g["sxz"]))

    def at(name, pt):
        v = mapper.interpolate(to_frame([pt]), {"v": np.asarray(cur["fields"][name])})["v"]
        return float(v[0])

    # Fehlerschätzer ("Spannungsunsicherheit (%)") an der Messstelle – zum Vergleich mit der echten Abweichung
    err_rel = res.get("nodal_stress_err_rel")

    def est(pts):
        if err_rel is None:
            return None
        v = mapper.interpolate(to_frame(pts), {"e": np.asarray(err_rel)})["e"]
        v = v[np.isfinite(v)]
        return float(v.max()) if len(v) else None

    def waehle_schritt(k):
        """Ergebnis des Lastschritts k (1 … N) zur Messung wählen; None / N = letzter Schritt."""
        if k is None or int(k) >= len(schritte_) + 1:
            cur["res"], cur["fields"] = res, fields_von(res)
            return
        st = schritte_[int(k) - 1]
        GF_.ergebnis_ins_modell(st, R_)                       # wie das Ergebnis des letzten Schritts im Modellsystem
        cur["res"], cur["fields"] = st, fields_von(st)

    def messwert(pr):
        """Messwert einer Prüfgröße aus dem gewählten Ergebnis; Rückgabe (Wert, Fehlerschätzer)."""
        f = pr["field"]
        p_est = None
        res = cur["res"]
        if True:
            if f == "bolt_force":
                bf = res.get("bolt_forces") or []
                val = float(bf[0]) if len(bf) else float("nan")
            elif f in ("waermestrom", "bilanz"):               # TR1: Wärmestrom einer Fläche (W) bzw. abgeführt/zugeführt
                wb = res.get("waermebilanz") or {}
                if f == "bilanz":
                    val = float(wb["abgefuehrt_w"]) / float(wb["zugefuehrt_w"]) if wb.get("zugefuehrt_w") else float("nan")
                else:
                    z_ = (wb.get("zeilen") or [])[pr.get("zeile", 0)]
                    val = float("nan") if z_.get("watt") is None else float(z_["watt"])
            elif f in ("fuge_watt", "fuge_sprung", "fuge_ta", "fuge_tb"):   # TR2: Fuge zwischen Bauteilen in Rapid
                fz = (res.get("waermebilanz") or {}).get("fugen") or []
                k_ = pr.get("fuge", 0)
                val = (float(fz[k_][{"fuge_watt": "watt", "fuge_sprung": "sprung_k", "fuge_ta": "t_a", "fuge_tb": "t_b"}[f]])
                       if len(fz) > k_ else float("nan"))
            elif f in ("contact_force", "friction_force", "contact_pmax"):
                summ = (res.get("contact") or {}).get("summary") or []
                row = summ[pr.get("contact", 0)] if len(summ) > pr.get("contact", 0) else None
                key = {"contact_force": "normal_force", "friction_force": "friction_force", "contact_pmax": "max_pressure"}[f]
                val = float(row[key]) if row is not None else float("nan")
            elif f in ("reaction_force", "reaction_moment"):
                # Lagerreaktion eines festen Lagers bzw. Gelenks (Index "support") entlang "dir" – die Kraft (bzw. das Moment um
                # den Flächenschwerpunkt/Gelenkpunkt), die die Verschiebungslösung tatsächlich überträgt (ab v4.2.11:
                # Gleichgewicht der Kontaktkräfte, Doku 25 § 15; Gelenk ab v4.2.12)
                sr = res.get("support_reactions") or []
                k_ = pr.get("support", 0)
                d_ = np.asarray(pr["dir"], dtype=np.float64)
                key_ = "force" if f == "reaction_force" else "moment"
                val = float(np.dot(sr[k_][key_], d_ / np.linalg.norm(d_))) if len(sr) > k_ else float("nan")
            elif "points" in pr:
                # statistische Messgröße (ab v3.5.0): Abweichung je Punkt, Mittel oder betragsgrößte
                pts = np.asarray(pr["points"], dtype=np.float64)
                vals = mapper.interpolate(to_frame(pts), {"v": field_of(pr)})["v"]
                exp_ = float(pr["expected"])
                devs = (vals - exp_) / abs(exp_)
                devs = devs[np.isfinite(devs)]
                punkt_zahl[pr["name"]] = f"{len(devs)}/{len(pts)}"
                if len(devs) < max(3, min_punkte(len(pts))):                # TS1/V6: mindestens 90 % gültig
                    raise ValueError(f"nur {len(devs)} von {len(pts)} Punkten im Voxelnetz (verlangt ≥ {MIN_PUNKTE_ANTEIL:.0%})")
                d_ = float(devs.mean()) if pr.get("stat") == "mean" else float(devs[np.argmax(np.abs(devs))])
                p_est = est(pts)
                val = exp_ * (1.0 + d_) if exp_ > 0 else exp_ * (1.0 - d_)
            elif f.endswith("_diff"):
                base = f[:-5]
                val = at(base, pr["point"]) - at(base, pr["point2"])
            else:
                val = at(f, pr["point"])
                if f.startswith("s"):
                    p_est = est(np.asarray([pr["point"]], dtype=np.float64))
        return val, p_est

    probes = []
    punkt_zahl = {}                                          # TS1/V6: gültige Punkte je Mittelwert-/Maximum-Messgröße
    for pr in meta["probes"]:
        f = pr["field"]
        p_est = None
        try:
            if pr.get("schritt_diff"):                       # Differenz zweier Lastschritte: [k1, k2] = Wert(k1) − Wert(k2)
                k1, k2 = pr["schritt_diff"]
                waehle_schritt(k1)
                v1, _ = messwert(pr)
                waehle_schritt(k2)
                v2, _ = messwert(pr)
                val = v1 - v2
            else:
                waehle_schritt(pr.get("schritt"))
                val, p_est = messwert(pr)
        except Exception as e:  # noqa: BLE001
            val = float("nan")
            messages.append(f"Messpunkt {pr['name']}: {e}")
        finally:
            waehle_schritt(None)
        exp = float(pr["expected"])
        # "ref": Bezugsgröße der Abweichung, wenn der Sollwert 0 ist (z. B. Moment am Gelenk bezogen auf das Einspannmoment)
        ref_ = abs(float(pr["ref"])) if pr.get("ref") else abs(exp)
        dev = (val - exp) / ref_ if ref_ != 0 else float("nan")
        ok = bool(np.isfinite(dev) and abs(dev) <= pr["tol"])
        probes.append({"name": pr["name"], "field": f, "expected": exp, "value": val, "deviation": dev, "tol": pr["tol"], "ok": ok,
                       "est": p_est, "punkte": punkt_zahl.get(pr["name"])})

    # Hinweise der App zum Ergebnis (wie nach einer Rechnung in der App), zur Bewertung der Warnungen
    hints = []
    try:
        vox.point_data["Spannung Von-Mises (MPa)"] = np.asarray(res["nodal_stress_vm"])
        vox.point_data["Verschiebung"] = np.asarray(res["displacements"])
        w._update_result_warnings()
        hints = [{"kind": h_["kind"], "level": h_["level"], "text": h_.get("text", "")}
                 for h_ in (getattr(w, "result_warnings", None) or [])]
        tw = w.wait_thin_wall_check()
        if tw:
            hints.append({"kind": "wandstaerke", "level": "hinweis", "text": tw})
    except Exception as e:  # noqa: BLE001 – Hinweise dürfen die Validierung nicht verhindern
        messages.append(f"Hinweise nicht auswertbar: {e}")

    try:                                                    # VR1: Ergebnisbild je Fall, falls noch keins liegt
        from validation import fallbild
        fallbild.speichere_rapid(vox, res, case_id)
    except Exception as e:  # noqa: BLE001 – das Bild darf die Rechnung nie stören
        messages.append(f"Ergebnisbild nicht erzeugt: {e}")

    t_end = time.time()
    # Zeitanteile und GPU-Speicher (Warp-Speicherpool, Spitze) – nur zur Planung der Suite, ohne Einfluss auf die Werte
    phases = {"import": t_imp - t_proc, "window": t_win - t0, "load": t_load - t_win, "solve": t_solve - t_load,
              "post": t_end - t_solve, "voxelize": t_vox[0]}
    pool_mb = None
    try:
        import warp as wp
        pool_mb = wp.get_mempool_used_mem_high("cuda:0") / 2 ** 20
    except Exception:  # noqa: BLE001
        pass
    out = {"id": case_id, "title": meta["title"], "probes": probes, "time": t_end - t0,
           "voxels": int(vox.n_cells), "iterations": int(res.get("iterations", -1)), "resolution": resolution,
           "converged": bool(res.get("converged", False)), "bcs": n_bcs, "messages": messages, "hints": hints,
           "phases": phases, "gpu_pool_mb": pool_mb, "ram_mb": peak_ram_mb()}
    print(RESULT_TAG + json.dumps(out), flush=True)


# =============================================================================================
# Bericht
# =============================================================================================
def unit_of(field):
    if field == "check":
        return ""
    return "mm" if field.startswith("u") else ("N" if field in ("bolt_force", "contact_force", "friction_force", "reaction_force") else ("Nmm" if field == "reaction_moment" else "MPa"))


HISTORY_JSONL = os.path.join(HERE, "history.jsonl")
# je Fall für den Planer (ab v4.2.9): Wanduhrzeit des Prozesses [s], GPU-Speicher (nvidia-smi, nur bei jobs = 1 einem Fall
# zuzuordnen) und Warp-Speicherpool (Spitze) [MB], mittlere GPU-Auslastung [%], Arbeitsspeicher-Spitze [MB], Start [s nach
# Beginn der Suite]
PLAN_KEYS = ("wall", "gpu_mb", "gpu_pool_mb", "gpu_util", "ram_mb", "start")
HISTORY_MD = os.path.join(HERE, "HISTORY.md")
TREND_EPS = 0.001   # Änderung der |Abweichung| unter 0.1 Prozentpunkten gilt als "gleich"


def _git_info():
    def g(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:  # noqa: BLE001
            return ""
    dirty = "+lokal geändert" if g("status", "--porcelain", "--untracked-files=no") else ""
    return {"branch": g("rev-parse", "--abbrev-ref", "HEAD"), "commit": g("rev-parse", "--short", "HEAD") + (f" ({dirty})" if dirty else "")}


def load_history():
    runs = []
    if os.path.exists(HISTORY_JSONL):
        with open(HISTORY_JSONL, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        runs.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return runs


def _probe_key(case_id, probe_name):
    return f"{case_id} | {probe_name}"


def _previous_values(history):
    """Letzter bekannter Wert je Messgröße (auch aus Teil-Läufen)."""
    prev = {}
    for run in history:
        for k, v in run.get("probes", {}).items():
            prev[k] = {**v, "stamp": run["stamp"]}
    return prev


def _trend(dev_now, dev_prev):
    if dev_prev is None or dev_now is None or dev_now != dev_now or dev_prev != dev_prev:
        return "neu", ""
    d = abs(dev_now) - abs(dev_prev)
    if d < -TREND_EPS:
        return "besser", f"▲ {(-d) * 100:.2f} %-Pkt. besser"
    if d > TREND_EPS:
        return "schlechter", f"▼ {d * 100:.2f} %-Pkt. schlechter"
    return "gleich", "= unverändert"


BERICHT_PFAD = None          # --bericht: Teilläufe (--only) in eine eigene Datei schreiben, REPORT.md bleibt der volle Lauf


def _zeiten_praezise(case):
    """(Netz, ccx, Rest, Gesamt) in s aus den Phasen eines Präzise-Falls (Ergebnis oder history-Eintrag)."""
    ph = case.get("phases") or {}
    netz = ph.get("vorbereiten", 0.0) + ph.get("vernetzen", 0.0)
    ccx = sum(v for k, v in ph.items() if k.startswith("ccx_lf"))
    ges = case.get("time") or 0.0
    return netz, ccx, max(0.0, ges - netz - ccx), ges


def _abschnitt_praezise(res_p, results):
    """Abschnitte der Gruppe "Präzise" im Bericht: Rechenzeit je Fall und Vergleich Schnell ↔ Präzise (PR10).
    Vergleich nur, wenn der Voxelfall ("vergleich" in der .probes.json) im selben Lauf gerechnet wurde."""
    out = ["", "### Gruppe Präzise: Rechenzeit je Fall", "",
           "Netz = Vorbereiten + Gmsh, ccx = CalculiX (alle Lastfälle), Rest = Lesen, Auswertung, Messgrößen; Wanduhr = ganzer "
           "Prozess mit Start. Die Fälle liefen nacheinander und allein (Läuferregel), die Zeiten sind ungestört.", "",
           "| Fall | Tet10-FHG | Netz [s] | ccx [s] | Rest [s] | Gesamt [s] | Wanduhr [s] | RAM-Spitze | Messgrößen in Toleranz |",
           "|---|---|---|---|---|---|---|---|---|"]
    s_netz = s_ccx = s_rest = s_ges = s_wall = 0.0
    for r in res_p:
        if r.get("error"):
            out.append(f"| {r['id']} | – | – | – | – | – | {r.get('wall', 0):.0f} | – | **Fehler** |")
            s_wall += r.get("wall", 0) or 0
            continue
        netz, ccx, rest, ges = _zeiten_praezise(r)
        wall = r.get("wall") or ges
        ram = f"{r['ram_mb'] / 1024:.1f} GB" if r.get("ram_mb") else "–"
        ok_ = sum(p["ok"] for p in r["probes"])
        out.append(f"| {r['id']} | {r.get('fhg', 0):,} | {netz:.0f} | {ccx:.0f} | {rest:.0f} | {ges:.0f} | {wall:.0f} | {ram} | "
                   f"{ok_} / {len(r['probes'])} |")
        s_netz, s_ccx, s_rest, s_ges, s_wall = s_netz + netz, s_ccx + ccx, s_rest + rest, s_ges + ges, s_wall + wall
    out.append(f"| **Summe** | | {s_netz:.0f} | {s_ccx:.0f} | {s_rest:.0f} | {s_ges:.0f} | {s_wall:.0f} | | |")

    voxel = {r["id"]: r for r in results if not ist_praezise(r["id"]) and not r.get("error")}
    zeilen = []
    for r in res_p:
        vid = None
        try:
            with open(os.path.join(CASES_DIR, f"{r['id']}.probes.json"), encoding="utf-8") as fh:
                vid = json.load(fh).get("vergleich")
        except (OSError, ValueError):
            pass
        v = voxel.get(vid)
        if v is None or r.get("error"):
            continue
        for i, p in enumerate(r["probes"]):
            q = v["probes"][i] if i < len(v["probes"]) and v["probes"][i]["name"] == p["name"] else \
                next((x for x in v["probes"] if x["name"] == p["name"]), None)
            if q is None or p["field"] == "check" or not (p["value"] == p["value"] and q["value"] == q["value"]):
                continue
            ref = abs(p["value"]) or abs(p["expected"]) or 1.0
            zeilen.append((r["id"], vid, p["name"], q["deviation"], p["deviation"], (q["value"] - p["value"]) / ref,
                           q["ok"], p["ok"]))
    if zeilen:
        out += ["", "### Vergleich Schnell (Voxel) ↔ Präzise (Tet10)", "",
                "Abweichung vom gemeinsamen Sollwert je Modus; Δ = (Voxel − Präzise) / Präzise = Kennzahl der Voxelgenauigkeit "
                "gegenüber dem Präzisionsmodus. Die Voxelzeilen oben bleiben unverändert (rot bleibt rot).", "",
                "| Präzise-Fall | Voxelfall | Messgröße | Voxel | Präzise | Δ Schnell ↔ Präzise | |", "|---|---|---|---|---|---|---|"]
        for pid, vid, name, dv, dp, delta, okv, okp in zeilen:
            out.append(f"| {pid} | {vid} | {name} | {dv * 100:+.2f} %{'' if okv else ' ❌'} | {dp * 100:+.2f} %{'' if okp else ' ❌'} | "
                       f"{delta * 100:+.2f} % | {'✅' if okp else '❌'} |")
        deltas = [abs(z[5]) for z in zeilen]
        out += ["", f"{len(zeilen)} verglichene Messgrößen: mittlere |Δ| {sum(deltas) / len(deltas) * 100:.2f} %, "
                f"größte |Δ| {max(deltas) * 100:.2f} %."]
    return out


def write_report(results, path=os.path.join(HERE, "REPORT.md"), meta=None):
    """Bericht und Protokoll. meta: Laufangaben für history.jsonl (jobs, Wanduhrzeit, GPU-Speicherspitze)."""
    history = load_history()
    prev = _previous_values(history)
    git = _git_info()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    results = [r for r in results if not ist_praezise(r["id"])] + [r for r in results if ist_praezise(r["id"])]
    n_ok = sum(p["ok"] for r in results for p in r["probes"])
    n_all = sum(len(r["probes"]) for r in results)
    trends = {"besser": 0, "schlechter": 0, "gleich": 0, "neu": 0}
    lines = ["# Validierungsbericht", "", f"Stand: {time.strftime('%d.%m.%Y %H:%M')} – Branch `{git['branch']}`, Commit `{git['commit']}`", "",
             f"**{n_ok} / {n_all} Messgrößen bzw. Prüfungen innerhalb der Toleranz**, "
             f"{sum(bool(all(p['ok'] for p in r['probes']) and r.get('converged')) for r in results)} / {len(results)} Fälle bestanden."
             + (f" Davon Gruppe Präzise: {sum(all(p['ok'] for p in r['probes']) and not r.get('error') for r in results if ist_praezise(r['id']))}"
                f" / {sum(ist_praezise(r['id']) for r in results)} Fälle, "
                f"{sum(p['ok'] for r in results if ist_praezise(r['id']) for p in r['probes'])} / "
                f"{sum(len(r['probes']) for r in results if ist_praezise(r['id']))} Messgrößen." if any(ist_praezise(r['id']) for r in results) else ""), "",
             "Trend = Änderung des Betrags der Abweichung gegenüber dem letzten Lauf, in dem diese Messgröße gerechnet wurde.", "",
             "| Fall | Messgröße | Soll | Ist | Abweichung | vorher | Trend | Toleranz | |", "|---|---|---|---|---|---|---|---|---|"]
    run_probes = {}
    res_p = [r for r in results if ist_praezise(r["id"])]            # Gruppe "Präzise" (PR10), eigener Abschnitt
    tab_kopf = lines[-2:]
    for r in results:
        if ist_praezise(r["id"]) and r is res_p[0]:                    # Voxelfälle und Tests sind durch; Gruppe beginnt
            lines += ["", "## Gruppe Präzise (Tet10 + CalculiX)", "",
                      "Fälle im Präzisionsmodus (Doku 51): laufen nach der Läuferregel allein und nacheinander nach allen "
                      "GPU-Fällen (CPU-lastig, keine GPU). Sollwerte und Toleranzen wie im Voxelfall bzw. aus der Literatur.", "",
                      *tab_kopf]
        if r.get("error"):
            lines.append(f"| {r['id']} | **Fehler:** {r['error']} | | | | | | | ❌ |")
            continue
        for p in r["probes"]:
            key = _probe_key(r["id"], p["name"])
            old = prev.get(key)
            t_kind, t_txt = _trend(p["deviation"], old["deviation"] if old else None)
            trends[t_kind] += 1
            if t_kind == "schlechter" and old and old.get("ok") and not p["ok"]:
                t_txt = "**▼ jetzt außerhalb der Toleranz**"
            soll, ist, dev, tol = fmt_probe(p)
            if p.get("punkte"):
                dev += f" ({p['punkte']} Punkte)"
            if r.get("refine") and p["field"] != "check":
                dev += fmt_refine(refine_devs(r, p["name"]))
            if p["field"] == "check":
                old_txt = "" if not old else ("bestanden" if old.get("ok") else "nicht bestanden")
                t_txt = "neu" if not old else ("= unverändert" if bool(old.get("ok")) == p["ok"] else
                                               ("▲ jetzt bestanden" if p["ok"] else "**▼ jetzt nicht bestanden**"))
            else:
                old_txt = f"{(old['deviation'] * 100 if old else float('nan')):+.2f} %".replace("+nan %", "–")
            lines.append(f"| {r['id']}{' (Regression)' if r['id'] in REGRESSION_FAELLE else ''} | {p['name']} | {soll} | "
                         f"{ist.replace('|', '/')} | {dev} | {old_txt} | {t_txt} | {tol} | {'✅' if p['ok'] else '❌'} |")
            run_probes[key] = {"value": p["value"], "expected": p["expected"], "deviation": p["deviation"], "ok": p["ok"], "tol": p["tol"]}
            if p.get("est") is not None:
                run_probes[key]["est"] = p["est"]
            if r.get("refine"):
                run_probes[key]["refine"] = refine_devs(r, p["name"])
    lines.insert(6, f"Gegenüber dem letzten Lauf: **{trends['besser']} besser, {trends['schlechter']} schlechter, "
                    f"{trends['gleich']} unverändert, {trends['neu']} neu.**")
    lines.insert(7, "")
    reg = [r for r in results if r["id"] in REGRESSION_FAELLE and not r.get("error")]
    if reg:
        rg_ok, rg_all = sum(p["ok"] for r in reg for p in r["probes"]), sum(len(r["probes"]) for r in reg)
        lines.insert(8, f"Davon **Regression (eigene Netzfolge, kein unabhängiger Sollwert)**: {rg_ok} / {rg_all} Messgrößen "
                        f"({', '.join(r['id'].split('_')[0] for r in reg)}); unabhängig belegt: {n_ok - rg_ok} / {n_all - rg_all}.")
        lines.insert(9, "")
    ausg = [(r["id"], a) for r in results for a in (r.get("auslassungen") or [])]
    if ausg:
        lines.insert(8, f"**Ausgelassen (zählt nicht als bestanden): {len(ausg)} Abschnitte** in "
                        f"{len({i for i, _ in ausg})} Skripten – " + "; ".join(f"{i[5:]}: {a[0]}" for i, a in ausg[:8])
                        + (" …" if len(ausg) > 8 else "") + ".")
        lines.insert(9, "")
    lines += ["", "| Fall | Voxel | Iterationen | konvergiert | Zeit | Hinweise |", "|---|---|---|---|---|---|"]
    for r in results:
        if r.get("error") or ist_praezise(r["id"]):
            continue
        notes = "; ".join(r.get("messages", [])[:3]).replace("|", "/").replace("\n", " ")
        if r.get("kind") == "test":
            lines.append(f"| {r['id']} | – | – | {'vollständig' if r['converged'] else '**abgebrochen**'} | {r['time']:.0f} s | {notes} |")
        else:
            lines.append(f"| {r['id']} | {r['voxels']:,} | {r['iterations']} | {'ja' if r['converged'] else '**nein**'} | {r['time']:.0f} s | {notes} |")
    if res_p:
        lines += _abschnitt_praezise(res_p, results)
    ref = [r for r in results if r.get("refine")]
    if ref:
        lines += ["", "## Nachrechnung mit feinerem Netz", "",
                  "Fälle mit einer Messgröße außerhalb der Toleranz werden eine Stufe feiner wiederholt (Stufen der App: "
                  + ", ".join(f"{n} {t / 1e6:g} Mio." for n, t in REFINE_LEVELS) + " Voxel), bis alles in der Toleranz liegt "
                  "oder die feinste Stufe gerechnet ist. Gezählt und bewertet wird nur der Originallauf; die Abweichungen "
                  "der Nachrechnungen stehen oben in Klammern: Original (1. Nachrechnung) (2. Nachrechnung) …", "",
                  "| Fall | Netz | Auflösung | Voxel | Zeit | außerhalb der Toleranz |", "|---|---|---|---|---|---|"]
        for r in ref:
            bad = sum(not p["ok"] for p in r["probes"])
            lines.append(f"| {r['id']} | Original | {r.get('resolution', '')} | {r['voxels']:,} | {r['time']:.0f} s | {bad} |")
            for e in r["refine"]:
                if e.get("error"):
                    lines.append(f"| {r['id']} | {e['level']} | {e.get('resolution', '')} | – | – | **Fehler:** {e['error']} |")
                else:
                    lines.append(f"| {r['id']} | {e['level']} | {e['resolution']} | {e['voxels']:,} | {e['time']:.0f} s | "
                                 f"{sum(not p['ok'] for p in e['probes'])} |")
    hint_rows = [r for r in results if r.get("hints")]
    if hint_rows:
        lines += ["", "## Hinweise der App je Fall", "",
                  "Was die App nach der Rechnung meldet (Singularitäten, Radien, Wandstärke, Kontaktzone …) – zum Abgleich "
                  "mit den Abweichungen oben.", "", "| Fall | Stufe | Art | Text |", "|---|---|---|---|"]
        for r in hint_rows:
            for h_ in r["hints"]:
                txt = h_.get("text", "").replace("|", "/").replace("\n", " ")[:300]
                lines.append(f"| {r['id']} | {h_['level']} | {h_['kind']} | {txt} |")
    lines += ["", f"Verlauf aller Läufe: [HISTORY.md](HISTORY.md)"]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    # Protokoll fortschreiben
    # jobs (ab v4.2.9): Zahl gleichzeitiger Fälle – Zeitvergleiche nur zwischen Läufen mit gleichem jobs (ohne Feld: 1)
    run = {"stamp": stamp, **git, "n_ok": n_ok, "n_all": n_all, "trends": trends,
           "total_time": sum(r.get("time", 0) for r in results), "jobs": 1, **(meta or {}),
           "cases": {r["id"]: {"time": r.get("time"), "iterations": r.get("iterations"), "voxels": r.get("voxels"),
                               "resolution": r.get("resolution"), "converged": r.get("converged"), "error": r.get("error"),
                               "hints": [h_["kind"] for h_ in r.get("hints", [])],
                               "refine": [{k_: e.get(k_) for k_ in ("level", "resolution", "voxels", "time", "error",
                                                                     *PLAN_KEYS)}
                                          for e in r.get("refine", [])],
                               **{k_: r[k_] for k_ in (*PLAN_KEYS, "phases") if r.get(k_) is not None}}
                     for r in results},
           "probes": run_probes}
    with open(HISTORY_JSONL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(run, ensure_ascii=False) + "\n")
    write_history_md(history + [run])
    return path


def write_history_md(runs, last_n=8):
    lines = ["# Validierungs-Protokoll", "", "Jeder Lauf von `run_validation.py` / `Solver_Validierung.bat` wird hier ergänzt "
             "(Rohdaten: `history.jsonl`).", "",
             "## Läufe", "", "| # | Zeitpunkt | Branch | Commit | in Toleranz | besser | schlechter | Ø |Abweichung| | Rechenzeit |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i, run in enumerate(runs, 1):
        devs = [abs(v["deviation"]) for v in run.get("probes", {}).values() if v.get("deviation") == v.get("deviation")]
        mean_dev = (sum(devs) / len(devs) * 100) if devs else float("nan")
        tr = run.get("trends", {})
        lines.append(f"| {i} | {run['stamp']} | {run.get('branch', '')} | {run.get('commit', '')} | {run['n_ok']} / {run['n_all']} | "
                     f"{tr.get('besser', '–')} | {tr.get('schlechter', '–')} | {mean_dev:.2f} % | {run.get('total_time', 0):.0f} s |")
    # Gruppe Präzise (PR10): Rechenzeit je Fall aus dem letzten Lauf, der sie enthält
    lauf_p = next((run for run in reversed(runs) if any(ist_praezise(c) for c in run.get("cases", {}))), None)
    if lauf_p:
        lines += ["", f"## Gruppe Präzise: Rechenzeit je Fall (Lauf vom {lauf_p['stamp']})", "",
                  "| Fall | Netz [s] | ccx [s] | Gesamt [s] | Wanduhr [s] |", "|---|---|---|---|---|"]
        tot = [0.0, 0.0, 0.0, 0.0]
        for cid in sorted((c for c in lauf_p["cases"] if ist_praezise(c)), key=_nat):
            c = lauf_p["cases"][cid]
            netz, ccx, _, ges = _zeiten_praezise(c)
            wall = c.get("wall") or ges
            lines.append(f"| {cid} | {netz:.0f} | {ccx:.0f} | {ges:.0f} | {wall:.0f} |")
            tot = [tot[0] + netz, tot[1] + ccx, tot[2] + ges, tot[3] + wall]
        lines.append(f"| **Summe** | {tot[0]:.0f} | {tot[1]:.0f} | {tot[2]:.0f} | {tot[3]:.0f} |")
    # Verlauf je Messgröße über die letzten Läufe
    recent = runs[-last_n:]
    keys = []
    for run in recent:
        for k in run.get("probes", {}):
            if k not in keys:
                keys.append(k)
    first_idx = len(runs) - len(recent) + 1
    lines += ["", f"## Abweichung je Messgröße (letzte {len(recent)} Läufe)", "",
              "Sortiert nach dem Betrag der letzten Abweichung (größte oben, 0 % am Schluss). Ein Wert steht nur im "
              "letzten Lauf einer Folge gleicher Werte: leere Zelle = gleich wie der nächste eingetragene Wert rechts "
              "(aus 5 %, 5 %, 4 %, 4 %, 4 % wird leer, 5 %, leer, leer, 4 %). Werte in Klammern: Nachrechnung mit "
              "feinerem Netz (ab v3.7.1, siehe REPORT.md).", "",
              # Schlüssel = "Fall | Messgröße" -> zwei Spalten (bis v3.3.0 nur eine im Kopf: alle Werte eine Spalte
              # nach links verschoben, die Spalte des letzten Laufs ohne Überschrift)
              "| Fall | Messgröße | " + " | ".join(f"#{first_idx + i}" for i in range(len(recent))) + " |",
              "|---|---|" + "---|" * len(recent)]
    rows = []
    for k in keys:
        vals = []
        for run in recent:
            v = run.get("probes", {}).get(k)
            vals.append(None if v is None else f"{v['deviation'] * 100:+.2f} %{'' if v['ok'] else ' ❌'}"
                        + (fmt_refine(v["refine"]) if v.get("refine") else ""))
        # nur das Ende jeder Folge gleicher Werte zeigen
        cells = ["" if v is None or (i + 1 < len(vals) and vals[i + 1] == v) else v for i, v in enumerate(vals)]
        last = next((run["probes"][k] for run in reversed(recent) if k in run.get("probes", {})), None)
        dev = abs(last["deviation"]) if last and last.get("deviation") == last.get("deviation") else 0.0
        rows.append((round(dev * 100, 2), f"| {k} | " + " | ".join(cells) + " |"))
    rows.sort(key=lambda r: -r[0])                     # stabil: gleiche Abweichung behält die Reihenfolge der Fälle
    lines += [r[1] for r in rows]
    with open(HISTORY_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


_PRAEZISE = {}
# Testskripte, die CalculiX/Gmsh starten (CPU, mehrere Threads): laufen wie die Gruppe Präzise allein und zuletzt
CPU_ALLEIN_TESTS = ("TEST_test_praezise", "TEST_test_praezise_ergebnis")
# TN1 (RG-08): GPU-Tests mit Zeitgrenzen, die im Parallelbetrieb (3 Fälle auf einer GPU) reißen: Suite 13.11. TimeoutExpired nach
# 1120 s (kontakt_zwischenspeicher, einzeln 250 s) und kr2 D4 481 s statt unter 240 s (einzeln 605 s gesamt, D4 allein bestanden).
# Sie laufen allein (kein anderer Fall daneben), bleiben aber in der GPU-Gruppe; Zeitgrenzen unverändert.
# VR1 (RG-17): ebenso test_konvergenz und test_kr3 (Zeitlimit 900 s unter --jobs 3, einzeln 142/144 s; auch am Stand v5.3.53),
# test_tutorial (53-66 statt 70 Prüfungen unter Last, einzeln 76) und test_ms1 (Schlussmarke fehlt unter Last, einzeln 23/23).
GPU_ALLEIN_TESTS = ("TEST_test_kontakt_zwischenspeicher", "TEST_test_kr2", "TEST_test_konvergenz", "TEST_test_kr3",
                    "TEST_test_tutorial", "TEST_test_ms1")


def laeuft_cpu_allein(cid):
    """Läuferregel (PR10): Fall der Gruppe Präzise oder Testskript mit ccx/Gmsh - allein, nach allen GPU-Fällen."""
    return ist_praezise(cid) or cid in CPU_ALLEIN_TESTS


def ist_praezise(cid):
    """Fall der Gruppe "Präzise" ("modus": "praezise" in der .probes.json; PR10). Testskripte nie."""
    if cid.startswith(TEST_PREFIX):
        return False
    if cid not in _PRAEZISE:
        try:
            with open(os.path.join(CASES_DIR, f"{cid}.probes.json"), encoding="utf-8") as fh:
                _PRAEZISE[cid] = json.load(fh).get("modus") == "praezise"
        except (OSError, ValueError):
            _PRAEZISE[cid] = False
    return _PRAEZISE[cid]


def _nat(cid):
    """Natürliche Sortierung P2 vor P10 (Zahl nach dem Buchstaben)."""
    import re
    m = re.match(r"([A-Za-z_]+)(\d+)", cid)
    return (m.group(1), int(m.group(2)), cid) if m else (cid, 0, cid)


def case_ids():
    """Alle Testfälle: Validierungsfälle (validation/cases/*.probes.json), Regressionstests (tests/test_*.py) und am Ende
    die Gruppe "Präzise" (P1 … Pn, Tet10 + CalculiX). Die Gruppe steht hinten, weil sie nach der Läuferregel (SuitePlanner)
    nacheinander und allein läuft: CPU-lastig (ccx mit mehreren Threads), sie würde die Zeitmessungen der GPU-Fälle
    verfälschen und umgekehrt."""
    alle = sorted(os.path.basename(p)[:-len(".probes.json")] for p in glob.glob(os.path.join(CASES_DIR, "*.probes.json")))
    cases = [c for c in alle if not ist_praezise(c)]
    praezise = sorted((c for c in alle if ist_praezise(c)), key=_nat)
    tests = sorted(TEST_PREFIX + os.path.basename(p)[:-3] for p in glob.glob(os.path.join(TESTS_DIR, "test_*.py")))
    cpu_tests = [t for t in tests if t in CPU_ALLEIN_TESTS]
    return cases + [t for t in tests if t not in CPU_ALLEIN_TESTS] + cpu_tests + praezise


def fmt_probe(p):
    """(Soll, Ist, Abweichung, Toleranz) als Text – Messgröße oder Prüfung (Regressionstest)."""
    if p["field"] == "check":
        return "bestanden", (p.get("info") or ("bestanden" if p["ok"] else "nicht bestanden")), "", "–"
    u = unit_of(p["field"])
    return (f"{p['expected']:.5g} {u}", f"{p['value']:.5g} {u}", f"{p['deviation'] * 100:+.2f} %", f"±{p['tol'] * 100:.0f} %")


def python_exe():
    return sys.executable


def parse_result(text):
    for line in text.splitlines():
        if line.startswith(RESULT_TAG):
            return json.loads(line[len(RESULT_TAG):])
    return None


# =============================================================================================
# Nachrechnen mit feinerem Netz
# =============================================================================================
def needs_refine(r):
    """Validierungsfall (kein Testskript) mit Messgröße außerhalb der Toleranz – im zuletzt gerechneten Netz."""
    if r.get("kind") in ("test", "praezise") or r.get("error") or r["id"].startswith(TEST_PREFIX):
        return False
    last = r["refine"][-1] if r.get("refine") else r
    if last.get("error"):
        return False
    return any(not p["ok"] for p in last["probes"])


def next_refine_step(r):
    """(Stufenname, Auflösung) der nächsten feineren Stufe oder None (feinste Stufe erreicht)."""
    last = r["refine"][-1] if r.get("refine") else r
    n, res = last.get("voxels") or 0, last.get("resolution")
    if not n or not res:
        return None
    for name, target in REFINE_LEVELS:
        if target >= REFINE_MIN_STEP * n:
            return name, max(int(round(res * (target / n) ** (1.0 / 3.0))), res + 1)
    return None


# Zeitlimit je Fallprozess (Q4): ZEITLIMIT_FAKTOR × bisherige Wanduhrzeit des Falls bzw. der Nachrechnungsstufe aus
# history.jsonl, mindestens ZEITLIMIT_MIN_S; ohne Protokoll ZEITLIMIT_OHNE_S. Nur gegen Hänger – ein abgebrochener Fall
# bekommt kein Ergebnis („Zeitlimit“), nie einen Messwert.
ZEITLIMIT_FAKTOR = 4.0
ZEITLIMIT_MIN_S = 900.0
ZEITLIMIT_OHNE_S = 3600.0
ZEITLIMIT_OHNE_CPU_S = 3 * 3600.0         # Gruppe Präzise / ccx-Testskripte ohne Protokoll
# EX6 (Anwenderwunsch): ohne Zeitlimit – rechnen den Schnapphaken in Exact wie im Programm neu (mit feiner
# Kontaktrundung seit EX6 ≈ 1–2 h statt ≈ 10 min; Suite 27.11. bei 4 × bisheriger Dauer ohne Ergebnis abgebrochen)
OHNE_ZEITLIMIT = ("TEST_test_xs1", "TEST_test_ex4", "TEST_test_ex5")
_PROFILE = {}


def zeitlimit_s(cid, level=None):
    """Zeitlimit des Fallprozesses in s; None = ohne Limit (OHNE_ZEITLIMIT)."""
    if cid in OHNE_ZEITLIMIT:
        return None
    if not _PROFILE:
        try:
            _PROFILE.update(case_profiles(load_history()))
        except Exception:  # noqa: BLE001 – ohne Protokoll gilt das feste Limit
            _PROFILE["_"] = {}
    p = _PROFILE.get(cid, {})
    if level is None:
        dur = p.get("dur")
    else:
        e = p.get("refine", {}).get(level, {})
        dur = e.get("wall") or ((e["time"] + START_OVERHEAD_S) if e.get("time") is not None else None)
    if not dur:                                             # P18 rechnet ~67 min: ohne Protokoll großzügiger (PR10)
        return ZEITLIMIT_OHNE_CPU_S if laeuft_cpu_allein(cid) else ZEITLIMIT_OHNE_S
    return max(ZEITLIMIT_MIN_S, ZEITLIMIT_FAKTOR * float(dur))


def _prozessbaum_beenden(proc):
    """Fallprozess samt Unterprozessen (Testskripte) beenden – sonst halten diese die Ausgabe-Rohre offen."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        proc.kill()


def run_case_process(cid, res=None, level=None, limit_s=None):
    args = [python_exe(), os.path.abspath(__file__), "--case", cid] + (["--res", str(res)] if res else [])
    limit_s = limit_s or zeitlimit_s(cid, level)
    t_begin = time.time()
    proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        stdout, stderr = proc.communicate(timeout=limit_s)
        r = parse_result(stdout)
    except subprocess.TimeoutExpired:
        _prozessbaum_beenden(proc)
        stdout, stderr = proc.communicate()
        r = {"id": cid, "probes": [], "zeitlimit": True,
             "error": f"Zeitlimit: nach {limit_s:.0f} s abgebrochen, kein Ergebnis"}
    if r is None:
        tail = (stderr or stdout or "")[-600:]
        r = {"id": cid, "error": tail.strip().splitlines()[-1] if tail.strip() else "kein Ergebnis", "probes": []}
    r["t_begin"], r["t_end"] = t_begin, time.time()
    r["wall"] = r["t_end"] - t_begin
    return r


# =============================================================================================
# GPU-Beobachtung und Planer für parallele Fälle (--jobs, ab v4.2.9)
# =============================================================================================
class GpuSampler:
    """Belegter GPU-Speicher und Auslastung über nvidia-smi (alle 250 ms) während der Suite: Speicherspitze des Laufs und,
    solange nur ein Fall läuft, Speicher je Fall für den Planer. Ohne nvidia-smi bleibt alles leer (Rechnung unberührt)."""

    def __init__(self, interval_ms=250):
        import threading
        self.samples = []                                   # (Zeit, belegt MB, Auslastung %)
        self.total_mb = None
        self.proc = None
        self.idle_mb = 0.0
        try:
            self.proc = subprocess.Popen(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader,nounits",
                 "-lms", str(interval_ms)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            return
        threading.Thread(target=self._read, daemon=True).start()
        t_end = time.time() + 3.0                           # Ruhewert vor dem ersten Fall abwarten
        while not self.samples and time.time() < t_end and self.proc.poll() is None:
            time.sleep(0.05)
        self.idle_mb = self.samples[0][1] if self.samples else 0.0

    def _read(self):
        for line in self.proc.stdout:
            try:
                used, total, util = (float(x) for x in line.split(","))
            except ValueError:
                continue
            self.total_mb = total
            self.samples.append((time.time(), used, util))

    def window(self, t0, t1):
        """(Speicherspitze über dem Ruhewert [MB], mittlere Auslastung [%]) zwischen t0 und t1, None ohne Messwerte."""
        s = [x for x in self.samples if t0 <= x[0] <= t1]
        if not s:
            return None, None
        return max(x[1] for x in s) - self.idle_mb, sum(x[2] for x in s) / len(s)

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()

    def summary(self, t0, t1):
        peak, util = self.window(t0, t1)
        return {} if peak is None else {"gpu_peak_mb": round(peak + self.idle_mb), "gpu_util_mean": round(util, 1)}


def attach_gpu(r, sampler, alone=True):
    """GPU-Speicher und -Auslastung des Falls aus dem Sampler, nur wenn er allein lief (sonst nicht zuzuordnen)."""
    if sampler is None or not alone or r.get("t_begin") is None:
        return
    peak, util = sampler.window(r["t_begin"], r["t_end"])
    if peak is not None:
        r["gpu_mb"], r["gpu_util"] = round(peak), round(util, 1)


# Speichermodell für Fälle ohne gemessenen Wert (Messung v4.2.9, Doku 33 Paket SUITE): je Prozess ~160 MB über dem
# Warp-Speicherpool, Pool 550…1100 Byte je Voxel (kleine Netze bis 2500) → 250 MB + 800 Byte je Voxel; größter Fall
# 3405 MB (H3 Sehr Fein, 5,2 Mio. Voxel), größtes Testskript 1805 MB (test_submodell)
GPU_BASE_MB = 250
GPU_BYTES_PER_VOXEL = 800
GPU_TEST_MB = 2000                 # Testskript ohne Messwert
GPU_RESERVE_MB = 700               # frei lassen (Anzeige, Treiber)
GPU_ALONE_SHARE = 0.5              # Fall braucht mehr als diesen Anteil des Budgets → läuft allein
# Arbeitsspeicher (Working Set, Messung v4.2.9): ~950 MB je Prozess + ~1100 Byte je Voxel (K2 3,7 Mio. 4665 MB,
# H3 Sehr Fein 5,2 Mio. 6572 MB), Testskripte bis 3701 MB (test_submodell). Schutz: zusammen höchstens RAM − Reserve
RAM_BASE_MB = 950
RAM_BYTES_PER_VOXEL = 1100
RAM_TEST_MB = 2500                 # Testskript ohne Messwert
RAM_RESERVE_MB = 2048
START_OVERHEAD_S = 3.0             # Prozessstart und Importe, wenn keine Wanduhrzeit bekannt ist
# Messreihe v4.2.9 (Doku 33, Paket SUITE): jobs 1 / 2 / 3 / 4 → 1078 / 756 / 645 / 760 s; ab 4 bremsen sich Fälle mit
# vielen kleinen GPU-Aufrufen (K5, test_contact, test_topopt) stark, eine Grenze der GPU-Last brachte nichts (682 s)
DEFAULT_JOBS = 3


def total_ram_mb():
    """Arbeitsspeicher des Rechners [MB] (Windows), 16 GB angenommen, wenn nicht abfragbar."""
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullTotalPhys / 2 ** 20
    except Exception:  # noqa: BLE001
        pass
    return 16384.0


def case_profiles(history):
    """Je Fall aus dem Protokoll: Wanduhrzeit, Nachrechnungen, GPU-Speicher und Arbeitsspeicher – Zeiten
    bevorzugt aus dem letzten Lauf mit jobs = 1 (ungestört; in parallelen Läufen bremsen sich die Fälle gegenseitig)."""
    prof = {}
    for solo_only in (False, True):                       # zweiter Durchgang überschreibt mit den Läufen jobs = 1
        for run in history:
            if solo_only and run.get("jobs", 1) != 1:
                continue
            for cid, c in run.get("cases", {}).items():
                p = prof.setdefault(cid, {})
                if c.get("time") is not None:
                    p["dur"] = c.get("wall") or (c["time"] + START_OVERHEAD_S)
                    p["voxels"] = c.get("voxels") or 0
                    p["refine"] = {e.get("level"): e for e in c.get("refine", []) if e.get("level")}
                for k_ in ("gpu_mb", "ram_mb"):
                    if c.get(k_) is not None:
                        p[k_] = c[k_]
                    for e in c.get("refine", []):
                        if e.get(k_) is not None and e.get("level"):
                            p.setdefault("refine_" + k_, {})[e["level"]] = e[k_]
    return prof


class SuitePlanner:
    """Verteilt die Fälle auf bis zu `jobs` gleichzeitige Prozesse: längste zuerst (Zeiten aus dem letzten Lauf mit
    jobs = 1 in history.jsonl, Nachrechnungen nach ihrer Restkette), solange GPU-Speicher und Arbeitsspeicher reichen;
    große Fälle allein. Wartet der wichtigste Auftrag auf Platz, rücken nur Aufträge nach, neben denen er später Platz
    hat. Nachrechnungen (refine_until_ok) laufen wie bisher je Fall nacheinander, sobald der vorige Lauf des Falls fertig
    ist. jobs = 1: alte Reihenfolge (Fallliste, Nachrechnung sofort). Die Ergebnisse stehen am Ende in der Reihenfolge der
    Fallliste (Bericht unverändert)."""

    def __init__(self, ids, jobs, history=None, total_mb=None, ram_mb=None):
        self.order = list(ids)
        self.jobs = max(1, int(jobs))
        self.prof = case_profiles(load_history() if history is None else history)
        self.budget = (total_mb or 8192) - GPU_RESERVE_MB
        self.ram_budget = (ram_mb if ram_mb is not None else total_ram_mb()) - RAM_RESERVE_MB
        self.pending, self.running, self.results = [], [], {}
        self.n_started = 0
        self.t0 = time.time()
        for i, cid in enumerate(self.order):
            self._push({"cid": cid, "res": None, "level": None, "idx": i})

    def _est(self, task):
        p = self.prof.get(task["cid"], {})
        lv = task["level"]
        if lv is None:
            ref = p.get("refine", {})
            task["dur"] = p.get("dur", 30.0) + sum(e.get("wall") or ((e.get("time") or 0) + START_OVERHEAD_S)
                                                   for e in ref.values())
            mem, ram = p.get("gpu_mb"), p.get("ram_mb")
            vox = p.get("voxels", 0)
        else:
            # Rangfolge nach der Restkette (diese und die folgenden Stufen laut Protokoll), nicht nur nach dieser Stufe
            e = p.get("refine", {}).get(lv, {})
            names = [n for n, _ in REFINE_LEVELS]
            later = [x for l_, x in p.get("refine", {}).items() if l_ in names and names.index(l_) > names.index(lv)]
            task["dur"] = sum(x.get("wall") or ((x.get("time") or 60.0) + START_OVERHEAD_S) for x in [e] + later)
            mem = p.get("refine_gpu_mb", {}).get(lv)
            ram = p.get("refine_ram_mb", {}).get(lv)
            vox = e.get("voxels") or task.get("voxels_est", 0)
        test = task["cid"].startswith(TEST_PREFIX)
        if mem is None:
            mem = GPU_TEST_MB if test else GPU_BASE_MB + vox * GPU_BYTES_PER_VOXEL / 2 ** 20
        if ram is None:
            ram = RAM_TEST_MB if test else RAM_BASE_MB + vox * RAM_BYTES_PER_VOXEL / 2 ** 20
        task["mem"], task["ram"] = float(mem), float(ram)
        task["alone"] = task["mem"] > GPU_ALONE_SHARE * self.budget
        # Läuferregel Gruppe "Präzise" (PR10): ccx/Gmsh belegen die CPU (mehrere Threads), keine GPU. Solche Fälle laufen
        # immer allein (nie neben einem GPU-Fall, nie zwei Präzise-Fälle zugleich) und erst nach allen anderen Fällen -
        # sonst verfälschen sie die Zeitmessungen der Voxelfälle und umgekehrt (Doku 30 "Gruppe Präzise").
        task["cpu"] = laeuft_cpu_allein(task["cid"])
        if task["cid"] in GPU_ALLEIN_TESTS:                 # TN1 (RG-08): allein auf der GPU, Speicherbedarf bleibt
            task["alone"] = True
        if task["cpu"]:
            task["mem"], task["alone"] = 0.0, True

    def _fits(self, task):
        if not self.running:
            return True
        return (not task["alone"]
                and sum(t["mem"] for t in self.running) + task["mem"] <= self.budget
                and sum(t["ram"] for t in self.running) + task["ram"] <= self.ram_budget)

    def _push(self, task, front=False):
        self._est(task)
        if self.jobs == 1:                                  # alter Ablauf: Fallliste, Nachrechnung als nächster Auftrag
            self.pending.insert(0, task) if front else self.pending.append(task)
        else:
            self.pending.append(task)
            self.pending.sort(key=lambda t: (t["cpu"], -t["dur"], t["idx"]))     # Gruppe Präzise zuletzt

    def done(self):
        return not self.pending and not self.running

    def start_next(self):
        """Aufträge, die jetzt gestartet werden dürfen (und als laufend vermerkt sind)."""
        out = []
        blocked = None                                      # wichtigster wartender Auftrag (Reservierung)
        for task in list(self.pending):
            if len(self.running) >= self.jobs or any(t["alone"] for t in self.running):
                break
            # Nachrücken nur, wenn neben dem wartenden Auftrag später noch Platz bleibt – sonst verhungert er (Versuch
            # v4.2.9 mit GPU-Lastgrenze: die K4-Nachrechnung kam nicht mehr dran)
            ok_ = self._fits(task) and (blocked is None or (
                task["mem"] + blocked["mem"] <= self.budget and task["ram"] + blocked["ram"] <= self.ram_budget))
            if not ok_:
                if blocked is None:
                    blocked = task
                if task["alone"]:
                    break                                   # großen Fall nicht verhungern lassen: erst leerlaufen
                continue
            self.pending.remove(task)
            self.running.append(task)
            if "num" not in task:                           # Wiederholung (allein) behält ihre Nummer
                self.n_started += task["level"] is None
                task["num"] = self.n_started
            out.append(task)
        for t in self.running:                              # "solo": lief vom Start bis zum Ende allein
            t["solo"] = len(self.running) == 1 and t.get("solo", True)
        return out

    def finish(self, task, r):
        """Ergebnis übernehmen (siehe _finish_task) und sofort in den Zwischenspeicher schreiben (PR10)."""
        log = self._finish_task(task, r)
        zwischen_speichern(self.order, self.results, self.jobs)
        return log

    def _finish_task(self, task, r):
        """Ergebnis eines Auftrags übernehmen; gibt Protokollzeilen zurück (wie refine_until_ok)."""
        self.running.remove(task)
        if r.get("t_begin") is not None:
            r["start"] = round(r["t_begin"] - self.t0, 1)
        log = []
        if task["level"] is None:
            self.results[task["cid"]] = r
            parent = r
        else:
            parent = self.results[task["cid"]]
            parent.setdefault("refine", []).append(refine_entry(r, task["level"]))
            e = parent["refine"][-1]
            if e.get("error"):
                log.append(f"       FEHLER: {e['error']}")
                return log
            log.append(f"       {e['voxels']:,} Voxel, {e['time']:.0f} s")
            for p in parent["probes"]:
                if not p["ok"] or any(not q["ok"] for q in e["probes"] if q["name"] == p["name"]):
                    log.append(f"       {p['name']}: {p['deviation'] * 100:+.2f} %{fmt_refine(refine_devs(parent, p['name']))}")
        if needs_refine(parent):
            step = next_refine_step(parent)
            if step is None:
                log.append("    feinste Stufe erreicht")
            else:
                log.append(f"    -> außerhalb der Toleranz: Nachrechnung Stufe '{step[0]}' (Auflösung {step[1]}) ...")
                self._push({"cid": task["cid"], "res": step[1], "level": step[0], "idx": task["idx"],
                            "voxels_est": dict(REFINE_LEVELS)[step[0]]}, front=True)
        return log

    def ordered_results(self):
        return [self.results[c] for c in self.order if c in self.results]


def warmup_kernels():
    """Warp-Kernel aller GPU-Module einmal laden bzw. kompilieren (im eigenen Prozess), bevor mehrere Fälle gleichzeitig
    starten – sonst schreiben nach einer Kernel-Änderung mehrere Prozesse gleichzeitig in den Kernel-Cache."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, ROOT)
    t0 = time.time()
    import warp as wp
    import src.main  # noqa: F401
    import src.geometry.voxelizer_gpu  # noqa: F401
    import src.physics.contact  # noqa: F401
    import src.physics.field_mapping_gpu  # noqa: F401
    import src.physics.multigrid  # noqa: F401
    import src.physics.solver  # noqa: F401
    wp.force_load(device="cuda:0")
    print(f"Warp-Kernel geladen in {time.time() - t0:.1f} s", flush=True)


def run_warmup():
    t0 = time.time()
    proc = subprocess.run([python_exe(), os.path.abspath(__file__), "--warmup"], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    lines = [ln for ln in (proc.stdout or proc.stderr or "").strip().splitlines() if ln.strip()]
    return time.time() - t0, (lines[-1] if lines else f"Exit-Code {proc.returncode}")


def refine_entry(r_new, level):
    """Kurzform einer Nachrechnung für Bericht und Protokoll."""
    return {"level": level, "resolution": r_new.get("resolution"), "voxels": r_new.get("voxels"), "time": r_new.get("time"),
            "iterations": r_new.get("iterations"), "converged": r_new.get("converged"), "error": r_new.get("error"),
            **{k_: r_new.get(k_) for k_ in (*PLAN_KEYS, "phases")},
            "probes": [{"name": p["name"], "value": p["value"], "deviation": p["deviation"], "ok": p["ok"], "est": p.get("est")}
                       for p in r_new.get("probes", [])], "hints": r_new.get("hints", [])}


def refine_devs(r, name):
    """Abweichungen derselben Messgröße in den Nachrechnungen (Liste, None = fehlt)."""
    out = []
    for e in r.get("refine", []):
        m = [p for p in e.get("probes", []) if p["name"] == name]
        out.append(m[0]["deviation"] if m else None)
    return out


def fmt_refine(devs):
    return "".join(f" ({d * 100:+.2f} %)" if d is not None and d == d else " (–)" for d in devs)


def refine_until_ok(r, log=print):
    """Nachrechnungen anhängen (r["refine"]), bis alles in der Toleranz liegt oder die feinste Stufe gerechnet ist."""
    while needs_refine(r):
        step = next_refine_step(r)
        if step is None:
            log("    feinste Stufe erreicht")
            break
        log(f"    -> außerhalb der Toleranz: Nachrechnung Stufe '{step[0]}' (Auflösung {step[1]}) ...")
        r.setdefault("refine", []).append(refine_entry(run_case_process(r["id"], step[1], level=step[0]), step[0]))
        e = r["refine"][-1]
        if e.get("error"):
            log(f"       FEHLER: {e['error']}")
            break
        log(f"       {e['voxels']:,} Voxel, {e['time']:.0f} s")
        for p in r["probes"]:
            if not p["ok"] or any(not q["ok"] for q in e["probes"] if q["name"] == p["name"]):
                log(f"       {p['name']}: {p['deviation'] * 100:+.2f} %{fmt_refine(refine_devs(r, p['name']))}")
    return r


# =============================================================================================
# Zwischenspeicher, Zusammenfassung und Herunterfahren (PR10)
# =============================================================================================
ZWISCHEN_JSON = os.path.join(HERE, "lauf_zwischen.json")     # Ergebnisse des laufenden Laufs (nicht committen)
ABBRUCH_FLAG = os.path.join(HERE, "herunterfahren_abgebrochen.flag")
HERUNTERFAHREN_S = 1800                                       # Vorlauf: 30 min


def zwischen_speichern(order, results, jobs=None):
    """Ergebnisse (dict Fall-ID -> Ergebnis) nach jedem fertigen Fall sichern. Scheitert später der Bericht oder bricht die
    Suite ab, gehen die Rechnungen nicht verloren (--bericht-aus-zwischen bzw. --weiter)."""
    try:
        tmp = ZWISCHEN_JSON + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"stamp": time.strftime("%Y-%m-%d %H:%M:%S"), "jobs": jobs, "order": list(order), "results": results}, fh,
                      ensure_ascii=False, default=str)
        os.replace(tmp, ZWISCHEN_JSON)
    except Exception as e:  # noqa: BLE001 - Sicherung darf den Lauf nie stoeren
        print(f"Zwischenspeicher nicht geschrieben: {e}", flush=True)


def zwischen_laden():
    try:
        with open(ZWISCHEN_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def letzter_stand(history=None):
    """{Fall-ID: (alle Messgrößen in Toleranz, Wanduhrzeit [s])} aus dem letzten Lauf, der den Fall enthält."""
    history = load_history() if history is None else history
    out = {}
    for run in reversed(history):
        for cid, c in run.get("cases", {}).items():
            if cid in out:
                continue
            pre = cid + " | "
            vals = [v for k, v in run.get("probes", {}).items() if k.startswith(pre)]
            if vals or c.get("error"):
                out[cid] = (bool(vals) and all(v.get("ok") for v in vals) and not c.get("error"), c.get("wall") or c.get("time"))
    return out


def zusammenfassung(results):
    """Ergebnis eines Laufs im Stil „X Ergebnisse rot (letztes Mal Y), Z grün (letztes Mal ZZ)“ samt Liste der roten mit
    Abweichung jetzt und beim letzten Mal. „Letztes Mal“ zählt nur Messgrößen, die auch im letzten Lauf vorkamen."""
    history = load_history()
    prev = _previous_values(history)
    rot, n_rot, n_gruen, rot_v, gruen_v, neu = [], 0, 0, 0, 0, 0
    for r in results:
        if r.get("error"):
            n_rot += 1
            rot.append((r["id"], "Fehler", str(r["error"])[:140], "–"))
            continue
        for p in r["probes"]:
            old = prev.get(_probe_key(r["id"], p["name"]))
            if old is None:
                neu += 1
            elif old.get("ok"):
                gruen_v += 1
            else:
                rot_v += 1
            if p["ok"]:
                n_gruen += 1
                continue
            n_rot += 1
            if p["field"] == "check":
                jetzt, vorher = "nicht bestanden", ("–" if old is None else ("bestanden" if old.get("ok") else "nicht bestanden"))
                rot.append((r["id"], p["name"], jetzt, vorher))
            else:
                vorher = "–" if old is None else f"{old['deviation'] * 100:+.2f} %"
                rot.append((r["id"], p["name"], f"{p['deviation'] * 100:+.2f} % (Toleranz ±{p['tol'] * 100:.0f} %)", vorher))
    kopf = (f"{n_rot} Ergebnisse rot (letztes Mal {rot_v}), {n_gruen} Ergebnisse grün (letztes Mal {gruen_v})"
            + (f", {neu} neu" if neu else ""))
    return {"kopf": kopf, "rot": rot, "n_rot": n_rot, "n_gruen": n_gruen}


def zusammenfassung_text(z, herunterfahren=False):
    zeilen = [z["kopf"] + (f" - PC fährt in {HERUNTERFAHREN_S // 60} min herunter" if herunterfahren else "")]
    for fall, name, jetzt, vorher in z["rot"]:
        zeilen.append(f"  rot: {fall} | {name}: {jetzt}, letztes Mal {vorher}")
    return "\n".join(zeilen)


def herunterfahren_starten(sekunden=HERUNTERFAHREN_S):
    """Windows-Zeitgeber setzen (läuft auch weiter, wenn Läufer und Fenster beendet sind). Abbruch: Knopf im Fenster,
    `run_validation.py --herunterfahren-abbrechen` oder `shutdown /a`."""
    if os.name != "nt":
        return False
    try:
        os.remove(ABBRUCH_FLAG)
    except OSError:
        pass
    r = subprocess.run(["shutdown", "/s", "/t", str(sekunden), "/c",
                        "Validierung beendet - PC faehrt herunter. Abbrechen: shutdown /a"], capture_output=True)
    return r.returncode == 0


def herunterfahren_abbrechen():
    if os.name != "nt":
        return False
    r = subprocess.run(["shutdown", "/a"], capture_output=True)
    try:
        with open(ABBRUCH_FLAG, "w", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    except OSError:
        pass
    return r.returncode == 0


def abschluss_dialog(z, herunterfahren, parent=None, sekunden=HERUNTERFAHREN_S):
    """Fenster am Ende der Suite: Zusammenfassung mit den roten Ergebnissen; bei `herunterfahren` Restzeit bis zum
    Herunterfahren und Knöpfe „Abbrechen“/„Jetzt“. Ein von außen gesetztes `shutdown /a` über --herunterfahren-abbrechen
    erkennt das Fenster an ABBRUCH_FLAG."""
    import html
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout
    app = QApplication.instance() or QApplication(sys.argv)
    dlg = QDialog(parent)
    dlg.setWindowTitle("Validierung beendet")
    dlg.resize(900, 520)
    dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    lay = QVBoxLayout(dlg)
    farbe = "#b00020" if z["n_rot"] else "#1b7f3b"
    kopf = QLabel(f"<h3 style='color:{farbe}'>{html.escape(z['kopf'])}</h3>")
    kopf.setWordWrap(True)
    lay.addWidget(kopf)
    tab = ["<table cellspacing='0' cellpadding='3'><tr><th align='left'>Fall</th><th align='left'>Messgröße</th>"
           "<th align='left'>Abweichung jetzt</th><th align='left'>letztes Mal</th></tr>"]
    for fall, name, jetzt, vorher in z["rot"]:
        tab.append(f"<tr><td>{html.escape(fall)}</td><td>{html.escape(name)}</td><td style='color:#b00020'>"
                   f"{html.escape(jetzt)}</td><td>{html.escape(vorher)}</td></tr>")
    tab.append("</table>")
    txt = QTextBrowser()
    txt.setHtml("".join(tab) if z["rot"] else "<p>Alles in Toleranz.</p>")
    lay.addWidget(txt, 1)
    restzeit = QLabel("")
    lay.addWidget(restzeit)
    zeile = QHBoxLayout()
    b_abbr, b_jetzt, b_zu = QPushButton("Herunterfahren abbrechen"), QPushButton("Jetzt herunterfahren"), QPushButton("Schließen")
    if herunterfahren:
        zeile.addWidget(b_abbr)
        zeile.addWidget(b_jetzt)
    zeile.addStretch(1)
    zeile.addWidget(b_zu)
    lay.addLayout(zeile)
    st = {"t_ende": time.time() + sekunden, "aktiv": herunterfahren}

    def tick():
        if not st["aktiv"]:
            return
        if os.path.exists(ABBRUCH_FLAG):
            stoppe("Herunterfahren abgebrochen (von außen).", False)
            return
        rest = max(0, int(st["t_ende"] - time.time()))
        restzeit.setText(f"<b>PC fährt in {rest // 60}:{rest % 60:02d} min herunter.</b> Stoppen: Knopf hier, "
                         f"<code>shutdown /a</code> oder <code>run_validation.py --herunterfahren-abbrechen</code>.")

    def stoppe(text, aktiv_abbrechen=True):
        if aktiv_abbrechen:
            herunterfahren_abbrechen()
        st["aktiv"] = False
        restzeit.setText(f"<b>{text}</b>")
        b_abbr.setEnabled(False)
        b_jetzt.setEnabled(False)

    def jetzt():
        subprocess.run(["shutdown", "/s", "/t", "5", "/c", "Validierung beendet - Herunterfahren auf Wunsch"], capture_output=True)
        stoppe("PC fährt in 5 s herunter.", False)

    b_abbr.clicked.connect(lambda: stoppe("Herunterfahren abgebrochen."))
    b_jetzt.clicked.connect(jetzt)
    b_zu.clicked.connect(dlg.accept)
    timer = QTimer(dlg)
    timer.timeout.connect(tick)
    timer.start(1000)
    tick()
    dlg.exec()
    return app


# =============================================================================================
# Konsole
# =============================================================================================
def case_lines(r):
    """Konsolenausgabe eines gerechneten Falls (Messgrößen bzw. Prüfungen, Netz, Hinweise)."""
    if r.get("error"):
        return [f"    FEHLER: {r['error']}"]
    out = []
    for p in r["probes"]:
        if p["field"] == "check":
            out.append(f"    {'OK ' if p['ok'] else 'XX '} {p['name']}" + (f": {p['info']}" if p.get("info") else ""))
        else:
            out.append(f"    {'OK ' if p['ok'] else 'XX '} {p['name']}: soll {p['expected']:.5g}, ist {p['value']:.5g} "
                       f"({p['deviation'] * 100:+.2f} %, Tol. ±{p['tol'] * 100:.0f} %)")
    if r.get("kind") == "test":
        out.append(f"    {len(r['probes'])} Prüfungen, {r['time']:.0f} s" + ("" if r["converged"] else " – NICHT vollständig"))
    elif r.get("kind") == "praezise":
        out.append(f"    Tet10 {r['tets']:,} Elemente, {r['fhg']:,} FHG, {r['time']:.0f} s (Präzisionsmodus)")
    else:
        out.append(f"    {r['voxels']:,} Voxel, {r['iterations']} Iterationen, {r['time']:.0f} s")
        for h_ in r.get("hints", []):
            out.append(f"    Hinweis der App ({h_['level']}): {h_['kind']}")
    return out


def run_all_console(selected=None, jobs=DEFAULT_JOBS, herunterfahren=False, vorhanden=None):
    if jobs > 1:
        return run_all_parallel(selected, jobs, herunterfahren, vorhanden)
    vorhanden = vorhanden or {}
    neu = {}
    alle = selected or case_ids()
    ids = [c for c in alle if c not in vorhanden]               # --weiter: fertige Fälle aus dem Zwischenspeicher
    t_wall = time.time()
    sampler = GpuSampler()
    _run = run_case_process

    def run_measured(cid, res=None, **kw):                   # wie run_case_process, dazu GPU-Speicher je Fall
        r_ = _run(cid, res, **kw)
        attach_gpu(r_, sampler)
        r_["start"] = round(r_["t_begin"] - t_wall, 1)
        return r_

    globals()["run_case_process"] = run_measured             # auch für die Nachrechnungen in refine_until_ok
    try:
        for i, cid in enumerate(ids, 1):
            print(f"[{i}/{len(ids)}] {cid} ...", flush=True)
            r = run_case_process(cid)
            for line in case_lines(r):
                print(line)
            if not r.get("error"):
                refine_until_ok(r, log=lambda t: print(t, flush=True))
            neu[cid] = r
            zwischen_speichern(alle, {**vorhanden, **neu}, 1)
    finally:
        globals()["run_case_process"] = _run
        sampler.stop()
    meta = {"jobs": 1, "wall_time": round(time.time() - t_wall, 1), **sampler.summary(t_wall, time.time())}
    return _finish_console([neu.get(c) or vorhanden[c] for c in alle if c in neu or c in vorhanden], meta, herunterfahren)


def _finish_console(results, meta, herunterfahren=False):
    z = zusammenfassung(results)                              # vor write_report: braucht den Stand des letzten Laufs
    try:
        path = write_report(results, **({"path": BERICHT_PFAD} if BERICHT_PFAD else {}), meta=meta)
    except Exception:  # noqa: BLE001 - Rechnungen sind im Zwischenspeicher gesichert
        import traceback
        traceback.print_exc()
        path = None
        print(f"\nBERICHT NICHT GESCHRIEBEN. Die Ergebnisse liegen in {ZWISCHEN_JSON}; Bericht und Protokoll daraus "
              f"schreiben: run_validation.py --bericht-aus-zwischen", flush=True)
    n_ok = sum(p["ok"] for r in results for p in r["probes"])
    n_all = sum(len(r["probes"]) for r in results)
    print(f"\n{n_ok} / {n_all} Messgrößen bzw. Prüfungen in Toleranz. Bericht: {path}")
    print(f"Wanduhrzeit {meta['wall_time']:.0f} s (jobs = {meta['jobs']})"
          + (f", GPU-Speicherspitze {meta['gpu_peak_mb']} MB" if meta.get("gpu_peak_mb") is not None else ""))
    if herunterfahren:
        herunterfahren_starten()
    print("\n" + zusammenfassung_text(z, herunterfahren), flush=True)
    if herunterfahren:
        try:
            abschluss_dialog(z, True)
        except Exception as e:  # noqa: BLE001 - ohne Fenster bleibt der Zeitgeber trotzdem gesetzt
            print(f"Abschlussfenster nicht möglich ({e}); Herunterfahren in {HERUNTERFAHREN_S // 60} min bleibt gesetzt, "
                  f"Abbruch: shutdown /a", flush=True)
    return 0 if n_ok == n_all and all(not r.get("error") for r in results) else 1


def run_all_parallel(selected=None, jobs=2, herunterfahren=False, vorhanden=None):
    """Wie run_all_console, aber bis zu `jobs` Fälle gleichzeitig (SuitePlanner). Ausgabe je Fall beim Abschluss."""
    import queue
    import threading
    vorhanden = vorhanden or {}
    alle = selected or case_ids()
    ids = [c for c in alle if c not in vorhanden]               # --weiter: fertige Fälle aus dem Zwischenspeicher
    t_wall = time.time()
    sampler = GpuSampler()
    t_wu, msg = run_warmup()
    print(f"Aufwärmen: {msg} ({t_wu:.1f} s)", flush=True)
    planner = SuitePlanner(ids, jobs, total_mb=sampler.total_mb)
    planner.results.update(vorhanden)
    planner.order = list(alle)
    done_q = queue.Queue()

    def worker(task):
        try:
            r_ = run_case_process(task["cid"], task["res"], level=task["level"])
        except Exception as e:  # noqa: BLE001
            r_ = {"id": task["cid"], "error": str(e), "probes": []}
        done_q.put((task, r_))

    n_done = 0
    while not planner.done():
        for task in planner.start_next():
            tag = f" (Nachrechnung {task['level']})" if task["level"] else ""
            print(f"[{task['num']}/{len(ids)}] {task['cid']}{tag} gestartet – laufend {len(planner.running)}, "
                  f"GPU geschätzt {sum(t['mem'] for t in planner.running):.0f} MB", flush=True)
            threading.Thread(target=worker, args=(task,), daemon=True).start()
        task, r = done_q.get()
        if r.get("speicher_knapp") and not task.get("allein_wiederholt"):
            # Modellprüfung lehnte die Rechnung neben parallelen Fällen ab (Speicher): einmal allein wiederholen (Q4)
            planner.running.remove(task)
            task["alone"], task["allein_wiederholt"] = True, True
            planner.pending.insert(0, task)
            print(f"[wiederholt] {task['cid']}" + (f" Nachrechnung {task['level']}" if task["level"] else "")
                  + f" – {r.get('error')}; läuft allein erneut", flush=True)
            continue
        attach_gpu(r, sampler, alone=task["solo"])          # GPU-Speicher nur zuzuordnen, wenn der Fall allein lief
        if task["level"] is None:
            n_done += 1
            lines = [f"[fertig {n_done}/{len(ids)}] {task['cid']}"] + case_lines(r)
        else:
            lines = [f"[fertig] {task['cid']} Nachrechnung {task['level']}"]
        for line in lines + planner.finish(task, r):
            print(line, flush=True)
    sampler.stop()
    meta = {"jobs": jobs, "wall_time": round(time.time() - t_wall, 1), "warmup_time": round(t_wu, 1),
            **sampler.summary(t_wall, time.time())}
    return _finish_console(planner.ordered_results(), meta, herunterfahren)


# =============================================================================================
# Fenster
# =============================================================================================
def run_gui(jobs=DEFAULT_JOBS):
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget,
                                   QTableWidgetItem, QLabel, QProgressBar, QHeaderView, QSplitter, QTreeWidget,
                                   QTreeWidgetItem, QMessageBox)
    from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
    from PySide6.QtGui import QColor

    app = QApplication(sys.argv)
    win = QWidget()
    win.setWindowTitle("Solver-Validierung")
    win.resize(1150, 700)
    lay = QVBoxLayout(win)
    top = QHBoxLayout()
    btn = QPushButton("▶  Ausgewählte Tests starten")
    btn.setMinimumHeight(36)
    _ids = case_ids()
    _n_tests = sum(c.startswith(TEST_PREFIX) for c in _ids)
    status = QLabel(f"{len(_ids) - _n_tests} Validierungsfälle (validation/cases) + {_n_tests} Regressionstests (tests/)"
                    f" – {jobs} Fälle gleichzeitig")
    top.addWidget(btn)
    top.addWidget(status, 1)
    lay.addLayout(top)
    bar = QProgressBar()
    lay.addWidget(bar)
    table = QTableWidget(0, 7)
    table.setHorizontalHeaderLabels(["Fall", "Messgröße", "Soll", "Ist", "Abweichung", "Toleranz", "Status"])
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    table.setEditTriggers(QTableWidget.NoEditTriggers)

    # Fallauswahl (PR10): Gruppen und Fälle mit Häkchen, daneben Rechenzeit und Stand des letzten Laufs
    hist0 = load_history()
    stand = letzter_stand(hist0)
    prof = case_profiles(hist0)
    baum = QTreeWidget()
    baum.setHeaderLabels(["Fall", "Zeit [s]", "letzter Lauf"])
    baum.setColumnWidth(0, 290)
    baum.setColumnWidth(1, 60)
    gruppen = {}
    for titel, key in (("Voxel-Fälle (mit Geometrie)", "voxel"), ("Regressionstests", "test"),
                       ("Präzise (Tet10 + CalculiX)", "praezise")):
        g = QTreeWidgetItem(baum, [titel])
        g.setFlags(g.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
        g.setCheckState(0, Qt.Checked)
        gruppen[key] = g
    items = {}
    nur_ = [c for c in os.environ.get("FEM_VALIDATION_ONLY", "").split(",") if c]
    for cid in _ids:
        key = "test" if cid.startswith(TEST_PREFIX) else ("praezise" if ist_praezise(cid) else "voxel")
        ok_, _w = stand.get(cid, (None, None))
        dur_ = prof.get(cid, {}).get("dur")
        it = QTreeWidgetItem(gruppen[key], [cid, f"{dur_:.0f}" if dur_ else "–", "–" if ok_ is None else ("grün" if ok_ else "ROT")])
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        it.setCheckState(0, Qt.Unchecked if nur_ and cid not in nur_ else Qt.Checked)
        if ok_ is False:
            it.setForeground(2, QColor(176, 0, 32))
        items[cid] = it
    baum.expandAll()
    links = QWidget()
    ll = QVBoxLayout(links)
    ll.setContentsMargins(0, 0, 0, 0)
    knoepfe = QHBoxLayout()
    schaetz = QLabel("")
    for txt, pred in (("Alle", lambda c: True), ("Keine", lambda c: False),
                      ("Nur rote", lambda c: stand.get(c, (True, 0))[0] is False),
                      ("Ohne Tests", lambda c: not c.startswith(TEST_PREFIX))):
        b = QPushButton(txt)
        b.clicked.connect(lambda _=False, f=pred: [it.setCheckState(0, Qt.Checked if f(c) else Qt.Unchecked)
                                                    for c, it in items.items()])
        knoepfe.addWidget(b)
    ll.addLayout(knoepfe)
    ll.addWidget(baum, 1)
    ll.addWidget(schaetz)

    def auswahl():
        return [c for c in _ids if items[c].checkState(0) == Qt.Checked]

    def schaetze(*_):
        sel = auswahl()
        gpu_s = sum(prof.get(c, {}).get("dur") or 0 for c in sel if not laeuft_cpu_allein(c))
        cpu_s = sum(prof.get(c, {}).get("dur") or 0 for c in sel if laeuft_cpu_allein(c))
        ohne = sum(1 for c in sel if not prof.get(c, {}).get("dur"))
        est = gpu_s / (1.5 if jobs > 1 else 1.0) + cpu_s
        schaetz.setText(f"{len(sel)} von {len(_ids)} Fällen gewählt, grob ca. {est / 60:.0f} min"
                        + (f" ({ohne} ohne bekannte Zeit)" if ohne else ""))

    baum.itemChanged.connect(schaetze)
    schaetze()
    split = QSplitter(Qt.Horizontal)
    split.addWidget(links)
    split.addWidget(table)
    split.setStretchFactor(0, 0)
    split.setStretchFactor(1, 1)
    split.setSizes([430, 720])
    lay.addWidget(split, 1)
    summary = QLabel("")
    summary.setWordWrap(True)
    lay.addWidget(summary)

    # Mehrere Fälle gleichzeitig (ab v4.2.9, --jobs): SuitePlanner wie in der Konsole; jobs = 1 = alter Ablauf
    state = {"planner": None, "procs": {}, "t0": 0.0, "n": 0, "n_done": 0, "sampler": None, "t_wu": None,
             "herunter": False, "teil": False}
    auto = bool(os.environ.get("FEM_VALIDATION_AUTOSTART"))

    def add_row(cells, ok):
        r = table.rowCount()
        table.insertRow(r)
        for c, txt in enumerate(cells):
            it = QTableWidgetItem(txt)
            if c >= 2:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(r, c, it)
        color = QColor(200, 245, 200) if ok else QColor(255, 205, 205)
        for c in range(len(cells)):
            table.item(r, c).setBackground(color)
            table.item(r, c).setForeground(QColor(20, 20, 20))
        table.scrollToBottom()

    def rows_case(cid, r):
        if r.get("error"):
            add_row([cid, f"Fehler: {r['error']}", "", "", "", "", "FEHLER"], False)
            return
        for pr in r["probes"]:
            soll, ist, dev, tol = fmt_probe(pr)
            add_row([cid, pr["name"], soll, ist, dev, tol,
                     "OK" if pr["ok"] else ("FEHLER" if pr["field"] == "check" else "ABWEICHUNG")], pr["ok"])
        if not r.get("converged", True):
            add_row([cid, "Testskript nicht vollständig" if r.get("kind") == "test" else "Solver nicht konvergiert",
                     "", "", "", "", "WARNUNG"], False)

    def rows_refine(parent, level):
        e = parent["refine"][-1]
        if e.get("error"):
            add_row([parent["id"], f"Nachrechnung {level}: Fehler {e['error']}", "", "", "", "", "FEHLER"], False)
            return
        for pr in parent["probes"]:
            if pr["field"] == "check":
                continue
            soll, ist, dev, tol = fmt_probe(pr)
            ok = all(q["ok"] for q in e["probes"] if q["name"] == pr["name"])
            add_row([f"{parent['id']} – nachgerechnet ({level}, {e['voxels']:,} Voxel)", pr["name"], soll, "",
                     dev + fmt_refine(refine_devs(parent, pr["name"])), tol, "OK" if ok else "ABWEICHUNG"], ok)

    def process_env():
        # FIX: QProcess.processEnvironment() ist bei einem neuen Prozess LEER -> Kind ohne PATH/SYSTEMROOT/CUDA
        # -> hing beim GPU-Start. Systemumgebung übernehmen.
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        return env

    def finish_all():
        pl = state["planner"]
        sampler = state["sampler"]
        meta = {"jobs": pl.jobs, "wall_time": round(time.time() - state["t0"], 1)}
        if state["t_wu"] is not None:
            meta["warmup_time"] = round(state["t_wu"], 1)
        if sampler is not None:
            meta.update(sampler.summary(state["t0"], time.time()))
            sampler.stop()
        results = pl.ordered_results()
        z = zusammenfassung(results)                          # vor write_report: Stand des letzten Laufs
        pfad = os.path.join(HERE, "REPORT_Auswahl.md") if state["teil"] else None    # Teilauswahl überschreibt REPORT.md nicht
        try:
            path = write_report(results, **({"path": pfad} if pfad else {}), meta=meta)
        except Exception as e:  # noqa: BLE001 - Rechnungen sind im Zwischenspeicher gesichert
            path = f"NICHT GESCHRIEBEN ({e}); Ergebnisse in {ZWISCHEN_JSON}, neu schreiben mit --bericht-aus-zwischen"
        n_ok = sum(p["ok"] for r in results for p in r["probes"])
        n_all = sum(len(r["probes"]) for r in results)
        summary.setText(f"<b>{z['kopf']}</b> ({n_ok} / {n_all} in Toleranz) – Gesamtzeit {meta['wall_time']:.0f} s"
                        f" ({pl.jobs} gleichzeitig) – Bericht: {path}")
        status.setText("Fertig.")
        btn.setEnabled(True)
        if state["herunter"]:
            herunterfahren_starten()
            if not auto:
                abschluss_dialog(z, True, parent=win)
        if auto:
            print(f"GUI-Lauf fertig: {n_ok} / {n_all}, Tabellenzeilen {table.rowCount()}", flush=True)
            app.quit()

    def launch(task):
        cid, level = task["cid"], task["level"]
        p = QProcess(win)
        p.setWorkingDirectory(ROOT)
        p.setProcessEnvironment(process_env())
        p.setProcessChannelMode(QProcess.MergedChannels)
        buf = {"s": "", "t": time.time()}
        p.readyReadStandardOutput.connect(lambda: buf.__setitem__("s", buf["s"] + bytes(p.readAllStandardOutput()).decode("utf-8", "replace")))
        if auto:
            print(f"[Fenster] starte {cid if level is None else cid + ' (Nachrechnung)'}", flush=True)

        def done(*_):
            r = parse_result(buf["s"])
            if r is None:
                lines = [l for l in buf["s"].strip().splitlines() if l.strip()]
                r = {"id": cid, "error": lines[-1] if lines else "kein Ergebnis", "probes": []}
            r["t_begin"], r["t_end"] = buf["t"], time.time()
            r["wall"] = r["t_end"] - r["t_begin"]
            attach_gpu(r, state["sampler"], alone=task["solo"])
            pl = state["planner"]
            pl.finish(task, r)
            if level is None:
                state["n_done"] += 1
                rows_case(cid, r)
                if auto:
                    print(f"[Fenster] fertig {cid}: {sum(q['ok'] for q in r['probes'])}/{len(r['probes'])} OK", flush=True)
            else:
                rows_refine(pl.results[cid], level)
            state["procs"].pop(id(task), None)
            pump()

        p.finished.connect(done)
        state["procs"][id(task)] = p
        if level is None:
            p.start(python_exe(), [os.path.abspath(__file__), "--case", cid])
        else:
            p.start(python_exe(), [os.path.abspath(__file__), "--case", cid, "--res", str(task["res"])])

    def pump():
        pl = state["planner"]
        if pl.done():
            finish_all()
            return
        for task in pl.start_next():
            launch(task)
        bar.setValue(state["n_done"])
        names = [t["cid"] + (f" (nach, {t['level']})" if t["level"] else "") for t in pl.running]
        status.setText(f"Rechne {', '.join(names)} …")

    def start():
        table.setRowCount(0)
        summary.setText("")
        ids = auswahl()
        if not ids:
            summary.setText("Keine Fälle gewählt.")
            return
        state["teil"] = len(ids) < len(_ids)
        state["herunter"] = False
        if not auto:
            a_ = QMessageBox.question(
                win, "Herunterfahren?", "PC nach dem Ende der Suite herunterfahren?\n\nNach dem Ende erscheint eine "
                "Zusammenfassung, 30 Minuten später fährt der PC herunter. Abbrechen geht im Fenster oder mit "
                "'shutdown /a'.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            state["herunter"] = a_ == QMessageBox.Yes
        state["n"], state["n_done"], state["t0"], state["t_wu"] = len(ids), 0, time.time(), None
        state["sampler"] = GpuSampler()
        state["planner"] = SuitePlanner(ids, jobs, total_mb=state["sampler"].total_mb)
        bar.setRange(0, state["n"])
        bar.setValue(0)
        btn.setEnabled(False)
        if jobs == 1:
            pump()
            return
        status.setText("Warp-Kernel laden …")                # einmal vorab, bevor mehrere Prozesse starten
        wu = QProcess(win)
        wu.setWorkingDirectory(ROOT)
        wu.setProcessEnvironment(process_env())
        t_wu = time.time()

        def wu_done(*_):
            state["t_wu"] = time.time() - t_wu
            state["procs"].pop("warmup", None)
            pump()

        wu.finished.connect(wu_done)
        state["procs"]["warmup"] = wu
        wu.start(python_exe(), [os.path.abspath(__file__), "--warmup"])

    btn.clicked.connect(start)
    win.show()
    if os.environ.get("FEM_VALIDATION_AUTOSTART"):   # für automatische Tests des Fensters
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, btn.click)
    sys.exit(app.exec())


if __name__ == "__main__":
    # Ausgabe immer UTF-8 (auch umgeleitet in eine Datei): sonst bricht der Lauf unter Windows am ersten „→“ oder „−“ ab
    # (cp1252, Absturz nach 1/118 am 30.10.2026). Die Fallprozesse bekommen PYTHONIOENCODING ohnehin.
    for _strom in (sys.stdout, sys.stderr):
        try:
            _strom.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", help="nur diesen Fall rechnen (Ausgabe als JSON-Zeile)")
    ap.add_argument("--res", type=int, help="mit --case: Auflösung (Voxel entlang der längsten Kante) statt der des Falls")
    ap.add_argument("--gui", action="store_true", help="Fenster mit Start-Knopf öffnen")
    ap.add_argument("--only", nargs="*", help="nur diese Fälle (Konsole)")
    ap.add_argument("--list", action="store_true", help="alle Fall-IDs auflisten")
    ap.add_argument("--jobs", type=int, default=DEFAULT_JOBS,
                    help=f"Fälle gleichzeitig auf der GPU (Standard {DEFAULT_JOBS}; 1 = nacheinander wie bis v4.2.8)")
    ap.add_argument("--bericht", help="Bericht in diese Datei schreiben statt REPORT.md (für Teilläufe mit --only)")
    ap.add_argument("--herunterfahren", action="store_true",
                    help="nach der Suite 30 min Vorlauf, dann PC herunterfahren (Fenster mit Zusammenfassung, Abbruch möglich)")
    ap.add_argument("--nicht-herunterfahren", action="store_true", help="Frage nach dem Herunterfahren unterdrücken")
    ap.add_argument("--herunterfahren-abbrechen", action="store_true", help="angesetztes Herunterfahren abbrechen (shutdown /a)")
    ap.add_argument("--weiter", action="store_true",
                    help="abgebrochenen Lauf fortsetzen: fertige Fälle aus lauf_zwischen.json übernehmen, Rest rechnen")
    ap.add_argument("--bericht-aus-zwischen", action="store_true",
                    help="Bericht und Protokoll aus lauf_zwischen.json schreiben, ohne zu rechnen")
    ap.add_argument("--warmup", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.bericht:
        BERICHT_PFAD = os.path.abspath(args.bericht)
    elif args.only:                                            # TS1/V5: Teilläufe überschreiben REPORT.md (letzter voller Lauf) nicht
        BERICHT_PFAD = os.path.join(HERE, "REPORT_teil.md")
    if args.list:
        print("\n".join(case_ids()))
    elif args.warmup:
        warmup_kernels()
    elif args.case:
        run_case(args.case, args.res)
    elif args.herunterfahren_abbrechen:
        print("Herunterfahren abgebrochen." if herunterfahren_abbrechen() else "Kein Herunterfahren angesetzt.")
    elif args.bericht_aus_zwischen:
        zw = zwischen_laden()
        if not zw:
            sys.exit("Kein Zwischenspeicher (validation/lauf_zwischen.json) vorhanden.")
        res_ = [zw["results"][c] for c in zw["order"] if c in zw["results"]]
        sys.exit(_finish_console(res_, {"jobs": zw.get("jobs") or 1, "wall_time": 0.0}, args.herunterfahren))
    elif args.gui:
        run_gui(max(1, args.jobs))
    else:
        vorh_, sel_ = None, args.only
        if args.weiter:
            zw = zwischen_laden()
            if not zw:
                sys.exit("Kein Zwischenspeicher (validation/lauf_zwischen.json) zum Fortsetzen.")
            vorh_ = {c: r for c, r in zw["results"].items() if not r.get("error") and not r.get("zeitlimit")}
            sel_ = sel_ or zw["order"]
            print(f"Fortsetzen: {len(vorh_)} Fälle aus dem Zwischenspeicher vom {zw['stamp']} übernommen.", flush=True)
        herunter_ = args.herunterfahren
        if not herunter_ and not args.nicht_herunterfahren and not args.only and sys.stdin and sys.stdin.isatty():
            try:
                herunter_ = input("PC nach dem Ende der Suite herunterfahren (30 min Vorlauf, Abbruch jederzeit)? [j/N] "
                                  ).strip().lower() in ("j", "ja", "y", "yes")
            except EOFError:
                herunter_ = False
        sys.exit(run_all_console(sel_, max(1, args.jobs), herunter_, vorh_))
