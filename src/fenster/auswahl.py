"""Auswahl per Linksklick im Hauptfenster (B1): wie im STL-Fenster wählt ein Klick ohne Ziehen (≤ 4 Pixel) eine Fläche, ein
zweiter Klick auf eine gewählte Fläche wählt sie ab, Strg-Klick erweitert, ein Doppelklick wählt die Flächenkette
(tangential anschließende Rundungen gleichen Querschnittsradius, `stl_import.flaechenkette`). Ziehen dreht weiter die Kamera.
Vorrang behalten Schnitt-Werkzeug und Farbskala (ihr Druck wird nicht als Klick gewertet); im Mess-, Pfad- und Sondenmodus
geht der Klick wie früher der Rechtsklick an `on_pick`. Der Rechtsklick (Kontextmenü, U8) bleibt unverändert.
Dazu die Vorschau-Marke beim Messen: Art des Fangpunkts unter dem Zeiger (Ecke, Kantenmitte, Kreismitte, Kante, Fläche).
Eingehängt über `ErgebnisMixin._install_interaction_observers`; wörtlich neu, `CustomStyle` bleibt in geometrie.py."""
import numpy as np
import vtk

from PySide6.QtCore import QTimer

KLICK_PX = 4                       # Klick ohne Ziehen: Summe der Verschiebung in Pixeln
PICK_TOL_EXAKT = 0.0               # FW1: Setup – nur die Fläche genau unter dem Zeiger (vorher 0,005 = ~7 Pixel: nähere Nachbarflächen stahlen den Klick)
PICK_TOL_NOTFALL = 0.002           # FW1: trifft der Strahl nichts (Klick knapp neben einer dünnen Fläche): ~3 Pixel Spielraum
FARBE_FANG = (0.05, 0.7, 0.2)


