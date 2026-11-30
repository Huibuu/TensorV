"""Eingaben sofort prüfen: rotes Feld + Tooltip statt „Bitte gültige Zahlen eingeben“ nach OK.

* `parse_number(text)` – Zahl mit Dezimalpunkt oder -komma („1,5“), Leerraum und Tausendertrenner „ “ erlaubt;
  `ValueError` bei Text, nan und inf.
* `attach_check(edit, kind, label)` – prüft bei jeder Änderung; ungültig → rotes Feld und Tooltip mit dem Grund.
  Rückgabe: Funktion `valid() -> bool`. `kind`: "zahl" (beliebig), "positiv" (> 0), "nichtneg" (≥ 0), "leer_ok_positiv"
  (leer oder > 0), "zahl_leer_ok" (leer oder Zahl; „leer“ meldet der Dialog selbst).
* `guard_dialog(ok_button, items)` – OK-Knopf sperren, solange ein sichtbares Feld ungültig ist.
"""
import math

BAD_STYLE = "QLineEdit { border: 1px solid #d32f2f; background: #fdecea; color: #7f0000; }"


def parse_number(text):
    s = str(text).strip().replace(" ", "").replace(" ", "")
    if not s:
        raise ValueError("leer")
    v = float(s.replace(",", "."))
    if not math.isfinite(v):
        raise ValueError("nicht endlich")
    return v


def check_text(text, kind="zahl"):
    """Rückgabe: None = gültig, sonst die Begründung (Text für den Tooltip)."""
    kind = kind() if callable(kind) else kind              # OP3: die Art darf von der Auswahl im Dialog abhängen
    if kind in ("leer_ok_positiv", "zahl_leer_ok", "ungleich_null_leer_ok") and not str(text).strip():
        return None
    try:
        v = parse_number(text)
    except ValueError:
        return "Keine gültige Zahl (Dezimalpunkt oder -komma, z. B. 1,5)."
    if kind == "ungleich_null_leer_ok" and v == 0.0:        # OP3 (U133): Kraft 0 sofort rot, nicht erst beim OK
        return "Eine Kraft mit Betrag 0 hat keine Wirkung – bitte einen Wert ungleich 0 eingeben."
    if kind in ("positiv", "leer_ok_positiv") and v <= 0.0:
        return "Der Wert muss größer als 0 sein."
    if kind == "nichtneg" and v < 0.0:
        return "Der Wert darf nicht negativ sein."
    if kind == "nu" and not (0.0 <= v < 0.5):                # U133: Querkontraktionszahl physikalisch 0 … unter 0,5
        return "Die Querkontraktionszahl ν muss zwischen 0 und unter 0,5 liegen (z. B. 0,3 für Stahl)."
    return None


def attach_check(edit, kind="zahl", label=""):
    """Prüft `edit` live. Rückgabe: valid()-Funktion."""
    base_tip = edit.toolTip()
    base_style = edit.styleSheet()

    def run(*_):
        why = check_text(edit.text(), kind)
        if why is None:
            edit.setStyleSheet(base_style)
            edit.setToolTip(base_tip)
            edit.setProperty("eingabe_fehler", False)
        else:
            edit.setStyleSheet(BAD_STYLE)
            edit.setToolTip((f"{label}: " if label else "") + why)
            edit.setProperty("eingabe_fehler", True)
        return why is None

    edit.textChanged.connect(run)
    edit._eingabe_pruefen = run                              # UI3: Gruppenprüfung kann den eigenen Zustand wiederherstellen
    run()
    return lambda: check_text(edit.text(), kind) is None


GRUPPE_NULL_TEXT = "Eine Kraft mit Betrag 0 hat keine Wirkung – bitte mindestens eine Richtung ungleich 0 eingeben."


def _zahl_oder_null(edit):
    """Wert eines Feldes (leer = 0); None, wenn dort keine gültige Zahl steht (das meldet das Feld selbst)."""
    t = edit.text().strip()
    if not t:
        return 0.0
    try:
        return parse_number(t)
    except ValueError:
        return None


def guard_dialog(ok_button, items, gruppen=()):
    """items: Liste (Eingabefeld, kind, Bezeichnung). Prüft live und sperrt den OK-Knopf, solange ein Feld ungültig ist.
    gruppen: Liste (Felder, aktiv_fn, Text): ist aktiv_fn() wahr und stehen in ALLEN Feldern 0 oder nichts (z. B. Kraft Vektor
    0;0;0), werden alle Felder sofort rot (UI3, UA9-Rest: nicht erst beim OK) und der Knopf gesperrt.
    Rückgabe: Aktualisierer (z. B. nach Sichtbarkeitswechsel aufrufen); unsichtbare Felder zählen nicht."""
    valids = []

    def gruppe_null(felder, aktiv_fn):
        if not aktiv_fn():
            return False
        werte = [_zahl_oder_null(e) for e in felder]
        return all(v == 0.0 for v in werte)

    def upd(*_):
        gruppen_ok = True
        for felder, aktiv_fn, text in gruppen:
            if gruppe_null(felder, aktiv_fn):
                gruppen_ok = False
                for e in felder:
                    e.setStyleSheet(BAD_STYLE)
                    e.setToolTip(text)
                    e.setProperty("eingabe_fehler", True)
            else:
                for e in felder:
                    if getattr(e, "_eingabe_pruefen", None) is not None and e.property("eingabe_fehler")                             and check_text(e.text(), "zahl_leer_ok") is None:
                        e._eingabe_pruefen()                # eigener Zustand zurück (Stil/Tooltip)
        ok_button.setEnabled(gruppen_ok and all(v() for e, v in valids
                                                if e.isVisibleTo(e.window()) or not e.window().isVisible()))
    for e, kind, label in items:
        valids.append((e, attach_check(e, kind, label)))
        e.textChanged.connect(upd)
    for felder, aktiv_fn, _text in gruppen:
        for e in felder:
            e.textChanged.connect(upd)
    upd()
    return upd


class _EnterWeiter:
    """Ereignisfilter: Enter/Return in einem Zahlen-/Textfeld bestätigt nur das Feld und springt zum nächsten – der Dialog
    schließt sich nicht (B8). „OK“ löst man mit der Maus oder per Enter auf dem fokussierten Knopf aus."""
    def __new__(cls, dialog):
        from PySide6.QtCore import QEvent, QObject, Qt
        from PySide6.QtWidgets import QLineEdit

        class F(QObject):
            def eventFilter(self, obj, ev):
                if (ev.type() == QEvent.KeyPress and isinstance(obj, QLineEdit)
                        and ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not ev.modifiers() & Qt.ControlModifier):
                    obj.focusNextChild()
                    return True
                return False
        f = F(dialog)
        for e in dialog.findChildren(QLineEdit):
            e.installEventFilter(f)
        dialog._enter_weiter = f
        return f


def enter_springt_weiter(dialog):
    """Am Dialog aufrufen, nachdem alle Felder angelegt sind (vor `exec`)."""
    return _EnterWeiter(dialog)
