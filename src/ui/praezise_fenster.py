"""
Bausteine des Exact-Modus (PR7, UA1; Doku 51 § 8/§ 9 und Doku 34 „Exact-Modus in der Oberfläche“): Fortschrittsfeld
mit Newton-Residuum (im Hauptfenster, UA1: kein eigenes Fenster mehr), Einstellungen mit Voranschlag, Kennzahlen des Netzes.

Nur Oberflächenbausteine; gerechnet wird in einem Hintergrundfaden (`src/fenster/praezise.py`).
"""
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
                               QLabel, QProgressBar, QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from src.progress_window import zeit_text
from src.praezise.ccx_lauf import schrittweite_text
from src.ui import haenger_anzeige
from src.ui.diagramm import Diagramm

PHASEN = {"feld": "Netzgröße bestimmen", "vernetzen": "Netz erzeugen", "schreiben": "Eingabe schreiben",
          "rechnen": "Rechnen (CalculiX)", "lesen": "Ergebnis lesen", "zwischenstand": "Rechnen (CalculiX)"}

FEINHEIT = {"Grob": 10.0, "Mittel": 20.0, "Fein": 40.0}      # Grundgröße h_max = Diagonale / Zahl
FEINHEIT_TEXT = {"Grob": "wenige Elemente, schnell – für einen ersten Blick",
                 "Mittel": "Standard – für die meisten Bauteile",
                 "Fein": "kleine Grundgröße – Bauteile mit vielen kleinen Merkmalen"}
STUFE_NAMEN = {1: "nur Spitzen genau – schnell", 2: "Spitzen genau", 3: "ausgewogen (Standard)", 4: "genau",
               5: "überall genau – langsam"}


# EF1/EF2 (N164/N149): Zeit je Newton-Iteration mit Kontakt gemessen (EF2: Exponent 2,0 plus fester Anteil 0,5 s) (Doku 33 „## EF1“): ZR_S0 80 k FHG 2,2 s, 65 k 1,4 s,
# Spindel_kurz 298 k FHG 21,4 s → etwa FHG^1,75 (PaStiX-Zerlegung je Iteration); Iterationen mit Kontakt 10 … 27 (Mitte 26: Spindel 27 und Zahnrad 10–14 je innerhalb Faktor 2)
ZEIT_IT_REF_FHG = 80_000.0
ZEIT_IT_REF_S = 1.9               # EF2: Anteil ∝ FHG^2,0 (Exponent 2 passt besser als 1,75: Spindel 220 k 17,1 s, 278 k 21,5 s) bei 80 000 FHG; dazu ZEIT_IT_FEST (kleine Netze: 19 740 FHG 0,67 s, 36 699 1,21 s je Iteration)
ZEIT_IT_FEST = 0.5
ZEIT_IT_EXPONENT = 2.0
ITERATIONEN_KONTAKT = 29
ITER_JE_TEILSCHRITT = 6           # EF2: Schnapphaken 28 Teilschritte → 168 Iterationen (ccx 204 s), P18 68 Inkremente → 344
# EF2 (N164): Größenfeld-Voranschlag gegen das erzeugte Netz (Doku 33 „## EF2“): FHG_Netz ≈ 16,0 · FHG_Feld^0,777
# (10 Netze Schnapphaken, Zahnrad, Kleiderhaken, Spindel, Kühlkörper: Faktor 0,9 … 1,3; roh lag das Netz bis ×1,9 darüber)
FELD_KALIB_FAKTOR = 16.0
FELD_KALIB_EXPONENT = 0.777


def fhg_aus_feld(fhg_feld):
    """Freiheitsgrade des erzeugten Netzes aus dem Voranschlag des Größenfelds (Kalibrierung, siehe oben)."""
    return FELD_KALIB_FAKTOR * max(float(fhg_feld), 1.0) ** FELD_KALIB_EXPONENT
NETZ_S_JE_FHG = 3.5e-4            # Netz erzeugen inkl. Größenfeld: Kragbalken 1,8e-4, Zahnrad 2,9e-4, Spindel 5,8e-4 s/FHG


