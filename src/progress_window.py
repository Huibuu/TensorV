"""
Fortschrittsfenster für Voxelisierung, Solver und Ergebnisanzeige.

- aktuelle Phase + Gesamtzeit
- Live-Diagramm des relativen Residuums über die PCG-Iterationen (log. Achse)
- Verlauf der Topologieoptimierung mit blassen „Geisterlinien“ der letzten Rechnungen dieser Sitzung (ab v4.2.21)
- Zeitbilanz je Phase

Aktualisiert die Oberfläche höchstens ~5x pro Sekunde (QApplication.processEvents), damit das Programm während
langer Rechnungen bedienbar bleibt, ohne die Rechnung spürbar zu bremsen.

Ab v4.2.21: Legende neben dem Titel, Achsenbeschriftung „Iteration“ direkt unter der Achse, Diagramme wahlweise über-
oder nebeneinander (Wahl wird gemerkt), Restzeit der Topologie aus der mittleren Iterationsdauer, Knöpfe „Abbrechen“
und „Beenden und letzte Lösung übernehmen“ (steuerung()).
"""
import time

from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QTableWidget,
                               QTableWidgetItem, QHeaderView, QPushButton, QProgressBar, QCheckBox)

from src.ui import haenger_anzeige
from src.ui.diagramm import Diagramm

GEISTER_MAX = 10          # so viele frühere Rechnungen als blasse Linien (je Sitzung, nicht über den Programmstart hinaus)
_VERLAEUFE = []           # Verläufe der Topologierechnungen dieser Sitzung: {"titel", "c", "change", "grau"} (Punktlisten)
ZIEL_LEGENDE = "Ziel 1e-5 = Zwischenrunde, 1e-8 = Endrunde"     # UA8/U116 (R14 aus RK1)
TOPO_FARBEN = (("c", "Nachgiebigkeit / Start", QColor(30, 100, 200)),
               ("change", "größte Dichteänderung", QColor(220, 120, 20)),
               ("grau", "Grauanteil (Dichte 0,1…0,9)", QColor(110, 110, 110)))


def _einstellungen():
    from src import appdaten
    return appdaten.einstellungen()


def _einstellung(name, standard=False):
    try:
        v = _einstellungen().value(name, standard)
        return v in (True, "true", "1", 1)
    except Exception:                                    # noqa: BLE001
        return standard


def _einstellung_setzen(name, wert):
    try:
        _einstellungen().setValue(name, bool(wert))
    except Exception:                                    # noqa: BLE001
        pass


class _Kopf(QWidget):
    """Titel mit der Legende direkt daneben (statt Titel oben und Legende darunter/daneben im Diagramm)."""

    def __init__(self, titel, eintraege):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.setSpacing(12)
        t = QLabel(titel)
        t.setStyleSheet("font-weight: bold;")
        lay.addWidget(t)
        for name, farbe, strich in eintraege:
            lab = QLabel(f"<span style='color:{farbe.name()};'>{'╌╌' if strich else '━━'}</span> {name}")
            lab.setStyleSheet("font-size: 9pt;")
            lay.addWidget(lab)
        lay.addStretch(1)


def _diagramm(y_log=False, dateiname="verlauf"):
    """Live-Diagramm ohne Titel/Legende/Achsentitel und mit knappen Rändern (die Überschrift steht in _Kopf);
    feste Achsenführung durch das Fenster (keine Mausverschiebung), Rechtsklick: Bild/CSV."""
    dia = Diagramm(y_log=y_log, legende=False, maus=False, dateiname=dateiname)
    dia.x_ganzzahl()
    dia.setMinimumHeight(170)
    dia.setMinimumWidth(240)
    return dia


