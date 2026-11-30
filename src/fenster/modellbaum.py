"""Modellbaum (FEM-Assistent) je Reiter: nur das Relevante, in der Reihenfolge des Nutzers (UA5, U21, U52).

Der Baum bleibt ein flaches Modell (`setup_model`, Schlüssel `part_i`, `bc_…`, `contact_i`, `gravity` …), damit der übrige Code
unverändert mit Zeilen und Schlüsseln arbeitet. Neu: je Bauteil eine Zeile `mat_i` („Werkstoff: …“). Die Zeilen stehen immer in
der Reihenfolge Bauteil → Werkstoff → Lager/Lasten → Kontakte dieses Bauteils (KB2: jeder Kontakt steht unter beiden Bauteilen,
`contact_<i>` unter A und `kontaktref_<i>` unter B), danach Gitter/Voxelnetz, Schwerkraft/allgemeine
Randbedingungen, Übriges. Welche Zeilen sichtbar sind, bestimmt der Reiter (`setRowHidden`, Zeilen bleiben erhalten):

    Geometrie              nur Bauteile
    Werkstoffe & Kontakte  Bauteile, je Bauteil sein Werkstoff, dann „Kontakte (n)“ mit jedem Kontakt einmal (SL1)
    Lasten & Lager         je Bauteil Lager, Lasten; dann Schwerkraft (Schalter „alles zeigen“: auch Werkstoffe, Kontakte)
    Netz & Modus           Bauteile, Gitter, Voxelnetz, Übriges (Topologie, Submodelle …)
    Rechnen …              alles

Die Pflege (Zeilen `mat_i`, Reihenfolge, Sichtbarkeit) läuft bei Reiterwechsel, bei Zeilen­änderungen im Baum und über die
400-ms-Schleife der Schrittleiste, sobald sich die Struktur ändert (billig: nur ein Vergleich)."""
from PySide6.QtCore import QEvent, QModelIndex, QObject, Qt, QTimer
from PySide6.QtGui import QStandardItem

from src import units as UN
from src.bc_arten import Art
from src.fenster.hilfen import _anz_zahl, baum_kurztext, kontakt_art_kurz
from src.ui.modellbaum import EINZUG, SCHLUESSEL_ROLLE, BaumDelegate

# Gruppen der Zeilen und die Gruppen, die je Reiter (0 … 6) sichtbar sind
_ALLE = frozenset({"part", "mat", "bc", "wteil", "gravity", "luft", "gridframe", "voxel", "contact", "andere"})
# SL1: Reiter 3 zeigt nur Bauteile, Lasten und Lager (Schalter „alles zeigen“ blendet Werkstoffe und Kontakte ein);
# die Kontakte stehen unter jedem Bauteil, zu dem sie gehören (Entscheid: wie KB2, doppelt unter beiden Bauteilen).
SICHTBAR_JE_REITER = (
    frozenset({"part"}),                                              # 1 Geometrie
    frozenset({"part", "mat", "contact"}),             # 2 Werkstoffe & Kontakte
    frozenset({"part", "bc", "wteil", "gravity", "luft"}),            # 3 Lasten & Lager
    frozenset({"part", "gridframe", "voxel", "andere"}),              # 4 Netz & Modus
    _ALLE, _ALLE, _ALLE,                                              # 5–7
)
TOOLTIP_VOLL_ROLLE = Qt.UserRole + 7                                  # voller Text, der als Tooltip gesetzt wurde
FARBEN = {"material": "#e0a030", "support": "#3fae5a", "force": "#e05555", "druck": "#e05555", "moment": "#e05555",
          "verschiebung": "#b06be0", "thermo": "#e07a30", "gravity": "#7a8cff", "contact": "#c060c0",
          "voxelize": "#3fb0b0", "grid": "#3fb0b0", "result": "#4aa3df", "topology": "#8bc34a", "part": "#4a90d9"}


