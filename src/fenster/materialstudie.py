"""MS2 (Anwenderwunsch, Doku 11 § 10): Materialstudie im Hauptfenster – Werkstoff je Lastfall und Bauteil.

* Datenmodell `self.load_case_materials` (src/materialstudie.py): je Lastfall und Bauteil ein eigener Werkstoff, sonst
  „wie Grundwerkstoff“ (Werkstoffe-Reiter). Speichern/Laden (projekt_io), Rückgängig (rueckgaengig) wie die übrigen Daten.
* Bedienung: Modellbaum – die Zeilen „Werkstoff: …“ zeigen in den Spalten „LF k“ den Werkstoff dieses Lastfalls
  (Doppelklick: ändern); Band „Lastfälle“ – „Werkstoff je Lastfall“ (Tabelle Bauteile × Lastfälle) und „Materialstudie …“
  (Bauteil und mehrere Werkstoffe wählen → je Werkstoff eine Kopie des Lastfalls, Name „LF 1 – PA6“).
* Rechnung: Rapid und Exact nehmen je Lastfall seine Werkstoffe (`_werkstoffe_fuer_lastfall`).
* Ergebnis: Werkstoff im Lastfall-Titel, Vergleichstabelle „Materialstudie“, Abschnitt im Bericht."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QMenu, QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)

from src import materialstudie as MS
from src import units as UN

GRUND_TEXT = "wie Grundwerkstoff"
EIGEN_FARBE = "#c05800"                  # Zelle mit eigenem Werkstoff im Lastfall (Modellbaum)


class MaterialstudieMixin:
    # ------------------------------------------------------------------ Datenmodell
    def _lf_werkstoff_tab(self):
        return getattr(self, "load_case_materials", None) or {}

    def _lastfall_hat_eigene_werkstoffe(self, k=None):
        """Hat Lastfall k (None: irgendein Lastfall) einen eigenen Werkstoff?"""
        return MS.hat_eigene(self._lf_werkstoff_tab(), k)

    def _grundwerkstoff(self, i):
        """Grundwerkstoff des Bauteils i (Werkstoffe-Reiter)."""
        return self._part_material(i) if self.cad_parts else self.material

    def _lastfall_werkstoff(self, k, i):
        """Wirksamer Werkstoff des Bauteils i im Lastfall k (eigener oder Grundwerkstoff)."""
        e = MS.eintrag(self._lf_werkstoff_tab(), k, i) if k is not None else None
        return e if e else self._grundwerkstoff(i)

    def _werkstoffe_fuer_lastfall(self, k):
        """(Grundwerkstoff, Liste je Bauteil) für den Rapid-Löser im Lastfall k (None = ohne Materialstudie)."""
        return MS.wirksam(self.material, self.part_materials, len(self.cad_parts), self._lf_werkstoff_tab(), k)

    def set_load_case_material(self, k, i, m, buchen=True):
        """Werkstoff des Bauteils i im Lastfall k setzen; m = None oder gleich dem Grundwerkstoff → „wie Grundwerkstoff“.
        Ergebnis wird veraltet, Rückgängig-Schritt (buchen=False: der Aufrufer bucht selbst)."""
        tab = MS.bereinigt(self._lf_werkstoff_tab())
        je = tab.setdefault(str(int(k)), {})
        if m is None or MS.gleich(m, self._grundwerkstoff(int(i))):
            je.pop(str(int(i)), None)
        else:
            je[str(int(i))] = dict(m)
        self.load_case_materials = MS.bereinigt(tab) or None
        if buchen:
            self._lf_werkstoff_geaendert(f"Werkstoff im {self._load_case_title(k).split(':')[0]} geändert")

    def _lf_werkstoff_geaendert(self, grund):
        self._sync_load_case_columns()
        self._refresh_load_case_labels()
        if hasattr(self, "_baum_filtern"):                      # Werkstoffzeile im Reiter Lasten & Lager ein-/ausblenden
            self._baum_filtern()
        if getattr(self, "load_case_results", None):
            self._update_load_case_selector()
        self._mark_modified(grund)
        self._mark_results_stale(grund)

    def _lf_werkstoffe_bereinigen(self):
        """Nach Änderung der Bauteile oder Lastfälle: Einträge ohne Bauteil/Lastfall entfernen."""
        n_lf = self._n_load_case_columns() if hasattr(self, "setup_model") else None
        tab = MS.bereinigt(self._lf_werkstoff_tab(), len(self.cad_parts) or 1)
        if n_lf:
            tab = {k: v for k, v in tab.items() if 1 <= int(k) <= n_lf}
        self.load_case_materials = tab or None

    def _angezeigter_lastfall(self):
        """Nummer des angezeigten Lastfalls des Ergebnisses (Rapid oder Exact), sonst der erste Lastfall."""
        try:
            if self._praezise_anzeige_aktiv() and getattr(self, "_praezise_lf", None) is not None:
                return int(self._praezise_lf)
            combo = getattr(self, "load_case_combo", None)
            if combo is not None and combo.count() and combo.currentData() is not None:
                return int(combo.currentData())
            faelle = getattr(self, "load_case_results", None) or {}
            if len(faelle) == 1:
                return int(next(iter(faelle)))
            nums = self._load_case_numbers()
            return int(nums[0]) if nums else 1
        except Exception:                                  # noqa: BLE001 – im Zweifel Grundwerkstoff
            return None

    def _ergebnis_werkstoff(self, pi):
        """Werkstoff des Bauteils pi im angezeigten Lastfall (Ampel, Sicherheit, Bericht)."""
        if not self._lastfall_hat_eigene_werkstoffe():
            return self._grundwerkstoff(pi)
        return self._lastfall_werkstoff(self._angezeigter_lastfall(), pi)

    def _lastfall_werkstoff_text(self, k):
        """„Werkstoff: PA6“ (bzw. je Bauteil) für einen Lastfall mit eigenem Werkstoff, sonst ''."""
        return MS.lastfall_text(self._lf_werkstoff_tab(), k, self._part_names() if self.cad_parts else ["Modell"])

    def _bauteil_volumen(self, pi):
        """Volumen eines Bauteils in mm³ (Form, sonst Flächennetz) oder None."""
        try:
            p = self.cad_parts[pi]
        except (IndexError, TypeError):
            return None
        try:
            if p.get("shape") is not None:
                v = float(p["shape"].volume)
                if v > 0:
                    return v
        except Exception:                                  # noqa: BLE001
            pass
        try:
            return abs(float(p["mesh"].volume)) or None
        except Exception:                                  # noqa: BLE001
            return None

    # ------------------------------------------------------------------ Werkstoffliste
    @staticmethod
    def werkstoff_aus_liste(name, gruppe=None):
        """Werkstoff der Liste (Bibliothek) als Werkstoff-Dict mit Name und Gruppe (wie der Werkstoffe-Reiter, WK1)."""
        from src.fenster.hilfen import MATERIAL_DB
        for g, d in MATERIAL_DB.items():
            if (gruppe is None or g == gruppe) and name in d:
                return {**dict(d[name]), "bib_gruppe": g, "bib_name": name}
        raise KeyError(f"Werkstoff „{name}“ nicht in der Liste")

    @staticmethod
    def _werkstoff_anzeigename(m):
        """Name aus der Liste (bib_name), sonst – wie der Bericht – der Listenwerkstoff mit gleichen Werten, sonst „E = … MPa“."""
        if (m or {}).get("bib_name"):
            return str(m["bib_name"])
        try:
            from src.postprocessing.bericht import _werkstoffname
            n = _werkstoffname(m or {})
            if n and n != "benutzerdefiniert":
                return n
        except Exception:                                  # noqa: BLE001
            pass
        return MS.name(m)

    @staticmethod
    def _werkstoff_liste():
        """[(Gruppe, Name)] der Liste ohne Doppelte (eigene Werkstoffe stehen in zwei Gruppen)."""
        from src.fenster.hilfen import MATERIAL_DB
        out, gesehen = [], set()
        for g, d in MATERIAL_DB.items():
            for n in d:
                if n not in gesehen:
                    gesehen.add(n)
                    out.append((g, n))
        return out

    def _werkstoff_auswahl(self, k, i):
        """Auswahlfeld „Werkstoff von Bauteil i in Lastfall k“: erster Eintrag „wie Grundwerkstoff (…)“, dann die Liste."""
        cb = QComboBox()
        cb.addItem(f"{GRUND_TEXT} ({MS.name(self._grundwerkstoff(i))})", None)
        eigen = MS.eintrag(self._lf_werkstoff_tab(), k, i)
        if eigen and not eigen.get("bib_name"):
            cb.addItem(f"eigener: {MS.name(eigen)}", ("eigen", None))
        for g, n in self._werkstoff_liste():
            cb.addItem(f"{n}  ({g})", (g, n))
        if eigen:
            ziel = (eigen.get("bib_gruppe"), eigen.get("bib_name")) if eigen.get("bib_name") else ("eigen", None)
            for j in range(cb.count()):
                d = cb.itemData(j)
                if d is not None and (d == ziel or (d[1] == ziel[1] and ziel[1] is not None)):
                    cb.setCurrentIndex(j)
                    break
        cb.setToolTip("Werkstoff dieses Bauteils in diesem Lastfall. „wie Grundwerkstoff“ = Werkstoff aus dem Reiter "
                      "Werkstoffe (Standard).")
        return cb

    def _auswahl_werkstoff(self, cb, k, i):
        """Werkstoff-Dict aus einem Auswahlfeld (`_werkstoff_auswahl`); None = wie Grundwerkstoff."""
        d = cb.currentData()
        if d is None:
            return None
        if d[0] == "eigen":
            return MS.eintrag(self._lf_werkstoff_tab(), k, i)
        return self.werkstoff_aus_liste(d[1], d[0])

    # ------------------------------------------------------------------ Modellbaum: Werkstoff je Lastfall
    def _lf_werkstoff_zeilen(self):
        """{Zeile: Bauteil-Index} der Zeilen „Werkstoff: …“ im Modellbaum."""
        out = {}
        m = self.setup_model
        for r in range(m.rowCount()):
            it = m.item(r, 0)
            k = str(it.data() or "") if it is not None else ""
            if k.startswith("mat_"):
                try:
                    out[r] = int(k.split("_")[1])
                except ValueError:
                    pass
        return out

    def _lf_werkstoff_zelle(self, it, k, i):
        """Zelle „LF k“ der Werkstoffzeile von Bauteil i füllen (nur Anzeige; Doppelklick ändert)."""
        eigen = MS.eintrag(self._lf_werkstoff_tab(), k, i)
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        if eigen:
            it.setText(MS.kurzname(eigen))
            f = QFont()
            f.setBold(True)
            it.setFont(f)
            it.setForeground(QBrush(QColor(EIGEN_FARBE)))
            it.setToolTip(f"Eigener Werkstoff in diesem Lastfall: {MS.name(eigen)}\n"
                          f"(Grundwerkstoff: {MS.name(self._grundwerkstoff(i))}). Doppelklick: ändern.")
        else:
            it.setText("wie Grund")
            it.setForeground(QBrush(QColor("#888888")))
            it.setToolTip(f"Grundwerkstoff aus dem Reiter Werkstoffe: {MS.name(self._grundwerkstoff(i))}.\n"
                          "Doppelklick: in diesem Lastfall einen anderen Werkstoff wählen (Materialstudie).")
        it.setData("lf_werkstoff", Qt.UserRole + 7)

    def _lf_werkstoff_spalten_zeigen(self):
        """Werkstoff je Lastfall im Modellbaum zeigen: bei mehreren Lastfällen oder einem eigenen Werkstoff."""
        return self._n_load_case_columns() > 1 or self._lastfall_hat_eigene_werkstoffe()

    def _lf_werkstoff_doppelklick(self, index):
        """Doppelklick im Modellbaum: Zelle „LF k“ einer Werkstoffzeile → Menü mit den Werkstoffen."""
        if not index.isValid() or index.column() < 1:
            return
        i = self._lf_werkstoff_zeilen().get(index.row())
        if i is None or not self._lf_werkstoff_spalten_zeigen():
            return
        menue = self.lf_werkstoff_menue(index.column(), i)
        from PySide6.QtGui import QCursor
        menue.exec(QCursor.pos())

    def lf_werkstoff_menue(self, k, i):
        """Menü „Werkstoff von Bauteil i in Lastfall k“: wie Grundwerkstoff, die Liste nach Gruppen, „Tabelle …“."""
        menue = QMenu(self)
        menue.setToolTipsVisible(True)
        menue.addAction(f"{GRUND_TEXT} ({MS.name(self._grundwerkstoff(i))})",
                        lambda: self.set_load_case_material(k, i, None))
        menue.addSeparator()
        from src.fenster.hilfen import MATERIAL_DB
        for g, d in MATERIAL_DB.items():
            sub = menue.addMenu(g)
            for n in d:
                sub.addAction(n, lambda g=g, n=n: self.set_load_case_material(k, i, self.werkstoff_aus_liste(n, g)))
        menue.addSeparator()
        menue.addAction("Werkstoff je Lastfall (Tabelle) …", lambda: self.werkstoff_je_lastfall_dialog())
        menue.addAction("Materialstudie anlegen …", lambda: self.materialstudie_dialog(lastfall=k, bauteil=i))
        self._lf_werkstoff_menue_offen = menue                 # für Tests
        return menue

    # ------------------------------------------------------------------ Fenster „Werkstoff je Lastfall“
    def werkstoff_je_lastfall_dialog(self, zeigen=True):
        """Tabelle Bauteile × Lastfälle, je Zelle ein Auswahlfeld. „Übernehmen“ setzt alle Zellen (ein Rückgängig-Schritt).
        zeigen=False: Fenster bauen und zurückgeben (Tests)."""
        n = self._n_load_case_columns()
        teile = self._part_names() if self.cad_parts else ["Modell"]
        dlg = QDialog(self)
        dlg.setWindowTitle("Werkstoff je Lastfall")
        lay = QVBoxLayout(dlg)
        info = QLabel("Je Lastfall kann ein Bauteil einen anderen Werkstoff haben als im Reiter Werkstoffe (Grundwerkstoff) – "
                      "z. B. dieselben Lasten einmal mit Stahl, einmal mit Aluminium. Rapid und Exact rechnen jeden Lastfall "
                      "mit seinen Werkstoffen; die Ergebnisse vergleicht die Tabelle „Materialstudie“ im Reiter Ergebnisse.")
        info.setWordWrap(True)
        lay.addWidget(info)
        tab = QTableWidget(len(teile), n)
        tab.setHorizontalHeaderLabels([self._load_case_title(k)[:28] for k in range(1, n + 1)])
        tab.setVerticalHeaderLabels(teile)
        tab.setSelectionMode(QAbstractItemView.NoSelection)
        felder = {}
        for i in range(len(teile)):
            for k in range(1, n + 1):
                cb = self._werkstoff_auswahl(k, i)
                tab.setCellWidget(i, k - 1, cb)
                felder[(k, i)] = cb
        tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        tab.setMinimumWidth(min(1100, 160 + 230 * n))
        lay.addWidget(tab)
        zeile = QHBoxLayout()
        studie = QPushButton("Materialstudie anlegen …")
        studie.setToolTip("Lastfall kopieren: je gewähltem Werkstoff ein neuer Lastfall mit gleichen Lasten")
        zeile.addWidget(studie)
        zeile.addStretch(1)
        lay.addLayout(zeile)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Übernehmen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        lay.addWidget(bb)

        def uebernehmen():
            alt = MS.bereinigt(self._lf_werkstoff_tab())
            for (k, i), cb in felder.items():
                self.set_load_case_material(k, i, self._auswahl_werkstoff(cb, k, i), buchen=False)
            if MS.bereinigt(self._lf_werkstoff_tab()) != alt:
                self._lf_werkstoff_geaendert("Werkstoff je Lastfall geändert")
            dlg.accept()

        def zur_studie():
            dlg.reject()
            self.materialstudie_dialog()
        bb.accepted.connect(uebernehmen)
        bb.rejected.connect(dlg.reject)
        studie.clicked.connect(lambda *_: zur_studie())
        self._lf_werkstoff_dialog = (dlg, tab, felder, uebernehmen)       # für Tests
        if zeigen:
            dlg.exec()
        return dlg

    # ------------------------------------------------------------------ Materialstudie anlegen
    def materialstudie_anlegen(self, lastfall, bauteil, werkstoffe):
        """Je Werkstoff (Werkstoff-Dict) eine Kopie von Lastfall `lastfall` (gleiche Lasten, Lager, Schwerkraft, übrige
        Werkstoffe), in der Bauteil `bauteil` diesen Werkstoff hat; Name „<Name> – <Werkstoff>“. Ein Werkstoff gleich dem
        des Ausgangslastfalls wird übersprungen (den rechnet der Ausgangslastfall). Ein Rückgängig-Schritt.
        Rückgabe: Liste der neuen Lastfall-Nummern."""
        from src.ui.load_case_table import case_entry
        k0, i0 = int(lastfall), int(bauteil)
        basis = (getattr(self, "load_case_names", None) or {}).get(str(k0)) or f"LF {k0}"
        quelle_je = dict((self._lf_werkstoff_tab().get(str(k0)) or {}))
        neu = []
        self._ru_sperre += 1                                      # ein Rückgängig-Schritt für die ganze Studie
        try:
            for m in werkstoffe:
                if MS.gleich(m, self._lastfall_werkstoff(k0, i0)):
                    continue
                n = self.add_load_case_column()
                for b in self.bcs:                               # Lastfall k0 in Spalte n kopieren (alle Randbedingungen)
                    if b.get("type") == "gravity" or b.get("key") == "global_gravity":
                        continue
                    soll = case_entry(b, k0)
                    if case_entry(b, n) == soll and not isinstance(b.get("load_cases"), dict):
                        continue
                    tab = {str(j): case_entry(b, j) for j in range(1, n)}
                    tab[str(n)] = soll
                    b["load_cases"] = tab
                g = getattr(self, "gravity_load_cases", None) or {}
                if g:
                    self.gravity_load_cases = {**{str(j): float(g.get(str(j), 1.0)) for j in range(1, n)},
                                               str(n): float(g.get(str(k0), 1.0))}
                tab_w = MS.bereinigt(self._lf_werkstoff_tab())
                je = {kk: dict(v) for kk, v in quelle_je.items()}
                je[str(i0)] = dict(m)
                tab_w[str(n)] = je
                self.load_case_materials = MS.bereinigt(tab_w) or None
                names = dict(getattr(self, "load_case_names", None) or {})
                nm, z = f"{basis} – {MS.kurzname(m)}", 2
                while nm in names.values():                       # eindeutig (zweite Studie desselben Werkstoffs)
                    nm, z = f"{basis} – {MS.kurzname(m)} ({z})", z + 1
                names[str(n)] = nm
                self.load_case_names = names
                neu.append(n)
        finally:
            self._ru_sperre -= 1
        if neu:
            self._lf_werkstoff_geaendert(f"Materialstudie angelegt ({len(neu)} Lastfälle)")
            self.statusBar().showMessage(f"Materialstudie: {len(neu)} Lastfälle angelegt ("
                                         + ", ".join(self._load_case_title(k) for k in neu) + "). Rechnen: alle Lastfälle.")
        return neu

    def materialstudie_dialog(self, lastfall=None, bauteil=None, zeigen=True):
        """Fenster „Materialstudie anlegen“: Lastfall, Bauteil, mehrere Werkstoffe (Kästchen). zeigen=False: nur bauen (Tests)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Materialstudie anlegen")
        lay = QVBoxLayout(dlg)
        info = QLabel("Derselbe Lastfall mit verschiedenen Werkstoffen: je angehaktem Werkstoff entsteht eine Kopie des "
                      "Lastfalls (gleiche Lasten und Lager) mit diesem Werkstoff für das gewählte Bauteil, Name z. B. "
                      "„LF 1 – PA6“. Das Netz bleibt gleich; die Rechnung dauert etwa so viel länger, wie Werkstoffe "
                      "gewählt sind. Den Vergleich zeigt danach die Tabelle „Materialstudie“ im Reiter Ergebnisse.")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        lf_cb = QComboBox()
        for k in range(1, self._n_load_case_columns() + 1):
            lf_cb.addItem(self._load_case_title(k), k)
        if lastfall is not None and lf_cb.findData(int(lastfall)) >= 0:
            lf_cb.setCurrentIndex(lf_cb.findData(int(lastfall)))
        form.addRow("Lastfall:", lf_cb)
        teile = self._part_names() if self.cad_parts else ["Modell"]
        teil_cb = QComboBox()
        for i, t in enumerate(teile):
            teil_cb.addItem(t, i)
        if bauteil is not None and 0 <= int(bauteil) < len(teile):
            teil_cb.setCurrentIndex(int(bauteil))
        form.addRow("Bauteil:", teil_cb)
        if len(teile) <= 1:
            teil_cb.setEnabled(False)
        lay.addLayout(form)
        baum = QTreeWidget()
        baum.setHeaderLabels(["Werkstoffe (anhaken)"])
        from src.fenster.hilfen import MATERIAL_DB
        gesehen = set()
        for g, d in MATERIAL_DB.items():
            top = QTreeWidgetItem([g])
            top.setFlags(Qt.ItemIsEnabled)
            for n in d:
                if n in gesehen:
                    continue
                gesehen.add(n)
                it = QTreeWidgetItem([n])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Unchecked)
                it.setData(0, Qt.UserRole, (g, n))
                top.addChild(it)
            if top.childCount():
                baum.addTopLevelItem(top)
        baum.expandAll()
        baum.setMinimumHeight(320)
        lay.addWidget(baum)
        hinweis = QLabel("")
        hinweis.setWordWrap(True)
        lay.addWidget(hinweis)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        ok = bb.button(QDialogButtonBox.Ok)
        ok.setText("Anlegen")
        bb.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        lay.addWidget(bb)

        def gewaehlt():
            out = []
            for a in range(baum.topLevelItemCount()):
                top = baum.topLevelItem(a)
                for b in range(top.childCount()):
                    it = top.child(b)
                    if it.checkState(0) == Qt.Checked:
                        out.append(it.data(0, Qt.UserRole))
            return out

        def pruefen(*_):
            w = gewaehlt()
            k, i = lf_cb.currentData(), teil_cb.currentData()
            schon = [n for g, n in w if MS.gleich(self.werkstoff_aus_liste(n, g), self._lastfall_werkstoff(k, i))]
            ok.setEnabled(bool(len(w) - len(schon)))
            hinweis.setText((f"{len(w) - len(schon)} neue Lastfälle; Rechenzeit etwa × {len(w) - len(schon) + 1} gegenüber "
                             "einem Lastfall." if w else "Bitte mindestens einen Werkstoff anhaken.")
                            + (f" „{schon[0]}“ hat der Lastfall schon – kein neuer Lastfall dafür." if schon else ""))
        baum.itemChanged.connect(pruefen)
        lf_cb.currentIndexChanged.connect(pruefen)
        teil_cb.currentIndexChanged.connect(pruefen)
        pruefen()

        def anlegen():
            ws = [self.werkstoff_aus_liste(n, g) for g, n in gewaehlt()]
            dlg.accept()
            self._materialstudie_neu = self.materialstudie_anlegen(lf_cb.currentData(), teil_cb.currentData(), ws)
        bb.accepted.connect(anlegen)
        bb.rejected.connect(dlg.reject)
        self._materialstudie_fenster = (dlg, lf_cb, teil_cb, baum, ok, anlegen)       # für Tests
        if zeigen:
            dlg.exec()
        return dlg

    # ------------------------------------------------------------------ Ergebnis: Vergleichstabelle
    MS_SPALTEN = ("Lastfall", "Werkstoff", "max. Verschiebung", "max. σ_vM", "kleinste Sicherheit", "Masse", "Temperatur max")

    def materialstudie_zeilen(self):
        """Je gerechnetem Lastfall eine Zeile der Vergleichstabelle (Werte wie in der Ergebnisanzeige des Lastfalls; die
        Auswahl wird dafür kurz umgeschaltet und zurückgestellt). Rückgabe: Liste von dicts (interne Einheiten mm, MPa, kg,
        °C; None = nicht vorhanden)."""
        combo = self.load_case_combo
        n = combo.count()
        if n < 1:
            return []
        cache = getattr(self, "_ms_zeilen_cache", None)
        schluessel = (id(getattr(self, "praezise_ergebnis", None)),
                      tuple(id(v) for v in (getattr(self, "load_case_results", None) or {}).values()),
                      MS.signatur(self._lf_werkstoff_tab(), []), bool(self._praezise_anzeige_aktiv()))
        if cache is not None and cache[0] == schluessel:
            return [dict(z) for z in cache[1]]
        from src.postprocessing import bericht as B
        cur = combo.currentIndex()
        zeilen = []
        try:
            for j in range(n):
                if combo.currentIndex() != j:
                    combo.setCurrentIndex(j)
                k = int(combo.itemData(j))
                vmax, sf, sf_teil, umax = self._ergebnis_karte_daten()
                teile = range(max(len(self.cad_parts), 1))
                massen = [MS.masse_kg(self._bauteil_volumen(i), self._lastfall_werkstoff(k, i)) for i in teile]
                t = B._extrem(self, B.T_NAME) if B._hat_temperatur(self) else None
                namen = self._part_names() if self.cad_parts else ["Modell"]
                # Werkstoff mit Kennlinie (Kunststoffe): Rapid rechnet linear mit E, Exact mit der Kennlinie – kenntlich machen
                from src.materials import verhalten as _verhalten
                zusatz = " (Kennlinie)" if self._praezise_anzeige_aktiv() else " (Rapid: linear mit E)"
                wk = [self._werkstoff_anzeigename(self._lastfall_werkstoff(k, i))
                      + (zusatz if _verhalten(self._lastfall_werkstoff(k, i)) != "linear" else "") for i in teile]
                wtext = (wk[0] if len(wk) == 1 else
                         "; ".join(f"{namen[i]}: {w}" for i, w in enumerate(wk)))
                zeilen.append({"lastfall": k, "titel": self._load_case_title(k), "werkstoff": wtext,
                               "eigen": self._lastfall_hat_eigene_werkstoffe(k), "u_max": umax, "vm_max": vmax,
                               "sicherheit": sf, "sicherheit_teil": sf_teil,
                               "masse": (sum(x for x in massen if x is not None) if any(x is not None for x in massen) else None),
                               "t_max": None if t is None else float(t[0])})
        finally:
            if combo.currentIndex() != cur:
                combo.setCurrentIndex(cur)
        self._ms_zeilen_cache = (schluessel, [dict(z) for z in zeilen])
        return zeilen

    @staticmethod
    def materialstudie_texte(z, mit_temperatur):
        """Zellentexte einer Zeile (gewählte Einheiten, deutsche Zahlen)."""
        from src.postprocessing.bericht import fmt_zahl

        def zahl(v, art, stellen=4):
            return "–" if v is None else f"{fmt_zahl(UN.anzeige(v, art), stellen)} {UN.einheit(art)}"
        m = z.get("masse")
        out = [z["titel"], z["werkstoff"], zahl(z.get("u_max"), "L"), zahl(z.get("vm_max"), "S"),
               "–" if z.get("sicherheit") is None else fmt_zahl(z["sicherheit"], 3)
               + (f" ({z['sicherheit_teil']})" if z.get("sicherheit_teil") else ""),
               "–" if m is None else (f"{fmt_zahl(m, 4)} kg" if m >= 0.01 else f"{fmt_zahl(m * 1000, 4)} g")]
        if mit_temperatur:
            out.append("–" if z.get("t_max") is None else f"{fmt_zahl(z['t_max'], 4)} °C")
        return out

    def materialstudie_tabelle(self, zeigen=True):
        """Fenster „Materialstudie“: Vergleichstabelle aller gerechneten Lastfälle. zeigen=False: nur bauen (Tests)."""
        zeilen = self.materialstudie_zeilen()
        mit_t = any(z.get("t_max") is not None for z in zeilen)
        spalten = list(self.MS_SPALTEN if mit_t else self.MS_SPALTEN[:-1])
        dlg = QDialog(self)
        dlg.setWindowTitle("Materialstudie – Vergleich der Lastfälle")
        lay = QVBoxLayout(dlg)
        info = QLabel("Je gerechnetem Lastfall: Werkstoff, größte Verschiebung, größte Von-Mises-Spannung, kleinste "
                      "Sicherheit (Bauteil), Masse" + (", größte Temperatur" if mit_t else "") + ". Die Werte sind dieselben "
                      "wie in der Anzeige des Lastfalls. Orange: Lastfall mit eigenem Werkstoff. Werkstoffe mit Kennlinie "
                      "(z. B. Kunststoffe) rechnet Rapid linear mit dem E-Modul, Exact mit der Kennlinie – dort ist die "
                      "Verschiebung größer, sobald der Werkstoff nachgibt.")
        info.setWordWrap(True)
        lay.addWidget(info)
        tab = QTableWidget(len(zeilen), len(spalten))
        tab.setHorizontalHeaderLabels(spalten)
        tab.verticalHeader().setVisible(False)
        tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for r, z in enumerate(zeilen):
            for c, t in enumerate(self.materialstudie_texte(z, mit_t)):
                it = QTableWidgetItem(t)
                if c >= 2:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if z.get("eigen") and c == 1:
                    it.setForeground(QBrush(QColor(EIGEN_FARBE)))
                tab.setItem(r, c, it)
        hdr = tab.horizontalHeader()
        for c in range(len(spalten)):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)     # passt sich beim Zeigen der Schrift an
        tab.resizeColumnsToContents()
        tab.setMinimumWidth(min(1400, 80 + sum(tab.columnWidth(c) for c in range(len(spalten)))))
        lay.addWidget(tab)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText("Schließen")
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        self._materialstudie_tabelle = (dlg, tab, zeilen)          # für Tests
        if zeigen:
            dlg.exec()
        return dlg

    def _materialstudie_knopf_sync(self):
        """Knopf „Materialstudie“ im Ergebnis nur, wenn mehrere Lastfälle gerechnet sind und einer einen eigenen Werkstoff hat."""
        btn = getattr(self, "materialstudie_btn", None)
        if btn is not None:
            btn.setVisible(self.load_case_combo.count() > 1 and self._lastfall_hat_eigene_werkstoffe())
