"""
Exact-Modus in der Oberfläche (PR7, Doku 51 § 8, Doku 34 „Exact-Modus in der Oberfläche“).

Ablauf des Nutzers: ein paar schnelle Iterationen im Modus „Rapid“ (Voxel, GPU), dann Wechsel auf „Exact“ und die
richtige Analyse auf einem Tetraedernetz (Gmsh) mit dem Rechenkern CalculiX. Alles, was der Nutzer eingegeben hat
(Randbedingungen, Werkstoffe, Kontakte, Lastfälle, Lastschritte), gilt unverändert; gerechnet wird in einem
Hintergrundfaden, die Oberfläche bleibt bedienbar.

Dieses Modul ruft `src/praezise/` nur über die Schnittstelle aus Doku 51 auf (`auftrag_aus_daten`, `netzsteuerung`,
`rechne`); es enthält keine Rechenlogik. Das Ergebnis (Tet10-Netz mit den Feldern des Programms) wird in der
bestehenden Ergebnisanzeige gezeigt: Ergebnisfläche, Farbskala, Verformung, Schnitt, Min/Max, Pfad, Hover.
"""
import json
import hashlib
import os
import sys
import threading
import types

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QStandardItem
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src import units as UN
from src.fenster.ergebnis import (CONTACT_STATUS_NAME as KONTAKT_STATUS, ROTATION_NAME, SAFETY_NAMES, WAERME_RESULT_NAMES,
                                  CONTACT_RESULT_NAMES, bar_title)
from src.postprocessing import festigkeit_felder as FF
from src.postprocessing import praezise_auswertung as PA
from src.fenster import praezise_flaeche as FLV
from src.ui import praezise_fenster as PF

PRAEZISE_STANDARD = {"feinheit": "Mittel", "aus_voxel": True, "stufe": 3, "fhg_max": 500_000, "grosse_verformung": False,
                     "inkremente": "schrittende", "ein_schritt": False}
PRAEZISE_ZUSATZ = ("netz_erweitert", "threads")     # EX2: optionale Schlüssel, die das Projekt ebenfalls behält
# EX2 (N163/N171): Zahnradpaar S0 (Eingriffsstörung am Zahnkopf) mit dem EX2-Kontaktnetz ohne Referenzlauf F_r 444 N (+46 %)
# mit Hinweis „Kontakt unzuverlässig“, mit Referenz 338 … 355 N (+11 … +17 %); vor EX2 ohne Referenz +232 %, mit −0,07 %
OHNE_REFERENZ_HINWEIS = ("Ohne Referenzlauf gerechnet: Das Netz richtet sich nur nach der Geometrie, nicht nach den Spannungen "
                         "am Kontakt – und der Kontakt ist unten als unzuverlässig gemeldet. Kräfte am Kontakt und Lagerkräfte "
                         "können davon abweichen. Empfehlung: "
                         "„Aus dem Rapid-Ergebnis verfeinern“ einschalten (Referenzlauf) und neu rechnen.")   # UB3 (N191): ohne Prozentzahlen
# KR4b: Referenzlauf abgebrochen, der Anwender hat „Ohne Referenz rechnen“ gewählt – steht am Ergebnis an erster Stelle
REFERENZ_ABGEBROCHEN_HINWEIS = ("Ohne Referenz gerechnet, weil der Referenzlauf (Rapid) abgebrochen ist: Das Netz richtet sich "
                                "nur nach der Geometrie; Kräfte am Kontakt können deutlich abweichen. Grund des Abbruchs: ")

# Größen, die nur die Exact-Rechnung liefert (Plastizität, Doku 51 § 7.3); erscheinen in der Ergebnisliste, wenn vorhanden
PRAEZISE_EXTRA = ["Dehnung plastisch äquivalent (%)", "Auslastung plastische Dehnung (%)",
                  "Dehnung plastisch XX (%)", "Dehnung plastisch YY (%)", "Dehnung plastisch ZZ (%)",
                  "Dehnung plastisch XY (%)", "Dehnung plastisch YZ (%)", "Dehnung plastisch XZ (%)",
                  "Kontaktdruck (MPa)", "Kontakt-Reibspannung (MPa)", "Kontaktspalt (mm)", "Kontakt-Schlupf (mm)",
                  KONTAKT_STATUS, *WAERME_RESULT_NAMES]
# Größen, die das Programm aus den Feldern ableitet (wie im Rapid-Modus; UA3, Doku 51 § 11.10)
PRAEZISE_ABGELEITET = [ROTATION_NAME, *SAFETY_NAMES, "Spannungsunsicherheit (MPa)", "Spannungsunsicherheit (%)"]
# EX4 (N169): Kontaktgrößen nur des Rapid-Modus (in Exact aus der Liste nehmen)
RAPID_NUR = [n for n in CONTACT_RESULT_NAMES if n not in PRAEZISE_EXTRA and n not in PRAEZISE_ABGELEITET]
STATUS_ANZEIGE = "Kontaktstatus (0 offen, 1 haftet, 2 gleitet, 3 geschlossen)"      # Name in frd_lesen.ANZEIGE
# XS1 (N97): Größen, die nie negativ sind (Anfang des Anzeigenamens, auch in anderen Einheiten) – an der Ergebnisfläche ≥ 0
NIE_NEGATIV = ("Spannung Von-Mises (", "Dehnung Von-Mises (", "Dehnung plastisch äquivalent (", "Kontaktdruck (",
               "Kontakt-Reibspannung (", "Kontakt-Schlupf (")
# EX6 (N198): Kontaktgrößen an der Fläche höchstens so groß wie die Knotenwerte, aus denen ein Punkt gebildet ist
KONTAKT_BEGRENZT = ("Kontaktdruck (", "Kontakt-Reibspannung (", "Kontakt-Schlupf (")
# KP1 (N113): Größen, die auch am starren Körper gerechnet sind (alle übrigen dort grau, `_praezise_starr_grau`)
STARR_BEHALTEN = ("Verschiebung", "Temperatur", "Wärme", "_part", "vtk")
INSTALL_GMSH = ("Gmsh (Python-Paket „gmsh“) ist nicht installiert. Installation: In der Eingabeaufforderung im Programmordner\n"
                "  venv\\Scripts\\python.exe -m pip install gmsh\n"
                "ausführen (Lizenz: GPL-2.0 mit Ausnahme, läuft als eigener Prozess). Die Rapid-Rechnung bleibt ohne Gmsh nutzbar.")


class _Signale(QObject):
    fortschritt = Signal(object)
    fertig = Signal(object)
    gescheitert = Signal(object)


class _Lauf(QThread):
    """Hintergrundfaden einer Exact-Rechnung: ruft `funktion(rueck, abbruch)` auf und meldet über Signale."""

    def __init__(self, funktion, abbruch, parent=None):
        super().__init__(parent)
        self.sig = _Signale()
        self._funktion = funktion
        self._abbruch = abbruch

    def _rueck(self, f):
        if isinstance(f, str):                                   # Text der Netzsteuerung (Größenfeld)
            from src.praezise.ccx_lauf import Fortschritt
            f = Fortschritt(phase="vernetzen" if f.startswith("Vorhandenes Netz") else "feld", text=f)
        self.sig.fortschritt.emit(f)

    def run(self):
        try:
            erg = self._funktion(self._rueck, self._abbruch.is_set)
        except BaseException as e:                               # noqa: BLE001 – wird im Hauptfaden gemeldet
            import traceback
            e._traceback_text = traceback.format_exc()
            self.sig.gescheitert.emit(e)
        else:
            self.sig.fertig.emit(erg)
        finally:
            # UA7 (U01): Auftrag, Formen und Voxeldaten des Rapid-Ergebnisses hängen an der Arbeitsfunktion – freigeben
            self._funktion = None


class _ZwischenLauf(QThread):
    """Liest den Zwischenstand eines fertigen Lastschritts im Hintergrund (Dauer 0,2–1,5 s, Doku 51 § 7.7)."""
    fertig = Signal(object)

    def __init__(self, lesen, parent=None):
        super().__init__(parent)
        self._lesen = lesen

    def run(self):
        try:
            self.fertig.emit(self._lesen())
        except BaseException:                                   # noqa: BLE001 – Zwischenstand ist nur Zusatz
            self.fertig.emit(None)


class _SchnellErgebnis:
    """Hülle um das Ergebnis im Hauptfenster in der Form, die `netzsteuerung.voxel_aus_ergebnis` erwartet."""

    def __init__(self, w):
        self._p = types.SimpleNamespace(_w=w)
        self.daten = w.computed_results
        self._vox = w.actors["voxel"][0].mapper.GetInput()
        self._R = np.asarray(w._grid_R(), dtype=float)


def werkzeuge_fehlen():
    """Liste der fehlenden Programme (Texte mit Installationshinweis); leer = Rechenkern und Vernetzer vorhanden."""
    fehlt = []
    from src.praezise import ccx_lauf as C
    try:
        C.finde_ccx()
    except C.RechenkernFehlt as e:
        fehlt.append(str(e))
    import importlib.util
    if importlib.util.find_spec("gmsh") is None:
        fehlt.append("Vernetzer Gmsh nicht gefunden\nUrsache/Abhilfe: " + INSTALL_GMSH)
    return fehlt


def vorabpruefung(auftrag):
    """Was im Exact-Modus (noch) nicht übersetzbar ist: Liste von Texten (leer = alles übersetzbar)."""
    from src.praezise.auftrag import KONTAKT_UEBERSETZUNG, UEBERSETZT
    offen = []
    for name, s, p, g in auftrag.uebersetzbarkeit():
        if s != UEBERSETZT:
            offen.append(f"„{name}“: " + (f"folgt mit {p}" if s != "nicht_moeglich" else "nicht möglich") + f" – {g}")
    for k in auftrag.kontakte:
        if KONTAKT_UEBERSETZUNG.get(k.art, ("",))[0] != UEBERSETZT:
            offen.append(f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1} ({k.art}): folgt mit PR6 "
                         f"(Rapid-Modus rechnet ihn)")
    return offen


