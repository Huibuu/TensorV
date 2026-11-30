# testart: gpu
r"""
BR1 (Runde W R1/R2/W1–W3/U3/U5/TM6 Nr. 2): Validierungsstand im Bericht = letzte VOLLE Suite ohne Branch/Commit,
Seitenplanung des Berichts (Hauptkapitel nur bei < ⅓ Seite Rest auf neuer Seite), Werkstoffe (α, ν, Hinweis), Lager-Eigenschaftsfeld
ohne leere Beschriftungen, deutsche Texte („Bereit“, „Voxelnetz“), Wärmequelle ohne Abfuhr: Rapid meldet wie Exact.

Aufruf: venv\Scripts\python.exe tests\test_br1.py     (offscreen; ca. 1 min, Rechenkern nur kurz)
"""
import json
import os
import shutil
import sys
import tempfile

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


print("== R1 Validierungsstand", flush=True)
from src.postprocessing import bericht as B                                                  # noqa: E402
v = B._validierungsstand()
voll = None
with open(os.path.join(ROOT, "validation", "history.jsonl"), encoding="utf-8") as f:
    for z in f:
        r = json.loads(z)
        if r.get("n_all", 0) >= B._VOLLE_SUITE_MIN:
            voll = r
check("letzte volle Suite gefunden (history.jsonl)", voll is not None and v.get("verfuegbar"))
check("Zahlen = letzte volle Suite (nicht der letzte Teillauf)",
      v["n_all"] == voll["n_all"] and v["n_ok"] == voll["n_ok"] and v["faelle"] == len(voll["cases"]), f"{v['n_ok']}/{v['n_all']}, {v['faelle']} Fälle")
check("Programmversion ohne Commit/Branch-Zusatz", "(" not in v["version"] and "lokal" not in v["version"], v["version"])
_orig = B.os.path.join
B._ROOT_ALT = B._ROOT
B._ROOT = tempfile.mkdtemp(prefix="br1_")
check("keine history.jsonl → nicht verfügbar", B._validierungsstand() == {"verfuegbar": False})
os.makedirs(os.path.join(B._ROOT, "validation"))
with open(os.path.join(B._ROOT, "validation", "history.jsonl"), "w", encoding="utf-8") as f:
    f.write(json.dumps({"stamp": "2026-01-02 03:04:05", "branch": "v9.9.9", "commit": "abc (+lokal geändert)", "n_ok": 3, "n_all": 3, "cases": {"X": {}}}) + "\n")
check("nur Teilläufe → nicht verfügbar", B._validierungsstand() == {"verfuegbar": False})
B._ROOT = B._ROOT_ALT

print("== R2 Seitenplanung", flush=True)
h1 = '<h1 style="page-break-before:always; font-size:16pt;">2 Kapitel</h1>'
mass = lambda f: 100.0 if f.startswith("<h") else 300.0                                       # noqa: E731
HOEHE = 1000.0
# Seite zu 40 % voll (400): 60 % frei → Hauptkapitel beginnt NICHT auf neuer Seite
fr = ["<p>" + "x" * 3 + "</p>", h1, "<p>y</p>"]
out = B._seiten_planen(["<p>a</p>", h1, "<p>b</p>"], lambda f: 400.0 if f == "<p>a</p>" else mass(f), HOEHE, 0.0)
check("Rest > ⅓ Seite: kein Umbruch vor dem Hauptkapitel", not any("page-break-before:always" in x for x in out), str(out)[:120])
# Seite zu 80 % voll → neue Seite
out = B._seiten_planen(["<p>a</p>", h1, "<p>b</p>"], lambda f: 800.0 if f == "<p>a</p>" else mass(f), HOEHE, 0.0)
check("Rest < ⅓ Seite: Umbruch vor dem Hauptkapitel", any("page-break-before:always" in x for x in out))

print("== W1–W3 Werkstoffe", flush=True)
kat = json.load(open(os.path.join(ROOT, "src", "data", "werkstoffe.json"), encoding="utf-8"))["kategorien"]
pa = kat["Kunststoffe"]["PA66-GF30 (Polyamid 66, 30 % Glasfaser)"]
check("PA66-GF30: α 2–3·10⁻⁵ mit Hinweis „richtungsabhängig“ und Quelle",
      2e-5 <= pa.get("alpha", 0) <= 3e-5 and "richtungsabhängig" in pa.get("alpha_quelle", "") and "Saechtling" in pa["alpha_quelle"])
for n, m in kat["Elastomere"].items():
    check(f"{n.split()[0]}: α 1,5–2,5·10⁻⁴ mit Quelle", 1.5e-4 <= m.get("alpha", 0) <= 2.5e-4 and "Röthemeyer" in m.get("alpha_quelle", ""), m.get("alpha"))
