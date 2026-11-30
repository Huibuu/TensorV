"""
STL-/OBJ-Import mit Vorschau (PX5, v4.2.20): vor der Übernahme werden die erkannten Flächen gezeigt (Farbe je Typ,
Grenzlinien, Liste mit Typ/Maßen), die Erkennung lässt sich einstellen (Toleranz, Normalenwinkel, „Netz ist
verrauscht“), Gebiete lassen sich zusammenfügen oder als Restfläche markieren. Erst „Übernehmen“ baut den B-Rep
(geometry/stl_import.stl_to_step) und schreibt die STEP-Datei.

B-STL (v4.3.0): Klick wählt ein Gebiet, Klick auf ein gewähltes wählt es ab, Strg-Klick erweitert, Doppelklick wählt die
Flächenkette (Radienkette gleichen Querschnittsradius, stl_import.gebietskette). Die Liste „Vorschläge zum
Zusammenfügen“ zeigt Nachbarpaare, die der zweite Durchgang der Erkennung nicht sicher zusammenlegt
(Erkenner.vorschlaege), sortiert nach Güte; Übernehmen, Ablehnen, alle bis Güte x übernehmen; Flächenzähler live.

Die Erkennung wird hier einmal gerechnet und dem B-Rep-Aufbau vorgegeben: stl_to_step ruft erkenne_flaechen auf; für die
Dauer des Aufbaus liefert eine Vorgabe (_vorgegebene_erkennung) die bearbeiteten Gebiete zurück. Dadurch teilen sich
Vorschau und Aufbau denselben Weg (Rückfall auf facettierten Körper, Prüfung, Baugruppen) ohne Kopie.
"""
import contextlib
import functools
import os

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QMessageBox, QProgressDialog, QPushButton,
                               QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QApplication)

from src import protokoll
from src.geometry import stl_import as si

FARBEN = {"PLANE": "#8fb8de", "CYLINDER": "#e8a33d", "SPHERE": "#c85a9a", "CONE": "#6cc070", "TORUS": "#9a7ad6",
          "OTHER": "#d9534f"}
FARBE_WAHL = "#ffee00"
FARBE_PAAR = ("#ff00ff", "#00e5ff")                       # Vorschlag: die beiden Gebiete des Paars
FARBE_NEU = "#2ecc40"                                     # Q2: neue (zusammengefügte) Gebiete, kurz hervorgehoben
FARBE_ZURUECK = "#ff9800"                                 # Q2: durch „Rückgängig“ wiederhergestellte Gebiete
FARBE_NAHT = "#ffffff"                                    # Q2: entfernte Grenzen innerhalb eines neuen Gebiets
MARKEN_MAX = 60                                           # Q2: bis zu so vielen neuen Gebieten je eine Kugel als Markierung
FLASH_MS = 3500                                           # Dauer der Hervorhebung
# Q2: Helligkeitsstufen je Gebiet (Anteil Weiß > 0, Schwarz < 0): benachbarte Gebiete bekommen nie dieselbe Stufe
SCHATTEN = (0.0, -0.28, 0.32, -0.14, 0.52, 0.16)


def _rgb(hexfarbe):
    return [int(hexfarbe[i:i + 2], 16) for i in (1, 3, 5)]


class _Fortschritt:
    """Fortschrittsfenster mit Abbrechen; als Aufrufer für stl_import (Rückgabe False = abbrechen)."""

    def __init__(self, parent, titel, text, ab_ms=0):
        self.dlg = QProgressDialog(text, "Abbrechen", 0, 1000, parent)
        self.dlg.setWindowTitle(titel)
        self.dlg.setWindowModality(Qt.WindowModal)
        self.dlg.setMinimumDuration(ab_ms)                 # Q2: kurze Schritte (< ~1 s) ohne Fenster
        self.dlg.setAutoClose(False)
        self.dlg.setValue(0)

    def __call__(self, anteil, text):
        self.dlg.setLabelText(text)
        self.dlg.setValue(int(1000 * min(max(anteil, 0.0), 1.0)))
        QApplication.processEvents()
        return not self.dlg.wasCanceled()

    def schliessen(self):
        self.dlg.close()


class _Koerper:
    """Ein geschlossener Körper der Datei: Netz, Erkenner, Gebiete (Liste von Dicts), Label je Dreieck, Verlauf."""

    def __init__(self, netz):
        self.netz = netz
        self.erk = None
        self.gebiete = []
        self.label = None
        self.verlauf = []                                  # Rückgängig: (Gebiete, Label)
        self.offset_p = 0
        self.offset_t = 0

    def setze(self, gebiete):
        self.gebiete = gebiete
        self.label = -np.ones(len(self.netz.T), dtype=np.int64)
        for i, g in enumerate(gebiete):
            self.label[g["dreiecke"]] = i

    def merke(self, text=""):
        self.verlauf.append((list(self.gebiete), self.label.copy(), text))

    def zurueck(self):
        """Letzten Schritt zurücknehmen; Rückgabe: Name des Schritts."""
        self.gebiete, self.label, text = self.verlauf.pop()
        self.erk.gebiete = self.gebiete
        self.erk.label = self.label
        return text


@contextlib.contextmanager
def _vorgegebene_erkennung(koerper):
    """stl_import.erkenne_flaechen liefert für die Dauer des Aufbaus die bearbeiteten Gebiete (Reihenfolge der Körper
    wie in stl_to_step; Dreiecke werden verglichen)."""
    original = si.erkenne_flaechen
    uebrig = list(koerper)

    def vorgabe(netz, melder=None):
        k = uebrig.pop(0)
        if netz.T.shape != k.netz.T.shape or not np.array_equal(netz.T, k.netz.T):
            raise RuntimeError("Die Vorschau passt nicht zum Netz (Dreiecke weichen ab).")
        return k.gebiete, k.label, k.erk
    si.erkenne_flaechen = vorgabe
    try:
        yield
    finally:
        si.erkenne_flaechen = original


def _masse(g):
    """Kurztext der Maße eines Gebiets (Radius/Achse …)."""
    f, typ = g["form"], g["typ"]
    if f is None or typ == "OTHER":
        return "–"
    p = f.param()
    ax = lambda a: "(" + ", ".join(f"{x:.3f}" for x in a) + ")"            # noqa: E731
    if typ == "PLANE":
        return "Normale " + ax(p["normale"])
    if typ == "CYLINDER":
        return f"r = {p['radius']:.4g} mm, Achse {ax(p['achse'])}"
    if typ == "SPHERE":
        return f"r = {p['radius']:.4g} mm"
    if typ == "CONE":
        return f"Halbwinkel {p['halbwinkel_grad']:.3g}°, Achse {ax(p['achse'])}"
    return f"R = {p['R']:.4g} mm, r = {p['r']:.4g} mm, Achse {ax(p['achse'])}"