class PraeziseMixin:
    """Moduswechsel Rapid | Exact, Einstellungen, Netzvorschau, Rechnen im Hintergrund, Ergebnisanzeige."""

    # ------------------------------------------------------------------ Zustand
    def _praezise_init(self):
        self.praezise_einst = dict(PRAEZISE_STANDARD)
        self.praezise_ergebnis = None            # PraeziseErgebnis der letzten Exact-Rechnung
        self._praezise_lf = None                 # angezeigter Lastfall
        self._praezise_schritt = None            # angezeigter Lastschritt (PR8; None = letzter)
        self._praezise_version = 0
        self._praezise_stale = False
        self._praezise_laeuft = False
        self._praezise_cache = None
        self._praezise_anz_key = None
        self._praezise_fenster = None            # Fortschrittsfeld im Hauptfenster (PraeziseFortschritt)
        self._praezise_thread = None
        self._praezise_netz = None               # Vorschau: (Oberfläche, Größenfeld, Rahmen R)
        self._praezise_netz_art = None           # was im Reiter Netz zu sehen ist: "netz" | "feld" | None (normales Modell)
        self._praezise_netz_fertig = None        # (Netz, netz_info, Prüfsumme) der Vernetzung, wird beim Rechnen wiederverwendet
        self._zwischen_schluessel = None         # (Lastfall, Durchlauf, Schritt) des angezeigten Zwischenstands
        self._zwischen_thread = None
        self._combo_basis = None

    def _praezise_projekt(self):
        """Einstellungen für die Projektdatei (Schlüssel „praezise“; `auftrag_aus_projekt` liest grosse_verformung)."""
        return dict(self.praezise_einst)

    def _praezise_laden(self, daten):
        self.praezise_einst = dict(PRAEZISE_STANDARD)
        for k, v in (daten or {}).items():
            # EX2 (KR4 Nr. 17): „Erweiterte Einstellungen“ (netz_erweitert, z. B. Kontakt-Netzgröße von Hand) und threads
            # stehen nicht in PRAEZISE_STANDARD und gingen beim Laden verloren – das Netz rechnete dann ohne sie
            if k in PRAEZISE_STANDARD or k in PRAEZISE_ZUSATZ:
                self.praezise_einst[k] = v
        self._praezise_ergebnis_verwerfen()

    def _praezise_anzeige_aktiv(self):
        return (getattr(self, "modus", "schnell") == "praezise" and getattr(self, "praezise_ergebnis", None) is not None)

    # ------------------------------------------------------------------ Moduswechsel
    def _modus_knopf(self, modus):
        """Klick auf „Rapid“ / „Exact“ in der Kopfzeile: umschalten; „Exact“ springt direkt in den Reiter „Netz & Modus“
        (UA1, U04), solange es noch kein Exact-Ergebnis gibt."""
        self.set_modus(modus)
        if modus == "praezise" and self.praezise_ergebnis is None and self._reiter != 3:
            self.set_reiter(3)

    def _praezise_modus_gewechselt(self, modus):
        """Von `set_modus` gerufen: Anzeige, Ergebnisliste und Hinweisband folgen dem Modus."""
        if not hasattr(self, "result_combo"):
            return
        self._titel_aktualisieren()                 # UI1: Projektname + Modus
        self._praezise_voxel_ausblenden(modus == "praezise")
        if modus == "praezise":
            fehlt = werkzeuge_fehlen()
            if fehlt:
                self._praezise_hinweis("Exact: Rechenkern fehlt", fehlt[0], "\n\n".join(fehlt[1:]) or None)
            self._results_entfernen_fuer_wechsel()
            if self.praezise_ergebnis is not None:
                self._praezise_auswahl_fuellen()
                self._praezise_combo_sync(True)
                self.update_results_visualization()
                self._praezise_zeige_reaktionen()
                self._praezise_baum()
            else:
                self._praezise_combo_sync(False)
                if self.computed_results is not None:
                    self.statusBar().showMessage("Modus Exact: noch keine Exact-Rechnung – Rechnen (F5) startet sie.")
            self._praezise_band()
        else:
            if not getattr(self, "_praezise_laeuft", False):          # EA1 (N94): „Fertig – … Freiheitsgrade“ und Netzhinweis
                self._praezise_panel_weg()                            # des Exact-Laufs gehören nicht unter ein Rapid-Ergebnis
            self._results_entfernen_fuer_wechsel()
            self._praezise_baum_leeren()
            self._praezise_auswahl_zuruecksetzen()
            self._praezise_combo_sync(False)
            self._praezise_anz_key = None
            self._geom_key = None
            if getattr(self, "computed_displacements", None) is not None and self.actors.get("voxel"):
                self.update_results_visualization()
                self._show_support_reactions()             # PR8: Baumzeilen des Rapid-Ergebnisses wieder herstellen
                self._show_contact_summary()
                self._show_strength_summary()              # UA3: Festigkeit des Rapid-Ergebnisses (Zeilen von Exact weg)
            self._praezise_band()
        self._update_yield_lamp() if hasattr(self, "_update_yield_lamp") and modus == "schnell" else None
        self._praezise_lampe()
        self._praezise_netz_knoepfe()
        self._praezise_statusleiste()

    # ------------------------------------------------------------------ Voxel-Reste im Modus Exact (UA1, U10/U14/U40/U50/U56)
    def _praezise_voxel_ausblenden(self, an):
        """Modus Exact: nichts vom Voxelmodus bleibt sichtbar. Der GPU-Zwischenspeicher der Rapid-Rechnung (Multigrid) wird
        freigegeben; die Voxeldaten selbst bleiben für „Verfeinern aus Rapid-Ergebnis“ und den Rückweg in den Modus
        Rapid erhalten. Submodelle und Voxelzeilen der Bäume, Voxelangaben der Statusleiste verschwinden."""
        if an:
            if hasattr(self, "_solve_cache_leeren"):
                self._solve_cache_leeren("Modus Exact")
            if (not getattr(self, "_praezise_voxel_aus", False) and hasattr(self, "_submodell_alle_zeigen")
                    and hasattr(self, "_submodell_sichtbar")):
                self._submodell_war_sichtbar = bool(self._submodell_sichtbar())
                self._submodell_alle_zeigen(False)
        elif getattr(self, "_praezise_voxel_aus", False) and getattr(self, "_submodell_war_sichtbar", False) \
                and hasattr(self, "_submodell_alle_zeigen"):
            self._submodell_alle_zeigen(True)
        self._praezise_voxel_aus = bool(an)
        # UA8/U131: Rapid-Feinheit im Modus Exact ausblenden. UB1 (N102): das entscheidet allein das Band je Reiter und Modus
        # (`Ribbon.show_for_tab`); ein eigenes `setVisible(not an)` blendete die Netzleiste beim Wechsel Exact → Rapid in jedem
        # Reiter ein (Ergebnisse: Netzleiste neben der Ergebnisleiste, Lasten & Lager: Netzfelder neben den Lastfällen).
        if hasattr(self, "ribbon") and hasattr(self, "_reiter"):
            self.ribbon.show_for_tab(self._reiter, "praezise" if an else "schnell")
        self._praezise_voxel_zeilen(an)
        self._steps_key = None

    def _praezise_voxel_zeilen(self, verbergen):
        """Zeilen „Voxelnetz“, „Ressourcen der Rechnung“ (Ergebnisbaum), „Voxelnetz“ (Modellbaum) und Submodelle im Modus
        Exact verbergen (die Daten bleiben)."""
        from PySide6.QtCore import QModelIndex
        for modell, baum in ((getattr(self, "eval_model", None), getattr(self, "eval_tree", None)),
                             (getattr(self, "setup_model", None), getattr(self, "setup_tree", None))):
            if modell is None or baum is None:
                continue
            for row in range(modell.rowCount()):
                it = modell.item(row, 0)
                d = str(it.data() or "") if it is not None else ""
                if d in ("voxel", "resources") or d.startswith("submodell_"):
                    baum.setRowHidden(row, QModelIndex(), bool(verbergen))

    def _praezise_statusleiste(self):
        """Statusleiste im Modus Exact ohne Voxelangaben und ohne die Rechnung der Rapid-Rechnung; im Modus Rapid
        wie bisher."""
        if self.modus == "praezise":
            if not getattr(self, "_praezise_status_aktiv", False):         # Texte der Rapid-Rechnung für den Rückweg merken
                self._schnell_solve_text, self._schnell_gpu_text = self.sb_solve.text(), self.sb_gpu.text()
                self._praezise_status_aktiv = True
            pe = self.praezise_ergebnis
            nf = self._praezise_netz_fertig
            if pe is not None:
                self.sb_voxels.setText(f"  Netz: {len(pe.netz.tets):,} Elemente (Exact)  ".replace(",", " "))
            elif nf is not None:
                self.sb_voxels.setText(f"  Netz: {len(nf.netz.tets):,} Elemente (Exact)  ".replace(",", " "))
            else:
                self.sb_voxels.setText("")
            self.sb_voxels.setVisible(bool(self.sb_voxels.text()))
            text = getattr(self, "_praezise_rechenzeit_text", "") if pe is not None else ""
            self.sb_solve.setText(text)
            self.sb_solve.setVisible(bool(text))
            self.sb_gpu.hide()
        else:
            self._steps_key = None                        # _update_steps schreibt die Voxelangabe neu
            if getattr(self, "_praezise_status_aktiv", False):
                self._praezise_status_aktiv = False
                self.sb_solve.setText(getattr(self, "_schnell_solve_text", ""))
                self.sb_gpu.setText(getattr(self, "_schnell_gpu_text", ""))
            self.sb_solve.setVisible(bool(self.sb_solve.text().strip()))
            self.sb_gpu.setVisible(bool(self.sb_gpu.text().strip()))

    def _results_entfernen_fuer_wechsel(self):
        """Ergebnisfläche, Schnittfläche und Markierungen des anderen Modus wegnehmen (die Daten bleiben)."""
        if getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)
        for key in ("results", "minmax", "principal", "path", "pfade"):
            for act in self.actors.pop(key, []):
                self.plotter.remove_actor(act)
        self._remove_lod_actor()
        self._remove_section_cap()
        self.result_surface = None
        self._path_points = []
        self._path_line = None
        self.clear_measurements()
        self._clear_result_warnings()
        self.plotter.render()

    def _praezise_band(self):
        """Hinweisband „Ergebnis veraltet“ für das Ergebnis des gewählten Modus."""
        band = getattr(self, "stale_band", None)
        if band is None:
            return
        if not hasattr(self, "_stale_band_text"):
            self._stale_band_text = band.text()
        if self.modus == "praezise":
            ergebnis_alt = self.praezise_ergebnis is not None and self._praezise_stale
            netz_alt = bool(getattr(self, "_praezise_netz_veraltet", False))
            if ergebnis_alt or netz_alt:
                # UA8: auch ein veraltetes Netz (Einstellungen nach dem Vernetzen geändert) bekommt das gelbe Band
                band.setText(self._stale_band_text if ergebnis_alt else
                             "⚠ Netz veraltet – die Netzeinstellungen wurden nach dem Vernetzen geändert: neu vernetzen "
                             "(und danach neu rechnen).")
                band.show()
            else:
                band.hide()
        elif getattr(self, "_results_stale", False) and self.computed_results is not None:
            band.show()
        else:
            band.hide()
        if hasattr(self, "praezise_verfeinern_btn"):             # UA8 Punkt 2: Knopf folgt dem Rapid-Zustand
            self._praezise_knoepfe()
        sb = getattr(self, "snapshot_btn", None)                 # OP2: „Variante speichern“ auch für das Exact-Ergebnis
        if sb is not None:
            if not hasattr(self, "_snapshot_tip"):
                self._snapshot_tip = sb.toolTip()
            if self.modus == "praezise":
                da = getattr(self, "praezise_ergebnis", None) is not None
                sb.setEnabled(da)
                sb.setToolTip("Exact-Ergebnis mit Modell und Aufbau als Variante speichern (erscheint in „Ergebnisse "
                              "vergleichen“, lässt sich dort als Projekt mit Exact-Ergebnis öffnen)." if da else
                              "Variante speichern: zuerst im Modus Exact rechnen.")
            else:
                sb.setToolTip(self._snapshot_tip)
                sb.setEnabled(getattr(self, "computed_results", None) is not None)

    def _praezise_lampe(self):
        """Streckgrenzen-Ampel: im Modus Exact aus dem Tet10-Ergebnis, sonst wie bisher."""
        lamp = getattr(self, "yield_lamp", None)
        if lamp is None:
            return
        if self.modus == "praezise":
            lamp.hide()
            if self.praezise_ergebnis is not None:
                self._praezise_ampel(lamp)

    def _praezise_ampel(self, lamp):
        """Größte Von-Mises-Spannung je Bauteil gegen Re (wie die Ampel des Rapid-Modus, Doku 34)."""
        from src.materials import festigkeit as werkstoff_festigkeit
        pe = self.praezise_ergebnis
        if "nodal_stress_vm" not in self._praezise_felder():           # TM2: reine Wärmerechnung – keine Spannung, keine Ampel
            return
        vm = np.asarray(self._praezise_felder()["nodal_stress_vm"], float)
        teil = np.zeros(len(vm), dtype=np.int64)
        for t in np.unique(pe.netz.tet_teil):
            teil[np.unique(pe.netz.tets[pe.netz.tet_teil == t])] = int(t)
        worst, any_re = None, False
        names = self._part_names() or ["Modell"]
        for pi in np.unique(teil):
            re, brittle, kennwert = werkstoff_festigkeit(self._ergebnis_werkstoff(int(pi)))   # MS2
            if re is None or brittle:
                continue
            any_re = True
            v = vm[teil == pi]
            v = v[np.isfinite(v)]
            if not len(v):
                continue
            ratio = float(v.max()) / float(re)
            if worst is None or ratio > worst[0]:
                worst = (ratio, float(v.max()), float(re), names[int(pi)] if int(pi) < len(names) else f"Bauteil {pi + 1}")
        us = UN.einheit("S")
        if not any_re or worst is None:
            return
        gelb = FF.ampel(1.0 / max(worst[0], 1e-12)) == "gelb"
        if worst[0] > 1.0:
            lamp.setText(f"<span style='color:#e53935'>●</span> <b>Streckgrenze überschritten</b> – {worst[3]}: "
                         f"σ_vM {UN.anzeige(worst[1], 'S'):.4g} {us} &gt; Re {UN.anzeige(worst[2], 'S'):.4g} {us} "
                         f"(Exact: bei plastischem Werkstoff ist das Ergebnis dennoch gültig).")
        else:
            lamp.setText(f"<span style='color:{'#f9a825' if gelb else '#43a047'}'>●</span> Streckgrenze eingehalten"
                         + (", aber geringe Reserve (Sicherheit unter 1,5)" if gelb else "")
                         + f" – größte Auslastung {100 * worst[0]:.0f} % ({worst[3]}: σ_vM {UN.anzeige(worst[1], 'S'):.4g} "
                         f"von Re {UN.anzeige(worst[2], 'S'):.4g} {us}) · Exact")
        lamp.show()

    def _praezise_combo_sync(self, an):
        """Ergebnisliste dem Modus anpassen: Exact bietet die Plastizitäts-/Kontaktgrößen des Ergebnisses an und nicht
        Verdrehung/Sicherheit (nur im Rapid-Modus); Rapid stellt die Liste wieder her."""
        c = self.result_combo
        c.blockSignals(True)
        cur = c.currentText()
        have = set()
        if an and self.praezise_ergebnis is not None:
            from src.praezise.frd_lesen import ANZEIGE
            pf = self._praezise_felder()
            have = {name for k, name in ANZEIGE.items() if k in pf and name in PRAEZISE_EXTRA}
            if "nodal_contact_status" in pf:
                have.add(KONTAKT_STATUS)                  # Name und Farben wie im Rapid-Modus (Zuordnung 3 → 1 in der Anzeige)
        neu_t = False
        for name in PRAEZISE_EXTRA:
            i = c.findText(name)
            if name in have and i < 0:
                c.addItem(name)
                neu_t |= name == "Temperatur (°C)"
            elif name not in have and i >= 0:
                c.removeItem(i)
        if an and self.praezise_ergebnis is not None:
            have |= self._praezise_abgeleitete_namen()           # UA3: Verdrehung, Festigkeit, Unsicherheit wie im Rapid-Modus
        for name in PRAEZISE_ABGELEITET:
            i = c.findText(name)
            if name in have and i < 0:
                c.addItem(name)
            elif name not in have and i >= 0:
                c.removeItem(i)
        if an:
            # EX4 (N169): nur der Rapid-Modus hat „Kontaktdruck roh“ – blieb der Eintrag in Exact stehen, wurde er erster der
            # Gruppe „Kontakt“, die Gruppe wählte ihn, Exact hat das Feld nicht und sprang auf Von-Mises (Schnapphaken nach
            # einer Rapid-Rechnung). Rapid stellt die Liste beim Zurückschalten wieder her (_sync_result_combo).
            for name in RAPID_NUR:
                i = c.findText(name)
                if i >= 0:
                    c.removeItem(i)
        if not an:
            if c.findText(ROTATION_NAME) < 0:
                c.insertItem(4, ROTATION_NAME)
            self._sync_result_combo()
        nur_waerme = bool(an and self.praezise_ergebnis is not None and self._praezise_felder().get("nur_waerme"))
        if (nur_waerme or neu_t) and cur not in WAERME_RESULT_NAMES:   # TM2: reine Wärmerechnung → Temperatur zeigen
            c.setCurrentText("Temperatur (°C)")                     # WG1: ebenso beim ersten Ergebnis mit Temperatur
        elif c.findText(cur) >= 0:
            c.setCurrentText(cur)
        elif c.findText("Spannung Von-Mises (MPa)") >= 0:
            c.setCurrentText("Spannung Von-Mises (MPa)")
        c.setEnabled(bool(an and self.praezise_ergebnis is not None) or (not an and self.computed_results is not None))
        c.blockSignals(False)
        self._rebuild_result_selectors()

    # ------------------------------------------------------------------ Meldungen an den Nutzer
    def _praezise_hinweis(self, titel, text, details=None, kritisch=False):
        """Meldung mit Titel; Einzelheiten (Ursache, Abhilfe, Ablaufprotokoll) im selben Text darunter."""
        voll = self._namen_lesbar(text + (("\n\n" + details) if details else ""))     # N58: Namen aus dem Modellbaum
        (QMessageBox.critical if kritisch else QMessageBox.warning)(self, titel, voll)

    # ------------------------------------------------------------------ Auftrag
    def _praezise_daten(self):
        daten = self._collect_project_data(os.path.abspath(self.cad_path))
        daten["praezise"] = {"grosse_verformung": bool(self.praezise_einst.get("grosse_verformung")),
                             "ein_schritt": bool(self.praezise_einst.get("ein_schritt"))}
        return daten

    def _praezise_auftrag(self):
        """(Auftrag, Bauteilformen) aus dem aktuellen Projektzustand; wirft bei unlesbarer CAD-Datei."""
        from src.praezise.geometrie import auftrag_aus_daten
        daten = self._praezise_daten()
        ordner = os.path.dirname(self.project_file or self.cad_path)
        name = os.path.splitext(os.path.basename(self.project_file or self.cad_path))[0]
        return auftrag_aus_daten(daten, ordner, name=name, quelle=self.project_file or "")

    def _praezise_nichtlinear(self):
        """Grobe Einschätzung (für den Voranschlag): nichtlineare Werkstoffe, große Verformungen, Kontakt, mehrere Schritte."""
        from src.materials import verhalten
        mats = [self.material] + list(self.part_materials.values())
        return bool(self.praezise_einst.get("grosse_verformung") or any(verhalten(m) != "linear" for m in mats)
                    or self.schrittzahl_modell() > 1
                    or any(c.get("type") not in (None, "bonded", "thermal") for c in self.contacts))   # TM3: nur Wärme

    def _praezise_nl_text(self):
        gruende = []
        from src.materials import verhalten
        mats = [self.material] + list(self.part_materials.values())
        if any(verhalten(m) == "elastisch_plastisch" for m in mats):
            gruende.append("plastischer Werkstoff")
        if any(verhalten(m) == "hyperelastisch" for m in mats):
            gruende.append("hyperelastischer Werkstoff")
        if self.schrittzahl_modell() > 1:
            gruende.append(f"{self.schrittzahl_modell()} Lastschritte")
        if any(c.get("type") not in (None, "bonded", "thermal") for c in self.contacts):
            gruende.append("Kontakt mit Abheben/Reibung")
        if self.praezise_einst.get("grosse_verformung"):
            gruende.append("große Verformungen")
        return ("Nichtlinear gerechnet (automatisch): " + ", ".join(gruende) + ". Newton-Iteration mit Lastschritten.") if gruende \
            else "Linear gerechnet – es gibt keinen nichtlinearen Werkstoff, Kontakt oder Lastschritt."

    def _praezise_diagonale(self):
        if not self.cad_parts:
            return 0.0
        b = np.array([p["mesh"].bounds for p in self.cad_parts], dtype=float).reshape(-1, 3, 2)
        return float(np.linalg.norm(b[:, :, 1].max(axis=0) - b[:, :, 0].min(axis=0)))

    def _praezise_groessen(self, werte=None):
        """(h_max, fhg_max) aus den Einstellungen."""
        w = werte or self.praezise_einst
        return self._praezise_diagonale() / PF.FEINHEIT.get(w.get("feinheit", "Mittel"), 20.0), int(w.get("fhg_max", 500_000))

    def _praezise_gleichmaessig(self, h):
        """Freiheitsgrade eines gleichmäßigen Netzes der Größe h (FHG ≈ 15,01·V/h³ + 20,86·A/h², Doku 51 § 6); None ohne Volumen."""
        vol = sum(float(getattr(p.get("shape"), "volume", 0.0) or 0.0) for p in self.cad_parts)
        area = sum(float(getattr(p.get("shape"), "area", 0.0) or 0.0) for p in self.cad_parts)
        return None if vol <= 0 or h <= 0 else 15.01 * vol / h ** 3 + 20.86 * area / h ** 2

    # EF1 (N164): Das echte Netz ist an Kontakten, Gewinden und Zähnen viel feiner als die Grundgröße (Spindel Mittel 298 260 statt
    # 22 034 FHG gleichmäßig = ×13,5; Zahnrad Grob 65 229 statt 2 698 = ×24, mit Referenz 79 914 = ×30; Kragbalken Fein ×1,0).
    # Faktor mit mechanischem Kontakt 20, ohne 5 (Fein 1,5); das schon erzeugte Netz derselben Einstellungen gilt exakt.
    FEIN_FAKTOR_KONTAKT = 20.0
    FEIN_FAKTOR_OHNE = 5.0

    def _praezise_teilschritte(self):
        """EF2 (N149): Teilschritte je Lastschritt für die Zeitschätzung (Gleitweg bzw. Antwort der Startfrage), 1 sonst."""
        try:
            return max(int(self.teilschritte_schaetzung()), 1)
        except Exception:                                    # noqa: BLE001
            return 1

    def _praezise_vorab_ccx_s(self):
        """EF2 (N165): Voranschlag der ccx-Zeit dieser Rechnung (Sekunden) oder None; nur mit mechanischem Kontakt (dort läuft
        die Zeit stark auseinander), bei Netzgröße aus dem Netz, das schon erzeugt ist, sonst aus dem Voranschlag."""
        try:
            if not (self._praezise_nichtlinear() and self._praezise_hat_kontakt()):
                return None
            fhg = self._praezise_fhg_schaetzung(self.praezise_einst)
            if not fhg:
                return None
            return PF.zeit_teile(fhg, True, 1.0, True, self._praezise_teilschritte())[1]
        except Exception:                                    # noqa: BLE001
            return None

    def _praezise_hat_kontakt(self):
        """Mechanischer Kontakt mit Abheben/Reibung/ohne Abheben (Verbund und Wärmefuge zählen nicht)."""
        return any(c.get("active", True) and c.get("type") not in (None, "bonded", "thermal") for c in self.contacts)

    def _netz_fhg_schluessel(self, werte):
        modell = hash((str(self.cad_path), round(sum(float(getattr(p.get("shape"), "volume", 0.0) or 0.0) for p in self.cad_parts), 3),
                       repr(self.contacts)))                     # anderes Modell oder Kontakt → gemerktes Netz gilt nicht mehr
        return (str(werte.get("feinheit", "Mittel")), bool(werte.get("aus_voxel")), int(werte.get("stufe", 3)),
                int(werte.get("fhg_max", 500_000)), modell)

    def _praezise_fhg_schaetzung(self, werte=None):
        """Voranschlag der Freiheitsgrade (wie im Einstellungsdialog) oder None. EF1: ein schon erzeugtes Netz mit denselben
        Einstellungen gilt als Messwert; sonst gleichmäßiges Netz × Verfeinerungsfaktor (Kontakt 20, sonst 5), höchstens Obergrenze."""
        w = werte or self.praezise_einst
        bekannt = (getattr(self, "_netz_fhg_bekannt", None) or {}).get(self._netz_fhg_schluessel(w))
        if bekannt:
            return float(bekannt)
        feld = (getattr(self, "_netz_fhg_feld", None) or {}).get(self._netz_fhg_schluessel(w))
        if feld:                                             # EX3: Voranschlag der Netzsteuerung (Größenfeld im Hintergrund)
            return float(feld)
        h, fmax = self._praezise_groessen(w)
        g = self._praezise_gleichmaessig(h)
        if g is None:
            return None
        f = self.FEIN_FAKTOR_KONTAKT if self._praezise_hat_kontakt() else (1.5 if w.get("feinheit") == "Fein" else self.FEIN_FAKTOR_OHNE)
        return min(g * f, fmax)

    def _praezise_inkremente(self):
        """Ausgabe der Zwischenergebnisse: „schrittende“ (Standard, schnell: ein Punkt je Lastschritt) oder „alle“ Inkremente
        (Kraft-Weg-Kurve mit einem Punkt je Inkrement; CalculiX rechnet dann mit feineren Inkrementen 0,1/0,25, an P5 und P6
        gemessen 2,3-fache Rechenzeit, Doku 51 § 11.3)."""
        return "alle" if self.praezise_einst.get("inkremente") == "alle" else "schrittende"

    def _praezise_voranschlag(self, werte):
        """(Text, Warnung) zum Voranschlag aus Geometrie, Feinheit und Obergrenze (vor dem Größenfeld grob; die Netzvorschau
        liefert den genauen Wert)."""
        h, fmax = self._praezise_groessen(werte)
        if h <= 0:
            return "kein Modell geladen", False
        gleich = self._praezise_gleichmaessig(h)
        if gleich is None:
            return "Größe nicht bestimmbar", False
        fhg = self._praezise_fhg_schaetzung(werte)
        nl = bool(werte.get("grosse_verformung")) or self._praezise_nichtlinear()
        try:
            import psutil
            frei = psutil.virtual_memory().available / 1e9
        except Exception:                                    # noqa: BLE001
            frei = None
        kon = self._praezise_hat_kontakt()
        teil = self._praezise_teilschritte()
        text = PF.voranschlag_text(fhg, nl, 1.0, frei, kon, teil)
        t, ram = PF.zeit_ram_text(fhg, nl, 1.0, kon, teil)
        schl = self._netz_fhg_schluessel(werte)
        if (getattr(self, "_netz_fhg_bekannt", None) or {}).get(schl):
            zusatz = ""
        elif (getattr(self, "_netz_fhg_feld", None) or {}).get(schl):
            zusatz = " – Schätzung der Netzsteuerung, genau nach „Netz erzeugen“"
        else:
            zusatz = " – grobe Schätzung, genauer nach „Netz erzeugen“"
            if self._fhg_feld_starten(werte):
                zusatz = " – grobe Schätzung (Netzgröße wird bestimmt …)"
        return text + zusatz, bool(frei is not None and ram * 1.3 > frei)

    # EX3 (EF1-Rest): Voranschlag vor dem Vernetzen aus dem Größenfeld (ohne Rapid-Ergebnis; Kontaktzonen, Gewinde, Zähne
    # zählen mit) im Hintergrund – die Pauschale (gleichmäßiges Netz × 20) lag an der Spindel Grob um Faktor 3 daneben
    def _fhg_feld_starten(self, werte):
        """Startet die Schätzung für diese Einstellungen im Hintergrund (einmal je Schlüssel). True = läuft jetzt."""
        import threading
        schl = self._netz_fhg_schluessel(werte)
        cache = self.__dict__.setdefault("_netz_fhg_feld", {})
        if schl in cache or getattr(self, "_fhg_feld_faden", None) is not None or not self.cad_parts or not self.cad_path:
            return getattr(self, "_fhg_feld_faden", None) is not None
        if os.environ.get("TENSORV_KEIN_FELDVORANSCHLAG") or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return False                                     # Tests: kein Hintergrundfaden beim Prozessende (test_ef1 Absturz)
        # nur aus dem offenen Einstellungsfenster und nie während einer Rechnung (Geometriekern und Voxelisierung im
        # selben Prozess: test_ex2 Z hing 23 min, als die Schätzung neben dem Referenzlauf startete)
        dlg = getattr(self, "_praezise_dialog", None)
        try:
            offen = dlg is not None and dlg.isVisible()
        except RuntimeError:
            offen = False
        if not offen or getattr(self, "_praezise_laeuft", False) or getattr(self, "_solve_running", False) \
                or getattr(self, "is_solving", False):
            return False
        try:
            auftrag, shapes = self._praezise_auftrag()
        except Exception:                                    # noqa: BLE001 – dann bleibt die Pauschale
            cache[schl] = None
            return False
        from src.praezise import netzsteuerung as NS
        alt = self.praezise_einst
        try:
            self.praezise_einst = dict(alt, **werte)
            st = self._praezise_steuerung()
        finally:
            self.praezise_einst = alt
        st["speicher_pruefen"] = False
        auftrag.netz.h_max, auftrag.netz.fhg_max = st["h_max"], st["fhg_max"]
        erg = {}

        def arbeit():
            try:
                feld = NS.groessenfeld(auftrag, shapes, voxel=None, steuerung=NS.steuerung_aus(st))
                roh = float(feld.info.get("fhg_schaetzung") or 0.0)
                erg["fhg"] = min(PF.fhg_aus_feld(roh) if roh > 0 else 0.0, float(st["fhg_max"])) or None   # EF2: kalibriert
            except Exception as e:                           # noqa: BLE001
                erg["fehler"] = str(e)
        faden = threading.Thread(target=arbeit, daemon=True)
        self._fhg_feld_faden = faden
        faden.start()

        def nachsehen():
            if faden.is_alive():
                QTimer.singleShot(300, nachsehen)
                return
            self._fhg_feld_faden = None
            cache[schl] = erg.get("fhg")
            dlg = getattr(self, "_praezise_dialog", None)
            try:
                if dlg is not None and dlg.isVisible():
                    dlg._aktualisieren()
            except RuntimeError:                             # Dialog schon geschlossen
                pass
        QTimer.singleShot(300, nachsehen)
        return True

    # ------------------------------------------------------------------ Einstellungen und Netzvorschau
    def _voxel_daten(self):
        """VoxelDaten aus dem aktuellen Rapid-Ergebnis oder (None, Grund)."""
        if not self.einstellungen_voxel_nutzbar():
            return None, "kein aktuelles Rapid-Ergebnis"
        try:
            from src.praezise import netzsteuerung as NS
            return NS.voxel_aus_ergebnis(_SchnellErgebnis(self)), ""
        except Exception as e:                               # noqa: BLE001
            return None, f"Rapid-Ergebnis nicht nutzbar ({e})"

    def einstellungen_voxel_nutzbar(self):
        return (getattr(self, "computed_results", None) is not None and bool(self.actors.get("voxel"))
                and not getattr(self, "_results_stale", False) and "nodal_stress_vm" in (self.computed_results or {}))

    def on_praezise_einstellungen(self, erweitert=False):
        """Dialog Grundfeinheit, Verfeinern aus dem Rapid-Ergebnis, Genauigkeit, Obergrenze, große Verformungen.
        `erweitert`: öffnet zusätzlich gleich den Dialog „Erweiterte Einstellungen“ (eigener Knopf im Band, UX1)."""
        if not self.cad_parts:
            QMessageBox.information(self, "Exact", "Zuerst ein Modell importieren.")
            return None
        dlg = PF.PraeziseEinstellungen(self, self.praezise_einst, self.einstellungen_voxel_nutzbar(),
                                       self._praezise_nl_text(), self._praezise_voranschlag)
        self._praezise_dialog = dlg
        if hasattr(dlg, "referenz_fragen"):                     # EX2: Programmeinstellung „Referenzlauf fragen“
            dlg.referenz_fragen.setChecked(self.referenz_fragen_an())
        # U115 (UA8): ohne Modus – das 3D-Bild bleibt anklickbar, Flächenwahl läuft live in den offenen Dialog
        dlg.setModal(False)
        dlg.accepted.connect(lambda: self._praezise_einst_uebernehmen(dlg))
        dlg.show()
        if erweitert:
            QTimer.singleShot(0, dlg._erweitert_oeffnen)
        return dlg

    def _praezise_einst_uebernehmen(self, dlg):
        """Werte des Dialogs „Exact-Einstellungen“ übernehmen (bei OK)."""
        neu = dlg.werte()
        if hasattr(dlg, "referenz_fragen"):
            self.referenz_fragen_setzen(dlg.referenz_fragen.isChecked())
            if dlg.referenz_fragen.isChecked():
                self._referenz_nein = False
        if neu != self.praezise_einst:
            self.praezise_einst = neu
            self._mark_modified("Einstellungen Exact geändert")
            if self._praezise_netz is not None or self.praezise_ergebnis is not None:     # UX1: Hinweis wie bei veraltetem Ergebnis
                self._praezise_einst_veraltet("Netzeinstellungen Exact geändert")
                # UA8: statt Meldungsfenster das gelbe Band im Bild (Netz bzw. Ergebnis veraltet) + Statuszeile
                self.statusBar().showMessage("Netzeinstellungen geändert – Netz und Ergebnis sind veraltet: neu vernetzen und rechnen.")
        self._praezise_knoepfe()

    def _netz_auswahl_live(self):
        """U115: die Flächen im 3D-Bild während des offenen Dialogs „Erweiterte Einstellungen“ nachführen."""
        d = getattr(self, "_netz_dialog_offen", None)
        if d is not None and d.isVisible():
            d.auswahl_aktualisieren([(f["hash"], f["hash"]) for f in self.selected_faces if f.get("hash")])

    def _praezise_einst_veraltet(self, reason):
        """E1 (Doku 57 § 2.2): Exact-Netzeinstellungen machen nur das Exact-Ergebnis und das Netz veraltet.
        Das Rapid-Ergebnis bleibt gültig, sonst sperrt „Verfeinern aus Rapid“ und der Genauigkeitsregler."""
        self._mark_modified(reason)
        if getattr(self, "praezise_ergebnis", None) is not None:
            self._praezise_stale = True
        if getattr(self, "_praezise_netz", None) is not None or getattr(self, "_praezise_netz_fertig", None) is not None:
            self._praezise_netz_veraltet = True              # UA8: gelbes Band „Netz veraltet“ bis zum nächsten Vernetzen
        self._praezise_band()

    def _verfeinern_grund(self):
        """UA8 Punkt 2: Warum „Verfeinern aus Rapid“ gerade nicht geht (leer = geht)."""
        if self.einstellungen_voxel_nutzbar():
            return ""
        if getattr(self, "computed_results", None) is not None and getattr(self, "_results_stale", False):
            return "Das Rapid-Ergebnis ist veraltet – im Modus Rapid neu rechnen, dann gilt wieder „Verfeinern aus Rapid“."
        return "Noch kein Rapid-Ergebnis – erst im Modus Rapid rechnen; dann gilt „Verfeinern aus Rapid“."

    def _praezise_knoepfe(self):
        b = getattr(self, "praezise_verfeinern_btn", None)
        if b is not None:
            b.blockSignals(True)
            b.setChecked(bool(self.praezise_einst.get("aus_voxel")))
            grund = self._verfeinern_grund()
            b.setEnabled(not grund)                               # UA8 Punkt 2: ausgegraut mit Grund
            b.setToolTip("Netz dort fein, wo das Rapid-Ergebnis Spannungsspitzen, starke Verformung oder Kontakt zeigt; "
                         "sonst grob.\n" + (grund or "Umschalter: an = aus dem Rapid-Ergebnis verfeinern."))
            b.blockSignals(False)
        e = getattr(self, "praezise_einst_btn", None)
        if e is not None:
            e.setToolTip("Grundfeinheit, Genauigkeit, Obergrenze, große Verformungen – mit Voranschlag für Zeit und Speicher.\n"
                         f"Jetzt: {self.praezise_einst.get('feinheit')}, Stufe {self.praezise_einst.get('stufe')}, "
                         f"höchstens {self.praezise_einst.get('fhg_max'):,} Freiheitsgrade".replace(",", " "))

    def on_praezise_verfeinern_toggled(self, an):
        """Knopf „Verfeinern aus Rapid-Ergebnis“ im Band (Umschalter)."""
        self.praezise_einst["aus_voxel"] = bool(an)
        # UA8/U134: der Umschalter ändert die Exact-Einstellungen → nur das Exact-Ergebnis wird veraltet
        self._praezise_einst_veraltet("Verfeinern aus Rapid-Ergebnis " + ("an" if an else "aus"))
        if an and not self.einstellungen_voxel_nutzbar():
            self.statusBar().showMessage("Verfeinern aus dem Rapid-Ergebnis: noch kein aktuelles Rapid-Ergebnis – erst im "
                                         "Modus „Rapid“ rechnen; bis dahin folgt die Feinheit der Geometrie.")

    def _praezise_steuerung(self):
        """Netzsteuerung aus Grundfeinheit, Genauigkeit und Obergrenze (UA2: `feinheit_werte`; „Mittel“ = bisher; erweiterte
        Einstellungen aus „netz_erweitert“)."""
        from src.praezise import netzsteuerung as NS
        _, fmax = self._praezise_groessen()
        return NS.feinheit_werte(self.praezise_einst.get("feinheit", "Mittel"), int(self.praezise_einst.get("stufe", 3)),
                                 self._praezise_diagonale(), fhg_max=fmax,
                                 speicher_pruefen=True,                  # NZ1: Obergrenze nach freiem Arbeitsspeicher
                                 **(self.praezise_einst.get("netz_erweitert") or {}))

    def _praezise_vorbereiten(self, titel):
        """Gemeinsame Vorarbeit von Vorschau und Rechnen. Rückgabe (auftrag, shapes, voxel, steuerung) oder None
        (Meldung ist schon gezeigt)."""
        if not self.cad_parts or not self.cad_path:
            QMessageBox.warning(self, "Warnung", "Bitte zuerst ein Modell importieren!")
            return None
        if self._praezise_laeuft:
            self.statusBar().showMessage("Es läuft schon eine Exact-Rechnung – bitte abwarten oder abbrechen.")
            return None
        ext = os.path.splitext(str(self.cad_path))[1].lower()
        fehlt = werkzeuge_fehlen()
        from src.praezise import rechenkern_laden as RL           # LZ3: fehlender Rechenkern → Einrichten anbieten
        if fehlt and RL.fehlt() and RL.anbieten(self, grund="Der Rechenkern CalculiX ist noch nicht eingerichtet."):
            fehlt = werkzeuge_fehlen()
        if fehlt:
            self._praezise_hinweis(titel + ": Rechenkern fehlt", fehlt[0], "\n\n".join(fehlt[1:]) or None, kritisch=True)
            return None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            auftrag, shapes = self._praezise_auftrag()
        except Exception as e:                               # noqa: BLE001
            import traceback
            QApplication.restoreOverrideCursor()
            self._praezise_hinweis(titel, f"Das Modell lässt sich nicht für den Exact-Modus aufbereiten.\n\n{e}\n\n"
                                   + ("Der Exact-Modus braucht eine STEP-Datei (B-Rep-Flächen); ein Netz (STL) kann er "
                                      "nicht vernetzen. Über „Netz-Import“ lassen sich Flächen zu einem STEP-Körper "
                                      "umwandeln." if ext in (".stl", ".obj") else
                                      "Abhilfe: Geometrie prüfen oder die Datei neu importieren."),
                                   traceback.format_exc(), kritisch=True)
            return None
        QApplication.restoreOverrideCursor()
        offen = vorabpruefung(auftrag)
        if offen:
            self._praezise_hinweis(titel + ": nicht übersetzbar",
                                   "Im Exact-Modus ist Folgendes noch nicht möglich – bitte ändern oder im Modus "
                                   "„Rapid“ rechnen:\n\n• " + "\n• ".join(offen), None)
            return None
        fehler = auftrag.pruefen()
        if fehler:
            self._praezise_hinweis(titel, "Das Modell ist für den Exact-Modus widersprüchlich:\n\n• " + "\n• ".join(fehler))
            return None
        from src.praezise import waerme as W
        fehler = W.befunde(auftrag) if W.hat_waerme(auftrag) else []      # TM2: λ fehlt, Temperatur unbestimmt
        if fehler:
            self._praezise_hinweis(titel + ": Wärmerechnung", "Die Temperatur lässt sich so nicht berechnen:\n\n• "
                                   + "\n• ".join(fehler))
            return None
        voxel, grund = (None, "")
        if self._referenz_frage_noetig():                   # EX2 (N163/N171): Referenzlauf übersehen → nachfragen
            antw = self._referenz_frage()
            if antw is None:
                return None
            if antw:
                self.praezise_einst["aus_voxel"] = True
                self._praezise_einst_veraltet("Verfeinern aus Rapid-Ergebnis an (Rückfrage Referenzlauf)")
                self._praezise_knoepfe()
            else:
                self._referenz_nein = True                    # bis zum nächsten Laden nicht erneut fragen
        self._praezise_ref_abbruch = None
        if self.praezise_einst.get("aus_voxel"):
            self._rapid_vorlauf_fuer_netz()
            abbr = self._referenz_abbruch()
            if abbr:                                          # KR4b: Referenzlauf abgebrochen → nicht still ohne Referenz
                if not self._referenz_abbruch_frage(abbr):
                    return None
                self._praezise_ref_abbruch = abbr
                voxel, grund = None, "der Referenzlauf (Rapid) ist abgebrochen"
            else:
                voxel, grund = self._voxel_daten()
        steuerung = self._praezise_steuerung()
        auftrag.netz.h_max = steuerung["h_max"]
        auftrag.netz.fhg_max = steuerung["fhg_max"]
        auftrag.rechnung.threads = self.praezise_einst.get("threads")          # nur Tests/Fachleute; None = alle Kerne
        auftrag.ausgabe.inkremente = self._praezise_inkremente()                 # PR8: Kraft-Weg je Inkrement
        zw = getattr(self, "zwischenschritte_rechnen", None)                       # GW2: Startfrage (None = wie XS1: ja)
        auftrag.ausgabe.stellungen = True if zw is None else bool(zw)
        # GW2 (Anwender): mit Zwischenschritten dieselbe Zahl Teilschritte wie Rapid (5 oder 10), damit die Stellungen
        # beider Modi bei denselben Lastanteilen liegen
        from src.physics.contact import ZWISCHEN_TEILE
        auftrag.ausgabe.zwischen_teile = (int(getattr(self, "zwischenschritte_anzahl", None) or ZWISCHEN_TEILE)
                                          if auftrag.ausgabe.stellungen and zw else None)
        auftrag.vorlauf = self._praezise_vorlauf_daten()                         # PV1: Kontakt-Ereignisse aus Rapid
        self._praezise_voxel_grund = grund
        return auftrag, shapes, voxel, steuerung

    # EX2 (N163/N171): Exact OHNE Rapid-Referenzlauf rechnete das Zahnradpaar S0 mit F_r 1 008 N (+232 %), MIT Referenz 303,1 N
    # (−0,07 %); das Kästchen „Aus dem Rapid-Ergebnis verfeinern“ wird übersehen. Darum beim Vernetzen/Rechnen fragen, wenn es
    # aus ist und kein aktuelles Rapid-Ergebnis vorliegt; „Nicht mehr fragen“ als Programmeinstellung (Exact-Einstellungen).
    REFERENZ_FRAGEN_SCHLUESSEL = "exact/referenzlauf_fragen"

    def referenz_fragen_an(self):
        try:
            v = self._recent_settings().value(self.REFERENZ_FRAGEN_SCHLUESSEL, True)
        except Exception:                                    # noqa: BLE001
            return True
        return str(v).strip().lower() not in ("false", "0", "nein")

    def referenz_fragen_setzen(self, an):
        try:
            self._recent_settings().setValue(self.REFERENZ_FRAGEN_SCHLUESSEL, bool(an))
        except Exception:                                    # noqa: BLE001
            pass

    def _referenz_frage_noetig(self):
        return (not self.praezise_einst.get("aus_voxel") and not self.einstellungen_voxel_nutzbar()
                and not getattr(self, "_referenz_nein", False) and self.referenz_fragen_an()
                and bool(self._mechanik_bcs() or self.gravity_checkbox.isChecked())
                and not getattr(self, "_rapid_vorlauf_laeuft", False))

    def _referenz_dauer_text(self):
        """Geschätzte Dauer des Rapid-Laufs aus der Voxelzahl der eingestellten Auflösung (wie die Modellprüfung)."""
        try:
            from src.ui import resources as R
            vol, ausdehnung = self._cad_volume_and_extent()
            n = R.count_for_resolution(int(self.res_spinbox.value()), vol, ausdehnung)
            t = R.zeit_schaetzen(n, len(self._load_case_numbers()), [c.get("type") for c in self.contacts],
                                 self._gpu_name())["t"]
            return f"etwa {R.fmt_time(t)}"
        except Exception:                                    # noqa: BLE001
            return "einige Sekunden bis Minuten"

    def _referenz_frage(self):
        """True = erst Rapid (Referenzlauf), False = ohne Referenz vernetzen, None = Abbrechen. Ohne Bildschirm (Tests) keine
        Rückfrage, außer der Test setzt `_referenz_frage_antwort` („ja“/„nein“/„abbrechen“)."""
        test = getattr(self, "_referenz_frage_antwort", None)
        if test is not None:
            return {"ja": True, "nein": False}.get(str(test), None)
        if QApplication.platformName() == "offscreen":
            return False
        from PySide6.QtWidgets import QCheckBox
        kontakt = any(c.get("type") not in (None, "bonded", "thermal") for c in (self.contacts or []))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Exact: Referenzlauf (Rapid) zuerst rechnen?")
        box.setText("Referenzlauf (Rapid) zuerst rechnen?")
        box.setInformativeText(
            "Mit Referenzlauf richtet sich das Exact-Netz an den Spannungen und Kontaktstellen des Rapid-Ergebnisses aus – "
            "das ist genauer, vor allem bei Kontakt"      # UB3 (N191): ohne Prozentzahlen
            + f". Der Referenzlauf dauert {self._referenz_dauer_text()}.\n\n„Nein“ vernetzt nur nach der Geometrie.")
        ja = box.addButton("Ja, zuerst Rapid (empfohlen)", QMessageBox.YesRole)
        nein = box.addButton("Nein, ohne Referenz", QMessageBox.NoRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.setDefaultButton(ja)
        cb = QCheckBox("Nicht mehr fragen (in den Exact-Einstellungen wieder einschaltbar)")
        box.setCheckBox(cb)
        box.exec()
        if cb.isChecked():
            self.referenz_fragen_setzen(False)
        if box.clickedButton() is ja:
            return True
        if box.clickedButton() is nein:
            return False
        return None

    def _referenz_abbruch(self):
        """KR4b: Abbruchangaben des Rapid-Ergebnisses, auf das sich Exact stützen soll (Referenzlauf oder eigene Rapid-Rechnung),
        oder None. Abgebrochen = Teilergebnis (Kontakt ohne Fortschritt, Kontaktfläche fehlt) in irgendeinem Lastfall."""
        if not self.einstellungen_voxel_nutzbar():
            return None
        for r in [self.computed_results] + list((getattr(self, "load_case_results", None) or {}).values()):
            a = (r or {}).get("abbruch") if isinstance(r, dict) else None
            if isinstance(a, dict):
                return a
        return None

    def _referenz_abbruch_frage(self, abbr):
        """KR4b: Referenzlauf (Rapid) abgebrochen – Exact ohne Referenz rechnen? True = ohne Referenz rechnen, False =
        abbrechen. Fehlt eine Kontaktfläche, rechnet auch Exact dort falsch: dann ist „Abbrechen“ die Empfehlung, sonst
        „Ohne Referenz rechnen“. Ohne Bildschirm (Tests) wird ohne Referenz gerechnet (Hinweis am Ergebnis), außer der Test
        setzt `_referenz_abbruch_antwort` („ohne“/„abbrechen“)."""
        test = getattr(self, "_referenz_abbruch_antwort", None)
        if test is not None:
            return str(test) == "ohne"
        if QApplication.platformName() == "offscreen":
            return True
        flaeche = bool(abbr.get("flaeche_fehlt"))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Exact: Referenzlauf abgebrochen")
        box.setText("Der Referenzlauf (Rapid) ist abgebrochen – Exact ohne Referenz rechnen?")
        box.setInformativeText(
            f"Grund: {abbr.get('text', 'Kontakt kommt nicht weiter')}\n\n"
            "Ohne Referenz richtet sich das Exact-Netz nur nach der Geometrie, nicht nach Spannungen und Kontaktstellen; bei "
            "Kontakt können Kräfte abweichen; empfohlen ist, den Referenzlauf abzuwarten bzw. neu zu rechnen."
            + ("\n\nFehlt eine Kontaktfläche, rechnet auch Exact an dieser Stelle falsch – besser zuerst die Fläche in den "
               "Kontakt aufnehmen und neu rechnen." if flaeche else ""))
        if flaeche:                                           # Empfehlung zuerst (Ja-Rolle steht unter Windows links)
            ab = box.addButton("Abbrechen und Modell prüfen (empfohlen)", QMessageBox.YesRole)
            ohne = box.addButton("Ohne Referenz rechnen", QMessageBox.NoRole)
        else:
            ohne = box.addButton("Ohne Referenz rechnen (empfohlen)", QMessageBox.YesRole)
            ab = box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.setDefaultButton(ab if flaeche else ohne)
        box.setEscapeButton(ab)
        box.exec()
        return box.clickedButton() is ohne

    def _rapid_vorlauf_fuer_netz(self):
        """WK1 (N68): „Verfeinern aus Rapid“ ist an, aber es gibt kein aktuelles Rapid-Ergebnis (z. B. nach einem
        Werkstoffwechsel) → erst Rapid rechnen (Sekunden), dann vernetzen. Vorher nahm Exact in diesem Fall stillschweigend
        das gleichmäßige Netz: dieselbe Eingabe ergab je nach Vorgeschichte zwei Netze und zwei Ergebnisse (Kragbalken
        PA6 eigene Kennlinie, 700 N: Max 90,55 MPa mit, 80,45 MPa ohne vorherige Rapid-Rechnung, Doku 33 „WK1“).
        Ohne mechanische Lasten (reine Wärme) oder wenn Rapid scheitert, bleibt es beim Netz aus der Geometrie (Meldung)."""
        if self.einstellungen_voxel_nutzbar() or getattr(self, "_rapid_vorlauf_laeuft", False):
            return
        if not self._mechanik_bcs() and not self.gravity_checkbox.isChecked():
            return
        self.statusBar().showMessage("Verfeinern aus Rapid: Rapid-Ergebnis fehlt oder ist veraltet – Rapid wird zuerst "
                                     "gerechnet (gleiche Eingabe = gleiches Netz) …")
        QApplication.processEvents()
        self._rapid_vorlauf_laeuft = True
        alt_fall = getattr(self, "_solve_only_case", None)
        reiter_vorher = getattr(self, "_reiter", None)       # UB2 (N143): nach dem Referenzlauf im Reiter bleiben (Netz)
        try:
            self._solve_only_case = None                      # Netzsteuerung aus allen Lastfällen
            self.set_modus("schnell")
            self._rapid_rechnen()
        except Exception as e:                               # noqa: BLE001 – dann wie bisher Netz aus der Geometrie
            print(f"Rapid-Vorlauf für das Exact-Netz nicht möglich: {e}")
        finally:
            self._rapid_vorlauf_laeuft = False
            self._solve_only_case = alt_fall
            self.set_modus("praezise")
            if reiter_vorher is not None and getattr(self, "_reiter", None) != reiter_vorher:
                self.set_reiter(reiter_vorher)

    def _praezise_vorlauf_daten(self):
        """PV1 (Doku 51 § 10.12): Kontakt-Ereignisse des großen Gleitens aus dem aktuellen Rapid-Ergebnis je Lastfall – Exact
        setzt damit den Rollentausch an Kanten schon im ersten Durchlauf. Kein eigener Vorlauf: ohne passendes
        Rapid-Ergebnis rechnet Exact wie bisher (Spaltprüfung, weitere Durchläufe)."""
        if getattr(self, "_results_stale", False) or not getattr(self, "computed_results", None):
            return None
        from src.praezise import vorlauf as VL
        try:
            R = self._grid_R()
            je = {}
            for k, r in (getattr(self, "load_case_results", None) or {}).items():
                d = VL.aus_ergebnis(self._voll_ergebnis(r), R, lastfall=int(k), quelle="Rapid-Ergebnis")
                if d:
                    je[str(int(k))] = d
            if je:
                return {"je_lastfall": je}
            return VL.aus_ergebnis(self._voll_ergebnis(self.computed_results), R, quelle="Rapid-Ergebnis")
        except Exception as e:                               # noqa: BLE001 – Vorlauf ist nur eine Beschleunigung
            print(f"Kontakt-Vorlauf aus dem Rapid-Ergebnis nicht übernommen: {e}")
            return None

    def on_praezise_vernetzen(self):
        """Vernetzen: Größenfeld und Netz erzeugen (ohne Rechnung); Fortschritt im Hauptfenster, Netz im 3D-Bild, Kennzahlen
        im Fortschrittsfeld und in der Meldungsleiste (UA1, U04/U06)."""
        v = self._praezise_vorbereiten("Vernetzen")
        if v is None:
            return
        auftrag, shapes, voxel, steuerung = v
        self._praezise_vernetzen_voxel = voxel is not None       # UA8: wurde das Rapid-Ergebnis wirklich benutzt? (Meldung am Ende)
        panel = self._praezise_panel("Vernetzen", gross=True)       # EF2 (N166): auch beim Vernetzen groß, danach unter dem Netzbild
        panel.hinweis(self._praezise_quelle_text(voxel))
        self._praezise_laeuft = True
        self._praezise_sperren(True)

        def arbeit(rueck, abbruch):
            from src.praezise import netzsteuerung as NS
            return NS.vernetze_gesteuert(auftrag, shapes, voxel=voxel, steuerung=NS.steuerung_aus(steuerung),
                                         rueck=rueck, abbruch=abbruch)
        self._praezise_start(arbeit, panel, self._praezise_vorschau_fertig, "Vernetzen")

    on_praezise_vorschau = on_praezise_vernetzen                # alter Name (Tests, Tutorial)

    def _praezise_quelle_text(self, voxel):
        if voxel is not None:
            return "Netzgröße aus dem Rapid-Ergebnis: fein an Spannungsspitzen und starker Verformung, sonst grob."
        if getattr(self, "_praezise_ref_abbruch", None):           # KR4b
            return ("Netzgröße nach der Geometrie (dünne Wände, Radien) – der Referenzlauf (Rapid) ist abgebrochen, Exact "
                    "rechnet wie gewählt ohne Referenz.")
        if self.praezise_einst.get("aus_voxel"):
            return ("Netzgröße nach der Geometrie (dünne Wände, Radien) – es gibt kein aktuelles Rapid-Ergebnis"
                    + (f" ({self._praezise_voxel_grund})" if self._praezise_voxel_grund and
                       self._praezise_voxel_grund != "kein aktuelles Rapid-Ergebnis" else "")
                    + ". Der Genauigkeitsregler wirkt deshalb nicht: zuerst im Modus Rapid rechnen.")
        return "Netzgröße nach der Geometrie (dünne Wände, Radien); Verfeinern aus dem Rapid-Ergebnis ist aus."

    def _place_fenster(self, fenster):
        """Freies Werkzeugfenster (Kraft-Weg, Vergleich) rechts oben im Hauptfenster zeigen."""
        g = self.geometry()
        fenster.move(max(0, g.right() - fenster.width() - 30), g.top() + 120)
        fenster.show()
        fenster.raise_()

    def _praezise_vorschau_fertig(self, vorrat):
        netz, info, feld = vorrat.netz, vorrat.info, vorrat.feld
        w = self._praezise_fenster
        self._praezise_ende()
        self._praezise_netz_fertig = vorrat                      # beim Rechnen übergeben (UA2: Prüfsumme entscheidet)
        self._praezise_netz_veraltet = False                     # frisch vernetzt: Netz passt wieder zu den Einstellungen
        self._praezise_band()
        gu = info["guete"]
        if not hasattr(self, "_netz_fhg_bekannt") or self._netz_fhg_bekannt is None:
            self._netz_fhg_bekannt = {}
        self._netz_fhg_bekannt[self._netz_fhg_schluessel(self.praezise_einst)] = int(gu["fhg"])   # EF1: Messwert merken
        zeit, ram = PF.zeit_ram_text(gu["fhg"], self._praezise_nichtlinear(), 1.0, self._praezise_hat_kontakt(),
                                     self._praezise_teilschritte())
        zeilen = PF.vorschau_zeilen(gu, info.get("groessenfeld") or {}, zeit, ram, self._praezise_nichtlinear(),
                                    self._praezise_quelle_text(True if getattr(self, "_praezise_vernetzen_voxel", False) else None))
        if info.get("wiederverwendet"):
            zeilen.insert(0, "Netz unverändert – das schon erzeugte Netz wird weiter verwendet (kein neues Vernetzen).")
        zeilen += [str(h) for h in (info.get("kontakt_hinweise") or [])]
        # UA8/U118: Hinweise der Kontaktpaarung anzeigen
        if info.get("speicher_hinweis"):                                    # NZ1: Obergrenze wegen knappen Arbeitsspeichers gesenkt
            zeilen.append(str(info["speicher_hinweis"]))
        for z in zeilen:                                         # Meldungsleiste (Glocke unten rechts)
            self.statusBar().showMessage(z)
        if w is not None:
            w.beenden(True, f"{gu['fhg']:,} Freiheitsgrade".replace(",", " "))
            w.hinweis("<br>".join(zeilen))
        self._praezise_vorschau_zeigen(netz, info, feld)
        self.statusBar().showMessage(f"Vernetzt: {gu['tets']:,} Elemente, {gu['fhg']:,} Freiheitsgrade – „Rechnen“ (F5) "
                                     f"startet die Rechnung mit diesem Netz.".replace(",", " "))
        self._praezise_statusleiste()

    def _praezise_vorschau_zeigen(self, netz, info, feld):
        """Netz (Tet10-Oberfläche mit Kanten) im 3D-Bild; Größenfeld wahlweise über den Knopf „Größenfeld“."""
        from src.praezise.frd_lesen import pyvista_netz
        R = self._grid_R()
        g = pyvista_netz(netz.knoten, netz.tets, netz.tet_teil)
        g.points = np.asarray(g.points) @ R.T
        surf = g.extract_surface(nonlinear_subdivision=1)
        self._praezise_netz = (surf, feld, R)
        self._praezise_vorschau_wahl("netz")

    def _praezise_vorschau_wahl(self, art):
        """Im Reiter „Netz & Modus“ zeigen: "netz", "feld" (Größenfeld) oder None (normales Modell)."""
        import pyvista as pv
        for a in self.actors.pop("praezise_netz", []):
            self.plotter.remove_actor(a)
        for t in list(getattr(self.plotter, "scalar_bars", {}).keys()):
            if t.startswith("Elementgröße"):
                try:
                    self.plotter.remove_scalar_bar(t, render=False)
                except Exception:                            # noqa: BLE001
                    pass
        if self._praezise_netz is None:
            art = None
        self._praezise_netz_art = art
        # UA8/U114: Lager-/Lastzeichen folgen der Netzansicht (`_sichtbarkeit_anwenden` ruft `_bc_zeichen_netzansicht`)
        if art is not None:
            surf, feld, R = self._praezise_netz
            if art == "netz":
                akt = self.plotter.add_mesh(surf, color="#c9b6f2", show_edges=True, edge_color="#5b3fa0", line_width=0.6,
                                            smooth_shading=False, reset_camera=False, pickable=False,
                                            name="praezise_netz")
                self.actors["praezise_netz"] = [akt]
            else:
                try:
                    f = feld.pyvista().cast_to_unstructured_grid()
                    pts = np.asarray(f.points, dtype=float)
                    h = np.asarray(f.point_data["Netzgröße h (mm)"], dtype=float)
                    if "Material" in f.point_data:
                        im = np.asarray(f.point_data["Material"]) > 0
                        pts, h = pts[im], h[im]
                    if len(pts) > 250_000:
                        k = np.linspace(0, len(pts) - 1, 250_000).astype(np.int64)
                        pts, h = pts[k], h[k]
                    wolke = pv.PolyData(pts @ R.T)
                    wolke.point_data["Elementgröße (mm)"] = h
                    akt = self.plotter.add_mesh(wolke, scalars="Elementgröße (mm)", cmap="viridis_r", point_size=5,
                                                render_points_as_spheres=False, reset_camera=False, pickable=False,
                                                scalar_bar_args={"title": "Elementgröße (mm)"}, name="praezise_netz")
                    self.actors["praezise_netz"] = [akt]
                except Exception as e:                       # noqa: BLE001
                    self._praezise_netz_art = None
                    self.statusBar().showMessage(f"Größenfeld nicht darstellbar ({e})")
        self._praezise_netz_knoepfe()
        self._sichtbarkeit_anwenden()

    def _praezise_vorschau_entfernen(self, render=True):
        """Netz-/Größenfeld-Ansicht beenden: das normale Modell kommt zurück."""
        self._praezise_vorschau_wahl(None)
        if render:
            self.plotter.render()

    def _praezise_netz_knoepfe(self):
        """Knöpfe „Netz anzeigen“ / „Größenfeld“ dem Zustand anpassen (nur nach dem Vernetzen bedienbar, nie beide an)."""
        da = self._praezise_netz is not None
        for b, art in ((getattr(self, "praezise_netz_btn", None), "netz"), (getattr(self, "praezise_feld_btn", None), "feld")):
            if b is None:
                continue
            b.blockSignals(True)
            b.setEnabled(da)
            b.setChecked(da and self._praezise_netz_art == art)
            b.blockSignals(False)

    def on_praezise_netz_anzeigen(self, an):
        self._praezise_vorschau_wahl("netz" if an else None)

    def on_praezise_groessenfeld(self, an):
        self._praezise_vorschau_wahl("feld" if an else None)

    def _bc_zeichen_netzansicht(self, netz_an):
        """UA8/U114: Solange das Netz bzw. Größenfeld im Bild steht, sind die Lager- und Lastzeichen (grün/rot, liegen auf
        denselben Flächen) aus – sonst überlagern sie das Netz. Der vorige Zustand (Haken im Baum) wird gemerkt und beim
        Verlassen der Netzansicht (anderer Reiter, Modus Rapid, Netz weg) wiederhergestellt."""
        merk = self.__dict__.setdefault("_bc_vor_netz", {})
        akt = [a for k, acts in self.actors.items() if str(k).startswith("bc_") for a in acts]
        if netz_an:
            for a in akt:
                if id(a) not in merk:
                    merk[id(a)] = (a, bool(a.GetVisibility()))
                a.SetVisibility(False)
        else:
            for a, vis in list(merk.values()):
                a.SetVisibility(vis)
            merk.clear()

    def _praezise_netz_sichtbar(self):
        """Ob die Netz-/Größenfeld-Ansicht jetzt im Bild steht (nur im Reiter „Netz & Modus“ des Modus Exact)."""
        return (self.modus == "praezise" and self._reiter == 3 and self._praezise_netz_art is not None
                and bool(self.actors.get("praezise_netz")))

    # ------------------------------------------------------------------ Fortschrittsfeld im Hauptfenster, Sperre
    def _praezise_panel(self, titel, gross=False):
        """Neues Fortschrittsfeld (ersetzt ein altes): unter der 3D-Ansicht oder, mit `gross` (EF1, N166), anstelle der 3D-Ansicht
        wie bei Rapid (großes Fortschrittsfenster). Grund: Während Exact rechnet, sind Reiter und Dock gesperrt
        (`_praezise_sperren`), und die 3D-Ansicht wird von den Zwischenständen und am Ende vom Exact-Ergebnis überschrieben – das
        Rapid-Ergebnis ließe sich dort nicht gefahrlos bedienen (Schnitt, Messen, Bilder). Am Ende der Rechnung wandert das Feld
        mit der Zusammenfassung wieder unter die 3D-Ansicht (`_praezise_panel_klein`)."""
        self._praezise_panel_weg()
        p = PF.PraeziseFortschritt(self, titel)
        p.schliessen_btn.clicked.connect(self._praezise_panel_weg)
        if gross:
            self.central_stack.addWidget(p)
            self.central_stack.setCurrentWidget(p)
            p._gross = True
            p.setMaximumHeight(16777215)                         # EF2 (N166): im großen Feld auch das Diagramm groß (vorher Höhe 340 gedeckelt)
        else:
            self._central_layout.addWidget(p)
            p._gross = False
        p.show()
        self._praezise_fenster = p
        return p

    def _praezise_panel_klein(self):
        """EF1 (N166): großes Fortschrittsfeld zurück unter die 3D-Ansicht, 3D-Ansicht wieder zeigen."""
        p = self._praezise_fenster
        if p is None or not getattr(p, "_gross", False):
            return
        p._gross = False
        p.setMaximumHeight(340)
        self.central_stack.removeWidget(p)
        self.central_stack.setCurrentIndex(0)
        self._central_layout.addWidget(p)
        p.show()

    def _praezise_panel_weg(self):
        p = self._praezise_fenster
        self._praezise_fenster = None
        if p is None:
            return
        p._ueb.stop()
        self._central_layout.removeWidget(p)
        self.central_stack.removeWidget(p)                        # EF1: ein großes Feld sitzt im Stapel
        if getattr(p, "_gross", False):
            self.central_stack.setCurrentIndex(0)
        p.hide()
        p.deleteLater()

    def _praezise_sperren(self, an):
        """Während Vernetzen/Rechnen sind alle Eingaben gesperrt, die den Auftrag ändern könnten (Assistent-Dock und obere
        Leiste mit Reitern, Band, Modusschalter, Rechnen); die 3D-Ansicht bleibt drehbar, „Rechnung abbrechen“ im
        Fortschrittsfeld bedienbar. Der Auftrag ist beim Start ohnehin kopiert (Doku 51 § 9.5); die Sperre verhindert, dass
        das Ergebnis danach nicht mehr zum Modell passt – wie im Modus Rapid."""
        self.main_dock.setEnabled(not an)
        self.top_bar.setEnabled(not an)

    # ------------------------------------------------------------------ Rechnen
    def on_solve_praezise(self, case=None):
        """Rechnen im Modus Exact: Auftrag bauen, prüfen, im Hintergrund rechnen, Ergebnis anzeigen. Nur Wärme-Randbedingungen
        (TM2): nur die Wärmerechnung, Ergebnis Temperatur."""
        waerme = any(b.get("type") == "thermal" for b in self._active_bcs())
        waerme = waerme or bool(getattr(self, "part_halten", None)) \
            or any(float(v) != 0.0 for v in (getattr(self, "part_quelle", None) or {}).values())   # WB1: Wärme am ganzen Bauteil
        if not self._mechanik_bcs() and not self.gravity_checkbox.isChecked() and not waerme:
            QMessageBox.warning(self, "Warnung", "Bitte weise mindestens ein Lager und eine Kraft zu "
                                "(oder für eine Temperaturrechnung eine Wärme-Randbedingung)!")
            return
        v = self._praezise_vorbereiten("Exact Rechnung")
        if v is None:
            return
        auftrag, shapes, voxel, steuerung = v
        lastfaelle = None if case is None else [int(case)]
        self._praezise_aenderungsstand = self._praezise_pruefsumme()
        vorrat = self._praezise_netz_fertig
        panel = self._praezise_panel("Exact Rechnung", gross=True)       # EF1 (N166): wie Rapid im großen Fortschrittsfenster
        panel.vorab_ccx_s = self._praezise_vorab_ccx_s()                 # EF2 (N165): Restzeit am Anfang aus dem Voranschlag
        panel.hinweis(("Ein schon erzeugtes Netz wird verwendet, wenn Geometrie und Netzeinstellungen gleich geblieben sind. "
                       if vorrat is not None else "") + self._praezise_quelle_text(voxel))
        self._praezise_laeuft = True
        self._praezise_sperren(True)
        self._praezise_auftrag_aktuell = auftrag
        self._praezise_mit_referenz = voxel is not None   # EX2: Netz aus dem Rapid-Ergebnis (Prüfsumme des Netzes enthält es)
        self._praezise_vorschau_wahl(None)

        def arbeit(rueck, abbruch):
            from src.praezise import netzsteuerung as NS
            erg, felder = NS.rechne_gesteuert(auftrag, shapes, voxel=voxel, steuerung=NS.steuerung_aus(steuerung),
                                              rueck=lambda t: rueck(t), lastfaelle=lastfaelle, rueckmeldung=rueck,
                                              abbruch=abbruch, netz=vorrat)
            erg.groessenfelder = felder
            return erg
        self._praezise_start(arbeit, panel, self._praezise_fertig, "Exact Rechnung")

    def _praezise_pruefsumme(self, mit_pfad=False, version=None):
        """Prüfsumme der Projektdaten für „Ergebnis veraltet“. RW1: ohne den Ordner der CAD-Datei (nur der Dateiname) – sonst galt das
        gespeicherte Exact-Ergebnis in jeder Kopie des Projekts (Beispiele, anderer Rechner) sofort als veraltet. `mit_pfad=True`: die
        alte Prüfsumme mit vollem Pfad (vor v5.3.95 gespeicherte Ergebnisse). UB2: ohne die Programmversion (sonst galt jedes gespeicherte
        Exact-Ergebnis nach jeder neuen Programmversion als veraltet); `version`: die alte Prüfsumme mit der Version, die das
        gespeicherte Projekt trug (bis v5.3.100 gespeicherte Ergebnisse)."""
        try:
            d = dict(self._praezise_daten())
            if version is None:
                d.pop("programm_version", None)
            else:
                d["programm_version"] = str(version)
            if not mit_pfad and d.get("cad_path"):
                d["cad_path"] = os.path.basename(str(d["cad_path"]))
            return hashlib.sha1(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()
        except Exception:                                    # noqa: BLE001
            return None

    def _praezise_start(self, arbeit, fenster, fertig, titel):
        th = _Lauf(arbeit, fenster.abbruch, self)
        th.finished.connect(th.deleteLater)                      # UA7: sonst bleibt jeder Lauf als Kind des Fensters liegen
        self._praezise_thread = th
        self._zwischen_schluessel = None
        self._teil_gemeldet = None                               # UA8: je Teilschritt einmal melden
        th.sig.fortschritt.connect(lambda f: self._praezise_fortschritt(f))
        th.sig.fertig.connect(fertig)
        th.sig.gescheitert.connect(lambda e: self._praezise_gescheitert(e, titel))
        self.statusBar().showMessage(f"{titel} läuft im Hintergrund …")
        th.start()

    def _praezise_fortschritt(self, f):
        w = self._praezise_fenster
        if w is None:
            return
        if f.phase == "schreiben" and (f.text or "").startswith("Lastfall") and (getattr(f, "durchlauf", 0) or 1) <= 1:
            w.neuer_lastfall()                               # Residuumskurve läuft weiter, Linie markiert den Lastfall
        w.fortschritt(f)
        self._teilschritt_melden(f)
        if (f.phase in ("rechnen", "zwischenstand") and getattr(f, "zwischenstand", 0) and f.zwischen_lesen is not None):
            schl = (w._lastfall, f.durchlauf, f.zwischenstand)
            if schl != self._zwischen_schluessel and self._zwischen_thread is None:
                self._zwischen_schluessel = schl
                self._zwischen_starten(f)

    def _teilschritt_melden(self, f):
        """UA8 U106/E5: je Teilschritt (ccx-Schritt) eine Rückmeldung in der Statusleiste – nicht je Iteration."""
        if f.phase not in ("rechnen", "zwischenstand") or not f.ccx_schritt:
            return
        schl = (getattr(self._praezise_fenster, "_lastfall", ""), f.durchlauf, f.schritt, f.ccx_schritt)   # mehrere Lastfälle/Durchläufe
        if schl == getattr(self, "_teil_gemeldet", None):
            return
        self._teil_gemeldet = schl
        lauf = (f"Lastschritt {f.schritt}" + (f" von {f.schritte}" if f.schritte else "")) if f.schritt else "Vorlauf"
        text = f"Exact läuft · {lauf} · Teilschritt {f.ccx_schritt}" + (f" von {f.ccx_schritte}" if f.ccx_schritte else "")
        self.statusBar().showMessage(text)

    def _zwischen_starten(self, f):
        """Zwischenstand des fertigen Lastschritts lesen (Hintergrundfaden) und danach im 3D-Bild zeigen."""
        lesen = f.zwischen_lesen
        k, durchlauf = int(f.zwischenstand), int(f.durchlauf or 0)
        self.statusBar().showMessage(f"Zwischenstand nach Lastschritt {k} wird gelesen – vorläufig, die Rechnung läuft weiter.")
        th = _ZwischenLauf(lesen, self)
        th.finished.connect(th.deleteLater)                      # UA7: wie _praezise_start
        self._zwischen_thread = th

        def fertig(felder):
            self._zwischen_thread = None
            if felder is not None and self._praezise_laeuft:
                try:
                    self._praezise_zwischen_zeigen(felder, getattr(lesen, "netz", None), k, durchlauf)
                except Exception as e:                       # noqa: BLE001 – Zwischenstand ist nur Zusatz
                    print(f"Zwischenstand nicht darstellbar: {e}")
        th.fertig.connect(fertig)
        th.finished.connect(th.deleteLater)
        th.start()

    def _praezise_zwischen_zeigen(self, felder, netz, k, durchlauf):
        """Zwischenstand (Von-Mises auf der verformten Oberfläche) im 3D-Bild: vorläufig, gleich dem Endergebnis des
        Lastschritts (UK1: Abweichung höchstens 0,2 %)."""
        from src.praezise.frd_lesen import felder_anhaengen, pyvista_netz
        if netz is None:
            return
        g = felder_anhaengen(pyvista_netz(netz.knoten, netz.tets, netz.tet_teil), felder)
        R = self._grid_R()
        g.points = np.asarray(g.points, dtype=float) @ R.T
        g.point_data["Verschiebung"] = np.asarray(g.point_data["Verschiebung"], dtype=float) @ R.T
        self._anzeige_felder(g)
        surf = g.extract_surface(nonlinear_subdivision=1)
        name = UN.feld_anzeigename("Spannung Von-Mises (MPa)")
        surf.points = np.asarray(surf.points) + self.scale_spinbox.value() * np.asarray(surf.point_data["Verschiebung"])
        titel = "Von-Mises (vorläufig)"
        for t in list(getattr(self.plotter, "scalar_bars", {}).keys()):
            if t.startswith("Von-Mises (vorläufig"):
                try:
                    self.plotter.remove_scalar_bar(t, render=False)
                except Exception:                            # noqa: BLE001
                    pass
        kw = dict(scalars=name, cmap="turbo", show_edges=False, smooth_shading=True, scalar_bar_args={"title": titel}) \
            if name in surf.point_data else dict(color="#c9b6f2")
        akt = self.plotter.add_mesh(surf, reset_camera=False, pickable=False, name="praezise_zwischen", **kw)
        self.actors["praezise_zwischen"] = [akt]
        self._sichtbarkeit_anwenden()
        self.statusBar().showMessage(f"Zwischenstand nach Lastschritt {k}" + (f" (Durchlauf {durchlauf})" if durchlauf > 1 else "")
                                     + " im Bild – vorläufig, die Rechnung läuft weiter.")

    def _praezise_zwischen_entfernen(self):
        for a in self.actors.pop("praezise_zwischen", []):
            self.plotter.remove_actor(a)
        for t in list(getattr(self.plotter, "scalar_bars", {}).keys()):
            if t.startswith("Von-Mises (vorläufig"):
                try:
                    self.plotter.remove_scalar_bar(t, render=False)
                except Exception:                            # noqa: BLE001
                    pass
        self._zwischen_schluessel = None

    def _praezise_ende(self):
        self._praezise_panel_klein()
        self._praezise_laeuft = False
        self._praezise_sperren(False)
        self.solve_btn.setEnabled(True)
        th = self._praezise_thread
        self._praezise_thread = None
        zt = self._zwischen_thread
        self._zwischen_thread = None
        for t, ms in ((th, 2000), (zt, 3000)):
            if t is not None:
                try:
                    t.wait(ms)
                except RuntimeError:                             # schon gelöscht (finished → deleteLater, UA7)
                    pass
        self._praezise_zwischen_entfernen()
        self._sichtbarkeit_anwenden()

    def _praezise_gescheitert(self, e, titel):
        """Rechnung oder Vorschau gescheitert: Meldung mit Ursache/Abhilfe (Doku 51 § 4.3), Teilergebnis anbieten."""
        w = self._praezise_fenster
        abbruch = w is not None and w.abbruch.is_set()
        self._praezise_ende()
        text = getattr(e, "meldung", None) or str(e)
        teil = getattr(e, "teil", None)
        if w is not None:
            w.beenden(False, "abgebrochen" if abbruch else "fehlgeschlagen")
            w.hinweis(("Abgebrochen – die bis dahin gerechneten Zwischenschritte lassen sich als Teilergebnis ansehen."
                       if teil is not None else "Abgebrochen – es bleibt kein halbes Ergebnis, das Modell ist unverändert.")
                      if abbruch else "Fehlgeschlagen – Ursache und Abhilfe stehen in der Meldung.")
        if abbruch:
            # XS1-Nachtrag (Anwender): auch nach einem Abbruch durch den Anwender das bis dahin Gerechnete anbieten (jede
            # Stelle, keine Schwelle; vorher wurde es immer verworfen)
            if teil is not None and self._praezise_teilergebnis_anbieten(
                    "Die Exact-Rechnung wurde abgebrochen.", teil, getattr(e, "ordner", None), abbruch=True):
                return
            self.statusBar().showMessage(f"{titel} abgebrochen – kein Ergebnis übernommen.")
            return
        self.statusBar().showMessage(f"{titel} fehlgeschlagen: {text.splitlines()[0] if text else e}")
        from src.praezise import ccx_lauf as C
        from src.praezise.inp_schreiben import NichtUebersetzt
        teil = getattr(e, "teil", None)
        ordner = getattr(e, "ordner", None)
        details = getattr(e, "_traceback_text", None)
        if isinstance(e, C.RechenkernFehlt):
            self._praezise_hinweis(titel + ": Rechenkern fehlt", text, None, kritisch=True)
            return
        if isinstance(e, NichtUebersetzt):
            self._praezise_hinweis(titel + ": nicht übersetzbar", text + "\n\nDie Rapid-Rechnung kann das Modell rechnen.")
            return
        if ordner:
            text += f"\n\nDer Arbeitsordner mit Netz und Protokollen bleibt zur Fehlersuche stehen:\n{ordner}"
        if teil is not None and self._praezise_teilergebnis_anbieten(text, teil, ordner):
            return
        if "Keine Konvergenz" in text or "konvergen" in text.lower():
            text += ("\n\nTipps: Last verringern oder als Verschiebung vorgeben, mehr Lastschritte, bei großer Verformung "
                     "„große Verformungen“ einschalten, Lagerung prüfen (Starrkörperbewegung?).")
        self._praezise_hinweis(titel + " fehlgeschlagen", text.split("\n", 1)[0],
                               "\n".join(text.split("\n")[1:]) + (("\n\n" + details) if details and ordner is None else ""),
                               kritisch=True)

    def _praezise_teilergebnis_anbieten(self, text, teil, ordner, abbruch=False):
        """Nach Nichtkonvergenz oder Abbruch (XS1): bis dahin konvergiertes Ergebnis anzeigen (z. B. Kraft-Weg bis zur
        Traglast, Zwischenschritte bis zum Abbruch)?"""
        if not ordner or not os.path.isfile(os.path.join(ordner, "netz.npz")):
            return False
        bis = next((h.split(":")[0] for h in teil.hinweise if str(h).startswith("Teilergebnis bis")), "")
        n_z = sum(1 for pf in teil.inkremente or [] if pf.get("stellung"))
        zusatz = (f" ({bis}, mit {n_z} Zwischenschritten zum Abspielen)" if bis else
                  f" (mit {n_z} Zwischenschritten zum Abspielen)" if n_z else "")
        antwort = QMessageBox.question(
            self, "Exact Rechnung: " + ("abgebrochen" if abbruch else "keine Konvergenz"),
            text + f"\n\nDas bis zum Abbruch gerechnete Ergebnis ist vorhanden{zusatz}. Bisherige Zwischenschritte anzeigen? "
                   "(Es ist nur ein Teil der Last und als solches zu lesen.)", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if antwort != QMessageBox.Yes:
            return True
        try:
            from src.praezise.inp_schreiben import Netz
            from src.praezise.rechnung import PraeziseErgebnis
            netz = Netz.laden(os.path.join(ordner, "netz.npz"))
            erg = PraeziseErgebnis(auftrag=self._praezise_auftrag_aktuell, netz=netz, netz_info={}, lastfaelle={teil.nummer: teil},
                                   zeiten={}, ordner=ordner,
                                   hinweise=["Teilergebnis: " + ("Rechnung vom Anwender abgebrochen." if abbruch else
                                                                 "Rechnung nicht bis zur vollen Last konvergiert.")])
            self._praezise_uebernehmen(erg, teilweise=True)
        except Exception as e2:                              # noqa: BLE001
            self._praezise_hinweis("Teilergebnis", f"Das Teilergebnis lässt sich nicht lesen: {e2}")
        return True

    def _praezise_fertig(self, erg):
        w = self._praezise_fenster
        self._praezise_ende()
        t = sum(erg.zeiten.get(k, 0.0) for k in erg.zeiten)
        if w is not None:
            w.beenden(True, f"{self._praezise_fhg(erg):,} Freiheitsgrade".replace(",", " "))
        self._praezise_uebernehmen(erg)

    @staticmethod
    def _praezise_fhg(erg):
        return int(getattr(erg.netz, "n_fhg", 0) or 0)

    def _praezise_uebernehmen(self, erg, teilweise=False):
        """Ergebnis zum angezeigten machen: speichern, Liste, Ansicht „Ergebnisse“, Hinweise."""
        self._praezise_netz_veraltet = False                     # UA8: das Ergebnis gehört zum frisch vernetzten Netz
        if getattr(self, "modus", "schnell") != "praezise":
            # RR2 (EX3-Befund): während der Rechnung auf „Rapid“ umgeschaltet → vorher Mischzustand (Exact-Listen im
            # Rapid-Modus) und keine bzw. eine aus Rapid-Werten gebildete Ergebniskarte. Das fertige Ergebnis wird in Exact
            # gezeigt (das alte Exact-Ergebnis dabei nicht erst noch zeichnen).
            self.praezise_ergebnis = None
            self._praezise_cache = None
            self.set_modus("praezise")
        self.praezise_ergebnis = erg
        self._praezise_lf = min(erg.lastfaelle)
        self._praezise_schritt = None
        self._praezise_inkr = None                              # RR2: kein Zwischenschritt des alten Ergebnisses behalten
        for w in (getattr(self, "_kraft_weg_fenster", None), getattr(self, "_praezise_vergleich_fenster", None)):
            if w is not None:                                # Fenster zum alten Ergebnis schließen
                w.close()
        self._praezise_version += 1
        self._praezise_cache = None
        self._praezise_anz_key = None
        vorher = getattr(self, "_praezise_aenderungsstand", None)
        self._praezise_stale = bool(vorher is not None and vorher != self._praezise_pruefsumme())
        self._praezise_vorschau_wahl(None)
        self._results_entfernen_fuer_wechsel()
        self._praezise_auswahl_fuellen()
        self._praezise_combo_sync(True)
        self.snapshot_btn.setEnabled(False)
        self.set_reiter(5)
        self.update_results_visualization()
        self._sichtbarkeit_anwenden()                            # N43: das unverformte Modell nicht deckend über dem Ergebnis stehen lassen
        self._praezise_zeige_reaktionen()
        self._praezise_baum()
        self._praezise_lampe()
        self._praezise_band()
        lf = erg.lastfall(self._praezise_lf)
        n = erg.netz_info.get("guete", {}) if erg.netz_info else {}
        zeit = sum(v for k, v in erg.zeiten.items() if isinstance(v, (int, float)))
        self._praezise_rechenzeit_text = f"  Rechnung {zeit:.1f} s ✓ (Exact)  ".replace(".", ",")
        self._praezise_voxel_zeilen(True)
        self._praezise_statusleiste()
        self.statusBar().showMessage(
            f"Exact Rechnung {'(Teilergebnis) ' if teilweise else ''}fertig: {len(erg.netz.tets):,} Elemente, "
            f"{self._praezise_fhg(erg):,} Freiheitsgrade, {zeit:.1f} s".replace(",", " "))
        hinweise = list(erg.hinweise) + list(lf.hinweise)
        if (getattr(self, "_praezise_mit_referenz", True) is False and any("Kontakt unzuverlässig" in str(h) for h in hinweise)
                and not any(str(h).startswith(OHNE_REFERENZ_HINWEIS[:30]) for h in erg.hinweise)):
            erg.hinweise.insert(0, OHNE_REFERENZ_HINWEIS)            # EX2 (N163/N171): deutlich, an erster Stelle
            hinweise.insert(0, OHNE_REFERENZ_HINWEIS)
        self._praezise_hinweis_ref_abbruch(erg, hinweise)                     # KR4b
        details = "\n\n".join(dict.fromkeys(str(h) for h in hinweise))        # UA4 (U47): kurze Karte, Hinweise hinter „Details“
        if self.ergebnis_karte_zeigen(zeit, details, teilweise) is None and hinweise:
            self._praezise_hinweis("Hinweise zur Exact-Rechnung", details)

    def _praezise_hinweis_ref_abbruch(self, erg, hinweise):
        """KR4b: Referenzlauf abgebrochen und „Ohne Referenz rechnen“ gewählt → Hinweis mit Grund an erster Stelle."""
        abbr = getattr(self, "_praezise_ref_abbruch", None)
        if abbr and not any(str(h).startswith(REFERENZ_ABGEBROCHEN_HINWEIS[:30]) for h in erg.hinweise):
            h_ = REFERENZ_ABGEBROCHEN_HINWEIS + str(abbr.get("text", "Kontakt kommt nicht weiter"))
            erg.hinweise.insert(0, h_)
            hinweise.insert(0, h_)

    def _praezise_ergebnis_verwerfen(self):
        self.praezise_ergebnis = None
        self._praezise_cache = None
        self._praezise_anz_key = None
        self._praezise_stale = False
        self._praezise_schritt = None
        if hasattr(self, "eval_model"):
            self._praezise_baum_leeren()
        for w in (getattr(self, "_kraft_weg_fenster", None), getattr(self, "_praezise_vergleich_fenster", None)):
            if w is not None:
                w.close()
        if getattr(self, "modus", "schnell") == "praezise" and hasattr(self, "plotter"):
            self._results_entfernen_fuer_wechsel()
            self._praezise_auswahl_zuruecksetzen()
            self._praezise_combo_sync(True)
            self._praezise_band()

    def _praezise_zeige_reaktionen(self):
        """Lagerreaktionen des Exact-Ergebnisses im Ergebnisbaum (dieselbe Darstellung wie im Rapid-Modus)."""
        orig = self.computed_results
        try:
            self.computed_results = dict(self._praezise_felder())
            inkr = getattr(self, "_praezise_inkr", None)               # U106: Last des gewählten Inkrements = Lastschritt
            schritt_last = (int(self.computed_results.get("schritt", 0) or 0) or None) if inkr is not None else self._praezise_schritt
            last, art = PA.aufgebrachte_last(self.praezise_ergebnis, self._praezise_lf, schritt_last)
            if last is not None:                              # UA3 (U55): aufgebrachte Last für die Kräftebilanz
                self.computed_results["applied_load"], self.computed_results["applied_load_art"] = last, art
            mom = PA.aufgebrachtes_moment(self.praezise_ergebnis, self._praezise_lf, schritt_last)
            if mom is not None:                               # EX2 (N172): Momentenbilanz wie Rapid
                self.computed_results["applied_moment"] = mom
            self._show_support_reactions()
        except Exception as e:                               # noqa: BLE001 – nur Zusatz
            print(f"Lagerreaktionen (Exact) nicht darstellbar: {e}")
        finally:
            self.computed_results = orig

    # ------------------------------------------------------------------ Anzeige in der bestehenden Ergebnisansicht
    def _praezise_daten_anzeige(self):
        """Tet10-Ergebnis als Anzeigedaten im Gitterrahmen: Netz (QUADRATIC_TETRA) mit allen Feldern, Oberfläche mit
        gekrümmten Kanten (Mittelknoten), je Ergebnis und Lastfall einmal aufgebaut."""
        inkr = getattr(self, "_praezise_inkr", None)                # U106/XS1: gewähltes Inkrement (Stellung)
        key = (self._praezise_version, self._praezise_lf, self._praezise_schritt, inkr)
        c = self._praezise_cache
        if c is not None and c["key"] == key:
            return c
        import time
        t0 = time.time()
        pe = self.praezise_ergebnis
        g = pe.gitter(self._praezise_lf, self._praezise_schritt, inkrement=inkr)
        if "nodal_contact_status" in self._praezise_felder() and STATUS_ANZEIGE in g.point_data:
            st = np.asarray(g.point_data[STATUS_ANZEIGE], float)       # 3 (geschlossen, reibungsfrei) → 1 wie im Rapid-Modus
            g.point_data[KONTAKT_STATUS] = np.where(st == 3, 1.0, st)
        R = self._grid_R()
        # Geometrie und Verschiebungsvektor im Gitterrahmen (wie das Voxelnetz); Tensorkomponenten bleiben im
        # Modellsystem wie im Rapid-Modus (GF.ergebnis_ins_modell)
        g.points = np.asarray(g.points, dtype=float) @ R.T
        g.point_data["Verschiebung"] = np.asarray(g.point_data["Verschiebung"], dtype=float) @ R.T
        self._praezise_abgeleitete_felder(g)
        self._anzeige_felder(g)
        self._praezise_starr_grau(g)
        n_tri = max(1, int(g.n_cells))
        sub = 2 if n_tri * 4 * 4 <= 400_000 else 1
        # RW1 (N121): Fläche aus der Gewichtsvorlage des Netzes statt je Inkrement neu zu extrahieren (Werte ≤ 1e-9 gleich,
        # beim Aufbau gegen den bisherigen Weg geprüft)
        vkey = (self._praezise_version, sub)
        vl = getattr(self, "_praezise_flaechenvorlage", None)
        surf, aus_vl = None, False
        if vl is not None and vl["key"] == vkey and vl["v"] is not None:
            surf = FLV.aus_vorlage(vl["v"], g, vl["flaeche0"])
            aus_vl = surf is not None
        if surf is None and (vl is None or vl["key"] != vkey):
            ueber = (lambda nm: str(nm) in (KONTAKT_STATUS, STATUS_ANZEIGE) or str(nm).startswith("Kontaktspalt (")) if KONTAKT_STATUS in g.point_data else (lambda nm: False)
            surf, v = FLV.vorlage(g, sub, ueber)          # überschriebene Kontaktfelder: unten nächster Knoten
            vl = {"key": vkey, "v": v, "flaeche0": None, "j": None}
            self._praezise_flaechenvorlage = vl
        elif surf is None:
            surf = g.extract_surface(nonlinear_subdivision=sub)
        # XS1 (N97): die quadratische Unterteilung schwingt zwischen einem Knoten mit Wert und Nachbarn mit 0 unter null über
        # (P18 Ende: Von-Mises min −5,1e−4 MPa, Stellung 53: Kontaktdruck min −2,57 MPa) – Größen, die nie negativ sind,
        # an der Fläche auf ≥ 0 begrenzen (die Knotenwerte selbst sind ≥ 0)
        for nm in list(surf.point_data.keys()):
            if str(nm).startswith(NIE_NEGATIV):
                v = np.asarray(surf.point_data[nm])
                if v.ndim == 1 and v.dtype.kind == "f":
                    surf.point_data[nm] = np.where(v < 0.0, 0.0, v).astype(v.dtype, copy=False)
        vw = vl.get("v") if vl is not None and vl["key"] == vkey else None
        if vw is not None and vw["W"].shape == (surf.n_points, g.n_points):
            # EX6 (N198): Kontaktgrößen zwischen einem Knoten mit Wert und Nachbarn mit 0 schwingen quadratisch über den Knoten-
            # wert hinaus (Schnapphaken Stellung 4: Marke 18,40 statt Knoten 17,19 MPa) – je Flächenpunkt auf Kleinst- und
            # Größtwert der Knoten begrenzen, aus denen er gebildet ist (Marke = gerechneter Knotenwert)
            from scipy import sparse
            W = vw["W"].tocsr()
            for nm in list(surf.point_data.keys()):
                if not str(nm).startswith(KONTAKT_BEGRENZT) or nm not in g.point_data:
                    continue
                a = np.nan_to_num(np.asarray(g.point_data[nm], dtype=np.float64))
                if a.ndim != 1 or a.min() < 0.0:                     # die Größen sind ≥ 0 (NIE_NEGATIV): unten 0
                    continue
                M = sparse.csr_matrix((a[W.indices], W.indices, W.indptr), shape=W.shape)
                hi = np.asarray(M.max(axis=1).todense()).ravel()
                v = np.asarray(surf.point_data[nm])
                surf.point_data[nm] = np.clip(v, 0.0, hi).astype(v.dtype, copy=False)
        self._praezise_festigkeit(surf)                              # R/σ nie interpolieren: aus der Spannung der Fläche rechnen
        if KONTAKT_STATUS in surf.point_data and KONTAKT_STATUS in g.point_data:
            # PR8/XS1 (N100): Status ist ganzzahlig – jeder Flächenpunkt bekommt den Status des NÄCHSTEN Netzknotens. Vorher
            # wurde quadratisch zwischen den Knoten interpoliert und gerundet: zwischen „offen“ (0) und „gleitet“ (2) entstand
            # ein Saum „haftet“ (1), der nicht gerechnet war
            if aus_vl and vl.get("j") is not None:                 # RW1: Geometrie der Vorlage, Zuordnung einmal je Netz
                j = vl["j"]
            else:
                from scipy.spatial import cKDTree
                _, j = cKDTree(np.asarray(g.points, float)).query(np.asarray(surf.points, float))
                if vl is not None and vl["key"] == vkey and vl["v"] is not None:
                    vl["j"] = j
            # XS1 (N99): der Spalt steht nur an Knoten mit Gegenüber (sonst NaN) – interpoliert blieben nur Punkte übrig
            namen = [KONTAKT_STATUS, STATUS_ANZEIGE] + [n for n in g.point_data.keys() if str(n).startswith("Kontaktspalt (")]
            for nm in namen:
                if nm in g.point_data and nm in surf.point_data:
                    surf.point_data[nm] = np.asarray(g.point_data[nm], float)[j]
        if not aus_vl:
            surf = surf.compute_normals(auto_orient_normals=True, split_vertices=False)
            if vl is not None and vl["key"] == vkey and vl["v"] is not None and vl["flaeche0"] is None:
                vl["flaeche0"] = surf.copy(deep=True)               # Geometrie + Normalen der Vorlage
        base_s = np.array(surf.points, copy=True)
        base_g = np.array(g.points, copy=True)
        c = {"key": key, "grid": g, "surf": surf, "base_surf": base_s, "base_grid": base_g}
        self._praezise_cache = c
        print(f"Ergebnisfläche (Exact) aufgebaut: {surf.n_cells} Dreiecke in {time.time() - t0:.2f}s")
        return c

    @staticmethod
    def _praezise_netz_merk(pe, schluessel, bauen):
        """EF2 (N121): vom Netz allein abhängige Zuordnungen (Bauteil je Knoten, nur-starre Knoten) einmal je Ergebnis berechnen
        statt je Inkrement (61 Stellungen: 0,3 s)."""
        cache = pe.__dict__.setdefault("_ef2_netz_merk", {}) if hasattr(pe, "__dict__") else None
        if cache is None:
            return bauen()
        if schluessel not in cache:
            cache[schluessel] = bauen()
        return cache[schluessel]

    def _praezise_starr_grau(self, g):
        """KP1 (N113): Knoten, die nur zu starren Bauteilen gehören, haben keine gerechneten Spannungen, Dehnungen oder
        Kontaktwerte (CalculiX schreibt dort 0). Diese Felder dort auf NaN → neutral grau („nicht gerechnet“). Vorher hatte
        der starre Block die Farbe „0 MPa“ wie die wenig belasteten Bereiche des Hakens; ohne Kante zwischen beiden sah der
        Block in Schrägansicht so aus, als sinke er in den Haken (P18 Stellung 37: echte Überschneidung nur 0,023 mm).
        Verschiebung, Verdrehung und Temperatur bleiben (am starren Körper gerechnet)."""
        pe = self.praezise_ergebnis
        try:
            starr = [t for t, b in enumerate(pe.auftrag.bauteile) if getattr(b.werkstoff, "starr", False)]
        except AttributeError:                                       # Ergebnis ohne Auftrag (alte Datei) – wie bisher
            return
        if not starr:
            return
        nur_starr = self._praezise_netz_merk(pe, ("starr", tuple(starr)), lambda: PA.knoten_nur_starr(pe.netz, starr))
        zellen = np.isin(np.asarray(pe.netz.tet_teil), starr)        # Mittelung je Element: Zellfelder
        for daten, maske in ((g.point_data, nur_starr), (g.cell_data, zellen)):
            if not maske.any():
                continue
            for nm in list(daten.keys()):
                if str(nm).startswith(STARR_BEHALTEN) or str(nm) == ROTATION_NAME:
                    continue
                v = np.asarray(daten[nm])
                if v.ndim != 1 or v.dtype.kind != "f" or len(v) != len(maske):
                    continue
                v = v.astype(float, copy=True)
                v[maske] = np.nan
                daten[nm] = v

    def _praezise_abgeleitete_felder(self, g):
        """UA3 (U17–U19, Doku 51 § 11.10): die Größen, die der Rapid-Modus aus Voxelfeldern ableitet, am Tet10-Netz –
        Spannungsunsicherheit (Elementmittel gegen Knotenwert), Sicherheit/Auslastung (wie Q5, je Bauteil mit dessen Re/Rm) und
        Verdrehung um die Bezugsachse. `g`: Netz im Gitterrahmen (Punkte und Verschiebung schon gedreht)."""
        pe = self.praezise_ergebnis
        felder = self._praezise_felder()
        g.point_data["_part"] = self._praezise_netz_merk(pe, "teil", lambda: PA.knoten_teil(pe.netz))   # EF2: je Netz einmal
        if "nodal_stress_vm" in felder:
            ab, rel = PA.spannungsunsicherheit(pe.netz, felder["nodal_stress_vm"])
            g.point_data["Spannungsunsicherheit (MPa)"] = ab
            g.point_data["Spannungsunsicherheit (%)"] = rel
        self._praezise_festigkeit(g)
        g.point_data[ROTATION_NAME] = self._rotation_field(g, g.point_data["Verschiebung"], h=PA.mittlere_kante(pe.netz))

    def _praezise_abgeleitete_namen(self):
        """Welche abgeleiteten Größen das angezeigte Exact-Ergebnis anbietet (Festigkeit nur mit Re/Rm eines Bauteils)."""
        namen = {ROTATION_NAME}
        if "nodal_stress_vm" in self._praezise_felder():
            namen |= {"Spannungsunsicherheit (MPa)", "Spannungsunsicherheit (%)"}
            if any(re is not None for re, _s in self._safety_kennwerte(max(len(self.cad_parts), 1)).values()):
                namen |= set(SAFETY_NAMES)
        return namen

    def _praezise_festigkeit(self, netz):
        """Sicherheit gegen Fließen/Bruch und Auslastung auf `netz` (Tet10-Gitter oder seine Oberfläche) aus der dort
        vorhandenen Spannung; Bauteile ohne Kennwert bleiben ohne Feld (kein Bauteil mit Kennwert: gar kein Feld)."""
        for nm in SAFETY_NAMES:
            if nm in netz.point_data:
                netz.point_data.remove(nm)
        vm = "Spannung Von-Mises (MPa)"
        if vm not in netz.point_data or "_part" not in netz.point_data:
            return
        s1 = np.asarray(netz.point_data["Hauptspannung S1 (MPa)"], float) if "Hauptspannung S1 (MPa)" in netz.point_data else None
        part = np.rint(np.asarray(netz.point_data["_part"], float)).astype(np.int64)
        f = FF.felder(np.asarray(netz.point_data[vm], float), s1, part, self._safety_kennwerte(max(len(self.cad_parts), 1)))
        if f is not None:
            netz.point_data[SAFETY_NAMES[0]], netz.point_data[SAFETY_NAMES[1]] = f

    def _praezise_festigkeit_baum(self):
        """Festigkeit je Bauteil für den gewählten Schritt (Ergebnisbaum, Bericht): größte Vergleichsspannung der Knoten."""
        pe = self.praezise_ergebnis
        pf = self._praezise_felder()
        self._safety_summary = []
        if pe is None or "nodal_stress_vm" not in pf:
            return
        s1 = pf.get("nodal_stress_p1")
        names = self._part_names() if self.cad_parts else ["Modell"]
        self._safety_summary = FF.nachweis(np.asarray(pf["nodal_stress_vm"], float),
                                           None if s1 is None else np.asarray(s1, float), PA.knoten_teil(pe.netz),
                                           self._safety_kennwerte(max(len(self.cad_parts), 1)), names)
        for r in self._safety_summary:
            if r["re"] is not None:
                r["kennwert"] = "Rm" if r["brittle"] else "Re"

    def _praezise_visualisierung(self, val=None):
        """Wie `update_results_visualization` für das Tet10-Ergebnis: Ergebnisfläche mit Farbe, Skala und Verformung,
        Schnittvolumen für die Schnittansicht. Schnelle Pfade: nur Farbe wechseln, nur Verformung ändern."""
        scale = self.scale_spinbox.value()
        cur = self.result_combo.currentText()
        # XS1: das gewählte Inkrement gehört zum Schlüssel (vorher blieb nach der Wahl eines Inkrements (U106) das Bild des
        # Lastschritts stehen – Felder des Inkrements, Bild des Schritts)
        key = (self._praezise_version, self._praezise_lf, self._praezise_schritt, self.clip_action_btn.isChecked(),
               getattr(self, "_praezise_inkr", None))
        if self._praezise_anz_key == key and self.actors.get("results") and getattr(self, "result_surface", None) is not None:
            if cur != getattr(self, "active_scalar", None):
                if self._switch_result_scalar():
                    return
            else:
                self._messungen_bei_skalierung_loeschen()          # ME1 (N110 a): Messpunkte bleiben
                self._set_deformation_factor(scale)
                self._refresh_result_overlays()
                self.plotter.render()
                return
        if getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked():
            self.anim_btn.setChecked(False)
        # RW1: Wechsel nur des Inkrements/Schritts auf derselben Fläche (gleiches Ergebnis, gleicher Lastfall): die Messpunkte
        # (Punkt-Inspektor) hängen am Materialpunkt und bleiben, ihr Wert wird für das neue Inkrement neu gelesen; Abstands- und
        # Winkelmessungen liegen im Raum und entfallen wie bei einer neuen Überhöhung. Sonst (neues Ergebnis) alle löschen.
        vorher = self._praezise_anz_key
        gleiche_flaeche = (vorher is not None and vorher[:2] == key[:2] and bool(self.actors.get("results"))
                           and getattr(self, "result_surface", None) is not None)
        schutz = bool(getattr(self, "_mess_schutz", False))        # Erfassen/Messreihe schalten durch: nichts anfassen
        if gleiche_flaeche and not schutz:
            self._messungen_bei_skalierung_loeschen()
        elif not gleiche_flaeche:
            self.clear_measurements()
        c = self._praezise_daten_anzeige()
        surf, g = c["surf"], c["grid"]
        surf.points = c["base_surf"] + scale * np.asarray(surf.point_data["Verschiebung"])
        g.points = c["base_grid"] + scale * np.asarray(g.point_data["Verschiebung"])
        if cur not in surf.point_data:
            self.result_combo.blockSignals(True)
            self.result_combo.setCurrentText("Spannung Von-Mises (MPa)" if "Spannung Von-Mises (MPa)" in surf.point_data
                                             else "Temperatur (°C)")          # TM2: reine Wärmerechnung
            self.result_combo.blockSignals(False)
            cur = self.result_combo.currentText()
            self._sync_result_selectors()
        for act in self.actors.pop("results", []):
            self.plotter.remove_actor(act)
        self._remove_lod_actor()
        self._remove_section_cap()
        cmap_name = self._cmap_for(cur)
        anz = UN.feld_anzeigename(cur)
        kw = {"scalars": anz, "cmap": cmap_name, "show_edges": False, "smooth_shading": True,
              "interpolate_before_map": True}
        if self.use_custom_clim.isChecked():
            kw.update(clim=(self.clim_min.value(), self.clim_max.value()))
            for k_, c_ in zip(("below_color", "above_color"), FF.manuelle_grenzfarben(cur)):
                if c_:
                    kw[k_] = c_
        elif FF.farbbereich(cur) is not None:                            # Q5/UA3: Festigkeitsfelder mit fester Skala (Rot = kritisch)
            kw["clim"] = FF.farbbereich(cur)
            for k_, c_ in zip(("below_color", "above_color"), FF.farbgrenzen_farben(cur)):
                if c_:
                    kw[k_] = c_
        elif anz in surf.point_data:                                     # PR8: (fast) gleichmäßiges Feld – Skala aufspannen, sonst Rauschen
            lo, hi = surf.get_data_range(anz)
            m = max(abs(lo), abs(hi), 1e-30)
            if np.isfinite(lo) and np.isfinite(hi) and hi - lo < 1e-4 * m and cur != KONTAKT_STATUS:
                kw["clim"] = (lo - 0.5 * m, hi + 0.5 * m)
            elif cur != KONTAKT_STATUS:                                  # AB1: Einzelspitze kappt die Standardskala
                r_ = self._auto_bereich(surf, anz)
                if self._skala_spitze is not None:
                    kw["clim"] = r_
                    kw["above_color"] = FF.UEBERSCHRITTEN
        sb_extra = {}
        if self.use_custom_clim.isChecked() is False and kw.get("above_color") and FF.farbbereich(cur) is None \
                and getattr(self, "_skala_spitze", None) is not None:
            sb_extra["above_label"] = f"Spitze bis {self._skala_spitze:.4g}"
        if cur == KONTAKT_STATUS:
            # XS1 (N100): drei feste Farben und Legende offen / haftet / gleitet wie im Rapid-Modus – vorher Farbverlauf über den
            # Datenbereich (P18 Ende 0 … 0: Legende „0,00 … 0,00“; in einer Stellung blieb der Status dann grau)
            from src.fenster.ergebnis import CONTACT_STATUS_LABELS
            kw.update(clim=(-0.5, 2.5), n_colors=3, interpolate_before_map=False, nan_color="#5a5a5a",
                      annotations=CONTACT_STATUS_LABELS)
            sb_extra = {"n_labels": 0}
        self.mesh_kwargs = kw
        self.solid_result_mesh = g
        self.result_surface = surf
        self.result_cad_mode = False
        self._cad_result_cache = None
        self.warped_cad = surf
        self.active_scalar = cur
        self.cmap_name = cmap_name
        akt = self.plotter.add_mesh(surf, show_scalar_bar=True, scalar_bar_args={"title": self._bar_titel(anz), **FF.grenz_beschriftung(
            kw.get("below_color"), kw.get("above_color"), *(kw.get("clim") or (None, None))), **sb_extra}, **kw)
        self.actors["results"] = [akt]
        self._deform_factor = float(scale)
        self._apply_color_steps()
        if not self.use_custom_clim.isChecked():
            self._sync_clim_fields(FF.farbbereich(cur) or kw.get("clim") or surf.get_data_range(anz))
        self._apply_plot_text_color()
        self._build_lod_actor(surf, False)
        if self.clip_action_btn.isChecked():
            self._apply_section_view()
        if not any(self.setup_model.item(r).data() == "results" for r in range(self.setup_model.rowCount())):
            item = QStandardItem("Ergebnisse (Verformung)")
            item.setCheckable(True)
            item.setCheckState(Qt.Checked)
            item.setData("results")
            self.setup_model.appendRow(item)
        self._praezise_anz_key = key
        self._geom_key = None                     # beim Wechsel zurück in den Rapid-Modus neu aufbauen
        self._refresh_result_overlays()
        if gleiche_flaeche and not schutz and hasattr(self, "_messpunkte_werte_neu"):
            self._messpunkte_werte_neu()                  # RW1: Messpunkte mit den Werten des neuen Inkrements
        self.result_combo.setEnabled(True)
        self.plotter.render()

    def _bar_titel(self, name):
        """Titel der Farbskala; im Modus Exact mit Kennzeichnung."""
        t = bar_title(name)
        return t + " – Exact" if self._praezise_anzeige_aktiv() else t
