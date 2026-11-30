"""Lastfälle des Hauptfensters (N3, A3): Lastfall-Tabelle, Auswahl, Umbenennen, Schnappschüsse, Vergleich, Rechnen-Menü.
Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer

from src import units as UN
from src.fenster.hilfen import _anz_zahl, bc_art, bc_display_text, bc_tree_label


def _moment_pfeil(pv, np, v, tc, scale):
    """OP3: Drehmoment-Pfeil (Achse als Pfeil plus Drehbogen, wie beim Anlegen) für die Richtung v (Einheitsvektor) um tc."""
    gerade = pv.Arrow(start=tuple(tc - v * scale), direction=tuple(v), scale=scale)
    try:
        radius, tube = scale * 0.4, scale * 0.05
        th = np.linspace(0, 1.5 * np.pi, 30)
        pts = np.column_stack((radius * np.cos(th), radius * np.sin(th), np.zeros_like(th)))
        bogen = pv.Spline(pts).tube(radius=tube)
        kegel = pv.Cone(center=pts[-1], direction=np.array([-np.sin(th[-1]), np.cos(th[-1]), 0]),
                        radius=tube * 2.5, height=tube * 6)
        bogen = bogen + kegel
        z = np.array([0.0, 0.0, 1.0])
        achse = np.cross(z, v)
        if np.linalg.norm(achse) > 1e-9:
            bogen.rotate_vector(achse, float(np.degrees(np.arccos(np.clip(np.dot(z, v), -1.0, 1.0)))),
                                point=[0, 0, 0], inplace=True)
        elif np.dot(z, v) < 0:
            bogen.rotate_y(180, point=[0, 0, 0], inplace=True)
        bogen.translate(tc, inplace=True)
        return gerade + bogen
    except Exception:
        return gerade


class LastfaelleMixin:
    # ------------------------------------------------------------------ Lastfälle (ab v3.15.0, Doku 11)
    LOAD_TYPES = ("force", "displacement", "thermal")

    def _load_case_numbers(self):
        """Nummern der Lastfälle (aufsteigend): Spalten der Lastfall-Tabelle bzw. Lastfall-Nummern der Lasten; [1] ohne
        Angaben."""
        from src.ui.load_case_table import case_numbers
        nums = set(case_numbers([b for b in self._active_bcs() if b.get("type") != "gravity"]))
        g = getattr(self, "gravity_load_cases", None) or {}
        if g:
            nums |= set(range(1, max(int(x) for x in g) + 1))
        return sorted(nums)

    def _has_load_case_table(self):
        return any(b.get("load_cases") for b in self._active_bcs()) or bool(getattr(self, "gravity_load_cases", None))

    def _bcs_for_load_case(self, k):
        """Randbedingungen eines Lastfalls: Lager (an) und Lasten mit ihrem Wert in diesem Lastfall (Tabelle, v3.15.1),
        sonst alle Lager plus die Lasten mit dieser Lastfall-Nummer; Schwerkraft nach Tabelle (Standard: an)."""
        from src.ui.load_case_table import bc_in_case
        out = []
        for b in self._active_bcs():                 # deaktivierte (abgewählte) Randbedingungen nicht rechnen (H9)
            if b.get("type") == "gravity":
                if float((getattr(self, "gravity_load_cases", None) or {}).get(str(int(k)), 1.0)):
                    out.append(b)
                continue
            if b.get("type") == "thermal":           # Wärme-Randbedingungen gehören nicht in die Mechanikrechnung (TM1)
                continue
            b2 = bc_in_case(b, k)
            if b2 is not None:
                out.append(b2)
        return out

    def _mechanik_bcs(self):
        """Aktive Randbedingungen der Mechanik: ohne Wärme-Randbedingungen (type "thermal", TM1)."""
        return [b for b in self._active_bcs() if b.get("type") != "thermal"]

    def _waerme_bcs_fuer_lastfall(self, k):
        """Wärme-Randbedingungen (type "thermal") eines Lastfalls mit ihrem Wert in diesem Lastfall (Tabelle, 0 = aus). Die
        Wärmerechnung (TM2/TR1) nimmt diese Liste; die Mechanik sieht sie nie (_bcs_for_load_case)."""
        from src.ui.load_case_table import bc_in_case
        out = []
        for b in self._active_bcs():
            if b.get("type") != "thermal":
                continue
            b2 = bc_in_case(b, k)
            if b2 is not None:
                out.append(b2)
        return out

    def _fill_solve_menu(self):
        self.solve_menu.clear()
        self.solve_menu.addAction("Alle Lastfälle rechnen", lambda: self.on_solve())
        nums = self._load_case_numbers()
        if len(nums) > 1:
            self.solve_menu.addSeparator()
            for k in nums:
                self.solve_menu.addAction(f"Nur {self._load_case_title(k)}", lambda k=k: self.on_solve(case=k))

    def _load_case_rows(self):
        """Zeilen des Modellbaums mit Lastfall-Spalten: [(Zeile, Randbedingung oder "gravity")]."""
        by_key = {b.get("key"): b for b in self.bcs if b.get("type") in ("support", "temperature") + self.LOAD_TYPES}
        out = []
        for r in range(self.setup_model.rowCount()):
            d = self.setup_model.item(r, 0).data() if self.setup_model.item(r, 0) is not None else None
            if d == "gravity":
                out.append((r, "gravity"))
            elif d in by_key:
                out.append((r, by_key[d]))
        return out

    def _n_load_case_columns(self):
        n = max(self._load_case_numbers())
        return max(n, int(getattr(self, "_extra_case_columns", 0) or 0))

    def _sync_load_case_columns(self):
        """Spalten „LF 1 … LF n“ im Modellbaum aus den Daten neu füllen (Lager/Schwerkraft: Kästchen, Lasten: Wert)."""
        if getattr(self, "_lc_syncing", False) or not hasattr(self, "setup_tree"):
            return
        self._temperatur_zeilen_sync()               # Temperatur-Zeilen (W2) vor den Spalten herstellen
        from src.ui.load_case_table import is_switch, case_value, fmt, is_vector, case_vector, fmt_vec, VECTOR_ROLE
        self._lc_syncing = True
        try:
            n = self._n_load_case_columns()
            m = self.setup_model
            m.setColumnCount(1 + n)
            names = getattr(self, "load_case_names", None) or {}
            m.setHorizontalHeaderLabels(["Setup"] + [f"LF {k}" + (f": {names[str(k)]}" if names.get(str(k)) else "")
                                                     for k in range(1, n + 1)])
            any_vec = False
            rows = dict(self._load_case_rows())
            g = getattr(self, "gravity_load_cases", None) or {}
            # MS2: Werkstoffzeilen zeigen den Werkstoff je Lastfall (mehrere Lastfälle oder eigener Werkstoff)
            mat_rows = self._lf_werkstoff_zeilen() if self._lf_werkstoff_spalten_zeigen() else {}
            for r in range(m.rowCount()):
                bc = rows.get(r)
                for k in range(1, n + 1):
                    it = QStandardItem()
                    if r in mat_rows:
                        self._lf_werkstoff_zelle(it, k, mat_rows[r])
                    elif bc is None:
                        it.setFlags(Qt.ItemIsEnabled)
                    elif bc == "gravity":
                        it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        it.setCheckState(Qt.Checked if float(g.get(str(k), 1.0)) else Qt.Unchecked)
                    elif is_switch(bc):
                        it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        it.setCheckState(Qt.Checked if case_value(bc, k) else Qt.Unchecked)
                    elif is_vector(bc):                    # alle drei Komponenten je Lastfall (v3.16.0)
                        any_vec = True
                        it.setFlags(Qt.ItemIsEditable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        art_ = bc_art(bc)                     # F16: Zellen in den gewählten Einheiten
                        it.setText(fmt_vec([None if c is None else _anz_zahl(c, art_) for c in case_vector(bc, k)]))
                        it.setData(True, VECTOR_ROLE)         # Bearbeiten: je Komponente ein Feld (v4.2.22)
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                        it.setToolTip(f"Vektor in diesem Lastfall in {UN.einheit(art_)} (Doppelklick: Felder X, Y, Z; "
                                      "leer = 0, alle 0 = aus)")
                    else:
                        it.setFlags(Qt.ItemIsEditable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        art_ = bc_art(bc)
                        it.setText(fmt(_anz_zahl(case_value(bc, k), art_)))
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                        it.setToolTip(f"Wert in diesem Lastfall in {UN.einheit(art_)} (0 = aus); "
                                      + ("Temperaturänderung ΔT des Bauteils" if bc.get("type") == "temperature"
                                         else "Richtung wie definiert"))
                    m.setItem(r, k, it)
            hdr = self.setup_tree.header()
            hdr.setStretchLastSection(False)
            hdr.setSectionResizeMode(0, QHeaderView.Stretch)
            for k in range(1, n + 1):
                hdr.setSectionResizeMode(k, QHeaderView.Interactive)
                self.setup_tree.setColumnWidth(k, 120 if any_vec or names.get(str(k)) else 62)
            if not getattr(self, "_lc_header_connected", False):   # Doppelklick auf „LF k“: Lastfall benennen
                hdr.sectionDoubleClicked.connect(self._rename_load_case_column)
                self.setup_tree.doubleClicked.connect(self._lf_werkstoff_doppelklick)   # MS2: Werkstoff je Lastfall
                self._lc_header_connected = True
            self.del_case_btn.setEnabled(n > 1)
        finally:
            self._lc_syncing = False

    def _on_load_case_cell_changed(self, item):
        """Zelle „LF k“ geändert → Wert/Schalter in die Lastfall-Tabelle der Randbedingung übernehmen."""
        if getattr(self, "_lc_syncing", False):
            return
        from src.ui.load_case_table import is_switch, case_entry, is_vector, parse_entry
        bc = dict(self._load_case_rows()).get(item.row())
        if bc is None:
            return
        k = item.column()
        n = self._n_load_case_columns()
        if bc == "gravity":
            g = getattr(self, "gravity_load_cases", None) or {}
            self.gravity_load_cases = {str(j): float(g.get(str(j), 1.0)) for j in range(1, n + 1)}
            self.gravity_load_cases[str(k)] = 1.0 if item.checkState() == Qt.Checked else 0.0
        else:
            tab = {str(j): case_entry(bc, j) for j in range(1, n + 1)}
            if is_switch(bc):
                tab[str(k)] = 1.0 if item.checkState() == Qt.Checked else 0.0
            else:
                try:
                    eintrag = parse_entry(item.text(), is_vector(bc))
                    art_ = bc_art(bc)                          # F16: Eingabe in gewählter Einheit → intern
                    tab[str(k)] = ([None if c is None else UN.intern(c, art_) for c in eintrag]
                                   if isinstance(eintrag, list) else UN.intern(eintrag, art_))
                except ValueError:
                    self.statusBar().showMessage(f"Lastfall {k}: „{item.text()}“ ungültig (Zahl oder bei Vektor-Lasten "
                                                 "„x; y; z“) – zurückgesetzt.")
                    QTimer.singleShot(0, self._sync_load_case_columns)
                    return
            bc["load_cases"] = tab
            from src.ui.load_case_table import wert_aus_tabelle
            if wert_aus_tabelle(bc):                              # N49: ein Wert – Feld, Baum, Fenster und Rechnung folgen der Zelle
                self._bc_neu_zeichnen(bc)
        self._mark_results_stale("Lastfall-Tabelle geändert")
        self._refresh_load_case_labels()
        QTimer.singleShot(0, self._sync_load_case_columns)

    def _bc_neu_zeichnen(self, bc):
        """Randbedingung mit ihrem (geänderten) Wert neu aufbauen: Pfeil, Beschriftung, Baum; offenes Eigenschaftsfeld folgt (N49)."""
        from src.fenster.hilfen import EXTRA_BC_KEYS
        key = bc.get("key")
        for act in self.actors.pop(key, []):
            self.plotter.remove_actor(act)
        extra = {**{k: bc[k] for k in EXTRA_BC_KEYS if bc.get(k) is not None}, "active": bool(bc.get("active", True))}
        self._apply_bc_to_selection(bc["type"], bc["subtype"], bc["value"], bc.get("display"),
                                    override_faces=bc.get("face_entries"), existing_key=key,
                                    torque_center=bc.get("torque_center"), extra=extra)
        self._eigenschaften_folgen(key)

    def _eigenschaften_folgen(self, key):
        """Zeigt das Eigenschaftsfeld gerade diese Randbedingung, wird es mit den aktuellen Werten neu aufgebaut (N49)."""
        try:
            sel = self.setup_tree.selectionModel().selectedRows(0)
            if len(sel) != 1:
                return
            it = self.setup_model.itemFromIndex(sel[0])
            if it is not None and it.data() == key and getattr(self, "_bc_offen", None) is None:
                self.on_tree_selection(self.setup_tree.selectionModel().selection(), None)
        except Exception:                          # noqa: BLE001 – die Anzeige darf die Änderung nie verhindern
            pass

    def add_load_case_column(self):
        """Weitere Lastfall-Spalte: Lager/Schwerkraft/Temperatur an, Lasten 0."""
        from src.ui.load_case_table import case_entry
        n = self._n_load_case_columns() + 1
        for _, bc in self._load_case_rows():
            if bc == "gravity":
                g = getattr(self, "gravity_load_cases", None) or {}
                self.gravity_load_cases = {str(j): float(g.get(str(j), 1.0)) for j in range(1, n + 1)}
            else:
                tab = {str(j): case_entry(bc, j) for j in range(1, n)}
                if bc.get("type") == "temperature":                # ΔT wirkt in der neuen Spalte wie ein Lager (an)
                    tab[str(n)] = float(bc.get("value") or 0.0)
                else:
                    tab[str(n)] = 1.0 if bc.get("type") not in self.LOAD_TYPES else 0.0
                bc["load_cases"] = tab
        self._extra_case_columns = n
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        self._mark_modified("Lastfall-Spalte hinzugefügt")
        self._mark_results_stale("Lastfall hinzugefügt")      # U134
        return n

    def remove_load_case_column(self, k=None):
        """Lastfall-Spalte k entfernen (ohne Angabe: die letzte); die höheren Lastfälle rücken nach (N80). Rückgabe: neue
        Zahl der Lastfälle."""
        n = self._n_load_case_columns()
        if n <= 1:
            return n
        k = n if k is None else int(k)
        if not 1 <= k <= n:
            return n

        def ohne(tab):                                          # Tabelle {"Lastfall": Wert} ohne k, höhere rücken nach
            return {str(int(j) - (1 if int(j) > k else 0)): v for j, v in tab.items() if int(j) != k}
        for b in self.bcs:
            if isinstance(b.get("load_cases"), dict):
                b["load_cases"] = ohne(b["load_cases"])
            if not b.get("load_cases"):
                b.pop("load_cases", None)
                lc = int(b.get("load_case") or 1)
                if lc == k:
                    b["load_case"] = 1
                elif lc > k:
                    b["load_case"] = lc - 1
        if getattr(self, "gravity_load_cases", None):
            self.gravity_load_cases = ohne(self.gravity_load_cases) or None
        if getattr(self, "load_case_names", None):
            self.load_case_names = ohne(self.load_case_names) or None
        if getattr(self, "load_case_materials", None):          # MS2: Werkstoff je Lastfall rückt mit
            self.load_case_materials = ohne(self.load_case_materials) or None
        al = int(getattr(self, "ansicht_lf", 1) or 1)
        self.ansicht_lf, self.ansicht_schritt = (1 if al == k else al - (1 if al > k else 0)), 1
        self._extra_case_columns = n - 1
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        self._mark_modified("Lastfall-Spalte entfernt")
        self._mark_results_stale("Lastfall entfernt")         # U134: Ergebnis zeigt sonst einen Lastfall, den es nicht mehr gibt
        return n - 1

    def lastfall_auswahl_dialog(self):
        """N80/N79: Auswahl der zu entfernenden Lastfälle (Kästchen, Vorgabe der aktive Lastfall der Ansicht; „Keine“ wählt alle ab).
        Rückgabe: Liste der Lastfall-Nummern oder None bei Abbruch."""
        from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)
        nums = list(range(1, self._n_load_case_columns() + 1))
        aktiv = int(getattr(self, "ansicht_lf", 1) or 1)
        dlg = QDialog(self)
        dlg.setWindowTitle("Lastfall entfernen")
        lay = QVBoxLayout(dlg)
        info = QLabel("Welche Lastfälle sollen entfernt werden? Die Werte der gewählten Lastfälle gehen verloren, die höheren "
                      "Lastfälle rücken nach. Ein vorhandenes Ergebnis wird veraltet (neu rechnen nötig). Mindestens ein "
                      "Lastfall bleibt.")
        info.setWordWrap(True)
        lay.addWidget(info)
        boxen = []
        for k in nums:
            cb = QCheckBox(self._load_case_title(k))
            cb.setChecked(k == aktiv)
            lay.addWidget(cb)
            boxen.append(cb)
        zeile = QHBoxLayout()
        keine = QPushButton("Keine")
        keine.setToolTip("Alle Kästchen abwählen")
        keine.clicked.connect(lambda *_: [c.setChecked(False) for c in boxen])
        zeile.addWidget(keine)
        zeile.addStretch(1)
        lay.addLayout(zeile)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok = bb.button(QDialogButtonBox.Ok)
        ok.setText("Entfernen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")

        def pruefen():
            n_an = sum(c.isChecked() for c in boxen)
            ok.setEnabled(0 < n_an < len(boxen))
        for c in boxen:
            c.toggled.connect(lambda *_: pruefen())
        pruefen()
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._lastfall_entfernen_dialog = (dlg, boxen, keine, ok)      # für Tests
        if dlg.exec() != QDialog.Accepted:
            return None
        return [k for k, c in zip(nums, boxen) if c.isChecked()] or None

    def on_remove_load_case_click(self):
        """U134/N80: Knopf „Lastfall entfernen“ – der Nutzer wählt, welche Lastfälle gehen (Vorgabe: der aktive); die Auswahl ist
        zugleich die Rückfrage."""
        if self._n_load_case_columns() <= 1:
            return
        wahl = self.lastfall_auswahl_dialog()
        if not wahl:
            return
        for k in sorted(wahl, reverse=True):                  # von hinten: die Nummern der übrigen ändern sich nicht
            self.remove_load_case_column(k)

    def set_load_case_table(self, values, gravity=None):
        """Werte der Lastfall-Tabelle übernehmen: values[i][k-1] je Lager/Last (Reihenfolge wie im Modellbaum),
        gravity: [an/aus je Lastfall] oder None."""
        bcs = [b for b in self.bcs if b.get("type") in ("support", "temperature") + self.LOAD_TYPES]
        for b, vals in zip(bcs, values):
            b["load_cases"] = {str(k + 1): ([None if c is None else float(c) for c in v] if isinstance(v, (list, tuple))
                                            else float(v)) for k, v in enumerate(vals)}
        if gravity is not None:
            self.gravity_load_cases = {str(k + 1): float(v) for k, v in enumerate(gravity)}
        self._extra_case_columns = max((len(v) for v in values), default=1)
        self._refresh_load_case_labels()
        self._sync_load_case_columns()
        self._mark_modified("Lastfall-Tabelle geändert")
        nums = self._load_case_numbers()
        self.statusBar().showMessage(f"Lastfall-Tabelle übernommen: {len(nums)} Lastfälle – „Rechnen“ rechnet alle, "
                                     "Pfeil am Knopf: einen.")
        return True

    def _wert_text(self, b, k=None):
        """U111 (Ein Wert, eine Quelle): Beschriftung einer Randbedingung aus ihren Komponenten. Mit Lastfall k der Wert
        dieses Lastfalls aus der Tabelle (bc_in_case); ohne k der gespeicherte Wert. Der gespeicherte Text „display“
        bleibt nur für Lager und Temperatur (hier stand bisher der Dialogwert, U104)."""
        if b.get("type") not in self.LOAD_TYPES:
            return b.get("display") or b.get("subtype") or ""
        from src.ui.load_case_table import bc_in_case
        if b.get("value") in (None, "") or callable(b.get("u_field")):
            return b.get("display") or b.get("subtype") or ""      # Verschiebungsfeld u. Ä.: kein Komponentenwert
        try:
            if k is None and isinstance(b.get("load_cases"), dict) and len(self._load_case_numbers()) > 1:
                texte = {n: self._wert_text(b, n) for n in self._load_case_numbers()}
                wirksam = {n: t for n, t in texte.items() if t != "–"}
                if len(set(wirksam.values())) > 1:           # Werte je Lastfall verschieden → alle nennen (U104)
                    return "; ".join(f"LF {n}: {t}" for n, t in wirksam.items())
                if wirksam:
                    return next(iter(wirksam.values()))
            c = bc_in_case(b, k) if k is not None else b
            if c is None:                                    # in diesem Lastfall nicht wirksam
                return "–"
            return bc_display_text(c["type"], c.get("subtype"), c.get("value"), c.get("art"), c.get("t_umgebung"))
        except (TypeError, ValueError, KeyError):
            return b.get("display") or b.get("subtype") or ""

    # ---- Ansicht „Lastfall × Schritt“ (UA9): Liste im Band, Weiter-Knopf; Lastpfeile und Meldung folgen ----
    def _ansicht_leiste_bauen(self, gruppe):
        """Liste „Lastfall n · Schritt s“ und Knöpfe ◀ / Weiter ▶ in die Band-Gruppe „Lastfälle“ einbauen."""
        from PySide6.QtWidgets import QComboBox, QPushButton
        self.ansicht_lf, self.ansicht_schritt = 1, 1
        self.ansicht_combo = gruppe.add(QComboBox())
        self.ansicht_combo.setMinimumWidth(170)
        self.ansicht_combo.setToolTip("Ansicht wählen: Lastfall und Lastschritt. Die Lastpfeile zeigen diese Einstellung, "
                                      "die Statuszeile nennt alle Werte.")
        self.ansicht_combo.activated.connect(self._ansicht_gewaehlt)
        self.ansicht_zurueck_btn = gruppe.add(QPushButton("Zurück"))
        self.ansicht_zurueck_btn.setToolTip("Vorherige Einstellung (Lastfall/Schritt)")
        self.ansicht_zurueck_btn.clicked.connect(lambda *_: self.ansicht_weiter(-1))
        self.ansicht_weiter_btn = gruppe.add(QPushButton("Weiter"))
        self.ansicht_weiter_btn.setToolTip("Nächste Einstellung (Lastfall/Schritt) – schaltet durch alle Kombinationen")
        self.ansicht_weiter_btn.clicked.connect(lambda *_: self.ansicht_weiter(1))
        self._ansicht_aktualisieren()

    def _ansicht_liste(self):
        """[(Lastfall, Schritt)] aller Kombinationen: Lastfälle der Reihe nach, darin Schritt 1 … N."""
        n = max(self.schrittzahl_modell(), 1)
        return [(lf, s) for lf in self._load_case_numbers() for s in range(1, n + 1)]

    def _ansicht_aktualisieren(self):
        """Liste neu füllen (Lastfälle oder Schritte haben sich geändert); Auswahl bleibt, sonst Lastfall 1, Schritt 1."""
        if not hasattr(self, "ansicht_combo"):
            return
        liste = self._ansicht_liste()
        n = max(self.schrittzahl_modell(), 1)
        if (self.ansicht_lf, self.ansicht_schritt) not in liste:
            self.ansicht_lf, self.ansicht_schritt = 1, 1
        c = self.ansicht_combo
        c.blockSignals(True)
        c.clear()
        for lf, s in liste:
            c.addItem(f"Lastfall {lf} · Schritt {s}" + (f" von {n}" if n > 1 else ""), (lf, s))
        c.setCurrentIndex(liste.index((self.ansicht_lf, self.ansicht_schritt)))
        c.blockSignals(False)
        mehr = len(liste) > 1
        for w_ in (c, self.ansicht_zurueck_btn, self.ansicht_weiter_btn):
            w_.setEnabled(mehr)
        self._lastpfeile_aktualisieren()

    def _ansicht_gewaehlt(self, i):
        lf, s = self.ansicht_combo.itemData(i)
        self.ansicht_lf, self.ansicht_schritt = int(lf), int(s)
        self._lastpfeile_aktualisieren()
        self.statusBar().showMessage(f"Ansicht Lastfall {lf}, Schritt {s}:  " + self._ansicht_text(lf, s))

    def ansicht_weiter(self, richtung=1):
        """Nächste (1) bzw. vorherige (−1) Kombination Lastfall/Schritt, am Ende wieder von vorn."""
        liste = self._ansicht_liste()
        try:
            i = liste.index((self.ansicht_lf, self.ansicht_schritt))
        except ValueError:
            i = 0
        i = (i + int(richtung)) % len(liste)
        self.ansicht_combo.setCurrentIndex(i)
        self._ansicht_gewaehlt(i)

    def _ansicht_text(self, lf, s):
        """Alle Einstellungen im Lastfall lf, Schritt s als eine Zeile (Vektor-Lasten mit Komponenten, „frei“, Lager an/aus)."""
        from src.ui.load_case_table import bc_in_case, case_value
        from src.bc_arten import art_von_bc, schritt_faktor
        from src.fenster.lastschritte import _VEKTOR_NAMEN, ist_vektor_zeile, vektor_text
        n = max(self.schrittzahl_modell(), 1)
        teile = []
        for b in self._active_bcs():
            typ = b.get("type")
            try:
                if typ == "support":
                    teile.append(f"Lager {b.get('subtype', '')} " + ("an" if case_value(b, lf) else "aus"))
                elif typ in self.LOAD_TYPES:
                    c = bc_in_case(b, lf)
                    if c is None:
                        continue
                    if ist_vektor_zeile(c):
                        teile.append(f"{_VEKTOR_NAMEN[art_von_bc(c)]} {vektor_text(c, s, n)}")
                    else:
                        f = schritt_faktor(c, s, n)
                        wert = c.get("value")
                        wert = [None if x is None else float(x) * f for x in wert] if isinstance(wert, (list, tuple)) \
                            else float(wert) * f
                        teile.append(bc_display_text(c["type"], c.get("subtype"), wert, c.get("art"), c.get("t_umgebung")) if f
                                     else f"{c.get('subtype', '')} aus")
            except (TypeError, ValueError, KeyError):
                continue
        return "  ·  ".join(teile) if teile else "keine Randbedingungen"

    def _weg_referenz(self):
        """Größter Betrag einer vorgegebenen Verschiebung über alle Lastfälle und Schritte (mm): Bezug für die Pfeillänge."""
        import numpy as np
        from src.bc_arten import schritt_faktor
        from src.ui.load_case_table import bc_in_case
        n = max(self.schrittzahl_modell(), 1)
        ref = 0.0
        for b in self.bcs:
            if b.get("type") != "displacement" or callable(b.get("u_field")):
                continue
            for k in self._load_case_numbers():
                c = bc_in_case(b, k)
                if c is None:
                    continue
                w = c.get("value")
                try:
                    betrag = float(np.linalg.norm([float(x or 0.0) for x in w])) if isinstance(w, (list, tuple)) else abs(float(w))
                except (TypeError, ValueError):
                    continue
                ref = max(ref, betrag * max(abs(schritt_faktor(c, j, n)) for j in range(1, n + 1)))
        return ref

    def _weg_pfeil(self, pv, np, b, c, s, n, R_, mitte, scale, ref):
        """N78: Pfeil einer vorgegebenen Verschiebung im Lastfall (c = Randbedingung im Lastfall) und Schritt s: Richtung der
        Bewegung, Länge wächst mit dem Betrag (kürzester Pfeil bei kleinem Weg, längster beim größten Weg des Projekts);
        „frei“ gesperrt = ohne Beitrag, Weg 0 = kein Pfeil."""
        from src.bc_arten import Art, art_von_bc, schritt_faktor
        from src.fenster.lastschritte import vektor_komponenten
        try:
            art = art_von_bc(c)
            wert = c.get("value")
            if callable(c.get("u_field")) or wert is None:
                return None
            if art == Art.VERSCHIEBUNG_VEKTOR and isinstance(wert, (list, tuple)):
                vec = np.array([0.0 if x is None else float(x) for x in vektor_komponenten(c, s, n)], dtype=float)
                richtung = R_ @ vec
            elif art == Art.VERSCHIEBUNG_NORMAL:
                fl = b["faces"][0]
                nv = fl.normal_at(fl.center())
                richtung = -float(wert) * schritt_faktor(c, s, n) * np.array([nv.X, nv.Y, nv.Z])   # positiv = ins Bauteil hinein
                vec = richtung
            else:
                return None
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            return None
        betrag = float(np.linalg.norm(vec))
        if betrag < 1e-12:
            return None
        v = richtung / float(np.linalg.norm(richtung))
        laenge = scale * (0.4 + 1.1 * min(betrag / ref, 1.0) if ref > 0 else 1.0)
        try:
            fl = b["faces"][0]
            nv = fl.normal_at(fl.center())
            hinaus = float(np.dot(v, [nv.X, nv.Y, nv.Z])) > 0.05          # wie bei der Kraft (VK1)
        except (KeyError, IndexError, AttributeError, TypeError):
            hinaus = False
        start = tuple(mitte if hinaus else mitte - v * laenge)
        return pv.Arrow(start=start, direction=tuple(v), scale=laenge)

    def _lastpfeile_aktualisieren(self, nur=None):
        """Lastpfeile (Kraft als Vektor, vorgegebene Verschiebung N78) zeigen die Richtung der Last in der gewählten Ansicht
        (Lastfall, Schritt; Standard Lastfall 1, Schritt 1). nur: Schlüssel einer einzelnen Randbedingung. Bisher wurde der
        Pfeil nur beim Anlegen aus dem Dialogwert gezeichnet."""
        if not getattr(self, "actors", None) or not hasattr(self, "plotter"):
            return
        import numpy as np
        import pyvista as pv
        from src.bc_arten import Art, art_von_bc, schritt_faktor
        from src.ui.load_case_table import bc_in_case
        lf, s = getattr(self, "ansicht_lf", 1), getattr(self, "ansicht_schritt", 1)
        n = max(self.schrittzahl_modell(), 1)
        geaendert = False
        R_ = self._grid_R()
        ref = self._weg_referenz() if any(b.get("type") == "displacement" for b in self.bcs) else 0.0
        for b in self.bcs:
            if b.get("type") not in ("force", "displacement") or b.get("face_mesh") is None:
                continue
            if nur is not None and b.get("key") != nur:
                continue
            if b.get("type") == "displacement":                   # N78: Pfeil für die vorgegebene Verschiebung
                acts = self.actors.get(b.get("key"))
                if not acts:
                    continue
                c = bc_in_case(b, lf)
                for alt in acts[1:]:
                    self.plotter.remove_actor(alt, render=False)
                del acts[1:]
                scale = self.cad_parts[0]["mesh"].length / 10.0 if self.cad_parts else 1.0
                pfeil = None if c is None else self._weg_pfeil(pv, np, b, c, s, n, R_, np.array(b["face_mesh"].center_of_mass()),
                                                               scale, ref)
                if pfeil is not None:
                    a1 = self.plotter.add_mesh(pfeil, color="limegreen", reset_camera=False, render=False)
                    if hasattr(self, "_versatz_teil"):
                        a1.SetPosition(*self._versatz_teil(b.get("part_idx")))
                    if self.clip_action_btn.isChecked() and hasattr(a1.mapper, "AddClippingPlane"):
                        a1.mapper.AddClippingPlane(self.clip_plane)
                    a1.SetVisibility(bool(b.get("active", True)))
                    acts.append(a1)
                geaendert = True
                continue
            try:
                art = art_von_bc(b)
            except ValueError:
                continue
            acts = self.actors.get(b.get("key"))
            if art == Art.SCHRAUBE or not acts:
                continue
            c = bc_in_case(b, lf)
            f = 0.0 if c is None else schritt_faktor(c, s, n)
            wert = None if c is None else c.get("value")
            for alt in acts[1:]:
                self.plotter.remove_actor(alt, render=False)
            del acts[1:]
            scale = self.cad_parts[0]["mesh"].length / 10.0 if self.cad_parts else 1.0
            mitte = np.array(b["face_mesh"].center_of_mass())
            pfeil = None
            try:
                if isinstance(wert, (list, tuple)):
                    vec = [float(x or 0.0) * f for x in wert]
                    if art == Art.MOMENT:                         # OP3: Drehmoment-Pfeil folgt Lastfall/Schritt (Richtung, Vorzeichen, 0 = weg)
                        v = R_ @ np.array(vec, dtype=float)
                        norm = float(np.linalg.norm(v))
                        if norm > 1e-6:
                            tz = b.get("torque_center")
                            tc = R_ @ np.asarray(tz, dtype=float) if tz is not None else mitte
                            pfeil = _moment_pfeil(pv, np, v / norm, tc, scale)
                    elif art == Art.KRAFT_VEKTOR:                 # Richtung des Vektors
                        v = R_ @ np.array(vec, dtype=float)
                        norm = float(np.linalg.norm(v))
                        if norm > 1e-6:
                            v = v / norm
                            zug_ = False                          # VK1: Kraft zeigt aus dem Bauteil heraus → Pfeil außen auf der Fläche
                            try:
                                fl_ = b["faces"][0]
                                nv_ = fl_.normal_at(fl_.center())
                                zug_ = float(np.dot(v, [nv_.X, nv_.Y, nv_.Z])) > 0.05
                            except (KeyError, IndexError, AttributeError, TypeError):
                                zug_ = False
                            pfeil = pv.Arrow(start=tuple(mitte if zug_ else mitte - v * scale), direction=tuple(v), scale=scale)
                    elif any(abs(x) > 1e-12 for x in vec):       # Lagerlast, Remote, Punkt-/Kantenlast, Kopplung: wie beim Anlegen
                        fl = b["faces"][0]
                        nrm = np.array([fl.normal_at(fl.center()).X, fl.normal_at(fl.center()).Y, fl.normal_at(fl.center()).Z])
                        pfeil = pv.Arrow(start=tuple(mitte + nrm * scale), direction=tuple(-nrm), scale=scale)
                elif wert is not None:                            # Kraft Normal, Druck: Pfeil in die Fläche, bei negativem Wert heraus
                    x = float(wert) * f
                    if abs(x) > 1e-12:
                        fl = b["faces"][0]
                        nv = fl.normal_at(fl.center())
                        nrm = np.array([nv.X, nv.Y, nv.Z])
                        if x > 0:
                            pfeil = pv.Arrow(start=tuple(mitte + nrm * scale), direction=tuple(-nrm), scale=scale)
                        else:
                            pfeil = pv.Arrow(start=tuple(mitte), direction=tuple(nrm), scale=scale)
            except (TypeError, ValueError):
                pfeil = None
            if pfeil is not None:
                a1 = self.plotter.add_mesh(pfeil, color="red", reset_camera=False, render=False)
                if hasattr(self, "_versatz_teil"):
                    a1.SetPosition(*self._versatz_teil(b.get("part_idx")))
                if self.clip_action_btn.isChecked() and hasattr(a1.mapper, "AddClippingPlane"):
                    a1.mapper.AddClippingPlane(self.clip_plane)
                acts.append(a1)
            geaendert = True
        if geaendert:
            self.plotter.render()

    def _refresh_load_case_labels(self):
        """Baumtexte der Lasten mit „[LF n]“, sobald es mehr als einen Lastfall gibt."""
        if not hasattr(self, "setup_model"):
            return
        multi = len(self._load_case_numbers()) > 1
        by_key = {b.get("key"): b for b in self.bcs}
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r)
            b = by_key.get(it.data())
            if b is None or b.get("type") not in ("support", "temperature") + self.LOAD_TYPES:
                continue
            t = bc_tree_label(b["type"], self._wert_text(b))
            from src.fenster.lastschritte import _VEKTOR_NAMEN, ist_vektor_zeile
            if ist_vektor_zeile(b):                           # Vektor-Lasten: vorne nur der Name, die Werte stehen je Lastfall
                from src.bc_arten import art_von_bc           # in den Spalten (UA9, Anwenderwunsch)
                t = _VEKTOR_NAMEN[art_von_bc(b)]
            n_s = self.schrittzahl_modell()
            if n_s > 1 and b.get("active", True):            # LS1: bei mehreren Schritten der Endwert (Faktor des letzten Schritts)
                from src.fenster.lastschritte import ist_wert_zeile, wert_text
                try:
                    if ist_wert_zeile(b):
                        ende = wert_text(b, n_s, n_s)
                        if b["type"] == "temperature":
                            rest = str(b.get("display") or "").split(" K", 1)[1] if " K" in str(b.get("display") or "") else ""
                            ende = "ΔT = " + ende + rest
                        t = bc_tree_label(b["type"], ende) + f"  ({n_s} Schritte)"
                except (TypeError, ValueError, KeyError):
                    pass
            if multi:
                from src.ui.load_case_table import case_value
                on = [k for k in self._load_case_numbers() if case_value(b, k) != 0.0]
                if b.get("type") in self.LOAD_TYPES or len(on) < len(self._load_case_numbers()):
                    t += f"  [LF {', '.join(str(k) for k in on) or '–'}]"
            if n_s > 1 and b.get("type") != "support" and b.get("active", True):
                from src.fenster.lastschritte import schritt_kurztext
                try:
                    kurz = schritt_kurztext(b, n_s)
                except ValueError:                           # ungültige Angabe: Text weglassen (Meldung bei „Lösen“)
                    kurz = ""
                if kurz:
                    t += f"  [{kurz}]"
            if it.text() != t:
                it.setText(t)
        self._ansicht_aktualisieren()                         # Liste „Lastfall · Schritt“ im Band und Lastpfeile
        self._bauteil_legende_aktualisieren()                 # TB2 (N56): Legende der Randbedingungsfarben folgt dem Modell

    def _load_case_title(self, k):
        """„Lastfall k: Name“ (benannt) oder „Lastfall k: <wirksame Lasten>“ – ab v3.16.0 mit dem Wert dieses Lastfalls
        (bis v3.15.1 stand dort der definierte Wert der Last, z. B. 0,5 mm statt 1 mm)."""
        name = (getattr(self, "load_case_names", None) or {}).get(str(int(k)))
        # MS2: Werkstoff im Titel, wenn der Lastfall einen eigenen hat (Ergebnisauswahl, Bericht, Vergleich); steht der
        # Werkstoff schon im Namen („LF 1 – PA6“), nicht doppelt
        wt = self._lastfall_werkstoff_text(k) if hasattr(self, "_lastfall_werkstoff_text") else ""
        if name:
            from src import materialstudie as _MS
            je = (getattr(self, "load_case_materials", None) or {}).get(str(int(k))) or {}
            if wt and all(_MS.kurzname(m) in name for m in je.values()):
                wt = ""
            return f"Lastfall {k}: {name}" + (f" ({wt})" if wt else "")

        loads = [self._wert_text(b, k) for b in self._bcs_for_load_case(k) if b.get("type") in self.LOAD_TYPES]
        t = ", ".join(str(x) for x in loads)
        return f"Lastfall {k}" + (f": {t[:40]}{'…' if len(t) > 40 else ''}" if t else "") + (f" ({wt})" if wt else "")

    def _rename_load_case_column(self, col):
        """Doppelklick auf die Spalte „LF k“: Lastfall benennen (leer = ohne Namen)."""
        if col < 1:
            return None
        from PySide6.QtWidgets import QInputDialog
        names = dict(getattr(self, "load_case_names", None) or {})
        name, ok = QInputDialog.getText(self, "Lastfall benennen", f"Name von Lastfall {col}:", text=names.get(str(col), ""))
        if not ok:
            return None
        return self.set_load_case_name(col, name)

    def set_load_case_name(self, k, name):
        names = dict(getattr(self, "load_case_names", None) or {})
        if str(name).strip():
            names[str(int(k))] = str(name).strip()
        else:
            names.pop(str(int(k)), None)
        self.load_case_names = names or None
        self._sync_load_case_columns()
        if getattr(self, "load_case_results", None):
            self._update_load_case_selector()
        self._mark_modified("Lastfall benannt")
        return names.get(str(int(k)))

    def _update_load_case_selector(self):
        res = getattr(self, "load_case_results", {}) or {}
        self.load_case_combo.blockSignals(True)
        self.load_case_combo.clear()
        for k in sorted(res):
            self.load_case_combo.addItem(self._load_case_title(k), k)
        self.load_case_combo.blockSignals(False)
        show = len(res) > 1
        self.load_case_label.setVisible(show)
        self.load_case_widget.setVisible(show)
        if hasattr(self, "_materialstudie_knopf_sync"):         # MS2: Knopf „Materialstudie“ (Vergleichstabelle)
            self._materialstudie_knopf_sync()
        self._update_schritt_selector()

    def _on_load_case_changed(self, idx):
        """Anderen Lastfall anzeigen: Ergebnis tauschen, Anzeige und Hinweise neu (ohne neu zu rechnen). Der gewählte Schritt
        bleibt, soweit der Lastfall ihn hat (sonst letzter Schritt)."""
        if self._praezise_anzeige_aktiv():                     # PR8: Lastfälle des Exact-Ergebnisses
            return self._praezise_lastfall_gewaehlt(idx)
        k = self.load_case_combo.itemData(idx)
        res = (getattr(self, "load_case_results", {}) or {}).get(k)
        if res is None:
            return
        s = self.schritt_combo.currentData() if hasattr(self, "schritt_combo") and self.schritt_combo.count() else None
        ziel = res
        if hasattr(self, "schritt_combo"):
            s = self._schritt_combo_setzen(res, s or self._schrittzahl_von(res))
            ziel = self._schritt_ansicht(res, s)
        if ziel is self.computed_results:
            return
        self._ergebnis_anzeigen(ziel)
        n = self._schrittzahl_von(res)
        self.statusBar().showMessage(f"{self._load_case_title(k)} angezeigt" + (f", Schritt {s} von {n}" if n > 1 else ""))

    def _ergebnis_anzeigen(self, res):
        """Ergebnis `res` (Lastfall, ggf. ein früherer Schritt) zum angezeigten machen: Anzeige, Kontakt, Lagerreaktionen,
        Hinweise, Ampel."""
        # Läuft die Animation, wird sie vor dem Umbau der Fläche angehalten (sonst zeichnet ein Zeitgeberschritt in die halb
        # aufgebaute Fläche, und die Darstellung blieb beim alten Lastfall/Schritt) und danach neu gestartet.
        animiert = getattr(self, "anim_btn", None) is not None and self.anim_btn.isChecked()
        if animiert:
            self.anim_btn.setChecked(False)
        # Wechsel zwischen Lastschritten desselben Lastfalls: die CAD-Ergebnisfläche behält ihre Dreiecke (KS6)
        self._cad_schritt_wechsel = (getattr(self, "computed_results", None) is not None
                                     and self._voll_ergebnis(self.computed_results) is self._voll_ergebnis(res))
        self.computed_results = res
        self.computed_displacements = res["displacements"]
        self._result_version = getattr(self, "_result_version", 0) + 1
        self._clear_result_warnings()
        self._show_contact_summary()
        self._show_support_reactions()
        try:
            self.update_results_visualization()
        finally:
            self._cad_schritt_wechsel = False
        self._show_strength_summary()
        self._update_result_warnings()
        self._update_yield_lamp()
        self._karte_nachfuehren()                              # MS2: Ergebniskarte zeigt den angezeigten Lastfall
        if animiert and self.actors.get("results"):
            self.anim_btn.setChecked(True)

    def _karte_nachfuehren(self):
        """MS2: Steht eine Ergebniskarte in der Liste, wird sie für den angezeigten Lastfall neu gebildet (vorher blieben Spannung,
        Sicherheit und Verschiebung des ersten Lastfalls stehen – bei einer Materialstudie zeigte PA6 die Werte von Stahl)."""
        try:
            m = self.eval_model
            if any(str(m.item(r).data()) == "ergebnis_karte" for r in range(m.rowCount())):
                self.ergebnis_karte_zeigen(*(getattr(self, "_karte_args", None) or (None, "", False)))
        except Exception as e:                                  # noqa: BLE001 – nur Anzeige
            print(f"Ergebniskarte nicht nachgeführt: {e}")

    def show_load_case(self, k):
        """Lastfall k anzeigen (z. B. aus der Python-Schnittstelle)."""
        i = self.load_case_combo.findData(int(k))
        if i < 0:
            raise KeyError(f"Lastfall {k} nicht gerechnet")
        if i == self.load_case_combo.currentIndex():
            self._on_load_case_changed(i)
        self.load_case_combo.setCurrentIndex(i)

    def load_case_snapshot_dialog(self, default_name):
        """Dialog: Name und Auswahl der Lastfälle (alle aufgelistet, mit Kästchen, alle angehakt). Rückgabe
        (Name, [Index im Lastfall-Auswahlfeld]) oder None."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Ergebnis zwischenspeichern")
        lay = QFormLayout(dlg)
        name_ed = QLineEdit(default_name)
        lay.addRow("Name der Variante:", name_ed)
        info = QLabel("Gerechnete Lastfälle – die angehakten werden zusammen gespeichert; im Vergleichsfenster ist "
                      "jeder Lastfall einzeln ein- und ausblendbar:")
        info.setWordWrap(True)
        lay.addRow(info)
        boxes = []
        for i in range(self.load_case_combo.count()):
            cb = QCheckBox(self.load_case_combo.itemText(i))
            cb.setChecked(True)
            lay.addRow(cb)
            boxes.append(cb)
        row = QHBoxLayout()
        b_all, b_none = QPushButton("Alle"), QPushButton("Keine")
        b_all.clicked.connect(lambda *_: [c.setChecked(True) for c in boxes])
        b_none.clicked.connect(lambda *_: [c.setChecked(False) for c in boxes])
        row.addWidget(b_all)
        row.addWidget(b_none)
        row.addStretch(1)
        lay.addRow(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addRow(bb)
        self._lc_snapshot_dialog = (dlg, name_ed, boxes)    # für Tests
        if dlg.exec() != QDialog.Accepted:
            return None
        sel = [i for i, c in enumerate(boxes) if c.isChecked()]
        if not sel or not name_ed.text().strip():
            return None
        return name_ed.text().strip(), sel

    def _save_load_case_snapshots(self, default_name, choice=None):
        """Mehrere gerechnete Lastfälle zusammen zwischenspeichern (ab v3.16.0, Wunsch Nutzer): je angehaktem Lastfall
        eine Variante. choice: (Name, [Indizes]) ohne Dialog. Rückgabe: Liste der Kennungen oder None."""
        choice = choice or self.load_case_snapshot_dialog(default_name)
        if choice is None:
            return None
        name, sel = choice
        from src.postprocessing.result_snapshot import ResultStore, project_store_dir
        cur = self.load_case_combo.currentIndex()
        vids = []
        try:
            for i in sel:
                self.load_case_combo.setCurrentIndex(i)
                label = self.load_case_combo.itemText(i)
                vid = self.on_save_snapshot(name=f"{name} – {label}")
                if vid is None:
                    break
                # gemeinsam gespeichert: im Vergleichsfenster eine Gruppe, jeder Lastfall einzeln ein-/ausblendbar
                ResultStore(project_store_dir(self.project_file)).set_meta(vid, group=name, group_label=label)
                vids.append(vid)
        finally:
            self.load_case_combo.setCurrentIndex(cur)
        if vids:
            n_ges = len(ResultStore(project_store_dir(self.project_file)).list())
            self.statusBar().showMessage(f"{len(vids)} Lastfälle als Varianten zwischengespeichert ({name}) – "
                                         f"jetzt {n_ges} Varianten im Ordner.")
        return vids or None

    def on_compare_load_cases(self):
        """Alle Lastfälle im Vergleichsfenster nebeneinander zeigen (SP1, N11: nur zum Ansehen). Die Lastfälle liegen
        dafür in einem temporären Ordner, der beim Schließen des Fensters verschwindet – im Variantenordner des Projekts
        entsteht nichts ungefragt (vorher legte jeder Klick auf „Alle vergleichen“ je Lastfall eine Variante an).
        Behalten: „Variante speichern“ (Knopf im Reiter Ergebnisse, Lastfälle wählbar)."""
        res = getattr(self, "load_case_results", {}) or {}
        if len(res) < 2:
            return None
        import tempfile
        import shutil
        tmp = tempfile.mkdtemp(prefix="tensorv_vergleich_")
        cur = self.load_case_combo.currentIndex()
        vids = []
        try:
            for i in range(self.load_case_combo.count()):
                self.load_case_combo.setCurrentIndex(i)
                vid = self.on_save_snapshot(name=self.load_case_combo.itemText(i), ziel_ordner=tmp)
                if vid is None:
                    break
                vids.append(vid)
        finally:
            self.load_case_combo.setCurrentIndex(cur)
        if len(vids) < 2:
            shutil.rmtree(tmp, ignore_errors=True)
            return None
        self.on_compare_results(ordner=tmp, temporaer=True)
        self.statusBar().showMessage("Vergleich der Lastfälle nur zum Ansehen – es wurde keine Variante im Projekt gespeichert "
                                     "(Behalten: „Variante speichern“).")
        cw = getattr(self, "_compare_window", None)
        if cw is not None:
            cw._restore_checks(set(vids[:4]))         # höchstens 4 Ansichten
        return vids
