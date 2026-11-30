"""U13: Hilfe im Programm – F1 öffnet die passende Seite der Dokumentation (Markdown) in einem Hilfefenster."""
import os
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor

VERWEIS_DUNKEL = "#6cb4ff"           # HT1: Verweisfarbe der Hilfe im dunklen Design

DOKU_ORDNER = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "dokumentation"))

# Stichwort aus Fenstertitel / Baumeintrag → Dokumentseite (Reihenfolge = Vorrang)
THEMEN = [
    # HT1: neuere Funktionen zuerst (sonst gewinnt z. B. „last“ in „Werkstoff je Lastfall“)
    ("werkstoff je lastfall", "05_materialstudie.md"), ("materialstudie", "05_materialstudie.md"),
    ("bericht", "04_bericht.md"), ("powerpoint", "04_bericht.md"), ("messwerte", "04_bericht.md"),
    ("referenzlauf", "06_exact_rechnen.md"), ("zwischenschritte", "06_exact_rechnen.md"),
    ("last", "11_randbedingungen.md"), ("lager", "11_randbedingungen.md"), ("randbedingung", "11_randbedingungen.md"),
    ("schwerkraft", "11_randbedingungen.md"), ("kontakt", "25_kontakt.md"), ("werkstoff", "03_bedienung.md"),
    ("material", "03_bedienung.md"), ("fläche teilen", "18_geometrie_anpassen.md"), ("geometrie", "18_geometrie_anpassen.md"),
    ("schnitt", "14_schnittansicht.md"), ("variante", "15_varianten_vergleich.md"), ("austausch", "16_modell_austausch.md"),
    ("topologie", "39_topologieoptimierung.md"), ("submodell", "38_submodell.md"), ("warnung", "32_warnungen.md"),
    ("projekt", "12_projekt_speichern_laden.md"), ("ergebnis", "13_ergebnisanzeige.md"),
    ("voxel", "20_geometrie_import_voxelisierung.md"), ("import", "20_geometrie_import_voxelisierung.md"),
    ("solver", "21_solver.md"),
]
STANDARD = "03_bedienung.md"

# HT1: Leistenknöpfe mit fester Seite (Beschriftung ohne Leerzeichen und Trennstriche). Die Stichwortsuche im Tooltip traf hier
# daneben, z. B. „Bericht (PDF)“ → Randbedingungen. Alle übrigen Knöpfe gehen weiter nach Stichwort.
KNOPF_SEITEN = {
    "04_bericht.md": ("Bericht (PDF)", "Bericht anpassen", "Bericht (PowerPoint)", "Ergebnis (VTU)", "Knotenwerte (CSV)",
                      "Messwerte (Excel)", "Modell (STEP)"),
    "05_materialstudie.md": ("Materialstudie …", "Werkstoff je Lastfall"),
    "06_exact_rechnen.md": ("Rechnen", "Erweitert", "Verfeinern aus Rapid", "Vernetzen", "Netz anzeigen", "Größenfeld"),
    "13_ergebnisanzeige.md": ("Min / Max", "Hauptspannungen", "Animation", "Verformung animieren", "GIF", "Netzlinien", "Körper",
                              "Punkt-Inspektor", "Pfad", "Kraft-Weg", "Voxel | Tet", "Rapid ↔ Exact"),
    "03_bedienung.md": ("Rückgängig", "Wiederholen", "Parallelansicht"),
}


def _knopfschluessel(text):
    return re.sub(r"[-\s]", "", text or "")


_SEITE_JE_KNOPF = {_knopfschluessel(t): seite for seite, texte in KNOPF_SEITEN.items() for t in texte}


def seite_fuer_text(text):
    """Dokumentseite zu einem Stichwort (Fenstertitel, Baumeintrag …); None, wenn nichts passt."""
    t = (text or "").lower()
    for wort, seite in THEMEN:
        if wort in t:
            return seite
    return None


def seite_fuer(win):
    """Passende Seite zum aktuellen Zustand: aktives Dialogfenster (Titel) vor markiertem Baumeintrag vor Reiter."""
    from PySide6.QtWidgets import QApplication, QDialog, QToolButton
    from PySide6.QtGui import QCursor
    unter = QApplication.widgetAt(QCursor.pos())            # F1 über einem Leistenknopf: Seite zu diesem Knopf
    if isinstance(unter, QToolButton) and unter.property("icon_name"):
        return seite_fuer_knopf(unter)
    aktiv = QApplication.activeWindow()
    if isinstance(aktiv, QDialog) and aktiv is not getattr(win, "_hilfe_fenster", None):
        s = seite_fuer_text(aktiv.windowTitle())
        if s:
            return s
    if getattr(win, "_reiter", None) == 6:                  # HT1: Reiter „Bericht“
        return "04_bericht.md"
    tabs = getattr(win, "tabs", None)
    if tabs is not None and tabs.currentIndex() == 1:
        if getattr(win, "clip_action_btn", None) is not None and win.clip_action_btn.isChecked():
            return "14_schnittansicht.md"
        return "13_ergebnisanzeige.md"
    tree = getattr(win, "setup_tree", None)
    if tree is not None and tree.currentIndex().isValid():
        it = win.setup_model.itemFromIndex(tree.currentIndex())
        key = str(it.data() or "")
        if key.startswith("bc_") or key == "gravity":
            return "11_randbedingungen.md"
        if key.startswith("contact_") or key.startswith("kontaktref_"):
            return "25_kontakt.md"
        s = seite_fuer_text(it.text())
        if s:
            return s
    return STANDARD


