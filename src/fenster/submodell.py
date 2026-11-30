"""Submodell (Kerbbereich fein nachrechnen) des Hauptfensters (N3, A6): Vorschlag, Dialog, Lauf.
Wörtlich aus `main.py` verschoben; die Klasse wird in `MainWindow` eingemischt."""
from PySide6.QtWidgets import (
    QApplication, QVBoxLayout, QSpinBox, QLabel, QMessageBox, QFormLayout, QDialog, QDialogButtonBox, QDoubleSpinBox
)
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem
from src.geometry.importer import face_to_polydata
from src.geometry import grid_frame as GF
from src.postprocessing import festigkeit_felder as FF
from src import units as UN                     # F16: Einheitensystem der Oberfläche (intern immer mm, N, MPa)
from src.bc_arten import Art   # A1/M1: feste Kennung bc["art"] (Doku 11 „Kennungen“)
from src.fenster.hilfen import face_hash, ue

# Submodell-Vorschlag an einem grob aufgelösten Kerbradius (ab v4.2.8, Doku 38): halbe Kastenkante in Radien, Voxel über
# den Radius, Obergrenze der Auflösung (Validierung H3, Doku 33 Paket G2)
SUBMODEL_HALF_RADII = 4.0
SUBMODEL_VOXELS_PER_RADIUS = 16.0
SUBMODEL_MAX_RESOLUTION = 400

# ---------------------------------------------------------------------------------------------------- 3D-Kasten (B2, v4.3.0)
KASTEN_FARBE = "#1f77ff"           # Kasten und Griffe
SCHNITT_FARBE = "#ff8c00"          # Schnittflächen: hier werden die Verschiebungen der Gesamtrechnung vorgegeben
GESAMT_BLASS = 0.15                # Deckkraft des Gesamtmodells, solange ein Submodell-Ergebnis zu sehen ist
SM_LEGENDE = ("Das Submodell rechnet nur den Kasten feiner nach. Am Kastenrand (orange Schnittflächen) werden dafür die "
              "Verschiebungen der Gesamtrechnung vorgegeben; Lager, Drücke und Kräfte, die im Kasten liegen, gelten "
              "weiter. Der Kasten soll einige Kerbradien groß sein und nicht durch Lasteinleitungen oder Kontakte "
              "gehen.")


class _Kasten3D:
    """Kasten im 3D-Fenster: Griffe zum Verschieben und Größe ändern (vtkBoxWidget: Kugel an einer Seite = Seite
    verschieben, Mittelkugel = ganzen Kasten verschieben) und die Schnittflächen farbig. Im gedrehten Gitter gibt es keine
    Griffe (der gerechnete Kasten ist dort der achsparallele Kasten im Rahmen): nur die Umrandung, Eingabe per Zahlen.
    `box` ist hier immer der Kasten im Rahmen (die Szene), `bei_aenderung(box_rahmen)` meldet Änderungen per Griff."""

    def __init__(self, fenster, box, griffe, bei_aenderung):
        from PySide6.QtCore import QTimer
        self.w = fenster
        self.box = [float(v) for v in box]
        self.bei_aenderung = bei_aenderung
        self.widget = None
        self.umrandung = None
        self.flaechen = None
        self._intern = True
        self._timer = QTimer(fenster)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._flaechen_zeichnen)
        pl = fenster.plotter
        if griffe:
            self.widget = pl.add_box_widget(self._griff, bounds=tuple(self.box), factor=1.0, rotation_enabled=False,
                                            color=KASTEN_FARBE, interaction_event="always")
        else:
            self._umrandung_zeichnen()
        self._intern = False
        self._flaechen_zeichnen()

    def _griff(self, kasten):
        if self._intern:
            return
        b = kasten.bounds
        self.box = [float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])]
        self.bei_aenderung(list(self.box))
        self._timer.start(150)

    def _umrandung_zeichnen(self):
        import pyvista as pv
        if self.umrandung is not None:
            self.w.plotter.remove_actor(self.umrandung)
        self.umrandung = self.w.plotter.add_mesh(pv.Box(bounds=tuple(self.box)).extract_all_edges(), color=KASTEN_FARBE,
                                                 line_width=3, pickable=False, reset_camera=False)

    def setze(self, box):
        """Kasten von den Zahlenfeldern her setzen (Rahmen)."""
        self.box = [float(v) for v in box]
        self._intern = True
        try:
            if self.widget is not None:
                self.widget.PlaceWidget(tuple(self.box))
            else:
                self._umrandung_zeichnen()
        finally:
            self._intern = False
        self._timer.start(150)
        self.w.plotter.render()

    def _flaechen_zeichnen(self):
        """Wandstücke des Kastens, hinter denen Material liegt (Belegung des Voxelnetzes), orange."""
        pl = self.w.plotter
        if self.flaechen is not None:
            pl.remove_actor(self.flaechen)
            self.flaechen = None
        netz = self.w._kasten_schnittflaechen(self.box)
        if netz is not None and netz.n_cells:
            self.flaechen = pl.add_mesh(netz, color=SCHNITT_FARBE, opacity=0.55, show_edges=False, lighting=False,
                                        pickable=False, reset_camera=False)
        pl.render()

    def entfernen(self):
        pl = self.w.plotter
        self._timer.stop()
        for a in (self.umrandung, self.flaechen):
            if a is not None:
                pl.remove_actor(a)
        self.umrandung = self.flaechen = None
        if self.widget is not None:
            self.widget.Off()
            lst = pl.widgets.box_widgets if hasattr(pl, "widgets") else pl.box_widgets
            if self.widget in lst:
                lst.remove(self.widget)
            self.widget = None
        pl.render()


