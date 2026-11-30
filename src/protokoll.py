"""Protokolldatei je Sitzung (N5, PR9): stdout/stderr zusätzlich in %LOCALAPPDATA%\\TensorV\\logs\\fem_<Datum>_<Zeit>_p<PID>.log.

Aufruf einmal beim Programmstart, möglichst vor allen schweren Imports: `protokoll.einrichten()`. Die Konsole bleibt
unverändert (falls vorhanden); mit `pythonw` (kein Konsolenfenster) sind stdout/stderr `None` – dann geht alles nur in
die Datei, und eine nicht abgefangene Ausnahme erscheint zusätzlich in einem Fehlerdialog (sonst bliebe ein
Startfehler unsichtbar).

PR9: eine Datei je Sitzung (innerhalb einer Sitzung rotierend; die letzten `_SITZUNGEN` Sitzungen bleiben erhalten).
Unbehandelte Ausnahmen (Hauptfaden, Nebenfäden, Qt-Slots) und harte Abstürze (faulthandler: Python-Stapel auch bei
Zugriffsfehlern in VTK/Qt/CUDA, Datei `…_absturz.txt`) werden mitgeschrieben. Ein sauberes Ende steht als Zeile
„=== Programmende ===“ im Protokoll; `fruehere_abstuerze()` erkennt beim nächsten Start Sitzungen ohne dieses Ende.
`fehlerbericht_schreiben()` packt Protokolle und Systemdaten ohne persönliche Daten in eine ZIP-Datei."""
import atexit
import contextlib
import faulthandler
import glob
import logging
import os
import re
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime
from logging.handlers import RotatingFileHandler

_MAX_BYTES = 5_000_000
_BACKUPS = 1
_SITZUNGEN = 10                  # so viele Sitzungsprotokolle bleiben erhalten (die ältesten werden beim Start gelöscht)
_RETRY_S = 60.0                  # nach fehlgeschlagener Rotation so lange nicht erneut versuchen
_MAX_DIALOGE = 5                 # höchstens so viele Fehlerdialoge je Programmlauf
_ENDE = "=== Programmende ==="
_GEMELDET = "=== Absturz gemeldet ==="
_logger = None
_pfad = None
_absturz_pfad = None
_absturz_datei = None
_ohne_konsole = False
_dialoge = set()
_tees = []
_lokal = threading.local()       # Wiedereintrittssperre: Schreiben ins Protokoll darf nie selbst wieder dorthin schreiben


def log_verzeichnis():
    from src import appdaten
    return os.path.join(appdaten.datenordner(), "logs")


def log_pfad():
    """Pfad der Protokolldatei dieser Sitzung (vor `einrichten()`: Ordner mit Platzhalter, damit „öffnen“ den Ordner zeigt)."""
    return _pfad or os.path.join(log_verzeichnis(), "fem.log")


def absturz_pfad():
    return _absturz_pfad


