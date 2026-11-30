"""Bauteile, Kontakte und Werkstoff des Hauptfensters (N3, A4): Namen, Farben, Legende, Isolieren, Anzeige und
Ersetzen der Bauteile, Kontakte erkennen/anlegen/löschen, Eigenschaftsformulare, Werkstoffdialog. Wörtlich aus `main.py`
verschoben; die Klasse wird in `MainWindow` eingemischt."""
import numpy as np

from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer

from src import units as UN
from src.geometry.importer import add_part_actors, bauteil_farbe
from src.materials import bibliothek, waerme_befund
from src.physics.contact import (TYPE_LABELS as CONTACT_TYPE_LABELS, BONDED, FRICTIONLESS, FRICTIONAL, NUR_WAERME,
                                 DEFAULT_CLOSE_GAP, detect_contact_pairs, default_search_distance,
                                 suchabstand_vorschlag)
from src.ui.input_check import parse_number
from src.fenster.modellbaum import kontakt_nummer
KONTAKT_FARBE_A = "#0050ff"      # UI1 (T04): kräftiges Blau (Seite A) und Rot (Seite B) der Kontaktflächen
KONTAKT_FARBE_B = "#e60000"
from src.fenster.hilfen import (CONTACT_HELP, CONTACT_TYPES, kontakt_kraft_text, kontakt_wirkung_text, MATERIAL_DB, KONTAKT_HC_RICHTWERTE, WAERME_HC_RICHTWERTE, _anz_zahl, _eingabe_text,
                                contact_label, ue, stellen_fmt)

# UA6 (U25): Hilfetext zum Haken „Starrer Körper“ im Werkstoffdialog
STARR_TIPP = ("Das Bauteil verformt sich nicht – z. B. Gegenstück, Stempel, Auflage aus viel steiferem Werkstoff.\n"
              "Exact-Modus: das Bauteil wird als starrer Körper gerechnet (keine Spannungen darin, Rechnung\n"
              "kleiner); Lager auf seinen Flächen halten es als Ganzes. Mit Kontakt wird es die Gegenseite.\n"
              "Rapid-Modus: mit 1000-fachem E-Modul gerechnet (gleiches Ergebnis, Spannungen darin nicht aussagekräftig).")


def _umbruch(text, schmal=True):
    """WB1 (N73): Beschriftung im Eigenschaftsfeld, die in der schmalen Seitenleiste umbricht statt abgeschnitten zu werden.
    `schmal`: Beschriftung vor einem Eingabefeld (Spalte schmal halten, die Felder bleiben breit); False = ganze Zeile."""
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    if schmal:
        lbl.setMaximumWidth(140)
    return lbl


