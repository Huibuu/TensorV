# testart: cpu
"""LZ3: Rechenkern CalculiX auf Knopfdruck einrichten (src/praezise/rechenkern_laden.py), ohne Internet: ein lokaler
HTTP-Server liefert ein Probepaket (Prüfsummen für den Test umgestellt) und – falls auf diesem Rechner vorhanden – das
echte Paket calculix_2.23_4win.zip (dann mit den echten Prüfsummen). Geprüft: Erfolg, falscher Fingerabdruck,
keine Verbindung, Rückfall auf die zweite Quelle, Abbrechen, Suche von finde_ccx im Benutzer-Datenordner, Abfrage beim
ersten Start (einmal) und beim Rechnen in Exact, Menüpunkt.
Aufruf: venv/Scripts/python.exe tests/test_rechenkern_laden.py"""
import functools
import hashlib
import http.server
import io
import os
import sys
import tempfile
import threading
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from testhelfer import ausgelassen   # noqa: E402

ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f" | {info}" if str(info) else ""), flush=True)


from src.praezise import ccx_lauf as C            # noqa: E402
from src.praezise import rechenkern_laden as RL   # noqa: E402

ECHT = dict(PAKET_BYTES=RL.PAKET_BYTES, PAKET_SHA256=RL.PAKET_SHA256, EXE_SHA256=RL.EXE_SHA256)

# ------------------------------------------------------------------------------------------------ lokaler Server
web = tempfile.mkdtemp(prefix="lz3_web_")
exe_inhalt = b"MZ Probe-Rechenkern " * 5000
puffer = io.BytesIO()
with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr(RL.EXE_IM_PAKET, exe_inhalt)
    z.writestr("calculix_2.23_4win/README_Install", b"Probe")
probe = puffer.getvalue()
with open(os.path.join(web, "probe.zip"), "wb") as f:
    f.write(probe)
with open(os.path.join(web, "kaputt.zip"), "wb") as f:
    f.write(probe[:-10] + b"0123456789")
PROBE = dict(PAKET_BYTES=len(probe), PAKET_SHA256=hashlib.sha256(probe).hexdigest(),
             EXE_SHA256=hashlib.sha256(exe_inhalt).hexdigest())
echt_zip = r"<Referenzordner>\original\offiziell_win\calculix_2.23_4win.zip"
if os.path.isfile(echt_zip):
    try:
        os.link(echt_zip, os.path.join(web, "echt.zip"))
    except OSError:
        import shutil
        shutil.copyfile(echt_zip, os.path.join(web, "echt.zip"))


class Stumm(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Stumm, directory=web))
threading.Thread(target=server.serve_forever, daemon=True).start()
BASIS = f"http://127.0.0.1:{server.server_address[1]}/"
TOT = "http://127.0.0.1:9/gibt_es_nicht.zip"            # Port 9: keine Verbindung


def setze(werte):
    for k, v in werte.items():
        setattr(RL, k, v)


def neues_ziel():
    return os.path.join(tempfile.mkdtemp(prefix="lz3_ziel_"), "rechenkern", "bin")


# ------------------------------------------------------------------------------------------------ Kern ohne Oberfläche
check("Prüfsummen und Quellen wie in Doku 50 § 2.2b (offizielles Paket, https vor http)",
      RL.PAKET_SHA256.startswith("87fc4e17") and RL.EXE_SHA256.startswith("e18360eb") and RL.QUELLEN[0].startswith("https://www.dhondt.de/")
      and RL.QUELLEN[1].startswith("http://www.dhondt.de/") and len(RL.QUELLEN) == 2)
setze(PROBE)
ziel = neues_ziel()
stufen = []
pfad = RL.einrichten(ziel, [BASIS + "probe.zip"], fortschritt=lambda g, n: stufen.append((g, n)))
check("Erfolg: ccx_static.exe liegt im Ziel, Inhalt = Datei aus dem Paket, Fortschritt gemeldet",
      os.path.basename(pfad) == "ccx_static.exe" and open(pfad, "rb").read() == exe_inhalt and stufen and stufen[-1][0] == len(probe))