class SubmodellMixin:
    # ------------------------------------------------------------------ Kasten im Rahmen und Schnittflächen (B2)
    def _kasten_im_rahmen(self, box):
        """Kasten des Nutzers (Modellsystem, mm) → achsparalleler Kasten im Rahmen (in dem das Submodell rechnet)."""
        box = [float(v) for v in box]
        R_ = self._grid_R()
        if GF.ist_einheit(R_):
            return box
        cs = np.array([[box[i], box[j], box[k]] for i in (0, 1) for j in (2, 3) for k in (4, 5)], dtype=float)
        cr = GF.vek_in_rahmen(cs, R_)
        return [float(cr[:, 0].min()), float(cr[:, 0].max()), float(cr[:, 1].min()), float(cr[:, 1].max()),
                float(cr[:, 2].min()), float(cr[:, 2].max())]

    def _voxel_belegung(self):
        """(Ursprung, Kantenlänge, Anzahl je Achse, sortierte lineare Zellnummern) des Voxelnetzes – schneller Test, ob an
        einem Punkt eine Voxelzelle liegt. Zwischengespeichert je Netzobjekt."""
        vox = self.actors["voxel"][0].mapper.GetInput()
        c = getattr(self, "_sm_beleg", None)
        if c is not None and c[0] is vox:
            return c[1:]
        pitch = float(self.pitch)
        o = np.asarray(vox.bounds, dtype=np.float64).reshape(3, 2)[:, 0]
        idx = np.floor((np.asarray(vox.cell_centers().points, dtype=np.float64) - o) / pitch).astype(np.int64)
        n = idx.max(axis=0) + 1
        lin = np.sort(idx[:, 0] + n[0] * (idx[:, 1] + n[1] * idx[:, 2]))
        self._sm_beleg = (vox, o, pitch, n, lin)
        return self._sm_beleg[1:]

    def _kasten_schnittflaechen(self, box):
        """Wandstücke des Kastens (Rahmen), in deren Nähe im Kasten Material liegt, als Vierecke (PolyData) oder None. Hier
        gibt das Submodell die Verschiebungen der Gesamtrechnung vor. Vorschau nach dem Voxelnetz des Gesamtmodells."""
        import pyvista as pv
        if not self.actors.get("voxel"):
            return None
        o, pitch, n, lin = self._voxel_belegung()
        quads = []
        for ax in range(3):
            a, b = [k for k in range(3) if k != ax]
            la, lb = box[2 * a + 1] - box[2 * a], box[2 * b + 1] - box[2 * b]
            if la <= 0 or lb <= 0:
                continue
            na, nb = int(np.clip(np.ceil(la / pitch), 1, 80)), int(np.clip(np.ceil(lb / pitch), 1, 80))
            da, db = la / na, lb / nb
            ia, ib = np.meshgrid(np.arange(na), np.arange(nb), indexing="ij")
            ia, ib = ia.ravel(), ib.ravel()
            for seite in (0, 1):
                w_ = box[2 * ax + seite]
                innen = w_ + (0.3 if seite == 0 else -0.3) * pitch          # eine Viertel Voxel in den Kasten hinein
                P = np.zeros((len(ia), 3))
                P[:, a] = box[2 * a] + (ia + 0.5) * da
                P[:, b] = box[2 * b] + (ib + 0.5) * db
                P[:, ax] = innen
                q = np.floor((P - o) / pitch).astype(np.int64)
                gueltig = np.all((q >= 0) & (q < n), axis=1)
                nr = q[:, 0] + n[0] * (q[:, 1] + n[1] * q[:, 2])
                pos = np.searchsorted(lin, nr)
                drin = gueltig & (pos < len(lin)) & (lin[np.minimum(pos, len(lin) - 1)] == nr)
                for i, j in zip(ia[drin], ib[drin]):
                    a0, a1 = box[2 * a] + i * da, box[2 * a] + (i + 1) * da
                    b0, b1 = box[2 * b] + j * db, box[2 * b] + (j + 1) * db
                    for (pa, pb) in ((a0, b0), (a1, b0), (a1, b1), (a0, b1)):
                        v = [0.0, 0.0, 0.0]
                        v[a], v[b], v[ax] = pa, pb, w_
                        quads.append(v)
        if not quads:
            return None
        V = np.asarray(quads, dtype=np.float64)
        k = len(V) // 4
        faces = np.column_stack([np.full(k, 4), 4 * np.arange(k), 4 * np.arange(k) + 1, 4 * np.arange(k) + 2,
                                 4 * np.arange(k) + 3]).ravel()
        return pv.PolyData(V, faces)

    # ------------------------------------------------------------------ Submodell (Roadmap I2.4, Doku 38)
    def _submodel_default_box(self):
        """Vorschlag: Würfel um das Von-Mises-Maximum der Ergebnisfläche, Kantenlänge 10 % der Modelldiagonale."""
        b = np.asarray(self._model_bounds(), dtype=np.float64).reshape(3, 2)
        diag = float(np.linalg.norm(b[:, 1] - b[:, 0]))
        c = b.mean(axis=1)
        try:
            ext = (getattr(self, "minmax_values", None) or {}).get("max")
            if ext is not None and self.active_scalar == "Spannung Von-Mises (MPa)":
                c = self._undeformed_point(ext[0])
            else:
                surf = self.result_surface
                vm = np.asarray(surf.point_data["Spannung Von-Mises (MPa)"])
                c = self._undeformed_point(np.asarray(surf.points)[int(np.nanargmax(vm))])
        except Exception:                                    # noqa: BLE001
            pass
        half = 0.05 * diag
        R_ = self._grid_R()
        if not GF.ist_einheit(R_):                           # Vorschlag im Modellsystem (der Nutzer liest dort)
            P_ = np.vstack([np.asarray(p["mesh"].points) for p in self.cad_parts])
            Pm = GF.vek_ins_modell(P_, R_)
            b = np.c_[Pm.min(axis=0), Pm.max(axis=0)]
            c = GF.vek_ins_modell(np.asarray(c, dtype=float), R_)
        lo = np.maximum(c - half, b[:, 0]); hi = np.minimum(c + half, b[:, 1])
        return [float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]), float(lo[2]), float(hi[2])]

    def _submodel_proposal(self):
        """Vorschlag (Kasten, Auflösung) für den Dialog. Meldet ein Hinweis „radius_grob“ (Kerbradius unter 8 Voxeln,
        ab v4.2.8) die Stelle, liegt der Kasten um dessen Spannungsspitze (halbe Kante SUBMODEL_HALF_RADII · R, im
        Modell beschnitten) und die Auflösung gibt SUBMODEL_VOXELS_PER_RADIUS Voxel über den Radius; sonst Würfel um das
        Maximum (_submodel_default_box) mit 64 Voxeln."""
        warns = [w for w in (getattr(self, "result_warnings", None) or [])
                 if w.get("kind") == "radius_grob" and w.get("center") is not None and w.get("radius")]
        if not warns:
            return self._submodel_default_box(), 64
        w = sorted(warns, key=lambda w_: w_["level"] != "warnung")[0]           # Warnung (Maximum dort) zuerst
        r, c = float(w["radius"]), np.asarray(w["center"], dtype=np.float64)    # Rahmen (wie die Ergebnisfläche)
        R_ = self._grid_R()
        if GF.ist_einheit(R_):
            b = np.asarray(self._model_bounds(), dtype=np.float64).reshape(3, 2)
        else:                                                # Vorschlag im Modellsystem (der Nutzer liest dort)
            Pm = GF.vek_ins_modell(np.vstack([np.asarray(p["mesh"].points) for p in self.cad_parts]), R_)
            b = np.c_[Pm.min(axis=0), Pm.max(axis=0)]
            c = GF.vek_ins_modell(c, R_)
        half = SUBMODEL_HALF_RADII * r
        lo = np.maximum(c - half, b[:, 0]); hi = np.minimum(c + half, b[:, 1])
        n = int(np.ceil(float(np.max(hi - lo)) * SUBMODEL_VOXELS_PER_RADIUS / r))
        return ([float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]), float(lo[2]), float(hi[2])],
                int(min(max(n, 64), SUBMODEL_MAX_RESOLUTION)))

    # ------------------------------------------------------------------ Speicherbedarf (v5.1.0, Nutzerbefund 28.10.)
    SM_PLATZIEREN_OPAK = 0.35        # Deckkraft des Gesamtergebnisses, solange der Kasten gesetzt wird (Lage im Bauteil erkennbar)

    def _submodell_ressourcen(self, box, res):
        """Voranschlag für Kasten `box` (Rahmen, mm) und `res` Voxel entlang der längsten Kante: Voxelzahl, GPU-/Arbeitsspeicher
        gegen den tatsächlich freien. Rückgabe dict(n, gpu, ram, level 'ok'|'warnung'|'fehler', text, res_max). Der Voxelanteil
        im Kasten folgt dem des Gesamtnetzes (doppelt, mindestens 25 %) – es ist ein Voranschlag, kein Messwert. Eingabe von 900 Voxeln
        machte den Rechner voll (98 % RAM, 58 GB zugesichert): jetzt wird vor dem Rechnen geprüft (Doku 33 UI1)."""
        from src.ui import resources as R
        b = [float(v) for v in box]
        L = [max(b[1] - b[0], 0.0), max(b[3] - b[2], 0.0), max(b[5] - b[4], 0.0)]
        if max(L) <= 0 or res < 1:
            return {"n": 0.0, "gpu": 0.0, "ram": 0.0, "level": "ok", "text": "", "res_max": int(res)}
        pitch = max(L) / float(res)
        n_voll = L[0] * L[1] * L[2] / pitch ** 3
        fuell = 1.0
        try:
            vox = self.actors["voxel"][0].mapper.GetInput()
            bb = np.asarray(vox.bounds, dtype=np.float64).reshape(3, 2)
            vol = float(np.prod(bb[:, 1] - bb[:, 0]))
            if vol > 0:
                fuell = float(vox.n_cells) * float(self.pitch) ** 3 / vol
        except Exception:                                    # noqa: BLE001 – ohne Netz: Kasten ganz gefüllt annehmen
            pass
        n = n_voll * min(1.0, max(2.0 * fuell, 0.25))
        kontakt = bool(self.contacts)
        gpu = R.gpu_bedarf(n, kontakt)
        ram = 1.5 * R.RAM_BYTES_PER_VOXEL * n + 1.0 * 2 ** 30       # Kasten ausschneiden, vernetzen, Felder, Darstellung
        hat, gfrei, ggesamt, _name = R.gpu_status()
        rfrei, rges = R.ram_status()
        level, teile = "ok", []
        n_max = float("inf")
        if hat is False:
            level = "fehler"
            teile.append("keine CUDA-Grafikkarte gefunden")
        if hat and gfrei:
            n_max = min(n_max, max((gfrei * (1.0 - R.RESERVE_FRACTION) - R.GPU_BYTES_BASE)
                                   / (R.GPU_BYTES_PER_VOXEL_KONTAKT if kontakt else R.GPU_BYTES_PER_VOXEL), 0.0))
            if gpu > gfrei * (1.0 - R.RESERVE_FRACTION):
                level = "fehler"
                teile.append(f"GPU-Speicher reicht nicht (frei {R.fmt_bytes(gfrei)})")
            elif gpu > 0.65 * gfrei and level == "ok":
                level = "warnung"
                teile.append("GPU-Speicher knapp")
        if rfrei:
            n_max = min(n_max, max((rfrei * 0.85 - 1.0 * 2 ** 30) / (1.5 * R.RAM_BYTES_PER_VOXEL), 0.0))
            if ram > 0.85 * rfrei:
                level = "fehler"
                teile.append(f"Arbeitsspeicher reicht nicht (frei {R.fmt_bytes(rfrei)})")
            elif ram > 0.6 * rfrei and level == "ok":
                level = "warnung"
                teile.append("Arbeitsspeicher knapp")
        res_max = int(res)
        if n_max != float("inf") and n > 0 and n > n_max:
            res_max = max(16, int(res * (n_max / n) ** (1.0 / 3.0)))
        text = (f"≈ {R.fmt_count(n)} Voxel · GPU ≈ {R.fmt_bytes(gpu)}" + (f" (frei {R.fmt_bytes(gfrei)})" if hat and gfrei else "")
                + f" · RAM ≈ {R.fmt_bytes(ram)}" + (f" (frei {R.fmt_bytes(rfrei)})" if rfrei else ""))
        if teile:
            text += "<br><b>" + "; ".join(teile) + "</b>"
            if level == "fehler" and res_max < res:
                text += f" – höchstens etwa {res_max} Voxel wählen"
        return {"n": n, "gpu": gpu, "ram": ram, "level": level, "text": text, "res_max": res_max, "grund": "; ".join(teile)}

    def on_submodel(self, vorgabe=None):
        """Kleines Werkzeugfenster (nicht modal) am unteren Bildrand: der Kasten wird **im Bild** gezogen (Kugeln an den Seiten,
        Mittelkugel), das Fenster fragt nur die Voxelzahl ab und zeigt den Speicherbedarf; die Kastenmaße als Zahlen sind
        eingeklappt. Das Gesamtergebnis ist währenddessen halbdurchsichtig, damit man sieht, wo der Kasten liegt. „Rechnen“
        startet das Submodell; das Ergebnis erscheint im 3D-Fenster und im Auswertungsbaum."""
        if getattr(self, "computed_displacements", None) is None or not self.cad_parts:
            QMessageBox.information(self, "Submodell", "Zuerst das Gesamtmodell rechnen.")
            return None
        alt = getattr(self, "_submodell_dlg", None)
        if alt is not None and alt.isVisible():
            alt.raise_()
            return alt
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QToolButton, QWidget
        if self.tabs.currentIndex() != 1:
            self.set_reiter(5)
        dlg = QDialog(self)
        dlg.setWindowTitle("Submodell")
        dlg.setWindowFlags(Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        dlg.setModal(False)
        dlg.setFixedWidth(400)                               # schmal: der Kasten im Bild bleibt frei, der Speichertext bricht um
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        kopf = QHBoxLayout()
        kopf.addWidget(QLabel("<b>Kasten im Bild ziehen</b>"), 1)
        hilfe = QToolButton()
        hilfe.setText("?")
        hilfe.setAutoRaise(True)
        hilfe.setToolTip("Was ist ein Submodell?")
        erkl = ("Das Submodell rechnet den Kasten um die Kerbe feiner nach – am Kastenrand mit den Verschiebungen der "
                "Gesamtrechnung.\n\nBlau: Kasten (im Bild: Kugel an einer Seite ziehen = Seite verschieben, Mittelkugel = ganzen "
                "Kasten verschieben, Mausrad und Drehen wie sonst).\nOrange: Schnittflächen – hier werden die Verschiebungen der "
                "Gesamtrechnung vorgegeben.\n\n" + SM_LEGENDE)
        hilfe.clicked.connect(lambda *_: QMessageBox.information(dlg, "Was ist ein Submodell?", erkl))
        kopf.addWidget(hilfe)
        lay.addLayout(kopf)
        box0, res0 = self._submodel_proposal()
        if isinstance(vorgabe, (tuple, list)) and len(vorgabe) == 2:       # Konvergenzstudie: „Submodell hier“ (Modellsystem)
            box0, res0 = [float(x) for x in vorgabe[0]], int(vorgabe[1])
        res_sp = QSpinBox()
        res_sp.setRange(16, 1000)
        res_sp.setValue(res0)
        f_ = QFormLayout()
        f_.addRow("Voxel entlang der längsten Kante:", res_sp)
        lay.addLayout(f_)
        info = QLabel("")
        info.setWordWrap(True)
        lay.addWidget(info)
        zahlen_knopf = QToolButton()
        zahlen_knopf.setText("Kasten in Zahlen ▸")
        zahlen_knopf.setCheckable(True)
        zahlen_knopf.setAutoRaise(True)
        lay.addWidget(zahlen_knopf, 0, Qt.AlignLeft)
        zahlen = QWidget()
        g = QGridLayout(zahlen)
        g.setContentsMargins(0, 0, 0, 0)
        eds = []
        for r_, ax in enumerate("XYZ"):
            g.addWidget(QLabel(f"{ax} von"), r_, 0)
            for c_ in range(2):
                e = QDoubleSpinBox()
                e.setRange(UN.anzeige(-1e9, "L"), UN.anzeige(1e9, "L"))
                e.setDecimals(4 + (3 if UN.aktuell()["laenge"] == "m" else 0))
                e.setValue(UN.anzeige(box0[2 * r_ + c_], "L"))
                g.addWidget(e, r_, 1 + 2 * c_)
                eds.append(e)
            g.addWidget(QLabel("bis"), r_, 2)
        zahlen.setVisible(False)
        lay.addWidget(zahlen)

        def zahlen_zeigen(an):
            zahlen_knopf.setText("Kasten in Zahlen ▾" if an else "Kasten in Zahlen ▸")
            zahlen.setVisible(an)
            dlg.adjustSize()
        zahlen_knopf.toggled.connect(zahlen_zeigen)
        bb = QDialogButtonBox()
        rechnen = bb.addButton("Rechnen", QDialogButtonBox.AcceptRole)
        bb.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg._eds, dlg._res, dlg._info, dlg._rechnen = eds, res_sp, info, rechnen

        def werte():
            return [UN.intern(e.value(), "L") for e in eds]

        def pruefen(*_):
            b = werte()
            gut = b[1] > b[0] and b[3] > b[2] and b[5] > b[4]
            if gut:
                r = self._submodell_ressourcen(self._kasten_im_rahmen(b), res_sp.value())
                farbe = {"ok": "gray", "warnung": "#e0a800", "fehler": "#e5534b"}[r["level"]]
                kante = max(b[1] - b[0], b[3] - b[2], b[5] - b[4]) / max(res_sp.value(), 1)
                info.setText(f"<span style='color:{farbe}'>Voxelkante {ue(kante, 'L', '.4g')}<br>{r['text']}</span>")
                rechnen.setEnabled(r["level"] != "fehler")
                rechnen.setToolTip(r.get("grund", "") if r["level"] == "fehler" else "")
            else:
                info.setText("Der Kasten braucht in jeder Richtung „bis“ > „von“.")
                rechnen.setEnabled(False)
            return gut

        griffe = GF.ist_einheit(self._grid_R())
        kasten = _Kasten3D(self, self._kasten_im_rahmen(box0), griffe, lambda br: None)
        self._sm_kasten = kasten

        def aus_griff(br):
            """Griff im Bild bewegt: Zahlenfelder nachführen (ohne Rückkopplung)."""
            for e, v in zip(eds, br):
                e.blockSignals(True)
                e.setValue(UN.anzeige(v, "L"))
                e.blockSignals(False)
            pruefen()
        kasten.bei_aenderung = aus_griff

        def aus_feld(*_):
            if pruefen():
                kasten.setze(self._kasten_im_rahmen(werte()))
        for e in eds:
            e.valueChanged.connect(aus_feld)
        res_sp.valueChanged.connect(pruefen)
        pruefen()

        def fertig(code):
            kasten.entfernen()
            self._sm_kasten = None
            self._submodell_dlg = None
            self._sm_platzieren = False
            self._submodell_blass()
            self.plotter.render()
            if code == QDialog.Accepted:
                self._submodell_rechnen_gui(werte(), res_sp.value())
        dlg.finished.connect(fertig)
        self._submodell_dlg = dlg
        self._sm_platzieren = True                           # Gesamtergebnis halbdurchsichtig, bis der Kasten gesetzt ist
        self._submodell_blass()
        self.plotter.render()
        dlg.adjustSize()
        bild = self.plotter.interactor
        dlg.move(bild.mapToGlobal(QPoint(12, max(bild.height() - dlg.height() - 12, 12))))
        dlg.show()
        return dlg

    def _submodell_alle_zeigen(self, an):
        """Haken aller Submodell-Einträge im Ergebnisbaum setzen (Menü am Knopf „Submodell“)."""
        for row in range(self.eval_model.rowCount()):
            it = self.eval_model.item(row)
            d = str(it.data()) if it is not None else ""
            if d.startswith("submodell_") and "vergleich" not in d and it.isCheckable():
                it.setCheckState(Qt.Checked if an else Qt.Unchecked)

    def _submodell_menue_fuellen(self):
        """Menü am Knopf „Submodell“: Häkchen und Sperren nach dem Zustand."""
        liste = getattr(self, "submodelle", [])
        self.submodel_zeigen_action.blockSignals(True)
        self.submodel_zeigen_action.setEnabled(bool(liste))
        self.submodel_zeigen_action.setChecked(bool(self._submodell_sichtbar()))
        self.submodel_zeigen_action.blockSignals(False)
        self.submodel_loeschen_action.setEnabled(bool(liste))

    def _submodell_loeschen(self):
        """Alle Submodell-Ergebnisse aus Bild und Baum entfernen (Menü am Knopf „Submodell“)."""
        self._submodell_alle_entfernen()
        self._submodell_blass()
        if hasattr(self, "_update_minmax_markers"):
            self._update_minmax_markers()
        self.plotter.render()
        self.statusBar().showMessage("Submodell-Ergebnisse entfernt.")

    def _submodell_rechnen_gui(self, box, resolution):
        """Submodell mit Fortschrittsfenster rechnen (wie die Gesamtrechnung), Ergebnis zeigen."""
        from src.progress_window import SolveProgress, RechnungAbgebrochen
        r = self._submodell_ressourcen(self._kasten_im_rahmen(box), resolution)
        if r["level"] == "fehler":                           # nicht erst den Rechner vollrechnen (Nutzerbefund: 900 Voxel, 98 % RAM)
            QMessageBox.warning(self, "Submodell", "Das Submodell passt nicht in den freien Speicher:\n"
                                + r["text"].replace("<br>", "\n").replace("<b>", "").replace("</b>", ""))
            return None
        prog = SolveProgress(self, "Submodell")
        self.central_stack.addWidget(prog)
        self.central_stack.setCurrentWidget(prog)
        self.main_dock.setEnabled(False)
        self.top_bar.setEnabled(False)
        out, fehler = None, None
        try:
            prog.abbrechbar(True)
            out = self.run_submodel(box, resolution, progress=prog)
            prog.abbrechbar(False)
            prog.finish(True, f"{out['voxel_mesh'].n_cells} Voxel")
        except RechnungAbgebrochen:
            prog.finish(False, "vom Nutzer abgebrochen")
            self.statusBar().showMessage("Submodell abgebrochen.")
        except Exception as e:                               # noqa: BLE001
            import traceback
            traceback.print_exc()
            prog.finish(False, f"Fehler: {e}")
            fehler = e
        finally:
            self.main_dock.setEnabled(True)
            self.top_bar.setEnabled(True)
            self.central_stack.setCurrentIndex(0)
            self.central_stack.removeWidget(prog)
            prog.deleteLater()                                   # UA7 (U01): Fortschrittsfeld nicht liegen lassen
        if fehler is not None:
            QMessageBox.critical(self, "Submodell", str(fehler))
            return None
        if out is not None:
            self._submodell_zeigen(out)
        return out

    # ------------------------------------------------------------------ Ergebnis im 3D-Fenster und im Auswertungsbaum
    SM_NAME = "Spannung Von-Mises (MPa)"

    def _submodell_zeigen(self, out):
        """Submodell-Ergebnis: eigene Farbskala im 3D-Fenster (Von-Mises), Gesamtmodell blass, Umrandung des Kastens; Eintrag
        im Auswertungsbaum (Haken = sichtbar, Doppelklick = Ergebnis und Vergleich Grob/Fein)."""
        import pyvista as pv
        from PySide6.QtCore import Qt
        liste = self.__dict__.setdefault("submodelle", [])
        nr = (max([s["nr"] for s in liste]) + 1) if liste else 1
        key = f"submodell_{nr}"
        sv = out["voxel_mesh"].copy(deep=False)
        vm = np.asarray(out["results"]["nodal_stress_vm"], dtype=np.float64)
        sv.point_data[self.SM_NAME] = vm
        surf = self._submodell_flaeche(out, sv)
        fak = UN.feld_faktor(self.SM_NAME)
        surf.point_data[self.SM_NAME] = np.asarray(surf.point_data[self.SM_NAME]) * fak          # Anzeigeeinheit
        akt = self.plotter.add_mesh(surf, scalars=self.SM_NAME, cmap="turbo", clim=(0.0, float(np.nanmax(vm)) * fak),
                                    show_scalar_bar=False, pickable=False, reset_camera=False, interpolate_before_map=True)
        if self.clip_action_btn.isChecked():                 # der Schnitt geht auch durch das Submodell
            akt.mapper.AddClippingPlane(self.clip_plane)
        titel = f"Submodell {nr}: Von-Mises ({UN.einheit('S')})"
        try:                                                 # eigene Skala über der des Gesamtmodells (die bleibt unten)
            self.plotter.add_scalar_bar(title=titel, mapper=akt.mapper, vertical=False, position_x=0.35, position_y=0.17,
                                        width=0.4, height=0.07)
        except Exception:                                    # noqa: BLE001 – ohne Balken weiter
            pass
        akten = [akt]
        netz_akt = None
        try:                                                 # U03: Netz des Submodells (Voxelnetz mit Kanten), zuerst aus
            netz_akt = self.plotter.add_mesh(out["voxel_mesh"].extract_surface(), style="wireframe", color="#37474f", line_width=1,
                                             lighting=False, pickable=False, reset_camera=False)
            netz_akt.SetVisibility(False)
            self.actors[f"sm_netz_{nr}"] = [netz_akt]
        except Exception as e:                               # noqa: BLE001 – ohne Netzanzeige weiter
            print(f"Submodell: Netz nicht darstellbar ({e})")
        box_r = out.get("box_rahmen")
        if box_r is not None:
            akten.append(self.plotter.add_mesh(pv.Box(bounds=tuple(box_r)).extract_all_edges(), color=KASTEN_FARBE,
                                               line_width=2, pickable=False, reset_camera=False))
        for a in akten:
            a.SetVisibility(self.tabs.currentIndex() == 1)
        self.actors[key] = akten
        eintrag = {"nr": nr, "key": key, "out": out, "titel": titel, "vm": vm, "surf": surf, "fak": fak, "bar": True,
                   "netz_key": f"sm_netz_{nr}" if netz_akt is not None else None, "netz_item": None}
        liste.append(eintrag)
        # Eintrag im Auswertungsbaum
        wurzel = QStandardItem(f"Submodell {nr}: max. Von-Mises {ue(out['max_vm'], 'S')}")
        wurzel.setEditable(False)
        wurzel.setCheckable(True)
        wurzel.setCheckState(Qt.Checked)
        wurzel.setData(key)
        wurzel.setToolTip("Haken = im 3D-Fenster zeigen (das Gesamtmodell ist dann blass; Haken weg = Submodell aus).\n"
                          "Doppelklick = Ergebnis und Vergleich Grob/Fein. Alle aus-/einblenden oder löschen: Pfeil am Knopf „Submodell“.")
        b = out.get("box_modell") or out.get("box_rahmen")
        zeilen = [f"Kasten ({UN.einheit('L')}): x {ue(b[0], 'L', '.4g')} … {ue(b[1], 'L', '.4g')}, "
                  f"y {ue(b[2], 'L', '.4g')} … {ue(b[3], 'L', '.4g')}, z {ue(b[4], 'L', '.4g')} … {ue(b[5], 'L', '.4g')}",
                  f"{out['voxel_mesh'].n_cells} Voxel, Kante {ue(float(np.max(out['pitch'])), 'L', '.4g')}"]
        zeilen += list(out["report"])
        if out.get("variant"):
            zeilen.append(f"Als Variante „{out['variant']}“ gespeichert – im Vergleich ansehen.")
        for z in zeilen:
            it = QStandardItem(z)
            it.setEditable(False)
            it.setToolTip(z)
            wurzel.appendRow(it)
        netz_item = None
        if netz_akt is not None:
            netz_item = QStandardItem("Netz des Submodells zeigen")
            netz_item.setEditable(False)
            netz_item.setCheckable(True)
            netz_item.setCheckState(Qt.Unchecked)
            netz_item.setData(f"sm_netz_{nr}")               # Haken schaltet den Akteur (on_item_changed: Schlüssel in self.actors)
            netz_item.setToolTip("Voxelnetz des Submodells mit Elementkanten (Kantenlänge siehe oben)")
            wurzel.appendRow(netz_item)
        vg = QStandardItem("Vergleich Grob/Fein … (Doppelklick)")
        vg.setEditable(False)
        vg.setData(f"submodell_vergleich_{nr}")
        wurzel.appendRow(vg)
        self.eval_model.appendRow(wurzel)
        self.eval_tree.expand(wurzel.index())
        if not getattr(self, "_sm_klick_verbunden", False):
            self._sm_klick_verbunden = True
            self.eval_tree.doubleClicked.connect(self._submodell_baum_doppelklick)
        eintrag["netz_item"] = netz_item
        self._submodell_blass()
        self._submodell_skala()
        self.plotter.render()
        self.statusBar().showMessage(f"Submodell {nr}: {out['voxel_mesh'].n_cells} Voxel, max. Von-Mises {ue(out['max_vm'], 'S')}"
                                     + (f" – Variante „{out['variant']}“" if out.get("variant") else "")
                                     + " – ausblenden: Haken im Ergebnisbaum oder Pfeil am Knopf „Submodell“")
        return eintrag

    def _submodell_flaeche(self, out, sv):
        """Anzeigefläche des Submodells: die geschnittene **CAD-Fläche** mit den Ergebnissen (glatt, wie beim Gesamtmodell),
        sonst – gedrehtes Gitter, Fehler, zu viele ungültige Werte – die Voxelfläche."""
        try:
            if GF.ist_einheit(self._grid_R()) and out.get("parts"):
                from src.physics.field_mapping import build_result_surface
                meshes = [p["mesh"] for p in out["parts"]]
                surf, _roh, _mapper = build_result_surface(meshes, sv, float(np.max(out["pitch"])), sub_budget=150_000,
                                                           refine_budget=400_000)
                if surf.n_cells > 0 and self.SM_NAME in surf.point_data:
                    w = np.asarray(surf.point_data[self.SM_NAME], dtype=np.float64)
                    if np.isfinite(w).mean() > 0.7:
                        self._sm_flaeche_art = "cad"
                        return surf
        except Exception as e:                               # noqa: BLE001 – Voxelfläche als Rückfall
            print(f"Submodell: CAD-Fläche nicht möglich ({e}) – Voxelfläche")
        self._sm_flaeche_art = "voxel"
        return sv.extract_surface()

    def _submodell_baum_doppelklick(self, index):
        d = str(self.eval_model.itemFromIndex(index.siblingAtColumn(0)).data()) if index.isValid() else ""
        if d.startswith("submodell_vergleich_"):
            self._submodell_vergleich(int(d.rsplit("_", 1)[1]))
        elif d.startswith("submodell_"):
            self._submodell_vergleich(int(d.rsplit("_", 1)[1]))

    def _submodell_sichtbar(self):
        """Submodell-Einträge, deren Haken an ist."""
        from PySide6.QtCore import Qt
        out = []
        for s in getattr(self, "submodelle", []):
            for row in range(self.eval_model.rowCount()):
                it = self.eval_model.item(row)
                if it is not None and it.data() == s["key"] and it.checkState() == Qt.Checked:
                    out.append(s)
        return out

    def _submodell_blass(self):
        """Gesamtmodell blass, solange ein Submodell-Ergebnis zu sehen ist (Auswertung, Haken an), sonst Deckkraft des Schiebers."""
        res = self.actors.get("results", [])
        if not res:
            return
        norm = self.slider_results.value() / 10.0
        sichtbar = self.tabs.currentIndex() == 1 and bool(self._submodell_sichtbar())
        platzieren = self.tabs.currentIndex() == 1 and bool(getattr(self, "_sm_platzieren", False))
        res[0].GetProperty().SetOpacity(min(norm, GESAMT_BLASS) if sichtbar
                                        else min(norm, self.SM_PLATZIEREN_OPAK) if platzieren else norm)
        if hasattr(self, "_update_minmax_markers") and self.minmax_btn.isChecked():     # Max/Min: vom sichtbaren Submodell
            self._update_minmax_markers()

    def _submodell_skala(self):
        """U02: Gesamtmodell und sichtbare Submodelle zeigen Von-Mises mit **einer** Skala und **einer** Legende (gemeinsamer
        Bereich: unten wie das Gesamtmodell, oben das größere der beiden Maxima), damit gleiche Farben gleiche Spannungen
        bedeuten. Zeigt das Gesamtmodell eine andere Größe oder liegt kein Submodell vor, gilt wieder die eigene Skala
        (Submodell: 0 … eigenes Maximum, eigene Legende)."""
        res = self.actors.get("results") or []
        liste = getattr(self, "submodelle", [])
        if not res or not hasattr(self, "active_scalar"):
            return
        sichtbar = [s for s in self._submodell_sichtbar() if self.actors.get(s["key"])] if self.tabs.currentIndex() == 1 else []
        gemeinsam = bool(sichtbar) and self.active_scalar == self.SM_NAME
        mapper = res[0].mapper
        anz = UN.feld_anzeigename(self.active_scalar)
        if self.use_custom_clim.isChecked():
            lo, hi = float(self.clim_min.value()), float(self.clim_max.value())
        else:
            try:
                lo, hi = FF.farbbereich(self.active_scalar) or mapper.dataset.get_data_range(anz)
            except Exception:                                # noqa: BLE001 – Feld nicht in der Fläche: Skala unverändert
                return
            if gemeinsam:
                hi = max(float(hi), max(float(np.nanmax(s["vm"])) * s["fak"] for s in sichtbar))
        if gemeinsam or getattr(self, "_sm_skala_erweitert", False):
            mapper.scalar_range = (lo, hi)
            self._sync_clim_fields((lo, hi))
        self._sm_skala_erweitert = gemeinsam
        lut = mapper.lookup_table
        for s in liste:
            akt = (self.actors.get(s["key"]) or [None])[0]
            if akt is None:
                continue
            if gemeinsam:
                akt.mapper.scalar_range = (lo, hi)
                akt.mapper.lookup_table.cmap = self.cmap_name
                akt.mapper.lookup_table.below_range_color = lut.below_range_color
                akt.mapper.lookup_table.above_range_color = lut.above_range_color
            else:
                akt.mapper.scalar_range = (0.0, float(np.nanmax(s["vm"])) * s["fak"])
            if gemeinsam and s.get("bar"):                   # eine Legende: die des Gesamtmodells
                try:
                    self.plotter.remove_scalar_bar(s["titel"])
                except Exception:                            # noqa: BLE001
                    pass
                s["bar"] = False
            elif not gemeinsam and not s.get("bar"):
                try:
                    self.plotter.add_scalar_bar(title=s["titel"], mapper=akt.mapper, vertical=False, position_x=0.35, position_y=0.17,
                                                width=0.4, height=0.07)
                    s["bar"] = True
                except Exception:                            # noqa: BLE001
                    pass
        self.plotter.render()

    def _submodell_sichtbarkeit(self):
        """Nach Tabwechsel: Submodell-Actors nur in der Auswertung und mit Haken."""
        sicht = {s["key"] for s in self._submodell_sichtbar()}
        for s in getattr(self, "submodelle", []):
            for a in self.actors.get(s["key"], []):
                a.SetVisibility(self.tabs.currentIndex() == 1 and s["key"] in sicht)
            it = s.get("netz_item")
            for a in self.actors.get(s.get("netz_key") or "", []):
                a.SetVisibility(self.tabs.currentIndex() == 1 and s["key"] in sicht and it is not None and it.checkState() == Qt.Checked)
        self._submodell_blass()
        self._submodell_skala()

    def _submodell_alle_entfernen(self):
        """Alle Submodell-Ergebnisse verwerfen (Gesamtergebnis ungültig / neues Modell)."""
        for s in getattr(self, "submodelle", []):
            for a in self.actors.pop(s["key"], []) + self.actors.pop(s.get("netz_key") or "", []):
                self.plotter.remove_actor(a)
            try:
                self.plotter.remove_scalar_bar(s["titel"])
            except Exception:                                # noqa: BLE001
                pass
        self.submodelle = []
        self._submodell_skala()
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if str(self.eval_model.item(row).data()).startswith("submodell_"):
                self.eval_model.removeRow(row)

    # ------------------------------------------------------------------ Vergleich Grob/Fein (Maximum, Pfad)
    def _submodell_vergleichswerte(self, s, n=200):
        """Vergleich Gesamtmodell (grob) gegen Submodell (fein) im Kasten: größte Von-Mises-Spannung beider und ein Pfad vom Ort
        des Submodell-Maximums durch die Kastenmitte bis zur gegenüberliegenden Kastenwand. Rückgabe dict(max_grob, max_fein,
        ort, weg, grob, fein, p0, p1) in Rahmenkoordinaten, mm, MPa."""
        from src.physics.field_mapping import VoxelFieldMapper
        out = s["out"]
        sv = out["voxel_mesh"]
        box = np.asarray(out["box_rahmen"], dtype=np.float64).reshape(3, 2)
        vox = self.actors["voxel"][0].mapper.GetInput()
        if self.SM_NAME not in vox.point_data:
            raise ValueError("Das Gesamtergebnis hat keine Von-Mises-Spannung als Knotenfeld")
        P = np.asarray(vox.points, dtype=np.float64)
        drin = np.all((P >= box[:, 0] - 1e-9) & (P <= box[:, 1] + 1e-9), axis=1)
        vg = np.asarray(vox.point_data[self.SM_NAME], dtype=np.float64)
        max_grob = float(np.nanmax(vg[drin])) if drin.any() else float("nan")
        vf = s["vm"]
        i = int(np.nanargmax(vf))
        p0 = np.asarray(sv.points, dtype=np.float64)[i]
        c = box.mean(axis=1)
        d = c - p0
        if np.linalg.norm(d) < 1e-9 * max(float(np.ptp(box, axis=1).max()), 1.0):
            d = np.array([1.0, 0.0, 0.0])
        d = d / np.linalg.norm(d)
        # Austritt der Geraden p0 + t·d aus dem Kasten
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(d > 0, (box[:, 1] - p0) / d, np.where(d < 0, (box[:, 0] - p0) / d, np.inf))
        p1 = p0 + float(np.min(t)) * d
        q = p0[None, :] + np.linspace(0.0, 1.0, int(n))[:, None] * (p1 - p0)[None, :]
        weg = np.linspace(0.0, 1.0, int(n)) * float(np.linalg.norm(p1 - p0))
        fein = VoxelFieldMapper(sv).interpolate(q, {"v": vf})["v"]
        _, grob, _ = self.path_values(p0, p1, n=int(n), name=self.SM_NAME)
        return {"max_grob": max_grob, "max_fein": float(np.nanmax(vf)), "ort": p0, "weg": weg,
                "grob": np.asarray(grob, dtype=np.float64), "fein": np.asarray(fein, dtype=np.float64), "p0": p0, "p1": p1}

    def _submodell_vergleich(self, nr):
        """Fenster: Maximum und Pfad Grob/Fein. Rückgabe das Fenster (nicht modal)."""
        from src.ui.diagramm import Diagramm, titel, weg_titel
        s = next((x for x in getattr(self, "submodelle", []) if x["nr"] == nr), None)
        if s is None:
            return None
        try:
            v = self._submodell_vergleichswerte(s)
        except Exception as e:                               # noqa: BLE001
            QMessageBox.warning(self, "Submodell", f"Vergleich nicht möglich: {e}")
            return None
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Submodell {nr}: Vergleich Grob/Fein")
        dlg.setModal(False)
        dlg.resize(720, 520)
        lay = QVBoxLayout(dlg)
        ab = (v["max_fein"] / v["max_grob"] - 1.0) * 100.0 if v["max_grob"] else float("nan")
        lay.addWidget(QLabel(
            f"<b>Größte Von-Mises-Spannung im Kasten</b><br>Gesamtmodell (grob): {ue(v['max_grob'], 'S')}<br>"
            f"Submodell (fein): {ue(v['max_fein'], 'S')}  ({ab:+.1f} % gegen grob)<br>"
            f"Pfad: vom Ort des Submodell-Maximums durch die Kastenmitte zur gegenüberliegenden Kastenwand, "
            f"Länge {ue(float(v['weg'][-1]), 'L', '.4g')}."))
        fl, fs = UN.faktor("L"), UN.feld_faktor(self.SM_NAME)
        dia = Diagramm(weg_titel(), titel("Von-Mises", "S"), legende=True, dateiname="submodell_vergleich")
        for name, y, farbe in (("Gesamtmodell (grob)", v["grob"], "#888888"), ("Submodell (fein)", v["fein"], "#d62728")):
            dia.linie(name, farbe, breite=2.0).setze(v["weg"] * fl, np.where(np.isfinite(y), y * fs, np.nan))
        lay.addWidget(dia, 1)
        dlg.diagramm = dia
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        bb.accepted.connect(dlg.accept)
        bb.clicked.connect(lambda *_: dlg.close())
        lay.addWidget(bb)
        dlg.vergleich = v
        self._sm_vergleich_dlg = dlg
        dlg.show()
        return dlg

    def run_submodel(self, box, resolution, name=None, save_variant=True, progress=None):
        """Submodell rechnen (src/physics/submodel.py) und – falls ein Projekt gespeichert ist – als Variante ablegen.
        progress: optionales Fortschrittsfenster (SolveProgress, vom Dialog gesetzt).
        Rückgabe: dict(parts, voxel_mesh, pitch, results, report, max_vm, variant, box_modell, box_rahmen)."""
        from src.physics.submodel import solve_submodel
        from src.postprocessing.result_snapshot import STRESS_TENSOR, STRAIN_TENSOR, DISP
        vox = self.actors["voxel"][0].mapper.GetInput()
        bcs = [b for b in self._mechanik_bcs() if b.get("type") != "gravity"]
        if self.gravity_checkbox.isChecked():
            try:
                bcs.append({"type": "gravity", "art": Art.SCHWERKRAFT,
                            "value": [float(self.grav_x.text()), float(self.grav_y.text()), float(self.grav_z.text())]})
            except ValueError:
                pass
        bcs = self._bcs_im_rahmen(bcs)                       # Werte im Modellsystem → Rahmen (F21)
        R_ = self._grid_R()
        box_modell = [float(v) for v in box]
        box = self._kasten_im_rahmen(box_modell)             # Submodell rechnet im Rahmen (achsparalleler Kasten dort)
        self.statusBar().showMessage("Submodell wird gerechnet …")
        QApplication.processEvents()
        if progress is not None:
            progress.stage("Kasten ausschneiden und vernetzen")
        out = solve_submodel(self.cad_parts, box, resolution, bcs, self.material, vox,
                             self._disp_frame(), part_materials=self.part_materials,
                             face_to_polydata=face_to_polydata, face_hash=face_hash, progress=progress)
        out["box_modell"], out["box_rahmen"] = box_modell, box
        r = out["results"]
        sv = out["voxel_mesh"]
        sv.point_data[DISP] = np.asarray(r["displacements"]).reshape(-1, 3)
        for key, nm in zip(("xx", "yy", "zz", "xy", "yz", "xz"), STRESS_TENSOR):
            sv.point_data[nm] = np.asarray(r[f"nodal_stress_{key}"])
        for key, nm in zip(("xx", "yy", "zz", "xy", "yz", "xz"), STRAIN_TENSOR):
            sv.point_data[nm] = np.asarray(r[f"nodal_strain_{key}"])
        out["max_vm"] = float(np.nanmax(r["nodal_stress_vm"]))
        out["variant"] = None
        if save_variant and self.project_file:
            import os
            from src.postprocessing.result_snapshot import ResultStore, project_store_dir
            store = ResultStore(project_store_dir(self.project_file))
            vname = name or f"Submodell {len(store.list()) + 1}"
            setup = self._collect_project_data(os.path.basename(self.cad_path))
            setup["submodel"] = {"box": [float(v) for v in box], "resolution": int(resolution), "report": out["report"]}
            materials = [(float(self._part_material(p["source"])["E"]), float(self._part_material(p["source"])["nu"]))
                         for p in out["parts"]]
            store.add(None, vname, E=float(self.material["E"]), nu=float(self.material["nu"]), setup=setup,
                      model_file=self.cad_path, voxel_mesh=sv, part_meshes=[p["mesh"] for p in out["parts"]],
                      materials=materials, pitch=float(np.max(out["pitch"])),
                      extra_meta=({"grid_R": R_.tolist()} if not GF.ist_einheit(R_) else None))
            out["variant"] = vname
        GF.ergebnis_ins_modell(r, R_)                        # Ergebnis des Submodells ins Modellsystem (nach der Ablage)
        # Anzeigenamen im Voxelnetz ebenso ins Modellsystem (v4.2.17): vorher Rahmenwerte neben Modellwerten der
        # Solver-Schlüssel; die abgelegte Variante blieb im Rahmen (meta grid_R), nur die Rückgabe wird gedreht
        from src.postprocessing.result_snapshot import komponenten_ins_modell
        komponenten_ins_modell(sv.point_data, R_)
        self.statusBar().showMessage(f"Submodell: {sv.n_cells} Voxel, max. Von-Mises {ue(out['max_vm'], 'S')}"
                                     + (f" – Variante „{out['variant']}“" if out["variant"] else ""))
        self.last_submodel = out
        return out
