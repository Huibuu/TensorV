"""Lastfälle als Spalten im Modellbaum (ab v3.15.1, Wunsch Nutzer, Doku 11 § Lastfälle) – Datenlogik.

Zeilen = Randbedingungen, Spalten „LF k“ = Lastfälle. Lager (und Schwerkraft): Kästchen an/aus. Lasten: Wert je Lastfall
(0 = in diesem Lastfall aus); die Richtung bleibt die der Last, der Wert skaliert sie. Bei einer Last mit genau einer
Komponente ungleich 0 (z. B. Vektor [0, 0, −1000]) ist der Wert diese Komponente mit Vorzeichen, bei mehreren
Komponenten der Betrag, bei Druck/Kraft normal/Vorspannung der Zahlenwert selbst.

Datenablage je Randbedingung: bc["load_cases"] = {"1": Wert, "2": Wert, …} (Lager: 1/0). Ohne Tabelle gilt wie bisher
bc["load_case"] (eine Nummer je Last, Lager in allen Lastfällen).

Ab v3.16.0 (Wunsch Nutzer): bei Lasten mit Vektor darf der Eintrag eines Lastfalls auch ein Vektor [x, y, z] sein (alle
drei Komponenten frei je Lastfall); in der Zelle „x; y; z“. Eine einzelne Zahl skaliert weiter die definierte Richtung.
Leere Komponente (vorgegebene Verschiebung: frei) = None, in der Zelle „–“.

Temperaturänderung (type "temperature", Doku 47): die Zelle zeigt ΔT in K im Lastfall; gespeichert wird wie bei Lasten der
Wert je Lastfall (0 = aus; so legt ihn auch fem_api.setze_temperatur an). Ohne Tabelle wirkt bc["value"] in allen
Lastfällen; fehlt ein Lastfall in der Tabelle, gilt ebenfalls bc["value"].
"""
import numpy as np

LOAD_TYPES = ("force", "displacement", "thermal")      # thermal: Wärme-Randbedingungen (TM1), Wert je Lastfall, 0 = aus


def reference_value(bc):
    """Bezugswert einer Last (Zahl, siehe Modulkopf); 0.0, wenn die Last keinen Wert ungleich 0 hat."""
    v = bc.get("value")
    if isinstance(v, (list, tuple)):
        comps = [float(c) for c in v if c is not None]
        nz = [c for c in comps if c != 0.0]
        if len(nz) == 1:
            return nz[0]
        return float(np.linalg.norm(comps)) if comps else 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def is_vector(bc):
    """Last mit Vektor (3 Komponenten) – Eingabe je Lastfall als „x; y; z“ möglich."""
    v = bc.get("value")
    return bc.get("type") in LOAD_TYPES and isinstance(v, (list, tuple)) and len(v) == 3 and not is_switch(bc)


def _norm(vec):
    comps = [float(c) for c in vec if c is not None]
    return float(np.linalg.norm(comps)) if comps else 0.0


def case_entry(bc, k):
    """Eintrag des Lastfalls k, wie gespeichert: Zahl oder (Vektor-Lasten) Liste [x, y, z]."""
    if ist_temperatur(bc):
        return _temperatur_wert(bc, k)
    tab = bc.get("load_cases")
    if isinstance(tab, dict) and str(int(k)) in tab:
        e = tab[str(int(k))]
        if isinstance(e, (list, tuple)):
            return [None if c is None else float(c) for c in e]
        return float(e)
    return case_value(bc, k)


def case_vector(bc, k):
    """Wirksamer Vektor einer Vektor-Last im Lastfall k (Zahl = Skalierung der definierten Richtung)."""
    e = case_entry(bc, k)
    if isinstance(e, list):
        return e
    ref = reference_value(bc)
    f = (float(e) / ref) if ref else 0.0
    return [None if c is None else float(c) * f for c in bc.get("value")]


def fmt_vec(vec):
    return "; ".join("–" if c is None else f"{float(c) + 0.0:g}" for c in vec)      # + 0,0: kein „-0“


