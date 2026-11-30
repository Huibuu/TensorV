"""Konvergenzstudie in der Oberfläche (Paket C2, Doku 45 § Oberfläche): Dialog (Stufen, Größen, Voranschlag), Lauf mit dem
vorhandenen Fortschrittsfenster, Diagramm „Wert über Voxelkante“ mit Extrapolation und Band, Eintrag im Auswertungsbaum
(im Projekt gespeichert) und die Empfehlung mit einem Klick („Auflösung auf N erhöhen“, „Submodell hier“).
Der Kern (Rechnen, Auswerten, Empfehlen) steht in `src/postprocessing/konvergenz.py`; hier nur die Anbindung."""
import time

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QStandardItem
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from src import units as UN
from src.ui.diagramm import Diagramm
from src.fenster.hilfen import ue
from src.postprocessing import konvergenz as KV

# Einstufung in Worten (ohne Zahlen, gilt in jedem Einheitensystem)
SATZ = {
    KV.KONVERGIERT: "Das Ergebnis ändert sich beim Verfeinern kaum noch – das Netz ist für diese Größe fein genug.",
    KV.LANGSAM: "Das Ergebnis nähert sich einem Grenzwert, aber noch zu langsam: die Unsicherheit liegt über 5 %.",
    KV.NICHT_MONOTON: "Das Ergebnis springt beim Verfeinern hin und her (Lage des Gitters dominiert) – keine Extrapolation.",
    KV.SINGULARITAET: "Der Wert wächst mit jeder Verfeinerung, das Maximum liegt an einer scharfen Kante oder am Lagerrand: "
                      "er konvergiert nicht und ist kein Festigkeitswert.",
    KV.NICHT_KONVERGIERT: "Die Änderungen beim Verfeinern werden nicht kleiner – die Stufen liegen noch vor dem Bereich, in dem "
                          "sich eine Konvergenz zeigt. Keine Extrapolation.",
    KV.ZWEI_STUFEN: "Nur zwei Stufen: Richtung und Größe der Änderung sind bekannt, die Ordnung nicht.",
    KV.NICHT_AUSWERTBAR: "Nicht auswertbar (Werte fehlen, z. B. Messpunkt außerhalb des Materials oder kein festes Lager).",
}
FARBE = {KV.KONVERGIERT: "#1e8449", KV.LANGSAM: "#b9770e", KV.NICHT_MONOTON: "#b9770e", KV.ZWEI_STUFEN: "#b9770e",
         KV.NICHT_KONVERGIERT: "#c0392b", KV.SINGULARITAET: "#c0392b", KV.NICHT_AUSWERTBAR: "#7f8c8d"}


# ---------------------------------------------------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------------------------------------------------
def projekt_aus_fenster(w):
    """`Projekt` der Python-Schnittstelle um das laufende Hauptfenster (kein neues Fenster): `studie` rechnet so über denselben
    Weg wie im Programm. Dialoge erscheinen wirklich (Modellprüfung, Rückfragen)."""
    from src.fem_api import Projekt
    p = Projekt.__new__(Projekt)
    p._w = w
    p.pfad = getattr(w, "project_file", None) or ""
    p.meldungen = []
    p.erlaube_grosses_netz = False
    return p


def _feldname(feld):
    """„Spannung Von-Mises (MPa)“ → „Spannung Von-Mises“ (die Einheit steht an der Achse in der Anzeigeeinheit)."""
    f = str(feld)
    return f[:f.rindex("(")].rstrip() if f.endswith(")") and "(" in f else f


def _anzeige(g):
    """(Faktor, Einheit) der Größe in der Anzeigeeinheit des Programms."""
    art = g["art"]
    if art in ("max", "punkt"):
        return UN.feld_faktor(g["feld"]), UN.feld_einheit(g["feld"])
    if art == "umax":
        return UN.faktor("L"), UN.einheit("L")
    return UN.faktor("F"), UN.einheit("F")


def _zahl(x, fmt=".5g"):
    return "–" if x is None else format(float(x), fmt)


