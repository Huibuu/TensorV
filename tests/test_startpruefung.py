# testart: cpu
"""PR9: Startprüfung, Fehlerprotokoll, Projektformat. Keine Rechnung, keine GPU-Nutzung (nur Abfragen, sonst gemockt).
Aufruf: venv/Scripts/python.exe tests/test_startpruefung.py"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
PY = sys.executable

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


work = tempfile.mkdtemp(prefix="fem_pr9_")

# =====================================================================================================  Startprüfung
print("--- Startprüfung")
from src import startpruefung as SP

orig = {n: getattr(SP, n) for n in ("_nvidia_smi", "_warp_cuda", "_ram", "_gmsh_version", "_ccx_pfad", "_ccx_version",
                                   "_paket_version", "_platte_frei")}


def gesund():
    SP._nvidia_smi = lambda: ("Test-GPU", "560.00", 8192, 7000)
    SP._warp_cuda = lambda: (True, "Test-GPU")
    SP._ram = lambda: (10 * 2 ** 30, 16 * 2 ** 30)
    SP._gmsh_version = lambda: "4.15.2"
    SP._ccx_pfad = lambda: r"C:\x\ccx.exe"
    SP._ccx_version = lambda exe: "2.23"
    SP._paket_version = lambda n: "1.0"
    SP._platte_frei = lambda o: 100 * 2 ** 30


gesund()
e = SP.pruefe_system()
check("Startprüfung: gesunder PC -> alles ok, beide Modi nutzbar",
      e.status == SP.OK and e.schnellmodus and e.praezisionsmodus and len(e.punkte) == 7, e.text())
check("Startprüfung: Kurzzeile 'alles in Ordnung'", "alles in Ordnung" in e.kurz(), e.kurz())

gesund(); SP._nvidia_smi = lambda: None
e = SP.pruefe_system()
check("ohne NVIDIA-Karte: Rapid-Modus gesperrt, Exact-Modus nutzbar",
      not e.schnellmodus and e.praezisionsmodus and e.punkt("gpu").status == SP.FEHLER, e.kurz())
check("ohne NVIDIA-Karte: Meldung nennt Treiber-Abhilfe und den Exact-Modus",
      "Treiber" in e.punkt("gpu").abhilfe and "Exact-Modus" in e.punkt("gpu").abhilfe, e.punkt("gpu").abhilfe)

gesund(); SP._warp_cuda = lambda: (False, "warp findet keine CUDA-Grafikkarte")
e = SP.pruefe_system()
check("Karte da, CUDA nicht nutzbar (Treiber zu alt): Rapid-Modus gesperrt, Abhilfe 'Treiber aktualisieren'",
      not e.schnellmodus and e.praezisionsmodus and "aktualisieren" in e.punkt("gpu").abhilfe, e.punkt("gpu").text)

gesund(); SP._paket_version = lambda n: None if n == "warp-lang" else "1.0"
e = SP.pruefe_system()
check("warp-lang fehlt: Rapid-Modus gesperrt, Abhilfe nennt pip", not e.schnellmodus and "pip install warp-lang" in e.punkt("gpu").abhilfe,
      e.punkt("gpu").text)

gesund(); SP._nvidia_smi = lambda: ("Test-GPU", "560.00", 8192, 900)
e = SP.pruefe_system()
check("wenig freier GPU-Speicher: Warnung, Modi bleiben nutzbar", e.punkt("gpu").status == SP.WARNUNG and e.schnellmodus, e.punkt("gpu").text)

gesund(); SP._ram = lambda: (1 * 2 ** 30, 16 * 2 ** 30)
e = SP.pruefe_system()
check("Arbeitsspeicher < 1,5 GB frei: Fehler, beide Modi gesperrt", e.punkt("ram").status == SP.FEHLER and not e.schnellmodus
      and not e.praezisionsmodus, e.kurz())
gesund(); SP._ram = lambda: (3 * 2 ** 30, 16 * 2 ** 30)
check("Arbeitsspeicher 3 GB frei: Warnung", SP.pruefe_system().punkt("ram").status == SP.WARNUNG)

def ohne_ccx():
    raise FileNotFoundError("ccx")
gesund(); SP._ccx_pfad = ohne_ccx
e = SP.pruefe_system()
check("ccx fehlt: Exact-Modus gesperrt, Rapid-Modus nutzbar", e.schnellmodus and not e.praezisionsmodus
      and e.punkt("ccx").status == SP.WARNUNG and "FEM_CCX" in e.punkt("ccx").abhilfe, e.kurz())

gesund()
def ccx_defekt(exe):
    raise OSError("[WinError 126] Das angegebene Modul wurde nicht gefunden")
SP._ccx_version = ccx_defekt
e = SP.pruefe_system()
check("ccx startet nicht (DLL fehlt): gesperrt mit Ursache", not e.praezisionsmodus and "startet aber nicht" in e.punkt("ccx").text,
      e.punkt("ccx").text)

gesund()
def ohne_gmsh():
    raise RuntimeError("ModuleNotFoundError: No module named 'gmsh'")
SP._gmsh_version = ohne_gmsh
e = SP.pruefe_system()
check("gmsh fehlt: Exact-Modus gesperrt, Rapid-Modus nutzbar", e.schnellmodus and not e.praezisionsmodus
      and "pip install gmsh" in e.punkt("gmsh").abhilfe, e.kurz())

gesund(); SP._paket_version = lambda n: None if n in ("scipy", "pyvista") else "1.0"
e = SP.pruefe_system()
check("Pflichtpakete fehlen: Fehler nennt beide, beide Modi gesperrt",
      e.punkt("pakete").status == SP.FEHLER and "scipy" in e.punkt("pakete").text and "pyvista" in e.punkt("pakete").text
      and not e.schnellmodus and not e.praezisionsmodus, e.punkt("pakete").text)

gesund()
def kaputt():
    raise ZeroDivisionError("Test")
SP._ram = kaputt
e = SP.pruefe_system()
check("Prüfung wirft Ausnahme: wird Warnung, Startprüfung läuft weiter (7 Punkte)", len(e.punkte) == 7
      and e.punkt("ram").status == SP.WARNUNG and "fehlgeschlagen" in e.punkt("ram").text, e.punkt("ram").text)

gesund()
t = SP.systemdaten_text()
check("Systemdaten: Programmversion, Betriebssystem, Pakete, Prüfergebnis", all(s in t for s in ("FEM 5.", "Betriebssystem", "PySide6", "Ergebnis der Startprüfung")),
      t[:80].replace("\n", " "))

for n, f in orig.items():
    setattr(SP, n, f)
t0 = time.perf_counter()
e = SP.pruefe_system()
dauer = time.perf_counter() - t0
e_echt = e
check("echte Startprüfung dieses PCs läuft durch (7 Punkte, kein Absturz)", len(e.punkte) == 7, f"{dauer:.1f} s, {e.kurz()}")
check("echte Startprüfung: ohne GPU-Teil in unter 1 s",
      sum(p.dauer_s for p in e.punkte if p.id != "gpu") < 1.0, ", ".join(f"{p.id} {p.dauer_s:.2f}" for p in e.punkte))

# =====================================================================================================  Protokoll
print("--- Fehlerprotokoll")
logdir = os.path.join(work, "lokal")
os.makedirs(logdir)
env = dict(os.environ, LOCALAPPDATA=logdir, PYTHONIOENCODING="utf-8", USERNAME="Hans_Muster", COMPUTERNAME="BUEROPC12")
verz = os.path.join(logdir, "TensorV", "logs")


def lauf(code):
    return subprocess.run([PY, "-c", "import sys; sys.path.insert(0, r'%s')\nfrom src import protokoll\nprotokoll.einrichten()\n" % ROOT + code],
                          capture_output=True, text=True, env=env, timeout=120, encoding="utf-8", errors="replace")


def logs():
    return sorted(p for p in glob.glob(os.path.join(verz, "fem_*.log")))


r = lauf("print('Hallo Protokoll')\nimport threading\n"
         "t = threading.Thread(target=lambda: 1/0, name='rechnung'); t.start(); t.join()\n"
         "raise ValueError('Hauptfaden kaputt')\n")
l1 = logs()
text1 = open(l1[0], encoding="utf-8").read() if l1 else ""
check("Protokoll: eine Datei je Sitzung mit Datum/Zeit/PID im Namen", len(l1) == 1 and "_p" in os.path.basename(l1[0]), [os.path.basename(x) for x in l1])
check("Protokoll: Programmstart mit Programmversion", "Programmstart (Programm 5." in text1, text1[:120])
check("Protokoll: print-Ausgabe steht in der Datei", "Hallo Protokoll" in text1)
check("Protokoll: unbehandelte Ausnahme im Hauptfaden", "Hauptfaden kaputt" in text1 and "Nicht abgefangene Ausnahme" in text1)
check("Protokoll: unbehandelte Ausnahme im Nebenfaden (mit Fadenname)", "Faden „rechnung“" in text1 and "ZeroDivisionError" in text1)
check("Protokoll: sauberes Ende steht als Endmarke", "=== Programmende ===" in text1)
check("Protokoll: Absturzdatei ohne Absturz wird entfernt", not glob.glob(os.path.join(verz, "*_absturz.txt")))

time.sleep(1.1)
r = lauf("import faulthandler\nprint('vor dem Absturz', flush=True)\nfaulthandler._sigsegv()\n")
check("harter Absturz: Prozess endet nicht mit 0", r.returncode != 0, r.returncode)
a = glob.glob(os.path.join(verz, "*_absturz.txt"))
atext = open(a[0], encoding="utf-8").read() if a else ""
check("harter Absturz: faulthandler schreibt den Python-Stapel in die Absturzdatei", "Windows fatal exception" in atext or "Fatal Python error" in atext
      or "Segmentation fault" in atext, atext[:100].replace("\n", " "))

from src import protokoll as P
fa = P.fruehere_abstuerze(verz=verz)
check("nächster Start: früherer Absturz wird erkannt (Grund 'Absturz')", len(fa) == 1 and fa[0]["grund"] == "Absturz", fa)
check("Sitzung mit sauberem Ende wird nicht als Absturz gemeldet", all(f["pfad"] != l1[0] for f in fa))
P.absturz_gemeldet(fa[0]["pfad"])
check("nach 'gemeldet' erscheint der Hinweis nicht mehr", P.fruehere_abstuerze(verz=verz) == [])

# unerwartetes Ende ohne faulthandler-Eintrag (Prozess beendet, keine Endmarke)
time.sleep(1.1)
r = lauf("import os\nprint('abgeschossen', flush=True)\nfor h in list(__import__('logging').getLogger('fem').handlers): h.flush()\nos._exit(3)\n")
fb = P.fruehere_abstuerze(verz=verz)
check("Prozess ohne Endmarke (os._exit): 'unerwartetes Ende'", len(fb) == 1 and fb[0]["grund"] == "unerwartetes Ende", fb)

# Aufräumen: nur die letzten 10 Sitzungen bleiben
for i in range(14):
    stamp = f"2020010{1 + i // 10}_{i:02d}0000" if i < 10 else f"2020011{i - 10}_000000"
    with open(os.path.join(verz, f"fem_{stamp}_p{100 + i}.log"), "w", encoding="utf-8") as f:
        f.write("alt\n=== Programmende ===\n")
before = len(logs())
r = lauf("print('neuer Lauf')")
n_nach = len(logs())
check("Aufräumen: höchstens 10 Sitzungsprotokolle bleiben erhalten", before > 10 and n_nach <= 10, f"{before} -> {n_nach}")

# Bereinigung persönlicher Daten
os.environ["USERNAME"], os.environ["COMPUTERNAME"] = "Hans_Muster", "BUEROPC12"
os.environ["LOCALAPPDATA"] = r"C:\Users\Hans_Muster\AppData\Local"
roh = (r"Datei C:\Users\Hans_Muster\Documents\Projekt\a.step  von hans@beispiel.de auf BUEROPC12 (Benutzer Hans_Muster)")
sauber = P.bereinigen(roh)
check("Bereinigung: Benutzername, Rechnername, E-Mail entfernt",
      "Hans_Muster" not in sauber and "BUEROPC12" not in sauber and "beispiel.de" not in sauber, sauber)
check("Bereinigung: übrige Pfade und Wörter bleiben lesbar", "a.step" in sauber and "Projekt" in sauber, sauber)

# Fehlerbericht
os.environ["LOCALAPPDATA"] = logdir
P_verz = P.log_verzeichnis()
check("Fehlerbericht: Logordner folgt LOCALAPPDATA", P_verz == verz, P_verz)
with open(os.path.join(verz, "fem_20300101_000000_p1.log"), "w", encoding="utf-8") as f:
    f.write("Benutzer Hans_Muster, Mail x@y.de, Ordner " + os.path.expanduser("~") + "\n=== Programmende ===\n")
zielzip = os.path.join(work, "bericht.zip")
namen = P.fehlerbericht_schreiben(zielzip, sitzungen=2, systemtext="Test PC BUEROPC12\n")
with zipfile.ZipFile(zielzip) as z:
    inhalt = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}
check("Fehlerbericht: LIESMICH, Systemdaten und Protokolle in der ZIP-Datei",
      "LIESMICH.txt" in inhalt and "systemdaten.txt" in inhalt and any(n.startswith("protokoll_") for n in inhalt), list(inhalt))
check("Fehlerbericht: höchstens 2 Sitzungen", sum(n.startswith("protokoll_") for n in inhalt) <= 2, list(inhalt))
check("Fehlerbericht: keine persönlichen Angaben im Inhalt",
      all("Hans_Muster" not in t and "BUEROPC12" not in t and "x@y.de" not in t for t in inhalt.values()))
P.fehlerbericht_schreiben(os.path.join(work, "b2.zip"), sitzungen=20)
with zipfile.ZipFile(os.path.join(work, "b2.zip")) as z:
    ab = [n for n in z.namelist() if n.startswith("absturz_")]
    check("Fehlerbericht (alle Sitzungen): enthält die Absturzdatei der abgestürzten Sitzung (auch nach 'gemeldet')",
          len(ab) == 1 and ("Windows fatal exception" in z.read(ab[0]).decode("utf-8", "replace")
                            or "Fatal Python error" in z.read(ab[0]).decode("utf-8", "replace")), ab)

# =====================================================================================================  Projektformat
print("--- Projektformat")
from src import projektformat as PF
from src.version import PROGRAMM_VERSION

alt = {"cad_path": "x.step", "material": {"E": 210.0, "nu": 0.3}, "part_materials": {"0": {"E": 70.0, "nu": 0.33}}, "bcs": []}
neu, hin = PF.migriere(alt)
check("Migration: Projekt ohne Formatangabe = Format 1 -> aktuelles Format", PF.format_von(alt) == 1 and neu["projekt_format"] == PF.FORMAT_AKTUELL, neu.get("projekt_format"))
check("Migration: E-Modul GPa -> MPa (210 -> 210000, 70 -> 70000), material_units gesetzt",
      neu["material"]["E"] == 210000.0 and neu["part_materials"]["0"]["E"] == 70000.0 and neu["material_units"] == "MPa", neu["material"])
check("Migration: Original bleibt unverändert", alt["material"]["E"] == 210.0 and "projekt_format" not in alt)
check("Migration: Hinweise auf Deutsch (Umstellung, GPa)", any("Format 1" in h for h in hin) and any("GPa" in h for h in hin), hin)
n2, h2 = PF.migriere(neu)
check("Migration: zweites Mal ohne Wirkung (idempotent, keine Hinweise)", n2 == neu and h2 == [], h2)
mpa = {"cad_path": "x", "material": {"E": 210000.0}, "material_units": "MPa"}
check("Migration: Projekt mit material_units=MPa behält E", PF.migriere(mpa)[0]["material"]["E"] == 210000.0)
try:
    PF.migriere({"cad_path": "x", "projekt_format": PF.FORMAT_AKTUELL + 1, "programm_version": "9.9.9"})
    check("neueres Format: Fehler ProjektZuNeu", False)
except PF.ProjektZuNeu as ex:
    check("neueres Format: ProjektZuNeu mit klarer Meldung (Format, Version, Abhilfe)",
          str(PF.FORMAT_AKTUELL + 1) in str(ex) and "9.9.9" in str(ex) and "aktualisieren" in str(ex), str(ex).splitlines()[0])
for schlecht in ({"projekt_format": "abc"}, {"projekt_format": 0}, [1, 2], "text"):
    try:
        PF.migriere(schlecht)
        check(f"ungültige Formatangabe {schlecht!r}: Fehler", False)
    except PF.ProjektUngueltig:
        check(f"ungültige Formatangabe {schlecht!r}: ProjektUngueltig", True)

# alle Projekte in tests/ und validation/cases/ (und Varianten-Aufbauten)
dateien = [f for f in glob.glob(os.path.join(ROOT, "tests", "*.json")) + glob.glob(os.path.join(ROOT, "validation", "cases", "*.json"))
           + glob.glob(os.path.join(ROOT, "validation", "cases", "varianten", "*", "aufbau.json"))
           if not f.endswith(".probes.json")]
projekte, fehler = [], []
for f in dateien:
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    if isinstance(d, dict) and "cad_path" in d:
        projekte.append((f, d))
check("Projekte gefunden (tests/, validation/cases/, Varianten)", len(projekte) >= 50, len(projekte))
for f, d in projekte:
    try:
        vorher = json.dumps(d, sort_keys=True)
        m, h = PF.migriere(d)
        if json.dumps(d, sort_keys=True) != vorher:
            fehler.append((os.path.basename(f), "Original verändert"))
        # Alt-Projekte (Format < aktuell) tragen nach der Umstellung die laufende Programmversion; Projekte, die schon im
        # aktuellen Format liegen, kommen unverändert zurück (Docstring von migriere) – ihre Version bleibt die der Datei.
        # So hängt die Prüfung nicht an der Versionsnummer des Programms (TS1/T6: Anhebung auf 5.2.0 machte sie rot).
        soll_version = d.get("programm_version") if PF.format_von(d) == PF.FORMAT_AKTUELL else PROGRAMM_VERSION
        if m["projekt_format"] != PF.FORMAT_AKTUELL or m["programm_version"] != soll_version:
            fehler.append((os.path.basename(f), "Version nicht gesetzt"))
        json.dumps(m)
        faktor = 1.0 if d.get("material_units") == "MPa" else 1000.0         # nur GPa-Altprojekte werden umgerechnet
        mats_vor = [d.get("material")] + list((d.get("part_materials") or {}).values())
        mats_nach = [m.get("material")] + list((m.get("part_materials") or {}).values())
        for a_, b_ in zip(mats_vor, mats_nach):
            if isinstance(a_, dict) and "E" in a_ and abs(float(b_["E"]) - float(a_["E"]) * faktor) > 1e-9 * max(1.0, abs(float(b_["E"]))):
                fehler.append((os.path.basename(f), f"E {a_['E']} -> {b_['E']} (Faktor {faktor})"))
        if m["cad_path"] != d["cad_path"] or m["bcs"] != d.get("bcs", []):
            fehler.append((os.path.basename(f), "Inhalt verändert"))
        m2, h2 = PF.migriere(m)
        if m2 != m or h2:
            fehler.append((os.path.basename(f), "nicht idempotent"))
    except Exception as ex:                                        # noqa: BLE001
        fehler.append((os.path.basename(f), repr(ex)))
check(f"Migration über alle {len(projekte)} Projekte: Version gesetzt, Inhalt gleich, E in MPa, idempotent", not fehler, fehler[:5])

# Sicherungskopie
pj = os.path.join(work, "p.json")
json.dump(alt, open(pj, "w", encoding="utf-8"))
b = PF.sicherung_vor_ueberschreiben(pj)
check("Sicherungskopie: Projekt in Format 1 -> <Datei>.format1.bak mit altem Inhalt",
      b == pj + ".format1.bak" and json.load(open(b, encoding="utf-8")) == alt, b)
json.dump({"x": 1}, open(pj, "w", encoding="utf-8"))
check("Sicherungskopie: vorhandene (älteste) Sicherung wird nicht überschrieben", PF.sicherung_vor_ueberschreiben(pj) is None
      and json.load(open(pj + ".format1.bak", encoding="utf-8")) == alt)
json.dump(neu, open(pj, "w", encoding="utf-8"))
os.remove(pj + ".format1.bak")
check("Sicherungskopie: aktuelles Format -> keine Kopie", PF.sicherung_vor_ueberschreiben(pj) is None and not os.path.exists(pj + ".format1.bak"))
check("Sicherungskopie: nicht vorhandene Datei -> None", PF.sicherung_vor_ueberschreiben(os.path.join(work, "gibtsnicht.json")) is None)

# =====================================================================================================  Oberfläche
print("--- Oberfläche (offscreen, keine Rechnung)")
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication(sys.argv)
import src.main as M
from src.ui import systemdialoge as SD

meldungen = []
for n in ("warning", "critical", "information"):
    setattr(QMessageBox, n, staticmethod(lambda parent, titel, text, *a, _n=n, **k: meldungen.append((_n, titel, text))))

w = M.MainWindow()
daten = w._collect_project_data("x.step")
check("Speichern: Projektdaten tragen projekt_format und programm_version",
      daten.get("projekt_format") == PF.FORMAT_AKTUELL and daten.get("programm_version") == PROGRAMM_VERSION, daten.get("projekt_format"))

# systemdialoge: Menüeinträge, Hintergrundprüfung (gemockt)
n_vorher = len(w.hilfe_menu.actions())
gesund()
SD.SP.pruefe_system.__globals__  # noqa: B018 – Modul vorhanden
eigen = SP.pruefe_system
fertig = SP.Systempruefung(punkte=[SP.Pruefpunkt("gpu", "Grafikkarte (CUDA)", SP.FEHLER, "keine Karte")], schnellmodus=False,
                           praezisionsmodus=True, gesperrt_schnell="keine Karte")
SD.SP.pruefe_system = lambda: fertig
SD.installiere(w, pruefen=True, nachfragen=False)
t_ende = time.time() + 10
while getattr(w, "_systempruefung", None) is None and time.time() < t_ende:
    app.processEvents()
    time.sleep(0.05)
SD.SP.pruefe_system = eigen
for n, f in orig.items():
    setattr(SP, n, f)
namen_menue = [a.text() for a in w.hilfe_menu.actions()]
check("Hilfe-Menü: 'Systemprüfung …' und 'Fehlerbericht speichern …' eingetragen",
      "Systemprüfung …" in namen_menue and "Fehlerbericht speichern …" in namen_menue and len(namen_menue) == n_vorher + 2, namen_menue)
check("Hintergrundprüfung liefert Ergebnis ins Fenster, Statuszeile nennt gesperrten Rapid-Modus",
      w._systempruefung is fertig and "Rapid-Modus gesperrt" in w.statusBar().currentMessage(), w.statusBar().currentMessage())
html = SD.pruefung_als_html(fertig)
check("Dialoginhalt: Modi und Abhilfe sichtbar", "Rapid-Modus: <b>gesperrt</b>" in html and "Exact-Modus: nutzbar" in html, html[:120])
dlg = SD.SystemPruefDialog(w, fertig)
bild_ordner = os.path.join(ROOT, "screenshots", "ergebnisse")          # Anwenderwunsch: Bild zu jedem Test (nicht committen)
try:
    os.makedirs(bild_ordner, exist_ok=True)
    SD.SystemPruefDialog(w, e_echt).grab().save(os.path.join(bild_ordner, "PR9_Systempruefung.png"))
except Exception as ex:                                              # noqa: BLE001
    print("Bild nicht gespeichert:", ex)
check("Dialog 'Systemprüfung' baut sich auf", "Grafikkarte" in dlg.ansicht.toPlainText(), dlg.ansicht.toPlainText()[:60])

# Laden: zu neues Projekt, altes Projekt (GPa, ohne Formatangabe), Sicherungskopie beim Speichern
from build123d import Box, export_step
step = os.path.join(work, "kasten.step")
export_step(Box(40, 20, 10), step)
too_new = os.path.join(work, "neu.json")
json.dump({"cad_path": step, "projekt_format": PF.FORMAT_AKTUELL + 3, "programm_version": "9.0.0"}, open(too_new, "w"))
meldungen.clear()
w.load_project_file(too_new)
check("Projekt aus neuerer Version: Meldung mit Abhilfe, nichts geladen",
      any(m[0] == "critical" and "neueren Programmversion" in m[2] for m in meldungen) and not w.cad_parts, meldungen[-1:] if meldungen else "keine Meldung")

alt_pfad = os.path.join(work, "altes_projekt.json")
alt_inhalt = {"cad_path": step, "material": {"E": 210.0, "nu": 0.3, "rho": 7.85}, "bcs": []}
json.dump(alt_inhalt, open(alt_pfad, "w", encoding="utf-8"), indent=4)
meldungen.clear()
w.load_project_file(alt_pfad)
check("Altes Projekt (v4, E in GPa) lädt: E = 210000 MPa", len(w.cad_parts) == 1 and abs(w.material["E"] - 210000.0) < 1e-6, w.material)
check("Altes Projekt: Statuszeile meldet die Umstellung", "umgestellt" in w.statusBar().currentMessage(), w.statusBar().currentMessage())
check("Altes Projekt: Datei auf der Platte bleibt beim Laden unverändert", json.load(open(alt_pfad, encoding="utf-8")) == alt_inhalt)
w.save_project_files(direkt=True)
gespeichert = json.load(open(alt_pfad, encoding="utf-8")) if os.path.exists(alt_pfad) else {}
ziel_json = w.project_file
daten_neu = json.load(open(ziel_json, encoding="utf-8"))
check("Speichern: Datei trägt Format und Programmversion", daten_neu.get("projekt_format") == PF.FORMAT_AKTUELL
      and daten_neu.get("programm_version") == PROGRAMM_VERSION, ziel_json)
bak = glob.glob(os.path.join(os.path.dirname(ziel_json), "*.format1.bak"))
if os.path.abspath(ziel_json) == os.path.abspath(alt_pfad):
    check("Speichern über altes Projekt: Sicherungskopie *.format1.bak mit altem Inhalt",
          len(bak) == 1 and json.load(open(bak[0], encoding="utf-8")) == alt_inhalt, bak)
else:
    check("Speichern in neuen Projektordner: Original unverändert, keine Kopie nötig",
          json.load(open(alt_pfad, encoding="utf-8")) == alt_inhalt and not bak, bak)
w.load_project_file(ziel_json)
check("Neu gespeichertes Projekt lädt ohne Umstellungshinweis, E bleibt 210000", len(w.cad_parts) == 1 and abs(w.material["E"] - 210000.0) < 1e-6
      and "umgestellt" not in w.statusBar().currentMessage(), w.statusBar().currentMessage())

shutil.rmtree(work, ignore_errors=True)
print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
