"""
Ergebnisse im Exact-Modus (PR8, Doku 51 § 11): Wahl von Lastfall und Lastschritt („Schritt k von N“ wie im Rapid-Modus),
Abspielen der Schritte, Kontakt-/Schrauben-/Konvergenzangaben im Auswertungsbaum, Kraft-Weg-Diagramm, Vergleich Rapid ↔
Exact, Export (VTU, CSV) und Speichern/Laden des Ergebnisses neben der Projektdatei.

Die Zahlen liefert `src/postprocessing/praezise_auswertung.py`; dieses Modul verbindet sie mit dem Hauptfenster. Es wird mit
`PraeziseMixin` (fenster/praezise.py) in `MainWindow` eingemischt.
"""
import json
import os

import numpy as np
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QFileDialog, QMessageBox

from src import units as UN
from src.fenster.hilfen import kontakt_kraft_text, ue, stellen_fmt
from src.postprocessing import praezise_auswertung as PA
from src.postprocessing import stellungen as ST

TAG = "praezise_info"                      # Kennung der Zeilen im Auswertungsbaum (zum Entfernen)
ORDNER_ENDUNG = "_praezise"                # <Projekt>/<Name>_praezise/ enthält das gespeicherte Ergebnis
VERSPANNT = 3.0       # EX2 (N168): ∫p dA mehr als 3 × Resultierende → Verspannung nennen (Welle/Buchse Spiel 0,05: 2,3)