check("Erfolg: HERKUNFT.txt mit Lizenz und Quelltext-Adresse", "General Public License Version 2" in open(
    os.path.join(ziel, "HERKUNFT.txt"), encoding="utf-8").read())

ziel = neues_ziel()
try:
    RL.einrichten(ziel, [BASIS + "kaputt.zip"])
    check("Falscher Fingerabdruck wird abgelehnt", False)
except RL.LadeFehler as e:
    check("Falscher Fingerabdruck wird abgelehnt, nichts abgelegt", "Fingerabdruck" in str(e)
          and not os.path.exists(os.path.join(ziel, "ccx_static.exe")), str(e)[:80])

ziel = neues_ziel()
try:
    RL.einrichten(ziel, [TOT])
    check("Keine Verbindung → verständliche Meldung", False)
except RL.LadeFehler as e:
    check("Keine Verbindung → verständliche Meldung mit Abhilfe", "keine Verbindung" in str(e) and "Abhilfe" in str(e)
          and not os.path.exists(os.path.join(ziel, "ccx_static.exe")), str(e)[:80])

ziel = neues_ziel()
pfad = RL.einrichten(ziel, [TOT, BASIS + "probe.zip"])
check("Erste Quelle nicht erreichbar → zweite Quelle (wie https → http)", os.path.isfile(pfad))

ziel = neues_ziel()
try:
    RL.einrichten(ziel, [BASIS + "probe.zip"], abbrechen=lambda: True)
    check("Abbrechen", False)
except RL.Abgebrochen:
    check("Abbrechen: nichts abgelegt", not os.path.exists(os.path.join(ziel, "ccx_static.exe")))

# finde_ccx sucht im Benutzer-Datenordner (Programmordner ohne Rechenkern simuliert)
alt_root, alt_env = C.ROOT, {k: os.environ.get(k) for k in ("LOCALAPPDATA", "FEM_CCX", "PATH")}
leer = tempfile.mkdtemp(prefix="lz3_root_")
lokal = tempfile.mkdtemp(prefix="lz3_lokal_")
C.ROOT = leer
os.environ["LOCALAPPDATA"] = lokal
os.environ.pop("FEM_CCX", None)
os.environ["PATH"] = os.path.dirname(sys.executable)
try:
    check("ohne Rechenkern: fehlt() = True", RL.fehlt())
    check("Ziel im Benutzer-Datenordner", RL.ziel_ordner() == os.path.join(lokal, "TensorV", "rechenkern", "bin"))
    pfad = RL.einrichten(None, [BASIS + "probe.zip"])
    check("finde_ccx findet den eingerichteten Rechenkern", C.finde_ccx() == pfad and not RL.fehlt(), C.finde_ccx())
    check("Löser für den eingerichteten Rechenkern: PaStiX (ccx_static)", C.loeser_fuer("AUTO") == "PASTIX")
    os.remove(pfad)

    # -------------------------------------------------------------------------------------------- Oberfläche
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
    app = QApplication.instance() or QApplication(sys.argv)
    gesehen = []

    runde = [0]

    def antworte(knopf, dauer=40):
        """Klickt in jeder Frage (QMessageBox) den Knopf mit diesem Text, Hinweisfenster mit OK; merkt sich die Texte."""
        rest = [dauer]
        runde[0] += 1
        meine = runde[0]                  # RR2: ein neuer Aufruf beendet ältere Klicker (sonst drückte „Später“ eine spätere Frage weg)

        def f():
            if meine != runde[0]:
                return
            w = QApplication.activeModalWidget()
            if isinstance(w, QMessageBox):
                gesehen.append(w.text())
                kn = [b for b in w.buttons() if b.text() == knopf] or [w.buttons()[0]]
                kn[0].click()
            rest[0] -= 1
            if rest[0] > 0:
                QTimer.singleShot(150, f)
        QTimer.singleShot(150, f)

    fenster = QWidget()
    check("ohne Bildschirm wird nie gefragt", RL.anbieten(fenster) is False and RL.beim_start_anbieten(fenster) is False)
    st = QSettings(os.path.join(tempfile.mkdtemp(prefix="lz3_"), "e.ini"), QSettings.IniFormat)
    gesehen.clear()
    antworte("Später", 15)
    r1 = RL.beim_start_anbieten(fenster, st, nachfragen=True)
    frage = gesehen[0] if gesehen else ""
    check("Erster Start: Frage erscheint, „Später“ → nicht eingerichtet", r1 is False and "Exact" in frage and "Rapid" in frage
          and "dhondt.de" in frage, frage[:80])
    n = len(gesehen)
    r2 = RL.beim_start_anbieten(fenster, st, nachfragen=True)
    check("Nächster Start: nicht erneut gefragt", r2 is False and len(gesehen) == n)
    gesehen.clear()
    antworte("Jetzt einrichten", 60)
    r3 = RL.anbieten(fenster, grund="Der Rechenkern CalculiX ist noch nicht eingerichtet.", nachfragen=True,
                     quellen=[BASIS + "probe.zip"])
    check("Beim Rechnen: Frage erneut, „Jetzt einrichten“ → eingerichtet, Erfolgsmeldung",
          r3 is True and not RL.fehlt() and any("eingerichtet" in t for t in gesehen[1:]), [t[:40] for t in gesehen])
    os.remove(C.finde_ccx())
    gesehen.clear()
    antworte("Jetzt einrichten", 60)
    r4 = RL.anbieten(fenster, nachfragen=True, quellen=[TOT])
    check("Ohne Internet: Fehlermeldung statt Absturz, Rechenkern fehlt weiter",
          r4 is False and RL.fehlt() and any("keine Verbindung" in t for t in gesehen), [t[:40] for t in gesehen])
