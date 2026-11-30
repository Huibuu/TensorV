# testart: cpu
"""LZ2/LZ3: Lizenzprüfung ohne Rechnung. Jedes Paket aus requirements.txt und der venv steht in THIRD_PARTY_NOTICES.md;
LICENSE ist der unveränderte Apache-2.0-Text; pyproject.toml nennt Lizenz, NOTICE, README; der Über-Dialog zeigt Version,
Haftungsausschluss und Lizenzliste. LZ3: im Programmprozess nur LGPL-Qt-Module und kein Gmsh; Haftungsausschluss beim
ersten Start, im Über-Dialog, auf jeder PDF-Seite, im VTU-Export und in der README.
Aufruf: venv/Scripts/python.exe tests/test_lizenzen.py"""
import os
import re
import sys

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


def lies(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def norm(n):
    return re.sub(r"[-_.]+", "-", n).lower()


notices = lies("THIRD_PARTY_NOTICES.md")
notices_n = norm(notices)
pakete = []
for z in lies("requirements.txt").splitlines():
    z = z.split("#")[0].strip()
    m = re.match(r"([A-Za-z0-9_.\-]+)\s*(?:\[.*\])?\s*==\s*([^\s;]+)", z)
    if m:
        pakete.append((m.group(1), m.group(2)))
check("requirements.txt hat fixierte Pakete", len(pakete) >= 10, len(pakete))
for name, ver in pakete:
    # Name steht in der Datei (Schreibweise egal; „warp-lang“ auch als „NVIDIA Warp (warp-lang)“) und die fixierte Version dabei
    check(f"{name} steht in THIRD_PARTY_NOTICES.md", norm(name) in notices_n)
    check(f"{name} {ver}: fixierte Version steht dort", ver in notices, ver)

lic = lies("LICENSE")
check("LICENSE ist Apache License 2.0", "Apache License" in lic and "Version 2.0, January 2004" in lic)
py = lies("pyproject.toml")
check("pyproject.toml: license = Apache-2.0", re.search(r'^license\s*=\s*"Apache-2\.0"', py, re.M) is not None)
check("Keine Qt-Charts-Abhängigkeit im Programm", ("Qt" + "Charts") not in "".join(
    open(os.path.join(d, f), encoding="utf-8", errors="ignore").read()
    for d, _, fs in os.walk(os.path.join(ROOT, "src")) for f in fs if f.endswith(".py")))

from PySide6.QtWidgets import QApplication   # noqa: E402
app = QApplication.instance() or QApplication(sys.argv)
from src.version import PROGRAMM_VERSION     # noqa: E402
from src.ui.ueber_dialog import UeberDialog, lizenz_texte   # noqa: E402
fremd, quelle, lizenz = lizenz_texte()
check("Über: Fremdbibliotheken enthalten alle Pakete", all(norm(n) in norm(fremd) for n, _ in pakete if norm(n) != "warp-lang") and "warp" in fremd.lower())
check("Über: Quelltext nennt Qt, OpenCASCADE, Gmsh, CalculiX", all(k in quelle for k in ("Qt 6", "OpenCASCADE", "Gmsh", "CalculiX")))
check("Über: Lizenztext vorhanden", "Apache License" in lizenz)
d = UeberDialog()
check("Über-Dialog zeigt die Version", PROGRAMM_VERSION in d.kopf.text(), PROGRAMM_VERSION)
check("Über-Dialog hat 4 Reiter mit Inhalt", d.reiter.count() == 4 and all(d.reiter.widget(i).toPlainText().strip() for i in range(4)))

# ------------------------------------------------------------------------------------------------ LZ3: Bestand
import hashlib                                    # noqa: E402
import importlib.metadata as md                   # noqa: E402
import inspect                                    # noqa: E402
import json                                       # noqa: E402
import subprocess                                 # noqa: E402
import tempfile                                   # noqa: E402

check("LICENSE ist der unveränderte Apache-2.0-Text (SHA-256 des Originals)",
      hashlib.sha256(open(os.path.join(ROOT, "LICENSE"), "rb").read()).hexdigest()
      == "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30")
notice = lies("NOTICE")
check("NOTICE: Programmname, Copyright-Zeile, Verweis auf LICENSE",
      "TensorV" in notice and re.search(r"Copyright 20\d\d", notice) and "LICENSE" in notice)
check("pyproject.toml: license-files mit LICENSE, NOTICE, THIRD_PARTY_NOTICES.md; readme",
      all(f'"{n}"' in py for n in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md")) and 'readme = "README.md"' in py)
nur_entwicklung = {"pip", "pytest", "iniconfig", "pluggy", "ruff"}
fehlt = sorted(n for n in (dd.metadata["Name"] for dd in md.distributions())
               if norm(n) not in notices_n and n.lower() not in nur_entwicklung)
check("jedes installierte Paket der venv steht in THIRD_PARTY_NOTICES.md (außer Entwicklungswerkzeugen)", not fehlt, fehlt)
check("requirements.txt: Qt nur über PySide6_Essentials (kein Sammelpaket mit GPL-Zusatzmodulen)",
      any(n == "PySide6_Essentials" for n, _ in pakete) and not any(n == "PySide6" for n, _ in pakete))
from src import startpruefung as SP              # noqa: E402
check("Startprüfung sucht PySide6_Essentials", ("PySide6", "PySide6_Essentials") in SP.PAKETE_PFLICHT)
zeile_ccx = next((z for z in notices.splitlines() if z.startswith("| CalculiX ccx")), "")
check("CalculiX: GPL-2.0-only und alle enthaltenen Teile genannt", "GPL-2.0-only" in zeile_ccx and all(
    k in zeile_ccx for k in ("SPOOLES", "PaStiX", "SCOTCH", "METIS", "TAUCS", "ARPACK", "OpenBLAS", "hwloc", "GCC", "winpthreads")))
from src.ui import ueber_dialog as UD             # noqa: E402
falsch = [n for n, t in (("THIRD_PARTY_NOTICES.md", notices), ("README.md", lies("README.md")), ("Über-Dialog", UD.KOPF))
          if re.search(r"CalculiX[^|\n]{0,40}GPL-2\.0-or-later", t)]
check("CalculiX nirgends als „GPL-2.0-or-later“", not falsch, falsch)
steuer = [n for n in ("THIRD_PARTY_NOTICES.md", "README.md", "NOTICE", os.path.join("dokumentation", "50_lizenzen.md"))
          if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", lies(n))]
check("Lizenzdateien ohne unsichtbare Steuerzeichen", not steuer, steuer)
zeile_ccx2 = next((z for z in lies("THIRD_PARTY_NOTICES.md").splitlines() if z.startswith("| CalculiX ccx")), "")
check("CalculiX: wird nicht mitgeliefert, Einrichten auf Knopfdruck genannt", "nicht mitgeliefert" in zeile_ccx2
      and "Rechenkern einrichten" in zeile_ccx2)

# ------------------------------------------------------------------------------------------------ LZ3: Programmprozess
code = ("import json, os, sys; os.environ['QT_QPA_PLATFORM'] = 'offscreen'; sys.path.insert(0, os.getcwd()); import src.main; "
        "import src.praezise.netzsteuerung, src.praezise.ccx_lauf; import psutil; from src import qt_lizenz as Q; "
        "dll = sorted({os.path.basename(m.path) for m in psutil.Process().memory_maps() "
        "if os.path.basename(m.path).lower().startswith('qt6')}); "
        "print('ERGEBNIS ' + json.dumps({'qt': Q.geladene_qt_module(), 'dll': dll, 'gmsh': 'gmsh' in sys.modules}), flush=True)")
lauf = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                      errors="replace", timeout=300)
erg = next((json.loads(z[9:]) for z in lauf.stdout.splitlines() if z.startswith("ERGEBNIS ")), None)
check("Programmprozess startbar (Import von src.main)", erg is not None, (lauf.stderr or "")[-300:])
if erg:
    from src import qt_lizenz as QL               # noqa: E402
    check("Programmprozess: nur LGPL-Qt-Module geladen", set(erg["qt"]) <= set(QL.ERLAUBT), erg["qt"])
    check("Programmprozess: keine Qt-DLL eines GPL-only-Moduls",
          not [x for x in erg["dll"] if any(g[2:].lower() in x.lower() for g in QL.NUR_GPL)], erg["dll"])
    check("Programmprozess: Gmsh nicht geladen (läuft nur im eigenen Vernetzer-Prozess)", not erg["gmsh"])

# ------------------------------------------------------------------------------------------------ LZ3: Haftungsausschluss
from src import haftung as HF                     # noqa: E402
voll = " ".join(HF.klartext().split())
check("Haftungstext: Näherung, kann falsch sein, fachkundig prüfen, nicht alleinige Grundlage",
      all(k in voll for k in ("Näherungslösungen", "falsch sein", "fachkundigen Person", "nicht als alleinige Grundlage")))
check("Haftungstext: keine Gewähr, Haftung soweit gesetzlich zulässig, Apache-2.0 §§ 7–8",
      all(k in voll for k in ("keine Gewähr", "soweit das Gesetz dies zulässt", "Apache License 2.0", "Abschnitte 7 und 8")))
check("Haftungstext: zwingende Haftung bleibt (Vorsatz, grobe Fahrlässigkeit, Leben/Körper/Gesundheit, Produkthaftung)",
      all(k in voll for k in ("Vorsatz", "grober Fahrlässigkeit", "Leben, Körper oder Gesundheit", "Produkthaftungsgesetz")))
check("Haftungstext: unbekannte Sprache fällt auf Deutsch zurück", HF.text("xx") is HF.text("de"))
readme = " ".join(lies("README.md").split())
check("README enthält den vollen Haftungstext", all(" ".join(a.split()) in readme for a in HF.text()["absaetze"]))
reiter0 = " ".join(d.reiter.widget(0).toPlainText().split())
check("Über-Dialog: erster Reiter „Haftungsausschluss“ mit vollem Text, Kopf mit Kurzhinweis",
      d.reiter.tabText(0) == "Haftungsausschluss" and all(" ".join(a.split()) in reiter0 for a in HF.text()["absaetze"])
      and HF.kurz() in d.kopf.text())

from PySide6.QtCore import QSettings, QTimer      # noqa: E402
st = QSettings(os.path.join(tempfile.mkdtemp(prefix="lz3_"), "einst.ini"), QSettings.IniFormat)
check("Erster Start ohne Bildschirm: kein Fenster, nichts als bestätigt gespeichert",
      HF.beim_start_pruefen(None, st) is True and not HF.bestaetigt(st))
gesehen = []


def antworten(ja):
    def f():
        w = QApplication.activeModalWidget()
        gesehen.append(w.windowTitle() if w else None)
        if w:
            (w.ja if ja else w.nein).click()
    QTimer.singleShot(200, f)


antworten(False)
r_nein = HF.beim_start_pruefen(None, st, nachfragen=True)
check("Erster Start: Fenster erscheint, „Programm beenden“ → beenden, nichts gespeichert",
      r_nein is False and gesehen and gesehen[0] and not HF.bestaetigt(st), gesehen)
antworten(True)
r_ja = HF.beim_start_pruefen(None, st, nachfragen=True)
check("Erster Start: „Gelesen und verstanden“ → weiter und Fassung gespeichert", r_ja is True and HF.bestaetigt(st))
vorher_n = len(gesehen)
r_wieder = HF.beim_start_pruefen(None, st, nachfragen=True)
check("Nächster Start: kein Fenster mehr", r_wieder is True and len(gesehen) == vorher_n)
st.setValue(HF.SCHLUESSEL, "0")
check("Neue Fassung des Texts → wieder fragen", not HF.bestaetigt(st))
quelle_main = lies(os.path.join("src", "main.py"))
i_haft, i_einf = quelle_main.find("haftung.beim_start_pruefen(window)"), quelle_main.find("erststart_pruefen(window)")
check("Programmstart fragt den Haftungsausschluss vor Startprüfung und Einführung ab", 0 < i_haft < i_einf, (i_haft, i_einf))

from src.postprocessing import bericht as B       # noqa: E402
check("Rechenbericht: Haftungsausschluss (voller Text) in Abschnitt 5 (angepasster Bericht übernimmt Kapitel 5)",
      "<b>Haftungsausschluss:</b>" in inspect.getsource(B.html) and 'haftung.text()["absaetze"]' in inspect.getsource(B.html)
      and "teile0[i5:]" in inspect.getsource(B.html_benutzer))
pdf = os.path.join(tempfile.mkdtemp(prefix="lz3_"), "probe.pdf")
seiten = B.schreibe_pdf("<html><body>" + "".join(f"<h1>Kapitel {k}</h1><p>" + "Text des Berichts. " * 400 + "</p>"
                                                  for k in range(3)) + "</body></html>", {}, pdf, titel="Rechenbericht – Probe")
from PySide6.QtPdf import QPdfDocument            # noqa: E402  (nur Tests, PySide6_Addons)
pd_ = QPdfDocument()
pd_.load(pdf)
texte = [" ".join(pd_.getAllText(i).text().split()) for i in range(pd_.pageCount())]
pd_.close()
kurz = " ".join(HF.kurz().split())
check("PDF: Haftungshinweis ungekürzt in der Fußzeile jeder Seite", seiten >= 2 and all(kurz in t for t in texte),
      f"{sum(kurz in t for t in texte)} von {seiten} Seiten")

import numpy as np                                # noqa: E402
import pyvista as pv                              # noqa: E402
from src.postprocessing import export as EX       # noqa: E402
from src.postprocessing import praezise_auswertung as PA   # noqa: E402
probe = pv.ImageData(dimensions=(3, 3, 3)).cast_to_unstructured_grid()
probe.point_data["Verschiebung (mm)"] = np.zeros(probe.n_points)
alt_b, alt_g = EX.build_result_grid, PA.gitter
EX.build_result_grid = lambda vm, res: (probe.copy(), ["Verschiebung (mm)"])
PA.gitter = lambda erg, lf=None, sch=None, **k: probe.copy()
ordner = tempfile.mkdtemp(prefix="lz3_")
try:
    EX.export_vtu(None, None, os.path.join(ordner, "rapid.vtu"))
    PA.export_vtu(None, os.path.join(ordner, "exact.vtu"))
finally:
    EX.build_result_grid, PA.gitter = alt_b, alt_g
for n_ in ("rapid", "exact"):
    g_ = pv.read(os.path.join(ordner, n_ + ".vtu"))
    check(f"VTU-Export ({n_}): Feld „Hinweis“ mit Haftungshinweis",
          "Hinweis" in g_.field_data and HF.kurz_ascii() in str(g_.field_data["Hinweis"][0]) and "Gewaehr" in HF.kurz_ascii(), list(g_.field_data.keys()))

print("ALLES PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
