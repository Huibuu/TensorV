"""LR1 (N170/N65): Lagerreaktionen im Ergebnisbild als fliegende Fenster.

Je Lager oder Last (Randbedingung) ein kleines Fenster am Bauteil mit Fx, Fy, Fz und Mx, My, Mz (Einheiten, drei gültige
Stellen, Bezugspunkt genannt) und einer Linie zum Bezugspunkt (Flächenschwerpunkt bzw. Gelenkpunkt). Die Fenster sind mit der
Maus verschiebbar, einzeln schließbar und über die Ergebnisgruppe „Lagerreaktionen“ ein-, aus- oder je Lager umschaltbar.
Der Bezugspunkt folgt der Kamera und der angezeigten Verformung (Stellungen, Überhöhung), die Werte folgen dem Lastfall und dem
Lastschritt. Namen: wie im Modellbaum (nie die interne Kennung). Rapid und Exact liefern dieselbe Satzform
({key, force, moment, center|bezug}), die Anzeige ist für beide gleich.

Reine Hilfsfunktionen (`lager_zeilen`, `lager_namen`, `drei_stellen`) werden auch vom Bericht benutzt."""
import math

import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, QEvent
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QToolButton, QVBoxLayout, QWidget, QHBoxLayout

from src import units as UN

AUS = "__aus__"
ALLE = "__alle__"
LAGER_GRUPPE = "Lagerreaktionen"    # Schlüssel der Gruppe im Ergebnis-Dropdown (result_group_combo)


# ------------------------------------------------------------------------------------------------------ Hilfsfunktionen
RAUSCH = 5e-4          # UB3 (N178): Werte unter diesem Bruchteil (0,05 %) des größten Betrags gelten als 0
RAUSCH_HINWEIS = "0 = unter 0,05 % des größten Werts (Rechenrauschen)"


def rausch_hinweis(zeilen):
    """UB3 (N178): nennt die Regel, sobald in den Zeilen eines Lagers ein Wert als 0 erscheint, sonst „“."""
    return RAUSCH_HINWEIS if any(t.startswith("0 ") for _, t in zeilen) else ""


def gelenk_hinweis(rec, bcs):
    """UB3 (N192): Zusatzzeilen für ein Gelenk – Achse frei drehbar (Moment um die Achse 0 ist gewollt) und welche Momente im Modell
    aufgebracht sind (sonst steht dort „Mz = 0“ ohne Erklärung)."""
    from src.bc_arten import Art
    from src.fenster.hilfen import bc_anzeige, _art_oder_none
    zeilen = ["Gelenk: Achse frei drehbar, hält kein Moment um die Achse"]
    for b in bcs or []:
        try:
            if _art_oder_none(b.get("type"), b.get("subtype"), b.get("art")) == Art.MOMENT:
                zeilen.append("aufgebracht im Modell: " + (str(bc_anzeige(b)).splitlines() or [""])[0])
        except Exception:                                              # noqa: BLE001 – nur Anzeige
            continue
    return chr(10).join(zeilen)



def drei_stellen(x):
    """Zahl mit drei gültigen Stellen, Dezimalkomma, ohne Exponent (449,6 → „450“, 20,012 → „20,0“, 0,01234 → „0,0123“)."""
    x = float(x)
    if not math.isfinite(x):
        return "–"
    if x == 0.0:
        return "0"
    r = float(f"{x:.3g}")
    dez = max(0, 2 - int(math.floor(math.log10(abs(r)))))
    return f"{r:.{dez}f}".replace(".", ",").replace("-", "−")


def moment_anzeige(m_nmm):
    """Moment (intern Nmm) → (Zahl, Einheit): im Standardsystem in Nm (Nmm wären bei Getriebemomenten kaum lesbar), sonst in
    der gewählten Momenteneinheit."""
    if UN.ist_standard():
        return float(m_nmm) / 1000.0, "Nm"
    return float(UN.anzeige(float(m_nmm), "Mn")), UN.einheit("Mn")