class BauteileMixin:
    def _eindeutiger_bauteilname(self, name, stem=""):
        """Bauteilname, der unter den geladenen Bauteilen noch nicht vorkommt: erst „<Datei>: <Name>“, dann „ (2)“ …"""
        name = str(name or "").strip() or "Bauteil"
        belegt = {str(q.get("name")) for q in self.cad_parts}
        if name in belegt and stem and not name.startswith(stem):
            name = f"{stem}: {name}"
        kandidat, n = name, 1
        while kandidat in belegt:
            n += 1
            kandidat = f"{name} ({n})"
        return kandidat

    def _apply_part_names(self, namen):
        """Gespeicherte Bauteilnamen übernehmen (Projekt laden), wenn die Anzahl zur Datei passt: STEP-Labels haben
        Leerzeichen und Umlaute verloren. Baumeinträge und Tooltips folgen."""
        if not namen or len(namen) != len(self.cad_parts):
            return
        for i, (p, n) in enumerate(zip(self.cad_parts, namen)):
            n = str(n).strip()
            if not n or n == p.get("name"):
                continue
            it = self._part_item(i)
            zus = p.get("aus_stl")
            p["name"] = n
            if it is not None:
                it.setText(n + (f" ({zus})" if zus else ""))
                tip = it.toolTip().split("\n")
                it.setToolTip("\n".join([n] + tip[1:]))

    def _part_item(self, idx):
        """Baumeintrag des Bauteils idx (Daten „part_<idx>“) oder None."""
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == f"part_{idx}":
                return it
        return None

    def _part_color(self, idx):
        """Farbe des Bauteils: Wahl des Nutzers, sonst automatisch (Baugruppe: Palette, ein Bauteil: Hellgrau)."""
        return self.part_colors.get(idx) or bauteil_farbe(idx, len(self.cad_parts))

    def _apply_part_colors(self):
        """Flächenfarbe und Farbfeld im Baum für alle Bauteile setzen (nach Import, Farbwahl, Laden)."""
        from PySide6.QtGui import QColor, QIcon, QPixmap
        acts = self.actors.get("cad", [])
        for i in range(len(self.cad_parts)):
            farbe = self._part_color(i)
            if 2 * i < len(acts):
                acts[2 * i].prop.color = farbe
            it = self._part_item(i)
            if it is not None:
                pm = QPixmap(14, 14)
                pm.fill(QColor(farbe))
                it.setIcon(QIcon(pm))
        self._bauteil_legende_aktualisieren()
        if hasattr(self, "plotter"):
            self.plotter.render()

    def _bauteil_legende_aktualisieren(self, *_):
        """U11: Legende „Farbe – Bauteilname“ links unten im 3D-Fenster (Setup, ab zwei Bauteilen). In der Auswertung
        färbt das Ergebnis die Fläche, dort entfällt sie."""
        lab = getattr(self, "bauteil_legende", None)
        if lab is None:
            lab = self.bauteil_legende = QLabel(self.plotter.interactor)
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            lab.setStyleSheet("background: rgba(30,30,30,150); color: white; padding: 6px 8px; border-radius: 4px;")
        n = len(self.cad_parts)
        bc_zeilen = self._bc_legende_zeilen()
        zeigen = (n > 1 or bool(bc_zeilen)) and getattr(self, "tabs", None) is not None and self.tabs.currentIndex() == 0
        if not zeigen:
            lab.hide()
            return
        zeilen = ([f'<span style="color:{self._part_color(i)}">&#9632;</span> {self.cad_parts[i].get("name", "")}'
                   for i in range(n)] if n > 1 else [])
        if bc_zeilen:                                  # TB2 (N56): Farben der Randbedingungen wie Bauteilfarben erklären
            zeilen += ([""] if zeilen else []) + bc_zeilen
        lab.setText("<br>".join(zeilen))
        lab.adjustSize()
        lab.move(10, max(10, self.plotter.interactor.height() - lab.height() - 10))
        lab.show()
        lab.raise_()

    # Farben der Randbedingungen im 3D-Bild (randbedingungen.py): Lager und Verschiebung grün, Last rot, Wärme violett; die
    # Flächenauswahl ist orange (TB2, N56: Wärme war vorher dunkelorange und sah wie eine Auswahl aus)
    BC_FARBEN = {"support": "green", "force": "red", "thermal": "#b44bf0", "auswahl": "orange"}

    def _bc_legende_zeilen(self):
        """TB2 (N56): Legendenzeilen der im Modell vorkommenden Randbedingungsarten (und der aktuellen Flächenauswahl)."""
        arten = {b.get("type") for b in self.bcs if b.get("active", True)}
        eintraege = []
        if arten & {"support", "displacement"}:
            eintraege.append(("support", "Lager / Verschiebung"))
        if "force" in arten:
            eintraege.append(("force", "Last"))
        if "thermal" in arten:
            eintraege.append(("thermal", "Wärme (Randbedingung)"))
        if getattr(self, "selected_faces", None):
            eintraege.append(("auswahl", "ausgewählte Fläche"))
        return [f'<span style="color:{self.BC_FARBEN[k]}">&#9632;</span> {t}' for k, t in eintraege]

    def bauteil_isolieren(self, idx):
        """U11: nur Bauteil idx zeigen (Haken der übrigen weg) bzw. mit None alle Bauteile wieder zeigen."""
        for i in range(len(self.cad_parts)):
            it = self._part_item(i)
            if it is not None:
                it.setCheckState(Qt.Checked if idx is None or i == idx else Qt.Unchecked)
        self._apply_cad_visibility()
        self.plotter.render()

    def _apply_cad_visibility(self):
        """Sichtbarkeit der Bauteil-Actors: Haken des Baumeintrags UND Deckkraft > 0 (Fläche und Kanten je Bauteil)."""
        standard = self._cad_soll_sichtbar() if hasattr(self, "_reiter") else True     # Reiter 5–7 mit Ergebnis: Geometrie aus
        for i, act in enumerate(self.actors.get("cad", [])):
            it = self._part_item(i // 2)
            haken = it is None or it.checkState() == Qt.Checked
            act.SetVisibility(haken and standard and act.GetProperty().GetOpacity() > 0)

    def _add_part_display(self, p, idx, row=None, tooltip="", zusatz=""):
        """Bauteil anzeigen (Fläche + Kanten) und im Modellbaum eintragen – EIN Eintrag je Bauteil: Name, Farbfeld,
        Haken (ein-/ausblenden), Auswahl zeigt die Eigenschaften (Farbe, Werkstoff, Kontakte)."""
        a_s, a_e = add_part_actors(self.plotter, p["mesh"], self._part_color(idx))
        self.actors.setdefault("cad", []).extend([a_s, a_e])
        if self.clip_action_btn.isChecked():
            a_s.mapper.AddClippingPlane(self.clip_plane)
            a_e.mapper.AddClippingPlane(self.clip_plane)
        item = QStandardItem(p["name"] + (f" ({zusatz})" if zusatz else ""))
        item.setCheckable(True)
        item.setCheckState(Qt.Checked)
        item.setData(f"part_{idx}")
        tip = [str(p["name"])]
        if tooltip:
            tip.append(str(tooltip))
        if zusatz:
            tip.append("Aus einem Netz (STL/OBJ) erzeugt: " + zusatz)
        item.setToolTip("\n".join(tip))
        if row is None:
            # hinter das letzte Bauteil (nicht hinter „Gitter“ o. ä.), sonst ans Ende
            letzte = max((r for r in range(self.setup_model.rowCount())
                          if self.setup_model.item(r, 0) is not None
                          and str(self.setup_model.item(r, 0).data() or "").startswith("part_")), default=-1)
            if letzte >= 0:
                self.setup_model.insertRow(letzte + 1, item)
            else:
                self.setup_model.appendRow(item)
        else:
            self.setup_model.insertRow(row, item)
        return item

    def _replace_parts(self, parts):
        """Bauteile tauschen (Anzeige, Baum), Randbedingungen bleiben (ihre Flächen liegen als Netz vor)."""
        for a in self.actors.pop("cad", []):
            self.plotter.remove_actor(a)
        rows = [r for r in range(self.setup_model.rowCount()) if self.setup_model.item(r, 0) is not None
                and str(self.setup_model.item(r, 0).data() or "").startswith("part_")]
        first = rows[0] if rows else 0
        for r in reversed(rows):
            self.setup_model.removeRow(r)
        self.cad_parts = list(parts)
        for i, p in enumerate(self.cad_parts):
            self._add_part_display(p, i, first + i)
        self._apply_part_colors()
        self._face_idx_cache = None
        self.last_hovered_face = None
        if getattr(self, "bbox_btn", None) is not None and self.bbox_btn.isChecked():
            self._update_bbox()

    # ------------------------------------------------------------------ Baugruppe: Werkstoffe und Kontakte
    def _part_names(self):
        return [p.get("name") or f"Bauteil_{i + 1}" for i, p in enumerate(self.cad_parts)]

    def _namen_lesbar(self, text):
        """N58: Meldungen nennen die Namen aus dem Modellbaum. Steht in einem Text noch ein Standardname („Bauteil_1“,
        „Bauteil 2“ – Rechenkern, gespeicherte Rechnung), wird er durch den Namen des Bauteils mit dieser Nummer ersetzt."""
        import re
        namen = [str(p.get("name") or "").strip() for p in self.cad_parts]

        def ersatz(m):
            i = int(m.group(1)) - 1
            return namen[i] if 0 <= i < len(namen) and namen[i] else m.group(0)
        return re.sub(r"Bauteil[_ ](\d+)", ersatz, str(text))

    def _part_material(self, i):
        return self.part_materials.get(i) or self.material

    # ------------------------------------------------------------------ Temperaturänderung ΔT je Bauteil (W2, Doku 47)
    def _temperatur_bc(self, pi):
        """Temperatur-Randbedingung (Lastfall-unabhängig angelegt) des Bauteils pi oder None."""
        return next((b for b in self.bcs if b.get("type") == "temperature" and b.get("part_idx") == pi), None)

    def _temperatur_zeilen_sync(self):
        """Zeilen „Temperatur [ΔT = …]“ im Modellbaum aus den Randbedingungen herstellen: fehlende anlegen, überzählige
        entfernen, Texte erneuern (Bauteilname). Schlüssel beginnen mit „bc_“, damit Haken (aktiv), Löschen und
        Rückgängig wie bei den übrigen Randbedingungen greifen."""
        if not hasattr(self, "setup_model"):
            return
        from src.bc_arten import temperatur_bc
        from src.fenster.hilfen import bc_tree_label
        namen = self._part_names()
        keys = set()
        for b in self.bcs:
            if b.get("type") != "temperature":
                continue
            if not str(b.get("key", "")).startswith("bc_"):
                b["key"] = "bc_" + str(b.get("key") or f"temperatur_{b.get('part_idx')}")
            p = b.get("part_idx")
            wo = "alle Bauteile" if p is None else (namen[p] if 0 <= p < len(namen) else f"Bauteil {p + 1}")
            b["display"] = f"ΔT = {float(b.get('value') or 0.0):g} K ({wo})"
            keys.add(b["key"])
        vorhanden = set()
        for row in range(self.setup_model.rowCount() - 1, -1, -1):
            it = self.setup_model.item(row, 0)
            d = str(it.data() or "") if it is not None else ""
            if d.startswith("bc_temperatur_"):
                if d not in keys or d in vorhanden:
                    self.setup_model.removeRow(row)
                else:
                    vorhanden.add(d)
        for b in self.bcs:
            if b.get("type") != "temperature":
                continue
            text = bc_tree_label("temperature", b["display"])
            if b["key"] in vorhanden:
                for row in range(self.setup_model.rowCount()):
                    it = self.setup_model.item(row, 0)
                    if it is not None and it.data() == b["key"] and it.text() != text:
                        it.setText(text)
                continue
            it = QStandardItem(text)
            it.setCheckable(True)
            it.setCheckState(Qt.Checked if b.get("active", True) else Qt.Unchecked)
            it.setData(b["key"])
            self.setup_model.appendRow(it)
            if not b.get("active", True):
                self._style_bc_item(it, False)

    def setze_bauteil_temperatur(self, pi, dT):
        """ΔT (K) für Bauteil pi setzen (Oberfläche); 0 entfernt die Angabe. Rückgängig über _mark_results_stale."""
        from src.bc_arten import temperatur_bc
        dT = float(dT)
        bc = self._temperatur_bc(pi)
        if (bc is None and dT == 0.0) or (bc is not None and float(bc["value"]) == dT):
            return False
        if dT == 0.0:
            self.bcs = [b for b in self.bcs if b is not bc]
        elif bc is None:
            self.bcs.append(temperatur_bc(pi, dT, key=f"bc_temperatur_{pi}"))
        else:
            bc["value"] = dT
        self._temperatur_zeilen_sync()
        self._mark_results_stale("Temperaturänderung ΔT geändert")
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        self.statusBar().showMessage(f"{self._part_names()[pi]}: " + (f"ΔT = {dT:g} K" if dT != 0.0 else "keine Temperaturänderung")
                                     + ("" if dT == 0.0 or self._part_material(pi).get("alpha") else
                                        " – Werkstoff ohne Wärmeausdehnungskoeffizient α (Werkstoff ändern)!"))
        return True

    def on_temperatur_aendern(self, pi):
        """Rechtsklick „Temperatur ändern …“ am Bauteil: ΔT in K abfragen."""
        from PySide6.QtWidgets import QInputDialog
        bc = self._temperatur_bc(pi)
        aktuell = float(bc["value"]) if bc is not None else 0.0
        wert, ok = QInputDialog.getDouble(self, "Temperatur ändern",
                                          f"Temperaturänderung ΔT des ganzen Bauteils gegenüber dem spannungsfreien Zustand (K) für "
                                          f"{self._part_names()[pi]}:", aktuell, -2000.0, 5000.0, 3)
        if ok:
            self.setze_bauteil_temperatur(pi, wert)
            self._show_part_properties_refresh(pi)

    def _contact_meshes(self):
        """Fein tessellierte Netze der Bauteile mit Kontakt (einmal je Bauteil, im Bauteil zwischengespeichert).
        VB1: als Platzhalter – vernetzt wird erst, wenn die Kontaktgeometrie das ganze Bauteil braucht (mit gewählten
        Flächen und ohne großes Gleiten nie; Zahnrad-Prüfpaar 20–30 s gespart), dann alle Bauteile zugleich in Hilfsprozessen
        (src/geometry/fein_netz.py, gleiches Netz wie importer.fine_part_mesh)."""
        if len(self.cad_parts) < 2 or not self.contacts:
            return None
        from src.geometry.fein_netz import netze_bei_bedarf
        used = {c["part_a"] for c in self.contacts} | {c["part_b"] for c in self.contacts}
        return netze_bei_bedarf(self.cad_parts, used)

    def _refresh_contact_items(self):
        """Kontakt-Einträge im Setup-Baum neu aufbauen. KB2 (N22): jeder Kontakt steht unter BEIDEN Bauteilen – `contact_<i>`
        unter Bauteil A, `kontaktref_<i>` unter Bauteil B (dieselben Daten, Klick wählt denselben Kontakt)."""
        for row in range(self.setup_model.rowCount() - 1, -1, -1):
            if kontakt_nummer(self.setup_model.item(row).data()) is not None:
                self.setup_model.removeRow(row)
        names = self._part_names()
        for i, c in enumerate(self.contacts):
            for schluessel in (f"contact_{i}", f"kontaktref_{i}"):
                item = QStandardItem(contact_label(c, names))
                item.setEditable(False)
                item.setData(schluessel)
                self.setup_model.appendRow(item)

    def _kontakt_zeilen_text(self, ci):
        """KB2: Text beider Baumzeilen des Kontakts ci nachführen (nach Änderung der Art im Eigenschaftsfeld)."""
        if not (0 <= ci < len(self.contacts)):
            return
        text = contact_label(self.contacts[ci], self._part_names())
        for row in range(self.setup_model.rowCount()):
            it = self.setup_model.item(row)
            if it is not None and kontakt_nummer(it.data()) == ci:
                it.setText(text)

    def _detect_contacts(self, report=True):
        """Berührende Bauteile erkennen; bestehende Kontakte (Art, μ …) bleiben erhalten, neue: Verbund."""
        if len(self.cad_parts) < 2:
            self.contacts = []
            self._refresh_contact_items()
            return 0
        meshes = [p["mesh"] for p in self.cad_parts]
        search = default_search_distance(meshes)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            pairs = detect_contact_pairs(meshes, search)
        except Exception as e:
            import traceback
            traceback.print_exc()
            QApplication.restoreOverrideCursor()
            if report:
                QMessageBox.warning(self, "Kontakte", f"Kontakterkennung fehlgeschlagen:\n{e}")
            return 0
        QApplication.restoreOverrideCursor()
        have = {(min(c["part_a"], c["part_b"]), max(c["part_a"], c["part_b"])) for c in self.contacts}
        new = 0
        namen_neu = []
        names = self._part_names()
        vergessen = getattr(self, "_geloeschte_kontakte", None) or set()
        n_vergessen = 0
        for pr in pairs:
            key = (pr["part_a"], pr["part_b"])
            if key in have:
                continue
            if (min(key), max(key)) in vergessen:            # KB1: vom Nutzer gelöscht – nicht wieder anlegen
                n_vergessen += 1
                continue
            self.contacts.append({"part_a": pr["part_a"], "part_b": pr["part_b"], "type": BONDED, "mu": 0.2,
                                  "search": round(search, 4), "close_gap": DEFAULT_CLOSE_GAP})
            new += 1
            namen_neu.append(f"{names[pr['part_a']]} ↔ {names[pr['part_b']]}" if max(key) < len(names) else str(key))
        if new:
            self._mark_results_stale("Kontakte geändert")
        self._refresh_contact_items()
        msg = (f"Kontakterkennung: {len(pairs)} berührende Bauteilpaare (Suchabstand {ue(search, 'L', '.3f')}), "
               f"{new} neue Kontakte (Verbund)" + (": " + ", ".join(namen_neu[:6]) + (" …" if len(namen_neu) > 6 else "")
                                                  if namen_neu else "") + "."
               + (f" {n_vergessen} gelöschte Kontakte bleiben gelöscht (wieder anlegen: Flächen wählen, „Kontakt anlegen“)."
                  if n_vergessen else ""))
        if namen_neu:
            # KB1 (N27): automatisch angelegte Kontakte nie still – auch beim Hinzufügen eines Bauteils (report=False)
            print("Neue Kontakte (Verbund, automatisch erkannt): " + ", ".join(namen_neu))
            self._kb1_auto_kontakte = list(namen_neu)
        self.statusBar().showMessage(msg)
        if report:
            QMessageBox.information(self, "Kontakte", msg + "\n\nArt, Reibwert und Suchabstand im Baum ändern "
                                    "(Kontakt anklicken).")
        return new

    def on_add_contact(self):
        """Kontakt anlegen als Bedienfenster (BF2, UA6/U26): Fenster zuerst; dann Flächen von Körper A wählen und mit Strg + Klick
        Flächen von Körper B dazu – die gewählten Flächen werden die Kontaktflächen (Exact-Modus; im Kontakt änderbar). Gibt es
        den Kontakt schon, bekommt er diese Flächen. Ohne Auswahl: Knopf „Alle berührenden erkennen“."""
        if len(self.cad_parts) < 2:
            QMessageBox.information(self, "Kontakt", "Kontakte gibt es nur in Baugruppen (mindestens zwei Bauteile).")
            return None
        dialog = self._bf_oeffnen("kontakt", "Kontakt anlegen", breite=420)
        lay = dialog.form
        hilfe = QLabel("Fläche(n) von Körper A im 3D-Bild anklicken, dann mit Strg + Klick die Gegenfläche(n) von Körper B "
                       "dazuwählen. Gibt es zwischen den beiden Körpern schon einen Kontakt, kommen die Flächen dazu.")
        hilfe.setWordWrap(True)
        hilfe.setStyleSheet("color: #909090;")
        lay.addRow(hilfe)
        art_combo = QComboBox()
        art_combo.addItems([CONTACT_TYPE_LABELS[t] for t in CONTACT_TYPES])
        art_combo.setCurrentIndex(CONTACT_TYPES.index(BONDED))
        art_combo.setToolTip("Art des neuen Kontakts (kann im Kontakt jederzeit geändert werden). " + CONTACT_HELP[BONDED])
        lay.addRow("Art:", art_combo)
        auto_btn = QPushButton("Alle berührenden Bauteile automatisch erkennen")
        auto_btn.setToolTip("Ohne Flächenwahl: das Programm sucht alle Bauteile, die sich berühren, und legt Verbund-Kontakte an.")
        auto_btn.clicked.connect(lambda *_: (self._detect_contacts(report=True), dialog.schliessen()))
        lay.addRow(auto_btn)
        names = self._part_names()

        def auswahl_live():
            teile = []
            for f_ in self.selected_faces:
                if f_.get("part_idx") is not None and f_["part_idx"] not in teile:
                    teile.append(f_["part_idx"])
            if not teile:
                dialog.set_auswahl("Flächen: noch keine – bitte Körper A im 3D-Bild anklicken", None, None)
            elif len(teile) == 1:
                n_ = len(self.selected_faces)
                dialog.set_auswahl(f"Körper A: „{names[teile[0]]}“ – {n_} Fläche(n). Jetzt mit Strg + Klick Körper B dazuwählen.",
                                   "leeren", self.clear_selection)
            elif len(teile) == 2:
                na = sum(1 for f_ in self.selected_faces if f_.get("part_idx") == teile[0])
                dialog.set_auswahl(f"Körper A: „{names[teile[0]]}“ ({na}) ↔ Körper B: „{names[teile[1]]}“ "
                                   f"({len(self.selected_faces) - na}) – bereit zum Anlegen.", "leeren", self.clear_selection)
            else:
                dialog.set_auswahl(f"Flächen von {len(teile)} Bauteilen gewählt – es müssen genau zwei sein.", "leeren",
                                   self.clear_selection)
            dialog.flaechen_noetig(lambda: len(teile) == 2)
        dialog.bei_auswahl = auswahl_live

        def uebernehmen():
            r = self._kontakt_aus_auswahl(dialog.melden, CONTACT_TYPES[art_combo.currentIndex()])
            return r is not False
        dialog.uebernehmen_setzen(uebernehmen)
        return self._bf_zeigen(dialog)

    def _kontakt_aus_auswahl(self, melden=None, art=BONDED):
        """Kontakt aus der gewählten Fläche anlegen bzw. Flächen zu einem bestehenden Kontakt dazunehmen (Logik von UA6/KB2).
        `melden(text)`: Hinweise (Standard: Meldungsfenster). Rückgabe: False bei Hinweis ohne Änderung, sonst True."""
        if melden is None:
            melden = lambda t: QMessageBox.information(self, "Kontakt", t)         # noqa: E731
        parts = []                                       # Bauteile in der Reihenfolge der Wahl: zuerst A, dann B
        for f in self.selected_faces:
            if f.get("part_idx") is not None and f["part_idx"] not in parts:
                parts.append(f["part_idx"])
        if not parts:
            melden("Bitte zuerst Flächen im 3D-Bild anklicken: Körper A, dann mit Strg + Klick Körper B – oder den Knopf "
                   "„Alle berührenden Bauteile automatisch erkennen“ drücken.")
            return False
        names = self._part_names()
        if len(parts) == 1:
            melden(f"Körper A: „{names[parts[0]]}“ – {len(self.selected_faces)} Fläche(n) gewählt. Jetzt mit Strg + Klick "
                   "die Gegenfläche(n) von Körper B dazuwählen.")
            return False
        if len(parts) != 2:
            melden("Bitte Flächen von genau ZWEI Bauteilen wählen: erst Körper A, dann mit Strg + Klick Körper B.")
            return False
        a, b = parts
        fa = [f["hash"] for f in self.selected_faces if f.get("part_idx") == a]
        fb = [f["hash"] for f in self.selected_faces if f.get("part_idx") == b]
        idx = next((i for i, c in enumerate(self.contacts) if {c["part_a"], c["part_b"]} == {a, b}), None)
        meldung = ""
        (getattr(self, "_geloeschte_kontakte", None) or set()).discard((min(a, b), max(a, b)))   # KB1: von Hand wieder angelegt
        if idx is None:
            meshes = [p["mesh"] for p in self.cad_parts]
            # KT3 (N84/N89): Suchabstand aus dem gemessenen Abstand der gewählten Flächen – der Standard (0,5 % der Baugruppe)
            # fand am Schnapphaken (Startabstand 0,173 mm) keine Fläche, der Kontakt war wirkungslos
            such = suchabstand_vorschlag(self._kontaktflaechen_abstand(a, fa, b, fb), default_search_distance(meshes))
            self.contacts.append({"part_a": a, "part_b": b, "type": art, "mu": 0.2,
                                  "search": such, "close_gap": DEFAULT_CLOSE_GAP,
                                  "faces_a": fa, "faces_b": fb})
            idx = len(self.contacts) - 1
            self._mark_results_stale("Kontakt hinzugefügt")
            self._refresh_contact_items()
        else:
            # KB2 (N21): zwischen diesen Bauteilen gibt es schon einen Kontakt – die Flächen kommen DAZU (kein zweiter Eintrag).
            # Rückfrage nur, wenn seine Art von der des neuen Kontakts (Verbund) abweicht.
            c = self.contacts[idx]
            if c.get("type", BONDED) != BONDED:
                art_ = CONTACT_TYPE_LABELS.get(c.get("type"), str(c.get("type")))
                if QMessageBox.question(
                        self, "Kontakt", f"Zwischen „{names[a]}“ und „{names[b]}“ gibt es schon einen Kontakt der Art „{art_}“.\n\n"
                        f"Die gewählten Flächen kommen zu diesem Kontakt dazu; die Art bleibt „{art_}“.\n"
                        "Wollen Sie das?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
                    return False
            neu_a, neu_b = (fa, fb) if c["part_a"] == a else (fb, fa)
            alt_a, alt_b = list(c.get("faces_a") or []), list(c.get("faces_b") or [])
            if alt_a or alt_b:                                   # schon von Hand gewählte Flächen: dazunehmen
                dazu = [h for h in neu_a if h not in alt_a] + [h for h in neu_b if h not in alt_b]
                c["faces_a"] = alt_a + [h for h in neu_a if h not in alt_a]
                c["faces_b"] = alt_b + [h for h in neu_b if h not in alt_b]
                meldung = (
                    f"Kontakt „{names[c['part_a']]} ↔ {names[c['part_b']]}“: {len(dazu)} Fläche(n) dazugenommen "
                    f"(jetzt {len(c['faces_a'])} + {len(c['faces_b'])}).")
            else:                                                # bisher automatisch: die gewählten Flächen werden die Kontaktflächen
                c["faces_a"], c["faces_b"] = neu_a, neu_b
                meldung = (
                    f"Kontakt „{names[c['part_a']]} ↔ {names[c['part_b']]}“: Kontaktflächen von Hand gewählt "
                    f"({len(neu_a)} + {len(neu_b)}).")
            c.pop("flaechen_fehlen", None)
            # KT3 (N89): liegen die Flächen weiter auseinander als der Suchabstand, fände die Rechnung dort nichts – dann
            # den Suchabstand auf den Vorschlag anheben (nie verkleinern: ältere Projekte behalten ihren Wert)
            such_alt = float(c.get("search") or 0.0) or default_search_distance([p["mesh"] for p in self.cad_parts])
            abst = self._kontaktflaechen_abstand(c["part_a"], c["faces_a"], c["part_b"], c["faces_b"])
            if abst is not None and abst >= such_alt:
                c["search"] = suchabstand_vorschlag(abst, such_alt)
                meldung += (f" Suchabstand {ue(such_alt, 'L', '.3g')} → {ue(c['search'], 'L', '.3g')} (die Flächen liegen "
                            f"{ue(abst, 'L', '.3g')} auseinander).")
            self._mark_results_stale("Kontaktflächen geändert")
        self.clear_selection()
        self.setup_tree.clearSelection()                 # Eigenschaftsfeld neu aufbauen, auch wenn der Kontakt schon gewählt war
        for row in range(self.setup_model.rowCount()):
            if self.setup_model.item(row).data() == f"contact_{idx}":
                self.setup_tree.setCurrentIndex(self.setup_model.index(row, 0))
                break
        if meldung:
            self.statusBar().showMessage(meldung)
        return True

    def _delete_contact(self, ci):
        self._delete_contacts([ci])

    def _delete_contacts(self, indizes):
        """Kontakte mit diesen Nummern löschen (KB2/N28: viele auf einmal, EINE Änderung für „Rückgängig“). Rückgabe: Zahl."""
        nummern = sorted({int(i) for i in indizes if 0 <= int(i) < len(self.contacts)}, reverse=True)
        if not nummern:
            return 0
        # KB1 (Anwender: „gelöschte Kontakte sollen gelöscht und vergessen sein“): das Bauteilpaar merken – die
        # automatische Kontakterkennung (Bauteil hinzufügen, „Kontakte erkennen“) legt ihn nicht wieder an
        vergessen = self.__dict__.setdefault("_geloeschte_kontakte", set())
        for ci in nummern:
            c_weg = self.contacts[ci]
            vergessen.add((min(int(c_weg["part_a"]), int(c_weg["part_b"])), max(int(c_weg["part_a"]), int(c_weg["part_b"]))))
            del self.contacts[ci]
        self._bf_schliessen_name("kontakt")               # BF2: Änderungsfenster eines Kontakts (Nummern verschieben sich)
        self._mark_results_stale("Kontakt gelöscht" if len(nummern) == 1 else f"{len(nummern)} Kontakte gelöscht")
        self._clear_contact_highlight()
        self._refresh_contact_items()
        self.statusBar().showMessage("Kontakt gelöscht – die Bauteile sind dort nicht mehr verbunden." if len(nummern) == 1
                                     else f"{len(nummern)} Kontakte gelöscht – die Bauteile sind dort nicht mehr verbunden.")
        self._kontaktergebnis_bereinigen()
        return len(nummern)

    def _kontaktergebnis_bereinigen(self):
        """KB1 (N27): Kontaktdruck/-status gelöschter Kontakte aus dem (veralteten) Ergebnis nehmen – sonst zeigt die
        Anzeige Kontaktdruck an Stellen, an denen kein Kontakt mehr definiert ist (Prüfbaugruppe: 15 700 MPa)."""
        from src.physics.contact import kontaktergebnis_filtern
        vm = None
        try:
            vm = self.actors["voxel"][0].mapper.GetInput() if self.actors.get("voxel") else None
        except Exception:                                    # noqa: BLE001
            vm = None
        weg = 0
        for res in [getattr(self, "computed_results", None)] + list((getattr(self, "load_case_results", None) or {}).values()):
            if isinstance(res, dict):
                weg += kontaktergebnis_filtern(res, self.contacts, voxel_mesh=vm, h=getattr(self, "pitch", None) or 1.0)
        if weg and getattr(self, "computed_results", None) is not None:
            self._result_version = getattr(self, "_result_version", 0) + 1
            try:
                self.update_results_visualization()
            except Exception as e:                           # noqa: BLE001 – Anzeige, Ergebnis ist schon bereinigt
                print(f"Ergebnisanzeige nach dem Löschen des Kontakts nicht erneuert: {e}")
            print(f"Kontaktergebnis: {weg} Punkte gelöschter Kontakte entfernt")

    # ------------------------------------------------------------------ Bauteile löschen (KB2, Anwenderwunsch)
    @staticmethod
    def _bc_eintraege(bc):
        """Flächeneinträge (Fläche, Netz, Hash, Bauteil) einer Randbedingung; leer bei Randbedingungen ohne Fläche."""
        return list(bc.get("face_entries") or [])

    def _bauteil_anhang(self, weg):
        """KB2: was an den Bauteilen `weg` (Indizes) hängt und mit ihnen verschwindet: Kontakte (Nummern), Randbedingungen,
        die NUR auf diesen Bauteilen liegen (`bc_ganz`), und solche, die Flächen auch auf anderen Bauteilen haben und nur
        ihren Anteil verlieren (`bc_teil`), sowie die Bauteile mit eigenem Werkstoff."""
        weg = set(weg)
        kontakte = [i for i, c in enumerate(self.contacts) if int(c["part_a"]) in weg or int(c["part_b"]) in weg]
        ganz, teil = [], []
        for bc in self.bcs:
            if bc.get("type") == "temperature":
                if bc.get("part_idx") in weg:
                    ganz.append(bc)
                continue
            ein = self._bc_eintraege(bc)
            if not ein:
                continue
            bleibt = [e for e in ein if e.get("part_idx") not in weg]
            if not bleibt:
                ganz.append(bc)
            elif len(bleibt) < len(ein):
                teil.append(bc)
        return {"kontakte": kontakte, "bc_ganz": ganz, "bc_teil": teil,
                "werkstoff": sorted(i for i in weg if i in self.part_materials)}

    def _bauteile_entfernen(self, loeschen):
        """KB2: Bauteile mit diesen Nummern löschen – samt allem, was an ihnen hängt: Kontakte, Randbedingungen auf ihren Flächen
        (Lager, Lasten, Wärme; bei Randbedingungen auch auf anderen Bauteilen nur der Anteil), Werkstoff und Farbe, Rolle in
        der Topologie. Die übrigen Bauteile werden neu nummeriert. Das Ergebnis und das Voxelnetz gelten nicht mehr (wie bei
        jeder Geometrieänderung: verworfen, ein vorhandenes Netz wird neu erzeugt). Gehört in einen Geometrieschritt
        (`_ru_geometrieschritt`), damit „Rückgängig“ es als einen Schritt zurücknimmt. Rückgabe: True, wenn gelöscht."""
        n = len(self.cad_parts)
        weg = sorted({int(i) for i in loeschen if 0 <= int(i) < n})
        if not weg or len(weg) >= n:
            return False
        rest = [i for i in range(n) if i not in weg]
        nr = {alt: neu for neu, alt in enumerate(rest)}
        namen = [str(self.cad_parts[i].get("name", "")) for i in weg]
        # Randbedingungen umnummerieren (Kopien: die Zustände in „Rückgängig“ halten die alten Einträge)
        flaechen, bcs_neu = {}, []
        for bd in self._collect_project_data("")["bcs"]:
            bc = next((b for b in self.bcs if b.get("key") == bd.get("key")), None)
            if bd.get("type") == "temperature":
                p = bd.get("part_idx")
                if p is None or p in nr:
                    neu_bd = {**bd, "part_idx": nr.get(p, p)}
                    if p is not None and str(bd.get("key")) == f"bc_temperatur_{p}":      # Schlüssel folgt der Bauteilnummer
                        neu_bd["key"] = f"bc_temperatur_{nr[p]}"
                    bcs_neu.append(neu_bd)
                continue
            ein = self._bc_eintraege(bc) if bc is not None else []
            if not ein:
                bcs_neu.append(bd)
                continue
            bleibt = [{**e, "part_idx": nr.get(e.get("part_idx"), e.get("part_idx"))} for e in ein
                      if e.get("part_idx") is None or e.get("part_idx") in nr]
            if bleibt:
                flaechen[bd["key"]] = bleibt
                bcs_neu.append(bd)
        kontakte = [{**c, "part_a": nr[int(c["part_a"])], "part_b": nr[int(c["part_b"])]} for c in self.contacts
                    if int(c["part_a"]) in nr and int(c["part_b"]) in nr]
        vergessen = {(min(nr[a], nr[b]), max(nr[a], nr[b])) for a, b in (getattr(self, "_geloeschte_kontakte", None) or set())
                     if a in nr and b in nr}
        tb = getattr(self, "topologie_baugruppe", None)
        if tb:
            tb = dict(tb)
            if tb.get("rollen") is not None:
                tb["rollen"] = [r for i, r in enumerate(tb["rollen"]) if i in nr]
            if tb.get("wand") is not None:
                tb["wand"] = [{**w, "teil": nr[w["teil"]]} if isinstance(w.get("teil"), int) else w
                              for w in tb["wand"] if not isinstance(w.get("teil"), int) or w["teil"] in nr]
        # Das Modell als STEP ohne die gelöschten Bauteile ablegen (wie „Geometrie anpassen“): Speichern kopiert es in den
        # Projektordner, der Exact-Modus liest es – sonst käme mit der alten Datei jedes gelöschte Bauteil zurück
        import datetime
        import os
        import tempfile
        from src.geometry.importer import export_step_parts
        parts_neu = [self.cad_parts[i] for i in rest]
        out_dir = os.path.join(tempfile.gettempdir(), "fem_geometrie_anpassung")
        try:
            os.makedirs(out_dir, exist_ok=True)
            stem = os.path.splitext(os.path.basename(self.cad_path or "modell"))[0]
            datei = os.path.join(out_dir, f"{stem}_ohne_bauteil_{datetime.datetime.now():%Y%m%d_%H%M%S}.stp")
            export_step_parts(parts_neu, datei, R=self._grid_R())
        except Exception as e:                           # noqa: BLE001 – dann bleibt alles wie es war
            QMessageBox.critical(self, "Bauteil löschen", f"Das Modell ohne das Bauteil konnte nicht abgelegt werden – es wurde "
                                 f"nichts gelöscht:\n{e}")
            return False
        # Ergebnis und Voxelnetz gehören zur alten Bauteilliste
        hatte_voxel = bool(self.actors.get("voxel"))
        self.clear_selection()
        self._clear_contact_highlight()
        self._invalidate_results("Bauteil gelöscht")
        for act in self.actors.pop("voxel", []):
            self.plotter.remove_actor(act)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "voxel":
                self.eval_model.removeRow(row)
        self.pitch = None
        self._ergebnis_stand = None
        # Daten zuerst, dann Anzeige (die Anzeige liest Farben, Namen und Nummern)
        self.part_materials = {nr[i]: m for i, m in self.part_materials.items() if i in nr}
        if getattr(self, "load_case_materials", None):            # MS2: Werkstoff je Lastfall mit umnummerieren
            from src import materialstudie as _MS
            self.load_case_materials = _MS.bauteile_umnummern(self.load_case_materials, nr) or None
        self.part_colors = {nr[i]: f for i, f in self.part_colors.items() if i in nr}
        self.contacts = kontakte
        self._geloeschte_kontakte = vergessen
        self.topologie_baugruppe = tb or None
        self.cad_path = datei
        self.cad_dateien = [datei]
        self._replace_parts(parts_neu)
        self._ru_bcs_ersetzen(bcs_neu, flaechen)
        self._temperatur_zeilen_sync()                   # Baumzeilen der Temperatur-Randbedingungen
        self._refresh_contact_items()
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        self.setup_tree.selectionModel().clearSelection()
        if hatte_voxel:
            self.on_voxelize()
        else:
            self.update_voxel_estimate()
        self.statusBar().showMessage(f"Bauteil gelöscht: {', '.join(namen)} – Ergebnis verworfen, bitte neu rechnen. "
                                     "Rückgängig: Strg + Z.")
        return True

    def _cad_grau(self, an):
        """UA8 (U118): Bauteile neutral grau zeigen, solange Kontaktflächen farbig hervorgehoben sind – sonst gehen Blau und
        Orange der Flächen im Blau/Orange der Bauteile selbst unter. Aus: Bauteilfarben wie vorher."""
        acts = self.actors.get("cad", [])
        for i in range(len(self.cad_parts)):
            if 2 * i < len(acts):
                acts[2 * i].prop.color = "#b4b4b4" if an else self._part_color(i)
        self._cad_ist_grau = bool(an)

    def _clear_contact_highlight(self):
        for act in getattr(self, "_contact_highlight", []) or []:
            self.plotter.remove_actor(act)
        self._contact_highlight = []
        self._markierung_teil = {}
        if getattr(self, "_cad_ist_grau", False):
            self._cad_grau(False)
        self._clear_bc_highlight()

    def _markierung_merken(self, act, teil):
        """KT1 (N12): Hervorhebung `act` gehört zum Bauteil `teil` – sie folgt der Explosionsverschiebung (auch beim Umschalten der
        Explosion, siehe `_apply_explosion`). Rückgabe: act."""
        self.__dict__.setdefault("_markierung_teil", {})[id(act)] = teil
        act.SetPosition(*self._versatz_teil(teil))
        return act

    def _umriss_farbe(self):
        """UI1 (T08): Umriss des gewählten Körpers schwarz auf hellem, weiß auf dunklem Hintergrund."""
        return "black" if getattr(self, "_bg_is_white", False) else "white"

    def _highlight_parts(self, colors):
        """Bauteile farbig hervorheben (Auswahl eines Kontakts / Bauteils im Baum)."""
        self._clear_contact_highlight()
        for i, color in colors:
            if 0 <= i < len(self.cad_parts):
                self._contact_highlight.append(self._markierung_merken(self.plotter.add_mesh(
                    self.cad_parts[i]["mesh"], color=color, opacity=0.8, pickable=False, reset_camera=False), i))
                try:                                                    # WS1: weißer Umriss, damit die Auswahl markant bleibt
                    kanten = self.cad_parts[i]["mesh"].extract_feature_edges(feature_angle=30)
                    if kanten.n_points:
                        self._contact_highlight.append(self._markierung_merken(self.plotter.add_mesh(
                            kanten, color=self._umriss_farbe(), line_width=4, pickable=False, reset_camera=False), i))
                except Exception:                                       # noqa: BLE001
                    pass
        self.plotter.render()

    def _flaechen_von_hash(self, teil):
        """{Hash: build123d-Fläche} eines Bauteils (je Form zwischengespeichert)."""
        from src.fenster.hilfen import face_hash
        shape = self.cad_parts[teil].get("shape")
        cache = self.__dict__.setdefault("_kf_hash_cache", {})
        if shape is None:
            return {}
        if cache.get(teil, (None,))[0] is not shape:
            cache[teil] = (shape, {face_hash(f): f for f in shape.faces()})
        return cache[teil][1]

    def _kontaktflaechen_abstand(self, a, fa=None, b=None, fb=None):
        """KT3 (N84/N89): kleinster Abstand (mm) der Kontaktflächen zweier Bauteile im Ausgangszustand (CAD, exakt). fa/fb:
        Flächen-Hashes (leer = ganzes Bauteil). None, wenn nicht messbar (keine CAD-Form)."""
        from build123d import Compound
        for teil in (a, b):
            if not (0 <= int(teil) < len(self.cad_parts)) or self.cad_parts[int(teil)].get("shape") is None:
                return None
        cache = self.__dict__.setdefault("_kf_abstand_cache", {})
        key = (id(self.cad_parts[int(a)]["shape"]), id(self.cad_parts[int(b)]["shape"]), tuple(fa or ()), tuple(fb or ()))
        if key not in cache:
            cache[key] = self._kontaktflaechen_abstand_messen(a, fa, b, fb, Compound)
        return cache[key]

    def _kontaktflaechen_abstand_messen(self, a, fa, b, fb, Compound):
        teile = []
        for teil, hs in ((a, fa), (b, fb)):
            shape = self.cad_parts[int(teil)]["shape"]
            if hs:
                d = self._flaechen_von_hash(int(teil))
                fl = [d[h] for h in hs if h in d]
                if not fl:
                    from src.flaechenwahl import aufloesen                  # PM1: tolerant (Vorzeichen −0,000)
                    fl, _ = aufloesen([(f, h) for h, f in d.items()], hs, self._modell_diagonale())
                teile.append(Compound(children=list(fl)) if fl else shape)
            else:
                teile.append(shape)
        try:
            return float(teile[0].distance_to(teile[1]))
        except Exception as e:                           # Messung ist nur ein Vorschlag – nie das Anlegen verhindern
            print(f"Abstand der Kontaktflächen nicht messbar ({e})")
            return None

    def _kontaktflaechen(self, c):
        """UA6: Kontaktflächen eines Kontakts → (A, B, von Hand) mit A/B = [(build123d-Fläche, Hash)]. Von Hand:
        c["faces_a"]/c["faces_b"] (Hashes wie bei den Randbedingungen); sonst der Vorschlag kontakt.flaechen_vorschlag
        mit dem Suchabstand des Kontakts (zwischengespeichert je Formenpaar und Abstand)."""
        from build123d import Face
        from src.fenster.hilfen import face_hash
        a, b = c["part_a"], c["part_b"]
        if c.get("faces_a") or c.get("faces_b"):
            out = []
            from src.flaechenwahl import aufloesen
            for teil, hs in ((a, c.get("faces_a") or []), (b, c.get("faces_b") or [])):
                d = self._flaechen_von_hash(teil)
                gef, _fehlt = aufloesen([(f, h) for h, f in d.items()], hs, self._modell_diagonale())   # PM1: tolerant
                hash_von = {id(f): h for h, f in d.items()}
                out.append([(f, hash_von[id(f)]) for f in gef])
            return out[0], out[1], True
        sa, sb = self.cad_parts[a].get("shape"), self.cad_parts[b].get("shape")
        if sa is None or sb is None:
            return [], [], False
        meshes = [p["mesh"] for p in self.cad_parts]
        such = max(float(c.get("search") or 0.0) or default_search_distance(meshes), float(c.get("close_gap") or 0.0))
        cache = self.__dict__.setdefault("_kf_vorschlag_cache", {})
        key = (id(sa), id(sb), round(such, 9))
        if key not in cache:
            from src.praezise.kontakt import flaechen_vorschlag
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                _, _, fa, fb = flaechen_vorschlag(sa.wrapped, sb.wrapped, such)
            except Exception as e:                       # Vorschlag nur Anzeige – Rechnung bestimmt die Flächen selbst
                print(f"Kontaktflächen-Vorschlag nicht möglich ({e})")
                fa, fb = [], []
            finally:
                QApplication.restoreOverrideCursor()
            cache[key] = ([(Face(f), face_hash(Face(f))) for f in fa], [(Face(f), face_hash(Face(f))) for f in fb])
        return cache[key][0], cache[key][1], False

    def _kontakt_hervorheben(self, c, fa, fb):
        """UA6: beide Bauteile durchscheinend, Kontaktflächen kräftig (A blau, B orange)."""
        from src.geometry.importer import face_to_polydata
        self._clear_contact_highlight()
        self._cad_grau(True)                          # Bauteile grau: die Kontaktflächen tragen die Farbe (A blau, B orange)
        for liste, color, teil in ((fa, KONTAKT_FARBE_A, c["part_a"]), (fb, KONTAKT_FARBE_B, c["part_b"])):
            for f, _ in liste:
                try:
                    self._contact_highlight.append(self._markierung_merken(self.plotter.add_mesh(
                        face_to_polydata(f), color=color, opacity=1.0, pickable=False, reset_camera=False), teil))
                except Exception as e:                   # einzelne Fläche nicht darstellbar – Rest zeigen
                    print(f"Kontaktfläche nicht darstellbar ({e})")
        self.plotter.render()

    def _show_contact_properties(self, ci, item, ziel=None, fenster=None):
        """Eigenschaften eines Kontakts. Ohne `ziel`: im Eigenschaftsfeld der Seitenleiste. Mit `ziel` (QFormLayout) und
        `fenster` (BF2): im Bedienfenster – OK/Anwenden dort übernehmen, „Erweitert ▸“ ist der Knopf des Fensters."""
        if not (0 <= ci < len(self.contacts)):
            return None
        pl = ziel if ziel is not None else self.prop_layout
        c = self.contacts[ci]
        names = self._part_names()
        info = QLabel(f"<span style='color:{KONTAKT_FARBE_A}'>■</span> {names[c['part_a']]} &nbsp; ↔ &nbsp; "
                      f"<span style='color:{KONTAKT_FARBE_B}'>■</span> {names[c['part_b']]}")
        info.setWordWrap(True)                           # SL1: über die ganze Breite, bricht um statt abzuschneiden
        pl.addRow(info)
        type_combo = QComboBox()
        type_combo.addItems([CONTACT_TYPE_LABELS[t] for t in CONTACT_TYPES])
        type_combo.setCurrentIndex(CONTACT_TYPES.index(c.get("type", BONDED)) if c.get("type") in CONTACT_TYPES else 0)
        pl.addRow("Art:", type_combo)
        # WG1: was die Art mechanisch und thermisch macht – sichtbar unter der Auswahl (nicht nur als Tooltip)
        wirkung_lbl = QLabel()
        wirkung_lbl.setWordWrap(True)
        wirkung_lbl.setObjectName("kontakt_wirkung")
        wirkung_lbl.setStyleSheet("color: gray; font-size: 11px;")
        pl.addRow(wirkung_lbl)
        # SL1: nur Felder zeigen, die für die gewählte Art wirken; der Rest steht unter „Erweitert ▸“
        mu_spin = QDoubleSpinBox(); mu_spin.setRange(0.0, 2.0); mu_spin.setDecimals(3); mu_spin.setSingleStep(0.05)
        mu_spin.setValue(float(c.get("mu", 0.2)))
        pl.addRow("Reibwert μ:", mu_spin)
        dl_ = 3 if UN.aktuell()["laenge"] == "m" else 0                # F16: Meter → drei Stellen mehr
        search_spin = QDoubleSpinBox(); search_spin.setRange(UN.anzeige(0.001, "L"), UN.anzeige(1000.0, "L"))
        search_spin.setDecimals(3 + dl_)
        # KT3 (N90): fehlt der Wert (ältere Projekte, früherer Knopf „Automatisch“), zeigt das Feld den Wert, mit dem gerechnet
        # wird (Standard 0,5 % der Baugruppe), nicht 0,1 mm – vorher stand 0,100 da und die Meldung nannte 0,114 mm
        such_wert = float(c.get("search") or 0.0) or default_search_distance([p["mesh"] for p in self.cad_parts])
        search_spin.setSuffix(f" {UN.einheit('L')}"); search_spin.setValue(UN.anzeige(such_wert, "L"))
        search_spin.setToolTip("Flächen beider Bauteile, die näher als dieser Abstand liegen, gehören zum Kontakt.\n"
                               "Muss größer sein als der Abstand der Kontaktflächen zu Beginn (beim Anlegen vorgeschlagen).")
        pl.addRow("Suchabstand:", search_spin)
        gap_spin = QDoubleSpinBox(); gap_spin.setRange(0.0, UN.anzeige(10.0, "L")); gap_spin.setDecimals(3 + dl_)
        gap_spin.setSuffix(f" {UN.einheit('L')}")
        gap_spin.setValue(UN.anzeige(float(c.get("close_gap", DEFAULT_CLOSE_GAP)), "L"))
        gap_spin.setToolTip("Spalte/Überdeckungen kleiner als dieser Wert gelten als Berührung\n"
                            "(gleicht die Tessellierung der CAD-Flächen aus, ca. 0,01 mm).")
        pl.addRow("Berührung bis:", gap_spin)
        gap_spin.setObjectName("kontakt_beruehrung")
        # KS6: großes Gleiten möglich – im Rapid-Modus rechnet der Löser dann Teilschritte mit neu gesuchten Gegenpunkten, auch bei
        # reinen Kraftvorgaben (bei Wegvorgaben an den Bauteilen schaltet er sich selbst ein)
        gleit_check = QCheckBox("Großes Gleiten möglich")
        gleit_check.setChecked(bool(c.get("gleit_gross")))
        gleit_check.setToolTip("Rapid-Modus: die Bauteile können weit (mehr als ein Voxel) aufeinander gleiten, z. B. ein Haken auf "
                               "einer Schräge. Das Programm rechnet jeden Lastschritt dann in mehreren Teilschritten und sucht die "
                               "Gegenpunkte nach jedem Teilschritt neu – dauert länger.\n"
                               "Bei Wegvorgaben (Verschiebung) an den Bauteilen schaltet sich das von selbst ein; hier "
                               "einschalten, wenn nur Kräfte wirken.\n"
                               "Grenze: Unter reiner Kraftsteuerung hat ein Überschnappen (Durchschlagen) keine Lösung – dort "
                               "eine Wegvorgabe verwenden.")
        pl.addRow("", gleit_check)
        # TM3 (Doku 60 § 4.3): Wärmeübergang in der Temperaturrechnung – „überträgt Wärme“ (Standard an) und h_c (leer = ideal)
        waerme_check = QCheckBox("Überträgt Wärme")
        waerme_check.setChecked(c.get("waerme", True) is not False)
        waerme_check.setToolTip("Temperaturrechnung: Wärme fließt über die Kontaktflächen von einem Bauteil ins andere.\n"
                                "Aus: die Fuge ist wärmedicht (z. B. Isolierscheibe).")
        pl.addRow("Wärme:", waerme_check)
        hc_edit = QLineEdit()
        hc_edit.setPlaceholderText("leer = ideal")
        h_ = c.get("h_c")
        hc_edit.setText("" if h_ in (None, "") else f"{round(UN.anzeige(float(h_), 'H'), 6):g}")
        hc_edit.setToolTip(WAERME_HC_RICHTWERTE)
        pl.addRow(f"h_c ({UN.einheit('H')}):", hc_edit)
        hc_richt = QComboBox()                           # TM6: Richtwerte zum Auswählen (Anwender muss h_c nicht kennen)
        hc_richt.addItem("Richtwert wählen …", None)
        for text_, wert_ in KONTAKT_HC_RICHTWERTE:
            hc_richt.addItem(f"{text_} W/(m²·K)", wert_)
        hc_richt.activated.connect(lambda *_: hc_edit.setText(f"{float(hc_richt.currentData()):g}")
                                   if hc_richt.currentData() is not None else None)
        pl.addRow("Richtwerte:", hc_richt)
        hc_hilfe = QLabel("Wärmeübergang h_c an der Fuge. " + WAERME_HC_RICHTWERTE)
        hc_hilfe.setWordWrap(True)
        hc_hilfe.setStyleSheet("color: gray; font-size: 11px;")
        pl.addRow(hc_hilfe)
        waerme_felder = (waerme_check, hc_edit, hc_richt, hc_hilfe)
        # UA6 (U26): Kontaktflächen – vorgeschlagen oder von Hand, farbig im Modell (A blau, B orange)
        fl_lbl = QLabel()
        fl_lbl.setWordWrap(True)
        pl.addRow("Kontaktflächen:", fl_lbl)
        fl_add = QPushButton("Gewählte Flächen hinzufügen")
        fl_add.setToolTip("Flächen im Modell wählen (Strg + Klick) und hier zum Kontakt hinzufügen.\n"
                          "Rapid und Exact rechnen Kontakt (auch Verbund) dann nur auf den gewählten Flächen.")
        fl_rem = QPushButton("Gewählte Flächen entfernen")
        fl_rem.setToolTip("Flächen im Modell wählen (Strg + Klick) und hier aus dem Kontakt nehmen.")
        # KT3 (N88): je Knopf eine eigene Zeile über die ganze Breite – nebeneinander mit dem früheren Knopf „Automatisch“
        # waren sie im Fenster abgeschnitten („…alte Flächen hinzu…“) und „Automatisch“ schrumpfte zu „·“. „Automatisch“
        # entfällt (Anwenderwunsch): er verwarf die gewählten Flächen ohne Rückfrage.
        fl_w = QWidget()
        fl_row = QVBoxLayout(fl_w)
        fl_row.setContentsMargins(0, 0, 0, 0)
        fl_row.setSpacing(4)
        for b_ in (fl_add, fl_rem):
            b_.setObjectName("kontakt_flaechen_knopf")
            fl_row.addWidget(b_)
        pl.addRow(fl_w)

        def fl_zeigen():
            t = CONTACT_TYPES[type_combo.currentIndex()]
            hand_ = bool(c.get("faces_a") or c.get("faces_b"))
            if t == BONDED and not hand_:
                # KT2 (K3): Verbund ohne Wahl verbindet alle berührenden Flächen; mit Wahl nur die gewählten (Rapid wie Exact)
                fl_lbl.setText("Verbund: die Bauteile werden an allen berührenden Flächen verbunden. Nur bestimmte Flächen "
                               "verbinden: Flächen wählen und „Gewählte Flächen hinzufügen“.")
                fa, fb, hand = self._kontaktflaechen(c)
                if fa or fb:                                    # UI1 (T04): nur die Berührflächen, nicht das ganze Bauteil
                    self._kontakt_hervorheben(c, fa, fb)
                else:
                    self._highlight_parts([(c["part_a"], KONTAKT_FARBE_A), (c["part_b"], KONTAKT_FARBE_B)])
                return
            fa, fb, hand = self._kontaktflaechen(c)
            art = "Von Hand gewählt" if hand else "Vorschlag (automatisch: Flächen, die sich im Suchabstand gegenüberliegen)"
            wirkung = ("Die Wärme fließt nur über diese Flächen." if t == NUR_WAERME
                       else "Nur diese Flächen werden verbunden (Rapid und Exact)." if t == BONDED
                       else "Nur auf ihnen wird Kontakt gerechnet (Rapid und Exact)." if hand
                       else "Im Exact-Modus wird nur auf ihnen Kontakt gerechnet.")
            fl_lbl.setText(f"{art}: <span style='color:{KONTAKT_FARBE_A}'>■</span> {len(fa)} an {names[c['part_a']]}, "
                           f"<span style='color:{KONTAKT_FARBE_B}'>■</span> {len(fb)} an {names[c['part_b']]}. " + wirkung)
            self._kontakt_hervorheben(c, fa, fb)

        def fl_aendern(modus):
            wahl ={(f.get("part_idx"), f["hash"]) for f in self.selected_faces}
            if not wahl:
                QMessageBox.information(self, "Kontaktflächen", "Bitte zuerst Flächen im Modell wählen (Strg + Klick für "
                                        "mehrere), dann hier klicken.")
                return
            fremd = {p_ for p_, _ in wahl} - {c["part_a"], c["part_b"]}
            if fremd:
                QMessageBox.information(self, "Kontaktflächen", "Gewählte Flächen gehören nicht zu den beiden Bauteilen "
                                        "dieses Kontakts – sie bleiben unberücksichtigt.")
            fa, fb, _ = self._kontaktflaechen(c)
            neu = {"a": [h for _, h in fa], "b": [h for _, h in fb]}
            for seite, teil in (("a", c["part_a"]), ("b", c["part_b"])):
                for p_, h in sorted(wahl, key=lambda x: x[1]):
                    if p_ != teil:
                        continue
                    if modus == "plus" and h not in neu[seite]:
                        neu[seite].append(h)
                    elif modus == "minus" and h in neu[seite]:
                        neu[seite].remove(h)
            if not neu["a"] or not neu["b"]:
                QMessageBox.information(self, "Kontaktflächen", "Jede Seite braucht mindestens eine Kontaktfläche – "
                                        "erst andere Flächen hinzufügen, dann diese entfernen.")
                return
            c["faces_a"], c["faces_b"] = neu["a"], neu["b"]
            c.pop("flaechen_fehlen", None)
            self.clear_selection()
            self._mark_results_stale("Kontaktflächen geändert")
            fl_zeigen()
        fl_add.clicked.connect(lambda: fl_aendern("plus"))
        fl_rem.clicked.connect(lambda: fl_aendern("minus"))

        def wirkung_zeigen(*_):
            t = CONTACT_TYPES[type_combo.currentIndex()]
            wirkung_lbl.setText(kontakt_wirkung_text(t, waerme_check.isChecked(), hc_edit.text().strip().replace(",", ".")))

        def on_waerme():
            t = CONTACT_TYPES[type_combo.currentIndex()]
            wirkung_zeigen()
            if t == BONDED:                                    # Verbund: gemeinsames Netz, leitet immer ideal
                waerme_check.setChecked(True)
                waerme_check.setEnabled(False)
                waerme_check.setToolTip("Verbund leitet die Wärme immer ideal (gemeinsames Netz) – keine Angabe nötig.")
                hc_edit.setEnabled(False)
                hc_richt.setEnabled(False)
                return
            if t == NUR_WAERME:
                waerme_check.setChecked(True)
            waerme_check.setEnabled(t != NUR_WAERME)
            hc_edit.setEnabled(waerme_check.isChecked())
            hc_richt.setEnabled(waerme_check.isChecked())
        waerme_check.toggled.connect(lambda _=None: on_waerme())
        hc_edit.textChanged.connect(wirkung_zeigen)

        def on_type():
            t = CONTACT_TYPES[type_combo.currentIndex()]
            mu_spin.setEnabled(t == FRICTIONAL)
            gap_spin.setEnabled(t in (FRICTIONLESS, FRICTIONAL))
            gleit_check.setEnabled(t in (FRICTIONLESS, FRICTIONAL))
            type_combo.setToolTip(CONTACT_HELP[t])               # SL1: Hilfe zur Art als Tooltip statt eigener Zeile
            on_waerme()
            fl_zeigen()
        type_combo.currentIndexChanged.connect(on_type)
        on_type()

        def apply():
            t_neu = CONTACT_TYPES[type_combo.currentIndex()]
            h_text = hc_edit.text().strip()
            h_neu = None
            if h_text and t_neu != BONDED:
                try:
                    h_neu = parse_number(h_text)
                except ValueError:
                    h_neu = -1.0
                if not h_neu > 0:
                    QMessageBox.warning(self, "Wärmeübergang", f"„{h_text}“ ist kein gültiger Wärmeübergang h_c – bitte eine "
                                        f"Zahl größer als 0 in {UN.einheit('H')} eingeben oder das Feld leer lassen (ideal).\n\n"
                                        + WAERME_HC_RICHTWERTE)
                    return False
            c["type"] = t_neu
            c["mu"] = float(mu_spin.value())
            c["search"] = UN.intern(float(search_spin.value()), "L")
            c["close_gap"] = UN.intern(float(gap_spin.value()), "L")
            if gleit_check.isChecked() and c["type"] in (FRICTIONLESS, FRICTIONAL):
                c["gleit_gross"] = True
            else:
                c.pop("gleit_gross", None)
            # TM3: Wärme – „waerme“ nur gespeichert, wenn aus (Standard an); h_c intern mW/(mm²·K), fehlt = ideal
            if t_neu in (BONDED, NUR_WAERME) or waerme_check.isChecked():
                c.pop("waerme", None)
            else:
                c["waerme"] = False
            if h_neu is None:
                c.pop("h_c", None)
            else:
                c["h_c"] = UN.intern(h_neu, "H")
            self._kontakt_zeilen_text(ci)
            self._mark_results_stale("Kontakt geändert")
            self.statusBar().showMessage(f"{contact_label(c, names)} – bitte neu rechnen.")
            return True
        apply_btn = QPushButton("Anwenden")
        apply_btn.setObjectName("SuccessButton")
        apply_btn.clicked.connect(apply)
        del_btn = QPushButton("Löschen")                       # SL1: kurz, damit drei Knöpfe in die schmale Leiste passen
        del_btn.setToolTip("Diesen Kontakt löschen")
        del_btn.clicked.connect(lambda: self._delete_contact(ci))
        if fenster is None:
            row = QHBoxLayout(); row.addWidget(apply_btn); row.addWidget(del_btn)
            for b_ in (apply_btn, del_btn):
                b_.setStyleSheet("padding: 4px 6px;")
            w = QWidget(); w.setLayout(row)
            pl.addRow(w)
        else:                                            # BF2: OK/Anwenden gehören dem Fenster
            pl.addRow(del_btn)
            fenster.erweitert_zeigen(False)              # KT3 (N88): kein „Erweitert“ – alle Felder immer sichtbar
            fenster.uebernehmen_setzen(apply)

        waerme_da = self._projekt_nutzt_waerme()

        def sichtbar(*_):
            """KT3 (N88, Anwenderwunsch): kein „Erweitert“ mehr – alle Felder, die für die gewählte Art wirken, immer sichtbar
            (Reibung → μ; reibungsfrei/Reibung → Berührung bis, Großes Gleiten; Kontaktflächen immer; Wärme bei „nur
            Wärme“ oder wenn das Projekt Temperatur nutzt)."""
            t = CONTACT_TYPES[type_combo.currentIndex()]
            L = pl
            L.setRowVisible(mu_spin, t == FRICTIONAL)
            L.setRowVisible(gap_spin, t in (FRICTIONLESS, FRICTIONAL))
            L.setRowVisible(gleit_check, t in (FRICTIONLESS, FRICTIONAL))
            L.setRowVisible(fl_lbl, True)
            L.setRowVisible(fl_w, True)
            zeige_w = t == NUR_WAERME or (waerme_da and t != BONDED)
            for wf in waerme_felder:
                L.setRowVisible(wf, zeige_w)
        type_combo.currentIndexChanged.connect(sichtbar)
        sichtbar()
        return fenster

    def _projekt_nutzt_waerme(self):
        """SL1: Nutzt das Projekt Temperatur/Wärme (Wärme-Randbedingung, ΔT, Wärmequelle, Kontakt mit h_c)? Nur dann zeigt das
        Eigenschaftsfeld die Wärmefelder ohne Umweg."""
        return bool(self._luft_relevant()
                    or any(b.get("type") in ("thermal", "temperature") for b in self.bcs)
                    or any(c.get("h_c") not in (None, "") or c.get("waerme", True) is False or c.get("type") == NUR_WAERME
                           for c in (self.contacts or [])))

    def _bauteil_masse_text(self, pi, m):
        """Außenmaße x/y/z (Achsenrahmen der Anzeige), Volumen und Masse eines Bauteils als Text (UI1, T04)."""
        p = self.cad_parts[pi]
        try:
            b = p["mesh"].bounds
            dx, dy, dz = b[1] - b[0], b[3] - b[2], b[5] - b[4]
        except Exception:
            return "Maße: nicht verfügbar"
        vol = None
        try:
            if p.get("shape") is not None:
                vol = float(p["shape"].volume)
        except Exception:
            vol = None
        if not vol or vol <= 0:
            try:
                vol = abs(float(p["mesh"].volume))
            except Exception:
                vol = None
        u = UN.einheit("L")
        t = f"Außenmaße: {UN.anzeige(dx, 'L'):.4g} × {UN.anzeige(dy, 'L'):.4g} × {UN.anzeige(dz, 'L'):.4g} {u} (x × y × z)"
        if vol:
            t += f"\nVolumen: {vol:.5g} mm³"
            rho = m.get("rho")
            if rho and not m.get("starr"):
                kg = vol * float(rho) * 1e-6                                    # mm³ · g/cm³ = 1e-3 g → kg
                t += f"\nMasse: {kg:.4g} kg" if kg >= 0.01 else f"\nMasse: {kg * 1000:.4g} g"
        return t

    def _show_part_properties(self, pi):
        if not (0 <= pi < len(self.cad_parts)):
            return
        m = self._part_material(pi)
        self._highlight_parts([(pi, "#ff9f1a")])                  # WS1: kräftiges Orange statt mattem Blau
        own = pi in self.part_materials
        if m.get("starr"):                                              # WS1: „starr“ statt E-Modul
            lbl = QLabel("Werkstoff: starr (verformt sich nicht)")
        else:
            lbl = QLabel(f"Werkstoff: E = {_anz_zahl(m['E'], 'S'):g} {UN.einheit('S')}, ν = {m['nu']:g}, "
                         f"ρ = {_anz_zahl(m.get('rho', 7.85), 'D'):g} {UN.einheit('D')}"
                         + ("" if own else " (Standard)"))
        lbl.setWordWrap(True)
        # SL1: klappbare Gruppen „Allgemein / Werkstoff / Temperatur“
        ende = self._eig_gruppe("Allgemein", True)
        name_ed = QLineEdit(str(self.cad_parts[pi].get("name", "")))                  # U1: Name änderbar (rückgängig)
        name_ed.setToolTip("Name des Bauteils (Enter übernimmt)")
        name_ed.editingFinished.connect(
            lambda: self.rename_part(pi, name_ed.text()) and QTimer.singleShot(0, lambda: self._show_part_properties_refresh(pi)))
        self.prop_layout.addRow("Name:", name_ed)
        mass_lbl = QLabel(self._bauteil_masse_text(pi, m))                       # UI1 (T04): Außenmaße, Volumen, Masse
        mass_lbl.setWordWrap(True)
        self.prop_layout.addRow(mass_lbl)
        # Farbe (V2b / U11): automatisch aus der Palette, hier überschreibbar; wird im Projekt gespeichert
        farb_btn = QPushButton(f"Farbe: {self._part_color(pi)}" + ("" if pi in self.part_colors else " (automatisch)"))
        farb_btn.setStyleSheet(f"background-color: {self._part_color(pi)}; color: #111111;")
        farb_btn.setToolTip("Anzeigefarbe dieses Bauteils wählen")
        farb_btn.clicked.connect(lambda: self._choose_part_color(pi))
        self.prop_layout.addRow(farb_btn)
        if pi in self.part_colors:
            auto_btn = QPushButton("Farbe automatisch")
            auto_btn.clicked.connect(lambda: self._choose_part_color(pi, auto=True))
            self.prop_layout.addRow(auto_btn)
        n_c = sum(1 for c in self.contacts if pi in (c["part_a"], c["part_b"]))
        self.prop_layout.addRow(QLabel(f"Kontakte mit anderen Bauteilen: {n_c}"))
        ende()
        ende = self._eig_gruppe("Werkstoff", True)
        self.prop_layout.addRow(lbl)
        btn = QPushButton("Werkstoff dieses Bauteils ändern")
        btn.clicked.connect(lambda: self.on_material(pi, danach=lambda: self._show_part_properties_refresh(pi)))
        self.prop_layout.addRow(btn)
        ende()
        # Temperatur: aufgeklappt nur, wenn das Projekt Wärme/ΔT nutzt (sonst ein Klick auf die Überschrift)
        ende = self._eig_gruppe("Temperatur", self._projekt_nutzt_waerme() or self._temperatur_bc(pi) is not None)
        # Wärmedehnung (W2): ΔT je Bauteil; α kommt aus dem Werkstoff
        tb = self._temperatur_bc(pi)
        alpha = m.get("alpha")
        self.prop_layout.addRow(QLabel("Wärmeausdehnung α: " + (f"{float(alpha) * 1e6:g}·10⁻⁶ 1/K" if alpha else "nicht angegeben")))
        t_ed = QLineEdit(f"{float(tb['value']):g}" if tb is not None else "0")
        t_ed.setToolTip("Temperaturänderung ΔT des ganzen Bauteils in K gegenüber dem spannungsfreien Zustand (0 = keine).\n"
                        "Braucht den Wärmeausdehnungskoeffizienten α im Werkstoff. Enter übernimmt.")

        def _t_uebernehmen():
            try:
                wert = parse_number(t_ed.text())
            except ValueError:
                self.statusBar().showMessage("ΔT: ungültige Zahl")
                t_ed.setText(f"{float(tb['value']):g}" if tb is not None else "0")
                return
            if self.setze_bauteil_temperatur(pi, wert):
                QTimer.singleShot(0, lambda: self._show_part_properties_refresh(pi))
        t_ed.editingFinished.connect(_t_uebernehmen)
        # WB1 (N73): Beschriftungen kurz und umbrechend (vorher abgeschnitten: „Temperaturänderung ΔT des …“, „Wärmekapazität c …“)
        self.prop_layout.addRow(_umbruch(f"Temperaturänderung ΔT des Bauteils, nur Wärmedehnung ({UN.einheit('T')}):"), t_ed)
        # Temperaturanalyse (TM1, Doku 60): λ und c kommen aus dem Werkstoff
        lam, cw = m.get("lam"), m.get("c")
        self.prop_layout.addRow(_umbruch("Wärmeleitfähigkeit λ: " + (f"{float(lam):g} W/(m·K)" if lam else "nicht angegeben"), False))
        self.prop_layout.addRow(_umbruch("Wärmekapazität c: " + (f"{float(cw):g} J/(kg·K)" if cw else "nicht angegeben"), False))
        # WB1 (N71): ganzes Bauteil auf fester Temperatur (stationär); leer = nicht festgehalten
        th = self._halten(pi) if hasattr(self, "_halten") else None
        h_ed = QLineEdit("" if th is None else f"{th:g}")
        h_ed.setPlaceholderText("leer = nicht festgehalten")
        h_ed.setToolTip("Das ganze Bauteil wird auf dieser Temperatur gehalten (°C), die übrigen Bauteile stellen sich im\n"
                        "Gleichgewicht ein. Leer = nicht festgehalten. Enter übernimmt.")

        def _h_uebernehmen():
            txt = h_ed.text().strip()
            try:
                self.setze_bauteil_halten(pi, None if not txt else parse_number(txt))
            except ValueError as e:
                self.statusBar().showMessage(f"Temperatur halten: {e}")
                th_ = self._halten(pi)
                h_ed.setText("" if th_ is None else f"{th_:g}")
        h_ed.editingFinished.connect(_h_uebernehmen)
        self.prop_layout.addRow(_umbruch("Temperatur halten (°C):"), h_ed)
        # Anfangstemperatur (TM1): wirkt erst beim zeitlichen Verlauf (nach dem Release) – nur zeigen, wenn eine gesetzt ist,
        # dann mit klarem Hinweis und Knopf zum Entfernen (WB1, N73)
        if abs(self._anfangstemperatur(pi) - self._bezugstemperatur()) > 1e-12:
            t0_lbl = _umbruch(f"Anfangstemperatur {self._anfangstemperatur(pi):g} °C – wirkt erst bei zeitlichem Verlauf "
                              "(später), nicht in dieser Rechnung. Für eine feste Bauteiltemperatur „Temperatur halten“ nutzen.", False)
            t0_lbl.setStyleSheet("color: #909090;")
            self.prop_layout.addRow(t0_lbl)
            t0_btn = QPushButton("Anfangstemperatur entfernen")

            def _t0_weg():
                self.setze_anfangstemperatur(pi, self._bezugstemperatur())
                QTimer.singleShot(0, lambda: self._show_part_properties_refresh(pi))
            t0_btn.clicked.connect(_t0_weg)
            self.prop_layout.addRow(t0_btn)
        # Wärmequelle im Bauteil (TM6, Doku 60 § 4.7): Leistung in W, gleichmäßig über das Volumen verteilt
        q_ed = QLineEdit(f"{round(UN.anzeige(self._quelle(pi), 'P'), 10):g}")
        q_ed.setToolTip("Wärme, die im ganzen Bauteil entsteht (z. B. Elektronik, Spule), in Watt. 0 = keine Quelle,\n"
                        "negativ = Wärmesenke. Wird gleichmäßig über das Volumen verteilt (W/m³ = Leistung / Volumen).\n"
                        "Braucht eine Fläche mit Temperatur, Konvektion oder Strahlung (Wärme muss abfließen). Enter übernimmt.")

        def _q_uebernehmen():
            try:
                self.setze_bauteil_quelle(pi, parse_number(q_ed.text()))
            except ValueError:
                self.statusBar().showMessage("Wärmequelle: ungültige Zahl")
                q_ed.setText(f"{round(UN.anzeige(self._quelle(pi), 'P'), 10):g}")
        q_ed.editingFinished.connect(_q_uebernehmen)
        self.prop_layout.addRow(_umbruch("Wärmequelle im Bauteil (W):"), q_ed)
        ende()

    def _eig_gruppe(self, titel, offen=True):
        """SL1: klappbare Gruppe im Eigenschaftsfeld. Legt die Überschrift (Knopf) an; die Zeilen danach gehören zur Gruppe, bis der
        zurückgegebene Aufruf `ende()` läuft. Klick auf die Überschrift zeigt/versteckt die Zeilen."""
        from PySide6.QtWidgets import QToolButton
        lay = self.prop_layout
        b = QToolButton()
        b.setCheckable(True)
        b.setChecked(bool(offen))
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        b.setStyleSheet("QToolButton { border: none; font-weight: bold; text-align: left; padding: 2px 0; }")
        b.setObjectName("eig_gruppe_" + titel)
        lay.addRow(b)
        start = lay.rowCount()

        def ende():
            stop = lay.rowCount()

            def umschalten(an):
                b.setText(("▾ " if an else "▸ ") + titel)
                for r in range(start, stop):
                    lay.setRowVisible(r, bool(an))
            b.toggled.connect(umschalten)
            umschalten(bool(offen))
        return ende

    def _choose_part_color(self, pi, auto=False, farbe=None):
        """Farbe des Bauteils pi setzen (farbe als „#rrggbb“, sonst Auswahlfenster) oder auf automatisch zurück."""
        if auto:
            self.part_colors.pop(pi, None)
        else:
            if farbe is None:
                from PySide6.QtGui import QColor
                from PySide6.QtWidgets import QColorDialog
                c = QColorDialog.getColor(QColor(self._part_color(pi)), self, f"Farbe von {self._part_names()[pi]}")
                if not c.isValid():
                    return
                farbe = c.name()
            self.part_colors[pi] = str(farbe)
        self._apply_part_colors()
        self._mark_modified("Bauteilfarbe geändert")
        self._show_part_properties_refresh(pi)

    def rename_part(self, idx, name):
        """Bauteil idx umbenennen (Baum, Legende, Kontakte, Projekt). Rückgabe: True, wenn der Name geändert wurde."""
        name = str(name).strip()
        if not (0 <= idx < len(self.cad_parts)) or not name or name == self.cad_parts[idx].get("name"):
            return False
        namen = [p.get("name") or "" for p in self.cad_parts]
        namen[idx] = name
        self._apply_part_names(namen)
        self._refresh_contact_items()
        self._bauteil_legende_aktualisieren()
        self._mark_modified("Bauteil umbenannt")
        return True

    def _show_part_properties_refresh(self, pi):
        idx = self.setup_tree.currentIndex()
        if idx.isValid():
            self.on_tree_selection(self.setup_tree.selectionModel().selection(), None)

    def _show_contact_summary(self):
        """Kontaktkräfte im Auswertungsbaum und in der Statuszeile."""
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "contact_result":
                self.eval_model.removeRow(row)
        con = (self.computed_results or {}).get("contact")
        if not con:
            return
        names = self._part_names()
        for row in con.get("summary", []):
            c = self.contacts[row["index"]] if row["index"] < len(self.contacts) else {"part_a": row["slave"], "part_b": row["master"], "type": row["type"]}
            txt = (f"{contact_label(c, names).replace('Kontakt: ', '')}: "        # EX3: Summe · resultierend (wie Exact)
                   + kontakt_kraft_text(row["normal_force"], row.get("resultant_force"),
                                        lambda v: ue(v, "F", stellen_fmt(v, ".0f")))        # UB2 (N140): 3 gültige Stellen < 10
                   + (f", Reibkraft {ue(row['friction_force'], 'F', stellen_fmt(row['friction_force'], '.0f'))}" if row["friction_force"] > max(1e-6, 1e-6 * abs(float(row["normal_force"]))) else "")      # RE1 (N124): Rauschen bei μ = 0
                   + f", geschlossen {UN.anzeige(row['closed_area'], 'A'):.0f}/{ue(row['area'], 'A', '.0f')}, "
                     f"p_max {ue(row['max_pressure'], 'S', '.1f')}"
                   + (f" (roh {UN.anzeige(row['max_pressure_raw'], 'S'):.1f})" if "max_pressure_raw" in row else "")
                   + (f", Breite {ue(row['width'], 'L', '.2f')} = {row['width'] / float(self.pitch):.1f} Voxel"
                      if self.pitch and np.isfinite(row.get("width", float("nan"))) else ""))
            item = QStandardItem(txt)
            item.setEditable(False)
            item.setData("contact_result")
            self.eval_model.appendRow(item)
        if not con.get("converged", True):
            gap = float(con.get("equilibrium", 0.0))
            QMessageBox.warning(self, "Kontakt", "Die Kontaktiteration ist nicht vollständig konvergiert – Ergebnisse "
                                "prüfen (z.B. Lagerung, Reibwert, Suchabstand)."
                                + (f" Die angezeigten Kontaktkräfte weichen um {100 * gap:.1f} % von den Kräften der "
                                   "Verschiebungslösung ab." if gap > 0 else ""))

    # ------------------------------------------------------------------ Hinweise zum Ergebnis (Doku 32)
    @staticmethod
    def _material_aus_feldern(input_e, input_nu, input_rho, input_re, input_rm, sprod_cb, input_alpha=None, input_lam=None,
                              input_c=None, input_tmax=None):
        """Werkstoff-Dict aus den Feldern des Materialdialogs; ValueError bei ungültigen Zahlen. Spröde: Rm (Pflicht),
        keine Streckgrenze; sonst Re (optional)."""
        # Felder stehen in den gewählten Einheiten (E, Re, Rm Spannung; Dichte), das Ergebnis ist intern (MPa, g/cm³; F16)
        vals = {"E": UN.intern(parse_number(input_e.text()), "S"), "nu": parse_number(input_nu.text()),
                "rho": UN.intern(parse_number(input_rho.text()), "D")}
        a_txt = input_alpha.text().strip().replace(",", ".") if input_alpha is not None else ""
        if a_txt:                                           # α in 10⁻⁶/K eingegeben, intern 1/K (Wärmedehnung, Doku 47)
            alpha = parse_number(a_txt) * 1e-6
            if not (0.0 <= alpha < 1e-3):
                raise ValueError("α ungültig")
            vals["alpha"] = alpha
        for feld, schluessel, name in ((input_lam, "lam", "Wärmeleitfähigkeit λ"), (input_c, "c", "Wärmekapazität c"),
                                       (input_tmax, "t_max", "Werkstoffgrenze T_max")):
            txt = feld.text().strip().replace(",", ".") if feld is not None else ""
            if txt:                                          # TM1: Wärmewerte in W/(m·K) bzw. J/(kg·K), leer = nicht angegeben
                vals[schluessel] = parse_number(txt)
                if waerme_befund({schluessel: vals[schluessel]}):
                    raise ValueError(f"{name} ungültig")
        if sprod_cb.isChecked():
            rm_txt = input_rm.text().strip().replace(",", ".")
            if not rm_txt:
                raise ValueError("Zugfestigkeit Rm fehlt")
            vals["sprod"] = True
            vals["Rm"] = UN.intern(parse_number(rm_txt), "S")
            if vals["Rm"] <= 0:
                raise ValueError("Rm <= 0")
            return vals
        re_txt = input_re.text().strip().replace(",", ".")
        if re_txt:
            vals["Re"] = UN.intern(parse_number(re_txt), "S")
            if vals["Re"] <= 0:
                raise ValueError("Re <= 0")
        return vals

    @staticmethod
    def _bibliothek_wahl(m, db):
        """WK1 (N69): (Gruppe, Name) des am Werkstoff gemerkten Listenwerkstoffs, wenn es ihn noch gibt und E, ν, ρ, Re
        unverändert sind (sonst None → „Manuell“). Alte Projekte ohne die Angabe: None."""
        g, n = (m or {}).get("bib_gruppe"), (m or {}).get("bib_name")
        ref = (db or {}).get(g, {}).get(n) if g and n else None
        if not ref:
            return None
        for k in ("E", "nu", "rho", "Re"):
            a, b = m.get(k), ref.get(k)
            if (a is None) != (b is None) or (a is not None and abs(float(a) - float(b)) > 1e-9 * max(1.0, abs(float(b)))):
                return None
        return g, n

    def on_material(self, part=None, danach=None):
        """Werkstoff als Bedienfenster (BF2). `danach`: Funktion ohne Argumente, die nach erfolgreichem Übernehmen läuft
        (z. B. das Eigenschaftsfeld des Bauteils neu aufbauen)."""
        MATERIAL_DB.clear()
        MATERIAL_DB.update(bibliothek())                 # eigene Werkstoffe neu einlesen (auch für den Bettungsdialog)
        materials_db = MATERIAL_DB

        dialog = self._bf_oeffnen("werkstoff", "Material definieren", breite=520)
        layout = dialog.form

        # Baugruppe: Werkstoff für alle Bauteile (Standard) oder für ein einzelnes Bauteil
        part_combo = QComboBox()
        part_combo.addItem("Alle Bauteile (Standard)")
        for i, p in enumerate(self.cad_parts):
            own = " – eigener Werkstoff" if i in self.part_materials else ""
            part_combo.addItem(f"{p.get('name', f'Bauteil_{i + 1}')}{own}")
        einzeln_modell = len(self.cad_parts) == 1       # PL1 (N48): ein Bauteil = ein Werkstoff (kein Standard daneben)
        if part is not None and 0 <= part < len(self.cad_parts) and not einzeln_modell:
            part_combo.setCurrentIndex(part + 1)
        reset_cb = QCheckBox("Eigenen Werkstoff entfernen (Standard verwenden)")
        # WS1: „Starrer Körper“ ist ein eigener Eintrag im ersten Auswahlfeld (nur für ein einzelnes Bauteil einer Baugruppe)
        STARR = "Starrer Körper"
        if len(self.cad_parts) > 1:
            layout.addRow("Gilt für:", part_combo)
            layout.addRow(reset_cb)

        cat_combo = QComboBox()
        mat_combo = QComboBox()
        cat_combo.setObjectName("werkstoff_gruppe")                # WS1: Namen für die Prüfungen
        mat_combo.setObjectName("werkstoff_liste")
        
        def kat_liste():
            """Gruppen der Bibliothek, „Starrer Körper“ (nur bei Wahl eines einzelnen Bauteils), „Manuell“."""
            einzeln = len(self.cad_parts) > 1 and part_combo.currentIndex() > 0
            return list(materials_db.keys()) + ([STARR] if einzeln else []) + ["Manuell"]

        cat_combo.addItems(kat_liste())
        cat_combo.setToolTip("Werkstoffgruppe. „Starrer Körper“: " + STARR_TIPP)

        us_ = UN.einheit("S")                                   # F16: Felder in den gewählten Einheiten
        input_e = QLineEdit(_eingabe_text(self.material.get("E", 210000.0), "S"))
        input_e.setObjectName("werkstoff_e")
        input_nu = QLineEdit(str(self.material.get("nu", 0.3)))
        input_rho = QLineEdit(_eingabe_text(self.material.get("rho", 7.85), "D"))
        # Streckgrenze Re bzw. Rp0,2 (optional; leer = keine Prüfung). Werte der Liste sind typische Mindestwerte.
        input_re = QLineEdit(self._re_text(self.material))
        input_re.setPlaceholderText("leer = keine Prüfung")
        input_re.setToolTip(f"Streckgrenze Re bzw. Rp0,2 in {us_} (Kunststoffe: Festigkeitskennwert).\n"
                            "Nach dem Lösen wird gewarnt, wenn die Von-Mises-Spannung sie überschreitet.\n"
                            "Die Werte der Werkstoffliste sind typische Mindestwerte – bitte mit dem Datenblatt prüfen.")
        # Spröde Werkstoffe (Grauguss, Glas, Keramik): keine Streckgrenze, Festigkeit = Zugfestigkeit Rm, Bewertung nach
        # der größten Hauptspannung statt nach Von-Mises (N13)
        input_rm = QLineEdit("")
        input_rm.setPlaceholderText("nur bei spröden Werkstoffen")
        input_rm.setToolTip(f"Zugfestigkeit Rm in {us_} (spröder Werkstoff: Bruchgrenze, keine Streckgrenze).")
        input_alpha = QLineEdit("")
        input_alpha.setPlaceholderText("leer = keine Wärmedehnung")
        input_alpha.setToolTip("Linearer Wärmeausdehnungskoeffizient α in 10⁻⁶/K (Stahl ≈ 12, Aluminium ≈ 23).\n"
                               "Nur nötig, wenn für ein Bauteil eine Temperaturänderung ΔT gesetzt ist.")
        input_lam = QLineEdit("")
        input_lam.setPlaceholderText("leer = keine Wärmerechnung")
        input_lam.setToolTip("Wärmeleitfähigkeit λ in W/(m·K) (Stahl ≈ 54, Aluminium ≈ 190, Kunststoff ≈ 0,2).\n"
                             "Nötig für die Temperaturanalyse; erlaubt 0 < λ < 2000.")
        input_c = QLineEdit("")
        input_c.setPlaceholderText("leer = keine Wärmerechnung")
        input_c.setToolTip("Spezifische Wärmekapazität c in J/(kg·K) (Stahl ≈ 440, Aluminium ≈ 900, Kunststoff ≈ 1400).\n"
                           "Nötig für den zeitlichen Verlauf der Temperatur; erlaubt 0 < c < 100000.")
        input_tmax = QLineEdit("")
        input_tmax.setPlaceholderText("leer = keine Grenze")
        input_tmax.setToolTip("Werkstoffgrenze T_max in °C: bis hierher gelten die Kennwerte (Kunststoff: Dauergebrauchstemperatur).\n"
                              "Liegt die berechnete Temperatur irgendwo darüber, zeigt das Ergebnis einen Hinweis mit dem Ort.")
        sprod_cb = QCheckBox("Spröder Werkstoff (Rm statt Re, größte Hauptspannung statt Von-Mises)")
        sprod_cb.setToolTip("Spröde Werkstoffe fließen nicht, sie brechen: Ampel und Sicherheit bewerten die größte\n"
                            "Hauptspannung S1 gegen die Zugfestigkeit Rm.")
        # WD1: nichtlineares Verhalten (Kennlinie, hyperelastisch) – nur im Exact-Modus wirksam, eigener Dialog
        from src.materials import NL_FELDER, VERHALTEN_TEXT, nichtlinear_teil, verhalten as _verhalten
        nl = {}
        nl_btn = QPushButton()
        nl_btn.setToolTip("Werkstoffverhalten für den Exact-Modus: Kennlinie (Kunststoffe, Metalle) oder\n"
                          "hyperelastisch (Elastomere), Temperatur, Kurvenanpassung. Der Rapid-Modus rechnet linear mit E.")

        def nl_text():
            nl_btn.setText(f"{VERHALTEN_TEXT[_verhalten(nl)]} …")

        def nl_bearbeiten():
            from src.fenster.werkstoff_dialog import WerkstoffDialog
            try:
                basis = self._material_aus_feldern(input_e, input_nu, input_rho, input_re, input_rm, sprod_cb, input_alpha, input_lam, input_c,
                                                  input_tmax)
            except ValueError:
                basis = {}
            wd = WerkstoffDialog(dialog, {**basis, **nl}, mat_combo.currentText() if mat_combo.isEnabled() else "")
            if wd.exec() != QDialog.Accepted:
                return
            e_vorher = (input_e.text(), input_nu.text())
            nl.clear()
            nl.update(wd.ergebnis())
            ev = wd.e_vorschlag()
            if ev:
                input_e.setText(_eingabe_text(ev[0], "S"))
                input_nu.setText(f"{ev[1]:g}")
            nl_text()
            if wd.geaendert() or (input_e.text(), input_nu.text()) != e_vorher:
                zu_manuell()                                    # WK1 (N69): eigenes Verhalten = nicht mehr der Listenwerkstoff

        nl_btn.clicked.connect(nl_bearbeiten)

        def zeige_festigkeit(m):
            nl.clear()
            nl.update(nichtlinear_teil(m))
            nl_text()
            input_re.setText(self._re_text(m))
            rm = (m or {}).get("Rm")
            input_rm.setText("" if rm in (None, "") else _eingabe_text(float(rm), "S", True))
            sprod_cb.setChecked(bool((m or {}).get("sprod")))
            al = (m or {}).get("alpha")
            input_alpha.setText("" if al in (None, "") else f"{float(al) * 1e6:g}")
            for feld_, k_ in ((input_lam, "lam"), (input_c, "c"), (input_tmax, "t_max")):
                w_ = (m or {}).get(k_)
                feld_.setText("" if w_ in (None, "") else f"{float(w_):g}")
            input_re.setEnabled(not sprod_cb.isChecked())
            input_rm.setEnabled(sprod_cb.isChecked())
        sprod_cb.toggled.connect(lambda an: (input_re.setEnabled(not an), input_rm.setEnabled(an)))

        def on_part_change():
            i = part_combo.currentIndex() - 1
            # PL1 (N44/N48): ein einzelnes Bauteil hat genau einen Werkstoff – angezeigt wird der wirksame (auch ein
            # älterer eigener Werkstoff des Bauteils), „Übernehmen“ schreibt ihn als Werkstoff des Modells
            m = self._part_material(i) if i >= 0 else (self._part_material(0) if einzeln_modell else self.material)
            input_e.setText(_eingabe_text(m.get("E", 210000.0), "S")); input_nu.setText(str(m.get("nu", 0.3)))
            input_rho.setText(_eingabe_text(m.get("rho", 7.85), "D"))
            zeige_festigkeit(m)
            reset_cb.setEnabled(i >= 0 and i in self.part_materials)
            reset_cb.setChecked(False)
            # WS1: Gruppenliste passend zum Bauteil (Starrer Körper nur einzeln) und starre Bauteile in „Starrer Körper“
            cat_combo.blockSignals(True)
            cat_combo.clear()
            cat_combo.addItems(kat_liste())
            # WK1 (N69): gewählter Bibliothekswerkstoff (Gruppe und Name am Werkstoff gemerkt, Werte unverändert) steht
            # wieder in Gruppe und Liste; „Manuell“ nur ohne Bibliothekswahl oder nach einer Änderung der Werte
            bib = None if m.get("starr") else self._bibliothek_wahl(m, materials_db)
            cat_combo.setCurrentText(STARR if (i >= 0 and m.get("starr")) else (bib[0] if bib else "Manuell"))
            cat_combo.blockSignals(False)
            mat_combo.blockSignals(True)                        # Felder behalten die Werte des Bauteils (das Füllen der
            update_mat_combo()                                  # Liste setzte sonst den ersten Werkstoff der Gruppe ein)
            if bib:
                mat_combo.setCurrentText(bib[1])
            mat_combo.blockSignals(False)
            star_zeigen()                                       # (wird weiter unten definiert, vor dem ersten Aufruf)
        
        def update_mat_combo():
            cat = cat_combo.currentText()
            mat_combo.clear()
            if cat in ("Manuell", STARR) or cat not in materials_db:     # WS1: unbekannte Gruppe (z. B. gelöschte „Eigene“) → leer
                mat_combo.setEnabled(False)
            else:
                mat_combo.setEnabled(True)
                mat_combo.addItems(list(materials_db[cat].keys()))
            _starr_sicht()

        def update_values():
            cat = cat_combo.currentText()
            mat = mat_combo.currentText()
            if cat in materials_db and mat in materials_db[cat]:
                input_e.setText(_eingabe_text(materials_db[cat][mat]["E"], "S"))
                input_nu.setText(str(materials_db[cat][mat]["nu"]))
                input_rho.setText(_eingabe_text(materials_db[cat][mat].get("rho", 7.85), "D"))
                zeige_festigkeit(materials_db[cat][mat])

        cat_combo.currentIndexChanged.connect(update_mat_combo)
        mat_combo.currentIndexChanged.connect(update_values)

        def zu_manuell(*_):
            """WK1 (N69): der Anwender ändert einen Wert → nicht mehr der Werkstoff der Liste, Gruppe „Manuell“ (Werte bleiben)."""
            if cat_combo.currentText() in ("Manuell", STARR):
                return
            cat_combo.blockSignals(True)
            cat_combo.setCurrentText("Manuell")
            cat_combo.blockSignals(False)
            update_mat_combo()
            star_zeigen()
        for feld_ in (input_e, input_nu, input_rho, input_re, input_rm, input_alpha, input_lam, input_c, input_tmax):
            feld_.textEdited.connect(zu_manuell)                # nur Eingaben des Anwenders, nicht setText des Programms
        sprod_cb.clicked.connect(zu_manuell)

        # Initialize: siehe on_part_change (nach dem Aufbau des Fensters)
        
        # UX1 (Vorschlag 7): Suche über alle Kategorien, Favoriten (★) und zuletzt benutzte Werkstoffe (⟲)
        such_edit = QLineEdit()
        such_edit.setPlaceholderText("Suchen: S355, PA6, Alu …")
        wahl_combo = QComboBox()
        star_btn = QPushButton("★")
        star_btn.setCheckable(True)
        star_btn.setFixedWidth(34)
        star_btn.setToolTip("Gewählten Werkstoff als Favorit merken (erscheint oben in der Schnellwahl)")
        einst = self._recent_settings()

        def liste(schluessel):
            v = einst.value(schluessel, [])
            return [v] if isinstance(v, str) else [str(x) for x in (v or [])]

        def finde(name):
            return next(((k, name) for k, d in materials_db.items() if name in d), None)

        def wahl_fuellen(*_):
            wahl_combo.blockSignals(True)
            wahl_combo.clear()
            text = such_edit.text().strip().lower()
            if text:
                for k, d in materials_db.items():
                    for n in d:
                        if text in n.lower() or text in k.lower():
                            wahl_combo.addItem(f"{n}   ({k})", (k, n))
                if wahl_combo.count() == 0:
                    wahl_combo.addItem("(kein Treffer)", None)
            else:
                favs = liste("werkstoff_favoriten")
                for sym, namen in (("★ ", favs), ("⟲ ", [n for n in liste("werkstoff_zuletzt") if n not in favs])):
                    for n in namen:
                        if finde(n):
                            wahl_combo.addItem(sym + n, finde(n))
                if wahl_combo.count() == 0:
                    wahl_combo.addItem("(noch keine Favoriten oder zuletzt benutzten)", None)
            wahl_combo.setCurrentIndex(-1)
            wahl_combo.blockSignals(False)

        def wahl_gewaehlt(i):
            d = wahl_combo.itemData(i)
            if d:
                cat_combo.setCurrentText(d[0])
                mat_combo.setCurrentText(d[1])

        def star_zeigen(*_):
            n = mat_combo.currentText()
            star_btn.blockSignals(True)
            star_btn.setChecked(n in liste("werkstoff_favoriten"))
            star_btn.setEnabled(bool(n) and mat_combo.isEnabled())
            star_btn.blockSignals(False)

        def star_schalten(an):
            favs = [n for n in liste("werkstoff_favoriten") if n != mat_combo.currentText()]
            einst.setValue("werkstoff_favoriten", ([mat_combo.currentText()] + favs)[:12] if an else favs)
            wahl_fuellen()

        such_edit.textChanged.connect(wahl_fuellen)
        wahl_combo.activated.connect(wahl_gewaehlt)
        star_btn.toggled.connect(star_schalten)
        mat_combo.currentIndexChanged.connect(star_zeigen)
        wahl_fuellen()
        star_zeigen()
        such_zeile = QHBoxLayout()
        such_zeile.addWidget(such_edit, 2)
        such_zeile.addWidget(wahl_combo, 3)
        such_zeile.addWidget(star_btn)
        layout.addRow("Schnellwahl:", such_zeile)
        layout.addRow("Kategorie:", cat_combo)
        layout.addRow("Material:", mat_combo)
        layout.addRow(f"E-Modul ({us_}):", input_e)
        layout.addRow("Querkontraktionszahl (nu):", input_nu)
        layout.addRow(f"Dichte ({UN.einheit('D')}):", input_rho)
        layout.addRow(f"Streckgrenze Re/Rp0,2 ({us_}):", input_re)
        layout.addRow(sprod_cb)
        layout.addRow(f"Zugfestigkeit Rm ({us_}):", input_rm)
        layout.addRow("Wärmeausdehnung α (10⁻⁶/K):", input_alpha)
        layout.addRow("Wärmeleitfähigkeit λ (W/(m·K)):", input_lam)
        layout.addRow("Spezifische Wärmekapazität c (J/(kg·K)):", input_c)
        layout.addRow("Werkstoffgrenze T_max (°C):", input_tmax)
        layout.addRow("Verhalten (nur Exact-Modus):", nl_btn)
        starr_hinweis = QLabel("Starrer Körper: kein E-Modul und keine Querkontraktion nötig (verformt sich nicht).")
        starr_hinweis.setStyleSheet("color: #909090;")         # U113: „starr“ statt E-Modul anzeigen
        starr_hinweis.setWordWrap(True)
        layout.addRow(starr_hinweis)

        def _starr_sicht(*_):
            an = cat_combo.currentText() == STARR
            for w in (input_e, input_nu):
                layout.labelForField(w).setVisible(not an)
                w.setVisible(not an)
            starr_hinweis.setVisible(an)
        part_combo.currentIndexChanged.connect(on_part_change)
        on_part_change()                                          # Anfangszustand: Gruppe „Manuell“/„Starrer Körper“, Werte des Bauteils

        def kat_neu(wunsch):
            """Gruppenliste neu füllen (nach Speichern/Löschen eigener Werkstoffe); fehlt die Gruppe, auf eine vorhandene wechseln."""
            cat_combo.blockSignals(True)
            cat_combo.clear()
            cat_combo.addItems(kat_liste())
            cat_combo.setCurrentText(wunsch if cat_combo.findText(wunsch) >= 0 else "Manuell")
            cat_combo.blockSignals(False)
            update_mat_combo()

        def eigenen_sichern():
            from PySide6.QtWidgets import QInputDialog
            from src.materials import eigenen_speichern, kategorien, EIGENE_KATEGORIE
            name, ok = QInputDialog.getText(dialog, "Eigenen Werkstoff speichern", "Name des Werkstoffs:",
                                            text=mat_combo.currentText() if cat_combo.currentText() == "Eigene" else "")
            if not ok or not name.strip():
                return
            # WS2: Kategorie wählbar – der Werkstoff steht unter „Eigene“ und zusätzlich in dieser Gruppe
            kats = kategorien()
            nur_eigene = "Nur unter „Eigene“"
            vorschlag = cat_combo.currentText() if cat_combo.currentText() in kats else nur_eigene
            kat_dlg = QInputDialog(dialog)
            kat_dlg.setObjectName("werkstoff_kategorie_dialog")
            kat_dlg.setWindowTitle("Eigenen Werkstoff speichern")
            kat_dlg.setLabelText("Kategorie (der Werkstoff erscheint unter „Eigene“ und in dieser Gruppe):")
            kat_dlg.setComboBoxItems(kats + [nur_eigene])
            kat_dlg.setTextValue(vorschlag)
            if kat_dlg.exec() != QDialog.Accepted:
                return
            wahl = kat_dlg.textValue()
            kategorie = None if wahl == nur_eigene else wahl
            try:
                eigenen_speichern(name, {**self._material_aus_feldern(input_e, input_nu, input_rho, input_re, input_rm,
                                                                      sprod_cb, input_alpha, input_lam, input_c,
                                                                      input_tmax), **nl}, kategorie=kategorie)
            except ValueError as e:
                QMessageBox.warning(dialog, "Werkstoff speichern", str(e) if str(e) else "Bitte gültige Zahlen eingeben!")
                return
            MATERIAL_DB.clear()
            MATERIAL_DB.update(bibliothek())
            kat_neu(kategorie or EIGENE_KATEGORIE)
            mat_combo.setCurrentText(name.strip())
            self.statusBar().showMessage(f"Werkstoff „{name.strip()}“ gespeichert (unter „Eigene“"
                                         + (f" und „{kategorie}“" if kategorie else "") + ")")

        def eigenen_entfernen():
            from src.materials import eigenen_loeschen
            name = mat_combo.currentText()
            if not materials_db.get(cat_combo.currentText(), {}).get(name, {}).get("eigen"):
                QMessageBox.information(dialog, "Werkstoff löschen", "Nur eigene Werkstoffe lassen sich löschen.")
                return
            if eigenen_loeschen(name):
                MATERIAL_DB.clear()
                MATERIAL_DB.update(bibliothek())
                kat_neu(cat_combo.currentText())                 # WS1: war es der letzte eigene, verschwindet die Gruppe „Eigene“
                self.statusBar().showMessage(f"Eigener Werkstoff „{name}“ gelöscht")
        lib_row = QHBoxLayout()
        save_btn = QPushButton("Als eigenen Werkstoff speichern …")
        del_btn = QPushButton("Eigenen löschen")
        save_btn.clicked.connect(eigenen_sichern)
        del_btn.clicked.connect(eigenen_entfernen)
        lib_row.addWidget(save_btn)
        lib_row.addWidget(del_btn)
        layout.addRow(lib_row)

        # U2: ungültige Werte sofort rot, OK/Anwenden gesperrt
        dialog.schutz(
                     [(input_e, "positiv", "E-Modul"), (input_nu, "nu", "Querkontraktion ν"),
                      (input_rho, "positiv", "Dichte"), (input_re, "leer_ok_positiv", "Streckgrenze"),
                      (input_rm, "leer_ok_positiv", "Zugfestigkeit"),
                      (input_alpha, "leer_ok_positiv", "Wärmeausdehnung α"),
                      (input_lam, "leer_ok_positiv", "Wärmeleitfähigkeit λ"), (input_c, "leer_ok_positiv", "Wärmekapazität c"),
                      (input_tmax, "zahl_leer_ok", "Werkstoffgrenze T_max")])
        
        def uebernehmen():
            if cat_combo.currentText() != "Manuell" and mat_combo.currentText():      # UX1: „zuletzt benutzt“
                zl = [n for n in liste("werkstoff_zuletzt") if n != mat_combo.currentText()]
                einst.setValue("werkstoff_zuletzt", ([mat_combo.currentText()] + zl)[:8])
            try:
                vals = self._material_aus_feldern(input_e, input_nu, input_rho, input_re, input_rm, sprod_cb, input_alpha, input_lam, input_c,
                                                  input_tmax)
            except ValueError:
                QMessageBox.warning(self, "Fehler", "Bitte gültige Zahlen eingeben!")
                return False
            vals.update(nl)                                            # WD1: nichtlinearer Teil (leer = linear)
            if cat_combo.currentText() not in ("Manuell", STARR) and mat_combo.isEnabled() and mat_combo.currentText():
                vals["bib_gruppe"] = cat_combo.currentText()          # WK1 (N69): Wahl aus der Liste merken (Anzeige beim
                vals["bib_name"] = mat_combo.currentText()            # nächsten Öffnen, speichern/laden mit dem Projekt)
            i = part_combo.currentIndex() - 1
            if i < 0:
                for k_ in ("Re", "Rm", "sprod", "alpha", "lam", "c", "t_max", "bib_gruppe", "bib_name") + NL_FELDER:  # leeres Feld = keine Streckgrenze / Zugfestigkeit
                    self.material.pop(k_, None)
                self.material.update(vals)
                for j in range(len(self.cad_parts)):               # WS1: „Alle Bauteile“ gilt wirklich für alle (auch mit eigenem/starrem Werkstoff)
                    if len(self.cad_parts) > 1:
                        self.part_materials[j] = dict(vals)
                if einzeln_modell:                                 # PL1 (N48): kein verdeckender Bauteil-Werkstoff mehr
                    self.part_materials.pop(0, None)
                self.statusBar().showMessage(f"Material aktualisiert: E={_anz_zahl(self.material['E'], 'S')} {UN.einheit('S')}, "
                                             f"nu={self.material['nu']}, rho={_anz_zahl(self.material['rho'], 'D')} {UN.einheit('D')}")
            elif reset_cb.isChecked():
                self.part_materials.pop(i, None)
                self.statusBar().showMessage(f"{self.cad_parts[i].get('name')}: Standard-Werkstoff")
            else:
                if cat_combo.currentText() == STARR:
                    vals["starr"] = True
                self.part_materials[i] = vals
                self.statusBar().showMessage(f"{self.cad_parts[i].get('name')}: E={_anz_zahl(vals['E'], 'S')} {UN.einheit('S')}, "
                                             f"nu={vals['nu']}, rho={_anz_zahl(vals['rho'], 'D')} {UN.einheit('D')}")

            self._mark_results_stale("Werkstoff geändert")
            if danach is not None:
                danach()
            return True

        dialog.uebernehmen_setzen(uebernehmen)
        return self._bf_zeigen(dialog)