check("Epoxidharz ν = 0,35", abs(kat["Kunststoffe"]["Epoxidharz"]["nu"] - 0.35) < 1e-12)
check("Werkzeugstahl: Hinweis „sortenabhängig“", "sortenabhängig" in kat["Metalle"]["Werkzeugstahl"].get("hinweis", ""))
alle = [(n, m) for k in kat.values() for n, m in k.items()]
check("jeder Werkstoff hat α (Temperaturrechnung ohne Abbruch)", all(m.get("alpha") for n, m in alle), [n for n, m in alle if not m.get("alpha")])

print("== U3/U5 Oberfläche", flush=True)
from PySide6.QtCore import QEvent                                                              # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox                                # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
import src.main as M                                                                           # noqa: E402
for n_ in ("warning", "critical", "information", "question"):
    setattr(QMessageBox, n_, staticmethod(lambda *a, _n=n_, **k: QMessageBox.Yes))


def pump(n=10):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


w = M.MainWindow()
w.resize(1600, 950)
w.show()
pump()
check("Statuszeile deutsch: „Bereit“ statt „Ready“", w.statusBar().currentMessage() in ("", "Bereit") or "Ready" not in w.statusBar().currentMessage())
# RR2: mitgeliefertes Beispiel (als Kopie); der frühere Unterordner „kragbalken\Kragbalken“ war nie im Repository
_kb = tempfile.mkdtemp(prefix="br1_kb_")
for _n in ("Kragbalken.json", "Kragbalken_model.stp"):
    shutil.copy2(os.path.join(ROOT, "beispiele", "kragbalken", _n), _kb)
w.load_project_file(os.path.join(_kb, "Kragbalken.json"))
pump(30)
check("Beispielprojekt Kragbalken geladen", bool(w.cad_parts) and bool(w.bcs), len(w.bcs))
if not w.cad_parts:
    w.on_voxelize()
w.on_voxelize()
pump(30)
tex = []
st = [w.eval_model.invisibleRootItem()]
while st:
    x = st.pop()
    for r in range(x.rowCount()):
        c = x.child(r, 0)
        tex.append(c.text())
        st.append(c)
check("Ergebnisbaum: „Voxelnetz (…)“ statt „Voxel Grid (…)“", any(t.startswith("Voxelnetz (") for t in tex) and not any("Voxel Grid" in t for t in tex), [t for t in tex if "Voxel" in t][:2])


def baumeintraege():
    out, st_ = [], [w.setup_model.invisibleRootItem()]
    while st_:
        x = st_.pop()
        for r in range(x.rowCount()):
            c = x.child(r, 0)
            out.append(c)
            st_.append(c)
    return out


lager = next((it for it in baumeintraege() if str(it.data()).startswith("bc_") and any(
    b.get("key") == it.data() and b.get("type") == "support" for b in w.bcs)), None)
check("Lager im Baum gefunden", lager is not None)
w.set_reiter(2)
pump(10)
w.setup_tree.setCurrentIndex(w.setup_model.indexFromItem(lager))
pump(20)


def sichtbare_texte():
    return [x.text() for x in w.main_dock.findChildren(QLabel) if x.isVisibleTo(w.main_dock) and x.text()]


tx = sichtbare_texte()
check("Lager „Fest“: keine leeren Beschriftungen „Gesperrt:“, „Bettung:“, „Fernpunkt / Gelenk:“",
      not any(t in ("Gesperrt:", "Bettung:", "Fernpunkt / Gelenk:") for t in tx), tx)
w.main_dock.grab().save(os.path.join(tempfile.gettempdir(), "br1_lager.png"))

print("== TM6 Nr. 2 Wärmequelle ohne Abfuhr (Rapid)", flush=True)
import faulthandler                                                                           # noqa: E402
faulthandler.dump_traceback_later(120, exit=True)                                              # Schutz gegen ein wartendes Fenster
fehlerdialoge = []
w._show_error_dialog = lambda titel, kurz, details: fehlerdialoge.append(str(kurz))
w.luft = {"aktiv": False}
w.part_quelle = {0: 5000.0}
w.res_spinbox.setValue(40)
meldungen = []
w.statusBar().showMessage("")
try:
    w.on_solve()
except Exception as e:                                                                        # noqa: BLE001
    meldungen.append(str(e))
pump(20)
status = w.statusBar().currentMessage()
log = " ".join(meldungen) + status + " ".join(fehlerdialoge)
check("Rapid: Wärmequelle ohne Konvektion/Temperatur → Meldung statt stiller Rechnung",
      "Mindestens eine Fläche braucht eine Temperatur oder Konvektion" in log, status[:160])
print("ALLES OK" if ok else "FEHLER")
sys.exit(0 if ok else 1)
