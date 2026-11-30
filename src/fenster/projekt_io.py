"""Projekt-IO des Hauptfensters (N3, A3): Speichern/Laden/Neu, automatisches Sichern, zuletzt geöffnet, Startseite,
Schließen. Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
import os

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from PySide6.QtCore import Qt, QTimer

from src import units as UN
from src.materials import ist_alter_standard, standard_werkstoff
from src.geometry import grid_frame as GF
from src.bc_arten import (ALTE_ARTEN_FERNPUNKT, Art, BCArtFehler, art_aus_text, art_von_bc, flaechen_teile,
                          migriere as bc_migriere, temperatur_laden, temperatur_speichern)
from src.fenster.hilfen import (EXTRA_BC_KEYS, MATERIAL_UNITS, bc_display_text, face_hash, flaechen_abstand,
                                flaechen_toleranzen, parse_face_hash)
from src.projektformat import ProjektFormatFehler, kopfzeilen, migriere, sicherung_vor_ueberschreiben


class ProjektIOMixin:
    # ------------------------------------------------------------------ Startseite (U12) und Hilfe (U13)
    def _startseite_zeigen(self):
        """Startseite statt leerer 3D-Ansicht, solange kein Modell geladen ist (nur im sichtbaren Fenster)."""
        if self.cad_parts or not self.isVisible() or self.central_stack.currentIndex() != 0:
            return
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen" and not getattr(self, "_recent_bereinigt", False):
            self._recent_bereinigt = True
            self._recent_bereinigen()
        self.start_seite.aufbauen(self._recent_projects())
        self.central_stack.setCurrentWidget(self.start_seite)

    def _startseite_pruefen(self):
        if self.cad_parts and self.central_stack.currentWidget() is getattr(self, "start_seite", None):
            self.central_stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ zuletzt geöffnete Projekte
    @staticmethod
    def _recent_settings():
        from PySide6.QtCore import QSettings
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":        # Testläufe: eigene Datei, nicht die Liste des Nutzers
            import tempfile                                          # (bis v5.1.0 landeten Testprojekte auf der Startseite)
            return QSettings(os.path.join(tempfile.gettempdir(), "fem_zuletzt_test.ini"), QSettings.IniFormat)
        from src import appdaten
        return appdaten.einstellungen()

    def _recent_bereinigen(self):
        """Einträge im Temp-Ordner (Reste von Testläufen) aus der gespeicherten Liste entfernen – nur beim normalen Start."""
        import tempfile
        st = self._recent_settings()
        v = st.value("recent_projects", [])
        v = [v] if isinstance(v, str) else list(v or [])
        tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir())) + os.sep
        rest = [p for p in v if not os.path.normcase(os.path.abspath(p)).startswith(tmp)]
        if len(rest) != len(v):
            st.setValue("recent_projects", rest)

    def _recent_projects(self):
        v = self._recent_settings().value("recent_projects", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if p and os.path.exists(p)]

    def _add_recent(self, path):
        if not path or getattr(self, "_restoring_autosave", False):     # Sicherung nicht in „zuletzt geöffnet“ (F8)
            return
        p = os.path.abspath(path)
        lst = [p] + [q for q in self._recent_projects() if os.path.normcase(q) != os.path.normcase(p)]
        self._recent_settings().setValue("recent_projects", lst[:8])

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        lst = self._recent_projects()
        if not lst:
            a = self.recent_menu.addAction("(noch keine zuletzt geöffneten Projekte)")
            a.setEnabled(False)
            return
        for p in lst:
            name = os.path.basename(os.path.dirname(p)) or os.path.basename(p)
            a = self.recent_menu.addAction(f"{name}   –   {p}")
            a.triggered.connect(lambda _=False, p=p: self.projekt_oeffnen_fragen(p))

    def _collect_project_data(self, cad_path_to_save):
        """Aufbau als JSON-fähiges Dict (Randbedingungen über geometrische Flächen-Hashes)."""
        bcs_to_save = []
        for bc in self.bcs:
            if bc.get("type") == "temperature":                  # W1: Temperatur-Randbedingung ohne Flächen
                bcs_to_save.append(temperatur_speichern(bc))
                continue
            # FIX: vorher hash(face) → sitzungsabhängiger Zeiger-Hash, der beim Laden NIE mit dem
            # geometrischen Hash übereinstimmte → Randbedingungen gingen beim Laden verloren.
            hashes = bc.get("hashes") or [f.get("hash") if isinstance(f, dict) else face_hash(f) for f in bc.get("faces", [])]
            if not hashes and "hash" in bc: hashes = [bc["hash"]]
            # XE1 (TM3-Rest): Bauteil je Fläche – deckungsgleiche Flächen zweier Bauteile haben denselben Hash; ohne diese
            # Angabe nahm das Laden das letzte, Exact das erste Bauteil
            fp_ = [fe.get("part_idx") if isinstance(fe, dict) else None for fe in (bc.get("face_entries") or [])]
            fp_ = [int(p_) for p_ in fp_] if len(fp_) == len(hashes) and all(p_ is not None for p_ in fp_) else None
            bcs_to_save.append({
                "type": bc["type"],
                "art": Art(bc["art"]).value if bc.get("art") is not None else art_aus_text(bc["type"], bc.get("subtype"), bc.get("load_point"), bc.get("load_edge")).value,
                "subtype": bc["subtype"],
                "value": bc["value"],
                "hashes": hashes,
                **({"face_parts": fp_} if fp_ else {}),
                "key": bc["key"],
                "display": bc.get("display"),
                "torque_center": [float(c) for c in bc["torque_center"]] if bc.get("torque_center") is not None else None,
                "active": bool(bc.get("active", True)),
                **{k: bc[k] for k in EXTRA_BC_KEYS if bc.get(k) is not None}
            })
        return {
            **kopfzeilen(),                        # PR9: projekt_format und programm_version (src/projektformat.py)
            "cad_path": cad_path_to_save,
            "material": self.material,
            "material_units": MATERIAL_UNITS,
            "units": UN.fuer_projekt(),            # F16: gewähltes Anzeigesystem (Werte im Projekt bleiben mm, N, MPa, Nm)
            "pitch": getattr(self, 'pitch', None),
            "res_preset_index": self.res_preset_combo.currentIndex(),
            "resolution": self.res_spinbox.value(),
            "voxel_count_target": getattr(self, "voxel_count_target", None),   # eingetippte Gesamtzahl (nur Info)
            "cut_cells": self.cut_cell_checkbox.isChecked(),
            "zwischenschritte_rechnen": getattr(self, "zwischenschritte_rechnen", None),   # GW2: letzte Antwort der Startfrage
            "zwischenschritte_anzahl": getattr(self, "zwischenschritte_anzahl", None),     # GW2: 5 oder 10 (Rapid, Startfrage)
            "gravity": {
                **({"load_cases": dict(self.gravity_load_cases)} if getattr(self, "gravity_load_cases", None) else {}),
                **({"schritte": dict(self.gravity_schritte)} if getattr(self, "gravity_schritte", None) else {}),
                "enabled": self.gravity_checkbox.isChecked(),
                "vector": [self.grav_x.text(), self.grav_y.text(), self.grav_z.text()],
            },
            "bcs": bcs_to_save,
            **({"waerme": self._waerme_projekt()} if self._waerme_projekt() is not None else {}),   # TM1: Bezug-/Anfangstemperatur
            "load_case_names": dict(getattr(self, "load_case_names", None) or {}),
            # MS2: Werkstoff je Lastfall und Bauteil – nur wenn vorhanden (Altprojekte bleiben Byte für Byte gleich)
            **({"load_case_materials": {k: {i: dict(m) for i, m in je.items()}
                                        for k, je in self.load_case_materials.items()}}
               if getattr(self, "load_case_materials", None) else {}),
            # Baugruppe: Werkstoff je Bauteil (Index wie Bauteilreihenfolge im STEP) und Kontakte
            "part_materials": {str(k): dict(v) for k, v in self.part_materials.items()},
            "part_colors": {str(k): str(v) for k, v in self.part_colors.items()},     # nur vom Nutzer gewählte (V2b)
            "part_names": [str(p.get("name", "")) for p in self.cad_parts],           # STEP-Labels verlieren Leerzeichen
            "contacts": [dict(c) for c in self.contacts],
            # KB1: vom Nutzer gelöschte Kontakte (Bauteilpaare) – die automatische Erkennung legt sie nicht wieder an
            "geloeschte_kontakte": sorted([list(k) for k in (getattr(self, "_geloeschte_kontakte", None) or set())]),
            # Topologie für Baugruppen (TO2, Doku 39): Rollen je Bauteil, Wandmodus, Wand je Fläche; fehlt = alles Bauraum
            "topologie_baugruppe": dict(getattr(self, "topologie_baugruppe", None) or {}),
            "views": [dict(v) for v in getattr(self, "saved_views", [])],
            "parallel_ansicht": bool(getattr(self, "parallel_ansicht", False)),     # UI2: Perspektive/Parallelansicht der 3D-Ansicht
            **({"skala_grenzen": {str(k): [float(v[0]), float(v[1])] for k, v in self.skala_grenzen.items()}}
               if getattr(self, "skala_grenzen", None) else {}),                    # AB1 (N115): Grenzen der manuellen Skala je Größe
            # Gitterausrichtung (F21): fehlt der Schlüssel (alte Projekte, Validierungsfälle), gilt R = I
            "grid_frame": GF.rahmen_fuer_projekt(self.grid_frame),
            "konvergenzstudien": [dict(d) for d in getattr(self, "konvergenzstudien", [])],     # C2: Auswertungsbaum
            "pfade": [dict(p) for p in getattr(self, "pfade", [])],     # ER1 (N3): gespeicherte Pfade (unverformte Endpunkte)
            "praezise": self._praezise_projekt(),     # PR7: Einstellungen des Exact-Modus (Doku 51 § 8)
        }

    # ------------------------------------------------------------------ Automatisches Sichern (F8)
    AUTOSAVE_INTERVAL_MS = 3 * 60 * 1000

    def _autosave_path(self):
        """Eine Sicherungsdatei je Benutzer (überschreibbar für Tests): %LOCALAPPDATA%/TensorV/autosave.json."""
        from src import appdaten
        return os.path.join(appdaten.datenordner(), "autosave.json")

    def _init_autosave(self):
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(self.AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._autosave_now)
        self._autosave_timer.start()
        if QApplication.platformName() != "offscreen":
            QTimer.singleShot(800, self._offer_autosave_restore)

    def _autosave_now(self):
        """Projektzustand (ohne Ergebnis) still sichern, wenn es ungespeicherte Änderungen gibt. Rückgabe: Pfad oder None."""
        if (not self.isWindowModified() or not self.cad_parts or not getattr(self, "cad_path", None)
                or getattr(self, "_progress", None) is not None or not self.main_dock.isEnabled()):
            return None
        import json
        path = self._autosave_path()
        try:
            data = self._collect_project_data(os.path.abspath(self.cad_path))
            data["autosave_for"] = self.project_file or ""
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
            os.replace(tmp, path)
        except Exception as e:                         # Sichern darf nie stören
            print(f"Autosicherung nicht möglich: {e}")
            return None
        return path

    def _autosave_clear(self):
        try:
            os.remove(self._autosave_path())
        except OSError:
            pass

    def _offer_autosave_restore(self):
        import json
        path = self._autosave_path()
        if not os.path.exists(path) or self.cad_parts:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            cad = d.get("cad_path") or ""
            if not os.path.exists(cad):
                self._autosave_clear()
                return
            from datetime import datetime
            when = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%d.%m.%Y %H:%M")
        except Exception:
            return
        a = QMessageBox.question(self, "Sicherung gefunden",
                                 f"Vom letzten Sitzungsende liegt eine automatische Sicherung vor ({when}):\n"
                                 f"{os.path.basename(cad)}\n\nWiederherstellen?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if a == QMessageBox.Yes:
            self.restore_autosave(path)
        else:
            self._autosave_clear()

    def restore_autosave(self, path=None):
        """Sicherung laden; sie bleibt als „ungespeichert“ markiert und zeigt auf das Originalprojekt (falls bekannt)."""
        import json
        path = path or self._autosave_path()
        with open(path, "r", encoding="utf-8") as f:
            orig = json.load(f).get("autosave_for") or None
        self._restoring_autosave = True
        try:
            self.load_project_file(path)
        finally:
            self._restoring_autosave = False
        self.project_file = orig if orig and os.path.exists(orig) else None
        self.setWindowModified(True)
        self._ru_gespeichert = None                    # die Sicherung ist nicht der gespeicherte Stand
        self.statusBar().showMessage("Automatische Sicherung wiederhergestellt – bitte speichern.")

    def closeEvent(self, event):
        """Schließen schützen (H8): nicht während der Rechnung, Rückfrage bei ungespeicherten Änderungen."""
        if getattr(self, "_progress", None) is not None or not self.main_dock.isEnabled():
            QMessageBox.information(self, "Berechnung läuft",
                                    "Die Berechnung läuft noch und kann nicht abgebrochen werden. "
                                    "Bitte warten, bis sie fertig ist, dann schließen.")
            event.ignore()
            return
        if not self._ungespeichert_fragen("Das Projekt hat ungespeicherte Änderungen. Vor dem Schließen speichern?"):
            event.ignore()
            return
        if QApplication.platformName() != "offscreen":
            self._autosave_clear()                       # regulär beendet → keine Absturz-Sicherung nötig
        self._solve_cache_leeren("Fenster geschlossen")  # GPU-Speicher der gehaltenen Hierarchie (Z1) freigeben
        event.accept()

    def _ungespeichert_rueckfrage(self, text):
        """Auswahl „Speichern / Verwerfen / Abbrechen“ bei ungespeicherten Änderungen; Rückgabe 'speichern', 'verwerfen' oder
        'abbrechen'. Tests ersetzen diese Methode (kein Dialog)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Ungespeicherte Änderungen")
        box.setText(text)
        b_save = box.addButton("Speichern", QMessageBox.AcceptRole)
        b_verwerfen = box.addButton("Verwerfen", QMessageBox.DestructiveRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.setDefaultButton(b_save)
        box.exec()
        gewaehlt = box.clickedButton()
        return "speichern" if gewaehlt == b_save else "verwerfen" if gewaehlt == b_verwerfen else "abbrechen"

    def _ungespeichert_fragen(self, text):
        """True, wenn es weitergehen darf: nichts Ungespeichertes, „Verwerfen“ oder erfolgreich gespeichert; False bei
        „Abbrechen“ oder fehlgeschlagenem Speichern. Ohne Bildschirm (Tests, Plattform „offscreen“) keine Rückfrage – sie
        würde den Lauf blockieren – außer ein Test hat `_ungespeichert_rueckfrage` ersetzt (`_rueckfrage_im_test`)."""
        if not (self.isWindowModified() and self.cad_parts):
            return True
        if QApplication.platformName() == "offscreen" and not getattr(self, "_rueckfrage_im_test", False):
            return True
        antwort = self._ungespeichert_rueckfrage(text)
        if antwort == "abbrechen":
            return False
        if antwort == "speichern" and not self.save_project_files():
            return False
        return True

    def on_new_project_fragen(self):
        """Knopf/Strg+N „Neues Projekt“: bei ungespeicherten Änderungen erst fragen (U23); sonst wie `on_new_project`."""
        if getattr(self, "_progress", None) is not None or not self.main_dock.isEnabled():
            QMessageBox.information(self, "Berechnung läuft", "Während der Rechnung kann kein neues Projekt begonnen werden.")
            return
        if self._ungespeichert_fragen("Das Projekt hat ungespeicherte Änderungen. Vor dem Neuanlegen speichern?"):
            self.on_new_project()

    def on_save_project(self, direkt=False):
        """Speichern: Projekt (Geometrie + Randbedingungen), nur Ergebnis (als Variante) oder beides. direkt=True (Knopf
        „Speichern“, Strg+S): kennt das Projekt schon eine Datei, wird dorthin gespeichert, ohne Dateidialog; „Speichern unter …“
        (Strg+Umschalt+S) und der Aufruf ohne Angabe fragen immer nach dem Ziel."""
        if not getattr(self, 'cad_path', None):
            QMessageBox.warning(self, "Fehler", "Kein CAD-Modell geladen!")
            return
        if not self._has_result():
            self.save_project_files(direkt)      # ohne Ergebnis gibt es nur eine sinnvolle Wahl
            return
        box = QMessageBox(self)
        box.setWindowTitle("Speichern")
        box.setText("Was soll gespeichert werden?")
        n_var = self._varianten_anzahl()
        box.setInformativeText(
            "Projekt: Geometrie, Randbedingungen, Material und Einstellungen im Projektordner.\n"
            "Ergebnis: aktuelles Ergebnis als Variante (mit Modell und Aufbau) unter <Projekt>\\varianten – "
            "diese Varianten erscheinen in 'Ergebnisse vergleichen'.\n"
            + (f"Im Projekt liegen bisher {n_var} Varianten." if n_var != 1 else "Im Projekt liegt bisher 1 Variante.")
            + "\nVarianten brauchen Platz und entstehen nur, wenn Sie „Nur Ergebnis“ oder „Beides“ wählen.")
        btn_proj = box.addButton("Nur Projekt", QMessageBox.ActionRole)
        btn_res = box.addButton("Nur Ergebnis", QMessageBox.ActionRole)
        btn_both = box.addButton("Beides", QMessageBox.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.RejectRole)
        box.setDefaultButton(btn_proj)                   # SP1 (N11): Standard „Nur Projekt“ – Varianten nur auf Wunsch
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_proj:
            self.save_project_files(direkt)
        elif clicked == btn_res:
            self.on_save_snapshot()
        elif clicked == btn_both:
            if self.save_project_files(direkt):
                self.on_save_snapshot()

    def _varianten_anzahl(self):
        """Anzahl der gespeicherten Varianten im Projektordner (0 ohne Projektdatei oder bei Lesefehler)."""
        if not getattr(self, "project_file", None):
            return 0
        try:
            from src.postprocessing.result_snapshot import ResultStore, project_store_dir
            return len(ResultStore(project_store_dir(self.project_file)).list())
        except Exception:                                # noqa: BLE001 – nur Anzeige
            return 0

    def _einblenden(self, text, ms=2000):
        """Kurze Einblendung (~2 s) unten mittig im Fenster, verschwindet von selbst (UI1)."""
        from PySide6.QtWidgets import QLabel
        from PySide6.QtCore import QTimer
        alt = getattr(self, "_einblend_label", None)
        if alt is not None:
            try:
                alt.deleteLater()
            except RuntimeError:          # schon gelöscht (Zeit abgelaufen)
                pass
        lb = QLabel(text, self)
        lb.setAlignment(Qt.AlignCenter)
        lb.setStyleSheet("background:#1f6f43;color:white;font-size:15px;font-weight:bold;padding:10px 22px;border-radius:8px;")
        lb.adjustSize()
        lb.move(max(0, (self.width() - lb.width()) // 2), max(0, self.height() - lb.height() - 70))
        lb.show()
        lb.raise_()
        self._einblend_label = lb
        QTimer.singleShot(ms, lambda l=lb: self._einblend_ende(l))

    def _einblend_ende(self, lb):
        try:
            lb.deleteLater()
        except RuntimeError:
            pass
        if getattr(self, "_einblend_label", None) is lb:
            self._einblend_label = None

    def save_project_files(self, direkt=False):
        """Speichert das Projekt als Ordner <Name>/ mit <Name>.json, Modellkopie und Unterordner 'varianten'. direkt=True und
        schon bekannte Projektdatei: ohne Dateidialog in dieselbe Datei."""
        if not hasattr(self, 'cad_path') or not self.cad_path:
            QMessageBox.warning(self, "Fehler", "Kein CAD-Modell geladen!")
            return False
        start = self.project_file or ""
        if direkt and start and os.path.isdir(os.path.dirname(os.path.abspath(start))):
            file_path = start
        else:
            file_path, _ = QFileDialog.getSaveFileName(self, "Projekt speichern unter (es wird ein Projektordner angelegt)"
                                                       if direkt is None else "Projekt speichern (es wird ein Projektordner angelegt)",
                                                       start, "FEM Projekt (*.json)")
        if not file_path:
            return False
        import shutil                                   # os kommt vom Modulkopf
        import json
        project_name = os.path.splitext(os.path.basename(file_path))[0]
        parent = os.path.dirname(os.path.abspath(file_path))
        # Erneutes Speichern in den bestehenden Projektordner → keinen weiteren Unterordner anlegen
        project_dir = parent if os.path.basename(parent) == project_name else os.path.join(parent, project_name)
        try:
            os.makedirs(project_dir, exist_ok=True)
        except Exception as e:
            QMessageBox.critical(self, "Fehler", f"Projektordner konnte nicht angelegt werden:\n{e}")
            return False
        file_path = os.path.join(project_dir, f"{project_name}.json")

        mehrere_dateien = len(self.cad_dateien) > 1      # Baugruppe aus mehreren Importen (V2b): eine gemeinsame Datei
        cad_ext = ".step" if mehrere_dateien else os.path.splitext(self.cad_path)[1]
        rel_cad_name = f"{project_name}_model{cad_ext}"
        abs_cad_target = os.path.join(project_dir, rel_cad_name)
        try:
            if mehrere_dateien:
                from src.geometry.importer import export_step_parts
                export_step_parts(self.cad_parts, abs_cad_target, R=self._grid_R())   # Namen als Labels, CAD-System
                self.cad_path = abs_cad_target
                self.cad_dateien = [abs_cad_target]
            # FIX: Ein geladenes Projekt erneut in denselben Ordner speichern → Quelle == Ziel
            # (WinError 32 / SameFileError) → Speichern brach ab.
            same = os.path.exists(abs_cad_target) and os.path.normcase(os.path.abspath(abs_cad_target)) == os.path.normcase(os.path.abspath(self.cad_path))
            if not same:
                shutil.copy2(self.cad_path, abs_cad_target)
        except Exception as e:
            QMessageBox.critical(self, "Fehler", f"Konnte CAD-Datei nicht kopieren:\n{e}")
            return False

        project_data = self._collect_project_data(rel_cad_name)
        try:
            # Erst in Temp-Datei schreiben, dann ersetzen → bei Fehlern bleibt das alte Projekt intakt
            tmp_path = file_path + ".tmp"
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(project_data, f, indent=4)
            sicherung_vor_ueberschreiben(file_path)      # PR9: Projekt in älterem Format als <Datei>.format<N>.bak sichern
            os.replace(tmp_path, file_path)
        except Exception as e:
            QMessageBox.critical(self, "Fehler beim Speichern", str(e))
            return False
        self.project_file = file_path
        self.setWindowModified(False)
        self._ru_gespeichert_merken()           # Rückgängig bis zu diesem Stand: Titel ohne Sternchen
        self._autosave_clear()                  # gespeichert → Sicherung überflüssig (F8)
        self._add_recent(file_path)             # „zuletzt geöffnet“ (Doku 34 § 7)
        self.cad_path = abs_cad_target          # ab jetzt mit der Kopie im Projektordner arbeiten
        self._vorschau_speichern(file_path)
        self.statusBar().showMessage(f"Projekt gespeichert in {project_dir}")
        self._einblenden(f"Projekt gespeichert: {project_name}")        # UI1 (T02): deutlicher als nur die Statusleiste
        self._praezise_ergebnis_speichern(file_path)           # PR8: Netz und Ergebnis der Exact-Rechnung daneben
        return True

    def _vorschau_ergebnis_bild(self):
        """U117: Vorschaubild des Projekts mit Ergebnis – Von-Mises (WG1: mit Wärme die Temperatur) auf der Ergebnisfläche, isometrisch, weißer Hintergrund,
        in einem eigenen Offscreen-Plotter (unabhängig von der gerade gewählten Ergebnisart und Ansicht). Ohne Ergebnis
        oder bei Fehlern None (dann gilt das Bild der Gesamtansicht)."""
        try:
            surf = getattr(self, "result_surface", None)
            name = "Spannung Von-Mises (MPa)"
            if surf is not None and "Temperatur (°C)" in surf.point_data:
                name = "Temperatur (°C)"                 # WG1: Ergebnis mit Wärme – die Vorschau zeigt die Temperatur
            if surf is None or name not in surf.point_data or not surf.n_points or not getattr(self, "computed_results", None):
                return None
            import pyvista as pv
            from PySide6.QtGui import QImage
            pl = pv.Plotter(off_screen=True, window_size=[640, 480])
            try:
                pl.set_background("white")
                pl.add_mesh(surf, scalars=name, cmap="turbo", show_scalar_bar=False, interpolate_before_map=True)
                pl.view_isometric()
                bild = pl.screenshot(return_img=True)
            finally:
                pl.close()
            h, w, _ = bild.shape
            return QImage(bild.tobytes(), w, h, 3 * w, QImage.Format_RGB888).copy()
        except Exception as e:  # noqa: BLE001 – dann das Bild der Gesamtansicht
            print("Vorschaubild mit Von-Mises nicht möglich:", e)
            return None

    def _vorschau_speichern(self, projektdatei):
        """U12: Vorschaubild <Projekt>_vorschau.png (aktuelle 3D-Ansicht, 320 px breit) für die Startseite. Fehler sind
        unkritisch (z. B. ohne Grafikkontext) und verhindern das Speichern nicht."""
        try:
            from src.ui.startseite import vorschau_pfad
            from PySide6.QtGui import QImage
            kamera = None
            q = self._vorschau_ergebnis_bild()                 # U117: mit Ergebnis immer Von-Mises isometrisch
            if q is not None:
                q.scaledToWidth(320, Qt.SmoothTransformation).save(vorschau_pfad(projektdatei), "PNG")
                return
            try:
                # U50: immer die isometrische Gesamtansicht (eigene Kamera), nicht die Ansicht beim Speichern – danach die
                # Kamera des Nutzers wiederherstellen (gilt für Rapid und Exact, es zählt, was gerade sichtbar ist)
                import vtk
                rend = self.plotter.renderer
                cam = rend.GetActiveCamera()
                kamera = vtk.vtkCamera()
                kamera.DeepCopy(cam)
                cam.SetFocalPoint(0.0, 0.0, 0.0)
                cam.SetPosition(1.0, -1.0, 0.8)
                cam.SetViewUp(0.0, 0.0, 1.0)
                rend.ResetCamera()
                self.plotter.render()
                bild = self.plotter.screenshot(return_img=True)
                h, w, _ = bild.shape
                q = QImage(bild.tobytes(), w, h, 3 * w, QImage.Format_RGB888)
            except Exception:  # noqa: BLE001 – ohne Renderkontext (Offscreen) kein Bild statt eines leeren
                return
            finally:
                if kamera is not None:
                    try:
                        self.plotter.renderer.GetActiveCamera().DeepCopy(kamera)
                        self.plotter.renderer.ResetCameraClippingRange()
                        self.plotter.render()
                    except Exception:  # noqa: BLE001
                        pass
            q.scaledToWidth(320, Qt.SmoothTransformation).save(vorschau_pfad(projektdatei), "PNG")
        except Exception as e:  # noqa: BLE001
            print("Vorschaubild nicht gespeichert:", e)

    def on_load_project(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Projekt laden", "", "FEM Projekt (*.json)")
        if file_path:
            self.projekt_oeffnen_fragen(file_path)

    def projekt_oeffnen_fragen(self, file_path):
        """U126: Projekt aus der Oberfläche öffnen (Knopf, Startseite, Liste „zuletzt geöffnet“): bei ungespeicherten
        Änderungen erst „Speichern / Verwerfen / Abbrechen“ fragen (wie beim Neuanlegen); nicht während einer Rechnung."""
        if getattr(self, "_progress", None) is not None or not self.main_dock.isEnabled():
            QMessageBox.information(self, "Berechnung läuft", "Während der Rechnung kann kein Projekt geöffnet werden.")
            return
        if self._ungespeichert_fragen("Das Projekt hat ungespeicherte Änderungen. Vor dem Öffnen speichern?"):
            self.load_project_file(file_path)

    def _flaechen_finder(self):
        """Suchfunktion Flächen-Hash → (Fläche, Bauteil-Index) über alle Flächen der geladenen Bauteile; erst genau, dann
        tolerant (gleicher Flächentyp, Fläche und Schwerpunkt innerhalb der Rundungstoleranz). Unbekannt: None."""
        face_map = {}   # hash -> (face, part_idx)
        face_list = []  # (Typ, [Fläche, X, Y, Z], face, part_idx) für tolerante Zuordnung
        for part_idx, p in enumerate(self.cad_parts):
            for f in p["shape"].faces():
                h = face_hash(f)
                face_map[h] = (f, part_idx)
                face_list.append((parse_face_hash(h), f, part_idx))

        tol_a, tol_k = flaechen_toleranzen(self._modell_diagonale())      # N15: relativ zur Modellgröße

        def find_face(h, teil=None):
            """teil (XE1): nur Flächen dieses Bauteils (Projekt speichert es je Fläche, „face_parts“); None = alle."""
            if teil is None and h in face_map:
                return face_map[h]
            # Tolerant: gleicher Flächentyp, Fläche & Schwerpunkt innerhalb Rundungstoleranz
            # (z.B. wenn 12.3455 in einer anderen Sitzung/Version als 12.345 statt 12.346 gerundet wird)
            target = parse_face_hash(h)
            if target is None:
                return None
            best, best_d = None, 1.0
            for parsed, f, part_idx in face_list:
                if parsed is None or parsed[0] != target[0] or (teil is not None and part_idx != teil):
                    continue
                d = flaechen_abstand(parsed[1], target[1], tol_a, tol_k)    # ≤ 1: innerhalb der Toleranz
                if d <= best_d:
                    best, best_d = (f, part_idx), d
            if best is None and teil is not None:            # Bauteil passt nicht mehr (Geometrie geändert): wie früher
                return find_face(h)
            return best
        return find_face

    def load_project_file(self, file_path):
        """Projekt laden. Das Laden bucht keine Rückgängig-Schritte; danach ist der geladene Zustand der Ausgangspunkt."""
        self._ru_sperre += 1
        try:
            self._load_project_file(file_path)
        finally:
            self._ru_sperre -= 1
        self._ru_basis(gespeichert=True)

    def _load_project_file(self, file_path):
        import json
        self._bf_schliessen_alle()                        # BF2: offene Bedienfenster gehören zum alten Projekt
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                project_data = json.load(f)
        except Exception as e:
            QMessageBox.critical(self, "Fehler beim Laden", str(e))
            return
        try:                                          # PR9: Formatnummer prüfen, alte Projekte im Speicher umstellen
            project_data, format_hinweise = migriere(project_data)
        except ProjektFormatFehler as e:
            print(f"Projekt nicht geladen: {file_path}: {str(e).splitlines()[0]}")
            QMessageBox.critical(self, "Projekt kann nicht geladen werden", str(e))
            return
        for h in format_hinweise:
            print(f"Projekt {str(file_path).replace(chr(92), '/').rsplit('/', 1)[-1]}: {h}")

        cad_path = project_data.get("cad_path")
        if not cad_path:
            QMessageBox.critical(self, "Fehler", "Ungültige Projektdatei (Kein CAD Pfad).")
            return
            
        import os
        if not os.path.isabs(cad_path):
            cad_path = os.path.join(os.path.dirname(file_path), cad_path)
            
        if not os.path.exists(cad_path):
            QMessageBox.critical(self, "Fehler", f"Die zugehörige CAD-Datei wurde nicht gefunden:\n{cad_path}")
            return
            
        # 1. Aktuelles Projekt verwerfen (FIX: vorher wurden Bauteile & Randbedingungen beim
        #    Laden in ein offenes Projekt doppelt angehängt), dann CAD importieren
        self.on_new_project()
        self.set_units(project_data.get("units"))   # F16: fehlt der Eintrag (altes Projekt) → mm, N, MPa, Nm wie bisher
        # Eine geladene Variante (varianten/<id>/aufbau.json) ist ein Archivstand, kein eigenes Projekt:
        # neue Varianten sollen nicht darin verschachtelt werden → vor dem Zwischenspeichern neu speichern lassen.
        variants_dir = os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(file_path))))
        is_variant = os.path.basename(file_path) == "aufbau.json" and variants_dir == "varianten"
        self._titel_name_var = (os.path.basename(os.path.dirname(os.path.abspath(file_path))) + " (Variante)") if is_variant else None
        self.project_file = None if is_variant else os.path.abspath(file_path)
        if not is_variant:
            self._add_recent(file_path)             # „zuletzt geöffnet“ (Doku 34 § 7)
        # Rahmen R aus dem Projekt (fehlt der Schlüssel: wie CAD) – vor dem Import, der die Körper dreht
        self.grid_frame = GF.rahmen_aus_projekt(project_data.get("grid_frame"))
        self.on_import_cad(cad_path)
        if not self.cad_parts:
            QMessageBox.critical(self, "Fehler", f"Die CAD-Datei konnte nicht geladen werden:\n{cad_path}")
            return
        
        # 2. Material und Pitch setzen
        if "material" in project_data:
            self.material = dict(project_data["material"])     # E in MPa (GPa-Altprojekte: migriere, src/projektformat.py)
            if set(self.material) == {"E", "nu", "rho"} and (self.material["E"], self.material["nu"], self.material["rho"]) \
                    == (210000.0, 0.3, 7.85):                    # UA3 (U62): alter Standardwerkstoff ohne Re = der Baustahl, den der
                self.material["Re"] = 235.0                      # Dialog „Material definieren“ anzeigt (sonst keine Sicherheit/Auslastung)
            if ist_alter_standard(self.material):                # TW1 (N15): Altprojekt mit dem Standard ohne Wärmewerte: λ, c, α, T_max ergänzen
                self.material = standard_werkstoff()
        pm = project_data.get("part_materials") or {}
        self.part_materials = {int(k): dict(v) for k, v in pm.items() if int(k) < len(self.cad_parts)}
        self._waerme_laden(project_data.get("waerme"))           # TM1: fehlt (Altprojekt) → Bezugstemperatur 23 °C
        self.part_colors = {int(k): str(v) for k, v in (project_data.get("part_colors") or {}).items()
                            if int(k) < len(self.cad_parts)}
        self._apply_part_names(project_data.get("part_names"))
        self._apply_part_colors()
        tb_ = project_data.get("topologie_baugruppe")    # TO2: fehlt (Altprojekt) → alle Bauteile „optimieren“
        self.topologie_baugruppe = dict(tb_) if tb_ else None
        if "contacts" in project_data:          # sonst gelten die beim Import erkannten Kontakte (Verbund)
            n = len(self.cad_parts)
            self.contacts = [dict(c) for c in project_data["contacts"]
                             if 0 <= int(c.get("part_a", -1)) < n and 0 <= int(c.get("part_b", -1)) < n]
            self._refresh_contact_items()
        self._geloeschte_kontakte = {(min(int(k[0]), int(k[1])), max(int(k[0]), int(k[1])))     # KB1
                                     for k in project_data.get("geloeschte_kontakte") or [] if len(k) == 2}
        if "pitch" in project_data:
            self.pitch = project_data["pitch"]
        zw_ = project_data.get("zwischenschritte_rechnen")                 # GW2: letzte Antwort der Startfrage
        self.zwischenschritte_rechnen = None if zw_ is None else bool(zw_)
        za_ = project_data.get("zwischenschritte_anzahl")                  # GW2: 5 oder 10 Zwischenschritte (Rapid)
        self.zwischenschritte_anzahl = int(za_) if za_ else None
        if "res_preset_index" in project_data:
            self.res_preset_combo.setCurrentIndex(project_data["res_preset_index"])
        if "resolution" in project_data:  # nach dem Preset setzen (Preset überschreibt die Spinbox)
            self.res_spinbox.setValue(int(project_data["resolution"]))
        if "cut_cells" in project_data:
            self.cut_cell_checkbox.setChecked(bool(project_data["cut_cells"]))
        # SI1: der frühere Schlüssel „stellungen_vm“ (Option Spannungen in Zwischenstellungen) wird ignoriert – immer gerechnet
        grav = project_data.get("gravity")
        if isinstance(grav, dict):
            gv = list(grav.get("vector", ["0", "0", "-9.81"])) + ["0", "0", "0"]
            self.grav_x.setText(str(gv[0])); self.grav_y.setText(str(gv[1])); self.grav_z.setText(str(gv[2]))
            self.gravity_checkbox.setChecked(bool(grav.get("enabled", False)))
            self.gravity_load_cases = dict(grav.get("load_cases") or {}) or None
            self.gravity_schritte = {str(k): float(v) for k, v in dict(grav.get("schritte") or {}).items()} or None
        self.load_case_names = dict(project_data.get("load_case_names") or {}) or None
        # MS2: Werkstoff je Lastfall und Bauteil (fehlt in Altprojekten = überall Grundwerkstoff)
        from src import materialstudie as _MS
        self.load_case_materials = _MS.bereinigt(project_data.get(_MS.SCHLUESSEL), len(self.cad_parts) or 1) or None

        self.saved_views = [dict(v) for v in project_data.get("views", []) if isinstance(v, dict) and "position" in v]
        try:
            self.set_parallel_ansicht(bool(project_data.get("parallel_ansicht", False)), status=False)
        except Exception as e:                                       # noqa: BLE001 – nur die Ansicht
            print(f"Parallelansicht nicht gesetzt ({e})")
        self.skala_grenzen = {}                                      # AB1 (N115)
        for k_, v_ in dict(project_data.get("skala_grenzen") or {}).items():
            try:
                if len(v_) == 2 and float(v_[1]) > float(v_[0]):
                    self.skala_grenzen[str(k_)] = [float(v_[0]), float(v_[1])]
            except (TypeError, ValueError):
                pass
        self.konvergenzstudien = [d for d in project_data.get("konvergenzstudien", []) if isinstance(d, dict) and d.get("groessen")]
        self.pfade_zuruecksetzen([p for p in project_data.get("pfade", []) if isinstance(p, dict)])     # ER1 (N3)
        self._praezise_laden(project_data.get("praezise"))          # PR7: Einstellungen; ein früheres Exact-Ergebnis fällt weg
        self._praezise_knoepfe()

        # 3. BCs wiederherstellen
        loaded_bcs = project_data.get("bcs", [])
            
        # Alle aktuellen CAD Faces vorbereiten, um die Hashes zu finden
        import traceback
        try:
            from build123d import Vector
            from src.geometry.importer import face_to_polydata
            
            find_face = self._flaechen_finder()

            missing = []
            abgeglichen = []                      # WT1: Lastdialog-Wert ≠ Lastfall-Tabelle (Altprojekt), Tabelle gilt
            n_scharnier = 0                       # „Scharnier/Pinned“ → als „Fest“ geladen (A2)
            umgestellt = {}                       # LG2: Gelenk / Starre Kopplung / Remote-Kraft → Fernpunkt bzw. Fernpunkt-Last
            for bc_data in loaded_bcs:
                if bc_data.get("type") == "temperature":         # W1: sonst fiele sie still weg (keine Flächen)
                    self.bcs.append(temperatur_laden(bc_data))
                    continue
                hashes = bc_data.get("hashes") or [bc_data.get("hash")]
                override_faces = []
                for h, teil_ in zip(hashes, flaechen_teile(bc_data, hashes)):
                    found = find_face(h, teil_)
                    if found is not None:
                        f, part_idx = found
                        override_faces.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": part_idx})
                if len(override_faces) < len([h for h in hashes if h]):
                    missing.append(f"{bc_data.get('subtype')} ({len(hashes) - len(override_faces)} von {len(hashes)} Flächen nicht gefunden)")
                if override_faces:
                    # WT1 (Doku 33, U104): Der Lastdialog-Wert und der einzige Eintrag der Lastfall-Tabelle sind verschieden (Altprojekt).
                    # Gerechnet wurde immer der Tabellenwert; er gilt weiter, der Dialogwert folgt ihm, damit Anzeige und Rechnung stimmen.
                    tab_ = bc_data.get("load_cases")
                    if (isinstance(tab_, dict) and len(tab_) == 1 and isinstance(bc_data.get("value"), list)
                            and isinstance(next(iter(tab_.values())), list) and next(iter(tab_.values())) != bc_data["value"]):
                        neu_ = list(next(iter(tab_.values())))
                        abgeglichen.append(f"{bc_data.get('display') or bc_data.get('subtype')}: Lastdialog "
                                           f"{[0.0 if c is None else c for c in bc_data['value']]}, Lastfall-Tabelle {neu_} – "
                                           "gerechnet wurde der Tabellenwert, er gilt jetzt auch in der Anzeige")
                        bc_data = dict(bc_data, value=neu_)
                        bc_data.pop("display", None)
                    try:                                           # LG2: alte Arten, die es im Menü nicht mehr gibt, rechnen als Fernpunkt
                        art_alt = art_von_bc(bc_data)
                    except (BCArtFehler, ValueError):
                        art_alt = None                                 # unbekannter Text: Meldung weiter unten
                    if art_alt in ALTE_ARTEN_FERNPUNKT:
                        bc_data = bc_migriere(bc_data)
                        umgestellt[art_alt] = umgestellt.get(art_alt, 0) + 1
                    bc_val = bc_data["value"]
                    display_val = bc_data.get("display") or bc_display_text(bc_data["type"], bc_data.get("subtype"), bc_val)
                    # A1/M1: Kennung prüfen – fehlt sie (Altprojekt), kommt sie aus dem Text; unbekannter Text →
                    # Meldung, die Randbedingung wird nicht still übernommen; Widerspruch/unbekannter Wert → Meldung, Text gilt
                    try:
                        art_text = art_aus_text(bc_data["type"], bc_data.get("subtype"), bc_data.get("load_point"),
                                                bc_data.get("load_edge"))
                    except BCArtFehler as e_art:
                        missing.append(f"{e_art}")
                        continue
                    art_datei = bc_data.get("art")
                    if art_datei is not None:
                        try:
                            if Art(art_datei) is not art_text:
                                missing.append(f"{bc_data.get('subtype')}: Kennung „{art_datei}“ im Projekt widerspricht dem Text "
                                               f"(Kennung „{art_text.value}“ aus dem Text verwendet)")
                        except ValueError:
                            missing.append(f"{bc_data.get('subtype')}: unbekannte Kennung „{art_datei}“ im Projekt "
                                           f"(Kennung „{art_text.value}“ aus dem Text verwendet)")

                    self._apply_bc_to_selection(
                        bc_type=bc_data["type"],
                        bc_subtype=bc_data["subtype"],
                        bc_val=bc_data["value"],
                        display_val=display_val,
                        override_faces=override_faces,
                        existing_key=None,
                        torque_center=bc_data.get("torque_center"),
                        extra={**{k: bc_data[k] for k in EXTRA_BC_KEYS if bc_data.get(k) is not None},
                               "active": bool(bc_data.get("active", True))},
                        art=art_text
                    )
                    n_scharnier += art_text == Art.SCHARNIER
            
            self.plotter.render()
            self._temperatur_zeilen_sync()                # W2: Temperatur-Randbedingungen haben Baumzeilen
            self._sync_load_case_columns()
            if umgestellt:
                self._alte_arten_melden(umgestellt)
            if n_scharnier:
                QMessageBox.information(self, "Lager „Scharnier/Pinned“ als „Fest“ geladen",
                                        f"{n_scharnier} Lager „Scharnier/Pinned“ wurde(n) als „Fest (XYZ gesperrt)“ übernommen. Die "
                                        "Rechnung ist dieselbe (der Eintrag wirkte schon wie Fest und ist nicht mehr im Menü). "
                                        "Für ein echtes Gelenk „Fernpunkt / Gelenk“ mit der Vorlage „Kugelgelenk“ bzw. "
                                        "„Scharnier um Achse“ wählen.")
            if abgeglichen:
                QMessageBox.information(self, "Wert abgeglichen", "Im Projekt standen zwei verschiedene Werte für dieselbe Last:"
                                        + chr(10) + chr(10) + chr(10).join(abgeglichen) + chr(10) + chr(10)
                                        + "Bitte prüfen und das Projekt neu speichern.")
            if missing:
                QMessageBox.warning(self, "Randbedingungen unvollständig",
                                    "Folgende Randbedingungen konnten nicht (vollständig) wiederhergestellt werden – "
                                    "wurde das CAD-Modell geändert?\n\n" + "\n".join(missing))
                self.statusBar().showMessage(f"Projekt geladen – {len(missing)} Randbedingung(en) unvollständig!")
            else:
                self.statusBar().showMessage(f"Projekt erfolgreich geladen ({len(self.bcs)} Randbedingungen).")

        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, "Fehler beim Wiederherstellen der Randbedingungen", str(e))

        # Automatisch Voxelnetz berechnen, falls Pitch gesetzt wurde (auch ohne Randbedingungen)
        if getattr(self, 'pitch', None):
            self.on_voxelize()
        self._set_results_stale(False)
        self._konvergenz_baum_neu()
        self._praezise_ergebnis_nachladen(file_path)        # PR8: gespeichertes Ergebnis der Exact-Rechnung (falls vorhanden)
        self.setWindowModified(False)            # frisch geladen = nichts Ungespeichertes
        if format_hinweise:                      # PR9: Hinweis auf die Umstellung eines alten Projekts
            self.statusBar().showMessage(format_hinweise[0], 15000)
        if any(b.get("type") == "thermal" for b in self.bcs) and "luft" not in (project_data.get("waerme") or {}):
            # TW1 (N17): Altprojekt mit Wärme-Randbedingungen, aber ohne Angabe zur Luft – es gilt jetzt der Standard
            self.statusBar().showMessage("Hinweis: Freie Außenflächen geben jetzt von sich aus Wärme an Luft ab (Standard, "
                                         f"h = {self._luft()['h']:g} W/(m²·K)). Ändern oder ausschalten: Eintrag „Konvektion an Luft "
                                         "(Standard)“ im Modellbaum.", 20000)

    def _alte_arten_melden(self, umgestellt):
        """LG2: einmalige Meldung beim Laden, wenn Gelenk, Starre Kopplung oder Remote-Kraft als Fernpunkt übernommen wurden.
        Nicht blockierend (Fenster-modal, `open`), damit Skripte und Tests nicht hängen; zusätzlich in der Statuszeile."""
        namen = {Art.GELENK_PUNKT: "Gelenk (Punkt)", Art.GELENK_ACHSE: "Gelenk (Achse)", Art.STARRE_KOPPLUNG: "Starre Kopplung",
                 Art.FERNLAST: "Remote-Kraft"}
        liste = ", ".join(f"{n}× {namen[a]}" for a, n in umgestellt.items())
        text = ("Projekt aus einer älteren Version: Gelenk/Starre Kopplung/Remote-Kraft als Fernpunkt übernommen – "
                "Ergebnis unverändert.\n\nUmgestellt: " + liste + ".\nBeim nächsten Speichern steht das Projekt in der neuen Form.")
        print("Projekt aus einer älteren Version: " + liste + " als Fernpunkt übernommen.")
        self.statusBar().showMessage("Projekt aus einer älteren Version: " + liste + " als Fernpunkt übernommen – Ergebnis unverändert.",
                                     20000)
        box = QMessageBox(QMessageBox.Information, "Projekt aus einer älteren Version", text, QMessageBox.Ok, self)
        box.setWindowModality(Qt.WindowModal)
        box.setAttribute(Qt.WA_DeleteOnClose, True)
        box.open()

    def on_new_project(self):
        self._bf_schliessen_alle()                        # BF2
        self._solve_cache_leeren("Projekt geleert")
        self.clear_selection()
        if self.clip_action_btn.isChecked():          # Schnittansicht samt Werkzeug beenden
            self.clip_action_btn.setChecked(False)
            self.on_clip_toggled(False)
        self._remove_clip_gizmo()
        self.result_surface = None
        self.result_cad_mode = False
        self.cad_parts = []
        self.bcs.clear()
        self.contacts = []
        self._geloeschte_kontakte = set()                # KB1: neues Modell – nichts mehr vergessen
        self.part_materials = {}
        self.bezugstemperatur, self.part_t0, self.part_quelle = 23.0, {}, {}   # TM1, TM6
        self.part_halten = {}                                                  # WB1 (N71)
        self.luft, self._luft_gezeigt = None, False                           # TW1: Standard-Konvektion an Luft (Standard)
        if hasattr(self, "bezug_btn"):
            self.bezug_btn.setText(self._bezug_text())
        self.topologie_baugruppe = None                 # TO2: Rollen der Topologie für Baugruppen
        self.part_colors = {}
        self.cad_dateien = []
        self._contact_highlight = []
        self._bc_highlight = []
        self.cad_path = None
        self._remove_lod_actor()
        self._face_idx_cache = None
        self.last_hovered_face = None
        self.hover_actor = None
        self.plotter.clear()
        # FIX: clear() entfernt auch alle Lichter → Ergebnisse wurden danach unbeleuchtet (flach, blass) gezeichnet
        self.plotter.renderer.remove_all_lights()
        self.plotter.enable_lightkit()
        self._apply_plot_text_color()
        self._axes_actor = None
        self._install_axes_widget()
        self.grid_frame = self._default_grid_frame()
        self.actors.clear()
        # UB3 (N193): Netzvorschau des vorherigen Projekts verwerfen (sonst liegt sie über dem neuen Modell)
        for attr_ in ("_praezise_netz", "_praezise_netz_fertig", "_praezise_netz_art"):
            if hasattr(self, attr_):
                setattr(self, attr_, None)
        self.computed_results = None
        self.computed_displacements = None
        self.load_case_results = {}
        self.result_warnings = []
        self._singularity_cache = None
        self._cad_result_cache = None
        self._geom_key = None
        self._bc_counter = 0
        self._set_results_stale(False)
        self.setWindowModified(False)
        for attr in ("warped_cad", "solid_result_mesh", "active_scalar"):
            if hasattr(self, attr):
                delattr(self, attr)
        self.slice_clip_actor = None
        self.result_combo.setEnabled(False)
        self.snapshot_btn.setEnabled(False)
        self._titel_name_var = None
        self.project_file = None
        self.pitch = None
        self.material = standard_werkstoff()      # wie main.py (UA3, TW1)
        self.saved_views = []
        self.konvergenzstudien = []
        self._praezise_laden(None)
        self._praezise_knoepfe()
        # Solver-Einstellungen auf Standard
        self.res_preset_combo.setCurrentIndex(1)
        self.res_spinbox.setValue(64)
        self.voxel_estimate_label.setText("")
        self.voxel_count_edit.clear()
        self.voxel_count_target = None
        self.last_resources = None
        self.yield_lamp.hide()
        for w in (self.sb_voxels, self.sb_solve, self.sb_gpu):
            w.setText("")
            w.hide()
        self.cut_cell_checkbox.setChecked(True)
        self.gravity_checkbox.setChecked(False)
        self.grav_x.setText("0"); self.grav_y.setText("0"); self.grav_z.setText("-9.81")
        self.setup_model.removeRows(0, self.setup_model.rowCount())
        self.eval_model.removeRows(0, self.eval_model.rowCount())
        self.clear_measurements()
        self._reset_eval_settings()
        self._ru_basis(gespeichert=True)             # leeres Projekt: Verlauf leer
        self.statusBar().showMessage("Neues leeres Projekt gestartet.")
        self._startseite_zeigen()
