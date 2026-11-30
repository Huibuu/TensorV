"""Rückgängig / Wiederholen für den Modellzustand (U1, F7 Teil 1; Doku 03 „Rückgängig und Wiederholen“, Doku 34 § 9).

Zustand = der serialisierbare Modellzustand OHNE Geometrie, gebildet aus `_collect_project_data` (Randbedingungen mit
Kennung und Aktiv-Haken, Kontakte, Werkstoffe, Schwerkraft, Lastfalltabelle, Bauteilnamen und -farben) plus zwei Angaben,
die nicht im Projekt stehen (Zahl der Lastfall-Spalten, Bezug der Verdrehung). Die Flächennetze der Randbedingungen
werden nicht kopiert: der Schnappschuss hält nur Verweise auf die vorhandenen Flächeneinträge (Fläche, Netz, Hash).

Der Haken sitzt zentral in `MainWindow._mark_modified`: der zuletzt gemerkte Zustand (`_ru_letzter`) wird bei jeder
Änderung auf den Stapel gelegt, danach wird der neue Zustand gemerkt. Geometrieschritte (U2, F7 Teil 2: Geometrie anpassen,
Modell austauschen, Gitterausrichtung, Topologie-Form übernehmen / Original wiederherstellen) sind Schritte im selben
Stapel: der Zustand hält zusätzlich die Bauteile als Verweise auf die B-Rep-Formen (keine Datei je Schritt, Kopien nur der
kleinen Bauteil-Dicts), den Rahmen, den Topologie-Merker und ob ein Voxelnetz da war; höchstens `MAX_GEOMETRIE` Geometrieschritte,
ältere verfallen mit Hinweis. Eine Geometrieänderung außerhalb dieser Wege leert den Stapel wie zuvor.
Die Klasse wird in `MainWindow` eingemischt.
"""
import functools
import hashlib
import json
import time
from contextlib import contextmanager

from PySide6.QtCore import QItemSelection
from PySide6.QtWidgets import QMessageBox

import numpy as np

from src.bc_arten import Art, art_aus_text, flaechen_teile, temperatur_laden
from src.fenster.hilfen import EXTRA_BC_KEYS, bc_display_text, bc_tree_label, contact_label, face_hash

MAX_SCHRITTE = 50                  # höchstens so viele Schritte im Stapel; ältere verfallen
MAX_GEOMETRIE = 10                 # höchstens so viele Geometrieschritte (jeder hält Bauteil-Formen im Speicher)
MENUE_EINTRAEGE = 15               # so viele Schritte zeigt das Menü am Knopf
_SCHLUESSEL = ("material", "gravity", "bcs", "load_case_names", "part_materials", "part_colors", "part_names",
               "contacts", "geloeschte_kontakte")      # KB2: vergessene Kontaktpaare gehören zur Bauteilnummerierung
_PRUEF = ("material", "gravity", "bcs", "part_materials", "contacts")    # was das Ergebnis bestimmt (ohne Namen, Farben)
_FLAECHEN_FORM = ("face_mesh", "flaeche_voll", "face_mesh_voll", "_bc_voll")   # schrumpfende Flächen der Topologie-Form


def _json_standard(o):
    """Rest-Typen für json.dumps (NumPy-Werte, Kennungen)."""
    if hasattr(o, "tolist"):
        return o.tolist()
    if hasattr(o, "value"):
        return o.value
    return str(o)


class Zustand:
    """Schnappschuss des Modellzustands: `daten` (reines JSON-Dict), `flaechen` (Randbedingungs-Schlüssel → Liste der
    Flächeneinträge, nur Verweise), `geo` (die Bauteil-Objekte, zu denen der Zustand gehört), `geometrie` (alles, um die
    Geometrie wiederherzustellen: Bauteile, Datei, Rahmen, Topologie-Merker, Voxelnetz; Formen nur als Verweise),
    `flaechenform` (Randbedingungs-Schlüssel → Flächenstand der Topologie-Form, nur Verweise)."""
    __slots__ = ("daten", "flaechen", "geo", "geometrie", "flaechenform")

    def __init__(self, daten, flaechen, geo, geometrie=None, flaechenform=None):
        self.daten = daten
        self.flaechen = flaechen
        self.geo = geo
        self.geometrie = geometrie
        self.flaechenform = flaechenform or {}

    def groesse(self):
        """Größe der Daten als JSON in Byte (ohne die Verweise auf die Flächennetze)."""
        return len(json.dumps(self.daten, ensure_ascii=False).encode("utf-8"))