def kontakt_nummer(schluessel):
    """KB2 (N22): Nummer des Kontakts hinter einem Baumschlüssel `contact_<i>` oder `kontaktref_<i>` (die zweite Zeile desselben
    Kontakts unter dem anderen Bauteil), sonst None. `contact_result` (Ergebnisbaum) ist kein Kontakt."""
    k = str(schluessel or "")
    if k.startswith("contact_") and k != "contact_result" or k.startswith("kontaktref_"):
        try:
            return int(k.split("_")[1])
        except ValueError:
            return None
    return None


WTEIL_ARTEN = ("quelle", "halten", "t0")      # WB1 (N70): Wärmewerte je Bauteil im Modellbaum, Schlüssel `wteil_<art>_<i>`


def wteil_zerlegen(schluessel):
    """WB1: (Art, Bauteilindex) aus `wteil_<art>_<i>`, sonst (None, None)."""
    t = str(schluessel or "").split("_")
    if len(t) == 3 and t[0] == "wteil" and t[1] in WTEIL_ARTEN:
        try:
            return t[1], int(t[2])
        except ValueError:
            pass
    return None, None


def gruppe_von(schluessel):
    """Gruppe eines Baumeintrags nach seinem Schlüssel (siehe `SICHTBAR_JE_REITER`)."""
    k = str(schluessel or "")
    if k.startswith("part_"):
        return "part"
    if k.startswith("mat_"):
        return "mat"
    if k.startswith("bc_"):
        return "bc"
    if k.startswith("wteil_"):
        return "wteil"
    if k.startswith("kontaktref_") or (k.startswith("contact_") and k != "contact_result"):
        return "contact"
    return "luft" if k == "luft_standard" else (k if k in ("gravity", "gridframe", "voxel") else "andere")


class TeilerFilter(QObject):
    """N45: meldet jede Größenänderung des Teilers aus Baum und Eigenschaften (Höhe des Baums neu bestimmen)."""
    def __init__(self, fenster):
        super().__init__(fenster)
        self.fenster = fenster

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            self.fenster._baum_hoehe_planen()
        return False


