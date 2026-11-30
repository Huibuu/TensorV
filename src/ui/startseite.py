"""U12: Startseite – zuletzt geöffnete Projekte und Beispielprojekte als Kacheln (erscheint, solange kein Modell geladen ist).

v5.1.0 (UI1): Kacheln mit Vorschaubild, Name, Ordner und Änderungsdatum in einem Scrollbereich. Der Scrollbereich hält die
Mindestgröße der Seite klein (die alte Liste meldete nach dem Laden 1656 × 984 und machte das Fenster größer als den Bildschirm)."""
import datetime
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

VORSCHAU_BREITE = 220
VORSCHAU_HOEHE = 130
KACHEL_BREITE = 250
LOGO_PFAD = os.path.join(os.path.dirname(__file__), "..", "data", "tensorv_logo.png")      # Anwenderwunsch
LOGO_GROESSE = 112


def vorschau_pfad(projektdatei):
    """Vorschaubild neben der Projektdatei: <Name>_vorschau.png."""
    return os.path.splitext(projektdatei)[0] + "_vorschau.png"


REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
BEISPIELE = [
    ("Lochplatte", "Platte mit Bohrung unter Zug – einfacher Einstieg", os.path.join(REPO, "beispiele", "lochplatte", "Lochplatte.json")),
    ("Komplex", "Baugruppe mit mehreren Lasten und Kontakten", os.path.join(REPO, "beispiele", "komplex", "Testfile_Komplex.json")),
    ("Kragträger (Topologie)", "Kragträger für die Topologieoptimierung",
     os.path.join(REPO, "beispiele", "kragtraeger_topologie", "Topologie_Kragtraeger.json")),
]


def vorlagen_im_ordner():
    """Vorlagen für typische Fälle (UX1, Vorschlag 5): jeder Ordner `beispiele/<Fall>/` mit einer `beispiel.json` (Felder „name“,
    „kurz“) und der Projektdatei `<name>.json` daneben erscheint als Kachel – Kontakte, Lasten, Lastschritte und Netz sind dort
    schon vorbelegt. Neue Beispiele (Schnapphaken, Schraube mit Vorspannung, Presssitz, Biegebalken) brauchen nur diese zwei Dateien."""
    import json
    out = []
    wurzel = os.path.join(REPO, "beispiele")
    if not os.path.isdir(wurzel):
        return out
    for ordner in sorted(os.listdir(wurzel)):
        meta = os.path.join(wurzel, ordner, "beispiel.json")
        try:
            with open(meta, encoding="utf-8") as f:
                m = json.load(f)
            name = str(m.get("name") or ordner)
            projekt = os.path.join(wurzel, ordner, name + ".json")
            if os.path.exists(projekt):
                out.append((name, str(m.get("kurz") or "Vorlage"), projekt))
        except (OSError, ValueError):
            continue
    return out


def vorhandene_beispiele():
    liste = [(n, b, p) for n, b, p in BEISPIELE if os.path.exists(p)]
    bekannt = {os.path.normcase(os.path.abspath(p)) for _, _, p in liste}
    return liste + [e for e in vorlagen_im_ordner() if os.path.normcase(os.path.abspath(e[2])) not in bekannt]


def datum_text(pfad):
    """Änderungsdatum der Projektdatei als „27.10.2026“ (leer, wenn nicht lesbar)."""
    try:
        return datetime.datetime.fromtimestamp(os.path.getmtime(pfad)).strftime("%d.%m.%Y")
    except OSError:
        return ""