def _dauer(s):
    s = int(round(s))
    return f"{s} s" if s < 90 else f"{s // 60} min {s % 60:02d} s"


def _gb(b):
    return "?" if b is None else f"{b / 2**30:.1f}".replace(".", ",") + " GB"


def vorschlag(projekt, stufen=3, faktor=1.5):
    """Vorschlag für die feinste Stufe aus der Voxelzahl: die eingestellte Auflösung, sonst die größte, die in GPU- und
    Arbeitsspeicher passt. Rückgabe (Auflösung, Hinweis oder "")."""
    res0 = projekt.aufloesung
    res = res0
    while res > 16:
        if KV._stufe_passt(projekt.vorschau(res))[0]:
            break
        res = int(res * 0.95)
    hinweis = ""
    if res != res0:
        hinweis = (f"Die eingestellte Auflösung {res0} passt nicht in den Speicher; als feinste Stufe wird {res} vorgeschlagen.")
    return res, hinweis


# ---------------------------------------------------------------------------------------------------------------------
# Dialog: Stufen und Größen wählen
# ---------------------------------------------------------------------------------------------------------------------
class KonvergenzDialog(QDialog):
    """Auswahl für `KV.studie`. `optionen()` liefert aufloesungen (grob → fein) und groessen."""

    def __init__(self, fenster):
        super().__init__(fenster)
        self.setWindowTitle("Konvergenzstudie")
        self.setMinimumWidth(640)
        self._w = fenster
        self._p = projekt_aus_fenster(fenster)
        self._plan = None
        lay = QVBoxLayout(self)
        erkl = QLabel("<b>Ist das Netz fein genug?</b> Dieselbe Aufgabe wird mit 2–3 Auflösungen gerechnet; je Größe zeigt die "
                      "Studie, ob sich der Wert beim Verfeinern einem Grenzwert nähert (mit Extrapolation und Unsicherheit), und "
                      "empfiehlt, was zu tun ist. <i>Das Ergebnis im Fenster wird dabei durch das der feinsten Stufe ersetzt.</i>")
        erkl.setWordWrap(True)
        lay.addWidget(erkl)

        box = QGroupBox("Stufen")
        bl = QVBoxLayout(box)
        f = QFormLayout()
        self.n_stufen = QComboBox()
        self.n_stufen.addItem("3 Stufen (mit Ordnung und Extrapolation)", 3)
        self.n_stufen.addItem("2 Stufen (nur Richtung und Differenz)", 2)
        self.fein = QSpinBox()
        self.fein.setRange(16, max(int(fenster.res_spinbox.maximum()), 16))
        self.faktor = QDoubleSpinBox()
        self.faktor.setRange(1.2, 3.0)
        self.faktor.setSingleStep(0.1)
        self.faktor.setDecimals(2)
        res, hinweis = vorschlag(self._p)
        self.fein.setValue(res)
        self.faktor.setValue(1.5)
        f.addRow("Anzahl:", self.n_stufen)
        f.addRow("Feinste Auflösung (Voxel entlang der längsten Kante):", self.fein)
        f.addRow("Verhältnis benachbarter Stufen:", self.faktor)
        bl.addLayout(f)
        self.tabelle = QTableWidget(0, 7)
        self.tabelle.setHorizontalHeaderLabels(["Stufe", "Auflösung", "Voxel", "Kante", "GPU", "RAM", "Dauer"])
        self.tabelle.verticalHeader().setVisible(False)
        self.tabelle.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabelle.setSelectionMode(QAbstractItemView.NoSelection)
        self.tabelle.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tabelle.setFixedHeight(140)
        bl.addWidget(self.tabelle)
        self.plan_label = QLabel(hinweis)
        self.plan_label.setWordWrap(True)
        bl.addWidget(self.plan_label)
        lay.addWidget(box)

        gb = QGroupBox("Größen")
        gl = QVBoxLayout(gb)
        self.frueh = QCheckBox("Früh beenden, wenn sich nach der zweiten Stufe nichts mehr ändert (spart die feinste Stufe)")
        self.frueh.setChecked(True)
        self.frueh.setToolTip("Ändern sich alle Größen zwischen den ersten beiden Stufen um höchstens 0,5 %, bringt eine feinere\n"
                              "Stufe nichts. Das Fenster zeigt dann das Ergebnis der letzten gerechneten Stufe.")
        lay.addWidget(self.frueh)
        self.c_max = QCheckBox("Maximum der Von-Mises-Spannung (mit Ort)")
        self.c_max.setChecked(True)
        self.c_u = QCheckBox("Größte Verschiebung")
        self.c_u.setChecked(True)
        self.c_r = QCheckBox("Summe der Lagerkräfte (nur feste Lager)")
        self.c_r.setChecked(True)
        for c in (self.c_max, self.c_u, self.c_r):
            gl.addWidget(c)
        gl.addWidget(QLabel("Messpunkte (Wert an einem Ort, Modellsystem):"))
        self.punkte = QListWidget()
        self.punkte.setMaximumHeight(90)
        gl.addWidget(self.punkte)
        self._quellen()
        zeile = QHBoxLayout()
        self.px, self.py, self.pz = (QDoubleSpinBox() for _ in range(3))
        for sp in (self.px, self.py, self.pz):
            sp.setRange(UN.anzeige(-1e9, "L"), UN.anzeige(1e9, "L"))
            sp.setDecimals(4)
            zeile.addWidget(sp)
        self.pfeld = QComboBox()
        felder = [fenster.result_combo.itemText(i) for i in range(fenster.result_combo.count())] or [KV.VM]
        for n in felder:
            if n.startswith(("Spannung", "Verschiebung")):
                self.pfeld.addItem(UN.feld_anzeigename(n), n)
        if self.pfeld.count() == 0:
            self.pfeld.addItem(UN.feld_anzeigename(KV.VM), KV.VM)
        zeile.addWidget(self.pfeld, 1)
        self.punkt_btn = QPushButton("Punkt hinzufügen")
        self.punkt_btn.clicked.connect(self._punkt_neu)
        zeile.addWidget(self.punkt_btn)
        gl.addWidget(QLabel(f"Neuer Punkt: x, y, z ({UN.einheit('L')}) und Feld"))
        gl.addLayout(zeile)
        lay.addWidget(gb)

        self.tasten = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.rechnen_btn = self.tasten.button(QDialogButtonBox.Ok)
        self.rechnen_btn.setText("Studie rechnen")
        self.tasten.accepted.connect(self.accept)
        self.tasten.rejected.connect(self.reject)
        lay.addWidget(self.tasten)
        for sig in (self.n_stufen.currentIndexChanged, self.fein.valueChanged, self.faktor.valueChanged):
            sig.connect(self._aktualisieren)
        self._aktualisieren()

    # ------------------------------------------------------------------ Messpunkte
    def _quellen(self):
        """Messpunkte aus Pfad (Anfang, Mitte, Ende) und Sonde (letzter Punkt des Punkt-Inspektors)."""
        w = self._w
        try:
            pl = getattr(w, "_path_line", None)
            if pl is not None:
                a, b = np.asarray(pl[0], dtype=float), np.asarray(pl[1], dtype=float)
                for text, p in (("Pfad Anfang", a), ("Pfad Mitte", 0.5 * (a + b)), ("Pfad Ende", b)):
                    self._punkt_zeile(text, w._pt_modell(p), KV.VM, False)
            lp = getattr(w, "_last_pick_point", None)
            if lp is not None and getattr(w, "computed_results", None):
                self._punkt_zeile("Sonde (letzter Punkt)", w._pt_modell(w._undeformed_point(lp)), KV.VM, False)
        except Exception:                                            # noqa: BLE001 – Vorschläge sind Zusatz
            pass

    def _punkt_zeile(self, text, ort, feld, an=True):
        o = [float(c) for c in ort]
        it = QListWidgetItem(f"{text}: {UN.feld_anzeigename(_feldname(feld))} bei ({UN.anzeige(o[0], 'L'):.4g}; "
                             f"{UN.anzeige(o[1], 'L'):.4g}; {UN.anzeige(o[2], 'L'):.4g}) {UN.einheit('L')}")
        it.setData(Qt.UserRole, {"text": text, "ort": o, "feld": feld})
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
        it.setCheckState(Qt.Checked if an else Qt.Unchecked)
        self.punkte.addItem(it)
        return it

    def _punkt_neu(self):
        ort = [UN.intern(sp.value(), "L") for sp in (self.px, self.py, self.pz)]
        self._punkt_zeile("Punkt", ort, self.pfeld.currentData(), True)

    # ------------------------------------------------------------------ Voranschlag
    def aufloesungen(self):
        return KV.stufen_aufloesungen(self.fein.value(), self.n_stufen.currentData(), self.faktor.value())

    def _aktualisieren(self, *_):
        try:
            res = self.aufloesungen()
            self._plan = KV.plan(self._p, aufloesungen=res)
        except Exception as e:                                       # noqa: BLE001 – z. B. gröbste Stufe unter 8 Voxel
            self._plan = None
            self.tabelle.setRowCount(0)
            self.plan_label.setText(f"<span style='color:#c0392b'>{e}</span>")
            self.rechnen_btn.setEnabled(False)
            return
        stufen = self._plan["stufen"]
        self.tabelle.setRowCount(len(stufen))
        for i, v in enumerate(stufen):
            zellen = [str(i + 1), str(v["aufloesung"]), KV._z(v["voxel"]), ue(v["kante_mm"], "L", ".3g"),
                      _gb(v["gpu_bedarf"]), _gb(v["ram_bedarf"]), _dauer(v["dauer_s"])]
            tips = {4: f"GPU-Speicher: frei {_gb(v['gpu_frei'])}", 5: f"Arbeitsspeicher: frei {_gb(v.get('ram_frei'))}"}
            for j, z in enumerate(zellen):
                it = QTableWidgetItem(z)
                if j in tips:
                    it.setToolTip(tips[j])
                if not v["passt"]:
                    it.setForeground(QBrush(QColor("#c0392b")))
                    it.setToolTip("Zu teuer: " + v["grund"] + " – wird übersprungen.")
                self.tabelle.setItem(i, j, it)
        text = f"Gesamtdauer ca. {_dauer(self._plan['dauer_s'])}."
        zu_teuer = self._plan["uebersprungen"]
        nutzbar = len(stufen) - len(zu_teuer)
        if zu_teuer:
            text += " <span style='color:#c0392b'>Zu teuer und übersprungen: " + "; ".join(
                f"Auflösung {u['aufloesung']} ({u['grund']})" for u in zu_teuer) + ".</span>"
        elif self._plan["knapp"]:
            text += " Die feinste Stufe passt knapp in den GPU-Speicher."
        if nutzbar < 2:
            text += " <span style='color:#c0392b'>Weniger als zwei Stufen passen – feinste Auflösung verringern.</span>"
        self.plan_label.setText(text)
        self.rechnen_btn.setEnabled(nutzbar >= 2)

    def optionen(self):
        gr = []
        if self.c_max.isChecked():
            gr.append(KV.maximum(KV.VM, "Maximum Spannung Von-Mises"))
        if self.c_u.isChecked():
            gr.append(KV.max_verschiebung("Größte Verschiebung"))
        if self.c_r.isChecked():
            gr.append(KV.reaktionen("Summe der Lagerkräfte"))
        for i in range(self.punkte.count()):
            it = self.punkte.item(i)
            if it.checkState() == Qt.Checked:
                d = it.data(Qt.UserRole)
                gr.append(KV.punkt(d["ort"], d["feld"], f"{d['text']}: {_feldname(d['feld'])}"))
        return {"aufloesungen": self.aufloesungen(), "groessen": gr, "frueh_ende": self.frueh.isChecked()}