def zeit_teile(fhg, nichtlinear=False, faktor_iter=1.0, kontakt=False, teilschritte=1):
    """(Netz s, ccx s, RAM GB) grob aus den Freiheitsgraden (Doku 51 § 1.6, EF1: mit Kontakt Iterationen × FHG^1,75 gemessen;
    EF2: Iterationen mindestens 6 je Teilschritt; Streuung etwa Faktor 2)."""
    fhg = max(float(fhg), 1.0)
    if nichtlinear and kontakt:
        netz = NETZ_S_JE_FHG * fhg
        # EF2: mit vielen Teilschritten (langer Gleitweg) rechnet ccx je Teilschritt etwa 6 Iterationen
        ccx = max(ITERATIONEN_KONTAKT, ITER_JE_TEILSCHRITT * int(teilschritte or 1)) * faktor_iter             * (ZEIT_IT_FEST + ZEIT_IT_REF_S * (fhg / ZEIT_IT_REF_FHG) ** ZEIT_IT_EXPONENT)
    else:
        netz = 2.2e-5 * fhg
        ccx = 8.4 * (fhg / 194_000.0) ** 1.3
        if nichtlinear:
            ccx *= 12.0 * faktor_iter
    return netz, ccx, 7e-6 * fhg


def zeit_ram_text(fhg, nichtlinear=False, faktor_iter=1.0, kontakt=False, teilschritte=1):
    """(Zeit s, RAM GB) – Summe aus `zeit_teile`."""
    netz, ccx, ram = zeit_teile(fhg, nichtlinear, faktor_iter, kontakt, teilschritte)
    return netz + ccx, ram


def voranschlag_text(fhg, nichtlinear=False, faktor_iter=1.0, frei_gb=None, kontakt=False, teilschritte=1):
    """Einzeiler „ca. 120 000 Freiheitsgrade · etwa 25 s · etwa 1 GB RAM“; mit freiem Speicher eine Warnung."""
    t, ram = zeit_ram_text(fhg, nichtlinear, faktor_iter, kontakt, teilschritte)
    s = f"ca. {int(round(fhg, -3)):,} Freiheitsgrade".replace(",", " ")
    s += f" · etwa {zeit_text(t)} (±Faktor 2) · etwa {ram:.1f} GB Arbeitsspeicher".replace(".", ",")
    if frei_gb is not None and ram * 1.3 > frei_gb:
        s += f" – frei sind nur {frei_gb:.1f} GB".replace(".", ",")
    return s


