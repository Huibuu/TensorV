# testart: cpu
"""GH1 (Release-Vorbereitung): die vier letzten Punkte der Nutzerprüfung, ohne Rechnung.
N201  Berichtsbilder zeigen die wahre Verformung (Faktor 1), Überhöhung nur auf ausdrücklichen Wunsch und dann mit Faktor im Bericht.
N206  Kontakt in Exact: Hinweis „Betastadium“, Netz evtl. nachverfeinern (Grob reicht nicht, Mittel deutlich besser).
N196  Tabellen der Hilfeseiten einheitlich formatiert, die Themenliste der Bedienungsseite ist keine Tabelle mehr.
N197  PowerPoint-Hilfeseite und Vorlagen-Dialog nennen den Ordner der Vorlage genau.
Aufruf: venv/Scripts/python.exe tests/test_gh1.py"""
import inspect
import os
import re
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


def lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------------------------------------ N201
from src.postprocessing import bericht as B


class _Spin:
    def value(self):
        return 25


class _Attrappe:
    """Fenster-Ersatz: merkt sich, welchen Verformungsfaktor `bilder` als Erstes setzt; danach bricht es ab (kein Rendern)."""
    def __init__(self):
        object.__setattr__(self, "scale_spinbox", _Spin())
        object.__setattr__(self, "faktoren", [])

    def __setattr__(self, name, wert):
        if name == "_bericht_faktor":
            self.faktoren.append(wert)
            raise RuntimeError("Abbruch nach dem Setzen des Faktors")
        object.__setattr__(self, name, wert)


def faktor_von(verformung):
    f = _Attrappe()
    try:
        B.bilder(f, tempfile.mkdtemp(prefix="gh1_"), verformung=verformung)
    except RuntimeError:
        pass
    return f.faktoren[0] if f.faktoren else None


check("N201: Standard der Berichtsbilder (None) = wahre Verformung, Faktor 1", faktor_von(None) == 1, str(faktor_von(None)))
check("N201: „wahr“ = Faktor 1", faktor_von("wahr") == 1)
check("N201: auf Wunsch „wie im Fenster“ = Skalierung des Fensters (25), ein Zahlenwert = dieser Faktor",
      faktor_von("fenster") == 25 and faktor_von(7) == 7, f"{faktor_von('fenster')}, {faktor_von(7)}")
sig = inspect.signature(B.erstelle_benutzer)
check("N201: angepasster Bericht: Vorgabe der Verformung = „wahr“ (nicht mehr „auto“)", sig.parameters["verformung"].default == "wahr",
      str(sig.parameters["verformung"].default))
quelle_b = lies(os.path.join(ROOT, "src", "postprocessing", "bericht.py"))
check("N201: Exact-Bild ohne feste Überhöhung (kein 200-fach mehr)", "200.0) if umax" not in quelle_b and "f = 1.0" in quelle_b)
check("N201: Berichtskopf nennt „wahre Verformung“ bzw. den Faktor",
      "wahre Verformung, nicht überhöht (Maßstab 1:1)" in quelle_b and "-fach überhöht dargestellt" in quelle_b)
quelle_p = lies(os.path.join(ROOT, "src", "bericht_pptx.py"))
check("N201: PowerPoint rechnet die Bilder mit Faktor 1, nicht mit der Fensterskalierung",
      "fenster._bericht_faktor = 1" in quelle_p and '"faktor": 1,' in quelle_p and "scale_spinbox" not in quelle_p)
dlg = lies(os.path.join(ROOT, "src", "fenster", "berichtdialog.py"))
check("N201: Berichtsdialog bietet „wahre Verformung“ als erste (empfohlene) Wahl",
      dlg.index('"wahr"') < dlg.index('"auto"') and "nicht überhöht (empfohlen)" in dlg)

# ------------------------------------------------------------------------------------------------ N206
from src.praezise import kontakt as KT

t_frei = KT.beta_hinweis(["frictionless"])
check("N206: Kontakt (reibungsfrei/Reibung/ohne Abheben) in Exact → Hinweis „Betastadium“",
      all(KT.beta_hinweis([a]) for a in ("frictionless", "frictional", "no_separation")) and "Betastadium" in (t_frei or ""))
check("N206: der Hinweis nennt Nachverfeinern, „Grob“ reicht nicht, „Mittel“ deutlich besser",
      all(w in (t_frei or "") for w in ("nachverfeinert", "„Grob“", "nicht aus", "„Mittel“", "deutlich besser")), t_frei or "")