# ---------------------------------------------------------------------------------------------------------------------
# Ergebnis: Diagramm, Einstufung, Empfehlung
# ---------------------------------------------------------------------------------------------------------------------
def diagramm(g, h_faktor=1.0):
    """Diagramm „Wert über Voxelkante“ einer Größe (dict aus Konvergenzstudie.to_dict) in der Anzeigeeinheit:
    Stufen (Punkte, Linie), Extrapolation bei Kante 0 (Raute) und Band (senkrechter Balken)."""
    fak, einheit = _anzeige(g)
    h = np.asarray(g.get("h") or [], dtype=float) * h_faktor
    v = np.asarray(g["werte"], dtype=float) * fak
    blau, rot = "#1e64c8", "#c83c28"
    dia = Diagramm(f"Voxelkante ({UN.einheit('L')})", einheit, legende=False, dateiname="konvergenz")
    dia.setMinimumHeight(260)
    ok = np.isfinite(v)
    stufen = dia.linie("Stufen", blau, breite=2.0, marker="o", groesse=11)
    stufen.setze(h[ok], v[ok])
    ext, band = g.get("extrapoliert"), g.get("band")
    ys = [float(x) for x in v[ok]]
    if ext is not None:
        dia.linie("Extrapolation", rot, linie=False, marker="s", groesse=12).setze([0.0], [float(ext) * fak])
        ys.append(float(ext) * fak)
        if ok.any():                                                  # gestrichelte Verbindung feinste Stufe → Extrapolation
            dia.linie("Verbindung", rot, breite=1.5, strich=True, hover=False).setze([float(h.min()), 0.0],
                                                                          [float(v[int(np.argmin(h))]), float(ext) * fak])
    if band is not None and ext is not None and band[0] is not None:        # Band der Extrapolation (nur mit Extrapolation)
        lo = float(band[0]) * fak
        hi = float(band[1]) * fak if band[1] is not None else None
        dia.linie("Band", rot, breite=9, alpha=110, hover=False).setze([0.0, 0.0], [lo, hi if hi is not None else lo])
        ys += [lo] + ([hi] if hi is not None else [])
    hmax = float(h.max()) if len(h) else 1.0
    lo_, hi_ = (min(ys), max(ys)) if ys else (0.0, 1.0)
    pad = 0.12 * (hi_ - lo_) if hi_ > lo_ else 0.1 * max(abs(hi_), 1e-9)
    dia.bereich(x=(-0.05 * hmax, hmax * 1.12), y=(lo_ - pad, hi_ + pad))     # Rand links: Extrapolation bei 0 nicht halb abgeschnitten
    return dia


