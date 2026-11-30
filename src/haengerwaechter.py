"""Hängerwächter (PR9, Doku 40 „Hängerwächter“): fällt auf, wenn eine Rechnung keine Meldung mehr schickt und nichts mehr arbeitet.

Problem: Der Rapid-Modus rechnet im Hauptfaden der Oberfläche und meldet sich über das Fortschrittsfenster (`SolveProgress._pump`);
bleibt ein Aufruf hängen, steht auch die Oberfläche – ein Zeitgeber im Fenster würde nie feuern. Der Wächter läuft deshalb in
einem **eigenen Faden** (ohne Qt) und braucht nur das Signal „es gibt eine Meldung“ (`melde()`), das die Fortschrittsfenster bei
jeder Meldung geben (Exact-Modus: jede ccx-Zeile mit Fortschritt).

Stufen (Zeit seit der letzten Meldung; Auslastung = Prozess und Kindprozesse (ccx, Gmsh) in % eines Kerns, GPU in % aus `nvidia-smi`):
  0  normal (weniger als `ANZEIGE_S`)
  1  „Keine Meldung seit …“ im Fenster (ab `ANZEIGE_S`), mit Auslastung
  2  Auslastung hoch, aber lange ohne Meldung (`BELEGT_HINWEIS_S`): Eintrag im Protokoll mit Stapel aller Fäden, Taskleiste blinkt
  3  nichts arbeitet (Auslastung unter `LEERLAUF_PCT`, mehrere Messungen) seit `LEERLAUF_S`: **hängt vermutlich** – Protokoll mit
     Stapel, Taskleiste blinkt, Warnfenster (Win32, unabhängig vom blockierten Hauptfaden)
  Bei hoher Auslastung ohne jede Meldung erscheint das Warnfenster erst nach `BELEGT_DIALOG_S` (lange Phase wie ein großes
  Netz oder die Matrix eines Kontaktfalls ist möglich).
Kommt wieder eine Meldung, steht das im Protokoll und die Stufe fällt auf 0."""
import logging
import os
import sys
import threading
import time
import traceback

ANZEIGE_S = 25.0
LEERLAUF_S = 120.0
LEERLAUF_PCT = 5.0
MESSUNGEN_LEERLAUF = 3          # so viele aufeinanderfolgende Messungen (alle `MESS_INTERVALL_S`) müssen leer sein
MESS_INTERVALL_S = 5.0
BELEGT_HINWEIS_S = 600.0
BELEGT_DIALOG_S = 1800.0
HOCH_ANTEIL_PCT = 50.0          # EF1 (N162): „hohe Auslastung“ erst, wenn das Programm so viel aller logischen Kerne belegt


def kerne_anzahl():
    """Zahl der logischen Prozessoren (wie im Task-Manager); mindestens 1."""
    try:
        import psutil
        return max(int(psutil.cpu_count(logical=True) or 1), 1)
    except Exception:                                            # noqa: BLE001
        return max(int(os.cpu_count() or 1), 1)


def anteil_alle_kerne(cpu_pct, kerne=None):
    """EF1 (N162): psutil zählt „Kerne × 100 %“ (135 % = 1,35 Kerne). Der Task-Manager zeigt den Anteil an allen logischen
    Kernen (16 Kerne: 135 % → 8,4 %). Beides ist dasselbe, die Anzeige nennt jetzt den Anteil wie der Task-Manager."""
    return float(cpu_pct) / max(int(kerne or kerne_anzahl()), 1)


def prozessor_text(cpu_pct, kerne=None):
    """„Prozessor 8 % aller Kerne (1,4 Kerne)“."""
    k = max(int(kerne or kerne_anzahl()), 1)
    return f"Prozessor {anteil_alle_kerne(cpu_pct, k):.0f} % aller Kerne ({cpu_pct / 100.0:.1f} von {k} Kernen)".replace(".", ",")

log = logging.getLogger("fem")


def zeit_text(s):
    s = int(max(0, s))
    return f"{s // 60}:{s % 60:02d} min"


