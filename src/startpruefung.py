"""Startprüfung (PR9, Doku 40 „Startprüfung“): Ist der PC bereit? GPU/CUDA/Treiber, Speicher, Python-Pakete, Gmsh, CalculiX.

Ohne Qt, ohne Rechnung: es werden nur Versionen und freie Mengen abgefragt (`nvidia-smi` einmal, `ccx -v` einmal, Importe).
Jede Prüfung fängt ihre eigenen Fehler ab – die Startprüfung darf das Programm nie am Start hindern. Ergebnis ist eine
Liste von Prüfpunkten mit Status (ok | warnung | fehler), Klartext und Abhilfe sowie die Folgerung, welche Modi nutzbar sind:

* Rapid-Modus (Voxel, GPU/CUDA): braucht NVIDIA-Karte mit Treiber, `warp-lang` und die Grundpakete.
* Exact-Modus (CalculiX + Gmsh): braucht keine Grafikkarte, aber `gmsh` und `ccx`.

Die Oberfläche (src/ui/systemdialoge.py) führt `pruefe_system()` in einem Hintergrundfaden aus; das Fenster ist sofort
bedienbar."""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

from src.version import PROGRAMM_VERSION

OK, WARNUNG, FEHLER = "ok", "warnung", "fehler"
_RANG = {OK: 0, WARNUNG: 1, FEHLER: 2}

PYTHON_MIN = (3, 12)
RAM_FREI_WARN_GB = 4.0
RAM_FREI_FEHLER_GB = 1.5
GPU_FREI_WARN_GB = 2.0
PLATTE_FREI_WARN_GB = 2.0

# Pakete des Programmprozesses (Importname, pip-Name). Ohne eines davon startet das Programm nicht oder nicht ganz.
# Qt kommt aus PySide6_Essentials (LGPL-Module); das Sammelpaket „PySide6“ mit den Zusatzmodulen ist nicht nötig (LZ3).
PAKETE_PFLICHT = [("PySide6", "PySide6_Essentials"), ("pyvista", "pyvista"), ("pyvistaqt", "pyvistaqt"), ("build123d", "build123d"),
                  ("numpy", "numpy"), ("scipy", "scipy"), ("vtk", "vtk"), ("psutil", "psutil"), ("pyqtgraph", "pyqtgraph")]
PAKET_GPU = ("warp", "warp-lang")                  # Rapid-Modus
PAKET_GMSH = ("gmsh", "gmsh")                      # Exact-Modus


@dataclass
class Pruefpunkt:
    id: str
    titel: str
    status: str                  # ok | warnung | fehler
    text: str
    abhilfe: str = ""
    dauer_s: float = 0.0


@dataclass
class Systempruefung:
    punkte: list = field(default_factory=list)
    schnellmodus: bool = False
    praezisionsmodus: bool = False
    dauer_s: float = 0.0
    gesperrt_schnell: str = ""           # Klartext, warum der Rapid-Modus gesperrt ist (leer: nutzbar)
    gesperrt_praezise: str = ""

    @property
    def status(self):
        return max((p.status for p in self.punkte), key=lambda s: _RANG[s], default=OK)

    def punkt(self, id_):
        return next((p for p in self.punkte if p.id == id_), None)

    def kurz(self):
        """Eine Zeile für die Statusleiste."""
        if self.status == OK:
            return "Systemprüfung: alles in Ordnung (Rapid- und Exact-Modus nutzbar)."
        teile = []
        if self.gesperrt_schnell:
            teile.append("Rapid-Modus gesperrt")
        if self.gesperrt_praezise:
            teile.append("Exact-Modus gesperrt")
        n = sum(1 for p in self.punkte if p.status != OK)
        return "Systemprüfung: " + (", ".join(teile) + " – " if teile else "") + f"{n} Hinweis{'e' if n != 1 else ''} (Hilfe → Systemprüfung)."

    def text(self, nur_auffaellig=False):
        marke = {OK: "[ok]    ", WARNUNG: "[Hinweis]", FEHLER: "[FEHLER]"}
        zeilen = []
        for p in self.punkte:
            if nur_auffaellig and p.status == OK:
                continue
            zeilen.append(f"{marke[p.status]} {p.titel}: {p.text}")
            if p.abhilfe and p.status != OK:
                zeilen.append(f"          Abhilfe: {p.abhilfe}")
        return "\n".join(zeilen)


