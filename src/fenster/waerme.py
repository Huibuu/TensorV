"""Wärme-Randbedingungen des Hauptfensters (Temperaturanalyse, Paket TM1, Doku 60 § 4).

Eingabe und Datenhaltung, noch keine Rechnung (TM2/TR1):

* Randbedingungen auf Flächen, Typ `"thermal"`: Temperatur auf Fläche (°C), Konvektion (h, Umgebungstemperatur T∞),
  Heizleistung auf Fläche (W), Wärmestromdichte (W/m²). Wert intern im mW-System (units.py, Größenarten Tc/H/P/Q),
  `bc["t_umgebung"]` bei Konvektion in °C. Lastfalltabelle und Lastschritte wie bei Lasten (0 = aus).
* Bezugstemperatur (spannungsfreier Zustand, Standard 23 °C) projektweit: `self.bezugstemperatur`.
* Anfangstemperatur je Bauteil (Standard = Bezugstemperatur, für den zeitlichen Verlauf TM5): `self.part_t0`.

Nicht berührte Flächen sind wärmedicht (adiabat). Die Mechanik (Rapid/Exact) sieht diese Randbedingungen nie
(`_bcs_for_load_case` lässt sie aus); die Wärmerechnung holt sie mit `_waerme_bcs_fuer_lastfall`."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSpinBox)

from PySide6.QtCore import QTimer
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QCheckBox

from src import units as UN
from src import waerme_luft as WL
from src.bc_arten import Art, TEXTE as ART_TEXTE, WAERMEARTEN
from src.fenster.hilfen import (KONVEKTION_RICHTWERTE, STRAHLUNG_RICHTWERTE, WAERME_ART, WAERME_ARTEN, WAERME_KONV_IDX,
                                WAERME_STRAHL_IDX, WAERME_TYPES, bc_tree_label, fuelle_typ_combo, waerme_display)
from src.ui.input_check import attach_check, parse_number

BEZUG_STANDARD = 23.0                       # °C, wie inp_schreiben.T_STANDARD
T_MIN, T_MAX = -273.15, 5000.0              # °C, größter erlaubter Bereich einer Temperatur

_ARTEN = WAERME_ARTEN
_HILFE = (
    "Die Fläche wird auf diese feste Temperatur gebracht (z. B. Heizplatte, Kühlkörper, Wasserbad). Alle Flächen, die Sie "
    "nicht berühren, sind wärmedicht – es fließt keine Wärme durch sie.",
    "Wärmeabgabe an die Umgebung (Luft, Wasser): Die Fläche tauscht Wärme mit der Umgebungstemperatur aus. Wählen Sie unten "
    "einen Richtwert oder geben Sie h selbst ein. Nicht berührte Flächen sind wärmedicht.",
    "Eine feste Heizleistung wird gleichmäßig auf die gewählte Fläche verteilt (positiv = Wärme hinein, negativ = Kühlung). "
    "Nicht berührte Flächen sind wärmedicht.",
    "Wärmestrom je Quadratmeter Fläche (positiv = Wärme hinein, negativ = Kühlung). Nicht berührte Flächen sind wärmedicht.",
    "Wärmeabstrahlung an die Umgebung (Stefan-Boltzmann, rechnet mit absoluten Temperaturen): Emissionsgrad ε zwischen 0 und 1 "
    "(blankes Metall ≈ 0,1, Lack und Kunststoff ≈ 0,9) und die Umgebungstemperatur. Wirkt vor allem bei hohen Temperaturen "
    "(ab etwa 100 °C); bei Raumtemperatur reicht meist die Konvektion. Strahlung zwischen zwei Bauteilen wird nicht gerechnet.",
)
_WERT_NAME = ("Temperatur", "Wärmeübergang h", "Heizleistung", "Wärmestromdichte", "Emissionsgrad ε")
BAUTEIL_ARTEN = ("Wärmequelle im Bauteil (W)", "Temperaturänderung ΔT des Bauteils (nur Wärmedehnung)",
                 "Bauteil auf Temperatur halten (°C)")
_HILFE_BAUTEIL = (
    "Im ganzen Bauteil entsteht diese Wärme (z. B. Elektronik, Spule), gleichmäßig über das Volumen verteilt. Negativ = Wärmesenke. "
    "Die Wärme muss abfließen können: über die Standard-Luft („Umgebung (Luft)“), eine Fläche auf fester Temperatur, Konvektion oder Strahlung.",
    "Nur für die Wärmedehnung: Das ganze Bauteil ist um ΔT wärmer (+) oder kälter (−) als die Bezugstemperatur, ohne dass das Programm "
    "Wärme rechnet. Sobald Sie Wärme auf Flächen oder im Bauteil eingeben, rechnet das Programm die Temperatur selbst – dann gilt "
    "dieses ΔT nicht mehr.",
    "Das ganze Bauteil wird auf dieser Temperatur gehalten (z. B. Heizblock 50 °C, gekühlte Grundplatte 23 °C). Die übrigen "
    "Bauteile stellen sich im Gleichgewicht ein (stationär). Die Wärmebilanz zeigt, wie viel Wärme dafür über das Bauteil zu- oder "
    "abgeführt werden muss. Feld leeren = nicht mehr festhalten.",
)


def _art_text(art):
    return ART_TEXTE[Art(art)]


def _richtwerte_fuellen(combo, i):
    """Richtwerte im Auswahlfeld zur Art i: Konvektion h (W/(m²·K)), Strahlung Emissionsgrad ε; sonst leer."""
    combo.clear()
    if i == WAERME_KONV_IDX:
        combo.addItem("Richtwert wählen …", None)
        for text, h in KONVEKTION_RICHTWERTE:
            combo.addItem(f"{text} W/(m²·K)", h)
    elif i == WAERME_STRAHL_IDX:
        combo.addItem("Richtwert wählen …", None)
        for text, e in STRAHLUNG_RICHTWERTE:
            combo.addItem(f"{text}", e)


class WaermeMixin:
    # ------------------------------------------------------------------ Bezugs- und Anfangstemperatur
    def _bezugstemperatur(self):
        return float(getattr(self, "bezugstemperatur", BEZUG_STANDARD))

    def _bezug_text(self):
        return f"Bezug\n{self._bezugstemperatur():g} °C"

    def setze_bezugstemperatur(self, t):
        """Bezugstemperatur (spannungsfreier Zustand, °C) setzen; True, wenn sich etwas geändert hat."""
        t = float(t)
        if not (T_MIN < t < T_MAX):
            raise ValueError(f"Temperatur {t:g} °C außerhalb des erlaubten Bereichs ({T_MIN:g} … {T_MAX:g} °C).")
        if t == self._bezugstemperatur():
            return False
        self.bezugstemperatur = t
        if hasattr(self, "bezug_btn"):
            self.bezug_btn.setText(self._bezug_text())
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("Bezugstemperatur geändert")
        self.statusBar().showMessage(f"Bezugstemperatur (spannungsfreier Zustand): {t:g} °C")
        return True

    def on_bezugstemperatur_band(self):
        wert, ok = QInputDialog.getDouble(
            self, "Bezugstemperatur", "Bezugstemperatur (°C) – die Temperatur, bei der das Bauteil spannungsfrei ist\n"
            "(Wärmedehnung und Temperaturanalyse beziehen sich darauf):", self._bezugstemperatur(), T_MIN + 0.01, T_MAX, 2)
        if ok:
            self.setze_bezugstemperatur(wert)

    def _anfangstemperatur(self, pi):
        """Anfangstemperatur des Bauteils pi in °C (Standard = Bezugstemperatur)."""
        t0 = getattr(self, "part_t0", None) or {}
        return float(t0.get(int(pi), self._bezugstemperatur()))

    def setze_anfangstemperatur(self, pi, t):
        """Anfangstemperatur (°C) für Bauteil pi; gleich der Bezugstemperatur entfernt die Angabe. True bei Änderung."""
        t = float(t)
        if not (T_MIN < t < T_MAX):
            raise ValueError(f"Temperatur {t:g} °C außerhalb des erlaubten Bereichs ({T_MIN:g} … {T_MAX:g} °C).")
        if not hasattr(self, "part_t0") or self.part_t0 is None:
            self.part_t0 = {}
        alt = self._anfangstemperatur(pi)
        if t == self._bezugstemperatur():
            self.part_t0.pop(int(pi), None)
        else:
            self.part_t0[int(pi)] = t
        if t == alt:
            return False
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("Anfangstemperatur geändert")
        if hasattr(self, "_waerme_bauteil_zeilen"):                # WB1 (N70): Zeile im Modellbaum
            self._waerme_bauteil_zeilen()
        return True

    # ------------------------------------------------------------------ Wärmequelle im Bauteil (TM6, Doku 60 § 4.7)
    def _quelle(self, pi):
        """Wärmeleistung der Quelle im Bauteil pi in mW (intern; 0 = keine)."""
        return float((getattr(self, "part_quelle", None) or {}).get(int(pi), 0.0))

    def setze_bauteil_quelle(self, pi, watt):
        """Wärmequelle im ganzen Bauteil pi setzen (Anzeigewert in W, + = Wärme entsteht, − = Senke); 0 entfernt sie.
        True bei Änderung. Gleichmäßig über das Volumen verteilt (W/m³ = P / V); Wert in allen Lastfällen gleich."""
        v = float(watt)
        if not (abs(v) < 1e9) or v != v:
            raise ValueError("Wärmeleistung außerhalb des erlaubten Bereichs.")
        intern = UN.intern(v, "P")
        if not hasattr(self, "part_quelle") or self.part_quelle is None:
            self.part_quelle = {}
        alt = self._quelle(pi)
        if intern == 0.0:
            self.part_quelle.pop(int(pi), None)
        else:
            self.part_quelle[int(pi)] = intern
        if intern == alt:
            return False
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("Wärmequelle geändert")
        if hasattr(self, "_refresh_pruefliste"):
            self._refresh_pruefliste()
        if hasattr(self, "_waerme_bauteil_zeilen"):                # WB1 (N70): Zeile im Modellbaum
            self._waerme_bauteil_zeilen()
        return True

    # ------------------------------------------------------------------ Bauteil auf fester Temperatur (WB1, N71)
    def _halten(self, pi):
        """Temperatur (°C), auf der das ganze Bauteil pi gehalten wird, oder None."""
        v = (getattr(self, "part_halten", None) or {}).get(int(pi))
        return None if v is None else float(v)

    def setze_bauteil_halten(self, pi, t):
        """Ganzes Bauteil pi stationär auf der Temperatur t (°C) halten; None entfernt die Angabe. True bei Änderung.
        Wirkt in Rapid und Exact gleich (alle Knoten des Bauteils fest), unabhängig von der Anfangstemperatur."""
        if t is not None:
            t = float(t)
            if not (T_MIN < t < T_MAX):
                raise ValueError(f"Temperatur {t:g} °C außerhalb des erlaubten Bereichs ({T_MIN:g} … {T_MAX:g} °C).")
        if not hasattr(self, "part_halten") or self.part_halten is None:
            self.part_halten = {}
        alt = self._halten(pi)
        if t is None:
            self.part_halten.pop(int(pi), None)
        else:
            self.part_halten[int(pi)] = t
        if t == alt:
            return False
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("Bauteiltemperatur geändert")
        if hasattr(self, "_refresh_pruefliste"):
            self._refresh_pruefliste()
        if hasattr(self, "_waerme_bauteil_zeilen"):
            self._waerme_bauteil_zeilen()
        return True

    def _waerme_projekt(self):
        """Für die Projektdatei: Bezugstemperatur, Anfangstemperaturen, Wärmequellen und gehaltene Bauteile (nur abweichende)
        oder None (alles Standard)."""
        t0 = {str(k): float(v) for k, v in (getattr(self, "part_t0", None) or {}).items()}
        quellen = {str(k): float(v) for k, v in (getattr(self, "part_quelle", None) or {}).items() if float(v) != 0.0}
        halten = {str(k): float(v) for k, v in (getattr(self, "part_halten", None) or {}).items()}
        luft = WL.fuer_projekt(getattr(self, "luft", None))                    # TW1: nur wenn vom Standard abweichend
        if self._bezugstemperatur() == BEZUG_STANDARD and not t0 and not quellen and not halten and luft is None:
            return None
        out = {"bezugstemperatur": self._bezugstemperatur(), "anfangstemperatur": t0}
        if quellen:
            out["quellen"] = quellen
        if halten:                                                              # WB1 (N71)
            out["halten"] = halten
        if luft is not None:
            out["luft"] = luft
        return out

    def _waerme_laden(self, daten):
        """Gegenstück zu _waerme_projekt; fehlt der Eintrag (Altprojekt), gilt der Standard."""
        daten = daten if isinstance(daten, dict) else {}
        try:
            self.bezugstemperatur = float(daten.get("bezugstemperatur", BEZUG_STANDARD))
        except (TypeError, ValueError):
            self.bezugstemperatur = BEZUG_STANDARD
        self.part_t0 = {}
        for k, v in (daten.get("anfangstemperatur") or {}).items():
            try:
                if int(k) < len(self.cad_parts):
                    self.part_t0[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
        self.part_quelle = {}
        for k, v in (daten.get("quellen") or {}).items():
            try:
                if int(k) < len(self.cad_parts) and float(v) != 0.0:
                    self.part_quelle[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
        self.part_halten = {}                                              # WB1 (N71)
        for k, v in (daten.get("halten") or {}).items():
            try:
                if int(k) < len(self.cad_parts) and T_MIN < float(v) < T_MAX:
                    self.part_halten[int(k)] = float(v)
            except (TypeError, ValueError):
                pass
        self.luft = WL.bereinigt(daten.get("luft"))                       # TW1: fehlt (Altprojekt) = Standard (an)
        if hasattr(self, "bezug_btn"):
            self.bezug_btn.setText(self._bezug_text())

    # ------------------------------------------------------------------ Standard-Konvektion an Luft (TW1, N17)
    def _luft(self):
        """Angaben der Standard-Konvektion an Luft (Dict, `waerme_luft.bereinigt`)."""
        return WL.bereinigt(getattr(self, "luft", None))

    def _luft_relevant(self):
        """Gibt es Wärme-Randbedingungen oder Wärmequellen? Nur dann zeigt der Modellbaum den Eintrag der Standard-Luft."""
        return bool(getattr(self, "_luft_gezeigt", False)) or any(b.get("type") == "thermal" for b in self.bcs) or \
            any(float(v) != 0.0 for v in (getattr(self, "part_quelle", None) or {}).values()) or \
            bool(getattr(self, "part_halten", None))                                   # WB1 (N71)

    def on_luft_oeffnen(self):
        """Menüpunkt „Konvektion an Luft (Standard) …“: Eintrag im Modellbaum zeigen und wählen (Werte im Eigenschaftsfeld)."""
        self._luft_gezeigt = True
        if hasattr(self, "set_reiter"):
            self.set_reiter(2)
        self._luft_zeile_pflegen()
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == WL.SCHLUESSEL:
                self.setup_tree.setCurrentIndex(self.setup_model.index(r, 0))
                break

    def luft_setzen(self, aktiv=None, h=None, t_umgebung="unveraendert"):
        """Standard-Konvektion an Luft ändern: `aktiv` (False = ganz wärmedicht), `h` in W/(m²·K), `t_umgebung` in °C
        (None = Bezugstemperatur). True, wenn sich etwas geändert hat; ValueError bei ungültigem Wert."""
        alt = self._luft()
        neu = dict(alt)
        if aktiv is not None:
            neu["aktiv"] = bool(aktiv)
        if h is not None:
            h = float(h)
            if not (WL.H_MIN <= h <= WL.H_MAX):
                raise ValueError(f"Der Wärmeübergang h muss zwischen {WL.H_MIN:g} und {WL.H_MAX:g} W/(m²·K) liegen "
                                 "(z. B. 7,5 für ruhende Luft).")
            neu["h"] = h
        if not (isinstance(t_umgebung, str) and t_umgebung == "unveraendert"):
            if t_umgebung is not None and not (T_MIN < float(t_umgebung) < T_MAX):
                raise ValueError(f"Umgebungstemperatur {float(t_umgebung):g} °C außerhalb des erlaubten Bereichs.")
            neu["t_umgebung"] = None if t_umgebung is None else float(t_umgebung)
        if neu == alt:
            return False
        self.luft = WL.bereinigt(neu)
        self._luft_zeile_pflegen()
        if hasattr(self, "_mark_results_stale"):
            self._mark_results_stale("Konvektion an Luft geändert")
        return True

    def luft_flaechen_waermedicht(self, faces=None, waermedicht=True):
        """Gewählte Flächen (Standard: Auswahl im Modell) von der Standard-Luft ausnehmen (waermedicht=True) bzw. wieder
        einbeziehen. Rückgabe: Anzahl der geänderten Flächen."""
        faces = self.selected_faces if faces is None else faces
        luft = self._luft()
        n = 0
        for f in faces or []:
            e = [int(f.get("part_idx") if f.get("part_idx") is not None else 0), str(f.get("hash"))]
            if waermedicht and e not in luft["ausnahmen"]:
                luft["ausnahmen"].append(e)
                n += 1
            elif not waermedicht and e in luft["ausnahmen"]:
                luft["ausnahmen"].remove(e)
                n += 1
        if n:
            self.luft = WL.bereinigt(luft)
            self._luft_zeile_pflegen()
            if hasattr(self, "_mark_results_stale"):
                self._mark_results_stale("Konvektion an Luft geändert")
        return n

    def _luft_zeile_pflegen(self):
        """Eintrag „Konvektion an Luft (Standard)“ im Modellbaum anlegen, aktualisieren oder entfernen."""
        if not hasattr(self, "setup_model"):
            return
        zeile, soll = -1, self._luft_relevant()
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == WL.SCHLUESSEL:
                zeile = r
                break
        text = WL.kurztext(self._luft(), self._bezugstemperatur())
        if soll and zeile < 0:
            it = QStandardItem(text)
            it.setEditable(False)
            it.setData(WL.SCHLUESSEL)
            self.setup_model.appendRow(it)
        elif soll:
            it = self.setup_model.item(zeile, 0)
            if it.text() != text:
                it.setText(text)
        elif zeile >= 0:
            self.setup_model.removeRow(zeile)

    def _luft_bcs_fuer_rechnung(self):
        """Rapid: virtuelle Konvektions-Randbedingungen der Standard-Luft (`waerme_luft.bcs_rapid`); leer, wenn aus."""
        luft = self._luft()
        if not luft["aktiv"]:
            return []
        return WL.bcs_rapid(self.cad_parts, self._active_bcs(), self.contacts, luft, self._bezugstemperatur(), self.pitch)

    def _show_luft_properties(self):
        """Eigenschaftsfeld des Eintrags „Konvektion an Luft (Standard)“."""
        luft = self._luft()
        hilfe = QLabel("Jede Wärmerechnung gibt über alle freien Außenflächen Wärme an ruhende Luft ab – Flächen mit eigener "
                       "Wärme-Randbedingung und Flächen in einem Kontakt ausgenommen. Ohne diese Abfuhr würde sich bei "
                       "stationärer Rechnung jedes Bauteil auf die Temperatur der wärmsten Fläche aufheizen. Werte hier "
                       "ändern oder ganz ausschalten („wärmedicht“).")
        hilfe.setWordWrap(True)
        self.prop_layout.addRow(hilfe)
        an = QCheckBox("Konvektion an Luft einschalten")
        an.setChecked(luft["aktiv"])
        self.prop_layout.addRow(an)
        ed_h = QLineEdit(f"{luft['h']:g}".replace(".", ","))
        ed_h.setToolTip("Wärmeübergangszahl in W/(m²·K): ruhende Luft 5–10, Luft mit Gebläse 25–100.")
        self.prop_layout.addRow("Wärmeübergang h (W/(m²·K)):", ed_h)
        ed_t = QLineEdit("" if luft["t_umgebung"] is None else f"{luft['t_umgebung']:g}".replace(".", ","))
        ed_t.setPlaceholderText(f"leer = Bezugstemperatur ({self._bezugstemperatur():g} °C)")
        self.prop_layout.addRow("Umgebungstemperatur T∞ (°C):", ed_t)
        info = QLabel("")
        info.setWordWrap(True)
        self.prop_layout.addRow(info)

        def uebernehmen(*_):
            try:
                t_txt = ed_t.text().strip()
                self.luft_setzen(aktiv=an.isChecked(), h=parse_number(ed_h.text()),
                                 t_umgebung=None if not t_txt else parse_number(t_txt))
                info.setText("")
            except ValueError as e:
                info.setText(str(e))
            for w in (ed_h, ed_t):
                w.setEnabled(an.isChecked())
        an.toggled.connect(uebernehmen)
        ed_h.editingFinished.connect(uebernehmen)
        ed_t.editingFinished.connect(uebernehmen)
        ed_h.setEnabled(luft["aktiv"])
        ed_t.setEnabled(luft["aktiv"])
        n = len(luft["ausnahmen"])
        b_dicht = QPushButton("Gewählte Flächen wärmedicht setzen")
        b_dicht.setToolTip("Die im Modell gewählten Flächen geben keine Wärme an die Luft ab (z. B. gut gedämmte Seite).")
        b_zurueck = QPushButton(f"Wärmedichte Flächen zurücksetzen ({n})")
        b_zurueck.setEnabled(n > 0)

        def dicht(*_):
            if not self.selected_faces:
                info.setText("Bitte zuerst Flächen im Modell anklicken.")
                return
            info.setText(f"{self.luft_flaechen_waermedicht(waermedicht=True)} Fläche(n) wärmedicht gesetzt.")
            b_zurueck.setText(f"Wärmedichte Flächen zurücksetzen ({len(self._luft()['ausnahmen'])})")
            b_zurueck.setEnabled(True)

        def zurueck(*_):
            self.luft = WL.bereinigt(dict(self._luft(), ausnahmen=[]))
            self._luft_zeile_pflegen()
            self._mark_results_stale("Konvektion an Luft geändert")
            b_zurueck.setText("Wärmedichte Flächen zurücksetzen (0)")
            b_zurueck.setEnabled(False)
        b_dicht.clicked.connect(dicht)
        b_zurueck.clicked.connect(zurueck)
        self.prop_layout.addRow(b_dicht)
        self.prop_layout.addRow(b_zurueck)

    # ------------------------------------------------------------------ Anlegen
    def waerme_anlegen(self, art, wert, t_umgebung=None, faces=None):
        """Wärme-Randbedingung auf die gewählten Flächen legen (Oberfläche und Tests). `wert` und `t_umgebung` in den
        Anzeigeeinheiten (°C, W/(m²·K), W, W/m²); Rückgabe: die neue Randbedingung. ValueError bei ungültigem Wert."""
        art = Art(art)
        if art not in WAERMEARTEN:
            raise ValueError(f"„{art.value}“ ist keine Wärme-Randbedingung.")
        i = _ARTEN.index(art)
        v = float(wert)
        extra = None
        if art == Art.TEMP_FLAECHE:
            if not (T_MIN < v < T_MAX):
                raise ValueError(f"Temperatur {v:g} °C außerhalb des erlaubten Bereichs ({T_MIN:g} … {T_MAX:g} °C).")
        elif art in (Art.KONVEKTION, Art.STRAHLUNG):
            if art == Art.KONVEKTION and v <= 0.0:
                raise ValueError("Der Wärmeübergang h muss größer als 0 sein (z. B. 10 W/(m²·K) für Luft).")
            if art == Art.STRAHLUNG and not (0.0 < v <= 1.0):
                raise ValueError("Der Emissionsgrad ε muss größer als 0 und höchstens 1 sein (z. B. 0,9 für Lack, 0,1 für "
                                 "blankes Metall).")
            if t_umgebung is None:
                raise ValueError("Die Umgebungstemperatur fehlt.")
            if not (T_MIN < float(t_umgebung) < T_MAX):
                raise ValueError(f"Umgebungstemperatur {float(t_umgebung):g} °C außerhalb des erlaubten Bereichs.")
            extra = {"t_umgebung": float(t_umgebung)}
        elif v == 0.0:
            raise ValueError("Ein Wärmestrom mit Wert 0 hat keine Wirkung – bitte einen Wert ungleich 0 eingeben.")
        bc_val = UN.intern(v, WAERME_ART[i])
        anzahl = len(self.bcs)
        self._apply_bc_to_selection("thermal", _art_text(art), bc_val, waerme_display(art, bc_val, (extra or {}).get("t_umgebung")),
                                    override_faces=faces, extra=extra, art=art)
        return self.bcs[-1] if len(self.bcs) > anzahl else None

    def _gewaehltes_bauteil(self):
        """TB2: Index des im Modellbaum gewählten Bauteils (bei nur einem Bauteil dieses), sonst None."""
        pi = None
        try:
            idx = self.setup_tree.currentIndex()
            if idx.isValid():
                key = str(self.setup_model.itemFromIndex(idx.siblingAtColumn(0)).data() or "")
                if key.startswith("part_"):
                    pi = int(key.split("_")[1])
        except (AttributeError, ValueError):
            pi = None
        if pi is None and len(self.cad_parts) == 1:
            pi = 0
        return pi

    def on_apply_waerme(self, art_idx=None, bauteil=None):
        """Bedienfenster „Wärme definieren“ (BF2, TB2): EIN Fenster für alle Wärme-Eingaben. „Wirkt auf“ wählt Fläche (Temperatur
        halten, Konvektion, Heizleistung, Wärmestrom, Strahlung – Flächen im 3D-Bild) oder ganzes Bauteil (Wärmequelle im Bauteil,
        Temperaturänderung ΔT – Bauteil im Modellbaum). `art_idx` 0–4 = Flächenart, 5 = Wärmequelle im Bauteil, 6 = ΔT; ohne Angabe
        entscheidet die Auswahl (nur ein Bauteil gewählt, keine Fläche → ganzes Bauteil); `bauteil` wählt das Bauteil vor (Rechtsklick im Baum). „Anwenden“ legt an und lässt das Fenster offen."""
        dialog = self._bf_oeffnen("waerme", "Wärme definieren", breite=440)
        layout = dialog.form
        pi0 = self._gewaehltes_bauteil() if bauteil is None else int(bauteil)
        if art_idx is None:
            art_idx = 5 if (not self.selected_faces and pi0 is not None) else 0
        art_idx = int(art_idx)
        namen = self._part_names() if self.cad_parts else []
        # Reihenfolge der Kindwidgets wie vor TB2 (Art-Auswahl zuerst, dann Richtwerte; Eingabefelder Wert, T∞): Tests und Hilfen greifen
        # per Reihenfolge zu. Die neuen Zeilen „Wirkt auf“, Bauteil-Art und Bauteil werden danach angelegt und oben eingefügt.
        type_combo = QComboBox()
        fuelle_typ_combo(type_combo, WAERME_TYPES)
        type_combo.setCurrentIndex(art_idx if art_idx < 5 else 0)
        art_lbl = QLabel("Art:")
        layout.addRow(art_lbl, type_combo)
        hilfe = QLabel("")
        hilfe.setWordWrap(True)
        hilfe.setMinimumWidth(400)
        hilfe.setStyleSheet("color: #909090;")
        layout.addRow(hilfe)
        wert_lbl = QLabel("")
        val_input = QLineEdit()
        val_input.setPlaceholderText("Wert eingeben")
        layout.addRow(wert_lbl, val_input)
        richt_combo = QComboBox()
        t_input = QLineEdit(f"{BEZUG_STANDARD:g}" if not hasattr(self, "bezugstemperatur") else f"{self._bezugstemperatur():g}")
        t_input.setToolTip("Temperatur der Umgebung (Luft, Wasser) in °C.")
        t_lbl = QLabel("Umgebungstemperatur T∞ (°C):")
        richt_lbl = QLabel("Richtwerte:")
        layout.addRow(richt_lbl, richt_combo)
        layout.addRow(t_lbl, t_input)
        ziel_combo = QComboBox()
        ziel_combo.addItems(["Fläche (im 3D-Bild gewählt)", "Ganzes Bauteil (im Modellbaum gewählt)"])
        ziel_combo.setCurrentIndex(1 if art_idx >= 5 else 0)
        ziel_combo.setToolTip("Fläche: Randbedingung auf den im 3D-Bild gewählten Flächen. Ganzes Bauteil: Wirkung im ganzen Volumen.")
        layout.insertRow(0, "Wirkt auf:", ziel_combo)
        bt_combo = QComboBox()
        bt_combo.addItems(BAUTEIL_ARTEN)
        bt_combo.setCurrentIndex(max(art_idx - 5, 0))
        art_lbl_b = QLabel("Art:")
        layout.insertRow(2, art_lbl_b, bt_combo)
        bauteil_lbl = QLabel("Bauteil:")
        bauteil_combo = QComboBox()
        bauteil_combo.addItems(list(namen))
        if pi0 is not None and 0 <= pi0 < len(namen):
            bauteil_combo.setCurrentIndex(pi0)
        layout.insertRow(3, bauteil_lbl, bauteil_combo)

        def schluessel():
            """0–4 Flächenart, 5 Wärmequelle im Bauteil, 6 ΔT, 7 Bauteil auf Temperatur halten (WB1)."""
            return 5 + bt_combo.currentIndex() if ziel_combo.currentIndex() == 1 else type_combo.currentIndex()

        def bauteil_wert_laden(*_):
            k = schluessel()
            pi = bauteil_combo.currentIndex()
            if k == 5:
                val_input.setText(f"{round(UN.anzeige(self._quelle(pi), 'P'), 10):g}")
            elif k == 6:
                tb = self._temperatur_bc(pi)
                val_input.setText(f"{float(tb['value']):g}" if tb is not None else "0")
            elif k == 7:                                   # WB1: leer = nicht festgehalten
                th = self._halten(pi)
                val_input.setText("" if th is None else f"{th:g}")

        def umschalten(*_):
            bm = ziel_combo.currentIndex() == 1
            for w in (art_lbl, type_combo):
                w.setVisible(not bm)
            for w in (art_lbl_b, bt_combo):
                w.setVisible(bm)
            for w in (bauteil_lbl, bauteil_combo):
                w.setVisible(bm and len(namen) > 1)
            k = schluessel()
            if k < 5:
                wert_lbl.setText(f"{_WERT_NAME[k]} ({UN.einheit(WAERME_ART[k])}):")
                hilfe.setText(_HILFE[k])
                konv = k in (WAERME_KONV_IDX, WAERME_STRAHL_IDX)
                _richtwerte_fuellen(richt_combo, k)
                if bm is False and val_input.property("bauteil_wert"):
                    val_input.clear()
                    val_input.setProperty("bauteil_wert", False)
            else:
                wert_lbl.setText({5: "Wärmeleistung (W):", 6: "Temperaturänderung ΔT (K):",
                                  7: "Temperatur (°C):"}[k])
                hilfe.setText(_HILFE_BAUTEIL[k - 5])
                konv = False
                bauteil_wert_laden()
                val_input.setProperty("bauteil_wert", True)
            for w in (richt_combo, richt_lbl, t_input, t_lbl):
                w.setVisible(konv)
            if hasattr(dialog, "set_auswahl"):
                if bm:
                    dialog.set_auswahl(f"Bauteil: {namen[bauteil_combo.currentIndex()] if namen else '–'}", None, None)
                else:
                    self._bf_auswahl_text(dialog)
            dialog.knoepfe_pruefen()
            def anpassen():                                # Fenster wächst/schrumpft mit dem Hilfetext der gewählten Art
                try:
                    hilfe.setMinimumHeight(hilfe.heightForWidth(max(hilfe.width(), 400)))
                    layout.invalidate()
                    layout.activate()
                    dialog.formular.adjustSize()
                    dialog.adjustSize()
                except RuntimeError:                       # noqa: BLE001 – Fenster schon geschlossen
                    pass
            anpassen()
            QTimer.singleShot(0, anpassen)
        ziel_combo.currentIndexChanged.connect(umschalten)
        type_combo.currentIndexChanged.connect(umschalten)
        bt_combo.currentIndexChanged.connect(umschalten)
        bauteil_combo.currentIndexChanged.connect(lambda *_: (bauteil_wert_laden(), umschalten()))
        umschalten()
        richt_combo.activated.connect(lambda *_: val_input.setText(f"{richt_combo.currentData():g}")
                                      if richt_combo.currentData() is not None else None)
        dialog.schutz([(val_input, lambda: {1: "positiv", 4: "positiv", 0: "zahl", 5: "zahl", 6: "zahl", 7: "zahl_leer_ok"}.get(
            schluessel(), "ungleich_null_leer_ok"), "Wert"), (t_input, "zahl", "Umgebungstemperatur")])
        dialog.flaechen_noetig(lambda: bool(self.selected_faces) if ziel_combo.currentIndex() == 0 else bool(namen))
        dialog.bei_auswahl = lambda: (self._bf_auswahl_text(dialog) if ziel_combo.currentIndex() == 0 else None)

        def uebernehmen():
            k = schluessel()
            if k < 5 and not self.selected_faces:
                dialog.melden("Bitte zuerst Flächen im 3D-Bild anklicken (orange) – oder oben „Ganzes Bauteil“ wählen.")
                return False
            try:
                wert = None if (k == 7 and not val_input.text().strip()) else parse_number(val_input.text())
                t_u = parse_number(t_input.text()) if k in (WAERME_KONV_IDX, WAERME_STRAHL_IDX) else None
            except ValueError:
                QMessageBox.warning(self, "Wert fehlt", "Bitte einen gültigen Wert eingeben.")
                return False
            try:
                if k < 5:
                    dialog.angelegt = self.waerme_anlegen(_ARTEN[k], wert, t_u)
                else:
                    pi = bauteil_combo.currentIndex()
                    if k == 5:
                        self.setze_bauteil_quelle(pi, wert)
                        self.statusBar().showMessage(f"{namen[pi]}: Wärmequelle im Bauteil {wert:g} W")
                    elif k == 7:                           # WB1 (N71)
                        self.setze_bauteil_halten(pi, wert)
                        self.statusBar().showMessage(f"{namen[pi]}: " + ("wird nicht mehr auf fester Temperatur gehalten"
                                                     if wert is None else f"auf {wert:g} °C gehalten"))
                    else:
                        self.setze_bauteil_temperatur(pi, wert)
                    if hasattr(self, "_waerme_bauteil_zeilen"):
                        self._waerme_bauteil_zeilen()
                    dialog.angelegt = None
                    if hasattr(self, "_show_part_properties_refresh") and self._gewaehltes_bauteil() == pi:
                        self._show_part_properties_refresh(pi)
            except ValueError as e:
                QMessageBox.warning(self, "Wärme", str(e))
                return False
            return True
        dialog.angelegt = None
        dialog.uebernehmen_setzen(uebernehmen)
        return self._bf_zeigen(dialog)

    # ------------------------------------------------------------------ Eigenschaftsfeld
    def _show_waerme_properties(self, bc_data, item, ziel=None, fenster=None):
        """Eigenschaftsfeld einer Wärme-Randbedingung: Art, Wert, Umgebungstemperatur (Konvektion), Lastfall, Anwenden.
        Mit `ziel` (QFormLayout) und `fenster` (BF2): im Bedienfenster, OK/Anwenden dort übernehmen die Änderung."""
        pl = ziel if ziel is not None else self.prop_layout
        art0 = Art(bc_data.get("art")) if bc_data.get("art") is not None else Art.TEMP_FLAECHE
        type_combo = QComboBox()
        fuelle_typ_combo(type_combo, WAERME_TYPES)
        type_combo.setCurrentIndex(_ARTEN.index(art0) if art0 in _ARTEN else 0)
        pl.addRow("Art:", type_combo)
        wert_lbl = QLabel("")
        val_input = QLineEdit()
        wert = bc_data.get("value")
        i0 = type_combo.currentIndex()
        if isinstance(wert, (int, float)):
            val_input.setText(UN.zahl_text(wert, WAERME_ART[i0]))
        attach_check(val_input, "zahl", "Wert")
        pl.addRow(wert_lbl, val_input)
        richt_combo = QComboBox()
        richt_lbl, t_lbl = QLabel("Richtwerte:"), QLabel("Umgebungstemperatur T∞ (°C):")
        t_input = QLineEdit(f"{float(bc_data.get('t_umgebung', self._bezugstemperatur())):g}")
        attach_check(t_input, "zahl", "Umgebungstemperatur")
        pl.addRow(richt_lbl, richt_combo)
        pl.addRow(t_lbl, t_input)
        hilfe = QLabel("")
        hilfe.setWordWrap(True)
        hilfe.setStyleSheet("color: #909090;")
        pl.addRow(hilfe)

        def umschalten(*_):
            i = type_combo.currentIndex()
            wert_lbl.setText(f"{_WERT_NAME[i]} ({UN.einheit(WAERME_ART[i])}):")
            hilfe.setText(_HILFE[i])
            _richtwerte_fuellen(richt_combo, i)
            for w in (richt_combo, richt_lbl, t_input, t_lbl):
                w.setVisible(i in (WAERME_KONV_IDX, WAERME_STRAHL_IDX))
        type_combo.currentIndexChanged.connect(umschalten)
        umschalten()
        richt_combo.activated.connect(lambda *_: val_input.setText(f"{richt_combo.currentData():g}")
                                      if richt_combo.currentData() is not None else None)
        lc_spin = QSpinBox()
        lc_spin.setRange(1, 99)
        lc_spin.setValue(int(bc_data.get("load_case") or 1))
        lc_spin.setToolTip("Lastfall dieser Wärme-Randbedingung. „Rechnen“ rechnet alle Lastfälle nacheinander.")
        if bc_data.get("load_cases"):
            lc_spin.setEnabled(False)
            lc_spin.setToolTip("Über die Lastfall-Tabelle festgelegt (Kachel „Lastfälle“)")
        pl.addRow("Lastfall:", lc_spin)
        apply_btn = QPushButton("Anwenden")
        apply_btn.setObjectName("SuccessButton")

        def apply_changes():
            self._bc_offen = None
            i = type_combo.currentIndex()
            try:
                v = parse_number(val_input.text())
                t_u = parse_number(t_input.text()) if i in (WAERME_KONV_IDX, WAERME_STRAHL_IDX) else None
            except ValueError:
                QMessageBox.warning(self, "Fehler", "Bitte gültige Zahlen eingeben!")
                return False
            art = _ARTEN[i]
            if art == Art.KONVEKTION and v <= 0.0:
                QMessageBox.warning(self, "Wärme", "Der Wärmeübergang h muss größer als 0 sein (z. B. 10 W/(m²·K) für Luft).")
                return False
            if art == Art.STRAHLUNG and not (0.0 < v <= 1.0):
                QMessageBox.warning(self, "Wärme", "Der Emissionsgrad ε muss größer als 0 und höchstens 1 sein "
                                    "(z. B. 0,9 für Lack, 0,1 für blankes Metall).")
                return False
            if art in (Art.WAERMESTROM, Art.WAERMESTROMDICHTE) and v == 0.0:
                QMessageBox.warning(self, "Wärme", "Ein Wärmestrom mit Wert 0 hat keine Wirkung – bitte einen Wert ungleich 0 eingeben.")
                return False
            if art in (Art.TEMP_FLAECHE, Art.KONVEKTION, Art.STRAHLUNG) and not (T_MIN < (v if art == Art.TEMP_FLAECHE else t_u) < T_MAX):
                QMessageBox.warning(self, "Wärme", "Temperatur außerhalb des erlaubten Bereichs.")
                return False
            bc_val = UN.intern(v, WAERME_ART[i])
            extra = {"load_case": int(lc_spin.value())}
            if art in (Art.KONVEKTION, Art.STRAHLUNG):
                extra["t_umgebung"] = float(t_u)
            if bc_data["key"] in self.actors:
                for act in self.actors[bc_data["key"]]:
                    self.plotter.remove_actor(act)
                del self.actors[bc_data["key"]]
            anzeige = waerme_display(art, bc_val, extra.get("t_umgebung"))
            item.setText(bc_tree_label("thermal", anzeige))
            self._apply_bc_to_selection("thermal", _art_text(art), bc_val, anzeige, override_faces=bc_data.get("face_entries"),
                                        existing_key=bc_data["key"], extra=extra, art=art)
            neu = next((b for b in self.bcs if b.get("key") == bc_data["key"]), None)
            if neu is not None:
                self._highlight_bc(neu)
            return True
        if fenster is not None:                          # BF2
            fenster.uebernehmen_setzen(apply_changes)
            return fenster
        apply_btn.clicked.connect(apply_changes)
        pl.addRow(apply_btn)

        def offen(*_):
            self._bc_offen = {"key": bc_data["key"], "combo": type_combo, "apply": apply_changes}
        type_combo.currentIndexChanged.connect(offen)
        for e in (val_input, t_input):
            e.textEdited.connect(offen)

    # ------------------------------------------------------------------ Prüfliste
    def _waerme_zufuhr(self, aktiv=None):
        """TB2 (N61): Wird im Modell Wärme zugeführt oder entzogen? True/False; None = das Modell nutzt keine Wärme (keine
        Wärme-Randbedingung, keine Wärmequelle). Zufuhr: Wärmequelle im Bauteil ≠ 0, Heizleistung oder Wärmestromdichte ≠ 0, eine
        Fläche mit Temperatur ≠ Umgebung (Bezug bzw. T∞ von Luft, Konvektion, Strahlung) oder eine Umgebung ≠ Bezugstemperatur.
        Konvektion und Strahlung bei Umgebung = Bezug tauschen nur Wärme mit sich selbst aus und zählen nicht."""
        aktiv = [b for b in (self.bcs if aktiv is None else aktiv) if b.get("active", True)]
        waerme = [b for b in aktiv if b.get("type") == "thermal"]
        quellen = [v for v in (getattr(self, "part_quelle", None) or {}).values() if float(v) != 0.0]
        halten = list((getattr(self, "part_halten", None) or {}).values())          # WB1 (N71)
        if not waerme and not quellen and not halten:
            return None
        if quellen:
            return True
        bezug = self._bezugstemperatur()
        umgebungen = {bezug}
        luft = self._luft()
        if luft["aktiv"]:
            umgebungen.add(WL.umgebung(luft, bezug))
        for b in waerme:
            if b.get("art") in (Art.KONVEKTION.value, Art.STRAHLUNG.value):
                umgebungen.add(float(b.get("t_umgebung", bezug)))
        if any(any(abs(float(t) - u) > 1e-9 for u in umgebungen) for t in halten):   # WB1: Bauteil wärmer/kälter als Umgebung
            return True
        for b in waerme:
            try:
                art, wert = b.get("art"), float(b.get("value") or 0.0)
            except (TypeError, ValueError):
                continue
            if art in (Art.WAERMESTROM.value, Art.WAERMESTROMDICHTE.value) and wert != 0.0:
                return True
            if art == Art.TEMP_FLAECHE.value and any(abs(wert - t) > 1e-9 for t in umgebungen):
                return True
            if art in (Art.KONVEKTION.value, Art.STRAHLUNG.value) and abs(float(b.get("t_umgebung", bezug)) - bezug) > 1e-9:
                return True
        return abs(WL.umgebung(luft, bezug) - bezug) > 1e-9 if luft["aktiv"] else False

    def _pruefpunkte_waerme_rb(self, aktiv):
        """Wärme-Randbedingungen: Prüfungen der Wärmerechnung in beiden Modi (TM2 Exact, TR1 Rapid) – jedes Bauteil
        braucht λ, mindestens eine Fläche Temperatur oder Konvektion. (Der TM1-Hinweis „in Rapid folgt“ entfällt mit TR1.)"""
        from src.ui.pruefliste import Pruefpunkt
        from src.fenster.pruefliste import REITER_LASTEN_LAGER, REITER_WERKSTOFFE_KONTAKTE
        waerme = [b for b in aktiv if b.get("type") == "thermal"]
        quellen = {p: v for p, v in (getattr(self, "part_quelle", None) or {}).items() if float(v) != 0.0}
        halten = dict(getattr(self, "part_halten", None) or {})                    # WB1 (N71)
        if not waerme and not quellen and not halten:
            return []
        punkte = []
        if (waerme or halten) and self._waerme_zufuhr(aktiv) is False:           # TB2 (N61): schon vor der Rechnung sagen, dass es kalt bleibt
            punkte.append(Pruefpunkt(
                "warnung", "Keine Wärmezufuhr: Keine Wärmequelle im Bauteil, keine Heizleistung und keine Fläche mit einer Temperatur "
                "über oder unter der Umgebung – die Temperatur wird überall gleich der Bezugstemperatur "
                f"({self._bezugstemperatur():g} °C). Konvektion und Strahlung allein erzeugen keine Wärme. Abhilfe: Wärmequelle im "
                "Bauteil, Heizleistung auf einer Fläche oder eine Temperatur auf einer Fläche angeben.", REITER_LASTEN_LAGER))
        for pi in range(max(len(self.cad_parts), 1)):
            lam = (self._part_material(pi) or {}).get("lam")
            if not lam or float(lam) <= 0:
                name = self._part_names()[pi] if self.cad_parts else "Modell"
                punkte.append(Pruefpunkt(
                    "fehler", f"„{name}“: Der Werkstoff hat keine Wärmeleitfähigkeit λ – ohne sie lässt sich die "
                    "Temperatur nicht berechnen. Im Werkstoff eintragen (z. B. Stahl 54 W/(m·K)) oder einen Werkstoff aus "
                    "der Bibliothek wählen.", REITER_WERKSTOFFE_KONTAKTE, ("Werkstoff öffnen", lambda p=pi: self.on_material(p))))
        luft = self._luft()
        if luft["aktiv"]:                       # TW1 (N17): die Standard-Luft hält jedes Bauteil an seinen freien Flächen
            punkte.append(Pruefpunkt(
                "hinweis", f"Alle freien Außenflächen ohne eigene Wärme-Randbedingung geben Wärme an Luft ab "
                f"(h = {luft['h']:g} W/(m²·K), T∞ = {WL.umgebung(luft, self._bezugstemperatur()):g} °C). Werte ändern oder "
                "ausschalten: Eintrag „Konvektion an Luft (Standard)“ im Modellbaum.", REITER_LASTEN_LAGER))
        elif not halten and not any(b.get("art") in (Art.TEMP_FLAECHE.value, Art.KONVEKTION.value, Art.STRAHLUNG.value)
                                    for b in waerme):
            punkte.append(Pruefpunkt(
                "fehler", "Mindestens eine Fläche braucht eine Temperatur oder Konvektion (oder Strahlung) – sonst ist die Temperatur "
                "nicht bestimmt (die zugeführte Wärme kann nirgends hin).", REITER_LASTEN_LAGER))
        if quellen:
            namen_q = self._part_names() if self.cad_parts else ["Modell"]
            for pi in sorted(quellen):
                if 0 <= pi < len(namen_q):
                    lam_q = (self._part_material(pi) or {}).get("lam")
                    if not lam_q or float(lam_q) <= 0:
                        punkte.append(Pruefpunkt(
                            "fehler", f"„{namen_q[pi]}“ hat eine Wärmequelle, aber der Werkstoff keine Wärmeleitfähigkeit λ. "
                            "Im Werkstoff eintragen oder einen Werkstoff aus der Bibliothek wählen.", REITER_WERKSTOFFE_KONTAKTE,
                            ("Werkstoff öffnen", lambda p=pi: self.on_material(p))))
        # TW1 (N18, Doku 60 § 4.10): Rapid rechnet ohne E(T) – Werkstoffe mit Datensätzen je Temperatur: Hinweis mit der Größenordnung
        if getattr(self, "modus", "schnell") == "schnell":
            from src.materials import datensatz
            namen_m = self._part_names() if self.cad_parts else ["Modell"]
            for pi in range(max(len(self.cad_parts), 1)):
                m = self._part_material(pi) or {}
                ts = sorted({float(d.get("T", 23.0)) for d in (m.get("temperatur_daten") or [])})
                if len(ts) < 2:
                    continue
                try:
                    es = [float(datensatz(m, t, m.get("zustand")).get("E")) for t in ts]
                except (TypeError, ValueError):
                    continue
                if min(es) > 0 and max(es) / min(es) - 1.0 > 0.05:
                    punkte.append(Pruefpunkt(
                        "hinweis", f"„{namen_m[pi]}“: Rapid rechnet den E-Modul nur bei {float(m.get('temperatur', 23.0)):g} °C "
                        f"({float(m['E']):g} MPa); laut Werkstoffdaten liegt er zwischen {ts[0]:g} und {ts[-1]:g} °C bei {min(es):g} … "
                        f"{max(es):g} MPa (bis {100.0 * (max(es) / min(es) - 1.0):.0f} % Unterschied). Für die Verformung bei höheren "
                        "Temperaturen den Modus Exact wählen – er rechnet E(T) je Element.", REITER_WERKSTOFFE_KONTAKTE))
        # Strahlung im Bauteil mit Temperatur unter dem absoluten Nullpunkt o. Ä. fängt der Dialog ab (T_MIN)
        # TM4: Temperatur plus Lager/Lasten = Wärmedehnung aus dem Feld; ohne α kann sie nicht entstehen und die Rechnung bricht mit
        # einer Fehlermeldung ab – vorher warnen (Warnung, weil ein Bauteil auf Bezugstemperatur ohne α weiterrechnen darf)
        if any(b.get("type") in ("support", "force", "displacement") for b in aktiv):
            for pi in range(max(len(self.cad_parts), 1)):
                if not (self._part_material(pi) or {}).get("alpha"):
                    name = self._part_names()[pi] if self.cad_parts else "Modell"
                    punkte.append(Pruefpunkt(
                        "warnung", f"„{name}“: Der Werkstoff hat keine Wärmedehnzahl α. Die berechnete Temperatur erzeugt dann keine "
                        "Wärmedehnung und keine Spannung – die Rechnung bricht ab, sobald das Bauteil von der Bezugstemperatur "
                        "abweicht. α im Werkstoff eintragen (z. B. Stahl 12·10⁻⁶ 1/K) oder einen Werkstoff aus der Bibliothek wählen.",
                        REITER_WERKSTOFFE_KONTAKTE, ("Werkstoff öffnen", lambda p=pi: self.on_material(p))))
        # TM4 (Doku 60 § 4.4): „ΔT je Bauteil“ und berechnete Temperatur zugleich – es gilt die berechnete Verteilung
        dts = []
        for b in aktiv:
            try:
                if b.get("type") == "temperature" and float(b.get("value") or 0.0) != 0.0:
                    dts.append(b)
            except (TypeError, ValueError):
                pass
        if dts:
            namen = self._part_names() if self.cad_parts else ["Modell"]
            teile = sorted({int(b["part_idx"]) for b in dts if b.get("part_idx") is not None})
            wo = ", ".join(namen[p] if 0 <= p < len(namen) else f"Bauteil {p + 1}" for p in teile) or "alle Bauteile"
            punkte.append(Pruefpunkt(
                "warnung", f"Für {wo} ist eine Temperaturänderung ΔT eingegeben und zugleich eine Temperatur berechnet "
                "(Wärme-Randbedingungen). Es gilt nur die berechnete Verteilung – ΔT je Bauteil wird nicht berücksichtigt. "
                "ΔT entfernen, wenn es nur ein Überbleibsel ist.", REITER_LASTEN_LAGER,
                ("ΔT je Bauteil entfernen", self._dt_je_bauteil_entfernen)))
        return punkte

    def _dt_je_bauteil_entfernen(self):
        """TM4: alle Temperaturänderungen ΔT je Bauteil entfernen (Handgriff der Prüfliste)."""
        self.bcs = [b for b in self.bcs if b.get("type") != "temperature"]
        self._temperatur_zeilen_sync()
        self._mark_results_stale("Temperaturänderung ΔT entfernt")
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