class KonvergenzErgebnis(QDialog):
    """Ergebnis einer Studie: Größe wählen → Diagramm, Werte, Einstufung in Worten; darunter die Empfehlung mit Knopf."""

    def __init__(self, fenster, d):
        super().__init__(fenster)
        self._w, self._d = fenster, d
        self.setWindowTitle(f"Konvergenzstudie {d.get('nr', '')}".strip())
        self.setMinimumSize(660, 740)
        self.setModal(False)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>Konvergenzstudie {d.get('nr', '')}</b> – {len(d['stufen'])} Stufen, Dauer "
                             f"{_dauer(d.get('dauer_s', 0))}"))
        self.combo = QComboBox()
        for i, g in enumerate(d["groessen"]):
            self.combo.addItem(f"{g['name']} – {KV.EINSTUFUNG_TEXT[g['einstufung']]}", i)
        lay.addWidget(self.combo)
        self.platz = QVBoxLayout()
        lay.addLayout(self.platz, 1)
        self.einstufung = QLabel("")
        self.einstufung.setWordWrap(True)
        self.einstufung.setTextFormat(Qt.RichText)
        self.einstufung.setMinimumHeight(72)
        lay.addWidget(self.einstufung)
        self.werte = QLabel("")
        self.werte.setWordWrap(True)
        self.werte.setStyleSheet("color: #9aa0a6;")
        lay.addWidget(self.werte)
        for u in d.get("uebersprungen") or []:
            lb = QLabel(f"Übersprungen: Auflösung {u['aufloesung']} – {u['grund']}")
            lb.setStyleSheet("color: #c0392b;")
            lb.setWordWrap(True)
            lay.addWidget(lb)
        self.emp = QGroupBox("Empfehlung")
        el = QVBoxLayout(self.emp)
        self.emp_text = QLabel("")
        self.emp_text.setWordWrap(True)
        el.addWidget(self.emp_text)
        self.emp_btn = QPushButton("")
        self.emp_btn.setVisible(False)
        self.emp_btn.clicked.connect(self._empfehlung_ausfuehren)
        el.addWidget(self.emp_btn)
        lay.addWidget(self.emp)
        zu = QDialogButtonBox(QDialogButtonBox.Close)
        zu.rejected.connect(self.close)
        zu.button(QDialogButtonBox.Close).clicked.connect(self.close)
        lay.addWidget(zu)
        self._ansicht = None
        self.combo.currentIndexChanged.connect(self._zeigen)
        self._empfehlung_vorbereiten()
        self._zeigen()

    def _zeigen(self, *_):
        g = self._d["groessen"][self.combo.currentData() or 0]
        if self._ansicht is not None:
            self.platz.removeWidget(self._ansicht)
            self._ansicht.deleteLater()
        self._ansicht = diagramm(g, UN.faktor("L"))
        self.platz.addWidget(self._ansicht)
        e = g["einstufung"]
        satz = SATZ[e] if (not UN.ist_standard() or not g.get("text")) else f"{SATZ[e]}<br><span style='color:#9aa0a6'>{g['text']}</span>"
        self.einstufung.setText(f"<b style='color:{FARBE[e]}'>{KV.EINSTUFUNG_TEXT[e]}.</b> {satz}")
        fak, einheit = _anzeige(g)
        z = [f"Werte grob → fein: " + "; ".join(f"{_zahl(None if x is None else x * fak)} {einheit}" for x in reversed(g["werte"]))]
        if g.get("p") is not None:
            z.append(f"beobachtete Ordnung p = {g['p']:.2f}")
        if g.get("extrapoliert") is not None:
            z.append(f"Extrapolation auf Kante 0: {_zahl(g['extrapoliert'] * fak)} {einheit}")
        if g.get("gci") is not None:
            z.append(f"Unsicherheit (GCI) {100 * g['gci']:.2f} %")
        if g.get("band") and g["band"][0] is not None:
            b = g["band"]
            name = "Band" if g.get("extrapoliert") is not None else "Spanne"
            z.append(f"{name} {_zahl(b[0] * fak)} … " + ("offen nach oben" if b[1] is None else f"{_zahl(b[1] * fak)} {einheit}"))
        if g.get("ort_wanderung_mm") is not None:
            z.append(f"Ort des Maximums wandert um {ue(g['ort_wanderung_mm'], 'L', '.3g')}")
        self.werte.setText(" · ".join(z[:1]) + "<br>" + " · ".join(z[1:]) if len(z) > 1 else z[0])
        self.werte.setTextFormat(Qt.RichText)

    # ------------------------------------------------------------------ Empfehlung
    def _empfehlung_vorbereiten(self):
        e = self._d.get("empfehlung") or {}
        art = e.get("art")
        if art == "aufloesung":
            kante = self._d["stufen"][-1]["kante_mm"] * self._d["stufen"][-1]["aufloesung"] / max(e["aufloesung"], 1)
            text = (f"Auflösung auf {e['aufloesung']} erhöhen (ca. {KV._z(e['voxel'])} Voxel, Kante {ue(kante, 'L', '.3g')}, "
                    f"~{_gb(e['gpu_bedarf'])} GPU, ca. {_dauer(e['dauer_s'])})"
                    + ("" if e.get("passt") else " – passt nicht sicher in den GPU-Speicher") + ".")
            self.emp_btn.setText(f"Auflösung auf {e['aufloesung']} erhöhen")
            self.emp_btn.setVisible(True)
        elif art == "submodell":
            text = e["text"]
            self.emp_btn.setText("Submodell hier …")
            self.emp_btn.setVisible(True)
        else:
            text = e.get("text", "Keine Empfehlung.")
        self.emp_text.setText(text)
        self._art = art

    def _empfehlung_ausfuehren(self):
        e = self._d["empfehlung"]
        w = self._w
        if self._art == "aufloesung":
            w.res_spinbox.setValue(int(e["aufloesung"]))
            w.statusBar().showMessage(f"Auflösung auf {int(e['aufloesung'])} gesetzt – bitte neu voxelisieren und rechnen.")
            self.close()
        elif self._art == "submodell":
            self.close()
            w.on_submodel(vorgabe=(e["kasten"], e["submodell_aufloesung"]))


