"""Darstellung des Modellbaums (FEM-Assistent) mit Icons statt Kästchen (UA5, U52, dokumentation/34_ui.md).

Je Art ein Icon (Bauteil, Werkstoff, Lager, Kraft, Moment, Druck, Verschiebung, Temperatur, Kontakt, Ergebnis …). Bei Einträgen
mit Haken ersetzt das Icon das Kästchen: farbig = sichtbar/aktiv, grau und durchgestrichen = aus; ein Klick auf das Icon schaltet
den Haken (der Datenwert `CheckStateRole` bleibt derselbe, alles Bisherige – `checkState`, `itemChanged` – funktioniert weiter).
Einträge ohne Icon-Zuordnung behalten das gewohnte Kästchen. Unterpunkte eines Bauteils (Werkstoff, Lager, Lasten) sind um
`EINZUG` Pixel eingerückt – als leerer Rand im Icon, damit die Auswahlfläche der Zeile ganz bleibt."""
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

from src.ui.icons import BAUM_ICON_GROESSE, baum_icon
from src.ui.load_case_table import VectorCellDelegate

SCHLUESSEL_ROLLE = Qt.UserRole + 1              # QStandardItem.setData(wert) legt den Schlüssel in dieser Rolle ab
EINZUG = 16


def haken_an(index):
    """Zustand des Hakens: True = an, False = aus, None = kein Haken. (Je nach Qt-Anbindung kommt Zahl oder Aufzählung.)"""
    wert = index.data(Qt.CheckStateRole)
    if wert is None:
        return None
    return int(getattr(wert, "value", wert)) != 0


class BaumDelegate(VectorCellDelegate):
    """`icon_fuer(index)` liefert (Icon-Name, Farbe, Einzug) oder None (dann gewohntes Kästchen)."""

    def __init__(self, parent, icon_fuer, text_fuer=None):
        super().__init__(parent)
        self.icon_fuer = icon_fuer
        self.text_fuer = text_fuer                     # SL1: (Index) -> Kurztext oder None (Kontakt: „Art, anderes Bauteil“)

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.column() != 0:
            return
        schl = str(index.data(SCHLUESSEL_ROLLE) or "")
        if schl.startswith(("bc_", "contact_", "kontaktref_")) and schl != "contact_result":     # SL1: Kurztext, der lange Text steht im Tooltip
            from src.fenster.hilfen import baum_kurztext
            kurz = self.text_fuer(index) if self.text_fuer is not None else None
            option.text = kurz if kurz else baum_kurztext(option.text)
        spez = self.icon_fuer(index)
        if spez is None:
            return
        name, farbe, einzug = spez
        pruefbar = bool(index.flags() & Qt.ItemIsUserCheckable)
        aus = pruefbar and haken_an(index) is False
        option.features &= ~QStyleOptionViewItem.HasCheckIndicator
        option.features |= QStyleOptionViewItem.HasDecoration
        option.icon = baum_icon(name, farbe, aus, einzug)
        option.decorationSize = QSize(BAUM_ICON_GROESSE + einzug, BAUM_ICON_GROESSE)

    def editorEvent(self, event, model, option, index):
        """Klick auf das Icon eines Eintrags mit Haken schaltet den Haken; alles andere (Zeile wählen, Leertaste) wie gewohnt."""
        if (index.column() == 0 and index.flags() & Qt.ItemIsUserCheckable and index.flags() & Qt.ItemIsEnabled
                and event.type() in (QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick)):
            spez = self.icon_fuer(index)
            if spez is not None and event.button() == Qt.LeftButton:
                opt = QStyleOptionViewItem(option)
                self.initStyleOption(opt, index)
                widget = opt.widget
                stil = widget.style() if widget is not None else None
                if stil is not None:
                    rect = stil.subElementRect(QStyle.SE_ItemViewItemDecoration, opt, widget)
                    rect.setLeft(rect.left() + spez[2])
                    if rect.contains(event.position().toPoint()):
                        if event.type() == QEvent.MouseButtonRelease:
                            neu = Qt.Unchecked if haken_an(index) else Qt.Checked
                            model.setData(index, neu, Qt.CheckStateRole)
                        return True
        return super().editorEvent(event, model, option, index)
