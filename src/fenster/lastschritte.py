"""Lastschritte im Hauptfenster (L3, Doku 48 § 3, Doku 11 „Lastfälle“): Schritt-Tabelle (Eingabe) und Auswahl „Schritt k von N“
im Ergebnis. Die Klasse wird in `MainWindow` eingemischt.

Eingabe: Zeile = Randbedingung (Last, vorgegebene Verschiebung, Temperaturänderung, Schwerkraft, Schraubenvorspannung), Spalte =
Schritt. Last: Faktor (Wert im Lastfall × Faktor); Schraube: Anziehschritt (danach eingefrorene Verkürzung). Ohne Eingabe gilt der
Standard (Schraube Schritt 1, Last im letzten Schritt) und wird so angezeigt (grau, kursiv).
Ablage je Randbedingung: `bc["schritt"]` (Schraube) bzw. `bc["schritte"] = {"k": Faktor}`; Schwerkraft: `self.gravity_schritte`."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from src.bc_arten import (Art, einzelfaktor_eingerechnet, SchrittFehler, anziehschritt, art_von_bc, fernpunkt_mit_wert, fernpunkt_sperre,
                          pruefe_schritte, schritt_faktor, schritt_faktoren, schritt_frei, schrittzahl)
from src.fenster.hilfen import _anz_zahl, bc_art, bc_display_text, bc_tree_label

_LASTEN = ("force", "displacement", "temperature", "thermal")


def ist_schraube(bc):
    return bc.get("type") == "force" and art_von_bc(bc) == Art.SCHRAUBE


def nur_lager(bc):
    """Lager ohne Schritte (wirkt in allen Schritten). GW2: der Fernpunkt mit vorgegebener Bewegung hat einen Faktor je
    Schritt auf diese Bewegung (Weg/Drehung), die Sperrung selbst bleibt in allen Schritten."""
    return bc.get("type") == "support" and not fernpunkt_mit_wert(bc)


def fernpunkt_schritt_text(bc, k, n):
    """GW2: Zelltext eines Fernpunkts mit vorgegebener Bewegung im Schritt k, z. B. „Drehung z -3,6°“ (Drehung in Grad)."""
    import math
    _g, w = fernpunkt_sperre(bc)
    f = schritt_faktor(bc, k, n)
    teile = []
    for i, v in enumerate(w):
        if v == 0.0:
            continue
        if i < 3:
            teile.append(f"u{'xyz'[i]} {_anz_zahl(v * f, 'L') + 0.0:g} mm".replace(".", ","))
        else:
            teile.append(f"Drehung {'xyz'[i - 3]} {math.degrees(v * f) + 0.0:.4g}°".replace(".", ","))
    return " · ".join(teile)


def faktor_text(f):
    return f"{float(f):g}".replace(".", ",")


def faktor_aus_text(text):
    """Zelltext → Faktor (Komma oder Punkt); ValueError bei ungültiger Eingabe."""
    f = float(str(text).strip().replace(",", "."))
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError("nicht endlich")
    return f


_VEKTOR_ARTEN = {Art.VERSCHIEBUNG_VEKTOR: "L", Art.KRAFT_VEKTOR: "F", Art.MOMENT: "M", Art.LAGERLAST: "F", Art.FERNLAST: "F",
                 Art.PUNKTLAST: "F", Art.KANTENLAST: "F", Art.STARRE_KOPPLUNG: "F", Art.FERNPUNKT_LAST: "F",
                 Art.SCHWERKRAFT: "G"}   # G = m/s²
_VEKTOR_NAMEN = {Art.VERSCHIEBUNG_VEKTOR: "Verschiebung", Art.KRAFT_VEKTOR: "Kraft", Art.MOMENT: "Drehmoment",
                 Art.LAGERLAST: "Lagerlast", Art.FERNLAST: "Remote-Kraft", Art.PUNKTLAST: "Punktlast",
                 Art.KANTENLAST: "Kantenlast", Art.STARRE_KOPPLUNG: "Starre Kopplung", Art.FERNPUNKT_LAST: "Fernpunkt-Last",
                 Art.SCHWERKRAFT: "Schwerkraft"}


def _einheit(art):
    from src import units as UN
    return "m/s²" if art == "G" else UN.einheit(art)


def _anz(v, art):
    return v if art == "G" else _anz_zahl(v, art)


def ist_vektor_zeile(bc):
    """Last mit Vektor (x, y, z): Verschiebung, Kraft, Drehmoment. Je Schritt Wert je Richtung; bei der Verschiebung
    zusätzlich „frei“ je Richtung (U112)."""
    w = bc.get("value")
    if bc.get("type") not in ("displacement", "force", "gravity") or not (isinstance(w, (list, tuple)) and len(w) == 3):
        return False
    try:
        return art_von_bc(bc) in _VEKTOR_ARTEN
    except ValueError:
        return False


def vektor_art(bc):
    """Einheitenart des Vektors: „L“ (mm), „F“ (N), „M“ (Nm)."""
    return _VEKTOR_ARTEN[art_von_bc(bc)]


def vektor_komponenten(bc, k, n):
    """Wirksame Komponenten im Schritt k von n (intern mm, N, Nm): Zahl oder None (= frei in diesem Schritt)."""
    f = schritt_faktor(bc, k, n)
    m = schritt_frei(bc, k) or [False, False, False]
    return [None if (m[i] or bc["value"][i] is None) else float(bc["value"][i]) * f for i in range(3)]


def vektor_text(bc, k, n):
    """Zelltext eines Vektors: ohne „frei“ kurz „-5;0;0 mm“, Kraft „5;0;0 N“ (Anzeigeeinheit). Ist eine Richtung frei (N83),
    stehen gesperrte und freie Richtungen getrennt und beschriftet: „x -1,67 mm · y frei · z frei“ – gleiches Bild in jedem
    Schritt, auch nach „Gleichmäßig verteilen“."""
    art = vektor_art(bc)
    komp = vektor_komponenten(bc, k, n)
    einh = _einheit(art)
    zahl = lambda v: f"{_anz(v, art) + 0.0:g}".replace(".", ",")      # noqa: E731
    if any(v is None for v in komp):
        return " · ".join(f"{ax} frei" if v is None else f"{ax} {zahl(v)} {einh}" for ax, v in zip("xyz", komp))
    return ";".join(zahl(v) for v in komp) + f" {einh}"


def verteile_faktoren(fak, k):
    """Faktoren je Schritt (Liste, Schritt 1 an Index 0) nach Änderung des Schrittes k (1-basiert): die Schritte davor steigen
    gleichmäßig von 0 bis zum Wert in k, die danach laufen gleichmäßig weiter bis zum Endwert (letzter Schritt, bleibt).
    Ist k der letzte Schritt, steigen alle davor gleichmäßig bis zu ihm (N81)."""
    ns = len(fak)
    k = max(1, min(int(k), ns))
    fk, ende = float(fak[k - 1]), float(fak[-1])
    return [fk * j / k if j < k else (fk if j == k else fk + (ende - fk) * (j - k) / (ns - k)) for j in range(1, ns + 1)]


def ist_wert_zeile(bc):
    """Last mit einem Zahlenwert (Kraft Normal, Druck, Verschiebung Normal, Temperatur): je Schritt der wirkende Wert mit
    Einheit statt eines Faktors. Nicht: Vektoren, Schraube, Verschiebungsfeld, Wert 0 (kein Bezug für einen Faktor)."""
    if bc.get("type") not in ("force", "displacement", "temperature", "thermal") or ist_vektor_zeile(bc) or ist_schraube(bc):
        return False
    try:
        return float(bc.get("value")) != 0.0
    except (TypeError, ValueError):
        return False


def wert_text(bc, k, n):
    """Zelltext einer Zahlenlast im Schritt k: Wert × Faktor in der Anzeigeeinheit, z. B. „25 N“, „-0,5 mm“, „40 K“."""
    from src import units as UN
    art = bc_art(bc)
    v = float(bc["value"]) * schritt_faktor(bc, k, n)
    return f"{_anz_zahl(v, art) + 0.0:g}".replace(".", ",") + " " + UN.einheit(art)


def wert_zu_faktor(bc, text):
    """Eingegebener Wert (Anzeigeeinheit, Einheit am Ende erlaubt) → Faktor zum Wert der Last. ValueError bei Unsinn."""
    from src import units as UN
    art = bc_art(bc)
    t = str(text).strip()
    einh = UN.einheit(art)
    if t.endswith(einh):
        t = t[:-len(einh)].strip()
    return UN.zahl_lesen(t, art) / float(bc["value"])


def schritt_kurztext(bc, n):
    """Kurztext für die Baumzeile bei mehr als einem Schritt, z. B. „Anziehen in Schritt 1“ oder „Faktor je Schritt 0 → 1“.
    Angaben ohne Eingabe (Standard) erscheinen mit „Standard“."""
    if n <= 1:
        return ""
    if bc.get("type") == "support":
        return ""
    if ist_schraube(bc):
        return f"Anziehen in Schritt {anziehschritt(bc)}"
    fak = " → ".join(faktor_text(schritt_faktor(bc, k, n)) for k in range(1, n + 1))
    return f"Schritte {fak}" + ("" if schritt_faktoren(bc) is not None else " (Standard)")


class LastschrittDialog(QDialog):
    """Schritt-Tabelle: Zeile = Randbedingung, Spalte = Schritt. Arbeitet auf Kopien; „Übernehmen“ schreibt zurück."""
    GRAU = QColor(130, 130, 130)

    def __init__(self, fenster, zeilen, parent=None):
        """zeilen: [(Beschriftung, bc oder Schwerkraft-Ersatz-Dict, aktiv)]."""
        super().__init__(parent or fenster)
        self.setWindowTitle("Lastschritte")
        self.setMinimumSize(620, 340)
        self._f = fenster
        self._zeilen = zeilen
        self._arbeit = [dict(b) for _, b, _ in zeilen]            # Arbeitskopien (nur schritt/schritte werden geändert)
        self._extra = 1                                         # vom Nutzer angehängte Spalten (Mindestzahl)
        self._sperre = False
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.tabelle = QTableWidget(len(zeilen), 1)
        self.tabelle.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.tabelle.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                     | QAbstractItemView.AnyKeyPressed)
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.cellChanged.connect(self._zelle_geaendert)
        self.tabelle.cellClicked.connect(self._zelle_geklickt)
        lay.addWidget(self.tabelle, 1)
        zl = QHBoxLayout()
        self.plus_btn = QPushButton("+ Schritt")
        self.plus_btn.setToolTip("Weiteren Schritt anhängen (Faktor 0, bis Sie ihn eingeben)")
        self.plus_btn.clicked.connect(lambda *_: self.schritt_hinzu())
        self.minus_btn = QPushButton("− Schritt")
        self.minus_btn.setToolTip("Letzten Schritt entfernen (nur, wenn ihn nichts mehr braucht)")
        self.minus_btn.clicked.connect(lambda *_: self.schritt_weg())
        self.std_btn = QPushButton("Zeile auf Standard")
        self.std_btn.setToolTip("Nur die gewählte Zeile zurücksetzen (die Schrittzahl bleibt). Standard: Lasten und Verschiebungen "
                                "wirken erst im letzten Schritt voll (davor 0), die Schraube zieht in Schritt 1 an.")
        self.std_btn.clicked.connect(lambda *_: self._zeile_standard())
        self.gleich_btn = QPushButton("Gleichmäßig k/n")
        self.gleich_btn.setToolTip("Gewählte Zeile gleichmäßig auf die Schritte verteilen: Schritt k von n = k/n des Wertes im "
                                   "letzten Schritt (z. B. 0,25 / 0,5 / 0,75 / 1)")
        self.gleich_btn.clicked.connect(lambda *_: self.gleichmaessig(self.tabelle.currentRow()))
        self.alle_btn = QPushButton("Alle auf Standard")
        self.alle_btn.clicked.connect(lambda *_: self._alle_standard())
        for b in (self.plus_btn, self.minus_btn, self.gleich_btn, self.std_btn, self.alle_btn):
            zl.addWidget(b)
        zl.addStretch(1)
        lay.addLayout(zl)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Übernehmen")
        self.bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.bb.accepted.connect(self._ok)
        self.bb.rejected.connect(self.reject)
        lay.addWidget(self.bb)
        self.fuellen()

    # ------------------------------------------------------------------ Rechenkern (ohne Oberfläche prüfbar)
    def _aktive(self):
        return [b for b, (_, _, aktiv) in zip(self._arbeit, self._zeilen) if aktiv]

    def n_rechnung(self):
        """Schrittzahl N der Rechnung mit den aktuellen Eingaben (aktive Zeilen)."""
        try:
            return schrittzahl(self._aktive())
        except SchrittFehler:
            return 1

    def spalten(self):
        return max(self.n_rechnung(), self._extra, 1)

    def _faktor_anzeige(self, i, k):
        return schritt_faktor(self._arbeit[i], k, self.n_rechnung())

    def _faktorliste(self, i):
        b, n = self._arbeit[i], self.n_rechnung()
        return [schritt_faktor(b, j, n) for j in range(1, self.spalten() + 1)]

    def setze_faktor(self, i, k, wert, frei=None, verteilen=False):
        """Faktor der Last in Zeile i im Schritt k (macht die Zeile zur Eingabe: alle Schritte der Tabelle werden fest).
        frei: [x, y, z] bool – Richtungen, in denen eine Wegvorgabe in diesem Schritt NICHT wirkt (nur Verschiebung als Vektor).
        verteilen (N81): die übrigen Schritte gleichmäßig neu verteilen (`verteile_faktoren`), sonst bleiben sie, wie sie sind."""
        b = self._arbeit[i]
        if ist_schraube(b) or nur_lager(b):
            raise SchrittFehler("Für diese Zeile gibt es keinen Faktor (Schraube: Anziehschritt).")
        wert = float(wert)
        if frei is not None and any(frei) and not (b.get("type") == "displacement"
                                                   and art_von_bc(b) == Art.VERSCHIEBUNG_VEKTOR):
            raise SchrittFehler("„frei“ gibt es nur bei einer vorgegebenen Verschiebung als Vektor.")
        k = int(k)
        ns = self.spalten()
        fak = self._faktorliste(i) + [0.0] * max(0, k - ns)
        masken = {j: schritt_frei(b, j) for j in range(1, len(fak) + 1)} if b.get("schritte") is not None else {}
        fak[k - 1] = wert
        if verteilen:
            fak = verteile_faktoren(fak, k)
        tab = {}
        for j, f in enumerate(fak, 1):
            m = [bool(c) for c in frei] if (j == k and frei is not None and any(frei)) else (masken.get(j) if j != k else None)
            tab[str(j)] = {"faktor": f, "frei": m} if m and any(m) else f
        if b.get("schritte") is not None:                       # Schritte hinter der Tabelle (selten) bleiben unverändert
            for key, v in b["schritte"].items():
                if int(key) > len(fak):
                    tab[str(int(key))] = v
        b["schritte"] = tab
        self.fuellen()

    def verteilung_aendert(self, i, k, wert):
        """True, wenn „gleichmäßig verteilen“ nach Eingabe von `wert` (Faktor) im Schritt k andere Faktoren ergibt als „so
        übernehmen“ – nur dann lohnt die Rückfrage (N81)."""
        fak = self._faktorliste(i)
        if len(fak) < 2 or k > len(fak):
            return False
        fak[int(k) - 1] = float(wert)
        return any(abs(a - b) > 1e-9 for a, b in zip(fak, verteile_faktoren(fak, k)))

    def frage_verteilen(self, i, k, wert):
        """N81: Rückfrage nach geänderter Zelle: True = übrige Schritte gleichmäßig verteilen, False = so übernehmen. Ohne
        Unterschied keine Frage. Tests ersetzen `QMessageBox.question`."""
        if not self.verteilung_aendert(i, k, wert):
            return False
        a = QMessageBox.question(
            self, "Lastschritte", "Übrige Schritte wieder gleichmäßig verteilen?\n\n"
            "Ja: die Schritte davor steigen gleichmäßig bis zu diesem Wert, die danach laufen gleichmäßig weiter bis zum Endwert "
            "(letzter Schritt).\nNein: die übrigen Schritte bleiben, wie sie sind.", QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No)
        return a == QMessageBox.Yes

    def setze_vektor(self, i, k, werte, frei, verteilen=False):
        """Wegvorgabe der Zeile i im Schritt k aus den drei Komponenten (mm) und „frei“ je Richtung. Gespeichert wird
        der Faktor zum Wert aus dem Lastdialog; das Verhältnis der Komponenten bleibt in allen Schritten gleich."""
        b = self._arbeit[i]
        if not ist_vektor_zeile(b):
            raise SchrittFehler("Komponenten je Schritt gibt es nur bei Vektor-Lasten (Verschiebung, Kraft, Drehmoment).")
        if any(frei) and b.get("type") != "displacement":
            raise SchrittFehler("„frei“ gibt es nur bei einer vorgegebenen Verschiebung.")
        basis = b["value"]
        faktoren = []
        for j in range(3):
            if frei[j] or basis[j] is None:
                continue
            w = float(werte[j])
            if float(basis[j]) == 0.0:
                if w != 0.0:
                    raise SchrittFehler(f"Richtung {'XYZ'[j]} hat im Lastdialog den Wert 0 – dort zuerst einen Wert "
                                        "eintragen; in den Schritten wird nur skaliert.")
                continue
            faktoren.append(w / float(basis[j]))
        if faktoren and max(faktoren) - min(faktoren) > 1e-9 * max(1.0, max(abs(x) for x in faktoren)):
            raise SchrittFehler("Das Verhältnis der Richtungen ist in allen Schritten gleich (wie im Lastdialog). Ein "
                                "anderes Verhältnis: Wert im Lastdialog ändern.")
        self.setze_faktor(i, k, faktoren[0] if faktoren else 0.0, frei, verteilen)

    def _frage_vektor(self, r, c, werte, frei):
        """N81: Rückfrage „übrige Schritte verteilen?“ für die Eingabe einer Vektor-Zelle (Faktor wie in `setze_vektor`)."""
        b = self._arbeit[r]
        fak = [float(werte[j]) / float(b["value"][j]) for j in range(3)
               if not frei[j] and b["value"][j] is not None and float(b["value"][j]) != 0.0]
        return self.frage_verteilen(r, c, fak[0] if fak else 0.0)

    def _vektor_dialog(self, r, c):
        """Kleiner Dialog: Wert je Richtung (X, Y, Z) und Kästchen „frei“ für Schritt c der Zeile r."""
        from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit
        from src import units as UN
        b = self._arbeit[r]
        komp = vektor_komponenten(b, c, self.n_rechnung())
        art = vektor_art(b)
        weg = b.get("type") == "displacement"
        d = QDialog(self)
        d.setWindowTitle(f"{_VEKTOR_NAMEN[art_von_bc(b)]} in Schritt {c}")
        form = QFormLayout(d)
        felder = []
        for j, ax in enumerate("XYZ"):
            zeile = QHBoxLayout()
            e = QLineEdit("" if komp[j] is None else (f"{round(komp[j], 10):g}" if art == "G" else UN.zahl_text(komp[j], art)))
            cb = QCheckBox("frei")
            cb.setChecked(komp[j] is None)
            cb.setEnabled(b["value"][j] is not None)           # im Lastdialog frei gelassen: immer frei
            e.setEnabled(not cb.isChecked())
            cb.toggled.connect(lambda an, e=e: e.setEnabled(not an))
            zeile.addWidget(e)
            if weg:                                              # „frei“ nur bei der vorgegebenen Verschiebung
                zeile.addWidget(cb)
            form.addRow(f"{ax} ({_einheit(art)}):", zeile)
            felder.append((e, cb))
        if weg:
            form.addRow(QLabel("„frei“: In diesem Schritt ist keine Verschiebung vorgegeben, die Fläche folgt den Kräften."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        form.addRow(bb)

        def ok():
            frei = [cb.isChecked() for _, cb in felder]
            try:
                werte = [0.0 if fr else (float(e.text().replace(",", ".")) if art == "G" else UN.zahl_lesen(e.text(), art)) for (e, _), fr in zip(felder, frei)]
                self.setze_vektor(r, c, werte, frei, self._frage_vektor(r, c, werte, frei))
            except (ValueError, SchrittFehler) as ex:
                QMessageBox.warning(d, "Verschiebung", str(ex) if isinstance(ex, SchrittFehler) else
                                    "Bitte in jedem nicht freien Feld eine Zahl eingeben.")
                return
            d.accept()
        bb.accepted.connect(ok)
        bb.rejected.connect(d.reject)
        from src.ui.input_check import enter_springt_weiter
        enter_springt_weiter(d)                              # B8: Enter schaltet zum nächsten Feld, schließt den Dialog nicht
        d.exec()

    def gleichmaessig(self, i=None):
        """Faktoren gleichmäßig für n Schritte (Zeile i, None/−1: alle Zeilen mit Faktor): Schritt k von n = k/n × Endwert, der
        Endwert ist der Faktor im letzten Schritt (Standard 1; steht dort 0, gilt 1) – ein geänderter Endwert geht also nicht
        verloren (N81). Freie Richtungen bleiben erhalten."""
        n = max(self.spalten(), 1)
        for j in ([i] if i is not None and i >= 0 else range(len(self._arbeit))):
            b = self._arbeit[j]
            if ist_schraube(b) or nur_lager(b):
                continue
            ende = schritt_faktor(b, n, self.n_rechnung())
            ende = ende if abs(ende) > 1e-12 else 1.0
            tab = {}
            for k in range(1, n + 1):
                m = schritt_frei(b, k)
                tab[str(k)] = {"faktor": ende * k / n, "frei": m} if m else ende * k / n
            b["schritte"] = tab
        self.fuellen()

    def setze_anziehschritt(self, i, k):
        b = self._arbeit[i]
        if not ist_schraube(b):
            raise SchrittFehler("Nur die Schraubenvorspannung hat einen Anziehschritt.")
        k = int(k)
        if k <= 1:
            b.pop("schritt", None)                              # Standard: Schritt 1 (Altprojekte unverändert)
        else:
            b["schritt"] = k
        self.fuellen()

    def standard(self, i=None):
        """Eingaben der Zeile i (None: aller Zeilen) verwerfen. Bei einer einzelnen Zeile bleibt die Schrittzahl (N82): würde
        sie ohne diese Zeile sinken, steht der Standard (0 vor dem letzten Schritt, 1 im letzten) ausdrücklich in der Zeile."""
        if i is not None and i >= 0:
            ns = self.n_rechnung()
            b = self._arbeit[i]
            b.pop("schritt", None)
            b.pop("schritte", None)
            if ns > 1 and self.n_rechnung() < ns and not ist_schraube(b) and not nur_lager(b):
                b["schritte"] = {str(k): (1.0 if k == ns else 0.0) for k in range(1, ns + 1)}
            self._extra = max(self._extra, ns)
        else:
            for b in self._arbeit:
                b.pop("schritt", None)
                b.pop("schritte", None)
        self.fuellen()

    def _zeile_standard(self):
        """Knopf „Zeile auf Standard“: nur mit gewählter Zeile (ohne Auswahl nichts – nie versehentlich alle Zeilen)."""
        r = self.tabelle.currentRow()
        if r < 0 or r >= len(self._arbeit):
            self.info.setText("Bitte zuerst eine Zeile anklicken, die auf Standard zurückgesetzt werden soll.")
            return
        self.standard(r)

    def _alle_standard(self):
        """Knopf „Alle auf Standard“: fragt zuerst, wenn dadurch Schritte wegfallen."""
        if self.n_rechnung() > 1 and QMessageBox.question(
                self, "Lastschritte", f"Alle Eingaben aller Zeilen verwerfen? Die Rechnung hat dann nur noch einen Schritt statt "
                f"{self.n_rechnung()}.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.standard(None)

    def schritt_hinzu(self):
        self._extra = self.spalten() + 1
        self.fuellen()

    def schritt_weg(self):
        """Letzten Schritt entfernen, wenn kein Eintrag (Faktor, Anziehschritt) und kein Standard ihn mehr braucht."""
        ns = self.spalten()
        if ns <= 1:
            return False
        sicher = [dict(b) for b in self._arbeit]
        for b in self._arbeit:
            tab = b.get("schritte")
            if tab is not None:
                tab = {k: v for k, v in tab.items() if int(k) < ns}
                b["schritte"] = tab or None
                if b["schritte"] is None:
                    b.pop("schritte")
            if ist_schraube(b) and b.get("schritt") and anziehschritt(b) >= ns:
                if ns - 1 <= 1:
                    b.pop("schritt")
                else:
                    b["schritt"] = ns - 1
        self._extra = ns - 1
        if self.spalten() >= ns:                                # Standard-Last hinter der Schraube braucht den Schritt
            self._arbeit[:] = sicher
            self._extra = ns
            self.info.setText(self.info.text() + "\nDer letzte Schritt wird noch gebraucht (Anziehschritt oder Faktor).")
            return False
        self.fuellen()
        return True

    def pruefen(self):
        """SchrittFehler mit Text, wenn eine Eingabe ungültig ist; sonst None."""
        for b in self._arbeit:
            try:
                pruefe_schritte(b)
            except SchrittFehler as e:
                return str(e)
        return None

    # ------------------------------------------------------------------ Anzeige
    def fuellen(self):
        self._sperre = True
        try:
            ns = self.spalten()
            n = self.n_rechnung()
            t = self.tabelle
            t.setColumnCount(1 + ns)
            t.setHorizontalHeaderLabels(["Randbedingung"] + [f"Schritt {k}" for k in range(1, ns + 1)])
            t.horizontalHeader().setStretchLastSection(False)
            t.setColumnWidth(0, 250)
            for k in range(1, ns + 1):
                t.setColumnWidth(k, 215)
            kursiv = QFont(t.font())
            kursiv.setItalic(True)
            for i, (name, _, aktiv) in enumerate(self._zeilen):
                b = self._arbeit[i]
                it = QTableWidgetItem(name + ("" if aktiv else " (inaktiv)"))
                it.setFlags(Qt.ItemIsEnabled)
                t.setItem(i, 0, it)
                for k in range(1, ns + 1):
                    c = QTableWidgetItem()
                    c.setTextAlignment(Qt.AlignCenter)
                    if nur_lager(b):
                        c.setFlags(Qt.ItemIsEnabled)
                    elif ist_schraube(b):
                        j = anziehschritt(b)
                        c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        c.setText("● Anziehen" if k == j else ("eingefroren" if k > j else "–"))
                        c.setToolTip("Klick: in diesem Schritt anziehen. Vor dem Anziehen ist die Schraube spannungslos, "
                                     "danach bleibt ihre Verkürzung eingefroren und die Kraft folgt der Steifigkeit.")
                        if "schritt" not in b:
                            c.setFont(kursiv)
                            c.setForeground(QBrush(self.GRAU))
                    else:
                        c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsEditable | Qt.ItemIsSelectable)
                        c.setText(faktor_text(self._faktor_anzeige(i, k)))
                        c.setToolTip("Faktor: Wert im Lastfall × Faktor wirkt in diesem Schritt (0 = aus).")
                        if ist_wert_zeile(b):                         # wirkender Wert mit Einheit statt Faktor
                            c.setText(wert_text(b, k, n))
                            c.setToolTip("Wert in diesem Schritt (Doppelklick: Zahl eingeben, 0 = aus). Gespeichert wird der "
                                         "Faktor zum Wert aus dem Lastdialog.")
                        if fernpunkt_mit_wert(b):                     # GW2: vorgegebene Bewegung am Fernpunkt
                            c.setText(fernpunkt_schritt_text(b, k, n) + f" (×{faktor_text(self._faktor_anzeige(i, k))})")
                            c.setToolTip("Vorgegebene Bewegung des Fernpunkts in diesem Schritt (Doppelklick: Faktor eingeben, "
                                         "z. B. 0,5 = halbe Drehung). Die Sperrung wirkt in allen Schritten.")
                        if ist_vektor_zeile(b):                       # Wert je Richtung, „frei“ ankreuzbar (U112)
                            c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                            c.setText(vektor_text(b, k, n))
                            c.setToolTip("Klick: Wert je Richtung (X, Y, Z) eingeben" + (" oder „frei“ ankreuzen." if b.get("type") == "displacement" else "."))
                        if b.get("schritte") is None:
                            c.setFont(kursiv)
                            c.setForeground(QBrush(self.GRAU))
                            c.setToolTip(c.toolTip() + "\nStandard (nicht eingegeben): 0 vor dem letzten, 1 im letzten Schritt.")
                    if not aktiv:
                        c.setForeground(QBrush(self.GRAU))
                    t.setItem(i, k, c)
            text = (f"Die Rechnung hat {n} Schritt{'e' if n != 1 else ''}. Zeile = Randbedingung, Spalte = Schritt. "
                    "Lasten: Faktor je Schritt; Schraube: Klick auf den Anziehschritt. Graue Kursivschrift = Standard "
                    "(Schraube Schritt 1, Lasten im letzten Schritt); Lager wirken in allen Schritten – beim Fernpunkt folgt die "
                    "vorgegebene Drehung bzw. der Weg dem Faktor je Schritt. Vektor-Lasten (Verschiebung, Kraft, Drehmoment): "
                    "Klick auf die Zelle – Wert je Richtung X, Y, Z; bei der Verschiebung auch „frei“ ankreuzen (dann steht „x … · y frei“). "
                    "Standard heißt: Last oder Verschiebung wirkt erst im letzten Schritt voll (davor 0), die Schraube zieht in "
                    "Schritt 1 an; „Zeile auf Standard“ setzt nur die gewählte Zeile zurück, die Schrittzahl bleibt.")
            if n == 1:
                text += " Mit einer Schraubenvorspannung und einer Last rechnet das Programm ohne Eingabe zwei Schritte."
            self.info.setText(text)
            breite = 250 + 215 * ns + 60                          # alle Schritte ohne Schiebeleiste sichtbar (Bildschirmbreite begrenzt)
            if self.width() < breite:
                self.resize(min(breite, 1500), self.height())
            self.minus_btn.setEnabled(ns > 1)
            self.std_btn.setEnabled(bool(self._zeilen))
        finally:
            self._sperre = False

    def zellen_text(self):
        """Tabelleninhalt als Liste von Zeilen (für Tests)."""
        t = self.tabelle
        return [[t.item(r, c).text() for c in range(t.columnCount())] for r in range(t.rowCount())]

    def _zelle_geaendert(self, r, c):
        if self._sperre or c < 1:
            return
        text = self.tabelle.item(r, c).text()
        try:
            b = self._arbeit[r] if r < len(self._arbeit) else {}
            f = wert_zu_faktor(b, text) if ist_wert_zeile(b) else faktor_aus_text(text)
            self.setze_faktor(r, c, f, verteilen=self.frage_verteilen(r, c, f) if r < len(self._arbeit) else False)
        except (ValueError, SchrittFehler):
            self.info.setText(f"„{text}“ ist keine Zahl – Eingabe verworfen.")
            self.fuellen()

    def _zelle_geklickt(self, r, c):
        if c >= 1 and r < len(self._arbeit) and ist_schraube(self._arbeit[r]):
            self.setze_anziehschritt(r, c)
        elif c >= 1 and r < len(self._arbeit) and ist_vektor_zeile(self._arbeit[r]):
            self._vektor_dialog(r, c)

    def _ok(self):
        fehler = self.pruefen()
        if fehler:
            QMessageBox.warning(self, "Lastschritte", fehler)
            return
        self.accept()

    def ergebnis(self):
        """Eingaben je Zeile: [(schritt oder None, schritte oder None)] in der Reihenfolge der Zeilen."""
        return [(b.get("schritt"), b.get("schritte")) for b in self._arbeit]


class LastschritteMixin:
    # ------------------------------------------------------------------ Eingabe
    def _schwerkraft_bc(self):
        """Ersatz-Randbedingung der Schwerkraft für Schrittzahl und Tabelle (nur wenn eingeschaltet)."""
        if not (hasattr(self, "gravity_checkbox") and self.gravity_checkbox.isChecked()):
            return None
        try:
            g = [float(t.text().replace(",", ".")) for t in (self.grav_x, self.grav_y, self.grav_z)]
        except ValueError:
            g = [0.0, 0.0, -9.81]
        bc = {"type": "gravity", "art": Art.SCHWERKRAFT, "value": g, "key": "global_gravity"}
        if getattr(self, "gravity_schritte", None):
            bc["schritte"] = dict(self.gravity_schritte)
        return bc

    def _schritt_zeilen(self):
        """[(Beschriftung, bc, aktiv)] der Randbedingungen, die Schritte kennen (Lasten, Schrauben, Temperatur, Schwerkraft)."""
        out = []
        for b in self.bcs:
            typ = b.get("type")
            if typ not in _LASTEN and not fernpunkt_mit_wert(b):     # GW2: Fernpunkt mit Drehung/Weg
                continue
            try:
                if ist_vektor_zeile(b):                         # Werte stehen nur in den Schritt-Spalten
                    name = _VEKTOR_NAMEN[art_von_bc(b)]
                    gleich = [x for x in self.bcs if x.get("type") in ("displacement", "force") and ist_vektor_zeile(x)
                              and art_von_bc(x) == art_von_bc(b)]
                    if len(gleich) > 1:
                        name += f" {gleich.index(b) + 1}"
                elif ist_wert_zeile(b):                         # Name ohne Wert: „Kraft Normal“, „Druck“, „Temperatur (alle Bauteile)“
                    name = str(b.get("subtype") or typ).split(" (")[0]
                    if typ == "temperature" and "(" in str(b.get("display") or ""):
                        name = "Temperatur " + str(b["display"])[str(b["display"]).rfind("("):]
                    gleich = [x for x in self.bcs if ist_wert_zeile(x) and str(x.get("subtype") or x.get("type")).split(" (")[0] == name]
                    if len(gleich) > 1:
                        name += f" {gleich.index(b) + 1}"
                else:
                    name = bc_tree_label(typ, b.get("display") or bc_display_text(typ, b.get("subtype"), b.get("value"),
                                                                                  b.get("art"), b.get("t_umgebung")))
            except Exception:  # noqa: BLE001 – Beschriftung ist nur Komfort
                name = str(b.get("subtype") or typ)
            out.append((name, b, bool(b.get("active", True))))
        g = self._schwerkraft_bc()
        if g is not None:
            out.append(("Schwerkraft", g, True))
        return out

    def schrittzahl_modell(self):
        """Zahl der Lastschritte N, die sich aus den Eingaben ergibt (1 ohne Angaben und ohne Schraube mit Last)."""
        bcs = [b for b in self._active_bcs() if not nur_lager(b)]
        g = self._schwerkraft_bc()
        if g is not None:
            bcs.append(g)
        try:
            return schrittzahl(bcs)
        except SchrittFehler:
            return 1

    def on_lastschritte(self, auswahl=None):
        """Schritt-Tabelle öffnen (Knopf über dem Modellbaum, Rechtsklick auf eine Last)."""
        zeilen = self._schritt_zeilen()
        if not zeilen:
            QMessageBox.information(self, "Lastschritte", "Es gibt noch keine Last, Schraubenvorspannung, "
                                    "Temperaturänderung oder Schwerkraft, die man auf Schritte verteilen könnte.")
            return None
        dlg = LastschrittDialog(self, zeilen, self)
        self._lastschritt_dialog = dlg                         # für Tests
        if auswahl is not None:
            for i, (_, b, _) in enumerate(zeilen):
                if b.get("key") == auswahl:
                    dlg.tabelle.setCurrentCell(i, 1)
        if dlg.exec() != QDialog.Accepted:
            return None
        return self.uebernimm_lastschritte(zeilen, dlg.ergebnis())

    def uebernimm_lastschritte(self, zeilen, ergebnis):
        """Eingaben des Dialogs in die Randbedingungen schreiben; gebucht als ein Schritt in „Rückgängig“."""
        geaendert = False
        for (_, b, _), (schritt, schritte) in zip(zeilen, ergebnis):
            alt = (b.get("schritt"), b.get("schritte"))
            if alt == (schritt, schritte):
                continue
            geaendert = True
            if b.get("type") == "gravity":
                self.gravity_schritte = dict(schritte) if schritte else None
                continue
            for k, v in (("schritt", schritt), ("schritte", schritte)):
                if v is None:
                    b.pop(k, None)
                else:
                    b[k] = v
        if self.schrittzahl_modell() == 1:                  # LS1: ein Schritt → Faktor in den Wert einrechnen (Baum = Rechnung)
            for _, b, _ in zeilen:
                if b.get("type") != "gravity" and self._einzelfaktor_einrechnen(b):
                    geaendert = True
        if geaendert:
            self._mark_results_stale("Lastschritte geändert")
        self._refresh_load_case_labels()
        self._sync_load_case_columns()                      # LS2: Spalten „LF n“ zeigen den eingerechneten Wert
        for _, b, _ in zeilen:                              # N49: ein geöffnetes Eigenschaftsfeld zeigt den neuen Wert
            if b.get("key"):
                self._eigenschaften_folgen(b["key"])
        n = self.schrittzahl_modell()
        self.statusBar().showMessage(f"Lastschritte: {n} Schritt{'e' if n != 1 else ''}" + (" (geändert)" if geaendert else ""))
        return geaendert

    @staticmethod
    def _einzelfaktor_einrechnen(b):
        """Bei einem Schritt steht der gewirkte Wert in bc["value"] (Faktor 1): Baum, Eigenschaftsfeld und Lastschrittfenster
        zeigen dann dieselbe Zahl wie die Rechnung (Befund N1)."""
        from src.bc_arten import fernpunkt_einzelfaktor
        fp = fernpunkt_einzelfaktor(b)                       # GW2: Fernpunkt – Faktor in die vorgegebene Bewegung
        if fp is not None:
            b.pop("schritte", None)
            b["rp_wert"] = fp["rp_wert"]
            return True
        r = einzelfaktor_eingerechnet(b)
        if r is None:
            return False
        from src.bc_arten import schritt_faktoren
        faktor = float(schritt_faktoren(b)[1])               # vor dem Überschreiben der Tabelle
        tab = b.get("load_cases")
        if isinstance(tab, dict):                            # LS2: Lastfall-Tabelle trägt den Faktor mit (sonst rechnet LF 1 den alten Wert)
            b["load_cases"] = {k: ([None if c is None else float(f"{float(c) * faktor:.12g}") for c in e]
                                   if isinstance(e, (list, tuple)) else float(f"{float(e) * faktor:.12g}"))
                               for k, e in tab.items()}
        b["value"], b["schritte"] = r
        if all(not isinstance(w, dict) for w in b["schritte"].values()):
            b.pop("schritte")                                # Faktor 1 = keine Angabe
        if b.get("type") == "temperature" and "ΔT = " in str(b.get("display") or ""):
            rest = str(b["display"]).split(" K", 1)[1] if " K" in str(b["display"]) else ""
            b["display"] = f"ΔT = {float(b['value']):g} K" + rest
        return True

    def setze_lastschritte(self, key, schritt=None, schritte=None):
        """Angaben einer Randbedingung (Schlüssel `key` oder "gravity") ohne Dialog setzen (Tests); prüft wie der Dialog.
        Ohne Angabe (beide None) gilt wieder der Standard."""
        zeilen = self._schritt_zeilen()
        for i, (_, b, _) in enumerate(zeilen):
            if b.get("key") == key or (key == "gravity" and b.get("type") == "gravity"):
                tab = {str(int(k)): (dict(v) if isinstance(v, dict) else float(v)) for k, v in schritte.items()} if schritte else None
                probe = {k: v for k, v in b.items() if k not in ("schritt", "schritte")}
                probe.update({k: v for k, v in (("schritt", schritt), ("schritte", tab)) if v is not None})
                pruefe_schritte(probe)
                ergebnis = [(x.get("schritt"), x.get("schritte")) for _, x, _ in zeilen]
                ergebnis[i] = (schritt, tab)
                return self.uebernimm_lastschritte(zeilen, ergebnis)
        raise KeyError(key)

    # ------------------------------------------------------------------ Ergebnis: Auswahl „Schritt k von N“
    def _baue_schritt_auswahl(self, eval_form):
        """Auswahlfeld „Schritt“ unter dem Lastfall (nur sichtbar bei mehr als einem Schritt)."""
        self.schritt_combo = QComboBox()
        self.schritt_combo.setToolTip("Ergebnis dieses Lastschritts anzeigen (alle Schritte sind gerechnet; Standard: letzter "
                                      "Schritt). Gilt für Felder, Kontaktstatus, Schraubenkräfte und Lagerreaktionen.")
        self.schritt_combo.currentIndexChanged.connect(self._on_schritt_changed)
        self.schritt_label = QLabel("Schritt:")
        eval_form.addRow(self.schritt_label, self.schritt_combo)
        self.schritt_label.hide()
        self.schritt_combo.hide()
        self._schritt_ansichten = {}
        # Schritte nacheinander zeigen (PR8): Zeitgeber geht Schritt für Schritt bis zum letzten und bleibt dort stehen
        from PySide6.QtCore import QTimer
        self.schritt_abspiel_btn = QPushButton("▶ Schritte abspielen")
        self.schritt_abspiel_btn.setCheckable(True)
        self.schritt_abspiel_btn.setToolTip("Öffnet das Abspielfenster und zeigt die Lastschritte und Zwischenstellungen "
                                            "nacheinander (Regler, Tempo, Pause, Bereich, Endlosschleife); stoppt am Ende "
                                            "des Bereichs")
        self._schritt_timer = QTimer(self)
        self._schritt_timer.setInterval(900)
        self._schritt_timer.timeout.connect(self._schritt_abspiel_tick)
        self.schritt_abspiel_btn.toggled.connect(self._on_schritt_abspielen)
        eval_form.addRow("", self.schritt_abspiel_btn)
        self.schritt_abspiel_btn.hide()
        self._baue_wiedergabe(eval_form)                       # UA4: Schritt zurück/vor, Tempo, Zwischenbilder
        self.schritt_combo.currentIndexChanged.connect(lambda *_: self._schritt_abspiel_sync())

    @staticmethod
    def _voll_ergebnis(res):
        """Gesamtergebnis eines Lastfalls (letzter Schritt mit der Liste der früheren) zu einer Anzeige-Ansicht."""
        if isinstance(res, dict):
            return res.get("_voll", res)
        return res

    @staticmethod
    def _schrittzahl_von(voll):
        return 1 + len((voll or {}).get("schritte") or [])

    def _schritt_ansicht(self, voll, s):
        """Ergebnis-Wörterbuch für Schritt s von `voll`: der letzte Schritt ist `voll` selbst; ein früherer wird als flache
        Kopie des Schritts mit `schritte` (Liste der früheren Schritte) und `_voll` bereitgestellt (gehalten, damit die
        Identität stabil bleibt)."""
        n = self._schrittzahl_von(voll)
        s = max(1, min(int(s), n))
        if s == n:
            return voll
        cache = self._schritt_ansichten
        schluessel = (id(voll), s)
        ans = cache.get(schluessel)
        if ans is not None and ans.get("_voll") is voll:
            return ans
        from src.geometry import grid_frame as GF
        step = voll["schritte"][s - 1]
        GF.ergebnis_ins_modell(step, self._grid_R())            # idempotent; die Schnittstelle nutzt dasselbe Wörterbuch
        ans = dict(step)
        ans["schritte"] = voll["schritte"]
        ans["_voll"] = voll
        cache[schluessel] = ans
        return ans

    def _aktueller_schritt(self):
        """Gewählter Schritt (1…N) der Anzeige."""
        res = getattr(self, "computed_results", None)
        if not isinstance(res, dict):
            return 1
        return int(res.get("schritt") or self._schrittzahl_von(self._voll_ergebnis(res)))

    def _update_schritt_selector(self):
        """Auswahlfeld aus dem angezeigten Lastfall füllen; Standard letzter Schritt."""
        if not hasattr(self, "schritt_combo"):
            return
        res = getattr(self, "computed_results", None)
        voll = self._voll_ergebnis(res)
        n = self._schrittzahl_von(voll) if isinstance(voll, dict) else 1
        self._schritt_ansichten = {}                           # nur die gerade angezeigte Ansicht bleibt gehalten
        if isinstance(res, dict) and "_voll" in res:
            self._schritt_ansichten[(id(voll), int(res["schritt"]))] = res
        self.schritt_combo.blockSignals(True)
        self.schritt_combo.clear()
        for k in range(1, n + 1):
            self.schritt_combo.addItem(f"Schritt {k} von {n}", k)
        self.schritt_combo.setCurrentIndex(max(0, min(n, self._aktueller_schritt()) - 1))
        self.schritt_combo.blockSignals(False)
        show = n > 1
        self.schritt_label.setVisible(show)
        self.schritt_combo.setVisible(show)
        self._schritt_abspiel_sync()

    def _schritt_combo_setzen(self, voll, s):
        """Auswahlfeld auf die Schrittzahl von `voll` bringen und Schritt s wählen (ohne Signal)."""
        n = self._schrittzahl_von(voll)
        s = max(1, min(int(s), n))
        self.schritt_combo.blockSignals(True)
        if self.schritt_combo.count() != n:
            self.schritt_combo.clear()
            for k in range(1, n + 1):
                self.schritt_combo.addItem(f"Schritt {k} von {n}", k)
        self.schritt_combo.setCurrentIndex(s - 1)
        self.schritt_combo.blockSignals(False)
        self.schritt_label.setVisible(n > 1)
        self.schritt_combo.setVisible(n > 1)
        self._schritt_abspiel_sync()
        return s

    def _on_schritt_changed(self, idx):
        if self._praezise_anzeige_aktiv():                     # PR8: Schritte des Exact-Ergebnisses
            return self._praezise_schritt_gewaehlt(idx)
        s = self.schritt_combo.itemData(idx)
        if s is None:
            return
        voll = self._voll_ergebnis(getattr(self, "computed_results", None))
        if not isinstance(voll, dict):
            return
        ziel = self._schritt_ansicht(voll, s)
        if ziel is self.computed_results:
            return
        self._ergebnis_anzeigen(ziel)
        self.statusBar().showMessage(f"Schritt {int(s)} von {self._schrittzahl_von(voll)} angezeigt")

    def zeige_schritt(self, s):
        """Lastschritt s (1…N) des angezeigten Lastfalls anzeigen (Schnittstelle, Tests)."""
        voll = self._voll_ergebnis(getattr(self, "computed_results", None))
        n = self._schrittzahl_von(voll) if isinstance(voll, dict) else 0
        if not 1 <= int(s) <= n:
            raise KeyError(f"Lastschritt {s} nicht gerechnet (1 … {n})")
        i = int(s) - 1
        if i == self.schritt_combo.currentIndex():
            self._on_schritt_changed(i)
        self.schritt_combo.setCurrentIndex(i)