class PraeziseFortschritt(QWidget):
    """Fortschrittsfeld im Hauptfenster (UA1, unter der 3D-Ansicht; kein eigenes Fenster): Phase, Lastfall/Lastschritt/
    Durchlauf, Fortschrittsbalken, Restzeit, Residuum über alle Iterationen und Durchläufe, Dauer je Abschnitt, Abbruch.

    Während der Rechnung gibt es nur „Rechnung abbrechen“ (der Verlauf lässt sich ein-/ausklappen, die Rechnung läuft
    in jedem Fall weiter). Am Ende bleibt die Zusammenfassung stehen, „Schließen“ nimmt das Feld weg."""

    def __init__(self, parent=None, titel="Exact Rechnung"):
        super().__init__(parent)
        self.setObjectName("PraeziseFortschritt")
        self.setWindowTitle(titel)
        self.abbruch = threading.Event()
        self.fertig = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(3)
        kopf = QHBoxLayout()
        self.phase_label = QLabel("Rechnung startet …")
        self.phase_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.zeit_label = QLabel("")
        self.abbrechen_btn = QPushButton("Rechnung abbrechen")
        self.abbrechen_btn.setToolTip("Beendet CalculiX bzw. den Vernetzer sofort. Es bleibt kein halbes Ergebnis zurück;\n"
                                      "das Modell bleibt unverändert. Ohne Abbruch rechnet das Programm bis zum Ende weiter.")
        self.abbrechen_btn.clicked.connect(self.abbrechen)
        self.verlauf_btn = QPushButton("Verlauf ausblenden")
        self.verlauf_btn.setToolTip("Blendet Residuum und Zeiten aus oder ein. Die Rechnung läuft in beiden Fällen weiter.")
        self.verlauf_btn.setCheckable(True)
        self.verlauf_btn.toggled.connect(self._verlauf_umschalten)
        self.schliessen_btn = QPushButton("Schließen")
        self.schliessen_btn.setToolTip("Nimmt dieses Feld weg (die Rechnung ist beendet).")
        self.schliessen_btn.setVisible(False)
        self.schliessen_btn.clicked.connect(self.close)
        kopf.addWidget(self.phase_label, 1)
        kopf.addWidget(self.zeit_label)
        kopf.addWidget(self.verlauf_btn)
        kopf.addWidget(self.abbrechen_btn)
        kopf.addWidget(self.schliessen_btn)
        lay.addLayout(kopf)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setMaximumHeight(12)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.schritt_label = QLabel("")                 # Lastfall · Lastschritt k von N · Durchlauf d von höchstens D
        lay.addWidget(self.schritt_label)
        self.rest_label = QLabel("")
        self.rest_label.setStyleSheet("color: gray;")
        lay.addWidget(self.rest_label)
        self.hinweis_label = QLabel("")
        self.hinweis_label.setWordWrap(True)
        self.hinweis_label.setStyleSheet("color: gray;")
        lay.addWidget(self.hinweis_label)
        self._ueb = haenger_anzeige.Ueberwachung(self, titel, gpu=False)     # PR9: „Keine Meldung seit …“, Hängerwächter
        lay.addWidget(self._ueb.label)

        self.verlauf = QWidget()                        # Residuum (links) und Dauer je Abschnitt (rechts)
        vl = QHBoxLayout(self.verlauf)
        vl.setContentsMargins(0, 0, 0, 0)
        links = QVBoxLayout()
        links.addWidget(QLabel("<b>Residuum</b> (größte Restkraft, relativ) je Iteration – alle Durchläufe. CalculiX meldet gepuffert: die Kurve füllt sich in Schüben."))
        self.diagramm = Diagramm("Iteration (gesamt)", "Residuum", y_log=True, legende=False, maus=False,
                                 dateiname="praezise_residuum")
        self.diagramm.x_ganzzahl()
        self.diagramm.setMinimumHeight(90)
        self.kurve = self.diagramm.linie("Residuum", "#7c3aed", breite=2.0)
        self.diagramm.bereich(x=(0, 10), y=(1e-8, 1.0))
        links.addWidget(self.diagramm, 1)
        self.diagramm_leer = QLabel("Das Diagramm füllt sich bei nichtlinearen Rechnungen (lineare Rechnungen brauchen nur einen Schritt).")
        self.diagramm_leer.setWordWrap(True)
        self.diagramm_leer.setStyleSheet("color: gray;")
        links.addWidget(self.diagramm_leer)
        vl.addLayout(links, 3)
        self.tabelle = QTableWidget(0, 2)
        self.tabelle.setHorizontalHeaderLabels(["Abschnitt", "Dauer"])
        self.tabelle.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tabelle.setMinimumWidth(240)
        vl.addWidget(self.tabelle, 2)
        self.verlauf.setMinimumHeight(140)
        lay.addWidget(self.verlauf, 1)
        self.setMaximumHeight(340)                      # die 3D-Ansicht behält den größeren Teil des Fensters

        self._t0 = time.time()
        self._phase = None
        self._phase_t0 = self._t0
        self._phasen = []
        self._iter = 0
        self._lastfall = ""
        self._durchlauf = 0
        self._schritt_gesehen = set()
        self._n_iter_bereich = 10
        self._letzte_anzeige = 0.0
        self._rest_f, self._rest_t = None, 0.0
        self.vorab_ccx_s = None                          # EF2 (N165): Voranschlag der ccx-Zeit (von außen gesetzt)
        self._rest_t0, self._rest_lauf0 = None, 0.0       # Beginn der ccx-Rechnung (erste Meldung)
        self._rest_timer = QTimer(self)                  # EF1 (N165): jede Sekunde die Restzeit nachführen (ohne Lebenszeichen)
        self._rest_timer.setInterval(1000)
        self._rest_timer.timeout.connect(self._rest_tick)
        self._rest_timer.start()

    # ------------------------------------------------------------------ Steuerung
    def _rest_tick(self):
        if self.fertig or self._rest_f is None or not self.abbrechen_btn.isEnabled():
            return
        self.rest_label.setText(rest_text(self._rest_f, time.time() - self._rest_t, self.vorab_ccx_s, self._rest_lauf0 + time.time() - self._rest_t))

    def closeEvent(self, ev):
        self._rest_timer.stop()
        self._ueb.stop()
        super().closeEvent(ev)

    def _verlauf_umschalten(self, aus):
        self.verlauf.setVisible(not aus)
        self.verlauf_btn.setText("Verlauf zeigen" if aus else "Verlauf ausblenden")

    def abbrechen(self):
        """Abbruch anfordern (Hintergrundfaden beendet den Rechenprozess)."""
        self.abbruch.set()
        self.abbrechen_btn.setEnabled(False)
        self.rest_label.setText("Breche ab …")

    def hinweis(self, text):
        self.hinweis_label.setText(text or "")
        self.hinweis_label.setVisible(bool(text))

    # ------------------------------------------------------------------ Meldungen
    def fortschritt(self, f):
        """Ein `ccx_lauf.Fortschritt` anzeigen (Phase, Lastfall aus dem Text, Lastschritt k von N, Durchlauf, Residuum)."""
        if self.fertig:
            return
        self._ueb.melde()                                # PR9: Lebenszeichen für den Hängerwächter
        name = PHASEN.get(f.phase, f.phase)
        text = (f.text or "")
        if text.startswith("Lastfall "):
            self._lastfall = text.split(":")[0].strip().split(",")[0]
        if name != self._phase:
            self._phase_beenden()
            self._phase, self._phase_t0 = name, time.time()
        if f.phase in ("rechnen", "zwischenstand"):
            self._rechnen_anzeigen(f)
            self.phase_label.setText(f"{name}" + (f" – {self._lastfall}" if self._lastfall else ""))
        else:
            self.phase_label.setText(f"{name}" + (f" – {text}" if text else ""))
            self.schritt_label.setText("")
            self.bar.setRange(0, 0)
        jetzt = time.time()
        if jetzt - self._letzte_anzeige > 0.2:
            self.zeit_label.setText(zeit_text(jetzt - self._t0))
            self._letzte_anzeige = jetzt

    def _rechnen_anzeigen(self, f):
        durchlauf = int(getattr(f, "durchlauf", 0) or 0)
        if durchlauf > 1 and durchlauf != self._durchlauf and self._iter:
            self._marke(f"Durchlauf {durchlauf}")
        if durchlauf:
            self._durchlauf = durchlauf
        self.schritt_label.setText(schritt_text(f, self._lastfall))
        self.schritt_label.setToolTip(
            "Lastschritt: Abschnitt der Last, den das Programm vorgibt.\n"
            "Inkrement: Teilschritt, in dem CalculiX die Last aufbringt (halbiert sich bei Schwierigkeiten selbst).\n"
            "Iteration: ein Newton-Rechengang innerhalb eines Inkrements.\n"
            "Durchlauf: bei Kontakt prüft das Programm nach der Rechnung die Berührung und rechnet ggf. neu.")
        if f.anteil is not None:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(round(1000 * f.anteil)))
        else:
            self.bar.setRange(0, 0)
        self._rest_f, self._rest_t = f, time.time()          # EF1 (N165): Restzeit läuft zwischen den Meldungen herunter
        if self._rest_t0 is None:
            self._rest_t0 = time.time()
        self._rest_lauf0 = time.time() - self._rest_t0
        self.rest_label.setText(rest_text(f, 0.0, self.vorab_ccx_s, self._rest_lauf0))
        for k, s in sorted((getattr(f, "schritt_dauer", None) or {}).items()):
            if (durchlauf, k) not in self._schritt_gesehen:
                self._schritt_gesehen.add((durchlauf, k))
                self._zeile(f"  Lastschritt {k}" + (f" (Durchlauf {durchlauf})" if (f.durchlaeufe or 0) > 1 else ""), s)
        if f.residuum and f.residuum > 0:
            self._iter += 1
            self.kurve.append(self._iter, float(f.residuum))
            self._n_iter_bereich = max(self._n_iter_bereich, self._iter + 1)
            # EF1 (N165): die ersten Iterationen liegen oft über 1 (Spindel: 166 %) – Achse nach oben mitnehmen, sonst bleibt die
            # Kurve unsichtbar
            self._res_max = max(getattr(self, "_res_max", 1.0), float(f.residuum))
            import math
            self.diagramm.bereich(x=(0, self._n_iter_bereich), y=(1e-8, 10.0 ** math.ceil(math.log10(self._res_max))))
            self.diagramm_leer.setVisible(False)

    def _marke(self, text):
        """Senkrechte Linie im Residuum-Diagramm bei der aktuellen Iteration (neuer Durchlauf bzw. Lastfall)."""
        try:
            import pyqtgraph as pg
            linie = pg.InfiniteLine(pos=self._iter + 0.5, angle=90, pen=pg.mkPen("#999999", width=1, style=Qt.DashLine),
                                    label=text, labelOpts={"position": 0.95, "color": "#666666", "movable": False})
            self.diagramm.addItem(linie)
        except Exception:                                  # noqa: BLE001 – nur Zierde
            pass

    def neuer_lastfall(self):
        """Nächster Lastfall: die Residuum-Kurve läuft weiter, eine gestrichelte Linie markiert den Beginn."""
        if self._iter:
            self._marke("Lastfall")
        self._durchlauf = 0

    def _phase_beenden(self):
        if self._phase is not None:
            self._zeile(self._phase, time.time() - self._phase_t0)

    def _zeile(self, name, dauer, fett=False):
        r = self.tabelle.rowCount()
        self.tabelle.insertRow(r)
        for c, txt in enumerate((name, zeit_text(dauer) if dauer >= 60 else f"{dauer:.1f} s".replace(".", ","))):
            it = QTableWidgetItem(txt)
            if c == 1:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if fett:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.tabelle.setItem(r, c, it)
        self.tabelle.scrollToBottom()

    def beenden(self, ok, text=""):
        """Rechnung zu Ende (ok) oder gescheitert/abgebrochen: Zeitbilanz, „Schließen“ anbieten, Verlauf einklappen."""
        if self.fertig:
            return
        self._ueb.stop()
        self._phase_beenden()
        self._phase = None
        gesamt = time.time() - self._t0
        self._zeile("GESAMT", gesamt, fett=True)
        self.fertig = True
        self.zeit_label.setText(zeit_text(gesamt))
        # UB3 (N189): keine Aussage über ein Ergebnis in der Kopfzeile (nach Abbruch kann ein Teilergebnis vorhanden sein)
        kopf = "Fertig" if ok else ("Abgebrochen" if text == "abgebrochen" else "Nicht fertig")
        self.phase_label.setText(kopf + (f" – {text}" if text and text != "abgebrochen" else ""))
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if ok else 0)
        self.rest_label.setText("")
        self.schritt_label.setText("")
        self.abbrechen_btn.setVisible(False)
        self.schliessen_btn.setVisible(True)
        if ok:
            self.verlauf_btn.setChecked(True)           # Verlauf einklappen: die Ergebnisansicht bekommt den Platz
        self.verlauf_btn.setVisible(True)


