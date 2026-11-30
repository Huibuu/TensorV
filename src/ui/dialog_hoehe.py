"""Dialoge nie höher als der Bildschirm (UI2, Doku 59 N33).

Ein Dialog, dessen Inhalt höher ist als der nutzbare Bildschirm (z. B. 1080 px bei 125 % Skalierung), bekommt beim Öffnen
einen Scrollbereich um den Inhalt; die Knopfreihe (OK/Abbrechen) bleibt unten fest sichtbar. Dialoge, die ohnehin
passen, bleiben unverändert. Eingebaut wird das über einen Ereignisfilter der Anwendung (`installiere`), damit es für alle
eigenen Dialoge gilt, ohne jeden einzeln umzubauen. Eingebaute Qt-Dialoge (Dateiauswahl, Meldungen) bleiben unberührt.
"""
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QScrollArea, QVBoxLayout,
                               QWidget)

RAND = 48            # Platz für Titelleiste, Taskleiste-Reste und Fensterrahmen (Pixel)


def verfuegbare_hoehe(w):
    """Nutzbare Bildschirmhöhe (ohne Taskleiste) des Bildschirms, auf dem das Fenster liegt."""
    try:
        scr = (w.screen() if w is not None else None) or QApplication.primaryScreen()
        return int(scr.availableGeometry().height())
    except Exception:                                                     # noqa: BLE001
        return 1080


class _Scroll(QScrollArea):
    """Scrollbereich, dessen Wunschgröße der Inhalt ist, aber nie höher als der Bildschirm."""

    def __init__(self, parent, inhalt, max_h):
        super().__init__(parent)
        self._max_h = max_h
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(inhalt)

    def sizeHint(self):
        sh = self.widget().sizeHint()
        return QSize(sh.width() + (self.verticalScrollBar().sizeHint().width() if self.verticalScrollBar() else 0) + 4,
                     min(sh.height() + 2, self._max_h))

    def minimumSizeHint(self):
        return QSize(200, 120)


def _widgets_umhaengen(layout, neu_eltern):
    """Alle Widgets eines (verschachtelten) Layouts an `neu_eltern` hängen; ausdrücklich versteckte bleiben versteckt."""
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it is None:
            continue
        w = it.widget()
        if w is not None:
            versteckt = w.testAttribute(Qt.WA_WState_ExplicitShowHide) and w.testAttribute(Qt.WA_WState_Hidden)
            w.setParent(neu_eltern)
            w.setVisible(not versteckt)
        elif it.layout() is not None:
            _widgets_umhaengen(it.layout(), neu_eltern)


def in_scroll_packen(dlg):
    """Inhalt von `dlg` in einen Scrollbereich legen, die Knopfreihe unten stehen lassen. True, wenn umgebaut."""
    lay = dlg.layout()
    if lay is None or getattr(dlg, "_scroll_gepackt", False):
        return False
    knoepfe = []
    inhalt_items = []
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None and isinstance(w, QDialogButtonBox) and w.parent() is dlg:
            knoepfe.append(it)
        else:
            inhalt_items.append(it)
    cont = QWidget()
    # UI3: ein waagrechtes Hauptlayout (Geometriefenster: Bedienspalte | 3D-Ansicht) bleibt waagrecht – sonst rutschte die
    # 3D-Ansicht unter die Bedienspalte und der Dialog war doppelt so hoch (Anwender, Bild „Geometrie anpassen“)
    rechts = []
    if isinstance(lay, QHBoxLayout):                     # nur die Bedienspalte(n) rollen, Widgets wie die 3D-Ansicht bleiben stehen
        ia_ = getattr(getattr(dlg, "plotter", None), "interactor", None)
        rechts = [it for it in inhalt_items if ia_ is not None and it.widget() is ia_]
        if rechts:
            inhalt_items = [it for it in inhalt_items if it not in rechts]
    cl = QVBoxLayout(cont)
    m = lay.contentsMargins()
    cl.setContentsMargins(m.left(), m.top(), m.right(), 0 if knoepfe else m.bottom())
    cl.setSpacing(lay.spacing() if lay.spacing() >= 0 else 6)
    for it in inhalt_items:
        cl.addItem(it)
        if it.widget() is not None:
            _widgets_umhaengen_widget = it.widget()
            v_ = _widgets_umhaengen_widget.testAttribute(Qt.WA_WState_ExplicitShowHide) and                 _widgets_umhaengen_widget.testAttribute(Qt.WA_WState_Hidden)
            _widgets_umhaengen_widget.setParent(cont)
            _widgets_umhaengen_widget.setVisible(not v_)
        elif it.layout() is not None:
            _widgets_umhaengen(it.layout(), cont)
    max_h = max(300, verfuegbare_hoehe(dlg) - RAND - (60 if knoepfe else 0))
    sa = _Scroll(dlg, cont, max_h)
    lay.addWidget(sa, 0 if rechts else 1)
    for it in rechts:
        if it.widget() is not None:
            lay.addWidget(it.widget(), 1)
        else:
            lay.addItem(it)
    for it in knoepfe:
        lay.addItem(it)
    dlg._scroll_gepackt = True
    dlg._scroll_bereich = sa
    # TR3: Dialoge mit 3D-Ansicht (Geometriefenster, Modell tauschen): Im Rollbereich bekommt die Ansicht sonst Höhe 0
    # (kleiner Bildschirm, im Test Offscreen 800 x 600) – keine Fläche anklickbar. Mindesthöhe, der Rest rollt.
    ia = getattr(getattr(dlg, "plotter", None), "interactor", None)
    if ia is not None and hasattr(ia, "setMinimumHeight"):
        ia.setMinimumHeight(300)
    return True