def ohne_extra(daten):
    """Der gespeicherte Teil der Zustandsdaten (ohne Lastfall-Spalten und Verdrehbezug, die nicht im Projekt stehen)."""
    return {k: v for k, v in daten.items() if k != "extra"}


def _geo_gleich(a, b):
    return len(a) == len(b) and all(x[0] is y[0] and x[1] is y[1] for x, y in zip(a, b))


def geometrieschritt(text):
    """Dekorator für Wege, die die Geometrie ändern: der ganze Aufruf ist ein Schritt in „Rückgängig“ (Beschriftung `text`
    oder, wenn `text` aufrufbar ist, `text(self, *args, **kwargs)`)."""
    def deko(fn):
        @functools.wraps(fn)
        def innen(self, *args, **kwargs):
            with self._ru_geometrieschritt(text(self, *args, **kwargs) if callable(text) else text):
                return fn(self, *args, **kwargs)
        return innen
    return deko


def _kurz(text, n=70):
    text = str(text)
    return text if len(text) <= n else text[:n - 1] + "…"


def _bc_text(b):
    try:
        return _kurz(bc_tree_label(b.get("type"), b.get("display")))
    except Exception:  # noqa: BLE001 – Beschriftung ist nur Komfort
        return _kurz(b.get("subtype", "Randbedingung"))


def beschriftung(alt, neu, grund=""):
    """Beschriftung des Schritts alt → neu aus dem Unterschied der Zustandsdaten (z. B. „Randbedingung geändert: Kraft
    [100 N]“); bei mehreren Unterschieden der erste plus „(+n weitere)“; ohne erkennbaren Unterschied `grund`."""
    teile = []
    ba = {b.get("key"): b for b in alt["bcs"]}
    bn = {b.get("key"): b for b in neu["bcs"]}
    for key, b in bn.items():
        if key not in ba:
            teile.append("Randbedingung hinzugefügt: " + _bc_text(b))
    for key, b in ba.items():
        if key not in bn:
            teile.append("Randbedingung gelöscht: " + _bc_text(b))
    for key, b in bn.items():
        a = ba.get(key)
        if a is None or a == b:
            continue
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        if diff == {"active"}:
            teile.append(("Randbedingung aktiviert: " if b.get("active", True) else "Randbedingung deaktiviert: ")
                         + _bc_text(b))
        elif diff <= {"load_case", "load_cases"}:
            teile.append("Lastfall-Tabelle geändert: " + _bc_text(b))
        elif diff <= {"schritt", "schritte", "value", "display"} and diff & {"schritt", "schritte"}:
            teile.append("Lastschritte geändert: " + _bc_text(b))
        else:
            teile.append("Randbedingung geändert: " + _bc_text(b))
    ga, gn = alt["gravity"], neu["gravity"]
    if ga != gn:
        if {k for k in set(ga) | set(gn) if ga.get(k) != gn.get(k)} == {"load_cases"}:
            teile.append("Lastfall-Tabelle geändert: Schwerkraft")
        elif {k for k in set(ga) | set(gn) if ga.get(k) != gn.get(k)} == {"schritte"}:
            teile.append("Lastschritte geändert: Schwerkraft")
        elif not ga.get("enabled") and gn.get("enabled"):
            teile.append("Schwerkraft eingeschaltet")
        elif ga.get("enabled") and not gn.get("enabled"):
            teile.append("Schwerkraft ausgeschaltet")
        else:
            teile.append("Schwerkraft geändert")
    namen = neu["part_names"]

    def bauteil(k):
        i = int(k)
        return namen[i] if 0 <= i < len(namen) else f"Bauteil {i + 1}"
    if alt["material"] != neu["material"]:
        teile.append("Werkstoff geändert (alle Bauteile)")
    pa, pn = alt["part_materials"], neu["part_materials"]
    for k in sorted(set(pa) | set(pn), key=int):
        if pa.get(k) != pn.get(k):
            teile.append(f"Werkstoff geändert: {bauteil(k)}")
    ca, cn = alt["part_colors"], neu["part_colors"]
    for k in sorted(set(ca) | set(cn), key=int):
        if ca.get(k) != cn.get(k):
            teile.append(f"Farbe geändert: {bauteil(k)}")
    if alt["part_names"] != neu["part_names"]:
        for x, y in zip(alt["part_names"], neu["part_names"]):
            if x != y:
                teile.append(f"Bauteil umbenannt: {x} → {y}")
    ka, kn = alt["contacts"], neu["contacts"]
    if ka != kn:
        if len(kn) > len(ka):
            teile.append("Kontakt hinzugefügt")
        elif len(kn) < len(ka):
            teile.append("Kontakt gelöscht")
        else:
            teile.append("Kontakt geändert")
    if alt["load_case_names"] != neu["load_case_names"]:
        teile.append("Lastfall benannt")
    if (alt.get("load_case_materials") or {}) != (neu.get("load_case_materials") or {}):     # MS2
        if str(grund).startswith("Materialstudie"):
            return grund                                      # „Materialstudie angelegt (3 Lastfälle)“
        teile.insert(0, "Werkstoff je Lastfall geändert")
    ea, en = alt.get("extra", {}), neu.get("extra", {})
    if ea.get("lastfall_spalten") != en.get("lastfall_spalten"):
        mehr = (en.get("lastfall_spalten") or 0) > (ea.get("lastfall_spalten") or 0)
        return "Lastfall-Spalte hinzugefügt" if mehr else "Lastfall-Spalte entfernt"     # Tabelleneinträge folgen daraus
    if ea.get("drehachse") != en.get("drehachse"):
        teile.append("Drehachse der Verdrehung geändert")
    if not teile:
        return grund or "Änderung"
    return teile[0] + (f" (+{len(teile) - 1} weitere)" if len(teile) > 1 else "")