class _KuerzLabel(QLabel):
    """Einzeiliges Label, das zu langen Text in der Mitte mit „…“ kürzt (kein Einfluss auf die Mindestbreite)."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._voll = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setToolTip(text)
        self._kuerzen()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._kuerzen()

    def _kuerzen(self):
        self.setText(QFontMetrics(self.font()).elidedText(self._voll, Qt.ElideMiddle, max(self.width(), 40)))


class Kachel(QFrame):
    """Eine anklickbare Karte: Vorschaubild, Titel, Untertitel, Datum. Klick sendet `angeklickt`."""
    angeklickt = Signal()

    def __init__(self, titel, untertitel, pfad, datum="", parent=None):
        super().__init__(parent)
        self.setObjectName("Kachel")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(KACHEL_BREITE)
        self.setToolTip(pfad)
        self.setFocusPolicy(Qt.StrongFocus)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(4)
        self.bild = QLabel()
        self.bild.setObjectName("KachelBild")
        self.bild.setAlignment(Qt.AlignCenter)
        self.bild.setFixedSize(VORSCHAU_BREITE, VORSCHAU_HOEHE)
        pm = QPixmap(vorschau_pfad(pfad))
        if not pm.isNull():
            self.bild.setPixmap(pm.scaled(VORSCHAU_BREITE, VORSCHAU_HOEHE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.bild.setText("kein Vorschaubild")
        v.addWidget(self.bild, 0, Qt.AlignHCenter)
        t = _KuerzLabel(titel)
        t.setObjectName("KachelTitel")
        v.addWidget(t)
        # UB3 (N176): Beschreibung mehrzeilig und vollständig lesbar, nicht in der Mitte gekürzt.
        u = QLabel(untertitel)
        u.setObjectName("KachelText")
        u.setWordWrap(True)
        u.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        u.setToolTip(untertitel)
        v.addWidget(u)
        if datum:
            d = QLabel(datum)
            d.setObjectName("KachelText")
            v.addWidget(d)
        self.pfad = pfad

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.angeklickt.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.angeklickt.emit()
        else:
            super().keyPressEvent(e)

    def click(self):
        self.angeklickt.emit()


class _KachelFeld(QWidget):
    """Kacheln in einem Raster, dessen Spaltenzahl sich der Breite anpasst."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gitter = QGridLayout(self)
        self._gitter.setContentsMargins(0, 0, 0, 0)
        self._gitter.setSpacing(14)
        self._gitter.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.kacheln = []
        self._spalten = 0

    def setze(self, kacheln):
        for k in self.kacheln:
            k.setParent(None)
            k.deleteLater()
        self.kacheln = list(kacheln)
        self._spalten = 0
        self._anordnen(force=True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._anordnen()

    def _anordnen(self, force=False):
        breite = max(self.width(), KACHEL_BREITE)
        spalten = max(1, (breite + 14) // (KACHEL_BREITE + 14))
        if spalten == self._spalten and not force:
            return
        self._spalten = spalten
        for i, k in enumerate(self.kacheln):
            self._gitter.addWidget(k, i // spalten, i % spalten)


class StartSeite(QWidget):
    """Seite mit „CAD importieren“, „Projekt öffnen“, Kacheln der letzten Projekte und der Beispiele."""
    importieren = Signal()
    oeffnen = Signal()
    projekt = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StartSeite")
        aussen = QVBoxLayout(self)
        aussen.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        aussen.addWidget(self._scroll)
        self._inhalt = None
        self.projekt_knoepfe = []
        self.vorschau_labels = []
        self.setStyleSheet("""
            QFrame#Kachel { background: rgba(128,128,128,0.14); border: 1px solid rgba(128,128,128,0.35); border-radius: 8px; }
            QFrame#Kachel:hover, QFrame#Kachel:focus { background: rgba(0,122,204,0.22); border: 1px solid #007acc; }
            QLabel#KachelBild { background: rgba(0,0,0,0.25); border-radius: 4px; color: #888888; }
            QLabel#KachelTitel { font-size: 14px; font-weight: bold; background: transparent; }
            QLabel#KachelText { color: #909090; font-size: 11px; background: transparent; }
        """)

    def aufbauen(self, zuletzt):
        """Inhalt neu bilden; zuletzt = Liste vorhandener Projektdateien (neueste zuerst)."""
        inhalt = QWidget()
        lay = QVBoxLayout(inhalt)
        lay.setContentsMargins(50, 36, 50, 36)
        lay.setSpacing(10)
        kopf = QWidget()
        kl = QHBoxLayout(kopf)
        kl.setContentsMargins(0, 0, 0, 0)
        logo = QLabel()
        logo.setPixmap(QPixmap(LOGO_PFAD).scaled(LOGO_GROESSE, LOGO_GROESSE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        kl.addWidget(logo)
        t = QLabel("TensorV")
        t.setStyleSheet("font-size: 32px; font-weight: bold;")
        kl.addWidget(t)
        kl.addStretch(1)
        lay.addWidget(kopf)
        lay.addWidget(QLabel("Modell importieren oder ein Projekt öffnen. Hilfe: F1."))
        zeile = QWidget()
        hl = QHBoxLayout(zeile)
        hl.setContentsMargins(0, 0, 0, 0)
        b1 = QPushButton("CAD-Modell importieren …")
        b1.setObjectName("PrimaryButton")
        b1.clicked.connect(lambda *_: self.importieren.emit())
        b2 = QPushButton("Projekt öffnen …")
        b2.clicked.connect(lambda *_: self.oeffnen.emit())
        hl.addWidget(b1)
        hl.addWidget(b2)
        hl.addStretch(1)
        lay.addWidget(zeile)
        self.knopf_import, self.knopf_oeffnen = b1, b2

        self.projekt_knoepfe = []
        self.vorschau_labels = []
        gruppen = (("Zuletzt geöffnet", [(os.path.splitext(os.path.basename(p))[0] or os.path.basename(p),
                                         (os.path.basename(os.path.dirname(p)) or p), p) for p in zuletzt], True),
                   ("Beispiele", vorhandene_beispiele(), False))
        for titel, eintraege, mit_datum in gruppen:
            h = QLabel(titel)
            h.setStyleSheet("font-size: 16px; font-weight: bold; margin-top: 14px;")
            lay.addWidget(h)
            if not eintraege:
                lay.addWidget(QLabel("(noch keine)"))
                continue
            feld = _KachelFeld()
            kacheln = []
            for name, text, pfad in eintraege:
                k = Kachel(name, text, pfad, datum_text(pfad) if mit_datum else "")
                k.angeklickt.connect(lambda p=pfad: self.projekt.emit(p))
                kacheln.append(k)
                self.projekt_knoepfe.append((titel, pfad, k))
                self.vorschau_labels.append((pfad, k.bild))
            feld.setze(kacheln)
            lay.addWidget(feld)
        lay.addStretch(1)
        alt = self._scroll.takeWidget()
        self._scroll.setWidget(inhalt)
        if alt is not None:
            alt.deleteLater()
        self._inhalt = inhalt