def hoehe_anpassen(dlg):
    """Zu hohen Dialog umbauen und auf den Bildschirm setzen."""
    if dlg is None or dlg.layout() is None:
        return False
    avail = verfuegbare_hoehe(dlg) - RAND
    if not getattr(dlg, "_scroll_gepackt", False):
        if dlg.sizeHint().height() <= avail:
            return False
        if not in_scroll_packen(dlg):
            return False
    dlg.setMaximumHeight(avail)
    dlg.layout().invalidate()
    if dlg.height() > avail:
        dlg.resize(dlg.width(), min(avail, max(dlg.minimumSizeHint().height(), dlg.sizeHint().height())))
    scr = dlg.screen() or QApplication.primaryScreen()
    if scr is not None:
        g = scr.availableGeometry()
        fg = dlg.frameGeometry()
        if fg.bottom() > g.bottom() or fg.top() < g.top():
            dlg.move(dlg.x(), max(g.top(), g.bottom() - fg.height() + 1))
    return True


def _breite_sichern(dlg):
    """Wegen der senkrechten Rollleiste darf der Inhalt nicht seitlich abgeschnitten werden: Dialog entsprechend breiter."""
    sa = getattr(dlg, "_scroll_bereich", None)
    if sa is None:
        return
    m = dlg.layout().contentsMargins()
    sb = sa.verticalScrollBar().sizeHint().width() if sa.verticalScrollBar().isVisible() else 0
    need = sa.widget().minimumSizeHint().width() + sb + m.left() + m.right() + 4
    if dlg.width() < need:
        if dlg.maximumWidth() < need:
            dlg.setMaximumWidth(need)
        dlg.resize(need, dlg.height())


def _nachziehen(dlg):
    """Hat das Layout den Dialog nach dem Öffnen wieder größer gemacht als der Bildschirm, zurücksetzen."""
    try:
        if dlg is None or not dlg.isVisible() or not getattr(dlg, "_scroll_gepackt", False):
            return
        avail = verfuegbare_hoehe(dlg) - RAND
        if dlg.height() > avail:
            dlg.resize(dlg.width(), avail)
        _breite_sichern(dlg)
        scr = dlg.screen()
        if scr is not None:
            g = scr.availableGeometry()
            fg = dlg.frameGeometry()
            if fg.bottom() > g.bottom() or fg.top() < g.top():
                dlg.move(dlg.x(), max(g.top(), g.bottom() - fg.height() + 1))
    except RuntimeError:                                                  # Dialog schon gelöscht
        pass


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QDialog) and obj.isWindow():
            mod = type(obj).__module__ or ""
            if type(obj) is QDialog or not mod.startswith("PySide6"):     # eigene Dialoge, nicht Datei-/Meldungsdialoge
                try:
                    hoehe_anpassen(obj)
                    QTimer.singleShot(0, lambda d=obj: _nachziehen(d))       # nach dem ersten Layoutlauf noch einmal
                except Exception:                                         # noqa: BLE001 – darf das Öffnen nie verhindern
                    pass
        return False


_filter = None


def installiere(app=None):
    """Ereignisfilter einmal pro Anwendung installieren."""
    global _filter
    app = app or QApplication.instance()
    if app is None or _filter is not None:
        return
    _filter = _Filter(app)
    app.installEventFilter(_filter)
