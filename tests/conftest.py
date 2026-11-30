"""pytest-Hülle um die vorhandenen Testskripte (Paket TS1).

Jedes `tests/test_*.py` läuft als eigener Prozess (`python tests/testhelfer.py tests/test_xyz.py`, offscreen) und zählt als
ein pytest-Fall. Urteil und Zählung kommen aus `tests/testauswertung.py` – derselbe Leser wie in der Validierungssuite:
rot bei FAIL-Zeile, Exit-Code ≠ 0, „Traceback“ auf stderr (auch Qt-Slots und Threads über den Testhelfer), fehlender
Schlussmarke oder weniger Prüfungen als im letzten vollständigen Lauf (`validation/testzahlen.json`). Auslassungen
(`SKIP Name | Grund`) werden gezählt und im Bericht ausgegeben.

Die **Testart** steht im Skriptkopf (`# testart: cpu|gpu|ccx|schwer`, innerhalb der ersten 15 Zeilen). Fehlt sie, ist das ein
Sammelfehler – ein neues Skript wird nicht mehr stillschweigend als „gpu“ übersprungen:
  cpu     läuft ohne CUDA und ohne ccx (GitHub rechnet es)
  ccx     braucht CalculiX/Gmsh, keine GPU (GitHub rechnet es; mit FEM_CCX_PFLICHT=1 ist ein fehlender Rechenkern ein FAIL)
  gpu     braucht die NVIDIA-Karte (Rapid-Rechnung); ohne GPU „übersprungen: keine GPU“
  schwer  GPU und sehr lang (Suite-Fälle wie Topologie-Benchmark); wie gpu markiert, zusätzlich `schwer`

  venv/Scripts/python.exe -m pytest -m "not gpu"      # nur Fälle ohne GPU
  venv/Scripts/python.exe -m pytest                   # alles (GPU nötig – nie parallel zu einer Suite!)
  venv/Scripts/python.exe -m pytest -k test_ui -s     # ein Skript, Ausgabe live

Umgebungsvariablen: `FEM_TEST_TIMEOUT` (Sekunden je Skript, Standard 3600), `FEM_KEINE_GPU=1` (GPU-Fälle überspringen),
`FEM_CCX_PFLICHT=1` (fehlender Rechenkern = FAIL, setzt GitHub)."""
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

_HIER = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HIER)
if _HIER not in sys.path:
    sys.path.insert(0, _HIER)
import testauswertung  # noqa: E402

TESTARTEN = ("cpu", "gpu", "ccx", "schwer")
_ART = re.compile(r"^#\s*testart:\s*(\w+)\s*$")


def testart_lesen(pfad):
    """Testart aus den ersten 15 Zeilen des Skripts; None, wenn sie fehlt oder unbekannt ist."""
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            for _, zeile in zip(range(15), f):
                m = _ART.match(zeile.strip())
                if m:
                    return m.group(1) if m.group(1) in TESTARTEN else None
    except OSError:
        pass
    return None


def _gpu_vorhanden():
    """True, wenn eine NVIDIA-GPU antwortet (nvidia-smi); `FEM_KEINE_GPU=1` erzwingt „keine GPU“."""
    if os.environ.get("FEM_KEINE_GPU") == "1":
        return False
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    try:
        return subprocess.run([smi, "-L"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def pytest_collection_modifyitems(config, items):
    if _gpu_vorhanden():
        return
    skip = pytest.mark.skip(reason="übersprungen: keine GPU")
    for item in items:
        if "gpu" in item.keywords:
            item.add_marker(skip)


def pytest_collect_file(file_path, parent):
    if file_path.suffix == ".py" and file_path.name.startswith("test_") and file_path.parent.name == "tests":
        return SkriptDatei.from_parent(parent, path=file_path)
    return None


class SkriptDatei(pytest.File):
    def collect(self):
        art = testart_lesen(self.path)
        if art is None:
            raise pytest.UsageError(
                f"{self.path.name}: Zeile „# testart: cpu|gpu|ccx|schwer“ fehlt im Skriptkopf (erste 15 Zeilen). "
                f"Jedes Testskript muss seine Art nennen (Doku 30).")
        yield SkriptFall.from_parent(self, name=self.path.stem, testart=art)


class SkriptFall(pytest.Item):
    def __init__(self, *, name, parent, testart, **kw):
        super().__init__(name, parent, **kw)
        self.testart = testart
        if testart == "schwer":
            self.add_marker("schwer")
            self.add_marker("gpu")
        else:
            self.add_marker(testart)

    def runtest(self):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", QT_QPA_PLATFORM="offscreen")
        timeout = float(os.environ.get("FEM_TEST_TIMEOUT", "3600"))
        t0 = time.time()
        try:
            p = subprocess.run([sys.executable, os.path.join(_HIER, "testhelfer.py"), str(self.path)], cwd=_ROOT, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired as e:
            raise SkriptFehler(f"Zeitüberschreitung nach {timeout:.0f} s", e.stdout or "") from None
        urteil = testauswertung.auswerten(p.stdout, p.stderr, p.returncode, skript=self.path.name)
        hinweis = ""
        if testauswertung.ist_abbau_absturz(urteil, p.returncode, p.stderr) and p.args and time.time() - t0 < 600:
            # Absturz beim Beenden nach vollständiger, grüner Ausgabe: einmal wiederholen (bleibt der Absturz, ist es rot)
            p = subprocess.run(p.args, cwd=_ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout)
            urteil = testauswertung.auswerten(p.stdout, p.stderr, p.returncode, skript=self.path.name)
            hinweis = "erster Lauf: Absturz beim Beenden (0xC0000005), Wiederholung " + ("grün" if not urteil["rot"] else "ebenfalls rot")
            self.user_properties.append(("hinweis", f"{self.path.stem} | {hinweis}"))
        self._bericht = urteil["kurz"]
        self.user_properties.append(("pruefungen", urteil["n_pass"] + urteil["n_fail"]))
        self.user_properties.append(("auslassungen", len(urteil["skips"])))
        for name, grund in urteil["skips"]:                    # sichtbar in der CI-Zusammenfassung (junit-Eigenschaften)
            self.user_properties.append(("auslassung", f"{name} | {grund}"))
        nur_skip = not urteil["proben"] and urteil["skips"] and p.returncode == 0 and "Traceback" not in (p.stderr or "")
        if nur_skip:
            pytest.skip("ausgelassen: " + "; ".join(f"{n} ({g})" for n, g in urteil["skips"]))
        if urteil["rot"]:
            raise SkriptFehler(self._bericht + " – " + "; ".join(urteil["fehler"]), p.stdout or "", p.stderr or "", urteil["fails"])

    def repr_failure(self, excinfo):
        e = excinfo.value
        if not isinstance(e, SkriptFehler):
            return super().repr_failure(excinfo)
        teile = [e.kurz]
        if e.fails:
            teile += ["", "Fehlgeschlagene Prüfungen:"] + e.fails
        if e.stderr.strip():
            teile += ["", "stderr (Ende):"] + e.stderr.strip().splitlines()[-25:]
        if not e.fails:
            teile += ["", "stdout (Ende):"] + str(e.stdout).strip().splitlines()[-25:]
        return "\n".join(teile)

    def reportinfo(self):
        return self.path, 0, f"Skript {self.path.name}"


class SkriptFehler(Exception):
    def __init__(self, kurz, stdout="", stderr="", fails=()):
        super().__init__(kurz)
        self.kurz, self.stdout, self.stderr, self.fails = kurz, stdout, stderr, list(fails)