# ------------------------------------------------------------------------------------------ Messungen / Anzeige
class Auslastung:
    """Misst die Auslastung von Prozess + Kindprozessen (psutil) und der GPU (nvidia-smi, nur wenn `gpu`)."""

    def __init__(self, gpu=False):
        self.gpu = gpu
        self._procs = {}

    def messen(self):
        """(cpu_pct, gpu_pct oder None) – None, solange die Zähler erst angelegt werden (erste Messung je Prozess)."""
        try:
            import psutil
            ich = psutil.Process()
            alle = [ich] + ich.children(recursive=True)
        except Exception:                                        # noqa: BLE001 – ohne psutil keine Auslastung
            return None
        summe, neu = 0.0, False
        for p in alle:
            q = self._procs.get(p.pid)
            if q is None:
                self._procs[p.pid] = p
                p.cpu_percent(None)
                neu = True
                continue
            try:
                summe += q.cpu_percent(None)
            except Exception:                                    # noqa: BLE001
                pass
        for pid in set(self._procs) - {p.pid for p in alle}:
            self._procs.pop(pid, None)
        if neu and summe == 0.0:
            return None
        return summe, (self._gpu() if self.gpu else None)

    @staticmethod
    def _gpu():
        try:
            import shutil
            import subprocess
            exe = shutil.which("nvidia-smi")
            if not exe:
                return None
            r = subprocess.run([exe, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True,
                               text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return float(r.stdout.strip().splitlines()[0]) if r.returncode == 0 and r.stdout.strip() else None
        except Exception:                                        # noqa: BLE001
            return None


def alle_staepel():
    """Python-Stapel aller Fäden als Text (für das Protokoll)."""
    namen = {t.ident: t.name for t in threading.enumerate()}
    teile = []
    for ident, frame in sys._current_frames().items():
        teile.append(f"--- Faden „{namen.get(ident, '?')}“ ({ident}){' [Wächter]' if ident == threading.get_ident() else ''}\n"
                     + "".join(traceback.format_stack(frame)))
    return "\n".join(teile)


def _win32_aktiv():
    return sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") != "offscreen" and not os.environ.get("FEM_KEIN_DIALOG")


def taskleiste_blinken(hwnd):
    """Taskleistenknopf des Fensters blinken lassen (läuft aus jedem Faden, braucht keine Nachrichtenschleife)."""
    if not hwnd or not _win32_aktiv():
        return
    try:
        import ctypes
        from ctypes import wintypes

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)      # FLASHW_ALL | FLASHW_TIMERNOFG
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:                                            # noqa: BLE001
        pass


def warnfenster(titel, text):
    """Warnfenster über Win32 (eigene Nachrichtenschleife im aufrufenden Faden – auch bei blockiertem Hauptfaden sichtbar).
    Blockiert den aufrufenden Faden bis „OK“. Ohne Windows/ohne Bildschirm ohne Wirkung."""
    if not _win32_aktiv():
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, titel, 0x30 | 0x40000)       # MB_ICONWARNING | MB_TOPMOST
    except Exception:                                            # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------ Wächter