def parse_entry(text, vector):
    """Zelltext → Zahl oder (vector) Liste [x, y, z]. Trennzeichen „;“ oder Leerzeichen; Komma als Dezimalzeichen
    oder – wenn genau drei Teile ohne Punkt-Mehrdeutigkeit – als Trennzeichen. ValueError bei ungültiger Eingabe."""
    t = str(text).strip()
    parts = [x for x in t.replace(";", " ").split() if x]
    if len(parts) == 1 and t.count(",") == 2 and ";" not in t:
        parts = [x.strip() for x in t.split(",")]
    if len(parts) <= 1:
        return float((parts[0] if parts else "0").replace(",", "."))
    if not vector or len(parts) != 3:
        raise ValueError("eine Zahl oder (bei Vektor-Lasten) drei Werte x; y; z")
    return [None if x in ("–", "-", "") else float(x.replace(",", ".")) for x in parts]


def ist_temperatur(bc):
    return bc.get("type") == "temperature"


def _temperatur_wert(bc, k):
    """ΔT der Temperatur-Randbedingung im Lastfall k: Eintrag der Tabelle, sonst bc["value"]."""
    tab = bc.get("load_cases")
    if isinstance(tab, dict) and str(int(k)) in tab:
        return float(tab[str(int(k))])
    return float(bc.get("value") or 0.0)


def is_switch(bc):
    """Kästchen statt Wert: Lager, Schwerkraft und Lasten ohne Wert (z. B. vorgegebene Verschiebung 0)."""
    if ist_temperatur(bc):
        return False                                     # ΔT steht als Zahl in der Zelle
    return bc.get("type") not in LOAD_TYPES or reference_value(bc) == 0.0


def case_value(bc, k):
    """Wert der Randbedingung im Lastfall k (Kästchen: 1/0; Temperatur: ΔT in K)."""
    if ist_temperatur(bc):
        return _temperatur_wert(bc, k)
    tab = bc.get("load_cases")
    if isinstance(tab, dict) and str(int(k)) in tab:
        e = tab[str(int(k))]
        return _norm(e) if isinstance(e, (list, tuple)) else float(e)
    if bc.get("type") not in LOAD_TYPES:
        return 1.0                                      # Lager: in allen Lastfällen
    on = int(bc.get("load_case") or 1) == int(k)
    if is_switch(bc):
        return 1.0 if on else 0.0
    return reference_value(bc) if on else 0.0


def bc_in_case(bc, k):
    """Randbedingung für Lastfall k: None (aus), dieselbe (unverändert) oder eine skalierte Kopie."""
    v = case_value(bc, k)
    if v == 0.0:
        return None
    if ist_temperatur(bc):
        if v == float(bc.get("value") or 0.0):
            return bc
        out = dict(bc)
        out["value"] = v                                 # Faktor eingerechnet; die Tabelle gilt nur einmal
        out.pop("load_cases", None)
        out.pop("display", None)
        return out
    if is_switch(bc):
        return bc
    e = case_entry(bc, k)
    if isinstance(e, list):                              # Vektor je Lastfall (v3.16.0)
        if [None if c is None else float(c) for c in bc.get("value")] == e:
            return bc
        out = dict(bc)
        out["value"] = list(e)
        out.pop("display", None)                         # Beschriftung aus dem wirksamen Wert (Menü, Auswahl)
        return out
    ref = reference_value(bc)
    if v == ref:
        return bc
    f = v / ref
    out = dict(bc)
    val = bc.get("value")
    if isinstance(val, (list, tuple)):
        out["value"] = [None if c is None else float(c) * f for c in val]
    else:
        out["value"] = float(val) * f
    if bc.get("remote_moment") is not None:
        out["remote_moment"] = [float(c) * f for c in bc["remote_moment"]]
    out.pop("display", None)                             # bis v3.15.1 blieb der Text der Last (Lösen-Menü falsch)
    return out


