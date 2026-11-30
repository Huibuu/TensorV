"""Geometrie des Hauptfensters (N3, A6): CAD-/STL-Import, Modell austauschen, Geometrie anpassen, Gitterausrichtung,
STEP-Export, Voxelisieren (Auflösung, Wandstärke-Prüfung). Wörtlich aus `main.py` verschoben; die Klasse wird in
`MainWindow` eingemischt."""
import os
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QLabel, QMessageBox, QDialog, QPushButton
)
from PySide6.QtGui import QStandardItem
from PySide6.QtCore import Qt, QTimer
import vtk
import numpy as np
from src.geometry.importer import load_step_parts, face_to_polydata
from src.geometry import grid_frame as GF
from src import units as UN                     # F16: Einheitensystem der Oberfläche (intern immer mm, N, MPa)
from src.bc_arten import Art   # A1/M1: feste Kennung bc["art"] (Doku 11 „Kennungen“)
from src.geometry.voxelizer import create_voxel_mesh
from src.fenster.rueckgaengig import geometrieschritt
from src.fenster.hilfen import (EXTRA_BC_KEYS, _art_oder_none, face_hash, bc_display_text, parse_face_hash, flaechen_toleranzen,
                                flaechen_abstand, ue)


# Auflösungs-Presets als ZIEL-GESAMTZAHL an Voxeln (nicht Voxel entlang der längsten Kante:
# das ergab je nach Bauteilform 0.2 Mio. bis 64 Mio. Voxel). Gemessen auf RTX 3070 Laptop (8 GB):
# ~1.3 KB GPU-Speicher und ~1.3 KB RAM pro Voxel, 2.5 Mio. Voxel ≈ 12 s, 5 Mio. ≈ 40 s.
RESOLUTION_PRESETS = [
    ("Sehr Grob", 100_000),
    ("Grob", 300_000),
    ("Mittel", 1_000_000),
    ("Fein", 2_500_000),
    ("Sehr Fein", 5_000_000),
]


# Arten mit Vektorwert, der beim Bewegen des Modells mitgedreht wird (alle Texte mit „Vektor“; Kraft Normal nicht)
_BEWEGUNG_VEKTOR = frozenset({Art.KRAFT_VEKTOR, Art.MOMENT, Art.VERSCHIEBUNG_VEKTOR, Art.LAGERLAST, Art.FERNLAST,
                              Art.PUNKTLAST, Art.KANTENLAST, Art.STARRE_KOPPLUNG, Art.FERNPUNKT_LAST})


def _neue_nachbarflaechen(faces, cur, orig_map):
    """
    KR2 (Befund N4c): neue Flächen aus „Geometrie anpassen“ (kein Abbild einer Fläche des Ausgangsmodells, z. B. die beim
    Offset neu gebauten Rundungen oder die Seitenflächen beim Aufdicken einer Kontaktfläche), die eine Kante mit einer Fläche
    aus cur teilen – sie gehören zur selben Kontaktseite. Ohne sie dringt das Gegenstück dort ein, und die Kontaktrechnung
    findet keinen Gleichgewichtszustand (P18, Offset der oberen Hakenfläche +0,5 mm: beide Rundungen der Hakenspitze fielen
    aus dem Kontakt, 150 Kontakt-Iterationen je Teilschritt, Doku 33 „KR2“).
    Rückgabe: Indizes in faces (Bauteil wie die Flächen aus cur).
    """
    try:
        abbild = {x for v in orig_map.values() for x in v}
        teile = {faces[c].part_idx for c in cur}

        def kanten(f):
            sh = getattr(f.face, "wrapped", f.face)
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_EDGE
            ex, out = TopExp_Explorer(sh, TopAbs_EDGE), []
            while ex.More():
                out.append(ex.Current())
                ex.Next()
            return out
        k_cur = [e for c in cur for e in kanten(faces[c])]
        neu = []
        for j, f in enumerate(faces):
            if j in abbild or j in cur or f.part_idx not in teile:
                continue
            if any(e.IsSame(k) for e in kanten(f) for k in k_cur):
                neu.append(j)
        return neu
    except Exception:                                    # noqa: BLE001 – Ergänzung, die Zuordnung bleibt gültig
        return []


# ---------------------------------------------------------------------------------------------- Kamera (UA7, U12/U13)
# Vorher (VTK-Trackball): Das Rad fuhr die Kamera auf den Brennpunkt (Modellmitte) zu, je Schritt Abstand / 1,21 – nie
# darüber hinaus. Liegt die sichtbare Fläche hinter dem Brennpunkt (Mitte in der Luft, z. B. Bügel, Rahmen), wird jeder
# Schritt auf der Fläche kleiner (Reinzoomen „immer langsamer“), und Verschieben rechnet in der Brennpunktebene (bei
# starkem Zoom fast kein Weg auf der Fläche). Jetzt: Zoom zur Stelle unter der Maus (Strahltreffer auf dem Modell), und der
# Brennpunkt liegt danach in der Tiefe dieser Fläche; Verschieben greift die Fläche unter der Maus. Doku 34 „Kamera“.

def punkt_unter_maus(renderer, x, y):
    """Weltpunkt der sichtbaren Fläche unter dem Bildpunkt (x, y); None über leerem Hintergrund. Strahltreffer auf allen
    sichtbaren Akteuren (auch nicht wählbaren wie der Netzvorschau), Schnittebenen der Mapper zählen. Der Tiefenpuffer
    (GetZ) wäre schneller, hängt aber im Offscreen-Betrieb (Messung UA7) – Dauer ohne Zell-Locator ~70 ms bei 720 000
    Dreiecken, darum merkt sich der Zoom den Punkt, solange die Maus steht (`kamera_zoom_zur_maus`)."""
    picker = vtk.vtkCellPicker()
    picker.SetTolerance(0.0)
    picker.PickFromListOn()
    n = 0
    acts = renderer.GetActors()
    acts.InitTraversal()
    for _ in range(acts.GetNumberOfItems()):
        a = acts.GetNextActor()
        if a is not None and a.GetVisibility() and a.GetMapper() is not None:
            picker.AddPickList(a)
            n += 1
    if n == 0 or not picker.Pick(float(x), float(y), 0.0, renderer) or picker.GetCellId() < 0:
        return None
    return np.array(picker.GetPickPosition(), dtype=float)


def _strahl_in_tiefe(renderer, x, y, tiefe):
    """Punkt auf dem Sichtstrahl durch (x, y), der in Blickrichtung `tiefe` vor der Kamera liegt (Ersatz ohne Fläche)."""
    cam = renderer.GetActiveCamera()
    c = np.array(cam.GetPosition(), dtype=float)
    d = np.array(cam.GetDirectionOfProjection(), dtype=float)
    renderer.SetDisplayPoint(float(x), float(y), 0.0)
    renderer.DisplayToWorld()
    p0 = np.array(renderer.GetWorldPoint(), dtype=float)
    renderer.SetDisplayPoint(float(x), float(y), 1.0)
    renderer.DisplayToWorld()
    p1 = np.array(renderer.GetWorldPoint(), dtype=float)
    if abs(p0[3]) < 1e-300 or abs(p1[3]) < 1e-300:
        return np.array(cam.GetFocalPoint(), dtype=float)
    p0, p1 = p0[:3] / p0[3], p1[:3] / p1[3]
    if cam.GetParallelProjection():                      # Parallelprojektion: Strahl parallel zur Blickrichtung
        return p0 + d * (tiefe - float(np.dot(p0 - c, d)))
    r = p1 - p0
    rd = float(np.dot(r, d))
    if rd <= 1e-300:
        return np.array(cam.GetFocalPoint(), dtype=float)
    return c + r * (tiefe / rd)


def kamera_zoom_zur_maus(renderer, x, y, faktor):
    """Ein Radschritt: faktor > 1 = näher heran. Die Kamera wird um den Punkt P unter der Maus gestreckt (P bleibt an seinem
    Bildort, Abstand zu P / faktor) – auf der Fläche wirkt jeder Schritt gleich stark, auch ganz nah. Danach liegt der
    Brennpunkt in der Tiefe von P (Drehen und Verschieben beziehen sich auf die gezeigte Fläche). Über leerem Hintergrund
    gilt der Punkt auf dem Mausstrahl in der bisherigen Brennpunkttiefe."""
    cam = renderer.GetActiveCamera()
    c = np.array(cam.GetPosition(), dtype=float)
    f = np.array(cam.GetFocalPoint(), dtype=float)
    d = f - c
    dist = float(np.linalg.norm(d))
    if dist <= 0.0 or faktor <= 0.0:
        return
    d /= dist
    # Maus steht und die Kamera kommt vom letzten Radschritt: P liegt weiter genau unter der Maus (Streckung um P) –
    # nicht neu suchen (schnelles Drehen am Rad ruckelt sonst bei großen Netzen)
    merk = _ZOOM_MERK.get(id(renderer))
    if merk is not None and merk[0] == (int(x), int(y)) and merk[1] == (tuple(c), tuple(f)):
        p = merk[2]
    else:
        p = punkt_unter_maus(renderer, x, y)
        if p is None or float(np.dot(p - c, d)) <= 0.0:
            p = _strahl_in_tiefe(renderer, x, y, dist)
    if cam.GetParallelProjection():
        s = (p - f) - float(np.dot(p - f, d)) * d         # nur quer zur Blickrichtung verschieben
        cam.SetFocalPoint(*(f + s * (1.0 - 1.0 / faktor)))
        cam.SetPosition(*(c + s * (1.0 - 1.0 / faktor)))
        cam.SetParallelScale(cam.GetParallelScale() / faktor)
    else:
        c2 = p + (c - p) / faktor
        tiefe = float(np.dot(p - c2, d))
        cam.SetPosition(*c2)
        cam.SetFocalPoint(*(c2 + d * tiefe))
    renderer.ResetCameraClippingRange()
    _ZOOM_MERK[id(renderer)] = ((int(x), int(y)), (tuple(cam.GetPosition()), tuple(cam.GetFocalPoint())), p)
    return p


_ZOOM_MERK = {}                                          # id(Renderer) → (Mausort, Kamera nach dem Schritt, P)


def brennpunkt_auf_flaeche(renderer, x, y):
    """Vor dem Verschieben: Brennpunkt auf der Blickachse in die Tiefe der Fläche unter der Maus legen (das Bild ändert sich
    nicht). VTK verschiebt in der Brennpunktebene – so folgt die gegriffene Fläche genau der Maus."""
    cam = renderer.GetActiveCamera()
    if cam.GetParallelProjection():
        return
    p = punkt_unter_maus(renderer, x, y)
    if p is None:
        return
    c = np.array(cam.GetPosition(), dtype=float)
    d = np.array(cam.GetDirectionOfProjection(), dtype=float)
    tiefe = float(np.dot(p - c, d))
    if tiefe > 0.0:
        cam.SetFocalPoint(*(c + d * tiefe))