class Haengerwaechter:
    """Siehe Modulkopf. `melde()` bei jeder Meldung der Rechnung; `start()`/`stop()` um die Rechnung.
    Austauschbar (Tests): `uhr`, `messer` (liefert (cpu, gpu) oder None), `blinker(hwnd)`, `anzeige(titel, text)`."""

    def __init__(self, name="Rechnung", gpu=False, hwnd=None, uhr=time.monotonic, messer=None, blinker=None, anzeige=None,
                 anzeige_s=None, leerlauf_s=None, belegt_hinweis_s=None, belegt_dialog_s=None, takt_s=1.0, mess_s=None):
        self.name = name
        self.hwnd = hwnd
        self._uhr = uhr
        self._messer = messer or Auslastung(gpu).messen
        self._blinker = blinker or taskleiste_blinken
        self._anzeige = anzeige or warnfenster
        self.anzeige_s = ANZEIGE_S if anzeige_s is None else anzeige_s
        self.leerlauf_s = LEERLAUF_S if leerlauf_s is None else leerlauf_s
        self.belegt_hinweis_s = BELEGT_HINWEIS_S if belegt_hinweis_s is None else belegt_hinweis_s
        self.belegt_dialog_s = BELEGT_DIALOG_S if belegt_dialog_s is None else belegt_dialog_s
        self._takt = takt_s
        self.mess_s = MESS_INTERVALL_S if mess_s is None else mess_s
        self._letzte = uhr()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._faden = None
        self._gemessen = []                  # letzte Messungen [(zeit, cpu, gpu)]
        self._gemeldet = set()               # Stufen, deren Meldung (Protokoll/Blinken/Fenster) schon erfolgt ist
        self.stufe = 0
        self.letzte_messung = None

    # ------------------------------------------------------------------ Steuerung
    def start(self):
        self._letzte = self._uhr()
        self._stop.clear()
        self._faden = threading.Thread(target=self._lauf, name=f"haengerwaechter-{self.name}", daemon=True)
        self._faden.start()
        return self

    def stop(self):
        self._stop.set()

    def melde(self):
        """Die Rechnung hat sich gemeldet (Fortschritt, Iteration, Phase)."""
        jetzt = self._uhr()
        if self.stufe >= 2:
            log.info("%s: Meldungen kommen wieder, nach %s Stillstand.", self.name, zeit_text(jetzt - self._letzte))
        self._letzte = jetzt
        if self.stufe or self._gemeldet or self._gemessen:
            with self._lock:
                self.stufe = 0
                self._gemeldet.clear()
                self._gemessen.clear()

    def still_s(self):
        return self._uhr() - self._letzte

    # ------------------------------------------------------------------ Auswertung
    def text(self):
        """Zeile für das Fortschrittsfenster; leer, solange alles normal ist. (stufe, text)"""
        still = self.still_s()
        if still < self.anzeige_s:
            return 0, ""
        t = f"Keine Meldung seit {zeit_text(still)}"
        m = self.letzte_messung
        if m is not None:
            t += f" · {prozessor_text(m[0])}" + (f", Grafikkarte {m[1]:.0f} %" if m[1] is not None else "")
        if self.stufe >= 3:
            t += " – die Rechnung hängt vermutlich"
        elif m is not None and m[0] >= LEERLAUF_PCT:
            hoch = anteil_alle_kerne(m[0]) >= HOCH_ANTEIL_PCT or (m[1] is not None and m[1] >= HOCH_ANTEIL_PCT)
            t += " – das Programm arbeitet aber" + (" (hohe Auslastung)" if hoch else "")
        return max(self.stufe, 1), t

    def _lauf(self):
        while not self._stop.wait(self._takt):
            try:
                self.pruefe()
            except Exception as e:                               # noqa: BLE001 – der Wächter darf nie stören
                try:
                    log.warning("Hängerwächter: %s", e)
                except Exception:
                    pass

    def pruefe(self):
        """Ein Prüfschritt (vom Faden im Takt aufgerufen; direkt aufrufbar, Tests)."""
        jetzt = self._uhr()
        still = jetzt - self._letzte
        if still < self.anzeige_s - self.mess_s * 2:
            return
        if not self._gemessen or jetzt - self._gemessen[-1][0] >= self.mess_s:
            m = self._messer()
            if m is not None:
                self.letzte_messung = m
                self._gemessen.append((jetzt, m[0], m[1]))
                del self._gemessen[:-6]
        if still < self.anzeige_s:
            return
        self.stufe = max(self.stufe, 1)
        leer = (len(self._gemessen) >= MESSUNGEN_LEERLAUF
                and all(c < LEERLAUF_PCT and (g is None or g < LEERLAUF_PCT) for _, c, g in self._gemessen[-MESSUNGEN_LEERLAUF:]))
        if leer and still >= self.leerlauf_s:
            self._stufe(3, still, "Die Rechnung hängt vermutlich: keine Meldung und keine Auslastung.", dialog=True)
        elif not leer and still >= self.belegt_dialog_s:
            self._stufe(2, still, "Sehr lange ohne Meldung, das Programm arbeitet aber.", dialog=True)
        elif not leer and still >= self.belegt_hinweis_s:
            self._stufe(2, still, "Lange ohne Meldung, das Programm arbeitet aber.", dialog=False)

    def _stufe(self, stufe, still, kurz, dialog):
        schluessel = (stufe, dialog)
        if schluessel in self._gemeldet:
            return
        self._gemeldet.add(schluessel)
        self.stufe = max(self.stufe, stufe)
        m = self.letzte_messung
        last = (prozessor_text(m[0]) + (f", Grafikkarte {m[1]:.0f} %" if m[1] is not None else "")) if m else "unbekannt"
        log.warning("%s: Keine Meldung seit %s (Auslastung: %s). %s Stapel aller Fäden:\n%s",
                    self.name, zeit_text(still), last, kurz, alle_staepel())
        try:
            self._blinker(self.hwnd)
        except Exception:                                        # noqa: BLE001
            pass
        if dialog:
            hilfe = ("Was jetzt:\n"
                     "• Noch ein paar Minuten warten und prüfen, ob sich das Fortschrittsfenster bewegt.\n"
                     "• Reagiert nichts mehr: Programm im Task-Manager beenden und neu starten. Das Projekt wird beim Start aus der "
                     "automatischen Sicherung (höchstens 3 Minuten alt) angeboten.\n"
                     "• Nach dem Neustart: Hilfe → Fehlerbericht speichern und die ZIP-Datei weitergeben. Im Protokoll steht, "
                     "wo das Programm stand.")
            if stufe == 3:
                text = (f"„{self.name}“ hat seit {zeit_text(still)} keine Meldung gesendet, und weder Prozessor noch Grafikkarte "
                        f"arbeiten ({last}). Die Rechnung hängt sehr wahrscheinlich.\n\n{hilfe}")
            else:
                text = (f"„{self.name}“ hat seit {zeit_text(still)} keine Meldung gesendet, das Programm arbeitet aber ({last}). "
                        f"Vermutlich eine sehr lange Phase.\n\n{hilfe}")
            try:
                self._anzeige("FEM – Rechnung reagiert nicht" if stufe == 3 else "FEM – Rechnung ohne Meldung", text)
            except Exception:                                    # noqa: BLE001
                pass