class ModellbaumMixin:
    def _baum_einrichten(self):
        """Delegate mit Icons, Pflege bei Zeilenänderungen. Einmal nach dem Aufbau von `setup_tree`."""
        self._baum_pflege_laeuft = False
        self._baum_sig = None
        self.setup_tree.setItemDelegate(BaumDelegate(self.setup_tree, self._baum_icon_spez, self._baum_kontakt_kurz))
        for sig in (self.setup_model.rowsInserted, self.setup_model.rowsRemoved):
            sig.connect(lambda *_: QTimer.singleShot(0, self._baum_pflegen))

    def _baum_kontakt_kurz(self, index):
        """Kurztext eines Kontakts unter seinem Bauteil: „Verbund, Riemenseite“ – Art und das ANDERE Bauteil (unter „stange“ steht
        der Kontakt zur Riemenseite, unter der Riemenseite der zur stange). None bei anderen Zeilen."""
        k = str(index.siblingAtColumn(0).data(SCHLUESSEL_ROLLE) or "")
        ci = kontakt_nummer(k)
        kont = getattr(self, "contacts", None) or []
        if ci is None or not (0 <= ci < len(kont)):
            return None
        c = kont[ci]
        namen = self._part_names()
        andere = c.get("part_a" if k.startswith("kontaktref_") else "part_b")
        if not isinstance(andere, int) or not (0 <= andere < len(namen)):
            return None
        return f"{kontakt_art_kurz(c)}, {namen[andere]}"

    # ------------------------------------------------------------------ Icons
    def _baum_icon_spez(self, index):
        """(Icon-Name, Farbe, Einzug) des Eintrags oder None (dann gewohntes Kästchen)."""
        schluessel = index.siblingAtColumn(0).data(SCHLUESSEL_ROLLE)
        k = str(schluessel or "")
        gruppe = gruppe_von(k)
        je_bauteil = getattr(self, "_reiter", 0) in (1, 2)
        if gruppe == "part":
            try:
                farbe = self._part_color(int(k.split("_")[1]))
            except Exception:                                          # noqa: BLE001 – Farbe nie kritisch
                farbe = FARBEN["part"]
            return "part", farbe, 0
        if gruppe == "mat":
            return "material", FARBEN["material"], EINZUG if je_bauteil else 0
        if gruppe == "bc":
            bc = next((b for b in self.bcs if b.get("key") == k), None)
            name = self._baum_bc_icon(bc)
            return name, FARBEN[name], EINZUG if self._baum_bc_teil(bc) is not None and getattr(self, "_reiter", 0) == 2 else 0
        if gruppe == "wteil":                                          # WB1 (N70): unter dem Bauteil wie seine Lasten
            return "thermo", FARBEN["thermo"], EINZUG if getattr(self, "_reiter", 0) == 2 else 0
        if k == "gravity":
            return "gravity", FARBEN["gravity"], 0
        if k == "luft_standard":
            return "thermo", FARBEN["thermo"], 0
        if gruppe == "contact":                                        # KB2 (N22): unter dem Bauteil, daher eingerückt
            return "contact", FARBEN["contact"], EINZUG if je_bauteil else 0
        if k == "gridframe":
            return "grid", FARBEN["grid"], 0
        if k == "voxel":
            return "voxelize", FARBEN["voxelize"], 0
        if k == "results":
            return "result", FARBEN["result"], 0
        if k == "topology":
            return "topology", FARBEN["topology"], 0
        return None

    @staticmethod
    def _baum_bc_icon(bc):
        """Icon-Name einer Randbedingung nach Art: Lager, Verschiebung, Temperatur, Kraft, Druck, Moment."""
        if bc is None:
            return "force"
        typ = bc.get("type")
        art = bc.get("art")
        if typ == "support":
            return "support"
        if typ == "displacement":
            return "verschiebung"
        if typ in ("temperature", "thermal"):
            return "thermo"
        if art == Art.DRUCK:
            return "druck"
        if art == Art.MOMENT:
            return "moment"
        return "force"

    def _baum_bc_teil(self, bc):
        """Bauteilindex, zu dem die Randbedingung im Baum gehört (None: allgemein, z. B. Schwerkraft)."""
        if bc is None or bc.get("type") == "gravity":
            return None
        p = bc.get("part_idx")
        return p if isinstance(p, int) and 0 <= p < len(self.cad_parts) else None

    # ------------------------------------------------------------------ Zeilen, Reihenfolge, Sichtbarkeit
    def _baum_rang(self, k, zeile, bc_nach_schluessel):
        """Sortierschlüssel einer Zeile: Bauteil (mit Werkstoff, Lager, Lasten) → Gitter/Voxelnetz → allgemein → Kontakte → Rest."""
        g = gruppe_von(k)
        if g in ("part", "mat"):
            return 0, int(k.split("_")[1]), 0 if g == "part" else 1, zeile
        if g == "bc":
            p = self._baum_bc_teil(bc_nach_schluessel.get(k))
            return (0, p, 2, zeile) if p is not None else (2, 0, 0, zeile)
        if g == "wteil":                                               # WB1 (N70): nach Lagern/Lasten des Bauteils
            art, p = wteil_zerlegen(k)
            if p is not None and 0 <= p < len(self.cad_parts):
                return 0, p, 2, 100000 + WTEIL_ARTEN.index(art)
            return 4, 0, 0, zeile
        if g == "gridframe":
            return 1, 0, 0, zeile
        if g == "voxel":
            return 1, 0, 1, zeile
        if g == "gravity":
            return 2, 0, 0, zeile
        if g == "luft":
            return 2, 0, 1, zeile
        if g == "contact":
            # KB2 (N22): jeder Kontakt steht unter BEIDEN Bauteilen (A: `contact_<i>`, B: `kontaktref_<i>`, doppelte Anzeige gewollt)
            ci = kontakt_nummer(k)
            kont = getattr(self, "contacts", None) or []
            if ci is not None and 0 <= ci < len(kont):
                teil = kont[ci].get("part_b" if k.startswith("kontaktref_") else "part_a")
                if isinstance(teil, int) and 0 <= teil < len(self.cad_parts):
                    return 0, teil, 3, 2 * ci + (1 if k.startswith("kontaktref_") else 0)
            return 3, ci if ci is not None else 0, 0, zeile
        return 4, 0, 0, zeile

    def _baum_material_text(self, i):
        m = self._part_material(i)
        eigen = i in self.part_materials
        if m.get("starr"):                                               # WS1: „starr“ statt E-Modul
            return "Werkstoff: starr"
        return (f"Werkstoff: E = {_anz_zahl(m['E'], 'S'):g} {UN.einheit('S')}"     # PL1 (N44): „(Standard)“ nur in Baugruppen
                + ("" if eigen or len(self.cad_parts) <= 1 else " (Standard)"))

    def _baum_material_zeilen(self):
        """Je Bauteil genau eine Zeile `mat_i` („Werkstoff: …“): anlegen, Text nachführen, überzählige entfernen."""
        m = self.setup_model
        vorhanden = {}
        for r in range(m.rowCount() - 1, -1, -1):
            it = m.item(r, 0)
            k = str(it.data() or "") if it is not None else ""
            if k.startswith("mat_"):
                i = int(k.split("_")[1])
                if i >= len(self.cad_parts) or i in vorhanden:
                    m.removeRow(r)
                else:
                    vorhanden[i] = it
        for i in range(len(self.cad_parts)):
            text = self._baum_material_text(i)
            it = vorhanden.get(i)
            if it is None:
                it = QStandardItem(text)
                it.setEditable(False)
                it.setData(f"mat_{i}")
                it.setToolTip("Werkstoff dieses Bauteils – Klick zeigt Kennwerte, dort lässt er sich ändern.")
                m.appendRow(it)
            elif it.text() != text:
                it.setText(text)

    def _wteil_soll(self):
        """WB1 (N70): Soll-Zeilen der Wärmewerte je Bauteil {Schlüssel: Text} – Wärmequelle, Temperatur gehalten,
        Anfangstemperatur (nur wenn gesetzt; wirkt erst beim zeitlichen Verlauf). ΔT steht schon als Randbedingung im Baum."""
        soll = {}
        de = lambda v: format(float(v), "g").replace(".", ",")          # noqa: E731
        n = len(self.cad_parts)
        for p, mw in (getattr(self, "part_quelle", None) or {}).items():
            if 0 <= int(p) < n and float(mw) != 0.0:
                soll[f"wteil_quelle_{int(p)}"] = f"Wärme [Wärmequelle {de(round(UN.anzeige(float(mw), 'P'), 10))} W]"
        for p, t in (getattr(self, "part_halten", None) or {}).items():
            if 0 <= int(p) < n:
                soll[f"wteil_halten_{int(p)}"] = f"Wärme [ganzes Bauteil auf {de(t)} °C gehalten]"
        for p, t in (getattr(self, "part_t0", None) or {}).items():
            if 0 <= int(p) < n:
                soll[f"wteil_t0_{int(p)}"] = (f"Wärme [Anfangstemperatur {de(t)} °C – wirkt erst bei zeitlichem Verlauf "
                                              "(später), nicht in dieser Rechnung]")
        return soll

    def _waerme_bauteil_zeilen(self):
        """WB1 (N70): Zeilen `wteil_<art>_<i>` anlegen, Text nachführen, überzählige entfernen (wie `_baum_material_zeilen`)."""
        if not hasattr(self, "setup_model"):
            return
        m = self.setup_model
        soll = self._wteil_soll()
        vorhanden = {}
        for r in range(m.rowCount() - 1, -1, -1):
            it = m.item(r, 0)
            k = str(it.data() or "") if it is not None else ""
            if k.startswith("wteil_"):
                if k not in soll or k in vorhanden:
                    m.removeRow(r)
                else:
                    vorhanden[k] = it
        for k, text in soll.items():
            it = vorhanden.get(k)
            if it is None:
                it = QStandardItem(text)
                it.setEditable(False)
                it.setData(k)
                it.setToolTip("Wärmewert dieses Bauteils – Doppelklick öffnet „Wärme definieren“ zum Ändern.")
                m.appendRow(it)
            elif it.text() != text:
                it.setText(text)

    def _baum_ordnen(self):
        """Zeilen in die Reihenfolge des Nutzers bringen (nur wenn nötig; bewegt Zeilen, ändert keine Daten)."""
        m = self.setup_model
        bcs = {b.get("key"): b for b in self.bcs}
        rang = []
        for r in range(m.rowCount()):
            it = m.item(r, 0)
            rang.append((self._baum_rang(str(it.data() or "") if it is not None else "", r, bcs), r))
        soll = [r for _, r in sorted(rang)]
        if soll == list(range(m.rowCount())):
            return
        idx = self.setup_tree.currentIndex()
        gewaehlt = str(m.item(idx.row(), 0).data()) if idx.isValid() and m.item(idx.row(), 0) is not None else None
        aktuell = list(range(m.rowCount()))
        sm = self.setup_tree.selectionModel()
        sm.blockSignals(True)                                          # Verschieben löscht kurz die Auswahl: Eigenschaften nicht leeren
        try:
            for ziel, ursprung in enumerate(soll):
                j = aktuell.index(ursprung)
                if j != ziel:
                    zeile = [z if z is not None else QStandardItem() for z in m.takeRow(j)]    # leere Zellen: takeRow liefert None
                    m.insertRow(ziel, zeile)
                    aktuell.insert(ziel, aktuell.pop(j))
        finally:
            sm.blockSignals(False)
        if gewaehlt is not None:                                       # Auswahl wiederherstellen (Eigenschaften werden neu gezeigt)
            for r in range(m.rowCount()):
                if m.item(r, 0) is not None and str(m.item(r, 0).data()) == gewaehlt:
                    self.setup_tree.setCurrentIndex(m.index(r, 0))
                    break

    def _baum_zeigen(self):
        """Gruppen, die der gezeigte Reiter im Baum zeigt (Reiter 3 mit Schalter „alles zeigen“: auch Werkstoffe und Kontakte)."""
        reiter = max(0, min(len(SICHTBAR_JE_REITER) - 1, int(getattr(self, "_reiter", 0))))
        zeigen = SICHTBAR_JE_REITER[reiter]
        if reiter == 2 and getattr(self, "_baum_alles", False):
            zeigen = zeigen | {"mat", "contact"}
        elif reiter == 2 and hasattr(self, "_lastfall_hat_eigene_werkstoffe") and self._lastfall_hat_eigene_werkstoffe():
            zeigen = zeigen | {"mat"}            # MS2: Materialstudie – Werkstoff je Lastfall in den Spalten „LF k“ zeigen
        return zeigen

    def _baum_alles_umschalten(self, an):
        """Schalter „alles zeigen“ (Reiter 3)."""
        self._baum_alles = bool(an)
        self._baum_pflegen()

    def _baum_tooltips(self):
        """Langer Text als Tooltip (die Zeile zeigt den Kurztext, siehe `hilfen.baum_kurztext`)."""
        m = self.setup_model
        for r in range(m.rowCount()):
            it = m.item(r, 0)
            if it is None or gruppe_von(it.data()) not in ("bc", "contact"):
                continue
            voll = it.text()
            if baum_kurztext(voll) != voll:
                alt = it.data(TOOLTIP_VOLL_ROLLE)
                if not it.toolTip() or it.toolTip() == alt:
                    it.setToolTip(voll)
                it.setData(voll, TOOLTIP_VOLL_ROLLE)

    def _baum_filtern(self):
        """Zeilen, die der gezeigte Reiter nicht braucht, ausblenden (Zeilen und Haken bleiben im Modell erhalten)."""
        m = self.setup_model
        zeigen = self._baum_zeigen()
        lf_zeigen = int(getattr(self, "_reiter", 0)) in (2, 4, 5, 6)           # Lastfallspalten nur, wo Lasten bearbeitet werden
        for c in range(1, m.columnCount()):
            self.setup_tree.setColumnHidden(c, not lf_zeigen)
        for r in range(m.rowCount()):
            it = m.item(r, 0)
            g = gruppe_von(it.data() if it is not None else None)
            # Anwenderwunsch: im Reiter „Lasten & Lager“ immer ALLE Bauteile und alle Lasten/Lager; ausgeblendet werden nur
            # Kontakte (und Werkstoffe)
            self.setup_tree.setRowHidden(r, QModelIndex(), g not in zeigen)

    def _baum_hoehe_planen(self):
        """N45: Höhe des Modellbaums gleich nach der Änderung (nach dem Neuzeichnen) bestimmen."""
        if getattr(self, "_baum_hoehe_wartet", False):
            return
        self._baum_hoehe_wartet = True

        def los():
            self._baum_hoehe_wartet = False
            self._baum_hoehe_auto()
        QTimer.singleShot(0, los)

    def _baum_hoehe_auto(self):
        """N45: Der Baum ist so hoch wie sein Inhalt (sichtbare Zeilen), mindestens 150 px und höchstens die Hälfte der
        Seitenleiste; den Rest bekommen die Eigenschaften. Hat der Anwender den Griff gezogen, bleibt seine Höhe."""
        t = getattr(self, "baum_teiler", None)
        if t is None or getattr(self, "_baum_hoehe_hand", False) or t.height() < 200:
            return
        tree = self.setup_tree
        m = self.setup_model
        zeilen = sum(1 for r in range(m.rowCount()) if not tree.isRowHidden(r, QModelIndex()))
        zeile_h = max(tree.sizeHintForRow(0), 20)
        inhalt = tree.header().height() + zeilen * zeile_h + self.reiter_info.sizeHint().height() + 12
        gesamt = t.height()
        ziel = int(min(max(inhalt, 150), gesamt // 2))
        t.setSizes([ziel, gesamt - ziel])

    def _baum_pflegen(self):
        """Zeilen `mat_i` pflegen, ordnen und je Reiter filtern. Wiederholbar; ohne Strukturänderung billig."""
        if getattr(self, "_baum_pflege_laeuft", True) or not hasattr(self, "setup_tree"):
            return
        self._baum_pflege_laeuft = True
        try:
            self._luft_zeile_pflegen()                                 # TW1: Eintrag „Konvektion an Luft (Standard)“
            self._baum_material_zeilen()
            self._waerme_bauteil_zeilen()                              # WB1 (N70)
            self._baum_tooltips()
            self._baum_ordnen()
            self._baum_filtern()
            self._baum_sig = self._baum_signatur()
            self.setup_tree.viewport().update()
            self._baum_hoehe_planen()                                  # N45
        finally:
            self._baum_pflege_laeuft = False

    def _baum_signatur(self):
        m = self.setup_model
        return (int(getattr(self, "_reiter", 0)), len(self.cad_parts), str(self.material),
                tuple(sorted((k, str(v)) for k, v in self.part_materials.items())),
                tuple((b.get("key"), b.get("part_idx"), bool(b.get("active", True))) for b in self.bcs),
                tuple((c.get("part_a"), c.get("part_b")) for c in (getattr(self, "contacts", None) or [])),
                bool(self._luft_relevant()), str(getattr(self, "luft", None)), bool(getattr(self, "_baum_alles", False)),
                tuple(sorted(self._wteil_soll().items())),                     # WB1 (N70): Wärmewerte je Bauteil
                m.columnCount(),
                tuple(str(m.item(r, 0).data()) if m.item(r, 0) is not None else "" for r in range(m.rowCount())))

    def _baum_pflegen_wenn_noetig(self):
        """Aus der 400-ms-Schleife: nur bei geänderter Struktur (Bauteile, Werkstoffe, Randbedingungen, Zeilen, Reiter)."""
        if hasattr(self, "setup_tree") and not getattr(self, "_baum_pflege_laeuft", True) \
                and self._baum_signatur() != getattr(self, "_baum_sig", None):
            self._baum_pflegen()