def seite_fuer_knopf(knopf):
    """Dokumentseite zu einem Leistenknopf (feste Zuordnung, dann Beschriftung, dann Tooltip); sonst die Bedienungsseite."""
    if knopf.text() == "Einstellungen" and "Grundfeinheit" in knopf.toolTip():      # HT1: Einstellungen des Exact-Netzes
        return "06_exact_rechnen.md"
    return (_SEITE_JE_KNOPF.get(_knopfschluessel(knopf.text())) or seite_fuer_text(knopf.text())
            or seite_fuer_text(knopf.toolTip()) or STANDARD)


def titel_der_seite(name):
    """Lesbarer Titel einer Dokumentseite aus ihrer ersten Überschrift („# 11 – Randbedingungen“ → „Randbedingungen“)."""
    try:
        with open(os.path.join(DOKU_ORDNER, name), encoding="utf-8") as f:
            erste = f.readline().lstrip("# ").strip()
    except OSError:
        return name
    return re.sub(r"^\d+[a-z]?\s*[–-]\s*", "", erste).split(" (")[0] or name


def tooltips_ergaenzen(win):
    """U13: an jedem Leistenknopf im Tooltip „F1: Hilfe“ mit dem Namen der Dokumentseite (F1 über dem Knopf öffnet sie)."""
    from PySide6.QtWidgets import QToolButton
    n = 0
    for b in win.findChildren(QToolButton):
        if not b.property("icon_name") or b.property("hilfe_tip"):
            continue
        b.setProperty("hilfe_tip", True)
        tip = b.toolTip() or f"<b>{b.text()}</b>"
        seite = seite_fuer_knopf(b)
        b.setToolTip(tip + "<div style='margin-top:5px; font-size:11px; color:#8c8c8c;'>"
                     f"F1: Hilfe – {titel_der_seite(seite)}</div>")      # OP3 (U137): ohne interne Dateinamen
        n += 1
    return n