def case_numbers(bcs):
    """Nummern der Lastfälle (aufsteigend): aus den Tabellen (alle Spalten) und den einzelnen Lastfall-Nummern."""
    nums = set()
    for b in bcs:
        tab = b.get("load_cases")
        if isinstance(tab, dict) and tab:
            nums |= set(range(1, max(int(x) for x in tab) + 1))
        elif b.get("type") in LOAD_TYPES:
            nums.add(int(b.get("load_case") or 1))
    return sorted(nums) or [1]


def fmt(v):
    return f"{v:g}"


# ----------------------------------------------------------------------------------------- Eingabe je Komponente
# Ab v4.2.22 (Wunsch Nutzer): Vektor-Zellen der Lastfall-Tabelle bearbeitet man mit drei Feldern X / Y / Z statt als Text
# „x; y; z“. Ein leeres Feld zählt als 0 (wie im Dialog „Last definieren“).
VECTOR_ROLE = 0x0100 + 41            # Qt.UserRole + 41: Zelle ist ein Vektoreintrag

try:
    from PySide6.QtCore import Qt, QEvent
    from PySide6.QtWidgets import QStyledItemDelegate, QWidget, QHBoxLayout, QLabel, QLineEdit, QAbstractItemDelegate, QApplication
except ImportError:                                  # reine Datenlogik ohne Qt (Tests der Rechnung)
    QStyledItemDelegate = None

if QStyledItemDelegate is not None:
    class VectorCellDelegate(QStyledItemDelegate):
        """Eigener Editor für Zellen mit `VECTOR_ROLE`: je Komponente ein Feld; alle anderen Zellen wie gewohnt."""
        MIN_WIDTH = 230

        def createEditor(self, parent, option, index):
            if index.column() == 0:
                return None                                  # Baumtext (Bauteil, Last, Lastschritte …) nicht per Doppelklick ändern:
                                                             # Lastschritte nur über den Lastschrittmanager, sonst im Eigenschaftsfeld
            if not index.data(VECTOR_ROLE):
                return super().createEditor(parent, option, index)
            ed = QWidget(parent)
            ed.setAutoFillBackground(True)
            lay = QHBoxLayout(ed)
            lay.setContentsMargins(2, 0, 2, 0)
            lay.setSpacing(2)
            ed._fields = []
            for name in ("X", "Y", "Z"):
                lay.addWidget(QLabel(name + ":"))
                f = QLineEdit()
                f.setPlaceholderText("0")
                f.setMinimumWidth(40)
                f.setMinimumHeight(28)                         # die Felder waren zu niedrig (Nutzerbefund 28.10.)
                f.installEventFilter(self)
                lay.addWidget(f, 1)
                ed._fields.append(f)
            ed.setFocusProxy(ed._fields[0])
            return ed

        def setEditorData(self, editor, index):
            if not hasattr(editor, "_fields"):
                return super().setEditorData(editor, index)
            parts = [x for x in str(index.data(Qt.EditRole) or "").replace(";", " ").split() if x]
            for i, f in enumerate(editor._fields):
                t = parts[i] if i < len(parts) else ""
                f.setText("" if t in ("–", "-") else t)
            editor._fields[0].selectAll()

        def setModelData(self, editor, model, index):
            if not hasattr(editor, "_fields"):
                return super().setModelData(editor, model, index)
            txt = []
            for f in editor._fields:
                t = f.text().strip()
                try:
                    float(t.replace(",", ".")) if t else 0.0
                except ValueError:
                    return                                   # ungültige Zahl: Zelle bleibt unverändert
                txt.append(t.replace(",", ".") or "0")
            model.setData(index, "; ".join(txt), Qt.EditRole)

        def updateEditorGeometry(self, editor, option, index):
            r = option.rect
            if hasattr(editor, "_fields") and r.width() < self.MIN_WIDTH:
                r.setLeft(r.right() - self.MIN_WIDTH)        # nach links aufklappen (rechter Rand = Spaltenrand)
            if hasattr(editor, "_fields") and r.height() < 34:
                r.setTop(r.center().y() - 17)                # über die Zeile hinaus in der Höhe aufklappen
                r.setHeight(34)
            editor.setGeometry(r)

        def eventFilter(self, obj, event):
            if isinstance(obj, QLineEdit) and event.type() == QEvent.KeyPress:
                ed = obj.parentWidget()
                if event.key() == Qt.Key_Escape:
                    self.closeEditor.emit(ed, QAbstractItemDelegate.RevertModelCache)
                    return True
                if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                    f = ed._fields
                    if obj is f[-1]:
                        self.commitData.emit(ed)
                        self.closeEditor.emit(ed, QAbstractItemDelegate.NoHint)
                    else:
                        f[f.index(obj) + 1].setFocus()
                        f[f.index(obj) + 1].selectAll()
                    return True
            if isinstance(obj, QLineEdit):
                if event.type() == QEvent.FocusOut:          # Fokus verlässt den ganzen Editor → übernehmen
                    ed = obj.parentWidget()
                    w = QApplication.focusWidget()
                    if ed is not None and (w is None or not ed.isAncestorOf(w)) and w is not ed:
                        self.commitData.emit(ed)
                        self.closeEditor.emit(ed, QAbstractItemDelegate.NoHint)
                return False
            return super().eventFilter(obj, event)


