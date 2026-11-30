"""
Python-Schnittstelle (ab v3.11.0, Roadmap I5.1 – dokumentation/37_python_schnittstelle.md).

Projekte ohne Fenster rechnen, z. B. Variantenrechnungen über Nacht. Gerechnet wird über das echte Programm
(`MainWindow`, unsichtbar) – Ergebnisse sind dieselben wie im GUI.

    from src.fem_api import Projekt
    p = Projekt("mein_projekt.json")
    for F in (500, 1000, 2000):
        p.setze_wert("Kraft", [0, 0, -F])          # Randbedingung über Text oder Index wählen
        e = p.loese(voxel=2_000_000)                 # Auflösung als Voxelzahl (oder aufloesung=Kante)
        print(F, e.maximum("Spannung Von-Mises (MPa)"), e.zusammenfassung())
        e.speichere_variante(f"F = {F} N")

Bewusst ohne Makrorekorder (Roadmap I5.1): die Schnittstelle deckt Laden, Werte ändern, Lösen, Auswerten und
Speichern ab.
"""
import contextlib
import os
import sys
import time

import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _app():
    """QApplication (ohne Bildschirm, falls noch keine läuft)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication(sys.argv[:1])
    return app


class Abgebrochen(RuntimeError):
    """Die Rechnung wurde über das Abbruch-Flag beendet (`Projekt.loese(abbruch=…)`); es gibt kein Ergebnis."""


class Ergebnis:
    """Ergebnis einer Rechnung: Felder an Punkten, Extremwerte, Schnittkräfte, Zusammenfassung."""

    def __init__(self, projekt, dauer):
        self._p = projekt
        w = projekt._w
        self.daten = w._voll_ergebnis(w.computed_results) or {}      # immer das Ergebnis des letzten Schritts (Anzeige kann Schritt k zeigen)
        self._vox = w.actors["voxel"][0].mapper.GetInput()
        self.dauer = dauer
        self._mapper = None
        # Gitterausrichtung (F21): Punkte, die der Nutzer übergibt oder erhält, stehen im Modellsystem (CAD); das Netz und
        # die Geometrie liegen im Rahmen R (x' = R·x), Komponenten der Ergebnisse stehen schon im Modellsystem.
        self._R = np.asarray(w._grid_R(), dtype=float)

    def _in_rahmen(self, P):
        return np.asarray(P, dtype=np.float64) @ self._R.T

    def _ins_modell(self, P):
        return np.asarray(P, dtype=np.float64) @ self._R

    # ------------------------------------------------------------------ Felder
    @property
    def felder(self):
        """Namen der Knotenfelder (wie in der Ergebnisart-Auswahl, z. B. „Spannung Von-Mises (MPa)“)."""
        self._sync()
        return [n for n in self._vox.point_data.keys() if not n.startswith("_")]

    def _sync(self):
        """Knotenfelder wie in der Anzeige ins Voxelnetz schreiben (die Anzeige wird ohne Fenster nicht aufgebaut)."""
        w = self._p._w
        if "Spannung Von-Mises (MPa)" not in self._vox.point_data:
            w.update_results_visualization()

    def feld(self, name):
        self._sync()
        if name not in self._vox.point_data:
            raise KeyError(f"Feld „{name}“ nicht vorhanden – verfügbar: {', '.join(self.felder)}")
        a = np.asarray(self._vox.point_data[name])
        if name == "Verschiebung" and a.ndim == 2 and a.shape[1] == 3:        # Verformungsvektor liegt im Rahmen
            a = self._ins_modell(a)
        return a

    def werte_an(self, punkte, name="Spannung Von-Mises (MPa)"):
        """Werte an beliebigen Punkten (n, 3) mit den FE-Ansatzfunktionen; außerhalb des Materials NaN."""
        from src.physics.field_mapping import VoxelFieldMapper
        if self._mapper is None:
            self._mapper = VoxelFieldMapper(self._vox)
        P = self._in_rahmen(np.atleast_2d(np.asarray(punkte, dtype=np.float64)))
        return self._mapper.interpolate(P, {"v": self.feld(name)})["v"]

    def maximum(self, name="Spannung Von-Mises (MPa)"):
        """(Wert, Punkt) des größten Werts auf der Ergebnisfläche (CAD-Oberfläche wie in der Anzeige), sonst Knoten."""
        return self._extrem(name, np.nanargmax)

    def minimum(self, name="Spannung Von-Mises (MPa)"):
        return self._extrem(name, np.nanargmin)

    def _extrem(self, name, fn):
        w = self._p._w
        surf = getattr(w, "result_surface", None)
        if surf is not None and name in surf.point_data:
            v = np.asarray(surf.point_data[name]); P = np.asarray(surf.points)
            cache = getattr(w, "_cad_result_cache", None)
            if cache is not None and cache.get("surf") is surf:
                P = np.asarray(cache["base"])                # unverformte Lage
        else:
            v = self.feld(name); P = np.asarray(self._vox.points)
        i = int(fn(v))
        return float(v[i]), [float(c) for c in self._ins_modell(P[i])]

    def schnittkraefte(self, ursprung, normale):
        """Schnittkräfte über eine Ebene (Kraft/Moment F, M = Wirkung des weggeschnittenen Teils hinter der Ebene auf den
        sichtbaren Teil auf der Seite der Normale, Moment um den Flächenschwerpunkt; N > 0 Zug, Q, M_b, M_t – dieselbe
        Konvention wie im Hauptfenster, Doku 14)."""
        from src.postprocessing.section_forces import section_forces
        from src.physics.field_mapping import VoxelFieldMapper
        w = self._p._w
        if self._mapper is None:
            self._mapper = VoxelFieldMapper(self._vox)
        from src.geometry import grid_frame as GF
        surf = w.cad_parts[0]["mesh"].copy()
        for p_ in w.cad_parts[1:]:
            surf += p_["mesh"]
        # Ebene (Modellsystem) → Rahmen, Rechnung im Rahmen mit den Originalfeldern, Vektoren zurück ins Modellsystem
        sf = section_forces(surf, self._R @ np.asarray(normale, dtype=np.float64), self._in_rahmen(ursprung),
                            float(w.pitch or 1.0), self._mapper, GF.ergebnis_im_rahmen(self.daten),
                            part_meshes=[p_["mesh"] for p_ in w.cad_parts], voxel_points=np.asarray(self._vox.points))
        return GF.schnittkraefte_ins_modell(sf, self._R)

    # ------------------------------------------------------------------ Lastschritte (L2b, Doku 48)
    @property
    def schritte(self):
        """Zahl der Lastschritte N dieser Rechnung (1 ohne Schraubenvorspannung/Schrittangaben). `daten` und alle Felder
        dieses Objekts gehören zum letzten Schritt N."""
        return 1 + len(self.daten.get("schritte") or [])

    @property
    def nummer(self):
        """Nummer des Lastschritts, zu dem dieses Ergebnis gehört (bei der Rechnung selbst: N)."""
        return self.schritte

    def schritt(self, k):
        """Ergebnis des Lastschritts k (1…N): Objekt mit denselben Methoden wie dieses (feld, werte_an, maximum, minimum,
        schnittkraefte, zusammenfassung, schraubenkraefte, kontakt). Schritt N ist dieses Ergebnis selbst. Die Felder eines
        früheren Schritts werden beim ersten Zugriff aufgebaut und gehalten; bericht, hinweise, submodell und
        speichere_variante gelten nur für den letzten Schritt."""
        k = int(k)
        n = self.schritte
        if not 1 <= k <= n:
            raise IndexError(f"Lastschritt {k} nicht vorhanden – die Rechnung hat {n} Schritt(e) (1 … {n})")
        if k == n:
            return self
        return SchrittErgebnis(self._p, self, k)

    @property
    def schraubenkraefte(self):
        """Kraft je Schraube (N) in diesem Schritt; leer ohne Schrauben."""
        return [float(f) for f in (self.daten.get("bolt_forces") or [])]

    @property
    def kontakt(self):
        """Kontaktzusammenfassung je Kontaktdefinition (index, type, normal_force, friction_force, closed_area, sliding_area,
        max_pressure …) in diesem Schritt; leer ohne Kontakt."""
        return [dict(r) for r in ((self.daten.get("contact") or {}).get("summary") or [])]

    def submodell(self, kasten, aufloesung=64, name=None, als_variante=False):
        """Submodell um eine Kerbe (Kasten [xmin, xmax, ymin, ymax, zmin, zmax], Voxel entlang der längsten Kastenkante).
        Rückgabe: Submodell-Ergebnis mit werte_an(punkte, feld) und maximum(feld) (Doku 38)."""
        out = self._p._w.run_submodel(kasten, aufloesung, name=name, save_variant=als_variante)   # Kasten: Modellsystem
        return SubmodellErgebnis(out, self._R)

    def hinweise(self):
        """Hinweise zum Ergebnis wie im Auswertungsbaum (Art, Stufe, Titel, Text)."""
        w = self._p._w
        try:
            w._update_result_warnings()
        except Exception:
            pass
        return [{k: x.get(k) for k in ("kind", "level", "title", "text")} for x in (getattr(w, "result_warnings", None) or [])]

    def zusammenfassung(self):
        d = self.daten
        vm = d.get("nodal_stress_vm")
        u = d.get("displacements")
        out = {"konvergiert": bool(d.get("converged")), "iterationen": int(d.get("iterations") or 0),
               "voxel": int(self._vox.n_cells), "dauer_s": round(self.dauer, 2),
               "max_von_mises_knoten_MPa": float(np.nanmax(vm)) if vm is not None and len(vm) else None,
               "max_verschiebung_mm": float(np.nanmax(np.linalg.norm(u, axis=1))) if u is not None and len(u) else None}
        if self.schritte > 1:
            out["schritte"], out["schritt"] = self.schritte, self.nummer
        if d.get("contact"):
            out["kontakte"] = [{k: r.get(k) for k in ("index", "normal_force", "friction_force", "max_pressure")}
                               for r in d["contact"].get("summary", [])]
        if d.get("bolt_forces"):
            out["schraubenkraefte_N"] = [float(f) for f in d["bolt_forces"]]
        return out

    def bericht(self, pfad, groessen=None, lastfaelle=None, nahaufnahmen=True, verformung="wahr"):
        """Rechenbericht als PDF (Doku 49) mit dem Ergebnis dieser Rechnung; daneben `<Name>.html` mit eingebetteten Bildern. Ohne Angaben:
        Standardbericht für den angezeigten Lastfall. Angepasster Bericht, sobald `groessen` oder `lastfaelle` gegeben ist: `groessen` =
        Namen wie in der Ergebnisart-Auswahl (z. B. "Dehnung Von-Mises (%)"; „Verschiebung (mm)“ ist immer dabei), `lastfaelle` = Nummern
        (None = alle), `nahaufnahmen` = je Größe Übersicht mit Rahmen und Nahaufnahmen der schlimmsten Stellen, `verformung` = "wahr"
        (Standard: wahre Verformung, nicht überhöht), "auto" (Überhöhung nach Modellgröße), "fenster" oder ein Faktor. Rückgabe: dict pdf, html, seiten, dauer_s, groesse_b, bilder.
        Veraltetes Ergebnis → BerichtFehler (kein Bericht)."""
        from src.postprocessing import bericht as B
        if groessen is None and lastfaelle is None:
            return B.erstelle(self._p._w, os.path.abspath(pfad))
        return B.erstelle_benutzer(self._p._w, os.path.abspath(pfad), groessen=groessen, lastfaelle=lastfaelle,
                                   nahaufnahmen=nahaufnahmen, verformung=verformung)

    def speichere_variante(self, name):
        """Ergebnis als Variante im Projektordner ablegen (wie „Zwischenspeichern“)."""
        w = self._p._w
        from PySide6.QtWidgets import QInputDialog
        orig = QInputDialog.getText
        QInputDialog.getText = staticmethod(lambda *a, **k: (str(name), True))
        try:
            w.on_save_snapshot()
        finally:
            QInputDialog.getText = orig
        return name


class SchrittErgebnis(Ergebnis):
    """Ergebnis eines früheren Lastschritts k < N (Doku 48): wie `Ergebnis`, aber mit den Daten dieses Schritts. Die Felder
    der Anzeige (Namen wie in der Ergebnisart-Auswahl) entstehen, indem das Fenster den Schritt kurz anzeigt und danach den
    letzten Schritt wiederherstellt; Namen der Solver-Felder („nodal_stress_vm“, „displacements“ …) gehen ohne Umweg.
    Extremwerte liegen an den Knoten (nicht auf der CAD-Oberfläche)."""

    def __init__(self, projekt, letzter, k):
        super().__init__(projekt, 0.0)
        from src.geometry import grid_frame as GF
        self._letzter, self._k, self._n = letzter, int(k), letzter.schritte
        self.daten = GF.ergebnis_ins_modell(letzter.daten["schritte"][self._k - 1], self._R)   # wie das Ergebnis im Modellsystem
        self.dauer = letzter.dauer
        self._felder_cache = None

    @property
    def schritte(self):
        return self._n

    @property
    def nummer(self):
        return self._k

    def _felder_dict(self):
        if self._felder_cache is None:
            w = self._p._w
            vorher = w.computed_results

            def zeige(res):
                w.computed_results = res
                w.computed_displacements = res["displacements"]
                w._result_version = getattr(w, "_result_version", 0) + 1
                w.update_results_visualization()
            try:
                zeige(self.daten)
                self._felder_cache = {n: np.array(self._vox.point_data[n]) for n in self._vox.point_data.keys()
                                      if not n.startswith("_")}
            finally:
                zeige(vorher)
        return self._felder_cache

    @property
    def felder(self):
        return list(self._felder_dict().keys())

    def feld(self, name):
        roh = self.daten.get(name)
        if isinstance(roh, np.ndarray) and roh.shape[:1] == (self._vox.n_points,):
            return np.asarray(roh)
        f = self._felder_dict()
        if name not in f:
            raise KeyError(f"Feld „{name}“ nicht vorhanden – verfügbar: {', '.join(f)}")
        a = f[name]
        if name == "Verschiebung" and a.ndim == 2 and a.shape[1] == 3:
            a = self._ins_modell(a)
        return a

    def _extrem(self, name, fn):
        v = np.asarray(self.feld(name))
        P = np.asarray(self._vox.points)
        i = int(fn(v))
        return float(v[i]), [float(c) for c in self._ins_modell(P[i])]

    def _nur_letzter(self, *a, **k):
        raise NotImplementedError(f"Gilt nur für das Ergebnis der Rechnung (letzter Schritt {self._n}) – "
                                  f"Ergebnis.schritt({self._n}) bzw. das Ergebnis selbst verwenden.")
    bericht = hinweise = submodell = speichere_variante = _nur_letzter


class SubmodellErgebnis:
    """Ergebnis eines Submodells (Felder wie beim Solver: nodal_stress_xx … bzw. Anzeigenamen im Voxelnetz)."""

    def __init__(self, out, R=None):
        self.daten = out["results"]
        self.voxel_mesh = out["voxel_mesh"]
        self.bericht = out["report"]
        self.variante = out.get("variant")
        self._mapper = None
        self._R = np.eye(3) if R is None else np.asarray(R, dtype=float)       # Gitterausrichtung (F21)

    def werte_an(self, punkte, name="nodal_stress_vm"):
        from src.physics.field_mapping import VoxelFieldMapper
        if self._mapper is None:
            self._mapper = VoxelFieldMapper(self.voxel_mesh)
        # Solver-Schlüssel (self.daten) und Anzeigenamen (voxel_mesh) stehen beide im Modellsystem (ab v4.2.17); nur der
        # Verformungsvektor „Verschiebung“ des Netzes bleibt im Rahmen und wird hier gedreht
        v = self.daten[name] if name in self.daten else self.voxel_mesh.point_data[name]
        if name not in self.daten and name == "Verschiebung":
            from src.geometry import grid_frame as GF
            v = GF.vek_ins_modell(np.asarray(v, dtype=np.float64).reshape(-1, 3), self._R)
        P = np.atleast_2d(np.asarray(punkte, dtype=np.float64)) @ self._R.T       # Modellsystem → Rahmen
        return self._mapper.interpolate(P, {"v": np.asarray(v)})["v"]

    def maximum(self, name="nodal_stress_vm"):
        v = np.asarray(self.daten[name])
        i = int(np.nanargmax(v))
        return float(v[i]), [float(c) for c in (np.asarray(self.voxel_mesh.points[i], dtype=np.float64) @ self._R)]


class Projekt:
    """Ein gespeichertes Projekt (JSON) – ohne Fenster geladen."""

    def __init__(self, pfad, erlaube_grosses_netz=False):
        """erlaube_grosses_netz: GPU-Speicherwarnung („Trotzdem rechnen?“) mit Ja beantworten. Standard Nein →
        loese() meldet RuntimeError statt „out of memory“."""
        self.pfad = os.path.abspath(pfad)
        self._app = _app()
        import src.main as M
        self._M = M
        self.meldungen = []
        self.erlaube_grosses_netz = bool(erlaube_grosses_netz)
        # Qt-Ersetzungen gelten bis schliessen() (Kontextmanager; Rückbau auch bei Fehlern)
        self._qt = contextlib.ExitStack()
        try:
            self._qt.enter_context(self._qt_ersetzt())
            self._w = M.MainWindow()
            # Fehlerdialog (z. B. Modellprüfung „GPU-Speicher reicht nicht“) ist ein modales Fenster: ohne Bildschirm hinge
            # die Rechnung für immer (gefunden in der Konvergenzstudie, C1) – stattdessen als Meldung sammeln
            self._w._show_error_dialog = lambda titel, kurz, details="": self.meldungen.append(f"critical: {titel} {kurz}")
            self._w.on_load_project()
        except BaseException:
            self._qt.close()
            raise

    @contextlib.contextmanager
    def _qt_ersetzt(self):
        """Dialoge ohne Fenster beantworten (Meldungen sammeln, Projektdatei vorgeben); stellt die Originale wieder her."""
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        orig = [(QMessageBox, n, QMessageBox.__dict__[n]) for n in ("warning", "critical", "information", "question")]
        orig.append((QFileDialog, "getOpenFileName", QFileDialog.__dict__["getOpenFileName"]))

        def frage(*a, **k):
            titel = str(a[1]) if len(a) > 1 else ""
            if titel == "Sehr großes Voxelnetz":
                self.meldungen.append(f"Speicherwarnung: {a[2] if len(a) > 2 else ''}")
                return QMessageBox.Yes if self.erlaube_grosses_netz else QMessageBox.No
            return QMessageBox.Yes

        try:
            QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (self.pfad, ""))
            for n in ("warning", "critical", "information"):
                setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: self.meldungen.append(
                    f"{_n}: {a[1] if len(a) > 1 else ''} {a[2] if len(a) > 2 else ''}")))
            QMessageBox.question = staticmethod(frage)
            yield
        finally:
            for c, n, f in orig:
                setattr(c, n, f)

    # ------------------------------------------------------------------ Randbedingungen und Werkstoff
    @property
    def randbedingungen(self):
        return [{"index": i, "type": b["type"], "art": b["art"].value if b.get("art") is not None else None,
                 "subtype": b.get("subtype"), "value": b.get("value"),
                 "anzeige": b.get("display"), "key": b.get("key")} for i, b in enumerate(self._w.bcs)]

    def _bc(self, wahl):
        bcs = self._w.bcs
        if isinstance(wahl, int):
            return bcs[wahl]
        treffer = [b for b in bcs if b.get("art") is not None and str(wahl) == b["art"].value]   # feste Kennung (A1/M1)
        if not treffer:
            treffer = [b for b in bcs if str(wahl).lower() in f"{b.get('subtype', '')} {b.get('display', '')}".lower()]
        if len(treffer) != 1:
            raise KeyError(f"„{wahl}“ passt auf {len(treffer)} Randbedingungen – Index verwenden: "
                           + "; ".join(f"{i}: {b.get('display')}" for i, b in enumerate(bcs)))
        return treffer[0]

    def setze_wert(self, wahl, wert, **zusatz):
        """Wert einer Randbedingung ändern (Betrag oder Vektor; Zusatzwerte wie remote_point, cyl_lock)."""
        w, M = self._w, self._M
        bc = self._bc(wahl)
        extra = {k: bc[k] for k in M.EXTRA_BC_KEYS if bc.get(k) is not None}
        extra.update(zusatz)
        disp = M.bc_display_text(bc["type"], bc["subtype"], wert)
        w._apply_bc_to_selection(bc["type"], bc["subtype"], wert, disp, override_faces=bc["face_entries"],
                                 existing_key=bc["key"], torque_center=bc.get("torque_center"), extra=extra or None)
        return self

    def setze_material(self, bauteil=None, **werte):
        """Werkstoff (E, nu, rho, Re, alpha [1/K]) ändern, z. B. setze_material(E=70000, nu=0.33).
        bauteil=None: Standardwerkstoff und alle Bauteile mit eigenem Werkstoff; sonst nur ein Bauteil (Index oder Name)."""
        w = self._w
        neu = {k: float(v) for k, v in werte.items()}
        if bauteil is None:
            w.material.update(neu)
            for m in w.part_materials.values():
                m.update(neu)
            return self
        namen = w._part_names()
        if isinstance(bauteil, str):
            if bauteil not in namen:
                raise KeyError(f"Bauteil „{bauteil}“ unbekannt – verfügbar: {', '.join(namen)}")
            bauteil = namen.index(bauteil)
        bauteil = int(bauteil)
        if not 0 <= bauteil < len(namen):
            raise IndexError(f"Bauteil {bauteil} nicht vorhanden (0 … {len(namen) - 1})")
        w.part_materials[bauteil] = {**w._part_material(bauteil), **neu}
        return self

    def _bauteil_index(self, bauteil):
        namen = self._w._part_names()
        if isinstance(bauteil, str):
            if bauteil not in namen:
                raise KeyError(f"Bauteil „{bauteil}“ unbekannt – verfügbar: {', '.join(namen)}")
            return namen.index(bauteil)
        bauteil = int(bauteil)
        if not 0 <= bauteil < len(namen):
            raise IndexError(f"Bauteil {bauteil} nicht vorhanden (0 … {len(namen) - 1})")
        return bauteil

    def setze_temperatur(self, bauteil, dT, lastfall=None):
        """Temperaturänderung ΔT (K) gegenüber dem spannungsfreien Zustand (Wärmedehnung, Doku 47): bauteil = Index oder
        Name, None = alle Bauteile. Der Werkstoff braucht α (1/K), z. B. setze_material(alpha=1.2e-5).
        lastfall=None: in allen Lastfällen; sonst nur in diesem Lastfall (Tabelle wie bei Lasten: ΔT in diesem,
        0 in allen übrigen derzeit vorhandenen Lastfällen). Eine vorhandene Angabe für dasselbe Bauteil und denselben
        Lastfall wird ersetzt, dT = 0 entfernt sie."""
        from src.bc_arten import temperatur_bc
        w = self._w
        p = None if bauteil is None else self._bauteil_index(bauteil)
        key = f"temperatur_{'alle' if p is None else p}" + ("" if lastfall is None else f"_lf{int(lastfall)}")
        w.bcs[:] = [b for b in w.bcs if b.get("key") not in (key, "bc_" + key)]     # der Modellbaum setzt „bc_“ davor
        if float(dT) != 0.0:
            tab = None
            if lastfall is not None:
                k = int(lastfall)
                tab = {j: (float(dT) if j == k else 0.0) for j in range(1, max([k] + list(self.lastfaelle)) + 1)}
            w.bcs.append(temperatur_bc(p, dT, key=key, lastfaelle=tab))
        return self

    def setze_schritt(self, wahl, schritt=None, faktoren=None):
        """Lastschritte (Doku 48): wann wirkt eine Randbedingung? wahl wie bei setze_wert (Index oder Text).
        Schraubenvorspannung: schritt = Anziehschritt (ganze Zahl ≥ 1, Standard 1); danach bleibt die Schraube mit
        eingefrorener Verkürzung und folgt der Steifigkeit. Lasten, vorgegebene Verschiebungen, Schwerkraft,
        Temperaturänderung: faktoren = {Schritt: Faktor} (Wert × Faktor im Schritt, fehlender Schritt = 0, z. B.
        {1: 0.5, 2: 1.0}); schritt = k ist die Kurzform für {k: 1.0} (wirkt nur im Schritt k). Ohne Angabe
        (schritt und faktoren None) wird die Angabe entfernt: Standard 0 vor dem letzten, 1 im letzten Schritt. Lager gelten
        in allen Schritten und nehmen keine Angabe an. Ungültige Angaben → SchrittFehler (ValueError), die Randbedingung
        bleibt unverändert. Die Zahl der Schritte N ergibt sich aus den Angaben (größter Schritt; Schraube mit Last: 2)."""
        from src.bc_arten import Art, SchrittFehler, art_von_bc, pruefe_schritte
        if schritt is not None and faktoren is not None:
            raise ValueError("schritt und faktoren nicht zugleich angeben")
        bc = self._bc(wahl)
        alt = {k: bc[k] for k in ("schritt", "schritte") if k in bc}
        schraube = bc.get("type") == "force" and art_von_bc(bc) == Art.SCHRAUBE
        bc.pop("schritt", None)
        bc.pop("schritte", None)
        try:
            if schritt is not None:
                if schraube:
                    bc["schritt"] = int(schritt)
                else:
                    bc["schritte"] = {str(int(schritt)): 1.0}
            elif faktoren is not None:
                bc["schritte"] = {str(int(k)): (dict(v) if isinstance(v, dict) else float(v))     # dict: {"faktor", "frei"} (UA9/R5)
                                  for k, v in dict(faktoren).items()}
            pruefe_schritte(bc)
        except (SchrittFehler, TypeError, ValueError):
            bc.pop("schritt", None)
            bc.pop("schritte", None)
            bc.update(alt)
            raise
        self._w._mark_results_stale("Lastschritt geändert")
        return self

    # ------------------------------------------------------------------ Lösen
    @property
    def aufloesung(self):
        """Eingestellte Auflösung: Voxel entlang der längsten Kante des Modells."""
        return int(self._w.res_spinbox.value())

    def vorschau(self, aufloesung=None):
        """Voranschlag einer Rechnung vor dem Start (Modellprüfung, Doku 32 § 11): Voxelzahl, Kantenlänge, GPU-Bedarf
        und Dauer – ohne zu rechnen. aufloesung=None: die eingestellte. Rückgabe: dict aufloesung, voxel, kante_mm,
        gpu_bedarf (Byte), gpu_frei (Byte, None = nicht abfragbar), dauer_s, lastfaelle, kontakte,
        ram_bedarf, ram_frei (Arbeitsspeicher, Byte; None = nicht abfragbar)."""
        from src.ui import resources as R
        w = self._w
        res = int(aufloesung if aufloesung is not None else w.res_spinbox.value())
        vol, ausdehnung = w._cad_volume_and_extent()
        n = R.count_for_resolution(res, vol, ausdehnung)
        kontakte = [c.get("type") for c in w.contacts]
        lf = len(w._load_case_numbers())
        hat, frei, _gesamt, _name = R.gpu_status()
        ram_frei, _ram_gesamt = R.ram_status()
        return {"aufloesung": res, "voxel": float(n), "kante_mm": float(ausdehnung) / max(res, 1),
                "gpu_bedarf": float(R.gpu_bedarf(n, bool(kontakte))), "gpu_frei": float(frei) if hat else None,
                "dauer_s": float(R.zeit_schaetzen(n, lf, kontakte, w._gpu_name())["t"]), "lastfaelle": lf,
                "kontakte": len(kontakte),
                "ram_bedarf": float(R.ram_bedarf(n)), "ram_frei": None if ram_frei is None else float(ram_frei)}

    @contextlib.contextmanager
    def _abbruch_haken(self, abbruch):
        """Abbruch-Flag (K1) für die Schnittstelle: `abbruch()` wird bei jeder Fortschrittsmeldung des Solvers gefragt
        (wie ein Druck auf „Rechnung abbrechen“ im Fortschrittsfenster)."""
        from src.progress_window import SolveProgress
        orig = SolveProgress._abbruch_pruefen

        def pruefen(fenster):
            if abbruch() and fenster.hart_scharf:
                fenster.hart_angefordert = True
            orig(fenster)
        SolveProgress._abbruch_pruefen = pruefen
        try:
            yield
        finally:
            SolveProgress._abbruch_pruefen = orig

    def loese(self, aufloesung=None, voxel=None, streng=True, abbruch=None):
        """Netz erzeugen (Auflösung = Voxel entlang der längsten Kante, oder gewünschte Voxelzahl) und lösen.
        Ein altes Ergebnis wird vorher verworfen. streng=True: RuntimeError bei Fehlschlag oder Nicht-Konvergenz
        (mit den letzten Meldungen), sonst nur bei fehlendem Ergebnis. abbruch: Funktion ohne Argument, die True liefert,
        sobald die Rechnung abgebrochen werden soll → `Abgebrochen` (kein Ergebnis übernommen)."""
        w = self._w
        w.computed_results = None
        n0 = len(self.meldungen)
        if voxel is not None:
            w.voxel_count_edit.setText(str(int(voxel)))
            w._on_voxel_count_entered()
        elif aufloesung is not None:
            w.res_spinbox.setValue(int(aufloesung))
        t0 = time.time()
        w.on_voxelize()
        if abbruch is None:
            w.on_solve()
        else:
            with self._abbruch_haken(abbruch):
                w.on_solve()
            if not w.computed_results and abbruch():
                raise Abgebrochen("Rechnung abgebrochen")
        letzte = "; ".join(self.meldungen[n0:][-3:]) or "keine Meldung"
        if not w.computed_results:
            raise RuntimeError("Rechnung fehlgeschlagen: " + letzte)
        if streng and not w.computed_results.get("converged"):
            raise RuntimeError("Rechnung nicht konvergiert: " + letzte)
        return Ergebnis(self, time.time() - t0)

    def topologie(self, volumen=None, aufloesung=None, voxel=None, max_iter=None, lastfaelle=None, ziel="steifigkeit",
                  sigma_zul=None, strebenbreite=None, entformung=None, zweiseitig=False, symmetrie=(), extrusion=None,
                  wand_garantiert=False, wand_max=None, schrumpfen=None, baugruppe=None, druck=None, ueberhang=45.0,
                  drehung=None, muster=None):
        """Topologieoptimierung (Doku 39). ziel „steifigkeit“: Zielvolumen als Anteil (0,4 = 40 %); ziel „spannung“:
        sigma_zul (MPa), kleinstes Volumen. lastfaelle: Lastfall-Nummer je Last (Reihenfolge der Lasten), None = einer.
        strebenbreite: kleinste Strebenbreite / Mindestwandstärke in mm (Filterradius = Hälfte, mindestens 1,5 Voxel).
        Fertigungsbedingungen (ab v4.2.15, Doku 39), Richtungen im Gitter (Rahmen der Gitterausrichtung), gitterparallel:
        entformung (z. B. (0, 0, 1): Form zieht in +Z, keine Hinterschnitte), zweiseitig (True: Teilungsfläche, ±Richtung),
        symmetrie (Achsen der Ebenennormalen, z. B. (1,) = Ebene ⊥ Y durch die Bauraummitte), extrusion (Richtung des
        konstanten Querschnitts). Ab v5.3.5 (TO4): druck (Aufbaurichtung, z. B. (0, 0, 1)) mit ueberhang (Grad von der
        Platte, Standard 45) – 3D-Druck ohne Stützen; drehung ((Achse), n) – n-faches Drehmuster um die Achse durch die
        Bauraummitte; muster ((Achse), n) – n gleiche Abschnitte entlang der Achse. wand_garantiert: Mindestwandstärke = strebenbreite (ohne Angabe 3 Voxel) garantiert;
        wand_max: größte Wandstärke in mm (Nachweis in out["wand"]).
        schrumpfen (ab v4.2.16): Lager/Lasten (Index oder Text wie bei setze_wert), deren Fläche schrumpfen darf – die
        übrigen bleiben volles Material (Standard; None = Einstellung im Modell unverändert, () = bei keiner).
        Netz wie bei loese(). Rückgabe: dict density (je Voxel), history [(Iteration, Ziel, Volumen, Änderung, s)],
        converged, check (Kontrollrechnung je Lastfall: max_vm, max_vm_outside, max_u), surface (Form mit Feldern der
        Kontrollrechnung, z. B. .save("form.stl")).
        baugruppe (TO2, ab v5.3.3, Doku 39): {"rollen": ["optimieren"|"fest"|"sperr" je Bauteil], "wand_modus":
        "gemeinsam"|"getrennt", "wand_flaechen": [...]} – wird ins Modell übernommen (projekt["topologie_baugruppe"])."""
        w = self._w
        if baugruppe is not None:
            w.topologie_baugruppe = dict(baugruppe)
        if schrumpfen is not None:
            gew = {id(self._bc(s_)) for s_ in schrumpfen}
            for b_ in w.bcs:
                if id(b_) in gew:
                    b_["schrumpfen"] = True
                else:
                    b_.pop("schrumpfen", None)
        if voxel is not None:
            w.voxel_count_edit.setText(str(int(voxel)))
            w._on_voxel_count_entered()
        elif aufloesung is not None:
            w.res_spinbox.setValue(int(aufloesung))
        w.on_voxelize()
        out = w.run_topology(None if volumen is None else float(volumen), max_iter=max_iter, case_of_load=lastfaelle,
                             objective=ziel, sigma_allow=sigma_zul, strut_width=strebenbreite,
                             fertigung={"entformung": entformung, "zweiseitig": zweiseitig, "symmetrie": tuple(symmetrie),
                                        "extrusion": extrusion, "druck": druck, "ueberhang": ueberhang,
                                        "drehung": drehung, "muster": muster},
                             wand={"garantiert": wand_garantiert, "max": wand_max})
        if out is None:
            raise RuntimeError("Topologieoptimierung fehlgeschlagen: " + "; ".join(self.meldungen[-3:]))
        return out

    def setze_lastfall(self, wahl, nummer):
        """Last einem Lastfall zuordnen (ab v3.15.0, Doku 11); Lager gelten in allen Lastfällen."""
        bc = self._bc(wahl)
        if bc.get("type") not in ("force", "displacement"):
            raise ValueError("Lastfall nur für Lasten (Lager gelten in allen Lastfällen)")
        bc["load_case"] = int(nummer)
        self._w._refresh_load_case_labels()
        return self

    @property
    def lastfaelle(self):
        """Nummern der Lastfälle (aus den Lasten)."""
        return self._w._load_case_numbers()

    def zeige_lastfall(self, nummer):
        """Nach loese(): Ergebnis eines Lastfalls anzeigen und als Ergebnis zurückgeben."""
        self._w.show_load_case(int(nummer))
        return Ergebnis(self, 0.0)

    def speichern(self, pfad=None):
        """Projekt (mit geänderten Werten) speichern – ohne Dialog in die Projektdatei bzw. nach pfad (wie „Speichern“:
        Projektordner <Name>/ mit Modellkopie). Rückgabe: Pfad der gespeicherten Projektdatei oder None.
        Bis v3.14.0 öffnete diese Methode den Speichern-Dialog des Fensters und wartete ohne Fenster unbegrenzt."""
        from PySide6.QtWidgets import QFileDialog
        w = self._w
        ziel = os.path.abspath(pfad) if pfad else (w.project_file or self.pfad)
        orig = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (ziel, ""))
        try:
            ok = w.save_project_files()
        finally:
            QFileDialog.getSaveFileName = orig
        if ok:
            self.pfad = os.path.abspath(w.project_file)
        return self.pfad if ok else None

    def schliessen(self):
        """Fenster schließen und die Qt-Ersetzungen (Dialoge) zurückbauen."""
        try:
            self._qt.close()
        except Exception:
            pass
        try:
            self._w.close()
        except Exception:
            pass


def _praezise_vorlauf(vorlauf, projekt, groessenfeld, auftrag, rueckmeldung, abbruch):
    """PV1: Vorlauf-Daten für praezise_rechnen (siehe dort) oder None. Ein vorhandenes Rapid-Ergebnis wird nicht noch
    einmal gerechnet."""
    from src.praezise import vorlauf as VL
    if vorlauf is False:
        return None
    if isinstance(vorlauf, dict):
        return vorlauf
    if isinstance(groessenfeld, Ergebnis):
        return VL.aus_ergebnis(groessenfeld.daten, groessenfeld._R, quelle="Rapid-Ergebnis")
    if isinstance(projekt, Projekt) and projekt._w.computed_results and not getattr(projekt._w, "_results_stale", False):
        return VL.aus_ergebnis(projekt._w._voll_ergebnis(projekt._w.computed_results), projekt._w._grid_R(),
                               quelle="Rapid-Ergebnis")
    if not VL.vorlauf_noetig(auftrag):
        return None
    # Rapid-Modus erst nach dem Vernetzen und nur bei Gleiten entlang der Kontaktfläche (rechne(vorlauf_rechnen=…))
    if isinstance(projekt, Projekt):
        def lauf():
            e = projekt.loese(streng=False, abbruch=abbruch)
            return VL.aus_ergebnis(e.daten, e._R, quelle="Vorlauf Rapid-Modus")
        return lauf
    if isinstance(projekt, (str, os.PathLike)):
        pfad = os.path.abspath(projekt)
        return lambda: VL.rechne_vorlauf(pfad, abbruch=abbruch)
    return None


def praezise_rechnen(projekt, h_max=None, h_min=None, kruemmung=None, verfahren_3d=None, fhg_max=None, lastfaelle=None,
                     threads=None, zeitlimit_s=None, rueckmeldung=None, abbruch=None, arbeitsordner_behalten=False,
                     groessenfeld=None, steuerung=None, grosse_verformung=None, inkremente=None, kontakt_h=None,
                     ein_schritt=None, vorlauf=None):
    """Exact-Rechnung (Tet10-Netz, Rechenkern CalculiX; Doku 51) ohne Fenster und ohne GPU.

    projekt: Pfad der Projektdatei (.json), Projektdaten (dict, CAD-Pfad absolut) oder ein geladenes `Projekt` (mit
    seinen aktuellen Werten). Netzvorgaben (mm): h_max (Standard Diagonale/20), h_min (h_max/20), kruemmung (Elemente je
    Vollkreis, 12), verfahren_3d ("delaunay" | "hxt"), fhg_max (500 000). lastfaelle: Nummern (Standard alle).
    rueckmeldung(Fortschritt), abbruch() → True beendet die Rechnung.
    Netzsteuerung (PR3, Doku 51 § 6): groessenfeld = None (gleichmäßig h_max), "geometrie" (Wände, Radien), ein
    Ergebnis der Rapid-Rechnung (`Ergebnis` von Projekt.loese, steuert die Feinheit), netzsteuerung.VoxelDaten oder
    ein fertiges netzsteuerung.Groessenfeld; steuerung = netzsteuerung.Steuerung oder dict (Regler: {"stufe": 1–5},
    netzsteuerung.STUFEN). Das Feld steht dann in `ergebnis.groessenfelder`.
    Nichtlinear (PR4, Doku 51 § 7): grosse_verformung = True/False (None: wie im Projekt, "praezise": {"grosse_verformung"});
    inkremente = "alle" (Felder und Kraft-Weg je Inkrement) oder "schrittende" (Standard). Plastizität aus dem Werkstoff
    (Kennlinie, Datensätze je Temperatur), Lastschritte aus bc["schritte"]/bc["schritt"] wie im Rapid-Modus.
    Kontakt (PR6, Doku 51 § 10): kontakt_h = Elementgröße an den Kontaktflächen (mm; Standard h_max/3, mit Größenfeld aus
    dem Voxelergebnis das Feld).
    Voxel-Vorlauf (PV1, Doku 51 § 10.12): vorlauf = None (automatisch) übernimmt die Kontakt-Ereignisse des großen Gleitens
    aus einem vorhandenen Rapid-Ergebnis (geladenes `Projekt` mit Ergebnis, `groessenfeld` = Ergebnis) und rechnet den
    Rapid-Modus sonst nur bei einer Wegvorgabe entlang einer Kontaktfläche (vorlauf.vorlauf_noetig, nach dem Vernetzen
    vorlauf.gleiten_moeglich) einmal ohne Fenster (GPU);
    False = ohne Vorlauf (Vergleichsmessungen), dict = fertige Vorlauf-Daten (vorlauf.aus_ergebnis).
    Rückgabe: src.praezise.rechnung.PraeziseErgebnis – je Lastfall `felder` mit den Schlüsseln von computed_results
    (nodal_stress_vm, displacements …, support_reactions), `schritte`, `inkremente`, `verlauf` (Kraft-Weg),
    `werte_an(punkte, schluessel)`, `gitter()` (PyVista). Fehler: RechnungFehler (Meldung, `teil` = bis dahin
    konvergiertes Ergebnis)."""
    from src.praezise.geometrie import auftrag_aus_daten, auftrag_aus_projektdatei
    from src.praezise.rechnung import rechne
    if isinstance(projekt, Projekt):
        w = projekt._w
        daten = w._collect_project_data(os.path.abspath(w.cad_path))
        auftrag, shapes = auftrag_aus_daten(daten, os.path.dirname(projekt.pfad),
                                            name=os.path.splitext(os.path.basename(projekt.pfad))[0], quelle=projekt.pfad)
    elif isinstance(projekt, dict):
        auftrag, shapes = auftrag_aus_daten(projekt, os.getcwd(), name="Projekt")
    else:
        auftrag, shapes = auftrag_aus_projektdatei(os.path.abspath(projekt))
    nv = auftrag.netz
    for k, v in (("h_max", h_max), ("h_min", h_min), ("kruemmung", kruemmung), ("verfahren_3d", verfahren_3d),
                 ("fhg_max", fhg_max), ("threads", threads), ("kontakt_h", kontakt_h)):
        if v is not None:
            setattr(nv, k, v)
    auftrag.rechnung.threads = threads
    auftrag.rechnung.zeitlimit_s = zeitlimit_s
    if grosse_verformung is not None:
        auftrag.rechnung.grosse_verformung = bool(grosse_verformung)
    if ein_schritt is not None:                          # UK3: alle Lastschritte in einem Schritt (Doku 51 § 7.8)
        auftrag.rechnung.ein_schritt = bool(ein_schritt)
    if inkremente is not None:
        if inkremente not in ("alle", "schrittende"):
            raise ValueError(f"inkremente: \"alle\" oder \"schrittende\" – nicht {inkremente!r}")
        auftrag.ausgabe.inkremente = inkremente
    vl = _praezise_vorlauf(vorlauf, projekt, groessenfeld, auftrag, rueckmeldung, abbruch)
    auftrag.vorlauf = vl if isinstance(vl, dict) else None
    kw = dict(lastfaelle=lastfaelle, rueckmeldung=rueckmeldung, abbruch=abbruch, behalten=arbeitsordner_behalten,
              vorlauf_rechnen=vl if callable(vl) else None)
    if groessenfeld is None:
        return rechne(auftrag, shapes, **kw)
    from src.praezise import netzsteuerung as NS
    st = NS.steuerung_aus(steuerung) if isinstance(steuerung, dict) else (steuerung or NS.Steuerung())
    for k, v in (("h_max", h_max), ("h_min", h_min), ("fhg_max", fhg_max)):
        if v is not None and not (isinstance(steuerung, dict) and k in steuerung):      # Angabe der Steuerung gilt
            setattr(st, k, v)
    feld = groessenfeld if isinstance(groessenfeld, NS.Groessenfeld) else None
    vox = None
    if isinstance(groessenfeld, NS.VoxelDaten):
        vox = groessenfeld
    elif isinstance(groessenfeld, Ergebnis):
        vox = NS.voxel_aus_ergebnis(groessenfeld)
    elif feld is None and groessenfeld not in (None, "geometrie"):
        raise ValueError(f"groessenfeld: None, \"geometrie\", Ergebnis, VoxelDaten oder Groessenfeld – nicht {groessenfeld!r}")
    erg, felder = NS.rechne_gesteuert(auftrag, shapes, voxel=vox, steuerung=st, feld=feld, **kw)
    erg.groessenfelder = felder
    return erg
