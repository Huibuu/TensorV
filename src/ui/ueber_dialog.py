"""Über-Dialog (LZ2, Doku 50 § 5.1): Version, eigene Lizenz (Apache-2.0), Haftungsausschluss (LZ3, `src/haftung.py`, erster
Reiter), Fremdbibliotheken und Daten mit Lizenz und Bezugsquelle des Quelltexts der GPL-/LGPL-Teile. Die Tabellen kommen aus `THIRD_PARTY_NOTICES.md` (eine Quelle, kein zweiter Pflegeort)."""
import os

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTabWidget, QTextBrowser, QVBoxLayout

from src.version import PROGRAMM_VERSION

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KOPF = (
    "<h3>TensorV {version}</h3>"
    "<p>Voxel-FEM-Programm (Modi Rapid und Exact).<br>"
    "Lizenz: <b>Apache License 2.0</b> (Datei <code>LICENSE</code>).</p>"
    "<p>Das Programm benutzt Fremdbibliotheken unter ihren eigenen Lizenzen (Reiter „Fremdbibliotheken“). "
    "Der Quelltext der LGPL-/GPL-Teile ist bei den Projekten erhältlich (Reiter „Quelltext“): "
    "Qt (LGPL-3.0) bei download.qt.io, OpenCASCADE (LGPL-2.1 mit Ausnahme) bei opencascade.com, "
    "Gmsh (GPL-2.0-or-later mit Ausnahme) bei gmsh.info, CalculiX (GPL-2.0-only) bei dhondt.de – beide laufen als "
    "eigene Programme, Datenaustausch über Dateien. "
    "Die Qt-Bibliotheken liegen als eigene DLLs vor und können durch eigene Qt-Builds ersetzt werden.</p>"
    "<p><b>Bitte beachten:</b> {kurz}.</p>"
)


def _datei(name):
    try:
        with open(os.path.join(_ROOT, name), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return f"{name} wurde nicht gefunden."


def _abschnitt(text, ueberschrift):
    """Text eines `## …`-Abschnitts aus THIRD_PARTY_NOTICES.md (ohne die Überschriftszeile)."""
    zeilen, drin, aus = text.splitlines(), False, []
    for z in zeilen:
        if z.startswith("## "):
            if drin:
                break
            drin = z[3:].strip().startswith(ueberschrift)
            continue
        if drin:
            aus.append(z)
    return "\n".join(aus).strip()


def lizenz_texte():
    """(Fremdbibliotheken, Quelltext, LICENSE) als Markdown bzw. Klartext – auch ohne Fenster prüfbar."""
    n = _datei("THIRD_PARTY_NOTICES.md")
    fremd = "\n\n".join(f"## {u}\n\n{_abschnitt(n, u)}" for u in
                        ("Laufzeit (direkt benutzt)", "Laufzeit (indirekt", "Eigene Prozesse", "Daten"))
    return fremd, _abschnitt(n, "Bezugsquellen"), _datei("LICENSE")


class UeberDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Über TensorV und Lizenzen")
        self.resize(820, 600)
        fremd, quelle, lizenz = lizenz_texte()
        lay = QVBoxLayout(self)
        from src import haftung                                  # LZ3
        self.kopf = QLabel(KOPF.format(version=PROGRAMM_VERSION, kurz=haftung.kurz()))
        self.kopf.setWordWrap(True)
        lay.addWidget(self.kopf)
        self.reiter = QTabWidget()
        for titel, text, art in (("Haftungsausschluss", haftung.html(ueberschrift=False), "html"),
                                 ("Fremdbibliotheken", fremd, "md"), ("Quelltext", quelle, "md"),
                                 ("Lizenz (Apache-2.0)", lizenz, "text")):
            b = QTextBrowser()
            b.setOpenExternalLinks(True)
            {"html": b.setHtml, "md": b.setMarkdown, "text": b.setPlainText}[art](text)
            self.reiter.addTab(b, titel)
        lay.addWidget(self.reiter, 1)
        tasten = QDialogButtonBox(QDialogButtonBox.Close)
        tasten.rejected.connect(self.reject)
        lay.addWidget(tasten)


def ueber_dialog_zeigen(win):
    UeberDialog(win).exec()