class _Handler(RotatingFileHandler):
    """Rotierende Datei, die nie selbst Fehler wirft oder schreibt.

    Unter Windows schlägt das Umbenennen fehl, solange eine zweite Programminstanz dieselbe Datei offen hat. Das darf
    weder das Programm beenden noch (über stderr) in eine Endlosschleife führen: Es wird ohne Rotation weiter in die
    aktuelle Datei geschrieben und die Rotation frühestens nach `_RETRY_S` Sekunden erneut versucht."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._nicht_vor = 0.0

    def shouldRollover(self, record):
        if time.time() < self._nicht_vor:
            return False
        return super().shouldRollover(record)

    def doRollover(self):
        try:
            super().doRollover()
        except Exception:
            self._nicht_vor = time.time() + _RETRY_S
            try:
                if self.stream is None:
                    self.stream = self._open()
            except Exception:
                pass

    def handleError(self, record):                       # nichts nach stderr: das würde wieder ins Protokoll laufen
        pass


class _Tee:
    """Schreibt in den ursprünglichen Strom (falls vorhanden) und zeilenweise ins Protokoll."""

    def __init__(self, original, level):
        self._orig = original
        self._level = level
        self._puffer = ""

    def write(self, text):
        if self._orig is not None:
            try:
                self._orig.write(text)
            except Exception:
                pass
        if not text:
            return 0
        if getattr(_lokal, "aktiv", False):               # Wiedereintritt (Schreiben aus dem Protokoll heraus)
            return len(text)
        _lokal.aktiv = True
        try:
            self._puffer += text
            while "\n" in self._puffer:
                zeile, self._puffer = self._puffer.split("\n", 1)
                if zeile.strip():
                    _logger.log(self._level, zeile.rstrip())
        except Exception:
            pass
        finally:
            _lokal.aktiv = False
        return len(text)

    def nur_konsole(self, text):
        """Nur in den ursprünglichen Strom (nicht ins Protokoll) – für Ausgaben, die dort schon stehen."""
        if self._orig is not None:
            try:
                self._orig.write(text)
            except Exception:
                pass

    def rest_protokollieren(self):
        """Eine unvollständige letzte Zeile (ohne Zeilenende) ins Protokoll schreiben."""
        if self._puffer.strip() and _logger is not None:
            try:
                _logger.log(self._level, self._puffer.rstrip())
            except Exception:
                pass
        self._puffer = ""

    def flush(self):
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass

    def isatty(self):
        return bool(self._orig is not None and getattr(self._orig, "isatty", lambda: False)())

    def __getattr__(self, name):                      # encoding, reconfigure, fileno … vom Original
        if self._orig is None:
            raise AttributeError(name)
        return getattr(self._orig, name)


def fehlerdialog(titel, text):
    """Fehlerdialog ohne Qt (Win32-MessageBox), damit er auch vor dem Anlegen der Anwendung funktioniert.
    Nur unter Windows; andernfalls ohne Wirkung."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, titel, 0x10)     # MB_ICONERROR
    except Exception:
        pass


def _hook(typ, wert, tb):
    text = "".join(traceback.format_exception(typ, wert, tb))
    if _logger is not None:
        _logger.error("Nicht abgefangene Ausnahme:\n" + text)
    if isinstance(sys.stderr, _Tee):
        sys.stderr.nur_konsole(text)                  # steht schon im Protokoll – dort nicht noch einmal
    else:
        sys.__excepthook__(typ, wert, tb)
    if _ohne_konsole and len(_dialoge) < _MAX_DIALOGE:
        schluessel = (typ.__name__, str(wert)[:200])
        if schluessel not in _dialoge:
            _dialoge.add(schluessel)
            letzte = [z for z in text.strip().splitlines() if z.strip()][-1]
            fehlerdialog("FEM – Fehler",
                         f"Es ist ein Fehler aufgetreten:\n\n{letzte}\n\nEinzelheiten stehen in der Protokolldatei:\n{log_pfad()}")


def _faden_hook(args):
    """Unbehandelte Ausnahme in einem Nebenfaden (Rechnung, Warmup …): wie im Hauptfaden protokollieren."""
    if args.exc_type is SystemExit:
        return
    if _logger is not None:
        name = args.thread.name if args.thread is not None else "?"
        text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        _logger.error("Nicht abgefangene Ausnahme im Faden „%s“:\n%s", name, text)


def _unraisable_hook(args):
    if _logger is not None:
        text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        _logger.warning("Nicht auslösbare Ausnahme (%s):\n%s", args.err_msg or "", text)


def _rest_schreiben():
    for t in _tees:
        t.rest_protokollieren()


def _beenden():
    """Beim normalen Programmende: Rest schreiben, Endmarke setzen, Absturzdatei schließen (leer: löschen)."""
    global _absturz_datei
    _rest_schreiben()
    if _logger is not None:
        _logger.info(_ENDE)
        for h in list(_logger.handlers):
            try:
                h.flush()
            except Exception:
                pass
    try:
        faulthandler.disable()
    except Exception:
        pass
    if _absturz_datei is not None:
        try:
            _absturz_datei.close()
            if _absturz_pfad and os.path.getsize(_absturz_pfad) == 0:
                os.remove(_absturz_pfad)
        except OSError:
            pass
        _absturz_datei = None


# ------------------------------------------------------------------------------------------ Sitzungen
_MUSTER = re.compile(r"^fem_(\d{8})_(\d{6})_p(\d+)\.log(\.\d+)?$")