def schritt_text(f, lastfall=""):
    """Zeile unter dem Balken: „Lastfall 1 · Lastschritt 3 von 10 · Durchlauf 2 von höchstens 4 · Inkrement 5, Iteration 2“."""
    teile = [lastfall] if lastfall else []
    if f.schritt:
        teile.append(f"Lastschritt {f.schritt}" + (f" von {f.schritte}" if f.schritte else ""))
    elif f.inkrement:
        teile.append("Vorlauf")
    if (f.durchlaeufe or 0) > 1 and f.durchlauf:
        teile.append(f"Durchlauf {f.durchlauf} von höchstens {f.durchlaeufe}")
    if f.inkrement:
        teile.append(f"Inkrement {f.inkrement}" + (f" (Versuch {f.versuch})" if f.versuch and f.versuch > 1 else "")
                     + (f", Iteration {f.iteration}" if f.iteration else ""))
    if f.inkrement and getattr(f, "schrittweite", None) is not None:      # U123: aktuelle Schrittweite als Zahl
        teile.append(f"Schrittweite {schrittweite_text(f.schrittweite)}")
    return " · ".join(teile)


def rest_gemischt(rest_s, anteil, vorab_s, lauf_s):
    """EF2 (N165): Restzeit aus Verlauf UND Voranschlag. Am Anfang einer Rechnung sind die ersten Inkremente leicht (wenig
    Iterationen); das Gleiten kommt später (Schnapphaken: bei 10 % Last „noch 28 s“, gerechnet 204 s). Darum zählt am Anfang der
    Voranschlag (ccx-Zeit minus bisherige Laufzeit), mit wachsendem Lastanteil mehr der Verlauf; nie weniger als der Verlauf.
    rest_s: Restzeit aus dem Verlauf, anteil: 0 … 1, vorab_s: Voranschlag ccx-Gesamtzeit (None = nicht bekannt), lauf_s: seit
    Start der ccx-Rechnung vergangene Zeit."""
    if not rest_s or vorab_s is None or anteil is None or anteil >= 1.0:
        return rest_s
    a = min(max(float(anteil), 0.0), 1.0)
    vorab_rest = max(float(vorab_s) - max(float(lauf_s), 0.0), 0.25 * float(vorab_s) * (1.0 - a))
    return max(float(rest_s), a * float(rest_s) + (1.0 - a) * vorab_rest)