check("N206: Verbund und Wärmefuge allein lösen keinen Hinweis aus", KT.beta_hinweis(["bonded", "thermal", None]) is None)
check("N206: kein Kontakt → kein Hinweis", KT.beta_hinweis([]) is None)
q_r = lies(os.path.join(ROOT, "src", "praezise", "rechnung.py"))
check("N206: der Hinweis steht in den Hinweisen des Exact-Ergebnisses (Programm, PDF und PowerPoint lesen sie von dort)",
      "KT.beta_hinweis(k.art for k in auftrag.kontakte)" in q_r)
q_pl = lies(os.path.join(ROOT, "src", "fenster", "pruefliste.py"))
check("N206: der Hinweis erscheint schon vor der Rechnung in der Prüfliste (Reiter Netz)",
      "KONTAKT_BETA_TEXT" in q_pl and "_praezise_hat_kontakt()" in q_pl)
# Hinweise gelangen in den Bericht: alle_hinweise zerlegt „Titel: Text“
daten = {"modus": "praezise", "hinweise": [], "pruefung": [], "praezise": {"hinweise": [KT.KONTAKT_BETA_TEXT]}}
h = [x for x in B.alle_hinweise(daten) if "Betastadium" in str(x.get("title"))]
check("N206: im Bericht unter „Hinweise“ mit Titel „Kontakt in Exact (Betastadium)“", len(h) == 1 and "nachverfeinert" in h[0]["text"],
      str(h)[:120])

# ------------------------------------------------------------------------------------------------ N196
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QTextDocument, QTextTable, QTextLength
from src.ui import hilfe as H

app = QApplication.instance() or QApplication([])
seite03 = lies(os.path.join(ROOT, "dokumentation", "03_bedienung.md"))
kopf = seite03.split("## Fensteraufbau")[0]
check("N196: „Hilfe zu einzelnen Themen“ ist eine Liste, keine Tabelle (kein Tabellenkopf, kein Abschneiden der letzten Zeilen)",
      "| Sie möchten" not in kopf and kopf.count("\n* ") >= 7 and "Topologie](39_topologieoptimierung.md)" in kopf)
for name in ("03_bedienung.md", "04_bericht.md", "06_exact_rechnen.md"):
    doc = QTextDocument()
    doc.setMarkdown(H.lies_seite(name))
    H.nachformatieren(doc)
    tabs = [k for k in doc.rootFrame().childFrames() if isinstance(k, QTextTable)]
    fmt_ok = all(t.format().cellPadding() >= 6 and t.format().width().type() == QTextLength.PercentageLength
                 and t.format().bottomMargin() >= 12 for t in tabs)
    check(f"N196: Tabellen von {name} einheitlich (Innenabstand ≥ 6, volle Breite, Abstand nach der Tabelle)", bool(tabs) and fmt_ok,
          f"{len(tabs)} Tabellen" if tabs else "keine Tabelle gefunden")
check("N196: das Hilfefenster ruft die Nachformatierung bei jeder Seite auf",
      "nachformatieren(self.browser.document())" in lies(os.path.join(ROOT, "src", "ui", "hilfe.py")))

# ------------------------------------------------------------------------------------------------ N197
s04 = lies(os.path.join(ROOT, "dokumentation", "04_bericht.md"))
check("N197: PowerPoint-Hilfeseite nennt den Ordner der Vorlage (`vorlagen` im Programmordner) und die Dateien darin",
      "Ordner `vorlagen` im Programmordner" in s04 and "`TensorV_Bericht.pptx`" in s04 and "`LIESMICH.md`" in s04)
check("N197: Hilfeseite empfiehlt, die eigene Kopie außerhalb des Programmordners zu speichern (z. B. Dokumente)",
      "außerhalb" in s04 and "Dokumente" in s04)
check("N197: der Vorlagen-Dialog nennt den Ordner „vorlagen“ ebenfalls",
      "Ordner „vorlagen“ im Programmordner" in lies(os.path.join(ROOT, "src", "fenster", "bericht_pptx_ui.py")))
check("N197: LIESMICH der Vorlage nennt den Ordner",
      "Ordner `vorlagen` im Programmordner" in lies(os.path.join(ROOT, "vorlagen", "LIESMICH.md")))
check("N197: der genannte Ordner und die Dateien existieren",
      all(os.path.exists(os.path.join(ROOT, "vorlagen", n)) for n in ("TensorV_Bericht.pptx", "LIESMICH.md")))

print("ALLES PASS" if ok else "FEHLER")
sys.exit(0 if ok else 1)