class PraeziseErgebnisMixin:

    # ------------------------------------------------------------------ Auswahl Lastfall / Schritt
    def _praezise_felder(self):
        """Programmgrößen des gewählten Lastfalls und Schritts bzw. Inkrements (U106, Auswahl ab 1000 in der Liste)."""
        inkr = getattr(self, "_praezise_inkr", None)
        if inkr is not None and self.praezise_ergebnis is not None:
            lr = self.praezise_ergebnis.lastfall(self._praezise_lf)
            if 0 <= inkr < len(lr.inkremente):
                return lr.inkremente[inkr]
        return PA.felder_schritt(self.praezise_ergebnis, self._praezise_lf, self._praezise_schritt)

    def _praezise_inkremente_liste(self):
        """U106: Inkremente des gewählten Lastfalls (nur bei „alle Inkremente“ gerechnet): [(Index, Text)]."""
        pe = self.praezise_ergebnis
        if pe is None:
            return []
        lr = pe.lastfall(self._praezise_lf)
        out = []
        if any(pf.get("stellung") for pf in lr.inkremente or []):
            return []                         # XS1: Zwischenschritte (Stellungen) wählt der Regler im Abspielfenster
        for i, pf in enumerate(lr.inkremente or []):
            out.append((i, f"Inkrement {int(pf.get('schritt', 0))}.{int(pf.get('inkrement', 0))} "
                           f"(Zeit {float(pf.get('zeit') or 0.0):.3f})"))
        return out

    def _praezise_wg_voll(self):
        """XS1 (N96): die gerechneten Inkremente des angezeigten Exact-Lastfalls als Stellungen für Regler und Abspielfenster –
        dieselbe Struktur wie ein Rapid-Ergebnis mit Stellungen (`ST.wiedergabefolge`: Liste `schritte` + letzter Schritt mit
        `stellungen`). Jede Stellung verweist mit `exact_inkr` auf ihr Inkrement (volle Felder: Spannungen, Kontaktdruck,
        -status, -spalt, gerechnet, nicht interpoliert). Höchstens `ST.EXACT_STELLUNGEN_MAX` Stellungen, gleichmäßig über die
        Zeit gewählt. None ohne Inkremente. Einmal je Ergebnis und Lastfall gebaut (gleiche Liste → Regler bleibt stehen)."""
        pe = getattr(self, "praezise_ergebnis", None)
        if pe is None:
            return None
        schl = (id(pe), getattr(self, "_praezise_version", 0), self._praezise_lf)
        c = getattr(self, "_praezise_wg_cache", None)
        if c is not None and c[0] == schl:
            return c[1]
        try:
            lr = pe.lastfall(self._praezise_lf)
            voll = ST.exact_stellungen(lr.inkremente or [], len(lr.schritte))
        except Exception as e:                                       # noqa: BLE001 – dann nur Lastschritte
            print(f"Exact-Stellungen nicht gebildet: {e}")
            voll = None
        self._praezise_wg_cache = (schl, voll)
        return voll

    def _praezise_schrittzahl(self):
        pe = self.praezise_ergebnis
        return len(pe.lastfall(self._praezise_lf).schritte) if pe is not None else 0

    def _praezise_auswahl_fuellen(self):
        """Lastfall- und Schrittliste (dieselben Felder wie im Rapid-Modus) aus dem Exact-Ergebnis füllen."""
        pe = self.praezise_ergebnis
        if pe is None:
            return
        lc = self.load_case_combo
        lc.blockSignals(True)
        lc.clear()
        for k in sorted(pe.lastfaelle):
            lc.addItem(self._load_case_title(k), k)
        lc.setCurrentIndex(max(0, lc.findData(self._praezise_lf)))
        lc.blockSignals(False)
        mehrere = len(pe.lastfaelle) > 1
        self.load_case_label.setVisible(mehrere)
        self.load_case_widget.setVisible(mehrere)
        self.load_case_compare_btn.setVisible(False)           # „Alle vergleichen“ gehört zu den Rapid-Ergebnissen
        self._materialstudie_knopf_sync()                      # MS2: Vergleichstabelle auch für Exact
        n = self._praezise_schrittzahl()
        sc = self.schritt_combo
        sc.blockSignals(True)
        sc.clear()
        for k in range(1, n + 1):
            sc.addItem(f"Schritt {k} von {n}", k)
        inkr = self._praezise_inkremente_liste()                  # U106: Inkremente hinter den Schritten (Auswahl ab 1000)
        for i, text in inkr:
            sc.addItem(text, 1000 + i)
        if getattr(self, "_praezise_inkr", None) is not None and inkr:
            sc.setCurrentIndex(max(0, sc.findData(1000 + self._praezise_inkr)))
        else:
            sc.setCurrentIndex((self._praezise_schritt or n) - 1)
        sc.blockSignals(False)
        sichtbar = n > 1 or bool(inkr)
        self.schritt_label.setVisible(sichtbar)
        sc.setVisible(sichtbar)
        self._schritt_abspiel_sync()

    def _praezise_auswahl_zuruecksetzen(self):
        """Zurück im Rapid-Modus: Auswahl und „Alle vergleichen“ wie vorher."""
        self.load_case_compare_btn.setVisible(True)
        self._update_load_case_selector()
        res = getattr(self, "computed_results", None)
        voll = self._voll_ergebnis(res)
        for k, r in (getattr(self, "load_case_results", None) or {}).items():
            if r is voll:
                self.load_case_combo.blockSignals(True)
                self.load_case_combo.setCurrentIndex(max(0, self.load_case_combo.findData(k)))
                self.load_case_combo.blockSignals(False)
                break
        self._update_schritt_selector()
        self._schritt_abspiel_sync()

    def _praezise_lastfall_gewaehlt(self, idx):
        k = self.load_case_combo.itemData(idx)
        if k is None or k == self._praezise_lf:
            return
        s_alt = self.schritt_combo.currentData() if self.schritt_combo.count() else None
        self._praezise_lf = int(k)
        n = self._praezise_schrittzahl()
        self._praezise_inkr = None
        self._praezise_schritt = s_alt if s_alt is not None and s_alt < n else None
        self._praezise_auswahl_fuellen()
        self._praezise_anzeige_neu()
        self._karte_nachfuehren()                               # MS2: Ergebniskarte des angezeigten Lastfalls
        self.statusBar().showMessage(f"{self._load_case_title(k)} angezeigt (Exact)"
                                     + (f", Schritt {self._praezise_schritt or n} von {n}" if n > 1 else ""))

    def _praezise_schritt_gewaehlt(self, idx):
        s = self.schritt_combo.itemData(idx)
        n = self._praezise_schrittzahl()
        if s is None or n < 1:
            return
        if int(s) >= 1000:                                        # U106: ein Inkrement gewählt
            self._praezise_inkr = int(s) - 1000
            self._praezise_anzeige_neu()
            self.statusBar().showMessage(f"{self.schritt_combo.itemText(idx)} angezeigt (Exact)")
            return
        if getattr(self, "_praezise_inkr", None) is not None:      # von Inkrement zurück auf Schritt
            self._praezise_inkr = None
            self._praezise_schritt = None if int(s) == n else int(s)
            self._praezise_anzeige_neu()
            self.statusBar().showMessage(f"Schritt {int(s)} von {n} angezeigt (Exact)")
            return
        neu = None if int(s) == n else int(s)
        if neu == self._praezise_schritt:
            return
        self._praezise_schritt = neu
        self._praezise_anzeige_neu()
        self.statusBar().showMessage(f"Schritt {int(s)} von {n} angezeigt (Exact)")

    def zeige_praezise_schritt(self, s, lastfall=None):
        """Lastfall und Schritt s (1…N) des Exact-Ergebnisses anzeigen (Schnittstelle, Tests)."""
        pe = self.praezise_ergebnis
        if pe is None:
            raise KeyError("Kein Exact-Ergebnis vorhanden")
        if lastfall is not None and int(lastfall) not in pe.lastfaelle:
            raise KeyError(f"Lastfall {lastfall} nicht gerechnet")
        if lastfall is not None:
            self._praezise_lf = int(lastfall)
        n = self._praezise_schrittzahl()
        if not 1 <= int(s) <= n:
            raise KeyError(f"Lastschritt {s} nicht gerechnet (1 … {n})")
        self._praezise_inkr = None
        self._praezise_schritt = None if int(s) == n else int(s)
        self._praezise_auswahl_fuellen()
        self._praezise_anzeige_neu()

    def _praezise_anzeige_neu(self):
        """Anzeige nach Wechsel von Lastfall oder Schritt: Ergebnisliste, Fläche, Reaktionen, Baum, Ampel."""
        animiert = getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked()
        if animiert:
            self.anim_btn.setChecked(False)
        self._clear_result_warnings()
        self._praezise_combo_sync(True)
        self.update_results_visualization()
        self._praezise_zeige_reaktionen()
        self._praezise_baum()
        self._praezise_lampe()
        if animiert and self.actors.get("results"):
            self.anim_btn.setChecked(True)

    # ------------------------------------------------------------------ Auswertungsbaum
    def _praezise_baum_leeren(self):
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() in (TAG, "strength_result"):      # Festigkeit gehört zum Rapid- oder Exact-Ergebnis
                self.eval_model.removeRow(row)

    def _praezise_baum(self):
        """Zeilen zur Exact-Rechnung: Netz und Konvergenz, Kontakt (Kräfte, Druck, Haften/Gleiten), Schraubenkräfte,
        Plastizität – für den gewählten Lastfall und Schritt."""
        self._praezise_baum_leeren()
        pe = self.praezise_ergebnis
        if pe is None or self.modus != "praezise":
            return
        d = PA.bericht_daten(pe, self._praezise_lf, schritt=self._praezise_schritt)
        pf = self._praezise_felder()
        k = self._praezise_schritt or self._praezise_schrittzahl()
        de = lambda x, s=1: f"{x:.{s}f}".replace(".", ",")                       # noqa: E731

        def wurzel(titel, zeilen):
            if not zeilen:
                return
            root = QStandardItem(titel)
            root.setEditable(False)
            root.setData(TAG)
            for t in zeilen:
                it = QStandardItem(t)
                it.setEditable(False)
                it.setData(TAG)
                root.appendRow(it)
            self.eval_model.appendRow(root)
        n, kv = d["netz"], d["konvergenz"]
        zeilen = [f"Netz: {n['elemente']:,} Tet10-Elemente, {n['fhg']:,} Freiheitsgrade".replace(",", " ")]
        if kv:
            zeilen.append(f"Newton: {kv.get('inkremente', 0)} Inkremente, {kv.get('iterationen', 0)} Iterationen, "
                          f"{kv.get('wiederholungen', 0)} Wiederholungen mit kleinerem Inkrement")
        zeilen.append(f"Rechenzeit ccx {de(d['zeit_s'])} s, Speicher {de(d['ram_mb'] / 1024.0, 2)} GB")
        wurzel("Exact-Rechnung", zeilen)
        self._praezise_festigkeit_baum()                  # UA3: Festigkeit je Bauteil wie im Rapid-Modus
        self._show_strength_summary()
        zeilen = []
        for c in d["kontakte"]:
            if c.get("normal_force") is None and c["art"] == "bonded":
                continue
            art = {"bonded": "verbunden", "no_separation": "ohne Abheben", "frictionless": "reibungsfrei",
                   "frictional": f"Reibung μ = {de(c['mu'], 2)}"}.get(c["art"], c["art"])
            t = f"Paar {c['index']} ({art})"
            if c.get("normal_force") is not None and np.isfinite(c["normal_force"]):
                gross = stellen_fmt                                  # UB2 (N140): eine Formatierfunktion für Rapid und Exact
                # EX3 (Entscheid): beide Werte, gleich in Rapid, Exact und Bericht – Normalkraft (Summe der
                # senkrechten Anteile, für μ·F_N und Presssitz) · resultierende Kontaktkraft (Betrag der Vektorsumme)
                fn = c.get("normal_anzeige")
                if fn is None or not np.isfinite(fn):              # ältere Ergebnisse ohne Anzeigewert (EX3)
                    fn = c["normal_force"]
                t += f": {kontakt_kraft_text(fn, c.get('kraft_resultierende'), lambda v: ue(v, 'F', gross(v, '.0f')))}"
                fr = c.get("kraft_resultierende")
                if fr is not None and np.isfinite(fr) and fn > VERSPANNT * max(float(fr), 1e-9):
                    t += " (die Teile pressen ringsum gegeneinander, z. B. Presssitz)"
                if c.get("friction_force") and c["friction_force"] > max(1e-6, 1e-6 * abs(float(c["normal_force"]))):   # RE1 (N124): Rundungsrauschen bei μ = 0 ist keine Reibkraft
                    t += f", Reibkraft {ue(c['friction_force'], 'F', gross(c['friction_force'], '.0f'))}"
                if c.get("max_pressure") is not None and np.isfinite(c["max_pressure"]):
                    if c["max_pressure"] <= 0.0 and c["normal_force"] > 1e-6:
                        t += ", p_max nicht bestimmt (Druckfeld 0 bei Normalkraft > 0)"      # Rechendaten, nicht Rundung (UA3, U54)
                    else:
                        t += f", p_max {ue(c['max_pressure'], 'S', gross(c['max_pressure'], '.1f'))}"
                        pk = c.get("max_pressure_knoten")
                        # EX4 (N179): p_max ist über eine Elementlage geglättet; das Bild zeigt die Knotenwerte – beide nennen
                        # (Schnapphaken: geglättet 74,2, im Bild bis 117 MPa an der Rastkante)
                        if pk is not None and np.isfinite(pk) and pk > 1.05 * float(c["max_pressure"]):
                            t += f" (geglättet; Knotenwert bis {ue(pk, 'S', gross(pk, '.1f'))})"
                if c.get("knoten_geschlossen") is not None:
                    t += (f", Knoten geschlossen {c['knoten_geschlossen']} (haften {c['knoten_haftend']}, "
                          f"gleiten {c['knoten_gleitend']})")
            zeilen.append(t)
        wurzel("Kontakt (Exact)", zeilen)
        bf = pf.get("bolt_forces") or []
        wurzel("Schraubenkräfte (Exact)", [f"Schraube {i + 1}: {ue(f, 'F', '.0f')} (Zug positiv)"
                                             for i, f in enumerate(bf) if f is not None and np.isfinite(f)])
        s = d["schritte"][k - 1] if 0 < k <= len(d["schritte"]) else None
        if s and s.get("peeq_max") is not None:
            zeilen = [f"größte plastische Vergleichsdehnung {de(s['peeq_max'], 3)} %"]
            if s.get("auslastung_peeq_max") is not None:
                zeilen.append(f"größte Auslastung gegen Bruchdehnung {de(s['auslastung_peeq_max'], 1)} %")
            if float(s["peeq_max"]) > 2e-3:                # RE1 (N117): Hinweis auch bei Ergebnissen, die vor KP1 gerechnet wurden
                zeilen.append("bleibende Verformung: der Werkstoff ist geflossen; Spannungen, die nach dem Entlasten bleiben, "
                              "sind Eigenspannungen (echt, kein Rechenfehler)")
            wurzel("Plastizität (Exact)", zeilen)
        wb = pf.get("waermebilanz")                       # TM2: Wärmestrom je Fläche, zugeführt/abgeführt, Abweichung
        if wb:
            from src.postprocessing.waermebilanz import WARN_PROZENT, grenz_zeilen, text_zeilen
            T = np.asarray(pf.get("nodal_temperature"), float)
            zeilen = [f"Temperatur: min {de(float(np.nanmin(T)), 2)} °C, max {de(float(np.nanmax(T)), 2)} °C"] if T.size else []
            zeilen += [f"{t}: {w}" for t, w in text_zeilen(wb)]
            if wb.get("abweichung_prozent", 0.0) >= WARN_PROZENT:
                zeilen.append("⚠ Bilanz auffällig – Netz an den Wärmeflächen feiner einstellen")
            zeilen += [f"{t}: {w}" for t, w in grenz_zeilen(wb)]                 # TM6: Werkstoffgrenze mit Ort
            wurzel("Wärmebilanz (Exact, + = zugeführt)", zeilen)

    # Schritte abspielen, Zwischenbilder, GIF: fenster/ergebnis_ansicht.py (UA4)

    # ------------------------------------------------------------------ Schnittkräfte
    def _praezise_schnittkraefte(self, normale, ursprung):
        """Schnittkräfte des gewählten Schritts für die Schnittebene der Ansicht (Anzeigekoordinaten im Gitterrahmen R):
        Ebene ins Modellsystem, Spannungsintegral über den Schnitt des Tet10-Netzes (Doku 51 § 11.2)."""
        R = np.asarray(self._grid_R(), float)
        return PA.schnittkraefte(self.praezise_ergebnis, R.T @ np.asarray(normale, float), R.T @ np.asarray(ursprung, float),
                                 self._praezise_lf, self._praezise_schritt)

    # ------------------------------------------------------------------ Kraft-Weg
    def _praezise_lastfall_titel(self):
        return {k: self._load_case_title(k) for k in self.praezise_ergebnis.lastfaelle}

    def on_praezise_kraft_weg(self):
        """Kraft-Weg-Diagramm aus dem Exact-Ergebnis (Lagerreaktion, Last, Kontakt-, Schraubenkraft über Weg oder Zeit)."""
        if self.praezise_ergebnis is None:
            QMessageBox.information(self, "Kraft-Weg", "Es liegt kein Ergebnis der Exact-Rechnung vor – im Modus "
                                    "„Exact“ rechnen.")
            return None
        from src.ui.praezise_ergebnis_fenster import KraftWegFenster
        if getattr(self, "_kraft_weg_fenster", None) is not None:
            self._kraft_weg_fenster.close()
        w = KraftWegFenster(self, self.praezise_ergebnis, self._praezise_lastfall_titel(), self._praezise_lf,
                            fein_callback=self._praezise_fein_rechnen)
        self._kraft_weg_fenster = w
        self._place_fenster(w)
        return w

    def _praezise_fein_rechnen(self):
        """Kraft-Weg-Fenster: dieselbe Aufgabe mit allen Inkrementen neu rechnen (Einstellung „Zwischenergebnisse“ auf „alle“)."""
        antwort = QMessageBox.question(self, "Feinere Kraft-Weg-Kurve",
                                       "Die Aufgabe wird mit allen Inkrementen neu gerechnet (ein Kurvenpunkt je Inkrement). "
                                       "CalculiX nimmt dafür feinere Inkremente; die Rechenzeit ist etwa 2–3-fach. Fortfahren?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if antwort != QMessageBox.Yes:
            return False
        self.praezise_einst["inkremente"] = "alle"
        self._mark_modified("Zwischenergebnisse: alle Inkremente")
        self.on_solve_praezise()
        return True

    # ------------------------------------------------------------------ Vergleich Rapid ↔ Exact
    def _schnell_flaeche(self):
        """(Punkte im Modellsystem, Felder) der Ergebnisfläche der Rapid-Rechnung oder None mit Grund."""
        if getattr(self, "computed_results", None) is None:
            return None, "Es liegt kein Rapid-Ergebnis vor – im Modus „Rapid“ rechnen."
        if getattr(self, "_results_stale", False):
            return None, "Das Rapid-Ergebnis ist veraltet (Modell geändert) – im Modus „Rapid“ neu rechnen."
        cache = getattr(self, "_cad_result_cache", None)
        if cache is None or "surf" not in cache or "Spannung Von-Mises (MPa)" not in cache["surf"].point_data:
            if not self.actors.get("voxel"):
                return None, "Das Voxelnetz zum Rapid-Ergebnis fehlt."
            try:
                self.update_results_visualization()
                cache = getattr(self, "_cad_result_cache", None)
                if cache is None:
                    self._results_on_cad_surface(self.actors["voxel"][0].mapper.GetInput(), 0.0)
                    cache = self._cad_result_cache
            except Exception as e:                           # noqa: BLE001
                return None, f"Die Rapid-Ergebnisfläche lässt sich nicht aufbauen ({e})."
        surf = cache["surf"]
        R = np.asarray(self._grid_R(), float)
        felder = {n: np.asarray(surf.point_data[n]) for n in surf.point_data.keys()
                  if not n.startswith("_") and np.asarray(surf.point_data[n]).ndim == 1}
        return (np.asarray(cache["base"], float) @ R, felder), ""

    def _schnell_werte_fn(self):
        """Funktion (Punkte im Modellsystem, Feldname) → Rapid-Wert im Material (Voxel, trilinear) oder None."""
        vox = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        if vox is None:
            return None
        from src.physics.field_mapping import VoxelFieldMapper
        R = np.asarray(self._grid_R(), float)
        mapper = VoxelFieldMapper(vox)

        def fn(punkte, name):
            if name not in vox.point_data:
                self.update_results_visualization()
            P = np.atleast_2d(np.asarray(punkte, float)) @ R.T
            return mapper.interpolate(P, {"v": np.asarray(vox.point_data[name])})["v"]
        return fn

    def praezise_gegenueberstellung(self):
        """`Gegenueberstellung` der Rapid- und Exact-Ergebnisse oder (None, Grund)."""
        if self.praezise_ergebnis is None:
            return None, "Es liegt kein Ergebnis der Exact-Rechnung vor."
        fl, grund = self._schnell_flaeche()
        if fl is None:
            return None, grund
        g = PA.Gegenueberstellung(self.praezise_ergebnis, self._praezise_lf, self._praezise_schritt, fl[0], fl[1])
        if not g.groessen():
            return None, "Rapid- und Exact-Ergebnis haben keine gemeinsame Größe."
        return g, ""

    def on_praezise_vergleich(self):
        """Fenster „Vergleich Rapid ↔ Exact“ (Differenzbild, Tabelle der Spitzen, Sonde, Pfad)."""
        g, grund = self.praezise_gegenueberstellung()
        if g is None:
            QMessageBox.information(self, "Vergleich Rapid ↔ Exact", grund + "\n\nDer Vergleich braucht beide "
                                    "Ergebnisse zum selben Modell: erst im Modus „Rapid“, dann im Modus „Exact“ rechnen.")
            return None
        from src.postprocessing.compare_window import SchnellPraeziseVergleich
        if getattr(self, "_praezise_vergleich_fenster", None) is not None:
            self._praezise_vergleich_fenster.close()
        w = SchnellPraeziseVergleich(self, g, self._schnell_werte_fn(), np.asarray(self._grid_R(), float),
                                     style_sheet=self.styleSheet(), bg_white=getattr(self, "_bg_white", False))
        self._praezise_vergleich_fenster = w
        w.show()
        return w

    def praezise_vergleich_berichtsdaten(self, groessen=("Spannung Von-Mises (MPa)", "Verschiebung (mm)")):
        """Vergleichstabellen für den Bericht ([] ohne Rapid-Ergebnis)."""
        try:
            g, _ = self.praezise_gegenueberstellung()
        except Exception:                                    # noqa: BLE001 – Zusatz im Bericht
            return []
        if g is None:
            return []
        out = []
        for name in groessen:
            if name in g.groessen():
                v = g.ergebnis(name)
                out.append(dict(feld=name, tabelle=PA.vergleich_tabelle(v), rms_relativ=v.get("rms_relativ"), n=v["n"],
                                abstand_max=g.abstand_max))
        return out

    # ------------------------------------------------------------------ Export
    def _praezise_export_vtu(self):
        if not self._export_veraltet_ok():
            return None
        base = os.path.splitext(self.project_file or self.cad_path or "ergebnis")[0] + "_praezise.vtu"
        path, _ = QFileDialog.getSaveFileName(self, "Exact-Ergebnis als VTU exportieren (ParaView)", base, "VTK-Netz (*.vtu)")
        if not path:
            return None
        try:
            namen = PA.export_vtu(self.praezise_ergebnis, path, self._praezise_lf, self._praezise_schritt)
        except Exception as e:                               # noqa: BLE001
            QMessageBox.critical(self, "Exportieren", f"VTU konnte nicht geschrieben werden:\n{e}")
            return None
        self.statusBar().showMessage(f"VTU exportiert: {path} ({len(namen)} Felder, Tet10-Netz)")
        return path

    def _praezise_export_csv(self):
        if not self._export_veraltet_ok():
            return None
        base = os.path.splitext(self.project_file or self.cad_path or "ergebnis")[0] + "_praezise.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Knotenwerte (Exact) als CSV exportieren", base, "CSV (*.csv)")
        if not path:
            return None
        from src.postprocessing.export import export_csv
        try:
            g = PA.gitter(self.praezise_ergebnis, self._praezise_lf, self._praezise_schritt, mit_teil=False)
            n = export_csv(g, None, path)
        except Exception as e:                               # noqa: BLE001
            QMessageBox.critical(self, "Exportieren", f"CSV konnte nicht geschrieben werden:\n{e}")
            return None
        self.statusBar().showMessage(f"CSV exportiert: {path} ({n} Knoten)")
        return path

    # ------------------------------------------------------------------ Speichern / Laden
    def _praezise_ordner(self, projektdatei):
        d, name = os.path.split(os.path.abspath(projektdatei))
        return os.path.join(d, os.path.splitext(name)[0] + ORDNER_ENDUNG)

    def _praezise_ergebnis_speichern(self, projektdatei):
        """Netz und Ergebnis der Exact-Rechnung neben die Projektdatei legen (komprimiert). Ohne Ergebnis: ein altes
        gespeichertes Ergebnis desselben Projekts wird entfernt (sonst käme es beim Laden zurück)."""
        import shutil
        ordner = self._praezise_ordner(projektdatei)
        if self.praezise_ergebnis is None:
            if os.path.isdir(ordner) and os.path.isfile(os.path.join(ordner, "ergebnis.json")):
                shutil.rmtree(ordner, ignore_errors=True)
            return 0
        try:
            n = PA.speichern(self.praezise_ergebnis, ordner, self._praezise_pruefsumme()
                             if not self._praezise_stale else "veraltet")
        except Exception as e:                               # noqa: BLE001 – Speichern des Projekts nicht verhindern
            QMessageBox.warning(self, "Speichern", f"Das Ergebnis der Exact-Rechnung konnte nicht gespeichert werden:\n{e}")
            return 0
        self.statusBar().showMessage(f"Projekt und Exact-Ergebnis gespeichert ({n / 1e6:.1f} MB im Ordner "
                                     f"{os.path.basename(ordner)})")
        return n

    def _praezise_variante_speichern(self, name=None, ziel_ordner=None):
        """OP2 (Varianten für Exact): Variante aus dem Exact-Ergebnis – Ergebnisfläche mit allen Anzeigefeldern (Format 1,
        für „Ergebnisse vergleichen“) und daneben das vollständige Exact-Ergebnis (Netz, Felder je Schritt) im Ordner
        <Variante>/aufbau_praezise, das beim Öffnen der Variante als Projekt wieder eingesetzt wird. Rückgabe: Kennung."""
        import time
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QInputDialog
        from src.postprocessing.result_snapshot import ResultStore, project_store_dir, SETUP_FILE
        from src.geometry import grid_frame as GF
        if not self.project_file and ziel_ordner is None:
            if QMessageBox.question(self, "Zwischenspeichern",
                                    "Varianten werden im Projektordner abgelegt.\nProjekt jetzt speichern?") != QMessageBox.Yes:
                return None
            if not self.save_project_files():
                return None
        store = ResultStore(ziel_ordner or project_store_dir(self.project_file))
        if name is None:
            name, ok = QInputDialog.getText(self, "Ergebnis zwischenspeichern", "Name der Variante:",
                                            text=f"Variante {len(store.list()) + 1} (Exact)")
            if not ok or not name.strip():
                return None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.statusBar().showMessage("Variante (Exact) wird gespeichert…")
        QApplication.processEvents()
        t0 = time.time()
        try:
            c_ = self._praezise_daten_anzeige()
            surf = c_["surf"].copy(deep=True)
            surf.points = np.array(c_["base_surf"], copy=True)       # unverformte Lage (Anzeige kann verformt sein)
            for n in [n for n in surf.point_data.keys() if n.startswith("_") or n == "Normals"]:
                del surf.point_data[n]
            R_ = self._grid_R()
            setup = self._collect_project_data(os.path.basename(self.cad_path))
            meta = {"modus": "praezise", "lastfall": int(self._praezise_lf),
                    "schritt": None if self._praezise_schritt is None else int(self._praezise_schritt),
                    "veraltet": bool(self._praezise_stale)}
            if not GF.ist_einheit(R_):
                meta["grid_R"] = R_.tolist()
            vid = store.add(surf, name.strip(), setup=setup, model_file=self.cad_path, extra_meta=meta)
            vdir = os.path.join(store.dir, vid)
            pruef = "veraltet"
            if not self._praezise_stale:
                # Prüfsumme mit der Modellkopie der Variante: geöffnet zeigt cad_path dorthin (sonst stets „veraltet“)
                alt = self.cad_path
                kopie = os.path.join(vdir, "modell" + os.path.splitext(self.cad_path)[1].lower())
                try:
                    self.cad_path = kopie if os.path.isfile(kopie) else alt
                    pruef = self._praezise_pruefsumme()
                finally:
                    self.cad_path = alt
            n = PA.speichern(self.praezise_ergebnis, self._praezise_ordner(os.path.join(vdir, SETUP_FILE)), pruef)
        except Exception as e:                               # noqa: BLE001
            import traceback
            traceback.print_exc()
            QMessageBox.critical(self, "Zwischenspeichern fehlgeschlagen", str(e))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        groesse = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(vdir) for f in fs)
        print(f"Variante '{name.strip()}' (Exact) gespeichert: {surf.n_points} Punkte, Ergebnis {n / 2**20:.1f} MB, "
              f"Ordner {groesse / 2**20:.1f} MB in {time.time() - t0:.1f}s")
        self.statusBar().showMessage(f"Variante '{name.strip()}' (Exact) gespeichert "
                                     f"({store.disk_usage() / 2**20:.1f} MB im Variantenordner)")
        return vid

    def _praezise_ergebnis_nachladen(self, projektdatei):
        """Nach dem Laden eines Projekts: gespeichertes Exact-Ergebnis wieder einsetzen (alte Projekte haben keines).
        Passt es nicht mehr zum Modell (Prüfsumme), erscheint es als veraltet."""
        ordner = self._praezise_ordner(projektdatei)
        if not os.path.isfile(os.path.join(ordner, "ergebnis.json")):
            return False
        try:
            erg, pruef = PA.laden(ordner)
        except Exception as e:                               # noqa: BLE001
            QMessageBox.warning(self, "Laden", f"Das gespeicherte Ergebnis der Exact-Rechnung lässt sich nicht lesen "
                                f"und wird ignoriert:\n{e}")
            return False
        self.praezise_ergebnis = erg
        self._praezise_lf = min(erg.lastfaelle)
        self._praezise_schritt = None
        self._praezise_version += 1
        self._praezise_cache = None
        self._praezise_anz_key = None
        aktuell = self._praezise_pruefsumme()
        # RW1: vor v5.3.95 gespeichert mit vollem CAD-Pfad; UB2: bis v5.3.100 gespeichert mit der Programmversion des Projekts
        # (dann galt jedes Ergebnis nach einem Versionswechsel als veraltet) – diese Altformen gelten weiter
        try:
            with open(projektdatei, encoding="utf-8") as f_:
                ver_datei = json.load(f_).get("programm_version")
        except (OSError, ValueError, AttributeError):
            ver_datei = None
        zulaessig = {aktuell, self._praezise_pruefsumme(mit_pfad=True)}
        if ver_datei:
            zulaessig |= {self._praezise_pruefsumme(version=ver_datei), self._praezise_pruefsumme(mit_pfad=True, version=ver_datei)}
        self._praezise_stale = bool(pruef == "veraltet" or (pruef is not None and aktuell is not None and pruef not in zulaessig))
        if self.modus == "praezise":
            self._praezise_modus_gewechselt("praezise")
        else:
            self.statusBar().showMessage("Projekt geladen – gespeichertes Ergebnis der Exact-Rechnung vorhanden "
                                         "(Modus „Exact“)." + (" Es ist veraltet." if self._praezise_stale else ""))
        return True
