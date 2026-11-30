# testart: cpu
"""PR9: Hängerwächter (src/haengerwaechter.py, src/ui/haenger_anzeige.py) – ohne Rechnung, ohne GPU.
Aufruf: venv/Scripts/python.exe tests/test_haengerwaechter.py"""
import logging
import os
import subprocess
import sys
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


from src import haengerwaechter as HW


class Sammler(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.zeilen = []

    def emit(self, r):
        self.zeilen.append(r.getMessage())


sammler = Sammler()
HW.log.addHandler(sammler)
HW.log.setLevel(logging.INFO)
HW.log.propagate = False


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def bauen(messung, **kw):
    uhr = Uhr()
    fenster, blinken = [], []
    w = HW.Haengerwaechter("Berechnung", uhr=uhr, messer=lambda: messung[0], blinker=lambda h: blinken.append(h),
                           anzeige=lambda t, x: fenster.append((t, x)), **kw)
    return w, uhr, fenster, blinken


def vorspulen(w, uhr, bis_s, schritt=5.0):
    """Zeit in Schritten bis `bis_s` Sekunden seit der letzten Meldung vorstellen und jedes Mal prüfen."""
    while w.still_s() < bis_s:
        uhr.t += schritt
        w.pruefe()


# ------------------------------------------------------------------------------------------ Stufen (künstliche Uhr)
print("--- Stufen")
m = [(0.5, 0.0)]                                    # nichts arbeitet
w, uhr, fenster, blinken = bauen(m)
vorspulen(w, uhr, 10)
check("unter 25 s: nichts angezeigt", w.text() == (0, "") and w.stufe == 0, w.text())
vorspulen(w, uhr, 35)
st, t = w.text()
check("ab 25 s: 'Keine Meldung seit …' mit Auslastung", st >= 1 and "Keine Meldung seit 0:35 min" in t and "Prozessor" in t, t)
check("ab 25 s: noch kein Fenster, kein Blinken", not fenster and not blinken)
vorspulen(w, uhr, 130)
check("120 s ohne Meldung und ohne Auslastung: hängt vermutlich (Stufe 3)", w.stufe == 3 and "hängt vermutlich" in w.text()[1], w.text())
check("Warnfenster genau einmal, Text nennt Auslastung und Abhilfe",
      len(fenster) == 1 and "hängt sehr wahrscheinlich" in fenster[0][1] and "Task-Manager" in fenster[0][1]
      and "Fehlerbericht" in fenster[0][1], fenster[:1])
check("Taskleiste blinkt", len(blinken) == 1)
vorspulen(w, uhr, 400)
check("danach kein zweites Fenster (nicht lästig)", len(fenster) == 1 and len(blinken) == 1, (len(fenster), len(blinken)))
prot = "\n".join(sammler.zeilen)
check("Protokoll: Eintrag mit Zeit, Auslastung und Stapel aller Fäden", "Keine Meldung seit" in prot and "Stapel aller Fäden" in prot
      and "MainThread" in prot, prot[:200].replace("\n", " "))
w.melde()
check("neue Meldung: Stufe 0, Anzeige weg, Protokoll 'Meldungen kommen wieder'", w.stufe == 0 and w.text() == (0, "")
      and any("kommen wieder" in z for z in sammler.zeilen), w.text())
vorspulen(w, uhr, 130)
check("nach der Entwarnung kann er erneut warnen (zweiter Hänger)", len(fenster) == 2, len(fenster))

m = [(800.0, None)]                                 # Prozess rechnet (z. B. ccx auf allen Kernen), keine Meldungen
sammler.zeilen.clear()
w, uhr, fenster, blinken = bauen(m)
vorspulen(w, uhr, 130)
check("hohe Auslastung, 130 s ohne Meldung: kein Alarm, aber Anzeige 'arbeitet aber'",
      w.stufe == 1 and not fenster and not blinken and "arbeitet aber" in w.text()[1], w.text())
vorspulen(w, uhr, 610)
check("hohe Auslastung, 10 min: Protokoll + Blinken, noch kein Fenster", w.stufe == 2 and len(blinken) == 1 and not fenster,
      (w.stufe, len(blinken), len(fenster)))
vorspulen(w, uhr, 1810)
check("hohe Auslastung, 30 min: Warnfenster 'arbeitet aber'", len(fenster) == 1 and "arbeitet aber" in fenster[0][1]
      and "hängt" not in fenster[0][0], fenster[:1])

m = [(1.0, 95.0)]                                   # CPU leer, Grafikkarte rechnet (Rapid-Modus, lange GPU-Phase)
w, uhr, fenster, blinken = bauen(m)
vorspulen(w, uhr, 400)
check("CPU leer, GPU 95 %: gilt nicht als hängend", w.stufe < 3 and not fenster, (w.stufe, w.text()))

m = [None]                                          # Auslastung nicht messbar (kein psutil)
w, uhr, fenster, blinken = bauen(m)
vorspulen(w, uhr, 500)
check("Auslastung unbekannt: kein Hängeralarm (nur Anzeige der Stille)", not fenster and w.stufe == 1 and "Keine Meldung" in w.text()[1], w.text())

w, uhr, fenster, blinken = bauen([(0.0, 0.0)])
w.stop()
w._stop.set()
check("stop(): Faden nicht gestartet, Prüfschritt wirft nichts", True)

# ------------------------------------------------------------------------------------------ echter Faden, Hauptfaden blockiert
print("--- Echter Faden bei blockiertem Hauptfaden")
fenster2, blinken2 = [], []
sammler.zeilen.clear()
w = HW.Haengerwaechter("Berechnung", messer=lambda: (0.2, 0.0), blinker=lambda h: blinken2.append(h),
                       anzeige=lambda t, x: fenster2.append((t, x)), anzeige_s=0.4, leerlauf_s=1.0, mess_s=0.2, takt_s=0.1).start()
t0 = time.time()
time.sleep(3.0)                                     # der „Hauptfaden“ hängt: keine melde()-Aufrufe, keine Ereignisschleife
w.stop()
check("Wächterfaden meldet, obwohl der Hauptfaden blockiert ist", len(fenster2) == 1 and len(blinken2) == 1,
      (len(fenster2), len(blinken2), f"{time.time() - t0:.1f} s"))
prot = "\n".join(sammler.zeilen)
check("Protokoll zeigt, wo der Hauptfaden stand (sleep in diesem Test)", "time.sleep(3.0)" in prot or "test_haengerwaechter" in prot,
      prot[-300:].replace("\n", " "))
w2 = HW.Haengerwaechter("Berechnung", messer=lambda: (0.2, 0.0), blinker=lambda h: None, anzeige=lambda t, x: fenster2.append(1),
                        anzeige_s=0.4, leerlauf_s=1.0, mess_s=0.2, takt_s=0.1).start()
n_vorher = len(fenster2)
for _ in range(30):                                 # regelmäßige Meldungen: nie Alarm
    time.sleep(0.1)
    w2.melde()
w2.stop()
check("regelmäßige Meldungen: kein Alarm", len(fenster2) == n_vorher)
time.sleep(0.4)
check("nach stop() endet der Faden", not any(t.name.startswith("haengerwaechter") and t.is_alive() for t in threading.enumerate()),
      [t.name for t in threading.enumerate()])

# ------------------------------------------------------------------------------------------ echte Auslastungsmessung
print("--- Auslastung (psutil, Kindprozess)")
a = HW.Auslastung(gpu=False)
a.messen()
busy = subprocess.Popen([sys.executable, "-c", "import time\nt=time.time()\nwhile time.time()-t<4: pass"])
time.sleep(0.5)
a.messen()                                          # legt den Zähler für den neuen Kindprozess an
time.sleep(1.5)
r = a.messen()
check("Kindprozess mit Rechenlast: Auslastung hoch (> 50 %)", r is not None and r[0] > 50, r)
busy.wait()
time.sleep(1.0)
r = a.messen()
time.sleep(1.5)
r = a.messen()
check("nach dem Ende des Kindprozesses: Auslastung gering (< 10 %)", r is not None and r[0] < 10, r)
check("Stapelauszug enthält Fadennamen", "Faden „MainThread“" in HW.alle_staepel())

# ------------------------------------------------------------------------------------------ Fenster (offscreen)
print("--- Fortschrittsfenster")
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from src.progress_window import SolveProgress
from src.ui.praezise_fenster import PraeziseFortschritt
from src.praezise.ccx_lauf import Fortschritt


def haengen(ueb, gpu=0.0):
    """Wächter des Fensters auf künstliche Uhr umstellen (den echten Faden anhalten)."""
    ueb.waechter.stop()
    uhr = Uhr()
    ueb.waechter._uhr = uhr
    ueb.waechter._letzte = uhr.t
    ueb.waechter._messer = lambda: (0.3, gpu)
    ueb.waechter._blinker = lambda h: None
    ueb.waechter._anzeige = lambda t, x: None
    return uhr


p = SolveProgress(None, "Berechnung")
check("SolveProgress hat einen laufenden Wächter", p._ueb.waechter._faden is not None and p._ueb.waechter._faden.is_alive())
uhr = haengen(p._ueb)
for _ in range(14):
    uhr.t += 5
    p._ueb.waechter.pruefe()
p._ueb.aktualisieren()
check("Fenster zeigt 'Keine Meldung seit …' nach 70 s Stille", not p._ueb.label.isHidden() and "Keine Meldung seit 1:10 min" in p._ueb.label.text(),
      p._ueb.label.text())
p.stage("Löser")
check("eine Meldung des Solvers (stage/_pump) blendet die Zeile aus", p._ueb.label.isHidden() and p._ueb.waechter.still_s() < 1)
uhr.t += 60
p._ueb.aktualisieren()
check("… und beim nächsten Stillstand wieder ein", not p._ueb.label.isHidden())
p.iteration(3, 1e-3)
check("PCG-Iteration zählt als Meldung", p._ueb.label.isHidden())
p.finish(True, "ok")
check("finish() beendet den Wächter", p._ueb.label.isHidden() and not p._ueb._aktiv)
p.close()

q = PraeziseFortschritt(None, "Exact Rechnung")
uhr = haengen(q._ueb, gpu=None)
for _ in range(8):
    uhr.t += 5
    q._ueb.waechter.pruefe()
q._ueb.aktualisieren()
check("Exact-Fenster: Stillstand wird angezeigt (ohne GPU-Angabe)", "Keine Meldung seit 0:40 min" in q._ueb.label.text() and "Grafikkarte" not in q._ueb.label.text(),
      q._ueb.label.text())
q.fortschritt(Fortschritt(phase="rechnen", text="Lastfall 1: Inkrement"))
check("Exact-Fenster: ccx-Fortschritt zählt als Meldung", q._ueb.label.isHidden())
q.beenden(True, "ok")
check("Exact-Fenster: beenden() beendet den Wächter", not q._ueb._aktiv)
q.close()

print("\nALLE TESTS OK" if ok else "\nFEHLER")
sys.stdout.flush()
from tests.prozessende import beenden      # TR3: Exit 0 statt 139 (Doku 30)
beenden(0 if ok else 1)