def rest_text(f, vergangen=0.0, vorab_s=None, lauf_s=0.0):
    """Fortschritt und Restzeit in Worten: „Last dieses Durchlaufs zu 62 % aufgebracht · noch ca. 4 min (bis ca. 25 min …)“.
    EF1 (N165): `vergangen` = Sekunden seit der letzten Schätzung (ccx schätzt nur, wenn ein Inkrement fertig ist, ein langes
    Inkrement ließ die Zeile über 4 min stehen); die Restzeit läuft damit herunter, ist sie überschritten, steht ehrlich
    „Restzeit unbekannt (länger als geschätzt)“."""
    teile = []
    if f.anteil is not None:
        teile.append(f"Last zu {100 * f.anteil:.0f} % aufgebracht"
                     + (" (in diesem Durchlauf)" if (f.durchlaeufe or 0) > 1 else ""))
    if f.rest_s:
        basis = f.rest_s if getattr(f, "rest_art", "") == "vordurchlauf" else             rest_gemischt(f.rest_s, f.anteil, vorab_s, lauf_s)
        rest = float(basis) - max(float(vergangen or 0.0), 0.0)
        if rest <= 0:
            teile.append("Restzeit unbekannt (länger als geschätzt)")
            return " · ".join(teile)
        t = f"noch ca. {zeit_text(rest)}"
        rest_max = getattr(f, "rest_max_s", None)
        if rest_max and f.rest_s and rest_max > 1.15 * f.rest_s:
            t += f" (bis ca. {zeit_text(max(rest_max - max(float(vergangen or 0.0), 0.0), rest))}, falls weitere Kontakt-Durchläufe nötig sind)"
        elif getattr(f, "rest_art", "") == "anteil":
            t += " (grobe Schätzung)"
        teile.append(t)
    return " · ".join(teile)