class RueckgaengigMixin:
    # ------------------------------------------------------------------ Zustand bilden
    def _ru_init(self):
        self._ru_sperre = 0              # > 0: Änderungen werden nicht gebucht (Anwenden, Laden)
        self._ru_undo = []               # [(Beschriftung, Zustand vor dem Schritt)], ältester zuerst
        self._ru_redo = []               # [(Beschriftung, Zustand nach dem Schritt)], zuletzt rückgängig gemachter zuletzt
        self._ru_letzter = None          # zuletzt gemerkter Zustand
        self._ru_gespeichert = None      # gespeicherter Stand (Daten ohne extra, Bauteile); None = unbekannt
        self._ru_zeit = 0.0              # Dauer des letzten Schnappschusses in s (Messung)
        self._ru_geo_tiefe = 0           # > 0: ein Geometrieschritt läuft (verschachtelte Aufrufe zählen nicht)
        self._ergebnis_stand = None      # (Prüfsumme der Modelldaten, Bauteile) zum Zeitpunkt der gültigen Rechnung
        self._ru_hinweis = ""            # Hinweis nach Rückgängig/Wiederholen einer Geometrie (Statuszeile)

    def _ru_geo(self):
        return tuple((p.get("shape"), p.get("mesh")) for p in self.cad_parts)

    def _ru_geometrie_merken(self):
        """Alles, was zur Geometrie gehört, als Verweise (keine Kopien der B-Rep-Formen): Bauteil-Dicts flach kopiert."""
        bk = getattr(self, "_topology_backup", None)
        topo = None
        if bk is not None:
            topo = {"cad_parts": list(bk["cad_parts"]), "part_materials": dict(bk["part_materials"]),
                    "contacts": [dict(c) for c in bk["contacts"]],
                    "flaechen": [(b.get("key"), fm) for b, fm in bk.get("flaechen", [])],
                    "bc_teile": dict(bk.get("bc_teile") or {})}  # TO5: Baugruppe – Teilnummern der Randbedingungen vorher
        return {"parts": [dict(p) for p in self.cad_parts], "cad_path": self.cad_path,
                "cad_dateien": list(self.cad_dateien), "grid_frame": dict(self.grid_frame),
                "voxel": bool(self.actors.get("voxel")), "res": self.res_spinbox.value(), "topo": topo}

    def _ru_drehachse(self):
        ref = getattr(self, "_rotation_ref", None)
        if ref is None:
            return None
        return {"label": str(ref.get("label", "")), "point": [float(x) for x in np.asarray(ref["point"]).ravel()],
                "axis": [float(x) for x in np.asarray(ref["axis"]).ravel()]}

    def _ru_zustand(self):
        """Schnappschuss des Modellzustands (Zeit in `_ru_zeit`)."""
        t0 = time.perf_counter()
        d = self._collect_project_data("")
        roh = {k: d[k] for k in _SCHLUESSEL}
        roh["waerme"] = d.get("waerme")                       # TM1: Bezug-/Anfangstemperatur (fehlt = Standard)
        roh["load_case_materials"] = d.get("load_case_materials") or {}     # MS2: Werkstoff je Lastfall
        roh["extra"] = {"lastfall_spalten": int(getattr(self, "_extra_case_columns", 0) or 0),
                        "drehachse": self._ru_drehachse()}
        daten = json.loads(json.dumps(roh, default=_json_standard))       # tiefe Kopie, nur reine JSON-Typen
        flaechen = {b["key"]: list(b["face_entries"]) for b in self.bcs if b.get("key") and b.get("face_entries")}
        form = {b["key"]: {k: b[k] for k in _FLAECHEN_FORM if k in b} for b in self.bcs
                if b.get("key") and "face_mesh_voll" in b}
        z = Zustand(daten, flaechen, self._ru_geo(), self._ru_geometrie_merken(), form)
        self._ru_zeit = time.perf_counter() - t0
        return z

    # ------------------------------------------------------------------ Ergebnis wieder gültig (Prüfsumme)
    def _ru_pruefsumme(self, z):
        """Prüfsumme dessen, was das Ergebnis bestimmt: Werkstoffe, Schwerkraft, Randbedingungen, Kontakte (ohne Namen und
        Farben) plus die Bauteile (Verweise)."""
        text = json.dumps({**{k: z.daten[k] for k in _PRUEF},
                           "load_case_materials": z.daten.get("load_case_materials") or {}},   # MS2
                          sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(text.encode("utf-8")).hexdigest(), z.geo

    def _ru_ergebnis_merken(self):
        """Das Ergebnis gilt jetzt für den Modellzustand (frisch gerechnet, geladen oder wieder gültig)."""
        try:
            self._ergebnis_stand = self._ru_pruefsumme(self._ru_zustand()) if (
                self.cad_parts and getattr(self, "computed_results", None) is not None) else None
        except Exception:  # noqa: BLE001 – dann bleibt das Band wie bisher
            self._ergebnis_stand = None

    def _ru_ergebnis_gueltig(self, z):
        """True, wenn der Zustand z dem Zustand der gültigen Rechnung entspricht (Prüfsumme und Bauteile)."""
        st = self._ergebnis_stand
        if st is None or getattr(self, "computed_results", None) is None:
            return False
        summe, geo = self._ru_pruefsumme(z)
        return summe == st[0] and _geo_gleich(geo, st[1])

    # ------------------------------------------------------------------ Stapel führen
    def _ru_basis(self, gespeichert=False):
        """Verlauf leeren und den jetzigen Zustand als Ausgangspunkt merken (nach Laden, Neu, Import, Modelltausch).
        gespeichert: der Zustand entspricht der Projektdatei (für das Sternchen im Fenstertitel nach Rückgängig)."""
        if self._ru_sperre:
            return
        self._ru_undo.clear()
        self._ru_redo.clear()
        if not self.cad_parts:
            self._ru_letzter = None
            self._ru_gespeichert = None
            self._ergebnis_stand = None
        else:
            z = self._ru_zustand()
            self._ru_letzter = z
            self._ru_gespeichert = (ohne_extra(z.daten), z.geo) if gespeichert else None
            if getattr(self, "computed_results", None) is not None and not self._results_stale:
                self._ru_ergebnis_merken()                # geladenes Ergebnis gehört zu diesem Zustand
        self._ru_aktionen()

    def _ru_gespeichert_merken(self):
        """Das Projekt wurde gespeichert: der jetzige Zustand ist der gespeicherte Stand."""
        if self.cad_parts:
            z = self._ru_zustand()
            self._ru_gespeichert = (ohne_extra(z.daten), z.geo)

    def _ru_ist_gespeichert(self, z):
        """Entspricht der Zustand z (Daten und Bauteile) dem gespeicherten Stand?"""
        g = self._ru_gespeichert
        return g is not None and ohne_extra(z.daten) == g[0] and _geo_gleich(z.geo, g[1])

    def _ru_buchen(self, grund=""):
        """Eine Änderung ist geschehen: den zuletzt gemerkten Zustand mit Beschriftung auf den Stapel legen und den neuen
        merken. Aufruf aus `_mark_modified`. Fehler beim Schnappschuss stören die Bedienung nie."""
        if self._ru_sperre or not self.cad_parts:
            return
        try:
            neu = self._ru_zustand()
            alt = self._ru_letzter
            if alt is None or not _geo_gleich(alt.geo, neu.geo):
                self._ru_undo.clear()                     # Geometrie auf unbekanntem Weg geändert: alte Zustände passen nicht
                self._ru_redo.clear()
                self._ru_gespeichert = None
                self._ru_letzter = neu
            elif alt.daten != neu.daten:
                self._ru_schritt_buchen(beschriftung(alt.daten, neu.daten, grund), alt)
                self._ru_letzter = neu
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._ru_letzter = None
        self._ru_aktionen()

    def _ru_schritt_buchen(self, text, alt):
        """Zustand alt mit Beschriftung auf den Rückgängig-Stapel legen (Grenzen: Schritte und Geometrieschritte)."""
        self._ru_undo.append((text, alt))
        del self._ru_undo[:-MAX_SCHRITTE]
        self._ru_redo.clear()
        self._ru_geometrie_begrenzen()

    def _ru_geometrie_schritte(self):
        """Indizes der Einträge im Rückgängig-Stapel, deren Schritt die Geometrie geändert hat."""
        geos = [z.geo for _, z in self._ru_undo[1:]] + [self._ru_geo()]
        return [i for i, ((_, z), nach) in enumerate(zip(self._ru_undo, geos)) if not _geo_gleich(z.geo, nach)]

    def _ru_geometrie_begrenzen(self):
        """Höchstens MAX_GEOMETRIE Geometrieschritte: ältere (samt allem davor) verfallen, die Formen werden frei."""
        schritte = self._ru_geometrie_schritte()
        if len(schritte) > MAX_GEOMETRIE:
            del self._ru_undo[:schritte[-MAX_GEOMETRIE - 1] + 1]
            self._ru_hinweis = (f"Ältere Geometrieschritte aus „Rückgängig“ entfernt (höchstens {MAX_GEOMETRIE} "
                                "Geometrieschritte werden gehalten).")
            self.statusBar().showMessage(self._ru_hinweis)

    @contextmanager
    def _ru_geometrieschritt(self, text):
        """Ein Weg, der die Geometrie ändert (Geometrie anpassen, Modell austauschen, Gitterausrichtung, Topologie-Form),
        ist EIN Schritt: innen bucht nichts (die Wege leeren sonst den Verlauf), am Ende kommt der Zustand davor mit der
        Beschriftung `text` auf den Stapel. Verschachtelte Aufrufe zählen zum äußeren Schritt."""
        if self._ru_sperre or self._ru_geo_tiefe or not self.cad_parts:
            yield
            return
        try:
            alt = self._ru_zustand()
        except Exception:  # noqa: BLE001 – ohne Zustand davor gibt es keinen Schritt
            alt = None
        self._ru_geo_tiefe += 1
        self._ru_sperre += 1
        try:
            yield
        finally:
            self._ru_sperre -= 1
            self._ru_geo_tiefe -= 1
            self._ru_geometrie_ende(alt, text)

    def _ru_geometrie_ende(self, alt, text):
        try:
            if not self.cad_parts or alt is None:                 # Modell weg (Fehler) oder kein Ausgangszustand
                self._ru_basis()
                return
            neu = self._ru_zustand()
            if _geo_gleich(alt.geo, neu.geo) and alt.daten == neu.daten:
                self._ru_letzter = neu                          # nichts geändert (abgebrochen, gleicher Rahmen)
                return
            if _geo_gleich(alt.geo, neu.geo):
                self._ru_schritt_buchen(beschriftung(alt.daten, neu.daten, text), alt)
            else:
                self._ru_schritt_buchen(text, alt)
            self._ru_letzter = neu
            self.setWindowModified(True)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self._ru_letzter = None
        self._ru_aktionen()

    def ru_verlauf(self):
        """Beschriftungen der Schritte, jüngster zuletzt (für Anzeige und Tests): (rückgängig, wiederholen)."""
        return [b for b, _ in self._ru_undo], [b for b, _ in self._ru_redo]

    def _ru_beschaeftigt(self):
        return getattr(self, "_progress", None) is not None or not self.main_dock.isEnabled()

    # ------------------------------------------------------------------ Bedienung
    def ru_rueckgaengig(self, n=1):
        """Die letzten n Schritte rückgängig machen. Rückgabe: Zahl der gemachten Schritte."""
        return self._ru_schritte(self._ru_undo, self._ru_redo, n, "Rückgängig")

    def ru_wiederholen(self, n=1):
        """Die letzten n rückgängig gemachten Schritte wiederholen. Rückgabe: Zahl der gemachten Schritte."""
        return self._ru_schritte(self._ru_redo, self._ru_undo, n, "Wiederholt")

    def _ru_schritte(self, quelle, ziel, n, wort):
        if not quelle:
            return 0
        if self._ru_beschaeftigt():
            self.statusBar().showMessage("Während der Berechnung nicht möglich.")
            return 0
        getan, letzte = 0, ""
        for _ in range(min(int(n), len(quelle))):
            beschr, z = quelle[-1]
            aktuell = self._ru_letzter if self._ru_letzter is not None else self._ru_zustand()
            if not _geo_gleich(aktuell.geo, self._ru_geo()):
                self._ru_basis()                          # Geometrie unbekannt geändert: Verlauf passt nicht mehr
                self.statusBar().showMessage("Rückgängig-Verlauf zurückgesetzt (die Geometrie wurde geändert).")
                return getan
            quelle.pop()
            ziel.append((beschr, aktuell))
            self._ru_hinweis = ""
            self._ru_anwenden(z)
            getan += 1
            letzte = beschr
        del ziel[:-MAX_SCHRITTE]
        if getan:
            meldung = (f"{wort}: {letzte}" if getan == 1 else f"{wort}: {getan} Schritte (zuletzt: {letzte})")
            self.statusBar().showMessage(meldung + (f" – {self._ru_hinweis}" if self._ru_hinweis else ""))
        self._ru_aktionen()
        return getan

    def _ru_wiederholen_taste(self):
        """Strg+Umschalt+Z: in einem Eingabefeld gilt es dem Feld (Wiederholen im Feld), sonst dem Modell."""
        from PySide6.QtWidgets import QApplication, QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit
        w = QApplication.focusWidget()
        if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)):
            for f in (w, getattr(w, "lineEdit", lambda: None)()):
                if f is not None and hasattr(f, "redo"):
                    f.redo()
                    break
            return
        self.ru_wiederholen()

    def _ru_aktionen(self):
        """Knöpfe: gesperrt ohne Schritte, Tooltip mit der Beschriftung des nächsten Schritts."""
        for btn, liste, wort in ((getattr(self, "undo_btn", None), self._ru_undo, "Rückgängig"),
                                 (getattr(self, "redo_btn", None), self._ru_redo, "Wiederholen")):
            if btn is None:
                continue
            btn.setEnabled(bool(liste))
            tip = f"<b>{wort}</b><br>" + (_kurz(liste[-1][0], 90) if liste else "Nichts vorhanden")
            btn.setToolTip(tip)
            try:
                from src.ui import shortcuts as _sc
                _sc._set_tooltip(btn, btn.shortcut().toString())
            except Exception:  # noqa: BLE001 – Tooltip ist nur Komfort
                pass

    def _ru_menue_fuellen(self, menue, liste, aktion):
        """Menü am Knopf: die jüngsten Schritte mit Beschriftung, der Klick macht diesen und alle jüngeren Schritte."""
        menue.clear()
        if not liste:
            menue.addAction("(nichts vorhanden)").setEnabled(False)
            return
        for i, (beschr, _) in enumerate(reversed(liste[-MENUE_EINTRAEGE:]), start=1):
            menue.addAction(f"{i}.  {beschr}", lambda n=i: aktion(n))

    # ------------------------------------------------------------------ Zustand anwenden
    def _ru_anwenden(self, z):
        """Zustand z auf das Fenster anwenden – ohne Geometrie neu einzulesen: Werkstoffe, Farben, Namen, Kontakte,
        Schwerkraft, Lastfall-Daten und Randbedingungen (Flächen aus den gemerkten Verweisen). Danach gilt das Ergebnis
        als veraltet (nicht gelöscht), wenn sich der Modellzustand gegenüber dem bisherigen unterscheidet."""
        d = z.daten
        vorher = self._ru_letzter.daten if self._ru_letzter is not None else None
        geo_neu = not _geo_gleich(z.geo, self._ru_geo())
        self._ru_sperre += 1
        try:
            self._ru_ansicht_leeren()
            if geo_neu:
                self._ru_geometrie_herstellen(z.geometrie)
            self.material = dict(d["material"])
            self.part_materials = {int(k): dict(v) for k, v in d["part_materials"].items()}
            self.part_colors = {int(k): str(v) for k, v in d["part_colors"].items()}
            self._apply_part_names(d["part_names"])
            self._apply_part_colors()
            self.contacts = [dict(c) for c in d["contacts"]]
            self._geloeschte_kontakte = {(min(int(k[0]), int(k[1])), max(int(k[0]), int(k[1])))
                                         for k in d.get("geloeschte_kontakte") or [] if len(k) == 2}
            self._refresh_contact_items()
            g = d["gravity"]
            gv = list(g.get("vector", ["0", "0", "-9.81"])) + ["0", "0", "0"]
            self.grav_x.setText(str(gv[0]))
            self.grav_y.setText(str(gv[1]))
            self.grav_z.setText(str(gv[2]))
            self.gravity_checkbox.setChecked(bool(g.get("enabled", False)))
            self.gravity_load_cases = dict(g.get("load_cases") or {}) or None
            self.gravity_schritte = dict(g.get("schritte") or {}) or None
            self.load_case_names = dict(d["load_case_names"] or {}) or None
            from src import materialstudie as _MS                # MS2: Werkstoff je Lastfall
            self.load_case_materials = _MS.bereinigt(d.get("load_case_materials")) or None
            self._waerme_laden(d.get("waerme"))                  # TM1
            ex = d.get("extra", {})
            self._extra_case_columns = int(ex.get("lastfall_spalten") or 0)
            self._ru_bcs_ersetzen(d["bcs"], z.flaechen, z.flaechenform)
            if geo_neu:
                self._ru_topologie_merker(z.geometrie["topo"])
            dreh = ex.get("drehachse")
            alt_dreh = self._ru_drehachse()
            self._rotation_ref = (None if dreh is None else
                                  {"label": dreh["label"], "point": np.array(dreh["point"], dtype=np.float64),
                                   "axis": np.array(dreh["axis"], dtype=np.float64)})
            self._sync_gravity_item()
            self._refresh_load_case_labels()
            self._sync_load_case_columns()
            if hasattr(self, "_baum_filtern"):               # MS2: Werkstoffzeile (Materialstudie) ein-/ausblenden
                self._baum_filtern()
            if getattr(self, "load_case_results", None):
                self._update_load_case_selector()
            if alt_dreh != dreh:
                try:
                    self._update_rotation_label()
                    if getattr(self, "computed_displacements", None) is not None and self.actors.get("voxel"):
                        self._result_version = getattr(self, "_result_version", 0) + 1
                        self.update_results_visualization()
                except Exception:  # noqa: BLE001 – Anzeige der Verdrehung ist nicht Teil des Modellzustands
                    pass
            self.setup_tree.selectionModel().clearSelection()
            self.on_tree_selection(QItemSelection(), QItemSelection())          # Formular rechts neu aufbauen (leer)
            if getattr(self, "computed_results", None) is not None and not geo_neu and self._ru_ergebnis_gueltig(z):
                self._set_results_stale(False)               # Zustand = gerechneter Zustand: Ergebnis wieder gültig
            elif geo_neu or vorher is None or ohne_extra(vorher) != ohne_extra(d):
                self._mark_results_stale("Modell durch Rückgängig/Wiederholen geändert")
        finally:
            self._ru_sperre -= 1
        self._ru_letzter = self._ru_zustand()
        # Sternchen im Titel: gleich dem gespeicherten Stand → ungeändert
        self.setWindowModified(not self._ru_ist_gespeichert(self._ru_letzter))
        self.plotter.render()

    def _ru_geometrie_herstellen(self, g):
        """Bauteile, Datei, Rahmen und Voxelnetz wie im Zustand g herstellen (g stammt aus `_ru_geometrie_merken`). Die Formen
        sind dieselben Objekte wie damals (Verweise), also passen die gemerkten Flächen und Hashes der Randbedingungen. Ein
        Ergebnis zur anderen Geometrie wird verworfen (wie bei der Änderung selbst), ein Voxelnetz neu erzeugt – beides mit
        Hinweis in der Statuszeile."""
        hatte_ergebnis = getattr(self, "computed_results", None) is not None
        self._invalidate_results("Geometrie durch Rückgängig/Wiederholen geändert")
        for act in self.actors.pop("voxel", []):
            self.plotter.remove_actor(act)
        for row in range(self.eval_model.rowCount() - 1, -1, -1):
            if self.eval_model.item(row).data() == "voxel":
                self.eval_model.removeRow(row)
        self.pitch = None
        self._ergebnis_stand = None
        self._replace_parts([dict(p) for p in g["parts"]])
        self.cad_path = g["cad_path"]
        self.cad_dateien = list(g["cad_dateien"])
        self.grid_frame = dict(g["grid_frame"])
        self._grid_frame_info()
        self._update_grid_frame_item()
        self._set_camera_frame(self._grid_R())
        if self.tabs.currentIndex() != 0:
            self.tabs.setCurrentIndex(0)
        hinweis = ["Geometrie wiederhergestellt"]
        if g["voxel"]:
            self.res_spinbox.setValue(g["res"])
            self.on_voxelize()
            hinweis.append("Voxelnetz neu erzeugt")
        else:
            self.update_voxel_estimate()
        if hatte_ergebnis:
            hinweis.append("Ergebnis verworfen, bitte neu rechnen")
        self._ru_hinweis = ", ".join(hinweis)

    def _ru_topologie_merker(self, topo):
        """Merker „Original wiederherstellen“ (Topologie-Form übernommen) wie im Zustand; die schrumpfenden Flächen werden
        auf die neu aufgebauten Randbedingungen (gleicher Schlüssel) bezogen."""
        if topo is None:
            self._topology_backup = None
            return
        nach = {b.get("key"): b for b in self.bcs}
        self._topology_backup = {"cad_parts": list(topo["cad_parts"]), "part_materials": dict(topo["part_materials"]),
                                 "contacts": [dict(c) for c in topo["contacts"]],
                                 "flaechen": [(nach[k], fm) for k, fm in topo["flaechen"] if k in nach]}
        if topo.get("bc_teile"):                             # TO5: Baugruppe – Teilnummern der Randbedingungen vorher
            self._topology_backup["bc_teile"] = dict(topo["bc_teile"])

    def _ru_ansicht_leeren(self):
        """Auswahl, Hervorhebungen und Lastpfeil-Vorschau zurücksetzen, bevor der Zustand neu aufgebaut wird."""
        self._clear_bc_highlight()
        self._clear_contact_highlight()
        self._bf_schliessen_alle()                       # BF2: offene Bedienfenster beziehen sich auf den alten Zustand
        self._fernpunkt_kugel(None, render=False)
        self._lastpfeil_entfernen(render=False)
        self.clear_selection()

    def _ru_bcs_ersetzen(self, bcs_daten, flaechen, flaechenform=None):
        """Alle Randbedingungen entfernen und aus den Daten neu anlegen (gleiche Schlüssel und Reihenfolge). Die Flächen
        kommen aus den gemerkten Verweisen; fehlt einer, wird über den Flächen-Hash gesucht wie beim Laden.
        flaechenform: Flächenstand der Topologie-Form je Schlüssel (schrumpfende Flächen), wird zurückgesetzt."""
        for bc in self.bcs:
            for act in self.actors.pop(bc.get("key"), []):
                self.plotter.remove_actor(act)
        for row in range(self.setup_model.rowCount() - 1, -1, -1):
            it = self.setup_model.item(row, 0)
            if it is not None and str(it.data() or "").startswith("bc_"):
                self.setup_model.removeRow(row)
        self.bcs = []
        finder = None
        verloren = []
        for bd in bcs_daten:
            if bd.get("type") == "temperature":
                self.bcs.append(temperatur_laden(bd))
                continue
            eintraege = flaechen.get(bd.get("key"))
            if not eintraege:
                if finder is None:
                    finder = self._flaechen_finder()
                from src.geometry.importer import face_to_polydata
                eintraege = []
                for h, teil_ in zip(bd.get("hashes") or [], flaechen_teile(bd)):      # XE1: Bauteil je Fläche
                    gef = finder(h, teil_)
                    if gef is not None:
                        f, part_idx = gef
                        eintraege.append({"face": f, "mesh": face_to_polydata(f), "hash": face_hash(f), "part_idx": part_idx})
                if len(eintraege) < len([h for h in bd.get("hashes") or [] if h]):
                    verloren.append(str(bd.get("subtype")))
            if not eintraege:
                continue
            art = (Art(bd["art"]) if bd.get("art") is not None
                   else art_aus_text(bd["type"], bd.get("subtype"), bd.get("load_point"), bd.get("load_edge")))
            display = bd.get("display") or bc_display_text(bd["type"], bd.get("subtype"), bd["value"])
            extra = {**{k: bd[k] for k in EXTRA_BC_KEYS if bd.get(k) is not None},
                     "active": bool(bd.get("active", True))}
            self._apply_bc_to_selection(bd["type"], bd["subtype"], bd["value"], display, override_faces=eintraege,
                                        key_vorgabe=bd.get("key"), torque_center=bd.get("torque_center"),
                                        extra=extra, art=art)
            if flaechenform and bd.get("key") in flaechenform:
                for b in self.bcs:
                    if b.get("key") == bd.get("key"):
                        b.update(flaechenform[bd["key"]])
        if verloren:
            QMessageBox.warning(self, "Rückgängig",
                                "Folgende Randbedingungen konnten nicht vollständig wiederhergestellt werden:\n\n"
                                + "\n".join(verloren))