def _sitzungen(verz=None):
    """Sitzungsprotokolle im Ordner (ohne Rotationsdateien), neueste zuerst: Liste (Pfad, Zeit, PID)."""
    verz = verz or log_verzeichnis()
    out = []
    for p in glob.glob(os.path.join(verz, "fem_*.log")):
        m = _MUSTER.match(os.path.basename(p))
        if not m or m.group(4):
            continue
        try:
            zeit = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
        except ValueError:
            continue
        out.append((p, zeit, int(m.group(3))))
    out.sort(key=lambda x: x[1], reverse=True)
    return out


def _zugehoerige(pfad):
    """Alle Dateien einer Sitzung: Protokoll, Rotationsdatei, Absturzdatei."""
    basis = pfad[:-len(".log")]
    return [p for p in (pfad, pfad + ".1", basis + "_absturz.txt", basis + "_absturz_gemeldet.txt") if os.path.exists(p)]


def _alte_loeschen(verz):
    """Sitzungsprotokolle über `_SITZUNGEN` hinaus (und das alte fem.log der Version vor PR9) entfernen – nie ein Fehler."""
    try:
        alle = _sitzungen(verz)
        for p, _, _ in alle[_SITZUNGEN - 1:]:               # eine Stelle für die neue Sitzung frei lassen
            for d in _zugehoerige(p):
                try:
                    os.remove(d)
                except OSError:
                    pass
        for alt in glob.glob(os.path.join(verz, "fem.log*")):
            if time.time() - os.path.getmtime(alt) > 30 * 86400:
                try:
                    os.remove(alt)
                except OSError:
                    pass
    except Exception:
        pass