def vorschau_zeilen(guete, feld_info, zeit, ram, nichtlinear, quelle):
    """Kennzahlen des Netzes als Textzeilen (Meldungsleiste und Fortschrittsfeld statt des früheren Zusatzfensters)."""
    g = guete
    zeilen = [
        f"Netz: {g['tets']:,} Elemente (Tet10), {g['knoten']:,} Knoten, {g['fhg']:,} Freiheitsgrade".replace(",", " "),
        f"Kantenlänge {g['kante_min']:.3g} … {g['kante_mittel']:.3g} (Mittel) … {g['kante_max']:.3g} mm".replace(".", ","),
        f"Netzgüte: kleinste Jacobi-Determinante {g['minSJ_min']:.2f}, Seitenverhältnis höchstens {g['seitenverh_max']:.1f} "
        f"(99 %: {g['seitenverh_p99']:.1f}), ungültige Elemente {g['ungueltig']}, begradigt {g['begradigt']}".replace(".", ","),
    ]
    if feld_info.get("nachskaliert"):
        zeilen.append("Das Netz hätte die Obergrenze überschritten und wurde automatisch vergröbert.")
    if feld_info.get("zeit_feld_s") is not None:
        zeilen.append(f"Größenfeld in {feld_info['zeit_feld_s']:.1f} s".replace(".", ","))
    zeilen.append(f"Voranschlag der Rechnung: etwa {zeit_text(zeit)} (±Faktor 2), {ram:.1f} GB Arbeitsspeicher".replace(".", ",")
                  + (" – nichtlinear gerechnet, daher deutlich länger" if nichtlinear else ""))
    if quelle:
        zeilen.append(quelle)
    return zeilen


