# testart: cpu
"""RL1/L6: Ordner und Einstellungen heißen „TensorV“; alte Daten (FEM, VoxelFEM, ~/.voxelfem, QSettings Huibuu/VoxelFEM) werden beim
ersten Start einmal übernommen, nichts wird überschrieben. RL1/L4/L5: eine Versionsquelle, Python-Mindestversion 3.12.
Aufruf: venv/Scripts/python.exe tests/test_appdaten.py"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


def schreibe(pfad, text):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(text)


def lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


work = tempfile.mkdtemp(prefix="fem_appdaten_")
lokal, roam, home = (os.path.join(work, n) for n in ("local", "roaming", "home"))
schreibe(os.path.join(lokal, "FEM", "rechenzeiten.json"), "alt-FEM")
schreibe(os.path.join(lokal, "FEM", "logs", "a.log"), "log-alt")
schreibe(os.path.join(lokal, "VoxelFEM", "autosave.json"), "alt-autosave")
schreibe(os.path.join(roam, "VoxelFEM", "werkstoffe_eigene.json"), "alt-werkstoffe")

code = """
import sys, json
sys.path.insert(0, r'%s')
from src import appdaten, materials, protokoll, startpruefung
from src.ui import resources
out = dict(daten=appdaten.datenordner(), wst=materials.eigene_datei(), log=protokoll.log_verzeichnis(),
           cache=startpruefung._cache_datei(), zeit=resources.zeitdatei())
print('JSON' + json.dumps(out))
""" % ROOT
env = dict(os.environ, LOCALAPPDATA=lokal, APPDATA=roam, USERPROFILE=home, HOME=home, PYTHONIOENCODING="utf-8")
env.pop("FEM_WERKSTOFF_DATEI", None)
env.pop("FEM_RECHENZEITEN", None)


def lauf():
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120, encoding="utf-8", errors="replace")
    zeile = [z for z in r.stdout.splitlines() if z.startswith("JSON")]
    import json
    return json.loads(zeile[0][4:]) if zeile else {"fehler": r.stderr[-400:]}


a = lauf()
check("Ordner heißen TensorV (Daten, Protokolle, Startprüfung, Rechenzeiten, Werkstoffe)",
      a.get("daten") == os.path.join(lokal, "TensorV") and a.get("log") == os.path.join(lokal, "TensorV", "logs")
      and a.get("cache", "").startswith(os.path.join(lokal, "TensorV")) and a.get("zeit", "").startswith(os.path.join(lokal, "TensorV"))
      and a.get("wst") == os.path.join(roam, "TensorV", "werkstoffe_eigene.json"), str(a)[:300])
check("Übernahme: Rechenzeiten und Protokolle aus FEM, Sicherung aus VoxelFEM",
      lies(os.path.join(lokal, "TensorV", "rechenzeiten.json")) == "alt-FEM" and lies(os.path.join(lokal, "TensorV", "logs", "a.log")) == "log-alt"
      and lies(os.path.join(lokal, "TensorV", "autosave.json")) == "alt-autosave")
check("Übernahme: eigene Werkstoffe aus %APPDATA% (alt: VoxelFEM)", lies(os.path.join(roam, "TensorV", "werkstoffe_eigene.json")) == "alt-werkstoffe")
check("Alte Ordner bleiben unberührt", lies(os.path.join(lokal, "FEM", "rechenzeiten.json")) == "alt-FEM")
schreibe(os.path.join(lokal, "TensorV", "rechenzeiten.json"), "neu")
schreibe(os.path.join(lokal, "FEM", "spaeter.json"), "spaeter")
lauf()
check("Zweiter Start überschreibt nichts und übernimmt nicht erneut",
      lies(os.path.join(lokal, "TensorV", "rechenzeiten.json")) == "neu" and not os.path.exists(os.path.join(lokal, "TensorV", "spaeter.json")))

# Einstellungen: alter Schlüssel wird übernommen (eigene INI-Dateien statt Registrierung)
from PySide6.QtCore import QSettings  # noqa: E402
from src import appdaten  # noqa: E402
check("QSettings-Name TensorV", (appdaten.QSETTINGS_ORGANISATION, appdaten.QSETTINGS_ANWENDUNG) == ("TensorV", "TensorV"))

# Version und Python
from src.version import PROGRAMM_VERSION  # noqa: E402
from src import startpruefung  # noqa: E402
check("Version hat die Form X.Y.Z", re.fullmatch(r"\d+\.\d+\.\d+", PROGRAMM_VERSION) is not None, PROGRAMM_VERSION)
pp = lies(os.path.join(ROOT, "pyproject.toml"))
check("pyproject: Build-System und Version aus src.version", "[build-system]" in pp and 'attr = "src.version.PROGRAMM_VERSION"' in pp
      and 'dynamic = ["version"]' in pp)
check("Python-Mindestversion 3.12 überall gleich", startpruefung.PYTHON_MIN == (3, 12) and 'requires-python = ">=3.12"' in pp
      and "Python 3.12" in lies(os.path.join(ROOT, "FEM_starten.bat")))
check("Keine alten Namen im Programmcode (VoxelFEM)", not [f for f in __import__("glob").glob(os.path.join(ROOT, "src", "**", "*.py"), recursive=True)
                                                           if "VoxelFEM" in lies(f) and not f.endswith("appdaten.py")])
bsp = [os.path.join(ROOT, "beispiele", o, n + ".json") for o, n in (("lochplatte", "Lochplatte"), ("komplex", "Testfile_Komplex"),
                                                                       ("kragtraeger_topologie", "Topologie_Kragtraeger"))]
check("Beispiele liegen in beispiele/ (Startseite findet sie)", all(os.path.exists(p) for p in bsp)
      and all(os.path.exists(p) for _, _, p in __import__("src.ui.startseite", fromlist=["x"]).BEISPIELE))

print("ALLES PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
