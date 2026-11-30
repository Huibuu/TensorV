"""Auswahl der Lastart (N64, LB1): sortierte Liste statt zwölf gemischter Einträge.

Die Rechenlogik kennt weiter die Lastart-Nummern aus `hilfen.FORCE_TYPES` (Kraft Normal, Kraft Vektor, Druck, Moment, Wege,
Vorspannung, Lagerlast, Fernpunkt-Last, Punkt-/Kantenlast, Betrag + Richtung); gespeicherte Projekte bleiben unverändert (keine
Migration nötig, Kennungen und Texte der Randbedingungen ändern sich nicht). Der Anwender sieht stattdessen

* eine Liste in vier Gruppen (Kräfte und Druck, Momente, Vorgegebene Wege, Sonderfälle) mit sprechenden Namen und
* bei „Kraftkomponenten“ die zusätzliche Wahl „Angriff“: auf der Fläche, auf einer Kante, an einem Punkt oder als Lagerkraft
  (Bohrung) – früher vier getrennte Einträge für denselben Gedanken.

Die ursprüngliche (jetzt unsichtbare) Auswahl `typ` bleibt die einzige Quelle der Lastart; wird sie gesetzt (Menü „Kraft hier“,
Tests, Rückgängig), folgt die sichtbare Liste, und umgekehrt."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox

from src import units as UN
from src.fenster.hilfen import FORCE_ART, FORCE_RICHTUNG_IDX

# (Gruppenname, [(Lastart-Nummer, Anzeigetext ohne Einheit, Hinweis)])
GRUPPEN = (
    ("Kräfte und Druck", (
        (0, "Kraft senkrecht zur Fläche", "Betrag; Richtung: senkrecht zur Fläche (positiv = in die Fläche hinein)."),
        (1, "Kraftkomponenten", "Kraft mit Komponenten in x, y und z. Unter „Angriff“ wählen: Fläche, Kante, Punkt oder Lagerkraft."),
        (FORCE_RICHTUNG_IDX, "Kraft mit Betrag und Richtung", "Betrag und eine Richtung (zwei Punkte, Kante oder Achse); "
                                                               "das Programm rechnet die Komponenten aus."),
        (2, "Druck auf die Fläche", "Flächendruck in MPa (positiv = in die Fläche hinein)."),
    )),
    ("Momente", (
        (3, "Drehmoment um x, y, z", "Moment um die Achsen x, y, z, verteilt auf die gewählte Fläche."),
    )),
    ("Vorgegebene Wege", (
        (4, "Verschiebung senkrecht zur Fläche", "Weg senkrecht zur Fläche vorgeben (statt einer Kraft)."),
        (5, "Verschiebung in x, y, z", "Weg in x, y, z vorgeben; leere Richtung = frei."),
    )),
    ("Sonderfälle", (
        (6, "Schraubenvorspannung", "Vorspannkraft einer Schraube (Schnitt durch den Schaft)."),
        (8, "Kraft an einem Punkt im Raum (Fernpunkt)", "Kraft und Moment an einem Punkt, der starr oder nachgiebig an die "
                                                        "Fläche gekoppelt ist."),
    )),
)
# Angriff der Kraftkomponenten: Lastart-Nummer → Anzeige
ANGRIFFE = ((1, "auf der Fläche", "Die Kraft verteilt sich auf die gewählte Fläche."),
            (10, "auf einer Kante", "Die Kraft greift an der Kante der Fläche an, die dem Klickpunkt am nächsten liegt."),
            (9, "an einem Punkt", "Die Kraft greift am zuletzt angeklickten Punkt der Fläche an."),
            (7, "als Lagerkraft (Bohrung)", "Lagerlast auf der Bohrungswand, kosinusförmig verteilt (Schraube, Bolzen, Welle)."))
ANGRIFF_IDX = tuple(i for i, _t, _h in ANGRIFFE)


def lastart_name(idx):
    """Sprechender Name der Lastart `idx` für Meldungen (Gruppen/Angriff zusammengeführt)."""
    for _g, eintraege in GRUPPEN:
        for i, t, _h in eintraege:
            if i == idx:
                return t
    for i, t, _h in ANGRIFFE:
        if i == idx:
            return "Kraftkomponenten, " + t
    return str(idx)


class LastartAuswahl:
    """Baut die sichtbaren Zeilen „Lastart“ und „Angriff“ in `layout` (QFormLayout) und hält sie mit `typ` synchron."""

    def __init__(self, typ, layout, erlaubt, beschriftung="Lastart:"):
        self.typ = typ
        self.layout = layout
        self.erlaubt = set(erlaubt)
        self._sperre = False
        parent = layout.parentWidget()
        if parent is not None:
            typ.setParent(parent)                       # bleibt Kind des Fensters (Tests/Suche), aber unsichtbar
        typ.hide()
        self.art = QComboBox()
        m = QStandardItemModel(self.art)
        for gruppe, eintraege in GRUPPEN:
            sichtbar = [(i, t, h) for i, t, h in eintraege if i in self.erlaubt or (i == 1 and self.erlaubt & set(ANGRIFF_IDX))]
            if not sichtbar:
                continue
            kopf = QStandardItem(gruppe)
            kopf.setFlags(Qt.NoItemFlags)
            f = QFont()
            f.setBold(True)
            kopf.setFont(f)
            m.appendRow(kopf)
            for i, t, h in sichtbar:
                it = QStandardItem("    " + t + self._einheit(i, t))
                it.setData(i, Qt.UserRole)
                it.setToolTip(h)
                m.appendRow(it)
        self.art.setModel(m)
        self.angriff = QComboBox()
        for i, t, h in ANGRIFFE:
            if i in self.erlaubt:
                self.angriff.addItem(t, i)
                self.angriff.setItemData(self.angriff.count() - 1, h, Qt.ToolTipRole)
        layout.addRow(beschriftung, self.art)
        layout.addRow("Angriff:", self.angriff)
        self.art.destroyed.connect(lambda *_: self._typ_aufraeumen())      # die unsichtbare Auswahl lebt nicht länger als die sichtbare
        self.art.currentIndexChanged.connect(self._art_gewaehlt)
        self.angriff.currentIndexChanged.connect(self._angriff_gewaehlt)
        typ.currentIndexChanged.connect(self._von_typ)
        self._von_typ()

    def _typ_aufraeumen(self):
        try:
            self.typ.deleteLater()
        except RuntimeError:                            # schon gelöscht
            pass

    @staticmethod
    def _einheit(i, text):
        if i in (6, 8) or text.endswith(")"):
            return ""
        return f" ({UN.einheit(FORCE_ART[i])})" if 0 <= i < len(FORCE_ART) else ""

    # ---- Anwender wählt
    def _logisch(self):
        """Lastart-Nummer aus den beiden sichtbaren Auswahlen."""
        d = self.art.currentData(Qt.UserRole)
        if d == 1 and self.angriff.count():
            a = self.angriff.currentData()
            return int(a) if a is not None else 1
        return int(d) if d is not None else 0

    def _art_gewaehlt(self, *_):
        if self._sperre:
            return
        self._zeige_angriff()
        self._an_typ()

    def _angriff_gewaehlt(self, *_):
        if self._sperre:
            return
        self._an_typ()

    def _an_typ(self):
        i = self._logisch()
        k = i
        if 0 <= k < self.typ.count() and self.typ.currentIndex() != k:
            self._sperre = True
            try:
                self.typ.setCurrentIndex(k)         # löst die Reaktionen des Fensters (Felder, Vorschau) aus
            finally:
                self._sperre = False

    # ---- Lastart wird von außen gesetzt
    def _von_typ(self, *_):
        if self._sperre:
            return
        i = self.typ.currentIndex()
        self._sperre = True
        try:
            ziel = 1 if i in ANGRIFF_IDX else i
            for r in range(self.art.count()):
                if self.art.itemData(r, Qt.UserRole) == ziel:
                    self.art.setCurrentIndex(r)
                    break
            if i in ANGRIFF_IDX:
                k = self.angriff.findData(i)
                if k >= 0:
                    self.angriff.setCurrentIndex(k)
        finally:
            self._sperre = False
        self._zeige_angriff()

    def _zeige_angriff(self):
        from src.fenster.randbedingungen import zeile_zeigen
        zeile_zeigen(self.layout, self.angriff, self.art.currentData(Qt.UserRole) == 1 and self.angriff.count() > 0)