def _ende_zeile_vorhanden(pfad):
    try:
        with open(pfad, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            ende = f.read().decode("utf-8", "replace")
    except OSError:
        return True                                          # nicht lesbar: nicht als Absturz melden
    return _ENDE in ende or _GEMELDET in ende


def fruehere_abstuerze(max_alter_tage=14, verz=None):
    """Frühere Sitzungen, die nicht sauber endeten und noch nicht gemeldet wurden: Liste `{pfad, zeit, grund}`, neueste
    zuerst. Grund: „Absturz“ (faulthandler-Datei nicht leer) oder „unerwartetes Ende“ (keine Endmarke, Prozess läuft nicht
    mehr). Sitzungen laufender Programminstanzen und die eigene zählen nicht."""
    out = []
    try:
        import psutil
    except ImportError:
        psutil = None
    grenze = time.time() - max_alter_tage * 86400
    for pfad, zeit, pid in _sitzungen(verz):
        if pfad == _pfad or zeit.timestamp() < grenze:
            continue
        if _ende_zeile_vorhanden(pfad) and not _absturz_nicht_leer(pfad):
            continue
        try:
            if _gemeldet(pfad):
                continue
            if psutil is not None and psutil.pid_exists(pid) and not _absturz_nicht_leer(pfad):
                continue                                      # läuft noch (zweite Instanz)
        except Exception:
            continue
        out.append({"pfad": pfad, "zeit": zeit, "grund": "Absturz" if _absturz_nicht_leer(pfad) else "unerwartetes Ende"})
    return out


def _absturz_nicht_leer(pfad):
    a = pfad[:-len(".log")] + "_absturz.txt"
    try:
        return os.path.getsize(a) > 0
    except OSError:
        return False


def _gemeldet(pfad):
    try:
        with open(pfad, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            return _GEMELDET in f.read().decode("utf-8", "replace")
    except OSError:
        return True


def absturz_gemeldet(pfad):
    """Eine frühere Sitzung als behandelt markieren (der Hinweis beim Start erscheint dafür nicht mehr)."""
    try:
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} INFO    {_GEMELDET}\n")
        a = pfad[:-len(".log")] + "_absturz.txt"
        if os.path.exists(a) and os.path.getsize(a) > 0:
            os.replace(a, a[:-len(".txt")] + "_gemeldet.txt")
    except OSError:
        pass


def einrichten():
    """Richtet Datei-Protokoll ein und leitet stdout/stderr zusätzlich dorthin. Gibt den Dateipfad zurück
    (None, wenn die Datei nicht angelegt werden konnte – das Programm läuft dann ohne Protokoll weiter)."""
    global _logger, _pfad, _ohne_konsole, _absturz_pfad, _absturz_datei
    if _logger is not None:
        return _pfad
    _ohne_konsole = sys.stderr is None or sys.stdout is None
    for strom in (sys.stdout, sys.stderr):
        try:
            if strom is not None:
                strom.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.excepthook = _hook                            # auch ohne Datei: Fehlerdialog bei pythonw
    threading.excepthook = _faden_hook
    sys.unraisablehook = _unraisable_hook
    try:
        verz = log_verzeichnis()
        os.makedirs(verz, exist_ok=True)
        _alte_loeschen(verz)
        name = f"fem_{datetime.now():%Y%m%d_%H%M%S}_p{os.getpid()}"
        pfad = os.path.join(verz, name + ".log")
        handler = _Handler(pfad, maxBytes=_MAX_BYTES, backupCount=_BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
        _logger = logging.getLogger("fem")
        _logger.setLevel(logging.INFO)
        _logger.propagate = False
        _logger.addHandler(handler)
        _pfad = pfad
    except Exception:
        _logger = None
        return None
    try:                                              # harte Abstürze: Python-Stapel aller Fäden in eine eigene Datei
        _absturz_pfad = os.path.join(verz, name + "_absturz.txt")
        _absturz_datei = open(_absturz_pfad, "w", encoding="utf-8")
        faulthandler.enable(file=_absturz_datei, all_threads=True)
    except Exception:
        _absturz_pfad = _absturz_datei = None
    sys.stdout = _Tee(sys.stdout, logging.INFO)
    sys.stderr = _Tee(sys.stderr, logging.WARNING)
    _tees.extend([sys.stdout, sys.stderr])
    atexit.register(_beenden)
    try:
        from src.version import PROGRAMM_VERSION
    except Exception:
        PROGRAMM_VERSION = "?"
    _logger.info("=== Programmstart (Programm %s, Python %s) ===", PROGRAMM_VERSION, sys.version.split()[0])
    return pfad


# ------------------------------------------------------------------------------------------ Aktionen (ST1)
def info(text):
    """Eine Zeile (INFO) ins Protokoll; ohne Protokoll (Tests, Skripte) bewusst wirkungslos."""
    if _logger is not None:
        try:
            _logger.info(text)
        except Exception:
            pass


@contextlib.contextmanager
def aktion(text, haenger_s=20.0, warn_s=2.0):
    """Eine Bedienaktion protokollieren: Zeile „text …“ vorab (ein Hänger hinterlässt so eine Spur), danach „text: x.xx s“
    (ab `warn_s` als Warnung). Dauert die Aktion länger als `haenger_s`, schreibt faulthandler den Python-Stapel in die
    Absturzdatei des Protokolls – damit ein Hänger im nächsten Fehlerbericht sichtbar ist. Fehler laufen unverändert weiter."""
    info(f"{text} …")
    t0 = time.perf_counter()
    scharf = False
    if _absturz_datei is not None and haenger_s:
        try:
            faulthandler.dump_traceback_later(haenger_s, repeat=False, file=_absturz_datei)
            scharf = True
        except Exception:
            pass
    try:
        yield
    finally:
        if scharf:
            try:
                faulthandler.cancel_dump_traceback_later()
            except Exception:
                pass
        dt = time.perf_counter() - t0
        if _logger is not None:
            try:
                (_logger.warning if dt >= warn_s else _logger.info)(f"{text}: {dt:.2f} s" + (" (langsam)" if dt >= warn_s else ""))
            except Exception:
                pass


# ------------------------------------------------------------------------------------------ Fehlerbericht
def bereinigen(text):
    """Persönliche Angaben aus Protokolltext entfernen: Benutzerordner, Benutzername, Rechnername, E-Mail-Adressen."""
    if not text:
        return text
    ersetzungen = []
    home = os.path.expanduser("~")
    for pfad, ersatz in ((home, "%USERPROFILE%"), (os.environ.get("LOCALAPPDATA"), "%LOCALAPPDATA%"),
                         (os.environ.get("APPDATA"), "%APPDATA%")):
        if pfad and len(pfad) > 3:
            ersetzungen.append((pfad, ersatz))
    ersetzungen.sort(key=lambda x: -len(x[0]))
    for pfad, ersatz in ersetzungen:
        for variante in {pfad, pfad.replace("\\", "/"), pfad.replace("/", "\\")}:
            text = re.sub(re.escape(variante), lambda m, e=ersatz: e, text, flags=re.IGNORECASE)
    for wert, ersatz in ((os.environ.get("USERNAME") or os.environ.get("USER") or "", "<Benutzer>"),
                         (os.environ.get("COMPUTERNAME") or "", "<Rechner>")):
        if len(wert) >= 3:
            text = re.sub(r"(?<![A-Za-z0-9])" + re.escape(wert) + r"(?![A-Za-z0-9])", ersatz, text, flags=re.IGNORECASE)
    return re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "<E-Mail>", text)


def _lies(pfad, grenze=3_000_000):
    """Textdatei lesen, bei großen Dateien nur das Ende."""
    with open(pfad, "rb") as f:
        f.seek(0, os.SEEK_END)
        n = f.tell()
        f.seek(max(0, n - grenze))
        text = f.read().decode("utf-8", "replace")
    return ("[… Anfang der Datei weggelassen …]\n" if n > grenze else "") + text


LIESMICH = """FEM – Fehlerbericht
Erstellt: {zeit}

Inhalt:
  systemdaten.txt   Programmversion, Betriebssystem, Python- und Paketversionen, Grafikkarte, Arbeitsspeicher,
                    Ergebnis der Startprüfung
  protokoll_*.log   Protokolle der letzten Programmläufe (Meldungen, Fehler, Rechenzeiten)
  absturz_*.txt     Python-Stapel bei einem harten Absturz (falls vorhanden)

Nicht enthalten: Projekte, CAD-Modelle, Ergebnisse. Aus den Texten wurden Benutzername, Benutzerordner, Rechnername und
E-Mail-Adressen entfernt. Dateinamen und Ordnernamen Ihrer Projekte können in den Protokollen vorkommen – bitte vor dem
Weitergeben kurz in die Dateien schauen (die ZIP-Datei lässt sich mit jedem Entpackprogramm öffnen).
"""


def fehlerbericht_schreiben(ziel, sitzungen=3, systemtext=None):
    """ZIP-Datei `ziel` mit Systemdaten und den Protokollen der letzten `sitzungen` Sitzungen (die laufende zuerst) schreiben.
    `systemtext`: Systemdaten als Text (sonst `startpruefung.systemdaten_text()`). Rückgabe: Liste der Namen im Bericht."""
    if _logger is not None:
        for h in list(_logger.handlers):
            try:
                h.flush()
            except Exception:
                pass
    if systemtext is None:
        try:
            from src import startpruefung
            systemtext = startpruefung.systemdaten_text()
        except Exception as e:                            # noqa: BLE001 – der Bericht entsteht auch ohne Systemdaten
            systemtext = f"Systemdaten nicht ermittelbar: {e}\n"
    liste = []
    if _pfad and os.path.exists(_pfad):
        liste.append((_pfad, datetime.now()))
    for p, z, _ in _sitzungen():
        if p != _pfad:
            liste.append((p, z))
    liste = liste[:max(1, int(sitzungen))]
    namen = []
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("LIESMICH.txt", LIESMICH.format(zeit=f"{datetime.now():%d.%m.%Y %H:%M}"))
        zf.writestr("systemdaten.txt", bereinigen(systemtext))
        namen += ["LIESMICH.txt", "systemdaten.txt"]
        for pfad, _ in liste:
            for d in _zugehoerige(pfad):
                if d.endswith("_absturz.txt") and os.path.getsize(d) == 0:
                    continue
                try:
                    zf.writestr(os.path.basename(d).replace("fem_", "absturz_" if "_absturz" in d else "protokoll_", 1),
                                bereinigen(_lies(d)))
                    namen.append(os.path.basename(d))
                except OSError:
                    pass
    return namen