def lager_zeilen(rec):
    """Sechs Zeilen (Größe, Text) eines Lagers: Fx, Fy, Fz in der Krafteinheit, Mx, My, Mz in Nm (bzw. Momenteneinheit); Werte
    unter 0,05 % des größten Betrags gelten als 0 (Rechenrauschen; UB3, N178). Regel: Kräfte relativ zur größten Kraft des Lagers,
    Momente relativ zum größeren aus dem größten Moment und (größte Kraft × 1 mm). Gemessen am gespeicherten Exact-Ergebnis
    Schnapphaken (physikalisch 0): Fy 1,5e-5, Mz 1,7e-4, Mx 2,2e-4 des jeweiligen Maßes."""
    F = np.asarray(rec.get("force") if rec.get("force") is not None else [0.0, 0.0, 0.0], dtype=float)
    M = np.asarray(rec.get("moment") if rec.get("moment") is not None else [0.0, 0.0, 0.0], dtype=float)
    ref_f = max(float(np.max(np.abs(F))), 1e-30)
    ref_m = max(float(np.max(np.abs(M))), ref_f * 1.0, 1e-30)           # UB3 (N178): Kraft × 1 mm als Maß für Momentenrauschen
    out = []
    ef = UN.einheit("F")
    for n, v in zip(("Fx", "Fy", "Fz"), F):
        v = 0.0 if abs(v) < RAUSCH * ref_f else UN.anzeige(float(v), "F")
        out.append((n, f"{drei_stellen(v)} {ef}"))
    if rec.get("nur_kraft"):                       # Wegvorgabe: Rapid gibt nur die Kraft an der Vorgabefläche aus
        return out
    for n, v in zip(("Mx", "My", "Mz"), M):
        z, e = moment_anzeige(0.0 if abs(v) < RAUSCH * ref_m else v)
        out.append((n, f"{drei_stellen(z)} {e}"))
    return out


def bezug_text(rec, gelenk=False):
    """„Bezugspunkt: Flächenschwerpunkt (x, y, z mm)“ bzw. Gelenkpunkt."""
    c = rec.get("bezug") if rec.get("bezug") is not None else rec.get("center")
    wo = "Gelenkpunkt" if gelenk else "Flächenschwerpunkt"
    if c is None:
        return f"Bezugspunkt: {wo}"
    xyz = "; ".join(drei_stellen(UN.anzeige(float(v), "L")) for v in c)
    return f"Bezugspunkt: {wo} ({xyz} {UN.einheit('L')})"


def lager_namen(recs, bcs):
    """Anzeigenamen der Lager wie im Modellbaum („Lager [Fest (XYZ gesperrt)]“); gleiche Namen werden durchnummeriert. Rückgabe:
    Liste von (Name, ist_gelenk). Ohne passende Randbedingung dient der Name aus dem Rechenkern, nie die Kennung."""
    from src.fenster.hilfen import bc_tree_label, bc_anzeige
    nach_key = {b.get("key"): b for b in (bcs or []) if b.get("key")}
    roh = []
    for r in recs:
        b = nach_key.get(r.get("key"))
        gelenk = False
        if b is not None:
            name = bc_tree_label(b.get("type"), bc_anzeige(b))
            gelenk = any(w in str(b.get("subtype") or "").lower() for w in ("gelenk", "fernpunkt"))
        else:
            roh_name = str(r.get("anzeige") or r.get("subtype") or "").strip()
            name = f"Lager [{roh_name}]" if roh_name else "Lager"
            gelenk = any(w in roh_name.lower() for w in ("gelenk", "fernpunkt"))
        roh.append((name, gelenk))
    zaehler, gesamt = {}, {}
    for n, _ in roh:
        gesamt[n] = gesamt.get(n, 0) + 1
    out = []
    for n, g in roh:
        if gesamt[n] > 1:
            zaehler[n] = zaehler.get(n, 0) + 1
            out.append((f"{n} – {zaehler[n]}", g))
        else:
            out.append((n, g))
    return out