# ------------------------------------------------------------------------------------------ Messfunktionen
# (jede einzeln austauschbar; die Tests ersetzen sie, damit ohne GPU, ccx und Gmsh geprüft werden kann)
def _paket_version(pip_name):
    """Installierte Version eines Pakets oder None."""
    from importlib import metadata
    try:
        return metadata.version(pip_name)
    except metadata.PackageNotFoundError:
        return None


def _nvidia_smi():
    """(Name, Treiberversion, gesamt MiB, frei MiB) der ersten NVIDIA-Karte oder None (kein nvidia-smi / keine Karte)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        winpfad = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe")
        exe = winpfad if os.path.isfile(winpfad) else None
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name,driver_version,memory.total,memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=8, creationflags=_ohne_fenster())
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        name, treiber, gesamt, frei = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        return name, treiber, int(float(gesamt)), int(float(frei))
    except ValueError:
        return None


def _ohne_fenster():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _warp_cuda():
    """(cuda_nutzbar, Meldung) – warp importierbar und CUDA-Gerät vorhanden. Kein Rechnen, nur Gerätesuche."""
    try:
        import warp as wp
    except Exception as e:                                      # noqa: BLE001 – fehlt oder defekt
        return False, f"warp-lang nicht importierbar ({type(e).__name__}: {e})"
    try:
        wp.config.quiet = True
        if not wp.is_cuda_available():
            return False, "warp findet keine CUDA-Grafikkarte"
        d = wp.get_device("cuda:0")
        return True, f"{getattr(d, 'name', 'cuda:0')}, Rechenfähigkeit {getattr(d, 'arch', '?')}"
    except Exception as e:                                      # noqa: BLE001
        return False, f"CUDA-Abfrage fehlgeschlagen ({type(e).__name__}: {e})"


def _ram():
    """(frei, gesamt) in Byte oder (None, None)."""
    try:
        import psutil
        vm = psutil.virtual_memory()
        return int(vm.available), int(vm.total)
    except Exception:                                           # noqa: BLE001
        return None, None


def _cache_datei():
    from src import appdaten
    return os.path.join(appdaten.datenordner(), "startpruefung_cache.json")


def _cache_lesen(name, schluessel):
    """Zuletzt erfolgreich geprüfte Version, wenn sich Datei und Ordner seitdem nicht geändert haben (sonst None)."""
    try:
        with open(_cache_datei(), encoding="utf-8") as fh:
            eintrag = json.load(fh).get(name) or {}
        return eintrag["version"] if eintrag.get("schluessel") == schluessel else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _cache_schreiben(name, schluessel, version):
    """Nur Erfolge merken; ein Fehler beim Schreiben (gesperrter Ordner u. ä.) bleibt ohne Folgen."""
    try:
        try:
            with open(_cache_datei(), encoding="utf-8") as fh:
                daten = json.load(fh)
            daten = daten if isinstance(daten, dict) else {}
        except (OSError, ValueError):
            daten = {}
        daten[name] = {"schluessel": schluessel, "version": version}
        os.makedirs(os.path.dirname(_cache_datei()), exist_ok=True)
        with open(_cache_datei(), "w", encoding="utf-8") as fh:
            json.dump(daten, fh)
    except OSError:
        pass


def _datei_schluessel(pfad):
    """Größe und Änderungszeit der Datei und ihres Ordners (ein gelöschtes oder getauschtes Bibliotheksteil ändert den Ordner)."""
    a, b = os.stat(pfad), os.stat(os.path.dirname(pfad))
    return f"{pfad}|{a.st_size}|{a.st_mtime_ns}|{b.st_mtime_ns}"


def _gmsh_version():
    """Gmsh-Version. Der Import der Bibliothek braucht 0,4–0,9 s; nach einem erfolgreichen Import wird die Version
    gemerkt (Schlüssel: Python-Version, Paketdatei und -ordner), bis sich dort etwas ändert."""
    schluessel = None
    try:
        import importlib.util
        spec = importlib.util.find_spec("gmsh")
        if spec is not None and spec.origin:
            schluessel = f"{sys.version_info[:3]}|{_datei_schluessel(spec.origin)}"
            version = _cache_lesen("gmsh", schluessel)
            if version:
                return version
    except Exception:                                           # noqa: BLE001 – dann wie ohne Zwischenspeicher prüfen
        schluessel = None
    try:
        import gmsh
        version = str(gmsh.__version__)
    except Exception as e:                                      # noqa: BLE001
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    if schluessel:
        _cache_schreiben("gmsh", schluessel, version)
    return version


def _ccx_pfad():
    from src.praezise.ccx_lauf import finde_ccx
    return finde_ccx()


def _ccx_version(exe):
    """Versionstext von `ccx -v` (z. B. „2.23“). Ausnahme bei nicht lauffähigem Programm. Der Start des Programms samt
    DLLs braucht 0,6–1,3 s; eine erfolgreich geprüfte Fassung wird gemerkt, bis sich Datei oder Ordner ändern."""
    try:
        schluessel = _datei_schluessel(exe)
        version = _cache_lesen("ccx", schluessel)
        if version:
            return version
    except OSError:
        schluessel = None
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(exe) + os.pathsep + env.get("PATH", "")
    r = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=10, env=env, cwd=tempfile.gettempdir(),
                       creationflags=_ohne_fenster())
    text = (r.stdout or "") + (r.stderr or "")
    import re
    m = re.search(r"[Vv]ersion\s+([0-9][0-9.]*)", text)
    if not m:
        raise RuntimeError(f"unerwartete Ausgabe von ccx -v (Rückgabewert {r.returncode}): {text.strip()[:120]!r}")
    if schluessel:
        _cache_schreiben("ccx", schluessel, m.group(1))
    return m.group(1)


def _platte_frei(ordner):
    try:
        return shutil.disk_usage(ordner).free
    except OSError:
        return None


# ------------------------------------------------------------------------------------------ Prüfungen
def _gb(b):
    return f"{b / 2 ** 30:.1f}".replace(".", ",")


def _pruefe_python():
    v = sys.version_info
    text = f"Python {v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) < PYTHON_MIN:
        return Pruefpunkt("python", "Python", FEHLER, text + f" ist zu alt (benötigt ab {PYTHON_MIN[0]}.{PYTHON_MIN[1]}).",
                          "Eine neuere Python-Version installieren und die Pakete mit „pip install -r requirements.txt“ einrichten.")
    return Pruefpunkt("python", "Python", OK, text)


def _pruefe_pakete():
    fehlen, version = [], {}
    for modul, pip_name in PAKETE_PFLICHT:
        v = _paket_version(pip_name)
        if v is None:
            fehlen.append(pip_name)
        else:
            version[pip_name] = v
    if fehlen:
        return Pruefpunkt("pakete", "Python-Pakete", FEHLER, "Es fehlen: " + ", ".join(fehlen) + ".",
                          "Im Programmordner „venv\\Scripts\\python.exe -m pip install -r requirements.txt“ ausführen "
                          "(Internetverbindung nötig), danach das Programm neu starten.")
    return Pruefpunkt("pakete", "Python-Pakete", OK, f"{len(version)} Pakete vorhanden (PySide6 {version['PySide6_Essentials']}, "
                      f"numpy {version['numpy']}, pyvista {version['pyvista']}).")


def _pruefe_gpu():
    """GPU/CUDA/Treiber und freier GPU-Speicher (Rapid-Modus)."""
    smi = _nvidia_smi()
    warp_v = _paket_version(PAKET_GPU[1])
    if smi is None:
        return Pruefpunkt("gpu", "Grafikkarte (CUDA)", FEHLER,
                          "Keine NVIDIA-Grafikkarte mit Treiber gefunden. Der Rapid-Modus (Voxel-Löser) rechnet auf einer "
                          "NVIDIA-Karte und ist gesperrt.",
                          "NVIDIA-Treiber installieren bzw. aktualisieren (nvidia.com/drivers) und das Programm neu starten. "
                          "Der Exact-Modus (CalculiX) funktioniert auch ohne Grafikkarte.")
    name, treiber, gesamt, frei = smi
    kopf = f"{name}, Treiber {treiber}, {_gb(gesamt * 2 ** 20)} GB Speicher ({_gb(frei * 2 ** 20)} GB frei)"
    if warp_v is None:
        return Pruefpunkt("gpu", "Grafikkarte (CUDA)", FEHLER, kopf + ". Das Paket warp-lang fehlt – Rapid-Modus gesperrt.",
                          "„venv\\Scripts\\python.exe -m pip install warp-lang“ ausführen und das Programm neu starten.")
    cuda, meldung = _warp_cuda()
    if not cuda:
        return Pruefpunkt("gpu", "Grafikkarte (CUDA)", FEHLER, f"{kopf}. {meldung} – Rapid-Modus gesperrt.",
                          "NVIDIA-Treiber auf die neueste Version aktualisieren (ältere Treiber unterstützen das benötigte CUDA "
                          "nicht) und den PC neu starten. Der Exact-Modus bleibt nutzbar.")
    if frei < GPU_FREI_WARN_GB * 1024:
        return Pruefpunkt("gpu", "Grafikkarte (CUDA)", WARNUNG,
                          f"{kopf}. Nur wenig GPU-Speicher frei – große Modelle brechen mit Speicherfehler ab.",
                          "Andere Programme schließen, die die Grafikkarte nutzen (Spiele, Browser mit GPU-Beschleunigung, "
                          "Videoprogramme), oder die Auflösung verringern.")
    return Pruefpunkt("gpu", "Grafikkarte (CUDA)", OK, f"{kopf}; warp {warp_v}.")


def _pruefe_ram():
    frei, gesamt = _ram()
    if frei is None:
        return Pruefpunkt("ram", "Arbeitsspeicher", WARNUNG, "Der freie Arbeitsspeicher ließ sich nicht abfragen.", "")
    text = f"{_gb(frei)} GB frei von {_gb(gesamt)} GB"
    if frei < RAM_FREI_FEHLER_GB * 2 ** 30:
        return Pruefpunkt("ram", "Arbeitsspeicher", FEHLER, text + " – zu wenig für das Programm.",
                          "Andere Programme schließen und das Programm neu starten.")
    if frei < RAM_FREI_WARN_GB * 2 ** 30:
        return Pruefpunkt("ram", "Arbeitsspeicher", WARNUNG, text + " – knapp; große Modelle können fehlschlagen.",
                          "Andere Programme schließen oder mit grobem Netz arbeiten.")
    return Pruefpunkt("ram", "Arbeitsspeicher", OK, text + ".")


def _pruefe_platte():
    ordner = tempfile.gettempdir()
    frei = _platte_frei(ordner)
    if frei is None:
        return Pruefpunkt("platte", "Speicherplatz", OK, "nicht abfragbar (übersprungen).")
    if frei < PLATTE_FREI_WARN_GB * 2 ** 30:
        return Pruefpunkt("platte", "Speicherplatz", WARNUNG, f"Nur {_gb(frei)} GB frei im Ordner für Zwischendateien.",
                          "Platz schaffen (Rechnungen, besonders im Exact-Modus, legen Arbeitsordner an).")
    return Pruefpunkt("platte", "Speicherplatz", OK, f"{_gb(frei)} GB frei für Zwischendateien.")


def _pruefe_gmsh():
    try:
        v = _gmsh_version()
    except Exception as e:                                      # noqa: BLE001
        return Pruefpunkt("gmsh", "Gmsh (Netzgenerator)", WARNUNG,
                          f"nicht verfügbar ({e}) – Exact-Modus gesperrt.",
                          "„venv\\Scripts\\python.exe -m pip install gmsh“ ausführen und das Programm neu starten. "
                          "Der Rapid-Modus ist davon nicht betroffen.")
    return Pruefpunkt("gmsh", "Gmsh (Netzgenerator)", OK, f"Version {v}.")


def _pruefe_ccx():
    try:
        exe = _ccx_pfad()
    except Exception as e:                                      # noqa: BLE001 – RechenkernFehlt u. a.
        return Pruefpunkt("ccx", "CalculiX (Rechenkern)", WARNUNG,
                          "CalculiX (ccx_static.exe) nicht gefunden – Exact-Modus gesperrt.",
                          "Menü Hilfe → „Rechenkern einrichten …“ lädt ihn automatisch vom Autor (Internet nötig). Oder "
                          "ccx_static.exe aus dem offiziellen CalculiX-Paket für Windows (calculix_2.23_4win.zip) in den "
                          "Ordner „rechenkern\\bin“ neben das Programm legen oder den Pfad in der "
                          "Umgebungsvariablen FEM_CCX angeben. Der Rapid-Modus ist davon nicht betroffen.")
    try:
        v = _ccx_version(exe)
    except Exception as e:                                      # noqa: BLE001
        return Pruefpunkt("ccx", "CalculiX (Rechenkern)", WARNUNG,
                          f"ccx.exe gefunden, startet aber nicht ({str(e)[:160]}) – Exact-Modus gesperrt.",
                          "Prüfen, ob die zugehörigen DLLs im selben Ordner liegen und kein Virenschutz das Programm blockiert; "
                          "ggf. die Installation erneuern.")
    return Pruefpunkt("ccx", "CalculiX (Rechenkern)", OK, f"Version {v} ({os.path.dirname(exe)}).")


def pruefe_system():
    """Alle Prüfungen ausführen. Jede wird einzeln abgesichert und zeitlich gemessen."""
    t0 = time.perf_counter()
    punkte = []
    for fkt, id_, titel in ((_pruefe_python, "python", "Python"), (_pruefe_pakete, "pakete", "Python-Pakete"),
                            (_pruefe_gpu, "gpu", "Grafikkarte (CUDA)"), (_pruefe_ram, "ram", "Arbeitsspeicher"),
                            (_pruefe_platte, "platte", "Speicherplatz"), (_pruefe_gmsh, "gmsh", "Gmsh (Netzgenerator)"),
                            (_pruefe_ccx, "ccx", "CalculiX (Rechenkern)")):
        t1 = time.perf_counter()
        try:
            p = fkt()
        except Exception as e:                                  # noqa: BLE001 – eine Prüfung darf nie den Start stören
            p = Pruefpunkt(id_, titel, WARNUNG, f"Prüfung selbst fehlgeschlagen ({type(e).__name__}: {e}).", "")
        p.dauer_s = time.perf_counter() - t1
        punkte.append(p)
    erg = Systempruefung(punkte=punkte)
    grund = lambda i: erg.punkt(i)                              # noqa: E731
    kern_ok = all(grund(i).status != FEHLER for i in ("python", "pakete", "ram"))
    if grund("gpu").status == FEHLER:
        erg.gesperrt_schnell = grund("gpu").text
    elif not kern_ok:
        erg.gesperrt_schnell = "Grundvoraussetzungen (Python, Pakete, Arbeitsspeicher) nicht erfüllt."
    if grund("gmsh").status == WARNUNG or grund("ccx").status == WARNUNG:
        erg.gesperrt_praezise = " ".join(grund(i).text for i in ("gmsh", "ccx") if grund(i).status == WARNUNG)
    elif not kern_ok:
        erg.gesperrt_praezise = "Grundvoraussetzungen (Python, Pakete, Arbeitsspeicher) nicht erfüllt."
    erg.schnellmodus = not erg.gesperrt_schnell
    erg.praezisionsmodus = not erg.gesperrt_praezise
    erg.dauer_s = time.perf_counter() - t0
    return erg


def systemdaten_text(pruefung=None):
    """Systemdaten für den Fehlerbericht (Text; persönliche Angaben entfernt `protokoll.bereinigen` danach)."""
    from src.projektformat import FORMAT_AKTUELL
    z = [f"Programm: FEM {PROGRAMM_VERSION} (Projektformat {FORMAT_AKTUELL})",
         f"Betriebssystem: {platform.platform()}",
         f"Python: {sys.version}",
         f"Prozessor: {platform.processor() or '?'}; logische Kerne: {os.cpu_count()}"]
    frei, gesamt = _ram()
    if frei is not None:
        z.append(f"Arbeitsspeicher: {_gb(frei)} GB frei von {_gb(gesamt)} GB")
    smi = None
    try:
        smi = _nvidia_smi()
    except Exception:                                           # noqa: BLE001
        pass
    z.append("Grafikkarte: " + (f"{smi[0]}, Treiber {smi[1]}, {smi[2]} MiB gesamt, {smi[3]} MiB frei" if smi else "keine NVIDIA-Karte gefunden"))
    z.append("")
    z.append("Paketversionen:")
    for _, pip_name in PAKETE_PFLICHT + [PAKET_GPU, PAKET_GMSH]:
        z.append(f"  {pip_name}: {_paket_version(pip_name) or 'fehlt'}")
    try:
        pruefung = pruefung or pruefe_system()
        z += ["", "Ergebnis der Startprüfung:", pruefung.text()]
    except Exception as e:                                      # noqa: BLE001
        z += ["", f"Startprüfung nicht möglich: {e}"]
    return "\n".join(z) + "\n"