class AuswahlMixin:
    def _linksklick_einrichten(self, style):
        """Beobachter am Interaktionsstil: Priorität 10, damit sie vor den Stilbehandlern laufen."""
        style.AddObserver("LeftButtonPressEvent", self._lk_druck, 10.0)
        style.AddObserver("LeftButtonReleaseEvent", self._lk_los, 10.0)
        style.AddObserver("MouseMoveEvent", self._lk_bewegt, 10.0)
        self._lk = None
        if not getattr(self, "_lk_verbunden", False):
            self._lk_verbunden = True
            self.measure_btn.toggled.connect(lambda on: None if on else self._fang_vorschau_aus())

    def _lk_druck(self, obj, ev):
        x, y = obj.GetInteractor().GetEventPosition()
        self._lk = (x, y, obj.GetInteractor().GetRepeatCount(), bool(self._scalar_bar_hit(x, y)))

    def _lk_los(self, obj, ev):
        lk, self._lk = getattr(self, "_lk", None), None
        if lk is None or lk[3]:
            return
        gz = getattr(self, "clip_gizmo", None)
        if gz is not None and gz.dragging:                       # Schnitt-Werkzeug hat Vorrang
            return
        iren = obj.GetInteractor()
        x, y = iren.GetEventPosition()
        if abs(x - lk[0]) + abs(y - lk[1]) > KLICK_PX:           # gezogen: die Kamera hat sich gedreht
            return
        self.klick_links(x, y, wiederholt=lk[2] > 0, strg=bool(iren.GetControlKey()))

    def _lk_bewegt(self, obj, ev):
        if not (self.measure_btn.isChecked() or getattr(self, "_punktwahl", None)) or obj.GetState() != 0 or not self.cad_parts:
            return
        if getattr(self, "_fang_timer", None) is None:
            self._fang_timer = QTimer(self)
            self._fang_timer.setSingleShot(True)
            self._fang_timer.timeout.connect(self._fang_vorschau_zeigen)
        self._fang_pos = tuple(obj.GetInteractor().GetEventPosition())
        self._fang_timer.start(30)

    # ------------------------------------------------------------------------------------------------ Wahl
    def _cad_picker(self, x, y):
        """FW1 (N14): Picker über die CAD-Flächen des Setups nach dem Bildpunkt (x, y) ausgerichtet → vtkCellPicker mit Treffer
        oder None. Zuerst ohne Toleranz: der Zeiger meint die Fläche, die genau unter ihm sichtbar ist. Mit 0,005 (~7 Pixel bei
        1400 Pixel Bilddiagonale) nahm der Strahl die jeweils NÄHERE Fläche im Umkreis – kleine Bohrungswände (Ø 6 mm sind in der
        Gesamtansicht ~9 Pixel breit) und Flächen neben größeren waren kaum zu treffen. Erst wenn der Strahl nichts trifft, kommt
        eine kleine Toleranz als Spielraum für sehr dünne Flächen."""
        for tol in (PICK_TOL_EXAKT, PICK_TOL_NOTFALL):
            picker = vtk.vtkCellPicker()
            picker.SetTolerance(tol)
            picker.PickFromListOn()
            for act in self.actors.get("cad", []):
                picker.AddPickList(act)
            if self.cad_parts:
                for loc in self._face_index()[-1]:                # Zell-Locator: sonst prüft der Picker jedes Dreieck
                    picker.AddLocator(loc)
            picker.Pick(x, y, 0, self.plotter.renderer)
            pt = picker.GetPickPosition()
            if picker.GetCellId() >= 0 and pt and tuple(pt) != (0.0, 0.0, 0.0):
                return picker
        return None

    def _pick_punkt(self, x, y):
        """Punkt auf dem Modell unter dem Bildpunkt (CAD-Fläche im Setup, Ergebnisfläche in der Auswertung) oder None."""
        if self.tabs.currentIndex() != 1:
            picker = self._cad_picker(x, y)
            if picker is None:
                return None
            pt = self._ohne_versatz(picker.GetPickPosition(), picker.GetActor())      # Explosion im Setup: Punkt am Original (B2)
            self._pick_treffer = None
            try:                                           # getroffene Fläche aus dem Anzeigenetz (wie die Hover-Hervorhebung)
                teil = self._teil_des_actors(picker.GetActor())
                netze = self._face_index()[0]
                if teil is not None and teil < len(netze) and netze[teil] is not None:
                    fi = netze[teil].flaeche_an(pt)
                    if fi is not None:
                        self._pick_treffer = (tuple(float(c) for c in pt), teil, fi)
            except Exception:
                self._pick_treffer = None
            return pt
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.005)
        picker.PickFromListOn()
        for act in self.actors.get("results", []):
            picker.AddPickList(act)
        if self.clip_action_btn.isChecked() and getattr(self, "slice_clip_actor", None) is not None:
            picker.AddPickList(self.slice_clip_actor)
        if self.clip_action_btn.isChecked() and getattr(self, "_si_akt", None) is not None:      # SI1: Schnitt der Stellung
            picker.AddPickList(self._si_akt)
        picker.Pick(x, y, 0, self.plotter.renderer)
        pt = picker.GetPickPosition()
        if picker.GetCellId() < 0 or not pt or tuple(pt) == (0.0, 0.0, 0.0):
            return None
        return pt

    def klick_links(self, x, y, wiederholt=False, strg=False):
        """Linksklick ohne Ziehen auf Bildpunkt (x, y). Rückgabe: gewählter Punkt oder None."""
        if not self.cad_parts:
            return None
        punkt = self._pick_punkt(x, y)
        if punkt is None:
            return None
        auswertung = self.tabs.currentIndex() == 1
        modus = self.measure_btn.isChecked() or bool(getattr(self, "_punktwahl", None)) or (auswertung and (
            (getattr(self, "path_btn", None) is not None and self.path_btn.isChecked())
            or (getattr(self, "point_inspector_btn", None) is not None and self.point_inspector_btn.isChecked())))
        if modus:                                                # Messen, Pfad, Sonde: wie früher der Rechtsklick
            self._fang_vorschau_aus()
            self.on_pick(punkt)
        elif not auswertung:
            self._process_pick(punkt, strg, umschalten=True, kette=wiederholt)
        return punkt

    # ------------------------------------------------------------------------------------------------ Punktwahl (VK1)
    def _punktwahl_starten(self, text, callback, art="punkt"):
        """VK1 (N13): der nächste Klick ins 3D-Bild wählt einen Punkt (rastet an Ecke, Kreismitte, Kantenmitte ein) oder eine Kante
        und ruft `callback(ergebnis)` auf: {"punkt": Rahmenpunkt, "art": Fangart} bzw. {"kante": build123d-Kante, "punkt": …}.
        Danach ist der Modus aus. Ein Klick ins Leere oder neben jede Kante lässt ihn an (Hinweis in der Statuszeile)."""
        self._punktwahl = {"text": text, "callback": callback, "art": art}
        wo = "Kante" if art == "kante" else "Punkt (Ecke, Kreismitte und Kantenmitte rasten ein)"
        self.statusBar().showMessage(f"{text}: {wo} im 3D-Bild anklicken.")

    def _punktwahl_beenden(self):
        if getattr(self, "_punktwahl", None):
            self._punktwahl = None
            self._fang_vorschau_aus()

    def _punktwahl_verarbeiten(self, punkt):
        """Klickpunkt (Rahmen) für die laufende Punktwahl auswerten. True = der Klick gehörte der Punktwahl."""
        pw = getattr(self, "_punktwahl", None)
        if not pw:
            return False
        p = np.asarray(punkt, dtype=np.float64)
        if pw["art"] == "kante":
            fg = self._fang_suche(p, nur_kante=True)
            if fg is None:
                self.statusBar().showMessage(f"{pw['text']}: dort liegt keine Kante – näher an die Kante klicken.")
                return True
            res = {"kante": fg.kante, "punkt": np.asarray(fg.punkt, dtype=np.float64), "art": "kante"}
        else:
            fg = self._fang_suche(p)
            res = {"punkt": np.asarray(fg.punkt if fg is not None else p, dtype=np.float64),
                   "art": fg.art if fg is not None else "flaeche"}
        self._punktwahl_beenden()
        self.statusBar().showMessage(f"{pw['text']} gewählt.")
        pw["callback"](res)
        return True

    # ------------------------------------------------------------------------------------------------ Vorschau
    def _fang_vorschau_aus(self):
        an = getattr(self, "_fang_anzeige", None)
        if an is not None and (an.fangmarken or an.texte):
            an.leeren()
            self.plotter.render()

    def _fang_vorschau_zeigen(self):
        """Vorschau-Marke mit Art des Fangpunkts an der Zeigerposition (nur wenn die nächste Wahl ein Punkt oder eine Kante ist)."""
        import src.postprocessing.measure as M
        from src.fenster.messmarken import Anzeige2D
        pw = getattr(self, "_punktwahl", None)
        if not (self.measure_btn.isChecked() or pw) or not self.cad_parts:
            return
        if pw:                                                   # VK1: Punkt oder Kante für die Kraftrichtung
            art_next = pw["art"]
        else:
            folge = dict((a[0], a[2]) for a in M.ARTEN)[self.measure_mode]
            art_next = folge[min(len(self._measure_sel), len(folge) - 1)]
        if art_next not in ("punkt", "kante"):
            self._fang_vorschau_aus()
            return
        pt = self._pick_punkt(*self._fang_pos)
        if pt is None:
            self._fang_vorschau_aus()
            return
        p = self._undeformed_point(pt) if self.tabs.currentIndex() == 1 else np.asarray(pt, dtype=np.float64)
        fg = self._fang_suche(p, nur_kante=(art_next == "kante"))
        art, ort = (fg.art, fg.punkt) if fg is not None else ("flaeche", p)
        if art_next == "kante" and fg is None:
            self._fang_vorschau_aus()
            return
        an = getattr(self, "_fang_anzeige", None)
        if an is None:
            an = self._fang_anzeige = Anzeige2D(self.plotter.renderer, skala=self._mess_skala())
            for a in (an.a_linie, an.a_flaeche):
                self.plotter.renderer.AddViewProp(a)
        an.leeren()
        an.fangmarke(ort, art, FARBE_FANG)
        ta = an.text(ort, M.FANG_NAMEN[art], versatz_px=-24.0, farbe=FARBE_FANG)
        self.plotter.renderer.AddViewProp(ta)
        an.neu()
        self._fang_art = art
        self.plotter.render()