# ------------------------------------------------------------------------------------------------------ Bildschirmteile
class LagerLinien(QWidget):
    """Durchsichtige Fläche über dem 3D-Bild (für die Maus unsichtbar): Linien und Punkte von den Fenstern zu den Bezugspunkten."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.eintraege = []        # [(anker QPointF | None, QRectF Fenster)]
        self.beim_groesse = None   # Aufruf nach einer Größenänderung der Bildfläche (Fenster neu setzen)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() == QEvent.Resize:
            self.setGeometry(self.parent().rect())
            if self.beim_groesse is not None:
                self.beim_groesse()
        return False

    def paintEvent(self, _):
        if not self.eintraege:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for anker, rect in self.eintraege:
            if anker is None:
                continue
            ziel = QPointF(min(max(anker.x(), rect.left()), rect.right()), min(max(anker.y(), rect.top()), rect.bottom()))
            p.setPen(QPen(QColor(255, 255, 255, 230), 3.5))
            p.drawLine(ziel, anker)
            p.setPen(QPen(QColor(20, 70, 160), 1.6))
            p.drawLine(ziel, anker)
            p.setBrush(QColor(20, 70, 160))
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.drawEllipse(anker, 4.5, 4.5)
        p.end()


class LagerFensterKarte(QFrame):
    """Ein fliegendes Fenster: Titel (Name der Randbedingung), sechs Werte, Bezugspunkt, Schließkreuz; mit der Maus verschiebbar."""

    def __init__(self, parent, schluessel, beim_schliessen, beim_verschieben):
        super().__init__(parent)
        self.schluessel = schluessel
        self._beim_schliessen, self._beim_verschieben = beim_schliessen, beim_verschieben
        self._griff = None
        self.setObjectName("LagerFenster")
        self.setStyleSheet("QFrame#LagerFenster { background: rgba(255,255,255,235); border: 1px solid #1446a0; border-radius: 5px; }"
                           "QLabel { color: #101010; background: transparent; }")
        self.setCursor(Qt.OpenHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 6, 6)
        lay.setSpacing(2)
        kopf = QHBoxLayout()
        kopf.setSpacing(4)
        self.titel = QLabel("")
        self.titel.setStyleSheet("font-weight: bold; color: #1446a0; background: transparent;")
        self.titel.setAttribute(Qt.WA_TransparentForMouseEvents)
        kopf.addWidget(self.titel, 1)
        self.zu = QToolButton()
        self.zu.setText("×")
        self.zu.setAutoRaise(True)
        self.zu.setCursor(Qt.ArrowCursor)
        self.zu.setToolTip("Dieses Fenster ausblenden (unter „Ergebnis“ „Lagerreaktionen“ neu wählen holt es zurück)")
        self.zu.clicked.connect(lambda *_: self._beim_schliessen(self.schluessel))
        kopf.addWidget(self.zu, 0, Qt.AlignTop)
        lay.addLayout(kopf)
        self.werte = QLabel("")
        self.werte.setTextFormat(Qt.RichText)
        self.werte.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.werte)
        self.bezug = QLabel("")
        self.bezug.setStyleSheet("color: #505050; font-size: 8pt; background: transparent;")
        self.bezug.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.bezug)
        self.setToolTip("Reaktion auf das Bauteil. Mit der Maus verschieben; die Linie führt zum Bezugspunkt.")

    def setze(self, name, zeilen, bezug, hinweis=""):
        self.titel.setText(name)
        tab = "".join(f'<tr><td style="padding-right:10px;"><b>{n}</b></td><td align="right">{t}</td></tr>' for n, t in zeilen)
        self.werte.setText(f'<table cellspacing="0" cellpadding="0">{tab}</table>')
        self.bezug.setText(bezug + ((chr(10) + hinweis) if hinweis else ""))
        self.adjustSize()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._griff = e.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
            self.raise_()
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._griff is not None:
            ziel = self.mapToParent(e.position().toPoint() - self._griff)
            par = self.parentWidget().rect()
            x = min(max(ziel.x(), 0), max(0, par.width() - self.width()))
            y = min(max(ziel.y(), 0), max(0, par.height() - self.height()))
            self.move(x, y)
            self._beim_verschieben(self.schluessel, x, y)
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._griff is not None:
            self._griff = None
            self.setCursor(Qt.OpenHandCursor)
            e.accept()
        else:
            super().mouseReleaseEvent(e)


# ------------------------------------------------------------------------------------------------------ Hauptfenster-Teil
class LagerfensterMixin:
    """Auswahlfeld, Fenster und Nachführung; Aufrufer: `_lager_baue_auswahl` (Aufbau der Oberfläche), `_lager_aktualisieren`
    (neue Lagerreaktionen, aus `_show_support_reactions`), `_lager_anker_neu` (neue Darstellung, aus `_update_minmax`)."""

    def _lager_baue_auswahl(self, eval_form):
        self._lager_fenster = {}          # Kennung → LagerFensterKarte
        self._lager_versatz = {}          # Kennung → (x, y) Fensterposition in Pixeln im 3D-Bild (nach dem Verschieben)
        self._lager_verborgen = set()     # einzeln geschlossene Fenster
        self._lager_anker = {}            # Kennung → Bezugspunkt in Weltkoordinaten (inkl. Verformung)
        self._lager_linien = None
        self._lager_beob = False
        self._lager_ein_nachfuehren = False
        # Keine eigene Auswahl: „Lagerreaktionen“ ist eine Gruppe im vorhandenen Ergebnis-Dropdown (Verschiebung, Spannung, …),
        # im Größenfeld stehen „Alle Lager“ und jedes Lager einzeln. Die Farbdarstellung bleibt dabei unverändert.
        self.result_group_combo.activated.connect(self._lager_erneut_gewaehlt)      # dieselbe Wahl noch einmal: holt geschlossene Fenster zurück
        self.result_item_combo.activated.connect(self._lager_erneut_gewaehlt)

    # ---- Daten
    def _lager_recs_namen(self):
        """Lager (Reaktion auf das Bauteil) und – bei vorgegebener Verschiebung – die Kraft an der Vorgabefläche, jeweils mit dem
        Anzeigenamen aus dem Modellbaum."""
        recs = list(getattr(self, "_lager_recs", None) or [])
        res = getattr(self, "computed_results", None) or {}
        nach = {b.get("key"): b for b in (getattr(self, "bcs", None) or []) if b.get("key")}
        if recs or res.get("weg_kraefte"):
            for wk in (res.get("weg_kraefte") or []):
                b = nach.get(wk.get("key"))
                if b is None:
                    continue
                try:
                    c = np.asarray(b["face_mesh"].center_of_mass(), dtype=float).tolist()
                except Exception:                                      # noqa: BLE001 – nur Anzeige
                    c = None
                recs.append({"key": wk["key"], "force": wk["force"], "moment": None, "center": c, "nur_kraft": True})
        return recs, lager_namen(recs, getattr(self, "bcs", None))

    def _lager_kennung(self, rec, i):
        return str(rec.get("key") or f"lager_{i}")

    def _lager_ist_aktiv(self):
        """Ist im Ergebnis-Dropdown die Gruppe „Lagerreaktionen“ gewählt?"""
        gc = getattr(self, "result_group_combo", None)
        return gc is not None and gc.currentIndex() >= 0 and gc.currentData() == LAGER_GRUPPE

    def _lager_auswahl(self):
        """AUS (Gruppe nicht gewählt), ALLE („Alle Lager“) oder die Kennung eines einzelnen Lagers."""
        if not self._lager_ist_aktiv():
            return AUS
        ic = self.result_item_combo
        return ic.currentData() if ic.count() and ic.currentIndex() >= 0 else AUS

    def _lager_fuelle_groessen(self, wahl=None):
        """Größenfeld der Gruppe „Lagerreaktionen“: „Alle Lager“ und jedes Lager einzeln (Anzeigename aus dem Modellbaum)."""
        recs, namen = self._lager_recs_namen()
        ic = self.result_item_combo
        ic.blockSignals(True)
        ic.clear()
        ic.addItem("Alle Lager", ALLE)
        for i, (r, (n, _g)) in enumerate(zip(recs, namen)):
            ic.addItem(n, self._lager_kennung(r, i))
        j = ic.findData(wahl) if wahl is not None else 0
        ic.setCurrentIndex(j if j >= 0 else 0)
        ic.blockSignals(False)

    def _lager_gruppe_pflegen(self, war_aktiv=False, wahl=None):
        """Die Gruppe „Lagerreaktionen“ steht im Gruppenfeld, solange das Ergebnis Lagerreaktionen hat. `war_aktiv`/`wahl`: Zustand vor
        einem Neuaufbau des Gruppenfeldes (wird wiederhergestellt, solange es die Gruppe noch gibt)."""
        gc = getattr(self, "result_group_combo", None)
        if gc is None:
            return
        recs, _namen = self._lager_recs_namen()
        idx = gc.findData(LAGER_GRUPPE)
        aktiv = war_aktiv or self._lager_ist_aktiv()
        if aktiv and wahl is None:
            wahl = self._lager_auswahl()
        gc.blockSignals(True)
        if recs and idx < 0:
            gc.addItem("Lagerreaktionen", LAGER_GRUPPE)
            gc.setItemData(gc.count() - 1, "Kräfte und Momente der Lager als kleine Fenster am Bauteil (Fx, Fy, Fz, Mx, My, Mz). "
                           "Die Farbdarstellung bleibt, wie sie war; die Fenster lassen sich mit der Maus verschieben.", Qt.ToolTipRole)
            idx = gc.count() - 1
        elif not recs and idx >= 0:
            gc.removeItem(idx)
            idx = -1
        if idx >= 0 and aktiv:
            gc.setCurrentIndex(idx)
        gc.blockSignals(False)
        if idx >= 0 and aktiv:
            self._lager_fuelle_groessen(wahl)
        elif aktiv and hasattr(self, "_sync_result_selectors"):          # die Lager sind weg: Gruppe wieder passend zur Farbdarstellung
            self._sync_result_selectors()

    def _lager_aktualisieren(self):
        """Neue Lagerreaktionen (Lastfall, Schritt, Rechnung): Gruppe, Größenfeld und Fenster neu aufbauen."""
        if not hasattr(self, "_lager_fenster"):
            return
        recs, _namen = self._lager_recs_namen()
        kennungen = [self._lager_kennung(r, i) for i, r in enumerate(recs)]
        self._lager_gruppe_pflegen()
        self._lager_verborgen &= set(kennungen)
        self._lager_anker_neu()

    def _lager_gruppe_gewechselt(self, gruppe):
        """Gruppenfeld umgestellt (`gruppe` = Schlüssel der neuen Gruppe). True, wenn es die Gruppe „Lagerreaktionen“ ist (dann füllt sie
        das Größenfeld selbst und ändert die Farbdarstellung nicht)."""
        ist = gruppe == LAGER_GRUPPE
        if ist:
            self._lager_fuelle_groessen()
        self._lager_auswahl_geaendert()
        return ist

    def _lager_auswahl_geaendert(self, *_):
        self._lager_verborgen.clear()          # eine neue Wahl holt auch einzeln geschlossene Fenster zurück
        self._lager_zeichnen()

    def _lager_erneut_gewaehlt(self, *_):
        if self._lager_ist_aktiv():
            self._lager_auswahl_geaendert()

    def _lager_geschlossen(self, kennung):
        self._lager_verborgen.add(kennung)
        self._lager_zeichnen()

    def _lager_anker_px(self, kennung):
        """Bildschirmort (Pixel im 3D-Bild, Qt-Richtung) des Bezugspunkts oder None (hinter der Kamera). Gerechnet mit der Größe des
        Bildfensters (die Größe des Zeichners ist vor dem ersten Zeichnen 0)."""
        return self._welt_px(self._lager_anker.get(kennung))

    def _welt_px(self, w):
        """Bildschirmort (Pixel im 3D-Bild) eines Weltpunkts oder None."""
        bild = self.plotter.interactor
        bw, bh = bild.width(), bild.height()
        if w is None or bw < 2 or bh < 2:
            return None
        cam = self.plotter.renderer.GetActiveCamera()
        m = cam.GetCompositeProjectionTransformMatrix(bw / float(bh), -1.0, 1.0)
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
        h = M @ np.append(np.asarray(w, dtype=float), 1.0)
        if abs(h[3]) < 1e-12 or h[3] <= 0:
            return None
        x, y = h[0] / h[3], h[1] / h[3]
        return QPointF(0.5 * (x + 1.0) * bw, 0.5 * (1.0 - y) * bh)

    def _lager_verschoben(self, kennung, x, y):
        """Fenster gezogen: Platz relativ zum Bezugspunkt merken (so wandert es mit dem Bauteil), sonst absolut im Bild."""
        a = self._lager_anker_px(kennung)
        self._lager_versatz[kennung] = ("rel", int(x - a.x()), int(y - a.y())) if a is not None else ("abs", int(x), int(y))
        self._lager_nachfuehren()

    # ---- Bezugspunkt in der Welt (mit angezeigter Verformung)
    def _lager_anker_neu(self):
        """Weltort der Bezugspunkte neu bestimmen: Lage vor der Verformung + Verschiebung des nächsten Punktes der angezeigten Fläche
        (Stellung, Überhöhung); danach Fenster neu zeichnen."""
        if not hasattr(self, "_lager_fenster"):
            return
        recs, _ = self._lager_recs_namen()
        meshes = []
        try:
            meshes = [m for m in self._visible_result_meshes() if m is not None and getattr(m, "n_points", 0)
                      and "Verschiebung" in m.point_data]
        except Exception:                                              # noqa: BLE001 – nur Anzeige
            meshes = []
        f = float(self.scale_spinbox.value()) if getattr(self, "scale_spinbox", None) is not None else 0.0
        self._lager_anker = {}
        for i, r in enumerate(recs):
            c = r.get("bezug") if r.get("bezug") is not None else r.get("center")
            if c is None:
                continue
            c = np.asarray(c, dtype=float)
            welt = c
            best = None
            for m in meshes:
                try:
                    P = np.asarray(m.points, dtype=float)
                    u = np.asarray(m.point_data["Verschiebung"], dtype=float)
                    if u.shape != P.shape:
                        continue
                    d = np.sum((P - f * u - c) ** 2, axis=1)
                    j = int(np.argmin(d))
                    if best is None or d[j] < best[0]:
                        best = (float(d[j]), f * u[j])
                except Exception:                                      # noqa: BLE001
                    continue
            if best is not None:
                welt = c + best[1]
            self._lager_anker[self._lager_kennung(r, i)] = welt
        self._lager_zeichnen()

    # ---- Fenster
    def _lager_sichtbar_erlaubt(self):
        tabs = getattr(self, "tabs", None)
        return tabs is not None and tabs.currentIndex() == 1 and bool(getattr(self, "_lager_recs", None))      # Exact: computed_results kann leer sein

    def _lager_zeichnen(self):
        """Fenster nach Auswahl anlegen, beschriften und an ihren Platz setzen."""
        if not hasattr(self, "_lager_fenster"):
            return
        bild = self.plotter.interactor
        recs, namen = self._lager_recs_namen()
        wahl = self._lager_auswahl()
        soll = []
        if self._lager_sichtbar_erlaubt() and wahl != AUS:
            for i, (r, (n, g)) in enumerate(zip(recs, namen)):
                k = self._lager_kennung(r, i)
                if (wahl == ALLE or wahl == k) and k not in self._lager_verborgen:
                    soll.append((k, r, n, g))
        for k in list(self._lager_fenster):
            if k not in {s[0] for s in soll}:
                fw_ = self._lager_fenster.pop(k)
                fw_.hide()                                              # sofort weg (deleteLater wirkt erst in der Hauptschleife)
                fw_.setParent(None)
                fw_.deleteLater()
        if self._lager_linien is None:
            self._lager_linien = LagerLinien(bild)
            self._lager_linien.beim_groesse = self._lager_nachfuehren_spaeter
        for j, (k, r, n, g) in enumerate(soll):
            fw = self._lager_fenster.get(k)
            neu = fw is None
            if neu:
                fw = self._lager_fenster[k] = LagerFensterKarte(bild, k, self._lager_geschlossen, self._lager_verschoben)
            zl = lager_zeilen(r)
            hinweise = [rausch_hinweis(zl), gelenk_hinweis(r, getattr(self, "bcs", None)) if g else ""]
            fw.setze(n, zl, bezug_text(r, g), chr(10).join(h for h in hinweise if h))
            if neu:
                fw.show()
            fw.raise_()
        self._lager_reihenfolge = [s[0] for s in soll]
        self._lager_linien.setVisible(bool(soll))
        self._lager_beobachter()
        self._lager_nachfuehren()

    def _lager_beobachter(self):
        """Einmal je Bildfläche: bei jedem Zeichnen die Fensterpositionen an die Kamera anpassen."""
        if self._lager_beob:
            return
        try:
            self.plotter.renderer.AddObserver("StartEvent", lambda *_: self._lager_nachfuehren_spaeter())
            self.plotter.renderer.GetActiveCamera().AddObserver("ModifiedEvent", lambda *_: self._lager_nachfuehren_spaeter())
            self._lager_beob = True
        except Exception:                                              # noqa: BLE001 – ohne Beobachter bleibt die Lage stehen
            pass

    def _lager_nachfuehren_spaeter(self):
        if self._lager_ein_nachfuehren:
            return
        self._lager_ein_nachfuehren = True
        QTimer.singleShot(0, self._lager_nachfuehren)

    def _lager_fahnen_rechtecke(self):
        """UB3 (N177): Bildschirmflächen der Min/Max-Fähnchen (Punkt und Beschriftung), die ein Lagerfenster beim ersten
        Erscheinen nicht verdecken soll."""
        out = []
        mm = getattr(self, "minmax_values", None) or {}
        for art in ("max", "min"):
            e = mm.get(art) if isinstance(mm, dict) else None
            if not e or not self.actors.get("minmax"):
                continue
            q = self._welt_px(e[0])
            if q is not None:
                out.append(QRectF(q.x() - 30, q.y() - 55, 260, 75))
        return out

    def _lager_freier_platz(self, anker, fw, j, belegt):
        """Voreinstellung: rechts oberhalb des Bezugspunkts, gestaffelt; liegt das auf einem Fähnchen oder einem anderen Fenster,
        der nächste freie Platz aus einer festen Reihenfolge (rechts/links, oben/unten, näher/weiter)."""
        bild = self.plotter.interactor
        b, h = fw.width(), fw.height()
        versuche = []
        for ab in (30, 80, 140):
            versuche += [(anker.x() + 40, anker.y() - h - ab - j * (h + 8)), (anker.x() + 40, anker.y() + ab + j * (h + 8)),
                         (anker.x() - b - 40, anker.y() - h - ab - j * (h + 8)), (anker.x() - b - 40, anker.y() + ab + j * (h + 8))]
        erster = None
        for x, y in versuche:
            x = min(max(x, 0), max(0, bild.width() - b))
            y = min(max(y, 0), max(0, bild.height() - h))
            r = QRectF(x, y, b, h)
            if erster is None:
                erster = (int(x), int(y))
            if not any(r.intersects(o) for o in belegt):
                return int(x), int(y)
        return erster

    def _lager_nachfuehren(self):
        """Fenster an die Bildschirmlage der Bezugspunkte hängen (Voreinstellung: rechts oberhalb, gestaffelt); verschobene
        Fenster behalten ihren Platz im Bild, die Linie folgt dem Punkt."""
        self._lager_ein_nachfuehren = False
        if not self._lager_fenster or self._lager_linien is None:
            return
        bild = self.plotter.interactor
        eintraege = []
        frei_von = self._lager_fahnen_rechtecke()
        for j, k in enumerate(getattr(self, "_lager_reihenfolge", [])):
            fw = self._lager_fenster.get(k)
            if fw is None:
                continue
            anker = self._lager_anker_px(k)
            v = self._lager_versatz.get(k)
            if v is not None and v[0] == "rel" and anker is not None:
                x, y = int(anker.x() + v[1]), int(anker.y() + v[2])
            elif v is not None and v[0] == "abs":
                x, y = v[1], v[2]
            elif anker is not None:
                x, y = self._lager_freier_platz(anker, fw, j, frei_von + [QRectF(e[1]) for e in eintraege])
            else:
                x, y = 10, 10 + j * (fw.height() + 8)
            x = min(max(x, 0), max(0, bild.width() - fw.width()))
            y = min(max(y, 0), max(0, bild.height() - fw.height()))
            if (fw.x(), fw.y()) != (x, y):
                fw.move(x, y)
            fw.setVisible(True)
            eintraege.append((anker, QRectF(x, y, fw.width(), fw.height())))
        self._lager_linien.eintraege = eintraege
        self._lager_linien.setGeometry(bild.rect())
        self._lager_linien.lower()
        for k in getattr(self, "_lager_reihenfolge", []):
            if k in self._lager_fenster:
                self._lager_fenster[k].raise_()
        self._lager_linien.update()

    def _lager_ansicht_gewechselt(self):
        """Reiterwechsel (Aufbau ↔ Ergebnis): Fenster nur im Ergebnisbild."""
        self._lager_zeichnen()