# ---- N49 (LB1): ein Kraftwert für Baum, Spalte „LF n“, Eigenschaftsfeld, Lastschrittfenster und Rechnung -------------------
def bezugsfall(bc):
    """Nummer des Lastfalls, dessen Wert das Eigenschaftsfeld zeigt: der kleinste Lastfall, in dem die Last wirkt (Wert ≠ 0);
    None, wenn sie in keinem wirkt."""
    tab = bc.get("load_cases")
    if isinstance(tab, dict) and tab:
        nums = range(1, max(int(x) for x in tab) + 1)
    else:
        nums = [int(bc.get("load_case") or 1)]
    for k in nums:
        if case_value(bc, k) != 0.0:
            return k
    return None


def hat_wertfeld(bc):
    """Last mit einem Zahlen-/Vektorwert, der im Eigenschaftsfeld steht (Kraft, Druck, Verschiebung, Moment …)."""
    return bc.get("type") in ("force", "displacement") and not is_switch(bc) and bc.get("value") is not None


def wert_aus_tabelle(bc):
    """Einziger Wert: `bc["value"]` folgt dem Eintrag der Lastfall-Tabelle im Bezugsfall (Zellen „LF n“ im Baum ändern die
    Last genauso wie das Eigenschaftsfeld). Vektor-Lasten: Einträge anderer Lastfälle, die nur eine Zahl (Skalierung der
    alten Richtung) sind, werden vorher zu Vektoren, damit eine neue Richtung sie nicht verändert. Liefert True, wenn sich
    `value` geändert hat."""
    tab = bc.get("load_cases")
    if not (isinstance(tab, dict) and tab) or not hat_wertfeld(bc):
        return False
    k0 = bezugsfall(bc)
    if k0 is None:
        return False
    alt = bc["value"]
    e = case_entry(bc, k0)
    if is_vector(bc):
        neu = list(e) if isinstance(e, list) else case_vector(bc, k0)
        neu = [None if c is None else float(c) for c in neu]
        if neu == [None if c is None else float(c) for c in alt]:
            return False
        bc["load_cases"] = {k: (list(x) if isinstance(x, (list, tuple)) else
                                [None if c is None else float(f"{float(c) * (float(x) / reference_value(bc) if reference_value(bc) else 0.0):.12g}")
                                 for c in alt])
                            for k, x in tab.items()}
        bc["value"] = neu
        return True
    if isinstance(e, list):
        return False
    if float(e) == float(alt):
        return False
    bc["value"] = float(e)
    return True