def _protokolliert(name, haenger_s=20.0):
    """ST1: jede Aktion im Fenster ins Protokoll (Beginn, Dauer; ab 2 s Warnung, ab haenger_s Stapel der Hänger-Spur)."""
    def deko(f):
        @functools.wraps(f)
        def innen(self, *a, **kw):
            with protokoll.aktion(f"STL-Fenster {os.path.basename(getattr(self, 'pfad', '') or '')}: {name}", haenger_s):
                return f(self, *a, **kw)
        return innen
    return deko


class StlImportDialog(QDialog):
    """Vorschau der erkannten Flächen mit Einstellungen und Bearbeitung. Ergebnis nach exec(): .step, .bericht."""

    def __init__(self, pfad, parent=None):
        super().__init__(parent)
        self.pfad = pfad
        self.setWindowTitle(f"Netz importieren – {os.path.basename(pfad)}")
        from src.ui.fensterhilfe import zusatzfenster_einrichten
        zusatzfenster_einrichten(self, 1250, 760)          # maximierbar, F11 Vollbild, passt auf den Bildschirm
        self.koerper = []
        self.zeilen = []                                   # je Tabellenzeile (Körperindex, Gebietsindex)
        self.tri_zeile = None
        self.vorschlaege = []                              # je Zeile der Vorschlagsliste: dict mit k (Körper), g, h …
        self.abgelehnt = set()                             # Paare (kleinstes Dreieck je Gebiet), die der Nutzer ablehnte
        self._probe = {}                                   # Probebau je Vorschlag (B-STL-2b): Schlüssel → (ok, Grund)
        self.ausgeblendet = 0                              # Vorschläge, deren Probebau keine einzelne Fläche ergab
        self.step = None
        self.bericht = None
        self._sperre = False
        self._poly = None
        self._druck = None
        self._schatten = {}                                # Q2: Helligkeitsstufe je Gebiet (Schlüssel bleibt beim Zusammenlegen anderer)
        self._zeilen_key = []                              # Q2: Schlüssel (Körper, kleinstes Dreieck, Größe) je Tabellenzeile
        self._zeilen_schatten = []
        self._blitz = None                                 # Q2: kurz hervorgehobene Gebiete {"keys", "farbe", "naht"}
        self._blitz_timer = QTimer(self)
        self._blitz_timer.setSingleShot(True)
        self._blitz_timer.timeout.connect(self._blitz_ende)

        from pyvistaqt import QtInteractor
        wurzel = QHBoxLayout(self)
        self.plotter = QtInteractor(self)
        wurzel.addWidget(self.plotter.interactor, 3)
        rechts = QVBoxLayout()
        wurzel.addLayout(rechts, 2)

        gb = QGroupBox("Erkennung")
        fl = QFormLayout(gb)
        self.tol_auto = QRadioButton("Automatisch (aus dem Netzrauschen)")
        self.tol_wert = QRadioButton("Wert in mm:")
        self.tol_auto.setChecked(True)
        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setDecimals(5)
        self.tol_spin.setRange(1e-6, 1e4)
        self.tol_spin.setSingleStep(0.001)
        self.tol_spin.setValue(0.01)
        self.tol_spin.valueChanged.connect(lambda _v: None if self._sperre else self.tol_wert.setChecked(True))
        zeile = QHBoxLayout()
        zeile.addWidget(self.tol_wert)
        zeile.addWidget(self.tol_spin)
        fl.addRow("Toleranz:", self.tol_auto)
        fl.addRow("", zeile)
        self.winkel_spin = QDoubleSpinBox()
        self.winkel_spin.setRange(1.0, 45.0)
        self.winkel_spin.setValue(15.0)
        self.winkel_spin.setSuffix(" °")
        self.winkel_spin.setToolTip("Größte Abweichung der Dreiecksnormale von der Flächennormale (plus Rauschzuschlag).")
        fl.addRow("Normalenwinkel:", self.winkel_spin)
        self.verrauscht = QCheckBox("Netz ist verrauscht (z. B. Scan)")
        self.verrauscht.setToolTip("Rauschen immer aus den größten Ebenen schätzen und die Toleranz auf 6σ legen "
                                   "(Automatik: 4σ, bei CAD-Netzen aus Kantenpaaren).")
        fl.addRow("", self.verrauscht)
        self.neu_btn = QPushButton("Neu erkennen")
        self.neu_btn.clicked.connect(self.neu_erkennen)
        fl.addRow("", self.neu_btn)
        rechts.addWidget(gb)

        self.info = QLabel("")
        self.info.setWordWrap(True)
        rechts.addWidget(self.info)

        self.je_gebiet = QCheckBox("Eigene Farbe je Gebiet (sonst eine Farbe je Typ)")
        self.je_gebiet.setChecked(True)
        self.je_gebiet.setToolTip("Jedes Gebiet bekommt eine Helligkeitsstufe seiner Typfarbe; Nachbargebiete haben nie "
                                  "dieselbe Stufe. So sieht man, wo Gebiete zusammengefügt sind und wo nicht.")
        self.je_gebiet.toggled.connect(self._farbmodus_geaendert)
        rechts.addWidget(self.je_gebiet)
        self.tabelle = QTableWidget(0, 6)
        self.tabelle.setHorizontalHeaderLabels(["Nr", "Körper", "Typ", "Fläche mm²", "Maße", "Dreiecke"])
        self.tabelle.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabelle.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabelle.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.tabelle.itemSelectionChanged.connect(self._auswahl_geaendert)
        rechts.addWidget(self.tabelle, 1)

        bearb = QHBoxLayout()
        self.zusammen_btn = QPushButton("Zusammenfügen")
        self.zusammen_btn.setToolTip("Gewählte, aneinandergrenzende Gebiete zu einer Fläche vereinen (gleicher Typ: "
                                     "neu angepasst; sonst oder wenn es nicht passt: Restfläche).")
        self.rest_btn = QPushButton("Als Restfläche")
        self.rest_btn.setToolTip("Gewählte Gebiete nicht als Regelfläche übernehmen, sondern als Freiformfläche "
                                 "(Ausgleichsfläche) bauen.")
        self.zurueck_btn = QPushButton("Rückgängig")
        self.zusammen_btn.clicked.connect(self.zusammenfuegen)
        self.rest_btn.clicked.connect(self.als_restflaeche)
        self.zurueck_btn.clicked.connect(self.rueckgaengig)
        self.auto_btn = QPushButton("Automatisch zusammenfügen")
        self.auto_btn.setToolTip("Glatt aneinanderliegende Bruchstücke einer gewölbten Fläche zu einer Freiformfläche "
                                 "vereinen (mittlerer Knick an der Grenze ≤ 10°, keine scharfe Kante darin). Ebenen, "
                                 "Zylinder und andere Regelformen bleiben erhalten, außer kleinen Bruchstücken.\n"
                                 "Ein Schritt in „Rückgängig“.")
        self.auto_btn.clicked.connect(self.automatisch_zusammenfuegen)
        for b in (self.zusammen_btn, self.rest_btn, self.auto_btn, self.zurueck_btn):
            bearb.addWidget(b)
        rechts.addLayout(bearb)
        self.meldung = QLabel("")
        self.meldung.setWordWrap(True)
        self.meldung.setMinimumHeight(40)
        self.meldung.setStyleSheet("QLabel { border: 2px solid #2ecc40; border-radius: 4px; padding: 4px; font-weight: 600; }")
        rechts.addWidget(self.meldung)

        gv = QGroupBox("Vorschläge zum Zusammenfügen")
        vl = QVBoxLayout(gv)
        self.vorschlag_tab = QTableWidget(0, 5)
        self.vorschlag_tab.setHorizontalHeaderLabels(["Güte", "Typ", "Abw./Tol.", "Knick °", "Grenze mm"])
        self.vorschlag_tab.setToolTip("Nachbarpaare, die vermutlich zu einer Fläche gehören (kleinere Güte = sicherer):\n"
                                      "Güte = größte Abweichung nach dem gemeinsamen Ausgleich / Toleranz + Knick / 5° "
                                      "+ nicht geteilter Anteil am Rand des kleineren Gebiets.\nAnwählen hebt das Paar "
                                      "farbig hervor.")
        self.vorschlag_tab.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.vorschlag_tab.setSelectionMode(QAbstractItemView.SingleSelection)
        self.vorschlag_tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.vorschlag_tab.verticalHeader().setVisible(False)
        self.vorschlag_tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.vorschlag_tab.itemSelectionChanged.connect(self._vorschlag_gewaehlt)
        vl.addWidget(self.vorschlag_tab)
        vk = QHBoxLayout()
        self.v_ueber_btn = QPushButton("Vorschlag annehmen")
        self.v_ablehnen_btn = QPushButton("Ablehnen")
        self.v_bis_spin = QDoubleSpinBox()
        self.v_bis_spin.setRange(0.0, 100.0)
        self.v_bis_spin.setDecimals(2)
        self.v_bis_spin.setSingleStep(0.25)
        self.v_bis_spin.setValue(2.0)
        self.v_bis_btn = QPushButton("Alle Vorschläge bis Güte annehmen")
        self.v_ueber_btn.clicked.connect(lambda: self.vorschlag_uebernehmen())
        self.v_ablehnen_btn.clicked.connect(lambda: self.vorschlag_ablehnen())
        self.v_bis_btn.clicked.connect(lambda: self.vorschlaege_bis(self.v_bis_spin.value()))
        for b in (self.v_ueber_btn, self.v_ablehnen_btn, self.v_bis_spin, self.v_bis_btn):
            vk.addWidget(b)
        vl.addLayout(vk)
        rechts.addWidget(gv, 1)

        unten = QHBoxLayout()
        unten.addStretch(1)
        self.ok_btn = QPushButton("Übernehmen")
        self.ok_btn.setDefault(True)
        self.abbruch_btn = QPushButton("Abbrechen")
        self.ok_btn.clicked.connect(self.uebernehmen)
        self.abbruch_btn.clicked.connect(self.abbrechen)
        unten.addWidget(self.ok_btn)
        unten.addWidget(self.abbruch_btn)
        rechts.addLayout(unten)
        self._pick_einrichten()

    # ---------------------------------------------------------------------------------------------- Laden, Erkennen
    @_protokolliert("Datei laden und Flächen erkennen", 300)
    def laden(self):
        """Datei lesen, Körper trennen, erkennen. False bei Abbruch/Fehler (Meldung ist schon gezeigt)."""
        fort = _Fortschritt(self, "Netz importieren", f"{os.path.basename(self.pfad)}: Netz lesen …")
        try:
            P, T = si.lese_netz(self.pfad)
            P, T = si.verschmelze(P, T)
            teile = si.zerlege_koerper(P, T)
            self.koerper = [_Koerper(si.Netz(P, T[tris])) for tris in teile]
            for k in self.koerper:
                k.netz.pruefe_geschlossen()
        except si.ImportAbbruch:
            fort.schliessen()
            return False
        except Exception as e:                             # noqa: BLE001 – offenes Netz, Lesefehler …
            fort.schliessen()
            QMessageBox.critical(self, "Netz importieren", f"{os.path.basename(self.pfad)} konnte nicht importiert "
                                                           f"werden:\n{e}")
            return False
        fort.schliessen()
        return self._erkennen()

    def _erkennen(self):
        fort = _Fortschritt(self, "Netz importieren", "Flächen erkennen …")
        melder = si._Melder(fort)
        tol_mm = self.tol_spin.value() if self.tol_wert.isChecked() else None
        n_ges = float(sum(len(k.netz.T) for k in self.koerper))
        try:
            a0 = 0.0
            for i, k in enumerate(self.koerper):
                a1 = a0 + len(k.netz.T) / n_ges
                vor = f"Körper {i + 1}/{len(self.koerper)}: " if len(self.koerper) > 1 else ""

                def m(anteil, text, sofort=False, a0=a0, a1=a1, vor=vor):
                    melder(a0 + (a1 - a0) * anteil, vor + text, sofort)
                k.netz.orientiere()
                e = si.Erkenner(k.netz, tol_d=tol_mm, alpha_grad=float(self.winkel_spin.value()), melder=m)
                if self.verrauscht.isChecked():
                    s = e._sigma_aus_ebenen()
                    if s is not None:
                        e.sigma = s
                    e._setze_toleranz(tol_mm if tol_mm is not None else max(2e-5 * k.netz.diag, 6.0 * e.sigma))
                k.erk = e
                k.setze(e.erkenne())
                k.verlauf = []
                a0 = a1
        except si.ImportAbbruch:
            fort.schliessen()
            return False
        except Exception as ex:                            # noqa: BLE001
            fort.schliessen()
            QMessageBox.critical(self, "Netz importieren", f"Die Flächenerkennung ist fehlgeschlagen:\n{ex}")
            return False
        fort.schliessen()
        self._sperre = True
        self.tol_spin.setValue(max(self.koerper[0].erk.tol_d, 1e-6))
        self._sperre = False
        self.abgelehnt = set()
        self._schatten = {}
        self._vorschau_aufbauen()
        self._aktualisiere(neu_kamera=True)
        return True

    @_protokolliert("Neu erkennen", 300)
    def neu_erkennen(self):
        if any(k.verlauf for k in self.koerper) and QMessageBox.question(
                self, "Neu erkennen", "Die Änderungen (Zusammenfügen, Restflächen) gehen verloren. Fortfahren?"
        ) != QMessageBox.Yes:
            return
        self._erkennen()

    # ---------------------------------------------------------------------------------------------- Vorschau
    def _vorschau_aufbauen(self):
        import pyvista as pv
        Ps, Ts, np_, nt = [], [], 0, 0
        for k in self.koerper:
            k.offset_p, k.offset_t = np_, nt
            Ps.append(k.netz.P)
            Ts.append(k.netz.T + np_)
            np_ += len(k.netz.P)
            nt += len(k.netz.T)
        P, T = np.vstack(Ps), np.vstack(Ts)
        self._poly = pv.PolyData(P, np.c_[np.full(len(T), 3), T].ravel())
        self._poly.cell_data["rgb"] = np.zeros((len(T), 3), dtype=np.uint8)
        self.plotter.clear()
        self.plotter.add_mesh(self._poly, scalars="rgb", rgb=True, show_edges=False, smooth_shading=False,
                              name="netz", lighting=True)
        self._P_ges = P

    def _grenzen(self):
        import pyvista as pv
        seg = []
        for k in self.koerper:
            kp, kv = k.netz.kanten_paare, k.netz.kanten_vert
            m = k.label[kp[:, 0]] != k.label[kp[:, 1]]
            seg.append(kv[m] + k.offset_p)
        seg = np.vstack(seg) if seg else np.zeros((0, 2), dtype=np.int64)
        if len(seg) == 0:
            return None
        return pv.PolyData(self._P_ges, lines=np.c_[np.full(len(seg), 2), seg].ravel())

    @staticmethod
    def _key(ki, k, gi):
        """Kennung eines Gebiets über Änderungen hinweg: Körper, kleinstes Dreieck, Zahl der Dreiecke (ein zusammengelegtes
        Gebiet hat eine andere Größe als seine Teile)."""
        d = k.gebiete[gi]["dreiecke"]
        return (ki, int(d.min()), len(d))

    def _schatten_zuteilen(self):
        """Helligkeitsstufe je Zeile (Q2): bekannte Gebiete behalten ihre Stufe, neue bekommen die erste Stufe, die kein
        Nachbar hat (Start je nach Kennung verteilt)."""
        out = []
        for ki, k in enumerate(self.koerper):
            n = len(k.gebiete)
            kp = k.netz.kanten_paare
            a, b = k.label[kp[:, 0]], k.label[kp[:, 1]]
            m = (a != b) & (a >= 0) & (b >= 0)
            nb = [set() for _ in range(n)]
            if m.any():
                for u, v in np.unique(np.stack([np.minimum(a[m], b[m]), np.maximum(a[m], b[m])], axis=1), axis=0).tolist():
                    nb[u].add(v)
                    nb[v].add(u)
            keys = [self._key(ki, k, gi) for gi in range(n)]
            st = [self._schatten.get(key) for key in keys]
            ns = len(SCHATTEN)
            for gi in range(n):
                if st[gi] is not None:
                    continue
                belegt = [st[j] for j in nb[gi] if st[j] is not None]
                start = keys[gi][1] % ns
                frei = [(start + d) % ns for d in range(ns) if (start + d) % ns not in belegt]
                st[gi] = frei[0] if frei else min(range(ns), key=lambda x: belegt.count(x))
                self._schatten[keys[gi]] = st[gi]
            out += list(zip(keys, st))
        self._zeilen_key = [o[0] for o in out]
        self._zeilen_schatten = [o[1] for o in out]

    def _alle_keys(self):
        return {self._key(ki, k, gi) for ki, k in enumerate(self.koerper) for gi in range(len(k.gebiete))}

    def _stand(self):
        """Zustand vor einer Änderung (für die Hervorhebung danach): Kennungen und Labels."""
        return {"keys": self._alle_keys(), "label": [k.label.copy() for k in self.koerper],
                "n": sum(len(k.gebiete) for k in self.koerper)}

    def _naht_und_umriss(self):
        """Grenzlinien (schwarz), Umriss der hervorgehobenen Gebiete und entfernte Grenzen (Naht) zeichnen."""
        import pyvista as pv
        grenzen = self._grenzen()
        if grenzen is not None:
            self.plotter.add_mesh(grenzen, color="black", line_width=2, name="grenzen", reset_camera=False)
        else:
            self.plotter.remove_actor("grenzen", render=False)
        umriss, naht, farbe, marke = None, None, None, None
        if self._blitz is not None:
            seg = []
            for ki, k in enumerate(self.koerper):
                neu = np.zeros(len(k.gebiete) + 1, dtype=bool)         # letzte Stelle: Label −1
                for gi in range(len(k.gebiete)):
                    neu[gi] = self._key(ki, k, gi) in self._blitz["keys"]
                kp, kv = k.netz.kanten_paare, k.netz.kanten_vert
                a, b = k.label[kp[:, 0]], k.label[kp[:, 1]]
                m = (a != b) & (neu[a] | neu[b])
                seg.append(kv[m] + k.offset_p)
            seg = np.vstack(seg) if seg else np.zeros((0, 2), dtype=np.int64)
            if len(seg):
                umriss = pv.PolyData(self._P_ges, lines=np.c_[np.full(len(seg), 2), seg].ravel())
            ns = self._blitz.get("naht")
            if ns is not None and len(ns):
                naht = pv.PolyData(self._P_ges, lines=np.c_[np.full(len(ns), 2), ns].ravel())
            farbe = self._blitz["farbe"]
            if 0 < len(self._blitz["keys"]) <= MARKEN_MAX:             # kleine Gebiete: Kugel am Gebiet, damit man sie findet
                pts = []
                for ki, k in enumerate(self.koerper):
                    for gi in range(len(k.gebiete)):
                        if self._key(ki, k, gi) in self._blitz["keys"]:
                            d = k.gebiete[gi]["dreiecke"]
                            mitte = (k.netz.C[d] * k.netz.A[d][:, None]).sum(axis=0) / max(float(k.netz.A[d].sum()), 1e-300)
                            pts.append(k.netz.C[d[np.argmin(np.linalg.norm(k.netz.C[d] - mitte, axis=1))]])
                if pts:
                    marke = pv.PolyData(np.asarray(pts))
        if marke is not None:
            self.plotter.add_mesh(marke, color=farbe, point_size=16, render_points_as_spheres=True, name="marken_neu",
                                  reset_camera=False)
        else:
            self.plotter.remove_actor("marken_neu", render=False)
        if umriss is not None:
            self.plotter.add_mesh(umriss, color=farbe, line_width=5, name="umriss_neu", reset_camera=False)
        else:
            self.plotter.remove_actor("umriss_neu", render=False)
        if naht is not None:
            self.plotter.add_mesh(naht, color=FARBE_NAHT, line_width=3, name="naht_alt", reset_camera=False)
        else:
            self.plotter.remove_actor("naht_alt", render=False)

    def _aktualisiere(self, neu_kamera=False, vorher=None, farbe=FARBE_NEU, melder=None):
        """Tabelle, Zuordnung Dreieck → Zeile, Farben und Grenzlinien neu aufbauen (Auswahl bleibt, soweit möglich).
        vorher (`_stand`): Gebiete, die es vorher nicht gab, kurz hervorheben (Farbe, Umriss, Tabellenzeile; entfernte
        Grenzen als Naht)."""
        self._sperre = True
        self.zeilen = [(ki, gi) for ki, k in enumerate(self.koerper) for gi in range(len(k.gebiete))]
        self.tabelle.setRowCount(len(self.zeilen))
        mehrere = len(self.koerper) > 1
        self.tabelle.setColumnHidden(1, not mehrere)
        self.tri_zeile = np.zeros(len(self._poly.faces) // 4, dtype=np.int64)
        for r, (ki, gi) in enumerate(self.zeilen):
            k = self.koerper[ki]
            g = k.gebiete[gi]
            self.tri_zeile[k.offset_t + g["dreiecke"]] = r
            werte = [str(r + 1), str(ki + 1), si.TYP_NAMEN.get(g["typ"], g["typ"]), f"{g['flaeche']:.4g}", _masse(g),
                     str(len(g["dreiecke"]))]
            for c, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if c in (0, 1, 3, 5):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tabelle.setItem(r, c, it)
        self.tabelle.clearSelection()
        self._sperre = False
        self._schatten_zuteilen()
        self._blitz_timer.stop()
        self._blitz = None
        if vorher is not None:
            neu = set(self._zeilen_key) - vorher["keys"]
            naht = []
            for ki, k in enumerate(self.koerper):
                a0 = vorher["label"][ki]
                kp, kv = k.netz.kanten_paare, k.netz.kanten_vert
                m = (a0[kp[:, 0]] != a0[kp[:, 1]]) & (k.label[kp[:, 0]] == k.label[kp[:, 1]])
                naht.append(kv[m] + k.offset_p)
            self._blitz = {"keys": neu, "farbe": farbe, "naht": np.vstack(naht) if naht else None}
            if neu:
                self._blitz_timer.start(FLASH_MS)
        if melder is not None:
            melder(0.0, "Vorschläge zum Zusammenfügen prüfen …", True)
        self._vorschlaege_neu(melder)                      # vor den Farben: die alte Liste zeigt auf alte Nummern
        self._tabelle_toenen()
        self._farben()
        self._naht_und_umriss()
        if neu_kamera:
            self.plotter.view_isometric()
            self.plotter.reset_camera()
        self.plotter.render()
        n_rest = sum(1 for k in self.koerper for g in k.gebiete if g["typ"] == "OTHER")
        n_ges = len(self.zeilen)
        e = self.koerper[0].erk
        self.info.setText(f"Toleranz {e.tol_d:.4g} mm (Rauschen σ = {e.sigma:.3g} mm) · {n_ges - n_rest} Flächen "
                          f"erkannt, {n_rest} Restflächen · {sum(len(k.netz.T) for k in self.koerper)} Dreiecke · "
                          f"{len(self.vorschlaege)} Vorschläge"
                          + (f" ({self.ausgeblendet} ohne Probebau als eine Fläche ausgeblendet)" if self.ausgeblendet else ""))
        self._knoepfe()

    def _tabelle_toenen(self):
        """Zeilen der hervorgehobenen Gebiete in der Liste einfärben, die Liste zur ersten springen lassen."""
        erste = None
        farbe = QColor(self._blitz["farbe"]) if self._blitz else None
        if farbe is not None:
            farbe.setAlpha(120)
        for r in range(self.tabelle.rowCount()):
            hell = self._blitz is not None and self._zeilen_key[r] in self._blitz["keys"]
            if hell and erste is None:
                erste = r
            for c in range(self.tabelle.columnCount()):
                it = self.tabelle.item(r, c)
                if it is not None:
                    it.setBackground(QBrush(farbe) if hell else QBrush())
        if erste is not None:
            self.tabelle.scrollToItem(self.tabelle.item(erste, 0), QAbstractItemView.PositionAtCenter)

    def _blitz_ende(self):
        """Hervorhebung nach FLASH_MS beenden: normale Färbung, Umriss und Naht weg, Liste ohne Tönung."""
        if self._blitz is None or self._poly is None:
            return
        self._blitz = None
        self._tabelle_toenen()
        self._farben()
        self._naht_und_umriss()
        self.plotter.render()

    def _farbmodus_geaendert(self, _an):
        if self._poly is None or not self.zeilen:
            return
        self._farben()
        self.plotter.render()

    def _gewaehlt(self):
        return sorted({i.row() for i in self.tabelle.selectedIndexes()})

    @staticmethod
    def _stufe(rgb, f):
        """Farbe heller (f > 0, Anteil Weiß) oder dunkler (f < 0, Anteil Schwarz)."""
        rgb = np.asarray(rgb, dtype=float)
        return (rgb * (1.0 + f) if f < 0 else rgb + (255.0 - rgb) * f).round().clip(0, 255).astype(np.uint8)

    def _farben(self):
        farbe = np.array([_rgb(FARBEN.get(self.koerper[ki].gebiete[gi]["typ"], FARBEN["OTHER"]))
                          for ki, gi in self.zeilen], dtype=np.uint8).reshape(-1, 3)
        if self.je_gebiet.isChecked():
            farbe = np.array([self._stufe(f_, SCHATTEN[s_]) for f_, s_ in zip(farbe, self._zeilen_schatten)],
                             dtype=np.uint8).reshape(-1, 3)
        if self._blitz is not None:                        # neue Gebiete: kräftig in der Hervorhebungsfarbe
            neu = np.asarray(_rgb(self._blitz["farbe"]), dtype=float)
            for r, key in enumerate(self._zeilen_key):
                if key in self._blitz["keys"]:
                    farbe[r] = (0.35 * farbe[r] + 0.65 * neu).round().astype(np.uint8)
        for r in self._gewaehlt():
            farbe[r] = _rgb(FARBE_WAHL)
        v = self._vorschlag()
        if v is not None:
            for gi, fa in zip((v["g"], v["h"]), FARBE_PAAR):
                if (v["k"], gi) in self.zeilen:
                    farbe[self.zeilen.index((v["k"], gi))] = _rgb(fa)
        self._poly.cell_data["rgb"][:] = farbe[self.tri_zeile]
        self._poly.GetCellData().Modified()
        self._poly.Modified()

    def _auswahl_geaendert(self):
        if self._sperre or self._poly is None:
            return
        self._farben()
        self.plotter.render()
        self._knoepfe()

    def _knoepfe(self):
        n = len(self._gewaehlt())
        self.zusammen_btn.setEnabled(n >= 2)
        self.rest_btn.setEnabled(n >= 1)
        self.zurueck_btn.setEnabled(any(k.verlauf for k in self.koerper))
        hat = self._vorschlag() is not None
        self.v_ueber_btn.setEnabled(hat)
        self.v_ablehnen_btn.setEnabled(hat)
        self.v_bis_btn.setEnabled(bool(self.vorschlaege))

    def _pick_einrichten(self):
        """Klick (ohne Ziehen) auf eine Fläche wählt das Gebiet, Klick auf ein gewähltes Gebiet wählt es ab, Strg-Klick
        erweitert die Auswahl, Doppelklick wählt die Flächenkette."""
        iren = self.plotter.iren.interactor

        def druck(obj, ev):
            self._druck = tuple(iren.GetEventPosition()) + (iren.GetRepeatCount(),)

        def los(obj, ev):
            if self._druck is None or self._poly is None:
                return
            x, y = iren.GetEventPosition()
            if abs(x - self._druck[0]) + abs(y - self._druck[1]) > 3:
                return
            if self._druck[2]:
                self.waehle_bei(x, y, kette=True)
            else:
                self.waehle_bei(x, y, bool(iren.GetControlKey()), umschalten=True)
        self.plotter.iren.add_observer("LeftButtonPressEvent", druck)
        self.plotter.iren.add_observer("LeftButtonReleaseEvent", los)

    @_protokolliert("Klick im Bild", 15)
    def waehle_bei(self, x, y, erweitern=False, umschalten=False, kette=False):
        """Gebiet unter dem Bildpunkt wählen (Zeilennummer oder None). umschalten: ein schon gewähltes Gebiet wird
        abgewählt (Mausklick); kette: die Flächenkette des Gebiets wählen (Doppelklick)."""
        import vtk
        pk = vtk.vtkCellPicker()
        pk.SetTolerance(0.0005)
        pk.Pick(x, y, 0, self.plotter.renderer)
        c = pk.GetCellId()
        if c < 0 or c >= len(self.tri_zeile):
            return None
        r = int(self.tri_zeile[c])
        if kette:
            self.waehle_kette(r)
        elif umschalten and r in self._gewaehlt():
            self.waehle_ab(r)
        else:
            self.waehle_zeile(r, erweitern)
        return r

    def waehle_ab(self, r):
        from PySide6.QtCore import QItemSelectionModel
        self.tabelle.selectionModel().select(self.tabelle.model().index(r, 0),
                                             QItemSelectionModel.Deselect | QItemSelectionModel.Rows)
        return r

    @_protokolliert("Flächenkette wählen", 15)
    def waehle_kette(self, r):
        """Flächenkette (tangential anschließende Rundungen gleichen Querschnittsradius) des Gebiets in Zeile r wählen.
        Rückgabe: gewählte Zeilen."""
        ki, gi = self.zeilen[r]
        k = self.koerper[ki]
        kette = si.gebietskette(k.netz, k.gebiete, k.label, gi)
        zeilen = [self.zeilen.index((ki, g)) for g in kette]
        self.tabelle.clearSelection()
        for z in zeilen:
            self.waehle_zeile(z, True)
        rad = si.querschnittsradius(k.gebiete[gi]["typ"], k.gebiete[gi]["form"])
        self._meldung(f"Flächenkette: {len(kette)} Fläche(n)" + (f", Querschnittsradius {rad:.4g} mm." if rad else
                                                                  " (keine Rundung – nur das Gebiet selbst)."))
        return zeilen

    def waehle_zeile(self, r, erweitern=False):
        from PySide6.QtCore import QItemSelectionModel
        if not erweitern:
            self.tabelle.clearSelection()
        self.tabelle.selectionModel().select(self.tabelle.model().index(r, 0),
                                             QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self.tabelle.scrollToItem(self.tabelle.item(r, 0))
        return r

    # ---------------------------------------------------------------------------------------------- Bearbeiten
    def _auswahl_je_koerper(self):
        w = {}
        for r in self._gewaehlt():
            ki, gi = self.zeilen[r]
            w.setdefault(ki, []).append(gi)
        return w

    def _meldung(self, text):
        self.meldung.setText(text)

    @contextlib.contextmanager
    def _lauf(self, titel, anteil_abbruch=1.0):
        """Fortschrittsfenster mit Abbrechen für einen Bearbeitungsschritt, erst nach ~1 s sichtbar (Q2). Liefert zwei
        Melder: (m_ab, m_fest). m_ab deckt 0 … anteil_abbruch ab und bricht auf Wunsch ab (ImportAbbruch); m_fest den Rest
        ohne Abbruch (der Neuaufbau der Anzeige darf nicht in der Mitte aufhören)."""
        fort = _Fortschritt(self, "Netz importieren", titel, ab_ms=1000)
        try:
            yield (si._Melder(lambda a, t: fort(anteil_abbruch * a, t)),
                   si._Melder(lambda a, t: (fort(anteil_abbruch + (1.0 - anteil_abbruch) * a, t), True)[1]))
        finally:
            fort.schliessen()

    def _zaehler(self, vorher, text):
        """Meldungstext mit Zahl der Gebiete vorher → nachher (Q2)."""
        nachher = sum(len(k.gebiete) for k in self.koerper)
        return f"{text} Gebiete: {vorher['n']} → {nachher} ({nachher - vorher['n']:+d})."

    @staticmethod
    def _zusammenhaengend(k, idx):
        """Grenzen die Gebiete idx über gemeinsame Kanten aneinander (ein Verbund)?"""
        if len(idx) < 2:
            return True
        kp = k.netz.kanten_paare
        a, b = k.label[kp[:, 0]], k.label[kp[:, 1]]
        m = np.isin(a, idx) & np.isin(b, idx) & (a != b)
        eltern = {g: g for g in idx}

        def wurzel(x):
            while eltern[x] != x:
                eltern[x] = eltern[eltern[x]]
                x = eltern[x]
            return x
        for u, v in zip(a[m].tolist(), b[m].tolist()):
            eltern[wurzel(u)] = wurzel(v)
        return len({wurzel(g) for g in idx}) == 1

    @_protokolliert("Gebiete zusammenfügen", 300)
    def zusammenfuegen(self):
        w = self._auswahl_je_koerper()
        if sum(len(v) for v in w.values()) < 2:
            self._meldung("Zum Zusammenfügen mindestens zwei Gebiete wählen.")
            return False
        if len(w) != 1:
            self._meldung("Gebiete verschiedener Körper lassen sich nicht zusammenfügen.")
            return False
        ki, idx = next(iter(w.items()))
        k = self.koerper[ki]
        if not self._zusammenhaengend(k, idx):
            self._meldung("Die gewählten Gebiete grenzen nicht aneinander – Zusammenfügen nicht möglich.")
            return False
        vorher = self._stand()
        try:
            with self._lauf("Gebiete zusammenfügen …", 0.5) as (m_ab, m_fest):
                m_ab(0.0, "Form der zusammengefügten Fläche anpassen …", True)
                gs = [k.gebiete[i] for i in idx]
                tris = np.concatenate([g["dreiecke"] for g in gs])
                typen = {g["typ"] for g in gs}
                n = k.netz
                haupt = max(gs, key=lambda g: g["flaeche"])
                neu, text = None, ""
                if len(typen) == 1 and "OTHER" not in typen and haupt["form"] is not None:
                    f = k.erk._verfeinere(haupt["form"], tris)
                    V = n.P[np.unique(n.T[tris])]
                    abw = float(f.abstand(V).max()) if f is not None else float("inf")
                    if abw <= 3.0 * k.erk.tol_d:
                        neu = {"typ": haupt["typ"], "form": f, "dreiecke": tris, "flaeche": float(n.A[tris].sum())}
                        text = f"{len(gs)} Gebiete zu einer {si.TYP_NAMEN[haupt['typ']]} zusammengefügt (größte Abweichung {abw:.3g} mm)."
                    else:
                        text = (f"Die Gebiete passen nicht auf eine gemeinsame {si.TYP_NAMEN[haupt['typ']]} (Abweichung "
                                f"{abw:.3g} mm > 3 × Toleranz) – als Restfläche zusammengefügt.")
                else:
                    text = "Verschiedene Typen – als Restfläche zusammengefügt."
                if neu is None:
                    neu = {"typ": "OTHER", "form": None, "dreiecke": tris, "flaeche": float(n.A[tris].sum())}
                m_ab(0.5, "Prüfen, ob die Fläche im B-Rep eine Fläche wird …", True)
                # Schutz (B-STL-2b): warnen, wenn das Ergebnis im B-Rep keine einzelne Fläche ergäbe (aus Dreiecken gebaut)
                ok, grund = si.probebau(n, tris, neu["typ"], neu["form"], k.erk.tol_d)
                if not ok:
                    text += f" Achtung: diese Fläche würde aus Dreiecken gebaut ({grund}) – „Rückgängig“ nimmt es zurück."
                k.merke("Zusammenfügen")
                rest = [g for i, g in enumerate(k.gebiete) if i not in idx]
                k.setze(rest + [neu])
                k.erk.gebiete, k.erk.label = k.gebiete, k.label
                self._aktualisiere(vorher=vorher, melder=m_fest)
        except si.ImportAbbruch:
            self._meldung("Zusammenfügen abgebrochen – nichts geändert.")
            return False
        self._meldung(self._zaehler(vorher, text + " (neue Fläche grün)."))
        return True

    @_protokolliert("Automatisch zusammenfügen", 300)
    def automatisch_zusammenfuegen(self):
        """Bruchstücke gewölbter Flächen automatisch vereinen (B-STL-2b, `stl_import.glatt_zusammenfuegen`), je Körper ein
        Schritt in „Rückgängig“. Q2: Fortschritt mit Abbruch, danach neue Gebiete grün, Naht weiß, Zahl vorher → nachher.
        Rückgabe: Zahl der Zusammenlegungen."""
        vorher = self._stand()
        zahl = 0
        try:
            with self._lauf("Automatisch zusammenfügen …", 0.7) as (m_ab, m_fest):
                ergebnis = []
                aktiv = [k for k in self.koerper if k.erk is not None]
                for j, k in enumerate(aktiv):
                    def m(anteil, text, j=j):
                        m_ab((j + anteil) / len(aktiv), text)
                    ergebnis.append((k, *si.glatt_zusammenfuegen(k.netz, k.gebiete, k.erk.tol_d, melder=m)))
                for k, neu, z in ergebnis:                   # erst nach allen Körpern übernehmen (Abbruch ändert nichts)
                    if not z:
                        continue
                    k.merke("Automatisch zusammenfügen")
                    k.setze(neu)
                    k.erk.gebiete, k.erk.label = k.gebiete, k.label
                    zahl += z
                if zahl:
                    self._aktualisiere(vorher=vorher, melder=m_fest)
        except si.ImportAbbruch:
            self._meldung("Automatisch zusammenfügen abgebrochen – nichts geändert.")
            return 0
        if zahl:
            nachher = sum(len(k.gebiete) for k in self.koerper)
            self._meldung(self._zaehler(vorher, f"Automatisch zusammengefügt ({zahl} Zusammenlegungen, "
                                                f"{len(self._blitz['keys'])} neue Gebiete grün, entfernte Grenzen weiß).")
                          if nachher != vorher["n"] else f"Automatisch zusammengefügt ({zahl} Zusammenlegungen).")
        else:
            self._meldung(f"Nichts zusammenzufügen – keine glatt anschließenden Bruchstücke gefunden (Gebiete: "
                          f"{vorher['n']} → {vorher['n']}).")
        return zahl

    @_protokolliert("Als Restfläche", 60)
    def als_restflaeche(self):
        w = self._auswahl_je_koerper()
        if not w:
            self._meldung("Erst Gebiete wählen.")
            return False
        zahl = 0
        vorher = self._stand()
        for ki, idx in w.items():
            k = self.koerper[ki]
            todo = [i for i in idx if k.gebiete[i]["typ"] != "OTHER"]
            if not todo:
                continue
            k.merke("Als Restfläche")
            neu = list(k.gebiete)
            for i in todo:
                neu[i] = {"typ": "OTHER", "form": None, "dreiecke": k.gebiete[i]["dreiecke"],
                          "flaeche": k.gebiete[i]["flaeche"]}
                zahl += 1
            k.setze(neu)
            k.erk.gebiete, k.erk.label = k.gebiete, k.label
        self._aktualisiere(vorher=vorher if zahl else None)
        self._meldung(self._zaehler(vorher, f"{zahl} Gebiet(e) als Restfläche markiert (rot).") if zahl
                      else "Die gewählten Gebiete sind schon Restflächen.")
        return zahl > 0

    @_protokolliert("Rückgängig", 60)
    def rueckgaengig(self):
        for k in self.koerper:
            if k.verlauf:
                vorher = self._stand()
                text = k.zurueck()
                self._aktualisiere(vorher=vorher, farbe=FARBE_ZURUECK)
                self._meldung(self._zaehler(vorher, f"Rückgängig: „{text or 'letzte Änderung'}“ zurückgenommen "
                                                    f"({len(self._blitz['keys'])} Gebiete orange)."))
                return True
        return False

    # ---------------------------------------------------------------------------------------------- Vorschläge
    @staticmethod
    def _schluessel(k, gi):
        return int(k.gebiete[gi]["dreiecke"].min())

    def _vorschlaege_neu(self, melder=None):
        """Vorschläge aller Körper neu rechnen (nach jeder Änderung der Gebiete) und die Liste füllen."""
        self.vorschlaege = []
        self.ausgeblendet = 0
        for ki, k in enumerate(self.koerper):
            if k.erk is None:
                continue
            vs = k.erk.vorschlaege()
            for j, v in enumerate(vs):
                if melder is not None:
                    melder(j / max(len(vs), 1), f"Vorschläge prüfen … {j}/{len(vs)}")
                v["k"] = ki
                v["schluessel"] = (ki, self._schluessel(k, v["g"]), self._schluessel(k, v["h"]))
                if v["schluessel"] in self.abgelehnt:
                    continue
                # Schutz (B-STL-2b): nur Vorschläge anbieten, deren Probebau EINE Fläche ergibt
                if not self._probebau(k, v)[0]:
                    self.ausgeblendet += 1
                    continue
                self.vorschlaege.append(v)
        self.vorschlaege.sort(key=lambda v: v["guete"])
        t = self.vorschlag_tab
        t.blockSignals(True)
        t.setRowCount(len(self.vorschlaege))
        for r, v in enumerate(self.vorschlaege):
            werte = [f"{v['guete']:.2f}", si.TYP_NAMEN.get(v["typ"], v["typ"]), f"{v['abw']:.2f}", f"{v['knick']:.1f}",
                     f"{v['laenge']:.3g}"]
            for c, w in enumerate(werte):
                it = QTableWidgetItem(w)
                if c != 1:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(r, c, it)
        t.clearSelection()
        t.blockSignals(False)

    def _probebau(self, k, v):
        """Probebau des zusammengelegten Gebiets eines Vorschlags (zwischengespeichert): (ok, Grund)."""
        schl = (v["schluessel"], v["n_g"], v["n_h"], v["typ"])
        if schl not in self._probe:
            tris = np.r_[k.gebiete[v["g"]]["dreiecke"], k.gebiete[v["h"]]["dreiecke"]]
            self._probe[schl] = si.probebau(k.netz, tris, v["typ"], v["form"], k.erk.tol_d)
        return self._probe[schl]

    def _vorschlag(self):
        r = sorted({i.row() for i in self.vorschlag_tab.selectedIndexes()})
        return self.vorschlaege[r[0]] if r and r[0] < len(self.vorschlaege) else None

    def _vorschlag_gewaehlt(self):
        if self._poly is None:
            return
        self._farben()
        self.plotter.render()
        self._knoepfe()

    def waehle_vorschlag(self, r):
        self.vorschlag_tab.selectRow(r)
        return self._vorschlag()

    def _lege_zusammen(self, v):
        """Vorschlag v anwenden, wenn beide Gebiete noch unverändert sind (gefunden über ihr kleinstes Dreieck – die
        Nummern verschieben sich mit jedem Zusammenlegen). Rückgabe: True/False."""
        k = self.koerper[v["k"]]
        g, h = int(k.label[v["schluessel"][1]]), int(k.label[v["schluessel"][2]])
        if (g < 0 or h < 0 or g == h or (v["k"], self._schluessel(k, g), self._schluessel(k, h)) != v["schluessel"]
                or len(k.gebiete[g]["dreiecke"]) != v["n_g"] or len(k.gebiete[h]["dreiecke"]) != v["n_h"]):
            return False
        tris = np.r_[k.gebiete[g]["dreiecke"], k.gebiete[h]["dreiecke"]]
        neu = {"typ": v["typ"], "form": v["form"], "dreiecke": tris, "flaeche": float(k.netz.A[tris].sum())}
        k.merke("Vorschlag übernehmen")
        rest = [x for i, x in enumerate(k.gebiete) if i not in (g, h)]
        k.setze(rest + [neu])
        k.erk.gebiete, k.erk.label = k.gebiete, k.label
        return True

    @_protokolliert("Vorschlag übernehmen", 120)
    def vorschlag_uebernehmen(self):
        v = self._vorschlag()
        if v is None:
            self._meldung("Erst einen Vorschlag wählen.")
            return False
        vorher = self._stand()
        ok = self._lege_zusammen(v)
        self._aktualisiere(vorher=vorher if ok else None)
        self._meldung(self._zaehler(vorher, f"Vorschlag übernommen: eine {si.TYP_NAMEN.get(v['typ'], v['typ'])} "
                                            f"(Güte {v['guete']:.2f}, grün).") if ok else "Der Vorschlag ist nicht mehr aktuell.")
        return ok

    @_protokolliert("Vorschlag ablehnen", 60)
    def vorschlag_ablehnen(self):
        v = self._vorschlag()
        if v is None:
            return False
        self.abgelehnt.add(v["schluessel"])
        r = self.vorschlaege.index(v)
        self._vorschlaege_neu()
        self._farben()
        self.plotter.render()
        self._knoepfe()
        if self.vorschlaege:
            self.waehle_vorschlag(min(r, len(self.vorschlaege) - 1))
        self._meldung("Vorschlag abgelehnt.")
        return True

    @_protokolliert("Vorschläge bis Güte übernehmen", 300)
    def vorschlaege_bis(self, grenze):
        """Alle Vorschläge mit Güte ≤ grenze übernehmen; Paare, deren Gebiete sich durch einen früheren Vorschlag
        geändert haben, werden danach neu bewertet (bis nichts mehr dazukommt). Rückgabe: Anzahl übernommen."""
        zahl = 0
        vorher = self._stand()
        for _ in range(20):
            neu = 0
            for v in [v for v in self.vorschlaege if v["guete"] <= grenze]:
                neu += self._lege_zusammen(v)
            if not neu:
                break
            zahl += neu
            self._aktualisiere(vorher=vorher)
        self._meldung(self._zaehler(vorher, f"{zahl} Vorschläge bis Güte {grenze:.2f} übernommen (neue Gebiete grün)."))
        return zahl

    # ---------------------------------------------------------------------------------------------- Übernehmen
    @_protokolliert("Übernehmen (B-Rep bauen, STEP schreiben)", 600)
    def uebernehmen(self):
        """B-Rep bauen und STEP schreiben (mit Fortschritt). Bei Fehler bleibt der Dialog offen."""
        if not self.koerper:
            return False
        fort = _Fortschritt(self, "Netz importieren", "B-Rep bauen …")
        try:
            with _vorgegebene_erkennung(self.koerper):
                self.step, self.bericht = si.stl_to_step(self.pfad, fortschritt=lambda a, t: fort(a, t))
        except si.ImportAbbruch:
            fort.schliessen()
            self._meldung("Übernahme abgebrochen.")
            return False
        except Exception as e:                             # noqa: BLE001
            fort.schliessen()
            QMessageBox.critical(self, "Netz importieren", f"{os.path.basename(self.pfad)} konnte nicht importiert "
                                                           f"werden:\n{e}")
            return False
        fort.schliessen()
        self.accept()
        return True

    def _aenderungen_verwerfen(self):
        """Nach Änderungen im Fenster nachfragen, ob sie verworfen werden sollen (B-STL-2b: Esc und „Abbrechen“ schlossen
        das Fenster ohne Rückfrage, die Vorarbeit war verloren). True = schließen."""
        if not any(k.verlauf for k in self.koerper):
            return True
        return QMessageBox.question(
            self, "Netz importieren", "Die Änderungen in diesem Fenster (Zusammenfügen, Restflächen, übernommene "
            "Vorschläge) gehen verloren. Trotzdem abbrechen?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) == QMessageBox.Yes

    def abbrechen(self):
        """Knopf „Abbrechen“ und Esc: nach Änderungen erst fragen."""
        if self._aenderungen_verwerfen():
            self.reject()
            return True
        return False

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.abbrechen()
            return
        super().keyPressEvent(ev)

    def closeEvent(self, ev):
        if self.isVisible() and not self._aenderungen_verwerfen():
            ev.ignore()
            return
        super().closeEvent(ev)

    def done(self, r):
        self._blitz_timer.stop()
        self._blitz = None
        try:
            self.plotter.close()
        except Exception:                                  # noqa: BLE001
            pass
        super().done(r)


def importiere_mit_vorschau(pfad, parent=None):
    """Dialog zeigen. Rückgabe: (STEP-Pfad, Bericht) oder (None, None) bei Abbruch/Fehler."""
    dlg = StlImportDialog(pfad, parent)
    if not dlg.laden():
        dlg.reject()
        return None, None
    if dlg.exec() != QDialog.Accepted:
        return None, None
    return dlg.step, dlg.bericht