RAD_FAKTOR_STANDARD = 1.1 ** (10 * 0.2 * 1.0)          # VTK-Vorgabe: Bewegungsfaktor 10, Radfaktor 1 → 1,21


def rad_faktor(style):
    """Zoomfaktor je Radschritt wie bei VTK (1,1 ^ (Bewegungsfaktor · 0,2 · Radfaktor) = 1,21)."""
    return 1.1 ** (style.GetMotionFactor() * 0.2 * style.GetMouseWheelMotionFactor())


class GeometrieMixin:

    def on_export_step(self, path=None):
        """Aktuelles Modell (nach „Geometrie anpassen“, Baugruppe mit Bauteilnamen) als STEP im CAD-System ausgeben."""
        if not self.cad_parts:
            QMessageBox.information(self, "Exportieren", "Es ist noch kein Modell geladen – bitte 'CAD Importieren'.")
            return None
        formen = [p for p in self.cad_parts if p.get("shape") is None]       # Topologie-Form: nur ein Netz, kein CAD-Körper
        if path is None and not formen and getattr(self, "topology_result", None) is not None:
            # UB2 (N147): Es gibt eine optimierte Form, die noch nicht als Bauteil übernommen ist – der Anwender will meist sie
            box = QMessageBox(self)
            box.setWindowTitle("Exportieren")
            box.setText("Es liegt eine optimierte Form aus der Topologieoptimierung vor. Was soll exportiert werden?")
            b_form = box.addButton("Die optimierte Form", QMessageBox.AcceptRole)
            b_modell = box.addButton("Das Modell (ohne Form)", QMessageBox.AcceptRole)
            box.addButton("Abbrechen", QMessageBox.RejectRole)
            box.setDefaultButton(b_form)
            box.exec()
            if box.clickedButton() is b_form:
                return self.topologie_form_exportieren()
            if box.clickedButton() is not b_modell:
                return None
        if path is None:
            base = os.path.splitext(self.project_file or self.cad_path or "modell")[0] + "_export.step"
            path, filt = QFileDialog.getSaveFileName(self, "Modell exportieren (STEP oder STL)", base,
                                                     "STEP Dateien (*.step *.stp);;STL Dateien (*.stl)")
            if path and not os.path.splitext(path)[1]:           # UB2: Endung nach dem gewählten Dateityp
                path += ".stl" if "stl" in str(filt).lower() else ".step"
        if not path:
            return None
        if path.lower().endswith(".stl"):
            return self._export_modell_stl(path)
        n_dreiecke = sum(int(p["mesh"].n_cells) for p in formen)
        if n_dreiecke > 150_000 and QMessageBox.question(
                self, "Exportieren",
                f"Die Form hat {n_dreiecke} Dreiecke; das Umwandeln in einen STEP-Körper dauert dann mehrere Minuten und die "
                "Datei wird sehr groß (jede Facette eine eigene Fläche).\n\nFortfahren?") != QMessageBox.Yes:
            return None
        from src.geometry.importer import export_step_parts
        if formen:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.statusBar().showMessage("Form wird in einen STEP-Körper umgewandelt …")
            QApplication.processEvents()
        try:
            n = export_step_parts(self.cad_parts, path, R=self._grid_R())
        except Exception as e:                                   # noqa: BLE001 – dem Anwender nie den Python-Fehlertext zeigen
            self._export_fehler("STEP", e, formen)
            return None
        finally:
            if formen:
                QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"STEP exportiert: {path} ({n} Bauteil(e))"
                                     + (" – Form facettiert (jede Dreiecksfläche eine Ebene, keine Regelgeometrie)" if formen else ""))
        return path

    def _export_modell_stl(self, path):
        """UB2 (N147): alle Bauteile (Form der Topologie, CAD-Bauteile mit ihrem Anzeigenetz) als eine STL-Datei im CAD-System."""
        import pyvista as pv
        from src.geometry.importer import teil_netz_im_modell
        try:
            netz = pv.merge([teil_netz_im_modell(p, self._grid_R()) for p in self.cad_parts]).extract_surface().triangulate()
            netz.save(path)
        except Exception as e:                                   # noqa: BLE001
            self._export_fehler("STL", e, [])
            return None
        self.statusBar().showMessage(f"STL exportiert: {path} ({len(self.cad_parts)} Bauteil(e), {int(netz.n_cells)} Dreiecke)")
        return path

    def _export_fehler(self, art, e, formen):
        """UB2 (N147): verständliche Meldung statt „'NoneType' object has no attribute …“; der Fehlertext steht nur unter „Details“."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Exportieren")
        if formen and isinstance(e, ValueError):
            box.setText(f"Die Form lässt sich nicht als {art}-Körper speichern, weil sie nicht überall geschlossen ist.")
            box.setInformativeText("Als STL-Datei (Dreiecksnetz) geht es immer – im Speicherdialog den Dateityp „STL Dateien“ wählen.")
        else:
            box.setText(f"Die {art}-Datei konnte nicht geschrieben werden.")
            box.setInformativeText("Bitte prüfen: Ist die Datei in einem anderen Programm geöffnet? Darf in den Ordner geschrieben "
                                   "werden? Dann noch einmal versuchen oder einen anderen Ordner wählen.")
        box.setDetailedText(str(e))
        box.exec()

    # ------------------------------------------------------------------ Modell austauschen
    def on_swap_model(self, file_path=None):
        """
        Neue STEP-Version ins bestehende Setup laden. Randbedingungen werden über einen Flächenabgleich auf B-Rep-
        Ebene übertragen; eindeutige Fälle automatisch, unklare (verschoben/geändert/gelöscht) im Prüfdialog.
        Material, Netz- und Solver-Einstellungen sowie der Projektordner bleiben erhalten.
        """
        if not self.cad_parts:
            QMessageBox.information(self, "Modell austauschen", "Es ist noch kein Modell geladen – bitte 'CAD Importieren'.")
            return
        if not file_path:
            start = os.path.dirname(self.cad_path) if self.cad_path else ""
            file_path, _ = QFileDialog.getOpenFileName(self, "Neue Modellversion wählen", start,
                                                       "STEP Dateien (*.step *.stp);;Alle Dateien (*.*)")
            if not file_path:
                return
        from src.geometry.face_matching import plan_bc_transfer, area_centroid
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.statusBar().showMessage(f"Lade {os.path.basename(file_path)} und gleiche Flächen ab...")
            QApplication.processEvents()
            new_parts = self._parts_drehen(load_step_parts(file_path))          # Modellsystem → Rahmen (F21)
            plans, new_faces = plan_bc_transfer(self.bcs, self.cad_parts, new_parts)
            kplans, kpseudo = self._kontakt_plaene(new_parts, new_faces, plans)         # KR1: Kontaktflächen mitführen
            plans = plans + kplans
        except Exception as e:
            import traceback
            traceback.print_exc()
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Modell austauschen", f"Neues Modell konnte nicht geladen werden:\n{e}")
            return
        QApplication.restoreOverrideCursor()

        def bc_name(i):
            bc = self.bcs[i] if i < len(self.bcs) else kpseudo[i - len(self.bcs)]
            return bc.get("display") or bc.get("subtype") or f"Randbedingung {i + 1}"

        decisions = {p.bc_index: list(p.new_indices) for p in plans if p.status == "auto"}
        auto_names = [bc_name(p.bc_index) for p in plans if p.status == "auto"]
        if any(p.status != "auto" for p in plans):
            from src.model_swap_dialog import ModelSwapDialog
            dlg = ModelSwapDialog(plans, new_faces, list(self.bcs) + kpseudo, self.cad_parts, new_parts, auto_names=auto_names,
                                  parent=self, style_sheet=self.styleSheet(),
                                  bg_white=getattr(self, "_bg_is_white", False))
            if dlg.exec() != QDialog.Accepted:
                self.statusBar().showMessage("Modell-Austausch abgebrochen – nichts geändert.")
                return
            decisions.update(dlg.decisions)
        self._apply_model_swap(file_path, new_parts, new_faces, plans, decisions, bc_name)

    def _kontakt_name(self, ci, seite):
        c = self.contacts[ci]
        namen = [p.get("name") or f"Bauteil {k + 1}" for k, p in enumerate(self.cad_parts)]
        a, b = c.get("part_a", 0), c.get("part_b", 0)
        na = namen[a] if a < len(namen) else str(a + 1)
        nb = namen[b] if b < len(namen) else str(b + 1)
        return f"Kontakt {ci + 1} ({na} ↔ {nb}), Fläche an {na if seite == 'a' else nb}"

    def _kontakt_seiten_alt(self, n_neu):
        """KR1: gewählte Kontaktflächen (Hashes faces_a/faces_b) als FaceInfo des alten Modells:
        [(Kontaktindex, Seite, Anzeigename, [FaceInfo])]. Ändert sich die Bauteilzahl, bleibt es bei der Neuerkennung."""
        from src.geometry.face_matching import face_info, model_diagonal
        out = []
        if n_neu != len(self.cad_parts) or not self.contacts:
            return out
        diag = model_diagonal(self.cad_parts)
        rng = np.random.default_rng(2)
        for ci, c in enumerate(self.contacts):
            for seite, key, teil in (("a", "faces_a", c.get("part_a", 0)), ("b", "faces_b", c.get("part_b", 0))):
                hs = c.get(key) or []
                if not hs or teil >= len(self.cad_parts):
                    continue
                d = self._flaechen_von_hash(teil)
                infos = [face_info(d[h], teil, -1, 1e-3 * diag, rng) for h in hs if h in d]
                if infos:
                    out.append((ci, seite, self._kontakt_name(ci, seite), infos))
        return out

    def _kontaktflaechen_uebernehmen(self, kplans, decisions, new_faces):
        """KR1: Kontaktflächen auf den neuen Flächen eintragen (Hashes). Rückgabe: Namen der Seiten ohne Zuordnung;
        sie bleiben leer und die Prüfliste sperrt das Rechnen (c["flaechen_fehlen"])."""
        fehlt = []
        for p in kplans:
            ci, seite = p.kontakt
            if ci >= len(self.contacts):
                continue
            c = self.contacts[ci]
            hs = [face_hash(new_faces[j].face) for j in decisions.get(p.bc_index, [])]
            c["faces_a" if seite == "a" else "faces_b"] = hs
            if not hs:
                c["flaechen_fehlen"] = sorted(set(c.get("flaechen_fehlen", [])) | {seite})
                fehlt.append(self._kontakt_name(ci, seite))
        return fehlt

    def _kontakt_plaene(self, new_parts, new_faces, plans, result=None):
        """KR1: Kontaktflächen wie Randbedingungen übertragen. Rückgabe (Pläne, Pseudo-Randbedingungen für den Dialog).
        result: Ergebnis von „Geometrie anpassen“ (Flächenhistorie), sonst Modell-Austausch (Flächenabgleich)."""
        from src.geometry.face_matching import kontakt_plaene_abgleich, model_diagonal
        seiten = self._kontakt_seiten_alt(len(new_parts))
        if not seiten:
            return [], []
        diag = max(model_diagonal(self.cad_parts), model_diagonal(new_parts))
        T = next((p.transform for p in plans if getattr(p, "transform", None) is not None), None)
        historie = None
        if result is not None and result.get("orig_faces") is not None:
            orig = result["orig_faces"]
            h2j = {}
            for j, f in enumerate(orig):
                h2j.setdefault((f.part_idx, face_hash(f.face)), j)
            historie = {}
            for k, (ci, seite, _name, olds) in enumerate(seiten):
                c = self.contacts[ci]
                teil = c.get("part_a", 0) if seite == "a" else c.get("part_b", 0)
                cur, lost = [], False
                for a in olds:
                    j = h2j.get((teil, face_hash(a.face)))
                    imgs = result["orig_map"].get(j, []) if j is not None else []
                    lost |= not imgs
                    cur.extend(x for x in imgs if x not in cur)
                if cur:
                    # KR2 (N4c): neu entstandene Nachbarflächen gehören zur Kontaktseite; ersetzen sie verlorene Flächen
                    # (Offset baut die Rundungen neu: kein Vorgänger), ist die Zuordnung wieder vollständig
                    neu_ = _neue_nachbarflaechen(new_faces, cur, result["orig_map"])
                    cur.extend(x for x in neu_ if x not in cur)
                    lost = lost and not neu_
                historie[k] = (cur, lost)
        kplans, kpseudo = kontakt_plaene_abgleich(seiten, new_faces, diag, T=T, start=len(self.bcs), historie=historie)
        if historie is None:
            # KR2 (N4c), Modell austauschen: Flächen, die es im alten Modell nicht gab (Kennung neu) und die an eine
            # zugeordnete Kontaktfläche grenzen, gehören zur Kontaktseite (P18 mit höherer Rastnase: verlängerte Schräge,
            # schmale Oberseite und höhere Vorderseite fehlten im Kontakt → Block dringt ein, Rechnung hängt bei 32 %)
            try:
                alt_h = {(t, h) for t in range(len(self.cad_parts)) for h in self._flaechen_von_hash(t)}
                bekannt = [j for j, f in enumerate(new_faces) if (f.part_idx, face_hash(f.face)) in alt_h]
                for p in kplans:
                    if p.new_indices:
                        p.new_indices = list(p.new_indices) + [
                            x for x in _neue_nachbarflaechen(new_faces, list(p.new_indices), {0: bekannt})
                            if x not in p.new_indices]
            except Exception:                            # noqa: BLE001 – Ergänzung, die Zuordnung bleibt gültig
                pass
        return kplans, kpseudo

    def _bewegung_auf_bc(self, T, tc, value, extra, art):
        """
        Gesamtbewegung T (Rahmen, alt → neu) auf Bezugspunkt, Vektorwert und Zusatzwerte einer Randbedingung anwenden.
        Alle Größen stehen im Modellsystem: Punkt und Richtung werden in den Rahmen gedreht, bewegt und zurückgedreht.
        """
        pt = lambda p: [float(x) for x in self._pt_modell(T.point(self._pt_rahmen(p)))]
        vec = lambda v: [float(x) for x in self._pt_modell(T.vector(self._pt_rahmen(v)))]
        if tc is not None:
            tc = pt(tc)
        # Vektorwert mitdrehen: alle „… Vektor …“-Arten (A2: Kennung statt Teilstring „Vektor“/„Drehmoment“)
        if art in _BEWEGUNG_VEKTOR and value is not None and np.size(value) == 3:
            value = vec(value)
        extra = dict(extra or {})
        for k in ("hinge_point", "remote_point", "load_point"):
            if extra.get(k) is not None:
                extra[k] = pt(extra[k])
        for k in ("hinge_axis", "remote_moment"):
            if extra.get(k) is not None:
                extra[k] = vec(extra[k])
        if extra.get("load_edge") is not None:
            extra["load_edge"] = [pt(q) for q in extra["load_edge"]]
        if extra.get("rp_achsen") is not None:              # LG1: Achsensystem des Fernpunkts dreht mit (Zeilen = Richtungen)
            extra["rp_achsen"] = [vec(q) for q in extra["rp_achsen"]]
        return tc, value, extra

    @geometrieschritt(lambda self, *a, **k: k.get("title", "Modell ausgetauscht"))     # U2: ein Schritt in „Rückgängig“
    def _apply_model_swap(self, file_path, new_parts, new_faces, plans, decisions, bc_name, voxelize=True,
                          title="Modell ausgetauscht"):
        import pyvista as pv
        from src.geometry.face_matching import area_centroid
        # 1) neue Randbedingungen vorbereiten (solange die alten noch existieren)
        specs, deleted, changed = [], [], []
        plan_of = {p.bc_index: p for p in plans}
        for i, bc in enumerate(self.bcs):
            p = plan_of.get(i)
            idx = decisions.get(i, []) if p is not None else []
            if not idx:
                deleted.append(bc_name(i))
                continue
            infos = [new_faces[j] for j in idx]
            tc = bc.get("torque_center")
            value = bc["value"]
            extra = {k: bc[k] for k in EXTRA_BC_KEYS if bc.get(k) is not None}
            art_b = _art_oder_none(bc.get("type"), bc.get("subtype"), bc.get("art"))
            T = getattr(p, "transform", None)
            if T is not None:                                      # Gesamtbewegung des Modells: Bezüge und Richtungen mit
                tc, value, extra = self._bewegung_auf_bc(T, tc, value, extra, art_b)
            elif tc is not None and art_b == Art.MOMENT:
                c_old, c_new = area_centroid(p.old_faces), area_centroid(infos)
                if c_old is not None and c_new is not None:
                    tc = [float(v) for v in np.asarray(tc, dtype=float) + (c_new - c_old)]   # Bezugspunkt wandert mit
            if p.status != "auto":
                changed.append(bc_name(i))
            entries = []
            for f in infos:
                mesh = pv.PolyData(f.tri_points, np.hstack([np.full((len(f.tri_faces), 1), 3), f.tri_faces]).ravel())
                entries.append({"face": f.face, "mesh": mesh, "hash": face_hash(f.face), "part_idx": f.part_idx})
            disp = bc.get("display")
            if T is not None and value is not bc["value"]:
                disp = None                                        # Anzeigetext aus dem gedrehten Wert neu bilden
            specs.append({"type": bc["type"], "subtype": bc["subtype"], "value": value,
                          "display": disp, "torque_center": tc, "faces": entries, "extra": extra})
        # 2) Einstellungen sichern, Modell tauschen, Einstellungen zurück
        keep = {"material": dict(self.material), "pitch": self.pitch, "project_file": self.project_file,
                "contacts": [dict(c) for c in self.contacts], "part_materials": dict(self.part_materials),
                "part_colors": dict(self.part_colors),
                "n_parts": len(self.cad_parts),
                "preset": self.res_preset_combo.currentIndex(), "res": self.res_spinbox.value(),
                "cut": self.cut_cell_checkbox.isChecked(), "grav": self.gravity_checkbox.isChecked(),
                "gv": (self.grav_x.text(), self.grav_y.text(), self.grav_z.text())}
        n_auto = sum(1 for p in plans if p.status == "auto" and decisions.get(p.bc_index) and p.kontakt is None)
        kplans = [p for p in plans if getattr(p, "kontakt", None) is not None]
        gf_keep = dict(self.grid_frame)                          # Rahmen R bleibt beim Tausch (F21)
        self.on_new_project()
        self.project_file = keep["project_file"]
        self.grid_frame = gf_keep
        self.on_import_cad(file_path, parts=new_parts)
        if not self.cad_parts:
            QMessageBox.critical(self, "Modell austauschen", "Das neue Modell konnte nicht angezeigt werden.")
            return
        self.material = keep["material"]
        self.pitch = keep["pitch"]
        # Bauteile über die Reihenfolge im STEP zuordnen; gleiche Anzahl → Kontakte/Werkstoffe übernehmen,
        # sonst gelten die für das neue Modell erkannten Kontakte
        n_new = len(self.cad_parts)
        self.part_materials = {k: v for k, v in keep["part_materials"].items() if k < n_new}
        self._lf_werkstoffe_bereinigen()                      # MS2: Werkstoff je Lastfall nur für vorhandene Bauteile
        self.part_colors = {k: v for k, v in keep["part_colors"].items() if k < n_new}
        self._apply_part_colors()
        if keep["n_parts"] == n_new and keep["contacts"]:
            self.contacts = keep["contacts"]
            kontakt_fehlt = self._kontaktflaechen_uebernehmen(kplans, decisions, new_faces)       # KR1
            self._refresh_contact_items()
        else:
            kontakt_fehlt = []
        self.res_preset_combo.setCurrentIndex(keep["preset"])
        self.res_spinbox.setValue(keep["res"])
        self.cut_cell_checkbox.setChecked(keep["cut"])
        self.grav_x.setText(keep["gv"][0]); self.grav_y.setText(keep["gv"][1]); self.grav_z.setText(keep["gv"][2])
        self.gravity_checkbox.setChecked(keep["grav"])
        # 3) Randbedingungen auf den neuen Flächen anlegen
        for s in specs:
            self._apply_bc_to_selection(s["type"], s["subtype"], s["value"],
                                        s["display"] or bc_display_text(s["type"], s["subtype"], s["value"]),
                                        override_faces=s["faces"], torque_center=s["torque_center"], extra=s.get("extra"))
        if self.tabs.currentIndex() != 0:
            self.tabs.setCurrentIndex(0)    # Ergebnisse sind verworfen -> zurück ins Setup
        self.plotter.render()
        if voxelize and self.pitch:
            self.on_voxelize()
        else:
            self.pitch = None               # kein Voxelnetz mehr vorhanden
        bew = next((p.transform for p in plans if getattr(p, "transform", None) is not None), None)
        msg = ((f"{bew.text()} erkannt (Randbedingungen mitgeführt). " if bew is not None else "")
               + f"{title}: {n_auto} Randbedingung(en) automatisch übertragen"
               + (f", {len(changed)} angepasst" if changed else "")
               + (f", {len(deleted)} gelöscht ({', '.join(deleted)})" if deleted else "")
               + (f"; {len(kplans) - len(kontakt_fehlt)} von {len(kplans)} Kontaktflächen übertragen" if kplans else "")
               + (f", nicht zuordenbar: {', '.join(kontakt_fehlt)} – bitte neu wählen" if kontakt_fehlt else "")
               + (". Bitte neu rechnen." if voxelize else ". Bitte 'Voxelnetz generieren' und neu rechnen."))
        self.statusBar().showMessage(msg)
        if deleted or changed or kontakt_fehlt:
            QMessageBox.information(self, title, msg)

    def on_edit_geometry(self, abziehen=None):
        """
        Fenster "Geometrie anpassen". Nach "Übernehmen" wird das geänderte Modell wie beim Modell-Austausch
        übernommen (Randbedingungen über die Flächenhistorie, unklare Fälle im Prüfdialog). Voxelnetz und Ergebnisse
        werden verworfen; neu vernetzen und lösen startet der Anwender selbst.
        """
        if not self.cad_parts:
            QMessageBox.information(self, "Geometrie anpassen", "Es ist noch kein Modell geladen – bitte 'CAD Importieren'.")
            return
        if self.computed_results is not None:
            r = QMessageBox.question(self, "Geometrie anpassen",
                                     "Beim Übernehmen einer Geometrieänderung werden Voxelnetz und Ergebnisse "
                                     "verworfen (vorher ggf. als Variante speichern).\n\nFortfahren?")
            if r != QMessageBox.Yes:
                return
        from src.geometry_edit_dialog import GeometryEditDialog
        dlg = GeometryEditDialog(self.cad_parts, self.bcs, parent=self, style_sheet=self.styleSheet(),
                                 bg_white=getattr(self, "_bg_is_white", False), R=self._grid_R(), abziehen=abziehen)
        if dlg.exec() != QDialog.Accepted or dlg.result is None:
            self.statusBar().showMessage("Geometrie anpassen abgebrochen – nichts geändert.")
            return
        self._apply_geometry_edit(dlg.result)

    def _apply_geometry_edit(self, result):
        """Ergebnis des Fensters "Geometrie anpassen" übernehmen (siehe on_edit_geometry)."""
        import tempfile
        import datetime
        from build123d import Compound, export_step
        from scipy.spatial import cKDTree
        from src.geometry.face_matching import BCTransfer, match_face, model_diagonal

        new_parts, new_faces = result["parts"], result["faces"]
        # Randbedingungen: Flächenhistorie; verlorene Flächen -> Vorschlag aus dem Flächenabgleich, Prüfdialog
        diag = model_diagonal(new_parts)
        plans = []
        for i, (old_faces, cur, lost) in enumerate(result["bcs"]):
            if not old_faces:
                continue
            idx, reasons = list(cur), []
            if lost:
                for a in old_faces:
                    m = match_face(a, new_faces, {"A": cKDTree(a.samples)}, diag, 0.15 * diag)
                    idx += [j for j in m.new_indices if j not in idx]
                    reasons.append(m.reason)
                status = "suggest" if idx else "delete"
                reasons.insert(0, "Fläche durch die Geometrieänderung entfernt")
            else:
                status = "auto"
            plans.append(BCTransfer(bc_index=i, status=status, old_faces=old_faces, new_indices=idx, reasons=reasons))
        kplans, kpseudo = self._kontakt_plaene(new_parts, new_faces, plans, result=result)      # KR1
        plans = plans + kplans

        def bc_name(i):
            bc = self.bcs[i] if i < len(self.bcs) else kpseudo[i - len(self.bcs)]
            return bc.get("display") or bc.get("subtype") or f"Randbedingung {i + 1}"

        decisions = {p.bc_index: list(p.new_indices) for p in plans if p.status == "auto"}
        if any(p.status != "auto" for p in plans):
            from src.model_swap_dialog import ModelSwapDialog
            auto_names = [bc_name(p.bc_index) for p in plans if p.status == "auto"]
            dlg = ModelSwapDialog(plans, new_faces, list(self.bcs) + kpseudo, self.cad_parts, new_parts,
                                  auto_names=auto_names, parent=self, style_sheet=self.styleSheet(),
                                  bg_white=getattr(self, "_bg_is_white", False),
                                  title="Geometrie anpassen – Randbedingungen prüfen",
                                  finish_text="Fertig – Geometrie übernehmen")
            if dlg.exec() != QDialog.Accepted:
                self.statusBar().showMessage("Geometrie anpassen abgebrochen – nichts geändert.")
                return
            decisions.update(dlg.decisions)
        # geändertes Modell als STEP ablegen (beim Projekt-Speichern wird es in den Projektordner kopiert)
        out_dir = os.path.join(tempfile.gettempdir(), "fem_geometrie_anpassung")
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(self.cad_path or "modell"))[0]
        file_path = os.path.join(out_dir, f"{stem}_angepasst_{datetime.datetime.now():%Y%m%d_%H%M%S}.stp")
        try:
            R_ = self._grid_R()
            # Körper liegen im Rahmen; das STEP gehört ins CAD-System (Rᵀ), beim Laden wird wieder mit R gedreht (F21)
            shapes = [GF.drehe_shape(p["shape"], R_.T) for p in new_parts]
            export_step(shapes[0] if len(shapes) == 1 else Compound(children=shapes), file_path)
        except Exception as e:
            QMessageBox.critical(self, "Geometrie anpassen", f"Das geänderte Modell konnte nicht gespeichert werden:\n{e}")
            return
        self._apply_model_swap(file_path, new_parts, new_faces, plans, decisions, bc_name, voxelize=False,
                               title="Geometrie angepasst")

    # ------------------------------------------------------------------ Gitterausrichtung (F21, Doku 20)
    GRID_FRAME_DEFAULT_MODE = "auto"       # ab P3E-2: Standard bei neuem Import (Schwelle 1 %, achsparallele Modelle: R = I)

    def _default_grid_frame(self):
        """Neuer Import: Modus laut Voreinstellung, R wird beim Import bestimmt (None)."""
        return {"mode": self.GRID_FRAME_DEFAULT_MODE, "R": None, "face": None, "info": None}

    def _grid_R(self):
        R = (getattr(self, "grid_frame", None) or {}).get("R")
        return np.eye(3) if R is None else np.asarray(R, dtype=float)

    # Grenzen zum Nutzer (P3E-2): Werte der Randbedingungen stehen im Modellsystem und werden erst beim Lösen in den
    # Rahmen gedreht; Ergebnisse stehen direkt nach dem Lösen im Modellsystem (GF.ergebnis_ins_modell).
    def _bcs_im_rahmen(self, bcs, streng=True):
        """Randbedingungen (Werte im Modellsystem) → Kopien im Rahmen. streng=False (Anzeige, Hinweise): eine Last, die
        sich nicht umrechnen lässt, bleibt unverändert, statt den Aufruf scheitern zu lassen."""
        R = self._grid_R()
        if streng or GF.ist_einheit(R):
            return GF.bcs_in_rahmen(bcs, R)
        out = []
        for b in bcs:
            try:
                out.append(GF.bc_in_rahmen(b, R))
            except ValueError:
                out.append(b)
        return out

    def _pt_modell(self, p):
        """Punkt/Vektor aus dem Rahmen (Geometrie, Picks, Netz) ins Modellsystem – für angezeigte Koordinaten."""
        return GF.vek_ins_modell(np.asarray(p, dtype=float), self._grid_R())

    def _pt_rahmen(self, p):
        """Punkt/Vektor vom Nutzer (Modellsystem) in den Rahmen – für Abfragen an Netz und Geometrie."""
        return GF.vek_in_rahmen(np.asarray(p, dtype=float), self._grid_R())

    def _disp_frame(self):
        """Knotenverschiebung im Rahmen (für die verformte Anzeige; computed_displacements steht im Modellsystem)."""
        res = getattr(self, "computed_results", None) or {}
        return res.get("displacements_frame", getattr(self, "computed_displacements", None))

    def _results_to_model(self):
        """Alle vorliegenden Ergebnisse (auch Lastfälle) einmal ins Modellsystem drehen (idempotent)."""
        R = self._grid_R()
        for r in [getattr(self, "computed_results", None)] + list((getattr(self, "load_case_results", None) or {}).values()):
            if isinstance(r, dict):
                GF.ergebnis_ins_modell(r, R)
        if isinstance(getattr(self, "computed_results", None), dict):
            self.computed_displacements = self.computed_results["displacements"]

    def _grid_frame_parts(self, parts):
        """Frisch gelesene Bauteile (Modellsystem) in den Rahmen R drehen. Bestimmt R im Modus "automatisch", wenn es
        noch nicht feststeht; sonst gilt das gespeicherte R. Bauteilnetze entstehen aus dem gedrehten Körper."""
        from src.geometry.importer import part_from_solid
        gf = self.grid_frame
        shapes = [p["shape"] for p in parts]
        if gf.get("R") is None:
            if gf.get("mode") == "auto":
                gf["R"], _ = GF.beste_ausrichtung(shapes)
            else:
                gf["R"] = np.eye(3)
                gf["mode"] = "aus" if gf.get("mode") != "face" else "face"
        R = np.asarray(gf["R"], dtype=float)
        if not np.allclose(R, np.eye(3), atol=1e-14):
            parts = [part_from_solid(p["name"], GF.drehe_shape(p["shape"], R)) for p in parts]
        return parts

    def _parts_drehen(self, parts):
        """Frisch gelesene Bauteile (Modellsystem) mit dem vorhandenen R in den Rahmen drehen (Modelltausch)."""
        R = self._grid_R()
        if GF.ist_einheit(R):
            return parts
        from src.geometry.importer import part_from_solid
        return [part_from_solid(p["name"], GF.drehe_shape(p["shape"], R)) for p in parts]

    def _grid_frame_info(self):
        """Kennzahlen des aktuellen Rahmens (Winkel, gitterparallele Fläche vorher → nachher) für Baum und Hinweise."""
        gf = self.grid_frame
        try:
            gf["info"] = GF.info_im_rahmen([p["shape"] for p in self.cad_parts], self._grid_R())
        except Exception:   # noqa: BLE001 – nur Anzeige
            gf["info"] = None
        return gf["info"]

    def _install_axes_widget(self):
        """Achsenkreuz unten links: bei R = I das Kamera-Widget (anklickbar, Weltachsen), sonst ein Achsenkreuz der
        MODELL-Achsen (im Rahmen R·e_k), damit das Bild zum CAD passt."""
        pl = self.plotter
        old = getattr(self, "_axes_actor", None)
        try:
            pl.hide_axes()
        except Exception:   # noqa: BLE001
            pass
        for w in list(getattr(pl.widgets, "camera_widgets", [])):
            try:
                w.EnabledOff()
                pl.widgets.camera_widgets.remove(w)
            except Exception:   # noqa: BLE001
                pass
        self._axes_actor = None
        R = getattr(self, "_cam_R", np.eye(3))
        if np.allclose(R, np.eye(3), atol=1e-12):
            pl.add_camera_orientation_widget()
            return
        actor = pl.add_axes(interactive=False, xlabel="x", ylabel="y", zlabel="z")
        tr = vtk.vtkTransform()
        m = vtk.vtkMatrix4x4()
        for i in range(3):
            for j in range(3):
                m.SetElement(i, j, float(R[i, j]))
        tr.SetMatrix(m)                       # Modellachse e_k erscheint im Rahmen als R·e_k
        actor.SetUserTransform(tr)
        self._axes_actor = actor

    def _set_camera_frame(self, R_new):
        """Kamera (und gespeicherte Ansichten) vom bisherigen Rahmen in R_new drehen, sodass das Modell gleich
        aussieht: Q = R_neu·R_altᵀ auf Position, Blickpunkt und Oben-Richtung (Drehung um den Ursprung)."""
        R_new = np.asarray(R_new, dtype=float)
        Q = R_new @ self._cam_R.T
        if np.allclose(Q, np.eye(3), atol=1e-12):
            return
        cam = self.plotter.renderer.GetActiveCamera()
        cam.SetPosition(*(Q @ np.array(cam.GetPosition())))
        cam.SetFocalPoint(*(Q @ np.array(cam.GetFocalPoint())))
        cam.SetViewUp(*(Q @ np.array(cam.GetViewUp())))
        for v in self.saved_views:
            for k in ("position", "focal_point", "view_up"):
                v[k] = [float(x) for x in Q @ np.array(v[k])]
        self._cam_R = R_new.copy()
        self._install_axes_widget()
        self.plotter.renderer.ResetCameraClippingRange()

    @property
    def parallel_ansicht(self):
        """True = Parallelansicht (Kamera ohne Perspektive), False = Perspektive."""
        try:
            return bool(self.plotter.renderer.GetActiveCamera().GetParallelProjection())
        except Exception:                                    # noqa: BLE001
            return False

    def set_parallel_ansicht(self, an, status=True):
        """Perspektive ↔ Parallelansicht (UI2, Anwenderwunsch). Der Bildausschnitt bleibt gleich groß: Parallelskala =
        Abstand · tan(halber Öffnungswinkel) bzw. umgekehrt der Abstand aus der Parallelskala. Zoomen und Anklicken
        (`kamera_zoom_zur_maus`, `punkt_unter_maus`) kennen beide Arten."""
        import math
        cam = self.plotter.renderer.GetActiveCamera()
        an = bool(an)
        if bool(cam.GetParallelProjection()) != an:
            h = math.tan(math.radians(cam.GetViewAngle()) / 2.0) or 1.0
            c = np.array(cam.GetPosition(), float)
            f = np.array(cam.GetFocalPoint(), float)
            dist = float(np.linalg.norm(f - c)) or 1.0
            if an:
                cam.SetParallelScale(dist * h)
                cam.SetParallelProjection(True)
            else:
                dist = float(cam.GetParallelScale()) / h
                d = (f - c) / (np.linalg.norm(f - c) or 1.0)
                cam.SetPosition(*(f - d * dist))
                cam.SetParallelProjection(False)
            self.plotter.renderer.ResetCameraClippingRange()
            self.plotter.render()
        btn = getattr(self, "parallel_btn", None)
        if btn is not None and btn.isChecked() != an:
            btn.blockSignals(True)
            btn.setChecked(an)
            btn.blockSignals(False)
        if status:
            self.statusBar().showMessage("Parallelansicht" if an else "Perspektive")
        if hasattr(self, "_mark_modified") and getattr(self, "_projekt_wird_geladen", False) is False and status:
            try:
                self._mark_modified("Ansicht: " + ("Parallelansicht" if an else "Perspektive"))
            except Exception:                                # noqa: BLE001
                pass

    def standardansicht(self, richtung=(1.0, 1.0, 1.0), oben=(0.0, 0.0, 1.0)):
        """Kamera in Blickrichtung `richtung` (Modellsystem; Rahmen: R·v) mit Oben-Richtung `oben` setzen."""
        R = self._grid_R()
        d, u = R @ np.asarray(richtung, float), R @ np.asarray(oben, float)
        self.plotter.view_vector(tuple(-d), viewup=tuple(u))   # Blick FROM +d zum Ursprung
        self.plotter.reset_camera()

    def _grid_frame_item_text(self):
        gf = self.grid_frame
        return GF.modus_text(gf, gf.get("info"))

    def _update_grid_frame_item(self):
        """Modellbaum-Eintrag "Gitter: wie CAD | automatisch (…) | an Fläche (…)" anlegen bzw. aktualisieren."""
        for r in range(self.setup_model.rowCount()):
            it = self.setup_model.item(r, 0)
            if it is not None and it.data() == "gridframe":
                it.setText(self._grid_frame_item_text())
                return
        if not self.cad_parts:
            return
        it = QStandardItem(self._grid_frame_item_text())
        it.setData("gridframe")
        it.setToolTip("Lage des Rechengitters zum CAD-Modell (Rechtsklick: Automatisch / An Fläche / Wie CAD)")
        self.setup_model.appendRow(it)

    def _show_grid_frame_properties(self):
        lbl = QLabel(self._grid_frame_item_text() +
                     "\n\nDas Rechengitter wird so gedreht, dass die Hauptflächen des Modells parallel zum Gitter "
                     "liegen (weniger Treppenstufen an schrägen ebenen Flächen). Angezeigt und eingegeben wird "
                     "weiter im CAD-System.")
        lbl.setWordWrap(True)
        self.prop_layout.addRow(lbl)
        b = QPushButton("Fenster mit allen Arten …")                      # UI3: Bedienfenster
        b.clicked.connect(lambda *_: self.gitter_fenster_oeffnen())
        self.prop_layout.addRow(b)
        for text, fn in (("Automatisch ausrichten", self.on_grid_frame_auto),
                         ("An gewählter ebener Fläche ausrichten", self.on_grid_frame_face),
                         ("Wie CAD (nicht ausrichten)", self.on_grid_frame_off)):
            b = QPushButton(text)
            b.clicked.connect(lambda *_, f=fn: f())
            self.prop_layout.addRow(b)

    def on_grid_frame_auto(self):
        if not self.cad_parts:
            self.statusBar().showMessage("Gitter ausrichten: Zuerst ein Modell laden.")   # OP3 (U137): nicht mehr stumm
            return
        # R aus den Körpern im Modellsystem bestimmen: Rahmen zurückdrehen (Rᵀ), dann beste Ausrichtung suchen
        shapes = [GF.drehe_shape(p["shape"], self._grid_R().T) for p in self.cad_parts]
        R, info = GF.beste_ausrichtung(shapes)
        if not info["wechsel"]:
            self._set_grid_frame("aus", np.eye(3))
            self.statusBar().showMessage("Gitter: Modell ist bereits gitterparallel – keine Ausrichtung nötig (wie CAD).")
            return
        self._set_grid_frame("auto", R)

    def on_grid_frame_face(self):
        sel = [f for f in self.selected_faces if "PLANE" in str(f["face"].geom_type).upper()]
        if not self.cad_parts or len(sel) != 1:
            QMessageBox.information(self, "Gitter an Fläche ausrichten",
                                    "Bitte genau eine ebene Fläche im Modell auswählen (Rechtsklick auf die Fläche).")
            return
        Rt = self._grid_R().T
        shapes = [GF.drehe_shape(p["shape"], Rt) for p in self.cad_parts]
        face = GF.drehe_shape(sel[0]["face"], Rt)       # Fläche zurück ins Modellsystem
        R, _ = GF.an_flaeche_ausrichten(face, shapes)
        self._set_grid_frame("face", R, face=face_hash(face))

    def on_grid_frame_off(self):
        if self.cad_parts:
            self._set_grid_frame("aus", np.eye(3))

    @geometrieschritt("Gitterausrichtung geändert")                  # U2: ein Schritt in „Rückgängig“
    def _set_grid_frame(self, mode, R_new, face=None, ask=True):
        """Rahmen wechseln: Körper und Bauteilnetze neu im Rahmen, Randbedingungen über die umgerechneten Hash-
        Mittelpunkte (R_neu·R_altᵀ·c) wiederfinden, Voxelnetz neu, Ergebnis verworfen (wie Modelltausch)."""
        from src.geometry.importer import part_from_solid
        gf_old = self.grid_frame
        R_old = self._grid_R()
        R_new = np.asarray(R_new, dtype=float)
        Q = R_new @ R_old.T
        if not self.cad_parts:
            self.grid_frame = {"mode": mode, "R": R_new, "face": face, "info": None}
            return True
        if mode == gf_old.get("mode") and np.allclose(Q, np.eye(3), atol=1e-12):
            return True
        if ask and self.computed_results is not None:
            if QMessageBox.question(self, "Gitter ausrichten",
                                    "Beim Ändern der Gitterausrichtung werden Voxelnetz und Ergebnisse verworfen "
                                    "(vorher ggf. als Variante speichern).\n\nFortfahren?") != QMessageBox.Yes:
                return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            new_parts = [part_from_solid(p["name"], GF.drehe_shape(p["shape"], Q)) for p in self.cad_parts]
        finally:
            QApplication.restoreOverrideCursor()
        # Flächen der neuen Körper (Hash-Mittelpunkte) für die Zuordnung
        face_list = []
        for part_idx, p in enumerate(new_parts):
            for f in p["shape"].faces():
                face_list.append((parse_face_hash(face_hash(f)), f, part_idx))

        tol_a, tol_k = flaechen_toleranzen(self._modell_diagonale())

        def find_new(h, nur_teil=None):
            t = parse_face_hash(h)
            if t is None:
                return None
            target = np.array([t[1][0], *(Q @ t[1][1:4])])
            best, best_d = None, 1.0
            for parsed, f, part_idx in face_list:
                if parsed is None or parsed[0] != t[0] or (nur_teil is not None and part_idx != nur_teil):
                    continue
                d = flaechen_abstand(parsed[1], target, tol_a, tol_k)        # N15: relativ zur Modellgröße
                if d <= best_d:
                    best, best_d = (f, part_idx), d
            return best

        specs, missing = [], []
        for bc in self.bcs:
            hashes = bc.get("hashes") or [f.get("hash") if isinstance(f, dict) else face_hash(f) for f in bc.get("faces", [])]
            entries = []
            fe_ = [e for e in (bc.get("face_entries") or []) if isinstance(e, dict)]
            teile_ = [e.get("part_idx") for e in fe_] if len(fe_) == len(hashes) else [None] * len(hashes)
            for h, teil_ in zip(hashes, teile_):
                # XE1: deckungsgleiche Flächen zweier Bauteile – beim Bauteil der Randbedingung bleiben
                found = (find_new(h, teil_) if teil_ is not None else None) or find_new(h)
                if found is not None:
                    f, part_idx = found
                    entries.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": part_idx})
            if len(entries) < len(hashes):
                missing.append(f"{bc.get('display') or bc.get('subtype')} ({len(hashes) - len(entries)} von {len(hashes)} Flächen)")
            if not entries:
                continue
            # Werte der Randbedingungen stehen im Modellsystem (F21, P3E-2): bei Rahmenwechsel unverändert übernehmen
            val = bc["value"]
            extra = {k: bc[k] for k in EXTRA_BC_KEYS if bc.get(k) is not None}
            extra["active"] = bool(bc.get("active", True))
            tc = bc.get("torque_center")
            display = bc.get("display")
            specs.append({"type": bc["type"], "subtype": bc["subtype"], "value": val, "display": display,
                          "torque_center": tc, "faces": entries, "extra": extra})
        # KR2/LS2 (KR1-Rest): gewählte Kontaktflächen wandern mit dem Gitter wie die Randbedingungen (Hash-Mittelpunkte
        # umgerechnet); nicht zuordenbare Seiten bleiben leer, die Prüfliste sperrt dann das Rechnen (flaechen_fehlen)
        kontakte_neu = []
        for ci_, c_ in enumerate(self.contacts):
            c2_ = dict(c_)
            for key_, teil_key_, seite_ in (("faces_a", "part_a", "a"), ("faces_b", "part_b", "b")):
                hs_ = c_.get(key_) or []
                if not hs_:
                    continue
                neu_hs_ = []
                for h_ in hs_:
                    gef_ = find_new(h_, c_.get(teil_key_, 0))
                    if gef_ is not None and face_hash(gef_[0]) not in neu_hs_:
                        neu_hs_.append(face_hash(gef_[0]))
                c2_[key_] = neu_hs_
                if len(neu_hs_) < len(hs_) and not neu_hs_:
                    c2_["flaechen_fehlen"] = sorted(set(c2_.get("flaechen_fehlen", [])) | {seite_})
                    missing.append(self._kontakt_name(ci_, seite_) + " (Kontaktfläche)")
            kontakte_neu.append(c2_)
        if missing and ask:
            if QMessageBox.question(self, "Gitter ausrichten",
                                    "Folgende Randbedingungen lassen sich im neuen Gitter nicht vollständig "
                                    "wiederfinden und werden angepasst bzw. gelöscht:\n\n" + "\n".join(missing) +
                                    "\n\nFortfahren?") != QMessageBox.Yes:
                return False
        keep = {"material": dict(self.material), "pitch": self.pitch, "project_file": self.project_file,
                "contacts": kontakte_neu, "part_materials": dict(self.part_materials),
                "part_colors": dict(self.part_colors),
                "n_parts": len(self.cad_parts), "cad_path": self.cad_path, "cad_dateien": list(self.cad_dateien),
                "preset": self.res_preset_combo.currentIndex(), "res": self.res_spinbox.value(),
                "cut": self.cut_cell_checkbox.isChecked(), "grav": self.gravity_checkbox.isChecked(),
                "gv": (self.grav_x.text(), self.grav_y.text(), self.grav_z.text()),
                "views": [dict(v) for v in self.saved_views], "lc_names": getattr(self, "load_case_names", None),
                "gravity_lc": getattr(self, "gravity_load_cases", None),
                "gravity_st": getattr(self, "gravity_schritte", None), "target": getattr(self, "voxel_count_target", None)}
        self.on_new_project()
        self.project_file = keep["project_file"]
        self.saved_views = keep["views"]
        self.grid_frame = {"mode": mode, "R": R_new, "face": face, "info": None}
        self.on_import_cad(keep["cad_path"], parts=new_parts)       # Bauteile liegen schon im Rahmen
        if not self.cad_parts:
            return False
        self.cad_dateien = keep["cad_dateien"]                      # Baugruppe aus mehreren Dateien bleibt eine
        self.material = keep["material"]
        self.pitch = keep["pitch"]
        self.part_materials = {k: v for k, v in keep["part_materials"].items() if k < len(self.cad_parts)}
        self._lf_werkstoffe_bereinigen()                      # MS2
        self.part_colors = {k: v for k, v in keep["part_colors"].items() if k < len(self.cad_parts)}
        self._apply_part_colors()
        if keep["n_parts"] == len(self.cad_parts) and keep["contacts"]:
            self.contacts = keep["contacts"]
            self._refresh_contact_items()
        self.res_preset_combo.setCurrentIndex(keep["preset"])
        self.res_spinbox.setValue(keep["res"])
        self.cut_cell_checkbox.setChecked(keep["cut"])
        self.grav_x.setText(keep["gv"][0]); self.grav_y.setText(keep["gv"][1]); self.grav_z.setText(keep["gv"][2])
        self.gravity_checkbox.setChecked(keep["grav"])           # Schwerkraft: Modellsystem, unverändert
        self.load_case_names = keep["lc_names"]
        self.gravity_load_cases = keep["gravity_lc"] if keep["gravity_lc"] else None
        self.gravity_schritte = keep["gravity_st"] if keep["gravity_st"] else None
        for s in specs:
            self._apply_bc_to_selection(s["type"], s["subtype"], s["value"],
                                        s["display"] or bc_display_text(s["type"], s["subtype"], s["value"]),
                                        override_faces=s["faces"], torque_center=s["torque_center"], extra=s.get("extra"))
        if self.tabs.currentIndex() != 0:
            self.tabs.setCurrentIndex(0)
        self.plotter.render()
        if self.pitch:
            self.on_voxelize()
        self._mark_modified()
        self.statusBar().showMessage(f"{self._grid_frame_item_text()} – Voxelnetz neu, bitte neu rechnen.")
        return True

    def _stl_zu_step(self, path):
        """STL/OBJ → STEP mit erkannten Flächen (stl_import.stl_to_step) mit Fortschritt und Abbruch. Große Netze
        (Messhalterung ~360 000 Dreiecke) brauchen Minuten. Rückgabe: (STEP-Pfad, Bericht) oder (None, None).
        Mit stl_vorschau (Standard in der GUI, ab v4.2.20) zuerst der Vorschau-Dialog (stl_import_dialog): Flächen ansehen,
        einstellen, zusammenfügen; ohne (Standard offscreen, Tests) direkt wie ab v4.2.19."""
        from src import protokoll
        if getattr(self, "stl_vorschau", QApplication.platformName() != "offscreen"):
            from src.stl_import_dialog import importiere_mit_vorschau
            with protokoll.aktion(f"Netz-Import {os.path.basename(path)} mit Vorschaufenster", 3600, 3600):
                step, bericht = importiere_mit_vorschau(path, self)
            protokoll.info(f"Netz-Import {os.path.basename(path)}: " + ("abgebrochen" if step is None else f"als STEP gespeichert ({os.path.basename(step)})"))
            if step is None:
                self.statusBar().showMessage("Netz-Import abgebrochen.")
            return step, bericht
        from PySide6.QtWidgets import QProgressDialog
        from src.geometry.stl_import import stl_to_step, ImportAbbruch
        dlg = QProgressDialog(f"{os.path.basename(path)}: Flächen erkennen …", "Abbrechen", 0, 1000, self)
        dlg.setWindowTitle("Netz importieren")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setValue(0)

        def fortschritt(anteil, text):
            dlg.setLabelText(f"{os.path.basename(path)}: {text}")
            dlg.setValue(int(1000 * anteil))
            QApplication.processEvents()
            return not dlg.wasCanceled()
        try:
            with protokoll.aktion(f"Netz-Import {os.path.basename(path)} ohne Vorschaufenster", 3600, 3600):
                step, bericht = stl_to_step(path, fortschritt=fortschritt)
        except ImportAbbruch:
            dlg.close()
            self.statusBar().showMessage("Netz-Import abgebrochen.")
            return None, None
        except Exception as e:                               # noqa: BLE001 – offenes Netz, Lesefehler …
            dlg.close()
            QMessageBox.critical(self, "Netz importieren", f"{os.path.basename(path)} konnte nicht importiert werden:\n{e}")
            return None, None
        dlg.close()
        return step, bericht

    @staticmethod
    def _stl_bauteil_zusatz(bericht, i, n_teile):
        """Kennzeichnung im Modellbaum: „aus STL, n Flächen erkannt, m Restflächen“ (je Körper, wenn Körper- und
        Bauteilzahl übereinstimmen, sonst für die ganze Datei); facettiert übernommene Körper werden so genannt."""
        if not bericht:
            return ""
        ks = bericht.get("koerper") or []
        b = ks[i] if len(ks) == n_teile else None
        if b is None:
            erkannt = max(sum(k.get("gebiete", 0) - k.get("restflaechen", 0) for k in ks), 0) if ks else bericht.get("flaechen", 0)
            rest, fac = bericht.get("restflaechen", 0), bericht.get("facettiert", 0) == len(ks) and bool(ks)
        else:
            erkannt, rest, fac = max(b.get("gebiete", 0) - b.get("restflaechen", 0), 0), b.get("restflaechen", 0), b.get("facettiert")
        if fac:
            return "aus STL, facettiert übernommen – keine Flächen erkannt"
        return f"aus STL, {erkannt} Flächen erkannt, {rest} Restflächen"

    def _stl_bericht_zeigen(self, bericht):
        """Bericht nach dem Netz-Import: Flächen je Typ, Restflächen, Zeit, Hinweis auf Geometrie anpassen."""
        from src.geometry.stl_import import bericht_text
        text = bericht_text(bericht)
        self.statusBar().showMessage(text.splitlines()[0])
        if bericht.get("facettiert"):
            QMessageBox.warning(self, "Netz importiert", text)
        else:
            QMessageBox.information(self, "Netz importiert", text)

    def on_import_cad(self, file_path=None, parts=None):
        """parts: bereits geladene Bauteile (Modell-Austausch) – sonst wird file_path gelesen."""
        if not file_path or not isinstance(file_path, str):
            file_path, _ = QFileDialog.getOpenFileName(
            self,
            "CAD-Modell importieren",
            "",
            "CAD/Netz (*.step *.stp *.stl *.obj);;STEP Dateien (*.step *.stp);;Netz (*.stl *.obj);;Alle Dateien (*.*)"
        )
        stl_bericht = None
        if file_path and parts is None and os.path.splitext(file_path)[1].lower() in (".stl", ".obj"):
            # Netz (ab v4.2.19, PX3): Flächen erkennen, als STEP neben die Netzdatei schreiben, dann die STEP-Datei laden
            file_path, stl_bericht = self._stl_zu_step(file_path)
        if file_path:
            self.cad_path = file_path
            self.statusBar().showMessage(f"Lade {os.path.basename(file_path)}...")
            QApplication.processEvents() # UI kurz updaten
            
            try:
                if parts is None:
                    parts = self._grid_frame_parts(load_step_parts(file_path))   # Modellsystem → Rahmen (F21)

                if "cad" not in self.actors:
                    self.actors["cad"] = []
                    
                self.cad_dateien.append(file_path)
                stem = os.path.splitext(os.path.basename(file_path))[0]
                for i_part, p in enumerate(parts):
                    # Name eindeutig machen (zwei Dateien mit „Bauteil_1“ …), dann Fläche + Kanten + EIN Baumeintrag
                    p["name"] = self._eindeutiger_bauteilname(p.get("name"), stem)
                    self.cad_parts.append(p)
                    zusatz = self._stl_bauteil_zusatz(stl_bericht, i_part, len(parts))
                    if zusatz:
                        p["aus_stl"] = zusatz
                    self._add_part_display(p, len(self.cad_parts) - 1, tooltip=file_path, zusatz=zusatz)
                self._apply_part_colors()                     # ab dem zweiten Bauteil: Palette statt Hellgrau
                self._startseite_pruefen()                    # U12: Startseite weg, sobald ein Modell da ist

                self._set_camera_frame(self._grid_R())        # Ansicht wie im CAD, Koordinaten im Rahmen
                self.plotter.reset_camera()
                self.apply_resolution_preset()
                self.update_voxel_estimate()
                if self.bbox_btn.isChecked():
                    self._update_bbox()
                # Baugruppe: berührende Bauteile erkennen (Standard "Verbund" – wie bisher verbunden)
                if len(self.cad_parts) > 1:
                    self._detect_contacts(report=False)
                if stl_bericht is not None:
                    self._stl_bericht_zeigen(stl_bericht)

                # Benutzerdefinierter Interactor Style: Rechtsklick-Zoom deaktivieren!
                class CustomStyle(vtk.vtkInteractorStyleTrackballCamera):
                    def __init__(self, parent_window):
                        super().__init__()
                        self.parent_window = parent_window
                        
                        # Wir überschreiben die Maus-Events
                        self.AddObserver("RightButtonPressEvent", self.right_press)
                        self.AddObserver("MouseMoveEvent", self.mouse_move)
                        self.AddObserver("LeftButtonPressEvent", self.left_press)
                        self.AddObserver("LeftButtonReleaseEvent", self.left_release)
                        # UA7: Rad zoomt zur Stelle unter der Maus, Verschieben greift die Fläche unter der Maus
                        self.AddObserver("MouseWheelForwardEvent", lambda *_: self.rad(+1))
                        self.AddObserver("MouseWheelBackwardEvent", lambda *_: self.rad(-1))
                        self.AddObserver("MiddleButtonPressEvent", self.middle_press)

                    def rad(self, richtung):
                        iren = self.GetInteractor()
                        x, y = iren.GetEventPosition()
                        self.FindPokedRenderer(x, y)
                        ren = self.GetCurrentRenderer()
                        if ren is None:
                            return
                        self.StartDolly()                     # Start/Ende: grobe Darstellung (LOD) wie beim VTK-Rad
                        kamera_zoom_zur_maus(ren, x, y, rad_faktor(self) ** richtung)
                        if iren.GetLightFollowCamera():
                            ren.UpdateLightsGeometryToFollowCamera()
                        self.EndDolly()
                        iren.Render()

                    def _pan_vorbereiten(self):
                        x, y = self.GetInteractor().GetEventPosition()
                        self.FindPokedRenderer(x, y)
                        if self.GetCurrentRenderer() is not None:
                            brennpunkt_auf_flaeche(self.GetCurrentRenderer(), x, y)

                    def middle_press(self, obj, event):
                        self._pan_vorbereiten()
                        self.OnMiddleButtonDown()

                    def _gizmo(self):
                        gz = getattr(self.parent_window, "clip_gizmo", None)
                        return gz if gz is not None and gz.visible else None

                    def left_press(self, obj, event):
                        # Schnitt-Werkzeug hat Vorrang: Klick auf Pfeil/Bogen dreht NICHT die Kamera
                        gz = self._gizmo()
                        x, y = self.GetInteractor().GetEventPosition()
                        if self.parent_window._scalar_bar_hit(x, y):     # Farbskala angeklickt (I3.1)
                            QTimer.singleShot(0, self.parent_window.edit_color_range)
                            return
                        if gz is not None and gz.press(x, y):
                            self.parent_window.plotter.render()
                            return
                        iren = self.GetInteractor()
                        if iren.GetShiftKey() and not iren.GetControlKey():   # Umschalt + links = Verschieben
                            self._pan_vorbereiten()
                        self.OnLeftButtonDown()

                    def left_release(self, obj, event):
                        gz = getattr(self.parent_window, "clip_gizmo", None)
                        if gz is not None and gz.dragging:
                            gz.release()
                            return
                        self.OnLeftButtonUp()

                    def right_press(self, obj, event):
                        pos = self.GetInteractor().GetEventPosition()
                        picker = vtk.vtkCellPicker()
                        picker.SetTolerance(0.005)
                        picker.PickFromListOn()
                        
                        pw = self.parent_window
                        is_eval = hasattr(pw, 'tabs') and pw.tabs.currentIndex() == 1
                        if is_eval:
                            for act in pw.actors.get("results", []):
                                picker.AddPickList(act)
                            if pw.clip_action_btn.isChecked() and getattr(pw, 'slice_clip_actor', None) is not None:
                                picker.AddPickList(pw.slice_clip_actor)
                            if pw.clip_action_btn.isChecked() and getattr(pw, '_si_akt', None) is not None:   # SI1
                                picker.AddPickList(pw._si_akt)
                        else:
                            if "cad" in pw.actors:
                                for act in pw.actors["cad"]:
                                    picker.AddPickList(act)
                                    
                        picker.Pick(pos[0], pos[1], 0, pw.plotter.renderer)
                        point = picker.GetPickPosition()
                        if point and point != (0.0, 0.0, 0.0):
                            if not is_eval:
                                point = pw._ohne_versatz(point, picker.GetActor())     # Explosion im Setup (B2)
                            pw.on_pick(point, menue=True)
                            
                    def mouse_move(self, obj, event):
                        gz = getattr(self.parent_window, "clip_gizmo", None)
                        if gz is not None and gz.dragging:
                            x, y = self.GetInteractor().GetEventPosition()
                            gz.drag(x, y, snap=bool(self.GetInteractor().GetControlKey()))
                            return
                        self.OnMouseMove() # Standard-Rotation (Linksklick) beibehalten
                        if self.GetState() == 0:                 # keine Kamerabewegung: Wert unter der Maus
                            x_, y_ = self.GetInteractor().GetEventPosition()
                            self.parent_window._schedule_hover_value(x_, y_)
                        gz = self._gizmo()
                        if gz is not None and self.GetState() == 0:
                            x, y = self.GetInteractor().GetEventPosition()
                            if gz.hover(x, y):
                                self.parent_window.plotter.render()

                        if hasattr(self.parent_window, 'tabs') and self.parent_window.tabs.currentIndex() == 1:
                            if hasattr(self.parent_window, 'hover_actor') and self.parent_window.hover_actor and self.parent_window.hover_actor.GetVisibility():
                                self.parent_window.hover_actor.SetVisibility(False)
                                self.parent_window.plotter.render()
                            return
                        else:
                            if hasattr(self.parent_window, 'hover_actor') and self.parent_window.hover_actor and not self.parent_window.hover_actor.GetVisibility():
                                self.parent_window.hover_actor.SetVisibility(True)

                        # Beim Drehen/Schieben/Zoomen keine Flächensuche; sonst gedrosselt (nach kurzer Ruhe)
                        if self.GetState() == 0:
                            self.parent_window._schedule_hover(self.GetInteractor().GetEventPosition())
                        return

                # Den Style anwenden
                self.custom_style = CustomStyle(self)
                self._install_interaction_observers(self.custom_style)
                # Flächenindex für die Hover-Hervorhebung gleich nach dem Import aufbauen (sonst Ruckler beim 1. Hover)
                QTimer.singleShot(0, lambda: self.cad_parts and self._face_index())
                self.plotter.iren.style = self.custom_style   # über PyVista: bleibt auch nach Doppelklick (v4.0.0)
                
                # 3. Baumeinträge je Bauteil sind schon angelegt (_add_part_display); kein Eintrag je Datei mehr (V2b)
                self._grid_frame_info()
                self._update_grid_frame_item()
                
                # Deckkraft zurücksetzen
                self.slider_cad.setValue(10)
                
                self.setup_tree.expandAll()
                
                msg = f"Import erfolgreich: {os.path.basename(file_path)}"
                if self.grid_frame.get("mode") == "auto" and not GF.ist_einheit(self._grid_R()):
                    msg += (f" – {self._grid_frame_item_text()}; Ein- und Ausgaben bleiben im CAD-System "
                            "(Modellbaum: „Gitter“, Rechtsklick: wie CAD)")
                self.statusBar().showMessage(msg)
                self._ru_basis()                                  # U1: neue Geometrie = neuer Ausgangspunkt für Rückgängig

            except Exception as e:
                self.statusBar().showMessage(f"Fehler beim Import: {str(e)}")

    def _cad_volume_and_extent(self):
        """Bauteilvolumen (mm³) und längste Kante der Bounding-Box aller Bauteile."""
        vol = 0.0
        for p in self.cad_parts:
            # einmal je Bauteil berechnen und am Bauteil merken (Volumen eines B-Rep kostet bei Messhalterung ~0,4 s und
            # wurde beim Import/Übernehmen mehrfach angefragt); "Geometrie anpassen" liefert den Wert gleich mit
            if p.get("volume") is None:
                try:
                    p["volume"] = abs(float(p["shape"].volume))
                except Exception:
                    p["volume"] = abs(float(p["mesh"].volume))
            vol += p["volume"]
        b = np.array([p["mesh"].bounds for p in self.cad_parts], dtype=np.float64)
        extent = max(b[:, 1].max() - b[:, 0].min(), b[:, 3].max() - b[:, 2].min(), b[:, 5].max() - b[:, 4].min())
        return vol, extent

    def _preset_aufloesung(self, idx):
        """Kante (Voxel entlang der längsten Seite), die das Preset `idx` für das geladene Modell ergibt."""
        target = RESOLUTION_PRESETS[idx][1]
        if self.cad_parts:
            vol, extent = self._cad_volume_and_extent()
            if vol > 0 and extent > 0:
                pitch = (vol / target) ** (1.0 / 3.0)
                return int(np.clip(round(extent / pitch), 8, self.res_spinbox.maximum()))
        return [48, 80, 128, 200, 300][idx]                  # ohne Bauteil: grobe Voreinstellung

    def apply_resolution_preset(self, idx=None):
        """Preset → Kantenauflösung so, dass ungefähr die Ziel-Voxelzahl entsteht. „Benutzerdefiniert“ (hinter den Presets)
        ändert nichts."""
        idx = self.res_preset_combo.currentIndex() if idx is None or isinstance(idx, bool) else idx
        if not 0 <= idx < len(RESOLUTION_PRESETS):
            return
        self._res_preset_setzen = True                       # UB2 (N146): das Setzen der Kante ist keine Handänderung
        try:
            self.res_spinbox.setValue(self._preset_aufloesung(idx))
        finally:
            self._res_preset_setzen = False

    def _res_preset_abgleichen(self):
        """UB2 (N146): Das Auswahlfeld zeigt immer das, was zur Kante passt – „Grob (~0,3 Mio. Voxel)“ bei 8 000 Voxeln war eine
        Anzeige-Lüge. Passt die Kante zu einem Preset, steht es dort; sonst „Benutzerdefiniert“ (letzter Eintrag)."""
        if getattr(self, "_res_preset_setzen", False) or getattr(self, "res_preset_combo", None) is None:
            return
        cur = self.res_spinbox.value()
        treffer = next((i for i in range(len(RESOLUTION_PRESETS)) if self._preset_aufloesung(i) == cur), len(RESOLUTION_PRESETS))
        if self.res_preset_combo.currentIndex() != treffer:
            self.res_preset_combo.blockSignals(True)          # kein erneutes Setzen der Kante
            try:
                self.res_preset_combo.setCurrentIndex(treffer)
            finally:
                self.res_preset_combo.blockSignals(False)

    def _gpu_name(self):
        """Name der Grafikkarte für die Rechenzeit-Erfahrung (einmal abgefragt)."""
        if getattr(self, "_gpu_name_cache", None) is None:
            try:
                from src.ui.resources import gpu_status
                self._gpu_name_cache = gpu_status()[3] or ""
            except Exception:                            # noqa: BLE001
                self._gpu_name_cache = ""
        return self._gpu_name_cache

    def update_voxel_estimate(self, val=None):
        self._res_preset_abgleichen()                    # UB2 (N146): Handänderung der Kante → „Benutzerdefiniert“
        if not self.cad_parts:
            self.voxel_estimate_label.setText("")
            return
        from src.ui import resources as R
        from src.ui.resources import count_for_resolution, fmt_count
        vol, extent = self._cad_volume_and_extent()
        pitch = extent / max(self.res_spinbox.value(), 1)
        n = count_for_resolution(self.res_spinbox.value(), vol, extent)
        # nach einer Rechnung: gemessener Speicher je Voxel statt Erfahrungswert (V3b: R.gpu_bedarf, mit Kontakt)
        lr = getattr(self, "last_resources", None)
        bpv = (lr["gpu_peak"] / max(lr["n"], 1)) if lr and lr.get("gpu_peak") else None
        gb = ((R.GPU_BYTES_BASE + bpv * n) if bpv else R.gpu_bedarf(n, bool(self.contacts))) / 2**30
        self.voxel_estimate_label.setText(f"≈ {fmt_count(n)} Voxel · Kante {UN.anzeige(pitch, 'L'):.3g} {UN.einheit('L')} · ~{gb:.1f} GB GPU"
                                          .replace(".", ",").replace("Mio,", "Mio."))
        try:
            self.voxel_estimate_label.setToolTip(R.statuszeile_schaetzung(n, len(self._load_case_numbers()),
                                                                          [c.get("type") for c in self.contacts],
                                                                          self._gpu_name()))
        except Exception:                                # noqa: BLE001 – Schätzung ist Zusatz
            self.voxel_estimate_label.setToolTip("")
        if not self.voxel_count_edit.hasFocus():
            self.voxel_count_edit.setText(fmt_count(n))

    def _on_voxel_count_entered(self):
        """Gesamt-Voxelzahl eingetippt → Kante (Voxel entlang der längsten Kante) daraus berechnen."""
        from src.ui.resources import parse_voxel_count, resolution_for_count
        n = parse_voxel_count(self.voxel_count_edit.text())
        if not n:
            self.update_voxel_estimate()
            return
        if not self.cad_parts:
            self.statusBar().showMessage("Voxelzahl: zuerst ein CAD-Modell importieren.")
            return
        vol, extent = self._cad_volume_and_extent()
        res = resolution_for_count(n, vol, extent)
        if res:
            lo, hi = self.res_spinbox.minimum(), self.res_spinbox.maximum()
            if not lo <= res <= hi:
                self.statusBar().showMessage(f"Voxelzahl begrenzt: {lo}…{hi} Voxel entlang der längsten Kante.")
            self.voxel_count_target = n
            self.res_spinbox.setValue(int(min(max(res, lo), hi)))
            self.update_voxel_estimate()

    def on_voxelize(self):
        if not self.cad_parts:
            QMessageBox.warning(self, "Warnung", "Bitte importiere zuerst ein CAD-Modell!")
            return
            
        resolution = self.res_spinbox.value()
        self.statusBar().showMessage(f"Voxelisiere Geometrie mit Auflösung {resolution}... (Dies kann kurz dauern)")
        QApplication.processEvents()
        import time as _time
        t_vox = _time.time()
        if getattr(self, "_progress", None) is not None:      # innerhalb einer Berechnung: als Phase melden
            self._progress.stage(f"Voxelisierung (Auflösung {resolution})")

        try:
            # Neues Netz → altes Ergebnis passt nicht mehr (Knotenzahl) und wird verworfen (H3)
            self._invalidate_results("Modell neu voxelisiert")
            combined_mesh = self.cad_parts[0]["mesh"].copy()
            for p in self.cad_parts[1:]:
                combined_mesh += p["mesh"]
                
            use_cut = self.cut_cell_checkbox.isChecked()
            # Baugruppe: jedes Bauteil eigene Voxel/Knoten (Kopplung über die Kontakte)
            # KB1: Überschneidungsgebiet nicht für Paare mit Gleit-Kontakt ergänzen (dort bleibt der Frühabbruch mit Meldung, KR2)
            gleit = {frozenset((int(c["part_a"]), int(c["part_b"]))) for c in getattr(self, "contacts", []) or []
                     if c.get("type") in ("frictionless", "frictional", "no_separation")}
            voxel_mesh, pitch = create_voxel_mesh(combined_mesh, resolution, partial_cells=use_cut,
                                                  part_meshes=[p["mesh"] for p in self.cad_parts],
                                                  ueberschneidung_ohne=gleit)
            self.pitch = pitch
            self._voxel_res_used = int(resolution)      # UA8/U125: Feinheit des Voxelnetzes (Rechnen prüft sie)
            self.voxel_partial_cells = use_cut
            
            # Zeige die Voxel an
            actor = self.plotter.add_mesh(voxel_mesh, color="#3498db", show_edges=True, edge_color="#2980b9", reset_camera=False)
            
            # Falls schon ein Voxel-Grid existiert, löschen wir es aus dem Dict und der View
            if "voxel" in self.actors:
                for old_act in self.actors["voxel"]:
                    self.plotter.remove_actor(old_act)
                
            self.actors["voxel"] = [actor]
            self._sicht_voxel = None                              # Standard des Reiters gilt wieder (nur „Netz & Modus“)
            self._apply_voxel_visibility()
            
            # Falls Clipping aktiv ist
            if self.clip_action_btn.isChecked():
                actor.mapper.AddClippingPlane(self.clip_plane)
            
            # Die Haken der Bauteile bleiben, wie der Nutzer sie gesetzt hat (bis v5.0 wurden sie hier abgehakt); was sichtbar
            # ist, bestimmt der Reiter (Standard) oder der Haken des Nutzers.
            self._apply_cad_visibility()
            
            # Deckkraft zurücksetzen
            self.slider_voxel.setValue(10)
            
            # Update Assembly Tree
            # Zuerst alte Voxel-Einträge entfernen
            for row in range(self.eval_model.rowCount() - 1, -1, -1):
                if self.eval_model.item(row).data() == "voxel":
                    self.eval_model.removeRow(row)
                    
            item = QStandardItem(f"Voxelnetz ({resolution}³)")
            item.setCheckable(True)
            item.setCheckState(Qt.Checked)
            item.setData("voxel")
            self.eval_model.appendRow(item)
            self._voxel_baumeintrag_setup()
            
            self.statusBar().showMessage(f"Voxelisierung erfolgreich: {voxel_mesh.n_cells / 1e6:.2f} Mio. Voxel, "
                                         f"Kantenlänge {ue(pitch, 'L', '.4f')}, Dauer {_time.time() - t_vox:.1f} s")
            # Hinweis bei dünnen Wänden (zu wenige Voxel über die Wandstärke -> Spannungen ungenauer). Läuft im
            # Hintergrund-Thread (Messhalterung ~3,8 s, davon 2,7 s Distanztransformation), die Oberfläche bleibt bedienbar;
            # das Ergebnis erscheint in der Statuszeile, sobald es da ist.
            self.thin_wall_hint = None
            self._start_thin_wall_check(voxel_mesh, pitch)
            self._mark_modified()

        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(tb)
            self.statusBar().showMessage(f"Fehler bei Voxelisierung: {str(e)}")
            self._show_error_dialog("Fehler bei der Voxelisierung", f"Die Voxelisierung ist fehlgeschlagen:\n{e}", tb)

    def _start_thin_wall_check(self, voxel_mesh, pitch):
        """Wandstärken-Hinweis im Hintergrund berechnen; Abfrage per QTimer (kein Qt-Zugriff aus dem Thread)."""
        import concurrent.futures
        try:
            from src.geometry.voxelizer import _grid_of, FILL_ARRAY
            from src.geometry.wall_thickness import thin_wall_hint
            fill = (np.asarray(voxel_mesh.cell_data[FILL_ARRAY]) if FILL_ARRAY in voxel_mesh.cell_data else None)
            ijk = _grid_of(voxel_mesh)[2]
        except Exception as e:  # noqa: BLE001 – nur ein Hinweis
            print(f"Wandstärken-Prüfung übersprungen: {e}")
            return
        if getattr(self, "_thin_wall_pool", None) is None:
            self._thin_wall_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        fut = self._thin_wall_pool.submit(thin_wall_hint, ijk, fill, pitch)
        self._thin_wall_future = fut
        n_vox = voxel_mesh.n_cells

        def poll():
            if fut is not getattr(self, "_thin_wall_future", None):
                return                                         # neueres Voxelnetz: dieses Ergebnis verwerfen
            if not fut.done():
                QTimer.singleShot(200, poll)
                return
            try:
                self.thin_wall_hint = fut.result()
            except Exception as e:  # noqa: BLE001
                print(f"Wandstärken-Prüfung übersprungen: {e}")
                return
            if self.thin_wall_hint:
                print(self.thin_wall_hint)
                # RR2: steht inzwischen die Meldung der auslösenden Aktion da (z. B. „Rückgängig: … Geometrie
                # wiederhergestellt“), den Hinweis anhängen statt sie zu überschreiben (vorher je nach Rechnerlast weg)
                alt = self.statusBar().currentMessage()
                if not alt or alt.startswith("Voxelisierung erfolgreich"):
                    alt = f"Voxelisierung erfolgreich: {n_vox / 1e6:.2f} Mio. Voxel."
                self.statusBar().showMessage(f"{alt} {self.thin_wall_hint}")

        QTimer.singleShot(200, poll)

    def wait_thin_wall_check(self, timeout=60.0):
        """Für Tests: auf den Wandstärken-Hinweis warten und ihn zurückgeben."""
        fut = getattr(self, "_thin_wall_future", None)
        if fut is None:
            return None
        try:
            self.thin_wall_hint = fut.result(timeout=timeout)
        except Exception:  # noqa: BLE001
            self.thin_wall_hint = None
        return self.thin_wall_hint