def lies_seite(name):
    """Markdown-Text der Seite; fehlt die Datei, ein kurzer Hinweis."""
    pfad = os.path.join(DOKU_ORDNER, name)
    try:
        with open(pfad, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return f"# Hilfe\n\nDie Seite „{name}“ wurde im Ordner `dokumentation/` nicht gefunden."


def stylesheet(palette):
    """EW1: ruhige, lesbare Darstellung der Markdown-Seiten (Schrift, Abstände, Überschriften, Tabellen, Code) – Farben aus der Palette
    des Programms, damit helles und dunkles Theme passen."""
    def c(rolle):
        return palette.color(rolle).name()
    return f"""
    body {{ font-size: 11pt; }}
    h1 {{ font-size: 20pt; margin-top: 4px; margin-bottom: 10px; color: {c(palette.ColorRole.Highlight)}; }}
    h2 {{ font-size: 15pt; margin-top: 22px; margin-bottom: 6px; color: {c(palette.ColorRole.Highlight)}; }}
    h3 {{ font-size: 12.5pt; margin-top: 16px; margin-bottom: 4px; }}
    p, li {{ margin-top: 3px; margin-bottom: 3px; line-height: 135%; }}
    a {{ color: {c(palette.ColorRole.Link)}; text-decoration: none; }}
    code, pre {{ font-family: Consolas, monospace; background-color: {c(palette.ColorRole.AlternateBase)}; }}
    table {{ border-style: solid; border-width: 1px; border-color: {c(palette.ColorRole.Mid)}; }}
    th {{ background-color: {c(palette.ColorRole.AlternateBase)}; padding: 4px; }}
    td {{ padding: 4px; }}
    blockquote {{ margin-left: 12px; color: {c(palette.ColorRole.PlaceholderText)}; }}
    """


def nachformatieren(doc):
    """N196: Tabellen der Hilfeseiten einheitlich setzen (Zellrand, Innenabstand, volle Breite, Abstand nach der Tabelle) –
    der Markdown-Import überlässt das sonst dem Zufall, die letzten Zeilen standen eng und der folgende Absatz klebte an der Tabelle."""
    from PySide6.QtGui import QTextTable, QTextLength

    def tabellen(rahmen):
        for k in rahmen.childFrames():
            if isinstance(k, QTextTable):
                yield k
            yield from tabellen(k)
    for t in list(tabellen(doc.rootFrame())):
        f = t.format()
        f.setCellPadding(6)
        f.setCellSpacing(0)
        f.setBorder(1)
        f.setTopMargin(6)
        f.setBottomMargin(16)
        f.setWidth(QTextLength(QTextLength.PercentageLength, 100))
        t.setFormat(f)


class HilfeFenster:
    """Nicht-modales Fenster mit QTextBrowser; Links auf andere .md-Seiten werden im selben Fenster geöffnet.
    EW1: Kopfleiste (Zurück, Vor, „Bedienung“ als Inhaltsübersicht, Seitenname), gestaltete Seiten, Text mit Rand statt volle Breite."""

    def __init__(self, parent):
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QTextBrowser, QPushButton, QLabel
        self.dlg = QDialog(parent)
        self.dlg.setWindowTitle("Hilfe")
        self.dlg.resize(960, 740)
        lay = QVBoxLayout(self.dlg)
        kopf = QHBoxLayout()
        self.zurueck_btn = QPushButton("← Zurück")
        self.vor_btn = QPushButton("Vor →")
        self.inhalt_btn = QPushButton("Bedienung (Übersicht)")
        for b in (self.zurueck_btn, self.vor_btn, self.inhalt_btn):
            b.setFocusPolicy(Qt.NoFocus)
        self.titel = QLabel("")
        self.titel.setStyleSheet("font-weight: 600;")
        self.zurueck_btn.clicked.connect(lambda *_: self._gehe(-1))
        self.vor_btn.clicked.connect(lambda *_: self._gehe(+1))
        self.inhalt_btn.clicked.connect(lambda *_: self.zeige(STANDARD))
        for w_ in (self.zurueck_btn, self.vor_btn, self.inhalt_btn):
            kopf.addWidget(w_)
        kopf.addSpacing(12)
        kopf.addWidget(self.titel, 1)
        lay.addLayout(kopf)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setSearchPaths([DOKU_ORDNER])
        self.browser.anchorClicked.connect(self._link)
        self.browser.setViewportMargins(18, 10, 18, 10)
        self.browser.document().setDefaultStyleSheet(stylesheet(self.browser.palette()))
        lay.addWidget(self.browser)
        self.seite = None
        self._verlauf, self._pos = [], -1

    def _gehe(self, delta):
        k = self._pos + delta
        if 0 <= k < len(self._verlauf):
            self._pos = k
            self._anzeigen(self._verlauf[k])

    def zeige(self, name):
        if self._pos < 0 or self._verlauf[self._pos] != name:
            self._verlauf = self._verlauf[:self._pos + 1] + [name]
            self._pos = len(self._verlauf) - 1
        self._anzeigen(name)

    def _verweise_faerben(self):
        """HT1: Verweise lesbar machen – das Standardblau war im dunklen Design kaum zu erkennen. Die Markdown-Anzeige kennt die
        Stilvorlage dafür nicht, deshalb wird jedes Verweisstück direkt gefärbt."""
        theme = getattr(self.dlg.parent(), "_theme_gespeichert", None)
        farbe = QColor("#1558b0" if theme is not None and theme() == "hell" else VERWEIS_DUNKEL)
        doc = self.browser.document()
        stellen = []
        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isAnchor():
                    stellen.append((frag.position(), frag.length()))
                it += 1
            block = block.next()
        for pos, laenge in stellen:
            cur = QTextCursor(doc)
            cur.setPosition(pos)
            cur.setPosition(pos + laenge, QTextCursor.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setForeground(farbe)
            cur.mergeCharFormat(fmt)

    def _anzeigen(self, name):
        self.seite = name
        self.browser.document().setDefaultStyleSheet(stylesheet(self.browser.palette()))
        self.browser.setMarkdown(lies_seite(name))
        nachformatieren(self.browser.document())
        self._verweise_faerben()
        titel = titel_der_seite(name)
        self.titel.setText(titel or name)
        self.dlg.setWindowTitle(f"Hilfe – {titel or name}")
        self.zurueck_btn.setEnabled(self._pos > 0)
        self.vor_btn.setEnabled(self._pos < len(self._verlauf) - 1)
        self.inhalt_btn.setEnabled(name != STANDARD)
        self.dlg.show()
        self.dlg.raise_()
        self.dlg.activateWindow()

    def _link(self, url):
        s = url.toString()
        m = re.match(r"^(?:file:.*/)?([\w.\-]+\.md)(?:#.*)?$", s)
        if m and os.path.exists(os.path.join(DOKU_ORDNER, m.group(1))):
            self.zeige(m.group(1))
        elif s.startswith("#"):
            self.browser.scrollToAnchor(s[1:])


def hilfe_oeffnen(win, seite=None):
    """F1: Hilfefenster (ein Fenster je Hauptfenster, wiederverwendet) auf der passenden Seite."""
    h = getattr(win, "_hilfe_fenster_obj", None)
    if h is None:
        h = win._hilfe_fenster_obj = HilfeFenster(win)
        win._hilfe_fenster = h.dlg
    h.zeige(seite or seite_fuer(win))
    return h