finally:
    C.ROOT = alt_root
    for k, v in alt_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    setze(ECHT)

# ------------------------------------------------------------------------------------------------ Einbindung im Programm
quelle_main = open(os.path.join(ROOT, "src", "main.py"), encoding="utf-8").read()
i_h, i_r, i_s = (quelle_main.find(t) for t in ("haftung.beim_start_pruefen(window)", "rechenkern_laden.beim_start_anbieten(window)",
                                                 "installiere(window)"))
check("Programmstart: Rechenkern-Frage nach dem Haftungsausschluss, vor der Startprüfung", 0 < i_h < i_r < i_s, (i_h, i_r, i_s))
check("Menü Hilfe → „Rechenkern einrichten …“", "\"Rechenkern einrichten …\", self._rechenkern_einrichten" in quelle_main)
quelle_pr = open(os.path.join(ROOT, "src", "fenster", "praezise.py"), encoding="utf-8").read()
check("Rechnen in Exact ohne Rechenkern bietet das Einrichten an",
      "RL.anbieten(self, grund=" in quelle_pr.split("def _praezise_vorbereiten", 1)[1].split("\n    def ", 1)[0])
try:
    C.ROOT = tempfile.mkdtemp(prefix="lz3_root_")
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="lz3_lokal_")
    os.environ.pop("FEM_CCX", None)
    os.environ["PATH"] = os.path.dirname(sys.executable)
    try:
        C.finde_ccx()
        text = ""
    except C.RechenkernFehlt as e:
        text = str(e)
    check("Meldung „Rechenkern nicht gefunden“ nennt Hilfe → „Rechenkern einrichten …“", "Rechenkern einrichten" in text, text[:120])
finally:
    C.ROOT = alt_root
    for k, v in alt_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

# ------------------------------------------------------------------------------------------------ echtes Paket (lokal)
if os.path.isfile(os.path.join(web, "echt.zip")):
    ziel = neues_ziel()
    pfad = RL.einrichten(ziel, [BASIS + "echt.zip"])
    h = hashlib.sha256(open(pfad, "rb").read()).hexdigest()
    check("Echtes Paket 2.23 (lokale Kopie): ccx_static.exe entpackt, Fingerabdruck wie Doku 50 § 2.2b", h == RL.EXE_SHA256, h[:16])
else:
    ausgelassen("Echtes Paket 2.23", "lokale Kopie calculix_2.23_4win.zip nicht vorhanden", pflicht=False)

server.shutdown()
print("ALLES PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
