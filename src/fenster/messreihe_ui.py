"""Messreihen im Hauptfenster (ME1, N110): Messpunkte hängen am Materialpunkt (a), Sammeln der Werte über alle Stellungen
(b–d) für Export und Diagramme. Die Tabellen und Diagrammdaten bildet `postprocessing/messreihe.py`; das Fenster
„Messwerte exportieren“ steht in `ui/messreihe_dialog.py`."""
import re

import numpy as np
import pyvista as pv
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from src import units as UN
from src.postprocessing import messreihe as MR
from src.postprocessing import stellungen as ST


def _name_einheit(anzeigename):
    """„Spannung Von-Mises (MPa)“ → („Spannung Von-Mises“, „MPa“)."""
    m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", str(anzeigename))
    return (m.group(1), m.group(2)) if m else (str(anzeigename), "")


class MessreiheMixin:
    # ------------------------------------------------------------------ (a) Messpunkte am Materialpunkt
    def _messpunkt_aktoren(self, ort, text):
        """Kugel und Beschriftung eines Messpunkts an der angezeigten Stelle `ort`; Rückgabe Liste der Bildteile."""
        cam_pos = self.plotter.camera_position              # add_point_labels würde sonst herauszoomen
        # MP1 (N123): add_point_labels legt trotz point_size=0 ein eigenes Punktgitter an, das nicht zurückgegeben wird – es blieb
        # bei jedem Nachführen und nach „Löschen“ als Spur stehen. Alle neu hinzugekommenen Bildteile einsammeln.
        vorher = {id(p) for p in self._bildteile()}
        sphere = pv.Sphere(radius=getattr(self, "pitch", 1.0) * 0.15, center=np.asarray(ort, dtype=np.float64))
        self.plotter.add_mesh(sphere, color="white", reset_camera=False)
        self.plotter.add_point_labels([np.asarray(ort, dtype=np.float64)], [text], point_size=0, font_size=20,
                                      text_color="black", shape_color="white", shape_opacity=0.7, always_visible=False)
        self.plotter.camera_position = cam_pos
        return [p for p in self._bildteile() if id(p) not in vorher]

    def _bildteile(self):
        """Alle Bildteile (vtkProp) des Hauptbilds."""
        c = self.plotter.renderer.GetViewProps()
        return [c.GetItemAsObject(i) for i in range(c.GetNumberOfItems())]

    def _pk_versatz(self, pk):
        """MP1 (N129): Versatz der Explosionsdarstellung für den Messpunkt `pk` (Nullvektor ohne Explosion). Das Bauteil des
        Punktes wird einmal aus dem Feld „_part“ der Ergebnisfläche am nächsten Punkt bestimmt und gemerkt."""
        if not hasattr(self, "_exploding") or not self._exploding() or self.tabs.currentIndex() != 1:
            return np.zeros(3)
        if "teil" not in pk:
            pk["teil"] = None
            surf = getattr(self, "result_surface", None)
            if surf is not None and "_part" in surf.point_data and pk.get("p0") is not None:
                u = np.asarray(surf.point_data["Verschiebung"], dtype=np.float64) if "Verschiebung" in surf.point_data else 0.0
                base = np.asarray(surf.points, dtype=np.float64) - float(self._deform_factor) * u
                i = int(np.argmin(np.einsum("ij,ij->i", base - np.asarray(pk["p0"], dtype=np.float64),
                                            base - np.asarray(pk["p0"], dtype=np.float64))))
                pk["teil"] = int(round(float(np.asarray(surf.point_data["_part"])[i])))
        return np.asarray(self._versatz_teil(pk["teil"]), dtype=np.float64)

    def _mp_aktoren_ersetzen(self, e, ort, text):
        """Kugel und Wert eines Messpunkt-Eintrags neu setzen: alte Bildteile weg (auch aus `measurement_actors`), neue an
        `ort` + Versatz der Explosion (die Beschriftung ist ein Bildschirmobjekt und lässt sich nicht verschieben)."""
        pk = e["punkt"]
        for a in e["aktoren"]:
            try:
                self.plotter.remove_actor(a, render=False)
            except Exception:                               # noqa: BLE001
                self.plotter.renderer.RemoveViewProp(a)
            if a in getattr(self, "measurement_actors", []):
                self.measurement_actors.remove(a)
        v = self._pk_versatz(pk)
        e["aktoren"] = self._messpunkt_aktoren(np.asarray(ort, dtype=np.float64) + v, text)
        self.measurement_actors.extend(e["aktoren"])
        pk["ort"] = np.asarray(ort, dtype=np.float64)
        pk["versatz"] = v

    def _messpunkte_versatz(self):
        """MP1 (N129): Messpunkte folgen bei Ein-/Ausschalten der Explosion ihrem Bauteil."""
        for e in getattr(self, "_mess_eintraege", []):
            pk = e.get("punkt")
            if not pk or pk.get("ort") is None:
                continue
            v = self._pk_versatz(pk)
            if np.allclose(v, pk.get("versatz", np.zeros(3)), atol=1e-9):
                continue
            self._mp_aktoren_ersetzen(e, pk["ort"], pk.get("text_bild") or pk["wert_text"])

    def _angezeigter_ort(self, p0):
        """Lage des Materialpunkts `p0` (unverformt) auf der angezeigten (verformten) Ergebnisfläche; None ohne Fläche."""
        surf = self._path_mesh()[0]
        if surf is None or surf.n_points == 0:
            return None
        base, tri, proj = self._path_surface()
        _, cell, bary = proj.project(np.asarray(p0, dtype=np.float64))
        return bary[0] @ np.asarray(surf.points, dtype=np.float64)[tri[cell[0]]]

    def _messpunkte_nachfuehren(self):
        """N110 (a): Messpunkte (Punkt-Inspektor) liegen am Materialpunkt: bei neuer Überhöhung oder neuem Ergebnis fahren Kugel
        und Wert mit der Verformung mit (vorher blieben sie an der Raumposition und lagen bei Überhöhung hinter dem Bauteil)."""
        if not self.actors.get("voxel") and not self.actors.get("results"):
            return
        for e in getattr(self, "_mess_eintraege", []):
            pk = e.get("punkt")
            if not pk:
                continue
            try:
                if pk.get("innen") and hasattr(self, "_si_innenwert"):    # SI1: Punkt im Inneren (Schnittfläche)
                    _w, u_ = self._si_innenwert(None, None, np.asarray(pk["p0"], dtype=np.float64))
                    ort = None if u_ is None else np.asarray(pk["p0"], dtype=np.float64) + float(self._deform_factor) * u_
                else:
                    ort = self._angezeigter_ort(pk["p0"])
            except Exception:                                   # noqa: BLE001 – keine Ergebnisfläche
                continue
            if ort is None or (pk.get("ort") is not None and float(np.linalg.norm(ort - pk["ort"])) < 1e-9):
                continue
            self._mp_aktoren_ersetzen(e, ort, pk["wert_text"])
        self._messungen_sichtbarkeit()
        self.plotter.render()

    def _messpunkte_werte_neu(self):
        """RW1 (MP1-Rest): nach dem Wechsel des Inkrements/Schritts bleiben die Messpunkte stehen; Wert, Beschriftung und Listentext
        kommen aus der neu angezeigten Fläche (Außenhaut: Fläche, im Inneren: Volumen), Kugel und Beschriftung wandern mit."""
        eintraege = [(i, e) for i, e in enumerate(getattr(self, "_mess_eintraege", []))
                     if e.get("punkt") and e["punkt"].get("p0") is not None]
        surf = getattr(self, "result_surface", None)
        name = getattr(self, "active_scalar", None)
        if not eintraege or surf is None or name is None or name not in surf.point_data:
            return
        faktor = UN.feld_faktor(name)
        werte = np.asarray(surf.point_data[name], dtype=np.float64)
        for i, e in eintraege:
            pk = e["punkt"]
            p0 = np.asarray(pk["p0"], dtype=np.float64)
            try:
                if pk.get("innen"):
                    wert, _u = self._si_innenwert(None, None, p0)
                else:
                    _base, tri, proj = self._path_surface()
                    _, cell, bary = proj.project(p0)
                    wert = float(bary[0] @ werte[tri[cell[0]]]) * faktor
            except Exception:                                   # noqa: BLE001 – Punkt bleibt mit altem Wert stehen
                continue
            text = f"{wert:.2f}" if np.isfinite(wert) else "–"
            pk["wert_text"] = text
            pk.pop("text_bild", None)
            pk["ort"] = None                                    # erzwingt neues Setzen von Kugel und Beschriftung
            kopf = str(e.get("text", "")).rsplit(": ", 1)[0]
            e["text"] = f"{kopf}: {text}"
            item = self.measurements_list.item(i) if hasattr(self, "measurements_list") else None
            if item is not None:
                item.setText(e["text"])
        self._messpunkte_nachfuehren()
        if getattr(self, "mess_fenster", None) is not None:
            self.mess_fenster.liste_geaendert()

    def messpunkte(self):
        """Messpunkte des Punkt-Inspektors: Liste {"name", "p0", "text"} (p0 unverformt, Modellsystem des Gitters)."""
        return [{"name": e["punkt"]["name"], "p0": e["punkt"]["p0"], "text": e["text"],
                 "innen": bool(e["punkt"].get("innen"))}                  # SI1: Punkt auf der Schnittfläche (Inneres)
                for e in getattr(self, "_mess_eintraege", []) if e.get("punkt")]

    # ------------------------------------------------------------------ Sammeln über alle Stellungen
    def messreihe_groessen(self):
        """Größen, die ausgewählt werden können: Texte der Ergebnisliste (Reihenfolge wie dort)."""
        return [self.result_combo.itemText(i) for i in range(self.result_combo.count())]

    def messreihe_stellungen(self):
        """Alle Stellungen des angezeigten Lastfalls ohne Bezug zu einer Größe: (Schlüssel-Liste, info)."""
        voll = self._wg_voll()
        n = self._schritt_anzahl()
        folge = ST.wiedergabefolge(voll, 0, n=n, stellungen=voll is not None)
        info, keys = {}, []
        for b in folge:
            s = MR.schluessel(b)
            if s is None:
                continue
            keys.append(s)
            info[s] = {"n": b.get("n"), "anteil": float(b["e"]["anteil"]) if b["art"] == "stellung" else 1.0}
        return MR.sortiert(keys), info

    def messreihe_sammeln(self, groessen, punkte, linien, fortschritt=None):
        """Werte der Messpunkte und -linien in allen gerechneten Stellungen und Lastschritten (Größen = Texte der
        Ergebnisliste). Rückgabe: Gesamtdaten `D` (Aufbau siehe `postprocessing/messreihe.py`). Die Anzeige des Nutzers
        (Größe, Schritt) wird danach wiederhergestellt."""
        n = self._schritt_anzahl()
        if not n or not self.actors.get("results"):
            raise ValueError("kein Ergebnis zum Auswerten")
        # SI1: Punkte an der Außenhaut immer auf der Ergebnisfläche zuordnen (die Werte je Stellung liegen an ihren Punkten);
        # bei eingeschaltetem Schnitt lieferte `_path_surface` die Schnittfläche – deren Dreiecke passen nicht zu den Werten
        from src.postprocessing.surface_path import SurfaceProjector, _triangles
        surf_ = self.result_surface
        u_ = np.asarray(surf_.point_data["Verschiebung"], dtype=np.float64) if "Verschiebung" in surf_.point_data else 0.0
        tri = _triangles(surf_)
        proj = SurfaceProjector(np.asarray(surf_.points, dtype=np.float64) - float(self._deform_factor) * u_, tri)
        orte = {}
        for p in punkte:
            if p.get("innen"):                                  # SI1: Innenwert aus dem Volumen, keine Flächenzuordnung
                orte[p["name"]] = ("innen", np.asarray(p["p0"], dtype=np.float64))
                continue
            _, cell, bary = proj.project(np.asarray(p["p0"], dtype=np.float64))
            orte[p["name"]] = (tri[cell[0]], bary[0])
        sps = {}
        for ln in linien:
            sps[ln["name"]] = self.surface_path_values(ln["p0"], ln["p1"], art=ln.get("art"))[3]
        # SI1: bei eingeschaltetem Schnitt liegen die Linien auf der Schnittfläche (Inneres) – ihre Punkte sind Materialpunkte
        # (unverformte Lage); Werte je Stellung aus dem Volumen. Die Werte der Außenhaut passten nicht zu ihren Dreiecken.
        linien_innen = bool(linien) and bool(self._path_mesh()[1]) and hasattr(self, "_si_innenwerte")
        # MP1 (N121): ohne Linien braucht die Messreihe nur die Werte an den Dreieckspunkten der Messpunkte – die gerechneten Stellungen
        # werden dann nur dort ausgewertet (vorher an allen ~0,2 Mio. Flächenpunkten je Stellung und Größe: 6,3 s für 4 Punkte × 68)
        nur = None
        if not linien and orte and all(not isinstance(t3, str) for t3, _ in orte.values()):
            nur = np.unique(np.concatenate([np.asarray(t3) for t3, _ in orte.values()]))
        D = {"info": {}, "stellungen": [], "einheit_weg": UN.einheit("L"), "lasten": [], "groessen": [],
             "punkte": [{"name": p["name"], "ort": self._ort_text(p["p0"]), "werte": {}} for p in punkte],
             "linien": [{"name": ln["name"], "ort": self._linien_ort_text(ln), "weg": np.asarray(sps[ln["name"]].s) * UN.faktor("L"),
                         "werte": {}} for ln in linien]}
        voll = self._wg_voll()
        k0 = min(self.schritt_combo.currentIndex() + 1, max(1, n))
        gewaehlt = self.result_combo.currentIndex()
        self._mess_schutz = True
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for gi, gtext in enumerate(groessen):
                if fortschritt:
                    fortschritt(gi, len(groessen), gtext)
                i = self.result_combo.findText(gtext)
                if i < 0:
                    continue
                if self.result_combo.currentIndex() != i:
                    self.result_combo.setCurrentIndex(i)
                anz = UN.feld_anzeigename(self.result_combo.currentText())
                gname, geinh = _name_einheit(anz)
                D["groessen"].append((gname, geinh))
                c = self._wg_erfassen()
                if c is None:                                   # Fläche wechselt zwischen den Schritten: nur Lastschritte
                    folge = [{"art": "voll", "k": k} for k in range(1, n + 1)]
                else:
                    folge = ST.wiedergabefolge(voll, 0, n=c["n"], stellungen=c.get("gew") is not None, nur_gerechnet=c["name"])
                for b in folge:
                    s_k = MR.schluessel(b)
                    if s_k is None:
                        continue
                    if c is None:
                        self._wg_zeige(b["k"])
                        s = np.asarray(self.result_surface.point_data[anz], dtype=np.float64)
                    elif b["art"] == "voll":
                        s = c["daten"][b["k"] - 1][0]
                    else:
                        s, _u, quelle_ = self._wg_stellung(c, b, nur)
                        if nur is not None and quelle_ in ("u", "vm"):      # nur an den gebrauchten Punkten ausgewertet
                            voll_ = np.full(len(c["base"]), np.nan)
                            voll_[nur] = s
                            s = voll_
                    D["info"].setdefault(s_k, {"n": b.get("n"),
                                               "anteil": float(b["e"]["anteil"]) if b["art"] == "stellung" else 1.0})
                    s = np.asarray(s, dtype=np.float64)
                    for pd_ in D["punkte"]:
                        t3, w3 = orte[pd_["name"]]
                        if isinstance(t3, str):                 # SI1: Punkt im Inneren – Wert der Stellung am Materialpunkt
                            if c is None:
                                pd_["werte"].setdefault(gname, {})[s_k] = self._si_innenwert(None, None, w3)[0]
                            else:
                                pd_["werte"].setdefault(gname, {})[s_k] = self._si_innenwert(c, b, w3)[0]
                            continue
                        pd_["werte"].setdefault(gname, {})[s_k] = float(w3 @ s[t3])
                    for ld in D["linien"]:
                        if linien_innen:
                            wl = self._si_innenwerte(c, b if c is not None else None, np.asarray(sps[ld["name"]].points))[0]
                            ld["werte"].setdefault(gname, {})[s_k] = (np.full(len(sps[ld["name"]].s), np.nan) if wl is None
                                                                      else np.asarray(wl, dtype=np.float64))
                            continue
                        ld["werte"].setdefault(gname, {})[s_k] = np.asarray(sps[ld["name"]].at(s), dtype=np.float64)
        finally:
            self._mess_schutz = False
            if self.result_combo.currentIndex() != gewaehlt:
                self.result_combo.setCurrentIndex(gewaehlt)
            self._wg_zeige(k0)
            QApplication.restoreOverrideCursor()
        D["stellungen"] = MR.sortiert(D["info"].keys())
        fl, fk = UN.faktor("L"), UN.faktor("F")
        for label, art, _, bc in MR.last_gruppen(getattr(self, "bcs", [])):
            f = fl if art == "Weg" else fk
            D["lasten"].append((label, UN.einheit("L") if art == "Weg" else UN.einheit("F"),
                                {s: MR.last_wert(bc, s[0], n, D["info"][s]["anteil"]) * f for s in D["stellungen"]}))
        return D

    def _ort_text(self, p0):
        pm = self._pt_modell(np.asarray(p0, dtype=np.float64))
        return "unverformt (" + ", ".join(f"{UN.anzeige(float(x), 'L'):.3f}" for x in pm) + f") {UN.einheit('L')}"

    def _linien_ort_text(self, ln):
        a, b = self._pt_modell(np.asarray(ln["p0"], dtype=np.float64)), self._pt_modell(np.asarray(ln["p1"], dtype=np.float64))
        f = lambda p: "(" + ", ".join(f"{UN.anzeige(float(x), 'L'):.3f}" for x in p) + ")"      # noqa: E731
        return f"von {f(a)} bis {f(b)} {UN.einheit('L')}, unverformte Lage"

    def messreihe_dialog_oeffnen(self):
        """Knopf „Messwerte (Excel)“ im Reiter Bericht."""
        from src.ui.messreihe_dialog import MessreiheDialog
        if not self.actors.get("results") or not self._schritt_anzahl():
            self.statusBar().showMessage("Messwerte exportieren: zuerst rechnen und ein Ergebnis anzeigen.")
            return None
        if not self.messpunkte() and not getattr(self, "pfade", []):
            self.statusBar().showMessage("Messwerte exportieren: im Reiter Auswertung zuerst Messpunkte (Punkt-Inspektor) oder "
                                         "Messlinien (Pfad) setzen.")
            return None
        dlg = MessreiheDialog(self)
        dlg.show()
        self._messreihe_dialog = dlg
        return dlg

    def _messungen_bei_skalierung_loeschen(self):
        """Nur die Überhöhung hat sich geändert (schneller Pfad): Abstands-/Winkelmessungen liegen an der Raumposition und würden
        schweben – sie werden wie bisher gelöscht; Messpunkte des Punkt-Inspektors hängen am Materialpunkt (N110 a) und bleiben
        stehen (sie werden danach mitgeführt)."""
        for an in list(getattr(self, "_mess_vorlaeufig", [])):
            try:
                self._anzeige_entfernen(an)
            except Exception:                                      # noqa: BLE001 – Marke schon weg
                pass
        self._mess_vorlaeufig = []
        self._measure_sel = []
        zeilen = [i for i, e in enumerate(getattr(self, "_mess_eintraege", [])) if not e.get("punkt")]
        if zeilen:
            self.mess_eintrag_loeschen(zeilen)
        for an in getattr(self, "_mess_anzeigen", []):
            if an not in [e.get("anzeige") for e in getattr(self, "_mess_eintraege", [])]:
                an.entfernen()
        self._mess_anzeigen = [an for an in getattr(self, "_mess_anzeigen", [])
                               if an in [e.get("anzeige") for e in getattr(self, "_mess_eintraege", [])]]