def _kasten(kopf, view, x_text):
    """Kopfzeile, Diagramm und darunter „Iteration“ – eng an der Achse."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addWidget(kopf)
    lay.addWidget(view, 1)
    lab = QLabel(x_text)
    lab.setAlignment(Qt.AlignHCenter)
    lab.setStyleSheet("font-size: 9pt; margin: 0; padding: 0;")
    lay.addWidget(lab)
    return w


def zeit_text(s):
    """Dauer lesbar: „45 s“, „7 min 30 s“, „1 h 05 min“."""
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {(s % 3600) // 60:02d} min"


class RechnungAbgebrochen(BaseException):
    """Wird aus dem Fortschrittsfenster geworfen, wenn der Nutzer „Rechnung abbrechen“ drückt (M13). Bewusst von
    BaseException abgeleitet: ein `except Exception` im Solver (z. B. Multigrid-Rückfall) darf den Abbruch nicht schlucken."""


class SolveProgress(QWidget):
    UPDATE_INTERVAL = 0.2   # s

    def __init__(self, parent=None, title="Berechnung"):
        super().__init__(parent)
        self.setWindowTitle(title)
        # bewusst NICHT 'immer im Vordergrund': das Fenster durfte Rückfragen (z.B. Speicherwarnung) verdecken
        # self.setModal(False)
        self.resize(700, 640)
        lay = QVBoxLayout(self)

        self.studie_label = QLabel("")           # Konvergenzstudie: „Stufe 2 von 3 …“ (sonst unsichtbar)
        self.studie_label.setStyleSheet("color: #1f77ff; font-weight: bold;")
        self.studie_label.setVisible(False)
        lay.addWidget(self.studie_label)
        self.phase_label = QLabel("Rechnung startet …")
        self.phase_label.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.time_label = QLabel("")
        top = QHBoxLayout()
        top.addWidget(self.phase_label, 1)
        top.addWidget(self.time_label)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)          # unbestimmt, bis eine Phase einen Fortschritt meldet
        self.bar.setMaximumHeight(14)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.rest_label = QLabel("")     # Restzeit der Topologie (aus der mittleren Iterationsdauer)
        self.rest_label.setStyleSheet("color: gray;")
        self.rest_label.setVisible(False)
        lay.addWidget(self.rest_label)
        self._ueb = haenger_anzeige.Ueberwachung(self, title, gpu=True)      # PR9: „Keine Meldung seit …“, Hängerwächter
        lay.addWidget(self._ueb.label)

        # Steuerung der Topologie: Abbrechen / Beenden und letzte Lösung übernehmen (erst mit steuerung() sichtbar)
        self.abbruch = None
        self.steuer_box = QWidget()
        sl = QHBoxLayout(self.steuer_box)
        sl.setContentsMargins(0, 0, 0, 0)
        self.abbrechen_btn = QPushButton("Abbrechen")
        self.abbrechen_btn.setToolTip("Nach der laufenden Iteration anhalten, letzte Lösung anzeigen, Zwischenstand behalten\n"
                                      "(Fortsetzen möglich; „Leeren“ im Topologie-Menü verwirft ihn).")
        self.beenden_btn = QPushButton("Beenden und letzte Lösung übernehmen")
        self.beenden_btn.setToolTip("Nach der laufenden Iteration anhalten und mit der letzten Lösung wie nach dem\n"
                                    "regulären Ende weiterarbeiten (Form, Kontrollrechnung, Glättung) – sinnvoll, wenn sich\n"
                                    "in den letzten Iterationen kaum noch etwas ändert.")
        self.abbrechen_btn.clicked.connect(lambda: self._anhalten("abbrechen"))
        self.beenden_btn.clicked.connect(lambda: self._anhalten("beenden"))
        sl.addWidget(self.abbrechen_btn)
        sl.addWidget(self.beenden_btn)
        sl.addStretch(1)
        self.steuer_box.setVisible(False)
        lay.addWidget(self.steuer_box)

        # Harter Abbruch der normalen Rechnung (M13): PCG, Kontaktschleife und Lastfälle melden über iteration/step/stage
        self.hart_scharf = False
        self.hart_angefordert = False
        self.hart_box = QWidget()
        hl = QHBoxLayout(self.hart_box)
        hl.setContentsMargins(0, 0, 0, 0)
        self.hart_btn = QPushButton("Rechnung abbrechen")
        self.hart_btn.setToolTip("Hält die Rechnung bei der nächsten PCG-/Kontakt-Iteration an. Es bleibt kein halbes\n"
                                 "Ergebnis zurück; das Modell bleibt unverändert, die Rechnung kann neu gestartet werden.")
        self.hart_btn.clicked.connect(self._hart_anhalten)
        hl.addWidget(self.hart_btn)
        hl.addStretch(1)
        self.hart_box.setVisible(False)
        lay.addWidget(self.hart_box)

        # Konvergenzdiagramm
        self.pcg_view = _diagramm(y_log=True, dateiname="pcg_konvergenz")
        self.series = self.pcg_view.linie("rel. Residuum", "#1f77b4", breite=2.0)
        self.tol_series = self.pcg_view.linie(ZIEL_LEGENDE, "#dc3c3c", breite=1.0, strich=True)
        self.pcg_view.bereich(x=(0, 10), y=(1e-7, 1.0))
        self.pcg_box = _kasten(_Kopf("Konvergenz des Solvers (PCG)",
                                     [("rel. Residuum", QColor("#1f77b4"), False),
                                      (ZIEL_LEGENDE, QColor(220, 60, 60), True)]),
                               self.pcg_view, "Iteration")

        # Verlauf der Topologieoptimierung je Iteration (erst sichtbar, wenn verlauf() gerufen wird; ab v4.2.14)
        self.topo_series = {}
        self.topo_ghosts = []                            # blasse Linien früherer Rechnungen
        self.topo_view = _diagramm(dateiname="topologie_verlauf")
        self.topo_view.bereich(x=(0, 10), y=(0, 1.0))
        self._geister_zeichnen()
        for key, name, col in TOPO_FARBEN:
            self.topo_series[key] = self.topo_view.linie(name, col.name(), breite=2.0)
        self.topo_box = _kasten(_Kopf("Verlauf der Topologieoptimierung",
                                      [(n_, c_, False) for _, n_, c_ in TOPO_FARBEN]
                                      + ([("frühere Rechnungen", QColor(170, 170, 170), False)] if self.topo_ghosts else [])),
                                self.topo_view, "Optimierungs-Iteration")
        self.topo_box.setVisible(False)
        self._topo_c0 = None
        self._topo_verlauf = {"c": [], "change": [], "grau": []}

        # Diagramme: über- oder nebeneinander (Wahl bleibt erhalten)
        self.chart_row = QWidget()
        self.chart_lay = QBoxLayout(QBoxLayout.TopToBottom, self.chart_row)
        self.chart_lay.setContentsMargins(0, 0, 0, 0)
        self.chart_lay.addWidget(self.pcg_box, 1)
        self.chart_lay.addWidget(self.topo_box, 1)
        self.neben_cb = QCheckBox("Diagramme nebeneinander")
        self.neben_cb.setChecked(_einstellung("progress/nebeneinander"))
        self.neben_cb.toggled.connect(self._anordnung)
        self.neben_cb.setVisible(False)
        lay.addWidget(self.neben_cb)
        lay.addWidget(self.chart_row, 1)
        self._anordnung(self.neben_cb.isChecked(), merken=False)

        # Zeitbilanz
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Phase", "Dauer"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setMaximumHeight(130)
        lay.addWidget(self.table)
        self.close_btn = QPushButton("Schließen")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.close)
        lay.addWidget(self.close_btn)

        self.t0 = time.time()
        self.phase = None
        self.phase_t0 = self.t0
        self.phases = []          # [(name, dauer)]
        self._last_ui = 0.0
        self._max_iter = 10
        self._min_res = 1.0
        self._max_res = 0.0       # UA8/U116: größtes Residuum im Lauf – Diagramm skaliert mit (nie halb leer)
        self._erwartet = None     # erwartete Iterationen der Topologie (Restzeit)
        self._it_zeiten = []      # Dauer je Optimierungs-Iteration (s)
        self._it_t0 = None
        self._fortsetzung = False
        self.show()
        self._pump(force=True)

    # ------------------------------------------------------------------ Topologie: Steuerung, Zeit, Anordnung
    def steuerung(self, an=True):
        """Knöpfe „Abbrechen“ / „Beenden und letzte Lösung übernehmen“ zeigen (Topologie)."""
        self.steuer_box.setVisible(bool(an))

    def studie_info(self, text):
        """Kopfzeile der Konvergenzstudie (Stufe i von n) über der Phase."""
        self.studie_label.setText(text)
        self.studie_label.setVisible(bool(text))

    def abbrechbar(self, an=True):
        """Knopf „Rechnung abbrechen“ zeigen und scharf schalten (an) bzw. aus (aus: kein Abbruch mehr möglich, z. B.
        während der Ergebnisanzeige)."""
        self.hart_scharf = bool(an)
        self.hart_box.setVisible(bool(an))
        if an:
            self.hart_angefordert = False
            self.hart_btn.setEnabled(True)

    def _hart_anhalten(self):
        self.hart_angefordert = True
        self.hart_btn.setEnabled(False)
        self.rest_label.setText("Breche ab …")
        self.rest_label.setVisible(True)

    def _abbruch_pruefen(self):
        if self.hart_scharf and self.hart_angefordert:
            self.hart_scharf = False
            raise RechnungAbgebrochen()

    def abbruch_modus(self):
        """None = weiter, sonst „abbrechen“ oder „beenden“ (wird von optimize je Iteration abgefragt)."""
        return self.abbruch

    def _anhalten(self, modus):
        self.abbruch = modus
        self.abbrechen_btn.setEnabled(False)
        self.beenden_btn.setEnabled(False)
        self.rest_label.setText("Halte nach der laufenden Iteration an …")
        self.rest_label.setVisible(True)

    def erwartet(self, iterationen):
        """Erwartete Zahl der Optimierungs-Iterationen (für die Restzeit)."""
        self._erwartet = float(iterationen)

    def _anordnung(self, nebeneinander, merken=True):
        self.chart_lay.setDirection(QBoxLayout.LeftToRight if nebeneinander else QBoxLayout.TopToBottom)
        if merken:
            _einstellung_setzen("progress/nebeneinander", nebeneinander)
        if nebeneinander and self.width() < 1000 and self.topo_box.isVisibleTo(self):
            self.resize(1100, self.height())

    def _geister_zeichnen(self):
        """Letzte Rechnungen dieser Sitzung als blasse Linien (Nachgiebigkeit, Dichteänderung, Grauanteil)."""
        for ser in self.topo_ghosts:
            ser.entfernen()
        self.topo_ghosts = []
        for v in _VERLAEUFE[-GEISTER_MAX:]:
            for key, _, col in TOPO_FARBEN:
                ser = self.topo_view.linie("", col.name(), breite=1.0, alpha=55, legende=False, hover=False)
                if v[key]:
                    ser.setze([p[0] for p in v[key]], [p[1] for p in v[key]])
                self.topo_ghosts.append(ser)

    # ------------------------------------------------------------------ API
    def stage(self, name):
        """Neue Phase beginnen (schließt die vorherige in der Zeitbilanz ab)."""
        now = time.time()
        if self.phase is not None:
            self._add_row(self.phase, now - self.phase_t0)
        self.phase, self.phase_t0 = name, now
        self._step_text = None
        self._label_setzen(name)
        self.bar.setRange(0, 0)
        self._pump(force=True)

    def step(self, done=None, total=None, text=None):
        """Fortschritt innerhalb der Phase (optional)."""
        if total:
            self.bar.setRange(0, int(total))
            self.bar.setValue(int(done or 0))
        if text:
            self._step_text = text                       # bleibt bei den PCG-Meldungen stehen (Topologie)
            self._label_setzen(f"{self.phase} – {text}")
        self._pump()

    def stelle(self, text):
        """KR3 (N8): wo die Kontaktrechnung steht („Lastschritt a von n · Teilschritt b von c · Kontaktrunde k von höchstens
        m“) – steht vor der Phase im Fenster und in der Statusleiste des Hauptfensters; None löscht."""
        self._stelle = text or None
        self._label_setzen(self.phase or "")

    def _label_setzen(self, text):
        stelle = getattr(self, "_stelle", None)
        voll = f"{stelle} – {text}" if stelle else text
        self.phase_label.setText(voll)
        try:                                             # Statusleiste des Hauptfensters (falls vorhanden)
            p = self.parent()
            while p is not None and not hasattr(p, "statusBar"):   # eingebettet (Seitenleiste): Hauptfenster suchen
                p = p.parent()
            if p is not None and stelle:
                p.statusBar().showMessage(stelle)
        except Exception:                                # noqa: BLE001 – Anzeige ist Zusatz
            pass

    def iteration(self, it, rel_residual, tol=None):
        """Eine PCG-Iteration melden."""
        if rel_residual and rel_residual > 0:
            if it <= 1:
                self.series.clear()
            self.series.append(it, rel_residual)
            self._max_iter = max(self._max_iter, it + 1)
            self._min_res = min(self._min_res, rel_residual)
            self._max_res = max(self._max_res, rel_residual)
            if tol:
                self.tol_series.setze([0, self._max_iter], [tol, tol])
        st = getattr(self, "_step_text", None)
        self.phase_label.setText(f"{self.phase} – " + (f"{st} – PCG {it}, rel. Residuum {rel_residual:.2e}" if st else
                                                       f"Iteration {it}, rel. Residuum {rel_residual:.2e}"))
        self._pump()

    def verlauf(self, it, c, change, grau, wiederholung=False):
        """Eine Iteration der Topologieoptimierung in die Kurven eintragen: Nachgiebigkeit (relativ zur ersten Iteration),
        größte Dichteänderung und Grauanteil (Anteil der Entwurfszellen mit Dichte zwischen 0,1 und 0,9).
        wiederholung=True: Iteration aus einem früheren Lauf (Fortsetzen) – keine Zeitmessung."""
        if self._topo_c0 is None:
            self._topo_c0 = float(c) if c else 1.0
            self.topo_box.setVisible(True)
            self.neben_cb.setVisible(True)
            self.resize(max(self.width(), 1100 if self.neben_cb.isChecked() else 700), max(self.height(), 800))
        if it <= 1:
            for ser in self.topo_series.values():
                ser.clear()
            self._topo_verlauf = {"c": [], "change": [], "grau": []}
        for key, val in (("c", float(c) / self._topo_c0), ("change", float(change)), ("grau", float(grau))):
            self.topo_series[key].append(it, val)
            self._topo_verlauf[key].append((it, val))
        self.topo_view.bereich(x=(0, max(10, it + 1)))
        now = time.time()
        if not wiederholung:
            if self._it_t0 is not None:
                self._it_zeiten.append(now - self._it_t0)
            self._it_t0 = now
            self._restzeit(it)
        self._pump()

    def _restzeit(self, it):
        if not self._it_zeiten:
            return
        mittel = sum(self._it_zeiten) / len(self._it_zeiten)
        txt = f"{mittel:.1f} s je Iteration"
        if self._erwartet:
            rest = max(0.0, self._erwartet - it) * mittel
            txt = f"Restzeit ca. {zeit_text(rest)} (bei {self._erwartet:.0f} erwarteten Iterationen, {txt})"
        self.rest_label.setText(txt)
        self.rest_label.setVisible(True)

    def zeit_je_iteration(self):
        """Mittlere Dauer einer Optimierungs-Iteration dieses Laufs (s) oder None."""
        return sum(self._it_zeiten) / len(self._it_zeiten) if self._it_zeiten else None

    def fortsetzung(self):
        """Dieser Lauf setzt einen abgebrochenen fort: dessen Geisterlinie wird durch den vollständigen Verlauf ersetzt."""
        self._fortsetzung = True

    def finish(self, ok=True, message=""):
        self._ueb.stop()
        now = time.time()
        if self.phase is not None:
            self._add_row(self.phase, now - self.phase_t0)
            self.phase = None
        total = now - self.t0
        self._add_row("GESAMT", total, bold=True)
        self.phase_label.setText(("Fertig" if ok else "Abgebrochen") + (f" – {message}" if message else ""))
        self.bar.setRange(0, 1); self.bar.setValue(1)
        self.time_label.setText(f"{total:.1f} s")
        self.steuer_box.setVisible(False)
        self.hart_scharf = False
        self.hart_box.setVisible(False)
        self.rest_label.setVisible(False)
        if self._topo_verlauf["c"]:                      # Verlauf für die Geisterlinien späterer Rechnungen merken
            if self._fortsetzung and _VERLAEUFE:
                _VERLAEUFE.pop()
            _VERLAEUFE.append({"titel": self.windowTitle(), **{k: list(v) for k, v in self._topo_verlauf.items()}})
            del _VERLAEUFE[:-GEISTER_MAX]
        self.close_btn.setEnabled(True)
        self._pump(force=True)
        return self.summary()

    def summary(self):
        return " | ".join(f"{n} {d:.1f} s" for n, d in self.phases)

    def detail_row(self, name, dur):
        """Zeile innerhalb der laufenden Phase (eingerückt, zählt nicht in die Zeitbilanz – die Phase selbst kommt am
        Ende mit ihrer ganzen Dauer). Für lange Phasen mit Schritten, z. B. je Iteration der Topologie (ab v4.0.0)."""
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, txt in enumerate(("    " + name, f"{dur:.1f} s")):
            it = QTableWidgetItem(txt)
            if c == 1:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it.setForeground(QColor(140, 140, 140))
            self.table.setItem(r, c, it)
        self.table.scrollToBottom()
        self._pump(force=True)

    # ------------------------------------------------------------------ intern
    def _add_row(self, name, dur, bold=False):
        self.phases.append((name, dur))
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, txt in enumerate((name, f"{dur:.1f} s")):
            it = QTableWidgetItem(txt)
            if c == 1:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if bold:
                f = it.font(); f.setBold(True); it.setFont(f)
            self.table.setItem(r, c, it)
        self.table.scrollToBottom()

    def closeEvent(self, ev):
        self._ueb.stop()
        super().closeEvent(ev)

    def _pump(self, force=False):
        self._ueb.melde()                                # PR9: Lebenszeichen für den Hängerwächter
        now = time.time()
        self._abbruch_pruefen()                          # Abbruch wird bei jedem Aufruf geprüft, nicht nur im Takt
        if not force and now - self._last_ui < self.UPDATE_INTERVAL:
            return
        self._last_ui = now
        self.time_label.setText(f"{now - self.t0:.1f} s")
        # U116: Achse passt sich dem Lauf an (unten bis Zielgenauigkeit, oben knapp über dem größten Wert)
        oben = min(1.0, max(self._max_res, 1e-8) * 3.0)
        self.pcg_view.bereich(x=(0, self._max_iter), y=(max(min(self._min_res, 1e-6) / 3, 1e-12), oben))
        QApplication.processEvents()
        self._abbruch_pruefen()