# ---------------------------------------------------------------------------------------------------------------------
# Hauptfenster: Lauf, Eintrag im Auswertungsbaum, Speichern
# ---------------------------------------------------------------------------------------------------------------------
class KonvergenzMixin:
    """Wird in `MainWindow` eingemischt."""

    def on_konvergenz(self):
        """Knopf „Konvergenzstudie“: Dialog, dann rechnen."""
        if not self.cad_parts or not self.bcs:
            QMessageBox.information(self, "Konvergenzstudie", "Zuerst ein Modell mit Randbedingungen aufbauen.")
            return None
        if getattr(self, "_studie_laeuft", False) or getattr(self, "_progress", None) is not None:
            return None
        dlg = KonvergenzDialog(self)
        self._konvergenz_dlg = dlg
        if dlg.exec() != QDialog.Accepted:
            self._konvergenz_dlg = None
            return None
        opt = dlg.optionen()
        self._konvergenz_dlg = None
        return self._konvergenz_rechnen(opt["aufloesungen"], opt["groessen"], opt.get("frueh_ende", False))

    def _konvergenz_rechnen(self, aufloesungen, groessen, frueh_ende=False):
        """Studie mit den Rechnungen des Programms (je Stufe das Fortschrittsfenster mit „Rechnung abbrechen“)."""
        proj = projekt_aus_fenster(self)
        flag = {"ab": False}

        def abbruch():
            pg = getattr(self, "_progress", None)
            if pg is not None and getattr(pg, "hart_angefordert", False):
                flag["ab"] = True
            return flag["ab"]

        def melde(text):
            self._studie_info = f"Konvergenzstudie – {text}"
            self.statusBar().showMessage(self._studie_info)

        self._studie_laeuft = True
        S = None
        try:
            S = KV.studie(proj, groessen=groessen, aufloesungen=aufloesungen, abbruch=abbruch, melde=melde, ueberspringen=True,
                           frueh_ende=frueh_ende)
        except KV.StudieAbgebrochen:
            self.statusBar().showMessage("Konvergenzstudie abgebrochen – das Fenster zeigt die letzte gerechnete Stufe.")
        except Exception as e:                                       # noqa: BLE001
            import traceback
            traceback.print_exc()
            QMessageBox.warning(self, "Konvergenzstudie", str(e))
        finally:
            self._studie_laeuft = False
            self._studie_info = None
        if S is None:
            return None
        return self._konvergenz_eintragen(S.to_dict(), zeigen=True)

    # ------------------------------------------------------------------ Eintrag im Auswertungsbaum
    def _konvergenz_eintragen(self, d, zeigen=False, neu=True):
        liste = self.__dict__.setdefault("konvergenzstudien", [])
        if neu:
            d = dict(d)
            d["nr"] = (max([s.get("nr", 0) for s in liste]) + 1) if liste else 1
            d["zeit"] = time.strftime("%d.%m.%Y %H:%M")
            liste.append(d)
            self._mark_modified("Konvergenzstudie")
        self._konvergenz_zeile(d)
        if not getattr(self, "_kv_klick_verbunden", False):
            self._kv_klick_verbunden = True
            self.eval_tree.doubleClicked.connect(self._konvergenz_baum_doppelklick)
        sl = [g["einstufung"] for g in d["groessen"] if g["einstufung"] != KV.NICHT_AUSWERTBAR]
        schlecht = max(sl, key=lambda k: KV._RANG[k], default=KV.NICHT_AUSWERTBAR)
        if neu:
            self.statusBar().showMessage(f"Konvergenzstudie {d['nr']}: {KV.EINSTUFUNG_TEXT[schlecht]} – "
                                         f"{(d.get('empfehlung') or {}).get('text', '')}")
        return self._konvergenz_oeffnen(d["nr"]) if zeigen else d

    def _konvergenz_zeile(self, d):
        sl = [g["einstufung"] for g in d["groessen"] if g["einstufung"] != KV.NICHT_AUSWERTBAR]
        schlecht = max(sl, key=lambda k: KV._RANG[k], default=KV.NICHT_AUSWERTBAR)
        wurzel = QStandardItem(f"Konvergenzstudie {d['nr']}: {KV.EINSTUFUNG_TEXT[schlecht]}")
        wurzel.setEditable(False)
        wurzel.setData(f"konvergenz_{d['nr']}")
        wurzel.setToolTip("Doppelklick = Diagramm, Werte und Empfehlung")
        zeilen = [f"{len(d['stufen'])} Stufen: Auflösung " + ", ".join(str(s["aufloesung"]) for s in d["stufen"])
                  + f" ({d.get('zeit', '')}, {_dauer(d.get('dauer_s', 0))})"]
        for g in d["groessen"]:
            fak, einheit = _anzeige(g)
            fein = g["werte"][-1] * fak if g["werte"] and g["werte"][-1] is not None else None
            zeilen.append(f"{g['name']}: {_zahl(fein, '.5g')} {einheit} (feinste Stufe) → {KV.EINSTUFUNG_TEXT[g['einstufung']]}")
        if d.get("frueh_beendet"):
            zeilen.append("Früh beendet: keine Änderung mehr, Auflösung " + ", ".join(str(r) for r in d["frueh_beendet"]) + " nicht gerechnet")
        for u in d.get("uebersprungen") or []:
            zeilen.append(f"Übersprungen: Auflösung {u['aufloesung']} ({u['grund']})")
        if d.get("empfehlung"):
            zeilen.append("Empfehlung: " + d["empfehlung"]["text"])
        for z in zeilen:
            it = QStandardItem(z)
            it.setEditable(False)
            it.setToolTip(z)
            wurzel.appendRow(it)
        dg = QStandardItem("Diagramm und Empfehlung … (Doppelklick)")
        dg.setEditable(False)
        dg.setData(f"konvergenz_{d['nr']}")
        wurzel.appendRow(dg)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):          # gleiche Nummer ersetzen (Neuaufbau)
            if self.eval_model.item(row).data() == wurzel.data():
                self.eval_model.removeRow(row)
        self.eval_model.appendRow(wurzel)
        self.eval_tree.expand(wurzel.index())

    def _konvergenz_baum_neu(self):
        """Zeilen aller gespeicherten Studien neu aufbauen (nach dem Laden)."""
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if str(self.eval_model.item(row).data()).startswith("konvergenz_"):
                self.eval_model.removeRow(row)
        for d in getattr(self, "konvergenzstudien", []):
            self._konvergenz_eintragen(d, neu=False)

    def _konvergenz_baum_doppelklick(self, index):
        d = str(self.eval_model.itemFromIndex(index.siblingAtColumn(0)).data()) if index.isValid() else ""
        if d.startswith("konvergenz_"):
            self._konvergenz_oeffnen(int(d.rsplit("_", 1)[1]))

    def _konvergenz_oeffnen(self, nr):
        for d in getattr(self, "konvergenzstudien", []):
            if d.get("nr") == nr:
                dlg = KonvergenzErgebnis(self, d)
                self._konvergenz_ergebnis_dlg = dlg
                dlg.show()
                return dlg
        return None