class PraeziseEinstellungen(QDialog):
    """Netz- und Rechenoptionen des Exact-Modus mit Voranschlag. `werte` ist ein dict (siehe PraeziseMixin)."""

    def __init__(self, parent, werte, hat_schnellergebnis, nl_hinweis, voranschlag):
        """voranschlag(werte) -> (Text, Warnung bool); wird bei jeder Änderung neu berechnet."""
        super().__init__(parent)
        self.setWindowTitle("Exact – Einstellungen")
        self.setMinimumWidth(520)
        self._voranschlag = voranschlag
        self._hat_schnell = bool(hat_schnellergebnis)
        self._erweitert = dict(werte.get("netz_erweitert") or {})     # UA2: erweiterte Netzeinstellungen
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.feinheit = QComboBox()
        for k in FEINHEIT:
            self.feinheit.addItem(k)
        self.feinheit.setCurrentText(werte.get("feinheit", "Mittel"))
        self.feinheit_text = QLabel("")
        self.feinheit_text.setStyleSheet("color: gray;")
        form.addRow("Grundfeinheit:", self.feinheit)
        form.addRow("", self.feinheit_text)
        self.erweitert_btn = QPushButton("Erweiterte Einstellungen …")
        self.erweitert_btn.setToolTip("Netz erweitert: Hier legen Sie fest, wo und wie fein das Netz wird – größte und kleinste "
                                      "Elementgröße,\nElemente über die Wanddicke und an Rundungen, Übergang fein → grob, Kontaktflächen,\n"
                                      "Verfeinerung an gewählten Flächen, dazu eine Schätzung der Elementzahl. Leer = wie die Grundfeinheit.")
        self.erweitert_text = QLabel("")
        self.erweitert_text.setStyleSheet("color: gray;")
        self.erweitert_text.setWordWrap(True)
        form.addRow("Netz:", self.erweitert_btn)
        self.erweitert_erklaerung = QLabel("„Netz erweitert“: Hier legen Sie fest, wo und wie fein das Netz wird – Elementgrößen, Rundungen, "
                                           "Kontaktflächen und im Bild gewählte Flächen. Ohne Eingabe gilt die Grundfeinheit.")
        self.erweitert_erklaerung.setStyleSheet("color: gray;")
        self.erweitert_erklaerung.setWordWrap(True)
        form.addRow("", self.erweitert_erklaerung)
        form.addRow("", self.erweitert_text)
        self.aus_voxel = QCheckBox("Aus dem Rapid-Ergebnis verfeinern")
        self.aus_voxel.setChecked(bool(werte.get("aus_voxel", True)))
        self.aus_voxel.setToolTip("Das Netz wird dort fein, wo das Rapid-Ergebnis Spannungsspitzen, starke Verformung\n"
                                  "oder Kontakt zeigt, und sonst grob – das spart Rechenzeit bei gleicher Genauigkeit.\n"
                                  "Ohne Rapid-Ergebnis richtet sich die Feinheit nach der Geometrie (dünne Wände, Radien).")
        form.addRow("", self.aus_voxel)
        self.hat_schnell = QLabel("" if hat_schnellergebnis else
                                  "Es liegt noch kein (aktuelles) Rapid-Ergebnis vor – die Feinheit folgt der Geometrie.")
        self.hat_schnell.setStyleSheet("color: gray;")
        self.hat_schnell.setWordWrap(True)
        form.addRow("", self.hat_schnell)
        # EX2 (N163/N171): Rückfrage „Referenzlauf (Rapid) zuerst rechnen?“ – Programmeinstellung, Hauptfenster setzt den Wert
        self.referenz_fragen = QCheckBox("Vor dem Vernetzen fragen, ob zuerst Rapid gerechnet wird (wenn das Verfeinern aus "
                                         "ist und kein Rapid-Ergebnis vorliegt)")
        self.referenz_fragen.setChecked(True)
        self.referenz_fragen.setToolTip("Ohne Referenzlauf vernetzt Exact nur nach der Geometrie; bei Kontakt kann das "
                                        "Ergebnis dann abweichen.")
        form.addRow("", self.referenz_fragen)
        self.stufe = QSlider(Qt.Horizontal)
        self.stufe.setRange(1, 5)
        self.stufe.setValue(int(werte.get("stufe", 3)))
        self.stufe.setTickPosition(QSlider.TicksBelow)
        self.stufe.setTickInterval(1)
        self.stufe.setToolTip("Regler „nur Spitzen genau ↔ überall genau“: links wird nur an den größten Spannungsspitzen\n"
                              "fein vernetzt (schnell), rechts auch in schwach belasteten Bereichen (teuer).")
        self.stufe_text = QLabel("")
        self.stufe_text.setWordWrap(True)
        form.addRow("Genauigkeit:", self.stufe)
        form.addRow("", self.stufe_text)
        self.fhg = QSpinBox()
        self.fhg.setRange(20_000, 2_000_000)
        self.fhg.setSingleStep(50_000)
        self.fhg.setValue(int(werte.get("fhg_max", 500_000)))
        self.fhg.setSuffix(" Freiheitsgrade")
        self.fhg.setToolTip("Obergrenze für die Größe des Netzes (Rechenzeit und Arbeitsspeicher wachsen mit ihr).\n"
                            "Wird sie überschritten, vergröbert das Programm das Netz selbst.")
        form.addRow("Obergrenze:", self.fhg)
        self.gross = QCheckBox("Große Verformungen berücksichtigen (geometrisch nichtlinear)")
        self.gross.setChecked(bool(werte.get("grosse_verformung", False)))
        self.gross.setToolTip("Nötig, wenn sich das Bauteil spürbar verformt (Faustregel: Verschiebung über 5 % der\n"
                              "Bauteilgröße, Dehnung über 5 %): Lasten folgen der Verformung, Biegung versteift/entlastet.")
        form.addRow("", self.gross)
        self.inkremente = QComboBox()                          # PR8: Zwischenergebnisse (Kraft-Weg-Kurve, Felder je Inkrement)
        for text, schl in (("nur Schrittenden (schnell)", "schrittende"), ("alle Inkremente (feine Kraft-Weg-Kurve)", "alle")):
            self.inkremente.addItem(text, schl)
        self.inkremente.setCurrentIndex(max(0, self.inkremente.findData(werte.get("inkremente", "schrittende"))))
        self.inkremente.setToolTip("Zwischenergebnisse: „nur Schrittenden“ gibt einen Punkt je Lastschritt (Kraft-Weg-Kurve grob, "
                                   "schnell). „Alle Inkremente“ gibt einen Punkt je Inkrement der Newton-Rechnung, CalculiX "
                                   "nimmt dafür feinere Inkremente (an P5/P6 gemessen: 2,3-fache Rechenzeit, Speicher etwa "
                                   "120 Byte je Freiheitsgrad und Inkrement).")
        form.addRow("Zwischenergebnisse:", self.inkremente)
        self.ein_schritt = QCheckBox("Alle Lastschritte in einem Schritt rechnen (automatische Schrittweite)")   # UK3
        self.ein_schritt.setChecked(bool(werte.get("ein_schritt", False)))
        self.ein_schritt.setToolTip(
            "Nur sinnvoll bei mehreren Lastschritten, deren Lasten alle gleichmäßig wachsen (gleicher Verlauf).\n"
            "CalculiX wählt die Schrittweite dann über den ganzen Lastweg selbst, statt in jedem Schritt neu\n"
            "anzufangen – das spart bei Kontakt mit Gleiten und Rastungen viel Rechenzeit (Schnapphaken: etwa ein\n"
            "Drittel). Die Ergebnisse der einzelnen Lastschritte kommen dann vom nächstliegenden Inkrement und\n"
            "liegen nicht genau auf der Laststufe; es werden Zwischenergebnisse je Inkrement gespeichert.\n"
            "Nicht möglich (das Programm rechnet dann wie gewohnt und sagt es): Schraube mit Anziehschritt,\n"
            "Rückstellung, Lasten mit unterschiedlichem Verlauf. Nicht geeignet, wenn die Ergebnisse genau an\n"
            "den Laststufen gebraucht werden.")
        form.addRow("", self.ein_schritt)
        self.nl_label = QLabel(nl_hinweis)
        self.nl_label.setWordWrap(True)
        self.nl_label.setStyleSheet("color: gray;")
        form.addRow("Nichtlinearität:", self.nl_label)
        lay.addLayout(form)
        self.vor_label = QLabel("")
        self.vor_label.setWordWrap(True)
        self.vor_label.setStyleSheet("font-weight: bold;")
        lay.addWidget(self.vor_label)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Übernehmen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.bb = bb
        lay.addWidget(bb)
        for sig in (self.feinheit.currentIndexChanged, self.stufe.valueChanged, self.fhg.valueChanged,
                    self.aus_voxel.toggled, self.gross.toggled):
            sig.connect(self._aktualisieren)
        self.erweitert_btn.clicked.connect(self._erweitert_oeffnen)
        self._aktualisieren()

    def werte(self):
        return {"feinheit": self.feinheit.currentText(), "aus_voxel": self.aus_voxel.isChecked(),
                "stufe": int(self.stufe.value()), "fhg_max": int(self.fhg.value()),
                "grosse_verformung": self.gross.isChecked(), "inkremente": self.inkremente.currentData(),
                "ein_schritt": self.ein_schritt.isChecked(),
                "netz_erweitert": dict(self._erweitert)}

    def _erweitert_oeffnen(self):
        """Dialog „Erweiterte Einstellungen“ (UA2): Flächen aus der Auswahl im 3D-Bild, Schätzung am Hauptfenster."""
        from src.ui import netz_einstellungen as NE
        haupt = self.parent()
        auswahl = [(f["hash"], f["hash"]) for f in getattr(haupt, "selected_faces", None) or [] if f.get("hash")]
        schaetzen = NE.schaetzer(haupt, self.werte) if hasattr(haupt, "_praezise_auftrag") else None
        dlg = NE.NetzEinstellungen(self, self._erweitert, auswahl=auswahl, schaetzen=schaetzen)
        self._netz_dialog = dlg
        # U115 (UA8): ohne Modus – Flächen im 3D-Bild anklicken, während der Dialog offen ist
        dlg.setModal(False)
        dlg.accepted.connect(self._erweitert_uebernehmen_von(dlg))
        if haupt is not None:
            haupt._netz_dialog_offen = dlg
        dlg.show()
        return dlg

    def _erweitert_uebernehmen_von(self, dlg):
        def uebernehmen():
            self._erweitert = dlg.werte()
            self._aktualisieren()
        return uebernehmen

    def _aktualisieren(self, *_):
        from src.ui.netz_einstellungen import zusammenfassung
        self.feinheit_text.setText(FEINHEIT_TEXT.get(self.feinheit.currentText(), ""))
        self.erweitert_text.setText("Erweitert: " + zusammenfassung(self._erweitert))
        # Der Regler wirkt nur mit Rapid-Ergebnis (Spannungsterme des Größenfelds; ohne: Feinheit nach der Geometrie)
        wirkt = self._hat_schnell and self.aus_voxel.isChecked()
        self.stufe.setEnabled(wirkt)
        self.stufe_text.setText(f"Stufe {self.stufe.value()}: {STUFE_NAMEN[int(self.stufe.value())]}" if wirkt else
                                "wirkt nur beim Verfeinern aus einem aktuellen Rapid-Ergebnis – sonst bestimmt die "
                                "Grundfeinheit das Netz")
        text, warn = self._voranschlag(self.werte())
        self.vor_label.setText("Voranschlag: " + text)
        self.vor_label.setStyleSheet("font-weight: bold;" + (" color: #c62828;" if warn else ""))
